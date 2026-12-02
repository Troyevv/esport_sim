"""R5.8.2 decisions and their execution on a real mesh with a versioned checkpoint."""

from copy import deepcopy
import json
from math import atan2, cos, dist

import pytest

from backend import cs2_maps, native_match_state
from tests.test_team_attack import review
from tools.review_attack_duties import initial

pytestmark = pytest.mark.skipif(
    "de_mirage" not in cs2_maps.installed(), reason="Нужна физическая Mirage"
)


def actors(world):
    return {a["id"]: a for a in world["agents"] if a["team"] == "T" and a["hp"]}


def point(a):
    return tuple(a[k] for k in "xyz")


def advance(world, ticks):
    owner = native_match_state.open_game(world)
    assert owner.advance(ticks) == ticks
    return json.loads(owner.snapshot())


@pytest.fixture(scope="module")
def attack():
    owner = initial("de_mirage", 56705, 13)
    owner.advance(80)
    return dict(json.loads(owner.snapshot()), agentPolicy=14)


@pytest.fixture(scope="module")
def planted():
    owner = initial("de_mirage", 56705, 13)
    owner.advance(7570)
    w = json.loads(owner.snapshot())
    assert w["phase"] == "planted" and len(actors(w)) >= 3
    return dict(w, agentPolicy=14)


def test_weapon_changes_assignment_and_second_replaces_dead_entry(attack):
    w = deepcopy(attack)
    bare = review(w)["plans"]["T"]["attackDuties"]
    assert {d["role"] for d in bare.values()} == {
        "entry",
        "second",
        "support",
        "lurker",
        "flex",
    }
    actors(w)["T5"]["weapon"] = "AWP"
    scoped = review(w)["plans"]["T"]["attackDuties"]
    assert scoped["T5"]["role"] == "awper"
    w = review(attack)
    lead = next(i for i, d in bare.items() if d["role"] == "entry")
    second = bare[lead]["partner"]
    actors(w)[lead]["hp"] = 0
    w["plans"]["T"]["review"] = w["tick"] + 30
    replacement = review(w)["plans"]["T"]["attackDuties"]
    assert lead not in replacement and replacement[second]["role"] == "entry"
    assert replacement[replacement[second]["partner"]]["role"] == "second"


def test_space_command_changes_who_actually_advances(attack):
    old = advance(dict(attack, agentPolicy=13), 18)
    new = advance(attack, 18)
    plan = new["plans"]["T"]
    assert plan["commandKind"] == old["plans"]["T"]["commandKind"] == "space"
    lead = next(i for i, d in plan["attackDuties"].items() if d["role"] == "entry")
    assert lead in plan["commandJobs"] and lead not in old["plans"]["T"]["commandJobs"]
    assert dist(point(actors(old)[lead]), point(actors(new)[lead])) > 5


def test_reachable_sectors_executed_and_checkpoint_is_exact(planted):
    w = review(planted)
    plan = w["plans"]["T"]
    jobs = plan["plantDuties"]
    space = cs2_maps.get("de_mirage")
    assert set(jobs) == actors(w).keys()
    assert len({j["sector"] for j in jobs.values()}) >= 2
    assert any(space.site_at(j["hold"]) != w["bomb"]["site"] for j in jobs.values())
    for i, job in jobs.items():
        a = actors(w)[i]
        assert (
            space.path(
                a["navArea"],
                point(a),
                space._locate(job["hold"]),
                tuple(job["hold"]),
                frozenset(),
            )
            is not None
        )
        if job["line"]:
            assert not space.hit(job["hold"], job["watch"], 1, 64, 64)
        if mate := job["partner"]:
            assert not space.hit(job["hold"], jobs[mate]["watch"], 1, 64, 64)
            assert not space.hit(jobs[mate]["hold"], job["watch"], 1, 64, 64)
    assert any(j["partner"] for j in jobs.values())
    final = advance(planted, 47)
    assert advance(advance(planted, 18), 29) == final
    guards = []
    for i, a in actors(final).items():
        job = final["plans"]["T"]["plantDuties"][i]
        q = job["watch"]
        if (
            dist(point(a), job["hold"]) < 4
            and cos(atan2(q[1] - a["y"], q[0] - a["x"]) - a["heading"]) >= 0.5
            and not space.hit(point(a), q, 1, 64, 64)
        ):
            guards.append(job["sector"])
    assert len(set(guards)) >= 2


