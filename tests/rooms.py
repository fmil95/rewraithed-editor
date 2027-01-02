"""An invented room, built by code, for the tests. Nothing in it is from the game.

It has three groups. "floor" is a square of two faces with three more textured
faces on its corners. "lift" (ID 5) is one face that is stored moved by LIFT and
shares two vertices with the floor. The third one (ID -1) has the trigger faces
of one doorway and of one trigger.

The pages are 4-, 8- and 16-bit. The room also has a path, a marker, a plan
marker, an effect, a camera key and two events. It has a sound only with
`sound`: the prototypes before May have no such list. It has walls to climb and
gates only with marked(). Only May and July have a light for Raziel.

drm() writes the same room in the layout of five builds. The offsets are here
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
         (5, 6, 7, "door"), (5, 7, 8, "door"), (0, 1, 3, "zone")]                                         # the doorway, the trigger
TREES = [(0, 6, 0, (0, 0, 0)), (6, 1, 5, LIFT), (7, 3, -1, (0, 0, 0))]     # first face, faces, ID, offset
INTROS = [("lamp", 1, 77, (10, 20, 0), 1024, (0, 0, 0), 0x80000001), ("lamp", 2, 78, (30, 20, 0), 0, (0, 0, -15), 0),
          ("marker", 0, 79, (1, 1, 1), 0, (0, 0, 0), 0), ("campath", 29, 80, (10, 20, 90), 0, (0, 0, 0), 0)]
# UniqueID -> its path: (frames from the key before, place)
PATHS = {78: [(0, (30, 20, 0)), (12, (35, 25, 5))], 80: [(0, (10, 20, 90)), (30, (60, 20, 90)), (45, (90, 80, 95))]}
ZONE, UNIT, FAR, FARTHER = 8, 1234, 99, 1301        # the trigger's number. The rooms' own numbers: this one, the one behind the doorway, another
SOUND = (4584, (70, 30, 10))
PLAN = [((20, 80, 0), 1), ((40, 80, 0), 2)]
CAMERAS = [((-500, 10, 300), 6, (50, 50, 0)), ((0, 0, 900), 6, (0, 0, 0))]
# the room's settings. A lamp: where it is, then its colour. A theme of an old build is a longer word
THEME, FLAGS = "pl", 0x4 | 0x200 | 0x800
BACKGROUND, SPECTRAL_BACKGROUND = (210, 40, 160), (60, 200, 90)
DAY_LIGHT = [(500, 1500, 2500), (3500, 900, 2900), (1900, 3700, 2500), (1300, 2700, 700)]      # night, dawn, day, dusk
DAY_BACKGROUND = [(200, 10, 90), (20, 220, 130), (240, 10, 240), (150, 140, 250)]
LAMPS = [(4096, 0, 0, 1600, 0, 0), (0, -2896, 2896, 0, 800, 160), (0, 0, 0, 0, 0, 0)]
OTHER_LAMPS = [(0, 0, 4096, 320, 640, 960), (-1000, 2000, 3000, 16, 32, 48), (7, 8, 9, 1, 2, 3)]
RAZIEL_LIGHT = {"material": LAMPS, "spectral": OTHER_LAMPS}
LIGHTS = {"material": [OTHER_LAMPS, LAMPS], "spectral": [LAMPS]}
BARE = {"raziel": dict.fromkeys(LIGHTS), "lights": {**LIGHTS, "spectral": []}}       # for drm(): only the material groups
DARK = {"raziel": dict.fromkeys(LIGHTS), "lights": dict.fromkeys(LIGHTS)}            # no light at all
GAME_LIGHT = [(-2896, 0, 2896, 432, 432, 432), (4096, 0, 0, 432, 432, 432), (0, 2896, 2896, 432, 432, 432)]        # in program()
LIGHT_GROUPS = {77: (1, 0), 78: (0, 3)}         # UniqueID -> its group in each realm. 3: the room has no such group
EFFECTS = [("vmotest01", 4, (2, 3)), ("vmotest02", 8, (4, 1))]        # name, flags (8: it moves its vertices), vertices

# events: number, things, [(condition, action)]. A script is a row of numbers, see words(): "@3" is a thing, ".50" an
# attribute, "#7" a number, "?1" what line 1 has found
EVENTS = [
    (1, [("object", 77, UNIT), ("object", 80, UNIT), ("group", 5, UNIT), ("trigger", ZONE, UNIT), ("trigger", -5, UNIT), ("event", -3, UNIT),
         ("room", 0, UNIT), ("effect", "VMOTEST01", UNIT), ("any", "lamp?", UNIT), ("trigger", DOOR, UNIT),
         ("object", 900, FAR), ("event", 7, FARTHER), ("object", 4000, UNIT), ("trigger", 44, UNIT), ("object", SOUND[0], UNIT),
         ("trigger", -4, FAR), ("room", 0, FAR), ("group", 77, UNIT), (9, 3, UNIT)],
     [("6 5 @3 .50 #3 23 5 @5 .3 1 #207 21 5 7", "8 5 GAME .66 .73 @1 3 5 GAME .49 911 5 9"),
      ("6 5 @4 .50 5 7", None),
      (None, "8 5 @0 .5 .8 @0 .5 .8 #57 13 #23 15 3 5 @5 .26 5 9")]),
    (-3, [("object", 78, UNIT)], [(None, "8 5 @0 .3 0 17 5 .500 8 5 ONCE 5 ?1 .13 5 13 5 @60 5 #9 12"), (None, None)]),
]


def word(colour):
    """A colour as the 15 bits that the game keeps beside it: the clock's light starts from those."""
    return sum(c >> 3 << 5 * i for i, c in enumerate(colour))


