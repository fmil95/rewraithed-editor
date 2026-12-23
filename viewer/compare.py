"""Two versions of one room: how far the room was moved, which faces and which elements are not the same.

Faces are the same when their three corners are at the same places. Another
texture or light does not count. Elements are matched by kind and name, then by
place, number and distance. Their UniqueIDs are no help: each build has its own.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np

from .elements import Element

CANDIDATES = 4          # moves that get a full count
LEAST = 2               # one equal face after a move is chance. Two agree with the doorways in the game's rooms
PAIRS = 6               # faces of one shape in the first room that a face of the second one is held against
SPAN = 1 << 20          # more than any coordinate after a move
ROUNDING = 1            # the prototypes' places are often one unit off: that is no move
NOT_COMPARED = {"UniqueID", "Stream ID", "Type"}        # each build's own numbers, and the name in other letters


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


def _keys(corners):
    """One value for each face, whatever corner it starts with."""
    x, y, z = np.moveaxis(corners + SPAN // 2, -1, 0)
    return _rows(np.sort((x * SPAN + y) * SPAN + z, 1))


def _common(a, b):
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
    best, keys = Offset(np.zeros(3, int), 0), _keys(b)
    if len(a) and len(b):
        for move in [np.zeros(3, int)] + _moves(a, b):
            common = int(_common(_keys(a + move), keys)[0].sum())
            if common > best.common and (common >= LEAST or not move.any()):
                best = Offset(move.astype(int), common)
    return best


def faces(first, second, move, realm="material"):
    """The Faces of two rooms, the first one moved by `move`."""
    ma, mb = _compared(first), _compared(second)
    same_a, same_b = _common(_keys(_corners(first, realm) + move), _keys(_corners(second, realm)))
    gone, new, kept = np.zeros(len(ma), bool), np.zeros(len(mb), bool), np.zeros(len(mb), bool)
    gone[ma], new[mb], kept[mb] = ~same_a, ~same_b, same_b
    return Faces(move, int(same_b.sum()), gone, new, kept)


def _pairs(mine, others, move):
    """Match two lists of elements of one kind and name: [(element, other)]."""
    def take(test):
        for a in list(mine):
            b = next((b for b in others if test(a, b)), None)
            if b is not None:
                out.append((a, b))
                mine.remove(a)
                others.remove(b)

    out = []
    places = {id(e): np.add(e.place or (0, 0, 0), by) for side, by in ((mine, move), (others, 0)) for e in side}
    here = lambda a, b: (places[id(a)] == places[id(b)]).all()       # noqa: E731
    take(lambda a, b: here(a, b) and a.number == b.number)
    take(here)
    take(lambda a, b: a.number == b.number)
    far = sorted((int(((places[id(a)] - places[id(b)]) ** 2).sum()), i, j) for i, a in enumerate(mine) for j, b in enumerate(others))
    left, right = dict(enumerate(mine)), dict(enumerate(others))
    for _, i, j in far:
        if i in left and j in right:
            out.append((left.pop(i), right.pop(j)))
    return out, list(left.values()), list(right.values())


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
                by = np.subtract(b.place, np.add(a.place, move))
                if np.abs(by).max() > ROUNDING:
                    out.append(Change("moved", a, b, ["by %d %d %d" % tuple(by)]))
            what = ["%s: %s to %s" % (k, a.props.get(k), b.props.get(k)) for k in {**a.props, **b.props}
                    if k not in NOT_COMPARED and a.props.get(k) != b.props.get(k)]
            if what:
                out.append(Change("changed", a, b, what))
    order = ("added", "removed", "moved", "changed")
    return sorted(out, key=lambda c: (order.index(c.kind), c.element.kind, c.element.label))
