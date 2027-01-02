"""The viewer add-on in a Blender without a window, on invented rooms.

    blender -b --factory-startup -P editor/tests/blender_viewer.py
    blender -b --factory-startup -P editor/tests/blender_viewer.py -- rooms         # or characters, or animations: only this part
"""

import importlib.util
import os
import shutil
import sys
import tempfile
import time
import traceback
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EDITOR = os.path.dirname(HERE)
sys.path[:0] = [EDITOR, HERE]
sys.dont_write_bytecode = True

import rooms  # noqa: E402
from test_viewer import flat_image, image  # noqa: E402

GAME = tempfile.TemporaryDirectory()
os.environ["REWRAITHED_GAME"] = GAME.name
os.environ["REWRAITHED_REMASTER"] = GAME.name       # not the one that Steam has


def add_unit(unit, **kw):
    folder = os.path.join(GAME.name, "lost", "kain2", "area", "test", "bin")
    os.makedirs(folder, exist_ok=True)
    for ext, data in (("drm", rooms.drm(unit, **kw)), ("crm", rooms.crm())):
        with open(os.path.join(folder, unit + "." + ext), "wb") as f:
            f.write(data)


add_unit("test1", to="test2,4")
add_unit("test2", door=4, to="test1,3", at=(500, -20, 6), more=[(5, "test3,1", (0, 900, 0))])
add_unit("test3", door=1, to="test2,5", at=(0, 0, 70))
add_unit("test4", door=1, to="test8,1")
add_unit("test5", door=1, to="test6,1", intros=())
add_unit("test6", door=1, to="test5,1")
add_unit("test10", door=1, to="test8,1", **rooms.marked(       # a wall, a floor beside it, and a gate that a script moves
    (rooms.WALL, rooms.CLIMB), ([(600, -300, 0), (900, -300, 0), (900, 0, 0), (600, 0, 0)], rooms.CLIMB),
    (rooms.BARS, rooms.GATE, 6, (0, 0, 50)), morph={0: [(0, 0, -20)], 2: [(-40, 0, 0)]}))
add_unit("test9", to="test12,1", more=[(5, "test8,1", (0, 0, 0)), (6, "warpgate,1", (0, 0, 0)), (7, "test9,2", (0, 0, 0))])
add_unit("test11", door=1, to="test8,1", flags=0x2 | 0x10 | 0x40)         # outdoors
add_unit("test12", door=1, to="test8,1", theme=None, flags=0, raziel=dict.fromkeys(("material", "spectral")),
         lights={"material": [rooms.LAMPS], "spectral": []}, trees=[(*rooms.TREES[0], 0x40), *rooms.TREES[1:]])     # a sunbeam
open(os.path.join(GAME.name, "lost", "index.txt"), "w").close()

spec = importlib.util.spec_from_file_location("rewraithed_viewer", os.path.join(EDITOR, "blender", "rewraithed_viewer.py"))
addon = importlib.util.module_from_spec(spec)
sys.modules["rewraithed_viewer"] = addon
spec.loader.exec_module(addon)
addon.register()
view = bpy.context.scene.rewr_viewer


def shown(kind="room"):
    return sorted((o.name, tuple(round(c, 4) for c in o.location)) for o in addon._objects(kind))


def places(o, offset=(0, 0, 0)):
    """The places of an object's points, in game units."""
    out = np.zeros(len(o.data.vertices) * 3, "f")
    o.data.vertices.foreach_get("co", out)
    return np.round((out.reshape(-1, 3) + np.array(offset)) / addon.SCALE).astype(int)


def points(kind="room"):
    return places(addon._objects(kind)[0])


def pixels(unit="test1"):
    im = bpy.data.images["%s (lost)" % unit]
    out = np.zeros(len(im.pixels), "f")
    im.pixels.foreach_get(out)
    return np.round(out * 255).astype("u1").reshape(im.size[1], im.size[0], 4)[::-1]


def open_room(unit):
    view.unit = unit
    result = bpy.ops.rewr_view.open()
    bpy.ops.ed.undo_push(message="Open " + unit)
    return result


def scene_view():
    global view
    view = bpy.context.scene.rewr_viewer        # undo makes new data blocks
    return view


def kinds_of_test1():
    """The kinds that the room has an object for: an event has no place, and the others are not in it."""
    return [k for k in addon.KINDS if k not in ("event", "sound", "climb", "gate")]


def test_open():
    os.environ["REWRAITHED_GAME"] = GAME.name + "/nowhere"
    assert addon._build_items(view, None) == addon._NO_ITEMS
    os.environ["REWRAITHED_GAME"] = GAME.name
    assert [i[0] for i in addon._build_items(view, None)] == ["lost"]
    assert addon._unit_names(view, None, "T3") == ["test3"]
    assert open_room("test1") == {"FINISHED"}
    assert shown() == [("test1 (lost)", (0, 0, 0))], shown()
    room = addon._room("lost", "test1")
    me = addon._objects("room")[0].data
    assert len(me.polygons) == 5 and not me.validate(), "the mesh is not valid"
    assert (points() == room.positions["material"]).all()
    assert np.allclose(addon._box_on_show(), [f(0) * addon.SCALE for f in (points().min, points().max)])
    uv = np.zeros(2 * len(me.loops), "f")
    me.uv_layers["UV"].data.foreach_get("uv", uv)
    assert np.allclose(uv.reshape(-1, 3, 2), room.uv())
    assert (pixels() == room.atlas.image).all()
    assert [o["rewr_count"] for k in ("portal", "object") for o in addon._objects(k)] == [1, 2]
    which = addon._objects("object")[0].data.attributes["element"].data
    assert {room.elements[d.value].key for d in which} == {"object:77", "object:78"}


def test_realm():
    room = addon._room("lost", "test1")
    lamp = points("object")
    view.realm = "SPECTRAL"
    assert (points() == room.positions["spectral"]).all()
    colour = addon._objects("room")[0].data.color_attributes["Col"].data[0].color_srgb
    assert [round(c * 255) for c in colour[:3]] == room.colours["spectral"][0].tolist()
    moved = points("object") - lamp         # the gems of two lamps, then the second one's path
    assert not moved[:6].any() and (moved[6:12] == (0, 0, -15)).all() and not moved[12:].any(), moved
    boxes = points("group")
    assert (boxes.min(0) <= (1000, 0, 500)).all() and abs(boxes[:, 2].max() - 620) <= 5, boxes.max(0)
    view.realm = "MATERIAL"
    assert (points() == room.positions["material"]).all() and (points("object") == lamp).all()


def test_each_kind_has_its_marks():
    room = addon._room("lost", "test1")
    assert tuple(addon.KINDS) == addon._library("elements").KINDS
    for kind in addon.KINDS:
        want = {e.key for e in room.elements if e.kind == kind and (e.place or e.shape)}
        found = addon._objects(kind)
        assert bool(found) == bool(want), kind
        for o in found:
            me = o.data
            assert {room.elements[d.value].key for d in me.attributes["element"].data} == want, kind
            assert len(me.attributes["element"].data) == len(me.polygons) and not me.validate(), kind
    assert not addon._objects("event")
    assert bpy.data.collections["Rewraithed camkey"].hide_viewport and not bpy.data.collections["Rewraithed trigger"].hide_viewport
    path = points("campath")
    for key in rooms.PATHS[80]:
        assert (np.abs(path - key[1]).max(1) <= 1000 * addon.FIRST / 10).any()
    count = addon._counts(view)
    assert (count["event"], count["portal"], count["plan"], count["sound"]) == (2, 1, 2, 0), count


def select(target, **kw):
    return bpy.ops.rewr_view.select(target=target, **kw)


def picked():
    room, e = addon._picked(view)
    return room and (room.build, room.unit, e.key)


def test_select():
    assert picked() is None and view.row == -1 and not view.lines
    select("test1/event:1")
    assert picked() == ("lost", "test1", "event:1")
    assert view.items[view.row].key == "event:1" and view.items[view.row].links == 12, view.items[view.row].links
    assert view.lines[0].name == "event 1" and view.lines[2].name == "    trigger 8.CROSSED != 3"
    view.row = next(i for i, row in enumerate(view.items) if row.key == "campath:80")      # a click in the list
    assert picked()[2] == "campath:80" and view.lines[0].name == "event 1"                  # the first script that uses it
    select("test1/plan:1")
    assert picked()[2] == "plan:1" and not view.lines
    before = camera()
    select("test1/object:78", go=True)
    assert np.allclose(camera()[0], (0.3, 0.2, 0)) and camera() != before, camera()
    view.realm = "SPECTRAL"
    select("test1/object:78", go=True)
    assert np.allclose(camera()[0], (0.3, 0.2, -0.15)), camera()
    view.realm = "MATERIAL"
    select("test1/")
    assert picked() is None and view.row == -1


def test_a_link_to_another_room():
    select("test1/event:1")
    select("test2/portal:4", go=True)
    assert (view.open_unit, view.unit) == ("test2", "test2") and picked() == ("lost", "test2", "portal:4")
    assert view.items[view.row].key == "portal:4"
    select("test1/object:80")                                   # a script there knows only its number
    assert picked() == ("lost", "test1", "campath:80")
    select("test2/object:900")                                  # nothing there has it: the room opens
    assert view.open_unit == "test2" and picked() is None
    try:
        select("test8/event:1")
        raise AssertionError("no error")
    except RuntimeError as e:
        assert "test8" in str(e)
    select("test1/")
    assert view.open_unit == "test1"
    names = [addon._far_name(k) for k in ("test2/", "test2/trigger:-4", "test2/portal:4", "test2/object:900")]
    assert names == ["Room test2", "Room loaded in test2", "Doorway 4 in test2", "Object 900 in test2"], names


def test_isolate():
    select("test1/trigger:8")
    view.isolate = True
    assert all(bpy.data.collections["Rewraithed " + k].hide_viewport for k in kinds_of_test1())
    assert not bpy.data.collections["Rewraithed room"].hide_viewport
    names, _ = seen()
    assert sorted(n[4] for n in names) == ["test1/camkey:6~2", "test1/trigger:8"], names      # the links, whatever is off
    select("test1/")
    assert not view.isolate and not bpy.data.collections["Rewraithed trigger"].hide_viewport


def seen(size=(8000, 8000), rows=None):
    """The names of a view from above, 40 x 40 Blender units: 200 points for each."""
    matrix = [(1 / 20, 0, 0, 0), (0, 1 / 20, 0, 0), (0, 0, -1 / 100, 0), (0, 0, 0, 1)]
    shown = rows or [(addon._room(o["rewr_build"], o["rewr_unit"]), o.location) for o in addon._objects("room")]
    return addon._names(view, shown, matrix, *size, lambda text: (len(text), 2))


def test_names_in_the_view():
    select("test1/")
    names, lines = seen()
    keys = [n[4] for n in names]
    assert not lines and "test1/object:78" in keys and "test1/plan:1" in keys, keys
    assert not [k for k in keys if "event" in k or "camkey" in k or k == "test1/trigger:12"], keys       # no place, or off
    x, y, w, h, *_ = names[keys.index("test1/plan:2")]
    assert abs(x + w / 2 - 4080) < 0.1 and abs(y - 4168) < 0.1, (x, y)
    select("test1/event:1")
    names, lines = seen()
    assert (names[0][4], names[0][7]) == ("test1/event:1", 2)                   # the selected one first, then its links
    level = [n[7] for n in names]
    assert level == sorted(level, reverse=True) and level.count(1) >= 4, level
    assert len(lines) == 7 and len({a for a, _, _ in lines}) == 1, lines        # to each link with a place, from the event
    view.show_links = False
    assert not seen()[1]
    view.show_links = True
    view.show_names = False
    assert [n[4] for n in seen()[0]] == ["test1/event:1"]
    view.show_names = True
    view.show_plan = False
    assert not [n for n in seen()[0] if "plan" in n[4]]
    view.show_plan = True
    few = seen(size=(600, 600))[0]                                                # no name covers another
    assert 1 < len(few) < len(names)
    for i, a in enumerate(few):
        for b in few[:i]:
            assert a[0] >= b[0] + b[2] or b[0] >= a[0] + a[2] or a[1] >= b[1] + b[3] or b[1] >= a[1] + a[3], (a, b)
    room = addon._room("lost", "test1")
    select("test1/")
    crowd = [(room, (x, y, 0)) for x in range(-15, 15, 5) for y in range(-15, 15, 5)]
    assert len(seen(rows=crowd)[0]) == addon.LABELS_AT_ONCE
    matrix = [(1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, -1)]
    assert not addon._names(view, [(room, (0, 0, 0))], matrix, 99, 99, lambda text: (1, 1))[0]                  # behind the camera
    select("test1/")


def test_a_click_in_the_view():
    from mathutils import Vector
    bpy.context.view_layer.update()

    def hit(x, y, z, down=-1):
        return addon._hit(bpy.context, Vector((x, y, z)), Vector((0, 0, down)))
    view.show_object = view.show_plan = False
    bpy.context.view_layer.update()
    assert hit(0, -0.5, 9) == "", "through the user's own cube"
    bpy.data.objects.remove(bpy.data.objects["Cube"])
    bpy.context.view_layer.update()
    assert hit(0, -0.5, 9) == "test1/marker:79", hit(0, -0.5, 9)
    assert hit(0.4, 0.1, 9) == "", hit(0.4, 0.1, 9) + " through a roof"
    assert hit(0.6, 0.2, 9) == "test1/campath:80", hit(0.6, 0.2, 9)
    assert hit(8, 8, 9) == ""
    assert hit(0.4, 0.1, -9, 1) == "test1/trigger:8", "a floor that shows its back is not drawn"
    view.show_marker = False
    bpy.context.view_layer.update()
    assert hit(0, -0.5, 9) == ""
    view.show_marker = view.show_object = view.show_plan = True


def is_hidden(kind):
    return bpy.data.collections["Rewraithed " + kind].hide_viewport


def look_of(kind):
    """The places of a kind's points, and the opacity of its faces."""
    return points(kind).tolist(), [round(d.value, 4) for d in addon._objects(kind)[0].data.attributes["opacity"].data]


def test_walls_and_gates():
    open_room("test10")
    room = addon._room("lost", "test10")
    assert [(e.key, bool(e.weak)) for e in room.elements if e.weak or e.kind in addon.REALM_OF] == \
        [("climb:10", False), ("climb:12", True), ("gate:14", False)]
    assert {k: realm.lower() for k, realm in addon.REALM_OF.items()} == \
        {e.kind: e.realm for e in room.elements if e.realm != "both"}
    assert (addon._counts(view)["climb"], addon._counts(view)["gate"]) == (1, 1), "a floor counts"
    before = {k: look_of(k) for k in addon.REALM_OF}
    tint, tubes = addon.KINDS["climb"][2], len(addon.TUBE_FACES) * 4
    want = [tint] * 2 + [addon.FRAME] * tubes
    assert np.allclose(before["climb"][1], [x * by for by in (1, addon.WEAK) for x in want], atol=1e-4), before["climb"][1]
    assert len(before["climb"][0]) == 2 * (6 + 4 * 6)
    material = addon._objects("climb")[0].data.materials[0]
    assert len(addon._objects("climb")[0].data.materials) == 1 and material.use_backface_culling
    assert (is_hidden("climb"), is_hidden("gate")) == (False, True)
    view.realm = "SPECTRAL"
    assert (is_hidden("climb"), is_hidden("gate")) == (True, False)
    corner = lambda kind: points(kind)[0].tolist()          # noqa: E731
    assert corner("climb") == [200, -3, -20] and corner("gate")[0] == 160, (corner("climb"), corner("gate"))
    view.show_gate = False
    assert is_hidden("gate")
    view.show_gate = True
    view.realm = "MATERIAL"
    assert {k: look_of(k) for k in addon.REALM_OF} == before
    assert (is_hidden("climb"), is_hidden("gate")) == (False, True)


