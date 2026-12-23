"""Rewraithed level viewer: look at the game's rooms in Blender.

Opens a room of any build that is in the game folder, in both realms, with its
doorways and the places of its objects, and joins the rooms behind the doorways
to it ("Viewer" tab of the 3D view's sidebar, N key). It never writes a file.

The rooms are read by editor/viewer, in this process. This file only draws.
"""

bl_info = {
    "name": "Rewraithed level viewer",
    "author": "rewraithed",
    "version": (0, 1, 0),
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

import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, IntProperty, PointerProperty, StringProperty
from mathutils import Vector

SCALE = 0.01                # Blender units for one game unit, as in the level editor
ROOT = "Rewraithed viewer"  # the collection with all that this add-on makes
MARK = "rewr_view"          # custom property of its objects: what each one is
CLIP_END = 5000.0
# kind of element -> its name, colour and opacity
KINDS = {"portal": ("Doorways", (0.10, 0.62, 1.0), 0.42), "object": ("Objects", (1.0, 0.32, 0.25), 1.0)}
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


def _library(name):
    """A module of editor/viewer."""
    p = _prefs()
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for root in (bpy.path.abspath(p.library_dir) if p and p.library_dir else "", _bundle_dir(), here):
        if root and os.path.isfile(os.path.join(root, "viewer", "scene.py")):
            if root not in sys.path:
                sys.path.append(root)
            return importlib.import_module("viewer." + name)
    raise ViewError("Set the editor folder (the one with viewer and leveldump) in the add-on's preferences")


def _game_dir():
    """This add-on's setting, the level editor's, the folder that Rewraithed Editor is in, or REWRAITHED_GAME."""
    p, editor = _prefs(), bpy.context.preferences.addons.get("rewraithed_editor")
    for q in (p, editor.preferences if editor else None):
        if q and q.game_dir:
            return bpy.path.abspath(q.game_dir)
    return os.path.dirname(_bundle_dir()) if _bundle_dir() else os.environ.get("REWRAITHED_GAME", "")


class ViewError(Exception):
    """Something that the user has to know, in one line."""


_BUILDS, _ROOMS = {}, {}        # open builds and rooms that were read, by game folder and name


def _build(name):
    key = _game_dir(), name
    if key not in _BUILDS:
        sources = _library("sources")
        try:
            _BUILDS[key] = sources.open_build(name, key[0])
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


def _forget():
    for b in _BUILDS.values():
        b.close()
    _BUILDS.clear()
    _ROOMS.clear()
    _ITEMS.clear()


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
        _, rgb, alpha = KINDS[kind]
        m, new, link = _nodes(name)
        emission = new("ShaderNodeEmission")
        emission.inputs[0].default_value = (*(c ** 2.2 for c in rgb), 1)       # KINDS has them as a screen does
        _surface(new, link, emission, alpha)
        if alpha < 1:
            m.surface_render_method = "BLENDED"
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


def _add_room(scene, room, offset, realm):
    """Three objects at most: a room, its doorways, its objects."""
    root = _collection(ROOT, scene.collection)
    name = "%s (%s)" % (room.unit, room.build)
    where = Vector([float(c) * SCALE for c in offset])

    def show(kind, label, me, count):
        o = bpy.data.objects.new(label, me)
        o.location = where
        o[MARK], o["rewr_unit"], o["rewr_build"], o["rewr_count"] = kind, room.unit, room.build, count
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


# --- operators ----------------------------------------------------------------

def _open(context, name, unit):
    view = context.scene.rewr_viewer
    room = _room(name, unit)            # first: a room that cannot be read leaves the scene as it is
    _clear()
    made = _add_room(context.scene, room, (0, 0, 0), view.realm.lower())
    view.open_build, view.open_unit = name, unit
    _set_kinds(view)
    context.view_layer.update()
    _look(context, [made])
    return room


class REWR_VIEW_OT_open(bpy.types.Operator):
    bl_idname = "rewr_view.open"
    bl_label = "Open Room"
    bl_description = "Show this room in place of what the viewer shows now"
    bl_options = {"UNDO"}

    def execute(self, context):
        view = context.scene.rewr_viewer
        try:
            room = _open(context, view.build, view.unit.strip().lower())
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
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
        return bool(context.scene.rewr_viewer.open_unit)

    def execute(self, context):
        view, wm, problems = context.scene.rewr_viewer, context.window_manager, []
        start, made = time.time(), 0
        try:
            _open(context, view.open_build, view.open_unit)
            build = _build(view.open_build)
            wm.progress_begin(0, view.neighbours)
            for room, offset in _library("scene").join(build, view.open_unit, view.neighbours + 1, problems):
                _ROOMS[_game_dir(), build.name, room.unit] = room
                if made:                # the first one is there
                    _add_room(context.scene, room, offset, view.realm.lower())
                wm.progress_update(made)
                made += 1
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        finally:
            wm.progress_end()
        _set_kinds(view)                # a kind that the first room does not have
        context.view_layer.update()
        _look(context, _objects("room"))
        for p in problems:
            print("Rewraithed viewer:", p)
        self.report({"INFO"}, "%d rooms in %.1f s%s" % (
            made, time.time() - start, ", %d doorways lead nowhere (see the console)" % len(problems) if problems else ""))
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
                _open(context, view.open_build, view.open_unit)
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


# --- settings, properties and the panel ---------------------------------------

LABELS = {"retail": ("Retail", 0), "july": ("July 14 game", 1), "mods": ("Your Mods", 2), "lost": ("Lost Levels", 3),
          "february": ("February 4 prototype", 4), "april": ("April 14 prototype", 5), "remaster": ("Remaster", 6)}
_ITEMS = {}         # game folder -> the builds of the menu. Kept: Blender does not copy the texts
_NO_ITEMS = [("retail", "No game found", "", 0)]


def _build_items(self, context):
    game = _game_dir()
    if game not in _ITEMS:
        try:
            names = _library("sources").builds(game)
        except (ViewError, OSError):
            return _NO_ITEMS
        if not names:
            return _NO_ITEMS
        # The number of an entry is its own: a build that comes or goes does not change the choice.
        # The first one is 0, which a new scene has.
        _ITEMS[game] = [(n, LABELS.get(n, (n,))[0], "", 0 if i == 0 else LABELS[n][1] if n in LABELS else
                         int(n.replace("-", ""))) for i, n in enumerate(names)]
    return _ITEMS[game]


def _unit_names(self, context, text):
    try:
        return [u for u in _build(self.build).units() if text.lower() in u]
    except ViewError:
        return []


def _realm_update(self, context):
    try:
        _set_realm(self.realm.lower())
    except ViewError as e:
        print("Rewraithed viewer:", e)


class RewraithedView(bpy.types.PropertyGroup):
    build: EnumProperty(name="Build", items=_build_items, description="Whose rooms to look at")
    unit: StringProperty(name="Room", default="city9", search=_unit_names)
    realm: EnumProperty(name="Realm", items=[("MATERIAL", "Material", ""), ("SPECTRAL", "Spectral", "")],
                        update=_realm_update)
    show_portal: BoolProperty(name="Doorways", default=True, update=lambda self, c: _set_kinds(self))
    show_object: BoolProperty(name="Objects", default=True, update=lambda self, c: _set_kinds(self))
    neighbours: IntProperty(name="Neighbours", default=8, min=1, max=400,
                            description="How many more rooms to join, the nearest first")
    open_build: StringProperty()
    open_unit: StringProperty()


class RewraithedViewPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__ or __name__

    game_dir: StringProperty(name="Game folder", subtype="DIR_PATH", update=lambda self, c: _forget(),
                             description="The folder with rewraithed.exe and disc; empty: the level editor's setting")
    library_dir: StringProperty(name="Editor folder", subtype="DIR_PATH", update=lambda self, c: _forget(),
                                description="The folder with viewer and leveldump; empty: found next to this add-on")

    def draw(self, context):
        self.layout.prop(self, "game_dir")
        self.layout.prop(self, "library_dir")


class REWR_VIEW_PT_panel(bpy.types.Panel):
    bl_label = "Rewraithed Viewer"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Viewer"

    def draw(self, context):
        layout, view = self.layout, context.scene.rewr_viewer
        if not _game_dir():
            layout.label(text="Set the game folder in the preferences", icon="ERROR")
            return
        row = layout.row(align=True)
        row.prop(view, "build", text="")
        row.operator("rewr_view.reload", text="", icon="FILE_REFRESH")
        row = layout.row(align=True)
        row.prop(view, "unit", text="", icon="VIEWZOOM")
        row.operator("rewr_view.open", text="Open")
        if not view.open_unit:
            return
        rooms = _objects("room")
        box = layout.box().column(align=True)
        box.label(text="%s (%s)" % (view.open_unit, view.open_build))
        box.label(text="%d room%s, %s faces" % (len(rooms), "s"[:len(rooms) != 1],
                                              format(sum(o["rewr_count"] for o in rooms), ",")))
        layout.row().prop(view, "realm", expand=True)
        col = layout.column(align=True)
        for kind, (label, _, _) in KINDS.items():
            col.prop(view, "show_" + kind, text="%s (%d)" % (label, sum(o["rewr_count"] for o in _objects(kind))))
        row = layout.row(align=True)
        row.operator("rewr_view.neighbours", text="Load Neighbours")
        row.prop(view, "neighbours", text="")


CLASSES = (RewraithedView, RewraithedViewPreferences, REWR_VIEW_OT_open, REWR_VIEW_OT_neighbours,
           REWR_VIEW_OT_reload, REWR_VIEW_PT_panel)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.rewr_viewer = PointerProperty(type=RewraithedView)


def unregister():
    _forget()
    del bpy.types.Scene.rewr_viewer
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
