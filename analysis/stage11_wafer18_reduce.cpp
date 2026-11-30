// Fast C++17 OpenMP worker-side 18-wafer & Station-2 forensics reducer for Stage 11 Task 8.
//
// Compile (Athena 24.0.41 environment):
//   g++ -O3 -std=c++17 -Wall -Wextra -Wno-unused-parameter -fopenmp
//       analysis/stage11_wafer18_reduce.cpp $(root-config --cflags --libs) -lm
//       -o stage11_wafer18_reduce
//
// Features:
//   - Collision-proof EventKey = (dataset_id, file_id, source_entry)
//   - Exact sequential alignment of summary.root (1/event), seeds.root (1/event),
//     and states.root (1/track) with strict (event_nr, track_nr) verification
//   - Strictly disables buggy RootSeedWriteTool branches t_p / t_pT (SetBranchStatus=0)
//   - Unmerged 18-wafer (S1L0_s0 .. S3L2_s1) P/F/S profiles for:
//       * r_p = p_reco/p_truth - 1 (both vs p_prod and vs local discrete p_preS2)
//       * eps_qop = (qop_reco / qop_true) - 1 (exposing 1/|1+eps| - 1 folding!)
//       * delta_qop_signed = (qop_reco - qop_true) / |qop_true|
//       * loc0, loc1, tx_F, ty_F residuals, hit pull_x, du_hit_truth_mm, dqop_update
//   - Exact legacy test_pResolution (33ca2281) 9-layer P/F/S histograms
//   - Compact Zstd-compressed forensic TTree for Part B matched anomalous-vs-control
//     pairing and 20-event forensic case table with exact (file_id, source_entry, barcode)

#include <Compression.h>
#include <TFile.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

constexpr int kNWafers = 18;   // 3 stations x 3 layers x 2 sides
constexpr int kNLayers = 9;    // 3 stations x 3 layers
constexpr double kMeV2GeV = 1.0e-3;
constexpr float kNaN = std::numeric_limits<float>::quiet_NaN();

inline int canonicalBarcode(int64_t raw_bc) {
  if (raw_bc <= 0) return 0;
  return static_cast<int>(raw_bc % 1000000LL);
}

inline int wafer18Index(int station, int layer, int side) {
  if (station < 1 || station > 3 || layer < 0 || layer > 2 || side < 0 || side > 1) return -1;
  return (station - 1) * 6 + layer * 2 + side;
}

inline int layer9Index(int station, int layer) {
  if (station < 1 || station > 3 || layer < 0 || layer > 2) return -1;
  return (station - 1) * 3 + layer;
}

inline std::string waferName(int w) {
  int st = w / 6 + 1;
  int lay = (w % 6) / 2;
  int side = w % 2;
  return "S" + std::to_string(st) + "L" + std::to_string(lay) + "_s" + std::to_string(side);
}

inline std::string layer9Name(int l) {
  int st = l / 3 + 1;
  int lay = l % 3;
  return "S" + std::to_string(st) + "L" + std::to_string(lay);
}

// Convert ACTS (phi, theta) in either rotated or unrotated frame to physical FASER (tx_F, ty_F).
// Unrotated: F = A = (sin(th)cos(ph), sin(th)sin(ph), cos(th)) -> tx = dx/dz, ty = dy/dz
// Rotated:   A = (z_F, y_F, -x_F) -> z_F = sin(th)cos(ph), y_F = sin(th)sin(ph), x_F = -cos(th)
//            tx_F = x_F / z_F = -cot(th) / cos(ph), ty_F = y_F / z_F = tan(ph)
inline void actsAnglesToFaserSlopes(double phi, double theta, bool rotated, double& tx_F, double& ty_F) {
  if (!std::isfinite(phi) || !std::isfinite(theta)) {
    tx_F = std::numeric_limits<double>::quiet_NaN();
    ty_F = std::numeric_limits<double>::quiet_NaN();
    return;
  }
  const double st = std::sin(theta);
  const double ct = std::cos(theta);
  const double cp = std::cos(phi);
  const double sp = std::sin(phi);
  double dx_F, dy_F, dz_F;
  if (rotated) {
    dz_F = st * cp;
    dy_F = st * sp;
    dx_F = -ct;
  } else {
    dx_F = st * cp;
    dy_F = st * sp;
    dz_F = ct;
  }
  if (std::abs(dz_F) < 1e-12) {
    tx_F = std::numeric_limits<double>::quiet_NaN();
    ty_F = std::numeric_limits<double>::quiet_NaN();
    return;
  }
  tx_F = dx_F / dz_F;
  ty_F = dy_F / dz_F;
}

std::string jsonFloat(double x) {
  if (!std::isfinite(x)) return "null";
  std::ostringstream oss;
  oss << std::setprecision(9) << x;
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
  double xmin = 0.0;
  double xmax = 1.0;
  int nbins = 1;
  std::vector<int64_t> counts;
  std::vector<double> sumw;
  std::vector<double> sumw2;
  int64_t raw_entries = 0;
  int64_t finite_entries = 0;
  int64_t underflow = 0;
  int64_t overflow = 0;
  int64_t invalid = 0;

  Hist1D() : counts(1, 0), sumw(1, 0.0), sumw2(1, 0.0) {}
  Hist1D(double lo, double hi, int n)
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
  os << "{\"xmin\":" << jsonFloat(h.xmin)
     << ",\"xmax\":" << jsonFloat(h.xmax)
     << ",\"nbins\":" << h.nbins
     << ",\"raw_entries\":" << h.raw_entries
     << ",\"finite_entries\":" << h.finite_entries
     << ",\"underflow\":" << h.underflow
     << ",\"overflow\":" << h.overflow
     << ",\"invalid\":" << h.invalid
     << ",\"counts\":[";
  for (int i = 0; i < h.nbins; ++i) {
    if (i > 0) os << ",";
    os << h.counts[i];
  }
  os << "]}";
}

struct RunningMoments {
  int64_t n = 0;
  double sum = 0.0;
  double sum2 = 0.0;
  int64_t n_lt_m05 = 0;
  int64_t n_abs_gt_02 = 0;
  int64_t n_sign_flip = 0;  // eps < -1.0

  void add(double x) {
    if (!std::isfinite(x)) return;
    ++n;
    sum += x;
    sum2 += x * x;
    if (x < -0.5) ++n_lt_m05;
    if (std::abs(x) > 0.2) ++n_abs_gt_02;
    if (x < -1.0) ++n_sign_flip;
  }
};

void writeMomentsJson(std::ostream& os, const RunningMoments& m) {
  os << "{\"n\":" << m.n
     << ",\"sum\":" << jsonFloat(m.sum)
     << ",\"sum2\":" << jsonFloat(m.sum2)
     << ",\"n_lt_m05\":" << m.n_lt_m05
     << ",\"n_abs_gt_02\":" << m.n_abs_gt_02
     << ",\"n_sign_flip\":" << m.n_sign_flip << "}";
}

struct WaferAccum {
  std::array<Hist1D, 3> rp_prod;      // P, F, S [-1.2, 1.2], 100 bins
  std::array<Hist1D, 3> rp_local;     // P, F, S vs local discrete p_preS2/p_S3 [-1.2, 1.2], 100 bins
  std::array<Hist1D, 3> eps_qop;      // (qop_reco/qop_true) - 1 [-3.0, 3.0], 120 bins
  std::array<Hist1D, 3> dqop_signed;  // (qop_reco - qop_true)/|qop_true| [-3.0, 3.0], 120 bins
  std::array<Hist1D, 3> res_loc0;     // [-2.0, 2.0] mm, 80 bins
  std::array<Hist1D, 3> res_loc1;     // [-10.0, 10.0] mm, 80 bins
  std::array<Hist1D, 3> res_tx;       // [-0.01, 0.01], 80 bins
  std::array<Hist1D, 3> res_ty;       // [-0.01, 0.01], 80 bins
  Hist1D pull_x;                      // [-10, 10], 100 bins
  Hist1D du_truth;                    // [-5, 5] mm, 100 bins
  Hist1D dqop_update;                 // (qop_flt - qop_prt)/|qop_true| [-3, 3], 120 bins

  // Stratified r_p (Filtered & Smoothed) for causal decomposition
  Hist1D rp_flt_s2clean;
  Hist1D rp_flt_s2wrong;
  Hist1D rp_smt_s2clean;
  Hist1D rp_smt_s2wrong;
  Hist1D rp_flt_nobrem;
  Hist1D rp_flt_brem;
  Hist1D rp_smt_nobrem;
  Hist1D rp_smt_brem;
  Hist1D rp_flt_pureseed;
  Hist1D rp_flt_mixedseed;

  std::array<RunningMoments, 3> mom_rp_prod;
  std::array<RunningMoments, 3> mom_eps_qop;
  int64_t n_meas = 0;
  int64_t n_wrong_hit = 0;
  int64_t n_shared_hit = 0;
  int64_t n_wrong_anom = 0;
  int64_t n_meas_anom = 0;
  int64_t n_wrong_ctrl = 0;
  int64_t n_meas_ctrl = 0;

