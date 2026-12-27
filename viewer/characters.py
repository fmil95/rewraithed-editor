"""The characters of a build: Raziel, the monsters, and the others that move with bones.

An object is a file of its own, \\kain2\\object\\<name>\\<name>.drm, and a level
lists the objects that it loads. find() reads all of them, and takes a
character by what its file says, not by its name:

    a monster     its data starts with the mark of the monsters' code
    Raziel        his data has a mark of its own
    the others    BONES bones or more, and more than one animation

A model is in pieces. Each vertex belongs to one bone, and has its place in the
space of that bone. A bone has its place in the space of its parent. rest()
adds the places: all bones without a turn, as an animation finds them.

The structs are those of the game (TYPES.h: Object, Model, Segment, MVertex,
MFace, TextureMT3). They are the same in all builds. The place and the size of
the textures are in the head of the .crm, also in all builds. The Lost Levels
have characters without a .crm: they use the textures of their room.
"""

import hashlib
import struct
from dataclasses import dataclass
from typing import List, Tuple

import numpy as np

from drm import Drm
from textures import VRAM_W

from . import atlas as atl
from . import elements, layouts
from .compare import face_keys, in_both
from .sources import BuildError

# what people call them, by the names of their files. Any other character has the name of its file, in OTHERS
OTHERS = "Others"
NAMES = {
    "Main": {"raziel": "Raziel", "kain": "Kain"},
    "Vampires": {"skinner": "Melchahim", "wallcr": "Zephonim", "aluka": "Rahabim", "ronin": "Dumahim", "morlock": "Turelim"},
    "Bosses": {"skinbos": "Melchiah", "walboss": "Zephon", "walbosb": "Zephon's Leg", "alukabss": "Rahab",
               "roninbss": "Dumah", "morboss": "Turel"},
    "Humans": {"hunter": "Hunter", "wrshp": "Worshipper", "vlgr": "Villager", "vlgra": "Villager A", "vlgrb": "Villager B",
               "vlgrc": "Villager C", "priests": "Priestess"},
    "Spirits": {"sluagh": "Sluagh", "vwraith": "Vampire Wraith", "ariel": "Ariel"},
    OTHERS: {"moebius": "Moebius"},
}
PLAYER = "raziel"           # no level lists him: the game always has him
MONSTER, RAZIEL = 0xACE000, 0x00BB      # the upper bits of the first word of their data. The lower ones are a version
BONES = 20
DIRECTIONS, DIRECTION_OFF = 100, 12        # of directions(): the shortest run, and how far a length can be off
BODY = 10                   # faces: a soul is a monster too, but it is only a spark

OBJECTS = 0x8C              # Level.objectNameList in July
MODELS, CLIPS, MODEL_LIST, DATA = 0x08, 0x0A, 0x0C, 0x1C        # of an Object
VERTEX = np.dtype([("at", "<i2", 3), ("normal", "<u2")])
FACE = np.dtype([("corners", "<u2", 3), ("normal", "u1"), ("flags", "u1"), ("colour", "u1", 4)])
SEGMENT = np.dtype([("box", "<i2", 4), ("first", "<i2"), ("last", "<i2"), ("at", "<i2", 3), ("parent", "<i2"), ("info", "<i4")])
TEXTURE = "BBHBBHBB"        # u0 v0 palette, u1 v1 page, u2 v2
# where compare() looks at a face, as parts of its corners. The parts are sevenths: so no spot is on the edge between two
# texels, where the place of the texture in the picture would decide
SPOTS = np.array([(i, j, 7 - i - j) for i in range(8) for j in range(8 - i)]) / 7


class CharacterError(Exception):
    """The file is not a character that this reader knows, or it is damaged."""


@dataclass(frozen=True)
class Character:
    name: str
    rooms: Tuple[str, ...]      # that load it. Raziel has none
    models: int
    bones: int                  # of the first model
    clips: int
    digest: str                 # the same for the same files

    @property
    def label(self):
        return next((names[self.name] for names in NAMES.values() if self.name in names), self.name)

    @property
    def group(self):
        return next((group for group, names in NAMES.items() if self.name in names), OTHERS)


