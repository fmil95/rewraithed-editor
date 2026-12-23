"""Rewraithed level viewer: look at the game's rooms in Blender.

Opens a room of any build that is in the game folder, in both realms, with its
doorways and the places of its objects, and joins the rooms behind the doorways
to it ("Viewer" tab of the 3D view's sidebar, N key). The "Maps" tab has every
room, by area. It never writes a file.

The bar above the 3D view has the other builds of the room. Level shows one of
them, Page Up and Page Down go to the next. Compare shows two: one at a time,
both in one picture, or side by side with one camera. A build can have the
whole room at another place: it is moved, so that common walls stay.

The rooms are read by editor/viewer, in this process. This file only draws.

What is on show follows from the scene's properties alone (STATE, _show). The
window follows from them too (_layout), also after an undo.
"""

bl_info = {
    "name": "Rewraithed level viewer",
    "author": "rewraithed",
    "version": (0, 2, 0),
    "blender": (4, 2, 0),
    "location": "3D View > Sidebar > Viewer",
    "description": "Look at Soul Reaver's rooms, in every build that you have",
    "category": "3D View",
}

import importlib
import math
import os
import sys
import time
import traceback
from types import SimpleNamespace

import blf
import bpy
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, IntProperty, PointerProperty, StringProperty
from mathutils import Vector

SCALE = 0.01                # Blender units for one game unit, as in the level editor
ROOT = "Rewraithed viewer"  # the collection with all that this add-on makes
MARK = "rewr_view"          # custom property of its objects: what each one is
CLIP_END = 5000.0
# kind of element -> its name, colour, opacity and icon
KINDS = {"portal": ("Doorways", (0.10, 0.62, 1.0), 0.42, "MOD_MIRROR"), "object": ("Objects", (1.0, 0.32, 0.25), 1.0, "OBJECT_DATA")}
# build -> its name, and its short name for the bar. The others are prototypes, named by their date. The place in
# this list is its number in the menu, which a saved file has: a new build goes to the end
LABELS = {"retail": ("Retail", "Retail"), "mods": ("Your Mods", "Mods"), "lost": ("Lost Levels", "Lost Levels"),
          "remaster": ("Remaster", "Remaster")}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
VIEWS = {"TOGGLE": "One at a time", "OVERLAY": "Overlay", "SIDE": "Side by side"}
# faces of an overlay -> colour
OVERLAY = {"same": (0.36, 0.37, 0.40), "removed": (1.0, 0.10, 0.08), "new": (0.12, 0.90, 0.22)}
CHANGES = {"added": ("Added", "ADD"), "removed": ("Removed", "REMOVE"), "moved": ("Moved", "EMPTY_ARROWS"),
           "changed": ("Changed", "GREASEPENCIL")}
NEAR = 20.0                 # how far from an element the view stops, in Blender units
# a gem on the floor that points where the object looks (-Y, as the game's models do)
GEM = np.array([(0.6, 0, 0.6), (-0.6, 0, 0.6), (0, 0.6, 0.6), (0, -1.8, 0.6), (0, 0, 1.8), (0, 0, 0)])
GEM_FACES = np.array([(0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5)])


# --- the library and the game -------------------------------------------------

def _prefs():
    addon = bpy.context.preferences.addons.get(__package__ or __name__)
    return addon.preferences if addon else None


def _bundle_dir():
    """The editor's folder in Rewraithed Editor (see rewraithed_editor.py), else ""."""
    d = os.path.dirname(os.path.dirname(os.path.abspath(bpy.app.binary_path)))
    return d if os.path.isfile(os.path.join(d, "rewraithed-editor.txt")) else ""


def _setting(name, editors):
    """A folder from this add-on's settings, or if it is empty from the level editor's."""
    editor = bpy.context.preferences.addons.get("rewraithed_editor")
    for prefs, key in ((_prefs(), name), (editor.preferences if editor else None, editors)):
        if getattr(prefs, key, ""):
            return bpy.path.abspath(getattr(prefs, key))
    return ""


def _library(name):
    """A module of editor/viewer: of the folder in the settings, or of one just above or below it."""
    chosen = _setting("library_dir", "tools_dir")
    near = [chosen, os.path.dirname(os.path.normpath(chosen)), os.path.join(chosen, "editor")] if chosen else []
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for root in near + [_bundle_dir(), here]:
        if root and os.path.isfile(os.path.join(root, "viewer", "scene.py")):
            if root not in sys.path:
                sys.path.append(root)
            return importlib.import_module("viewer." + name)
    raise ViewError("Set the Rewraithed Editor Folder (the one with viewer and leveldump) in the add-on's preferences")


def _game_dir():
    """This add-on's setting, the level editor's, the folder that Rewraithed Editor is in, or REWRAITHED_GAME."""
    return _setting("game_dir", "game_dir") or \
        (os.path.dirname(_bundle_dir()) if _bundle_dir() else os.environ.get("REWRAITHED_GAME", ""))


class ViewError(Exception):
    """Something that the user has to know, in one line."""


# open builds, rooms that were read, and what is not the same in two of them, by game folder and names
_BUILDS, _ROOMS, _COMPARED = {}, {}, {}
_MAPS = {}          # (game folder, build) -> (its units, why there are none), for the Maps tab


def _remaster_dir():
    p = _prefs()
    return bpy.path.abspath(p.remaster_dir) if p and p.remaster_dir else ""


def _build(name):
    key = _game_dir(), name
    if key not in _BUILDS:
        sources = _library("sources")
        try:
            _BUILDS[key] = sources.open_build(name, key[0], _remaster_dir())
        except (sources.BuildError, OSError, ValueError) as e:
            raise ViewError(str(e))
    return _BUILDS[key]


def _room(name, unit):
    """A room, from memory if it is there: undo and a saved file bring back objects, not rooms."""
    key = _game_dir(), name, unit
    if key not in _ROOMS:
        scene, sources = _library("scene"), _library("sources")
        try:
            _ROOMS[key] = scene.load_room(_build(name), unit)
        except (scene.RoomError, sources.BuildError, OSError) as e:
            raise ViewError(str(e))
    return _ROOMS[key]


def _offset(unit, first, second):
    """compare.Offset of a room between two builds."""
    key = _game_dir(), unit, first, second
    if key not in _COMPARED:
        _COMPARED[key] = _library("compare").offset(_room(first, unit), _room(second, unit))
    return _COMPARED[key]


