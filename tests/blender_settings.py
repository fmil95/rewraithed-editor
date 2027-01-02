"""Both add-ons in a Blender without a window, installed as a user does it: their settings, and the level editor's boxes
for music and lights.

    blender -b --factory-startup -P editor/tests/blender_settings.py

One part of the tests, so that the parts can run at the same time: "-- folders", "-- music" or "-- lights" at the end.
"""

import os
import shutil
import sys
import tempfile
import traceback
from types import SimpleNamespace
from unittest.mock import patch

import addon_utils
import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EDITOR = os.path.dirname(HERE)
sys.path[:0] = [EDITOR, HERE]
sys.dont_write_bytecode = True

import rooms  # noqa: E402
from test_viewer import image, level, roomsettings  # noqa: E402

sys.path.remove(EDITOR)
for name in [n for n in sys.modules if n.split(".")[0] == "viewer"]:
    del sys.modules[name]           # the add-ons have to find it themselves
for name in ("REWRAITHED_GAME", "REWRAITHED_REMASTER"):
    os.environ.pop(name, None)

TMP = tempfile.TemporaryDirectory()
os.environ["REWRAITHED_REMASTER"] = TMP.name        # not the one that Steam has
ADDONS = os.path.join(TMP.name, "addons")           # away from the library, as Install from Disk does it
os.mkdir(ADDONS)
for name in ("rewraithed_viewer", "rewraithed_editor"):
    shutil.copy(os.path.join(EDITOR, "blender", name + ".py"), ADDONS)
sys.path.insert(0, ADDONS)
viewer, editor = (addon_utils.enable(n, default_set=True) for n in ("rewraithed_viewer", "rewraithed_editor"))
V, E = (bpy.context.preferences.addons[m.__name__].preferences for m in (viewer, editor))
KEYS = (V, "game_dir"), (V, "library_dir"), (E, "game_dir"), (E, "tools_dir")


DATES = {"february": (1999, 2, 4), "april": (1999, 4, 14), "june": (1999, 6, 18), "july": (1999, 7, 14)}


def game(name, *exes, **discs):
    """A Rewraithed Folder: `discs` is folder -> build of its levels."""
    root = os.path.join(TMP.name, name)
    for folder, build in discs.items():
        path = os.path.join(root, *folder.split("__"))
        os.makedirs(path)
        with open(os.path.join(path, "game.bin"), "wb") as f:
            f.write(image({"test1": rooms.drm("test1", build="july" if build == "june" else build)}, DATES[build], rooms.program()))
    for exe in exes:
        open(os.path.join(root, exe), "w").close()
    return root


def settings(viewer_game="", viewer_editor="", editor_game="", editor_editor=""):
    for (prefs, key), value in zip(KEYS, (viewer_game, viewer_editor, editor_game, editor_editor)):
        setattr(prefs, key, value)


def test_names_and_examples():
    for prefs, key in KEYS:
        p = prefs.bl_rna.properties[key]
        assert p.name in ("Rewraithed Folder", "Rewraithed Editor Folder"), p.name
        assert "Example: C:\\Games\\" in p.description, p.description
    assert "disc_path" not in E.bl_rna.properties


def test_nothing_is_set():
    settings()
    assert viewer._found() == [("Set the Rewraithed Folder", "", "ERROR")]
    assert "Rewraithed Folder" in editor._setup_problem()
    settings(TMP.name)
    assert "Rewraithed Editor Folder" in viewer._found()[0][0]


def test_set_once_for_both():
    root = game("one", "rewraithed.exe", disc="july", proto__x="april")
    disc = os.path.join(root, "disc", "game.bin")
    for one in ((root, EDITOR), ("", "", root, EDITOR)):
        settings(*one)
        assert viewer._found() == [("Apr 14, 1999", os.path.join("proto", "x", "game.bin"), "CHECKMARK"),
                                   ("Retail", os.path.join("disc", "game.bin"), "CHECKMARK"),
                                   ("Uncut", "Start the game once with -uncut", "INFO")], viewer._found()
        assert editor._setup_problem() is None and editor._disc_path() == disc, editor._setup_problem()
    other = game("other", "rewraithed.exe", disc="july")
    settings(root, EDITOR, other)
    assert (viewer._game_dir(), editor._game_dir()) == (root, other)        # its own setting comes first


def test_a_folder_near_the_right_one():
    root = os.path.join(TMP.name, "one")
    for near in ("leveldump", "blender", "viewer", "leveldump" + os.sep):
        settings(root, os.path.join(EDITOR, near))
        assert viewer._found()[0][2] == "CHECKMARK" and editor._tools_dir() == os.path.join(EDITOR, "leveldump"), near
    above = os.path.join(TMP.name, "above")
    os.mkdir(above)
    for part in ("leveldump", "viewer"):
        shutil.copytree(os.path.join(EDITOR, part), os.path.join(above, "editor", part))
    settings(root, above)
    assert editor._tools_dir() == os.path.join(above, "editor", "leveldump")
    settings(root, TMP.name)
    assert viewer._found()[0][2] == "ERROR" and editor._tools_dir() == ""


def copy_of_the_editor(name, change=None):
    """Another Rewraithed Editor Folder. `change`: (a text of viewer/__init__.py, another one for it)."""
    root = os.path.join(TMP.name, name)
    for part in ("leveldump", "viewer"):
        shutil.copytree(os.path.join(EDITOR, part), os.path.join(root, part), ignore=shutil.ignore_patterns("__pycache__"))
    if change:
        path = os.path.join(root, "viewer", "__init__.py")
        with open(path) as f:
            text = f.read()
        assert change[0] in text
        with open(path, "w") as f:
            f.write(text.replace(*change))
    return root


