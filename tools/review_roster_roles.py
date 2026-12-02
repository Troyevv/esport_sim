"""Time two complete native BO1s and 96 non-spatial BO1s with fixed inputs (Linux)."""
import argparse
import json
from pathlib import Path
import resource
import tempfile
import time

from backend import native_match_state, round_sim
from tools.review_coaching_matches import fixture


def fast_series(game):
    start = time.thread_time()
    reports = [round_sim.play_map(game, "de_mirage", game["firstAttackTeamId"], seed) for seed in range(96)]
    return dict(maps=len(reports), rounds=sum(len(r["rounds"]) for r in reports), cpu=time.thread_time() - start)


def calendar():
    from backend import career
    from backend.store import Store
    from tests.test_career import act, start
    with tempfile.TemporaryDirectory() as directory:
        store = Store(Path(directory) / "career.sqlite")
        try:
            start(store)
            teams = len(store.read()["career"]["teams"])
            series = maps = rounds = 0
            begin = time.thread_time()
            act(store, "career-advance")
            while work := store.careers.work(store.read()):
                token, game = work
                report = career.simulate(game) if game else None
                if report:
                    series += 1
                    played = report.get("maps", [report])
                    maps += len(played)
                    rounds += sum(sum(m["score"]) for m in played)
                assert store.careers.commit_work(token, report)
            return dict(teams=teams, series=series, maps=maps, rounds=rounds, cpu=time.thread_time() - begin)
        finally:
            store.db.close()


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
    results["fast"] = fast_series(game)
    results["maxRSSKiB"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--workload", choices=("all", "fast", "calendar"), default="all")
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error("Нужен хотя бы один прогон")
    if args.workload == "calendar":
        result = [calendar() for _ in range(args.repetitions)]
    elif args.workload == "fast":
        game = fixture("de_mirage", 56705, 0)
        result = [fast_series(game) for _ in range(args.repetitions)]
    else:
        result = measure(args.repetitions)
    print(json.dumps(result, indent=2))