def test_the_names_of_walls():
    def names():
        return {n[4].split("/")[1] for n in seen()[0]}
    select("test10/")
    assert {"climb:10", "climb:12"} <= names() and "gate:14" not in names(), names()
    select("test10/gate:14")                        # what is selected has its name, also in the other realm
    assert "gate:14" in names()
    select("test10/group:6")
    view.isolate = True
    assert names() == {"group:6"}, names()
    view.realm = "SPECTRAL"
    assert names() == {"group:6", "gate:14"}, names()
    assert is_hidden("gate"), "isolated: the selection draws it"
    select("test10/climb:10")
    assert names() == {"climb:10"}, "the floor that it is linked to is of the other realm"
    view.realm = "MATERIAL"
    select("test10/")


def test_the_overlays_panel():
    def pale():
        rows, layout = [], MagicMock()
        layout.column().row = lambda **_: rows.append(MagicMock()) or rows[-1]
        addon.draw_overlays(layout, view)
        return [kind for kind, row in zip(addon.KINDS, rows) if not row.active]
    assert pale() == ["gate"], pale()
    view.realm = "SPECTRAL"
    assert pale() == ["climb"], pale()
    view.realm = "MATERIAL"


def test_a_click_on_a_wall():
    from mathutils import Vector

    def hit(x, y, z, way):
        bpy.context.view_layer.update()
        return addon._hit(bpy.context, Vector((x, y, z)), Vector((0, way, 0)))
    assert hit(4, -20, 4, 1) == "test10/climb:10"
    assert hit(4, 20, 4, -1) == "", hit(4, 20, 4, -1) + " from behind"
    assert hit(2, -20, 4, 1) == "test10/climb:10", "its frame"
    assert hit(3, 1, 1.5, 1) == "", "a gate is not there in the material realm"
    view.realm = "SPECTRAL"
    assert hit(4, -20, 4, 1) == ""
    assert hit(3, 1, 1.5, 1) == "test10/gate:14"
    assert hit(3, 20, 1.5, -1) == ""
    view.realm = "MATERIAL"


def drawn_marks(target, isolate=False):
    """[(kind of batch, how many faces, colour, opacity)] that the selection of an element draws."""
    select(target)
    view.isolate = isolate
    out, real = [], addon._draw_batch

    def batch(known, triangles, rgb, alpha, offset):
        out.append((known[4:], len(triangles()[1]), rgb, alpha))
    addon._draw_batch = batch
    try:
        addon._draw_selected(view, SimpleNamespace(local_view=None))
    finally:
        addon._draw_batch = real
        view.isolate = False
    return out


def test_a_selected_wall():
    tubes, lime, pink = len(addon.TUBE_FACES) * 4, addon.KINDS["climb"][1], addon.KINDS["gate"][1]
    own = [(("tint",), 2, addon.PICKED, addon.PICKED_TINT), (("frame",), tubes, addon.PICKED, addon.FRAME)]
    assert drawn_marks("test10/climb:10") == own
    assert drawn_marks("test10/gate:14") == own, "selected in the other realm"
    found = [x for x in drawn_marks("test10/climb:10", isolate=True) if x[1]]
    assert found == own + [(("climb", "tint"), 2, lime, addon.PICKED_TINT),
                           (("climb", "frame"), tubes, lime, addon.FRAME)], found
    assert not [x for x in drawn_marks("test10/group:6", isolate=True) if x[0][:1] == ("gate",)]
    view.realm = "SPECTRAL"
    found = [x for x in drawn_marks("test10/group:6", isolate=True) if x[1] and x[0]]
    assert [(x[0], x[2]) for x in found] == [(("gate", "tint"), pink), (("gate", "frame"), pink)], found
    view.realm = "MATERIAL"
    group = drawn_marks("test10/group:6")
    assert len(group) == 1 and group[0][3] == 0.55, group
    select("test10/")


def test_undo_with_walls():
    bpy.ops.ed.undo_push(message="Walls")
    view.realm = "SPECTRAL"
    bpy.ops.ed.undo_push(message="Realm")
    want = look_of("gate")
    open_room("test1")
    bpy.ops.ed.undo()
    v = scene_view()
    assert (v.open_unit, v.realm, is_hidden("climb"), is_hidden("gate")) == ("test10", "SPECTRAL", True, False)
    assert look_of("gate") == want
    bpy.ops.ed.undo()
    v = scene_view()
    assert (v.realm, is_hidden("climb"), is_hidden("gate")) == ("MATERIAL", False, True)
    open_room("test1")


def test_the_list():
    def rows():
        flags, _ = addon.REWR_VIEW_UL_elements.filter_items(type("ui", (), {"bitflag_filter_item": 1}), None, view, "items")
        return [row.key for row, on in zip(view.items, flags) if on]
    everything = rows()
    assert "event:1" in everything and "camkey:6" not in everything
    view.search = "LAMP"
    assert rows() == ["object:77", "object:78"]
    view.search = "80"
    assert rows() == ["campath:80"]
    view.search, view.show_object = "", False
    assert rows() == [k for k in everything if not k.startswith("object")]
    view.show_object = True


def test_the_rooms_behind_the_doorways():
    open_room("test9")
    assert addon._next_rooms(view) == ["test8", "test12"], addon._next_rooms(view)
    open_room("test1")


def test_undo():
    view.realm = "SPECTRAL"
    bpy.ops.ed.undo_push(message="Realm")
    open_room("test3")
    assert shown()[0][0] == "test3 (lost)"
    bpy.ops.ed.undo()
    v = scene_view()
    assert (v.open_unit, v.realm) == ("test1", "SPECTRAL"), (v.open_unit, v.realm)
    room = addon._room("lost", "test1")
    assert shown() == [("test1 (lost)", (0, 0, 0))]
    assert (points() == room.positions["spectral"]).all()
    assert (pixels() == room.atlas.image).all(), "undo lost the picture"
    v.realm = "MATERIAL"
    assert (points() == room.positions["material"]).all()
    bpy.ops.ed.undo_push(message="Realm back")


def test_neighbours():
    view.neighbours = 1
    assert bpy.ops.rewr_view.neighbours() == {"FINISHED"}
    assert [n for n, _ in shown()] == ["test1 (lost)", "test2 (lost)"]
    view.neighbours = 9
    bpy.ops.rewr_view.neighbours()
    want = [("test1 (lost)", (0, 0, 0)), ("test2 (lost)", (-5, 0.2, -0.06)), ("test3 (lost)", (-5, 9.2, -0.76))]
    assert shown() == want, shown()
    view.realm = "SPECTRAL"
    view.realm = "MATERIAL"
    assert [n for n, _ in shown()] == [n for n, _ in want]


def test_nothing_is_left_over():
    mine = bpy.data.objects.new("mine", bpy.data.meshes.new("mine"))
    bpy.data.collections[addon.ROOT].objects.link(mine)         # also when it is among the viewer's own
    for unit in ("test1", "test2", "test1", "test4"):
        open_room(unit)
    assert "mine" in bpy.data.objects, "an object of the user is gone"
    assert [i.name for i in bpy.data.images if "(lost)" in i.name] == ["test4 (lost)"]
    assert sorted(m.name for m in bpy.data.meshes if "(lost)" in m.name) == \
        sorted(["test4 (lost)"] + ["test4 (lost) " + k for k in kinds_of_test1()])
    assert len([m for m in bpy.data.materials if "(lost)" in m.name]) == 1


def test_filters():
    bpy.data.collections.remove(bpy.data.collections["Rewraithed portal"])
    view.show_portal = False                    # before there is anything to hide
    open_room("test2")
    assert bpy.data.collections["Rewraithed portal"].hide_viewport
    bpy.data.collections.remove(bpy.data.collections["Rewraithed object"])
    view.show_object, view.neighbours = False, 1
    open_room("test5")                          # has no objects, its neighbour has
    assert "Rewraithed object" not in bpy.data.collections
    bpy.ops.rewr_view.neighbours()
    assert bpy.data.collections["Rewraithed object"].hide_viewport
    view.show_object = True
    assert bpy.data.collections["Rewraithed portal"].hide_viewport
    assert not bpy.data.collections["Rewraithed object"].hide_viewport
    open_room("test1")
    assert bpy.data.collections["Rewraithed portal"].hide_viewport
    view.show_portal = True


def test_a_room_that_is_not_there():
    before = shown()
    try:
        open_room("test8")
        raise AssertionError("no error")
    except RuntimeError as e:
        assert "test8" in str(e)
    assert shown() == before and view.open_unit == "test1"


def test_a_file_that_changes():
    add_unit("test4", door=1, to="test8,1")
    open_room("test4")
    add_unit("test4", door=1, to="test8,1", intros=rooms.INTROS[:1])
    addon._forget()
    try:
        addon._set_realm("spectral")
        raise AssertionError("no error")
    except addon.ViewError as e:
        assert "test4" in str(e)
    assert bpy.ops.rewr_view.reload() == {"FINISHED"}
    assert [o["rewr_count"] for o in addon._objects("object")] == [1]
    view.realm = "SPECTRAL"
    view.realm = "MATERIAL"
    open_room("test1")


def room_colours():
    data = addon._objects("room")[0].data.color_attributes["Col"].data
    out = np.zeros(4 * len(data), "f")
    data.foreach_get("color_srgb", out)
    return np.round(out.reshape(-1, 4)[:, :3] * 255).astype(int).tolist()


def sky():
    """The background colour, as a screen shows it, or None without the add-on's world."""
    world = bpy.context.scene.world
    if not world or not world.get(addon.MARK):
        return None
    node = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    return tuple(round(c ** (1 / 2.2) * 255) for c in node.inputs[0].default_value[:3])


def shows_world():
    return {s.shading.use_scene_world for s in addon._spaces()}


def test_the_time_of_day():
    daylight, users = addon._library("daylight"), bpy.context.scene.world.name
    open_room("test11")
    room = addon._room("lost", "test11")
    own = room.colours["material"].tolist()
    view.hour = 6.5
    assert room_colours() == own and sky() is None, "the time of day is off"
    view.clock = True
    assert room_colours() == daylight.colours(room, "material", 390).tolist() != own
    assert sky() == rooms.DAY_BACKGROUND[1] and shows_world() == {True}, (sky(), shows_world())
    bpy.data.orphans_purge(do_recursive=True)           # as the level editor does, and Blender when it saves
    view.hour = 24
    assert room_colours() == daylight.colours(room, "material", 0).tolist() and sky() == rooms.DAY_BACKGROUND[0]
    view.realm = "SPECTRAL"
    assert room_colours() == room.colours["spectral"].tolist() and sky() == rooms.SPECTRAL_BACKGROUND
    view.realm = "MATERIAL"
    assert room_colours() == daylight.colours(room, "material", 0).tolist(), "back in the material realm it is noon"
    open_room("test12")
    room = addon._room("lost", "test12")
    assert room_colours() == daylight.colours(room, "material", 0).tolist() != room.colours["material"].tolist()
    assert sky() == rooms.BACKGROUND
    bpy.ops.ed.undo_push(message="Night")
    v = scene_view()
    v.clock = False
    assert room_colours() == room.colours["material"].tolist()
    assert (bpy.context.scene.world.name, shows_world()) == (users, {False}), "the user's own world is not back"
    assert not [w for w in bpy.data.worlds if w.get(addon.MARK)]
    bpy.ops.ed.undo_push(message="Off")
    bpy.ops.ed.undo()
    v = scene_view()
    assert v.clock and sky() == rooms.BACKGROUND and shows_world() == {True}
    bpy.ops.ed.redo()
    v = scene_view()
    assert not v.clock and sky() is None and shows_world() == {False}


def test_the_time_of_day_without_a_world():
    users, bpy.context.scene.world = bpy.context.scene.world, None
    view.clock = True
    assert sky() == rooms.BACKGROUND
    view.clock = False
    assert bpy.context.scene.world is None
    bpy.context.scene.world = users


def test_the_time_of_day_of_joined_rooms():
    open_room("test11")
    view.clock, view.hour = True, 0
    bpy.ops.rewr_view.neighbours()
    assert sky() == rooms.DAY_BACKGROUND[0]
    open_room("test1")
    assert sky() == rooms.BACKGROUND
    addon._close_room(view)
    assert sky() is None and not addon._objects() and not view.items and view.open_unit == "", "something is left"
    view.clock, view.hour = False, 12
    open_room("test1")


def test_the_brightness_of_the_game():
    """128 leaves a texel as it is, and 64 makes its number on the screen half as big."""
    material = addon._objects("room")[0].data.materials[0]
    factor, = (n.inputs[3].default_value for n in material.node_tree.nodes if n.type == "VECT_MATH" and n.operation == "SCALE")
    for number, want in ((128, 1), (64, 0.5)):
        got = ((number / 255) ** 2.2 * factor) ** (1 / 2.2)
        assert abs(got - want) < 0.01, (number, got)


def test_a_room_that_changed_on_the_disk():
    open_room("test11")
    key = next(k for k, room in addon._ROOMS.items() if room.unit == "test11")
    was = addon._ROOMS[key]
    addon._ROOMS[key] = replace(was, vertex=was.vertex[:-1])
    try:
        for change in (lambda: addon._set_time_of_day(view), lambda: addon._set_realm("spectral")):
            try:
                change()
                raise AssertionError("other vertices went into the mesh")
            except addon.ViewError as e:
                assert "test11 has changed" in str(e), e
    finally:
        addon._ROOMS[key] = was
    open_room("test1")


def test_music_and_light():
    def texts(f, unit):
        open_room(unit)
        return drawn(f, view, addon._known("lost", unit))
    music = texts(addon.draw_music, "test1")
    assert music == ["Pillars and Tombs (pl)", "Mood", "Suspense", "Flags", "Glyph room", "0x800"], music
    music = texts(addon.draw_music, "test11")
    assert music[2:] == ["Combat", "Flags", "Outdoors", "Always day"], music
    music = texts(addon.draw_music, "test12")
    assert music == ["No music of its own", "Mood", "Calm", "Flags", "None"], music
    lights = texts(addon.draw_lights, "test1")
    assert lights == ["Lights, material realm", "Raziel", "From east", "100 0 0", "From south, 45\u00b0 up", "0 50 10", "Off", "0 0 0",
                      "Group 0: lamp #2", "From above", "20 40 60", "From north-west, 53\u00b0 up", "1 2 3", "Off", "0 0 0",
                      "Group 1: lamp #1", *("From east", "100 0 0", "From south, 45\u00b0 up", "0 50 10", "Off", "0 0 0")], lights
    view.realm = "SPECTRAL"
    lights = [x for x in drawn(addon.draw_lights, view, addon._known("lost", "test1")) if x[:5] == "Group"]
    assert lights == ["Group 0: lamp #1", "Group 3: lamp #2"], lights
    lights = [x for x in texts(addon.draw_lights, "test12") if x[:5] in ("Group", "Razie")]
    assert lights == ["Raziel: the light of group 0", "Group 0: lamp #1, as in the material realm", "Group 3: lamp #2"], lights
    view.realm = "MATERIAL"
    clock = {u: texts(addon.draw_clock, u)[-1] for u in ("test1", "test11", "test12")}
    assert list(clock.values()) == ["This room does not follow the clock", "In the game only with -uncut",
                                    "Only its sunbeams follow the clock"], clock
    view.clock, view.hour = True, 18.25
    assert drawn(addon.draw_clock, view, addon._known("lost", "test12"))[0] == "18:15, dusk"
    view.hour = 24
    assert drawn(addon.draw_clock, view, addon._known("lost", "test12"))[0] == "0:00, night"
    view.clock, view.hour = False, 12
    assert [addon._from_where(*way) for way in ((0, 0, -5), (-9, -9, -1), (0, 0, 0), (9, 9, 0), (9, -9, 0), (-9, 0, 0), (0, 9, 0))] == \
        ["below", "south-west, 4\u00b0 down", "nowhere", "north-east", "south-east", "west", "north"]
    open_room("test1")