def _comparison(unit, first, second, realm):
    """(compare.Faces, [compare.Change]) of a room between two builds."""
    key = _game_dir(), unit, first, second, realm
    if key not in _COMPARED:
        compare, a, b, move = _library("compare"), _room(first, unit), _room(second, unit), _offset(unit, first, second).move
        _COMPARED[key] = compare.faces(a, b, move, realm), compare.elements(a, b, move)
    return _COMPARED[key]


def _versions(unit):
    """The builds that have a room, for the bar: "february april july retail= -lost". "=" has the same
    files as the one before it, "-" lacks the room. A text, so that undo and a saved file keep it."""
    out, last = [], None
    for name in _library("sources").builds(_game_dir(), _remaster_dir()):
        try:
            digest = _build(name).digest(unit)
        except (ViewError, OSError) as e:
            print("Rewraithed viewer:", e)
            digest = None
        out.append("-" + name if digest is None else name + "=" * (digest == last))
        last = digest or last
    return " ".join(out)


def _have(versions):
    """The names of the builds that have the room, in order."""
    return [v.rstrip("=") for v in versions.split() if not v.startswith("-")]


def _forget():
    for b in _BUILDS.values():
        b.close()
    for known in (_BUILDS, _ROOMS, _COMPARED, _MAPS, _ITEMS, _UNSUPPORTED):
        known.clear()


# --- meshes and materials -----------------------------------------------------

def _mesh(name, points, faces, material, uv=None, colours=None, element=None):
    me = bpy.data.meshes.new(name)
    n = len(faces)
    me.vertices.add(len(points))
    me.vertices.foreach_set("co", np.asarray(points, "f").ravel())
    me.loops.add(3 * n)
    me.loops.foreach_set("vertex_index", np.asarray(faces, "i").ravel())
    me.polygons.add(n)
    me.polygons.foreach_set("loop_start", np.arange(0, 3 * n, 3, dtype="i"))
    if uv is not None:
        me.uv_layers.new(name="UV").data.foreach_set("uv", np.asarray(uv, "f").ravel())
    if colours is not None:
        me.color_attributes.new("Col", "BYTE_COLOR", "POINT").data.foreach_set("color_srgb", _rgba(colours).ravel())
    if element is not None:
        me.attributes.new("element", "INT", "FACE").data.foreach_set("value", np.asarray(element, "i"))
    me.materials.append(material)
    me.update()
    return me


def _rgba(colours):
    out = np.ones((len(colours), 4), "f")
    out[:, :3] = colours / np.float32(255)
    return out


def _nodes(name):
    """A new material without nodes: (material, function that adds a node, function that links)."""
    m = bpy.data.materials.new(name)
    if m.node_tree is None:             # Blender 5 always has nodes
        m.use_nodes = True
    m.node_tree.nodes.clear()
    return m, m.node_tree.nodes.new, m.node_tree.links.new


def _surface(new, link, emission, alpha):
    clear, mix, out = new("ShaderNodeBsdfTransparent"), new("ShaderNodeMixShader"), new("ShaderNodeOutputMaterial")
    link(clear.outputs[0], mix.inputs[1])
    link(emission.outputs[0], mix.inputs[2])
    link(mix.outputs[0], out.inputs[0])
    if isinstance(alpha, float):
        mix.inputs[0].default_value = alpha
    else:
        link(alpha, mix.inputs[0])


def _game_material(name, picture):
    """Texel times vertex colour, unlit, sharp, one-sided: the look of the level editor's rooms."""
    m, new, link = _nodes(name)
    colour, emission, twice = new("ShaderNodeVertexColor"), new("ShaderNodeEmission"), new("ShaderNodeVectorMath")
    colour.layer_name = "Col"
    twice.operation, twice.inputs[3].default_value = "SCALE", 2.0
    link(twice.outputs[0], emission.inputs[0])
    if picture is None:
        link(colour.outputs[0], twice.inputs[0])
        _surface(new, link, emission, 1.0)
    else:
        texel, lit = new("ShaderNodeTexImage"), new("ShaderNodeVectorMath")
        texel.image, texel.interpolation, lit.operation = picture, "Closest", "MULTIPLY"
        link(texel.outputs[0], lit.inputs[0])
        link(colour.outputs[0], lit.inputs[1])
        link(lit.outputs[0], twice.inputs[0])
        _surface(new, link, emission, texel.outputs[1])
    m.use_backface_culling = True
    return m


def _kind_material(kind):
    name = "Rewraithed " + kind
    m = bpy.data.materials.get(name)
    if m is None:
        _, rgb, alpha, _ = KINDS[kind]
        m, new, link = _nodes(name)
        emission = new("ShaderNodeEmission")
        emission.inputs[0].default_value = (*(c ** 2.2 for c in rgb), 1)       # KINDS has them as a screen does
        _surface(new, link, emission, alpha)
        if alpha < 1:
            m.surface_render_method = "BLENDED"
    return m


def _overlay_material(which):
    """One colour, darker on the sides that look away from a light, so that the shape stays visible."""
    name = "Rewraithed %s faces" % which
    m = bpy.data.materials.get(name)
    if m is None:
        m, new, link = _nodes(name)
        normal, light, scale = new("ShaderNodeNewGeometry"), new("ShaderNodeVectorMath"), new("ShaderNodeMapRange")
        light.operation, light.inputs[1].default_value = "DOT_PRODUCT", (0.35, -0.45, 0.82)
        scale.inputs[1].default_value, scale.inputs[3].default_value = -1, 0.25
        emission = new("ShaderNodeEmission")
        emission.inputs[0].default_value = (*(c ** 2.2 for c in OVERLAY[which]), 1)
        link(normal.outputs["Normal"], light.inputs[0])
        link(light.outputs["Value"], scale.inputs[0])
        link(scale.outputs[0], emission.inputs[1])
        _surface(new, link, emission, 1.0)
        m.use_backface_culling = True
    return m


def _picture(name, atlas):
    """The atlas as an image, packed: undo and a saved file keep its pixels."""
    h, w = atlas.image.shape[:2]
    im = bpy.data.images.new(name, w, h, alpha=True)
    im.pixels.foreach_set((atlas.image[::-1] / np.float32(255)).ravel())
    im.pack()
    return im


# --- what is on show ----------------------------------------------------------

def _collection(name, parent):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        parent.children.link(c)
    return c


