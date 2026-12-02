"""Policy 13 measured at native action, tick, checkpoint and observer boundaries."""
from copy import deepcopy
import json
from math import dist
from pathlib import Path

import pytest

from backend import cs2_maps, match, match_rules, native_match_state, tactics
from tools.review_movement import clutch
from tools.trace_match_orders import xyz

TABLE = json.loads((Path(match.__file__).parent / "data/cs2-motion-2000950.json").read_bytes())
requires_dust = pytest.mark.skipif("de_dust2" not in cs2_maps.installed(), reason="Нужна установленная Dust II")


def board(w, kind, goal):
    w["plans"]["T"]["board"] = dict(id="speed-probe", revision=1, map=w.get("mapId", "depo"),
                                    slots=[[tactics.step(kind, goal)], [], [], [], []])
    for a in w["agents"][:5]:
        a.update(stepIndex=0, stepReady=0, stepUntil=None)


def step(w):
    owner = native_match_state.open_game(w)
    ident = w["agents"][0]["id"]
    assert json.loads(owner.board_step(ident, json.dumps(w["bomb"]), []))[0] == "move"
    return json.loads(owner.snapshot())


@pytest.fixture(scope="module")
def dust():
    w = match.initial(17, map_id="de_dust2")
    match.advance(w, 45)
    return w


@requires_dust
@pytest.mark.parametrize("kind,ratio", [("move", .52), ("exit", 1.)])
def test_equipped_limits_on_the_same_portal(dust, kind, ratio):
    assert TABLE["build"] == cs2_maps.BUILD and TABLE["client"] == 2000950
    assert TABLE["weapons"].keys() == set(match_rules.WEAPONS) | {"Knife"}
    for gun in match_rules.WEAPONS:
        w = deepcopy(dust)
        a = w["agents"][0]
        a["weapon"] = gun
        player = w["domain"]["players"][a["playerId"]]
        player["skills"]["movement"] = 100
        player["fatigue"] = 0
        for mate in w["agents"][1:5]:
            mate["hp"] = 0
        board(w, kind, cs2_maps.get("de_dust2").site_points["A"])
        result = step(w)["agents"][0]
        assert result["motion"]["knife"] is False
        assert result["motion"]["mode"] == ("walk" if kind == "move" else "run")
        expected = TABLE["weapons"][gun]["run"] * ratio
        assert dist(xyz(a), xyz(result)) * 10 * cs2_maps.UNIT == pytest.approx(expected)


@requires_dust
def test_knife_recovery_prevents_immediate_shot_and_survives_restart(dust):
    w = deepcopy(dust)
    a = w["agents"][0]
    a.update(weapon="Negev", ready=0)
    goal = cs2_maps.get("de_dust2").site_points["A"]
    # A teammate further along the same route screens this long transit.
    partner = w["agents"][1]
    for index, key in enumerate(("x", "y", "z")):
        partner[key] = a[key] + .08 * (goal[index] - a[key])
    board(w, "exit", goal)
    drawn = step(w)
    assert drawn["agents"][0]["motion"]["knife"]
    target = {k: w["agents"][5][k] for k in ("id", "x", "y", "z")}
    attack = json.dumps([dict(actor=a["id"], kind="shoot", target=target)])
    owner = native_match_state.open_game(drawn)
    owner.resolve_actions(attack)
    assert json.loads(owner.snapshot())["agents"][0]["ammo"] == a["ammo"]
    drawn["agents"][0]["knowledge"]["contact"] = dict(x=a["x"], y=a["y"], z=a["z"], tick=w["tick"], source="Радио")
    armed = step(drawn)
    assert armed["agents"][0]["ready"] == w["tick"] + 11
    assert not armed["agents"][0]["motion"]["knife"]
    del armed["agents"][0]["knowledge"]["contact"]
    owner = native_match_state.open_game(armed)
    owner.resolve_actions(attack)
    assert json.loads(owner.snapshot())["agents"][0]["ammo"] == a["ammo"]
    armed["tick"] = armed["agents"][0]["ready"]
    owner = native_match_state.open_game(armed)
    owner.resolve_actions(attack)
    assert json.loads(owner.snapshot())["agents"][0]["ammo"] == a["ammo"] - 1
    # Resume in mid-draw, before the gun is available.
    armed["tick"] = w["tick"] + 3
    owners = [native_match_state.open_game(deepcopy(armed)) for _ in range(2)]
    owners[0].advance(32)
    owners[1].advance(7)
    resumed = native_match_state.open_game(json.loads(owners[1].snapshot()))
    resumed.advance(25)
    assert json.loads(owners[0].snapshot()) == json.loads(resumed.snapshot())


