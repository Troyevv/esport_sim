import io
import json
import time
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from backend import flame_wardrobe as wardrobe, scene_portraits
from backend.flame.render import blender_path
from backend.portrait_library import PortraitLibrary


def scene():
    return dict(
        id="custom",
        revision=1,
        asOf="2026-06-02",
        players={"rookie": {"name": "Rookie", "born": "2004-01-01"}},
        staff={},
        rosters={},
        organizations={},
        teams={
            tid: {
                "name": tid,
                "kit": {"primary": color, "accent": "#dfc384", "pattern": "plain"},
            }
            for tid, color in (("red", "#983c42"), ("blue", "#284276"))
        },
    )


def wait_frame(studio, ref, team):
    person, edition = ref.split("?")[0].split("/")[-2:]
    end = time.monotonic() + 180
    while time.monotonic() < end:
        status, body = studio.frame(person, edition, team, None, {}, False)
        if status == 200:
            return body
        assert status == 202, body
        time.sleep(0.2)
    pytest.fail("No background portrait after three minutes")


@pytest.mark.skipif(
    not blender_path(), reason="Blender 4.x required for the CPU rendering acceptance"
)
def test_transfer_new_person_reopen_and_neutral_geometry(tmp_path):
    tmp_path = tmp_path / "Профиль студии"
    tmp_path.mkdir()
    library = PortraitLibrary(tmp_path / "pictures.sqlite")
    p = scene()
    try:
        index = scene_portraits.index(p, library)
        head = index["rookie"]["image"]
        red = wait_frame(library.flame, head, "red")
        blue = wait_frame(library.flame, head, "blue")
        free = wait_frame(library.flame, head, "")
        before = json.loads((red.parent / "info.json").read_text())
        assert red.parent == blue.parent == free.parent
        arrays = [np.array(Image.open(f)) for f in (red, blue, free)]
        for other in arrays[1:]:
            assert np.array_equal(arrays[0][:230], other[:230])
            assert (arrays[0][-80:] != other[-80:]).mean() > 0.4
        p["teams"]["v-neck"] = {
            "name": "V",
            "kit": dict(primary="#224466", accent="#ccbb66", pattern="sash"),
        }
        p["revision"] += 1
        updated = scene_portraits.index(p, library)["rookie"]["image"]
        different_cut = wait_frame(library.flame, updated, "v-neck")
        assert different_cut.parent != red.parent
        assert np.array_equal(
            np.array(Image.open(different_cut))[:230], arrays[0][:230]
        )
        assert (
            json.loads((different_cut.parent / "info.json").read_text())["posed"]
            == before["posed"]
        )
        p["players"]["intake-2041"] = {
            "name": "New",
            "born": "2007-09-10",
            "portraitSex": "F",
        }
        new = scene_portraits.index(p, library)["intake-2041"]["image"]
        new_file = wait_frame(library.flame, new, "blue")
        assert (
            json.loads((new_file.parent / "info.json").read_text())["head"]
            != before["head"]
        )
        old_time = red.stat().st_mtime_ns
    finally:
        library.close()
    reopened = PortraitLibrary(tmp_path / "pictures.sqlite")
    try:
        assert scene_portraits.index(p, reopened)["rookie"]["image"] == updated
        assert wait_frame(reopened.flame, head, "red").stat().st_mtime_ns == old_time
        with closing(reopened.connection()) as db:
            rows = [
                json.loads(r[0]) for r in db.execute("SELECT recipe FROM flame_people")
            ]
        assert len(rows) == 2 and all(len(r["beta"]) == 60 for r in rows)
    finally:
        reopened.close()


def test_explicit_photo_preserved_and_local_logo_palette(tmp_path):
    library = PortraitLibrary(tmp_path / "pictures.sqlite")
    try:
        pack = scene()
        pack["players"]["rookie"]["appearance"] = {"image": "data:image/png;base64,abc"}
        assert scene_portraits.index(pack, library)["rookie"]["image"].startswith(
            "data:"
        )
        icon = Image.new("RGBA", (16, 16))
        icon.paste((186, 27, 42, 255), (3, 3, 12, 12))
        file = io.BytesIO()
        icon.save(file, "PNG")
        assert wardrobe.palette(file.getvalue())["accent"] == "#ba1b2a"
        assert wardrobe.palette(None) == wardrobe.NEUTRAL
        assert len(wardrobe.TEMPLATES) == 12
    finally:
        library.close()