@dataclass
class Model:
    name: str
    build: str
    number: int
    vertices: np.ndarray        # (vertices, 3) in the space of their bones, in game units, Z up
    bone: np.ndarray            # each vertex's bone, -1: none
    places: np.ndarray          # (bones, 3) in the space of the parent
    parents: List[int]          # -1: none
    faces: np.ndarray           # (faces, 3)
    colours: np.ndarray         # (faces, 3) bytes, 128 leaves a texel as it is
    uv: np.ndarray              # (faces, 3, 2)
    image: np.ndarray           # (height, width, 4) bytes, the top row first. A face without a texture is on a white texel
    problems: List[str]
    normals: np.ndarray         # each vertex's number in directions()

    def rest(self):
        """(where each vertex is, where each bone is), without an animation."""
        at = np.zeros((len(self.places) + 1, 3), int)       # the last one is that of a vertex without a bone
        for i, parent in enumerate(self.parents):
            at[i] = self.places[i] + (at[parent] if 0 <= parent < i else 0)
        return self.vertices + at[self.bone], at[:-1]

    def posed(self, turns, places):
        """The same with a matrix and a place for each bone (animation.pose)."""
        turns, at = np.concatenate([turns, [np.eye(3)]]), np.concatenate([places, np.zeros((1, 3))])
        return np.einsum("nij,nj->ni", turns[self.bone], self.vertices) + at[self.bone], places


@dataclass
class Changes:
    """What is not the same in two versions of a model."""
    same: int                   # faces at the same place
    removed: int
    new: int
    painted: int                # of the same ones: those with another texture or colour
    bones: Tuple[int, int]
    moved: int                  # of the bones that both have: those with another place or another parent

    @property
    def any(self):
        return bool(self.removed or self.new or self.painted or self.moved or self.bones[0] != self.bones[1])


def compare(first, second):
    """The Changes from one Model to another, both without an animation."""
    (places, looks), (others, their_looks) = _looks(first), _looks(second)
    same = int(in_both(places, others)[0].sum())
    bones = len(first.parents), len(second.parents)
    both = min(bones)
    moved = (first.places[:both] != second.places[:both]).any(1) | (np.array(first.parents[:both]) != second.parents[:both])
    return Changes(same, len(places) - same, len(others) - same, same - int(in_both(looks, their_looks)[0].sum()), bones, int(moved.sum()))


def _looks(model):
    """(a value for the place of each face, one for its place with all that is drawn on it)."""
    corners = model.rest()[0][model.faces]
    order = np.lexsort(np.moveaxis(corners, -1, 0))[..., None]      # a face can start with another corner in the other version
    at = SPOTS @ np.take_along_axis(model.uv, order, 1)
    height, width = model.image.shape[:2]
    texels = model.image[((1 - at[..., 1]) * height).astype(int), (at[..., 0] * width).astype(int)]
    rows = np.concatenate([np.take_along_axis(corners, order, 1).reshape(-1, 9), model.colours, texels.reshape(-1, 4 * len(SPOTS))], 1)
    return face_keys(corners), np.array([hash(row.tobytes()) for row in rows.astype("i4")], "i8")


def groups(found, search=""):
    """[(group, [Character])], in the order of NAMES. `search`: only those with this text in a name or in their group's."""
    order = {name: i for i, name in enumerate(name for names in NAMES.values() for name in names)}
    text, out = search.strip().lower(), {group: [] for group in NAMES}
    for c in sorted(found, key=lambda c: (order.get(c.name, len(order)), c.name)):
        if any(text in name.lower() for name in (c.name, c.label, c.group)):
            out[c.group].append(c)
    return [(group, mine) for group, mine in out.items() if mine]


def path(name, ext="drm"):
    return "\\kain2\\object\\%s\\%s.%s" % (name, name, ext)


