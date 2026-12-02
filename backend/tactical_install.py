"""Optional visual packages live beside the unpacked physical maps in the local profile."""

import hashlib
import json
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor
from threading import Lock
from pathlib import Path

from .cs2_maps import BUILD


def package_dir(maps, name):
    return maps / "tactical" / str(BUILD) / "v1" / name


def verified(folder):
    try:
        digests = json.loads((folder / "sha256.json").read_bytes())
        for lod in ("normal", "mobile"):
            with (folder / (lod + ".mesh.gz")).open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() != digests[lod]:
                    return False
        return True
    except (OSError, KeyError, TypeError, ValueError):
        return False


def convert(maps, name):
    # The worker does not own a match, SQLite handle, or a simulation clock.
    import psutil

    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
    from tools.build_tactical_map import build

    build(name, maps / "tactical", installed=maps)


class TacticalPackages:
    def __init__(self):
        self.lock = Lock()
        self.pending = {}
        self.pool = None
        self.checked = {}

    def ready(self, maps, name, lod):
        folder = package_dir(maps, name)
        file = folder / (lod + ".mesh.gz")
        key = maps, name
        with self.lock:
            job = self.pending.get(key)
            if job:
                if not job.done():
                    return None
                del self.pending[key]
                job.result()
            try:
                signature = tuple(
                    (p.stat().st_mtime_ns, p.stat().st_size)
                    for p in (file, folder / "sha256.json")
                )
            except FileNotFoundError:
                signature = None
            if signature and (self.checked.get(file) == signature or verified(folder)):
                self.checked[file] = signature
                return file
            if not (maps / name / "collision.bin").is_file():
                raise FileNotFoundError("Не установлена физическая карта")
            if self.pool is None:
                self.pool = ProcessPoolExecutor(
                    1, mp_context=multiprocessing.get_context("spawn")
                )
            self.pending[key] = self.pool.submit(convert, maps, name)
            return None

    def close(self):
        if self.pool:
            self.pool.shutdown(wait=True, cancel_futures=True)
