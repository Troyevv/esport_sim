"""Local studio queue. SQLite owns recipes and work; complete plates are installed atomically."""

import json
import logging
import os
import tempfile
import threading
import time
from contextlib import closing
from datetime import date
from pathlib import Path
from . import flame_wardrobe as wardrobe, personal_portraits

from .flame import VERSION

FREE = dict(name="", design=wardrobe.NEUTRAL, custom=False, art=None, emblem=None)
FIT = ("collar", "shoulders", "height", "tilt")
LOG = logging.getLogger(__name__)


def appearance(pid, row, asof, staff):
    value = int(wardrobe.signature(pid)[:12], 16)
    born = row.get("born")
    if born:
        birth = date.fromisoformat(born)
        age = (
            asof.year - birth.year - ((asof.month, asof.day) < (birth.month, birth.day))
        )
    else:
        age = row.get("ageEstimate") or (
            (32 + value % 32) if staff else (19 + value % 14)
        )
    # For undocumented morphology this is an artistic choice on a fictional likeness.
    sex = row.get("portraitSex") or ("F" if value % 5 == 0 else "M")
    return [pid, min(90, max(18, age)), sex]


class FlameLibrary:
    def __init__(self, library):
        from .flame.worker import StudioProcess
        self.process = StudioProcess()
        self.library = library
        self.root = library.path.with_suffix(".flame")
        self.root.mkdir(exist_ok=True)
        self.lock = threading.Lock()
        self.compose_gate = threading.BoundedSemaphore(2)
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.worker = None
        self.runtime_error = None
        self.runtime_retry = 0.0
        self.enabled = False
        self.last = None
        self.edition = None
        self.personal_badges = None
        with closing(library.connection()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS flame_people(id TEXT PRIMARY KEY, seed TEXT NOT NULL, recipe TEXT);
                CREATE TABLE IF NOT EXISTS flame_brand(edition TEXT,team TEXT,body TEXT,PRIMARY KEY(edition,team));
                CREATE TABLE IF NOT EXISTS flame_marks(id TEXT PRIMARY KEY,data BLOB);
                CREATE TABLE IF NOT EXISTS flame_work(id TEXT PRIMARY KEY,person TEXT,cut TEXT,fit TEXT,priority INTEGER,retry REAL DEFAULT 0,error TEXT);
                CREATE INDEX IF NOT EXISTS flame_order ON flame_work(priority,retry);
            """)

    def brands(self, pack, badges):
        stamp = (
            pack["id"],
            pack["revision"],
            wardrobe.signature(badges),
            wardrobe.signature(
                [
                    (oid, o.get("kit"), o.get("logo"), o["name"])
                    for oid, o in pack.get("organizations", {}).items()
                ]
            ),
            wardrobe.signature(
                [
                    (tid, t.get("kit"), t.get("organization"), t["name"], t.get("logo"))
                    for tid, t in pack.get("teams", {}).items()
                ]
            ),
        )
        with self.lock:
            if self.last == stamp:
                return self.edition, self.palettes
            clubs, marks = wardrobe.club_specs(pack, badges, self.personal_badges)
            edition = wardrobe.signature([VERSION, clubs])
            clubs[""] = FREE
            with closing(self.library.connection()) as db:
                db.execute("BEGIN")
                db.executemany(
                    "INSERT OR IGNORE INTO flame_brand VALUES (?,?,?)",
                    [(edition, k, json.dumps(v)) for k, v in clubs.items()],
                )
                db.executemany(
                    "INSERT OR IGNORE INTO flame_marks VALUES (?,?)", marks.items()
                )
                db.commit()
            self.last, self.edition = stamp, edition
            self.palettes = {tid: c["design"] for tid, c in clubs.items() if tid}
            return edition, self.palettes

    def register(self, pack, badges, records, warm=False):
        edition, _ = self.brands(pack, badges)
        today = date.fromisoformat(pack["asOf"])
        result = {}
        pending = []
        work = []
        for pid, row in records.items():
            specialist = pid in pack.get("staff", {})
            key = wardrobe.signature(
                ["person", pid, row["portraitSex"]]
                if row.get("portraitSex")
                else ["person", pid]
            )
            fit = {k: v for k, v in (row.get("portraitFit") or {}).items() if v}
            pending.append((key, json.dumps(appearance(pid, row, today, specialist))))
            if warm:
                cut = "jacket" if specialist else "crew"
                work.append(
                    (
                        self.plate_id(key, cut, fit),
                        key,
                        cut,
                        json.dumps(fit, sort_keys=True),
                        10,
                    )
                )
            result[pid] = (key, fit)
        with self.lock, closing(self.library.connection()) as db:
            db.execute("BEGIN")
            db.executemany(
                "INSERT OR IGNORE INTO flame_people(id,seed) VALUES (?,?)", pending
            )
            if work:
                db.executemany(
                    "INSERT OR IGNORE INTO flame_work(id,person,cut,fit,priority) VALUES (?,?,?,?,?)",
                    work,
                )
            db.commit()
        if work and self.enabled:
            self.start()
        return {
            pid: dict(
                image=f"/api/portraits/flame/{key}/{edition}"
                + ("?fit=" + ",".join(str(fit.get(k, 0)) for k in FIT) if fit else ""),
                synthetic=True,
                author="Esport Sim · FLAME 2023 Open",
                license="CC BY 4.0",
                source="https://flame.is.tue.mpg.de/",
                changes="Условная игровая внешность",
                **({"fit": fit} if fit else {}),
            )
            for pid, (key, fit) in result.items()
        }

    @staticmethod
    def plate_id(person, cut, fit):
        return wardrobe.signature([VERSION, person, cut, fit])

    def status(self):
        from .flame.render import available

        with closing(self.library.connection()) as db:
            ready, queued, failed = (
                db.execute("""SELECT count(*) FILTER(WHERE priority=99),
                count(*) FILTER(WHERE priority<99 AND error IS NULL),count(*) FILTER(WHERE error IS NOT NULL)
                FROM flame_work""").fetchone()
            )
        return dict(
            available=available() and not self.runtime_error, ready=ready, queued=queued, failed=failed
        )

    def resume(self):
        with closing(self.library.connection()) as db:
            if db.execute(
                "SELECT 1 FROM flame_work WHERE priority<99 LIMIT 1"
            ).fetchone():
                self.start()

    def start(self):
        with self.lock:
            if self.stop.is_set():
                return
            if self.worker is None or not self.worker.is_alive():
                self.worker = threading.Thread(
                    target=self.run, name="flame-cpu", daemon=True
                )
                self.worker.start()
            self.wake.set()

    def close(self):
        self.stop.set()
        self.wake.set()
        self.process.close()
        if self.worker:
            self.worker.join()

    def run(self):
        from .flame.render import recipe, available, RendererUnavailable

        with closing(self.library.connection()) as db:
            while not self.stop.is_set():
                self.wake.clear()
                if not self.process.wait_idle():
                    return
                if self.runtime_error and time.monotonic() < self.runtime_retry:
                    self.stop.wait(min(20, self.runtime_retry - time.monotonic()))
                    continue
                task = db.execute(
                    "SELECT id,person,cut,fit FROM flame_work WHERE priority<99 AND retry<=? ORDER BY priority,rowid LIMIT 1",
                    (time.time(),),
                ).fetchone()
                if not task or not available():
                    if self.stop.is_set():
                        return
                    self.wake.wait(20)
                    continue
                key, person, cut, fit = task
                try:
                    if not (self.root / key / "base.png").is_file():
                        seed, saved = db.execute(
                            "SELECT seed,recipe FROM flame_people WHERE id=?", (person,)
                        ).fetchone()
                        spec = json.loads(saved) if saved else recipe(*json.loads(seed))
                        if not saved:
                            db.execute(
                                "UPDATE flame_people SET recipe=? WHERE id=? AND recipe IS NULL",
                                (json.dumps(spec), person),
                            )
                        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                            tmp = Path(tmp)
                            shared = self.root / (
                                "identity-" + wardrobe.signature([VERSION, person])
                            )
                            info = self.process.render(
                                tmp,
                                spec,
                                cut,
                                json.loads(fit),
                                shared=shared,
                            )
                            ready = tmp / "plate"
                            ready.mkdir()
                            (ready / "info.json").write_text(json.dumps(info))
                            for f in ("uv.png", "base.png"):
                                (tmp / f).replace(ready / f)
                            if not (self.root / key).exists():
                                ready.rename(self.root / key)
                    self.runtime_error = None
                    db.execute(
                        "UPDATE flame_work SET priority=99,error=NULL WHERE id=?",
                        (key,),
                    )
                except RendererUnavailable as exc:
                    LOG.error("%s", exc)
                    self.runtime_error = str(exc)
                    self.runtime_retry = time.monotonic() + 300
                except InterruptedError:
                    if self.stop.is_set():
                        return  # Keep the incomplete job queued for the next run.
                    raise
                except Exception as exc:
                    LOG.exception("FLAME plate %s", key)
                    db.execute(
                        "UPDATE flame_work SET error=?,retry=? WHERE id=?",
                        (str(exc)[:800], time.time() + 300, key),
                    )

    def frame(self, person, edition, team, custom, fit, staff, focus=False):
        from .flame.render import available

        with closing(self.library.connection()) as db:
            if not db.execute(
                "SELECT 1 FROM flame_people WHERE id=?", (person,)
            ).fetchone():
                raise KeyError(person)
            row = db.execute(
                "SELECT body FROM flame_brand WHERE edition=? AND team=?",
                (edition, team),
            ).fetchone()
            if not row:
                raise KeyError(team)
            club = json.loads(row[0])
            design = custom or club["design"]
            photo = (
                personal_portraits.kits().get(team)
                if team and not (custom or club["custom"])
                else None
            )
            if (
                photo
                and not db.execute(
                    "SELECT 1 FROM asset WHERE digest=?", (photo["sha256"],)
                ).fetchone()
            ):
                photo = None
            art = club["art"] if not (custom or club["custom"] or photo) else None
            rig = (photo or art or {}).get("rig") or {}
            cut = (
                "jacket"
                if staff
                else rig.get("cut") or wardrobe.TEMPLATES[design["pattern"]]["cut"]
            )
            if cut not in ("crew", "v", "polo", "jacket"):
                cut = "crew"
            key = self.plate_id(person, cut, fit)
            plate = self.root / key
            if not (plate / "base.png").exists():
                if self.runtime_error and time.monotonic() < self.runtime_retry:
                    return 503, self.runtime_error
                if not available():
                    return 503, "Для локального рендера требуется нативный модуль портретов"
                db.execute(
                    """INSERT INTO flame_work(id,person,cut,fit,priority) VALUES (?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET priority=min(flame_work.priority,excluded.priority)""",
                    (
                        key,
                        person,
                        cut,
                        json.dumps(fit, sort_keys=True),
                        0 if focus else 3,
                    ),
                )
                fail = db.execute(
                    "SELECT error,retry FROM flame_work WHERE id=?", (key,)
                ).fetchone()
                self.start()
                if fail[0] and fail[1] > time.time():
                    return (
                        503,
                        "Ошибка локального рендера. Подробности в журнале сервера.",
                    )
                return 202, None
            stamp = wardrobe.signature(
                [
                    key,
                    edition,
                    team,
                    design,
                    photo and photo["sha256"],
                    art,
                    club["emblem"],
                ]
            )
            output = plate / (stamp + ".png")
            if output.is_file():
                return 200, output
            with self.compose_gate:
                if not output.exists():
                    logo = db.execute(
                        "SELECT data FROM flame_marks WHERE id=?", (club["emblem"],)
                    ).fetchone()
                    texture = None
                    if photo:
                        texture = self.library.image(photo["sha256"])
                    elif art:
                        texture = (
                            wardrobe.PUBLIC / "portraits/kits" / (team + ".webp")
                        ).read_bytes()
                    im = wardrobe.compose(
                        plate,
                        design,
                        logo[0]
                        if logo
                        and not photo
                        and club.get("badgeLicense") != "Условия Team Spirit"
                        else None,
                        texture,
                        rig,
                        club.get("surface"),
                    )
                    # Atomic alongside the final file, including simultaneous browser requests.
                    with tempfile.NamedTemporaryFile(dir=plate, delete=False) as f:
                        tmp = Path(f.name)
                    try:
                        im.save(tmp, format="PNG")
                        os.replace(tmp, output)
                    finally:
                        tmp.unlink(missing_ok=True)
            return 200, output
