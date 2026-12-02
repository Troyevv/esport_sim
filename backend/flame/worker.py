"""One preemptible local process per portrait queue. SQLite stays in the parent."""

import math
import multiprocessing
import os
from pathlib import Path
import threading
import traceback

import psutil


def thread_budget():
    try:
        allowed = len(psutil.Process().cpu_affinity())
    except (AttributeError, OSError, psutil.Error):
        allowed = os.cpu_count() or 1
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max":
            allowed = min(allowed, max(1, int(quota) // int(period)))
    except (OSError, ValueError):
        pass
    # Reserve a core for the UI. Re-evaluate external pressure between portraits.
    idle = math.ceil(allowed * (1 - psutil.cpu_percent() / 100))
    return max(1, min(8, allowed - 1, idle))


def serve(channel):
    try:
        owner = psutil.Process()
        owner.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
    except (psutil.Error, OSError):
        pass
    from .render import render
    while True:
        try:
            args = channel.recv()
        except EOFError:
            return
        try:
            info = render(*args[:4], shared=args[4])
            channel.send((True, info))
        except Exception:
            channel.send((False, traceback.format_exc()))


class StudioProcess:
    def __init__(self):
        self.lock = threading.Condition()
        self.child = self.channel = None
        self.paused = self.closed = False

    def set_match(self, active):
        with self.lock:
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
            success, result = self.channel.recv()
        except (OSError, EOFError):
            if self.closed:
                raise InterruptedError("Studio shutdown") from None
            raise RuntimeError("Процесс рендера завершился до записи портрета") from None
        if not success:
            raise RuntimeError(result)
        return result
