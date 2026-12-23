"""The viewer's library on invented rooms (rooms.py).

    python -m unittest discover -s editor/tests
"""

import os
import random
import struct
import sys
import tempfile
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

import rooms  # noqa: E402
from viewer import atlas, elements, scene, sources  # noqa: E402
import disc  # noqa: E402
import textures  # noqa: E402

UNIT = "\\kain2\\area\\test\\bin\\%s"


def read(**kw):
    return scene.from_files("test1", "tests", rooms.drm(**kw), rooms.crm())


def rgba(c):
    return ((c & 31) * 255 // 31, (c >> 5 & 31) * 255 // 31, (c >> 10 & 31) * 255 // 31, 255 if c else 0)


def shown(room, face):
    """The atlas texels at the three corners of a drawn face, as a view with sharp texels picks them."""
    h, w = room.atlas.image.shape[:2]
    uv = room.uv()[list(np.flatnonzero(room.drawn)).index(face)]
    return [tuple(room.atlas.image[int((1 - v) * h), int(u * w)].tolist()) for u, v in uv]


class Geometry(unittest.TestCase):
    def setUp(self):
        self.room = read()

    def test_both_realms(self):
        r = self.room
        for realm in scene.REALMS:
            for i, v in enumerate(r.vertex[:9]):
                move = rooms.MORPH.get(v, (0, 0, 0)) if realm == "spectral" else (0, 0, 0)
                want = tuple(a + b for a, b in zip(rooms.VERTICES[v], move))
                self.assertEqual(tuple(r.positions[realm][i]), want, (realm, v))
        self.assertEqual(r.colours["material"][:5].tolist(), [list(c) for c in rooms.COLOURS[:5]])
        self.assertEqual(r.colours["spectral"][:3].tolist(), [[248, 0, 248], [0, 248, 0], [248, 0, 0]])

    def test_a_room_without_spectral_colours_keeps_its_own(self):
        level = self.room.level
        level.terrain.morph_colors = []
        self.assertTrue((scene._colours(level)["spectral"] == scene._colours(level)["material"]).all())

    def test_a_moved_group_has_its_own_vertices(self):
        r = self.room
        lift = r.faces[r.group == 1]
        self.assertEqual(len(lift), 1)
        self.assertEqual(r.vertex[lift[0]].tolist(), [0, 1, 4])
        self.assertEqual(r.positions["material"][lift[0]].tolist(), [[1000, 0, 500], [1100, 0, 500], [1050, 50, 580]])
        self.assertEqual(r.positions["spectral"][lift[0]][2].tolist(), [1050, 50, 620])
        self.assertEqual([(g.id, g.offset) for g in r.groups], [(0, (0, 0, 0)), (5, rooms.LIFT), (-1, (0, 0, 0))])

    def test_what_is_drawn(self):
        r = self.room
        self.assertNotIn(5, r.face)                                 # two equal corners
        self.assertEqual(r.face[r.drawn].tolist(), [0, 1, 2, 3, 6])  # not the plain face, not the doorway's


class Textures(unittest.TestCase):
    def setUp(self):
        self.room = read()
        self.texels = rooms.texels()

    def test_4_bit_page(self):
        # texel u of row 0 is u, and of row 1 it is u + 8: rooms.texels() counts them up
        pal = [rgba(c) for c in self.texels[2][128:144]]
        self.assertEqual(shown(self.room, 0), [pal[0], pal[7], pal[15]])
        self.assertEqual(shown(self.room, 1), [pal[0], pal[15], pal[8]])
        self.assertEqual(pal[0][3], 0)

    def test_8_bit_page(self):
        pal = [rgba(c) for c in self.texels[3][128:256]]
        self.assertEqual(shown(self.room, 2), [pal[2], pal[5], pal[13]])

    def test_16_bit_page(self):
        self.assertEqual(shown(self.room, 3), [rgba(self.texels[1][193]), (0, 0, 0, 0), rgba(self.texels[2][195])])

    def test_pages_are_those_of_the_tools(self):
        level, crm = self.room.level, rooms.crm()
        slow, fast = textures.build_vram(level, crm), atlas.video_memory(level, crm)
        self.assertEqual(fast.ravel().tolist(), slow)
        for tpage, clut in self.room.pages + [(31, 0), (8 | 3 << 7, 0), (15 | 2 << 7, 0), (8, 0xFFFF)]:
            self.assertEqual(atlas.page(fast, tpage, clut).tobytes(), textures.page_image(slow, tpage, clut))

    def test_boxes_do_not_overlap(self):
        rng = random.Random(1)
        sizes = np.array([(rng.randint(1, 90), rng.randint(1, 90)) for _ in range(60)])
        places, w, h = atlas._pack(sizes)
        seen = np.zeros((h, w), int)
        for (x, y), (bw, bh) in zip(places, sizes):
            self.assertLessEqual((x + bw, y + bh), (w, h + bh))
            seen[y:y + bh, x:x + bw] += 1
        self.assertEqual(seen.max(), 1)
        self.assertEqual(seen.sum(), sizes.prod(1).sum())

    def test_a_room_without_textures(self):
        room = scene.from_files("test1", "tests", rooms.drm())
        self.assertIsNone(room.atlas)
        self.assertIn("no .crm", room.problems[0])
        self.assertEqual(int(room.drawn.sum()), 5)

    def test_a_short_crm(self):
        for n in (0, 20, 36, 37, 36 + 256 * 2 + 3):
            self.assertIsNotNone(scene.from_files("test1", "tests", rooms.drm(), rooms.crm()[:n]).atlas)


class Elements(unittest.TestCase):
    def one(self, room, key):
        return next(e for e in room.elements if e.key == key)

    def test_a_doorway(self):
        e = self.one(read(), "portal:3")
        self.assertEqual((e.kind, e.label, e.place), ("portal", "Doorway to test2,4", (100, 50, 15)))
        self.assertEqual(e.shape, [tuple(t) for t in rooms.QUAD])
        self.assertEqual((e.props["Signal"], e.props["Flags"], e.props["Trigger faces"]), (3, 0x12, 2))
        self.assertEqual(e.links, ["test2/portal:4"])

    def test_a_doorway_without_a_record_is_shown(self):
        e = self.one(read(record=False), "portal:3")
        self.assertIn("no record", e.label)
        self.assertEqual(len(e.shape), 2)

    def test_objects(self):
        room = read()
        a, b = self.one(room, "object:77"), self.one(room, "object:78")
        self.assertEqual((a.label, a.place, a.spectral_place, a.turn), ("lamp #1", (10, 20, 0), None, 1024))
        self.assertEqual(b.spectral_place, (30, 20, -15))
        self.assertEqual(a.props["Flags"], 0x80000001)          # no name for it: the number is there
        self.assertEqual(bytes(room.level.drm.body[a.offset:a.offset + 4]), b"lamp")
        self.assertEqual(sum(e.kind == "object" for e in room.elements), 2)     # the marker is not one

    def test_links_go_both_ways(self):
        a, b = (elements.Element("object", k, k, 0) for k in ("a", "b"))
        for _ in range(2):
            elements.link(a, b)
        elements.link(a, a)
        self.assertEqual((a.links, b.links), (["b"], ["a"]))

    def test_equal_numbers_get_their_own_keys(self):
        same = [elements.Element("object", "object:1", "x", 0) for _ in range(3)]
        self.assertEqual([e.key for e in elements._unique(same)], ["object:1", "object:1~2", "object:1~3"])


class Damage(unittest.TestCase):
    def test_a_signal_outside_the_file(self):
        data = bytearray(rooms.drm())
        room = scene.from_files("test1", "tests", bytes(data), rooms.crm())
        t = room.level.terrain
        at = room.level.drm.header_size + t.ptrs["faceList"] + 12 * 7 + 10       # textoff of a doorway's face
        struct.pack_into("<H", data, at, 0xFFF0)
        room = scene.from_files("test1", "tests", bytes(data), rooms.crm())
        self.assertTrue(any("face 7" in p for p in room.problems), room.problems)
        self.assertEqual(next(e for e in room.elements if e.kind == "portal").props["Trigger faces"], 1)

    def test_a_face_with_a_vertex_that_is_not_there(self):
        data = bytearray(rooms.drm())
        level = scene.from_files("test1", "tests", bytes(data)).level
        struct.pack_into("<H", data, level.drm.header_size + level.terrain.ptrs["faceList"], 5000)
        room = scene.from_files("test1", "tests", bytes(data), rooms.crm())
        self.assertNotIn(0, room.face)
        self.assertTrue(any("vertex" in p for p in room.problems))

    def test_any_damage_is_a_room_error_or_a_room(self):
        good, rng = rooms.drm(), random.Random(2)
        bad = 0
        for n in range(600):
            data = bytearray(good)
            if n % 3 == 0:
                del data[rng.randrange(len(data)):]
            else:
                for _ in range(rng.randint(1, 3)):
                    struct.pack_into("<I", data, rng.randrange(2048 if n % 3 == 1 else 0, len(data) - 4) & ~3,
                                     rng.choice((0, 1, 0x7FFFFFFF, 0xFFFFFFFF, rng.getrandbits(32), rng.randrange(4000))))
            try:
                scene.from_files("test1", "tests", bytes(data), rooms.crm())
            except scene.RoomError:
                bad += 1
        self.assertGreater(bad, 100)


class Game:
    """A game folder with the Lost Levels, a prototype and mods, but without a disc."""

    def __init__(self, folder):
        self.path = folder

    def add(self, where, unit, **kw):
        bin_dir = os.path.join(self.path, *where.split("/"), "kain2", "area", "test", "bin")
        os.makedirs(bin_dir, exist_ok=True)
        for ext, data in (("drm", rooms.drm(unit, **kw)), ("crm", rooms.crm())):
            with open(os.path.join(bin_dir, unit + "." + ext), "wb") as f:
                f.write(data)

    def file(self, *parts, data=b""):
        p = os.path.join(self.path, *parts)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)


