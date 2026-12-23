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
from viewer import archives, areas, atlas, compare, elements, layouts, scene, signals, sources  # noqa: E402
import disc  # noqa: E402
import drm  # noqa: E402
import textures  # noqa: E402

os.environ["REWRAITHED_REMASTER"] = os.path.join(HERE, "nowhere")     # not the one that Steam has
OLD = ("february", "april")


def read(**kw):
    return scene.from_files("test1", "tests", rooms.drm(**kw), rooms.crm())


def things(room):
    return [(e.key, e.label, e.place, e.spectral_place, e.turn, e.shape, e.props, e.links) for e in room.elements]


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


class OldLayouts(unittest.TestCase):
    def test_the_same_room_in_each_build(self):
        want = read()
        for build in OLD:
            with self.subTest(build):
                got = read(build=build)
                for realm in scene.REALMS:
                    self.assertEqual(got.positions[realm].tolist(), want.positions[realm].tolist())
                    self.assertEqual(got.colours[realm].tolist(), want.colours[realm].tolist())
                for name in ("faces", "face", "group", "corners", "texture"):
                    self.assertEqual(getattr(got, name).tolist(), getattr(want, name).tolist(), name)
                self.assertEqual((got.pages, got.groups, got.portals), (want.pages, want.groups, want.portals))
                self.assertEqual(got.atlas.image.tolist(), want.atlas.image.tolist())
                self.assertEqual(things(got), things(want))
                self.assertEqual(got.problems, [])
                self.assertEqual(got.level.streamUnitID, 1234)

    def test_offsets_are_those_of_the_file(self):
        for build in OLD + ("july",):
            body = drm.Drm(rooms.drm(build=build)).body
            room = read(build=build)
            for e in room.elements:
                start = b"lamp" if e.kind == "object" else rooms.OTHER_SIDE.encode()
                self.assertEqual(bytes(body[e.offset:e.offset + len(start)]), start, (build, e.key))
                self.assertEqual(struct.unpack_from("<i", body, e.offset + 0x10)[0], e.number, (build, e.key))

    def test_a_field_that_the_file_does_not_have(self):
        source = layouts.read(rooms.drm(build="february"), rooms.crm())
        april = layouts.read(rooms.drm(build="april"))
        # each part of the Level at its first and last word: how far July's is behind the old one
        for level, back, places in ((source, 0, (0, 0x44)), (source, 8, (0x50, 0x58, 0x98, 0xA4, 0xE4)), (source, 16, (0xF0, 0x17C)),
                                    (april, 0, (0, 0xE4)), (april, 8, (0xF0, 0x17C))):
            for at in places:
                self.assertEqual(level.origin(at), at - back, hex(at))
        for level, new in ((source, (0x48, 0x54, 0x9C, 0xEC, 0x180)), (april, (0xE8, 0x180))):      # what July has more
            self.assertEqual([level.origin(at) for at in new], [None] * len(new))

    def test_a_level_that_is_shorter_than_its_struct(self):
        whole, short = (drm.Drm(layouts.read(rooms.drm(build="february", short=n), rooms.crm()).data) for n in (0, 4))
        self.assertEqual(bytes(short.body[0x17C:0x180]), bytes(4))      # not the first bytes of what is behind it
        self.assertEqual(whole.ptr(0x98) - 0x188, short.ptr(0x98) - 0x188 + 4)
        self.assertEqual(things(read(build="february", short=4)), things(read()))

    def test_a_file_whose_length_is_not_a_multiple_of_four(self):
        for build in OLD:
            room = scene.from_files("test1", "tests", rooms.drm(build=build) + b"xx", rooms.crm())
            self.assertEqual(things(room), things(read()))

    def test_without_a_crm(self):
        room = scene.from_files("test1", "tests", rooms.drm(build="february"))
        self.assertEqual(len(room.problems), 1)
        self.assertEqual(drm.Drm(layouts.read(rooms.drm(build="february")).data).unpack("4h", layouts.BLOCK), (0, 0, 512, 256))

    def test_a_count_that_is_too_large(self):
        data = bytearray(rooms.drm(build="february"))
        d = drm.Drm(bytes(data))
        struct.pack_into("<i", data, d.header_size + d.ptr(0) + 8, 0x7FFFFFFF)
        with self.assertRaises(scene.RoomError):
            scene.from_files("test1", "tests", bytes(data), rooms.crm())


