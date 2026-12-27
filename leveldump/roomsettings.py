"""A room's music, its flags, its lights and its colours of the day. apply() changes all but the colours.

Layouts follow soul-re/include/Game/TYPES.h (Level, LightList, LightGroup, Intro):

    Level +0x04, +0x54      LightList of each realm
          +0x3C, +0x40      background colour of each realm
          +0xCC             unitFlags
          +0xF4             the theme of the music. The game reads two letters and adds "ma" or "sp"
          +0x13C, +0x154    TODLighting and TODbackColor: night, dawn, day, dusk
          +0x180, +0x184    Raziel's own LightGroup in each realm. NULL: he has the one with number 0
    LightList (0x0C)        +4 how many groups, +8 the groups
    LightGroup (0x40)       two matrices of 3 x 3 shorts, the second at +0x20. A row of the first one
                            is where a lamp is, and the same column of the second one is its colour
    Intro +0x1E, +0x40      the number of an object's group in each realm, one byte

A lamp is six numbers here, as the file has them. First x, y, z: 4096 is a
length of one. Then red, green, blue: 32 for each step of a colour, because the
game halves the lamps first (PIPE3D.c). An object that stands on the ground starts
from the grey of the ground, all others from 48. Each lamp adds its colour, by how
far the surface looks to it (LIGHT3D.c).
"""

import math
import re
import struct
from dataclasses import dataclass
from typing import Dict, List, Optional

REALMS = ("material", "spectral")
LISTS, RAZIEL = (0x04, 0x54), (0x180, 0x184)
BACKGROUND = (0x3C, 0x40)
FLAGS, THEME = 0xCC, 0xF4
DAY = 0x13C
SIZEOF_LIGHTLIST, SIZEOF_LIGHTGROUP = 0x0C, 0x40
INTRO_GROUPS = (0x1E, 0x40)
BROKEN = (ValueError, IndexError, TypeError, struct.error)

# what people call the music that two letters choose
THEMES = {
    "al": "Drowned Abbey", "ch": "Chronoplast", "ct": "Human Citadel", "kn": "Hubs and Kain", "ml": "Sunlight and Smokestack",
    "pl": "Pillars and Tombs", "sk": "Necropolis", "sn": "Sound Glyph", "st": "Stone Glyph", "uc": "Ash Village",
    "uw": "Underworld and Canyons", "wc": "Silenced Cathedral",
}
# the mood that the music starts in. The game takes the first one that is set, in this order
MOODS = (("Combat", 0x10), ("Danger", 0x8), ("Suspense", 0x4), ("Puzzle", 0x20))
OUTDOORS, GLYPH, FORGE, BATTLE = 0x2, 0x200, 0x100, 0x400
# the flags that choose a piece of the theme, then the others with a known meaning
PIECES = ((OUTDOORS, "Outdoors"), (GLYPH, "Glyph room"), (FORGE, "Forge"), (BATTLE, "Boss battle"), (0x4000, "Second piece"))
NAMES = PIECES + ((0x40, "Always day"), (0x80, "Always night"), (0x2000, "The clock stops"), (0x1, "Under water"))
# flag -> its piece, and the themes that have one
WITH_PIECE = {GLYPH: ("glyph", ("ct", "ml", "sk", "sn", "st", "uw")), FORGE: ("forge", ("al",)),
              BATTLE: ("battle", ("al", "ch", "kn", "pl", "sk", "uc", "wc"))}

Lamps = List[List[int]]


@dataclass
class Settings:
    theme: str                              # "": the room has no music of its own. A prototype before July has a longer word
    flags: int
    raziel: Dict[str, Optional[Lamps]]      # realm -> his own light
    groups: Dict[str, List[Lamps]]          # realm -> the light of each group
    objects: List[List[int]]                # of each intro: its group in each realm
    background: Dict[str, tuple]
    day_light: List[tuple]                  # night, dawn, day, dusk. 4096 is full light
    day_background: List[tuple]


def mood(flags):
    """The name of the mood that the game takes. "" is the calm one, which has no flag."""
    return next((name for name, bit in MOODS if flags & bit), "")


