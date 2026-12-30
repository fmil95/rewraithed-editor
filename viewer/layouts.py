"""Levels of the prototypes, in the layout that leveldump/level.py reads.

A level tells its build with a version word, whose place moved when the Level
struct grew. Up to May 1999 four structs were different from those of July:

    Level        shorter up to April. February has no fog for each realm and no texture block
    Terrain      three pointers more, a padding word less
    TextureFT3   a colour word more (February)
    Intro        a pointer more (February 4)

read() puts a July Level in front of the old image, and the other three behind
it. The rest stays as it is, also the signals that July does not know
(signals.py). Source.origin() finds the place in the file.
The Level's own pointer to the intros still leads to the old list: the reader
takes the Terrain's.

The differences are those of the prototypes' own symbols, as in the port's
converter (port/shared/proto_convert.c).
"""

import struct
from dataclasses import dataclass
from typing import Optional, Tuple

from drm import Drm

from . import signals

LEVEL, TERRAIN, TEXTURE, INTRO = 0x188, 0x54, 0xC, 0x4C      # sizes in July
VERSION, NAME, BLOCK, NUMBER = 0xF0, 0x98, 0x9C, 0xF8        # Level.versionNumber, worldName, vramSize, streamUnitID
SIGNALS = 0x50          # Terrain.signals
FACE = 12
CRM_BLOCK = 20          # a .crm names its block of video memory: x, y, width, height


@dataclass(frozen=True)
class Struct:
    size: int
    parts: Tuple[Tuple[int, int, int], ...]     # old offset, July's offset, length

    def old(self, offset):
        """The old offset of July's `offset`, or None: a field that is new."""
        return next((a + offset - b for a, b, n in self.parts if b <= offset < b + n), None)


@dataclass(frozen=True)
class Layout:
    build: str
    version: int
    signals: signals.Table
    level: Struct = Struct(LEVEL, ((0, 0, LEVEL),))
    terrain: Optional[Struct] = None            # None: as in July
    texture: Optional[Struct] = None
    intro: Optional[Struct] = None


FEBRUARY_TERRAIN = Struct(0x5C, ((0x8, 0x8, 0x24), (0x30, 0x30, 0xC), (0x44, 0x3C, 0x18)))
FEBRUARY_TEXTURE = Struct(0x10, ((0, 0, 0xC),))
APRIL_TERRAIN = Struct(0x5C, ((0, 0, 0x2C), (0x30, 0x30, 0xC), (0x44, 0x3C, 0x18)))

JULY = Layout("july", 0x3C20413B, signals.JULY)     # retail has the same one
LAYOUTS = (
    Layout("february", 0x3C204129, signals.FEBRUARY,
           Struct(0x170, ((0, 0, 0x48), (0x48, 0x50, 4), (0x50, 0x58, 0x44), (0x9C, 0xA4, 0x44), (0xE0, 0xF0, 0x90))),
           FEBRUARY_TERRAIN, FEBRUARY_TEXTURE,
           Struct(0x50, ((0, 0, 0x18), (0x1C, 0x18, 0x34)))),
    Layout("february 16", 0x3C204131, signals.FEBRUARY,
           Struct(0x174, ((0, 0, 0x4C), (0x4C, 0x50, 4), (0x54, 0x58, 0x44), (0xA0, 0xA4, 0x44), (0xE4, 0xF0, 0x90))),
           FEBRUARY_TERRAIN, FEBRUARY_TEXTURE),
    Layout("april", 0x3C204137, signals.APRIL,
           Struct(0x178, ((0, 0, 0xE8), (0xE8, 0xF0, 0x90))), APRIL_TERRAIN),
    Layout("may", 0x3C204139, signals.APRIL, terrain=APRIL_TERRAIN),
    JULY,
)


def find(body):
    """The Layout of a level's body (its first bytes are enough), or None."""
    for layout in LAYOUTS:
        at = layout.level.old(VERSION)
        if len(body) >= at + 4 and struct.unpack_from("<I", body, at)[0] == layout.version:
            return layout
    return None


