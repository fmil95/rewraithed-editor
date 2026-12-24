"""The animations of a character (characters.py), and its pose at any time of one.

An object has a list of clips. A clip has a value for each key, a fixed time
apart, for the turn, the size and the place of each bone. A value that does not
change is left out, and three ways of packing save the rest (_tracks). An entry
of the list can also name another object and the number of a clip there. Hunters
and villagers use the clips of "human", which has no body of its own.

pose() gives what the game shows between two keys (ANIMG2.c): each value goes
straight to that of the next key, an angle the short way. Two things are not as
one expects. The first bone does not do that, it jumps from key to key. And its
place is no place, but how far the character goes until the next key.

The numbers are other ones in each build. pairs() finds the same animation in two of them.

No clip has a name. But a monster's data tells which one its code plays when it
walks, attacks or dies: names() reads that. Raziel's are in his code only.

The structs are those of the game (TYPES.h: G2AnimKeylist, ObjectOwnerInfo,
MonsterAttributes, MonsterAnim), and for the prototypes those of their own
symbols. The mark of a character's data tells which ones it has.
"""

import hashlib
from dataclasses import dataclass
from typing import List, Tuple

import numpy as np

from drm import Drm

from . import characters
from .characters import CLIPS, DATA, CharacterError
from .elements import BROKEN
from .sources import BuildError

LIST = 0x10                     # of an Object: its clips
BORROWED = 0x0FACE0FF           # the first word of an entry that names a clip of another object
SECTIONS = 3                    # parts of a body that can play different clips: the game has no more
MOST_KEYS = 1024                # a damaged count must not fill the memory
RAW, SAME, IN_STEPS, IN_LINES, RAW_TOO = 0, 0x20, 0x40, 0x60, 0xE0       # kinds of a track (_tracks)
FULL = 4096                     # a full turn, and a bone's own size

# what the code of the monsters plays a clip for, in the order of its list (MONSTER_ANIM_...)
STANCE = "Stance"
ROLES = ("Hit", "Hit, second", "Walk", "Run", "Grabbed", "Stunned", "Jumps forward", "Jumps back", "Jumps left", "Jumps right",
         STANCE, "Stance, hurt", "Stunned, recovers", "Impaled", "Struggles", "Breaks free", "Thrown", "Hits a wall",
         "Lands on its feet", "Falls", "Breaks the fall", "Lands, spinning", "Dies impaled", "Gets up", "Dies", "Dies by a spear",
         "Surprised", "Agony", "Pupates", "Notices you", "Drinks a soul", "Impaled on a wall", "Impaled on the floor",
         "Soul leaves, on the ground", "Soul leaves, on a wall", "Soul leaves, on the floor", "Falls over", "Embraces", "Shoves",
         "Uses a switch", "Evades left", "Evades right", "Raises the alarm", "Deafened", "Blinded", "Soul is drunk")


@dataclass(frozen=True)
class Tables:
    """Where a monster's data has its counts and its lists."""
    counts: int                 # of its kinds. Behind it: 2 attacks, 4 rows of clips, 5 idles
    lists: int                  # the pointer to its kinds. Behind it: 8 attacks, 0x10 rows, 0x14 idles
    sections: int               # in a kind: the count of the body's sections


BEFORE_JULY = Tables(0x2B, 0x34, 0x2A)
TABLES = {0xACE0005B: Tables(0x27, 0x30, 0x29), 0xACE0005C: BEFORE_JULY, 0xACE00060: BEFORE_JULY, 0xACE00062: BEFORE_JULY,
          0xACE00065: Tables(0x28, 0x30, 0x2A)}
FEBRUARY = {0xACE0005B, 0x00BB0628}         # the marks of February 4: another head of a clip, and of a borrowed one
ROW, ATTACK, IDLE = 16, 32, 4               # sizes
IN_ROW, IN_ATTACK = 12, 0x1B                # a clip for each section, and the attack's first row


@dataclass(frozen=True)
class Clip:
    number: int                 # in the character's list
    names: Tuple[str, ...]      # what its code plays it for. Empty: the data does not tell
    owner: str = ""             # the object that has it, if that is another one
    keys: int = 0
    step: int = 0               # ms from key to key
    length: int = 0             # ms
    problem: str = ""           # why it cannot be shown
    digest: str = ""            # of its packed values. Empty: it cannot be shown

    @property
    def label(self):
        return " / ".join(self.names[:2]) + "..." * (len(self.names) > 2) or "Animation %d" % self.number


