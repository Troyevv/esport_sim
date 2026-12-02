"""Reproduce the R5.8.2 paired 2.5D clips and full-match sector measurements."""

import argparse
import csv
import gzip
import json
from collections import Counter
from math import atan2, cos, dist
from pathlib import Path
from time import process_time

from backend import cs2_maps, native_match_state
from tools.record_tactical import record_owner
from tools.review_coaching_matches import fixture

OUT = Path("docs/r582")
POLICIES = (13, 14)


def initial(name, seed, policy):
    world = fixture(name, seed, 0)
    world["agentPolicy"] = policy
    return native_match_state.open_game(world)


def episodes():
    # The complete saved simulation includes CT state, timer, inboxes, equipment and RNG.
    for phase, name, seed, tick, count in (
        ("attack", "de_mirage", 56705, 80, 36),
        ("plant", "de_mirage", 56705, 7570, 48),
        ("dust2-plant", "de_dust2", 56703, 5000, 48),
    ):
        source = initial(name, seed, 13)
        source.advance(tick)
        checkpoint = json.loads(source.snapshot())
        for policy in POLICIES:
            owner = native_match_state.open_game(dict(checkpoint, agentPolicy=policy))
            clip = record_owner(owner, name, seed, count)
            payload = json.dumps(
                clip, ensure_ascii=False, separators=(",", ":")
            ).encode()
            (OUT / "episodes" / f"{phase}-v{policy}.json.gz").write_bytes(
                gzip.compress(payload, mtime=0)
            )


def paired_windows(name, seed, tick):
    """Measure the same 48 postplant ticks; both guns must be ready on the same tick."""
    source = initial(name, seed, 13)
    source.advance(tick)
    checkpoint = json.loads(source.snapshot())
    geometry = cs2_maps.get(name)
    bomb = checkpoint["bomb"]
    center = tuple(bomb[k] for k in "xyz")
    gates = [
        next(
            p
            for p in reversed(geometry.ingress(bomb["site"], lane))
            if dist(p, center) > 12
        )
        for lane in (0, 1)
    ]
    for version in POLICIES:
        owner = native_match_state.open_game(dict(checkpoint, agentPolicy=version))
        counts = Counter()
        for _ in range(48):
            w = json.loads(owner.snapshot())
            watchers = []
            for gate in gates:
                ids = set()
                for a in w["agents"]:
                    if a["team"] != "T" or not a["hp"]:
                        continue
                    if (
                        not a["ammo"]
                        or a["reloadAt"]
                        or a["ready"] > w["tick"]
                        or a["blind"] > w["tick"]
                        or a["motion"]["knife"]
                    ):
                        continue
                    pos = tuple(a[k] for k in "xyz")
                    if cos(
                        atan2(gate[1] - pos[1], gate[0] - pos[0]) - a["heading"]
                    ) >= 0.5 and not geometry.hit(pos, gate, 1, 64, 64):
                        ids.add(a["id"])
                watchers.append(ids)
            counts["twoReadySectors"] += any(
                a != b for a in watchers[0] for b in watchers[1]
            )
            counts["twoReadySameSector"] += any(len(g) >= 2 for g in watchers)
            owner.advance(1)
        print(name, tick, version, dict(counts))


