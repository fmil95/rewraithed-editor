"""Read the game's rooms for a viewer: no Blender in here, and nothing is written.

    sources   a build of the game -> its files by game path
    areas     a build's rooms, sorted into the areas of the game
    archives  the files in its BIGFILE.DAT
    layouts   levels of the prototypes in July's layout
    signals   lists of signals, with each build's own numbers
    atlas     a room's texture pages in one picture
    scene     one room as arrays, and rooms joined through their doorways
    compare   what is not the same in two versions of a room
    elements  what is in a room (doorways, objects), each with its links

The formats themselves are read by the tools in ../leveldump, which are plain
scripts that import each other by name.
"""

import os
import sys

_TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "leveldump")

# Only while they load: names such as "level" and "units" stay out of the way
# of other add-ons in the same Blender.
sys.path.insert(0, _TOOLS)
try:
    import analyze  # noqa: E402,F401
    import disc  # noqa: E402,F401
    import level  # noqa: E402,F401
    import textures  # noqa: E402,F401
    import units  # noqa: E402,F401
finally:
    # all of them: some of the tools add their folder too
    sys.path[:] = [p for p in sys.path if p != _TOOLS]
