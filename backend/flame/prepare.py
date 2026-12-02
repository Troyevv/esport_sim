"""Prepare render data without altering the saved FLAME identity model."""

import hashlib, json
from functools import lru_cache
import numpy as np
from scipy.spatial import cKDTree
from PIL import Image, ImageDraw, ImageFont
import cv2
from .anatomy import (
    REST,
    FACES,
    ROOT,
    identity,
    look,
    portrait_expression,
    stream,
    norm,
)
from .follicles import scalp_field, beard_field, grow
from .styling import details, CLOSE
from .geometry import Scene, add_head, add_kit, add_glasses
from .painting import KITS, pigmentation, anatomical_planes

GROOM = {
    "part": ("culturalibre_hair_02", "short03"),
    "taper": ("short01", "short04"),
    "crop": ("short04", "short01"),
    "wave": ("short02", "short03"),
    "curl": ("afro01",),
    "sweep": (
        "toigo_curled_under_bob",
        "toigo_inverted_bob_with_bangs",
        "sonntag78_junglebook_hair",
    ),
    "bob": ("bob02", "culturalibre_hair_01", "toigo_curled_under_bob"),
    "bun": ("ponytail01", "rehmanpolanski_hair_bun_brown", "braid01"),
    "recede": ("short04",),
}


@lru_cache(maxsize=4)
def pigment_field(sex, age):
    # The rest-space atlas and its mask are fixed. Blend its two endpoints per person.
    yy, xx = np.mgrid[:768, :576]
    points = np.column_stack(
        (xx.ravel() / 3000 - 0.096, 0.138 - yy.ravel() / 3000, np.full(xx.size, 0.059))
    )
    return (
        pigmentation(points, {"sex": sex, "age": age}).reshape(768, 576, 3).astype("f")
    )


