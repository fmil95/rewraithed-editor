"""Rewraithed level viewer: look at the game's rooms in Blender.

It has three tabs in the 3D view's sidebar (N key). "Viewer" shows a room of any
build in the game folder, in both realms. It shows the doorways, triggers,
objects, paths and climbable walls too, and the scripts that use them. It can
join the rooms behind the doorways. "Maps" has every room, by area.
"Characters" has Raziel, the monsters and the others, each as a model with its
animations. "Viewer Layout" shows the same in a workspace of its own.

"Music and Light" tells a room's music and its lamps, and shows the room at any
time of the day. Nothing is changed there: a button opens the level editor.

The bar above the 3D view has four modes. Level is one build of the room, and
Page Up and Page Down go to the next. Compare is two builds: one at a time, both
in one picture, or side by side with one camera. Map is an area or all rooms,
each at its place. Characters is one character, and Compare shows two builds of
it side by side. From Above looks straight down.

A build can have the whole room at another place. Then the viewer moves it, so
that the common walls stay.

editor/viewer reads the rooms: one room in this process, those of the map in a
process of their own (joined.py). This file only draws. The only file that it
writes is the one of Save Picture.

What is on show follows from the scene's properties alone (STATE, _show). The
window follows from them too (_layout), also after an undo.
"""

bl_info = {
    "name": "Rewraithed level viewer",
    "author": "rewraithed",
    "version": (0, 6, 0),
    "blender": (4, 2, 0),
    "location": "3D View > Sidebar > Viewer",
    "description": "Look at Soul Reaver's rooms and characters, in every build that you have",
    "category": "3D View",
}

import importlib
import math
import os
import sys
import time
import traceback
from contextlib import closing
from types import SimpleNamespace

import blf
import bpy
import bpy.utils.previews
import gpu
import numpy as np
from bpy.app.handlers import persistent
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector

SCALE = 0.01                # Blender units for one game unit, as in the level editor
ROOT = "Rewraithed viewer"  # the collection with all that this add-on makes
MARK = "rewr_view"          # custom property of its objects: what each one is
CLIP_END = 5000.0
# kind of element -> its name, colour and opacity. In the order of the library's elements.KINDS
KINDS = {"portal": ("Doorways", (0.10, 0.62, 1.00), 0.42), "trigger": ("Triggers", (1.00, 0.55, 0.05), 0.42),
         "climb": ("Climbable walls", (0.70, 1.00, 0.10), 0.035), "gate": ("Spectral gates", (1.00, 0.50, 0.70), 0.035),
         "event": ("Events and scripts", (1.00, 0.85, 0.25), 1.0), "object": ("Objects", (1.00, 0.32, 0.25), 1.0),
         "campath": ("Camera paths", (1.00, 0.95, 0.10), 1.0), "marker": ("Markers", (0.75, 0.75, 0.80), 1.0),
         "sound": ("Sounds", (1.00, 0.25, 0.90), 1.0), "plan": ("Plan markers", (0.20, 1.00, 0.45), 1.0),
         "group": ("Moving groups", (0.65, 0.45, 1.00), 0.6),
         "effect": ("Light and water effects", (0.40, 0.90, 0.85), 0.6),
         "camkey": ("Camera keys", (0.60, 0.60, 0.45), 1.0)}
# The kinds that the game has in one realm only: they show only there. They have a frame, and a tint so light that the
# wall stays visible
REALM_OF = {"climb": "MATERIAL", "gate": "SPECTRAL"}
FRAME, FRAME_EDGE = 0.95, 0.13                          # its opacity, and its radius
PICKED_TINT = 0.12          # of such a wall that is selected, or linked to an isolated element
WEAK = 0.35                 # of the opacity: a part of no use
OFF = {"camkey"}            # at the start: most are outside the room, and only February's triggers use them
PICKED = (1.0, 0.6, 0.1)    # the colour of the selected element
# build -> its name, and its short name for the bar. The others are prototypes, named by their date. The place in
# this list is its number in the menu, which a saved file has: a new build goes to the end
LABELS = {"retail": ("Retail", "Retail"), "mods": ("Your Mods", "Mods"), "lost": ("Lost Levels", "Lost Levels"),
          "remaster": ("Remaster", "Remaster"), "uncut": ("Uncut", "Uncut")}
EDITOR_VERSIONS = {"retail": "MAIN", "mods": "MAIN", "lost": "LOST"}     # build -> what the level editor calls it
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
GEMS = {"object": 1.0, "marker": 0.6, "sound": 0.6, "plan": 0.4, "camkey": 0.5}     # kind -> the size of its gem
KEY = np.array([(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)])   # of a path. With GEM_FACES
TUBE_FACES = np.array([(0, 1, 4), (0, 4, 3), (1, 2, 5), (1, 5, 4), (2, 0, 3), (2, 3, 5)])
EDGES = [(a, a | bit) for a in range(8) for bit in (1, 2, 4) if not a & bit]    # of a box, by the bits of its corners
THIN, EDGE, FIRST, OTHER = 0.05, 0.03, 0.35, 0.2        # radius of a path, a box's edge, the first key and the others
LIFT = 0.03                 # how far a zone is in front of the wall that it lies on, so that both can be seen
LABELS_AT_ONCE = 35
REST = "Ways and other rooms"       # the row of the map for all areas that have no name
MAP_STEP = 0.03             # seconds that the map loads before the window is drawn again
WAIT = "wait"               # what the work of the map yields when the window can be drawn, or when it waits for the helper
NEAR_ROOM = 160             # points on the screen: a room of the map that is larger shows its name
GAP_COLOUR = (1.0, 0.12, 0.10)      # the line between two doorways that do not meet on the map
AREA_COLOUR = (0.95, 0.95, 0.95)    # the name of an area
LOOKS = {"TEXTURED": "Textured", "UNTEXTURED": "Untextured", "WIREFRAME": "Wireframe"}
# look of a character without its textures -> the colour of a face, of an edge, and whether a side in the shade is darker
PLAIN = {"UNTEXTURED": ((0.60, 0.61, 0.64), (0.80, 0.81, 0.84), True), "WIREFRAME": ((0.27, 0.28, 0.32), PICKED, False)}
FRONT = (Matrix.Rotation(-0.42, 4, "Z") @ Matrix.Rotation(math.tau / 4 - 0.18, 4, "X")).to_quaternion()     # models look along -Y
FIRST_ROOMS = 12            # of a character, before "more"
TILE = 2048                 # a picture is drawn in parts of this size: a graphics card has a limit
WORKSPACE = "Viewer"        # the name of the workspace that this add-on makes. MARK tells that it is ours
SKY = "Rewraithed background"       # the world that shows the game's background colour. MARK again
TEXT = "Rewraithed script"  # the name of the text below its 3D view. MARK again
# Its left and its right column are these tabs of Blender's Properties editor: every scene has them. All of Blender's
# own panels there have a poll(), and _hide_panels needs that
COLUMNS = ("output", "view_layer")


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
            _load_library(os.path.abspath(root))
            return importlib.import_module("viewer." + name)
    raise ViewError("Set the Rewraithed Editor Folder (the one with viewer and leveldump) in the add-on's preferences")


def _load_library(root):
    """Python keeps the modules that it has loaded. One of another folder goes first, with the tools that it uses: the
    settings changed, or the level editor has another folder."""
    old = getattr(sys.modules.get("viewer"), "__file__", None)
    home = os.path.dirname(os.path.dirname(os.path.abspath(old))) if old else root
    if home != root:
        _forget()
        parts = os.path.join(home, "viewer", ""), os.path.join(home, "leveldump", "")
        for name, module in list(sys.modules.items()):
            if (getattr(module, "__file__", None) or "").startswith(parts):
                del sys.modules[name]
    sys.path.insert(0, root)
    try:
        version = getattr(importlib.import_module("viewer"), "VERSION", None)
    finally:
        sys.path.remove(root)
    if version != bl_info["version"]:
        has, needs = ("version %d.%d.%d" % v if v else "an older version" for v in (version, bl_info["version"]))
        raise ViewError("The Rewraithed Editor Folder %s has %s, and this add-on is %s. Take both from the same folder"
                        % (root, has, needs))


def _game_dir():
    """This add-on's setting, the level editor's, the folder that Rewraithed Editor is in, or REWRAITHED_GAME."""
    return _setting("game_dir", "game_dir") or \
        (os.path.dirname(_bundle_dir()) if _bundle_dir() else os.environ.get("REWRAITHED_GAME", ""))


class ViewError(Exception):
    """Something that the user has to know, in one line."""


# open builds, rooms that were read, and what is not the same in two of them, by game folder and names
_BUILDS, _ROOMS, _COMPARED = {}, {}, {}
_MAPS = {}          # (game folder, build) -> (its units, why there are none), for the Maps tab
_PLACES = {}        # (game folder, build, unit, realm) -> _places(), for the names in the 3D view
_BATCHES = {}       # what the selection looks like, ready to draw
_WORLDS = {}        # (game folder, build) -> _World: where all of its rooms are
_MAP = {}           # the map that loads now: its work (a generator, see _end_map), how far it is, what is wrong
_CAMERAS = {}       # 3D view -> its camera from before From Above
_CASTS = {}         # (game folder, build) -> ({name: characters.Character}, why there are none)
_FINDING = {}       # the same -> the work that is not done yet, and what it has found
_MODELS = {}        # (game folder, build, name, number) -> characters.Model
_CLIPS = {}         # (game folder, build, name) -> its animations: [animation.Clip]
_MOVES = {}         # (game folder, build, name, number of the animation) -> animation.Moves
_SKIES = {}         # 3D view -> whether it showed the scene's world before the time of day
_IN_ROOM = {}       # 3D view -> its camera from before a character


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
        compare, a, b = _library("compare"), _room(first, unit), _room(second, unit)
        move = _offset(unit, first, second).move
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
    _end_map()
    for b in _BUILDS.values():
        b.close()
    for known in (_BUILDS, _ROOMS, _COMPARED, _MAPS, _ITEMS, _UNSUPPORTED, _PLACES, _BATCHES, _WORLDS, _MAP, _CASTS, _FINDING,
                  _MODELS, _CLIPS, _MOVES):
        known.clear()


# --- meshes and materials -----------------------------------------------------

def _mesh(name, points, faces, material, uv=None, colours=None, element=None, domain="POINT", opacity=None):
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
        me.color_attributes.new("Col", "BYTE_COLOR", domain).data.foreach_set("color_srgb", _rgba(colours).ravel())
    if element is not None:
        me.attributes.new("element", "INT", "FACE").data.foreach_set("value", np.asarray(element, "i"))
    if opacity is not None:
        me.attributes.new("opacity", "FLOAT", "FACE").data.foreach_set("value", np.asarray(opacity, "f"))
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


def _linear(rgb, alpha=1.0):
    """A colour for a material or for gpu. This file has them as a screen shows them."""
    return (*(c ** 2.2 for c in rgb), alpha)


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
    """Texel times vertex colour, unlit, sharp, one-sided: the look of the level editor's rooms. The game doubles the
    numbers of the screen, and Blender multiplies linear colours."""
    m, new, link = _nodes(name)
    colour, emission, twice = new("ShaderNodeVertexColor"), new("ShaderNodeEmission"), new("ShaderNodeVectorMath")
    colour.layer_name = "Col"
    twice.operation, twice.inputs[3].default_value = "SCALE", 2 ** 2.2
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
        emission.inputs[0].default_value = _linear(rgb)
        if kind in REALM_OF:
            opacity = new("ShaderNodeAttribute")
            opacity.attribute_name, alpha = "opacity", opacity.outputs["Fac"]
            m.use_backface_culling = True
        _surface(new, link, emission, alpha)
        if kind in REALM_OF or alpha < 1:
            m.surface_render_method = "BLENDED"
    return m


def _one_colour(new, link, rgb, shade=True):
    """One colour. `shade`: darker on the sides that look away from a light, so that the shape stays visible."""
    emission = new("ShaderNodeEmission")
    emission.inputs[0].default_value = _linear(rgb)
    if shade:
        normal, light, scale = new("ShaderNodeNewGeometry"), new("ShaderNodeVectorMath"), new("ShaderNodeMapRange")
        light.operation, light.inputs[1].default_value = "DOT_PRODUCT", (0.35, -0.45, 0.82)
        scale.inputs[1].default_value, scale.inputs[3].default_value = -1, 0.25
        link(normal.outputs["Normal"], light.inputs[0])
        link(light.outputs["Value"], scale.inputs[0])
        link(scale.outputs[0], emission.inputs[1])
    return emission


def _overlay_material(which):
    name = "Rewraithed %s faces" % which
    m = bpy.data.materials.get(name)
    if m is None:
        m, new, link = _nodes(name)
        _surface(new, link, _one_colour(new, link, OVERLAY[which]), 1.0)
        m.use_backface_culling = True
    return m


def _plain_material(look):
    """A character without its textures, with the edges of its faces."""
    name = "Rewraithed " + LOOKS[look].lower()
    m = bpy.data.materials.get(name)
    if m is None:
        m, new, link = _nodes(name)
        face, edge, shade = PLAIN[look]
        wire, mix = new("ShaderNodeWireframe"), new("ShaderNodeMixShader")
        wire.use_pixel_size, wire.inputs[0].default_value = True, 1.0
        link(wire.outputs[0], mix.inputs[0])
        link(_one_colour(new, link, face, shade).outputs[0], mix.inputs[1])
        link(_one_colour(new, link, edge, False).outputs[0], mix.inputs[2])
        _surface(new, link, mix, 1.0)
        m.use_backface_culling = True
    return m


def _picture(name, pixels):
    """An image from bytes (height, width, 4), the top row first."""
    h, w = pixels.shape[:2]
    return _packed(name, _library("picture").png(pixels), w, h)


def _packed(name, png, width, height):
    """An image from the bytes of a .png, packed: undo and a saved file keep its pixels."""
    im = bpy.data.images.new(name, width, height, alpha=True)
    im.pack(data=png, data_len=len(png))        # pack() without data makes the same file, five times slower
    im.source = "FILE"
    return im


# --- what is on show ----------------------------------------------------------

def _collection(name, parent):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        parent.children.link(c)
    return c


def _objects(kind=None):
    """The add-on's objects: all, or those of one kind. Not with all_objects: Blender 5.3 crashes when a drawing handler
    reads it right after an undo."""
    c = bpy.data.collections.get(ROOT)
    found = dict.fromkeys(o for part in (c, *c.children_recursive) for o in part.objects) if c else ()
    return [o for o in found if o.get(MARK) and kind in (None, o[MARK])]


def _about(o):
    """(build, unit) of the room that an object belongs to, or (build, name) of a character. A part of the map has more
    than one room (_units)."""
    return o["rewr_build"], o["rewr_unit"]


def _clear(maps=True):
    """Remove all that the add-on made, and nothing else. `maps`: the map too."""
    _remove([o for o in _objects() if maps or o[MARK] != "map"])


def _remove(objects):
    """Objects with their meshes, and the materials and pictures that nothing else has. In one step for each kind:
    one after the other takes seconds for a whole map."""
    meshes = {o.data for o in objects}
    materials = {m for me in meshes for m in me.materials if m}
    marks = {o.animation_data.action for o in objects if o.animation_data and o.animation_data.action}
    bpy.data.batch_remove(objects)
    bpy.data.batch_remove([a for a in marks if not a.users])
    bpy.data.batch_remove([me for me in meshes if not me.users])
    materials = [m for m in materials if not m.users]
    pictures = {n.image for m in materials for n in m.node_tree.nodes if n.type == "TEX_IMAGE" and n.image}
    bpy.data.batch_remove(materials)
    bpy.data.batch_remove([im for im in pictures if not im.users])


def _tubes(ends, radius):
    """(points, faces) of thin tubes, one for each pair of ends."""
    ends = np.asarray(ends, "f").reshape(-1, 2, 3)
    along = ends[:, 1] - ends[:, 0]
    along /= np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-6)
    side = np.cross(along, np.where(np.abs(along[:, 2:]) < 0.9, (0, 0, 1), (1, 0, 0)))
    side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-6)
    up = np.cross(along, side)
    ring = np.stack([side * c + up * s for c, s in ((1, 0), (-0.5, 0.866), (-0.5, -0.866))], 1) * radius
    points = np.concatenate([ends[:, :1] + ring, ends[:, 1:] + ring], 1)
    return points.reshape(-1, 3), (TUBE_FACES + 6 * np.arange(len(ends))[:, None, None]).reshape(-1, 3)


def _figure(e, realm):
    """[(points, faces)] of an element, in Blender units: its zone, its frame, its mark, its path, its box. The same number
    of points in both realms. Nothing for what has no place."""
    out = []
    if e.shape:
        corners = np.array(e.shape_in(realm), "f") * SCALE
        front = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        front *= LIFT / np.maximum(np.linalg.norm(front, axis=1, keepdims=True), 1e-6)
        points = (corners + front[:, None]).reshape(-1, 3)
        out.append((points, np.arange(len(points)).reshape(-1, 3)))
        if e.outline:
            out.append(_tubes(points[np.array(e.outline)], FRAME_EDGE))
    if e.kind in GEMS and e.place:
        turn = e.turn * math.tau / 4096
        x, y, z = GEM.T * GEMS[e.kind]
        points = np.stack([x * math.cos(turn) - y * math.sin(turn), x * math.sin(turn) + y * math.cos(turn), z], 1)
        out.append((points + np.array(e.place_in(realm), "f") * SCALE, GEM_FACES))
    if e.path:
        keys = np.array(e.path, "f") * SCALE
        for i, key in enumerate(keys):
            out.append((KEY * (OTHER if i else FIRST) + key, GEM_FACES))
        if len(keys) > 1:
            out.append(_tubes(np.stack([keys[:-1], keys[1:]], 1), THIN))
    if e.box:
        box = np.array(e.spectral_box if realm == "spectral" and e.spectral_box else e.box, "f") * SCALE
        corner = np.array([[box[n >> axis & 1][axis] for axis in range(3)] for n in range(8)])
        out.append(_tubes(corner[EDGES], EDGE))
    return out


def _figures(elements, realm, part=slice(None)):
    """(points, faces, the number of the element of each face) of all of them. `part`: only these parts of _figure."""
    points, faces, which, n = [np.zeros((0, 3), "f")], [np.zeros((0, 3), "i")], [], 0
    for i, e in elements:
        for p, f in _figure(e, realm)[part]:
            points.append(p)
            faces.append(f + n)
            which += [i] * len(f)
            n += len(p)
    return np.concatenate(points), np.concatenate(faces), which


def _opacities(elements):
    """The opacity of each face of _figures, for a kind that has a frame."""
    out = []
    for _, e in elements:
        by = WEAK if e.weak else 1
        out += [KINDS[e.kind][2] * by] * len(e.shape) + [FRAME * by] * (len(TUBE_FACES) * len(e.outline))
    return out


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


def _room_mesh(name, room, realm):
    textured = room.atlas is not None
    material = _game_material(name, _picture(name, room.atlas.image) if textured else None)
    return _mesh(name, room.positions[realm] * SCALE, room.faces[room.drawn], material, room.uv() if textured else None,
                 _light(room, realm))


def _light(room, realm):
    """The colours of its vertices: those of the file, or of the time of day that is set."""
    view = bpy.context.scene.rewr_viewer
    return _library("daylight").colours(room, realm, _minute(view)) if view.clock else room.colours[realm]


def _set_colours(me, room, realm):
    """The same mesh in another realm or at another time of day: its colours."""
    if len(room.vertex) != len(me.vertices):
        raise ViewError("%s has changed since it was opened: open it again" % room.unit)
    me.color_attributes["Col"].data.foreach_set("color_srgb", _rgba(_light(room, realm)).ravel())
    me.update()


def _set_room_mesh(me, room, realm):
    """The same mesh in a realm: other places and colours."""
    _set_colours(me, room, realm)
    me.vertices.foreach_set("co", np.asarray(room.positions[realm] * SCALE, "f").ravel())
    me.update()


def _add(collection, kind, name, me, about, offset, count, side=""):
    """An object of the add-on, with what the panels tell about it. `about`: see _about. `count`: its faces, or its
    elements."""
    o = bpy.data.objects.new(name, me)
    o.location = _place(offset)
    o[MARK], (o["rewr_build"], o["rewr_unit"]), o["rewr_count"], o["rewr_side"] = kind, about, count, side
    collection.objects.link(o)
    return o


def _add_room(scene, room, offset, realm, side=""):
    """An object for the room, and one for each kind of element that has a place. `side`: which of two views has it."""
    root, about = _collection(ROOT, scene.collection), (room.build, room.unit)
    name, count = "%s (%s)" % (room.unit, room.build), int(room.drawn.sum())
    _add(_collection("Rewraithed room", root), "room", name, _room_mesh(name, room, realm), about, offset, count, side)
    for kind in KINDS:
        mine = [(i, e) for i, e in enumerate(room.elements) if e.kind == kind]
        if not mine:
            continue
        points, faces, which = _figures(mine, realm)
        if len(faces):
            label = "%s %s" % (name, kind)
            me = _mesh(label, points, faces, _kind_material(kind), element=which,
                       opacity=_opacities(mine) if kind in REALM_OF else None)
            _add(_collection("Rewraithed " + kind, root), kind, label, me, about, offset, len(mine), side)


def _add_overlay(scene, first, second, faces, offset, realm):
    """Two versions of a room as one: what both have, what only the first and what only the second one has."""
    c = _collection("Rewraithed overlay", _collection(ROOT, scene.collection))
    for which, room, mask, by in (("same", second, faces.kept, offset),
                                  ("removed", first, faces.first, offset + faces.move),
                                  ("new", second, faces.second, offset)):
        name = "%s %s" % (room.unit, which)
        me = _mesh(name, room.positions[realm] * SCALE, room.faces[mask], _overlay_material(which))
        _add(c, "overlay", name, me, (room.build, room.unit), by, int(mask.sum()))


def _set_realm(realm):
    """Move what is on show to a realm: the same meshes, with other places and colours. The map does it on its own."""
    for o in _objects():
        kind, me = o[MARK], o.data
        if kind == "map":
            continue
        room = _room(*_about(o))
        if kind == "room":
            _set_room_mesh(me, room, realm)
            continue
        points = _figures([(0, e) for e in room.elements if e.kind == kind], realm)[0]
        if len(points) != len(me.vertices):
            raise ViewError("%s has changed since it was opened: open it again" % room.unit)
        me.vertices.foreach_set("co", np.asarray(points, "f").ravel())
        me.update()


