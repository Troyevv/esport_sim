"""Build from a clean locked frontend dist and the installed packaging environment."""

import hashlib
import tarfile
from urllib.request import urlretrieve
from importlib.metadata import distribution
import os
import platform
import shutil
import struct
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def offline_opencv(build):
    """Freeze the same image operators without the desktop Media Foundation DLLs."""
    wheels = build / "portrait-wheels"
    wheels.mkdir(exist_ok=True)
    subprocess.run(
        [sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:",
         "--dest", str(wheels), "opencv-contrib-python-headless==5.1.0.95"], check=True,
    )
    wheel = wheels / "opencv_contrib_python_headless-5.1.0.95-cp37-abi3-win_amd64.whl"
    with wheel.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != "9d9c1f0592c70377d510d436ec246432177cb02f4eee1c6d09fc89661bb133a9":
            raise ValueError("Unexpected OpenCV headless wheel")
    runtime = build / "portrait-opencv"
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(runtime)
    return runtime


def main():
    if (
        sys.platform != "win32"
        or platform.machine().upper() not in ("AMD64", "X86_64")
        or struct.calcsize("P") != 8
    ):
        raise SystemExit("Сборка требует 64-разрядный Windows x64 и Python x64.")
    subprocess.run([sys.executable, "-m", "tools.build_native"], cwd=ROOT, check=True)
    frontend = ROOT / "frontend" / "dist"
    if not (frontend / "index.html").is_file() or not any(
        (frontend / "assets").glob("*.js")
    ):
        raise SystemExit("Сначала соберите frontend через npm ci и npm run build.")
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    opencv = offline_opencv(build)
    # PyInstaller uses these for hash ordering and the Windows PE timestamp.
    epoch = (
        os.environ.get("SOURCE_DATE_EPOCH")
        or subprocess.check_output(
            ["git", "show", "-s", "--format=%ct", "HEAD"], cwd=ROOT, text=True
        ).strip()
    )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--onedir",
            "--windowed",
            "--noupx",
            "--name",
            "EsportSim",
            "--specpath",
            str(build),
            "--workpath",
            str(build / "freeze"),
            "--distpath",
            str(ROOT / "dist"),
            "--paths",
            str(opencv),
            "--paths",
            str(ROOT),
            "--add-data",
            f"{frontend}:frontend/dist",
            "--add-data",
            f"{ROOT / 'backend' / 'data'}:backend/data",
            "--add-data",
            f"{ROOT / 'backend/flame'}:backend/flame",
            "--add-data",
            f"{ROOT / 'frontend/src/kitArt.json'}:frontend/src",
            "--add-data",
            f"{ROOT / 'tools/scene_sources/kit-designs.json'}:tools/scene_sources",
            "--hidden-import",
            "backend._match_native",
            # Imported by the pybind11 module to locate the packaged Embree DLL.
            "--hidden-import",
            "backend.cs2_rays",
            "--exclude-module",
            "tests",
            "--collect-all",
            "embreex",
            "--add-binary",
            f"{distribution('embreex').locate_file('embreex.libs')}/*.dll:embreex.libs",
            "--collect-data",
            "mediapipe",
            "--collect-binaries",
            "mediapipe",
            "--collect-submodules",
            "uvicorn",
            str(ROOT / "backend" / "desktop.py"),
        ],
        cwd=ROOT,
        env={**os.environ, "SOURCE_DATE_EPOCH": epoch, "PYTHONHASHSEED": "0",
             "PYTHONPATH": os.pathsep.join((str(opencv), str(ROOT)))},
        check=True,
    )
    dist = ROOT / "dist"
    output = dist / "EsportSim"
    expected_cv = next((opencv / "cv2").glob("*.pyd"))
    frozen_cv = list(output.rglob(expected_cv.name))
    if len(frozen_cv) != 1 or frozen_cv[0].read_bytes() != expected_cv.read_bytes():
        raise RuntimeError("The offline OpenCV runtime did not reach the frozen package")
    for notice in (opencv / "cv2").glob("LICENSE*"):
        license_dir = output / "licenses" / "opencv-contrib-python-headless"
        license_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(notice, license_dir / notice.name)
    # Keep the upstream installation intact (including its license notices).
    # Run as a separate process, so the game and render script retain their own licenses.
    from backend.flame.render import blender_path
    renderer = blender_path()
    if not renderer or "Blender 4.3.2" not in subprocess.check_output([renderer, "--version"],text=True):
        raise SystemExit("Для автономной сборки нужен Blender 4.3.2. Укажите ESPORT_SIM_BLENDER.")
    shutil.copytree(Path(renderer).resolve().parent,output / "renderer",dirs_exist_ok=True)
    source_dir = output / "renderer-source"
    source_dir.mkdir(exist_ok=True)
    tarball=source_dir / "blender-4.3.2.tar.xz"
    urlretrieve("https://download.blender.org/source/"+tarball.name,tarball)
    with tarfile.open(tarball) as sources:
        if not any(n.endswith("/build_files/build_environment/cmake/versions.cmake") for n in sources.getnames()):
            raise RuntimeError("Неполный архив исходников Blender")
    from json import loads
    manifest = loads((ROOT / "backend/data/maps-runtime-26879581.json").read_bytes())
    source = ROOT / "resources/cs2/26879581"
    target = output / "resources/cs2/26879581"
    target.mkdir(parents=True, exist_ok=True)
    for name, expected in manifest.items():
        archive = source / (name + ".zip")
        with zipfile.ZipFile(archive) as files:
            for path, digest in expected.items():
                if hashlib.sha256(files.read(path)).hexdigest() != digest:
                    raise RuntimeError(f"Повреждён ресурс {name}/{path}")
        shutil.copyfile(archive, target / archive.name)
    for file in ("EsportSim.exe", "_internal/frontend/dist/index.html"):
        if not (output / file).is_file():
            raise RuntimeError(f"В сборке отсутствует {file}")
    if not list((output / "_internal/backend").glob("_match_native*.pyd")):
        raise RuntimeError("В сборке отсутствует нативный матчевый модуль")
    from PyInstaller.archive.readers import CArchiveReader

    binary = CArchiveReader(str(output / "EsportSim.exe"))
    modules = binary.open_embedded_archive("PYZ.pyz").toc
    if "backend.cs2_rays" not in modules:
        raise RuntimeError("В сборке отсутствует загрузчик Embree")
    if any(name.startswith("tests.reference_kernel") for name in modules) or any(
        name in modules for name in ("backend.match_ai", "backend.cs2_play", "backend.tactic_execution")
    ):
        raise RuntimeError("В ZIP обнаружена тестовая реализация матчевого ядра")
    for name in ("numpy","scipy","pillow","resvg-py"):
        dep=distribution(name)
        for file in dep.files or []:
            if file.is_absolute() or ".." in file.parts:
                continue
            if "licenses" in file.parts or file.name.upper().startswith(("LICENSE","COPYING","NOTICE")):
                destination=output/"licenses"/name/file
                destination.parent.mkdir(exist_ok=True,parents=True)
                shutil.copyfile(dep.locate_file(file),destination)
    shutil.copyfile(ROOT / "LICENSE", output / "LICENSE")
    shutil.copyfile(ROOT / "native/vendor/embree4/LICENSE.txt", output / "LICENSE-Embree.txt")
    shutil.copyfile(ROOT / "docs" / "TACTICS.md", output / "TACTICS.md")
    shutil.copyfile(ROOT / "docs" / "WORLD_R31.md", output / "WORLD_R31.md")
    shutil.copyfile(ROOT / "SOURCES.md", output / "SOURCES.md")
    guide = (ROOT / "docs" / "DATABASE_R32.md").read_text(encoding="utf-8")
    (output / "DATABASE_R32.md").write_text(
        guide.replace("../SOURCES.md", "SOURCES.md"), encoding="utf-8"
    )
    for name in (
        "BO1.md",
        "COMPETITIONS_R43.md",
        "STAFF_R51.md",
        "MAPS_R4.md",
        "MAPS_R4_QA.md",
        "MAPS_R4_AI.md",
        "CAREER_R33.md",
        "INTERFACE_R34.md",
        "INTERFACE_R34_QA.md",
        "SCENE_202611.md",
        "PORTRAITS_R575.md",
        "PORTRAITS_R32.md",
        "SCENE_ART_R32.md",
        "CLUBS_AND_KITS_R32.md",
        "PORTRAIT_FIT_R32.md",
        "TEAM_KIT_COVERAGE.csv",
        "PERSONAL_BADGES_R32.md",
        "PRIVATE_STUDIO_R32.md",
        "PRIVATE_STUDIO_COVERAGE.csv",
        "PRIVATE_STUDIO_SEARCH.csv",
        "CLUB_BADGE_SOURCES.md",
    ):
        doc = (ROOT / "docs" / name).read_text(encoding="utf-8")
        (output / name).write_text(
            doc.replace("../backend/flame/", "_internal/backend/flame/").replace("../backend/data/", "_internal/backend/data/").replace(
                "../frontend/public/scorebot/", "_internal/frontend/dist/scorebot/"
            ),
            encoding="utf-8",
        )
    source_tools = output / "tools"
    source_tools.mkdir(exist_ok=True)
    for script in ("cs2_map_sources.py", "cs2_world_sources.py"):
        shutil.copyfile(ROOT / "tools" / script, source_tools / script)
    exporter_source = source_tools / "cs2_export"
    exporter_source.mkdir(exist_ok=True)
    for name in ("Program.cs", "Physics.cs", "Dependencies.cs", "Cs2Export.csproj"):
        shutil.copyfile(ROOT / "tools" / "cs2_export" / name, exporter_source / name)
    screenshots = output / "screenshots"
    screenshots.mkdir(exist_ok=True)
    shutil.copytree(ROOT / "docs/screenshots/r575", screenshots / "r575", dirs_exist_ok=True)
    shutil.copytree(ROOT / "docs" / "screenshots" / "r34", screenshots / "r34", dirs_exist_ok=True)
    shutil.copyfile(ROOT / "docs" / "screenshots" / "r41-bo1.webp", screenshots / "r41-bo1.webp")
    for source in sorted((ROOT / "docs" / "screenshots").glob("*.png")):
        if not source.name.startswith(("r2-", "r32-", "r33-", "r41-")):
            continue
        shutil.copyfile(source, screenshots / source.name)
    archive = dist / "EsportSim-windows-x64.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        for path in sorted(output.rglob("*")):
            if path.is_file():
                entry = zipfile.ZipInfo(
                    path.relative_to(dist).as_posix(), time.gmtime(int(epoch))[:6]
                )
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.create_system = 0
                with path.open("rb") as source, bundle.open(entry, "w") as target:
                    shutil.copyfileobj(source, target)
    with archive.open("rb") as result:
        checksum = hashlib.file_digest(result, "sha256").hexdigest()
    print(f"{archive}  SHA-256 {checksum}")


if __name__ == "__main__":
    main()
