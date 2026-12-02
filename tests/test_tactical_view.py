import json
from copy import deepcopy

import numpy as np
import pytest

from backend import cs2_maps, match, native_match_state
from tools.build_tactical_map import clip_plane, visible


def test_cutaway_clips_crossing_faces_without_moving_surviving_vertices():
    triangle = np.array([[[0.0, 0.0, 0.0], [8.0, 0.0, 80.0], [0.0, 8.0, 0.0]]])
    faces, tags = clip_plane(triangle, np.array([7]), 40 - triangle[:, :, 2])
    assert len(faces) == 2 and list(tags) == [7, 7]
    assert set(map(tuple, faces.reshape(-1, 3))) == {
        (0, 0, 0),
        (0, 8, 0),
        (4, 0, 40),
        (4, 4, 40),
    }
    base = dict(entity="world", tags=[], group="Default", instance=-1)
    assert visible(base, {-1})
    for change in (
        dict(tags=["playerclip"]),
        dict(tags=["sky"]),
        dict(group="ConditionallySolid"),
        dict(instance=43),
    ):
        assert not visible(base | change, {-1})


@pytest.mark.skipif(
    "de_mirage" not in cs2_maps.installed(), reason="Нужен установленный Mirage"
)
def test_pose_projection_and_offline_inspection_leave_no_private_trace_in_live_game():
    from tools.record_tactical import inspect_actor

    w = match.initial(53, map_id="de_mirage")
    owner = native_match_state.open_game(w)
    owner.advance(150)
    checkpoint = owner.snapshot()
    state = json.loads(checkpoint)
    expected = deepcopy(state)
    lookup = {a["id"]: a for a in state["agents"]}
    evidence = inspect_actor(
        state["agents"][0], state, lookup, cs2_maps.get("de_mirage")
    )
    assert evidence["rays"] and evidence["path"] == [
        p[:3] for p in state["agents"][0]["path"]
    ]
    for side in ("CT", "T"):
        projection = match.project(state, side)
        visible_ids = {
            i
            for a in state["agents"]
            if a["team"] == side and a["hp"]
            for i in a["visible"]
        }
        for actor in projection["agents"]:
            if actor["team"] == side:
                assert actor["poseV1"]["reloadUntil"] == lookup[actor["id"]]["reloadAt"]
            else:
                assert actor["id"] in visible_ids and "poseV1" not in actor
            assert not {"rays", "path", "decision", "groupDuty", "dest"} & actor.keys()
    assert state == expected and owner.snapshot() == checkpoint
    resumed = native_match_state.open_game(state)
    resumed.advance(100)
    owner.advance(100)
    assert owner.snapshot() == resumed.snapshot()


