"""Offline R5.9 registration check against NAV and same-build physical surfaces."""

import argparse
import gzip
import json
from pathlib import Path
import struct
import numpy as np
from backend import cs2_maps
from backend._match_native import TriangleScene
from backend.tactical_install import package_dir


def check(name, lod):
    space = cs2_maps.get(name)
    data = gzip.decompress(
        (package_dir(cs2_maps.root(), name) / (lod + ".mesh.gz")).read_bytes()
    )
    size = struct.unpack_from("<I", data)[0]
    meta = json.loads(data[4 : 4 + size])
    assert meta["map"] == name and meta["build"] == cs2_maps.BUILD
    assert all(meta["sources"][f] == h for f, h in cs2_maps.RUNTIME_FILES[name].items())
    payload = memoryview(data)[4 + size :]
    reports = {}
    for layer in meta["atlas"]:
        vertices, faces, count = [], [], 0
        for c in meta["chunks"]:
            if c["layer"] != layer:
                continue
            nv, offset = c["vertices"], c["offset"]
            xyz = (
                np.frombuffer(payload, "<i2", 4 * nv, offset)
                .reshape(-1, 4)[:, :3]
                .astype("f4")
                / 12
            )
            idx = np.frombuffer(payload, "<u4", c["indices"], offset + 8 * nv).reshape(
                -1, 3
            )
            assert idx.max() < nv
            vertices.append(xyz[:, [0, 2, 1]])
            faces.append(idx + count)
            count += nv
        faces = np.vstack(faces)
        scene = TriangleScene(np.vstack(vertices), faces, np.ones(len(faces), "u1"))
        bounds = space.overview.get("verticalsections", {}).get(layer, {})
        area_ids = [
            i
            for i, p in space.centers.items()
            if float(bounds.get("AltitudeMin", -1e9))
            <= p[2] * 12
            < float(bounds.get("AltitudeMax", 1e9))
        ]
        groups = {"NAV": area_ids}
        if name == "de_inferno":
            groups.update(
                {k: v for k, v in space.places.items() if "apart" in k.lower()}
            )
        for label, areas in groups.items():
            pts = np.array([space.centers[i] for i in areas])
            starts = pts + [0, 0, 1.5]
            idx, distances, _ = scene.first_many(starts, [0, 0, -1], np.array([4.0]), 1)
            errors = []
            missed = 0
            for origin, p, visual, face in zip(starts, pts, distances, idx):
                hit = space.hit(tuple(origin), tuple(p - [0, 0, 2.5]), 1)
                if hit is None:
                    continue
                if face < 0:
                    missed += 1
                else:
                    errors.append(abs(visual - 4 * hit[0]) * 12)
            reports[layer + "/" + label] = dict(
                sampled=len(pts),
                matched=len(errors),
                physicalOnly=missed,
                p95Hammer=(
                    round(float(np.percentile(errors, 95)), 2) if errors else None
                ),
            )
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = {
        name: {lod: check(name, lod) for lod in ("normal", "mobile")}
        for name in cs2_maps.NAMES
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n")
