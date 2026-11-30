// Stage 11 Task 1 & 2: Standalone RK4 Lorentz Integrator, Green's Tent-Kernel
// Integral, and Exact Chernov-Taubin CircleFit Reference on FaserFieldTable_v2.root.
//
// [ANALYTICAL REFERENCE] / [CONTROLLED LADDER DIAGNOSTIC]
// Independent of ACTS/Calypso tracking; reads FaserFieldTable_v2.root directly.
//
// Build:
//   g++ -O3 -std=c++17 -fopenmp analysis/rk4_field_reference.cpp \
//       $(root-config --cflags --libs) -o <build_dir>/rk4_field_reference

#include <TFile.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <numeric>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

namespace {

// Exact physical & FASERNU-04 geometry constants (physical FASER frame F: x_F, y_F, z_F in mm)
constexpr double kCodataGeVPerTm = 0.299792458;       // Exact CODATA e*c [GeV / (T * m)]
constexpr double kCalypsoSeedConst = 0.3;             // CircleFitTrackSeedHelpers.h:28
constexpr double kNominalBFieldT = 0.55;              // Official TDR uniform dipole approximation
constexpr double kExperimentalBFieldT = 0.473662;     // Historical 110051 f00 closure value

// FASERNU-04 exact station centers (from geomDB_sqlite / SCT_DetectorManager) [mm]
constexpr double kZ_IFT = -1860.15;
constexpr double kZ_S1 = 47.40;
constexpr double kZ_S2 = 1237.40;
constexpr double kZ_S3 = 2427.40;
constexpr double kArmLen = kZ_S2 - kZ_S1;  // 1190.0 mm

// FASERNU-04 Dipole-03 longitudinal bounds [mm]
constexpr double kDipUpMin = -1565.30;
constexpr double kDipUpMax = -65.30;
constexpr double kDipMidMin = 137.40;
constexpr double kDipMidMax = 1137.40;
constexpr double kDipDnMin = 1337.40;
constexpr double kDipDnMax = 2337.40;

constexpr double kFakeOffsetMm = 30.0;  // CircleFitTrackSeedTool.cxx:565-566

struct Vec3 {
  double x{0.0}, y{0.0}, z{0.0};
  Vec3 operator+(const Vec3& o) const { return {x + o.x, y + o.y, z + o.z}; }
  Vec3 operator-(const Vec3& o) const { return {x - o.x, y - o.y, z - o.z}; }
  Vec3 operator*(double s) const { return {x * s, y * s, z * s}; }
  double norm() const { return std::sqrt(x * x + y * y + z * z); }
  Vec3 unit() const {
    const double n = norm();
    return n > 0.0 ? Vec3{x / n, y / n, z / n} : Vec3{0.0, 0.0, 1.0};
  }
};

inline Vec3 cross(const Vec3& a, const Vec3& b) {
  return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}

// ============================================================================
// Exact Chernov-Taubin CircleFit (verbatim from CircleFit.cxx:57-167)
// Input points are (z_F, y_F) in mm -> circle center (cx=z_c, cy=y_c), radius r
// ============================================================================
struct TaubinCircle {
  double cx{0.0};
  double cy{0.0};
  double r{0.0};
  double s{0.0};
  int iter{0};
};

TaubinCircle taubinCircleFit(const std::vector<Vec3>& pts) {
  const int n = static_cast<int>(pts.size());
  double meanX = 0.0, meanY = 0.0;
  for (int i = 0; i < n; ++i) {
    meanX += pts[i].z;
    meanY += pts[i].y;
  }
  meanX /= n;
  meanY /= n;

  double Mxx = 0.0, Myy = 0.0, Mxy = 0.0, Mxz = 0.0, Myz = 0.0, Mzz = 0.0;
  for (int i = 0; i < n; ++i) {
    const double Xi = pts[i].z - meanX;
    const double Yi = pts[i].y - meanY;
    const double Zi = Xi * Xi + Yi * Yi;
    Mxy += Xi * Yi;
    Mxx += Xi * Xi;
    Myy += Yi * Yi;
    Mxz += Xi * Zi;
    Myz += Yi * Zi;
    Mzz += Zi * Zi;
  }
  Mxx /= n;
  Myy /= n;
  Mxy /= n;
  Mxz /= n;
  Myz /= n;
  Mzz /= n;

  const double Mz = Mxx + Myy;
  const double Cov_xy = Mxx * Myy - Mxy * Mxy;
  const double Var_z = Mzz - Mz * Mz;
  const double A3 = 4.0 * Mz;
  const double A2 = -3.0 * Mz * Mz - Mzz;
  const double A1 = Var_z * Mz + 4.0 * Cov_xy * Mz - Mxz * Mxz - Myz * Myz;
  const double A0 =
      Mxz * (Mxz * Myy - Myz * Mxy) + Myz * (Myz * Mxx - Mxz * Mxy) - Var_z * Cov_xy;
  const double A22 = A2 + A2;
  const double A33 = A3 + A3 + A3;

  double x = 0.0, y = A0;
  int iter = 0;
  for (; iter < 999; ++iter) {
    const double Dy = A1 + x * (A22 + A33 * x);
    const double xnew = x - y / Dy;
    if ((xnew == x) || (!std::isfinite(xnew))) break;
    const double ynew = A0 + xnew * (A1 + xnew * (A2 + xnew * A3));
    if (std::abs(ynew) >= std::abs(y)) break;
    x = xnew;
    y = ynew;
  }

  const double DET = x * x - x * Mz + Cov_xy;
  const double Xcenter = (Mxz * (Myy - x) - Myz * Mxy) / DET / 2.0;
  const double Ycenter = (Myz * (Mxx - x) - Mxz * Mxy) / DET / 2.0;

  TaubinCircle c;
  c.cx = Xcenter + meanX;
  c.cy = Ycenter + meanY;
  c.r = std::sqrt(Xcenter * Xcenter + Ycenter * Ycenter + Mz);
  double sum = 0.0;
  for (int i = 0; i < n; ++i) {
    const double dx = pts[i].z - c.cx;
    const double dy = pts[i].y - c.cy;
    const double d = std::sqrt(dx * dx + dy * dy) - c.r;
    sum += d * d;
  }
  c.s = std::sqrt(sum / n);
  c.iter = iter;
  return c;
}

inline double bLocalFromRadius(double pGeV, double rMm) {
  return pGeV / (kCalypsoSeedConst * 1e-3 * rMm);
}

// ============================================================================
// 3D Field Map Loader & Trilinear Interpolator (matches FaserFieldMap.cxx)
// ============================================================================
class FaserFieldTable {
 public:
  double xmin{0}, xmax{0}, ymin{0}, ymax{0}, zmin{0}, zmax{0};
  double dx{5.0}, dy{5.0}, dz{5.0};
  double bscaleTesla{1e-4};  // bscale [kT] * 1000 -> [T]
  int nx{0}, ny{0}, nz{0};
  std::vector<double> meshx, meshy, meshz;
  std::vector<short> fx, fy, fz;

