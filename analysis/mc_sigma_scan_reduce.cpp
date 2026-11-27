// Compile inside Athena 24.0.41 environment:
//   g++ -O3 -std=c++17 -Wall -Wextra analysis/mc_sigma_scan_reduce.cpp -o mc_sigma_scan_reduce $(root-config --cflags --libs)
//
// Reduces raw RootTrajectorySummaryWriterTool output (`tree`) into a tiny (<15 KB) per-shard
// JSON file with exact counts, p-binned efficiency, momentum core/tail histograms, charge misID,
// chi2/ndof, and 2-track opposite-sign c2R event metrics for Stage 09 Phase 3 operating-point scans.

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
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace {

constexpr int kNPBins = 5;
const std::array<double, kNPBins + 1> kPBins = {0.0, 20.0, 50.0, 100.0, 300.0, 1.0e9};
const std::array<const char*, kNPBins> kPBinLabels = {"<20", "20-50", "50-100", "100-300", ">300"};

int findPBin(double pGeV) {
  if (!std::isfinite(pGeV) || pGeV < 0.0) return -1;
  for (int b = 0; b < kNPBins; ++b) {
    if (pGeV >= kPBins[b] && pGeV < kPBins[b + 1]) return b;
  }
  return kNPBins - 1;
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
  double xmin;
  double xmax;
  int nbins;
  std::vector<Long64_t> counts;
  Long64_t underflow = 0;
  Long64_t overflow = 0;

  Hist1D(double lo, double hi, int n) : xmin(lo), xmax(hi), nbins(n), counts(n, 0) {}

  void fill(double x) {
    if (!std::isfinite(x)) return;
    if (x < xmin) {
      ++underflow;
    } else if (x >= xmax) {
      ++overflow;
    } else {
      int idx = static_cast<int>((x - xmin) / (xmax - xmin) * nbins);
      if (idx < 0) idx = 0;
      if (idx >= nbins) idx = nbins - 1;
      ++counts[idx];
    }
  }
};

struct Config {
  std::string inputPath;
  std::string outputJsonPath;
  int dsid = 0;
  std::string pointLabel;
  double sigmaPhi = 0.0;
  double sigmaTheta = 0.0;
  Long64_t expectedEvents = -1;
};

Config parseArgs(int argc, char** argv) {
  Config cfg;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    auto needVal = [&](const std::string& flag) -> std::string {
      if (i + 1 >= argc) throw std::runtime_error("Missing value for " + flag);
      return argv[++i];
    };
    if (a == "--input") cfg.inputPath = needVal(a);
    else if (a == "--output-json") cfg.outputJsonPath = needVal(a);
    else if (a == "--dsid") cfg.dsid = std::stoi(needVal(a));
    else if (a == "--point-label") cfg.pointLabel = needVal(a);
    else if (a == "--sigma-phi") cfg.sigmaPhi = std::stod(needVal(a));
    else if (a == "--sigma-theta") cfg.sigmaTheta = std::stod(needVal(a));
    else if (a == "--expected-events") cfg.expectedEvents = std::stoll(needVal(a));
    else throw std::runtime_error("Unknown argument: " + a);
  }
  if (cfg.inputPath.empty() || cfg.outputJsonPath.empty()) {
    throw std::runtime_error("Both --input and --output-json are required");
  }
  return cfg;
}

}  // namespace

