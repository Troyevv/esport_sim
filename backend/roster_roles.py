"""Side assignments for a registered five. Existing skill families own all mastery."""
from . import world

ROLES = {
    "T": {"entry": "Entry", "second": "Second Entry", "lurker": "Lurker", "support": "Support",
          "awper": "AWPer", "flex": "Flex Rifler"},
    "CT": {"anchor": "Anchor", "rotator": "Rotator", "aggressor": "Aggressor", "support": "Support",
           "awper": "AWPer", "flex": "Flex"},
}
FAMILY = {"entry": "entry", "second": "rifler", "lurker": "lurker", "support": "support",
          "awper": "awper", "flex": "rifler", "anchor": "rifler", "rotator": "lurker", "aggressor": "entry"}
LEGACY = {
    "T": {"entry": "entry", "lurker": "lurker", "support": "support", "awper": "awper",
          "rifler": "second", "igl": "flex"},
    "CT": {"entry": "aggressor", "lurker": "rotator", "support": "support", "awper": "awper",
           "rifler": "anchor", "igl": "flex"},
}
DUTIES = {"igl": "IGL", "secondaryCaller": "Secondary Caller", "secondaryAwper": "Secondary AWPer",
          "closer": "Closer"}
STYLE_LABELS = {"aggressive": "Агрессивный", "positional": "Позиционный", "mobile": "Мобильный",
                "patient": "Терпеливый", "active": "Активный", "information": "Информационный"}
TRAITS = {"aggressive": ("aggression", "peeking"), "positional": ("positioning", "patience"),
          "mobile": ("movement", "timing"), "patient": ("patience", "timing"),
          "active": ("aggression", "movement"), "information": ("game_reading", "communication")}


def style(profile, role):
    options = ("patient", "active", "information") if role in ("lurker", "rotator") else (
        "positional", "aggressive", "mobile")
    return max(options, key=lambda name: sum(profile["skills"][k] for k in TRAITS[name]))


# Concrete duties use different evidence even when they share a historical mastery family.
APTITUDE = {"entry": ("entry", "peeking"), "second": ("trades", "synchronization"),
            "lurker": ("lurking", "timing"), "support": ("support", "flashes"),
            "awper": ("sniper_rifles", "first_shot"), "flex": ("rifles", "decisions"),
            "anchor": ("positioning", "map_control"), "rotator": ("game_reading", "timing"),
            "aggressor": ("peeking", "map_control")}


def fit(profile, role):
    a, b = APTITUDE[role]
    return (profile["skills"][a] + profile["skills"][b]) / 2 + profile["roleMastery"].get(FAMILY[role], 0)


def validate_versions(c):
    from .database import require
    for key in ("rosterDuties", "rosterPlan", "coachInstructions"):
        field = c.get(key, {"version": 1})
        require(isinstance(field, dict) and type(field.get("version")) is int and field["version"] == 1,
                "Несовместимая версия назначений")


def specialties(member, profile, plan, side):
    custom = plan.get("specialties", {}).get(member["player"], {}).get(side, {})
    primary = custom.get("primary", LEGACY[side][member["role"]])
    secondary = custom.get("secondary")
    if not secondary or secondary == primary:
        secondary = max((r for r in ROLES[side] if r != primary), key=lambda r: fit(profile, r))
    return primary, secondary


def apply_edit(c, pack, command):
    from . import training
    from .database import require
    side, scope, key = (command.get(k) for k in ("side", "scope", "field"))
    require(isinstance(side, str) and side in ROLES, "Выберите сторону")
    require(scope == "default" or scope in training.maps(c), "Выберите карту")
    require(isinstance(key, str) and key in (*DUTIES, "role", "primary", "secondary"), "Неизвестное назначение")
    require("value" in command and set(command) <= {"field", "side", "scope", "player", "value"},
            "Некорректные параметры назначения")
    value = command["value"]
    pid = command.get("player")
    members = training.members(c, pack, c["team"])
    plan = c.setdefault("rosterPlan", {"version": 1})
    edit_officer = key in ("igl", "secondaryCaller")
    if key in ("primary", "secondary", "role"):
        require(pid in members and (value is None or isinstance(value, str) and value in ROLES[side]),
                "Выберите своего игрока и роль его стороны")
    if key in ("primary", "secondary"):
        require(scope == "default", "Специализация действует на всех картах")
        player = pack["players"][pid]
        slot = members.index(pid)
        member = {"player": pid, "role": player["role"] or world.SLOT_ROLES[slot]}
        primary, _ = specialties(member, player, plan, side)
        require(key != "secondary" or value != primary, "Дополнительная специализация должна отличаться")
        group = plan.setdefault("specialties", {}).setdefault(pid, {}).setdefault(side, {})
        if key == "primary" and value == group.get("secondary"):
            group.pop("secondary", None)
    else:
        require(not c.get("office", {}).get("duties", {}).get("roster"), "Сначала верните ручное управление")
        group = plan.setdefault("scopes", {}).setdefault(scope, {}).setdefault(side, {})
        if key == "role":
            group = group.setdefault("roles", {})
            key = pid
        else:
            require(value is None or value in members, "Выберите игрока своего состава")
    if edit_officer:
        # Reject an impossible succession at every map that inherits the edited field.
        scopes = plan["scopes"]
        captain = pack["rosters"][c["teams"][c["team"]]]["captain"] or members[0]
        for arena in (scopes if scope == "default" else (scope,)):
            general = dict(scopes.get("default", {}).get(side, {}))
            local = dict(scopes.get(arena, {}).get(side, {}))
            edited = general if scope == "default" else local
            if value is None:
                edited.pop(key, None)
            else:
                edited[key] = value
            effective = general if arena == "default" else general | local
            require(effective.get("secondaryCaller") != effective.get("igl", captain),
                    "IGL и Secondary Caller должны быть разными игроками")
    if value is None:
        group.pop(key, None)
    else:
        group[key] = value