def choose(flags, mood_name, pieces):
    """The flags with another mood and other pieces, by their names. All other flags stay."""
    if mood_name != mood(flags):
        flags = flags & ~sum(bit for _, bit in MOODS) | dict(MOODS).get(mood_name, 0)
    return flags & ~sum(bit for bit, _ in PIECES) | sum(bit for bit, name in PIECES if name in pieces)


def missing(theme, flags):
    """A line for each piece that the flags ask for and the theme does not have."""
    out = []
    for bit, (piece, themes) in WITH_PIECE.items():
        if flags & bit and theme in THEMES and theme not in themes:
            out.append("Only %s has a %s piece" % (THEMES[themes[0]], piece) if len(themes) == 1 else
                       "%s has no %s piece" % (THEMES[theme], piece))
    return out


def _lamps(unpack, at):
    ways, colours = unpack("9h", at), unpack("9h", at + 32)
    return [[*ways[3 * i:3 * i + 3], *colours[i::3]] for i in range(3)]


def _groups(d, at):
    head = d.ptr(at)
    count = d.s32(head + 4) if head is not None else 0
    if not count:
        return []
    first = d.ptr(head + 8)
    if first is None or not 0 < count <= (len(d) - first) // SIZEOF_LIGHTGROUP:
        raise ValueError("%d groups" % count)
    return [_lamps(d.unpack, first + SIZEOF_LIGHTGROUP * i) for i in range(count)]


def _raziel(d, at):
    own = d.ptr(at)
    return None if own is None else _lamps(d.unpack, own)


def _theme(d):
    at = d.ptr(THEME)
    if at is None:
        return ""
    if at >= len(d):
        raise ValueError("0x%x is outside the file" % at)
    return d.cstr(at, 16)


def room(level, program=b""):
    """The settings of a level (level.Level) that apply() changes. The level editor also needs the rooms behind its
    doorways, and the light that the game's `program` has."""
    intros, own = level.terrain.intros, level.worldName.lower()
    s = read(level.drm, [i.offset for i in intros])
    behind = dict.fromkeys(p.dest_unit.lower() for p in level.terrain.portals)
    return {"theme": s.theme, "flags": s.flags, "raziel": s.raziel, "groups": s.groups,
            "objects": {str(i.UniqueID): numbers for i, numbers in zip(intros, s.objects)},
            "doorways": [unit for unit in behind if unit != own], "game_light": game_light(program)}


def apply(level, settings):
    """Write settings of room() into a level. Only what is there and differs changes: returns whether anything did."""
    d = level.drm
    before, old = d.to_bytes(), read(d)
    new = {**vars(old), **settings}
    if new["flags"] != old.flags:
        d.pack("I", FLAGS, new["flags"])
    if new["theme"] != old.theme:
        _set_theme(d, new["theme"], old.theme)
    raziel = {**old.raziel, **new["raziel"]}
    for i, realm in enumerate(REALMS):
        _set_lights(d, RAZIEL[i], *([x[realm]] if x[realm] else [] for x in (old.raziel, raziel)))
        _set_groups(d, LISTS[i], old.groups[realm], new["groups"].get(realm, old.groups[realm]))
    # without spectral groups the game takes the number of the material realm there
    follow = not old.groups["spectral"] and new["groups"].get("spectral")
    for uid, at in {i.UniqueID: i.offset for i in level.terrain.intros}.items():
        now, = _object_groups(d, [at])
        numbers = settings.get("objects", {}).get(str(uid), now[:1] * 2 if follow else now)
        for k, number in zip(INTRO_GROUPS, numbers):
            d.body[at + k] = number
    return d.to_bytes() != before


def _set_groups(d, field, old, new):
    if len(new) < len(old):
        raise ValueError("%d groups, the room has %d: scripts can use the number of each" % (len(new), len(old)))
    if new == old:
        return
    if d.ptr(field) is None:
        d.set_ptr(field, d.append(bytes(SIZEOF_LIGHTLIST)))
    _set_lights(d, d.ptr(field) + 8, old, new)
    d.pack("i", d.ptr(field) + 4, len(new))