  void load(const std::string& path) {
    TFile f(path.c_str(), "READ");
    if (f.IsZombie()) {
      throw std::runtime_error("Cannot open field map: " + path);
    }
    TTree* t = dynamic_cast<TTree*>(f.Get("BFieldMap"));
    if (!t || t->GetEntries() < 1) {
      throw std::runtime_error("Invalid BFieldMap tree in: " + path);
    }
    int id = 0, nfield = 0;
    double bscale = 0.0;
    t->SetBranchAddress("id", &id);
    t->SetBranchAddress("xmin", &xmin);
    t->SetBranchAddress("xmax", &xmax);
    t->SetBranchAddress("ymin", &ymin);
    t->SetBranchAddress("ymax", &ymax);
    t->SetBranchAddress("zmin", &zmin);
    t->SetBranchAddress("zmax", &zmax);
    t->SetBranchAddress("bscale", &bscale);
    t->SetBranchAddress("nmeshx", &nx);
    t->SetBranchAddress("nmeshy", &ny);
    t->SetBranchAddress("nmeshz", &nz);
    t->SetBranchAddress("nfield", &nfield);
    // First pass to read dimensions
    t->SetBranchStatus("*", 0);
    for (const char* b : {"id", "xmin", "xmax", "ymin", "ymax", "zmin", "zmax",
                          "bscale", "nmeshx", "nmeshy", "nmeshz", "nfield"}) {
      t->SetBranchStatus(b, 1);
    }
    t->GetEntry(0);

    meshx.resize(nx);
    meshy.resize(ny);
    meshz.resize(nz);
    fx.resize(nfield);
    fy.resize(nfield);
    fz.resize(nfield);

    t->SetBranchStatus("*", 1);
    t->SetBranchAddress("meshx", meshx.data());
    t->SetBranchAddress("meshy", meshy.data());
    t->SetBranchAddress("meshz", meshz.data());
    t->SetBranchAddress("fieldx", fx.data());
    t->SetBranchAddress("fieldy", fy.data());
    t->SetBranchAddress("fieldz", fz.data());
    t->GetEntry(0);

    if (nfield != nx * ny * nz) {
      throw std::runtime_error("BFieldMap nfield != nx*ny*nz");
    }
    bscaleTesla = bscale * 1000.0;  // kT -> T
    dx = (xmax - xmin) / (nx - 1);
    dy = (ymax - ymin) / (ny - 1);
    dz = (zmax - zmin) / (nz - 1);
  }

