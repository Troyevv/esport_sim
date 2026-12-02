from copy import deepcopy
import json

import pytest

from backend import career, coaching_intent, cs2_maps, engine, match, native_match_state, roster_roles, round_sim, world
from backend.store import Store
from tests.test_career import act, intent, start
from tests.test_tactics import hand_plan


def five():
    domain = world.exhibition(engine.initial(17)["agents"])
    rid = world.FIXTURE_ROSTERS[0]
    team = domain["rosters"][rid]["team"]
    players = [m["player"] for m in world.lineup(domain, rid)]
    domain["teams"][team]["rosterPlan"] = {"version": 1}
    for pid in players:
        profile = domain["players"][pid]
        profile["skills"] = dict.fromkeys(profile["skills"], 65)
        profile["roleMastery"] = dict.fromkeys(("entry", "rifler", "lurker", "awper", "support", "igl"), 65)
    return domain, rid, team, players


def test_store_specialties_scopes_delegation_and_old_slots(tmp_path):
    store = Store(tmp_path / "roles.sqlite")
    start(store)
    before = store.read()["career"]
    pack = store.careers.pack(before["source"])
    tid = before["team"]
    pid = pack["rosters"][before["teams"][tid]]["players"][0]
    base_skills = deepcopy(pack["players"][pid])
    act(store, "career-save", {"slot": "1"})
    def edit(side, scope, field, value):
        cmd = intent(store, "career-roster-role", dict(side=side, scope=scope, field=field, value=value, player=pid))
        assert store.apply(cmd) == store.apply(cmd)
    edit("CT", "default", "primary", "anchor")
    edit("CT", "default", "secondary", "rotator")
    edit("CT", "depo", "role", "aggressor")
    edit("T", "default", "role", "entry")
    edit("T", "default", "closer", pid)
    data = store.careers.detail(store.read())["active"]
    rows = data["rolePlan"]["assignments"]
    assert rows["default"]["T"][pid]["role"] == "entry" and rows["default"]["T"][pid]["closer"]
    assert rows["default"]["CT"][pid]["role"] == "anchor"
    assert rows["depo"]["CT"][pid]["role"] == "aggressor" and rows["depo"]["CT"][pid]["secondary"] == "rotator"
    with pytest.raises(ValueError):
        edit("CT", "depo", "role", "entry")
    coach = next(iter(data["office"]["people"]))
    act(store, "career-staff", {"duty": "roster", "person": coach})
    delegated = store.careers.detail(store.read())["active"]["rolePlan"]["assignments"]
    assert {r["role"] for r in delegated["depo"]["CT"].values()} == {"awper", "anchor", "rotator", "support", "aggressor"}
    with pytest.raises(ValueError):
        edit("CT", "depo", "role", "anchor")
    act(store, "career-save", {"slot": "2"})
    store.db.close()
    store = Store(tmp_path / "roles.sqlite")
    for slot in ("1", "auto", "2"):
        act(store, "career-load", {"slot": slot})
        c = store.read()["career"]
        if slot == "1":
            assert c == before
        else:
            assert c["office"]["duties"]["roster"] == coach
            assert store.careers.detail(store.read())["active"]["rolePlan"]["assignments"] == delegated
    act(store, "career-staff", {"duty": "roster", "person": None})
    assert store.careers.detail(store.read())["active"]["rolePlan"]["assignments"] == rows
    edit("CT", "depo", "role", None)
    assert store.careers.detail(store.read())["active"]["rolePlan"]["assignments"]["depo"]["CT"][pid]["role"] == "anchor"
    assert store.careers.pack(before["source"])["players"][pid] == base_skills
    store.db.close()


