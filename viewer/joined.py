"""Rooms joined to large parts, for a map of the whole game.

A program draws a few large objects much faster than some hundred small ones.
join() makes one mesh and one picture of rooms at their places. read() does it
for the rooms of a build. A part ends when its textures have MOST texels: a
larger one takes long to draw for the first time.

Reading all rooms takes seconds. Helper does it in a Python of its own, so that
the program stays free. The helper ends with the program that started it.
"""

import os
import pickle
import queue
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import Dict, List

import numpy as np

from . import atlas, picture, scene, sources

MOST = 2_000_000
START = "import sys; sys.path.insert(0, sys.argv[1]); from viewer import joined; joined.main()"


class HelperError(Exception):
    """The helper ended before its work was done."""


@dataclass
class Part:
    job: int                                    # the number of its job in read()
    units: List[str]
    lost: Dict[str, str]                        # room -> why it cannot be read
    points: np.ndarray = None                   # (points, 3) in game units
    faces: np.ndarray = None                    # (faces, 3) numbers of points
    uv: np.ndarray = None                       # (3 * faces, 2)
    colours: np.ndarray = None                  # (points, 3) bytes
    room: np.ndarray = None                     # for each face: the number of its room in `units`
    image: np.ndarray = None                    # (height, width, 4) bytes, the top row first
    png: bytes = b""                            # the same as a file: the helper sends only this one
    size: tuple = (0, 0)                        # width, height


def join(rooms, realm):
    """(points, faces, uv, colours, room, image) of [(Room, its place)], as a Part has them. Only the faces that the
    game draws. A room without textures gets a white texel."""
    images = [r.atlas.image if r.atlas else np.full((1, 1, 4), 255, "u1") for r, _ in rooms]
    places, width, height = atlas._pack(np.array([(i.shape[1], i.shape[0]) for i in images]))
    image = np.zeros((height, width, 4), "u1")
    out, count = [], 0
    for number, ((room, place), own, at) in enumerate(zip(rooms, images, places)):
        x, y = at
        image[y:y + own.shape[0], x:x + own.shape[1]] = own
        drawn = room.drawn
        faces = room.faces[drawn]
        texels = room.atlas.texels(room.corners[drawn], room.texture[drawn]) if room.atlas else np.full((len(faces), 3, 2), 0.5)
        uv = (texels + at) / (width, height)
        uv[..., 1] = 1 - uv[..., 1]
        out.append((room.positions[realm] + place, faces + count, uv.reshape(-1, 2), room.colours[realm],
                    np.full(len(faces), number)))
        count += len(room.positions[realm])
    kinds = "f4", "i4", "f4", "u1", "i4"
    return (*(np.concatenate(a).astype(k) for a, k in zip(zip(*out), kinds)), image)


def read(build, jobs, realm, most=MOST):
    """The rooms of an open build. A job is [(unit, its place)], and has one Part or more, in the order of the rooms.
    Yields a Part when it is ready, and None after each other room, so that the caller can do something else."""
    for job, units in enumerate(jobs):
        rooms, lost, size = [], {}, 0
        for i, (unit, place) in enumerate(units):
            try:
                room = scene.load_room(build, unit, elements=False)
            except (scene.RoomError, sources.BuildError, OSError) as e:
                lost[unit] = str(e)
            else:
                rooms.append((room, np.array(place)))
                size += room.atlas.image.shape[0] * room.atlas.image.shape[1] if room.atlas else 0
            if size <= most and i < len(units) - 1:
                yield None
                continue
            part = Part(job, [r.unit for r, _ in rooms], lost)
            if rooms:
                part.points, part.faces, part.uv, part.colours, part.room, part.image = join(rooms, realm)
                part.size = part.image.shape[1], part.image.shape[0]
            yield part
            rooms, lost, size = [], {}, 0


# --- in a process of its own --------------------------------------------------

class Helper:
    """read() in another Python, with the pictures as .png files. Iterate over it: a Part, or None when there is none yet.
    A HelperError tells that it ended too early. Always close() it."""

    def __init__(self, python, build, game, remaster, jobs, realm):
        """Starts `python`, a program. An OSError: that is not possible."""
        self._came = queue.SimpleQueue()
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.process = subprocess.Popen(
            # -I: nothing of the folder that the program was started in, -B: no files
            [python, "-I", "-B", "-c", START, root], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        request = build, game, remaster, jobs, realm
        threading.Thread(target=self._talk, args=(request,), daemon=True).start()

    def _talk(self, request):
        """In a thread: a pipe makes its reader wait."""
        with self.process.stdout as out:
            try:
                pickle.dump(request, self.process.stdin)
                self.process.stdin.flush()          # it stays open: the helper ends when it closes
                while True:
                    part = pickle.load(out)
                    self._came.put(part)
                    if part is None:
                        return
            except (OSError, EOFError, ValueError, pickle.UnpicklingError) as e:
                self._came.put(HelperError(str(e) or "it ended"))

    def __iter__(self):
        while True:
            try:
                part = self._came.get_nowait()
            except queue.Empty:
                yield None
                continue
            if part is None:
                return
            if isinstance(part, HelperError):
                raise part
            yield part

    def close(self):
        self.process.kill()
        try:
            self.process.stdin.close()
        except OSError:                             # the request was not yet sent
            pass
        self.process.wait()


def _end_with_the_program():
    """The program that started this one holds the other end of the pipe. It closes with it, also after a crash."""
    while os.read(0, 4096):
        pass
    os._exit(1)


def main():
    """The helper itself."""
    out, sys.stdout = sys.stdout.buffer, sys.stderr
    name, game, remaster, jobs, realm = pickle.load(sys.stdin.buffer)
    threading.Thread(target=_end_with_the_program, daemon=True).start()
    for part in read(sources.open_build(name, game, remaster), jobs, realm):
        if part:
            if part.units:
                part.png, part.image = picture.png(part.image), None
            pickle.dump(part, out, 5)
            out.flush()
    pickle.dump(None, out)
    out.flush()
    os._exit(0)                                     # the thread still reads