def _set_lights(d, field, old, new):
    """The LightGroups that the pointer at `field` leads to. More than before go to the end of the file."""
    if new == old:
        return
    if not new:
        d.set_ptr(field, None)
        return
    size = SIZEOF_LIGHTGROUP * len(new)
    at = _own(d, field, size) if len(new) == len(old) else None
    if at is None:
        at = d.append(bytes(size))
        d.set_ptr(field, at)
    for i, lamps in enumerate(new):
        d.pack("9h", at + SIZEOF_LIGHTGROUP * i, *(n for lamp in lamps for n in lamp[:3]))
        d.pack("9h", at + SIZEOF_LIGHTGROUP * i + 32, *(lamp[3 + c] for c in range(3) for lamp in lamps))


def _set_theme(d, theme, old):
    if not theme:
        d.set_ptr(THEME, None)          # the text stays in the file. Nothing uses it
        return
    text = theme.encode() + b"\0"
    at = _own(d, THEME, len(text)) if len(old) >= len(theme) else None
    if at is None:
        d.set_ptr(THEME, d.append(text))
    else:
        d.body[at:at + len(text)] = text


def _own(d, field, size):
    """Where the pointer at `field` leads to, or None when another pointer leads into these bytes: they must stay."""
    at = d.ptr(field)
    others = (d.ptr(r) for r in d.reloc if r != field)
    return None if at is None or any(at <= to < at + size for to in others) else at


def _object_groups(d, intros):
    return [[d.body[at + k] for k in INTRO_GROUPS] for at in intros]


def read(d, intros=(), problems=None):
    """The Settings of a level (drm.Drm). `intros`: the offsets of its objects. What cannot be read is as in a room
    without it, with a line in `problems`. Without that list it is an error."""
    def part(what, otherwise, f, *args):
        try:
            return f(*args)
        except BROKEN as e:
            if problems is None:
                raise ValueError("%s: %s" % (what, e)) from e
            problems.append("%s: %s" % (what, e))
            return otherwise

    theme = part("music", "", _theme, d)
    flags, = part("room flags", (0,), d.unpack, "I", FLAGS)
    raziel, groups, background = {}, {}, {}
    for i, realm in enumerate(REALMS):
        groups[realm] = part("lights", [], _groups, d, LISTS[i])
        raziel[realm] = part("Raziel's light", None, _raziel, d, RAZIEL[i])
        background[realm] = part("background", (0, 0, 0), d.unpack, "3B", BACKGROUND[i])
    day = part("colours of the day", (4096,) * 12 + (0,) * 12, d.unpack, "12h12B", DAY)
    day = [day[k:k + 3] for k in range(0, 24, 3)]
    return Settings(theme, flags, raziel, groups, part("lights of the objects", [], _object_groups, d, intros),
                    background, day[:4], day[4:])


def game_light(program):
    """The lamps that the game takes when a room has no group with that number, or None. They are in its program:
    three lamps of one grey, each with a length of about one, and zeros behind the colours."""
    for m in re.finditer(rb"(?=((?!\0\0)..)\1{8}\0{14})", program, re.S):
        at = m.start() - 32
        if at >= 0 and at % 4 == 0:
            lamps = _lamps(lambda fmt, o: struct.unpack_from("<" + fmt, program, o), at)
            if all(abs(math.hypot(*lamp[:3]) - 4096) < 400 for lamp in lamps):
                return lamps
    return None


def light_of(settings, realm, numbers=None):
    """(the lamps that the game takes, the number of their group) for Raziel, or for an object: `numbers` has its group in
    each realm. The number is None for a light of Raziel's own. The lamps are None when there is no such group. A realm
    without groups has those of the material realm."""
    if numbers is None and settings.raziel[realm]:
        return settings.raziel[realm], None
    if not settings.groups[realm]:
        realm = REALMS[0]
    n, groups = (numbers or (0, 0))[REALMS.index(realm)], settings.groups[realm]
    return groups[n] if n < len(groups) else None, n