def test_instruction_lifecycle_and_private_frozen_match(tmp_path):
    store = Store(tmp_path / "instructions.sqlite")
    start(store)
    c = store.read()["career"]
    pack = store.careers.pack(c["source"])
    tid = c["team"]
    event = next(e for e in c["queue"] if tid in e["teams"])
    pid = pack["rosters"][c["teams"][tid]]["players"][1]
    command = {"player": pid, "side": "CT", "category": "role", "value": "rotator"}
    act(store, "career-instruction", {"category": "tempo", "value": "slow"})
    act(store, "career-instruction", command)
    local = dict(command, map="depo", fixture=event["id"], value="anchor")
    act(store, "career-instruction", local)
    act(store, "career-save", {"slot": "2"})
    act(store, "career-load", {"slot": "2"})
    c = store.read()["career"]
    domain, rids = career.match_domain(pack, c, event)
    rid = next(r for r in rids if domain["rosters"][r]["team"] == tid)
    other = next(t for t in event["teams"] if t != tid)
    assert "coachInstructions" not in domain["teams"][other]
    assert roster_roles.match_assignments(domain, rid, "depo", "CT")[pid]["role"] == "anchor"
    assert roster_roles.match_assignments(domain, rid, "de_nuke", "CT")[pid]["role"] == "rotator"
    assert c.get("rosterPlan") is None
    game = match.initial(3, domain, rids, tid, first_attack=other)
    actor = next(a for a in game["agents"] if a["playerId"] == pid)
    assert actor["sideRole"] == "anchor"
    foreign_view = match.project(game, "T")
    assert "coachInstructions" not in json.dumps(foreign_view)
    public_row = next(r for r in foreign_view["match"]["stats"] if r["id"] == actor["id"])
    assert public_row["role"] == actor["registeredRole"]
    game["round"] = match.RULES["half"]
    switched = native_match_state.start_round(game, None)
    match.validate_bindings(switched)
    resumed = native_match_state.open_game(json.loads(json.dumps(switched)))
    original = native_match_state.open_game(switched)
    for owner in (original, resumed):
        owner.advance(100)
    assert resumed.snapshot() == original.snapshot()
    for invalid in (dict(command, value="entry"), dict(command, player=other), dict(command, source="staff")):
        state = store.read()
        with pytest.raises(ValueError):
            act(store, "career-instruction", invalid)
        assert store.read() == state
    act(store, "career-instruction", dict(local, value=None))
    register = store.read()["career"]["coachInstructions"]
    assert [r["value"] for r in coaching_intent.applicable(register, tid, [pid], "depo", "CT", event["id"])] == ["slow", "rotator"]
    assert [r["value"] for r in coaching_intent.applicable(register, tid, [], "depo", "CT", event["id"])] == ["slow"]
    assert roster_roles.match_assignments(domain, rid, "depo", "CT")[pid]["role"] == "anchor"
    store.db.close()


@pytest.mark.parametrize("side,roles", [("T", ("lurker", "entry")), ("CT", ("anchor", "rotator"))])
def test_equal_skill_assignment_changes_actual_trajectory(side, roles):
    arena = "de_dust2"
    if arena not in cs2_maps.installed():
        pytest.skip("Требуется установленная Dust II")
    domain, rid, tid, ids = five()
    attacker = tid if side == "T" else next(t for t in domain["teams"] if t != tid)
    plan = domain["teams"][tid]["rosterPlan"]
    traces = []
    for first, second in (roles, roles[::-1]):
        plan["scopes"] = {"default": {side: {"roles": {ids[0]: first, ids[4]: second}}}}
        game = match.initial(17, domain, map_id=arena, first_attack=attacker)
        owner = native_match_state.open_game(game)
        owner.begin_live()
        trace = []
        for _ in range(6):
            owner.advance(15)
            state = json.loads(owner.snapshot())
            trace.append([(a["x"], a["y"], a["z"]) for a in state["agents"] if a["playerId"] in (ids[0], ids[4])])
        traces.append(trace)
    assert traces[0] != traces[1]


def test_succession_secondary_awp_and_nonexclusive_closer():
    domain, rid, tid, ids = five()
    orders = {"igl": ids[1], "secondaryCaller": ids[4], "secondaryAwper": ids[0], "closer": ids[3]}
    domain["teams"][tid]["rosterPlan"]["scopes"] = {"default": {"T": orders}}
    game = match.initial(17, domain, first_attack=tid)
    game["round"] = 3  # A full-buy round, after pistol regulations.
    for a in game["agents"]:
        a["cash"] = 9000
    owner = native_match_state.open_game(game)
    owner.begin_live()
    state = json.loads(owner.snapshot())
    own = {a["playerId"]: a for a in state["agents"] if a["teamId"] == tid}
    assert own[ids[0]]["weapon"] == "AWP"
    assert state["plans"]["T"]["captain"] == own[ids[1]]["id"]
    own[ids[1]]["hp"] = own[ids[3]]["hp"] = 0
    owner = native_match_state.open_game(state)
    owner.advance(3)
    assert json.loads(owner.snapshot())["plans"]["T"]["captain"] == own[ids[4]]["id"]
    domain["teams"][tid]["rosterPlan"]["scopes"]["default"]["CT"] = {"closer": ids[3]}
    setup = {"domain": domain, "rosterIds": world.FIXTURE_ROSTERS}
    report = round_sim.play_map(setup, "depo", tid, 17)
    assert any(p["player"] in ids and p["player"] != ids[3] and p["clutches"] for p in report["stats"])


def test_fast_pair_and_mastery_change_actual_protocol_and_detailed_execution():
    domain, rid, tid, ids = five()
    game = {"domain": domain, "rosterIds": world.FIXTURE_ROSTERS}
    def report():
        return round_sim.play_map(game, "depo", tid, 17)
    before = report()
    domain["teams"][tid]["rosterPlan"]["scopes"] = {"default": {"T": {"roles": dict.fromkeys(ids, "entry") | {ids[1]: "lurker"}}}}
    changed = report()
    assert changed == report() and changed["stats"] != before["stats"]
    assert not {"events", "positions", "ticks"}.intersection(changed)
    # A registered board step has a real delay depending on existing role mastery.
    ready = []
    for mastery in (10, 95):
        w = match.initial(41, domain, first_attack=tid)
        actor = w["agents"][0]
        w["domain"]["players"][actor["playerId"]]["roleMastery"][actor["playingRole"]] = mastery
        board = hand_plan()
        board["slots"][0] = [dict(kind="wait", x=25, y=105, seconds=1), dict(kind="wait", x=25, y=105, seconds=2)]
        owner = native_match_state.open_game(w)
        native_match_state.assign(owner, dict(board, revision=1))
        owner.begin_live()
        for tick in range(120):
            owner.advance(1)
            actor = json.loads(owner.snapshot())["agents"][0]
            if actor.get("stepIndex") == 1:
                ready.append(actor["stepReady"] - tick)
                break
    assert len(ready) == 2 and ready[0] > ready[1]


