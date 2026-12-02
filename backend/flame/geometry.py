import numpy as np
from scipy.spatial import cKDTree
from .anatomy import REST, FACES, norm

SKIN, EYE_L, EYE_R, UNIFORM, COLLAR, HAIR, STRAND, ACCENT, EDGING, MOUTH = range(10)


class Scene:
    def __init__(self):
        self.points = []
        self.vertex_count = 0
        self.indices = []
        self.material = []
        self.rest = []
        self.tones = []

    def mesh(self, points, faces, material, rest=None, tone=0):
        p = np.asarray(points).reshape(-1, 3)
        f = np.asarray(faces).reshape(-1, 3)
        self.indices.append(f + self.vertex_count)
        self.points.append(p)
        self.vertex_count += len(p)
        self.rest.append(p if rest is None else np.asarray(rest).reshape(-1, 3))
        self.material.append(np.broadcast_to(material, len(f)))
        self.tones.append(np.broadcast_to(tone, len(f)))

    def grid(self, p, material, tone=0, wrap=False):
        m, n = p.shape[:2]
        idx = np.arange(m * n).reshape(m, n)
        a = idx[:-1]
        b = idx[1:]
        old = a if wrap else a[:, :-1]
        lower = b if wrap else b[:, :-1]
        right = np.roll(a, -1, 1) if wrap else a[:, 1:]
        diag = np.roll(b, -1, 1) if wrap else b[:, 1:]
        self.mesh(
            p,
            np.stack(
                [np.stack([old, lower, right], -1), np.stack([right, lower, diag], -1)],
                2,
            ),
            material,
            tone=tone,
        )

    def pack(self):
        return tuple(
            np.concatenate(items).astype(dtype)
            for items, dtype in [
                (self.points, "f"),
                (self.indices, "i"),
                (self.material, "i"),
                (self.rest, "f"),
                (self.tones, "f"),
            ]
        )


def add_head(scene, v, cut=None, fit=None):
    m = np.where(FACES[:, 0] >= 4477, EYE_L, np.where(FACES[:, 0] >= 3931, EYE_R, SKIN))
    if cut:
        # Clip across the actual triangles: the neck base has long,
        # sparse triangles. Dropping by centroid leaves visible spikes.
        r = np.maximum(1e-6, np.hypot(v[:, 0], v[:, 2] + 0.059))
        front = np.maximum(0, (v[:, 2] + 0.059) / r)
        neckline = -0.097 - 0.039 * front**2 + (0.014 if cut == "jacket" else 0)
        if cut == "v":
            neckline -= 0.010 * front**10
        fit = fit or {}
        neckline += (
            fit.get("collar", 0) * 0.001 + fit.get("tilt", 0) * 0.0007 * v[:, 0] / r
        )
        above = v[:, 1] - neckline + 0.002
        values = above[FACES]
        keep = values.min(1) >= 0
        scene.mesh(v, FACES[keep], m[keep], REST)
        for face in FACES[(~keep) & (values.max(1) > 0)]:
            clipped = []
            rest = []
            for i, j in zip(face, np.roll(face, -1)):
                if above[i] >= 0:
                    clipped.append(v[i])
                    rest.append(REST[i])
                if (above[i] >= 0) != (above[j] >= 0):
                    t = above[i] / (above[i] - above[j])
                    clipped.append(v[i] + (v[j] - v[i]) * t)
                    rest.append(REST[i] + (REST[j] - REST[i]) * t)
            scene.mesh(
                clipped, [[0, i, i + 1] for i in range(1, len(clipped) - 1)], SKIN, rest
            )
    else:
        scene.mesh(v, FACES, m, REST)
    # Dark oral interior behind the parted neutral lips; follows the model.
    idx = cKDTree(REST[:3931]).query([0, -0.045, 0.057])[1]
    center = v[idx] + [0, 0, -0.026]
    t = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    ring = center + np.c_[0.025 * np.cos(t), 0.009 * np.sin(t), t * 0]
    scene.mesh(
        np.vstack([center, ring]),
        [[0, 1 + i, 1 + (i + 1) % 40] for i in range(40)],
        MOUTH,
    )


