"""Create paired full-size examples and measure the rendered foreground and FLAME geometry."""

import hashlib
import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from .candidate import (
    identity,
    expression,
    native,
    buffers,
    studio_camera,
    ARCHIVED_HEADS,
)
from .reference import CASES
from backend.flame import anatomy


def ssim_image(a, b):
    a, b = [cv2.cvtColor(x, cv2.COLOR_RGB2GRAY).astype("float32") for x in (a, b)]

    def avg(v):
        return cv2.GaussianBlur(v, (11, 11), 1.5)

    ma, mb = avg(a), avg(b)
    cov = avg(a * b) - ma * mb
    return (
        (2 * ma * mb + 6.5025)
        * (2 * cov + 58.5225)
        / (
            (ma**2 + mb**2 + 6.5025)
            * (avg(a * a) - ma**2 + avg(b * b) - mb**2 + 58.5225)
        )
    )


def compare(root, out):
    out.mkdir(parents=True, exist_ok=True)
    report = {}
    sheet = Image.new("RGB", (4 * 224, 2 * 310), "#17242b")
    pen = ImageDraw.Draw(sheet)
    font = ImageFont.load_default(size=16)
    for i, case in enumerate(CASES):
        name, pid, age, sex, _ = case
        ref = root / "cycles_t4_s24" / "0" / str(i)
        data = {}
        for scenario in ["native_t2_s8", "native_t4_s24"]:
            can = root / scenario / "0" / str(i)
            imgs = [
                np.array(Image.open(d / "kit-0.png").convert("RGB")) for d in (ref, can)
            ]
            silhouettes = [
                np.array(Image.open(d / "planes.png").convert("RGBA"))[:, :, 3] > 127
                for d in (ref, can)
            ]
            area = silhouettes[0] & silhouettes[1]
            union = silhouettes[0] | silhouettes[1]
            face = np.zeros_like(area)
            face[80:300, 135:314] = True
            face &= area
            ssim = ssim_image(*imgs)
            data[scenario] = dict(
                foreground_ssim=float(ssim[area].mean()),
                face_window_ssim=float(ssim[face].mean()),
                foreground_rgb_mae=float(
                    np.abs(imgs[0].astype(int) - imgs[1])[area].mean()
                ),
                silhouette_iou=float(area.sum() / union.sum()),
            )
            if scenario == "native_t2_s8":
                pair = Image.new("RGB", (896, 590), "#17242b")
                labels = ImageDraw.Draw(pair)
                for j, img in enumerate(imgs):
                    source = Image.fromarray(img)
                    pair.paste(source, (448 * j, 0))
                    label = (
                        ("Blender / Cycles" if j == 0 else "C++ / Embree")
                        + "   "
                        + name
                    )
                    labels.text((448 * j + 10, 562), label, font=font, fill="white")
                    sheet.paste(
                        source.resize((224, 280), Image.Resampling.LANCZOS),
                        (224 * i, 310 * j),
                    )
                    pen.text(
                        (224 * i + 8, 310 * j + 282),
                        label,
                        font=ImageFont.load_default(size=13),
                        fill="white",
                    )
                pair.save(out / f"pair-{i + 1}.png")
        v, b = anatomy.identity(pid, age, sex)
        v2, _ = identity(pid, age, sex, b, 2)
        d = np.linalg.norm(v - v2, axis=1) * 1e6
        posed = (
            np.linalg.norm(
                anatomy.portrait_expression(v, pid) - expression(v2, pid), axis=1
            )
            * 1e6
        )
        can = root / "native_t2_s8" / "0" / str(i)
        meta = json.loads((can / "meta.json").read_text())
        args = buffers(can, meta)
        cam = studio_camera(meta, pid, ARCHIVED_HEADS.get(pid))
        checks = {}
        for threads in [1, 2, 4]:
            rgba, uv, _, _ = native.render(*args, cam, 448, threads, 8)
            checks[threads] = hashlib.sha256(rgba.tobytes() + uv.tobytes()).hexdigest()
        assert len(set(checks.values())) == 1
        kit = [np.asarray(Image.open(can / f"kit-{j}.png")) for j in (0, 1)]
        assert np.array_equal(kit[0][:230], kit[1][:230])
        data.update(
            max_geometry_um=float(d.max()),
            max_posed_um=float(posed.max()),
            median_geometry_um=float(np.median(d)),
            threads_1_2_4=checks,
            stable_upper_230=True,
        )
        report[name] = data
    sheet.save(out / "comparison.webp", quality=95)
    (out / "quality.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("out", type=Path)
    a = parser.parse_args()
    compare(a.run, a.out)
