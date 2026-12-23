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
GAME.cleanup()
print("%d failed" % failed)
sys.stdout.flush()
sys.stderr.flush()
os._exit(failed > 0)