def test_another_library_is_read_at_once():
    """Python keeps the modules that it has. The folder in the settings counts, not the one that was first."""
    root, other = game("library", "rewraithed.exe", disc="july", proto__x="april"), copy_of_the_editor("other")
    home = lambda: os.path.dirname(os.path.dirname(viewer._library("sources").__file__))        # noqa: E731
    settings(root, EDITOR, root, other)
    assert home() == EDITOR, home()
    assert len(editor._prototype_discs()) == 1 and home() == EDITOR       # the level editor's folder is another one
    settings(root, other, root, EDITOR)
    assert home() == other, home()
    assert sys.modules["level"].__file__.startswith(other), sys.modules["level"].__file__
    bpy.context.scene.rewr_viewer.build = "retail"
    bpy.ops.rewr_view.open(unit="test1")
    settings(root, EDITOR)
    assert home() == EDITOR and not [p for p in sys.path if p.startswith(other)], sys.path
    bpy.ops.rewr_view.open(unit="test1")
    settings(root, "", "", EDITOR)
    bpy.ops.rewr_view.open(unit="test1")
    E.tools_dir = other                 # the viewer has no folder of its own: what it knows is from the other library
    assert home() == other and not viewer._BUILDS and not viewer._ROOMS


def test_a_library_of_another_version():
    root = game("version", "rewraithed.exe", disc="july")
    now = "VERSION = %r" % (viewer.bl_info["version"],)
    for name, text in (("older", "VERSION = (0, 1, 0)"), ("oldest", "")):       # the first ones did not have it
        settings(root, copy_of_the_editor(name, (now, text)))
        says, _, icon = viewer._found()[0]
        assert icon == "ERROR" and "%d.%d.%d" % viewer.bl_info["version"] in says and name in says, says
        viewer._read_maps()
        assert "%d.%d.%d" % viewer.bl_info["version"] in viewer._maps(bpy.context.scene.rewr_viewer)[1]
        try:
            bpy.ops.rewr_view.map()
            raise AssertionError("a map from a library of another version")
        except RuntimeError as e:
            assert "%d.%d.%d" % viewer.bl_info["version"] in str(e), e
    settings(root, EDITOR)
    assert viewer._found()[0] == ("Retail", os.path.join("disc", "game.bin"), "CHECKMARK"), viewer._found()


def test_the_july_disc_in_any_folder():
    root = game("july", "rewraithed-jly14.exe", proto__a="april", proto__july="july")
    settings(root, EDITOR)
    assert editor._disc_path() == os.path.join(root, "proto", "july", "game.bin"), editor._disc_path()
    assert editor._game_exe() == "rewraithed-jly14.exe" and editor._setup_problem() is None
    started = []
    editor.subprocess, kept = type("S", (), {"Popen": staticmethod(lambda cmd, cwd: started.append(cmd))}), editor.subprocess
    try:
        bpy.ops.rewraithed.launch()
        settings(os.path.join(TMP.name, "one"), EDITOR)
        bpy.ops.rewraithed.launch()
    finally:
        editor.subprocess = kept
    assert started[0][-2:] == ["-cd", os.path.join(root, "proto", "july", "game.bin")], started[0]
    assert "-cd" not in started[1]
    settings(game("june", proto__a="june"), EDITOR)              # it has July's layout, but it is another game
    assert "disc" in editor._setup_problem(), editor._setup_problem()


def test_the_launcher_gives_the_folders():
    root, own = game("given", disc="july"), game("chosen", "rewraithed.exe", disc="july")
    programs = os.path.join(TMP.name, "Rewraithed.app")
    os.mkdir(programs)
    open(os.path.join(programs, "rewraithed"), "w").close()
    settings("", EDITOR)
    with patch.dict(os.environ, REWRAITHED_GAME=root):
        assert (viewer._game_dir(), editor._game_dir()) == (root, root)
        assert "rewraithed.exe" in editor._setup_problem(), editor._setup_problem()
        with patch.dict(os.environ, REWRAITHED_PROGRAMS=programs), patch.object(editor.subprocess, "Popen") as started:     # a Mac
            assert editor._setup_problem() is None, editor._setup_problem()
            bpy.ops.rewraithed.launch()
            assert started.call_args.args[0][0] == os.path.join(programs, "rewraithed"), started.call_args
            assert started.call_args.kwargs["cwd"] == root, started.call_args
        settings(own, EDITOR)
        assert (viewer._game_dir(), editor._game_dir()) == (own, own)       # the user's own setting comes first


def index(root, *folder):
    """What the launcher leaves in a folder that is ready to edit."""
    os.makedirs(os.path.join(root, *folder), exist_ok=True)
    with open(os.path.join(root, *folder, "index.txt"), "w") as f:
        f.write("format 1\n")


def found(root):
    settings(root, EDITOR)
    return editor._found()


def ready(name):
    return name, "Ready to edit", "CHECKMARK"


def look(name, folder):
    return name, "Found in proto/%s. Look at it in the level viewer" % folder, "CHECKMARK"


def test_the_level_editor_shows_each_disc():
    root = game("many", "rewraithed.exe", disc="july", proto__february="february", proto__july="july", proto__x="june")
    index(root, "lost")
    assert found(root) == [
        ready("Retail"), look("Feb 4, 1999", "february"), look("Jun 18, 1999", "x"), look("Jul 14, 1999", "july"),
        ready("Lost Levels"),
        ("", "To edit a prototype, press Load Earlier Areas in the launcher", "INFO")], found(root)


def test_a_prototype_in_a_folder_with_its_date():
    root = game("dated", "rewraithed.exe", **{"disc": "july", "proto__1999-06-18": "june"})
    assert found(root) == [ready("Retail"), look("Jun 18, 1999", "1999-06-18"),
                           ("", "To edit a prototype, press Load Earlier Areas in the launcher", "INFO")], found(root)
    index(root, "proto", "1999-06-18", "areas")
    assert found(root) == [ready("Retail"), ready("Jun 18, 1999")], found(root)


