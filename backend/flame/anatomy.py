from pathlib import Path
from hashlib import sha256
import numpy as np
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent
BASIS = np.load(ROOT / "assets/identity.npz", allow_pickle=False)
REST, DIRECTIONS, FACES = [BASIS[k] for k in ("v_template", "shapedirs", "faces")]
VERSION = "flame-portrait-1"


def stream(key, channel):
    seed = int.from_bytes(
        sha256(f"{VERSION}/{key}/{channel}".encode()).digest()[:16], "big"
    )
    return np.random.default_rng(seed)


def norm(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def identity(key, age, sex, saved_beta=None, revision=2):
    if not 18 <= age <= 90 or sex not in ("F", "M"):
        raise ValueError("Supported ages 18–90, morphology F or M")
    rng = stream(key, "shape")
    # Anatomical distances expressed as linear measurements of the FLAME
    # surface. Project demographic art direction into the identity space.
    # Individual variation is sampled in all 60 dimensions and overlaps.
    tree = cKDTree(REST[:3931])
    anchors = [
        (
            (0.059, -0.058, 0.009),
            (-0.059, -0.058, 0.009),
            0,
            0.0043,
            0.0020,
        ),  # jaw breadth
        (
            (0, -0.084, 0.037),
            (0, 0.022, 0.053),
            1,
            -0.0033,
            0.0005,
        ),  # lower face length
        (
            (0.032, 0.039, 0.045),
            (0.032, 0.020, 0.038),
            2,
            0.0018,
            0.0000,
        ),  # brow projection
        ((0, -0.011, 0.075), (0, 0.019, 0.054), 2, 0.0016, 0.0012),  # nasal projection
        (
            (0.070, -0.002, 0.018),
            (-0.070, -0.002, 0.018),
            0,
            0.0011,
            -0.0010,
        ),  # bizygomatic width
        ((0, -0.071, 0.055), (0, -0.039, 0.059), 2, 0.0019, -0.0010),  # chin projection
        ((0.024, -0.044, 0.045), (-0.024, -0.044, 0.045), 0, 0.0012, -0.0008),
    ]
    matrix = []
    targets = []
    senior = np.clip((age - 34) / 40, 0, 1.35)
    build = (1 if sex == "M" else -1) * rng.uniform(0.70, 1.25)
    for a, b, axis, ds, da in anchors:
        i, j = tree.query([a, b])[1]
        row = DIRECTIONS[i, axis] - DIRECTIONS[j, axis]
        scale = max(np.linalg.norm(row), 0.0005)
        matrix.append(row / scale)
        targets.append((ds * build + da * senior) / scale)
    A = np.array(matrix)
    beta = np.clip(
        rng.normal(0, 1.16, 60)
        + A.T @ np.linalg.solve(A @ A.T + 0.35 * np.eye(len(A)), targets),
        -2.9,
        2.9,
    )
    if revision >= 2 and saved_beta is None:
        # Project independently seeded regional measurements onto the existing
        # 60 FLAME directions. Ridge regularisation limits interactions where
        # the compact basis cannot satisfy two measurements independently.
        regions = [
            ("alar-width", (0.016, -0.020, 0.050), (-0.016, -0.020, 0.050), 0, 0.0036),
            ("nasal-length", (0, -0.011, 0.075), (0, 0.030, 0.049), 1, 0.0038),
            ("nasal-depth", (0, -0.011, 0.075), (0.022, -0.021, 0.048), 2, 0.0042),
            ("jaw-angle", (0.058, -0.053, 0.009), (-0.058, -0.053, 0.009), 0, 0.0078),
            (
                "cheek-breadth",
                (0.066, -0.002, 0.021),
                (-0.066, -0.002, 0.021),
                0,
                0.0057,
            ),
            ("cheek-depth", (0.047, 0.000, 0.039), (0.047, -0.034, 0.037), 2, 0.0038),
            ("chin-length", (0, -0.079, 0.042), (0, -0.045, 0.054), 1, 0.0045),
            ("mouth-width", (0.024, -0.045, 0.045), (-0.024, -0.045, 0.045), 0, 0.0048),
            ("lip-height", (0, -0.038, 0.057), (0, -0.052, 0.056), 1, 0.0018),
            ("eye-spacing", (0.031, 0.022, 0.038), (-0.031, 0.022, 0.038), 0, 0.0037),
        ]
        rows = []
        residual = []
        for name, a, b, axis, span in regions:
            i, j = tree.query([a, b])[1]
            row = DIRECTIONS[i, axis] - DIRECTIONS[j, axis]
            scale = max(np.linalg.norm(row), 0.0005)
            rows.append(row / scale)
            residual.append(span * stream(key, name).uniform(-1, 1) / scale)
        measure = np.array(rows)
        beta = np.clip(
            beta
            + measure.T
            @ np.linalg.solve(measure @ measure.T + 0.48 * np.eye(len(rows)), residual),
            -3.1,
            3.1,
        )
    if saved_beta is not None:
        beta = np.asarray(saved_beta, dtype=float)
    vertices = REST + np.einsum(
        "ijk,k->ij", DIRECTIONS, beta.astype("f"), optimize=False
    )
    # Additional authored continuous soft-tissue ageing; no hair dependence.
    x, y, z = REST.T
    front = np.clip((z + 0.005) / 0.035, 0, 1)
    for cx, cy, sx, sy, dy, dz in [
        (0.044, -0.012, 0.024, 0.026, -0.0058, -0.0020),
        (0.050, -0.051, 0.019, 0.019, -0.0050, 0.0028),
        (0.032, 0.012, 0.017, 0.006, -0.0018, 0.0014),
        (0.016, -0.043, 0.013, 0.011, 0.0006, -0.0016),
        (0.001, -0.012, 0.011, 0.012, -0.0018, 0.0009),
    ]:
        fall = (
            front * np.exp(-(((abs(x) - cx) / sx) ** 2) - ((y - cy) / sy) ** 2) * senior
        )
        fall[3931:] = 0
        vertices[:, 1] += dy * fall
        vertices[:, 2] += dz * fall
    if revision >= 2:
        # Loss of midface fullness, orbital hollowing, jowls and lip volume.
        # Tapers out before the eyeballs, ears and garment neckline.
        ageing = senior * stream(key, "soft-tissue-age").uniform(0.82, 1.18)
        for cx, cy, sx, sy, dy, dz in [
            (0.050, -0.002, 0.025, 0.014, -0.0026, -0.0032),
            (0.033, 0.009, 0.014, 0.006, -0.0012, -0.0019),
            (0.055, -0.052, 0.016, 0.018, -0.0038, 0.0018),
            (0.012, -0.048, 0.013, 0.008, 0.00075, -0.0016),
            (0.053, 0.052, 0.018, 0.021, -0.0005, -0.0018),
        ]:
            weight = (
                front
                * np.exp(-(((abs(x) - cx) / sx) ** 2) - ((y - cy) / sy) ** 2)
                * ageing
            )
            vertices[:3931, 1] += dy * weight[:3931]
            vertices[:3931, 2] += dz * weight[:3931]
    return vertices, beta


def look(key, age, sex):
    skin_rng = stream(key, "skin-pigment")
    skin_swatches = np.array(
        [
            [107, 71, 55],
            [139, 91, 67],
            [174, 117, 86],
            [194, 140, 106],
            [205, 151, 121],
            [207, 151, 121],
            [216, 162, 134],
            [161, 111, 85],
        ]
    )
    base = skin_swatches[skin_rng.integers(len(skin_swatches))].astype(float)
    undertone = stream(key, "skin-undertone").uniform(-1, 1)
    base += skin_rng.uniform(-4, 4) + undertone * np.array([3, -1, -5])
    pigment = stream(key, "hair-pigment")
    swatches = np.array(
        [
            [35, 31, 30],
            [48, 34, 29],
            [69, 43, 32],
            [86, 60, 45],
            [107, 77, 54],
            [129, 91, 61],
            [113, 64, 43],
            [150, 124, 91],
        ]
    )
    dark = swatches[
        pigment.choice(
            len(swatches), p=[0.17, 0.20, 0.16, 0.13, 0.11, 0.08, 0.08, 0.07]
        )
    ]
    gray = np.clip((age - stream(key, "grey-onset").uniform(34, 54)) / 38, 0, 0.92)
    color = dark * (1 - gray) + np.array([164, 157, 148]) * gray
    irises = np.array(
        [
            [68, 50, 37],
            [98, 90, 58],
            [71, 88, 91],
            [59, 42, 32],
            [81, 94, 71],
            [101, 73, 46],
        ]
    )
    return dict(
        skin=base,
        hair=color,
        style="crop",
        brow=dark * 0.78 + color * 0.22,
        iris=irises[stream(key, "iris-colour").integers(len(irises))],
        glasses=bool(stream(key, "glasses").random() < (0.15 if age < 42 else 0.38)),
        width=stream(key, "shoulders").uniform(0.181, 0.244)
        * (1.04 if sex == "M" else 0.95),
        age=age,
        sex=sex,
    )


EXPRESSION = np.load(ROOT / "assets/expression.npz", allow_pickle=False)["directions"]


def portrait_expression(vertices, key, *, native=False):
    """A relaxed mouth and individual expression, independent of identity beta."""
    rng = stream(key, "expression")
    smile = stream(key, "mouth-rest").uniform(-0.0012, 0.0014)
    lift = stream(key, "brow-rest").uniform(-0.0013, 0.0013)
    constraints = []
    for side in (-1, 1):
        constraints.extend(
            [
                ((side * 0.026, -0.045, 0.043), 1, smile * (1 + 0.13 * side)),
                ((side * 0.026, -0.045, 0.043), 0, smile * 0.36 * side),
                ((side * 0.031, 0.0265, 0.038), 1, -rng.uniform(0.0003, 0.0011)),
                ((side * 0.031, 0.017, 0.038), 1, rng.uniform(0, 0.00045)),
                ((side * 0.029, 0.041, 0.046), 1, lift * (1 + 0.21 * side)),
                ((side * 0.007, -0.043, 0.057), 1, -0.00065),
                ((side * 0.007, -0.046, 0.057), 1, 0.0009),
                ((side * 0.017, -0.023, 0.049), 1, 0),
            ]
        )
    tree = cKDTree(REST[:3931])
    rows = []
    target = []
    for position, axis, value in constraints:
        idx = tree.query(position)[1]
        rows.append(EXPRESSION[idx, axis])
        target.append(value)
    A = np.asarray(rows)
    gamma = np.clip(
        A.T @ np.linalg.solve(A @ A.T + 8e-7 * np.eye(len(A)), target), -2.1, 2.1
    )
    if native:
        from backend import _portrait_native
        return _portrait_native.blend(vertices, EXPRESSION, gamma)
    return vertices + np.einsum(
        "ijk,k->ij", EXPRESSION, gamma.astype("f"), optimize=False
    )
