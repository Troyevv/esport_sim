"""Measure the real Nuke match owner with a concurrent, lower-priority CPU portrait worker."""

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import numpy as np
import psutil


def portrait_worker(folder, ready, mode):
    from .candidate import ARCHIVED_HEADS, candidate
    from .reference import CASES, reference

    ready.write_text("ready")
    for i in range(80):
        case = CASES[i % 4]
        if mode == "cycles4":
            reference(folder / str(i % 4), case)
        else:
            candidate(
                folder / str(i % 4), case, int(mode[-1]), 8, ARCHIVED_HEADS.get(case[1])
            )
        if (folder / "stop").exists():
            return


def measure(folder, mode, world, cpus):
    from backend.native_match_state import open_game

    owner = open_game(world)
    child = None
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        dest = Path(temp)
        ready = dest / "ready"
        if mode != "alone":
            allowed = cpus if mode in ("shared4", "cycles4") else cpus[1:]

            def configure():
                os.nice(10)
                os.sched_setaffinity(0, allowed)

            child = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "experiments.portrait_cpu.contention",
                    str(dest),
                    "--worker",
                    mode,
                ],
                preexec_fn=configure,
                stdout=subprocess.DEVNULL,
            )
            until = time.monotonic() + 20
            while not ready.exists():
                if child.poll() is not None or time.monotonic() > until:
                    raise RuntimeError("Worker startup failed")
                time.sleep(0.025)
        worker = psutil.Process(child.pid) if child else None
        paused = False
        try:
            if mode == "paused2":
                # Suspend only the isolated portrait process, including its Python preparation.
                # Reading a committed scene confirms that a real job is already running.
                while not (dest / "0" / "scene.npz").exists():
                    if child.poll() is not None or time.monotonic() > until:
                        raise RuntimeError("Expected an in-flight portrait")
                    time.sleep(0.015)
                worker.suspend()
                paused = True
            started_cpu = sum(worker.cpu_times()[:2]) if worker else 0
            t = time.perf_counter()
            timings = []
            for _ in range(10):
                batch = json.loads(owner.profile_ticks(1200))
                timings.extend(batch["durations"])
                if batch["phase"] == "finished":
                    break
            wall = time.perf_counter() - t
            return dict(
                worker_cpu_during_match_s=(
                    sum(worker.cpu_times()[:2]) - started_cpu if worker else 0
                ),
                ticks=len(timings),
                wall_s=wall,
                ticks_per_s=len(timings) / wall,
                p95_ms=float(np.percentile(timings, 95) / 1e6),
                p99_ms=float(np.percentile(timings, 99) / 1e6),
                snapshot_sha256=hashlib.sha256(owner.snapshot()).hexdigest(),
            )
        finally:
            if child:
                (dest / "stop").touch()
                if paused:
                    worker.resume()
                try:
                    child.wait(timeout=45)
                except subprocess.TimeoutExpired:
                    child.terminate()
                    child.wait()
                if paused and not (dest / "0" / "kit-0.png").is_file():
                    raise RuntimeError("Suspended portrait did not finish after resume")
                if child.returncode:
                    raise RuntimeError("Portrait worker failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--worker")
    parser.add_argument(
        "--gate",
        action="store_true",
        help="Compare idle to a paused/resumed in-flight portrait",
    )
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.worker:
        return portrait_worker(args.out, args.out / "ready", args.worker)
    root = Path(__file__).resolve().parents[2]
    world = json.loads(
        gzip.decompress(
            (root / "tests/fixtures/r54/de_nuke.checkpoint.json.gz").read_bytes()
        )
    )
    cpus = sorted(os.sched_getaffinity(0))[:4]
    if len(cpus) < 4:
        raise RuntimeError("Four logical CPUs required for this comparison")
    os.sched_setaffinity(0, cpus[:1])
    modes = (
        ["alone", "paused2"]
        if args.gate
        else ["alone", "reserved1", "reserved2", "shared4", "cycles4"]
    )
    result = {k: [] for k in modes}
    for i in range(args.repeat):
        for k in modes[i % len(modes) :] + modes[: i % len(modes)]:
            row = measure(args.out, k, world, cpus)
            result[k].append(row)
            print(k, row["p95_ms"], row["ticks_per_s"], flush=True)
            (args.out / "contention.json").write_text(
                json.dumps(dict(cpus=cpus, runs=result), indent=2)
            )
    assert len({r["snapshot_sha256"] for rows in result.values() for r in rows}) == 1


if __name__ == "__main__":
    main()