int main(int argc, char** argv) {
  try {
    const Config cfg = parseArgs(argc, argv);

    TFile* inFile = TFile::Open(cfg.inputPath.c_str(), "READ");
    if (!inFile || inFile->IsZombie()) {
      std::cerr << "ERROR: Failed to open input ROOT file: " << cfg.inputPath << "\n";
      return 2;
    }
    TTree* tr = dynamic_cast<TTree*>(inFile->Get("tree"));
    if (!tr) {
      std::cerr << "ERROR: Missing TTree 'tree' in " << cfg.inputPath << "\n";
      inFile->Close();
      return 3;
    }

    const Long64_t nEntries = tr->GetEntries();
    if (cfg.expectedEvents > 0 && nEntries != cfg.expectedEvents) {
      std::cerr << "ERROR: Entry mismatch: expected " << cfg.expectedEvents << ", got " << nEntries << "\n";
      inFile->Close();
      return 4;
    }

    tr->SetBranchStatus("*", 0);
    auto enableBranch = [&](const char* name, void* addr) {
      if (!tr->GetBranch(name)) {
        throw std::runtime_error(std::string("Missing branch: ") + name);
      }
      tr->SetBranchStatus(name, 1);
      if (tr->SetBranchAddress(name, addr) < 0) {
        throw std::runtime_error(std::string("Failed SetBranchAddress: ") + name);
      }
    };

    std::vector<uint64_t>* siHitParticleId = nullptr;
    std::vector<int>* siHitParticleIsFiducial = nullptr;
    std::vector<double>* siHitParticleP = nullptr;  // MeV

    std::vector<unsigned int>* nMeasurements = nullptr;
    std::vector<float>* chi2Sum = nullptr;
    std::vector<unsigned int>* NDF = nullptr;
    std::vector<double>* rMax_hit = nullptr;
    std::vector<unsigned int>* nMajorityHits = nullptr;
    std::vector<uint64_t>* majorityParticleId = nullptr;
    std::vector<int>* t_charge = nullptr;
    std::vector<float>* t_p = nullptr;  // GeV (properly cleared in RootTrajectorySummaryWriterTool)
    std::vector<bool>* hasFittedParams = nullptr;
    std::vector<float>* eQOP_fit = nullptr;  // GeV^-1
    std::vector<float>* pull_eQOP_fit = nullptr;

    enableBranch("siHitParticleId", &siHitParticleId);
    enableBranch("siHitParticleIsFiducial", &siHitParticleIsFiducial);
    enableBranch("siHitParticleP", &siHitParticleP);

    enableBranch("nMeasurements", &nMeasurements);
    enableBranch("chi2Sum", &chi2Sum);
    enableBranch("NDF", &NDF);
    enableBranch("rMax_hit", &rMax_hit);
    enableBranch("nMajorityHits", &nMajorityHits);
    enableBranch("majorityParticleId", &majorityParticleId);
    enableBranch("t_charge", &t_charge);
    enableBranch("t_p", &t_p);
    enableBranch("hasFittedParams", &hasFittedParams);
    enableBranch("eQOP_fit", &eQOP_fit);
    enableBranch("pull_eQOP_fit", &pull_eQOP_fit);

    constexpr double kMeV2GeV = 1.0e-3;

    // Aggregate counters
    Long64_t nFidTotal = 0;
    Long64_t nFidReco = 0;
    std::array<Long64_t, kNPBins> nFidTotalBin{};
    std::array<Long64_t, kNPBins> nFidRecoBin{};

    Long64_t nTracksAll = 0;
    Long64_t nTracksGood95 = 0;
    Long64_t nTracksGood95Matched = 0;
    Long64_t nHalfTail = 0;
    std::array<Long64_t, kNPBins> nMatchedBin{};
    std::array<Long64_t, kNPBins> nHalfTailBin{};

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
    Long64_t nLengthMismatchEvents = 0;

    Hist1D histPRatio(0.0, 2.0, 200);
    Hist1D histChi2Ndof(0.0, 25.0, 100);
    Hist1D histPullQop(-10.0, 10.0, 100);

    std::vector<double> vecPRatioErr;
    std::vector<double> vecChi2Ndof;
    std::vector<double> vecPullQop;
    vecPRatioErr.reserve(static_cast<size_t>(nEntries));
    vecChi2Ndof.reserve(static_cast<size_t>(nEntries));
    vecPullQop.reserve(static_cast<size_t>(nEntries));

    std::unordered_map<uint64_t, double> fidTruthP;
    std::unordered_set<uint64_t> recoFidSet;
    fidTruthP.reserve(16);
    recoFidSet.reserve(16);

    for (Long64_t ievt = 0; ievt < nEntries; ++ievt) {
      tr->GetEntry(ievt);

      fidTruthP.clear();
      recoFidSet.clear();

      const size_t nHits = std::min({siHitParticleId->size(), siHitParticleIsFiducial->size(), siHitParticleP->size()});
      for (size_t h = 0; h < nHits; ++h) {
        if ((*siHitParticleIsFiducial)[h] == 1) {
          const uint64_t bc = (*siHitParticleId)[h];
          const double pGeV = (*siHitParticleP)[h] * kMeV2GeV;
          if (bc > 0 && std::isfinite(pGeV) && pGeV > 0.0) {
            if (fidTruthP.find(bc) == fidTruthP.end()) {
              fidTruthP[bc] = pGeV;
            }
          }
        }
      }

      for (const auto& kv : fidTruthP) {
        ++nFidTotal;
        int b = findPBin(kv.second);
        if (b >= 0) ++nFidTotalBin[b];
      }
      const bool hasFid2 = (fidTruthP.size() >= 2);
      if (hasFid2) ++nEventsFid2;

      const size_t nMaxTrk = std::max({nMeasurements->size(), eQOP_fit->size(), majorityParticleId->size()});
      const size_t nTrk = std::min({nMeasurements->size(), chi2Sum->size(), NDF->size(),
                                    rMax_hit->size(), nMajorityHits->size(), majorityParticleId->size(),
                                    t_charge->size(), t_p->size(), hasFittedParams->size(),
                                    eQOP_fit->size(), pull_eQOP_fit->size()});
      if (nMaxTrk != nTrk) {
        ++nLengthMismatchEvents;
      }

      int nGoodEvt = 0;
      int nGoodPos = 0;
      int nGoodNeg = 0;

      for (size_t i = 0; i < nTrk; ++i) {
        ++nTracksAll;
        const bool hasFit = (*hasFittedParams)[i];
        const unsigned int nMeas = (*nMeasurements)[i];
        const unsigned int ndf = (*NDF)[i];
        const double chi2 = static_cast<double>((*chi2Sum)[i]);
        const double rmax = (*rMax_hit)[i];
        const double qop = static_cast<double>((*eQOP_fit)[i]);

        const bool isGood95 = hasFit && (nMeas >= 12) && (ndf > 0) &&
                              std::isfinite(chi2) && ((chi2 / ndf) < 25.0) &&
                              std::isfinite(rmax) && (rmax < 95.0) &&
                              std::isfinite(qop) && (std::abs(qop) > 0.0);
        if (!isGood95) continue;

        ++nGoodEvt;
        ++nTracksGood95;
        const int qReco = (qop > 0.0) ? +1 : -1;
        if (qReco > 0) ++nGoodPos;
        else ++nGoodNeg;

        const double chi2Ndof = chi2 / static_cast<double>(ndf);
        histChi2Ndof.fill(chi2Ndof);
        vecChi2Ndof.push_back(chi2Ndof);

        const uint64_t majBc = (*majorityParticleId)[i];
        const double pur = (nMeas > 0) ? (static_cast<double>((*nMajorityHits)[i]) / static_cast<double>(nMeas)) : 0.0;
        auto it = fidTruthP.find(majBc);
        if (it != fidTruthP.end() && pur >= 0.5) {
          ++nTracksGood95Matched;
          const double pTrue = (std::isfinite((*t_p)[i]) && (*t_p)[i] > 0.0)
                                   ? static_cast<double>((*t_p)[i])
                                   : it->second;
          const double pReco = 1.0 / std::abs(qop);
          const double pRatio = pReco / pTrue;
          const int b = findPBin(it->second);

          if (recoFidSet.insert(majBc).second) {
            ++nFidReco;
            if (b >= 0) ++nFidRecoBin[b];
          }

          if (std::isfinite(pRatio)) {
            histPRatio.fill(pRatio);
            vecPRatioErr.push_back(pRatio - 1.0);
            if (b >= 0) ++nMatchedBin[b];
            if (pRatio < 0.5) {
              ++nHalfTail;
              if (b >= 0) ++nHalfTailBin[b];
            }
          }

          const int qTrue = (*t_charge)[i];
          if (qTrue == +1 || qTrue == -1) {
            ++nChargeDenom;
            const bool mis = (qReco != qTrue);
            if (mis) ++nChargeMisid;
            if (qTrue > 0) {
              ++nChargePosDenom;
              if (mis) ++nChargePosMisid;
            } else {
              ++nChargeNegDenom;
              if (mis) ++nChargeNegMisid;
            }
          }

          const double pullQ = static_cast<double>((*pull_eQOP_fit)[i]);
          if (std::isfinite(pullQ)) {
            histPullQop.fill(pullQ);
            vecPullQop.push_back(pullQ);
          }
        }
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

    inFile->Close();

    std::sort(vecPRatioErr.begin(), vecPRatioErr.end());
    std::sort(vecChi2Ndof.begin(), vecChi2Ndof.end());
    std::sort(vecPullQop.begin(), vecPullQop.end());

    const double pRelMed = quantileSorted(vecPRatioErr, 0.5);
    const double pRelIqr68 = 0.5 * (quantileSorted(vecPRatioErr, 0.84135) - quantileSorted(vecPRatioErr, 0.15865));
    const double chi2Med = quantileSorted(vecChi2Ndof, 0.5);
    const double pullQopIqr68 = 0.5 * (quantileSorted(vecPullQop, 0.84135) - quantileSorted(vecPullQop, 0.15865));

    auto writeHist = [&](std::ostream& os, const Hist1D& h) {
      os << "{\"xmin\": " << jsonFloat(h.xmin)
         << ", \"xmax\": " << jsonFloat(h.xmax)
         << ", \"nbins\": " << h.nbins
         << ", \"underflow\": " << h.underflow
         << ", \"overflow\": " << h.overflow
         << ", \"counts\": [";
      for (int i = 0; i < h.nbins; ++i) {
        if (i > 0) os << ",";
        os << h.counts[i];
      }
      os << "]}";
    };

    std::ofstream ofs(cfg.outputJsonPath);
    ofs << "{\n"
        << "  \"status\": \"ok\",\n"
        << "  \"dsid\": " << cfg.dsid << ",\n"
        << "  \"point_label\": \"" << jsonEscape(cfg.pointLabel) << "\",\n"
        << "  \"sigma_phi\": " << jsonFloat(cfg.sigmaPhi) << ",\n"
        << "  \"sigma_theta\": " << jsonFloat(cfg.sigmaTheta) << ",\n"
        << "  \"n_events\": " << nEntries << ",\n"
        << "  \"n_length_mismatch_events\": " << nLengthMismatchEvents << ",\n"
        << "  \"n_fid_total\": " << nFidTotal << ",\n"
        << "  \"n_fid_reco\": " << nFidReco << ",\n"
        << "  \"fid_eff\": " << jsonFloat(nFidTotal > 0 ? double(nFidReco) / double(nFidTotal) : std::numeric_limits<double>::quiet_NaN()) << ",\n"
        << "  \"n_tracks_all\": " << nTracksAll << ",\n"
        << "  \"n_tracks_good95\": " << nTracksGood95 << ",\n"
        << "  \"n_tracks_good95_matched\": " << nTracksGood95Matched << ",\n"
        << "  \"n_half_tail\": " << nHalfTail << ",\n"
        << "  \"half_tail_frac\": " << jsonFloat(nTracksGood95Matched > 0 ? double(nHalfTail) / double(nTracksGood95Matched) : std::numeric_limits<double>::quiet_NaN()) << ",\n"
        << "  \"p_rel_median\": " << jsonFloat(pRelMed) << ",\n"
        << "  \"p_rel_iqr68\": " << jsonFloat(pRelIqr68) << ",\n"
        << "  \"chi2_ndof_median\": " << jsonFloat(chi2Med) << ",\n"
        << "  \"pull_qop_iqr68\": " << jsonFloat(pullQopIqr68) << ",\n"
        << "  \"charge_denom\": " << nChargeDenom << ",\n"
        << "  \"charge_misid\": " << nChargeMisid << ",\n"
        << "  \"charge_pos_denom\": " << nChargePosDenom << ",\n"
        << "  \"charge_pos_misid\": " << nChargePosMisid << ",\n"
        << "  \"charge_neg_denom\": " << nChargeNegDenom << ",\n"
        << "  \"charge_neg_misid\": " << nChargeNegMisid << ",\n"
        << "  \"n_events_fid2\": " << nEventsFid2 << ",\n"
        << "  \"n_events_good2\": " << nEventsGood2 << ",\n"
        << "  \"n_events_c2r_os\": " << nEventsC2ROs << ",\n"
        << "  \"n_events_fid2_good2\": " << nEventsFid2Good2 << ",\n"
        << "  \"n_events_fid2_c2r_os\": " << nEventsFid2C2ROs << ",\n"
        << "  \"p_bins\": [\n";
    for (int b = 0; b < kNPBins; ++b) {
      ofs << "    {\"label\": \"" << kPBinLabels[b] << "\", \"p_low\": " << kPBins[b]
          << ", \"p_high\": " << kPBins[b + 1]
          << ", \"n_fid_total\": " << nFidTotalBin[b]
          << ", \"n_fid_reco\": " << nFidRecoBin[b]
          << ", \"n_matched\": " << nMatchedBin[b]
          << ", \"n_half_tail\": " << nHalfTailBin[b] << "}"
          << (b + 1 < kNPBins ? ",\n" : "\n");
    }
    ofs << "  ],\n"
        << "  \"hist_p_ratio\": ";
    writeHist(ofs, histPRatio);
    ofs << ",\n  \"hist_chi2_ndof\": ";
    writeHist(ofs, histChi2Ndof);
    ofs << ",\n  \"hist_pull_qop\": ";
    writeHist(ofs, histPullQop);
    ofs << "\n}\n";

    std::cout << "mc_sigma_scan_reduce OK: events=" << nEntries
              << " fid=" << nFidReco << "/" << nFidTotal
              << " good95=" << nTracksGood95
              << " tail=" << nHalfTail << "/" << nTracksGood95Matched
              << " misid=" << nChargeMisid << "/" << nChargeDenom
              << " c2R_os=" << nEventsC2ROs << "/" << nEventsFid2 << "\n";
    return 0;
  } catch (const std::exception& ex) {
    std::cerr << "ERROR: " << ex.what() << "\n";
    return 1;
  }
}
