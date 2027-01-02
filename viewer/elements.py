"""What is in a room, for lists, labels, picking and an inspector.

Every kind of thing is an Element. So a new kind needs only a reader here, and a
name and a colour in the clients. KINDS has them all:

    portal    doorways                    marker    places for scripts
    trigger   zones and moments           sound     sounds with a place
    climb     climbable walls (walls.py)  plan      places for enemies
    gate      spectral gates (walls.py)   group     faces that scripts can move
    event     scripts (scripts.py)        effect    faces whose light or places move
    object    enemies and things          camkey    old camera places: from April on
    campath   camera paths                          nothing in the game reads them

* `key` names it within the room ("object:4584"). It stays the same while the
  room's data does. The key of a thing in another room is "<unit>/<key>", and
  "<unit>/" is that room. find() is the way back from a key to its element.
* `name` and `number` are what a thing of another build has in common with it
  (compare.py). UniqueIDs are not: each build gave its own.
* `place` is where it stands, `shape` its triangles, `path` the places of its
  keys, `box` two corners. Each of them can be None. `outline` has the edges
  around the shape: two corners each, counted through its triangles.
* `realm` is where the game has it. A thing of one realm has its places in both.
* `weak` says why the game's rules leave no use for it.
* `links` are keys, in both directions: link() is the only way to make one.
* `props` are for reading. A value that has no known meaning is there as a
  number. Nothing that the file has is left out without a word in
  Room.problems.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import analyze
import roomsettings
import units

from . import scripts, signals, walls
from .scripts import BROKEN, MOMENTS

Point = Tuple[int, int, int]
KINDS = ("portal", "trigger", "climb", "gate", "event", "object", "campath", "marker", "sound", "plan", "group", "effect",
         "camkey")
OWN_KINDS = {"marker", "campath"}                   # intros that are not objects
# the level's own triggers: their pointer in it, their number for a script (or a word of ours), and their name
OWN_TRIGGERS = [(at, n, MOMENTS[n]) for at, n in ((0x74, -1), (0xB4, -2), (0xB8, -3), (0xBC, -4), (0xC0, -5))] + \
    [(0xC4, "water in", "Into the water"), (0xC8, "water out", "Out of the water")]
EFFECT = 0x3C           # size of an effect
MOVES = 8               # flag of an effect: it moves its vertices. The others change their light


@dataclass
class Element:
    kind: str
    key: str
    label: str
    offset: Optional[int]                   # in the body of the level's file
    name: str = ""
    number: Optional[int] = 0               # None: it has none that another build could share
    realm: str = "both"                     # "material", "spectral" or "both"
    place: Optional[Point] = None
    spectral_place: Optional[Point] = None  # only when it stands elsewhere there
    turn: int = 0                           # about the vertical axis, 4096 to a full turn
    shape: Optional[List[Tuple[Point, Point, Point]]] = None
    spectral_shape: Optional[List[Tuple[Point, Point, Point]]] = None       # only when it is another one there
    outline: List[Tuple[int, int]] = field(default_factory=list)
    path: Optional[List[Point]] = None
    box: Optional[Tuple[Point, Point]] = None
    spectral_box: Optional[Tuple[Point, Point]] = None      # only when it is another one there
    script: str = ""
    weak: Tuple[str, ...] = ()
    props: dict = field(default_factory=dict)
    links: List[str] = field(default_factory=list)

    def place_in(self, realm):
        return self.spectral_place if realm == "spectral" and self.spectral_place else self.place

    def shape_in(self, realm):
        return self.spectral_shape if realm == "spectral" and self.spectral_shape else self.shape


def link(a, b):
    """Join two elements of one room, both ways."""
    if a is b:
        return
    for x, y in ((a, b), (b, a)):
        if y.key not in x.links:
            x.links.append(y.key)


def find(elements, key):
    """The element with a key, or None. A script of another room knows only a number: "object" can be a path, a
    marker or a sound there, and "trigger" a doorway."""
    found = next((e for e in elements if e.key == key), None)
    kind, _, number = key.partition(":")
    if found is None and kind == "object":
        return next((e for e in elements if str(e.props.get("UniqueID")) == number), None)
    if found is None and kind == "trigger":
        return next((e for e in elements if e.key == "portal:" + number), None)
    return found


def _unique(elements):
    """Two things with one number: the later ones get "~2", "~3"..."""
    seen = {}
    for e in elements:
        n = seen[e.key] = seen.get(e.key, 0) + 1
        if n > 1:
            e.key += "~%d" % n
    return elements


def _box(points):
    """((the lowest corner), (the highest one)), or None without a point."""
    return tuple(zip(*((min(c), max(c)) for c in zip(*points)))) or None


def _middle(points):
    lo, hi = _box(points)
    return tuple((a + b) // 2 for a, b in zip(lo, hi))


def _boxes(places, vertices, offset):
    """place, box and spectral_box of an Element around some vertices. `places`: of all vertices, in both realms."""
    material, spectral = (_box([tuple(a + b for a, b in zip(p[v], offset)) for v in vertices]) for p in places)
    return dict(place=_middle(material) if material else None, box=material,
                spectral_box=spectral if spectral != material else None)


def _structs(d, count_at, size, what, make, problems):
    """An element from `make(offset)` for each struct of a list: its count is at `count_at`, its pointer behind it."""
    out = []
    try:
        count, first = d.s32(count_at), d.ptr(count_at + 4)
        if count and first is None or not 0 <= count <= (len(d) - (first or 0)) // size:
            raise ValueError("%d of them" % count)
    except BROKEN as e:
        problems.append("%s: %s" % (what, e))
        return out
    for i in range(count):
        try:
            out.append(make(first + i * size))
        except BROKEN as e:
            problems.append("%s: number %d: %s" % (what, i, e))
    return out


# --- doorways and triggers ----------------------------------------------------

def _lists(level, table, problems):
    """[(offset, [(kind, offset of its data)], [faces])] of the lists of signals: those that a face
    leads to, by the first face, then the others."""
    d, faces, out = level.drm, {}, []
    for face, at in units.signal_faces(level):
        faces.setdefault(at, []).append(face)
    for at, mine in faces.items():
        try:
            out.append((at, signals.read(d, at, table)[0], mine))
        except BROKEN as e:
            problems.extend("face %d: signal at 0x%x: %s" % (face, at, e) for face in mine)
    try:
        at, end = d.ptr(0xD0), d.ptr(0xD4)
        while at is not None and end is not None and at < end:
            found, after = signals.read(d, at, table)
            if at not in faces:
                out.append((at, found, []))
            at = after
    except BROKEN as e:
        problems.append("trigger lists: at 0x%x: %s" % (at or 0, e))
    return out


def _corners(level, face, offsets):
    t = level.terrain
    f, o = t.faces[face], offsets[face]
    return tuple((v.x + o[0], v.y + o[1], v.z + o[2]) for v in (t.vertices[i] for i in (f.v0, f.v1, f.v2)))


def _zone(level, faces, offsets):
    """place and shape of the faces that a character crosses."""
    shape = [_corners(level, f, offsets) for f in faces]
    return dict(place=_middle([c for tri in shape for c in tri]), shape=shape) if shape else {}


def portals(level, offsets, lists, table):
    """Doorways: the records that the game joins rooms by, with the faces that
    a character crosses. Signals that lead to a room without a record count too.
    Returns also [(element, its other signals)]."""
    d, t, by_door = level.drm, level.terrain, {}
    for at, found, faces in lists:
        for kind, p in found:
            if kind == table.stream:
                door = by_door.setdefault((d.s32(p), d.cstr(p + 8, 16)), (at, [], []))
                door[1].extend(faces)
                door[2].extend(s for s in found if s[0] != table.stream)
    base, out, fires = t.ptrs["StreamUnits"], [], []
    for i, p in enumerate(t.portals):
        _, faces, more = by_door.pop((p.MSignalID, p.tolevelname), (0, [], []))
        quad = [tuple(p.t1), tuple(p.t2)]
        out.append(Element(
            "portal", "portal:%d" % p.MSignalID, "Doorway to " + p.tolevelname,
            base + 4 + i * units.SIZEOF_PORTAL, p.dest_unit.lower(), p.MSignalID, place=_middle([c for tri in quad for c in tri]),
            shape=[_corners(level, f, offsets) for f in faces] or quad,
            props={"Leads to": p.tolevelname, "Signal": p.MSignalID, "Stream ID": p.streamID,
                   "Flags": p.flags & 0xFFFF, "Trigger faces": len(faces)}))
        if p.dest_unit and p.dest_signal is not None:
            out[-1].links.append("%s/portal:%d" % (p.dest_unit.lower(), p.dest_signal))
        fires.append((out[-1], more))
    for (number, name), (at, faces, more) in by_door.items():
        out.append(Element(
            "portal", "portal:%d" % number, "Doorway to %s (no record)" % name, at, name.split(",")[0].lower(), number,
            props={"Leads to": name, "Signal": number, "Trigger faces": len(faces)}, **_zone(level, faces, offsets)))
        fires.append((out[-1], more))
    return out, fires


def triggers(level, offsets, lists, table, used):
    """Zones that a script asks for, and the game's own moments: those that the level has a list for, and those in
    `used`. Returns also [(element, its signals)]."""
    d, own, out, fires = level.drm, {}, [], []
    for at, number, name in OWN_TRIGGERS:
        if d.is_ptr(at) or number in used:
            own[number] = Element("trigger", "trigger:%s" % number, name, d.ptr(at) if d.is_ptr(at) else None, name,
                                  props={"Number": number, "Fires": ()})
    of_level = {e.offset: e for e in own.values()}
    for at, found, faces in lists:
        if any(kind == table.stream for kind, _ in found):
            continue
        if at not in of_level:
            number = d.s16(at + 4)
            out.append(Element("trigger", "trigger:%d" % number, "Trigger %d" % number, at, "", number,
                               props={"Number": number, "Faces": len(faces), "Flags": d.s16(at + 6)},
                               **_zone(level, faces, offsets)))
            fires.append((out[-1], found))
        else:       # two moments can share a list
            fires += [(e, found) for e in own.values() if e.offset == at]
    return out + list(own.values()), fires


# --- objects, paths and markers -----------------------------------------------

def _path(d, at):
    """(places of the keys or None, props) of a MultiSpline: its splines are for place, turn, size and colour."""
    path, props = None, {}
    for i, what in enumerate(("Path", "Turn", "Size", "Colour")):
        if not d.is_ptr(at + 4 * i):
            continue
        spline = d.ptr(at + 4 * i)
        first, count = d.ptr(spline), d.s16(spline + 4)
        props[what + " keys"] = count
        if what == "Path":
            keys = [d.unpack("4h", first + 32 * k) for k in range(count)]
            path = [k[1:] for k in keys]
            props["Path frames"], props["Path flags"] = sum(k[0] for k in keys), d.body[spline + 7]
    return path, props


def objects(level, problems):
    """What the room places: enemies, things, Raziel's start, and the paths and markers of scripts."""
    out, d = [], level.drm
    for it in level.terrain.intros:
        moved = tuple(a + b for a, b in zip(it.position, it.spectralPosition))
        kind = it.name.lower() if it.name.lower() in OWN_KINDS else "object"
        out.append(Element(
            kind, "%s:%d" % (kind, it.UniqueID), "%s #%d" % (it.name, it.intronum), it.offset,
            it.name.lower(), it.intronum, place=it.position, spectral_place=moved if moved != it.position else None, turn=it.rotation[2],
            props={"Type": it.name, "Number": it.intronum, "UniqueID": it.UniqueID, "Turn": it.rotation,
                   "Flags": it.flags & 0xFFFFFFFF, "Reach": it.maxRad, "Mesh colour": it.meshColor & 0xFFFF,
                   "Light group": d.body[it.offset + roomsettings.INTRO_GROUPS[0]], "Spectral light group": it.specturalLightGroup, "Own data": it.has_data}))
        if it.has_multiSpline:
            try:
                out[-1].path, more = _path(d, d.ptr(it.offset + 0x38))
                out[-1].props.update(more)
            except BROKEN as e:
                problems.append("%s: its path cannot be read: %s" % (out[-1].label, e))
    return out


