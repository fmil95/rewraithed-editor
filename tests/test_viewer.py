"""The viewer's library on invented rooms (rooms.py).

    python -m unittest discover -s editor/tests
"""

import contextlib
import io
import json
import os
import random
import struct
import sys
import tempfile
import time
import unittest
import zlib
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

import rooms  # noqa: E402
from viewer import (animation, archives, areas, atlas, characters, compare, daylight, elements, joined, layouts, picture, portrait, scene,  # noqa: E402
                    scripts, signals, sources, walls, world)
import disc  # noqa: E402
import drm  # noqa: E402
import level  # noqa: E402
import roomsettings  # noqa: E402
import textures  # noqa: E402

TOOLS = os.path.join(os.path.dirname(HERE), "leveldump")
sys.path.insert(0, TOOLS)
import bspbuild  # noqa: E402
import intros  # noqa: E402
import levelpatch  # noqa: E402
sys.path[:] = [p for p in sys.path if p != TOOLS]           # each of them adds it too

os.environ["REWRAITHED_REMASTER"] = os.path.join(HERE, "nowhere")     # not the one that Steam has
OLD = tuple(b for b in rooms.BUILDS if b != "july")


def read(**kw):
    return scene.from_files("test1", "tests", rooms.drm(**kw), rooms.crm())


def things(room):
    """All that is in a room. Not the other signals of its doorway: rooms.py gives the prototypes some that July does not know."""
    return [(e.key, e.label, e.place, e.spectral_place, e.turn, e.shape, e.path, e.box, e.spectral_box, e.script,
             {k: v for k, v in e.props.items() if (e.kind, k) != ("portal", "Fires")}, e.links) for e in room.elements]


def settings_of(data):
    """The settings of a level file, as leveldump.py writes them and levelpatch.py reads them."""
    return json.loads(json.dumps(roomsettings.room(level.parse_level(data))))


def edited(data, change):
    """(whether something changed, the file after `change` of its settings). All else that is read from it is the same."""
    want, at = settings_of(data), level.parse_level(data)
    change(want)
    changed = roomsettings.apply(at, want)
    out = at.drm.to_bytes()
    assert settings_of(out) == want, (settings_of(out), want)
    return changed, out


def differs(a, b):
    """The offsets in the body that are not the same in two level files."""
    head = drm.Drm(a).header_size
    assert len(a) == len(b) and a[:head] == b[:head], "other pointers"
    return [i - head for i in range(head, len(a)) if a[i] != b[i]]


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
        slow, fast = textures.build_vram(level, crm), atlas.video_memory(rooms.BLOCK, crm)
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
        self.assertEqual(e.links, ["test2/portal:4", "event:1"])
        self.assertNotIn("Fires", e.props)
        self.assertEqual(self.one(read(build="april"), "portal:3").props["Fires"],
                         ("Game value 60", "Sound effect", "Shards 60 60 60", "Hide object 60"))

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

    def test_a_trigger(self):
        room = read()
        e = self.one(room, "trigger:8")
        self.assertEqual((e.kind, e.label, e.number), ("trigger", "Trigger 8", 8))
        self.assertEqual(e.shape, [tuple(rooms.VERTICES[i] for i in (0, 1, 3))])
        self.assertEqual(e.place, (50, 50, 0))
        self.assertEqual((e.props["Faces"], e.props["Fires"]), (1, ("Camera shake 3 10", "Camera (Camera key 6)")))
        self.assertEqual(e.links, ["camkey:6~2", "event:1"])        # what a signal points at is found by its place in the file

    def test_a_trigger_that_no_face_leads_to(self):
        e = self.one(read(), "trigger:12")
        self.assertEqual((e.label, e.place, e.shape, e.props["Faces"]), ("Trigger 12", None, None, 0))

    def test_moments(self):
        found = [(e.key, e.label, e.props["Fires"]) for e in read().elements if e.kind == "trigger" and e.name]
        self.assertEqual(found, [("trigger:-4", "Room loaded", ()), ("trigger:-5", "Room entered", ()),       # -5: only a script has it
                                 ("trigger:water in", "Into the water", ())])
        self.assertEqual([e.key for e in read(events=()).elements if e.kind == "trigger" and e.name], ["trigger:-4", "trigger:water in"])

    def test_a_path(self):
        room = read()
        e = self.one(room, "campath:80")
        self.assertEqual((e.kind, e.name, e.label, e.number), ("campath", "campath", "campath #29", 29))
        self.assertEqual((e.place, e.path), ((10, 20, 90), [(10, 20, 90), (60, 20, 90), (90, 80, 95)]))
        self.assertEqual((e.props["Path keys"], e.props["Path frames"]), (3, 75))
        self.assertNotIn("Turn keys", e.props)
        lamp = self.one(room, "object:78")                          # a path of an object belongs to the object
        self.assertEqual((lamp.path, lamp.props["Path frames"], lamp.props["Turn keys"]), ([(30, 20, 0), (35, 25, 5)], 12, 2))
        self.assertIsNone(self.one(room, "object:77").path)

    def test_a_path_that_cannot_be_read(self):
        level = read().level
        at = level.drm.ptr(level.terrain.intros[1].offset + 0x38)
        spline = level.drm.ptr(at)
        data = bytearray(rooms.drm())
        struct.pack_into("<h", data, level.drm.header_size + spline + 4, 0x7FFF)
        room = scene.from_files("test1", "tests", bytes(data), rooms.crm())
        self.assertEqual([p for p in room.problems if "path" in p][0][:18], "lamp #2: its path ")
        self.assertIsNone(self.one(room, "object:78").path)

    def test_markers(self):
        room = read(sound=True)
        e = self.one(room, "marker:79")
        self.assertEqual((e.label, e.place, e.path), ("marker #0", (1, 1, 1), None))
        e = self.one(room, "plan:2")
        self.assertEqual((e.label, e.place), ("Plan marker 2", (40, 80, 0)))
        e = self.one(room, "sound:4584")
        self.assertEqual((e.label, e.place, e.props["Sounds"], e.links), ("Sound 4584", (70, 30, 10), 3, ["event:1"]))

    def test_groups_and_effects_have_a_box(self):
        room = read()
        e = self.one(room, "group:5")
        self.assertEqual((e.label, e.box, e.spectral_box), ("Moving group 5", ((1000, 0, 500), (1100, 50, 580)), ((1000, 0, 500), (1100, 50, 620))))
        self.assertEqual((e.place, e.props["Faces"]), ((1050, 25, 540), 1))
        self.assertEqual([x.key for x in room.elements if x.kind == "group"], ["group:5"])      # not the floor, not the trigger faces
        a, b = self.one(room, "effect:vmotest01"), self.one(room, "effect:vmotest02")
        self.assertEqual((a.box, a.spectral_box), (((0, 100, 0), (100, 100, 0)), ((0, 92, 0), (107, 100, 9))))
        self.assertEqual((b.box, b.spectral_box), (((50, 0, 0), (100, 50, 80)), ((50, 0, 0), (100, 50, 120))))
        self.assertEqual((a.props["Changes"], b.props["Changes"], a.props["Vertices"]), ("light", "places", 2))

    def test_an_effect_without_a_name_has_its_number(self):
        _, second = rooms.EFFECTS
        room = read(effects=((None, 4, (2, 3)), (None, 8, (4, 1)), second))
        found = [e for e in room.elements if e.kind == "effect"]
        self.assertEqual([(e.key, e.label, e.name, e.number) for e in found],
                         [("effect:0", "Effect 0", "", 0), ("effect:1", "Effect 1", "", 1), ("effect:vmotest02", "vmotest02", "vmotest02", 0)])
        self.assertEqual([e.box for e in found[:2]], [((0, 100, 0), (100, 100, 0)), found[2].box])
        self.assertEqual(room.problems, [])
        room = read(effects=((None, 4, (2, 3000)),))
        self.assertEqual(room.problems, ["effects: number 0: it names a vertex that is not there"])

    def test_camera_keys(self):
        a, b = (self.one(read(), k) for k in ("camkey:6", "camkey:6~2"))
        self.assertEqual((a.label, a.place, a.path), ("Camera key 6", (-500, 10, 300), [(-500, 10, 300), (50, 50, 0)]))
        self.assertEqual((b.place, b.links), ((0, 0, 900), ["trigger:8"]))

    def test_find(self):
        found = read().elements
        self.assertEqual(elements.find(found, "group:5").key, "group:5")
        self.assertEqual(elements.find(found, "object:80").key, "campath:80")       # another room cannot know what it is
        self.assertEqual(elements.find(found, "trigger:3").key, "portal:3")         # a doorway is a trigger too
        self.assertIsNone(elements.find(found, "object:5"))
        self.assertIsNone(elements.find(found, ""))

    def test_a_list_that_is_too_long(self):
        for field, kind in ((0x58, "camera keys"), (0xE0, "plan markers"), (8, "effects"), (0xE8, "sounds")):
            for count in (-1, 0x7FFFFFFF):
                data = bytearray(rooms.drm())
                struct.pack_into("<i", data, 2048 + field, count)
                room = scene.from_files("test1", "tests", bytes(data), rooms.crm())
                self.assertEqual([p.split(":")[0] for p in room.problems], [kind] )
                self.assertTrue(any(e.kind == "event" for e in room.elements))

    def test_links_go_both_ways(self):
        a, b = (elements.Element("object", k, k, 0) for k in ("a", "b"))
        for _ in range(2):
            elements.link(a, b)
        elements.link(a, a)
        self.assertEqual((a.links, b.links), (["b"], ["a"]))

    def test_equal_numbers_get_their_own_keys(self):
        same = [elements.Element("object", "object:1", "x", 0) for _ in range(3)]
        self.assertEqual([e.key for e in elements._unique(same)], ["object:1", "object:1~2", "object:1~3"])


SCRIPT = """\
event 1
when [0]
    trigger 8.CROSSED != 3
    event -3.VARIABLE(1) < 207
do [0]
    GAME.CAMERA.SETFOCUS = campath #29
    GAME.TIMER(911)
when [1]
    room entered.CROSSED
do [2]
    lamp #1.POSITION.Z = (lamp #1.POSITION.Z + 57) * 23
    event -3.CALL"""


class Scripts(unittest.TestCase):
    def one(self, room, key="event:1"):
        return next(e for e in room.elements if e.key == key)

    def test_the_text(self):
        self.assertEqual(self.one(read()).script, SCRIPT)

    def test_what_has_no_name_or_is_not_whole(self):
        self.assertEqual(self.one(read(), "event:-3").script.split("\n"), [
            "event -3", "do [0]", "    lamp #2.VARIABLE(0)++", "    .<500> <8>", "    ONCE", "    found 1.START", "    <13>", "    <thing 60>",
            "    9 <12>"])

    def test_operators(self):
        def line(*words):
            return scripts.statements(words, ["a", "b"])
        a, b = (1, 0), (1, 1)
        for number, sign in ((3, "="), (4, "=="), (13, "+"), (14, "-"), (15, "*"), (16, "/"), (19, ">"), (20, ">="), (21, "<"), (22, "<="),
                             (23, "!="), (24, "%"), (32, "&")):
            self.assertEqual(line(*a, *b, number, 5), ["a %s b" % sign])
        self.assertEqual(line(*a, 18, 5), ["a--"])
        self.assertEqual(line(17, 5), ["<17>"])
        self.assertEqual(line(28, 2, 0x5D, 1, 2, 5, 29, 2, 4, 5), ["GAME.SHAKE(1, 2)", "PLAYER.DESTROY"])
        self.assertEqual(line(*a, *b, 12, 3, 14, 14, 5), ["a - (b - 3)"])
        self.assertEqual(line(*a, *b, 13, 2, 6, 5), ["(a + b).X"])
        self.assertEqual(line(*a, *b, 5), ["a b"])                          # one is left over: both are shown
        self.assertEqual(line(5, 5), ["<empty>", "<empty>"])
        self.assertEqual(line(), [])

    def test_the_data_of_attributes(self):
        for count, names in ((0, "TIME X CAMERA RAZ_MANA"), (1, "VARIABLE SPHERE MOVEZSNAP WATERMOVEZSNAP TIMER MOVETOROLL SOUND"),
                             (2, "CYLINDER SETCLIP MOVEZ WATERMOVEZ SCREENWIPE RANDOM SHAKE SET_VOLUME SET_PITCH"), (3, "BOX"), (4, "PAD_SHOCK")):
            for name in names.split():
                data = range(70, 70 + count)
                want = "GAME.%s%s 9" % (name, "(%s)" % ", ".join(map(str, data)) if count else "")
                self.assertEqual(scripts.statements((28, 2, scripts.ATTRIBUTES.index(name), *data, 12, 9, 5), []), [want])
        self.assertEqual((scripts.ATTRIBUTES[1], scripts.ATTRIBUTES[0x32], scripts.ATTRIBUTES[0xAA]), ("TIME", "CROSSED", "RAZ_MANA"))

    def test_objects_by_name(self):
        def one(unit):
            event = self.one(read(events=[(1, [("any", "lamp?", unit)], [(None, "8 5 @0 5 9")])]))
            return event.links, event.script.split("\n")[2].strip()
        self.assertEqual(one(rooms.UNIT), (["object:77", "object:78"], "any lamp"))
        self.assertEqual(one(63), (["object:77", "object:78"], "any lamp"))         # 63: in any room
        self.assertEqual(one(rooms.FAR), ([], "any lamp in test2"))

    def test_a_moment_of_another_room(self):
        self.assertNotIn("trigger:-2", [e.key for e in read(events=[(1, [("trigger", -2, rooms.FAR)], [])]).elements])

    def test_the_first_and_the_last_word(self):
        def lines(condition, action):
            return scripts.text(scripts.Event(4, 0, [], [(condition, action)]), []).split("\n")[1:]
        self.assertEqual(lines((6, 5, 28, 5, 7), (8, 5, 29, 5, 9)), ["when [0]", "    GAME", "do [0]", "    PLAYER"])
        self.assertEqual(lines((6, 28, 5, 7), (8, 5, 5, 9)), ["when [0]", "    GAME", "do [0]", "    <empty>"])
        self.assertEqual(lines((28, 5, 7), (8, 5, 12, 9)), ["when [0]", "    GAME", "    <7>", "do [0]", "    <12>"])
        self.assertEqual(lines((), (8,)), ["when [0]", "do [0]"])

    def test_links(self):
        room = read()
        e = self.one(room)
        self.assertEqual(e.links, ["object:77", "campath:80", "group:5", "trigger:8", "trigger:-5", "event:-3", "effect:vmotest01", "object:78",
                                   "portal:3", "test2/object:900", "test2/trigger:-4", "test2/"])
        self.assertEqual((e.props["Things"], e.props["Actions"]), (19, 3))
        self.assertEqual(e.props["Not found"], ("object 4000", "trigger 44", "object 4584", "group 77"))
        for key in e.links:
            if "/" not in key:
                self.assertIn("event:1", self.one(room, key).links, key)
        self.assertEqual(self.one(read(sound=True)).props["Not found"], ("object 4000", "trigger 44", "group 77"))
        self.assertNotIn("Not found", self.one(room, "event:-3").props)

    def test_another_room(self):
        def text(room):
            words = (6, 5, *(w for i in range(10, 19) for w in (1, i)), 5, 7)
            level = room.level
            event = next(x for x in scripts.read(level, []) if x.number == 1)
            event.actions = [(words, None)]
            return scripts.text(event, scripts.names(event, room.elements, level, {99: "test2"}.get)[0]).split("\n")[2].strip()
        self.assertEqual(text(read()), "object 900 in test2 event 7 in room 1301 object 4000 (not found) trigger 44 (not found) "
                                       "object 4584 (not found) room loaded in test2 room test2 group 77 (not found) thing 3 of type 9")
        asked = []
        room = scene.from_files("test1", "tests", rooms.drm(), rooms.crm(), unit_name=lambda n: asked.append(n) or "test9")
        self.assertIn("test9/event:7", self.one(room).links)
        self.assertEqual(asked, [rooms.FARTHER])                    # the doorway names the other one

    def test_a_bad_event(self):
        good = read()
        d = good.level.drm
        at = d.ptr(d.ptr(0xDC) + 4)
        for offset, value in ((2, 0x7FFF), (0x10, 0x7FFFFF), (0x14, 0x7FFFFF)):
            data = bytearray(rooms.drm())
            struct.pack_into("<I" if offset > 2 else "<h", data, d.header_size + at + offset, value)
            room = scene.from_files("test1", "tests", bytes(data), rooms.crm())
            self.assertEqual([p.split(":")[0] for p in room.problems], ["event 1"], hex(offset))
            self.assertEqual([e.key for e in room.elements if e.kind == "event"], ["event:-3"])

    def test_a_room_without_events(self):
        room = read(events=())
        self.assertEqual(([e for e in room.elements if e.kind == "event"], room.problems), ([], []))


