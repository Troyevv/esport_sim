"""Compare real career slots across two builds. Run with the checkout under test on PYTHONPATH."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile

from backend import native_match_state
from backend.store import Store
from tests.test_career import act, run_queue, start


def create(path):
    # Refuse to overwrite a career or its sidecars. The source stays closed during replay.
    path.parent.mkdir(parents=True, exist_ok=False)
    store = Store(path)
    try:
        start(store)
        c = store.read()["career"]
        pack = store.careers.pack(c["source"])
        player = pack["rosters"][c["teams"][c["team"]]]["players"][4]
        act(store, "career-bomb-carrier", dict(scope="default", player=player))
        act(store, "career-advance")
        run_queue(store)
        act(store, "career-play")
        if store.read()["world"]["version"] == 3:
            act(store, "series-veto", {"delegate": "captain"})
            act(store, "series-next")
        act(store, "speed", 8)
        act(store, "start")
        store.tick()
        act(store, "pause")
        act(store, "career-save", dict(slot="2"))
    finally:
        store.db.close()


def digest(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def replay(path):
    result = {}
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "copy.sqlite"
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as source, sqlite3.connect(copy) as dest:
            source.backup(dest)
        source.close()
        dest.close()
        store = Store(copy)
        try:
            for slot in ("active", "2", "auto"):
                if slot != "active":
                    act(store, "career-load", dict(slot=slot))
                state = store.read()
                owner = native_match_state.open_game(state["world"])
                owner.advance(300)
                result[slot] = dict(career=digest(state["career"]), world=digest(state["world"]),
                                    after300=digest(json.loads(owner.snapshot())))
        finally:
            store.db.close()
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["create", "replay"])
    parser.add_argument("directory", type=Path, help="New directory for create, same directory for replay")
    args = parser.parse_args()
    path = args.directory / "career.sqlite"
    if args.mode == "create":
        create(path)
    print(json.dumps(replay(path), sort_keys=True))