def _objects(kind=None):
    """The add-on's objects: rooms, or the elements of one kind."""
    c = bpy.data.collections.get(ROOT)
    return [o for o in c.all_objects if o.get(MARK) and kind in (None, o[MARK])] if c else []


def _clear():
    """Remove all that the add-on made, and nothing else."""
    for o in _objects():
        data = o.data
        materials = [m for m in data.materials if m]
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(data)
        for m in materials:
            if m.users == 0:
                pictures = [n.image for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image]
                bpy.data.materials.remove(m)
                for im in pictures:
                    if im.users == 0:
                        bpy.data.images.remove(im)


def _gems(elements, realm):
    """(points, for each element) of the object marks in one realm."""
    places = [e.spectral_place if realm == "spectral" and e.spectral_place else e.place for e in elements]
    turns = np.array([e.turn for e in elements]) * math.tau / 4096
    c, s = np.cos(turns)[:, None], np.sin(turns)[:, None]
    x, y, z = GEM.T
    return np.stack([x * c - y * s, x * s + y * c, np.broadcast_to(z, (len(places), len(z)))], -1).reshape(-1, 3) + \
        np.repeat(np.array(places, "f") * SCALE, len(GEM), 0)


def _label(build):
    """Its name: "Retail", "Feb 4, 1999"."""
    if build in LABELS:
        return LABELS[build][0]
    year, month, day = (int(n) for n in build.split("-"))
    return "%s %d, %d" % (MONTHS[month - 1], day, year)


def _short(build):
    """Its name in the bar: "Feb 99", or "Feb 4" when another prototype is of the same month."""
    if build in LABELS:
        return LABELS[build][1]
    day = _label(build).split(",")[0]
    same = [i for i in _ITEMS.get(_game_dir(), ()) if i[0].startswith(build[:7])]
    return day if len(same) > 1 else "%s %s" % (day.split()[0], build[2:4])


def _place(offset):
    return Vector([float(c) * SCALE for c in offset])


def _add_room(scene, room, offset, realm, side=""):
    """Three objects at most: a room, its doorways, its objects. `side`: which of two views it is for."""
    root = _collection(ROOT, scene.collection)
    name = "%s (%s)" % (room.unit, room.build)

    def show(kind, label, me, count):
        o = bpy.data.objects.new(label, me)
        o.location = _place(offset)
        o[MARK], o["rewr_unit"], o["rewr_build"], o["rewr_count"], o["rewr_side"] = kind, room.unit, room.build, count, side
        _collection("Rewraithed " + kind, root).objects.link(o)
        return o

    drawn, textured = room.drawn, room.atlas is not None
    material = _game_material(name, _picture(name, room.atlas) if textured else None)
    me = _mesh(name, room.positions[realm] * SCALE, room.faces[drawn], material, room.uv() if textured else None,
               room.colours[realm])
    out = show("room", name, me, int(drawn.sum()))
    for kind in KINDS:
        mine = [(i, e) for i, e in enumerate(room.elements) if e.kind == kind]
        if not mine:
            continue
        if kind == "portal":
            points = np.concatenate([np.array(e.shape, "f").reshape(-1, 3) for _, e in mine]) * SCALE
            faces = np.arange(len(points)).reshape(-1, 3)
            which = np.repeat([i for i, _ in mine], [len(e.shape) for _, e in mine])
        else:
            points = _gems([e for _, e in mine], realm)
            faces = (GEM_FACES + len(GEM) * np.arange(len(mine))[:, None, None]).reshape(-1, 3)
            which = np.repeat([i for i, _ in mine], len(GEM_FACES))
        show(kind, "%s %s" % (name, kind), _mesh("%s %s" % (name, kind), points, faces, _kind_material(kind),
                                                 element=which), len(mine))
    return out


def _add_overlay(scene, first, second, faces, offset, realm):
    """Two versions of a room as one: what both have, what only the first and what only the second one has."""
    c = _collection("Rewraithed overlay", _collection(ROOT, scene.collection))
    for which, room, mask, by in (("same", second, faces.kept, offset), ("removed", first, faces.first, offset + faces.move),
                                  ("new", second, faces.second, offset)):
        name = "%s %s" % (room.unit, which)
        o = bpy.data.objects.new(name, _mesh(name, room.positions[realm] * SCALE, room.faces[mask], _overlay_material(which)))
        o.location = _place(by)
        o[MARK], o["rewr_unit"], o["rewr_build"], o["rewr_count"], o["rewr_side"] = "overlay", room.unit, room.build, int(mask.sum()), ""
        c.objects.link(o)


def _set_realm(realm):
    """Move what is on show to a realm: the same meshes, with other places and colours."""
    for o in _objects():
        kind, me = o[MARK], o.data
        if kind == "portal":            # doorways have one place
            continue
        room = _room(o["rewr_build"], o["rewr_unit"])
        points = room.positions[realm] * SCALE if kind == "room" else \
            _gems([e for e in room.elements if e.kind == kind], realm)
        if len(points) != len(me.vertices):
            raise ViewError("%s has changed since it was opened: open it again" % room.unit)
        if kind == "room":
            me.color_attributes["Col"].data.foreach_set("color_srgb", _rgba(room.colours[realm]).ravel())
        me.vertices.foreach_set("co", np.asarray(points, "f").ravel())
        me.update()


def _set_kinds(view):
    for kind in KINDS:
        c = bpy.data.collections.get("Rewraithed " + kind)
        if c:
            c.hide_viewport = not getattr(view, "show_" + kind)


def _look(context, objects):
    """Every 3D view: the game's colours, and the objects in sight."""
    try:
        context.scene.view_settings.view_transform = "Standard"     # Blender's own washes colours out
    except TypeError:
        pass
    points = [o.matrix_world @ Vector(c) for o in objects for c in o.bound_box]
    lo, hi = (Vector([f(p[k] for p in points) for k in range(3)]) for f in (min, max))
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            space, view = area.spaces.active, area.spaces.active.region_3d
            space.shading.type = "MATERIAL"
            space.clip_end = max(space.clip_end, CLIP_END)
            view.view_location = (lo + hi) / 2
            view.view_distance = max((hi - lo).length * 0.7, 1.0)


# --- from the scene's properties to the scene ---------------------------------

# the properties that tell what is on show (RewraithedView)
STATE = ("open_unit", "open_build", "versions", "anchor", "joined", "mode", "compare_view", "first", "second", "shown")