@pytest.mark.skipif("de_inferno" not in cs2_maps.installed(), reason="Нужна установленная Inferno")
@pytest.mark.parametrize("seed", [17, 2, 56800])
def test_last_carrier_uses_report_after_delivery(seed):
    result = clutch("de_inferno", 206, seed)
    assert result["observed"] == result["kill"] == 200 and result["due"] == 204
    assert result["report"]["source"] == "Радио"
    assert any(r["route"] and r["route"]["occupied"] == "B" and r["route"]["observed"] == 200
               for r in result["trace"])
    assert result["plant"] == "A"
    areas = [r["area"] for r in result["trace"]]
    assert sum({a, b} == {525, 594} for a, b in zip(areas, areas[1:])) <= 1


def test_project_confirmed_equipment_only_to_observers():
    w = match.initial(17)
    match.advance(w, 46)
    a = w["agents"][0]
    a["motion"].update(knife=True, mode="run", speed=240)
    for actor in w["agents"][5:]:
        actor["visible"] = []
    assert a["id"] not in {p["id"] for p in match.project(w, "CT")["agents"]}
    w["agents"][5]["visible"] = [a["id"]]
    marker = next(p for p in match.project(w, "CT")["agents"] if p["id"] == a["id"])
    assert marker["weapon"] == "Knife"
    assert marker["motionV1"] == dict(equipped="Knife", mode="run", speed=240, scoped=False)


@pytest.mark.parametrize("order,nearby,mode,speed,audible", [
    ("exit", False, "run", 240., True),
    ("move", False, "walk", 124.8, False),
    ("move", True, "crouch", 81.6, False),
])
def test_listener_detects_only_running_footsteps(order, nearby, mode, speed, audible):
    w = match.initial(17)
    match.advance(w, 45)
    for actor in w["agents"]:
        actor.update(hp=0, utility=[], visible=[], knowledge={})
    actor, listener = w["agents"][0], w["agents"][5]
    actor.update(hp=100, x=35, y=25, heading=0, ammo=20, weapon="Glock", path=[], dest=None)
    listener.update(hp=100, x=55, y=55, heading=2, blind=1000, path=[], dest=None)
    w["bomb"]["carrier"] = actor["id"]
    board(w, order, (45 if nearby else 95, 25))
    if nearby:
        actor["knowledge"]["CT1"] = dict(id="CT1", x=50, y=50, z=0, tick=45, source="Радио", confidence=.8)
    owner = native_match_state.open_game(w)
    previous = (35, 25)
    for _ in range(5):
        owner.advance(1)
        state = json.loads(owner.snapshot())
        a, e = state["agents"][0], state["agents"][5]
        pos = (a["x"], a["y"])
        assert a["motion"]["mode"] == mode
        assert a["motion"]["speed"] == pytest.approx(dist(previous, pos) * 128)
        assert a["motion"]["speed"] == pytest.approx(speed)
        assert not e["visible"]
        previous = pos
    cue = e["knowledge"].get("Шум · Шаги")
    assert bool(cue) is audible
    if cue:
        assert cue["source"] == "Слух" and cue["tick"] == 49


@pytest.mark.parametrize("weapon,role,range_units,expected", [
    ("Nova", "support", 1200, "Glock"),
    ("Nova", "support", 180, "Nova"),
    ("AWP", "entry", 180, "Glock"),
    ("AWP", "awper", 180, "AWP"),
])
def test_firearm_selection_uses_own_visible_contact(weapon, role, range_units, expected):
    from tests.test_individual_decision import decide

    w = match.initial(17)
    match.advance(w, 45)
    a = w["agents"][0]
    a.update(weapon=weapon, ammo=5, ready=0, playingRole=role,
             holster={"weapon": "Glock", "ammo": 8, "reserve": 20})
    target = w["agents"][5]["id"]
    a["knowledge"][target] = dict(id=target, source="Зрение", x=a["x"] + range_units/12.8,
                                  y=a["y"], tick=w["tick"])
    a["visible"] = [target]
    _, after = decide(w, 0)
    assert after["weapon"] == expected
    if expected != weapon:
        assert after["holster"]["ammo"] == 5 and after["ammo"] == 8
        assert after["ready"] >= w["tick"] + 10


