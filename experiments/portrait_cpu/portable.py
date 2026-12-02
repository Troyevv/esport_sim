"""Fresh offline generation and deterministic rerenders on the current OS, with an explicit process/network guard."""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import platform


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    from .candidate import candidate, buffers, legacy_camera, native
    from .reference import CASES
    from PIL import Image
    import numpy as np

    # Exception on any external process or network connect during measured generation.
    def local_only(event, values):
        if event in {
            "subprocess.Popen",
            "os.system",
            "os.posix_spawn",
            "socket.connect",
            "socket.getaddrinfo",
        }:
            raise RuntimeError(f"Standalone generation attempted {event}")

    sys.addaudithook(local_only)
    report = {}
    for i, case in enumerate(CASES):
        folder = args.out / str(i)
        stats = candidate(folder, case, workers=2, spp=8)
        meta = json.loads((folder / "info.json").read_text())
        cam = meta.get("camera_x", legacy_camera(*case[1:4]))
        params = buffers(folder, meta)
        hashes = {}
        for threads in (1, 2, 4):
            beauty, uv, _, _ = native.render(*params, cam, 448, threads, 8)
            hashes[threads] = hashlib.sha256(
                beauty.tobytes() + uv.tobytes()
            ).hexdigest()
        assert len(set(hashes.values())) == 1
        report[case[0]] = dict(
            camera=cam,
            shape=meta["head"],
            posed=meta["posed"],
            threads=hashes,
            total_s=stats["total"],
        )
        with Image.open(folder / "kit-0.png") as im:
            im.save(args.out / f"sample-{i}.png")
        with np.load(folder / "scene.npz") as data:
            np.save(args.out / f"vertices-{i}.npy", data["v"])
    (args.out / "portable.json").write_text(
        json.dumps(dict(os=platform.platform(), cases=report), indent=2)
    )


if __name__ == "__main__":
    main()
