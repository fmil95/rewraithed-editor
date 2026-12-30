"""Rewraithed Editor: the application template its Blender starts with.

The button "Open Rewraithed Editor" of the game's launcher runs an official Blender
with --app-template rewraithed. Blender keeps its whole interface.

This template turns on the level editor and the viewer. The launcher gives Blender
their folder in BLENDER_SYSTEM_SCRIPTS, so there is nothing to install. It shows the splash
(splash.png here), and starts in the viewer's own workspace, "Viewer". In the
other workspaces, each new or loaded file opens with the 3D view's sidebar on
the Rewraithed tab. The launcher gives the game folder too, in REWRAITHED_GAME, and
the add-ons find their tools next to their own folder.
"""

import addon_utils
import bpy
from bpy.app.handlers import persistent

ADDONS = "rewraithed_editor", "rewraithed_viewer"
TAB = "Rewraithed"
TRIES = 20


def _show_tab():
    """Every 3D view's sidebar open, on the Rewraithed tab. False: one has no tabs yet."""
    wm, done = bpy.context.window_manager, True
    for window in wm.windows if wm else ():
        if window.workspace.get("rewr_view"):       # the viewer's: its columns have the panels
            continue
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            area.spaces.active.show_region_ui = True
            for region in area.regions:
                if region.type == "UI":
                    try:
                        region.active_panel_category = TAB
                    except (AttributeError, TypeError, ValueError):
                        done = False
    return done


def _show_viewer():
    wm = bpy.context.window_manager
    if wm and wm.windows:
        with bpy.context.temp_override(window=wm.windows[0]):
            if hasattr(bpy.types, "REWR_VIEW_OT_window") and bpy.ops.rewr_view.window.poll():
                bpy.ops.rewr_view.window()


def _start(viewer):
    """A timer: the sidebar first, so that Layout has it too, then with `viewer` the workspace "Viewer".
    A sidebar has no tabs before it is drawn, so this tries some times."""
    tries = iter(range(TRIES))

    def step():
        if not _show_tab() and next(tries, None) is not None:
            return 0.1
        if viewer:
            _show_viewer()
        return None
    return step


@persistent
def _on_load(path):
    bpy.app.timers.register(_start(viewer=not path), first_interval=0.2)       # a user's file has its own workspace


def register():
    for addon in ADDONS:
        loaded, enabled = addon_utils.check(addon)
        if not enabled:
            # templates register before the add-ons' folders are on Python's path
            bpy.utils.refresh_script_paths()
            addon_utils.enable(addon, default_set=True, persistent=True)
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)
    bpy.app.timers.register(_start(viewer=True), first_interval=0.5)


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