def test_nothing_to_say_about_other_discs():
    root = game("plain", "rewraithed.exe", disc="july")
    assert found(root) == [ready("Retail")]
    root = game("only_july", "rewraithed-jly14.exe", proto__july="july")        # it is the game itself: ready
    assert found(root) == [ready("July 14 game")], found(root)
    root = game("no_program", disc="july", proto__february="february")
    assert found(root) == [(editor._setup_problem(), "", "ERROR")] and "rewraithed.exe" in found(root)[0][0]


def test_a_map_is_picked_for_the_level_editor_too():
    root = game("both", "rewraithed.exe", disc="july")
    settings(root, EDITOR)
    s = bpy.context.scene
    s.rewr_viewer.build = "retail"
    s.rewr_units.clear()
    for unit in ("city9", "test1"):
        s.rewr_units.add().name = unit
    s.rewr_unit = "city9"
    bpy.ops.rewr_view.open(unit="test1")
    assert s.rewr_unit == "test1"
    s.rewr_units.remove(1)
    s.rewr_unit = "city9"
    bpy.ops.rewr_view.open(unit="test1")
    assert s.rewr_unit == "city9", "the level editor does not have that room"
    index(root, "proto", "1999-06-18", "areas")
    s.rewr_version = "1999-06-18"                       # it is on another version of the game
    s.rewr_units.add().name = "test1"
    s.rewr_unit = "city9"
    bpy.ops.rewr_view.open(unit="test1")
    assert s.rewr_unit == "city9"
    s.rewr_version = "MAIN"


def rooms_of(root, *folder, **files):
    """Units in a folder that the game reads: name -> arguments of rooms.drm()."""
    where = os.path.join(root, *folder, "kain2", "area", "test", "bin")
    os.makedirs(where, exist_ok=True)
    for unit, kw in files.items():
        for ext, data in (("drm", rooms.drm(unit, **kw)), ("crm", rooms.crm())):
            with open(os.path.join(where, unit + "." + ext), "wb") as f:
                f.write(data)


def test_edit_this_room():
    root = game("edit", "rewraithed.exe", disc="july", proto__x="april")
    index(root, "lost")
    index(root, "uncut")
    rooms_of(root, "lost", test1={}, test2={})
    rooms_of(root, "uncut", test1={})
    settings(root, EDITOR)
    s = bpy.context.scene
    v = s.rewr_viewer
    ask = bpy.ops.rewr_view.edit
    viewer._close_room(v)
    assert not ask.poll(), "no room is open"
    v.build = "uncut"
    bpy.ops.rewr_view.open(unit="test1")
    assert not ask.poll() and "Uncut" in viewer._why_not_edit(v), viewer._why_not_edit(v)
    subject, viewer._subject = viewer._subject, lambda view: ("e3", *subject(view)[1:])
    try:
        assert not ask.poll() and "E3 Demo" in viewer._why_not_edit(v), viewer._why_not_edit(v)
    finally:
        viewer._subject = subject
    v.build = "1999-04-14"
    bpy.ops.rewr_view.open(unit="test1")
    try:
        ask()
        raise AssertionError("a prototype that the launcher has not extracted")
    except RuntimeError as e:
        assert "Load Earlier Areas" in str(e) and v.open_unit == "test1", e
    v.build = "lost"
    bpy.ops.rewr_view.open(unit="test2")
    v.clock = True
    assert ask() == {"FINISHED"}
    assert (s.rewr_open_unit, s["rewr_open_version"], s.rewr_version) == ("test2", "LOST", "LOST")
    assert not viewer._objects() and v.open_unit == "" and not ask.poll()
    v.clock = False
    s.rewr_open_unit, s.rewr_version = "", "MAIN"


def test_a_disc_without_a_folder():
    root = game("loose", "rewraithed.exe", disc="july", proto="april")
    assert [text for _, text, _ in found(root)] == [
        "Ready to edit", "Found in proto. Look at it in the level viewer",
        "To edit a prototype, press Load Earlier Areas in the launcher"], found(root)


def app(root, name, age=0, head=b"\x7fELF\x02\x01\x01\0AI\x02"):
    path = os.path.join(root, name)
    with open(path, "wb") as f:
        f.write(head)
    os.utime(path, (1e9 - age, 1e9 - age))


def test_the_appimage_is_the_game_on_linux():
    root = game("app", disc="july", proto__july="july")
    settings(root, EDITOR)
    assert "Rewraithed AppImage" in editor._setup_problem(), editor._setup_problem()
    app(root, "Rewraithed-Debug.AppImage", head=b"\x7fELF\x02\x01\x01\0\0\0\0")        # another program
    app(root, "other.AppImage")
    os.mkdir(os.path.join(root, "Rewraithed saves"))
    assert editor._setup_problem()
    app(root, "Rewraithed.prev", age=99)
    app(root, "Rewraithed", age=9)
    assert editor._setup_problem() is None and found(root)[0] == ready("Retail"), found(root)
    started = []
    editor.subprocess, kept = type("S", (), {"Popen": staticmethod(lambda cmd, cwd: started.append((cmd, cwd)))}), editor.subprocess
    try:
        bpy.context.scene.rewr_unit = "city9"
        bpy.ops.rewraithed.launch()
        shutil.rmtree(os.path.join(root, "disc"))
        bpy.ops.rewraithed.launch()
        open(os.path.join(root, "rewraithed-jly14.exe"), "w").close()       # the AppImage comes first: this is Linux
        bpy.ops.rewraithed.launch()
    finally:
        editor.subprocess = kept
    assert started[0][0][:5] == [os.path.join(root, "Rewraithed"), "--game", "rewraithed", "-area", "city9"], started[0]
    assert started[1][0][:3] == started[2][0][:3] == [os.path.join(root, "Rewraithed"), "--game", "rewraithed-jly14"], started
    assert started[0][1] == root


