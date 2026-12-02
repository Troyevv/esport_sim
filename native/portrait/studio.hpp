// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <vector>

struct Vec {
  float x = 0, y = 0, z = 0;
  Vec operator+(Vec b) const { return {x + b.x, y + b.y, z + b.z}; }
  Vec operator-(Vec b) const { return {x - b.x, y - b.y, z - b.z}; }
  Vec operator*(float s) const { return {x * s, y * s, z * s}; }
  Vec operator*(Vec b) const { return {x * b.x, y * b.y, z * b.z}; }
};
inline float dot(Vec a, Vec b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec cross(Vec a, Vec b) {
  return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
inline Vec unit(Vec v) {
  float l = std::sqrt(dot(v, v));
  return l > 1e-12f ? v * (1 / l) : Vec{};
}
inline float sat(float x) { return std::clamp(x, 0.f, 1.f); }
inline Vec mix(Vec a, Vec b, float t) { return a * (1 - t) + b * t; }
inline float lin(float x) {
  static const auto table = [] {
    std::array<float, 4097> v{};
    for (size_t i = 0; i < v.size(); ++i) {
      float t = i / 4096.f;
      v[i] = t <= .04045f ? t / 12.92f : std::pow((t + .055f) / 1.055f, 2.4f);
    }
    return v;
  }();
  if (x > 1.f)
    return std::pow((x + .055f) / 1.055f, 2.4f);
  float index = std::max(0.f, x) * 4096;
  int i = std::min(4095, int(index));
  return table[i] + (table[i + 1] - table[i]) * (index - i);
}
inline Vec linear(Vec v) { return {lin(v.x), lin(v.y), lin(v.z)}; }
inline uint32_t hash(uint32_t x) {
  x ^= x >> 16;
  x *= 0x7feb352du;
  x ^= x >> 15;
  x *= 0x846ca68bu;
  return x ^ (x >> 16);
}
inline float random01(uint32_t x) {
  return (hash(x) >> 8) * (1.f / 16777216.f);
}
struct Texture {
  const uint8_t *pixels = nullptr;
  int w = 0, h = 0;
  std::array<float, 4> sample(float u, float v) const {
    float x = std::clamp(u * w - .5f, 0.f, float(w - 1)),
          y = std::clamp(v * h - .5f, 0.f, float(h - 1));
    int a = int(x), b = int(y), c = std::min(a + 1, w - 1),
        d = std::min(b + 1, h - 1);
    std::array<float, 4> result{};
    for (int k = 0; k < 4; ++k) {
      auto p = [&](int i, int j) { return float(pixels[(j * w + i) * 4 + k]); };
      float top = p(a, b) + (p(c, b) - p(a, b)) * (x - a);
      float bottom = p(a, d) + (p(c, d) - p(a, d)) * (x - a);
      result[k] = (top + (bottom - top) * (y - b)) * (1.f / 255.f);
    }
    return result;
  }
};
inline Vec rgb(const std::array<float, 4> &s) { return {s[0], s[1], s[2]}; }

template <size_t N>
Vec ramp(float x, const std::array<float, N> &steps,
         const std::array<Vec, N> &colors) {
  for (size_t i = 1; i < N; ++i)
    if (x <= steps[i])
      return mix(colors[i - 1], colors[i],
                 sat((x - steps[i - 1]) / (steps[i] - steps[i - 1])));
  return colors.back();
}
struct Light {
  Vec pos, color;
  float power, radius;
};
// FLAME axes: x right, y up, z towards camera; the approved disk light rig.
constexpr std::array<Light, 4> lights{
    {{{-.42f, .50f, .52f}, {1, .88f, .74f}, 10.5f, .21f},
     {{.41f, .13f, .44f}, {.69f, .83f, 1}, 3.4f, .305f},
     {{.21f, .36f, -.29f}, {1, .80f, .66f}, 3.6f, .175f},
     {{-.09f, .14f, .42f}, {1, .98f, .95f}, .33f, .0275f}}};

struct DiskSample {
  float x, y, z;
};
inline const auto &hemisphere_samples() {
  static const auto samples = [] {
    std::array<DiskSample, 256> values{};
    for (int i = 0; i < 256; ++i) {
      float t = (i + .5f) / 256.f;
      float angle = 2.39996323f * i;
      values[i] = {std::sqrt(t) * std::cos(angle),
                   std::sqrt(t) * std::sin(angle), std::sqrt(1 - t)};
    }
    return values;
  }();
  return samples;
}
struct LightFrame {
  Vec target, u, v;
};
inline const auto &light_frames() {
  static const auto frames = [] {
    std::array<LightFrame, 4> values{};
    for (size_t i = 0; i < lights.size(); ++i) {
      Vec axis = unit(Vec{0, -.02f, 0} - lights[i].pos);
      Vec u = unit(cross(axis, {0, 1, 0}));
      values[i] = {axis, u * lights[i].radius,
                   cross(axis, u) * lights[i].radius};
    }
    return values;
  }();
  return frames;
}
