// Stage 16 High-Speed C++17 Multi-Subchunk Private Gun Reducer.
//
// Reads all N_SUBCHUNKS (default 4) subchunk directories (`sub_0..sub_{N-1}`),
// reducing each subchunk's `truth_gun.json` + active arms' `*_ckf_summary.root`
// (stage=0) and `*_ckf1_summary.root` (stage=1) into ONE Zstd-9 compressed
// `gun_compact.root` (`TTree "tracks_s16"` + `TNamed "stage16_schema_json"`)
// and ONE atomically written sibling `summary.json`.
//
// Frozen Stage 16 Contract (`#547` §2.A) Guardrails:
//   - Signed curvature residual (P0 Trap #1):
//       res_qop_signed = q_true * p_truth_GeV * qop_fit - 1.0
//       (r < -1 => charge flip, r > 0 => bremsstrahlung loss for BOTH q = +-1!)
//     plus legacy res_qop_norm = (qop_fit - qop_truth_GeVinv) / |qop_truth_GeVinv|.
//   - Frame sign (P0 Trap #3):
//       frame_rot = true ONLY for `rot_*` arms; `false` for BOTH `unrot_*` AND `master_*`!
//   - Direct station counts `in_st0..in_st3` from `measurementVolume in {2, 25, 27, 29}`
//     (verified identical `std::vector<std::vector<double>>` on BOTH `base_9efc808c` and
//     Tier-3/Stage 16 overlay `RootTrajectorySummaryWriterTool.cxx`).
//   - Exact 1-to-1 sequential cursor alignment between `*_ckf_summary.root` (1 entry/event)
//     and `*_ckf1_summary.root` (1 entry per track with nMeasurements >= 12), asserting
//     `ckf1.event_nr == ckf.event_nr` and copying pre-refit CKF on refit failure/fallback.
//   - Zero deprecation warnings under `g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic`.

#include <Compression.h>
#include <TFile.h>
#include <TNamed.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <sys/stat.h>
#include <unistd.h>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
constexpr float kNaNf = std::numeric_limits<float>::quiet_NaN();
constexpr double kPhiPlusOne = 0.8413447460685429;
constexpr double kPhiMinusOne = 0.15865525393145707;

// =============================================================================
// Minimal Zero-Dependency RFC 8259 JSON Parser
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

  double optNum(const std::string& key, double defVal) const {
    const JsonVal* v = find(key);
    if (!v || v->isNull()) return defVal;
    if (!v->isNumber()) {
      throw std::runtime_error("JSON key '" + key + "' is not numeric");
    }
    return v->nval;
  }

  std::string optStr(const std::string& key, const std::string& defVal) const {
    const JsonVal* v = find(key);
    if (!v || v->isNull()) return defVal;
    if (!v->isString()) {
      throw std::runtime_error("JSON key '" + key + "' is not a string");
    }
    return v->sval;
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
    throw std::runtime_error(std::string("Unexpected JSON token '") + c + "' at offset " +
                             std::to_string(pos_));
  }

  JsonVal parseObject() {
    JsonVal v;
    v.type = JsonVal::Type::Object;
    get();
    skipWs();
    if (peek() == '}') {
      get();
      return v;
    }
    while (true) {
      skipWs();
      if (peek() != '"') {
        throw std::runtime_error("Expected string key in JSON object at offset " +
                                 std::to_string(pos_));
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
        throw std::runtime_error("Expected ',' or '}' in JSON object at offset " +
                                 std::to_string(pos_));
      }
    }
    return v;
  }

  JsonVal parseArray() {
    JsonVal v;
    v.type = JsonVal::Type::Array;
    get();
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
        throw std::runtime_error("Expected ',' or ']' in JSON array at offset " +
                                 std::to_string(pos_));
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
          case '"': out.push_back('"'); break;
          case '\\': out.push_back('\\'); break;
          case '/': out.push_back('/'); break;
          case 'b': out.push_back('\b'); break;
          case 'f': out.push_back('\f'); break;
          case 'n': out.push_back('\n'); break;
          case 'r': out.push_back('\r'); break;
          case 't': out.push_back('\t'); break;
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
            if (cp < 0x80U) out.push_back(static_cast<char>(cp));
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
// Core Utilities: Frame Transforms, Barcodes, Arm Registry, Robust Stats
// =============================================================================
inline bool fileExists(const std::string& path) {
  struct stat st;
  return (::stat(path.c_str(), &st) == 0) && S_ISREG(st.st_mode);
}

inline uint64_t canonicalBarcode(uint64_t raw_bc) {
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
      return -1;
    case -11:
    case -13:
    case -15:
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

inline void activeDirToFaserSlopes(double phi, double theta, bool rotated,
                                   double& tx_f, double& ty_f) {
  if (!std::isfinite(phi) || !std::isfinite(theta)) {
    tx_f = kNaN;
    ty_f = kNaN;
    return;
  }
  const double st = std::sin(theta);
  const double dx = st * std::cos(phi);
  const double dy = st * std::sin(phi);
  const double dz = std::cos(theta);
  double fx = kNaN, fy = kNaN, fz = kNaN;
  activeToFaserVec(dx, dy, dz, rotated, fx, fy, fz);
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
      case '"': oss << "\\\""; break;
      case '\\': oss << "\\\\"; break;
      case '\n': oss << "\\n"; break;
      case '\r': oss << "\\r"; break;
      case '\t': oss << "\\t"; break;
      default: oss << c; break;
    }
  }
  return oss.str();
}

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

std::pair<double, double> computeMedianAndIqr68(const std::vector<double>& vals) {
  std::vector<double> v;
  v.reserve(vals.size());
  for (double x : vals) {
    if (std::isfinite(x)) v.push_back(x);
  }
  if (v.empty()) return {kNaN, kNaN};
  std::sort(v.begin(), v.end());
  const double med = quantileSorted(v, 0.5);
  const double iqr68 = 0.5 * (quantileSorted(v, kPhiPlusOne) - quantileSorted(v, kPhiMinusOne));
  return {med, iqr68};
}

// =============================================================================
// Frozen Stage 16 Arm Registry (`#547` §1 & P0 Trap #3 Guardrail)
// =============================================================================
struct ArmMeta {
  std::string name;
  int16_t arm_id = -1;
  bool frame_rot = false;
  bool is_backward = false;
  bool is_4st_arm = false;
};

ArmMeta lookupStage16Arm(const std::string& arm) {
  static const std::map<std::string, int16_t> kFixedArmIds = {
      {"rot_3st_fwd", 0},
      {"rot_3st_bwd", 1},
      {"unrot_3st_fwd", 4},
      {"rot_4st_fwd", 5},
      {"rot_4st_bwd", 6},
      {"unrot_4st_fwd", 8},
      {"unrot_3st_bwd", 9},
      {"master_3st_fwd", 10},
      {"master_3st_bwd", 11},
      {"unrot_4st_bwd", 12},
  };
  auto it = kFixedArmIds.find(arm);
  if (it == kFixedArmIds.end()) {
    throw std::runtime_error("Unsupported Stage 16 arm name: '" + arm + "'");
  }
  ArmMeta m;
  m.name = arm;
  m.arm_id = it->second;
  // P0 Trap #3 fix: frame_rot = true ONLY for rot_*; false for BOTH unrot_* AND master_*!
  if (arm.rfind("rot_", 0) == 0) {
    m.frame_rot = true;
  } else if (arm.rfind("unrot_", 0) == 0 || arm.rfind("master_", 0) == 0) {
    m.frame_rot = false;
  } else {
    throw std::runtime_error("Cannot classify frame_rot for arm: '" + arm + "'");
  }
  if (arm.size() >= 4 && arm.compare(arm.size() - 4, 4, "_bwd") == 0) {
    m.is_backward = true;
  } else if (arm.size() >= 4 && arm.compare(arm.size() - 4, 4, "_fwd") == 0) {
    m.is_backward = false;
  } else {
    throw std::runtime_error("Cannot classify direction (_fwd/_bwd) for arm: '" + arm + "'");
  }
  m.is_4st_arm = (arm.find("_4st_") != std::string::npos);
  return m;
}

