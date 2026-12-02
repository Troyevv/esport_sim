"""Replay #85 on either checkout. Set PYTHONPATH to the checkout under test."""
import argparse
import csv
import itertools
import json
import math
import time
from collections import Counter
from copy import deepcopy
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from backend import cs2_maps, match, match_rules, native_match_state, tactics
from tests.test_group_tasks import put
from tools.review_coaching_matches import fixture
from tools.trace_match_orders import xyz


def clutch(name, area, seed=17, age=0, clock=750, c4=True):
    space = cs2_maps.get(name)
    w = match.initial(seed, map_id=name)
    match.advance(w, 45)
    w.update(tick=200, deadline=200 + clock, messages=[], kills=[])
    w["plans"]["T"]["review"] = 0
    carrier, caller, enemy = (w["agents"][i] for i in (0, 1, 5))
    for actor in w["agents"]:
        if actor not in (carrier, caller, enemy):
            actor["hp"] = 0
            w["kills"].append(dict(target=actor["id"], assists=[], trade=None, weapon="USP", opening=False,
                                   head=False, tick=100, player="T1" if actor["team"] == "CT" else "CT1", enemy=True))
    put(carrier, space.centers[area], area)
    b = min(space.plants["B"], key=lambda i: math.dist(space.centers[i], space.site_points["B"]))
    p = space.centers[b]
    put(caller, p, b)
    put(enemy, [p[0] + .6, p[1], p[2]], b)
    caller.update(hp=1, heading=0)
    enemy.update(heading=math.pi, weapon="Nova", rng=52, ammo=5)
    w["bomb"]["carrier"] = (carrier if c4 else caller)["id"]
    owner = native_match_state.open_game(w)
    owner.observe()
    before = json.loads(owner.snapshot())
    packet = next(m for m in before["messages"] if m.get("sender") == caller["id"]
                  and m.get("sight", {}).get("id") == enemy["id"])
    owner.resolve_actions(json.dumps([dict(actor=enemy["id"], kind="shoot",
                                           target={k: caller[k] for k in ("id", "x", "y", "z")})]))
    state = json.loads(owner.snapshot())
    assert state["agents"][1]["hp"] == 0
    if age:
        state["tick"] += age
        owner = native_match_state.open_game(state)
    owner.advance(max(0, packet["due"] - state["tick"]))
    if age:
        owner.deliver_radio()
    state = json.loads(owner.snapshot())
    start_position = xyz(state["agents"][0])
    start_tick = state["tick"]
    report = state["agents"][0]["knowledge"].get(enemy["id"])
    trace = []
    while state["phase"] == "live":
        owner.advance(3)
        state = json.loads(owner.snapshot())
        actor = state["agents"][0]
        trace.append(dict(tick=state["tick"], pos=xyz(actor), area=actor["navArea"], status=actor["status"],
                          site=state["plans"]["T"]["site"], route=state["plans"]["T"].get("carrierRoute"),
                          motion=actor.get("motion"), dest=actor.get("dest")))
    return dict(map=name, area=area, seed=seed, age=age, clock=clock, c4=c4, initial=w["plans"]["T"]["site"],
                observed=packet["sight"]["tick"], kill=200, due=packet["due"], report=report,
                startPosition=start_position, startTick=start_tick, phase=state["phase"], plant=state["bomb"]["site"],
                elapsed=state["tick"]-200, trace=trace,
                events=[{k: e[k] for k in ("tick", "kind", "text")} for e in state["events"]
                        if e["kind"] in ("plant", "kill", "round_end", "rotate")])


def clutch_cases():
    for name in cs2_maps.NAMES:
        space = cs2_maps.get(name)
        starts = sorted(space.places["Apartments" if name == "de_inferno" else space.profile["A"][0][0]])
        if name == "de_inferno":
            for seed, start in itertools.product((17, 2), starts):
                yield name, start, seed, 0, 750, True
            yield name, starts[0], 56800, 0, 750, True
            for age, clock, c4 in ((85, 750, True), (0, 90, True), (0, 750, False)):
                yield name, starts[1], 17, age, clock, c4
        else:
            yield name, starts[0], 17, 0, 750, True


def mirror(case):
    name, seed, leg = case
    start = time.process_time()
    owner = native_match_state.open_game(fixture(name, seed, leg))
    history = {}
    counts = Counter()
    while frames := json.loads(owner.review_ticks(384)):
        for f in frames:
            for actor in f.get("actors", []):
                key = (f["round"], actor[0])
                prior = history.get(key, [])
                goal = actor[15]
                if len(prior) == 2 and goal and all(p[0] for p in prior):
                    counts["triples"] += 1
                    counts["goalABA"] += math.dist(goal, prior[0][0]) < 1 and math.dist(goal, prior[1][0]) > 10
                action, target = f.get("actions", {}).get(actor[0], [None, None])
                pos = actor[2:5]
                if prior and action == "move" and target and math.dist(pos, target) > 6:
                    counts["sampledMoveFar"] += 1
                    counts["moveLowProgress"] += math.dist(prior[-1][1], pos) < .25
                history[key] = (prior + [(goal, pos)])[-2:]
    state = json.loads(owner.snapshot())
    assert state["phase"] == "finished"
    return dict(map=name, seed=seed, leg=leg, counts=counts, ticks=state["tick"], rounds=len(state["history"]),
                score=state["score"], cpu=round(time.process_time()-start, 3))


