// Stage 13 High-Speed C++17 Worker Tuple & Microscopic Hit-Residual Reducer.
//
// Reads per-arm scratch ROOT files (`*_ckf_summary.root` and `*_ckf1_summary.root`),
// `truth_gun.json`, and M1's 192-wafer geometry table (`wafer_geometry_FASERNU04.json`)
// in a single fast pass, producing:
//   1. One Zstd-9 compressed compact ROOT file (`< 1.2 MB/shard`) containing:
//        - `tracks_s13`  (1 row per (source_entry, arm_id, stage), stage in {0:ckf, 1:ckf1, 2:merge})
//        - `hits_micro`  (1 row per primary-matched cluster on primary_hit_arm, 100% sign-bug-free)
//        - `stage13_schema_json` (TNamed provenance & schema metadata)
//   2. One compact `summary.json` with shard provenance, exact event/track/refit-fallback counts,
//      sign-free hit residual stats (inclusive, by side, by station, by cluster width 1/2/>=3),
//      front-vs-back stereo wafer correlation rho(r_side0, r_side1), and per-arm/stage resolution.
//
// HARD GUARDRAILS (roadmap/09_gluckstern_resolution_plan.md & AGENTS.md):
//   - Sign-bug-free 3D strip residual:
//       du_hit_mc_mm    = (r_clus_F - r_sihit_F) . phiAxis_F
//       du_hit_check_mm = locX_clus - hitPhiDirection * siHitLocY
//     cross-checked to < 0.1 um across all 192 wafers.
//   - Exact 1-to-1 sequential cursor alignment between `ckf_summary.root` (1 entry/event)
//     and `ckf1_summary.root` (1 entry per selected track refit call), asserting
//     `ckf1.event_nr == ckf.event_nr` on every entry and faithfully copying pre-refit CKF
//     on refit failure/fallback (`CKF2.cxx:328`).
//   - Exact `MergeTracksAlg.cxx:97-107` ordering (larger n_meas, tie-broken by smaller chi2_ndof,
//     stable fwd preference on exact tie).
//   - Explicit Active-to-FASER frame inverse F = (-z_A, y_A, x_A) for rotated arms and
//     identity F = (x_A, y_A, z_A) for unrotated arms.
//   - Collision-proof EventKey = (shard_hash, source_entry); never deduplicates by `event_nr`.

#include <Compression.h>
#include <TFile.h>
#include <TNamed.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <numeric>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <sys/stat.h>
#include <tuple>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace {

constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
constexpr float kNaNf = std::numeric_limits<float>::quiet_NaN();
constexpr double kDuCheckTolMm = 1.0e-4;  // 0.1 um cross-check tolerance
constexpr double kPhiPlusOne = 0.8413447460685429;   // Phi(+1)
constexpr double kPhiMinusOne = 0.15865525393145707;  // Phi(-1)

// =============================================================================
// Minimal Zero-Dependency Strict JSON Parser (RFC 8259 subset for M1/M3 JSON)
// =============================================================================
struct JsonVal {
  enum class Type { Null, Bool, Number, String, Array, Object };
  Type type = Type::Null;
  bool bval = false;
  double nval = 0.0;
  std::string sval;
  std::vector<JsonVal> aval;
  std::map<std::string, JsonVal> oval;

  bool isNull() const { return type == Type::Null; }
  bool isNumber() const { return type == Type::Number; }
  bool isString() const { return type == Type::String; }
  bool isArray() const { return type == Type::Array; }
  bool isObject() const { return type == Type::Object; }

  const JsonVal* find(const std::string& key) const {
    if (type != Type::Object) return nullptr;
    auto it = oval.find(key);
    return (it == oval.end()) ? nullptr : &it->second;
  }

  double reqNum(const std::string& key) const {
    const JsonVal* v = find(key);
    if (!v || !v->isNumber()) {
      throw std::runtime_error("JSON missing numeric key: " + key);
    }
    return v->nval;
  }

  double optNum(const std::string& key, double defVal) const {
    const JsonVal* v = find(key);
    if (!v || v->isNull()) return defVal;
    if (!v->isNumber()) {
      throw std::runtime_error("JSON key '" + key + "' is not numeric");
    }
    return v->nval;
  }
};

class JsonParser {
 public:
  explicit JsonParser(std::string text) : s_(std::move(text)), pos_(0) {}

  JsonVal parse() {
    skipWs();
    JsonVal v = parseValue();
    skipWs();
    if (pos_ != s_.size()) {
      throw std::runtime_error("Trailing characters in JSON at offset " + std::to_string(pos_));
    }
    return v;
  }

 private:
  std::string s_;
  size_t pos_;

  void skipWs() {
    while (pos_ < s_.size() && std::isspace(static_cast<unsigned char>(s_[pos_]))) {
      ++pos_;
    }
  }

  char peek() const {
    if (pos_ >= s_.size()) {
      throw std::runtime_error("Unexpected end of JSON input");
    }
    return s_[pos_];
  }

  char get() {
    char c = peek();
    ++pos_;
    return c;
  }

  JsonVal parseValue() {
    skipWs();
    char c = peek();
    if (c == '{') return parseObject();
    if (c == '[') return parseArray();
    if (c == '"') {
      JsonVal v;
      v.type = JsonVal::Type::String;
      v.sval = parseString();
      return v;
    }
    if (c == 't' || c == 'f') return parseBool();
    if (c == 'n') return parseNull();
    if (c == '-' || std::isdigit(static_cast<unsigned char>(c))) return parseNumber();
    throw std::runtime_error(std::string("Unexpected JSON token '") + c + "' at offset " + std::to_string(pos_));
  }

  JsonVal parseObject() {
    JsonVal v;
    v.type = JsonVal::Type::Object;
    get();  // '{'
    skipWs();
    if (peek() == '}') {
      get();
      return v;
    }
    while (true) {
      skipWs();
      if (peek() != '"') {
        throw std::runtime_error("Expected string key in JSON object at offset " + std::to_string(pos_));
      }
      std::string key = parseString();
      skipWs();
      if (get() != ':') {
        throw std::runtime_error("Expected ':' in JSON object at offset " + std::to_string(pos_));
      }
      v.oval[std::move(key)] = parseValue();
      skipWs();
      char sep = get();
      if (sep == '}') break;
      if (sep != ',') {
        throw std::runtime_error("Expected ',' or '}' in JSON object at offset " + std::to_string(pos_));
      }
    }
    return v;
  }

  JsonVal parseArray() {
    JsonVal v;
    v.type = JsonVal::Type::Array;
    get();  // '['
    skipWs();
    if (peek() == ']') {
      get();
      return v;
    }
    while (true) {
      v.aval.push_back(parseValue());
      skipWs();
      char sep = get();
      if (sep == ']') break;
      if (sep != ',') {
        throw std::runtime_error("Expected ',' or ']' in JSON array at offset " + std::to_string(pos_));
      }
    }
    return v;
  }

  std::string parseString() {
    if (get() != '"') {
      throw std::runtime_error("Expected '\"' starting JSON string");
    }
    std::string out;
    while (pos_ < s_.size()) {
      char c = get();
      if (c == '"') return out;
      if (c == '\\') {
        char e = get();
        switch (e) {
          case '"':  out.push_back('"'); break;
          case '\\': out.push_back('\\'); break;
          case '/':  out.push_back('/'); break;
          case 'b':  out.push_back('\b'); break;
          case 'f':  out.push_back('\f'); break;
          case 'n':  out.push_back('\n'); break;
          case 'r':  out.push_back('\r'); break;
          case 't':  out.push_back('\t'); break;
          case 'u': {
            if (pos_ + 4 > s_.size()) {
              throw std::runtime_error("Truncated \\u escape in JSON string");
            }
            unsigned int cp = 0;
            for (int k = 0; k < 4; ++k) {
              char h = get();
              cp <<= 4;
              if (h >= '0' && h <= '9') cp |= static_cast<unsigned int>(h - '0');
              else if (h >= 'a' && h <= 'f') cp |= static_cast<unsigned int>(10 + (h - 'a'));
              else if (h >= 'A' && h <= 'F') cp |= static_cast<unsigned int>(10 + (h - 'A'));
              else throw std::runtime_error("Invalid hex digit in \\u escape");
            }
            if (cp < 0x80) out.push_back(static_cast<char>(cp));
            else out.push_back('?');
            break;
          }
          default:
            throw std::runtime_error(std::string("Unknown JSON escape \\") + e);
        }
      } else {
        out.push_back(c);
      }
    }
    throw std::runtime_error("Unterminated JSON string");
  }

  JsonVal parseBool() {
    JsonVal v;
    v.type = JsonVal::Type::Bool;
    if (s_.compare(pos_, 4, "true") == 0) {
      pos_ += 4;
      v.bval = true;
      return v;
    }
    if (s_.compare(pos_, 5, "false") == 0) {
      pos_ += 5;
      v.bval = false;
      return v;
    }
    throw std::runtime_error("Invalid boolean literal in JSON at offset " + std::to_string(pos_));
  }

  JsonVal parseNull() {
    if (s_.compare(pos_, 4, "null") == 0) {
      pos_ += 4;
      return JsonVal{};
    }
    throw std::runtime_error("Invalid null literal in JSON at offset " + std::to_string(pos_));
  }

  JsonVal parseNumber() {
    const char* start = s_.c_str() + pos_;
    char* end = nullptr;
    const double val = std::strtod(start, &end);
    if (end == start) {
      throw std::runtime_error("Invalid number in JSON at offset " + std::to_string(pos_));
    }
    pos_ = static_cast<size_t>(end - s_.c_str());
    JsonVal v;
    v.type = JsonVal::Type::Number;
    v.nval = val;
    return v;
  }
};

JsonVal loadJsonFile(const std::string& path) {
  std::ifstream ifs(path);
  if (!ifs.is_open()) {
    throw std::runtime_error("Failed to open JSON file: " + path);
  }
  std::ostringstream ss;
  ss << ifs.rdbuf();
  JsonParser parser(ss.str());
  return parser.parse();
}

// =============================================================================
// Core Utilities: Frame Transforms, Barcodes, JSON Output, Robust Stats
// =============================================================================
inline bool fileExists(const std::string& path) {
  struct stat st;
  return (::stat(path.c_str(), &st) == 0) && S_ISREG(st.st_mode);
}

inline uint64_t canonicalBarcode(uint64_t raw_bc) {
  // Guard against RootTrajectorySummaryWriterTool writing -9 or NaNint into uint64_t
  if (raw_bc == 0ULL || raw_bc == static_cast<uint64_t>(-9) || raw_bc > 1000000000000ULL) {
    return 0ULL;
  }
  return raw_bc % 1000000ULL;
}

inline int8_t pdgToCharge(int pdg) {
  switch (pdg) {
    case 11:
    case 13:
    case 15:
    case -211:
    case -321:
    case -2212:
      return -1;
    case -11:
    case -13:
    case -15:
    case 211:
    case 321:
    case 2212:
      return +1;
    default:
      return 0;
  }
}

// Exact inverse of FaserActs::toActiveFrame:
//   Rotated   : A = (z_F, y_F, -x_F)  <=>  F = (-z_A, y_A, x_A)
//   Unrotated : A = (x_F, y_F,  z_F)  <=>  F = ( x_A, y_A, z_A)
inline void activeToFaserVec(double ax, double ay, double az, bool rotated,
                             double& fx, double& fy, double& fz) {
  if (rotated) {
    fx = -az;
    fy = ay;
    fz = ax;
  } else {
    fx = ax;
    fy = ay;
    fz = az;
  }
}

inline void activeDirToFaserUnit(double phi, double theta, bool rotated,
                                 double& fx, double& fy, double& fz) {
  if (!std::isfinite(phi) || !std::isfinite(theta)) {
    fx = kNaN;
    fy = kNaN;
    fz = kNaN;
    return;
  }
  const double st = std::sin(theta);
  const double dx = st * std::cos(phi);
  const double dy = st * std::sin(phi);
  const double dz = std::cos(theta);
  activeToFaserVec(dx, dy, dz, rotated, fx, fy, fz);
}

inline void activeDirToFaserSlopes(double phi, double theta, bool rotated,
                                   double& tx_f, double& ty_f) {
  double fx = kNaN, fy = kNaN, fz = kNaN;
  activeDirToFaserUnit(phi, theta, rotated, fx, fy, fz);
  if (std::isfinite(fz) && std::abs(fz) > 1.0e-12) {
    tx_f = fx / fz;
    ty_f = fy / fz;
  } else {
    tx_f = kNaN;
    ty_f = kNaN;
  }
}

inline uint64_t fnv1a64String(const std::string& s) {
  uint64_t h = 14695981039346656037ULL;
  for (unsigned char c : s) {
    h ^= static_cast<uint64_t>(c);
    h *= 1099511628211ULL;
  }
  return h;
}

inline uint64_t packWaferKey(uint32_t vol, uint32_t lay, uint32_t sens) {
  return (static_cast<uint64_t>(vol) << 32) |
         (static_cast<uint64_t>(lay) << 16) |
         static_cast<uint64_t>(sens);
}

inline uint64_t packModuleKey(int station, int layer, int row, int module) {
  return (static_cast<uint64_t>(station + 16) << 24) |
         (static_cast<uint64_t>(layer + 16) << 16) |
         (static_cast<uint64_t>(row + 16) << 8) |
         static_cast<uint64_t>(module + 16);
}

inline uint8_t clampU8(size_t v) {
  return static_cast<uint8_t>(std::min<size_t>(v, 255U));
}

inline uint16_t clampU16(size_t v) {
  return static_cast<uint16_t>(std::min<size_t>(v, 65535U));
}

std::string jsonFloat(double x) {
  if (!std::isfinite(x)) return "null";
  std::ostringstream oss;
  oss << std::setprecision(10) << x;
  return oss.str();
}

std::string jsonEscape(const std::string& s) {
  std::ostringstream oss;
  for (char c : s) {
    switch (c) {
      case '"':  oss << "\\\""; break;
      case '\\': oss << "\\\\"; break;
      case '\n': oss << "\\n"; break;
      case '\r': oss << "\\r"; break;
      case '\t': oss << "\\t"; break;
      default:   oss << c; break;
    }
  }
  return oss.str();
}

struct DistSummary {
  size_t n = 0;
  double mean = kNaN;
  double median = kNaN;
  double iqr68_half = kNaN;
  double core3s_sigma = kNaN;
  double core3s_keep_frac = kNaN;
  double rms = kNaN;  // sample standard deviation (ddof=1)
};

double quantileSorted(const std::vector<double>& sorted, double q) {
  const size_t n = sorted.size();
  if (n == 0) return kNaN;
  if (n == 1) return sorted[0];
  const double pos = q * static_cast<double>(n - 1);
  const size_t lo = static_cast<size_t>(std::floor(pos));
  const size_t hi = std::min(n - 1, lo + 1);
  const double frac = pos - static_cast<double>(lo);
  return sorted[lo] * (1.0 - frac) + sorted[hi] * frac;
}

DistSummary computeDistSummary(const std::vector<double>& vals) {
  DistSummary ds;
  std::vector<double> v;
  v.reserve(vals.size());
  for (double x : vals) {
    if (std::isfinite(x)) v.push_back(x);
  }
  ds.n = v.size();
  if (ds.n == 0) return ds;

  std::sort(v.begin(), v.end());
  ds.median = quantileSorted(v, 0.5);
  ds.iqr68_half = 0.5 * (quantileSorted(v, kPhiPlusOne) - quantileSorted(v, kPhiMinusOne));

  auto meanAndStd = [](const std::vector<double>& arr) -> std::pair<double, double> {
    const size_t m = arr.size();
    if (m == 0) return {kNaN, kNaN};
    double sum = 0.0;
    for (double x : arr) sum += x;
    const double mu = sum / static_cast<double>(m);
    if (m < 2) return {mu, 0.0};
    double s2 = 0.0;
    for (double x : arr) {
      const double d = x - mu;
      s2 += d * d;
    }
    return {mu, std::sqrt(s2 / static_cast<double>(m - 1))};
  };

  auto [mu0, sd0] = meanAndStd(v);
  ds.mean = mu0;
  ds.rms = sd0;

  // Iterative 3-sigma clipped Gaussian core (converged to < 1e-4)
  std::vector<double> cur = v;
  double prev_sd = sd0;
  double cur_mu = mu0;
  for (int iter = 0; iter < 50; ++iter) {
    if (cur.size() < 4 || !std::isfinite(prev_sd) || prev_sd <= 0.0) break;
    const double cut = 3.0 * prev_sd;
    std::vector<double> nxt;
    nxt.reserve(cur.size());
    for (double x : cur) {
      if (std::abs(x - cur_mu) <= cut) nxt.push_back(x);
    }
    if (nxt.size() == cur.size() || nxt.size() < 4) break;
    auto [nmu, nsd] = meanAndStd(nxt);
    cur = std::move(nxt);
    cur_mu = nmu;
    const double rel = (prev_sd > 0.0) ? std::abs(nsd - prev_sd) / prev_sd : 0.0;
    prev_sd = nsd;
    if (rel < 1.0e-4) break;
  }
  ds.core3s_sigma = prev_sd;
  ds.core3s_keep_frac = static_cast<double>(cur.size()) / static_cast<double>(ds.n);
  return ds;
}