def read(build, name, rooms, ext="drm"):
    """A file of an object. In some builds only the directories of the rooms that load it have it."""
    return build.read(path(name, ext), rooms[0] if rooms else None)


def _try_crm(build, name, rooms):
    try:
        return read(build, name, rooms, "crm")
    except BuildError:
        return None


def _model_at(d, number):
    """The place of a model, or None."""
    models = d.ptr(MODEL_LIST) if number < d.s16(MODELS) else None
    return None if models is None else d.ptr(models + 4 * number)


def mark(d):
    """The first word of an object's data. It tells the kind and the version of that data. 0: there is none."""
    return d.unpack("I", d.ptr(DATA))[0] if d.is_ptr(DATA) else 0


def _is_character(d):
    model = _model_at(d, 0)
    if model is None:
        return False            # it has only animations, for others
    if mark(d) >> 8 == MONSTER or mark(d) >> 16 == RAZIEL:
        return d.s32(model + 0x10) >= BODY
    return d.s32(model + 0x18) >= BONES and d.s16(CLIPS) > 1


def _objects(d):
    """The names of the objects that a level loads. vrambudget.object_names has the same, but for the layout of July only.
    layouts.read() makes that layout from any level, and takes ten times as long as this."""
    at, names = d.ptr((layouts.find(d.body) or layouts.JULY).level.old(OBJECTS)), []
    while at is not None and d.body[at] != 0xFF:
        names.append(d.cstr(at, 16).lower())
        at += 16
    return names


def find(build):
    """The Characters of a build, in the order of their names, with None in between. Each step reads one file or two, so
    that a window does not have to wait."""
    if build.whole:
        yield from build.steps()
    rooms = {PLAYER: []}
    for unit in build.units():
        try:
            for name in dict.fromkeys(_objects(Drm(build.read_unit(unit)))):
                rooms.setdefault(name, []).append(unit)
        except elements.BROKEN + (BuildError, OSError):
            pass                # a room that cannot be read: the viewer says so when it is opened
        yield None
    for name, units in sorted(rooms.items()):
        found = None
        try:
            drm = read(build, name, units)
            d = Drm(drm)
            if _is_character(d):
                digest = hashlib.sha1(drm + (_try_crm(build, name, units) or b"")).hexdigest()
                found = Character(name, tuple(units), d.s16(MODELS), d.s32(_model_at(d, 0) + 0x18), max(d.s16(CLIPS), 0), digest)
        except elements.BROKEN + (BuildError, OSError):
            pass                # some rooms list an object that the build does not have
        yield found


def load(build, character, number=0):
    """A Model of a Character in an open build."""
    name, rooms = character.name, character.rooms
    try:
        return from_files(name, build.name, read(build, name, rooms), number, *_textures(build, name, rooms))
    except (BuildError, OSError) as e:
        raise CharacterError(str(e)) from e


def _textures(build, name, rooms):
    """(the texels for atlas.build or None, what is wrong with them)."""
    if build.pages:
        return atl.from_pages(build.pages), ""
    crm = _try_crm(build, name, rooms)
    if crm is not None:
        return atl.from_memory(block(crm), crm), ""
    for unit in rooms:
        try:
            crm = build.read_unit(unit, "crm")
            level = Drm(layouts.read(build.read_unit(unit), crm).data)
            return atl.from_memory(level.unpack("4h", layouts.BLOCK), crm), ""
        except elements.BROKEN + (BuildError,):
            continue
    return None, "no .crm: it has no textures"


def block(crm):
    """The place and the size of the texels of an object. A damaged head gives none."""
    found = struct.unpack_from("<4i", crm, layouts.CRM_BLOCK) if len(crm) >= layouts.CRM_BLOCK + 16 else (0,)
    return found if len(found) == 4 and all(abs(n) <= VRAM_W for n in found) else (0, 0, 0, 0)


