"""One room as arrays, ready to draw, and rooms joined through their doorways.

A Room has both realms: the same faces, with other places and colours. Vertices
are in the room's own space, in game units, Z up. A group of faces (a BSP tree)
can be stored moved, so a vertex that two such groups share is there twice.
Faces that the game does not draw are kept too (`texture` is -1).
"""

import struct
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np

import analyze
import level as lvl
import roomsettings
import textures

from . import atlas as atl
from . import daylight
from . import elements as elem
from . import layouts
from .sources import BuildError

REALMS = ("material", "spectral")
WARP_GATE = "warpgate"      # a doorway to the warp gate that the player picks, not to a room


class RoomError(Exception):
    """The file is not a level that this reader knows, or it is damaged."""


@dataclass
class Group:
    index: int          # of the BSP tree
    id: int             # -1: trigger faces. Above 0: scripts can move it
    flags: int
    offset: tuple


@dataclass
class Room:
    unit: str
    build: str
    level: lvl.Level
    positions: Dict[str, np.ndarray]    # realm -> (vertices, 3)
    colours: Dict[str, np.ndarray]      # realm -> (vertices, 3) bytes, 128 leaves a texel as it is
    vertex: np.ndarray                  # each vertex's number in the level
    faces: np.ndarray                   # (faces, 3)
    face: np.ndarray                    # each face's number in the level
    group: np.ndarray                   # each face's group, -1: none
    corners: np.ndarray                 # (faces, 3, 2) texels in the page
    texture: np.ndarray                 # each face's number in `pages`, -1: not drawn
    pages: list                         # [(tpage, clut)]
    atlas: Optional[atl.Atlas]          # None: the room has no textures
    groups: List[Group]
    portals: List[lvl.Portal]
    elements: List[elem.Element]
    problems: List[str]
    settings: roomsettings.Settings     # its music and its lights
    full: Dict[str, np.ndarray]         # realm -> (vertices, 3) bytes: the colours that the clock starts from (daylight.py)
    beams: np.ndarray                   # the vertices of sunbeams, as a mask

    @property
    def drawn(self):
        """The faces that the game draws, as a mask."""
        return self.texture >= 0

    def uv(self):
        """(drawn faces, 3, 2) UVs in the atlas picture."""
        return self.atlas.uv(self.corners[self.drawn], self.texture[self.drawn])


def _colours(level):
    t = level.terrain
    material = np.array([(v.r0, v.g0, v.b0) for v in t.vertices], "u1").reshape(-1, 3)
    return {"material": material, "spectral": _bytes(t.morph_colors) if t.morph_colors else material}


def _bytes(words):
    """Colours of 15 bits as bytes."""
    c = np.array(words, "u4")
    return np.stack([(c & 31) << 3, (c >> 2) & 0xF8, (c >> 7) & 0xF8], 1).astype("u1")


def from_files(unit, build, drm, crm=None, pages=None, unit_name=None, elements=True):
    """The Room of a unit's .drm, with textures from its .crm or from the Remaster's `pages` (archives.Pages).
    `unit_name` tells the name of a room from its number (sources.Build). `elements`: False leaves them out."""
    try:
        source = layouts.read(drm, crm)
        level = lvl.parse_level(source.data)
        block = level.drm.unpack("4h", layouts.BLOCK)
        texels = atl.from_pages(pages) if pages else atl.from_memory(block, crm) if crm is not None else None
        return _room(unit, build, level, source, texels, unit_name, elements)
    except elem.BROKEN + (TypeError, RecursionError) as e:     # TypeError: a pointer that must be there is NULL
        raise RoomError("%s (%s) cannot be read: %s" % (unit, build, e)) from e