void writeDistSummaryJson(std::ostream& os, const DistSummary& ds, const std::string& unitSuffix) {
  os << "{"
     << "\"n\": " << ds.n
     << ", \"mean" << unitSuffix << "\": " << jsonFloat(ds.mean)
     << ", \"median" << unitSuffix << "\": " << jsonFloat(ds.median)
     << ", \"iqr68_half" << unitSuffix << "\": " << jsonFloat(ds.iqr68_half)
     << ", \"core3s_sigma" << unitSuffix << "\": " << jsonFloat(ds.core3s_sigma)
     << ", \"core3s_keep_frac\": " << jsonFloat(ds.core3s_keep_frac)
     << ", \"rms" << unitSuffix << "\": " << jsonFloat(ds.rms)
     << "}";
}

struct PairCorrStats {
  size_t n_pairs = 0;
  double pearson_r = kNaN;
  double spearman_r = kNaN;
  double sum_x = 0.0;
  double sum_y = 0.0;
  double sum_xx = 0.0;
  double sum_yy = 0.0;
  double sum_xy = 0.0;
};

double pearsonFromVectors(const std::vector<double>& x, const std::vector<double>& y) {
  const size_t n = std::min(x.size(), y.size());
  if (n < 2) return kNaN;
  double mx = 0.0, my = 0.0;
  for (size_t i = 0; i < n; ++i) {
    mx += x[i];
    my += y[i];
  }
  mx /= static_cast<double>(n);
  my /= static_cast<double>(n);
  double sxx = 0.0, syy = 0.0, sxy = 0.0;
  for (size_t i = 0; i < n; ++i) {
    const double dx = x[i] - mx;
    const double dy = y[i] - my;
    sxx += dx * dx;
    syy += dy * dy;
    sxy += dx * dy;
  }
  const double denom = std::sqrt(sxx * syy);
  return (denom > 0.0) ? (sxy / denom) : kNaN;
}

std::vector<double> computeAverageRanks(const std::vector<double>& vals) {
  const size_t n = vals.size();
  std::vector<size_t> order(n);
  std::iota(order.begin(), order.end(), 0);
  std::sort(order.begin(), order.end(), [&](size_t a, size_t b) { return vals[a] < vals[b]; });
  std::vector<double> ranks(n, 0.0);
  size_t i = 0;
  while (i < n) {
    size_t j = i + 1;
    while (j < n && vals[order[j]] == vals[order[i]]) ++j;
    const double avgRank = 0.5 * static_cast<double>(i + j - 1) + 1.0;
    for (size_t k = i; k < j; ++k) ranks[order[k]] = avgRank;
    i = j;
  }
  return ranks;
}

PairCorrStats computePairCorr(const std::vector<std::pair<double, double>>& pairs) {
  PairCorrStats out;
  std::vector<double> xs, ys;
  xs.reserve(pairs.size());
  ys.reserve(pairs.size());
  for (const auto& p : pairs) {
    if (std::isfinite(p.first) && std::isfinite(p.second)) {
      xs.push_back(p.first);
      ys.push_back(p.second);
      out.sum_x += p.first;
      out.sum_y += p.second;
      out.sum_xx += p.first * p.first;
      out.sum_yy += p.second * p.second;
      out.sum_xy += p.first * p.second;
    }
  }
  out.n_pairs = xs.size();
  if (out.n_pairs >= 2) {
    out.pearson_r = pearsonFromVectors(xs, ys);
    out.spearman_r = pearsonFromVectors(computeAverageRanks(xs), computeAverageRanks(ys));
  }
  return out;
}

void writePairCorrJson(std::ostream& os, const PairCorrStats& c) {
  os << "{"
     << "\"n_pairs\": " << c.n_pairs
     << ", \"pearson_r\": " << jsonFloat(c.pearson_r)
     << ", \"spearman_r\": " << jsonFloat(c.spearman_r)
     << ", \"sum_x_mm\": " << jsonFloat(c.sum_x)
     << ", \"sum_y_mm\": " << jsonFloat(c.sum_y)
     << ", \"sum_xx_mm2\": " << jsonFloat(c.sum_xx)
     << ", \"sum_yy_mm2\": " << jsonFloat(c.sum_yy)
     << ", \"sum_xy_mm2\": " << jsonFloat(c.sum_xy)
     << "}";
}

// =============================================================================
// Wafer Geometry Table (M1) & Truth Gun Table (M3)
// =============================================================================
struct WaferInfo {
  int8_t station = -1;
  int8_t layer = -1;
  int8_t row = -1;
  int8_t module = 0;
  int8_t side = -1;
  uint32_t volume_id = 0;
  uint32_t layer_id = 0;
  uint32_t sensitive_id = 0;
  std::array<double, 3> center_F_mm = {0.0, 0.0, 0.0};
  std::array<double, 3> phiAxis_F = {0.0, 1.0, 0.0};
  double hitPhiDirection = 1.0;
};

std::unordered_map<uint64_t, WaferInfo> loadWaferGeometry(const std::string& path) {
  const JsonVal root = loadJsonFile(path);
  const JsonVal* arr = root.isArray() ? &root : root.find("wafers");
  if (!arr || !arr->isArray() || arr->aval.empty()) {
    throw std::runtime_error("wafer_geometry JSON missing non-empty 'wafers' array: " + path);
  }
  std::unordered_map<uint64_t, WaferInfo> table;
  table.reserve(arr->aval.size() * 2);
  for (const auto& item : arr->aval) {
    if (!item.isObject()) throw std::runtime_error("Non-object element in wafers array");
    WaferInfo w;
    w.station = static_cast<int8_t>(std::llround(item.reqNum("station")));
    w.layer = static_cast<int8_t>(std::llround(item.reqNum("layer")));
    w.row = static_cast<int8_t>(std::llround(item.reqNum("row")));
    w.module = static_cast<int8_t>(std::llround(item.reqNum("module")));
    w.side = static_cast<int8_t>(std::llround(item.reqNum("side")));
    w.volume_id = static_cast<uint32_t>(std::llround(item.reqNum("volume_id")));
    w.layer_id = static_cast<uint32_t>(std::llround(item.reqNum("layer_id")));
    w.sensitive_id = static_cast<uint32_t>(std::llround(item.reqNum("sensitive_id")));
    w.hitPhiDirection = item.reqNum("hitPhiDirection");
    if (std::abs(std::abs(w.hitPhiDirection) - 1.0) > 1.0e-3) {
      throw std::runtime_error("Invalid hitPhiDirection (expected +/-1) in wafer geometry");
    }

    auto parseVec3 = [&](const std::string& key, std::array<double, 3>& dst) {
      const JsonVal* vec = item.find(key);
      if (!vec || !vec->isArray() || vec->aval.size() != 3) {
        throw std::runtime_error("Wafer missing 3-vector '" + key + "'");
      }
      for (size_t k = 0; k < 3; ++k) {
        if (!vec->aval[k].isNumber() || !std::isfinite(vec->aval[k].nval)) {
          throw std::runtime_error("Non-finite coordinate in '" + key + "'");
        }
        dst[k] = vec->aval[k].nval;
      }
    };
    parseVec3("center_F_mm", w.center_F_mm);
    parseVec3("phiAxis_F", w.phiAxis_F);
    const double nrm = std::sqrt(w.phiAxis_F[0] * w.phiAxis_F[0] +
                                 w.phiAxis_F[1] * w.phiAxis_F[1] +
                                 w.phiAxis_F[2] * w.phiAxis_F[2]);
    if (!std::isfinite(nrm) || std::abs(nrm - 1.0) > 1.0e-3) {
      throw std::runtime_error("phiAxis_F is not a unit vector for wafer " +
                               std::to_string(w.volume_id) + "/" +
                               std::to_string(w.layer_id) + "/" +
                               std::to_string(w.sensitive_id));
    }
    for (double& c : w.phiAxis_F) c /= nrm;

    const uint64_t key = packWaferKey(w.volume_id, w.layer_id, w.sensitive_id);
    if (!table.emplace(key, w).second) {
      throw std::runtime_error("Duplicate (volume_id, layer_id, sensitive_id) in wafer geometry");
    }
  }
  return table;
}

struct TruthGunEvent {
  int32_t source_entry = -1;
  uint32_t event_nr = 0;
  uint64_t barcode = 0;
  int32_t pdg = 0;
  int8_t charge = 0;
  double x0_F_mm = kNaN;
  double y0_F_mm = kNaN;
  double z0_F_mm = kNaN;
  double px0_GeV = kNaN;
  double py0_GeV = kNaN;
  double pz0_GeV = kNaN;
  double p0_GeV = kNaN;
  double tx0_F = kNaN;
  double ty0_F = kNaN;
  // Optional exact local G4 truth momenta if provided by M3
  double p_g4_s1_GeV = kNaN;
  double p_g4_ift_GeV = kNaN;
};

std::unordered_map<int32_t, TruthGunEvent> loadTruthGunJson(const std::string& path,
                                                            int32_t defaultPdg,
                                                            double defaultBeamP) {
  const JsonVal root = loadJsonFile(path);
  const JsonVal* arr = nullptr;
  if (root.isArray()) {
    arr = &root;
  } else if (root.isObject()) {
    for (const char* k : {"events", "truth", "records", "particles"}) {
      const JsonVal* cand = root.find(k);
      if (cand && cand->isArray()) {
        arr = cand;
        break;
      }
    }
  }
  if (!arr || !arr->isArray()) {
    throw std::runtime_error("truth_gun.json must be a JSON array or contain an 'events' array: " + path);
  }

  std::unordered_map<int32_t, TruthGunEvent> out;
  out.reserve(arr->aval.size() * 2);
  for (size_t idx = 0; idx < arr->aval.size(); ++idx) {
    const JsonVal& item = arr->aval[idx];
    if (!item.isObject()) throw std::runtime_error("Non-object element in truth_gun.json");
    TruthGunEvent ev;
    ev.source_entry = static_cast<int32_t>(std::llround(item.optNum("source_entry", static_cast<double>(idx))));
    ev.event_nr = static_cast<uint32_t>(std::llround(item.optNum("event_nr", static_cast<double>(ev.source_entry))));
    const double bcNum = item.optNum("barcode", item.optNum("primary_barcode", 0.0));
    ev.barcode = (bcNum > 0.0) ? canonicalBarcode(static_cast<uint64_t>(std::llround(bcNum))) : 0ULL;
    ev.pdg = static_cast<int32_t>(std::llround(item.optNum("pdg", static_cast<double>(defaultPdg))));
    const double qNum = item.optNum("charge", item.optNum("q_true", static_cast<double>(pdgToCharge(ev.pdg))));
    ev.charge = static_cast<int8_t>(std::llround(qNum));
    ev.x0_F_mm = item.optNum("x0_F", item.optNum("x0_F_mm", kNaN));
    ev.y0_F_mm = item.optNum("y0_F", item.optNum("y0_F_mm", kNaN));
    ev.z0_F_mm = item.optNum("z0_F", item.optNum("z0_F_mm", kNaN));
    ev.px0_GeV = item.optNum("px0_GeV", kNaN);
    ev.py0_GeV = item.optNum("py0_GeV", kNaN);
    ev.pz0_GeV = item.optNum("pz0_GeV", kNaN);
    ev.p0_GeV = item.optNum("p0_GeV", item.optNum("p_prod_GeV", item.optNum("p_truth_GeV", defaultBeamP)));
    if (!std::isfinite(ev.p0_GeV) && std::isfinite(ev.px0_GeV) && std::isfinite(ev.py0_GeV) && std::isfinite(ev.pz0_GeV)) {
      ev.p0_GeV = std::sqrt(ev.px0_GeV * ev.px0_GeV + ev.py0_GeV * ev.py0_GeV + ev.pz0_GeV * ev.pz0_GeV);
    }
    ev.tx0_F = item.optNum("tx0_F", (std::isfinite(ev.px0_GeV) && std::isfinite(ev.pz0_GeV) && std::abs(ev.pz0_GeV) > 1e-12)
                                        ? (ev.px0_GeV / ev.pz0_GeV)
                                        : kNaN);
    ev.ty0_F = item.optNum("ty0_F", (std::isfinite(ev.py0_GeV) && std::isfinite(ev.pz0_GeV) && std::abs(ev.pz0_GeV) > 1e-12)
                                        ? (ev.py0_GeV / ev.pz0_GeV)
                                        : kNaN);
    ev.p_g4_s1_GeV = item.optNum("p_g4_s1_GeV", item.optNum("p_disc_st1_GeV", kNaN));
    ev.p_g4_ift_GeV = item.optNum("p_g4_ift_GeV", kNaN);

    if (!out.emplace(ev.source_entry, ev).second) {
      throw std::runtime_error("Duplicate source_entry in truth_gun.json: " + std::to_string(ev.source_entry));
    }
  }
  return out;
}

// =============================================================================
// Arm Metadata, Track Representation & Event Caches
// =============================================================================
struct ArmSpec {
  std::string name;
  int16_t arm_id = 0;
  bool frame_rot = true;
  bool is_4st_arm = false;
  std::string ckf_path;
  std::string ckf1_path;
};

int16_t canonicalArmId(const std::string& arm, int16_t& nextCustomId) {
  static const std::map<std::string, int16_t> kKnown = {
      {"rot_3st_fwd", 0},
      {"rot_3st_bwd", 1},
      {"rot_3st_fwd_prior100", 2},
      {"rot_3st_fwd_prior10k", 3},
      {"unrot_3st_fwd", 4},
      {"rot_4st_fwd", 5},
      {"rot_4st_bwd", 6},
      {"rot_3st_fwd_paired", 7},
      {"unrot_4st_fwd", 8},
  };
  auto it = kKnown.find(arm);
  if (it != kKnown.end()) return it->second;
  return nextCustomId++;
}

bool inferArmFrameRot(const std::string& arm) {
  if (arm.rfind("unrot", 0) == 0 || arm.find("_unrot") != std::string::npos) {
    return false;
  }
  return true;
}

bool inferArmIs4St(const std::string& arm, int8_t scanMode) {
  if (arm.find("4st") != std::string::npos) return true;
  if (arm.find("3st") != std::string::npos) return false;
  return (scanMode == 4);
}

std::string resolveSummaryFile(const std::string& recoDir, const std::string& arm, bool isCkf1) {
  std::vector<std::string> candidates;
  if (!isCkf1) {
    candidates = {
        recoDir + "/" + arm + "_ckf_summary.root",
        recoDir + "/" + arm + "_track_summary_ckf.root",
        recoDir + "/" + arm + "_summary.root",
    };
  } else {
    candidates = {
        recoDir + "/" + arm + "_ckf1_summary.root",
        recoDir + "/" + arm + "_track_summary_ckf1.root",
        recoDir + "/" + arm + "_summary_ckf1.root",
    };
  }
  for (const auto& p : candidates) {
    if (fileExists(p)) return p;
  }
  return "";
}

struct InputMeasInfo {
  uint32_t vol = 0;
  uint32_t lay = 0;
  uint32_t sens = 0;
  uint8_t rdo_size = 0;
};

