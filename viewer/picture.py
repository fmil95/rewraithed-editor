"""Pictures as .png files. png() makes a small one in memory: a room's textures,
for Blender. write_png() writes a large one in bands, so that it is never in
memory as a whole: the viewer's Save Picture.
"""

import io
import struct
import zlib


def _write(f, width, height, bands, channels):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    pack, rows = zlib.compressobj(1), 0
    head = struct.pack(">IIBBBBB", width, height, 8, {3: 2, 4: 6}[channels], 0, 0, 0)       # 8 bits, RGB or RGBA
    f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head))
    for band in bands:
        if band.shape[1:] != (width, channels):
            raise ValueError("a band of %d x %d bytes in a picture that is %d wide" % (*band.shape[1:], width))
        rows += len(band)
        f.write(chunk(b"IDAT", pack.compress(b"".join(b"\0" + row.tobytes() for row in band))))     # 0: no filter
    if rows != height:
        raise ValueError("%d rows, not %d" % (rows, height))
    f.write(chunk(b"IDAT", pack.flush()) + chunk(b"IEND", b""))


def png(image):
    """An image (height, width, 3 or 4) of bytes, the top row first, as the bytes of a .png."""
    f = io.BytesIO()
    _write(f, image.shape[1], image.shape[0], [image], image.shape[2])
    return f.getvalue()


def write_png(path, width, height, bands):
    """`bands`: arrays (rows, width, 3) of bytes, the top one first. Together they have `height` rows."""
    with open(path, "wb") as f:
        _write(f, width, height, bands, 3)
