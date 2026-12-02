// SPDX-License-Identifier: GPL-3.0-or-later
#include "rays.hpp"
#include "studio.hpp"
#include <atomic>
#include <chrono>
#include <filesystem>
#include <pybind11/numpy.h>
#include <pybind11/stl.h>
#include <pybind11/stl/filesystem.h>
#include <string>
#include <thread>

namespace py = pybind11;
template <class T>
using Array = py::array_t<T, py::array::c_style | py::array::forcecast>;
using Clock = std::chrono::steady_clock;
struct Vertex {
  Vec p, normal;
  float u, v, frontal, planes, scalp, beard, density;
};
struct Surface {
  Vec p, n;
  float u, v, frontal, planes, scalp, beard, density;
  int mat;
};
struct Scene {
  std::vector<Vertex> vertices;
  std::vector<esport::Face> faces;
  std::vector<uint8_t> materials;
  std::array<Texture, 8> tex;
  std::array<Vec, 28> colors;
  float scalp_tint, beard_tint;
  bool has_cards = false;
  std::unique_ptr<esport::TriangleScene> bvh;

  bool trace(Vec origin, Vec dir, float distance, uint32_t seed, Surface &out,
             bool visibility_only = false) const {
    RTCRayHit ray{};
    ray.ray.org_x = origin.x;
    ray.ray.org_y = origin.y;
    ray.ray.org_z = origin.z;
    ray.ray.dir_x = dir.x;
    ray.ray.dir_y = dir.y;
    ray.ray.dir_z = dir.z;
    ray.ray.tnear = .00004f;
    ray.ray.mask = 1;
    if (visibility_only && !has_cards) {
      ray.ray.tfar = distance;
      return bvh->blocked(ray.ray);
    }
    for (int layer = 0; layer < 20; ++layer) {
      ray.ray.tfar = distance;
      bvh->intersect({&ray, 1});
      if (ray.hit.geomID == RTC_INVALID_GEOMETRY_ID)
        return false;
      const auto idx = ray.hit.primID;
      const auto [ia, ib, ic] = faces[idx];
      const auto &a = vertices[ia], &b = vertices[ib], &c = vertices[ic];
      float t = ray.hit.u, s = ray.hit.v, r = 1 - t - s;
      auto at = [&](auto field) {
        return a.*field * r + b.*field * t + c.*field * s;
      };
      int mat = materials[idx];
      if (visibility_only && mat != 18)
        return true;
      float u = at(&Vertex::u), v = at(&Vertex::v);
      if (mat == 18 && tex[3].sample(u, v)[3] * at(&Vertex::density) <
                           random01(seed + idx)) {
        ray.ray.tnear = ray.ray.tfar + .000012f;
        continue;
      }
      if (visibility_only)
        return true;
      Vec normal = unit(at(&Vertex::normal));
      if (dot(normal, dir) > 0)
        normal = normal * (-1);
      out = {origin + dir * ray.ray.tfar,
             normal,
             u,
             v,
             at(&Vertex::frontal),
             at(&Vertex::planes),
             at(&Vertex::scalp),
             at(&Vertex::beard),
             at(&Vertex::density),
             mat};
      return true;
    }
    return false;
  }

