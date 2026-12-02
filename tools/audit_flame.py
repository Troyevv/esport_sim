"""Generate contact sheets for every registered identity and mark in an installed edition."""

import argparse
import csv
import json
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from backend import database, club_art
from backend.flame.render import render, recipe
from backend.flame_library import appearance
from backend import flame_wardrobe as wardrobe


def contact(rows, folder, prefix, size, background):
    width, height = size
    page = 80
    for start in range(0, len(rows), page):
        part = rows[start : start + page]
        sheet = Image.new(
            "RGB", (width * 10, (height + 24) * ((len(part) + 9) // 10)), background
        )
        pen = ImageDraw.Draw(sheet)
        for i, (label, image) in enumerate(part):
            if image:
                with Image.open(image) as f:
                    icon = f.convert("RGBA")
                    icon.thumbnail((width - 4, height))
                    if (
                        prefix.startswith("badges-")
                        and label in wardrobe.BADGE_SURFACES
                    ):
                        mounted = Image.new(
                            "RGBA", icon.size, wardrobe.BADGE_SURFACES[label]
                        )
                        mounted.alpha_composite(icon)
                        icon = mounted
                    sheet.paste(
                        icon,
                        (
                            width * (i % 10) + (width - icon.width) // 2,
                            (height + 24) * (i // 10) + (height - icon.height) // 2,
                        ),
                        icon,
                    )
            pen.text(
                (3 + width * (i % 10), height + (height + 24) * (i // 10)),
                label[:20],
                fill="#8b8b8b",
                font=ImageFont.load_default(size=12),
            )
        sheet.save(folder / f"{prefix}-{start // page + 1:02}.webp", quality=84)


def audit(pack, folder, only_logos, workers=1):
    folder.mkdir(exist_ok=True, parents=True)
    brands, images = wardrobe.club_specs(pack, {}, None)
    logos = []
    rows = []
    for group in ("teams", "organizations"):
        for key, row in sorted(pack[group].items()):
            name = row["name"]
            canonical = club_art.ALIASES.get(name, name)
            art = club_art.catalog().get(canonical, {})
            src = art.get("sha256")
            file = club_art.ROOT / (src + ".png") if src else None
            if file:
                assert wardrobe.digest(file.read_bytes()) == src
            logos.append((name, file))
            rows.append(
                (
                    group,
                    key,
                    name,
                    art.get("kind", "missing"),
                    src,
                    art.get("source"),
                    art.get("decision"),
                    art.get(
                        "license",
                        "PD-textlogo" if art.get("kind") == "original" else "MIT",
                    ),
                    art.get("reviewed", "2026-11-25"),
                    art.get("upstreamSha256"),
                    art.get("previousSha256"),
                )
            )
    with (folder / "badges.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(
            (
                "group",
                "id",
                "name",
                "kind",
                "sha256",
                "source",
                "decision",
                "license",
                "source_review",
                "upstream_sha256",
                "previous_sha256",
            )
        )
        writer.writerows(rows)
    for bg, t in [("#17242b", "dark"), ("#f3f2ef", "light")]:
        contact(logos, folder, "badges-" + t, (98, 62), bg)
    if only_logos:
        return
    clubs = {}
    for _, r in sorted(
        pack["rosters"].items(), key=lambda pair: (pair[1]["date"], pair[0])
    ):
        for pid in r["players"]:
            clubs[pid] = r["team"]
    frames = folder / "frames"
    frames.mkdir(exist_ok=True)

    def frame(entry):
        group, pid, row = entry
        key = wardrobe.signature(pid)
        person = frames / (key + ".webp")
        metrics = frames / (key + ".json")
        if not (person.is_file() and metrics.is_file()):
            staff = group == "staff"
            seed = appearance(pid, row, date.fromisoformat(pack["asOf"]), staff)
            club = (
                brands.get(row.get("team") if staff else clubs.get(pid))
                if row.get("contract") != "free"
                else None
            )
            design = club["design"] if club else wardrobe.NEUTRAL
            art = club and club["art"]
            rig = (art or {}).get("rig", {})
            cut = (
                "jacket"
                if staff
                else rig.get("cut") or wardrobe.TEMPLATES[design["pattern"]]["cut"]
            )
            with tempfile.TemporaryDirectory() as tmp:
                plate = Path(tmp)
                info = render(
                    plate,
                    recipe(*seed),
                    cut if cut in ("polo", "v", "jacket") else "crew",
                    width=144,
                    samples=8,
                )
                (plate / "info.json").write_text(json.dumps(info))
                kit = (
                    (
                        wardrobe.PUBLIC / "portraits/kits" / (club["id"] + ".webp")
                    ).read_bytes()
                    if art
                    else None
                )
                img = wardrobe.compose(
                    plate,
                    design,
                    images.get(club["emblem"])
                    if club and club.get("badgeLicense") != "Условия Team Spirit"
                    else None,
                    kit,
                    rig,
                    club.get("surface") if club else None,
                )
                img.save(person, quality=87)
                metrics.write_text(json.dumps(info))
        return (row["name"], person), json.loads(metrics.read_text())["head"]

    entries = [
        (group, pid, row)
        for group in ("players", "staff")
        for pid, row in sorted(pack[group].items())
    ]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        result = list(pool.map(frame, entries))
    portraits, heads = zip(*result)
    contact(portraits, folder, "people", (105, 131), "#17242b")
    assert len(set(heads)) == len(heads)
    print("Unique neutral meshes:", len(set(heads)), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--db", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--logos-only", action="store_true")
    p.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    args = p.parse_args()
    with sqlite3.connect(f"{args.db.resolve().as_uri()}?mode=ro", uri=True) as db:
        audit(
            database.get(db, database.STAFF_RELEASE, 1),
            args.out,
            args.logos_only,
            args.workers,
        )
