"""Two versions of one room: how far the room was moved, which faces and which elements are not the same.

Faces are the same when their three corners are at the same places. Another
texture or light does not count. Elements are matched by kind and name, then by
place, number and distance. What has no place (an event) is matched by its
number, then by an equal script. UniqueIDs are no help: each build has its own.
Climbable walls and gates have neither name nor number. Two of them are the same
only where they cover each other.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import List, Optional

import numpy as np

from .elements import KINDS, Element

CANDIDATES = 4          # moves that get a full count
LEAST = 2               # one equal face after a move is chance. Two agree with the doorways in the game's rooms
PAIRS = 6               # faces of one shape in the first room that a face of the second one is held against
SPAN = 1 << 20          # more than any coordinate after a move
ROUNDING = 1            # the prototypes' places are often one unit off: that is no move
# each build's own numbers, the name in other letters, and how a wall is cut into faces. _size has the sizes
NOT_COMPARED = {"UniqueID", "Stream ID", "Type", "Marked faces", "Size"}


@dataclass
class Offset:
    move: np.ndarray    # from the first room's places to the second one's
    common: int         # how many faces it makes the same. 0: nothing tells how the rooms belong together


@dataclass
class Faces:
    move: np.ndarray
    same: int
    first: np.ndarray   # mask over the first room's faces: those that the second one lacks
    second: np.ndarray  # mask over the second room's faces: those that are new
    kept: np.ndarray    # mask over the second room's faces: those that are the same


@dataclass
class Change:
    kind: str                       # "added", "removed", "moved" or "changed"
    first: Optional[Element]
    second: Optional[Element]
    what: List[str] = field(default_factory=list)       # what is other in the second one, as text

    @property
    def element(self):
        return self.second or self.first


def _compared(room):
    """The faces that count, as a mask: all but those that only fire signals."""
    faces = room.level.terrain.faces
    return np.array([not faces[i].attr & 0xC0 for i in room.face], bool)


def _corners(room, realm):
    return room.positions[realm][room.faces[_compared(room)]].astype("i8")


def _rows(a):
    """Rows of numbers as one value each, to sort and search them."""
    a = np.ascontiguousarray(a)
    return a.view([("", a.dtype)] * a.shape[1]).ravel()


def face_keys(corners):
    """One value for each face, whatever corner it starts with."""
    x, y, z = np.moveaxis(corners + SPAN // 2, -1, 0)
    return _rows(np.sort((x * SPAN + y) * SPAN + z, 1))


def in_both(a, b):
    """Masks over two lists of values: those that the other list has too. A value that is there n times needs n others."""
    both, number = np.unique(np.concatenate([a, b]), return_inverse=True)
    out = []
    for part in (number[:len(a)], number[len(a):]):
        order = np.argsort(part, kind="stable")
        first = np.searchsorted(part[order], part[order])
        turn = np.empty(len(part), int)
        turn[order] = np.arange(len(part)) - first      # 0 for the first of equal ones, then 1...
        out.append(part * (len(a) + len(b)) + turn)
    return np.isin(out[0], out[1]), np.isin(out[1], out[0])


def _moves(a, b):
    """The moves that bring most faces of `a` to a face of `b` with sides of the same lengths."""
    def shape(corners):
        return _rows(np.sort(((corners - np.roll(corners, 1, 1)) ** 2).sum(2), 1))

    sa, sb = shape(a), shape(b)
    order = np.argsort(sa, kind="stable")
    first, last = np.searchsorted(sa[order], sb), np.searchsorted(sa[order], sb, "right")
    votes = []
    for n in range(PAIRS):
        there = first + n < last
        votes.append(b[there].sum(1) - a[order[(first + n)[there]]].sum(1))
    votes = np.concatenate(votes)
    votes = votes[(votes % 3 == 0).all(1)] // 3         # sums of three corners: the same for each order of them
    if not len(votes):
        return []
    found, count = np.unique(votes, axis=0, return_counts=True)
    return list(found[np.argsort(-count, kind="stable")[:CANDIDATES]])


def offset(first, second):
    """The Offset between two rooms: the move that most equal faces have. No move wins when it is as good."""
    a, b = _corners(first, "material"), _corners(second, "material")
    best, keys = Offset(np.zeros(3, int), 0), face_keys(b)
    if len(a) and len(b):
        for move in [np.zeros(3, int)] + _moves(a, b):
            common = int(in_both(face_keys(a + move), keys)[0].sum())
            if common > best.common and (common >= LEAST or not move.any()):
                best = Offset(move.astype(int), common)
    return best


def faces(first, second, move, realm="material"):
    """The Faces of two rooms, the first one moved by `move`."""
    ma, mb = _compared(first), _compared(second)
    same_a, same_b = in_both(face_keys(_corners(first, realm) + move), face_keys(_corners(second, realm)))
    gone, new, kept = np.zeros(len(ma), bool), np.zeros(len(mb), bool), np.zeros(len(mb), bool)
    gone[ma], new[mb], kept[mb] = ~same_a, ~same_b, same_b
    return Faces(move, int(same_b.sum()), gone, new, kept)


def _place(e):
    """Its place in the realm that has it."""
    return e.place_in(e.realm)


def _cover(a, b, move):
    """Whether two marked parts are at the same place, or cover each other. Side by side is not enough."""
    if np.abs(np.subtract(_place(b), np.add(_place(a), move))).max() <= ROUNDING:
        return True
    a, b = (np.reshape(e.shape_in(e.realm), (-1, 3)) for e in (a, b))
    both = np.minimum(a.max(0) + move, b.max(0)) - np.maximum(a.min(0) + move, b.min(0))
    return both.min() >= -ROUNDING and (both > ROUNDING).sum() >= 2        # a flat one has no depth


def _pairs(mine, others, move):
    """Match two lists of elements of one kind and name: [(element, other)]."""
    def take(test):
        for a in list(mine):
            b = next((b for b in others if test(a, b)), None)
            if b is not None:
                out.append((a, b))
                mine.remove(a)
                others.remove(b)

    def here(a, b):
        return id(a) in places and id(b) in places and (places[id(a)] == places[id(b)]).all()

    def numbered(a, b):
        return a.number is not None and a.number == b.number

    out = []
    places = {id(e): np.add(_place(e), by) for side, by in ((mine, move), (others, 0)) for e in side
              if e.place is not None}
    take(lambda a, b: here(a, b) and numbered(a, b))
    take(here)
    take(numbered)
    take(lambda a, b: a.script and _lines(a)[1:] == _lines(b)[1:])
    far = sorted((int(((places[id(a)] - places[id(b)]) ** 2).sum()), i, j)
                 for i, a in enumerate(mine) for j, b in enumerate(others) if id(a) in places and id(b) in places)
    left, right = dict(enumerate(mine)), dict(enumerate(others))
    for _, i, j in far:
        if i in left and j in right and (left[i].realm == "both" or _cover(left[i], right[j], move)):
            out.append((left.pop(i), right.pop(j)))
    return out, list(left.values()), list(right.values())


def _lines(event):
    """The lines of a script without the numbers that differ in each build: of sounds, and of far objects."""
    return re.sub(r"\b(object|Sound) \d+(?= in | \(not found|\.)", r"\1", event.script).split("\n")


def _text(value):
    """A value of Element.props."""
    if value is None or value == ():
        return "none"
    return ", ".join(value) if isinstance(value, tuple) and isinstance(value[0], str) else str(value)


def _script(a, b):
    """The lines that only one of two scripts has: "- GAME.TIMER(90)", then "+ GAME.TIMER(60)"."""
    old, new, out = _lines(a), _lines(b), []
    for what, i, j, k, m in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if what != "equal":
            out += ["- " + x.strip() for x in a.script.split("\n")[i:j]]
            out += ["+ " + x.strip() for x in b.script.split("\n")[k:m]]
    return out


def _path(a, b, move):
    """What is other in the path of an element: nothing if all of its keys moved as the element did."""
    if a.path is None or b.path is None or len(a.path) != len(b.path):
        return []                                   # the number of keys is one of the values
    by = np.subtract(b.path, np.add(a.path, move))
    if a.place is not None and b.place is not None:
        along = by - np.subtract(b.place, np.add(a.place, move))
        by = along if np.abs(along).max() <= ROUNDING else by
    count = int((np.abs(by).max(1) > ROUNDING).sum())
    return ["%d of %d places of the path moved" % (count, len(by))] if count else []


def _size(a, b):
    old, new = (e.props.get("Size") or e.box and np.subtract(e.box[1], e.box[0]) for e in (a, b))
    if old is None or new is None or np.abs(np.subtract(new, old)).max() <= ROUNDING:
        return []
    return ["Size: %s to %s" % tuple(" ".join(map(str, size)) for size in (old, new))]


def elements(first, second, move):
    """[Change] between the elements of two rooms, the first one moved by `move`. An element can be moved and changed."""
    groups = defaultdict(lambda: ([], []))
    for side, room in enumerate((first, second)):
        for e in room.elements:
            groups[e.kind, e.name][side].append(e)
    out = []
    for mine, others in groups.values():
        pairs, gone, new = _pairs(mine, others, move)
        out += [Change("removed", a, None) for a in gone] + [Change("added", None, b) for b in new]
        for a, b in pairs:
            if a.place is not None and b.place is not None:
                by = np.subtract(_place(b), np.add(_place(a), move))
                if np.abs(by).max() > ROUNDING:
                    out.append(Change("moved", a, b, ["by %d %d %d" % tuple(by)]))
            what = _script(a, b) if a.script or b.script else \
                ["%s: %s to %s" % (k, _text(a.props.get(k)), _text(b.props.get(k))) for k in {**a.props, **b.props}
                 if k not in NOT_COMPARED and a.props.get(k) != b.props.get(k)] + _path(a, b, move) + _size(a, b)
            if what:
                out.append(Change("changed", a, b, what))
    order = ("added", "removed", "moved", "changed")

    def place(change):
        e = change.element
        return order.index(change.kind), KINDS.index(e.kind), e.name, e.number or 0, e.label
    return sorted(out, key=place)


def twin(first, second, move, key):
    """The key that an element of the first room has in the second one, or "" if it is not there."""
    e = next((e for e in first.elements if e.key == key), None)
    if e is None:
        return ""
    mine, others = ([x for x in room.elements if (x.kind, x.name) == (e.kind, e.name)] for room in (first, second))
    return next((b.key for a, b in _pairs(mine, others, move)[0] if a is e), "")