def test_a_disc_that_cannot_be_read():
    root = game("broken", disc="july")
    os.makedirs(os.path.join(root, "proto", "bad"))
    with open(os.path.join(root, "proto", "bad", "game.bin"), "wb") as f:
        f.write(b"no disc")
    settings(root, EDITOR)
    assert viewer._found()[2:] == [("bad", "The viewer cannot read this disc", "ERROR")], viewer._found()


def test_the_uncut_folder():
    root = game("uncut", disc="july")
    index(root, "uncut")
    settings(root, EDITOR)
    assert viewer._found()[1:] == [("Uncut", "uncut", "CHECKMARK")], viewer._found()


# --- the level editor's boxes

def saved(root, *folder, unit="test1"):
    """The settings in a room's file."""
    with open(os.path.join(root, *folder, "kain2", "area", "test", "bin", unit + ".drm"), "rb") as f:
        return roomsettings.room(level.parse_level(f.read()))


def music_of(root, *folder):
    """(theme, flags) in the file of test1."""
    room = saved(root, *folder)
    return room["theme"], room["flags"]


def opened(unit, version="LOST"):
    s = bpy.context.scene
    s.rewr_version, s.rewr_unit = version, unit
    assert bpy.ops.rewraithed.open_unit() == {"FINISHED"}
    return s


def changed():
    editor._recheck_changes()
    return editor._unit_changed(bpy.context.scene)


def lost_game(name, **files):
    """A game folder with these rooms in the Lost Levels, set in the add-ons."""
    root = game(name, "rewraithed.exe", disc="july")
    index(root, "lost")
    rooms_of(root, "lost", **files)
    settings(root, EDITOR)
    return root


def closed():
    s = bpy.context.scene
    s.rewr_open_unit, s.rewr_version = "", "MAIN"


def music_box():
    s = bpy.context.scene
    return s.rewr_theme, s.rewr_mood, s.rewr_pieces


AS_BUILT = rooms.THEME, "Suspense", {"Glyph room"}          # rooms.drm()


def test_the_music_of_a_room():
    root = lost_game("music", test1={})
    old = music_of(root, "lost")
    s = opened("test1")
    assert music_box() == AS_BUILT and not changed(), music_box()
    assert editor._music_hints(s) == ["Pillars and Tombs has no glyph piece"], editor._music_hints(s)

    # the game has it, and the flags that the box does not show stay
    s.rewr_theme, s.rewr_mood, s.rewr_pieces = other = "al", "Danger", {"Forge", "Outdoors"}
    assert changed() and bpy.ops.rewraithed.install() == {"FINISHED"}
    new = music_of(root, "lost", "mods")
    assert new == ("al", old[1] & 0x800 | 0x8 | 0x100 | 0x2) and music_of(root, "lost") == old, new
    assert music_box() == other and not changed(), "it opened again as it was saved"
    assert editor._music_hints(s) == ["Outdoors: the sun burns vampires here", "With -uncut the light follows the clock"]
    opened("test1")
    assert music_box() == other, music_box()
    assert bpy.ops.rewraithed.revert() == {"FINISHED"}
    assert music_box() == AS_BUILT and not changed()
    closed()


def test_undo_of_the_music():
    lost_game("music-undo", test1={})
    s = opened("test1")
    bpy.ops.ed.undo_push(message="Open")
    s.rewr_theme = "al"
    bpy.ops.ed.undo_push(message="Theme")
    assert changed()
    bpy.ops.ed.undo()
    assert music_box() == AS_BUILT and not changed()
    closed()


def test_save_as_leaves_the_games_file_alone():
    root = lost_game("music-copy", test1={})
    s = opened("test1")
    s.rewr_theme = "wc"
    lamp("material raziel", 0).colour = 0, 0, 1
    out = os.path.join(root, "copy", "test1.drm")
    bpy.ops.rewraithed.save_as(filepath=out)
    with open(out, "rb") as f:
        got = roomsettings.room(level.parse_level(f.read()))
    assert (got["theme"], got["raziel"]["material"][0]) == ("wc", [*rooms.LAMPS[0][:3], 0, 0, 4096]), got
    assert not os.path.exists(os.path.join(root, "lost", "mods")) and changed()
    closed()


def test_a_room_without_music():
    root = lost_game("music-none", test1=dict(theme=None, flags=0))
    s = opened("test1")
    assert music_box() == ("NONE", "Calm", set()) and editor._music_hints(s) == ["The music of the room before goes on"]
    for choice, theme in (("sn", "sn"), ("NONE", "")):
        s.rewr_theme = choice
        bpy.ops.rewraithed.install()
        assert music_of(root, "lost", "mods") == (theme, 0) and music_box()[0] == choice, choice
    closed()


def test_a_prototypes_name_of_a_theme():
    """It stays until another one is picked."""
    root = lost_game("music-old", test1=dict(theme="pillar1"))
    s = opened("test1")
    names = {item[0]: item[1] for item in editor._theme_items(s, None)}
    assert s.rewr_theme == "OLD" and names["OLD"] == "pillar1 (old name)" and len(names) == 14, names
    s.rewr_mood = "Combat"
    bpy.ops.rewraithed.install()
    assert music_of(root, "lost", "mods")[0] == "pillar1" and s.rewr_theme == "OLD"
    s.rewr_theme = "pl"
    bpy.ops.rewraithed.install()
    assert music_of(root, "lost", "mods")[0] == "pl"
    assert "OLD" not in {item[0] for item in editor._theme_items(s, None)}
    closed()


def test_a_room_is_as_bright_as_in_the_game():
    """The game doubles the numbers of the screen."""
    lost_game("bright", test1={})
    opened("test1")
    looks = [m for m in bpy.data.materials if m.name.startswith("tex_")]
    assert looks
    for m in looks:
        twice = next(n for n in m.node_tree.nodes if n.type == "MIX" and n.inputs[7].default_value[0] > 1.5)
        for factor in twice.inputs[7].default_value[:3]:
            got = ((50 / 255) ** 2.2 * factor) ** (1 / 2.2) * 255
            assert abs(got - 100) < 0.5, got
    closed()