def texture_files(out, l, key, base, textures=None):
    w, h = 576, 768
    x = np.arange(w, dtype="f")[None, :] / 3000 - 0.096
    y = 0.138 - np.arange(h, dtype="f")[:, None] / 3000
    ax = abs(x)
    age_mix = float(np.clip((l["age"] - 28) / 38, 0, 1))
    young = pigment_field(l["sex"], 28)
    pigment = young + age_mix * (pigment_field(l["sex"], 66) - young)
    rgb = (
        (1 + (pigment - 1) * (1.18 + 0.28 * np.clip((l["age"] - 32) / 38, 0, 1)))
        * l["skin"]
    ).astype("f")

    def output(name, image):
        if textures is None:
            image.save(out / (name + ".png"))
        else:
            textures[name] = np.asarray(image.convert("RGBA"))

    def zone(x0, y0, dx, dy):
        return np.exp(-(((ax - x0) / dx) ** 2) - ((y - y0) / dy) ** 2)

    def paint(col, a):
        nonlocal rgb
        alpha = np.asarray(a, dtype="f")[..., None]
        rgb += (np.asarray(col, dtype="f") - rgb) * alpha

    paint(
        l["skin"] * [1.055, 0.81, 0.82],
        0.37 * l["flush"] * zone(0.048, -0.005, 0.028, 0.023)
        + 0.22 * zone(0.003, -0.012, 0.012, 0.01),
    )
    paint(l["skin"] * [0.75, 0.66, 0.61], 0.46 * zone(0.030, 0.028, 0.019, 0.008))
    # Upper and lower vermilion follow their separate natural edges. Values
    # go to zero before the corners, preserving their individual topography.
    xs = [0, 0.007, 0.014, 0.020, 0.024, 0.027]
    hi = np.interp(ax, xs, [-0.038, -0.0369, -0.0384, -0.0408, -0.0445, -0.046])
    lo = np.interp(ax, xs, [-0.054, -0.054, -0.0521, -0.0500, -0.0470, -0.046])
    mid = np.interp(ax, xs, [-0.0445, -0.0443, -0.0447, -0.0455, -0.046, -0.046])
    sat = lambda n: np.clip(n, 0, 1)
    lip = (
        sat((hi - y + 0.0005) / 0.0016)
        * sat((y - lo + 0.0006) / 0.0018)
        * sat((0.0268 - ax) / 0.003)
    )
    paint(l["skin"] * [0.99, 0.71, 0.72] + [2, 0, 0], lip * 0.73)
    paint(l["skin"] * [0.65, 0.44, 0.44], lip * sat((y - mid) / 0.0025) * 0.5)
    paint(
        l["skin"] * [0.42, 0.25, 0.26],
        lip * np.exp(-(((y - mid) / 0.00065) ** 2)) * 0.58,
    )
    paint(
        l["skin"] * [1.13, 0.84, 0.81], lip * zone(0.005, -0.049, 0.012, 0.0015) * 0.42
    )
    if l["sex"] == "M":
        shadow = zone(0.047, -0.050, 0.024, 0.024) + 0.43 * zone(
            0.011, -0.032, 0.015, 0.005
        )
        paint(l["skin"] * [0.81, 0.81, 0.78], 0.19 * sat(shadow) * (1 - lip))
    age = np.clip((l["age"] - 32) / 44 * l["exposure"], 0, 1.24)
    # Compression folds turn with the orbital rim and begin behind the alae.
    line = lambda c, w: np.exp(-(((y - c) / w) ** 2))
    orbit = 0.0085 + 0.003 * ((ax - 0.031) / 0.016) ** 2
    bag = np.exp(-(((ax - 0.032) / 0.013) ** 4))
    fold = 0.017 + np.clip((-0.020 - y) / 0.044, 0, 1) * 0.018
    naso = (
        np.exp(-(((ax - fold) / 0.0017) ** 2))
        * sat((-0.018 - y) / 0.011)
        * sat((y + 0.064) / 0.018)
    )
    creases = 0.31 * naso + 0.23 * bag * line(orbit, 0.00115)
    for j in (0, 1, 2):
        cy = (
            0.060
            + 0.008 * j
            + 0.0016 * np.cos(x * 72 + j * 0.4)
            + 0.002 * (ax / 0.045) ** 2
        )
        creases += 0.13 * np.exp(-((x / 0.051) ** 6)) * line(cy, 0.00078)
    wing = sat((ax - 0.043) / 0.005) * sat((0.067 - ax) / 0.013)
    for slope in (-0.4, 0.05, 0.43):
        creases += 0.17 * wing * line(0.021 + (ax - 0.044) * slope, 0.0007)
    paint(l["skin"] * [0.43, 0.33, 0.32], np.clip(age * creases * 1.62, 0, 1))
    relief = (
        0.59
        - 0.63 * age * creases
        + 0.12 * lip
        - 0.14 * lip * np.exp(-(((y - mid) / 0.0009) ** 2))
    )
    output("relief", Image.fromarray(np.uint8(np.clip(relief, 0, 1) * 255)))
    paint(
        l["skin"] * [1.13, 1.07, 1.02], age * 0.18 * bag * line(orbit - 0.0014, 0.0013)
    )
    paint(l["skin"] * [0.54, 0.38, 0.34], 0.44 * zone(0.0115, -0.0215, 0.005, 0.0022))
    # Root mass softens the edges of the individually modelled brow hairs.
    brow_y = np.interp(
        ax,
        [0.012, 0.016, 0.026, 0.037, 0.045, 0.052, 0.057],
        [0.036, 0.038, 0.041, 0.043, 0.042, 0.039, 0.037],
    )
    taper = sat((ax - 0.012) / 0.007) * sat((0.056 - ax) / 0.012)
    radius = (0.0027 if l["sex"] == "M" else 0.0021) * (0.58 + 0.42 * taper)
    paint(l["brow"] * 0.79, np.exp(-(((y - brow_y) / radius) ** 2)) * 0.55 * taper)
    lid_y = np.interp(
        ax,
        [0.017, 0.022, 0.028, 0.033, 0.039, 0.045],
        [0.020, 0.023, 0.0255, 0.0265, 0.025, 0.022],
    )
    lid_span = sat((ax - 0.017) / 0.004) * sat((0.0465 - ax) / 0.005)
    paint(
        l["skin"] * [0.57, 0.46, 0.44],
        0.32 * lid_span * np.exp(-(((y - lid_y - 0.0038) / 0.00115) ** 2)),
    )
    # Stable variation in albedo at skin, pore and capillary scale. Features
    # follow rest UVs through expression and transfer, including an asymmetric
    # distribution of tiny pigment spots over the bridge and cheekbones.
    skin_rng = stream(key, "complexion")
    coarse = cv2.resize(
        skin_rng.normal(0, 1, (42, 31)).astype("f"),
        (w, h),
        interpolation=cv2.INTER_CUBIC,
    )
    grain = skin_rng.normal(0, 1, (h, w)).astype("f")
    pores = cv2.GaussianBlur(grain, (0, 0), 0.68)
    tissue = zone(0.042, -0.004, 0.027, 0.028) + 0.4 * zone(0, -0.013, 0.012, 0.015)
    rgb += (coarse * (1.3 + 1.4 * tissue))[..., None] * np.array([1.1, 0.54, 0.36])
    rgb += (3.8 * pores + 1.7 * grain)[..., None]
    spots = np.zeros((h, w), dtype="f")
    for _ in range(skin_rng.integers(70, 260)):
        px, py = skin_rng.integers(w), skin_rng.integers(h)
        if skin_rng.random() < min(1, tissue[py, px]):
            cv2.circle(
                spots,
                (px, py),
                int(skin_rng.integers(1, 4)),
                float(skin_rng.uniform(0.09, 0.26)),
                -1,
            )
    paint(l["skin"] * [0.64, 0.49, 0.41], cv2.GaussianBlur(spots, (3, 3), 0.65))
    lip_grain = np.sin(2200 * x + 5 * np.sin(380 * x) + 100 * y)
    rgb += (lip * lip_grain * 2.0)[..., None]
    # Local oil distribution, desaturated temples and warm vascular zones.
    oil = 0.25 * zone(0.004, 0.006, 0.014, 0.038) + 0.12 * zone(
        0.008, 0.060, 0.036, 0.025
    )
    roughness = np.clip(0.77 - oil - 0.22 * lip + 0.025 * coarse, 0.35, 0.89)
    output("roughness", Image.fromarray(np.uint8(255 * roughness)))
    sun = np.clip(tissue + 0.32 * zone(0.042, 0.061, 0.036, 0.041), 0, 1)
    flecks = np.maximum(0, coarse - 0.70) * sun * age
    paint(l["skin"] * [0.63, 0.47, 0.35], np.clip(0.19 * flecks, 0, 0.32))
    paint(
        l["skin"] * [1.05, 0.86, 0.81], 0.11 * age * zone(0.015, -0.015, 0.018, 0.014)
    )
    rgb += l["texture"] * (3.4 * pores + 1.6 * grain)[..., None]
    output("skin", Image.fromarray(np.uint8(np.clip(rgb, 0, 255))))
    output("lips", Image.fromarray(np.uint8(lip * 255)))
    # Planar, rest-space corneal projection. The pupil sits partially under
    # the upper eyelid. Fine fibres are confined between the limbus and pupil.
    s = 256
    v, u = np.mgrid[:s, :s]
    u = (u / (s - 1) - 0.5) * 0.033
    v = (0.5 - v / (s - 1)) * 0.033
    rng = stream(key, "studio-gaze")
    # The sitter looks near the lens, even when the camera is off-axis.
    camera_x = l.get(
        "camera_x",
        0.018 + 0.135 * np.sin(int(hashlib.sha256(base.tobytes()).hexdigest()[:4], 16)),
    )
    dx = 0.013 * camera_x / 0.95 + l["gaze_x"]
    dy = -0.00012 + l["gaze_y"]
    angle = np.arctan2(v - dy, u - dx)
    r = np.hypot(u - dx, v - dy) / rng.uniform(0.00555, 0.00625)
    iris = l["iris"] * 0.79 + [2, 1, 0]
    fibre = (
        np.sin(69 * angle + np.sin(13 * angle) + 3 * r)
        + 0.6 * np.sin(103 * angle + 2 * r)
    ) * 0.10
    c = np.broadcast_to([197.0, 188.0, 179.0], (s, s, 3)).copy()

    def blend(a, b, t):
        return a * (1 - t[..., None]) + b * t[..., None]

    c *= (1 - 0.23 * sat((v + 0.0005) / 0.006) - 0.06 * sat((abs(u) - 0.005) / 0.009))[
        ..., None
    ]
    c = blend(c, [38, 35, 31], sat((1.08 - r) / 0.12))
    c = blend(
        c,
        iris
        * (1 + fibre[..., None])
        * (0.77 + 0.21 * sat((r - 0.35) / 0.40))[..., None],
        sat((0.95 - r) / 0.09),
    )
    c = blend(c, [30, 24, 22], sat((rng.uniform(0.37, 0.47) - r) / 0.08))
    # One soft reflection of the studio window, partially occluded by the lid.
    glint = np.exp(
        -(((u - dx + 0.0019) / 0.00086) ** 2 + ((v - dy - 0.0017) / 0.00066) ** 2)
    )
    c = blend(c, [236, 232, 220], 0.75 * glint)
    output("eyes", Image.fromarray(np.uint8(np.clip(c, 0, 255))))


