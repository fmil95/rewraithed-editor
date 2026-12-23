"""An invented room, built by code, for the tests. Nothing in it is from the game.

Two groups: "floor", a square of two faces with three more textured faces on
its corners, and "lift" (ID 5), one face that is stored moved by LIFT and
shares two vertices with the floor. A third group (ID -1) has the trigger
faces of one doorway. Pages: 4-, 8- and 16-bit.

drm() writes the same room in the layout of three builds. The offsets are here
a second time, and not taken from viewer/layouts.py: that is what is tested.
"""

import struct

VERTICES = [(0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0), (50, 50, 80),    # the floor, and a point above
            (100, 40, 0), (100, 60, 0), (100, 60, 30), (100, 40, 30)]            # the doorway
COLOURS = [(128, 128, 128), (10, 20, 30), (40, 50, 60), (70, 80, 90), (100, 110, 120)] + [(1, 2, 3)] * 4
MORPH = {2: (7, -8, 9), 4: (0, 0, 40)}          # vertex -> how far it moves in the spectral realm
SPECTRAL = [0x7C1F, 0x03E0, 0x001F, 0x7C00, 0x1234] + [0x0421] * 4
LIFT = (1000, 0, 500)
QUAD = [VERTICES[5], VERTICES[6], VERTICES[7]], [VERTICES[5], VERTICES[7], VERTICES[8]]
DOOR, OTHER_SIDE = 3, "test2,4"

# video memory: x and y of the room's block, and its size, in halfwords
BLOCK = (0, 0, 256, 16)
PALETTE_4, PALETTE_8 = (512 + 128, 2), (512 + 128, 3)
PAGE_4, PAGE_8, PAGE_16 = 8, 9 | 1 << 7, 11 | 2 << 7         # tpage: x / 64, colour mode in bits 7-8


def clut(x, y):
    return y << 6 | x >> 4


TEXTURES = [   # u0 v0 clut  u1 v1 tpage  u2 v2 attr
    (0, 0, clut(*PALETTE_4), 7, 0, PAGE_4, 7, 1, 0),
    (0, 0, clut(*PALETTE_4), 7, 1, PAGE_4, 0, 1, 0x2000),
    (2, 0, clut(*PALETTE_8), 5, 0, PAGE_8, 5, 1, 0),
    (1, 1, 0, 3, 1, PAGE_16, 3, 2, 0),
    (4, 0, clut(*PALETTE_8), 7, 1, PAGE_8, 4, 1, 0),
]
NO_TEXTURE = 0xFFFF
FACES = [(0, 1, 2, 0), (0, 2, 3, 1), (0, 1, 4, 2), (1, 2, 4, 3), (2, 3, 4, NO_TEXTURE), (3, 3, 0, 0),    # the floor
         (0, 1, 4, 4),                                                                                    # the lift
         (5, 6, 7, "door"), (5, 7, 8, "door")]                                                            # the doorway
TREES = [(0, 6, 0, (0, 0, 0)), (6, 1, 5, LIFT), (7, 2, -1, (0, 0, 0))]     # first face, faces, ID, offset
INTROS = [("lamp", 1, 77, (10, 20, 0), 1024, (0, 0, 0), 0x80000001), ("lamp", 2, 78, (30, 20, 0), 0, (0, 0, -15), 0),
          ("marker", 0, 79, (1, 1, 1), 0, (0, 0, 0), 0)]


def texels():
    """The block, row by row, as halfwords: each one tells where it is."""
    w, h = BLOCK[2:]
    out = [[(y * 37 + x * 5) & 0x7FFF for x in range(w)] for y in range(h)]
    out[0][0:2], out[1][0:2] = [0x3210, 0x7654], [0xBA98, 0xFEDC]      # the 4-bit page: each palette entry once
    for y in range(2):
        out[y][64:68] = [2 * x + 8 * y | (2 * x + 8 * y + 1) << 8 for x in range(4)]     # the 8-bit page, too
    out[1][192 + 3] = 0                                                 # a clear texel in the 16-bit page
    out[2][128:144] = [0] + [0x0400 * k + k for k in range(1, 16)]      # palettes: colour 0 is clear
    out[3][128:256] = [0] + [0x0020 * k + 3 for k in range(1, 128)]
    return out


