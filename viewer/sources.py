"""The builds of the game that the player has, each as files by game path.

open_build(name, game folder) finds:

    e3                      the levels of the E3 demo, which are loose files of the Remaster. What they lack is the Remaster's
    <yyyy-mm-dd>            a prototype: its disc in proto/ or in a folder there, else its maps that
                            the launcher extracted (proto/<date>/areas/)
    retail                  the US release's disc in disc/
    uncut                   the rooms that the game writes when it starts with -uncut (uncut/), and all others of the disc
    remaster                Soul Reaver 1 & 2 Remastered, where Steam has it
    lost                    the Lost Levels that the launcher converted (lost/)
    mods                    the player's edited units (mods/) in front of the disc

A prototype's date is the one that its disc has (archives.disc_date), whatever
its folder and its image are called: names can be wrong. A disc without a date
has the one in the name of its folder, else of its image. A build of folders
reads what the folders lack from the disc, as the port does. Its units() are
its own only, so a room that it lacks shows as absent. Uncut is a whole game,
so it has the disc's rooms too.
"""

import hashlib
import os
import re
import struct

import disc
from drm import Drm

from . import archives, layouts

RETAIL_NAME = "Legacy of Kain - Soul Reaver (v1.1)"
IMAGES = (".bin", ".img", ".iso")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
DATE_TEXT = re.compile(r"\b(%s)[a-z.]* (\d{1,2}), (\d{4})\b" % "|".join(MONTHS), re.I)      # Jun 18, 1999
JULY_GAME = "1999-07-14"                    # the prototype that the port plays as a game of its own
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


def _is_image(name):
    return name.lower().endswith(IMAGES) and not name.lower().endswith(".img.bin")


def _image(folder):
    """The disc image in a folder, the release's own name first."""
    names = [n for n in _folder(folder) if _is_image(n)]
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
    """(unit, its layouts.Layout or None, its number) of each level. BIGFILE.DAT has hashes,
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
        name_at, number_at = ((layout or layouts.JULY).level.old(field) for field in (layouts.NAME, layouts.NUMBER))
        if len(head) < number_at + 4:
            continue
        name = struct.unpack_from("<I", head, name_at)[0]
        if not 0 < name < length - body:
            continue
        unit = archive.read(pos + body + name, 16).split(b"\0")[0].decode("latin-1").lower()
        if UNIT.fullmatch(unit) and archive.hash(disc.level_path(unit)) == h:
            yield unit, layout, struct.unpack_from("<i", head, number_at)[0]


def _unit_of(path):
    """The unit of a level's game path, or None for another file."""
    unit = os.path.splitext(path.rpartition("\\")[2])[0]
    return unit if path == disc.level_path(unit) else None


def _natural(unit):
    m = re.fullmatch(r"(\D*)(\d*)(.*)", unit)
    return m.group(1), int(m.group(2) or 0), m.group(3)


class Build:
    """One build: `files`, {game path: file}, in front of `folders` in front of `archive` (archives.py).
    `loose` has files of units that the archive lacks, {unit: path}, and `pages` the textures of a build
    without .crm files. `whole`: the archive's units are the build's own too."""

    def __init__(self, name, folders=(), archive=None, loose=None, pages=None, whole=False, files=None):
        self.name = name
        self.folders = [f for f in folders if os.path.isdir(f)]
        self.archive, self.loose, self.pages, self.files = archive, loose or {}, pages, files or {}
        self.whole = whole or not (self.folders or self.files)
        self._units = self._numbers = self._levels = None

    def close(self):
        """Let go of the archive's file."""
        if self.archive is not None:
            self.archive.close()

    def units(self):
        if self._units is None:
            found = {u for u, _ in self._archive_levels()} if self.whole else set()
            self._units = sorted(found.union(self.loose, filter(None, map(_unit_of, self.files)), *map(_folder_units, self.folders)),
                                 key=_natural)
        return self._units

    def _archive_levels(self):
        """[(unit, its number)] of the archive. Reads the head of each level, once."""
        for _ in self.steps():
            pass
        return self._levels

    def steps(self):
        """The slow part of the first units(), one level for each step. For the viewer: a window must not wait."""
        if self._levels is None:
            found = []
            for unit, _, number in _levels(self.archive) if self.archive is not None else ():
                found.append((unit, number))
                yield
            self._levels = found

    def unit_name(self, number):
        """The room with this number, or None. A script names a room of another area by its number only.
        The number is a hash of the name, but not in February and the E3 demo: there only the level itself has it."""
        if self._numbers is None:
            self._numbers = {n: u for u, n in self._archive_levels()}
            if self.files:
                self._numbers.update((Drm(self.read_unit(u)).s32(layouts.NUMBER), u) for u in self.units())
            else:
                self._numbers.update((disc.hash_unit(u), u) for u in (self.units() if self.folders else self.loose))
        return self._numbers.get(number)

    def read(self, path, unit=None):
        """The file at a game path (\\kain2\\...). `unit` is whose directory to look in first."""
        for p in [self.files.get(path.lower())] + [_path(folder, path) for folder in self.folders]:
            if p and os.path.isfile(p):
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
        if (self.folders or self.files) and unit not in self.units():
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