def words(script):
    """The numbers of a script."""
    out = []
    for w in script.split():
        kind = {"@": 1, ".": 2, "#": 12, "?": 30}.get(w[0])
        out += [kind, int(w[1:])] if kind else [{"GAME": 28, "ONCE": 31}[w] if w.isalpha() else int(w)]
    return tuple(out)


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
    effects, cameras, objects, loaded, water, events, plan, sounds = 0x8, 0x58, 0x8C, 0xBC, 0xC4, 0xDC, 0xE0, 0xE8
    texture, intro = 12, 0x4C
    spectral_light, raziel = 0x54, 0x180
    lost = ()                       # signals that July does not have: (kind, words)
    stream, end, camera, shake = 18, 15, 3, 13


class April(July):
    level, version, version_at, signals, stream_id = 0x178, 0x3C204137, 0xE8, 0xD0, 0xF0
    terrain = 0x5C
    fields = {"morph": 0x44, "colours": 0x48, "trees": 0x4C, "tree": 0x50, "signals": 0x58}
    lost = ((67, 1), (70, 0), (79, 3), (0, 1))
    stream, end, camera, shake = 78, 60, 15, 48
    sounds = raziel = None


class February(April):
    level, version, version_at, name, numbers, block, signals = 0x170, 0x3C204129, 0xE0, 0x90, 0x70, None, 0xC8
    stream_id = 0xE8
    effects, cameras, objects, loaded, water, events, plan = 0x8, 0x50, 0x84, 0xB4, 0xBC, 0xD4, 0xD8
    texture, intro = 16, 0x50
    spectral_light = None
    lost = ((67, 2), (69, 1), (70, 1), (34, 0))


class February16(February):
    level, version, version_at, name, numbers, signals = 0x174, 0x3C204131, 0xE4, 0x94, 0x74, 0xCC
    stream_id = 0xEC
    effects, cameras, objects, loaded, water, events, plan = 0x8, 0x54, 0x88, 0xB8, 0xC0, 0xD8, 0xDC
    intro = 0x4C


class May(April):
    level, version, version_at, stream_id = 0x188, 0x3C204139, 0xF0, 0xF8
    sounds, raziel = 0xE8, 0x180


BUILDS = {"february": February, "february 16": February16, "april": April, "may": May, "july": July}


CLIMB, GATE = 0x200, 0x1000         # the flags of a texture entry
WALL = [(200, 0, 0), (600, 0, 0), (600, 0, 700), (200, 0, 700)]             # its front is at -Y
BARS = [(200, 900, 0), (500, 900, 0), (500, 900, 300), (200, 900, 300)]


