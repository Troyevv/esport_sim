"""Persisted BO1 checkpoint format, independent of engine and map versions."""

import hashlib
import json
from math import isfinite

from .match_rules import AGENT_POLICY, role_orders
from . import tactics

VERSION = 6


class CheckpointError(ValueError):
    pass


def purchases(events):
    totals = {"T": 0, "CT": 0}
    for event in events:
        if event["kind"] == "buy":
            totals[event["team"]] += event["price"]
    return totals


def put_round(db, events):
    body = json.dumps(events, ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(body.encode()).hexdigest()
    db.execute("INSERT OR IGNORE INTO round_log VALUES(?,?)", (digest, body))
    return digest


def validate_round_logs(db, game):
    groups = game.get("series", {}).get("roundLogs", [])
    if "series" in game:
        expected = len(game["series"]["results"]) - int(game.get("phase") == "finished")
        if len(groups) != expected:
            raise CheckpointError("Неполная история журналов серии")
    for i, keys in enumerate(groups):
        if len(keys) != len(game["series"]["results"][i]["rounds"]):
            raise CheckpointError("Неполный журнал завершённой карты")
    for keys in [*groups, game.get("logs", [])]:
        for key in keys:
            row = db.execute("SELECT body FROM round_log WHERE digest=?", (key,)).fetchone()
            if not row or hashlib.sha256(row[0].encode()).hexdigest() != key:
                raise CheckpointError("Повреждён журнал матча")


def upgrade_match(db, world):
    """Upgrade both unmarked PR formats, including saves continued between builds."""
    logs = world.get("logs", [])
    if len(logs) != world["round"] - 1 or len(world["history"]) != len(logs) + int(
        world["phase"] in ("result", "finished")
    ):
        raise CheckpointError("Число журналов не соответствует истории раундов")
    for n, history in enumerate(world["history"], start=1):
        archived = n <= len(logs)
        if archived:
            digest = logs[n - 1]
            row = db.execute(
                "SELECT body FROM round_log WHERE digest=?", (digest,)
            ).fetchone()
            if not row or hashlib.sha256(row[0].encode()).hexdigest() != digest:
                raise CheckpointError(f"Отсутствует или повреждён журнал раунда {n}")
            events = json.loads(row[0])
        else:
            events = world["events"]
        ends = [e for e in events if e["kind"] == "round_end"]
        if (
            len(ends) != 1
            or history["round"] != n
            or any(e["round"] != n for e in events)
        ):
            raise CheckpointError(f"Нарушена последовательность событий раунда {n}")
        end = ends[0]
        if (end.get("side", end["team"]), end["winner"], end["reason"]) != (
            history["side"],
            history["winner"],
            history["reason"],
        ):
            raise CheckpointError(f"Результат раунда {n} расходится с журналом")
        economy = purchases(events)
        if "economy" in history and history["economy"] != economy:
            raise CheckpointError(f"Расходы раунда {n} расходятся с журналом покупок")
        history["economy"] = economy
        if "side" not in end:
            # In the first PR build the winning side occupied the audience field.
            end.update(side=end["team"], team=None)
            if archived:
                logs[n - 1] = put_round(db, events)

    for side, plan in world["plans"].items():
        squad = [p for p in world["agents"] if p["team"] == side]
        leader = min(squad, key=lambda p: (not p["hp"], p["slot"]))
        plan.setdefault("captain", leader["id"])
        plan.setdefault("orders", role_orders(side, plan["site"]))
    for player in world["agents"]:
        # Legacy attackers already followed the direct route to their called site.
        plan = world["plans"].get("T") if player["team"] == "T" else None
        player.setdefault("approached", plan["site"] if plan else None)
    world["checkpointVersion"] = 2


def validate_current(world):
    if "agentPolicy" in world and (type(world["agentPolicy"]) is not int or world["agentPolicy"] not in range(1, AGENT_POLICY + 1)):
        raise CheckpointError("Неизвестная версия индивидуального ИИ")
    if world.get("agentPolicy", 0) >= 12:
        from .match_rules import RULES

        profile = world.get("series", {}).get("profile", {})
        limit = profile.get("timeouts", RULES["timeouts"])
        duration = profile.get("timeoutSeconds", RULES["timeoutSeconds"])
        if any(
            type(world.get(k)) is not int or not 0 <= world[k] <= ceiling
            for k, ceiling in (
                ("remaining", limit),
                ("rivalRemaining", limit),
                ("talkSeconds", duration),
            )
        ):
            raise CheckpointError("Повреждён бюджет перерыва")
        if world.get("breakOwner", world["coachTeamId"]) not in world["domain"]["teams"] or (
                world["phase"] == "timeout" and world.get("breakOwner") != world["coachTeamId"]):
            raise CheckpointError("Некорректный владелец тайм-аута")
        for actor in world["agents"]:
            if world["agentPolicy"] >= 13:
                motion = actor.get("motion")
                if (not isinstance(motion, dict) or motion.get("mode") not in ("run", "walk", "crouch", "idle")
                        or type(motion.get("knife")) is not bool
                        or any(type(motion.get(k)) not in (float, int) or not isfinite(motion[k]) or motion[k] < 0
                               for k in ("speed", "stride"))
                        or motion["stride"] >= 96):
                    raise CheckpointError("Повреждено сохранённое состояние движения")
            mind = actor.get("mind", {})
            if any(type(mind.get(key)) is not int or not low <= mind[key] <= high
                   for key, low, high in (("stress", 0, 100), ("frustration", 0, 100), ("confidence", 0, 100),
                                          ("initiative", -18, 22), ("focus", -22, 10))):
                raise CheckpointError("Повреждено матчевое состояние игрока")
    if world.get("mapId"):
        from . import cs2_maps
        space=cs2_maps.get(world["mapId"])
        for player in world["agents"]:
            if (player.get("navArea") not in space.nav.areas or
                    not all(type(v) in (int,float) and isfinite(v) for v in cs2_maps.xyz(player)) or
                    any(len(p)!=4 or p[3] not in space.nav.areas or not all(
                        type(v) in (int,float) and isfinite(v) for v in p[:3]) for p in player["path"])):
                raise CheckpointError("Недействительный маршрут или высота в сохранении карты")
    playbook = world.get("playbook", {})
    for key, board in playbook.items():
        if key != board["side"] + "/" + board["buy"]:
            raise CheckpointError("Назначение не соответствует стороне или закупке")
    boards = list(playbook.values())
    if world.get("nextBoard"):
        boards.append(world["nextBoard"])
    for side, plan in world["plans"].items():
        if plan.get("board"):
            board = plan["board"]
            boards.append(board)
            if board["side"] != side:
                raise CheckpointError("Сторона назначенной тактики не совпадает")
            for a in world["agents"]:
                if a["team"] == side and not (
                    (a["stepUntil"] is None or type(a["stepUntil"]) is int)
                    and type(a.get("stepIndex")) is int
                    and 0 <= a["stepIndex"] <= len(board["slots"][a["slot"]])
                ):
                    raise CheckpointError("Повреждён прогресс маршрута")
    for board in boards:
        tactics.validate(board)
        if board["map"]!=world.get("mapId","depo") or board["geometry"]!=world["map_version"]:
            raise CheckpointError("Тактика относится к другой карте")
        if (
            not isinstance(board.get("id"), str)
            or type(board.get("revision")) is not int
        ):
            raise CheckpointError("Повреждена ссылка на версию тактики")

    for row in world["history"]:
        totals = row["economy"]
        if set(totals) != {"T", "CT"} or any(
            type(v) is not int or v < 0 for v in totals.values()
        ):
            raise CheckpointError(f"Некорректные расходы раунда {row['round']}")
    for player in world["agents"]:
        if player["approached"] not in (None, "A", "B"):
            raise CheckpointError("Неизвестная точка маршрута игрока")
    for side, plan in world["plans"].items():
        orders = plan["orders"]
        if world.get("mapId"):
            if (orders["map"]!=world["mapId"] or orders["geometry"]!=world["map_version"]
                    or len(orders["slots"])!=5):
                raise CheckpointError("Версия карты в тактическом приказе не совпадает")
        elif orders != role_orders(side, plan["site"]):
            raise CheckpointError("Приказы игроков не соответствуют сохранённому плану")
        if not any(
            p["id"] == plan["captain"] and p["team"] == side for p in world["agents"]
        ):
            raise CheckpointError("Капитан отсутствует в составе стороны")
