import asyncio
import ipaddress
import secrets
from collections import Counter
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic_core import to_json
from pydantic import BaseModel, ConfigDict, StrictInt, Field

from . import forecast, staff, career_store, performance, training, training_center, competition_scene, competitions, registrations, cs2_maps, career, career_scene, tactic_library, tactic_preview, tactics
from .engine import TICK_SECONDS
from .host import own_clock, issue_code, digest
from .store import Conflict, Store
from .portrait_api import portrait_router
from .database_api import editor_router
from .home_settings import home_router
from .lan import LanAccess

View = Literal["full", "T", "CT"]
COOKIE = "esport_device"


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    revision: StrictInt
    context: str
    kind: Literal[
        "start",
        "pause",
        "speed",
        "reset",
        "save",
        "load",
        "match",
        "series-veto",
        "series-next",
        "address",
        "timeout",
        "call",
        "resume",
        "tactic-save",
        "tactic-delete",
        "tactic-assign",
        "database-match",
        "career-create",
        "career-entry",
        "career-staff",
        "career-scouting",
        "career-training",
        "career-bomb-carrier",
        "career-roster-role",
        "career-instruction",
        "career-tactic-draft",
        "career-open",
        "career-exhibition",
        "career-lab",
        "career-save",
        "career-load",
        "career-play",
        "career-quick",
        "career-watch",
        "career-finish",
        "career-advance",
        "career-pause",
        "career-repair",
        "career-retry",
    ]
    value: (
        StrictInt
        | Literal["Капитану", "Выход A", "Выход B", "Ускориться", "Экономить"]
        | dict
        | None
    ) = None


class Pair(BaseModel):
    code: str
    name: str = Field(default="Устройство", max_length=80)


async def match_clock(store, condition):
    deadline = monotonic() + TICK_SECONDS
    while True:
        await asyncio.sleep(max(0, deadline - monotonic()))
        async with condition:
            # Commands from either listener can start a new playback epoch.
            # Paused time and debt at the old speed never enter the new one.
            deadline = max(deadline, store.playback_epoch + TICK_SECONDS)
            now = monotonic()
            if now < deadline:
                continue
            # Keep unpaid intervals on the monotonic timeline. Share one
            # checkpoint per publication and yield to commands between batches.
            periods = min(4, 1 + int((now - deadline) / TICK_SECONDS))
            deadline += periods * TICK_SECONDS
            if store.tick(periods):
                condition.notify_all()
            else:
                deadline = now + TICK_SECONDS


