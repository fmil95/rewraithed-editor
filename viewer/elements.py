"""What is in a room, for lists, labels, picking and an inspector.

Every kind of thing is an Element, so a new kind needs a reader here and
nothing in the clients. Kinds so far: "portal" (doorways) and "object".

* `key` names it within the room ("object:4584"). It stays the same while the
  room's data does. The key of a thing in another room is "<unit>/<key>".
* `name` and `number` are what a thing of another build has in common with it
  (compare.py). UniqueIDs are not: each build gave its own.
* `place` is where it stands, `shape` its triangles. One of them can be None.
* `links` are keys, in both directions: link() is the only way to make one.
* `props` are for reading. A value that has no known meaning is there as a
  number. Nothing that the file has is left out without a word in
  Room.problems.
"""

import struct
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import units

from . import signals

Point = Tuple[int, int, int]
BROKEN = (ValueError, struct.error, IndexError)     # what a bad pointer or count raises
OWN_KINDS = {"marker", "campath"}                   # intros that are not objects: kinds of their own, to come


@dataclass
class Element:
    kind: str
    key: str
    label: str
    offset: Optional[int]                   # in the body of the level's file
    name: str = ""
    number: int = 0
    realm: str = "both"                     # "material", "spectral" or "both"
    place: Optional[Point] = None
    spectral_place: Optional[Point] = None  # only when it stands elsewhere there
    turn: int = 0                           # about the vertical axis, 4096 to a full turn
    shape: Optional[List[Tuple[Point, Point, Point]]] = None
    props: dict = field(default_factory=dict)
    links: List[str] = field(default_factory=list)


def link(a, b):
    """Join two elements of one room, both ways."""
    if a is b:
        return
    for x, y in ((a, b), (b, a)):
        if y.key not in x.links:
            x.links.append(y.key)


def _unique(elements):
    """Two things with one number: the later ones get "~2", "~3"..."""
    seen = {}
    for e in elements:
        n = seen[e.key] = seen.get(e.key, 0) + 1
        if n > 1:
            e.key += "~%d" % n
    return elements


def _middle(points):
    lo, hi = zip(*((min(c), max(c)) for c in zip(*points)))
    return tuple((a + b) // 2 for a, b in zip(lo, hi))


def _signals(level, table, problems):
    """[(face index, offset of its signals, [(own number, "unit,number")])]: the
    faces that fire signals, and the doorways that each one opens."""
    d, out = level.drm, []
    for face, at in units.signal_faces(level):
        try:
            to = [(d.s32(p), d.cstr(p + 8, 16)) for kind, p in signals.read(d, at, table)[0] if kind == table.stream]
        except BROKEN as e:
            problems.append("face %d: signal at 0x%x: %s" % (face, at, e))
            continue
        out.append((face, at, to))
    return out


def _corners(level, face, offsets):
    t = level.terrain
    f, o = t.faces[face], offsets[face]
    return tuple((v.x + o[0], v.y + o[1], v.z + o[2]) for v in (t.vertices[i] for i in (f.v0, f.v1, f.v2)))


def portals(level, offsets, table, problems):
    """Doorways: the records that the game joins rooms by, with the faces that
    a character crosses. Faces that lead to a room without a record count too."""
    t, by_door = level.terrain, {}
    for face, at, to in _signals(level, table, problems):
        for door in to:
            by_door.setdefault(door, []).append((face, at))
    base, out = t.ptrs["StreamUnits"], []
    for i, p in enumerate(t.portals):
        faces = by_door.pop((p.MSignalID, p.tolevelname), [])
        quad = [tuple(p.t1), tuple(p.t2)]
        out.append(Element(
            "portal", "portal:%d" % p.MSignalID, "Doorway to " + p.tolevelname,
            base + 4 + i * units.SIZEOF_PORTAL, p.dest_unit.lower(), p.MSignalID, place=_middle([c for tri in quad for c in tri]),
            shape=[_corners(level, f, offsets) for f, _ in faces] or quad,
            props={"Leads to": p.tolevelname, "Signal": p.MSignalID, "Stream ID": p.streamID,
                   "Flags": p.flags & 0xFFFF, "Trigger faces": len(faces)}))
        if p.dest_unit and p.dest_signal is not None:
            out[-1].links.append("%s/portal:%d" % (p.dest_unit.lower(), p.dest_signal))
    for (number, name), faces in by_door.items():
        shape = [_corners(level, f, offsets) for f, _ in faces]
        out.append(Element(
            "portal", "portal:%d" % number, "Doorway to %s (no record)" % name, faces[0][1],
            name.split(",")[0].lower(), number, place=_middle([c for tri in shape for c in tri]), shape=shape,
            props={"Leads to": name, "Signal": number, "Trigger faces": len(faces)}))
    return out


def objects(level):
    """What the room places: enemies, things, Raziel's start."""
    out = []
    for it in level.terrain.intros:
        if it.name.lower() in OWN_KINDS:
            continue
        moved = tuple(a + b for a, b in zip(it.position, it.spectralPosition))
        out.append(Element(
            "object", "object:%d" % it.UniqueID, "%s #%d" % (it.name, it.intronum), it.offset,
            it.name.lower(), it.intronum, place=it.position, spectral_place=moved if moved != it.position else None, turn=it.rotation[2],
            props={"Type": it.name, "Number": it.intronum, "UniqueID": it.UniqueID, "Turn": it.rotation,
                   "Flags": it.flags & 0xFFFFFFFF, "Reach": it.maxRad, "Mesh colour": it.meshColor & 0xFFFF,
                   "Spectral light group": it.specturalLightGroup, "Own data": it.has_data}))
    return out


def read(level, offsets, source, problems):
    """All elements of a room. `offsets`: for each face, how far its group is moved. `source`: layouts.Source."""
    out = _unique(portals(level, offsets, source.signals, problems) + objects(level))
    for e in out:
        e.offset = source.origin(e.offset)
    return out
