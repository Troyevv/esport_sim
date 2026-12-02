"""Compare every rendered face crop in a completed FLAME audit and inspect the nearest pairs."""

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend import database, flame_wardrobe as wardrobe
from backend.flame.anatomy import look
from backend.flame.styling import details
from backend.flame_library import appearance


def compare(pack, folder, out):
    out.mkdir(exist_ok=True, parents=True)
    names = []
    faces = []
    files = []
    hashes = []
    geometry = []
    grooms = Counter()
    beards = Counter()
    sexes = Counter()
    ages = []
    groups = Counter()
    for group in ("players", "staff"):
        for pid, row in sorted(pack[group].items()):
            f = folder / "frames" / (wardrobe.signature(pid) + ".webp")
            info = f.with_suffix(".json")
            if not (f.is_file() and info.is_file()):
                raise FileNotFoundError(f"Missing portrait or metrics for {pid}")
            img = Image.open(f).convert("RGB")
            w, h = img.size
            details_json = json.loads(info.read_bytes())
            geometry.append(details_json["head"])
            grooms[details_json["groom"]] += 1
            crop = img.crop((w * 0.29, h * 0.17, w * 0.70, h * 0.65))
            hashes.append(hashlib.sha256(crop.tobytes()).hexdigest())
            small = np.array(
                crop.convert("L").resize((32, 32), Image.Resampling.LANCZOS)
            ).astype("float32")
            freq = cv2.dct(small)[:12, :12].ravel()[1:]
            faces.append(np.packbits(freq > np.median(freq)))
            names.append((row["name"], pid))
            files.append(f)
            _, age, sex = appearance(
                pid, row, date.fromisoformat(pack["asOf"]), group == "staff"
            )
            agecat = (
                "18–24"
                if age < 25
                else "25–34"
                if age < 35
                else "35–49"
                if age < 50
                else "50+"
            )
            ages.append(agecat)
            sexes[sex] += 1
            groups[group] += 1
            beards[details(pid, age, sex, look(pid, age, sex)["hair"])["beard"]] += 1
    arr = np.array(faces)
    lut = np.array([i.bit_count() for i in range(256)], dtype=np.uint8)
    nearest = []
    for i in range(len(arr) - 1):
        distances = lut[arr[i + 1 :] ^ arr[i]].sum(axis=1)
        j = distances.argmin()
        nearest.append((int(distances[j]), i, i + 1 + int(j)))
    chosen = []
    used = set()
    for dist, i, j in sorted(nearest):
        if {i, j} & used:
            continue
        chosen.append((dist, i, j))
        used.update([i, j])
        if len(chosen) == 12:
            break
    img = Image.new("RGB", (900, 692), "#17242b")
    pen = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=13)
    for k, (dist, i, j) in enumerate(chosen):
        for c, idx in enumerate((i, j)):
            x = 300 * (k % 3) + c * 144
            y = 173 * (k // 3)
            with Image.open(files[idx]) as f:
                a = f.convert("RGB")
                a = a.crop((15, 7, 130, 143))
                img.paste(a, (x + 10, y + 6))
            pen.text((x + 10, y + 145), names[idx][0][:17], fill="white", font=font)
    img.save(out / "closest.webp", quality=92)
    report = dict(
        records=dict(groups),
        unique_head_meshes=len(set(geometry)),
        unique_face_pixels=len(set(hashes)),
        grooms=grooms,
        facial_hair=beards,
        model_morphology=sexes,
        model_age=Counter(ages),
        minimum_phash_distance=chosen[0][0],
        phash_bits=143,
        closest=[dict(distance=d, people=[names[i], names[j]]) for d, i, j in chosen],
    )
    (out / "audit.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument(
        "--frames-dir",
        required=True,
        type=Path,
        help="Directory produced by tools.audit_flame",
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    with sqlite3.connect(f"{args.db.resolve().as_uri()}?mode=ro", uri=True) as db:
        compare(database.get(db, database.STAFF_RELEASE, 1), args.frames_dir, args.out)
