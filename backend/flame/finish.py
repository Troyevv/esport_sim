"""Deterministic, edge-preserving print treatment and a common studio backdrop."""

from functools import lru_cache
import cv2
import numpy as np
from PIL import Image

cv2.setNumThreads(1)


@lru_cache(maxsize=3)
def backdrop(h, w):
    y, x = np.ogrid[:h, :w]
    glow = np.exp(-(((x/w - .38)/.78)**2) - ((y/h - .38)/.72)**2)
    return np.array([17,31,36]) + np.array([22,30,27]) * glow[...,None]


def finish(raw, style):
    rgba = np.asarray(raw if isinstance(raw, Image.Image) else Image.open(raw).convert("RGBA"))
    h, w = rgba.shape[:2]
    bg = backdrop(h,w)
    a = rgba[..., 3:4].astype("f") / 255
    rgb = np.uint8(np.clip(rgba[..., :3] * a + bg * (1 - a), 0, 255))
    # Non-local means removes Monte Carlo speckle before tone boundaries are
    # extracted. Keep eye glints, brow hairs and the woven crest intact.
    smooth = cv2.fastNlMeansDenoisingColored(rgb, None, 3.5, 3.4, 5, 13)

    def frame(arr):
        return Image.fromarray(np.uint8(np.clip(np.where(a > 0.006, arr, bg), 0, 255)))

    if style == "planes":
        smooth = cv2.addWeighted(smooth, 0.67, rgb, 0.33, 0)
    if style == "softbox":
        return frame(smooth)
    lab = cv2.cvtColor(smooth, cv2.COLOR_RGB2LAB).astype("f")
    sigma = w / 512
    diffuse = cv2.bilateralFilter(lab, 5, 8, 2.3 * sigma)
    if style == "planes":
        # Compress continuous tone into short, soft-edged pigment intervals.
        L = diffuse[:, :, 0].copy()
        step = 4.8
        local = (L / step) % 1
        diffuse[:, :, 0] = step * (
            np.floor(L / step) + np.clip((local - 0.28) / 0.46, 0, 1)
        )
        diffuse[:, :, 0] += np.clip(lab[:, :, 0] - L, -4, 4) * 0.78
    else:
        # Difference of Gaussians follows actual value edges from the
        # Cycles render (eyelids, nostrils, lip boundary, lapel and hair).
        L = diffuse[:, :, 0]
        fine = cv2.GaussianBlur(L, (0, 0), max(0.5, 0.95 * sigma))
        wide = cv2.GaussianBlur(L, (0, 0), max(0.9, 2.65 * sigma))
        stroke = np.clip((wide - fine - 1.15) / 7, 0, 1)
        pigment = np.clip((L - 35) / 165, 0, 1)
        diffuse[:, :, 0] = L * (1 - 0.21 * stroke) + 4.7 * pigment
        diffuse[:, :, 1] = 128 + (diffuse[:, :, 1] - 128) * 0.80
        diffuse[:, :, 2] = 128 + (diffuse[:, :, 2] - 128) * 0.76
        out = cv2.cvtColor(np.uint8(diffuse.clip(0, 255)), cv2.COLOR_LAB2RGB).astype(
            "f"
        )
        shadow = np.clip((98 - L) / 80, 0, 1)
        out += shadow[..., None] * np.array([-3, 5, 9])
        return frame(out)
    out = cv2.cvtColor(np.uint8(diffuse.clip(0, 255)), cv2.COLOR_LAB2RGB)
    return frame(out)
