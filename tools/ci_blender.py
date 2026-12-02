"""Install the official Blender 4.3.2 into the CI runner's temporary directory."""

import hashlib
import os
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path


def main():
    directory = Path(os.environ["RUNNER_TEMP"]) / "esport-blender"
    directory.mkdir(exist_ok=True)
    release = "https://download.blender.org/release/Blender4.3/"
    windows = sys.platform == "win32"
    filename = "blender-4.3.2-" + ("windows-x64.msi" if windows else "linux-x64.tar.xz")
    if windows:
        from tools.windows_blender import portable

        exe = portable(directory)
    else:
        with urllib.request.urlopen(
            release + "blender-4.3.2.sha256", timeout=60
        ) as response:
            entries = [
                line.split()
                for line in response.read().decode().splitlines()
                if line.strip()
            ]
        expected = next(
            check for check, name in entries if name.lstrip("*") == filename
        )
        archive = directory / filename
        urllib.request.urlretrieve(release + filename, archive)
        with archive.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                raise RuntimeError("Blender archive checksum mismatch")
        with tarfile.open(archive) as tar:
            tar.extractall(directory, filter="data")
        exe = next(p for p in directory.rglob("blender") if p.is_file())
    subprocess.run([str(exe), "--version"], check=True)
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as f:
        f.write(f"ESPORT_SIM_BLENDER={exe}\n")


if __name__ == "__main__":
    main()
