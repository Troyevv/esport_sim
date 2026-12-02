"""Install the exact official renderer into a user-owned build cache without registering Blender."""

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

VERSION = "4.3.2"
MSI = "blender-4.3.2-windows-x64.msi"
SHA256 = "2c9326290887ef004fe71998d1fbb7fa6bc6f725d884f0e985e05c226f7db53c"
URL = "https://download.blender.org/release/Blender4.3/" + MSI


MIRRORS = (
    "https://download.blender.org/release/Blender4.3/",
    "https://ftp.nluug.nl/pub/graphics/blender/release/Blender4.3/",
    "https://mirror.clarkson.edu/blender/release/Blender4.3/",
)


def fetch_release(filename, destination, expected=None):
    errors = []
    for base in MIRRORS:
        try:
            request = Request(base + filename, headers={"User-Agent": "EsportSim/1.0"})
            with urlopen(request, timeout=60) as reader, destination.open("wb") as file:
                shutil.copyfileobj(reader, file)
            if expected:
                with destination.open("rb") as file:
                    if hashlib.file_digest(file, "sha256").hexdigest() != expected:
                        raise ValueError("archive checksum mismatch")
            elif not any(
                "blender-4.3.2-" in line
                for line in destination.read_text().splitlines()
            ):
                raise ValueError("invalid Blender checksum manifest")
            return
        except (OSError, ValueError) as exc:
            destination.unlink(missing_ok=True)
            errors.append(f"{base}: {exc}")
    raise RuntimeError("Blender download failed. " + " | ".join(errors))


def portable(cache):
    cache = Path(cache)
    target = cache / ("blender-" + VERSION)
    ready = next(target.rglob("blender.exe"), None)
    if ready:
        return ready
    cache.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        tmp = Path(tmp)
        local = cache / MSI
        installer = local if local.exists() else tmp / MSI
        if not installer.exists():
            print("Загрузка локального CPU-рендера Blender 4.3.2", flush=True)
            fetch_release(MSI, installer, SHA256)
        with installer.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != SHA256:
                raise RuntimeError("Контрольная сумма установщика Blender не совпала")
        extract = tmp / "expanded"
        subprocess.run(
            [
                "msiexec",
                "/a",
                str(installer.resolve()),
                "/qn",
                f"TARGETDIR={extract.resolve()}",
            ],
            check=True,
        )
        executable = next(extract.rglob("blender.exe"))
        if "Blender " + VERSION not in subprocess.check_output(
            [executable, "--version"], text=True
        ):
            raise RuntimeError("Из MSI извлечён несовместимый Blender")
        executable.parent.rename(target)
    return target / "blender.exe"