def test_known_contact_changes_coverage_and_expiry_releases_it(planted):
    w = review(planted)
    old = w["plans"]["T"]["plantDuties"]
    for a in w["agents"]:
        if a["team"] == "CT":
            a.update(x=0, y=0, z=0, weapon="AWP")
    assert review(w)["plans"]["T"]["plantDuties"] == old
    captain = actors(w)[w["plans"]["T"]["captain"]]
    captain["knowledge"] = {}
    site = w["bomb"]["site"]
    space = cs2_maps.get("de_mirage")
    approaches = space.ingress(site, 0)
    # Visible end of the Palace approach. The previous two markers are behind masonry.
    q = approaches[19]
    assert all(dist(j["watch"], q) > 12 for j in old.values())
    captain["knowledge"]["CT1"] = dict(
        id="CT1", source="Радио", tick=w["tick"], x=q[0], y=q[1], z=q[2]
    )
    w["plans"]["T"]["review"] = w["tick"] + 30
    informed = review(w)
    jobs = informed["plans"]["T"]["plantDuties"]
    assert jobs != old and any(j["watch"] == list(q) for j in jobs.values())
    informed["tick"] += 36
    expired = review(informed)
    assert not any(
        j["watch"] == list(q) for j in expired["plans"]["T"]["plantDuties"].values()
    )
    guard = expired["plans"]["T"]["deviceWatch"]
    actors(expired)[guard]["hp"] = 0
    rotated = review(expired)["plans"]["T"]
    assert guard not in rotated["plantDuties"] and rotated["deviceWatch"] != guard
    assert all(j["partner"] != guard for j in rotated["plantDuties"].values())


def test_plan_and_buy_adapt_on_otherwise_identical_inputs(attack):
    w = deepcopy(attack)
    actors(w)["T1"]["hp"] = 0
    w["plans"]["T"].update(review=0, style="Быстро")
    assert review(w)["plans"]["T"]["attackDuties"]["T5"]["role"] == "flex"
    w["plans"]["T"]["style"] = "Контроль карты"
    assert review(w)["plans"]["T"]["attackDuties"]["T5"]["role"] == "lurker"
    w = deepcopy(attack)
    equipment = [
        ("entry", "Glock", 0, []),
        ("entry", "Glock", 100, ["Свет"]),
        ("lurker", "Glock", 0, ["Свет"]),
        ("second", "AK-47", 0, []),
        ("awper", "Glock", 100, ["Свет"]),
    ]
    for actor, (role, gun, armor, utility) in zip(
        actors(w).values(), equipment, strict=True
    ):
        actor.update(sideRole=role, weapon=gun, armor=armor, utility=utility)
    w["plans"]["T"].update(review=0, buy="Полная")
    full = review(w)["plans"]["T"]["attackDuties"]
    w["plans"]["T"]["buy"] = "Эко"
    eco = review(w)["plans"]["T"]["attackDuties"]
    assert full["T1"]["role"] == eco["T2"]["role"] == "entry"
    assert full["T2"]["role"] == eco["T1"]["role"] == "flex"


def test_last_tick_preserves_feasible_station_and_real_trade_line(planted):
    w = deepcopy(planted)
    w["deadline"] = w["tick"] + 1
    plan = review(w)["plans"]["T"]
    for i, job in plan["plantDuties"].items():
        assert job["eta"] < 1 and dist(point(actors(w)[i]), job["hold"]) < 2.5


@pytest.mark.parametrize(
    ("name", "seed", "tick", "who", "role", "status"),
    [
        ("de_dust2", 56703, 7195, "T4", "awper", "Держит дальнюю линию выхода"),
        (
            "de_anubis",
            56701,
            12695,
            "T1",
            "lurker",
            "Наблюдает переход между подходами",
        ),
        ("de_mirage", 56705, 2475, "T1", "second", "Сближается для размена"),
    ],
)
def test_specialist_executes_in_unedited_bo1(name, seed, tick, who, role, status):
    if name not in cs2_maps.installed():
        pytest.skip(f"Нужна физическая {name}")
    owner = initial(name, seed, 14)
    owner.advance(tick)
    w = json.loads(owner.snapshot())
    a = actors(w)[who]
    plan = w["plans"]["T"]
    assert plan["attackDuties"][who]["role"] == role and a["status"] == status
    if role == "awper":
        assert a["weapon"] == "AWP"
        geometry = cs2_maps.get(name)
        order = plan["orders"]["slots"][a["slot"]]
        assert any(
            dist(point(a), g) >= 24
            and cos(atan2(g[1] - a["y"], g[0] - a["x"]) - a["heading"]) >= 0.5
            and not geometry.hit(point(a), g, 1, 64, 64)
            for g in geometry.ingress(plan["site"], order["lane"])
        )


def test_flex_takes_trade_duty_and_support_throws_in_real_anubis_rounds():
    if "de_anubis" not in cs2_maps.installed():
        pytest.skip("Нужна физическая Anubis")
    owner = initial("de_anubis", 56701, 14)
    owner.advance(450)
    w = json.loads(owner.snapshot())
    assert actors(w)["T1"]["sideRole"] == "flex"
    assert w["plans"]["T"]["attackDuties"]["T1"] == {"role": "second", "partner": "T5"}
    owner.advance(1728 - 450)
    w = json.loads(owner.snapshot())
    assert w["plans"]["T"]["attackDuties"]["T4"]["role"] == "support"
    assert any(
        e["kind"] == "throw"
        and e["tick"] == 1728
        and e.get("player") == "T4"
        and e["utility"] == "Свет"
        and e["purpose"] == "Изолирует контакт"
        for e in w["events"]
    )
