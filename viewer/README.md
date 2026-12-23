# Viewer library

Reads the game's rooms for a viewer. It needs Python with numpy (Blender has both), does
not need Blender, and writes nothing. The level viewer in [`../blender`](../blender/README.md)
draws what it reads.

```
python -m viewer builds --game <game folder>
python -m viewer room city9 --build retail --game <game folder>
python -m viewer compare city9 april july --game <game folder>
```

Run it from the `editor` folder. The game folder is the one with `disc`, `mods`, `lost` and `proto`.

| build | where it is found |
|---|---|
| `february`, `april`, `july` | a disc image in any folder of `proto`. The levels on it tell which build it is |
| `retail` | the disc image in `disc` |
| `remaster` | Soul Reaver 1 & 2 Remastered, in Steam's libraries or in the folder in `REWRAITHED_REMASTER` |
| `lost`, `mods` | the folders of the port with these names |
| a date | maps that the launcher extracted from a prototype (`proto/<date>/areas`) |

Discs of January 23, February 16 and May 12, 1999 are not supported yet: there was none to test with.

| file | what it does |
|---|---|
| `sources.py` | the builds that you have, their units and files |
| `archives.py` | the files in a `BIGFILE.DAT` by game path, for its three kinds of table, and the Remaster's texture pages |
| `layouts.py` | levels of the February and April prototypes, in the layout of July that `leveldump` reads |
| `signals.py` | lists of signals, with each build's own numbers and lengths |
| `compare.py` | two versions of a room: how far it was moved, which faces are the same, and what was added, removed, moved or changed |
| `scene.py` | `load_room()`: a room as numpy arrays, in both realms. `join()`: the rooms behind its doorways, each at its place |
| `atlas.py` | the parts of the texture pages that a room uses, in one picture |
| `elements.py` | what is in a room, each thing with a place, its values and its links |

```python
from viewer import scene, sources

build = sources.open_build("retail", "<game folder>")
room = scene.load_room(build, "city9")
room.positions["spectral"][room.faces[room.drawn]]      # corners of the faces that the game draws
room.uv(), room.atlas.image                             # their UVs, and the picture
[e.label for e in room.elements]
```

## Tests

The rooms in the tests are invented and built by code (`../tests/rooms.py`): there is no game data in
this repository, and none may be added.

```
python -m unittest discover -s tests
blender -b --factory-startup -P tests/blender_viewer.py
```
