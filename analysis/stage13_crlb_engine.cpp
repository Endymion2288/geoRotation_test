// Stage 13 Module M2: Exact 5-Level Gluckstern / Billoir / GBL Cramér–Rao
// Lower Bound (CRLB) & Huber–White Misspecified-KF Sandwich Physics Engine.
//
// [THEORETICAL BOUND] / [ANALYTICAL REFERENCE]
// Independent of Calypso tracking; reads FaserFieldTable_v2.root,
// wafer_geometry_FASERNU04.json (M1), material-maps-alma9-rotated-rowmajor.json.gz,
// and g4_material_raytrace.json directly.
//
// Coordinate Frames & Units:
//   - Physical FASER frame F: (x_F, y_F, z_F) in mm; z_F beam axis, y_F vertical
//     bending axis, x_F horizontal dipole field axis (B_x ~ -0.568 T).
//   - Rotated ACTS frame A: r_A = R * r_F = (z_F, y_F, -x_F), inverse r_F = (-z_A, y_A, x_A).
//   - 5-parameter track state at z_ref in frame F:
//       theta = (x0 [mm], tx [rad], y0 [mm], ty [rad], kappa = q/p [GeV^-1])^T.
//   - Exact CODATA Lorentz constant: c_B = 0.299792458 GeV / (c * T * m).
//   - Exact Lorentz ODE (matches Acts::GenericDefaultExtension & rk4_field_reference.cpp):
//       dr/ds = u,  du/ds = (q * c_B * 1e-3 / p) * (u x B(r)).
//
// Build (compiled ONLY after independent RU-02 review passes; via analysis/build_stage13_bins.sh):
//   g++ -O3 -std=c++20 -march=x86-64-v3 -Wall -Wextra -Werror -fopenmp
//       analysis/stage13_crlb_engine.cpp $(root-config --cflags --libs) -lm
//       -o <EOS_BIN>/stage13_crlb_engine

#include <Compression.h>
#include <TBranch.h>
#include <TFile.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <numeric>
#include <random>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

namespace {

// ============================================================================
// 1. Exact Physical & FASERNU-04 Geometry Constants
// ============================================================================
constexpr double kPi = 3.14159265358979323846;
constexpr double kCodataGeVPerTm = 0.299792458;            // Exact CODATA 1e-9 * c [GeV/(T*m)]
constexpr double kCodataGeVPerTmm = 0.299792458e-3;        // [GeV/(T*mm)]
constexpr double kMuonMassGeV = 0.1056583755;              // PDG 2024 [GeV/c^2]
constexpr double kStripPitchMm = 0.080;                    // 80 um ATLAS SCT strip pitch [mm]
constexpr double kSqrt12 = 3.4641016151377544;             // sqrt(12)
constexpr double kSigmaPitchMm = kStripPitchMm / kSqrt12;  // 80 / sqrt(12) [mm] = 0.02309401077 mm
constexpr double kSigmaPitchUm = kSigmaPitchMm * 1000.0;   // 80 / sqrt(12) [um] = 23.09401077 um
constexpr double kStereoAngleRad = 0.020;                  // +/- 20 mrad nominal stereo tilt
constexpr double kHighlandConstGeV = 0.0136;               // Lynch-Dahl / ACTS Highland [GeV]
constexpr double kHighlandLogCoeff = 0.038;                // Lynch-Dahl / ACTS log coeff

// FASERNU-04 exact station centers in physical FASER frame F [mm]
constexpr double kZ_IFT = -1860.15;
constexpr double kZ_S1 = 47.40;
constexpr double kZ_S2 = 1237.40;
constexpr double kZ_S3 = 2427.40;
constexpr double kL3StM = 2.38000;                         // (kZ_S3 - kZ_S1) / 1000 [m]
constexpr double kL4StM = 4.28755;                         // (kZ_S3 - kZ_IFT) / 1000 [m]
constexpr double kZRef3St = -10.0;                         // Clean air-gap 3-st ref plane [mm]
constexpr double kZRef4St = -1915.0;                       // Clean air-gap 4-st ref plane [mm]
constexpr double kZPbCenter = -1694.65;                    // Veto 100 mm Pb center [mm]
constexpr double kPbThicknessMm = 100.0;                   // Veto Pb thickness [mm]

// Variational finite-difference step sizes (roadmap/09_gluckstern_resolution_plan.md §1.4)
constexpr double kDiffStepPosMm = 1.0e-3;
constexpr double kDiffStepSlope = 1.0e-6;

inline double muonBeta(double pGeV) {
  const double e = std::sqrt(pGeV * pGeV + kMuonMassGeV * kMuonMassGeV);
  return (e > 0.0) ? (pGeV / e) : 1.0;
}

// Exact ACTS v32.0.2 computeMultipleScatteringTheta0 (verified against libActsCore.so)
// theta0 = (0.0136 / (beta * p)) * |q| * sqrt(t/X0) * max(1 + 0.038 * ln(t * q^2 / (X0 * beta^2)), 0)
inline double actsHighlandTheta0(double xOverX0, double pGeV, double absQ = 1.0) {
  if (xOverX0 <= 0.0 || pGeV <= 0.0 || absQ <= 0.0) return 0.0;
  const double beta = muonBeta(pGeV);
  const double beta2 = beta * beta;
  const double q2 = absQ * absQ;
  const double arg = (xOverX0 * q2) / beta2;
  if (arg <= 0.0) return 0.0;
  const double logFactor = std::max(1.0 + kHighlandLogCoeff * std::log(arg), 0.0);
  return (kHighlandConstGeV / (beta * pGeV)) * absQ * std::sqrt(xOverX0) * logFactor;
}

// Lynch-Dahl additive sub-slice scattering RMS using block-level log factor X_eff
// Eliminates thin-slice log non-additivity bias: sum_k theta0_k^2 == theta0(X_eff)^2
inline double g4BlockSliceTheta0(double sliceXOverX0, double blockXOverX0,
                                 double pGeV, double absQ = 1.0) {
  if (sliceXOverX0 <= 0.0 || blockXOverX0 <= 0.0 || pGeV <= 0.0 || absQ <= 0.0) return 0.0;
  const double beta = muonBeta(pGeV);
  const double beta2 = beta * beta;
  const double q2 = absQ * absQ;
  const double arg = (blockXOverX0 * q2) / beta2;
  if (arg <= 0.0) return 0.0;
  const double logFactor = std::max(1.0 + kHighlandLogCoeff * std::log(arg), 0.0);
  return (kHighlandConstGeV / (beta * pGeV)) * absQ * std::sqrt(sliceXOverX0) * logFactor;
}

inline double glucksternAExact(int M) {
  if (M < 3) return std::numeric_limits<double>::quiet_NaN();
  const double m = static_cast<double>(M);
  const double nm = m - 1.0;
  return 720.0 * nm * nm * nm / ((m - 2.0) * m * (m + 1.0) * (m + 2.0));
}

// ============================================================================
// 2. Minimal Self-Contained JSON Parser & File Loader (.json and .json.gz)
// ============================================================================
struct JsonValue {
  enum class Type { Null, Bool, Number, String, Array, Object };
  Type type{Type::Null};
  bool b{false};
  double num{0.0};
  std::string str;
  std::vector<JsonValue> arr;
  std::map<std::string, JsonValue> obj;

  bool isNull() const { return type == Type::Null; }
  bool isObject() const { return type == Type::Object; }
  bool isArray() const { return type == Type::Array; }
  bool isNumber() const { return type == Type::Number; }
  bool isString() const { return type == Type::String; }

  bool has(const std::string& key) const {
    return type == Type::Object && obj.find(key) != obj.end();
  }
  const JsonValue& at(const std::string& key) const {
    auto it = obj.find(key);
    if (it == obj.end()) {
      throw std::runtime_error("JSON key not found: " + key);
    }
    return it->second;
  }
  double asDouble(double defVal = 0.0) const {
    if (type == Type::Number) return num;
    if (type == Type::Bool) return b ? 1.0 : 0.0;
    return defVal;
  }
  int asInt(int defVal = 0) const {
    if (type == Type::Number) return static_cast<int>(std::llround(num));
    return defVal;
  }
};

class JsonParser {
 public:
  explicit JsonParser(const std::string& src) : s_(src), n_(src.size()) {}

  JsonValue parse() {
    skipWs();
    JsonValue v = parseValue();
    skipWs();
    return v;
  }

 private:
  const std::string& s_;
  std::size_t n_{0};
  std::size_t pos_{0};

  void skipWs() {
    while (pos_ < n_ && std::isspace(static_cast<unsigned char>(s_[pos_]))) {
      ++pos_;
    }
  }

  char peek() const {
    return (pos_ < n_) ? s_[pos_] : '\0';
  }

  JsonValue parseValue() {
    skipWs();
    if (pos_ >= n_) throw std::runtime_error("Unexpected end of JSON input");
    const char c = s_[pos_];
    if (c == '{') return parseObject();
    if (c == '[') return parseArray();
    if (c == '"') {
      JsonValue v;
      v.type = JsonValue::Type::String;
      v.str = parseString();
      return v;
    }
    if (c == 't') {
      expectLiteral("true");
      JsonValue v;
      v.type = JsonValue::Type::Bool;
      v.b = true;
      return v;
    }
    if (c == 'f') {
      expectLiteral("false");
      JsonValue v;
      v.type = JsonValue::Type::Bool;
      v.b = false;
      return v;
    }
    if (c == 'n') {
      expectLiteral("null");
      return JsonValue{};
    }
    if (c == '-' || (c >= '0' && c <= '9')) {
      return parseNumber();
    }
    throw std::runtime_error(std::string("Unexpected JSON token at pos ") +
                             std::to_string(pos_) + ": '" + c + "'");
  }

  void expectLiteral(const char* lit) {
    const std::size_t len = std::strlen(lit);
    if (pos_ + len > n_ || s_.compare(pos_, len, lit) != 0) {
      throw std::runtime_error(std::string("Expected JSON literal: ") + lit);
    }
    pos_ += len;
  }

  std::string parseString() {
    if (s_[pos_] != '"') throw std::runtime_error("Expected '\"'");
    ++pos_;
    std::string out;
    while (pos_ < n_) {
      const char c = s_[pos_++];
      if (c == '"') return out;
      if (c == '\\') {
        if (pos_ >= n_) throw std::runtime_error("Unterminated string escape");
        const char e = s_[pos_++];
        switch (e) {
          case '"': out.push_back('"'); break;
          case '\\': out.push_back('\\'); break;
          case '/': out.push_back('/'); break;
          case 'b': out.push_back('\b'); break;
          case 'f': out.push_back('\f'); break;
          case 'n': out.push_back('\n'); break;
          case 'r': out.push_back('\r'); break;
          case 't': out.push_back('\t'); break;
          case 'u': {
            if (pos_ + 4 > n_) throw std::runtime_error("Invalid \\u escape");
            pos_ += 4;
            out.push_back('?');
            break;
          }
          default: out.push_back(e); break;
        }
      } else {
        out.push_back(c);
      }
    }
    throw std::runtime_error("Unterminated JSON string");
  }

  JsonValue parseNumber() {
    const char* start = s_.c_str() + pos_;
    char* endPtr = nullptr;
    const double val = std::strtod(start, &endPtr);
    if (endPtr == start) {
      throw std::runtime_error("Invalid JSON number at pos " + std::to_string(pos_));
    }
    pos_ = static_cast<std::size_t>(endPtr - s_.c_str());
    JsonValue v;
    v.type = JsonValue::Type::Number;
    v.num = val;
    return v;
  }

  JsonValue parseArray() {
    ++pos_;  // '['
    JsonValue v;
    v.type = JsonValue::Type::Array;
    skipWs();
    if (peek() == ']') {
      ++pos_;
      return v;
    }
    while (true) {
      skipWs();
      v.arr.push_back(parseValue());
      skipWs();
      const char c = peek();
      if (c == ',') {
        ++pos_;
      } else if (c == ']') {
        ++pos_;
        break;
      } else {
        throw std::runtime_error("Expected ',' or ']' in JSON array");
      }
    }
    return v;
  }

  JsonValue parseObject() {
    ++pos_;  // '{'
    JsonValue v;
    v.type = JsonValue::Type::Object;
    skipWs();
    if (peek() == '}') {
      ++pos_;
      return v;
    }
    while (true) {
      skipWs();
      if (peek() != '"') throw std::runtime_error("Expected object key string");
      std::string key = parseString();
      skipWs();
      if (peek() != ':') throw std::runtime_error("Expected ':' after object key");
      ++pos_;
      v.obj.emplace(std::move(key), parseValue());
      skipWs();
      const char c = peek();
      if (c == ',') {
        ++pos_;
      } else if (c == '}') {
        ++pos_;
        break;
      } else {
        throw std::runtime_error("Expected ',' or '}' in JSON object");
      }
    }
    return v;
  }
};

std::string shellQuoteSingle(const std::string& path) {
  std::string out = "'";
  for (char c : path) {
    if (c == '\'') {
      out += "'\\''";
    } else {
      out.push_back(c);
    }
  }
  out.push_back('\'');
  return out;
}

std::string readTextOrGzip(const std::string& path) {
  const bool isGz = (path.size() >= 3 && path.compare(path.size() - 3, 3, ".gz") == 0);
  if (!isGz) {
    std::ifstream ifs(path);
    if (!ifs) throw std::runtime_error("Cannot open file: " + path);
    std::ostringstream oss;
    oss << ifs.rdbuf();
    return oss.str();
  }
  const std::string cmd = "gzip -dc " + shellQuoteSingle(path);
  FILE* pipe = popen(cmd.c_str(), "r");
  if (!pipe) throw std::runtime_error("Failed to open gzip pipe for: " + path);
  std::string content;
  char buf[65536];
  while (true) {
    const std::size_t nRead = std::fread(buf, 1, sizeof(buf), pipe);
    if (nRead > 0) content.append(buf, nRead);
    if (nRead < sizeof(buf)) {
      if (std::ferror(pipe)) {
        pclose(pipe);
        throw std::runtime_error("Read error on gzip pipe for: " + path);
      }
      break;
    }
  }
  const int rc = pclose(pipe);
  if (rc != 0) {
    throw std::runtime_error("gzip -dc failed (rc=" + std::to_string(rc) + ") for: " + path);
  }
  return content;
}

JsonValue loadJsonFile(const std::string& path) {
  const std::string txt = readTextOrGzip(path);
  JsonParser parser(txt);
  return parser.parse();
}

// ============================================================================
// 3. Self-Contained Linear Algebra (Vec3, Mat4, Dynamic SPD Equilibrated Solver)
// ============================================================================
struct Vec3 {
  double x{0.0}, y{0.0}, z{0.0};
  Vec3 operator+(const Vec3& o) const { return {x + o.x, y + o.y, z + o.z}; }
  Vec3 operator-(const Vec3& o) const { return {x - o.x, y - o.y, z - o.z}; }
  Vec3 operator*(double s) const { return {x * s, y * s, z * s}; }
  double norm() const { return std::sqrt(x * x + y * y + z * z); }
  Vec3 unit() const {
    const double n = norm();
    return (n > 0.0) ? Vec3{x / n, y / n, z / n} : Vec3{0.0, 0.0, 1.0};
  }
};

inline Vec3 cross(const Vec3& a, const Vec3& b) {
  return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}

using Mat4 = std::array<std::array<double, 4>, 4>;
using Mat5 = std::array<std::array<double, 5>, 5>;

Mat4 invertMat4(const Mat4& A) {
  double aug[4][8];
  for (int i = 0; i < 4; ++i) {
    for (int j = 0; j < 4; ++j) {
      aug[i][j] = A[static_cast<std::size_t>(i)][static_cast<std::size_t>(j)];
      aug[i][j + 4] = (i == j) ? 1.0 : 0.0;
    }
  }
  for (int col = 0; col < 4; ++col) {
    int piv = col;
    double best = std::abs(aug[col][col]);
    for (int r = col + 1; r < 4; ++r) {
      if (std::abs(aug[r][col]) > best) {
        best = std::abs(aug[r][col]);
        piv = r;
      }
    }
    if (best < 1e-18) {
      throw std::runtime_error("Singular 4x4 tangent matrix in invertMat4");
    }
    if (piv != col) {
      for (int c = 0; c < 8; ++c) std::swap(aug[col][c], aug[piv][c]);
    }
    const double invDiag = 1.0 / aug[col][col];
    for (int c = col; c < 8; ++c) aug[col][c] *= invDiag;
    for (int r = 0; r < 4; ++r) {
      if (r == col) continue;
      const double f = aug[r][col];
      for (int c = col; c < 8; ++c) aug[r][c] -= f * aug[col][c];
    }
  }
  Mat4 inv{};
  for (int i = 0; i < 4; ++i) {
    for (int j = 0; j < 4; ++j) {
      inv[static_cast<std::size_t>(i)][static_cast<std::size_t>(j)] = aug[i][j + 4];
    }
  }
  return inv;
}

Mat4 mulMat4(const Mat4& A, const Mat4& B) {
  Mat4 C{};
  for (int i = 0; i < 4; ++i) {
    for (int j = 0; j < 4; ++j) {
      double s = 0.0;
      for (int k = 0; k < 4; ++k) {
        s += A[static_cast<std::size_t>(i)][static_cast<std::size_t>(k)] *
             B[static_cast<std::size_t>(k)][static_cast<std::size_t>(j)];
      }
      C[static_cast<std::size_t>(i)][static_cast<std::size_t>(j)] = s;
    }
  }
  return C;
}

struct Matrix {
  std::size_t rows{0};
  std::size_t cols{0};
  std::vector<double> data;

  Matrix() = default;
  Matrix(std::size_t r, std::size_t c, double val = 0.0)
      : rows(r), cols(c), data(r * c, val) {}

  inline double& operator()(std::size_t r, std::size_t c) { return data[r * cols + c]; }
  inline double operator()(std::size_t r, std::size_t c) const { return data[r * cols + c]; }
};

// Solve symmetric positive-definite linear system A * X = B using diagonal
// equilibration followed by Cholesky (with partial-pivoting LU fallback).
bool solveSPD(const Matrix& A, const Matrix& B, Matrix& X) {
  const std::size_t n = A.rows;
  const std::size_t nrhs = B.cols;
  if (n == 0 || A.cols != n || B.rows != n) return false;

  // Diagonal equilibration D = diag(1 / sqrt(A_ii))
  std::vector<double> d(n, 1.0);
  for (std::size_t i = 0; i < n; ++i) {
    const double diag = A(i, i);
    if (!(diag > 0.0) || !std::isfinite(diag)) return false;
    d[i] = 1.0 / std::sqrt(diag);
  }

  // Scaled symmetric matrix At = D * A * D and right-hand side Bt = D * B
  Matrix L(n, n, 0.0);
  bool cholOk = true;
  for (std::size_t i = 0; i < n && cholOk; ++i) {
    for (std::size_t j = 0; j <= i; ++j) {
      double sum = A(i, j) * d[i] * d[j];
      for (std::size_t k = 0; k < j; ++k) {
        sum -= L(i, k) * L(j, k);
      }
      if (i == j) {
        if (!(sum > 1e-15)) {
          cholOk = false;
          break;
        }
        L(i, j) = std::sqrt(sum);
      } else {
        L(i, j) = sum / L(j, j);
      }
    }
  }

  X = Matrix(n, nrhs, 0.0);
  if (cholOk) {
    // Forward substitution: L * Y = D * B
    Matrix Y(n, nrhs, 0.0);
    for (std::size_t i = 0; i < n; ++i) {
      const double invLii = 1.0 / L(i, i);
      for (std::size_t rhs = 0; rhs < nrhs; ++rhs) {
        double sum = d[i] * B(i, rhs);
        for (std::size_t k = 0; k < i; ++k) {
          sum -= L(i, k) * Y(k, rhs);
        }
        Y(i, rhs) = sum * invLii;
      }
    }
    // Backward substitution: L^T * Xt = Y, then X = D * Xt
    for (std::size_t ii = n; ii > 0; --ii) {
      const std::size_t i = ii - 1;
      const double invLii = 1.0 / L(i, i);
      for (std::size_t rhs = 0; rhs < nrhs; ++rhs) {
        double sum = Y(i, rhs);
        for (std::size_t k = i + 1; k < n; ++k) {
          sum -= L(k, i) * X(k, rhs);
        }
        X(i, rhs) = sum * invLii;
      }
    }
    for (std::size_t i = 0; i < n; ++i) {
      for (std::size_t rhs = 0; rhs < nrhs; ++rhs) {
        X(i, rhs) *= d[i];
      }
    }
    return true;
  }

  // Fallback: Gaussian elimination with partial pivoting on equilibrated system
  Matrix M(n, n, 0.0);
  Matrix RHS(n, nrhs, 0.0);
  for (std::size_t i = 0; i < n; ++i) {
    for (std::size_t j = 0; j < n; ++j) M(i, j) = A(i, j) * d[i] * d[j];
    for (std::size_t r = 0; r < nrhs; ++r) RHS(i, r) = B(i, r) * d[i];
  }
  for (std::size_t col = 0; col < n; ++col) {
    std::size_t piv = col;
    double best = std::abs(M(col, col));
    for (std::size_t r = col + 1; r < n; ++r) {
      const double v = std::abs(M(r, col));
      if (v > best) {
        best = v;
        piv = r;
      }
    }
    if (!(best > 1e-15)) return false;
    if (piv != col) {
      for (std::size_t c = col; c < n; ++c) std::swap(M(col, c), M(piv, c));
      for (std::size_t r = 0; r < nrhs; ++r) std::swap(RHS(col, r), RHS(piv, r));
    }
    const double invP = 1.0 / M(col, col);
    for (std::size_t r = col + 1; r < n; ++r) {
      const double f = M(r, col) * invP;
      if (f == 0.0) continue;
      for (std::size_t c = col + 1; c < n; ++c) M(r, c) -= f * M(col, c);
      for (std::size_t k = 0; k < nrhs; ++k) RHS(r, k) -= f * RHS(col, k);
    }
  }
  for (std::size_t ii = n; ii > 0; --ii) {
    const std::size_t i = ii - 1;
    const double invD = 1.0 / M(i, i);
    for (std::size_t k = 0; k < nrhs; ++k) {
      double s = RHS(i, k);
      for (std::size_t c = i + 1; c < n; ++c) s -= M(i, c) * X(c, k);
      X(i, k) = s * invD;
    }
  }
  for (std::size_t i = 0; i < n; ++i) {
    for (std::size_t k = 0; k < nrhs; ++k) X(i, k) *= d[i];
  }
  return true;
}

bool invert5x5(const Mat5& A, Mat5& Ainv) {
  Matrix mA(5, 5), mI(5, 5), mX;
  for (std::size_t i = 0; i < 5; ++i) {
    for (std::size_t j = 0; j < 5; ++j) {
      mA(i, j) = A[i][j];
      mI(i, j) = (i == j) ? 1.0 : 0.0;
    }
  }
  if (!solveSPD(mA, mI, mX)) return false;
  for (std::size_t i = 0; i < 5; ++i) {
    for (std::size_t j = 0; j < 5; ++j) {
      Ainv[i][j] = 0.5 * (mX(i, j) + mX(j, i));
    }
  }
  return true;
}

// Exact Brownian continuous-MS C_M^{OLS} and C_M^{KF} (for L0 formulas & self-test)
std::pair<double, double> glucksternCExact(int M) {
  const std::size_t m = static_cast<std::size_t>(M);
  std::vector<double> u(m);
  for (std::size_t i = 0; i < m; ++i) {
    u[i] = static_cast<double>(i) / static_cast<double>(M - 1);
  }
  Matrix S(m, m, 0.0);
  for (std::size_t i = 0; i < m; ++i) {
    for (std::size_t j = 0; j < m; ++j) {
      const double lo = std::min(u[i], u[j]);
      const double hi = std::max(u[i], u[j]);
      S(i, j) = (lo * lo * (3.0 * hi - lo)) / 6.0;
    }
  }
  // OLS: H = [1, u, 0.5*u^2], W = (H^T H)^-1 H^T, C_OLS = (W S W^T)_{2,2}
  Matrix H(m, 3, 0.0);
  for (std::size_t i = 0; i < m; ++i) {
    H(i, 0) = 1.0;
    H(i, 1) = u[i];
    H(i, 2) = 0.5 * u[i] * u[i];
  }
  Matrix HtH(3, 3, 0.0);
  for (std::size_t a = 0; a < 3; ++a) {
    for (std::size_t b = 0; b < 3; ++b) {
      double s = 0.0;
      for (std::size_t i = 0; i < m; ++i) s += H(i, a) * H(i, b);
      HtH(a, b) = s;
    }
  }
  Matrix I3(3, 3, 0.0);
  I3(0, 0) = I3(1, 1) = I3(2, 2) = 1.0;
  Matrix HtHinv;
  solveSPD(HtH, I3, HtHinv);
  // Row 2 of W = row 2 of HtHinv * H^T
  std::vector<double> w2(m, 0.0);
  for (std::size_t i = 0; i < m; ++i) {
    w2[i] = HtHinv(2, 0) * H(i, 0) + HtHinv(2, 1) * H(i, 1) + HtHinv(2, 2) * H(i, 2);
  }
  double cOls = 0.0;
  for (std::size_t i = 0; i < m; ++i) {
    for (std::size_t j = 0; j < m; ++j) {
      cOls += w2[i] * S(i, j) * w2[j];
    }
  }
  // KF / BLUE: shift to relative coordinates j=1..M-1
  const std::size_t mr = m - 1;
  Matrix St(mr, mr, 0.0);
  Matrix Ht(mr, 2, 0.0);
  for (std::size_t i = 0; i < mr; ++i) {
    Ht(i, 0) = u[i + 1];
    Ht(i, 1) = 0.5 * u[i + 1] * u[i + 1];
    for (std::size_t j = 0; j < mr; ++j) St(i, j) = S(i + 1, j + 1);
  }
  Matrix StInvHt;
  solveSPD(St, Ht, StInvHt);
  double info00 = 0.0, info01 = 0.0, info11 = 0.0;
  for (std::size_t i = 0; i < mr; ++i) {
    info00 += Ht(i, 0) * StInvHt(i, 0);
    info01 += Ht(i, 0) * StInvHt(i, 1);
    info11 += Ht(i, 1) * StInvHt(i, 1);
  }
  const double det = info00 * info11 - info01 * info01;
  const double cKf = info00 / det;
  return {cOls, cKf};
}

// ============================================================================
// 4. 3D Magnetic Field Table (FaserFieldTable_v2.root) & RK4 Propagator
// ============================================================================
class FaserFieldTable {
 public:
  double xmin{0}, xmax{0}, ymin{0}, ymax{0}, zmin{0}, zmax{0};
  double dx{5.0}, dy{5.0}, dz{5.0};
  double bscaleTesla{1e-4};  // bscale [kT] * 1000 -> [T]
  int nx{0}, ny{0}, nz{0};
  std::vector<short> fx, fy, fz;
  bool loaded{false};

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
    t->SetBranchStatus("*", 0);
    for (const char* b : {"id", "xmin", "xmax", "ymin", "ymax", "zmin", "zmax",
                          "bscale", "nmeshx", "nmeshy", "nmeshz", "nfield"}) {
      t->SetBranchStatus(b, 1);
    }
    t->GetEntry(0);