class Sources(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.game = Game(folder.name)

    def open(self, name):
        build = sources.open_build(name, self.game.path)
        self.addCleanup(build.close)
        return build

    def test_the_launchers_folders(self):
        g = self.game
        self.assertEqual(sources.builds(g.path), [])
        g.add("lost", "test10")
        g.add("lost", "test2")
        g.file("lost", "index.txt")
        g.add("proto/1999-04-14/areas", "test1")
        g.file("proto", "1999-04-14", "areas", "index.txt")
        self.assertEqual(sources.builds(g.path), ["lost", "1999-04-14"])
        build = self.open("lost")
        self.assertEqual(build.units(), ["test2", "test10"])
        self.assertEqual(build.read_unit("test2"), rooms.drm("test2"))
        with self.assertRaises(sources.BuildError):
            build.read_unit("test1")
        with self.assertRaises(sources.BuildError):
            sources.open_build("retail", g.path)

    def test_a_disc_names_its_own_units(self):
        self.game.file("disc", "game.bin", data=image({"test1": rooms.drm("test1"), "test7": rooms.drm("test7"),
                                                       "test3": rooms.drm("other3")}))
        self.assertEqual(sources.builds(self.game.path), ["retail"])
        build = self.open("retail")
        self.assertEqual(build.units(), ["test1", "test7"])         # the third one's name is not its path's
        self.assertEqual(build.read_unit("test7"), rooms.drm("test7"))
        self.assertEqual(scene.load_room(build, "test7").problems, ["no .crm: the room has no textures"])

    def test_mods_are_read_before_the_disc(self):
        self.game.file("disc", "game.bin", data=image({"test1": rooms.drm("test1"), "test7": rooms.drm("test7")}))
        self.game.add("mods", "test1", door=9)
        build = self.open("mods")
        self.assertEqual(build.units(), ["test1"])
        self.assertEqual(scene.load_room(build, "test1").portals[0].MSignalID, 9)
        self.assertEqual(scene.load_room(build, "test7").portals[0].MSignalID, rooms.DOOR)
        self.assertEqual(self.open("retail").read_unit("test1"), rooms.drm("test1"))


class Join(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        g = Game(folder.name)
        g.file("lost", "index.txt")
        g.add("lost", "test1", door=3, to="test2,4")
        g.add("lost", "test2", door=4, to="TEST1,3", at=(500, -20, 6), more=[(5, "test3,1", (0, 900, 0))])
        g.add("lost", "test3", door=1, to="test2,5", at=(0, 0, 70))
        g.add("lost", "test5", door=1, to="test1,8")
        g.add("lost", "test6", door=1, to="test9,1")
        self.build = sources.open_build("lost", g.path)

    def test_the_doorways_meet(self):
        found = list(scene.join(self.build, "test1", 9))
        self.assertEqual([(r.unit, o.tolist()) for r, o in found],
                         [("test1", [0, 0, 0]), ("test2", [-500, 20, -6]), ("test3", [-500, 920, -76])])
        (a, _), (b, to_b), (c, to_c) = found
        self.assertEqual(np.add(b.portals[0].min, to_b).tolist(), list(a.portals[0].min))
        self.assertEqual(np.add(c.portals[0].min, to_c).tolist(), np.add(b.portals[1].min, to_b).tolist())

    def test_the_limit(self):
        self.assertEqual(len(list(scene.join(self.build, "test1", 1))), 1)
        self.assertEqual(len(list(scene.join(self.build, "test1", 2))), 2)

    def test_rooms_that_cannot_join(self):
        problems = []
        self.assertEqual(len(list(scene.join(self.build, "test5", 9, problems))), 1)
        self.assertIn("test1 has no doorway back", problems[0])
        problems = []
        self.assertEqual(len(list(scene.join(self.build, "test6", 9, problems))), 1)
        self.assertIn("test9", problems[0])


def image(units):
    """A disc image, 2048 bytes for each sector, whose only file is a BIGFILE.DAT with these levels."""
    big = bytearray(struct.pack("<i", 2) + struct.pack("<hhi", 0, 0, 0) + struct.pack("<hhi", 1, len(units), 0))
    root, sub = len(big), len(big) + 4
    struct.pack_into("<i", big, 8, root)
    struct.pack_into("<i", big, 16, sub)
    pos = sub + 4 + 16 * len(units)
    big += struct.pack("<ii", 0, len(units))
    for unit, data in units.items():
        big += struct.pack("<iiiI", disc.hash_name(disc.level_path(unit)), len(data), pos, 0)
        pos += len(data)
    big += b"".join(units.values())

    def record(name, lba, size, flags):
        n = 33 + len(name) + (33 + len(name)) % 2
        return (struct.pack("<BBIIII7xBBBHHB", n, 0, lba, 0, size, 0, flags, 0, 0, 1, 0, len(name)) + name).ljust(n, b"\0")
    folder = record(b"BIGFILE.DAT;1", 18, len(big), 0)
    volume = bytearray(2048)
    volume[0:6] = b"\1CD001"
    top = record(b"\0", 17, 2048, 2)
    volume[156:156 + len(top)] = top
    return bytes(16 * 2048) + bytes(volume) + folder.ljust(2048, b"\0") + bytes(big)


if __name__ == "__main__":
    unittest.main()
