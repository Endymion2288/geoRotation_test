// Compile inside Athena 24.0.41 environment:
//   g++ -O3 -std=c++17 -Wall -Wextra analysis/seed_truth_reduce.cpp -o seed_truth_reduce $(root-config --cflags --libs)
//
// Reduces raw RootSeedWriterTool output (`tree`) into a compact flat scalar TTree("seeds")
// + 1-entry TTree("meta") + TNamed provenance tags per stage09_seed_schema.md §1.
//
// MANDATORY BUG GUARD (RootSeedWriteTool.cxx:896-911):
//   `t_p` and `t_pT` are NOT cleared per event in Calypso 218813c2 and grow unboundedly.
//   This reducer explicitly disables all unused branches (`SetBranchStatus("*", 0)`) and
//   NEVER reads `t_p` or `t_pT`. Extrapolated truth momentum is computed solely from
//   `1.0 / std::abs(t_QoverP)` (cross-checked against `std::hypot(t_px, t_py, t_pz)`).

#include <TFile.h>
#include <TNamed.h>
#include <TTree.h>

#include <algorithm>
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
#include <vector>

namespace {

int chargeFromPdg(int pdg) {
  switch (pdg) {
    case 11:     // e-
    case 13:     // mu-
    case 15:     // tau-
    case -211:   // pi-
    case -321:   // K-
    case -2212:  // pbar
      return -1;
    case -11:    // e+
    case -13:    // mu+
    case -15:    // tau+
    case 211:    // pi+
    case 321:    // K+
    case 2212:   // p
      return +1;
    default:
      return 0;
  }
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

struct Config {
  std::string inputPath;
  std::string outputPath;
  std::string statsJsonPath;
  int dsid = 0;
  std::string truthClassStr = "B";
  int truthClass = 1;  // 0 = Class A (vacuum ext), 1 = Class B (st1 local)
  int shardId = 0;
  int fileIndex = 0;
  Long64_t skipEvents = 0;
  Long64_t expectedEvents = -1;
  std::string metaTaskId;
  std::string metaSpecies;
  std::string metaSourceRdo;
  std::string metaCalypsoCommit;
  std::string metaCondTag;
  std::string metaMaterialMap;
};

Config parseArgs(int argc, char** argv) {
  Config cfg;
  for (int i = 1; i < argc; ++i) {
    std::string a = argv[i];
    auto needVal = [&](const std::string& flag) -> std::string {
      if (i + 1 >= argc) {
        throw std::runtime_error("Missing value for " + flag);
      }
      return argv[++i];
    };
    if (a == "--input") cfg.inputPath = needVal(a);
    else if (a == "--output") cfg.outputPath = needVal(a);
    else if (a == "--stats-json") cfg.statsJsonPath = needVal(a);
    else if (a == "--dsid") cfg.dsid = std::stoi(needVal(a));
    else if (a == "--truth-class") cfg.truthClassStr = needVal(a);
    else if (a == "--shard-id") cfg.shardId = std::stoi(needVal(a));
    else if (a == "--file-index") cfg.fileIndex = std::stoi(needVal(a));
    else if (a == "--skip-events") cfg.skipEvents = std::stoll(needVal(a));
    else if (a == "--expected-events") cfg.expectedEvents = std::stoll(needVal(a));
    else if (a == "--meta-task-id") cfg.metaTaskId = needVal(a);
    else if (a == "--meta-species") cfg.metaSpecies = needVal(a);
    else if (a == "--meta-source-rdo") cfg.metaSourceRdo = needVal(a);
    else if (a == "--meta-calypso-commit") cfg.metaCalypsoCommit = needVal(a);
    else if (a == "--meta-cond-tag") cfg.metaCondTag = needVal(a);
    else if (a == "--meta-material-map") cfg.metaMaterialMap = needVal(a);
    else {
      throw std::runtime_error("Unknown argument: " + a);
    }
  }
  if (cfg.inputPath.empty() || cfg.outputPath.empty()) {
    throw std::runtime_error("Both --input and --output are required");
  }
  if (cfg.truthClassStr == "A" || cfg.truthClassStr == "0") {
    cfg.truthClass = 0;
  } else if (cfg.truthClassStr == "B" || cfg.truthClassStr == "1") {
    cfg.truthClass = 1;
  } else {
    throw std::runtime_error("Invalid --truth-class (expected A/0 or B/1): " + cfg.truthClassStr);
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
    TTree* inTree = dynamic_cast<TTree*>(inFile->Get("tree"));
    if (!inTree) {
      std::cerr << "ERROR: Missing TTree 'tree' in " << cfg.inputPath << "\n";
      inFile->Close();
      return 3;
    }

    const Long64_t nEntries = inTree->GetEntries();
    if (cfg.expectedEvents > 0 && nEntries != cfg.expectedEvents) {
      std::cerr << "ERROR: Event count mismatch: expected " << cfg.expectedEvents
                << ", got " << nEntries << "\n";
      inFile->Close();
      return 4;
    }

    // Disable ALL branches first, then enable ONLY verified, properly cleared branches.
    // Explicitly NEVER enable or read `t_p` or `t_pT` (RootSeedWriteTool.cxx:896-911 bug).
    inTree->SetBranchStatus("*", 0);

    auto enableBranch = [&](const char* name, void* addr) {
      if (!inTree->GetBranch(name)) {
        throw std::runtime_error(std::string("Missing required branch in input tree: ") + name);
      }
      inTree->SetBranchStatus(name, 1);
      if (inTree->SetBranchAddress(name, addr) < 0) {
        throw std::runtime_error(std::string("Failed SetBranchAddress for branch: ") + name);
      }
    };

    UInt_t in_event_number = 0;
    UInt_t in_nSeeds = 0;
    Double_t in_targetZPosition = 0.0;

    std::vector<int>* in_seedIndex = nullptr;
    std::vector<unsigned int>* in_nSegments = nullptr;
    std::vector<unsigned int>* in_nClusters = nullptr;
    std::vector<unsigned int>* in_nMeasurements = nullptr;

    std::vector<float>* in_track_loc0 = nullptr;
    std::vector<float>* in_track_loc1 = nullptr;
    std::vector<float>* in_track_phi = nullptr;
    std::vector<float>* in_track_theta = nullptr;
    std::vector<float>* in_track_QoverP = nullptr;
    std::vector<float>* in_track_p = nullptr;
    std::vector<float>* in_track_charge = nullptr;

    std::vector<uint64_t>* in_majorityParticleId = nullptr;
    std::vector<double>* in_nMajorityHits = nullptr;
    std::vector<double>* in_t_truthHitRatio = nullptr;

    std::vector<float>* in_t_loc0 = nullptr;
    std::vector<float>* in_t_loc1 = nullptr;
    std::vector<float>* in_t_phi = nullptr;
    std::vector<float>* in_t_theta = nullptr;
    std::vector<float>* in_t_QoverP = nullptr;
    std::vector<float>* in_t_charge = nullptr;
    std::vector<float>* in_t_px = nullptr;
    std::vector<float>* in_t_py = nullptr;
    std::vector<float>* in_t_pz = nullptr;

    std::vector<uint64_t>* in_truth_barcode = nullptr;
    std::vector<int>* in_truth_pdg = nullptr;
    std::vector<float>* in_truth_p = nullptr;  // MeV in RootSeedWriterTool!
    std::vector<double>* in_truth_st1_x = nullptr;
    std::vector<double>* in_truth_st1_y = nullptr;
    std::vector<double>* in_truth_st1_z = nullptr;
    std::vector<double>* in_truth_st1_px = nullptr;
    std::vector<double>* in_truth_st1_py = nullptr;
    std::vector<double>* in_truth_st1_pz = nullptr;

    enableBranch("event_number", &in_event_number);
    enableBranch("nSeeds", &in_nSeeds);
    enableBranch("targetZPosition", &in_targetZPosition);
    enableBranch("seedIndex", &in_seedIndex);
    enableBranch("nSegments", &in_nSegments);
    enableBranch("nClusters", &in_nClusters);
    enableBranch("nMeasurements", &in_nMeasurements);

    enableBranch("track_loc0", &in_track_loc0);
    enableBranch("track_loc1", &in_track_loc1);
    enableBranch("track_phi", &in_track_phi);
    enableBranch("track_theta", &in_track_theta);
    enableBranch("track_QoverP", &in_track_QoverP);
    enableBranch("track_p", &in_track_p);
    enableBranch("track_charge", &in_track_charge);

    enableBranch("majorityParticleId", &in_majorityParticleId);
    enableBranch("nMajorityHits", &in_nMajorityHits);
    enableBranch("t_truthHitRatio", &in_t_truthHitRatio);

    enableBranch("t_loc0", &in_t_loc0);
    enableBranch("t_loc1", &in_t_loc1);
    enableBranch("t_phi", &in_t_phi);
    enableBranch("t_theta", &in_t_theta);
    enableBranch("t_QoverP", &in_t_QoverP);
    enableBranch("t_charge", &in_t_charge);
    enableBranch("t_px", &in_t_px);
    enableBranch("t_py", &in_t_py);
    enableBranch("t_pz", &in_t_pz);

    enableBranch("truth_barcode", &in_truth_barcode);
    enableBranch("truth_pdg", &in_truth_pdg);
    enableBranch("truth_p", &in_truth_p);
    enableBranch("truth_st1_x", &in_truth_st1_x);
    enableBranch("truth_st1_y", &in_truth_st1_y);
    enableBranch("truth_st1_z", &in_truth_st1_z);
    enableBranch("truth_st1_px", &in_truth_st1_px);
    enableBranch("truth_st1_py", &in_truth_st1_py);
    enableBranch("truth_st1_pz", &in_truth_st1_pz);

    TFile* outFile = TFile::Open(cfg.outputPath.c_str(), "RECREATE");
    if (!outFile || outFile->IsZombie()) {
      std::cerr << "ERROR: Failed to create output ROOT file: " << cfg.outputPath << "\n";
      inFile->Close();
      return 5;
    }
    outFile->SetCompressionAlgorithm(ROOT::kLZ4);
    outFile->SetCompressionLevel(4);

    TTree* outTree = new TTree("seeds", "Stage 09 compact rotated seed vs truth tree");

    // Exact 41-branch contract from stage09_seed_schema.md §1.1
    Int_t b_dsid = cfg.dsid;
    Int_t b_truth_class = cfg.truthClass;
    Int_t b_shard_id = cfg.shardId;
    Long64_t b_source_entry = 0;
    Int_t b_event_number = 0;
    Int_t b_seed_idx = 0;
    Int_t b_n_seeds_evt = 0;
    Int_t b_n_segments = 0;
    Int_t b_n_clusters = 0;
    Int_t b_n_measurements = 0;
    Double_t b_target_z = 0.0;

    Double_t b_seed_loc0 = 0.0;
    Double_t b_seed_loc1 = 0.0;
    Double_t b_seed_phi = 0.0;
    Double_t b_seed_theta = 0.0;
    Double_t b_seed_qop = 0.0;
    Double_t b_seed_p = 0.0;
    Int_t b_seed_charge = 0;

    Int_t b_majority_barcode = 0;
    Int_t b_n_majority_hits = 0;
    Double_t b_purity = 0.0;

    Int_t b_has_ext_truth = 0;
    Int_t b_has_st1_truth = 0;
    Int_t b_truth_matched = 0;
    Int_t b_truth_pdg = 0;
    Int_t b_truth_charge = 0;
    Double_t b_truth_p_prod = 0.0;
    Double_t b_truth_p_ext = 0.0;
    Double_t b_truth_p = 0.0;

    Double_t b_ext_loc0 = 0.0;
    Double_t b_ext_loc1 = 0.0;
    Double_t b_ext_phi = 0.0;
    Double_t b_ext_theta = 0.0;
    Double_t b_ext_qop = 0.0;

    Double_t b_st1_loc0 = 0.0;
    Double_t b_st1_loc1 = 0.0;
    Double_t b_st1_phi = 0.0;
    Double_t b_st1_theta = 0.0;
    Double_t b_st1_qop = 0.0;
    Double_t b_st1_x_F = 0.0;
    Double_t b_st1_y_F = 0.0;
    Int_t b_is_edge = -1;

    outTree->Branch("dsid", &b_dsid, "dsid/I");
    outTree->Branch("truth_class", &b_truth_class, "truth_class/I");
    outTree->Branch("shard_id", &b_shard_id, "shard_id/I");
    outTree->Branch("source_entry", &b_source_entry, "source_entry/L");
    outTree->Branch("event_number", &b_event_number, "event_number/I");
    outTree->Branch("seed_idx", &b_seed_idx, "seed_idx/I");
    outTree->Branch("n_seeds_evt", &b_n_seeds_evt, "n_seeds_evt/I");
    outTree->Branch("n_segments", &b_n_segments, "n_segments/I");
    outTree->Branch("n_clusters", &b_n_clusters, "n_clusters/I");
    outTree->Branch("n_measurements", &b_n_measurements, "n_measurements/I");
    outTree->Branch("target_z", &b_target_z, "target_z/D");

    outTree->Branch("seed_loc0", &b_seed_loc0, "seed_loc0/D");
    outTree->Branch("seed_loc1", &b_seed_loc1, "seed_loc1/D");
    outTree->Branch("seed_phi", &b_seed_phi, "seed_phi/D");
    outTree->Branch("seed_theta", &b_seed_theta, "seed_theta/D");
    outTree->Branch("seed_qop", &b_seed_qop, "seed_qop/D");
    outTree->Branch("seed_p", &b_seed_p, "seed_p/D");
    outTree->Branch("seed_charge", &b_seed_charge, "seed_charge/I");

    outTree->Branch("majority_barcode", &b_majority_barcode, "majority_barcode/I");
    outTree->Branch("n_majority_hits", &b_n_majority_hits, "n_majority_hits/I");
    outTree->Branch("purity", &b_purity, "purity/D");

    outTree->Branch("has_ext_truth", &b_has_ext_truth, "has_ext_truth/I");
    outTree->Branch("has_st1_truth", &b_has_st1_truth, "has_st1_truth/I");
    outTree->Branch("truth_matched", &b_truth_matched, "truth_matched/I");
    outTree->Branch("truth_pdg", &b_truth_pdg, "truth_pdg/I");
    outTree->Branch("truth_charge", &b_truth_charge, "truth_charge/I");
    outTree->Branch("truth_p_prod", &b_truth_p_prod, "truth_p_prod/D");
    outTree->Branch("truth_p_ext", &b_truth_p_ext, "truth_p_ext/D");
    outTree->Branch("truth_p", &b_truth_p, "truth_p/D");

    outTree->Branch("ext_loc0", &b_ext_loc0, "ext_loc0/D");
    outTree->Branch("ext_loc1", &b_ext_loc1, "ext_loc1/D");
    outTree->Branch("ext_phi", &b_ext_phi, "ext_phi/D");
    outTree->Branch("ext_theta", &b_ext_theta, "ext_theta/D");
    outTree->Branch("ext_qop", &b_ext_qop, "ext_qop/D");

    outTree->Branch("st1_loc0", &b_st1_loc0, "st1_loc0/D");
    outTree->Branch("st1_loc1", &b_st1_loc1, "st1_loc1/D");
    outTree->Branch("st1_phi", &b_st1_phi, "st1_phi/D");
    outTree->Branch("st1_theta", &b_st1_theta, "st1_theta/D");
    outTree->Branch("st1_qop", &b_st1_qop, "st1_qop/D");
    outTree->Branch("st1_x_F", &b_st1_x_F, "st1_x_F/D");
    outTree->Branch("st1_y_F", &b_st1_y_F, "st1_y_F/D");
    outTree->Branch("is_edge", &b_is_edge, "is_edge/I");

    constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
    constexpr double kMeV2GeV = 1.0e-3;

    Long64_t nEventsWithSeeds = 0;
    Long64_t nSeedsTotal = 0;
    Long64_t nSeedsMatched = 0;
    Long64_t nSeedsUnmatched = 0;
    Long64_t nSeedsHasExt = 0;
    Long64_t nSeedsHasSt1 = 0;
    Long64_t nSeeds3StPure = 0;
    Long64_t nSeeds2St = 0;
    Long64_t nSeeds1St = 0;
    double maxExtPVecRelDiff = 0.0;

    std::unordered_map<uint64_t, size_t> fiducialMap;
    fiducialMap.reserve(16);

    for (Long64_t ievt = 0; ievt < nEntries; ++ievt) {
      inTree->GetEntry(ievt);
      const size_t nSeeds = static_cast<size_t>(in_nSeeds);

      // Strict per-event vector-length consistency validation
      if (in_track_phi->size() != nSeeds || in_t_phi->size() != nSeeds ||
          in_t_theta->size() != nSeeds || in_t_QoverP->size() != nSeeds ||
          in_track_loc0->size() != nSeeds || in_nSegments->size() != nSeeds ||
          in_majorityParticleId->size() != nSeeds || in_seedIndex->size() != nSeeds) {
        std::cerr << "ERROR: Branch vector size mismatch at local entry " << ievt
                  << ": nSeeds=" << nSeeds
                  << " track_phi=" << in_track_phi->size()
                  << " t_phi=" << in_t_phi->size() << "\n";
        outFile->Close();
        inFile->Close();
        return 6;
      }

      if (nSeeds == 0) {
        continue;
      }
      ++nEventsWithSeeds;

      fiducialMap.clear();
      const size_t nTruth = in_truth_barcode->size();
      for (size_t k = 0; k < nTruth; ++k) {
        fiducialMap[(*in_truth_barcode)[k]] = k;
      }

      b_source_entry = cfg.skipEvents + ievt;
      b_event_number = static_cast<Int_t>(in_event_number);
      b_n_seeds_evt = static_cast<Int_t>(nSeeds);
      b_target_z = in_targetZPosition;

      for (size_t i = 0; i < nSeeds; ++i) {
        b_seed_idx = (*in_seedIndex)[i];
        b_n_segments = static_cast<Int_t>((*in_nSegments)[i]);
        b_n_clusters = static_cast<Int_t>((*in_nClusters)[i]);
        b_n_measurements = static_cast<Int_t>((*in_nMeasurements)[i]);

        b_seed_loc0 = static_cast<double>((*in_track_loc0)[i]);
        b_seed_loc1 = static_cast<double>((*in_track_loc1)[i]);
        b_seed_phi = static_cast<double>((*in_track_phi)[i]);
        b_seed_theta = static_cast<double>((*in_track_theta)[i]);
        b_seed_qop = static_cast<double>((*in_track_QoverP)[i]);
        b_seed_p = static_cast<double>((*in_track_p)[i]);
        const double rawSeedQ = static_cast<double>((*in_track_charge)[i]);
        b_seed_charge = std::isfinite(rawSeedQ) ? static_cast<Int_t>(std::lround(rawSeedQ)) : 0;

        const uint64_t majIdRaw = (*in_majorityParticleId)[i];
        b_majority_barcode =
            (majIdRaw > 0 && majIdRaw <= static_cast<uint64_t>(std::numeric_limits<Int_t>::max()))
                ? static_cast<Int_t>(majIdRaw)
                : 0;
        const double rawMajHits = (*in_nMajorityHits)[i];
        b_n_majority_hits =
            std::isfinite(rawMajHits) ? static_cast<Int_t>(std::lround(rawMajHits)) : 0;
        const double rawPur = (*in_t_truthHitRatio)[i];
        b_purity = std::isfinite(rawPur) ? rawPur : kNaN;

        // 1. Extrapolated truth from production vertex (Class A primary, Class B cross-check)
        const double tLoc0 = static_cast<double>((*in_t_loc0)[i]);
        const double tLoc1 = static_cast<double>((*in_t_loc1)[i]);
        const double tPhi = static_cast<double>((*in_t_phi)[i]);
        const double tTheta = static_cast<double>((*in_t_theta)[i]);
        const double tQop = static_cast<double>((*in_t_QoverP)[i]);
        const double tChg = static_cast<double>((*in_t_charge)[i]);
        const double tPx = static_cast<double>((*in_t_px)[i]);
        const double tPy = static_cast<double>((*in_t_py)[i]);
        const double tPz = static_cast<double>((*in_t_pz)[i]);

        const bool extOk = std::isfinite(tLoc0) && std::isfinite(tLoc1) &&
                           std::isfinite(tPhi) && std::isfinite(tTheta) &&
                           std::isfinite(tQop) && (std::abs(tQop) > 0.0);
        b_has_ext_truth = extOk ? 1 : 0;
        if (extOk) {
          b_ext_loc0 = tLoc0;
          b_ext_loc1 = tLoc1;
          b_ext_phi = tPhi;
          b_ext_theta = tTheta;
          b_ext_qop = tQop;
          b_truth_p_ext = 1.0 / std::abs(tQop);
          // Internal consistency cross-check against vector norm (still never touches t_p!)
          if (std::isfinite(tPx) && std::isfinite(tPy) && std::isfinite(tPz)) {
            const double pVec = std::hypot(tPx, std::hypot(tPy, tPz));
            if (pVec > 0.0) {
              const double rel = std::abs(b_truth_p_ext - pVec) / b_truth_p_ext;
              if (rel > maxExtPVecRelDiff) maxExtPVecRelDiff = rel;
            }
          }
          ++nSeedsHasExt;
        } else {
          b_ext_loc0 = kNaN;
          b_ext_loc1 = kNaN;
          b_ext_phi = kNaN;
          b_ext_theta = kNaN;
          b_ext_qop = kNaN;
          b_truth_p_ext = kNaN;
        }

        // 2. Fiducial particle join for Station 1 local rotated truth & production momentum
        b_truth_pdg = 0;
        b_truth_p_prod = kNaN;
        b_has_st1_truth = 0;
        b_st1_loc0 = kNaN;
        b_st1_loc1 = kNaN;
        b_st1_phi = kNaN;
        b_st1_theta = kNaN;
        b_st1_qop = kNaN;
        b_st1_x_F = kNaN;
        b_st1_y_F = kNaN;

        if (b_majority_barcode > 0) {
          auto it = fiducialMap.find(majIdRaw);
          if (it != fiducialMap.end()) {
            const size_t k = it->second;
            b_truth_pdg = (*in_truth_pdg)[k];
            const double rawProdPMeV = static_cast<double>((*in_truth_p)[k]);
            if (std::isfinite(rawProdPMeV) && rawProdPMeV > 0.0) {
              // RootSeedWriterTool stores HepMC truth_p in MeV; convert to GeV per schema.
              b_truth_p_prod = rawProdPMeV * kMeV2GeV;
            }

            // truth_st1_* are ALREADY in rotated ACTS frame (x_A=z_F, y_A=y_F, z_A=-x_F).
            const double sx = (*in_truth_st1_x)[k];
            const double sy = (*in_truth_st1_y)[k];
            const double sz = (*in_truth_st1_z)[k];
            const double spx = (*in_truth_st1_px)[k];
            const double spy = (*in_truth_st1_py)[k];
            const double spz = (*in_truth_st1_pz)[k];

            const bool st1Ok = std::isfinite(sx) && std::isfinite(sy) && std::isfinite(sz) &&
                               std::isfinite(spx) && std::isfinite(spy) && std::isfinite(spz) &&
                               (spx > 0.0);
            if (st1Ok) {
              const double pSt1 = std::hypot(spx, std::hypot(spy, spz));
              if (pSt1 > 0.0) {
                b_has_st1_truth = 1;
                b_st1_phi = std::atan2(spy, spx);
                b_st1_theta = std::acos(std::clamp(spz / pSt1, -1.0, 1.0));
                const double dx = sx - b_target_z;
                // Linear back-projection from St.1 mean z_F (sx) to target_z in rotated ACTS frame:
                // eBoundLoc0 = +y_A = +y_F; eBoundLoc1 = -z_A = +x_F.
                b_st1_loc0 = sy - dx * (spy / spx);
                b_st1_loc1 = -(sz - dx * (spz / spx));
                b_st1_x_F = -sz;
                b_st1_y_F = sy;
                ++nSeedsHasSt1;
              }
            }
          }
        }

        // 3. Truth charge, st1_qop, primary truth_p, truth_matched, and edge flag
        Int_t qExt = (extOk && std::isfinite(tChg)) ? static_cast<Int_t>(std::lround(tChg)) : 0;
        if (qExt != 0) {
          b_truth_charge = qExt;
        } else {
          b_truth_charge = chargeFromPdg(b_truth_pdg);
        }

        if (b_has_st1_truth == 1 && b_truth_charge != 0 &&
            std::isfinite(b_truth_p_prod) && b_truth_p_prod > 0.0) {
          b_st1_qop = static_cast<double>(b_truth_charge) / b_truth_p_prod;
        } else {
          b_st1_qop = kNaN;
        }

        if (cfg.truthClass == 0) {
          b_truth_p = (b_has_ext_truth == 1) ? b_truth_p_ext : b_truth_p_prod;
          b_truth_matched = (b_majority_barcode > 0 && b_has_ext_truth == 1) ? 1 : 0;
        } else {
          b_truth_p = std::isfinite(b_truth_p_prod) ? b_truth_p_prod : b_truth_p_ext;
          b_truth_matched = (b_majority_barcode > 0 && b_has_st1_truth == 1) ? 1 : 0;
        }

        if (b_has_st1_truth == 1) {
          b_is_edge = (std::abs(b_st1_x_F) >= 60.0 || std::abs(b_st1_y_F) >= 60.0) ? 1 : 0;
        } else if (b_has_ext_truth == 1) {
          b_is_edge = (std::abs(b_ext_loc1) >= 60.0 || std::abs(b_ext_loc0) >= 60.0) ? 1 : 0;
        } else {
          b_is_edge = -1;
        }

        outTree->Fill();
        ++nSeedsTotal;
        if (b_truth_matched == 1) {
          ++nSeedsMatched;
          if (b_n_segments == 3 && std::isfinite(b_purity) && b_purity >= 0.999) {
            ++nSeeds3StPure;
          } else if (b_n_segments == 2) {
            ++nSeeds2St;
          } else if (b_n_segments == 1) {
            ++nSeeds1St;
          }
        } else {
          ++nSeedsUnmatched;
        }
      }
    }

    // 1-entry metadata tree per stage09_seed_schema.md §1.2
    TTree* metaTree = new TTree("meta", "Stage 09 shard metadata");
    Int_t m_dsid = cfg.dsid;
    Int_t m_shard_id = cfg.shardId;
    Long64_t m_n_events_processed = nEntries;
    Long64_t m_n_events_with_seeds = nEventsWithSeeds;
    Long64_t m_n_seeds_total = nSeedsTotal;
    Long64_t m_n_seeds_matched = nSeedsMatched;

    metaTree->Branch("dsid", &m_dsid, "dsid/I");
    metaTree->Branch("shard_id", &m_shard_id, "shard_id/I");
    metaTree->Branch("n_events_processed", &m_n_events_processed, "n_events_processed/L");
    metaTree->Branch("n_events_with_seeds", &m_n_events_with_seeds, "n_events_with_seeds/L");
    metaTree->Branch("n_seeds_total", &m_n_seeds_total, "n_seeds_total/L");
    metaTree->Branch("n_seeds_matched", &m_n_seeds_matched, "n_seeds_matched/L");
    metaTree->Fill();

    outFile->cd();
    outTree->Write();
    metaTree->Write();

    TNamed("schema_version", "stage09_seed_phase1_v1").Write();
    TNamed("coordinate_frame", "ACTS_ROTATED (x_A=z_F, y_A=y_F, z_A=-x_F)").Write();
    TNamed("truth_class", cfg.truthClass == 0 ? "A_ext" : "B_st1").Write();
    TNamed("task_id", cfg.metaTaskId.c_str()).Write();
    TNamed("species", cfg.metaSpecies.c_str()).Write();
    TNamed("source_rdo", cfg.metaSourceRdo.c_str()).Write();
    TNamed("calypso_commit", cfg.metaCalypsoCommit.c_str()).Write();
    TNamed("cond_tag", cfg.metaCondTag.c_str()).Write();
    TNamed("material_map", cfg.metaMaterialMap.c_str()).Write();
    TNamed("t_p_bug_guard", "t_p_and_t_pT_branches_disabled_never_read").Write();

    outFile->Close();
    inFile->Close();

    if (!cfg.statsJsonPath.empty()) {
      std::ofstream ofs(cfg.statsJsonPath);
      ofs << std::fixed << std::setprecision(9);
      ofs << "{\n"
          << "  \"status\": \"ok\",\n"
          << "  \"dsid\": " << cfg.dsid << ",\n"
          << "  \"truth_class\": \"" << (cfg.truthClass == 0 ? "A" : "B") << "\",\n"
          << "  \"shard_id\": " << cfg.shardId << ",\n"
          << "  \"file_index\": " << cfg.fileIndex << ",\n"
          << "  \"skip_events\": " << cfg.skipEvents << ",\n"
          << "  \"n_events_processed\": " << nEntries << ",\n"
          << "  \"n_events_with_seeds\": " << nEventsWithSeeds << ",\n"
          << "  \"n_seeds_total\": " << nSeedsTotal << ",\n"
          << "  \"n_seeds_matched\": " << nSeedsMatched << ",\n"
          << "  \"n_seeds_unmatched\": " << nSeedsUnmatched << ",\n"
          << "  \"n_seeds_has_ext\": " << nSeedsHasExt << ",\n"
          << "  \"n_seeds_has_st1\": " << nSeedsHasSt1 << ",\n"
          << "  \"n_seeds_matched_3st_pure\": " << nSeeds3StPure << ",\n"
          << "  \"n_seeds_matched_2st\": " << nSeeds2St << ",\n"
          << "  \"n_seeds_matched_1st\": " << nSeeds1St << ",\n"
          << "  \"max_ext_p_vs_vec_rel_diff\": " << maxExtPVecRelDiff << ",\n"
          << "  \"t_p_branch_read\": false,\n"
          << "  \"input_path\": \"" << jsonEscape(cfg.inputPath) << "\",\n"
          << "  \"output_path\": \"" << jsonEscape(cfg.outputPath) << "\"\n"
          << "}\n";
    }

    std::cout << "seed_truth_reduce OK: events=" << nEntries
              << " with_seeds=" << nEventsWithSeeds
              << " seeds=" << nSeedsTotal
              << " matched=" << nSeedsMatched
              << " (3st_pure=" << nSeeds3StPure << ", 2st=" << nSeeds2St << ")\n";
    return 0;
  } catch (const std::exception& ex) {
    std::cerr << "ERROR: " << ex.what() << "\n";
    return 1;
  }
}
