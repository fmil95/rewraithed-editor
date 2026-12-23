"""The builds of the game that the player has, each as files by game path.

open_build(name, game folder) finds:

    february, april, july   the prototypes' discs, each in a folder of proto/
    retail                  the US release's disc in disc/
    remaster                Soul Reaver 1 & 2 Remastered, where Steam has it
    lost                    the Lost Levels that the launcher converted (lost/)
    mods                    the player's edited units (mods/) in front of the disc
    <yyyy-mm-dd>            a prototype's maps that the launcher extracted (proto/<date>/areas/)

A disc in proto/ has the build that its levels name (layouts.py), whatever its
folder is called. A build of folders reads what the folders lack from the disc,
as the port does. Its units() are its own only, so a room that it lacks shows
as absent.
"""

import hashlib
import os
import re
import struct

import disc

from . import archives, layouts

RETAIL_NAME = "Legacy of Kain - Soul Reaver (v1.1)"
IMAGES = (".bin", ".img", ".iso")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
UNIT = re.compile(r"[a-z]+[0-9]+")
STEAM = ("~/.local/share/Steam", "~/.steam/steam", "~/.var/app/com.valvesoftware.Steam/.local/share/Steam",
         "C:/Program Files (x86)/Steam")
REMASTER_NAME = "Soul Reaver I-II"          # its folder in Steam. The first game is in "1"
BROKEN = (OSError, ValueError, IndexError, struct.error)    # a file that is no disc of the game


class BuildError(Exception):
    """The build is not in the game folder, or a file is not in the build."""


def _path(folder, path):
    return os.path.join(folder, *path.strip("\\").split("\\"))


def _folder(path):
    return sorted(os.listdir(path)) if os.path.isdir(path) else []


def _image(folder):
    """The disc image in a folder, the release's own name first."""
    names = [n for n in _folder(folder) if n.lower().endswith(IMAGES) and not n.lower().endswith(".img.bin")]
    names.sort(key=lambda n: not n.startswith(RETAIL_NAME))
    return os.path.join(folder, names[0]) if names else None


def _folder_units(folder):
    """The units of kain2/area/<area>/bin/<unit>.drm."""
    root, out = os.path.join(folder, "kain2", "area"), set()
    for area in _folder(root):
        for n in _folder(os.path.join(root, area, "bin")):
            stem, ext = os.path.splitext(n.lower())
            if ext == ".drm" and UNIT.fullmatch(stem):
                out.add(stem)
    return out


def _levels(archive):
    """(unit, its layouts.Layout or None) of each level. BIGFILE.DAT has hashes,
    not names: a level carries its own name, and the hash of its path proves it."""
    seen = set()
    for h, length, pos in archive.files():
        if h & 7 != disc.HASH_EXTENSIONS.index("drm") or pos in seen or length < 4:
            continue
        seen.add(pos)
        count = struct.unpack("<i", archive.read(pos, 4))[0]
        if not 0 <= count < length // 4:
            continue
        body = (count + 512) // 512 * 2048
        head = archive.read(pos + body, min(layouts.LEVEL, max(length - body, 0)))
        layout = layouts.find(head)
        name_at = (layout or layouts.JULY).name_at
        if len(head) < name_at + 4:
            continue
        name = struct.unpack_from("<I", head, name_at)[0]
        if not 0 < name < length - body:
            continue
        unit = archive.read(pos + body + name, 16).split(b"\0")[0].decode("latin-1").lower()
        if UNIT.fullmatch(unit) and archive.hash(disc.level_path(unit)) == h:
            yield unit, layout


def _natural(unit):
    m = re.fullmatch(r"(\D*)(\d*)(.*)", unit)
    return m.group(1), int(m.group(2) or 0), m.group(3)


class Build:
    """One build: `folders` in front of `archive` (archives.py). `loose` has files of units that the
    archive lacks, {unit: path}, and `pages` the textures of a build without .crm files."""

    def __init__(self, name, folders=(), archive=None, loose=None, pages=None):
        self.name = name
        self.folders = [f for f in folders if os.path.isdir(f)]
        self.archive, self.loose, self.pages = archive, loose or {}, pages
        self._units = None

    def close(self):
        """Let go of the archive's file."""
        if self.archive is not None:
            self.archive.close()

    def units(self):
        if self._units is None:
            found = _folder_units(self.folders[0]) if self.folders else {u for u, _ in _levels(self.archive)}
            self._units = sorted(found.union(self.loose), key=_natural)
        return self._units

    def read(self, path, unit=None):
        """The file at a game path (\\kain2\\...). `unit` is whose directory to look in first."""
        for folder in self.folders:
            p = _path(folder, path)
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    return f.read()
        if self.archive is not None:
            try:
                return self.archive.read_file(path, unit)
            except FileNotFoundError:
                pass
        raise BuildError("%s has no %s" % (self.name, path))

    def read_unit(self, unit, ext="drm"):
        try:
            return self.read(disc.level_path(unit)[:-3] + ext, unit)
        except BuildError:
            if ext != "drm" or unit not in self.loose:
                raise
        with open(self.loose[unit], "rb") as f:
            return f.read()

    def digest(self, unit):
        """A number for the files of the build's own room, or None if the build lacks it."""
        if self.folders and unit not in self.units():
            return None
        out = hashlib.sha1()
        for ext in ("drm", "crm"):
            try:
                out.update(self.read_unit(unit, ext) + b"|")
            except BuildError:
                if ext == "drm":
                    return None
        return out.hexdigest()


