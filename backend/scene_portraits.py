"""Content-addressed generated appearances shared by the database, career and match projections."""

import json
from functools import lru_cache
from pathlib import Path

from . import lineup_photos

ROOT = Path(__file__).with_name("data")


@lru_cache(maxsize=1)
def catalog():
    return json.loads((ROOT / "heads-v1.json").read_bytes())


def synthetic(person):
    digest = catalog()["people"].get(person)
    if digest:
        return dict(
            image="/api/portraits/generated/" + digest,
            author="OpenAI ImageGen",
            synthetic=True,
            license="OpenAI Terms of Use",
            source=catalog()["source"],
            changes="Синтетический игровой портрет",
        )


def embedded_photo(pack, group, pid, row):
    photo = row.get("photo")
    if isinstance(photo, dict) and photo["image"].startswith("data:image/"):
        return {
            **photo,
            "image": f"/api/database/{pack['id']}/{pack['revision']}/media/{group}/{pid}",
        }
    return None


def index(pack, library, badges=None, warm=False, records=None):
    if records is None:
        records = {**pack["players"], **pack["staff"]}
    overrides = library.index(records)
    selected = {
        pid: row
        for pid, row in records.items()
        if pid not in overrides and not row.get("appearance")
    }
    result = library.flame.register(pack, badges or {}, selected, warm)
    for pid, row in records.items():
        if row.get("appearance"):
            result[pid] = dict(row["appearance"], synthetic=False)
    result.update(
        {
            pid: dict(asset, synthetic=False)
            for pid, asset in overrides.items()
            if not records[pid].get("appearance")
        }
    )
    for pid, photo in lineup_photos.index(library).items():
        if pid in result:
            result[pid]["lineupPhoto"] = photo
    return result


def read(digest):
    entry = catalog()["assets"].get(digest)
    if not entry:
        return None
    with (ROOT / "heads-v1.bin").open("rb") as file:
        file.seek(entry[0])
        return file.read(entry[1])


def match_appearances(domain, pack, library, badges):
    """Project an old checkpoint or a newly created domain person without rewriting the save."""
    records = {
        pid: pack["players"].get(pid, row) for pid, row in domain["players"].items()
    }
    entries = index(pack, library, badges, records=records)
    visuals = {}
    membership = {
        member["player"]: r["team"]
        for r in domain.get("rosters", {}).values()
        for member in r.get("members", [])
        if member.get("until") is None
    }
    for pid, row in domain["players"].items():
        visual = dict(row.get("visual") or {})
        if original := embedded_photo(pack, "players", pid, records[pid]):
            visual["photo"] = original
        head = visual.get("head") or ""
        if not head or head.startswith(
            ("/api/portraits/generated/", "/api/portraits/flame/")
        ):
            entry = entries.get(pid, {})
            visual.update(
                player=True,
                head=entry.get("image"),
                fit=records[pid].get("portraitFit"),
            )
            if entry.get("lineupPhoto"):
                visual["lineupPhoto"] = entry["lineupPhoto"]
        tid = membership.get(pid)
        kit = visual.get("kit") or {}
        if tid and tid in domain["teams"] and kit.get("id") != tid:
            team = domain["teams"][tid]
            visual["kit"] = (team.get("visual") or {}).get("kit") or dict(
                id=tid, name=team["name"]
            )
        elif not tid and domain.get("rosters"):
            visual.pop("kit", None)
        visuals[pid] = visual
    return visuals
