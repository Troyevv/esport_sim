"""Shared colour maps and surface landmarks from the approved study."""

from functools import lru_cache
import numpy as np
from PIL import Image
from .anatomy import ROOT, norm, REST

KITS = {
    "sable": ([39, 47, 54], [229, 166, 65], [247, 210, 139], "v"),
    "estuary": ([28, 76, 78], [235, 218, 180], [110, 164, 155], "crew"),
    "ember": ([95, 43, 51], [224, 134, 85], [250, 206, 149], "crew"),
    "fjord": ([33, 56, 99], [81, 188, 202], [201, 235, 231], "polo"),
    "orchid": ([81, 51, 99], [179, 152, 211], [234, 210, 234], "v"),
    "staff-ember": ([70, 45, 52], [224, 134, 85], [250, 206, 149], "jacket"),
    "staff-fjord": ([36, 51, 72], [81, 188, 202], [201, 235, 231], "jacket"),
    "staff-orchid": ([60, 49, 70], [179, 152, 211], [234, 210, 234], "jacket"),
    "staff": ([46, 52, 60], [221, 162, 65], [157, 168, 162], "jacket"),
    "staff-estuary": ([34, 73, 75], [230, 213, 172], [174, 192, 173], "jacket"),
    "polo-estuary": ([37, 78, 81], [228, 209, 165], [168, 187, 171], "polo"),
    "polo-sable": ([48, 54, 57], [231, 167, 68], [221, 200, 153], "polo"),
    "free": ([91, 103, 108], [119, 130, 130], [148, 155, 151], "crew"),
}


KITS.update(
    {
        cut: ([113, 113, 113], [113, 113, 113], [139, 139, 139], cut)
        for cut in ("crew", "v", "polo", "jacket")
    }
)


def clip(a):
    return np.clip(a, 0, 1)


def mix(a, b, t):
    t = np.asarray(t)
    if t.ndim:
        t = t[..., None]
    return a * (1 - t) + b * t


@lru_cache(maxsize=4)
def pigment_atlas(age, sex):
    source = Image.open(ROOT / "assets" / f"atlas-{age}-{sex}.png")
    return 0.60 + np.asarray(source, dtype=np.float32) * (0.67 / 255)


def pigmentation(rest, look):
    x, y, z = rest.T
    u = np.clip((x + 0.096) * 3000, 0, 574)
    v = np.clip((0.138 - y) * 3000, 0, 766)
    ix, iy = u.astype(int), v.astype(int)
    f = (u - ix)[:, None]
    t = (v - iy)[:, None]
    sex = "female" if look["sex"] == "F" else "male"

    def sample(atlas):
        return (1 - t) * ((1 - f) * atlas[iy, ix] + f * atlas[iy, ix + 1]) + t * (
            (1 - f) * atlas[iy + 1, ix] + f * atlas[iy + 1, ix + 1]
        )

    age = clip((look["age"] - 28) / 38)
    layer = mix(
        sample(pigment_atlas("young", sex)), sample(pigment_atlas("old", sex)), age
    )
    # Exclude the eye openings, the side silhouette and the lower neck.
    eye_distance = ((abs(x) - 0.031) / 0.017) ** 2 + ((y - 0.022) / 0.0075) ** 2
    alpha = (
        clip((eye_distance - 0.83) / 0.55)
        * clip((0.077 - abs(x)) / 0.018)
        * clip((z + 0.005) / 0.026)
        * clip((y + 0.090) / 0.015)
    )
    return mix(np.ones_like(layer), layer, 0.81 * alpha)


def anatomical_planes(rest_pixels, world_normals):
    """Derive painter's planes from the subject's own morphed surface."""
    from scipy.spatial import cKDTree

    centers = np.array(
        [
            [0.010, 0.078, 0.044],
            [0.039, 0.074, 0.038],
            [0.061, 0.059, 0.019],
            [0.012, 0.050, 0.047],
            [0.033, 0.049, 0.046],
            [0.055, 0.042, 0.029],
            [0.013, 0.030, 0.047],
            [0.036, 0.032, 0.037],
            [0.055, 0.023, 0.026],
            [0.018, 0.010, 0.043],
            [0.036, 0.011, 0.039],
            [0.055, 0.008, 0.032],
            [0.025, -0.008, 0.049],
            [0.048, -0.003, 0.041],
            [0.065, -0.006, 0.022],
            [0.025, -0.023, 0.046],
            [0.046, -0.023, 0.039],
            [0.066, -0.027, 0.018],
            [0.031, -0.040, 0.042],
            [0.049, -0.040, 0.032],
            [0.059, -0.052, 0.015],
            [0.031, -0.060, 0.045],
            [0.044, -0.061, 0.031],
            [0.014, -0.071, 0.049],
            [0.020, -0.081, 0.040],
            [0.039, -0.074, 0.030],
            [0.005, 0.008, 0.063],
            [0.008, -0.013, 0.066],
            [0.015, -0.017, 0.053],
        ]
    )
    centers = np.vstack([centers, centers * [-1, 1, 1]])
    _, verts = cKDTree(REST[:3931]).query(centers, k=9)
    average = norm(world_normals[verts].mean(1))
    d, i = cKDTree(centers).query(rest_pixels, k=2)
    alpha = clip(0.5 + (d[:, 1] - d[:, 0]) / 0.006)
    return norm(mix(average[i[:, 1]], average[i[:, 0]], alpha))
