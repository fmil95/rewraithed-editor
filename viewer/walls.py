"""Climbable walls, and the gates that Raziel can pass through in the spectral realm.

A flag in a face's texture entry marks each of them: PHYSICS_CheckFaceStick and
PhysicsCheckBlockers (PHYSICS.c) ask for it. Marked faces that touch, that face
the same way (upright, up or down) and that move together are one Part.

A mark alone is not enough: the game also asks how steep a face is, and at
which places around him it is marked. A part that fails this is of no use on
its own, and `weak` says why. These rules are read in the game's code. Nobody
has tried them in the game.
"""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from typing import List, NamedTuple, Tuple

import numpy as np

import textures


class Mark(NamedTuple):
    flag: int                   # of the texture entry
    realm: str                  # the only one where the game asks for it
    ability: str                # what Raziel needs. The bosses give him that
    flat: float                 # a face is upright while the height of its normal is lower


# climb: he can start on a face that is steeper than 60 degrees (PhysicsCheckEdgeGrabbing).
# gate: he looks at it within 22.5 degrees, along the ground (PhysicsCheckBlockers).
MARKS = {"climb": Mark(0x200, "material", "Wall climbing (Zephon)", 2048 / 4096),
         "gate": Mark(0x1000, "spectral", "Passing through (Melchiah)", (1 - (3784 / 4096) ** 2) ** 0.5)}
WIDE = 256              # climb: marked 128 to his left and to his right (razSideMoveSpiderCheck)
HIGH = 544              # climb: marked 400 + 144 above his feet (PhysicsCheckEdgeGrabbing, with the numbers of RAZIEL.c)
THIN = 16               # a part that is narrower is only the edge of something. This one is no rule of the game
FLOOR = 0.9             # the normal of a floor is higher, else it is a slope. Only for the name
FOLD = -0.1             # the cosine between two faces that go on into each other: up to about a right angle
SPAN = 1 << 20          # more than any coordinate
NEXT_TO = [(x * SPAN + y) * SPAN + z for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)][14:]  # half of the 26
WAYS = np.stack([f(np.linspace(0, np.pi, 180, endpoint=False)) for f in (np.cos, np.sin)])  # along the ground, 1 degree apart


@dataclass
class Part:
    kind: str                       # of MARKS
    name: str
    size: Tuple[int, int]           # how wide and how high. Of a floor: its two sides
    weak: Tuple[str, ...]           # why it is of no use, in short lines
    faces: List[int]                # their numbers in the level
    shapes: tuple                   # their triangles, in the material and in the spectral realm
    outline: List[Tuple[int, int]]  # the edges around it: two corners each, counted through the triangles
    group: int                      # the ID of the moving group that has it, or 0


def _marked(level):
    """{kind: the numbers of its faces}. A face that fires signals has no texture entry, whatever its offset says."""
    t, entries = level.terrain, textures.texture_entries(level)
    marks = {12 * i: e[8] for i, e in enumerate(entries) if e[8] & sum(m.flag for m in MARKS.values())}
    found = [(i, marks[f.textoff]) for i, f in enumerate(t.faces) if f.textoff in marks
             and textures.face_texture(level, entries, f) and max(f.v0, f.v1, f.v2) < t.numVertices]
    return {kind: [i for i, flags in found if flags & m.flag] for kind, m in MARKS.items()}


def _joined(count, pairs):
    """A number for each of `count` things: 0, 1, 2... in their order. All that `pairs` join, also through others, have
    the same one."""
    first = list(range(count))

    def top(i):
        while first[i] != i:
            first[i] = i = first[first[i]]
        return i
    for a, b in pairs:
        a, b = top(a), top(b)
        first[max(a, b)] = min(a, b)
    return np.unique([top(i) for i in range(count)], return_inverse=True)[1]


def _numbers(corners):
    """(faces, 3): a number for the place of each corner. One unit apart is the same place: some walls of the game were
    rounded in two ways."""
    x, y, z = np.moveaxis(corners, -1, 0)
    places, number = np.unique((x * SPAN + y) * SPAN + z, return_inverse=True)
    pairs = []
    for step in NEXT_TO:
        at = np.minimum(np.searchsorted(places, places + step), len(places) - 1)
        near = np.flatnonzero(places[at] == places + step)
        pairs += zip(near.tolist(), at[near].tolist())
    return _joined(len(places), pairs)[number].reshape(-1, 3)


