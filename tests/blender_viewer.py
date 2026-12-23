"""The viewer add-on in a Blender without a window, on invented rooms.

    blender -b --factory-startup -P editor/tests/blender_viewer.py
"""

import importlib.util
import os
import sys
import tempfile
import traceback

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
add_unit("test9", to="test12,1", more=[(5, "test8,1", (0, 0, 0)), (6, "warpgate,1", (0, 0, 0)), (7, "test9,2", (0, 0, 0))])
open(os.path.join(GAME.name, "lost", "index.txt"), "w").close()

spec = importlib.util.spec_from_file_location("rewraithed_viewer", os.path.join(EDITOR, "blender", "rewraithed_viewer.py"))
addon = importlib.util.module_from_spec(spec)
sys.modules["rewraithed_viewer"] = addon
spec.loader.exec_module(addon)
addon.register()
view = bpy.context.scene.rewr_viewer


def shown(kind="room"):
    return sorted((o.name, tuple(round(c, 4) for c in o.location)) for o in addon._objects(kind))


def points(kind="room"):
    me = addon._objects(kind)[0].data
    out = np.zeros(len(me.vertices) * 3, "f")
    me.vertices.foreach_get("co", out)
    return np.round(out.reshape(-1, 3) / addon.SCALE).astype(int)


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
    moved = points("object") - lamp
    assert not moved[:6].any() and (moved[6:] == (0, 0, -15)).all(), moved
    view.realm = "MATERIAL"
    assert (points() == room.positions["material"]).all() and (points("object") == lamp).all()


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
    assert [m.name for m in bpy.data.meshes if "(lost)" in m.name and " object" not in m.name and " portal" not in m.name] \
        == ["test4 (lost)"]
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
    out = {}
    for o in addon._objects(kind):
        me = o.data
        co = np.zeros(len(me.vertices) * 3, "f")
        me.vertices.foreach_get("co", co)
        out[o.name] = np.round((co.reshape(-1, 3) + np.array(o.location)) / addon.SCALE).astype(int)
    return out


def camera():
    region = next(a for a in bpy.context.window_manager.windows[0].screen.areas if a.type == "VIEW_3D").spaces.active.region_3d
    return tuple(region.view_location), region.view_distance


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
    assert [(c.kind, c.element.key) for c in addon._changes(view)[1]] == [("added", "object:77")]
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
    addon._after_undo()                                 # there is no window to change here: view.py does that


def test_go_to_a_change():
    show("second", "1999-04-14")
    show("first", "retail")
    change = addon._changes(view)[1]
    assert [(c.kind, c.element.key) for c in change] == [("removed", "object:77")]
    next(a for a in bpy.context.window_manager.windows[0].screen.areas if a.type == "VIEW_3D").spaces.active.region_3d.view_distance = 900
    bpy.ops.rewr_view.go(index=0)
    place = np.array(change[0].element.place) * addon.SCALE
    assert np.allclose(bpy.context.scene.cursor.location, place) and np.allclose(camera()[0], place)
    assert camera()[1] <= addon.NEAR
    show("first", "1999-02-04")                           # the places are retail's: february's lamp was moved to them
    bpy.ops.rewr_view.go(index=0)
    assert np.allclose(bpy.context.scene.cursor.location, place)
    assert bpy.ops.rewr_view.go(index=99) == {"CANCELLED"}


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
    assert sorted(names) == sorted(["test1 (retail)"] * 2 + ["test1 (retail) portal", "test1 (retail) object"]), names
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


failed = 0
bpy.ops.ed.undo_push(message="Start")
for name, test in [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]:
    try:
        test()
        print("ok    ", name)
    except Exception:
        failed += 1
        print("FAILED", name)
        traceback.print_exc()
addon.unregister()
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
