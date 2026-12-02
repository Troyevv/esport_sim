"""Rest-space growth fields and tapered fibres attached to posed FLAME triangles."""

import numpy as np
from .anatomy import REST, FACES, norm, stream
from .styling import CLOSE


def smooth(a):
    t = np.clip(a, 0, 1)
    return t * t * (3 - 2 * t)


def scalp_field(p, look):
    x, y, z = p.T
    angle = np.abs(np.arctan2(x, z + 0.054))
    edge = np.interp(
        angle,
        [0, 0.36, 0.68, 1.0, 1.26, 1.46, 1.68, 2.1, 3.15],
        [0.090, 0.088, 0.079, 0.053, 0.027, 0.039, 0.037, 0.006, -0.025],
    )
    edge += look["hairline"] + look["temple"] * np.exp(-(((angle - 0.82) / 0.23) ** 2))
    edge -= 0.003 * np.exp(-(((x - look["part"]) / 0.010) ** 2))
    edge += 0.0013 * np.sin(175 * x + 1.3) + 0.0008 * np.sin(320 * x + 47 * z)
    if look["cut"] == "receding_crop":
        edge += 0.025 * np.exp(-(((angle - 0.57) / 0.44) ** 2)) + 0.012 * np.exp(
            -((angle / 0.55) ** 2)
        )
    # Keep the pinna clear and soften the nape boundary above the neck.
    ear = smooth((abs(x) - 0.073) / 0.007) * np.exp(
        -(((y - 0.000) / 0.029) ** 4) - ((z + 0.047) / 0.019) ** 4
    )
    field = smooth((y - edge + 0.003) / 0.008) * (1 - ear)
    if look.get("legacy") and look["style"] == "recede":
        field *= smooth((abs(x) - 0.055) / 0.014 + (-0.044 - z) / 0.045)
    return field


def beard_field(p, style):
    x, y, z = p.T
    ax = abs(x)
    if style == "clean":
        return np.zeros(len(x))
    # Upper/lower lip boundaries and nostrils remain visible at every length.
    top = np.interp(
        ax, [0, 0.006, 0.014, 0.021, 0.027], [-0.038, -0.0368, -0.0384, -0.041, -0.045]
    )
    bottom = np.interp(
        ax, [0, 0.008, 0.015, 0.022, 0.028], [-0.054, -0.054, -0.052, -0.049, -0.045]
    )
    outside = np.maximum(
        smooth((y - top - 0.001) / 0.003), smooth((bottom - y - 0.0012) / 0.003)
    )
    outside = np.maximum(outside, smooth((ax - 0.025) / 0.006))
    moustache = smooth((0.028 - ax) / 0.005) * smooth((y - top + 0.001) / 0.003)
    nose_edge = (
        -0.025 - 0.010 * (ax / 0.028) ** 1.5 - 0.003 * np.exp(-((x / 0.0038) ** 2))
    )
    moustache *= smooth((nose_edge - y) / 0.004)
    lower = smooth((bottom - y - 0.001) / 0.006)
    upper_cheek = np.interp(
        ax,
        [0, 0.020, 0.034, 0.052, 0.065, 0.078],
        [-0.056, -0.055, -0.042, -0.030, -0.016, -0.009],
    )
    cheek = smooth((upper_cheek - y) / 0.012)
    # The tuft follows the convex chin pad. Narrow the growth both below
    # the jaw and beneath the centre of the lower lip.
    pad = np.sqrt((x / 0.026) ** 2 + ((y + 0.073) / 0.019) ** 2)
    soul = np.sqrt((x / 0.009) ** 2 + ((y + 0.0585) / 0.009) ** 2)
    chin = lower * np.maximum(
        smooth((1.10 - pad) / 0.38), 0.72 * smooth((1.04 - soul) / 0.44)
    )
    under = smooth((y + 0.096) / 0.014) * smooth((z + 0.035) / 0.021)
    if style == "moustache":
        field = moustache
    elif style == "goatee":
        field = np.maximum(moustache, chin)
    elif style == "chinstrap":
        field = cheek * smooth((upper_cheek - 0.011 - y) / 0.009)
    elif style == "moustache_stubble":
        field = np.maximum(moustache, 0.27 * cheek)
    else:
        field = np.maximum(moustache, cheek)
    variation = 0.87 + 0.08 * np.sin(180 * x + 95 * y) + 0.05 * np.sin(314 * y - 41 * z)
    return field * outside * under * variation


