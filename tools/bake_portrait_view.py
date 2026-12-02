"""Bake the studio's linear Rec.709 -> AgX sRGB view. Developer tool, OpenColorIO 2.4.2."""

import lzma
from pathlib import Path
import tempfile
import shutil

import numpy as np


def main():
    import PyOpenColorIO as ocio

    root = Path(__file__).resolve().parents[1]
    source = root / "tools/portrait-color"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        shutil.copyfile(source / "config.ocio", folder / "config.ocio")
        (folder / "luts").mkdir()
        shutil.copyfile(
            source / "xyz_E_to_D65.spimtx", folder / "luts/xyz_E_to_D65.spimtx"
        )
        (folder / "luts/AgX_Base_sRGB.cube").write_bytes(
            lzma.decompress((source / "AgX_Base_sRGB.cube.xz").read_bytes())
        )
        config = ocio.Config.CreateFromFile(str(folder / "config.ocio"))
        cpu = config.getProcessor(
            "Linear Rec.709", "AgX Base sRGB"
        ).getDefaultCPUProcessor()
        axis = np.expm1(np.linspace(0, np.log1p(128 * 32), 65)) / 128
        table = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"), axis=-1).astype(
            "f"
        )
        cpu.applyRGB(table)
        np.savez_compressed(
            root / "backend/flame/assets/studio-view.npz", rgb=table.astype("float16")
        )


if __name__ == "__main__":
    main()