  // Exact trilinear interpolation in physical FASER mm -> B in Tesla
  // Layout from FaserFieldMap.cxx:158: z changes most rapidly, then y, then x.
  inline Vec3 getField(const Vec3& p) const {
    if (p.x < xmin || p.x >= xmax || p.y < ymin || p.y >= ymax || p.z < zmin || p.z >= zmax) {
      // Allow exact upper boundary points cleanly
      if (p.x < xmin || p.x > xmax || p.y < ymin || p.y > ymax || p.z < zmin || p.z > zmax) {
        return {0.0, 0.0, 0.0};
      }
    }
    const double ux = (p.x - xmin) / dx;
    const double uy = (p.y - ymin) / dy;
    const double uz = (p.z - zmin) / dz;

    int ix = static_cast<int>(std::floor(ux));
    int iy = static_cast<int>(std::floor(uy));
    int iz = static_cast<int>(std::floor(uz));
    if (ix >= nx - 1) ix = nx - 2;
    if (iy >= ny - 1) iy = ny - 2;
    if (iz >= nz - 1) iz = nz - 2;
    if (ix < 0) ix = 0;
    if (iy < 0) iy = 0;
    if (iz < 0) iz = 0;

    const double tx = ux - ix;
    const double ty = uy - iy;
    const double tz = uz - iz;
    const double wx0 = 1.0 - tx, wx1 = tx;
    const double wy0 = 1.0 - ty, wy1 = ty;
    const double wz0 = 1.0 - tz, wz1 = tz;

    const std::size_t strideY = static_cast<std::size_t>(nz);
    const std::size_t strideX = static_cast<std::size_t>(ny) * strideY;
    const std::size_t base = static_cast<std::size_t>(ix) * strideX +
                             static_cast<std::size_t>(iy) * strideY +
                             static_cast<std::size_t>(iz);

    const std::size_t i000 = base;
    const std::size_t i001 = base + 1;
    const std::size_t i010 = base + strideY;
    const std::size_t i011 = base + strideY + 1;
    const std::size_t i100 = base + strideX;
    const std::size_t i101 = base + strideX + 1;
    const std::size_t i110 = base + strideX + strideY;
    const std::size_t i111 = base + strideX + strideY + 1;

    const double w000 = wx0 * wy0 * wz0;
    const double w001 = wx0 * wy0 * wz1;
    const double w010 = wx0 * wy1 * wz0;
    const double w011 = wx0 * wy1 * wz1;
    const double w100 = wx1 * wy0 * wz0;
    const double w101 = wx1 * wy0 * wz1;
    const double w110 = wx1 * wy1 * wz0;
    const double w111 = wx1 * wy1 * wz1;

    const double bx =
        w000 * fx[i000] + w001 * fx[i001] + w010 * fx[i010] + w011 * fx[i011] +
        w100 * fx[i100] + w101 * fx[i101] + w110 * fx[i110] + w111 * fx[i111];
    const double by =
        w000 * fy[i000] + w001 * fy[i001] + w010 * fy[i010] + w011 * fy[i011] +
        w100 * fy[i100] + w101 * fy[i101] + w110 * fy[i110] + w111 * fy[i111];
    const double bz =
        w000 * fz[i000] + w001 * fz[i001] + w010 * fz[i010] + w011 * fz[i011] +
        w100 * fz[i100] + w101 * fz[i101] + w110 * fz[i110] + w111 * fz[i111];

    return {bx * bscaleTesla, by * bscaleTesla, bz * bscaleTesla};
  }
};

// ============================================================================
// Exact Analytical & RK4 Propagators in Physical FASER Frame (mm, GeV, T)
// ============================================================================
struct RayState {
  Vec3 r;  // mm
  Vec3 u;  // unit direction
};

// Exact analytical helix in uniform B = (Bx, 0, 0) Tesla from current z to zTarget
// Uses exact CODATA Lorentz constant (or custom const if testing c=0.3 vs CODATA).
RayState propagateUniformBx(const RayState& st, double zTarget, double pGeV, double q,
                            double bxTesla, double cGeVPerTm = kCodataGeVPerTm) {
  if (std::abs(zTarget - st.r.z) < 1e-13) return st;
  if (std::abs(bxTesla) < 1e-15) {
    const double ds = (zTarget - st.r.z) / st.u.z;
    return {st.r + st.u * ds, st.u};
  }
  // Exact equations for B = (Bx, 0, 0):
  //   du_x/ds = 0
  //   du_y/ds = kappa * u_z * Bx
  //   du_z/ds = -kappa * u_y * Bx
  // where kappa = q * c * 1e-3 / p
  const double omega = (q * cGeVPerTm * 1e-3 / pGeV) * bxTesla;  // rad / mm
  // Note: u_z(s) = u_z0 * cos(omega*s) - u_y0 * sin(omega*s)
  //       u_y(s) = u_y0 * cos(omega*s) + u_z0 * sin(omega*s)
  //       z(s) - z0 = (u_z0 * sin(omega*s) + u_y0 * (cos(omega*s) - 1)) / omega
  // Solve for s by exact Newton iteration (3-4 steps to machine precision)
  const double dz = zTarget - st.r.z;
  double s = dz / st.u.z;
  for (int it = 0; it < 12; ++it) {
    const double th = omega * s;
    const double cs = std::cos(th);
    const double sn = std::sin(th);
    const double zDiff =
        (st.u.z * sn + st.u.y * (cs - 1.0)) / omega - dz;
    const double dzds = st.u.z * cs - st.u.y * sn;
    if (std::abs(dzds) < 1e-12) break;
    const double ds = -zDiff / dzds;
    s += ds;
    if (std::abs(ds) < 1e-13) break;
  }
  const double th = omega * s;
  const double cs = std::cos(th);
  const double sn = std::sin(th);
  RayState out;
  out.r.x = st.r.x + st.u.x * s;
  // y(s) - y0 = (u_y0 * sin(th) + u_z0 * (1 - cos(th))) / omega
  out.r.y = st.r.y + (st.u.y * sn + st.u.z * (1.0 - cs)) / omega;
  out.r.z = st.r.z + (st.u.z * sn + st.u.y * (cs - 1.0)) / omega;
  out.u.x = st.u.x;
  out.u.y = st.u.y * cs + st.u.z * sn;
  out.u.z = st.u.z * cs - st.u.y * sn;
  out.u = out.u.unit();
  return out;
}

// Piecewise exact top-hat propagator through Dipoles ([137.4,1137.4] and [1337.4,2337.4])
// Also supports upstream dipole [-1565.3, -65.3] for 4-station studies.
RayState propagateTopHat(const RayState& st, double zTarget, double pGeV, double q,
                         double bCoreTesla, double cGeVPerTm = kCodataGeVPerTm) {
  struct Zone {
    double z0, z1, bx;
  };
  const double bx = -std::abs(bCoreTesla);
  const std::array<Zone, 7> zones = {{
      {-1e9, kDipUpMin, 0.0},
      {kDipUpMin, kDipUpMax, bx},
      {kDipUpMax, kDipMidMin, 0.0},
      {kDipMidMin, kDipMidMax, bx},
      {kDipMidMax, kDipDnMin, 0.0},
      {kDipDnMin, kDipDnMax, bx},
      {kDipDnMax, 1e9, 0.0},
  }};
  RayState cur = st;
  if (zTarget >= cur.r.z) {
    for (const auto& z : zones) {
      if (z.z1 <= cur.r.z) continue;
      if (z.z0 >= zTarget) break;
      const double zNext = std::min(z.z1, zTarget);
      cur = propagateUniformBx(cur, zNext, pGeV, q, z.bx, cGeVPerTm);
    }
  } else {
    for (int i = static_cast<int>(zones.size()) - 1; i >= 0; --i) {
      const auto& z = zones[i];
      if (z.z0 >= cur.r.z) continue;
      if (z.z1 <= zTarget) break;
      const double zNext = std::max(z.z0, zTarget);
      cur = propagateUniformBx(cur, zNext, pGeV, q, z.bx, cGeVPerTm);
    }
  }
  return cur;
}

// 4th-Order Runge-Kutta Lorentz integrator with step hMm (default 0.5 mm)
template <typename FieldFn>
void rk4Step(RayState& st, double ds, double kappa, const FieldFn& fieldFn) {
  auto deriv = [&](const Vec3& r, const Vec3& u) -> std::pair<Vec3, Vec3> {
    const Vec3 B = fieldFn(r);
    return {u, cross(u, B) * kappa};
  };
  const auto [k1r, k1u] = deriv(st.r, st.u);
  const auto [k2r, k2u] = deriv(st.r + k1r * (0.5 * ds), (st.u + k1u * (0.5 * ds)).unit());
  const auto [k3r, k3u] = deriv(st.r + k2r * (0.5 * ds), (st.u + k2u * (0.5 * ds)).unit());
  const auto [k4r, k4u] = deriv(st.r + k3r * ds, (st.u + k3u * ds).unit());

  st.r = st.r + (k1r + k2r * 2.0 + k3r * 2.0 + k4r) * (ds / 6.0);
  st.u = (st.u + (k1u + k2u * 2.0 + k3u * 2.0 + k4u) * (ds / 6.0)).unit();
}

template <typename FieldFn>
RayState propagateRK4(const RayState& st0, double zTarget, double pGeV, double q,
                      const FieldFn& fieldFn, double hMm = 0.5,
                      double cGeVPerTm = kCodataGeVPerTm) {
  const double kappa = (q * cGeVPerTm * 1e-3) / pGeV;
  RayState st = st0;
  const double dirSign = (zTarget >= st.r.z) ? 1.0 : -1.0;
  int guard = 0;
  while (guard++ < 200000) {
    const double dzRem = zTarget - st.r.z;
    if (std::abs(dzRem) < 1e-11) break;
    const double dsEst = dzRem / st.u.z;
    if (std::abs(dsEst) <= hMm) {
      // Exact landing on plane zTarget via 2-3 tiny RK4 Newton refinements
      for (int it = 0; it < 6; ++it) {
        const double dz = zTarget - st.r.z;
        if (std::abs(dz) < 1e-11) break;
        const double ds = dz / st.u.z;
        rk4Step(st, ds, kappa, fieldFn);
      }
      break;
    }
    rk4Step(st, dirSign * hMm, kappa, fieldFn);
  }
  return st;
}

// Build 9-pt (or 3*N-pt) fakePositions exactly as CircleFitTrackSeedTool.cxx:564-566
std::vector<Vec3> buildFakePositions(const std::vector<RayState>& states) {
  std::vector<Vec3> pts;
  pts.reserve(states.size() * 3);
  for (const auto& s : states) {
    pts.push_back(s.r);
    pts.push_back(s.r - s.u * kFakeOffsetMm);
    pts.push_back(s.r + s.u * kFakeOffsetMm);
  }
  return pts;
}

std::vector<Vec3> buildCenterPositions(const std::vector<RayState>& states) {
  std::vector<Vec3> pts;
  pts.reserve(states.size());
  for (const auto& s : states) pts.push_back(s.r);
  return pts;
}

// Exact Green's tent-kernel integral at fixed (x, y) over [z1, z3]
// Returns B_eff_3pt [T] with c_CODATA/0.3 factor (set useCodata=false for raw c=0.3)
double greenTentIntegral3St(const FaserFieldTable& fmap, double x, double y,
                            bool useCodata = true, double stepMm = 0.25) {
  const int nSteps = static_cast<int>(std::llround((kZ_S3 - kZ_S1) / stepMm));
  const double dz = (kZ_S3 - kZ_S1) / nSteps;
  double sum = 0.0;
  for (int i = 0; i <= nSteps; ++i) {
    const double z = kZ_S1 + i * dz;
    const double w = std::min(z - kZ_S1, kZ_S3 - z);
    const double bx = std::abs(fmap.getField({x, y, z}).x);
    const double wt = (i == 0 || i == nSteps) ? 0.5 : 1.0;
    sum += wt * w * bx * dz;
  }
  double bEff = sum / (kArmLen * kArmLen);
  if (useCodata) bEff *= (kCodataGeVPerTm / kCalypsoSeedConst);
  return bEff;
}

// Exact 2-station average field integral between [za, zb]
double integral2St(const FaserFieldTable& fmap, double x, double y, double za, double zb,
                   bool useCodata = true, double stepMm = 0.25) {
  const int nSteps = static_cast<int>(std::llround((zb - za) / stepMm));
  const double dz = (zb - za) / nSteps;
  double sum = 0.0;
  for (int i = 0; i <= nSteps; ++i) {
    const double z = za + i * dz;
    const double bx = std::abs(fmap.getField({x, y, z}).x);
    const double wt = (i == 0 || i == nSteps) ? 0.5 : 1.0;
    sum += wt * bx * dz;
  }
  double bEff = sum / (zb - za);
  if (useCodata) bEff *= (kCodataGeVPerTm / kCalypsoSeedConst);
  return bEff;
}

// Exact trajectory-following Green's tent integral along a real 3D ray
// Evaluates B_x(x(z), y(z), z) along the actual trajectory with angular factor (1+ty^2)^(3/2)/sqrt(1+tx^2+ty^2)
double greenAlongTrajectory(const FaserFieldTable& fmap, const RayState& s1, double pGeV,
                            double q, double hMm = 0.5) {
  auto fieldFn = [&](const Vec3& r) { return fmap.getField(r); };
  const double kappa = (q * kCodataGeVPerTm * 1e-3) / pGeV;
  RayState st = s1;
  double num = 0.0;
  double prevZ = st.r.z;
  auto integrand = [&](const RayState& s) {
    const double z = s.r.z;
    const double w = std::min(z - kZ_S1, kZ_S3 - z);
    const double tx = s.u.x / s.u.z;
    const double ty = s.u.y / s.u.z;
    const double angFactor = std::pow(1.0 + ty * ty, 1.5) / std::sqrt(1.0 + tx * tx + ty * ty);
    const Vec3 B = fmap.getField(s.r);
    // Exact transverse bending acceleration projection in (z,y) plane:
    // y'' = kappa * (1+ty^2)^(3/2) * [ -Bx*(1 + ...)/sqrt(...) ] -> exact paraxial+3D:
    // Exact d^2y/dz^2 = (kappa / u_z^3) * [ (u x B)_y * u_z - (u x B)_z * u_y ]
    const Vec3 uxb = cross(s.u, B);
    const double ypp = (kappa / (s.u.z * s.u.z * s.u.z)) * (uxb.y * s.u.z - uxb.z * s.u.y);
    // In uniform B_eff along y-z circle with small sagitta, |y''| = (c/0.3)*0.3e-3*B_eff*(1+ty^2)^(3/2)/p
    // So effective local field density = -q * ypp * p / (0.3e-3) / (1+ty^2)^(3/2) * (1+ty^2)^(3/2)
    (void)angFactor;
    return w * (-q * ypp * pGeV / (kCalypsoSeedConst * 1e-3));
  };
  double prevF = integrand(st);
  int guard = 0;
  while (guard++ < 200000) {
    const double dzRem = kZ_S3 - st.r.z;
    if (std::abs(dzRem) < 1e-11) break;
    const double dsEst = dzRem / st.u.z;
    if (std::abs(dsEst) <= hMm) {
      for (int it = 0; it < 6; ++it) {
        const double dz = kZ_S3 - st.r.z;
        if (std::abs(dz) < 1e-11) break;
        rk4Step(st, dz / st.u.z, kappa, fieldFn);
      }
      const double curF = integrand(st);
      num += 0.5 * (prevF + curF) * (st.r.z - prevZ);
      break;
    }
    rk4Step(st, hMm, kappa, fieldFn);
    const double curF = integrand(st);
    num += 0.5 * (prevF + curF) * (st.r.z - prevZ);
    prevZ = st.r.z;
    prevF = curF;
  }
  // Exact 3-point circle radius correction for slope ty_mid: R = L^2*(1+ty^2)^(3/2) / |Delta^2 y|
  // Wait: Taubin circle radius in (z,y) is R = (1+ty^2)^(3/2) / |y''|_avg, so B_eff = p / (0.3e-3 * R)
  // = (1 / (1+ty_mid^2)^(3/2)) * num / L^2. Let's compute mid-slope from s1 & s3:
  const double tyMid = 0.5 * (s1.u.y / s1.u.z + st.u.y / st.u.z);
  const double slopeCorr = std::pow(1.0 + tyMid * tyMid, 1.5);
  return (num / (kArmLen * kArmLen)) / slopeCorr;
}

struct DistSummary {
  std::size_t n{0};
  double mean{0}, sd{0}, q05{0}, q16{0}, median{0}, q84{0}, q95{0}, iqr68{0}, minv{0}, maxv{0};
};

DistSummary summarize(std::vector<double> vals) {
  DistSummary s;
  vals.erase(std::remove_if(vals.begin(), vals.end(),
                            [](double v) { return !std::isfinite(v); }),
             vals.end());
  s.n = vals.size();
  if (s.n == 0) return s;
  std::sort(vals.begin(), vals.end());
  auto quant = [&](double q) {
    const double pos = q * (s.n - 1);
    const std::size_t i = static_cast<std::size_t>(pos);
    const double f = pos - i;
    if (i + 1 < s.n) return vals[i] * (1.0 - f) + vals[i + 1] * f;
    return vals.back();
  };
  double sum = 0.0;
  for (double v : vals) sum += v;
  s.mean = sum / s.n;
  double vsum = 0.0;
  for (double v : vals) {
    const double d = v - s.mean;
    vsum += d * d;
  }
  s.sd = std::sqrt(vsum / s.n);
  s.minv = vals.front();
  s.maxv = vals.back();
  s.q05 = quant(0.05);
  s.q16 = quant(0.16);
  s.median = quant(0.50);
  s.q84 = quant(0.84);
  s.q95 = quant(0.95);
  s.iqr68 = 0.5 * (s.q84 - s.q16);
  return s;
}

std::string jsonSummary(const DistSummary& s) {
  std::ostringstream os;
  os << std::setprecision(9)
     << "{\"n\":" << s.n
     << ",\"mean\":" << s.mean
     << ",\"sd\":" << s.sd
     << ",\"q05\":" << s.q05
     << ",\"q16\":" << s.q16
     << ",\"median\":" << s.median
     << ",\"q84\":" << s.q84
     << ",\"q95\":" << s.q95
     << ",\"iqr68\":" << s.iqr68
     << ",\"min\":" << s.minv
     << ",\"max\":" << s.maxv << "}";
  return os.str();
}

struct RayRecord {
  int idx{0};
  double p{0}, q{0};
  double x1{0}, y1{0}, tx1{0}, ty1{0};  // At z_S1 = 47.4 mm
  double rMax3St{0};
  // L1: Uniform -0.55 T, 3-pt
  double rL1{0}, bL1{0};
  // L2: Uniform -0.55 T, 9-pt
  double rL2{0}, bL2{0};
  // L3a: Top-hat 0.550 T, 9-pt
  double rL3_055{0}, bL3_055{0};
  // L3b: Top-hat 0.5680 T, 9-pt
  double rL3_0568{0}, bL3_0568{0};
  // L4: Real 3D FaserFieldTable_v2 RK4 (h=0.5mm), 9-pt & 3-pt & Green
  double rL4_9pt{0}, bL4_9pt{0};
  double rL4_3pt{0}, bL4_3pt{0};
  double bL4_green{0};
  // 4-station (IFT+S1+S2+S3, 12-pt) and 2-station (S1+S2, S2+S3, 6-pt)
  double r4st{0}, b4st{0};
  double r2st_12{0}, b2st_12{0};
  double r2st_23{0}, b2st_23{0};
  // L4 station states for verification
  Vec3 s1Pos, s2Pos, s3Pos;
  Vec3 s1Dir, s2Dir, s3Dir;
  bool valid4st{false};
};

}  // namespace