def grow(scene, vertices, look, key, *, scalp):
    tri = FACES[(FACES < 3931).all(1)]
    rest = REST[tri]
    hairline_only = scalp and look["cut"] not in CLOSE
    field = scalp_field if scalp else beard_field
    arg = look if scalp else look["beard"]
    # Include neighbours of the distribution, then evaluate the exact growth
    # probability at barycentric roots; UV seams never interrupt a beard.
    candidate = (field(rest.mean(1), arg) > 0.005) | (
        field(REST, arg)[tri].max(1) > 0.005
    )
    tri = tri[candidate]
    if not len(tri):
        return
    rest = REST[tri]
    posed = vertices[tri]
    cross = np.cross(posed[:, 1] - posed[:, 0], posed[:, 2] - posed[:, 0])
    area = np.linalg.norm(
        np.cross(rest[:, 1] - rest[:, 0], rest[:, 2] - rest[:, 0]), axis=1
    )
    rng = stream(key, "scalp-follicles" if scalp else "beard-follicles")
    count = int(
        (16000 if scalp else min(12500, max(900, area.sum() * 410000)))
        * look["density"]
    )
    idx = rng.choice(len(tri), count, p=area / area.sum())
    a, b = rng.random((2, count))
    swap = a + b > 1
    a[swap] = 1 - a[swap]
    b[swap] = 1 - b[swap]
    weights = np.stack([1 - a - b, a, b], axis=1)
    rp = np.einsum("ni,nij->nj", weights, rest[idx])
    probability = field(rp, arg)
    if hairline_only:
        probability *= np.clip((0.102 - rp[:, 1]) / 0.022, 0, 1) * np.clip(
            (rp[:, 2] + 0.090) / 0.031, 0, 1
        )
    keep = rng.random(count) < probability
    rp, idx, weights = rp[keep], idx[keep], weights[keep]
    if not len(idx):
        return
    root = np.einsum("ni,nij->nj", weights, posed[idx])
    n = norm(cross[idx])
    n *= np.where(np.sum(n * (root - [0, 0.013, -0.052]), axis=1) > 0, 1, -1)[:, None]
    x, y, z = rp.T
    jitter = rng.normal(0, 0.15, (len(x), 3))
    if scalp:
        direction = (
            np.c_[
                0.65 * np.sign(x - look["part"]),
                -0.75 * np.ones(len(x)),
                -1.2 * np.ones(len(x)),
            ]
            + jitter
        )
        fade = smooth((y - 0.025) / 0.085)
        length = {
            "buzz": 0.0024,
            "crew_fade": 0.009,
            "temple_fade": 0.0052,
            "receding_crop": 0.0038,
        }.get(look["cut"], 0.0033)
        length = length * (0.20 + 0.80 * fade) * look["volume"]
        mat = 14
    else:
        moustache = (y > -0.043) & (abs(x) < 0.029)
        direction = (
            np.c_[
                np.where(moustache, np.tanh(x / 0.006) * 0.94, -x * 6),
                -np.ones(len(x)),
                0.08 * np.ones(len(x)),
            ]
            + jitter
        )
        length = {
            "shadow": 0.0008,
            "stubble": 0.0022,
            "moustache": 0.0060,
            "goatee": 0.008,
            "boxed": 0.0075,
            "full": 0.017,
            "chinstrap": 0.004,
            "moustache_stubble": 0.0056,
        }[look["beard"]]
        length = (
            length
            * (0.45 + 0.55 * probability[keep])
            * look["beard_length"]
            * np.where(moustache, 0.82, 1)
        )
        if look["beard"] == "moustache_stubble":
            length *= np.where(moustache, 1, 0.28)
        mat = 19
    length = length * rng.uniform(0.55, 1.38, len(x))
    tangent = norm(direction - (direction * n).sum(1)[:, None] * n)
    side = norm(np.cross(n, tangent))
    root = root + n * 0.00012
    tip = root + length[:, None] * (0.94 * tangent + 0.24 * n)
    mid = root + length[:, None] * (0.45 * tangent + 0.33 * n)
    width = rng.uniform(0.000105, 0.000255, len(x))[:, None]
    pts = np.stack(
        [
            root - side * width,
            root + side * width,
            mid - side * width * 0.70,
            mid + side * width * 0.70,
            tip,
        ],
        axis=1,
    )
    faces = np.array([[0, 1, 2], [2, 1, 3], [2, 3, 4]])
    tone = rng.choice(3, len(x), p=[0.62, 0.29, 0.09])
    for shade in range(3):
        strands = pts[tone == shade]
        if len(strands):
            scene.mesh(
                strands,
                faces[None] + 5 * np.arange(len(strands))[:, None, None],
                mat + shade,
            )