def marked(*walls, morph={}):
    """The room with more faces, as arguments for drm(). `walls`: (corners, flags of their texture entry), and for a moving
    group its ID and how far it is moved. `morph`: how far the first corners of a wall move in the spectral realm:
    {the wall's number: [how far]}."""
    vertices, faces, textures, trees, moves = list(VERTICES), list(FACES), list(TEXTURES), list(TREES), dict(MORPH)
    for i, (corners, attr, *group) in enumerate(walls):
        n, first = len(vertices), len(faces)
        vertices += corners
        faces += [(n, n + k, n + k + 1, len(textures)) for k in range(1, len(corners) - 1)]
        textures.append((*TEXTURES[0][:8], attr))
        trees.append((first, len(faces) - first, *(group or (0, (0, 0, 0)))))
        moves.update({n + k: by for k, by in enumerate(morph.get(i, ()))})
    return dict(vertices=vertices, faces=faces, textures=textures, trees=trees, morph=moves)


def _name(text):
    return text.encode().ljust(16, b"\0")


def crm():
    rows = texels()
    return bytes(20) + struct.pack("<4i", *BLOCK) + b"".join(struct.pack("<%dH" % len(r), *r) for r in rows)


def drm(name="test1", door=DOOR, to=OTHER_SIDE, at=(0, 0, 0), record=True, more=(), intros=INTROS, build="july",
        move=(0, 0, 0), vertices=None, faces=FACES, textures=TEXTURES, short=0, events=EVENTS, paths=PATHS, sound=False,
        objects=(), trees=TREES, morph=MORPH, theme=THEME, flags=FLAGS, raziel=RAZIEL_LIGHT, lights=LIGHTS,
        number=UNIT, effects=EFFECTS):
    """The room's level file. `at`: how far its doorway is moved. `more`: doorways
    without trigger faces, (door, to, at). `move`: how far all of it is moved.
    `short`: bytes that are missing at the end of the Level. `objects`: those that it loads. `raziel`, `lights`: None
    for a realm that has none. `number`: the room's own. `effects`: the name can be None."""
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
    struct.pack_into("<i", f.body, b.stream_id, number)
    for field in (0x2C, 0x3C, 0x40) if b.terrain > July.terrain else ():
        f.point(terrain + field, terrain)                   # what July's Terrain does not have

    def block(field, data):
        f.point(terrain + field, f.add(data))
        return struct.unpack_from("<I", f.body, terrain + field)[0]

    places = vertices or VERTICES
    more_places = len(places) - len(VERTICES)
    moved = [away(tuple(a + b for a, b in zip(v, at)) if i > 4 else v) for i, v in enumerate(places)]
    block(0x1C, b"".join(pack("hhhHBBBB", *v, word(c), *c, 0) for v, c in zip(moved, COLOURS + COLOURS[-1:] * more_places)))
    other = b"".join(pack("i", kind) + pack("i", 60) * words for kind, words in b.lost)      # 60: as if it was an end mark
    camera = f.add(b"".join(pack("12h", *away(p), number, 1, 2, 3, 0, *away(to_), 0) for p, number, to_ in CAMERAS))
    struct.pack_into("<i", f.body, b.cameras, len(CAMERAS))
    f.point(b.cameras + 4, camera)
    door_list = pack("ihh", 1 + len(b.lost), door, 0) + other + pack("iii", b.stream, door, FAR) + _name(to) + pack("i", b.end)
    zone = pack("ihh", 2, ZONE, 0) + pack("iii", b.shake, 3, 10) + pack("ii", b.camera, 0) + pack("i", b.end)
    empty = pack("ihhi", 0, -1, 0, b.end)
    unused = pack("ihhi", 0, 12, 0, b.end)          # no face leads to it
    first = block(b.fields["signals"], door_list + zone + empty + unused)
    f.point(b.signals, first)
    f.point(b.signals + 4, f.add(b""))
    f.point(first + len(door_list) + 8 + 12 + 4, camera + 0x18)
    f.point(b.loaded, first + len(door_list + zone))
    f.point(b.water, first + len(door_list + zone))
    special = {"door": 0, "zone": len(door_list), NO_TEXTURE: NO_TEXTURE}
    face_list = block(0x20, b"".join(pack("HHHBbHH", i, j, k, 0x44 if t in ("door", "zone") else 0, 0, 0,
                                          special[t] if t in special else b.texture * t)
                                     for i, j, k, t in faces))
    block(0x24, pack("6h", 0, 0, 0, 0, 0, 0x1000))              # normals: none, and up
    struct.pack_into("<i", f.body, terrain + 0x18, 2)
    start = block(0x34, b"".join(pack("BBHBBHBBH", *t).ljust(b.texture, b"\x77") for t in textures))
    f.point(terrain + 0x38, start + b.texture * len(textures))
    link = b.intro - July.intro
    placed = block(0x0C, b"".join(_name(n) + pack("ii", num, uid) + b"\x77" * link +
                                  (pack("4h4hiI", 0, 0, turn, LIGHT_GROUPS.get(uid, (0, 0))[0], *away(p), 640, 0, bits).ljust(0x28, b"\0") +
                                   pack("6h", LIGHT_GROUPS.get(uid, (0, 0))[1], 0, *sp, 0))
                                  for n, num, uid, p, turn, sp, bits in intros))
    for i, intro in enumerate(intros):
        if intro[2] in paths:
            keys = paths[intro[2]]
            key = f.add(b"".join(pack("4h", frames, *away(p)).ljust(32, b"\0") for frames, p in keys))
            spline, turns, multi = f.add(bytes(4) + pack("hBB", len(keys), 0, 1)), f.add(bytes(4) + pack("hBB", 2, 0, 1)), f.add(bytes(0x30))
            f.point(spline, key)
            f.point(turns, f.add(bytes(20)))
            f.point(multi, spline)
            if intro[2] == 78:
                f.point(multi + 4, turns)
            f.point(placed + b.intro * i + link + 0x38, multi)

    if objects:
        f.point(b.objects, f.add(b"".join(map(_name, objects)) + b"\xFF" * 16))
    struct.pack_into("<i", f.body, b.plan, len(PLAN))
    f.point(b.plan + 4, f.add(b"".join(pack("4h", *away(p), number) for p, number in PLAN)))
    if sound:
        uid, p = SOUND
        struct.pack_into("<i", f.body, b.sounds, 1)
        place = f.add(pack("Ii", 0, uid) + bytes(12) + pack("4hii", *away(p), 0, 0, 0))
        f.point(b.sounds + 4, place)
        f.point(place, f.add(bytes((0xBE, 0xEF, 3, 0))))
    struct.pack_into("<i", f.body, b.effects, len(effects))
    effect = f.add(bytes(0x3C * len(effects)))
    f.point(b.effects + 4, effect)
    for i, (n, bits, which) in enumerate(effects):
        o = effect + 0x3C * i
        struct.pack_into("<Hhhhhh", f.body, o, bits, 0, 0, 0, 0, 40)
        struct.pack_into("<i", f.body, o + 0x28, len(which))
        # a vertex that moves has its place too, and one that only changes its light has another word
        f.point(o + 0x2C, f.add(b"".join(pack("5h", v, *moved[v], 5) if bits & 8 else pack("2h", v, 5) for v in which)))
        if n:
            f.point(o + 0x38, f.add(_name(n)))
    _events(f, b.events, events, pack)
    if not short:
        _settings(f, b, theme, flags, raziel, lights, pack)

    def doorway(number, to, at):
        corners = [away(tuple(a + b for a, b in zip(c, at))) for tri in QUAD for c in tri]
        lo, hi = (tuple(g(c) for c in zip(*corners)) for g in (min, max))
        return (_name(to) + pack("ii", number, 99) + pack("4h4hi", *lo, 0x12, *hi, 0, 0) +
                b"".join(pack("4h", *c, 0) for c in corners))

    doors = [(door, to, at)] * record + list(more)
    block(0x30, pack("i", len(doors)) + b"".join(doorway(*x) for x in doors))
    block(b.fields["morph"], b"".join(pack("7h", *d, i, *moved[i]) for i, d in morph.items()) + pack("7h", 0, 0, 0, -1, 0, 0, 0))
    block(b.fields["colours"], pack("%dH" % len(places), *SPECTRAL + SPECTRAL[-1:] * more_places))
    tree = block(b.fields["tree"], bytes(0x24 * len(trees)))
    for i, (first, count, number, offset, *bits) in enumerate(trees):
        leaf = f.add(bytes(0x30))
        f.point(leaf + 8, face_list + 12 * first)
        struct.pack_into("<hh", f.body, leaf + 12, count, 2)
        struct.pack_into("<12h", f.body, leaf + 16, *([-30000] * 3 + [30000] * 3) * 2)     # a box around all of it
        o = tree + 0x24 * i
        for k, to_ in ((0, leaf), (4, leaf), (8, leaf + 0x30)):
            f.point(o + k, to_)
        struct.pack_into("<hhhhhhhh", f.body, o + 12, *offset, *(bits or (0,)), 0, 0, 0, number)
    for field, n in ((0x08, len(intros)), (0x10, len(places)), (0x14, len(faces)), (b.fields["trees"], len(trees))):
        struct.pack_into("<i", f.body, terrain + field, n)
    struct.pack_into("<i", f.body, b.numbers, len(intros))
    return f.file()