def test_the_music_with_other_changes():
    """New geometry goes another way through levelpatch.py than moved vertices, and new objects come first."""
    root = lost_game("music-too")
    for new_face in (False, True):
        for theme in ("pl", None):
            rooms_of(root, "lost", test1=dict(theme=theme))
            shutil.rmtree(os.path.join(root, "lost", "mods"), ignore_errors=True)
            s = opened("test1")
            floor = next(o for o in bpy.data.collections["test1 material"].all_objects if o.type == "MESH" and not o.name.startswith("portal"))
            if new_face:
                floor.data.polygons[0].select = True
                n = len(floor.data.vertices)
                floor.data.vertices.add(3)
                for i, at in enumerate(((0, 0, 2), (1, 0, 2), (1, 1, 2))):
                    floor.data.vertices[n + i].co = at
                loops, polygons = len(floor.data.loops), len(floor.data.polygons)
                floor.data.loops.add(3)
                floor.data.polygons.add(1)
                floor.data.loops.foreach_set("vertex_index", [*(lo.vertex_index for lo in list(floor.data.loops)[:loops]), n, n + 1, n + 2])
                floor.data.polygons[polygons].loop_start = loops
                floor.data.update(calc_edges=True)
            else:
                floor.data.vertices[0].co.z += 0.1
            lamp = next(o for o in bpy.data.collections["test1 objects"].all_objects if o["rewr_type"] == "lamp")
            more = lamp.copy()
            del more["rewr_uid"]
            lamp.users_collection[0].objects.link(more)
            s.rewr_theme, s.rewr_mood = "wc", "Combat"
            assert bpy.ops.rewraithed.install() == {"FINISHED"}, (new_face, theme)
            assert music_of(root, "lost", "mods") == ("wc", rooms.FLAGS & ~0x4 | 0x10), (new_face, theme)
            log = bpy.data.texts[editor.LOG_NAME].as_string()
            assert ("geometry:" in log) == new_face, log
            objects = [o for o in bpy.data.collections["test1 objects"].all_objects if o["rewr_type"] == "lamp"]
            assert len(objects) == 3 and s.rewr_theme == "wc", (new_face, theme)
    closed()


def test_a_room_that_uncut_has_too():
    root = game("own", "rewraithed.exe", disc="july")
    index(root, "lost")
    index(root, "uncut")
    settings(root, EDITOR)
    rooms_of(root, "uncut", test1={})
    rooms_of(root, "mods", test1={})
    said = []
    op = SimpleNamespace(report=lambda kind, text: said.append((kind, text)))
    s = opened("test1", "MAIN")
    for unit, version, exe, want in (("test1", "MAIN", "rewraithed.exe", 1), ("test2", "MAIN", "rewraithed.exe", 0),
                                     ("test1", "LOST", "rewraithed.exe", 0), ("test1", "MAIN", "rewraithed-jly14.exe", 0)):
        said.clear()
        s["rewr_open_version"] = version
        with patch.object(editor, "_game_exe", lambda: exe):
            editor._ToolOperator._tell_uncut(op, unit)
        assert len(said) == want, (unit, version, exe, said)
        assert all(kind == {"WARNING"} and "-uncut" in text for kind, text in said)
    s["rewr_open_version"] = "MAIN"
    told = []
    with patch.object(editor._ToolOperator, "_tell_uncut", lambda self, unit: told.append(unit)):
        opened("test1", "MAIN")
        s.rewr_theme = "wc"
        bpy.ops.rewraithed.install()
        bpy.ops.rewraithed.open_file(filepath=os.path.join(root, "mods", "kain2", "area", "test", "bin", "test1.drm"))
        bpy.ops.rewraithed.copy_light(rooms=[{"name": "test1", "tick": True}])
    assert told == ["test1"] * 4, told
    closed()


# --- lights

GAME_LIGHT = [list(lamp) for lamp in rooms.GAME_LIGHT]


def the(name, uid=None):
    """The object of the open unit with this type."""
    return next(o for o in editor._placed(bpy.context.scene) if o["rewr_type"] == name and uid in (None, o["rewr_uid"]))


def lamp(light, n):
    return bpy.context.scene.rewr_lights[light].lamps[n]


def menu():
    return [item[1] for item in editor._light_items(bpy.context.scene, None)]


def test_the_lights_of_a_room():
    root = lost_game("lights", test1={})
    old = saved(root, "lost")
    s = opened("test1")
    assert menu() == ["Raziel", "Group 0 (1 object)", "Group 1 (1 object)"] and s.rewr_light_of == "RAZIEL", menu()
    assert not changed() and not editor._light_hints(s)

    # lamps of Raziel, of a group and of the other realm, and the numbers of an object
    lamp("material raziel", 1).colour = 1, 0.5, 0
    lamp("material 1", 0).way = 0, 0, -2
    lamp("spectral raziel", 2).colour = 0, 0, 1
    the("lamp", 78).rewr_groups = 1, 0
    assert changed() and bpy.ops.rewraithed.install() == {"FINISHED"}
    want = saved(root, "lost")
    want["raziel"]["material"][1][3:] = 4096, 2048, 0
    want["groups"]["material"][1][0][:3] = 0, 0, -4096
    want["raziel"]["spectral"][2][3:] = 0, 0, 4096
    want["objects"]["78"] = [1, 0]
    assert saved(root, "lost", "mods") == want and saved(root, "lost") == old, saved(root, "lost", "mods")
    assert not changed() and menu()[1:] == ["Group 0 (0 objects)", "Group 1 (2 objects)"], menu()

    # taken back: the file has the exact numbers that it had
    lamp("material raziel", 1).colour = [c / 4096 for c in rooms.LAMPS[1][3:]]
    lamp("material 1", 0).way = 1, 0, 0
    bpy.ops.rewraithed.install()
    got = saved(root, "lost", "mods")
    assert (got["raziel"]["material"], got["groups"]) == (old["raziel"]["material"], old["groups"]), got
    assert bpy.ops.rewraithed.revert() == {"FINISHED"}
    assert [editor._light(s, light.name) for light in s.rewr_lights][0] == old["raziel"]["material"] and not changed()
    closed()


