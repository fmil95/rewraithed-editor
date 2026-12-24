"""A room's textures in one picture.

A face names a texture page, a palette and three texels (leveldump/textures.py).
Blender draws a room fastest with one material, so the part of each page that
the faces use, seen through its palette, gets a place in one picture. Texel
colours are those of textures.page_image.

build() gets the texels from a function (tpage, clut, box) -> RGBA bytes:
from_memory() for the game's video memory, from_pages() for the Remaster.
"""

import functools
import math
from dataclasses import dataclass

import numpy as np

from textures import CRM_HEADER, VRAM_H, VRAM_W

PAGE = 256


def video_memory(block, crm):
    """textures.build_vram as an array: 512 rows of 1024 halfwords. `block`: the place (x, y) and the size of the texels
    of a room, or of an object."""
    x, y, w, h = block
    texels = crm[CRM_HEADER:]
    data = np.frombuffer(texels[:len(texels) // 2 * 2], "<u2")
    rows = min(h, len(data) // w) if w > 0 else 0
    out = np.zeros(VRAM_W * VRAM_H, "u2")
    at = ((y + np.arange(max(rows, 0)))[:, None] * VRAM_W + x + 512 + np.arange(max(w, 0))).ravel()
    inside = (at >= 0) & (at < len(out))
    out[at[inside]] = data[:len(at)][inside]
    return out.reshape(VRAM_H, VRAM_W)


def _colours(c):
    """15-bit colours as RGBA bytes. Colour 0 is clear."""
    c = c.astype("u4")
    return np.stack([(c & 31) * 255 // 31, ((c >> 5) & 31) * 255 // 31, ((c >> 10) & 31) * 255 // 31,
                     np.where(c == 0, 0, 255)], -1).astype("u1")


def page(vram, tpage, clut, box=(0, 0, PAGE, PAGE)):
    """The texels u0 <= u < u1, v0 <= v < v1 of a page through a palette, as RGBA bytes."""
    u0, v0, u1, v1 = box
    mode = min((tpage >> 7) & 3, 2)         # 0: 4 bits for each texel, 1: 8, 2 and 3: 16
    u, v = np.arange(u0, u1), np.arange(v0, v1)
    x, y = (tpage & 15) * 64 + (u >> (2 - mode)), ((tpage >> 4) & 1) * 256 + v
    words = np.where(x < VRAM_W, vram[y[:, None], np.minimum(x, VRAM_W - 1)], 0)
    if mode == 2:
        return _colours(words)
    index = words >> ((u & (3, 1)[mode]) * (4, 8)[mode]) & (15, 255)[mode]
    palette, cx, cy = np.zeros(256, "u2"), (clut & 63) * 16, clut >> 6
    if cy < VRAM_H:
        row = vram[cy, cx:cx + 256]
        palette[:len(row)] = row
    return _colours(palette[index])


def from_memory(block, crm):
    """Texels of a room or an object with its textures in a .crm."""
    return functools.partial(page, video_memory(block, crm))


def from_pages(pages):
    """Texels of the Remaster (archives.Pages): the palette's field has the page's number, and there is no
    palette. Its upper bits tell the depth of the first game's texture, and tpage only a column of it."""
    def texels(tpage, clut, box):
        u0, v0, u1, v1 = box
        return _colours(pages.page(clut & 0x1FFF)[v0:v1, u0:u1])
    return texels


@dataclass
class Atlas:
    image: np.ndarray       # (height, width, 4) bytes, the top row first
    boxes: np.ndarray       # for each page: u0, v0, u1, v1 in the page
    places: np.ndarray      # for each page: x, y in the picture

    def texels(self, corners, texture):
        """Texel corners (faces, 3, 2) of faces with page number `texture` as places in the picture, from the top.
        In the middle of the texel, so no face shows a neighbour's texels."""
        return corners - self.boxes[texture, None, :2] + self.places[texture, None] + 0.5

    def uv(self, corners, texture):
        """The same as UVs of the picture, v up."""
        h, w = self.image.shape[:2]
        at = self.texels(corners, texture)
        return np.stack([at[..., 0] / w, 1 - at[..., 1] / h], -1)


def _pack(sizes):
    """Places for the boxes, in rows, highest boxes first: (places, width, height)."""
    width = max(int(sizes[:, 0].max()), math.ceil(math.sqrt(int(sizes.prod(1).sum()))))
    places, x, y, row = np.zeros_like(sizes), 0, 0, 0
    for i in np.lexsort((-sizes[:, 0], -sizes[:, 1])):
        w, h = sizes[i]
        if x + w > width:
            x, y, row = 0, y + row, 0
        places[i] = x, y
        x, row = x + w, max(row, h)
    return places, width, y + row


def build(texels, pages, corners, texture, problems):
    """The picture for `pages`, [(tpage, clut)], of which the faces use `corners`. One that is not there stays clear."""
    boxes = np.zeros((len(pages), 4), int)
    for i in range(len(pages)):
        used = corners[texture == i].reshape(-1, 2)
        boxes[i] = *used.min(0), *(used.max(0) + 1)
    places, width, height = _pack(boxes[:, 2:] - boxes[:, :2])
    image = np.zeros((height, width, 4), "u1")
    for (tpage, clut), box, (x, y) in zip(pages, boxes, places):
        try:
            part = texels(tpage, clut, box)
        except LookupError as e:
            problems.append(str(e))
            continue
        image[y:y + part.shape[0], x:x + part.shape[1]] = part
    return Atlas(image, boxes, places)