@dataclass
class Moves:
    """The values of a clip."""
    step: int                   # ms from key to key
    values: np.ndarray          # (keys, bones, 9): turn, size and place, each x y z
    chain: List[Tuple[np.ndarray, np.ndarray]]      # (bones, their parents), from the root outwards

    @property
    def last(self):
        """The time of the last key, in ms."""
        return self.step * (len(self.values) - 1)


@dataclass(frozen=True)
class _Head:
    keys: int
    sections: int
    step: int
    tail: int                   # ms that the last key stays
    at: int                     # a pointer to the data of each section, then the flags


def _head(d, at, old):
    if old:
        keys, sections, frame, frames = d.unpack("H3B", at)
        return _Head(keys, sections, frame * frames, frame, at + 0x10)
    sections, tail, keys, step = d.unpack("BBxxHh", at)
    return _Head(keys, sections, step, tail, at + 0x14)


def _entry(d, number):
    """The place of an entry of the list."""
    first = d.ptr(LIST)
    at = d.ptr(first + 4 * number) if first is not None and 0 <= number < d.s16(CLIPS) else None
    if at is None:
        raise ValueError("there is no clip %d" % number)
    return at


class _Files:
    """A character's file, and those of the objects that it borrows from."""

    def __init__(self, build, character):
        self.build, self.rooms, self.others = build, character.rooms, {}
        self.own = self.read(character.name)
        self.old = characters.mark(self.own) in FEBRUARY

    def read(self, name):
        return Drm(characters.read(self.build, name, self.rooms))

    def owner(self, number):
        """(the name of the object that lends the clip or "", its number there)."""
        d, at = self.own, _entry(self.own, number)
        if d.unpack("I", at)[0] != BORROWED:
            return "", number
        if self.old:
            return d.cstr(d.ptr(at + 8), 16).lower(), d.s32(at + 4)
        return d.cstr(at + 6, 16).lower(), d.s16(at + 4)

    def find(self, number):
        """(the file that has a clip, its _Head)."""
        name, its = self.owner(number)
        d = self.own
        if name:
            if name not in self.others:
                self.others[name] = self.read(name)
            d = self.others[name]
        at = _entry(d, its)
        head = _head(d, at, self.old)       # of one that is borrowed again it makes no sense: that is refused below
        if not 0 < head.keys <= MOST_KEYS or not 0 < head.sections <= SECTIONS or head.step <= 0 and head.keys > 1:
            raise ValueError("%d keys, %d sections, %d ms" % (head.keys, head.sections, head.step))
        return d, head


def names(d):
    """{number of a clip: (what the code plays it for)}. Empty for a character that is no monster. The first kind of a
    monster (young, adult...) tells it: the others use the same clips.

    A monster has a clip for each role, also for what it never does: there it is the stance. So a stance is called
    nothing else. And a clip is called after an idle or after the arms only if it has no name of its own."""
    tables = TABLES.get(characters.mark(d))
    if tables is None:
        return {}
    data = d.ptr(DATA)
    attacks, rows, idles = (d.unpack("b", data + tables.counts + i)[0] for i in (2, 4, 5))
    kinds, attack, row, idle = (d.ptr(data + tables.lists + i) for i in (0, 8, 0x10, 0x14))
    kind = d.ptr(kinds)
    sections = min(max(d.body[kind + tables.sections], 1), SECTIONS)
    does = list(zip(d.unpack("%db" % len(ROLES), d.ptr(kind)), ROLES))
    does += [(d.unpack("b", attack + ATTACK * i + IN_ATTACK)[0], "Attack %d" % (i + 1)) for i in range(attacks)]
    rests = [(d.unpack("b", idle + IDLE * i)[0], "Idle %d" % (i + 1)) for i in range(idles)]

    own, idle_ones, arms = {}, {}, {}
    for found, roles in ((own, does), (idle_ones, rests)):
        for number, name in roles:
            if 0 <= number < rows:
                legs, *others = d.unpack("%db" % sections, row + ROW * number + IN_ROW)
                found.setdefault(legs, []).append(name)
                for clip in set(others):
                    arms.setdefault(clip, []).append(name + ", arms")
    out = {**arms, **idle_ones, **own}
    return {clip: (STANCE,) if STANCE in mine else tuple(mine) for clip, mine in out.items() if clip >= 0}