def add_features(scene, v, l, key):
    tree = cKDTree(REST[:3931])
    rng = stream(key, "eyelid-brush")

    def track(points):
        d, i = tree.query(points, k=5)
        w = (d + 0.00035) ** -3
        w /= w.sum(1, keepdims=True)
        return points + np.sum(w[:, :, None] * (v[i] - REST[i]), axis=1)

    def lines(points, radii, mat):
        # Tessellate all equal-length fibres together, preserving per-hair triangle order.
        count, length, _ = points.shape
        angle = np.arange(5) * (2 * np.pi / 5)
        direction = norm(np.gradient(points, axis=1))
        left = norm(np.cross(direction, [0.0, 0.0, 1.0]))
        normal = norm(np.cross(direction, left))
        fade = 0.07 + 0.93 * np.sin(np.linspace(0, np.pi, length)) ** 0.6
        rings = (
            left[:, :, None, :] * np.cos(angle)[None, None, :, None]
            + normal[:, :, None, :] * np.sin(angle)[None, None, :, None]
        )
        rings = (
            points[:, :, None, :]
            + radii[:, None, None, None] * fade[None, :, None, None] * rings
        )
        idx = np.arange(count * length * 5).reshape(count, length, 5)
        top, bottom = idx[:, :-1], idx[:, 1:]
        right, diag = np.roll(top, -1, 2), np.roll(bottom, -1, 2)
        faces = np.stack(
            (np.stack((top, bottom, right), -1), np.stack((right, bottom, diag), -1)), 3
        )
        scene.mesh(rings, faces, mat)

    def line(points, r, mat):
        lines(points[None], np.array([r]), mat)

    for side in (-1, 1):
        x = np.linspace(0.018, 0.044, 30)
        y = np.interp(
            x,
            [0.018, 0.021, 0.026, 0.032, 0.038, 0.042, 0.044],
            [0.0197, 0.0225, 0.0250, 0.0261, 0.0254, 0.0233, 0.0216],
        )
        z = np.interp(
            x,
            [0.018, 0.024, 0.032, 0.038, 0.044],
            [0.0361, 0.0371, 0.0377, 0.0366, 0.0308],
        )
        upper = track(np.c_[side * x, y, z + 0.00040])
        line(upper, 0.00047, 11)
        lower = track(
            np.c_[
                side * x,
                np.interp(
                    x,
                    [0.018, 0.026, 0.032, 0.039, 0.044],
                    [0.0191, 0.0173, 0.0170, 0.0182, 0.0214],
                ),
                z + 0.0003,
            ]
        )
        line(lower, 0.00024, 12)
        for j in range(5, 28):
            root = upper[j]
            t = np.linspace(0, 1, 6)
            length = rng.uniform(0.0010, 0.0022) * (1 + 0.37 * (j / 28))
            line(
                root
                + np.c_[
                    side * length * 0.55 * t,
                    length * (t * t - 0.24 * t),
                    length * 0.77 * t,
                ],
                0.00018,
                11,
            )
        # Brow groups follow the bony arch instead of a single solid decal.
        t = np.linspace(0, 1, 32)

        def guide(q):
            x = 0.014 + 0.040 * q
            y = np.interp(
                q, [0, 0.24, 0.58, 0.76, 1], [0.036, 0.039, 0.042, 0.041, 0.035]
            )
            z = np.interp(
                q, [0, 0.25, 0.57, 0.77, 1], [0.047, 0.0468, 0.043, 0.039, 0.0276]
            )
            return np.stack([side * x, y, z], -1)

        # Each row consumes the same three consecutive RNG draws as the saved recipe.
        values = rng.uniform(
            [0.005, -0.0028, 0.00015], [0.974, 0.0016, 0.00034], (155, 3)
        )
        u = values[:, 0:1]
        t = np.linspace(0, 1, 6)[None, :]
        p = guide(u + t * 0.033)
        p[:, :, 1] += (values[:, 1:2] + t * (0.0036 - 0.0033 * u)) * np.sin(
            np.pi * u
        ) ** 0.38
        p[:, :, 2] += 0.0007 + 0.00045 * np.sin(np.pi * t)
        lines(track(p.reshape(-1, 3)).reshape(p.shape), values[:, 2], 13)
        # Small number of interlocking masses beneath the fine hairs.
        for j in range(5):
            t = np.linspace(0.02, 0.98, 38)
            p = guide(t)
            p[:, 1] += (j - 2) * 0.00052 * np.sin(t * np.pi)
            p[:, 2] += 0.0004
            line(track(p), 0.00052, 13)


