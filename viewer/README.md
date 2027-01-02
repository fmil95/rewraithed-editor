# Viewer library

Reads rooms and characters from every version of the game. The [level viewer](../blender/README.md#the-viewer) draws them.
It needs Python with numpy. It never changes a file of the game.

## Command line

Run it from the folder that has `viewer` in it. `--game` is your Rewraithed Folder.

```
python -m viewer builds --game C:\Games\Rewraithed
python -m viewer room city9 --build retail --game C:\Games\Rewraithed
python -m viewer script city9 1 --build retail --game C:\Games\Rewraithed
python -m viewer compare city9 1999-04-14 1999-07-14 --game C:\Games\Rewraithed
```

| build | where the library finds it |
|---|---|
| `retail` | the disc image in `disc` |
| a date, like `1999-02-04` | a prototype's disc image in `proto`, or in any folder there. Else the maps that the launcher extracted to `proto/<date>/areas` |
| `uncut` | `uncut`, which the game writes when it starts with `-uncut`. All other rooms are the disc's |
| `remaster` | Steam's libraries, or the folder in `REWRAITHED_REMASTER` |
| `e3` | the levels of the E3 demo, in the same folder of the Remaster. Objects that the demo lacks are the Remaster's |
| `lost`, `mods` | the folders with these names |

A prototype's date comes from its disc, whatever its folder and image are called. If the disc has none, the library takes it from the name of the folder or image.

It does not read the prototype of January 23, 1999 yet.

## From Python

```python
from viewer import scene, sources

build = sources.open_build("retail", r"C:\Games\Rewraithed")
room = scene.load_room(build, "city9")
room.positions["spectral"][room.faces[room.drawn]]      # corners of the faces that the game draws
room.uv(), room.atlas.image                             # their UVs, and the picture
[e.label for e in room.elements]
[e.script for e in room.elements if e.kind == "event"]

from viewer import animation, characters

found = {c.name: c for c in characters.find(build) if c}
model = characters.load(build, found["kain"])
moves = animation.load(build, found["kain"], 1, model)
points, bones = model.posed(*animation.pose(moves, 250))        # after a quarter of a second
model.rest()[0][model.faces], model.uv, model.image     # corners of the faces, their UVs, and the picture
```

| file | what it does |
|---|---|
| `sources.py` | finds your builds, their units and files |
| `areas.py` | sorts rooms into the areas of the game |
| `archives.py` | reads files from a `BIGFILE.DAT`, and the Remaster's texture pages |
| `layouts.py` | puts February, April and May levels into July's layout |
| `signals.py` | reads lists of signals, with each build's own numbers |
| `scene.py` | `load_room()` reads a room in both realms. `join()` adds the rooms behind its doorways |
| `world.py` | finds the place of each room on one map of the whole game, and the doorways that do not meet there |
| `joined.py` | joins the rooms of a map to a few large meshes, in a process of its own |
| `picture.py` | writes a picture as a `.png` |
| `atlas.py` | packs the textures of a room or a character into one picture |
| `elements.py` | lists what is in a room, with places, values and links |
| `walls.py` | finds the walls that Raziel can climb, and the gates of the spectral realm |
| `scripts.py` | reads the events of a room, and writes their scripts as text |
| `compare.py` | finds what changed between two versions of a room |
| `characters.py` | `find()` lists the characters of a build, `load()` reads a model of one, `compare()` finds what changed between two |
| `animation.py` | `clips()` lists the animations of a character, `load()` reads one, `pose()` is where the bones are at a time, `pairs()` finds the same animations in two versions |
| `portrait.py` | draws a small picture of a character |

## Tests

```
python -m unittest discover -s tests
blender -b --factory-startup -P tests/blender_viewer.py
blender -b --factory-startup -P tests/blender_settings.py
```

`blender_viewer.py -- rooms`, `-- characters` and `-- animations` run one part of it, so that all can run at the same time.

The tests build their own invented rooms and characters (`tests/rooms.py`). Never add game data to this repository.