def test_checkpoint_projection_preserves_save_and_registers_new_match_member(tmp_path):
    import copy
    from backend.scene_portraits import match_appearances

    library = PortraitLibrary(tmp_path / "pictures.sqlite")
    pack = scene()
    domain = {
        "players": {
            "rookie": {
                "name": "Rookie",
                "visual": {"head": "/api/portraits/generated/old"},
            },
            "next-season": {"name": "Youth", "ageEstimate": 18},
        },
        "teams": pack["teams"],
        "rosters": {
            "r": {
                "team": "blue",
                "members": [{"player": "rookie"}, {"player": "next-season"}],
            }
        },
    }
    saved = copy.deepcopy(domain)
    try:
        shown = match_appearances(domain, pack, library, {})
        assert domain == saved
        for pid in domain["players"]:
            assert shown[pid]["head"].startswith("/api/portraits/flame/")
            assert shown[pid]["kit"]["id"] == "blue"
        domain["rosters"]["r"]["team"] = "red"
        changed = match_appearances(domain, pack, library, {})
        assert changed["rookie"]["head"] == shown["rookie"]["head"]
        assert changed["rookie"]["kit"]["id"] == "red"
    finally:
        library.close()


def test_registered_colours_academy_and_unbranded_free_fallback():
    pack = scene()
    pack["organizations"] = {"org": {"name": "Vitality"}}
    pack["teams"] = {
        "main": {"name": "Vitality", "teamType": "main", "organization": "org"},
        "youth": {"name": "Junior", "teamType": "academy", "organization": "org"},
        "mongolz": {"name": "The MongolZ"},
        "unknown": {"name": "Unbranded roster"},
    }
    clubs, _ = wardrobe.club_specs(pack, {}, None)
    assert clubs["main"]["design"] == clubs["youth"]["design"]
    assert (
        clubs["main"]["design"]["accent"]
        == wardrobe.designs()["Team Vitality"]["accent"]
    )
    assert (
        clubs["mongolz"]["design"]["accent"]
        == wardrobe.BRAND_PALETTES["The MongolZ"]["accent"]
    )
    assert clubs["unknown"]["design"] == wardrobe.NEUTRAL
    pack["teams"]["youth"]["kit"] = dict(
        primary="#123456", accent="#fedcba", pattern="panels"
    )
    assert (
        wardrobe.club_specs(pack, {}, None)[0]["youth"]["design"]
        == pack["teams"]["youth"]["kit"]
    )


def test_imported_player_photo_and_staff_head_remain_local_and_credited(tmp_path):
    import base64

    from fastapi.testclient import TestClient
    from backend import database
    from backend.server import create_app
    from tools.import_scene import starter

    pack = starter()
    pack["id"] = "personal-pictures"
    pid = next(iter(pack["players"]))
    sid = next(iter(pack["staff"]))
    png = io.BytesIO()
    Image.new("RGBA", (240, 280), (122, 85, 65, 123)).save(png, "PNG")
    original = {
        "image": "data:image/png;base64," + base64.b64encode(png.getvalue()).decode(),
        "author": "Local artist",
        "source": "https://example.org/studio",
        "license": "CC0",
        "changes": "",
    }
    pack["players"][pid]["photo"] = original
    pack["staff"][sid]["appearance"] = original
    origin = "http://127.0.0.1"
    app = create_app(tmp_path / "career.sqlite")
    with TestClient(app, base_url=origin, client=("127.0.0.1", 50000)) as client:

        def install(edition):
            return client.post(
                "/api/database/import",
                headers={"Origin": origin},
                content=database.encode(database.envelope(edition)),
            )

        assert install(pack).status_code == 200
        root = "/api/database/personal-pictures/1/media/"
        for url in (root + "players/" + pid, root + "staff-appearance/" + sid):
            response = client.get(url)
            assert response.headers["content-type"] == "image/png"
            assert response.content == png.getvalue()
        domain = {"players": {pid: {}}, "teams": {}, "rosters": {}}
        shown = scene_portraits.match_appearances(
            domain, pack, app.state.store.portraits, {}
        )[pid]
        assert shown["photo"] == {**original, "image": root + "players/" + pid}
        assert shown["head"].startswith("/api/portraits/flame/")
        assert domain["players"][pid] == {}
        pack["revision"] += 1
        pack["staff"][sid]["appearance"] = {
            **original,
            "image": "https://example.org/photo.png",
        }
        assert install(pack).status_code == 422