def test_motion_samples_align_with_filtered_pose_tracks(tmp_path):
    from backend.store import Store

    store = Store(tmp_path / "motion.sqlite")
    try:
        state = store.read()
        state.update(world=match.initial(17), running=True, speed=8)
        match.advance(state["world"], 45)
        store.write(state)
        reference = deepcopy(state["world"])
        expected = []
        for _ in range(8):
            expected.append({view: {a["id"]: a["motionV1"] for a in match.project(reference, view)["agents"]}
                             for view in ("full", "T", "CT")})
            match.advance(reference, 1)
        store.tick()
        for view in ("full", "T", "CT"):
            world = store.snapshot(view)["world"]
            motion = world["motion"]
            assert motion["startTick"] == 45
            assert motion["tracks"].keys() == motion["statesV1"].keys()
            visible = {a["id"] for a in world["agents"]}.intersection(*(f[view] for f in expected))
            assert set(motion["statesV1"]) == visible
            for ident, samples in motion["statesV1"].items():
                assert samples == [f[view][ident] for f in expected]
    finally:
        store.db.close()


@pytest.mark.skipif("de_inferno" not in cs2_maps.installed(), reason="Нужна установленная Inferno")
@pytest.mark.parametrize("age,clock,c4", [(85, 750, True), (0, 90, True), (0, 750, False)])
def test_clutch_controls_keep_information_clock_and_inventory_separate(age, clock, c4):
    result = clutch("de_inferno", 805, age=age, clock=clock, c4=c4)
    if age:
        assert result["report"] is None
        assert all(not r["route"] or r["route"]["observed"] != 200 for r in result["trace"])
    if not c4 or clock == 90:
        assert not result["plant"]
        assert all(not r["route"] for r in result["trace"])


def test_arrival_starts_assigned_support_duty():
    from tests.test_individual_decision import decide

    w = match.initial(17)
    match.advance(w, 45)
    a, mate = w["agents"][:2]
    a.update(x=35, y=25, ammo=20, visible=[], knowledge={}, coachOrder={"kind": "support", "mate": mate["id"]})
    mate.update(x=40, y=25)
    w["bomb"]["carrier"] = w["agents"][2]["id"]
    for _ in range(4):
        command, after = decide(w, 0)
        assert command[0] == "hold" and after["status"] == "Страхует назначенного напарника"
        w["agents"][0] = after
        w["tick"] += 1
    mate.update(x=85, y=25)
    command, after = decide(w, 0)
    assert command[0] == "move" and after["status"] == "Сближается с назначенным напарником"


def test_incomplete_policy_13_save_is_rejected_at_both_boundaries():
    from backend import checkpoints

    w = match.initial(17)
    del w["agents"][0]["motion"]["knife"]
    with pytest.raises(ValueError, match="движения"):
        checkpoints.validate_current(w)
    with pytest.raises(ValueError, match="движения"):
        native_match_state.open_game(w)


@requires_dust
def test_repeated_exposure_changes_the_actual_nav_path_while_report_is_fresh(dust):
    space = cs2_maps.get("de_dust2")
    goal = space.site_points["A"]
    paths = []
    for age in (0, 80):
        w = deepcopy(dust)
        a = w["agents"][0]
        board(w, "exit", goal)
        contact = space.centers[326]
        a["knowledge"]["CT1"] = dict(id="CT1", source="Зрение", tick=w["tick"] - age,
                                      **dict(zip(("x", "y", "z"), contact)))
        a["motion"]["exposure"] = dict(area=326, enemy="CT1", bearing=contact,
                                       shelter=xyz(a), left=True, repeated=True)
        actor = step(w)["agents"][0]
        paths.append([p[3] for p in actor["path"]])
        assert (326 in actor["dest"][4]) == (age == 0)
    assert 326 not in paths[0] and 326 in paths[1]
    assert paths[0][-1] == paths[1][-1]


@requires_dust
def test_scoped_awp_uses_alternate_speed_on_an_observed_approach(dust):
    w = deepcopy(dust)
    a = w["agents"][0]
    a["weapon"] = "AWP"
    player = w["domain"]["players"][a["playerId"]]
    player["skills"]["movement"] = 100
    player["fatigue"] = 0
    a["knowledge"]["CT1"] = dict(id="CT1", source="Радио", tick=w["tick"],
                                  x=a["x"]+10, y=a["y"], z=a["z"])
    board(w, "move", cs2_maps.get("de_dust2").site_points["A"])
    actor = step(w)["agents"][0]
    assert actor["motion"]["scoped"]
    assert dist(xyz(a), xyz(actor)) * cs2_maps.UNIT * 10 == pytest.approx(52.)