@lru_cache(maxsize=3)
def groom_source(groom):
    with Image.open(ROOT / "grooms" / (groom + ".png")) as image:
        texture = np.array(image.convert("RGBA"))
    with np.load(ROOT / "grooms" / (groom + ".npz"), allow_pickle=False) as data:
        return texture, {k: data[k] for k in ("v", "f", "uv")}


def attach_groom(out, scene, v, l, key, textures=None, geometry=None):
    fit = stream(key, "haircut")
    groom = l["cut"]
    texture, gr = groom_source(groom)
    if textures is None:
        Image.fromarray(texture).save(out / "groom.png", compress_level=1)
    else:
        textures["groom"] = texture
    p = gr["v"].copy()
    # Keep the scalp registration, vary the sweep and fall of the free ends.
    handedness = fit.choice([-1, 1])
    p[:, 0] *= handedness
    faces_hair = gr["f"] if handedness > 0 else gr["f"][:, ::-1]
    if groom == "afro01":
        # The source has 340 crossing flyaway quads. Feather their alpha to
        # keep the irregular silhouette without printing their edges on the cap.
        flyaways = gr["uv"][:, 1] > 0.66
        scalp_card_alpha = 1.0 - 0.88 * flyaways
    else:
        scalp_card_alpha = np.ones(len(p))
    p[:, 1] += np.maximum(0, -p[:, 1]) * fit.uniform(-0.16, 0.25)
    if groom == "afro01":
        volume = fit.uniform(0.68, 1.02)
        p[:, 1] -= (1.0 - volume) * np.maximum(0, p[:, 1] - 0.087)
        p[:, 0] *= 0.95 + 0.05 * volume
    if groom in ("short03", "bob02"):
        fringe = np.clip((p[:, 2] - 0.010) / 0.041, 0, 1) * np.clip(
            (0.114 - p[:, 1]) / 0.043, 0, 1
        )
        p[:, 1] += fringe * fit.uniform(0.0005, 0.014)
    p[:, 0] += np.maximum(0, p[:, 1] - 0.055) * fit.uniform(-0.05, 0.05)
    # Seat the cap against the temples, giving free hair independent lift.
    sweep = np.clip((p[:, 1] - 0.039) / 0.091, 0, 1)
    p[:, 0] += l["part"] * 0.44 * sweep
    p[:, 1] += (l["volume"] - 1) * 0.040 * sweep
    front = np.clip((p[:, 2] + 0.025) / 0.076, 0, 1)
    root_band = np.exp(-(((p[:, 1] - 0.078) / 0.034) ** 2))
    p[:, 0] *= 1 - 0.024 * root_band
    p[:, 2] -= 0.0028 * root_band * front
    tree = cKDTree(REST[:3931])
    dist, idx = tree.query(p, k=12)
    w = (dist + 0.006) ** -2
    w /= w.sum(1, keepdims=True)
    posed = p + np.sum(w[:, :, None] * (v[idx] - REST[idx]), axis=1)
    # Preserve the receding hairline above the temples.
    scalp = scalp_card_alpha
    if groom in (
        "short01",
        "short04",
        "culturalibre_hair_02",
        "ponytail01",
        "rehmanpolanski_hair_bun_brown",
    ):
        scalp = scalp * (1 - front * root_band * 0.80 * (1 - scalp_field(p, l)))
    if l["style"] == "recede" and l.get("legacy"):
        scalp = np.clip(
            (abs(p[:, 0]) - 0.055) / 0.014 + (-0.044 - p[:, 2]) / 0.045, 0, 1
        )
    from .locks import add_locks

    add_locks(scene, posed, faces_hair, gr["uv"], scalp, groom, key)
    hair = dict(v=posed, f=faces_hair, uv=gr["uv"], density=scalp)
    if geometry is None:
        np.savez(out / "hair.npz", **hair)
    else:
        geometry["hair"] = hair


