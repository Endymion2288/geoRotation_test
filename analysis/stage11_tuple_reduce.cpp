// Stage 11 Shared Compact-Tuple C++17 Worker Reducer.
//
// Produces one Zstd-compressed compact ROOT file (< 1.5 MB/shard) containing all 4
// Blueprint §1.1 TTrees (`truth_particles`, `seeds_compact`, `tracks_compact`,
// `wafer18_states`) plus one compact JSON containing exact Wave 4 parity counts and
// exact `test_pResolution` (commit 33ca2281) 9-layer Predicted/Filtered/Smoothed TH1s.
//
// HARD GUARDRAILS:
//   - MANDATORY RootSeedWriteTool BUG GUARD: NEVER enables or reads `t_p` or `t_pT`
//     from `seeds.root`! Derives seed truth p strictly via `1.0 / fabs(t_QoverP)`.
//   - Collision-proof EventKey = (dataset_id, file_id, source_entry); never deduplicates
//     by `event_nr`.
//   - All truth & track slopes/coordinates transformed explicitly to Physical FASER
//     frame F: (x_F, y_F, z_F) = (-z_A, y_A, x_A) when geometry_rotation=1.
//   - `t_qop_GeVinv` in `wafer18_states` explicitly converted from `t_eQOP` (1/MeV) to 1/GeV.

#include <Compression.h>
#include <TFile.h>
#include <TNamed.h>
#include <TTree.h>

#ifdef _OPENMP
#include <omp.h>
#endif

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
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
#include <tuple>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace {

constexpr double kMeV2GeV = 1.0e-3;
constexpr double kSigmaY_mm = 0.016;
constexpr double kSigmaX_mm = 0.8;
constexpr double kStation1Z_mm = 47.4;
constexpr double kStation2Z_mm = 1237.4;
constexpr double kStation3EndZ_mm = 2465.0;

