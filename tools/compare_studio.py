"""Compare 104 independent 448×560 production portraits. Run each backend in its checkout."""

import argparse
import json
from pathlib import Path
from time import perf_counter
import tempfile

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

KIT = dict(primary="#263748", accent="#e4bd7a", pattern="panels")
CASES = (
    Path(__file__).resolve().parents[1] / "docs/screenshots/native-portraits/cases.json"
)


def generate(folder, cases, cycles=False, selected=None, fixed_threads=None):
    from backend.flame.render import recipe, render
    from backend import flame_wardrobe as wardrobe

    if not cycles:
        from backend.flame.anatomy import identity
        from backend.flame.render import camera_from_mesh
        from backend.flame.worker import thread_budget

    for i in range(len(cases)) if selected is None else selected:
        case = cases[i]
        target = folder / str(i)
        target.mkdir(parents=True, exist_ok=True)
        if (target / "result.json").exists():
            continue
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            plate = root / "plate"
            workers = 4 if cycles else fixed_threads or thread_budget()
            start = perf_counter()
            spec = recipe(*case["seed"])
            if not cycles:
                # Exercise native geometry at the exact camera angle of the reference.
                base, _ = identity(
                    *case["seed"], spec["beta"], spec["anatomy_revision"]
                )
                spec["look"]["camera_x"] = camera_from_mesh(base)
            plate_start = perf_counter()
            opts = {} if cycles else {"workers": workers}
            info = render(plate, spec, case["cut"], shared=root / "identity", **opts)
            render_s = perf_counter() - start
            renderer_s = perf_counter() - plate_start
            (plate / "info.json").write_text(json.dumps(info))
            wardrobe.compose(plate, KIT, None, None, {}).save(target / "kit.png")
            elapsed = perf_counter() - start
            (target / "result.json").write_text(
                json.dumps(
                    dict(
                        workers=workers,
                        render_s=render_s,
                        renderer_s=renderer_s,
                        elapsed=elapsed,
                        **info,
                    )
                )
            )
            print(i, workers, round(elapsed, 3), flush=True)


def quality(ref, current):
    def blur(x):
        return cv2.GaussianBlur(x, (11, 11), 1.5)

    def luminance(im):
        return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY).astype("f")

    a, b = map(luminance, (ref, current))
    ma, mb = blur(a), blur(b)
    ssim = ((2 * ma * mb + 6.5025) * (2 * (blur(a * b) - ma * mb) + 58.5225)) / (
        (ma * ma + mb * mb + 6.5025)
        * (blur(a * a) - ma * ma + blur(b * b) - mb * mb + 58.5225)
    )
    face = np.s_[80:300, 135:314]
    return float(np.mean(ssim[face])), float(
        np.mean(
            np.abs(
                np.asarray(ref, dtype="f")[face] - np.asarray(current, dtype="f")[face]
            )
        )
    )


def sheets(ref, current, out, cases):
    out.mkdir(parents=True, exist_ok=True)
    report = []
    cell = (112, 140)
    caption = ImageFont.load_default(size=12)
    for i, case in enumerate(cases):
        a, b = [
            Image.open(folder / str(i) / "kit.png").convert("RGB")
            for folder in (ref, current)
        ]
        qa = json.loads((current / str(i) / "result.json").read_text())
        old = json.loads((ref / str(i) / "result.json").read_text())
        ssim, error = quality(a, b)
        report.append(
            dict(
                index=i,
                **case,
                groom=qa["groom"],
                threads=qa["workers"],
                native_s=qa["elapsed"],
                plate_s=qa["render_s"],
                cycles_plate_s=old.get("renderer_s", old["elapsed"]),
                face_ssim=ssim,
                face_rgb_mae=error,
            )
        )
        offset = i % 16
        if offset == 0:
            sheet = Image.new("RGB", (8 * 112, 4 * 163), "#17242b")
        x, y = 2 * (offset % 4) * 112, (offset // 4) * 163
        for j, im in enumerate((a, b)):
            sheet.paste(im.resize(cell, Image.Resampling.LANCZOS), (x + j * 112, y))
        draw = ImageDraw.Draw(sheet)
        draw.text(
            (x + 4, y + 141),
            f"{i + 1:03}  {case['name'][:20]}",
            fill="white",
            font=caption,
        )
        if offset == 15 or i == len(cases) - 1:
            sheet.save(out / f"pairs-{i // 16 + 1}.webp", quality=94)
    for label, i in (
        ("lowest", min(range(len(report)), key=lambda i: report[i]["face_ssim"])),
        ("median", int(np.argsort([x["face_ssim"] for x in report])[len(report) // 2])),
    ):
        full = Image.new("RGB", (896, 560))
        for j, folder in enumerate((ref, current)):
            with Image.open(folder / str(i) / "kit.png") as im:
                full.paste(im, (j * 448, 0))
        full.save(out / f"{label}-{i + 1}.png")
    (out / "measurements.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("native", type=Path)
    p.add_argument(
        "--cycles",
        action="store_true",
        help="Use the Cycles reference checkout on PYTHONPATH",
    )
    p.add_argument(
        "--indices",
        type=int,
        nargs="+",
        help="Zero-based indices for a controlled timing run",
    )
    p.add_argument(
        "--threads",
        type=int,
        help="Fix the native worker budget for a controlled timing run",
    )
    p.add_argument("--reference", type=Path)
    p.add_argument("--report", type=Path)
    args = p.parse_args()
    cases = json.loads(CASES.read_text(encoding="utf8"))
    if args.reference and args.report:
        sheets(args.reference, args.native, args.report, cases)
    else:
        generate(args.native, cases, args.cycles, args.indices, args.threads)