class Settings(unittest.TestCase):
    def test_music_and_flags(self):
        s = read().settings
        self.assertEqual((s.theme, s.flags, roomsettings.mood(s.flags)), (rooms.THEME, rooms.FLAGS, "Suspense"))
        self.assertEqual(read(theme=None).settings.theme, "")
        self.assertEqual([roomsettings.mood(f) for f in (0x20 | 0x4, 0x8 | 0x4, 0x3C, 0x20, 0x200)],
                         ["Suspense", "Danger", "Combat", "Puzzle", ""])
        self.assertTrue(set(roomsettings.THEMES) >= {rooms.THEME} and all(len(k) == 2 for k in roomsettings.THEMES))

    def test_lights(self):
        s = read().settings
        lists = lambda lamps: [list(lamp) for lamp in lamps]        # noqa: E731
        self.assertEqual(s.raziel, {r: lists(rooms.RAZIEL_LIGHT[r]) for r in scene.REALMS})
        self.assertEqual(s.groups, {r: [lists(g) for g in rooms.LIGHTS[r]] for r in scene.REALMS})
        self.assertEqual(s.objects, [list(rooms.LIGHT_GROUPS.get(i[2], (0, 0))) for i in rooms.INTROS])
        props = next(e for e in read().elements if e.key == "object:77").props
        self.assertEqual((props["Light group"], props["Spectral light group"]), (1, 0))

    def test_which_light_the_game_takes(self):
        whole, bare = read().settings, read(**rooms.BARE).settings
        first, second = whole.groups["material"]
        took = lambda *a: roomsettings.light_of(*a)             # noqa: E731
        self.assertEqual(took(whole, "spectral"), (whole.raziel["spectral"], None))
        self.assertEqual(took(bare, "material"), (first, 0))
        self.assertEqual(took(whole, "material", (1, 0)), (second, 1))
        self.assertEqual(took(whole, "spectral", (1, 0)), (whole.groups["spectral"][0], 0))
        self.assertEqual(took(bare, "spectral", (1, 0)), (second, 1), "the material group's number counts there")
        self.assertEqual(took(whole, "spectral", (0, 3)), (None, 3))
        none = read(**rooms.DARK).settings
        self.assertEqual((none.groups, took(none, "spectral")), ({"material": [], "spectral": []}, (None, 0)))

    def test_each_build(self):
        whole = read().settings
        for build in OLD:
            s = read(build=build).settings
            same = ("theme", "flags", "objects", "background", "day_light", "day_background")
            self.assertEqual([getattr(s, k) for k in same], [getattr(whole, k) for k in same], build)
            self.assertEqual(s.groups["material"], whole.groups["material"], build)
            self.assertEqual(s.groups["spectral"], [] if build.startswith("february") else whole.groups["spectral"], build)
            self.assertEqual(s.raziel, whole.raziel if build == "may" else dict.fromkeys(scene.REALMS), build)

    def test_what_cannot_be_read(self):
        data = bytearray(rooms.drm())
        d = drm.Drm(bytes(data))
        for at, what in ((d.ptr(0x04) + 4, "lights: 99999 groups"), (d.ptr(0x54) + 4, "lights: -4 groups")):
            bad = bytearray(data)
            struct.pack_into("<i", bad, d.header_size + at, int(what.split()[1]))
            room = scene.from_files("test1", "tests", bytes(bad), rooms.crm())
            self.assertEqual(room.problems, [what])
            self.assertEqual((room.settings.theme, room.settings.raziel["material"][0][0]), (rooms.THEME, 4096))
            with self.assertRaisesRegex(ValueError, "groups"):
                roomsettings.read(drm.Drm(bytes(bad)))


class Music(unittest.TestCase):
    """roomsettings.apply: only what is asked for changes in the file."""
    FLAGS, THEME = 0xCC, 0xF4

    def edited(self, data, **new):
        return edited(data, lambda s: s.update(new))

    def test_no_change(self):
        for kw in ({}, {"theme": None}, {"theme": "pillar1"}, rooms.BARE, rooms.DARK):
            data = rooms.drm(**kw)
            self.assertEqual(self.edited(data), (False, data))

    def test_only_its_own_bytes(self):
        data = rooms.drm()
        at = drm.Drm(data).ptr(self.THEME)
        for new, places in (({"theme": "wc"}, [at, at + 1]), ({"flags": rooms.FLAGS ^ 0x2}, [self.FLAGS]),
                            ({"theme": "uc", "flags": 0}, [self.FLAGS, self.FLAGS + 1, at, at + 1])):
            changed, out = self.edited(data, **new)
            self.assertEqual((changed, differs(data, out)), (True, places), new)

    def test_the_first_theme_of_a_room(self):
        data = rooms.drm(theme=None)
        _, out = self.edited(data, theme="al")
        old, new = drm.Drm(data), drm.Drm(out)
        self.assertEqual((len(new) - len(old), new.reloc - old.reloc, new.ptr(self.THEME)), (4, {self.THEME}, len(old)))
        self.assertEqual(new.body[:self.THEME] + new.body[self.THEME + 4:len(old)], old.body[:self.THEME] + old.body[self.THEME + 4:])
        self.assertEqual(new.body[-4:], b"al\0\0")

    def test_no_theme_any_more(self):
        data = rooms.drm()
        _, out = self.edited(data, theme="")
        old, new = drm.Drm(data), drm.Drm(out)
        self.assertEqual((old.reloc - new.reloc, new.unpack("I", self.THEME), len(new)), ({self.THEME}, (0,), len(old)))
        self.assertEqual(new.cstr(old.ptr(self.THEME)), rooms.THEME, "the text stays")

    def test_a_text_that_something_else_uses(self):
        for shift in (0, 2):
            d = drm.Drm(rooms.drm())
            at = d.ptr(self.THEME)
            other = rooms.July.effects + 4      # a list that no setting is in
            d.pack("I", other, at + shift)
            _, out = self.edited(d.to_bytes(), theme="wc")
            new = drm.Drm(out)
            self.assertEqual((new.ptr(other), new.cstr(at), new.ptr(self.THEME)), (at + shift, rooms.THEME, len(d)))
            self.assertEqual(sorted(new.reloc_order), sorted(d.reloc_order), "a pointer is in the list one time")
            _, out = self.edited(d.to_bytes(), flags=0)
            self.assertEqual(len(out), len(d.to_bytes()), "the theme is as before")

    def test_a_longer_and_a_shorter_word(self):
        _, out = self.edited(rooms.drm(theme="pillar1"), theme="al")
        self.assertEqual(len(out), len(rooms.drm(theme="pillar1")))
        _, out = self.edited(rooms.drm(theme="p"), theme="al")
        self.assertEqual(len(out), len(rooms.drm(theme="p")) + 4)

    def test_the_choice_in_the_box(self):
        flags = 0x800 | 0x40 | 0x8 | 0x4 | 0x200         # danger, and suspense that the game does not look at
        self.assertEqual(roomsettings.choose(flags, "Danger", {"Glyph room"}), flags)
        self.assertEqual(roomsettings.choose(flags, "Calm", {"Glyph room"}), 0x800 | 0x40 | 0x200)
        self.assertEqual(roomsettings.choose(flags, "Puzzle", {"Forge", "Outdoors"}), 0x800 | 0x40 | 0x20 | 0x100 | 0x2)

    def test_a_piece_that_the_theme_does_not_have(self):
        everything = roomsettings.GLYPH | roomsettings.FORGE | roomsettings.BATTLE
        self.assertEqual(roomsettings.missing("uc", everything), ["Ash Village has no glyph piece", "Only Drowned Abbey has a forge piece"])
        self.assertEqual(roomsettings.missing("sn", everything ^ roomsettings.FORGE), ["Sound Glyph has no battle piece"])
        self.assertEqual([roomsettings.missing(*a) for a in (("al", 0x100), ("uc", 0x2), ("", everything), ("pillar1", everything))], [[]] * 4)


class Lights(unittest.TestCase):
    """roomsettings.apply: the lights, and the groups of the objects."""
    NEW = [[4096, 0, 0, 7, 70, 700], [0, 4096, 0, 11, 110, 1100], [0, 0, 4096, 13, 130, 1300]]
    RAZIEL, LISTS = {"material": 0x180, "spectral": 0x184}, {"material": 0x04, "spectral": 0x54}

    def test_what_the_editor_reads(self):
        s = settings_of(rooms.drm(more=[(9, "test7,1", (0, 0, 500)), (10, "test2,9", (0, 0, 900)), (11, "test1,3", (0, 0, 1300))]))
        self.assertEqual(s["doorways"], ["test2", "test7"], "each one time, and not the room itself")
        self.assertEqual(s["objects"], {str(i[2]): list(rooms.LIGHT_GROUPS.get(i[2], (0, 0))) for i in rooms.INTROS})
        self.assertEqual((s["theme"], s["flags"], s["game_light"]), (rooms.THEME, rooms.FLAGS, None))

    def test_a_light_changes_in_place(self):
        data = rooms.drm()
        d = drm.Drm(data)
        for realm in scene.REALMS:
            first = d.ptr(d.ptr(self.LISTS[realm]) + 8)
            last = len(rooms.LIGHTS[realm]) - 1
            for at, change in ((d.ptr(self.RAZIEL[realm]), lambda s: s["raziel"][realm].__setitem__(1, self.NEW[1])),
                               (first + 64 * last, lambda s: s["groups"][realm][last].__setitem__(1, self.NEW[1]))):
                changed, out = edited(data, change)
                # a row of the first matrix, and a column of the second one
                its = {at + 6 + k for k in range(6)} | {at + 32 + 6 * c + 2 + k for c in range(3) for k in range(2)}
                self.assertTrue(changed and differs(data, out) and set(differs(data, out)) <= its)

    def test_the_group_of_an_object(self):
        data = rooms.drm()
        intro = {i.UniqueID: i.offset for i in level.parse_level(data).terrain.intros}
        for uid, numbers, places in ((77, [0, 0], [0x1E]), (78, [0, 0], [0x40]), (79, [1, 255], [0x1E, 0x40])):
            changed, out = edited(data, lambda s: s["objects"].update({str(uid): numbers}))
            self.assertEqual((changed, differs(data, out)), (True, [intro[uid] + k for k in places]))

    def test_the_first_light_of_raziel(self):
        data = rooms.drm(**rooms.BARE)
        for realm in scene.REALMS:
            _, out = edited(data, lambda s: s["raziel"].update({realm: self.NEW}))
            old, new, field = drm.Drm(data), drm.Drm(out), self.RAZIEL[realm]
            self.assertEqual((len(new) - len(old), new.reloc - old.reloc, new.ptr(field)), (64, {field}, len(old)))
            self.assertEqual(new.body[:field] + new.body[field + 4:len(old)], old.body[:field] + old.body[field + 4:])
            _, back = edited(out, lambda s: s["raziel"].update({realm: None}))
            self.assertFalse(drm.Drm(back).is_ptr(field))

    def test_a_group_more(self):
        for lights, more in ((rooms.LIGHTS, 0), (dict.fromkeys(scene.REALMS), 12)):     # 12: a room without a list gets its head too
            data = rooms.drm(lights=lights)
            for realm in scene.REALMS:
                _, out = edited(data, lambda s: s["groups"][realm].append(self.NEW))
                old, new, count = drm.Drm(data), drm.Drm(out), len(lights[realm] or ()) + 1
                self.assertEqual(len(new) - len(old), 64 * count + more)
                head = new.ptr(self.LISTS[realm])
                self.assertEqual(new.ptr(head + 8), len(old) + more)
                same = [i for i in range(len(old)) if old.body[i] != new.body[i]]
                self.assertTrue(set(same) <= {*range(head + 4, head + 12), *range(self.LISTS[realm], self.LISTS[realm] + 4)}, same)

    def test_a_longer_list_does_not_grow_over_its_neighbour(self):
        """Also when no pointer leads to what is behind it."""
        d = drm.Drm(rooms.drm())
        behind = d.ptr(d.ptr(0x04) + 8) + 64 * 2
        d.set_ptr(self.RAZIEL["material"], None)            # his light is the next thing in the file
        _, out = edited(d.to_bytes(), lambda s: s["groups"]["material"].append(self.NEW))
        self.assertEqual(drm.Drm(out).body[behind:behind + 64], d.body[behind:behind + 64])

    def test_the_first_spectral_groups(self):
        """Until now the objects took the material groups there. One that is not in the settings, a new copy, still gets the same light."""
        def change(s):
            s["groups"]["spectral"] = s["groups"]["material"] + [self.NEW]
            s["objects"] = {"78": [0, 2]}
        at = level.parse_level(rooms.drm(**rooms.BARE))
        want = settings_of(rooms.drm(**rooms.BARE))
        change(want)
        roomsettings.apply(at, want)
        got = settings_of(at.drm.to_bytes())["objects"]
        self.assertEqual((got["77"], got["78"], got["79"]), ([1, 1], [0, 2], [0, 0]))

    def test_only_what_is_in_the_file(self):
        at = level.parse_level(rooms.drm())
        roomsettings.apply(at, {"raziel": {"spectral": self.NEW}})
        got, old = settings_of(at.drm.to_bytes()), settings_of(rooms.drm())
        self.assertEqual(got.pop("raziel"), {"material": old.pop("raziel")["material"], "spectral": self.NEW})
        self.assertEqual(got, old)

    def test_a_light_that_something_else_uses(self):
        d = drm.Drm(rooms.drm())
        at = d.ptr(self.RAZIEL["material"])
        d.pack("I", self.RAZIEL["spectral"], at)
        _, out = edited(d.to_bytes(), lambda s: s["raziel"].update(material=self.NEW))
        self.assertEqual((drm.Drm(out).ptr(self.RAZIEL["spectral"]), drm.Drm(out).ptr(self.RAZIEL["material"])), (at, len(d)))

    def test_a_group_stays(self):
        at = level.parse_level(rooms.drm())
        with self.assertRaisesRegex(ValueError, "scripts"):
            roomsettings.apply(at, {"groups": {"material": [self.NEW]}})

    def test_the_light_of_the_game(self):
        """It is in the program: three lamps of one grey, with zeros behind them."""
        group = struct.pack("<9h14x9h14x", *[n for lamp in self.NEW for n in lamp[:3]], *[77] * 9)
        noise = bytes(range(1, 65)) + bytes(64) + struct.pack("<9h14x", *[5] * 9)
        want = [[*lamp[:3], 77, 77, 77] for lamp in self.NEW]
        for program, found in ((noise + group + noise, want), (group, want), (noise, None), (b"", None), (noise + b"\1\1" + group, None)):
            self.assertEqual(roomsettings.game_light(program), found)

    def test_the_directions_in_the_program(self):
        """The longest run of lengths of one: a shorter one and a single direction are something else."""
        turns = np.linspace(0, 6, 150)
        table = np.stack([np.cos(turns), np.sin(turns) * 0.6, np.sin(turns) * 0.8], 1)
        rows = lambda some: np.concatenate([np.rint(some * 4096), np.zeros((len(some), 1))], 1).astype("<i2").tobytes()      # noqa: E731
        noise = bytes(range(40)) + rows(table[:50]) + bytes(16)
        for before in (b"", b"1234", noise, noise + b"1234"):
            got = characters.directions(before + rows(table) + noise)
            self.assertEqual(len(got), 150)
            self.assertLess(np.abs(got - table).max(), 2e-4)
        for program in (b"", b"123", noise, rooms.program()):
            self.assertIsNone(characters.directions(program))

    def test_the_program_on_a_disc(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "game.bin")
            for program, found in ((rooms.program(), [list(lamp) for lamp in rooms.GAME_LIGHT]), (b"another file" * 9, None), (b"", None)):
                with open(path, "wb") as f:
                    f.write(image({"test1": rooms.drm()}, program=program))
                read = disc.CdImage(path).program()
                self.assertEqual((read, roomsettings.game_light(read)), (program if found else b"", found))

    def test_an_object_of_another_room(self):
        """The number of its group belongs to its own room. A copy of an object of this room keeps the number."""
        bell = rooms.drm("test2", intros=[("bell", 1, 77, (0, 0, 0), 0, (0, 0, 0), 0)])
        self.assertEqual(settings_of(bell)["objects"], {"77": [1, 0]})
        other = level.parse_level(bell)
        other.drm.body[other.terrain.intros[0].offset + 0x40] = 3
        own, rows = level.parse_level(rooms.drm()), []
        for i in own.terrain.intros:
            rows += intros.arrow_obj("intro_%d_%s" % (i.UniqueID, i.name), i.position, i.rotation[2])
        rows += intros.arrow_obj("intro_new_bell", (5, 5, 5), 0) + intros.arrow_obj("intro_77_lamp.001", (6, 6, 6), 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "intros.obj")
            with open(path, "w") as f:
                f.write("\n".join(rows))
            out, _, _ = intros.apply_intros(rooms.drm(), path, 0.01, [other])
        got = settings_of(out)["objects"]               # 81: the bell. 82: the copy
        self.assertEqual((got["81"], got["82"], got["77"]), ([0, 0], [1, 0], [1, 0]))


