"""Instrument the approved render for this experiment without changing its inputs or scene."""

import json
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from backend.flame import prepare as builder
from backend.flame.render import blender_path, recipe
from backend.flame.finish import finish
from backend import flame_wardrobe as wardrobe

CASES = (
    ("TeXaSs", "steam-76561198150012805", 26, "M", "crew"),
    ("Red1many", "steam-76561198054552109", 24, "M", "v"),
    ("Studio F", "comparison/manager-88", 37, "F", "polo"),
    ("Fierce", "s-052a2a5765068192c595", 61, "M", "jacket"),
)
KITS = [
    dict(primary="#263748", accent="#e4bd7a", pattern="panels"),
    dict(primary="#a32239", accent="#f0d7b6", pattern="sash"),
]


def timed(stats, key, fn, *args, **kwargs):
    start = time.perf_counter()
    result = fn(*args, **kwargs)
    stats[key] = stats.get(key, 0.0) + time.perf_counter() - start
    return result


def setup(folder, case, stats, native_identity=None, camera_x=None):
    folder.mkdir(exist_ok=True, parents=True)
    name, pid, age, sex, cut = case
    spec = timed(stats, "recipe", recipe, pid, age, sex)
    if camera_x is not None:
        spec["look"].setdefault("camera_x", camera_x)
    stages = (
        "identity",
        "portrait_expression",
        "add_head",
        "add_kit",
        "add_features",
        "grow",
        "attach_groom",
        "texture_files",
        "cloth_map",
    )
    with ExitStack() as stack:
        for stage in stages:
            fn = getattr(builder, stage)
            if native_identity and stage in native_identity:
                fn = native_identity[stage]
            stack.enter_context(
                patch.object(
                    builder,
                    stage,
                    lambda *a, _fn=fn, _stage=stage, **kw: timed(
                        stats, _stage, _fn, *a, **kw
                    ),
                )
            )
        meta = timed(
            stats, "preparation", builder.prepare, folder, pid, age, sex, cut, spec
        )
    (folder / "info.json").write_text(json.dumps(meta))
    return meta


def store_frame(folder, raw, uv, stats):
    def save():
        ok, buf = cv2.imencode(".png", np.ascontiguousarray(uv[:, :, ::-1]))
        if not ok:
            raise OSError("Could not encode fabric UV")
        (folder / "uv.png").write_bytes(buf.tobytes())
        finish(raw, "planes").save(folder / "base.png")

    timed(stats, "finish_uv", save)
    for i, kit in enumerate(KITS):
        timed(
            stats, "wardrobe_" + str(i), wardrobe.compose, folder, kit, None, None, {}
        ).save(folder / f"kit-{i}.png")


def reference(folder, case):
    stats = {}
    started = time.perf_counter()
    setup(folder, case, stats)
    script = builder.ROOT / "cycles.py"
    source = script.read_text()

    def marker(key):
        return f'print("PORTRAIT_CLOCK {key}", time.perf_counter(), flush=True)'

    # Keep __file__ as the original script; all art and shader statements execute verbatim.
    source = source.replace("import bpy", marker("interpreter") + "\nimport bpy", 1)
    source = source.replace(
        "    bpy.ops.render.render(write_still=True)",
        "    "
        + marker("scene")
        + "\n    bpy.ops.render.render(write_still=True)\n    "
        + marker("render_write"),
        1,
    )
    source = source + "\n" + marker("aov") + "\n"
    entry = folder / "timed_cycles.py"
    entry.write_text(
        "exec(compile("
        + repr(source)
        + ","
        + repr(str(script))
        + ",'exec'),{'__file__':"
        + repr(str(script))
        + "})"
    )
    launch = time.perf_counter()
    result = subprocess.run(
        [
            blender_path(),
            "-b",
            "--factory-startup",
            "-t",
            "4",
            "--python-exit-code",
            "1",
            "-P",
            str(entry),
            "--",
            str(folder),
            str(folder),
            "planes",
            "448",
            "24",
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    completed = time.perf_counter()
    marks = (
        [("start", launch)]
        + [
            (s.split()[1], float(s.split()[2]))
            for s in result.stdout.splitlines()
            if s.startswith("PORTRAIT_CLOCK")
        ]
        + [("exit", completed)]
    )
    for (a, start), (b, end) in zip(marks, marks[1:]):
        stats[f"cycles_{a}_{b}"] = end - start
    store_frame(folder, folder / "planes.png", np.load(folder / "uv.npy"), stats)
    stats["total"] = time.perf_counter() - started
    return stats


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    report = {}
    for i, case in enumerate(CASES):
        report[case[0]] = reference((args.out / str(i)).resolve(), case)
        print(case[0], round(report[case[0]]["total"], 3), flush=True)
        (args.out / "profile.json").write_text(json.dumps(report, indent=2))