def _outline(corners, normals):
    """The edges that no other face goes on behind. The two sides of a thin gate do not go on into each other."""
    edges = defaultdict(list)
    for f, three in enumerate(corners):
        for i in range(3):
            edges[frozenset((three[i], three[(i + 1) % 3]))].append((f, 3 * f + i, 3 * f + (i + 1) % 3))
    return [(a, b) for edge, there in edges.items() if len(edge) == 2 for f, a, b in there
            if not any(set(corners[g]) != set(corners[f]) and normals[f] @ normals[g] > FOLD for g, _, _ in there)]


def _size(corners, fronts, way):
    """How wide it is along the ground, and how high. Of a part that is not upright: its longer and its shorter side.
    `fronts`: the normals of its faces, each as long as the face is large."""
    points = corners.reshape(-1, 3)
    height = int(np.ptp(points[:, 2]))
    if way == 0:            # along the wall is where its faces look least
        x, y = fronts[:, 0], fronts[:, 1]
        turn = np.arctan2(2 * (x * y).sum(), (x * x - y * y).sum()) / 2 + np.pi / 2
        return round(np.ptp(points[:, 0] * np.cos(turn) + points[:, 1] * np.sin(turn))), height
    across = np.ptp(points[:, :2] @ WAYS, axis=0)
    least = int(across.argmin())
    return round(across[least - len(across) // 2]), max(round(across[least]), height)


def _judge(kind, way, slope, size):
    """(name, why it is of no use) of a part. `way`: 0 upright, 1 up, -1 down. `slope`: the height of its normal."""
    if way:
        what = "an underside" if way < 0 else "a floor" if slope > FLOOR else "a slope"
        name = "Marked " + what.split()[1]
        if kind == "gate":
            return name, ("Not upright", "He cannot face it")
        if what == "a slope":
            return name, ("Not steep enough", "Under 60 degrees")
        return name, ("It is " + what, "He cannot jump at it")
    if min(size) < THIN:
        return "Marked edge", ("Only an edge", "It has no surface")
    if kind == "gate":
        return "Spectral gate", ()
    if size[0] < WIDE:
        return "Marked strip", ("Too narrow", "He needs %d" % WIDE)
    if size[1] < HIGH:
        return "Marked strip", ("Too low", "He needs %d" % HIGH)
    return "Climbable wall", ()


def _parts(corners, alike):
    """([the faces of each part], the pairs of parts that have a corner in common). `corners`: numbers of places.
    `alike`: for each face, what is the same in all of its part."""
    first, pairs, at = {}, [], defaultdict(set)
    for f, three in enumerate(corners):
        pairs += [(first.setdefault((c, alike[f]), f), f) for c in three]
    parts = defaultdict(list)
    for f, n in enumerate(_joined(len(corners), pairs).tolist()):
        parts[n].append(f)
        for c in corners[f]:
            at[c].add(n)
    return list(parts.values()), sorted({pair for here in at.values() for pair in combinations(sorted(here), 2)})


def read(level, owner, offsets, places):
    """([Part] of a level, by kind and by the first face, the pairs of them that touch: two places in that list).
    `owner` and `offsets`: for each face, its group and how far that is moved. `places`: of all vertices, in both realms."""
    t, out, touching = level.terrain, [], []
    group = {None: 0, **{tree.index: max(tree.ID, 0) for tree in t.trees}}
    for kind, faces in _marked(level).items():
        if not faces:
            continue
        mark, moved = MARKS[kind], np.array([offsets[i] for i in faces], "i8")[:, None]
        both = {realm: np.array([[p[v] for v in (t.faces[i].v0, t.faces[i].v1, t.faces[i].v2)] for i in faces], "i8") + moved
                for realm, p in zip(("material", "spectral"), places)}
        mine = both[mark.realm]
        fronts = np.cross(mine[:, 1] - mine[:, 0], mine[:, 2] - mine[:, 0]).astype(float)
        normals = fronts / np.maximum(np.linalg.norm(fronts, axis=1, keepdims=True), 1e-9)
        up = normals[:, 2]
        ways = np.where(np.abs(up) >= mark.flat, np.sign(up), 0).astype(int).tolist()
        moving, corners = [group[owner[i]] for i in faces], _numbers(mine).tolist()
        parts, pairs = _parts(corners, list(zip(ways, moving)))
        touching += [(len(out) + a, len(out) + b) for a, b in pairs]
        for some in parts:
            way = ways[some[0]]
            size = _size(mine[some], fronts[some], way)
            name, weak = _judge(kind, way, up[some].mean(), size)
            out.append(Part(kind, name, size, weak, [faces[f] for f in some],
                            tuple([tuple(map(tuple, three)) for three in p[some].tolist()] for p in both.values()),
                            _outline([corners[f] for f in some], normals[some]), moving[some[0]]))
    return out, touching
