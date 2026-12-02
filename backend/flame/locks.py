"""Tapered strokes that follow the texture's local fibre field in 3-D."""

import cv2
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
from .anatomy import ROOT, norm, stream


def add_locks(scene, p, f, uv, density, groom, key):
    rng = stream(key, "authored-hair-flow")
    tex = (
        np.asarray(
            Image.open(ROOT / "grooms" / (groom + ".png"))
            .convert("RGBA")
            .resize((512, 512)),
            dtype="f",
        )
        / 255
    )
    lum = tex[:, :, :3].mean(2)
    gx = cv2.Sobel(lum, -1, 1, 0)
    gy = cv2.Sobel(lum, -1, 0, 1)
    blur = lambda t: cv2.GaussianBlur(t, (0, 0), 3)
    theta = 0.5 * np.arctan2(2 * blur(gx * gy), blur(gx * gx - gy * gy)) + np.pi / 2
    tr = p[f]
    uvs = uv[f]
    e1 = tr[:, 1] - tr[:, 0]
    e2 = tr[:, 2] - tr[:, 0]
    area = np.linalg.norm(np.cross(e1, e2), axis=1)
    ids = rng.choice(len(f), 21500, p=area / area.sum())
    s = rng.random((len(ids), 2))
    s = np.where(s.sum(1)[:, None] > 1, 1 - s, s)
    b = np.c_[1 - s.sum(1), s]
    xyz = np.einsum("ij,ijk->ik", b, tr[ids])
    uvp = np.einsum("ij,ijk->ik", b, uvs[ids])
    pix = np.clip((uvp * 511).astype(int), 0, 511)
    valid = (tex[pix[:, 1], pix[:, 0], 3] > 0.68) & (
        np.sum(b * density[f[ids]], axis=1) > 0.67
    )
    ids, xyz, pix = ids[valid], xyz[valid], pix[valid]
    if len(xyz) < 160:
        return
    angle = theta[pix[:, 1], pix[:, 0]]
    u, v = (uvs[:, 1] - uvs[:, 0]).T
    h, j = (uvs[:, 2] - uvs[:, 0]).T
    det = u * j - v * h
    det = np.where(abs(det) < 1e-9, 1.0, det)
    du = (j[:, None] * e1 - v[:, None] * e2) / det[:, None]
    dv = (-h[:, None] * e1 + u[:, None] * e2) / det[:, None]
    normal = norm(np.cross(e1, e2))[ids]
    direction = norm(
        du[ids] * np.cos(angle)[:, None] + dv[ids] * np.sin(angle)[:, None]
    )
    normal *= np.where(np.sum(normal * (xyz - [0, 0.038, -0.056]), axis=1) > 0, 1, -1)[
        :, None
    ]
    cloud = cKDTree(xyz)
    starts = rng.integers(0, len(xyz), 580)
    pos = xyz[starts]
    d = direction[starts]
    n = normal[starts]
    step = rng.uniform(0.0010, 0.0021, len(starts))[:, None]
    width = rng.uniform(0.00012, 0.00042, len(starts))[:, None]
    intensity = rng.integers(0, 4, len(starts))
    offset = rng.uniform(0.00015, 0.00034, len(starts))[:, None]
    sections = []
    for t in np.linspace(0, 1, 10):
        side = (
            norm(np.cross(d, n)) * width * (0.035 + 0.965 * np.sin(np.pi * t) ** 0.68)
        )
        center = pos + n * offset
        sections.append(
            np.stack([center - side, center + n * width * 0.19, center + side], axis=1)
        )
        target = pos + step * d
        dist, idx = cloud.query(target, k=7)
        w = (dist + 0.00045) ** -2 * np.maximum(
            0.06, np.sum(normal[idx] * n[:, None], axis=2)
        ) ** 3
        w /= w.sum(1, keepdims=True)
        updated = norm(np.einsum("ij,ijk->ik", w, normal[idx]))
        mean = np.einsum("ij,ijk->ik", w, xyz[idx])
        pos = target - np.sum((target - mean) * updated, axis=1)[:, None] * updated
        align = np.sum(direction[idx] * d[:, None], axis=2)
        tangent = np.einsum("ij,ijk->ik", w * np.sign(align), direction[idx])
        d = norm(0.47 * d + 0.53 * tangent)
        n = updated
    strips = np.stack(sections, axis=1)
    block = np.arange(30).reshape(10, 3)
    a = block[:-1, :-1]
    b = block[1:, :-1]
    c = a + 1
    d = b + 1
    tris = np.stack(
        (np.stack([a, b, c], -1), np.stack([c, b, d], -1)), axis=-2
    ).reshape(-1, 3)
    for color in range(4):
        strands = strips[intensity == color]
        faces = tris[None] + 30 * np.arange(len(strands))[:, None, None]
        if len(strands):
            scene.mesh(strands, faces, 14 + color)