def clips(build, character):
    """The Clips of a characters.Character: first those with a name, then the others."""
    try:
        files = _Files(build, character)
    except BROKEN + (BuildError, OSError) as e:
        raise CharacterError(str(e)) from e
    try:
        known = names(files.own)
    except BROKEN:              # numbers instead of names: that is no reason to show nothing
        known = {}
    out = []
    for number in range(character.clips):
        mine, owner = known.get(number, ()), ""
        try:
            owner = files.owner(number)[0]
            d, head = files.find(number)
            digest = hashlib.sha1(b"%d %d" % (head.keys, head.step))
            for bone, value, _, words in _tracks(d, head, character.bones):     # a damaged one says so here, not when it is clicked
                digest.update(b" %d %d " % (bone, value))
                digest.update(words)
            out.append(Clip(number, mine, owner, head.keys, head.step, head.step * (head.keys - 1) + head.tail,
                            digest=digest.hexdigest()))
        except BROKEN + (BuildError, OSError) as e:
            out.append(Clip(number, mine, owner, problem=str(e)))
    return sorted(out, key=lambda c: not c.names)


def pairs(first, second):
    """The same animations in two versions of a character, from their clips(): [(Clip, Clip)], with None for one that the
    other version lacks. In the order of `second`, then those that only `first` has.

    The same values go first, then the same names, then the same number. Neither names nor numbers are enough: Raziel has
    no names, and his numbers change. A number says nothing about two that have other names: a walk is no attack."""
    twin, left = {}, {c.number: c for c in first}

    def take(c, other):
        twin[c.number] = left.pop(other.number)

    for alike in (lambda c: c.digest and (c.digest, c.number), lambda c: c.digest and (c.digest, c.names), lambda c: c.digest,
                  lambda c: c.names, lambda c: c.names[:1]):
        found = {}
        for c in left.values():
            found.setdefault(alike(c), []).append(c)
        for c in second:
            if c.number not in twin and alike(c) and found.get(alike(c)):
                take(c, found[alike(c)].pop(0))
    for c in second:
        if c.number not in twin and c.number in left and not (c.names and left[c.number].names):
            take(c, left[c.number])
    return [(twin.get(c.number), c) for c in second] + [(c, None) for c in left.values()]


def load(build, character, number, model, keys=MOST_KEYS):
    """The Moves of a clip, for a characters.Model with all bones of the character. `keys`: only the first ones."""
    try:
        files = _Files(build, character)
        d, head = files.find(number)
        return Moves(max(head.step, 1), _values(d, head, model.places, keys), _chain(model.parents))
    except BROKEN + (BuildError, OSError) as e:
        raise CharacterError("%s (%s), animation %d cannot be read: %s" % (character.name, build.name, number, e)) from e


def _chain(parents):
    """The bones as far from the root as each other are one step: pose() turns them together."""
    depth = []
    for i, parent in enumerate(parents):
        depth.append(depth[parent] + 1 if 0 <= parent < i else 0)
    depth, parents = np.array(depth, int), np.array(parents, int)
    return [(mine, parents[mine]) for mine in (np.flatnonzero(depth == n) for n in range(1, max(depth, default=0) + 1))]


def _tracks(d, head, bones):
    """(bone, which of its 9 values, the kind of its track, the words of the track) for each value that changes. The
    tracks are one behind the other, and each section begins where the one before it ends. So the bones of a section
    do not matter."""
    # one bit for each value. The first byte tells which of turn, size and place have such bits at all
    flags, width = head.at + 4 * head.sections, 3 * bones + 7 & ~7
    kinds = [kind for kind in range(3) if d.body[flags] >> kind & 1]
    size = 1 + len(kinds) * width // 8
    if flags + size > len(d.body):
        raise ValueError("its flags are outside the file")
    bits = int.from_bytes(d.body[flags + 1:flags + size], "little")
    at = d.ptr(head.at)
    if at is None or at & 1:
        raise ValueError("it has no data")
    at, keys = at // 2, head.keys
    words = memoryview(d.body)[:len(d.body) & ~1].cast("H")
    for bone in range(bones):
        for i, kind in enumerate(kinds):
            for axis in range(3):
                if not bits >> i * width + 3 * bone + axis & 1:
                    continue
                how = words[at] >> 8 & 0xE0
                if how in (RAW, RAW_TOO):
                    end = at + keys
                elif how == SAME:
                    end = at + 2
                elif how == IN_STEPS:
                    end = at + 2 + (keys + 3 >> 2)
                elif how == IN_LINES:
                    end = at + 1 + (words[at] & 0xFFF)
                else:
                    raise ValueError("a track of the kind 0x%x" % how)
                if end > len(words):
                    raise ValueError("a track goes past the end of the file")
                yield bone, 3 * kind + axis, how, words[at:end]
                at = end