def test_the_events_that_change_the_music():
    room = addon._known("lost", "test1")
    event = next(e for e in room.elements if e.kind == "event")
    was, event.script = event.script, event.script + "\n    GAME.SETMUSICMODIFIER = 13"
    try:
        assert drawn(addon.draw_music, view, room)[-2:] == ["Events that change it", event.label]
    finally:
        event.script = was


def test_the_e3_demo_as_a_version():
    """It is the first in the list, and never the choice of a new scene."""
    sources = addon._library("sources")
    known, builds = dict(addon._ITEMS), sources.builds
    try:
        for names, zero in ((["e3", "remaster"], "remaster"), (["e3", "1999-02-04", "retail", "remaster"], "retail")):
            sources.builds = lambda *_, names=names: names
            addon._ITEMS.clear()
            items = addon._build_items(view, None)
            assert [i[0] for i in items] == names and next(i[0] for i in items if i[3] == 0) == zero, items
            assert items[0] == ("e3", "E3 Demo", "", 5), items[0]       # as in a saved file
    finally:
        sources.builds = builds
        addon._ITEMS.clear()
        addon._ITEMS.update(known)


def test_the_button_needs_the_level_editor():
    assert not bpy.ops.rewr_view.edit.poll() and "add-on" in addon._why_not_edit(view)


def test_saved_file():
    path = os.path.join(GAME.name, "saved.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    addon._forget()
    bpy.ops.wm.open_mainfile(filepath=path)
    v = scene_view()
    assert (pixels() == addon._room("lost", "test1").atlas.image).all()
    v.realm = "SPECTRAL"
    assert (points() == addon._room("lost", "test1").positions["spectral"]).all()


# --- versions of a room: another game folder, with four discs ---

MOVED = (300, -40, 7)
HIGHER = [(*v[:2], 95) if i == 4 else v for i, v in enumerate(rooms.VERTICES)]     # another place for a corner of 4 faces
VERSIONS = "1999-02-04 1999-04-14 1999-07-14 retail= -lost"


def disc(*where, flat=False, date=(1999, 7, 14), **units):
    path = os.path.join(GAME.name, "discs", *where)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(flat_image({"\\kain2\\area\\test\\bin\\%s.drm" % u: d for u, d in units.items()}) if flat else image(units, date))


def versions():
    """test1 in five builds. February: moved, april: another shape and one lamp less, july and retail: the same."""
    global view
    second = dict(name="test2", door=4, to="test1,3", at=(500, -20, 6))
    late = dict(test1=rooms.drm("test1"), test2=rooms.drm(**second))
    disc("proto", "a", "game.img", flat=True, test1=rooms.drm("test1", build="february", move=MOVED),
         test2=rooms.drm(**{**second, "at": (900, 0, 0)}, build="february"))
    disc("proto", "b", "game.bin", date=(1999, 4, 14), test1=rooms.drm("test1", build="april", vertices=HIGHER, intros=rooms.INTROS[1:]))
    disc("proto", "c", "game.bin", **late)
    disc("disc", "game.bin", **late)
    folder = os.path.join(GAME.name, "discs", "lost", "kain2", "area", "test", "bin")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "test7.drm"), "wb") as f:
        f.write(rooms.drm("test7"))
    open(os.path.join(GAME.name, "discs", "lost", "index.txt"), "w").close()
    os.environ["REWRAITHED_GAME"] = os.path.join(GAME.name, "discs")
    addon._forget()
    view = bpy.context.scene.rewr_viewer
    view.build = "retail"
    view.realm = "MATERIAL"


def show(what, value):
    result = bpy.ops.rewr_view.show(what=what, value=value)
    bpy.ops.ed.undo_push(message=value)
    return result


def refused(f, *a, **kw):
    try:
        f(*a, **kw)
    except RuntimeError as e:
        return str(e)
    raise AssertionError("no error")


def in_scene(kind="room"):
    """The places of a kind's points in the scene, in game units: {object: rows}."""
    return {o.name: places(o, o.location) for o in addon._objects(kind)}


def changed(kind):
    return [(c.kind, c.element.key) for c in addon._changes(view)[1] if c.element.kind == kind]


def space():
    """The first 3D view."""
    return next(a for a in bpy.context.window_manager.windows[0].screen.areas if a.type == "VIEW_3D").spaces.active


def camera():
    region = space().region_3d
    return tuple(region.view_location), region.view_distance


def false_context(workspace):
    """What a panel's poll() needs."""
    return type("Context", (), {"workspace": workspace, "scene": bpy.context.scene})()


def test_which_versions_there_are():
    versions()
    assert [i[0] for i in addon._build_items(view, None)] == ["1999-02-04", "1999-04-14", "1999-07-14", "retail", "lost"]
    assert next(i[3] for i in addon._build_items(view, None) if i[0] == "retail") == 0
    open_room("test1")
    assert (view.versions, view.open_build, view.mode) == (VERSIONS, "retail", "LEVEL"), view.versions
    pair = addon._pair
    assert pair(VERSIONS, "retail") == ("1999-04-14", "retail")              # july has the same files
    assert pair(VERSIONS, "1999-04-14") == ("1999-02-04", "1999-04-14")
    assert pair(VERSIONS, "1999-02-04") == ("1999-04-14", "1999-02-04")
    assert pair(VERSIONS, "retail", "1999-02-04") == ("1999-02-04", "retail")
    assert pair(VERSIONS, "retail", "lost") == ("1999-04-14", "retail")
    assert pair("1999-07-14 retail=", "retail") == ("1999-07-14", "retail") and pair("1999-07-14 -lost", "1999-07-14") is None


def test_uncut_as_a_version():
    """Its place and its number, and that Compare takes it only when a person did."""
    versions()
    root = os.path.join(GAME.name, "discs", "uncut")
    folder = os.path.join(root, "kain2", "area", "test", "bin")
    os.makedirs(folder)
    with open(os.path.join(folder, "test1.drm"), "wb") as f:
        f.write(rooms.drm("test1", vertices=HIGHER))
    open(os.path.join(root, "index.txt"), "w").close()
    addon._forget()
    try:
        items = addon._build_items(view, None)
        assert [i[0] for i in items] == ["1999-02-04", "1999-04-14", "1999-07-14", "retail", "uncut", "lost"]
        assert {i[0]: i[3] for i in items}["uncut"] == 4 and {i[0]: i[3] for i in items}["lost"] == 2    # as in a saved file
        assert (addon._label("uncut"), addon._short("uncut")) == ("Uncut", "Uncut")
        open_room("test2")
        assert view.versions.split()[3:] == ["retail=", "uncut=", "-lost"], view.versions
        open_room("test1")
        assert view.versions.split()[3:] == ["retail=", "uncut", "-lost"], view.versions
        show("open_build", "uncut")
        show("mode", "COMPARE")
        assert (view.first, view.second) == ("retail", "uncut"), (view.first, view.second)
        show("first", "1999-04-14")         # what the next tests find is there without Uncut
        show("second", "retail")
        show("mode", "LEVEL")
    finally:
        shutil.rmtree(root)
        addon._forget()
        open_room("test1")
    pair = addon._pair
    assert pair("1999-07-14 retail uncut lost", "lost") == ("retail", "lost")
    assert pair("1999-07-14 retail uncut lost=", "lost") == ("retail", "lost")      # the same as Uncut, so not as Retail
    assert pair("1999-07-14 retail= uncut", "retail") == ("1999-07-14", "retail")
    assert pair("retail uncut lost", "retail") == ("lost", "retail") and pair("retail uncut", "retail") == ("uncut", "retail")
    assert pair("1999-07-14 retail uncut lost", "lost", "uncut") == ("uncut", "lost")
    assert pair("1999-07-14 retail= lost", "retail") == ("lost", "retail")          # a newer one with other files


def test_names_of_versions():
    assert addon._build_items(view, None)[0][:2] == ("1999-02-04", "Feb 4, 1999")
    assert [addon._short(b) for b in ("1999-02-04", "retail", "lost")] == ["Feb 99", "Retail", "Lost Levels"]
    items = addon._ITEMS[addon._game_dir()]
    items.append(("1999-02-16", "Feb 16, 1999", "", 19990216))      # two in one month: the day tells them apart
    assert [addon._short(b) for b in ("1999-02-04", "1999-02-16", "1999-04-14")] == ["Feb 4", "Feb 16", "Apr 99"]
    items.pop()
    assert len({i[3] for i in items}) == len(items)


def test_the_next_version():
    room, before = addon._room("retail", "test1"), camera()
    view.show_object = False
    view.realm = "SPECTRAL"
    show("open_build", "1999-02-04")
    assert (view.open_build, view.build, view.realm) == ("1999-02-04", "1999-02-04", "SPECTRAL")
    assert (in_scene()["test1 (1999-02-04)"] == room.positions["spectral"]).all(), "the common walls are not at one place"
    assert (points() == room.positions["spectral"] + MOVED).all()
    assert (points("object")[:6] - points("object")[:6].min(0)).any() and bpy.data.collections["Rewraithed object"].hide_viewport
    assert camera() == before, "the view has moved"
    view.realm, view.show_object = "MATERIAL", True
    seen = []
    for by in (1, 1, 1, 1, -1, -1):
        bpy.ops.rewr_view.step(by=by)
        seen.append(view.open_build)
    assert seen == ["1999-04-14", "1999-07-14", "retail", "1999-02-04", "retail", "1999-07-14"], seen
    assert "lost" in refused(show, "open_build", "lost") and view.open_build == "1999-07-14"
    assert "nothing" in refused(show, "nothing", "1999-07-14")
    assert (in_scene()["test1 (1999-07-14)"] == room.positions["material"]).all()


def test_the_same_thing_stays_selected():
    show("open_build", "retail")
    for target, others in (("campath:80", ["campath:80"] * 2), ("object:77", ["object:77", ""]), ("event:1", ["event:1"] * 2)):
        for build, want in zip(("1999-02-04", "1999-04-14"), others):
            show("open_build", "retail")
            select("test1/" + target, go=True)
            show("open_build", build)
            assert view.selected == ("test1/" + want if want else ""), (target, build, view.selected)
            assert (view.items[view.row].key if view.row >= 0 else "") == want
    show("open_build", "retail")
    select("test1/event:1")
    open_room("test2")
    assert view.selected == "" and not view.lines
    open_room("test1")


def test_undo_of_a_version():
    show("open_build", "retail")
    show("open_build", "1999-02-04")
    bpy.ops.ed.undo()
    v = scene_view()
    assert v.open_build == "retail" and list(in_scene()) == ["test1 (retail)"], (v.open_build, list(in_scene()))
    v.realm = "SPECTRAL"
    v.realm = "MATERIAL"


def test_neighbours_of_another_version():
    view.neighbours = 5
    bpy.ops.rewr_view.neighbours()
    assert list(in_scene()) == ["test1 (retail)", "test2 (retail)"]
    show("open_build", "1999-02-04")
    found = in_scene()
    assert list(found) == ["test1 (1999-02-04)", "test2 (1999-02-04)"], list(found)
    assert (found["test1 (1999-02-04)"] == addon._room("retail", "test1").positions["material"]).all(), "the room has jumped"
    door = lambda points: points[points[:, 0].argsort(kind="stable")]          # noqa: E731
    doors = in_scene("portal")
    a, b = (door(doors["%s (1999-02-04) portal" % u]) for u in ("test1", "test2"))
    assert (a == b).all(), "the doorways do not meet"
    show("open_build", "1999-04-14")
    assert list(in_scene()) == ["test1 (1999-04-14)"]                                # there is no test2
    show("open_build", "retail")
    assert len(in_scene()) == 2
    open_room("test1")
    assert len(in_scene()) == 1


def test_overlay():
    show("open_build", "retail")
    show("mode", "COMPARE")
    assert (view.first, view.second, view.compare_view) == ("1999-04-14", "retail", "OVERLAY")
    count = lambda: {o.name: o["rewr_count"] for o in addon._objects("overlay")}        # noqa: E731
    assert count() == {"test1 same": 2, "test1 removed": 4, "test1 new": 4}, count()
    assert [len(o.data.polygons) for o in addon._objects("overlay")] == [2, 4, 4]
    assert not addon._objects("room") and not addon._objects("portal")
    assert changed("object") == [("added", "object:77")], changed("object")
    event = next(c for c in addon._changes(view)[1] if c.element.key == "event:1")
    assert "- object 77 (not found).POSITION.Z = (object 77 (not found).POSITION.Z + 57) * 23" in event.what
    show("first", "1999-02-04")
    assert count() == {"test1 same": 6, "test1 removed": 0, "test1 new": 0}, count()
    places = in_scene("overlay")
    assert (places["test1 removed"] == places["test1 same"]).all(), "the first version is not at the second one's place"
    assert tuple(addon._changes(view)[0].move) == tuple(-c for c in MOVED)
    view.realm = "SPECTRAL"
    assert addon._changes(view) and (in_scene("overlay")["test1 same"] == addon._room("retail", "test1").positions["spectral"]).all()
    view.realm = "MATERIAL"
    show("second", "1999-02-04")                                                          # it was "from": they change places
    assert (view.first, view.second) == ("retail", "1999-02-04")
    assert (in_scene("overlay")["test1 same"] == addon._room("retail", "test1").positions["material"]).all()
    assert "neighbours" in refused(bpy.ops.rewr_view.neighbours).lower()


def test_one_at_a_time():
    show("compare_view", "TOGGLE")
    show("first", "1999-04-14")
    show("second", "retail")
    assert list(in_scene()) == ["test1 (retail)"]
    bpy.ops.rewr_view.step(by=1)
    assert list(in_scene()) == ["test1 (1999-04-14)"] and view.shown == "first"
    view.realm = "SPECTRAL"
    assert addon._changes(view)
    view.realm = "MATERIAL"
    show("mode", "LEVEL")
    assert view.open_build == "1999-04-14"                   # what was on show stays on show
    show("mode", "COMPARE")
    assert (view.first, view.second, view.shown) == ("1999-02-04", "1999-04-14", "second"), (view.first, view.second)


def test_side_by_side():
    show("first", "1999-02-04")
    show("second", "retail")
    show("compare_view", "SIDE")
    assert [(o.name, o["rewr_side"]) for o in addon._objects("room")] == [("test1 (1999-02-04)", "first"), ("test1 (retail)", "second")]
    places = in_scene()
    assert (places["test1 (1999-02-04)"] == places["test1 (retail)"]).all()
    assert len(addon._objects("portal")) == 2
    select("test1/plan:2")
    room = addon._room("1999-02-04", "test1")
    names = addon._names(view, [(room, addon._objects("room")[0].location)], np.eye(4) * (0.01, 0.01, 0.01, 1), 999, 999, lambda text: (1, 1))[0]
    assert names[0][4:8] == ("test1/plan:2", "Plan marker 2", "plan", 2), names[0]       # the other view has it selected too
    addon._after_undo()                                 # there is no window to change here: view.py does that


def test_go_to_a_change():
    show("second", "1999-04-14")
    show("first", "retail")
    change = addon._changes(view)[1]
    lamp = [(c.kind, c.element.key) for c in change].index(("removed", "object:77"))
    space().region_3d.view_distance = 900
    bpy.ops.rewr_view.go(index=lamp)
    place = np.array(change[lamp].element.place) * addon.SCALE
    assert np.allclose(bpy.context.scene.cursor.location, place) and np.allclose(camera()[0], place)
    assert camera()[1] <= addon.NEAR
    show("first", "1999-02-04")                           # the places are retail's: february's lamp was moved to them
    lamp = [(c.kind, c.element.key) for c in addon._changes(view)[1]].index(("removed", "object:77"))
    bpy.ops.rewr_view.go(index=lamp)
    assert np.allclose(bpy.context.scene.cursor.location, place)
    assert bpy.ops.rewr_view.go(index=99) == {"CANCELLED"}


# --- the workspace "Viewer". Its window is made only where there is one: here a workspace is marked as ours ---

POLLS = {}          # Blender's own panels in the columns -> their poll, before the add-on changed it