    if (nx < 2 || ny < 2 || nz < 2 || nfield != nx * ny * nz) {
      throw std::runtime_error("Invalid BFieldMap mesh dimensions");
    }
    fx.resize(static_cast<std::size_t>(nfield));
    fy.resize(static_cast<std::size_t>(nfield));
    fz.resize(static_cast<std::size_t>(nfield));
    std::vector<double> meshx(static_cast<std::size_t>(nx));
    std::vector<double> meshy(static_cast<std::size_t>(ny));
    std::vector<double> meshz(static_cast<std::size_t>(nz));

    t->SetBranchStatus("*", 1);
    t->SetBranchAddress("meshx", meshx.data());
    t->SetBranchAddress("meshy", meshy.data());
    t->SetBranchAddress("meshz", meshz.data());
    t->SetBranchAddress("fieldx", fx.data());
    t->SetBranchAddress("fieldy", fy.data());
    t->SetBranchAddress("fieldz", fz.data());
    t->GetEntry(0);

    bscaleTesla = bscale * 1000.0;  // kT -> T
    dx = (xmax - xmin) / static_cast<double>(nx - 1);
    dy = (ymax - ymin) / static_cast<double>(ny - 1);
    dz = (zmax - zmin) / static_cast<double>(nz - 1);
    loaded = true;
  }

