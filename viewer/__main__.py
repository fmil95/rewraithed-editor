"""Look at a room from the command line.

    python -m viewer builds --game <game folder>
    python -m viewer units --build july --game <game folder>
    python -m viewer room city9 --build retail --game <game folder>

Without --game: the folder in REWRAITHED_GAME, else the current one. The
Remaster is found in Steam's libraries, or in the folder in REWRAITHED_REMASTER.
"""

import argparse
import collections
import os
import sys

from . import scene, sources


def summary(room):
    drawn = int(room.drawn.sum())
    kinds = collections.Counter(e.kind for e in room.elements)
    size = "%d x %d" % (room.atlas.image.shape[1], room.atlas.image.shape[0]) if room.atlas else "none"
    moved = int((room.positions["material"] != room.positions["spectral"]).any(1).sum())
    yield "%s (%s)" % (room.unit, room.build)
    yield "  vertices   %d, %d of them elsewhere in the spectral realm" % (len(room.vertex), moved)
    yield "  faces      %d drawn, %d not" % (drawn, len(room.faces) - drawn)
    yield "  textures   %d pages and palettes, picture %s" % (len(room.pages), size)
    yield "  groups     %s" % (", ".join(str(g.id) for g in room.groups) or "none")
    yield "  elements   %s" % (", ".join("%d %s" % (n, k) for k, n in kinds.items()) or "none")
    for e in room.elements:
        yield "    %-14s %-30s %s" % (e.key, e.label, e.place)
    for p in room.problems:
        yield "  PROBLEM    " + p


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m viewer", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("builds", "units", "room"))
    ap.add_argument("names", nargs="*", help="room: the units to show")
    ap.add_argument("--build", default="retail")
    ap.add_argument("--game", default=os.environ.get("REWRAITHED_GAME", "."))
    args = ap.parse_args(argv)
    try:
        if args.what == "builds":
            print("\n".join(sources.builds(args.game)))
            for folder in sources.unsupported(args.game):
                print("proto/%s: this build is not supported" % folder, file=sys.stderr)
            return 0
        build = sources.open_build(args.build, args.game)
        if args.what == "units":
            print("\n".join(build.units()))
            return 0
        if not args.names:
            ap.error("name a room")
        for unit in args.names:
            print("\n".join(summary(scene.load_room(build, unit.lower()))))
    except (sources.BuildError, scene.RoomError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