def sounds(level, problems):
    d = level.drm

    def make(at):
        data, (uid,) = d.ptr(at), d.unpack("i", at + 4)
        count = d.body[data + 2] if data is not None and d.body[data:data + 2] == b"\xBE\xEF" else 0
        return Element("sound", "sound:%d" % uid, "Sound %d" % uid, at, "", None, place=d.unpack("3h", at + 0x14),
                       props={"UniqueID": uid, "Sounds": count, "Lives in one place": d.s32(at + 0x1C),
                              "In spectral": d.s32(at + 0x20)})
    return _structs(d, 0xE8, 0x24, "sounds", make, problems)


def plan_markers(level, problems):
    """Places that enemies find their way by."""
    d = level.drm

    def make(at):
        *place, number = d.unpack("4h", at)
        return Element("plan", "plan:%d" % number, "Plan marker %d" % number, at, "", number, place=tuple(place),
                       props={"Number": number})
    return _structs(d, 0xE0, 8, "plan markers", make, problems)


def camera_keys(level, problems):
    d = level.drm

    def make(at):
        k = d.unpack("12h", at)
        return Element("camkey", "camkey:%d" % k[3], "Camera key %d" % k[3], at, "", None, place=k[:3],
                       path=[k[:3], k[8:11]], props={"Number": k[3], "Turn": k[4:7], "Flags": k[7]})
    return _structs(d, 0x58, 0x18, "camera keys", make, problems)


