"""Generate a fresh comparison portrait without starting Blender or reading its output."""

import argparse
import hashlib
import json
import math
import time
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
import _portrait_study as native
from backend.cs2_rays import _library_path
from backend.flame import anatomy
from .reference import CASES, setup, timed, store_frame


def identity(key, age, sex, saved_beta, revision):
    assert revision == 2
    age_factor = anatomy.stream(key, "soft-tissue-age").uniform(0.82, 1.18)
    return native.shape(
        anatomy.REST, anatomy.DIRECTIONS, saved_beta, age, age_factor
    ), np.asarray(saved_beta)


def expression(base, key):
    rng = anatomy.stream(key, "expression")
    smile = anatomy.stream(key, "mouth-rest").uniform(-0.0012, 0.0014)
    lift = anatomy.stream(key, "brow-rest").uniform(-0.0013, 0.0013)
    tree = cKDTree(anatomy.REST[:3931])
    rows = []
    targets = []
    for side in (-1, 1):
        for x, y, z, axis, target in [
            (0.026, -0.045, 0.043, 1, smile * (1 + 0.13 * side)),
            (0.026, -0.045, 0.043, 0, smile * 0.36 * side),
            (0.031, 0.0265, 0.038, 1, -rng.uniform(0.0003, 0.0011)),
            (0.031, 0.017, 0.038, 1, rng.uniform(0, 0.00045)),
            (0.029, 0.041, 0.046, 1, lift * (1 + 0.21 * side)),
            (0.007, -0.043, 0.057, 1, -0.00065),
            (0.007, -0.046, 0.057, 1, 0.0009),
            (0.017, -0.023, 0.049, 1, 0),
        ]:
            rows.append(anatomy.EXPRESSION[tree.query([side * x, y, z])[1], axis])
            targets.append(target)
    mat = np.array(rows)
    gamma = np.clip(
        mat.T @ np.linalg.solve(mat @ mat.T + 8e-7 * np.eye(len(mat)), targets),
        -2.1,
        2.1,
    )
    return native.blend(base, anatomy.EXPRESSION, gamma)


def legacy_camera(key, age, sex):
    # Released A frames derive the camera from the bit pattern of the NumPy mesh.
    # A numerical change of even one ULP must not rotate a previously approved subject.
    mesh, _ = anatomy.identity(key, age, sex)
    prefix = hashlib.sha256(mesh.tobytes()).hexdigest()[:4]
    return 0.018 + 0.135 * math.sin(int(prefix, 16))


ARCHIVED_HEADS = json.loads(Path(__file__).with_name("archived-heads.json").read_text())


def studio_camera(meta, pid, archived_head=None):
    if "camera_x" in meta:
        return meta["camera_x"]
    # Preserve the view from each existing plate. New identities choose their view
    # directly from a versioned seed so tiny floating-point differences cannot rotate them.
    digest = (
        archived_head
        or hashlib.sha256(("portrait-camera-1/" + pid).encode()).hexdigest()
    )
    return 0.018 + 0.135 * math.sin(int(digest[:4], 16))


def buffers(folder, meta):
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
        if path.exists():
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
    """Analytic AgX approximation used by three.js r180, MIT; see THIRD_PARTY.md."""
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


def candidate(folder, case, workers=2, spp=8, archived_head=None):
    stats = {}
    started = time.perf_counter()
    meta = setup(
        folder,
        case,
        stats,
        {"identity": identity, "portrait_expression": expression},
        camera_x=studio_camera({}, case[1], archived_head),
    )
    camera = studio_camera(meta, case[1], archived_head)
    args = timed(stats, "buffers", buffers, folder, meta)
    raw, uv, stats["embree_build"], stats["trace"] = native.render(
        *args, camera, 448, workers, spp
    )

    def tone():
        display(raw).save(folder / "planes.png")

    timed(stats, "display_png", tone)
    store_frame(folder, folder / "planes.png", uv, stats)
    stats["total"] = time.perf_counter() - started
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--samples", type=int, default=8)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    stats = {}
    for i, case in enumerate(CASES):
        stats[case[0]] = candidate(
            args.out / str(i),
            case,
            args.threads,
            args.samples,
            ARCHIVED_HEADS.get(case[1]),
        )
        print(case[0], stats[case[0]]["total"], flush=True)
        (args.out / "profile.json").write_text(json.dumps(stats, indent=2))