def panels(context):
    return [p for p in bpy.types.Panel.__subclasses__() if getattr(p, "bl_space_type", "") == "PROPERTIES"
            and getattr(p, "bl_context", "") == context and p.__module__ != addon.__name__]


def script():
    return next((t.as_string() for t in bpy.data.texts if t.get(addon.MARK)), None)


def test_the_script_as_text():
    show("mode", "LEVEL")
    show("open_build", "retail")
    select("test1/event:1")
    assert script() is None, "a text without the window that shows it"
    bpy.context.workspace[addon.MARK] = True
    own = bpy.data.texts.new(addon.TEXT)                        # one of the user's, with the same name
    own.write("mine")
    select("test1/event:1")
    whole = addon._picked(view)[1].script
    assert script() == whole, script()
    select("test1/campath:80")
    assert script() == "Event 1 uses it\n\n" + whole, script()
    select("test1/plan:1")
    assert script() == "No script uses it"
    select("test1/")
    assert script() == "Pick an event, or what it uses"
    unit, view.open_unit = view.open_unit, ""
    assert addon._script_text(view) == "Open a room: on the left, in Maps"
    view.open_unit = unit
    select("test1/event:1")
    show("mode", "COMPARE")
    show("compare_view", "TOGGLE")
    show("second", "retail")
    show("first", "1999-04-14")
    lines = script().split("\n")
    change = next(c for c in addon._changes(view)[1] if c.element.key == "event:1")
    assert lines[:2] == ["event 1: Apr 99 to Retail", ""] and lines[2:] == change.what, lines
    assert {x[:2] for x in lines[2:]} == {"- ", "+ "}
    bpy.ops.rewr_view.step(by=1)                                # the other one of the two: the same lines
    assert view.shown == "first" and script().split("\n") == lines
    twin = change.first.key, change.second.key
    change.second.key = "event:other"                           # an event that has another number in the other version
    try:
        assert addon._script_text(view).split("\n") == lines
    finally:
        change.first.key, change.second.key = twin
    show("first", "1999-07-14")
    assert script() == "event 1: the same in Jul 99 and Retail\n\n" + whole, script()
    assert own.as_string() == "mine"


def test_a_script_that_only_one_version_has():
    show("first", "1999-04-14")
    show("compare_view", "OVERLAY")
    event = addon._library("elements").find(addon._room("retail", "test1").elements, "event:1")
    change = addon._library("compare").Change
    body = event.script.split("\n")
    gone = addon._script_text(view, change("removed", event, None)).split("\n")
    assert gone[0] == "event 1: only in Apr 99" and gone[2:] == ["- " + x for x in body], gone
    new = addon._script_text(view, change("added", None, event)).split("\n")
    assert new[0] == "event 1: only in Retail" and new[2:] == ["+ " + x for x in body], new
    lamp = [(c.kind, c.element.key) for c in addon._changes(view)[1]].index(("added", "object:77"))
    select("test1/")
    bpy.ops.rewr_view.go(index=lamp)
    assert view.selected == "test1/object:77"
    show("first", "retail")
    show("second", "1999-04-14")
    lamp = [(c.kind, c.element.key) for c in addon._changes(view)[1]].index(("removed", "object:77"))
    select("test1/event:1")
    bpy.ops.rewr_view.go(index=lamp)
    assert view.selected == "", "something else stays selected"
    show("compare_view", "TOGGLE")
    show("shown", "first")
    bpy.ops.rewr_view.go(index=lamp)
    assert view.selected == "test1/object:77", "it is on show, and not selected"


def test_the_panels_of_the_columns():
    context, away = false_context(bpy.context.workspace), false_context(None)
    before = {p: p.__dict__.get("poll") for c in addon.COLUMNS for p in panels(c)}
    POLLS.update(before)
    assert len(before) > 40, len(before)
    addon._hide_panels()
    addon._hide_panels()                                        # a second time changes nothing
    assert not [p.__name__ for p in before if p.poll(context)], "Blender's own panels are in the columns"
    bpy.context.workspace[addon.MARK] = False
    old = [p for p in before if p.__name__ == "RENDER_PT_format"]
    assert all(p.poll(bpy.context) for p in old) and old, "a panel of Blender is gone from the other workspaces"
    bpy.context.workspace[addon.MARK] = True
    mine = {c: [p for p in addon.PANELS if p.bl_space_type == "PROPERTIES" and p.bl_context == c] for c in addon.COLUMNS}
    names = lambda c, at: [p.bl_label for p in mine[c] if p.poll(at)]           # noqa: E731
    left, right = addon.COLUMNS
    show("mode", "LEVEL")
    select("test1/event:1")
    assert (names(left, context), names(right, context)) == \
        (["Rewraithed Viewer", "Maps", "Overlays", "Elements"], ["Inspector", "Linked to", "Music and Light"]), names(left, context)
    assert not names(left, away) + names(right, away)
    show("mode", "COMPARE")
    show("compare_view", "OVERLAY")
    assert names(right, context) == ["What changed", "Music and Light"], names(right, context)
    show("compare_view", "TOGGLE")
    assert names(right, context) == ["What changed", "Inspector", "Linked to", "Music and Light"], names(right, context)
    addon._show_panels()
    assert {p: p.__dict__.get("poll") for p in before} == before, "a panel is not as it was"
    addon._hide_panels()                                        # unregister() has to put them back too


def test_the_layout_button_needs_a_window():
    window = type("Context", (), {"window": 1, "workspace": None})()
    assert not addon.REWR_VIEW_OT_window.poll(window), "window operations never end in a Blender without one"


def test_another_room_while_comparing():
    show("compare_view", "OVERLAY")
    show("first", "1999-02-04")
    show("second", "1999-07-14")
    view.build = "1999-07-14"
    open_room("test2")
    assert (view.mode, view.first, view.second) == ("COMPARE", "1999-02-04", "1999-07-14")
    show("first", "1999-02-04")
    open_room("test1")
    show("second", "1999-04-14")
    view.build = "retail"
    open_room("test2")                                  # april does not have it
    assert (view.mode, view.first, view.second) == ("COMPARE", "1999-02-04", "retail"), (view.first, view.second)
    view.build = "lost"
    open_room("test7")
    assert (view.mode, view.versions) == ("LEVEL", "-1999-02-04 -1999-04-14 -1999-07-14 -retail lost")
    assert "Only one version" in refused(show, "mode", "COMPARE")


def test_nothing_of_a_comparison_is_left_over():
    view.build = "retail"
    open_room("test1")
    show("mode", "COMPARE")
    show("second", "retail")
    for value in addon.VIEWS:
        show("compare_view", value)
        show("mode", "COMPARE")
    show("mode", "LEVEL")
    assert not addon._objects("overlay")
    names = [d.name for kind in (bpy.data.meshes, bpy.data.images, bpy.data.materials) for d in kind
             if d.name.startswith("test") and "(lost)" not in d.name]       # those are of the tests before
    assert sorted(names) == sorted(["test1 (retail)"] * 2 + ["test1 (retail) " + k for k in kinds_of_test1()]), names
    assert not [m for m in bpy.data.materials if m.name.endswith("faces")]


# --- the Maps tab ---

def maps():
    """What the tab lists: [(area, [rooms])]."""
    groups, problem = addon._maps(view)
    assert problem == "", problem
    return [(name, [u for _, units in codes for u in units]) for name, codes in groups]


def test_the_list_of_maps():
    addon._forget()
    view.build, view.map_search = "retail", ""
    assert addon._maps(view) == ([], "Reading the list...")         # draw() must not read a disc
    addon._read_maps()
    assert maps() == [("test", ["test1", "test2"])], maps()
    view.build = "lost"
    assert addon._maps(view)[1] == "Reading the list..."            # each version has its own
    addon._read_maps()
    assert maps() == [("Other rooms", ["test7"])], maps()
    view.build, view.map_search = "retail", "t2"
    assert maps() == [("test", ["test2"])]
    view.map_search = ""


def test_open_from_the_list():
    assert bpy.ops.rewr_view.open(unit="test2") == {"FINISHED"}
    assert (view.unit, view.open_unit, view.open_build) == ("test2", "test2", "retail")
    assert addon._next_rooms(view) == ["test1"]
    open_room("test1")
    assert addon._next_rooms(view) == ["test2"]
    assert "test9" in refused(bpy.ops.rewr_view.open, unit="test9")
    assert (view.unit, view.open_unit) == ("test1", "test1"), "a room that is not there took the place of the open one"


def test_a_list_that_cannot_be_read():
    game, os.environ["REWRAITHED_GAME"] = os.environ["REWRAITHED_GAME"], GAME.name + "/nowhere"
    addon._forget()
    addon._maps(view)
    addon._read_maps()
    assert "retail" in addon._maps(view)[1] and addon._maps(view)[0] == []
    os.environ["REWRAITHED_GAME"] = game
    addon._forget()


# --- the map: another game, with two areas (invented rooms: no disc has these numbers) ---

AT = {"city209": (0, 0, 0), "city210": (-500, 0, 0), "mrlock202": (-500, 700, 0), "test1": (0, 300, 0)}      # by their doorways


def map_game():
    global view
    doors = dict(city209=[(1, "city210,1", (0, 0, 0)), (4, "test1,4", (0, 0, 0))],
                 city210=[(1, "city209,1", (500, 0, 0)), (2, "mrlock202,1", (0, 0, 0))],
                 mrlock202=[(1, "city210,2", (0, -700, 0)), (2, "test1,1", (0, 0, 0))],
                 test1=[(1, "mrlock202,2", (-500, 0, -40)), (4, "city209,4", (0, -300, 0))], test8=[])
    for build, units in (("lost", doors), ("mods", ("city209", "city210"))):
        for unit in units:
            folder = os.path.join(GAME.name, "map", build, "kain2", "area", unit.rstrip("0123456789"), "bin")
            os.makedirs(folder, exist_ok=True)
            # the last one has a face less to draw
            faces = [(0, 1, 1, 4) if unit == "test8" and f == (0, 1, 4, 4) else f for f in rooms.FACES]
            for ext, data in (("drm", rooms.drm(unit, record=False, more=doors[unit], faces=faces)), ("crm", rooms.crm())):
                with open(os.path.join(folder, unit + "." + ext), "wb") as f:
                    f.write(data)
    with open(os.path.join(GAME.name, "map", "lost", "kain2", "area", "test", "bin", "test9.drm"), "wb") as f:
        f.write(b"broken")
    open(os.path.join(GAME.name, "map", "lost", "index.txt"), "w").close()
    path = os.path.join(GAME.name, "map", "proto", "c", "game.bin")         # the mods need the game that they are for
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(image({"city209": rooms.drm("city209")}))
    os.environ["REWRAITHED_GAME"] = os.path.join(GAME.name, "map")
    addon._clear()
    addon._forget()
    view = bpy.context.scene.rewr_viewer
    view.build, view.realm, view.open_unit, view.mode = "lost", "MATERIAL", "", "LEVEL"


def load_map():
    """What the timer does in a window."""
    end = time.time() + 60
    while addon._map_step():
        time.sleep(0.002)
        assert time.time() < end, "the map does not come to its end"


def on_map():
    """{room: its place}, from the points of its faces."""
    out = {}
    for unit, (o, number) in addon._map_rooms().items():
        room = addon._library("scene").load_room(addon._build(o["rewr_build"]), unit, elements=False)
        own = room.positions[o["rewr_realm"]][np.unique(room.faces[room.drawn])]
        points = addon._triangles(o.data, number)[0] / addon.SCALE
        moved = np.round(points - own).astype(int)
        assert (moved == moved[0]).all(), unit
        out[unit] = tuple(moved[0].tolist())
    return out


HELPERS = []        # each one that was started


def use_helper(real):
    """The map's helper as it is, but with a list of them. Or, for tests that are about something else, one without a
    process: each start of another Python takes half a second."""
    joined, sources = addon._library("joined"), addon._library("sources")

    class Kept(REAL):
        def __init__(self, *a):
            super().__init__(*a)
            HELPERS.append(self)

    class Here:
        def __init__(self, python, name, game, remaster, jobs, realm):
            self.parts = joined.read(sources.open_build(name, game, remaster), jobs, realm)

        def __iter__(self):
            for part in self.parts:
                if part and part.units:
                    part.png = addon._library("picture").png(part.image)
                yield part

        def close(self):
            self.parts.close()
    joined.Helper = Kept if real else Here


REAL = addon._library("joined").Helper


def helpers():
    """How many of them still run."""
    return sum(h.process.poll() is None for h in HELPERS)


def loading():
    """A map that is not there yet, with its helper at work."""
    addon._end_map()
    addon._clear()
    addon._start_map()
    end = time.time() + 60
    while not helpers():
        addon._map_step()
        assert time.time() < end and addon._MAP.get("work"), addon._MAP


def there():
    """{the names of the objects of the map}, and their pointers."""
    return {o.name: o.as_pointer() for o in addon._objects("map")}


def map_again():
    """All of the map from the start."""
    addon._clear()
    addon._start_map()
    load_map()


@contextmanager
def helper_dies(after):
    """The helper ends too early, after this number of parts."""
    helper = addon._library("joined").Helper
    talk = helper.__iter__

    def dies(self):
        parts = 0
        for part in talk(self):
            if parts == after:
                raise addon._library("joined").HelperError("dead")
            parts += part is not None
            yield part
    helper.__iter__ = dies
    try:
        yield
    finally:
        helper.__iter__ = talk


@contextmanager
def broken(*units):
    """The files of these rooms of the city cannot be read."""
    paths = [os.path.join(GAME.name, "map", "lost", "kain2", "area", "city", "bin", unit + ".drm") for unit in units]
    for path in paths:
        shutil.copy(path, path + ".kept")
        with open(path, "wb") as f:
            f.write(b"broken")
    try:
        yield
    finally:
        for path in paths:
            os.replace(path + ".kept", path)


def test_the_whole_map():
    map_game()
    use_helper(True)
    assert bpy.ops.rewr_view.map() == {"FINISHED"}
    assert (view.mode, view.open_build, on_map()) == ("MAP", "lost", {})        # the window does not wait for the rooms
    load_map()
    found = on_map()
    first = np.array(found["city209"])
    assert {u: tuple((np.array(p) - first).tolist()) for u, p in found.items() if u != "test8"} == AT, found
    assert sorted(found) == ["city209", "city210", "mrlock202", "test1", "test8"]
    assert found["test8"][0] - max(p[0] for u, p in found.items() if u != "test8") > 5000, "it is not beside the map"
    assert len(addon._MAP["lost"]) == 1 and "test9" in addon._MAP["lost"][0]
    assert sorted(addon._units(o) for o in addon._objects()) == [["city209", "city210"], ["mrlock202"], ["test1", "test8"]]
    for unit in found:
        o, number = addon._map_rooms()[unit]
        assert o["rewr_counts"][number] == int(addon._library("scene").load_room(addon._build("lost"), unit).drawn.sum()), unit
    assert o.data.materials[0].node_tree and [n.image.packed_file.size for n in o.data.materials[0].node_tree.nodes if n.type == "TEX_IMAGE"]
    assert not addon._ROOMS, "the rooms are still in memory"
    assert len(HELPERS) == 1 and not helpers() and not addon._MAP["note"], (HELPERS, addon._MAP)
    before = there()
    bpy.ops.rewr_view.map()
    load_map()
    assert before == there() and len(HELPERS) == 1, "it was loaded twice"