int main(int argc, char** argv) {
  std::string fieldPath =
      "/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/"
      "MagneticFieldMaps/FaserFieldTable_v2.root";
  std::string outDir =
      "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield";
  int nRays = 10000;
  double hMm = 0.5;
  int nThreads = 0;

  for (int i = 1; i < argc; ++i) {
    const std::string a = argv[i];
    if (a == "--field" && i + 1 < argc) fieldPath = argv[++i];
    else if (a == "--outdir" && i + 1 < argc) outDir = argv[++i];
    else if (a == "--nrays" && i + 1 < argc) nRays = std::atoi(argv[++i]);
    else if (a == "--step-mm" && i + 1 < argc) hMm = std::atof(argv[++i]);
    else if (a == "--threads" && i + 1 < argc) nThreads = std::atoi(argv[++i]);
  }

#ifdef _OPENMP
  if (nThreads > 0) omp_set_num_threads(nThreads);
#endif

  std::cout << "[rk4_field_reference] Loading field map: " << fieldPath << std::endl;
  FaserFieldTable fmap;
  fmap.load(fieldPath);
  auto fieldFn = [&](const Vec3& r) { return fmap.getField(r); };

  const double bxUpCenter = fmap.getField({0.0, 0.0, -815.3}).x;
  const double bxMidCenter = fmap.getField({0.0, 0.0, 637.4}).x;
  const double bxDnCenter = fmap.getField({0.0, 0.0, 1837.4}).x;
  const double bxCoreAvg = 0.5 * (std::abs(bxMidCenter) + std::abs(bxDnCenter));
  const double bxS1 = fmap.getField({0.0, 0.0, kZ_S1}).x;
  const double bxS2 = fmap.getField({0.0, 0.0, kZ_S2}).x;
  const double bxS3 = fmap.getField({0.0, 0.0, kZ_S3}).x;
  std::cout << std::fixed << std::setprecision(6)
            << "[rk4_field_reference] On-axis Bx [T]: Up=" << bxUpCenter
            << " Mid=" << bxMidCenter << " Dn=" << bxDnCenter
            << " CoreAvg=" << bxCoreAvg
            << " S1=" << bxS1 << " S2=" << bxS2 << " S3=" << bxS3 << std::endl;

  // ==========================================================================
  // 1. Exact 6-Digit Zero-Free-Parameter Waterfall Accounting
  // ==========================================================================
  const double wBoxcarFrac = (590000.0 + 590000.0) / (kArmLen * kArmLen);  // exact 0.833274486...
  const double wf0_nominal = kNominalBFieldT;                              // 0.550000 T
  const double wf1_core = bxCoreAvg;                                       // 0.568000 T
  const double wf2_boxcar = bxCoreAvg * wBoxcarFrac;                       // 0.473300 T
  const double wf3_fringe_c03 = greenTentIntegral3St(fmap, 0.0, 0.0, false, 0.1);  // c=0.3, 3-pt

  // Exact on-axis 9-pt vs 3-pt Taubin shift at high momentum (p=1000 GeV, zero finite-sagitta)
  auto evalOnAxis = [&](double pGeV, double q, bool useCodata) {
    const double cVal = useCodata ? kCodataGeVPerTm : kCalypsoSeedConst;
    RayState s1{{0.0, 0.0, kZ_S1}, {0.0, 0.0, 1.0}};
    RayState s2 = propagateRK4(s1, kZ_S2, pGeV, q, fieldFn, hMm, cVal);
    RayState s3 = propagateRK4(s2, kZ_S3, pGeV, q, fieldFn, hMm, cVal);
    auto c3 = taubinCircleFit(buildCenterPositions({s1, s2, s3}));
    auto c9 = taubinCircleFit(buildFakePositions({s1, s2, s3}));
    return std::pair<double, double>{bLocalFromRadius(pGeV, c3.r), bLocalFromRadius(pGeV, c9.r)};
  };
  const auto [bOnAxis3_c03, bOnAxis9_c03] = evalOnAxis(1000.0, 1.0, false);
  const auto [bOnAxis3_codata, bOnAxis9_codata] = evalOnAxis(1000.0, 1.0, true);
  const double wf4_9pt_c03 = bOnAxis9_c03;
  const double wf5_codata = bOnAxis9_codata;

  // Inner-bore average (r <= 60 mm uniform disk, representative of 110051 decay core)
  double innerSum = 0.0;
  int innerCnt = 0;
  for (int ix = -12; ix <= 12; ++ix) {
    for (int iy = -12; iy <= 12; ++iy) {
      const double x = ix * 5.0;
      const double y = iy * 5.0;
      if (x * x + y * y <= 60.0 * 60.0 + 1e-6) {
        innerSum += greenTentIntegral3St(fmap, x, y, true, 0.25);
        ++innerCnt;
      }
    }
  }
  const double bInnerBoreMean = innerSum / innerCnt;
  // Also compute 9-pt shift added to inner bore mean
  const double ninePtDeltaCodata = bOnAxis9_codata - bOnAxis3_codata;
  const double wf6_innerBore = bInnerBoreMean + ninePtDeltaCodata;

  std::cout << std::setprecision(6)
            << "[Waterfall]\n"
            << "  0. Nominal uniform TDR:     " << wf0_nominal << " T\n"
            << "  1. Halbach core peak:       " << wf1_core << " T\n"
            << "  2. Boxcar gaps (0.833274):  " << wf2_boxcar << " T\n"
            << "  3. Real fringe (3pt,c=0.3): " << wf3_fringe_c03 << " T (RK4 3pt c=0.3: " << bOnAxis3_c03 << " T)\n"
            << "  4. 9-pt Taubin (c=0.3):     " << wf4_9pt_c03 << " T\n"
            << "  5. CODATA c/0.3 (on-axis):  " << wf5_codata << " T\n"
            << "  6. Inner bore r<=60mm avg:  " << wf6_innerBore << " T (hist 110051: " << kExperimentalBFieldT << " T)\n";

  // ==========================================================================
  // 2. On-Axis Benchmark Rays (p = 10 .. 3000 GeV, q = +/-1)
  // ==========================================================================
  const std::vector<double> benchPs = {10, 20, 35, 50, 100, 200, 500, 1000, 3000};
  struct BenchRow {
    double p, q;
    double bL1_3pt, bL2_9pt, bL3_055, bL3_0568;
    double bL4_3pt, bL4_9pt, bL4_green;
    double b4st_12pt, b2st_12, b2st_23;
    double ppm_rk4_vs_green;
  };
  std::vector<BenchRow> benchRows;
  for (double p : benchPs) {
    for (double q : {1.0, -1.0}) {
      BenchRow br{};
      br.p = p;
      br.q = q;
      const RayState s1{{0.0, 0.0, kZ_S1}, {0.0, 0.0, 1.0}};

      // L1 & L2
      RayState l1_2 = propagateUniformBx(s1, kZ_S2, p, q, -kNominalBFieldT);
      RayState l1_3 = propagateUniformBx(l1_2, kZ_S3, p, q, -kNominalBFieldT);
      br.bL1_3pt = bLocalFromRadius(p, taubinCircleFit(buildCenterPositions({s1, l1_2, l1_3})).r);
      br.bL2_9pt = bLocalFromRadius(p, taubinCircleFit(buildFakePositions({s1, l1_2, l1_3})).r);

      // L3
      RayState l3a_2 = propagateTopHat(s1, kZ_S2, p, q, kNominalBFieldT);
      RayState l3a_3 = propagateTopHat(l3a_2, kZ_S3, p, q, kNominalBFieldT);
      br.bL3_055 = bLocalFromRadius(p, taubinCircleFit(buildFakePositions({s1, l3a_2, l3a_3})).r);

      RayState l3b_2 = propagateTopHat(s1, kZ_S2, p, q, bxCoreAvg);
      RayState l3b_3 = propagateTopHat(l3b_2, kZ_S3, p, q, bxCoreAvg);
      br.bL3_0568 = bLocalFromRadius(p, taubinCircleFit(buildFakePositions({s1, l3b_2, l3b_3})).r);

      // L4 RK4
      RayState l4_0 = propagateRK4(s1, kZ_IFT, p, q, fieldFn, hMm);
      RayState l4_2 = propagateRK4(s1, kZ_S2, p, q, fieldFn, hMm);
      RayState l4_3 = propagateRK4(l4_2, kZ_S3, p, q, fieldFn, hMm);
      br.bL4_3pt = bLocalFromRadius(p, taubinCircleFit(buildCenterPositions({s1, l4_2, l4_3})).r);
      br.bL4_9pt = bLocalFromRadius(p, taubinCircleFit(buildFakePositions({s1, l4_2, l4_3})).r);
      br.bL4_green = greenAlongTrajectory(fmap, s1, p, q, hMm);
      br.ppm_rk4_vs_green = 1e6 * (br.bL4_3pt - br.bL4_green) / br.bL4_green;

      br.b4st_12pt = bLocalFromRadius(p, taubinCircleFit(buildFakePositions({l4_0, s1, l4_2, l4_3})).r);
      br.b2st_12 = bLocalFromRadius(p, taubinCircleFit(buildFakePositions({s1, l4_2})).r);
      br.b2st_23 = bLocalFromRadius(p, taubinCircleFit(buildFakePositions({l4_2, l4_3})).r);
      benchRows.push_back(br);
    }
  }

  // Exact analytical 2-station integrals on-axis
  const double b2st_12_green = integral2St(fmap, 0.0, 0.0, kZ_S1, kZ_S2, true, 0.1);
  const double b2st_23_green = integral2St(fmap, 0.0, 0.0, kZ_S2, kZ_S3, true, 0.1);
  const double intBx_13 = integral2St(fmap, 0.0, 0.0, kZ_S1, kZ_S3, false, 0.1) * (kZ_S3 - kZ_S1) * 1e-3;
  const double intBx_12 = integral2St(fmap, 0.0, 0.0, kZ_S1, kZ_S2, false, 0.1) * (kZ_S2 - kZ_S1) * 1e-3;
  const double intBx_23 = integral2St(fmap, 0.0, 0.0, kZ_S2, kZ_S3, false, 0.1) * (kZ_S3 - kZ_S2) * 1e-3;

  // ==========================================================================
  // 3. 1D Field Profile & 2D Halbach Bore Map ([-95, 95] mm, step 5 mm)
  // ==========================================================================
  struct Profile1D {
    double z, bx_0_0, bx_50_0, bx_80_0, bx_95_0, bx_0_95, tent_w;
  };
  std::vector<Profile1D> prof1d;
  for (double z = -1900.0; z <= 2550.0 + 1e-6; z += 5.0) {
    Profile1D row{};
    row.z = z;
    row.bx_0_0 = fmap.getField({0.0, 0.0, z}).x;
    row.bx_50_0 = fmap.getField({50.0, 0.0, z}).x;
    row.bx_80_0 = fmap.getField({80.0, 0.0, z}).x;
    row.bx_95_0 = fmap.getField({95.0, 0.0, z}).x;
    row.bx_0_95 = fmap.getField({0.0, 95.0, z}).x;
    row.tent_w = (z >= kZ_S1 && z <= kZ_S3) ? std::min(z - kZ_S1, kZ_S3 - z) / kArmLen : 0.0;
    prof1d.push_back(row);
  }

  struct Map2DPoint {
    double x, y, r, bEffGreen, bEffRK4_500GeV;
  };
  std::vector<Map2DPoint> map2d;
  for (int ix = -19; ix <= 19; ++ix) {
    for (int iy = -19; iy <= 19; ++iy) {
      const double x = ix * 5.0;
      const double y = iy * 5.0;
      const double r = std::hypot(x, y);
      if (r <= 100.0 + 1e-6) {
        map2d.push_back({x, y, r, 0.0, 0.0});
      }
    }
  }
#pragma omp parallel for schedule(dynamic, 16)
  for (std::size_t k = 0; k < map2d.size(); ++k) {
    auto& pt = map2d[k];
    pt.bEffGreen = greenTentIntegral3St(fmap, pt.x, pt.y, true, 0.25);
    // Also evaluate exact RK4 9-pt at p=500 GeV parallel ray centered at (x, y)
    RayState s1{{pt.x, pt.y, kZ_S1}, {0.0, 0.0, 1.0}};
    RayState s2 = propagateRK4(s1, kZ_S2, 500.0, 1.0, fieldFn, hMm);
    RayState s3 = propagateRK4(s2, kZ_S3, 500.0, 1.0, fieldFn, hMm);
    pt.bEffRK4_500GeV = bLocalFromRadius(500.0, taubinCircleFit(buildFakePositions({s1, s2, s3})).r);
  }

  // ==========================================================================
  // 4. 10,000-Ray Deterministic Phase-Space Grid across L1 -> L2 -> L3 -> L4
  // ==========================================================================
  std::mt19937_64 rng(20261128ULL);
  std::uniform_real_distribution<double> u01(0.0, 1.0);

  std::vector<RayRecord> rays(nRays);
  const double logPmin = std::log10(10.0);
  const double logPmax = std::log10(3000.0);

  // Sample (x2, y2) at z_S2 = 1237.4 mm uniform in disk r <= 95 mm and slopes |tx|,|ty| <= 30 mrad
  // so that rays stay well inside the active spectrometer bore while uniformly covering r <= 100 mm!
  // Then back-propagate in vacuum or record initial state at z_S1 = 47.4 mm for identical input to ACTS.
  for (int i = 0; i < nRays; ++i) {
    RayRecord rec{};
    rec.idx = i;
    rec.p = std::pow(10.0, logPmin + (logPmax - logPmin) * u01(rng));
    rec.q = (i % 2 == 0) ? 1.0 : -1.0;

    // Draw position at S2 uniform in disk r <= 95 mm, then pick slopes with |tx|,|ty| <= 30 mrad
    // such that straight-line projection at S1 & S3 stays within r <= 100 mm (the real FASER bore!)
    while (true) {
      const double rMid = 98.0 * std::sqrt(u01(rng));
      const double phi = 2.0 * M_PI * u01(rng);
      const double xMid = rMid * std::cos(phi);
      const double yMid = rMid * std::sin(phi);
      const double tx = (2.0 * u01(rng) - 1.0) * 0.030;
      const double ty = (2.0 * u01(rng) - 1.0) * 0.030;
      const double x1 = xMid - tx * kArmLen;
      const double y1 = yMid - ty * kArmLen;
      const double x3 = xMid + tx * kArmLen;
      const double y3 = yMid + ty * kArmLen;
      if (std::hypot(x1, y1) <= 100.0 && std::hypot(x3, y3) <= 100.0) {
        rec.x1 = x1;
        rec.y1 = y1;
        rec.tx1 = tx;
        rec.ty1 = ty;
        break;
      }
    }
    rays[i] = rec;
  }

  std::cout << "[rk4_field_reference] Propagating " << nRays
            << " rays through L1/L2/L3/L4-RK4/Green/4st/2st (h=" << hMm << " mm)..." << std::endl;

#pragma omp parallel for schedule(dynamic, 64)
  for (int i = 0; i < nRays; ++i) {
    auto& rec = rays[i];
    const Vec3 u1 = Vec3{rec.tx1, rec.ty1, 1.0}.unit();
    const RayState s1{{rec.x1, rec.y1, kZ_S1}, u1};

    // L1: uniform -0.55 T, 3-pt
    {
      RayState s2 = propagateUniformBx(s1, kZ_S2, rec.p, rec.q, -kNominalBFieldT);
      RayState s3 = propagateUniformBx(s2, kZ_S3, rec.p, rec.q, -kNominalBFieldT);
      const auto c3 = taubinCircleFit(buildCenterPositions({s1, s2, s3}));
      const auto c9 = taubinCircleFit(buildFakePositions({s1, s2, s3}));
      rec.rL1 = c3.r;
      rec.bL1 = bLocalFromRadius(rec.p, c3.r);
      rec.rL2 = c9.r;
      rec.bL2 = bLocalFromRadius(rec.p, c9.r);
    }

    // L3a: Top-hat 0.550 T, 9-pt
    {
      RayState s2 = propagateTopHat(s1, kZ_S2, rec.p, rec.q, kNominalBFieldT);
      RayState s3 = propagateTopHat(s2, kZ_S3, rec.p, rec.q, kNominalBFieldT);
      const auto c9 = taubinCircleFit(buildFakePositions({s1, s2, s3}));
      rec.rL3_055 = c9.r;
      rec.bL3_055 = bLocalFromRadius(rec.p, c9.r);
    }

    // L3b: Top-hat 0.5680 T, 9-pt
    {
      RayState s2 = propagateTopHat(s1, kZ_S2, rec.p, rec.q, bxCoreAvg);
      RayState s3 = propagateTopHat(s2, kZ_S3, rec.p, rec.q, bxCoreAvg);
      const auto c9 = taubinCircleFit(buildFakePositions({s1, s2, s3}));
      rec.rL3_0568 = c9.r;
      rec.bL3_0568 = bLocalFromRadius(rec.p, c9.r);
    }

    // L4: Real 3D FaserFieldTable_v2 RK4 (h=0.5 mm)
    {
      RayState s2 = propagateRK4(s1, kZ_S2, rec.p, rec.q, fieldFn, hMm);
      RayState s3 = propagateRK4(s2, kZ_S3, rec.p, rec.q, fieldFn, hMm);
      rec.s1Pos = s1.r;
      rec.s2Pos = s2.r;
      rec.s3Pos = s3.r;
      rec.s1Dir = s1.u;
      rec.s2Dir = s2.u;
      rec.s3Dir = s3.u;
      rec.rMax3St = std::max({std::hypot(s1.r.x, s1.r.y),
                              std::hypot(s2.r.x, s2.r.y),
                              std::hypot(s3.r.x, s3.r.y)});

      const auto c3 = taubinCircleFit(buildCenterPositions({s1, s2, s3}));
      const auto c9 = taubinCircleFit(buildFakePositions({s1, s2, s3}));
      rec.rL4_3pt = c3.r;
      rec.bL4_3pt = bLocalFromRadius(rec.p, c3.r);
      rec.rL4_9pt = c9.r;
      rec.bL4_9pt = bLocalFromRadius(rec.p, c9.r);
      rec.bL4_green = greenAlongTrajectory(fmap, s1, rec.p, rec.q, hMm);

      // 2-station (S1+S2, S2+S3)
      const auto c12 = taubinCircleFit(buildFakePositions({s1, s2}));
      const auto c23 = taubinCircleFit(buildFakePositions({s2, s3}));
      rec.r2st_12 = c12.r;
      rec.b2st_12 = bLocalFromRadius(rec.p, c12.r);
      rec.r2st_23 = c23.r;
      rec.b2st_23 = bLocalFromRadius(rec.p, c23.r);

      // 4-station (IFT + S1 + S2 + S3)
      RayState s0 = propagateRK4(s1, kZ_IFT, rec.p, rec.q, fieldFn, hMm);
      const double r0 = std::hypot(s0.r.x, s0.r.y);
      if (r0 <= 100.0 && s0.u.z > 0.5) {
        const auto c12pt = taubinCircleFit(buildFakePositions({s0, s1, s2, s3}));
        rec.r4st = c12pt.r;
        rec.b4st = bLocalFromRadius(rec.p, c12pt.r);
        rec.valid4st = true;
      }
    }
  }

  // Write per-ray CSV for Stage11FieldLadderHelper & downstream analysis
  const std::string csvPath = outDir + "/rk4_rays_10k.csv";
  {
    std::ofstream ofs(csvPath);
    if (!ofs) throw std::runtime_error("Cannot write: " + csvPath);
    ofs << "idx,p_GeV,q,x1_mm,y1_mm,tx1,ty1,rMax3St_mm,"
        << "bL1_T,bL2_T,bL3_055_T,bL3_0568_T,bL4_3pt_T,bL4_9pt_T,bL4_green_T,"
        << "b4st_T,valid4st,b2st_12_T,b2st_23_T,"
        << "s2x_mm,s2y_mm,s3x_mm,s3y_mm,s2tx,s2ty,s3tx,s3ty\n";
    ofs << std::setprecision(10);
    for (const auto& r : rays) {
      ofs << r.idx << "," << r.p << "," << r.q << ","
          << r.x1 << "," << r.y1 << "," << r.tx1 << "," << r.ty1 << "," << r.rMax3St << ","
          << r.bL1 << "," << r.bL2 << "," << r.bL3_055 << "," << r.bL3_0568 << ","
          << r.bL4_3pt << "," << r.bL4_9pt << "," << r.bL4_green << ","
          << r.b4st << "," << (r.valid4st ? 1 : 0) << "," << r.b2st_12 << "," << r.b2st_23 << ","
          << r.s2Pos.x << "," << r.s2Pos.y << "," << r.s3Pos.x << "," << r.s3Pos.y << ","
          << (r.s2Dir.x / r.s2Dir.z) << "," << (r.s2Dir.y / r.s2Dir.z) << ","
          << (r.s3Dir.x / r.s3Dir.z) << "," << (r.s3Dir.y / r.s3Dir.z) << "\n";
    }
  }

  // Collect distributions across full aperture (r<=100mm) and inner bore (r<=60mm)
  auto collect = [&](auto fn, double rMaxCut) {
    std::vector<double> v;
    v.reserve(rays.size());
    for (const auto& r : rays) {
      if (r.rMax3St <= rMaxCut) {
        const double val = fn(r);
        if (std::isfinite(val)) v.push_back(val);
      }
    }
    return summarize(std::move(v));
  };

  auto sumAll = [&](auto fn) { return collect(fn, 100.0); };
  auto sumInner = [&](auto fn) { return collect(fn, 60.0); };

  const std::string jsonPath = outDir + "/rk4_field_reference.json";
  {
    std::ofstream jf(jsonPath);
    if (!jf) throw std::runtime_error("Cannot write: " + jsonPath);
    jf << std::setprecision(9);
    jf << "{\n";
    jf << "  \"tag\": \"[ANALYTICAL REFERENCE] [CONTROLLED LADDER DIAGNOSTIC]\",\n";
    jf << "  \"frame\": \"Physical FASER frame F (x_F, y_F, z_F) in mm, Tesla, GeV\",\n";
    jf << "  \"field_map\": \"" << fieldPath << "\",\n";
    jf << "  \"rk4_step_mm\": " << hMm << ",\n";
    jf << "  \"n_rays\": " << nRays << ",\n";
    jf << "  \"constants\": {\n"
       << "    \"c_codata_GeV_per_Tm\": " << kCodataGeVPerTm << ",\n"
       << "    \"c_calypso_seed\": " << kCalypsoSeedConst << ",\n"
       << "    \"c_ratio_codata_over_03\": " << (kCodataGeVPerTm / kCalypsoSeedConst) << ",\n"
       << "    \"z_IFT_mm\": " << kZ_IFT << ",\n"
       << "    \"z_S1_mm\": " << kZ_S1 << ",\n"
       << "    \"z_S2_mm\": " << kZ_S2 << ",\n"
       << "    \"z_S3_mm\": " << kZ_S3 << ",\n"
       << "    \"arm_L_mm\": " << kArmLen << ",\n"
       << "    \"boxcar_tent_fraction\": " << wBoxcarFrac << ",\n"
       << "    \"bx_up_center_T\": " << bxUpCenter << ",\n"
       << "    \"bx_mid_center_T\": " << bxMidCenter << ",\n"
       << "    \"bx_dn_center_T\": " << bxDnCenter << ",\n"
       << "    \"bx_core_avg_T\": " << bxCoreAvg << ",\n"
       << "    \"bx_S1_T\": " << bxS1 << ",\n"
       << "    \"bx_S2_T\": " << bxS2 << ",\n"
       << "    \"bx_S3_T\": " << bxS3 << ",\n"
       << "    \"int_absBx_S1_S3_Tm\": " << intBx_13 << ",\n"
       << "    \"int_absBx_S1_S2_Tm\": " << intBx_12 << ",\n"
       << "    \"int_absBx_S2_S3_Tm\": " << intBx_23 << ",\n"
       << "    \"b2st_S1_S2_analytical_T\": " << b2st_12_green << ",\n"
       << "    \"b2st_S2_S3_analytical_T\": " << b2st_23_green << "\n"
       << "  },\n";

    jf << "  \"waterfall_6digit\": [\n"
       << "    {\"step\": 0, \"label\": \"Nominal uniform TDR dipole (c=0.3)\", \"B_eff_T\": " << wf0_nominal << ", \"delta_uT\": 0.0},\n"
       << "    {\"step\": 1, \"label\": \"Halbach core field (FaserFieldTable_v2)\", \"B_eff_T\": " << wf1_core << ", \"delta_uT\": " << 1e6 * (wf1_core - wf0_nominal) << "},\n"
       << "    {\"step\": 2, \"label\": \"Station-dipole field-free gaps (83.33% boxcar)\", \"B_eff_T\": " << wf2_boxcar << ", \"delta_uT\": " << 1e6 * (wf2_boxcar - wf1_core) << "},\n"
       << "    {\"step\": 3, \"label\": \"Real Halbach fringe fields (3-pt tent, c=0.3)\", \"B_eff_T\": " << wf3_fringe_c03 << ", \"delta_uT\": " << 1e6 * (wf3_fringe_c03 - wf2_boxcar) << "},\n"
       << "    {\"step\": 4, \"label\": \"9-pt +/-30 mm Taubin weighting (c=0.3)\", \"B_eff_T\": " << wf4_9pt_c03 << ", \"delta_uT\": " << 1e6 * (wf4_9pt_c03 - wf3_fringe_c03) << "},\n"
       << "    {\"step\": 5, \"label\": \"CODATA c=0.299792458 vs hardcoded 0.3\", \"B_eff_T\": " << wf5_codata << ", \"delta_uT\": " << 1e6 * (wf5_codata - wf4_9pt_c03) << "},\n"
       << "    {\"step\": 6, \"label\": \"Inner-bore aperture average (r<=60 mm)\", \"B_eff_T\": " << wf6_innerBore << ", \"delta_uT\": " << 1e6 * (wf6_innerBore - wf5_codata) << "},\n"
       << "    {\"step\": 7, \"label\": \"Historical 110051 f00 [0,100) median (reference)\", \"B_eff_T\": " << kExperimentalBFieldT << ", \"delta_uT\": " << 1e6 * (kExperimentalBFieldT - wf6_innerBore) << "}\n"
       << "  ],\n";

    jf << "  \"on_axis_benchmarks\": [\n";
    for (std::size_t i = 0; i < benchRows.size(); ++i) {
      const auto& b = benchRows[i];
      jf << "    {\"p_GeV\":" << b.p << ",\"q\":" << b.q
         << ",\"bL1_3pt_T\":" << b.bL1_3pt
         << ",\"bL2_9pt_T\":" << b.bL2_9pt
         << ",\"bL3_055_T\":" << b.bL3_055
         << ",\"bL3_0568_T\":" << b.bL3_0568
         << ",\"bL4_3pt_T\":" << b.bL4_3pt
         << ",\"bL4_9pt_T\":" << b.bL4_9pt
         << ",\"bL4_green_T\":" << b.bL4_green
         << ",\"b4st_12pt_T\":" << b.b4st_12pt
         << ",\"b2st_12_T\":" << b.b2st_12
         << ",\"b2st_23_T\":" << b.b2st_23
         << ",\"ppm_rk4_vs_green\":" << b.ppm_rk4_vs_green << "}"
         << (i + 1 < benchRows.size() ? "," : "") << "\n";
    }
    jf << "  ],\n";

    jf << "  \"ladder_10k_all_r100\": {\n"
       << "    \"L1_uniform055_3pt_T\": " << jsonSummary(sumAll([](const RayRecord& r) { return r.bL1; })) << ",\n"
       << "    \"L2_uniform055_9pt_T\": " << jsonSummary(sumAll([](const RayRecord& r) { return r.bL2; })) << ",\n"
       << "    \"L3_tophat055_9pt_T\": " << jsonSummary(sumAll([](const RayRecord& r) { return r.bL3_055; })) << ",\n"
       << "    \"L3_tophat0568_9pt_T\": " << jsonSummary(sumAll([](const RayRecord& r) { return r.bL3_0568; })) << ",\n"
       << "    \"L4_rk4_3pt_T\": " << jsonSummary(sumAll([](const RayRecord& r) { return r.bL4_3pt; })) << ",\n"
       << "    \"L4_rk4_9pt_T\": " << jsonSummary(sumAll([](const RayRecord& r) { return r.bL4_9pt; })) << ",\n"
       << "    \"L4_green_T\": " << jsonSummary(sumAll([](const RayRecord& r) { return r.bL4_green; })) << ",\n"
       << "    \"L4_rk4_minus_green_ppm\": " << jsonSummary(sumAll([](const RayRecord& r) { return 1e6 * (r.bL4_3pt - r.bL4_green) / r.bL4_green; })) << ",\n"
       << "    \"station4_IFT_12pt_T\": " << jsonSummary(sumAll([](const RayRecord& r) { return r.valid4st ? r.b4st : std::numeric_limits<double>::quiet_NaN(); })) << ",\n"
       << "    \"station2_S1S2_6pt_T\": " << jsonSummary(sumAll([](const RayRecord& r) { return r.b2st_12; })) << ",\n"
       << "    \"station2_S2S3_6pt_T\": " << jsonSummary(sumAll([](const RayRecord& r) { return r.b2st_23; })) << "\n"
       << "  },\n";

    jf << "  \"ladder_10k_inner_r60\": {\n"
       << "    \"L1_uniform055_3pt_T\": " << jsonSummary(sumInner([](const RayRecord& r) { return r.bL1; })) << ",\n"
       << "    \"L2_uniform055_9pt_T\": " << jsonSummary(sumInner([](const RayRecord& r) { return r.bL2; })) << ",\n"
       << "    \"L3_tophat055_9pt_T\": " << jsonSummary(sumInner([](const RayRecord& r) { return r.bL3_055; })) << ",\n"
       << "    \"L3_tophat0568_9pt_T\": " << jsonSummary(sumInner([](const RayRecord& r) { return r.bL3_0568; })) << ",\n"
       << "    \"L4_rk4_3pt_T\": " << jsonSummary(sumInner([](const RayRecord& r) { return r.bL4_3pt; })) << ",\n"
       << "    \"L4_rk4_9pt_T\": " << jsonSummary(sumInner([](const RayRecord& r) { return r.bL4_9pt; })) << ",\n"
       << "    \"L4_green_T\": " << jsonSummary(sumInner([](const RayRecord& r) { return r.bL4_green; })) << ",\n"
       << "    \"station4_IFT_12pt_T\": " << jsonSummary(sumInner([](const RayRecord& r) { return r.valid4st ? r.b4st : std::numeric_limits<double>::quiet_NaN(); })) << ",\n"
       << "    \"station2_S1S2_6pt_T\": " << jsonSummary(sumInner([](const RayRecord& r) { return r.b2st_12; })) << ",\n"
       << "    \"station2_S2S3_6pt_T\": " << jsonSummary(sumInner([](const RayRecord& r) { return r.b2st_23; })) << "\n"
       << "  },\n";

    jf << "  \"profile_1d\": [\n";
    for (std::size_t i = 0; i < prof1d.size(); ++i) {
      const auto& p = prof1d[i];
      jf << "    {\"z\":" << p.z << ",\"bx_0_0\":" << p.bx_0_0
         << ",\"bx_50_0\":" << p.bx_50_0 << ",\"bx_80_0\":" << p.bx_80_0
         << ",\"bx_95_0\":" << p.bx_95_0 << ",\"bx_0_95\":" << p.bx_0_95
         << ",\"tent_w\":" << p.tent_w << "}"
         << (i + 1 < prof1d.size() ? "," : "") << "\n";
    }
    jf << "  ],\n";

    jf << "  \"halbach_map_2d\": [\n";
    for (std::size_t i = 0; i < map2d.size(); ++i) {
      const auto& m = map2d[i];
      jf << "    {\"x\":" << m.x << ",\"y\":" << m.y << ",\"r\":" << m.r
         << ",\"b_green_T\":" << m.bEffGreen << ",\"b_rk4_500GeV_T\":" << m.bEffRK4_500GeV << "}"
         << (i + 1 < map2d.size() ? "," : "") << "\n";
    }
    jf << "  ]\n";
    jf << "}\n";
  }

  std::cout << "[rk4_field_reference] Wrote:\n  " << jsonPath << "\n  " << csvPath << std::endl;
  return 0;
}