def test_derived_styles_choose_different_reachable_posts_without_skill_boosts():
    if "de_dust2" not in cs2_maps.installed():
        pytest.skip("Требуется установленная Dust II")
    domain, rid, tid, ids = five()
    pid = ids[4]
    profile = domain["players"][pid]
    plan = domain["teams"][tid]["rosterPlan"]
    plan["scopes"] = {"default": {"T": {"roles": {pid: "awper"}, "closer": ids[1]}}}
    samples = []
    for manner in ("aggressive", "positional", "mobile"):
        profile["skills"] = dict.fromkeys(profile["skills"], 65)
        profile["skills"].update(dict.fromkeys(roster_roles.TRAITS[manner], 80))
        initial = deepcopy(profile)
        w = match.initial(17, domain, map_id="de_dust2", first_attack=tid)
        actor = next(a for a in w["agents"] if a["playerId"] == pid)
        assert actor["playingStyle"] == manner and profile == initial
        owner = native_match_state.open_game(w)
        orders = json.loads(owner.attack_orders("A", 0, "Быстро"))
        samples.append(orders["slots"][actor["slot"]]["hold"])
    assert len({tuple(post) for post in samples}) == 3
    for manner in ("patient", "active", "information"):
        profile["skills"] = dict.fromkeys(profile["skills"], 65)
        profile["skills"].update(dict.fromkeys(roster_roles.TRAITS[manner], 80))
        assert roster_roles.style(profile, "lurker") == manner


def test_scoped_instruction_compatibility_sources_and_cancellation():
    common = {"team": "club", "members": ["p", "mate"], "maps": ["de_dust2"], "fixtures": ["bo3"]}
    register = {"version": 1}
    def write(source="staff", **command):
        coaching_intent.change(register, command, source=source, **common)
    write(category="tempo", value="slow")
    write(category="initiative", value="information")
    write(category="tempo", value="fast", fixture="bo3")
    write(category="sector", value="Mid", map="de_dust2", player="p", side="CT")
    write(source="igl", category="partner", value="mate", player="p")
    initial = deepcopy(register)
    write(source="igl", category="partner", value="mate", player="p")
    assert register == initial
    for invalid in (dict(category="sector", value="invented", player="p", map="de_dust2", side="CT"),
                    dict(category="defense", side="T", value="active"), dict(category="partner", value="p", player="p")):
        with pytest.raises(ValueError):
            write(**invalid)
        assert register == initial
    def active(ids, side, event):
        frozen = coaching_intent.for_fixture(register, "club", ids, event)
        return {r["category"]: (r["source"], r["value"])
                for r in coaching_intent.applicable(frozen, "club", ids, "de_dust2", side, event)}
    scoped = active(["p", "mate"], "CT", "bo3")
    assert scoped == {"tempo": ("staff", "fast"), "initiative": ("staff", "information"),
                      "sector": ("staff", "Mid"), "partner": ("igl", "mate")}
    assert active(["p"], "T", "other") == {"tempo": ("staff", "slow"), "initiative": ("staff", "information")}
    write(category="tempo", value=None, fixture="bo3")
    assert active(["p"], "CT", "bo3")["tempo"] == ("staff", "slow")
    with pytest.raises(ValueError, match="версия"):
        coaching_intent.applicable({"version": 9}, "club", [], "de_dust2", "CT", "bo3")


def test_conflicting_inherited_officers_and_unknown_plan_are_rejected(tmp_path):
    store = Store(tmp_path / "captains.sqlite")
    start(store)
    c = store.read()["career"]
    pack = store.careers.pack(c["source"])
    roster = pack["rosters"][c["teams"][c["team"]]]
    deputy = next(p for p in roster["players"] if p != roster["captain"])
    act(store, "career-roster-role", dict(side="T", scope="depo", field="secondaryCaller", value=deputy))
    before = store.read()
    with pytest.raises(ValueError, match="разными"):
        act(store, "career-roster-role", dict(side="T", scope="default", field="igl", value=deputy))
    assert store.read() == before
    store.db.close()
    domain, rid, tid, _ = five()
    domain["teams"][tid]["rosterPlan"]["version"] = 2
    with pytest.raises(ValueError, match="версия"):
        roster_roles.match_assignments(domain, rid, "depo", "T")