class Image:
    """A relocatable file: blocks, and the places of the pointers between them."""

    def __init__(self, size):
        self.body, self.pointers = bytearray(size), []

    def add(self, data):
        self.body += b"\0" * (-len(self.body) % 4)
        at = len(self.body)
        self.body += data
        return at

    def point(self, at, to):
        struct.pack_into("<I", self.body, at, to)
        self.pointers.append(at)

    def file(self):
        self.body += b"\0" * (-len(self.body) % 4)
        n = len(self.pointers)
        head = struct.pack("<%di" % (n + 1), n, *self.pointers)
        return head.ljust((n + 512) // 512 * 2048, b"\0") + bytes(self.body)


class July:
    level, version, version_at, name, numbers, block, signals = 0x188, 0x3C20413B, 0xF0, 0x98, 0x78, 0x9C, 0xD0
    stream_id = 0xF8
    terrain = 0x54
    fields = {"morph": 0x3C, "colours": 0x40, "trees": 0x44, "tree": 0x48, "signals": 0x50}
    texture, intro = 12, 0x4C
    lost = ()                       # signals that July does not have: (kind, words)
    stream, end = 18, 15


class April(July):
    level, version, version_at, signals, stream_id = 0x178, 0x3C204137, 0xE8, 0xD0, 0xF0
    terrain = 0x5C
    fields = {"morph": 0x44, "colours": 0x48, "trees": 0x4C, "tree": 0x50, "signals": 0x58}
    lost = ((67, 1), (70, 0), (79, 3), (0, 1))
    stream, end = 78, 60


class February(April):
    level, version, version_at, name, numbers, block, signals = 0x170, 0x3C204129, 0xE0, 0x90, 0x70, None, 0xC8
    stream_id = 0xE8
    texture, intro = 16, 0x50
    lost = ((67, 2), (69, 1), (70, 1), (34, 0))


BUILDS = {"july": July, "april": April, "february": February}


def _name(text):
    return text.encode().ljust(16, b"\0")


def crm():
    rows = texels()
    return bytes(20) + struct.pack("<4i", *BLOCK) + b"".join(struct.pack("<%dH" % len(r), *r) for r in rows)


def drm(name="test1", door=DOOR, to=OTHER_SIDE, at=(0, 0, 0), record=True, more=(), intros=INTROS, build="july",
        move=(0, 0, 0), vertices=None, faces=FACES, textures=TEXTURES, short=0):
    """The room's level file. `at`: how far its doorway is moved. `more`: doorways
    without trigger faces, (door, to, at). `move`: how far all of it is moved.
    `short`: bytes that are missing at the end of the Level."""
    b = BUILDS[build]
    f = Image(b.level - short)
    pack = lambda fmt, *v: struct.pack("<" + fmt, *v)       # noqa: E731
    away = lambda p: tuple(a + b for a, b in zip(p, move))  # noqa: E731
    terrain = f.add(bytes(b.terrain))
    struct.pack_into("<i", f.body, terrain, 0x7777)
    f.point(0, terrain)
    f.point(b.name, f.add(_name(name)))
    if b.block is not None:
        struct.pack_into("<hhhh", f.body, b.block, *BLOCK)
    struct.pack_into("<I", f.body, b.version_at, b.version)
    struct.pack_into("<i", f.body, b.stream_id, 1234)
    for field in (0x2C, 0x3C, 0x40) if b.terrain > July.terrain else ():
        f.point(terrain + field, terrain)                   # what July's Terrain does not have

    def block(field, data):
        f.point(terrain + field, f.add(data))
        return struct.unpack_from("<I", f.body, terrain + field)[0]

    places = vertices or VERTICES
    moved = [away(tuple(a + b for a, b in zip(v, at)) if i > 4 else v) for i, v in enumerate(places)]
    block(0x1C, b"".join(pack("hhhHBBBB", *v, 0, *c, 0) for v, c in zip(moved, COLOURS)))
    other = b"".join(pack("i", kind) + pack("i", 60) * words for kind, words in b.lost)      # 60: as if it was an end mark
    lists = (pack("ihh", 1 + len(b.lost), door, 0) + other + pack("iii", b.stream, door, 99) + _name(to) + pack("i", b.end) +
             pack("ihhi", 0, 0, 0, b.end))
    f.point(b.signals, block(b.fields["signals"], lists))
    f.point(b.signals + 4, f.add(b""))
    face_list = block(0x20, b"".join(pack("HHHBbHH", i, j, k, 0x44 if t == "door" else 0, 0, 0,
                                          0 if t == "door" else t if t == NO_TEXTURE else b.texture * t)
                                     for i, j, k, t in faces))
    start = block(0x34, b"".join(pack("BBHBBHBBH", *t).ljust(b.texture, b"\x77") for t in textures))
    f.point(terrain + 0x38, start + b.texture * len(textures))
    link = b.intro - July.intro
    block(0x0C, b"".join(_name(n) + pack("ii", num, uid) + b"\x77" * link +
                         (pack("4h4hiI", 0, 0, turn, 0, *away(p), 640, 0, flags).ljust(0x28, b"\0") + pack("6h", 0, 0, *sp, 0))
                         for n, num, uid, p, turn, sp, flags in intros))

    def doorway(number, to, at):
        corners = [away(tuple(a + b for a, b in zip(c, at))) for tri in QUAD for c in tri]
        lo, hi = (tuple(g(c) for c in zip(*corners)) for g in (min, max))
        return (_name(to) + pack("ii", number, 99) + pack("4h4hi", *lo, 0x12, *hi, 0, 0) +
                b"".join(pack("4h", *c, 0) for c in corners))

    doors = [(door, to, at)] * record + list(more)
    block(0x30, pack("i", len(doors)) + b"".join(doorway(*x) for x in doors))
    block(b.fields["morph"], b"".join(pack("7h", *d, i, *moved[i]) for i, d in MORPH.items()) + pack("7h", 0, 0, 0, -1, 0, 0, 0))
    block(b.fields["colours"], pack("%dH" % len(SPECTRAL), *SPECTRAL))
    trees = block(b.fields["tree"], bytes(0x24 * len(TREES)))
    for i, (first, count, number, offset) in enumerate(TREES):
        leaf = f.add(bytes(0x30))
        f.point(leaf + 8, face_list + 12 * first)
        struct.pack_into("<hh", f.body, leaf + 12, count, 2)
        o = trees + 0x24 * i
        for k, to_ in ((0, leaf), (4, leaf), (8, leaf + 0x30)):
            f.point(o + k, to_)
        struct.pack_into("<hhhhhhhh", f.body, o + 12, *offset, 0, 0, 0, 0, number)
    for field, n in ((0x08, len(intros)), (0x10, len(places)), (0x14, len(faces)), (b.fields["trees"], len(TREES))):
        struct.pack_into("<i", f.body, terrain + field, n)
    struct.pack_into("<i", f.body, b.numbers, len(intros))
    return f.file()


# --- an invented Remaster -----------------------------------------------------

PAGES = {"TEXTURES.BIG": 12, "MOVIES.BIG": 4, "BONUS.BIG": 3}      # pages in each file


def texel(file, page, u, v):
    """The colour of a texel in a page file, red in the high bits: file, page and place."""
    return 0 if u == v == 1 else 0x8000 | list(PAGES).index(file) << 13 | page << 8 | (u * 3 + v) & 0xFF


def pages(file):
    """A page file: a head with the count, then the pages."""
    out = [struct.pack("<HH", 7, PAGES[file]).ljust(4096, b"\0")]
    for p in range(PAGES[file]):
        first = [texel(file, p, u, 0) for u in range(256)]         # texel() goes up by one with each row
        rows = [[c & 0xFF00 | (c + v) & 0xFF for c in first] for v in range(256)]
        rows[1][1] = 0
        out.append(b"".join(struct.pack("<256H", *r) for r in rows))
    return b"".join(out)
