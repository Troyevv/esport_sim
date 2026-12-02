"""One preemptible local process per portrait queue. SQLite stays in the parent."""

from contextlib import contextmanager
from functools import lru_cache
import math
import multiprocessing
import os
from pathlib import Path
import threading
import traceback

import psutil


@lru_cache(maxsize=1)
def current_process():
    return psutil.Process()


def thread_budget():
    try:
        allowed = len(current_process().cpu_affinity())
    except (AttributeError, OSError, psutil.Error):
        allowed = os.cpu_count() or 1
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max":
            allowed = min(allowed, max(1, int(quota) // int(period)))
    except (OSError, ValueError):
        pass
    # Subtract this worker from measured load. Spare capacity returns to the
    # low-priority process during idle periods. The match gate overrides any budget.
    own = current_process().cpu_percent() / 100
    idle = math.ceil(allowed * (1 - psutil.cpu_percent() / 100) + own)
    return max(1, min(8, allowed, idle))


def serve(channel):
    # Only the portrait process owns these library pools.
    os.environ["OPENBLAS_NUM_THREADS"] = os.environ["OMP_NUM_THREADS"] = "1"
    try:
        owner = psutil.Process()
        owner.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
    except (psutil.Error, OSError):
        pass
    from .render import render, RendererUnavailable

    while True:
        try:
            args = channel.recv()
        except EOFError:
            return
        try:
            info = render(*args[:4], shared=args[4])
            channel.send(("ready", info))
        except (ImportError, RendererUnavailable) as exc:
            channel.send(("unavailable", str(exc)))
        except Exception:
            channel.send(("error", traceback.format_exc()))


class StudioProcess:
    def __init__(self):
        self.lock = threading.Condition()
        self.child = self.channel = None
        self.paused = self.closed = self.playback = False
        self.simulations = 0

    def set_match(self, active):
        with self.lock:
            self.playback = active
            self._update_pause()

    @contextmanager
    def simulation(self):
        with self.lock:
            self.simulations += 1
            self._update_pause()
        try:
            yield
        finally:
            with self.lock:
                self.simulations -= 1
                self._update_pause()

    def _update_pause(self):
        active = self.playback or self.simulations > 0
        if self.closed or self.paused == active:
            return
        self.paused = active
        if self.child and self.child.is_alive():
            try:
                process = psutil.Process(self.child.pid)
                if active:
                    process.suspend()
                else:
                    process.resume()
            except psutil.NoSuchProcess:
                pass
        self.lock.notify_all()

    def wait_idle(self):
        with self.lock:
            self.lock.wait_for(lambda: not self.paused or self.closed)
            return not self.closed

    def close(self):
        with self.lock:
            self.closed = True
            self.lock.notify_all()
            if self.child:
                if self.child.is_alive():
                    self.child.kill()
                self.child.join()

    def render(self, out, spec, cut, fit, shared):
        with self.lock:
            self.lock.wait_for(lambda: not self.paused or self.closed)
            if self.closed:
                raise InterruptedError("Studio shutdown")
            if self.child is None or not self.child.is_alive():
                if self.child:
                    self.child.join()
                    self.channel.close()
                ctx = multiprocessing.get_context("spawn")
                self.channel, remote = ctx.Pipe()
                self.child = ctx.Process(target=serve, args=(remote,), daemon=True)
                self.child.start()
                remote.close()
            self.channel.send((out, spec, cut, fit, shared))
        try:
            while not self.channel.poll(0.125):
                if self.closed:
                    raise InterruptedError("Studio shutdown")
                if not self.child.is_alive():
                    raise RuntimeError("Процесс рендера завершился до записи портрета")
            state, result = self.channel.recv()
        except (OSError, EOFError):
            if self.closed:
                raise InterruptedError("Studio shutdown") from None
            raise RuntimeError(
                "Процесс рендера завершился до записи портрета"
            ) from None
        if state == "unavailable":
            from .render import RendererUnavailable

            raise RendererUnavailable(result)
        if state != "ready":
            raise RuntimeError(result)
        return result
