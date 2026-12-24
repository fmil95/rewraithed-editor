"""The settings of both add-ons in a Blender without a window, installed as a user does it.

    blender -b --factory-startup -P editor/tests/blender_settings.py
"""

import os
import shutil
import sys
import tempfile
import traceback

import addon_utils
import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
EDITOR = os.path.dirname(HERE)
sys.path[:0] = [EDITOR, HERE]
sys.dont_write_bytecode = True

import rooms  # noqa: E402
from test_viewer import image  # noqa: E402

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
            f.write(image({"test1": rooms.drm("test1", build="july" if build == "june" else build)}, DATES[build]))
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


failed = 0
for name, test in [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]:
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