std::string resolveSummaryFile(const std::string& recoDir, const std::string& arm, bool isCkf1) {
  std::vector<std::string> candidates;
  if (!isCkf1) {
    candidates = {
        recoDir + "/" + arm + "_ckf_summary.root",
        recoDir + "/" + arm + "_track_summary_ckf.root",
    };
  } else {
    candidates = {
        recoDir + "/" + arm + "_ckf1_summary.root",
        recoDir + "/" + arm + "_track_summary_ckf1.root",
    };
  }
  for (const auto& p : candidates) {
    if (fileExists(p)) return p;
  }
  return "";
}

// =============================================================================
// Subchunk & Truth Structures
// =============================================================================
struct SubchunkSpec {
  int subchunk_idx = 0;
  std::string reco_dir;
  std::string truth_json;
  double beam_p_GeV = kNaN;
  int32_t pdg = 0;
  int32_t expected_events = -1;
  int64_t seed = 0;
  int64_t run_number = 0;
};

struct TruthGunEvent {
  int32_t source_entry = -1;
  uint32_t event_nr = 0;
  uint64_t barcode = 0;
  int32_t pdg = 0;
  int8_t charge = 0;
  double x0_F_mm = kNaN;
  double y0_F_mm = kNaN;
  double z0_F_mm = kNaN;
  double p0_GeV = kNaN;
  double tx0_F = kNaN;
  double ty0_F = kNaN;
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
    throw std::runtime_error("truth_gun.json must be a JSON array or contain 'events': " + path);
  }

  std::unordered_map<int32_t, TruthGunEvent> out;
  out.reserve(arr->aval.size() * 2 + 8);
  for (size_t idx = 0; idx < arr->aval.size(); ++idx) {
    const JsonVal& item = arr->aval[idx];
    if (!item.isObject()) {
      throw std::runtime_error("Non-object element in truth_gun.json: " + path);
    }
    TruthGunEvent ev;
    ev.source_entry =
        static_cast<int32_t>(std::llround(item.optNum("source_entry", static_cast<double>(idx))));
    ev.event_nr = static_cast<uint32_t>(
        std::llround(item.optNum("event_nr", static_cast<double>(ev.source_entry))));
    const double bcNum = item.optNum("barcode", item.optNum("primary_barcode", 0.0));
    ev.barcode = (bcNum > 0.0) ? canonicalBarcode(static_cast<uint64_t>(std::llround(bcNum))) : 0ULL;
    const int32_t rawPdg = static_cast<int32_t>(std::llround(item.optNum("pdg", 0.0)));
    ev.pdg = (rawPdg != 0) ? rawPdg : defaultPdg;
    const double qNum =
        item.optNum("charge", item.optNum("q_true", static_cast<double>(pdgToCharge(ev.pdg))));
    ev.charge = (qNum != 0.0) ? static_cast<int8_t>(std::llround(qNum)) : pdgToCharge(ev.pdg);
    ev.x0_F_mm = item.optNum("x0_F", item.optNum("x0_F_mm", kNaN));
    ev.y0_F_mm = item.optNum("y0_F", item.optNum("y0_F_mm", kNaN));
    ev.z0_F_mm = item.optNum("z0_F", item.optNum("z0_F_mm", kNaN));
    const double px = item.optNum("px0_GeV", kNaN);
    const double py = item.optNum("py0_GeV", kNaN);
    const double pz = item.optNum("pz0_GeV", kNaN);
    ev.p0_GeV = item.optNum("p0_GeV", item.optNum("p_truth_GeV", defaultBeamP));
    if (!std::isfinite(ev.p0_GeV) && std::isfinite(px) && std::isfinite(py) && std::isfinite(pz)) {
      ev.p0_GeV = std::sqrt(px * px + py * py + pz * pz);
    }
    ev.tx0_F = item.optNum(
        "tx0_F",
        (std::isfinite(px) && std::isfinite(pz) && std::abs(pz) > 1.0e-12) ? (px / pz) : kNaN);
    ev.ty0_F = item.optNum(
        "ty0_F",
        (std::isfinite(py) && std::isfinite(pz) && std::abs(pz) > 1.0e-12) ? (py / pz) : kNaN);

    if (!out.emplace(ev.source_entry, ev).second) {
      throw std::runtime_error("Duplicate source_entry in truth_gun.json: " +
                               std::to_string(ev.source_entry));
    }
  }
  return out;
}

// =============================================================================
// Event Cache, Track Record & Summary Reader
// =============================================================================
struct EventSiHitCache {
  int32_t source_entry = 0;
  uint32_t event_nr = 0;
  uint64_t primary_bc = 0;
  uint8_t n_sihits_ift = 0;
  uint8_t n_sihits_s1 = 0;
  uint8_t n_sihits_s2 = 0;
  uint8_t n_sihits_s3 = 0;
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
  uint8_t in_st0 = 0;
  uint8_t in_st1 = 0;
  uint8_t in_st2 = 0;
  uint8_t in_st3 = 0;
  uint16_t n_maj_hits = 0;
  uint64_t maj_bc = 0;
  float purity = 0.0f;
  int8_t q_reco = 0;
  double qop_fit = kNaN;
  double err_qop_fit = kNaN;
  double p_reco_GeV = kNaN;
  float tx_F_fit = kNaNf;
  float ty_F_fit = kNaNf;
  float ref_z_F_mm = kNaNf;
};

inline bool isFullStationGood95(const TrackRec& trk, uint64_t primaryBc, bool is4StArm) {
  if (!trk.has_track || !trk.is_good95) return false;
  if (primaryBc == 0ULL || trk.maj_bc != primaryBc || trk.purity < 0.70f) return false;
  if (trk.in_st1 == 0 || trk.in_st2 == 0 || trk.in_st3 == 0) return false;
  if (is4StArm && trk.in_st0 == 0) return false;
  return true;
}

// Truth-first candidate selection (NO reco charge or reco momentum used in matching!)
bool isBetterCandidate(const TrackRec& a, const TrackRec& b, uint64_t primaryBc, bool is4StArm) {
  const bool aMatch = (primaryBc > 0ULL && a.maj_bc == primaryBc && a.purity >= 0.70f);
  const bool bMatch = (primaryBc > 0ULL && b.maj_bc == primaryBc && b.purity >= 0.70f);
  if (aMatch != bMatch) return aMatch;

  const bool aMaj = (primaryBc > 0ULL && a.maj_bc == primaryBc);
  const bool bMaj = (primaryBc > 0ULL && b.maj_bc == primaryBc);
  if (aMaj != bMaj) return aMaj;

  const bool aFull = isFullStationGood95(a, primaryBc, is4StArm);
  const bool bFull = isFullStationGood95(b, primaryBc, is4StArm);
  if (aFull != bFull) return aFull;

  if (a.is_good95 != b.is_good95) return a.is_good95;
  if (a.n_maj_hits != b.n_maj_hits) return a.n_maj_hits > b.n_maj_hits;
  if (a.n_meas != b.n_meas) return a.n_meas > b.n_meas;

  const double ca = std::isfinite(a.chi2_ndof) ? static_cast<double>(a.chi2_ndof) : 1.0e18;
  const double cb = std::isfinite(b.chi2_ndof) ? static_cast<double>(b.chi2_ndof) : 1.0e18;
  if (ca != cb) return ca < cb;
  return a.track_nr < b.track_nr;
}

struct SummaryReader {
  std::unique_ptr<TFile> file;
  TTree* tree = nullptr;
  Long64_t nEntries = 0;

  UInt_t event_nr = 0;
  bool has_event_nr = false;

  // Event-level SiHits (present on BOTH base_9efc808c and Stage 16 overlay when isMC=True)
  std::vector<unsigned int>* siHitStation = nullptr;
  std::vector<unsigned int>* siHitVolume = nullptr;
  std::vector<uint64_t>* siHitParticleId = nullptr;
  std::vector<int>* siHitParticleIsFiducial = nullptr;
  bool has_sihit_station = false;
  bool has_sihit_volume = false;
  bool has_sihit_pid = false;
  bool has_sihit_fid = false;

