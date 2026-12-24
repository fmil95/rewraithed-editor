"""One map of all rooms of a build, for the viewer's Map: the place of each one.

The game has no map. Each room has its own places, and the game moves a room
that it loads next to another one, so that their doorways meet (scene.step).
layout() does that for all rooms, from the middle of the largest part of them.
It needs only the records of the doorways, which read() takes from each room.

Not all rooms are joined. A part that no doorway joins to the largest one stands
beside the map, on its right. The game never has all rooms at once, so a way
around can end beside the place where it began. The two doorways there do not
meet: that is a Gap.
"""

import struct
from collections import deque
from dataclasses import dataclass, field
from functools import reduce
from operator import or_
from typing import Dict, List

import numpy as np

import level as lvl
from drm import Drm

from . import elements, scene
from .sources import BuildError

# in the Terrain of every build (layouts.py): the count of its vertices, their list, the doorways
COUNT, VERTICES, PORTALS = 0x10, 0x1C, 0x30
VERTEX = 12                 # the size of a vertex
LOOSE = 10                  # game units: doorways that are nearer meet. A long way around adds up some units
BESIDE = 6000               # game units between the map and a part that is not joined to it


@dataclass
class Doors:
    """A room as scene.step needs it: its doorways, and the box around it."""
    unit: str
    portals: List[lvl.Portal]
    low: np.ndarray
    high: np.ndarray


@dataclass
class Gap:
    """Two doorways that lead to each other, but that do not meet on the map."""
    first: tuple            # (unit, the doorway's number)
    second: tuple
    move: np.ndarray        # from the first one to the second one on the map


@dataclass
class World:
    rooms: Dict[str, Doors]
    places: Dict[str, np.ndarray]       # unit -> how far the room is moved
    parts: List[List[str]]              # the joined rooms, the largest part first
    gaps: List[Gap] = field(default_factory=list)

    def box(self, units):
        """(low, high) corner of rooms on the map."""
        return (np.min([self.rooms[u].low + self.places[u] for u in units], 0),
                np.max([self.rooms[u].high + self.places[u] for u in units], 0))

    def next_to(self, unit):
        """The rooms behind a room's doorways, in order, each once."""
        to = dict.fromkeys(p.dest_unit.lower() for p in self.rooms[unit].portals)
        return [u for u in to if u in self.rooms and u != unit]


def _portal(d, o):
    low, high = d.unpack("4h", o + 0x18), d.unpack("4h", o + 0x20)
    name = bytes(d.body[o:o + 16]).split(b"\0")[0].decode("latin-1")
    return lvl.Portal(name, d.s32(o + 0x10), d.s32(o + 0x14), low[3], low[:3], high[:3],
                      *([d.unpack("3h", o + at + k * 8) for k in range(3)] for at in (0x2C, 0x44)))