struct PrimaryEventCache {
  int32_t source_entry = 0;
  uint32_t event_nr = 0;
  uint64_t primary_bc = 0;
  float s1_x_F_mm = kNaNf;
  float s1_y_F_mm = kNaNf;
  float s1_z_F_mm = kNaNf;
  uint16_t n_sihits_primary = 0;
  uint8_t n_sihits_s1 = 0;
  uint8_t n_sihits_s2 = 0;
  uint8_t n_sihits_s3 = 0;
  uint8_t n_sihits_ift = 0;
  // sl.index() -> (vol, lay, sens, rdo_size) from primary_hit_arm (writeMeasurements=True)
  std::unordered_map<int, InputMeasInfo> input_meas_by_idx;
};

struct TrackHitEntry {
  uint8_t vol = 0;
  uint8_t lay = 0;
  uint16_t sens = 0;
  uint8_t rdo = 0;
  double z_F = 0.0;
};

struct TrackRec {
  bool has_track = false;
  bool refit_ok = false;
  bool is_good95 = false;
  uint32_t track_nr = 0;
  uint16_t n_meas = 0;
  uint16_t n_outliers = 0;
  uint16_t n_holes = 0;
  uint16_t ndf = 0;
  float chi2_ndof = kNaNf;
  float rmax_hit_mm = kNaNf;
  uint16_t n_maj_hits = 0;
  uint64_t maj_bc = 0;
  float purity = 0.0f;
  int8_t q_reco = 0;
  double qop_fit = kNaN;
  double err_qop_fit = kNaN;
  double p_reco_GeV = kNaN;
  double t_p_extrap_GeV = kNaN;
  float loc0_fit_mm = kNaNf;
  float loc1_fit_mm = kNaNf;
  float tx_F_fit = kNaNf;
  float ty_F_fit = kNaNf;
  float ref_z_F_mm = kNaNf;
  uint8_t n_clus_w1 = 0;
  uint8_t n_clus_w2 = 0;
  uint8_t n_clus_w3p = 0;
  float f_2strip = kNaNf;
  std::vector<uint8_t> wafer_vol_vec;
  std::vector<uint8_t> wafer_lay_vec;
  std::vector<uint16_t> wafer_sens_vec;
  std::vector<uint8_t> wafer_rdo_vec;
};

void populateHitVectorsAndWidths(TrackRec& trk, std::vector<TrackHitEntry>& hits) {
  // Canonical ascending z_F order (tie-break by vol, lay, sens) for stage13_crlb_engine
  std::sort(hits.begin(), hits.end(), [](const TrackHitEntry& a, const TrackHitEntry& b) {
    if (a.z_F != b.z_F) return a.z_F < b.z_F;
    if (a.vol != b.vol) return a.vol < b.vol;
    if (a.lay != b.lay) return a.lay < b.lay;
    return a.sens < b.sens;
  });

  trk.wafer_vol_vec.clear();
  trk.wafer_lay_vec.clear();
  trk.wafer_sens_vec.clear();
  trk.wafer_rdo_vec.clear();
  trk.wafer_vol_vec.reserve(hits.size());
  trk.wafer_lay_vec.reserve(hits.size());
  trk.wafer_sens_vec.reserve(hits.size());
  trk.wafer_rdo_vec.reserve(hits.size());

  size_t nw1 = 0, nw2 = 0, nw3p = 0;
  for (const auto& h : hits) {
    trk.wafer_vol_vec.push_back(h.vol);
    trk.wafer_lay_vec.push_back(h.lay);
    trk.wafer_sens_vec.push_back(h.sens);
    trk.wafer_rdo_vec.push_back(h.rdo);
    if (h.rdo == 1) ++nw1;
    else if (h.rdo == 2) ++nw2;
    else if (h.rdo >= 3) ++nw3p;
  }
  trk.n_clus_w1 = clampU8(nw1);
  trk.n_clus_w2 = clampU8(nw2);
  trk.n_clus_w3p = clampU8(nw3p);
  const size_t nKnown = nw1 + nw2 + nw3p;
  trk.f_2strip = (nKnown > 0) ? static_cast<float>(static_cast<double>(nw2) / static_cast<double>(nKnown))
                              : kNaNf;
}

// Primary-track selection ranking (NO reco charge or momentum in matching!)
bool isBetterCandidate(const TrackRec& a, const TrackRec& b, uint64_t primaryBc) {
  const bool aMatch = (primaryBc > 0 && a.maj_bc == primaryBc && a.purity >= 0.70f);
  const bool bMatch = (primaryBc > 0 && b.maj_bc == primaryBc && b.purity >= 0.70f);
  if (aMatch != bMatch) return aMatch;

  const bool aMaj = (primaryBc > 0 && a.maj_bc == primaryBc);
  const bool bMaj = (primaryBc > 0 && b.maj_bc == primaryBc);
  if (aMaj != bMaj) return aMaj;

  if (a.is_good95 != b.is_good95) return a.is_good95;
  if (a.n_maj_hits != b.n_maj_hits) return a.n_maj_hits > b.n_maj_hits;
  if (a.n_meas != b.n_meas) return a.n_meas > b.n_meas;

  const double ca = std::isfinite(a.chi2_ndof) ? static_cast<double>(a.chi2_ndof) : 1.0e18;
  const double cb = std::isfinite(b.chi2_ndof) ? static_cast<double>(b.chi2_ndof) : 1.0e18;
  if (ca != cb) return ca < cb;
  return a.track_nr < b.track_nr;
}

// Exact MergeTracksAlg.cxx:97-107 ordering: larger n_meas, tie-broken by smaller chi2_ndof
// (fwd is inserted before bwd into std::list::sort -> stable fwd tie-break).
bool mergePreferFwd(const TrackRec& fwd, const TrackRec& bwd) {
  if (fwd.has_track && !bwd.has_track) return true;
  if (!fwd.has_track && bwd.has_track) return false;
  if (fwd.n_meas > bwd.n_meas) return true;
  if (fwd.n_meas < bwd.n_meas) return false;
  const double cf = std::isfinite(fwd.chi2_ndof) ? static_cast<double>(fwd.chi2_ndof) : 1.0e18;
  const double cb = std::isfinite(bwd.chi2_ndof) ? static_cast<double>(bwd.chi2_ndof) : 1.0e18;
  if (cf < cb) return true;
  if (cb < cf) return false;
  return true;  // exact tie -> fwd wins (stable list order in MergeTracksAlg)
}

struct StageStats {
  Long64_t n_rows = 0;
  Long64_t n_has_track = 0;
  Long64_t n_good95 = 0;
  Long64_t n_good95_matched_p07 = 0;
  Long64_t n_refit_ok = 0;
  Long64_t n_refit_fallback = 0;
  Long64_t n_charge_misid = 0;
  Long64_t n_merge_chose_fwd = 0;
  Long64_t n_merge_chose_bwd = 0;
  Long64_t n_merge_neither = 0;
  std::vector<double> res_qop_norm_g95;
  std::vector<double> pull_qop_true_g95;
  std::vector<double> err_qop_fit_g95;
  std::vector<double> p_reco_rel_g95;
};

struct ArmStats {
  std::string arm_name;
  int16_t arm_id = 0;
  bool frame_rot = true;
  bool is_4st_arm = false;
  std::string ckf_file;
  std::string ckf1_file;
  Long64_t n_events = 0;
  Long64_t n_events_multi_track = 0;
  Long64_t n_ckf_tracks_total = 0;
  Long64_t n_ckf1_entries = 0;
  Long64_t n_refit_ok_all = 0;
  Long64_t n_refit_fallback_all = 0;
  Long64_t n_refit_skipped_lt_min = 0;
  std::map<int, StageStats> stages;  // 0, 1, (optional 2)
};

// =============================================================================
// CLI Argument Parsing
// =============================================================================
struct Config {
  std::string recoDir;
  std::string truthJson;
  std::string waferGeomJson;
  std::string shardId;
  std::string scanModeStr;
  int8_t scanMode = 3;
  double beamPGeV = kNaN;
  int32_t pdg = 0;
  std::vector<std::string> arms;
  std::string primaryHitArm;
  std::string outputRoot;
  std::string outputJson;
  int32_t expectedEvents = -1;
  std::string datasetId = "stage13_muon_gun";
  std::string calypsoGitSha = "17d5d485789c67ff384141cfd1882231fce3e28f";
  uint16_t minRefitMeasurements = 12U;
  bool allowMissingCkf1 = false;
};

std::vector<std::string> splitCsv(const std::string& s) {
  std::vector<std::string> out;
  std::stringstream ss(s);
  std::string tok;
  while (std::getline(ss, tok, ',')) {
    // Trim surrounding whitespace
    size_t b = 0;
    while (b < tok.size() && std::isspace(static_cast<unsigned char>(tok[b]))) ++b;
    size_t e = tok.size();
    while (e > b && std::isspace(static_cast<unsigned char>(tok[e - 1]))) --e;
    if (e > b) out.push_back(tok.substr(b, e - b));
  }
  return out;
}

Config parseArgs(int argc, char** argv) {
  Config cfg;
  for (int i = 1; i < argc; ++i) {
    std::string arg = argv[i];
    auto next = [&]() -> std::string {
      if (i + 1 >= argc) throw std::runtime_error("Missing value for argument: " + arg);
      return argv[++i];
    };
    if (arg == "--reco-dir") cfg.recoDir = next();
    else if (arg == "--truth-json") cfg.truthJson = next();
    else if (arg == "--wafer-geom") cfg.waferGeomJson = next();
    else if (arg == "--shard-id") cfg.shardId = next();
    else if (arg == "--scan-mode") cfg.scanModeStr = next();
    else if (arg == "--beam-p-gev") cfg.beamPGeV = std::stod(next());
    else if (arg == "--pdg") cfg.pdg = std::stoi(next());
    else if (arg == "--arms") cfg.arms = splitCsv(next());
    else if (arg == "--primary-hit-arm") cfg.primaryHitArm = next();
    else if (arg == "--output-root") cfg.outputRoot = next();
    else if (arg == "--output-json") cfg.outputJson = next();
    else if (arg == "--expected-events") cfg.expectedEvents = std::stoi(next());
    else if (arg == "--dataset-id") cfg.datasetId = next();
    else if (arg == "--calypso-git-sha") cfg.calypsoGitSha = next();
    else if (arg == "--min-refit-meas") cfg.minRefitMeasurements = clampU16(std::stoul(next()));
    else if (arg == "--allow-missing-ckf1") cfg.allowMissingCkf1 = true;
    else throw std::runtime_error("Unknown CLI argument: " + arg);
  }

  if (cfg.recoDir.empty() || cfg.truthJson.empty() || cfg.waferGeomJson.empty() ||
      cfg.shardId.empty() || cfg.scanModeStr.empty() || cfg.arms.empty() ||
      cfg.primaryHitArm.empty() || cfg.outputRoot.empty() || cfg.outputJson.empty()) {
    throw std::runtime_error(
        "Missing required arguments. Required: --reco-dir --truth-json --wafer-geom "
        "--shard-id --scan-mode --beam-p-gev --pdg --arms --primary-hit-arm "
        "--output-root --output-json");
  }
  if (!std::isfinite(cfg.beamPGeV) || cfg.beamPGeV <= 0.0) {
    throw std::runtime_error("--beam-p-gev must be a finite positive number");
  }
  if (cfg.pdg == 0) {
    throw std::runtime_error("--pdg must be non-zero (e.g. 13 or -13)");
  }
  if (cfg.scanModeStr == "3st" || cfg.scanModeStr == "3") {
    cfg.scanModeStr = "3st";
    cfg.scanMode = 3;
  } else if (cfg.scanModeStr == "4st" || cfg.scanModeStr == "4") {
    cfg.scanModeStr = "4st";
    cfg.scanMode = 4;
  } else {
    throw std::runtime_error("--scan-mode must be '3st' or '4st', got: " + cfg.scanModeStr);
  }
  if (std::find(cfg.arms.begin(), cfg.arms.end(), cfg.primaryHitArm) == cfg.arms.end()) {
    throw std::runtime_error("--primary-hit-arm '" + cfg.primaryHitArm + "' not found in --arms");
  }
  return cfg;
}

// =============================================================================
// Reader Helper for RootTrajectorySummaryWriterTool TTrees
// =============================================================================
struct SummaryReader {
  std::unique_ptr<TFile> file;
  TTree* tree = nullptr;
  Long64_t nEntries = 0;

  UInt_t event_nr = 0;
  bool has_event_nr = false;

  // SiHits (event-level)
  std::vector<double>* siHitLocX = nullptr;
  std::vector<double>* siHitLocY = nullptr;
  std::vector<double>* siHitGloX = nullptr;
  std::vector<double>* siHitGloY = nullptr;
  std::vector<double>* siHitGloZ = nullptr;
  std::vector<unsigned int>* siHitStation = nullptr;
  std::vector<unsigned int>* siHitVolume = nullptr;
  std::vector<unsigned int>* siHitLayer = nullptr;
  std::vector<unsigned int>* siHitSensitive = nullptr;
  std::vector<uint64_t>* siHitParticleId = nullptr;
  std::vector<int>* siHitParticleIsFiducial = nullptr;
  std::vector<double>* siHitParticleTheta = nullptr;
  std::vector<double>* siHitParticlePhi = nullptr;
  bool has_sihits = false;
  bool has_sihit_dir = false;

  // Input measurements (event-level, writeMeasurements=True)
  std::vector<double>* inLocX = nullptr;
  std::vector<double>* inGloX = nullptr;
  std::vector<double>* inGloY = nullptr;
  std::vector<double>* inGloZ = nullptr;
  std::vector<unsigned int>* inVol = nullptr;
  std::vector<unsigned int>* inLay = nullptr;
  std::vector<unsigned int>* inSens = nullptr;
  std::vector<unsigned int>* inNPart = nullptr;
  std::vector<unsigned int>* inRDOSize = nullptr;
  std::vector<uint64_t>* inPid = nullptr;
  std::vector<int>* inIdx = nullptr;
  bool has_input_meas = false;

  // Per-track 1D vectors
  std::vector<uint32_t>* track_nr = nullptr;
  std::vector<unsigned int>* nMeasurements = nullptr;
  std::vector<unsigned int>* nOutliers = nullptr;
  std::vector<unsigned int>* nHoles = nullptr;
  std::vector<float>* chi2Sum = nullptr;
  std::vector<unsigned int>* NDF = nullptr;
  std::vector<double>* rMax_hit = nullptr;
  std::vector<unsigned int>* nMajorityHits = nullptr;
  std::vector<uint64_t>* majorityParticleId = nullptr;
  std::vector<float>* t_p = nullptr;
  std::vector<bool>* hasFittedParams = nullptr;
  std::vector<float>* surface_x = nullptr;
  std::vector<float>* surface_y = nullptr;
  std::vector<float>* surface_z = nullptr;
  std::vector<float>* eLOC0_fit = nullptr;
  std::vector<float>* eLOC1_fit = nullptr;
  std::vector<float>* ePHI_fit = nullptr;
  std::vector<float>* eTHETA_fit = nullptr;
  std::vector<float>* eQOP_fit = nullptr;
  std::vector<float>* err_eQOP_fit = nullptr;

  bool has_outliers = false;
  bool has_holes = false;
  bool has_maj_hits = false;
  bool has_maj_id = false;
  bool has_t_p = false;
  bool has_surf = false;
  bool has_loc0 = false;
  bool has_loc1 = false;
  bool has_phi = false;
  bool has_theta = false;
  bool has_err_qop = false;

  // Per-track 2D vectors
  std::vector<std::vector<double>>* measChi2 = nullptr;
  std::vector<std::vector<double>>* measVol = nullptr;
  std::vector<std::vector<double>>* measLay = nullptr;
  std::vector<std::vector<int>>* measIdx = nullptr;
  std::vector<std::vector<unsigned int>>* measSens = nullptr;
  std::vector<std::vector<unsigned int>>* measRDOSize = nullptr;

  bool has_meas_chi2 = false;
  bool has_meas_vol = false;
  bool has_meas_lay = false;
  bool has_meas_idx = false;
  bool has_meas_sens = false;
  bool has_meas_rdo = false;