# --- where the builds are -----------------------------------------------------

_KNOWN = {}         # (image, size, time) -> the build of a disc: a menu asks often


def _build_of(image):
    """The build that a prototype's disc has, or None for one that the viewer cannot read."""
    key = image, os.path.getsize(image), os.path.getmtime(image)
    if key not in _KNOWN:
        _KNOWN[key] = None
        try:
            archive = archives.open_disc(image)
            try:
                _KNOWN[key] = next((layout.build for _, layout in _levels(archive) if layout), None)
            finally:
                archive.close()
        except BROKEN:
            pass
    return _KNOWN[key]


def _prototypes(game):
    """{build: disc image} of proto/, and the folders with a disc that is none of them."""
    found, others = {}, []
    root = os.path.join(game, "proto")
    for name in _folder(root):
        image = _image(os.path.join(root, name))
        if image is None:
            continue
        build = _build_of(image)
        if build is None:
            others.append(name)
        else:
            found.setdefault(build, image)
    return found, others


def prototype_discs(game):
    """{build: disc image} of the prototypes, whatever their folders are called."""
    return _prototypes(game)[0]


def unsupported(game):
    """The folders of proto/ with a disc of a build that has no layout here."""
    return _prototypes(game)[1]


def _steam_folders():
    roots = [os.path.expanduser(p) for p in STEAM]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            roots.insert(0, winreg.QueryValueEx(key, "SteamPath")[0])
    except (ImportError, OSError):
        pass
    for root in roots:
        try:
            with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
                yield from (p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', f.read()))
        except OSError:
            continue


def remaster_folder(chosen=""):
    """The folder with the Remaster's first game, or None. `chosen`: only there. Else REWRAITHED_REMASTER, else Steam."""
    chosen = chosen or os.environ.get("REWRAITHED_REMASTER", "")
    places = [chosen] if chosen else [os.path.join(p, "steamapps", "common", REMASTER_NAME) for p in _steam_folders()]
    for place in places:
        for folder in (place, os.path.join(place, "1")):
            if all(os.path.isfile(os.path.join(folder, n)) for n in ("BIGFILE.DAT", archives.PAGE_FILES[0])):
                return folder
    return None


def _bonus_units(folder):
    """{unit: file} of AREA/<area>/BIN/<unit>.PCM: levels that the Remaster has beside its archive."""
    root, out = os.path.join(folder, "AREA"), {}
    for area in _folder(root):
        for sub in _folder(os.path.join(root, area)):
            files = os.path.join(root, area, sub)
            for n in _folder(files) if sub.lower() == "bin" else ():
                stem, ext = os.path.splitext(n.lower())
                if ext == ".pcm" and UNIT.fullmatch(stem):
                    out[stem] = os.path.join(files, n)
    return out


def _extracted(game):
    root = os.path.join(game, "proto")
    return [n for n in _folder(root) if DATE.fullmatch(n) and os.path.isfile(os.path.join(root, n, "areas", "index.txt"))]


def builds(game, remaster=""):
    """The names of the builds that are here, the oldest first. `remaster`: its folder, if a person chose one."""
    protos, _ = _prototypes(game)
    out = [n for n in ("february", "april", "july") if n in protos]
    if _image(os.path.join(game, "disc")):
        out.append("retail")
    if remaster_folder(remaster):
        out.append("remaster")
    if os.path.isfile(os.path.join(game, "lost", "index.txt")):
        out.append("lost")
    if ("retail" in out or "july" in out) and _folder_units(os.path.join(game, "mods")):
        out.append("mods")
    return out + _extracted(game)


def open_build(name, game, remaster=""):
    have = builds(game, remaster)
    if name not in have:
        raise BuildError("no build %r in %s (it has: %s)" % (name, game, ", ".join(have) or "none"))
    if name == "remaster":
        folder = remaster_folder(remaster)
        return Build(name, (), archives.open_remaster(folder), _bonus_units(folder), archives.Pages(folder))
    protos, _ = _prototypes(game)
    if name in protos:
        return Build(name, archive=archives.open_disc(protos[name]))
    image = _image(os.path.join(game, "disc")) or protos.get("july")
    archive = archives.open_disc(image) if image else None
    if name == "retail":
        return Build(name, archive=archive)
    folder = name if name in ("mods", "lost") else os.path.join("proto", name, "areas")
    return Build(name, [os.path.join(game, folder)], archive)
