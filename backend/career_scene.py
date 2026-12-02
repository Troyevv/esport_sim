"""Public directory of the edition pinned to the active career."""

from . import club_art, scene_portraits, staff


def media_path(pack):
    return f"/api/database/{pack['id']}/{pack['revision']}/media/"


def identity(pack, badges, group, key, row):
    visual = dict(flag=row.get("nationality") or row.get("region"))
    if group in ("teams", "organizations"):
        badge = badges.get(group + "/" + key) or club_art.archive_badge(pack["id"],row) or row.get("logo")
        visual["club"] = True
        if badge:
            visual["url"] = media_path(pack) + group + "/" + key
            if isinstance(badge, dict):
                visual["badgeLicense"] = badge.get("license")
                visual["gameBadge"] = badge.get("changes","").startswith("Игровая эмблема")
    return dict(id=key, name=row["name"], visual=visual)


def directory(pack, badges, portraits, own_team=None, positions=None, active_rosters=None):
    teams = {}
    for key, row in pack["teams"].items():
        team = identity(pack, badges, "teams", key, row)
        teams[key] = dict(**team, organization=row["organization"], region=row["region"],
                          teamType=row.get("teamType", "unknown"), tier=row["tier"], members=[])
    # A partial, recent roster supersedes an older full five for directory purposes.
    membership = {}
    for _, row in sorted(pack["rosters"].items(), key=lambda pair: (pair[1]["date"], pair[0])):
        if row["date"] <= pack["asOf"]:
            teams[row["team"]]["members"] = row["players"]
            teams[row["team"]]["rosterDate"] = row["date"]
    # When a career changes its registered five, the saved registration takes
    # precedence over the edition's historical snapshot.
    for tid,rid in (active_rosters or {}).items():
        row=pack["rosters"].get(rid)
        if tid in teams and row and row["team"]==tid:
            teams[tid]["members"]=row["players"]
            teams[tid]["rosterDate"]=row["date"]
    for tid, team in teams.items():
        for pid in team["members"]:
            membership.setdefault(pid, []).append(tid)
    players = {}
    heads = scene_portraits.index(pack, portraits, badges, warm=bool(own_team))
    palettes=portraits.flame.brands(pack,badges)[1]
    for pid, row in pack["players"].items():
        p = identity(pack, badges, "players", pid, row)
        clubs = membership.get(pid, [])
        if row["contract"] == "free":
            clubs = []
        elif clubs:
            latest = max(teams[club]["rosterDate"] for club in clubs)
            clubs = [club for club in clubs if teams[club]["rosterDate"] == latest]
        tid = clubs[0] if len(clubs) == 1 else None
        head = heads.get(pid, {})
        if photo := scene_portraits.embedded_photo(pack, "players", pid, row):
            p["visual"]["photo"] = photo
        if head.get("lineupPhoto"):
            p["visual"]["lineupPhoto"] = head["lineupPhoto"]
        p["visual"].update(player=True, fit=row.get("portraitFit"), head=media_path(pack) + "appearance/" + pid if row.get("appearance")
                           else head.get("image"))
        if tid:
            t = teams[tid]
            p["visual"]["kit"] = dict(id=tid, name=t["name"], palette=palettes.get(tid), design=pack["teams"][tid].get("kit"),
                                      badge=t["visual"].get("url"), badgeLicense=t["visual"].get("badgeLicense"))
        players[pid] = dict(**p, teams=clubs, realName=row["realName"], born=row["born"],
                            role=row["role"], contract=row["contract"], statistics=row["statistics"])
    specialists = {}
    for sid,row in pack["staff"].items():
        person = identity(pack, badges, "staff", sid, row)
        tid = row["team"]
        role = staff.position(row["role"])
        if own_team and tid == own_team:
            role = (positions or {}).get(sid, role)
            person["professional"] = staff.profile(sid, row)
        person.update(team=tid, role=staff.ROLES[role], realName=row["realName"])
        person["visual"].update(player=True, staff=True, fit=row.get("portraitFit"), head=(media_path(pack)+"staff-appearance/"+sid if row.get("appearance") else heads.get(sid, {}).get("image")), photo=row.get("photo"))
        if tid:
            t = teams[tid]
            person["visual"]["kit"] = dict(id=tid,name=t["name"],palette=palettes.get(tid),design=pack["teams"][tid].get("kit"),
                                          badge=t["visual"].get("url"),badgeLicense=t["visual"].get("badgeLicense"))
        person["visual"]["lineupPhoto"] = heads.get(sid, {}).get("lineupPhoto")
        specialists[sid] = person
    return dict(
        teams=teams, players=players,
        organizations={k: dict(**identity(pack, badges, "organizations", k, r), founded=r["founded"])
                       for k, r in pack["organizations"].items()},
        staff=specialists,
    )