  void open(const std::string& path, bool needMicroHits) {
    file.reset(TFile::Open(path.c_str(), "READ"));
    if (!file || file->IsZombie()) {
      throw std::runtime_error("Cannot open ROOT summary file: " + path);
    }
    tree = dynamic_cast<TTree*>(file->Get("tree"));
    if (!tree) tree = dynamic_cast<TTree*>(file->Get("tracksummary"));
    if (!tree) {
      throw std::runtime_error("Missing 'tree' in ROOT summary file: " + path);
    }
    nEntries = tree->GetEntries();

    tree->SetBranchStatus("*", 0);
    auto bindOpt = [&](const char* name, auto* addr) -> bool {
      if (!tree->GetBranch(name)) return false;
      tree->SetBranchStatus(name, 1);
      return tree->SetBranchAddress(name, addr) >= 0;
    };
    auto bindReq = [&](const char* name, auto* addr) {
      if (!bindOpt(name, addr)) {
        throw std::runtime_error(std::string("Missing required branch '") + name + "' in " + path);
      }
    };

    has_event_nr = bindOpt("event_nr", &event_nr);
    bindReq("track_nr", &track_nr);
    bindReq("nMeasurements", &nMeasurements);
    has_outliers = bindOpt("nOutliers", &nOutliers);
    has_holes = bindOpt("nHoles", &nHoles);
    bindReq("chi2Sum", &chi2Sum);
    bindReq("NDF", &NDF);
    bindReq("rMax_hit", &rMax_hit);
    bindReq("hasFittedParams", &hasFittedParams);
    bindReq("eQOP_fit", &eQOP_fit);
    has_err_qop = bindOpt("err_eQOP_fit", &err_eQOP_fit);
    has_maj_hits = bindOpt("nMajorityHits", &nMajorityHits);
    has_maj_id = bindOpt("majorityParticleId", &majorityParticleId);
    has_t_p = bindOpt("t_p", &t_p);
    has_surf = bindOpt("surface_x", &surface_x) &&
               bindOpt("surface_y", &surface_y) &&
               bindOpt("surface_z", &surface_z);
    has_loc0 = bindOpt("eLOC0_fit", &eLOC0_fit);
    has_loc1 = bindOpt("eLOC1_fit", &eLOC1_fit);
    has_phi = bindOpt("ePHI_fit", &ePHI_fit);
    has_theta = bindOpt("eTHETA_fit", &eTHETA_fit);

    has_meas_chi2 = bindOpt("measurementChi2", &measChi2);
    has_meas_vol = bindOpt("measurementVolume", &measVol);
    has_meas_lay = bindOpt("measurementLayer", &measLay);
    has_meas_idx = bindOpt("measurementIndex", &measIdx);
    has_meas_sens = bindOpt("measurementSensitive", &measSens);
    has_meas_rdo = bindOpt("measurementRDOSize", &measRDOSize);

    if (needMicroHits) {
      has_sihits =
          bindOpt("siHitLocX", &siHitLocX) &&
          bindOpt("siHitLocY", &siHitLocY) &&
          bindOpt("siHitGloX", &siHitGloX) &&
          bindOpt("siHitGloY", &siHitGloY) &&
          bindOpt("siHitGloZ", &siHitGloZ) &&
          bindOpt("siHitStation", &siHitStation) &&
          bindOpt("siHitVolume", &siHitVolume) &&
          bindOpt("siHitLayer", &siHitLayer) &&
          bindOpt("siHitSensitive", &siHitSensitive) &&
          bindOpt("siHitParticleId", &siHitParticleId) &&
          bindOpt("siHitParticleIsFiducial", &siHitParticleIsFiducial);
      has_sihit_dir =
          bindOpt("siHitParticleTheta", &siHitParticleTheta) &&
          bindOpt("siHitParticlePhi", &siHitParticlePhi);

      has_input_meas =
          bindOpt("inputMeasurementLocX", &inLocX) &&
          bindOpt("inputMeasurementGloX", &inGloX) &&
          bindOpt("inputMeasurementGloY", &inGloY) &&
          bindOpt("inputMeasurementGloZ", &inGloZ) &&
          bindOpt("inputMeasurementVolume", &inVol) &&
          bindOpt("inputMeasurementLayer", &inLay) &&
          bindOpt("inputMeasurementSensitive", &inSens) &&
          bindOpt("inputMeasurementNumParticles", &inNPart) &&
          bindOpt("inputMeasurementRDOSize", &inRDOSize) &&
          bindOpt("inputMeasurementParticleId", &inPid) &&
          bindOpt("inputMeasurementIndex", &inIdx);
    }
  }
};

// Extract one track record from the currently loaded entry of `rdr` at index `t`.
TrackRec extractTrackRec(const SummaryReader& rdr,
                         size_t t,
                         bool frameRot,
                         bool refitOkFlag,
                         const std::unordered_map<uint64_t, WaferInfo>& waferMap,
                         const std::unordered_map<int, InputMeasInfo>* eventInputMeas,
                         const TrackRec* fallbackParentCkf) {
  TrackRec trk;
  const bool hf = (*rdr.hasFittedParams)[t];
  const unsigned int nm = (*rdr.nMeasurements)[t];
  const unsigned int nout = (rdr.has_outliers && rdr.nOutliers && t < rdr.nOutliers->size()) ? (*rdr.nOutliers)[t] : 0U;
  const unsigned int nhol = (rdr.has_holes && rdr.nHoles && t < rdr.nHoles->size()) ? (*rdr.nHoles)[t] : 0U;
  const unsigned int ndf_v = (*rdr.NDF)[t];
  const double chi2_v = static_cast<double>((*rdr.chi2Sum)[t]);
  const double c2ndf = (ndf_v > 0 && std::isfinite(chi2_v)) ? (chi2_v / static_cast<double>(ndf_v)) : kNaN;
  const double rmax_v = (*rdr.rMax_hit)[t];
  const double qop_v = static_cast<double>((*rdr.eQOP_fit)[t]);
  const bool invalid_qop = (!hf) || (!std::isfinite(qop_v)) || (std::abs(qop_v) <= 0.0);

  trk.has_track = true;
  trk.refit_ok = refitOkFlag;
  trk.track_nr = (rdr.track_nr && t < rdr.track_nr->size()) ? (*rdr.track_nr)[t] : static_cast<uint32_t>(t);
  trk.n_meas = clampU16(nm);
  trk.n_outliers = clampU16(nout);
  trk.n_holes = clampU16(nhol);
  trk.ndf = clampU16(ndf_v);
  trk.chi2_ndof = static_cast<float>(c2ndf);
  trk.rmax_hit_mm = static_cast<float>(rmax_v);
  trk.q_reco = invalid_qop ? 0 : ((qop_v > 0.0) ? +1 : -1);
  trk.qop_fit = hf ? qop_v : kNaN;
  trk.err_qop_fit = (hf && rdr.has_err_qop && rdr.err_eQOP_fit && t < rdr.err_eQOP_fit->size())
                        ? static_cast<double>((*rdr.err_eQOP_fit)[t])
                        : kNaN;
  trk.p_reco_GeV = invalid_qop ? kNaN : (1.0 / std::abs(qop_v));
  trk.is_good95 = hf && (!invalid_qop) && (nm >= 12U) && (ndf_v > 0U) &&
                  std::isfinite(c2ndf) && (c2ndf < 25.0) &&
                  std::isfinite(rmax_v) && (rmax_v < 95.0);

  const unsigned int nmaj = (rdr.has_maj_hits && rdr.nMajorityHits && t < rdr.nMajorityHits->size())
                                ? (*rdr.nMajorityHits)[t]
                                : 0U;
  trk.n_maj_hits = clampU16(nmaj);
  trk.maj_bc = (rdr.has_maj_id && rdr.majorityParticleId && t < rdr.majorityParticleId->size())
                   ? canonicalBarcode((*rdr.majorityParticleId)[t])
                   : 0ULL;
  trk.purity = (nm > 0U) ? static_cast<float>(static_cast<double>(nmaj) / static_cast<double>(nm)) : 0.0f;
  trk.t_p_extrap_GeV = (rdr.has_t_p && rdr.t_p && t < rdr.t_p->size())
                           ? static_cast<double>((*rdr.t_p)[t])
                           : kNaN;

  trk.loc0_fit_mm = (hf && rdr.has_loc0 && rdr.eLOC0_fit && t < rdr.eLOC0_fit->size())
                        ? (*rdr.eLOC0_fit)[t]
                        : kNaNf;
  trk.loc1_fit_mm = (hf && rdr.has_loc1 && rdr.eLOC1_fit && t < rdr.eLOC1_fit->size())
                        ? (*rdr.eLOC1_fit)[t]
                        : kNaNf;
  if (hf && rdr.has_phi && rdr.has_theta && rdr.ePHI_fit && rdr.eTHETA_fit &&
      t < rdr.ePHI_fit->size() && t < rdr.eTHETA_fit->size()) {
    double tx = kNaN, ty = kNaN;
    activeDirToFaserSlopes(static_cast<double>((*rdr.ePHI_fit)[t]),
                           static_cast<double>((*rdr.eTHETA_fit)[t]),
                           frameRot, tx, ty);
    trk.tx_F_fit = static_cast<float>(tx);
    trk.ty_F_fit = static_cast<float>(ty);
  }
  if (hf && rdr.has_surf && rdr.surface_x && rdr.surface_y && rdr.surface_z &&
      t < rdr.surface_x->size() && t < rdr.surface_y->size() && t < rdr.surface_z->size()) {
    double sx = 0.0, sy = 0.0, sz = 0.0;
    activeToFaserVec((*rdr.surface_x)[t], (*rdr.surface_y)[t], (*rdr.surface_z)[t],
                     frameRot, sx, sy, sz);
    trk.ref_z_F_mm = static_cast<float>(sz);
  }

  // Extract per-hit (vol, lay, sens, rdo_size)
  std::vector<TrackHitEntry> hits;
  if (rdr.has_meas_vol && rdr.has_meas_lay && rdr.measVol && rdr.measLay &&
      t < rdr.measVol->size() && t < rdr.measLay->size()) {
    const auto& vVol = (*rdr.measVol)[t];
    const auto& vLay = (*rdr.measLay)[t];
    const size_t nH = std::min(vVol.size(), vLay.size());
    hits.reserve(nH);

    // If this is a refit track (fallbackParentCkf != nullptr) and writeMeasurements=False on ckf1,
    // prepare a consumable pool of (vol, lay) -> (sens, rdo, z_F) from the aligned pre-refit CKF track.
    std::vector<bool> parentUsed;
    const bool useParentPool =
        (fallbackParentCkf != nullptr) &&
        !(rdr.has_meas_sens && rdr.measSens && t < rdr.measSens->size() && (*rdr.measSens)[t].size() == nH);
    if (useParentPool) {
      parentUsed.assign(fallbackParentCkf->wafer_vol_vec.size(), false);
    }

    for (size_t m = 0; m < nH; ++m) {
      TrackHitEntry he;
      const uint32_t vol = static_cast<uint32_t>(std::max<long long>(0LL, std::llround(vVol[m])));
      const uint32_t lay = static_cast<uint32_t>(std::max<long long>(0LL, std::llround(vLay[m])));
      he.vol = clampU8(vol);
      he.lay = clampU8(lay);

      bool resolved = false;
      // Path 1: Direct writeMeasurements=True branches on this file
      if (rdr.has_meas_sens && rdr.measSens && t < rdr.measSens->size() && m < (*rdr.measSens)[t].size()) {
        he.sens = clampU16((*rdr.measSens)[t][m]);
        if (rdr.has_meas_rdo && rdr.measRDOSize && t < rdr.measRDOSize->size() && m < (*rdr.measRDOSize)[t].size()) {
          he.rdo = clampU8((*rdr.measRDOSize)[t][m]);
        }
        resolved = true;
      }

      // Path 2: Event inputMeasurement map lookup via sl.index() (valid for ckf_summary arms in same RDO)
      if (!resolved && fallbackParentCkf == nullptr && eventInputMeas != nullptr &&
          rdr.has_meas_idx && rdr.measIdx && t < rdr.measIdx->size() && m < (*rdr.measIdx)[t].size()) {
        const int midx = (*rdr.measIdx)[t][m];
        auto it = eventInputMeas->find(midx);
        if (it != eventInputMeas->end() && it->second.vol == vol && it->second.lay == lay) {
          he.sens = clampU16(it->second.sens);
          he.rdo = it->second.rdo_size;
          resolved = true;
        }
      }

      // Path 3: Inherit exact (sens, rdo) from aligned pre-refit CKF track for ckf1 (writeMeasurements=False)
      if (!resolved && useParentPool) {
        for (size_t p = 0; p < fallbackParentCkf->wafer_vol_vec.size(); ++p) {
          if (!parentUsed[p] &&
              fallbackParentCkf->wafer_vol_vec[p] == he.vol &&
              fallbackParentCkf->wafer_lay_vec[p] == he.lay) {
            he.sens = fallbackParentCkf->wafer_sens_vec[p];
            he.rdo = fallbackParentCkf->wafer_rdo_vec[p];
            parentUsed[p] = true;
            resolved = true;
            break;
          }
        }
      }

      const uint64_t wkey = packWaferKey(vol, lay, he.sens);
      auto wit = waferMap.find(wkey);
      if (wit != waferMap.end()) {
        he.z_F = wit->second.center_F_mm[2];
      } else {
        // Monotonic fallback z_F ordering by (vol, lay) if sens==0
        he.z_F = static_cast<double>(vol) * 100.0 + static_cast<double>(lay);
      }
      hits.push_back(he);
    }
  } else if (fallbackParentCkf != nullptr && !fallbackParentCkf->wafer_vol_vec.empty()) {
    // Fallback if ckf1 omitted measurementVolume/Layer completely
    const size_t np = fallbackParentCkf->wafer_vol_vec.size();
    hits.reserve(np);
    for (size_t p = 0; p < np; ++p) {
      TrackHitEntry he;
      he.vol = fallbackParentCkf->wafer_vol_vec[p];
      he.lay = fallbackParentCkf->wafer_lay_vec[p];
      he.sens = fallbackParentCkf->wafer_sens_vec[p];
      he.rdo = fallbackParentCkf->wafer_rdo_vec[p];
      auto wit = waferMap.find(packWaferKey(he.vol, he.lay, he.sens));
      he.z_F = (wit != waferMap.end()) ? wit->second.center_F_mm[2]
                                       : (static_cast<double>(he.vol) * 100.0 + static_cast<double>(he.lay));
      hits.push_back(he);
    }
  }
  populateHitVectorsAndWidths(trk, hits);
  return trk;
}

}  // namespace