class OldFaults(unittest.TestCase):
    """levelpatch.py: some rooms of the game have faults of their own. Only a new one stops a save."""
    LIFT, FLOOR = 1, 0          # trees

    def damaged(self, data, tree, by=1):
        """The room with a box of one leaf that does not have its vertices any more. `by`: 1 for the material realm, 2 for both."""
        d = drm.Drm(data)
        for box in (0x10, 0x1C)[:by]:
            d.pack("6h", level.parse_level(data).terrain.trees[tree].leaves[0].offset + box, 9, 9, 9, 9, 9, 9)
        return d.to_bytes()

    def patch(self, data, *args, **new):
        """levelpatch.py with other settings for the room: (exit code, what it wrote or None, what it said)."""
        with tempfile.TemporaryDirectory() as tmp:
            old, out, room = (os.path.join(tmp, n) for n in ("old.drm", "new.drm", "room.json"))
            with open(old, "wb") as f:
                f.write(data)
            with open(room, "w") as f:
                json.dump(new, f)
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                code = levelpatch.main(["--drm", old, "-o", out, "--room", room, *args])
            if not os.path.exists(out):
                return code, None, said.getvalue()
            with open(out, "rb") as f:
                return code, f.read(), said.getvalue()

    def test_an_old_fault_does_not_stop_a_save(self):
        for by in (1, 2):
            code, out, said = self.patch(self.damaged(rooms.drm(), self.LIFT, by), theme="wc")
            self.assertEqual((code, settings_of(out)["theme"]), (0, "wc"))
            self.assertEqual(said.count("the room had this fault before: tree 1: 1 "), by, said)
            self.assertNotIn("CHECK FAILED", said)

    def test_a_room_without_faults(self):
        code, _, said = self.patch(rooms.drm(), theme="wc")
        self.assertEqual((code, "fault" in said), (0, False))

    def test_a_new_fault_stops_it(self):
        """The same kind in another tree or in the other realm is a new one, and so is a larger number."""
        good, lift = rooms.drm(), self.damaged(rooms.drm(), self.LIFT)
        for old, new in ((good, lift), (lift, self.damaged(lift, self.FLOOR)), (lift, self.damaged(rooms.drm(), self.LIFT, 2))):
            with patch.object(levelpatch.edit.LevelEditor, "build", lambda ed, new=new: new):
                code, out, said = self.patch(old)
            self.assertEqual((code, out, said.count("CHECK FAILED")), (1, None, 1), said)

    def test_worse_and_better(self):
        old, box = {("box", 0): (2, "two"), ("sphere", 0): (4.5, "a miss")}, ("box", 0)
        for new, want in ((old, []), ({box: (1, "one")}, []), ({box: (3, "three")}, ["three"]), ({("sphere", 0): (4.6, "more")}, ["more"]),
                          ({("box", 1): (1, "another tree")}, ["another tree"]), ({}, [])):
            self.assertEqual(levelpatch.new_faults(old, new), want)

    def test_new_geometry_gets_no_old_faults(self):
        """The trees of its faces are made again, so each fault is a new one."""
        for data, want in ((rooms.drm(), 0), (self.damaged(rooms.drm(), self.LIFT), 1)):
            with contextlib.redirect_stdout(io.StringIO()):
                _, bad, _ = bspbuild.check(data, 1, "test")
            self.assertEqual(sum("leaf boxes" in b for b in bad), want, bad)


