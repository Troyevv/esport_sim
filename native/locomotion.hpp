#pragma once
#include "round_rules.hpp"
#include "navigation.hpp"

namespace esport {
// The legacy training grid has no overview transform. Its ten-unit tiles
// represent 128 Source units. Physical maps use their exported transform.
constexpr double training_unit = 12.8;
void draw_firearm(Json &actor, const Json &cfg, Tick now);
double movement_budget(Json &actor, const Json &world, const Json &cfg, const Point &goal,
                       double pace, double ability, double unit);
}