def create_app(
    db_path: Path,
    mode="local",
    origins=(),
    pairing_code=None,
    *,
    managed=True,
    on_shutdown=None,
    _shared=None,
):
    origins = frozenset(origins)
    hosts = {urlsplit(item).netloc for item in origins}
    # A second TLS listener serves the same store and wakes the same subscribers.
    # Only the owning application runs the lifespan and advances model time.
    condition, connections = (
        _shared[:2] if _shared else (asyncio.Condition(), Counter())
    )
    wake_calendar = _shared[3] if _shared else asyncio.Event()
    manages_home = mode == "local" and managed

    @asynccontextmanager
    async def lifespan(app):
        with own_clock(db_path):
            try:
                store = Store(db_path)
            except Conflict as exc:
                app.state.load_error = str(exc)
                raise
            from .tactical_install import TacticalPackages
            store.tactical_packages = TacticalPackages()
            app.state.store = store
            store.portraits.resume()
            store.badges.resume()
            if pairing_code:
                with store.transaction():
                    issue_code(store.db, pairing_code)

            async def calendar():
                wake_calendar.set()
                while True:
                    await wake_calendar.wait()
                    async with condition:
                        prepared = store.calendar_checkpoint()
                        state = prepared[1]
                        c = state.get("career")
                        if not c or not c["progress"]:
                            wake_calendar.clear()
                            continue
                        token = (state["context"], c["id"], c["queue"][0]["id"] if c["queue"] else None)
                    try:
                        pack = store.careers.pack(c["source"])
                        work = await asyncio.to_thread(store.careers.work, state, pack)
                    except (ValueError, OSError, ArithmeticError, KeyError, IndexError) as exc:
                        async with condition:
                            store.careers.commit_work(token,None,str(exc), prepared=prepared)
                            condition.notify_all()
                        continue
                    token, game = work
                    report, error = None, None
                    try:
                        if game:
                            with store.portraits.flame.process.simulation():
                                report = await asyncio.to_thread(career.simulate, game)
                    except (ValueError, OSError, ArithmeticError, KeyError, IndexError) as exc:
                        error = f"Не удалось рассчитать встречу: {exc}"
                    async with condition:
                        try:
                            changed = store.careers.commit_batch(token, report, error, prepared=prepared)
                        except (ValueError, OSError, ArithmeticError, KeyError, IndexError) as exc:
                            changed = store.careers.commit_work(token, None, str(exc))
                        if changed:
                            condition.notify_all()
                    # A run of calendar-only reviews must also yield to pause and save.
                    await asyncio.sleep(0)

            if manages_home:

                def guest_app(origin):
                    return create_app(
                        db_path,
                        "lan",
                        [origin],
                        managed=False,
                        _shared=(condition, connections, store, wake_calendar),
                    )

                app.state.lan = LanAccess(db_path.parent, guest_app)
                await app.state.lan.restore()

            task = asyncio.create_task(match_clock(store, condition))
            calendar_task = asyncio.create_task(calendar())
            try:
                yield
            finally:
                store.portraits.close()
                store.badges.close()
                store.tactical_packages.close()
                calendar_task.cancel()
                with suppress(asyncio.CancelledError):
                    await calendar_task
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                try:
                    if manages_home:
                        await app.state.lan.close()
                finally:
                    store.db.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    if _shared:
        app.state.store = _shared[2]

    def trusted(conn, require_origin):
        host = conn.headers.get("host", "")
        origin = conn.headers.get("origin")
        if mode == "local":
            try:
                name = urlsplit("//" + host).hostname
                loopback = ipaddress.ip_address(conn.client.host).is_loopback and (
                    name == "localhost" or ipaddress.ip_address(name).is_loopback
                )
            except (TypeError, ValueError):
                return False
            return loopback and (
                origin == "http://" + host or (not require_origin and origin is None)
            )
        if mode == "lan":
            try:
                if not ipaddress.ip_address(conn.client.host).is_private:
                    return False
            except (ValueError, AttributeError):
                return False
        return (
            conn.url.scheme in ("https", "wss")
            and host in hosts
            and (origin in origins or (not require_origin and origin is None))
        )

    def paired(conn):
        if mode == "local":
            return True
        token = conn.cookies.get(COOKIE, "")
        return bool(
            token
            and app.state.store.db.execute(
                "SELECT 1 FROM device WHERE digest=?", (digest(token),)
            ).fetchone()
        )

    @app.middleware("http")
    async def access(request, call_next):
        if not trusted(request, request.method not in ("GET", "HEAD")):
            return JSONResponse(
                {"detail": "Источник запроса не разрешён"}, status_code=403
            )
        if (
            request.url.path.startswith("/api/")
            and request.url.path not in ("/api/pair", "/api/capabilities")
            and not paired(request)
        ):
            return JSONResponse(
                {"detail": "Подтвердите устройство на домашнем сервере"},
                status_code=401,
            )
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/api/capabilities")
    async def capabilities():
        return {"hostSettings": manages_home}

    if manages_home:
        app.include_router(home_router(app, connections, on_shutdown))

    @app.post("/api/pair")
    async def pair(body: Pair):
        store = app.state.store
        with store.transaction():
            valid = (
                store.db.execute(
                    "DELETE FROM invitation WHERE digest=? AND expires>unixepoch()",
                    (digest(body.code),),
                ).rowcount
                if mode != "local"
                else 0
            )
            if valid != 1:
                raise HTTPException(403, "Неверный или использованный код устройства")
            token = secrets.token_urlsafe(32)
            key = digest(token)
            store.db.execute("INSERT INTO device VALUES(?)", (key,))
            store.db.execute(
                "INSERT INTO device_info VALUES(?, ?, unixepoch())",
                (key, body.name.strip() or "Устройство"),
            )
        response = JSONResponse({"paired": True})
        response.set_cookie(
            COOKIE,
            token,
            secure=True,
            httponly=True,
            samesite="strict",
            max_age=2592000,
        )
        return response

    app.include_router(editor_router(app))
    app.include_router(portrait_router(app))

    @app.get("/api/career")
    async def careers():
        store = app.state.store
        return store.careers.detail(store.read())

    @app.get("/api/career/{career_id}/competitions")
    async def tournament_directory(career_id: str):
        store=app.state.store
        c=store.read().get("career")
        if not c or c["id"]!=career_id or "circuit" not in c:
            raise HTTPException(404,"В этой карьере нет турнирного календаря")
        pack=store.careers.pack(c["source"])
        return dict(archive=competitions.vrs.archive(),editions=[dict(e, conflicts=registrations.clashes(c,e,c["team"]), ownEligible=registrations.in_region(c, e, c["team"], pack),
                draws=[[dict(d,standings=competitions.stages.table(d)) for d in stage] for stage in e["draws"]])
                for e in c["circuit"]["editions"].values()],
                    available=registrations.available(c,c["team"],pack),live=c["circuit"].get("live"),
                    snapshots={**competitions.seed_data()["snapshots"], **c["circuit"]["snapshots"]})

    def scouting_career(career_id):
        store = app.state.store
        c = store.read().get("career")
        if not c or c["id"] != career_id:
            raise HTTPException(404, "Карьера не открыта")
        return c, store.careers.pack(c["source"])

    @app.get("/api/career/{career_id}/scouting")
    async def scouting_center(career_id: str):
        from . import scouting
        return scouting.center(*scouting_career(career_id))

    @app.get("/api/career/{career_id}/scouting/{pid}")
    async def scouting_profile(career_id: str, pid: str):
        from . import scouting
        c, pack = scouting_career(career_id)
        if pid not in pack["players"]:
            raise HTTPException(404, "Игрок не найден")
        club = scouting.read_club(c, pack, c["team"])
        return scouting.visible(c, pack, c["team"], club, pid, c["date"])

    @app.get("/api/career/{career_id}/scouting/{pid}/{version}")
    async def scouting_report(career_id: str, pid: str, version: int):
        from . import scouting
        c, pack = scouting_career(career_id)
        report = scouting.dossier_report(scouting.read_club(c, pack, c["team"]), pack, pid, c["date"], version)
        if not report:
            raise HTTPException(404, "Отчёт не найден")
        return report

    @app.get("/api/career/{career_id}/training-calendar")
    async def training_calendar(career_id: str, since: str, count: int):
        store = app.state.store
        c = store.read().get("career")
        if not c or c["id"] != career_id:
            raise HTTPException(404, "Карьера уже сменилась")
        try:
            return training_center.calendar(c, store.careers.pack(c["source"]), since, count)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/career/{career_id}/training")
    async def training_week(career_id: str, week: str):
        store = app.state.store
        c = store.read().get("career")
        if not c or c["id"] != career_id:
            raise HTTPException(404, "Карьера уже сменилась")
        try:
            return training_center.week(c, store.careers.pack(c["source"]), store.db, week)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/career/{career_id}/scene")
    async def scene_directory(career_id: str):
        store = app.state.store
        active = store.read().get("career")
        if not active or active["id"] != career_id:
            raise HTTPException(404, "Карьера уже сменилась")
        pack = store.careers.pack(active["source"])
        return career_scene.directory(pack, store.badges.index(pack), store.portraits,
                                      active["team"], active.get("office", {}).get("positions"), active.get("teams"))

    @app.get("/api/career/options/{key}/{revision}")
    async def career_options(key: str, revision: int):
        try:
            store = app.state.store
            pack = store.careers.pack(competition_scene.source(key, revision))
            options = career.choices(pack)
            badges = store.badges.index(pack)
            for team in options["teams"]:
                tid = team["id"]
                team["visual"] = career_scene.identity(pack, badges, "teams", tid, pack["teams"][tid])["visual"]
            return options
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/career/{career_id}/prematch/{fixture}")
    async def prematch(career_id: str, fixture: str):
        c, pack = scouting_career(career_id)
        event = next((e for e in c["queue"] if e["id"] == fixture and e["kind"] == "match" and not e.get("pcw")), None)
        if event is None:
            raise HTTPException(404, "Встреча отсутствует в текущем календаре")
        def prepare():
            public, quote = forecast.opening(c, pack, event, min(c["date"],event["date"]))
            quotes = list(event.get("forecasts", []))
            forecast.remember(quotes,quote)
            assigned = []
            if c["team"] in event["teams"]:
                assigned = [j for j in staff.day_plan(c,pack,c["team"],event["date"]) if j["event"] == event["id"]]
            specialist = next((j for j in assigned if j["duty"] == "opponent"),None)
            advice = None
            if specialist:
                rival = next(t for t in event["teams"] if t != c["team"])
                evidence = public["evidence"][rival]
                minimum = max(2, 6-specialist["quality"]//20)
                known = [m for m,r in evidence.items() if r["games"] >= minimum]
                order = sorted(known, key=lambda m: (evidence[m]["weightedWins"]+3)/(evidence[m]["weight"]+6))
                advice = dict(author=specialist["name"], minimum=minimum,
                              strongest=order[-1] if order else None, weakest=order[0] if len(order)>1 else None)
            return dict(**public, forecasts=quotes, advice=advice,
                        staff=[{k:j[k] for k in ("duty","name","due")} for j in assigned],
                        calibration=forecast.calibration(c["history"]))
        return await asyncio.to_thread(prepare)

    @app.get("/api/career/{career_id}/performance/{group}/{subject}")
    async def career_performance(career_id: str, group: Literal["teams", "players"], subject: str,
                                 since: str = "", edition: str = "", map_id: str = ""):
        c, pack = scouting_career(career_id)
        if subject not in pack[group]:
            raise HTTPException(404, "Запись отсутствует в редакции карьеры")
        # Pin the active career at request time. Read its immutable reports off the match clock thread.
        path = app.state.store.db.execute("PRAGMA database_list").fetchone()[2]

        return await asyncio.to_thread(career_store.profile_performance, path, c, pack, group, subject,
                                       since, edition, map_id)

    @app.get("/api/career/{career_id}/report/{event_id}")
    @app.get("/api/career/report/{event_id}")
    async def career_report(event_id: str, career_id: str | None = None):
        store = app.state.store
        c = store.read().get("career")
        if not c or (career_id is not None and career_id != c["id"]):
            raise HTTPException(404, "Отчёт не найден")
        practices = (e for e in c["training"]["practice"] if e.get("result") and c["team"] in e["teams"])
        for event in reversed([*c["history"], *practices]):
            if event["id"] == event_id:
                return performance.annotate(store.careers.historical_report(c, event), c["team"])
        raise HTTPException(404, "Отчёт не найден")

    @app.get("/api/maps")
    def map_catalog():
        return [{"id":"depo","name":"Депо"}, *[
            {"id":m,"name":cs2_maps.NAMES[m]} for m in cs2_maps.installed()]]

    @app.get("/api/maps/{name}/tactical/{build}/v1/{lod}.mesh.gz")
    def tactical_mesh(name: str, build: int, lod: Literal["normal", "mobile"]):
        if name not in cs2_maps.NAMES or build != cs2_maps.BUILD:
            raise HTTPException(404, "Версия карты недоступна")
        try:
            path = app.state.store.tactical_packages.ready(cs2_maps.root(), name, lod)
        except (ValueError, KeyError, ImportError, OSError, RuntimeError) as error:
            raise HTTPException(404, "Визуальный пакет недоступен") from error
        if path is None:
            return JSONResponse({"status":"preparing"}, status_code=202, headers={"Retry-After":"1"})
        return FileResponse(path, media_type="application/gzip", headers={"Cache-Control":"private, max-age=3600"})

    @app.get("/api/maps/{name}/radar.png")
    def radar_image(name: str, layer: Literal["default","lower"]="default"):
        if name not in cs2_maps.NAMES:
            raise HTTPException(404,"Неизвестная карта")
        path=cs2_maps.root()/name/(name+("_lower" if layer=="lower" else "")+".png")
        if not path.is_file():
            raise HTTPException(404,"Радар выбранного этажа отсутствует")
        return FileResponse(path, media_type="image/png", headers={"Cache-Control":"private, max-age=3600"})

    @app.get("/api/maps/{name}/{build}/radar.png")
    def recorded_radar(name: str, build: int, layer: Literal["default", "lower"] = "default"):
        if build != cs2_maps.BUILD:
            raise HTTPException(404, "Версия радара недоступна")
        return radar_image(name, layer)

    @app.post("/api/maps/{name}/surface")
    def surface_points(name: str, body: dict):
        from math import isfinite
        try:
            space=cs2_maps.get(name)
            points=body["points"]
            if not isinstance(points,list) or not 1<=len(points)<=96:
                raise ValueError("Допустимо от одной до 96 точек")
            layer=body.get("layer","default")
            z=float(body["height"])
            result=[]
            for point in points:
                x,y=float(point["x"]),float(point["y"])
                if not all(isfinite(v) for v in (x,y,z)):
                    raise ValueError("Недопустимые координаты")
                z=space.pick(x,y,layer,z)
                if body.get("plant") and not space.site_at((x,y,z)):
                    raise ValueError("Для установки выберите площадку A или B")
                result.append(dict(x=x,y=y,z=z))
            return result
        except (KeyError,TypeError,ValueError) as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.post("/api/maps/{name}/routes")
    def map_routes(name: str, body: dict):
        try:
            space = cs2_maps.get(name)
            side, slots = body["side"], body["slots"]
            if side not in ("T", "CT") or not isinstance(slots, list) or len(slots) != 5:
                raise ValueError("Ожидались пять ролей одной стороны")
            result = []
            for slot, steps in enumerate(slots):
                if not isinstance(steps, list) or len(steps) > 96:
                    raise ValueError("Допустимо до 96 точек на роль")
                pos, _, area = space.spawn(side, slot)
                legs = []
                for step in steps:
                    goal = cs2_maps.xyz(step)
                    if step["kind"] not in tactics.MOVES:
                        legs.append([])
                        continue
                    target = space.locate(goal)
                    path = space.path(area,tuple(pos),target,tuple(goal),frozenset())
                    if path is None:
                        raise ValueError("Между точками отсутствует проход NAV")
                    legs.append([dict(zip(("x","y","z"),p)) for p in (pos,*path)])
                    pos, area = goal, target
                result.append(legs)
            return result
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/tactics")
    async def library():
        store = app.state.store
        result = tactic_library.catalog(store.db)
        state = store.read()
        c = state.get("career")
        if c:
            pack = store.careers.pack(c["source"])
            ids = pack["rosters"][c["teams"][c["team"]]]["players"]
            sid = c.get("office", {}).get("duties", {}).get("tactics")
            result["planner"] = pack["staff"][sid]["name"] if sid else None
            result["players"] = [pack["players"][pid]["name"] for pid in ids]
            for board in result["plans"]:
                key = training.tactic_key(board)
                board["familiarity"] = round(sum(training.lookup(c["training"], "players", pid)
                    .get("tactics", {}).get(key, 0) for pid in ids) / len(ids))
        return result

    @app.get("/api/tactics/proposal")
    def proposal(side: Literal["T", "CT"], buy: str, map_id: str="depo"):
        try:
            c = app.state.store.read().get("career")
            if c and c.get("office", {}).get("duties", {}).get("tactics"):
                from .staff import draft_job
                prepared = draft_job(c,side,buy,map_id)
                if not prepared:
                    raise ValueError("Сначала поручите специалисту подготовить план")
                return prepared["plan"]
            return tactics.propose(side, buy, secrets.randbits(32),map_id=map_id)
        except ValueError as err:
            raise HTTPException(422, str(err)) from err

    @app.post("/api/tactics/preview")
    def preview(body: dict):
        try:
            return tactic_preview.simulate(body)
        except ValueError as err:
            raise HTTPException(422, str(err)) from err

    @app.get("/api/state")
    async def state(view: View = "full"):
        return app.state.store.snapshot(view)

    @app.get("/api/command/{command_id}")
    async def result(command_id: UUID):
        found = app.state.store.result(str(command_id))
        if found is None:
            raise HTTPException(404, "Команда ещё не принята")
        return found

    @app.post("/api/command")
    async def command(body: Command):
        async with condition:
            try:
                response = app.state.store.apply(body.model_dump(mode="json"))
            except Conflict as err:
                raise HTTPException(409, str(err)) from err
            except ValueError as err:
                raise HTTPException(422, str(err)) from err
            if body.kind.startswith("career-") or body.kind == "load":
                wake_calendar.set()
            condition.notify_all()
            return response

    @app.websocket("/api/stream")
    async def stream(ws: WebSocket, view: View = "full"):
        if not trusted(ws, True) or not paired(ws):
            await ws.close(code=1008)
            return
        await ws.accept()
        key = digest(ws.cookies.get(COOKIE, "")) if mode != "local" else None
        if key:
            connections[key] += 1
        async def wait_for_disconnect():
            while (await ws.receive())["type"] != "websocket.disconnect":
                continue

        async def publish():
            previous = None
            published = None
            while True:
                async with condition:
                    store = app.state.store
                    if store.calendar_stamp() == published:
                        try:
                            await asyncio.wait_for(condition.wait(), timeout=1)
                            continue
                        except TimeoutError:
                            pass
                    snapshot = store.snapshot(view, previous)
                    published = store.calendar_stamp()
                try:
                    if not paired(ws):
                        await ws.close(code=1008)
                        return
                    # Each message is a complete projection. Slow readers can skip frames.
                    await ws.send_text(to_json(snapshot).decode())
                except RuntimeError as exc:
                    # Uvicorn sansio can close the transport before ASGI delivers disconnect.
                    if str(exc) not in (
                        "Unexpected ASGI message 'websocket.send', after sending 'websocket.close'.",
                        "Unexpected ASGI message 'websocket.close', after sending 'websocket.close'.",
                    ):
                        raise
                    return
                previous = snapshot["context"], snapshot["world"]["tick"]

        tasks = [asyncio.create_task(wait_for_disconnect()), asyncio.create_task(publish())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except (WebSocketDisconnect, OSError):
            pass
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if key:
                connections[key] -= 1
                if not connections[key]:
                    del connections[key]

    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app
