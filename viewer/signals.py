"""Lists of signals: what a trigger face, a doorway or an event switch does.

A list has a long (its count), two shorts (its number and its flags), the
signals and an end mark. A signal
is a word with its kind (bit 31 is the game's own mark), then its data, whose
length only the kind tells. The prototypes up to May 1999 had 111 kinds. The
July build has 27 of them, with new numbers, and the E3 demo one more. A Table is one such numbering.
The names are those of the functions that handle each kind: SIGNAL.c for July,
the prototypes' own symbols for the others.
"""

from dataclasses import dataclass
from typing import Tuple

import units


@dataclass(frozen=True)
class Table:
    lengths: Tuple[int, ...]    # words of data for each kind
    end: int                    # the kind that ends a list
    stream: int                 # the kind that leads to another room: own number, room's ID, name[16]
    names: Tuple[str, ...]


def _old(lengths):
    """The prototypes' table from {words: kinds}. All others have one word."""
    out = [1] * 111
    for words, kinds in lengths.items():
        for k in kinds:
            out[k] = words
    return Table(tuple(out), 60, 78, OLD_NAMES)


def _names(text):
    return tuple(" ".join(n.split()) for n in text.split(","))


OLD_NAMES = _names("""
    Hide object, Unhide object, Decoupled timer, Go to frame, Change model, Start texture animation,
    Stop texture animation, Start spline, Stop spline, Death Z, DSignal, GSignal, Light group, Camera adjust,
    Camera mode, Camera, Camera timer, Camera smooth, Camera value, Camera lock, Camera unlock, Camera save,
    Camera restore, Teleport, Far plane, Start sound sequence, Stop sound slot, Pause sound slot, Resume sound slot,
    Mute sound channel, Unmute sound channel, Times, Freeze, Unfreeze, Freeze all, Unfreeze all, Hide background,
    Unhide background, Hide background object, Unhide background object, Mirror, Unmirror, Set mirror, Fog near,
    Fog far, Start vertex morph, Stop vertex morph, Logic value, Camera shake, Logic and, Logic or, Logic xor,
    If true, If false, Call signal, Offset, Logic add, Logic subtract, Go to, Label, End, Go to subroutine,
    Stop player control, Start player control, Set player control, Launch, Costume change, Game value, Set Z signal,
    Reset Z signal, Sound effect, Music control, Level change, Voice control, Bank change, Game load or save,
    Hide object group, Unhide object group, Room, Shards, Camera path, Screen wipe, Voice queue, Voice unqueue,
    Voice request, Voice clear queue, Voice force, Set music variable, Intro active, Intro FX, Go to place,
    Frame timer, Birth object, Blend start, Misc value, Voice disable, Voice enable, Set times, Screen wipe colour,
    Relocate, If true else, If false else, Print, Tag timer, Set no remove, Reset no remove, Set slide angle,
    Reset slide angle, Set camera tilt, Set camera distance, Decoupled timer 2""")
JULY_NAMES = _names("""
    Light group, Camera adjust, Camera mode, Camera, Camera timer, Camera smooth, Camera value, Camera lock,
    Camera unlock, Camera save, Camera restore, Fog near, Fog far, Camera shake, Call signal, End,
    Stop player control, Start player control, Room, Camera path, Screen wipe, Blend start, Screen wipe colour,
    Set slide angle, Reset slide angle, Set camera tilt, Set camera distance, Start spline""")


_NONE = (34, 35, 36, 37, 40, 41, 59, 60, 62, 63, 85, 95, 96, 103, 107)
_TWO = (4, 10, 18, 25, 29, 30, 47, 48, 52, 53, 55, 64, 65, 80, 87, 89, 90, 94, 97, 100, 101)

FEBRUARY = _old({0: _NONE, 2: _TWO + (67,), 3: (68, 79, 102), 4: (23, 99), 6: (78,)})
APRIL = _old({0: _NONE + (69, 70), 2: _TWO, 3: (79, 102), 4: (23, 99), 6: (78,)})
# The last one is only in the E3 demo, whose levels have July's version word. The game of July has no such number. It does what
# "Start spline" of February does: a floor switch starts the parts of that floor on their path down a shaft
JULY = Table(tuple(units.SIGNAL_LENGTH) + (1,), units.SIGNAL_END, units.SIGNAL_STREAM, JULY_NAMES)


def read(d, at, table):
    """([(kind, offset of its data)], end of the list) of the list at `at`. A kind
    without a known length is a ValueError: what follows it cannot be found."""
    count, p, out = d.s32(at), at + 8, []
    if not 0 <= count <= len(d) // 4:
        raise ValueError("%d signals" % count)
    for _ in range(count):
        kind = d.s32(p) & 0x7FFFFFFF
        if kind == table.end:           # an edited list can end before its count
            break
        if kind >= len(table.lengths):
            raise ValueError("unknown signal %d" % kind)
        out.append((kind, p + 4))
        p += 4 + 4 * table.lengths[kind]
    if d.s32(p) & 0x7FFFFFFF != table.end:
        raise ValueError("no end mark after %d signals" % len(out))
    return out, p + 4


def pointers(d, kind, at, table):
    """The offsets that a signal's data points at."""
    return [d.ptr(p) for p in range(at, at + 4 * table.lengths[kind], 4) if d.is_ptr(p)]


def text(d, kind, at, table, name=hex):
    """A signal as text, "Camera shake 3 10". `name` tells what is at an offset that it points at."""
    data = [name(d.ptr(p)) if d.is_ptr(p) else d.s32(p) for p in range(at, at + 4 * table.lengths[kind], 4)]
    return " ".join([table.names[kind]] + ["(%s)" % v if isinstance(v, str) else str(v) for v in data])