  Vec shade(const Surface &hit, Vec view, uint32_t seed,
            uint32_t sequence) const {
    const int mat = hit.mat;
    Vec n = hit.n, base = colors[mat];
    float roughness = .63f;
    bool painted = mat == 0 || mat == 3 || mat == 4 || mat == 8;
    if (mat == 0) {
      base = mix(base, linear(rgb(tex[0].sample(hit.u, hit.v))), hit.frontal);
      base = mix(base, colors[26], hit.scalp * scalp_tint);
      base = mix(base, colors[27],
                 hit.beard * beard_tint * (1 - tex[4].sample(hit.u, hit.v)[0]));
      roughness = tex[5].sample(hit.u, hit.v)[0];
      float dx = 1.f / tex[7].w, dy = 1.f / tex[7].h;
      float relief_x = tex[7].sample(hit.u + dx, hit.v)[0] -
                       tex[7].sample(hit.u - dx, hit.v)[0];
      float relief_y = tex[7].sample(hit.u, hit.v + dy)[0] -
                       tex[7].sample(hit.u, hit.v - dy)[0];
      n = unit(n + Vec{-.24f * relief_x, .24f * relief_y, 0} * hit.frontal);
    } else if (mat == 1 || mat == 2) {
      base = linear(rgb(tex[1].sample(hit.u, hit.v)));
      roughness = .21f;
    } else if (mat == 3) {
      base = linear(rgb(tex[2].sample(hit.u, hit.v)));
      roughness = .77f;
      float dx = 1.f / tex[6].w, dy = 1.f / tex[6].h;
      float x = tex[6].sample(hit.u + dx, hit.v)[0] -
                tex[6].sample(hit.u - dx, hit.v)[0];
      float y = tex[6].sample(hit.u, hit.v + dy)[0] -
                tex[6].sample(hit.u, hit.v - dy)[0];
      n = unit(n + Vec{-2.15f * x, 2.15f * y, 0});
    } else if (mat == 5 || mat == 6) {
      roughness = .44f;
    } else if (mat >= 14 && mat < 18) {
      roughness = .58f;
    } else if (mat > 18) {
      roughness = .74f;
    } else if (mat == 18) {
      auto texel = linear(rgb(tex[3].sample(hit.u, hit.v)));
      float lum = dot(texel, {.2126f, .7152f, .0722f});
      base = ramp(lum, std::array{0.f, .43f, .78f, 1.f},
                  std::array{colors[22], colors[23], colors[24], colors[25]});
      roughness = .72f;
    }
    float incidence = sat((dot(n, {-.56f, .53f, .63f}) + .65f) / 1.65f);
    if (painted) {
      constexpr std::array<float, 8> steps{0,   .34, .37, .51,
                                           .54, .69, .72, .95};
      constexpr std::array<Vec, 8> tones{{{.33, .32, .40},
                                          {.47, .43, .49},
                                          {.58, .49, .49},
                                          {.63, .51, .48},
                                          {.82, .68, .60},
                                          {.84, .74, .68},
                                          {1, .94, .84},
                                          {1, 1, .96}}};
      base = base * mix({1, 1, 1}, ramp(incidence, steps, tones), .36f);
    }
    Vec origin = hit.p + n * .00012f;
    Vec tangent =
        unit(cross(n, std::abs(n.y) < .9f ? Vec{0, 1, 0} : Vec{1, 0, 0}));
    Vec bitangent = cross(n, tangent);
    const auto &disk = hemisphere_samples();
    const auto ao = disk[sequence & 255];
    Vec ambient_dir = tangent * ao.x + bitangent * ao.y + n * ao.z;
    Surface blocker{};
    bool occluded =
        trace(origin, ambient_dir, .065f, seed + 291, blocker, true);
    Vec irradiance = Vec{.53f, .65f, .73f} * (occluded ? .095f : .29f);
    Vec highlight{};
    for (size_t i = 0; i < lights.size(); ++i) {
      const auto &light = lights[i];
      const LightFrame &frame = light_frames()[i];
      const auto point = disk[(sequence * (2 * i + 3) + i * 59) & 255];
      Vec to_light = light.pos + frame.u * point.x + frame.v * point.y - hit.p;
      float d = std::sqrt(dot(to_light, to_light));
      Vec l = to_light * (1 / d);
      float cosine = std::max(0.f, dot(n, l));
      if (cosine <= 0 ||
          trace(origin, l, d, seed + 239 * i + 1000, blocker, true))
        continue;
      float intensity = light.power * std::max(0.f, -dot(frame.target, l)) /
                        (9.8696044f * d * d);
      irradiance = irradiance + light.color * (intensity * cosine);
      Vec half = unit(l + view);
      // GGX dielectric response of the studio's Principled materials. Account
      // for grazing reflection on the hair mass and curved corneal surface.
      float nh = std::max(0.f, dot(n, half));
      float nv = std::max(.001f, dot(n, view));
      float vh = std::max(0.f, dot(view, half));
      float alpha = roughness * roughness;
      float aa = alpha * alpha;
      float q = nh * nh * (aa - 1.f) + 1.f;
      float g = cosine * std::sqrt(nv * nv * (1 - aa) + aa) +
                nv * std::sqrt(cosine * cosine * (1 - aa) + aa);
      float specular = mat == 18 ? .006f : (mat >= 14 ? .009f : .0168f);
      if (mat == 1 || mat == 2)
        specular = .024f;
      float fresnel = specular + (1 - specular) * std::pow(1 - vh, 5.f);
      float spec = aa * fresnel / std::max(1e-7f, 2 * g * q * q);
      highlight = highlight + light.color * (intensity * cosine * spec);
    }
    Vec result = base * irradiance + highlight;
    if (painted) {
      constexpr std::array<float, 9> stops{.02, .36,  .375, .52, .535,
                                           .70, .715, .84,  .851};
      constexpr std::array<Vec, 9> pigment{{{.20, .23, .32},
                                            {.28, .26, .33},
                                            {.49, .36, .38},
                                            {.56, .39, .38},
                                            {.79, .57, .48},
                                            {.85, .63, .51},
                                            {1, .83, .66},
                                            {1, .86, .72},
                                            {1, .98, .91}}};
      if (mat == 0)
        incidence = .61f * incidence + .39f * hit.planes;
      result =
          mix(result, base * ramp(incidence, stops, pigment) * 1.35f, .21f);
    }
    return result;
  }
};