def measure(name, seed, policy):
    owner = initial(name, seed, policy)
    geometry = cs2_maps.get(name)
    planted = {}
    counts = Counter()
    cpu = process_time()
    while rows := json.loads(owner.review_ticks(384)):
        for f in rows:
            if f["phase"] != "planted" or "actors" not in f:
                continue
            planted.setdefault(f["round"], []).append(
                (f["tick"], [a for a in f["actors"] if a[1] == "T"])
            )
    cost = process_time() - cpu
    world = json.loads(owner.snapshot())
    for events in [*world["archive"], world["events"]]:
        event = next((e for e in events if e["kind"] == "plant"), None)
        if not event or not (frames := planted.get(event["round"])):
            continue
        planter = next((a for a in frames[0][1] if a[0] == event["player"]), None)
        if planter is None or not (site := geometry.site_at(planter[2:5])):
            continue
        origin = planter[2:5]
        gates = []
        for lane in (0, 1):
            gate = next(
                (
                    p
                    for p in reversed(geometry.ingress(site, lane))
                    if dist(p, origin) > 12
                ),
                None,
            )
            if gate and all(dist(gate, p) > 5 for p in gates):
                gates.append(gate)
        counts["plants"] += 1
        for tick, actors in frames:
            if (
                len(actors) < 2
                or tick % 25
                or tick < event["tick"] + 15
                or len(gates) != 2
            ):
                continue
            counts["samples"] += 1
            guards = []
            for gate in gates:
                guards.append(
                    {
                        a[0]
                        for a in actors
                        if cos(atan2(gate[1] - a[3], gate[0] - a[2]) - a[10]) >= 0.5
                        and geometry.hit(a[2:5], gate, 1, 64, 64) is None
                    }
                )
            counts["twoGates"] += any(a != b for a in guards[0] for b in guards[1])
            counts["tradeWindow"] += any(len(g) >= 2 for g in guards)
            counts["offSite"] += any(geometry.site_at(a[2:5]) != site for a in actors)
    assert world["phase"] == "finished"
    return dict(
        map=name,
        seed=seed,
        policy=policy,
        ticks=world["tick"],
        cpuSeconds=round(cost, 3),
        **{
            k: counts[k]
            for k in ("plants", "samples", "twoGates", "tradeWindow", "offSite")
        },
    )


def benchmark(name, seed):
    from statistics import median
    from time import thread_time
    from tools.review_roster_save import digest

    costs = {v: [] for v in POLICIES}
    hashes = {}
    for version in (13, 14, 14, 13, 13, 14):
        owner = initial(name, seed, version)
        start = thread_time()
        while owner.advance(2048) == 2048:
            pass
        cpu = thread_time() - start
        w = json.loads(owner.snapshot())
        fingerprint = digest(w)
        assert hashes.setdefault(version, fingerprint) == fingerprint
        costs[version].append(round(1e6 * cpu / w["tick"], 2))
    print(
        name,
        "BO1 µs/tick",
        {v: median(x) for v, x in costs.items()},
        hashes,
        flush=True,
    )

    # Control for the different number of plants, casualties and round lengths.
    source = initial(name, seed, 13)
    windows = []
    for _ in range(25):
        if source.advance(455) != 455:
            break
        w = json.loads(source.snapshot())
        if w["phase"] in ("live", "planted"):
            windows.append(w)
    samples = {v: [] for v in POLICIES}
    for version in (13, 14, 14, 13, 13, 14):
        cpu = ticks = 0
        for w in windows:
            owner = native_match_state.open_game(dict(w, agentPolicy=version))
            start = thread_time()
            ticks += owner.advance(50)
            cpu += thread_time() - start
        samples[version].append(round(1e6 * cpu / ticks, 2))
    print(
        name,
        len(windows),
        "× 50 ticks µs/tick",
        {v: median(x) for v, x in samples.items()},
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--windows", action="store_true")
    parser.add_argument("--episodes", action="store_true")
    parser.add_argument("--map", choices=cs2_maps.NAMES)
    args = parser.parse_args()
    if args.windows:
        paired_windows("de_mirage", 56705, 7570)
        paired_windows("de_dust2", 56703, 5000)
    if args.episodes:
        episodes()
    if args.map:
        with open("docs/r56-review/matches.csv") as f:
            seed = next(
                int(r["seed"]) for r in csv.DictReader(f) if r["map"] == args.map
            )
        if args.benchmark:
            benchmark(args.map, seed)
        else:
            for version in POLICIES:
                print(json.dumps(measure(args.map, seed, version)), flush=True)