  WaferAccum()
      : pull_x(-10.0, 10.0, 100),
        du_truth(-5.0, 5.0, 100),
        dqop_update(-3.0, 3.0, 120),
        rp_flt_s2clean(-1.2, 1.2, 100),
        rp_flt_s2wrong(-1.2, 1.2, 100),
        rp_smt_s2clean(-1.2, 1.2, 100),
        rp_smt_s2wrong(-1.2, 1.2, 100),
        rp_flt_nobrem(-1.2, 1.2, 100),
        rp_flt_brem(-1.2, 1.2, 100),
        rp_smt_nobrem(-1.2, 1.2, 100),
        rp_smt_brem(-1.2, 1.2, 100),
        rp_flt_pureseed(-1.2, 1.2, 100),
        rp_flt_mixedseed(-1.2, 1.2, 100) {
    for (int k = 0; k < 3; ++k) {
      rp_prod[k] = Hist1D(-1.2, 1.2, 100);
      rp_local[k] = Hist1D(-1.2, 1.2, 100);
      eps_qop[k] = Hist1D(-3.0, 3.0, 120);
      dqop_signed[k] = Hist1D(-3.0, 3.0, 120);
      res_loc0[k] = Hist1D(-2.0, 2.0, 80);
      res_loc1[k] = Hist1D(-10.0, 10.0, 80);
      res_tx[k] = Hist1D(-0.01, 0.01, 80);
      res_ty[k] = Hist1D(-0.01, 0.01, 80);
    }
  }
};

struct Config {
  std::string summary_root;
  std::string states_root;
  std::string seed_root;
  std::string output_json;
  std::string output_root;
  std::string dataset_id;
  std::string file_id;
  std::string arm_id;
  std::string variant_id;
  int oracle_mode = 0;
  int64_t skip_events = 0;
  int64_t expected_events = -1;
  bool geometry_rotation = true;
};

Config parseArgs(int argc, char** argv) {
  Config c;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    auto next = [&]() -> std::string {
      if (i + 1 >= argc) throw std::runtime_error("Missing value for " + a);
      return argv[++i];
    };
    if (a == "--summary-root") c.summary_root = next();
    else if (a == "--states-root") c.states_root = next();
    else if (a == "--seed-root") c.seed_root = next();
    else if (a == "--output-json") c.output_json = next();
    else if (a == "--output-root") c.output_root = next();
    else if (a == "--dataset-id") c.dataset_id = next();
    else if (a == "--file-id") c.file_id = next();
    else if (a == "--arm-id") c.arm_id = next();
    else if (a == "--variant-id") c.variant_id = next();
    else if (a == "--oracle-mode") c.oracle_mode = std::stoi(next());
    else if (a == "--skip-events") c.skip_events = std::stoll(next());
    else if (a == "--expected-events") c.expected_events = std::stoll(next());
    else if (a == "--geometry-rotation") c.geometry_rotation = (std::stoi(next()) != 0);
    else throw std::runtime_error("Unknown argument: " + a);
  }
  if (c.summary_root.empty() || c.states_root.empty() || c.output_json.empty()) {
    throw std::runtime_error("Required: --summary-root, --states-root, --output-json");
  }
  if (c.variant_id.empty()) {
    c.variant_id = c.arm_id + "_m" + std::to_string(c.oracle_mode);
  }
  return c;
}

}  // namespace

