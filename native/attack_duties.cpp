#include "attack_duties.hpp"
#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <limits>

namespace esport {
const Json *attack_job(const Json &plan, const Json &actor) {
    auto jobs = plan.find("attackDuties");
    if (jobs == plan.end())
        return nullptr;
    auto it = jobs->find(actor.at("id").get_ref<const std::string &>());
    return it == jobs->end() ? nullptr : &*it;
}

void assign_attack_duties(const Json &w, const Json &cfg, const OpeningMap &arena, Json &plan,
                          const Squad &squad, const Reports &reports) {
    const auto now = w.at("tick").get<Tick>();
    const Point target = arena.site_point(plan.at("site"));
    const Json *contact = nullptr;
    for (auto r : reports) {
        const auto age = now - r->at("tick").get<Tick>();
        if (age < 0 || age > 30 || r->value("disputed", false) ||
            (r->at("source") != "Зрение" && r->at("source") != "Радио"))
            continue;
        if (!contact || r->at("tick") > contact->at("tick"))
            contact = r;
    }
    const bool hurry = w.at("deadline").get<Tick>() - now < 150 || plan.at("style") == "Быстро";
    const bool eco = plan.at("buy") == "Эко" || plan.at("buy") == "Частичная";
    enum Duty { Entry, Second, Support, Awper, Lurker, Flex };
    constexpr std::array roles{"entry", "second", "support", "awper", "lurker", "flex"};
    // Evaluate complete assignments so choosing the lead does not consume the only
    // suitable trade partner or scope. The roster has at most five living slots.
    std::array<std::array<double, 6>, 5> scores{};
    bool lost_entry = plan.contains("attackDuties") && std::ranges::none_of(squad, [&](auto p) {
                          auto old = attack_job(plan, *p);
                          return old && old->at("role") == "entry";
                      });
    for (size_t i = 0; i < squad.size(); ++i) {
        const auto &a = *squad[i];
        const auto pos = actor_point(a);
        const auto &skills = player_profile(w, a).at("skills");
        const auto &weapon = a.at("weapon");
        bool scope = weapon == "AWP" || weapon == "SSG 08";
        bool pistol = std::find(cfg.at("sidearms").begin(), cfg.at("sidearms").end(), weapon) !=
                      cfg.at("sidearms").end();
        const double range = distance(pos, contact ? actor_point(*contact) : target);
        const bool carrier = a.at("id") == w.at("bomb").at("carrier");
        const bool main_lane =
            plan.at("orders").at("slots").at(a.at("slot").get<int>()).at("lane") == plan.at("lane");
        auto &s = scores[i];
        s[Entry] = 220 + skills.at("aggression").get<int>() * .09 + 8 * main_lane - 35 * scope -
                   18 * carrier + .07 * a.at("hp").get<int>() +
                   (eco ? .10 * a.at("armor").get<int>() : -6 * pistol);
        s[Second] = 170 + skills.at("timing").get<int>() * .1 + 8 * main_lane - 16 * scope;
        s[Support] =
            14 + std::min<size_t>(a.at("utility").size(), 3) * 9 + 6 * carrier + 5 * (contact != nullptr);
        s[Awper] = scope ? 68 + std::min(16., range * .15) : -100;
        s[Lurker] = 22 + 15 * !main_lane + 12 * (plan.at("style") == "Контроль карты") - 32 * hurry -
                    24 * (squad.size() < 4) - 25 * carrier + skills.at("lurking").get<int>() * .07;
        s[Flex] = 20 + 10 * hurry + 6 * (squad.size() < 4);
        const auto old = attack_job(plan, a);
        const auto specialty = a.value("sideRole", std::string{});
        for (size_t r = 0; r < roles.size(); ++r) {
            if (specialty == roles[r])
                s[r] += 27;
            if (old && old->at("role") == roles[r])
                s[r] += 5;
        }
        if (lost_entry && old && old->at("role") == "second")
            s[Entry] += 90;
    }
    // Two partial assignments using the same duties leave the same choices
    // for the remaining players. Retain the best prefix and deterministic slot order.
    struct Assignment {
        double score = -std::numeric_limits<double>::infinity();
        std::array<int, 5> roles{};
    };
    std::array<Assignment, 64> states{};
    states[0].score = 0;
    for (size_t i = 0; i < squad.size(); ++i) {
        for (unsigned mask = 0; mask < states.size(); ++mask) {
            if (static_cast<size_t>(std::popcount(mask)) != i)
                continue;
            for (size_t role = 0; role < roles.size(); ++role) {
                unsigned bit = 1u << role;
                if (mask & bit)
                    continue;
                Assignment next = states[mask];
                next.roles[i] = static_cast<int>(role);
                next.score += scores[i][role];
                auto &saved = states[mask | bit];
                if (next.score > saved.score || (next.score == saved.score && next.roles < saved.roles))
                    saved = next;
            }
            states[mask].score = -std::numeric_limits<double>::infinity();
        }
    }
    const auto &best = std::max_element(states.begin(), states.end(), [&](const auto &l, const auto &r) {
                           return l.score != r.score ? l.score < r.score : l.roles > r.roles;
                       })->roles;
    Json entry = nullptr, second = nullptr;
    for (size_t i = 0; i < squad.size(); ++i) {
        if (best[i] == Entry)
            entry = squad[i]->at("id");
        if (best[i] == Second)
            second = squad[i]->at("id");
    }
    Json duties = Json::object();
    for (size_t i = 0; i < squad.size(); ++i) {
        const auto &a = *squad[i];
        duties[a.at("id").get<std::string>()] = {{"role", roles[best[i]]},
                                                 {"partner", best[i] == Entry ? second : entry}};
    }
    plan["attackDuties"] = std::move(duties);
}
} // namespace esport