# --- faces that change --------------------------------------------------------

def groups(level, owner, places):
    """The groups of faces that a script can move or hide."""
    t, faces, out = level.terrain, {}, []
    for face, tree in enumerate(owner):
        faces.setdefault(tree, []).append(t.faces[face])
    for tree in t.trees:
        if tree.ID > 0:
            mine = faces.get(tree.index, [])
            vertices = {v for f in mine for v in (f.v0, f.v1, f.v2) if v < t.numVertices}
            out.append(Element(
                "group", "group:%d" % tree.ID, "Moving group %d" % tree.ID, t.ptrs["BSPTreeArray"] + 0x24 * tree.index,
                "", tree.ID,
                props={"Number": tree.ID, "Faces": len(mine), "Flags": tree.flags & 0xFFFF, "Spline": tree.splineID},
                **_boxes(places, vertices, tree.globalOffset)))
    return out


def marked(level, owner, offsets, places, moving):
    """The climbable walls and the spectral gates. Returns also [(element, what it belongs to)]: its moving group, and
    the marked parts that touch it. A floor below a wall is of no use to start on, but he can perhaps crawl there."""
    t, out = level.terrain, []
    parts, touching = walls.read(level, owner, offsets, places)
    for p in parts:
        mark, (shape, other) = walls.MARKS[p.kind], p.shapes
        place, there = (_middle([c for three in s for c in three]) for s in p.shapes)
        props = {"Ability": mark.ability, "Realm": mark.realm.capitalize() + " only", "Size": p.size,
                 "Marked faces": len(p.faces), "Texture flag": hex(mark.flag)}
        if p.weak:
            props["Of no use"] = p.weak
        out.append(Element(
            p.kind, "%s:%d" % (p.kind, p.faces[0]), "%s, %d x %d" % (p.name, *p.size),
            t.ptrs["StartTextureList"] + t.faces[p.faces[0]].textoff, "", None, mark.realm, place,
            there if there != place else None, shape=shape, spectral_shape=other if other != shape else None,
            outline=p.outline, weak=p.weak, props=props))
    belongs = [(i, e) for i, p in enumerate(parts) for e in moving if e.number == p.group] + [(a, out[b]) for a, b in touching]
    return out, [(out[i], e) for i, e in sorted(belongs, key=lambda x: x[0])]       # the order that the Inspector shows


