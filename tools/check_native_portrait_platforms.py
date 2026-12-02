"""Render portable new career recruits on each OS, then compare their uncompressed RGB frames."""

import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image


def collect(folder):
    from backend.flame.render import recipe, render

    folder.mkdir(exist_ok=True, parents=True)
    result = []
    for i, (age, sex, cut) in enumerate(
        ((19, "F", "v"), (43, "M", "crew"), (72, "F", "jacket"))
    ):
        spec = recipe("career/portable/intake/" + str(i), age, sex)
        out = folder / str(i)
        render(out, spec, cut, width=224, samples=24, workers=2)
        with Image.open(out / "base.png") as im:
            im.save(folder / f"person-{i}.png")
        result.append(dict(camera=spec["look"]["camera_x"], key=spec["key"]))
    (folder / "views.json").write_text(json.dumps(result, indent=2))


def compare(left, right):
    views = [json.loads((d / "views.json").read_text()) for d in (left, right)]
    assert views[0] == views[1], "Portable IDs or camera changed"
    report = []
    for i, view in enumerate(views[0]):
        a, b = [
            np.asarray(Image.open(d / f"person-{i}.png").convert("RGB"), dtype="f")
            for d in (left, right)
        ]
        diff = np.abs(a - b)
        report.append(
            dict(
                **view,
                mean_rgb=float(diff.mean()),
                p99_rgb=float(np.percentile(diff, 99)),
            )
        )
    print(json.dumps(report, indent=2))
    assert all(p["mean_rgb"] < 1 for p in report), (
        "Unexpected cross-platform render difference"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--against", type=Path)
    a = p.parse_args()
    if a.against:
        compare(a.folder, a.against)
    else:
        collect(a.folder)
