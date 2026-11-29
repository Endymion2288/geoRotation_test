// Fast C++17 worker-side reducer for Stage 10 MR refactor validation matrix.
//
// Compile (Athena 24.0.41 or system ROOT):
//   g++ -O3 -std=c++17 -Wall -Wextra -Wno-unused-parameter -fopenmp
//       analysis/mr_matrix_reduce.cpp $(root-config --cflags --libs) -lm -o mr_matrix_reduce
//
// Implements Blueprint §5.4:
//   - Collision-proof EventKey = (dataset_id, canonical_file_id, source_entry)
//   - Event fingerprint cross-check across paired arms (0 mismatch enforced)
//   - SDO-majority TruthParticleKey (canonical barcode % 1000000; charge & reco p NEVER in match)
//   - Real-data DataTrackKey (SCT Wafer+Strip Identifier Jaccard 1-to-1 matching, J==1 vs 0.5<=J<1)
//   - SeedKey parameter residuals & pulls transformed to physical FASER target plane
//   - Full track metrics (single-track eff, 2-track pair eff, fake, duplicate, mu+/mu- charge ID,
//     momentum resolution median/IQR68/Q95/Q99/f(<0.5)/f(<0.8), chi2/ndf, refit failure/fallback)
//   - Exact test_pResolution (commit 33ca2281) 9-layer Predicted/Filtered/Smoothed histograms
//   - 3-Subset deconfounded same-event/same-track tables (4x4 transition, Common Intersection,
//     Exact Same-Hit vs Hit-Reassigned) with compact per-event cluster sums for Event-Cluster Bootstrap.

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
constexpr int kNPBins = 5;
const std::array<double, kNPBins + 1> kPBins = {0.0, 20.0, 50.0, 100.0, 300.0, 1.0e9};
const std::array<const char*, kNPBins> kPBinLabels = {"<20", "20-50", "50-100", "100-300", ">300"};

inline uint64_t canonicalBarcode(uint64_t raw_bc) {
  return (raw_bc == 0) ? 0ULL : (raw_bc % 1000000ULL);
}

inline int findPBin(double pGeV) {
  if (!std::isfinite(pGeV) || pGeV < 0.0) return -1;
  for (int b = 0; b < kNPBins; ++b) {
    if (pGeV >= kPBins[b] && pGeV < kPBins[b + 1]) return b;
  }
  return kNPBins - 1;
}

inline uint64_t fnv1a64(const std::string& s) {
  uint64_t h = 14695981039346656037ULL;
  for (unsigned char c : s) {
    h ^= static_cast<uint64_t>(c);
    h *= 1099511628211ULL;
  }
  return h;
}

