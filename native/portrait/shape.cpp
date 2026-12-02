// Evaluate the compact FLAME directions and anatomical soft-tissue fields in
// metres.
#include <algorithm>
#include <array>
#include <cmath>
#include <pybind11/numpy.h>

namespace py = pybind11;
using Array = py::array_t<float, py::array::c_style | py::array::forcecast>;

Array blend(Array neutral, Array directions, Array weights) {
  auto p = neutral.unchecked<2>();
  auto basis = directions.unchecked<3>();
  auto coeff = weights.unchecked<1>();
  if (p.shape(1) != 3 || basis.shape(0) != p.shape(0) || basis.shape(1) != 3 ||
      basis.shape(2) != coeff.size())
    throw py::value_error("Incompatible FLAME arrays");
  Array result({p.shape(0), py::ssize_t(3)});
  auto dst = result.mutable_unchecked<2>();
  py::gil_scoped_release release;
  for (py::ssize_t i = 0; i < p.shape(0); ++i)
    for (int c = 0; c < 3; ++c) {
      float sum = 0;
      for (py::ssize_t j = 0; j < coeff.size(); ++j)
        sum += basis(i, c, j) * coeff(j);
      dst(i, c) = p(i, c) + sum;
    }
  return result;
}

Array shape(Array neutral, Array directions, Array beta, float age,
            float age_factor) {
  auto result = blend(neutral, directions, beta);
  auto rest = neutral.unchecked<2>();
  auto v = result.mutable_unchecked<2>();
  constexpr std::array<std::array<float, 6>, 10> zones{
      {{.044, -.012, .024, .026, -.0058, -.0020},
       {.050, -.051, .019, .019, -.0050, .0028},
       {.032, .012, .017, .006, -.0018, .0014},
       {.016, -.043, .013, .011, .0006, -.0016},
       {.001, -.012, .011, .012, -.0018, .0009},
       {.050, -.002, .025, .014, -.0026, -.0032},
       {.033, .009, .014, .006, -.0012, -.0019},
       {.055, -.052, .016, .018, -.0038, .0018},
       {.012, -.048, .013, .008, .00075, -.0016},
       {.053, .052, .018, .021, -.0005, -.0018}}};
  py::gil_scoped_release release;
  float senior = std::clamp((age - 34) / 40, 0.f, 1.35f);
  if (senior > 0)
    for (int i = 0; i < std::min<py::ssize_t>(3931, v.shape(0)); ++i) {
      float front = std::clamp((rest(i, 2) + .005f) / .035f, 0.f, 1.f);
      for (size_t j = 0; j < zones.size(); ++j) {
        auto [cx, cy, sx, sy, dy, dz] = zones[j];
        float dx = (std::abs(rest(i, 0)) - cx) / sx, y = (rest(i, 1) - cy) / sy;
        float influence = front * std::exp(-dx * dx - y * y) * senior *
                          (j < 5 ? 1.f : age_factor);
        v(i, 1) += dy * influence;
        v(i, 2) += dz * influence;
      }
    }
  return result;
}

void bind_shape(py::module_ &module) {
  module.def("shape", &shape);
  module.def("blend", &blend);
}
