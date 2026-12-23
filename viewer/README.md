# Viewer library

Reads the game's rooms for a viewer. It needs Python with numpy (Blender has both), does
not need Blender, and writes nothing. The level viewer in [`../blender`](../blender/README.md)
draws what it reads.

```
python -m viewer builds --game <game folder>
python -m viewer room city9 --build retail --game <game folder>
```

Run it from the `editor` folder. The game folder is the one with `disc`, `mods`, `lost` and `proto`.

| file | what it does |
|---|---|
| `sources.py` | the builds in the game folder (Retail, the July 14 game, your mods, the Lost Levels, prototypes that the launcher extracted), their units and files |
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