def _minute(view):
    """The time of day that is set, in minutes."""
    return round(view.hour * 60)


def _set_time_of_day(view):
    """The rooms on show at the time of day that is set. Only their colours change."""
    daylight, realm = _library("daylight"), view.realm.lower()
    for o in _objects("room"):
        room = _room(*_about(o))
        if daylight.changes(room, realm):
            _set_colours(o.data, room, realm)


def _sky(view):
    """With the time of day on, the 3D views show the background of the room. The scene has a world of ours for that, and
    gets its own back after it."""
    scene, ours = bpy.context.scene, next((w for w in bpy.data.worlds if w.get(MARK)), None)
    room = _known(*_subject(view)) if view.clock and view.mode in ("LEVEL", "COMPARE") else None
    if room:
        if ours is None:
            ours = bpy.data.worlds.new(SKY)
            ours[MARK] = "sky"
            if ours.node_tree is None:
                ours.use_nodes = True
        if scene.world != ours:
            ours["rewr_was"] = scene.world          # not its name: a world that nothing uses is lost in a saved file
            scene.world = ours
        colour = _library("daylight").background(room, view.realm.lower(), _minute(view))
        node = next(n for n in ours.node_tree.nodes if n.type == "BACKGROUND")
        node.inputs[0].default_value = _linear([c / 255 for c in colour])
    elif ours:
        if scene.world == ours:
            scene.world = ours.get("rewr_was")
        bpy.data.worlds.remove(ours)
    for space in _spaces():
        at = space.as_pointer()
        if room and at not in _SKIES:
            _SKIES[at] = space.shading.use_scene_world
            space.shading.use_scene_world = True
        elif not room and at in _SKIES:
            space.shading.use_scene_world = _SKIES.pop(at)


def _in_realm(view, kind):
    return REALM_OF.get(kind, view.realm) == view.realm


def _is_on(view, kind):
    """Whether the view shows a kind: its overlay is on, and the realm on show has it."""
    return getattr(view, "show_" + kind) and _in_realm(view, kind)


def _set_kinds(view):
    for kind in KINDS:
        c = bpy.data.collections.get("Rewraithed " + kind)
        if c:
            c.hide_viewport = view.isolate or not _is_on(view, kind)


def _standard_colours():
    try:
        bpy.context.scene.view_settings.view_transform = "Standard"     # Blender's own washes colours out
    except TypeError:
        pass


def _box_around(objects):
    """(low, high) corner of objects in the scene, or None without one."""
    points = [o.matrix_world @ Vector(c) for o in objects for c in o.bound_box]
    return tuple(Vector([f(p[k] for p in points) for k in range(3)]) for f in (min, max)) if points else None


def _look(objects, away=0.7):
    """Every 3D view: the game's colours, and the objects in sight."""
    _standard_colours()
    _look_at(*_box_around(objects), away)


def _look_at(lo, hi, away=0.7):
    """Every 3D view has a box in sight. From above it fills the view. `away`: how far, for a box of size 1."""
    middle, far = (lo + hi) / 2, max((hi - lo).length * away, 1.0)
    for area in _views():
        space = area.spaces.active
        space.shading.type = "MATERIAL"
        space.clip_end = max(space.clip_end, CLIP_END, (hi - lo).length * 3)
        space.region_3d.view_location = middle
        space.region_3d.view_distance = far
        before = _CAMERAS.get(space.as_pointer())
        if before:                                  # the camera to go back to looks there too
            before.update(view_location=middle.copy(), view_distance=far)
            space.region_3d.view_distance = _from_above(area, lo, hi)


def _from_above(area, lo, hi):
    """The distance where a box fills a view from above. The long side of an ortho view shows distance * 72 / lens."""
    region, size = _region(area), hi - lo
    wide, high = max(region.width, 1), max(region.height, 1)
    across = max(size.x * max(wide, high) / wide, size.y * max(wide, high) / high, 1.0)
    return across * area.spaces.active.lens / 72 * 1.08


def _spaces():
    return [area.spaces.active for area in _views()]


def _views():
    """Every 3D view that a window shows, and those of the viewer's own workspace: it can be open later."""
    screens = {s.as_pointer(): s for s in [w.screen for w in bpy.context.window_manager.windows] +
               [s for w in _workspaces() for s in w.screens]}
    return [a for s in screens.values() for a in _views_in(s)]


def _views_in(screen):
    return [a for a in screen.areas if a.type == "VIEW_3D"]


def _region(area):
    """The part of an area without its bars."""
    return next(r for r in area.regions if r.type == "WINDOW")


def _pixels(area):
    return area.width * area.height


def _this_window():
    """The window that Blender works on. A timer has none: the first one."""
    return bpy.context.window or bpy.context.window_manager.windows[0]


def _window(at):
    """A window by its pointer: after a change of the window, the object from before is dead."""
    return next(w for w in bpy.context.window_manager.windows if w.as_pointer() == at)


# --- from the scene's properties to the scene ---------------------------------

# the properties that tell what is on show (RewraithedView)
STATE = ("open_unit", "open_build", "versions", "anchor", "joined", "mode", "compare_view", "first", "second", "shown",
         "map_unit", "map_area", "character", "character_build", "character_first", "model", "clip", "clip_first")


def _on_show(state, realm, problems):
    """[(room, its offset, side)] for a state, or for an overlay (first, second, faces, offset)."""
    def away(build):
        """All places are those of the build that was opened first."""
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


def _keep(view, state):
    for k in STATE:
        setattr(view, k, getattr(state, k))


def _show(context, **change):
    """Show the present state with some changes. Returns the rooms' problems. When a room cannot be read, that is a
    ViewError, and all stays as it is."""
    view, problems = context.scene.rewr_viewer, []
    before = _subject(view)
    state = SimpleNamespace(**{**{k: getattr(view, k) for k in STATE}, **change})
    realm = view.realm.lower()
    if state.mode == "MAP":
        _show_map(context, view, state)
        return problems
    if state.mode == "CHARACTER":
        return _show_character(context, view, state)
    try:
        found = _on_show(state, realm, problems)
    except (_library("scene").RoomError, _library("sources").BuildError, OSError) as e:
        raise ViewError(str(e))
    _end_map()
    _clear(maps=False)          # the map stays, hidden: back to it is one click. Close Map lets it go
    if isinstance(found, tuple):
        _add_overlay(context.scene, *found, realm)
    else:
        for room, offset, side in found:
            _add_room(context.scene, room, offset, realm, side)
    _keep(view, state)
    _set_areas(view)
    _set_kinds(view)            # a collection that is new
    _keep_selection(view, before)
    _end_clip(context.scene)
    _sky(view)
    context.view_layer.update()
    _layout()
    return problems


def _show_map(context, view, state):
    """_show for the map. Its rooms come later, area by area: _map_work."""
    state.open_build = state.open_build or view.build
    _build(state.open_build)
    _clear(maps=False)
    _remove([o for o in _objects("map") if o["rewr_build"] != state.open_build])
    look = view.mode != "MAP" or view.map_area != state.map_area
    _keep(view, state)
    _write_text(view)
    _set_areas(view)
    _end_clip(context.scene)
    _sky(view)
    _start_map(look)
    _layout()


def _show_character(context, view, state):
    """_show for one character: of one version, or of two side by side."""
    builds, name = [b for b in (state.character_first, state.character_build) if b], state.character
    cast = [_character(b, name) for b in builds]
    if state.model >= min(who.models for who in cast):      # another version of it can have more
        state.model = 0
    known = all((_game_dir(), b, name, state.model) in _MODELS for b in builds)
    models = [_model(b, name, state.model) for b in builds]
    moves = all(len(m.parents) == who.bones for m, who in zip(models, cast))
    if not moves:                           # a flat picture of it: there is nothing to move
        state.clip = state.clip_first = -1
    for build in builds:
        if _clip_in(state, build) >= 0:
            _moves(build, name, _clip_in(state, build))
    if state.character_first:
        _character_comparison(name, *builds, state.model)
    _end_map()
    # another animation moves the same objects. But the user can have deleted one
    same = known and len(_objects("character")) == len(builds) and \
        all(getattr(view, k) == getattr(state, k) for k in ("mode", "character", "character_build", "character_first", "model"))
    if not same:
        _clear(maps=False)
        for model, side in zip(models, ("first", "second") if state.character_first else ("",)):
            _add_character(context.scene, model, view.look, side)
    _keep(view, state)
    _write_text(view)
    _set_areas(view)
    _fill_clips(view, moves)
    _start_clip(context.scene)
    _sky(view)
    context.view_layer.update()
    _layout()
    return [p for m in models for p in m.problems]


# --- the selected element -----------------------------------------------------

def _subject(view):
    """(build, unit) of the room that the panels tell about."""
    if view.mode != "COMPARE":
        return view.open_build, view.open_unit
    return (view.first if view.compare_view == "TOGGLE" and view.shown == "first" else view.second), view.open_unit


def _known(build, unit):
    """A room if it is in memory. For draw(): it must not read a file."""
    return _ROOMS.get((_game_dir(), build, unit))


def _picked(view, build=None):
    """(room, element) that is selected, or (None, None). `build`: the same thing in that version of the room."""
    unit, _, key = view.selected.partition("/")
    own = _subject(view)[0]
    room = _known(own, unit)
    if room and build not in (None, own):
        key, room = _twin(unit, own, build, key), _known(build, unit)
    e = _library("elements").find(room.elements, key) if room and key else None
    return (room, e) if e else (None, None)


def _twin(unit, first, second, key):
    """The key of an element in another version of its room, or "" if that one lacks it."""
    known = _game_dir(), unit, first, second, "twin", key
    if known not in _COMPARED:
        move = _offset(unit, first, second).move
        _COMPARED[known] = _library("compare").twin(_room(first, unit), _room(second, unit), move, key)
    return _COMPARED[known]


def _keep_selection(view, before):
    """After a change of what is on show: the same thing stays selected, if the other version of the room has it."""
    build, unit = _subject(view)
    was, _, key = view.selected.partition("/")
    on_show = {_about(o) for o in _objects("room")} | {(build, unit)}
    if key and (build, was) not in on_show:
        key = ""
    elif key and before[0] != build:
        try:
            key = _twin(was, before[0], build, key)
        except ViewError:           # the other version has no such room
            key = ""
    _fill_list(view)
    _select(view, "%s/%s" % (was, key) if key else "")


def _fill_list(view):
    """The rows of the Elements panel."""
    view.items.clear()
    for e in _room(*_subject(view)).elements:
        row = view.items.add()
        row.name, row.key, row.kind, row.links = e.label, e.key, e.kind, len(e.links)


def _script_event(room, e):
    """The event to show the script of: the selected one, or the first one that uses what is selected."""
    if e is None or e.kind == "event":
        return e
    return next((x for x in room.elements if x.kind == "event" and x.key in e.links), None)


def _script_text(view, change=None):
    """The script on show as one text. Of two versions: the lines that only one of them has, with "-" and "+".
    `change`: that one, when nothing on show has it."""
    if view.mode == "MAP":
        return "Click a room on the map. Level opens it, with its scripts"
    if view.mode == "CHARACTER":
        return "The scripts belong to the rooms: Level goes back to them"
    if not view.open_unit:
        return "Open a room: on the left, in Maps"
    room, e = _picked(view)
    event = change.element if change else _script_event(room, e)
    if not event or event.kind != "event":
        return "No script uses it" if event or e else "Pick an event, or what it uses"
    found = _changes(view) if view.mode == "COMPARE" else None
    if not found:
        return event.script if event is e else "%s uses it\n\n%s" % (event.label, event.script)
    side = "second" if _subject(view)[0] == view.second else "first"
    if change is None:
        change = next((c for c in found[1] if getattr(c, side) and getattr(c, side).key == event.key), None)
    name, first, last = event.script.split("\n")[0], _short(view.first), _short(view.second)
    if change is None:
        return "%s: the same in %s and %s\n\n%s" % (name, first, last, event.script)
    if change.kind == "changed":
        return "\n".join(["%s: %s to %s" % (name, first, last), ""] + change.what)
    sign, where = ("+ ", last) if change.second else ("- ", first)
    return "\n".join(["%s: only in %s" % (name, where), ""] + [sign + line for line in event.script.split("\n")])


def _text():
    """The add-on's text, or None."""
    return next((t for t in bpy.data.texts if t.get(MARK)), None)


def _write_text(view, change=None):
    """The script for the workspace "Viewer". Nothing reads the text back."""
    if not _workspaces():
        return
    text = _text()
    if text is None:
        text = bpy.data.texts.new(TEXT)
        text[MARK] = True
    text.from_string(_script_text(view, change))
    text.cursor_set(0)
    for space in _text_views():
        space.top = 0


def _select(view, selected, change=None):
    """Select an element, "<unit>/<key>", or nothing. The list and the script follow. `change`: see _script_text."""
    view.selected = selected
    room, e = _picked(view)
    key = e.key if e and room.unit == view.open_unit else None
    # as a value: _row_update would select it again
    view["row"] = next((i for i, row in enumerate(view.items) if row.key == key), -1)
    event = _script_event(room, e)
    view.lines.clear()
    for text in event.script.split("\n") if event else ():
        view.lines.add().name = text
    view["line"] = 0
    if not e:
        view["isolate"] = False
    _write_text(view, change)
    _set_kinds(view)
    _redraw()


def _redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()


def _anchor(room, e, realm):
    """Where the name of an element goes, in game units: its place, or for an event the middle of all that it uses."""
    if e.place:
        return np.array(e.place_in(realm), float)
    keys = set(e.links)
    places = [x.place_in(realm) for x in room.elements if x.key in keys and x.place]
    return np.mean(places, 0) if places else None


def _go_to(place, size=0.0):
    """Every 3D view looks at a place, near enough to see something of that size."""
    bpy.context.scene.cursor.location = place
    for space in _spaces():
        space.region_3d.view_location = place
        space.region_3d.view_distance = min(space.region_3d.view_distance, max(NEAR, size * 1.5))


def _extent(e):
    """How large an element is, in Blender units."""
    points = np.array([c for tri in e.shape or () for c in tri] + list(e.path or ()) + list(e.box or ()) or [(0, 0, 0)])
    return float(np.linalg.norm(points.max(0) - points.min(0))) * SCALE


# --- names and links in the 3D view ---------------------------------------------

_NAMES = {}         # area -> [(left, bottom, right, top, "<unit>/<key>")] of the names that it shows, for a click


def _places(room, realm):
    """(places, kinds, keys, labels) of all elements of a room that have a place."""
    known = _game_dir(), room.build, room.unit, realm
    if known not in _PLACES:
        mine = [e for e in room.elements if e.place]
        _PLACES[known] = (np.array([e.place_in(realm) for e in mine], float).reshape(-1, 3),
                          np.array([e.kind for e in mine]), [e.key for e in mine], [e.label for e in mine])
    return _PLACES[known]


def _on_screen(matrix, places, width, height):
    """(x and y in the view, whether it is in sight, the distance) of places in Blender units."""
    p = np.concatenate([places, np.ones((len(places), 1))], 1) @ np.array(matrix).T
    w = np.where(np.abs(p[:, 3]) < 1e-6, 1e-6, p[:, 3])
    xy = (p[:, :2] / w[:, None] + 1) / 2 * (width, height)
    return xy, (p[:, 3] > 0) & (xy > 0).all(1) & (xy < (width, height)).all(1), w


def _names(view, rooms, matrix, width, height, measure):
    """What to write into a view: (names, lines).
    A name: (x, y, width, height, "<unit>/<key>", label, kind, near). `near`: 2 is selected, 1 is linked to it, else 0.
    A line: ((x, y), (x, y), kind).
    The selected element comes first, then its links, then the nearest.
    `rooms`: [(room, its offset in Blender units)]."""
    realm = view.realm.lower()
    found, lines = [], []
    for room, offset in rooms:
        its_room, e = _picked(view, room.build)
        e = e if its_room is room else None
        links = set(e.links) if e else set()
        places, kinds, keys, labels = _places(room, realm)
        shown = np.isin(kinds, [k for k in KINDS if _is_on(view, k)])
        near = np.array([2 if e and k == e.key else 1 if k in links else 0 for k in keys], int)
        places = places * SCALE + (0, 0, 0.5) + np.array(offset)
        if view.isolate:
            shown = (near > 0) & np.isin(kinds, [k for k in KINDS if _in_realm(view, k)])
        if e and not e.place:                       # an event: its name is there only when it is selected
            anchor = _anchor(room, e, realm)
            if anchor is not None:
                places = np.concatenate([places, [anchor * SCALE + np.array(offset)]])
                kinds, keys, labels = np.append(kinds, e.kind), keys + [e.key], labels + [e.label]
                shown, near = np.append(shown, True), np.append(near, 2)
        if not len(places):
            continue
        xy, inside, far = _on_screen(matrix, places, width, height)
        shown = shown | (near == 2)
        for i in np.flatnonzero(shown & inside):
            if view.show_names or near[i] == 2:
                key = "%s/%s" % (room.unit, keys[i])
                found.append((-near[i], far[i], xy[i], key, labels[i], str(kinds[i]), near[i]))
        if view.show_links:
            ends = np.flatnonzero((near == 1) & shown & (far > 0))
            for a in np.flatnonzero((near == 2) & (far > 0)):
                lines += [(tuple(xy[a]), tuple(xy[b]), str(kinds[b])) for b in ends]
    return _free_names(found, measure, lambda h: 8), lines        # above the mark, not on it


def _free_names(found, measure, lift):
    """Those of the names that do not cover each other, as _names returns them.
    `found`: [(rank, distance, (x, y), key, label, kind, near)]. The lowest rank goes first.
    `lift`: how far a name of some height is above its place."""
    out = []
    for *_, (x, y), key, label, kind, near in sorted(found, key=lambda f: f[:2]):
        if near < 2 and len(out) >= LABELS_AT_ONCE:
            continue
        w, h = measure(label)
        x, y = x - w / 2, y + lift(h)
        if all(x > a + c + 8 or a > x + w + 8 or y > b + d + 8 or b > y + h + 8 for a, b, c, d, *_ in out):
            out.append((x, y, w, h, key, label, kind, near))
    return out


def _rooms_in(space):
    """[(room, offset)] that a 3D view shows, of those in memory."""
    return [(room, o.location) for o in _objects("room") if not space.local_view or o.local_view_get(space)
            for room in [_known(*_about(o))] if room]


def _draw_elements():
    """The names of the elements and the lines from the selected one, over the 3D view."""
    context = bpy.context
    view, area, region = context.scene.rewr_viewer, context.area, context.region
    if area is None:
        return
    _NAMES[area.as_pointer()] = []
    if not context.space_data.overlay.show_overlays:
        return
    size = context.preferences.system.ui_scale * 13
    names, lines = _all_names(context, context.region_data.perspective_matrix, region.width, region.height, size)
    _draw_names_and_lines(names, lines, size, view.mode != "MAP")
    if view.mode == "CHARACTER":
        _draw_title(context, _character_label(view), _clip_label(context.scene, _build_in(view, area)), size)
    _NAMES[area.as_pointer()] = [(x - 5, y - 4, x + w + 5, y + h + 4, key) for x, y, w, h, key, *_ in names]


def _all_names(context, matrix, width, height, size, scale=1.0):
    """The names and the lines of what a 3D view shows. `scale`: how much larger than the view a picture is."""
    view = context.scene.rewr_viewer

    def measure(text):
        blf.size(0, size)
        return blf.dimensions(0, text)[0], size * 0.8
    if view.mode == "MAP":
        world = _world(view)
        return (_map_names(view, world, matrix, width, height, measure, scale) if world else []), []
    return _names(view, _rooms_in(context.space_data), matrix, width, height, measure)


def _colour(kind):
    return KINDS[kind][1] if kind in KINDS else AREA_COLOUR


def _draw_names_and_lines(names, lines, size, fade):
    """`fade`: what is not linked to the selected thing is paler."""
    gpu.state.blend_set("ALPHA")
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    shader.bind()
    for kind in {k for _, _, k in lines}:
        shader.uniform_float("color", (*_colour(kind), 0.75))
        batch_for_shader(shader, "LINES", {"pos": [p for a, b, k in lines if k == kind for p in (a, b)]}).draw(shader)
    some = fade and any(near for *_, near in names)
    dark = 0.05, 0.05, 0.06
    for level, colour in enumerate(((*dark, 0.45 if some else 0.8), (*dark, 0.85), (*PICKED, 0.95))):
        boxes = [(x - 5, y - 4, x + w + 5, y + h + 4) for x, y, w, h, _, _, _, near in names if near == level]
        if boxes:
            corners = [p for a, b, c, d in boxes for p in ((a, b), (c, b), (c, d), (a, b), (c, d), (a, d))]
            shader.uniform_float("color", colour)
            batch_for_shader(shader, "TRIS", {"pos": corners}).draw(shader)
    blf.size(0, size)
    for x, y, w, h, key, label, kind, near in names:
        rgb = (0, 0, 0) if near == 2 else [c * 0.6 + 0.4 for c in _colour(kind)]
        blf.color(0, *rgb, 0.55 if some and not near else 1)
        blf.position(0, x, y, 0)
        blf.draw(0, label)
    gpu.state.blend_set("NONE")


def _draw_marks():
    """What is selected, in its own colour and also behind a wall: a room of the map, or an element."""
    view, space = bpy.context.scene.rewr_viewer, bpy.context.space_data
    if not space.overlay.show_overlays:
        return
    gpu.state.blend_set("ALPHA")
    if view.mode == "MAP":
        _draw_map_marks(view)
    elif view.mode == "CHARACTER":
        _draw_bones(view)
    elif view.selected:
        _draw_selected(view, space)
    gpu.state.blend_set("NONE")


def _draw_batch(known, triangles, rgb, alpha, offset):
    """Triangles in one colour. `triangles()` makes their (points, faces) once: _BATCHES keeps them under `known`."""
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    if known not in _BATCHES:
        points, faces = (a.tolist() for a in triangles())
        _BATCHES[known] = batch_for_shader(shader, "TRIS", {"pos": points}, indices=faces) if faces else None
    if _BATCHES[known]:
        with gpu.matrix.push_pop():
            gpu.matrix.translate(offset)
            shader.bind()
            shader.uniform_float("color", _linear(rgb, alpha))
            _BATCHES[known].draw(shader)


