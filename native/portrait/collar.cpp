// Intersect each fitted collar spoke with the morphed neck surface.
#include <algorithm>
#include <array>
#include <cmath>
#include <pybind11/numpy.h>
#include <vector>

namespace py = pybind11;
template <class T>
using Array = py::array_t<T, py::array::c_style | py::array::forcecast>;

Array<double> collar_ring(Array<float> vertices, Array<int> triangles,
                          Array<double> levels, Array<double> sine,
                          Array<double> cosine) {
  auto v = vertices.unchecked<2>();
  auto f = triangles.unchecked<2>();
  auto y = levels.unchecked<1>();
  auto sn = sine.unchecked<1>();
  auto cs = cosine.unchecked<1>();
  if (v.shape(1) != 3 || f.shape(1) != 3 || sn.size() != y.size() ||
      cs.size() != y.size())
    throw py::value_error("Invalid collar mesh");
  Array<double> result({y.size(), py::ssize_t(3)});
  auto out = result.mutable_unchecked<2>();
  py::gil_scoped_release release;
  std::vector<double> radii(y.size());
  for (py::ssize_t i = 0; i < f.shape(0); ++i) {
    std::array<int, 3> face{f(i, 0), f(i, 1), f(i, 2)};
    for (int j : face)
      if (j < 0 || j >= v.shape(0))
        throw std::invalid_argument("Invalid neck triangle");
    if (face[0] >= 3931)
      continue;
    const auto [lo, hi] =
        std::minmax({v(face[0], 1), v(face[1], 1), v(face[2], 1)});
    for (py::ssize_t k = 0; k < y.size(); ++k) {
      if (y(k) < lo || y(k) >= hi)
        continue;
      std::array<double, 2> x{}, z{};
      int n = 0;
      for (int j = 0; j < 3; ++j) {
        int a = face[j], b = face[(j + 1) % 3];
        if ((v(a, 1) > y(k)) == (v(b, 1) > y(k)))
          continue;
        double t = (y(k) - v(a, 1)) / (v(b, 1) - v(a, 1));
        x[n] = v(a, 0) + (v(b, 0) - v(a, 0)) * t;
        z[n] = v(a, 2) + (v(b, 2) - v(a, 2)) * t + .059;
        ++n;
      }
      if (n != 2)
        continue;
      double q = x[0] * cs(k) - z[0] * sn(k), r = x[1] * cs(k) - z[1] * sn(k);
      if (q * r > 0 || std::abs(q - r) < 1e-9)
        continue;
      double t = q / (q - r);
      double hit = (x[0] + (x[1] - x[0]) * t) * sn(k) +
                   (z[0] + (z[1] - z[0]) * t) * cs(k);
      radii[k] = std::max(radii[k], hit);
    }
  }
  for (py::ssize_t k = 0; k < y.size(); ++k) {
    double r = (radii[k] > 0 ? radii[k] : .063) + .0018;
    out(k, 0) = sn(k) * r;
    out(k, 1) = y(k);
    out(k, 2) = -.059 + cs(k) * r;
  }
  return result;
}
void bind_collar(py::module_ &m) { m.def("collar_ring", &collar_ring); }
