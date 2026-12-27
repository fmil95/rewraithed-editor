"""Day and night in a room, as the game shows them with -uncut (port/src/uncut_daylight.c).

The clock changes three things, all with whole numbers as in the game:

* the vertex colours of the material realm, in rooms that are outdoors or open to the sky
* the background there, which the far walls fade to
* sunbeams, in each room that has them: none at night. The spectral realm has them too

A room keeps four colours of light and of background: night, dawn, day, dusk.
"""

import numpy as np

import roomsettings

FULL = 4096                 # full light
DAY_MINUTES = 24 * 60
PHASES = ("Night", "Dawn", "Day", "Dusk")
DAWN, DAY = 1, 2
SUN = (0, FULL // 2, FULL, FULL // 2)       # how strong a sunbeam is
SUNBEAM = 0x40              # flag of a group of faces
# rooms that are open to the sky, but do not have the flag for outdoors: the port's own list
OPEN_ROOMS = frozenset("""
aluka1 aluka44 cathy6 city19 cityout2 clfpil1 clfsubb1 clfsubb2 clfsubb3 fill2 filtuna1 filtunb1 gastuna1 huba1 huba2 huba3
huba19 huba20 hubb2 nightb1 nightb4 nightb8 out6 out7 soundg2 stone8 stone9 suntnl1 tompil2 tompil4 train6""".split())


def phase(minute):
    """The phase of the day at a minute of it. Dawn starts one minute after six."""
    minute %= DAY_MINUTES
    if 6 * 60 < minute < 7 * 60:
        return DAWN
    if 7 * 60 <= minute < 18 * 60:
        return DAY
    return 3 if 18 * 60 <= minute < 19 * 60 else 0


def phases(minute):
    """(phase, the next one, how far between them). Dawn and dusk have their own light half-way, at 30 minutes."""
    now, past = phase(minute), minute % 60
    if now in (0, DAY):
        return now, now, 0
    first, last = (now - 1, now) if past < 30 else (now, (now + 1) & 3)
    return first, last, past % 30 * FULL // 30


def _between(first, last, ratio):
    return first + ((last - first) * ratio >> 12)


def _at(table, minute):
    first, last, ratio = phases(minute)
    return _between(np.array(table[first], int), np.array(table[last], int), ratio)


def follows(room):
    """Whether the room's light follows the clock."""
    return bool(room.settings.flags & roomsettings.OUTDOORS) or room.level.worldName.lower() in OPEN_ROOMS


def changes(room, realm="material"):
    """Whether anything in the room does."""
    return bool(room.beams.any()) or realm == "material" and follows(room)


def background(room, realm, minute):
    """The background as (red, green, blue) bytes. By day it is the room's own, not that of the table."""
    own = room.settings.background[realm]
    if realm != "material" or not follows(room):
        return tuple(own)
    table = list(room.settings.day_background)
    table[DAY] = own
    return tuple(_at(table, minute).tolist())


def colours(room, realm, minute):
    """The room's vertex colours at a minute of the day, as Room.colours has them."""
    out = room.colours[realm]
    if realm == "material" and follows(room):
        out = (room.full[realm].astype(int) * _at(room.settings.day_light, minute) >> 12).astype("u1")
    if room.beams.any():
        out = out.copy()
        out[room.beams] = room.full[realm][room.beams].astype(int) * int(_at(SUN, minute)) >> 12
    return out


def beams(level):
    """The vertices of the sunbeams, as a mask over the level's."""
    t = level.terrain
    out = np.zeros(t.numVertices, bool)
    for tree in t.trees:
        for leaf in tree.leaves if tree.flags & SUNBEAM else ():
            if leaf.first_face is not None and leaf.numFaces > 0:
                for f in t.faces[leaf.first_face:leaf.first_face + leaf.numFaces]:
                    out[[v for v in (f.v0, f.v1, f.v2) if v < t.numVertices]] = True
    return out