def test_a_lamp_that_nobody_touches_keeps_its_numbers():
    """Also one that is not a length of one, and one that is lit and stands nowhere."""
    odd = [(7, -8, 9, 1, 2, 3), (0, 0, 0, 5000, 17, 0), (-3000, 1, 5000, 0, 0, 0)]
    root = lost_game("lights-odd", test1=dict(lights={"material": [odd], "spectral": [odd]}))
    s = opened("test1")
    assert not changed()
    s.rewr_theme = "wc"
    lamp("spectral 0", 0).colour = 0, 0, 0
    bpy.ops.rewraithed.install()
    got = saved(root, "lost", "mods")["groups"]
    assert got["material"] == [[list(x) for x in odd]] and got["spectral"][0][0] == [7, -8, 9, 0, 0, 0], got
    # it is shown from above, so with another colour it stands there
    lamp("material 0", 1).colour = 0, 1, 0
    assert editor._light(s, "material 0")[1] == [0, 0, 4096, 0, 4096, 0], editor._light(s, "material 0")
    closed()


def test_undo_of_the_lights():
    lost_game("lights-undo", test1={})
    s = opened("test1")
    old = editor._room(s)
    bpy.ops.ed.undo_push(message="Open")
    lamp("material raziel", 0).way = 0, 1, 0
    the("lamp", 77).rewr_groups[0] = 0
    bpy.ops.rewraithed.add_light_group()
    bpy.ops.ed.undo_push(message="Lights")
    assert changed()
    bpy.ops.ed.undo()
    assert editor._room(bpy.context.scene) == old and not changed()
    closed()


def test_the_first_light_of_raziel():
    root = lost_game("lights-own", test1=rooms.BARE, test2=rooms.DARK)
    s = opened("test1")
    own = bpy.ops.rewraithed.own_light
    assert editor._light_hints(s) == ["Raziel has no light of his own here. He has that of group 0"], editor._light_hints(s)
    assert own() == {"FINISHED"} and not own.poll() and not editor._light_hints(s)
    bpy.ops.rewraithed.install()
    got = saved(root, "lost", "mods")
    assert got["raziel"] == {"material": got["groups"]["material"][0], "spectral": None}, got

    s = opened("test2")
    assert editor._light_hints(s) == ["Raziel has no light of his own here. He has the game's own light"], editor._light_hints(s)
    s.rewr_realm = "SPECTRAL"
    own()
    s.rewr_realm = "MATERIAL"
    assert editor._room(s)["raziel"] == {"material": None, "spectral": GAME_LIGHT}, editor._room(s)["raziel"]
    with patch.object(editor, "_room_file", lambda scene, read=editor._room_file: {**read(scene), "game_light": None}):
        try:
            own()
            raise AssertionError("a light from nowhere")
        except RuntimeError as e:
            assert "not found" in str(e), e
    closed()


def test_a_group_more():
    root = lost_game("lights-group", test1={}, test2=rooms.BARE, test3=rooms.DARK)
    s = opened("test1")
    old, more = editor._room(s), bpy.ops.rewraithed.add_light_group
    more()
    s.rewr_light_of = "0"
    more()
    assert s.rewr_light_of == "3" and menu()[-1] == "Group 3 (0 objects)", menu()
    assert editor._room(s)["groups"]["material"] == old["groups"]["material"] + [old["raziel"]["material"], old["groups"]["material"][0]]
    s.rewr_realm = "SPECTRAL"
    assert s.rewr_light_of == "RAZIEL" and menu() == ["Raziel", "Group 0 (1 object)"], menu()          # the marker is not an object
    s.rewr_realm = "MATERIAL"

    # the first spectral group: the objects had the material ones there, and nothing looks different
    s = opened("test2")
    s.rewr_realm = "SPECTRAL"
    assert menu() == ["Raziel"] and editor._light_hints(s) == ["Raziel has no light of his own here. He has that of group 0",
                                                               "The objects have their groups of the material realm here"], editor._light_hints(s)
    assert the("lamp", 78).rewr_groups[1] == 3 and editor._object_hints(s, the("lamp", 78)) == [], "that number counts for nothing here"
    was = {uid: roomsettings.light_of(SimpleNamespace(**editor._room(s)), "spectral", tuple(n)) for uid, n in editor._room(s)["objects"].items()}
    more()
    bpy.ops.rewraithed.install()
    got = saved(root, "lost", "mods", unit="test2")
    assert got["groups"]["spectral"] == got["groups"]["material"] + [got["groups"]["material"][0]], got["groups"]
    assert {uid: roomsettings.light_of(SimpleNamespace(**got), "spectral", tuple(n)) for uid, n in got["objects"].items()} == was
    s.rewr_realm = "MATERIAL"

    # a room without any light: the first group is the one that all objects have now
    s = opened("test3")
    more()
    assert editor._room(s)["groups"] == {"material": [GAME_LIGHT], "spectral": []}, editor._room(s)["groups"]
    s = opened("test3")
    bpy.ops.rewraithed.own_light()
    lamp("material raziel", 0).colour = 0, 0, 1
    more()
    assert editor._light(s, "material 0") == GAME_LIGHT, "Raziel's own light is not the one that the objects have"
    closed()


