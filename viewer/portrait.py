"""A small picture of a character, for a list. It is made here and not by Blender: that would need a window, a camera
and a scene. A few hundred faces take some hundredths of a second.
"""

import numpy as np

SIDE = 96                       # texels
EDGE = 0.06                     # of the picture, that stays empty on each side
LIGHT = 1.5                     # brighter than the model: in a small picture the dark ones are only a spot
TURN, DOWN = -0.42, 0.18        # the camera: how far beside the front, and above it


def _camera():
    """Three rows: right, up, and towards the camera. A model looks along -Y, with Z up."""
    towards = np.array([np.sin(TURN) * np.cos(DOWN), -np.cos(TURN) * np.cos(DOWN), np.sin(DOWN)])
    right = np.cross((0, 0, 1), towards)
    right /= np.linalg.norm(right)
    return np.array([right, np.cross(towards, right), towards])


def draw(points, model, side=SIDE):
    """The faces of a characters.Model with its vertices at `points`: (side, side, 4) bytes, the top row first."""
    out, depth = np.zeros((side, side, 4), "u1"), np.full((side, side), -np.inf)
    if not len(model.faces):
        return out
    seen = (points @ _camera().T)[model.faces]
    low, high = seen[..., :2].min((0, 1)), seen[..., :2].max((0, 1))
    scale = side * (1 - 2 * EDGE) / max((high - low).max(), 1)
    middle = (low + high) / 2
    x, y = (seen[..., 0] - middle[0]) * scale + side / 2, side / 2 - (seen[..., 1] - middle[1]) * scale
    # twice the surface on the screen. Not above 0: the face shows its back, and the game does not draw it
    area = (x[:, 2] - x[:, 0]) * (y[:, 1] - y[:, 0]) - (x[:, 1] - x[:, 0]) * (y[:, 2] - y[:, 0])
    height, width = model.image.shape[:2]
    light = model.colours * (LIGHT / 128)
    for i in np.flatnonzero(area > 1e-9):
        px, py = x[i], y[i]
        left, top = int(max(px.min(), 0)), int(max(py.min(), 0))
        gx, gy = np.meshgrid(np.arange(left, min(int(px.max()) + 1, side)) + 0.5, np.arange(top, min(int(py.max()) + 1, side)) + 0.5)
        # how near each texel is to each corner, all three together 1
        near = np.stack([(px[k] - gx) * (py[j] - gy) - (px[j] - gx) * (py[k] - gy) for j, k in ((1, 2), (2, 0), (0, 1))], -1) / area[i]
        z, uv = near @ seen[i, :, 2], near @ model.uv[i]
        rows, columns = slice(top, top + len(gx)), slice(left, left + gx.shape[1])
        texel = model.image[np.clip(((1 - uv[..., 1]) * height).astype(int), 0, height - 1),
                            np.clip((uv[..., 0] * width).astype(int), 0, width - 1)]
        drawn = (near >= -1e-9).all(-1) & (z > depth[rows, columns]) & (texel[..., 3] > 0)
        depth[rows, columns][drawn] = z[drawn]
        out[rows, columns, :3][drawn] = np.minimum(texel[drawn][:, :3] * light[i], 255)
        out[rows, columns, 3][drawn] = 255
    return out
