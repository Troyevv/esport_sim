#include "attack_duties.hpp"
#include "tactic_execution.hpp"
#include <algorithm>
#include <cmath>

namespace esport {
namespace {
struct Station {
    Point hold, watch;
    int sector;
    bool sight;
    std::string id;
};
bool sightline(const PhysicalNavigation &nav, const Point &p, const Point &q) {
    return !nav.hit(p, q, 1, 64, 64);
}
double cross_angle(const Point &a, const Point &b, const Point &q) {
    double ax = a[0] - q[0], ay = a[1] - q[1], bx = b[0] - q[0], by = b[1] - q[1];
    return std::abs(ax * by - ay * bx) / std::max(1., std::hypot(ax, ay) * std::hypot(bx, by));
}
} // namespace

void assign_postplant(const Json &w, const Json &cfg, const OpeningMap &arena, Json &plan, const Squad &squad,
                      const Reports &reports) {
    const auto &obj = arena.objectives();
    const auto &nav = obj.map();
    const auto &device = w.at("bomb");
    const Point bomb = actor_point(device);
    const std::string site = device.at("site");
    const Tick now = w.at("tick"), left = w.at("deadline").get<Tick>() - now;
    std::vector<Point> sectors;
    for (const auto &lane : obj.ingress().at(site)) {
        auto gate =
            std::find_if(lane.rbegin(), lane.rend(), [&](const Point &q) { return distance(q, bomb) > 12; });
        if (gate != lane.rend() &&
            std::ranges::none_of(sectors, [&](auto &p) { return distance(p, *gate) < 5; }))
            sectors.push_back(*gate);
    }
    const int device_sector = static_cast<int>(sectors.size());
    sectors.push_back(bomb);
    int threat = -1;
    const Json *report = nullptr;
    for (const auto *r : reports) {
        const auto age = now - r->at("tick").get<Tick>();
        if (age < 0 || age >= 35 || r->value("disputed", false) || distance(actor_point(*r), bomb) > 85 ||
            (r->at("source") != "Радио" && r->at("source") != "Зрение"))
            continue;
        if (!report || r->at("tick") > report->at("tick"))
            report = r;
    }
    // A delivered contact can open a third direction as well as reinforce an entrance.
    if (report) {
        const Point seen = actor_point(*report);
        auto closest = std::ranges::min_element(sectors, {}, [&](auto &q) { return distance(q, seen); });
        threat = static_cast<int>(closest - sectors.begin());
        if (distance(*closest, seen) > 12) {
            threat = static_cast<int>(sectors.size());
            sectors.push_back(seen);
        }
    }
    Squad ordered = squad;
    auto risk = [&](auto a) {
        return std::pair{distance(actor_point(*a), bomb), a->at("slot").template get<int>()};
    };
    std::stable_sort(ordered.begin(), ordered.end(), [&](auto a, auto b) { return risk(a) < risk(b); });
    const auto guard = ordered.front()->at("id").get<std::string>();
    Json key = Json::array({bomb, sectors, threat, left <= cfg.at("rules").at("defuse").get<int>()});
    for (auto a : squad)
        key.push_back(
            {a->at("id"), a->at("weapon"), a->at("utility").size(), a->value("blockedTicks", 0) >= 5});
    if (plan.contains("plantKey") && plan.at("plantKey") == key)
        return;
    std::vector<Point> candidates;
    auto add = [&](const Point &q) {
        if (std::ranges::none_of(candidates, [&](const auto &p) { return distance(p, q) < 4; }))
            candidates.push_back(q);
    };
    for (auto a : squad)
        add(actor_point(*a));
    for (const auto &[id, q] : arena.layout().holds.at(site))
        if (distance(q, bomb) <= 65)
            add(q);
    // Include legal off-site stations on both sides of the actual plant, including
    // maps where the named holds all face the same entrance.
    std::vector<Point> nearby;
    for (const auto &[id, q] : nav.centers())
        if (distance(q, bomb) < 55)
            nearby.push_back(q);
    std::stable_sort(nearby.begin(), nearby.end(),
                     [&](auto &p, auto &q) { return distance(p, bomb) < distance(q, bomb); });
    for (const auto &q : nearby)
        if (std::ranges::none_of(candidates, [&](auto &p) { return distance(p, q) < 10; }))
            add(q);
    // Geometry belongs to the position, not to the player evaluating it. Reuse
    // the same collision samples for the whole squad and all possible partners.
    std::map<Point, std::vector<bool>> lines;
    std::map<Point, bool> device_lines;
    for (const auto &q : candidates) {
        auto &row = lines[q];
        for (const auto &gate : sectors)
            row.push_back(sightline(nav, q, gate));
        device_lines[q] = !nav.hit(q, bomb, 1, 64, 40);
    }
    std::vector<int> covered(sectors.size());
    std::vector<Station> placed;
    Json jobs = Json::object();
    for (auto a : ordered) {
        const std::string id = a->at("id"), weapon = a->at("weapon");
        const auto pos = actor_point(*a);
        const bool scope = weapon == "AWP" || weapon == "SSG 08";
        const bool pistol = std::find(cfg.at("sidearms").begin(), cfg.at("sidearms").end(), weapon) !=
                            cfg.at("sidearms").end();
        const double range = scope ? 48. : pistol ? 17. : 31.;
        const double pace = std::min(1., move_speed(player_profile(w, *a))) *
                            cfg.at("mobility").at(weapon).at("run").get<double>() / (10 * nav.unit());
        struct Choice {
            double score;
            Point hold;
            int sector;
            bool sight;
        };
        std::optional<Point> previous_hold;
        if (plan.contains("plantDuties") && plan.at("plantDuties").contains(id))
            previous_hold = plan.at("plantDuties").at(id).at("hold").get<Point>();
        const bool can_throw = !a->at("utility").empty();
        std::vector<Choice> choices;
        for (const auto &q : candidates) {
            const bool sees_bomb = device_lines.at(q);
            const auto &visible = lines.at(q);
            for (size_t s = 0; s < sectors.size(); ++s) {
                const auto &gate = sectors[s];
                const auto d = distance(q, gate);
                const bool sees = d > 2 && visible[s];
                double score = 64 * sees + 23 * (covered[s] == 0) + 10 * (int(s) == threat) -
                               .38 * std::abs(d - range) - 6 * (d < 5) -
                               (covered[s] > 0 ? std::min(3, covered[s]) * 6 : 0);
                if (int(s) == device_sector)
                    score += squad.size() == 1 ? 25. : -17.;
                if (id == guard)
                    score += 27 * sees_bomb + (left < 85 ? 12 : 0) * (int(s) == device_sector);
                if (can_throw && d > 18 && d < 55)
                    score += 4;
                double trade = 0, spacing = 0;
                for (const auto &mate : placed) {
                    const double gap = distance(q, mate.hold);
                    spacing = std::max(spacing, std::max(0., 8 - gap) * 2);
                    if (sees && mate.sight && lines.at(mate.hold)[s] && visible[mate.sector]) {
                        trade = std::max(trade, 9. + 12 * cross_angle(q, mate.hold, gate));
                    }
                }
                score += trade - spacing;
                if (previous_hold && *previous_hold == q)
                    score += 4;
                choices.push_back({score, q, static_cast<int>(s), sees});
            }
        }
        auto upper = [&](auto &c) { return c.score - .35 * distance(pos, c.hold) / pace; };
        std::stable_sort(choices.begin(), choices.end(),
                         [&](auto &x, auto &y) { return upper(x) > upper(y); });
        Choice best{-1e9, pos, device_sector, false};
        double best_eta = 0;
        std::map<Point, double> travel;
        for (const auto &choice : choices) {
            if (upper(choice) <= best.score)
                break;
            auto [it, inserted] = travel.try_emplace(choice.hold, 0.);
            if (inserted && choice.hold != pos) {
                auto dest = nav.locate(choice.hold);
                auto path = dest ? nav.path(a->at("navArea"), pos, *dest, choice.hold, {}) : std::nullopt;
                it->second = path ? walk_length(pos, *path) / pace : std::numeric_limits<double>::infinity();
            }
            const double eta = it->second;
            if (eta >= std::max<Tick>(1, left))
                continue;
            const double score = choice.score - .35 * eta;
            if (score > best.score) {
                best = choice;
                best.score = score;
                best_eta = eta;
            }
        }
        const int s = best.sector;
        if (best.sight)
            ++covered[s];
        jobs[id] = {{"hold", best.hold}, {"watch", sectors[s]},   {"sector", s},       {"line", best.sight},
                    {"eta", best_eta},   {"device", id == guard}, {"partner", nullptr}};
        placed.push_back({best.hold, sectors[s], s, best.sight, id});
    }
    for (const auto &p : placed) {
        double best = 0;
        for (const auto &mate : placed) {
            if (mate.id == p.id || !p.sight || !mate.sight || !lines.at(p.hold)[mate.sector] ||
                !lines.at(mate.hold)[p.sector])
                continue;
            const double quality = 1 + cross_angle(p.hold, mate.hold, p.watch);
            if (quality > best) {
                jobs[p.id]["partner"] = mate.id;
                best = quality;
            }
        }
    }
    plan["deviceWatch"] = guard;
    plan["plantKey"] = std::move(key);
    plan["plantDuties"] = std::move(jobs);
}
} // namespace esport