def test_the_picture_of_a_part():
    """The texel and the light of each corner are those of the room alone."""
    light = lambda me: np.array([c.color_srgb[:3] for c in me.color_attributes["Col"].data])        # noqa: E731
    for unit, (o, number) in addon._map_rooms().items():
        me, room = o.data, addon._library("scene").load_room(addon._build("lost"), unit, elements=False)
        image = next(n.image for n in me.materials[0].node_tree.nodes if n.type == "TEX_IMAGE")
        w, h = image.size
        uv, which = np.zeros(2 * len(me.loops), "f"), np.zeros(len(me.polygons), "i")
        me.uv_layers[0].data.foreach_get("uv", uv)
        me.attributes["element"].data.foreach_get("value", which)
        pixels = np.round(np.array(image.pixels[:]).reshape(h, w, 4) * 255).astype(int)
        at = (uv.reshape(-1, 3, 2)[which == number] * (w, h)).astype(int)
        own_h, own_w = room.atlas.image.shape[:2]
        own = (room.uv() * (own_w, own_h)).astype(int)
        want = room.atlas.image[::-1][own[..., 1], own[..., 0]]
        got = pixels[at[..., 1], at[..., 0]]
        corner = np.array([v.vertex_index for v in me.loops]).reshape(-1, 3)[which == number]
        assert (np.round(light(me)[corner] * 255) == room.colours["material"][room.faces[room.drawn]]).all(), unit
        assert (np.where(want[..., 3:], got == want, got[..., 3:] == want[..., 3:])).all(), unit


def test_no_helper_stays_behind():
    ends = {"stop": bpy.ops.rewr_view.stop, "a level": lambda: bpy.ops.rewr_view.open(unit="test1"),
            "another version": lambda: show("open_build", "mods"), "undo": addon._after_undo, "a file": addon._after_load,
            "again": addon._start_map, "the files again": bpy.ops.rewr_view.reload, "forget": addon._forget, "off": addon._end_map}
    for name, end in ends.items():
        view.mode, view.open_build, view.build = "MAP", "lost", "lost"
        loading()
        mine, work = HELPERS[-1], addon._MAP["work"]        # Python closes a generator that nobody has: that would hide a fault
        end()
        assert mine.process.poll() is not None, name
        assert not helpers(), name
    loading()
    while not addon._map_rooms():
        addon._map_step()
    bpy.ops.rewr_view.open(unit="test1")
    assert bpy.ops.rewr_view.close_map() == {"FINISHED"} and not addon._map_rooms() and not helpers()
    view.mode, view.open_build = "MAP", "lost"
    addon._start_map()
    load_map()


def test_no_helper_starts():
    """Then Blender reads the rooms itself."""
    def no_python():
        raise OSError("none")
    python = addon._python
    for change in (no_python, lambda: os.path.join(GAME.name, "nothing"), lambda: "false" if os.name != "nt" else "where"):
        addon._python = change
        try:
            map_again()
        finally:
            addon._python = python
        assert len(on_map()) == 5 and "helper" in addon._MAP["note"] and not addon._MAP["problem"], addon._MAP
        assert (addon._MAP["done"], len(addon._MAP["lost"])) == (5, 1), addon._MAP
        assert len(there()) == 3


def test_the_rest_after_a_helper_that_died():
    addon._clear()
    addon._start_map()
    while not addon._map_rooms():
        addon._map_step()
    first = there()
    with helper_dies(after=0):
        addon._start_map()
        load_map()
    assert first.items() <= there().items() and len(on_map()) == 5 == addon._MAP["done"], "what was there was read again"
    assert not helpers()


def test_a_helper_that_dies_after_a_room_that_cannot_be_read():
    view.map_unit = "city209"
    with broken("city210"), helper_dies(after=1):
        map_again()
    assert (addon._MAP["done"], len(addon._MAP["lost"])) == (5, 2), addon._MAP
    assert sum(len(addon._units(o)) for o in addon._objects("map")) == 4 == len(on_map()), "a room is there twice"


def test_an_area_without_a_room_that_can_be_read():
    bpy.ops.rewr_view.map(area="City")
    with broken("city209", "city210"):
        map_again()
    assert not addon._objects("map") and addon._MAP["done"] == 2 and not addon._MAP["problem"], addon._MAP
    bpy.ops.rewr_view.map()
    load_map()


def test_a_blender_without_a_python_program():
    exe, sys.executable = sys.executable, os.path.join("x", "blender")      # it would open another window
    try:
        addon._python()
        raise AssertionError("it is no Python")
    except OSError:
        pass
    finally:
        sys.executable = exe


def test_the_map_stops_and_goes_on():
    addon._clear()
    view.map_unit = "city209"
    bpy.ops.rewr_view.map()
    while not addon._map_rooms():
        next(addon._MAP["work"])
    assert bpy.ops.rewr_view.stop() == {"FINISHED"} and addon._map_step() is None
    assert sorted(on_map()) == ["city209", "city210"], on_map()
    assert (addon._MAP["done"], addon._MAP["total"]) == (2, 5), addon._MAP
    assert not bpy.ops.rewr_view.stop.poll() and not helpers()
    before = there()
    assert bpy.ops.rewr_view.load_rest() == {"FINISHED"}
    load_map()
    assert len(on_map()) == 5 and addon._MAP["done"] == 5 and before.items() < there().items()


def test_the_nearest_rooms_come_first():
    addon._clear()
    city, other, morlock = ["city210", "city209"], ["test1", "test8"], ["mrlock202"]
    for unit, want in (("mrlock202", [morlock, other, city]), ("city210", [city, other, morlock])):
        addon._clear()
        view.map_unit = unit
        addon._start_map()
        load_map()
        parts = [addon._units(o) for o in sorted(addon._objects("map"), key=lambda o: o.session_uid)]
        assert parts == want, parts


def hidden():
    return sorted(c.name for c in bpy.data.collections["Rewraithed map"].children if c.hide_viewport)


def test_the_eyes_of_the_areas():
    use_helper(False)
    world, view.map_unit = addon._world(view), ""
    assert world.rows == ["City", "Morlock", addon.REST] and world.row["test1"] == addon.REST
    bpy.ops.rewr_view.area(area="City")
    assert hidden() == ["Rewraithed map City"] and view.map_hidden == "City"
    names = [n[4] for n in map_names()[0]]
    assert "area:City" not in names and "area:Morlock" in names, names
    bpy.ops.rewr_view.area(area=addon.REST)
    assert hidden() == ["Rewraithed map City", "Rewraithed map test"], hidden()
    bpy.ops.rewr_view.area(area="City")
    assert "Rewraithed map City" not in hidden() and view.map_hidden == addon.REST
    bpy.ops.rewr_view.area(what="NONE")
    assert len(hidden()) == len(bpy.data.collections["Rewraithed map"].children)
    bpy.ops.rewr_view.area(what="ALL")
    assert not hidden() and view.map_hidden == ""
    bpy.ops.rewr_view.area(area="City", what="LOOK")
    low, high = world.box(["city209", "city210"])
    assert np.allclose(camera()[0], (low + high) / 2), camera()


def map_names(zoom=1 / 20, size=1000, units=("city209",)):
    """The names of the map in a view from above, with the rooms in its middle. `zoom`: 1 / 20 is 40 Blender units across."""
    world = addon._world(view)
    x, y, _ = np.mean([(world.boxes[u][0] + world.boxes[u][1]) / 2 for u in units], 0)
    matrix = [(zoom, 0, 0, -x * zoom), (0, zoom, 0, -y * zoom), (0, 0, -1 / 100, 0), (0, 0, 0, 1)]
    return addon._map_names(view, world, matrix, size, size, lambda text: (len(text), 2)), world


def test_the_names_on_the_map():
    view.map_unit = ""
    far = [n[4] for n in map_names()[0]]
    assert sorted(far) == ["area:City", "area:Morlock"], far
    near = [n[4] for n in map_names(zoom=1 / 2)[0]]
    assert "open:city209" in near and "area:City" not in near, near            # the view is in the middle of that area
    view.map_unit = ""
    world = addon._world(view)
    big = addon._map_names(view, world, np.eye(4) * (0.5, 0.5, 0.01, 1), 9000, 9000, lambda text: (1, 1))
    same = addon._map_names(view, world, np.eye(4) * (0.5, 0.5, 0.01, 1), 9000, 9000, lambda text: (1, 1), 9000)
    assert [n for n in big if n[4][:4] == "open"] and not [n for n in same if n[4][:4] == "open"], "a picture has other names than the view"
    size, addon.NEAR_ROOM = addon.NEAR_ROOM, 1e9                               # also when no name of a room is in its way
    assert [n[4] for n in map_names(units=("city209", "city210"))[0]] == ["area:City", "area:Morlock"]
    assert not map_names(zoom=1, units=("city209", "city210"))[0]
    addon.NEAR_ROOM = size
    view.map_unit = "city209"
    names, _ = map_names()
    assert [(n[4], n[7]) for n in names[:3]] == [("open:city209", 2), ("open:city210", 1), ("open:test1", 1)], names
    x, y, w, h, *_ = names[0]
    assert abs(x + w / 2 - 500) < 0.1 and abs(y + h / 2 - 500) < 0.1, names[0]
    view.show_names = False
    assert [n[4] for n in map_names()[0]] == ["open:city209", "open:city210", "open:test1"]
    view.map_unit = ""
    assert not map_names(zoom=1 / 2)[0], "a room that is near has a name, and names are off"
    view.map_unit = "city209"
    view.show_names = True
    view.map_hidden = "City"
    assert "open:city209" not in [n[4] for n in map_names()[0]]
    view.map_hidden = ""


def test_a_click_on_the_map():
    from mathutils import Vector
    bpy.context.view_layer.update()
    for unit, place in on_map().items():
        place = Vector(place) * addon.SCALE
        assert addon._hit(bpy.context, place + Vector((0.4, 0.1, 9)), Vector((0, 0, -1))) == unit + "/", unit
    assert bpy.ops.rewr_view.map_room(unit="mrlock202") == {"FINISHED"} and view.map_unit == "mrlock202"
    low, high = addon._world(view).box(["mrlock202"])
    assert np.allclose(camera()[0], (low + high) / 2)
    assert bpy.ops.rewr_view.map_room(unit="nowhere1") == {"CANCELLED"} and view.map_unit == "mrlock202"


def test_doorways_that_do_not_meet():
    world = addon._world(view)
    gap, = world.world.gaps
    assert sorted((gap.first, gap.second)) == [("mrlock202", 2), ("test1", 1)]
    a, b = addon._gap_ends(view, world, gap)
    assert np.allclose(np.sort(np.abs(b - a)), (0, 0.4, 4.0)), b - a
    view.map_hidden = "Morlock"
    assert addon._gap_ends(view, world, gap) is None
    view.map_hidden = ""


def test_the_realm_of_the_map():
    use_helper(True)
    view.realm = "SPECTRAL"
    load_map()
    assert len(on_map()) == 5 and len(there()) == 3
    assert {o["rewr_realm"] for o in addon._objects("map")} == {"spectral"}
    addon._clear()
    addon._start_map()
    load_map()
    assert {o["rewr_realm"] for o in addon._objects("map")} == {"spectral"}, "a room that was loaded in this realm"
    view.realm = "MATERIAL"
    while {o["rewr_realm"] for o in addon._objects("map")} == {"spectral"}:
        addon._map_step()
        assert len(addon._map_rooms()) == 5, "a part goes before its new one is there"
    view.realm = "SPECTRAL"                                     # back, in the middle of it
    view.realm = "MATERIAL"
    load_map()
    assert {o["rewr_realm"] for o in addon._objects("map")} == {"material"} and len(on_map()) == 5 and len(there()) == 3
    assert not helpers()


def test_one_area():
    use_helper(False)
    bpy.ops.rewr_view.map(area="Morlock")
    load_map()
    assert (view.map_area, addon._MAP["total"]) == ("Morlock", 1) and "Rewraithed map City" in hidden() and "Rewraithed map Morlock" not in hidden()
    addon._clear()
    bpy.ops.rewr_view.map(area="City")
    load_map()
    assert sorted(on_map()) == ["city209", "city210"] and not hidden()
    low, high = addon._world(view).box(["city209", "city210"])
    assert np.allclose(camera()[0], (low + high) / 2), "the view does not go to the area"
    bpy.ops.rewr_view.map()
    load_map()
    assert len(on_map()) == 5 and not hidden() and view.map_area == ""
    bpy.ops.rewr_view.map(area="Atlantis")
    load_map()
    assert "Atlantis" in addon._MAP["problem"], addon._MAP
    bpy.ops.rewr_view.map()
    load_map()


def test_from_the_map_into_a_room_and_back():
    view.map_unit = "city210"
    show("mode", "LEVEL")
    assert (view.mode, view.open_unit, view.unit) == ("LEVEL", "city210", "city210") and [n for n, _ in shown()] == ["city210 (lost)"]
    assert bpy.data.collections["Rewraithed map"].hide_viewport and len(on_map()) == 5, "the map is gone"
    assert addon._subject(view) == ("lost", "city210")
    show("mode", "MAP")
    assert not bpy.data.collections["Rewraithed map"].hide_viewport and not shown()
    assert view.map_unit == "city210"
    names = {o.name for o in addon._objects("map")}
    load_map()
    assert {o.name for o in addon._objects("map")} == names
    assert bpy.ops.rewr_view.open(unit="test1") == {"FINISHED"} and view.mode == "LEVEL"        # from the list
    assert bpy.ops.rewr_view.close_map() == {"FINISHED"} and not on_map() and not bpy.ops.rewr_view.close_map.poll()
    assert not [im for im in bpy.data.images if ") map" in im.name] and not [m for m in bpy.data.meshes if ") map" in m.name]
    show("mode", "MAP")
    load_map()
    assert len(on_map()) == 5 and view.map_unit == "test1"


def test_another_version_of_the_map():
    show("open_build", "mods")
    load_map()
    assert sorted(on_map()) == ["city209", "city210"] and {o["rewr_build"] for o in addon._objects("map")} == {"mods"}
    assert view.map_unit == "", "a room that this version lacks is still selected"
    bpy.ops.rewr_view.step(by=1)
    assert view.open_build != "mods"
    show("open_build", "lost")
    load_map()
    assert len(on_map()) == 5


def test_undo_with_the_map():
    show("mode", "MAP")
    load_map()
    bpy.ops.ed.undo_push(message="Loaded")
    bpy.ops.rewr_view.open(unit="city209")
    bpy.ops.ed.undo_push(message="Open")
    bpy.ops.ed.undo()
    v = scene_view()
    assert v.mode == "MAP" and addon._MAP.get("work"), "nobody looks if the map is whole"
    load_map()
    assert len(on_map()) == 5 and all(o.data.materials[0].node_tree for o in addon._objects("map"))
    bpy.ops.ed.redo()
    assert scene_view().mode == "LEVEL" and not addon._MAP
    show("mode", "MAP")
    load_map()


def test_read_the_map_again():
    old = {o.as_pointer() for o in addon._objects("map")}
    assert bpy.ops.rewr_view.reload() == {"FINISHED"} and not on_map() and old
    load_map()
    assert len(on_map()) == 5


def test_the_panels_on_the_map():
    context = false_context(bpy.context.workspace)
    names = lambda at: [p.bl_label for p in addon.PANELS if p.bl_space_type == "PROPERTIES" and p.bl_context == at and p.poll(context)]  # noqa: E731
    left, right = addon.COLUMNS
    view.map_unit, view.open_unit = "city209", "test1"
    addon._room("lost", "test1")                                # in memory, as after Level
    assert addon._subject(view) == ("lost", "test1")
    assert names(left) == ["Rewraithed Viewer", "Maps", "Areas", "Not joined to the map"], names(left)
    assert names(right) == ["Room on the map", "Behind its doorways"], names(right)
    assert addon._script_text(view).startswith("Click a room")


def test_from_above():
    region, shading = space().region_3d, space().shading
    state = lambda: (tuple(region.view_rotation), region.view_perspective, shading.studiolight_intensity, *camera())     # noqa: E731
    region.view_distance = 3
    before = state()
    view.above = True
    view.above = True
    assert state()[3:] == before[3:], "it was near something, and it went away"
    assert state()[:2] == ((1, 0, 0, 0), "ORTHO")
    view.above = False
    assert state() == before, (state(), before)
    region.view_distance = 5000
    view.above = True
    low, high = addon._world(view).box(addon._world(view).units)
    assert np.allclose(state()[3], (low + high) / 2) and state()[4] < 200, state()
    view.above = False
    assert np.allclose(state()[4], 5000)
    view.above = True
    addon._pick_room(view, "city209", True)
    small = state()[4]
    view.above = False                                          # the camera of before goes to the new place too
    low, high = addon._world(view).box(["city209"])
    assert np.allclose(state()[3], (low + high) / 2) and small < 5 and state()[1] == "PERSP" and state()[4] < 5, state()