def _room(unit, build, level, source, texels, unit_name, elements):
    t, problems = level.terrain, []
    owner, _ = analyze.face_coverage(level, [analyze.walk(tree) for tree in t.trees])
    offsets = [t.trees[o].globalOffset if o is not None else (0, 0, 0) for o in owner]

    # a face with two equal corners has no surface, and a mesh cannot hold it
    kept = [i for i, f in enumerate(t.faces) if len({f.v0, f.v1, f.v2}) == 3 and max(f.v0, f.v1, f.v2) < t.numVertices]
    lost = sum(max(f.v0, f.v1, f.v2) >= t.numVertices for f in t.faces)
    if lost:
        problems.append("%d faces name a vertex that is not there" % lost)
    entries, pages = textures.texture_entries(level), {}
    corners, texture = np.zeros((len(kept), 3, 2), int), np.full(len(kept), -1)
    for n, i in enumerate(kept):
        found = textures.face_texture(level, entries, t.faces[i])
        if found is not None:
            texture[n] = pages.setdefault(found[:2], len(pages))
            corners[n] = found[2]
    pages = list(pages)

    # one vertex for each pair of a level's vertex and a group's offset
    moves = sorted(set(offsets))
    number = {m: n for n, m in enumerate(moves)}
    used = np.array([(t.faces[i].v0, t.faces[i].v1, t.faces[i].v2) for i in kept], int).reshape(-1, 3)
    used += np.array([number[offsets[i]] for i in kept], int)[:, None] * max(t.numVertices, 1)
    pairs, faces = np.unique(used, return_inverse=True)
    vertex, move = pairs % max(t.numVertices, 1), pairs // max(t.numVertices, 1)
    offset = np.array(moves or [(0, 0, 0)], int)[move]
    stored = {"material": analyze.material_positions(level), "spectral": analyze.spectral_positions(level)}
    colours = _colours(level)
    full = {"material": _bytes([v.rgb15 for v in t.vertices])}
    full["spectral"] = colours["spectral"] if t.morph_colors else full["material"]

    atlas = None
    if texels is None:
        problems.append("no .crm: the room has no textures")
    elif pages:
        atlas = atl.build(texels, pages, corners, texture, problems)
    return Room(
        unit, build, level,
        {r: np.array(stored[r], int).reshape(-1, 3)[vertex] + offset for r in REALMS},
        {r: colours[r][vertex] for r in REALMS},
        vertex, faces.reshape(-1, 3), np.array(kept, int),
        np.array([-1 if owner[i] is None else owner[i] for i in kept], int),
        corners, texture, pages, atlas,
        [Group(tree.index, tree.ID, tree.flags & 0xFFFF, tuple(tree.globalOffset)) for tree in t.trees],
        t.portals, elem.read(level, owner, offsets, source, problems, unit_name) if elements else [], problems,
        roomsettings.read(level.drm, [it.offset for it in t.intros], problems),
        {r: full[r][vertex] for r in REALMS}, daylight.beams(level)[vertex])


def load_room(build, unit, elements=True):
    """The Room of `unit` in an open build (sources.open_build)."""
    drm = build.read_unit(unit)
    try:
        crm = build.read_unit(unit, "crm")
    except BuildError:
        crm = None
    return from_files(unit, build.name, drm, crm, build.pages, build.unit_name, elements)


def corner(portal):
    """The low corner of a doorway. The game's places are 16-bit numbers, and one doorway of the Silenced Cathedral goes
    past their end: its low corner is above the high one. The game adds with the same numbers, so it does not notice."""
    low = np.array(portal.min)
    return low - 0x10000 * (low > portal.max)


def step(room, other):
    """How far the game moves `other` when it loads next to `room`, or None if no
    doorway of `other` leads to one of `room` (STREAM_ConnectStream)."""
    found = None
    for back in other.portals:
        if back.dest_unit.lower() != room.unit:
            continue
        for p in room.portals:
            if p.MSignalID == back.dest_signal:
                found = corner(p) - corner(back)
                break
    return found


def join(build, start, limit, problems=None):
    """(Room, offset) of `start` and of the rooms behind its doorways, nearest
    first, at most `limit`. A room that is not there, cannot be read or has no
    doorway back is left out, with a line in `problems`."""
    problems = [] if problems is None else problems
    first = load_room(build, start)
    yield first, np.zeros(3, int)
    todo, seen, count = deque([(first, np.zeros(3, int))]), {start}, 1
    while todo and count < limit:
        room, at = todo.popleft()
        for p in room.portals:
            unit = p.dest_unit.lower()
            if unit in seen or unit == WARP_GATE:
                continue
            try:
                other = load_room(build, unit)
            except (BuildError, RoomError, struct.error) as e:
                seen.add(unit)
                problems.append("%s: %s" % (room.unit, e))
                continue
            move = step(room, other)
            if move is None:
                problems.append("%s: %s has no doorway back" % (room.unit, unit))
                continue
            seen.add(unit)
            count += 1
            yield other, at + move
            todo.append((other, at + move))
            if count >= limit:
                return