  // Per-track 1D vectors (verified identical C++ types on base_9efc808c AND Stage 16 overlay)
  std::vector<uint32_t>* track_nr = nullptr;
  std::vector<unsigned int>* nMeasurements = nullptr;
  std::vector<unsigned int>* nOutliers = nullptr;
  std::vector<unsigned int>* nHoles = nullptr;
  std::vector<float>* chi2Sum = nullptr;
  std::vector<unsigned int>* NDF = nullptr;
  std::vector<double>* rMax_hit = nullptr;
  std::vector<unsigned int>* nMajorityHits = nullptr;
  std::vector<uint64_t>* majorityParticleId = nullptr;
  std::vector<bool>* hasFittedParams = nullptr;
  std::vector<float>* surface_x = nullptr;
  std::vector<float>* surface_y = nullptr;
  std::vector<float>* surface_z = nullptr;
  std::vector<float>* ePHI_fit = nullptr;
  std::vector<float>* eTHETA_fit = nullptr;
  std::vector<float>* eQOP_fit = nullptr;
  std::vector<float>* err_eQOP_fit = nullptr;

  bool has_outliers = false;
  bool has_holes = false;
  bool has_maj_hits = false;
  bool has_maj_id = false;
  bool has_surf = false;
  bool has_phi = false;
  bool has_theta = false;
  bool has_err_qop = false;

  // Per-track 2D measurement volumes (`{2: IFT/st0, 25: S1, 27: S2, 29: S3}`)
  std::vector<std::vector<double>>* measVol = nullptr;
  bool has_meas_vol = false;

  void open(const std::string& path, bool needSiHits) {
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
    has_surf = bindOpt("surface_x", &surface_x) &&
               bindOpt("surface_y", &surface_y) &&
               bindOpt("surface_z", &surface_z);
    has_phi = bindOpt("ePHI_fit", &ePHI_fit);
    has_theta = bindOpt("eTHETA_fit", &eTHETA_fit);
    has_meas_vol = bindOpt("measurementVolume", &measVol);

    if (needSiHits) {
      has_sihit_station = bindOpt("siHitStation", &siHitStation);
      has_sihit_volume = bindOpt("siHitVolume", &siHitVolume);
      has_sihit_pid = bindOpt("siHitParticleId", &siHitParticleId);
      has_sihit_fid = bindOpt("siHitParticleIsFiducial", &siHitParticleIsFiducial);
    }
  }
};

TrackRec extractTrackRec(const SummaryReader& rdr,
                         size_t t,
                         bool frameRot,
                         bool refitOkFlag,
                         const TrackRec* fallbackParentCkf) {
  TrackRec trk;
  const bool hf = (*rdr.hasFittedParams)[t];
  const unsigned int nm = (*rdr.nMeasurements)[t];
  const unsigned int nout =
      (rdr.has_outliers && rdr.nOutliers && t < rdr.nOutliers->size()) ? (*rdr.nOutliers)[t] : 0U;
  const unsigned int nhol =
      (rdr.has_holes && rdr.nHoles && t < rdr.nHoles->size()) ? (*rdr.nHoles)[t] : 0U;
  const unsigned int ndf_v = (*rdr.NDF)[t];
  const double chi2_v = static_cast<double>((*rdr.chi2Sum)[t]);
  const double c2ndf =
      (ndf_v > 0U && std::isfinite(chi2_v)) ? (chi2_v / static_cast<double>(ndf_v)) : kNaN;
  const double rmax_v = (*rdr.rMax_hit)[t];
  const double qop_v = static_cast<double>((*rdr.eQOP_fit)[t]);
  const bool invalid_qop = (!hf) || (!std::isfinite(qop_v)) || (std::abs(qop_v) <= 0.0);

  trk.has_track = true;
  trk.refit_ok = refitOkFlag;
  trk.track_nr =
      (rdr.track_nr && t < rdr.track_nr->size()) ? (*rdr.track_nr)[t] : static_cast<uint32_t>(t);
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
                  std::isfinite(rmax_v) && (rmax_v >= 0.0) && (rmax_v < 95.0);

  const unsigned int nmaj =
      (rdr.has_maj_hits && rdr.nMajorityHits && t < rdr.nMajorityHits->size())
          ? (*rdr.nMajorityHits)[t]
          : 0U;
  trk.n_maj_hits = clampU16(nmaj);
  trk.maj_bc = (rdr.has_maj_id && rdr.majorityParticleId && t < rdr.majorityParticleId->size())
                   ? canonicalBarcode((*rdr.majorityParticleId)[t])
                   : 0ULL;
  trk.purity =
      (nm > 0U) ? static_cast<float>(static_cast<double>(nmaj) / static_cast<double>(nm)) : 0.0f;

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

  // Direct station measurement counts from `measurementVolume in {2, 25, 27, 29}`
  if (rdr.has_meas_vol && rdr.measVol && t < rdr.measVol->size()) {
    size_t c0 = 0, c1 = 0, c2 = 0, c3 = 0;
    for (double vRaw : (*rdr.measVol)[t]) {
      const long long vol = std::llround(vRaw);
      if (vol == 2LL) ++c0;
      else if (vol == 25LL) ++c1;
      else if (vol == 27LL) ++c2;
      else if (vol == 29LL) ++c3;
    }
    trk.in_st0 = clampU8(c0);
    trk.in_st1 = clampU8(c1);
    trk.in_st2 = clampU8(c2);
    trk.in_st3 = clampU8(c3);
  } else if (fallbackParentCkf != nullptr) {
    trk.in_st0 = fallbackParentCkf->in_st0;
    trk.in_st1 = fallbackParentCkf->in_st1;
    trk.in_st2 = fallbackParentCkf->in_st2;
    trk.in_st3 = fallbackParentCkf->in_st3;
  }

  return trk;
}

// =============================================================================
// Per-(Arm, Stage) Summary Accumulator
// =============================================================================
struct ArmStageStats {
  std::string arm_name;
  int16_t arm_id = -1;
  int stage = 0;
  bool frame_rot = false;
  bool is_backward = false;
  bool is_4st_arm = false;
  Long64_t n_rows = 0;
  Long64_t n_has_track = 0;
  Long64_t n_good95 = 0;
  Long64_t n_full_station_good95 = 0;
  Long64_t n_misid = 0;
  Long64_t n_refit_ok = 0;
  Long64_t n_refit_fallback = 0;
  std::vector<double> res_qop_signed_full_g95;
};

// =============================================================================
// CLI Configuration & Subchunk Manifest Loading
// =============================================================================
struct Config {
  std::string workDir;
  std::string subchunkManifest;
  int nSubchunks = 4;
  std::string shardId;
  std::string scanModeStr;
  int8_t scanMode = 3;
  double defaultBeamPGeV = kNaN;
  int32_t defaultPdg = 0;
  std::vector<std::string> arms;
  std::string outputRoot;
  std::string outputJson;
  int32_t expectedTotalEvents = -1;
  std::string calypsoGitSha = "unknown";
  std::string masterGitSha = "9efc808c";
  uint16_t minRefitMeasurements = 12U;
  bool allowMissingCkf1 = false;
};