def _values(d, head, places, most):
    keys = min(head.keys, most)
    values = np.zeros((keys, len(places), 9), int)
    values[..., 3:6], values[..., 6:] = FULL, places
    for bone, value, how, words in _tracks(d, head, len(places)):
        if how == SAME:
            values[:, bone, value] = _signed(words[1])
        elif how == IN_STEPS:
            values[:, bone, value] = _steps(words, keys)
        elif how == IN_LINES:
            values[:, bone, value] = _lines(words[1:], keys)
        else:
            values[:, bone, value] = _signed(np.array(words[:keys], int))
    return values


# how the steps of a packed track change (ANIMG2.c). The game's table is not a smooth one: it goes back once
STEPS = (7, 8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 22, 24, 26, 29, 32, 35, 38, 41, 45, 49, 53, 57, 62, 67, 72, 79, 85, 91, 97, 104, 111,
         118, 126, 107, 115, 124, 133, 142, 152, 162, 173, 184, 196, 208, 221, 234, 248, 262, 277, 293, 309, 326, 343, 361, 380, 400,
         421, 443, 466, 491, 518, 547, 579)
NEXT = (-1, -2, -1, -1, 1, 2, 4, 7)


def _signed(n):
    """16 bits, as the game keeps each value. For numbers and for arrays."""
    return (n + 0x8000 & 0xFFFF) - 0x8000


def _steps(words, keys):
    """4 bits for each key: how far from the one before, in steps that grow and shrink."""
    index, value, out = words[0] & 0xFF, _signed(words[1]), []
    for key in range(keys):
        bits = words[2 + (key >> 2)] >> 4 * (key & 3)
        step = STEPS[index]
        index = min(max(index + NEXT[bits & 7], 0), len(STEPS) - 1)
        change = (step >> 3) + (bits >> 2 & 1) * step + (bits >> 1 & 1) * (step >> 1) + (bits & 1) * ((step >> 2) + (step & 1))
        value = _signed(value - change if bits & 8 else value + change)
        out.append(value)
    return out


def _lines(words, keys):
    """Straight lines: 5 bits for the keys of each, 11 for how far it goes."""
    value, out, i, first = _signed(words[0]), [], 1, 0         # `first`: the key where the line begins
    for key in range(keys):
        length, way = words[i] >> 11, (words[i] + 0x400 & 0x7FF) - 0x400
        while first + length < key:
            first, value, i = first + length, value + way, i + 1
            length, way = words[i] >> 11, (words[i] + 0x400 & 0x7FF) - 0x400
        out.append(_signed(value + int(way * (key - first) / max(length, 1))))
    return out


def pose(moves, time, stay=True):
    """(the turn of each bone as a matrix, its place) at a time in ms, for Model.posed(). `stay`: the character does
    not go away from where it stands."""
    values, step = moves.values, moves.step
    time = min(max(time, 0), moves.last)
    key = int(time // step)
    now, part, way = values[key], int((time - key * step) * FULL / step), np.zeros(3)
    if part:                    # so there is a next key
        change = _signed(values[key + 1] - now)
        change[change >= FULL // 2] -= FULL
        change[change <= -FULL // 2] += FULL
        change[0] = 0
        now = _signed(now + (change * part >> 12))      # rounded as in the game: along an arm the difference grows
    if not stay:
        way = values[:key, 0, 6:].sum(0) + values[key, 0, 6:] * (part / FULL)
    x, y, z = now[:, :3].T * (2 * np.pi / FULL)
    turns = _about(2, z) @ _about(1, y) @ _about(0, x) * (now[:, None, 3:6] / FULL)
    places = now[:, 6:].astype(float)
    places[0] = way
    for bones, parents in moves.chain:
        places[bones] = np.einsum("nij,nj->ni", turns[parents], places[bones]) + places[parents]
        turns[bones] = turns[parents] @ turns[bones]
    return turns, places


def _about(axis, angles):
    """A matrix for each angle about an axis."""
    a, b = [i for i in range(3) if i != axis]
    if axis == 1:
        a, b = b, a
    out = np.zeros((len(angles), 3, 3))
    out[:, axis, axis] = 1
    out[:, a, a] = out[:, b, b] = np.cos(angles)
    out[:, b, a] = np.sin(angles)
    out[:, a, b] = -out[:, b, a]
    return out