def test_the_group_of_an_object():
    root = lost_game("lights-object", test1={})
    s = opened("test1")
    first, second = the("lamp", 77), the("lamp", 78)
    assert [tuple(o.rewr_groups) for o in (first, second)] == [(1, 0), (0, 3)]
    assert editor._object_hints(s, first) == [] and editor._object_hints(s, second) == \
        ["Spectral: there is no group 3, so it has the game's own light"], editor._object_hints(s, second)
    first.rewr_groups = 5, 0
    assert "Material: there is no group 5" in editor._object_hints(s, first)[0]
    first.rewr_groups = 0, 0
    # a copy of it gets the number that the file has, and one object is gone
    more = second.copy()
    second.users_collection[0].objects.link(more)
    more.location.x += 1
    bpy.context.view_layer.update()
    assert editor._originals(editor._placed(s))[78] == second
    bpy.data.objects.remove(the("marker"))
    assert bpy.ops.rewraithed.install() == {"FINISHED"}
    assert saved(root, "lost", "mods")["objects"] == {"77": [0, 0], "78": [0, 3], "80": [0, 0], "81": [0, 3]}
    closed()


def test_copy_the_light_of_raziel():
    doors = [(9, "test3,1", (0, 0, 500))]
    root = lost_game("lights-copy", test1=dict(more=doors, raziel={"material": rooms.LAMPS, "spectral": None}), test2={}, test3=rooms.BARE)
    opened("test3")
    bpy.context.scene.rewr_theme = "sn"
    bpy.ops.rewraithed.install()                    # an edit that has to stay
    s = opened("test1")
    lamp("material raziel", 0).colour = 0, 0, 1     # not saved, but this is the light that the box shows
    copy = bpy.ops.rewraithed.copy_light
    assert editor._room_file(s)["doorways"] == ["test2", "test3"]
    before = {u: saved(root, "lost", *f, unit=u) for u, f in (("test2", ()), ("test3", ("mods",)))}
    try:
        copy(rooms=[{"name": "test2", "tick": False}])
        raise AssertionError("nothing is ticked")
    except RuntimeError as e:
        assert "No room" in str(e), e
    assert copy(rooms=[{"name": u, "tick": True} for u in ("test2", "test3")]) == {"FINISHED"}
    light = [[*rooms.LAMPS[0][:3], 0, 0, 4096], *(list(x) for x in rooms.LAMPS[1:])]
    for unit, old in before.items():
        got = saved(root, "lost", "mods", unit=unit)
        # he has no spectral light of his own here: he has that of group 0
        assert got == {**old, "raziel": {"material": light, "spectral": [list(x) for x in rooms.LIGHTS["spectral"][0]]}}, got
    assert saved(root, "lost", "mods", unit="test3")["theme"] == "sn"
    assert not os.path.exists(os.path.join(root, "lost", "mods", "kain2", "area", "test", "bin", "test1.drm")) and changed()
    try:
        copy(rooms=[{"name": "nowhere1", "tick": True}])
        raise AssertionError("no such room")
    except RuntimeError as e:
        assert "Not copied to nowhere1" in str(e), e
    closed()


def test_show_light():
    lost_game("lights-show", test1={})
    s = opened("test1")
    first, labels = the("lamp", 77), {o.name: o.active_material for o in editor._placed(s)}
    faces = len(bpy.data.collections["test1 material"].all_objects)
    s.cursor.location = 0.5, 0.2, 0
    s.rewr_show_light = True
    s.rewr_realm = "MATERIAL"
    assert first.active_material.name == "rewr light" and the("marker").active_material == labels["marker"]
    numbers = lambda o: [round(o["rewr_%s%d" % (part, i)][k] * 4096) for i in range(3) for part in ("way", "colour") for k in range(3)]       # noqa: E731
    assert numbers(first) == [n for x in rooms.LIGHTS["material"][1] for n in x], numbers(first)
    assert abs(first["rewr_ground"][0] * 128 - 48) < 0.01, "a lamp has no shadow, so it does not get the light of the ground"
    figure, = bpy.data.collections["test1 light"].objects
    assert numbers(figure) == [n for x in rooms.LAMPS for n in x] and tuple(figure.location) == tuple(s.cursor.location)
    lamp("material 1", 0).colour = 0, 1, 0
    assert numbers(first)[3:6] == [0, 4096, 0], "it follows while a person drags"
    assert numbers(first.evaluated_get(bpy.context.evaluated_depsgraph_get()))[3:6] == [0, 4096, 0], "Blender does not draw the new numbers"
    first.rewr_groups[0] = 0
    assert numbers(first) == [n for x in rooms.LIGHTS["material"][0] for n in x]
    s.rewr_realm = "SPECTRAL"
    assert numbers(figure) == [n for x in rooms.OTHER_LAMPS for n in x]
    assert numbers(the("lamp", 78)) == [n for x in rooms.GAME_LIGHT for n in x], "a number without a group"
    s.rewr_realm = "MATERIAL"

    # Raziel's own start is he himself
    with patch.object(editor, "_kind", lambda typ: "start"):
        editor._light_changed()
    assert numbers(first) == numbers(figure) and first["rewr_ground"][0] == editor._ground(bpy.context, first.matrix_world.translation) / 128
    editor._light_changed()

    # in Edit Mode the lamps follow, and he keeps the light of the ground
    floor = editor._floor(bpy.context, s.cursor.location)[1]
    bpy.context.view_layer.objects.active, ground = floor, figure["rewr_ground"][0]
    bpy.ops.object.mode_set(mode="EDIT")
    lamp("material raziel", 2).colour = 1, 1, 1
    assert numbers(figure)[-3:] == [4096] * 3 and figure["rewr_ground"][0] == ground != 48 / 128
    bpy.ops.object.mode_set(mode="OBJECT")
    lamp("material raziel", 2).colour = 0, 0, 0

    # the ground: between the corners of a face, in grey, and darker above 68. Too far below, it does not count
    dark, bright = [sum(w * c for w, c in zip((0.299, 0.587, 0.114), rooms.COLOURS[i])) for i in (1, 0)]
    for place, want in (((1, 0, 0), dark), ((0, 0, 0), 68 + (bright - 68) / 2), ((0.5, 0, 0), None), ((0, 0, 20), 48), ((50, 50, 0), 48)):
        got = editor._ground(bpy.context, editor.Vector(place))
        between = [dark, bright]
        assert abs(got - want) < 2 if want is not None else min(between) < got < max(between), (place, got, want)

    # the figure moves with the 3D cursor, and is not a part of the unit
    s.cursor.location = 0.1, 0.1, 0
    changed()
    assert tuple(figure.location) == tuple(s.cursor.location)
    bpy.ops.rewraithed.install()
    assert s.rewr_show_light and len(bpy.data.collections["test1 light"].objects) == 1 and the("lamp", 77).active_material.name == "rewr light"
    assert len(editor._placed(s)) == 4 and len(bpy.data.collections["test1 material"].all_objects) == faces and not changed()
    s.rewr_show_light = False
    assert "test1 light" not in bpy.data.collections and not changed()
    assert {o.name: o.active_material.name for o in editor._placed(s)} == {"lamp": "rewr lamp", "lamp.001": "rewr lamp", "marker": "rewr marker", "campath": "rewr marker"}, \
        {o.name: o.active_material.name for o in editor._placed(s)}
    closed()


