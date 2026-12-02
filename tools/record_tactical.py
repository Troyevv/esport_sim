"""Record a separate native match for offline R9.5 inspection. No live server access."""

import argparse
import json
from math import cos, sin, pi
from pathlib import Path

from backend import cs2_maps, match, native_match_state


def geometry_probe(space, a):
    """Separate offline native ray samples; never presented as an AI decision."""
    if not a["hp"]:
        return []
    p = tuple(a[k] for k in "xyz")
    probes = []
    for i in range(25):
        angle = a["heading"] + (i / 12 - 1) * pi / 3
        q = (p[0] + 45 * cos(angle), p[1] + 45 * sin(angle), p[2])
        hit = space.hit(p, q, 1, 64, 64, terminal=True)
        fraction = hit[0] if hit else 1
        probes.append(
            dict(
                point=[
                    p[0] + fraction * (q[0] - p[0]),
                    p[1] + fraction * (q[1] - p[1]),
                    p[2] + 64 / 12,
                ],
                material=hit[1] if hit else None,
            )
        )
    return probes


def inspect_actor(a, w, by_id, space):
    destination = a["dest"]
    plan = w["plans"].get(a["team"], {})
    return dict(
        rays=geometry_probe(space, a),
        navArea=a["navArea"],
        path=[p[:3] for p in a["path"]],
        goal=destination[1:4] if destination and destination[0] is not None else None,
        cover=a.get("shelter") or a.get("coverPoint"),
        contacts=[[by_id[i][axis] for axis in "xyz"] for i in a["visible"]],
        visible=a["visible"],
        refusal=a.get("lastRefusal"),
        decision=a.get("decision"),
        knowledge=a["knowledge"],
        group=a.get("groupDuty") or a.get("groupLead"),
        order={
            **{k: plan[k] for k in ("captain", "commandKind", "defenseCall", "site", "issued") if k in plan},
            **{k: plan[k][a["id"]] for k in ("attackDuties", "plantDuties") if a["id"] in plan.get(k, {})},
        },
    )


def record(name, seed, start, count):
    w = match.initial(seed, map_id=name)
    w["autonomous"] = True
    owner = native_match_state.open_game(w)
    owner.advance(start)
    return record_owner(owner, name, seed, count)


def record_owner(owner, name, seed, count):
    frames = []
    geometry = cs2_maps.get(name)
    nav = {}
    for _ in range(count):
        w = json.loads(owner.snapshot())
        by_id = {a["id"]: a for a in w["agents"]}
        audit = {i: inspect_actor(a, w, by_id, geometry) for i, a in by_id.items()}
        for a in by_id.values():
            for area in [a["navArea"], *(p[3] for p in a["path"])]:
                if area not in nav and area in geometry.nav.areas:
                    nav[area] = [
                        geometry.to_sim(p) for p in geometry.nav.areas[area]["corners"]
                    ]
        world = match.project(w)
        frames.append(dict(world=world, audit=audit))
        if w["phase"] == "finished" or owner.advance(1) != 1:
            break
    return dict(
        format="esport-tactical-review.1",
        map=name,
        build=cs2_maps.BUILD,
        seed=seed,
        rules=w["rules"],
        nav=nav,
        frames=frames,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", choices=cs2_maps.NAMES, default="de_mirage")
    parser.add_argument("--seed", type=int, default=53)
    parser.add_argument("--start", type=int, default=140)
    parser.add_argument("--ticks", type=int, default=30)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.start < 0 or not 1 <= args.ticks <= 300:
        parser.error("Допустимый фрагмент: до 300 тиков, начало от 0")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(
            record(args.map, args.seed, args.start, args.ticks),
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