def add_kit(scene, v, look, cut):
    ang = np.arange(100) * 2 * np.pi / 100
    sn, cs = np.sin(ang), np.cos(ang)
    front = np.maximum(cs, 0)
    # Intersect the morphed neck triangles with the individual collar plane.
    top_y = -0.097 - 0.039 * front**2 + (0.014 if cut == "jacket" else 0)
    if cut == "v":
        top_y -= 0.010 * front**10

    fit = look.get("fit", {})
    top_y += fit.get("collar", 0) * 0.001 + fit.get("tilt", 0) * 0.0007 * sn

    def neck_ring(ys):
        tris = v[FACES[FACES[:, 0] < 3931]]
        pts = []
        for angle, y in zip(ang, ys):
            direction = np.array([np.sin(angle), np.cos(angle)])
            origin = np.array([0, -0.059])
            hits = []
            intersects = (tris[:, :, 1].min(1) <= y) & (tris[:, :, 1].max(1) > y)
            sub = tris[intersects]
            edgepoints = [[] for _ in range(len(sub))]
            for i in range(3):
                a, b = sub[:, i], sub[:, (i + 1) % 3]
                rows = np.where((a[:, 1] > y) != (b[:, 1] > y))[0]
                for j in rows:
                    q = a[j] + (b[j] - a[j]) * (y - a[j, 1]) / (b[j, 1] - a[j, 1])
                    edgepoints[j].append(q[[0, 2]] - origin)
            for pair in edgepoints:
                if len(pair) != 2:
                    continue
                a, b = pair
                qa = a[0] * direction[1] - a[1] * direction[0]
                qb = b[0] * direction[1] - b[1] * direction[0]
                if qa * qb > 0 or abs(qa - qb) < 1e-9:
                    continue
                hit = (a + (b - a) * qa / (qa - qb)) @ direction
                if hit > 0:
                    hits.append(hit)
            r = max(hits, default=0.063) + 0.0018
            pts.append([direction[0] * r, y, origin[1] + direction[1] * r])
        return np.array(pts)

    inner = neck_ring(top_y)
    width = look["width"] * (1 + fit.get("shoulders", 0) * 0.01)
    ring = lambda x, y, z: np.stack(np.broadcast_arrays(x, y, z), -1)
    rim = inner + ring(sn * 0.006, -0.007, cs * 0.006)
    if cut == "jacket":
        rim = inner + ring(sn * 0.007, -0.016, cs * 0.006)
    scene.grid(np.stack([inner, rim]), COLLAR, wrap=True)

    def outer(rx, depth, y):
        return ring(
            sn * rx,
            y + fit.get("height", 0) * 0.001 + sn * fit.get("tilt", 0) * 0.001,
            cs * depth - 0.050,
        )

    rows = [
        rim,
        outer(width * 0.50, 0.083, -0.134 - 0.031 * front),
        outer(width * 0.78, 0.097, -0.149 - 0.061 * front),
        outer(width * 0.96, 0.104, -0.171 - 0.087 * front),
        outer(width * 1.04, 0.110, -0.196 - 0.10 * front),
        outer(width * 1.13, 0.114, -0.306 - 0.052 * front),
        outer(width * 1.19, 0.121, -0.415 + front * 0.005),
    ]
    from scipy.interpolate import PchipInterpolator

    fabric = PchipInterpolator(np.arange(len(rows)), rows, axis=0)(
        np.linspace(0, len(rows) - 1, 37)
    )
    x, y, z = fabric.transpose(2, 0, 1)
    envelope = np.clip((-0.130 - y) / 0.052, 0, 1) * np.clip((z + 0.033) / 0.055, 0, 1)
    delta = np.zeros_like(z)
    for cx, slope, scale, strength in [
        (0.082, 1.62, 0.012, 0.0032),
        (0.116, 0.78, 0.008, 0.0045),
        (0.16, 0.46, 0.009, 0.0051),
    ]:
        d = abs(x) - cx - (-y - 0.194) * slope
        delta += strength * (
            np.exp(-((d / scale) ** 2)) - 0.73 * np.exp(-(((d + 0.010) / scale) ** 2))
        )
    fabric[:, :, 2] += delta * envelope
    scene.grid(fabric, UNIFORM, wrap=True)
    if cut == "polo":
        # Folded collar panels are seated on the garment rings and
        # follow the neckline of the very same morphed character.
        for sign in (-1, 1):
            take = lambda row, i: rows[row][(sign * i) % len(ang)]
            patch = np.array(
                [take(0, 3), take(0, 19), take(1, 18), take(2, 6), take(1, 2)]
            )
            patch[:, 2] += 0.0018
            scene.mesh(patch, [[0, 1, 2], [0, 2, 3], [0, 3, 4]], COLLAR)

    scene.grid(
        np.stack(
            [
                inner + ring(sn * 0.0004, -0.0001, cs * 0.0004),
                inner * 0.72 + rim * 0.28 + ring(sn * 0.0005, 0, cs * 0.0005),
            ]
        ),
        EDGING,
        wrap=True,
    )


FRAME = 10


def add_glasses(scene, v):
    tree = cKDTree(REST[:3931])

    def attached(x, y, z):
        p = np.stack(np.broadcast_arrays(x, y, z), -1)
        distance, indices = tree.query(p, k=12)
        weights = 1 / (distance + 0.003) ** 2
        weights /= weights.sum(axis=-1, keepdims=True)
        return p + np.sum(weights[..., None] * (v[indices] - REST[indices]), axis=-2)

    def tube(path, r):
        d = norm(np.gradient(path, axis=0))
        b = norm(np.cross(d, [0, 0, 1]))
        n = norm(np.cross(d, b))
        a = np.arange(7) * np.pi * 2 / 7
        surface = path[:, None, :] + r * (
            b[:, None, :] * np.cos(a)[None, :, None]
            + n[:, None, :] * np.sin(a)[None, :, None]
        )
        scene.grid(surface, FRAME, wrap=True)

    for side in (-1, 1):
        t = np.linspace(0, 2 * np.pi, 74)
        c = np.cos(t)
        s = np.sin(t)
        x = 0.032 + 0.024 * np.sign(c) * abs(c) ** 0.72
        y = 0.021 + 0.0145 * np.sign(s) * abs(s) ** 0.75
        z = 0.055 - 0.012 * (x / 0.056) ** 2
        tube(attached(side * x, y, z), 0.00138)
        t = np.linspace(0, 1, 16)
        tube(
            attached(side * (0.056 + 0.024 * t), 0.024 + 0.001 * t, 0.045 - 0.071 * t),
            0.0011,
        )
    x = np.linspace(-0.010, 0.010, 24)
    tube(attached(x, 0.025 + 0.0034 * np.cos(x / 0.012 * np.pi * 0.5), 0.056), 0.0013)
