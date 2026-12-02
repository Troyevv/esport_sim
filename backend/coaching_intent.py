"""Shared instruction register for preparation, breaks and series. No wall-clock expiry."""
from . import cs2_maps
from .database import require
from .roster_roles import ROLES

VERSION = 1
TEAM = {"tempo": ("fast", "balanced", "slow"), "initiative": ("pressure", "wait", "information"),
        "interaction": ("trade", "opening", "lurk"), "space": ("hold", "expand"),
        "risk": ("safe", "balanced", "bold"), "attack": ("fast", "late", "pressure", "fake"),
        "defense": ("active", "passive", "retake")}
INDIVIDUAL = {"role": (), "contact": ("first", "second"), "initiative": TEAM["initiative"],
              "task": ("trade", "cover", "lurk", "information", "utility"), "partner": (),
              "sector": (), "rotation": ("report", "contact", "plant"), "risk": TEAM["risk"]}
SCOPE = ("team", "player", "map", "side", "fixture", "category")


def change(register, command, *, team, members, maps, fixtures, source):
    """Replace or cancel one scoped category atomically. Source is supplied by the caller."""
    require(register.get("version") == VERSION, "Неизвестная версия тренерских указаний")
    require(set(command) <= {*SCOPE, "value"} and "value" in command and command.get("team", team) == team,
            "Некорректное тренерское указание")
    player, arena, side, fixture, category = (command.get(k) for k in SCOPE[1:])
    value = command["value"]
    require(source in ("manager", "staff", "igl"), "Неизвестный источник")
    require(all(k is None or isinstance(k, str) for k in (player, arena, side, fixture)), "Некорректная область")
    require(player is None or player in members or value is None, "Игрок вне состава")
    require(arena is None or arena in maps or value is None, "Карта недоступна")
    require(side in (None, "T", "CT") and (fixture is None or fixture in fixtures or value is None), "Область недоступна")
    catalog = TEAM if player is None else INDIVIDUAL
    require(isinstance(category, str) and category in catalog, "Категория не подходит адресату")
    require(category not in ("attack", "defense") or side == ("T" if category == "attack" else "CT"),
            "Указание не подходит стороне")
    valid = catalog[category]
    if category == "role":
        require(side is not None, "Для роли укажите сторону")
        valid = ROLES[side].keys()
    elif category == "sector":
        require(arena and side, "Для сектора укажите карту и сторону")
        valid = {"A", "B"}
        if arena in cs2_maps.PROFILES:
            profile = cs2_maps.PROFILES[arena]
            valid.update(cs2_maps.CT_OPENINGS[arena]["zones"])
            valid.add(profile["middle"])
            for site in ("A", "B"):
                for path in profile[site]:
                    valid.update(path)
    elif category == "partner":
        valid = [p for p in members if p != player]
    require(value is None or isinstance(value, str) and value in valid, "Недопустимое значение")
    row = dict(team=team, player=player, map=arena, side=side, fixture=fixture, category=category)
    rows = list(register.get("items", []))
    previous = next((i for i, r in enumerate(rows) if all(r[k] == row[k] for k in SCOPE)), None)
    if value is not None:
        row.update(value=value, source=source)
        if previous is None:
            rows.append(row)
        else:
            rows[previous] = row
    elif previous is not None:
        rows.pop(previous)
    register["items"] = rows


def for_fixture(register, team, members, fixture):
    """Freeze private instructions for this registered five. A later edit cannot alter a running series."""
    require(register.get("version") == VERSION, "Неизвестная версия тренерских указаний")
    return dict(version=VERSION, items=[dict(row) for row in register.get("items", [])
                if row["team"] == team and (row["player"] is None or row["player"] in members)
                and row["fixture"] in (None, fixture)
                and (row["category"] != "partner" or row["value"] in members)])


def applicable(register, team, members, arena, side, fixture):
    """Narrower fixture, map and side override general instructions per addressee/category."""
    require(register.get("version") == VERSION, "Неизвестная версия тренерских указаний")
    selected = {}
    for row in register.get("items", []):
        if (row["team"] != team or row["player"] is not None and row["player"] not in members
                or row["map"] not in (None, arena) or row["side"] not in (None, side)
                or row["fixture"] not in (None, fixture)
                or row["category"] == "partner" and row["value"] not in members):
            continue
        key = row["player"], row["category"]
        specificity = tuple(row[k] is not None for k in ("fixture", "map", "side"))
        if key not in selected or specificity > selected[key][0]:
            selected[key] = specificity, row
    return [entry[1] for entry in selected.values()]