def _on_show(state, realm, problems):
    """[(room, its offset, side)] for a state, or for an overlay (first, second, faces, offset). Reads all that is not in memory."""
    def away(build):
        """The places are those of the build that was opened first: each other one is moved to it."""
        return np.zeros(3, int) if build == state.anchor else -_offset(state.open_unit, state.anchor, build).move

    if state.mode == "LEVEL":
        at = away(state.open_build)
        if not state.joined:
            return [(_room(state.open_build, state.open_unit), at, "")]
        out, build, wm = [], _build(state.open_build), bpy.context.window_manager
        wm.progress_begin(0, state.joined)
        try:
            for room, offset in _library("scene").join(build, state.open_unit, state.joined + 1, problems):
                _ROOMS[_game_dir(), build.name, room.unit] = room
                out.append((room, at + offset, ""))
                wm.progress_update(len(out))
        finally:
            wm.progress_end()
        return out
    first, second = _room(state.first, state.open_unit), _room(state.second, state.open_unit)
    faces, _ = _comparison(state.open_unit, state.first, state.second, realm)
    at = away(state.second)
    if state.compare_view == "OVERLAY":
        return first, second, faces, at
    both = [(first, at + faces.move, "first"), (second, at, "second")]
    return both if state.compare_view == "SIDE" else [r for r in both if r[2] == state.shown]


def _show(context, **change):
    """Show the present state with some changes. A room that cannot be read leaves all as it is. Returns the rooms' problems."""
    view, problems = context.scene.rewr_viewer, []
    state = SimpleNamespace(**{**{k: getattr(view, k) for k in STATE}, **change})
    realm = view.realm.lower()
    try:
        found = _on_show(state, realm, problems)
    except (_library("scene").RoomError, _library("sources").BuildError, OSError) as e:
        raise ViewError(str(e))
    _clear()
    if isinstance(found, tuple):
        _add_overlay(context.scene, *found, realm)
    else:
        for room, offset, side in found:
            _add_room(context.scene, room, offset, realm, side)
    for k in STATE:
        setattr(view, k, getattr(state, k))
    _set_kinds(view)            # a collection that is new
    context.view_layer.update()
    _layout()
    return problems


def _pair(versions, second, first=""):
    """Two builds to compare: `first`, if it has the room, or the nearest older one with other files, or the
    nearest one at all. None: only one build has the room."""
    have = _have(versions)
    if len(have) < 2 or second not in have:
        return None
    if first in have and first != second:
        return first, second
    at = have.index(second)
    i = at
    while i and have[i] + "=" in versions.split():      # it has the files of the one before it
        i -= 1
    return (have[i - 1] if i else have[at + 1] if at + 1 < len(have) else have[at - 1]), second


# --- side by side: the window -------------------------------------------------

# The two views, as pointers: an area object from before a change of the window is dead. "mine" is the view
# that this add-on opened and closes again. "turn" counts the changes: a newer one stops one that still runs.
_SIDE = {"turn": 0, "main": 0, "mine": 0, "camera": None}


def _areas():
    """(window, area) of the main and of the second view. None for one that is not there."""
    found = {a.as_pointer(): (w, a) for w in bpy.context.window_manager.windows for a in w.screen.areas if a.type == "VIEW_3D"}
    return found.get(_SIDE["main"]), found.get(_SIDE["mine"])


def _in(window, area):
    return bpy.context.temp_override(window=window, area=area, region=next(r for r in area.regions if r.type == "WINDOW"))


def _leave_local_views():
    for there in _areas():
        if there and there[1].spaces.active.local_view:
            with _in(*there):
                bpy.ops.view3d.localview(frame_selected=False)


def _close_view():
    _, mine = _areas()
    _SIDE.update(main=0, mine=0, camera=None)
    if mine:
        with _in(*mine):
            bpy.ops.screen.area_close()


def _open_view():
    main, mine = _areas()
    if main and not mine:
        window, area = main
        before = {a.as_pointer() for a in window.screen.areas}
        with _in(window, area):
            bpy.ops.screen.area_split(direction="VERTICAL", factor=0.5)
        # Blender decides which half is the new area: the main view is the left one, with the bar
        halves = sorted((a for a in window.screen.areas if a.as_pointer() not in before or a.as_pointer() == _SIDE["main"]),
                        key=lambda a: a.x)
        _SIDE.update(main=halves[0].as_pointer(), mine=halves[1].as_pointer())


def _fill_views():
    """Each view gets its own room, as Blender's local view. The selection of the user stays."""
    main, mine = _areas()
    if not main or not mine:
        return
    layer = main[0].view_layer
    layer.update()
    selected, active = [o.name for o in layer.objects if o.select_get()], layer.objects.active
    active = active.name if active else ""
    mine[1].spaces.active.show_region_ui = False
    for there, side in ((main, "first"), (mine, "second")):
        objects = [o for o in _objects() if o.get("rewr_side") == side]
        room = next((o for o in objects if o[MARK] == "room"), None)
        if room is None:
            continue
        for o in layer.objects:
            o.select_set(o == room)
        layer.objects.active = room
        with _in(*there):
            bpy.ops.view3d.localview(frame_selected=False)
        for o in objects:
            o.local_view_set(there[1].spaces.active, True)
    for o in layer.objects:
        o.select_set(o.name in selected)
    layer.objects.active = layer.objects.get(active)
    _SIDE["camera"] = None
    if not bpy.app.timers.is_registered(_one_camera):
        bpy.app.timers.register(_one_camera)


def _camera(area):
    space, view = area.spaces.active, area.spaces.active.region_3d
    return (*view.view_location, *view.view_rotation, view.view_distance, view.view_perspective, space.lens)


def _one_camera():
    """The view that moved gives its camera to the other one."""
    both = _areas()
    if not all(both):
        return None
    (_, a), (_, b) = both
    if _camera(a) != _camera(b):
        source, target = (b, a) if _SIDE["camera"] and _camera(a) == _SIDE["camera"] else (a, b)
        s, d = source.spaces.active.region_3d, target.spaces.active.region_3d
        for k in ("view_perspective", "view_location", "view_rotation", "view_distance"):
            setattr(d, k, getattr(s, k))
        target.spaces.active.lens = source.spaces.active.lens
        target.tag_redraw()
    _SIDE["camera"] = _camera(a)
    return 0.02