def resolve(domain, rid, scope, side, temporary_roles=None):
    """Resolve at map setup against the actual registration, including emergency replacements."""
    members = world.lineup(domain, rid)
    team = domain["teams"][domain["rosters"][rid]["team"]]
    validate_versions(team)
    plan = team["rosterPlan"]
    scopes = plan.get("scopes", {})
    default = scopes.get("default", {}).get(side, {})
    local = scopes.get(scope, {}).get(side, {})
    players = domain["players"]
    staff = plan.get("delegate")
    rows = {}
    for m in members:
        pid = m["player"]
        primary, secondary = specialties(m, players[pid], plan, side)
        role = local.get("roles", {}).get(pid, default.get("roles", {}).get(pid, primary))
        rows[pid] = dict(primary=primary, secondary=secondary, role=role)
    if staff:
        # Reserve scarce specialists first. A coach's tactical assessment determines
        # how strongly they favour demonstrated fit over the player's specializations.
        jobs = ("awper", "entry", "support", "lurker", "second") if side == "T" else (
            "awper", "anchor", "rotator", "support", "aggressor")
        available = list(rows)
        for job in jobs:
            def suitability(pid):
                row = rows[pid]
                preference = 2 if row["primary"] == job else int(row["secondary"] == job)
                return preference * 24 + fit(players[pid], job) * staff["quality"] / 100
            selected = max(available, key=suitability)
            rows[selected]["role"] = job
            available.remove(selected)

    for pid, role in (temporary_roles or {}).items():
        rows[pid]["role"] = role

    def officer(duty, fallback, excluded=()):
        if not staff:
            for layer in (local, default):
                pid = layer.get(duty)
                if pid in rows and pid not in excluded:
                    return pid
        return fallback

    def best(keys, excluded=()):
        return max((p for p in rows if p not in excluded),
                   key=lambda p: sum(players[p]["skills"][k] for k in keys), default=None)

    registered = next(m["player"] for m in members if m["captain"])
    calls = ("calling", "leadership", "communication")
    igl = officer("igl", best(calls) if staff else registered)
    deputy = officer("secondaryCaller", best(calls, (igl,)), (igl,))
    snipers = {p for p in rows if rows[p]["role"] == "awper"}
    backup = officer("secondaryAwper", best(("sniper_rifles", "positioning"), snipers), snipers)
    closer = officer("closer", best(("clutch", "postplant", "patience")))
    carriers = team.get("bombCarriers", {})
    carrier = next((carriers[k] for k in (scope, "default") if carriers.get(k) in rows), None)
    if staff:
        carrier = max(rows, key=lambda p: (rows[p]["role"] == "support", players[p]["skills"]["execution"]))
    if side == "CT":
        # Slots identify registered players. Seats identify anchor, crossfire and mobile posts.
        rank = {"anchor": 0, "support": 1, "awper": 1, "aggressor": 2, "flex": 2, "rotator": 3}
        seats = sorted(range(len(members)), key=lambda i: rank[rows[members[i]["player"]]["role"]])
        for seat, slot in enumerate(seats):
            rows[members[slot]["player"]].update(formationSeat=seat, anchorSlot=seats[seat - 2] if seat in (2, 3) else -1)
    for pid, row in rows.items():
        role = row["role"]
        row.update(family=FAMILY[role], style=style(players[pid], role), label=ROLES[side][role],
                   igl=pid == igl, secondaryCaller=pid == deputy, secondaryAwper=pid == backup,
                   closer=pid == closer, carrier=side == "T" and pid == carrier)
    return rows


def public_view(domain, rid):
    plan = domain["teams"][domain["rosters"][rid]["team"]]["rosterPlan"]
    scopes = plan.get("scopes", {})
    # Most maps inherit exactly the same five. Ship that projection once.
    return dict(roles=ROLES, duties=DUTIES, styles=STYLE_LABELS, scopes=scopes,
                assignments={scope: {side: resolve(domain, rid, scope, side) for side in ROLES}
                             for scope in ("default", *sorted(scopes.keys() - {"default"}))})


def match_assignments(domain, rid, scope, side):
    from . import coaching_intent
    tid = domain["rosters"][rid]["team"]
    team = domain["teams"][tid]
    register = team.get("coachInstructions")
    roles = {}
    if register:
        members = [m["player"] for m in world.lineup(domain, rid)]
        instructions = coaching_intent.applicable(register, tid, members, scope, side, team.get("fixture"))
        roles = {r["player"]: r["value"] for r in instructions if r["category"] == "role"}
    return resolve(domain, rid, scope, side, roles)