def light_group(lamps):
    """Two matrices: a row is where a lamp is, and in the second one a column is its colour."""
    return b"".join(struct.pack("<9h", *numbers).ljust(32, b"\0") for numbers in
                    ([n for lamp in lamps for n in lamp[:3]], [lamp[3 + c] for c in range(3) for lamp in lamps]))


def program():
    """The game's program on its disc: it has the light for objects without one."""
    return b"PS-X EXE" + bytes(range(1, 97)) + light_group(GAME_LIGHT) + bytes(range(1, 97))


def _settings(f, b, theme, flags, raziel, lights, pack):
    """The music, the lights and the colours of the day."""
    if theme is not None:
        f.point(b.version_at + 4, f.add(theme.encode() + b"\0"))
    struct.pack_into("<i", f.body, b.signals - 4, flags)
    f.body[0x3C:0x3F], f.body[0x40:0x43] = bytes(BACKGROUND), bytes(SPECTRAL_BACKGROUND)
    struct.pack_into("<12h12B", f.body, b.version_at + 0x4C, *sum(DAY_LIGHT, ()), *sum(DAY_BACKGROUND, ()))
    for i, realm in enumerate(("material", "spectral")):
        at = (0x4, b.spectral_light)[i]
        if at is not None and lights[realm] is not None:
            head = f.add(pack("4Bii", 0, 0, 0, 0, len(lights[realm]), 0))
            f.point(at, head)
            if lights[realm]:
                f.point(head + 8, f.add(b"".join(map(light_group, lights[realm]))))
        if b.raziel is not None and raziel[realm]:
            f.point(b.raziel + 4 * i, f.add(light_group(raziel[realm])))


