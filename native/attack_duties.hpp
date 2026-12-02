#pragma once
#include "team_ai.hpp"

namespace esport {
// Only the captain's delivered reports and living teammates enter these decisions.
void assign_attack_duties(const Json &w, const Json &cfg, const OpeningMap &arena, Json &plan,
                          const Squad &squad, const Reports &reports);
void assign_postplant(const Json &w, const Json &cfg, const OpeningMap &arena, Json &plan, const Squad &squad,
                      const Reports &reports);
const Json *attack_job(const Json &plan, const Json &actor);
} // namespace esport
