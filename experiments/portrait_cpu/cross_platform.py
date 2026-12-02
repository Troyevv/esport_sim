"""Compare results across actual Linux and Windows runners."""

import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("artifacts", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    a, b = sorted(path.parent for path in args.artifacts.glob("*/portable.json"))
    runs = [json.loads((d / "portable.json").read_text()) for d in (a, b)]
    report = {"hosts": [r["os"] for r in runs], "cases": {}}
    for i, name in enumerate(runs[0]["cases"]):
        left, right = [r["cases"][name] for r in runs]
        mesh = [np.load(d / f"vertices-{i}.npy") for d in (a, b)]
        views = [
            np.array(Image.open(d / f"sample-{i}.png")).astype(float) for d in (a, b)
        ]
        report["cases"][name] = dict(
            legacy_camera_delta_m=abs(
                left["camera_from_recomputed_legacy_mesh"]
                - right["camera_from_recomputed_legacy_mesh"]
            ),
            camera_delta_m=abs(left["camera"] - right["camera"]),
            same_topology_buffers=mesh[0].shape == mesh[1].shape,
            max_scene_vertex_delta_m=(
                float(np.linalg.norm(mesh[0] - mesh[1], axis=1).max())
                if mesh[0].shape == mesh[1].shape
                else None
            ),
            same_native_buffer=left["threads"]["2"] == right["threads"]["2"],
            mean_absolute_rgb_difference=float(np.abs(views[0] - views[1]).mean()),
        )
    args.out.write_text(json.dumps(report, indent=2))
    print(args.out.read_text())


if __name__ == "__main__":
    main()