def _events(f, field, events, pack):
    """The events of a room, with the Level's pointer to them at `field`."""
    kinds = {kind: i for i, kind in enumerate("object any event group room trigger effect".split(), 1)}
    top = f.add(pack("i", len(events)) + bytes(4 * len(events)))
    f.point(field, top)
    for i, (number, things, actions) in enumerate(events):
        o = f.add(pack("2hBB5h", number, len(things), len(actions), 0, 0, 0, 0, 0, 0).ljust(0x1C, b"\0"))
        f.point(top + 4 + 4 * i, o)
        lists = [f.add(bytes(4 * max(n, 1))) for n in (len(things), len(actions), len(actions))]
        for k, at in enumerate(lists):
            f.point(o + 0x10 + 4 * k, at)
        for j, (kind, value, unit) in enumerate(things):
            kind = kinds.get(kind, kind)
            if kind == 1:
                body = pack("hhii", kind, 0, unit, value)
            elif kind == 7:
                body = pack("hhi", kind, 0, unit) + value.encode().ljust(12, b"\0")
            else:
                body = pack("hhi", kind, 0 if kind == 2 else value, unit)
            thing = f.add(body.ljust(20, b"\0"))
            if kind == 2:
                f.point(thing + 8, f.add(_name(value)))
            f.point(lists[0] + 4 * j, thing)
        for j, codes in enumerate(actions):
            for at, script in zip(lists[1:], codes):
                if script is not None:
                    row = words(script)
                    code = f.add(pack("HHI", len(row), 0, 0))
                    f.point(code + 4, f.add(pack("%dh" % len(row), *row)))
                    f.point(at + 4 * j, code)