def weapon_probes():
    space = cs2_maps.get("de_dust2")
    base = match.initial(17, map_id=space.name)
    match.advance(base, 45)
    data = []
    for isolated in (False, True):
        for order, gun in itertools.product(("move", "exit"), match_rules.WEAPONS if isolated else ("Glock", "AWP", "Negev")):
            w = deepcopy(base)
            a = w["agents"][0]
            a.update(weapon=gun, stepIndex=0, stepReady=0)
            if isolated:
                for mate in w["agents"][1:5]:
                    mate["hp"] = 0
                player = w["domain"]["players"][a["playerId"]]
                player["skills"]["movement"] = 100
                player["fatigue"] = 0
            w["plans"]["T"]["board"] = dict(id="speed-probe", revision=1, map=space.name,
                                             slots=[[tactics.step(order, space.site_points["A"])], [], [], [], []])
            owner = native_match_state.open_game(w)
            owner.board_step(a["id"], json.dumps(w["bomb"]), [])
            after = json.loads(owner.snapshot())["agents"][0]
            motion = after.get("motion", {})
            data.append(dict(isolated=isolated, order=order, gun=gun, equipped="Knife" if motion.get("knife") else gun,
                             speed=round(math.dist(xyz(a), xyz(after)) * cs2_maps.UNIT * 10, 3),
                             ready=after["ready"], mode=motion.get("mode")))
    return data


def sound_probes():
    rows = []
    for name in cs2_maps.NAMES:
        space = cs2_maps.get(name)
        base = match.initial(17, map_id=name)
        match.advance(base, 45)
        for order, short in (("exit", False), ("move", False), ("move", True)):
            w = deepcopy(base)
            a, listener = w["agents"][0], w["agents"][5]
            for player in w["agents"]:
                player.update(hp=0, utility=[], visible=[], knowledge={})
            # Isolate hearing while keeping both agents on installed spawn surfaces.
            mate = w["agents"][1]
            put(listener, xyz(mate), mate["navArea"])
            listener.update(hp=100, blind=1000)
            a.update(hp=100, blind=1000, weapon="Glock", ammo=20, stepIndex=0, stepReady=0)
            w["bomb"]["carrier"] = a["id"]
            start = xyz(a)
            goal = space.site_points["A"]
            if short:
                goal = min(space.centers.values(), key=lambda p: abs(math.dist(start, p) - 14))
                a["knowledge"][listener["id"]] = dict(id=listener["id"], **dict(zip(("x", "y", "z"), xyz(listener))),
                                                      source="Радио", tick=w["tick"], confidence=.8)
            w["plans"]["T"]["board"] = dict(id="sound-probe", revision=1, map=name,
                                             slots=[[tactics.step(order, goal)], [], [], [], []])
            owner = native_match_state.open_game(w)
            position = start
            speeds, modes, heard = [], [], []
            visible = False
            for _ in range(6):
                owner.advance(1)
                state = json.loads(owner.snapshot())
                first, other = state["agents"][0], state["agents"][5]
                point = xyz(first)
                speeds.append(round(math.dist(point, position) * cs2_maps.UNIT * 10, 2))
                modes.append(first.get("motion", {}).get("mode"))
                cue = other["knowledge"].get("Шум · Шаги")
                if cue and cue["tick"] not in heard:
                    heard.append(cue["tick"])
                visible |= bool(other["visible"])
                position = point
            rows.append(dict(map=name, order=order, short=short, speeds=speeds, modes=modes,
                             heard=heard, visible=visible))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("clutch", "mirrors", "weapons", "sound"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.mode == "weapons":
        (args.output / "weapons.json").write_text(json.dumps(weapon_probes(), indent=2), encoding="utf-8")
    elif args.mode == "sound":
        (args.output / "sound.json").write_text(json.dumps(sound_probes(), indent=2), encoding="utf-8")
    elif args.mode == "clutch":
        for case in clutch_cases():
            path = args.output / ("-".join(map(str, case)) + ".json")
            path.write_text(json.dumps(clutch(*case), ensure_ascii=False), encoding="utf-8")
    else:
        with (Path(__file__).resolve().parents[1] / "docs/r56-review/matches.csv").open() as source:
            cases = [(r["map"], int(r["seed"]), int(r["leg"])) for r in csv.DictReader(source)]
        cases += [("de_inferno", 56800, leg) for leg in (0, 1)]
        with ProcessPoolExecutor(args.workers) as pool:
            for result in pool.map(mirror, cases):
                path = args.output / "{map}-{seed}-{leg}.json".format(**result)
                path.write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main()