  // Exact trilinear interpolation in physical FASER frame F [mm] -> B [Tesla]
  // Layout matches FaserFieldMap.cxx:158 & rk4_field_reference.cpp (z fastest, then y, then x).
  inline Vec3 getField(const Vec3& p) const {
    if (!loaded || p.x < xmin || p.x > xmax || p.y < ymin || p.y > ymax ||
        p.z < zmin || p.z > zmax) {
      return {0.0, 0.0, 0.0};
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

    const double tx = ux - static_cast<double>(ix);
    const double ty = uy - static_cast<double>(iy);
    const double tz = uz - static_cast<double>(iz);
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

struct RayState {
  Vec3 r;  // physical FASER frame F [mm]
  Vec3 u;  // unit tangent direction
};

inline RayState stateFromParams(double x0, double tx, double y0, double ty, double z0) {
  const double invNorm = 1.0 / std::sqrt(1.0 + tx * tx + ty * ty);
  return {{x0, y0, z0}, {tx * invNorm, ty * invNorm, invNorm}};
}

// 4th-order Runge-Kutta Lorentz step: dr/ds = u, du/ds = kappaMm * (u x B)
// where kappaMm = (q / p [GeV^-1]) * c_B * 1e-3 [T^-1 mm^-1]
template <typename FieldFn>
inline void rk4Step(RayState& st, double ds, double kappaMm, const FieldFn& fieldFn) {
  auto deriv = [&](const Vec3& r, const Vec3& u) -> std::pair<Vec3, Vec3> {
    const Vec3 B = fieldFn(r);
    return {u, cross(u, B) * kappaMm};
  };
  const auto [k1r, k1u] = deriv(st.r, st.u);
  const auto [k2r, k2u] = deriv(st.r + k1r * (0.5 * ds), (st.u + k1u * (0.5 * ds)).unit());
  const auto [k3r, k3u] = deriv(st.r + k2r * (0.5 * ds), (st.u + k2u * (0.5 * ds)).unit());
  const auto [k4r, k4u] = deriv(st.r + k3r * ds, (st.u + k3u * ds).unit());

  st.r = st.r + (k1r + k2r * 2.0 + k3r * 2.0 + k4r) * (ds / 6.0);
  st.u = (st.u + (k1u + k2u * 2.0 + k3u * 2.0 + k4u) * (ds / 6.0)).unit();
}

// Propagate a single RayState to target zTarget [mm]
template <typename FieldFn>
RayState propagateRK4ToZ(const RayState& st0, double zTarget, double kappaGeVinv,
                         const FieldFn& fieldFn, double hMm = 0.5) {
  const double kappaMm = kappaGeVinv * kCodataGeVPerTmm;
  RayState st = st0;
  const double dirSign = (zTarget >= st.r.z) ? 1.0 : -1.0;
  int guard = 0;
  while (guard++ < 300000) {
    const double dzRem = zTarget - st.r.z;
    if (std::abs(dzRem) < 1e-11) break;
    const double uzSafe = (std::abs(st.u.z) > 1e-6) ? st.u.z : 1e-6;
    const double dsEst = dzRem / uzSafe;
    if (std::abs(dsEst) <= hMm) {
      for (int it = 0; it < 6; ++it) {
        const double dz = zTarget - st.r.z;
        if (std::abs(dz) < 1e-11) break;
        rk4Step(st, dz / st.u.z, kappaMm, fieldFn);
      }
      break;
    }
    rk4Step(st, dirSign * hMm, kappaMm, fieldFn);
  }
  return st;
}

// Propagate smoothly through a sorted ascending vector of zPlanes in one sweep
template <typename FieldFn>
std::vector<RayState> propagateRK4MultiZ(const RayState& st0,
                                         const std::vector<double>& sortedZPlanes,
                                         double kappaGeVinv,
                                         const FieldFn& fieldFn,
                                         double hMm = 0.5) {
  std::vector<RayState> out;
  out.resize(sortedZPlanes.size());
  RayState cur = st0;
  for (std::size_t i = 0; i < sortedZPlanes.size(); ++i) {
    cur = propagateRK4ToZ(cur, sortedZPlanes[i], kappaGeVinv, fieldFn, hMm);
    out[i] = cur;
  }
  return out;
}

// Paraxial double-integral G(z) = int_{zRef}^{z} (z - t) * Bx(x0, y0, t) dt [T * mm^2]
template <typename FieldFn>
std::vector<double> computeParaxialGmm2(double zRef, const std::vector<double>& sortedZ,
                                        double x0, double y0, const FieldFn& fieldFn,
                                        double stepMm = 0.25) {
  std::vector<double> gOut(sortedZ.size(), 0.0);
  if (sortedZ.empty()) return gOut;
  double curZ = zRef;
  double intB = 0.0;   // int_{zRef}^{z} Bx(t) dt [T * mm]
  double intTB = 0.0;  // int_{zRef}^{z} t * Bx(t) dt [T * mm^2]
  for (std::size_t i = 0; i < sortedZ.size(); ++i) {
    const double zT = sortedZ[i];
    const double span = zT - curZ;
    if (std::abs(span) > 1e-12) {
      const int nSteps = std::max(2, static_cast<int>(std::ceil(std::abs(span) / stepMm)));
      const double dz = span / static_cast<double>(nSteps);
      for (int s = 0; s < nSteps; ++s) {
        const double za = curZ + static_cast<double>(s) * dz;
        const double zb = za + dz;
        const double zm = 0.5 * (za + zb);
        const double ba = fieldFn({x0, y0, za}).x;
        const double bm = fieldFn({x0, y0, zm}).x;
        const double bb = fieldFn({x0, y0, zb}).x;
        intB += (dz / 6.0) * (ba + 4.0 * bm + bb);
        intTB += (dz / 6.0) * (za * ba + 4.0 * zm * bm + zb * bb);
      }
      curZ = zT;
    }
    gOut[i] = zT * intB - intTB;
  }
  return gOut;
}

// Green's tent-kernel effective dipole field B_eff [T] over [z1, z3] (3-station)
template <typename FieldFn>
double greenTentBeff3St(double x0, double y0, const FieldFn& fieldFn, double stepMm = 0.25) {
  const double L = kZ_S3 - kZ_S1;
  const int nSteps = std::max(10, static_cast<int>(std::llround(L / stepMm)));
  const double dz = L / static_cast<double>(nSteps);
  double sum = 0.0;
  for (int i = 0; i <= nSteps; ++i) {
    const double z = kZ_S1 + static_cast<double>(i) * dz;
    const double w = std::min(z - kZ_S1, kZ_S3 - z);
    const double bx = std::abs(fieldFn({x0, y0, z}).x);
    const double wt = (i == 0 || i == nSteps) ? 0.5 : 1.0;
    sum += wt * w * bx * dz;
  }
  return (4.0 * sum) / (L * L);
}

// ============================================================================
// 5. Geometry, ACTS Material Map, and G4 Raytrace Loaders
// ============================================================================
struct WaferInfo {
  int station{0};
  int layer{0};
  int row{0};
  int module{0};
  int side{0};
  int volume_id{0};
  int layer_id{0};
  int sensitive_id{0};
  Vec3 center_F;
  Vec3 phiAxis_F;
  Vec3 etaAxis_F;
  Vec3 normal_F;
  double stereo_angle_rad{0.0};
  double x_min_F{-120.0};
  double x_max_F{120.0};
  double y_min_F{-120.0};
  double y_max_F{120.0};
};

inline std::uint64_t makeGeoKey(int vol, int lay, int sens) {
  return (static_cast<std::uint64_t>(vol & 0xFFFF) << 32) |
         (static_cast<std::uint64_t>(lay & 0xFFFF) << 16) |
         static_cast<std::uint64_t>(sens & 0xFFFF);
}

class WaferGeometry {
 public:
  std::vector<WaferInfo> wafers;
  std::unordered_map<std::uint64_t, std::size_t> byGeoId;
  bool loaded{false};

  void load(const std::string& path) {
    JsonValue root = loadJsonFile(path);
    const auto& arr = root.at("wafers").arr;
    wafers.clear();
    byGeoId.clear();
    wafers.reserve(arr.size());
    for (const auto& wj : arr) {
      WaferInfo w;
      w.station = wj.at("station").asInt();
      w.layer = wj.at("layer").asInt();
      w.row = wj.at("row").asInt();
      w.module = wj.at("module").asInt();
      w.side = wj.at("side").asInt();
      w.volume_id = wj.at("volume_id").asInt();
      w.layer_id = wj.at("layer_id").asInt();
      w.sensitive_id = wj.at("sensitive_id").asInt();
      const auto& c = wj.at("center_F_mm").arr;
      const auto& p = wj.at("phiAxis_F").arr;
      const auto& e = wj.at("etaAxis_F").arr;
      const auto& n = wj.at("normal_F").arr;
      w.center_F = {c[0].asDouble(), c[1].asDouble(), c[2].asDouble()};
      w.phiAxis_F = Vec3{p[0].asDouble(), p[1].asDouble(), p[2].asDouble()}.unit();
      w.etaAxis_F = Vec3{e[0].asDouble(), e[1].asDouble(), e[2].asDouble()}.unit();
      w.normal_F = Vec3{n[0].asDouble(), n[1].asDouble(), n[2].asDouble()}.unit();
      w.stereo_angle_rad = wj.at("stereo_angle_rad").asDouble();
      if (wj.has("x_bounds_F_mm") && wj.at("x_bounds_F_mm").arr.size() >= 2) {
        w.x_min_F = wj.at("x_bounds_F_mm").arr[0].asDouble();
        w.x_max_F = wj.at("x_bounds_F_mm").arr[1].asDouble();
      }
      if (wj.has("y_bounds_F_mm") && wj.at("y_bounds_F_mm").arr.size() >= 2) {
        w.y_min_F = wj.at("y_bounds_F_mm").arr[0].asDouble();
        w.y_max_F = wj.at("y_bounds_F_mm").arr[1].asDouble();
      }
      const std::size_t idx = wafers.size();
      wafers.push_back(w);
      byGeoId[makeGeoKey(w.volume_id, w.layer_id, w.sensitive_id)] = idx;
    }
    loaded = !wafers.empty();
  }

  // Fallback exact nominal FASERNU-04 18/24 wafer z-stack (used only if M1 JSON not supplied)
  static std::vector<WaferInfo> buildNominalWafers(bool fourStation) {
    const std::vector<std::pair<int, double>> stationCenters =
        fourStation ? std::vector<std::pair<int, double>>{{0, kZ_IFT}, {1, kZ_S1}, {2, kZ_S2}, {3, kZ_S3}}
                    : std::vector<std::pair<int, double>>{{1, kZ_S1}, {2, kZ_S2}, {3, kZ_S3}};
    // Standard 3 layers at {-31.5, 0.0, +31.5} mm around station center, +/- 2.25 mm stereo sides
    const std::array<double, 3> layOff = {-31.5, 0.0, +31.5};
    const std::array<double, 2> sideOff = {-2.25, +2.25};
    std::vector<WaferInfo> out;
    int sensCounter = 1;
    for (const auto& [st, zc] : stationCenters) {
      for (int lay = 0; lay < 3; ++lay) {
        for (int side = 0; side < 2; ++side) {
          WaferInfo w;
          w.station = st;
          w.layer = lay;
          w.side = side;
          w.volume_id = (st == 0) ? 2 : (23 + 2 * st);
          w.layer_id = 2 + 2 * lay;
          w.sensitive_id = sensCounter++;
          const double alpha = (side == 0) ? +kStereoAngleRad : -kStereoAngleRad;
          w.center_F = {0.0, 0.0, zc + layOff[static_cast<std::size_t>(lay)] +
                                      sideOff[static_cast<std::size_t>(side)]};
          w.phiAxis_F = {std::sin(alpha), std::cos(alpha), 0.0};
          w.etaAxis_F = {std::cos(alpha), -std::sin(alpha), 0.0};
          w.normal_F = {0.0, 0.0, 1.0};
          w.stereo_angle_rad = alpha;
          out.push_back(w);
        }
      }
    }
    return out;
  }

  // Select wafers intersected by a nominal ray (x0, y0) in frame F.
  // If deduplicatePerSide=true, picks at most one wafer per (station, layer, side)
  // (closest center to ray) for clean 18/24-wafer evaluation; otherwise keeps overlaps.
  std::vector<WaferInfo> selectWafersForRay(double x0, double y0, bool fourStation,
                                            bool deduplicatePerSide = true) const {
    if (!loaded) return buildNominalWafers(fourStation);
    std::vector<WaferInfo> hits;
    for (const auto& w : wafers) {
      if (!fourStation && w.station == 0) continue;
      if (x0 >= w.x_min_F && x0 <= w.x_max_F && y0 >= w.y_min_F && y0 <= w.y_max_F) {
        hits.push_back(w);
      }
    }
    if (deduplicatePerSide) {
      // Group by (station, layer, side) and keep wafer whose center is closest to (x0, y0)
      std::map<std::tuple<int, int, int>, WaferInfo> best;
      std::map<std::tuple<int, int, int>, double> bestDist2;
      for (const auto& w : hits) {
        const auto key = std::make_tuple(w.station, w.layer, w.side);
        const double dx = w.center_F.x - x0;
        const double dy = w.center_F.y - y0;
        const double d2 = dx * dx + dy * dy;
        auto it = bestDist2.find(key);
        if (it == bestDist2.end() || d2 < it->second) {
          bestDist2[key] = d2;
          best[key] = w;
        }
      }
      hits.clear();
      for (const auto& kv : best) hits.push_back(kv.second);
    }
    // If ray misses one side (e.g. tiny inter-wafer gap), fill missing (station,layer,side)
    // with nearest wafer in that plane so canonical grid rays always have clean coverage.
    if (deduplicatePerSide) {
      std::map<std::tuple<int, int, int>, bool> have;
      for (const auto& w : hits) have[{w.station, w.layer, w.side}] = true;
      const int stMin = fourStation ? 0 : 1;
      for (int st = stMin; st <= 3; ++st) {
        for (int lay = 0; lay < 3; ++lay) {
          for (int side = 0; side < 2; ++side) {
            if (have[{st, lay, side}]) continue;
            double bestD2 = std::numeric_limits<double>::infinity();
            const WaferInfo* bestW = nullptr;
            for (const auto& w : wafers) {
              if (w.station == st && w.layer == lay && w.side == side) {
                const double dx = w.center_F.x - x0;
                const double dy = w.center_F.y - y0;
                const double d2 = dx * dx + dy * dy;
                if (d2 < bestD2) {
                  bestD2 = d2;
                  bestW = &w;
                }
              }
            }
            if (bestW) hits.push_back(*bestW);
          }
        }
      }
    }
    std::sort(hits.begin(), hits.end(),
              [](const WaferInfo& a, const WaferInfo& b) { return a.center_F.z < b.center_F.z; });
    return hits;
  }
};

// Exact geometric identifiability gate for a 5-parameter 3D stereo magnetic-spectrometer
// track theta = (x0, tx, y0, ty, kappa):
//   1. At least 5 wafers, >= 2 distinct tracker stations, and z_span >= 200 mm
//      (rejects single-station zero-field / fringe-only stubs lacking a dipole lever arm).
//   2. At least 2 distinct z-planes (> 1 mm apart) with +stereo (phiAxis_F.x > +1e-4) AND
//      >= 2 distinct z-planes with -stereo (phiAxis_F.x < -1e-4); with <= 1 plane of either
//      orientation, (x0, tx) has an exact 1D nullspace in a pure dipole field B_x(z).
//   3. Station-wise affine rank bound: inside each field-free station s, +stereo hits span
//      at most 2 linear DoF (offset, slope) and -stereo hits span at most 2 linear DoF, so
//      sum_s (min(n_{s,+z}, 2) + min(n_{s,-z}, 2)) >= 5 is necessary for rank(H) == 5.
bool hasIdentifiableStereoTopology(const std::vector<WaferInfo>& wafers) {
  if (wafers.size() < 5) return false;

  auto countDistinctZ = [](std::vector<double>& zs) -> int {
    if (zs.empty()) return 0;
    std::sort(zs.begin(), zs.end());
    int cnt = 1;
    double last = zs[0];
    for (std::size_t i = 1; i < zs.size(); ++i) {
      if (zs[i] - last > 1.0) {
        ++cnt;
        last = zs[i];
      }
    }
    return cnt;
  };

  double zMin = wafers[0].center_F.z;
  double zMax = wafers[0].center_F.z;
  std::vector<double> allPosZ;
  std::vector<double> allNegZ;
  allPosZ.reserve(wafers.size());
  allNegZ.reserve(wafers.size());
  std::map<int, std::pair<std::vector<double>, std::vector<double>>> byStation;

  for (const auto& w : wafers) {
    const double z = w.center_F.z;
    zMin = std::min(zMin, z);
    zMax = std::max(zMax, z);
    auto& stPair = byStation[w.station];
    if (w.phiAxis_F.x > 1.0e-4) {
      allPosZ.push_back(z);
      stPair.first.push_back(z);
    } else if (w.phiAxis_F.x < -1.0e-4) {
      allNegZ.push_back(z);
      stPair.second.push_back(z);
    }
  }

  if (byStation.size() < 2 || (zMax - zMin) < 200.0) return false;
  if (countDistinctZ(allPosZ) < 2 || countDistinctZ(allNegZ) < 2) return false;

  int maxAffineRank = 0;
  for (auto& kv : byStation) {
    maxAffineRank += std::min(countDistinctZ(kv.second.first), 2) +
                     std::min(countDistinctZ(kv.second.second), 2);
  }
  return maxAffineRank >= 5;
}

struct ActsSurfaceLayer {
  int volume{0};
  int layer{0};
  int approach{0};
  int sensitive{0};
  bool isPassive{false};
  bool swapXY{false};
  double maxTOverX0{0.0};
  double z_F_mm{0.0};
  bool isRotated{true};
  std::array<double, 9> rotRowMajor{1, 0, 0, 0, 1, 0, 0, 0, 1};
  std::array<double, 3> trans{0, 0, 0};
  int nBinsX{0};
  int nBinsY{0};
  double minX{0.0}, maxX{0.0};
  double minY{0.0}, maxY{0.0};
  // data[iy * nBinsX + ix] = t_over_X0 (thickness_mm / X0_mm)
  std::vector<double> tOverX0;

  // Lookup t/X0 at physical FASER point r_F = (x_F, y_F, z_F) using exact ACTS row-major decoder
  double lookupTOverX0(double xF, double yF, double zF) const {
    if (nBinsX <= 0 || nBinsY <= 0) return 0.0;
    double gx = xF, gy = yF, gz = zF;
    if (isRotated) {
      // r_A = R * r_F = (z_F, y_F, -x_F)
      gx = zF;
      gy = yF;
      gz = -xF;
    }
    const double dx = gx - trans[0];
    const double dy = gy - trans[1];
    const double dz = gz - trans[2];
    // r_loc = M^T * (r_global - t), where M is stored row-major
    const double locX = rotRowMajor[0] * dx + rotRowMajor[3] * dy + rotRowMajor[6] * dz;
    const double locY = rotRowMajor[1] * dx + rotRowMajor[4] * dy + rotRowMajor[7] * dz;
    const double c0 = swapXY ? locY : locX;
    const double c1 = swapXY ? locX : locY;

    auto binIndex = [](double val, double lo, double hi, int nBins) -> int {
      if (val <= lo) return 0;
      if (val >= hi) return nBins - 1;
      const double frac = (val - lo) / (hi - lo);
      int idx = static_cast<int>(std::floor(frac * static_cast<double>(nBins)));
      if (idx < 0) idx = 0;
      if (idx >= nBins) idx = nBins - 1;
      return idx;
    };

    const int ix = binIndex(c0, minX, maxX, nBinsX);
    const int iy = binIndex(c1, minY, maxY, nBinsY);
    return tOverX0[static_cast<std::size_t>(iy) * static_cast<std::size_t>(nBinsX) +
                   static_cast<std::size_t>(ix)];
  }
};

class ActsMaterialMap {
 public:
  std::vector<ActsSurfaceLayer> layers;  // Sorted ascending in z_F_mm
  bool loaded{false};

  std::size_t countPassiveLayers() const {
    std::size_t cnt = 0;
    for (const auto& s : layers) {
      if (s.isPassive) ++cnt;
    }
    return cnt;
  }

  void loadFromJson(const JsonValue& root) {
    const auto& entries = root.at("Surfaces").at("entries").arr;
    layers.clear();
    for (const auto& entry : entries) {
      if (!entry.isObject()) continue;
      const int vol = entry.has("volume") ? entry.at("volume").asInt() : 0;
      const int lay = entry.has("layer") ? entry.at("layer").asInt() : 0;
      const int app = entry.has("approach") ? entry.at("approach").asInt() : 0;
      const int sens = entry.has("sensitive") ? entry.at("sensitive").asInt() : 0;
      const int bnd = entry.has("boundary") ? entry.at("boundary").asInt() : 0;
      // Select the 12 active SCT/IFT approach material surfaces (app == 1) and any
      // non-zero passive material surfaces (app == 0, bnd == 0, sens >= 1, e.g. Veto A/B
      // + Pb radiator vol=4,7,9,11,14|lay=2|sen=1 in Stage 14 fixed maps).
      const bool isActiveSct =
          ((vol == 2 || vol == 25 || vol == 27 || vol == 29) &&
           (lay == 2 || lay == 4 || lay == 6) && app == 1);
      const bool isPassiveCandidate = (app == 0 && bnd == 0 && sens >= 1);
      if (!isActiveSct && !isPassiveCandidate) continue;

      if (!entry.has("value") || !entry.at("value").isObject()) continue;
      const auto& val = entry.at("value");
      if (!val.has("material") || !val.at("material").isObject()) continue;
      const auto& mat = val.at("material");
      if (!mat.has("binUtility") || !mat.at("binUtility").isObject() ||
          !mat.has("data") || !mat.at("data").isArray()) continue;
      const auto& bu = mat.at("binUtility");
      if (!bu.has("binningdata") || !bu.at("binningdata").isArray()) continue;
      const auto& bdata = bu.at("binningdata").arr;
      if (bdata.size() < 2) continue;

      ActsSurfaceLayer s;
      s.volume = vol;
      s.layer = lay;
      s.approach = app;
      s.sensitive = sens;
      s.isPassive = isPassiveCandidate;
      if (bdata[0].isObject() && bdata[0].has("value") && bdata[0].at("value").isString() &&
          bdata[0].at("value").str == "binY") {
        s.swapXY = true;
      }
      if (bu.has("transform") && bu.at("transform").isObject()) {
        const auto& trf = bu.at("transform");
        if (trf.has("rotation") && trf.at("rotation").isArray() &&
            trf.at("rotation").arr.size() == 9) {
          for (std::size_t k = 0; k < 9; ++k) {
            s.rotRowMajor[k] = trf.at("rotation").arr[k].asDouble();
          }
        }
        if (trf.has("translation") && trf.at("translation").isArray() &&
            trf.at("translation").arr.size() == 3) {
          for (std::size_t k = 0; k < 3; ++k) {
            s.trans[k] = trf.at("translation").arr[k].asDouble();
          }
        }
      }
      // Rotated map has R = [0,0,1, 0,1,0, -1,0,0] and translation = [z_F, y_F, -x_F]
      s.isRotated = (std::abs(s.rotRowMajor[2]) > 0.5);
      s.z_F_mm = s.isRotated ? s.trans[0] : s.trans[2];

      s.nBinsX = bdata[0].at("bins").asInt();
      s.minX = bdata[0].at("min").asDouble();
      s.maxX = bdata[0].at("max").asDouble();
      s.nBinsY = bdata[1].at("bins").asInt();
      s.minY = bdata[1].at("min").asDouble();
      s.maxY = bdata[1].at("max").asDouble();
      if (s.nBinsX <= 0 || s.nBinsY <= 0) continue;

      const auto& grid = mat.at("data").arr;
      s.tOverX0.assign(static_cast<std::size_t>(s.nBinsX) * static_cast<std::size_t>(s.nBinsY), 0.0);
      double maxTx0 = 0.0;
      for (int iy = 0; iy < s.nBinsY && iy < static_cast<int>(grid.size()); ++iy) {
        if (!grid[static_cast<std::size_t>(iy)].isArray()) continue;
        const auto& row = grid[static_cast<std::size_t>(iy)].arr;
        for (int ix = 0; ix < s.nBinsX && ix < static_cast<int>(row.size()); ++ix) {
          const auto& cell = row[static_cast<std::size_t>(ix)];
          if (!cell.isObject() || !cell.has("material") || !cell.at("material").isArray()) continue;
          const auto& mArr = cell.at("material").arr;
          if (mArr.empty()) continue;
          const double x0mm = mArr[0].asDouble();
          const double thickMm = cell.has("thickness") ? cell.at("thickness").asDouble() : 0.0;
          if (x0mm > 0.0 && thickMm > 0.0) {
            const double tx0 = thickMm / x0mm;
            s.tOverX0[static_cast<std::size_t>(iy) * static_cast<std::size_t>(s.nBinsX) +
                      static_cast<std::size_t>(ix)] = tx0;
            maxTx0 = std::max(maxTx0, tx0);
          }
        }
      }
      s.maxTOverX0 = maxTx0;
      // Ignore all-zero / vacuum passive placeholders (keeps legacy Stage 13 maps 100% identical)
      if (isPassiveCandidate && !(maxTx0 > 0.0)) continue;
      layers.push_back(std::move(s));
    }
    std::sort(layers.begin(), layers.end(),
              [](const ActsSurfaceLayer& a, const ActsSurfaceLayer& b) {
                if (a.z_F_mm != b.z_F_mm) return a.z_F_mm < b.z_F_mm;
                return std::tie(a.volume, a.layer, a.approach, a.sensitive) <
                       std::tie(b.volume, b.layer, b.approach, b.sensitive);
              });
    loaded = !layers.empty();
  }

  void load(const std::string& path) {
    JsonValue root = loadJsonFile(path);
    loadFromJson(root);
  }
};

struct G4MaterialSlice {
  double z_mm{0.0};
  double xOverX0{0.0};
  int blockId{0};  // 0=IFT, 1=Veto, 2=Trigger/Decay, 3=S1, 4=Air12, 5=S2, 6=Air23, 7=S3
  bool isStationCore{false};  // True for Silicon/CFRP/hybrids that vary transversely across rays
};

struct G4RaySummary {
  double x_F_mm{0.0};
  double y_F_mm{0.0};
  double r_F_mm{0.0};
  double x0_I3_ift{0.0};   // IFT station silicon+CFRP (minus Emulsion/SSteel/W upstream of -1915)
  double x0_I4_veto{0.0};
  double x0_I5_trig{0.0};
  double x0_I6_s1{0.0};
  double x0_I7_s2_and_air{0.0};
  double x0_I8_s3_and_air{0.0};
  double s1_to_s3_x0{0.0};
};

class G4MaterialModel {
 public:
  std::vector<G4MaterialSlice> axisSlices;  // Subdivided physical z-slices in [-1915, 2480] mm
  std::vector<G4RaySummary> rays;
  double axisS1CoreX0{0.0};
  double axisS2CoreX0{0.0};
  double axisS3CoreX0{0.0};
  double axisIFTCoreX0{0.0};
  double axisAir12X0{0.0};
  double axisAir23X0{0.0};
  bool loaded{false};

  static int classifyBlock(double zMid, const std::string& mat) {
    if (zMid < -1805.0) return 0;       // IFT Station 0
    if (zMid < -1580.0) return 1;       // Veto (100 mm Pb + 4x20 mm Scint + Al)
    if (zMid < -5.0) return 2;          // Upstream dipole air + Trigger
    if (zMid < 105.0) return 3;         // Station 1
    if (zMid < 1185.0) return 4;        // Central dipole air (S1 -> S2)
    if (zMid < 1295.0) return 5;        // Station 2
    if (zMid < 2375.0) return 6;        // Downstream dipole air (S2 -> S3)
    (void)mat;
    return 7;                           // Station 3
  }

  void load(const std::string& path) {
    JsonValue root = loadJsonFile(path);
    axisSlices.clear();
    rays.clear();

    // 1. Parse axis_z_profile in [-1915.0, 2480.0] mm, subdividing thick volumes
    const auto& prof = root.at("axis_z_profile").arr;
    for (const auto& step : prof) {
      const double z0 = step.at("z0_mm").asDouble();
      const double z1 = step.at("z1_mm").asDouble();
      const double x0 = step.at("X0").asDouble();
      if (x0 <= 0.0 || z1 <= -1915.0 || z0 >= 2480.0) continue;
      const double c0 = std::max(z0, -1915.0);
      const double c1 = std::min(z1, 2480.0);
      const double dzOrig = z1 - z0;
      if (dzOrig <= 0.0 || c1 <= c0) continue;
      const double frac = (c1 - c0) / dzOrig;
      const double x0Clipped = x0 * frac;
      const std::string mat = step.has("material") ? step.at("material").str : "";
      const double zMid = 0.5 * (c0 + c1);
      const int blk = classifyBlock(zMid, mat);
      const bool isCore = (mat != "Air") && (blk == 0 || blk == 3 || blk == 5 || blk == 7);

      const double dzClip = c1 - c0;
      const double maxSubMm = (blk == 1) ? 10.0 : 120.0;  // 10 mm slices in 100 mm Pb; ~100 mm in air
      const int nSub = (dzClip > maxSubMm) ? static_cast<int>(std::ceil(dzClip / maxSubMm)) : 1;
      for (int s = 0; s < nSub; ++s) {
        const double sa = c0 + (dzClip * static_cast<double>(s)) / static_cast<double>(nSub);
        const double sb = c0 + (dzClip * static_cast<double>(s + 1)) / static_cast<double>(nSub);
        G4MaterialSlice sl;
        sl.z_mm = 0.5 * (sa + sb);
        sl.xOverX0 = x0Clipped / static_cast<double>(nSub);
        sl.blockId = blk;
        sl.isStationCore = isCore;
        axisSlices.push_back(sl);
      }
    }
    std::sort(axisSlices.begin(), axisSlices.end(),
              [](const G4MaterialSlice& a, const G4MaterialSlice& b) { return a.z_mm < b.z_mm; });

    axisIFTCoreX0 = axisS1CoreX0 = axisS2CoreX0 = axisS3CoreX0 = 0.0;
    axisAir12X0 = axisAir23X0 = 0.0;
    for (const auto& sl : axisSlices) {
      if (sl.isStationCore) {
        if (sl.blockId == 0) axisIFTCoreX0 += sl.xOverX0;
        else if (sl.blockId == 3) axisS1CoreX0 += sl.xOverX0;
        else if (sl.blockId == 5) axisS2CoreX0 += sl.xOverX0;
        else if (sl.blockId == 7) axisS3CoreX0 += sl.xOverX0;
      } else {
        if (sl.blockId == 4) axisAir12X0 += sl.xOverX0;
        else if (sl.blockId == 6) axisAir23X0 += sl.xOverX0;
      }
    }

    // 2. Parse the 25 aperture rays for transverse material scaling
    const auto& rArr = root.at("rays").arr;
    for (const auto& rj : rArr) {
      G4RaySummary rs;
      rs.x_F_mm = rj.at("x_F_mm").asDouble();
      rs.y_F_mm = rj.at("y_F_mm").asDouble();
      rs.r_F_mm = rj.at("r_F_mm").asDouble();
      rs.s1_to_s3_x0 = rj.at("S1_to_S3_X0").asDouble();
      const auto& iv = rj.at("intervals");
      rs.x0_I4_veto = iv.at("I4").at("X0").asDouble();
      rs.x0_I5_trig = iv.at("I5").at("X0").asDouble();
      rs.x0_I6_s1 = iv.at("I6").at("X0").asDouble();
      rs.x0_I7_s2_and_air = iv.at("I7").at("X0").asDouble();
      rs.x0_I8_s3_and_air = iv.at("I8").at("X0").asDouble();
      // I3 contains SSteel/W upstream of -1925.68 mm; extract Silicon + CFRP for IFT station
      if (iv.has("I3") && iv.at("I3").has("materials")) {
        const auto& m3 = iv.at("I3").at("materials");
        double iftCore = 0.0;
        for (const auto& kv : m3.obj) {
          if (kv.first != "Air" && kv.first != "SSteel" && kv.first != "Wolfram" &&
              kv.first != "Emulsion" && kv.first != "Polystyrene" &&
              kv.first != "Aluminium" && kv.first != "Scintillator") {
            iftCore += kv.second.at("X0").asDouble();
          }
        }
        rs.x0_I3_ift = iftCore;
      } else {
        rs.x0_I3_ift = axisIFTCoreX0;
      }
      rays.push_back(rs);
    }
    loaded = !axisSlices.empty();
  }

  // Find nearest G4 ray summary to (xF, yF)
  const G4RaySummary* nearestRay(double xF, double yF) const {
    if (rays.empty()) return nullptr;
    const G4RaySummary* best = &rays[0];
    double bestD2 = std::numeric_limits<double>::infinity();
    for (const auto& r : rays) {
      const double dx = r.x_F_mm - xF;
      const double dy = r.y_F_mm - yF;
      const double d2 = dx * dx + dy * dy;
      if (d2 < bestD2) {
        bestD2 = d2;
        best = &r;
      }
    }
    return best;
  }

  // Build physical G4 scatterer slices (z_mm, theta0_rad) for a ray at (xF, yF)
  // using Lynch-Dahl block-level log factor to eliminate thin-slice log non-additivity bias.
  std::vector<std::pair<double, double>> buildScatterers(double xF, double yF,
                                                         double zStartMm, double zEndMm,
                                                         double pGeV, double absQ,
                                                         double pathCorr,
                                                         bool includePb = true) const {
    std::vector<std::pair<double, double>> out;
    if (!loaded) return out;
    const G4RaySummary* nr = nearestRay(xF, yF);

    // Compute per-station transverse scaling ratios relative to on-axis profile
    double scaleIFT = 1.0, scaleS1 = 1.0, scaleS2 = 1.0, scaleS3 = 1.0;
    if (nr) {
      if (axisIFTCoreX0 > 0.0 && nr->x0_I3_ift > 0.0) scaleIFT = nr->x0_I3_ift / axisIFTCoreX0;
      const double s1Air = 0.00036873;  // I6 internal air
      if (axisS1CoreX0 > 0.0) {
        scaleS1 = std::max(0.05, (nr->x0_I6_s1 - s1Air) / axisS1CoreX0);
      }
      if (axisS2CoreX0 > 0.0) {
        scaleS2 = std::max(0.05, (nr->x0_I7_s2_and_air - axisAir12X0 - s1Air) / axisS2CoreX0);
      }
      if (axisS3CoreX0 > 0.0) {
        scaleS3 = std::max(0.05, (nr->x0_I8_s3_and_air - axisAir23X0 - s1Air) / axisS3CoreX0);
      }
    }

    // First pass: accumulate block total X/X0 for Lynch-Dahl global block log factor
    std::array<double, 8> blockTotals{};
    std::vector<G4MaterialSlice> active;
    active.reserve(axisSlices.size());
    for (const auto& sl : axisSlices) {
      if (sl.z_mm <= zStartMm || sl.z_mm >= zEndMm) continue;
      if (!includePb && sl.blockId == 1) continue;
      G4MaterialSlice copy = sl;
      if (copy.isStationCore) {
        if (copy.blockId == 0) copy.xOverX0 *= scaleIFT;
        else if (copy.blockId == 3) copy.xOverX0 *= scaleS1;
        else if (copy.blockId == 5) copy.xOverX0 *= scaleS2;
        else if (copy.blockId == 7) copy.xOverX0 *= scaleS3;
      }
      copy.xOverX0 *= pathCorr;
      blockTotals[static_cast<std::size_t>(copy.blockId)] += copy.xOverX0;
      active.push_back(copy);
    }

    // For dipole air gaps (blocks 4 and 6), evaluate the Highland log factor at the
    // spectrometer total thickness X_S1_to_S3 (prevents low-X0 thin-air log suppression).
    const double specTotalX0 =
        blockTotals[3] + blockTotals[4] + blockTotals[5] + blockTotals[6] + blockTotals[7];

    out.reserve(active.size());
    for (const auto& sl : active) {
      double xEff = blockTotals[static_cast<std::size_t>(sl.blockId)];
      if (sl.blockId == 4 || sl.blockId == 6) xEff = std::max(xEff, specTotalX0);
      const double th0 = g4BlockSliceTheta0(sl.xOverX0, xEff, pGeV, absQ);
      if (th0 > 0.0) out.emplace_back(sl.z_mm, th0);
    }
    return out;
  }
};

// ============================================================================
// 6. Exact 5-Parameter 3D-Stereo Billoir, Sparse GBL, & Huber-White Solvers
// ============================================================================
struct MeasurementSpec {
  double z_mm{0.0};
  double phiAxisX{0.0};
  double phiAxisY{1.0};
  double sigma_mm{kSigmaPitchMm};
};

struct ScattererSpec {
  double z_mm{0.0};
  double theta0_rad{0.0};
};

struct LinearizedSystem {
  Matrix H;            // M x 5 design matrix (mm / theta_unit)
  Matrix J;            // M x (2K) angular propagation matrix (mm / rad)
  std::vector<double> theta0;  // K active scatterer RMS angles (rad)
  std::vector<RayState> nominalWaferStates;
};

// Compute exact 3x2 Jacobian d(tx, ty) / d(psi1, psi2) for isotropic 2D scattering
// orthogonal to unit direction u = (ux, uy, uz)
void computeScatteringSlopeJacobian(const Vec3& u, double J2x2[2][2]) {
  const double tx = u.x / u.z;
  const double ty = u.y / u.z;
  const double s2 = 1.0 + tx * tx + ty * ty;
  // Cov(dtx, dty) / theta0^2 = s2 * [[1 + tx^2, tx*ty], [tx*ty, 1 + ty^2]]
  // Exact lower-triangular Cholesky factor L such that L * L^T = Cov / theta0^2
  const double c00 = s2 * (1.0 + tx * tx);
  const double c10 = s2 * (tx * ty);
  const double c11 = s2 * (1.0 + ty * ty);
  const double l00 = std::sqrt(c00);
  const double l10 = c10 / l00;
  const double l11 = std::sqrt(std::max(0.0, c11 - l10 * l10));
  J2x2[0][0] = l00;
  J2x2[0][1] = 0.0;
  J2x2[1][0] = l10;
  J2x2[1][1] = l11;
}

// Build dual linearized systems (ACTS scatterers + G4 scatterers) in ONE shared
// 11-sweep RK4 pass across the union of wafer, ACTS, and G4 z-planes (2x faster!).
template <typename FieldFn>
std::pair<LinearizedSystem, LinearizedSystem> buildDualLinearizedSystemsRK4(
    double zRef,
    double x0, double tx0,
    double y0, double ty0,
    double kappaGeVinv,
    const std::vector<MeasurementSpec>& meas,
    const std::vector<ScattererSpec>& scatsA,
    const std::vector<ScattererSpec>& scatsB,
    const FieldFn& fieldFn,
    double hMm = 0.5) {
  LinearizedSystem sysA, sysB;
  const std::size_t M = meas.size();
  if (M < 5) return {sysA, sysB};

  double zMinMeas = meas[0].z_mm;
  double zMaxMeas = meas[0].z_mm;
  for (const auto& m : meas) {
    zMinMeas = std::min(zMinMeas, m.z_mm);
    zMaxMeas = std::max(zMaxMeas, m.z_mm);
  }

  // Strictly interior scatterers (zMinMeas < z_k < zMaxMeas): any scatterer at or upstream of
  // the first measurement only shifts (x0, tx, y0, ty) rigidly with identically zero effect on
  // curvature Fisher information, while degrading cond(V) and cond(H^T V^-1 H).
  auto filterScats = [&](const std::vector<ScattererSpec>& src) {
    std::vector<ScattererSpec> dst;
    dst.reserve(src.size());
    for (const auto& sc : src) {
      if (sc.theta0_rad > 0.0 && sc.z_mm > zMinMeas + 1e-9 && sc.z_mm < zMaxMeas - 1e-9) {
        dst.push_back(sc);
      }
    }
    return dst;
  };
  const auto activeA = filterScats(scatsA);
  const auto activeB = filterScats(scatsB);

  std::vector<double> allZ;
  allZ.reserve(M + activeA.size() + activeB.size());
  for (const auto& m : meas) allZ.push_back(m.z_mm);
  for (const auto& sc : activeA) allZ.push_back(sc.z_mm);
  for (const auto& sc : activeB) allZ.push_back(sc.z_mm);
  std::sort(allZ.begin(), allZ.end());
  std::vector<double> uniqZ;
  uniqZ.reserve(allZ.size());
  for (double z : allZ) {
    if (uniqZ.empty() || std::abs(z - uniqZ.back()) > 1e-7) uniqZ.push_back(z);
  }

  auto findPlaneIdx = [&](double z) -> std::size_t {
    auto it = std::lower_bound(uniqZ.begin(), uniqZ.end(), z);
    if (it == uniqZ.begin()) return 0;
    if (it == uniqZ.end()) return uniqZ.size() - 1;
    auto prev = std::prev(it);
    return (std::abs(*prev - z) <= std::abs(*it - z))
               ? static_cast<std::size_t>(prev - uniqZ.begin())
               : static_cast<std::size_t>(it - uniqZ.begin());
  };

  std::vector<std::size_t> measIdx(M);
  for (std::size_t i = 0; i < M; ++i) measIdx[i] = findPlaneIdx(meas[i].z_mm);

  const double dKappa = std::max(1.0e-7, 1.0e-3 * std::abs(kappaGeVinv));
  const std::array<double, 5> steps = {
      kDiffStepPosMm, kDiffStepSlope, kDiffStepPosMm, kDiffStepSlope, dKappa};

  const RayState stNom = stateFromParams(x0, tx0, y0, ty0, zRef);
  const std::vector<RayState> nomStates =
      propagateRK4MultiZ(stNom, uniqZ, kappaGeVinv, fieldFn, hMm);

  std::array<std::vector<RayState>, 5> plusStates;
  std::array<std::vector<RayState>, 5> minusStates;
  for (std::size_t a = 0; a < 5; ++a) {
    std::array<double, 5> pPlus = {x0, tx0, y0, ty0, kappaGeVinv};
    std::array<double, 5> pMinus = {x0, tx0, y0, ty0, kappaGeVinv};
    pPlus[a] += steps[a];
    pMinus[a] -= steps[a];
    plusStates[a] = propagateRK4MultiZ(
        stateFromParams(pPlus[0], pPlus[1], pPlus[2], pPlus[3], zRef),
        uniqZ, pPlus[4], fieldFn, hMm);
    minusStates[a] = propagateRK4MultiZ(
        stateFromParams(pMinus[0], pMinus[1], pMinus[2], pMinus[3], zRef),
        uniqZ, pMinus[4], fieldFn, hMm);
  }

  const std::size_t nPlanes = uniqZ.size();
  std::vector<Mat4> phiMats(nPlanes);
  for (std::size_t p = 0; p < nPlanes; ++p) {
    for (std::size_t col = 0; col < 4; ++col) {
      const RayState& sp = plusStates[col][p];
      const RayState& sm = minusStates[col][p];
      const double inv2h = 0.5 / steps[col];
      phiMats[p][0][col] = (sp.r.x - sm.r.x) * inv2h;
      phiMats[p][1][col] = (sp.u.x / sp.u.z - sm.u.x / sm.u.z) * inv2h;
      phiMats[p][2][col] = (sp.r.y - sm.r.y) * inv2h;
      phiMats[p][3][col] = (sp.u.y / sp.u.z - sm.u.y / sm.u.z) * inv2h;
    }
  }

  sysA.H = Matrix(M, 5, 0.0);
  sysA.nominalWaferStates.resize(M);
  for (std::size_t i = 0; i < M; ++i) {
    const std::size_t pi = measIdx[i];
    sysA.nominalWaferStates[i] = nomStates[pi];
    const double ex = meas[i].phiAxisX;
    const double ey = meas[i].phiAxisY;
    for (std::size_t a = 0; a < 4; ++a) {
      sysA.H(i, a) = ex * phiMats[pi][0][a] + ey * phiMats[pi][2][a];
    }
    const double inv2dk = 0.5 / steps[4];
    const double dxdk = (plusStates[4][pi].r.x - minusStates[4][pi].r.x) * inv2dk;
    const double dydk = (plusStates[4][pi].r.y - minusStates[4][pi].r.y) * inv2dk;
    sysA.H(i, 4) = ex * dxdk + ey * dydk;
  }
  sysB.H = sysA.H;
  sysB.nominalWaferStates = sysA.nominalWaferStates;

  auto fillJ = [&](const std::vector<ScattererSpec>& active, LinearizedSystem& dst) {
    const std::size_t K = active.size();
    dst.J = Matrix(M, 2 * K, 0.0);
    dst.theta0.resize(K);
    for (std::size_t k = 0; k < K; ++k) {
      dst.theta0[k] = active[k].theta0_rad;
      const std::size_t pk = findPlaneIdx(active[k].z_mm);
      const Mat4 phiKInv = invertMat4(phiMats[pk]);
      double slopeJac[2][2];
      computeScatteringSlopeJacobian(nomStates[pk].u, slopeJac);
      for (std::size_t i = 0; i < M; ++i) {
        if (meas[i].z_mm <= active[k].z_mm + 1e-9) continue;
        const std::size_t pi = measIdx[i];
        const Mat4 T = mulMat4(phiMats[pi], phiKInv);
        const double ex = meas[i].phiAxisX;
        const double ey = meas[i].phiAxisY;
        const double du_dtx = ex * T[0][1] + ey * T[2][1];
        const double du_dty = ex * T[0][3] + ey * T[2][3];
        dst.J(i, 2 * k) = du_dtx * slopeJac[0][0] + du_dty * slopeJac[1][0];
        dst.J(i, 2 * k + 1) = du_dtx * slopeJac[0][1] + du_dty * slopeJac[1][1];
      }
    }
  };
  fillJ(activeA, sysA);
  fillJ(activeB, sysB);
  return {sysA, sysB};
}

// Build exact 3D variational design matrix H and scattering transport matrix J
// via 11 RK4 sweeps (1 nominal + 10 central-difference perturbations) and exact
// 4x4 tangent-flow composition Phi(z_i <- z_k) = Phi(z_i) * Phi(z_k)^-1.
template <typename FieldFn>
LinearizedSystem buildLinearizedSystemRK4(double zRef,
                                          double x0, double tx0,
                                          double y0, double ty0,
                                          double kappaGeVinv,
                                          const std::vector<MeasurementSpec>& meas,
                                          const std::vector<ScattererSpec>& scats,
                                          const FieldFn& fieldFn,
                                          double hMm = 0.5) {
  return buildDualLinearizedSystemsRK4(
             zRef, x0, tx0, y0, ty0, kappaGeVinv, meas, scats, {}, fieldFn, hMm)
      .first;
}

// Build dense total measurement+MS covariance V = diag(sigma^2) + J * Q * J^T
Matrix buildTotalCovarianceV(const std::vector<double>& sigmaMm,
                             const Matrix& J,
                             const std::vector<double>& theta0) {
  const std::size_t M = sigmaMm.size();
  const std::size_t K = theta0.size();
  Matrix V(M, M, 0.0);
  for (std::size_t i = 0; i < M; ++i) V(i, i) = sigmaMm[i] * sigmaMm[i];
  for (std::size_t k = 0; k < K; ++k) {
    const double qk = theta0[k] * theta0[k];
    if (qk <= 0.0) continue;
    const std::size_t c0 = 2 * k;
    const std::size_t c1 = 2 * k + 1;
    for (std::size_t i = 0; i < M; ++i) {
      const double ji0 = J(i, c0);
      const double ji1 = J(i, c1);
      if (ji0 == 0.0 && ji1 == 0.0) continue;
      for (std::size_t j = i; j < M; ++j) {
        const double inc = qk * (ji0 * J(j, c0) + ji1 * J(j, c1));
        V(i, j) += inc;
        if (j != i) V(j, i) += inc;
      }
    }
  }
  return V;
}

// Solver 1: Dense Billoir Fisher CRLB: C = (H^T V^-1 H)^-1
bool solveBilloir(const Matrix& H, const Matrix& V, Mat5& covOut) {
  const std::size_t M = H.rows;
  if (M < 5 || H.cols != 5) return false;
  Matrix VinvH;
  if (!solveSPD(V, H, VinvH)) return false;
  Mat5 info{};
  for (std::size_t a = 0; a < 5; ++a) {
    for (std::size_t b = a; b < 5; ++b) {
      double s = 0.0;
      for (std::size_t i = 0; i < M; ++i) s += H(i, a) * VinvH(i, b);
      info[a][b] = s;
      info[b][a] = s;
    }
  }
  return invert5x5(info, covOut);
}

// Solver 2: Sparse General Broken Lines / Breakpoint Information Matrix (Kleinwort 2012)
// I_GBL = [H^T R^-1 H,       H^T R^-1 J          ]
//         [J^T R^-1 H,       J^T R^-1 J + Q^-1   ]
// C_GBL = [I_GBL^-1]_{0:5, 0:5}
bool solveGBL(const Matrix& H, const std::vector<double>& sigmaMm,
              const Matrix& J, const std::vector<double>& theta0,
              Mat5& covOut) {
  const std::size_t M = H.rows;
  const std::size_t K = theta0.size();
  const std::size_t N = 5 + 2 * K;
  if (M < 5 || H.cols != 5) return false;

  std::vector<double> invR(M, 0.0);
  for (std::size_t i = 0; i < M; ++i) {
    if (!(sigmaMm[i] > 0.0)) return false;
    invR[i] = 1.0 / (sigmaMm[i] * sigmaMm[i]);
  }

  Matrix I(N, N, 0.0);
  // Top-left 5x5: H^T R^-1 H
  for (std::size_t a = 0; a < 5; ++a) {
    for (std::size_t b = a; b < 5; ++b) {
      double s = 0.0;
      for (std::size_t i = 0; i < M; ++i) s += H(i, a) * invR[i] * H(i, b);
      I(a, b) = s;
      I(b, a) = s;
    }
  }
  // Off-diagonal 5 x 2K: H^T R^-1 J
  for (std::size_t a = 0; a < 5; ++a) {
    for (std::size_t c = 0; c < 2 * K; ++c) {
      double s = 0.0;
      for (std::size_t i = 0; i < M; ++i) {
        const double jic = J(i, c);
        if (jic != 0.0) s += H(i, a) * invR[i] * jic;
      }
      I(a, 5 + c) = s;
      I(5 + c, a) = s;
    }
  }
  // Bottom-right 2K x 2K: J^T R^-1 J + P_psi
  for (std::size_t c1 = 0; c1 < 2 * K; ++c1) {
    for (std::size_t c2 = c1; c2 < 2 * K; ++c2) {
      double s = 0.0;
      for (std::size_t i = 0; i < M; ++i) {
        const double a = J(i, c1);
        const double b = J(i, c2);
        if (a != 0.0 && b != 0.0) s += a * invR[i] * b;
      }
      I(5 + c1, 5 + c2) = s;
      I(5 + c2, 5 + c1) = s;
    }
  }
  for (std::size_t k = 0; k < K; ++k) {
    const double p = 1.0 / (theta0[k] * theta0[k]);
    I(5 + 2 * k, 5 + 2 * k) += p;
    I(5 + 2 * k + 1, 5 + 2 * k + 1) += p;
  }

  Matrix E5(N, 5, 0.0);
  for (std::size_t a = 0; a < 5; ++a) E5(a, a) = 1.0;
  Matrix Sol;
  if (!solveSPD(I, E5, Sol)) return false;
  for (std::size_t a = 0; a < 5; ++a) {
    for (std::size_t b = 0; b < 5; ++b) {
      covOut[a][b] = 0.5 * (Sol(a, b) + Sol(b, a));
    }
  }
  return true;
}

// Huber-White Misspecified-KF Sandwich Variance:
// W = (H^T V_KF^-1 H)^-1 H^T V_KF^-1,   C_sandwich = W * V_true * W^T
bool solveHuberWhiteSandwich(const Matrix& H, const Matrix& Vkf,
                             const Matrix& Vtrue, Mat5& covOut) {
  const std::size_t M = H.rows;
  if (M < 5 || H.cols != 5) return false;
  Matrix X;  // V_KF^-1 * H (M x 5)
  if (!solveSPD(Vkf, H, X)) return false;
  Mat5 infoKf{};
  for (std::size_t a = 0; a < 5; ++a) {
    for (std::size_t b = a; b < 5; ++b) {
      double s = 0.0;
      for (std::size_t i = 0; i < M; ++i) s += H(i, a) * X(i, b);
      infoKf[a][b] = s;
      infoKf[b][a] = s;
    }
  }
  Mat5 cKf{};
  if (!invert5x5(infoKf, cKf)) return false;

  // Wt = X * cKf (M x 5)  [so W = Wt^T]
  Matrix Wt(M, 5, 0.0);
  for (std::size_t i = 0; i < M; ++i) {
    for (std::size_t a = 0; a < 5; ++a) {
      double s = 0.0;
      for (std::size_t b = 0; b < 5; ++b) s += X(i, b) * cKf[b][a];
      Wt(i, a) = s;
    }
  }
  // Tmp = V_true * Wt (M x 5)
  Matrix Tmp(M, 5, 0.0);
  for (std::size_t i = 0; i < M; ++i) {
    for (std::size_t a = 0; a < 5; ++a) {
      double s = 0.0;
      for (std::size_t j = 0; j < M; ++j) s += Vtrue(i, j) * Wt(j, a);
      Tmp(i, a) = s;
    }
  }
  // C_sandwich = Wt^T * Tmp (5 x 5)
  for (std::size_t a = 0; a < 5; ++a) {
    for (std::size_t b = a; b < 5; ++b) {
      double s = 0.0;
      for (std::size_t i = 0; i < M; ++i) s += Wt(i, a) * Tmp(i, b);
      covOut[a][b] = s;
      covOut[b][a] = s;
    }
  }
  return true;
}

double maxRelDiffMat5(const Mat5& A, const Mat5& B) {
  double maxVal = 0.0;
  double maxDiff = 0.0;
  for (std::size_t i = 0; i < 5; ++i) {
    for (std::size_t j = 0; j < 5; ++j) {
      maxVal = std::max(maxVal, std::abs(A[i][j]));
      maxDiff = std::max(maxDiff, std::abs(A[i][j] - B[i][j]));
    }
  }
  return (maxVal > 0.0) ? (maxDiff / maxVal) : maxDiff;
}

// ============================================================================
// 7. Analytical Level-0 & Level-1 Reference Evaluators
// ============================================================================
double evalLevel0Delta(double pGeV, int M, double B_T, double L_m,
                       double XoverX0, double sigmaUm = kSigmaPitchUm) {
  const double aM = glucksternAExact(M);
  const auto [cOls, cKf] = glucksternCExact(M);
  (void)cKf;
  const double sigmaM = sigmaUm * 1e-6;
  const double dMeas = (sigmaM * pGeV / (kCodataGeVPerTm * B_T * L_m * L_m)) * std::sqrt(aM);
  const double th0 = actsHighlandTheta0(XoverX0, pGeV, 1.0);
  const double dMs = (pGeV * th0 / (kCodataGeVPerTm * B_T * L_m)) * std::sqrt(cOls);
  return std::hypot(dMeas, dMs);
}

double evalLevel13StDelta(double pGeV, double Beff_T, double xS2overX0,
                          double xAirOverX0 = 0.00726,
                          double sigmaUm = kSigmaPitchUm) {
  const double sigmaM = sigmaUm * 1e-6;
  const double cosA = std::cos(kStereoAngleRad);
  const double dMeas = (4.0 * sigmaM * pGeV) / (kCodataGeVPerTm * Beff_T * kL3StM * kL3StM * cosA);
  const double thS2 = actsHighlandTheta0(xS2overX0, pGeV, 1.0);
  const double dMsS2 = (2.0 * pGeV * thS2) / (kCodataGeVPerTm * Beff_T * kL3StM);
  const double thAir = actsHighlandTheta0(xAirOverX0, pGeV, 1.0);
  const double dMsAir = std::sqrt(4.0 / 3.0) * (pGeV * thAir) / (kCodataGeVPerTm * Beff_T * kL3StM);
  return std::sqrt(dMeas * dMeas + dMsS2 * dMsS2 + dMsAir * dMsAir);
}

// Closed-form 4-station Pb-screened analytic formula (exact diagonal-gauge 4-station Billoir)
template <typename FieldFn>
double evalLevel14StPbDelta(double pGeV, const FieldFn& fieldFn,
                            double xPbOverX0, double xS2overX0,
                            double sigmaUm = kSigmaPitchUm, bool includePb = true) {
  const std::array<double, 4> zs = {kZ_IFT, kZ_S1, kZ_S2, kZ_S3};  // mm
  // Compute exact bending integral G(z) [T * m^2] anchored at z_S1 (G(z_S1) = 0, G'(z_S1) = 0)
  std::vector<double> zFwd = {kZ_S1, kZ_S2, kZ_S3};
  const auto gFwdMm2 = computeParaxialGmm2(kZ_S1, zFwd, 0.0, 0.0, fieldFn, 0.5);
  // Upstream G(z_IFT) = int_{z_S1}^{z_IFT} (z_IFT - t) Bx(t) dt = int_{z_IFT}^{z_S1} (t - z_IFT) Bx(t) dt
  double gIftMm2 = 0.0;
  {
    const int nSteps = 3816;
    const double dz = (kZ_S1 - kZ_IFT) / static_cast<double>(nSteps);
    for (int s = 0; s < nSteps; ++s) {
      const double za = kZ_IFT + static_cast<double>(s) * dz;
      const double zb = za + dz;
      const double zm = 0.5 * (za + zb);
      gIftMm2 += (dz / 6.0) *
                 ((za - kZ_IFT) * fieldFn({0.0, 0.0, za}).x +
                  4.0 * (zm - kZ_IFT) * fieldFn({0.0, 0.0, zm}).x +
                  (zb - kZ_IFT) * fieldFn({0.0, 0.0, zb}).x);
    }
  }
  const std::array<double, 4> gMm = {
      kCodataGeVPerTmm * gIftMm2,
      kCodataGeVPerTmm * gFwdMm2[0],
      kCodataGeVPerTmm * gFwdMm2[1],
      kCodataGeVPerTmm * gFwdMm2[2]};

  const double sigmaStMm = (sigmaUm * 1e-3) / (std::sqrt(6.0) * std::cos(kStereoAngleRad));
  const double dEffPbMm = std::sqrt((kZPbCenter - kZ_IFT) * (kZPbCenter - kZ_IFT) +
                                    (kPbThicknessMm * kPbThicknessMm) / 12.0);
  const double thPb = includePb ? actsHighlandTheta0(xPbOverX0, pGeV, 1.0) : 0.0;
  const double thS2 = actsHighlandTheta0(xS2overX0, pGeV, 1.0);
  const double L2Mm = kZ_S3 - kZ_S2;

  const std::array<double, 4> varY = {
      sigmaStMm * sigmaStMm + (dEffPbMm * thPb) * (dEffPbMm * thPb),
      sigmaStMm * sigmaStMm,
      sigmaStMm * sigmaStMm,
      sigmaStMm * sigmaStMm + (L2Mm * thS2) * (L2Mm * thS2)};

  double s0 = 0.0, sz = 0.0, szz = 0.0, sg = 0.0, szg = 0.0, sgg = 0.0;
  for (std::size_t a = 0; a < 4; ++a) {
    const double w = 1.0 / varY[a];
    const double z = zs[a] - kZ_S1;
    const double g = gMm[a];
    s0 += w;
    sz += w * z;
    szz += w * z * z;
    sg += w * g;
    szg += w * z * g;
    sgg += w * g * g;
  }
  const double det = s0 * szz - sz * sz;
  const double infoKappa = sgg - (szz * sg * sg - 2.0 * sz * sg * szg + s0 * szg * szg) / det;
  const double sigmaQop = 1.0 / std::sqrt(std::max(infoKappa, 1e-30));
  return pGeV * sigmaQop;
}

// ============================================================================
// 8. Complete Ray Evaluation Bundle (L2a-ACTS, L2a-G4, L2b-global/width/sandwich)
// ============================================================================
struct RayCRLBResult {
  double sigma_2a_acts_qop{std::numeric_limits<double>::quiet_NaN()};
  double sigma_2a_g4_qop{std::numeric_limits<double>::quiet_NaN()};
  double sigma_2b_global_acts_qop{std::numeric_limits<double>::quiet_NaN()};
  double sigma_2b_global_g4_qop{std::numeric_limits<double>::quiet_NaN()};
  double sigma_2b_width_acts_qop{std::numeric_limits<double>::quiet_NaN()};
  double sigma_2b_width_g4_qop{std::numeric_limits<double>::quiet_NaN()};
  double sigma_2b_sandwich_acts_qop{std::numeric_limits<double>::quiet_NaN()};
  double sigma_2b_sandwich_g4_qop{std::numeric_limits<double>::quiet_NaN()};
  double rel_diff_billoir_gbl{std::numeric_limits<double>::quiet_NaN()};
};

struct HitErrorConfig {
  double sigma_hit_mc_um{18.0};
  double sigma_w1_um{21.5};
  double sigma_w2_um{12.5};
  double sigma_w3p_um{28.0};
  double frac_w1{0.72};
  double frac_w2{0.25};
  double frac_w3p{0.03};
  int mc_width_draws{64};
};

// Build ACTS per-surface scatterers along the nominal RK4 trajectory
template <typename FieldFn>
std::vector<ScattererSpec> buildActsScatterers(const ActsMaterialMap& actsMat,
                                               double zRef,
                                               double x0, double tx0,
                                               double y0, double ty0,
                                               double kappaGeVinv,
                                               double pGeV, double absQ,
                                               double zMinActive, double zMaxActive,
                                               const FieldFn& fieldFn,
                                               double hMm,
                                               bool includePb = true) {
  std::vector<double> surfZ;
  std::vector<const ActsSurfaceLayer*> activeSurfs;
  for (const auto& s : actsMat.layers) {
    if (s.z_F_mm < zMinActive || s.z_F_mm > zMaxActive) continue;
    if (!includePb) {
      // Stage 14 fixed map: skip passive Veto+Pb scatterers in (-1805, -1580) mm (G4 block 1)
      if (s.isPassive && s.z_F_mm > -1805.0 && s.z_F_mm < -1580.0) continue;
      // Legacy Stage 13 map: skip vol=2|lay=6|app=1 only when it holds the 18 X0 Pb chimera
      if (s.volume == 2 && s.layer == 6 && s.approach == 1 && s.maxTOverX0 > 1.0) continue;
    }
    surfZ.push_back(s.z_F_mm);
    activeSurfs.push_back(&s);
  }
  std::vector<ScattererSpec> out;
  if (surfZ.empty()) return out;

  const RayState st0 = stateFromParams(x0, tx0, y0, ty0, zRef);
  const auto states = propagateRK4MultiZ(st0, surfZ, kappaGeVinv, fieldFn, hMm);
  out.reserve(activeSurfs.size());
  for (std::size_t k = 0; k < activeSurfs.size(); ++k) {
    const auto& st = states[k];
    const double tX0 = activeSurfs[k]->lookupTOverX0(st.r.x, st.r.y, st.r.z);
    if (tX0 <= 0.0) continue;
    const double pathCorr = 1.0 / std::max(std::abs(st.u.z), 1e-4);
    const double th0 = actsHighlandTheta0(tX0 * pathCorr, pGeV, absQ);
    if (th0 > 0.0) out.push_back({activeSurfs[k]->z_F_mm, th0});
  }
  return out;
}

template <typename FieldFn>
RayCRLBResult evaluateRayAllLevels(double zRef,
                                   double x0, double tx0,
                                   double y0, double ty0,
                                   double pGeV, double qCharge,
                                   const std::vector<WaferInfo>& wafers,
                                   const std::vector<double>& perHitSigmaWidthUm,
                                   const ActsMaterialMap& actsMat,
                                   const G4MaterialModel& g4Mat,
                                   const HitErrorConfig& hitCfg,
                                   const FieldFn& fieldFn,
                                   double hMm,
                                   bool includePb = true,
                                   bool checkGBL = true,
                                   std::uint64_t mcSeed = 0x51A6E13C2B01D7A5ULL) {
  RayCRLBResult res;
  const std::size_t M = wafers.size();
  if (M < 5 || !(pGeV > 0.0)) return res;

  const double absQ = std::abs(qCharge) > 0.0 ? std::abs(qCharge) : 1.0;
  const double kappa = ((qCharge >= 0.0) ? +1.0 : -1.0) * absQ / pGeV;

  std::vector<MeasurementSpec> meas(M);
  double zMinMeas = wafers[0].center_F.z;
  double zMaxMeas = wafers[0].center_F.z;
  for (std::size_t i = 0; i < M; ++i) {
    meas[i].z_mm = wafers[i].center_F.z;
    meas[i].phiAxisX = wafers[i].phiAxis_F.x;
    meas[i].phiAxisY = wafers[i].phiAxis_F.y;
    meas[i].sigma_mm = kSigmaPitchMm;
    zMinMeas = std::min(zMinMeas, meas[i].z_mm);
    zMaxMeas = std::max(zMaxMeas, meas[i].z_mm);
  }

  // 1. Build ACTS and G4 scatterer lists strictly inside (zMinMeas, zMaxMeas) and run ONE
  //    shared 11-sweep RK4 pass (ensuring 3-station tracks never pick up upstream Veto/Pb).
  const double zMinScat = std::max(zRef - 1e-6, zMinMeas + 1e-9);
  const auto actsScats = buildActsScatterers(
      actsMat, zRef, x0, tx0, y0, ty0, kappa, pGeV, absQ,
      zMinScat, zMaxMeas - 1e-9, fieldFn, hMm, includePb);

  std::vector<ScattererSpec> g4Scats;
  if (g4Mat.loaded) {
    const double pathCorr = std::sqrt(1.0 + tx0 * tx0 + ty0 * ty0);
    const auto g4Pairs = g4Mat.buildScatterers(
        x0, y0, zRef, zMaxMeas, pGeV, absQ, pathCorr, includePb);
    g4Scats.reserve(g4Pairs.size());
    for (const auto& pr : g4Pairs) g4Scats.push_back({pr.first, pr.second});
  }

  const auto [sysActs, sysG4] = buildDualLinearizedSystemsRK4(
      zRef, x0, tx0, y0, ty0, kappa, meas, actsScats, g4Scats, fieldFn, hMm);

  const std::vector<double> sig2a(M, kSigmaPitchMm);
  const std::vector<double> sig2bGlob(M, hitCfg.sigma_hit_mc_um * 1e-3);
  const std::vector<double> zerosM(M, 0.0);

  // Precompute MS-only covariance matrices ONCE (shared across all hit-error models & MC draws)
  const Matrix sigmaMsActs = buildTotalCovarianceV(zerosM, sysActs.J, sysActs.theta0);
  Matrix sigmaMsG4;
  if (g4Mat.loaded) {
    sigmaMsG4 = buildTotalCovarianceV(zerosM, sysG4.J, sysG4.theta0);
  }

  auto addDiagVar = [&](const Matrix& baseMs, const std::vector<double>& sigMm) -> Matrix {
    Matrix V = baseMs;
    for (std::size_t i = 0; i < M; ++i) V(i, i) += sigMm[i] * sigMm[i];
    return V;
  };

  // Solve L2a-ACTS (Dense Billoir + optional Sparse GBL closure check)
  const Matrix V_2a_acts = addDiagVar(sigmaMsActs, sig2a);
  Mat5 cov2aActs{};
  if (solveBilloir(sysActs.H, V_2a_acts, cov2aActs) && cov2aActs[4][4] > 0.0) {
    res.sigma_2a_acts_qop = std::sqrt(cov2aActs[4][4]);
  }
  if (checkGBL) {
    Mat5 covGbl{};
    if (solveGBL(sysActs.H, sig2a, sysActs.J, sysActs.theta0, covGbl)) {
      res.rel_diff_billoir_gbl = maxRelDiffMat5(cov2aActs, covGbl);
    }
  }

  // Solve L2b-global (ACTS MS)
  const Matrix V_2bGlob_acts = addDiagVar(sigmaMsActs, sig2bGlob);
  Mat5 cov2bGlobActs{};
  if (solveBilloir(sysActs.H, V_2bGlob_acts, cov2bGlobActs) && cov2bGlobActs[4][4] > 0.0) {
    res.sigma_2b_global_acts_qop = std::sqrt(cov2bGlobActs[4][4]);
  }

  // Solve L2a-G4 and L2b-global (G4 MS)
  if (g4Mat.loaded) {
    const Matrix V_2a_g4 = addDiagVar(sigmaMsG4, sig2a);
    Mat5 cov2aG4{};
    if (solveBilloir(sysG4.H, V_2a_g4, cov2aG4) && cov2aG4[4][4] > 0.0) {
      res.sigma_2a_g4_qop = std::sqrt(cov2aG4[4][4]);
    }

    const Matrix V_2bGlob_g4 = addDiagVar(sigmaMsG4, sig2bGlob);
    Mat5 cov2bGlobG4{};
    if (solveBilloir(sysG4.H, V_2bGlob_g4, cov2bGlobG4) && cov2bGlobG4[4][4] > 0.0) {
      res.sigma_2b_global_g4_qop = std::sqrt(cov2bGlobG4[4][4]);
    }
  }

  // Solve L2b-width & Huber-White L2b-sandwich:
  //   - Per-track mode (perHitSigmaWidthUm.size() == M): exact solve on track's real per-wafer widths.
  //   - Grid mode (perHitSigmaWidthUm empty): deterministic Monte Carlo averaging over N_mc independent
  //     per-wafer (w1, w2, w3+) width draws, computing exact E[(F^-1)_{44}] = sqrt(mean(sigma_mc^2))
  //     and exact matched-draw sandwich variance (eliminating Matrix Jensen E[F^-1] >> (E[F])^-1 bias).
  if (perHitSigmaWidthUm.size() == M) {
    std::vector<double> sig2bWidth(M, hitCfg.sigma_hit_mc_um * 1e-3);
    for (std::size_t i = 0; i < M; ++i) sig2bWidth[i] = perHitSigmaWidthUm[i] * 1e-3;

    const Matrix V_2bWidth_acts = addDiagVar(sigmaMsActs, sig2bWidth);
    Mat5 cov2bWidthActs{};
    if (solveBilloir(sysActs.H, V_2bWidth_acts, cov2bWidthActs) && cov2bWidthActs[4][4] > 0.0) {
      res.sigma_2b_width_acts_qop = std::sqrt(cov2bWidthActs[4][4]);
    }

    Mat5 covSandActs{};
    if (solveHuberWhiteSandwich(sysActs.H, V_2a_acts, V_2bWidth_acts, covSandActs) &&
        covSandActs[4][4] > 0.0) {
      res.sigma_2b_sandwich_acts_qop = std::sqrt(covSandActs[4][4]);
    }

    if (g4Mat.loaded) {
      const Matrix V_2bWidth_g4 = addDiagVar(sigmaMsG4, sig2bWidth);
      Mat5 cov2bWidthG4{};
      if (solveBilloir(sysG4.H, V_2bWidth_g4, cov2bWidthG4) && cov2bWidthG4[4][4] > 0.0) {
        res.sigma_2b_width_g4_qop = std::sqrt(cov2bWidthG4[4][4]);
      }

      Mat5 covSandG4{};
      if (solveHuberWhiteSandwich(sysActs.H, V_2a_acts, V_2bWidth_g4, covSandG4) &&
          covSandG4[4][4] > 0.0) {
        res.sigma_2b_sandwich_g4_qop = std::sqrt(covSandG4[4][4]);
      }
    }
  } else {
    // Precompute curvature row w4 = [W_kf]_{4,:} = [(H^T V_2a_acts^-1 H)^-1 H^T V_2a_acts^-1]_{4,:} ONCE
    std::vector<double> w4(M, 0.0);
    bool haveW4 = false;
    Matrix X_kf;
    if (solveSPD(V_2a_acts, sysActs.H, X_kf)) {
      Mat5 infoKf{};
      for (std::size_t a = 0; a < 5; ++a) {
        for (std::size_t b = a; b < 5; ++b) {
          double s = 0.0;
          for (std::size_t i = 0; i < M; ++i) s += sysActs.H(i, a) * X_kf(i, b);
          infoKf[a][b] = s;
          infoKf[b][a] = s;
        }
      }
      Mat5 cKf{};
      if (invert5x5(infoKf, cKf)) {
        for (std::size_t i = 0; i < M; ++i) {
          double s = 0.0;
          for (std::size_t b = 0; b < 5; ++b) s += X_kf(i, b) * cKf[b][4];
          w4[i] = s;
        }
        haveW4 = true;
      }
    }

    auto quadFormW4 = [&](const Matrix& mat) -> double {
      double acc = 0.0;
      for (std::size_t i = 0; i < M; ++i) {
        double rowDot = 0.0;
        for (std::size_t j = 0; j < M; ++j) rowDot += mat(i, j) * w4[j];
        acc += w4[i] * rowDot;
      }
      return acc;
    };
    const double sandMsActs44 = haveW4 ? quadFormW4(sigmaMsActs) : 0.0;
    const double sandMsG444 = (haveW4 && g4Mat.loaded) ? quadFormW4(sigmaMsG4) : 0.0;

    const double fSum = std::max(1e-12, hitCfg.frac_w1 + hitCfg.frac_w2 + hitCfg.frac_w3p);
    const double f1 = hitCfg.frac_w1 / fSum;
    const double f12 = (hitCfg.frac_w1 + hitCfg.frac_w2) / fSum;
    const double s1Mm = hitCfg.sigma_w1_um * 1e-3;
    const double s2Mm = hitCfg.sigma_w2_um * 1e-3;
    const double s3Mm = hitCfg.sigma_w3p_um * 1e-3;

    const int nMc = std::max(1, hitCfg.mc_width_draws);
    std::mt19937_64 rng(mcSeed);
    std::uniform_real_distribution<double> u01(0.0, 1.0);

    std::vector<double> sigDraw(M, s1Mm);
    double sumVarWActs = 0.0, sumVarSActs = 0.0;
    double sumVarWG4 = 0.0, sumVarSG4 = 0.0;
    int cntWActs = 0, cntSActs = 0, cntWG4 = 0, cntSG4 = 0;

    for (int draw = 0; draw < nMc; ++draw) {
      double sandMeas44 = 0.0;
      for (std::size_t i = 0; i < M; ++i) {
        const double u = u01(rng);
        const double sMm = (u < f1) ? s1Mm : ((u < f12) ? s2Mm : s3Mm);
        sigDraw[i] = sMm;
        if (haveW4) sandMeas44 += (w4[i] * w4[i]) * (sMm * sMm);
      }

      const Matrix V_draw_acts = addDiagVar(sigmaMsActs, sigDraw);
      Mat5 covWActs{};
      if (solveBilloir(sysActs.H, V_draw_acts, covWActs) && covWActs[4][4] > 0.0) {
        sumVarWActs += covWActs[4][4];
        ++cntWActs;
      }
      if (haveW4) {
        const double sVarA = sandMsActs44 + sandMeas44;
        if (sVarA > 0.0) {
          sumVarSActs += sVarA;
          ++cntSActs;
        }
      }

      if (g4Mat.loaded) {
        const Matrix V_draw_g4 = addDiagVar(sigmaMsG4, sigDraw);
        Mat5 covWG4{};
        if (solveBilloir(sysG4.H, V_draw_g4, covWG4) && covWG4[4][4] > 0.0) {
          sumVarWG4 += covWG4[4][4];
          ++cntWG4;
        }
        if (haveW4) {
          const double sVarG = sandMsG444 + sandMeas44;
          if (sVarG > 0.0) {
            sumVarSG4 += sVarG;
            ++cntSG4;
          }
        }
      }
    }

    if (cntWActs > 0) res.sigma_2b_width_acts_qop = std::sqrt(sumVarWActs / cntWActs);
    if (cntSActs > 0) res.sigma_2b_sandwich_acts_qop = std::sqrt(sumVarSActs / cntSActs);
    if (cntWG4 > 0) res.sigma_2b_width_g4_qop = std::sqrt(sumVarWG4 / cntWG4);
    if (cntSG4 > 0) res.sigma_2b_sandwich_g4_qop = std::sqrt(sumVarSG4 / cntSG4);
  }
  return res;
}

// ============================================================================
// 9. Built-In Mathematical & Physics Self-Test Suite (--self-test)
// ============================================================================
int runSelfTests(const std::string& fieldPath, const std::string& outputJson) {
  bool allPass = true;
  std::ostringstream report;
  report << std::setprecision(12);
  report << "{\n  \"mode\": \"self-test\",\n  \"checks\": [\n";
  bool firstCheck = true;

  auto fmtJsonNum = [](double v) -> std::string {
    if (!std::isfinite(v)) return "null";
    std::ostringstream os;
    os << std::setprecision(12) << v;
    return os.str();
  };

  auto recordCheck = [&](const std::string& name, bool pass, double measured,
                         double expected, double relErr, double tol) {
    if (!pass) allPass = false;
    if (!firstCheck) report << ",\n";
    firstCheck = false;
    report << "    {\"name\": \"" << name << "\", \"pass\": " << (pass ? "true" : "false")
           << ", \"measured\": " << fmtJsonNum(measured)
           << ", \"expected\": " << fmtJsonNum(expected)
           << ", \"rel_err\": " << fmtJsonNum(relErr)
           << ", \"tol\": " << fmtJsonNum(tol) << "}";
    std::cout << "[self-test] " << (pass ? "PASS" : "FAIL") << " " << name
              << " | meas=" << std::setprecision(9) << measured
              << " exp=" << expected << " rel_err=" << std::scientific << std::setprecision(3)
              << relErr << " (tol=" << tol << ")" << std::defaultfloat << "\n";
  };

  auto uniformField = [](const Vec3&) -> Vec3 { return {-0.55, 0.0, 0.0}; };
  const double B0 = 0.55;
  const double Lmm = 2380.0;
  const double Lm = 2.380;
  // Parabolic-limit test momentum (10 TeV -> (L/2R)^2 ~ 3.8e-10, isolating exact A_M to < 1e-8)
  const double pTest = 10000.0;

  // Check 1: Uniform-B, zero-MS, M=18 equally spaced balanced stereo doublets -> exact A_18 = 4913/152
  // Placing a (+alpha, -alpha) doublet at each of the M=18 equally spaced z-planes decouples
  // (x0, tx) identically from (y0, ty, kappa) with effective plane error sigma_pitch / (sqrt(2) cos(alpha)).
  {
    const int M = 18;
    std::vector<MeasurementSpec> meas;
    meas.reserve(static_cast<std::size_t>(2 * M));
    for (int i = 0; i < M; ++i) {
      const double z = (Lmm * static_cast<double>(i)) / static_cast<double>(M - 1);
      meas.push_back({z, std::sin(+kStereoAngleRad), std::cos(+kStereoAngleRad), kSigmaPitchMm});
      meas.push_back({z, std::sin(-kStereoAngleRad), std::cos(-kStereoAngleRad), kSigmaPitchMm});
    }
    const auto sys = buildLinearizedSystemRK4(
        0.0, 0.0, 0.0, 0.0, 0.0, 1.0 / pTest, meas, {}, uniformField, 2.0);
    const std::vector<double> sig(meas.size(), kSigmaPitchMm);
    const Matrix V = buildTotalCovarianceV(sig, sys.J, sys.theta0);
    Mat5 cov{};
    solveBilloir(sys.H, V, cov);
    const double sigmaMeas = std::sqrt(cov[4][4]);
    const double sigmaPlaneM = (kSigmaPitchMm * 1e-3) / (std::sqrt(2.0) * std::cos(kStereoAngleRad));
    const double sigmaExact = (sigmaPlaneM / (kCodataGeVPerTm * B0 * Lm * Lm)) *
                              std::sqrt(glucksternAExact(M));
    const double relErr = std::abs(sigmaMeas - sigmaExact) / sigmaExact;
    recordCheck("uniform_M18_exact_A18", relErr < 1e-8, sigmaMeas, sigmaExact, relErr, 1e-8);
  }

  // Check 2: Equal 3-station clustered planes (6+6+6 at z=0, L/2, L, stereo +/-20 mrad, zero MS)
  // Must close against exact A_3st = 288/18 = 16.000 (with 1/cos(alpha)) to < 1e-8!
  {
    std::vector<MeasurementSpec> meas;
    const std::array<double, 3> zSt = {0.0, 0.5 * Lmm, Lmm};
    for (double z : zSt) {
      for (int j = 0; j < 6; ++j) {
        const double alpha = (j % 2 == 0) ? +kStereoAngleRad : -kStereoAngleRad;
        meas.push_back({z, std::sin(alpha), std::cos(alpha), kSigmaPitchMm});
      }
    }
    const auto sys = buildLinearizedSystemRK4(
        0.0, 0.0, 0.0, 0.0, 0.0, 1.0 / pTest, meas, {}, uniformField, 2.0);
    const std::vector<double> sig(meas.size(), kSigmaPitchMm);
    const Matrix V = buildTotalCovarianceV(sig, sys.J, sys.theta0);
    Mat5 cov{};
    solveBilloir(sys.H, V, cov);
    const double sigmaMeas = std::sqrt(cov[4][4]);
    const double sigmaExact = (4.0 * kSigmaPitchMm * 1e-3) /
                              (kCodataGeVPerTm * B0 * Lm * Lm * std::cos(kStereoAngleRad));
    const double relErr = std::abs(sigmaMeas - sigmaExact) / sigmaExact;
    recordCheck("clustered_3station_A3st_16", relErr < 1e-8, sigmaMeas, sigmaExact, relErr, 1e-8);
  }

  // Check 3: Pure-MS continuous limit (M=40 balanced stereo doublets, sig=0.1 um, uniform scatterer)
  // Sparse GBL must approach Drasal-Riegler C_M^{KF} (and -> 1.000 asymptotically)!
  {
    const int M = 40;
    const double xTot = 0.05;
    const double pMs = 50.0;
    const double thTot = actsHighlandTheta0(xTot, pMs, 1.0);
    std::vector<MeasurementSpec> meas;
    meas.reserve(static_cast<std::size_t>(2 * M));
    for (int i = 0; i < M; ++i) {
      const double z = (Lmm * static_cast<double>(i)) / static_cast<double>(M - 1);
      meas.push_back({z, std::sin(+kStereoAngleRad), std::cos(+kStereoAngleRad), 1e-4});
      meas.push_back({z, std::sin(-kStereoAngleRad), std::cos(-kStereoAngleRad), 1e-4});
    }
    const int nScat = 160;
    std::vector<ScattererSpec> scats;
    scats.reserve(static_cast<std::size_t>(nScat));
    const double thSlice = thTot / std::sqrt(static_cast<double>(nScat));
    for (int k = 0; k < nScat; ++k) {
      scats.push_back({Lmm * (static_cast<double>(k) + 0.5) / static_cast<double>(nScat), thSlice});
    }
    const auto sys = buildLinearizedSystemRK4(
        0.0, 0.0, 0.0, 0.0, 0.0, 1.0 / pMs, meas, scats, uniformField, 5.0);
    const std::vector<double> sig(meas.size(), 1e-4);
    Mat5 covGbl{};
    solveGBL(sys.H, sig, sys.J, sys.theta0, covGbl);
    const double sigmaGbl = std::sqrt(covGbl[4][4]);
    const auto [cOls, cKf] = glucksternCExact(M);
    (void)cOls;
    const double sigmaExact = (thTot / (kCodataGeVPerTm * B0 * Lm)) * std::sqrt(cKf);
    const double relErr = std::abs(sigmaGbl - sigmaExact) / sigmaExact;
    recordCheck("pure_MS_continuous_C_KF", relErr < 5e-3, sigmaGbl, sigmaExact, relErr, 5e-3);
  }

  // Check 4: Dense Billoir vs Sparse GBL closure (< 1e-10) on BOTH 3-station and 4-station (18 X0 Pb)
  {
    double worstRelDiff = 0.0;
    for (bool fourSt : {false, true}) {
      const auto wafers = WaferGeometry::buildNominalWafers(fourSt);
      const double zRef = fourSt ? kZRef4St : kZRef3St;
      for (double p : {10.0, 100.0, 1000.0, 5000.0}) {
        std::vector<MeasurementSpec> meas(wafers.size());
        for (std::size_t i = 0; i < wafers.size(); ++i) {
          meas[i] = {wafers[i].center_F.z, wafers[i].phiAxis_F.x, wafers[i].phiAxis_F.y, kSigmaPitchMm};
        }
        std::vector<ScattererSpec> scats;
        if (fourSt) {
          scats.push_back({-1885.1075, actsHighlandTheta0(0.008, p, 1.0)});
          scats.push_back({-1853.6075, actsHighlandTheta0(0.009, p, 1.0)});
          scats.push_back({-1822.1075, actsHighlandTheta0(17.984, p, 1.0)});  // 18 X0 Pb wall!
        }
        scats.push_back({9.3575, actsHighlandTheta0(0.028, p, 1.0)});
        scats.push_back({40.8575, actsHighlandTheta0(0.009, p, 1.0)});
        scats.push_back({72.3575, actsHighlandTheta0(0.009, p, 1.0)});
        scats.push_back({1199.3575, actsHighlandTheta0(0.008, p, 1.0)});
        scats.push_back({1230.8575, actsHighlandTheta0(0.009, p, 1.0)});
        scats.push_back({1262.3575, actsHighlandTheta0(0.009, p, 1.0)});
        scats.push_back({2389.3575, actsHighlandTheta0(0.008, p, 1.0)});
        scats.push_back({2420.8575, actsHighlandTheta0(0.009, p, 1.0)});
        scats.push_back({2452.3575, actsHighlandTheta0(0.009, p, 1.0)});

        const auto sys = buildLinearizedSystemRK4(
            zRef, 0.0, 0.0, 0.0, 0.0, 1.0 / p, meas, scats, uniformField, 2.0);
        const std::vector<double> sig(meas.size(), kSigmaPitchMm);
        const Matrix V = buildTotalCovarianceV(sig, sys.J, sys.theta0);
        Mat5 covB{}, covG{};
        solveBilloir(sys.H, V, covB);
        solveGBL(sys.H, sig, sys.J, sys.theta0, covG);
        worstRelDiff = std::max(worstRelDiff, maxRelDiffMat5(covB, covG));
      }
    }
    recordCheck("billoir_vs_gbl_3st_4st_18X0Pb", worstRelDiff < 1e-10,
                worstRelDiff, 0.0, worstRelDiff, 1e-10);
  }

  // Check 5: Huber-White Sandwich closure (R_true == R_KF -> exact CRLB; heteroscedastic -> >= L2b-width)
  {
    const auto wafers = WaferGeometry::buildNominalWafers(false);
    std::vector<MeasurementSpec> meas(wafers.size());
    for (std::size_t i = 0; i < wafers.size(); ++i) {
      meas[i] = {wafers[i].center_F.z, wafers[i].phiAxis_F.x, wafers[i].phiAxis_F.y, kSigmaPitchMm};
    }
    std::vector<ScattererSpec> scats = {
        {1237.4, actsHighlandTheta0(0.025, 2000.0, 1.0)}};
    const auto sys = buildLinearizedSystemRK4(
        kZRef3St, 0.0, 0.0, 0.0, 0.0, 1.0 / 2000.0, meas, scats, uniformField, 2.0);
    const std::vector<double> sigKf(meas.size(), kSigmaPitchMm);
    const Matrix Vkf = buildTotalCovarianceV(sigKf, sys.J, sys.theta0);
    Mat5 covCrlb{}, covSandEq{};
    solveBilloir(sys.H, Vkf, covCrlb);
    solveHuberWhiteSandwich(sys.H, Vkf, Vkf, covSandEq);
    const double relEq = maxRelDiffMat5(covCrlb, covSandEq);
    recordCheck("sandwich_equals_crlb_when_Rtrue_eq_Rkf", relEq < 1e-12,
                relEq, 0.0, relEq, 1e-12);

    // Heteroscedastic true widths: alternating 1-strip (21.5 um), 2-strip (12.5 um), 3-strip (28 um)
    std::vector<double> sigHet(meas.size());
    for (std::size_t i = 0; i < meas.size(); ++i) {
      if (i % 4 == 0) sigHet[i] = 0.0125;
      else if (i % 9 == 0) sigHet[i] = 0.0280;
      else sigHet[i] = 0.0215;
    }
    const Matrix Vhet = buildTotalCovarianceV(sigHet, sys.J, sys.theta0);
    Mat5 covOpt{}, covSandHet{};
    solveBilloir(sys.H, Vhet, covOpt);
    solveHuberWhiteSandwich(sys.H, Vkf, Vhet, covSandHet);
    const double sOpt = std::sqrt(covOpt[4][4]);
    const double sSand = std::sqrt(covSandHet[4][4]);
    const double s2a = std::sqrt(covCrlb[4][4]);
    const bool gmOk = (sOpt <= sSand + 1e-15) && (sSand <= s2a + 1e-15);
    recordCheck("sandwich_gauss_markov_ordering", gmOk, sSand, sOpt,
                (sSand - sOpt) / sOpt, 1.0);
  }

  // Check 6: RK4 variational dy/dkappa vs Paraxial double-integral c_B * G(z) (< 10 ppm at 1 TeV)
  {
    FaserFieldTable fmap;
    bool useRealField = false;
    if (!fieldPath.empty()) {
      std::ifstream testF(fieldPath);
      if (testF.good()) {
        fmap.load(fieldPath);
        useRealField = true;
      }
    }
    auto fieldFn = [&](const Vec3& r) -> Vec3 {
      if (useRealField) return fmap.getField(r);
      if ((r.z >= 137.4 && r.z <= 1137.4) || (r.z >= 1337.4 && r.z <= 2337.4)) {
        return {-0.568, 0.0, 0.0};
      }
      return {0.0, 0.0, 0.0};
    };
    const auto wafers = WaferGeometry::buildNominalWafers(false);
    std::vector<MeasurementSpec> meas(wafers.size());
    std::vector<double> zW(wafers.size());
    for (std::size_t i = 0; i < wafers.size(); ++i) {
      // alpha = 0 so H(i,4) == dy(z_i)/dkappa directly
      meas[i] = {wafers[i].center_F.z, 0.0, 1.0, kSigmaPitchMm};
      zW[i] = wafers[i].center_F.z;
    }
    const auto sys = buildLinearizedSystemRK4(
        kZRef3St, 0.0, 0.0, 0.0, 0.0, 1.0 / 1000.0, meas, {}, fieldFn, 0.5);
    const auto gMm2 = computeParaxialGmm2(kZRef3St, zW, 0.0, 0.0, fieldFn, 0.25);
    const double dyDkRk4 = sys.H(wafers.size() - 1, 4);
    const double dyDkParax = kCodataGeVPerTmm * gMm2.back();
    const double relErr = std::abs(dyDkRk4 - dyDkParax) / std::abs(dyDkParax);
    recordCheck("rk4_vs_paraxial_G_1TeV", relErr < 1e-5, dyDkRk4, dyDkParax, relErr, 1e-5);
  }

  // Check 7: Stage 14 passive sen=1 (Veto/Pb) ingestion, rotated==unrotated parity,
  // and strict 3-station isolation (zMinMeas < z < zMaxMeas -> 0.0 diff on 3ST L2a_ACTS).
  {
    auto buildSyntheticMap = [](bool rotated, bool includePassive) -> ActsMaterialMap {
      std::ostringstream js;
      js << std::setprecision(10);
      js << "{\"Surfaces\":{\"entries\":[";
      bool first = true;
      auto emitSurface = [&](int vol, int lay, int app, int sens, double zF,
                             int nx, int ny, double halfX, double halfY,
                             double x0, double thick, bool isVac) {
        if (!first) js << ",";
        first = false;
        js << "{\"volume\":" << vol << ",\"layer\":" << lay;
        if (app > 0) js << ",\"approach\":" << app;
        if (sens > 0) js << ",\"sensitive\":" << sens;
        js << ",\"value\":{\"material\":{\"binUtility\":{\"binningdata\":["
           << "{\"bins\":" << nx << ",\"max\":" << halfX << ",\"min\":" << -halfX
           << ",\"option\":\"open\",\"type\":\"equidistant\",\"value\":\"binX\"},"
           << "{\"bins\":" << ny << ",\"max\":" << halfY << ",\"min\":" << -halfY
           << ",\"option\":\"open\",\"type\":\"equidistant\",\"value\":\"binY\"}],"
           << "\"transform\":{\"rotation\":";
        if (rotated) {
          js << "[0.0,0.0,1.0,0.0,1.0,0.0,-1.0,0.0,0.0],\"translation\":[" << zF << ",0.0,0.0]";
        } else {
          js << "[1.0,0.0,0.0,0.0,1.0,0.0,0.0,0.0,1.0],\"translation\":[0.0,0.0," << zF << "]";
        }
        js << "}},\"data\":[";
        for (int iy = 0; iy < ny; ++iy) {
          if (iy > 0) js << ",";
          js << "[";
          for (int ix = 0; ix < nx; ++ix) {
            if (ix > 0) js << ",";
            if (isVac) {
              js << "{\"material\":null,\"thickness\":0.0}";
            } else {
              const double binThick = (vol == 4) ? (thick * (1.0 + 0.01 * ix + 0.02 * iy)) : thick;
              js << "{\"material\":[" << x0 << ",182.47153,207.19,82.0,5.47806361e-5],"
                 << "\"thickness\":" << binThick << "}";
            }
          }
          js << "]";
        }
        js << "]}}}";
      };

      const std::array<std::tuple<int, int, double>, 12> appSurfs = {{
          {2, 2, -1885.1075}, {2, 4, -1853.6075}, {2, 6, -1822.1075},
          {25, 2, 9.3575}, {25, 4, 40.8575}, {25, 6, 72.3575},
          {27, 2, 1199.3575}, {27, 4, 1230.8575}, {27, 6, 1262.3575},
          {29, 2, 2389.3575}, {29, 4, 2420.8575}, {29, 6, 2452.3575},
      }};
      for (const auto& [v, l, z] : appSurfs) {
        emitSurface(v, l, 1, 0, z, 2, 2, 122.88, 126.09, 93.6628, 0.8357, false);
      }
      // Stale zero-material passive placeholder (must always be skipped!)
      emitSurface(3, 1, 0, 1, -1800.0, 2, 2, 150.0, 150.0, 0.0, 0.0, true);
      if (includePassive) {
        emitSurface(4, 2, 0, 1, -1790.40, 2, 2, 150.0, 150.0, 360.468841, 21.0, false);
        emitSurface(7, 2, 0, 1, -1768.90, 2, 2, 150.0, 150.0, 360.468841, 21.0, false);
        emitSurface(9, 2, 0, 1, -1694.65, 2, 2, 200.0, 175.0, 5.611801, 100.0, false);
        emitSurface(11, 2, 0, 1, -1620.40, 2, 2, 150.0, 150.0, 360.468841, 21.0, false);
        emitSurface(14, 2, 0, 1, -1598.90, 2, 2, 150.0, 150.0, 360.468841, 21.0, false);
      }
      js << "]}}";
      const std::string jsonStr = js.str();
      JsonParser parser(jsonStr);
      ActsMaterialMap mm;
      mm.loadFromJson(parser.parse());
      return mm;
    };

    const ActsMaterialMap matRot = buildSyntheticMap(true, true);
    const ActsMaterialMap matUnrot = buildSyntheticMap(false, true);
    const ActsMaterialMap matNoPass = buildSyntheticMap(true, false);

    const bool countsOk =
        (matRot.layers.size() == 17) && (matRot.countPassiveLayers() == 5) &&
        (matUnrot.layers.size() == 17) && (matUnrot.countPassiveLayers() == 5) &&
        (matNoPass.layers.size() == 12) && (matNoPass.countPassiveLayers() == 0);

    double pbRotTx0 = 0.0;
    double pbUnrotTx0 = 0.0;
    double maxVetoQuadDiff = 0.0;
    const ActsSurfaceLayer* vetoRot = nullptr;
    const ActsSurfaceLayer* vetoUnrot = nullptr;
    for (const auto& s : matRot.layers) {
      if (s.volume == 9 && s.layer == 2 && s.sensitive == 1) {
        pbRotTx0 = s.lookupTOverX0(25.0, -30.0, -1694.65);
      }
      if (s.volume == 4 && s.layer == 2 && s.sensitive == 1) vetoRot = &s;
    }
    for (const auto& s : matUnrot.layers) {
      if (s.volume == 9 && s.layer == 2 && s.sensitive == 1) {
        pbUnrotTx0 = s.lookupTOverX0(25.0, -30.0, -1694.65);
      }
      if (s.volume == 4 && s.layer == 2 && s.sensitive == 1) vetoUnrot = &s;
    }
    bool vetoQuadOk = (vetoRot != nullptr && vetoUnrot != nullptr);
    if (vetoQuadOk) {
      const std::array<std::pair<double, double>, 4> quads = {
          {{-25.0, -30.0}, {25.0, -30.0}, {-25.0, 30.0}, {25.0, 30.0}}};
      for (const auto& [qx, qy] : quads) {
        const double vr = vetoRot->lookupTOverX0(qx, qy, -1790.40);
        const double vu = vetoUnrot->lookupTOverX0(qx, qy, -1790.40);
        maxVetoQuadDiff = std::max(maxVetoQuadDiff, std::abs(vr - vu));
      }
      vetoQuadOk = (maxVetoQuadDiff < 1e-12);
    }
    const double expPbTx0 = 100.0 / 5.611801;
    const double pbRelErr =
        std::max(std::abs(pbRotTx0 - expPbTx0), std::abs(pbUnrotTx0 - expPbTx0)) / expPbTx0;

    // 3-station tracks MUST be 100% bit-identical with vs without upstream Veto/Pb!
    const auto wafers3 = WaferGeometry::buildNominalWafers(false);
    const auto wafers4 = WaferGeometry::buildNominalWafers(true);
    const G4MaterialModel emptyG4;
    const HitErrorConfig cfg;
    const auto r3WithPass = evaluateRayAllLevels(
        kZRef3St, 25.0, 0.0, 0.0, 0.0, 30.0, +1.0, wafers3, {}, matRot, emptyG4,
        cfg, uniformField, 2.0, true, true);
    const auto r3NoPass = evaluateRayAllLevels(
        kZRef3St, 25.0, 0.0, 0.0, 0.0, 30.0, +1.0, wafers3, {}, matNoPass, emptyG4,
        cfg, uniformField, 2.0, true, true);
    const double diff3St = std::abs(r3WithPass.sigma_2a_acts_qop - r3NoPass.sigma_2a_acts_qop);

    // 4-station tracks MUST pick up Pb scattering at z=-1694.65 mm (and skip it when includePb=false)
    // At p=100 GeV in uniform -0.55 T field, 17.82 X0 Pb increases sigma_2a_acts_qop by ~44% (> 1.30x).
    const auto r4WithPb = evaluateRayAllLevels(
        kZRef4St, 25.0, 0.0, 0.0, 0.0, 100.0, +1.0, wafers4, {}, matRot, emptyG4,
        cfg, uniformField, 2.0, true, true);
    const auto r4NoPb = evaluateRayAllLevels(
        kZRef4St, 25.0, 0.0, 0.0, 0.0, 100.0, +1.0, wafers4, {}, matRot, emptyG4,
        cfg, uniformField, 2.0, false, true);
    const bool pbScreens4St =
        std::isfinite(r4WithPb.sigma_2a_acts_qop) && std::isfinite(r4NoPb.sigma_2a_acts_qop) &&
        (r4WithPb.sigma_2a_acts_qop > 1.30 * r4NoPb.sigma_2a_acts_qop) &&
        (r4WithPb.rel_diff_billoir_gbl < 1e-10);

    const bool pass7 = countsOk && vetoQuadOk && (pbRelErr < 1e-12) && (diff3St == 0.0) && pbScreens4St;
    recordCheck("passive_sen1_ingestion_and_3st_isolation", pass7,
                pbRotTx0, expPbTx0, std::max({pbRelErr, maxVetoQuadDiff, diff3St}), 1e-12);
  }

  // Check 8: 5-parameter stereo topology identifiability gate (rejects rank-deficient
  // 4+1 stereo stubs, single-station zero-field stubs, and split-stereo 2-station stubs,
  // while accepting nominal 3-ST/4-ST and well-posed 5-hit 2-station tracks).
  {
    auto mkW = [](int st, double z, double alpha) -> WaferInfo {
      WaferInfo w;
      w.station = st;
      w.center_F = {0.0, 0.0, z};
      w.phiAxis_F = {std::sin(alpha), std::cos(alpha), 0.0};
      w.stereo_angle_rad = alpha;
      return w;
    };
    const auto nom3 = WaferGeometry::buildNominalWafers(false);
    const auto nom4 = WaferGeometry::buildNominalWafers(true);
    // Valid 5-hit 2-station track: (2+, 2-) in IFT + (1+) in S1 (full rank 5)
    const std::vector<WaferInfo> valid5 = {
        mkW(0, -1886.1, -0.02), mkW(0, -1885.2, +0.02),
        mkW(0, -1854.6, -0.02), mkW(0, -1853.7, +0.02),
        mkW(1, 45.9, +0.02)};
    // Shard 75 entry 1280 topology: 4x(+0.02) + 1x(-0.02) across S1+S2 (rank 4)
    const std::vector<WaferInfo> bad4plus1 = {
        mkW(1, 18.3, +0.02), mkW(1, 49.8, +0.02), mkW(1, 80.4, -0.02),
        mkW(2, 1239.8, +0.02), mkW(2, 1271.3, +0.02)};
    // Single-station 6-hit IFT stub (zSpan = 63.9 mm, zero magnetic field)
    const std::vector<WaferInfo> bad1st = {
        mkW(0, -1894.1, +0.02), mkW(0, -1893.2, -0.02),
        mkW(0, -1862.6, +0.02), mkW(0, -1861.7, -0.02),
        mkW(0, -1831.1, +0.02), mkW(0, -1830.2, -0.02)};
    // Split-stereo 2-station stub: 3x(+0.02) in S1 + 3x(-0.02) in S2 (affine rank 4)
    const std::vector<WaferInfo> badSplit2st = {
        mkW(1, 18.3, +0.02), mkW(1, 49.8, +0.02), mkW(1, 81.3, +0.02),
        mkW(2, 1207.5, -0.02), mkW(2, 1239.0, -0.02), mkW(2, 1270.5, -0.02)};
    // Degenerate 5-hit 2-station stub: (1+, 3-) in S1 + (1+, 0-) in S2 (affine rank 4)
    const std::vector<WaferInfo> badRank4 = {
        mkW(1, 17.5, -0.02), mkW(1, 49.0, -0.02), mkW(1, 49.8, +0.02),
        mkW(1, 80.4, -0.02), mkW(2, 1271.3, +0.02)};

    const bool pass8 =
        hasIdentifiableStereoTopology(nom3) &&
        hasIdentifiableStereoTopology(nom4) &&
        hasIdentifiableStereoTopology(valid5) &&
        !hasIdentifiableStereoTopology(bad4plus1) &&
        !hasIdentifiableStereoTopology(bad1st) &&
        !hasIdentifiableStereoTopology(badSplit2st) &&
        !hasIdentifiableStereoTopology(badRank4);
    recordCheck("stereo_topology_identifiability", pass8,
                pass8 ? 1.0 : 0.0, 1.0, pass8 ? 0.0 : 1.0, 0.0);
  }

  report << "\n  ],\n  \"all_pass\": " << (allPass ? "true" : "false") << "\n}\n";
  if (!outputJson.empty()) {
    std::ofstream ofs(outputJson);
    ofs << report.str();
  }
  return allPass ? 0 : 1;
}

// ============================================================================
// 10. Mode 1: Dense 40-Point Logarithmic Momentum Grid (--mode grid)
// ============================================================================
std::vector<double> buildMomentumGrid40() {
  // Exact 14 Prong B scan energies + 26 log-spaced anchor points = 40 unique sorted points
  std::vector<double> pts = {
      10.0, 12.0, 15.0, 18.0, 21.0, 25.0, 30.0, 35.0, 40.0, 50.0,
      60.0, 75.0, 90.0, 100.0, 120.0, 150.0, 180.0, 220.0, 260.0, 300.0,
      360.0, 420.0, 500.0, 600.0, 720.0, 850.0, 1000.0, 1200.0, 1350.0, 1500.0,
      1750.0, 2000.0, 2300.0, 2650.0, 3000.0, 3500.0, 3900.0, 4300.0, 4650.0, 5000.0};
  return pts;
}

struct RayCoord {
  double x_mm{0.0};
  double y_mm{0.0};
};

// Deterministic uniform-area Vogel / Fibonacci disk quadrature matching FaserParticleGun(radius=-R).
// Eliminates x=0 / y=0 module-overlap axis aliasing and non-uniform radial weighting.
std::vector<RayCoord> buildDiskRays(double maxRmm) {
  const std::size_t nRays = (maxRmm <= 55.0) ? 64 : 100;
  const double goldenAngle = kPi * (3.0 - std::sqrt(5.0));
  std::vector<RayCoord> pts;
  pts.reserve(nRays);
  for (std::size_t k = 0; k < nRays; ++k) {
    const double u = (static_cast<double>(k) + 0.5) / static_cast<double>(nRays);
    const double r = maxRmm * std::sqrt(u);
    const double phi = (static_cast<double>(k) + 0.5) * goldenAngle;
    pts.push_back({r * std::cos(phi), r * std::sin(phi)});
  }
  return pts;
}

int runGridMode(const std::string& fieldPath,
                const std::string& waferGeomPath,
                const std::string& actsMatPath,
                const std::string& g4RaytracePath,
                const HitErrorConfig& hitCfg,
                double hMm,
                const std::string& outputJson) {
  FaserFieldTable fmap;
  fmap.load(fieldPath);
  auto fieldFn = [&](const Vec3& r) { return fmap.getField(r); };

  WaferGeometry wgeom;
  if (!waferGeomPath.empty()) wgeom.load(waferGeomPath);

  ActsMaterialMap actsMat;
  actsMat.load(actsMatPath);

  G4MaterialModel g4Mat;
  if (!g4RaytracePath.empty()) g4Mat.load(g4RaytracePath);

  const double bEffOnAxis = greenTentBeff3St(0.0, 0.0, fieldFn, 0.25);
  const std::vector<double> gS3Vec = computeParaxialGmm2(kZ_S1, {kZ_S3}, 0.0, 0.0, fieldFn, 0.25);
  const double gS3Tm2 = gS3Vec[0] * 1e-6;

  const auto pGrid = buildMomentumGrid40();
  const std::size_t nP = pGrid.size();

  struct RaySetDef {
    std::string name;
    bool fourStation;
    bool includePb;
    bool deduplicate;
    std::vector<RayCoord> coords;
  };
  const std::vector<RaySetDef> raySets = {
      {"3st_on_axis_non_overlap", false, true, true, {{25.0, 0.0}}},
      {"3st_on_axis_overlap", false, true, false, {{0.0, 0.0}}},
      {"3st_inner_bore_r50", false, true, true, buildDiskRays(50.0)},
      {"3st_full_bore_r85", false, true, false, buildDiskRays(85.0)},
      {"4st_on_axis_non_overlap", true, true, true, {{25.0, 0.0}}},
      {"4st_on_axis_overlap", true, true, false, {{0.0, 0.0}}},
      {"4st_inner_bore_r50", true, true, true, buildDiskRays(50.0)},
      {"4st_full_bore_r85", true, true, false, buildDiskRays(85.0)},
      {"4st_no_pb_non_overlap", true, false, true, {{25.0, 0.0}}},
      {"4st_no_pb_full_bore_r85", true, false, false, buildDiskRays(85.0)},
  };
  constexpr std::size_t kIdx3StAperture = 3;
  constexpr std::size_t kIdx4StPbAperture = 7;
  constexpr std::size_t kIdx4StNoPbAperture = 9;

  struct AggPoint {
    double p_GeV{0.0};
    double l2a_acts_mean{0.0}, l2a_acts_rms{0.0};
    double l2a_g4_mean{0.0}, l2a_g4_rms{0.0};
    double l2b_global_acts_mean{0.0}, l2b_global_acts_rms{0.0};
    double l2b_global_g4_mean{0.0}, l2b_global_g4_rms{0.0};
    double l2b_width_acts_mean{0.0}, l2b_width_acts_rms{0.0};
    double l2b_width_g4_mean{0.0}, l2b_width_g4_rms{0.0};
    double l2b_sandwich_acts_mean{0.0}, l2b_sandwich_acts_rms{0.0};
    double l2b_sandwich_g4_mean{0.0}, l2b_sandwich_g4_rms{0.0};
    double max_billoir_gbl_reldiff{0.0};
  };

  std::vector<std::vector<AggPoint>> allResults(raySets.size(), std::vector<AggPoint>(nP));

  // Pre-select wafers for each ray set & ray coordinate
  std::vector<std::vector<std::vector<WaferInfo>>> rayWafers(raySets.size());
  for (std::size_t rs = 0; rs < raySets.size(); ++rs) {
    rayWafers[rs].resize(raySets[rs].coords.size());
    for (std::size_t r = 0; r < raySets[rs].coords.size(); ++r) {
      rayWafers[rs][r] = wgeom.selectWafersForRay(
          raySets[rs].coords[r].x_mm, raySets[rs].coords[r].y_mm,
          raySets[rs].fourStation, raySets[rs].deduplicate);
    }
  }

  // Flatten (raySet, pIdx) tasks for optimal OpenMP load balancing
  const std::size_t totalJobs = raySets.size() * nP;
  int ompErrors = 0;
  std::string firstOmpError;
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 1)
#endif
  for (std::size_t job = 0; job < totalJobs; ++job) {
    try {
      const std::size_t rs = job / nP;
      const std::size_t pi = job % nP;
      const double p = pGrid[pi];
      const auto& def = raySets[rs];
      const double zRef = def.fourStation ? kZRef4St : kZRef3St;

      auto acc = [](double& sum, double& sum2, int& cnt, double val) {
        if (std::isfinite(val) && val > 0.0) {
          sum += val;
          sum2 += val * val;
          ++cnt;
        }
      };

      double s2aA = 0, s2aA2 = 0, s2aG = 0, s2aG2 = 0;
      double s2bGA = 0, s2bGA2 = 0, s2bGG = 0, s2bGG2 = 0;
      double s2bWA = 0, s2bWA2 = 0, s2bWG = 0, s2bWG2 = 0;
      double sSandA = 0, sSandA2 = 0, sSandG = 0, sSandG2 = 0;
      int c2aA = 0, c2aG = 0, c2bGA = 0, c2bGG = 0, c2bWA = 0, c2bWG = 0, cSandA = 0, cSandG = 0;
      double maxDiff = 0.0;

      for (std::size_t r = 0; r < def.coords.size(); ++r) {
        const bool doGbl = (r == 0);  // Verify Billoir == GBL at every momentum point
        // Deterministic SplitMix64-mixed seed per (raySet, pIdx, rayIdx): OpenMP-schedule invariant
        std::uint64_t seed =
            (static_cast<std::uint64_t>(rs) * 0x9E3779B97F4A7C15ULL) ^
            (static_cast<std::uint64_t>(pi) * 0xBF58476D1CE4E5B9ULL) ^
            (static_cast<std::uint64_t>(r) * 0x94D049BB133111EBULL) ^
            0x51A6E13C2B01D7A5ULL;
        seed ^= seed >> 30;
        seed *= 0xBF58476D1CE4E5B9ULL;
        seed ^= seed >> 27;
        seed *= 0x94D049BB133111EBULL;
        seed ^= seed >> 31;
        const RayCRLBResult res = evaluateRayAllLevels(
            zRef, def.coords[r].x_mm, 0.0, def.coords[r].y_mm, 0.0,
            p, +1.0, rayWafers[rs][r], {}, actsMat, g4Mat, hitCfg,
            fieldFn, hMm, def.includePb, doGbl, seed);

        // Convert sigma(q/p) [GeV^-1] -> dimensionless delta = p * sigma(q/p)
        acc(s2aA, s2aA2, c2aA, p * res.sigma_2a_acts_qop);
        acc(s2aG, s2aG2, c2aG, p * res.sigma_2a_g4_qop);
        acc(s2bGA, s2bGA2, c2bGA, p * res.sigma_2b_global_acts_qop);
        acc(s2bGG, s2bGG2, c2bGG, p * res.sigma_2b_global_g4_qop);
        acc(s2bWA, s2bWA2, c2bWA, p * res.sigma_2b_width_acts_qop);
        acc(s2bWG, s2bWG2, c2bWG, p * res.sigma_2b_width_g4_qop);
        acc(sSandA, sSandA2, cSandA, p * res.sigma_2b_sandwich_acts_qop);
        acc(sSandG, sSandG2, cSandG, p * res.sigma_2b_sandwich_g4_qop);
        if (std::isfinite(res.rel_diff_billoir_gbl)) {
          maxDiff = std::max(maxDiff, res.rel_diff_billoir_gbl);
        }
      }

      auto finishMean = [](double s, int c) { return (c > 0) ? (s / c) : 0.0; };
      auto finishRms = [](double s2, int c) { return (c > 0) ? std::sqrt(s2 / c) : 0.0; };

      AggPoint ap;
      ap.p_GeV = p;
      ap.l2a_acts_mean = finishMean(s2aA, c2aA);
      ap.l2a_acts_rms = finishRms(s2aA2, c2aA);
      ap.l2a_g4_mean = finishMean(s2aG, c2aG);
      ap.l2a_g4_rms = finishRms(s2aG2, c2aG);
      ap.l2b_global_acts_mean = finishMean(s2bGA, c2bGA);
      ap.l2b_global_acts_rms = finishRms(s2bGA2, c2bGA);
      ap.l2b_global_g4_mean = finishMean(s2bGG, c2bGG);
      ap.l2b_global_g4_rms = finishRms(s2bGG2, c2bGG);
      ap.l2b_width_acts_mean = finishMean(s2bWA, c2bWA);
      ap.l2b_width_acts_rms = finishRms(s2bWA2, c2bWA);
      ap.l2b_width_g4_mean = finishMean(s2bWG, c2bWG);
      ap.l2b_width_g4_rms = finishRms(s2bWG2, c2bWG);
      ap.l2b_sandwich_acts_mean = finishMean(sSandA, cSandA);
      ap.l2b_sandwich_acts_rms = finishRms(sSandA2, cSandA);
      ap.l2b_sandwich_g4_mean = finishMean(sSandG, cSandG);
      ap.l2b_sandwich_g4_rms = finishRms(sSandG2, cSandG);
      ap.max_billoir_gbl_reldiff = maxDiff;
      allResults[rs][pi] = ap;
    } catch (const std::exception& ex) {
#ifdef _OPENMP
#pragma omp critical
#endif
      {
        ++ompErrors;
        if (firstOmpError.empty()) firstOmpError = ex.what();
      }
    } catch (...) {
#ifdef _OPENMP
#pragma omp critical
#endif
      {
        ++ompErrors;
        if (firstOmpError.empty()) firstOmpError = "Unknown exception in grid OpenMP loop";
      }
    }
  }
  if (ompErrors > 0) {
    throw std::runtime_error("Grid OpenMP errors (" + std::to_string(ompErrors) +
                             "): " + firstOmpError);
  }

  // Global worst Billoir vs GBL discrepancy
  double globalMaxRelDiff = 0.0;
  for (const auto& vec : allResults) {
    for (const auto& ap : vec) {
      globalMaxRelDiff = std::max(globalMaxRelDiff, ap.max_billoir_gbl_reldiff);
    }
  }

  // Write JSON output
  std::ofstream ofs(outputJson);
  if (!ofs) throw std::runtime_error("Cannot open output JSON: " + outputJson);
  ofs << std::setprecision(10);
  ofs << "{\n";
  ofs << "  \"label\": \"[THEORETICAL BOUND]\",\n";
  ofs << "  \"schema_version\": 1,\n";
  ofs << "  \"frame\": \"physical_faser_F_mm\",\n";
  ofs << "  \"observable\": \"delta_qop = p_truth * sigma(q/p) [dimensionless]\",\n";
  ofs << "  \"constants\": {\n";
  ofs << "    \"c_B_CODATA_GeV_per_Tm\": " << kCodataGeVPerTm << ",\n";
  ofs << "    \"muon_mass_GeV\": " << kMuonMassGeV << ",\n";
  ofs << "    \"sigma_pitch_um\": " << kSigmaPitchUm << ",\n";
  ofs << "    \"stereo_angle_rad\": " << kStereoAngleRad << ",\n";
  ofs << "    \"B_eff_on_axis_T\": " << bEffOnAxis << ",\n";
  ofs << "    \"G_S3_on_axis_Tm2\": " << gS3Tm2 << ",\n";
  ofs << "    \"L_3st_m\": " << kL3StM << ",\n";
  ofs << "    \"L_4st_m\": " << kL4StM << ",\n";
  ofs << "    \"rk4_step_mm\": " << hMm << ",\n";
  ofs << "    \"sigma_hit_mc_um\": " << hitCfg.sigma_hit_mc_um << ",\n";
  ofs << "    \"sigma_w1_um\": " << hitCfg.sigma_w1_um << ",\n";
  ofs << "    \"sigma_w2_um\": " << hitCfg.sigma_w2_um << ",\n";
  ofs << "    \"sigma_w3p_um\": " << hitCfg.sigma_w3p_um << ",\n";
  ofs << "    \"frac_w1\": " << hitCfg.frac_w1 << ",\n";
  ofs << "    \"frac_w2\": " << hitCfg.frac_w2 << ",\n";
  ofs << "    \"frac_w3p\": " << hitCfg.frac_w3p << ",\n";
  ofs << "    \"mc_width_draws\": " << hitCfg.mc_width_draws << ",\n";
  ofs << "    \"g4_material_loaded\": " << (g4Mat.loaded ? "true" : "false") << ",\n";
  ofs << "    \"n_acts_material_layers\": " << actsMat.layers.size() << ",\n";
  ofs << "    \"n_acts_passive_layers\": " << actsMat.countPassiveLayers() << ",\n";
  ofs << "    \"aperture_aggregation\": \"uniform_area_vogel_disk_rms\",\n";
  ofs << "    \"primary_l2b_material\": \"" << (g4Mat.loaded ? "G4" : "ACTS") << "\",\n";
  ofs << "    \"max_billoir_gbl_reldiff\": " << globalMaxRelDiff << "\n";
  ofs << "  },\n";

  // Momentum grid (emit both p_grid_GeV and p_GeV for full downstream compatibility)
  ofs << "  \"p_grid_GeV\": [";
  for (std::size_t i = 0; i < nP; ++i) {
    if (i > 0) ofs << ", ";
    ofs << pGrid[i];
  }
  ofs << "],\n";
  ofs << "  \"p_GeV\": [";
  for (std::size_t i = 0; i < nP; ++i) {
    if (i > 0) ofs << ", ";
    ofs << pGrid[i];
  }
  ofs << "],\n";

  // Level 0 & Level 1 analytical curves
  auto writeVec = [&](const std::string& key, const std::vector<double>& v, bool comma) {
    ofs << "    \"" << key << "\": [";
    for (std::size_t i = 0; i < v.size(); ++i) {
      if (i > 0) ofs << ", ";
      ofs << v[i];
    }
    ofs << "]" << (comma ? "," : "") << "\n";
  };

  std::vector<double> l0Hi(nP), l0Std(nP), l0Lo(nP);
  std::vector<double> l1Clean(nP), l1Overlap(nP), l1Aperture(nP);
  std::vector<double> l14stPb(nP), l14stNoPb(nP);
  for (std::size_t i = 0; i < nP; ++i) {
    const double p = pGrid[i];
    l0Hi[i] = evalLevel0Delta(p, 3, 0.55, 2.00, 0.1912);
    l0Std[i] = evalLevel0Delta(p, 18, 0.55, 2.00, 0.1140);
    l0Lo[i] = evalLevel0Delta(p, 18, 0.568, 2.38, 0.0714);
    l1Clean[i] = evalLevel13StDelta(p, bEffOnAxis, 0.0241);
    l1Overlap[i] = evalLevel13StDelta(p, bEffOnAxis, 0.0420);
    l1Aperture[i] = evalLevel13StDelta(p, bEffOnAxis, 0.0625);
    l14stPb[i] = evalLevel14StPbDelta(p, fieldFn, 18.046, 0.0241, kSigmaPitchUm, true);
    l14stNoPb[i] = evalLevel14StPbDelta(p, fieldFn, 18.046, 0.0241, kSigmaPitchUm, false);
  }
  ofs << "  \"analytic\": {\n";
  writeVec("L0_hi", l0Hi, true);
  writeVec("L0_std", l0Std, true);
  writeVec("L0_lo", l0Lo, true);
  writeVec("L1_clean", l1Clean, true);
  writeVec("L1_overlap", l1Overlap, true);
  writeVec("L1_aperture", l1Aperture, true);
  writeVec("L1_4st_pb", l14stPb, true);
  writeVec("L1_4st_nopb", l14stNoPb, false);
  ofs << "  },\n";

  // Level 2 ray sets
  ofs << "  \"level2\": {\n";
  for (std::size_t rs = 0; rs < raySets.size(); ++rs) {
    ofs << "    \"" << raySets[rs].name << "\": {\n";
    ofs << "      \"n_rays\": " << raySets[rs].coords.size() << ",\n";
    ofs << "      \"four_station\": " << (raySets[rs].fourStation ? "true" : "false") << ",\n";
    ofs << "      \"include_pb\": " << (raySets[rs].includePb ? "true" : "false") << ",\n";
    auto extract = [&](auto getter) {
      std::vector<double> v(nP);
      for (std::size_t i = 0; i < nP; ++i) v[i] = getter(allResults[rs][i]);
      return v;
    };
    auto writeVec6 = [&](const std::string& key, const std::vector<double>& v, bool comma) {
      ofs << "      \"" << key << "\": [";
      for (std::size_t i = 0; i < v.size(); ++i) {
        if (i > 0) ofs << ", ";
        ofs << v[i];
      }
      ofs << "]" << (comma ? "," : "") << "\n";
    };
    writeVec6("L2a_ACTS_mean", extract([](const AggPoint& a) { return a.l2a_acts_mean; }), true);
    writeVec6("L2a_ACTS_rms", extract([](const AggPoint& a) { return a.l2a_acts_rms; }), true);
    writeVec6("L2a_G4_mean", extract([](const AggPoint& a) { return a.l2a_g4_mean; }), true);
    writeVec6("L2a_G4_rms", extract([](const AggPoint& a) { return a.l2a_g4_rms; }), true);
    writeVec6("L2b_global_ACTS_mean", extract([](const AggPoint& a) { return a.l2b_global_acts_mean; }), true);
    writeVec6("L2b_global_ACTS_rms", extract([](const AggPoint& a) { return a.l2b_global_acts_rms; }), true);
    writeVec6("L2b_global_G4_mean", extract([](const AggPoint& a) { return a.l2b_global_g4_mean; }), true);
    writeVec6("L2b_global_G4_rms", extract([](const AggPoint& a) { return a.l2b_global_g4_rms; }), true);
    writeVec6("L2b_width_ACTS_mean", extract([](const AggPoint& a) { return a.l2b_width_acts_mean; }), true);
    writeVec6("L2b_width_ACTS_rms", extract([](const AggPoint& a) { return a.l2b_width_acts_rms; }), true);
    writeVec6("L2b_width_G4_mean", extract([](const AggPoint& a) { return a.l2b_width_g4_mean; }), true);
    writeVec6("L2b_width_G4_rms", extract([](const AggPoint& a) { return a.l2b_width_g4_rms; }), true);
    writeVec6("L2b_sandwich_ACTS_mean", extract([](const AggPoint& a) { return a.l2b_sandwich_acts_mean; }), true);
    writeVec6("L2b_sandwich_ACTS_rms", extract([](const AggPoint& a) { return a.l2b_sandwich_acts_rms; }), true);
    writeVec6("L2b_sandwich_G4_mean", extract([](const AggPoint& a) { return a.l2b_sandwich_g4_mean; }), true);
    writeVec6("L2b_sandwich_G4_rms", extract([](const AggPoint& a) { return a.l2b_sandwich_g4_rms; }), true);
    writeVec6("max_billoir_gbl_reldiff", extract([](const AggPoint& a) { return a.max_billoir_gbl_reldiff; }), false);
    ofs << "    }" << (rs + 1 < raySets.size() ? "," : "") << "\n";
  }
  ofs << "  },\n";

  // Convenience structured & flat aliases for direct M6 stage13_analyze / stage13_figures ingestion.
  // Uses exact frequentist aperture RMS bound sqrt(E[sigma^2]) on uniform-area r<=85 mm Vogel disk,
  // mapping physical L2b & sandwich curves to true Geant4 material when loaded (ACTS fallback only
  // when --g4-raytrace is omitted), while keeping L2a_ACTS as the exact KF covariance benchmark.
  const bool useG4 = g4Mat.loaded;
  auto extractRs = [&](std::size_t rsIdx, auto getter) {
    std::vector<double> v(nP);
    for (std::size_t i = 0; i < nP; ++i) v[i] = getter(allResults[rsIdx][i]);
    return v;
  };
  auto getL2aActs = [](const AggPoint& a) { return a.l2a_acts_rms; };
  auto getL2aG4 = [&](const AggPoint& a) { return useG4 ? a.l2a_g4_rms : a.l2a_acts_rms; };
  auto getL2bGlob = [&](const AggPoint& a) {
    return useG4 ? a.l2b_global_g4_rms : a.l2b_global_acts_rms;
  };
  auto getL2bWidth = [&](const AggPoint& a) {
    return useG4 ? a.l2b_width_g4_rms : a.l2b_width_acts_rms;
  };
  auto getL2bSand = [&](const AggPoint& a) {
    return useG4 ? a.l2b_sandwich_g4_rms : a.l2b_sandwich_acts_rms;
  };

  auto writeApertureBlock = [&](const std::string& blkName, std::size_t rsIdx, bool comma) {
    ofs << "  \"" << blkName << "\": {\n    \"aperture\": {\n";
    auto writeA = [&](const std::string& k, const std::vector<double>& v, bool c) {
      ofs << "      \"" << k << "\": [";
      for (std::size_t i = 0; i < v.size(); ++i) {
        if (i > 0) ofs << ", ";
        ofs << v[i];
      }
      ofs << "]" << (c ? "," : "") << "\n";
    };
    writeA("L2a_ACTS", extractRs(rsIdx, getL2aActs), true);
    writeA("L2a_G4", extractRs(rsIdx, getL2aG4), true);
    writeA("L2b_global", extractRs(rsIdx, getL2bGlob), true);
    writeA("L2b_width", extractRs(rsIdx, getL2bWidth), true);
    writeA("L2b_sandwich", extractRs(rsIdx, getL2bSand), false);
    ofs << "    }\n  }" << (comma ? "," : "") << "\n";
  };
  writeApertureBlock("3st", kIdx3StAperture, true);
  writeApertureBlock("4st_pb", kIdx4StPbAperture, true);
  writeApertureBlock("4st_no_pb", kIdx4StNoPbAperture, true);

  ofs << "  \"curves_rel_qop\": {\n";
  writeVec("L2a_ACTS_3st", extractRs(kIdx3StAperture, getL2aActs), true);
  writeVec("L2a_G4_3st", extractRs(kIdx3StAperture, getL2aG4), true);
  writeVec("L2b_global_3st", extractRs(kIdx3StAperture, getL2bGlob), true);
  writeVec("L2b_width_3st", extractRs(kIdx3StAperture, getL2bWidth), true);
  writeVec("L2b_sandwich_3st", extractRs(kIdx3StAperture, getL2bSand), true);
  writeVec("L2b_width_4st_pb", extractRs(kIdx4StPbAperture, getL2bWidth), true);
  writeVec("L2a_4st_no_pb", extractRs(kIdx4StNoPbAperture, getL2aG4), true);
  writeVec("crlb_2a_acts_qop", extractRs(kIdx3StAperture, getL2aActs), true);
  writeVec("crlb_2a_g4_qop", extractRs(kIdx3StAperture, getL2aG4), true);
  writeVec("crlb_2b_global_qop", extractRs(kIdx3StAperture, getL2bGlob), true);
  writeVec("crlb_2b_width_qop", extractRs(kIdx3StAperture, getL2bWidth), true);
  writeVec("crlb_2b_sandwich_qop", extractRs(kIdx3StAperture, getL2bSand), false);
  ofs << "  }\n}\n";
  std::cout << "[stage13_crlb_engine] Grid complete (" << nP << " energies x " << raySets.size()
            << " ray sets), max Billoir-vs-GBL rel diff = " << std::scientific
            << globalMaxRelDiff << std::defaultfloat << "\n";
  return (globalMaxRelDiff < 1e-9) ? 0 : 2;
}

// ============================================================================
// 11. Mode 2: Exact OpenMP Per-Track CRLB Attachment (--mode per-track)
// ============================================================================
struct TrackJob {
  bool valid{false};
  int scan_mode{3};
  double p_truth_GeV{0.0};
  double q_true{1.0};
  double x_ref{0.0};
  double y_ref{0.0};
  double z_ref{kZRef3St};
  double tx{0.0};
  double ty{0.0};
  std::vector<WaferInfo> wafers;
  std::vector<double> hitSigmasWidthUm;
};

int runPerTrackMode(const std::string& tracksRootPath,
                    const std::string& outputRootPath,
                    const std::string& fieldPath,
                    const std::string& waferGeomPath,
                    const std::string& actsMatPath,
                    const std::string& g4RaytracePath,
                    const HitErrorConfig& hitCfg,
                    double hMm) {
  FaserFieldTable fmap;
  fmap.load(fieldPath);
  auto fieldFn = [&](const Vec3& r) { return fmap.getField(r); };

  WaferGeometry wgeom;
  wgeom.load(waferGeomPath);

  ActsMaterialMap actsMat;
  actsMat.load(actsMatPath);

  G4MaterialModel g4Mat;
  if (!g4RaytracePath.empty()) g4Mat.load(g4RaytracePath);

  TFile inFile(tracksRootPath.c_str(), "READ");
  if (inFile.IsZombie()) {
    throw std::runtime_error("Cannot open tracks ROOT file: " + tracksRootPath);
  }
  TTree* inTree = dynamic_cast<TTree*>(inFile.Get("tracks_s13"));
  if (!inTree) {
    throw std::runtime_error("TTree 'tracks_s13' not found in: " + tracksRootPath);
  }

  const Long64_t nEntries = inTree->GetEntries();
  std::vector<TrackJob> jobs(static_cast<std::size_t>(nEntries));

  // Read input branches single-threaded into compact job structs
  Char_t b_scan_mode = 3;
  Char_t b_q_true = 1;
  UChar_t b_has_track = 0;
  Double_t b_p_truth = 0.0;
  Float_t b_x0 = 0.0f, b_y0 = 0.0f, b_z0 = 0.0f, b_tx0 = 0.0f, b_ty0 = 0.0f;
  Float_t b_s1x = 0.0f, b_s1y = 0.0f, b_s1z = 0.0f, b_refz = 0.0f;
  Float_t b_tx_fit = 0.0f, b_ty_fit = 0.0f;
  std::vector<std::uint8_t>* v_vol = nullptr;
  std::vector<std::uint8_t>* v_lay = nullptr;
  std::vector<std::uint16_t>* v_sens = nullptr;
  std::vector<std::uint8_t>* v_rdo = nullptr;

  auto bindIfPresent = [&](const char* name, auto* addr) {
    if (inTree->GetBranch(name)) {
      const Int_t rc = inTree->SetBranchAddress(name, addr);
      if (rc < 0) {
        throw std::runtime_error(std::string("TTree::SetBranchAddress failed for branch '") +
                                 name + "' (rc=" + std::to_string(rc) + ")");
      }
    }
  };
  bindIfPresent("scan_mode", &b_scan_mode);
  bindIfPresent("q_true", &b_q_true);
  bindIfPresent("has_track", &b_has_track);
  bindIfPresent("p_truth_GeV", &b_p_truth);
  bindIfPresent("x0_F_mm", &b_x0);
  bindIfPresent("y0_F_mm", &b_y0);
  bindIfPresent("z0_F_mm", &b_z0);
  bindIfPresent("tx0_F", &b_tx0);
  bindIfPresent("ty0_F", &b_ty0);
  bindIfPresent("s1_x_F_mm", &b_s1x);
  bindIfPresent("s1_y_F_mm", &b_s1y);
  bindIfPresent("s1_z_F_mm", &b_s1z);
  bindIfPresent("ref_z_F_mm", &b_refz);
  bindIfPresent("tx_F_fit", &b_tx_fit);
  bindIfPresent("ty_F_fit", &b_ty_fit);
  bindIfPresent("wafer_vol_vec", &v_vol);
  bindIfPresent("wafer_lay_vec", &v_lay);
  bindIfPresent("wafer_sens_vec", &v_sens);
  bindIfPresent("wafer_rdo_vec", &v_rdo);

  for (Long64_t i = 0; i < nEntries; ++i) {
    inTree->GetEntry(i);
    if (b_has_track == 0 || !(b_p_truth > 0.0)) continue;
    TrackJob& job = jobs[static_cast<std::size_t>(i)];
    job.scan_mode = static_cast<int>(b_scan_mode);
    job.p_truth_GeV = b_p_truth;
    job.q_true = (b_q_true >= 0) ? 1.0 : -1.0;
    job.tx = static_cast<double>(b_tx0);
    job.ty = static_cast<double>(b_ty0);

    // Build exact per-track wafer & width vector from stored (vol, lay, sens, rdo_size).
    // Only fall back to nominal ray intersection when wafer_*_vec branches are absent/empty
    // (never fabricate a 24-wafer track for a genuine <5-hit stub).
    const bool hasStoredWafers =
        (v_vol && v_lay && v_sens && !v_vol->empty() &&
         v_vol->size() == v_lay->size() && v_vol->size() == v_sens->size());
    if (hasStoredWafers) {
      const std::size_t nh = v_vol->size();
      std::vector<std::pair<WaferInfo, double>> paired;
      paired.reserve(nh);
      for (std::size_t h = 0; h < nh; ++h) {
        const std::uint64_t key = makeGeoKey((*v_vol)[h], (*v_lay)[h], (*v_sens)[h]);
        auto it = wgeom.byGeoId.find(key);
        if (it == wgeom.byGeoId.end()) continue;
        double sigUm = hitCfg.sigma_hit_mc_um;
        if (v_rdo && h < v_rdo->size()) {
          const int w = static_cast<int>((*v_rdo)[h]);
          if (w <= 1) sigUm = hitCfg.sigma_w1_um;
          else if (w == 2) sigUm = hitCfg.sigma_w2_um;
          else sigUm = hitCfg.sigma_w3p_um;
        }
        paired.emplace_back(wgeom.wafers[it->second], sigUm);
      }
      std::sort(paired.begin(), paired.end(),
                [](const auto& a, const auto& b) { return a.first.center_F.z < b.first.center_F.z; });
      job.wafers.reserve(paired.size());
      job.hitSigmasWidthUm.reserve(paired.size());
      for (const auto& pr : paired) {
        job.wafers.push_back(pr.first);
        job.hitSigmasWidthUm.push_back(pr.second);
      }
    } else {
      // Fallback to geometry intersection at track's S1 (or gun) coordinate
      const double rx = (std::isfinite(b_s1x) && b_s1z != 0.0f) ? b_s1x : b_x0;
      const double ry = (std::isfinite(b_s1y) && b_s1z != 0.0f) ? b_s1y : b_y0;
      job.wafers = wgeom.selectWafersForRay(rx, ry, job.scan_mode == 4, true);
    }
    if (!hasIdentifiableStereoTopology(job.wafers)) continue;

    // Anchor at z_ref just upstream of the track's first hit wafer.
    // Crucially handles Scan 4ST paired 3-station tracks (gun at -1915 mm, hits start at S1 +9.4 mm)
    // by anchoring at S1 entrance instead of propagating un-scattered through the upstream 18 X0 Pb wall.
    const double firstHitZ = job.wafers.front().center_F.z;
    const bool hasIftHits = (firstHitZ < -100.0);
    if (!hasIftHits) {
      job.z_ref = std::min(firstHitZ - 1.0, kZRef3St);
      if (b_z0 > -100.0f && std::isfinite(b_x0) && std::isfinite(b_y0)) {
        const double dz = job.z_ref - static_cast<double>(b_z0);
        job.x_ref = static_cast<double>(b_x0) + job.tx * dz;
        job.y_ref = static_cast<double>(b_y0) + job.ty * dz;
      } else if (std::isfinite(b_s1x) && std::isfinite(b_s1y) && b_s1z > -100.0f) {
        if (std::isfinite(b_tx_fit) && std::abs(b_tx_fit) < 0.5f) job.tx = static_cast<double>(b_tx_fit);
        if (std::isfinite(b_ty_fit) && std::abs(b_ty_fit) < 0.5f) job.ty = static_cast<double>(b_ty_fit);
        const double dz = job.z_ref - static_cast<double>(b_s1z);
        job.x_ref = static_cast<double>(b_s1x) + job.tx * dz;
        job.y_ref = static_cast<double>(b_s1y) + job.ty * dz;
      } else {
        job.x_ref = static_cast<double>(b_x0);
        job.y_ref = static_cast<double>(b_y0);
      }
    } else {
      if (std::isfinite(b_z0) && b_z0 < firstHitZ - 0.5 && b_z0 > -2000.0) {
        job.z_ref = static_cast<double>(b_z0);
        job.x_ref = static_cast<double>(b_x0);
        job.y_ref = static_cast<double>(b_y0);
      } else if (std::isfinite(b_refz) && b_refz < firstHitZ - 0.5 && b_refz > -2000.0) {
        job.z_ref = static_cast<double>(b_refz);
        const double dz = job.z_ref - static_cast<double>(b_z0);
        job.x_ref = static_cast<double>(b_x0) + job.tx * dz;
        job.y_ref = static_cast<double>(b_y0) + job.ty * dz;
      } else {
        job.z_ref = firstHitZ - 10.0;
        const double dz = job.z_ref - static_cast<double>(b_z0);
        job.x_ref = static_cast<double>(b_x0) + job.tx * dz;
        job.y_ref = static_cast<double>(b_y0) + job.ty * dz;
      }
    }
    if (!std::isfinite(job.x_ref) || !std::isfinite(job.y_ref) || !std::isfinite(job.z_ref) ||
        !std::isfinite(job.tx) || !std::isfinite(job.ty) || !std::isfinite(job.p_truth_GeV) ||
        !(job.p_truth_GeV > 0.0) || std::abs(job.tx) >= 2.0 || std::abs(job.ty) >= 2.0) {
      continue;
    }
    // Whenever z_ref sits > 100 mm upstream of firstHitZ (e.g. tracks missing Station 1
    // starting at S2 ~1199 mm or S3 ~2389 mm, or far-upstream gun z0), advance anchor to
    // firstHitZ - 1 mm via one RK4 step so the 5x5 Fisher matrix is never extrapolated
    // backward across a long empty/magnetic lever arm.
    if (firstHitZ - job.z_ref > 100.0) {
      const double targetZ = firstHitZ - 1.0;
      const double kappa = job.q_true / job.p_truth_GeV;
      const RayState stAtStart = stateFromParams(job.x_ref, job.tx, job.y_ref, job.ty, job.z_ref);
      const RayState stAtFirst = propagateRK4ToZ(stAtStart, targetZ, kappa, fieldFn, hMm);
      if (!std::isfinite(stAtFirst.r.x) || !std::isfinite(stAtFirst.r.y) ||
          !std::isfinite(stAtFirst.u.x) || !std::isfinite(stAtFirst.u.y) ||
          !(stAtFirst.u.z > 0.2)) {
        continue;
      }
      job.z_ref = targetZ;
      job.x_ref = stAtFirst.r.x;
      job.y_ref = stAtFirst.r.y;
      job.tx = stAtFirst.u.x / stAtFirst.u.z;
      job.ty = stAtFirst.u.y / stAtFirst.u.z;
      if (!std::isfinite(job.x_ref) || !std::isfinite(job.y_ref) || !std::isfinite(job.z_ref) ||
          !std::isfinite(job.tx) || !std::isfinite(job.ty) ||
          std::abs(job.tx) >= 2.0 || std::abs(job.ty) >= 2.0) {
        continue;
      }
    }
    job.valid = true;
  }

  inTree->ResetBranchAddresses();

  // Compute exact per-track CRLBs in parallel with OpenMP (zero ROOT calls inside loop)
  std::vector<RayCRLBResult> results(static_cast<std::size_t>(nEntries));
  Long64_t ompTrackErrors = 0;
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 64) reduction(+ : ompTrackErrors)
#endif
  for (Long64_t i = 0; i < nEntries; ++i) {
    const TrackJob& job = jobs[static_cast<std::size_t>(i)];
    if (!job.valid) continue;
    try {
      // Check Billoir vs GBL on every 256th valid track for fast continuous audit
      const bool checkGbl = ((i & 255) == 0);
      results[static_cast<std::size_t>(i)] = evaluateRayAllLevels(
          job.z_ref, job.x_ref, job.tx, job.y_ref, job.ty,
          job.p_truth_GeV, job.q_true, job.wafers, job.hitSigmasWidthUm,
          actsMat, g4Mat, hitCfg, fieldFn, hMm, true, checkGbl);
    } catch (...) {
      ++ompTrackErrors;
      results[static_cast<std::size_t>(i)] = RayCRLBResult{};
    }
  }
  if (ompTrackErrors > 0) {
    std::cerr << "[stage13_crlb_engine] WARNING: " << ompTrackErrors
              << " tracks threw numerical exceptions in per-track OpenMP loop (filled with NaN)\n";
  }

  // Write output ROOT file (Zstd compression level 9 if available)
  TFile outFile(outputRootPath.c_str(), "RECREATE");
  if (outFile.IsZombie()) {
    throw std::runtime_error("Cannot create output ROOT file: " + outputRootPath);
  }
  outFile.SetCompressionAlgorithm(ROOT::RCompressionSetting::EAlgorithm::kZSTD);
  outFile.SetCompressionLevel(9);

  TTree* outTree = inTree->CloneTree(0);
  Double_t out_2a_acts = std::numeric_limits<double>::quiet_NaN();
  Double_t out_2a_g4 = std::numeric_limits<double>::quiet_NaN();
  Double_t out_2b_glob = std::numeric_limits<double>::quiet_NaN();
  Double_t out_2b_width = std::numeric_limits<double>::quiet_NaN();
  Double_t out_2b_sand = std::numeric_limits<double>::quiet_NaN();
  Double_t out_2b_glob_acts = std::numeric_limits<double>::quiet_NaN();
  Double_t out_2b_width_acts = std::numeric_limits<double>::quiet_NaN();
  Double_t out_2b_sand_acts = std::numeric_limits<double>::quiet_NaN();
  Double_t out_2b_width_g4 = std::numeric_limits<double>::quiet_NaN();
  Double_t out_2b_sand_g4 = std::numeric_limits<double>::quiet_NaN();
  Double_t out_reldiff = std::numeric_limits<double>::quiet_NaN();

  outTree->Branch("crlb_2a_acts_qop", &out_2a_acts, "crlb_2a_acts_qop/D");
  outTree->Branch("crlb_2a_g4_qop", &out_2a_g4, "crlb_2a_g4_qop/D");
  outTree->Branch("crlb_2b_global_qop", &out_2b_glob, "crlb_2b_global_qop/D");
  outTree->Branch("crlb_2b_width_qop", &out_2b_width, "crlb_2b_width_qop/D");
  outTree->Branch("crlb_2b_sandwich_qop", &out_2b_sand, "crlb_2b_sandwich_qop/D");
  outTree->Branch("crlb_2b_global_acts_qop", &out_2b_glob_acts, "crlb_2b_global_acts_qop/D");
  outTree->Branch("crlb_2b_width_acts_qop", &out_2b_width_acts, "crlb_2b_width_acts_qop/D");
  outTree->Branch("crlb_2b_sandwich_acts_qop", &out_2b_sand_acts, "crlb_2b_sandwich_acts_qop/D");
  outTree->Branch("crlb_2b_width_g4_qop", &out_2b_width_g4, "crlb_2b_width_g4_qop/D");
  outTree->Branch("crlb_2b_sandwich_g4_qop", &out_2b_sand_g4, "crlb_2b_sandwich_g4_qop/D");
  outTree->Branch("crlb_billoir_gbl_reldiff", &out_reldiff, "crlb_billoir_gbl_reldiff/D");

  const bool useG4 = g4Mat.loaded;
  double maxGblDiff = 0.0;
  Long64_t worstGblEntry = -1;
  Long64_t nValid = 0;
  for (Long64_t i = 0; i < nEntries; ++i) {
    inTree->GetEntry(i);
    const auto& r = results[static_cast<std::size_t>(i)];
    out_2a_acts = r.sigma_2a_acts_qop;
    out_2a_g4 = useG4 ? r.sigma_2a_g4_qop : r.sigma_2a_acts_qop;
    // Primary physical L2b & Huber-White sandwich branches use true Geant4 material when loaded
    out_2b_glob = useG4 ? r.sigma_2b_global_g4_qop : r.sigma_2b_global_acts_qop;
    out_2b_width = useG4 ? r.sigma_2b_width_g4_qop : r.sigma_2b_width_acts_qop;
    out_2b_sand = useG4 ? r.sigma_2b_sandwich_g4_qop : r.sigma_2b_sandwich_acts_qop;
    out_2b_glob_acts = r.sigma_2b_global_acts_qop;
    out_2b_width_acts = r.sigma_2b_width_acts_qop;
    out_2b_sand_acts = r.sigma_2b_sandwich_acts_qop;
    out_2b_width_g4 = r.sigma_2b_width_g4_qop;
    out_2b_sand_g4 = r.sigma_2b_sandwich_g4_qop;
    out_reldiff = r.rel_diff_billoir_gbl;
    if (std::isfinite(out_2a_acts)) ++nValid;
    if (std::isfinite(out_reldiff) && out_reldiff > maxGblDiff) {
      maxGblDiff = out_reldiff;
      worstGblEntry = i;
    }
    outTree->Fill();
  }
  outTree->Write();

  // Preserve hits_micro tree if present in input ROOT file
  if (TTree* hitsIn = dynamic_cast<TTree*>(inFile.Get("hits_micro"))) {
    TTree* hitsOut = hitsIn->CloneTree(-1, "fast");
    hitsOut->Write();
  }
  outFile.Close();
  inFile.Close();

  std::cout << "[stage13_crlb_engine] Per-track complete: " << nValid << "/" << nEntries
            << " valid tracks, max sampled Billoir-vs-GBL rel diff = "
            << std::scientific << maxGblDiff << std::defaultfloat << "\n";
  if (maxGblDiff >= 1e-9 && worstGblEntry >= 0) {
    const auto& wj = jobs[static_cast<std::size_t>(worstGblEntry)];
    const auto& wr = results[static_cast<std::size_t>(worstGblEntry)];
    std::cerr << "[stage13_crlb_engine] ERROR: Billoir-vs-GBL rel diff "
              << std::scientific << maxGblDiff << " >= 1e-9 at entry=" << worstGblEntry
              << " M=" << wj.wafers.size()
              << " firstHitZ=" << std::fixed << std::setprecision(2)
              << (wj.wafers.empty() ? 0.0 : wj.wafers.front().center_F.z)
              << " lastHitZ=" << (wj.wafers.empty() ? 0.0 : wj.wafers.back().center_F.z)
              << " z_ref=" << wj.z_ref
              << " p_truth=" << wj.p_truth_GeV
              << " sigma_2a_acts=" << std::scientific << wr.sigma_2a_acts_qop
              << std::defaultfloat << "\n";
  }
  return (maxGblDiff < 1e-9) ? 0 : 2;
}

void parseCsvTriple(const std::string& s, double& a, double& b, double& c) {
  std::stringstream ss(s);
  std::string tok;
  std::vector<double> vals;
  while (std::getline(ss, tok, ',')) {
    if (!tok.empty()) vals.push_back(std::stod(tok));
  }
  if (vals.size() != 3) {
    throw std::runtime_error("--sigma-by-width expects 3 comma-separated um values: w1,w2,w3p");
  }
  a = vals[0];
  b = vals[1];
  c = vals[2];
}

void printUsage(const char* prog) {
  std::cerr
      << "Usage:\n"
      << "  " << prog << " --self-test [--field-map <path>] [--output <json>]\n"
      << "  " << prog << " --mode grid --field-map <root> --wafer-geom <json> "
      << "--acts-material <json.gz> --g4-raytrace <json> "
      << "--sigma-hit-mc-um <v> --sigma-w1-um <v> --sigma-w2-um <v> --sigma-w3p-um <v> "
      << "--output <crlb_grid.json> [--step-mm 0.5] [--threads 8]\n"
      << "  " << prog << " --mode per-track --tracks-root <in.root> --output-root <out.root> "
      << "--field-map <root> --wafer-geom <json> --acts-material <json.gz> "
      << "[--g4-raytrace <json>] --sigma-hit-mc-um <v> --sigma-by-width <w1,w2,w3p> "
      << "[--step-mm 0.5] [--threads 8]\n";
}

}  // namespace