# --- an invented character ------------------------------------------------------

MONSTER, RAZIEL = 0xACE00065, 0x00BB0631        # the first word of their data
BONES = [((0, 0, 100), -1), ((10, 0, 20), 0), ((0, -5, 30), 1)]                 # place in the parent's space, parent
CORNERS = [(-20, 0, 0), (20, 0, 0), (0, 0, 40)]                                 # of a bone's own triangle, in its space
PLAIN = (200, 100, 50)
# corners, number in TEXTURES or a colour. A bone has its three vertices, in order. These look to the front (-Y)
BODY = [(0, 1, 2, 0), (3, 4, 5, 2), (6, 7, 8, PLAIN), (0, 1, 5, 1), (1, 3, 8, 3)] + [(i, i + 3, 8 - i, 4) for i in range(2)] + \
    [(0, i, 8, 4) for i in (4, 5, 7)]
SKIN = [(128, 128, 128), (128, 128, 128), (64, 128, 255), (128, 128, 128), (128, 128, 128)]      # each texture's own colour


# The mark of a monster in each build -> where its data has its counts, its lists, and in a kind the count of its sections
MONSTERS = {0xACE0005B: (0x27, 0x30, 0x29), 0xACE0005C: (0x2B, 0x34, 0x2A), 0xACE00060: (0x2B, 0x34, 0x2A),
            0xACE00062: (0x2B, 0x34, 0x2A), 0xACE00065: (0x28, 0x30, 0x2A)}
OLD, OLD_RAZIEL = 0xACE0005B, 0x00BB0628                    # February 4
# An animation: ms from key to key, keys, and for each section of the body its tracks: (bone, value 0 to 8, kind, numbers).
# Or the object that lends it, and its number there
WAVE = 100, 3, [[(0, 7, "raw", 0, -30, -50), (1, 0, "same", 1024)], [(2, 2, "lines", 100, (2, -50)), (2, 6, "steps", 1, 0, 4, 12, 0)]]
# What a monster plays: the rows (a clip for each section), the row of each role, of each attack and of each idle
PLAYS = {"rows": [(0, 0), (1, 2), (3, -1)], "roles": {2: 1, 10: 0, 3: 0, 5: 7}, "attacks": [2, 1], "idles": [1, 0], "sections": 2}


def _track(kind, *numbers):
    words = [n & 0xFFFF for n in numbers if isinstance(n, int)]
    if kind == "same":
        words = [0x2000] + words
    elif kind == "steps":               # the first step's place in the table, the value before the first key, 4 bits for each key
        index, start, *bits = words
        words = [0x4000 | index, start] + [sum(n << 4 * i for i, n in enumerate(bits[at:at + 4])) for at in range(0, len(bits), 4)]
    elif kind == "lines":               # the first value, then (keys, how far) for each line
        lines = [keys << 11 | way & 0x7FF for keys, way in numbers[1:]]
        words = [0x6000 | 1 + len(lines), words[0]] + lines
    return struct.pack("<%dH" % len(words), *words)