_KNOWN = {}         # (image, size, time) -> _disc_date(): a menu asks often


def _disc_date(image):
    """The date of a disc that the viewer can read, "" if it does not have one. None: no disc of a known build."""
    key = image, os.path.getsize(image), os.path.getmtime(image)
    if key not in _KNOWN:
        _KNOWN[key] = None
        try:
            archive = archives.open_disc(image)
            try:
                if any(layout for _, layout, _ in _levels(archive)):
                    _KNOWN[key] = archives.disc_date(image) or ""
            finally:
                archive.close()
        except BROKEN:
            pass
    return _KNOWN[key]


def _name_date(name):
    """The date in a file's or a folder's name, or None."""
    m = DATE.search(name)
    if m:
        return m.group()
    m = DATE_TEXT.search(name)
    return "%s-%02d-%02d" % (m.group(3), MONTHS.index(m.group(1).title()) + 1, int(m.group(2))) if m else None


def _prototypes(game):
    """{date: disc image} of proto/, and the names of those that cannot be read or have no date."""
    found, others = {}, []
    root = os.path.join(game, "proto")
    for name in _folder(root):
        path = os.path.join(root, name)
        image = path if _is_image(name) and os.path.isfile(path) else _image(path)
        if image is None:
            continue
        date = _disc_date(image)
        if date is not None:
            date = date or _name_date(name) or _name_date(os.path.basename(image))
        if date:
            found.setdefault(date, image)
        else:
            others.append(name)
    return found, others


def prototypes(game):
    """[(date, disc image)] of the prototypes, the oldest first."""
    return sorted(_prototypes(game)[0].items())


def unsupported(game):
    """The names in proto/ of discs of a build that has no layout here, or without a date."""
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


def _bonus_units(folder, name="AREA"):
    """{unit: file} of <name>/<area>/BIN/<unit>.PCM: levels that the Remaster has beside its archive."""
    root, out = os.path.join(folder, name), {}
    for area in _folder(root):
        for sub in _folder(os.path.join(root, area)):
            files = os.path.join(root, area, sub)
            for n in _folder(files) if sub.lower() == "bin" else ():
                stem, ext = os.path.splitext(n.lower())
                if ext == ".pcm" and UNIT.fullmatch(stem):
                    out[stem] = os.path.join(files, n)
    return out


def _e3_files(folder):
    """{game path: file} of the E3 demo: its levels in AREA_E3, its objects in OBJECT_E3/<object>/<object>.PCM."""
    out = {disc.level_path(unit): file for unit, file in _bonus_units(folder, "AREA_E3").items()}
    root = os.path.join(folder, "OBJECT_E3")
    for name in _folder(root):
        for n in _folder(os.path.join(root, name)):
            if n.lower() == name.lower() + ".pcm":
                out["\\kain2\\object\\%s\\%s.drm" % (name.lower(), name.lower())] = os.path.join(root, name, n)
    return out


def _extracted(game):
    root = os.path.join(game, "proto")
    return [n for n in _folder(root) if DATE.fullmatch(n) and os.path.isfile(os.path.join(root, n, "areas", "index.txt"))]


def places(game, remaster=""):
    """[(name, its file or folder)] of the builds that are here, the oldest first. `remaster`: its folder, if a person chose one."""
    here = lambda *parts: os.path.join(game, *parts)        # noqa: E731
    protos = {**{d: here("proto", d, "areas") for d in _extracted(game)}, **dict(prototypes(game))}
    out = sorted(protos.items())
    retail, new, lost = _image(here("disc")), remaster_folder(remaster), here("lost")
    if new and _bonus_units(new, "AREA_E3"):
        out.insert(0, ("e3", new))
    if retail:
        out.append(("retail", retail))
        if os.path.isfile(here("uncut", "index.txt")):      # the game writes it last
            out.append(("uncut", here("uncut")))
    if new:
        out.append(("remaster", new))
    if os.path.isfile(os.path.join(lost, "index.txt")):
        out.append(("lost", lost))
    if (retail or os.path.isfile(protos.get(JULY_GAME, ""))) and _folder_units(here("mods")):
        out.append(("mods", here("mods")))
    return out


def builds(game, remaster=""):
    """The names of the builds that are here, the oldest first."""
    return [name for name, _ in places(game, remaster)]


def open_build(name, game, remaster=""):
    have = dict(places(game, remaster))
    if name not in have:
        raise BuildError("no build %r in %s (it has: %s)" % (name, game, ", ".join(have) or "none"))
    place = have[name]
    if name == "remaster":
        return Build(name, (), archives.open_remaster(place), _bonus_units(place), archives.Pages(place))
    if name == "e3":
        return Build(name, (), archives.open_remaster(place), pages=archives.Pages(place), files=_e3_files(place))
    if os.path.isfile(place):
        return Build(name, archive=archives.open_disc(place))
    image = _image(os.path.join(game, "disc")) or _prototypes(game)[0].get(JULY_GAME)
    return Build(name, [place], archives.open_disc(image) if image else None, whole=name == "uncut")
