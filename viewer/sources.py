"""The builds of the game that the player has, each as files by game path.

open_build(name, game folder) finds:

    retail         the US release's disc in disc/
    july           the July 14 prototype's disc in proto/1999-07-14/ (or proto/july/)
    mods           the player's edited units (mods/) in front of the disc
    lost           the Lost Levels that the launcher converted (lost/)
    <yyyy-mm-dd>   a prototype's maps that the launcher extracted (proto/<date>/areas/)

A build of folders reads what the folders lack from the disc, as the port does.
Its units() are its own only, so a room that it lacks shows as absent.
"""

import os
import re
import struct

import disc

RETAIL_NAME = "Legacy of Kain - Soul Reaver (v1.1)"
IMAGES = (".bin", ".img", ".iso")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
UNIT = re.compile(r"[a-z]+[0-9]+")
LEVEL_NAME = 0x98       # Level.worldName
LEVEL_LEAST = 0x188     # the size of a Level


class BuildError(Exception):
    """The build is not in the game folder, or a file is not in the build."""


def _path(folder, path):
    return os.path.join(folder, *path.strip("\\").split("\\"))


def _image(folder):
    """The disc image in a folder, the release's own name first."""
    names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    names = [n for n in names if n.lower().endswith(IMAGES) and not n.lower().endswith(".img.bin")]
    names.sort(key=lambda n: not n.startswith(RETAIL_NAME))
    return os.path.join(folder, names[0]) if names else None


def _disc_image(game, name):
    folders = {"retail": ("disc",), "july": ("proto/1999-07-14", "proto/july")}[name]
    return next((i for i in (_image(os.path.join(game, f)) for f in folders) if i), None)


def _folder_units(folder):
    """The units of kain2/area/<area>/bin/<unit>.drm."""
    root, out = os.path.join(folder, "kain2", "area"), set()
    for area in os.listdir(root) if os.path.isdir(root) else ():
        files = os.path.join(root, area, "bin")
        for n in os.listdir(files) if os.path.isdir(files) else ():
            stem, ext = os.path.splitext(n.lower())
            if ext == ".drm" and UNIT.fullmatch(stem):
                out.add(stem)
    return out


def _disc_units(big):
    """The units of a disc. BIGFILE.DAT has hashes, not names: a level carries
    its own name, and the hash of its path proves it."""
    out, seen = set(), set()
    for i in range(len(big.subdirs)):
        for h, length, pos, _ in big.directory(i):
            if h & 7 != disc.HASH_EXTENSIONS.index("drm") or pos in seen:
                continue
            seen.add(pos)
            count = struct.unpack("<i", big.read(pos, 4))[0]
            body = (count + 512) // 512 * 2048
            if not 0 <= count < length // 4 or body + LEVEL_LEAST > length:
                continue
            name = struct.unpack("<I", big.read(pos + body + LEVEL_NAME, 4))[0]
            if not 0 < name < length - body:
                continue
            unit = big.read(pos + body + name, 16).split(b"\0")[0].decode("latin-1").lower()
            if UNIT.fullmatch(unit) and disc.hash_name(disc.level_path(unit)) == h:
                out.add(unit)
    return out


def _natural(unit):
    m = re.fullmatch(r"(\D*)(\d*)(.*)", unit)
    return m.group(1), int(m.group(2) or 0), m.group(3)


class Build:
    """One build: `folders` in front of `image`, a disc."""

    def __init__(self, name, folders=(), image=None):
        self.name = name
        self.folders = [f for f in folders if os.path.isdir(f)]
        # mods="": this build's own files only, whatever the editing tools have set up
        self.disc = disc.BigFile(image, mods="", layers=False) if image else None
        self._units = None

    def close(self):
        """Let go of the disc's file."""
        if self.disc is not None:
            self.disc.cd.f.close()

    def units(self):
        if self._units is None:
            found = _folder_units(self.folders[0]) if self.folders else _disc_units(self.disc)
            self._units = sorted(found, key=_natural)
        return self._units

    def read(self, path, unit=None):
        """The file at a game path (\\kain2\\...). `unit` is whose directory to look in first."""
        for folder in self.folders:
            p = _path(folder, path)
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    return f.read()
        if self.disc is not None:
            try:
                return self.disc.read_file(path, unit)
            except FileNotFoundError:
                pass
        raise BuildError("%s has no %s" % (self.name, path))

    def read_unit(self, unit, ext="drm"):
        return self.read(disc.level_path(unit)[:-3] + ext, unit)


def _extracted(game):
    root = os.path.join(game, "proto")
    names = os.listdir(root) if os.path.isdir(root) else []
    return sorted(n for n in names if DATE.fullmatch(n) and os.path.isfile(os.path.join(root, n, "areas", "index.txt")))


def builds(game):
    """The names of the builds that are in the game folder."""
    out = [n for n in ("retail", "july") if _disc_image(game, n)]
    if out and _folder_units(os.path.join(game, "mods")):
        out.append("mods")
    if os.path.isfile(os.path.join(game, "lost", "index.txt")):
        out.append("lost")
    return out + _extracted(game)


def open_build(name, game):
    have = builds(game)
    if name not in have:
        raise BuildError("no build %r in %s (it has: %s)" % (name, game, ", ".join(have) or "none"))
    if name in ("retail", "july"):
        return Build(name, image=_disc_image(game, name))
    folder = {"mods": "mods", "lost": "lost"}.get(name) or os.path.join("proto", name, "areas")
    image = _disc_image(game, "retail") or _disc_image(game, "july")
    return Build(name, [os.path.join(game, folder)], image)
