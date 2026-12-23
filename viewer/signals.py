"""Lists of signals: what a trigger face, a doorway or an event switch does.

A list is: long count; short number, flags; the signals; an end mark. A signal
is a word with its kind (bit 31 is the game's own mark), then its data, whose
length only the kind tells. The prototypes up to May 1999 had 111 kinds. The
July build has 27 of them, with new numbers. A Table is one such numbering.
"""

from dataclasses import dataclass
from typing import Tuple

import units


@dataclass(frozen=True)
class Table:
    lengths: Tuple[int, ...]    # words of data for each kind
    end: int                    # the kind that ends a list
    stream: int                 # the kind that leads to another room: own number, room's ID, name[16]


def _old(lengths):
    """The prototypes' table from {words: kinds}. All others have one word."""
    out = [1] * 111
    for words, kinds in lengths.items():
        for k in kinds:
            out[k] = words
    return Table(tuple(out), 60, 78)


_NONE = (34, 35, 36, 37, 40, 41, 59, 60, 62, 63, 85, 95, 96, 103, 107)
_TWO = (4, 10, 18, 25, 29, 30, 47, 48, 52, 53, 55, 64, 65, 80, 87, 89, 90, 94, 97, 100, 101)

FEBRUARY = _old({0: _NONE, 2: _TWO + (67,), 3: (68, 79, 102), 4: (23, 99), 6: (78,)})
APRIL = _old({0: _NONE + (69, 70), 2: _TWO, 3: (79, 102), 4: (23, 99), 6: (78,)})
JULY = Table(tuple(units.SIGNAL_LENGTH), units.SIGNAL_END, units.SIGNAL_STREAM)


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
