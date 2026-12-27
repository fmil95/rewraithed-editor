"""Read the game's rooms for a viewer. It needs no Blender, and changes no file of the game.

    sources     a build of the game -> its files by game path
    areas       a build's rooms, sorted into the areas of the game
    archives    the files in its BIGFILE.DAT
    layouts     levels of the prototypes in July's layout
    signals     lists of signals, with each build's own numbers
    atlas       the texture pages of a room or a character in one picture
    scene       one room as arrays, and rooms joined through their doorways
    world       the place of each room on a map of the whole build
    joined      rooms joined to a few large parts, read by a process of its own
    picture     pictures as .png files
    compare     what is not the same in two versions of a room
    elements    what is in a room (doorways, triggers, objects, paths...), each with its links
    daylight    its light at any time of the day
    walls       the faces that Raziel can climb, and the gates of the spectral realm
    scripts     events: what happens in a room, as text
    characters  the characters of a build, each as a model
    animation   its animations, and its pose at any time of one
    portrait    a small picture of a character

The formats themselves are read by the tools in ../leveldump, which are plain
scripts that import each other by name.
"""

import os
import sys

VERSION = (0, 6, 0)         # the add-on's (blender/rewraithed_viewer.py): it takes no library of another one

_TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "leveldump")

# Only while they load: names such as "level" and "units" stay out of the way
# of other add-ons in the same Blender.
sys.path.insert(0, _TOOLS)
try:
    import analyze  # noqa: E402,F401
    import disc  # noqa: E402,F401
    import level  # noqa: E402,F401
    import roomsettings  # noqa: E402,F401
    import textures  # noqa: E402,F401
    import units  # noqa: E402,F401
finally:
    # all of them: some of the tools add their folder too
    sys.path[:] = [p for p in sys.path if p != _TOOLS]