class Signals(unittest.TestCase):
    def test_each_build_has_its_own_numbers(self):
        for build, table in (("july", signals.JULY), ("april", signals.APRIL), ("february", signals.FEBRUARY)):
            form, source = rooms.BUILDS[build], layouts.read(rooms.drm(build=build), rooms.crm())
            d = drm.Drm(source.data)
            self.assertIs(source.signals, table)
            at, end = d.ptr(0xD0), d.ptr(0xD4)
            found, at = signals.read(d, at, table)
            self.assertEqual([k for k, _ in found], [k for k, _ in form.lost] + [form.stream])      # none is left out
            self.assertEqual(d.cstr(found[-1][1] + 8), rooms.OTHER_SIDE)
            self.assertEqual(signals.read(d, at, table), ([], end))

    def test_a_list_that_cannot_be_read(self):
        def read(*words):
            d = drm.Drm(bytes(2048) + struct.pack("<%di" % len(words), *words) + bytes(64))
            return signals.read(d, 0, signals.JULY)
        self.assertEqual(read(1, 0, 0, 7, 15), ([(0, 12)], 20))
        self.assertEqual(read(9, 0, 0, 7, 15), ([(0, 12)], 20))             # an end before the count
        self.assertEqual(read(1, 0, -0x80000000, 7, 15), ([(0, 12)], 20))   # the game's own mark
        for bad, why in (((1, 0, 99, 15), "unknown signal 99"), ((1, 0, 0, 7, 8), "no end mark"), ((-1, 0, 15), "-1 signals")):
            with self.assertRaisesRegex(ValueError, why):
                read(*bad)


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
        for build, times in (("july", 600), ("april", 300), ("february", 300)):
            with self.subTest(build):
                self.assertGreater(self.damage(rooms.drm(build=build), times), times // 6)

    def damage(self, good, times):
        bad, rng = 0, random.Random(2)
        for n in range(times):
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
        return bad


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
        self.assertEqual(sources.builds(g.path), ["1999-04-14", "lost"])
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


    def test_the_prototypes_discs(self):
        flat = {disc.level_path("test1"): rooms.drm("test1", build="february"), disc.level_path("test2"): rooms.drm("other2"),
                disc.level_path("test1")[:-3] + "crm": rooms.crm(), "\\kain2\\nothing.drm": b""}
        self.game.file("proto", "one", "game.img", data=flat_image(flat))
        self.game.file("proto", "two", "game.bin", data=image({"test3": rooms.drm("test3", build="april")}, (1999, 4, 14)))
        self.game.file("proto", "three", "game.bin", data=image({"test4": rooms.drm("test4")}))
        unknown = bytearray(rooms.drm("test5"))
        struct.pack_into("<I", unknown, 2048 + layouts.VERSION, 0x3C204130)
        self.game.file("proto", "four", "game.bin", data=image({"test5": bytes(unknown)}))
        self.game.file("proto", "five", "game.bin", data=b"no disc")
        self.game.file("proto", "six", "readme.txt")
        self.game.file("proto", "seven", "game.bin", data=image({"test4": rooms.drm("test4")}, (1900, 0, 0)))
        self.game.file("proto", "eight", "game.bin", data=image({"test4": rooms.drm("test4")}, (1980, 1, 1)))      # an unset clock
        self.assertEqual(sources.builds(self.game.path), ["1999-02-04", "1999-04-14", "1999-07-14"])
        self.assertEqual(sources.unsupported(self.game.path), ["eight", "five", "four", "seven"])       # seven has no date
        for name, unit in (("1999-02-04", "test1"), ("1999-04-14", "test3"), ("1999-07-14", "test4")):
            self.assertEqual(self.open(name).units(), [unit])
        room = scene.load_room(self.open("1999-02-04"), "test1")
        self.assertEqual((things(room), room.problems), (things(read()), []))
        with self.assertRaises(sources.BuildError):
            self.open("1999-02-04").read_unit("test3")

    def test_the_date_of_a_prototype(self):
        g, day = self.game, lambda *date: image({"test1": rooms.drm("test1")}, date)        # noqa: E731
        g.file("proto", "1999-06-18", "1999-06-16.bin", data=day(1999, 6, 17))              # a folder's name says it better
        g.file("proto", "Legacy of Kain - Soul Reaver (Jul 8, 1999 prototype)", "game.bin", data=day(1999, 7, 7))
        g.file("proto", "x", "KAIN2 May 12, 1999.img", data=day(1999, 5, 11))               # then the image's
        g.file("proto", "Mayor 12, 199", "game.img", data=day(1999, 1, 23))                 # that is no date
        g.file("proto", "loose.bin", data=day(1999, 2, 16))                                 # it has no folder
        want = [("1999-01-23", "Mayor 12, 199/game.img"), ("1999-02-16", "loose.bin"), ("1999-05-12", "x/KAIN2 May 12, 1999.img"),
                ("1999-06-18", "1999-06-18/1999-06-16.bin"),
                ("1999-07-08", "Legacy of Kain - Soul Reaver (Jul 8, 1999 prototype)/game.bin")]
        want = [(date, os.path.join(g.path, "proto", *place.split("/"))) for date, place in want]
        self.assertEqual(sources.prototypes(g.path), want)
        g.file("disc", "game.bin", data=image({"test1": rooms.drm("test1")}))
        g.add("lost", "test3")
        g.file("lost", "index.txt")
        places = want + [("retail", os.path.join(g.path, "disc", "game.bin")), ("lost", os.path.join(g.path, "lost"))]
        self.assertEqual(sources.places(g.path), places)
        self.assertEqual(sources.builds(g.path), [name for name, _ in places])

    def test_a_disc_and_the_maps_that_the_launcher_made_of_it(self):
        g = self.game
        g.file("proto", "1999-06-18", "game.bin", data=image({"test1": rooms.drm("test1", door=6)}, (1999, 6, 18)))
        for date in ("1999-06-18", "1999-01-23"):
            g.add("proto/%s/areas" % date, "test1", door=9)
            g.file("proto", date, "areas", "index.txt")
        self.assertEqual(sources.builds(g.path), ["1999-01-23", "1999-06-18"])
        self.assertEqual([scene.load_room(self.open(b), "test1").portals[0].MSignalID for b in sources.builds(g.path)], [9, 6])

    def test_only_the_game_of_july_14_can_have_mods(self):
        g = self.game
        g.add("mods", "test1", door=9)
        g.file("proto", "a", "game.bin", data=image({"test7": rooms.drm("test7")}, (1999, 6, 18)))
        self.assertEqual(sources.builds(g.path), ["1999-06-18"])
        g.file("proto", "b", "game.bin", data=image({"test7": rooms.drm("test7", door=5)}))
        self.assertEqual(sources.builds(g.path), ["1999-06-18", "1999-07-14", "mods"])
        self.assertEqual(scene.load_room(self.open("mods"), "test7").portals[0].MSignalID, 5)

    def test_the_hash_of_february_counts_backslashes(self):
        self.assertEqual(archives.february_hash("ab1.crm"), archives.july_hash("ab1.crm"))
        # "A" is 0x27 and the backslash 0x42, counted from the end
        self.assertEqual(archives.february_hash("\\a.crm"), 2 << 27 | (0x27 + 0x42) << 15 | 0x42 << 3 | 1)

    def test_which_builds_have_a_room(self):
        g = self.game
        g.file("disc", "game.bin", data=image({"test1": rooms.drm("test1"), "test2": rooms.drm("test2")}))
        g.file("proto", "a", "game.bin", data=image({"test1": rooms.drm("test1"), "test2": rooms.drm("test2", door=7)}))
        g.add("lost", "test3")
        g.file("lost", "index.txt")
        july, retail, lost = (self.open(n) for n in ("1999-07-14", "retail", "lost"))
        self.assertEqual(july.digest("test1"), retail.digest("test1"))
        self.assertNotEqual(july.digest("test2"), retail.digest("test2"))
        self.assertIsNone(retail.digest("test3"))
        self.assertIsNone(lost.digest("test1"))             # it would read the disc's
        self.assertIsNotNone(lost.digest("test3"))


class Areas(unittest.TestCase):
    """The rooms are invented: no disc has these numbers."""

    UNITS = ["city209", "city1010", "mrlock202", "mrlock1014", "out201", "push201", "push202", "skinnr201", "htotun201", "sunrm201", "zebra201"]

    def test_rooms_by_area(self):
        want = [("City", [("city", ["city209", "city1010"])]), ("Morlock", [("mrlock", ["mrlock202", "mrlock1014"])]),
                ("Skinner", [("out", ["out201"]), ("skinnr", ["skinnr201"])]),          # one area with two codes
                ("Sunlight Glyph", [("sunrm", ["sunrm201"])]),
                ("push", [("push", ["push201", "push202"])]),                           # no name is known: its code
                (areas.OTHER, [("htotun", ["htotun201"]), ("zebra", ["zebra201"])])]    # single rooms without a name
        self.assertEqual(areas.groups(self.UNITS), want)
        self.assertEqual(sorted(u for _, codes in want for _, units in codes for u in units), sorted(self.UNITS))   # each one once
        self.assertEqual(areas.groups([]), [])

    def test_search(self):
        def found(text):
            return [u for _, codes in areas.groups(self.UNITS, text) for _, units in codes for u in units]
        self.assertEqual(found("mrlock"), ["mrlock202", "mrlock1014"])
        self.assertEqual(found("  MORLOCK "), ["mrlock202", "mrlock1014"])      # the area's name finds all its rooms
        self.assertEqual(found("skinner"), ["out201", "skinnr201"])
        self.assertEqual(found("city1"), ["city1010"])
        self.assertEqual(found("02"), ["mrlock202", "push202"])
        self.assertEqual(found("nothing"), [])
        self.assertEqual(found(""), found("  "))

    def test_a_search_does_not_move_a_room(self):
        # push202 alone is not a single room: it stays in its area
        self.assertEqual(areas.groups(self.UNITS, "push202"), [("push", [("push", ["push202"])])])


class Remaster(unittest.TestCase):
    """Its archive, the levels beside it and its texture pages."""

    # u0 v0 page  u1 v1 tpage  u2 v2 attr: the last page of the first file, the first ones that count of the others
    PAGES = [(11, "TEXTURES.BIG", 11), (12, "MOVIES.BIG", 2), (14, "BONUS.BIG", 2), (15, None, 0), (0 | 5 << 13, "TEXTURES.BIG", 0)]
    TEXTURES = [(0, 1, n, 200, 1, 8, 200, 255, 0) for n, _, _ in PAGES]

    @classmethod
    def setUpClass(self):
        folder = tempfile.TemporaryDirectory()
        self.addClassCleanup(folder.cleanup)
        self.game, self.steam = Game(os.path.join(folder.name, "game")), Game(os.path.join(folder.name, "common"))
        files = {disc.level_path(u): rooms.drm(u, textures=self.TEXTURES, door=door) for u, door in (("test1", 3), ("test2", 5))}
        self.steam.file("1", "BIGFILE.DAT", data=flat_file(files, 16, archives.july_hash))
        for name in rooms.PAGES:
            self.steam.file("1", name, data=rooms.pages(name))
        for unit in ("test2", "test9"):
            self.steam.file("1", "AREA", "TEST", "BIN", unit.upper() + ".PCM", data=rooms.drm(unit, textures=self.TEXTURES, door=8))
        self.steam.file("1", "AREA", "TEST", "BIN", "NOTES.TXT")

    def test_where_it_is(self):
        self.assertEqual(sources.builds(self.game.path, self.steam.path), ["remaster"])
        self.assertEqual(sources.remaster_folder(os.path.join(self.steam.path, "1")), os.path.join(self.steam.path, "1"))
        self.assertEqual(sources.builds(self.game.path, self.game.path), [])
        self.assertEqual(sources.builds(self.game.path), [])

    def test_steams_libraries(self):
        library, steam = Game(self.steam.path + "/library"), Game(self.steam.path + "/steam")
        for name in ("BIGFILE.DAT", "TEXTURES.BIG"):
            library.file("steamapps", "common", sources.REMASTER_NAME, "1", name)
        steam.file("steamapps", "libraryfolders.vdf", data=b'"0"\n{\n\t"path"\t\t"/nowhere"\n}\n"1"\n{\n\t"path"\t\t"%s"\n}\n' % library.path.encode())
        before, sources.STEAM, chosen = sources.STEAM, (steam.path,), os.environ.pop("REWRAITHED_REMASTER")
        try:
            self.assertEqual(sources.remaster_folder(), os.path.join(library.path, "steamapps", "common", sources.REMASTER_NAME, "1"))
        finally:
            sources.STEAM, os.environ["REWRAITHED_REMASTER"] = before, chosen

    def test_levels(self):
        build = sources.open_build("remaster", self.game.path, self.steam.path)
        self.addCleanup(build.close)
        self.assertEqual(build.units(), ["test1", "test2", "test9"])
        self.assertEqual([scene.load_room(build, u).portals[0].MSignalID for u in build.units()], [3, 5, 8])    # the archive first
        self.assertIsNotNone(build.digest("test9"))
        self.assertIsNone(build.digest("test3"))

    def test_pages(self):
        build = sources.open_build("remaster", self.game.path, self.steam.path)
        self.addCleanup(build.close)
        room = scene.load_room(build, "test1")
        self.assertEqual(room.problems, ["there is no texture page 15"])

        def want(file, page, u, v):         # red is in the high bits
            c = rooms.texel(file, page, u, v)
            return ((c >> 10 & 31) * 255 // 31, (c >> 5 & 31) * 255 // 31, (c & 31) * 255 // 31, 255)
        for face, (_, file, page) in zip((0, 1, 2, 3, 5), self.PAGES):
            got = shown(room, face)
            self.assertEqual(got, [want(file, page, *c) if file else (0, 0, 0, 0) for c in ((0, 1), (200, 1), (200, 255))], face)
        x, y = room.atlas.places[0]
        self.assertEqual(room.atlas.image[y, x + 1].tolist(), [0, 0, 0, 0])         # the clear texel at 1, 1


class Compare(unittest.TestCase):
    """Two versions of the invented room. Faces 7 and 8 fire signals and do not count, 5 is no surface: 6 are left."""

    HIGHER = [(*v[:2], 95) if i == 4 else v for i, v in enumerate(rooms.VERTICES)]      # the point of faces 2, 3, 4 and 6

    def changes(self, a, b, kind=None):
        return [(c.kind, c.element.key, c.what) for c in compare.elements(a, b, compare.offset(a, b).move) if kind in (None, c.kind)]

    def test_the_same_room(self):
        a, b = read(), read(build="april")
        off = compare.offset(a, b)
        self.assertEqual((off.move.tolist(), off.common), ([0, 0, 0], 6))
        faces = compare.faces(a, b, off.move)
        self.assertEqual((faces.same, faces.first.any(), faces.second.any()), (6, False, False))
        self.assertEqual(self.changes(a, b), [])

    def test_a_room_that_was_moved(self):
        a, b = read(), read(move=(-40, 7, 300), build="february")
        off = compare.offset(a, b)
        self.assertEqual((off.move.tolist(), off.common), ([-40, 7, 300], 6))
        self.assertEqual(self.changes(a, b), [])
        self.assertEqual(compare.offset(b, a).move.tolist(), [40, -7, -300])

    def test_faces_that_are_not_the_same(self):
        a, b = read(), read(vertices=self.HIGHER, move=(10, 0, 0))
        off = compare.offset(a, b)
        self.assertEqual((off.move.tolist(), off.common), ([10, 0, 0], 2))
        faces = compare.faces(a, b, off.move)
        self.assertEqual(faces.same, 2)
        self.assertEqual(a.face[faces.first].tolist(), [2, 3, 4, 6])
        self.assertEqual(b.face[faces.second].tolist(), [2, 3, 4, 6])
        self.assertEqual(b.face[faces.kept].tolist(), [0, 1])
        self.assertEqual(faces.move.tolist(), [10, 0, 0])

    def test_faces_in_the_spectral_realm(self):
        a, b = read(), read(vertices=self.HIGHER)
        b.positions["spectral"] = a.positions["spectral"]
        self.assertEqual(compare.faces(a, b, np.zeros(3, int)).same, 2)
        self.assertEqual(compare.faces(a, b, np.zeros(3, int), "spectral").same, 6)

    def test_corners_in_another_order_and_faces_that_are_there_twice(self):
        turned = [(k, i, j, t) for i, j, k, t in rooms.FACES]
        self.assertEqual(compare.faces(read(), read(faces=turned), np.zeros(3, int)).same, 6)
        twice = [rooms.FACES[0], rooms.FACES[0]] + rooms.FACES[2:]
        faces = compare.faces(read(faces=twice), read(), np.zeros(3, int))
        self.assertEqual((faces.same, int(faces.first.sum()), int(faces.second.sum())), (5, 1, 1))

    def test_rooms_without_a_common_face(self):
        a, b = read(), read(vertices=[(x * 7 + i * i, y * 3 - i, z * 5 + i) for i, (x, y, z) in enumerate(rooms.VERTICES)])
        off = compare.offset(a, b)
        self.assertEqual((off.move.tolist(), off.common), ([0, 0, 0], 0))
        one = [(7, 95, 40) if i == 3 else v for i, v in enumerate(self.HIGHER)]     # only face 0 is as it was
        self.assertEqual(compare.offset(a, read(vertices=one)).common, 1)
        off = compare.offset(a, read(vertices=one, move=(10, 0, 0)))
        self.assertEqual((off.move.tolist(), off.common), ([0, 0, 0], 0))           # chance
        only_door = [f for f in rooms.FACES if f[3] == "door"] * 5
        self.assertEqual(compare.offset(a, read(faces=only_door[:9])).common, 0)

    def test_objects(self):
        lamps = [("lamp", 1, 5, (10, 20, 0), 0, (0, 0, 0), 0), ("lamp", 2, 6, (30, 20, 0), 0, (0, 0, 0), 0),
                 ("box", 1, 7, (0, 0, 0), 0, (0, 0, 0), 0)]

        def against(*others):
            return self.changes(read(intros=lamps), read(intros=others))
        self.assertEqual(against(*lamps), [])
        self.assertEqual(against(*[(n, k, uid + 100, *r) for n, k, uid, *r in lamps]), [])      # UniqueIDs are not the same thing
        self.assertEqual(against(*lamps[:2]), [("removed", "object:7", [])])
        self.assertEqual(against(*lamps, ("jar", 1, 8, (0, 0, 0), 0, (0, 0, 0), 0)), [("added", "object:8", [])])
        # its number says which lamp it is, though the other one was nearer
        self.assertEqual(against(("lamp", 1, 5, (28, 20, 9), 0, (0, 0, 0), 0), ("lamp", 2, 6, (90, 20, 0), 0, (0, 0, 0), 0), lamps[2]),
                         [("moved", "object:5", ["by 18 0 9"]), ("moved", "object:6", ["by 60 0 0"])])
        # a lamp that is gone: the one that stays keeps its place, whatever its number is now
        self.assertEqual(against(("lamp", 1, 5, (30, 20, 0), 0, (0, 0, 0), 0), lamps[2]),
                         [("removed", "object:5", []), ("changed", "object:5", ["Number: 2 to 1"])])
        # no place and no number in common: the nearest one
        self.assertEqual(against(("lamp", 8, 5, (31, 25, 0), 0, (0, 0, 0), 0), lamps[2]),
                         [("removed", "object:5", []), ("moved", "object:5", ["by 1 5 0"]), ("changed", "object:5", ["Number: 2 to 8"])])
        self.assertEqual(against(("lamp", 1, 5, (11, 19, 1), 0, (0, 0, 0), 0), *lamps[1:]), [])         # one unit is rounding
        self.assertEqual(against(("LAMP", 1, 5, (10, 20, 0), 512, (0, 0, 0), 0), *lamps[1:]),
                         [("changed", "object:5", ["Turn: (0, 0, 0) to (0, 0, 512)"])])

    def test_objects_of_a_room_that_was_moved(self):
        # two lamps that changed their numbers. The place tells which is which, after the move of the room
        lamp = lambda number, x: ("lamp", number, 5, (x, 0, 0), 0, (0, 0, 0), 0)       # noqa: E731
        a, b = read(intros=[lamp(1, 0), lamp(2, 40)]), read(intros=[lamp(2, 0), lamp(1, 40)], move=(40, 0, 0))
        self.assertEqual([w for _, _, w in self.changes(a, b)], [["Number: 2 to 1"], ["Number: 1 to 2"]])      # the new lamp #1 first

    def test_doorways(self):
        self.assertEqual(self.changes(read(), read(to="test2,9")), [("changed", "portal:3", ["Leads to: test2,4 to test2,9"])])
        self.assertEqual(self.changes(read(), read(to="test5,4")), [("added", "portal:3", []), ("removed", "portal:3", [])])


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


JULY_14 = (1999, 7, 14)


def image(units, date=JULY_14):
    """A disc whose BIGFILE.DAT has a directory for each unit, with these levels, and was made on this date."""
    big = bytearray(struct.pack("<i", 2) + struct.pack("<hhi", 0, 0, 0) + struct.pack("<hhi", 1, len(units), 0))
    root, sub = len(big), len(big) + 4
    struct.pack_into("<i", big, 8, root)
    struct.pack_into("<i", big, 16, sub)
    pos = sub + 4 + 16 * len(units)
    big += struct.pack("<ii", 0, len(units))
    for unit, data in units.items():
        big += struct.pack("<iiiI", disc.hash_name(disc.level_path(unit)), len(data), pos, 0)
        pos += len(data)
    return volume(bytes(big + b"".join(units.values())), date)


def flat_file(files, entry, hash):
    """A BIGFILE.DAT with one table, `entry` bytes for each file: hash, length, (two more) position, others."""
    big, pos = bytearray(struct.pack("<i", len(files))), 2048
    for path, data in files.items():
        row = (hash(path), len(data), pos) if entry == 16 else (hash(path), len(data), 5, pos)
        big += struct.pack("<%dI" % len(row), *row).ljust(entry, b"\x77")
        pos += (len(data) + 2047) // 2048 * 2048
    return bytes(big.ljust(2048, b"\0")) + b"".join(d.ljust((len(d) + 2047) // 2048 * 2048, b"\0") for d in files.values())


def flat_image(files, date=(1999, 2, 4)):
    return volume(flat_file(files, 24, archives.february_hash), date)


def volume(big, date):
    """A disc image, 2048 bytes for each sector, whose only file is BIGFILE.DAT."""
    def record(name, lba, size, flags):
        n = 33 + len(name) + (33 + len(name)) % 2
        year, month, day = date
        return (struct.pack("<BBIIIIBBB4xBBBHHB", n, 0, lba, 0, size, 0, year - 1900, month, day, flags, 0, 0, 1, 0, len(name)) +
                name).ljust(n, b"\0")
    folder = record(b"BIGFILE.DAT;1", 18, len(big), 0)
    head = bytearray(2048)
    head[0:6] = b"\1CD001"
    top = record(b"\0", 17, 2048, 2)
    head[156:156 + len(top)] = top
    return bytes(16 * 2048) + bytes(head) + folder.ljust(2048, b"\0") + big


if __name__ == "__main__":
    unittest.main()