std::vector<std::string> splitCsv(const std::string& s) {
  std::vector<std::string> out;
  std::stringstream ss(s);
  std::string tok;
  while (std::getline(ss, tok, ',')) {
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
    if (arg == "--work-dir") cfg.workDir = next();
    else if (arg == "--subchunk-manifest") cfg.subchunkManifest = next();
    else if (arg == "--n-subchunks") cfg.nSubchunks = std::stoi(next());
    else if (arg == "--shard-id") cfg.shardId = next();
    else if (arg == "--scan-mode") cfg.scanModeStr = next();
    else if (arg == "--beam-p-gev") cfg.defaultBeamPGeV = std::stod(next());
    else if (arg == "--pdg") cfg.defaultPdg = std::stoi(next());
    else if (arg == "--arms") cfg.arms = splitCsv(next());
    else if (arg == "--output-root" || arg == "--out-root") cfg.outputRoot = next();
    else if (arg == "--output-json" || arg == "--out-json") cfg.outputJson = next();
    else if (arg == "--expected-events") cfg.expectedTotalEvents = std::stoi(next());
    else if (arg == "--calypso-git-sha") cfg.calypsoGitSha = next();
    else if (arg == "--master-git-sha") cfg.masterGitSha = next();
    else if (arg == "--min-refit-meas") cfg.minRefitMeasurements = clampU16(std::stoul(next()));
    else if (arg == "--allow-missing-ckf1") cfg.allowMissingCkf1 = true;
    else throw std::runtime_error("Unknown CLI argument: " + arg);
  }

  if (cfg.shardId.empty() || cfg.scanModeStr.empty() || cfg.arms.empty() ||
      cfg.outputRoot.empty() || cfg.outputJson.empty()) {
    throw std::runtime_error(
        "Missing required arguments. Required: --shard-id --scan-mode --arms "
        "--output-root --output-json and (--subchunk-manifest or --work-dir)");
  }
  if (cfg.subchunkManifest.empty() && cfg.workDir.empty()) {
    throw std::runtime_error("Must specify either --subchunk-manifest or --work-dir");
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
  return cfg;
}

std::vector<SubchunkSpec> buildSubchunkSpecs(const Config& cfg) {
  std::vector<SubchunkSpec> specs;
  if (!cfg.subchunkManifest.empty()) {
    const JsonVal root = loadJsonFile(cfg.subchunkManifest);
    const JsonVal* arr = root.isArray() ? &root : root.find("subchunks");
    if (!arr || !arr->isArray() || arr->aval.empty()) {
      throw std::runtime_error("subchunk manifest missing non-empty 'subchunks' array: " +
                               cfg.subchunkManifest);
    }
    specs.reserve(arr->aval.size());
    for (size_t i = 0; i < arr->aval.size(); ++i) {
      const JsonVal& it = arr->aval[i];
      if (!it.isObject()) {
        throw std::runtime_error("Non-object entry in subchunk manifest");
      }
      SubchunkSpec sc;
      sc.subchunk_idx =
          static_cast<int>(std::llround(it.optNum("subchunk_idx", static_cast<double>(i))));
      sc.reco_dir = it.optStr("reco_dir", "");
      if (sc.reco_dir.empty()) {
        const std::string subDir = it.optStr("sub_dir", "");
        if (!subDir.empty()) {
          const std::string cand = subDir + "/reco";
          sc.reco_dir = fileExists(cand + "/truth_gun.json") ? cand : subDir;
        } else if (!cfg.workDir.empty()) {
          const std::string subDirDef = cfg.workDir + "/sub_" + std::to_string(sc.subchunk_idx);
          const std::string cand = subDirDef + "/reco";
          sc.reco_dir = fileExists(cand + "/truth_gun.json") ? cand : subDirDef;
        }
      }
      if (sc.reco_dir.empty()) {
        throw std::runtime_error("Subchunk " + std::to_string(sc.subchunk_idx) +
                                 " missing reco_dir/sub_dir");
      }
      sc.truth_json = it.optStr("truth_json", sc.reco_dir + "/truth_gun.json");
      sc.beam_p_GeV = it.optNum("beam_p_GeV", it.optNum("p_gev", cfg.defaultBeamPGeV));
      sc.pdg = static_cast<int32_t>(std::llround(it.optNum("pdg", static_cast<double>(cfg.defaultPdg))));
      sc.expected_events = static_cast<int32_t>(std::llround(it.optNum("n_events", -1.0)));
      sc.seed = static_cast<int64_t>(std::llround(it.optNum("seed", 0.0)));
      sc.run_number = static_cast<int64_t>(std::llround(it.optNum("run_number", 0.0)));
      if (!std::isfinite(sc.beam_p_GeV) || sc.beam_p_GeV <= 0.0) {
        throw std::runtime_error("Invalid beam_p_GeV for subchunk " + std::to_string(sc.subchunk_idx));
      }
      if (sc.pdg == 0) {
        throw std::runtime_error("Missing non-zero pdg for subchunk " + std::to_string(sc.subchunk_idx));
      }
      specs.push_back(std::move(sc));
    }
  } else {
    if (cfg.nSubchunks <= 0) {
      throw std::runtime_error("--n-subchunks must be positive");
    }
    if (!std::isfinite(cfg.defaultBeamPGeV) || cfg.defaultBeamPGeV <= 0.0) {
      throw std::runtime_error("--beam-p-gev required and positive when --subchunk-manifest is omitted");
    }
    if (cfg.defaultPdg == 0) {
      throw std::runtime_error("--pdg required when --subchunk-manifest is omitted");
    }
    specs.reserve(static_cast<size_t>(cfg.nSubchunks));
    for (int c = 0; c < cfg.nSubchunks; ++c) {
      SubchunkSpec sc;
      sc.subchunk_idx = c;
      const std::string subDir = cfg.workDir + "/sub_" + std::to_string(c);
      const std::string cand = subDir + "/reco";
      sc.reco_dir = fileExists(cand + "/truth_gun.json") ? cand : subDir;
      sc.truth_json = sc.reco_dir + "/truth_gun.json";
      sc.beam_p_GeV = cfg.defaultBeamPGeV;
      sc.pdg = cfg.defaultPdg;
      specs.push_back(std::move(sc));
    }
  }

  std::sort(specs.begin(), specs.end(), [](const SubchunkSpec& a, const SubchunkSpec& b) {
    return a.subchunk_idx < b.subchunk_idx;
  });
  return specs;
}

void atomicWriteTextFile(const std::string& path, const std::string& content) {
  const std::string tmpPath = path + ".tmp." + std::to_string(::getpid());
  {
    std::ofstream ofs(tmpPath, std::ios::out | std::ios::trunc);
    if (!ofs.is_open()) {
      throw std::runtime_error("Failed to open temp file for atomic write: " + tmpPath);
    }
    ofs << content;
    ofs.flush();
    if (!ofs.good()) {
      throw std::runtime_error("Write error while writing temp file: " + tmpPath);
    }
  }
  if (std::rename(tmpPath.c_str(), path.c_str()) != 0) {
    std::remove(tmpPath.c_str());
    throw std::runtime_error("Atomic rename failed: " + tmpPath + " -> " + path);
  }
}

}  // namespace

