"""Interleave fresh-process runs on identical saved identities. Nothing reads game saves."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

import psutil


def run(argv, folder, env):
    begin = time.perf_counter()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "experiments.portrait_cpu." + argv[0],
            str(folder),
            *argv[1:],
        ],
        env=env,
    )
    own = psutil.Process(proc.pid)
    peak = 0
    while proc.poll() is None:
        rss = 0
        for pid in [own, *own.children(recursive=True)]:
            try:
                rss += pid.memory_info().rss
            except psutil.NoSuchProcess:
                pass
        peak = max(peak, rss)
        time.sleep(0.04)
    if proc.returncode:
        raise RuntimeError(f"{argv} exited {proc.returncode}")
    return {
        "wall_s": time.perf_counter() - begin,
        "sampled_peak_tree_mib": peak / (1024**2),
        "cases": json.loads((folder / "profile.json").read_text()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
    scenarios = {
        "cycles_t4_s24": ["reference"],
        "native_t2_s8": ["candidate", "--threads", "2", "--samples", "8"],
        "native_t4_s24": ["candidate", "--threads", "4", "--samples", "24"],
    }
    report = dict(
        python=sys.version.split()[0],
        platform=platform.platform(),
        results={k: [] for k in scenarios},
    )
    for i in range(args.repeat):
        keys = list(scenarios)
        for k in keys[i % len(keys) :] + keys[: i % len(keys)]:
            folder = args.out / k / str(i)
            result = run(scenarios[k], folder, env)
            result["hashes"] = [
                hashlib.sha256((folder / str(j) / "kit-0.png").read_bytes()).hexdigest()
                for j in range(4)
            ]
            report["results"][k].append(result)
            (args.out / "measurements.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
