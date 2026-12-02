#include "locomotion.hpp"
#include <algorithm>
#include <cmath>
#include <string_view>

namespace esport {
namespace {
Point position(const Json &a) { return {a.at("x"), a.at("y"), a.value("z", 0.)}; }
int deploy(const Json &spec) { return static_cast<int>(std::ceil(10 * spec.at("deploySeconds").get<double>())); }
}
void draw_firearm(Json &a, const Json &cfg, Tick now) {
    auto &m = a.at("motion");
    if (!m.at("knife").get<bool>()) return;
    m["knife"] = false;
    const auto &gun = cfg.at("mobility").at(a.at("weapon").get<std::string>());
    a["ready"] = std::max(a.at("ready").get<Tick>(), now + deploy(gun));
}

double movement_budget(Json &a, const Json &w, const Json &cfg, const Point &goal,
                       double pace, double ability, double unit) {
    if (!a.contains("motion")) return pace * ability;
    const Tick now = w.at("tick");
    auto &motion = a.at("motion");
    const auto pos = position(a);
    const auto &guns = cfg.at("mobility");
    const std::string weapon = a.at("weapon");
    const auto &gun = guns.at(weapon);
    const double run = gun.at("run"), knife = guns.at("Knife").at("run");
    const double remaining = distance(pos, goal) * unit;
    bool threatened = !a.at("visible").empty();
    bool fresh = false;
    for (const auto &r : a.at("knowledge")) {
        const Tick age = now - r.at("tick").get<Tick>();
        if (age < 0 || age > 50 || r.value("disputed", false)) continue;
        // Expand the last observation by the distance an opponent could run.
        double reach = 600. + age * knife / 10.;
        if (distance(pos, position(r)) * unit <= reach) threatened = true;
        if (distance(goal, position(r)) * unit <= reach) fresh = true;
    }
    const bool urgent = w.at("deadline").get<Tick>() - now <=
                        remaining * 10 / run + cfg.at("rules").at("plant").get<int>();
    auto mode = "run";
    if (!urgent && pace < 1.65)
        mode = threatened && remaining < 200 ? "crouch" : "walk";
    const bool running = std::string_view(mode) == "run";
    bool screened = false;
    // A teammate ahead screens transit towards this goal. Use only allies.
    if (running && !threatened && !fresh) {
        for (const auto &mate : w.at("agents")) {
            if (mate.at("team") != a.at("team") || mate.at("hp") == 0 || mate.at("id") == a.at("id")) continue;
            const auto q = position(mate);
            if (distance(pos, q) * unit <= 850 && distance(q, goal) * unit + 64 < remaining) {
                screened = true;
                break;
            }
        }
    }
    const double redraw = deploy(gun) * run / 10.;
    // Switching has to pay for both draws. Once drawn, only the remaining
    // firearm deploy distance matters, so approaching the goal cannot oscillate.
    bool transit = screened && remaining > redraw && a.at("reloadAt") == 0 &&
                   (motion.at("knife") == true || (a.at("ready") <= now &&
                    remaining * 10 * (1. / run - 1. / knife) > deploy(gun) + deploy(guns.at("Knife"))));
    if (!transit) draw_firearm(a, cfg, now);
    else if (motion.at("knife") == false) {
        motion["knife"] = true;
        a["ready"] = now + deploy(guns.at("Knife"));
    }
    motion["mode"] = mode;
    const bool scoped = !running && threatened && weapon == "AWP" && !transit;
    motion["scoped"] = scoped;
    const double limit = transit ? knife : gun.at(scoped ? "alternate" : "run").get<double>();
    const double fraction = running ? 1. : std::string_view(mode) == "crouch" ? .34 : .52;
    return limit * fraction * std::clamp(ability, .1, 1.) / (10 * unit);
}
}