def prepare(
    out,
    key,
    age,
    sex,
    kit,
    spec=None,
    anatomy=None,
    *,
    native=False,
    textures=None,
    geometry=None,
    legacy_identity=None,
):
    out.mkdir(parents=True, exist_ok=True)
    l = look(key, age, sex)
    if spec is not None:
        l = spec["look"].copy()
        for field in ("skin", "hair", "brow", "iris"):
            l[field] = np.array(l[field])
    if "cut" not in l:
        legacy_cut = (
            str(stream(key, "haircut").choice(GROOM[l["style"]])) if spec else None
        )
        l.update(details(key, age, sex, l["hair"], legacy_cut=legacy_cut))
        if spec:
            l.update(legacy=True, beard="clean")
    revision = spec.get("anatomy_revision", 1) if spec else 2
    if anatomy is not None and anatomy.is_file():
        with np.load(anatomy, allow_pickle=False) as stored:
            base, beta, v = (stored[k] for k in ("base", "beta", "posed"))
    else:
        if legacy_identity is not None:
            # Recover exact fingerprints for an archived recipe even if the player
            # moved only the SQLite save and left the original disk cache behind.
            base, beta = legacy_identity
        elif native and spec is not None and "camera_x" in l:
            from backend import _portrait_native

            beta = np.asarray(spec["beta"], dtype=float)
            ageing = (
                stream(key, "soft-tissue-age").uniform(0.82, 1.18)
                if revision >= 2
                else 0
            )
            from .anatomy import DIRECTIONS

            base = _portrait_native.shape(REST, DIRECTIONS, beta, age, ageing)
        else:
            base, beta = identity(
                key, age, sex, spec["beta"] if spec else None, revision
            )
        v = portrait_expression(base, key, native=native and legacy_identity is None)
        if anatomy is not None:
            np.savez_compressed(
                out / "geometry.npz",
                base=base,
                beta=beta,
                posed=v,
                **({"camera_x": l["camera_x"]} if "camera_x" in l else {}),
            )
    scene = Scene()
    add_head(scene, v, KITS[kit][3], l.get("fit"))
    add_kit(scene, v, l, KITS[kit][3])
    add_features(scene, v, l, key)
    if l["glasses"]:
        add_glasses(scene, v)
    groom = l["cut"]
    grow(scene, v, l, key, scalp=True)
    if groom not in CLOSE:
        attach_groom(out, scene, v, l, key, textures, geometry)
    if l["beard"] != "clean":
        grow(scene, v, l, key, scalp=False)
    points, faces, mat, rest, tones = scene.pack()
    texture_files(out, l, key, base, textures)
    if textures is None:
        cloth_map(out, kit)
    else:
        textures["cloth"], textures["drape"] = cloth_textures(kit)
    tri = v[FACES]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    vn = np.zeros_like(v)
    for corner in FACES.T:
        np.add.at(vn, corner, n)
    vn = norm(vn)
    lighting = np.full(len(points), 0.65, dtype="f")
    skin = np.unique(faces[mat == 0])
    planar = anatomical_planes(rest[skin], vn)
    # Orient anatomical regions against the same world-space key as Cycles.
    lighting[skin] = np.clip(
        (planar @ np.array([-0.56, 0.53, 0.63]) + 0.65) / 1.65, 0, 1
    )
    body = dict(
        v=points,
        f=faces,
        mat=mat,
        rest=rest,
        tones=tones,
        planes=lighting,
        scalp=scalp_field(rest, l).astype("f"),
        beard=beard_field(rest, l["beard"]).astype("f"),
    )
    if geometry is None:
        np.savez(out / "scene.npz", **body)
    else:
        geometry["body"] = body
    meta = dict(
        id=key,
        age=age,
        reuse_upper=anatomy is not None and anatomy.is_file(),
        sex=sex,
        kit=kit,
        groom=groom,
        mesh_groom=groom not in CLOSE,
        beard=l["beard"],
        beard_rgb=l["beard_rgb"],
        shoulder_width=l["width"],
        anatomy_revision=revision,
        scalp_tint=(0.81 if groom in CLOSE else 0.61),
        beard_tint={
            "clean": 0,
            "shadow": 0.17,
            "stubble": 0.35,
            "chinstrap": 0.66,
            "moustache_stubble": 0.70,
            "moustache": 0.79,
            "boxed": 0.74,
            "full": 0.84,
            "goatee": 0.76,
        }[l["beard"]]
        * l["density"]
        * 0.65,
        receding=l["style"] == "recede",
        hair_coverage=True,
        glasses=l["glasses"],
        head=hashlib.sha256(base.tobytes()).hexdigest(),
        posed=hashlib.sha256(v.tobytes()).hexdigest(),
        beta=hashlib.sha256(beta.tobytes()).hexdigest(),
        hair=l["hair"].tolist(),
        skin=l["skin"].tolist(),
        brow=l["brow"].tolist(),
        club=KITS[kit],
    )
    if "camera_x" in l:
        meta["camera_x"] = l["camera_x"]
    (out / "meta.json").write_text(json.dumps(meta))
    return meta