inline uint64_t makeHitKey(int vol, int lay, unsigned int sens, double locx) {
  const int64_t qx = std::llround(locx * 1000.0);  // micron quantized strip coordinate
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

double quantileSorted(const std::vector<double>& v, double q) {
  if (v.empty()) return std::numeric_limits<double>::quiet_NaN();
  if (v.size() == 1) return v[0];
  double pos = q * static_cast<double>(v.size() - 1);
  size_t lo = static_cast<size_t>(std::floor(pos));
  size_t hi = std::min(lo + 1, v.size() - 1);
  double frac = pos - static_cast<double>(lo);
  return v[lo] * (1.0 - frac) + v[hi] * frac;
}

struct DistStats {
  Long64_t n = 0;
  double mean = std::numeric_limits<double>::quiet_NaN();
  double median = std::numeric_limits<double>::quiet_NaN();
  double iqr68 = std::numeric_limits<double>::quiet_NaN();
  double q95 = std::numeric_limits<double>::quiet_NaN();
  double q99 = std::numeric_limits<double>::quiet_NaN();
  double abs_q95 = std::numeric_limits<double>::quiet_NaN();
  double abs_q99 = std::numeric_limits<double>::quiet_NaN();
};

DistStats computeDistStats(std::vector<double> vals) {
  DistStats out;
  vals.erase(std::remove_if(vals.begin(), vals.end(), [](double x) { return !std::isfinite(x); }), vals.end());
  out.n = static_cast<Long64_t>(vals.size());
  if (vals.empty()) return out;
  double sum = 0.0;
  std::vector<double> abs_vals;
  abs_vals.reserve(vals.size());
  for (double x : vals) {
    sum += x;
    abs_vals.push_back(std::abs(x));
  }
  std::sort(vals.begin(), vals.end());
  std::sort(abs_vals.begin(), abs_vals.end());
  out.mean = sum / static_cast<double>(vals.size());
  out.median = quantileSorted(vals, 0.5);
  out.iqr68 = 0.5 * (quantileSorted(vals, 0.84135) - quantileSorted(vals, 0.15865));
  out.q95 = quantileSorted(vals, 0.95);
  out.q99 = quantileSorted(vals, 0.99);
  out.abs_q95 = quantileSorted(abs_vals, 0.95);
  out.abs_q99 = quantileSorted(abs_vals, 0.99);
  return out;
}

void writeDistStatsJson(std::ostream& os, const DistStats& s) {
  os << "{\"n\": " << s.n
     << ", \"mean\": " << jsonFloat(s.mean)
     << ", \"median\": " << jsonFloat(s.median)
     << ", \"iqr68\": " << jsonFloat(s.iqr68)
     << ", \"q95\": " << jsonFloat(s.q95)
     << ", \"q99\": " << jsonFloat(s.q99)
     << ", \"abs_q95\": " << jsonFloat(s.abs_q95)
     << ", \"abs_q99\": " << jsonFloat(s.abs_q99) << "}";
}

struct Hist1D {
  double xmin = 0.0;
  double xmax = 1.0;
  int nbins = 1;
  std::vector<Long64_t> counts;
  std::vector<double> sumw;
  std::vector<double> sumw2;
  Long64_t raw_entries = 0;
  Long64_t finite_entries = 0;
  Long64_t underflow = 0;
  Long64_t overflow = 0;
  Long64_t invalid = 0;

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

  void merge(const Hist1D& o) {
    if (nbins != o.nbins) throw std::runtime_error("Hist1D nbins mismatch");
    raw_entries += o.raw_entries;
    finite_entries += o.finite_entries;
    underflow += o.underflow;
    overflow += o.overflow;
    invalid += o.invalid;
    for (int i = 0; i < nbins; ++i) {
      counts[i] += o.counts[i];
      sumw[i] += o.sumw[i];
      sumw2[i] += o.sumw2[i];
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

struct TrackRec {
  uint32_t track_nr = 0;
  bool has_fit = false;
  bool is_good95 = false;
  bool is_invalid_qop = false;
  unsigned int n_meas = 0;
  unsigned int ndf = 0;
  unsigned int n_maj_hits = 0;
  uint64_t maj_bc_raw = 0;
  uint64_t maj_bc = 0;
  double purity = 0.0;
  double chi2_ndof = std::numeric_limits<double>::quiet_NaN();
  double rmax = std::numeric_limits<double>::quiet_NaN();
  double qop = std::numeric_limits<double>::quiet_NaN();
  double p_reco = std::numeric_limits<double>::quiet_NaN();
  int q_reco = 0;
  int t_charge = 0;
  double t_p = std::numeric_limits<double>::quiet_NaN();
  double pull_qop = std::numeric_limits<double>::quiet_NaN();
  double phi_fit = std::numeric_limits<double>::quiet_NaN();
  double theta_fit = std::numeric_limits<double>::quiet_NaN();
  double tan_theta_y_phys = std::numeric_limits<double>::quiet_NaN();
  double legacy_angle = std::numeric_limits<double>::quiet_NaN();
  std::vector<uint64_t> hit_ids;  // sorted unique hit keys
};

struct EventData {
  Long64_t source_entry = 0;
  uint32_t event_nr = 0;
  bool has_hit_ids = false;
  std::map<uint64_t, double> fid_truth_p;  // canonical_bc -> p_GeV
  int64_t lead_truth_p_centi_mev = 0;      // round(max(p_MeV) * 100) for exact fingerprint
  std::vector<TrackRec> tracks;
  // Per canonical barcode best-matched Good95 track index (or -1)
  std::map<uint64_t, int> best_good_idx;
  // Per canonical barcode status in {0=Good+CorrectQ, 1=Good+WrongQ, 2=Reco+FailQual, 3=Unreco}
  std::map<uint64_t, int> particle_state;
};

// Convert active-frame (phi, theta) to physical FASER tan(theta_y) = py_F / pz_F and legacy atan(py_A/pz_A)
inline void activeAnglesToSlopes(double phi, double theta, bool rotated, double& tan_ty_phys, double& legacy_ang) {
  if (!std::isfinite(phi) || !std::isfinite(theta)) {
    tan_ty_phys = std::numeric_limits<double>::quiet_NaN();
    legacy_ang = std::numeric_limits<double>::quiet_NaN();
    return;
  }
  const double st = std::sin(theta);
  const double dx = st * std::cos(phi);
  const double dy = st * std::sin(phi);
  const double dz = std::cos(theta);
  if (rotated) {
    // Active A -> Physical F: (x_F, y_F, z_F) = (-z_A, y_A, x_A)
    const double py_f = dy;
    const double pz_f = dx;
    tan_ty_phys = (std::abs(pz_f) > 1.0e-12) ? (py_f / pz_f) : std::numeric_limits<double>::quiet_NaN();
    legacy_ang = (std::abs(dz) > 1.0e-12 || std::abs(dy) > 1.0e-12) ? std::atan2(dy, dz) : std::numeric_limits<double>::quiet_NaN();
  } else {
    tan_ty_phys = (std::abs(dz) > 1.0e-12) ? (dy / dz) : std::numeric_limits<double>::quiet_NaN();
    legacy_ang = std::atan2(dy, dz);
  }
}

inline double jaccardSimilarity(const std::vector<uint64_t>& a, const std::vector<uint64_t>& b) {
  if (a.empty() && b.empty()) return 0.0;
  size_t i = 0, j = 0, inter = 0;
  while (i < a.size() && j < b.size()) {
    if (a[i] == b[j]) {
      ++inter;
      ++i;
      ++j;
    } else if (a[i] < b[j]) {
      ++i;
    } else {
      ++j;
    }
  }
  const size_t uni = a.size() + b.size() - inter;
  return (uni > 0) ? (static_cast<double>(inter) / static_cast<double>(uni)) : 0.0;
}

struct SummaryLoadResult {
  std::vector<EventData> events;
  std::string effective_config_json;
  Long64_t n_length_mismatch_events = 0;
  Long64_t n_duplicate_event_nr = 0;
  bool has_hit_ids = false;
};

SummaryLoadResult loadSummaryTree(
    const std::string& path,
    Long64_t skip_events,
    Long64_t expected_events,
    bool is_data,
    bool geometry_rotation,
    double purity_min) {
  SummaryLoadResult res;
  std::unique_ptr<TFile> f(TFile::Open(path.c_str(), "READ"));
  if (!f || f->IsZombie()) {
    throw std::runtime_error("Failed to open summary ROOT: " + path);
  }
  if (auto* named = dynamic_cast<TNamed*>(f->Get("faser_effective_config_json"))) {
    res.effective_config_json = named->GetTitle();
  }
  TTree* tr = dynamic_cast<TTree*>(f->Get("tree"));
  if (!tr) {
    throw std::runtime_error("Missing TTree 'tree' in summary ROOT: " + path);
  }
  const Long64_t nEntries = tr->GetEntries();
  if (expected_events > 0 && nEntries != expected_events) {
    throw std::runtime_error("Entry mismatch in " + path + ": expected " +
                             std::to_string(expected_events) + ", got " + std::to_string(nEntries));
  }

  tr->SetBranchStatus("*", 0);
  auto bindOptional = [&](const char* name, void* addr) -> bool {
    if (!tr->GetBranch(name)) return false;
    tr->SetBranchStatus(name, 1);
    return tr->SetBranchAddress(name, addr) >= 0;
  };
  auto bindRequired = [&](const char* name, void* addr) {
    if (!bindOptional(name, addr)) {
      throw std::runtime_error(std::string("Missing required branch '") + name + "' in " + path);
    }
  };

  UInt_t b_event_nr = 0;
  const bool has_event_nr = bindOptional("event_nr", &b_event_nr);

  std::vector<uint64_t>* siHitParticleId = nullptr;
  std::vector<int>* siHitParticleIsFiducial = nullptr;
  std::vector<double>* siHitParticleP = nullptr;
  const bool has_sihits =
      bindOptional("siHitParticleId", &siHitParticleId) &&
      bindOptional("siHitParticleIsFiducial", &siHitParticleIsFiducial) &&
      bindOptional("siHitParticleP", &siHitParticleP);

  std::vector<uint32_t>* trackNr = nullptr;
  std::vector<unsigned int>* nMeasurements = nullptr;
  std::vector<float>* chi2Sum = nullptr;
  std::vector<unsigned int>* NDF = nullptr;
  std::vector<double>* rMax_hit = nullptr;
  std::vector<unsigned int>* nMajorityHits = nullptr;
  std::vector<uint64_t>* majorityParticleId = nullptr;
  std::vector<int>* t_charge = nullptr;
  std::vector<float>* t_p = nullptr;
  std::vector<bool>* hasFittedParams = nullptr;
  std::vector<float>* eQOP_fit = nullptr;
  std::vector<float>* pull_eQOP_fit = nullptr;
  std::vector<float>* ePHI_fit = nullptr;
  std::vector<float>* eTHETA_fit = nullptr;

  const bool has_track_nr = bindOptional("track_nr", &trackNr);
  bindRequired("nMeasurements", &nMeasurements);
  bindRequired("chi2Sum", &chi2Sum);
  bindRequired("NDF", &NDF);
  bindRequired("rMax_hit", &rMax_hit);
  bindRequired("hasFittedParams", &hasFittedParams);
  bindRequired("eQOP_fit", &eQOP_fit);

  const bool has_maj_hits = bindOptional("nMajorityHits", &nMajorityHits);
  const bool has_maj_id = bindOptional("majorityParticleId", &majorityParticleId);
  const bool has_t_charge = bindOptional("t_charge", &t_charge);
  const bool has_t_p = bindOptional("t_p", &t_p);
  const bool has_pull_qop = bindOptional("pull_eQOP_fit", &pull_eQOP_fit);
  const bool has_phi_fit = bindOptional("ePHI_fit", &ePHI_fit);
  const bool has_theta_fit = bindOptional("eTHETA_fit", &eTHETA_fit);

  // Optional per-track measurement hit identifiers (for Jaccard & Exact Same-Hit Subset 3)
  std::vector<std::vector<int>>* measIndex = nullptr;
  std::vector<std::vector<double>>* measVol = nullptr;
  std::vector<std::vector<double>>* measLay = nullptr;
  std::vector<std::vector<unsigned int>>* measSens = nullptr;
  std::vector<std::vector<double>>* measLocX = nullptr;
  const bool has_meas_idx = bindOptional("measurementIndex", &measIndex);
  const bool has_meas_geom =
      bindOptional("measurementVolume", &measVol) &&
      bindOptional("measurementLayer", &measLay) &&
      bindOptional("measurementSensitive", &measSens) &&
      bindOptional("measurementLocX", &measLocX);

  res.events.resize(static_cast<size_t>(nEntries));
  std::unordered_set<uint32_t> seen_event_nr;
  if (is_data) seen_event_nr.reserve(static_cast<size_t>(nEntries));

  for (Long64_t i = 0; i < nEntries; ++i) {
    tr->GetEntry(i);
    EventData& ev = res.events[static_cast<size_t>(i)];
    ev.source_entry = skip_events + i;
    ev.event_nr = has_event_nr ? b_event_nr : static_cast<uint32_t>(i);
    if (is_data && has_event_nr) {
      if (!seen_event_nr.insert(b_event_nr).second) {
        ++res.n_duplicate_event_nr;
      }
    }

    if (!is_data && has_sihits && siHitParticleId && siHitParticleIsFiducial && siHitParticleP) {
      const size_t nh = std::min({siHitParticleId->size(), siHitParticleIsFiducial->size(), siHitParticleP->size()});
      double max_p_mev = 0.0;
      for (size_t h = 0; h < nh; ++h) {
        if ((*siHitParticleIsFiducial)[h] == 1) {
          const uint64_t bc = canonicalBarcode((*siHitParticleId)[h]);
          const double pMeV = (*siHitParticleP)[h];
          const double pGeV = pMeV * kMeV2GeV;
          if (bc > 0 && std::isfinite(pGeV) && pGeV > 0.0) {
            if (ev.fid_truth_p.find(bc) == ev.fid_truth_p.end()) {
              ev.fid_truth_p[bc] = pGeV;
            }
            if (pMeV > max_p_mev) max_p_mev = pMeV;
          }
        }
      }
      ev.lead_truth_p_centi_mev = std::llround(max_p_mev * 100.0);
    }

    const size_t nMaxTrk = std::max({nMeasurements->size(), eQOP_fit->size(), hasFittedParams->size()});
    size_t nTrk = std::min({nMeasurements->size(), chi2Sum->size(), NDF->size(),
                            rMax_hit->size(), hasFittedParams->size(), eQOP_fit->size()});
    if (nMaxTrk != nTrk) {
      ++res.n_length_mismatch_events;
    }

    ev.tracks.reserve(nTrk);
    for (size_t t = 0; t < nTrk; ++t) {
      TrackRec rec;
      rec.track_nr = (has_track_nr && trackNr && t < trackNr->size()) ? (*trackNr)[t] : static_cast<uint32_t>(t);
      rec.has_fit = (*hasFittedParams)[t];
      rec.n_meas = (*nMeasurements)[t];
      rec.ndf = (*NDF)[t];
      const double chi2 = static_cast<double>((*chi2Sum)[t]);
      rec.chi2_ndof = (rec.ndf > 0 && std::isfinite(chi2)) ? (chi2 / static_cast<double>(rec.ndf))
                                                           : std::numeric_limits<double>::quiet_NaN();
      rec.rmax = (*rMax_hit)[t];
      rec.qop = static_cast<double>((*eQOP_fit)[t]);
      rec.is_invalid_qop = (!rec.has_fit) || (!std::isfinite(rec.qop)) || (std::abs(rec.qop) <= 0.0);
      if (!rec.is_invalid_qop) {
        rec.p_reco = 1.0 / std::abs(rec.qop);
        rec.q_reco = (rec.qop > 0.0) ? +1 : -1;
      }
      rec.is_good95 = rec.has_fit && (!rec.is_invalid_qop) && (rec.n_meas >= 12) &&
                      (rec.ndf > 0) && std::isfinite(rec.chi2_ndof) && (rec.chi2_ndof < 25.0) &&
                      std::isfinite(rec.rmax) && (rec.rmax < 95.0);

      if (has_maj_hits && nMajorityHits && t < nMajorityHits->size()) rec.n_maj_hits = (*nMajorityHits)[t];
      if (has_maj_id && majorityParticleId && t < majorityParticleId->size()) {
        rec.maj_bc_raw = (*majorityParticleId)[t];
        rec.maj_bc = canonicalBarcode(rec.maj_bc_raw);
      }
      rec.purity = (rec.n_meas > 0) ? (static_cast<double>(rec.n_maj_hits) / static_cast<double>(rec.n_meas)) : 0.0;
      if (has_t_charge && t_charge && t < t_charge->size()) rec.t_charge = (*t_charge)[t];
      if (has_t_p && t_p && t < t_p->size()) rec.t_p = static_cast<double>((*t_p)[t]);
      if (has_pull_qop && pull_eQOP_fit && t < pull_eQOP_fit->size()) rec.pull_qop = static_cast<double>((*pull_eQOP_fit)[t]);
      if (has_phi_fit && ePHI_fit && t < ePHI_fit->size()) rec.phi_fit = static_cast<double>((*ePHI_fit)[t]);
      if (has_theta_fit && eTHETA_fit && t < eTHETA_fit->size()) rec.theta_fit = static_cast<double>((*eTHETA_fit)[t]);
      activeAnglesToSlopes(rec.phi_fit, rec.theta_fit, geometry_rotation, rec.tan_theta_y_phys, rec.legacy_angle);

      // Extract hit identifier set for Jaccard / exact-same-hit classification
      if (has_meas_geom && measVol && measLay && measSens && measLocX &&
          t < measVol->size() && t < measLay->size() && t < measSens->size() && t < measLocX->size() &&
          !(*measVol)[t].empty()) {
        const size_t nm = std::min({(*measVol)[t].size(), (*measLay)[t].size(),
                                    (*measSens)[t].size(), (*measLocX)[t].size()});
        rec.hit_ids.reserve(nm);
        for (size_t m = 0; m < nm; ++m) {
          rec.hit_ids.push_back(makeHitKey(
              static_cast<int>(std::llround((*measVol)[t][m])),
              static_cast<int>(std::llround((*measLay)[t][m])),
              (*measSens)[t][m],
              (*measLocX)[t][m]));
        }
        std::sort(rec.hit_ids.begin(), rec.hit_ids.end());
        rec.hit_ids.erase(std::unique(rec.hit_ids.begin(), rec.hit_ids.end()), rec.hit_ids.end());
        ev.has_hit_ids = true;
        res.has_hit_ids = true;
      } else if (has_meas_idx && measIndex && t < measIndex->size() && !(*measIndex)[t].empty()) {
        rec.hit_ids.reserve((*measIndex)[t].size());
        for (int idx : (*measIndex)[t]) {
          rec.hit_ids.push_back(static_cast<uint64_t>(static_cast<int64_t>(idx) + 1000000000LL));
        }
        std::sort(rec.hit_ids.begin(), rec.hit_ids.end());
        rec.hit_ids.erase(std::unique(rec.hit_ids.begin(), rec.hit_ids.end()), rec.hit_ids.end());
        ev.has_hit_ids = true;
        res.has_hit_ids = true;
      }

      ev.tracks.push_back(std::move(rec));
    }

    // Build deterministic per-truth-particle matching (NEVER using charge or reco momentum!)
    if (!is_data) {
      std::map<uint64_t, std::vector<int>> good_candidates;
      std::map<uint64_t, bool> any_reco_candidate;
      for (size_t t = 0; t < ev.tracks.size(); ++t) {
        const auto& trk = ev.tracks[t];
        if (trk.maj_bc == 0 || trk.purity < purity_min) continue;
        if (ev.fid_truth_p.find(trk.maj_bc) == ev.fid_truth_p.end()) continue;
        any_reco_candidate[trk.maj_bc] = true;
        if (trk.is_good95) {
          good_candidates[trk.maj_bc].push_back(static_cast<int>(t));
        }
      }

      auto betterMatch = [&](int ia, int ib) {
        const auto& a = ev.tracks[ia];
        const auto& b = ev.tracks[ib];
        if (a.n_maj_hits != b.n_maj_hits) return a.n_maj_hits > b.n_maj_hits;
        if (a.n_meas != b.n_meas) return a.n_meas > b.n_meas;
        const double ca = std::isfinite(a.chi2_ndof) ? a.chi2_ndof : 1.0e18;
        const double cb = std::isfinite(b.chi2_ndof) ? b.chi2_ndof : 1.0e18;
        if (ca != cb) return ca < cb;
        return a.track_nr < b.track_nr;
      };

      for (const auto& kv : ev.fid_truth_p) {
        const uint64_t bc = kv.first;
        auto it = good_candidates.find(bc);
        if (it != good_candidates.end() && !it->second.empty()) {
          auto& vec = it->second;
          std::sort(vec.begin(), vec.end(), betterMatch);
          const int best = vec[0];
          ev.best_good_idx[bc] = best;
          const auto& trk = ev.tracks[best];
          const bool known_q = (trk.t_charge == +1 || trk.t_charge == -1);
          const bool correct_q = (!known_q) || (trk.q_reco == trk.t_charge);
          ev.particle_state[bc] = correct_q ? 0 : 1;  // 0=Good+CorrectQ, 1=Good+WrongQ
        } else if (any_reco_candidate[bc]) {
          ev.best_good_idx[bc] = -1;
          ev.particle_state[bc] = 2;  // Reco+FailQual
        } else {
          ev.best_good_idx[bc] = -1;
          ev.particle_state[bc] = 3;  // Unreco
        }
      }
    }
  }
  return res;
}

struct States9LayerResult {
  bool present = false;
  Long64_t n_tracks_total = 0;
  Long64_t n_tracks_pass_macro_cut = 0;
  // [comp: 0=prt, 1=flt, 2=smt][station: 0..2][layer: 0..2]
  std::array<std::array<std::array<Hist1D, 3>, 3>, 3> hists;

  States9LayerResult() {
    for (int c = 0; c < 3; ++c)
      for (int s = 0; s < 3; ++s)
        for (int l = 0; l < 3; ++l)
          hists[c][s][l] = Hist1D(-1.2, 1.2, 100);
  }
};

States9LayerResult reduceStates9Layer(const std::string& path) {
  States9LayerResult out;
  if (path.empty()) return out;
  std::unique_ptr<TFile> f(TFile::Open(path.c_str(), "READ"));
  if (!f || f->IsZombie()) {
    throw std::runtime_error("Failed to open states ROOT: " + path);
  }
  TTree* tr = dynamic_cast<TTree*>(f->Get("tree"));
  if (!tr) {
    throw std::runtime_error("Missing TTree 'tree' in states ROOT: " + path);
  }
  out.present = true;
  tr->SetBranchStatus("*", 0);
  auto bindOpt = [&](const char* name, void* addr) -> bool {
    if (!tr->GetBranch(name)) return false;
    tr->SetBranchStatus(name, 1);
    return tr->SetBranchAddress(name, addr) >= 0;
  };

  double chi2Sum = 0.0;
  unsigned int NDF = 0;
  double rMax_smt = 0.0;
  std::vector<int>* volume_id = nullptr;
  std::vector<int>* layer_id = nullptr;
  std::vector<int>* station = nullptr;
  std::vector<int>* layer = nullptr;
  std::vector<float>* t_eQOP = nullptr;
  std::vector<float>* eQOP_prt = nullptr;
  std::vector<float>* eQOP_flt = nullptr;
  std::vector<float>* eQOP_smt = nullptr;
  std::vector<bool>* has_prt = nullptr;
  std::vector<bool>* has_flt = nullptr;
  std::vector<bool>* has_smt = nullptr;

  bindOpt("chi2Sum", &chi2Sum);
  bindOpt("NDF", &NDF);
  const bool has_rmax_smt = bindOpt("rMax_smt", &rMax_smt);
  const bool has_vol = bindOpt("volume_id", &volume_id);
  const bool has_lay = bindOpt("layer_id", &layer_id);
  const bool has_st = bindOpt("station", &station);
  const bool has_st_lay = bindOpt("layer", &layer);
  bindOpt("t_eQOP", &t_eQOP);
  bindOpt("eQOP_prt", &eQOP_prt);
  bindOpt("eQOP_flt", &eQOP_flt);
  bindOpt("eQOP_smt", &eQOP_smt);
  const bool has_hprt = bindOpt("predicted", &has_prt) || bindOpt("hasParams_prt", &has_prt);
  const bool has_hflt = bindOpt("filtered", &has_flt) || bindOpt("hasParams_flt", &has_flt);
  const bool has_hsmt = bindOpt("smoothed", &has_smt) || bindOpt("hasParams_smt", &has_smt);

  const Long64_t nEntries = tr->GetEntries();
  out.n_tracks_total = nEntries;

  for (Long64_t i = 0; i < nEntries; ++i) {
    tr->GetEntry(i);
    // Exact GitHub ckf_residual_perLayer.C (commit 33ca2281) cut:
    //   chi2Sum/NDF < 20 && rMax_smt < 90 && NDF > 9
    if (NDF <= 9) continue;
    if (!std::isfinite(chi2Sum) || (chi2Sum / static_cast<double>(NDF)) >= 20.0) continue;
    if (has_rmax_smt && (!std::isfinite(rMax_smt) || rMax_smt >= 90.0)) continue;
    ++out.n_tracks_pass_macro_cut;

    const size_t nStates = t_eQOP ? t_eQOP->size() : 0;
    for (size_t k = 0; k < nStates; ++k) {
      int si = -1;
      int li = -1;
      if (has_st && station && k < station->size()) {
        si = (*station)[k] - 1;  // stations 1,2,3 -> 0,1,2
      } else if (has_vol && volume_id && k < volume_id->size()) {
        // FASER ACTS tracking volume IDs: Station 1=25, Station 2=27, Station 3=29
        const int vid = (*volume_id)[k];
        if (vid == 25) si = 0;
        else if (vid == 27) si = 1;
        else if (vid == 29) si = 2;
      }

      if (has_st_lay && layer && k < layer->size()) {
        li = (*layer)[k];  // layers 0,1,2 -> 0,1,2
      } else if (has_lay && layer_id && k < layer_id->size()) {
        // FASER ACTS layer IDs: Layer 0=2, Layer 1=4, Layer 2=6
        const int lid = (*layer_id)[k];
        if (lid == 2) li = 0;
        else if (lid == 4) li = 1;
        else if (lid == 6) li = 2;
      }

      if (si < 0 || si > 2 || li < 0 || li > 2) continue;

      const double tq = static_cast<double>((*t_eQOP)[k]);
      auto fillComp = [&](int comp, const std::vector<float>* vec, const std::vector<bool>* mask, bool use_mask) {
        if (!vec || k >= vec->size()) return;
        if (use_mask && mask && k < mask->size() && !(*mask)[k]) return;
        const double eq = static_cast<double>((*vec)[k]);
        if (!std::isfinite(tq) || !std::isfinite(eq) || std::abs(eq) <= 0.0 || std::abs(tq) <= 0.0) {
          out.hists[comp][si][li].fill(std::numeric_limits<double>::quiet_NaN());
        } else {
          // Exact test_pResolution (commit 33ca2281) formula:
          // t_eQOP is in 1/MeV (RootTrajectoryStatesWriterTool.cxx:407) while eQOP_{prt,flt,smt} is in 1/GeV.
          // (p_state [GeV] - p_truth [GeV]) / p_truth [GeV] = (1000.0 * |t_eQOP| / |eQOP|) - 1.0
          const double res = (1000.0 * std::abs(tq) / std::abs(eq)) - 1.0;
          out.hists[comp][si][li].fill(res);
        }
      };
      fillComp(0, eQOP_prt, has_prt, has_hprt);
      fillComp(1, eQOP_flt, has_flt, has_hflt);
      fillComp(2, eQOP_smt, has_smt, has_hsmt);
    }
  }
  return out;
}

struct SeedReduceResult {
  bool present = false;
  Long64_t n_events = 0;
  Long64_t n_seeds_total = 0;
  Long64_t n_seeds_matched = 0;
  DistStats res_y_mm;
  DistStats res_x_mm;
  DistStats res_ty;
  DistStats res_tx;
  DistStats res_qop;
  DistStats res_p_rel;
  DistStats pull_y;
  DistStats pull_x;
  DistStats pull_ty;
  DistStats pull_tx;
  DistStats pull_qop;
  Hist1D hist_res_ty{-5.0e-3, 5.0e-3, 100};
  Hist1D hist_res_tx{-5.0e-3, 5.0e-3, 100};
  Hist1D hist_res_p_rel{-1.0, 1.0, 100};
  Hist1D hist_pull_ty{-10.0, 10.0, 100};
  Hist1D hist_pull_tx{-10.0, 10.0, 100};
};

// Convert active-frame (phi, theta) to physical FASER slopes (tx_F, ty_F)
inline void activeDirToFaserSlopes(double phi, double theta, bool rotated, double& tx_f, double& ty_f) {
  const double st = std::sin(theta);
  const double dx = st * std::cos(phi);
  const double dy = st * std::sin(phi);
  const double dz = std::cos(theta);
  if (rotated) {
    // Active A -> Physical F: (x_F, y_F, z_F) = (-z_A, y_A, x_A)
    const double dxf = -dz;
    const double dyf = dy;
    const double dzf = dx;
    tx_f = (std::abs(dzf) > 1.0e-12) ? (dxf / dzf) : std::numeric_limits<double>::quiet_NaN();
    ty_f = (std::abs(dzf) > 1.0e-12) ? (dyf / dzf) : std::numeric_limits<double>::quiet_NaN();
  } else {
    tx_f = (std::abs(dz) > 1.0e-12) ? (dx / dz) : std::numeric_limits<double>::quiet_NaN();
    ty_f = (std::abs(dz) > 1.0e-12) ? (dy / dz) : std::numeric_limits<double>::quiet_NaN();
  }
}

SeedReduceResult reduceSeedTree(const std::string& path, bool geometry_rotation, double purity_min) {
  SeedReduceResult out;
  if (path.empty()) return out;
  std::unique_ptr<TFile> f(TFile::Open(path.c_str(), "READ"));
  if (!f || f->IsZombie()) {
    throw std::runtime_error("Failed to open seed ROOT: " + path);
  }
  TTree* tr = dynamic_cast<TTree*>(f->Get("tree"));
  if (!tr) {
    throw std::runtime_error("Missing TTree 'tree' in seed ROOT: " + path);
  }
  out.present = true;
  // MANDATORY BUG GUARD: disable all branches and NEVER read t_p / t_pT (RootSeedWriteTool.cxx bug).
  tr->SetBranchStatus("*", 0);
  auto bindOpt = [&](const char* name, void* addr) -> bool {
    if (!tr->GetBranch(name)) return false;
    tr->SetBranchStatus(name, 1);
    return tr->SetBranchAddress(name, addr) >= 0;
  };

  std::vector<float>* trk_loc0 = nullptr;
  std::vector<float>* trk_loc1 = nullptr;
  std::vector<float>* trk_phi = nullptr;
  std::vector<float>* trk_theta = nullptr;
  std::vector<float>* trk_qop = nullptr;
  std::vector<float>* t_loc0 = nullptr;
  std::vector<float>* t_loc1 = nullptr;
  std::vector<float>* t_phi = nullptr;
  std::vector<float>* t_theta = nullptr;
  std::vector<float>* t_qop = nullptr;
  std::vector<double>* t_hit_ratio = nullptr;

  bindOpt("track_loc0", &trk_loc0);
  bindOpt("track_loc1", &trk_loc1);
  bindOpt("track_phi", &trk_phi);
  bindOpt("track_theta", &trk_theta);
  bindOpt("track_QoverP", &trk_qop);
  bindOpt("t_loc0", &t_loc0);
  bindOpt("t_loc1", &t_loc1);
  bindOpt("t_phi", &t_phi);
  bindOpt("t_theta", &t_theta);
  bindOpt("t_QoverP", &t_qop);
  const bool has_ratio = bindOpt("t_truthHitRatio", &t_hit_ratio);

  // Reference physical target-plane nominal sigmas for pull normalization
  constexpr double kSigmaY = 0.019;   // mm (fine bending axis)
  constexpr double kSigmaX = 0.90;    // mm (coarse axis)
  constexpr double kSigmaTy = 1.0e-4; // rad
  constexpr double kSigmaTx = 2.9e-4; // rad

  std::vector<double> v_dy, v_dx, v_dty, v_dtx, v_dqop, v_prel;
  std::vector<double> v_py, v_px, v_pty, v_ptx, v_pqop;

  const Long64_t nEntries = tr->GetEntries();
  out.n_events = nEntries;
  for (Long64_t i = 0; i < nEntries; ++i) {
    tr->GetEntry(i);
    if (!trk_loc0 || !trk_loc1 || !trk_phi || !trk_theta || !trk_qop) continue;
    const size_t nS = std::min({trk_loc0->size(), trk_loc1->size(), trk_phi->size(),
                                trk_theta->size(), trk_qop->size()});
    out.n_seeds_total += static_cast<Long64_t>(nS);
    if (!t_loc0 || !t_loc1 || !t_phi || !t_theta || !t_qop) continue;
    const size_t nM = std::min({nS, t_loc0->size(), t_loc1->size(), t_phi->size(),
                                t_theta->size(), t_qop->size()});
    for (size_t s = 0; s < nM; ++s) {
      if (has_ratio && t_hit_ratio && s < t_hit_ratio->size() && (*t_hit_ratio)[s] < purity_min) continue;
      const double tq = static_cast<double>((*t_qop)[s]);
      const double sq = static_cast<double>((*trk_qop)[s]);
      if (!std::isfinite(tq) || std::abs(tq) <= 0.0 || !std::isfinite(sq) || std::abs(sq) <= 0.0) continue;

      ++out.n_seeds_matched;
      // On FASER target PlaneSurface: loc0 = +y_F (fine), loc1 = +x_F (coarse) in both frames
      const double dy = static_cast<double>((*trk_loc0)[s]) - static_cast<double>((*t_loc0)[s]);
      const double dx = static_cast<double>((*trk_loc1)[s]) - static_cast<double>((*t_loc1)[s]);
      double tx_s = 0.0, ty_s = 0.0, tx_t = 0.0, ty_t = 0.0;
      activeDirToFaserSlopes((*trk_phi)[s], (*trk_theta)[s], geometry_rotation, tx_s, ty_s);
      activeDirToFaserSlopes((*t_phi)[s], (*t_theta)[s], geometry_rotation, tx_t, ty_t);
      const double dty = ty_s - ty_t;
      const double dtx = tx_s - tx_t;
      const double dqop = sq - tq;
      const double p_rel = (std::abs(tq) / std::abs(sq)) - 1.0;

      v_dy.push_back(dy);
      v_dx.push_back(dx);
      v_dty.push_back(dty);
      v_dtx.push_back(dtx);
      v_dqop.push_back(dqop);
      v_prel.push_back(p_rel);

      v_py.push_back(dy / kSigmaY);
      v_px.push_back(dx / kSigmaX);
      v_pty.push_back(dty / kSigmaTy);
      v_ptx.push_back(dtx / kSigmaTx);
      v_pqop.push_back(dqop / (0.1 * std::abs(tq)));

      out.hist_res_ty.fill(dty);
      out.hist_res_tx.fill(dtx);
      out.hist_res_p_rel.fill(p_rel);
      out.hist_pull_ty.fill(dty / kSigmaTy);
      out.hist_pull_tx.fill(dtx / kSigmaTx);
    }
  }

  out.res_y_mm = computeDistStats(std::move(v_dy));
  out.res_x_mm = computeDistStats(std::move(v_dx));
  out.res_ty = computeDistStats(std::move(v_dty));
  out.res_tx = computeDistStats(std::move(v_dtx));
  out.res_qop = computeDistStats(std::move(v_dqop));
  out.res_p_rel = computeDistStats(std::move(v_prel));
  out.pull_y = computeDistStats(std::move(v_py));
  out.pull_x = computeDistStats(std::move(v_px));
  out.pull_ty = computeDistStats(std::move(v_pty));
  out.pull_tx = computeDistStats(std::move(v_ptx));
  out.pull_qop = computeDistStats(std::move(v_pqop));
  return out;
}

struct McNemar2x2 {
  Long64_t both_pass = 0;
  Long64_t gained = 0;
  Long64_t lost = 0;
  Long64_t both_fail = 0;
  void add(bool ref_pass, bool test_pass) {
    if (ref_pass && test_pass) ++both_pass;
    else if (!ref_pass && test_pass) ++gained;
    else if (ref_pass && !test_pass) ++lost;
    else ++both_fail;
  }
};

struct EventClusterRecord {
  uint64_t event_key_hash = 0;
  Long64_t source_entry = 0;
  int n_pairs = 0;
  double sum_d_abs_p_err = 0.0;
  double sum_d_chi2_ndof = 0.0;
  double sum_d_half_tail = 0.0;
  double sum_d_misid = 0.0;
};

struct PairedMetrics {
  bool present = false;
  bool is_data = false;
  bool hit_info_available = false;
  Long64_t n_events_compared = 0;
  Long64_t n_fingerprint_mismatches = 0;

  // Subset 1: Unconditional 4x4 transition matrix on fixed fiducial denominator
  // States: 0=Good+CorrectQ, 1=Good+WrongQ, 2=Reco+FailQual, 3=Unreco
  std::array<std::array<Long64_t, 4>, 4> trans_4x4{};
  McNemar2x2 mcnemar_eff_good;
  McNemar2x2 mcnemar_eff_good_correct_q;
  McNemar2x2 mcnemar_half_tail;
  McNemar2x2 mcnemar_charge_misid;

  // Subset 2: Common Intersection (A cap B)
  Long64_t n_common = 0;
  std::vector<double> common_d_abs_p_err;
  std::vector<double> common_d_p_ratio;
  std::vector<double> common_d_chi2_ndof;
  std::vector<double> common_d_abs_pull_qop;
  std::vector<EventClusterRecord> common_clusters;

  // Subset 3: Exact Same-Hit (J == 1.0) vs Hit-Reassigned (J < 1.0) + Gained / Lost
  Long64_t n_exact_same_hit = 0;
  Long64_t n_hit_reassigned = 0;
  Long64_t n_gained_tracks = 0;
  Long64_t n_lost_tracks = 0;
  std::vector<double> same_hit_d_abs_p_err;
  std::vector<double> same_hit_d_chi2_ndof;
  std::vector<double> same_hit_d_p_rel_ab;  // (p_B - p_A) / p_A for data or MC
  std::vector<double> reassigned_d_abs_p_err;
  std::vector<double> reassigned_d_chi2_ndof;
  std::vector<double> reassigned_d_p_rel_ab;
  Long64_t data_same_hit_q_flip = 0;
  Long64_t data_reassigned_q_flip = 0;
  std::vector<EventClusterRecord> same_hit_clusters;
};

PairedMetrics computePairedMetrics(
    const SummaryLoadResult& ref_data,
    const SummaryLoadResult& test_data,
    const std::string& dataset_id,
    const std::string& file_id,
    bool is_data) {
  PairedMetrics pm;
  pm.present = true;
  pm.is_data = is_data;
  pm.hit_info_available = ref_data.has_hit_ids && test_data.has_hit_ids;

  if (ref_data.events.size() != test_data.events.size()) {
    throw std::runtime_error("Paired entry count mismatch: ref=" +
                             std::to_string(ref_data.events.size()) + " test=" +
                             std::to_string(test_data.events.size()));
  }

  const size_t nEvt = ref_data.events.size();
  pm.n_events_compared = static_cast<Long64_t>(nEvt);

  for (size_t i = 0; i < nEvt; ++i) {
    const EventData& ea = ref_data.events[i];
    const EventData& eb = test_data.events[i];

    // Strict event identity & physical fingerprint verification
    if (ea.source_entry != eb.source_entry) {
      ++pm.n_fingerprint_mismatches;
      continue;
    }
    if (is_data) {
      if (ea.event_nr != eb.event_nr) {
        ++pm.n_fingerprint_mismatches;
        continue;
      }
    } else {
      bool keys_match = (ea.fid_truth_p.size() == eb.fid_truth_p.size()) &&
                        (ea.lead_truth_p_centi_mev == eb.lead_truth_p_centi_mev);
      if (keys_match) {
        for (const auto& kv : ea.fid_truth_p) {
          if (eb.fid_truth_p.find(kv.first) == eb.fid_truth_p.end() ||
              eb.particle_state.find(kv.first) == eb.particle_state.end()) {
            keys_match = false;
            break;
          }
        }
      }
      if (!keys_match) {
        ++pm.n_fingerprint_mismatches;
        continue;
      }
    }

    const uint64_t evt_hash = fnv1a64(dataset_id + "|" + file_id + "|" + std::to_string(ea.source_entry));

    if (!is_data) {
      EventClusterRecord cl_common;
      cl_common.event_key_hash = evt_hash;
      cl_common.source_entry = ea.source_entry;

      EventClusterRecord cl_same;
      cl_same.event_key_hash = evt_hash;
      cl_same.source_entry = ea.source_entry;

      for (const auto& kv : ea.fid_truth_p) {
        const uint64_t bc = kv.first;
        const double p_fid = kv.second;
        const int sa = ea.particle_state.at(bc);
        const int sb = eb.particle_state.at(bc);
        ++pm.trans_4x4[sa][sb];

        const bool a_good = (sa == 0 || sa == 1);
        const bool b_good = (sb == 0 || sb == 1);
        pm.mcnemar_eff_good.add(a_good, b_good);
        pm.mcnemar_eff_good_correct_q.add(sa == 0, sb == 0);

        if (!a_good && b_good) ++pm.n_gained_tracks;
        if (a_good && !b_good) ++pm.n_lost_tracks;

        if (a_good && b_good) {
          const auto& ta = ea.tracks[ea.best_good_idx.at(bc)];
          const auto& tb = eb.tracks[eb.best_good_idx.at(bc)];
          const double pt_a = (std::isfinite(ta.t_p) && ta.t_p > 0.0) ? ta.t_p : p_fid;
          const double pt_b = (std::isfinite(tb.t_p) && tb.t_p > 0.0) ? tb.t_p : p_fid;
          const double ra = ta.p_reco / pt_a;
          const double rb = tb.p_reco / pt_b;
          const double ea_err = std::abs(ra - 1.0);
          const double eb_err = std::abs(rb - 1.0);
          const double d_abs_err = eb_err - ea_err;
          const double d_pratio = rb - ra;
          const double d_chi2 = tb.chi2_ndof - ta.chi2_ndof;
          const double d_abs_pull = (std::isfinite(ta.pull_qop) && std::isfinite(tb.pull_qop))
                                        ? (std::abs(tb.pull_qop) - std::abs(ta.pull_qop))
                                        : std::numeric_limits<double>::quiet_NaN();
          const double d_p_rel_ab = (ta.p_reco > 0.0) ? ((tb.p_reco - ta.p_reco) / ta.p_reco)
                                                      : std::numeric_limits<double>::quiet_NaN();

          const bool a_tail = (ra < 0.5);
          const bool b_tail = (rb < 0.5);
          pm.mcnemar_half_tail.add(a_tail, b_tail);

          const bool a_mis = (sa == 1);
          const bool b_mis = (sb == 1);
          pm.mcnemar_charge_misid.add(a_mis, b_mis);

          ++pm.n_common;
          pm.common_d_abs_p_err.push_back(d_abs_err);
          pm.common_d_p_ratio.push_back(d_pratio);
          pm.common_d_chi2_ndof.push_back(d_chi2);
          if (std::isfinite(d_abs_pull)) pm.common_d_abs_pull_qop.push_back(d_abs_pull);

          ++cl_common.n_pairs;
          cl_common.sum_d_abs_p_err += d_abs_err;
          cl_common.sum_d_chi2_ndof += d_chi2;
          cl_common.sum_d_half_tail += (static_cast<int>(b_tail) - static_cast<int>(a_tail));
          cl_common.sum_d_misid += (static_cast<int>(b_mis) - static_cast<int>(a_mis));

          if (pm.hit_info_available && !ta.hit_ids.empty() && !tb.hit_ids.empty()) {
            const bool exact = (ta.hit_ids == tb.hit_ids);
            if (exact) {
              ++pm.n_exact_same_hit;
              pm.same_hit_d_abs_p_err.push_back(d_abs_err);
              pm.same_hit_d_chi2_ndof.push_back(d_chi2);
              if (std::isfinite(d_p_rel_ab)) pm.same_hit_d_p_rel_ab.push_back(d_p_rel_ab);
              ++cl_same.n_pairs;
              cl_same.sum_d_abs_p_err += d_abs_err;
              cl_same.sum_d_chi2_ndof += d_chi2;
              cl_same.sum_d_half_tail += (static_cast<int>(b_tail) - static_cast<int>(a_tail));
              cl_same.sum_d_misid += (static_cast<int>(b_mis) - static_cast<int>(a_mis));
            } else {
              ++pm.n_hit_reassigned;
              pm.reassigned_d_abs_p_err.push_back(d_abs_err);
              pm.reassigned_d_chi2_ndof.push_back(d_chi2);
              if (std::isfinite(d_p_rel_ab)) pm.reassigned_d_p_rel_ab.push_back(d_p_rel_ab);
            }
          }
        }
      }
      if (cl_common.n_pairs > 0) pm.common_clusters.push_back(cl_common);
      if (cl_same.n_pairs > 0) pm.same_hit_clusters.push_back(cl_same);
    } else {
      // Real-data DataTrackKey: 1-to-1 maximum-weight Jaccard matching (J >= 0.5) on Good95 tracks
      std::vector<int> good_a, good_b;
      for (size_t k = 0; k < ea.tracks.size(); ++k)
        if (ea.tracks[k].is_good95) good_a.push_back(static_cast<int>(k));
      for (size_t k = 0; k < eb.tracks.size(); ++k)
        if (eb.tracks[k].is_good95) good_b.push_back(static_cast<int>(k));

      struct PairCand {
        double j;
        int ia;
        int ib;
      };
      std::vector<PairCand> cands;
      if (pm.hit_info_available) {
        for (int ia : good_a) {
          for (int ib : good_b) {
            const double jac = jaccardSimilarity(ea.tracks[ia].hit_ids, eb.tracks[ib].hit_ids);
            if (jac >= 0.5) {
              cands.push_back({jac, ia, ib});
            }
          }
        }
      }
      std::sort(cands.begin(), cands.end(), [](const PairCand& x, const PairCand& y) {
        if (x.j != y.j) return x.j > y.j;
        if (x.ia != y.ia) return x.ia < y.ia;
        return x.ib < y.ib;
      });
      std::unordered_set<int> used_a, used_b;
      EventClusterRecord cl_common;
      cl_common.event_key_hash = evt_hash;
      cl_common.source_entry = ea.source_entry;

      for (const auto& c : cands) {
        if (used_a.count(c.ia) || used_b.count(c.ib)) continue;
        used_a.insert(c.ia);
        used_b.insert(c.ib);
        const auto& ta = ea.tracks[c.ia];
        const auto& tb = eb.tracks[c.ib];
        const double d_chi2 = tb.chi2_ndof - ta.chi2_ndof;
        const double d_p_rel = (ta.p_reco > 0.0) ? ((tb.p_reco - ta.p_reco) / ta.p_reco)
                                                 : std::numeric_limits<double>::quiet_NaN();
        const bool q_flip = (ta.q_reco != tb.q_reco);

        ++pm.n_common;
        pm.common_d_chi2_ndof.push_back(d_chi2);
        ++cl_common.n_pairs;
        cl_common.sum_d_chi2_ndof += d_chi2;
        cl_common.sum_d_misid += q_flip ? 1.0 : 0.0;

        if (c.j >= 1.0 - 1.0e-12) {
          ++pm.n_exact_same_hit;
          pm.same_hit_d_chi2_ndof.push_back(d_chi2);
          if (std::isfinite(d_p_rel)) pm.same_hit_d_p_rel_ab.push_back(d_p_rel);
          if (q_flip) ++pm.data_same_hit_q_flip;
        } else {
          ++pm.n_hit_reassigned;
          pm.reassigned_d_chi2_ndof.push_back(d_chi2);
          if (std::isfinite(d_p_rel)) pm.reassigned_d_p_rel_ab.push_back(d_p_rel);
          if (q_flip) ++pm.data_reassigned_q_flip;
        }
      }
      pm.n_lost_tracks += static_cast<Long64_t>(good_a.size() - used_a.size());
      pm.n_gained_tracks += static_cast<Long64_t>(good_b.size() - used_b.size());
      if (cl_common.n_pairs > 0) pm.common_clusters.push_back(cl_common);
    }
  }

  if (pm.n_fingerprint_mismatches > 0) {
    throw std::runtime_error("Event fingerprint mismatch between paired arms: count=" +
                             std::to_string(pm.n_fingerprint_mismatches));
  }
  return pm;
}

struct Config {
  std::string mode = "single";
  std::string summaryRoot;
  std::string refSummaryRoot;
  std::string statesRoot;
  std::string seedRoot;
  std::string outputJson;
  std::string datasetId = "unknown";
  std::string fileId = "f00";
  std::string armId = "unknown";
  std::string refArmId;
  Long64_t skipEvents = 0;
  Long64_t expectedEvents = -1;
  bool isData = false;
  bool geometryRotation = false;
  bool refGeometryRotation = false;
  double purityMin = 0.7;
  int threads = 1;
};

Config parseArgs(int argc, char** argv) {
  Config cfg;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    auto needVal = [&](const std::string& flag) -> std::string {
      if (i + 1 >= argc) throw std::runtime_error("Missing value for " + flag);
      return argv[++i];
    };
    if (a == "--mode") cfg.mode = needVal(a);
    else if (a == "--summary-root" || a == "--input") cfg.summaryRoot = needVal(a);
    else if (a == "--ref-summary-root") cfg.refSummaryRoot = needVal(a);
    else if (a == "--states-root") cfg.statesRoot = needVal(a);
    else if (a == "--seed-root") cfg.seedRoot = needVal(a);
    else if (a == "--output-json") cfg.outputJson = needVal(a);
    else if (a == "--dataset-id") cfg.datasetId = needVal(a);
    else if (a == "--file-id") cfg.fileId = needVal(a);
    else if (a == "--arm-id") cfg.armId = needVal(a);
    else if (a == "--ref-arm-id") cfg.refArmId = needVal(a);
    else if (a == "--skip-events") cfg.skipEvents = std::stoll(needVal(a));
    else if (a == "--expected-events") cfg.expectedEvents = std::stoll(needVal(a));
    else if (a == "--is-data") cfg.isData = (std::stoi(needVal(a)) != 0);
    else if (a == "--geometry-rotation") cfg.geometryRotation = (std::stoi(needVal(a)) != 0);
    else if (a == "--ref-geometry-rotation") cfg.refGeometryRotation = (std::stoi(needVal(a)) != 0);
    else if (a == "--purity-min") cfg.purityMin = std::stod(needVal(a));
    else if (a == "--threads") cfg.threads = std::max(1, std::stoi(needVal(a)));
    else throw std::runtime_error("Unknown argument: " + a);
  }
  if (cfg.summaryRoot.empty() || cfg.outputJson.empty()) {
    throw std::runtime_error("Both --summary-root and --output-json are required");
  }
  if (cfg.mode != "single" && cfg.mode != "paired") {
    throw std::runtime_error("--mode must be 'single' or 'paired'");
  }
  if (cfg.mode == "paired" && cfg.refSummaryRoot.empty()) {
    throw std::runtime_error("--mode paired requires --ref-summary-root");
  }
  return cfg;
}

void writeMcNemarJson(std::ostream& os, const McNemar2x2& m) {
  os << "{\"both_pass\": " << m.both_pass
     << ", \"gained\": " << m.gained
     << ", \"lost\": " << m.lost
     << ", \"both_fail\": " << m.both_fail << "}";
}

void writeClustersJson(std::ostream& os, const std::vector<EventClusterRecord>& vec) {
  os << "[";
  for (size_t i = 0; i < vec.size(); ++i) {
    if (i > 0) os << ",";
    const auto& c = vec[i];
    os << "[" << c.event_key_hash << "," << c.source_entry << "," << c.n_pairs << ","
       << jsonFloat(c.sum_d_abs_p_err) << "," << jsonFloat(c.sum_d_chi2_ndof) << ","
       << jsonFloat(c.sum_d_half_tail) << "," << jsonFloat(c.sum_d_misid) << "]";
  }
  os << "]";
}

}  // namespace

int main(int argc, char** argv) {
  try {
    const Config cfg = parseArgs(argc, argv);
#ifdef _OPENMP
    omp_set_num_threads(cfg.threads);
#endif

    SummaryLoadResult main_data = loadSummaryTree(
        cfg.summaryRoot, cfg.skipEvents, cfg.expectedEvents,
        cfg.isData, cfg.geometryRotation, cfg.purityMin);

    States9LayerResult states_res = reduceStates9Layer(cfg.statesRoot);
    SeedReduceResult seed_res = reduceSeedTree(cfg.seedRoot, cfg.geometryRotation, cfg.purityMin);

    PairedMetrics paired_res;
    if (cfg.mode == "paired") {
      SummaryLoadResult ref_data = loadSummaryTree(
          cfg.refSummaryRoot, cfg.skipEvents, cfg.expectedEvents,
          cfg.isData, cfg.refGeometryRotation, cfg.purityMin);
      paired_res = computePairedMetrics(ref_data, main_data, cfg.datasetId, cfg.fileId, cfg.isData);
    }

    // Aggregate single-arm metrics (thread-safe parallel reduction over events if threads > 1)
    const size_t nEvt = main_data.events.size();

    Long64_t nFidTotal = 0;
    Long64_t nFidReco = 0;
    Long64_t nFidRecoP05 = 0;
    Long64_t nFidRecoP09 = 0;
    std::array<Long64_t, kNPBins> nFidTotalBin{};
    std::array<Long64_t, kNPBins> nFidRecoBin{};
    std::array<Long64_t, kNPBins> nMatchedBin{};
    std::array<Long64_t, kNPBins> nHalfTailBin{};
    std::array<Long64_t, kNPBins> nChargeDenomBin{};
    std::array<Long64_t, kNPBins> nChargeMisidBin{};

    Long64_t nTracksAll = 0;
    Long64_t nTracksRefitFailed = 0;
    Long64_t nTracksInvalidQop = 0;
    Long64_t nTracksGood95 = 0;
    Long64_t nTracksGood95Primary = 0;
    Long64_t nTracksGood95Duplicate = 0;
    Long64_t nTracksGood95Fake = 0;

    Long64_t nHalfTail = 0;
    Long64_t nTail08 = 0;
    Long64_t nChargeDenom = 0;
    Long64_t nChargeMisid = 0;
    Long64_t nChargePosDenom = 0;
    Long64_t nChargePosMisid = 0;
    Long64_t nChargeNegDenom = 0;
    Long64_t nChargeNegMisid = 0;

    Long64_t nEventsFid2 = 0;
    Long64_t nEventsGood2 = 0;
    Long64_t nEventsC2ROs = 0;
    Long64_t nEventsFid2Good2 = 0;
    Long64_t nEventsFid2C2ROs = 0;
    Long64_t nEventsFid2BothMatched = 0;

    Hist1D histPRatio(0.0, 2.0, 200);
    Hist1D histChi2Ndof(0.0, 25.0, 100);
    Hist1D histPullQop(-10.0, 10.0, 100);
    Hist1D histTanThetaY(-0.05, 0.05, 200);
    Hist1D histLegacyAngle(-0.05, 0.05, 200);

    std::vector<double> vecPRelErr;
    std::vector<double> vecChi2Ndof;
    std::vector<double> vecPullQop;
    vecPRelErr.reserve(nEvt);
    vecChi2Ndof.reserve(nEvt);
    vecPullQop.reserve(nEvt);

    uint64_t shard_fingerprint_hash = 14695981039346656037ULL;
    for (size_t i = 0; i < nEvt; ++i) {
      const auto& ev = main_data.events[i];
      shard_fingerprint_hash ^= static_cast<uint64_t>(ev.source_entry);
      shard_fingerprint_hash *= 1099511628211ULL;
      shard_fingerprint_hash ^= static_cast<uint64_t>(cfg.isData ? ev.event_nr : ev.lead_truth_p_centi_mev);
      shard_fingerprint_hash *= 1099511628211ULL;

      for (const auto& kv : ev.fid_truth_p) {
        ++nFidTotal;
        const int b = findPBin(kv.second);
        if (b >= 0) ++nFidTotalBin[b];
      }
      const bool hasFid2 = (ev.fid_truth_p.size() >= 2);
      if (hasFid2) ++nEventsFid2;

      std::unordered_set<uint64_t> matched_p05, matched_p09;
      int nGoodEvt = 0, nGoodPos = 0, nGoodNeg = 0;

      for (size_t t = 0; t < ev.tracks.size(); ++t) {
        const auto& trk = ev.tracks[t];
        ++nTracksAll;
        if (!trk.has_fit) ++nTracksRefitFailed;
        if (trk.is_invalid_qop) ++nTracksInvalidQop;
        if (!trk.is_good95) continue;

        ++nGoodEvt;
        ++nTracksGood95;
        if (trk.q_reco > 0) ++nGoodPos;
        else if (trk.q_reco < 0) ++nGoodNeg;

        histChi2Ndof.fill(trk.chi2_ndof);
        vecChi2Ndof.push_back(trk.chi2_ndof);
        histTanThetaY.fill(trk.tan_theta_y_phys);
        histLegacyAngle.fill(trk.legacy_angle);

        if (!cfg.isData) {
          auto it_fid = ev.fid_truth_p.find(trk.maj_bc);
          if (it_fid != ev.fid_truth_p.end()) {
            if (trk.purity >= 0.5) matched_p05.insert(trk.maj_bc);
            if (trk.purity >= 0.9) matched_p09.insert(trk.maj_bc);
          }
          if (it_fid == ev.fid_truth_p.end() || trk.purity < cfg.purityMin) {
            ++nTracksGood95Fake;
          } else {
            auto it_best = ev.best_good_idx.find(trk.maj_bc);
            if (it_best != ev.best_good_idx.end() && it_best->second == static_cast<int>(t)) {
              ++nTracksGood95Primary;
            } else {
              ++nTracksGood95Duplicate;
            }
          }
        }
      }

      if (!cfg.isData) {
        nFidRecoP05 += static_cast<Long64_t>(matched_p05.size());
        nFidRecoP09 += static_cast<Long64_t>(matched_p09.size());

        int nFidMatchedEvt = 0;
        for (const auto& kv : ev.fid_truth_p) {
          const uint64_t bc = kv.first;
          const double p_fid = kv.second;
          const int best_idx = ev.best_good_idx.at(bc);
          if (best_idx < 0) continue;

          ++nFidMatchedEvt;
          ++nFidReco;
          const int b = findPBin(p_fid);
          if (b >= 0) ++nFidRecoBin[b];

          const auto& trk = ev.tracks[best_idx];
          const double p_true = (std::isfinite(trk.t_p) && trk.t_p > 0.0) ? trk.t_p : p_fid;
          const double p_ratio = trk.p_reco / p_true;
          if (std::isfinite(p_ratio)) {
            histPRatio.fill(p_ratio);
            vecPRelErr.push_back(p_ratio - 1.0);
            if (b >= 0) ++nMatchedBin[b];
            if (p_ratio < 0.5) {
              ++nHalfTail;
              if (b >= 0) ++nHalfTailBin[b];
            }
            if (p_ratio < 0.8) ++nTail08;
          }
          if (trk.t_charge == +1 || trk.t_charge == -1) {
            ++nChargeDenom;
            if (b >= 0) ++nChargeDenomBin[b];
            const bool mis = (trk.q_reco != trk.t_charge);
            if (mis) {
              ++nChargeMisid;
              if (b >= 0) ++nChargeMisidBin[b];
            }
            if (trk.t_charge > 0) {
              ++nChargePosDenom;
              if (mis) ++nChargePosMisid;
            } else {
              ++nChargeNegDenom;
              if (mis) ++nChargeNegMisid;
            }
          }
          if (std::isfinite(trk.pull_qop)) {
            histPullQop.fill(trk.pull_qop);
            vecPullQop.push_back(trk.pull_qop);
          }
        }
        if (hasFid2 && nFidMatchedEvt >= 2) ++nEventsFid2BothMatched;
      }

      if (nGoodEvt >= 2) {
        ++nEventsGood2;
        if (hasFid2) ++nEventsFid2Good2;
      }
      if (nGoodPos >= 1 && nGoodNeg >= 1) {
        ++nEventsC2ROs;
        if (hasFid2) ++nEventsFid2C2ROs;
      }
    }

    const DistStats st_prel = computeDistStats(vecPRelErr);
    const DistStats st_chi2 = computeDistStats(vecChi2Ndof);
    const DistStats st_pull = computeDistStats(vecPullQop);

    std::ofstream ofs(cfg.outputJson);
    if (!ofs) throw std::runtime_error("Failed to write output JSON: " + cfg.outputJson);

    ofs << "{\n"
        << "  \"schema_version\": 1,\n"
        << "  \"status\": \"ok\",\n"
        << "  \"mode\": \"" << jsonEscape(cfg.mode) << "\",\n"
        << "  \"is_data\": " << (cfg.isData ? "true" : "false") << ",\n"
        << "  \"arm_id\": \"" << jsonEscape(cfg.armId) << "\",\n"
        << "  \"ref_arm_id\": \"" << jsonEscape(cfg.refArmId) << "\",\n"
        << "  \"geometry_rotation\": " << (cfg.geometryRotation ? "true" : "false") << ",\n"
        << "  \"event_key_spec\": {\n"
        << "    \"dataset_id\": \"" << jsonEscape(cfg.datasetId) << "\",\n"
        << "    \"canonical_file_id\": \"" << jsonEscape(cfg.fileId) << "\",\n"
        << "    \"skip_events\": " << cfg.skipEvents << ",\n"
        << "    \"n_events\": " << nEvt << ",\n"
        << "    \"entry_start\": " << cfg.skipEvents << ",\n"
        << "    \"entry_end_exclusive\": " << (cfg.skipEvents + static_cast<Long64_t>(nEvt)) << ",\n"
        << "    \"shard_fingerprint_hash\": \"" << shard_fingerprint_hash << "\"\n"
        << "  },\n"
        << "  \"effective_config_json\": "
        << (main_data.effective_config_json.empty() ? "null" : main_data.effective_config_json) << ",\n"
        << "  \"matching_policy\": {\n"
        << "    \"purity_min\": " << jsonFloat(cfg.purityMin) << ",\n"
        << "    \"canonical_barcode_mod\": 1000000,\n"
        << "    \"charge_in_primary_match\": false,\n"
        << "    \"reco_p_in_primary_match\": false\n"
        << "  },\n"
        << "  \"counts\": {\n"
        << "    \"n_events\": " << nEvt << ",\n"
        << "    \"n_length_mismatch_events\": " << main_data.n_length_mismatch_events << ",\n"
        << "    \"n_duplicate_event_nr\": " << main_data.n_duplicate_event_nr << ",\n"
        << "    \"n_fid_total\": " << nFidTotal << ",\n"
        << "    \"n_fid_reco\": " << nFidReco << ",\n"
        << "    \"n_fid_reco_p05\": " << nFidRecoP05 << ",\n"
        << "    \"n_fid_reco_p09\": " << nFidRecoP09 << ",\n"
        << "    \"n_tracks_all\": " << nTracksAll << ",\n"
        << "    \"n_tracks_refit_failed\": " << nTracksRefitFailed << ",\n"
        << "    \"n_tracks_invalid_qop\": " << nTracksInvalidQop << ",\n"
        << "    \"n_tracks_good95\": " << nTracksGood95 << ",\n"
        << "    \"n_tracks_good95_primary\": " << nTracksGood95Primary << ",\n"
        << "    \"n_tracks_good95_duplicate\": " << nTracksGood95Duplicate << ",\n"
        << "    \"n_tracks_good95_fake\": " << nTracksGood95Fake << ",\n"
        << "    \"n_half_tail\": " << nHalfTail << ",\n"
        << "    \"n_tail_08\": " << nTail08 << ",\n"
        << "    \"charge_denom\": " << nChargeDenom << ",\n"
        << "    \"charge_misid\": " << nChargeMisid << ",\n"
        << "    \"charge_pos_denom\": " << nChargePosDenom << ",\n"
        << "    \"charge_pos_misid\": " << nChargePosMisid << ",\n"
        << "    \"charge_neg_denom\": " << nChargeNegDenom << ",\n"
        << "    \"charge_neg_misid\": " << nChargeNegMisid << ",\n"
        << "    \"n_events_fid2\": " << nEventsFid2 << ",\n"
        << "    \"n_events_good2\": " << nEventsGood2 << ",\n"
        << "    \"n_events_c2r_os\": " << nEventsC2ROs << ",\n"
        << "    \"n_events_fid2_good2\": " << nEventsFid2Good2 << ",\n"
        << "    \"n_events_fid2_c2r_os\": " << nEventsFid2C2ROs << ",\n"
        << "    \"n_events_fid2_both_matched\": " << nEventsFid2BothMatched << "\n"
        << "  },\n"
        << "  \"distributions\": {\n"
        << "    \"p_rel_err\": ";
    writeDistStatsJson(ofs, st_prel);
    ofs << ",\n    \"chi2_ndof\": ";
    writeDistStatsJson(ofs, st_chi2);
    ofs << ",\n    \"pull_qop\": ";
    writeDistStatsJson(ofs, st_pull);
    ofs << "\n  },\n"
        << "  \"p_bins\": [\n";
    for (int b = 0; b < kNPBins; ++b) {
      ofs << "    {\"label\": \"" << kPBinLabels[b] << "\", \"p_low\": " << kPBins[b]
          << ", \"p_high\": " << kPBins[b + 1]
          << ", \"n_fid_total\": " << nFidTotalBin[b]
          << ", \"n_fid_reco\": " << nFidRecoBin[b]
          << ", \"n_matched\": " << nMatchedBin[b]
          << ", \"n_half_tail\": " << nHalfTailBin[b]
          << ", \"charge_denom\": " << nChargeDenomBin[b]
          << ", \"charge_misid\": " << nChargeMisidBin[b] << "}"
          << (b + 1 < kNPBins ? ",\n" : "\n");
    }
    ofs << "  ],\n"
        << "  \"histograms\": {\n"
        << "    \"p_ratio\": ";
    writeHistJson(ofs, histPRatio);
    ofs << ",\n    \"chi2_ndof\": ";
    writeHistJson(ofs, histChi2Ndof);
    ofs << ",\n    \"pull_qop\": ";
    writeHistJson(ofs, histPullQop);
    ofs << ",\n    \"tan_theta_y_phys\": ";
    writeHistJson(ofs, histTanThetaY);
    ofs << ",\n    \"legacy_angle\": ";
    writeHistJson(ofs, histLegacyAngle);
    ofs << "\n  },\n";

    // Exact test_pResolution 9-layer P/F/S histograms
    ofs << "  \"states_9layer\": {\n"
        << "    \"present\": " << (states_res.present ? "true" : "false") << ",\n"
        << "    \"macro_cut\": \"chi2Sum/NDF<20 && rMax_smt<90 && NDF>9\",\n"
        << "    \"n_tracks_total\": " << states_res.n_tracks_total << ",\n"
        << "    \"n_tracks_pass_macro_cut\": " << states_res.n_tracks_pass_macro_cut;
    if (states_res.present) {
      const std::array<const char*, 3> comp_names = {"prt", "flt", "smt"};
      ofs << ",\n    \"layers\": {\n";
      bool first_entry = true;
      for (int c = 0; c < 3; ++c) {
        for (int s = 0; s < 3; ++s) {
          for (int l = 0; l < 3; ++l) {
            if (!first_entry) ofs << ",\n";
            first_entry = false;
            ofs << "      \"" << comp_names[c] << "_st" << (s + 1) << "_l" << l << "\": ";
            writeHistJson(ofs, states_res.hists[c][s][l]);
          }
        }
      }
      ofs << "\n    }\n";
    } else {
      ofs << "\n";
    }
    ofs << "  },\n";

    // Seed residuals & pulls on physical FASER target plane
    ofs << "  \"seed_metrics\": {\n"
        << "    \"present\": " << (seed_res.present ? "true" : "false") << ",\n"
        << "    \"reference_frame\": \"physical_FASER_target_plane\",\n"
        << "    \"n_events\": " << seed_res.n_events << ",\n"
        << "    \"n_seeds_total\": " << seed_res.n_seeds_total << ",\n"
        << "    \"n_seeds_matched\": " << seed_res.n_seeds_matched;
    if (seed_res.present) {
      ofs << ",\n    \"res_y_mm\": "; writeDistStatsJson(ofs, seed_res.res_y_mm);
      ofs << ",\n    \"res_x_mm\": "; writeDistStatsJson(ofs, seed_res.res_x_mm);
      ofs << ",\n    \"res_ty\": "; writeDistStatsJson(ofs, seed_res.res_ty);
      ofs << ",\n    \"res_tx\": "; writeDistStatsJson(ofs, seed_res.res_tx);
      ofs << ",\n    \"res_qop\": "; writeDistStatsJson(ofs, seed_res.res_qop);
      ofs << ",\n    \"res_p_rel\": "; writeDistStatsJson(ofs, seed_res.res_p_rel);
      ofs << ",\n    \"pull_y\": "; writeDistStatsJson(ofs, seed_res.pull_y);
      ofs << ",\n    \"pull_x\": "; writeDistStatsJson(ofs, seed_res.pull_x);
      ofs << ",\n    \"pull_ty\": "; writeDistStatsJson(ofs, seed_res.pull_ty);
      ofs << ",\n    \"pull_tx\": "; writeDistStatsJson(ofs, seed_res.pull_tx);
      ofs << ",\n    \"pull_qop\": "; writeDistStatsJson(ofs, seed_res.pull_qop);
      ofs << ",\n    \"hist_res_ty\": "; writeHistJson(ofs, seed_res.hist_res_ty);
      ofs << ",\n    \"hist_res_tx\": "; writeHistJson(ofs, seed_res.hist_res_tx);
      ofs << ",\n    \"hist_res_p_rel\": "; writeHistJson(ofs, seed_res.hist_res_p_rel);
      ofs << ",\n    \"hist_pull_ty\": "; writeHistJson(ofs, seed_res.hist_pull_ty);
      ofs << ",\n    \"hist_pull_tx\": "; writeHistJson(ofs, seed_res.hist_pull_tx);
      ofs << "\n";
    } else {
      ofs << "\n";
    }
    ofs << "  },\n";

    // Paired 3-subset deconfounded tables
    ofs << "  \"paired\": {\n"
        << "    \"present\": " << (paired_res.present ? "true" : "false");
    if (paired_res.present) {
      ofs << ",\n    \"hit_info_available\": " << (paired_res.hit_info_available ? "true" : "false")
          << ",\n    \"n_events_compared\": " << paired_res.n_events_compared
          << ",\n    \"n_fingerprint_mismatches\": " << paired_res.n_fingerprint_mismatches
          << ",\n    \"subset1_transition_4x4\": [\n";
      for (int r = 0; r < 4; ++r) {
        ofs << "      [" << paired_res.trans_4x4[r][0] << ", " << paired_res.trans_4x4[r][1]
            << ", " << paired_res.trans_4x4[r][2] << ", " << paired_res.trans_4x4[r][3] << "]"
            << (r < 3 ? ",\n" : "\n");
      }
      ofs << "    ],\n"
          << "    \"mcnemar_eff_good\": "; writeMcNemarJson(ofs, paired_res.mcnemar_eff_good);
      ofs << ",\n    \"mcnemar_eff_good_correct_q\": "; writeMcNemarJson(ofs, paired_res.mcnemar_eff_good_correct_q);
      ofs << ",\n    \"mcnemar_half_tail\": "; writeMcNemarJson(ofs, paired_res.mcnemar_half_tail);
      ofs << ",\n    \"mcnemar_charge_misid\": "; writeMcNemarJson(ofs, paired_res.mcnemar_charge_misid);
      ofs << ",\n    \"subset2_common_intersection\": {\n"
          << "      \"n_pairs\": " << paired_res.n_common << ",\n"
          << "      \"delta_abs_p_err\": "; writeDistStatsJson(ofs, computeDistStats(paired_res.common_d_abs_p_err));
      ofs << ",\n      \"delta_p_ratio\": "; writeDistStatsJson(ofs, computeDistStats(paired_res.common_d_p_ratio));
      ofs << ",\n      \"delta_chi2_ndof\": "; writeDistStatsJson(ofs, computeDistStats(paired_res.common_d_chi2_ndof));
      ofs << ",\n      \"delta_abs_pull_qop\": "; writeDistStatsJson(ofs, computeDistStats(paired_res.common_d_abs_pull_qop));
      ofs << ",\n      \"event_clusters\": "; writeClustersJson(ofs, paired_res.common_clusters);
      ofs << "\n    },\n"
          << "    \"subset3_hit_identity\": {\n"
          << "      \"n_exact_same_hit\": " << paired_res.n_exact_same_hit << ",\n"
          << "      \"n_hit_reassigned\": " << paired_res.n_hit_reassigned << ",\n"
          << "      \"n_gained_tracks\": " << paired_res.n_gained_tracks << ",\n"
          << "      \"n_lost_tracks\": " << paired_res.n_lost_tracks << ",\n"
          << "      \"data_same_hit_q_flip\": " << paired_res.data_same_hit_q_flip << ",\n"
          << "      \"data_reassigned_q_flip\": " << paired_res.data_reassigned_q_flip << ",\n"
          << "      \"same_hit_delta_abs_p_err\": "; writeDistStatsJson(ofs, computeDistStats(paired_res.same_hit_d_abs_p_err));
      ofs << ",\n      \"same_hit_delta_chi2_ndof\": "; writeDistStatsJson(ofs, computeDistStats(paired_res.same_hit_d_chi2_ndof));
      ofs << ",\n      \"same_hit_delta_p_rel_ab\": "; writeDistStatsJson(ofs, computeDistStats(paired_res.same_hit_d_p_rel_ab));
      ofs << ",\n      \"reassigned_delta_abs_p_err\": "; writeDistStatsJson(ofs, computeDistStats(paired_res.reassigned_d_abs_p_err));
      ofs << ",\n      \"reassigned_delta_chi2_ndof\": "; writeDistStatsJson(ofs, computeDistStats(paired_res.reassigned_d_chi2_ndof));
      ofs << ",\n      \"reassigned_delta_p_rel_ab\": "; writeDistStatsJson(ofs, computeDistStats(paired_res.reassigned_d_p_rel_ab));
      ofs << ",\n      \"same_hit_event_clusters\": "; writeClustersJson(ofs, paired_res.same_hit_clusters);
      ofs << "\n    }\n";
    } else {
      ofs << "\n";
    }
    ofs << "  }\n}\n";

    std::cout << "mr_matrix_reduce OK: arm=" << cfg.armId
              << " events=" << nEvt
              << " fid=" << nFidReco << "/" << nFidTotal
              << " good95=" << nTracksGood95
              << " fake=" << nTracksGood95Fake
              << " dup=" << nTracksGood95Duplicate
              << " tail=" << nHalfTail << "/" << nTracksGood95Primary
              << " misid=" << nChargeMisid << "/" << nChargeDenom << "\n";
    return 0;
  } catch (const std::exception& ex) {
    std::cerr << "ERROR: " << ex.what() << "\n";
    return 1;
  }
}