def _layout():
    """Open or close the second view, as the scene's state says. One change of the window for each redraw:
    two in one step act on an area that is not there any more."""
    if bpy.app.background:
        return
    view = bpy.context.scene.rewr_viewer
    if view.open_unit and view.mode == "COMPARE" and view.compare_view == "SIDE":
        if not _areas()[0]:
            window = bpy.context.window or bpy.context.window_manager.windows[0]
            views = [a for a in window.screen.areas if a.type == "VIEW_3D"]
            if not views:
                return
            here = bpy.context.area
            _SIDE["main"] = (here if here in views else max(views, key=lambda a: a.width * a.height)).as_pointer()
        _steps(_leave_local_views, _open_view, _fill_views)
    elif _SIDE["main"]:
        _steps(_leave_local_views, _close_view)


def _steps(*todo):
    turn = _SIDE["turn"] = _SIDE["turn"] + 1
    todo = list(todo)

    def step():
        if _SIDE["turn"] != turn:
            return None
        try:
            todo.pop(0)()
        except Exception:           # a timer has nobody to tell
            traceback.print_exc()
            return None
        return 0.05 if todo else None
    bpy.app.timers.register(step, first_interval=0.01)


@persistent
def _after_undo(*_):
    _layout()


@persistent
def _after_load(*_):
    """A file that was saved with two views opens with them."""
    if not any(_areas()):
        local = [a for w in bpy.context.window_manager.windows for a in w.screen.areas
                 if a.type == "VIEW_3D" and a.spaces.active.local_view]
        local.sort(key=lambda a: a.x)
        _SIDE.update(main=0, mine=0, camera=None)
        if len(local) == 2:
            _SIDE.update(main=local[0].as_pointer(), mine=local[1].as_pointer())
    _layout()


def _draw_names():
    """The build's name in each of the two views."""
    area = bpy.context.area
    if not area or not _SIDE["mine"] or area.as_pointer() not in (_SIDE["main"], _SIDE["mine"]):
        return
    view = bpy.context.scene.rewr_viewer
    name = _short(view.first if area.as_pointer() == _SIDE["main"] else view.second)
    blf.size(0, 22)
    blf.enable(0, blf.SHADOW)
    blf.shadow(0, 5, 0, 0, 0, 1)
    blf.color(0, 1, 1, 1, 1)
    blf.position(0, (bpy.context.region.width - blf.dimensions(0, name)[0]) / 2, 24, 0)
    blf.draw(0, name)
    blf.disable(0, blf.SHADOW)


# --- operators ----------------------------------------------------------------

def _open(context, name, unit):
    view = context.scene.rewr_viewer
    room = _room(name, unit)
    versions = _versions(unit)
    pair = None
    if view.mode == "COMPARE":      # the same two builds, if both have this room too
        pair = _pair(versions, view.second if {view.first, view.second} <= set(_have(versions)) else name, view.first)
    change = dict(first=pair[0], second=pair[1]) if pair else dict(mode="LEVEL")
    _show(context, open_unit=unit, open_build=name, anchor=name, versions=versions, joined=0, **change)
    _look(context, _objects("room") + _objects("overlay"))
    return room


class REWR_VIEW_OT_open(bpy.types.Operator):
    bl_idname = "rewr_view.open"
    bl_label = "Open Room"
    bl_description = "Show this room in place of what the viewer shows now"
    bl_options = {"UNDO"}

    unit: StringProperty(options={"SKIP_SAVE"})         # empty: the one in the box

    def execute(self, context):
        view = context.scene.rewr_viewer
        try:
            room = _open(context, view.build, self.unit or view.unit.strip().lower())
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        view.unit = room.unit
        _pick_in_editor(context.scene, view.build, room.unit)
        for p in room.problems:
            self.report({"WARNING"}, "%s: %s" % (room.unit, p))
        return {"FINISHED"}


class REWR_VIEW_OT_neighbours(bpy.types.Operator):
    bl_idname = "rewr_view.neighbours"
    bl_label = "Load Neighbours"
    bl_description = "Join the rooms behind the doorways, and those behind theirs, up to the number"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        view = context.scene.rewr_viewer
        return bool(view.open_unit) and view.mode == "LEVEL"

    def execute(self, context):
        start = time.time()
        try:
            problems = _show(context, joined=context.scene.rewr_viewer.neighbours)
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        rooms = _objects("room")
        _look(context, rooms)
        for p in problems:
            print("Rewraithed viewer:", p)
        self.report({"INFO"}, "%d rooms in %.1f s%s" % (
            len(rooms), time.time() - start, ", %d doorways lead nowhere (see the console)" % len(problems) if problems else ""))
        return {"FINISHED"}


class REWR_VIEW_OT_reload(bpy.types.Operator):
    bl_idname = "rewr_view.reload"
    bl_label = "Read the Files Again"
    bl_description = "Open the room again from the files, for example after an edit in the mods folder"
    bl_options = {"UNDO"}

    def execute(self, context):
        view = context.scene.rewr_viewer
        _forget()
        try:
            if view.open_unit:
                _show(context, versions=_versions(view.open_unit))
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class _Shows:
    """An operator that changes the state."""
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(context.scene.rewr_viewer.open_unit)

    def change(self, context, **change):
        view = context.scene.rewr_viewer
        try:
            _show(context, **change)
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if "open_build" in change and change["open_build"] in {i[0] for i in _build_items(view, context)}:
            view.build = change["open_build"]       # the next room opens in the build that is on show
        return {"FINISHED"}