def _draw_figures(known, elements, realm, rgb, alpha, offset):
    """Elements of one kind in one colour. What has a frame gets only that, and a tint: the wall stays visible."""
    mine = [(0, e) for e in elements]
    if any(e.outline for e in elements):
        _draw_batch((*known, "tint"), lambda: _figures(mine, realm, slice(0, 1))[:2], rgb, PICKED_TINT, offset)
        _draw_batch((*known, "frame"), lambda: _figures(mine, realm, slice(1, 2))[:2], rgb, FRAME, offset)
    else:
        _draw_batch(known, lambda: _figures(mine, realm)[:2], rgb, alpha, offset)


def _draw_selected(view, space):
    """The selected element. Isolated: with all that it is linked to, if the realm on show has it."""
    realm = view.realm.lower()
    for room, offset in _rooms_in(space):
        its_room, e = _picked(view, room.build)
        if its_room is not room:
            continue
        links = set(e.links) if view.isolate else ()
        known = room.build, room.unit, realm, e.key
        _draw_figures(known, [e], realm, PICKED, 0.55, offset)
        for kind in KINDS if links else ():
            if _in_realm(view, kind):
                mine = [x for x in room.elements if x.kind == kind and x.key in links]
                _draw_figures((*known, kind), mine, realm, KINDS[kind][1], 0.5, offset)


def _under_mouse(context, x, y):
    """The key of what is at a place in the view: a name, or the first mark that no wall hides. "": none."""
    for left, bottom, right, top, key in _NAMES.get(context.area.as_pointer(), ()):
        if left <= x <= right and bottom <= y <= top:
            return key
    space, region, camera = context.space_data, context.region, context.region_data
    at = view3d_utils.region_2d_to_origin_3d(region, camera, (x, y))
    way = view3d_utils.region_2d_to_vector_3d(region, camera, (x, y))
    return _hit(context, at, way, space if space.local_view else None)


def _hit(context, at, way, space=None):
    """The first element, or room of the map, that a ray meets. It goes through walls that show their back, also
    through the marks of climbable ones: those are not drawn."""
    layers = context.evaluated_depsgraph_get()
    for _ in range(64):
        hit, place, normal, face, o, _ = context.scene.ray_cast(layers, at, way)
        if not hit:
            return ""
        o = o.original
        kind = o.get(MARK)
        back = kind in ("room", "map", *REALM_OF) and normal.dot(way) >= 0
        if not back and (space is None or o.local_view_get(space)):
            number = o.data.attributes["element"].data[face].value if kind in KINDS or kind == "map" else 0
            if kind in KINDS:
                room = _known(*_about(o))
                return "%s/%s" % (room.unit, room.elements[number].key) if room else ""
            return _units(o)[number] + "/" if kind == "map" else ""
        at = place + way * 0.001
    return ""


# --- the map ------------------------------------------------------------------
#
# All rooms of a version, each where the library has it (world.py). An object is a part of an area: some rooms joined to
# one mesh with one picture, without elements (joined.py). Each face has the number of its room. A helper, a process of
# its own, reads the rooms, and a timer takes a part from it for each redraw. Without the helper, Blender reads them
# between two redraws. What is missing follows from the scene's state, so an undo, a loaded file and Load the Rest all
# do the same (_start_map).

class _World:
    """Where the rooms of a build are, and what the map needs of it again and again."""

    def __init__(self, world, problems):
        self.world, self.problems = world, problems
        self.units, self.joined = list(world.places), set(world.parts[0]) if world.parts else set()
        areas = _library("areas")
        self.area = {u: name for name, codes in areas.groups(self.units) for _, units in codes for u in units}
        named = set(areas.NAMES.values())
        self.row = {u: a if a in named else REST for u, a in self.area.items()}
        self.rows = sorted(set(self.row.values()) - {REST}) + [REST] * (REST in self.row.values())
        self.boxes = {u: [np.array(c, float) * SCALE for c in world.box([u])] for u in self.units}
        self.middle = np.array([(a + b) / 2 for a, b in self.boxes.values()]).reshape(-1, 3)
        self.size = np.array([np.linalg.norm(b - a) for a, b in self.boxes.values()])
        low, high = (np.array([box[i] for box in self.boxes.values()]).reshape(-1, 3) for i in (0, 1))
        self.shown = None, None     # _all_on_map()
        self.areas = []             # (its name, the units, its middle, its size) of each area with a name
        for name in self.rows:
            mine = np.array([self.row[u] == name for u in self.units])
            if name != REST:
                near = np.isin(self.units, self.look_at([u for u, m in zip(self.units, mine) if m]))
                across = float(np.linalg.norm(high[near].max(0) - low[near].min(0)))
                self.areas.append((name, mine, np.median(self.middle[near], 0), across))

    def look_at(self, units):
        """The rooms to look at for an area: without those that are not joined to the map, which are too far away."""
        joined = [u for u in units if u in self.joined]
        return joined if joined and len(units) < len(self.units) else units

    def box(self, units):
        return tuple(Vector(f([self.boxes[u][i] for u in units], 0).tolist()) for i, f in ((0, np.min), (1, np.max)))


def _world(view):
    """The _World of the build on the map, if it is in memory."""
    return _WORLDS.get((_game_dir(), view.open_build))


def _on_map(view, world, unit):
    """Whether the map shows this room now: Show Area, or the eyes of the areas."""
    return world.area[unit] == view.map_area if view.map_area else world.row[unit] not in view.map_hidden.split(";")


def _all_on_map(view, world):
    """_on_map for each of world.units, as an array. Kept for the next redraw: a property of Blender is slow to read."""
    known = view.map_area, view.map_hidden
    if world.shown[0] != known:
        world.shown = known, np.array([_on_map(view, world, u) for u in world.units], bool)
    return world.shown[1]


def _set_areas(view):
    """The map is there only in its own mode, and there the eyes of the areas count: one collection for each."""
    root, world = bpy.data.collections.get("Rewraithed map"), _world(view)
    if root:
        root.hide_viewport = view.mode != "MAP"
    for c in root.children if root and world and view.mode == "MAP" else ():
        unit = next((u for o in c.objects if o.get(MARK) == "map" for u in _units(o)), None)
        c.hide_viewport = unit in world.area and not _on_map(view, world, unit)
    _redraw()


def _area_to_show(view, build, unit):
    """The one area that the map had, for the way back to it from one of its rooms. "": all of them."""
    world = _WORLDS.get((_game_dir(), build))
    return view.map_area if world and world.area.get(unit) == view.map_area else ""


def _units(o):
    """The rooms of a part of the map, in the order of its faces' "element"."""
    return o.get("rewr_units", "").split()


def _map_rooms():
    """{room: (its object, its number there)} of the map."""
    return {u: (o, i) for o in _objects("map") for i, u in enumerate(_units(o))}


def _end_map(forget=True):
    """The map loads no more, and its helper ends. What is there stays. All that ends a load comes through here: no helper
    may stay behind. `forget`: also how far it was."""
    work = _MAP.pop("work", None)
    if work:
        work.close()            # _map_work goes to its end from where it is
    if forget:
        _MAP.clear()


def _start_map(look=False):
    """Load what the map lacks. `look`: the views get all of it in sight."""
    _end_map()
    _MAP.update(work=_map_work(look), text="Reading the list of rooms", done=0, total=0, problem="", note="", lost=[])
    if not bpy.app.background and not bpy.app.timers.is_registered(_map_step):
        bpy.app.timers.register(_map_step, first_interval=0.01)


def _map_step():
    """A timer: a part of the work, then a redraw if there is something new."""
    work, end = _MAP.get("work"), time.perf_counter() + MAP_STEP
    before = _MAP.get("text"), _MAP.get("done")
    try:
        while work and time.perf_counter() < end and next(work) != WAIT:
            pass
    except StopIteration:
        _MAP["work"] = None
    except (ViewError, _library("sources").BuildError, OSError) as e:
        _MAP.update(work=None, problem=str(e))
    except Exception:               # a timer has nobody to tell
        _MAP.update(work=None, problem="The map stopped: see the console")
        traceback.print_exc()
    if not _MAP.get("work") or before != (_MAP["text"], _MAP["done"]):
        _redraw()
    return 0.01 if _MAP.get("work") else None


def _map_work(look):
    """Each step is one room, or one part of the map. An undo makes a new scene, and starts again."""
    view = bpy.context.scene.rewr_viewer
    build, realm = _build(view.open_build), view.realm.lower()
    if _world(view) is None:
        units, rooms, problems = build.units(), {}, []
        _MAP.update(text="Reading the doorways", total=len(units))
        yield
        for unit, doors in _library("world").read(build, problems):
            _MAP["done"] += 1
            if doors:
                rooms[unit] = doors
            yield
        places = _library("world").layout(rooms)
        yield WAIT
        _WORLDS[_game_dir(), build.name] = _World(places, problems)
        yield WAIT
    world = _world(view)
    wanted = [i for i, u in enumerate(world.units) if not view.map_area or world.area[u] == view.map_area]
    if not wanted:
        raise ViewError("%s has no %s" % (_label(build.name), view.map_area or "rooms"))
    if view.map_unit not in world.area:
        view.map_unit = ""
    if look:
        _standard_colours()
        _look_at(*world.box(world.look_at([world.units[i] for i in wanted])))
    start = world.middle[world.units.index(view.map_unit)] if view.map_unit else np.median(world.middle[wanted], 0)
    wanted = [world.units[i] for i in sorted(wanted, key=lambda i: np.linalg.norm(world.middle[i] - start))]
    _MAP.update(text="Loading the map", total=len(wanted), lost=list(world.problems))
    _set_areas(view)
    lost = {}
    _MAP["done"], *work = _map_jobs(world, wanted, realm, lost)
    try:
        yield from _by_helper(world, build, *work, realm, lost)
    except (OSError, _library("joined").HelperError) as e:
        print("Rewraithed viewer: the helper that reads the map:", e)
        _MAP["note"] = "The helper process failed: slower"
        _MAP["done"], *work = _map_jobs(world, wanted, realm, lost)
        yield from _in_blender(world, build, *work, realm, lost)


def _map_jobs(world, wanted, realm, lost):
    """(how many of the wanted rooms are there, [[(unit, its place)]], [the object that each of these replaces, or ""]).
    A part in the other realm is read again as it is. The other rooms go by area, the nearest first."""
    there, jobs, done = _map_rooms(), {}, 0
    for unit in wanted:
        o = there[unit][0] if unit in there else None
        if unit in lost or o and o["rewr_realm"] == realm:
            done += 1
        elif o:
            jobs[o.name, ""] = _units(o)
        else:
            jobs.setdefault(("", world.area[unit]), []).append(unit)
    return done, [[(u, world.world.places[u]) for u in units] for units in jobs.values()], [old for old, _ in jobs]


def _by_helper(world, build, jobs, old, realm, lost):
    """The parts from a process of its own. HelperError or OSError: there is no helper, or no more."""
    if not jobs:
        return
    with closing(_library("joined").Helper(_python(), build.name, _game_dir(), _remaster_dir(), jobs, realm)) as helper:
        for part in helper:
            if part:
                _add_map_part(world, build.name, part, part.png, old[part.job], realm, lost)
            yield WAIT


def _in_blender(world, build, jobs, old, realm, lost):
    """The parts from this process, a few rooms for each redraw."""
    for part in _library("joined").read(build, jobs, realm):
        if part:
            png = _library("picture").png(part.image) if part.units else b""
            _add_map_part(world, build.name, part, png, old[part.job], realm, lost)
            yield WAIT
        yield


def _python():
    """The Python that Blender has inside, as a program. Some builds of Blender give their own name: that would open
    another window."""
    if not os.path.basename(sys.executable or "").lower().startswith("python"):
        raise OSError("this Blender has no Python program")
    return sys.executable


def _add_map_part(world, build, part, png, old, realm, lost):
    """An object for some rooms of an area. `old`: the name of the one that it replaces."""
    lost.update(part.lost)
    _MAP["lost"] += part.lost.values()
    _MAP["done"] += len(part.units) + len(part.lost)
    before = bpy.data.objects.get(old) if old else None
    if before and before["rewr_realm"] != realm:        # else it is a new one that has its name
        _remove([before])
    if not part.units:
        return
    scene, area = bpy.context.scene, world.area[part.units[0]]
    c = _collection("Rewraithed map " + area, _collection("Rewraithed map", _collection(ROOT, scene.collection)))
    name = "%s (%s) map" % (area, build)
    material = _game_material(name, _packed(name, png, *part.size))
    me = _mesh(name, part.points * SCALE, part.faces, material, part.uv, part.colours, part.room)
    o = bpy.data.objects.new(name, me)
    o[MARK], o["rewr_units"], o["rewr_build"], o["rewr_realm"] = "map", " ".join(part.units), build, realm
    o["rewr_counts"] = np.bincount(part.room, minlength=len(part.units)).tolist()       # the faces of each room
    c.objects.link(o)
    c.hide_viewport = not _on_map(scene.rewr_viewer, world, part.units[0])


def _map_names(view, world, matrix, width, height, measure, scale=1.0):
    """The names on the map, as _names has them. The room that was clicked comes first, then those behind its doorways,
    the areas, and the rooms that are large in the view. A key is "open:<unit>" or "area:<name>"."""
    m = np.array(matrix, float)
    on = _all_on_map(view, world)
    picked = view.map_unit if view.map_unit in world.area else ""
    next_to = set(world.world.next_to(picked)) if picked else set()

    def points(size, w):
        """How large something is in the view."""
        return size * np.linalg.norm(m[1, :3]) / np.abs(w) * height / 2
    xy, inside, w = _on_screen(m, world.middle, width, height)
    size, found = points(world.size, w), []
    for i in np.flatnonzero(on & inside):
        unit = world.units[i]
        near = 2 if unit == picked else 1 if unit in next_to else 0
        if near or view.show_names and size[i] > NEAR_ROOM * scale:
            found.append((-near if near else 1, w[i], xy[i], "open:" + unit, unit, "portal", near))
    for name, mine, middle, across in world.areas if view.show_names else ():
        if not (on & mine).any():
            continue
        xy, inside, w = _on_screen(m, middle[None], width, height)
        if inside[0] and points(across, w)[0] < height * 2:         # else the view is in the middle of it
            found.append((0, w[0], xy[0], "area:" + name, name, "area", 0))
    return _free_names(found, measure, lambda h: -h / 2)


def _gap_ends(view, world, gap):
    """Where the two doorways of a gap are on the map, in Blender units. None: the map does not show both rooms."""
    out = []
    for unit, number in (gap.first, gap.second):
        p = next(p for p in world.world.rooms[unit].portals if p.MSignalID == number)
        low = _library("scene").corner(p)
        out.append((low + (np.array(p.max) - low) / 2 + world.world.places[unit]) * SCALE)
        if not _on_map(view, world, unit):
            return None
    return out


def _triangles(me, number):
    """(points, faces) of one room in a part of the map."""
    points, corners = np.zeros(3 * len(me.vertices), "f"), np.zeros(len(me.loops), "i")
    room = np.zeros(len(me.polygons), "i")
    me.vertices.foreach_get("co", points)
    me.loops.foreach_get("vertex_index", corners)
    me.attributes["element"].data.foreach_get("value", room)
    used, faces = np.unique(corners.reshape(-1, 3)[room == number], return_inverse=True)
    return points.reshape(-1, 3)[used], faces.reshape(-1, 3)


def _draw_map_marks(view):
    """The room that was clicked in one colour, those behind its doorways in another, and a line between two doorways
    that do not meet."""
    world = _world(view)
    if not world:
        return
    if view.map_unit in world.area:
        there = _map_rooms()
        for unit in [view.map_unit] + world.world.next_to(view.map_unit):
            if unit not in there or not _on_map(view, world, unit):
                continue
            o, number = there[unit]
            rgb, alpha = (PICKED, 0.55) if unit == view.map_unit else (KINDS["portal"][1], 0.4)
            known = o["rewr_build"], unit, o["rewr_realm"], "map"
            _draw_batch(known, lambda: _triangles(o.data, number), rgb, alpha, o.location)
    ends = [e for g in world.world.gaps for e in [_gap_ends(view, world, g)] if e]
    if ends:
        shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        shader.bind()
        shader.uniform_float("color", _linear(GAP_COLOUR, 0.9))
        gpu.state.line_width_set(2)
        batch_for_shader(shader, "LINES", {"pos": [p.tolist() for e in ends for p in e]}).draw(shader)
        gpu.state.line_width_set(1)


# --- characters ---------------------------------------------------------------
#
# The characters of a version follow from its files, and that takes up to a second. So a timer reads them (_cast_step),
# and makes the portraits, a part for each redraw. A panel asks for what it lacks with _ask. What a person clicks does
# not wait for the timer: _cast reads the rest at once.

_WANTED = set()     # what the timer has to do besides the list of the version on show: "all"
_FACES = {}         # the portraits: Blender's previews, by the digest of the character. So they never get old


def _cast(build):
    """{name: characters.Character} of a build."""
    key = _game_dir(), build
    while key not in _CASTS:
        _find_part(key)
    cast, problem = _CASTS[key]
    if problem:
        raise ViewError(problem)
    return cast


def _find_part(key):
    """One step of _cast."""
    try:
        if key not in _FINDING:
            _FINDING[key] = _library("characters").find(_build(key[1])), {}
        work, cast = _FINDING[key]
        for found in work:
            if found:
                cast[found.name] = found
            return
        _CASTS[key] = cast, ""
    except (ViewError, OSError, ValueError) as e:
        _CASTS[key] = {}, str(e)
    _FINDING.pop(key, None)


def _known_cast(build):
    """_cast(), or {} if it is not in memory. For draw(): that must not read a file."""
    return _CASTS.get((_game_dir(), build), ({}, ""))[0]


def _character(build, name):
    who = _cast(build).get(name)
    if who is None:
        raise ViewError("%s has no %s" % (_label(build), name or "characters"))
    return who


def _model(build, name, number):
    key = _game_dir(), build, name, number
    if key not in _MODELS:
        characters = _library("characters")
        try:
            _MODELS[key] = characters.load(_build(build), _character(build, name), number)
        except characters.CharacterError as e:
            raise ViewError(str(e))
    return _MODELS[key]


def _known_model(view, build):
    """The model on show in this version, if it is in memory, or None."""
    return _MODELS.get((_game_dir(), build, view.character, view.model))


def _ask(*more):
    """For draw(): the timer reads what is missing. `more`: "all" for the portraits and the other versions too."""
    _WANTED.update(more)
    if not bpy.app.background and not bpy.app.timers.is_registered(_cast_step) and _missing(bpy.context.scene.rewr_viewer):
        bpy.app.timers.register(_cast_step, first_interval=0.01)


def _missing(view):
    """What the timer does next: (build, None) is a part of its list, (build, character) a portrait. None: nothing."""
    game, everything = _game_dir(), "all" in _WANTED
    near = dict.fromkeys(b for b in ((view.build, view.character_build) if everything else (_subject(view)[0],)) if b)
    for build in near:
        if (game, build) not in _CASTS:
            return build, None
    if everything:
        faces = _faces()
        for build in near:
            for who in _CASTS[game, build][0].values():
                if who.digest not in faces:
                    return build, who
        for build, *_ in _build_items(view, None):
            if (game, build) not in _CASTS:
                return build, None
    return None


def _cast_step():
    if _RUNNING:                # the window changes: that goes first
        return 0.1
    view, end, new = bpy.context.scene.rewr_viewer, time.perf_counter() + MAP_STEP, False
    try:
        while time.perf_counter() < end:
            todo = _missing(view)
            if todo is None:
                _WANTED.clear()
                _redraw()
                return None
            build, who = todo
            key = _game_dir(), build
            if who:
                _add_face(build, who)
            while key not in _CASTS and time.perf_counter() < end:
                _find_part(key)
            new = new or key in _CASTS
    except Exception:           # a timer has nobody to tell
        traceback.print_exc()
        _WANTED.clear()
        return None
    if new:
        _redraw()
    return 0.01


def _faces():
    if "all" not in _FACES:
        _FACES["all"] = bpy.utils.previews.new()
    return _FACES["all"]


