"""Generate one immutable FLAME studio plate and its cloth coordinates on CPU."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from PIL import Image

import numpy as np
from . import VERSION
from .anatomy import identity, look, ROOT
from .styling import details
from .prepare import prepare
from .finish import finish

WIDTH = 448
SAMPLES = 24


class RendererUnavailable(RuntimeError):
    """The OS cannot load the external renderer on this host."""


def recipe(key, age, sex):
    _, beta = identity(key, age, sex)
    traits = look(key, age, sex)
    traits.update(details(key, age, sex, traits["hair"]))
    return dict(
        version=VERSION,
        key=key,
        age=age,
        sex=sex,
        anatomy_revision=2,
        beta=beta.tolist(),
        look={
            k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in traits.items()
        },
    )


def blender_path():
    bundled = Path(sys.executable).parent / "renderer/blender.exe"
    explicit = os.environ.get("ESPORT_SIM_BLENDER") or (
        str(bundled)
        if getattr(sys, "frozen", False) and bundled.is_file()
        else shutil.which("blender")
    )
    if explicit:
        return explicit
    installs = (
        Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Blender Foundation"
    )
    return next(
        (
            str(p)
            for p in sorted(installs.glob("Blender 4.*/blender.exe"), reverse=True)
        ),
        None,
    )


def render(
    out, spec, cut, fit=None, width=WIDTH, samples=SAMPLES, shared=None, cancel=None
):
    executable = blender_path()
    if not executable:
        raise RuntimeError("Установите Blender 4.3 или задайте ESPORT_SIM_BLENDER")
    spec = {**spec, "look": {**spec["look"], "fit": fit or {}}}
    anatomy = shared / "geometry.npz" if shared is not None else None
    meta = prepare(out, spec["key"], spec["age"], spec["sex"], cut, spec, anatomy)

    command = [
        executable,
        "-b",
        "--factory-startup",
        "-t",
        "4",
        "--python-exit-code",
        "1",
        "-P",
        str(ROOT / "cycles.py"),
        "--",
        str(out),
        str(out),
        "planes",
        str(width),
        str(samples),
    ]
    if cancel is not None and cancel.is_set():
        raise InterruptedError("Studio shutdown")
    with subprocess.Popen(
        command,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        env={**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "4"},
    ) as process:
        deadline = time.monotonic() + 180
        while True:
            try:
                output, _ = process.communicate(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                stopping = cancel is not None and cancel.is_set()
                if stopping or time.monotonic() > deadline:
                    process.kill()
                    process.communicate()
                    if stopping:
                        raise InterruptedError("Studio shutdown")
                    raise TimeoutError("Blender timed out after 180s")
        if sys.platform == "win32" and process.returncode & 0xFFFFFFFF == 0xC0000135:
            raise RendererUnavailable(
                "Windows не может загрузить системные библиотеки Blender. "
                "Для рендера используйте Windows с компонентами рабочего стола."
            )
        if process.returncode:
            raise RuntimeError(f"Blender exited with {process.returncode:#x}. {output[-1600:]}")
    import cv2

    uv = np.load(out / "uv.npy", allow_pickle=False)
    if uv[:, :, 2].max() < 62000:
        raise RuntimeError("Cycles не вернул координаты ткани")
    encoded, buffer = cv2.imencode(".png", uv[:, :, ::-1])
    if not encoded:
        raise RuntimeError("Не удалось записать координаты ткани")
    (out / "uv.png").write_bytes(buffer.tobytes())
    raw = out / "planes.png"
    if meta["reuse_upper"]:
        with Image.open(shared / "portrait.png") as original, Image.open(raw) as torso:
            full = original.copy()
            y = int(full.height * 0.45) + 2
            box = (0, y, full.width, full.height)
            full.paste(torso.crop(box), (0, y))
        full.save(raw)
    elif shared is not None:
        staged = out / "shared"
        staged.mkdir()
        shutil.copyfile(raw, staged / "portrait.png")
        (out / "geometry.npz").replace(staged / "geometry.npz")
        staged.rename(shared)
    finish(raw, "planes").save(out / "base.png")
    return {k: meta[k] for k in ("head", "posed", "beta", "groom", "shoulder_width")}