inline uint64_t canonicalBarcode(uint64_t raw_bc) {
  // Guard against RootTrajectorySummaryWriterTool writing -9 into uint64_t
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

// Inverse of FaserActs::toActiveFrame: A = (z_F, y_F, -x_F) -> F = (-z_A, y_A, x_A)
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
    tx_f = std::numeric_limits<double>::quiet_NaN();
    ty_f = std::numeric_limits<double>::quiet_NaN();
    return;
  }
  const double st = std::sin(theta);
  const double dx = st * std::cos(phi);
  const double dy = st * std::sin(phi);
  const double dz = std::cos(theta);
  double fx = 0.0, fy = 0.0, fz = 0.0;
  activeToFaserVec(dx, dy, dz, rotated, fx, fy, fz);
  if (std::abs(fz) > 1.0e-12) {
    tx_f = fx / fz;
    ty_f = fy / fz;
  } else {
    tx_f = std::numeric_limits<double>::quiet_NaN();
    ty_f = std::numeric_limits<double>::quiet_NaN();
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

inline uint64_t makeHitKey(int vol, int lay, unsigned int sens, double locx) {
  const int64_t qx = std::llround(locx * 1000.0);
  uint64_t h = 14695981039346656037ULL;
  auto mix = [&](uint64_t v) {
    h ^= v;
    h *= 1099511628211ULL;
  };
  mix(static_cast<uint64_t>(vol + 1000));
  mix(static_cast<uint64_t>(lay + 1000));
  mix(static_cast<uint64_t>(sens));
  mix(static_cast<uint64_t>(qx));
  return h;
}

inline uint64_t makeSeedClusterKey(int st, int lay, int phi_mod, int eta_mod, int side, double locx) {
  const int64_t qx = std::llround(locx * 1000.0);
  uint64_t h = 14695981039346656037ULL;
  auto mix = [&](uint64_t v) {
    h ^= v;
    h *= 1099511628211ULL;
  };
  mix(static_cast<uint64_t>(st + 100));
  mix(static_cast<uint64_t>(lay + 100));
  mix(static_cast<uint64_t>(phi_mod + 100));
  mix(static_cast<uint64_t>(eta_mod + 100));
  mix(static_cast<uint64_t>(side + 100));
  mix(static_cast<uint64_t>(qx));
  return h;
}

inline uint64_t hashSortedKeys(const std::vector<uint64_t>& keys) {
  if (keys.empty()) return 0ULL;
  uint64_t h = 14695981039346656037ULL;
  for (uint64_t k : keys) {
    h ^= k;
    h *= 1099511628211ULL;
  }
  return h;
}

// Exact copy of Calypso CircleFit::circleFit (Chernov-Taubin algebraic fit in (z_F, y_F))
struct TaubinCircle {
  double cx = std::numeric_limits<double>::quiet_NaN();
  double cy = std::numeric_limits<double>::quiet_NaN();
  double r = std::numeric_limits<double>::quiet_NaN();
  double chi2 = std::numeric_limits<double>::quiet_NaN();
};

TaubinCircle fitSeedCircleAndChi2(const std::vector<double>& fx,
                                  const std::vector<double>& fy,
                                  const std::vector<double>& fz) {
  TaubinCircle out;
  const size_t n = fz.size();
  if (n < 3) return out;

  double meanZ = 0.0, meanY = 0.0, meanX = 0.0;
  for (size_t i = 0; i < n; ++i) {
    meanZ += fz[i];
    meanY += fy[i];
    meanX += fx[i];
  }
  meanZ /= static_cast<double>(n);
  meanY /= static_cast<double>(n);
  meanX /= static_cast<double>(n);

  double Mxx = 0.0, Myy = 0.0, Mxy = 0.0, Mxz = 0.0, Myz = 0.0, Mzz = 0.0;
  for (size_t i = 0; i < n; ++i) {
    const double Xi = fz[i] - meanZ;
    const double Yi = fy[i] - meanY;
    const double Zi = Xi * Xi + Yi * Yi;
    Mxy += Xi * Yi;
    Mxx += Xi * Xi;
    Myy += Yi * Yi;
    Mxz += Xi * Zi;
    Myz += Yi * Zi;
    Mzz += Zi * Zi;
  }
  const double invN = 1.0 / static_cast<double>(n);
  Mxx *= invN;
  Myy *= invN;
  Mxy *= invN;
  Mxz *= invN;
  Myz *= invN;
  Mzz *= invN;

  const double Mz = Mxx + Myy;
  const double Cov_xy = Mxx * Myy - Mxy * Mxy;
  const double Var_z = Mzz - Mz * Mz;
  const double A3 = 4.0 * Mz;
  const double A2 = -3.0 * Mz * Mz - Mzz;
  const double A1 = Var_z * Mz + 4.0 * Cov_xy * Mz - Mxz * Mxz - Myz * Myz;
  const double A0 = Mxz * (Mxz * Myy - Myz * Mxy) + Myz * (Myz * Mxx - Mxz * Mxy) - Var_z * Cov_xy;
  const double A22 = A2 + A2;
  const double A33 = A3 + A3 + A3;

  double x = 0.0;
  double y = A0;
  for (int iter = 0; iter < 999; ++iter) {
    const double Dy = A1 + x * (A22 + A33 * x);
    const double xnew = x - y / Dy;
    if ((xnew == x) || (!std::isfinite(xnew))) break;
    const double ynew = A0 + xnew * (A1 + xnew * (A2 + xnew * A3));
    if (std::abs(ynew) >= std::abs(y)) break;
    x = xnew;
    y = ynew;
  }

  const double DET = x * x - x * Mz + Cov_xy;
  if (!std::isfinite(DET) || std::abs(DET) <= 0.0) return out;
  const double Xcenter = (Mxz * (Myy - x) - Myz * Mxy) / DET / 2.0;
  const double Ycenter = (Myz * (Mxx - x) - Mxz * Mxy) / DET / 2.0;

  out.cx = Xcenter + meanZ;
  out.cy = Ycenter + meanY;
  out.r = std::sqrt(Xcenter * Xcenter + Ycenter * Ycenter + Mz);

  // Exact 2D PCA LinearFit in (z_F, x_F) matching LinearFit.h
  double s00 = 0.0, s01 = 0.0, s11 = 0.0;
  for (size_t i = 0; i < n; ++i) {
    const double dz = fz[i] - meanZ;
    const double dx = fx[i] - meanX;
    s00 += dz * dz;
    s01 += dz * dx;
    s11 += dx * dx;
  }
  const double diff = s00 - s11;
  const double disc = std::sqrt(diff * diff + 4.0 * s01 * s01);
  const double lam1 = 0.5 * (s00 + s11 + disc);
  double ax0 = 1.0, ax1 = 0.0;
  if (s00 >= s11) {
    ax0 = lam1 - s11;
    ax1 = s01;
  } else {
    ax0 = s01;
    ax1 = lam1 - s00;
  }
  const double c1 = (std::abs(ax0) > 1.0e-18) ? (ax1 / ax0) : 0.0;
  const double c0 = meanX - meanZ * c1;

  double chi2 = 0.0;
  for (size_t i = 0; i < n; ++i) {
    const double dz = fz[i] - out.cx;
    const double arg = out.r * out.r - dz * dz;
    const double ypred = (arg >= 0.0)
                             ? (out.cy < 0.0 ? (out.cy + std::sqrt(arg)) : (out.cy - std::sqrt(arg)))
                             : std::numeric_limits<double>::quiet_NaN();
    const double dy = fy[i] - ypred;
    const double dx = fx[i] - (c0 + fz[i] * c1);
    chi2 += (dy * dy) / (kSigmaY_mm * kSigmaY_mm) + (dx * dx) / (kSigmaX_mm * kSigmaX_mm);
  }
  out.chi2 = chi2;
  return out;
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

struct Hist1D {
  double xmin = -1.2;
  double xmax = 1.2;
  int nbins = 100;
  std::vector<Long64_t> counts;
  std::vector<double> sumw;
  std::vector<double> sumw2;
  Long64_t raw_entries = 0;
  Long64_t finite_entries = 0;
  Long64_t underflow = 0;
  Long64_t overflow = 0;
  Long64_t invalid = 0;

  Hist1D(double lo = -1.2, double hi = 1.2, int n = 100)
      : xmin(lo), xmax(hi), nbins(n), counts(n, 0), sumw(n, 0.0), sumw2(n, 0.0) {}

  void fill(double x, double w = 1.0) {
    ++raw_entries;
    if (!std::isfinite(x)) {
      ++invalid;
      return;
    }
    ++finite_entries;
    if (x < xmin) {
      ++underflow;
    } else if (x >= xmax) {
      ++overflow;
    } else {
      int idx = static_cast<int>((x - xmin) / (xmax - xmin) * nbins);
      if (idx < 0) idx = 0;
      if (idx >= nbins) idx = nbins - 1;
      ++counts[idx];
      sumw[idx] += w;
      sumw2[idx] += w * w;
    }
  }
};

void writeHistJson(std::ostream& os, const Hist1D& h) {
  os << "{\"xmin\": " << jsonFloat(h.xmin)
     << ", \"xmax\": " << jsonFloat(h.xmax)
     << ", \"nbins\": " << h.nbins
     << ", \"raw_entries\": " << h.raw_entries
     << ", \"finite_entries\": " << h.finite_entries
     << ", \"underflow\": " << h.underflow
     << ", \"overflow\": " << h.overflow
     << ", \"invalid\": " << h.invalid
     << ", \"counts\": [";
  for (int i = 0; i < h.nbins; ++i) {
    if (i > 0) os << ",";
    os << h.counts[i];
  }
  os << "], \"sumw\": [";
  for (int i = 0; i < h.nbins; ++i) {
    if (i > 0) os << ",";
    os << jsonFloat(h.sumw[i]);
  }
  os << "], \"sumw2\": [";
  for (int i = 0; i < h.nbins; ++i) {
    if (i > 0) os << ",";
    os << jsonFloat(h.sumw2[i]);
  }
  os << "]}";
}

struct DiscVertexRec {
  int raw_bc = 0;
  int pdg = 0;
  double vx = 0.0, vy = 0.0, vz = 0.0;
  double p = 0.0, px = 0.0, py = 0.0, pz = 0.0;
};

struct DiscSummary {
  bool has_prod = false;
  int pdg = 0;
  double p_prod = std::numeric_limits<double>::quiet_NaN();
  double px_prod = std::numeric_limits<double>::quiet_NaN();
  double py_prod = std::numeric_limits<double>::quiet_NaN();
  double pz_prod = std::numeric_limits<double>::quiet_NaN();
  double vx = std::numeric_limits<double>::quiet_NaN();
  double vy = std::numeric_limits<double>::quiet_NaN();
  double vz = std::numeric_limits<double>::quiet_NaN();
  double p_disc_st1 = std::numeric_limits<double>::quiet_NaN();
  double z_disc_st1 = std::numeric_limits<double>::quiet_NaN();
  double p_disc_s2 = std::numeric_limits<double>::quiet_NaN();
  double z_disc_s2 = std::numeric_limits<double>::quiet_NaN();
  double p_disc_min = std::numeric_limits<double>::quiet_NaN();
};

// Load optional truth_disc.tsv dumped by Stage11TruthDiscObserver in the same Athena pass
std::map<std::pair<int64_t, uint64_t>, DiscSummary> loadTruthDiscTsv(const std::string& path) {
  std::map<std::pair<int64_t, uint64_t>, std::vector<DiscVertexRec>> raw_map;
  if (path.empty()) return {};
  std::ifstream ifs(path);
  if (!ifs.is_open()) return {};
  std::string line;
  std::getline(ifs, line);  // header
  while (std::getline(ifs, line)) {
    if (line.empty()) continue;
    std::istringstream iss(line);
    int64_t entry = 0;
    int raw_bc = 0, can_bc = 0, pdg = 0;
    DiscVertexRec r;
    if (!(iss >> entry >> raw_bc >> can_bc >> pdg >> r.vx >> r.vy >> r.vz >> r.p >> r.px >> r.py >> r.pz)) {
      continue;
    }
    r.raw_bc = raw_bc;
    r.pdg = pdg;
    raw_map[{entry, static_cast<uint64_t>(can_bc)}].push_back(r);
  }

  std::map<std::pair<int64_t, uint64_t>, DiscSummary> out;
  for (auto& kv : raw_map) {
    auto& vec = kv.second;
    std::sort(vec.begin(), vec.end(), [](const DiscVertexRec& a, const DiscVertexRec& b) {
      if (a.vz != b.vz) return a.vz < b.vz;
      return a.raw_bc < b.raw_bc;
    });
    DiscSummary ds;
    // Primary production record: smallest raw_bc (raw_bc == can_bc) or earliest vz
    const DiscVertexRec* prod = &vec.front();
    for (const auto& r : vec) {
      if (static_cast<uint64_t>(r.raw_bc) == kv.first.second) {
        prod = &r;
        break;
      }
    }
    ds.has_prod = true;
    ds.pdg = prod->pdg;
    ds.p_prod = prod->p;
    ds.px_prod = prod->px;
    ds.py_prod = prod->py;
    ds.pz_prod = prod->pz;
    ds.vx = prod->vx;
    ds.vy = prod->vy;
    ds.vz = prod->vz;

    ds.p_disc_st1 = prod->p;
    ds.z_disc_st1 = prod->vz;
    ds.p_disc_s2 = prod->p;
    ds.z_disc_s2 = prod->vz;
    ds.p_disc_min = prod->p;

    for (const auto& r : vec) {
      if (r.vz <= kStation1Z_mm) {
        ds.p_disc_st1 = r.p;
        ds.z_disc_st1 = r.vz;
      }
      if (r.vz <= kStation2Z_mm) {
        ds.p_disc_s2 = r.p;
        ds.z_disc_s2 = r.vz;
      }
      if (r.vz <= kStation3EndZ_mm && std::isfinite(r.p) && r.p < ds.p_disc_min) {
        ds.p_disc_min = r.p;
      }
    }
    out[kv.first] = ds;
  }
  return out;
}

struct RawTrackHitMeta {
  uint32_t track_nr = 0;
  uint32_t seed_nr = 0;
  bool is_good95 = false;
  float purity = 0.0f;
  uint64_t maj_bc = 0;
  // map measurementIndex -> (canonical_hit_bc, num_particles)
  std::unordered_map<int, std::pair<uint64_t, uint16_t>> idx_to_truth;
};

struct RawEventMeta {
  int32_t source_entry = 0;
  uint32_t event_nr = 0;
  size_t n_raw_tracks = 0;  // exact tracks.size() matching states.root rows for this event
  std::vector<RawTrackHitMeta> raw_tracks;
  std::map<uint64_t, float> fid_rmax_truth;  // canonical_bc -> max r across S1-S3 SiHits
  std::map<uint64_t, double> fid_truth_p;    // canonical_bc -> p_GeV
  int64_t lead_truth_p_centi_mev = 0;
};

struct ArmCountsSummary {
  std::string arm_id;
  int arm_int = -1;
  Long64_t n_events = 0;
  Long64_t n_length_mismatch_events = 0;
  Long64_t n_fid_total = 0;
  Long64_t n_fid_reco = 0;
  Long64_t n_fid_reco_p05 = 0;
  Long64_t n_fid_reco_p09 = 0;
  Long64_t n_tracks_all = 0;
  Long64_t n_tracks_good95 = 0;
  Long64_t n_tracks_good95_primary = 0;
  Long64_t n_tracks_good95_duplicate = 0;
  Long64_t n_tracks_good95_fake = 0;
  Long64_t n_half_tail = 0;
  Long64_t n_tail_08 = 0;
  Long64_t charge_denom = 0;
  Long64_t charge_misid = 0;
  Long64_t charge_pos_denom = 0;
  Long64_t charge_pos_misid = 0;
  Long64_t charge_neg_denom = 0;
  Long64_t charge_neg_misid = 0;
  Long64_t n_events_fid2 = 0;
  Long64_t n_events_good2 = 0;
  Long64_t n_events_c2r_os = 0;
  Long64_t n_seeds_total = 0;
  Long64_t n_tracks_states_total = 0;
  Long64_t n_tracks_pass_macro_cut = 0;
  Long64_t n_tracks_wafer18_written = 0;
  std::string shard_fingerprint_hash;
  // [comp: 0=prt, 1=flt, 2=smt][station: 0..2][layer: 0..2]
  std::array<std::array<std::array<Hist1D, 3>, 3>, 3> pRes_hists;

  ArmCountsSummary() {
    for (int c = 0; c < 3; ++c)
      for (int s = 0; s < 3; ++s)
        for (int l = 0; l < 3; ++l)
          pRes_hists[c][s][l] = Hist1D(-1.2, 1.2, 100);
  }
};

struct Config {
  std::string recoDir;
  std::string outputRoot;
  std::string outputJson;
  std::string datasetId;
  int32_t datasetInt = 0;
  std::string fileId;
  int32_t fileIdx = 0;
  std::string splitLabel;
  std::string armGroup;
  std::vector<std::string> armIds;
  std::vector<int> armInts;
  int32_t skipEvents = 0;
  int32_t expectedEvents = -1;
  bool geometryRotation = false;
  bool writeWafer18 = true;
  std::set<std::string> wafer18Arms;  // empty => all arms when writeWafer18=true
  std::string calypsoGitSha = "unknown";
  std::string truthDiscTsv;
};

std::vector<std::string> splitCsv(const std::string& s) {
  std::vector<std::string> out;
  std::stringstream ss(s);
  std::string tok;
  while (std::getline(ss, tok, ',')) {
    if (!tok.empty()) out.push_back(tok);
  }
  return out;
}

Config parseArgs(int argc, char** argv) {
  Config cfg;
  for (int i = 1; i < argc; ++i) {
    std::string arg = argv[i];
    auto next = [&]() -> std::string {
      if (i + 1 >= argc) throw std::runtime_error("Missing value for " + arg);
      return argv[++i];
    };
    if (arg == "--reco-dir") cfg.recoDir = next();
    else if (arg == "--output-root") cfg.outputRoot = next();
    else if (arg == "--output-json") cfg.outputJson = next();
    else if (arg == "--dataset-id") cfg.datasetId = next();
    else if (arg == "--dataset-int") cfg.datasetInt = std::stoi(next());
    else if (arg == "--file-id") cfg.fileId = next();
    else if (arg == "--file-idx") cfg.fileIdx = std::stoi(next());
    else if (arg == "--split") cfg.splitLabel = next();
    else if (arg == "--arm-group") cfg.armGroup = next();
    else if (arg == "--arm-ids") cfg.armIds = splitCsv(next());
    else if (arg == "--arm-ints") {
      for (const auto& t : splitCsv(next())) cfg.armInts.push_back(std::stoi(t));
    } else if (arg == "--skip-events") cfg.skipEvents = std::stoi(next());
    else if (arg == "--expected-events") cfg.expectedEvents = std::stoi(next());
    else if (arg == "--geometry-rotation") cfg.geometryRotation = (std::stoi(next()) != 0);
    else if (arg == "--write-wafer18") cfg.writeWafer18 = (std::stoi(next()) != 0);
    else if (arg == "--wafer18-arms") {
      for (const auto& a : splitCsv(next())) cfg.wafer18Arms.insert(a);
    } else if (arg == "--calypso-git-sha") cfg.calypsoGitSha = next();
    else if (arg == "--truth-disc-tsv") cfg.truthDiscTsv = next();
    else throw std::runtime_error("Unknown argument: " + arg);
  }
  if (cfg.recoDir.empty() || cfg.outputRoot.empty() || cfg.outputJson.empty()) {
    throw std::runtime_error("Required: --reco-dir, --output-root, --output-json");
  }
  if (cfg.armIds.empty() || cfg.armIds.size() != cfg.armInts.size()) {
    throw std::runtime_error("--arm-ids and --arm-ints must be non-empty and equal length");
  }
  return cfg;
}

}  // namespace

int main(int argc, char** argv) {
  try {
    const Config cfg = parseArgs(argc, argv);
    const auto truthDiscMap = loadTruthDiscTsv(cfg.truthDiscTsv);

    // Open compact Zstd-compressed output ROOT file (level 9 for optimal EOS footprint)
    std::unique_ptr<TFile> outFile(TFile::Open(
        cfg.outputRoot.c_str(),
        "RECREATE",
        "Stage 11 Shared Compact Tuples",
        ROOT::CompressionSettings(ROOT::RCompressionSetting::EAlgorithm::kZSTD, 9)));
    if (!outFile || outFile->IsZombie()) {
      throw std::runtime_error("Failed to create output ROOT: " + cfg.outputRoot);
    }
    outFile->cd();

    // =========================================================================
    // 1. truth_particles TTree (written ONCE per shard, physical FASER frame F)
    // =========================================================================
    TTree* tTruth = new TTree("truth_particles", "Stage 11 fiducial truth particles (FASER frame F, GeV, mm)");
    Int_t tp_dataset_id = cfg.datasetInt;
    Int_t tp_file_id = cfg.fileIdx;
    Int_t tp_source_entry = 0;
    UInt_t tp_event_nr = 0;
    ULong64_t tp_barcode = 0;
    Int_t tp_pdg = 0;
    Char_t tp_charge = 0;
    UChar_t tp_is_fiducial = 1;
    Float_t tp_p_prod = 0, tp_px_prod = 0, tp_py_prod = 0, tp_pz_prod = 0;
    Float_t tp_vtx_x_F = 0, tp_vtx_y_F = 0, tp_vtx_z_F = 0;
    Float_t tp_p_disc_st1 = 0, tp_z_disc_st1 = 0, tp_p_disc_s2 = 0, tp_z_disc_s2 = 0, tp_p_disc_min = 0;
    Float_t tp_st1_x_F = 0, tp_st1_y_F = 0, tp_st1_z_F = 0, tp_st1_tx_F = 0, tp_st1_ty_F = 0;
    Float_t tp_st2_x_F = 0, tp_st2_y_F = 0, tp_st3_x_F = 0, tp_st3_y_F = 0;
    Float_t tp_r_max_truth = 0, tp_dR_s1_pair = 0, tp_dy_s1_pair = 0;

    tTruth->Branch("dataset_id", &tp_dataset_id, "dataset_id/I");
    tTruth->Branch("file_id", &tp_file_id, "file_id/I");
    tTruth->Branch("source_entry", &tp_source_entry, "source_entry/I");
    tTruth->Branch("event_nr", &tp_event_nr, "event_nr/i");
    tTruth->Branch("barcode", &tp_barcode, "barcode/l");
    tTruth->Branch("pdg", &tp_pdg, "pdg/I");
    tTruth->Branch("charge", &tp_charge, "charge/B");
    tTruth->Branch("is_fiducial", &tp_is_fiducial, "is_fiducial/b");
    tTruth->Branch("p_prod", &tp_p_prod, "p_prod/F");
    tTruth->Branch("px_prod", &tp_px_prod, "px_prod/F");
    tTruth->Branch("py_prod", &tp_py_prod, "py_prod/F");
    tTruth->Branch("pz_prod", &tp_pz_prod, "pz_prod/F");
    tTruth->Branch("vtx_x_F", &tp_vtx_x_F, "vtx_x_F/F");
    tTruth->Branch("vtx_y_F", &tp_vtx_y_F, "vtx_y_F/F");
    tTruth->Branch("vtx_z_F", &tp_vtx_z_F, "vtx_z_F/F");
    tTruth->Branch("p_disc_st1", &tp_p_disc_st1, "p_disc_st1/F");
    tTruth->Branch("z_disc_st1", &tp_z_disc_st1, "z_disc_st1/F");
    tTruth->Branch("p_disc_s2", &tp_p_disc_s2, "p_disc_s2/F");
    tTruth->Branch("z_disc_s2", &tp_z_disc_s2, "z_disc_s2/F");
    tTruth->Branch("p_disc_min", &tp_p_disc_min, "p_disc_min/F");
    tTruth->Branch("st1_x_F", &tp_st1_x_F, "st1_x_F/F");
    tTruth->Branch("st1_y_F", &tp_st1_y_F, "st1_y_F/F");
    tTruth->Branch("st1_z_F", &tp_st1_z_F, "st1_z_F/F");
    tTruth->Branch("st1_tx_F", &tp_st1_tx_F, "st1_tx_F/F");
    tTruth->Branch("st1_ty_F", &tp_st1_ty_F, "st1_ty_F/F");
    tTruth->Branch("st2_x_F", &tp_st2_x_F, "st2_x_F/F");
    tTruth->Branch("st2_y_F", &tp_st2_y_F, "st2_y_F/F");
    tTruth->Branch("st3_x_F", &tp_st3_x_F, "st3_x_F/F");
    tTruth->Branch("st3_y_F", &tp_st3_y_F, "st3_y_F/F");
    tTruth->Branch("r_max_truth", &tp_r_max_truth, "r_max_truth/F");
    tTruth->Branch("dR_s1_pair", &tp_dR_s1_pair, "dR_s1_pair/F");
    tTruth->Branch("dy_s1_pair", &tp_dy_s1_pair, "dy_s1_pair/F");

    // =========================================================================
    // 2. seeds_compact TTree (strictly skipping buggy t_p / t_pT in seeds.root!)
    // =========================================================================
    TTree* tSeeds = new TTree("seeds_compact", "Stage 11 compact seeds (t_p/t_pT guard enforced)");
    Int_t sc_dataset_id = cfg.datasetInt;
    Int_t sc_file_id = cfg.fileIdx;
    Int_t sc_source_entry = 0;
    UInt_t sc_event_nr = 0;
    Short_t sc_arm_id = 0;
    Int_t sc_seed_idx = 0;
    UChar_t sc_n_stations = 0;
    UShort_t sc_n_clusters = 0, sc_n_meas = 0;
    Double_t sc_r_taubin_mm = 0, sc_cx_mm = 0, sc_cy_mm = 0, sc_chi2 = 0, sc_origin_z_F = 0;
    Char_t sc_q_seed = 0, sc_t_charge_extrap = 0;
    Float_t sc_p_seed = 0, sc_qop_seed = 0;
    Float_t sc_loc0_mm = 0, sc_loc1_mm = 0, sc_phi_act = 0, sc_theta_act = 0, sc_tx_F = 0, sc_ty_F = 0;
    ULong64_t sc_maj_bc = 0;
    UShort_t sc_n_maj_hits = 0, sc_max_shared_prev = 0;
    Float_t sc_purity = 0;
    UChar_t sc_is_pure_3st = 0;
    Float_t sc_t_qop_extrap = 0, sc_t_p_extrap = 0, sc_t_loc0 = 0, sc_t_loc1 = 0, sc_t_tx_F = 0, sc_t_ty_F = 0;

    tSeeds->Branch("dataset_id", &sc_dataset_id, "dataset_id/I");
    tSeeds->Branch("file_id", &sc_file_id, "file_id/I");
    tSeeds->Branch("source_entry", &sc_source_entry, "source_entry/I");
    tSeeds->Branch("event_nr", &sc_event_nr, "event_nr/i");
    tSeeds->Branch("arm_id", &sc_arm_id, "arm_id/S");
    tSeeds->Branch("seed_idx", &sc_seed_idx, "seed_idx/I");
    tSeeds->Branch("n_stations", &sc_n_stations, "n_stations/b");
    tSeeds->Branch("n_clusters", &sc_n_clusters, "n_clusters/s");
    tSeeds->Branch("n_meas", &sc_n_meas, "n_meas/s");
    tSeeds->Branch("r_taubin_mm", &sc_r_taubin_mm, "r_taubin_mm/D");
    tSeeds->Branch("cx_mm", &sc_cx_mm, "cx_mm/D");
    tSeeds->Branch("cy_mm", &sc_cy_mm, "cy_mm/D");
    tSeeds->Branch("chi2", &sc_chi2, "chi2/D");
    tSeeds->Branch("q_seed", &sc_q_seed, "q_seed/B");
    tSeeds->Branch("p_seed", &sc_p_seed, "p_seed/F");
    tSeeds->Branch("qop_seed", &sc_qop_seed, "qop_seed/F");
    tSeeds->Branch("loc0_mm", &sc_loc0_mm, "loc0_mm/F");
    tSeeds->Branch("loc1_mm", &sc_loc1_mm, "loc1_mm/F");
    tSeeds->Branch("phi_act", &sc_phi_act, "phi_act/F");
    tSeeds->Branch("theta_act", &sc_theta_act, "theta_act/F");
    tSeeds->Branch("tx_F", &sc_tx_F, "tx_F/F");
    tSeeds->Branch("ty_F", &sc_ty_F, "ty_F/F");
    tSeeds->Branch("origin_z_F", &sc_origin_z_F, "origin_z_F/D");
    tSeeds->Branch("maj_bc", &sc_maj_bc, "maj_bc/l");
    tSeeds->Branch("n_maj_hits", &sc_n_maj_hits, "n_maj_hits/s");
    tSeeds->Branch("purity", &sc_purity, "purity/F");
    tSeeds->Branch("is_pure_3st", &sc_is_pure_3st, "is_pure_3st/b");
    tSeeds->Branch("t_qop_extrap", &sc_t_qop_extrap, "t_qop_extrap/F");
    tSeeds->Branch("t_p_extrap", &sc_t_p_extrap, "t_p_extrap/F");
    tSeeds->Branch("t_charge_extrap", &sc_t_charge_extrap, "t_charge_extrap/B");
    tSeeds->Branch("t_loc0", &sc_t_loc0, "t_loc0/F");
    tSeeds->Branch("t_loc1", &sc_t_loc1, "t_loc1/F");
    tSeeds->Branch("t_tx_F", &sc_t_tx_F, "t_tx_F/F");
    tSeeds->Branch("t_ty_F", &sc_t_ty_F, "t_ty_F/F");
    tSeeds->Branch("max_shared_prev_clusters", &sc_max_shared_prev, "max_shared_prev_clusters/s");

    // =========================================================================
    // 3. tracks_compact TTree
    // =========================================================================
    TTree* tTracks = new TTree("tracks_compact", "Stage 11 compact tracks (FASER frame F, GeV, mm)");
    Int_t tk_dataset_id = cfg.datasetInt;
    Int_t tk_file_id = cfg.fileIdx;
    Int_t tk_source_entry = 0;
    UInt_t tk_event_nr = 0;
    Short_t tk_arm_id = 0;
    UInt_t tk_track_nr = 0, tk_seed_nr = 0;
    UChar_t tk_has_fit = 0, tk_is_good95 = 0;
    UShort_t tk_n_meas = 0, tk_n_outliers = 0, tk_n_holes = 0, tk_ndf = 0;
    Float_t tk_chi2_ndof = 0, tk_rmax_hit = 0;
    Char_t tk_q_reco = 0, tk_t_charge_extrap = 0;
    Float_t tk_qop_fit = 0, tk_err_qop_fit = 0, tk_pull_qop_fit = 0, tk_p_reco = 0;
    Float_t tk_loc0_fit = 0, tk_loc1_fit = 0, tk_tx_F_fit = 0, tk_ty_F_fit = 0, tk_ref_z_F = 0;
    ULong64_t tk_maj_bc = 0, tk_hit_hash64 = 0;
    UShort_t tk_n_maj_hits = 0;
    Float_t tk_purity = 0, tk_t_p_extrap = 0;
    UShort_t tk_n_wrong_all = 0, tk_n_wrong_s1 = 0, tk_n_wrong_s2 = 0, tk_n_wrong_s3 = 0;

    tTracks->Branch("dataset_id", &tk_dataset_id, "dataset_id/I");
    tTracks->Branch("file_id", &tk_file_id, "file_id/I");
    tTracks->Branch("source_entry", &tk_source_entry, "source_entry/I");
    tTracks->Branch("event_nr", &tk_event_nr, "event_nr/i");
    tTracks->Branch("arm_id", &tk_arm_id, "arm_id/S");
    tTracks->Branch("track_nr", &tk_track_nr, "track_nr/i");
    tTracks->Branch("seed_nr", &tk_seed_nr, "seed_nr/i");
    tTracks->Branch("has_fit", &tk_has_fit, "has_fit/b");
    tTracks->Branch("is_good95", &tk_is_good95, "is_good95/b");
    tTracks->Branch("n_meas", &tk_n_meas, "n_meas/s");
    tTracks->Branch("n_outliers", &tk_n_outliers, "n_outliers/s");
    tTracks->Branch("n_holes", &tk_n_holes, "n_holes/s");
    tTracks->Branch("ndf", &tk_ndf, "ndf/s");
    tTracks->Branch("chi2_ndof", &tk_chi2_ndof, "chi2_ndof/F");
    tTracks->Branch("rmax_hit", &tk_rmax_hit, "rmax_hit/F");
    tTracks->Branch("q_reco", &tk_q_reco, "q_reco/B");
    tTracks->Branch("qop_fit", &tk_qop_fit, "qop_fit/F");
    tTracks->Branch("err_qop_fit", &tk_err_qop_fit, "err_qop_fit/F");
    tTracks->Branch("pull_qop_fit", &tk_pull_qop_fit, "pull_qop_fit/F");
    tTracks->Branch("p_reco", &tk_p_reco, "p_reco/F");
    tTracks->Branch("loc0_fit", &tk_loc0_fit, "loc0_fit/F");
    tTracks->Branch("loc1_fit", &tk_loc1_fit, "loc1_fit/F");
    tTracks->Branch("tx_F_fit", &tk_tx_F_fit, "tx_F_fit/F");
    tTracks->Branch("ty_F_fit", &tk_ty_F_fit, "ty_F_fit/F");
    tTracks->Branch("ref_z_F", &tk_ref_z_F, "ref_z_F/F");
    tTracks->Branch("maj_bc", &tk_maj_bc, "maj_bc/l");
    tTracks->Branch("n_maj_hits", &tk_n_maj_hits, "n_maj_hits/s");
    tTracks->Branch("purity", &tk_purity, "purity/F");
    tTracks->Branch("hit_hash64", &tk_hit_hash64, "hit_hash64/l");
    tTracks->Branch("n_wrong_hits_all", &tk_n_wrong_all, "n_wrong_hits_all/s");
    tTracks->Branch("n_wrong_hits_s1", &tk_n_wrong_s1, "n_wrong_hits_s1/s");
    tTracks->Branch("n_wrong_hits_s2", &tk_n_wrong_s2, "n_wrong_hits_s2/s");
    tTracks->Branch("n_wrong_hits_s3", &tk_n_wrong_s3, "n_wrong_hits_s3/s");
    tTracks->Branch("t_p_extrap", &tk_t_p_extrap, "t_p_extrap/F");
    tTracks->Branch("t_charge_extrap", &tk_t_charge_extrap, "t_charge_extrap/B");

    // =========================================================================
    // 4. wafer18_states TTree (always created; populated when --write-wafer18 1)
    // =========================================================================
    TTree* tW18 = new TTree("wafer18_states", "Stage 11 18-wafer unmerged forward-ordered track states");
    Int_t w_dataset_id = cfg.datasetInt;
    Int_t w_file_id = cfg.fileIdx;
    Int_t w_source_entry = 0;
    UInt_t w_event_nr = 0;
    Short_t w_arm_id = 0;
    UInt_t w_track_nr = 0, w_seed_nr = 0;
    ULong64_t w_maj_bc = 0;
    Float_t w_purity = 0, w_chi2_ndof = 0, w_rmax_smt = 0;
    UChar_t w_is_good95 = 0, w_pass_macro_cut = 0;
    UShort_t w_ndf = 0, w_n_states = 0;
    std::vector<int8_t> w_station, w_layer, w_side, w_wafer_seq_idx, w_is_wrong_hit;
    std::vector<uint64_t> w_hit_bc;
    std::vector<uint16_t> w_hit_npart;
    std::vector<float> w_z_F_hit, w_du_hit_truth_mm, w_res_x_hit, w_pull_x_hit, w_t_qop_GeVinv;
    std::vector<uint8_t> w_has_prt, w_has_flt, w_has_smt;
    std::vector<float> w_qop_prt, w_qop_flt, w_qop_smt;
    std::vector<float> w_loc0_prt, w_loc0_flt, w_loc0_smt;
    std::vector<float> w_phi_prt, w_phi_flt, w_phi_smt;
    std::vector<float> w_theta_prt, w_theta_flt, w_theta_smt;
    std::vector<float> w_err_qop_prt, w_err_qop_flt, w_err_qop_smt;

    tW18->Branch("dataset_id", &w_dataset_id, "dataset_id/I");
    tW18->Branch("file_id", &w_file_id, "file_id/I");
    tW18->Branch("source_entry", &w_source_entry, "source_entry/I");
    tW18->Branch("event_nr", &w_event_nr, "event_nr/i");
    tW18->Branch("arm_id", &w_arm_id, "arm_id/S");
    tW18->Branch("track_nr", &w_track_nr, "track_nr/i");
    tW18->Branch("seed_nr", &w_seed_nr, "seed_nr/i");
    tW18->Branch("maj_bc", &w_maj_bc, "maj_bc/l");
    tW18->Branch("purity", &w_purity, "purity/F");
    tW18->Branch("is_good95", &w_is_good95, "is_good95/b");
    tW18->Branch("pass_macro_cut", &w_pass_macro_cut, "pass_macro_cut/b");
    tW18->Branch("chi2_ndof", &w_chi2_ndof, "chi2_ndof/F");
    tW18->Branch("rmax_smt", &w_rmax_smt, "rmax_smt/F");
    tW18->Branch("ndf", &w_ndf, "ndf/s");
    tW18->Branch("n_states", &w_n_states, "n_states/s");
    tW18->Branch("station", &w_station);
    tW18->Branch("layer", &w_layer);
    tW18->Branch("side", &w_side);
    tW18->Branch("wafer_seq_idx", &w_wafer_seq_idx);
    tW18->Branch("z_F_hit", &w_z_F_hit);
    tW18->Branch("is_wrong_hit", &w_is_wrong_hit);
    tW18->Branch("hit_bc", &w_hit_bc);
    tW18->Branch("hit_npart", &w_hit_npart);
    tW18->Branch("du_hit_truth_mm", &w_du_hit_truth_mm);
    tW18->Branch("res_x_hit", &w_res_x_hit);
    tW18->Branch("pull_x_hit", &w_pull_x_hit);
    tW18->Branch("t_qop_GeVinv", &w_t_qop_GeVinv);
    tW18->Branch("has_prt", &w_has_prt);
    tW18->Branch("has_flt", &w_has_flt);
    tW18->Branch("has_smt", &w_has_smt);
    tW18->Branch("qop_prt", &w_qop_prt);
    tW18->Branch("qop_flt", &w_qop_flt);
    tW18->Branch("qop_smt", &w_qop_smt);
    tW18->Branch("loc0_prt", &w_loc0_prt);
    tW18->Branch("loc0_flt", &w_loc0_flt);
    tW18->Branch("loc0_smt", &w_loc0_smt);
    tW18->Branch("phi_prt", &w_phi_prt);
    tW18->Branch("phi_flt", &w_phi_flt);
    tW18->Branch("phi_smt", &w_phi_smt);
    tW18->Branch("theta_prt", &w_theta_prt);
    tW18->Branch("theta_flt", &w_theta_flt);
    tW18->Branch("theta_smt", &w_theta_smt);
    tW18->Branch("err_qop_prt", &w_err_qop_prt);
    tW18->Branch("err_qop_flt", &w_err_qop_flt);
    tW18->Branch("err_qop_smt", &w_err_qop_smt);

    std::vector<ArmCountsSummary> armSummaries;
    armSummaries.reserve(cfg.armIds.size());

    // Keep event-level SiHit r_max_truth from first arm's summary.root for truth_particles
    std::vector<RawEventMeta> firstArmEvents;
    bool truthParticlesWritten = false;
    Long64_t shardNEvents = 0;
    std::string shardFingerprint;

    for (size_t iArm = 0; iArm < cfg.armIds.size(); ++iArm) {
      const std::string& armId = cfg.armIds[iArm];
      const int armInt = cfg.armInts[iArm];
      const std::string sumPath = cfg.recoDir + "/" + armId + "_summary.root";
      const std::string seedPath = cfg.recoDir + "/" + armId + "_seeds.root";
      const std::string statesPath = cfg.recoDir + "/" + armId + "_states.root";

      ArmCountsSummary as;
      as.arm_id = armId;
      as.arm_int = armInt;

      // -----------------------------------------------------------------------
      // A. Read summary.root -> populate tracks_compact + Wave 4 parity counts
      // -----------------------------------------------------------------------
      std::vector<RawEventMeta> evMeta;
      {
        std::unique_ptr<TFile> fSum(TFile::Open(sumPath.c_str(), "READ"));
        if (!fSum || fSum->IsZombie()) throw std::runtime_error("Cannot open " + sumPath);
        TTree* tr = dynamic_cast<TTree*>(fSum->Get("tree"));
        if (!tr) throw std::runtime_error("Missing 'tree' in " + sumPath);

        const Long64_t nEntries = tr->GetEntries();
        if (cfg.expectedEvents > 0 && nEntries != cfg.expectedEvents) {
          throw std::runtime_error("Entry mismatch in " + sumPath + ": expected " +
                                   std::to_string(cfg.expectedEvents) + ", got " + std::to_string(nEntries));
        }
        as.n_events = nEntries;
        if (iArm == 0) shardNEvents = nEntries;
        else if (nEntries != shardNEvents) {
          throw std::runtime_error("Cross-arm entry count mismatch in " + armId);
        }

        tr->SetBranchStatus("*", 0);
        auto bindOpt = [&](const char* name, void* addr) -> bool {
          if (!tr->GetBranch(name)) return false;
          tr->SetBranchStatus(name, 1);
          return tr->SetBranchAddress(name, addr) >= 0;
        };
        auto bindReq = [&](const char* name, void* addr) {
          if (!bindOpt(name, addr)) {
            throw std::runtime_error(std::string("Missing branch '") + name + "' in " + sumPath);
          }
        };

        UInt_t b_event_nr = 0;
        const bool has_evnr = bindOpt("event_nr", &b_event_nr);

        std::vector<uint64_t>* siHitPid = nullptr;
        std::vector<int>* siHitFid = nullptr;
        std::vector<double>* siHitP = nullptr;
        std::vector<unsigned int>* siHitStation = nullptr;
        std::vector<double>* siHitGloX = nullptr;
        std::vector<double>* siHitGloY = nullptr;
        std::vector<double>* siHitGloZ = nullptr;
        const bool has_sihit =
            bindOpt("siHitParticleId", &siHitPid) &&
            bindOpt("siHitParticleIsFiducial", &siHitFid) &&
            bindOpt("siHitParticleP", &siHitP);
        const bool has_sihit_pos =
            bindOpt("siHitStation", &siHitStation) &&
            bindOpt("siHitGloX", &siHitGloX) &&
            bindOpt("siHitGloY", &siHitGloY) &&
            bindOpt("siHitGloZ", &siHitGloZ);

        std::vector<uint32_t>* trackNr = nullptr;
        std::vector<unsigned int>* seedNr = nullptr;
        std::vector<unsigned int>* nMeas = nullptr;
        std::vector<unsigned int>* nOutliers = nullptr;
        std::vector<unsigned int>* nHoles = nullptr;
        std::vector<float>* chi2Sum = nullptr;
        std::vector<unsigned int>* NDF = nullptr;
        std::vector<double>* rMax_hit = nullptr;
        std::vector<unsigned int>* nMajHits = nullptr;
        std::vector<uint64_t>* majPid = nullptr;
        std::vector<int>* t_charge = nullptr;
        std::vector<float>* t_p = nullptr;
        std::vector<bool>* hasFit = nullptr;
        std::vector<float>* surf_x = nullptr;
        std::vector<float>* surf_y = nullptr;
        std::vector<float>* surf_z = nullptr;
        std::vector<float>* eLOC0_fit = nullptr;
        std::vector<float>* eLOC1_fit = nullptr;
        std::vector<float>* ePHI_fit = nullptr;
        std::vector<float>* eTHETA_fit = nullptr;
        std::vector<float>* eQOP_fit = nullptr;
        std::vector<float>* err_eQOP_fit = nullptr;
        std::vector<float>* pull_eQOP_fit = nullptr;

        std::vector<std::vector<double>>* measVol = nullptr;
        std::vector<std::vector<double>>* measLay = nullptr;
        std::vector<std::vector<int>>* measIdx = nullptr;
        std::vector<std::vector<unsigned int>>* measSens = nullptr;
        std::vector<std::vector<double>>* measLocX = nullptr;
        std::vector<std::vector<uint64_t>>* measPid = nullptr;
        std::vector<std::vector<unsigned int>>* measNPart = nullptr;

        bindReq("track_nr", &trackNr);
        const bool has_seed_nr = bindOpt("seed_nr", &seedNr);
        bindReq("nMeasurements", &nMeas);
        const bool has_outl = bindOpt("nOutliers", &nOutliers);
        const bool has_holes = bindOpt("nHoles", &nHoles);
        bindReq("chi2Sum", &chi2Sum);
        bindReq("NDF", &NDF);
        bindReq("rMax_hit", &rMax_hit);
        bindReq("hasFittedParams", &hasFit);
        bindReq("eQOP_fit", &eQOP_fit);
        const bool has_maj_hits = bindOpt("nMajorityHits", &nMajHits);
        const bool has_maj_id = bindOpt("majorityParticleId", &majPid);
        const bool has_t_charge = bindOpt("t_charge", &t_charge);
        const bool has_t_p = bindOpt("t_p", &t_p);
        const bool has_surf = bindOpt("surface_x", &surf_x) && bindOpt("surface_y", &surf_y) && bindOpt("surface_z", &surf_z);
        const bool has_loc0 = bindOpt("eLOC0_fit", &eLOC0_fit);
        const bool has_loc1 = bindOpt("eLOC1_fit", &eLOC1_fit);
        const bool has_phi = bindOpt("ePHI_fit", &ePHI_fit);
        const bool has_theta = bindOpt("eTHETA_fit", &eTHETA_fit);
        const bool has_err_qop = bindOpt("err_eQOP_fit", &err_eQOP_fit);
        const bool has_pull_qop = bindOpt("pull_eQOP_fit", &pull_eQOP_fit);

        const bool has_meas_geom =
            bindOpt("measurementVolume", &measVol) &&
            bindOpt("measurementLayer", &measLay) &&
            bindOpt("measurementSensitive", &measSens) &&
            bindOpt("measurementLocX", &measLocX);
        const bool has_meas_idx = bindOpt("measurementIndex", &measIdx);
        const bool has_meas_pid = bindOpt("measurementParticleId", &measPid);
        const bool has_meas_npart = bindOpt("measurementNumParticles", &measNPart);

        evMeta.resize(static_cast<size_t>(nEntries));
        std::ostringstream fpStream;

        for (Long64_t i = 0; i < nEntries; ++i) {
          tr->GetEntry(i);
          RawEventMeta& ev = evMeta[static_cast<size_t>(i)];
          ev.source_entry = cfg.skipEvents + static_cast<int32_t>(i);
          ev.event_nr = has_evnr ? b_event_nr : static_cast<uint32_t>(i);

          if (has_sihit && siHitPid && siHitFid && siHitP) {
            const size_t nh = std::min({siHitPid->size(), siHitFid->size(), siHitP->size()});
            double max_p_mev = 0.0;
            for (size_t h = 0; h < nh; ++h) {
              if ((*siHitFid)[h] == 1) {
                const uint64_t bc = canonicalBarcode((*siHitPid)[h]);
                const double pMeV = (*siHitP)[h];
                const double pGeV = pMeV * kMeV2GeV;
                if (bc > 0 && std::isfinite(pGeV) && pGeV > 0.0) {
                  if (ev.fid_truth_p.find(bc) == ev.fid_truth_p.end()) {
                    ev.fid_truth_p[bc] = pGeV;
                  }
                  if (pMeV > max_p_mev) max_p_mev = pMeV;
                  if (has_sihit_pos && siHitStation && siHitGloX && siHitGloY && siHitGloZ &&
                      h < siHitStation->size() && h < siHitGloX->size()) {
                    const unsigned int st = (*siHitStation)[h];
                    if (st >= 1 && st <= 3) {
                      double fx = 0.0, fy = 0.0, fz = 0.0;
                      activeToFaserVec((*siHitGloX)[h], (*siHitGloY)[h], (*siHitGloZ)[h],
                                       cfg.geometryRotation, fx, fy, fz);
                      const float r = static_cast<float>(std::hypot(fx, fy));
                      auto it = ev.fid_rmax_truth.find(bc);
                      if (it == ev.fid_rmax_truth.end() || r > it->second) {
                        ev.fid_rmax_truth[bc] = r;
                      }
                    }
                  }
                }
              }
            }
            ev.lead_truth_p_centi_mev = std::llround(max_p_mev * 100.0);
          }

          fpStream << ev.source_entry << ":" << ev.fid_truth_p.size() << ":" << ev.lead_truth_p_centi_mev << ";";

          ev.n_raw_tracks = trackNr ? trackNr->size() : 0;
          ev.raw_tracks.resize(ev.n_raw_tracks);
          for (size_t rt = 0; rt < ev.n_raw_tracks; ++rt) {
            ev.raw_tracks[rt].track_nr = (*trackNr)[rt];
            ev.raw_tracks[rt].seed_nr = (has_seed_nr && seedNr && rt < seedNr->size()) ? (*seedNr)[rt] : 0U;
            if (has_meas_idx && has_meas_pid && measIdx && measPid &&
                rt < measIdx->size() && rt < measPid->size()) {
              const size_t nm = std::min((*measIdx)[rt].size(), (*measPid)[rt].size());
              for (size_t m = 0; m < nm; ++m) {
                const int midx = (*measIdx)[rt][m];
                const uint64_t hbc = canonicalBarcode((*measPid)[rt][m]);
                uint16_t hn = 0;
                if (has_meas_npart && measNPart && rt < measNPart->size() && m < (*measNPart)[rt].size()) {
                  hn = static_cast<uint16_t>((*measNPart)[rt][m]);
                }
                ev.raw_tracks[rt].idx_to_truth[midx] = {hbc, hn};
              }
            }
          }

          const size_t nMaxTrk = std::max({nMeas->size(), eQOP_fit->size(), hasFit->size()});
          const size_t nTrk = std::min({nMeas->size(), chi2Sum->size(), NDF->size(),
                                        rMax_hit->size(), hasFit->size(), eQOP_fit->size()});
          if (nMaxTrk != nTrk) ++as.n_length_mismatch_events;

          as.n_fid_total += static_cast<Long64_t>(ev.fid_truth_p.size());
          if (ev.fid_truth_p.size() >= 2) ++as.n_events_fid2;

          struct LocalTrk {
            uint32_t track_nr;
            bool is_good95;
            unsigned int n_meas;
            unsigned int n_maj_hits;
            uint64_t maj_bc;
            double purity;
            double chi2_ndof;
            double p_reco;
            double t_p;
            int q_reco;
            int t_charge;
          };
          std::vector<LocalTrk> locTrks;
          locTrks.reserve(nTrk);

          for (size_t t = 0; t < nTrk; ++t) {
            ++as.n_tracks_all;
            const uint32_t tnr = (trackNr && t < trackNr->size()) ? (*trackNr)[t] : static_cast<uint32_t>(t);
            const uint32_t snr = (has_seed_nr && seedNr && t < seedNr->size()) ? (*seedNr)[t] : 0U;
            const bool hf = (*hasFit)[t];
            const unsigned int nm = (*nMeas)[t];
            const unsigned int nout = (has_outl && nOutliers && t < nOutliers->size()) ? (*nOutliers)[t] : 0U;
            const unsigned int nhol = (has_holes && nHoles && t < nHoles->size()) ? (*nHoles)[t] : 0U;
            const unsigned int ndf_v = (*NDF)[t];
            const double chi2_v = static_cast<double>((*chi2Sum)[t]);
            const double c2ndf = (ndf_v > 0 && std::isfinite(chi2_v)) ? (chi2_v / static_cast<double>(ndf_v))
                                                                       : std::numeric_limits<double>::quiet_NaN();
            const double rmax_v = (*rMax_hit)[t];
            const double qop_v = static_cast<double>((*eQOP_fit)[t]);
            const bool inv_qop = (!hf) || (!std::isfinite(qop_v)) || (std::abs(qop_v) <= 0.0);
            const double p_rec = inv_qop ? std::numeric_limits<double>::quiet_NaN() : (1.0 / std::abs(qop_v));
            const int q_rec = inv_qop ? 0 : ((qop_v > 0.0) ? +1 : -1);
            const bool good95 = hf && (!inv_qop) && (nm >= 12) && (ndf_v > 0) &&
                                std::isfinite(c2ndf) && (c2ndf < 25.0) &&
                                std::isfinite(rmax_v) && (rmax_v < 95.0);

            const unsigned int nmaj = (has_maj_hits && nMajHits && t < nMajHits->size()) ? (*nMajHits)[t] : 0U;
            const uint64_t mbc = (has_maj_id && majPid && t < majPid->size()) ? canonicalBarcode((*majPid)[t]) : 0ULL;
            const double pur = (nm > 0) ? (static_cast<double>(nmaj) / static_cast<double>(nm)) : 0.0;
            const int tc = (has_t_charge && t_charge && t < t_charge->size()) ? (*t_charge)[t] : 0;
            const double tp_v = (has_t_p && t_p && t < t_p->size()) ? static_cast<double>((*t_p)[t])
                                                                     : std::numeric_limits<double>::quiet_NaN();

            // Hit hash & wrong-hit breakdown by station
            std::vector<uint64_t> hit_keys;
            uint16_t n_wrong_all = 0, n_wrong_s1 = 0, n_wrong_s2 = 0, n_wrong_s3 = 0;
            if (has_meas_geom && measVol && measLay && measSens && measLocX &&
                t < measVol->size() && t < measLay->size() && t < measSens->size() && t < measLocX->size()) {
              const size_t nmk = std::min({(*measVol)[t].size(), (*measLay)[t].size(),
                                         (*measSens)[t].size(), (*measLocX)[t].size()});
              hit_keys.reserve(nmk);
              for (size_t m = 0; m < nmk; ++m) {
                const int vol = static_cast<int>(std::llround((*measVol)[t][m]));
                const int lay = static_cast<int>(std::llround((*measLay)[t][m]));
                hit_keys.push_back(makeHitKey(vol, lay, (*measSens)[t][m], (*measLocX)[t][m]));
                if (mbc > 0 && has_meas_pid && measPid && t < measPid->size() && m < (*measPid)[t].size()) {
                  const uint64_t hbc = canonicalBarcode((*measPid)[t][m]);
                  if (hbc != mbc) {
                    ++n_wrong_all;
                    if (vol == 25) ++n_wrong_s1;
                    else if (vol == 27) ++n_wrong_s2;
                    else if (vol == 29) ++n_wrong_s3;
                  }
                }
              }
              std::sort(hit_keys.begin(), hit_keys.end());
              hit_keys.erase(std::unique(hit_keys.begin(), hit_keys.end()), hit_keys.end());
            } else if (has_meas_idx && measIdx && t < measIdx->size()) {
              hit_keys.reserve((*measIdx)[t].size());
              for (int idx : (*measIdx)[t]) {
                hit_keys.push_back(static_cast<uint64_t>(static_cast<int64_t>(idx) + 1000000000LL));
              }
              std::sort(hit_keys.begin(), hit_keys.end());
              hit_keys.erase(std::unique(hit_keys.begin(), hit_keys.end()), hit_keys.end());
            }

            if (t < ev.raw_tracks.size()) {
              ev.raw_tracks[t].is_good95 = good95;
              ev.raw_tracks[t].purity = static_cast<float>(pur);
              ev.raw_tracks[t].maj_bc = mbc;
            }

            double tx_f = std::numeric_limits<double>::quiet_NaN();
            double ty_f = std::numeric_limits<double>::quiet_NaN();
            if (has_phi && has_theta && ePHI_fit && eTHETA_fit &&
                t < ePHI_fit->size() && t < eTHETA_fit->size()) {
              activeDirToFaserSlopes((*ePHI_fit)[t], (*eTHETA_fit)[t], cfg.geometryRotation, tx_f, ty_f);
            }
            float ref_z = std::numeric_limits<float>::quiet_NaN();
            if (has_surf && surf_x && surf_z && t < surf_x->size() && t < surf_z->size()) {
              ref_z = cfg.geometryRotation ? (*surf_x)[t] : (*surf_z)[t];
            }

            tk_source_entry = ev.source_entry;
            tk_event_nr = ev.event_nr;
            tk_arm_id = static_cast<Short_t>(armInt);
            tk_track_nr = tnr;
            tk_seed_nr = snr;
            tk_has_fit = hf ? 1 : 0;
            tk_is_good95 = good95 ? 1 : 0;
            tk_n_meas = static_cast<UShort_t>(nm);
            tk_n_outliers = static_cast<UShort_t>(nout);
            tk_n_holes = static_cast<UShort_t>(nhol);
            tk_ndf = static_cast<UShort_t>(ndf_v);
            tk_chi2_ndof = static_cast<Float_t>(c2ndf);
            tk_rmax_hit = static_cast<Float_t>(rmax_v);
            tk_q_reco = static_cast<Char_t>(q_rec);
            tk_qop_fit = static_cast<Float_t>(qop_v);
            tk_err_qop_fit = (has_err_qop && err_eQOP_fit && t < err_eQOP_fit->size())
                                 ? (*err_eQOP_fit)[t]
                                 : std::numeric_limits<float>::quiet_NaN();
            tk_pull_qop_fit = (has_pull_qop && pull_eQOP_fit && t < pull_eQOP_fit->size())
                                  ? (*pull_eQOP_fit)[t]
                                  : std::numeric_limits<float>::quiet_NaN();
            tk_p_reco = static_cast<Float_t>(p_rec);
            tk_loc0_fit = (has_loc0 && eLOC0_fit && t < eLOC0_fit->size()) ? (*eLOC0_fit)[t] : std::numeric_limits<float>::quiet_NaN();
            tk_loc1_fit = (has_loc1 && eLOC1_fit && t < eLOC1_fit->size()) ? (*eLOC1_fit)[t] : std::numeric_limits<float>::quiet_NaN();
            tk_tx_F_fit = static_cast<Float_t>(tx_f);
            tk_ty_F_fit = static_cast<Float_t>(ty_f);
            tk_ref_z_F = ref_z;
            tk_maj_bc = mbc;
            tk_n_maj_hits = static_cast<UShort_t>(nmaj);
            tk_purity = static_cast<Float_t>(pur);
            tk_hit_hash64 = hashSortedKeys(hit_keys);
            tk_n_wrong_all = n_wrong_all;
            tk_n_wrong_s1 = n_wrong_s1;
            tk_n_wrong_s2 = n_wrong_s2;
            tk_n_wrong_s3 = n_wrong_s3;
            tk_t_p_extrap = static_cast<Float_t>(tp_v);
            tk_t_charge_extrap = static_cast<Char_t>(tc);
            tTracks->Fill();

            locTrks.push_back({tnr, good95, nm, nmaj, mbc, pur, c2ndf, p_rec, tp_v, q_rec, tc});
          }

          // Exact Wave 4 parity counting (matching mr_matrix_reduce.cpp 100%)
          std::map<uint64_t, std::vector<size_t>> good_cands;
          std::set<uint64_t> matched_p05, matched_p09;
          int n_good_in_ev = 0;
          std::vector<int> good_q_in_ev;
          for (size_t t = 0; t < locTrks.size(); ++t) {
            const auto& lt = locTrks[t];
            if (!lt.is_good95) continue;
            ++as.n_tracks_good95;
            ++n_good_in_ev;
            good_q_in_ev.push_back(lt.q_reco);
            const bool is_fid_bc = (lt.maj_bc > 0 && ev.fid_truth_p.count(lt.maj_bc) > 0);
            if (is_fid_bc && lt.purity >= 0.5) matched_p05.insert(lt.maj_bc);
            if (is_fid_bc && lt.purity >= 0.9) matched_p09.insert(lt.maj_bc);
            if (is_fid_bc && lt.purity >= 0.7) {
              good_cands[lt.maj_bc].push_back(t);
            } else {
              ++as.n_tracks_good95_fake;
            }
          }
          as.n_fid_reco_p05 += static_cast<Long64_t>(matched_p05.size());
          as.n_fid_reco_p09 += static_cast<Long64_t>(matched_p09.size());

          if (ev.fid_truth_p.size() >= 2 && n_good_in_ev >= 2) {
            ++as.n_events_good2;
            bool has_pos = false, has_neg = false;
            for (int qv : good_q_in_ev) {
              if (qv > 0) has_pos = true;
              if (qv < 0) has_neg = true;
            }
            if (has_pos && has_neg) ++as.n_events_c2r_os;
          }

          auto better = [&](size_t ia, size_t ib) {
            const auto& a = locTrks[ia];
            const auto& b = locTrks[ib];
            if (a.n_maj_hits != b.n_maj_hits) return a.n_maj_hits > b.n_maj_hits;
            if (a.n_meas != b.n_meas) return a.n_meas > b.n_meas;
            const double ca = std::isfinite(a.chi2_ndof) ? a.chi2_ndof : 1.0e18;
            const double cb = std::isfinite(b.chi2_ndof) ? b.chi2_ndof : 1.0e18;
            if (ca != cb) return ca < cb;
            return a.track_nr < b.track_nr;
          };

          for (auto& kv : good_cands) {
            auto& vec = kv.second;
            std::sort(vec.begin(), vec.end(), better);
            ++as.n_fid_reco;
            ++as.n_tracks_good95_primary;
            as.n_tracks_good95_duplicate += static_cast<Long64_t>(vec.size() - 1);
            const auto& best = locTrks[vec[0]];
            const double pt = (std::isfinite(best.t_p) && best.t_p > 0.0) ? best.t_p : ev.fid_truth_p.at(kv.first);
            if (std::isfinite(best.p_reco) && pt > 0.0) {
              const double r = best.p_reco / pt;
              if (r < 0.5) ++as.n_half_tail;
              if (r < 0.8) ++as.n_tail_08;
            }
            if (best.t_charge == +1 || best.t_charge == -1) {
              ++as.charge_denom;
              const bool mis = (best.q_reco != best.t_charge);
              if (mis) ++as.charge_misid;
              if (best.t_charge == +1) {
                ++as.charge_pos_denom;
                if (mis) ++as.charge_pos_misid;
              } else {
                ++as.charge_neg_denom;
                if (mis) ++as.charge_neg_misid;
              }
            }
          }
        }

        as.shard_fingerprint_hash = std::to_string(fnv1a64String(fpStream.str()));
        if (iArm == 0) {
          shardFingerprint = as.shard_fingerprint_hash;
          firstArmEvents = evMeta;
        } else if (as.shard_fingerprint_hash != shardFingerprint) {
          throw std::runtime_error("Cross-arm shard fingerprint mismatch on " + armId);
        }
      }

      // -----------------------------------------------------------------------
      // B. Read seeds.root -> populate truth_particles (once) + seeds_compact
      //    MANDATORY BUG GUARD: NEVER enable or read t_p or t_pT!
      // -----------------------------------------------------------------------
      {
        std::unique_ptr<TFile> fSeed(TFile::Open(seedPath.c_str(), "READ"));
        if (!fSeed || fSeed->IsZombie()) throw std::runtime_error("Cannot open " + seedPath);
        TTree* tr = dynamic_cast<TTree*>(fSeed->Get("tree"));
        if (!tr) throw std::runtime_error("Missing 'tree' in " + seedPath);

        if (tr->GetEntries() != as.n_events) {
          throw std::runtime_error("Seed entry count mismatch in " + seedPath);
        }

        // MANDATORY RootSeedWriteTool BUG GUARD: disable everything first; NEVER enable t_p or t_pT!
        tr->SetBranchStatus("*", 0);
        auto bindOpt = [&](const char* name, void* addr) -> bool {
          if (std::string(name) == "t_p" || std::string(name) == "t_pT") {
            throw std::logic_error("BUG GUARD VIOLATION: attempted to bind buggy RootSeedWriteTool branch");
          }
          if (!tr->GetBranch(name)) return false;
          tr->SetBranchStatus(name, 1);
          return tr->SetBranchAddress(name, addr) >= 0;
        };

        UInt_t s_event_nr = 0;
        Double_t s_targetZ = 0.0;
        bindOpt("event_number", &s_event_nr);
        bindOpt("targetZPosition", &s_targetZ);

        // Truth branches (read on first arm only to populate truth_particles once!)
        std::vector<uint64_t>* truth_bc = nullptr;
        std::vector<int>* truth_pdg = nullptr;
        std::vector<float>* truth_p = nullptr;
        std::vector<float>* truth_px = nullptr;
        std::vector<float>* truth_py = nullptr;
        std::vector<float>* truth_pz = nullptr;
        std::vector<float>* truth_prod_x = nullptr;
        std::vector<float>* truth_prod_y = nullptr;
        std::vector<float>* truth_prod_z = nullptr;
        std::vector<double>* st1_x = nullptr;
        std::vector<double>* st1_y = nullptr;
        std::vector<double>* st1_z = nullptr;
        std::vector<double>* st1_px = nullptr;
        std::vector<double>* st1_py = nullptr;
        std::vector<double>* st1_pz = nullptr;
        std::vector<double>* st2_x = nullptr;
        std::vector<double>* st2_y = nullptr;
        std::vector<double>* st2_z = nullptr;
        std::vector<double>* st3_x = nullptr;
        std::vector<double>* st3_y = nullptr;
        std::vector<double>* st3_z = nullptr;

        if (!truthParticlesWritten) {
          bindOpt("truth_barcode", &truth_bc);
          bindOpt("truth_pdg", &truth_pdg);
          bindOpt("truth_p", &truth_p);
          bindOpt("truth_px", &truth_px);
          bindOpt("truth_py", &truth_py);
          bindOpt("truth_pz", &truth_pz);
          bindOpt("truth_prod_x", &truth_prod_x);
          bindOpt("truth_prod_y", &truth_prod_y);
          bindOpt("truth_prod_z", &truth_prod_z);
          bindOpt("truth_st1_x", &st1_x);
          bindOpt("truth_st1_y", &st1_y);
          bindOpt("truth_st1_z", &st1_z);
          bindOpt("truth_st1_px", &st1_px);
          bindOpt("truth_st1_py", &st1_py);
          bindOpt("truth_st1_pz", &st1_pz);
          bindOpt("truth_st2_x", &st2_x);
          bindOpt("truth_st2_y", &st2_y);
          bindOpt("truth_st2_z", &st2_z);
          bindOpt("truth_st3_x", &st3_x);
          bindOpt("truth_st3_y", &st3_y);
          bindOpt("truth_st3_z", &st3_z);
        }

        // Seed branches (strictly NO t_p or t_pT!)
        std::vector<int>* seedIndex = nullptr;
        std::vector<unsigned int>* nSegments = nullptr;
        std::vector<unsigned int>* nClusters = nullptr;
        std::vector<unsigned int>* nMeasurements = nullptr;
        std::vector<int>* fakeIdx = nullptr;
        std::vector<double>* fakeX = nullptr;
        std::vector<double>* fakeY = nullptr;
        std::vector<double>* fakeZ = nullptr;
        std::vector<int>* clusIdx = nullptr;
        std::vector<int>* clusSt = nullptr;
        std::vector<int>* clusLay = nullptr;
        std::vector<int>* clusPhiM = nullptr;
        std::vector<int>* clusEtaM = nullptr;
        std::vector<int>* clusSide = nullptr;
        std::vector<double>* clusLocX = nullptr;
        std::vector<double>* nMajHits = nullptr;
        std::vector<uint64_t>* majPid = nullptr;
        std::vector<double>* t_hit_ratio = nullptr;
        std::vector<float>* trk_loc0 = nullptr;
        std::vector<float>* trk_loc1 = nullptr;
        std::vector<float>* trk_phi = nullptr;
        std::vector<float>* trk_theta = nullptr;
        std::vector<float>* trk_qop = nullptr;
        std::vector<float>* trk_charge = nullptr;
        std::vector<float>* t_loc0 = nullptr;
        std::vector<float>* t_loc1 = nullptr;
        std::vector<float>* t_phi = nullptr;
        std::vector<float>* t_theta = nullptr;
        std::vector<float>* t_qop = nullptr;
        std::vector<float>* t_charge = nullptr;

        bindOpt("seedIndex", &seedIndex);
        bindOpt("nSegments", &nSegments);
        bindOpt("nClusters", &nClusters);
        bindOpt("nMeasurements", &nMeasurements);
        bindOpt("FakepositionIndex", &fakeIdx);
        bindOpt("Fakeposition_x", &fakeX);
        bindOpt("FakePosition_y", &fakeY);
        bindOpt("FakePosition_z", &fakeZ);
        bindOpt("clusterIndex", &clusIdx);
        bindOpt("clusterStation", &clusSt);
        bindOpt("clusterLayer", &clusLay);
        bindOpt("clusterPhi_module", &clusPhiM);
        bindOpt("clusterEta_module", &clusEtaM);
        bindOpt("clusterSide", &clusSide);
        bindOpt("clusterLocX", &clusLocX);
        bindOpt("nMajorityHits", &nMajHits);
        bindOpt("majorityParticleId", &majPid);
        bindOpt("t_truthHitRatio", &t_hit_ratio);
        bindOpt("track_loc0", &trk_loc0);
        bindOpt("track_loc1", &trk_loc1);
        bindOpt("track_phi", &trk_phi);
        bindOpt("track_theta", &trk_theta);
        bindOpt("track_QoverP", &trk_qop);
        bindOpt("track_charge", &trk_charge);
        bindOpt("t_loc0", &t_loc0);
        bindOpt("t_loc1", &t_loc1);
        bindOpt("t_phi", &t_phi);
        bindOpt("t_theta", &t_theta);
        bindOpt("t_QoverP", &t_qop);
        bindOpt("t_charge", &t_charge);

        // Runtime assertion verifying buggy branches remain strictly disabled
        if (tr->GetBranch("t_p") && tr->GetBranchStatus("t_p")) {
          throw std::logic_error("BUG GUARD FAILED: t_p branch is enabled on seeds.root");
        }
        if (tr->GetBranch("t_pT") && tr->GetBranchStatus("t_pT")) {
          throw std::logic_error("BUG GUARD FAILED: t_pT branch is enabled on seeds.root");
        }

        for (Long64_t i = 0; i < as.n_events; ++i) {
          tr->GetEntry(i);
          const int32_t srcEntry = cfg.skipEvents + static_cast<int32_t>(i);
          const uint32_t evNr = evMeta[static_cast<size_t>(i)].event_nr;

          // Populate truth_particles ONCE per shard
          if (!truthParticlesWritten && truth_bc && truth_pdg && truth_p) {
            const size_t nP = std::min({truth_bc->size(), truth_pdg->size(), truth_p->size()});
            // Precompute Station-1 (x_F, y_F) for all fiducial particles in this event for pair separation
            std::vector<double> ev_s1x(nP, std::numeric_limits<double>::quiet_NaN());
            std::vector<double> ev_s1y(nP, std::numeric_limits<double>::quiet_NaN());
            std::vector<double> ev_s1z(nP, std::numeric_limits<double>::quiet_NaN());
            for (size_t k = 0; k < nP; ++k) {
              if (st1_x && st1_y && st1_z && k < st1_x->size()) {
                activeToFaserVec((*st1_x)[k], (*st1_y)[k], (*st1_z)[k], cfg.geometryRotation,
                                 ev_s1x[k], ev_s1y[k], ev_s1z[k]);
              }
            }

            std::unordered_set<uint64_t> emitted_bc;
            for (size_t k = 0; k < nP; ++k) {
              const uint64_t bc = canonicalBarcode((*truth_bc)[k]);
              if (bc == 0 || !emitted_bc.insert(bc).second) continue;

              double px_f = std::numeric_limits<double>::quiet_NaN();
              double py_f = std::numeric_limits<double>::quiet_NaN();
              double pz_f = std::numeric_limits<double>::quiet_NaN();
              if (truth_px && truth_py && truth_pz && k < truth_px->size()) {
                activeToFaserVec((*truth_px)[k] * kMeV2GeV, (*truth_py)[k] * kMeV2GeV,
                                 (*truth_pz)[k] * kMeV2GeV, cfg.geometryRotation, px_f, py_f, pz_f);
              }
              double vx_f = std::numeric_limits<double>::quiet_NaN();
              double vy_f = std::numeric_limits<double>::quiet_NaN();
              double vz_f = std::numeric_limits<double>::quiet_NaN();
              if (truth_prod_x && truth_prod_y && truth_prod_z && k < truth_prod_x->size()) {
                activeToFaserVec((*truth_prod_x)[k], (*truth_prod_y)[k], (*truth_prod_z)[k],
                                 cfg.geometryRotation, vx_f, vy_f, vz_f);
              }

              double s1tx = std::numeric_limits<double>::quiet_NaN();
              double s1ty = std::numeric_limits<double>::quiet_NaN();
              if (st1_px && st1_py && st1_pz && k < st1_px->size()) {
                double mxf = 0, myf = 0, mzf = 0;
                activeToFaserVec((*st1_px)[k], (*st1_py)[k], (*st1_pz)[k], cfg.geometryRotation, mxf, myf, mzf);
                if (std::abs(mzf) > 1.0e-12) {
                  s1tx = mxf / mzf;
                  s1ty = myf / mzf;
                }
              }

              double s2x = std::numeric_limits<double>::quiet_NaN(), s2y = s2x, s2z = s2x;
              if (st2_x && st2_y && st2_z && k < st2_x->size()) {
                activeToFaserVec((*st2_x)[k], (*st2_y)[k], (*st2_z)[k], cfg.geometryRotation, s2x, s2y, s2z);
              }
              double s3x = std::numeric_limits<double>::quiet_NaN(), s3y = s3x, s3z = s3x;
              if (st3_x && st3_y && st3_z && k < st3_x->size()) {
                activeToFaserVec((*st3_x)[k], (*st3_y)[k], (*st3_z)[k], cfg.geometryRotation, s3x, s3y, s3z);
              }

              float rmax_t = std::numeric_limits<float>::quiet_NaN();
              const auto& rmap = firstArmEvents[static_cast<size_t>(i)].fid_rmax_truth;
              auto rit = rmap.find(bc);
              if (rit != rmap.end()) {
                rmax_t = rit->second;
              } else {
                double rm = -1.0;
                if (std::isfinite(ev_s1x[k]) && std::isfinite(ev_s1y[k])) rm = std::max(rm, std::hypot(ev_s1x[k], ev_s1y[k]));
                if (std::isfinite(s2x) && std::isfinite(s2y)) rm = std::max(rm, std::hypot(s2x, s2y));
                if (std::isfinite(s3x) && std::isfinite(s3y)) rm = std::max(rm, std::hypot(s3x, s3y));
                if (rm >= 0.0) rmax_t = static_cast<float>(rm);
              }

              double min_dR = std::numeric_limits<double>::infinity();
              double pair_dy = std::numeric_limits<double>::quiet_NaN();
              if (std::isfinite(ev_s1x[k]) && std::isfinite(ev_s1y[k])) {
                for (size_t j = 0; j < nP; ++j) {
                  if (j == k) continue;
                  if (canonicalBarcode((*truth_bc)[j]) == bc) continue;
                  if (!std::isfinite(ev_s1x[j]) || !std::isfinite(ev_s1y[j])) continue;
                  const double dr = std::hypot(ev_s1x[k] - ev_s1x[j], ev_s1y[k] - ev_s1y[j]);
                  if (dr < min_dR) {
                    min_dR = dr;
                    pair_dy = std::abs(ev_s1y[k] - ev_s1y[j]);
                  }
                }
              }

              const double p_prod_gev = static_cast<double>((*truth_p)[k]) * kMeV2GeV;
              double p_d1 = p_prod_gev, z_d1 = vz_f, p_d2 = p_prod_gev, z_d2 = vz_f, p_dmin = p_prod_gev;
              auto dit = truthDiscMap.find({static_cast<int64_t>(srcEntry), bc});
              if (dit != truthDiscMap.end() && dit->second.has_prod) {
                p_d1 = dit->second.p_disc_st1;
                z_d1 = dit->second.z_disc_st1;
                p_d2 = dit->second.p_disc_s2;
                z_d2 = dit->second.z_disc_s2;
                p_dmin = dit->second.p_disc_min;
              }

              tp_source_entry = srcEntry;
              tp_event_nr = evNr;
              tp_barcode = bc;
              tp_pdg = (*truth_pdg)[k];
              tp_charge = pdgToCharge(tp_pdg);
              tp_is_fiducial = 1;
              tp_p_prod = static_cast<Float_t>(p_prod_gev);
              tp_px_prod = static_cast<Float_t>(px_f);
              tp_py_prod = static_cast<Float_t>(py_f);
              tp_pz_prod = static_cast<Float_t>(pz_f);
              tp_vtx_x_F = static_cast<Float_t>(vx_f);
              tp_vtx_y_F = static_cast<Float_t>(vy_f);
              tp_vtx_z_F = static_cast<Float_t>(vz_f);
              tp_p_disc_st1 = static_cast<Float_t>(p_d1);
              tp_z_disc_st1 = static_cast<Float_t>(z_d1);
              tp_p_disc_s2 = static_cast<Float_t>(p_d2);
              tp_z_disc_s2 = static_cast<Float_t>(z_d2);
              tp_p_disc_min = static_cast<Float_t>(p_dmin);
              tp_st1_x_F = static_cast<Float_t>(ev_s1x[k]);
              tp_st1_y_F = static_cast<Float_t>(ev_s1y[k]);
              tp_st1_z_F = static_cast<Float_t>(ev_s1z[k]);
              tp_st1_tx_F = static_cast<Float_t>(s1tx);
              tp_st1_ty_F = static_cast<Float_t>(s1ty);
              tp_st2_x_F = static_cast<Float_t>(s2x);
              tp_st2_y_F = static_cast<Float_t>(s2y);
              tp_st3_x_F = static_cast<Float_t>(s3x);
              tp_st3_y_F = static_cast<Float_t>(s3y);
              tp_r_max_truth = rmax_t;
              tp_dR_s1_pair = std::isfinite(min_dR) ? static_cast<Float_t>(min_dR)
                                                    : std::numeric_limits<float>::quiet_NaN();
              tp_dy_s1_pair = static_cast<Float_t>(pair_dy);
              tTruth->Fill();
            }
          }

          // Group fakePositions and clusters by seed index
          const size_t nS = trk_qop ? trk_qop->size() : 0;
          as.n_seeds_total += static_cast<Long64_t>(nS);

          std::vector<std::vector<double>> fpx(nS), fpy(nS), fpz(nS);
          if (fakeIdx && fakeX && fakeY && fakeZ) {
            const size_t nf = std::min({fakeIdx->size(), fakeX->size(), fakeY->size(), fakeZ->size()});
            for (size_t k = 0; k < nf; ++k) {
              const int sid = (*fakeIdx)[k];
              if (sid < 0 || static_cast<size_t>(sid) >= nS) continue;
              double fx = 0, fy = 0, fz = 0;
              activeToFaserVec((*fakeX)[k], (*fakeY)[k], (*fakeZ)[k], cfg.geometryRotation, fx, fy, fz);
              fpx[sid].push_back(fx);
              fpy[sid].push_back(fy);
              fpz[sid].push_back(fz);
            }
          }

          std::vector<std::vector<uint64_t>> seedClus(nS);
          if (clusIdx && clusSt && clusLay && clusPhiM && clusEtaM && clusSide && clusLocX) {
            const size_t nc = std::min({clusIdx->size(), clusSt->size(), clusLay->size(),
                                        clusPhiM->size(), clusEtaM->size(), clusSide->size(), clusLocX->size()});
            for (size_t k = 0; k < nc; ++k) {
              const int sid = (*clusIdx)[k];
              if (sid < 0 || static_cast<size_t>(sid) >= nS) continue;
              seedClus[sid].push_back(makeSeedClusterKey(
                  (*clusSt)[k], (*clusLay)[k], (*clusPhiM)[k], (*clusEtaM)[k], (*clusSide)[k], (*clusLocX)[k]));
            }
            for (auto& v : seedClus) {
              std::sort(v.begin(), v.end());
              v.erase(std::unique(v.begin(), v.end()), v.end());
            }
          }

          for (size_t s = 0; s < nS; ++s) {
            const unsigned int nst = (nSegments && s < nSegments->size()) ? (*nSegments)[s] : 0U;
            const unsigned int ncl = (nClusters && s < nClusters->size()) ? (*nClusters)[s] : 0U;
            const unsigned int nms = (nMeasurements && s < nMeasurements->size()) ? (*nMeasurements)[s] : 0U;

            TaubinCircle tc;
            if (nst > 1 && fpz[s].size() >= 3) {
              tc = fitSeedCircleAndChi2(fpx[s], fpy[s], fpz[s]);
            }

            uint16_t max_shared = 0;
            for (size_t sp = 0; sp < s; ++sp) {
              size_t a = 0, b = 0;
              uint16_t ov = 0;
              const auto& va = seedClus[sp];
              const auto& vb = seedClus[s];
              while (a < va.size() && b < vb.size()) {
                if (va[a] == vb[b]) { ++ov; ++a; ++b; }
                else if (va[a] < vb[b]) ++a;
                else ++b;
              }
              if (ov > max_shared) max_shared = ov;
            }

            const double sqop = static_cast<double>((*trk_qop)[s]);
            const bool sq_ok = std::isfinite(sqop) && std::abs(sqop) > 0.0;
            const double sp = sq_ok ? (1.0 / std::abs(sqop)) : std::numeric_limits<double>::quiet_NaN();
            int8_t sq = 0;
            if (sq_ok) sq = (sqop > 0.0) ? +1 : -1;
            else if (trk_charge && s < trk_charge->size() && std::isfinite((*trk_charge)[s])) {
              sq = ((*trk_charge)[s] > 0.0f) ? +1 : -1;
            }

            double tx_s = std::numeric_limits<double>::quiet_NaN(), ty_s = tx_s;
            if (trk_phi && trk_theta && s < trk_phi->size() && s < trk_theta->size()) {
              activeDirToFaserSlopes((*trk_phi)[s], (*trk_theta)[s], cfg.geometryRotation, tx_s, ty_s);
            }

            // Strictly derive seed truth momentum from t_QoverP (NEVER t_p!)
            const double tqop = (t_qop && s < t_qop->size()) ? static_cast<double>((*t_qop)[s])
                                                             : std::numeric_limits<double>::quiet_NaN();
            const bool tq_ok = std::isfinite(tqop) && std::abs(tqop) > 0.0;
            const double tp_ext = tq_ok ? (1.0 / std::abs(tqop)) : std::numeric_limits<double>::quiet_NaN();
            int8_t tq = 0;
            if (tq_ok) tq = (tqop > 0.0) ? +1 : -1;
            else if (t_charge && s < t_charge->size() && std::isfinite((*t_charge)[s])) {
              tq = ((*t_charge)[s] > 0.0f) ? +1 : -1;
            }

            double tx_t = std::numeric_limits<double>::quiet_NaN(), ty_t = tx_t;
            if (t_phi && t_theta && s < t_phi->size() && s < t_theta->size()) {
              activeDirToFaserSlopes((*t_phi)[s], (*t_theta)[s], cfg.geometryRotation, tx_t, ty_t);
            }

            const uint64_t mbc = (majPid && s < majPid->size()) ? canonicalBarcode((*majPid)[s]) : 0ULL;
            const double nmaj_d = (nMajHits && s < nMajHits->size() && std::isfinite((*nMajHits)[s])) ? (*nMajHits)[s] : 0.0;
            const double pur_d = (t_hit_ratio && s < t_hit_ratio->size()) ? (*t_hit_ratio)[s]
                                                                          : std::numeric_limits<double>::quiet_NaN();
            const bool pure3 = (nst == 3) && std::isfinite(pur_d) && (pur_d >= 0.999);

            sc_source_entry = srcEntry;
            sc_event_nr = evNr;
            sc_arm_id = static_cast<Short_t>(armInt);
            sc_seed_idx = (seedIndex && s < seedIndex->size()) ? (*seedIndex)[s] : static_cast<Int_t>(s);
            sc_n_stations = static_cast<UChar_t>(nst);
            sc_n_clusters = static_cast<UShort_t>(ncl);
            sc_n_meas = static_cast<UShort_t>(nms);
            sc_r_taubin_mm = tc.r;
            sc_cx_mm = tc.cx;
            sc_cy_mm = tc.cy;
            sc_chi2 = tc.chi2;
            sc_q_seed = sq;
            sc_p_seed = static_cast<Float_t>(sp);
            sc_qop_seed = static_cast<Float_t>(sqop);
            sc_loc0_mm = (trk_loc0 && s < trk_loc0->size()) ? (*trk_loc0)[s] : std::numeric_limits<float>::quiet_NaN();
            sc_loc1_mm = (trk_loc1 && s < trk_loc1->size()) ? (*trk_loc1)[s] : std::numeric_limits<float>::quiet_NaN();
            sc_phi_act = (trk_phi && s < trk_phi->size()) ? (*trk_phi)[s] : std::numeric_limits<float>::quiet_NaN();
            sc_theta_act = (trk_theta && s < trk_theta->size()) ? (*trk_theta)[s] : std::numeric_limits<float>::quiet_NaN();
            sc_tx_F = static_cast<Float_t>(tx_s);
            sc_ty_F = static_cast<Float_t>(ty_s);
            sc_origin_z_F = s_targetZ;
            sc_maj_bc = mbc;
            sc_n_maj_hits = static_cast<UShort_t>(std::llround(std::max(0.0, nmaj_d)));
            sc_purity = static_cast<Float_t>(pur_d);
            sc_is_pure_3st = pure3 ? 1 : 0;
            sc_t_qop_extrap = static_cast<Float_t>(tqop);
            sc_t_p_extrap = static_cast<Float_t>(tp_ext);
            sc_t_charge_extrap = tq;
            sc_t_loc0 = (t_loc0 && s < t_loc0->size()) ? (*t_loc0)[s] : std::numeric_limits<float>::quiet_NaN();
            sc_t_loc1 = (t_loc1 && s < t_loc1->size()) ? (*t_loc1)[s] : std::numeric_limits<float>::quiet_NaN();
            sc_t_tx_F = static_cast<Float_t>(tx_t);
            sc_t_ty_F = static_cast<Float_t>(ty_t);
            sc_max_shared_prev = max_shared;
            tSeeds->Fill();
          }
        }
        truthParticlesWritten = true;
      }

      // -----------------------------------------------------------------------
      // C. Read states.root -> exact test_pResolution 9-layer TH1s (ALL shards)
      //    + wafer18_states TTree (when --write-wafer18 1)
      // -----------------------------------------------------------------------
      {
        std::unique_ptr<TFile> fSt(TFile::Open(statesPath.c_str(), "READ"));
        if (!fSt || fSt->IsZombie()) throw std::runtime_error("Cannot open " + statesPath);
        TTree* tr = dynamic_cast<TTree*>(fSt->Get("tree"));
        if (!tr) throw std::runtime_error("Missing 'tree' in " + statesPath);

        tr->SetBranchStatus("*", 0);
        auto bindOpt = [&](const char* name, void* addr) -> bool {
          if (!tr->GetBranch(name)) return false;
          tr->SetBranchStatus(name, 1);
          return tr->SetBranchAddress(name, addr) >= 0;
        };

        UInt_t st_event_nr = 0, st_track_nr = 0;
        double chi2Sum = 0.0, rMax_smt = 0.0;
        unsigned int NDF = 0;
        int majPid_st = 0;
        std::vector<int>* volume_id = nullptr;
        std::vector<int>* layer_id = nullptr;
        std::vector<int>* station = nullptr;
        std::vector<int>* layer = nullptr;
        std::vector<int>* side = nullptr;
        std::vector<int>* index_hit = nullptr;
        std::vector<float>* lx_hit = nullptr;
        std::vector<float>* gx_hit = nullptr;
        std::vector<float>* gz_hit = nullptr;
        std::vector<float>* res_x_hit = nullptr;
        std::vector<float>* pull_x_hit = nullptr;
        std::vector<float>* t_eLOC0 = nullptr;
        std::vector<float>* t_eQOP = nullptr;
        std::vector<bool>* has_prt = nullptr;
        std::vector<bool>* has_flt = nullptr;
        std::vector<bool>* has_smt = nullptr;
        std::vector<float>* eQOP_prt = nullptr;
        std::vector<float>* eQOP_flt = nullptr;
        std::vector<float>* eQOP_smt = nullptr;
        std::vector<float>* eLOC0_prt = nullptr;
        std::vector<float>* eLOC0_flt = nullptr;
        std::vector<float>* eLOC0_smt = nullptr;
        std::vector<float>* ePHI_prt = nullptr;
        std::vector<float>* ePHI_flt = nullptr;
        std::vector<float>* ePHI_smt = nullptr;
        std::vector<float>* eTHETA_prt = nullptr;
        std::vector<float>* eTHETA_flt = nullptr;
        std::vector<float>* eTHETA_smt = nullptr;
        std::vector<float>* err_eQOP_prt = nullptr;
        std::vector<float>* err_eQOP_flt = nullptr;
        std::vector<float>* err_eQOP_smt = nullptr;

        bindOpt("event_nr", &st_event_nr);
        bindOpt("track_nr", &st_track_nr);
        bindOpt("chi2Sum", &chi2Sum);
        bindOpt("NDF", &NDF);
        const bool has_rmax_smt = bindOpt("rMax_smt", &rMax_smt);
        bindOpt("majorityParticleId", &majPid_st);
        const bool has_vol = bindOpt("volume_id", &volume_id);
        const bool has_lay = bindOpt("layer_id", &layer_id);
        const bool has_st = bindOpt("station", &station);
        const bool has_st_lay = bindOpt("layer", &layer);
        bindOpt("t_eQOP", &t_eQOP);
        bindOpt("eQOP_prt", &eQOP_prt);
        bindOpt("eQOP_flt", &eQOP_flt);
        bindOpt("eQOP_smt", &eQOP_smt);
        const bool has_hprt = bindOpt("predicted", &has_prt);
        const bool has_hflt = bindOpt("filtered", &has_flt);
        const bool has_hsmt = bindOpt("smoothed", &has_smt);

        const bool armWriteW18 = cfg.writeWafer18 &&
                                 (cfg.wafer18Arms.empty() || cfg.wafer18Arms.count(armId) > 0);
        if (armWriteW18) {
          bindOpt("side", &side);
          bindOpt("index_hit", &index_hit);
          bindOpt("l_x_hit", &lx_hit);
          bindOpt("g_x_hit", &gx_hit);
          bindOpt("g_z_hit", &gz_hit);
          bindOpt("res_x_hit", &res_x_hit);
          bindOpt("pull_x_hit", &pull_x_hit);
          bindOpt("t_eLOC0", &t_eLOC0);
          bindOpt("eLOC0_prt", &eLOC0_prt);
          bindOpt("eLOC0_flt", &eLOC0_flt);
          bindOpt("eLOC0_smt", &eLOC0_smt);
          bindOpt("ePHI_prt", &ePHI_prt);
          bindOpt("ePHI_flt", &ePHI_flt);
          bindOpt("ePHI_smt", &ePHI_smt);
          bindOpt("eTHETA_prt", &eTHETA_prt);
          bindOpt("eTHETA_flt", &eTHETA_flt);
          bindOpt("eTHETA_smt", &eTHETA_smt);
          bindOpt("err_eQOP_prt", &err_eQOP_prt);
          bindOpt("err_eQOP_flt", &err_eQOP_flt);
          bindOpt("err_eQOP_smt", &err_eQOP_smt);
        }

        const Long64_t nStEntries = tr->GetEntries();
        as.n_tracks_states_total = nStEntries;

        // Build exact 1-to-1 cursor mapping from states.root row -> (event_idx, raw_track_idx)
        Long64_t total_expected_state_rows = 0;
        for (const auto& ev : evMeta) total_expected_state_rows += static_cast<Long64_t>(ev.n_raw_tracks);
        if (total_expected_state_rows != nStEntries) {
          throw std::runtime_error("states.root row count (" + std::to_string(nStEntries) +
                                   ") != sum(summary track_nr sizes) (" +
                                   std::to_string(total_expected_state_rows) + ") for " + armId);
        }

        Long64_t cursor = 0;
        for (size_t iEv = 0; iEv < evMeta.size(); ++iEv) {
          const auto& ev = evMeta[iEv];
          for (size_t rt = 0; rt < ev.n_raw_tracks; ++rt, ++cursor) {
            tr->GetEntry(cursor);
            const auto& rtm = ev.raw_tracks[rt];
            if (st_event_nr != ev.event_nr || st_track_nr != rtm.track_nr) {
              throw std::runtime_error("states.root alignment mismatch at row " + std::to_string(cursor) +
                                       " for " + armId);
            }

            const double c2ndf = (NDF > 0 && std::isfinite(chi2Sum)) ? (chi2Sum / static_cast<double>(NDF))
                                                                     : std::numeric_limits<double>::quiet_NaN();
            const bool pass_macro = (NDF > 9) && std::isfinite(c2ndf) && (c2ndf < 20.0) &&
                                    (!has_rmax_smt || (std::isfinite(rMax_smt) && rMax_smt < 90.0));
            const bool pass_w18 = armWriteW18 && (NDF > 9) && std::isfinite(c2ndf) && (c2ndf < 25.0) &&
                                  (rtm.is_good95 || pass_macro);

            if (pass_macro) {
              ++as.n_tracks_pass_macro_cut;
              const size_t nStates = t_eQOP ? t_eQOP->size() : 0;
              for (size_t k = 0; k < nStates; ++k) {
                int si = -1, li = -1;
                if (has_st && station && k < station->size()) si = (*station)[k] - 1;
                else if (has_vol && volume_id && k < volume_id->size()) {
                  const int vid = (*volume_id)[k];
                  if (vid == 25) si = 0;
                  else if (vid == 27) si = 1;
                  else if (vid == 29) si = 2;
                }
                if (has_st_lay && layer && k < layer->size()) li = (*layer)[k];
                else if (has_lay && layer_id && k < layer_id->size()) {
                  const int lid = (*layer_id)[k];
                  if (lid == 2) li = 0;
                  else if (lid == 4) li = 1;
                  else if (lid == 6) li = 2;
                }
                if (si < 0 || si > 2 || li < 0 || li > 2) continue;
                const double tq = static_cast<double>((*t_eQOP)[k]);
                auto fillComp = [&](int comp, const std::vector<float>* vec, const std::vector<bool>* mask, bool use_m) {
                  if (!vec || k >= vec->size()) return;
                  if (use_m && mask && k < mask->size() && !(*mask)[k]) return;
                  const double eq = static_cast<double>((*vec)[k]);
                  if (!std::isfinite(tq) || !std::isfinite(eq) || std::abs(eq) <= 0.0 || std::abs(tq) <= 0.0) {
                    as.pRes_hists[comp][si][li].fill(std::numeric_limits<double>::quiet_NaN());
                  } else {
                    const double res = (1000.0 * std::abs(tq) / std::abs(eq)) - 1.0;
                    as.pRes_hists[comp][si][li].fill(res);
                  }
                };
                fillComp(0, eQOP_prt, has_prt, has_hprt);
                fillComp(1, eQOP_flt, has_flt, has_hflt);
                fillComp(2, eQOP_smt, has_smt, has_hsmt);
              }
            }

            if (cfg.writeWafer18 && pass_w18) {
              const size_t nStates = t_eQOP ? t_eQOP->size() : 0;
              struct StateRow {
                float zf;
                int8_t st, lay, sd, seq;
                size_t k;
              };
              std::vector<StateRow> order;
              order.reserve(nStates);
              for (size_t k = 0; k < nStates; ++k) {
                int st_v = (has_st && station && k < station->size()) ? (*station)[k] : 0;
                int lay_v = (has_st_lay && layer && k < layer->size()) ? (*layer)[k] : -1;
                int sd_v = (side && k < side->size()) ? (*side)[k] : 0;
                if (st_v < 1 || st_v > 3 || lay_v < 0 || lay_v > 2) continue;
                float zf = std::numeric_limits<float>::quiet_NaN();
                if (cfg.geometryRotation && gx_hit && k < gx_hit->size()) zf = (*gx_hit)[k];
                else if (!cfg.geometryRotation && gz_hit && k < gz_hit->size()) zf = (*gz_hit)[k];
                const int8_t seq = static_cast<int8_t>((st_v - 1) * 6 + lay_v * 2 + (sd_v != 0 ? 1 : 0));
                order.push_back({zf, static_cast<int8_t>(st_v), static_cast<int8_t>(lay_v),
                                 static_cast<int8_t>(sd_v), seq, k});
              }
              // Forward z_F sort (S1L0 -> S3L2)
              std::sort(order.begin(), order.end(), [](const StateRow& a, const StateRow& b) {
                const bool fa = std::isfinite(a.zf);
                const bool fb = std::isfinite(b.zf);
                if (fa && fb && a.zf != b.zf) return a.zf < b.zf;
                if (a.st != b.st) return a.st < b.st;
                if (a.lay != b.lay) return a.lay < b.lay;
                return a.sd < b.sd;
              });
              // Recompute wafer_seq_idx so within each (station, layer) upstream wafer is +0, downstream is +1
              // Note: in FASER SCT each layer has two stereo sides separated by ~2.5 mm in z_F.
              for (size_t oi = 0; oi < order.size(); ++oi) {
                auto& r = order[oi];
                // Check if same (st, lay) pair exists in sorted z_F order
                int sub = 0;
                if (oi > 0 && order[oi - 1].st == r.st && order[oi - 1].lay == r.lay) sub = 1;
                else if (oi + 1 < order.size() && order[oi + 1].st == r.st && order[oi + 1].lay == r.lay) sub = 0;
                else sub = (r.sd != 0 ? 1 : 0);
                r.seq = static_cast<int8_t>((r.st - 1) * 6 + r.lay * 2 + sub);
              }

              w_source_entry = ev.source_entry;
              w_event_nr = ev.event_nr;
              w_arm_id = static_cast<Short_t>(armInt);
              w_track_nr = rtm.track_nr;
              w_seed_nr = rtm.seed_nr;
              const uint64_t trk_maj = (rtm.maj_bc > 0)
                                           ? rtm.maj_bc
                                           : ((majPid_st > 0) ? canonicalBarcode(static_cast<uint64_t>(majPid_st)) : 0ULL);
              w_maj_bc = trk_maj;
              w_purity = rtm.purity;
              w_is_good95 = rtm.is_good95 ? 1 : 0;
              w_pass_macro_cut = pass_macro ? 1 : 0;
              w_chi2_ndof = static_cast<Float_t>(c2ndf);
              w_rmax_smt = static_cast<Float_t>(rMax_smt);
              w_ndf = static_cast<UShort_t>(NDF);
              w_n_states = static_cast<UShort_t>(order.size());

              w_station.clear(); w_layer.clear(); w_side.clear(); w_wafer_seq_idx.clear();
              w_z_F_hit.clear(); w_is_wrong_hit.clear(); w_hit_bc.clear(); w_hit_npart.clear();
              w_du_hit_truth_mm.clear(); w_res_x_hit.clear(); w_pull_x_hit.clear(); w_t_qop_GeVinv.clear();
              w_has_prt.clear(); w_has_flt.clear(); w_has_smt.clear();
              w_qop_prt.clear(); w_qop_flt.clear(); w_qop_smt.clear();
              w_loc0_prt.clear(); w_loc0_flt.clear(); w_loc0_smt.clear();
              w_phi_prt.clear(); w_phi_flt.clear(); w_phi_smt.clear();
              w_theta_prt.clear(); w_theta_flt.clear(); w_theta_smt.clear();
              w_err_qop_prt.clear(); w_err_qop_flt.clear(); w_err_qop_smt.clear();

              const float NaNf = std::numeric_limits<float>::quiet_NaN();
              auto getF = [&](const std::vector<float>* v, size_t k) -> float {
                return (v && k < v->size()) ? (*v)[k] : NaNf;
              };
              auto getB = [&](const std::vector<bool>* v, size_t k) -> uint8_t {
                return (v && k < v->size() && (*v)[k]) ? 1U : 0U;
              };

              for (const auto& sr : order) {
                const size_t k = sr.k;
                w_station.push_back(sr.st);
                w_layer.push_back(sr.lay);
                w_side.push_back(sr.sd);
                w_wafer_seq_idx.push_back(sr.seq);
                w_z_F_hit.push_back(sr.zf);

                uint64_t hbc = 0;
                uint16_t hn = 0;
                if (index_hit && k < index_hit->size()) {
                  auto it = rtm.idx_to_truth.find((*index_hit)[k]);
                  if (it != rtm.idx_to_truth.end()) {
                    hbc = it->second.first;
                    hn = it->second.second;
                  }
                }
                const int8_t wrong = (trk_maj > 0 && hbc != trk_maj) ? 1 : 0;
                w_is_wrong_hit.push_back(wrong);
                w_hit_bc.push_back(hbc);
                w_hit_npart.push_back(hn);

                const float lx = getF(lx_hit, k);
                const float tl0 = getF(t_eLOC0, k);
                w_du_hit_truth_mm.push_back((std::isfinite(lx) && std::isfinite(tl0)) ? (lx - tl0) : NaNf);
                w_res_x_hit.push_back(getF(res_x_hit, k));
                w_pull_x_hit.push_back(getF(pull_x_hit, k));
                // Convert t_eQOP from 1/MeV to 1/GeV!
                const float tq_mev = getF(t_eQOP, k);
                w_t_qop_GeVinv.push_back(std::isfinite(tq_mev) ? (1000.0f * tq_mev) : NaNf);

                w_has_prt.push_back(getB(has_prt, k));
                w_has_flt.push_back(getB(has_flt, k));
                w_has_smt.push_back(getB(has_smt, k));
                w_qop_prt.push_back(getF(eQOP_prt, k));
                w_qop_flt.push_back(getF(eQOP_flt, k));
                w_qop_smt.push_back(getF(eQOP_smt, k));
                w_loc0_prt.push_back(getF(eLOC0_prt, k));
                w_loc0_flt.push_back(getF(eLOC0_flt, k));
                w_loc0_smt.push_back(getF(eLOC0_smt, k));
                w_phi_prt.push_back(getF(ePHI_prt, k));
                w_phi_flt.push_back(getF(ePHI_flt, k));
                w_phi_smt.push_back(getF(ePHI_smt, k));
                w_theta_prt.push_back(getF(eTHETA_prt, k));
                w_theta_flt.push_back(getF(eTHETA_flt, k));
                w_theta_smt.push_back(getF(eTHETA_smt, k));
                w_err_qop_prt.push_back(getF(err_eQOP_prt, k));
                w_err_qop_flt.push_back(getF(err_eQOP_flt, k));
                w_err_qop_smt.push_back(getF(err_eQOP_smt, k));
              }
              tW18->Fill();
              ++as.n_tracks_wafer18_written;
            }
          }
        }
      }

      armSummaries.push_back(std::move(as));
    }

    // Store schema & provenance metadata TNamed inside compact ROOT file
    std::ostringstream metaJs;
    metaJs << "{"
           << "\"schema_version\":1,"
           << "\"dataset_id\":\"" << jsonEscape(cfg.datasetId) << "\","
           << "\"dataset_int\":" << cfg.datasetInt << ","
           << "\"file_id\":\"" << jsonEscape(cfg.fileId) << "\","
           << "\"file_idx\":" << cfg.fileIdx << ","
           << "\"split\":\"" << jsonEscape(cfg.splitLabel) << "\","
           << "\"arm_group\":\"" << jsonEscape(cfg.armGroup) << "\","
           << "\"skip_events\":" << cfg.skipEvents << ","
           << "\"n_events\":" << shardNEvents << ","
           << "\"geometry_rotation\":" << (cfg.geometryRotation ? "true" : "false") << ","
           << "\"write_wafer18\":" << (cfg.writeWafer18 ? "true" : "false") << ","
           << "\"calypso_git_sha\":\"" << jsonEscape(cfg.calypsoGitSha) << "\","
           << "\"shard_fingerprint_hash\":\"" << shardFingerprint << "\","
           << "\"seed_bug_guard_t_p_disabled\":true,"
           << "\"frames\":{\"truth_particles\":\"physical_faser_F\",\"tracks_compact_slopes\":\"physical_faser_F\",\"seeds_compact_slopes\":\"physical_faser_F\",\"wafer18_t_qop_unit\":\"GeV^-1\"},"
           << "\"arm_id_map\":{";
    for (size_t i = 0; i < cfg.armIds.size(); ++i) {
      if (i > 0) metaJs << ",";
      metaJs << "\"" << jsonEscape(cfg.armIds[i]) << "\":" << cfg.armInts[i];
    }
    metaJs << "}}";

    const Long64_t nTruthRows = tTruth->GetEntries();
    const Long64_t nSeedRows = tSeeds->GetEntries();
    const Long64_t nTrackRows = tTracks->GetEntries();
    const Long64_t nW18Rows = tW18->GetEntries();

    outFile->cd();
    TNamed metaObj("stage11_schema_json", metaJs.str().c_str());
    metaObj.Write("stage11_schema_json", TObject::kOverwrite);
    tTruth->Write("", TObject::kOverwrite);
    tSeeds->Write("", TObject::kOverwrite);
    tTracks->Write("", TObject::kOverwrite);
    tW18->Write("", TObject::kOverwrite);
    outFile->Close();

    // Write exact test_pResolution 9-layer TH1 + Wave 4 parity JSON
    std::ofstream ofs(cfg.outputJson);
    if (!ofs.is_open()) throw std::runtime_error("Cannot open output JSON: " + cfg.outputJson);
    ofs << "{\n"
        << "  \"schema_version\": 1,\n"
        << "  \"status\": \"ok\",\n"
        << "  \"dataset_id\": \"" << jsonEscape(cfg.datasetId) << "\",\n"
        << "  \"dataset_int\": " << cfg.datasetInt << ",\n"
        << "  \"file_id\": \"" << jsonEscape(cfg.fileId) << "\",\n"
        << "  \"file_idx\": " << cfg.fileIdx << ",\n"
        << "  \"split\": \"" << jsonEscape(cfg.splitLabel) << "\",\n"
        << "  \"arm_group\": \"" << jsonEscape(cfg.armGroup) << "\",\n"
        << "  \"skip_events\": " << cfg.skipEvents << ",\n"
        << "  \"n_events\": " << shardNEvents << ",\n"
        << "  \"geometry_rotation\": " << (cfg.geometryRotation ? "true" : "false") << ",\n"
        << "  \"write_wafer18\": " << (cfg.writeWafer18 ? "true" : "false") << ",\n"
        << "  \"shard_fingerprint_hash\": \"" << shardFingerprint << "\",\n"
        << "  \"seed_bug_guard_t_p_disabled\": true,\n"
        << "  \"truth_particles_rows\": " << nTruthRows << ",\n"
        << "  \"seeds_compact_rows\": " << nSeedRows << ",\n"
        << "  \"tracks_compact_rows\": " << nTrackRows << ",\n"
        << "  \"wafer18_states_rows\": " << nW18Rows << ",\n"
        << "  \"arms\": {\n";

    const std::array<const char*, 3> compNames = {"prt", "flt", "smt"};
    for (size_t i = 0; i < armSummaries.size(); ++i) {
      const auto& as = armSummaries[i];
      if (i > 0) ofs << ",\n";
      ofs << "    \"" << jsonEscape(as.arm_id) << "\": {\n"
          << "      \"arm_int\": " << as.arm_int << ",\n"
          << "      \"counts\": {\n"
          << "        \"n_events\": " << as.n_events << ",\n"
          << "        \"n_length_mismatch_events\": " << as.n_length_mismatch_events << ",\n"
          << "        \"n_fid_total\": " << as.n_fid_total << ",\n"
          << "        \"n_fid_reco\": " << as.n_fid_reco << ",\n"
          << "        \"n_fid_reco_p05\": " << as.n_fid_reco_p05 << ",\n"
          << "        \"n_fid_reco_p09\": " << as.n_fid_reco_p09 << ",\n"
          << "        \"n_tracks_all\": " << as.n_tracks_all << ",\n"
          << "        \"n_tracks_good95\": " << as.n_tracks_good95 << ",\n"
          << "        \"n_tracks_good95_primary\": " << as.n_tracks_good95_primary << ",\n"
          << "        \"n_tracks_good95_duplicate\": " << as.n_tracks_good95_duplicate << ",\n"
          << "        \"n_tracks_good95_fake\": " << as.n_tracks_good95_fake << ",\n"
          << "        \"n_half_tail\": " << as.n_half_tail << ",\n"
          << "        \"n_tail_08\": " << as.n_tail_08 << ",\n"
          << "        \"charge_denom\": " << as.charge_denom << ",\n"
          << "        \"charge_misid\": " << as.charge_misid << ",\n"
          << "        \"charge_pos_denom\": " << as.charge_pos_denom << ",\n"
          << "        \"charge_pos_misid\": " << as.charge_pos_misid << ",\n"
          << "        \"charge_neg_denom\": " << as.charge_neg_denom << ",\n"
          << "        \"charge_neg_misid\": " << as.charge_neg_misid << ",\n"
          << "        \"n_events_fid2\": " << as.n_events_fid2 << ",\n"
          << "        \"n_events_good2\": " << as.n_events_good2 << ",\n"
          << "        \"n_events_c2r_os\": " << as.n_events_c2r_os << ",\n"
          << "        \"n_seeds_total\": " << as.n_seeds_total << ",\n"
          << "        \"n_tracks_wafer18_written\": " << as.n_tracks_wafer18_written << "\n"
          << "      },\n"
          << "      \"states_9layer\": {\n"
          << "        \"present\": true,\n"
          << "        \"n_tracks_total\": " << as.n_tracks_states_total << ",\n"
          << "        \"n_tracks_pass_macro_cut\": " << as.n_tracks_pass_macro_cut << ",\n"
          << "        \"macro_cut\": \"chi2Sum/NDF < 20 && rMax_smt < 90 && NDF > 9\",\n"
          << "        \"histograms\": {\n";
      bool firstH = true;
      for (int c = 0; c < 3; ++c) {
        for (int s = 0; s < 3; ++s) {
          for (int l = 0; l < 3; ++l) {
            if (!firstH) ofs << ",\n";
            firstH = false;
            ofs << "          \"S" << (s + 1) << "L" << l << "_" << compNames[c] << "\": ";
            writeHistJson(ofs, as.pRes_hists[c][s][l]);
          }
        }
      }
      ofs << "\n        }\n"
          << "      }\n"
          << "    }";
    }
    ofs << "\n  }\n}\n";
    ofs.close();

    std::cout << "[stage11_tuple_reduce] OK: events=" << shardNEvents
              << " arms=" << cfg.armIds.size()
              << " out_root=" << cfg.outputRoot << "\n";
    return 0;
  } catch (const std::exception& ex) {
    std::cerr << "[stage11_tuple_reduce] ERROR: " << ex.what() << "\n";
    return 1;
  }
}
