#pragma once
#include "tactic_execution.hpp"
#include "team_ai.hpp"

namespace esport {
Json rescue_c4(Json &w, const PhysicalNavigation &nav, const Squad &allies);

class AgentTurn {
  public:
    AgentTurn(Json &w, Json &actor, const Squad &squad, const Json &cfg, const OpeningMap &map,
              const Combat &combat, const Json &recovery);
    Json *requested_goal = nullptr; // Optional manual-review output.
    void prepare();
    void finish(const Json &intent);
    Json priority_intent();
    Json contact_decision();
    Json personal_decision();
    bool ally_covers(const Json &mate, const Json &report) const;
    bool sees_teammate(const Json &mate) const;
    const Json *observed_aim(const Json &mate) const;
    Json opening_decision();
    const Json *recent_call(const Json &sender, const std::string &channel, int lifetime) const;
    Json group_members(const Point &origin) const;
    void signal_group(const std::string &channel, const std::string &state, const Point &point, const Json &order, const Json &detail = Json::object());
    Json nominate_group(const Point &origin, const Point &aim, Tick until) const;
    bool cover_from_place(const Json &actor, const Point &origin, const Point &aim) const;
    bool protects_sector(const Json &actor) const;
    Tick offer_deadline(bool urgent) const;
    Json execute_group_task(const Json &offer);
    void finish_group_tasks();
    Json coordinated_peek(const Point &goal, const Json &step, bool arrived, const Json &partner = nullptr);
    bool group_lane(const Point &point, Tick ready_at = -1) const;
    Json group_assist(const Json &request);
    Json stage_pair(const Point &goal, bool arrived);
    Point anticipated(const Json &report) const;
    Json &attention(Point &focus);
    Json plant_intercept(Point &goal, Point &watch, Json &cue);
    std::optional<Point> flank(Json &order, const Json &home);
    Point search_site(const std::string &site);
    Json postplant(std::string &site, const Json &order, const Json *latest, Point &goal, Point &watch);
    bool flash_reserved(const Point &point) const;
    bool flash_risk(const Json &mate, const Point &burst, int flight) const;
    Json prepare_flash(Json intent);
    Json utility_response();
    Json assist_contact(const Squad &allies, const Json &report);
    Json retake_utility(const std::string &site);
    Json spatial_intent();
    Json crossing(const Json &order, std::string site);
    Json hold_sector();
    bool wait_for_split(const Json &order, Tick remaining);
    Json prepare_plant(const std::string &site);
    bool smokes_plant(const std::string &site, const Point &p) const;
    Json select_contact() const;
    void service_weapon();
    Json seek_cover(const Json &contact, bool requested = false);
    Json grid_cover(const Json &contact);
    Json saved_exit();
    Json duel(const Json &contact);
    Json last_burst();
    bool screen_safe(const Point &point) const;

    bool grid_move(const Json &goal, double pace, bool detour);
    bool move(const Point &point, double pace);
    Json movement(const Point &goal, double pace);
    bool clear(const Json &l, const Json &r) const;
    double gap(const Json &other) const { return distance(actor_point(a), actor_point(other)); }
    const std::string side;
    const Tick now;
    const int slot;
    Json &w;
    Json &a;
    const Squad &squad;
    const bool individual;
    const Json &cfg;
    const OpeningMap &arena;
    const GridMap *grid;
    Json grid_intent();
    Json grid_exit();
    Json grid_fire;
    const Combat &combat;
    const Json &recovery;
    const Json &player;
    const Json &skills;
    Json &plan;
    Json action, device;
    std::vector<Hazard> fire;
    bool opening_sight{};

  private:
    std::string previous;
    int step_index{};
    Point prior_position;
    void pickup();
    void duty_feedback();
    void peer_feedback(const std::string &kind);
    const Json *peer_request(int &benefit) const;
    void check_incoming(const std::string &intent);
};
} // namespace esport