class REWR_VIEW_OT_show(_Shows, bpy.types.Operator):
    bl_idname = "rewr_view.show"
    bl_label = "Show"

    what: StringProperty(options={"SKIP_SAVE"})         # one of STATE
    value: StringProperty(options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        what, value = properties.what, properties.value
        if what == "mode":
            return "One version of the room" if value == "LEVEL" else "Two versions of the room"
        if what == "compare_view":
            return {"TOGGLE": "One of the two versions. Page Up and Page Down change to the other one",
                    "OVERLAY": "Both in one picture: grey faces are the same, red ones are removed, green ones are new",
                    "SIDE": "Two views with one camera"}.get(value, "")
        name = _label(value) if value in _have(context.scene.rewr_viewer.versions) else value
        return "%s. The same files as the version before it" % name if value + "=" in context.scene.rewr_viewer.versions.split() \
            else name

    def execute(self, context):
        view, change = context.scene.rewr_viewer, {self.what: self.value}
        allowed = {"mode": ("LEVEL", "COMPARE"), "compare_view": VIEWS, "shown": ("first", "second")}
        if self.value not in allowed.get(self.what, _have(view.versions) if self.what in ("open_build", "first", "second") else ()):
            self.report({"ERROR"}, "There is no %s %r here" % (self.what, self.value))
            return {"CANCELLED"}
        if change == {"mode": "LEVEL"} and view.mode == "COMPARE":
            change["open_build"] = view.first if view.compare_view == "TOGGLE" and view.shown == "first" else view.second
        if change == {"mode": "COMPARE"} and view.mode == "LEVEL":
            pair = _pair(view.versions, view.open_build, view.first)
            if pair is None:
                self.report({"ERROR"}, "Only one version of %s is here" % view.open_unit)
                return {"CANCELLED"}
            change.update(first=pair[0], second=pair[1], shown="second")
        for one, other in (("first", "second"), ("second", "first")):
            if self.what == one and self.value == getattr(view, other):         # the same one twice: change places
                change[other] = getattr(view, one)
        return self.change(context, **change)


class REWR_VIEW_OT_step(_Shows, bpy.types.Operator):
    bl_idname = "rewr_view.step"
    bl_label = "Next Version"
    bl_description = "Show the next or the previous version of the room"

    by: IntProperty(default=1)

    def execute(self, context):
        view = context.scene.rewr_viewer
        have = _have(view.versions)
        if view.mode == "LEVEL" and len(have) > 1 and view.open_build in have:
            return self.change(context, open_build=have[(have.index(view.open_build) + self.by) % len(have)])
        if view.mode == "COMPARE" and view.compare_view == "TOGGLE":
            return self.change(context, shown="first" if view.shown == "second" else "second")
        return {"CANCELLED"}


class REWR_VIEW_OT_go(bpy.types.Operator):
    bl_idname = "rewr_view.go"
    bl_label = "Go There"
    bl_description = "Bring this place to the middle of the view, and put the 3D cursor there"

    index: IntProperty()        # in the list of changes

    def execute(self, context):
        view = context.scene.rewr_viewer
        found = _changes(view)
        if not found or not 0 <= self.index < len(found[1]):
            return {"CANCELLED"}
        faces, changes = found
        c = changes[self.index]
        if c.element.place is None:
            return {"CANCELLED"}
        at = np.zeros(3, int) if view.second == view.anchor else -_offset(view.open_unit, view.anchor, view.second).move
        place = _place(np.add(c.element.place, at + (0 if c.second else faces.move)))
        context.scene.cursor.location = place
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    region = area.spaces.active.region_3d
                    region.view_location = place
                    region.view_distance = min(region.view_distance, NEAR)
        return {"FINISHED"}


# --- settings, properties and the panel ---------------------------------------

_ITEMS = {}         # game folder -> the builds of the menu. Kept: Blender does not copy the texts
_UNSUPPORTED = {}   # game folder -> the folders with a disc of another build
_NO_ITEMS = [("retail", "No game found", "", 0)]


def _build_items(self, context):
    game = _game_dir()
    if game not in _ITEMS:
        try:
            names = _library("sources").builds(game, _remaster_dir())
            _UNSUPPORTED[game] = _library("sources").unsupported(game)
        except (ViewError, OSError):
            return _NO_ITEMS
        if not names:
            return _NO_ITEMS
        # The number of an entry is its own: a build that comes or goes does not change the choice.
        # A new scene has 0: that is retail, or the first one if there is no retail.
        zero = "retail" if "retail" in names else names[0]
        _ITEMS[game] = [(n, _label(n), "", 0 if n == zero else list(LABELS).index(n) if n in LABELS else
                         int(n.replace("-", ""))) for n in names]
    return _ITEMS[game]


def _unit_names(self, context, text):
    try:
        return [u for u in _build(self.build).units() if text.lower() in u]
    except ViewError:
        return []


def _maps(view):
    """(areas.groups() of the build that is picked, why there are none). For draw(): the list is read later, once."""
    known = _MAPS.get((_game_dir(), view.build))
    if known is None:
        if not bpy.app.background and not bpy.app.timers.is_registered(_read_maps):
            bpy.app.timers.register(_read_maps, first_interval=0.05)
        return [], "Reading the list..."
    units, problem = known
    return (_library("areas").groups(units, view.map_search) if units else []), problem


def _read_maps():
    build = bpy.context.scene.rewr_viewer.build
    try:
        _MAPS[_game_dir(), build] = _build(build).units(), ""
    except (ViewError, OSError) as e:
        _MAPS[_game_dir(), build] = [], str(e)
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _next_rooms(view):
    """The rooms behind the doorways of the room on show, if it is in memory."""
    room = _ROOMS.get((_game_dir(), view.open_build, view.open_unit))
    units = {p.dest_unit.lower() for p in room.portals} if room else set()
    return sorted(units - {"", view.open_unit, _library("scene").WARP_GATE}, key=lambda u: (len(u), u)) if units else []


def _pick_in_editor(scene, build, unit):
    """The level editor's unit box gets the room too, if the editor is on the same version of the game and has it."""
    version = {"retail": "MAIN", "lost": "LOST"}.get(build, build)
    if getattr(scene, "rewr_version", None) == version and unit in scene.rewr_units:
        scene.rewr_unit = unit


def _changes(view):
    """(compare.Faces, [compare.Change]) of the two versions on show if they are in memory. For draw(): reads no file."""
    return _COMPARED.get((_game_dir(), view.open_unit, view.first, view.second, view.realm.lower()))


def _realm_update(self, context):
    try:
        if self.open_unit and self.mode == "COMPARE" and self.compare_view == "OVERLAY":
            _show(context)          # other faces are the same there
            return
        _set_realm(self.realm.lower())
        if self.open_unit and self.mode == "COMPARE":
            _comparison(self.open_unit, self.first, self.second, self.realm.lower())
    except ViewError as e:
        print("Rewraithed viewer:", e)


class RewraithedView(bpy.types.PropertyGroup):
    build: EnumProperty(name="Build", items=_build_items, description="Whose rooms to look at")
    unit: StringProperty(name="Room", default="city9", search=_unit_names)
    map_search: StringProperty(name="Search", options={"TEXTEDIT_UPDATE"},
                               description="Part of a room's name or of its area's, for example mrlock or Morlock")
    realm: EnumProperty(name="Realm", items=[("MATERIAL", "Material", ""), ("SPECTRAL", "Spectral", "")],
                        update=_realm_update)
    show_portal: BoolProperty(name="Doorways", default=True, update=lambda self, c: _set_kinds(self))
    show_object: BoolProperty(name="Objects", default=True, update=lambda self, c: _set_kinds(self))
    neighbours: IntProperty(name="Neighbours", default=8, min=1, max=400,
                            description="How many more rooms to join, the nearest first")
    # what is on show (STATE)
    open_unit: StringProperty()
    open_build: StringProperty()                    # Level: the version
    versions: StringProperty()                      # _versions()
    anchor: StringProperty()                        # the build whose places the others are moved to
    joined: IntProperty()                           # Level: how many neighbours
    mode: StringProperty(default="LEVEL")           # or COMPARE
    compare_view: StringProperty(default="OVERLAY")     # one of VIEWS
    first: StringProperty()                         # Compare: from this build
    second: StringProperty()                        # to this one
    shown: StringProperty(default="second")         # One at a time: which of the two


class RewraithedViewPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__ or __name__

    game_dir: StringProperty(name="Rewraithed Folder", subtype="DIR_PATH", update=lambda self, c: _forget(),
                             description="The folder that you play Rewraithed from. All discs in its disc and proto "
                                         "folders are found. Example: C:\\Games\\Rewraithed. "
                                         "Empty: the level editor's setting")
    remaster_dir: StringProperty(name="Remaster Folder", subtype="DIR_PATH", update=lambda self, c: _forget(),
                                 description="Only if Steam's libraries do not have it: the folder of Soul Reaver 1 & 2 "
                                             "Remastered. Example: D:\\Games\\Soul Reaver I-II")
    library_dir: StringProperty(name="Rewraithed Editor Folder", subtype="DIR_PATH", update=lambda self, c: _forget(),
                                description="The folder that you unzipped, with blender, leveldump and viewer in it. "
                                            "Example: C:\\Games\\rewraithed-editor. Empty: the level editor's setting")

    def draw(self, context):
        self.layout.prop(self, "game_dir")
        self.layout.prop(self, "library_dir")
        self.layout.prop(self, "remaster_dir")
        box = self.layout.box().column(align=True)
        for name, text, icon in _found():
            row = box.split(factor=0.25 if text else 1.0)
            row.label(text=name, icon=icon)
            if text:
                row.label(text=text)


def _found():
    """[(name, where it is, icon)] for the settings: each version of the game, or what is wrong."""
    game = _game_dir()
    if not game:
        return [("Set the Rewraithed Folder", "", "ERROR")]
    try:
        sources = _library("sources")
        places, bad = sources.places(game, _remaster_dir()), sources.unsupported(game)
    except (ViewError, OSError) as e:
        return [(str(e), "", "ERROR")]
    inside = os.path.join(os.path.normpath(game), "")
    out = [(_label(n), p[len(inside):] if os.path.normpath(p).startswith(inside) else p, "CHECKMARK")
           for n, p in ((n, os.path.normpath(p)) for n, p in places)]
    if not places:
        out = [("No game in %s: put a disc in its disc or proto folder" % game, "", "ERROR")]
    return out + [(n, "The viewer cannot read this disc", "ERROR") for n in bad]


class REWR_VIEW_PT_panel(bpy.types.Panel):
    bl_label = "Rewraithed Viewer"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Viewer"

    def draw(self, context):
        layout, view = self.layout, context.scene.rewr_viewer
        if not _game_dir():
            layout.label(text="Set the Rewraithed Folder in the preferences", icon="ERROR")
            return
        row = layout.row(align=True)
        row.prop(view, "build", text="")
        row.operator("rewr_view.reload", text="", icon="FILE_REFRESH")
        for folder in _UNSUPPORTED.get(_game_dir(), ()):
            layout.label(text="proto/%s: the viewer cannot read this disc" % folder, icon="INFO")
        row = layout.row(align=True)
        row.prop(view, "unit", text="", icon="VIEWZOOM")
        row.operator("rewr_view.open", text="Open")
        if not view.open_unit:
            return
        if view.mode == "COMPARE":
            self.draw_compare(layout, view)
        else:
            rooms = _objects("room")
            box = layout.box().column(align=True)
            box.label(text="%s (%s)" % (view.open_unit, _short(view.open_build)))
            box.label(text="%d room%s, %s faces" % (len(rooms), "s"[:len(rooms) != 1],
                                                  format(sum(o["rewr_count"] for o in rooms), ",")))
        layout.row().prop(view, "realm", expand=True)
        if view.mode == "LEVEL" or view.compare_view != "OVERLAY":
            col = layout.column(align=True)
            for kind, (label, *_) in KINDS.items():
                col.prop(view, "show_" + kind, text="%s (%d)" % (label, sum(o["rewr_count"] for o in _objects(kind))))
        if view.mode == "LEVEL":
            row = layout.row(align=True)
            row.operator("rewr_view.neighbours", text="Load Neighbours")
            row.prop(view, "neighbours", text="")
        else:
            self.draw_changes(layout, view)

    def draw_compare(self, layout, view):
        box = layout.box().column(align=True)
        box.label(text="%s: %s to %s" % (view.open_unit, _short(view.first), _short(view.second)))
        found = _changes(view)
        if not found:                       # a file that was saved like this
            o = box.operator("rewr_view.show", text="Compare", icon="FILE_REFRESH")
            o.what, o.value = "mode", "COMPARE"
            return
        faces = found[0]
        for label, count, icon in (("Same faces", faces.same, "STRIP_COLOR_09"), ("Removed", int(faces.first.sum()), "STRIP_COLOR_01"),
                                   ("New", int(faces.second.sum()), "STRIP_COLOR_04")):
            row = box.row()
            row.label(text=label, icon=icon)
            right = row.row()
            right.alignment = "RIGHT"
            right.label(text=format(count, ","))
        if not faces.same:
            box.label(text="No face is the same", icon="ERROR")
        elif faces.move.any():
            box.label(text="Room moved by %d, %d, %d" % tuple(faces.move))

    def draw_changes(self, layout, view):
        found = _changes(view)
        if not found:
            return
        layout.label(text="What changed")
        for kind, (label, icon) in CHANGES.items():
            mine = [(i, c) for i, c in enumerate(found[1]) if c.kind == kind]
            header, body = layout.panel("rewr_view_" + kind, default_closed=False)
            header.label(text="%s (%d)" % (label, len(mine)), icon=icon)
            if not body:
                continue
            col = body.column(align=True)
            for i, c in mine:
                row = col.row(align=True)
                row.alignment = "LEFT"
                row.operator("rewr_view.go", text=c.element.label, icon=KINDS[c.element.kind][3], emboss=False).index = i
                for text in c.what:
                    line = col.row()
                    line.enabled = False
                    line.label(text=text, icon="BLANK1")


class REWR_VIEW_PT_maps(bpy.types.Panel):
    """Every room of a version of the game, by area. A click opens it."""
    bl_label = "Maps"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Maps"

    def draw(self, context):
        layout, view = self.layout, context.scene.rewr_viewer
        if not _game_dir():
            layout.label(text="Set the Rewraithed Folder in the preferences", icon="ERROR")
            return
        layout.prop(view, "build", text="")
        layout.prop(view, "map_search", text="", icon="VIEWZOOM", placeholder="Search: mrlock, Morlock, city9")
        try:
            groups, problem = _maps(view)
            near = _next_rooms(view)
        except ViewError as e:
            groups, near, problem = [], [], str(e)
        if near:
            layout.label(text="Next to %s" % view.open_unit, icon=KINDS["portal"][3])
            self.rooms(layout, view, near)
        if problem or not groups:
            layout.label(text=problem or "No room has this name", icon="INFO")
        for name, codes in groups:
            count = sum(len(units) for _, units in codes)
            title = name        # more than two codes do not fit
            if name not in (codes[0][0], _library("areas").OTHER) and len(codes) < 3:
                title += " (%s)" % ", ".join(code for code, _ in codes)
            if view.map_search.strip():             # what a person looks for is not behind another click
                layout.label(text=title)
                body = layout
            else:
                header, body = layout.panel("rewr_maps_" + name, default_closed=True)
                header.label(text=title)
                right = header.row()
                right.alignment = "RIGHT"
                right.label(text=str(count))
            if body:
                for _, units in [("", [u for _, units in codes for u in units])] if name == _library("areas").OTHER else codes:
                    self.rooms(body, view, units)

    def rooms(self, layout, view, units):
        grid = layout.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
        for unit in units:
            grid.operator("rewr_view.open", text=unit, depress=unit == view.open_unit).unit = unit


def _button(layout, what, value, text, on):
    o = layout.operator("rewr_view.show", text=text, depress=on)
    o.what, o.value = what, value


class REWR_VIEW_MT_first(bpy.types.Menu):
    bl_label = "From"
    what = "first"

    def draw(self, context):
        view = context.scene.rewr_viewer
        for v in view.versions.split():
            name = v.strip("-=")
            row = self.layout.row()
            row.enabled = not v.startswith("-")
            o = row.operator("rewr_view.show", text=_short(name) + " =" * v.endswith("="),
                             icon="CHECKMARK" if name == getattr(view, self.what) else "BLANK1")
            o.what, o.value = self.what, name


class REWR_VIEW_MT_second(bpy.types.Menu):
    bl_label = "To"
    what = "second"
    draw = REWR_VIEW_MT_first.draw


def _bar(self, context):
    """In the bar above the 3D view, when a room is open."""
    view = context.scene.rewr_viewer
    if not view.open_unit or _SIDE["mine"] and context.area.as_pointer() == _SIDE["mine"]:
        return
    layout = self.layout
    row = layout.row(align=True)
    for mode, text in (("LEVEL", "Level"), ("COMPARE", "Compare")):
        _button(row, "mode", mode, text, view.mode == mode)
    if view.mode == "LEVEL":
        row = layout.row(align=True)
        for v in view.versions.split():
            name, one = v.strip("-="), row.row(align=True)
            one.enabled = not v.startswith("-")
            _button(one, "open_build", name, _short(name) + " =" * v.endswith("="), view.open_build == name)
    else:
        row = layout.row(align=True)
        row.menu("REWR_VIEW_MT_first", text="From: " + _short(view.first), icon="DOWNARROW_HLT")
        row.menu("REWR_VIEW_MT_second", text="To: " + _short(view.second), icon="DOWNARROW_HLT")
        row = layout.row(align=True)
        for value, text in VIEWS.items():
            _button(row, "compare_view", value, text, view.compare_view == value)
        if view.compare_view == "TOGGLE":
            row = layout.row(align=True)
            for side in ("first", "second"):
                _button(row, "shown", side, _short(getattr(view, side)), view.shown == side)
    layout.row(align=True).prop(view, "realm", expand=True)


CLASSES = (RewraithedView, RewraithedViewPreferences, REWR_VIEW_OT_open, REWR_VIEW_OT_neighbours, REWR_VIEW_OT_reload,
           REWR_VIEW_OT_show, REWR_VIEW_OT_step, REWR_VIEW_OT_go, REWR_VIEW_MT_first, REWR_VIEW_MT_second, REWR_VIEW_PT_panel, REWR_VIEW_PT_maps)
HANDLERS = (("undo_post", _after_undo), ("redo_post", _after_undo), ("load_post", _after_load))
_ADDED = {}         # what else Blender has from this add-on: its keys and its drawing in the 3D view


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.rewr_viewer = PointerProperty(type=RewraithedView)
    bpy.types.VIEW3D_HT_tool_header.append(_bar)
    for name, f in HANDLERS:
        getattr(bpy.app.handlers, name).append(f)
    _ADDED["names"] = bpy.types.SpaceView3D.draw_handler_add(_draw_names, (), "WINDOW", "POST_PIXEL")
    keys = bpy.context.window_manager.keyconfigs.addon
    if keys:                    # not without a window
        km = keys.keymaps.new(name="3D View", space_type="VIEW_3D")
        _ADDED["keys"] = []
        for key, by in (("PAGE_DOWN", 1), ("PAGE_UP", -1)):
            item = km.keymap_items.new("rewr_view.step", key, "PRESS")
            item.properties.by = by
            _ADDED["keys"].append((km, item))


def unregister():
    if bpy.app.timers.is_registered(_read_maps):
        bpy.app.timers.unregister(_read_maps)
    if _SIDE["main"]:
        _steps(_leave_local_views, _close_view)
    for km, item in _ADDED.pop("keys", ()):
        km.keymap_items.remove(item)
    bpy.types.SpaceView3D.draw_handler_remove(_ADDED.pop("names"), "WINDOW")
    for name, f in HANDLERS:
        getattr(bpy.app.handlers, name).remove(f)
    bpy.types.VIEW3D_HT_tool_header.remove(_bar)
    _forget()
    del bpy.types.Scene.rewr_viewer
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
