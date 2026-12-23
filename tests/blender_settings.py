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


def game(name, *exes, **discs):
    """A Rewraithed Folder: `discs` is folder -> build of its levels."""
    root = os.path.join(TMP.name, name)
    for folder, build in discs.items():
        path = os.path.join(root, *folder.split("__"))
        os.makedirs(path)
        with open(os.path.join(path, "game.bin"), "wb") as f:
            f.write(image({"test1": rooms.drm("test1", build=build)}))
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
    assert viewer._found() == ("Set the Rewraithed Folder", False)
    assert "Rewraithed Folder" in editor._setup_problem()
    settings(TMP.name)
    assert "Rewraithed Editor Folder" in viewer._found()[0]


def test_set_once_for_both():
    root = game("one", "rewraithed.exe", disc="july", proto__x="april")
    disc = os.path.join(root, "disc", "game.bin")
    for one in ((root, EDITOR), ("", "", root, EDITOR)):
        settings(*one)
        assert viewer._found() == ("Found: April 14 prototype, Retail", True), viewer._found()
        assert editor._setup_problem() is None and editor._disc_path() == disc, editor._setup_problem()
    other = game("other", "rewraithed.exe", disc="july")
    settings(root, EDITOR, other)
    assert (viewer._game_dir(), editor._game_dir()) == (root, other)        # its own setting comes first


def test_a_folder_near_the_right_one():
    root = os.path.join(TMP.name, "one")
    for near in ("leveldump", "blender", "viewer", "leveldump" + os.sep):
        settings(root, os.path.join(EDITOR, near))
        assert viewer._found()[1] and editor._tools_dir() == os.path.join(EDITOR, "leveldump"), near
    above = os.path.join(TMP.name, "above")
    os.mkdir(above)
    for part in ("leveldump", "viewer"):
        shutil.copytree(os.path.join(EDITOR, part), os.path.join(above, "editor", part))
    settings(root, above)
    assert editor._tools_dir() == os.path.join(above, "editor", "leveldump")
    settings(root, TMP.name)
    assert not viewer._found()[1] and editor._tools_dir() == ""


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
    settings(game("april", proto__a="april"), EDITOR)
    assert "disc" in editor._setup_problem(), editor._setup_problem()


def index(root, *folder):
    """What the launcher leaves in a folder that is ready to edit."""
    os.makedirs(os.path.join(root, *folder), exist_ok=True)
    with open(os.path.join(root, *folder, "index.txt"), "w") as f:
        f.write("format 1\n")


def found(root):
    settings(root, EDITOR)
    return [text for text, _ in editor._found()]


LOOK = "To look at them without that, use the level viewer add-on"


def test_the_level_editor_says_what_it_found():
    root = game("many", "rewraithed.exe", disc="july", proto__february="february", proto__july="july")
    index(root, "lost")
    assert found(root) == [
        "Ready to edit: Retail, Lost Levels",
        "Feb 4, 1999: rename proto/february to 1999-02-04, then press Load Earlier Areas in the launcher",
        "Jul 14, 1999: rename proto/july to 1999-07-14, then press Load Earlier Areas in the launcher",
        LOOK], found(root)


def test_a_prototype_in_a_folder_with_its_date():
    root = game("dated", "rewraithed.exe", **{"disc": "july", "proto__1999-04-14": "april"})
    assert found(root) == ["Ready to edit: Retail", "Apr 14, 1999: press Load Earlier Areas in the launcher", LOOK], found(root)
    index(root, "proto", "1999-04-14", "areas")
    assert found(root) == ["Ready to edit: Retail, Apr 14, 1999"], found(root)


def test_nothing_to_say_about_other_discs():
    root = game("plain", "rewraithed.exe", disc="july")
    assert found(root) == ["Ready to edit: Retail"]
    root = game("only_july", "rewraithed-jly14.exe", proto__july="july")        # it is the game itself: ready
    assert found(root) == ["Ready to edit: July 14 game"], found(root)
    root = game("no_program", disc="july", proto__february="february")
    assert found(root) == [editor._setup_problem()] and "rewraithed.exe" in found(root)[0]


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