def effects(level, places, problems):
    """Water, torches and the like: vertices whose places or light move all the time."""
    d, t = level.drm, level.terrain

    def make(at):
        flags, tree = d.unpack("Hh", at)
        name = d.cstr(d.ptr(at + 0x38), 16) if d.is_ptr(at + 0x38) else ""      # the E3 demo's have none
        number = 0 if name else (at - d.ptr(0xC)) // EFFECT
        count, size = d.s32(at + 0x28), 10 if flags & MOVES else 4
        if not 0 <= count <= len(d) // size:
            raise ValueError("%d vertices" % count)
        first, vertices = d.ptr(at + 0x2C), []
        if first is not None:
            vertices = [d.s16(first + size * i) for i in range(count)]
        between, more = d.s32(at + 0x30), d.ptr(at + 0x34)
        if more is not None and 0 <= between <= len(d) // 8:        # vertices between two of them
            vertices += [d.s16(more + 8 * i) for i in range(between)]
        if any(not 0 <= v < t.numVertices for v in vertices):
            raise ValueError("%s names a vertex that is not there" % (name or "it"))
        offset = t.trees[tree].globalOffset if 0 <= tree < len(t.trees) else (0, 0, 0)
        return Element("effect", "effect:" + (name.lower() or str(number)), name or "Effect %d" % number, at, name.lower(), number, props={
            "Changes": "places" if flags & MOVES else "light", "Vertices": len(vertices), "Tables": d.s32(at + 0x1C),
            "Speed": d.s16(at + 0xA), "Reach": d.s16(at + 0x16), "Flags": flags}, **_boxes(places, vertices, offset))
    return _structs(d, 8, EFFECT, "effects", make, problems)