int main(int argc, char** argv) {
  try {
    const Config cfg = parseArgs(argc, argv);

    std::unique_ptr<TFile> fSum(TFile::Open(cfg.summary_root.c_str(), "READ"));
    if (!fSum || fSum->IsZombie()) throw std::runtime_error("Failed to open summary: " + cfg.summary_root);
    TTree* tSum = dynamic_cast<TTree*>(fSum->Get("tree"));
    if (!tSum) tSum = dynamic_cast<TTree*>(fSum->Get("tracksummary"));
    if (!tSum) throw std::runtime_error("Missing summary tree");

    std::unique_ptr<TFile> fSta(TFile::Open(cfg.states_root.c_str(), "READ"));
    if (!fSta || fSta->IsZombie()) throw std::runtime_error("Failed to open states: " + cfg.states_root);
    TTree* tSta = dynamic_cast<TTree*>(fSta->Get("tree"));
    if (!tSta) tSta = dynamic_cast<TTree*>(fSta->Get("trackstates"));
    if (!tSta) throw std::runtime_error("Missing states tree");

    std::unique_ptr<TFile> fSeed;
    TTree* tSeed = nullptr;
    if (!cfg.seed_root.empty()) {
      fSeed.reset(TFile::Open(cfg.seed_root.c_str(), "READ"));
      if (!fSeed || fSeed->IsZombie()) throw std::runtime_error("Failed to open seeds: " + cfg.seed_root);
      tSeed = dynamic_cast<TTree*>(fSeed->Get("tree"));
      if (!tSeed) tSeed = dynamic_cast<TTree*>(fSeed->Get("seeds"));
      if (!tSeed) throw std::runtime_error("Missing seeds tree");
    }

    const int64_t nEvents = tSum->GetEntries();
    if (cfg.expected_events >= 0 && nEvents != cfg.expected_events) {
      throw std::runtime_error("Event count mismatch: got " + std::to_string(nEvents) +
                               " expected " + std::to_string(cfg.expected_events));
    }
    if (tSeed && tSeed->GetEntries() != nEvents) {
      throw std::runtime_error("Seed tree entry count mismatch vs summary tree");
    }

    // --- Bind summary branches ---
    tSum->SetBranchStatus("*", 0);
    auto bindSum = [&](const char* name, void* ptr, bool required = true) -> bool {
      if (!tSum->GetBranch(name)) {
        if (required) throw std::runtime_error(std::string("Missing summary branch: ") + name);
        return false;
      }
      tSum->SetBranchStatus(name, 1);
      tSum->SetBranchAddress(name, ptr);
      return true;
    };

    uint32_t sum_event_nr = 0;
    std::vector<uint32_t>* sum_track_nr = nullptr;
    std::vector<unsigned int>* sum_seed_nr = nullptr;
    std::vector<unsigned int>* sum_nMeas = nullptr;
    std::vector<unsigned int>* sum_nOut = nullptr;
    std::vector<unsigned int>* sum_nHoles = nullptr;
    std::vector<float>* sum_chi2Sum = nullptr;
    std::vector<unsigned int>* sum_NDF = nullptr;
    std::vector<double>* sum_rMax_hit = nullptr;
    std::vector<uint64_t>* sum_majId = nullptr;
    std::vector<unsigned int>* sum_nMajHits = nullptr;
    std::vector<bool>* sum_hasFit = nullptr;
    std::vector<float>* sum_eQOP_fit = nullptr;
    std::vector<float>* sum_t_p = nullptr;
    std::vector<int>* sum_t_charge = nullptr;
    std::vector<float>* sum_t_vz = nullptr;

    std::vector<unsigned int>* sum_siHitStation = nullptr;
    std::vector<unsigned int>* sum_siHitPlane = nullptr;
    std::vector<unsigned int>* sum_siHitSensor = nullptr;
    std::vector<uint64_t>* sum_siHitPid = nullptr;
    std::vector<int>* sum_siHitFid = nullptr;
    std::vector<double>* sum_siHitP = nullptr;
    std::vector<double>* sum_siHitLocX = nullptr;
    std::vector<double>* sum_siHitLocY = nullptr;

    std::vector<std::vector<int>>* sum_measIdx = nullptr;
    std::vector<std::vector<uint64_t>>* sum_measPid = nullptr;
    std::vector<std::vector<unsigned int>>* sum_measNPart = nullptr;
    std::vector<std::vector<double>>* sum_measLocX = nullptr;

    bindSum("event_nr", &sum_event_nr);
    bindSum("track_nr", &sum_track_nr);
    bindSum("seed_nr", &sum_seed_nr, false);
    bindSum("nMeasurements", &sum_nMeas);
    bindSum("nOutliers", &sum_nOut);
    bindSum("nHoles", &sum_nHoles);
    bindSum("chi2Sum", &sum_chi2Sum);
    bindSum("NDF", &sum_NDF);
    bindSum("rMax_hit", &sum_rMax_hit);
    bindSum("majorityParticleId", &sum_majId);
    bindSum("nMajorityHits", &sum_nMajHits);
    bindSum("hasFittedParams", &sum_hasFit);
    bindSum("eQOP_fit", &sum_eQOP_fit);
    bindSum("t_p", &sum_t_p);
    bindSum("t_charge", &sum_t_charge);
    bindSum("t_vz", &sum_t_vz);

    bindSum("siHitStation", &sum_siHitStation, false);
    bindSum("siHitPlane", &sum_siHitPlane, false);
    bindSum("siHitSensor", &sum_siHitSensor, false);
    bindSum("siHitParticleId", &sum_siHitPid, false);
    bindSum("siHitParticleIsFiducial", &sum_siHitFid, false);
    bindSum("siHitParticleP", &sum_siHitP, false);
    bindSum("siHitLocX", &sum_siHitLocX, false);
    bindSum("siHitLocY", &sum_siHitLocY, false);

    const bool hasMeasDetails =
        bindSum("measurementIndex", &sum_measIdx, false) &&
        bindSum("measurementParticleId", &sum_measPid, false) &&
        bindSum("measurementNumParticles", &sum_measNPart, false) &&
        bindSum("measurementLocX", &sum_measLocX, false);

    // --- Bind seed branches (strictly skipping buggy t_p & t_pT!) ---
    std::vector<uint64_t>* seed_truth_bc = nullptr;
    std::vector<float>* seed_truth_p = nullptr;
    std::vector<float>* seed_truth_prod_z = nullptr;
    std::vector<double>* seed_truth_st1_x = nullptr;
    std::vector<double>* seed_truth_st1_y = nullptr;
    std::vector<uint64_t>* seed_majId = nullptr;
    std::vector<double>* seed_truthHitRatio = nullptr;
    std::vector<float>* seed_track_qop = nullptr;
    std::vector<float>* seed_track_q = nullptr;
    std::vector<float>* seed_t_qop = nullptr;
    if (tSeed) {
      tSeed->SetBranchStatus("*", 0);
      // Explicit RootSeedWriteTool bug guard: NEVER enable t_p or t_pT!
      if (tSeed->GetBranch("t_p")) tSeed->SetBranchStatus("t_p", 0);
      if (tSeed->GetBranch("t_pT")) tSeed->SetBranchStatus("t_pT", 0);
      auto bindSeed = [&](const char* name, void* ptr) {
        if (tSeed->GetBranch(name)) {
          tSeed->SetBranchStatus(name, 1);
          tSeed->SetBranchAddress(name, ptr);
        }
      };
      bindSeed("truth_barcode", &seed_truth_bc);
      bindSeed("truth_p", &seed_truth_p);
      bindSeed("truth_prod_z", &seed_truth_prod_z);
      bindSeed("truth_st1_x", &seed_truth_st1_x);
      bindSeed("truth_st1_y", &seed_truth_st1_y);
      bindSeed("majorityParticleId", &seed_majId);
      bindSeed("t_truthHitRatio", &seed_truthHitRatio);
      bindSeed("track_QoverP", &seed_track_qop);
      bindSeed("track_charge", &seed_track_q);
      bindSeed("t_QoverP", &seed_t_qop);
    }

    // --- Bind states branches ---
    tSta->SetBranchStatus("*", 0);
    auto bindSta = [&](const char* name, void* ptr) {
      if (!tSta->GetBranch(name)) throw std::runtime_error(std::string("Missing states branch: ") + name);
      tSta->SetBranchStatus(name, 1);
      tSta->SetBranchAddress(name, ptr);
    };

    uint32_t sta_event_nr = 0;
    uint32_t sta_track_nr = 0;
    unsigned int sta_nMeas = 0;
    double sta_chi2Sum = 0.0;
    unsigned int sta_NDF = 0;
    double sta_rMax_smt = 0.0;
    int sta_majId = 0;

    std::vector<int>* sta_station = nullptr;
    std::vector<int>* sta_layer = nullptr;
    std::vector<int>* sta_side = nullptr;
    std::vector<int>* sta_index_hit = nullptr;
    std::vector<float>* sta_lx_hit = nullptr;
    std::vector<float>* sta_res_x_hit = nullptr;
    std::vector<float>* sta_pull_x_hit = nullptr;

    std::vector<float>* sta_t_eLOC0 = nullptr;
    std::vector<float>* sta_t_eLOC1 = nullptr;
    std::vector<float>* sta_t_ePHI = nullptr;
    std::vector<float>* sta_t_eTHETA = nullptr;
    std::vector<float>* sta_t_eQOP = nullptr;

    std::array<std::vector<bool>*, 3> sta_has = {nullptr, nullptr, nullptr};
    std::array<std::vector<float>*, 3> sta_loc0 = {nullptr, nullptr, nullptr};
    std::array<std::vector<float>*, 3> sta_loc1 = {nullptr, nullptr, nullptr};
    std::array<std::vector<float>*, 3> sta_phi = {nullptr, nullptr, nullptr};
    std::array<std::vector<float>*, 3> sta_theta = {nullptr, nullptr, nullptr};
    std::array<std::vector<float>*, 3> sta_qop = {nullptr, nullptr, nullptr};
    std::array<std::vector<float>*, 3> sta_err_qop = {nullptr, nullptr, nullptr};

    bindSta("event_nr", &sta_event_nr);
    bindSta("track_nr", &sta_track_nr);
    bindSta("nMeasurements", &sta_nMeas);
    bindSta("chi2Sum", &sta_chi2Sum);
    bindSta("NDF", &sta_NDF);
    bindSta("rMax_smt", &sta_rMax_smt);
    bindSta("majorityParticleId", &sta_majId);
    bindSta("station", &sta_station);
    bindSta("layer", &sta_layer);
    bindSta("side", &sta_side);
    bindSta("index_hit", &sta_index_hit);
    bindSta("l_x_hit", &sta_lx_hit);
    bindSta("res_x_hit", &sta_res_x_hit);
    bindSta("pull_x_hit", &sta_pull_x_hit);
    bindSta("t_eLOC0", &sta_t_eLOC0);
    bindSta("t_eLOC1", &sta_t_eLOC1);
    bindSta("t_ePHI", &sta_t_ePHI);
    bindSta("t_eTHETA", &sta_t_eTHETA);
    bindSta("t_eQOP", &sta_t_eQOP);

    const std::array<const char*, 3> hasNames = {"predicted", "filtered", "smoothed"};
    const std::array<const char*, 3> sfx = {"prt", "flt", "smt"};
    for (int k = 0; k < 3; ++k) {
      bindSta(hasNames[k], &sta_has[k]);
      bindSta((std::string("eLOC0_") + sfx[k]).c_str(), &sta_loc0[k]);
      bindSta((std::string("eLOC1_") + sfx[k]).c_str(), &sta_loc1[k]);
      bindSta((std::string("ePHI_") + sfx[k]).c_str(), &sta_phi[k]);
      bindSta((std::string("eTHETA_") + sfx[k]).c_str(), &sta_theta[k]);
      bindSta((std::string("eQOP_") + sfx[k]).c_str(), &sta_qop[k]);
      bindSta((std::string("err_eQOP_") + sfx[k]).c_str(), &sta_err_qop[k]);
    }

    // --- Optional compact forensic output ROOT ---
    std::unique_ptr<TFile> fOut;
    TTree* tOut = nullptr;

    int64_t out_source_entry = 0;
    uint32_t out_event_nr = 0;
    uint32_t out_track_nr = 0;
    int32_t out_seed_nr = -1;
    int32_t out_maj_bc = 0;
    uint8_t out_is_good95 = 0;
    uint8_t out_pass_macro = 0;
    int32_t out_n_meas = 0;
    float out_chi2_ndof = kNaN;
    float out_rmax_smt = kNaN;
    float out_p_prod = kNaN;
    float out_p_preS2 = kNaN;
    float out_p_S3 = kNaN;
    int8_t out_q_true = 0;
    int8_t out_q_reco = 0;
    float out_p_fit = kNaN;
    float out_p_seed = kNaN;
    int8_t out_q_seed = 0;
    float out_seed_purity = kNaN;
    float out_z_vtx = kNaN;
    float out_dR_s1 = kNaN;
    float out_dy_s1 = kNaN;
    int32_t out_n_wrong_all = 0;
    int32_t out_n_wrong_s1 = 0;
    int32_t out_n_wrong_s2 = 0;
    int32_t out_n_wrong_s3 = 0;
    int32_t out_n_shared_s2 = 0;
    uint8_t out_is_anom_s2 = 0;
    uint8_t out_is_ctrl_s2 = 0;
    float out_rp_s2l0_s0_prt = kNaN;
    float out_rp_s2l0_s0_flt = kNaN;
    float out_rp_s2l0_s1_prt = kNaN;
    float out_rp_s2l0_s1_flt = kNaN;
    float out_rp_s1l0_smt = kNaN;
    float out_rp_s2l0_smt = kNaN;
    float out_rp_s3l2_smt = kNaN;
    float out_eps_s2l0_s0_flt = kNaN;
    float out_eps_s2l0_s1_flt = kNaN;
    float out_max_pull_s2 = kNaN;
    float out_max_du_s2 = kNaN;
    float out_max_dqop_s2 = kNaN;

    // Full 18-wafer forensic tree (only written for anomalous + matched control candidates!)
    TTree* tDet = nullptr;
    float det_rp_prt[kNWafers];
    float det_rp_flt[kNWafers];
    float det_rp_smt[kNWafers];
    float det_eps_flt[kNWafers];
    float det_eps_smt[kNWafers];
    float det_res_loc0_flt[kNWafers];
    float det_res_ty_flt[kNWafers];
    float det_pull_x[kNWafers];
    float det_du_mm[kNWafers];
    float det_dqop_upd[kNWafers];
    int8_t det_wrong[kNWafers];
    int8_t det_npart[kNWafers];
    int32_t det_hit_bc[kNWafers];

    if (!cfg.output_root.empty()) {
      fOut.reset(TFile::Open(cfg.output_root.c_str(), "RECREATE"));
      if (!fOut || fOut->IsZombie()) throw std::runtime_error("Failed to create output ROOT: " + cfg.output_root);
      fOut->SetCompressionAlgorithm(ROOT::RCompressionSetting::EAlgorithm::kZSTD);
      fOut->SetCompressionLevel(5);

      tOut = new TTree("s2_tracks", "Compact per-track Station-2 summary");
      tOut->Branch("source_entry", &out_source_entry, "source_entry/L");
      tOut->Branch("event_nr", &out_event_nr, "event_nr/i");
      tOut->Branch("track_nr", &out_track_nr, "track_nr/i");
      tOut->Branch("seed_nr", &out_seed_nr, "seed_nr/I");
      tOut->Branch("maj_bc", &out_maj_bc, "maj_bc/I");
      tOut->Branch("is_good95", &out_is_good95, "is_good95/b");
      tOut->Branch("pass_macro", &out_pass_macro, "pass_macro/b");
      tOut->Branch("n_meas", &out_n_meas, "n_meas/I");
      tOut->Branch("chi2_ndof", &out_chi2_ndof, "chi2_ndof/F");
      tOut->Branch("rmax_smt", &out_rmax_smt, "rmax_smt/F");
      tOut->Branch("p_prod", &out_p_prod, "p_prod/F");
      tOut->Branch("p_preS2", &out_p_preS2, "p_preS2/F");
      tOut->Branch("p_S3", &out_p_S3, "p_S3/F");
      tOut->Branch("q_true", &out_q_true, "q_true/B");
      tOut->Branch("q_reco", &out_q_reco, "q_reco/B");
      tOut->Branch("p_fit", &out_p_fit, "p_fit/F");
      tOut->Branch("p_seed", &out_p_seed, "p_seed/F");
      tOut->Branch("q_seed", &out_q_seed, "q_seed/B");
      tOut->Branch("seed_purity", &out_seed_purity, "seed_purity/F");
      tOut->Branch("z_vtx", &out_z_vtx, "z_vtx/F");
      tOut->Branch("dR_s1", &out_dR_s1, "dR_s1/F");
      tOut->Branch("dy_s1", &out_dy_s1, "dy_s1/F");
      tOut->Branch("n_wrong_all", &out_n_wrong_all, "n_wrong_all/I");
      tOut->Branch("n_wrong_s1", &out_n_wrong_s1, "n_wrong_s1/I");
      tOut->Branch("n_wrong_s2", &out_n_wrong_s2, "n_wrong_s2/I");
      tOut->Branch("n_wrong_s3", &out_n_wrong_s3, "n_wrong_s3/I");
      tOut->Branch("n_shared_s2", &out_n_shared_s2, "n_shared_s2/I");
      tOut->Branch("is_anom_s2", &out_is_anom_s2, "is_anom_s2/b");
      tOut->Branch("is_ctrl_s2", &out_is_ctrl_s2, "is_ctrl_s2/b");
      tOut->Branch("rp_s2l0_s0_prt", &out_rp_s2l0_s0_prt, "rp_s2l0_s0_prt/F");
      tOut->Branch("rp_s2l0_s0_flt", &out_rp_s2l0_s0_flt, "rp_s2l0_s0_flt/F");
      tOut->Branch("rp_s2l0_s1_prt", &out_rp_s2l0_s1_prt, "rp_s2l0_s1_prt/F");
      tOut->Branch("rp_s2l0_s1_flt", &out_rp_s2l0_s1_flt, "rp_s2l0_s1_flt/F");
      tOut->Branch("rp_s1l0_smt", &out_rp_s1l0_smt, "rp_s1l0_smt/F");
      tOut->Branch("rp_s2l0_smt", &out_rp_s2l0_smt, "rp_s2l0_smt/F");
      tOut->Branch("rp_s3l2_smt", &out_rp_s3l2_smt, "rp_s3l2_smt/F");
      tOut->Branch("eps_s2l0_s0_flt", &out_eps_s2l0_s0_flt, "eps_s2l0_s0_flt/F");
      tOut->Branch("eps_s2l0_s1_flt", &out_eps_s2l0_s1_flt, "eps_s2l0_s1_flt/F");
      tOut->Branch("max_pull_s2", &out_max_pull_s2, "max_pull_s2/F");
      tOut->Branch("max_du_s2", &out_max_du_s2, "max_du_s2/F");
      tOut->Branch("max_dqop_s2", &out_max_dqop_s2, "max_dqop_s2/F");

      tDet = new TTree("s2_forensics_18w", "Detailed 18-wafer states for anomalous & control tracks");
      tDet->Branch("source_entry", &out_source_entry, "source_entry/L");
      tDet->Branch("event_nr", &out_event_nr, "event_nr/i");
      tDet->Branch("track_nr", &out_track_nr, "track_nr/i");
      tDet->Branch("maj_bc", &out_maj_bc, "maj_bc/I");
      tDet->Branch("is_anom_s2", &out_is_anom_s2, "is_anom_s2/b");
      tDet->Branch("is_ctrl_s2", &out_is_ctrl_s2, "is_ctrl_s2/b");
      tDet->Branch("p_prod", &out_p_prod, "p_prod/F");
      tDet->Branch("p_preS2", &out_p_preS2, "p_preS2/F");
      tDet->Branch("p_seed", &out_p_seed, "p_seed/F");
      tDet->Branch("seed_purity", &out_seed_purity, "seed_purity/F");
      tDet->Branch("z_vtx", &out_z_vtx, "z_vtx/F");
      tDet->Branch("dR_s1", &out_dR_s1, "dR_s1/F");
      tDet->Branch("dy_s1", &out_dy_s1, "dy_s1/F");
      tDet->Branch("n_wrong_s1", &out_n_wrong_s1, "n_wrong_s1/I");
      tDet->Branch("n_wrong_s2", &out_n_wrong_s2, "n_wrong_s2/I");
      tDet->Branch("n_wrong_s3", &out_n_wrong_s3, "n_wrong_s3/I");
      tDet->Branch("rp_prt", det_rp_prt, "rp_prt[18]/F");
      tDet->Branch("rp_flt", det_rp_flt, "rp_flt[18]/F");
      tDet->Branch("rp_smt", det_rp_smt, "rp_smt[18]/F");
      tDet->Branch("eps_flt", det_eps_flt, "eps_flt[18]/F");
      tDet->Branch("eps_smt", det_eps_smt, "eps_smt[18]/F");
      tDet->Branch("res_loc0_flt", det_res_loc0_flt, "res_loc0_flt[18]/F");
      tDet->Branch("res_ty_flt", det_res_ty_flt, "res_ty_flt[18]/F");
      tDet->Branch("pull_x", det_pull_x, "pull_x[18]/F");
      tDet->Branch("du_mm", det_du_mm, "du_mm[18]/F");
      tDet->Branch("dqop_upd", det_dqop_upd, "dqop_upd[18]/F");
      tDet->Branch("wrong", det_wrong, "wrong[18]/B");
      tDet->Branch("npart", det_npart, "npart[18]/B");
      tDet->Branch("hit_bc", det_hit_bc, "hit_bc[18]/I");
    }

    // --- Accumulators ---
    std::array<WaferAccum, kNWafers> wafers;
    std::array<std::array<Hist1D, 3>, kNLayers> layer9_prod;
    std::array<std::array<Hist1D, 3>, kNLayers> layer9_local;
    for (int l = 0; l < kNLayers; ++l) {
      for (int k = 0; k < 3; ++k) {
        layer9_prod[l][k] = Hist1D(-1.2, 1.2, 100);
        layer9_local[l][k] = Hist1D(-1.2, 1.2, 100);
      }
    }

    int64_t n_fid_total = 0;
    int64_t n_fid_reco_good95 = 0;
    int64_t n_events_fid2 = 0;
    int64_t n_events_good2 = 0;
    int64_t n_events_os2 = 0;
    int64_t n_tracks_all = 0;
    int64_t n_tracks_good95 = 0;
    int64_t n_tracks_macro = 0;
    int64_t n_pure_seeds = 0;
    int64_t n_mixed_seeds = 0;
    int64_t n_anom_s2 = 0;
    int64_t n_ctrl_s2 = 0;
    int64_t n_ctrl_written = 0;
    int64_t n_charge_denom = 0;
    int64_t n_charge_misid = 0;
    int64_t n_half_tail_fit = 0;

    int64_t staEntry = 0;
    const int64_t nStaEntries = tSta->GetEntries();

    for (int64_t ievt = 0; ievt < nEvents; ++ievt) {
      tSum->GetEntry(ievt);
      if (tSeed) tSeed->GetEntry(ievt);

      const int64_t srcEntry = cfg.skip_events + ievt;
      const size_t nTrk = sum_track_nr ? sum_track_nr->size() : 0;

      // Fiducial truth particles & pair separation from seeds.root (or siHit fallback)
      std::map<int, double> fidProdP;
      std::map<int, double> fidProdZ;
      std::vector<std::tuple<int, double, double>> st1Coords;
      if (tSeed && seed_truth_bc) {
        for (size_t i = 0; i < seed_truth_bc->size(); ++i) {
          const int cbc = canonicalBarcode((*seed_truth_bc)[i]);
          if (cbc <= 0) continue;
          if (fidProdP.find(cbc) == fidProdP.end()) {
            const double pGeV = (seed_truth_p && i < seed_truth_p->size()) ? (*seed_truth_p)[i] * kMeV2GeV : kNaN;
            const double zmm = (seed_truth_prod_z && i < seed_truth_prod_z->size()) ? (*seed_truth_prod_z)[i] : kNaN;
            fidProdP[cbc] = pGeV;
            fidProdZ[cbc] = zmm;
            if (seed_truth_st1_x && seed_truth_st1_y && i < seed_truth_st1_x->size() && i < seed_truth_st1_y->size()) {
              st1Coords.emplace_back(cbc, (*seed_truth_st1_x)[i], (*seed_truth_st1_y)[i]);
            }
          }
        }
      } else if (sum_siHitPid && sum_siHitFid) {
        for (size_t i = 0; i < sum_siHitPid->size(); ++i) {
          if (i < sum_siHitFid->size() && (*sum_siHitFid)[i] == 1) {
            const int cbc = canonicalBarcode((*sum_siHitPid)[i]);
            if (cbc > 0 && fidProdP.find(cbc) == fidProdP.end()) {
              fidProdP[cbc] = (sum_siHitP && i < sum_siHitP->size()) ? (*sum_siHitP)[i] * kMeV2GeV : kNaN;
            }
          }
        }
      }

      n_fid_total += static_cast<int64_t>(fidProdP.size());
      if (fidProdP.size() >= 2) ++n_events_fid2;

      double evt_dR_s1 = kNaN;
      double evt_dy_s1 = kNaN;
      if (st1Coords.size() >= 2) {
        const double dx = std::get<1>(st1Coords[0]) - std::get<1>(st1Coords[1]);
        const double dy = std::get<2>(st1Coords[0]) - std::get<2>(st1Coords[1]);
        evt_dR_s1 = std::hypot(dx, dy);
        evt_dy_s1 = std::abs(dy);
      }

      // Per-event SiHit lookup: (cbc, wafer18) -> vector of locX, and per-station min discrete momentum
      std::map<std::pair<int, int>, std::vector<double>> siHitLocXMap;
      std::map<int, double> minPSt2;
      std::map<int, double> minPSt3;
      std::map<int, double> maxPSt1;
      if (sum_siHitStation && sum_siHitPlane && sum_siHitSensor && sum_siHitPid) {
        const size_t nSi = sum_siHitStation->size();
        for (size_t i = 0; i < nSi; ++i) {
          const int cbc = canonicalBarcode((*sum_siHitPid)[i]);
          if (cbc <= 0) continue;
          const int st = (*sum_siHitStation)[i];
          const int pl = (*sum_siHitPlane)[i];
          const int sn = (*sum_siHitSensor)[i];
          const int w = wafer18Index(st, pl, sn);
          if (w >= 0 && sum_siHitLocY && i < sum_siHitLocY->size()) {
            // Note: in FaserSiHit, localPos.y() is ACTS eBoundLoc0 (strip precision coord),
            // matching RootTrajectoryStatesWriterTool.cxx:407: truthLocal += Vector2(localPos.y(), localPos.z()).
            siHitLocXMap[{cbc, w}].push_back((*sum_siHitLocY)[i]);
          }
          if (sum_siHitP && i < sum_siHitP->size() && std::isfinite((*sum_siHitP)[i]) && (*sum_siHitP)[i] > 0) {
            const double pGeV = (*sum_siHitP)[i] * kMeV2GeV;
            if (st == 1) {
              auto it = maxPSt1.find(cbc);
              if (it == maxPSt1.end() || pGeV > it->second) maxPSt1[cbc] = pGeV;
            } else if (st == 2) {
              auto it = minPSt2.find(cbc);
              if (it == minPSt2.end() || pGeV < it->second) minPSt2[cbc] = pGeV;
            } else if (st == 3) {
              auto it = minPSt3.find(cbc);
              if (it == minPSt3.end() || pGeV < it->second) minPSt3[cbc] = pGeV;
            }
          }
        }
      }

      // Count seed purity stats once per event
      if (tSeed && seed_truthHitRatio) {
        for (double ratio : *seed_truthHitRatio) {
          if (std::isfinite(ratio) && ratio >= 0.85) ++n_pure_seeds;
          else ++n_mixed_seeds;
        }
      }

      std::map<int, int> matchedFidGood95;
      std::vector<int> goodCharges;

      for (size_t itrk = 0; itrk < nTrk; ++itrk) {
        if (staEntry >= nStaEntries) {
          throw std::runtime_error("states.root ran out of entries before summary.root finished!");
        }
        tSta->GetEntry(staEntry++);
        if (sta_event_nr != sum_event_nr || sta_track_nr != (*sum_track_nr)[itrk]) {
          throw std::runtime_error(
              "Track alignment mismatch between summary and states at entry " +
              std::to_string(ievt) + ": sum=(" + std::to_string(sum_event_nr) + "," +
              std::to_string((*sum_track_nr)[itrk]) + ") vs sta=(" +
              std::to_string(sta_event_nr) + "," + std::to_string(sta_track_nr) + ")");
        }
        ++n_tracks_all;

        auto getSum = [&](const auto* vec, size_t idx, auto def) {
          using T = decltype(def);
          return (vec && idx < vec->size()) ? static_cast<T>((*vec)[idx]) : def;
        };

        const int maj_cbc = canonicalBarcode(getSum(sum_majId, itrk, int64_t{0}));
        const int nMeas = getSum(sum_nMeas, itrk, 0);
        const int nMaj = getSum(sum_nMajHits, itrk, 0);
        const double purity = (nMeas > 0) ? (static_cast<double>(nMaj) / static_cast<double>(nMeas)) : 0.0;
        const int ndf = getSum(sum_NDF, itrk, 0);
        const double chi2_sum = getSum(sum_chi2Sum, itrk, kNaN);
        const double chi2_ndof = (ndf > 0 && std::isfinite(chi2_sum)) ? (chi2_sum / ndf) : kNaN;
        const double rmax_hit = getSum(sum_rMax_hit, itrk, kNaN);
        const bool has_fit = getSum(sum_hasFit, itrk, false);
        const bool is_good95 = has_fit && (nMeas >= 12) && (ndf >= 1) && std::isfinite(chi2_ndof) &&
                               (chi2_ndof < 25.0) && std::isfinite(rmax_hit) && (rmax_hit < 95.0);
        const bool pass_macro = (sta_NDF > 9) && std::isfinite(sta_chi2Sum) &&
                                ((sta_chi2Sum / static_cast<double>(sta_NDF)) < 20.0) &&
                                std::isfinite(sta_rMax_smt) && (sta_rMax_smt < 90.0);

        if (is_good95) {
          ++n_tracks_good95;
          const double qop_fit = getSum(sum_eQOP_fit, itrk, kNaN);
          const int q_reco = (std::isfinite(qop_fit) && qop_fit != 0.0) ? (qop_fit > 0.0 ? 1 : -1) : 0;
          if (q_reco != 0) goodCharges.push_back(q_reco);
          if (maj_cbc > 0 && purity >= 0.70 && fidProdP.count(maj_cbc)) {
            matchedFidGood95[maj_cbc] = 1;
            const int q_true = getSum(sum_t_charge, itrk, 0);
            if (q_true != 0 && q_reco != 0) {
              ++n_charge_denom;
              if (q_reco != q_true) ++n_charge_misid;
            }
            const double p_fit = (std::isfinite(qop_fit) && std::abs(qop_fit) > 1e-12) ? (1.0 / std::abs(qop_fit)) : kNaN;
            const double p_true = getSum(sum_t_p, itrk, kNaN);
            if (std::isfinite(p_fit) && std::isfinite(p_true) && p_true > 0 && (p_fit / p_true) < 0.5) {
              ++n_half_tail_fit;
            }
          }
        }
        if (pass_macro) ++n_tracks_macro;

        // Build per-hit measurement SDO lookup for this track
        std::unordered_map<int, std::tuple<int, int, double>> measByIdx;
        if (hasMeasDetails && itrk < sum_measIdx->size()) {
          const auto& idxV = (*sum_measIdx)[itrk];
          const auto& pidV = (*sum_measPid)[itrk];
          const auto& npV = (*sum_measNPart)[itrk];
          const auto& lxV = (*sum_measLocX)[itrk];
          for (size_t m = 0; m < idxV.size(); ++m) {
            const int h_cbc = (m < pidV.size()) ? canonicalBarcode(static_cast<int64_t>(pidV[m])) : 0;
            const int h_np = (m < npV.size()) ? static_cast<int>(npV[m]) : 0;
            const double h_lx = (m < lxV.size()) ? lxV[m] : kNaN;
            measByIdx[idxV[m]] = std::make_tuple(h_cbc, h_np, h_lx);
          }
        }

        // Seed info for this track
        int seed_nr = -1;
        float p_seed = kNaN;
        int8_t q_seed = 0;
        float seed_pur = kNaN;
        if (sum_seed_nr && itrk < sum_seed_nr->size()) {
          uint32_t snr = (*sum_seed_nr)[itrk];
          if (snr < 1000000U) {
            seed_nr = static_cast<int>(snr);
            if (tSeed && seed_track_qop && snr < seed_track_qop->size()) {
              float sqop = (*seed_track_qop)[snr];
              if (std::isfinite(sqop) && std::abs(sqop) > 1e-12f) {
                p_seed = 1.0f / std::abs(sqop);
              }
            }
            if (tSeed && seed_track_q && snr < seed_track_q->size()) {
              q_seed = static_cast<int8_t>(std::lround((*seed_track_q)[snr]));
            }
            if (tSeed && seed_truthHitRatio && snr < seed_truthHitRatio->size()) {
              seed_pur = static_cast<float>((*seed_truthHitRatio)[snr]);
            }
          }
        }

        double p_prod_trk = getSum(sum_t_p, itrk, kNaN);
        if ((!std::isfinite(p_prod_trk) || p_prod_trk <= 0) && fidProdP.count(maj_cbc)) {
          p_prod_trk = fidProdP[maj_cbc];
        }
        double p_preS2 = minPSt2.count(maj_cbc) ? minPSt2[maj_cbc] : p_prod_trk;
        double p_S3 = minPSt3.count(maj_cbc) ? minPSt3[maj_cbc] : p_preS2;
        const bool is_brem_preS2 = (std::isfinite(p_prod_trk) && p_prod_trk > 0 && std::isfinite(p_preS2) &&
                                    (p_preS2 / p_prod_trk) < 0.95);
        const bool is_pure_seed = std::isfinite(seed_pur) && (seed_pur >= 0.85f);

        // Organize states into 18 wafers (forward order 0..17)
        struct StateView {
          bool present = false;
          int idx_hit = -1;
          int hit_cbc = 0;
          int hit_npart = 0;
          bool is_wrong = false;
          float pull_x = kNaN;
          float du_mm = kNaN;
          float t_qop_GeVinv = kNaN;
          float t_loc0 = kNaN;
          float t_loc1 = kNaN;
          float t_tx = kNaN;
          float t_ty = kNaN;
          std::array<bool, 3> has = {false, false, false};
          std::array<float, 3> qop = {kNaN, kNaN, kNaN};
          std::array<float, 3> loc0 = {kNaN, kNaN, kNaN};
          std::array<float, 3> loc1 = {kNaN, kNaN, kNaN};
          std::array<float, 3> tx = {kNaN, kNaN, kNaN};
          std::array<float, 3> ty = {kNaN, kNaN, kNaN};
        };
        std::array<StateView, kNWafers> sw;

        const size_t nS = sta_station->size();
        int n_wrong_all = 0, n_wrong_s1 = 0, n_wrong_s2 = 0, n_wrong_s3 = 0, n_shared_s2 = 0;
        float max_pull_s2 = 0.0f, max_du_s2 = 0.0f, max_dqop_s2 = 0.0f;

        for (size_t s = 0; s < nS; ++s) {
          const int st = (*sta_station)[s];
          const int lay = (*sta_layer)[s];
          const int side = (*sta_side)[s];
          const int w = wafer18Index(st, lay, side);
          if (w < 0) continue;

          StateView& v = sw[w];
          v.present = true;
          v.idx_hit = (*sta_index_hit)[s];
          v.pull_x = (*sta_pull_x_hit)[s];

          // Truth q/p at sensor (t_eQOP is in 1/MeV -> multiply by 1000 for 1/GeV!)
          const double tq_mev = (*sta_t_eQOP)[s];
          v.t_qop_GeVinv = std::isfinite(tq_mev) ? static_cast<float>(tq_mev * 1000.0) : kNaN;
          v.t_loc0 = (*sta_t_eLOC0)[s];
          v.t_loc1 = (*sta_t_eLOC1)[s];
          double ttx = kNaN, tty = kNaN;
          actsAnglesToFaserSlopes((*sta_t_ePHI)[s], (*sta_t_eTHETA)[s], cfg.geometry_rotation, ttx, tty);
          v.t_tx = static_cast<float>(ttx);
          v.t_ty = static_cast<float>(tty);

          auto mit = measByIdx.find(v.idx_hit);
          if (mit != measByIdx.end()) {
            v.hit_cbc = std::get<0>(mit->second);
            v.hit_npart = std::get<1>(mit->second);
            // Wrong hit = cluster primary contributor is not the track's majority particle
            // (and if cluster has >1 particle, track may be seeing merged/companion charge)
            if (maj_cbc > 0 && v.hit_cbc != maj_cbc) {
              v.is_wrong = true;
            }
          }

          // Compute signed du = u_cluster - u_true_hit on this wafer
          const double lx_hit = (*sta_lx_hit)[s];
          if (std::isfinite(lx_hit) && std::isfinite(v.t_loc0)) {
            v.du_mm = static_cast<float>(lx_hit - v.t_loc0);
          } else if (std::isfinite(lx_hit) && maj_cbc > 0) {
            auto sit = siHitLocXMap.find({maj_cbc, w});
            if (sit != siHitLocXMap.end() && !sit->second.empty()) {
              double best_du = sit->second[0] - lx_hit;
              for (double u_true : sit->second) {
                if (std::abs(lx_hit - u_true) < std::abs(best_du)) best_du = lx_hit - u_true;
              }
              v.du_mm = static_cast<float>(best_du);
            }
          }

          for (int k = 0; k < 3; ++k) {
            const bool h = (s < sta_has[k]->size()) ? (*sta_has[k])[s] : false;
            v.has[k] = h;
            if (h) {
              v.qop[k] = (*sta_qop[k])[s];
              v.loc0[k] = (*sta_loc0[k])[s];
              v.loc1[k] = (*sta_loc1[k])[s];
              double rtx = kNaN, rty = kNaN;
              actsAnglesToFaserSlopes((*sta_phi[k])[s], (*sta_theta[k])[s], cfg.geometry_rotation, rtx, rty);
              v.tx[k] = static_cast<float>(rtx);
              v.ty[k] = static_cast<float>(rty);
            }
          }

          if (v.is_wrong) {
            ++n_wrong_all;
            if (st == 1) ++n_wrong_s1;
            else if (st == 2) ++n_wrong_s2;
            else if (st == 3) ++n_wrong_s3;
          }
          if (st == 2) {
            if (v.hit_npart > 1) ++n_shared_s2;
            if (std::isfinite(v.pull_x) && std::abs(v.pull_x) > max_pull_s2) max_pull_s2 = std::abs(v.pull_x);
            if (std::isfinite(v.du_mm) && std::abs(v.du_mm) > max_du_s2) max_du_s2 = std::abs(v.du_mm);
            if (v.has[0] && v.has[1] && std::isfinite(v.t_qop_GeVinv) && std::abs(v.t_qop_GeVinv) > 1e-12f) {
              float dj = std::abs(v.qop[1] - v.qop[0]) / std::abs(v.t_qop_GeVinv);
              if (dj > max_dqop_s2) max_dqop_s2 = dj;
            }
          }
        }

        // Helper for r_p at wafer w, stage k (0=P, 1=F, 2=S)
        auto getRP = [&](int w, int k) -> float {
          const auto& v = sw[w];
          if (!v.present || !v.has[k]) return kNaN;
          if (!std::isfinite(v.qop[k]) || std::abs(v.qop[k]) < 1e-12f) return kNaN;
          if (!std::isfinite(v.t_qop_GeVinv) || std::abs(v.t_qop_GeVinv) < 1e-12f) return kNaN;
          return std::abs(v.t_qop_GeVinv / v.qop[k]) - 1.0f;
        };
        auto getEps = [&](int w, int k) -> float {
          const auto& v = sw[w];
          if (!v.present || !v.has[k]) return kNaN;
          if (!std::isfinite(v.qop[k]) || !std::isfinite(v.t_qop_GeVinv) || std::abs(v.t_qop_GeVinv) < 1e-12f) return kNaN;
          return (v.qop[k] / v.t_qop_GeVinv) - 1.0f;
        };

        // Determine anomalous S2 vs control S2 classification (Part B)
        const float rp_s2l0_s0_flt = getRP(6, 1);
        const float rp_s2l0_s1_flt = getRP(7, 1);
        const float rp_s2l0_best = std::isfinite(rp_s2l0_s0_flt) ? rp_s2l0_s0_flt : rp_s2l0_s1_flt;
        const float rp_seed = (std::isfinite(p_seed) && std::isfinite(p_prod_trk) && p_prod_trk > 0)
                                  ? static_cast<float>(p_seed / p_prod_trk - 1.0)
                                  : kNaN;
        const bool clean_seed = std::isfinite(rp_seed) && (std::abs(rp_seed) < 0.15f);
        const bool is_anom_s2 = pass_macro && clean_seed && std::isfinite(rp_s2l0_best) && (rp_s2l0_best < -0.5f);
        const bool is_ctrl_s2 = pass_macro && clean_seed && std::isfinite(rp_s2l0_best) && (std::abs(rp_s2l0_best) < 0.10f);
        if (is_anom_s2) ++n_anom_s2;
        if (is_ctrl_s2) ++n_ctrl_s2;

        // Fill 9-layer & 18-wafer histograms for macro-cut tracks (matching test_pResolution!)
        if (pass_macro) {
          for (int w = 0; w < kNWafers; ++w) {
            const auto& v = sw[w];
            if (!v.present) continue;
            const int l9 = w / 2;
            auto& wa = wafers[w];
            ++wa.n_meas;
            if (v.is_wrong) ++wa.n_wrong_hit;
            if (v.hit_npart > 1) ++wa.n_shared_hit;
            if (is_anom_s2) {
              ++wa.n_meas_anom;
              if (v.is_wrong) ++wa.n_wrong_anom;
            }
            if (is_ctrl_s2) {
              ++wa.n_meas_ctrl;
              if (v.is_wrong) ++wa.n_wrong_ctrl;
            }
            wa.pull_x.fill(v.pull_x);
            wa.du_truth.fill(v.du_mm);

            // Local discrete truth p at this station (p_prod at S1, p_preS2 at S2, p_S3 at S3)
            const int st = w / 6 + 1;
            const double p_loc_ref = (st == 1) ? p_prod_trk : ((st == 2) ? p_preS2 : p_S3);

            if (v.has[0] && v.has[1] && std::isfinite(v.t_qop_GeVinv) && std::abs(v.t_qop_GeVinv) > 1e-12f) {
              wa.dqop_update.fill((v.qop[1] - v.qop[0]) / std::abs(v.t_qop_GeVinv));
            }

            for (int k = 0; k < 3; ++k) {
              if (!v.has[k]) continue;
              const double qop_r = v.qop[k];
              const double tq = v.t_qop_GeVinv;
              double rp = kNaN;
              double eps = kNaN;
              double dq_s = kNaN;
              if (std::isfinite(qop_r) && std::abs(qop_r) > 1e-12 && std::isfinite(tq) && std::abs(tq) > 1e-12) {
                rp = std::abs(tq / qop_r) - 1.0;
                eps = (qop_r / tq) - 1.0;
                dq_s = (qop_r - tq) / std::abs(tq);
              }
              double rp_loc = kNaN;
              if (std::isfinite(qop_r) && std::abs(qop_r) > 1e-12 && std::isfinite(p_loc_ref) && p_loc_ref > 0) {
                rp_loc = (1.0 / std::abs(qop_r)) / p_loc_ref - 1.0;
              }
              layer9_prod[l9][k].fill(rp);
              layer9_local[l9][k].fill(rp_loc);
              wa.rp_prod[k].fill(rp);
              wa.rp_local[k].fill(rp_loc);
              wa.eps_qop[k].fill(eps);
              wa.dqop_signed[k].fill(dq_s);
              wa.mom_rp_prod[k].add(rp);
              wa.mom_eps_qop[k].add(eps);

              if (std::isfinite(v.loc0[k]) && std::isfinite(v.t_loc0)) wa.res_loc0[k].fill(v.loc0[k] - v.t_loc0);
              if (std::isfinite(v.loc1[k]) && std::isfinite(v.t_loc1)) wa.res_loc1[k].fill(v.loc1[k] - v.t_loc1);
              if (std::isfinite(v.tx[k]) && std::isfinite(v.t_tx)) wa.res_tx[k].fill(v.tx[k] - v.t_tx);
              if (std::isfinite(v.ty[k]) && std::isfinite(v.t_ty)) wa.res_ty[k].fill(v.ty[k] - v.t_ty);

              if (k == 1) {
                if (n_wrong_s2 == 0) wa.rp_flt_s2clean.fill(rp);
                else wa.rp_flt_s2wrong.fill(rp);
                if (!is_brem_preS2) wa.rp_flt_nobrem.fill(rp);
                else wa.rp_flt_brem.fill(rp);
                if (is_pure_seed) wa.rp_flt_pureseed.fill(rp);
                else wa.rp_flt_mixedseed.fill(rp);
              } else if (k == 2) {
                if (n_wrong_s2 == 0) wa.rp_smt_s2clean.fill(rp);
                else wa.rp_smt_s2wrong.fill(rp);
                if (!is_brem_preS2) wa.rp_smt_nobrem.fill(rp);
                else wa.rp_smt_brem.fill(rp);
              }
            }
          }
        }

        // Write compact forensic TTree rows
        if (tOut && (is_good95 || pass_macro)) {
          out_source_entry = srcEntry;
          out_event_nr = sum_event_nr;
          out_track_nr = (*sum_track_nr)[itrk];
          out_seed_nr = seed_nr;
          out_maj_bc = maj_cbc;
          out_is_good95 = is_good95 ? 1 : 0;
          out_pass_macro = pass_macro ? 1 : 0;
          out_n_meas = nMeas;
          out_chi2_ndof = static_cast<float>(chi2_ndof);
          out_rmax_smt = static_cast<float>(sta_rMax_smt);
          out_p_prod = static_cast<float>(p_prod_trk);
          out_p_preS2 = static_cast<float>(p_preS2);
          out_p_S3 = static_cast<float>(p_S3);
          out_q_true = static_cast<int8_t>(getSum(sum_t_charge, itrk, 0));
          const double qf = getSum(sum_eQOP_fit, itrk, kNaN);
          out_q_reco = (std::isfinite(qf) && qf != 0.0) ? static_cast<int8_t>(qf > 0 ? 1 : -1) : 0;
          out_p_fit = (std::isfinite(qf) && std::abs(qf) > 1e-12) ? static_cast<float>(1.0 / std::abs(qf)) : kNaN;
          out_p_seed = p_seed;
          out_q_seed = q_seed;
          out_seed_purity = seed_pur;
          out_z_vtx = (sum_t_vz && itrk < sum_t_vz->size()) ? (*sum_t_vz)[itrk] : kNaN;
          out_dR_s1 = static_cast<float>(evt_dR_s1);
          out_dy_s1 = static_cast<float>(evt_dy_s1);
          out_n_wrong_all = n_wrong_all;
          out_n_wrong_s1 = n_wrong_s1;
          out_n_wrong_s2 = n_wrong_s2;
          out_n_wrong_s3 = n_wrong_s3;
          out_n_shared_s2 = n_shared_s2;
          out_is_anom_s2 = is_anom_s2 ? 1 : 0;
          out_is_ctrl_s2 = is_ctrl_s2 ? 1 : 0;
          out_rp_s2l0_s0_prt = getRP(6, 0);
          out_rp_s2l0_s0_flt = rp_s2l0_s0_flt;
          out_rp_s2l0_s1_prt = getRP(7, 0);
          out_rp_s2l0_s1_flt = rp_s2l0_s1_flt;
          out_rp_s1l0_smt = std::isfinite(getRP(0, 2)) ? getRP(0, 2) : getRP(1, 2);
          out_rp_s2l0_smt = std::isfinite(getRP(6, 2)) ? getRP(6, 2) : getRP(7, 2);
          out_rp_s3l2_smt = std::isfinite(getRP(17, 2)) ? getRP(17, 2) : getRP(16, 2);
          out_eps_s2l0_s0_flt = getEps(6, 1);
          out_eps_s2l0_s1_flt = getEps(7, 1);
          out_max_pull_s2 = max_pull_s2;
          out_max_du_s2 = max_du_s2;
          out_max_dqop_s2 = max_dqop_s2;
          tOut->Fill();

          if (tDet && (is_anom_s2 || (is_ctrl_s2 && n_ctrl_written < 250))) {
            if (is_ctrl_s2) ++n_ctrl_written;
            for (int w = 0; w < kNWafers; ++w) {
              const auto& v = sw[w];
              det_rp_prt[w] = getRP(w, 0);
              det_rp_flt[w] = getRP(w, 1);
              det_rp_smt[w] = getRP(w, 2);
              det_eps_flt[w] = getEps(w, 1);
              det_eps_smt[w] = getEps(w, 2);
              det_res_loc0_flt[w] = (v.present && v.has[1] && std::isfinite(v.t_loc0)) ? (v.loc0[1] - v.t_loc0) : kNaN;
              det_res_ty_flt[w] = (v.present && v.has[1] && std::isfinite(v.t_ty)) ? (v.ty[1] - v.t_ty) : kNaN;
              det_pull_x[w] = v.present ? v.pull_x : kNaN;
              det_du_mm[w] = v.present ? v.du_mm : kNaN;
              det_dqop_upd[w] = (v.present && v.has[0] && v.has[1] && std::isfinite(v.t_qop_GeVinv) && std::abs(v.t_qop_GeVinv) > 1e-12f)
                                    ? ((v.qop[1] - v.qop[0]) / std::abs(v.t_qop_GeVinv))
                                    : kNaN;
              det_wrong[w] = v.present ? static_cast<int8_t>(v.is_wrong ? 1 : 0) : -1;
              det_npart[w] = v.present ? static_cast<int8_t>(std::min(v.hit_npart, 127)) : -1;
              det_hit_bc[w] = v.present ? v.hit_cbc : -1;
            }
            tDet->Fill();
          }
        }
      }  // tracks

      n_fid_reco_good95 += static_cast<int64_t>(matchedFidGood95.size());
      if (goodCharges.size() >= 2) {
        ++n_events_good2;
        bool hasPos = false, hasNeg = false;
        for (int q : goodCharges) {
          if (q > 0) hasPos = true;
          if (q < 0) hasNeg = true;
        }
        if (hasPos && hasNeg) ++n_events_os2;
      }
    }  // events

    if (staEntry != nStaEntries) {
      throw std::runtime_error("Unused entries remaining in states.root: consumed " +
                               std::to_string(staEntry) + " vs total " + std::to_string(nStaEntries));
    }

    if (fOut) {
      fOut->cd();
      tOut->Write();
      tDet->Write();
      fOut->Close();
    }

    // Write compact JSON summary
    std::ofstream os(cfg.output_json);
    if (!os) throw std::runtime_error("Cannot open output JSON: " + cfg.output_json);
    const std::string diagTag = (cfg.oracle_mode > 0) ? "[DIAGNOSTIC-ONLY]" : "nominal";
    os << "{\n"
       << "  \"schema_version\": 1,\n"
       << "  \"reducer\": \"stage11_wafer18_reduce\",\n"
       << "  \"dataset_id\": \"" << jsonEscape(cfg.dataset_id) << "\",\n"
       << "  \"file_id\": \"" << jsonEscape(cfg.file_id) << "\",\n"
       << "  \"arm_id\": \"" << jsonEscape(cfg.arm_id) << "\",\n"
       << "  \"variant_id\": \"" << jsonEscape(cfg.variant_id) << "\",\n"
       << "  \"oracle_mode\": " << cfg.oracle_mode << ",\n"
       << "  \"is_diagnostic_only\": " << (cfg.oracle_mode > 0 ? "true" : "false") << ",\n"
       << "  \"diagnostic_tag\": \"" << diagTag << "\",\n"
       << "  \"geometry_rotation\": " << (cfg.geometry_rotation ? "true" : "false") << ",\n"
       << "  \"skip_events\": " << cfg.skip_events << ",\n"
       << "  \"n_events\": " << nEvents << ",\n"
       << "  \"counts\": {\n"
       << "    \"n_fid_total\": " << n_fid_total << ",\n"
       << "    \"n_fid_reco_good95\": " << n_fid_reco_good95 << ",\n"
       << "    \"n_events_fid2\": " << n_events_fid2 << ",\n"
       << "    \"n_events_good2\": " << n_events_good2 << ",\n"
       << "    \"n_events_os2\": " << n_events_os2 << ",\n"
       << "    \"n_tracks_all\": " << n_tracks_all << ",\n"
       << "    \"n_tracks_good95\": " << n_tracks_good95 << ",\n"
       << "    \"n_tracks_macro\": " << n_tracks_macro << ",\n"
       << "    \"n_pure_seeds\": " << n_pure_seeds << ",\n"
       << "    \"n_mixed_seeds\": " << n_mixed_seeds << ",\n"
       << "    \"n_anom_s2\": " << n_anom_s2 << ",\n"
       << "    \"n_ctrl_s2\": " << n_ctrl_s2 << ",\n"
       << "    \"n_charge_denom\": " << n_charge_denom << ",\n"
       << "    \"n_charge_misid\": " << n_charge_misid << ",\n"
       << "    \"n_half_tail_fit\": " << n_half_tail_fit << "\n"
       << "  },\n";

    os << "  \"layer9_pfs\": {\n";
    for (int l = 0; l < kNLayers; ++l) {
      os << "    \"" << layer9Name(l) << "\": {"
         << "\"prt_prod\":"; writeHistJson(os, layer9_prod[l][0]);
      os << ",\"flt_prod\":"; writeHistJson(os, layer9_prod[l][1]);
      os << ",\"smt_prod\":"; writeHistJson(os, layer9_prod[l][2]);
      os << ",\"prt_local\":"; writeHistJson(os, layer9_local[l][0]);
      os << ",\"flt_local\":"; writeHistJson(os, layer9_local[l][1]);
      os << ",\"smt_local\":"; writeHistJson(os, layer9_local[l][2]);
      os << "}" << (l + 1 < kNLayers ? ",\n" : "\n");
    }
    os << "  },\n";

    os << "  \"wafer18\": {\n";
    for (int w = 0; w < kNWafers; ++w) {
      const auto& wa = wafers[w];
      os << "    \"" << waferName(w) << "\": {\n"
         << "      \"n_meas\":" << wa.n_meas
         << ",\"n_wrong_hit\":" << wa.n_wrong_hit
         << ",\"n_shared_hit\":" << wa.n_shared_hit
         << ",\"n_meas_anom\":" << wa.n_meas_anom
         << ",\"n_wrong_anom\":" << wa.n_wrong_anom
         << ",\"n_meas_ctrl\":" << wa.n_meas_ctrl
         << ",\"n_wrong_ctrl\":" << wa.n_wrong_ctrl << ",\n"
         << "      \"mom_rp_prt\":"; writeMomentsJson(os, wa.mom_rp_prod[0]);
      os << ",\"mom_rp_flt\":"; writeMomentsJson(os, wa.mom_rp_prod[1]);
      os << ",\"mom_rp_smt\":"; writeMomentsJson(os, wa.mom_rp_prod[2]);
      os << ",\"mom_eps_flt\":"; writeMomentsJson(os, wa.mom_eps_qop[1]);
      os << ",\"mom_eps_smt\":"; writeMomentsJson(os, wa.mom_eps_qop[2]);
      os << ",\n      \"rp_prt\":"; writeHistJson(os, wa.rp_prod[0]);
      os << ",\"rp_flt\":"; writeHistJson(os, wa.rp_prod[1]);
      os << ",\"rp_smt\":"; writeHistJson(os, wa.rp_prod[2]);
      os << ",\"rp_local_flt\":"; writeHistJson(os, wa.rp_local[1]);
      os << ",\"rp_local_smt\":"; writeHistJson(os, wa.rp_local[2]);
      os << ",\"eps_prt\":"; writeHistJson(os, wa.eps_qop[0]);
      os << ",\"eps_flt\":"; writeHistJson(os, wa.eps_qop[1]);
      os << ",\"eps_smt\":"; writeHistJson(os, wa.eps_qop[2]);
      os << ",\"dqop_signed_flt\":"; writeHistJson(os, wa.dqop_signed[1]);
      os << ",\"dqop_signed_smt\":"; writeHistJson(os, wa.dqop_signed[2]);
      os << ",\"res_loc0_flt\":"; writeHistJson(os, wa.res_loc0[1]);
      os << ",\"res_loc1_flt\":"; writeHistJson(os, wa.res_loc1[1]);
      os << ",\"res_tx_flt\":"; writeHistJson(os, wa.res_tx[1]);
      os << ",\"res_ty_flt\":"; writeHistJson(os, wa.res_ty[1]);
      os << ",\"pull_x\":"; writeHistJson(os, wa.pull_x);
      os << ",\"du_truth\":"; writeHistJson(os, wa.du_truth);
      os << ",\"dqop_update\":"; writeHistJson(os, wa.dqop_update);
      os << ",\"rp_flt_s2clean\":"; writeHistJson(os, wa.rp_flt_s2clean);
      os << ",\"rp_flt_s2wrong\":"; writeHistJson(os, wa.rp_flt_s2wrong);
      os << ",\"rp_smt_s2clean\":"; writeHistJson(os, wa.rp_smt_s2clean);
      os << ",\"rp_smt_s2wrong\":"; writeHistJson(os, wa.rp_smt_s2wrong);
      os << ",\"rp_flt_nobrem\":"; writeHistJson(os, wa.rp_flt_nobrem);
      os << ",\"rp_flt_brem\":"; writeHistJson(os, wa.rp_flt_brem);
      os << ",\"rp_smt_nobrem\":"; writeHistJson(os, wa.rp_smt_nobrem);
      os << ",\"rp_smt_brem\":"; writeHistJson(os, wa.rp_smt_brem);
      os << ",\"rp_flt_pureseed\":"; writeHistJson(os, wa.rp_flt_pureseed);
      os << ",\"rp_flt_mixedseed\":"; writeHistJson(os, wa.rp_flt_mixedseed);
      os << "\n    }" << (w + 1 < kNWafers ? ",\n" : "\n");
    }
    os << "  }\n}\n";
    os.close();
    return 0;
  } catch (const std::exception& ex) {
    std::cerr << "[stage11_wafer18_reduce] ERROR: " << ex.what() << "\n";
    return 1;
  }
}