@pytest.mark.skipif("de_mirage" not in cs2_maps.installed(), reason="Нужен комплект физических карт")
def test_career_observer_follows_club_across_transports_saves_and_maps(tmp_path):
    from fastapi.testclient import TestClient
    from backend import career, match_score, series
    from backend.server import create_app
    from tests.test_series import act

    origin = "http://127.0.0.1"
    app = create_app(tmp_path / "observer.sqlite")
    with TestClient(app, base_url=origin, client=("127.0.0.1", 50000)) as client:
        store = app.state.store
        pack = store.careers.pack(["austin-registration", 1])
        club = next(iter(career.roster_index(pack)))
        act(store, "career-create", dict(id=pack["id"], revision=1, scope="full",
                                         name="Тренер", mode="owner", team=club))
        state = store.read()
        c = state["career"]
        event = next(e for e in c["queue"] if club in e["teams"] and e.get("bestOf", 1) > 1)
        c.update(queue=[event], date=event["date"])
        store.write(state)
        act(store, "career-play")
        act(store, "series-veto", {"delegate": "captain"})
        act(store, "series-next")

        def verify(frame):
            assert frame["fixtureId"] == event["id"]
            world = frame["world"]
            side = next(team["side"] for team in world["match"]["clubs"] if team["id"] == club)
            assert world["view"] == side and world["observerClub"] == club
            own = [a for a in world["agents"] if a["team"] == side]
            seen = {ident for a in own if a["alive"] for ident in a["visible"]}
            assert len(own) == 5 and all("hp" in a for a in own)
            for a in world["agents"]:
                if a not in own:
                    assert a["id"] in seen and not a["knowledge"]
                    assert not {"hp", "poseV1", "path", "dest", "decision"} & a.keys()
            assert set(world["match"]["plans"]) <= {side}
            return world

        first = verify(client.get("/api/state").json())
        assert len(first["agents"]) == 5
        # Connect to the real ASGI handler. Finish each connection with a peer
        # disconnect and wait for the publisher to stop before reconnecting.
        async def subscription(requested):
            import asyncio

            inbound = asyncio.Queue()
            await inbound.put({"type": "websocket.connect"})
            messages = []
            async def send(message):
                if message["type"] == "websocket.send":
                    messages.append(json.loads(message["text"]))
                    await inbound.put({"type": "websocket.disconnect", "code": 1000})
            scope = {"type": "websocket", "scheme": "ws", "path": "/api/stream",
                     "query_string": f"view={requested}".encode(), "client": ("127.0.0.1", 50000),
                     "headers": [(b"host", b"127.0.0.1"), (b"origin", origin.encode())]}
            await asyncio.wait_for(app(scope, inbound.get, send), 5)
            return messages

        for requested in ("full", "T", "CT"):
            frames = client.portal.call(subscription, requested)
            assert len(frames) == 1 and verify(frames[0]) == first
        act(store, "save")
        act(store, "timeout")
        assert verify(client.get("/api/state?view=full").json())["match"]["phase"] == "timeout"
        act(store, "load")
        assert verify(client.get("/api/state").json()) == first

        # A streamed motion batch may only contain continuously visible agents.
        def play_batch():
            act(store, "speed", 8)
            act(store, "start")
            assert store.tick()
            frame = store.snapshot("full")
            act(store, "pause")
            return frame
        moved = verify(client.portal.call(play_batch))
        assert set(moved["motion"]["tracks"]) == {a["id"] for a in moved["agents"]}
        act(store, "load")
        state = store.read()
        saved = deepcopy(state["world"])
        # Exercise the native side assignment at regulation and overtime boundaries.
        for n in (12, 13, 25, 28, 31, 34):
            state["world"] = native_match_state.start_round(dict(saved, round=n-1), cs2_maps.for_match(saved))
            store.write(state)
            w = verify(client.get("/api/state?view=full").json())
            assert w["match"]["round"] == n
            assert w["view"] == match_score.side_for(state["world"], club)
        state["world"] = saved
        owner = native_match_state.open_game(saved)
        while owner.advance(512) == 512:
            pass
        finished = json.loads(owner.snapshot())
        assert finished["phase"] == "finished"
        series.finish_map(finished)
        state["world"] = finished
        store.write(state)
        history = verify(client.get("/api/state").json())["match"]["history"]
        for row in history:
            side = row["side"] if row["winnerTeamId"] == club else ("CT" if row["side"] == "T" else "T")
            assert set(row["economy"]) == {side}
        act(store, "series-next")
        following = verify(client.get("/api/state").json())
        assert following["map"]["id"] != first["map"]["id"]

        act(store, "career-lab")
        act(store, "match", {"seed": 53, "map": "de_mirage"})
        lab = client.get("/api/state").json()["world"]
        assert lab["view"] == "full" and "observerClub" not in lab and len(lab["agents"]) == 10


@pytest.mark.skipif("de_mirage" not in cs2_maps.installed(), reason="Нужен установленный Mirage")
def test_archive_radar_resolves_exact_build(tmp_path):
    from fastapi.testclient import TestClient
    from backend.server import create_app

    with TestClient(create_app(tmp_path / "archive.sqlite"), base_url="http://127.0.0.1",
                    client=("127.0.0.1", 50000)) as client:
        root = "/api/maps/de_mirage"
        current = client.get(f"{root}/{cs2_maps.BUILD}/radar.png")
        assert current.status_code == 200 and current.content == client.get(f"{root}/radar.png").content
        assert client.get(f"{root}/{cs2_maps.BUILD-1}/radar.png").status_code == 404
        assert client.get(f"{root}/tactical/{cs2_maps.BUILD-1}/v1/mobile.mesh.gz").status_code == 404
