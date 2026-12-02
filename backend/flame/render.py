"""Generate one immutable FLAME studio plate and its cloth coordinates on CPU."""

import hashlib
import math
from importlib.util import find_spec
from PIL import Image

import numpy as np
from . import VERSION
from .anatomy import identity, look
from .styling import details
from .prepare import prepare
from .finish import finish

WIDTH = 448
SAMPLES = 24


class RendererUnavailable(RuntimeError):
    """The studio extension or its shared CPU ray library could not be loaded."""


def recipe(key, age, sex):
    _, beta = identity(key, age, sex)
    traits = look(key, age, sex)
    # New careers get a portable pose. Archived recipes resolve their original
    # view from the saved neutral mesh in render().
    prefix = hashlib.sha256(("portrait-camera-1/" + key).encode()).hexdigest()[:4]
    traits["camera_x"] = 0.018 + 0.135 * math.sin(int(prefix, 16))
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


def camera_from_mesh(mesh):
    prefix = hashlib.sha256(mesh.tobytes()).hexdigest()[:4]
    return 0.018 + 0.135 * math.sin(int(prefix, 16))


def available():
    return find_spec("backend._portrait_native") is not None


def render(
    out,
    spec,
    cut,
    fit=None,
    width=WIDTH,
    samples=SAMPLES,
    shared=None,
    cancel=None,
    workers=None,
):
    from backend import _portrait_native
    from .embree import buffers, display
    from backend.cs2_rays import _library_path

    try:
        _library_path()
    except RuntimeError as exc:
        raise RendererUnavailable(str(exc)) from exc
    from .worker import thread_budget
    import cv2

    workers = workers or thread_budget()
    cv2.setNumThreads(workers)
    spec = {**spec, "look": {**spec["look"], "fit": fit or {}}}
    anatomy = shared / "geometry.npz" if shared is not None else None
    legacy_identity = None
    if "camera_x" not in spec["look"]:
        if anatomy is not None and anatomy.is_file():
            with np.load(anatomy, allow_pickle=False) as stored:
                spec["look"]["camera_x"] = (
                    float(stored["camera_x"])
                    if "camera_x" in stored
                    else camera_from_mesh(stored["base"])
                )
        else:
            legacy_identity = identity(
                spec["key"],
                spec["age"],
                spec["sex"],
                spec["beta"],
                spec.get("anatomy_revision", 1),
            )
            spec["look"]["camera_x"] = camera_from_mesh(legacy_identity[0])
    images, geometry = {}, {}
    meta = prepare(
        out,
        spec["key"],
        spec["age"],
        spec["sex"],
        cut,
        spec,
        anatomy,
        native=True,
        textures=images,
        geometry=geometry,
        legacy_identity=legacy_identity,
    )
    if cancel is not None and cancel.is_set():
        raise InterruptedError("Studio shutdown")
    linear, uv, _, _ = _portrait_native.render(
        *buffers(geometry, meta, images), meta["camera_x"], width, workers, samples
    )
    from .embree import FILM_KERNEL

    uv = cv2.sepFilter2D(uv, -1, FILM_KERNEL, FILM_KERNEL)
    encoded, buffer = cv2.imencode(".png", np.ascontiguousarray(uv[:, :, ::-1]))
    if not encoded or uv[:, :, 2].max() < 62000:
        raise RuntimeError("Не удалось получить координаты ткани")
    (out / "uv.png").write_bytes(buffer.tobytes())
    raw = display(linear)
    if meta["reuse_upper"]:
        with Image.open(shared / "portrait.png") as original:
            torso = raw
            full = original.copy()
            y = int(full.height * 0.45) + 2
            box = (0, y, full.width, full.height)
            full.paste(torso.crop(box), (0, y))
        raw = full
    elif shared is not None:
        staged = out / "shared"
        staged.mkdir()
        raw.save(staged / "portrait.png", compress_level=1)
        (out / "geometry.npz").replace(staged / "geometry.npz")
        staged.rename(shared)
    finish(raw, "planes").save(out / "base.png", compress_level=2)
    return {k: meta[k] for k in ("head", "posed", "beta", "groom", "shoulder_width")}
