# Rewraithed Editor

Level tools for the Rewraithed port of Legacy of Kain: Soul Reaver.

## Tools

- [`blender/`](blender/README.md): a Blender add-on to open a unit, edit it, and
  install it into the game from one panel. Start here if you just want to edit levels.

- [Level viewer](blender/README.md#the-viewer): a second Blender add-on, to look at rooms
  without changing them. It shows a room in each build that you have (prototypes, Retail,
  Uncut, Remaster, Lost Levels, E3 demo) and compares two of them. It also shows Raziel, the monsters and the other
  characters, plays their animations, and compares two versions of one. Start here if you just want to look around.

- [`viewer/`](viewer/README.md): the library behind the level viewer. It also works from the
  command line, without Blender: lists rooms, describes one, and compares two versions. From Python it reads
  characters and their animations too.

- [`leveldump/`](leveldump/README.md): reads a level `.drm` from the game disc and prints its terrain, portals, intros, morph data and BSP trees; exports OBJ files for Blender.