// =============================================================================
// Main Driver
// =============================================================================
int main(int argc, char** argv) {
  try {
    const Config cfg = parseArgs(argc, argv);
    const uint64_t shardHash = fnv1a64String(cfg.shardId);
    const auto waferMap = loadWaferGeometry(cfg.waferGeomJson);
    const auto truthMap = loadTruthGunJson(cfg.truthJson, cfg.pdg, cfg.beamPGeV);

    // Build deterministic ArmSpecs, ordering primary_hit_arm first for execution
    std::vector<ArmSpec> armSpecs;
    armSpecs.reserve(cfg.arms.size());
    int16_t nextCustomArmId = 100;
    std::set<std::string> seenArms;
    for (const auto& name : cfg.arms) {
      if (!seenArms.insert(name).second) {
        throw std::runtime_error("Duplicate arm name in --arms: " + name);
      }
      ArmSpec spec;
      spec.name = name;
      spec.arm_id = canonicalArmId(name, nextCustomArmId);
      spec.frame_rot = inferArmFrameRot(name);
      spec.is_4st_arm = inferArmIs4St(name, cfg.scanMode);
      spec.ckf_path = resolveSummaryFile(cfg.recoDir, name, false);
      spec.ckf1_path = resolveSummaryFile(cfg.recoDir, name, true);
      if (spec.ckf_path.empty()) {
        throw std::runtime_error("Missing pre-refit CKF summary ROOT file for arm '" + name +
                                 "' in " + cfg.recoDir);
      }
      if (spec.ckf1_path.empty() && !cfg.allowMissingCkf1) {
        throw std::runtime_error("Missing post-refit CKF1 summary ROOT file for arm '" + name +
                                 "' in " + cfg.recoDir);
      }
      armSpecs.push_back(std::move(spec));
    }

    // Move primary_hit_arm to index 0 while preserving deterministic arm_ids
    auto primIt = std::find_if(armSpecs.begin(), armSpecs.end(),
                               [&](const ArmSpec& a) { return a.name == cfg.primaryHitArm; });
    if (primIt == armSpecs.end()) {
      throw std::runtime_error("Internal error: primary_hit_arm missing from armSpecs");
    }
    if (primIt != armSpecs.begin()) {
      std::iter_swap(armSpecs.begin(), primIt);
    }

    // Open Zstd-9 compact output ROOT file
    std::unique_ptr<TFile> outFile(TFile::Open(
        cfg.outputRoot.c_str(),
        "RECREATE",
        "Stage 13 Compact Muon-Gun Tuples",
        ROOT::CompressionSettings(ROOT::RCompressionSetting::EAlgorithm::kZSTD, 9)));
    if (!outFile || outFile->IsZombie()) {
      throw std::runtime_error("Failed to create output ROOT file: " + cfg.outputRoot);
    }
    outFile->cd();

    // =========================================================================
    // 1. tracks_s13 TTree (Blueprint §3 M4 verbatim schema + local G4 truth)
    // =========================================================================
    TTree* tTracks = new TTree("tracks_s13",
                               "Stage 13 per-(event,arm,stage) tracks (FASER frame F, GeV, mm)");
    ULong64_t b_shard_hash = shardHash;
    Int_t b_source_entry = 0;
    UInt_t b_event_nr = 0;
    Char_t b_scan_mode = cfg.scanMode;
    Float_t b_beam_p_GeV = static_cast<Float_t>(cfg.beamPGeV);
    Int_t b_pdg = cfg.pdg;
    Char_t b_q_true = pdgToCharge(cfg.pdg);
    Double_t b_p_truth_GeV = kNaN;
    Double_t b_qop_truth_GeVinv = kNaN;
    Double_t b_p_g4_s1_GeV = kNaN;
    Double_t b_p_g4_ift_GeV = kNaN;
    Double_t b_t_p_extrap_GeV = kNaN;
    Float_t b_x0_F_mm = kNaNf, b_y0_F_mm = kNaNf, b_z0_F_mm = kNaNf;
    Float_t b_tx0_F = kNaNf, b_ty0_F = kNaNf;
    Float_t b_s1_x_F_mm = kNaNf, b_s1_y_F_mm = kNaNf, b_s1_z_F_mm = kNaNf;
    UShort_t b_n_sihits_primary = 0;
    UChar_t b_n_sihits_s1 = 0, b_n_sihits_s2 = 0, b_n_sihits_s3 = 0, b_n_sihits_ift = 0;

    Short_t b_arm_id = 0;
    Char_t b_stage = 0;
    Char_t b_frame_rot = 1;
    UChar_t b_has_track = 0;
    UChar_t b_refit_ok = 0;
    UChar_t b_is_good95 = 0;
    UShort_t b_n_meas = 0, b_n_outliers = 0, b_n_holes = 0, b_ndf = 0;
    Float_t b_chi2_ndof = kNaNf, b_rmax_hit_mm = kNaNf;
    UShort_t b_n_maj_hits = 0;
    Float_t b_purity = 0.0f;
    Char_t b_q_reco = 0;
    Double_t b_qop_fit = kNaN, b_err_qop_fit = kNaN, b_res_qop_norm = kNaN;
    Double_t b_pull_qop_true = kNaN, b_p_reco_GeV = kNaN;
    Float_t b_loc0_fit_mm = kNaNf, b_loc1_fit_mm = kNaNf;
    Float_t b_tx_F_fit = kNaNf, b_ty_F_fit = kNaNf, b_ref_z_F_mm = kNaNf;
    UChar_t b_n_clus_w1 = 0, b_n_clus_w2 = 0, b_n_clus_w3p = 0;
    Float_t b_f_2strip = kNaNf;
    std::vector<uint8_t> b_wafer_vol_vec;
    std::vector<uint8_t> b_wafer_lay_vec;
    std::vector<uint16_t> b_wafer_sens_vec;
    std::vector<uint8_t> b_wafer_rdo_vec;

    tTracks->Branch("shard_hash", &b_shard_hash, "shard_hash/l");
    tTracks->Branch("source_entry", &b_source_entry, "source_entry/I");
    tTracks->Branch("event_nr", &b_event_nr, "event_nr/i");
    tTracks->Branch("scan_mode", &b_scan_mode, "scan_mode/B");
    tTracks->Branch("beam_p_GeV", &b_beam_p_GeV, "beam_p_GeV/F");
    tTracks->Branch("pdg", &b_pdg, "pdg/I");
    tTracks->Branch("q_true", &b_q_true, "q_true/B");
    tTracks->Branch("p_truth_GeV", &b_p_truth_GeV, "p_truth_GeV/D");
    tTracks->Branch("qop_truth_GeVinv", &b_qop_truth_GeVinv, "qop_truth_GeVinv/D");
    tTracks->Branch("p_g4_s1_GeV", &b_p_g4_s1_GeV, "p_g4_s1_GeV/D");
    tTracks->Branch("p_g4_ift_GeV", &b_p_g4_ift_GeV, "p_g4_ift_GeV/D");
    tTracks->Branch("t_p_extrap_GeV", &b_t_p_extrap_GeV, "t_p_extrap_GeV/D");
    tTracks->Branch("x0_F_mm", &b_x0_F_mm, "x0_F_mm/F");
    tTracks->Branch("y0_F_mm", &b_y0_F_mm, "y0_F_mm/F");
    tTracks->Branch("z0_F_mm", &b_z0_F_mm, "z0_F_mm/F");
    tTracks->Branch("tx0_F", &b_tx0_F, "tx0_F/F");
    tTracks->Branch("ty0_F", &b_ty0_F, "ty0_F/F");
    tTracks->Branch("s1_x_F_mm", &b_s1_x_F_mm, "s1_x_F_mm/F");
    tTracks->Branch("s1_y_F_mm", &b_s1_y_F_mm, "s1_y_F_mm/F");
    tTracks->Branch("s1_z_F_mm", &b_s1_z_F_mm, "s1_z_F_mm/F");
    tTracks->Branch("n_sihits_primary", &b_n_sihits_primary, "n_sihits_primary/s");
    tTracks->Branch("n_sihits_s1", &b_n_sihits_s1, "n_sihits_s1/b");
    tTracks->Branch("n_sihits_s2", &b_n_sihits_s2, "n_sihits_s2/b");
    tTracks->Branch("n_sihits_s3", &b_n_sihits_s3, "n_sihits_s3/b");
    tTracks->Branch("n_sihits_ift", &b_n_sihits_ift, "n_sihits_ift/b");

    tTracks->Branch("arm_id", &b_arm_id, "arm_id/S");
    tTracks->Branch("stage", &b_stage, "stage/B");
    tTracks->Branch("frame_rot", &b_frame_rot, "frame_rot/B");
    tTracks->Branch("has_track", &b_has_track, "has_track/b");
    tTracks->Branch("refit_ok", &b_refit_ok, "refit_ok/b");
    tTracks->Branch("is_good95", &b_is_good95, "is_good95/b");
    tTracks->Branch("n_meas", &b_n_meas, "n_meas/s");
    tTracks->Branch("n_outliers", &b_n_outliers, "n_outliers/s");
    tTracks->Branch("n_holes", &b_n_holes, "n_holes/s");
    tTracks->Branch("ndf", &b_ndf, "ndf/s");
    tTracks->Branch("chi2_ndof", &b_chi2_ndof, "chi2_ndof/F");
    tTracks->Branch("rmax_hit_mm", &b_rmax_hit_mm, "rmax_hit_mm/F");
    tTracks->Branch("n_maj_hits", &b_n_maj_hits, "n_maj_hits/s");
    tTracks->Branch("purity", &b_purity, "purity/F");
    tTracks->Branch("q_reco", &b_q_reco, "q_reco/B");
    tTracks->Branch("qop_fit", &b_qop_fit, "qop_fit/D");
    tTracks->Branch("err_qop_fit", &b_err_qop_fit, "err_qop_fit/D");
    tTracks->Branch("res_qop_norm", &b_res_qop_norm, "res_qop_norm/D");
    tTracks->Branch("pull_qop_true", &b_pull_qop_true, "pull_qop_true/D");
    tTracks->Branch("p_reco_GeV", &b_p_reco_GeV, "p_reco_GeV/D");
    tTracks->Branch("loc0_fit_mm", &b_loc0_fit_mm, "loc0_fit_mm/F");
    tTracks->Branch("loc1_fit_mm", &b_loc1_fit_mm, "loc1_fit_mm/F");
    tTracks->Branch("tx_F_fit", &b_tx_F_fit, "tx_F_fit/F");
    tTracks->Branch("ty_F_fit", &b_ty_F_fit, "ty_F_fit/F");
    tTracks->Branch("ref_z_F_mm", &b_ref_z_F_mm, "ref_z_F_mm/F");
    tTracks->Branch("n_clus_w1", &b_n_clus_w1, "n_clus_w1/b");
    tTracks->Branch("n_clus_w2", &b_n_clus_w2, "n_clus_w2/b");
    tTracks->Branch("n_clus_w3p", &b_n_clus_w3p, "n_clus_w3p/b");
    tTracks->Branch("f_2strip", &b_f_2strip, "f_2strip/F");
    tTracks->Branch("wafer_vol_vec", &b_wafer_vol_vec);
    tTracks->Branch("wafer_lay_vec", &b_wafer_lay_vec);
    tTracks->Branch("wafer_sens_vec", &b_wafer_sens_vec);
    tTracks->Branch("wafer_rdo_vec", &b_wafer_rdo_vec);

    // =========================================================================
    // 2. hits_micro TTree (Blueprint §3 M4 verbatim schema, 100% sign-bug-free)
    // =========================================================================
    TTree* tHits = new TTree("hits_micro",
                             "Stage 13 sign-bug-free primary-matched SCT cluster residuals (FASER frame F, mm)");
    Int_t h_source_entry = 0;
    Float_t h_beam_p_GeV = static_cast<Float_t>(cfg.beamPGeV);
    Char_t h_q_true = pdgToCharge(cfg.pdg);
    Char_t h_station = 0, h_layer = 0, h_row = 0, h_module = 0, h_side = 0;
    UChar_t h_volume_id = 0, h_layer_id = 0;
    UShort_t h_sensitive_id = 0;
    UChar_t h_rdo_size = 0, h_num_particles = 0, h_on_track = 0;
    Float_t h_du_hit_mc_mm = kNaNf, h_du_hit_check_mm = kNaNf;
    Float_t h_sihit_x_F_mm = kNaNf, h_sihit_y_F_mm = kNaNf, h_sihit_z_F_mm = kNaNf;
    Float_t h_tx_hit_F = kNaNf, h_ty_hit_F = kNaNf, h_meas_chi2 = kNaNf;

    tHits->Branch("source_entry", &h_source_entry, "source_entry/I");
    tHits->Branch("beam_p_GeV", &h_beam_p_GeV, "beam_p_GeV/F");
    tHits->Branch("q_true", &h_q_true, "q_true/B");
    tHits->Branch("station", &h_station, "station/B");
    tHits->Branch("layer", &h_layer, "layer/B");
    tHits->Branch("row", &h_row, "row/B");
    tHits->Branch("module", &h_module, "module/B");
    tHits->Branch("side", &h_side, "side/B");
    tHits->Branch("volume_id", &h_volume_id, "volume_id/b");
    tHits->Branch("layer_id", &h_layer_id, "layer_id/b");
    tHits->Branch("sensitive_id", &h_sensitive_id, "sensitive_id/s");
    tHits->Branch("rdo_size", &h_rdo_size, "rdo_size/b");
    tHits->Branch("num_particles", &h_num_particles, "num_particles/b");
    tHits->Branch("on_track", &h_on_track, "on_track/b");
    tHits->Branch("du_hit_mc_mm", &h_du_hit_mc_mm, "du_hit_mc_mm/F");
    tHits->Branch("du_hit_check_mm", &h_du_hit_check_mm, "du_hit_check_mm/F");
    tHits->Branch("sihit_x_F_mm", &h_sihit_x_F_mm, "sihit_x_F_mm/F");
    tHits->Branch("sihit_y_F_mm", &h_sihit_y_F_mm, "sihit_y_F_mm/F");
    tHits->Branch("sihit_z_F_mm", &h_sihit_z_F_mm, "sihit_z_F_mm/F");
    tHits->Branch("tx_hit_F", &h_tx_hit_F, "tx_hit_F/F");
    tHits->Branch("ty_hit_F", &h_ty_hit_F, "ty_hit_F/F");
    tHits->Branch("meas_chi2", &h_meas_chi2, "meas_chi2/F");

    // Micro-hit summary accumulators (all values in um for JSON stats; pairs in mm)
    std::vector<double> duAllUm, duOnTrackUm;
    std::array<std::vector<double>, 2> duBySideUm;
    std::array<std::vector<double>, 4> duByStationUm;
    std::array<std::vector<double>, 3> duByRdoUm;  // 0: w=1, 1: w=2, 2: w>=3
    std::vector<std::pair<double, double>> stereoPairsAllMm;
    std::vector<std::pair<double, double>> stereoPairsCoreMm;
    std::vector<std::pair<double, double>> stereoPairsCleanMm;
    double maxAbsDuCheckDiffMm = 0.0;
    Long64_t nDuCheckViolations = 0;
    Long64_t nHitsPrimary = 0;
    Long64_t nHitsOnTrack = 0;

    // Cross-arm shared caches
    Long64_t shardNEvents = -1;
    std::vector<PrimaryEventCache> eventCaches;
    Long64_t totalCkf1EntriesChecked = 0;
    Long64_t totalCursorDesyncs = 0;

    // Cache stage=1 post-refit tracks per arm for exact MergeTracksAlg stage=2 pairing
    std::map<std::string, std::vector<TrackRec>> stage1TracksByArm;
    std::map<std::string, ArmStats> armStatsMap;
    std::string pG4S1Source = (cfg.scanMode == 3) ? "gun_vertex_clean_air_gap_z_m10mm"
                                                  : "not_available_on_4st_gun";
    std::string pG4IftSource = (cfg.scanMode == 4) ? "gun_vertex_clean_air_gap_z_m1915mm"
                                                   : "not_applicable_3st";
    std::string pTruthRef3stPairedSource = (cfg.scanMode == 4) ? "not_applicable_no_paired_3st_arm"
                                                               : "not_applicable_3st";

    // Helper to fill one tracks_s13 row and accumulate stage summary statistics
    auto emitTrackRow = [&](int32_t srcEntry,
                            const PrimaryEventCache& evCache,
                            const TruthGunEvent& truthEv,
                            const ArmSpec& spec,
                            int8_t stageVal,
                            const TrackRec& trk,
                            StageStats& st) {
      b_shard_hash = shardHash;
      b_source_entry = srcEntry;
      b_event_nr = evCache.event_nr;
      b_scan_mode = cfg.scanMode;
      b_beam_p_GeV = static_cast<Float_t>(cfg.beamPGeV);
      b_pdg = truthEv.pdg;
      b_q_true = truthEv.charge;

      // Exact local G4 truth momentum separation (AGENTS.md: never conflate ACTS extrapolated
      // momentum with local Geant4 truth!):
      //  - p_g4_ift_GeV: explicit truth_gun.json p_g4_ift_GeV, else p0_GeV on 4st clean air-gap
      //                  gun (z_F = -1915 mm), else NaN.
      //  - p_g4_s1_GeV : explicit truth_gun.json p_g4_s1_GeV, else p0_GeV on 3st clean air-gap
      //                  gun (z_F = -10 mm), else NaN (NEVER filled with IFT/S3/ACTS t_p!).
      //  - p_truth_GeV : p_g4_ift_GeV on 4st arms; on 3st arms uses p_g4_s1_GeV if finite,
      //                  else (paired 3st arm on 4st scan whose ref_z_F ~ 0 mm is S1) uses
      //                  writer extrapolated t_p_extrap_GeV if finite, else p0_GeV.
      double pIft = kNaN;
      if (std::isfinite(truthEv.p_g4_ift_GeV) && truthEv.p_g4_ift_GeV > 0.0) {
        pIft = truthEv.p_g4_ift_GeV;
        pG4IftSource = "truth_gun_json_p_g4_ift_GeV";
      } else if (cfg.scanMode == 4) {
        pIft = truthEv.p0_GeV;
      }

      double pS1 = kNaN;
      if (std::isfinite(truthEv.p_g4_s1_GeV) && truthEv.p_g4_s1_GeV > 0.0) {
        pS1 = truthEv.p_g4_s1_GeV;
        pG4S1Source = "truth_gun_json_p_g4_s1_GeV";
      } else if (cfg.scanMode == 3) {
        pS1 = truthEv.p0_GeV;
      }

      double pTruthRef = kNaN;
      if (spec.is_4st_arm) {
        pTruthRef = pIft;
      } else if (std::isfinite(pS1) && pS1 > 0.0) {
        pTruthRef = pS1;
        if (cfg.scanMode == 4) {
          pTruthRef3stPairedSource = "truth_gun_json_p_g4_s1_GeV";
        }
      } else if (std::isfinite(trk.t_p_extrap_GeV) && trk.t_p_extrap_GeV > 0.0) {
        pTruthRef = trk.t_p_extrap_GeV;
        if (cfg.scanMode == 4) {
          pTruthRef3stPairedSource = "writer_extrapolated_t_p_at_s1";
        }
      } else {
        pTruthRef = truthEv.p0_GeV;
        if (cfg.scanMode == 4 && pTruthRef3stPairedSource == "not_applicable_no_paired_3st_arm") {
          pTruthRef3stPairedSource = "gun_vertex_p0_fallback";
        }
      }
      const double qopTruth = (b_q_true != 0 && std::isfinite(pTruthRef) && pTruthRef > 0.0)
                                  ? (static_cast<double>(b_q_true) / pTruthRef)
                                  : kNaN;

      b_p_truth_GeV = pTruthRef;
      b_qop_truth_GeVinv = qopTruth;
      b_p_g4_s1_GeV = pS1;
      b_p_g4_ift_GeV = pIft;
      b_t_p_extrap_GeV = trk.t_p_extrap_GeV;
      b_x0_F_mm = static_cast<Float_t>(truthEv.x0_F_mm);
      b_y0_F_mm = static_cast<Float_t>(truthEv.y0_F_mm);
      b_z0_F_mm = static_cast<Float_t>(truthEv.z0_F_mm);
      b_tx0_F = static_cast<Float_t>(truthEv.tx0_F);
      b_ty0_F = static_cast<Float_t>(truthEv.ty0_F);
      b_s1_x_F_mm = evCache.s1_x_F_mm;
      b_s1_y_F_mm = evCache.s1_y_F_mm;
      b_s1_z_F_mm = evCache.s1_z_F_mm;
      b_n_sihits_primary = evCache.n_sihits_primary;
      b_n_sihits_s1 = evCache.n_sihits_s1;
      b_n_sihits_s2 = evCache.n_sihits_s2;
      b_n_sihits_s3 = evCache.n_sihits_s3;
      b_n_sihits_ift = evCache.n_sihits_ift;

      b_arm_id = spec.arm_id;
      b_stage = stageVal;
      b_frame_rot = spec.frame_rot ? 1 : 0;
      b_has_track = trk.has_track ? 1 : 0;
      b_refit_ok = trk.refit_ok ? 1 : 0;
      b_is_good95 = trk.is_good95 ? 1 : 0;
      b_n_meas = trk.n_meas;
      b_n_outliers = trk.n_outliers;
      b_n_holes = trk.n_holes;
      b_ndf = trk.ndf;
      b_chi2_ndof = trk.chi2_ndof;
      b_rmax_hit_mm = trk.rmax_hit_mm;
      b_n_maj_hits = trk.n_maj_hits;
      b_purity = trk.purity;
      b_q_reco = trk.q_reco;
      b_qop_fit = trk.qop_fit;
      b_err_qop_fit = trk.err_qop_fit;
      b_p_reco_GeV = trk.p_reco_GeV;
      b_loc0_fit_mm = trk.loc0_fit_mm;
      b_loc1_fit_mm = trk.loc1_fit_mm;
      b_tx_F_fit = trk.tx_F_fit;
      b_ty_F_fit = trk.ty_F_fit;
      b_ref_z_F_mm = trk.ref_z_F_mm;
      b_n_clus_w1 = trk.n_clus_w1;
      b_n_clus_w2 = trk.n_clus_w2;
      b_n_clus_w3p = trk.n_clus_w3p;
      b_f_2strip = trk.f_2strip;
      b_wafer_vol_vec = trk.wafer_vol_vec;
      b_wafer_lay_vec = trk.wafer_lay_vec;
      b_wafer_sens_vec = trk.wafer_sens_vec;
      b_wafer_rdo_vec = trk.wafer_rdo_vec;

      if (trk.has_track && std::isfinite(trk.qop_fit) && std::isfinite(qopTruth) && std::abs(qopTruth) > 0.0) {
        b_res_qop_norm = (trk.qop_fit - qopTruth) / std::abs(qopTruth);
      } else {
        b_res_qop_norm = kNaN;
      }
      if (trk.has_track && std::isfinite(trk.qop_fit) && std::isfinite(qopTruth) &&
          std::isfinite(trk.err_qop_fit) && trk.err_qop_fit > 0.0) {
        b_pull_qop_true = (trk.qop_fit - qopTruth) / trk.err_qop_fit;
      } else {
        b_pull_qop_true = kNaN;
      }

      tTracks->Fill();

      ++st.n_rows;
      if (trk.has_track) {
        ++st.n_has_track;
        if (stageVal >= 1) {
          if (trk.refit_ok) ++st.n_refit_ok;
          else ++st.n_refit_fallback;
        }
      }
      if (trk.is_good95) {
        ++st.n_good95;
        if (evCache.primary_bc > 0 && trk.maj_bc == evCache.primary_bc && trk.purity >= 0.70f) {
          ++st.n_good95_matched_p07;
        }
        if (b_q_true != 0 && trk.q_reco != 0 && trk.q_reco != b_q_true) {
          ++st.n_charge_misid;
        }
        if (std::isfinite(b_res_qop_norm)) st.res_qop_norm_g95.push_back(b_res_qop_norm);
        if (std::isfinite(b_pull_qop_true)) st.pull_qop_true_g95.push_back(b_pull_qop_true);
        if (std::isfinite(trk.err_qop_fit)) st.err_qop_fit_g95.push_back(trk.err_qop_fit);
        if (std::isfinite(trk.p_reco_GeV) && std::isfinite(pTruthRef) && pTruthRef > 0.0) {
          st.p_reco_rel_g95.push_back((trk.p_reco_GeV - pTruthRef) / pTruthRef);
        }
      }
    };

    // =========================================================================
    // 3. Process Each Arm (primary_hit_arm first!)
    // =========================================================================
    for (size_t iArm = 0; iArm < armSpecs.size(); ++iArm) {
      const ArmSpec& spec = armSpecs[iArm];
      const bool isPrimaryHitArm = (spec.name == cfg.primaryHitArm);

      SummaryReader rdrCkf;
      rdrCkf.open(spec.ckf_path, isPrimaryHitArm);

      const Long64_t nEv = rdrCkf.nEntries;
      if (cfg.expectedEvents > 0 && nEv != cfg.expectedEvents) {
        throw std::runtime_error("Entry count mismatch in " + spec.ckf_path + ": expected " +
                                 std::to_string(cfg.expectedEvents) + ", got " + std::to_string(nEv));
      }
      if (iArm == 0) {
        shardNEvents = nEv;
        eventCaches.resize(static_cast<size_t>(nEv));
      } else if (nEv != shardNEvents) {
        throw std::runtime_error("Cross-arm entry count mismatch on arm '" + spec.name +
                                 "': got " + std::to_string(nEv) + " vs " + std::to_string(shardNEvents));
      }

      SummaryReader rdrCkf1;
      const bool hasCkf1 = !spec.ckf1_path.empty();
      if (hasCkf1) {
        rdrCkf1.open(spec.ckf1_path, false);
      }

      ArmStats aStats;
      aStats.arm_name = spec.name;
      aStats.arm_id = spec.arm_id;
      aStats.frame_rot = spec.frame_rot;
      aStats.is_4st_arm = spec.is_4st_arm;
      aStats.ckf_file = spec.ckf_path;
      aStats.ckf1_file = spec.ckf1_path;
      aStats.n_events = nEv;
      aStats.n_ckf1_entries = hasCkf1 ? rdrCkf1.nEntries : 0;

      std::vector<TrackRec> armStage1Tracks;
      armStage1Tracks.resize(static_cast<size_t>(nEv));

      Long64_t ckf1Cursor = 0;

      for (Long64_t i = 0; i < nEv; ++i) {
        rdrCkf.tree->GetEntry(i);
        const int32_t srcEntry = static_cast<int32_t>(i);
        const uint32_t evNr = rdrCkf.has_event_nr ? rdrCkf.event_nr : static_cast<uint32_t>(i);

        auto trIt = truthMap.find(srcEntry);
        if (trIt == truthMap.end()) {
          throw std::runtime_error("Missing source_entry " + std::to_string(srcEntry) +
                                   " in truth_gun.json");
        }
        const TruthGunEvent& truthEv = trIt->second;
        PrimaryEventCache& evCache = eventCaches[static_cast<size_t>(i)];

        // Populate event-level SiHit cache + inputMeasurement map ONCE on primary_hit_arm
        struct AggSiHit {
          double sum_x_F = 0.0, sum_y_F = 0.0, sum_z_F = 0.0;
          double sum_locY = 0.0;
          double sum_dx_F = 0.0, sum_dy_F = 0.0, sum_dz_F = 0.0;
          int n_hits = 0;
          int n_dir = 0;
        };
        std::unordered_map<uint64_t, AggSiHit> primarySiHitsByWafer;

        if (isPrimaryHitArm) {
          if (rdrCkf.has_event_nr && truthEv.event_nr > 0U && evNr != truthEv.event_nr) {
            throw std::runtime_error(
                "truth_gun.json event_nr mismatch at source_entry=" + std::to_string(srcEntry) +
                ": ckf.event_nr=" + std::to_string(evNr) +
                " != truth.event_nr=" + std::to_string(truthEv.event_nr));
          }
          evCache.source_entry = srcEntry;
          evCache.event_nr = evNr;
          evCache.primary_bc = truthEv.barcode;

          if (rdrCkf.has_sihits && rdrCkf.siHitParticleId && rdrCkf.siHitVolume &&
              rdrCkf.siHitLayer && rdrCkf.siHitSensitive) {
            const size_t nSi = std::min({
                rdrCkf.siHitLocY->size(),
                rdrCkf.siHitGloX->size(),
                rdrCkf.siHitGloY->size(),
                rdrCkf.siHitGloZ->size(),
                rdrCkf.siHitStation->size(),
                rdrCkf.siHitVolume->size(),
                rdrCkf.siHitLayer->size(),
                rdrCkf.siHitSensitive->size(),
                rdrCkf.siHitParticleId->size(),
                rdrCkf.siHitParticleIsFiducial->size(),
            });

            // Determine primary canonical barcode if not explicitly provided by truth_gun.json
            if (evCache.primary_bc == 0ULL && nSi > 0) {
              std::map<uint64_t, std::pair<int, int>> bcCounts;  // bc -> (fid_hits, total_hits)
              for (size_t h = 0; h < nSi; ++h) {
                const uint64_t bc = canonicalBarcode((*rdrCkf.siHitParticleId)[h]);
                if (bc == 0ULL) continue;
                auto& cnt = bcCounts[bc];
                if ((*rdrCkf.siHitParticleIsFiducial)[h] == 1) ++cnt.first;
                ++cnt.second;
              }
              uint64_t bestBc = 0ULL;
              int bestFid = -1;
              int bestTot = -1;
              for (const auto& kv : bcCounts) {
                if (kv.second.first > bestFid ||
                    (kv.second.first == bestFid && kv.second.second > bestTot) ||
                    (kv.second.first == bestFid && kv.second.second == bestTot &&
                     (bestBc == 0ULL || kv.first < bestBc))) {
                  bestBc = kv.first;
                  bestFid = kv.second.first;
                  bestTot = kv.second.second;
                }
              }
              evCache.primary_bc = bestBc;
            }

            size_t nPrim = 0, nS1 = 0, nS2 = 0, nS3 = 0, nIft = 0;
            double s1SumX = 0.0, s1SumY = 0.0, s1SumZ = 0.0;
            size_t s1Cnt = 0;

            for (size_t h = 0; h < nSi; ++h) {
              const uint64_t bc = canonicalBarcode((*rdrCkf.siHitParticleId)[h]);
              if (evCache.primary_bc == 0ULL || bc != evCache.primary_bc) continue;

              const uint32_t vol = (*rdrCkf.siHitVolume)[h];
              const uint32_t lay = (*rdrCkf.siHitLayer)[h];
              const uint32_t sens = (*rdrCkf.siHitSensitive)[h];
              const uint64_t wkey = packWaferKey(vol, lay, sens);

              double fx = 0.0, fy = 0.0, fz = 0.0;
              activeToFaserVec((*rdrCkf.siHitGloX)[h], (*rdrCkf.siHitGloY)[h], (*rdrCkf.siHitGloZ)[h],
                               spec.frame_rot, fx, fy, fz);

              auto& agg = primarySiHitsByWafer[wkey];
              agg.sum_x_F += fx;
              agg.sum_y_F += fy;
              agg.sum_z_F += fz;
              agg.sum_locY += (*rdrCkf.siHitLocY)[h];
              ++agg.n_hits;

              if (rdrCkf.has_sihit_dir && rdrCkf.siHitParticleTheta && rdrCkf.siHitParticlePhi &&
                  h < rdrCkf.siHitParticleTheta->size() && h < rdrCkf.siHitParticlePhi->size()) {
                double dxF = kNaN, dyF = kNaN, dzF = kNaN;
                activeDirToFaserUnit((*rdrCkf.siHitParticlePhi)[h], (*rdrCkf.siHitParticleTheta)[h],
                                     spec.frame_rot, dxF, dyF, dzF);
                if (std::isfinite(dxF) && std::isfinite(dyF) && std::isfinite(dzF)) {
                  agg.sum_dx_F += dxF;
                  agg.sum_dy_F += dyF;
                  agg.sum_dz_F += dzF;
                  ++agg.n_dir;
                }
              }

              int stIdx = static_cast<int>((*rdrCkf.siHitStation)[h]);
              auto wit = waferMap.find(wkey);
              if (wit != waferMap.end()) stIdx = wit->second.station;

              ++nPrim;
              if (stIdx == 0) ++nIft;
              else if (stIdx == 1) {
                ++nS1;
                s1SumX += fx;
                s1SumY += fy;
                s1SumZ += fz;
                ++s1Cnt;
              } else if (stIdx == 2) ++nS2;
              else if (stIdx == 3) ++nS3;
            }

            evCache.n_sihits_primary = clampU16(nPrim);
            evCache.n_sihits_ift = clampU8(nIft);
            evCache.n_sihits_s1 = clampU8(nS1);
            evCache.n_sihits_s2 = clampU8(nS2);
            evCache.n_sihits_s3 = clampU8(nS3);
            if (s1Cnt > 0) {
              evCache.s1_x_F_mm = static_cast<float>(s1SumX / static_cast<double>(s1Cnt));
              evCache.s1_y_F_mm = static_cast<float>(s1SumY / static_cast<double>(s1Cnt));
              evCache.s1_z_F_mm = static_cast<float>(s1SumZ / static_cast<double>(s1Cnt));
            }
          }

          // Cache event-level inputMeasurements by sl.index() for secondary arms
          if (rdrCkf.has_input_meas && rdrCkf.inIdx && rdrCkf.inVol && rdrCkf.inLay &&
              rdrCkf.inSens && rdrCkf.inRDOSize) {
            const size_t nIn = std::min({
                rdrCkf.inIdx->size(),
                rdrCkf.inVol->size(),
                rdrCkf.inLay->size(),
                rdrCkf.inSens->size(),
                rdrCkf.inRDOSize->size(),
            });
            evCache.input_meas_by_idx.reserve(nIn * 2);
            for (size_t c = 0; c < nIn; ++c) {
              InputMeasInfo info;
              info.vol = (*rdrCkf.inVol)[c];
              info.lay = (*rdrCkf.inLay)[c];
              info.sens = (*rdrCkf.inSens)[c];
              info.rdo_size = clampU8((*rdrCkf.inRDOSize)[c]);
              evCache.input_meas_by_idx[(*rdrCkf.inIdx)[c]] = info;
            }
          }
        } else {
          // Verify cross-arm event_nr synchronization
          if (rdrCkf.has_event_nr && evNr != evCache.event_nr) {
            throw std::runtime_error("Cross-arm event_nr mismatch on arm '" + spec.name +
                                     "' entry " + std::to_string(i) + ": got " +
                                     std::to_string(evNr) + " vs " + std::to_string(evCache.event_nr));
          }
        }

        // Extract all pre-refit CKF tracks in this event
        const size_t nSel = rdrCkf.track_nr->size();
        if (rdrCkf.nMeasurements->size() != nSel || rdrCkf.hasFittedParams->size() != nSel ||
            rdrCkf.eQOP_fit->size() != nSel || rdrCkf.chi2Sum->size() != nSel ||
            rdrCkf.NDF->size() != nSel || rdrCkf.rMax_hit->size() != nSel) {
          throw std::runtime_error("Branch vector length mismatch in " + spec.ckf_path +
                                   " at entry " + std::to_string(i));
        }

        if (nSel >= 2) ++aStats.n_events_multi_track;
        aStats.n_ckf_tracks_total += static_cast<Long64_t>(nSel);

        std::vector<TrackRec> ckfCands;
        ckfCands.reserve(nSel);
        std::vector<TrackRec> ckf1Cands;
        ckf1Cands.reserve(nSel);

        for (size_t t = 0; t < nSel; ++t) {
          TrackRec ckfTrk = extractTrackRec(rdrCkf, t, spec.frame_rot, false,
                                            waferMap, &evCache.input_meas_by_idx, nullptr);

          // Exact 1-to-1 sequential cursor alignment into ckf1_summary.root.
          // CRITICAL (KalmanFitterTool.cxx:322-325): when inputTrack->measurementsOnTrack()->size()
          // < m_minMeasurements (default 12), KalmanFitterTool::fit returns nullptr BEFORE calling
          // RootTrajectorySummaryWriterTool::write() (line 388), so ckf1_summary.root emits ZERO
          // entry for that track and CKF2.cxx:328 falls back to pre-refit trk!
          if (hasCkf1) {
            if (ckfTrk.n_meas < cfg.minRefitMeasurements) {
              ++aStats.n_refit_fallback_all;
              ++aStats.n_refit_skipped_lt_min;
              TrackRec fb = ckfTrk;
              fb.refit_ok = false;
              ckf1Cands.push_back(std::move(fb));
            } else {
              if (ckf1Cursor >= rdrCkf1.nEntries) {
                ++totalCursorDesyncs;
                throw std::runtime_error(
                    "ckf1 cursor underflow on arm '" + spec.name + "' at event entry " +
                    std::to_string(i) + " (cursor=" + std::to_string(ckf1Cursor) +
                    ", nEntries=" + std::to_string(rdrCkf1.nEntries) + ")");
              }
              rdrCkf1.tree->GetEntry(ckf1Cursor);
              ++ckf1Cursor;
              ++totalCkf1EntriesChecked;

              if (rdrCkf.has_event_nr && rdrCkf1.has_event_nr && rdrCkf1.event_nr != evNr) {
                ++totalCursorDesyncs;
                throw std::runtime_error(
                    "ckf <-> ckf1 cursor DESYNC on arm '" + spec.name + "' at source_entry=" +
                    std::to_string(i) + ", track=" + std::to_string(t) +
                    ": ckf.event_nr=" + std::to_string(evNr) +
                    " != ckf1.event_nr=" + std::to_string(rdrCkf1.event_nr));
              }

              const size_t nRefit = rdrCkf1.track_nr->size();
              if (nRefit > 1) {
                throw std::runtime_error(
                    "Unexpected ckf1 track_nr.size() > 1 (" + std::to_string(nRefit) +
                    ") on arm '" + spec.name + "' at cursor " + std::to_string(ckf1Cursor - 1));
              }

              bool refitSuccess = false;
              if (nRefit == 1 &&
                  rdrCkf1.nMeasurements->size() == 1 &&
                  rdrCkf1.chi2Sum->size() == 1 &&
                  rdrCkf1.NDF->size() == 1 &&
                  rdrCkf1.rMax_hit->size() == 1 &&
                  rdrCkf1.hasFittedParams->size() == 1 && (*rdrCkf1.hasFittedParams)[0] &&
                  rdrCkf1.eQOP_fit->size() == 1 && std::isfinite((*rdrCkf1.eQOP_fit)[0]) &&
                  std::abs((*rdrCkf1.eQOP_fit)[0]) > 0.0) {
                refitSuccess = true;
              }

              if (refitSuccess) {
                ++aStats.n_refit_ok_all;
                TrackRec ckf1Trk = extractTrackRec(rdrCkf1, 0, spec.frame_rot, true,
                                                   waferMap, nullptr, &ckfTrk);
                // Preserve CKF track_nr index for clear lineage
                ckf1Trk.track_nr = ckfTrk.track_nr;
                ckf1Cands.push_back(std::move(ckf1Trk));
              } else {
                // CKF2.cxx:328 verbatim fallback: preserve pre-refit CKF track with refit_ok = 0
                ++aStats.n_refit_fallback_all;
                TrackRec fb = ckfTrk;
                fb.refit_ok = false;
                ckf1Cands.push_back(std::move(fb));
              }
            }
          }

          ckfCands.push_back(std::move(ckfTrk));
        }

        // Select best candidate for stage=0 (CKF) and stage=1 (CKF1)
        size_t bestCkfIdx = 0;
        TrackRec bestCkf;
        if (!ckfCands.empty()) {
          for (size_t t = 1; t < ckfCands.size(); ++t) {
            if (isBetterCandidate(ckfCands[t], ckfCands[bestCkfIdx], evCache.primary_bc)) {
              bestCkfIdx = t;
            }
          }
          bestCkf = ckfCands[bestCkfIdx];
        }

        TrackRec bestCkf1;
        if (hasCkf1 && !ckf1Cands.empty()) {
          size_t best1 = 0;
          for (size_t t = 1; t < ckf1Cands.size(); ++t) {
            if (isBetterCandidate(ckf1Cands[t], ckf1Cands[best1], evCache.primary_bc)) {
              best1 = t;
            }
          }
          bestCkf1 = ckf1Cands[best1];
        }

        emitTrackRow(srcEntry, evCache, truthEv, spec, 0, bestCkf, aStats.stages[0]);
        if (hasCkf1) {
          emitTrackRow(srcEntry, evCache, truthEv, spec, 1, bestCkf1, aStats.stages[1]);
          armStage1Tracks[static_cast<size_t>(i)] = bestCkf1;
        }

        // =====================================================================
        // Populate Sign-Bug-Free `hits_micro` TTree on primary_hit_arm
        // =====================================================================
        if (isPrimaryHitArm && rdrCkf.has_input_meas && !primarySiHitsByWafer.empty()) {
          // Build map of on-track measurementIndex -> measurementChi2 for the best CKF track
          std::unordered_map<int, float> onTrackChi2;
          if (!ckfCands.empty() && rdrCkf.has_meas_idx && rdrCkf.measIdx &&
              bestCkfIdx < rdrCkf.measIdx->size()) {
            const auto& idxs = (*rdrCkf.measIdx)[bestCkfIdx];
            const bool hasC2 = (rdrCkf.has_meas_chi2 && rdrCkf.measChi2 &&
                                bestCkfIdx < rdrCkf.measChi2->size() &&
                                (*rdrCkf.measChi2)[bestCkfIdx].size() == idxs.size());
            for (size_t m = 0; m < idxs.size(); ++m) {
              onTrackChi2[idxs[m]] = hasC2 ? static_cast<float>((*rdrCkf.measChi2)[bestCkfIdx][m]) : kNaNf;
            }
          }

          // Per-module side0/side1 best hit cache for front-vs-back stereo correlation
          struct SideHitChoice {
            bool has = false;
            bool on_track = false;
            uint8_t num_particles = 0;
            double du_mm = kNaN;
          };
          std::unordered_map<uint64_t, std::array<SideHitChoice, 2>> moduleSides;

          const size_t nClus = std::min({
              rdrCkf.inLocX->size(),
              rdrCkf.inGloX->size(),
              rdrCkf.inGloY->size(),
              rdrCkf.inGloZ->size(),
              rdrCkf.inVol->size(),
              rdrCkf.inLay->size(),
              rdrCkf.inSens->size(),
              rdrCkf.inNPart->size(),
              rdrCkf.inRDOSize->size(),
              rdrCkf.inPid->size(),
              rdrCkf.inIdx->size(),
          });

          for (size_t c = 0; c < nClus; ++c) {
            const uint64_t cbc = canonicalBarcode((*rdrCkf.inPid)[c]);
            if (evCache.primary_bc == 0ULL || cbc != evCache.primary_bc) continue;

            const uint32_t vol = (*rdrCkf.inVol)[c];
            const uint32_t lay = (*rdrCkf.inLay)[c];
            const uint32_t sens = (*rdrCkf.inSens)[c];
            const uint64_t wkey = packWaferKey(vol, lay, sens);

            auto siIt = primarySiHitsByWafer.find(wkey);
            if (siIt == primarySiHitsByWafer.end()) continue;
            auto wIt = waferMap.find(wkey);
            if (wIt == waferMap.end()) continue;

            const WaferInfo& w = wIt->second;
            const AggSiHit& agg = siIt->second;
            const double invN = 1.0 / static_cast<double>(agg.n_hits);
            const double sx_F = agg.sum_x_F * invN;
            const double sy_F = agg.sum_y_F * invN;
            const double sz_F = agg.sum_z_F * invN;
            const double siLocY = agg.sum_locY * invN;

            double cx_F = 0.0, cy_F = 0.0, cz_F = 0.0;
            activeToFaserVec((*rdrCkf.inGloX)[c], (*rdrCkf.inGloY)[c], (*rdrCkf.inGloZ)[c],
                             spec.frame_rot, cx_F, cy_F, cz_F);

            // Exact sign-bug-free 3D projection onto wafer phiAxis_F
            const double du_mc_mm =
                (cx_F - sx_F) * w.phiAxis_F[0] +
                (cy_F - sy_F) * w.phiAxis_F[1] +
                (cz_F - sz_F) * w.phiAxis_F[2];

            // Exact local-coordinate cross-check: locX_clus - hitPhiDir * siHitLocY
            const double du_chk_mm = (*rdrCkf.inLocX)[c] - w.hitPhiDirection * siLocY;
            const double absDiffMm = std::abs(du_mc_mm - du_chk_mm);
            if (std::isfinite(absDiffMm)) {
              if (absDiffMm > maxAbsDuCheckDiffMm) maxAbsDuCheckDiffMm = absDiffMm;
              if (absDiffMm > kDuCheckTolMm) ++nDuCheckViolations;
            } else {
              ++nDuCheckViolations;
            }

            double txHit = kNaN, tyHit = kNaN;
            if (agg.n_dir > 0 && std::abs(agg.sum_dz_F) > 1.0e-12) {
              txHit = agg.sum_dx_F / agg.sum_dz_F;
              tyHit = agg.sum_dy_F / agg.sum_dz_F;
            }

            const int midx = (*rdrCkf.inIdx)[c];
            auto otIt = onTrackChi2.find(midx);
            const bool isOnTrk = (otIt != onTrackChi2.end());
            const float mChi2 = isOnTrk ? otIt->second : kNaNf;
            const uint8_t rdoSz = clampU8((*rdrCkf.inRDOSize)[c]);
            const uint8_t nPart = clampU8((*rdrCkf.inNPart)[c]);

            h_source_entry = srcEntry;
            h_beam_p_GeV = static_cast<Float_t>(cfg.beamPGeV);
            h_q_true = truthEv.charge;
            h_station = w.station;
            h_layer = w.layer;
            h_row = w.row;
            h_module = w.module;
            h_side = w.side;
            h_volume_id = clampU8(vol);
            h_layer_id = clampU8(lay);
            h_sensitive_id = clampU16(sens);
            h_rdo_size = rdoSz;
            h_num_particles = nPart;
            h_on_track = isOnTrk ? 1 : 0;
            h_du_hit_mc_mm = static_cast<Float_t>(du_mc_mm);
            h_du_hit_check_mm = static_cast<Float_t>(du_chk_mm);
            h_sihit_x_F_mm = static_cast<Float_t>(sx_F);
            h_sihit_y_F_mm = static_cast<Float_t>(sy_F);
            h_sihit_z_F_mm = static_cast<Float_t>(sz_F);
            h_tx_hit_F = static_cast<Float_t>(txHit);
            h_ty_hit_F = static_cast<Float_t>(tyHit);
            h_meas_chi2 = mChi2;
            tHits->Fill();

            ++nHitsPrimary;
            if (isOnTrk) ++nHitsOnTrack;

            const double duUm = du_mc_mm * 1000.0;
            if (std::isfinite(duUm)) {
              duAllUm.push_back(duUm);
              if (isOnTrk) duOnTrackUm.push_back(duUm);
              if (w.side == 0 || w.side == 1) duBySideUm[static_cast<size_t>(w.side)].push_back(duUm);
              if (w.station >= 0 && w.station <= 3) duByStationUm[static_cast<size_t>(w.station)].push_back(duUm);
              if (rdoSz == 1) duByRdoUm[0].push_back(duUm);
              else if (rdoSz == 2) duByRdoUm[1].push_back(duUm);
              else if (rdoSz >= 3) duByRdoUm[2].push_back(duUm);
            }

            if (w.side == 0 || w.side == 1) {
              const uint64_t mkey = packModuleKey(w.station, w.layer, w.row, w.module);
              SideHitChoice& slot = moduleSides[mkey][static_cast<size_t>(w.side)];
              const bool betterSlot =
                  (!slot.has) ||
                  (isOnTrk && !slot.on_track) ||
                  (isOnTrk == slot.on_track && std::abs(du_mc_mm) < std::abs(slot.du_mm));
              if (betterSlot) {
                slot.has = true;
                slot.on_track = isOnTrk;
                slot.num_particles = nPart;
                slot.du_mm = du_mc_mm;
              }
            }
          }

          // Collect front-vs-back stereo wafer pairs on the same physical module
          for (const auto& kv : moduleSides) {
            const SideHitChoice& s0 = kv.second[0];
            const SideHitChoice& s1 = kv.second[1];
            if (s0.has && s1.has && std::isfinite(s0.du_mm) && std::isfinite(s1.du_mm)) {
              stereoPairsAllMm.emplace_back(s0.du_mm, s1.du_mm);
              if (std::abs(s0.du_mm) < 0.25 && std::abs(s1.du_mm) < 0.25) {
                stereoPairsCoreMm.emplace_back(s0.du_mm, s1.du_mm);
              }
              if (s0.on_track && s1.on_track && s0.num_particles == 1 && s1.num_particles == 1) {
                stereoPairsCleanMm.emplace_back(s0.du_mm, s1.du_mm);
              }
            }
          }
        }
      }

      // Assert zero trailing unconsumed ckf1 entries
      if (hasCkf1 && ckf1Cursor != rdrCkf1.nEntries) {
        ++totalCursorDesyncs;
        throw std::runtime_error(
            "ckf1 trailing entry count mismatch on arm '" + spec.name + "': consumed " +
            std::to_string(ckf1Cursor) + " of " + std::to_string(rdrCkf1.nEntries));
      }

      if (hasCkf1) {
        stage1TracksByArm[spec.name] = std::move(armStage1Tracks);
      }
      armStatsMap[spec.name] = std::move(aStats);
    }

    // =========================================================================
    // 4. Exact MergeTracksAlg Stage=2 Pairing (fwd vs bwd post-refit stage=1)
    // =========================================================================
    const std::vector<std::pair<std::string, std::string>> kMergePairs = {
        {"rot_3st_fwd", "rot_3st_bwd"},
        {"rot_4st_fwd", "rot_4st_bwd"},
    };
    std::vector<std::string> mergedArmNames;
    for (const auto& mp : kMergePairs) {
      const auto itF = stage1TracksByArm.find(mp.first);
      const auto itB = stage1TracksByArm.find(mp.second);
      if (itF == stage1TracksByArm.end() || itB == stage1TracksByArm.end()) continue;

      auto specIt = std::find_if(armSpecs.begin(), armSpecs.end(),
                                 [&](const ArmSpec& s) { return s.name == mp.first; });
      if (specIt == armSpecs.end()) continue;
      const ArmSpec& fwdSpec = *specIt;
      StageStats& mergeSt = armStatsMap[fwdSpec.name].stages[2];

      for (Long64_t i = 0; i < shardNEvents; ++i) {
        const TrackRec& fTrk = itF->second[static_cast<size_t>(i)];
        const TrackRec& bTrk = itB->second[static_cast<size_t>(i)];
        const TruthGunEvent& truthEv = truthMap.at(static_cast<int32_t>(i));
        const PrimaryEventCache& evCache = eventCaches[static_cast<size_t>(i)];

        if (!fTrk.has_track && !bTrk.has_track) {
          ++mergeSt.n_merge_neither;
          TrackRec emptyTrk;
          emitTrackRow(static_cast<int32_t>(i), evCache, truthEv, fwdSpec, 2, emptyTrk, mergeSt);
        } else if (mergePreferFwd(fTrk, bTrk)) {
          ++mergeSt.n_merge_chose_fwd;
          emitTrackRow(static_cast<int32_t>(i), evCache, truthEv, fwdSpec, 2, fTrk, mergeSt);
        } else {
          ++mergeSt.n_merge_chose_bwd;
          emitTrackRow(static_cast<int32_t>(i), evCache, truthEv, fwdSpec, 2, bTrk, mergeSt);
        }
      }
      mergedArmNames.push_back(fwdSpec.name);
    }

    // =========================================================================
    // 5. Write Compact ROOT File + Schema TNamed Metadata
    // =========================================================================
    const Long64_t nTracksRows = tTracks->GetEntries();
    const Long64_t nHitsRows = tHits->GetEntries();

    std::ostringstream metaJs;
    metaJs << "{"
           << "\"schema_version\":1,"
           << "\"dataset_id\":\"" << jsonEscape(cfg.datasetId) << "\","
           << "\"shard_id\":\"" << jsonEscape(cfg.shardId) << "\","
           << "\"shard_hash\":\"" << shardHash << "\","
           << "\"scan_mode\":\"" << cfg.scanModeStr << "\","
           << "\"beam_p_GeV\":" << jsonFloat(cfg.beamPGeV) << ","
           << "\"pdg\":" << cfg.pdg << ","
           << "\"q_true\":" << static_cast<int>(pdgToCharge(cfg.pdg)) << ","
           << "\"n_events\":" << shardNEvents << ","
           << "\"primary_hit_arm\":\"" << jsonEscape(cfg.primaryHitArm) << "\","
           << "\"calypso_git_sha\":\"" << jsonEscape(cfg.calypsoGitSha) << "\","
           << "\"frames\":{\"tracks_s13\":\"physical_faser_F_GeV_mm\",\"hits_micro\":\"physical_faser_F_mm\",\"qop_unit\":\"GeV^-1\"},"
           << "\"stage_map\":{\"0\":\"pre_refit_ckf\",\"1\":\"post_refit_ckf1\",\"2\":\"merge_ckf1\"},"
           << "\"arm_id_map\":{";
    bool firstMap = true;
    for (const auto& s : armSpecs) {
      if (!firstMap) metaJs << ",";
      firstMap = false;
      metaJs << "\"" << jsonEscape(s.name) << "\":" << s.arm_id;
    }
    metaJs << "}}";

    outFile->cd();
    TNamed metaObj("stage13_schema_json", metaJs.str().c_str());
    metaObj.Write("stage13_schema_json", TObject::kOverwrite);
    tTracks->Write("", TObject::kOverwrite);
    tHits->Write("", TObject::kOverwrite);
    outFile->Close();

    // =========================================================================
    // 6. Write Compact Shard `summary.json`
    // =========================================================================
    const DistSummary duAllStats = computeDistSummary(duAllUm);
    const DistSummary duOnTrkStats = computeDistSummary(duOnTrackUm);
    const std::array<DistSummary, 2> duSideStats = {
        computeDistSummary(duBySideUm[0]),
        computeDistSummary(duBySideUm[1]),
    };
    const std::array<DistSummary, 4> duStationStats = {
        computeDistSummary(duByStationUm[0]),
        computeDistSummary(duByStationUm[1]),
        computeDistSummary(duByStationUm[2]),
        computeDistSummary(duByStationUm[3]),
    };
    const std::array<DistSummary, 3> duRdoStats = {
        computeDistSummary(duByRdoUm[0]),
        computeDistSummary(duByRdoUm[1]),
        computeDistSummary(duByRdoUm[2]),
    };
    const PairCorrStats corrAll = computePairCorr(stereoPairsAllMm);
    const PairCorrStats corrCore = computePairCorr(stereoPairsCoreMm);
    const PairCorrStats corrClean = computePairCorr(stereoPairsCleanMm);

    std::ofstream ofs(cfg.outputJson);
    if (!ofs.is_open()) {
      throw std::runtime_error("Failed to open output JSON: " + cfg.outputJson);
    }
    ofs << "{\n"
        << "  \"schema_version\": 1,\n"
        << "  \"status\": \"ok\",\n"
        << "  \"dataset_id\": \"" << jsonEscape(cfg.datasetId) << "\",\n"
        << "  \"shard_id\": \"" << jsonEscape(cfg.shardId) << "\",\n"
        << "  \"shard_hash\": \"" << shardHash << "\",\n"
        << "  \"scan_mode\": \"" << cfg.scanModeStr << "\",\n"
        << "  \"scan_mode_int\": " << static_cast<int>(cfg.scanMode) << ",\n"
        << "  \"beam_p_GeV\": " << jsonFloat(cfg.beamPGeV) << ",\n"
        << "  \"pdg\": " << cfg.pdg << ",\n"
        << "  \"q_true\": " << static_cast<int>(pdgToCharge(cfg.pdg)) << ",\n"
        << "  \"n_events\": " << shardNEvents << ",\n"
        << "  \"n_wafers_loaded\": " << waferMap.size() << ",\n"
        << "  \"tracks_s13_rows\": " << nTracksRows << ",\n"
        << "  \"hits_micro_rows\": " << nHitsRows << ",\n"
        << "  \"primary_hit_arm\": \"" << jsonEscape(cfg.primaryHitArm) << "\",\n"
        << "  \"calypso_git_sha\": \"" << jsonEscape(cfg.calypsoGitSha) << "\",\n"
        << "  \"output_root\": \"" << jsonEscape(cfg.outputRoot) << "\",\n"
        << "  \"frames\": {\n"
        << "    \"tracks_s13\": \"physical_faser_F_GeV_mm\",\n"
        << "    \"hits_micro\": \"physical_faser_F_mm\",\n"
        << "    \"qop_unit\": \"GeV^-1\"\n"
        << "  },\n"
        << "  \"truth_sources\": {\n"
        << "    \"p_g4_s1\": \"" << jsonEscape(pG4S1Source) << "\",\n"
        << "    \"p_g4_ift\": \"" << jsonEscape(pG4IftSource) << "\",\n"
        << "    \"p_truth_ref_3st_paired\": \"" << jsonEscape(pTruthRef3stPairedSource) << "\"\n"
        << "  },\n"
        << "  \"cursor_integrity\": {\n"
        << "    \"min_refit_measurements\": " << cfg.minRefitMeasurements << ",\n"
        << "    \"total_ckf1_entries_checked\": " << totalCkf1EntriesChecked << ",\n"
        << "    \"total_cursor_desyncs\": " << totalCursorDesyncs << "\n"
        << "  },\n"
        << "  \"stage_map\": {\"0\": \"pre_refit_ckf\", \"1\": \"post_refit_ckf1\", \"2\": \"merge_ckf1\"},\n"
        << "  \"arm_id_map\": {";
    for (size_t i = 0; i < armSpecs.size(); ++i) {
      if (i > 0) ofs << ", ";
      ofs << "\"" << jsonEscape(armSpecs[i].name) << "\": " << armSpecs[i].arm_id;
    }
    ofs << "},\n"
        << "  \"merged_arms\": [";
    for (size_t i = 0; i < mergedArmNames.size(); ++i) {
      if (i > 0) ofs << ", ";
      ofs << "\"" << jsonEscape(mergedArmNames[i]) << "\"";
    }
    ofs << "],\n"
        << "  \"micro_hits\": {\n"
        << "    \"n_primary_hits\": " << nHitsPrimary << ",\n"
        << "    \"n_on_track\": " << nHitsOnTrack << ",\n"
        << "    \"max_abs_du_check_diff_um\": " << jsonFloat(maxAbsDuCheckDiffMm * 1000.0) << ",\n"
        << "    \"n_du_check_violations_0p1um\": " << nDuCheckViolations << ",\n"
        << "    \"du_check_pass_0p1um\": " << (nDuCheckViolations == 0 ? "true" : "false") << ",\n"
        << "    \"inclusive\": ";
    writeDistSummaryJson(ofs, duAllStats, "_um");
    ofs << ",\n    \"on_track\": ";
    writeDistSummaryJson(ofs, duOnTrkStats, "_um");
    ofs << ",\n    \"by_side\": {\n"
        << "      \"0\": ";
    writeDistSummaryJson(ofs, duSideStats[0], "_um");
    ofs << ",\n      \"1\": ";
    writeDistSummaryJson(ofs, duSideStats[1], "_um");
    ofs << "\n    },\n"
        << "    \"by_station\": {\n"
        << "      \"0\": ";
    writeDistSummaryJson(ofs, duStationStats[0], "_um");
    ofs << ",\n      \"1\": ";
    writeDistSummaryJson(ofs, duStationStats[1], "_um");
    ofs << ",\n      \"2\": ";
    writeDistSummaryJson(ofs, duStationStats[2], "_um");
    ofs << ",\n      \"3\": ";
    writeDistSummaryJson(ofs, duStationStats[3], "_um");
    ofs << "\n    },\n"
        << "    \"by_rdo_size\": {\n"
        << "      \"1\": ";
    writeDistSummaryJson(ofs, duRdoStats[0], "_um");
    ofs << ",\n      \"2\": ";
    writeDistSummaryJson(ofs, duRdoStats[1], "_um");
    ofs << ",\n      \"3p\": ";
    writeDistSummaryJson(ofs, duRdoStats[2], "_um");
    ofs << "\n    },\n"
        << "    \"stereo_side_correlation\": {\n"
        << "      \"all_primary\": ";
    writePairCorrJson(ofs, corrAll);
    ofs << ",\n      \"core_0p25mm\": ";
    writePairCorrJson(ofs, corrCore);
    ofs << ",\n      \"on_track_single_particle\": ";
    writePairCorrJson(ofs, corrClean);
    ofs << "\n    }\n"
        << "  },\n"
        << "  \"arms\": {\n";

    bool firstArm = true;
    for (const auto& kv : armStatsMap) {
      const ArmStats& a = kv.second;
      if (!firstArm) ofs << ",\n";
      firstArm = false;
      const double fbFrac = (a.n_ckf_tracks_total > 0)
                                ? (static_cast<double>(a.n_refit_fallback_all) /
                                   static_cast<double>(a.n_ckf_tracks_total))
                                : 0.0;
      ofs << "    \"" << jsonEscape(a.arm_name) << "\": {\n"
          << "      \"arm_id\": " << a.arm_id << ",\n"
          << "      \"frame_rot\": " << (a.frame_rot ? "true" : "false") << ",\n"
          << "      \"is_4st_arm\": " << (a.is_4st_arm ? "true" : "false") << ",\n"
          << "      \"ckf_file\": \"" << jsonEscape(a.ckf_file) << "\",\n"
          << "      \"ckf1_file\": \"" << jsonEscape(a.ckf1_file) << "\",\n"
          << "      \"n_events\": " << a.n_events << ",\n"
          << "      \"n_events_multi_track\": " << a.n_events_multi_track << ",\n"
          << "      \"n_ckf_tracks_total\": " << a.n_ckf_tracks_total << ",\n"
          << "      \"n_ckf1_entries\": " << a.n_ckf1_entries << ",\n"
          << "      \"n_refit_ok_all\": " << a.n_refit_ok_all << ",\n"
          << "      \"n_refit_fallback_all\": " << a.n_refit_fallback_all << ",\n"
          << "      \"n_refit_skipped_lt_min\": " << a.n_refit_skipped_lt_min << ",\n"
          << "      \"refit_fallback_frac\": " << jsonFloat(fbFrac) << ",\n"
          << "      \"stages\": {\n";

      bool firstSt = true;
      for (const auto& skv : a.stages) {
        const int stId = skv.first;
        const StageStats& st = skv.second;
        const DistSummary resDs = computeDistSummary(st.res_qop_norm_g95);
        const DistSummary pullDs = computeDistSummary(st.pull_qop_true_g95);
        const DistSummary errDs = computeDistSummary(st.err_qop_fit_g95);
        const DistSummary pRelDs = computeDistSummary(st.p_reco_rel_g95);

        if (!firstSt) ofs << ",\n";
        firstSt = false;
        ofs << "        \"" << stId << "\": {\n"
            << "          \"n_rows\": " << st.n_rows << ",\n"
            << "          \"n_has_track\": " << st.n_has_track << ",\n"
            << "          \"n_good95\": " << st.n_good95 << ",\n"
            << "          \"n_good95_matched_p07\": " << st.n_good95_matched_p07 << ",\n"
            << "          \"n_refit_ok\": " << st.n_refit_ok << ",\n"
            << "          \"n_refit_fallback\": " << st.n_refit_fallback << ",\n"
            << "          \"n_charge_misid\": " << st.n_charge_misid << ",\n"
            << "          \"err_qop_fit_median_GeVinv\": " << jsonFloat(errDs.median) << ",\n"
            << "          \"p_reco_rel_median\": " << jsonFloat(pRelDs.median) << ",\n"
            << "          \"res_qop_norm_good95\": ";
        writeDistSummaryJson(ofs, resDs, "");
        ofs << ",\n          \"pull_qop_true_good95\": ";
        writeDistSummaryJson(ofs, pullDs, "");
        if (stId == 2) {
          ofs << ",\n          \"n_merge_chose_fwd\": " << st.n_merge_chose_fwd
              << ",\n          \"n_merge_chose_bwd\": " << st.n_merge_chose_bwd
              << ",\n          \"n_merge_neither\": " << st.n_merge_neither;
        }
        ofs << "\n        }";
      }
      ofs << "\n      }\n    }";
    }
    ofs << "\n  }\n}\n";
    ofs.flush();
    if (!ofs.good()) {
      throw std::runtime_error("Write error while writing output JSON: " + cfg.outputJson);
    }
    ofs.close();

    std::cout << "[stage13_gun_reduce] OK: shard=" << cfg.shardId
              << " events=" << shardNEvents
              << " tracks_s13=" << nTracksRows
              << " hits_micro=" << nHitsRows
              << " max_du_diff_um=" << std::setprecision(4) << (maxAbsDuCheckDiffMm * 1000.0)
              << " desyncs=" << totalCursorDesyncs << "\n";
    return 0;
  } catch (const std::exception& ex) {
    std::cerr << "[stage13_gun_reduce] ERROR: " << ex.what() << "\n";
    return 1;
  }
}
