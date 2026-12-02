"""Reproduce the sample-count and wardrobe comparison sheets from benchmark output."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from backend import database, flame_wardrobe as wardrobe
from .reference import CASES


def sheet(rows, path):
    image = Image.new("RGB", (len(rows[0]) * 224, len(rows) * 310), "#17242b")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=13)
    for y, row in enumerate(rows):
        for x, (portrait, label) in enumerate(row):
            image.paste(
                portrait.resize((224, 280), Image.Resampling.LANCZOS),
                (224 * x, 310 * y),
            )
            draw.text((224 * x + 8, 310 * y + 282), label, font=font, fill="white")
    image.save(path, quality=96)


def club_gallery(run, out, db_path):
    with closing(
        sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        pack = database.get(db, database.STAFF_RELEASE, 1)
    clubs, marks = wardrobe.club_specs(pack, {}, None)
    teams = {team["name"]: team for team in clubs.values()}
    rows = []
    for mode, folder in (("Cycles", "cycles_t4_s24"), ("Embree", "native_t2_s8")):
        row = []
        for i in (0, 2):
            heads = []
            for name in ("Astralis", "The MongolZ"):
                team = teams[name]
                art = team["art"]
                texture = (
                    (
                        wardrobe.PUBLIC / "portraits/kits" / (team["id"] + ".webp")
                    ).read_bytes()
                    if art
                    else None
                )
                portrait = wardrobe.compose(
                    run / folder / "0" / str(i),
                    team["design"],
                    marks[team["emblem"]],
                    texture,
                    art["rig"] if art else {},
                    team["surface"],
                )
                heads.append(np.asarray(portrait)[:230])
                row.append((portrait, f"{mode} / {CASES[i][0]} / {name}"))
            assert np.array_equal(*heads)
        rows.append(row)
    sheet(rows, out / "club-kits.webp")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument(
        "--db", type=Path, help="Game database with the stock staff edition installed"
    )
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    rows = []
    for mode, folder in (("Cycles", "cycles_t4_s24"), ("Embree", "native_t4_s24")):
        row = []
        for i, (name, *_) in enumerate(CASES):
            with Image.open(args.run / folder / "0" / str(i) / "kit-0.png") as original:
                row.append((original.convert("RGB"), f"{mode} 24 spp   {name}"))
        rows.append(row)
    sheet(rows, args.out / "equal-samples.webp")
    row = []
    for i in (0, 2):
        for k, kit in enumerate(("Home", "Away")):
            with Image.open(
                args.run / "native_t2_s8" / "0" / str(i) / f"kit-{k}.png"
            ) as original:
                row.append((original.convert("RGB"), f"{CASES[i][0]}   {kit}"))
    sheet([row], args.out / "wardrobe.webp")
    if args.db:
        club_gallery(args.run, args.out, args.db)


if __name__ == "__main__":
    main()
