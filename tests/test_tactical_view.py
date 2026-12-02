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
