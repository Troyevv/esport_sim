"""Time two complete native BO1s and 96 non-spatial BO1s with fixed inputs (Linux)."""
import argparse
import json
import resource
import time

from backend import native_match_state, round_sim
from tools.review_coaching_matches import fixture


def measure(repetitions):
    results = {}
    for arena, seed in (("de_dust2", 56703), ("de_mirage", 56705)):
        game = fixture(arena, seed, 0)
        runs = []
        for _ in range(repetitions):
            owner = native_match_state.open_game(game)
            start = time.process_time()
            while owner.advance(2048) == 2048:
                pass
            elapsed = time.process_time() - start
            state = json.loads(owner.snapshot())
            assert state["phase"] == "finished"
            runs.append(dict(ticks=state["tick"], cpu=elapsed, us_tick=elapsed * 1e6 / state["tick"],
                             score=state["score"]))
        results[arena] = runs
    start = time.process_time()
    reports = [round_sim.play_map(game, "de_mirage", game["firstAttackTeamId"], seed) for seed in range(96)]
    results["fast"] = dict(maps=len(reports), rounds=sum(len(r["rounds"]) for r in reports),
                           cpu=time.process_time() - start)
    results["maxRSSKiB"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=3)
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error("Нужен хотя бы один прогон")
    print(json.dumps(measure(args.repetitions), indent=2))