def _clip(f, clip, bones, old):
    """An animation in the file. Its sections are one behind the other."""
    if isinstance(clip[0], str):
        name, number = clip
        if old:
            at = f.add(struct.pack("<Iii", 0x0FACE0FF, number, 0))
            f.point(at + 8, f.add(name.encode() + b"\0"))
            return at
        return f.add(struct.pack("<Ih", 0x0FACE0FF, number) + name.encode() + b"\0")
    step, keys, sections = clip
    head = struct.pack("<H3B7x4x", keys, len(sections), 20, step // 20) if old else \
        struct.pack("<4BHh8x4x", len(sections), 33, 33, 33, keys, step)
    has = {(bone, value) for tracks in sections for bone, value, *_ in tracks}
    kinds, width = [k for k in range(3) if any(value // 3 == k for _, value in has)], (3 * bones + 7) // 8
    flags = bytes([sum(1 << k for k in kinds)]) + b"".join(
        sum(1 << 3 * bone + value % 3 for bone, value in has if value // 3 == k).to_bytes(width, "little") for k in kinds)
    at = f.add(head + bytes(4 * len(sections)) + flags)
    data, starts = b"", []
    for tracks in sections:
        starts.append(len(data))
        data += b"".join(_track(*track) for _, _, *track in sorted(tracks, key=lambda t: t[:2]))
    data = f.add(data)
    for i, start in enumerate(starts):
        f.point(at + len(head) + 4 * i, data + start)
    return at


def _plays(f, data, mark, rows, roles, attacks, idles, sections):
    counts, lists, count = MONSTERS[mark]
    struct.pack_into("<b", f.body, data + counts, 1)
    struct.pack_into("<b", f.body, data + counts + 2, len(attacks))
    struct.pack_into("<2b", f.body, data + counts + 4, len(rows), len(idles))
    kind = f.add(bytes(0x54))
    f.body[kind + count] = sections
    f.point(kind, f.add(bytes(roles.get(i, 0xFF) for i in range(46))))
    kinds = f.add(bytes(4))
    f.point(kinds, kind)
    for at, block in ((0, kinds), (8, f.add(b"".join(bytes(0x1B) + bytes([row] + [9] * 4) for row in attacks))),
                      (0x10, f.add(b"".join(bytes(12) + struct.pack("<4b", *(*row, -1, -1, -1)[:4]) for row in rows))),
                      (0x14, f.add(b"".join(bytes([row, 9, 9, 9]) for row in idles)))):
        f.point(data + lists + at, block)


def character(mark=MONSTER, bones=BONES, bodies=(BODY, BODY[:3]), clips=2, moves=(), plays=None):
    """An object's file with a model for each of `bodies`. `mark`: None for an object without data. `clips`: how many
    animations it says that it has. `moves`: they are there too, see WAVE. `plays`: see PLAYS."""
    f = Image(0x4C)
    pack = lambda fmt, *v: struct.pack("<" + fmt, *v)       # noqa: E731
    struct.pack_into("<hh", f.body, 0x08, len(bodies), len(moves) or clips)
    models = f.add(bytes(4 * len(bodies)))
    f.point(0x0C, models)
    if mark is not None:
        data = f.add(pack("I", mark) + bytes(0x50 if plays else 0))
        f.point(0x1C, data)
        if plays:
            _plays(f, data, mark, **plays)
    if moves:
        entries = f.add(bytes(4 * len(moves)))
        f.point(0x10, entries)
        for i, clip in enumerate(moves):
            if clip:
                f.point(entries + 4 * i, _clip(f, clip, len(bones), mark in (OLD, OLD_RAZIEL)))
    for i, faces in enumerate(bodies):
        model = f.add(bytes(0x38))
        f.point(models + 4 * i, model)
        lists = (0x00, 3 * len(bones), b"".join(pack("4h", *c, 0) for _ in bones for c in CORNERS)), \
            (0x10, len(faces), b"".join(pack("3HBB4B", *face, 0, 5, *look, 0) if isinstance(look, tuple) else pack("3HBBI", *face, 0, 7, 0)
                                        for *face, look in faces)), \
            (0x18, len(bones), b"".join(pack("4h2h3hhi", 0, 0, 0, 0, 3 * n, 3 * n + 2, *at, parent, 0)
                                        for n, (at, parent) in enumerate(bones)))
        for field, count, data in lists:
            struct.pack_into("<i", f.body, model + field, count)
            f.point(model + field + 4, f.add(data))
        first = struct.unpack_from("<I", f.body, model + 0x14)[0]
        for n, (*_, look) in enumerate(faces):
            if not isinstance(look, tuple):
                f.point(first + 12 * n + 8, f.add(pack("BBHBBHBBH4B", *TEXTURES[look][:8], 0, *SKIN[look], 0x34)))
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
