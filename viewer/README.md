# Viewer library

Reads rooms from every version of the game. The [level viewer](../blender/README.md#the-viewer) draws them.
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
| `atlas.py` | packs a room's textures into one picture |
| `elements.py` | lists what is in a room, with places, values and links |
| `scripts.py` | reads the events of a room, and writes their scripts as text |
| `compare.py` | finds what changed between two versions of a room |

## Tests

```
python -m unittest discover -s tests
blender -b --factory-startup -P tests/blender_viewer.py
blender -b --factory-startup -P tests/blender_settings.py
```

The tests build their own invented rooms (`tests/rooms.py`). Never add game data to this repository.