def from_files(name, build, drm, number=0, texels=None, problem="no .crm: it has no textures"):
    """The Model `number` of an object's .drm. `texels`: see atlas.build."""
    try:
        d = Drm(drm)
        model = _model_at(d, number)
        if model is None:
            raise ValueError("it has no model %d" % (number + 1))
        return _model(name, build, d, number, model, texels, [] if texels else [problem])
    except elements.BROKEN as e:
        raise CharacterError("%s (%s) cannot be read: %s" % (name, build, e)) from e


def directions(program):
    """The table that a vertex has its normal from (gNormalList), (count, 3) with 1 as the length, or None. It is in the
    game's program (disc.CdImage.program): the longest run of directions with a length of one."""
    best = ()
    for start in (0, 4):                    # three shorts and one that is free, on a whole word
        rows = np.frombuffer(program[start:].ljust(8, b"\0"), "<i2", max(len(program) - start, 8) // 8 * 4).reshape(-1, 4)
        others = np.flatnonzero(np.abs(np.linalg.norm(rows[:, :3].astype(float), axis=1) - 4096) > DIRECTION_OFF)
        ends = np.concatenate([[-1], others, [len(rows)]])
        longest = np.diff(ends).argmax()
        best = max(best, rows[ends[longest] + 1:ends[longest + 1]], key=len)
    return best[:, :3] / 4096 if len(best) >= DIRECTIONS else None


def _list(d, at, struct_):
    """The structs of a list: its count, and 4 bytes behind that the pointer to it."""
    count = d.s32(at)
    if not 0 <= count * struct_.itemsize <= len(d.body):
        raise ValueError("a list of %d at 0x%x" % (count, at))
    return np.frombuffer(bytes(d.body), struct_, count, d.ptr(at + 4)) if count else np.zeros(0, struct_)


def _model(name, build, d, number, model, texels, problems):
    vertices, faces, segments = (_list(d, model + at, s) for at, s in ((0, VERTEX), (0x10, FACE), (0x18, SEGMENT)))
    bone = np.full(len(vertices), -1)
    for i, s in enumerate(segments):
        if 0 <= s["first"] <= s["last"]:
            bone[s["first"]:s["last"] + 1] = i

    first = d.ptr(model + 0x14)
    corners = faces["corners"].astype(int)
    a, b, c = corners.T
    there = corners.max(1, initial=0) < len(vertices)
    if not there.all():
        problems.append("%d faces name a vertex that is not there" % (~there).sum())
    kept = np.flatnonzero(there & (a != b) & (b != c) & (a != c))       # without a surface a mesh cannot hold it

    pages, texture = {}, np.full(len(kept), -1)
    places, colours = np.zeros((len(kept), 3, 2), int), faces["colour"][kept, :3] // 2      # a white texel is not 128 but 255
    for n, i in enumerate(kept.tolist()):
        colour = first + i * FACE.itemsize + 8
        if d.is_ptr(colour):                    # to its texture: that has the colour too
            at = d.ptr(colour)
            u0, v0, clut, u1, v1, tpage, u2, v2 = d.unpack(TEXTURE, at)
            texture[n], places[n] = pages.setdefault((tpage, clut), len(pages)), ((u0, v0), (u1, v1), (u2, v2))
            colours[n] = d.unpack("3B", at + 12)

    white = np.full((1, 1, 4), 255, "u1")
    image, uv, plain = white, np.full((len(kept), 3, 2), 0.5), (texture < 0) | (not texels)
    if pages and texels:
        atlas = atl.build(texels, list(pages), places, texture, problems)
        atlas.image = image = np.concatenate([atlas.image, np.repeat(white, atlas.image.shape[1], 1)])
        uv = atlas.uv(places, texture)
        uv[plain] = 0.5 / np.array(image.shape[1::-1])
    return Model(name, build, number, vertices["at"].astype(int), bone, segments["at"].astype(int),
                 segments["parent"].tolist(), corners[kept], colours, uv, image, problems, vertices["normal"].astype(int))
