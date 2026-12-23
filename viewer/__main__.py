"""Look at a room from the command line.

    python -m viewer builds --game <game folder>
    python -m viewer units --build 1999-07-14 --game <game folder>
    python -m viewer room city9 --build retail --game <game folder>
    python -m viewer compare city9 1999-04-14 1999-07-14 --game <game folder>

Without --game: the folder in REWRAITHED_GAME, else the current one. The
Remaster is found in Steam's libraries, or in the folder in REWRAITHED_REMASTER.
"""

import argparse
import collections
import os
import sys

from . import compare, scene, sources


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


def changes(first, second):
    """What is not the same in `second`."""
    offset = compare.offset(first, second)
    faces = compare.faces(first, second, offset.move)
    yield "%s: %s to %s" % (second.unit, first.build, second.build)
    yield "  moved      %s" % (" ".join(str(c) for c in offset.move) if offset.common else "not known: no face is the same")
    yield "  faces      %d the same, %d removed, %d new" % (faces.same, faces.first.sum(), faces.second.sum())
    for c in compare.elements(first, second, offset.move):
        yield "  %-10s %-8s %-34s %s" % (c.kind, c.element.kind, c.element.label, ", ".join(c.what) or c.element.place)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m viewer", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("builds", "units", "room", "compare"))
    ap.add_argument("names", nargs="*", help="room: the units to show. compare: a unit and two builds")
    ap.add_argument("--build", default="retail")
    ap.add_argument("--game", default=os.environ.get("REWRAITHED_GAME", "."))
    args = ap.parse_args(argv)
    try:
        if args.what == "builds":
            print("\n".join(sources.builds(args.game)))
            for folder in sources.unsupported(args.game):
                print("proto/%s: this build is not supported" % folder, file=sys.stderr)
            return 0
        if args.what == "compare":
            if len(args.names) != 3:
                ap.error("name a room and two builds")
            unit, *two = args.names
            print("\n".join(changes(*(scene.load_room(sources.open_build(b, args.game), unit.lower()) for b in two))))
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