def test_a_room_whose_file_breaks_under_the_map():
    with broken("city210"):
        view.realm = "SPECTRAL"
        load_map()
    found = dict(addon._MAP)
    assert not found["problem"] and [p for p in found["lost"] if "city210" in p], found
    assert (found["done"], found["total"]) == (5, 5), found
    assert sorted(on_map()) == ["city209", "mrlock202", "test1", "test8"], "the others of its area are gone"
    assert {o["rewr_realm"] for o in addon._objects("map")} == {"spectral"}
    view.realm = "MATERIAL"
    load_map()
    assert len(on_map()) == 5


def test_an_area_with_a_room_beside_the_map():
    world = addon._world(view)
    assert world.look_at(["test1", "test8"]) == ["test1"] and world.look_at(["test8"]) == ["test8"]
    assert world.look_at(world.units) == world.units
    apart = addon._library("world").layout({u: r for u, r in world.world.rooms.items() if u != "city210"})      # two rooms of the City, one alone
    apart.rooms["city211"], apart.places["city211"], apart.parts = apart.rooms["city209"], np.array([90000, 0, 0]), apart.parts + [["city211"]]
    name, mine, middle, across = addon._World(apart, []).areas[0]
    assert name == "City" and mine.sum() == 2 and across < 20 and middle[0] < 100, (across, middle)


def test_undo_of_from_above():
    region = space().region_3d
    bpy.ops.ed.undo_push(message="Before")
    view.above = True
    bpy.ops.ed.undo_push(message="From Above")
    bpy.ops.ed.undo()
    assert not scene_view().above and region.view_perspective == "PERSP", region.view_perspective
    bpy.ops.ed.redo()
    assert scene_view().above and region.view_perspective == "ORTHO"
    view.above = False
    load_map()


def test_a_file_that_was_saved_from_above():
    path = os.path.join(GAME.name, "above.blend")
    view.above = True
    bpy.ops.ed.undo_push(message="From Above")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    v, region = scene_view(), space().region_3d
    assert v.above and region.view_perspective == "ORTHO"
    addon._after_undo()                                         # an undo step that has nothing to do with it
    v.above = False
    assert region.view_perspective == "PERSP", "the button cannot leave the view from above"
    v.above = True
    addon._CAMERAS.clear()                                      # as for a view that was opened after the button was pressed
    v.above = False
    assert region.view_perspective == "PERSP"
    load_map()


def test_a_file_with_the_map_of_an_older_version():
    """It had an object for each room, with other properties."""
    old = addon._objects("map")[0]
    del old["rewr_units"], old["rewr_counts"]
    old["rewr_unit"], name = "city209", old.name
    addon._after_load()
    load_map()
    assert len(on_map()) == 5 == sum(len(addon._units(o)) for o in addon._objects("map")), "a room is there twice, or not at all"
    assert name not in bpy.data.objects or "rewr_unit" not in bpy.data.objects[name]


def test_back_to_the_same_area():
    bpy.ops.rewr_view.map(area="City")
    load_map()
    view.map_unit = "city209"
    show("mode", "LEVEL")
    show("mode", "MAP")
    assert view.map_area == "City"
    load_map()
    bpy.ops.rewr_view.open(unit="test1")
    show("mode", "MAP")
    assert (view.map_area, view.map_unit) == ("", "test1")
    load_map()


def test_the_parts_of_a_picture():
    assert addon._tiles(5000, 2048) == [(0, 2048), (2048, 2048), (4096, 904)] and addon._tiles(100, 2048) == [(0, 100)]
    from mathutils import Vector
    matrix = addon._part_of(400, 200, 100, 50, 200, 50)
    at = lambda x, y: tuple(round(c, 5) for c in (matrix @ Vector((x / 200 - 1, y / 100 - 1, 0, 1)))[:2])        # noqa: E731
    assert (at(100, 50), at(300, 100), at(200, 75)) == ((-1, -1), (1, 1), (0, 0))


# --- characters: with a game folder of their own, so this half also runs alone ---

CAST = os.path.join(GAME.name, "cast")


def add_files(folder, name, **files):
    os.makedirs(os.path.join(CAST, *folder), exist_ok=True)
    for ext, data in files.items():
        with open(os.path.join(CAST, *folder, name + "." + ext), "wb") as f:
            f.write(data)


# Of the morlock: its stance, its walk, an attack, a damaged one, and one without a name. In July the first two are the other way round
STANCE, HIT, NAMELESS = (100, 1, [[(1, 0, "same", 512)]]), (200, 2, [[(2, 1, "raw", 0, 900)]]), (100, 2, [[(1, 2, "raw", 0, 300)]])
MOVES = [STANCE, rooms.WAVE, HIT, (100, 2, [[(1, 0, "raw", 0xA000, 1)]]), NAMELESS]
JULY = {"moves": [rooms.WAVE, STANCE, HIT], "plays": {**rooms.PLAYS, "rows": [(1, 1), (0, 0), (2, -1)]}}
# In April the walk is another one, and longer. Its number 3 is a good one, and number 4 is not there. One face has another texture, and one is
# at another place
APRIL = {**JULY, "moves": [(200, 4, [[(0, 7, "raw", 0, -9, -9, -9), (1, 0, "raw", 0, 99, 200, 700)]]), STANCE, HIT, (100, 3, [[(2, 0, "raw", 0, 500, 900)]])],
         "bodies": [[(0, 1, 2, 1), *rooms.BODY[1:-1], (0, 3, 6, 4)], rooms.BODY[:3]]}


def cast_game():
    """The Lost Levels with five characters, and two prototypes. The ronin there has one model, not two."""
    global view
    lost, old, older = ("lost",), ("proto", "1999-07-14", "areas"), ("proto", "1999-04-14", "areas")
    doors = {"test1": dict(to="test2,4"), "test2": dict(door=4, to="test1,3", at=(500, -20, 6))}
    for where, unit, names in ((lost, "test1", ["ronin", "lamp", "morlock"]), (lost, "test2", ["ronin"]), (old, "test1", ["ghoul", "ronin", "morlock"]),
                               (older, "test1", ["ronin", "morlock"])):
        add_files((*where, "kain2", "area", "test", "bin"), unit, drm=rooms.drm(unit, objects=names, **doors[unit]), crm=rooms.crm())
    for where, name, more in ((lost, "ronin", {}), (lost, "lamp", dict(moves=[rooms.WAVE], plays=rooms.PLAYS)), (lost, "raziel", dict(mark=rooms.RAZIEL, bodies=[rooms.BODY])),
                              (lost, "morlock", dict(moves=MOVES, plays=rooms.PLAYS)), (old, "morlock", JULY), (old, "ghoul", {}), (old, "ronin", dict(bodies=[rooms.BODY], clips=9)),
                              (older, "ronin", dict(bodies=[rooms.BODY], clips=8)), (older, "morlock", APRIL)):
        add_files((*where, "kain2", "object", name), name, drm=rooms.character(**more), crm=rooms.crm())
    for where in (lost, old, older):
        add_files(where, "index", txt=b"")
    os.environ["REWRAITHED_GAME"] = CAST
    addon._clear()
    addon._forget()
    use_helper(False)
    view = bpy.context.scene.rewr_viewer
    view.build, view.realm, view.open_unit, view.mode = "lost", "MATERIAL", "", "LEVEL"


def character(*, name="", **kw):
    result = bpy.ops.rewr_view.character(name=name, **kw)
    bpy.ops.ed.undo_push(message="Character " + name)
    return result


def on_view():
    """What the state says, and the one object that is there."""
    objects = addon._objects()
    assert [o[addon.MARK] for o in objects if o[addon.MARK] != "map"] == ["character"], objects
    o = addon._objects("character")[0]
    assert (o["rewr_unit"], o["rewr_build"]) == (view.character, view.character_build), addon._about(o)
    return view.mode, view.character, view.character_build, view.model


def drawn(draw, *a):
    """The texts of a panel's function."""
    texts = []

    class Layout:
        def __getattr__(self, name):
            def f(*a, **kw):
                texts.extend(str(kw[k]) for k in ("text",) if kw.get(k))
                return Layout()
            return f
    draw(Layout(), *a)
    return texts


def test_a_character():
    cast_game()
    open_room("test1")
    before = camera()
    assert character(name="ronin", build="lost") == {"FINISHED"}
    assert on_view() == ("CHARACTER", "ronin", "lost", 0) and view.open_unit == "test1"
    model = addon._model("lost", "ronin", 0)
    o = addon._objects("character")[0]
    assert (places(o) == model.rest()[0]).all() and not o.data.validate()
    uv = np.zeros(2 * len(o.data.loops), "f")
    o.data.uv_layers["UV"].data.foreach_get("uv", uv)
    assert np.allclose(uv.reshape(-1, 3, 2), model.uv)
    colours = np.zeros(4 * len(o.data.loops), "f")
    o.data.color_attributes["Col"].data.foreach_get("color_srgb", colours)
    assert (np.round(colours.reshape(-1, 3, 4)[:, :, :3] * 255) == model.colours[:, None]).all()
    im = bpy.data.images["ronin (lost)"]
    assert tuple(im.size) == model.image.shape[1::-1]
    assert camera() != before
    assert np.allclose(addon._box_on_show(), [f(0) * addon.SCALE for f in (points("character").min, points("character").max)])
    assert addon._character_label(view) == "Dumahim"


def test_the_way_back_to_the_room():
    show("mode", "LEVEL")
    assert view.mode == "LEVEL" and shown() and not addon._objects("character")
    view.build = "lost"
    select("test1/object:77")                                   # a "lamp", that is a character here
    addon._cast("lost")
    assert "Show Character" in drawn(addon.draw_inspector, view)
    space().region_3d.view_distance = 77
    space().region_3d.view_location = 1, 2, 3
    was = camera()
    character(name="ronin", build="lost")
    assert camera() != was
    character(name="raziel", build="lost")                      # the camera of the room is that of before both
    show("mode", "LEVEL")
    assert np.allclose(camera()[0], was[0]) and np.allclose(camera()[1:], was[1:]), (camera(), was)
    assert picked()[2] == "object:77", "the way back loses what was selected"
    show("mode", "COMPARE")
    assert view.mode == "COMPARE" and {view.first, view.second} == {"lost", "1999-07-14"}, (view.first, view.second)
    show("mode", "LEVEL")
    character(name="ronin", build="lost")
    show("mode", "MAP")
    load_map()
    assert view.mode == "MAP" and not addon._objects("character") and on_map()
    character(name="ronin", build="lost")
    assert bpy.data.collections["Rewraithed map"].hide_viewport, "the map is in the way"
    bpy.ops.rewr_view.open(unit="test2", build="lost")
    assert (view.mode, view.open_unit) == ("LEVEL", "test2")
    bpy.ops.rewr_view.close_map()


def test_which_character_comes_first():
    view.character = ""
    view.build = "lost"
    bpy.ops.rewr_view.character()                               # the button of the bar
    assert on_view() == ("CHARACTER", "raziel", "lost", 0)
    show("mode", "LEVEL")
    character(name="ronin", build="lost", model=1)
    show("mode", "LEVEL")
    view.build = "1999-07-14"
    bpy.ops.rewr_view.character()                               # the one from before, as it was
    assert on_view() == ("CHARACTER", "ronin", "lost", 1) and view.build == "lost"


def test_the_models_and_the_versions():
    character(name="ronin", build="lost", model=1)
    assert len(addon._objects("character")[0].data.polygons) == 3
    space().region_3d.view_distance = 33
    far = camera()
    bpy.ops.rewr_view.step(by=-1)                                # that version has one model only
    assert on_view() == ("CHARACTER", "ronin", "1999-07-14", 0) and view.build == "1999-07-14"
    assert camera() == far, "the camera moves from one version to another"
    for by, build in ((-1, "1999-04-14"), (1, "1999-07-14"), (1, "lost"), (1, "1999-04-14"), (-1, "lost"), (-1, "1999-07-14")):
        bpy.ops.rewr_view.step(by=by)
        assert on_view()[2] == build, (by, build, view.character_build)
    character(name="ghoul", build="1999-07-14")
    assert bpy.ops.rewr_view.step(by=1) == {"CANCELLED"}        # no other version has it
    assert on_view() == ("CHARACTER", "ghoul", "1999-07-14", 0)
    states = {b: (who is not None, same) for b, who, same in addon._character_versions(view)}
    assert (states["lost"], states["1999-07-14"]) == ((False, False), (True, False)), states
    character(name="ronin", build="1999-07-14")
    character(name="ronin", model=7)
    assert on_view()[3] == 0


def test_a_character_that_is_not_there():
    character(name="ronin", build="lost")
    for bad, text in ((dict(name="nobody", build="lost"), "has no nobody"), (dict(name="ronin", build="1998-01-01"), "1998-01-01")):
        assert text in refused(character, **bad)
        assert on_view() == ("CHARACTER", "ronin", "lost", 0)


def slots():
    me = addon._objects("character")[0].data
    return {me.materials[p.material_index].name.split(" (")[0] for p in me.polygons}


def test_the_looks():
    character(name="ronin", build="lost")
    assert slots() == {"ronin"}
    settings = space().shading.type, space().overlay.show_wireframes
    for look, name in (("WIREFRAME", "Rewraithed wireframe"), ("UNTEXTURED", "Rewraithed untextured")):
        view.look = look
        assert slots() == {name}, slots()
    character(name="raziel", build="lost")
    assert slots() == {"Rewraithed untextured"}, "another character has another look"
    view.look = "TEXTURED"
    assert slots() == {"raziel"} and settings == (space().shading.type, space().overlay.show_wireframes)
    moved, own = [], addon._set_realm
    addon._set_realm = moved.append
    view.realm = "SPECTRAL"                                     # it is the room's
    view.realm = "MATERIAL"
    addon._set_realm = own
    assert not moved