def from_file(unit, drm):
    """The Doors of a unit's .drm, of any build."""
    try:
        d = Drm(drm)
        terrain = d.ptr(0)
        doors, first, count = d.ptr(terrain + PORTALS), d.ptr(terrain + VERTICES), d.s32(terrain + COUNT)
        portals = [_portal(d, doors + 4 + i * lvl.SIZEOF_PORTAL)
                   for i in range(d.s32(doors) if doors is not None else 0)]
        if count:
            points = np.frombuffer(d.body, "<i2", count * VERTEX // 2, first).reshape(count, -1)[:, :3].astype(int)
        else:                                               # a room can be only a doorway
            points = np.array([c for p in portals for c in p.t1 + p.t2] or [(0, 0, 0)])
    except elements.BROKEN + (TypeError,) as e:             # TypeError: a pointer that must be there is NULL
        raise scene.RoomError("%s cannot be read: %s" % (unit, e)) from e
    return Doors(unit, portals, points.min(0), points.max(0))


def read(build, problems):
    """(unit, its Doors or None) of each room of a build. One that cannot be read has None, and a line in `problems`."""
    for unit in build.units():
        try:
            yield unit, from_file(unit, build.read_unit(unit))
        except (scene.RoomError, BuildError, OSError, struct.error) as e:
            problems.append(str(e))
            yield unit, None


def _neighbours(rooms):
    """({unit: the rooms that its doorways lead to}, {unit: those, and the rooms with a doorway to it})."""
    out = {u: dict.fromkeys(to for p in r.portals for to in [p.dest_unit.lower()] if to in rooms)
           for u, r in rooms.items()}
    both = {u: dict(near) for u, near in out.items()}
    for unit, near in out.items():
        for to in near:
            both[to].setdefault(unit)
    return out, both


def _join(rooms, start, near, both):
    """{unit: how far it is moved} of all that is joined to `start`, in the order of scene.join. Only what is left
    then is joined over a doorway that leads one way: the two-way ones tell the better place."""
    places, todo = {start: np.zeros(3, int)}, deque([start])
    while todo:
        unit = todo.popleft()
        for to in near[unit]:
            move = scene.step(rooms[unit], rooms[to]) if to not in places else None
            if move is not None:
                places[to] = places[unit] + move
                todo.append(to)
        if not todo:
            for unit, to in ((u, o) for u in places for o in both[u] if o not in places):
                move, back = scene.step(rooms[unit], rooms[to]), scene.step(rooms[to], rooms[unit])
                if move is not None or back is not None:
                    places[to] = places[unit] + (move if move is not None else -back)
                    todo.append(to)
                    break
    return places


def _middle(part, near):
    """The room of a part whose farthest room is the fewest doorways away. All rooms look at the same time, one doorway
    farther in each turn: that is faster than a search from each room. A room that has seen another one has
    its bit."""
    rooms, known = list(part), set(part)
    for unit in rooms:
        new = [to for to in near[unit] if to not in known]
        known.update(new)
        rooms += new
    seen, everyone = {u: 1 << i for i, u in enumerate(rooms)}, (1 << len(rooms)) - 1
    while True:
        for unit in part:
            if seen[unit] == everyone:
                return unit
        seen = {u: reduce(or_, (seen[to] for to in near[u]), bits) for u, bits in seen.items()}


def _gaps(rooms, places):
    out = {}
    for unit, room in rooms.items():
        for p in room.portals:
            to = p.dest_unit.lower()
            for back in rooms[to].portals if to in rooms else ():
                ends = (unit, p.MSignalID), (to, back.MSignalID)
                if back.MSignalID != p.dest_signal or back.dest_unit.lower() != unit:
                    continue
                if ends in out or ends[::-1] in out:
                    continue
                move = places[to] + scene.corner(back) - places[unit] - scene.corner(p)
                if np.abs(move).max() > LOOSE:
                    out[ends] = Gap(*ends, move)
    return list(out.values())


def layout(rooms, start=None):
    """The World of {unit: Doors}. `start`: the room that stays, else the one in the middle of the largest part."""
    near, both = _neighbours(rooms)
    parts, seen = [], set()
    for unit in ([start] if start else []) + list(rooms):
        if unit not in seen:
            parts.append(_join(rooms, unit, near, both))
            seen.update(parts[-1])
    if not start:
        parts.sort(key=len, reverse=True)
        for i, part in enumerate(parts):
            if len(part) > 2:
                parts[i] = _join(rooms, _middle(part, both), near, both)
    world = World(rooms, {}, [list(p) for p in parts])
    for part in parts:
        world.places.update(part)
    if parts:
        _beside(world)
    world.gaps = _gaps(rooms, world.places)
    return world


def _beside(world):
    """The parts after the first one, in columns on its right, as high as it is."""
    low, high = world.box(world.parts[0])
    x, y, width = high[0] + BESIDE, high[1], 0
    for part in world.parts[1:]:
        a, b = world.box(part)
        size = b - a
        if y < high[1] and y - size[1] < low[1]:
            x, y, width = x + width + BESIDE, high[1], 0
        move = np.array([x - a[0], y - b[1], (low[2] + high[2] - a[2] - b[2]) // 2])
        for unit in part:
            world.places[unit] = world.places[unit] + move
        y, width = y - size[1] - BESIDE, max(width, size[0])
