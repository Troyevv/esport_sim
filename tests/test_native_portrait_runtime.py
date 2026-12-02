"""Exercise the packaged studio API, saved anatomy and OS-level match preemption."""

from contextlib import closing
import hashlib
import json
import time
from uuid import uuid4

import numpy as np
from PIL import Image
import psutil
import pytest

from backend.flame import worker
from backend.flame.render import recipe, render
from backend.store import Store
from backend import scene_portraits
from tests.test_flame_portraits import scene, wait_frame


def test_budget_accounts_for_own_work_and_external_pressure(monkeypatch):
    class Cpu:
        own = 0

        def cpu_affinity(self):
            return list(range(12))

        def cpu_percent(self):
            return self.own

    cpu = Cpu()
    monkeypatch.setattr(worker, "current_process", lambda: cpu)
    monkeypatch.setattr(worker.Path, "read_text", lambda self: "400000 100000")
    monkeypatch.setattr(worker.psutil, "cpu_percent", lambda: 100)
    assert worker.thread_budget() == 1
    cpu.own = 300
    assert worker.thread_budget() == 3
    monkeypatch.setattr(worker.psutil, "cpu_percent", lambda: 0)
    assert worker.thread_budget() == 4


def test_snapshot_recipe_recut_and_thread_determinism(tmp_path):
    from backend.flame.anatomy import identity, portrait_expression

    person = ("previous-career/coach", 67, "F")
    original = recipe(*person)
    del original["look"]["camera_x"]
    encoded = json.dumps(original, sort_keys=True)
    base, beta = identity(*person, saved_beta=original["beta"])
    posed = portrait_expression(base, person[0])
    recovered = render(
        tmp_path / "no-previous-cache",
        original,
        "polo",
        width=128,
        samples=8,
        workers=2,
    )
    assert recovered["head"] == hashlib.sha256(base.tobytes()).hexdigest()
    assert recovered["posed"] == hashlib.sha256(posed.tobytes()).hexdigest()
    identity_dir = tmp_path / "old-geometry"
    identity_dir.mkdir()
    np.savez_compressed(
        identity_dir / "geometry.npz", base=base, beta=beta, posed=posed
    )
    # A pre-existing shared head from the old renderer has no camera_x field.
    image = Image.new("RGBA", (128, 160), (92, 72, 64, 255))
    image.save(identity_dir / "portrait.png")
    heads = []
    for threads in (1, 2, 4):
        dest = tmp_path / str(threads)
        meta = render(
            dest,
            original,
            "polo",
            width=128,
            samples=8,
            workers=threads,
            shared=identity_dir,
        )
        assert meta["head"] == hashlib.sha256(base.tobytes()).hexdigest()
        assert meta["posed"] == hashlib.sha256(posed.tobytes()).hexdigest()
        heads.append(tuple((dest / n).read_bytes() for n in ("base.png", "uv.png")))
    assert heads[0] == heads[1] == heads[2]
    assert json.dumps(original, sort_keys=True) == encoded


def test_live_match_suspends_inflight_studio_and_nested_calendar_work(tmp_path):
    store = Store(tmp_path / "career.sqlite")
    library = store.portraits
    studio = library.flame

    def command(kind):
        s = store.read()
        store.apply(
            dict(
                id=str(uuid4()),
                context=s["context"],
                revision=s["revision"],
                kind=kind,
                value=None,
            )
        )

    try:
        ref = scene_portraits.index(scene(), library)["rookie"]["image"]
        person, edition = ref.split("?")[0].split("/")[-2:]
        assert studio.frame(person, edition, "red", None, {}, False)[0] == 202
        deadline = time.monotonic() + 30
        while not (studio.process.child and studio.process.child.pid):
            assert time.monotonic() < deadline
            time.sleep(0.01)
        proc = psutil.Process(studio.process.child.pid)
        command("start")
        assert studio.process.paused
        with studio.process.simulation():
            with studio.process.simulation():
                before = proc.cpu_times()
                for _ in range(8):
                    assert store.tick()
                time.sleep(0.15)
                after = proc.cpu_times()
                assert after.user + after.system == pytest.approx(
                    before.user + before.system, abs=0.02
                )
                command("pause")
                assert studio.process.paused
            assert studio.process.paused
        assert not studio.process.paused
        ready = wait_frame(studio, ref, "red")
        assert Image.open(ready).size == (448, 560)
        with closing(library.connection()) as db:
            assert (
                db.execute(
                    "SELECT count(*) FROM flame_work WHERE error IS NOT NULL"
                ).fetchone()[0]
                == 0
            )
    finally:
        library.close()
        store.badges.close()
        store.db.close()