class Daylight(unittest.TestCase):
    OUTDOORS = 0x2

    def test_the_phases(self):
        names = {h * 60 + m: daylight.PHASES[daylight.phase(h * 60 + m)] for h, m in
                 ((0, 0), (6, 0), (6, 1), (6, 59), (7, 0), (17, 59), (18, 0), (18, 59), (19, 0), (24, 0))}
        self.assertEqual(list(names.values()), ["Night", "Night", "Dawn", "Dawn", "Day", "Day", "Dusk", "Dusk", "Night", "Night"])
        self.assertEqual([daylight.phases(6 * 60 + m) for m in (0, 15, 30, 45)], [(0, 0, 0), (0, 1, 2048), (1, 2, 0), (1, 2, 2048)])
        self.assertEqual([daylight.phases(18 * 60 + m) for m in (0, 30, 45)], [(2, 3, 0), (3, 0, 0), (3, 0, 2048)])

    def test_the_light_of_a_room(self):
        room = read(flags=self.OUTDOORS)
        stored = np.array([[c & 0xF8 for c in colour] for colour in rooms.COLOURS])[room.vertex[:9]]
        for minute, phase in ((0, 0), (6 * 60 + 30, 1), (12 * 60, 2), (18 * 60 + 30, 3)):
            want = stored * np.array(rooms.DAY_LIGHT[phase]) // 4096
            self.assertEqual(daylight.colours(room, "material", minute)[:9].tolist(), want.tolist(), minute)
            self.assertEqual(daylight.background(room, "material", minute),
                             rooms.BACKGROUND if phase == 2 else rooms.DAY_BACKGROUND[phase])
        self.assertEqual(daylight.background(room, "material", 6 * 60 + 15), (110, 115, 110))
        self.assertTrue((daylight.colours(room, "spectral", 0) == room.colours["spectral"]).all())
        self.assertEqual(daylight.background(room, "spectral", 0), rooms.SPECTRAL_BACKGROUND)

    def test_a_room_that_does_not_follow_the_clock(self):
        room = read()
        self.assertFalse(daylight.follows(room) or daylight.changes(room))
        self.assertIs(daylight.colours(room, "material", 0), room.colours["material"])
        self.assertEqual(daylight.background(room, "material", 0), rooms.BACKGROUND)
        self.assertTrue(daylight.follows(read(name="Train6")), "it is open to the sky")
        self.assertTrue(daylight.changes(read(flags=self.OUTDOORS)) and not daylight.changes(read(flags=self.OUTDOORS), "spectral"))

    def test_sunbeams(self):
        (first, count, number, offset), *others = rooms.TREES
        room = read(trees=[(first, 1, number, offset, 0x40 | 0x1), *others])        # one face of the floor: 0, 1 and 2
        self.assertEqual(sorted(set(room.vertex[room.beams])), [0, 1, 2])
        for realm in scene.REALMS:
            self.assertTrue(daylight.changes(room, realm))
            full = room.full[realm].astype(int)
            for minute, sun in ((0, 0), (6 * 60 + 30, 2048), (12 * 60, 4096)):
                got = daylight.colours(room, realm, minute)
                self.assertEqual(got[room.beams].tolist(), (full * sun // 4096)[room.beams].tolist(), (realm, minute))
                self.assertEqual(got[~room.beams].tolist(), room.colours[realm][~room.beams].tolist())
        self.assertEqual(full[0].tolist(), [248, 0, 248])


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
            whole = dict(build=build, **rooms.marked((rooms.WALL, rooms.CLIMB), (rooms.BARS, rooms.GATE)))
            body, room = drm.Drm(rooms.drm(**whole)).body, read(**whole)
            for e in room.elements:
                start = {"portal": rooms.OTHER_SIDE, "object": "lamp", "marker": "marker", "campath": "campath"}.get(e.kind)
                if start:
                    self.assertEqual(bytes(body[e.offset:e.offset + len(start)]), start.encode(), (build, e.key))
                    self.assertEqual(struct.unpack_from("<i", body, e.offset + 0x10)[0], e.number, (build, e.key))
                elif e.kind == "event":
                    self.assertEqual(struct.unpack_from("<h", body, e.offset)[0], e.number)
                elif e.kind == "camkey":
                    self.assertEqual(struct.unpack_from("<3h", body, e.offset), e.place)
                elif e.kind in walls.MARKS:
                    self.assertEqual(struct.unpack_from("<H", body, e.offset + 10)[0], walls.MARKS[e.kind].flag)
            self.assertEqual({e.kind for e in room.elements}, set(elements.KINDS) - {"sound"})

    def test_a_field_that_the_file_does_not_have(self):
        # each part of the Level at its first and last word: how far July's is behind the old one. None: only July has it
        for build, parts in (
                ("february", {0: (0, 0x44), 8: (0x50, 0x58, 0x98, 0xA4, 0xE4), 16: (0xF0, 0x17C), None: (0x48, 0x54, 0x9C, 0xEC, 0x180)}),
                ("february 16", {0: (0, 0x48), 4: (0x50, 0x58, 0x98, 0xA4, 0xE4), 12: (0xF0, 0x17C), None: (0x4C, 0x54, 0x9C, 0xEC, 0x180)}),
                ("april", {0: (0, 0xE4), 8: (0xF0, 0x17C), None: (0xE8, 0x180)})):
            level = layouts.read(rooms.drm(build=build), rooms.crm())
            for back, places in parts.items():
                for at in places:
                    self.assertEqual(level.origin(at), None if back is None else at - back, (build, hex(at)))

    def test_a_level_that_is_shorter_than_its_struct(self):
        whole, short = (drm.Drm(layouts.read(rooms.drm(build="february", short=n), rooms.crm()).data) for n in (0, 4))
        self.assertEqual(bytes(short.body[0x17C:0x180]), bytes(4))      # not the first bytes of what is behind it
        self.assertEqual(whole.ptr(0x98) - 0x188, short.ptr(0x98) - 0x188 + 4)
        self.assertEqual(things(read(build="february", short=4)), things(read()))

    def test_the_terrain_of_an_old_level(self):
        # July's Terrain at its first and last words, and where the file has them. February's first two mean something else
        for build, first, last in (("february", None, 0x58), ("february 16", None, 0x58), ("april", 0, 0x58), ("may", 0, 0x58)):
            data = rooms.drm(build=build)
            source, at = layouts.read(data, rooms.crm()), drm.Drm(data).ptr(0)
            new = drm.Drm(source.data).ptr(0)
            self.assertEqual((source.origin(new), source.origin(new + 0x50)), (None if first is None else at + first, at + last), build)

    def test_a_level_that_the_launcher_has_converted(self):
        data = bytearray(rooms.drm())
        for layout in layouts.LAYOUTS:                                  # its version word is still the prototype's
            struct.pack_into("<I", data, 2048 + layouts.VERSION, layout.version)
            room = scene.from_files("test1", "tests", bytes(data), rooms.crm())
            self.assertEqual((things(room), room.problems), (things(read()), []), layout.build)

    def test_the_sounds_of_may(self):
        room = read(build="may", sound=True)
        self.assertEqual(things(room), things(read(sound=True)))
        self.assertEqual([e.key for e in room.elements if e.kind == "sound"], ["sound:%d" % rooms.SOUND[0]])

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
        for build, table in (("july", signals.JULY), ("may", signals.APRIL), ("april", signals.APRIL),
                             ("february 16", signals.FEBRUARY), ("february", signals.FEBRUARY)):
            form, source = rooms.BUILDS[build], layouts.read(rooms.drm(build=build), rooms.crm())
            d = drm.Drm(source.data)
            self.assertIs(source.signals, table)
            at, end = d.ptr(0xD0), d.ptr(0xD4)
            found, at = signals.read(d, at, table)
            self.assertEqual([k for k, _ in found], [k for k, _ in form.lost] + [form.stream])      # none is left out
            self.assertEqual(d.cstr(found[-1][1] + 8), rooms.OTHER_SIDE)
            found, at = signals.read(d, at, table)
            self.assertEqual([signals.text(d, k, p, table) for k, p in found], ["Camera shake 3 10", "Camera (0x%x)" % d.s32(found[1][1])])
            for _ in range(2):
                found, at = signals.read(d, at, table)
                self.assertEqual(found, [])
            self.assertEqual(at, end)
            self.assertEqual(len(table.names), len(table.lengths))

    def test_a_list_that_cannot_be_read(self):
        def read(*words):
            d = drm.Drm(bytes(2048) + struct.pack("<%di" % len(words), *words) + bytes(64))
            return signals.read(d, 0, signals.JULY)
        self.assertEqual(read(1, 0, 0, 7, 15), ([(0, 12)], 20))
        self.assertEqual(read(9, 0, 0, 7, 15), ([(0, 12)], 20))             # an end before the count
        self.assertEqual(read(1, 0, -0x80000000, 7, 15), ([(0, 12)], 20))   # the game's own mark
        self.assertEqual(read(2, 0, 27, 7, 0, 7, 15), ([(27, 12), (0, 20)], 28))    # only the E3 demo has it
        self.assertEqual(signals.JULY.names[26:], ("Set camera distance", signals.FEBRUARY.names[7]))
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
        for build in rooms.BUILDS:
            times = 600 if build == "july" else 300
            with self.subTest(build):
                self.assertGreater(self.damage(rooms.drm(build=build, sound=build in ("may", "july")), times), times // 6)
        # each reader has met a damaged room, and the rest of that room was still there
        self.assertLessEqual({"path", "event", "sounds", "plan markers", "effects", "camera keys", "trigger lists", "face", "lights", "music"}, self.met)

    def test_any_damage_is_a_character_error_or_a_character(self):
        bad, broken = 0, 0
        for data in self.damaged(rooms.character(), 900):
            crm = rooms.crm()[:len(data) % 5000]
            try:
                characters._is_character(drm.Drm(data))
            except elements.BROKEN:             # find() leaves it out
                broken += 1
            try:
                m = characters.from_files("walker", "tests", data, 0, atlas.from_memory(characters.block(crm), crm))
                portrait.draw(m.rest()[0], m, 16)
            except characters.CharacterError:
                bad += 1
        self.assertGreater(min(bad, broken), 100)

    met = set()

    def damaged(self, good, times):
        rng = random.Random(2)
        for n in range(times):
            data = bytearray(good)
            if n % 3 == 0:
                del data[rng.randrange(len(data)):]
            else:
                for _ in range(rng.randint(1, 3)):
                    # anywhere, in the data, or in the Level, which has the counts of all lists
                    first, last = rng.choice(((0, len(data) - 4), (2048, len(data) - 4), (2048, 2048 + 0x100)))
                    struct.pack_into("<I", data, rng.randrange(first, last) & ~3,
                                     rng.choice((0, 1, 0x7FFFFFFF, 0xFFFFFFFF, rng.getrandbits(32), rng.randrange(4000))))
            yield bytes(data)

    def damage(self, good, times):
        bad = 0
        for data in self.damaged(good, times):
            try:
                room = scene.from_files("test1", "tests", data, rooms.crm())
            except scene.RoomError:
                bad += 1
                continue
            for p in room.problems:
                head = p.split(":")[0]
                self.met.add("path" if ": its path " in p else head.split()[0] if head.startswith(("event ", "face ")) else head)
        return bad

    def test_damage_of_a_room_with_walls(self):
        room = rooms.marked((rooms.WALL, rooms.CLIMB), (rooms.BARS, rooms.GATE, 6, (0, 50, 0)))
        self.assertGreater(self.damage(rooms.drm(**room), 600), 100)
        level, data = read(**room).level, bytearray(rooms.drm(**room))
        struct.pack_into("<H", data, level.drm.header_size + level.terrain.ptrs["faceList"] + 12 * len(rooms.FACES), 5000)
        room = scene.from_files("test1", "tests", bytes(data), rooms.crm())     # a corner that is not there
        self.assertEqual([e.props["Marked faces"] for e in room.elements if e.kind in walls.MARKS], [1, 2])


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

    def character(self, where, name, crm=True, **kw):
        folder = (*where.split("/"), "kain2", "object", name)
        self.file(*folder, name + ".drm", data=rooms.character(**kw))
        if crm:
            self.file(*folder, name + ".crm", data=rooms.crm())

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

    def test_uncut_is_the_disc_with_the_games_own_rooms(self):
        g = self.game
        g.add("uncut", "test1", door=9)
        g.add("uncut", "test9")
        g.file("uncut", "index.txt")
        self.assertEqual(sources.builds(g.path), [])                        # its other rooms are the disc's
        g.file("disc", "game.bin", data=image({"test1": rooms.drm("test1"), "test7": rooms.drm("test7")}))
        g.add("lost", "test3")
        g.file("lost", "index.txt")
        self.assertEqual(sources.places(g.path)[1], ("uncut", os.path.join(g.path, "uncut")))
        self.assertEqual(sources.builds(g.path), ["retail", "uncut", "lost"])
        retail, uncut = self.open("retail"), self.open("uncut")
        self.assertEqual(uncut.units(), ["test1", "test7", "test9"])
        self.assertEqual(scene.load_room(uncut, "test1").portals[0].MSignalID, 9)
        self.assertEqual(uncut.digest("test7"), retail.digest("test7"))
        self.assertNotEqual(uncut.digest("test1"), retail.digest("test1"))
        self.assertIsNone(uncut.digest("test3"))
        self.assertEqual(uncut.unit_name(disc.hash_unit("test9")), "test9")
        os.rename(os.path.join(g.path, "uncut", "index.txt"), os.path.join(g.path, "uncut", "index.old"))
        self.assertEqual(sources.builds(g.path), ["retail", "lost"])        # a start of the game broke off

    def test_the_name_of_a_room_from_its_number(self):
        self.game.file("disc", "game.bin", data=image({"test7": rooms.drm("test7")}))
        self.game.add("lost", "test1")
        self.game.file("lost", "index.txt")
        build = self.open("lost")
        self.assertEqual(build.unit_name(disc.hash_unit("test1")), "test1")
        self.assertEqual(build.unit_name(rooms.UNIT), "test7")              # what the folders lack is the disc's
        self.assertIsNone(build.unit_name(5))

    def test_the_prototypes_discs(self):
        flat = {disc.level_path("test1"): rooms.drm("test1", build="february"), disc.level_path("test2"): rooms.drm("other2"),
                disc.level_path("test1")[:-3] + "crm": rooms.crm(), "\\kain2\\nothing.drm": b""}
        self.game.file("proto", "one", "game.img", data=flat_image(flat))
        self.game.file("proto", "two", "game.bin", data=image({"test3": rooms.drm("test3", build="april")}, (1999, 4, 14)))
        self.game.file("proto", "three", "game.bin", data=image({"test4": rooms.drm("test4")}))
        self.game.file("proto", "nine", "game.img", data=flat_image({disc.level_path("test8"): rooms.drm("test8", build="february 16")}, (1999, 2, 16)))
        self.game.file("proto", "ten", "game.img", data=image({"test9": rooms.drm("test9", build="may")}, (1999, 5, 12)))
        unknown = bytearray(rooms.drm("test5"))
        struct.pack_into("<I", unknown, 2048 + layouts.VERSION, 0x3C204130)
        self.game.file("proto", "four", "game.bin", data=image({"test5": bytes(unknown)}))
        self.game.file("proto", "five", "game.bin", data=b"no disc")
        self.game.file("proto", "six", "readme.txt")
        self.game.file("proto", "seven", "game.bin", data=image({"test4": rooms.drm("test4")}, (1900, 0, 0)))
        self.game.file("proto", "eight", "game.bin", data=image({"test4": rooms.drm("test4")}, (1980, 1, 1)))      # an unset clock
        self.assertEqual(sources.builds(self.game.path), ["1999-02-04", "1999-02-16", "1999-04-14", "1999-05-12", "1999-07-14"])
        self.assertEqual(sources.unsupported(self.game.path), ["eight", "five", "four", "seven"])       # seven has no date
        for name, unit in (("1999-02-04", "test1"), ("1999-02-16", "test8"), ("1999-04-14", "test3"), ("1999-05-12", "test9"), ("1999-07-14", "test4")):
            self.assertEqual(self.open(name).units(), [unit])
        room = scene.load_room(self.open("1999-02-04"), "test1")
        self.assertEqual((things(room), room.problems), (things(read()), []))
        with self.assertRaises(sources.BuildError):
            self.open("1999-02-04").read_unit("test3")
        self.assertEqual(self.open("1999-02-04").unit_name(rooms.UNIT), "test1")        # there the level has the number, not a hash
        self.assertIsNone(self.open("1999-02-04").unit_name(5))

    def test_the_date_of_a_prototype(self):
        g, none, want = self.game, (1900, 0, 0), []
        for date, place, day in (
                ("1999-02-16", "loose.bin", (1999, 2, 16)),                                 # it has no folder
                ("1999-05-12", "x/KAIN2 May 12, 1999.img", none),                           # no date and no folder's name: the image's
                ("1999-06-12", "1999-06-01/game (Beta 1999-06-21).img", (1999, 6, 12)),     # the disc says it better than both names
                ("1999-06-18", "1999-06-18/1999-06-16.bin", none),                          # it has none: then the folder's name
                ("1999-07-08", "Legacy of Kain - Soul Reaver (Jul 8, 1999 prototype)/game.bin", none),
                (None, "Mayor 12, 199/game.img", none)):                                    # that is no date
            g.file("proto", *place.split("/"), data=image({"test1": rooms.drm("test1")}, day))
            if date:
                want.append((date, os.path.join(g.path, "proto", *place.split("/"))))
        self.assertEqual(sources.unsupported(g.path), ["Mayor 12, 199"])
        self.assertEqual(sources.prototypes(g.path), want)
        g.file("disc", "game.bin", data=image({"test1": rooms.drm("test1")}))
        g.add("lost", "test3")
        g.file("lost", "index.txt")
        places = want + [("retail", os.path.join(g.path, "disc", "game.bin")), ("lost", os.path.join(g.path, "lost"))]
        self.assertEqual(sources.places(g.path), places)
        self.assertEqual(sources.builds(g.path), [name for name, _ in places])

    def test_a_disc_and_the_maps_that_the_launcher_made_of_it(self):
        g = self.game
        g.file("proto", "Beta 1999-06-21", "game.bin", data=image({"test1": rooms.drm("test1", door=6)}, (1999, 6, 18)))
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
        ways = areas.groups(["conecta201", "gasrm201", "hall201", "hub201"])        # named by where they lead, and the E3 demo's own
        self.assertEqual([name for name, _ in ways], ["E3 Hub", "Sunlight Glyph", "Tomb of the Seven"])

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


class E3(unittest.TestCase):
    """The levels and objects of the demo: loose files beside the Remaster's archive, with numbers that are no hashes."""

    @classmethod
    def setUpClass(self):
        folder = tempfile.TemporaryDirectory()
        self.addClassCleanup(folder.cleanup)
        self.game, self.steam = Game(os.path.join(folder.name, "game")), Game(os.path.join(folder.name, "common"))
        files = {disc.level_path(u): rooms.drm(u, door=3) for u in ("test1", "test2")}
        files.update((characters.path(n), rooms.character(clips=4)) for n in ("hero", "other"))
        self.steam.file("1", "BIGFILE.DAT", data=flat_file(files, 16, archives.july_hash))
        for name in rooms.PAGES:
            self.steam.file("1", name, data=rooms.pages(name))

        def e3(*parts, data=b""):
            self.steam.file("1", *parts, data=data)
        e3("AREA_E3", "TEST", "BIN", "TEST1.PCM", data=rooms.drm("test1", door=7, number=-5, objects=("hero", "other", "gone")))
        e3("AREA_E3", "TEST", "BIN", "TEST30.PCM", data=rooms.drm("test30", door=8, number=-6))
        e3("OBJECT_E3", "HERO", "HERO.PCM", data=rooms.character(clips=6))
        e3("OBJECT_E3", "HERO", "NOTES.PCM")
        self.e3, self.remaster = (sources.open_build(n, self.game.path, self.steam.path) for n in ("e3", "remaster"))
        self.addClassCleanup(self.e3.close)
        self.addClassCleanup(self.remaster.close)

    def test_it_is_the_oldest_build(self):
        self.assertEqual(sources.builds(self.game.path, self.steam.path), ["e3", "remaster"])
        with tempfile.TemporaryDirectory() as folder:
            game = Game(folder)
            game.file("disc", "game.bin", data=image({"test1": rooms.drm("test1")}))
            game.file("proto", "1999-02-04", "areas", "index.txt")
            self.assertEqual(sources.builds(game.path, self.steam.path), ["e3", "1999-02-04", "retail", "remaster"])

    def test_its_levels_are_its_own_only(self):
        self.assertEqual(self.e3.units(), ["test1", "test30"])
        self.assertEqual([scene.load_room(self.e3, u).portals[0].MSignalID for u in self.e3.units()], [7, 8])
        self.assertEqual(self.remaster.units(), ["test1", "test2"])
        self.assertEqual(scene.load_room(self.remaster, "test1").portals[0].MSignalID, 3)
        self.assertIsNone(self.e3.digest("test2"))              # it would read the archive's
        self.assertIsNone(self.remaster.digest("test30"))
        self.assertNotEqual(self.e3.digest("test1"), self.remaster.digest("test1"))

    def test_a_level_has_its_own_number(self):
        self.assertEqual([self.e3.unit_name(n) for n in (-5, -6)], ["test1", "test30"])
        self.assertIsNone(self.e3.unit_name(disc.hash_unit("test30")))

    def test_objects_come_from_the_demo_first(self):
        found = {c.name: (c.clips, c.rooms) for c in characters.find(self.e3) if c}
        self.assertEqual(found, {"hero": (6, ("test1",)), "other": (4, ("test1",))})
        self.assertEqual(self.remaster.read(characters.path("hero")), rooms.character(clips=4))


def shifted(corners, x=0, y=0, z=0):
    return [(a + x, b + y, c + z) for a, b, c in corners]


def upright(width, height, turn=0):
    """A wall of some size, turned about the vertical axis (degrees)."""
    x, y = width * np.cos(np.radians(turn)), width * np.sin(np.radians(turn))
    return [(round(a * x), round(a * y), b) for a, b in ((0, 0), (1, 0), (1, height), (0, height))]


def leaning(degrees, width=1000, height=1000):
    """A wall that leans back so far from upright. Below 0: over a person in front of it."""
    y, z = height * np.sin(np.radians(degrees)), height * np.cos(np.radians(degrees))
    return [(0, 0, 0), (width, 0, 0), (width, round(y), round(z)), (0, round(y), round(z))]


class Walls(unittest.TestCase):
    """Climbable walls and spectral gates."""

    FLOOR = [(200, -300, 0), (600, -300, 0), (600, 0, 0), (200, 0, 0)]      # in front of rooms.WALL
    C, G = rooms.CLIMB, rooms.GATE

    def found(self, *marks, **kw):
        return [e for e in read(**rooms.marked(*marks, **kw)).elements if e.kind in walls.MARKS]

    def test_a_wall_and_a_gate(self):
        wall, gate = self.found((rooms.WALL, self.C | 0x2000), (rooms.BARS, self.G))
        self.assertEqual((wall.kind, wall.key, wall.label, wall.realm, wall.weak),
                         ("climb", "climb:10", "Climbable wall, 400 x 700", "material", ()))
        self.assertEqual((gate.kind, gate.key, gate.label, gate.realm, gate.weak),
                         ("gate", "gate:12", "Spectral gate, 300 x 300", "spectral", ()))
        self.assertEqual((wall.place, wall.spectral_place, wall.spectral_shape), ((400, 0, 350), None, None))
        a, b, c, d = rooms.WALL
        self.assertEqual(wall.shape, [(a, b, c), (a, c, d)])
        self.assertEqual(wall.props, {"Ability": "Wall climbing (Zephon)", "Realm": "Material only", "Size": (400, 700),
                                      "Marked faces": 2, "Texture flag": "0x200"})
        self.assertEqual((gate.props["Realm"], gate.props["Texture flag"]), ("Spectral only", "0x1000"))
        both = self.found((rooms.WALL, self.C | self.G))                    # one face can have the two flags
        self.assertEqual([e.key for e in both], ["climb:10", "gate:10"])

    def test_faces_that_do_not_count(self):
        self.assertEqual(self.found((rooms.WALL, 0xEDFF)), [])              # all other flags
        # the doorway's faces have the offset 0 too, but to their signals: faces 0 and 5 are left
        room = read(textures=[(*rooms.TEXTURES[0][:8], self.C)] + rooms.TEXTURES[1:])
        self.assertEqual([(e.key, e.props["Marked faces"]) for e in room.elements if e.kind == "climb"],
                         [("climb:0", 1), ("climb:5", 1)])

    def test_faces_that_touch(self):
        def names(*others):
            return [e.label for e in self.found(*[(corners, self.C) for corners in (rooms.WALL, *others)])]
        beside = shifted(rooms.WALL, x=400)
        self.assertEqual(names(beside), ["Climbable wall, 800 x 700"])
        self.assertEqual(names(shifted(beside, x=1, y=-1, z=1)), ["Climbable wall, 801 x 701"])
        self.assertEqual(names(shifted(beside, x=2)), ["Climbable wall, 400 x 700"] * 2)
        self.assertEqual(names(shifted(beside, z=700)), ["Climbable wall, 800 x 1400"])         # one common corner is enough
        self.assertEqual(names(shifted(beside, x=400), beside), ["Climbable wall, 1200 x 700"])     # the last one joins them
        self.assertEqual(len(self.found((rooms.WALL, self.C), (beside, self.G))), 2)

    def test_a_moving_group_is_its_own(self):
        away = (0, 0, 900)
        still, moves = self.found((rooms.WALL, self.C), (shifted(rooms.WALL, x=400, z=-900), self.C, 6, away))
        self.assertEqual([e.props["Size"] for e in (still, moves)], [(400, 700)] * 2)
        self.assertEqual((moves.place, moves.shape[0][0]), ((800, 0, 350), (600, 0, 0)))        # where the group is
        self.assertEqual((moves.links, still.links), (["climb:10", "group:6"], ["climb:12"]))

    def test_a_floor_below_a_wall(self):
        wall, floor, gate, sill = self.found((rooms.WALL, self.C), (self.FLOOR, self.C), (rooms.BARS, self.G),
                                             (shifted(self.FLOOR, y=900), self.G))
        self.assertEqual((floor.label, floor.weak), ("Marked floor, 400 x 300", ("It is a floor", "He cannot jump at it")))
        self.assertEqual([e.links for e in (wall, floor, gate, sill)], [["climb:12"], ["climb:10"], ["gate:16"], ["gate:14"]])
        self.assertEqual([e.links for e in self.found((rooms.WALL, self.C), (shifted(self.FLOOR, y=-9), self.C))], [[], []])

    def test_of_no_use(self):
        steep, low, narrow = ("Not steep enough", "Under 60 degrees"), ("Too low", "He needs 544"), ("Too narrow", "He needs 256")
        edge, slanted = ("Only an edge", "It has no surface"), ("Not upright", "He cannot face it")
        for corners, flag, name, weak in (
                (upright(256, 544), self.C, "Climbable wall, 256 x 544", ()),
                (upright(256, 544, 90), self.C, "Climbable wall, 256 x 544", ()),
                (upright(320, 600, 37), self.C, "Climbable wall", ()),
                (upright(255, 544), self.C, "Marked strip, 255 x 544", narrow),
                (upright(256, 543), self.C, "Marked strip, 256 x 543", low),
                (leaning(29, width=250), self.C, "Marked strip, 250 x 875", narrow),      # not from corner to corner
                (upright(1000, 15), self.C, "Marked edge, 1000 x 15", edge),
                (upright(1000, 16), self.C, "Marked strip, 1000 x 16", low),
                (upright(15, 1000), self.G, "Marked edge, 15 x 1000", edge),
                (upright(16, 16), self.G, "Spectral gate, 16 x 16", ()),
                (leaning(29.5), self.C, "Climbable wall, 1000 x 870", ()),
                (leaning(30.5), self.C, "Marked slope, 1000 x 862", steep),
                (leaning(-29.5), self.C, "Climbable wall, 1000 x 870", ()),
                (leaning(-30.5), self.C, "Marked underside, 1000 x 862", ("It is an underside", "He cannot jump at it")),
                (leaning(60), self.C, "Marked slope, 1000 x 866", steep),
                (leaning(70), self.C, "Marked floor, 1000 x 940", ("It is a floor", "He cannot jump at it")),
                (leaning(22), self.G, "Spectral gate, 1000 x 927", ()),
                (leaning(23), self.G, "Marked slope, 1000 x 921", slanted),
                (leaning(-23), self.G, "Marked underside, 1000 x 921", slanted),
                (leaning(90), self.G, "Marked floor, 1000 x 1000", slanted)):
            with self.subTest(name):
                e, = self.found((corners, flag))
                self.assertEqual((e.label[:len(name)], e.weak, e.props.get("Of no use", ())), (name, weak, weak))

    def test_the_realm_that_counts(self):
        # the first corner of both stands elsewhere in the spectral realm: that makes only the gate wider
        wall, gate = self.found((rooms.WALL, self.C), (rooms.BARS, self.G), morph={0: [(-300, 0, 0)], 1: [(-100, 0, 0)]})
        self.assertEqual((wall.label, gate.label), ("Climbable wall, 400 x 700", "Spectral gate, 400 x 300"))
        self.assertEqual((wall.place, wall.spectral_place), ((400, 0, 350), (250, 0, 350)))
        self.assertEqual([wall.shape_in(r)[0][0] for r in ("both", *scene.REALMS)], [(200, 0, 0), (200, 0, 0), (-100, 0, 0)])
        self.assertEqual([gate.shape_in(r)[0][0][0] for r in scene.REALMS], [200, 100])
        self.assertEqual([gate.place_in(r)[0] for r in ("both", *scene.REALMS)], [350, 350, 300])
        # two gates that touch only there
        apart = (rooms.BARS, self.G), (shifted(rooms.BARS, x=350), self.G)
        together = {1: [(-50, 0, 0), (0, 0, 0), (0, 0, 0), (-50, 0, 0)]}
        self.assertEqual((len(self.found(*apart)), len(self.found(*apart, morph=together))), (2, 1))

    def edges(self, e):
        corners = [c for three in e.shape for c in three]
        return sorted(tuple(sorted((corners[a], corners[b]))) for a, b in e.outline)

    def around(self, corners):
        return sorted(tuple(sorted(pair)) for pair in zip(corners, corners[1:] + corners[:1]))

    def test_the_frame(self):
        e, = self.found((rooms.WALL, self.C))
        self.assertEqual(self.edges(e), self.around(rooms.WALL))                    # not the edge in the middle
        side = [(600, 0, 0), (600, 400, 0), (600, 400, 700), (600, 0, 700)]         # around a corner of the room
        e, = self.found((rooms.WALL, self.C), (side, self.C))
        self.assertEqual(self.edges(e), sorted(set(self.around(rooms.WALL)) ^ set(self.around(side))))
        back = [rooms.BARS[i] for i in (1, 0, 3, 2)]
        e, = self.found((rooms.BARS, self.G), (back, self.G))                       # a frame for each side
        self.assertEqual(self.edges(e), sorted(2 * self.around(rooms.BARS)))
        e, = self.found((rooms.WALL, self.C), (rooms.WALL, self.C))                 # the same faces twice
        self.assertTrue(set(self.edges(e)) >= set(self.around(rooms.WALL)))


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
        fires = ["Fires: none to Game value 60, Sound effect, Shards 60 60 60, Hide object 60"]
        self.assertEqual(self.changes(a, b), [("changed", "portal:3", fires)])

    def test_a_room_that_was_moved(self):
        a, b = read(build="february"), read(move=(-40, 7, 300), build="february")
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
        self.assertEqual(self.changes(read(events=()), read(events=(), to="test5,4")), [("added", "portal:3", []), ("removed", "portal:3", [])])

    def test_scripts(self):
        (number, things, actions), other = rooms.EVENTS
        timer = [(actions[0][0], actions[0][1].replace("911", "60"))] + actions[1:]
        self.assertEqual(self.changes(read(), read(events=[(number, things, timer), other])),
                         [("changed", "event:1", ["- GAME.TIMER(911)", "+ GAME.TIMER(60)"])])
        more = (7, [], [(None, "8 5 GAME .4 5 9")])
        self.assertEqual(self.changes(read(), read(events=[*rooms.EVENTS, more])), [("added", "event:7", [])])
        self.assertEqual(self.changes(read(events=[more]), read(events=[(9, *more[1:])])),        # another number, the same script
                         [("changed", "event:9", ["- event 7", "+ event 9"])])
        self.assertEqual(self.changes(read(events=[more]), read(events=[(9, [], [])])), [("added", "event:9", []), ("removed", "event:7", [])])

    def test_ids_of_things_that_have_no_name(self):
        (number, things, actions), other = rooms.EVENTS
        text = [(None, "8 5 @10 @12 5 9")]
        renumbered = [(k, v + 5 if k == "object" and v in (900, 4000) else v, unit) for k, v, unit in things]
        self.assertEqual(self.changes(read(events=[(1, things, text)]), read(events=[(1, renumbered, text)])), [])
        a, b = (read(events=[(1, [("object", 4584, rooms.UNIT)], [(None, "8 5 @0 .13 5 9")])], sound=True) for _ in range(2))
        for e in b.elements:                    # the same sound, with this build's number
            e.label, e.script = e.label.replace("4584", "4581"), e.script.replace("4584", "4581")
        self.assertEqual(self.changes(a, b), [])

    def test_paths(self):
        path = rooms.PATHS[80]

        def against(keys, **kw):
            return self.changes(read(events=()), read(events=(), paths={**rooms.PATHS, 80: keys}, **kw))
        self.assertEqual(against(path), [])
        self.assertEqual(against(path, move=(5, 0, 9)), [])
        self.assertEqual(against([path[0], (30, (61, 21, 90)), path[2]]), [])                     # rounding
        self.assertEqual(against([path[0], (30, (70, 20, 90)), path[2]]), [("changed", "campath:80", ["1 of 3 places of the path moved"])])
        self.assertEqual(against(path[:2]), [("changed", "campath:80", ["Path keys: 3 to 2", "Path frames: 75 to 30"])])
        away = [(f, (x + 40, y, z)) for f, (x, y, z) in path]
        intros = [(*i[:3], (50, 20, 90), *i[4:]) if i[2] == 80 else i for i in rooms.INTROS]
        self.assertEqual(against(away, intros=intros), [("moved", "campath:80", ["by 40 0 0"])])

    def test_a_group_of_another_size(self):
        lower = [(*v[:2], 60) if i == 4 else v for i, v in enumerate(rooms.VERTICES)]
        found = [c for c in self.changes(read(events=()), read(events=(), vertices=lower)) if c[1] == "group:5"]
        self.assertEqual(found, [("moved", "group:5", ["by 0 0 -10"]), ("changed", "group:5", ["Size: 100 50 80 to 100 50 60"])])

    def test_walls(self):
        def against(old, new, **kw):
            a, b = (read(events=(), **rooms.marked(*[(w, rooms.CLIMB) for w in side]), **more)
                    for side, more in ((old, {}), (new, kw)))
            return [c for c in self.changes(a, b) if c[1].split(":")[0] in walls.MARKS]
        wall, thin = rooms.WALL, upright(1, 700)
        self.assertEqual(against([wall], [wall], move=(30, 0, 7)), [])
        self.assertEqual(against([wall, shifted(wall, x=5000)], [wall]), [("removed", "climb:12", [])])
        self.assertEqual(against([wall], [wall, shifted(wall, x=5000)]), [("added", "climb:12", [])])
        for x in (400, 5000):                                           # side by side is not the same place
            self.assertEqual(against([wall], [shifted(wall, x=x)]), [("added", "climb:10", []), ("removed", "climb:10", [])])
        for kw in ({}, dict(move=(500, 5, 5))):
            self.assertEqual(against([wall], [shifted(wall, x=300, z=10)], **kw), [("moved", "climb:10", ["by 300 0 10"])])
        self.assertEqual(against([wall], [shifted(wall, x=300, y=1)]), [("moved", "climb:10", ["by 300 1 0"])])
        for one in (wall, thin):                                        # rounding
            self.assertEqual(against([one], [shifted(one, y=1)]), [])
        taller = lambda z: [*wall[:2], (600, 0, z), (200, 0, z)]        # noqa: E731
        self.assertEqual(against([wall], [taller(900)]), [("moved", "climb:10", ["by 0 0 100"]),
                                                          ("changed", "climb:10", ["Size: 400 700 to 400 900"])])
        self.assertEqual(against([wall], [taller(701)]), [])
        self.assertEqual(against([wall], [taller(500)])[1][2],
                         ["Of no use: none to Too low, He needs 544", "Size: 400 700 to 400 500"])
        self.assertEqual(against([wall], [[*wall[:2], (600, 0, 350), *wall[2:]]]), [])      # cut into more faces

    def test_gates_are_compared_in_the_spectral_realm(self):
        a, b, c = (read(events=(), **rooms.marked((rooms.BARS, rooms.GATE), morph={0: [(x, 0, 0)] * 4})) for x in (0, 50, 2000))
        still = np.zeros(3, int)
        found = lambda x, y: [(c.kind, c.what) for c in compare.elements(x, y, still)]      # noqa: E731
        self.assertEqual(found(a, b), [("moved", ["by 50 0 0"])])
        self.assertEqual(found(a, c), [("added", []), ("removed", [])])
        self.assertEqual((compare.twin(a, b, still, "gate:10"), compare.twin(a, c, still, "gate:10")), ("gate:10", ""))

    def test_things_without_a_number(self):
        a, b = ([elements.Element("camkey", "camkey:%d" % i, "", 0, "", None, place=(x, 0, 0)) for i, x in enumerate(places)]
                for places in ((0, 500), (490, 10)))
        self.assertEqual([(x.key, y.key) for x, y in compare._pairs(a, b, (0, 0, 0))[0]], [("camkey:0", "camkey:1"), ("camkey:1", "camkey:0")])

    def test_the_order_is_by_number(self):
        found = self.changes(read(events=[]), read(events=[(10, [], []), (2, [], [])]))
        self.assertEqual([key for _, key, _ in found], ["event:2", "event:10"])

    def test_moments(self):
        used = [(1, [("trigger", -2, rooms.UNIT)], [])]
        self.assertEqual(self.changes(read(events=used), read(events=[(1, [], [])])), [("removed", "trigger:-2", [])])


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


class Pictures(unittest.TestCase):
    def rows(self, data):
        """(width, height, the kind of its colours, its bytes) of a .png without filters. Also checks each part's sum."""
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        at, parts = 8, {}
        while at < len(data):
            size, kind = struct.unpack_from(">I4s", data, at)
            body = data[at + 8:at + 8 + size]
            self.assertEqual(struct.unpack_from(">I", data, at + 8 + size)[0], zlib.crc32(kind + body))
            parts[kind] = parts.get(kind, b"") + body
            at += 12 + size
        self.assertEqual(list(parts), [b"IHDR", b"IDAT", b"IEND"])
        w, h, depth, colours, *rest = struct.unpack(">IIBBBBB", parts[b"IHDR"])
        self.assertEqual((depth, rest), (8, [0, 0, 0]))
        return w, h, colours, zlib.decompress(parts[b"IDAT"])

    def test_in_memory(self):
        a = np.arange(2 * 3 * 4, dtype="u1").reshape(2, 3, 4)
        self.assertEqual(self.rows(picture.png(a)), (3, 2, 6, b"\0" + bytes(range(12)) + b"\0" + bytes(range(12, 24))))

    def test_a_file_in_bands(self):
        a = np.arange(5 * 2 * 3, dtype="u1").reshape(5, 2, 3)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.png")
            picture.write_png(path, 2, 5, iter([a[:2], a[2:]]))
            with open(path, "rb") as f:
                self.assertEqual(self.rows(f.read()), (2, 5, 2, b"".join(b"\0" + r.tobytes() for r in a)))
            self.assertRaises(ValueError, picture.write_png, path, 2, 5, [a[:2]])
            self.assertRaises(ValueError, picture.write_png, path, 3, 5, [a])

    def test_a_room_without_its_elements(self):
        whole, bare = read(), scene.from_files("test1", "tests", rooms.drm(), rooms.crm(), elements=False)
        self.assertEqual((bare.elements, bare.portals), ([], whole.portals))
        self.assertTrue((bare.uv() == whole.uv()).all() and (bare.positions["spectral"] == whole.positions["spectral"]).all())


class Joined(unittest.TestCase):
    """joined.py: rooms as one mesh with one picture."""

    PLACES = {"test1": (0, 0, 0), "test2": (500, -20, 6), "test3": (-900, 70000, 1)}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.game = Game(folder.name)
        for unit in self.PLACES:
            self.game.add("lost", unit, door=6)
            self.game.file("lost", "kain2", "area", "test", "bin", unit + ".crm", data=rooms.crm())
        self.game.file("lost", "index.txt")
        self.build = sources.open_build("lost", folder.name)

    def corners(self, points, faces, uv, colours, image):
        """Place, light and texel of the three corners of each face."""
        h, w = image.shape[:2]
        at = (uv.reshape(-1, 3, 2) * (w, h)).astype(int)
        texels = image[h - 1 - at[..., 1], at[..., 0]]
        return np.concatenate([points[faces], colours[faces], texels], 2).astype(int).tolist()

    def test_a_part_looks_like_its_rooms(self):
        for realm in scene.REALMS:
            found = [(scene.load_room(self.build, u, elements=False), np.array(p)) for u, p in self.PLACES.items()]
            points, faces, uv, colours, room, image = joined.join(found, realm)
            want = []
            for i, (r, place) in enumerate(found):
                want += self.corners(r.positions[realm] + place, r.faces[r.drawn], r.uv(), r.colours[realm], r.atlas.image)
                self.assertEqual(int((room == i).sum()), int(r.drawn.sum()))
            self.assertEqual(self.corners(points, faces, uv, colours, image), want)
            self.assertEqual(room.tolist(), sorted(room.tolist()))

    def test_a_room_without_textures_or_without_faces(self):
        here = np.zeros(3, int)
        plain, other = scene.from_files("test1", "tests", rooms.drm()), scene.load_room(self.build, "test2")
        points, faces, uv, colours, room, image = joined.join([(plain, here), (other, here)], "material")
        texels = np.array(self.corners(points, faces, uv, colours, image))[room == 0][..., 6:]
        self.assertEqual(np.unique(texels).tolist(), [255])
        plain.texture[:] = -1
        self.assertEqual(set(joined.join([(plain, here), (other, here)], "material")[4].tolist()), {1})
        _, faces, uv, *_ = joined.join([(plain, here)], "material")
        self.assertEqual((faces.shape, uv.shape), ((0, 3), (0, 2)))

    def jobs(self, *jobs):
        return [[(u, self.PLACES[u]) for u in units] for units in jobs]

    def test_a_part_ends_when_its_picture_is_large(self):
        def parts(*jobs, **kw):
            found = list(joined.read(self.build, self.jobs(*jobs), "material", **kw))
            return [p and (p.job, p.units) for p in found]
        self.assertEqual(parts(["test1", "test2"], ["test3"]), [None, (0, ["test1", "test2"]), (1, ["test3"])])
        texels = scene.load_room(self.build, "test1").atlas.image.size // 4
        three = ["test1", "test2", "test3"]
        self.assertEqual(parts(three, most=texels), [None, (0, three[:2]), (0, three[2:])])
        self.assertEqual(parts(three, most=texels - 1), [(0, [u]) for u in three])
        self.assertEqual(parts(three + three[:1], most=texels), [None, (0, three[:2]), None, (0, ["test3", "test1"])])

    def test_a_room_that_cannot_be_read_is_not_in_the_part(self):
        self.game.file("lost", "kain2", "area", "test", "bin", "test2.drm", data=b"broken")
        for units, there in ((["test1", "test2", "test3"], ["test1", "test3"]), (["test1", "test2"], ["test1"]), (["test2"], [])):
            part, = [p for p in joined.read(self.build, self.jobs(units), "material") if p]
            self.assertEqual((part.units, list(part.lost)), (there, ["test2"]))
            self.assertIn("test2", part.lost["test2"])

    def helper(self, *jobs, python=sys.executable, build="lost"):
        helper = joined.Helper(python, build, self.game.path, "", self.jobs(*jobs), "spectral")
        self.addCleanup(helper.close)
        return helper

    def parts(self, helper):
        end = time.monotonic() + 60
        for part in helper:
            self.assertLess(time.monotonic(), end)
            if part:
                yield part
            else:
                time.sleep(0.005)

    def test_the_helper_makes_the_same_parts(self):
        jobs = ["test1", "test2"], ["test3"]
        got = list(self.parts(self.helper(*jobs)))
        want = [p for p in joined.read(self.build, self.jobs(*jobs), "spectral") if p]
        self.assertEqual(len(got), 2)
        for a, b in zip(got, want):
            self.assertEqual((a.job, a.units, a.lost, a.size), (b.job, b.units, b.lost, b.size))
            for name in ("points", "faces", "uv", "colours", "room"):
                self.assertEqual(getattr(a, name).tolist(), getattr(b, name).tolist(), name)
            self.assertEqual((a.image, a.png), (None, picture.png(b.image)))

    def test_a_helper_that_ends_too_early(self):
        helper = self.helper(["test1"])
        helper.process.kill()
        with self.assertRaises(joined.HelperError):
            list(self.parts(helper))
        self.assertRaises(OSError, self.helper, ["test1"], python=os.path.join(self.game.path, "nothing"))

    def test_the_helper_ends_with_us(self):
        many = [["test1", "test2", "test3"]] * 400
        helper = self.helper(*many)
        next(self.parts(helper))
        self.assertIsNone(helper.process.poll())
        helper.close()
        self.assertIsNotNone(helper.process.returncode)
        helper = self.helper(*many)                     # nobody ends this one: only its pipe closes, as after a crash
        next(self.parts(helper))
        self.assertIsNone(helper.process.poll())
        helper.process.stdin.close()
        self.assertEqual(helper.process.wait(30), 1)


class World(unittest.TestCase):
    """Rooms by their doorways alone. `rooms.drm` gives each room its corners from (0, 0, 0) to (1000, 1000, 580) or so."""

    def read(self, **units):
        """{unit: Doors} of rooms: name -> [(door, to, at)]."""
        return {u: world.from_file(u, rooms.drm(u, record=False, more=doors)) for u, doors in units.items()}

    def test_the_same_doorways_as_the_whole_room(self):
        for build in rooms.BUILDS:
            data = rooms.drm(build=build, more=[(5, "test3,1", (0, 900, 0))], move=(7, -8, 9))
            whole = scene.from_files("test1", build, data, rooms.crm())
            doors = world.from_file("test1", data)
            self.assertEqual(doors.portals, whole.portals, build)
            all_of_them = np.array([(v.x, v.y, v.z) for v in whole.level.terrain.vertices])
            self.assertEqual((doors.low.tolist(), doors.high.tolist()), (all_of_them.min(0).tolist(), all_of_them.max(0).tolist()))

    def test_a_room_that_cannot_be_read(self):
        data = bytearray(rooms.drm())
        body = drm.Drm(bytes(data)).header_size
        terrain = body + struct.unpack_from("<I", data, body)[0]
        struct.pack_into("<i", data, terrain + world.COUNT, -1)
        for bad in (bytes(data), bytes(data[:3000]), b"", b"\xff" * 5000):
            self.assertRaises(scene.RoomError, world.from_file, "test1", bad)

    def test_a_room_that_is_only_a_doorway(self):
        data = bytearray(rooms.drm())
        d = drm.Drm(bytes(data))
        record = d.header_size + d.ptr(d.ptr(0) + world.PORTALS)
        struct.pack_into("<i", data, d.header_size + d.ptr(0) + world.COUNT, 0)
        struct.pack_into("<3h", data, record + 4 + 0x44, 100, 40, -9)       # a corner of its second triangle
        doors = world.from_file("test1", bytes(data))
        self.assertEqual((doors.low.tolist(), doors.high.tolist()), ([100, 40, -9], [100, 60, 30]))
        struct.pack_into("<i", data, record, 0)
        doors = world.from_file("test1", bytes(data))
        self.assertEqual((doors.portals, doors.low.tolist(), doors.high.tolist()), ([], [0, 0, 0], [0, 0, 0]))

    def test_the_places_are_those_of_join(self):
        r = self.read(test1=[(3, "TEST2,4", (0, 0, 0))], test2=[(4, "test1,3", (500, -20, 6)), (5, "test3,1", (0, 900, 0))],
                      test3=[(1, "test2,5", (0, 0, 70))])
        w = world.layout(r, "test1")
        self.assertEqual({u: p.tolist() for u, p in w.places.items()}, {"test1": [0, 0, 0], "test2": [-500, 20, -6], "test3": [-500, 920, -76]})
        self.assertEqual((w.parts, w.gaps), ([["test1", "test2", "test3"]], []))
        middle = world.layout(r)                    # without a start: from the room in the middle
        self.assertEqual({u: p.tolist() for u, p in middle.places.items()}, {"test2": [0, 0, 0], "test1": [500, -20, 6], "test3": [0, 900, -70]})
        self.assertEqual(w.next_to("test2"), ["test1", "test3"])

    def test_a_way_around_that_does_not_close(self):
        ring = dict(test1=[(1, "test2,1", (0, 0, 0)), (2, "test3,2", (0, 0, 0))],
                    test2=[(1, "test1,1", (100, 0, 0)), (2, "test3,1", (0, 0, 0))],
                    test3=[(1, "test2,2", (0, 40, 0)), (2, "test1,2", (30, 0, 5))])
        w = world.layout(self.read(**ring), "test1")
        self.assertEqual([(g.first, g.second) for g in w.gaps], [(("test2", 2), ("test3", 1))])
        self.assertEqual(w.gaps[0].move.tolist(), [100 - 30, 40, -5])
        for off, count in ((0, 0), (world.LOOSE, 0), (world.LOOSE + 1, 1)):
            ring["test3"] = [(1, "test2,2", (-100, 0, 0)), (2, "test1,2", (0, -off, 0))]
            self.assertEqual(len(world.layout(self.read(**ring), "test1").gaps), count, off)

    def test_a_doorway_past_the_end_of_the_numbers(self):
        # the game's places are 16-bit numbers: the low corner of such a doorway is at their other end
        r = self.read(test1=[(1, "test2,1", (0, 0, 0))], test2=[(1, "test1,1", (0, 0, 0))])
        p = r["test2"].portals[0]
        want = world.layout(r, "test1").places["test2"].tolist()
        p.min, p.max = (65436, *p.min[1:]), (p.max[0], *p.max[1:])
        self.assertEqual(world.layout(r, "test1").places["test2"].tolist(), [want[0] + 200, *want[1:]])
        self.assertEqual(world.layout(r, "test2").places["test1"].tolist(), [-want[0] - 200, *want[1:]])
        self.assertEqual(world.layout(r, "test1").gaps, [])

    def test_a_doorway_without_a_way_back(self):
        r = self.read(test1=[(1, "test2,9", (0, 0, 0))], test2=[(1, "test3,1", (0, 0, 0))], test3=[(1, "test2,1", (0, 0, 0))],
                      test4=[(1, "test3,1", (50, 0, 0))], test5=[(1, "nowhere1,1", (0, 0, 0)), (2, "warpgate,1", (0, 0, 0))])
        w = world.layout(r)
        self.assertEqual([sorted(p) for p in w.parts], [["test2", "test3", "test4"], ["test1"], ["test5"]])
        self.assertEqual((w.places["test4"] - w.places["test3"]).tolist(), [-50, 0, 0])
        w = world.layout(r, "test4")                # also from the side that has no way in
        self.assertEqual((w.places["test3"].tolist(), sorted(w.parts[0])), ([50, 0, 0], ["test2", "test3", "test4"]))
        self.assertEqual((w.next_to("test5"), w.gaps), ([], []))
        # the doorway that it names is there, and leads to another room: that is no gap
        r = self.read(test1=[(1, "test2,1", (0, 0, 0)), (2, "test2,2", (500, 0, 0)), (3, "test1,3", (0, 0, 0))],
                      test2=[(1, "test1,1", (0, 0, 0)), (2, "test3,1", (0, 0, 0))], test3=[(1, "test2,2", (0, 0, 0))])
        w = world.layout(r, "test1")
        self.assertEqual((w.gaps, w.next_to("test1")), ([], ["test2"]))

    def test_a_way_back_goes_first(self):
        # test4 has a doorway to a doorway of test1 that leads to test2. Its place comes from test3, where both lead to each other
        r = self.read(test1=[(1, "test2,1", (0, 0, 0))], test2=[(1, "test1,1", (0, 0, 0)), (2, "test3,1", (0, 0, 0))],
                      test3=[(1, "test2,2", (0, 0, 0)), (2, "test4,2", (0, 0, 0))],
                      test4=[(1, "test1,1", (70, 0, 0)), (2, "test3,2", (30, 0, 0))])
        self.assertEqual(world.layout(r, "test1").places["test4"].tolist(), [-30, 0, 0])

    def test_parts_stand_beside_the_map(self):
        pair = lambda a, b: {a: [(1, b + ",1", (0, 0, 0))], b: [(1, a + ",1", (0, 0, 0))]}      # noqa: E731
        r = self.read(test1=[(1, "test2,1", (0, 0, 0))], test2=[(1, "test1,1", (0, 0, 0)), (2, "test3,1", (0, 0, 0))],
                      test3=[(1, "test2,2", (0, 0, 0))], **pair("test4", "test5"), test6=[], test7=[])
        w = world.layout(r)
        self.assertEqual([len(p) for p in w.parts], [3, 2, 1, 1])
        self.assertEqual(sorted(w.places), sorted(r))
        boxes = [w.box(p) for p in w.parts]
        for i, (low, high) in enumerate(boxes):
            for a, b in boxes[:i]:
                self.assertTrue((low[:2] >= b[:2] + world.BESIDE).any() or (a[:2] >= high[:2] + world.BESIDE).any(), (i, boxes))
            self.assertGreaterEqual(low[0], boxes[0][1][0] + world.BESIDE if i else low[0])
            self.assertLessEqual(abs((low + high - boxes[0][0] - boxes[0][1])[2]), 1)
        self.assertEqual(world.layout({}).places, {})

    def test_the_parts_are_in_columns(self):
        def room(unit, width, height):
            return world.Doors(unit, [], np.zeros(3, int), np.array([width, height, 10]))
        first = [room("test1", 100, 20000)]
        sizes = [(9000, 7000), (500, 7000), (300, 99000), (400, 5000), (200, 5000)]
        w = world.layout({r.unit: r for r in first + [room("test%d" % (i + 2), *s) for i, s in enumerate(sizes)]})
        self.assertEqual([tuple(w.places["test%d" % (i + 2)][:2] - (100, 20000)) for i in range(5)],
                         [(6000, -7000), (6000, -20000), (21000, -99000), (27300, -5000), (27300, -16000)])
        low = world.layout({"test1": room("test1", 100, 50), "test2": room("test2", 10, 70)})
        self.assertEqual(low.places["test2"][:2].tolist(), [6100, -20])         # higher than the map: still the first column

    def test_all_rooms_of_a_build(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        g = Game(folder.name)
        g.file("lost", "index.txt")
        g.add("lost", "test1", door=3, to="test2,4")
        g.add("lost", "test2", door=4, to="test1,3")
        g.file("lost", "kain2", "area", "test", "bin", "test3.drm", data=b"broken")
        problems = []
        found = dict(world.read(sources.open_build("lost", g.path), problems))
        self.assertEqual((list(found), found["test3"], len(problems)), (["test1", "test2", "test3"], None, 1))
        self.assertIn("test3", problems[0])


class Characters(unittest.TestCase):
    MANY = [((0, 0, 100), -1)] + [((1, 0, 0), 0)] * 19          # the bones of one that is no monster

    def model(self, number=0, texels=True, **kw):
        crm = rooms.crm()
        return characters.from_files("walker", "tests", rooms.character(**kw), number,
                                     atlas.from_memory(characters.block(crm), crm) if texels else None)

    def texel(self, m, face):
        """The picture's texels at the corners of a face, as a view with sharp texels picks them."""
        h, w = m.image.shape[:2]
        return [tuple(m.image[int((1 - v) * h), int(u * w)].tolist()) for u, v in m.uv[face]]

    def test_each_vertex_is_at_its_bone(self):
        m = self.model()
        points, bones = m.rest()
        self.assertEqual(bones.tolist(), [[0, 0, 100], [10, 0, 120], [10, -5, 150]])
        self.assertEqual(points.tolist(), [[a + b for a, b in zip(c, at)] for at in bones.tolist() for c in rooms.CORNERS])
        self.assertEqual((m.bone.tolist(), m.parents), ([0, 0, 0, 1, 1, 1, 2, 2, 2], [-1, 0, 1]))
        self.assertEqual(m.faces.tolist(), [list(f[:3]) for f in rooms.BODY])
        self.assertEqual(m.problems, [])

    def test_a_bone_whose_parent_comes_later(self):
        _, bones = self.model(bones=[((1, 0, 0), 1), ((0, 2, 0), 1), ((0, 0, 3), 7)]).rest()
        self.assertEqual(bones.tolist(), [[1, 0, 0], [0, 2, 0], [0, 0, 3]])

    def test_a_vertex_without_a_bone(self):
        data = bytearray(rooms.character())
        d = drm.Drm(bytes(data))
        last = d.header_size + d.ptr(d.ptr(d.ptr(0x0C)) + 0x1C) + 2 * 24 + 10
        struct.pack_into("<h", data, last, 7)                   # the last bone has one vertex less
        m = characters.from_files("walker", "tests", bytes(data))
        self.assertEqual((m.bone[8], m.rest()[0][8].tolist()), (-1, list(rooms.CORNERS[2])))

    def test_the_texels_of_each_face(self):
        m, vram = self.model(), atlas.video_memory(rooms.BLOCK, rooms.crm())
        for i, (*_, look) in enumerate(rooms.BODY):
            if look == rooms.PLAIN:
                self.assertEqual(self.texel(m, i), [(255, 255, 255, 255)] * 3)
                self.assertEqual(m.colours[i].tolist(), [c // 2 for c in look])     # 128 leaves a texel as it is
                continue
            u0, v0, clut, u1, v1, tpage, u2, v2, _ = rooms.TEXTURES[look]
            page = atlas.page(vram, tpage, clut)
            self.assertEqual(self.texel(m, i), [tuple(page[v, u].tolist()) for u, v in ((u0, v0), (u1, v1), (u2, v2))], i)
            self.assertEqual(m.colours[i].tolist(), list(rooms.SKIN[look]))

    def test_no_textures(self):
        m = self.model(texels=False)
        self.assertEqual(m.problems, ["no .crm: it has no textures"])
        self.assertEqual({t for i in range(len(m.faces)) for t in self.texel(m, i)}, {(255,) * 4})
        self.assertEqual(self.texel(self.model(bodies=[[(0, 1, 2, rooms.PLAIN)]]), 0), [(255,) * 4] * 3)

    def test_the_other_models(self):
        self.assertEqual(len(self.model(1).faces), 3)
        with self.assertRaises(characters.CharacterError):
            self.model(2)

    def test_a_list_with_a_negative_count(self):
        for field in (0x00, 0x10, 0x18):
            for more in range(0, 24, 4):            # for numpy it is "all there are", if the rest of the file is that long
                data = bytearray(rooms.character()) + bytes(more)
                d = drm.Drm(bytes(data))
                struct.pack_into("<i", data, d.header_size + d.ptr(d.ptr(0x0C)) + field, -1)
                with self.assertRaises(characters.CharacterError):
                    characters.from_files("walker", "tests", bytes(data))

    def test_faces_that_cannot_be_drawn(self):
        m = self.model(bodies=[[(0, 1, 2, 0), (0, 1, 1, 0), (0, 1, 9, 0)]])
        self.assertEqual((m.faces.tolist(), m.problems), ([[0, 1, 2]], ["1 faces name a vertex that is not there"]))

    def find(self, name="lost"):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        game = Game(folder.name)
        self.fill(game)
        game.file("lost", "index.txt")
        build = sources.open_build(name, game.path)
        self.addCleanup(build.close)
        return build, {c.name: c for c in characters.find(build) if c}

    def test_which_objects_are_characters(self):
        def fill(g):
            g.add("lost", "test1", objects=["Ghoul", "crate", "ariel", "spark", "clips", "gone", "statue", "Ghoul"])
            g.add("lost", "test2", objects=["ghoul"])
            g.add("lost", "test3")
            g.file("lost", "kain2", "area", "test", "bin", "test4.drm", data=b"no level")
            g.character("lost", "ghoul", clips=5)
            g.character("lost", "raziel", mark=rooms.RAZIEL)
            g.character("lost", "crate", mark=1)
            g.character("lost", "ariel", mark=None, bones=self.MANY, bodies=[rooms.BODY[:3]])
            g.character("lost", "spark", bodies=[rooms.BODY[:3]])               # a soul: a monster without a body
            g.character("lost", "clips", bodies=[])
            g.character("lost", "statue", mark=None, bones=self.MANY, clips=1)
        self.fill = fill
        _, found = self.find()
        self.assertEqual(list(found), ["ariel", "ghoul", "raziel"])
        ghoul = found["ghoul"]
        self.assertEqual((ghoul.rooms, ghoul.models, ghoul.bones, ghoul.clips), (("test1", "test2"), 2, 3, 5))
        self.assertEqual((found["ariel"].bones, found["raziel"].rooms), (20, ()))
        self.assertEqual([(c.group, c.label) for c in found.values()],
                         [("Spirits", "Ariel"), ("Others", "ghoul"), ("Main", "Raziel")])

    def test_the_same_files_have_the_same_digest(self):
        def fill(g):
            g.add("lost", "test1", objects=["ghoul", "twin", "other", "bare"])
            for name, more in (("ghoul", {}), ("twin", {}), ("other", {"clips": 3}), ("bare", {"crm": False})):
                g.character("lost", name, **more)
        self.fill = fill
        found = self.find()[1]
        self.assertEqual(found["ghoul"].digest, found["twin"].digest)
        self.assertEqual(len({c.digest for c in found.values()}), 3)

    def test_the_rooms_of_each_layout(self):
        for layout in rooms.BUILDS:
            self.fill = lambda g: (g.add("lost", "test1", build=layout, objects=["ghoul"]), g.character("lost", "ghoul"))
            self.assertEqual(self.find()[1]["ghoul"].rooms, ("test1",), layout)

    def test_a_disc_that_has_only_flat_files(self):
        files = {disc.level_path("test1"): rooms.drm("test1", build="february", objects=["ghoul"]),
                 characters.path("ghoul"): rooms.character(), characters.path("ghoul", "crm"): rooms.crm()}
        self.fill = lambda g: g.file("proto", "x", "a.bin", data=flat_image(files))
        build, found = self.find("1999-02-04")
        self.assertEqual(found["ghoul"].rooms, ("test1",))
        self.assertEqual(characters.load(build, found["ghoul"]).problems, [])

    def test_the_textures_of_its_room(self):
        self.fill = lambda g: (g.add("lost", "test1", objects=["ghoul"]), g.character("lost", "ghoul", crm=False))
        build, found = self.find()
        m = characters.load(build, found["ghoul"])
        self.assertEqual((m.problems, m.build, m.name), ([], "lost", "ghoul"))
        self.assertTrue((m.image == self.model().image).all())
        os.remove(os.path.join(build.folders[0], "kain2", "area", "test", "bin", "test1.crm"))
        self.assertEqual(characters.load(build, found["ghoul"]).problems, ["no .crm: it has no textures"])

    def test_the_textures_of_the_remaster(self):
        """The palette's field has the number of a page, and there is no .crm."""
        self.fill = lambda g: (g.add("lost", "test1", objects=["ghoul"]), g.character("lost", "ghoul", bodies=[rooms.BODY[:1]] * 2))
        build, found = self.find()
        asked = []
        build.pages = SimpleNamespace(page=lambda n: asked.append(n) or np.full((256, 256), 31, "u2"))
        m = characters.load(build, characters.Character("ghoul", ("test1",), 2, 3, 2, ""))
        self.assertEqual((asked, m.problems), ([rooms.clut(*rooms.PALETTE_4)], []))
        self.assertEqual(self.texel(m, 0), [(255, 0, 0, 255)] * 3)

    def test_a_character_that_is_not_there(self):
        self.fill = lambda g: g.add("lost", "test1")
        build, found = self.find()
        self.assertEqual(found, {})
        with self.assertRaises(characters.CharacterError):
            characters.load(build, characters.Character("ghoul", (), 1, 3, 0, ""))

    def test_the_place_of_the_textures(self):
        self.assertEqual(characters.block(rooms.crm()), rooms.BLOCK)
        for head in (b"", bytes(30), bytes(20) + struct.pack("<4i", 0, 0, 0x7FFFFFFF, 1), bytes(20) + struct.pack("<4i", -5000, 0, 8, 1)):
            self.assertEqual(characters.block(head), (0, 0, 0, 0))      # no picture of 2 GB

    def test_the_groups(self):
        who = [characters.Character(name, (), 1, 3, 0, "") for name in ("zz", "ronin", "aa", "kain", "raziel", "moebius")]
        shown = lambda text="": [(g, [c.name for c in mine]) for g, mine in characters.groups(who, text)]      # noqa: E731
        self.assertEqual(shown(), [("Main", ["raziel", "kain"]), ("Vampires", ["ronin"]), ("Others", ["moebius", "aa", "zz"])])
        self.assertEqual(shown(" RON "), [("Vampires", ["ronin"])])
        self.assertEqual(shown("dumah"), shown("vampire"))
        self.assertEqual((shown("dumah"), shown("none")), ([("Vampires", ["ronin"])], []))

    def changes(self, first, second):
        """(faces the same, removed, new, painted, the bones of both, moved) from one character's arguments to another's."""
        c = characters.compare(self.model(**first), self.model(**second))
        self.assertEqual(c.any, bool(c.removed or c.new or c.painted or c.moved or c.bones[0] != c.bones[1]))
        return c.same, c.removed, c.new, c.painted, c.bones, c.moved

    def test_compare_the_faces(self):
        one = {"bodies": [rooms.BODY]}
        all_the_same = (10, 0, 0, 0, (3, 3), 0)
        self.assertEqual(self.changes(one, one), all_the_same)
        self.assertEqual(self.changes(one, {"bodies": [rooms.BODY[::-1]]}), all_the_same)
        self.assertEqual(self.changes(one, {"bodies": [rooms.BODY[2:] + [(0, 3, 6, 4)]]}), (8, 2, 1, 0, (3, 3), 0))
        self.assertEqual(self.changes(one, {"bodies": [rooms.BODY + rooms.BODY[:1]]}), (10, 0, 1, 0, (3, 3), 0))
        self.assertEqual(self.changes({"bodies": [[]]}, one), (0, 0, 10, 0, (3, 3), 0))

    def test_compare_the_textures(self):
        first, *others = rooms.BODY
        one = {"bodies": [rooms.BODY]}
        for look, count in ((1, 1), (rooms.PLAIN, 1), (0, 0)):
            self.assertEqual(self.changes(one, {"bodies": [[(0, 1, 2, look), *others]]})[:4], (10, 0, 0, count), look)
        plain = [{"bodies": [[(0, 1, 2, look)]]} for look in ((200, 100, 50), (200, 100, 90))]
        self.assertEqual(self.changes(*plain)[:4], (1, 0, 0, 1))
        # a front and a back at one place: which one comes first in the file does not count, but which texture each one has
        both = [{"bodies": [[(0, 1, 2, a), (0, 2, 1, b)]]} for a, b in ((0, 1), (0, 0))]
        self.assertEqual(self.changes(both[0], {"bodies": [both[0]["bodies"][0][::-1]]})[:4], (2, 0, 0, 0))
        self.assertEqual(self.changes(*both)[:4], (2, 0, 0, 1))
        # the texels count, not their place in the picture or the video memory
        a, b = self.model(), self.model()
        b.image = np.concatenate([np.zeros((5, *b.image.shape[1:]), "u1"), b.image])
        b.uv = b.uv * (1, (len(b.image) - 5) / len(b.image))
        self.assertFalse(characters.compare(a, b).any)
        turned = self.model()
        turned.faces, turned.uv = np.roll(turned.faces, 1, 1), np.roll(turned.uv, 1, 1)       # it starts with another corner
        self.assertFalse(characters.compare(a, turned).any)
        turned.uv = np.roll(turned.uv, 1, 1)
        self.assertGreater(characters.compare(a, turned).painted, 0)

    def test_compare_the_bones(self):
        (at, parent), *others = rooms.BONES
        same = self.model().rest()[0].tolist()
        self.assertEqual(self.changes({}, {"bones": [((0, 0, 101), -1), *others]}), (0, 10, 10, 0, (3, 3), 1))
        self.assertEqual(self.changes({}, {"bones": rooms.BONES + [((1, 1, 1), 0)]}), (10, 0, 0, 0, (3, 4), 0))
        hung = {"bones": [*rooms.BONES[:2], ((10, -5, 50), 0)]}         # it is where it was, but on another bone
        self.assertEqual(self.model(**hung).rest()[0].tolist(), same)
        self.assertEqual(self.changes({}, hung), (10, 0, 0, 0, (3, 3), 1))
        self.assertEqual(self.changes({}, {"bones": [*rooms.BONES[:2], ((0, -5, 30), 0)]})[5], 1)

    def test_the_names(self):
        codes = [code for names in characters.NAMES.values() for code in names]
        labels = [label for names in characters.NAMES.values() for label in names.values()]
        self.assertEqual((len(set(codes)), len(set(labels))), (len(codes), len(labels)))
        self.assertIn(characters.PLAYER, characters.NAMES["Main"])


class Animations(unittest.TestCase):
    HUMAN = {"mark": None, "bodies": [], "moves": [(100, 1, [[(0, 0, "same", 5)]]), ("other", 0), (200, 4, [[(1, 5, "same", 2048)]])]}

    def build(self, **files):
        """A game with these objects, {name: character's arguments}."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        game = Game(folder.name)
        for name, more in files.items():
            game.character("lost", name, **more)
        game.file("lost", "index.txt")
        build = sources.open_build("lost", game.path)
        self.addCleanup(build.close)
        return build

    def ghoul(self, build, clips, bones=3):
        return characters.Character("ghoul", ("test1",), 2, bones, clips, "")

    def moves(self, clip, **more):
        build = self.build(ghoul={"moves": [clip], **more})
        who = self.ghoul(build, 1)
        return animation.load(build, who, 0, characters.load(build, who))

    def values(self, *track, keys=5, **more):
        """What the only track of an animation says."""
        return self.moves((100, keys, [[(1, 0, *track)]]), **more).values[:, 1, 0].tolist()

    def test_the_kinds_of_a_track(self):
        self.assertEqual(self.values("raw", 5, -6, 7, -8, 9), [5, -6, 7, -8, 9])
        self.assertEqual(self.values("raw", -5, 6, 7, -8, 9), [-5, 6, 7, -8, 9])        # its first word looks like another kind
        self.assertEqual(self.values("same", -4000), [-4000] * 5)
        # a line ends at its last key, and the next one begins there. A part of a step goes towards zero
        self.assertEqual(self.values("lines", 100, (2, -5), (3, 300)), [100, 98, 95, 195, 295])
        self.assertEqual(self.values("lines", 7, (0, 9), (4, 8)), [7, 18, 20, 22, 24])

    def test_a_track_in_steps(self):
        # 7, 8, 9... in the table. Bits 4, 2 and 1 are the step, its half and its quarter, and 8 goes down
        self.assertEqual(self.values("steps", 2, 50, 0, 0, 8, 0, 0), [51, 52, 52, 52, 52])
        self.assertEqual(self.values("steps", 8, 0, 4, 2, 1, 7, 15), [18, 29, 35, 59, 11])
        self.assertEqual(self.values("steps", 63, 0, 7, 7, 7), [1085, 2170, 3255, 3327, 3395])
        self.assertEqual(self.values("steps", 63, 32000, 7, 0, 0, 0, 0)[0], 32000 + 1085 - 65536)     # 16 bits

    def test_which_value_a_track_is_for(self):
        m = self.moves(rooms.WAVE)
        self.assertEqual((m.step, m.last, m.values.shape), (100, 200, (3, 3, 9)))
        self.assertEqual(m.values[:, 0].tolist(), [[0, 0, 0, 4096, 4096, 4096, 0, y, 100] for y in (0, -30, -50)])
        self.assertEqual(m.values[1, 1].tolist(), [1024, 0, 0, 4096, 4096, 4096, 10, 0, 20])
        self.assertEqual(m.values[:, 2, [2, 6]].tolist(), [[100, 9], [75, -1], [50, 0]])
        # a section without data
        m = self.moves((100, 1, [[(0, 3, "same", 2048), (2, 8, "raw", 77)], []]))
        self.assertEqual((m.values[0, 0, 3], m.values[0, 2, 8]), (2048, 77))

    def test_only_the_first_keys(self):
        build = self.build(ghoul={"moves": [rooms.WAVE]})
        who = self.ghoul(build, 1)
        model = characters.load(build, who)
        whole = animation.load(build, who, 0, model).values
        for keys in (1, 2, 9):
            self.assertEqual(animation.load(build, who, 0, model, keys).values.tolist(), whole[:keys].tolist())

    def test_february(self):
        for mark in (rooms.OLD, rooms.OLD_RAZIEL):
            m = self.moves(rooms.WAVE, mark=mark)
            self.assertEqual((m.step, m.values[:, 0, 7].tolist(), m.values[:, 2, 2].tolist()), (100, [0, -30, -50], [100, 75, 50]))

    def test_the_list(self):
        plain = (100, 3, [[(1, 0, "same", 5)]])
        for mark, tail in ((rooms.MONSTER, 33), (rooms.OLD, 20)):
            moves = [plain, ("HUMAN", 2), plain, ("human", 1), ("nobody", 0), ("human", 9), None, (100, 2000, [[(1, 0, "same", 5)]]), (0, 1, [[]]),
                     (0, 2, [[(1, 0, "same", 5)]])]
            build = self.build(ghoul={"mark": mark, "moves": moves, "plays": rooms.PLAYS},
                               human={**self.HUMAN, "mark": mark if mark == rooms.OLD else None})
            found = animation.clips(build, self.ghoul(build, len(moves) + 1))
            self.assertEqual([c.number for c in found], [*range(11)])
            by = {c.number: c for c in found}
            self.assertEqual((by[0].keys, by[0].step, by[0].length, by[0].owner, by[0].problem), (3, 100, 200 + tail, "", ""))
            self.assertEqual((by[1].keys, by[1].step, by[1].length, by[1].owner), (4, 200, 600 + tail, "human"))
            self.assertEqual([bool(by[i].problem) for i in range(11)], [i not in (0, 1, 2, 8) for i in range(11)])
            who = self.ghoul(build, 1)
            m = animation.load(build, who, 1, characters.load(build, who))
            self.assertEqual((len(m.values), m.values[0, 1, 5]), (4, 2048))
            with self.assertRaisesRegex(characters.CharacterError, "animation 4 cannot be read"):
                animation.load(build, who, 4, characters.load(build, who))

    def test_a_damaged_track_is_in_the_list(self):
        for track, text in ((("raw", 0x0A000, 1), "0xa0"), (("lines", 1, (31, 0)), "")):
            data = {"moves": [(100, 2, [[(1, 0, *track)]])]}
            build = self.build(ghoul=data)
            self.assertIn(text, animation.clips(build, self.ghoul(build, 1))[0].problem)
        build = self.build(ghoul={"moves": [(100, 900, [[(1, 0, "raw", 1)]])]})
        self.assertIn("past the end", animation.clips(build, self.ghoul(build, 1))[0].problem)

    def test_the_names(self):
        for mark in rooms.MONSTERS:
            d = drm.Drm(rooms.character(mark=mark, plays=rooms.PLAYS))
            # clip 0 is the stance, and it runs with it. "Walk" is clip 1 for the legs and 2 for the arms. Role 5 has a row that is not there
            self.assertEqual(animation.names(d), {0: ("Stance",), 1: ("Walk", "Attack 2"), 2: ("Walk, arms", "Attack 2, arms", "Idle 1, arms"),
                                                  3: ("Attack 1",)}, hex(mark))
        for mark in (None, rooms.RAZIEL, 0xACE00099):
            self.assertEqual(animation.names(drm.Drm(rooms.character(mark=mark))), {})
        self.assertEqual(len(animation.ROLES), len(set(animation.ROLES)))

    def test_an_idle_has_its_name_only_if_there_is_no_better_one(self):
        plays = {**rooms.PLAYS, "rows": [(0, 0), (1, 1), (2, 1)], "roles": {2: 0}, "attacks": [], "idles": [0, 1, 1, 1], "sections": 1}
        found = animation.names(drm.Drm(rooms.character(plays=plays)))
        self.assertEqual(found, {0: ("Walk",), 1: ("Idle 2", "Idle 3", "Idle 4")})
        label = lambda *names: animation.Clip(12, names).label      # noqa: E731
        self.assertEqual((label(), label("Walk"), label("Walk", "Run"), label("a", "b", "c")), ("Animation 12", "Walk", "Walk / Run", "a / b..."))

    def test_the_named_ones_come_first(self):
        plain = (100, 1, [[]])
        build = self.build(ghoul={"moves": [plain] * 5, "plays": {**rooms.PLAYS, "rows": [(4, 4), (2, 2), (3, 3)]}})
        self.assertEqual([c.number for c in animation.clips(build, self.ghoul(build, 5))], [2, 3, 4, 0, 1])

    def test_names_that_cannot_be_read(self):
        data = bytearray(rooms.character(moves=[rooms.WAVE], plays=rooms.PLAYS))
        d = drm.Drm(bytes(data))
        struct.pack_into("<I", data, d.header_size + d.ptr(0x1C) + 0x40, 0x7FFFFFF0)
        build = self.build(ghoul={})
        build.read = lambda *a: bytes(data)
        self.assertEqual([(c.label, c.problem) for c in animation.clips(build, self.ghoul(build, 1))], [("Animation 0", "")])

    def digests(self, *clips, **more):
        build = self.build(ghoul={"moves": clips, **more})
        return [c.digest for c in animation.clips(build, self.ghoul(build, len(clips)))]

    def test_the_same_values_have_the_same_digest(self):
        track = 1, 0, "raw", 5, 6, 7
        a, b, *others = self.digests((100, 3, [[track]]), (100, 3, [[track]]), (100, 3, [[(1, 0, "raw", 5, 6, 8)]]), (100, 3, [[(1, 1, "raw", 5, 6, 7)]]),
                                     (100, 3, [[(2, 0, "raw", 5, 6, 7)]]), (200, 3, [[track]]), (100, 2, [[track]]), (100, 3, [[]]))
        self.assertEqual((a, len({a, *others})), (b, 1 + len(others)))
        self.assertEqual(self.digests((100, 3, [[track]]), mark=rooms.OLD), [a])       # February 4 has another head
        self.assertEqual(self.digests((100, 3, [[track], []])), [a])
        self.assertEqual(self.digests((100, 2, [[(1, 0, "raw", 0xA000, 1)]])), [""])
        self.assertEqual(len(set(self.digests(*((100, keys, [[(1, 0, "same", 5)]]) for keys in (1, 2, 3))))), 3)

    def paired(self, first, second):
        """[(number, number)] for animations as (number, names, digest)."""
        first, second = ([animation.Clip(n, tuple(names.split()), digest=digest) for n, names, digest in side] for side in (first, second))
        found = [(a and a.number, b and b.number) for a, b in animation.pairs(first, second)]
        back = {(a and a.number, b and b.number) for b, a in animation.pairs(second, first)}
        self.assertEqual(set(found), back, "it is not the same from the other side")
        return found

    def test_the_same_animation_in_two_versions(self):
        self.assertEqual(self.paired([(0, "", "a"), (1, "", "b"), (2, "", "c")], [(0, "", "b"), (1, "", "x"), (2, "", "a")]),
                         [(1, 0), (None, 1), (0, 2), (2, None)])
        self.assertEqual(self.paired([(0, "Walk", "a"), (1, "Hit", "b")], [(1, "Walk", "x"), (0, "Hit", "y")]), [(0, 1), (1, 0)])
        self.assertEqual(self.paired([(4, "", "a")], [(4, "", "b")]), [(4, 4)])
        self.assertEqual(self.paired([(4, "", "a")], [(4, "Walk", "b")]), [(4, 4)])
        self.assertEqual(self.paired([(4, "Hit", "a")], [(4, "Walk", "b")]), [(None, 4), (4, None)])      # a walk is no hit
        self.assertEqual(self.paired([(4, "Walk Run", "a")], [(7, "Walk", "b"), (4, "Run", "c")]), [(4, 7), (None, 4)])
        self.assertEqual(self.paired([(0, "Walk Run", "a"), (1, "Walk", "b")], [(5, "Walk", "c"), (6, "Walk Run", "d")]), [(1, 5), (0, 6)])
        self.assertEqual(self.paired([(4, "Hit", "a")], [(7, "Walk", "a")]), [(4, 7)])
        self.assertEqual(self.paired([(0, "", "a")], []), [(0, None)])
        self.assertEqual(self.paired([], [(0, "", "a")]), [(None, 0)])
        # damaged ones, without a digest
        self.assertEqual(self.paired([(0, "", ""), (1, "", ""), (2, "Walk", "")], [(1, "", ""), (0, "", "a"), (9, "Walk", "")]), [(1, 1), (0, 0), (2, 9)])

    def test_the_same_data_twice(self):
        twice = [(0, "", "a"), (1, "", "b"), (2, "", "a")]
        self.assertEqual(self.paired(twice, twice), [(0, 0), (1, 1), (2, 2)])
        self.assertEqual(self.paired(twice, [(2, "", "a"), (0, "", "a")]), [(2, 2), (0, 0), (1, None)])
        self.assertEqual(self.paired(twice, [(5, "", "a"), (6, "", "a"), (7, "", "a")]), [(0, 5), (2, 6), (None, 7), (1, None)])
        self.assertEqual(self.paired([(0, "Walk", "a"), (1, "Hit", "a")], [(5, "Hit", "a"), (6, "Walk", "a")]), [(1, 5), (0, 6)])

    def pose(self, tracks, time, stay=True, step=100, keys=3, **more):
        turns, places = animation.pose(self.moves((step, keys, [tracks]), **more), time, stay)
        return np.round(turns, 3).tolist(), np.round(places, 3).tolist()

    def test_a_bone_moves_those_that_hang_on_it(self):
        turns, places = self.pose([(1, 2, "same", 1024), (1, 3, "same", 8192)], 0)     # a quarter about Z, and twice as wide
        self.assertEqual(turns[2], [[0, -1, 0], [2, 0, 0], [0, 0, 1]])
        self.assertEqual(places, [[0, 0, 0], [10, 0, 20], [15, 0, 50]])
        self.assertEqual(self.pose([(1, 0, "same", 1024)], 0)[0][1], [[1, 0, 0], [0, 0, -1], [0, 1, 0]])
        self.assertEqual(self.pose([(1, 1, "same", 1024)], 0)[0][1], [[0, 0, 1], [0, 1, 0], [-1, 0, 0]])
        both = self.pose([(1, 0, "same", 1024), (1, 2, "same", 1024)], 0)[0][1]         # about X first, then about Z
        self.assertEqual(both, [[0, 0, 1], [1, 0, 0], [0, 1, 0]])

    def test_the_order_of_the_bones(self):
        """A parent can have a higher number than one that hangs on another bone."""
        bones = [((0, 0, 0), -1), ((1, 0, 0), 0), ((2, 0, 0), 0), ((0, 3, 0), 2), ((0, 0, 4), 3), ((5, 0, 0), 1)]
        _, places = self.pose([(2, 2, "same", 1024)], 0, bones=bones)
        self.assertEqual(places, [[0, 0, 0], [1, 0, 0], [2, 0, 0], [-1, 0, 0], [-1, 0, 4], [6, 0, 0]])

    def test_between_two_keys(self):
        def at(first, second, time=50):
            m = self.moves((100, 2, [[(1, 6, "raw", first, second)]]))
            return animation.pose(m, time)[1][1, 0]
        self.assertEqual([at(0, 80, t) for t in (-10, 0, 25, 50, 100, 900)], [0, 0, 20, 40, 80, 80])
        self.assertEqual(at(0, -5), -3)                             # rounded down, not towards zero
        self.assertEqual(at(3900, 200), 3900 + 198)                 # over a full turn: the short way
        self.assertEqual(at(200, 3900), 200 - 198)
        self.assertEqual((at(0, 2047), at(0, 2048), at(0, -2048)), (1023, 1024, 1024))     # a half turn has one direction
        big = self.moves((100, 2, [[(1, 6, "steps", 0, 30000, 8, 8)]]))
        big.values[1, 1, 6] = -30000
        self.assertEqual(animation.pose(big, 50)[1][1, 0], 30000 + ((5536 - 4096) >> 1))        # 16 bits
        big.values[:, 1, 6] = 32700, -32636
        self.assertEqual(animation.pose(big, 50)[1][1, 0], 32700 + 100 - 65536)

    def test_the_root(self):
        tracks = [(0, 7, "raw", -10, -30, -50), (0, 2, "raw", 0, 1000, 0)]
        for time, way in ((0, 0), (50, -5), (100, -10), (150, -25), (200, -40), (500, -40)):
            turns, places = self.pose(tracks, time, False, bones=[((0, 0, 0), -1)] + rooms.BONES[1:])
            self.assertEqual(places[0], [0, way, 0], time)
            self.assertEqual(self.pose(tracks, time)[1][0], [0, 0, 0])              # it stays
            self.assertEqual(turns[0] == np.eye(3).tolist(), time not in (100, 150))        # no turn between two keys

    def test_the_points(self):
        build = self.build(ghoul={"moves": [(100, 1, [[(1, 2, "same", 1024)]])]})
        who = self.ghoul(build, 1)
        m = characters.load(build, who)
        m.bone[8] = -1
        points, bones = m.posed(*animation.pose(animation.load(build, who, 0, m), 0))
        self.assertEqual(bones.round(6).tolist(), [[0, 0, 0], [10, 0, 20], [15, 0, 50]])
        self.assertEqual(points.round(6).tolist()[2:6], [[0, 0, 40], [10, -20, 20], [10, 20, 20], [10, 0, 60]])
        self.assertEqual(points[8].tolist(), list(rooms.CORNERS[2]))

    def test_any_damage_is_a_reason(self):
        """Bytes at random places of the file: never another error, and never a long wait."""
        rng, start = random.Random(5), time.perf_counter()
        moves = [rooms.WAVE, ("human", 2), (100, 40, [[(1, 0, "raw", *range(40)), (2, 1, "steps", 3, 9, *[5] * 40), (0, 2, "lines", 4, (20, 9), (20, -9))]])]
        for mark in (rooms.MONSTER, rooms.OLD):
            whole = rooms.character(mark=mark, moves=moves, plays=rooms.PLAYS)
            body = drm.Drm(whole).header_size
            build = self.build(ghoul={}, human={**self.HUMAN, "mark": mark})
            model, real, seen = characters.load(build, self.ghoul(build, 3)), build.read, set()
            for _ in range(500):
                data = bytearray(whole)
                for _ in range(rng.choice((1, 1, 3, 20))):
                    data[rng.randrange(body, len(data))] = rng.choice((0, 1, 0x7F, 0x80, 0xFF, rng.randrange(256)))
                build.read = lambda path, unit=None: bytes(data) if "ghoul" in path else real(path, unit)       # noqa: B023
                try:
                    found = animation.clips(build, self.ghoul(build, 3))
                except characters.CharacterError:
                    continue
                for c in found:
                    try:
                        m = animation.load(build, self.ghoul(build, 3), c.number, model)
                        self.assertTrue(np.isfinite(model.posed(*animation.pose(m, 130, False))[0]).all())
                        seen.add("good")
                    except characters.CharacterError:
                        seen.add("bad")
            self.assertEqual(seen, {"good", "bad"})
        self.assertLess(time.perf_counter() - start, 60)


class Portrait(unittest.TestCase):
    def draw(self, points, faces, colours, uv=0.5, image=None):
        m = SimpleNamespace(faces=np.array(faces).reshape(-1, 3), colours=np.array(colours), uv=np.full((len(faces), 3, 2), uv),
                            image=np.full((1, 1, 4), 255, "u1") if image is None else image)
        return portrait.draw(np.array(points, float), m, 40)

    FRONT = [(-20, 0, 0), (20, 0, 0), (0, 0, 40)]

    def test_the_front_and_not_the_back(self):
        front = self.draw(self.FRONT, [(0, 1, 2)], [(100, 64, 0)])
        self.assertGreater((front[..., 3] == 255).sum(), 200)
        self.assertEqual({tuple(c) for c in front[front[..., 3] > 0].tolist()}, {(255, 191, 0, 255)})          # it is brighter than the model
        self.assertFalse(front[0].any() or front[-1].any())             # an empty edge
        self.assertTrue(front[30, 20].any() and not front[8, 8].any())  # wide below, narrow above
        self.assertFalse(self.draw(self.FRONT, [(0, 2, 1)], [(128, 128, 128)]).any())
        self.assertFalse(self.draw(self.FRONT, [], np.zeros((0, 3), int)).any())

    def test_what_is_nearer_hides_the_rest(self):
        points = self.FRONT + [(x, y - 5, z) for x, y, z in self.FRONT]
        front, back = (3, 4, 5), (0, 1, 2)
        for faces in ([back, front], [front, back]):
            colours = [(128, 0, 0) if f[0] == 3 else (0, 128, 0) for f in faces]
            self.assertEqual(self.draw(points, faces, colours)[25, 20, :3].tolist(), [255, 0, 0])

    def test_a_clear_texel(self):
        image = np.zeros((1, 2, 4), "u1")
        image[0, 1] = 9, 9, 9, 255
        self.assertFalse(self.draw(self.FRONT, [(0, 1, 2)], [(128, 128, 128)], (0.25, 0.5), image).any())
        self.assertEqual(self.draw(self.FRONT, [(0, 1, 2)], [(128, 128, 128)], (0.75, 0.5), image).max(0).max(0).tolist(), [13, 13, 13, 255])


JULY_14 = (1999, 7, 14)


def image(units, date=JULY_14, program=b""):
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
    return volume(bytes(big + b"".join(units.values())), date, program)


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


def volume(big, date, program=b""):
    """A disc image, 2048 bytes for each sector, with BIGFILE.DAT and a program."""
    def record(name, lba, size, flags):
        n = 33 + len(name) + (33 + len(name)) % 2
        year, month, day = date
        return (struct.pack("<BBIIIIBBB4xBBBHHB", n, 0, lba, 0, size, 0, year - 1900, month, day, flags, 0, 0, 1, 0, len(name)) +
                name).ljust(n, b"\0")
    big = big.ljust((len(big) + 2047) // 2048 * 2048, b"\0")
    folder = record(b"BIGFILE.DAT;1", 18, len(big), 0) + record(b"GAME.EXE;1", 18 + len(big) // 2048, len(program), 0)
    head = bytearray(2048)
    head[0:6] = b"\1CD001"
    top = record(b"\0", 17, 2048, 2)
    head[156:156 + len(top)] = top
    return bytes(16 * 2048) + bytes(head) + folder.ljust(2048, b"\0") + big + program.ljust((len(program) + 2047) // 2048 * 2048, b"\0")


if __name__ == "__main__":
    unittest.main()