def cloth_images(kit):
    pri, sec, trim, cut = KITS[kit]
    yy, xx = np.mgrid[0:768, 0:1024]
    x = (xx / 1023 - 0.5) * 0.60
    y = -0.062 - yy / 767 * 0.45
    c = np.empty((*x.shape, 3))
    c[:] = pri
    if kit in ("sable", "staff", "staff-estuary"):
        pattern = abs(x) > 0.056 + (-y - 0.125) * 1.65
    elif kit == "estuary":
        pattern = abs(y - 0.57 * x + 0.246) < 0.023
    elif kit == "ember":
        pattern = (abs(x) > 0.108) & (abs(x) < 0.137)
    else:
        pattern = np.zeros_like(x, dtype=bool)
    club = "sable" if kit == "staff" else kit.split("-")[-1]
    if club == "fjord":
        pattern = (y + 0.188 < -0.47 * abs(x)) & (y + 0.202 > -0.47 * abs(x))
    if club == "orchid":
        pattern = (abs(x) > 0.120) | (
            (abs(y + 0.199 + 0.30 * x) < 0.0035) & (x < 0.028)
        )
    c[pattern] = sec
    # Darts, jacquard panels and double coverstitch are fixed to the garment UV.
    sleeve = np.clip((abs(x) - 0.095) / 0.045, 0, 1)
    knit = np.cos(xx * 1.8) * np.cos(yy * 1.5) + 0.45 * np.sin((xx + yy) * 0.29)
    chevron = np.cos(340 * (abs(x) - 0.52 * y))
    c *= (1 + 0.032 * knit + 0.061 * sleeve * chevron)[..., None]
    shoulder = abs(x) - 0.059 - (-y - 0.113) * 1.31
    for off in (0, 0.0024):
        stitch = np.exp(-(((shoulder - off) / 0.0006) ** 2)) * (
            0.62 + 0.38 * np.cos(yy * 1.1)
        )
        c += stitch[..., None] * np.array(trim) * 0.26
    seam = abs(x) - (0.143 + (-y - 0.195) * 0.24)
    c *= (
        1 - 0.17 * np.clip(seam / 0.030, 0, 1) - 0.14 * np.exp(-((seam / 0.0015) ** 2))
    )[..., None]
    relief = np.zeros_like(x)
    for shift in (0, 0.025):
        fold = abs(x) - 0.109 - (-y - 0.232) * 0.76 + shift
        relief += np.exp(-((fold / 0.008) ** 2)) * np.clip((-y - 0.19) / 0.06, 0, 1)
        c *= (
            1
            - 0.17
            * np.exp(-((fold / 0.006) ** 2))
            * np.clip((-y - 0.208) / 0.051, 0, 1)
        )[..., None]
    if cut == "polo":
        c[(abs(x) < 0.005) & (y > -0.221)] = np.array(pri) * 0.76
        for cy in (-0.182, -0.204):
            c[(x / 0.0021) ** 2 + ((y - cy) / 0.0025) ** 2 < 1] = trim
    if cut == "jacket":
        c[abs(x) < 0.0018] = [146, 143, 134]
        c[(abs(x) < 0.005) & (y > -0.196) & (y < -0.182)] = trim
    if kit not in ("free", "crew", "v", "polo", "jacket"):
        bx = (x - 0.086) / 0.012
        by = (y + 0.211) / 0.014
        shield = (abs(bx) < 0.80) & (by < 0.64) & (by > -0.98 + abs(bx) * 0.58)
        c[shield] = trim
        c[shield & (abs(bx) < 0.56) & (by < 0.43) & (by > -0.74 + abs(bx) * 0.56)] = pri

    relief += 0.44 * np.exp(-(((abs(x) - (0.07 + (-y - 0.14) * 2.1)) / 0.009) ** 2))
    drape = Image.fromarray(np.uint8(np.clip(0.75 - 0.58 * relief, 0, 1) * 255))
    cloth = Image.fromarray(np.uint8(c.clip(0, 255)))
    if kit not in ("free", "crew", "v", "polo", "jacket"):
        # Embroidered club initials and a compact, legible athletic wordmark.
        draw = ImageDraw.Draw(cloth)
        font = ImageFont.load_default(size=34)
        if cut != "jacket":
            draw.text(
                (507, 302),
                club.upper(),
                font=font,
                anchor="mm",
                fill=tuple(trim),
                stroke_width=1,
                stroke_fill=tuple(pri),
            )
        draw.text(
            (658, 251),
            club[0].upper(),
            anchor="mm",
            font=ImageFont.load_default(size=19),
            fill=tuple(trim),
            stroke_width=1,
            stroke_fill=tuple(pri),
        )
        for i, height in enumerate((6, 11, 16)):
            x0 = 369 + i * 6
            draw.polygon(
                [
                    (x0, 250),
                    (x0 + 4, 250),
                    (x0 + 9, 250 - height),
                    (x0 + 5, 250 - height),
                ],
                fill=tuple(trim),
            )
    return cloth, drape


@lru_cache(maxsize=4)
def cloth_textures(kit):
    return tuple(np.asarray(im.convert("RGBA")) for im in cloth_images(kit))


def cloth_map(out, kit):
    cloth, drape = cloth_images(kit)
    cloth.save(out / "cloth.png")
    drape.save(out / "drape.png")