def test_show_light_in_a_room_without_lights():
    lost_game("lights-dark", test1=rooms.DARK)
    s = opened("test1")
    s.rewr_show_light = True
    for o in (the("lamp"), bpy.data.collections["test1 light"].objects[0]):
        assert [round(c * 4096) for c in o["rewr_colour2"]] == GAME_LIGHT[2][3:], o.name
    s.rewr_show_light = False
    closed()


def test_raziel_in_the_light():
    """With his textures and the directions of his surface, or in grey when the disc does not have him."""
    lost_game("lights-raziel", test1={})
    s = opened("test1")
    s.rewr_show_light = True
    figure = lambda: bpy.data.collections["test1 light"].objects[0].data        # noqa: E731
    assert [m.name for m in figure().materials] == ["rewr light"] and len(figure().polygons)
    s.rewr_show_light = False
    real, up = editor._library("characters"), [(0.0, 0.0, 1.0)] * 256
    model = real.from_files("raziel", "test", rooms.character(mark=rooms.RAZIEL))
    fake = SimpleNamespace(Character=real.Character, load=lambda *a: model, directions=lambda program: np.array(up) if program == rooms.program() else None)
    with patch.object(editor, "_library", lambda name, was=editor._library: fake if name == "characters" else was(name)):
        s.rewr_show_light = True
        me = figure()
    assert len(me.vertices) == 9 and len(me.polygons) == len(model.faces) and [m.name for m in me.materials] == ["rewr light raziel"]
    assert all(abs(v.co[k] - at[k] / 100) < 1e-5 for v, at in zip(me.vertices, model.rest()[0].tolist()) for k in range(3))
    assert all(n.vector.z > 0.99 for n in me.corner_normals)
    assert me.materials[0].use_backface_culling and any(n.type == "TEX_IMAGE" and n.image for n in me.materials[0].node_tree.nodes)
    s.rewr_show_light = False
    closed()


def test_the_height_of_a_lamp():
    lost_game("lights-height", test1={})
    opened("test1")
    x = lamp("material raziel", 0)
    assert abs(x.height) < 1e-6
    x.height = -0.5
    assert abs(x.height + 0.5) < 1e-3 and x.way[0] > 0.8 and abs(x.way[1]) < 1e-6, tuple(x.way)
    x.height = 2                            # straight up, and back: the side is still there
    x.height = 0
    assert (editor.Vector(x.way) - editor.Vector((1, 0, 0))).length < 1e-2, tuple(x.way)
    closed()


def test_tools_that_do_not_know_the_lights():
    """The add-on can have the leveldump folder of an older version."""
    root = lost_game("lights-old", test1={})
    old = saved(root, "lost")
    s = opened("test1")
    editor._show_lights(s, {"theme": "pl", "flags": 0})
    s["rewr_room"] = '{"theme": "pl", "flags": 0}'
    assert not len(s.rewr_lights) and editor._room(s).keys() == {"theme", "flags"}
    for ask in (bpy.ops.rewraithed.own_light, bpy.ops.rewraithed.add_light_group, bpy.ops.rewraithed.copy_light):
        assert not ask.poll(), "Blender's search offers it: %s" % ask.idname()
    s.rewr_theme = "wc"
    bpy.ops.rewraithed.install()
    assert {**saved(root, "lost", "mods"), "theme": 0, "flags": 0} == {**old, "theme": 0, "flags": 0}
    closed()


TESTS = [k for k in globals() if k.startswith("test_")]
MUSIC_FIRST, LIGHTS_FIRST = map(TESTS.index, ("test_the_music_of_a_room", "test_the_lights_of_a_room"))
PARTS = {"folders": TESTS[:MUSIC_FIRST], "music": TESTS[MUSIC_FIRST:LIGHTS_FIRST], "lights": TESTS[LIGHTS_FIRST:]}
failed = 0
for name, test in [(k, globals()[k]) for k in PARTS.get(sys.argv[-1], TESTS)]:
    try:
        test()
        print("ok    ", name)
    except Exception:
        failed += 1
        print("FAILED", name)
        traceback.print_exc()
for name in ("rewraithed_viewer", "rewraithed_editor"):
    addon_utils.disable(name)
TMP.cleanup()
print("%d failed" % failed)
sys.stdout.flush()
sys.stderr.flush()
os._exit(failed > 0)
