"""The files in a build's BIGFILE.DAT, by game path.

Three tables of contents are known:

    Directories   retail, July, April: a directory for each unit (leveldump/disc.py)
    Flat          February: one table, 24 bytes for each file, and a hash that
                  counts the path's backslashes too
    Flat          the Remaster: one table, 16 bytes for each file, July's hash

Pages has the Remaster's textures, which are not in video memory's form.
"""

import functools
import os
import struct

import numpy as np

import disc

SECTOR = 2048
PAGE = 256                      # texels on each side of a page
PAGE_FILES = ("TEXTURES.BIG", "MOVIES.BIG", "BONUS.BIG", "E3.BIG")      # in the order in which a page is looked for


def july_hash(path):
    return disc.hash_name(path) & 0xFFFFFFFF


def february_hash(path):
    """The hash of the builds with 24 bytes for each file: a backslash is a letter like the others."""
    stem, ext = os.path.splitext(path)
    total = xor = 0
    for i, c in enumerate(reversed(stem.upper())):
        c = (ord(c) - 0x1A) & 0xFF
        total += c
        xor ^= c * i
    return (len(stem) << 27 | total << 15 | xor << 3 | disc.HASH_EXTENSIONS.index(ext[1:].lower())) & 0xFFFFFFFF


class Directories:
    hash = staticmethod(july_hash)

    def __init__(self, image):
        # mods="": this build's own files only, whatever the editing tools have set up
        self.big = disc.BigFile(image, mods="", layers=False)
        self.read, self.read_file, self.close = self.big.read, self.big.read_file, self.big.cd.f.close

    def files(self):
        """(hash, length, position) of each file."""
        for i in range(len(self.big.subdirs)):
            for h, length, pos, _ in self.big.directory(i):
                yield h & 0xFFFFFFFF, length, pos


class Flat:
    """`read(position, length)` reads the BIGFILE.DAT. `entry` has the hash, the length and the position first to last."""

    def __init__(self, read, close, entry, hash):
        self.read, self.close, self.hash, self.table = read, close, hash, {}
        count = struct.unpack("<i", read(0, 4))[0]
        for h, length, pos in struct.iter_unpack(entry, read(4, count * struct.calcsize(entry))):
            self.table.setdefault(h, (pos, length))

    def files(self):
        for h, (pos, length) in self.table.items():
            yield h, length, pos

    def read_file(self, path, unit=None):
        if self.hash(path) not in self.table:
            raise FileNotFoundError(path)
        return self.read(*self.table[self.hash(path)])


def _is_flat(read, size):
    """True for a table of 24 bytes for each file: each one is in the archive, at the start of a sector.
    The disc of February has an empty one at 0."""
    count = struct.unpack("<i", read(0, 4))[0]
    if not 0 < count <= (size - 4) // 24:
        return False
    return all(pos % SECTOR == 0 and pos + length <= size
               for length, pos in struct.iter_unpack("<4xI4xI8x", read(4, count * 24)))


def open_disc(image):
    """The BIGFILE.DAT of a disc image."""
    cd = disc.CdImage(image)
    try:
        lba, size = cd.find("BIGFILE.DAT")
        read = functools.partial(cd.read, lba)
        if _is_flat(read, size):
            return Flat(read, cd.f.close, "<II4xI8x", february_hash)
    except Exception:
        cd.f.close()
        raise
    cd.f.close()
    return Directories(image)


def disc_date(image):
    """The date "yyyy-mm-dd" that a disc's folder has for its BIGFILE.DAT, or None: the day when the build was made."""
    cd = disc.CdImage(image)
    try:
        lba, size = struct.unpack_from("<I4xI", cd.read_sectors(16, 1), 156 + 2)        # the disc's own folder
        folder = cd.read(lba, 0, size)
    finally:
        cd.f.close()
    at = folder.find(b"BIGFILE.DAT") - 15           # in a record: the date is 15 bytes before the name
    year, month, day = folder[at:at + 3] if at >= 0 else (0, 0, 0)
    return "%d-%02d-%02d" % (1900 + year, month, day) if 90 <= year < 200 and 1 <= month <= 12 and 1 <= day <= 31 else None


def open_remaster(folder):
    """The Remaster's BIGFILE.DAT."""
    f = open(os.path.join(folder, "BIGFILE.DAT"), "rb")

    def read(pos, length):
        f.seek(pos)
        return f.read(length)

    return Flat(read, f.close, "<III4x", july_hash)


class Pages:
    """The Remaster's texture pages: 256 x 256 texels of 16 bits, by number, through some files. Past
    a file, the number drops by the file's count less 2: the first two pages of the next one are never used."""

    def __init__(self, folder):
        self.folder = folder
        self.page = functools.lru_cache(maxsize=64)(self._page)

    def _page(self, number):
        """(256, 256) colours as the PlayStation has them, red in the low bits."""
        i = number
        for name in PAGE_FILES:
            path = os.path.join(self.folder, name)
            if not os.path.isfile(path):
                break
            with open(path, "rb") as f:
                count = struct.unpack("<2xH", f.read(4))[0]
                if i < count:
                    f.seek(4096 + i * PAGE * PAGE * 2)
                    c = np.frombuffer(f.read(PAGE * PAGE * 2), "<u2")
                    if len(c) < PAGE * PAGE:
                        break
                    return (c & 0x83E0 | (c & 31) << 10 | c >> 10 & 31).reshape(PAGE, PAGE)
            i -= count - 2
        raise LookupError("there is no texture page %d" % number)