def _add_face(build, who):
    """The portrait of a character. One that cannot be read has an empty one."""
    portrait = _library("portrait")
    try:
        model = _library("characters").load(_build(build), who)
        pixels = portrait.draw(_opening(build, who, model), model)
    except (ViewError, _library("characters").CharacterError) as e:
        print("Rewraithed viewer:", e)
        pixels = np.zeros((portrait.SIDE, portrait.SIDE, 4), "u1")
    face, large = _faces().new(who.digest), pixels[::-1] / np.float32(255)
    small = large.reshape(portrait.SIDE // 3, 3, portrait.SIDE // 3, 3, 4).mean((1, 3))       # for the list
    for size, colours, kind in ((portrait.SIDE, large, "image"), (portrait.SIDE // 3, small, "icon")):
        setattr(face, kind + "_size", (size, size))
        setattr(face, kind + "_pixels_float", colours.ravel().tolist())


def _opening(build, who, model):
    """Where the vertices are in the pose that a character opens with."""
    animation, number = _library("animation"), _first_clip(build, who.name)
    if number < 0:
        return model.rest()[0]
    return model.posed(*animation.pose(animation.load(_build(build), who, number, model, keys=1), 0))[0]


def _face(who):
    """The number of its portrait, for an icon. 0: it is not there yet."""
    faces = _faces()
    return faces[who.digest].icon_id if who.digest in faces else 0


def _who(view, build=None):
    """The characters.Character on show, or the same one in another version. None: not there, or not known yet."""
    return _known_cast(build or view.character_build).get(view.character)


def _character_label(view):
    who = _who(view)
    return who.label if who else view.character


def _add_character(scene, model, look, side=""):
    """An object with a material for each of LOOKS: the picture is there also when another one is on show."""
    name, points = "%s (%s)" % (model.name, model.build), model.rest()[0]
    me = _mesh(name, points * SCALE, model.faces, _game_material(name, _picture(name, model.image)), model.uv,
               model.colours.repeat(3, 0), domain="CORNER")
    for other in PLAIN:
        me.materials.append(_plain_material(other))
    c = _collection("Rewraithed character", _collection(ROOT, scene.collection))
    _add(c, "character", name, me, (model.build, model.name), (0, 0, 0), len(model.faces), side)
    _set_look(look)


def _set_look(look):
    for o in _objects("character"):
        me = o.data
        me.polygons.foreach_set("material_index", np.full(len(me.polygons), list(LOOKS).index(look), "i"))
        me.update()


def _draw_bones(view):
    """A line from each bone to its parent, also where the body hides it."""
    build = _build_in(view, bpy.context.area)
    model = _known_model(view, build)
    if model is None or not view.show_bones:
        return

    def lines():
        points, places = (a * SCALE for a in _pose(bpy.context.scene, model))
        ends = [(places[parent], places[i]) for i, parent in enumerate(model.parents) if 0 <= parent < i]
        return _tubes(ends, np.linalg.norm(np.ptp(points, 0)) * 0.005 if len(points) else 1)
    _draw_batch((BONES, build), lines, PICKED, 1.0, (0, 0, 0))


def _forget_bones():
    for known in [k for k in _BATCHES if k[0] == BONES]:
        del _BATCHES[known]


def _draw_title(context, text, below, size):
    """In the upper left corner, beside Blender's own bars and below its own text."""
    over = {r.type: r for r in context.area.regions if r.width > 1 and r.height > 1}
    left = over["TOOLS"].width if "TOOLS" in over else 0
    top = sum(over[kind].height for kind in ("HEADER", "TOOL_HEADER") if kind in over)
    top += size * 2.8 * context.space_data.overlay.show_text
    for line, high, rgb, at in ((text, 1.7, (1, 1, 1), 2.6), (below, 1.15, PICKED, 4.6)):
        blf.size(0, size * high)
        blf.color(0, *rgb, 1)
        blf.position(0, left + size * 1.6, context.region.height - top - size * at, 0)
        blf.draw(0, line)


def _open_character(context, name="", build="", model=0, first=""):
    """Show a character. `first`: beside its version in that build. The camera goes to it, but not from one version of it
    to another. There it goes on with the same animation. Another character opens with its stance."""
    view = context.scene.rewr_viewer
    build = build or view.build
    if not name:
        name = next(iter(_library("characters").groups(_cast(build).values())), ("", []))[1]
        name = name[0].name if name else ""
    before = view.mode, view.character
    clip_first, clip = _clips_to_show(view, name, first, build)
    cameras = {space.as_pointer(): _camera_of(space) for space in _spaces()}
    problems = _show(context, mode="CHARACTER", character=name, character_build=build, character_first=first, model=model,
                     clip=clip, clip_first=clip_first)
    if view.character != before[1] and view.kept:
        _set_time(context.scene, 0)
    if before[0] in ("LEVEL", "COMPARE"):
        _IN_ROOM.clear()
        _IN_ROOM.update(cameras)
    if before != (view.mode, view.character):
        _look(_objects("character"), 1.4)
    if before[0] != "CHARACTER" and not view.above:
        for space in _spaces():
            space.region_3d.view_rotation = FRONT
    if build in {i[0] for i in _build_items(view, context)}:
        view.build = build
    return problems


def _camera_of(space):
    camera = space.region_3d
    return camera.view_location.copy(), camera.view_rotation.copy(), camera.view_distance


def _back_to_room():
    """After a character: each view looks where it looked in the room."""
    _look(_objects("room") + _objects("overlay"))
    for space in _spaces():
        if space.as_pointer() in _IN_ROOM:
            camera = space.region_3d
            camera.view_location, camera.view_rotation, camera.view_distance = _IN_ROOM[space.as_pointer()]
    _IN_ROOM.clear()


def _character_versions(view):
    """[(build, the character in it or None, whether it has the files of the version before)], of the lists that are read."""
    out, last = [], None
    for build, *_ in _build_items(view, None):
        who = _who(view, build)
        out.append((build, who, bool(who) and who.digest == last))
        last = who.digest if who else last
    return out


def _character_comparison(name, first, second, model):
    """(characters.Changes of a model, animation.pairs) of a character between two builds."""
    key = _game_dir(), name, first, second, "character", model
    if key not in _COMPARED:
        changes = _library("characters").compare(_model(first, name, model), _model(second, name, model))
        _COMPARED[key] = changes, _library("animation").pairs(_clips(first, name), _clips(second, name))
    return _COMPARED[key]


def _character_changes(view):
    """_character_comparison of the two versions on show, or None. For draw(): it must not read a file."""
    return _COMPARED.get((_game_dir(), view.character, view.character_first, view.character_build, "character", view.model))


# --- animations ---------------------------------------------------------------
#
# Blender's own time is that of the animation: frame 0 is its first key. So Blender's play, timeline and keys for it all
# work, and _on_frame moves the mesh after each change of the frame. The scene's start and end stay as they are: the
# animation is the scene's preview range. The frame and the preview range of before are in the scene ("kept"), and come
# back with _end_clip. The marks in the timeline are keys of an object of ours, for a property that nothing reads.

BONES = "bones"             # in _BATCHES, with a build: the bones of the pose on show
KEY_MARK = "rewr_key"
_LAST = {}                  # while it plays: "frame", the one before


def _clips(build, name):
    """The animations of a character, from memory if they are there."""
    key = _game_dir(), build, name
    if key not in _CLIPS:
        who = _cast(build).get(name)
        try:
            _CLIPS[key] = _library("animation").clips(_build(build), who) if who else []
        except _library("characters").CharacterError as e:
            raise ViewError(str(e))
    return _CLIPS[key]


def _moves(build, name, number):
    key = _game_dir(), build, name, number
    if key not in _MOVES:
        try:
            _MOVES[key] = _library("animation").load(_build(build), _character(build, name), number, _model(build, name, 0))
        except _library("characters").CharacterError as e:
            raise ViewError(str(e))
    return _MOVES[key]


def _clip_in(view, build):
    """The number of the animation that this version of the character shows. -1: none."""
    return view.clip if build == view.character_build else view.clip_first


def _moves_in(view, build):
    """The values of the animation that this version of the character has on show, if they are in memory, or None. For
    draw() and while it plays."""
    return _MOVES.get((_game_dir(), build, view.character, _clip_in(view, build))) if view.mode == "CHARACTER" else None


def _moves_on_show(view):
    """The same for the time and its keys: of two versions the longer animation. The other one waits at its last key."""
    both = [_moves_in(view, build) for build in (view.character_build, view.character_first) if build]
    return max((m for m in both if m), key=lambda m: m.last, default=None)


def _first_clip(build, name):
    """The number of the animation that a character opens with: its stance, or else its first one. -1: none."""
    good = [c for c in _clips(build, name) if not c.problem]
    stance = _library("animation").STANCE
    return next((c.number for c in good if stance in c.names), min((c.number for c in good), default=-1))


def _twin_clip(name, first, second, number):
    """The number that an animation of one version of a character has in another one. -1: that has none that can be shown."""
    if first == second or number < 0:
        return number
    pairs = _library("animation").pairs(_clips(first, name), _clips(second, name))
    return next((b.number for a, b in pairs if a and b and a.number == number and not b.problem), -1)


def _clips_to_show(view, name, first, build):
    """(clip_first, clip) for a character in two builds, or in one if `first` is empty. The same character goes on with the
    animation on show, another one begins with its stance."""
    if name != view.character:
        clip = _first_clip(build, name)
        return (_twin_clip(name, build, first, clip) if clip >= 0 else _first_clip(first, name)) if first else -1, clip
    now, number = view.character_build, view.clip
    if number < 0 and view.character_first:         # only the left one has it
        now, number = view.character_first, view.clip_first
    try:
        clip = _twin_clip(name, now, build, number)
        if not first:
            return -1, clip
        return _twin_clip(name, build, first, clip) if clip >= 0 else _twin_clip(name, now, first, number), clip
    except ViewError:               # that version is not there any more
        return -1, -1


def _fill_clips(view, moves):
    """The rows of the Animations panel: an animation, or the same one in two versions. `moves`: the model has the bones
    for them."""
    first, second, name = view.character_first, view.character_build, view.character
    if not moves:
        found = []
    elif first:
        found = _character_comparison(name, first, second, view.model)[1]
    else:
        found = [(None, c) for c in _clips(second, name)]
    view.clips.clear()
    row = view.clips.add()
    row.name, row.about = "No Animation", "All bones straight"
    for pair in found:
        _fill_clip(view.clips.add(), pair, (first, second))
    # as a value: _clip_row_update would play it
    view["clip_row"] = next((i for i, row in enumerate(view.clips) if _is_on_show(view, row)), 0)


def _fill_clip(row, pair, builds):
    """One row, from one of animation.pairs(). A version where it is damaged shows nothing, but its tooltip says why. If
    it can be shown in none, the row is off."""
    there = [(c, b) for c, b in zip(pair, builds) if c]
    good = [c for c, _ in there if not c.problem]
    named = good[-1] if good else there[-1][0]
    row.name, row.problem, row.length = named.label, named.problem, max(c.length for c, _ in there)
    row.first, row.number = (c.number if c and (c in good or not good) else -1 for c in pair)
    row.about = "\n".join(("%s: " % _short(b) if builds[0] else "") + _about_clip(c) for c, b in there)
    if builds[0]:
        row.change = _clip_change(*pair)
        row.missing = next(("%s %s" % ("Damaged in" if c else "Not in", _short(b))
                            for c, b in zip(pair, builds) if c not in good), "")


def _clip_change(first, second):
    """One of CHANGES, "same", or "" for one that is damaged in both versions: then nothing tells."""
    if not first or not second:
        return "added" if second else "removed"
    if first.problem and second.problem:
        return ""
    return "same" if first.digest == second.digest else "changed"


def _clip_number(row):
    """Its number in the list."""
    number = row.number if row.number >= 0 else row.first
    return str(number) if number >= 0 else ""


def _is_on_show(view, row):
    return (row.first, row.number) == (view.clip_first, view.clip)


def _about_clip(c):
    """What the tooltip tells."""
    lines = ["Animation %d: %s" % (c.number, " / ".join(c.names) or "the game's data has no name for it")]
    lines += ["It cannot be shown: " + c.problem if c.problem else "%d keys" % c.keys]
    lines += ["It belongs to the object %s" % c.owner] * bool(c.owner)
    return ". ".join(lines)


def _second(scene):
    """Frames for one second of an animation."""
    return scene.render.fps / scene.render.fps_base / scene.rewr_viewer.laid_speed


def _time(scene):
    """The time of the animation, in ms."""
    return (scene.frame_current + scene.frame_subframe) * 1000 / _second(scene)


def _set_time(scene, time):
    _LAST.clear()               # a step back from here is not the end of the animation
    frame = max(time, 0) * _second(scene) / 1000
    whole = math.floor(frame + 1e-4)
    scene.frame_set(whole, subframe=max(frame - whole, 0))


def _start_clip(scene, time=None):
    """The scene's time becomes that of the animation on show, or goes back to its own without one. `time`: go there.
    None: stay, as far as the animation goes."""
    view = scene.rewr_viewer
    moves = _moves_on_show(view)
    if moves is None:
        _end_clip(scene)
        _mark_keys(scene, None)
        _set_pose(scene)
        return
    if not view.kept:
        view.kept = "%d %r %d %d %d %d" % (scene.frame_current, scene.frame_subframe, scene.use_preview_range,
                                           scene.frame_preview_start, scene.frame_preview_end, scene.show_keys_from_selected_only)
        scene.show_keys_from_selected_only = False      # else the timeline has no marks
        time = time or 0
    time = min(_time(scene) if time is None else time, moves.last)
    view.laid_speed = view.speed
    scene.use_preview_range = True              # first: it sets both ends, if they are the same
    scene.frame_preview_start = 0
    scene.frame_preview_end = math.ceil(moves.last * _second(scene) / 1000 - 1e-4)
    _mark_keys(scene, moves)
    _set_time(scene, time)      # _on_frame moves the mesh


def _end_clip(scene):
    """Blender's time as it was before the first animation."""
    view = scene.rewr_viewer
    if not view.kept:
        return
    _stop()
    frame, part, use, start, end, selected = view.kept.split()
    view.kept = ""
    scene.use_preview_range = True
    scene.frame_preview_start, scene.frame_preview_end = int(start), int(end)
    scene.use_preview_range, scene.show_keys_from_selected_only = use == "1", selected == "1"
    scene.frame_set(int(frame), subframe=float(part))


def _mark_keys(scene, moves):
    """A mark in the timeline for each key. None: no marks."""
    for o in _objects("character"):
        old = o.animation_data.action if o.animation_data else None
        o.animation_data_clear()
        if old and not old.users:
            bpy.data.actions.remove(old)
        for key in range(len(moves.values) if moves else 0):
            o[KEY_MARK] = float(key)
            o.keyframe_insert('["%s"]' % KEY_MARK, frame=key * moves.step * _second(scene) / 1000)


def _pose(scene, model):
    """(where each vertex is, where each bone is) now."""
    view = scene.rewr_viewer
    moves = _moves_in(view, model.build)
    if moves is None or len(moves.values[0]) != len(model.places):
        return model.rest()
    time = moves.last if _LAST.get("ended") else _time(scene)
    return model.posed(*_library("animation").pose(moves, time, view.stay))


def _set_pose(scene):
    """Move the mesh of the character on show, or both."""
    view = scene.rewr_viewer
    _forget_bones()
    for o in _objects("character"):
        model = _known_model(view, _about(o)[0])
        if model and len(o.data.vertices) == len(model.vertices):
            o.data.vertices.foreach_set("co", np.asarray(_pose(scene, model)[0] * SCALE, "f").ravel())
            o.data.update()


def _playing():
    return any(w.screen.is_animation_playing for w in bpy.context.window_manager.windows)


def _play():
    """With `sync` Blender leaves out frames when it is late, so the speed is right."""
    if not bpy.app.background and not _playing():
        with bpy.context.temp_override(window=_this_window()):
            bpy.ops.screen.animation_play(sync=True)


def _stop():
    _LAST.clear()
    if not bpy.app.background and _playing():
        with bpy.context.temp_override(window=_this_window()):
            bpy.ops.screen.animation_cancel(restore_frame=False)


@persistent
def _on_frame(scene, *_):
    """After each change of the frame: by play, by a click in the timeline, by a key."""
    view = getattr(scene, "rewr_viewer", None)
    if view is None or view.mode != "CHARACTER" or not view.kept or "ended" in _LAST:
        return
    if not _playing() or any(w.screen.is_scrubbing for w in bpy.context.window_manager.windows):
        _LAST.clear()
    else:
        # Blender always begins again. It can leave out the last frame, so it was there if the frame goes back
        before, _LAST["frame"] = _LAST.get("frame"), scene.frame_current
        if not view.repeat and before is not None and scene.frame_current < before:
            _LAST["ended"] = True           # until the timer has stopped it, the last key stays on show
            bpy.app.timers.register(_stop_at_the_end, first_interval=0.0)
    _set_pose(scene)


@persistent
def _on_play(*_):
    """The button in the panel is Play or Pause, whoever starts or stops it."""
    _redraw()


def _stop_at_the_end():
    """A handler of the frame must not stop what calls it."""
    scene = bpy.context.scene
    moves = _moves_on_show(scene.rewr_viewer) if "ended" in _LAST else None
    if moves:                   # else something else was clicked since then
        _stop()
        _set_time(scene, moves.last)
        _redraw()


def _speed_update(self, context):
    """The same place in the animation, at another frame."""
    if self.kept:
        _start_clip(context.scene)
        _layout()


def _stay_update(self, context):
    _set_pose(context.scene)
    _redraw()


def _clip_row_update(self, context):
    """A click beside the button of a row."""
    row = self.clips[self.clip_row] if 0 <= self.clip_row < len(self.clips) else None
    if row and not _is_on_show(self, row) and not row.problem:
        bpy.ops.rewr_view.clip("EXEC_DEFAULT", True, number=row.number, first=row.first)


def _clip_label(scene, build):
    """"Attack 2, key 10 of 23", for the 3D view of a version. Or why it stands still."""
    view = scene.rewr_viewer
    moves = _moves_in(view, build)
    if moves is None:
        return next((row.missing for row in view.clips if _is_on_show(view, row)), "")
    clips = _CLIPS.get((_game_dir(), build, view.character), ())
    name = next((c.label for c in clips if c.number == _clip_in(view, build)), "")
    return "%s   key %d of %d" % (name, _key_now(scene, moves) + 1, len(moves.values))


def _key_now(scene, moves):
    """The key that the time is at, or behind."""
    return min(int((_time(scene) + 0.5) // moves.step), len(moves.values) - 1)


# --- from above, and a picture ------------------------------------------------

# Material Preview shows its light behind the rooms. Black is that light at 0: the rooms do not use it
ABOVE = {"view_perspective": "ORTHO", "view_rotation": (1, 0, 0, 0), "studiolight_background_alpha": 1,
         "studiolight_intensity": 0, "show_ortho_grid": False}
# for a view whose camera of before is not known: a saved file does not have it, or the view was opened later
USUAL = {"view_perspective": "PERSP", "view_rotation": (0.78, 0.48, 0.21, 0.34), "studiolight_background_alpha": 0,
         "studiolight_intensity": 1, "show_ortho_grid": True}


def _above_update(self, context):
    """From Above: every 3D view straight down, north up, black behind, full of what is on show. A view that was near
    something stays there. Off: the camera of before."""
    def parts(space):
        return space.region_3d, space.shading, space.overlay
    box = _box_on_show() if self.above else None
    for area in _views():
        space = area.spaces.active
        camera, key = space.region_3d, space.as_pointer()
        if self.above and key not in _CAMERAS:
            before = {k: getattr(p, k) for k in ABOVE for p in parts(space) if hasattr(p, k)}
            _CAMERAS[key] = dict(before, view_rotation=camera.view_rotation.copy(),
                                 view_location=camera.view_location.copy(), view_distance=camera.view_distance)
            if box and camera.view_distance > (box[1] - box[0]).length * 0.35:
                camera.view_location, camera.view_distance = (box[0] + box[1]) / 2, _from_above(area, *box)
        for k, value in (ABOVE if self.above else _CAMERAS.pop(key, USUAL)).items():
            setattr(next(p for p in parts(space) if hasattr(p, k)), k, value)


def _box_on_show():
    """(low, high) corner of the rooms, or of the map, in the scene. None: there is nothing."""
    view = bpy.context.scene.rewr_viewer
    world = _world(view) if view.mode == "MAP" else None
    if world:
        return world.box(world.look_at([u for u in world.units if _on_map(view, world, u)] or world.units))
    return _box_around(_objects("room") + _objects("overlay") + _objects("character"))


def _tiles(length, tile):
    """[(start, size)] of the tiles along a side."""
    return [(at, min(tile, length - at)) for at in range(0, length, tile)]


def _part_of(width, height, x, y, w, h):
    """A matrix that makes a part of the view, from the lower left, the whole of it."""
    return Matrix(((width / w, 0, 0, (width - 2 * x - w) / w), (0, height / h, 0, (height - 2 * y - h) / h),
                   (0, 0, 1, 0), (0, 0, 0, 1)))


def _bands(context, space, region, width, height):
    """What a 3D view shows, as the bands of a picture of another size (picture.write_png)."""
    camera, scale = space.region_3d, width / region.width
    size = context.preferences.system.ui_scale * 13 * max(1.0, scale * 0.6)
    overlays, names, lines = space.overlay.show_overlays, [], []
    if overlays:
        names, lines = _all_names(context, camera.perspective_matrix, width, height, size, scale)
    for y, h in reversed(_tiles(height, TILE)):
        band = np.zeros((h, width, 3), "u1")
        for x, w in _tiles(width, TILE):
            matrix = _part_of(width, height, x, y, w, h) @ camera.window_matrix
            off = gpu.types.GPUOffScreen(w, h, format="RGBA8")
            try:
                space.overlay.show_overlays = False         # Blender's own: the grid, the outline of what is selected
                off.draw_view3d(context.scene, context.view_layer, space, region, camera.view_matrix, matrix,
                                do_color_management=True, draw_background=True)
                space.overlay.show_overlays = overlays
                with off.bind():
                    with gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
                        gpu.matrix.load_matrix(camera.view_matrix)
                        gpu.matrix.load_projection_matrix(matrix)
                        _draw_marks()
                    with gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
                        gpu.matrix.load_matrix(Matrix.Translation((-x, -y, 0)))
                        gpu.matrix.load_projection_matrix(
                            Matrix(((2 / w, 0, 0, -1), (0, 2 / h, 0, -1), (0, 0, -1, 0), (0, 0, 0, 1))))
                        _draw_names_and_lines(names, lines, size, context.scene.rewr_viewer.mode != "MAP")
                    data = gpu.state.active_framebuffer_get().read_color(0, 0, w, h, 4, 0, "UBYTE")
            finally:
                space.overlay.show_overlays = overlays
                off.free()
            data.dimensions = w * h * 4
            band[:, x:x + w] = np.array(data, "u1").reshape(h, w, 4)[::-1, :, :3]
        yield band


# --- two versions ---------------------------------------------------------------

def _pair(versions, second, first=""):
    """Two builds to compare: `first`, if it has the room, or the nearest older one with other files, or the
    nearest one at all. Uncut only if a person picked it, or if no other is there. None: only one build has the room."""
    have = _have(versions)
    if len(have) < 2 or second not in have:
        return None
    if first in have and first != second:
        return first, second
    at = i = have.index(second)
    while i and have[i] + "=" in versions.split():      # it has the files of the one before it
        i -= 1
    nearest = have[:i][::-1] + have[at + 1:] + have[:at][::-1]
    return min(nearest, key=lambda b: b == "uncut"), second


# --- side by side: the window -------------------------------------------------

# screen -> its main and its second view, as pointers: an area object from before a change of the window is dead. The
# add-on opened the second one, and closes it again. A workspace has its own screen, so another one keeps its views
_SIDE = {}
_CAMERA = {"last": None}
_TURNS = {}         # job -> how often it started. A new start stops one of the same job that still runs
_RUNNING = set()    # the jobs that still run
_SCREENS = {}       # window -> the screen that it showed when it was drawn last


def _areas():
    """(window, area) of the main and of the second view that a window shows. None for one that is not there."""
    for w in bpy.context.window_manager.windows:
        if w.screen.as_pointer() in _SIDE:
            found = {a.as_pointer(): (w, a) for a in _views_in(w.screen)}
            return tuple(found.get(p) for p in _SIDE[w.screen.as_pointer()])
    return None, None


def _side(area):
    """Which of two views an area is: "first", "second", or "" for any other."""
    at = area.as_pointer()
    return next((side for first, second in _SIDE.values() if second
                 for side, p in (("first", first), ("second", second)) if p == at), "")


def _two(view):
    """The builds of the two versions on show, of a room or of a character."""
    return (view.character_first, view.character_build) if view.mode == "CHARACTER" else (view.first, view.second)


def _build_in(view, area):
    """The version of the character that a 3D view shows."""
    return view.character_first if area and _side(area) == "first" and view.character_first else view.character_build


def _in(window, area):
    return bpy.context.temp_override(window=window, area=area, region=_region(area))


def _leave_local_views():
    for there in _areas():
        if there and there[1].spaces.active.local_view:
            with _in(*there):
                bpy.ops.view3d.localview(frame_selected=False)


def _close_view():
    _, mine = _areas()
    for w in bpy.context.window_manager.windows:
        _SIDE.pop(w.screen.as_pointer(), None)
    if mine:
        with _in(*mine):
            bpy.ops.screen.area_close()


def _open_view():
    main, mine = _areas()
    if main and not mine:
        window, area = main
        main_view = area.as_pointer()
        before = {a.as_pointer() for a in window.screen.areas}
        with _in(window, area):
            bpy.ops.screen.area_split(direction="VERTICAL", factor=0.5)
        # Blender decides which half is the new area: the main view is the left one, with the bar
        halves = sorted((a for a in window.screen.areas if a.as_pointer() not in before or a.as_pointer() == main_view),
                        key=lambda a: a.x)
        _SIDE[window.screen.as_pointer()] = tuple(a.as_pointer() for a in halves)


def _fill_views():
    """Each view gets its own room or character, as Blender's local view. The selection of the user stays."""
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
        shown = next((o for o in objects if o[MARK] in ("room", "character")), None)
        if shown is None:
            continue
        for o in layer.objects:
            o.select_set(o == shown)
        layer.objects.active = shown
        with _in(*there):
            bpy.ops.view3d.localview(frame_selected=False)
        for o in objects:
            o.local_view_set(there[1].spaces.active, True)
    for o in layer.objects:
        o.select_set(o.name in selected)
    layer.objects.active = layer.objects.get(active)
    _share_camera()


def _share_camera():
    _CAMERA["last"] = None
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
        source, target = (b, a) if _CAMERA["last"] and _camera(a) == _CAMERA["last"] else (a, b)
        s, d = source.spaces.active.region_3d, target.spaces.active.region_3d
        for k in ("view_perspective", "view_location", "view_rotation", "view_distance"):
            setattr(d, k, getattr(s, k))
        target.spaces.active.lens = source.spaces.active.lens
        target.tag_redraw()
    _CAMERA["last"] = _camera(a)
    return 0.02


def _side_by_side(view):
    if view.mode == "CHARACTER":
        return bool(view.character_first)
    return bool(view.open_unit) and view.mode == "COMPARE" and view.compare_view == "SIDE"


def _views_are_filled():
    """Both views have what they must show: after another animation of the same characters."""
    return all(_areas()) and all(there[1].spaces.active.local_view and
                                 all(o.local_view_get(there[1].spaces.active) == (o.get("rewr_side") == side) for o in _objects())
                                 for there, side in zip(_areas(), ("first", "second")))


def _layout():
    """Open or close the second view, as the scene's state says. One change of the window for each redraw:
    two in one step act on an area that is not there any more."""
    if bpy.app.background:
        return
    _show_text()
    window = _this_window()
    if "workspace" in _RUNNING or window.screen.show_fullscreen:       # both call this again when they end
        return
    if _lower_areas(window):
        _steps("below", _change_below, _whole_animation)
    if _side_by_side(bpy.context.scene.rewr_viewer):
        if "side" not in _RUNNING and _views_are_filled():
            _share_camera()             # that stops when another screen is on show
            return
        if not _areas()[0]:
            views = _views_in(window.screen)
            if not views:
                return
            main = bpy.context.area if bpy.context.area in views else max(views, key=_pixels)
            _SIDE[window.screen.as_pointer()] = main.as_pointer(), 0
        _steps("side", _leave_local_views, _open_view, _fill_views)
    elif any(w.screen.as_pointer() in _SIDE for w in bpy.context.window_manager.windows):
        _steps("side", _leave_local_views, _close_view)


def _steps(job, *todo):
    """Do one step after the other, each with a redraw behind it. One that returns True is done again."""
    turn = _TURNS[job] = _TURNS.get(job, 0) + 1
    todo = list(todo)
    _RUNNING.add(job)

    def step():
        if _TURNS[job] != turn:
            return None
        try:
            if not todo[0]():
                todo.pop(0)
        except Exception:           # a timer has nobody to tell
            traceback.print_exc()
            todo.clear()
        if todo:
            return 0.05
        _RUNNING.discard(job)
        if job == "workspace" and hasattr(bpy.types.Scene, "rewr_viewer"):       # not when the add-on goes
            _layout()
        return None
    bpy.app.timers.register(step, first_interval=0.01)


def _screen_changed(window):
    """True when a window shows another screen than before: another workspace, or one view on all of it."""
    screen, known = window.screen.as_pointer(), _SCREENS.get(window.as_pointer())
    _SCREENS[window.as_pointer()] = screen
    return known not in (None, screen)


@persistent
def _after_undo(*_):
    view = bpy.context.scene.rewr_viewer
    if _workspaces() and _text() is None:       # it is a step from before the workspace
        _write_text(view)
    if view.above != bool(_CAMERAS):            # undo brings the button back, not the camera
        _above_update(view, None)
    if view.mode == "MAP":
        _start_map()
    else:
        _end_map()
    if _LAST and not view.kept:                 # it is a step from before the animation that plays
        _stop()
    _forget_bones()                             # they are those of another frame. The mesh came back with it
    _sky(view)
    _layout()


@persistent
def _after_load(*_):
    """A file that was saved with two views opens with them."""
    _RUNNING.clear()
    _SCREENS.clear()
    _CAMERAS.clear()
    _SKIES.clear()
    _IN_ROOM.clear()
    _LAST.clear()
    _end_map()
    _remove([o for o in _objects("map") if not _units(o)])      # version 0.2.0 had an object for each room
    view = bpy.context.scene.rewr_viewer
    if view.above:                              # the file does not have the camera of before
        _CAMERAS.update((space.as_pointer(), dict(USUAL)) for space in _spaces())
    if view.mode == "MAP":
        _start_map()
    screens = {s.as_pointer(): _views_in(s) for s in bpy.data.screens}
    for screen, pair in list(_SIDE.items()):
        if pair[0] not in [a.as_pointer() for a in screens.get(screen, ())]:
            del _SIDE[screen]
    for screen, views in screens.items() if _side_by_side(view) else ():
        local = sorted((a for a in views if a.spaces.active.local_view), key=lambda a: a.x)
        if screen not in _SIDE and len(local) == 2:
            _SIDE[screen] = tuple(a.as_pointer() for a in local)
    if _workspaces():
        _hide_panels()
    _layout()
    if not bpy.app.background:
        bpy.app.timers.register(_read_again, first_interval=0.1)


def _read_again():
    """The rooms and the character of a saved file: it has their meshes, but not what the panels and the names tell."""
    view = bpy.context.scene.rewr_viewer
    for o in _objects("room") + _objects("character"):
        try:
            if o[MARK] == "room":
                _room(*_about(o))
                continue
            build, name = _about(o)
            _model(build, name, view.model)
            _clips(build, name)
            if _clip_in(view, build) >= 0:
                _moves(build, name, _clip_in(view, build))
            if view.character_first:
                _character_comparison(name, view.character_first, view.character_build, view.model)
            _set_pose(bpy.context.scene)
        except ViewError as e:
            print("Rewraithed viewer:", e)
    _sky(view)
    _redraw()


def _draw_build():
    """The build's name in each of the two views."""
    area, window = bpy.context.area, bpy.context.window
    if window and _screen_changed(window):          # Blender tells nobody else
        bpy.app.timers.register(_layout, first_interval=0.01)
    side, view = _side(area) if area else "", bpy.context.scene.rewr_viewer
    if not side or not _side_by_side(view):         # the second view is about to close
        return
    name = _short(_two(view)[side == "second"])
    blf.size(0, 22)
    blf.enable(0, blf.SHADOW)
    blf.shadow(0, 5, 0, 0, 0, 1)
    blf.color(0, 1, 1, 1, 1)
    blf.position(0, (bpy.context.region.width - blf.dimensions(0, name)[0]) / 2, 24, 0)
    blf.draw(0, name)
    blf.disable(0, blf.SHADOW)


# --- the workspace "Viewer" -----------------------------------------------------
#
#   Room, Maps,     |  3D view          |  Inspector, Linked to,
#   Overlays,       |                   |  What changed
#   Elements        |-------------------|
#                   |  the script       |

def _workspaces():
    """The workspaces that this add-on made."""
    return [w for w in bpy.data.workspaces if w.get(MARK)]


def _in_viewer(context):
    return context.workspace is not None and bool(context.workspace.get(MARK))


def _text_views():
    return [a.spaces.active for w in _workspaces() for s in w.screens for a in s.areas if a.type == "TEXT_EDITOR"]


def _show_text():
    """The text editors of the workspace show the add-on's text, also after an undo."""
    text = _text()
    for space in _text_views() if text else ():
        if space.text != text:
            space.text = text


def _lower_areas(window):
    """The area below the 3D view of the workspace. It has the script, or the timeline of a character: then the script
    is still among the things that it goes back to."""
    return [a for a in window.screen.areas if a.type in ("TEXT_EDITOR", "DOPESHEET_EDITOR") and
            any(s.type == "TEXT_EDITOR" for s in a.spaces)] if window.workspace.get(MARK) else []


def _change_below():
    window, timeline = _this_window(), bpy.context.scene.rewr_viewer.mode == "CHARACTER"
    for area in _lower_areas(window):
        if timeline != (area.type == "DOPESHEET_EDITOR"):
            with bpy.context.temp_override(window=window, area=area):
                area.ui_type = "TIMELINE" if timeline else "TEXT_EDITOR"
        if timeline:                # only the marks of the character, not the keys of the user's own things
            area.spaces.active.dopesheet.filter_collection = bpy.data.collections.get("Rewraithed character")
    _show_text()


def _whole_animation():
    window = _this_window()
    for area in _lower_areas(window) if bpy.context.scene.rewr_viewer.kept else ():
        if area.type == "DOPESHEET_EDITOR":
            with _in(window, area):
                bpy.ops.action.view_all()


def _new_workspace():
    """Make it from a copy of the one on show: all goes but the largest 3D view, and that one is cut. The steps find
    their areas by pointer in that copy only, so nothing of the user's own changes."""
    names = {w.name for w in bpy.data.workspaces}
    at = _this_window().as_pointer()
    made = {}

    def window():
        found = _window(at)
        if made and found.workspace.name != made["name"]:
            raise ViewError("Another workspace was opened too early. Press Viewer Layout again")
        return found

    def area(which):
        return next(a for a in window().screen.areas if a.as_pointer() == made[which])

    def copy():
        with bpy.context.temp_override(window=window()):
            bpy.ops.workspace.duplicate()

    def find():
        there = window()
        if there.workspace.name in names:
            raise ViewError("Blender made no new workspace")
        there.workspace.name = WORKSPACE
        made.update(name=there.workspace.name, main=max(_views_in(there.screen), key=_pixels).as_pointer())
        if area("main").spaces.active.local_view:
            with _in(there, area("main")):
                bpy.ops.view3d.localview(frame_selected=False)

    def close_another():
        for a in window().screen.areas:
            if a.as_pointer() != made["main"]:
                try:
                    with bpy.context.temp_override(window=window(), area=a):
                        if "FINISHED" in bpy.ops.screen.area_close():
                            return True
                except RuntimeError:        # it has no neighbour that can take its place now
                    pass
        return False

    def cut(name, direction, factor, kind):
        def split():
            there, main = window(), area("main")
            before = {a.as_pointer() for a in there.screen.areas} - {made["main"]}
            with _in(there, main):
                bpy.ops.screen.area_split(direction=direction, factor=factor)
            small, large = sorted((a for a in there.screen.areas if a.as_pointer() not in before), key=_pixels)
            made.update({name: small.as_pointer(), "main": large.as_pointer()})

        def fill():
            with bpy.context.temp_override(window=window(), area=area(name)):
                area(name).type = kind
        return split, fill

    def dress():
        for name, tab in zip(("left", "right"), COLUMNS):
            space = area(name).spaces.active
            space.context, space.show_region_header = tab.upper(), False
        script, space = area("script").spaces.active, area("main").spaces.active
        script.show_region_header = script.show_region_footer = script.show_line_numbers = False
        script.show_word_wrap = True
        space.show_region_header = space.show_region_toolbar = space.show_region_ui = False
        space.show_region_tool_header = True
        space.overlay.show_floor = space.overlay.show_axis_x = space.overlay.show_axis_y = False
        window().workspace[MARK] = True
        _hide_panels()
        _write_text(bpy.context.scene.rewr_viewer)
        _redraw()
    _steps("workspace", copy, find, close_another, *cut("left", "VERTICAL", 0.19, "PROPERTIES"),
           *cut("right", "VERTICAL", 0.77, "PROPERTIES"), *cut("script", "HORIZONTAL", 0.25, "TEXT_EDITOR"), dress)


_HIDDEN = {}        # Blender's panels in the two columns -> their own poll, or None for one that they inherit


def _all_panels(parent=None):
    for p in (parent or bpy.types.Panel).__subclasses__():
        yield p
        yield from _all_panels(p)


def _hide_panels():
    """Blender's own panels are not in the columns of the workspace "Viewer". They stay everywhere else."""
    def elsewhere(poll):
        return classmethod(lambda cls, context: not _in_viewer(context) and poll(context))
    for p in set(_all_panels()):
        if getattr(p, "bl_space_type", "") == "PROPERTIES" and getattr(p, "bl_context", "") in COLUMNS and \
                p not in _HIDDEN and p not in PANELS and \
                any("poll" in c.__dict__ for c in p.__mro__ if c is not bpy.types.Panel):
            own = p.__dict__.get("poll")
            try:
                p.poll = elsewhere(p.poll)
            except (AttributeError, TypeError):     # it stays, below ours
                continue
            _HIDDEN[p] = own


def _show_panels():
    for p, own in _HIDDEN.items():
        if own is None:
            del p.poll
        else:
            p.poll = own
    _HIDDEN.clear()


def _remove_workspaces():
    """Away with the workspace, the text and each second view, also where another workspace has it."""
    text = _text()
    if text:
        bpy.data.texts.remove(text)
    if bpy.app.background:
        return
    here = _this_window().workspace
    at = _this_window().as_pointer()

    def go(name):
        def change():
            if name in bpy.data.workspaces:
                _window(at).workspace = bpy.data.workspaces[name]
        return change

    def delete():
        with bpy.context.temp_override(window=_window(at)):
            bpy.ops.workspace.delete()          # the one on show
    todo = []
    for w in bpy.data.workspaces:
        if w.get(MARK):
            todo += [go(w.name), delete]
        elif any(s.as_pointer() in _SIDE for s in w.screens):
            todo += [go(w.name), _leave_local_views, _close_view]
    if todo:
        _steps("workspace", *todo, *([] if here.get(MARK) else [go(here.name)]))


# --- operators ----------------------------------------------------------------

class REWR_VIEW_OT_window(bpy.types.Operator):
    bl_idname = "rewr_view.window"
    bl_label = "Viewer Layout"
    bl_description = "Go to the workspace \"Viewer\": the 3D view with all panels around it, and the script below. " \
                     "The first time it is made. Your other workspaces stay as they are"

    @classmethod
    def poll(cls, context):
        return not (bpy.app.background or context.window is None or "workspace" in _RUNNING or _in_viewer(context))

    def execute(self, context):
        own = _workspaces()
        if own:
            context.window.workspace = own[0]
        else:
            _new_workspace()
        return {"FINISHED"}


def _open(context, name, unit):
    view = context.scene.rewr_viewer
    room = _room(name, unit)
    versions = _versions(unit)
    pair = None
    if view.mode == "COMPARE":      # the same two builds, if both have this room too
        pair = _pair(versions, view.second if {view.first, view.second} <= set(_have(versions)) else name, view.first)
    change = dict(first=pair[0], second=pair[1]) if pair else dict(mode="LEVEL")
    _show(context, open_unit=unit, open_build=name, anchor=name, versions=versions, joined=0, **change)
    _look(_objects("room") + _objects("overlay"))
    return room


class REWR_VIEW_OT_open(bpy.types.Operator):
    bl_idname = "rewr_view.open"
    bl_label = "Open Room"
    bl_description = "Show this room in place of what the viewer shows now"
    bl_options = {"UNDO"}

    unit: StringProperty(options={"SKIP_SAVE"})         # empty: the one in the box
    build: StringProperty(options={"SKIP_SAVE"})        # empty: the one in the menu

    def execute(self, context):
        view = context.scene.rewr_viewer
        build = self.build or view.build
        try:
            room = _open(context, build, self.unit or view.unit.strip().lower())
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        view.unit = room.unit
        _pick_in_editor(context.scene, build, room.unit)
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
        _look(rooms)
        for p in problems:
            print("Rewraithed viewer:", p)
        more = ", %d doorways lead nowhere (see the console)" % len(problems) if problems else ""
        self.report({"INFO"}, "%d rooms in %.1f s%s" % (len(rooms), time.time() - start, more))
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
            if view.mode == "MAP":
                _clear()
                _show(context)
            elif view.open_unit:
                _show(context, versions=_versions(view.open_unit))
            elif view.mode == "CHARACTER":
                _show(context)
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}


class _Shows:
    """An operator that changes the state."""
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        view = context.scene.rewr_viewer
        return bool(view.open_unit) or view.mode in ("MAP", "CHARACTER")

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


def _versions_on_show(view):
    """The builds that have the room or the character, as _versions() has them. On the map all that are here."""
    if view.mode == "MAP":
        return " ".join(i[0] for i in _build_items(view, None))
    if view.mode == "CHARACTER":
        return " ".join(build + "=" * same if who else "-" + build for build, who, same in _character_versions(view))
    return view.versions


class REWR_VIEW_OT_show(_Shows, bpy.types.Operator):
    bl_idname = "rewr_view.show"
    bl_label = "Show"

    what: StringProperty(options={"SKIP_SAVE"})         # one of STATE
    value: StringProperty(options={"SKIP_SAVE"})

    @classmethod
    def description(cls, context, properties):
        what, value = properties.what, properties.value
        if what == "mode":
            return {"LEVEL": "One version of the room", "COMPARE": "Two versions of the room, or of the character on show",
                    "MAP": "All rooms of this version, each at its place"}.get(value, "")
        if what == "compare_view":
            return {"TOGGLE": "One of the two versions. Page Up and Page Down change to the other one",
                    "OVERLAY": "Both in one picture: grey faces are the same, red ones are removed, green ones are new",
                    "SIDE": "Two views with one camera"}.get(value, "")
        versions = _versions_on_show(context.scene.rewr_viewer)
        name = _label(value) if value in _have(versions) else value
        same = value + "=" in versions.split()
        return name + ". The same files as the version before it" * same

    def execute(self, context):
        view, change = context.scene.rewr_viewer, {self.what: self.value}
        characters = view.mode == "CHARACTER" and (self.what in ("first", "second") or change == {"mode": "COMPARE"})
        for build, *_ in _build_items(view, context) if characters else ():     # the timer can still be at work
            try:
                _cast(build)
            except ViewError:           # a version that cannot be read is off in the menus
                pass
        builds = _have(_versions_on_show(view))
        allowed = {"mode": ("LEVEL", "COMPARE", "MAP"), "compare_view": VIEWS, "shown": ("first", "second"),
                   "open_build": builds, "first": builds, "second": builds}
        if self.value not in allowed.get(self.what, ()):
            self.report({"ERROR"}, "There is no %s %r here" % (self.what, self.value))
            return {"CANCELLED"}
        if characters:
            return self.compare_characters(context, view)
        if change == {"mode": "MAP"}:
            build, unit = _subject(view)
            unit = view.map_unit if view.mode == "MAP" else unit
            change.update(map_unit=unit, map_area=_area_to_show(view, build, unit), open_build=build)
        elif self.what == "mode" and view.mode == "MAP":
            if not self.leave_map(context):
                return {"CANCELLED"}
            if self.value == "LEVEL":
                return {"FINISHED"}
        if change == {"mode": "LEVEL"} and view.mode == "COMPARE":
            change["open_build"] = _subject(view)[0]
        from_character = view.mode == "CHARACTER" and self.value == "LEVEL"
        if from_character and not view.open_unit:
            self.report({"ERROR"}, "Open a room first: in the tab Maps")
            return {"CANCELLED"}
        if change == {"mode": "COMPARE"} and view.mode == "LEVEL":
            pair = _pair(view.versions, view.open_build, view.first)
            if pair is None:
                self.report({"ERROR"}, "Only one version of %s is here" % view.open_unit)
                return {"CANCELLED"}
            change.update(first=pair[0], second=pair[1], shown="second")
        for one, other in (("first", "second"), ("second", "first")):
            if self.what == one and self.value == getattr(view, other):         # the same one twice: change places
                change[other] = getattr(view, one)
        done = self.change(context, **change)
        if from_character and done == {"FINISHED"}:
            _back_to_room()
        return done

    def compare_characters(self, context, view):
        """Two versions of the character on show, side by side."""
        pair = {"first": view.character_first, "second": view.character_build}
        if self.what in pair:
            other = "second" if self.what == "first" else "first"
            if pair[other] == self.value:       # the same one twice: change places
                pair[other] = pair[self.what]
            pair[self.what] = self.value
        found = _pair(_versions_on_show(view), pair["second"], pair["first"])
        try:
            if found is None:
                raise ViewError("Only one version of %s is here" % _character_label(view))
            _open_character(context, view.character, found[1], view.model, found[0])
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        return {"FINISHED"}

    def leave_map(self, context):
        """Open the room that was clicked on the map. False: that is not possible."""
        view = context.scene.rewr_viewer
        unit = view.map_unit or view.open_unit
        try:
            if not unit:
                raise ViewError("Click a room on the map first")
            _open(context, view.open_build, unit)
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return False
        view.unit = unit
        return True


class REWR_VIEW_OT_step(_Shows, bpy.types.Operator):
    bl_idname = "rewr_view.step"
    bl_label = "Next Version"
    bl_description = "Show the next or the previous version of the room, or of the character"

    by: IntProperty(default=1)

    def execute(self, context):
        view = context.scene.rewr_viewer
        if view.mode == "CHARACTER":
            return {"CANCELLED"} if view.character_first else self.step_character(context, view)
        have = _have(_versions_on_show(view))
        if view.mode != "COMPARE" and len(have) > 1 and view.open_build in have:
            return self.change(context, open_build=have[(have.index(view.open_build) + self.by) % len(have)])
        if view.mode == "COMPARE" and view.compare_view == "TOGGLE":
            return self.change(context, shown="first" if view.shown == "second" else "second")
        return {"CANCELLED"}

    def step_character(self, context, view):
        builds = [i[0] for i in _build_items(view, context)]
        at = builds.index(view.character_build) if view.character_build in builds else 0
        for i in range(1, len(builds)):
            build = builds[(at + i * self.by) % len(builds)]
            try:
                there = view.character in _cast(build)
            except ViewError:               # that version cannot be read: the one after it
                there = False
            if there:
                _open_character(context, view.character, build, view.model)
                return {"FINISHED"}
        return {"CANCELLED"}


class REWR_VIEW_OT_character(bpy.types.Operator):
    bl_idname = "rewr_view.character"
    bl_label = "Characters"
    bl_options = {"UNDO"}

    name: StringProperty(options={"SKIP_SAVE"})         # empty: the one from before, or the first one
    build: StringProperty(options={"SKIP_SAVE"})        # empty: the one in the menu
    model: IntProperty(default=-1, options={"SKIP_SAVE"})       # -1: the same as now, or the first one of another character

    @classmethod
    def description(cls, context, properties):
        if not properties.name:
            return "Raziel, the monsters and the others, one version at a time"
        if properties.model >= 0:
            return "Another model of the same character. All of them have the same bones, or it is only a part"
        return "Show this character" + (" in %s" % _label(properties.build) if properties.build else "")

    def execute(self, context):
        view = context.scene.rewr_viewer
        name = self.name or view.character
        model = self.model if self.model >= 0 else view.model if name == view.character else 0
        build = self.build or (view.character_build if not self.name and view.character else view.build)
        # a click in the list keeps both versions. The button in the bar goes back to one
        first = view.character_first if self.name and view.mode == "CHARACTER" else ""
        if first and first == build:            # the menu has the left version now: change places
            first = view.character_build
        try:
            if first and name not in _cast(first):
                self.report({"INFO"}, "%s is not in %s: here is only %s" % (name, _label(first), _label(build)))
                first = ""
            problems = _open_character(context, name, build, model, first)
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        for p in problems:
            self.report({"WARNING"}, "%s: %s" % (view.character, p))
        return {"FINISHED"}


class REWR_VIEW_OT_clip(bpy.types.Operator):
    bl_idname = "rewr_view.clip"
    bl_label = "Show Animation"
    bl_options = {"UNDO"}

    number: IntProperty(default=-1, options={"SKIP_SAVE"})      # -1: none
    first: IntProperty(default=-1, options={"SKIP_SAVE"})       # the same for the left one of two versions
    row: IntProperty(default=-1, options={"SKIP_SAVE"})         # for its tooltip

    @classmethod
    def poll(cls, context):
        return context.scene.rewr_viewer.mode == "CHARACTER"

    @classmethod
    def description(cls, context, properties):
        rows = context.scene.rewr_viewer.clips
        return rows[properties.row].about if 0 <= properties.row < len(rows) else ""

    def execute(self, context):
        view = context.scene.rewr_viewer
        try:
            _show(context, clip=self.number, clip_first=self.first if view.character_first else -1)
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        if view.kept:
            _set_time(context.scene, 0)
            _play()
        return {"FINISHED"}


class _OnClip:
    """An operator for the animation on show."""

    @classmethod
    def poll(cls, context):
        return _moves_on_show(context.scene.rewr_viewer) is not None


class REWR_VIEW_OT_play(_OnClip, bpy.types.Operator):
    bl_idname = "rewr_view.play"
    bl_label = "Play"
    bl_description = "Play the animation, or stop it where it is. At its end it begins again"

    def execute(self, context):
        scene, moves = context.scene, _moves_on_show(context.scene.rewr_viewer)
        if _playing():
            _stop()
        else:
            if _time(scene) > moves.last - 1:
                _set_time(scene, 0)
            _play()
        _redraw()
        return {"FINISHED"}


class REWR_VIEW_OT_key(_OnClip, bpy.types.Operator):
    bl_idname = "rewr_view.key"
    bl_label = "Go to Key"

    to: EnumProperty(items=[("FIRST", "First Key", ""), ("BACK", "One Key Back", ""), ("NEXT", "Next Key", ""), ("LAST", "Last Key", "")])

    @classmethod
    def description(cls, context, properties):
        return {"FIRST": "Go to the first key", "BACK": "Go to the key before", "NEXT": "Go to the next key",
                "LAST": "Go to the last key"}[properties.to] + ", and stop there"

    def execute(self, context):
        scene, moves = context.scene, _moves_on_show(context.scene.rewr_viewer)
        _stop()
        now, last = _key_now(scene, moves), len(moves.values) - 1
        between = _time(scene) > now * moves.step + 0.5
        key = {"FIRST": 0, "BACK": now if between else now - 1, "NEXT": now + 1, "LAST": last}[self.to]
        _set_time(scene, min(max(key, 0), last) * moves.step)
        _redraw()
        return {"FINISHED"}


class REWR_VIEW_OT_select(bpy.types.Operator):
    bl_idname = "rewr_view.select"
    bl_label = "Select"
    bl_description = "Select this. If it is in another room, open that room"

    target: StringProperty(options={"SKIP_SAVE"})       # "<unit>/<key>", or "<unit>/" for the room itself
    go: BoolProperty(options={"SKIP_SAVE"})             # look at it, too

    @classmethod
    def poll(cls, context):
        return bool(context.scene.rewr_viewer.open_unit)

    def execute(self, context):
        view = context.scene.rewr_viewer
        unit, _, key = self.target.partition("/")
        build = _subject(view)[0]
        opened = unit != view.open_unit and (build, unit) not in map(_about, _objects("room"))
        try:
            if opened or not key:
                _open(context, build, unit)
                view.unit = unit
            e = _library("elements").find(_room(build, unit).elements, key) if key else None
        except ViewError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        _select(view, "%s/%s" % (unit, e.key) if e else "")
        if key and not e:
            self.report({"WARNING"}, "%s has no %s" % (unit, _far_name(self.target)))
        if e and (self.go or opened):
            _look_at_selected(view)
        if opened:
            bpy.ops.ed.undo_push(message="Open " + unit)
        return {"FINISHED"}


class REWR_VIEW_OT_map(_Shows, bpy.types.Operator):
    bl_idname = "rewr_view.map"
    bl_label = "Whole Map"
    bl_description = "All rooms of this version, or one area, each room at its place. " \
                     "The rooms appear area by area. Esc stops that"

    area: StringProperty(options={"SKIP_SAVE"})         # empty: all of them

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        view = context.scene.rewr_viewer
        if view.mode == "MAP":
            return self.change(context, map_area=self.area)
        # from the Maps panel it is the version that is picked there
        return self.change(context, mode="MAP", map_area=self.area, map_unit=view.open_unit, open_build=view.build)


class _OnMap:
    @classmethod
    def poll(cls, context):
        view = context.scene.rewr_viewer
        return view.mode == "MAP" and _world(view) is not None


class REWR_VIEW_OT_stop(bpy.types.Operator):
    bl_idname = "rewr_view.stop"
    bl_label = "Stop"
    bl_description = "Load no more rooms. Those that are there stay"

    @classmethod
    def poll(cls, context):
        return bool(_MAP.get("work"))

    def execute(self, context):
        _end_map(forget=False)
        _redraw()
        return {"FINISHED"}


class REWR_VIEW_OT_load_rest(_OnMap, bpy.types.Operator):
    bl_idname = "rewr_view.load_rest"
    bl_label = "Load the Rest"
    bl_description = "Go on where the map stopped"

    def execute(self, context):
        _start_map()
        return {"FINISHED"}


class REWR_VIEW_OT_close_map(bpy.types.Operator):
    bl_idname = "rewr_view.close_map"
    bl_label = "Close Map"
    bl_description = "Let the rooms of the map go. They take memory as long as they are here"

    @classmethod
    def poll(cls, context):
        return context.scene.rewr_viewer.mode != "MAP" and bool(_objects("map"))

    def execute(self, context):
        _end_map()
        _remove(_objects("map"))
        _BATCHES.clear()            # it has the rooms that were clicked
        return {"FINISHED"}


class REWR_VIEW_OT_area(_OnMap, bpy.types.Operator):
    """An area's eye, or a look at it. Not an undo step: that would copy the whole map."""
    bl_idname = "rewr_view.area"
    bl_label = "Area"
    bl_options = {"INTERNAL"}

    area: StringProperty(options={"SKIP_SAVE"})
    what: StringProperty(default="EYE", options={"SKIP_SAVE"})          # or LOOK, ALL, NONE

    @classmethod
    def description(cls, context, properties):
        return {"EYE": "Show or hide this area, for example to see what is below it", "LOOK": "Look at this area",
                "ALL": "Show every area", "NONE": "Hide every area"}.get(properties.what, "")

    def execute(self, context):
        view = context.scene.rewr_viewer
        world, hidden = _world(view), [h for h in view.map_hidden.split(";") if h]
        if self.what == "LOOK":
            _look_at(*world.box(world.look_at([u for u in world.units if world.row[u] == self.area])))
            return {"FINISHED"}
        if self.what == "EYE":
            hidden = [h for h in hidden if h != self.area] if self.area in hidden else hidden + [self.area]
        else:
            hidden = list(world.rows) if self.what == "NONE" else []
        view.map_hidden = ";".join(hidden)
        _set_areas(view)
        return {"FINISHED"}


def _pick_room(view, unit, look=False):
    """Select a room of the map."""
    view.map_unit = unit
    if look:
        _look_at(*_world(view).box([unit]))
    _redraw()


class REWR_VIEW_OT_map_room(_OnMap, bpy.types.Operator):
    bl_idname = "rewr_view.map_room"
    bl_label = "Go There"
    bl_description = "Select this room on the map and look at it"
    bl_options = {"INTERNAL"}

    unit: StringProperty(options={"SKIP_SAVE"})

    def execute(self, context):
        view = context.scene.rewr_viewer
        if self.unit not in _world(view).area:
            return {"CANCELLED"}
        _pick_room(view, self.unit, True)
        return {"FINISHED"}


def _level_editor():
    """The level editor's module, or None when that add-on is off."""
    return sys.modules.get(getattr(getattr(bpy.types, "REWR_PT_panel", None), "__module__", None))


def _why_not_edit(view):
    """Why the level editor cannot open the room on show, or ""."""
    build = _subject(view)[0]
    if _level_editor() is None:
        return "Turn on the add-on Rewraithed level editor"
    if build in ("remaster", "uncut"):
        return "The level editor cannot open the %s version of a room. Choose another version above" % _label(build)
    return ""


class REWR_VIEW_OT_edit(bpy.types.Operator):
    bl_idname = "rewr_view.edit"
    bl_label = "Edit This Room"
    bl_description = "Open the room in the level editor, on the tab Rewraithed. The viewer closes it"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        view = context.scene.rewr_viewer
        if not view.open_unit or view.mode not in ("LEVEL", "COMPARE"):
            return False
        why = _why_not_edit(view)
        if why:
            cls.poll_message_set(why)
        return not why

    def invoke(self, context, event):
        if _level_editor()._unit_changed(context.scene):
            return context.window_manager.invoke_confirm(
                self, event, title="Changes that are not saved",
                message="%s in the level editor has changes. They are lost" % context.scene.rewr_open_unit, confirm_text="Open")
        return self.execute(context)

    def execute(self, context):
        scene, view = context.scene, context.scene.rewr_viewer
        build, unit = _subject(view)
        version = EDITOR_VERSIONS.get(build, build)
        try:
            if scene.rewr_version != version:
                scene.rewr_version = version
        except TypeError:
            self.report({"ERROR"}, "To edit %s, press Load Earlier Areas in the launcher" % _label(build))
            return {"CANCELLED"}
        if unit not in scene.rewr_units:
            self.report({"ERROR"}, "The level editor has no %s in %s" % (unit, _label(build)))
            return {"CANCELLED"}
        scene.rewr_unit = unit
        if "FINISHED" not in bpy.ops.rewraithed.open_unit():
            self.report({"ERROR"}, "The level editor could not open %s (see its log)" % unit)
            return {"CANCELLED"}
        _close_room(view)
        if not bpy.app.background:
            bpy.app.timers.register(_editors_tab(), first_interval=0.0)
        return {"FINISHED"}


def _editors_tab():
    """A timer that opens the sidebars on the level editor's tab. One that was closed has no tabs before it is drawn."""
    tries = iter(range(20))

    def step():
        done = True
        for area in _views_in(_this_window().screen):
            area.spaces.active.show_region_ui = True
            for region in area.regions:
                if region.type == "UI":
                    try:
                        region.active_panel_category = "Rewraithed"
                    except (AttributeError, TypeError, ValueError):
                        done = False
        return None if done or next(tries, None) is None else 0.1
    return step


def _close_room(view):
    """Nothing is on show, as before the first room."""
    _clear(maps=False)
    view.open_unit, view.joined, view.mode = "", 0, "LEVEL"
    view.items.clear()
    _select(view, "")
    _sky(view)
    _layout()


class REWR_VIEW_OT_picture(bpy.types.Operator):
    bl_idname = "rewr_view.picture"
    bl_label = "Save Picture"
    bl_description = "Save what this 3D view shows as a .png. " \
                     "It has the game's textures: keep it for yourself, or ask who owns them"

    filepath: StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    filter_glob: StringProperty(default="*.png", options={"HIDDEN"})
    check_existing: BoolProperty(default=True, options={"HIDDEN"})
    long_side: IntProperty(name="Long Side", default=4096, min=256, max=8192, subtype="PIXEL",
                           description="How many texels the longer side of the picture has")

    @classmethod
    def poll(cls, context):
        return _Shows.poll.__func__(cls, context) and not bpy.app.background

    def invoke(self, context, event):
        view = context.scene.rewr_viewer
        name, build = view.open_unit, _subject(view)[0]
        if view.mode == "MAP":
            name = view.map_area.lower().replace(" ", "-") or "map"
        elif view.mode == "CHARACTER":
            name, build = view.character, _build_in(view, context.area)
        self.filepath = "%s-%s%s.png" % (name, build, "-above" if view.above else "")
        self.at = context.area.as_pointer() if context.area and context.area.type == "VIEW_3D" else 0
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        window = _this_window()
        views = _views_in(window.screen)
        if not views:
            self.report({"ERROR"}, "There is no 3D view here")
            return {"CANCELLED"}
        area = next((a for a in views if a.as_pointer() == getattr(self, "at", 0)), max(views, key=_pixels))
        region = _region(area)
        scale = self.long_side / max(region.width, region.height)
        size = [max(round(s * scale), 1) for s in (region.width, region.height)]
        path = bpy.path.ensure_ext(bpy.path.abspath(self.filepath), ".png")
        try:
            with _in(window, area):
                _library("picture").write_png(path, *size, _bands(bpy.context, area.spaces.active, region, *size))
        except (OSError, ViewError) as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, "%s: %d x %d" % (path, *size))
        return {"FINISHED"}


def _look_at_selected(view):
    room, e = _picked(view)
    if not e:
        return
    anchor = _anchor(room, e, view.realm.lower())
    offset = next((o.location for o in _objects("room") if _about(o) == (room.build, room.unit)), None)
    if anchor is not None and offset is not None:
        _go_to(offset + Vector(anchor * SCALE), _extent(e))


class REWR_VIEW_OT_pick(bpy.types.Operator):
    """A click in the 3D view, on a name or a mark. Any other click goes on to Blender."""
    bl_idname = "rewr_view.pick"
    bl_label = "Select Element"
    bl_options = {"INTERNAL"}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D" and context.region.type == "WINDOW" and \
            _Shows.poll.__func__(cls, context)

    def invoke(self, context, event):
        view = context.scene.rewr_viewer
        target = _under_mouse(context, event.mouse_region_x, event.mouse_region_y)
        if not target:
            return {"PASS_THROUGH"}
        if view.mode == "MAP":
            what, _, name = target.partition(":")
            if what == "area":
                bpy.ops.rewr_view.area(area=name, what="LOOK")
            elif what == "open":
                bpy.ops.rewr_view.open("EXEC_DEFAULT", True, unit=name, build=view.open_build)
            else:
                _pick_room(view, target.strip("/"))
            return {"FINISHED"}
        space, own, (unit, _, key) = context.space_data, _subject(view)[0], target.partition("/")
        here = next((o["rewr_build"] for o in _objects("room") if space.local_view and o.local_view_get(space)), own)
        if here != own:                     # the other one of two views
            key = _twin(unit, here, own, key)
        if key:
            _select(view, "%s/%s" % (unit, key))
        return {"FINISHED"}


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
        anchor = _anchor(_room(view.second if c.second else view.first, view.open_unit), c.element, view.realm.lower())
        here = c.second if _subject(view)[0] == view.second else c.first
        _select(view, "%s/%s" % (view.open_unit, here.key) if here else "", None if here else c)
        if anchor is None:
            return {"FINISHED"}
        at = np.zeros(3, int) if view.second == view.anchor else -_offset(view.open_unit, view.anchor, view.second).move
        _go_to(_place(np.add(anchor, at + (0 if c.second else faces.move))), _extent(c.element))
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
    _redraw()


def _next_rooms(view):
    """The rooms behind the doorways of the room on show, if it is in memory."""
    room = _known(view.open_build, view.open_unit)
    units = {p.dest_unit.lower() for p in room.portals} if room else set()
    return sorted(units - {"", view.open_unit, _library("scene").WARP_GATE}, key=lambda u: (len(u), u)) if units else []


def _pick_in_editor(scene, build, unit):
    """The level editor's unit box gets the room too, if the editor is on the same version of the game and has it."""
    version = EDITOR_VERSIONS.get(build, build)
    if getattr(scene, "rewr_version", None) == version and unit in scene.rewr_units:
        scene.rewr_unit = unit


def _changes(view):
    """(compare.Faces, [compare.Change]) of the two versions on show, or None. For draw(): it must not read a file."""
    return _COMPARED.get((_game_dir(), view.open_unit, view.first, view.second, view.realm.lower()))


def _realm_update(self, context):
    if self.mode == "MAP":
        _start_map()
    if self.mode in ("MAP", "CHARACTER"):       # the realm of the room counts again when it is on show
        return
    try:
        if self.open_unit and self.mode == "COMPARE" and self.compare_view == "OVERLAY":
            _show(context)          # other faces are the same there
            return
        _set_realm(self.realm.lower())
        _set_kinds(self)
        _sky(self)
        if self.open_unit and self.mode == "COMPARE":
            _comparison(self.open_unit, self.first, self.second, self.realm.lower())
    except ViewError as e:
        print("Rewraithed viewer:", e)


def _clock_update(self, context):
    try:
        _set_time_of_day(self)
    except ViewError as e:
        print("Rewraithed viewer:", e)
    _sky(self)
    _redraw()


class RewraithedRow(bpy.types.PropertyGroup):
    """A row of the Elements panel. Its name is the element's label."""
    key: StringProperty()
    kind: StringProperty()
    links: IntProperty()


class RewraithedLine(bpy.types.PropertyGroup):
    """A line of the script on show: its name."""


class RewraithedClip(bpy.types.PropertyGroup):
    """A row of the Animations panel: an animation, or the same one in two versions. Its name is the animation's."""
    number: IntProperty(default=-1)     # -1: this version does not show it
    first: IntProperty(default=-1)      # of two versions: its number in the left one
    length: IntProperty()               # ms
    problem: StringProperty()           # why it cannot be shown
    about: StringProperty()             # the tooltip
    change: StringProperty()            # of two versions: _clip_change()
    missing: StringProperty()           # and what the view without it says


def _row_update(self, context):
    if 0 <= self.row < len(self.items):
        _select(self, "%s/%s" % (self.open_unit, self.items[self.row].key))


def _filter_update(self, context):
    _set_kinds(self)
    _redraw()


class RewraithedView(bpy.types.PropertyGroup):
    build: EnumProperty(name="Build", items=_build_items, description="Whose rooms to look at")
    unit: StringProperty(name="Room", default="city9", search=_unit_names)
    map_search: StringProperty(name="Search", options={"TEXTEDIT_UPDATE"},
                               description="Part of a room's name or of its area's, for example mrlock or Morlock")
    realm: EnumProperty(name="Realm", items=[("MATERIAL", "Material", ""), ("SPECTRAL", "Spectral", "")],
                        update=_realm_update)
    # and show_<kind> for each of KINDS, see below
    show_names: BoolProperty(name="Names", default=True, update=lambda self, c: _redraw(),
                             description="Names in the 3D view")
    show_links: BoolProperty(name="Links", default=True, update=lambda self, c: _redraw(),
                             description="Lines from the selected element to all that it is linked to")
    isolate: BoolProperty(name="Isolate", update=_filter_update,
                          description="Show only the selected element and all that it is linked to")
    search: StringProperty(name="Search", options={"TEXTEDIT_UPDATE"}, description="Part of a name, or a number")
    selected: StringProperty()                      # "<unit>/<key>" of the selected element
    items: CollectionProperty(type=RewraithedRow)
    row: IntProperty(default=-1, update=_row_update, options={"SKIP_SAVE"})
    lines: CollectionProperty(type=RewraithedLine)
    line: IntProperty()
    neighbours: IntProperty(name="Neighbours", default=8, min=1, max=400,
                            description="How many more rooms to join, the nearest first")
    # what is on show (STATE)
    open_unit: StringProperty()
    open_build: StringProperty()                    # Level: the version
    versions: StringProperty()                      # _versions()
    anchor: StringProperty()                        # the build whose places the others are moved to
    joined: IntProperty()                           # Level: how many neighbours
    mode: StringProperty(default="LEVEL")           # or COMPARE, MAP, CHARACTER
    compare_view: StringProperty(default="OVERLAY")     # one of VIEWS
    first: StringProperty()                         # Compare: from this build
    second: StringProperty()                        # to this one
    shown: StringProperty(default="second")         # One at a time: which of the two
    map_unit: StringProperty()                      # Map: the room that was clicked
    map_area: StringProperty()                      # Map: only this area (areas.groups). Empty: all
    character: StringProperty()                     # Characters: which one
    character_build: StringProperty()               # its version. The room keeps its own
    character_first: StringProperty()               # side by side with this one, on the left. Empty: one version
    model: IntProperty()                            # and which of its models
    clip: IntProperty(default=-1)                   # and which of its animations. -1: none
    clip_first: IntProperty(default=-1)             # the same for the left one
    # not a part of STATE: they change how it looks, not what is there
    map_hidden: StringProperty()                    # the rows of the Areas panel that are off, as one text
    above: BoolProperty(name="From Above", update=_above_update,
                        description="Look straight down, with north at the top. Again: the camera of before")
    clock: BoolProperty(name="Time of Day", update=_clock_update,
                        description="Show the room at a time of the day, with its background. The game does this only with -uncut")
    hour: FloatProperty(name="Hour", default=12, min=0, max=24, step=25, precision=2, update=_clock_update,
                        description="Dawn is from 6 to 7, dusk from 18 to 19. Drag it")
    look: EnumProperty(name="Show As", update=lambda self, c: _set_look(self.look), items=[
        ("TEXTURED", "Textured", "As in the game, without its light"),
        ("UNTEXTURED", "Untextured", "The shape alone, in one colour"),
        ("WIREFRAME", "Wireframe", "The edges of all faces")])
    clips: CollectionProperty(type=RewraithedClip)
    clip_row: IntProperty(update=_clip_row_update, options={"SKIP_SAVE"})
    clip_search: StringProperty(name="Search", options={"TEXTEDIT_UPDATE"}, description="Part of a name, or a number")
    only_changed: BoolProperty(name="Only Changed", description="Hide the animations that are the same in both versions")
    speed: FloatProperty(name="Speed", default=1, min=0.1, max=4, soft_max=2, update=_speed_update,
                         description="1 is as fast as in the game")
    laid_speed: FloatProperty(default=1)            # the speed that the frames on show are for
    repeat: BoolProperty(name="Repeat", default=True, description="Begin again after the last key")
    stay: BoolProperty(name="Stay in Place", default=True, update=_stay_update,
                       description="Off: the character goes as far as the animation takes it")
    kept: StringProperty()                          # the scene's frame and preview range from before an animation, see _start_clip
    show_bones: BoolProperty(name="Bones", update=lambda self, c: _redraw(), description="The bones, also behind the body")
    character_search: StringProperty(name="Search", options={"TEXTEDIT_UPDATE"},
                                     description="Part of a name, of the game's own name or of a group")
    character_list: EnumProperty(name="Show", default="PORTRAITS", items=[
        ("LIST", "List", "One row for each character, with the number of its animations", "LONGDISPLAY", 0),
        ("PORTRAITS", "Portraits", "A picture of each character", "IMGDISPLAY", 1)])


for _kind, (_name, *_) in KINDS.items():
    RewraithedView.__annotations__["show_" + _kind] = \
        BoolProperty(name=_name, default=_kind not in OFF, update=_filter_update)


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
    names = [n for n, _ in places]
    if "retail" in names and "uncut" not in names:
        out.append((_label("uncut"), "Start the game once with -uncut", "INFO"))
    return out + [(n, "The viewer cannot read this disc", "ERROR") for n in bad]


# The panels. PANELS makes each one twice: for the sidebar, and for a column of the workspace "Viewer".

class _Room:
    bl_label = "Rewraithed Viewer"

    def draw(self, context):
        layout, view = self.layout, context.scene.rewr_viewer
        if not _in_viewer(context):
            layout.operator("rewr_view.window", icon="WINDOW")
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
        if view.mode == "MAP":
            draw_map(layout, view)
            layout.row().prop(view, "realm", expand=True)
            return
        if view.mode == "CHARACTER":
            layout.box().label(text="%s (%s)" % (_character_label(view), " to ".join(_short(b) for b in _two(view) if b)))
            return
        if not view.open_unit:
            return
        if view.mode == "COMPARE":
            draw_compare(layout, view)
        else:
            rooms = _objects("room")
            box = layout.box().column(align=True)
            box.label(text="%s (%s)" % (view.open_unit, _short(view.open_build)))
            box.label(text="%d room%s, %s faces" % (len(rooms), "s"[:len(rooms) != 1],
                                                  format(sum(o["rewr_count"] for o in rooms), ",")))
        layout.row().prop(view, "realm", expand=True)
        if view.mode == "LEVEL":
            row = layout.row(align=True)
            row.operator("rewr_view.neighbours", text="Load Neighbours")
            row.prop(view, "neighbours", text="")
        kept = _map_rooms()
        if kept:
            layout.operator("rewr_view.close_map", text="Close Map (%d rooms)" % len(kept), icon="X")


def _right(row):
    """The right end of a row."""
    end = row.row()
    end.alignment = "RIGHT"
    return end


def _value_row(box, name, text):
    row = box.split(factor=0.42)
    left = row.row()
    left.enabled = False
    left.label(text=name)
    row.label(text=text)


def draw_compare(layout, view):
    box = layout.box().column(align=True)
    box.label(text="%s: %s to %s" % (view.open_unit, _short(view.first), _short(view.second)))
    found = _changes(view)
    if not found:                       # a file that was saved like this
        o = box.operator("rewr_view.show", text="Compare", icon="FILE_REFRESH")
        o.what, o.value = "mode", "COMPARE"
        return
    faces = found[0]
    _face_rows(box, faces.same, int(faces.first.sum()), int(faces.second.sum()))
    if not faces.same:
        box.label(text="No face is the same", icon="ERROR")
    elif faces.move.any():
        box.label(text="Room moved by %d, %d, %d" % tuple(faces.move))


def _face_rows(box, same, removed, new):
    for label, count, icon in (("Same faces", same, "STRIP_COLOR_09"), ("Removed", removed, "STRIP_COLOR_01"),
                               ("New", new, "STRIP_COLOR_04")):
        _count_row(box, label, count, icon)


def _count_row(box, label, count, icon):
    row = box.row()
    row.label(text=label, icon=icon)
    _right(row).label(text=format(count, ","))


def draw_changes(layout, view):
    found = _changes(view)
    for kind, (label, icon) in CHANGES.items():
        mine = [(i, c) for i, c in enumerate(found[1]) if c.kind == kind and getattr(view, "show_" + c.element.kind)]
        header, body = layout.panel("rewr_view_" + kind, default_closed=False)
        header.label(text="%s (%d)" % (label, len(mine)), icon=icon)
        if not body:
            continue
        col = body.column(align=True)
        for i, c in mine:
            row = col.row(align=True)
            row.alignment = "LEFT"
            row.operator("rewr_view.go", text=c.element.label, icon_value=_dot(c.element.kind), emboss=False).index = i
            for text in c.what:
                line = col.row()
                line.enabled = False
                line.label(text=text, icon="BLANK1")
    hidden = sum(not getattr(view, "show_" + c.element.kind) for c in found[1])
    if hidden:
        layout.label(text="%d more of overlays that are off" % hidden, icon="HIDE_ON")


# What the panels show. Each one is a function with a layout, so any panel can have it.

_DOTS = {}          # the coloured dots of the kinds, Blender's previews


def _dot(kind):
    if "all" not in _DOTS:
        dots = _DOTS["all"] = bpy.utils.previews.new()
        y, x = np.mgrid[:16, :16]
        inside = (x - 7.5) ** 2 + (y - 7.5) ** 2 < 30
        for k, (_, rgb, _) in KINDS.items():
            dot = dots.new(k)
            dot.icon_size = 16, 16
            dot.icon_pixels_float = np.where(inside[..., None], (*rgb, 1.0), 0.0).ravel().tolist()
    return _DOTS["all"][kind].icon_id


def _counts(view):
    """{kind: how many are in the rooms on show}, of the rooms in memory. Without walls of no use."""
    out = dict.fromkeys(KINDS, 0)
    rooms = {_about(o) for o in _objects("room")} or {_subject(view)}
    for room in filter(None, (_known(*r) for r in rooms)):
        for e in room.elements:
            out[e.kind] += not e.weak
    return out


def draw_overlays(layout, view):
    counts = _counts(view)
    col = layout.column(align=True)
    for kind, (label, *_) in KINDS.items():
        row = col.row(align=True)
        row.enabled = counts[kind] > 0
        row.active = _in_realm(view, kind)          # paler, but the eye can be set
        on = getattr(view, "show_" + kind)
        row.prop(view, "show_" + kind, text="", icon="HIDE_OFF" if on else "HIDE_ON", emboss=False)
        row.label(text=label, icon_value=_dot(kind))
        _right(row).label(text=str(counts[kind]) if counts[kind] else "-")
    row = layout.row(align=True)
    row.prop(view, "show_names", toggle=True)
    row.prop(view, "show_links", toggle=True)


def draw_elements(layout, view, rows=7):
    layout.prop(view, "search", text="", icon="VIEWZOOM", placeholder="Search name or number")
    layout.template_list("REWR_VIEW_UL_elements", "", view, "items", view, "row", rows=rows)


def _value_lines(value):
    """A value of Element.props as text, one line for each part of it."""
    if isinstance(value, tuple) and (not value or isinstance(value[0], str)):
        return list(value) or ["none"]
    return [" ".join(map(str, value)) if isinstance(value, tuple) else str(value)]


def draw_inspector(layout, view):
    room, e = _picked(view)
    if not e:
        layout.label(text="Click a name in the view or in the list")
        return
    head = layout.row()
    head.scale_y = 1.3
    head.label(text=e.label, icon_value=_dot(e.kind))
    layout.label(text=KINDS[e.kind][0] + (" of " + room.unit if room.unit != view.open_unit else ""))
    box = layout.box().column(align=True)
    values = dict(e.props)
    if e.place:
        values["Place"] = e.place_in(view.realm.lower())
    if e.offset is not None:
        values["File offset"] = hex(e.offset)
    for name, value in values.items():
        for i, text in enumerate(_value_lines(value)):
            _value_row(box, "" if i else name, text)
    row = layout.row(align=True)
    o = row.operator("rewr_view.select", text="Go to", icon="VIEWZOOM")
    o.target, o.go = view.selected, True
    row.prop(view, "isolate", toggle=True, icon="HIDE_OFF")
    if e.kind == "object":
        if e.name.lower() in _known_cast(room.build):
            o = layout.operator("rewr_view.character", text="Show Character", icon="ARMATURE_DATA")
            o.name, o.build = e.name.lower(), room.build
        else:
            _ask()


def _far_name(target):
    """What a thing of another room is called: only its number is known here."""
    unit, _, key = target.partition("/")
    kind, _, number = key.partition(":")
    if not key:
        return "Room " + unit
    what = "%s %s" % ({"portal": "Doorway", "group": "Moving group"}.get(kind, kind.capitalize()), number)
    if kind == "trigger" and number.lstrip("-").isdigit():
        what = _library("scripts").MOMENTS.get(int(number), what)
    return "%s in %s" % (what, unit)


def draw_links(layout, view):
    room, e = _picked(view)
    if not e:
        return
    here = {x.key: x for x in room.elements}
    col = layout.column(align=True)
    for key in e.links:
        far = "/" in key
        text = _far_name(key) if far else here[key].label
        kind = key.split("/")[-1].split(":")[0] if far else here[key].kind
        o = col.operator("rewr_view.select", text=text, icon_value=_dot(kind if kind in KINDS else "portal"))
        o.target, o.go = key if far else "%s/%s" % (room.unit, key), True
    if not e.links:
        col.label(text="Nothing")


def draw_script(layout, view, rows=14):
    room, e = _picked(view)
    event = _script_event(room, e)
    if not event:
        layout.label(text="No script uses it" if e else "Pick an event, or what it uses")
        return
    if event is not e:
        layout.label(text="%s uses it" % event.label, icon_value=_dot("event"))
    rows = min(rows, max(len(view.lines), 3))
    layout.template_list("REWR_VIEW_UL_script", "", view, "lines", view, "line", rows=rows)


_SWATCHES = {}      # colour -> its square, Blender's previews


def _swatch(rgb):
    """The icon of a colour, red, green and blue as bytes."""
    if "all" not in _SWATCHES:
        _SWATCHES["all"] = bpy.utils.previews.new()
    icons, name = _SWATCHES["all"], "%02x%02x%02x" % rgb
    if name not in icons:
        icon = icons.new(name)
        icon.image_size = 16, 16
        icon.image_pixels_float = [*(c / 255 for c in rgb), 1.0] * 256
    return icons[name].icon_id


def _from_where(x, y, z):
    """A direction as text. North is up when the camera looks from above."""
    if not (x or y or z):
        return "nowhere"
    up = round(math.degrees(math.atan2(z, math.hypot(x, y))))
    if abs(up) > 80:
        return "above" if up > 0 else "below"
    sides = "east", "north-east", "north", "north-west", "west", "south-west", "south", "south-east"
    side = sides[round(math.atan2(y, x) / (math.tau / 8)) % 8]
    return side + (", %d\u00b0 %s" % (abs(up), "up" if up > 0 else "down") if up else "")


def _lamp_rows(col, lamps):
    for x, y, z, *colour in lamps:
        rgb = tuple(max(0, min(c >> 4, 255)) for c in colour)       # as the level editor shows them: 4096 is full
        row = col.row()
        row.active = any(rgb)
        row.label(text="From %s" % _from_where(x, y, z) if any(rgb) else "Off", icon_value=_swatch(rgb))
        _right(row).label(text="%d %d %d" % rgb)


def _reached(room, realm):
    """{number of a group: the names of the objects that ask for it}"""
    out, i = {}, ("material", "spectral").index(realm)
    for it, numbers in zip(room.level.terrain.intros, room.settings.objects):
        if it.name.lower() not in ("marker", "campath"):
            out.setdefault(numbers[i], []).append("%s #%d" % (it.name, it.intronum))
    return out


def draw_music(layout, view, room):
    s, settings = _library("daylight").roomsettings, room.settings
    box = layout.box().column(align=True)
    name = s.THEMES.get(settings.theme.lower())
    box.label(text="%s (%s)" % (name, settings.theme) if name else settings.theme or "No music of its own", icon="PLAY_SOUND")
    _value_row(box, "Mood", s.mood(settings.flags) or "Calm")
    known = [(bit, text) for bit, text in s.NAMES if settings.flags & bit]
    rest = settings.flags & ~sum(bit for bit, _ in s.NAMES) & ~sum(bit for _, bit in s.MOODS)
    texts = [text for _, text in known] + [hex(1 << i) for i in range(32) if rest >> i & 1]
    for i, text in enumerate(texts or ["None"]):
        _value_row(box, "" if i else "Flags", text)
    mine = [e for e in room.elements if e.kind == "event" and "SETMUSICMODIFIER" in e.script]
    if mine and view.mode == "LEVEL":
        box.label(text="Events that change it")
        for e in mine:
            o = box.operator("rewr_view.select", text=e.label, icon_value=_dot("event"))
            o.target, o.go = "%s/%s" % (room.unit, e.key), True


def draw_clock(layout, view, room):
    daylight = _library("daylight")
    box = layout.box().column(align=True)
    row = box.row()
    row.prop(view, "clock")
    minute = _minute(view) % daylight.DAY_MINUTES
    if view.clock:
        _right(row).label(text="%d:%02d, %s" % (*divmod(minute, 60), daylight.PHASES[daylight.phase(minute)].lower()))
    row = box.row()
    row.active = view.clock
    row.prop(view, "hour", slider=True)
    if not daylight.follows(room):
        box.label(text="Only its sunbeams follow the clock" if room.beams.any() else "This room does not follow the clock", icon="INFO")
    elif view.realm == "SPECTRAL":
        box.label(text="Only the material realm follows the clock", icon="INFO")
    else:
        box.label(text="In the game only with -uncut", icon="INFO")


def draw_lights(layout, view, room):
    s, settings, realm = _library("daylight").roomsettings, room.settings, view.realm.lower()
    box = layout.box().column(align=True)
    box.label(text="Lights, %s realm" % realm, icon="LIGHT_SUN")
    lamps, group = s.light_of(settings, realm)
    box.label(text="Raziel" if group is None else "Raziel: the light of group 0" if lamps else "Raziel: the game's own light")
    _lamp_rows(box, lamps or ())
    users, own = _reached(room, realm), range(len(settings.groups[realm]))
    for n in sorted({*own, *users}):
        names = users.get(n, [])
        lamps, _ = s.light_of(settings, realm, (n, n))
        box.separator()
        box.label(text="Group %d: %s%s" % (n, names[0] if len(names) == 1 else "%d objects" % len(names),
                                           ", as in the material realm" if lamps and n not in own else ""))
        if n in own:
            _lamp_rows(box, lamps)


class REWR_VIEW_UL_elements(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index=0):
        row = layout.row(align=True)
        row.label(text=item.name, icon_value=_dot(item.kind))
        if item.links:
            right = _right(row)
            right.enabled = False
            right.label(text="%d link%s" % (item.links, "s"[:item.links != 1]))

    def filter_items(self, context, data, property):
        text = data.search.strip().lower()

        def fits(row):
            return getattr(data, "show_" + row.kind) and text in row.name.lower() + " " + row.key.split(":")[1]
        return [self.bitflag_filter_item if fits(row) else 0 for row in data.items], []


class REWR_VIEW_UL_script(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index=0):
        inside = item.name.startswith("    ")
        layout.label(text=item.name if inside else item.name.capitalize())

    def draw_filter(self, context, layout):
        pass


class REWR_VIEW_UL_clips(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index=0):
        row = layout.row(align=True)
        row.enabled = not item.problem
        number, end = row.row(), row.row()
        number.ui_units_x = 1.6
        number.enabled = False
        number.label(text=_clip_number(item))
        mark = "ERROR" if item.problem else CHANGES[item.change][1] if item.change in CHANGES else "NONE"
        o = end.operator("rewr_view.clip", text=item.name, depress=_is_on_show(data, item), icon=mark)
        o.number, o.first, o.row = item.number, item.first, index
        length = row.row()
        length.ui_units_x, length.alignment, length.enabled = 2.2, "RIGHT", False
        length.label(text="%.1f s" % (item.length / 1000) if item.length else "")

    def draw_filter(self, context, layout):
        pass

    def filter_items(self, context, data, property):
        text = data.clip_search.strip().lower()

        def fits(row):
            if data.only_changed and row.change == "same":
                return False
            names = [row.name] + [line.partition(". ")[0] for line in row.about.split("\n")]
            return not text or text == _clip_number(row) or text in " ".join(names).lower()
        return [self.bitflag_filter_item if fits(row) else 0 for row in getattr(data, property)], []


class _Open:
    """A panel about the room on show."""

    @classmethod
    def poll(cls, context):
        view = context.scene.rewr_viewer
        return bool(view.mode in ("LEVEL", "COMPARE") and view.open_unit and _known(*_subject(view)))


class _Marks(_Open):
    """A panel about the elements. The overlay of two versions shows none."""

    @classmethod
    def poll(cls, context):
        view = context.scene.rewr_viewer
        return super().poll(context) and (view.mode == "LEVEL" or view.compare_view != "OVERLAY")


class _Overlays(_Open):
    bl_label = "Overlays"

    def draw(self, context):
        draw_overlays(self.layout, context.scene.rewr_viewer)


class _MusicAndLight(_Open):
    bl_label = "Music and Light"

    def draw(self, context):
        layout, view = self.layout, context.scene.rewr_viewer
        room = _known(*_subject(view))
        draw_music(layout, view, room)
        draw_clock(layout, view, room)
        draw_lights(layout, view, room)
        layout.operator("rewr_view.edit", icon="GREASEPENCIL")


class _Changes:
    bl_label = "What changed"

    @classmethod
    def poll(cls, context):
        view = context.scene.rewr_viewer
        return view.mode == "COMPARE" and bool(_changes(view))

    def draw(self, context):
        draw_changes(self.layout, context.scene.rewr_viewer)


class _Elements(_Marks):
    bl_label = "Elements"

    def draw(self, context):
        draw_elements(self.layout, context.scene.rewr_viewer, 14 if _in_viewer(context) else 7)


class _Inspector(_Marks):
    bl_label = "Inspector"

    def draw(self, context):
        draw_inspector(self.layout, context.scene.rewr_viewer)


class _Links(_Marks):
    bl_label = "Linked to"

    @classmethod
    def poll(cls, context):
        return super().poll(context) and _picked(context.scene.rewr_viewer)[1] is not None

    def draw(self, context):
        draw_links(self.layout, context.scene.rewr_viewer)


class _Script(_Marks):
    bl_label = "Script"

    def draw(self, context):
        draw_script(self.layout, context.scene.rewr_viewer)


class _Areas(_OnMap):
    bl_label = "Areas"

    def draw(self, context):
        draw_areas(self.layout, context.scene.rewr_viewer)


class _Apart(_OnMap):
    bl_label = "Not joined to the map"

    @classmethod
    def poll(cls, context):
        return super().poll(context) and len(_world(context.scene.rewr_viewer).world.parts) > 1

    def draw(self, context):
        draw_parts(self.layout, context.scene.rewr_viewer)


class _MapRoom(_OnMap):
    bl_label = "Room on the map"

    def draw(self, context):
        draw_map_room(self.layout, context.scene.rewr_viewer)


class _Behind(_OnMap):
    bl_label = "Behind its doorways"

    @classmethod
    def poll(cls, context):
        return super().poll(context) and bool(context.scene.rewr_viewer.map_unit)

    def draw(self, context):
        draw_behind(self.layout, context.scene.rewr_viewer)


class _Maps:
    """Every room of a version of the game, by area. A click opens it."""
    bl_label = "Maps"

    def draw(self, context):
        if not _game_dir():
            self.layout.label(text="Set the Rewraithed Folder in the preferences", icon="ERROR")
            return
        if not _in_viewer(context):         # there it is in the panel above
            self.layout.prop(context.scene.rewr_viewer, "build", text="")
        draw_maps(self.layout, context.scene.rewr_viewer)


class _Characters:
    """Every character of a version of the game. A click shows it."""
    bl_label = "Characters"

    def draw(self, context):
        if not _game_dir():
            self.layout.label(text="Set the Rewraithed Folder in the preferences", icon="ERROR")
            return
        if not _in_viewer(context):         # there it is in the panel above
            self.layout.prop(context.scene.rewr_viewer, "build", text="")
        wide = context.region.width / context.preferences.system.ui_scale if context.region else 0
        draw_characters(self.layout, context.scene.rewr_viewer, max(int(wide / 90), 2))


class _CharacterList(_Characters):
    """In the column it is there when it is needed. From a room, the bar leads to it."""
    bl_label = "Characters"

    @classmethod
    def poll(cls, context):
        view = context.scene.rewr_viewer
        return view.mode == "CHARACTER" or view.mode == "LEVEL" and not view.open_unit


class _OnCharacter:
    @classmethod
    def poll(cls, context):
        view = context.scene.rewr_viewer
        return view.mode == "CHARACTER" and _who(view) is not None


class _ShowAs(_OnCharacter):
    bl_label = "Show as"

    def draw(self, context):
        draw_looks(self.layout, context.scene.rewr_viewer)


class _CharacterChanges(_OnCharacter):
    bl_label = "What changed"

    @classmethod
    def poll(cls, context):
        view = context.scene.rewr_viewer
        return super().poll(context) and bool(view.character_first and _character_changes(view))

    def draw(self, context):
        draw_character_changes(self.layout, context.scene.rewr_viewer)


class _Animations(_OnCharacter):
    bl_label = "Animations"

    def draw(self, context):
        draw_animations(self.layout, context.scene.rewr_viewer, 20 if _in_viewer(context) else 10)


class _Character(_OnCharacter):
    bl_label = "Character"

    def draw(self, context):
        draw_character(self.layout, context.scene.rewr_viewer)


class _CharacterRooms(_OnCharacter):
    bl_label = "Its rooms"

    def draw(self, context):
        draw_character_rooms(self.layout, context.scene.rewr_viewer)


class _Column:
    @classmethod
    def poll(cls, context):
        above = getattr(super(), "poll", None)
        return _in_viewer(context) and (above is None or above(context))


def _panels(prefix, bases, bodies, **more):
    return [type("REWR_VIEW_PT_" + prefix + body.__name__.strip("_").lower(), (*bases, body, bpy.types.Panel),
                 {**more, "__doc__": body.__doc__}) for body in bodies]


def _sidebar(tab, *bodies):
    return _panels("", (), bodies, bl_space_type="VIEW_3D", bl_region_type="UI", bl_category=tab)


def _column(side, *bodies, **more):
    return _panels(side + "_", (_Column,), bodies, bl_space_type="PROPERTIES", bl_region_type="WINDOW",
                   bl_context=COLUMNS[side == "right"], **more)


# from top to bottom
PANELS = (*_sidebar("Viewer", _Room, _Areas, _Apart, _MapRoom, _Behind,
                    _Overlays, _MusicAndLight, _Changes, _Elements, _Inspector, _Links, _Script),
          *_sidebar("Maps", _Maps),
          *_sidebar("Characters", _Characters, _ShowAs, _CharacterChanges, _Animations, _Character, _CharacterRooms),
          *_column("left", _Room, _CharacterList),
          *_column("left", _Maps, bl_options={"DEFAULT_CLOSED"}),
          *_column("left", _Areas, _Apart, _Overlays, _Elements),
          *_column("right", _MapRoom, _Behind, _Changes, _Inspector, _Links, _MusicAndLight, _CharacterChanges, _Animations, _Character, _ShowAs,
                   _CharacterRooms))


def draw_map(layout, view):
    """What is on the map, and how far it is."""
    done, total = _MAP.get("done", 0), _MAP.get("total", 0)
    box = layout.box().column(align=True)
    box.label(text="%s (%s)" % (view.map_area or "Whole map", _short(view.open_build)))
    if _MAP.get("work"):
        box.progress(factor=done / total if total else 0, text="%s: %d of %d" % (_MAP["text"], done, total))
        box.operator("rewr_view.stop", text="Stop (Esc)", icon="X")
    elif _MAP.get("problem"):
        box.label(text=_MAP["problem"], icon="ERROR")
    else:
        counts = [n for o in _objects("map") for n in o["rewr_counts"]]
        box.label(text="%d rooms, %s faces" % (len(counts), format(sum(counts), ",")))
        if done < total:
            box.operator("rewr_view.load_rest", icon="FILE_REFRESH")
    if _MAP.get("note"):
        box.label(text=_MAP["note"], icon="INFO")
    for problem in _MAP.get("lost", ())[:5]:
        box.label(text=problem, icon="ERROR")
    if view.map_area:
        layout.operator("rewr_view.map", icon="WORLD")


def draw_areas(layout, view):
    world, hidden = _world(view), view.map_hidden.split(";")
    if view.map_area:
        layout.label(text="Only %s is here" % view.map_area)
        return
    row = layout.row(align=True)
    for what, text, icon in (("ALL", "Show All", "HIDE_OFF"), ("NONE", "Hide All", "HIDE_ON")):
        row.operator("rewr_view.area", text=text, icon=icon).what = what
    counts = {}
    for name in world.row.values():
        counts[name] = counts.get(name, 0) + 1
    col = layout.column(align=True)
    for name in world.rows:
        row = col.row(align=True)
        eye = "HIDE_ON" if name in hidden else "HIDE_OFF"
        row.operator("rewr_view.area", text="", icon=eye, emboss=False).area = name
        left = row.row()
        left.alignment = "LEFT"
        o = left.operator("rewr_view.area", text=name, emboss=False)
        o.area, o.what = name, "LOOK"
        _right(row).label(text=str(counts[name]))


def draw_parts(layout, view):
    """The rooms that no doorway joins to the map: they stand on its right."""
    world = _world(view)
    grid = layout.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
    for part in world.world.parts[1:]:
        text = part[0] if len(part) == 1 else "%s + %d" % (part[0], len(part) - 1)
        grid.operator("rewr_view.map_room", text=text).unit = part[0]


def draw_map_room(layout, view):
    world, unit = _world(view), view.map_unit
    if unit not in world.area:
        layout.label(text="Click a room on the map")
        return
    head = layout.row()
    head.scale_y = 1.3
    head.label(text=unit, icon="HOME")
    o, number = _map_rooms().get(unit, (None, 0))
    box = layout.box().column(align=True)
    for name, value in (("Area", world.area[unit]), ("Doorways", len(world.world.rooms[unit].portals)),
                        ("Faces", format(o["rewr_counts"][number], ",") if o else "not loaded"),
                        ("Moved by", " ".join(str(int(c)) for c in world.world.places[unit]))):
        _value_row(box, name, str(value))
    row = layout.row(align=True)
    row.operator("rewr_view.map_room", text="Go to", icon="VIEWZOOM").unit = unit
    o = row.operator("rewr_view.open", text="Open", icon="HOME")
    o.unit, o.build = unit, view.open_build


def draw_behind(layout, view):
    """The rooms behind the doorways of the one that was clicked, and which doorways do not meet."""
    world, unit = _world(view), view.map_unit
    if unit not in world.area:
        return
    col = layout.column(align=True)
    for to in world.world.next_to(unit):
        col.operator("rewr_view.map_room", text=to, icon_value=_dot("portal")).unit = to
    for g in world.world.gaps:
        if unit in (g.first[0], g.second[0]):
            to = g.second[0] if g.first[0] == unit else g.first[0]
            col.label(text="The doorways to %s do not meet:" % to, icon="ERROR")
            col.label(text="%s units apart" % format(int(np.linalg.norm(g.move)), ","), icon="BLANK1")


def draw_maps(layout, view):
    layout.operator("rewr_view.map", icon="WORLD", depress=view.mode == "MAP" and not view.map_area)
    layout.prop(view, "map_search", text="", icon="VIEWZOOM", placeholder="Search: mrlock, Morlock, city9")
    try:
        groups, problem = _maps(view)
        near = _next_rooms(view)
    except ViewError as e:
        groups, near, problem = [], [], str(e)
    if near:
        layout.label(text="Next to %s" % view.open_unit, icon_value=_dot("portal"))
        _room_buttons(layout, view, near)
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
            _right(header).label(text=str(count))
        if body:
            on = view.mode == "MAP" and view.map_area == name
            body.operator("rewr_view.map", text="Show Area", icon="WORLD", depress=on).area = name
            rows = [units for _, units in codes]
            for units in [sum(rows, [])] if name == _library("areas").OTHER else rows:
                _room_buttons(body, view, units)


def _room_buttons(layout, view, units, build=""):
    grid = layout.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
    for unit in units:
        o = grid.operator("rewr_view.open", text=unit, depress=unit == view.open_unit)
        o.unit, o.build = unit, build


def draw_characters(layout, view, columns=3):
    _ask("all")
    row = layout.row(align=True)
    row.prop(view, "character_search", text="", icon="VIEWZOOM", placeholder="Search name")
    row.prop(view, "character_list", expand=True, icon_only=True)
    cast, problem = _CASTS.get((_game_dir(), view.build), ({}, "Reading the characters..."))
    try:
        groups = _library("characters").groups(cast.values(), view.character_search)
    except ViewError as e:
        groups, problem = [], str(e)
    if problem or not groups:
        layout.label(text=problem or "No character has this name", icon="INFO")
    for name, mine in groups:
        if view.character_search.strip():       # what a person looks for is not behind another click
            layout.label(text=name)
            body = layout
        else:
            header, body = layout.panel("rewr_characters_" + name, default_closed=False)
            header.label(text=name)
            _right(header).label(text=str(len(mine)))
        if body and view.character_list == "PORTRAITS":
            grid = body.grid_flow(row_major=True, columns=columns, even_columns=True, align=True)
            for who in mine:
                cell = grid.column(align=True)
                cell.box().template_icon(_face(who), scale=3.6)
                _character_button(cell, view, who, view.build)
            for _ in range(len(mine), columns):         # else one alone is as wide as the panel
                grid.column()
        elif body:
            col = body.column(align=True)
            for who in mine:
                row = col.row(align=True)
                row.label(text="", icon_value=_face(who))
                _character_button(row, view, who, view.build)
                count = row.row()
                count.alignment, count.ui_units_x = "RIGHT", 1.8
                count.label(text=str(who.clips))
    if not problem:
        draw_other_characters(layout, view, cast)


def _character_button(layout, view, who, build):
    on = (view.mode, view.character, view.character_build) == ("CHARACTER", who.name, build)
    o = layout.operator("rewr_view.character", text=who.label, depress=on)
    o.name, o.build = who.name, build


def draw_other_characters(layout, view, cast):
    """Those that this version does not have, with the versions that do. The last one of them opens."""
    known = [(b, _CASTS.get((_game_dir(), b))) for b, *_ in _build_items(view, None)]
    others = {}
    for build, found in known:
        for who in found[0].values() if found else ():
            if who.name not in cast:
                others.setdefault(who.name, []).insert(0, (build, who))
    header, body = layout.panel("rewr_characters_others", default_closed=False)
    header.label(text="Only in other versions")
    if not body:
        return
    col = body.column(align=True)
    for mine in sorted(others.values(), key=lambda m: m[0][1].label.lower()):
        row = col.split(factor=0.42, align=True)
        _character_button(row, view, mine[0][1], mine[0][0])
        names = row.row()
        names.enabled = False
        names.label(text=", ".join(_short(b) for b, _ in mine))
    if any(found is None for _, found in known):
        col.label(text="Reading the other versions...", icon="INFO")
    elif not others:
        col.label(text="None")


def draw_looks(layout, view):
    row = layout.row(align=True)
    row.prop(view, "look", expand=True)
    layout.prop(view, "show_bones", toggle=True, icon="BONE_DATA")


def draw_animations(layout, view, rows=10):
    if len(view.clips) < 2:
        layout.label(text="It has no animations", icon="INFO")
        return
    row = layout.row(align=True)
    row.scale_y = 1.3
    for to, icon in (("FIRST", "REW"), ("BACK", "PREV_KEYFRAME"), ("", ""), ("NEXT", "NEXT_KEYFRAME"), ("LAST", "FF")):
        if to:
            row.operator("rewr_view.key", text="", icon=icon).to = to
        else:
            on = _playing()
            row.operator("rewr_view.play", text="Pause" if on else "Play", icon="PAUSE" if on else "PLAY", depress=on)
    row = layout.row(align=True)
    row.prop(view, "speed", slider=True)
    row.prop(view, "repeat", toggle=True)
    row.prop(view, "stay", toggle=True)
    row = layout.row(align=True)
    row.prop(view, "clip_search", text="", icon="VIEWZOOM", placeholder="Search animation")
    if view.character_first:
        row.prop(view, "only_changed", toggle=True)
    layout.template_list("REWR_VIEW_UL_clips", "", view, "clips", view, "clip_row", rows=min(rows, len(view.clips)))


def draw_character_changes(layout, view):
    faces, pairs = _character_changes(view)
    changes = [_clip_change(*pair) for pair in pairs]
    count = {kind: changes.count(kind) for kind in ("same", *CHANGES, "")}
    if not faces.any and count["same"] == len(pairs):
        box, same = layout.box().column(align=True), _who(view).digest == _who(view, view.character_first).digest
        box.label(text="The model and its animations are the same", icon="CHECKMARK")
        box.label(text="Both versions have the same files" if same else "The files differ in what is not shown here", icon="BLANK1")
    box = layout.box().column(align=True)
    _face_rows(box, faces.same, faces.removed, faces.new)
    if faces.same:
        _count_row(box, "Same place, another texture", faces.painted, "TEXTURE")
    bones = _both(faces.bones) + (", %d at another place" % faces.moved if faces.moved else "")
    row = box.row()
    row.label(text="Bones", icon="BONE_DATA")
    _right(row).label(text=bones)
    box = layout.box().column(align=True)
    _count_row(box, "Same animations", count["same"], "BLANK1")
    for kind, text in (("changed", "Changed"), ("removed", "Only in " + _short(view.character_first)),
                       ("added", "Only in " + _short(view.character_build))):
        _count_row(box, text, count[kind], CHANGES[kind][1])
    if count[""]:
        _count_row(box, "Damaged in both", count[""], "ERROR")


def _both(values):
    """A value of two versions: "21 to 24", or "24" if it is the same."""
    return " to ".join(dict.fromkeys(map(str, values)))


def draw_character(layout, view):
    who, cast = _who(view), [(b, c) for b in _two(view) for c in [_who(view, b)] if b and c]
    head = layout.row()
    head.scale_y = 1.3
    head.label(text=who.label + (" (%s)" % who.name if who.name != who.label.lower() else ""), icon_value=_face(who))
    models = min(c.models for _, c in cast)
    if models > 1:
        row = layout.row(align=True)
        for i in range(models):
            b = row.operator("rewr_view.character", text="Model %d" % (i + 1), depress=view.model == i)
            b.name, b.build, b.model = who.name, view.character_build, i
    found = [m for m in (_known_model(view, b) for b, _ in cast) if m]
    box = layout.box().column(align=True)
    for name, values in (("Version", [_short(b) if len(cast) > 1 else _label(b) for b, _ in cast]),
                         ("Faces", [len(m.faces) for m in found] or "-"),
                         ("Bones", [len(m.parents) for m in found] or [c.bones for _, c in cast]),
                         ("Animations", [_count_clips(b, c, len(cast) > 1) for b, c in cast])):
        _value_row(box, name, _both(values))
    for problem in dict.fromkeys(p for m in found for p in m.problems):
        box.label(text=problem, icon="ERROR")


def _count_clips(build, who, short):
    named = sum(bool(c.names) for c in _CLIPS.get((_game_dir(), build, who.name), ()))
    return "%d, %d of them with a name" % (who.clips, named) if named and not short else who.clips


def draw_character_rooms(layout, view):
    rooms = _who(view).rooms
    if not rooms:
        layout.label(text="No room names it: the game always has it")
        return
    layout.label(text="In %d room%s" % (len(rooms), "s"[:len(rooms) != 1]))
    _room_buttons(layout, view, rooms[:FIRST_ROOMS], view.character_build)
    if len(rooms) > FIRST_ROOMS:
        header, body = layout.panel("rewr_character_rooms", default_closed=True)
        header.label(text="%d more" % (len(rooms) - FIRST_ROOMS))
        if body:
            _room_buttons(body, view, rooms[FIRST_ROOMS:], view.character_build)


def _button(layout, what, value, text, on):
    o = layout.operator("rewr_view.show", text=text, depress=on)
    o.what, o.value = what, value


class REWR_VIEW_MT_first(bpy.types.Menu):
    bl_label = "From"
    what = "first"

    def draw(self, context):
        view = context.scene.rewr_viewer
        now = _two(view)[self.what == "second"]
        for v in _versions_on_show(view).split():
            name = v.strip("-=")
            row = self.layout.row()
            row.enabled = not v.startswith("-")
            o = row.operator("rewr_view.show", text=_short(name) + " =" * v.endswith("="),
                             icon="CHECKMARK" if name == now else "BLANK1")
            o.what, o.value = self.what, name


class REWR_VIEW_MT_second(bpy.types.Menu):
    bl_label = "To"
    what = "second"
    draw = REWR_VIEW_MT_first.draw


def _bar(self, context):
    """In the bar above the 3D view, when a room is open."""
    view = context.scene.rewr_viewer
    if not view.open_unit and view.mode not in ("MAP", "CHARACTER") or _side(context.area) == "second":
        return
    layout = self.layout
    row = layout.row(align=True)
    two = view.mode == "CHARACTER" and bool(view.character_first)
    for mode, text in (("LEVEL", "Level"), ("COMPARE", "Compare"), ("MAP", "Map")):
        _button(row, "mode", mode, text, view.mode == mode or two and mode == "COMPARE")
    row.operator("rewr_view.character", depress=view.mode == "CHARACTER" and not two)
    if view.mode == "CHARACTER":
        _character_bar(layout, view)
    elif view.mode != "COMPARE":
        row = layout.row(align=True)
        for v in _versions_on_show(view).split():
            name, one = v.strip("-="), row.row(align=True)
            one.enabled = not v.startswith("-")
            _button(one, "open_build", name, _short(name) + " =" * v.endswith("="), view.open_build == name)
    else:
        _from_and_to(layout, view)
        row = layout.row(align=True)
        for value, text in VIEWS.items():
            _button(row, "compare_view", value, text, view.compare_view == value)
        if view.compare_view == "TOGGLE":
            row = layout.row(align=True)
            for side in ("first", "second"):
                _button(row, "shown", side, _short(getattr(view, side)), view.shown == side)
    if view.mode != "CHARACTER":
        layout.row(align=True).prop(view, "realm", expand=True)
    row = layout.row(align=True)
    row.prop(view, "above", toggle=True)
    row.operator("rewr_view.picture", text="", icon="IMAGE_DATA")


def _from_and_to(layout, view):
    row = layout.row(align=True)
    for name, text, build in zip(("first", "second"), ("From: ", "To: "), _two(view)):
        row.menu("REWR_VIEW_MT_" + name, text=text + _short(build), icon="DOWNARROW_HLT")


def _character_bar(layout, view):
    """The versions that have the character, and its looks. A version whose list is not read yet is off until then."""
    _ask("all")
    if view.character_first:
        _from_and_to(layout, view)
    row = layout.row(align=True)
    for build, who, same in _character_versions(view) if not view.character_first else ():
        one = row.row(align=True)
        one.enabled = who is not None
        o = one.operator("rewr_view.character", text=_short(build) + " =" * same, depress=view.character_build == build)
        o.name, o.build = view.character, build
    layout.row(align=True).prop(view, "look", expand=True)
    layout.prop(view, "show_bones", toggle=True, icon="BONE_DATA")


CLASSES = (RewraithedRow, RewraithedLine, RewraithedClip, RewraithedView, RewraithedViewPreferences,
           REWR_VIEW_OT_window, REWR_VIEW_OT_open,
           REWR_VIEW_OT_neighbours, REWR_VIEW_OT_reload, REWR_VIEW_OT_show, REWR_VIEW_OT_step, REWR_VIEW_OT_character,
           REWR_VIEW_OT_clip, REWR_VIEW_OT_play, REWR_VIEW_OT_key, REWR_VIEW_OT_select,
           REWR_VIEW_OT_pick, REWR_VIEW_OT_go, REWR_VIEW_OT_map, REWR_VIEW_OT_stop, REWR_VIEW_OT_load_rest,
           REWR_VIEW_OT_close_map, REWR_VIEW_OT_area, REWR_VIEW_OT_map_room, REWR_VIEW_OT_picture, REWR_VIEW_OT_edit, REWR_VIEW_MT_first,
           REWR_VIEW_MT_second, REWR_VIEW_UL_elements, REWR_VIEW_UL_script, REWR_VIEW_UL_clips, *PANELS)
HANDLERS = (("undo_post", _after_undo), ("redo_post", _after_undo), ("load_post", _after_load),
            ("frame_change_pre", _on_frame), ("animation_playback_pre", _on_play), ("animation_playback_post", _on_play))
_ADDED = {}         # what else Blender has from this add-on: its keys and its drawing in the 3D view


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.rewr_viewer = PointerProperty(type=RewraithedView)
    bpy.types.VIEW3D_HT_tool_header.prepend(_bar)
    for name, f in HANDLERS:
        getattr(bpy.app.handlers, name).append(f)
    _ADDED["draw"] = [bpy.types.SpaceView3D.draw_handler_add(f, (), "WINDOW", when)
                      for f, when in ((_draw_marks, "POST_VIEW"), (_draw_elements, "POST_PIXEL"),
                                      (_draw_build, "POST_PIXEL"))]
    keys = bpy.context.window_manager.keyconfigs.addon
    if keys:                    # not without a window
        km = keys.keymaps.new(name="3D View", space_type="VIEW_3D")
        _ADDED["keys"] = []
        for key, by in (("PAGE_DOWN", 1), ("PAGE_UP", -1)):
            item = km.keymap_items.new("rewr_view.step", key, "PRESS")
            item.properties.by = by
            _ADDED["keys"].append((km, item))
        _ADDED["keys"].append((km, km.keymap_items.new("rewr_view.pick", "LEFTMOUSE", "PRESS")))
        _ADDED["keys"].append((km, km.keymap_items.new("rewr_view.stop", "ESC", "PRESS")))
    bpy.app.timers.register(_start, first_interval=0.0, persistent=True)


def _start():
    """register() cannot read the open file: it can have the workspace, when the add-on is installed again."""
    if _workspaces():
        _hide_panels()


def unregister():
    for timer in (_read_maps, _start, _map_step, _cast_step, _stop_at_the_end):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    _end_map()
    for scene in bpy.data.scenes:
        _end_clip(scene)
    if _CAMERAS:
        _above_update(SimpleNamespace(above=False), None)
    _sky(SimpleNamespace(clock=False))
    _remove_workspaces()
    _show_panels()
    for km, item in _ADDED.pop("keys", ()):
        km.keymap_items.remove(item)
    for handler in _ADDED.pop("draw"):
        bpy.types.SpaceView3D.draw_handler_remove(handler, "WINDOW")
    for pictures in (_DOTS, _FACES, _SWATCHES):
        if pictures:
            bpy.utils.previews.remove(pictures.pop("all"))
    for name, f in HANDLERS:
        getattr(bpy.app.handlers, name).remove(f)
    bpy.types.VIEW3D_HT_tool_header.remove(_bar)
    _forget()
    del bpy.types.Scene.rewr_viewer
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
