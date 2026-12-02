"""Prepare the registered studio geometry for the CPU portrait renderer."""

import numpy as np
from PIL import Image
from backend.cs2_rays import _library_path


def buffers(folder, meta, images):
    with np.load(folder / "scene.npz") as g:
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
        with np.load(folder / "hair.npz") as hair:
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
        path = folder / (name + ".png")
        if name in images:
            textures.append(images[name])
        elif path.exists():
            with Image.open(path) as im:
                textures.append(np.array(im.convert("RGBA")))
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


def display(linear):
    """Analytic AgX approximation used by three.js r180, MIT; see licenses/THREE-LICENSE.txt."""
    rec2020 = np.array(
        [[0.6274, 0.0691, 0.0164], [0.3293, 0.9195, 0.088], [0.0433, 0.0113, 0.8956]],
        dtype="f",
    )
    inset = np.array(
        [
            [0.856627, 0.137319, 0.111898],
            [0.095121, 0.761242, 0.076799],
            [0.048252, 0.101439, 0.811302],
        ],
        dtype="f",
    )
    outset = np.array(
        [
            [1.127101, -0.14133, -0.14133],
            [-0.110607, 1.157824, -0.110607],
            [-0.016494, -0.016494, 1.251936],
        ],
        dtype="f",
    )
    x = np.clip(
        (np.log2(np.maximum(1e-10, linear[:, :, :3] @ (rec2020 @ inset))) + 12.47393)
        / 16.5,
        0,
        1,
    )
    curve = (
        15.5 * x**6
        - 40.14 * x**5
        + 31.96 * x**4
        - 6.868 * x**3
        + 0.4298 * x * x
        + 0.1191 * x
        - 0.00232
    )
    color = np.clip(np.maximum(0, curve @ outset) ** 2.2 @ np.linalg.inv(rec2020), 0, 1)
    gamma = np.where(
        color < 0.0031308, 12.92 * color, 1.055 * color ** (1 / 2.4) - 0.055
    )
    return Image.fromarray(
        np.round(255 * np.dstack((gamma, linear[:, :, 3]))).astype("uint8")
    )