int main(int argc, char** argv) {
  std::string mode;
  std::string fieldPath =
      "/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/"
      "MagneticFieldMaps/FaserFieldTable_v2.root";
  std::string waferGeomPath;
  std::string actsMatPath;
  std::string g4RaytracePath;
  std::string tracksRootPath;
  std::string outputJson;
  std::string outputRoot;
  HitErrorConfig hitCfg;
  double hMm = 0.5;
  int nThreads = 0;

  try {
    for (int i = 1; i < argc; ++i) {
      const std::string arg = argv[i];
      auto needVal = [&](const std::string& flag) -> std::string {
        if (i + 1 >= argc) throw std::runtime_error("Missing value for " + flag);
        return argv[++i];
      };
      if (arg == "--self-test") mode = "self-test";
      else if (arg == "--mode") mode = needVal(arg);
      else if (arg == "--field-map") fieldPath = needVal(arg);
      else if (arg == "--wafer-geom") waferGeomPath = needVal(arg);
      else if (arg == "--acts-material") actsMatPath = needVal(arg);
      else if (arg == "--g4-raytrace") g4RaytracePath = needVal(arg);
      else if (arg == "--tracks-root") tracksRootPath = needVal(arg);
      else if (arg == "--output") outputJson = needVal(arg);
      else if (arg == "--output-root") outputRoot = needVal(arg);
      else if (arg == "--sigma-hit-mc-um") hitCfg.sigma_hit_mc_um = std::stod(needVal(arg));
      else if (arg == "--sigma-w1-um") hitCfg.sigma_w1_um = std::stod(needVal(arg));
      else if (arg == "--sigma-w2-um") hitCfg.sigma_w2_um = std::stod(needVal(arg));
      else if (arg == "--sigma-w3p-um") hitCfg.sigma_w3p_um = std::stod(needVal(arg));
      else if (arg == "--sigma-by-width") {
        parseCsvTriple(needVal(arg), hitCfg.sigma_w1_um, hitCfg.sigma_w2_um, hitCfg.sigma_w3p_um);
      } else if (arg == "--frac-w1") hitCfg.frac_w1 = std::stod(needVal(arg));
      else if (arg == "--frac-w2") hitCfg.frac_w2 = std::stod(needVal(arg));
      else if (arg == "--frac-w3p") hitCfg.frac_w3p = std::stod(needVal(arg));
      else if (arg == "--mc-width-draws") hitCfg.mc_width_draws = std::stoi(needVal(arg));
      else if (arg == "--step-mm") hMm = std::stod(needVal(arg));
      else if (arg == "--threads") nThreads = std::stoi(needVal(arg));
      else if (arg == "-h" || arg == "--help") {
        printUsage(argv[0]);
        return 0;
      } else {
        throw std::runtime_error("Unknown argument: " + arg);
      }
    }

    auto requirePositive = [](const char* label, double val) {
      if (!std::isfinite(val) || !(val > 0.0)) {
        throw std::runtime_error(std::string(label) + " must be finite and > 0");
      }
    };
    requirePositive("--sigma-hit-mc-um", hitCfg.sigma_hit_mc_um);
    requirePositive("--sigma-w1-um", hitCfg.sigma_w1_um);
    requirePositive("--sigma-w2-um", hitCfg.sigma_w2_um);
    requirePositive("--sigma-w3p-um", hitCfg.sigma_w3p_um);
    requirePositive("--step-mm", hMm);
    if (!std::isfinite(hitCfg.frac_w1) || !std::isfinite(hitCfg.frac_w2) ||
        !std::isfinite(hitCfg.frac_w3p) || hitCfg.frac_w1 < 0.0 ||
        hitCfg.frac_w2 < 0.0 || hitCfg.frac_w3p < 0.0 ||
        !((hitCfg.frac_w1 + hitCfg.frac_w2 + hitCfg.frac_w3p) > 0.0)) {
      throw std::runtime_error("--frac-w1/w2/w3p must be finite, >= 0, and have positive sum");
    }
    if (hitCfg.mc_width_draws < 1) {
      throw std::runtime_error("--mc-width-draws must be >= 1");
    }
    if (nThreads < 0) {
      throw std::runtime_error("--threads must be >= 0");
    }

#ifdef _OPENMP
    if (nThreads > 0) omp_set_num_threads(nThreads);
#else
    (void)nThreads;
#endif

    if (mode == "self-test") {
      return runSelfTests(fieldPath, outputJson);
    }
    if (mode == "grid") {
      if (actsMatPath.empty() || outputJson.empty()) {
        throw std::runtime_error("--mode grid requires --acts-material and --output");
      }
      return runGridMode(fieldPath, waferGeomPath, actsMatPath, g4RaytracePath,
                         hitCfg, hMm, outputJson);
    }
    if (mode == "per-track") {
      if (tracksRootPath.empty() || outputRoot.empty() ||
          waferGeomPath.empty() || actsMatPath.empty()) {
        throw std::runtime_error(
            "--mode per-track requires --tracks-root, --output-root, --wafer-geom, --acts-material");
      }
      return runPerTrackMode(tracksRootPath, outputRoot, fieldPath, waferGeomPath,
                             actsMatPath, g4RaytracePath, hitCfg, hMm);
    }

    printUsage(argv[0]);
    return 1;
  } catch (const std::exception& ex) {
    std::cerr << "[stage13_crlb_engine] ERROR: " << ex.what() << "\n";
    return 1;
  }
}