// =============================================================================
// Main Driver
// =============================================================================
int main(int argc, char** argv) {
  try {
    const Config cfg = parseArgs(argc, argv);
    const uint64_t shardHash = fnv1a64String(cfg.shardId);
    const std::vector<SubchunkSpec> subchunks = buildSubchunkSpecs(cfg);

    // Validate and freeze active ArmMeta list
    std::vector<ArmMeta> armMetas;
    armMetas.reserve(cfg.arms.size());
    std::set<std::string> seenArms;
    for (const auto& armName : cfg.arms) {
      if (!seenArms.insert(armName).second) {
        throw std::runtime_error("Duplicate arm name in --arms: " + armName);
      }
      ArmMeta meta = lookupStage16Arm(armName);
      if (cfg.scanMode == 4 && armName.rfind("master_", 0) == 0) {
        throw std::runtime_error("official_master arm '" + armName +
                                 "' is strictly forbidden in 4st mode");
      }
      armMetas.push_back(std::move(meta));
    }

    // Open Zstd-9 compact output ROOT file
    std::unique_ptr<TFile> outFile(TFile::Open(
        cfg.outputRoot.c_str(),
        "RECREATE",
        "Stage 16 Compact Private Gun Tuples",
        ROOT::CompressionSettings(ROOT::RCompressionSetting::EAlgorithm::kZSTD, 9)));
    if (!outFile || outFile->IsZombie()) {
      throw std::runtime_error("Failed to create output ROOT file: " + cfg.outputRoot);
    }
    outFile->cd();

    // =========================================================================
    // 1. Frozen `tracks_s16` TTree (`#547` §2.A verbatim 49-branch schema)
    // =========================================================================
    TTree* tTracks = new TTree(
        "tracks_s16",
        "Stage 16 per-(subchunk,entry,arm,stage) gun tracks (FASER frame F, GeV, mm)");

    ULong64_t b_shard_hash = shardHash;
    Char_t b_subchunk_idx = 0;
    Int_t b_source_entry = 0;
    UInt_t b_event_nr = 0;
    Char_t b_scan_mode = cfg.scanMode;
    Float_t b_beam_p_GeV = kNaNf;
    Int_t b_pdg = 0;
    Char_t b_q_true = 0;
    Double_t b_p_truth_GeV = kNaN;
    Double_t b_qop_truth_GeVinv = kNaN;
    Float_t b_x0_F_mm = kNaNf;
    Float_t b_y0_F_mm = kNaNf;
    Float_t b_z0_F_mm = kNaNf;
    Float_t b_tx0_F = kNaNf;
    Float_t b_ty0_F = kNaNf;
    UChar_t b_n_sihits_ift = 0;
    UChar_t b_n_sihits_s1 = 0;
    UChar_t b_n_sihits_s2 = 0;
    UChar_t b_n_sihits_s3 = 0;

    Short_t b_arm_id = 0;
    Char_t b_stage = 0;
    Char_t b_frame_rot = 0;
    Char_t b_is_backward = 0;
    UChar_t b_has_track = 0;
    UChar_t b_refit_ok = 0;
    UChar_t b_is_good95 = 0;
    UShort_t b_n_meas = 0;
    UShort_t b_n_outliers = 0;
    UShort_t b_n_holes = 0;
    UShort_t b_ndf = 0;
    Float_t b_chi2_ndof = kNaNf;
    Float_t b_rmax_hit_mm = kNaNf;
    UChar_t b_in_st0 = 0;
    UChar_t b_in_st1 = 0;
    UChar_t b_in_st2 = 0;
    UChar_t b_in_st3 = 0;
    UShort_t b_n_maj_hits = 0;
    UChar_t b_maj_bc_match = 0;
    Float_t b_purity = 0.0f;
    Char_t b_q_reco = 0;
    Double_t b_qop_fit = kNaN;
    Double_t b_err_qop_fit = kNaN;
    Double_t b_p_reco_GeV = kNaN;
    Double_t b_res_qop_signed = kNaN;
    Double_t b_res_qop_norm = kNaN;
    Double_t b_pull_qop_true = kNaN;
    Float_t b_tx_F_fit = kNaNf;
    Float_t b_ty_F_fit = kNaNf;
    Float_t b_ref_z_F_mm = kNaNf;

    tTracks->Branch("shard_hash", &b_shard_hash, "shard_hash/l");
    tTracks->Branch("subchunk_idx", &b_subchunk_idx, "subchunk_idx/B");
    tTracks->Branch("source_entry", &b_source_entry, "source_entry/I");
    tTracks->Branch("event_nr", &b_event_nr, "event_nr/i");
    tTracks->Branch("scan_mode", &b_scan_mode, "scan_mode/B");
    tTracks->Branch("beam_p_GeV", &b_beam_p_GeV, "beam_p_GeV/F");
    tTracks->Branch("pdg", &b_pdg, "pdg/I");
    tTracks->Branch("q_true", &b_q_true, "q_true/B");
    tTracks->Branch("p_truth_GeV", &b_p_truth_GeV, "p_truth_GeV/D");
    tTracks->Branch("qop_truth_GeVinv", &b_qop_truth_GeVinv, "qop_truth_GeVinv/D");
    tTracks->Branch("x0_F_mm", &b_x0_F_mm, "x0_F_mm/F");
    tTracks->Branch("y0_F_mm", &b_y0_F_mm, "y0_F_mm/F");
    tTracks->Branch("z0_F_mm", &b_z0_F_mm, "z0_F_mm/F");
    tTracks->Branch("tx0_F", &b_tx0_F, "tx0_F/F");
    tTracks->Branch("ty0_F", &b_ty0_F, "ty0_F/F");
    tTracks->Branch("n_sihits_ift", &b_n_sihits_ift, "n_sihits_ift/b");
    tTracks->Branch("n_sihits_s1", &b_n_sihits_s1, "n_sihits_s1/b");
    tTracks->Branch("n_sihits_s2", &b_n_sihits_s2, "n_sihits_s2/b");
    tTracks->Branch("n_sihits_s3", &b_n_sihits_s3, "n_sihits_s3/b");

    tTracks->Branch("arm_id", &b_arm_id, "arm_id/S");
    tTracks->Branch("stage", &b_stage, "stage/B");
    tTracks->Branch("frame_rot", &b_frame_rot, "frame_rot/B");
    tTracks->Branch("is_backward", &b_is_backward, "is_backward/B");
    tTracks->Branch("has_track", &b_has_track, "has_track/b");
    tTracks->Branch("refit_ok", &b_refit_ok, "refit_ok/b");
    tTracks->Branch("is_good95", &b_is_good95, "is_good95/b");
    tTracks->Branch("n_meas", &b_n_meas, "n_meas/s");
    tTracks->Branch("n_outliers", &b_n_outliers, "n_outliers/s");
    tTracks->Branch("n_holes", &b_n_holes, "n_holes/s");
    tTracks->Branch("ndf", &b_ndf, "ndf/s");
    tTracks->Branch("chi2_ndof", &b_chi2_ndof, "chi2_ndof/F");
    tTracks->Branch("rmax_hit_mm", &b_rmax_hit_mm, "rmax_hit_mm/F");
    tTracks->Branch("in_st0", &b_in_st0, "in_st0/b");
    tTracks->Branch("in_st1", &b_in_st1, "in_st1/b");
    tTracks->Branch("in_st2", &b_in_st2, "in_st2/b");
    tTracks->Branch("in_st3", &b_in_st3, "in_st3/b");
    tTracks->Branch("n_maj_hits", &b_n_maj_hits, "n_maj_hits/s");
    tTracks->Branch("maj_bc_match", &b_maj_bc_match, "maj_bc_match/b");
    tTracks->Branch("purity", &b_purity, "purity/F");
    tTracks->Branch("q_reco", &b_q_reco, "q_reco/B");
    tTracks->Branch("qop_fit", &b_qop_fit, "qop_fit/D");
    tTracks->Branch("err_qop_fit", &b_err_qop_fit, "err_qop_fit/D");
    tTracks->Branch("p_reco_GeV", &b_p_reco_GeV, "p_reco_GeV/D");
    tTracks->Branch("res_qop_signed", &b_res_qop_signed, "res_qop_signed/D");
    tTracks->Branch("res_qop_norm", &b_res_qop_norm, "res_qop_norm/D");
    tTracks->Branch("pull_qop_true", &b_pull_qop_true, "pull_qop_true/D");
    tTracks->Branch("tx_F_fit", &b_tx_F_fit, "tx_F_fit/F");
    tTracks->Branch("ty_F_fit", &b_ty_F_fit, "ty_F_fit/F");
    tTracks->Branch("ref_z_F_mm", &b_ref_z_F_mm, "ref_z_F_mm/F");

    // Global summary accumulators across all subchunks
    std::map<std::pair<std::string, int>, ArmStageStats> armStageStats;
    for (const auto& am : armMetas) {
      for (int st : {0, 1}) {
        ArmStageStats s;
        s.arm_name = am.name;
        s.arm_id = am.arm_id;
        s.stage = st;
        s.frame_rot = am.frame_rot;
        s.is_backward = am.is_backward;
        s.is_4st_arm = am.is_4st_arm;
        armStageStats[{am.name, st}] = std::move(s);
      }
    }

    Long64_t totalEvents = 0;
    Long64_t totalCkf1EntriesChecked = 0;
    Long64_t totalCursorDesyncs = 0;

    auto emitTrackRow = [&](int subIdx,
                            int32_t srcEntry,
                            double beamPGeV,
                            const EventSiHitCache& evCache,
                            const TruthGunEvent& truthEv,
                            const ArmMeta& am,
                            int8_t stageVal,
                            const TrackRec& trk) {
      b_shard_hash = shardHash;
      b_subchunk_idx = static_cast<Char_t>(subIdx);
      b_source_entry = srcEntry;
      b_event_nr = evCache.event_nr;
      b_scan_mode = cfg.scanMode;
      b_beam_p_GeV = static_cast<Float_t>(beamPGeV);
      b_pdg = truthEv.pdg;
      b_q_true = truthEv.charge;

      const double pTruth = (std::isfinite(truthEv.p0_GeV) && truthEv.p0_GeV > 0.0)
                                ? truthEv.p0_GeV
                                : beamPGeV;
      const double qopTruth = (b_q_true != 0 && std::isfinite(pTruth) && pTruth > 0.0)
                                  ? (static_cast<double>(b_q_true) / pTruth)
                                  : kNaN;

      b_p_truth_GeV = pTruth;
      b_qop_truth_GeVinv = qopTruth;
      b_x0_F_mm = static_cast<Float_t>(truthEv.x0_F_mm);
      b_y0_F_mm = static_cast<Float_t>(truthEv.y0_F_mm);
      b_z0_F_mm = static_cast<Float_t>(truthEv.z0_F_mm);
      b_tx0_F = static_cast<Float_t>(truthEv.tx0_F);
      b_ty0_F = static_cast<Float_t>(truthEv.ty0_F);
      b_n_sihits_ift = evCache.n_sihits_ift;
      b_n_sihits_s1 = evCache.n_sihits_s1;
      b_n_sihits_s2 = evCache.n_sihits_s2;
      b_n_sihits_s3 = evCache.n_sihits_s3;

      b_arm_id = am.arm_id;
      b_stage = stageVal;
      b_frame_rot = am.frame_rot ? 1 : 0;
      b_is_backward = am.is_backward ? 1 : 0;
      b_has_track = trk.has_track ? 1 : 0;
      b_refit_ok = trk.refit_ok ? 1 : 0;
      b_is_good95 = trk.is_good95 ? 1 : 0;
      b_n_meas = trk.n_meas;
      b_n_outliers = trk.n_outliers;
      b_n_holes = trk.n_holes;
      b_ndf = trk.ndf;
      b_chi2_ndof = trk.chi2_ndof;
      b_rmax_hit_mm = trk.rmax_hit_mm;
      b_in_st0 = trk.in_st0;
      b_in_st1 = trk.in_st1;
      b_in_st2 = trk.in_st2;
      b_in_st3 = trk.in_st3;
      b_n_maj_hits = trk.n_maj_hits;
      const bool bcMatch = (evCache.primary_bc > 0ULL && trk.maj_bc == evCache.primary_bc);
      b_maj_bc_match = bcMatch ? 1 : 0;
      b_purity = trk.purity;
      b_q_reco = trk.q_reco;
      b_qop_fit = trk.qop_fit;
      b_err_qop_fit = trk.err_qop_fit;
      b_p_reco_GeV = trk.p_reco_GeV;
      b_tx_F_fit = trk.tx_F_fit;
      b_ty_F_fit = trk.ty_F_fit;
      b_ref_z_F_mm = trk.ref_z_F_mm;

      if (trk.has_track && std::isfinite(trk.qop_fit) && b_q_true != 0 &&
          std::isfinite(pTruth) && pTruth > 0.0 && std::isfinite(qopTruth) &&
          std::abs(qopTruth) > 0.0) {
        // Stage 16 P0 Trap #1: signed residual (r < -1 = flip, r > 0 = brem loss for BOTH q=+-1)
        b_res_qop_signed = static_cast<double>(b_q_true) * pTruth * trk.qop_fit - 1.0;
        b_res_qop_norm = (trk.qop_fit - qopTruth) / std::abs(qopTruth);
      } else {
        b_res_qop_signed = kNaN;
        b_res_qop_norm = kNaN;
      }

      if (trk.has_track && std::isfinite(trk.qop_fit) && std::isfinite(qopTruth) &&
          std::isfinite(trk.err_qop_fit) && trk.err_qop_fit > 0.0) {
        b_pull_qop_true = (trk.qop_fit - qopTruth) / trk.err_qop_fit;
      } else {
        b_pull_qop_true = kNaN;
      }

      tTracks->Fill();

      auto& st = armStageStats.at({am.name, static_cast<int>(stageVal)});
      ++st.n_rows;
      if (trk.has_track) {
        ++st.n_has_track;
        if (stageVal == 1) {
          if (trk.refit_ok) ++st.n_refit_ok;
          else ++st.n_refit_fallback;
        }
      }
      if (trk.is_good95) {
        ++st.n_good95;
      }
      if (isFullStationGood95(trk, evCache.primary_bc, am.is_4st_arm)) {
        ++st.n_full_station_good95;
        if (b_q_true != 0 && trk.q_reco != 0 && trk.q_reco != b_q_true) {
          ++st.n_misid;
        }
        if (std::isfinite(b_res_qop_signed)) {
          st.res_qop_signed_full_g95.push_back(b_res_qop_signed);
        }
      }
    };

    // =========================================================================
    // 2. Process Every Subchunk Across All Active Arms
    // =========================================================================
    for (const auto& sc : subchunks) {
      const auto truthMap = loadTruthGunJson(sc.truth_json, sc.pdg, sc.beam_p_GeV);

      Long64_t subNEvents = -1;
      std::vector<EventSiHitCache> eventCaches;

      for (size_t iArm = 0; iArm < armMetas.size(); ++iArm) {
        const ArmMeta& am = armMetas[iArm];
        const std::string ckfPath = resolveSummaryFile(sc.reco_dir, am.name, false);
        const std::string ckf1Path = resolveSummaryFile(sc.reco_dir, am.name, true);
        if (ckfPath.empty()) {
          throw std::runtime_error("Missing pre-refit CKF summary ROOT file for arm '" + am.name +
                                   "' in subchunk " + std::to_string(sc.subchunk_idx) +
                                   " (" + sc.reco_dir + ")");
        }
        if (ckf1Path.empty() && !cfg.allowMissingCkf1) {
          throw std::runtime_error("Missing post-refit CKF1 summary ROOT file for arm '" + am.name +
                                   "' in subchunk " + std::to_string(sc.subchunk_idx) +
                                   " (" + sc.reco_dir + ")");
        }

        SummaryReader rdrCkf;
        rdrCkf.open(ckfPath, iArm == 0);
        const Long64_t nEv = rdrCkf.nEntries;
        if (sc.expected_events > 0 && nEv != sc.expected_events) {
          throw std::runtime_error("Entry count mismatch in " + ckfPath + ": expected " +
                                   std::to_string(sc.expected_events) + ", got " +
                                   std::to_string(nEv));
        }
        if (iArm == 0) {
          subNEvents = nEv;
          eventCaches.resize(static_cast<size_t>(nEv));
        } else if (nEv != subNEvents) {
          throw std::runtime_error("Cross-arm entry count mismatch in subchunk " +
                                   std::to_string(sc.subchunk_idx) + " arm '" + am.name +
                                   "': got " + std::to_string(nEv) + " vs " +
                                   std::to_string(subNEvents));
        }

        SummaryReader rdrCkf1;
        const bool hasCkf1 = !ckf1Path.empty();
        if (hasCkf1) {
          rdrCkf1.open(ckf1Path, false);
        }

        Long64_t ckf1Cursor = 0;
        for (Long64_t i = 0; i < nEv; ++i) {
          rdrCkf.tree->GetEntry(i);
          const int32_t srcEntry = static_cast<int32_t>(i);
          const uint32_t evNr = rdrCkf.has_event_nr ? rdrCkf.event_nr : static_cast<uint32_t>(i);

          auto trIt = truthMap.find(srcEntry);
          if (trIt == truthMap.end()) {
            throw std::runtime_error("Missing source_entry " + std::to_string(srcEntry) +
                                     " in " + sc.truth_json);
          }
          const TruthGunEvent& truthEv = trIt->second;
          EventSiHitCache& evCache = eventCaches[static_cast<size_t>(i)];

          if (iArm == 0) {
            if (rdrCkf.has_event_nr && truthEv.event_nr > 0U && evNr != truthEv.event_nr) {
              throw std::runtime_error("truth_gun.json event_nr mismatch in subchunk " +
                                       std::to_string(sc.subchunk_idx) + " source_entry=" +
                                       std::to_string(srcEntry) + ": ckf=" + std::to_string(evNr) +
                                       " vs truth=" + std::to_string(truthEv.event_nr));
            }
            evCache.source_entry = srcEntry;
            evCache.event_nr = evNr;
            evCache.primary_bc = truthEv.barcode;

            if (rdrCkf.has_sihit_pid && rdrCkf.siHitParticleId &&
                (rdrCkf.has_sihit_station || rdrCkf.has_sihit_volume)) {
              const size_t nSi = rdrCkf.siHitParticleId->size();
              if (evCache.primary_bc == 0ULL && nSi > 0) {
                std::map<uint64_t, std::pair<int, int>> bcCounts;
                for (size_t h = 0; h < nSi; ++h) {
                  const uint64_t bc = canonicalBarcode((*rdrCkf.siHitParticleId)[h]);
                  if (bc == 0ULL || bc >= 200000ULL) continue;
                  auto& cnt = bcCounts[bc];
                  if (rdrCkf.has_sihit_fid && rdrCkf.siHitParticleIsFiducial &&
                      h < rdrCkf.siHitParticleIsFiducial->size() &&
                      (*rdrCkf.siHitParticleIsFiducial)[h] == 1) {
                    ++cnt.first;
                  }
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

              size_t nIft = 0, nS1 = 0, nS2 = 0, nS3 = 0;
              for (size_t h = 0; h < nSi; ++h) {
                const uint64_t bc = canonicalBarcode((*rdrCkf.siHitParticleId)[h]);
                if (evCache.primary_bc == 0ULL || bc != evCache.primary_bc) continue;
                int stIdx = -1;
                if (rdrCkf.has_sihit_station && rdrCkf.siHitStation &&
                    h < rdrCkf.siHitStation->size()) {
                  stIdx = static_cast<int>((*rdrCkf.siHitStation)[h]);
                } else if (rdrCkf.has_sihit_volume && rdrCkf.siHitVolume &&
                           h < rdrCkf.siHitVolume->size()) {
                  const unsigned int vol = (*rdrCkf.siHitVolume)[h];
                  if (vol == 2U) stIdx = 0;
                  else if (vol == 25U) stIdx = 1;
                  else if (vol == 27U) stIdx = 2;
                  else if (vol == 29U) stIdx = 3;
                }
                if (stIdx == 0) ++nIft;
                else if (stIdx == 1) ++nS1;
                else if (stIdx == 2) ++nS2;
                else if (stIdx == 3) ++nS3;
              }
              evCache.n_sihits_ift = clampU8(nIft);
              evCache.n_sihits_s1 = clampU8(nS1);
              evCache.n_sihits_s2 = clampU8(nS2);
              evCache.n_sihits_s3 = clampU8(nS3);
            }
          } else {
            if (rdrCkf.has_event_nr && evNr != evCache.event_nr) {
              throw std::runtime_error("Cross-arm event_nr mismatch in subchunk " +
                                       std::to_string(sc.subchunk_idx) + " arm '" + am.name +
                                       "' entry " + std::to_string(i) + ": got " +
                                       std::to_string(evNr) + " vs " +
                                       std::to_string(evCache.event_nr));
            }
          }

          const size_t nSel = rdrCkf.track_nr->size();
          if (rdrCkf.nMeasurements->size() != nSel || rdrCkf.hasFittedParams->size() != nSel ||
              rdrCkf.eQOP_fit->size() != nSel || rdrCkf.chi2Sum->size() != nSel ||
              rdrCkf.NDF->size() != nSel || rdrCkf.rMax_hit->size() != nSel) {
            throw std::runtime_error("Branch vector length mismatch in " + ckfPath + " at entry " +
                                     std::to_string(i));
          }

          std::vector<TrackRec> ckfCands;
          ckfCands.reserve(nSel);
          std::vector<TrackRec> ckf1Cands;
          ckf1Cands.reserve(nSel);

          for (size_t t = 0; t < nSel; ++t) {
            TrackRec ckfTrk = extractTrackRec(rdrCkf, t, am.frame_rot, false, nullptr);

            if (hasCkf1) {
              if (ckfTrk.n_meas < cfg.minRefitMeasurements) {
                TrackRec fb = ckfTrk;
                fb.refit_ok = false;
                ckf1Cands.push_back(std::move(fb));
              } else {
                if (ckf1Cursor >= rdrCkf1.nEntries) {
                  ++totalCursorDesyncs;
                  throw std::runtime_error(
                      "ckf1 cursor underflow in subchunk " + std::to_string(sc.subchunk_idx) +
                      " arm '" + am.name + "' at entry " + std::to_string(i) +
                      " (cursor=" + std::to_string(ckf1Cursor) +
                      ", nEntries=" + std::to_string(rdrCkf1.nEntries) + ")");
                }
                rdrCkf1.tree->GetEntry(ckf1Cursor);
                ++ckf1Cursor;
                ++totalCkf1EntriesChecked;

                if (rdrCkf.has_event_nr && rdrCkf1.has_event_nr && rdrCkf1.event_nr != evNr) {
                  ++totalCursorDesyncs;
                  throw std::runtime_error(
                      "ckf <-> ckf1 cursor DESYNC in subchunk " + std::to_string(sc.subchunk_idx) +
                      " arm '" + am.name + "' source_entry=" + std::to_string(i) +
                      ": ckf.event_nr=" + std::to_string(evNr) +
                      " != ckf1.event_nr=" + std::to_string(rdrCkf1.event_nr));
                }

                const size_t nRefit = rdrCkf1.track_nr->size();
                if (nRefit > 1) {
                  throw std::runtime_error(
                      "Unexpected ckf1 track_nr.size() > 1 (" + std::to_string(nRefit) +
                      ") in subchunk " + std::to_string(sc.subchunk_idx) + " arm '" + am.name + "'");
                }

                const bool refitSuccess =
                    (nRefit == 1 &&
                     rdrCkf1.nMeasurements->size() == 1 &&
                     rdrCkf1.chi2Sum->size() == 1 &&
                     rdrCkf1.NDF->size() == 1 &&
                     rdrCkf1.rMax_hit->size() == 1 &&
                     rdrCkf1.hasFittedParams->size() == 1 && (*rdrCkf1.hasFittedParams)[0] &&
                     rdrCkf1.eQOP_fit->size() == 1 && std::isfinite((*rdrCkf1.eQOP_fit)[0]) &&
                     std::abs((*rdrCkf1.eQOP_fit)[0]) > 0.0);

                if (refitSuccess) {
                  TrackRec ckf1Trk = extractTrackRec(rdrCkf1, 0, am.frame_rot, true, &ckfTrk);
                  ckf1Trk.track_nr = ckfTrk.track_nr;
                  ckf1Cands.push_back(std::move(ckf1Trk));
                } else {
                  TrackRec fb = ckfTrk;
                  fb.refit_ok = false;
                  ckf1Cands.push_back(std::move(fb));
                }
              }
            }
            ckfCands.push_back(std::move(ckfTrk));
          }

          TrackRec bestCkf;
          if (!ckfCands.empty()) {
            size_t bestIdx = 0;
            for (size_t t = 1; t < ckfCands.size(); ++t) {
              if (isBetterCandidate(ckfCands[t], ckfCands[bestIdx], evCache.primary_bc,
                                    am.is_4st_arm)) {
                bestIdx = t;
              }
            }
            bestCkf = ckfCands[bestIdx];
          }

          TrackRec bestCkf1;
          if (hasCkf1 && !ckf1Cands.empty()) {
            size_t bestIdx = 0;
            for (size_t t = 1; t < ckf1Cands.size(); ++t) {
              if (isBetterCandidate(ckf1Cands[t], ckf1Cands[bestIdx], evCache.primary_bc,
                                    am.is_4st_arm)) {
                bestIdx = t;
              }
            }
            bestCkf1 = ckf1Cands[bestIdx];
          }

          emitTrackRow(sc.subchunk_idx, srcEntry, sc.beam_p_GeV, evCache, truthEv, am, 0, bestCkf);
          if (hasCkf1) {
            emitTrackRow(sc.subchunk_idx, srcEntry, sc.beam_p_GeV, evCache, truthEv, am, 1, bestCkf1);
          }
        }

        if (hasCkf1 && ckf1Cursor != rdrCkf1.nEntries) {
          ++totalCursorDesyncs;
          throw std::runtime_error(
              "ckf1 trailing entry count mismatch in subchunk " + std::to_string(sc.subchunk_idx) +
              " arm '" + am.name + "': consumed " + std::to_string(ckf1Cursor) +
              " of " + std::to_string(rdrCkf1.nEntries));
        }
      }

      totalEvents += subNEvents;
    }

    if (cfg.expectedTotalEvents > 0 && totalEvents != cfg.expectedTotalEvents) {
      throw std::runtime_error("Total reduced event count mismatch: expected " +
                               std::to_string(cfg.expectedTotalEvents) + ", got " +
                               std::to_string(totalEvents));
    }

    // =========================================================================
    // 3. Write `stage16_schema_json` TNamed & Close Compact ROOT File
    // =========================================================================
    const Long64_t nTracksRows = tTracks->GetEntries();
    std::ostringstream metaJs;
    metaJs << "{"
           << "\"schema_version\":\"stage16_gun_v1\","
           << "\"shard_id\":\"" << jsonEscape(cfg.shardId) << "\","
           << "\"shard_hash\":\"" << shardHash << "\","
           << "\"scan_mode\":\"" << cfg.scanModeStr << "\","
           << "\"n_events\":" << totalEvents << ","
           << "\"n_subchunks\":" << subchunks.size() << ","
           << "\"calypso_git_sha\":\"" << jsonEscape(cfg.calypsoGitSha) << "\","
           << "\"master_git_sha\":\"" << jsonEscape(cfg.masterGitSha) << "\","
           << "\"subchunk_seeds\":[";
    for (size_t i = 0; i < subchunks.size(); ++i) {
      if (i > 0) metaJs << ",";
      metaJs << subchunks[i].seed;
    }
    metaJs << "],\"subchunk_runs\":[";
    for (size_t i = 0; i < subchunks.size(); ++i) {
      if (i > 0) metaJs << ",";
      metaJs << subchunks[i].run_number;
    }
    metaJs << "],\"subchunk_beam_p_GeV\":[";
    for (size_t i = 0; i < subchunks.size(); ++i) {
      if (i > 0) metaJs << ",";
      metaJs << jsonFloat(subchunks[i].beam_p_GeV);
    }
    metaJs << "],\"arm_id_map\":{";
    for (size_t i = 0; i < armMetas.size(); ++i) {
      if (i > 0) metaJs << ",";
      metaJs << "\"" << jsonEscape(armMetas[i].name) << "\":" << armMetas[i].arm_id;
    }
    metaJs << "}}";

    outFile->cd();
    TNamed metaObj("stage16_schema_json", metaJs.str().c_str());
    metaObj.Write("stage16_schema_json", TObject::kOverwrite);
    tTracks->Write("", TObject::kOverwrite);
    outFile->Close();

    // =========================================================================
    // 4. Atomically Write Sibling `summary.json`
    // =========================================================================
    std::ostringstream js;
    js << "{\n"
       << "  \"schema_version\": \"stage16_gun_v1\",\n"
       << "  \"status\": \"ok\",\n"
       << "  \"shard_id\": \"" << jsonEscape(cfg.shardId) << "\",\n"
       << "  \"shard_hash\": \"" << shardHash << "\",\n"
       << "  \"scan_mode\": \"" << cfg.scanModeStr << "\",\n"
       << "  \"scan_mode_int\": " << static_cast<int>(cfg.scanMode) << ",\n"
       << "  \"n_events\": " << totalEvents << ",\n"
       << "  \"n_subchunks\": " << subchunks.size() << ",\n"
       << "  \"tracks_s16_rows\": " << nTracksRows << ",\n"
       << "  \"calypso_git_sha\": \"" << jsonEscape(cfg.calypsoGitSha) << "\",\n"
       << "  \"master_git_sha\": \"" << jsonEscape(cfg.masterGitSha) << "\",\n"
       << "  \"output_root\": \"" << jsonEscape(cfg.outputRoot) << "\",\n"
       << "  \"subchunk_seeds\": [";
    for (size_t i = 0; i < subchunks.size(); ++i) {
      if (i > 0) js << ", ";
      js << subchunks[i].seed;
    }
    js << "],\n"
       << "  \"subchunk_runs\": [";
    for (size_t i = 0; i < subchunks.size(); ++i) {
      if (i > 0) js << ", ";
      js << subchunks[i].run_number;
    }
    js << "],\n"
       << "  \"subchunk_beam_p_GeV\": [";
    for (size_t i = 0; i < subchunks.size(); ++i) {
      if (i > 0) js << ", ";
      js << jsonFloat(subchunks[i].beam_p_GeV);
    }
    js << "],\n"
       << "  \"arm_id_map\": {";
    for (size_t i = 0; i < armMetas.size(); ++i) {
      if (i > 0) js << ", ";
      js << "\"" << jsonEscape(armMetas[i].name) << "\": " << armMetas[i].arm_id;
    }
    js << "},\n"
       << "  \"cursor_integrity\": {\n"
       << "    \"min_refit_measurements\": " << cfg.minRefitMeasurements << ",\n"
       << "    \"total_ckf1_entries_checked\": " << totalCkf1EntriesChecked << ",\n"
       << "    \"total_cursor_desyncs\": " << totalCursorDesyncs << "\n"
       << "  },\n"
       << "  \"cpu_efficiency_pct\": null,\n"
       << "  \"wall_s\": null,\n"
       << "  \"max_rss_mb\": null,\n"
       << "  \"cpu_user_s\": null,\n"
       << "  \"cpu_sys_s\": null,\n"
       << "  \"cpu_total_s\": null,\n"
       << "  \"per_arm_stage\": {\n";

    bool firstKey = true;
    for (const auto& kv : armStageStats) {
      const ArmStageStats& s = kv.second;
      const auto [med, iqr68] = computeMedianAndIqr68(s.res_qop_signed_full_g95);
      if (!firstKey) js << ",\n";
      firstKey = false;
      const std::string key = s.arm_name + "_stage" + std::to_string(s.stage);
      js << "    \"" << jsonEscape(key) << "\": {\n"
         << "      \"arm_name\": \"" << jsonEscape(s.arm_name) << "\",\n"
         << "      \"arm_id\": " << s.arm_id << ",\n"
         << "      \"stage\": " << s.stage << ",\n"
         << "      \"frame_rot\": " << (s.frame_rot ? "true" : "false") << ",\n"
         << "      \"is_backward\": " << (s.is_backward ? "true" : "false") << ",\n"
         << "      \"n_rows\": " << s.n_rows << ",\n"
         << "      \"n_has_track\": " << s.n_has_track << ",\n"
         << "      \"n_good95\": " << s.n_good95 << ",\n"
         << "      \"n_full_station_good95\": " << s.n_full_station_good95 << ",\n"
         << "      \"n_misid\": " << s.n_misid << ",\n"
         << "      \"iqr68\": " << jsonFloat(iqr68) << ",\n"
         << "      \"median_res_qop_signed\": " << jsonFloat(med) << ",\n"
         << "      \"refit_ok\": " << s.n_refit_ok << ",\n"
         << "      \"refit_fallback\": " << s.n_refit_fallback << "\n"
         << "    }";
    }
    js << "\n  }\n}\n";

    atomicWriteTextFile(cfg.outputJson, js.str());

    std::cout << "[stage16_gun_reduce] OK: shard=" << cfg.shardId
              << " subchunks=" << subchunks.size()
              << " events=" << totalEvents
              << " tracks_s16=" << nTracksRows
              << " ckf1_checked=" << totalCkf1EntriesChecked
              << " desyncs=" << totalCursorDesyncs << "\n";
    return 0;
  } catch (const std::exception& ex) {
    std::cerr << "[stage16_gun_reduce] ERROR: " << ex.what() << "\n";
    return 1;
  }
}