def test_a_saved_file_with_a_character():
    character(name="ronin", build="lost", model=1)
    view.look = "WIREFRAME"
    path = os.path.join(GAME.name, "character.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    addon._forget()
    bpy.ops.wm.open_mainfile(filepath=path)
    scene_view()
    assert on_view() == ("CHARACTER", "ronin", "lost", 1) and slots() == {"Rewraithed wireframe"}
    view.look = "TEXTURED"
    assert slots() == {"ronin"}, "the file does not have the texture"
    addon._read_again()
    assert (addon._game_dir(), "lost", "ronin", 1) in addon._MODELS, "nothing to draw the bones from"
    os.remove(path)


def test_nothing_of_a_character_is_left_over():
    show("mode", "LEVEL") if view.open_unit else open_room("test1")
    count = lambda: [len(getattr(bpy.data, k)) for k in ("objects", "meshes", "materials", "images")]     # noqa: E731
    before = count()
    for name in ("ronin", "raziel", "ronin"):
        character(name=name, build="lost")
        assert len(addon._objects("character")) == 1
    show("mode", "LEVEL")
    assert count() == before, (count(), before)


def test_what_the_timer_reads():
    """Without a window there is no timer: its steps, one by one."""
    character(name="ronin", build="lost")
    addon._forget()
    addon._WANTED.clear()
    view.build = "1999-07-14"
    addon._ask()                                                # the inspector: only the version of the room
    assert addon._missing(view) == (addon._subject(view)[0], None), addon._missing(view)
    addon._ask("all")
    order = []
    while addon._missing(view):
        build, who = addon._missing(view)
        order += [(build, who and who.name)] if (build, who and who.name) not in order else []
        addon._add_face(build, who) if who else addon._find_part((CAST, build))
    assert order[:2] == [("1999-07-14", None), ("lost", None)], order
    faces = addon._faces()
    cast = addon._cast("lost")
    assert {c.digest for c in cast.values()} <= set(faces)
    assert addon._cast_step() is None and not addon._WANTED
    pixels = np.array(faces[cast["ronin"].digest].image_pixels_float).reshape(96, 96, 4)
    want = addon._library("portrait").draw(addon._model("lost", "ronin", 0).rest()[0], addon._model("lost", "ronin", 0))
    assert np.allclose(pixels[::-1], want / 255, atol=0.01) and want.any(), "the portrait is not the one of the library"


def test_a_portrait_that_cannot_be_made():
    who = addon._library("characters").Character("nobody", (), 1, 3, 0, "none")
    addon._add_face("lost", who)
    assert not np.array(addon._faces()["none"].image_pixels_float).any()


def test_a_version_whose_list_cannot_be_read():
    try:
        addon._cast("nothing")
        raise AssertionError("no error")
    except addon.ViewError as e:
        assert "nothing" in str(e)
    del addon._CASTS[CAST, "nothing"]


def test_the_panels_of_a_character():
    context = false_context(bpy.context.workspace)
    bpy.context.workspace[addon.MARK] = True
    names = lambda: [p.bl_label for p in addon.PANELS if p.bl_space_type == "PROPERTIES" and p.poll(context)]       # noqa: E731
    character(name="ronin", build="lost")
    assert names() == ["Rewraithed Viewer", "Characters", "Maps", "Animations", "Character", "Show as", "Its rooms"], names()
    assert script() == "The scripts belong to the rooms: Level goes back to them", script()
    show("mode", "LEVEL")
    assert "Characters" not in names() and "Elements" in names(), names()


def two():
    """The two versions on show, each with its side."""
    assert view.mode == "CHARACTER" and {o["rewr_unit"] for o in addon._objects()} == {view.character}, addon._objects()
    return [(o["rewr_build"], o["rewr_side"]) for o in addon._objects("character")]


def test_two_versions_of_a_character():
    open_room("test1")
    show("mode", "COMPARE")
    show("first", "1999-04-14")
    room = view.first, view.second
    show("mode", "LEVEL")
    character(name="morlock", build="lost", model=1)
    space().region_3d.view_distance = 33
    far = camera()
    show("mode", "COMPARE")                                     # the one on show, not the room
    assert two() == [("1999-07-14", "first"), ("lost", "second")] and addon._side_by_side(view), two()
    assert view.model == 1 and [len(o.data.polygons) for o in addon._objects("character")] == [3, 3]
    assert camera() == far, "the camera moves"
    assert bpy.ops.rewr_view.step(by=1) == {"CANCELLED"} and len(two()) == 2
    show("first", "1999-04-14")
    assert two() == [("1999-04-14", "first"), ("lost", "second")]
    show("second", "1999-04-14")                                # the same one twice: they change places
    assert two() == [("lost", "first"), ("1999-04-14", "second")] and view.build == "1999-04-14"
    assert "There is no first" in refused(show, "first", "1998-01-01")
    show("second", "1999-07-14")
    assert two() == [("lost", "first"), ("1999-07-14", "second")]
    character(name="ronin", build="1999-07-14", model=0)        # a click in the list keeps both versions
    assert two() == [("lost", "first"), ("1999-07-14", "second")] and camera() != far
    assert bpy.ops.rewr_view.character(name="ronin", build="lost") == {"FINISHED"}     # the menu has the left one now
    assert two() == [("1999-07-14", "first"), ("lost", "second")]
    character(name="ronin", model=1, build="lost")              # July's has one model
    assert view.model == 0 and len(two()) == 2
    character(name="raziel", build="lost")                      # only the Lost Levels have him
    assert two() == [("lost", "")] and not view.character_first and not addon._side_by_side(view)
    assert "Only one version of Raziel is here" in refused(show, "mode", "COMPARE") and two() == [("lost", "")]
    character(name="ronin", build="lost")
    show("mode", "COMPARE")
    bpy.ops.rewr_view.character()                               # the button in the bar
    assert two() == [("lost", "")]
    show("mode", "COMPARE")
    show("mode", "LEVEL")
    assert not addon._objects("character") and not addon._side_by_side(view)
    character(name="ronin", build="lost")
    assert two() == [("lost", "")], "from the room it is one version"
    show("mode", "LEVEL")
    show("mode", "COMPARE")
    assert (view.first, view.second) == room, "the room lost its versions"
    show("mode", "LEVEL")


def test_the_versions_in_the_menus():
    character(name="ghoul", build="1999-07-14")
    assert addon._versions_on_show(view) == "-1999-04-14 1999-07-14 -lost", addon._versions_on_show(view)
    character(name="morlock", build="lost")
    addon._CASTS.clear()                                        # the timer did not come to the others yet
    assert addon._versions_on_show(view) == "-1999-04-14 -1999-07-14 -lost"
    show("mode", "COMPARE")
    assert addon._versions_on_show(view) == "1999-04-14 1999-07-14 lost" and addon._two(view) == ("1999-07-14", "lost")
    whole, addon._character_versions = addon._character_versions, lambda view: [("a", 1, False), ("b", 1, True), ("c", None, False)]
    assert addon._versions_on_show(view) == "a b= -c"
    addon._character_versions = whole
    show("mode", "LEVEL")
    assert addon._versions_on_show(view) == view.versions and addon._two(view) == (view.first, view.second)


def test_what_each_view_shows():
    """The areas are not real ones here: view.py does that."""
    character(name="morlock", build="lost")
    left, right = SimpleNamespace(as_pointer=lambda: 1), SimpleNamespace(as_pointer=lambda: 2)
    addon._SIDE["screen"] = 1, 2
    try:
        assert [addon._build_in(view, a) for a in (left, right, None)] == ["lost"] * 3
        show("mode", "COMPARE")
        assert [addon._build_in(view, a) for a in (left, right, None)] == ["1999-07-14", "lost", "lost"]
    finally:
        del addon._SIDE["screen"]


def test_read_the_files_of_a_character_again():
    view.open_unit = ""
    character(name="morlock", build="lost")
    show("mode", "COMPARE")
    for o in addon._objects("character"):
        o["old"] = True
    bpy.ops.rewr_view.reload()
    assert len(two()) == 2 and (CAST, "lost", "morlock", 0) in addon._MODELS and addon._character_changes(view)
    assert not any("old" in o for o in addon._objects("character")), "the files can be other ones, and it shows the old mesh"
    open_room("test1")


def test_a_character_without_a_room():
    view.open_unit = ""
    character(name="ronin", build="lost")
    assert "Open a room first" in refused(show, "mode", "LEVEL")
    assert on_view()[0] == "CHARACTER"
    open_room("test1")
    assert view.mode == "LEVEL"


# --- animations: they start with the game folder of the characters, so this part also runs alone ---

def clip(number):
    result = bpy.ops.rewr_view.clip(number=number)
    bpy.ops.ed.undo_push(message="Animation %d" % number)
    return result


def as_it_is(build=""):
    """The places of the mesh in game units, not rounded. `build`: of this one of two versions."""
    me = next(o for o in addon._objects("character") if build in ("", o["rewr_build"])).data
    out = np.zeros(len(me.vertices) * 3, "f")
    me.vertices.foreach_get("co", out)
    return out.reshape(-1, 3) / addon.SCALE


def in_pose(number, time, stay=True, build="lost"):
    """The mesh is where the library has it at that time."""
    model, animation = addon._model(build, "morlock", 0), addon._library("animation")
    want = model.posed(*animation.pose(addon._moves(build, "morlock", number), time, stay))[0]
    return np.allclose(as_it_is(build), want, atol=0.01)


def users_time():
    """(frame, part of it, preview range on, its start, its end, and what an animation does not change or gives back)."""
    s = bpy.context.scene
    return s.frame_current, round(s.frame_subframe, 3), s.use_preview_range, s.frame_preview_start, s.frame_preview_end, \
        s.show_keys_from_selected_only, s.frame_start, s.frame_end


def marks():
    """The frames of the keys in the timeline."""
    data = addon._objects("character")[0].animation_data
    curves = data.action.layers[0].strips[0].channelbag(data.action_slot).fcurves if data else ()
    return [round(k.co.x, 3) for c in curves for k in c.keyframe_points]


def test_an_animation():
    cast_game()
    s = bpy.context.scene
    s.render.fps = 24
    character(name="morlock", build="lost")
    assert (view.clip, addon._clip_label(s, "lost")) == (0, "Stance   key 1 of 1") and in_pose(0, 0), "it does not open with its stance"
    assert [(row.number, row.name) for row in view.clips] == [
        (-1, "No Animation"), (0, "Stance"), (1, "Walk / Attack 2"), (2, "Walk, arms / Attack 2, arms..."), (3, "Attack 1"), (4, "Animation 4")]
    assert [bool(row.problem) for row in view.clips] == [False] * 4 + [True, False] and view.clip_row == 1
    assert clip(1) == {"FINISHED"} and view.clip_row == 2
    assert users_time()[:5] == (0, 0, True, 0, 5) and marks() == [0, 2.4, 4.8], (users_time(), marks())
    for frame in (3, 0, 5, 400):                                # at 5 it is behind the last key: that pose stays
        s.frame_set(frame)
        assert in_pose(1, frame * 1000 / 24), frame
    s.frame_set(3)
    assert addon._clip_label(s, "lost") == "Walk / Attack 2   key 2 of 3" and len(addon._objects("character")) == 1
    assert "0xa0" in refused(clip, 3) and view.clip == 1 and in_pose(1, 125), "a damaged one takes the place of the good one"
    assert clip(-1) == {"FINISHED"} and marks() == [] and not addon._clip_label(s, "lost")
    assert np.allclose(as_it_is(), addon._model("lost", "morlock", 0).rest()[0], atol=0.01)


def test_from_key_to_key():
    s = bpy.context.scene
    clip(1)
    ms = lambda: round(addon._time(s), 1)                       # noqa: E731
    for to, time in (("NEXT", 100), ("NEXT", 200), ("NEXT", 200), ("BACK", 100), ("FIRST", 0), ("BACK", 0), ("LAST", 200)):
        assert bpy.ops.rewr_view.key(to=to) == {"FINISHED"} and ms() == time and in_pose(1, time), (to, ms())
    s.frame_set(3)                                              # 125 ms: between two keys
    bpy.ops.rewr_view.key(to="BACK")
    assert ms() == 100
    view.speed = 0.5
    assert ms() == 100 and marks() == [0, 4.8, 9.6] and s.frame_preview_end == 10 and in_pose(1, 100), (ms(), marks())
    view.speed = 1
    assert ms() == 100 and s.frame_preview_end == 5
    bpy.ops.rewr_view.key(to="LAST")
    view.stay = False
    assert in_pose(1, 200, False) and not in_pose(1, 200)
    view.stay = True
    assert in_pose(1, 200)
    clip(-1)
    assert not bpy.ops.rewr_view.key.poll() and not bpy.ops.rewr_view.play.poll()


def test_the_bones_of_a_pose():
    clip(1)
    seen, draw = [], addon._draw_batch
    addon._draw_batch = lambda known, triangles, *a: seen.append(triangles()[0]) if known not in addon._BATCHES else None
    try:
        view.show_bones = True
        for frame in (0, 0, 3):
            bpy.context.scene.frame_set(frame)
            addon._draw_bones(view)
            addon._BATCHES.setdefault((addon.BONES, "lost"), None)
        addon._draw_bones(view)
        assert len(seen) == 3 and not np.allclose(seen[1], seen[2]), "the bones do not move"
    finally:
        view.show_bones, addon._draw_batch = False, draw


def test_the_scene_gets_its_time_back():
    s = bpy.context.scene
    open_room("test1")
    for mine in ((17, 0, True, 3, 9), (40, 0.5, False, 0, 0), (-5, 0, False, 20, 30)):
        s.use_preview_range = True
        s.frame_preview_start, s.frame_preview_end = mine[3:]
        s.use_preview_range, s.show_keys_from_selected_only = mine[2], mine[0] != 40
        s.frame_set(mine[0], subframe=mine[1])
        before = users_time()
        assert before[:5] == mine, before
        ways = [lambda: show("mode", "LEVEL"), lambda: clip(-1), lambda: open_room("test2"), lambda: (bpy.ops.rewr_view.map(), show("mode", "LEVEL"))]
        for i, away in enumerate(ways):
            character(name="morlock", build="lost")
            clip(1)
            s.frame_set(4)
            character(name="ronin", build="lost") if i == 1 else character(name="morlock", build="1999-07-14")
            assert i == 1 or users_time() != before and not s.show_keys_from_selected_only
            character(name="morlock", build="lost")
            assert view.kept
            away()
            assert users_time() == before and not view.kept, (i, before, users_time())
            assert not bpy.data.actions, "a mark is left over"
            show("mode", "LEVEL")


def test_undo_of_an_animation():
    s = bpy.context.scene
    open_room("test1")
    s.frame_set(33)
    bpy.ops.ed.undo_push(message="Frame 33")
    before = users_time()
    view.character = ""                                         # so that it opens with its stance
    character(name="morlock", build="lost")
    clip(1)
    s.frame_set(3)
    clip(2)
    s.frame_set(2)
    addon._BATCHES[addon.BONES, "lost"] = "those of the attack"
    bpy.ops.ed.undo()
    assert (addon.BONES, "lost") not in addon._BATCHES
    s = bpy.context.scene
    scene_view()
    assert view.clip == 1 and in_pose(1, addon._time(s)) and marks() == [0, 2.4, 4.8], (view.clip, addon._time(s))
    bpy.ops.ed.undo()
    scene_view()
    assert view.clip == 0 and in_pose(0, 0)
    bpy.ops.ed.undo()
    scene_view()
    assert view.mode == "LEVEL" and users_time() == before and not view.kept, users_time()
    bpy.ops.ed.redo()
    bpy.ops.ed.redo()
    scene_view()
    assert view.clip == 1 and in_pose(1, addon._time(bpy.context.scene)) and view.kept
    show("mode", "LEVEL")
    assert users_time() == before


def test_a_saved_file_with_an_animation():
    open_room("test1")
    bpy.context.scene.frame_set(33)
    before = users_time()
    character(name="morlock", build="lost")
    clip(1)
    bpy.context.scene.frame_set(3)
    path = os.path.join(GAME.name, "animation.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    addon._forget()
    bpy.ops.wm.open_mainfile(filepath=path)
    scene_view()
    assert view.clip == 1 and marks() == [0, 2.4, 4.8]
    bpy.context.scene.frame_set(2)                              # before the files are read again: it stays as it was
    addon._read_again()
    assert in_pose(1, 2000 / 24) and addon._clip_label(bpy.context.scene, "lost").startswith("Walk")
    show("mode", "LEVEL")
    assert users_time() == before, users_time()
    os.remove(path)


def test_the_animation_in_another_version():
    s = bpy.context.scene
    character(name="morlock", build="lost")
    clip(1)
    s.frame_set(3)
    character(name="morlock", build="1999-07-14")               # the walk has another number there, and the time stays
    assert view.clip == 0 and s.frame_current == 3 and in_pose(0, 125, build="1999-07-14")
    character(name="morlock", build="lost")
    assert view.clip == 1
    clip(4)
    character(name="morlock", build="1999-07-14")               # it has no number 4
    assert view.clip == -1
    character(name="morlock", build="lost")
    assert view.clip == -1, "it moves again"
    clip(1)
    s.frame_set(3)
    character(name="ronin", build="lost")                       # its file has no animation that can be read
    assert view.clip == -1 and len(view.clips) == 3 and all(row.problem for row in view.clips[1:])
    character(name="morlock", build="lost")
    assert (view.clip, s.frame_current) == (0, 0), "another character does not begin with its stance"
    clip(1)
    s.frame_set(3)
    character(name="lamp", build="lost")                        # its stance is as long
    assert (view.clip, s.frame_current, len(marks())) == (0, 0, 3), "it goes on where the other one was"
    open_room("test1")
    s.frame_set(4)
    character(name="lamp", build="lost")
    assert (view.clip, s.frame_current) == (0, 0), "the frame of the room is the time of the animation"


def test_a_model_that_is_a_flat_picture():
    character(name="morlock", build="lost")
    clip(1)
    flat = addon._model("lost", "morlock", 1)
    parents, flat.parents = flat.parents, [-1]
    try:
        character(name="morlock", build="lost", model=1)
        assert view.clip == -1 and not view.kept
        assert len(view.clips) == 1, "it has a list of animations"
        show("mode", "COMPARE")
        assert (view.model, len(view.clips), view.clip_first, view.clip) == (1, 1, -1, -1) and addon._character_changes(view)
        bpy.ops.rewr_view.character()
    finally:
        flat.parents = parents


def test_play_ends_at_the_last_key():
    """Without a window nothing plays: the frames come from here."""
    s = bpy.context.scene
    character(name="morlock", build="lost")
    clip(1)
    playing, addon._playing = addon._playing, lambda: True
    try:
        for frame in (4, 0, 1):
            s.frame_set(frame)
        assert in_pose(1, 1000 / 24) and "ended" not in addon._LAST, "Repeat does not begin again"
        view.repeat = False
        for frame in (4, 0):                                    # Blender begins again
            s.frame_set(frame)
        assert in_pose(1, 200) and addon._LAST["ended"]
        addon._playing = lambda: False
        addon._stop_at_the_end()
        assert round(addon._time(s)) == 200 and in_pose(1, 200) and not addon._LAST
        s.frame_set(0)                                          # a click in the timeline goes back
        assert in_pose(1, 0)
        addon._playing = lambda: True
        for frame in (0, 2):
            s.frame_set(frame)
        clip(2)                                                 # another one while it plays: that is no end
        assert "ended" not in addon._LAST and in_pose(2, 0) and s.frame_current == 0
        clip(1)
        s.frame_set(4)
        view.mode = "LEVEL"                                     # no longer ours
        s.frame_set(0)
        assert "ended" not in addon._LAST
    finally:
        view.mode, view.repeat, addon._playing = "CHARACTER", True, playing
        addon._LAST.clear()
        if bpy.app.timers.is_registered(addon._stop_at_the_end):
            bpy.app.timers.unregister(addon._stop_at_the_end)


def test_a_click_beside_the_button():
    character(name="morlock", build="lost")
    view.clip_row = 2
    assert view.clip == 1
    view.clip_row = 4                                           # the damaged one
    assert view.clip == 1
    view.clip_row = 0
    assert view.clip == -1
    addon._clip_row_update(SimpleNamespace(clips=[view.clips[4]], clip_row=0, clip=1, clip_first=-1), None)       # and it is no error


def compared(first="1999-04-14"):
    """The morlock of that version beside that of the Lost Levels."""
    show("mode", "LEVEL") if view.open_unit else open_room("test1")
    view.character = ""                                         # so that it opens with its stance
    character(name="morlock", build="lost")
    show("mode", "COMPARE")
    show("first", first)
    return bpy.context.scene


def test_the_list_of_two_versions():
    s = compared()
    assert [(r.first, r.number, r.name, r.change, r.missing) for r in view.clips] == [
        (-1, -1, "No Animation", "", ""), (1, 0, "Stance", "same", ""), (0, 1, "Walk / Attack 2", "changed", ""),
        (2, 2, "Walk, arms / Attack 2, arms...", "same", ""), (3, -1, "Animation 3", "changed", "Damaged in Lost Levels"),
        (-1, 4, "Animation 4", "added", "Not in Apr 99")], [(r.first, r.number, r.name, r.change, r.missing) for r in view.clips]
    assert (view.clip_first, view.clip, view.clip_row) == (1, 0, 1) and not any(r.problem for r in view.clips)
    assert [addon._clip_number(r) for r in view.clips] == ["", "0", "1", "2", "3", "4"]
    assert view.clips[2].about.split("\n") == ["Apr 99: Animation 0: Walk / Attack 2. 4 keys", "Lost Levels: Animation 1: Walk / Attack 2. 3 keys"]
    show("second", "1999-04-14")                                # they change places
    assert [(r.first, r.number, r.change) for r in view.clips][1:] == [(1 - i, i, c) for i, c in ((0, "changed"), (1, "same"))] + [
        (2, 2, "same"), (-1, 3, "changed"), (4, -1, "removed")], [(r.first, r.number, r.change) for r in view.clips]
    fits = lambda: [bool(f) for f in addon.REWR_VIEW_UL_clips.filter_items(SimpleNamespace(bitflag_filter_item=1), None, view, "clips")[0]]     # noqa: E731
    view.only_changed = True
    assert fits() == [True, True, False, False, True, True]
    view.clip_search = "stance"
    assert not any(fits())
    view.only_changed = False
    assert fits() == [False, False, True, False, False, False]
    view.clip_search = "4"
    assert fits() == [False] * 5 + [True]
    view.clip_search = "attack 1"                               # so is its name in the left version only
    assert fits() == [False, False, False, True, True, False]
    view.clip_search, view.only_changed = "", True
    bpy.ops.rewr_view.character()
    assert all(fits()) and not any(r.change or r.missing for r in view.clips), "one version hides animations"
    view.only_changed = False
    assert s.rewr_viewer.clip == view.clip


def test_two_versions_move_at_the_same_time():
    s = compared()
    for o in addon._objects("character"):
        o["old"] = True
    bpy.ops.rewr_view.clip(number=1, first=0)
    assert all("old" in o for o in addon._objects("character")), "each animation makes the meshes again, and the views flicker"
    bpy.data.objects.remove(addon._objects("character")[0])
    bpy.ops.rewr_view.clip(number=1, first=0)
    assert len(two()) == 2, "what the user deleted does not come back"
    assert s.frame_preview_end == 15 and marks() == [0, 4.8, 9.6, 14.4], (s.frame_preview_end, marks())        # April's is longer
    for frame in (0, 3, 6, 15):                                 # the shorter one waits at its last key
        s.frame_set(frame)
        assert in_pose(0, min(frame * 1000 / 24, 600), build="1999-04-14") and in_pose(1, min(frame * 1000 / 24, 200)), frame
    assert (addon._clip_label(s, "1999-04-14"), addon._clip_label(s, "lost")) == ("Walk / Attack 2   key 4 of 4", "Walk / Attack 2   key 3 of 3")
    s.frame_set(14)
    bpy.ops.rewr_view.key(to="BACK")
    assert round(addon._time(s)) == 400 and addon._clip_label(s, "1999-04-14").endswith("key 3 of 4")
    view.stay = False
    assert in_pose(0, 400, False, "1999-04-14") and in_pose(1, 200, False)
    view.stay = True
    playing, addon._playing, view.repeat = addon._playing, lambda: True, False
    try:
        for frame in (14, 0):
            s.frame_set(frame)
        assert in_pose(0, 600, build="1999-04-14") and in_pose(1, 200), "the end is not that of the longer one"
    finally:
        addon._playing, view.repeat = playing, True
        addon._LAST.clear()
        bpy.app.timers.unregister(addon._stop_at_the_end)


def test_an_animation_that_one_version_has():
    s = compared()
    straight = lambda build: np.allclose(as_it_is(build), addon._model(build, "morlock", 0).rest()[0], atol=0.01)        # noqa: E731
    view.clip_row = 5                                           # a click beside the button
    assert (view.clip_first, view.clip) == (-1, 4) and straight("1999-04-14") and in_pose(4, 0)
    s.frame_set(2)
    assert straight("1999-04-14") and in_pose(4, 2000 / 24) and not straight("lost")
    assert (addon._clip_label(s, "1999-04-14"), addon._clip_label(s, "lost")) == ("Not in Apr 99", "Animation 4   key 1 of 2")
    bpy.ops.rewr_view.clip(first=3)
    s.frame_set(4)
    assert straight("lost") and in_pose(3, 4000 / 24, build="1999-04-14") and marks() == [0, 2.4, 4.8]
    assert addon._clip_label(s, "lost") == "Damaged in Lost Levels"
    show("second", "1999-07-14")                                # July has no number 3, but the left one stays
    assert (view.clip_first, view.clip) == (3, -1) and addon._clip_label(s, "1999-07-14") == "Not in Jul 99"
    show("second", "lost")
    show("first", "1999-07-14")
    assert (view.clip_first, view.clip) == (-1, -1) and not view.kept and not marks()
    assert not addon._clip_label(s, "lost")
    compared()
    bpy.ops.rewr_view.clip(first=3)
    show("second", "1999-04-14")                                # what only the left one shows goes with it
    assert (view.clip_first, view.clip) == (-1, 3) and in_pose(3, 0, build="1999-04-14")
    bpy.ops.rewr_view.character()
    assert (view.clip_first, view.clip) == (-1, 3)
    bpy.ops.rewr_view.clip(number=0, first=2)                   # with one version there is no left one
    assert (view.clip_first, view.clip) == (-1, 0)


def test_the_animation_stays_with_two_versions():
    s = compared()
    bpy.ops.rewr_view.clip(number=1, first=0)
    s.frame_set(3)
    show("first", "1999-07-14")
    assert (view.clip_first, view.clip, s.frame_current) == (0, 1, 3) and in_pose(0, 125, build="1999-07-14") and in_pose(1, 125)
    show("second", "1999-07-14")
    assert (view.clip_first, view.clip, s.frame_current) == (1, 0, 3)
    character(name="lamp", build="lost")                        # it is alone, and begins with its stance
    assert (view.character_first, view.clip_first, view.clip, s.frame_current) == ("", -1, 0, 0)
    character(name="morlock", build="lost")
    show("mode", "COMPARE")
    character(name="ronin", build="lost")
    character(name="morlock", build="lost")
    assert (view.character_first, view.clip_first, view.clip) == ("1999-07-14", 1, 0), "the left one has another stance"


def test_undo_and_a_file_with_two_versions():
    open_room("test1")
    bpy.context.scene.frame_set(33)
    bpy.ops.ed.undo_push(message="Frame 33")
    before = users_time()
    s = compared()
    clip_of_both = lambda: (bpy.ops.rewr_view.clip(number=1, first=0), bpy.ops.ed.undo_push(message="Both"))    # noqa: E731
    clip_of_both()
    s.frame_set(6)
    bpy.ops.rewr_view.character()
    bpy.ops.ed.undo_push(message="One")
    bpy.ops.ed.undo()
    scene_view()
    s = bpy.context.scene
    assert len(two()) == 2 and (view.clip_first, view.clip) == (0, 1)
    assert in_pose(0, addon._time(s), build="1999-04-14") and in_pose(1, min(addon._time(s), 200))
    s.frame_set(3)
    path = os.path.join(GAME.name, "two.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    addon._forget()
    bpy.ops.wm.open_mainfile(filepath=path)
    scene_view()
    s = bpy.context.scene
    assert len(two()) == 2 and addon._side_by_side(view) and not addon._character_changes(view)
    addon._read_again()
    assert addon._character_changes(view) and addon._clip_label(s, "1999-04-14").startswith("Walk")
    s.frame_set(6)
    assert in_pose(0, 250, build="1999-04-14") and in_pose(1, 200)
    show("mode", "LEVEL")
    assert users_time() == before and not bpy.data.actions, users_time()
    os.remove(path)


def test_what_changed():
    show("mode", "LEVEL")
    character(name="morlock", build="lost")
    context = false_context(None)
    panel = next(p for p in addon.PANELS if p.bl_label == "What changed" and getattr(p, "bl_category", "") == "Characters")
    assert not panel.poll(context)
    compared()
    assert panel.poll(context)
    faces, pairs = addon._character_changes(view)
    assert (faces.same, faces.removed, faces.new, faces.painted, faces.moved) == (9, 1, 1, 1, 0), faces
    texts = drawn(addon.draw_character_changes, view)
    assert texts == ["Same faces", "9", "Removed", "1", "New", "1", "Same place, another texture", "1", "Bones", "3", "Same animations", "2",
                     "Changed", "2", "Only in Apr 99", "0", "Only in Lost Levels", "1"], texts
    assert addon._clip_change(pairs[3][1], pairs[3][1]) == "", "both are damaged"
    texts = drawn(addon.draw_character, view)
    assert texts[:1] == ["Turelim (morlock)"] and texts[-8:] == ["Version", "Apr 99 to Lost Levels", "Faces", "10", "Bones", "3", "Animations", "4 to 5"], texts
    show("first", "1999-07-14")
    before = addon._COMPARED.copy()
    key = CAST, "morlock", "1999-07-14", "lost", "character", 0
    faces, pairs = addon._COMPARED[key]
    addon._COMPARED[key] = faces, [p for p in pairs if p[0]]
    assert drawn(addon.draw_character_changes, view)[:2] == ["The model and its animations are the same", "The files differ in what is not shown here"]
    addon._COMPARED[key][0].painted = 1
    assert drawn(addon.draw_character_changes, view)[0] == "Same faces", "another texture is a difference"
    faces.painted = 0
    addon._COMPARED.update(before)
    assert drawn(addon.draw_character_changes, view)[0] == "Same faces"
    show("mode", "LEVEL")


def test_the_portrait_is_in_the_stance():
    who = addon._cast("lost")["morlock"]
    model, portrait = addon._model("lost", "morlock", 0), addon._library("portrait")
    want = model.posed(*addon._library("animation").pose(addon._moves("lost", "morlock", 0), 0))[0]
    addon._faces().pop(who.digest, None)
    addon._add_face("lost", who)
    pixels = np.array(addon._faces()[who.digest].image_pixels_float).reshape(96, 96, 4)[::-1]
    drawn, straight = portrait.draw(want, model) / 255, portrait.draw(model.rest()[0], model) / 255
    assert np.allclose(pixels, drawn, atol=0.01) and not np.allclose(pixels, straight, atol=0.01)
    ronin = addon._model("lost", "ronin", 0)
    assert np.allclose(addon._opening("lost", addon._cast("lost")["ronin"], ronin), ronin.rest()[0])


failed = 0
bpy.ops.ed.undo_push(message="Start")
TESTS = [k for k in globals() if k.startswith("test_")]
CAST_FIRST, MOVES_FIRST = map(TESTS.index, ("test_a_character", "test_an_animation"))
PARTS = {"rooms": TESTS[:CAST_FIRST], "characters": TESTS[CAST_FIRST:MOVES_FIRST], "animations": TESTS[MOVES_FIRST:]}
for name, test in [(k, globals()[k]) for k in PARTS.get(sys.argv[-1], TESTS)]:
    try:
        test()
        print("ok    ", name)
    except Exception:
        failed += 1
        print("FAILED", name)
        traceback.print_exc()
bpy.context.scene.frame_set(12)
before = users_time()
if sys.argv[-1] != "rooms":
    character(name="morlock", build="lost")
    show("mode", "COMPARE")
    bpy.ops.rewr_view.clip(number=1, first=0)
addon.unregister()
if users_time() != before:
    failed += 1
    print("FAILED the add-on goes, and the time is", users_time(), "and was", before)
for p, poll in POLLS.items():
    if p.__dict__.get("poll") is not poll:
        failed += 1
        print("FAILED", p.__name__, "has another poll")
if script() is not None or POLLS and "mine" not in [t.as_string() for t in bpy.data.texts]:
    failed += 1
    print("FAILED the texts are", list(bpy.data.texts))
left = [n for n, f in addon.HANDLERS if f in getattr(bpy.app.handlers, n)] + \
    [f.__name__ for f in getattr(bpy.types.VIEW3D_HT_tool_header.draw, "_draw_funcs", ()) if f.__module__ == addon.__name__]
if left:
    failed += 1
    print("FAILED the add-on left", left)
GAME.cleanup()
print("%d failed" % failed)
sys.stdout.flush()
sys.stderr.flush()
os._exit(failed > 0)