# --- all of them ----------------------------------------------------------------

def read(level, owner, offsets, source, problems, unit_name=None):
    """All elements of a room, by KINDS. `owner` and `offsets`: for each face, its group and how far that is moved.
    `source`: layouts.Source. `unit_name`: the name of a room from its number, for those that no doorway leads to."""
    d, table = level.drm, source.signals
    places = analyze.material_positions(level), analyze.spectral_positions(level)
    found = scripts.read(level, problems)
    used = {number for e in found for kind, number, unit in e.things
            if kind == scripts.TRIGGER and unit == level.streamUnitID}
    lists = _lists(level, table, problems)
    (doors, also), (zones, fires) = portals(level, offsets, lists, table), triggers(level, offsets, lists, table, used)
    events = [Element("event", "event:%d" % e.number, "Event %d" % e.number, e.offset, "", e.number,
                      props={"Number": e.number, "Things": len(e.things), "Actions": len(e.actions)}) for e in found]
    moving = groups(level, owner, places)
    climbs, belongs = marked(level, owner, offsets, places, moving)
    out = doors + zones + climbs + events + objects(level, problems) + sounds(level, problems) + \
        plan_markers(level, problems) + moving + effects(level, places, problems) + camera_keys(level, problems)
    out = _unique(sorted(out, key=lambda e: KINDS.index(e.kind)))
    for a, b in belongs:
        link(a, b)
    for e in out:
        e.offset = None if e.offset is None else source.origin(e.offset)
    by_offset, by_key = {e.offset: e for e in out if e.offset is not None}, {e.key: e for e in out}

    def pointed(at):
        e = by_offset.get(source.origin(at))
        return e.label if e else hex(source.origin(at) or 0)
    for e, mine in fires + [(e, more) for e, more in also if more]:
        e.props["Fires"] = tuple(signals.text(d, kind, p, table, pointed) for kind, p in mine)
        for at in (at for kind, p in mine for at in signals.pointers(d, kind, p, table)):
            if source.origin(at) in by_offset:
                link(e, by_offset[source.origin(at)])

    behind = {p.streamID: p.dest_unit.lower() for p in level.terrain.portals if p.dest_unit}
    for raw, e in zip(found, events):
        texts, keys, lost = scripts.names(raw, out, level, lambda n: behind.get(n) or unit_name and unit_name(n))
        e.script = scripts.text(raw, texts)
        for key in keys:
            if key in by_key:
                link(e, by_key[key])
            elif key not in e.links:
                e.links.append(key)
        if lost:
            e.props["Not found"] = tuple(lost)
    return out
