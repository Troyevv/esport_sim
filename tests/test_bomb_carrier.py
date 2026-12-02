import json

import pytest

from backend import career, cs2_maps, match, native_match_state
from backend.store import Store
from tests.test_career import act, intent, run_queue, start
from tests.test_tactics import hand_plan


def bomb_holder(game):
    return next(agent for agent in game["agents"] if agent["id"] == game["bomb"]["carrier"])


def test_career_carrier_slots_restart_and_authority(tmp_path, monkeypatch):
    monkeypatch.setenv("ESPORT_SIM_MAPS", str(tmp_path / "no-maps"))
    path = tmp_path / "career.sqlite"
    store = Store(path)
    start(store)
    old = store.read()["career"]
    act(store, "career-save", {"slot": "1"})  # Pre-assignment format.
    player = store.careers.detail(store.read())["active"]["roster"][0]["id"]
    command = intent(store, "career-bomb-carrier", {"scope": "default", "player": player})
    assert store.apply(command) == store.apply(command)
    assigned = store.read()["career"]
    assert assigned["rosterDuties"] == {"version": 1, "bombCarrier": {"default": player}}
    assert {k: v for k, v in assigned.items() if k != "rosterDuties"} == old
    act(store, "career-save", {"slot": "2"})

    for invalid in ({"scope": "depo", "player": "outside"}, {"scope": "missing", "player": player},
                    {"scope": "depo"}, {"scope": [], "player": None}):
        before = store.read()
        with pytest.raises(ValueError):
            act(store, "career-bomb-carrier", invalid)
        assert store.read() == before
    store.db.close()
    store = Store(path)
    for slot in ("auto", "1", "2"):
        act(store, "career-load", {"slot": slot})
        assert store.read()["career"] == (old if slot == "1" else assigned)
    act(store, "career-bomb-carrier", {"scope": "default", "player": None})
    assert store.careers.detail(store.read())["active"]["bombCarriers"] == {}
    act(store, "career-advance")
    with pytest.raises(ValueError, match="расчёт"):
        act(store, "career-bomb-carrier", {"scope": "depo", "player": player})
    run_queue(store)
    act(store, "career-bomb-carrier", {"scope": "default", "player": player})
    act(store, "career-play")
    before = store.read()["world"]
    with pytest.raises(ValueError, match="встречу"):
        act(store, "career-bomb-carrier", {"scope": "default", "player": None})
    assert store.read()["world"] == before
    assert bomb_holder(before)["playerId"] == player
    act(store, "career-save", {"slot": "3"})
    act(store, "career-load", {"slot": "3"})
    replay = native_match_state.open_game(store.read()["world"])
    original = native_match_state.open_game(before)
    for owner in (original, replay):
        owner.advance(180)
    assert replay.snapshot() == original.snapshot()
    store.db.close()


def test_fast_report_is_independent_of_preferred_carrier(tmp_path, monkeypatch):
    monkeypatch.setenv("ESPORT_SIM_MAPS", str(tmp_path / "no-maps"))
    store = Store(tmp_path / "rounds.sqlite")
    start(store)
    c = store.read()["career"]
    pack = store.careers.pack(c["source"])
    fixture = next(e for e in c["queue"] if e["kind"] == "match" and c["team"] in e["teams"])
    baseline = career.simulate(career.initial(pack, c, fixture, detailed=False))
    player = pack["rosters"][c["teams"][c["team"]]]["players"][0]
    career.assign_bomb_carrier(c, pack, {"scope": "default", "player": player})
    assert career.simulate(career.initial(pack, c, fixture, detailed=False)) == baseline
    store.db.close()


@pytest.mark.parametrize("arena", ["depo", "de_inferno"])
def test_detailed_carrier_from_selected_five_and_map(tmp_path, arena):
    if arena != "depo" and arena not in cs2_maps.installed():
        pytest.skip("Нужна установленная физическая карта")
    store = Store(tmp_path / "match.sqlite")
    start(store)
    c = store.read()["career"]
    pack = store.careers.pack(c["source"])
    team = c["team"]
    other = next(t for t in c["teams"] if t != team)
    five = pack["rosters"][c["teams"][team]]["players"]
    event = {"teams": [other, team]}  # Away team belongs to the manager.

    def launch(attacker=team):
        data, rosters = career.match_domain(pack, c, event)
        assert "bombCarriers" not in data["teams"][other]
        return match.initial(41, data, rosters, team, map_id=arena, first_attack=attacker)

    old_game = launch()
    assert bomb_holder(old_game)["slot"] == 2
    career.assign_bomb_carrier(c, pack, {"scope": "default", "player": five[4]})
    assert bomb_holder(launch())["playerId"] == five[4]
    career.assign_bomb_carrier(c, pack, {"scope": arena, "player": five[0]})
    opening = launch()
    assert bomb_holder(opening)["playerId"] == five[0]
    owner = native_match_state.open_game(opening)
    owner.begin_live()
    assert bomb_holder(json.loads(owner.snapshot()))["playerId"] == five[0]

    opening = launch(other)
    assert bomb_holder(opening)["teamId"] == other
    opening["round"] = match.RULES["half"]
    after_swap = native_match_state.start_round(opening, None if arena == "depo" else cs2_maps.get(arena))
    assert bomb_holder(after_swap)["playerId"] == five[0]

    if arena == "depo":
        owner = native_match_state.open_game(launch())
        native_match_state.assign(owner, dict(hand_plan(), revision=1))
        owner.begin_live()
        assert bomb_holder(json.loads(owner.snapshot()))["playerId"] == five[2]

    # The map-specific player is no longer registered in this five.
    c["rosterDuties"]["bombCarrier"][arena] = "former-member"
    assert bomb_holder(launch())["playerId"] == five[4]
    career.assign_bomb_carrier(c, pack, {"scope": arena, "player": None})
    assert bomb_holder(launch())["playerId"] == five[4]
    career.assign_bomb_carrier(c, pack, {"scope": "default", "player": None})
    assert launch() == old_game
    store.db.close()