@dataclass
class Source:
    """A level for level.parse_level, and where it comes from."""
    data: bytes
    signals: "signals.Table" = signals.JULY        # as text: before Python 3.14 the name is already the value here
    lists: tuple = ()           # (offset, structs, July's size, offset in the file, Struct)

    def origin(self, offset):
        """The offset in the file's body of an offset in the body of `data`. None: the file has no such field."""
        if not self.lists:
            return offset
        for at, count, size, source, struct_ in self.lists:
            if at <= offset < at + count * size:
                i, inner = divmod(offset - at, size)
                old = struct_.old(inner)
                return None if old is None else source + i * struct_.size + old
        return offset - LEVEL


def read(drm, crm=None):
    """The Source of a unit's .drm. A file without a known version is read as one of July."""
    d = Drm(drm)
    layout = find(d.body)
    if layout is None or layout is JULY or _is_converted(d, layout):
        return Source(drm)
    return _to_july(d, crm, layout)


def _is_converted(d, layout):
    """True for a level that the port's launcher has put into July's layout. The old version word stays in it, and
    May's is at July's place. Only a level as it is on the disc has the pointer to its signals at the old place."""
    terrain = d.ptr(0)
    return terrain is not None and not d.is_ptr(terrain + layout.terrain.old(SIGNALS))


def _to_july(d, crm, layout):
    old = bytes(d.body).ljust((len(d.body) + 3) // 4 * 4, b"\0")
    body, pointers, lists = bytearray(LEVEL) + old, [LEVEL + r for r in d.reloc], []
    for r in d.reloc:
        struct.pack_into("<I", body, LEVEL + r, struct.unpack_from("<I", old, r)[0] + LEVEL)

    def copy(source, count, struct_, size, at=None, limit=None):
        """`count` structs of the old image in July's layout, at `at` or behind all."""
        if count < 0 or source + count * struct_.size > len(old) and limit is None:
            raise ValueError("%d structs at 0x%x are outside the file" % (count, source))
        if at is None:
            at = len(body)
            body.extend(bytes(size * count))
        for i in range(count):
            a, b = source + i * struct_.size, at + i * size
            for x, y, n in struct_.parts:
                n = n if limit is None else max(min(n, limit - x), 0)
                body[b + y:b + y + n] = body[LEVEL + a + x:LEVEL + a + x + n]
                pointers.extend(b + y + k for k in range(0, n, 4) if a + x + k in d.reloc)
        lists.append((at, count, size, source, struct_))
        return at

    # some levels are shorter than their build's Level: it ends where the first data begins
    first = min([v for v in (struct.unpack_from("<I", old, r)[0] for r in d.reloc) if v > 0] + [layout.level.size])
    copy(0, 1, layout.level, LEVEL, 0, first & ~3)
    t = d.ptr(0)
    terrain = copy(t, 1, layout.terrain, TERRAIN)
    struct.pack_into("<I", body, 0, terrain)

    start, end = d.ptr(t + 0x34), d.ptr(t + 0x38)
    if layout.texture and start is not None and end is not None:
        size = layout.texture.size
        count = (end - start) // size
        at = copy(start, count, layout.texture, TEXTURE)
        struct.pack_into("<II", body, terrain + 0x34, at, at + count * TEXTURE)
        for i in range(d.s32(t + 0x14)):        # a face has the offset of its entry, or of its signals
            f = LEVEL + d.ptr(t + 0x20) + i * FACE
            to = struct.unpack_from("<H", body, f + 10)[0]
            if to != 0xFFFF and not body[f + 6] & 0xC0:
                struct.pack_into("<H", body, f + 10, to // size * TEXTURE)
    if layout.intro and d.ptr(t + 0xC) is not None:
        struct.pack_into("<I", body, terrain + 0xC, copy(d.ptr(t + 0xC), d.s32(t + 8), layout.intro, INTRO))
    if layout.level.old(BLOCK) is None:
        block = struct.unpack_from("<4i", crm, CRM_BLOCK) if crm and len(crm) >= CRM_BLOCK + 16 else (0, 0, 512, 256)
        struct.pack_into("<4h", body, BLOCK, *block)

    d.body, d.reloc_order = body, sorted(set(pointers))
    return Source(d.to_bytes(), layout.signals, tuple(lists))
