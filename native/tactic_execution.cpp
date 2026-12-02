#include "tactic_execution.hpp"
#include "locomotion.hpp"
#include <algorithm>
#include <cmath>
#include <numbers>

namespace esport {
namespace {
Point pos(const Json &p) { return {p.at("x"), p.at("y"), p.value("z", 0.)}; }

int execution_delay(const Json &w, const Json &a, const Json &player, const Json &board) {
    const auto &skills = player.at("skills");
    const std::string role = a.at("playingRole");
    int delay = 1 + (100 - skills.at("execution").get<int>()) / 20 +
                (100 - player.at("roleMastery").value(role, 0)) / 35;
    if (player.contains("tactics")) {
        auto key = board.at("id").get<std::string>() + "@" + board.at("revision").dump();
        auto map = board.at("map").get<std::string>();
        if (map.starts_with("de_"))
            map.erase(0, 3);
        int pairs = 0, count = 0;
        std::string id = a.at("playerId");
        for (const auto &mate : w.at("agents")) {
            if (mate.at("team") != a.at("team") || mate.at("hp") == 0 || mate.at("playerId") == id)
                continue;
            std::string other = mate.at("playerId");
            pairs += w.at("domain").at("chemistry").value(std::min(id, other) + "|" + std::max(id, other), 0);
            ++count;
        }
        double understanding = .65 * player.at("tactics").value(key, 0) +
                               .2 * player.at("mapKnowledge").value(map, 45) +
                               .15 * pairs / std::max(1, count);
        delay += static_cast<int>(std::nearbyint((50 - understanding) / 13));
    }
    if (a.contains("mind")) {
        delay += std::max(0,-a.at("mind").at("focus").get<int>())/8;
        if (a.contains("coachOrder") && a.at("coachOrder").at("kind")=="tempo") delay-=2;
    }
    return std::max(1, delay);
}
} // namespace

double walk_length(Point origin, const WalkPath &route) {
    double length = 0;
    for (auto &[x, y, z, area] : route) {
        Point q{x, y, z};
        length += distance(origin, q);
        origin = q;
    }
    return length;
}
double move_speed(const Json &player) {
    const auto &s = player.at("skills");
    return .82 + s.at("movement").get<double>() * .003 -
           player.at("fatigue").get<double>() * (110 - s.at("fatigue_resistance").get<double>()) / 35000;
}

namespace {
// Re-entering the same observed line after actually taking shelter is
// evidence about this approach. Price an alternate against the round clock.
// A different bearing, expired report, or unreachable detour releases it.
std::optional<AreaId> exposed_approach(Json &a, const PhysicalNavigation &map, const Point &goal,
                                       Tick now, Tick available, double pace) {
    if (!a.contains("motion")) return {};
    auto &m = a.at("motion");
    auto record = m.find("exposure");
    if (record == m.end() || record->at("shelter") == goal) return {};
    auto &e = *record;
    if (!e.at("repeated").get<bool>()) return {};
    const auto &intel = a.at("knowledge");
    const auto seen = intel.find(e.at("enemy").get<std::string>());
    if (seen == intel.end() || now - seen->at("tick").get<Tick>() >= 75 ||
        distance(pos(*seen), e.at("bearing").get<Point>()) >= 15) return {};
    const AreaId contested = e.at("area");
    if (e.value("goal", Json(nullptr)) != goal) {
        const auto zone = map.locate(goal);
        auto route = zone && *zone != contested && a.at("navArea") != contested
                     ? map.path(a.at("navArea"), pos(a), *zone, goal, {contested}) : std::nullopt;
        e["goal"] = goal;
        e["feasible"] = route && walk_length(pos(a), *route) <= pace * available;
    }
    return e.at("feasible") == true ? std::optional<AreaId>(contested) : std::nullopt;
}
}
bool travel(Json &a, const Json &player, const Json &world, const Json &cfg, const PhysicalNavigation &map, const Point &goal, double pace,
            const std::vector<Hazard> &fire, Tick now) {
    const auto &dest = a.at("dest");
    std::optional<Destination> destination;
    if (dest.size() == 5 && !dest[0].is_null())
        destination = Destination{dest[0].get<AreaId>(), Point{dest[1], dest[2], dest[3]},
                                  dest[4].get<std::set<AreaId>>()};
    MotionState motion{pos(a),
                       a.at("navArea"),
                       a.at("heading"),
                       a.value("blockedTicks", 0),
                       a.at("path").get<WalkPath>(),
                       destination};
    const auto speed = movement_budget(a, world, cfg, goal, pace, move_speed(player), map.unit());
    const auto remaining = world.at("deadline").get<Tick>() - now;
    const auto contested = exposed_approach(a, map, goal, now, remaining, speed);
    auto result = map.walk(motion, goal, speed, fire, a.contains("motion"), contested);
    if (a.contains("motion") && result.moved) {
        // Intent continuity must refer to the route actually followed. A
        // cover move, or finishing an old portal, is not assignment progress.
        auto &m = a.at("motion");
        m["progressGoal"] = motion.destination ? Json(std::get<1>(*motion.destination)) : Json(nullptr);
        m["progressTick"] = now;
        if (auto e = m.find("exposure"); e != m.end() && e->at("shelter") != goal) {
            const Point shelter = e->at("shelter");
            const auto before = distance(pos(a), shelter);
            if (before < 3 && distance(motion.position, shelter) > before) (*e)["left"] = true;
        }
    }
    a["blockedTicks"] = motion.blocked_ticks;
    if (result.replanned) {
        const auto &[zone, p, avoided] = motion.destination.value();
        a["dest"] = Json::array({zone, p[0], p[1], p[2], avoided});
        a["path"] = motion.path;
    } else if (result.consumed) {
        auto &path = a.at("path");
        path.erase(path.begin(), path.begin() + result.consumed);
    }
    if (result.moved) {
        a["x"] = motion.position[0];
        a["y"] = motion.position[1];
        a["z"] = motion.position[2];
        a["heading"] = motion.heading;
    }
    a["navArea"] = motion.area;
    if (result.waiting)
        a["status"] = "Пережидает огонь за укрытием";
    if (motion.blocked_ticks) {
        a["lastBlockedTick"] = now;
        a["blockedGoal"] = goal;
    }
    return result.moved;
}

Json board_step(Json &w, Json &a, const Json &cfg, const Objectives &objectives, const Json &bomb,
                const std::vector<Hazard> &fire) {
    const Tick now = w.at("tick");
    const int index = a.at("stepIndex");
    const auto &board = w.at("plans").at(a.at("team").get<std::string>()).at("board");
    const auto &steps = board.at("slots").at(a.at("slot").get<int>());
    const auto hold = Json::array({"hold", nullptr});
    if (now < a.at("stepReady").get<Tick>()) {
        a["status"] = "Готовит следующий шаг";
        return hold;
    }
    if (index < 0)
        throw std::invalid_argument("Недопустимый номер шага тактики");
    if (static_cast<std::size_t>(index) >= steps.size())
        return nullptr;
    const auto &step = steps.at(index);
    const std::string kind = step.at("kind");
    const auto goal = pos(step);
    const auto &player = w.at("domain").at("players").at(a.at("playerId").get<std::string>());
    a["status"] = cfg.at("boardLabels").at(kind).get<std::string>() + " · точка " + std::to_string(index + 1);
    if (w.contains("agentPolicy")) {
        const char *reason = nullptr;
        const auto &inventory = a.at("utility");
        if (kind == "throw" && std::find(inventory.begin(), inventory.end(), step.at("utility")) == inventory.end())
            reason = "нет назначенной гранаты";
        else if (kind == "throw" && objectives.grid() && !objectives.grid()->clear(xy(a), {goal[0], goal[1]}))
            reason = "линия броска перекрыта";
        else if (kind == "plant" && !bomb.empty() && bomb.at("carrier") != a.at("id"))
            reason = "у игрока нет C4";
        else if (kind != "throw" && kind != "face" && a.value("blockedTicks", 0) >= 12 &&
                 a.value("blockedGoal", Json(nullptr)) == goal)
            reason = "маршрут повторно перекрыт";
        else if (objectives.grid() && a.value("blockedStep", -1) == index && a.value("boardFailures", 0) >= 12)
            reason = "маршрут повторно перекрыт";
        if (reason) {
            a["stepIndex"] = index + 1;
            a["stepUntil"] = nullptr;
            a["stepReady"] = plus_ticks(now, execution_delay(w, a, player, board));
            a["status"] = std::string("Отклоняет шаг · ") + reason;
            a["lastRefusal"] = {{"tick", now}, {"step", index}, {"reason", reason}};
            emit(w, "order_refused", a.at("name").get<std::string>() + " · " + a.at("status").get<std::string>(), a.at("team"))
                .update(Json{{"player", a.at("id")}, {"step", index}, {"reason", reason}});
            if (a.contains("mind")) a.at("lastRefusal")["event"] = w.at("serial");
            return hold;
        }
    }
    if (kind != "throw" && kind != "face" && pos(a) != goal) {
        double pace = kind == "exit" || kind == "retreat" ? 2. : 1.;
        bool moved;
        if (auto grid = objectives.grid()) {
            Json hazards = Json::array();
            for (auto &[p, r] : fire)
                hazards.push_back(Json{{"x", p[0]}, {"y", p[1]}, {"radius", r}});
            moved = grid->walk(a, Json::array({step.at("x"), step.at("y")}), movement_budget(a, w, cfg, goal, pace, move_speed(player), training_unit),
                               hazards, true);
        } else
            moved = travel(a, player, w, cfg, objectives.map(), goal, pace, fire, now);
        if (objectives.grid() && w.contains("agentPolicy")) {
            int failures = a.value("blockedStep", -1) == index ? a.value("boardFailures", 0) : 0;
            a["blockedStep"] = index;
            a["boardFailures"] = moved ? 0 : failures + 1;
        }
        if (!moved)
            return hold;
        if (kind == "retreat")
            a["heading"] = a.at("heading").get<double>() + std::numbers::pi;
        return Json::array({"move", nullptr});
    }
    if (kind == "face" || kind == "hold" || kind == "wait") {
        if (kind == "face")
            a["heading"] = std::atan2(goal[1] - a.at("y").get<double>(), goal[0] - a.at("x").get<double>());
        else if (kind == "hold")
            a["heading"] = (a.at("team") == "CT" ? std::numbers::pi : 0.) +
                           1.6 * std::sin((now + a.at("slot").get<int>() * 12) / 16.);
        if (a.at("stepUntil").is_null())
            a["stepUntil"] = plus_ticks(now, step.at("seconds").get<int>() * 10);
        if (now < a.at("stepUntil").get<Tick>())
            return hold;
    }
    a["stepIndex"] = index + 1;
    a["stepUntil"] = nullptr;
    Json intent = hold;
    if (kind == "plant" && !bomb.empty() && bomb.at("carrier") == a.at("id")) {
        const auto site = objectives.site_at(goal);
        intent = Json::array({"plant", site ? Json(*site) : Json(nullptr)});
    }
    if (kind == "throw") {
        const auto &inventory = a.at("utility");
        if (objectives.grid() && !objectives.grid()->clear(xy(a), {goal[0], goal[1]}))
            a["status"] = "Пропускает бросок · путь перекрыт";
        else if (std::find(inventory.begin(), inventory.end(), step.at("utility")) != inventory.end()) {
            if (now < a.at("throwAt").get<Tick>()) {
                a["stepIndex"] = index;
                return hold;
            }
            intent = Json::array({"throw", step});
        } else
            a["status"] = "Пропускает бросок · нет гранаты";
    }
    a["stepReady"] = plus_ticks(now, execution_delay(w, a, player, board));
    return intent;
}
} // namespace esport
