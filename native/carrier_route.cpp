#include "agent_turn.hpp"
#include <algorithm>
#include <limits>

namespace esport {
namespace {
struct Approach {
    Point goal;
    double ticks;
};
std::optional<Approach> approach(const OpeningMap &arena, const Json &a, const std::string &site,
                                 double speed, const Json &failed) {
    const auto &obj = arena.objectives();
    const auto &nav = obj.map();
    const auto pos = actor_point(a);
    auto points = obj.samples(site);
    std::stable_sort(points.begin(), points.end(), [&](const Point &p, const Point &q) {
        return distance(pos, p) < distance(pos, q);
    });
    std::optional<Approach> best;
    for (const auto &p : points) {
        if (best && distance(pos, p) / speed >= best->ticks) break;
        if (failed == p || obj.site_at(p) != site) continue;
        auto area = nav.locate(p);
        if (!area) continue;
        auto path = nav.path(a.at("navArea"), pos, *area, p, {});
        if (!path) continue;
        const double ticks = walk_length(pos, *path) / speed;
        if (!best || ticks < best->ticks) best = Approach{p, ticks};
    }
    return best;
}
}

// The last carrier has no entry partner to stage for. Keep a reachable plant
// goal until evidence changes its value, or movement actually fails there.
bool review_carrier(Json &w, const Json &cfg, const OpeningMap &arena, Json &plan,
                    const Json &carrier, const Reports &reports) {
    const auto &obj = arena.objectives();
    const auto &nav = obj.map();
    const auto now = w.at("tick").get<Tick>();
    const auto old = plan.at("site").get<std::string>();
    std::string occupied;
    Tick observed = -1;
    Point last_contact{};
    std::set<std::string> dead;
    for (const auto &kill : w.at("kills")) dead.insert(kill.at("target").get<std::string>());
    size_t enemies = 0;
    for (const auto &entry : w.at("agents"))
        if (entry.at("team") != carrier.at("team") && !dead.contains(entry.at("id"))) ++enemies;
    for (const auto *r : reports) {
        const auto tick = r->at("tick").get<Tick>();
        if (tick <= observed || tick > now || now - tick >= 75 || enemies != 1 ||
            dead.contains(r->at("id")) || r->value("disputed", false) ||
            (r->at("source") != "Радио" && r->at("source") != "Зрение")) continue;
        const auto position = actor_point(*r);
        const auto exact = obj.site_at(position);
        occupied = (exact ? exact : obj.reported_site(position)).value_or("");
        last_contact = position;
        observed = tick;
    }
    // A last-known defender can leave the reported site. Once even the
    // shortest geometrical transfer is possible, this report alone cannot
    // establish that the opposite plant is open.
    if (!occupied.empty()) {
        const auto other = occupied == "A" ? "B" : "A";
        const double reach = (now - observed) * cfg.at("mobility").at("Knife").at("run").get<double>() / 10.;
        const auto &plants = obj.samples(other);
        if (std::ranges::any_of(plants, [&](const Point &p) {
                return distance(last_contact, p) * nav.unit() <= reach;
            })) occupied.clear();
    }
    const auto prior = plan.find("carrierRoute");
    Json failed = nullptr;
    if (prior != plan.end()) {
        if (carrier.value("blockedTicks", 0) && carrier.value("blockedGoal", Json(nullptr)) == prior->at("goal"))
            failed = prior->at("goal");
        else if (occupied.empty() || prior->at("occupied") == occupied) {
            const auto &path = carrier.at("path");
            double left = distance(actor_point(carrier), prior->at("goal").get<Point>());
            if (!path.empty() && carrier.at("dest").size() == 5 &&
                carrier.at("motion").value("progressGoal", Json(nullptr)) == prior->at("goal"))
                left = walk_length(actor_point(carrier), path.get<WalkPath>());
            const auto &gun = cfg.at("mobility").at(carrier.at("weapon").get<std::string>());
            const double ticks = left * nav.unit() * 10 / (gun.at("run").get<double>() * std::min(1., move_speed(player_profile(w, carrier))));
            if (ticks + cfg.at("rules").at("plant").get<int>() < w.at("deadline").get<Tick>() - now) return true;
        }
    }
    const auto &gun = cfg.at("mobility").at(carrier.at("weapon").get<std::string>());
    const double speed = gun.at("run").get<double>() / (10 * nav.unit()) *
                         std::min(1., move_speed(player_profile(w, carrier)));
    const auto remaining = w.at("deadline").get<Tick>() - now;
    const auto plant = cfg.at("rules").at("plant").get<int>();
    const auto candidate = approach(arena, carrier, old, speed, failed);
    const auto other = old == "A" ? "B" : "A";
    auto choice = candidate;
    std::string site = old;
    if (!choice || choice->ticks + plant >= remaining || occupied == old) {
        const auto alternate = approach(arena, carrier, other, speed, failed);
        if (alternate && alternate->ticks + plant < remaining &&
            (!choice || choice->ticks + plant >= remaining || occupied == old)) {
            choice = alternate;
            site = other;
        }
    }
    if (!choice || choice->ticks + plant >= remaining) {
        plan.erase("carrierRoute");
        return false; // Recovery, fighting or saving can still be preferable.
    }
    plan["carrierRoute"] = {{"goal", choice->goal}, {"site", site}, {"occupied", occupied}, {"observed", observed}};
    plan["commandJobs"] = Json::object();
    plan.erase("regroup");
    if (plan.contains("probe") && plan.at("probe").is_object()) plan.at("probe")["released"] = now;
    if (old != site) {
        plan["site"] = site;
        plan["orders"] = arena.attack_orders(w, site, plan.at("lane"), plan.at("style"));
        plan["rotated"] = true;
        emit(w, "rotate", "Свободный подход для носителя C4 · " + site, "T")
            .update(Json{{"player", carrier.at("id")}, {"site", site}, {"from", old}, {"observed", observed}});
    }
    return true;
}
}