py::tuple render(const std::filesystem::path &library, Array<float> points,
                 Array<int32_t> indices, Array<uint8_t> materials,
                 Array<float> attributes, py::list textures,
                 Array<float> palette, float scalp, float beard, float camera_x,
                 int width, int workers, int spp) {
  auto start = Clock::now();
  if (width < 32 || width > 1024 || workers < 1 || workers > 8 || spp < 1 ||
      spp > 64)
    throw py::value_error("Invalid render budget");
  auto p = points.unchecked<2>();
  auto f = indices.unchecked<2>();
  auto m = materials.unchecked<1>();
  auto a = attributes.unchecked<2>();
  auto col = palette.unchecked<2>();
  if (p.shape(1) != 3 || a.shape(0) != p.shape(0) || a.shape(1) != 7 ||
      f.shape(1) != 3 || f.shape(0) != m.size() || col.shape(0) != 28 ||
      col.shape(1) != 3 || textures.size() != 8)
    throw py::value_error("Invalid scene buffers");
  Scene scene;
  std::vector<Array<uint8_t>> keep;
  for (int i = 0; i < 8; ++i) {
    keep.push_back(Array<uint8_t>::ensure(textures[i]));
    auto &tex = keep.back();
    if (!tex || tex.ndim() != 3 || tex.shape(2) != 4 || tex.shape(0) < 1 ||
        tex.shape(1) < 1)
      throw py::value_error("Expected RGBA texture");
    scene.tex[i] = {tex.data(), int(tex.shape(1)), int(tex.shape(0))};
  }
  int height = width * 5 / 4;
  Array<float> out({height, width, 4});
  Array<uint16_t> uv({height, width, 3});
  auto *rgba = out.mutable_data();
  auto *coords = uv.mutable_data();
  double build_ms = 0, render_ms = 0;
  {
    py::gil_scoped_release release;
    scene.scalp_tint = scalp;
    scene.beard_tint = beard;
    for (int i = 0; i < 28; ++i)
      scene.colors[i] =
          linear(Vec{col(i, 0), col(i, 1), col(i, 2)} * (1.f / 255.f));
    std::vector<esport::Vertex> xyz;
    for (py::ssize_t i = 0; i < p.shape(0); ++i) {
      Vec v{p(i, 0), p(i, 1), p(i, 2)};
      xyz.push_back({v.x, v.y, v.z});
      scene.vertices.push_back({v,
                                {},
                                a(i, 0),
                                a(i, 1),
                                a(i, 2),
                                a(i, 3),
                                a(i, 4),
                                a(i, 5),
                                a(i, 6)});
    }
    for (py::ssize_t i = 0; i < f.shape(0); ++i) {
      esport::Face face{f(i, 0), f(i, 1), f(i, 2)};
      for (auto id : face)
        if (id < 0 || size_t(id) >= xyz.size())
          throw std::invalid_argument("Invalid vertex");
      if (m(i) >= 22)
        throw std::invalid_argument("Invalid material");
      auto &v = scene.vertices;
      Vec n =
          unit(cross(v[face[1]].p - v[face[0]].p, v[face[2]].p - v[face[0]].p));
      for (int j = 0; j < 3; ++j) {
        Vec d = unit(v[face[(j + 1) % 3]].p - v[face[j]].p),
            e = unit(v[face[(j + 2) % 3]].p - v[face[j]].p);
        v[face[j]].normal =
            v[face[j]].normal + n * std::acos(std::clamp(dot(d, e), -1.f, 1.f));
      }
      scene.faces.push_back(face);
      scene.materials.push_back(m(i));
      scene.has_cards |= m(i) == 18;
    }
    for (auto &v : scene.vertices)
      v.normal = unit(v.normal);
    scene.bvh = std::make_unique<esport::TriangleScene>(
        library, std::move(xyz), scene.faces,
        std::vector<uint8_t>(scene.faces.size(), 1), false);
    auto built = Clock::now();
    build_ms = std::chrono::duration<double>(built - start).count();
    Vec camera{camera_x, -.016f, .95f},
        dir = unit(Vec{0, -.048f, -.034f} - camera);
    Vec right = unit(cross(dir, {0, 1, 0})), up = cross(right, dir);
    float scale = .448f / height;
    std::atomic<int> row = 0;
    auto work = [&]() {
      for (int y; (y = row.fetch_add(1)) < height;)
        for (int x = 0; x < width; ++x) {
          int pixel = y * width + x;
          Vec sum{}, uvsum{};
          int hits = 0, count = 0;
          float mean = 0, scatter = 0;
          int first_material = -2;
          bool boundary = false;
          const float sx = random01(hash(pixel)),
                      sy = random01(hash(pixel + 2941));
          for (int s = 0; s < spp; ++s) {
            uint32_t seed =
                hash(uint32_t(pixel) * 2654435761u + uint32_t(s) * 1013904223u);
            // Both coordinates cover the pixel even if convergence is reached
            // early.
            float jx = std::fmod(sx + .754877666f * s, 1.f);
            float jy = std::fmod(sy + .569840296f * s, 1.f);
            Vec origin = camera + right * ((x + jx - width * .5f) * scale) +
                         up * ((height * .5f - y - jy) * scale);
            Surface h{};
            bool visible = scene.trace(origin, dir, 2, seed + 781, h);
            int material = visible ? h.mat : -1;
            if (s == 0)
              first_material = material;
            boundary |= material != first_material;
            float lum = 0;
            if (visible) {
              ++hits;
              Vec radiance =
                  scene.shade(h, dir * (-1), seed, hash(pixel) + s * 97u);
              sum = sum + radiance;
              lum = dot(radiance, {.2126f, .7152f, .0722f});
              if (h.mat == 3 || h.mat == 4 || h.mat == 7 || h.mat == 8)
                uvsum = uvsum + Vec{h.u, 1 - h.v, 1};
            }
            ++count;
            float delta = lum - mean;
            mean += delta / count;
            scatter += delta * (lum - mean);
            // Continue to full coverage for subpixel features, transparent
            // cards and mixed materials. Flat, consistently lit fabric needs
            // fewer rays.
            float tolerance = .0012f + .040f * mean;
            bool fine_detail = material == 1 || material == 2 || material >= 9;
            if ((count % 4) == 0 && (!fine_detail || count >= 8) && !boundary &&
                material != 18 &&
                scatter < count * (count - 1) * tolerance * tolerance)
              break;
          }
          Vec c = sum * (hits ? 1.f / hits : 0.f);
          rgba[pixel * 4] = c.x;
          rgba[pixel * 4 + 1] = c.y;
          rgba[pixel * 4 + 2] = c.z;
          rgba[pixel * 4 + 3] = float(hits) / count;
          float uvvals[] = {uvsum.x, uvsum.y, uvsum.z};
          for (int k = 0; k < 3; ++k)
            coords[pixel * 3 + k] =
                uint16_t(std::round(65535 * sat(uvvals[k] / count)));
        }
    };
    std::vector<std::jthread> pool;
    for (int i = 1; i < workers; ++i)
      pool.emplace_back(work);
    work();
    pool.clear();
    render_ms = std::chrono::duration<double>(Clock::now() - built).count();
  }
  return py::make_tuple(out, uv, build_ms, render_ms);
}
void bind_shape(py::module_ &);
void bind_collar(py::module_ &);
PYBIND11_MODULE(_portrait_native, module) {
  bind_shape(module);
  bind_collar(module);
  module.def("render", &render);
}
