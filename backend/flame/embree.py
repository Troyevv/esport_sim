"""Prepare the registered studio geometry for the CPU portrait renderer."""

from functools import lru_cache
import numpy as np
from scipy.ndimage import map_coordinates
from .anatomy import ROOT
from PIL import Image
from backend.cs2_rays import _library_path


def buffers(geometry, meta, images):
    g = geometry["body"]
    p, f, m, rest = [g[k] for k in ("v", "f", "mat", "rest")]
    attr = np.column_stack(
        (
            (rest[:, 0] + 0.096) / 0.192,
            (0.138 - rest[:, 1]) / 0.256,
            np.clip((rest[:, 2] + 0.028) / 0.05, 0, 1),
            g["planes"],
            g["scalp"],
            g["beard"],
            np.ones(len(p)),
        )
    )
    for material in [1, 2, 3, 4, 7, 8]:
        i = np.unique(f[m == material])
        if material >= 3:
            attr[i, 0] = p[i, 0] / 0.6 + 0.5
            attr[i, 1] = -(p[i, 1] + 0.062) / 0.45
        else:
            attr[i, 0] = (rest[i, 0] - np.sign(rest[i, 0]) * 0.0316) / 0.033 + 0.5
            attr[i, 1] = 0.5 - (rest[i, 1] - 0.022) / 0.033
    if meta["mesh_groom"]:
        hair = geometry["hair"]
        size = len(hair["v"])
        attr = np.vstack(
            (
                attr,
                np.column_stack((hair["uv"], np.zeros((size, 4)), hair["density"])),
            )
        )
        f = np.vstack((f, hair["f"] + len(p)))
        p = np.vstack((p, hair["v"]))
        m = np.r_[m, np.full(len(hair["f"]), 18)]
    colors = np.zeros((28, 3))
    skin, hair, brow, beard = [
        np.array(meta[k]) for k in ("skin", "hair", "brow", "beard_rgb")
    ]
    club = meta["club"]
    colors[0] = skin
    colors[4] = np.array(club[0]) * 0.74
    colors[5] = hair * 0.95
    colors[6] = hair * 1.1
    colors[7] = colors[8] = club[1]
    colors[9:14] = [
        (44, 24, 27),
        (68, 66, 61),
        brow * 0.58,
        skin * [0.84, 0.62, 0.61],
        brow * 0.78,
    ]
    strength = 0.63 if hair.mean() > 90 else 0.90
    for i, t in enumerate((0.56, 0.70, 0.87, 1.02)):
        colors[14 + i] = hair * (1 + strength * (t - 1)) + (2 if i > 1 else 0)
    colors[18:22] = [
        hair * 0.34,
        beard * 0.73,
        beard * 1.03,
        beard * 0.74 + [49, 45, 40],
    ]
    colors[22:28] = [
        hair * 0.34,
        hair * 0.71 + 2,
        hair * 1.08 + 6,
        hair * 1.13 + 13,
        hair * 0.74,
        beard * 0.68,
    ]
    textures = []
    for name in (
        "skin",
        "eyes",
        "cloth",
        "groom",
        "lips",
        "roughness",
        "drape",
        "relief",
    ):
        if name in images:
            textures.append(images[name])
        else:
            textures.append(np.zeros((1, 1, 4), np.uint8))
    return (
        str(_library_path()),
        p,
        f,
        m,
        attr.astype("f"),
        textures,
        colors.astype("f"),
        meta["scalp_tint"],
        meta["beard_tint"],
    )


@lru_cache(maxsize=1)
def studio_view():
    with np.load(ROOT / "assets/studio-view.npz", allow_pickle=False) as data:
        return data["rgb"].astype("f")


FILM_KERNEL = np.array([0.09, 0.82, 0.09], dtype="f")


def display(linear):
    """Interpolate the studio's OCIO view in log radiance, preserving transparent alpha."""
    # Reconstruct the film in premultiplied linear light. A narrow separable
    # kernel accounts for the footprint beyond the native pixel's box filter.
    import cv2

    alpha = linear[..., 3:4]
    linear[..., :3] *= alpha
    linear = cv2.sepFilter2D(linear, -1, FILM_KERNEL, FILM_KERNEL)
    np.divide(linear[..., :3], np.maximum(linear[..., 3:4], 1e-8), out=linear[..., :3])
    rgb = np.maximum(linear[..., :3], 0)
    coordinates = np.moveaxis(
        np.minimum(64, np.log1p(rgb * 128) * (64 / np.log1p(4096))), -1, 0
    )
    lut = studio_view()
    out = np.empty(linear.shape, np.uint8)
    for i in range(3):
        values = map_coordinates(
            lut[..., i], coordinates, order=1, mode="nearest", prefilter=False
        )
        out[..., i] = np.rint(255 * np.clip(values, 0, 1))
    out[..., 3] = np.rint(255 * linear[..., 3])
    return Image.fromarray(out)
