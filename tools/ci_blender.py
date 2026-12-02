"""Install Blender 4.3.2 from an upstream binary mirror and expose it to CI."""

import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from tools.windows_blender import ZIP_SHA256, fetch_release


def main():
    directory = Path(os.environ["RUNNER_TEMP"]) / "esport-blender"
    directory.mkdir(exist_ok=True)
    windows = sys.platform == "win32"
    filename = "blender-4.3.2-" + ("windows-x64.zip" if windows else "linux-x64.tar.xz")
    hashes = directory / "blender-4.3.2.sha256"
    fetch_release(hashes.name, hashes)
    expected = next(
        parts[0]
        for line in hashes.read_text().splitlines()
        if (parts := line.split()) and parts[-1].lstrip("*") == filename
    )
    if windows and expected != ZIP_SHA256:
        raise ValueError("Pinned Blender ZIP digest differs from the official release")
    archive = directory / filename
    fetch_release(filename, archive, expected)
    if windows:
        # The portable ZIP preserves the complete official renderer layout.
        with zipfile.ZipFile(archive) as z:
            z.extractall(directory)
    else:
        with tarfile.open(archive) as tar:
            tar.extractall(directory, filter="data")
    exe = next(
        p
        for p in directory.rglob("blender.exe" if windows else "blender")
        if p.is_file()
    )
    subprocess.run([str(exe), "--version"], check=True)
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as f:
        f.write(f"ESPORT_SIM_BLENDER={exe}\n")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"::error::{type(exc).__name__}: {exc}", flush=True)
        raise
