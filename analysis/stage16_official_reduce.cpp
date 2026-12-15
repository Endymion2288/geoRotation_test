// Stage 16 Official MC Fast C++17 PHYS Reducer
//
// Supports three explicit modes via --mode:
//
//   1) --mode mc24_mu_refresh
//      Reads a configurable subset of builds (--builds, default: s16_unrot,s16_rot;
//      canonical IDs: 0=official_master, 1=s16_unrot, 2=s16_rot) x 4 collections
//      (0=3st_bwd, 1=3st_fwd, 2=4st_bwd, 3=4st_fwd) from:
//        <work_dir>/sub_c<c>_<build>/phys_<col>.root (TTree "nt")
//      Writes BIT-IDENTICAL `mc24_events` (23 branches) + `mc24_tracks` (28 branches)
//      schema as Stage 15 `stage15_mc24_phys_reduce.cpp` into Zstd-9 compressed
//      compact.root + atomic summary.json so Stage 16 analyzer can join directly
//      with frozen Stage 15 `official_master` (build_id=0) on (dataset_id, file_id, source_entry).
//
//   2) --mode official_e
//      Reads configurable builds (default: official_master,s16_unrot,s16_rot) x
//      2 collections (0=3st_bwd, 1=3st_fwd) for both multi-particle MC24 FORESEE e+e-
//      (110033, 110038, 111245) and single-electron MC22 100020 (TI12MC03).
//      Extracts ALL primary truth electrons (abs(pdg)==11 && 0 < barcode < 200000),
//      computes decay-volume flag and partner separation at S1 (dr_partner_s1_mm,
//      dy_partner_s1_mm; 999999.0f for single-electron events), matches every reco
//      track against the event's primary electrons without dropping long_tracks >= 2,
//      and writes Zstd-9 compressed `official_e_compact.root` with 3 TTrees:
//        - `official_e_events` (14 branches)
//        - `official_e_truth`  (23 branches)
//        - `official_e_tracks` (29 branches)
//      plus atomic summary.json with primary electron & per-stream Good95 closure counts.
//
//   3) --mode mc24_mu_merge
//      Reads configurable builds (default: official_master,s16_unrot,s16_rot;
//      canary adds 3=s16_unrot_unmod_merge, 4=s16_rot_unmod_merge) with per-build
//      merge collections:
//        - build_id == 0 (official_master): 4=3st_merge ONLY (matches --noIFT, avoids BUG-M1)
//        - build_id in {1,2,3,4}:           4=3st_merge AND 5=4st_merge
//      Writes `mc24_events` (23 branches) + `mc24_tracks` (30 branches: 28 Stage 15
//      branches + z0_mm/F + z1_mm/F) into Zstd-9 compressed compact.root + atomic
//      summary.json with n_is_forward_tracks / n_is_backward_tracks per stream.

#include <Compression.h>
#include <Rtypes.h>
#include <TBranch.h>
#include <TFile.h>
#include <TTree.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unistd.h>
#include <vector>

namespace {

enum class ReduceMode {
    None,
    Mc24MuRefresh,
    OfficialE,
    Mc24MuMerge,
};

struct BuildSpec {
    int build_id = -1;
    std::string name;
};

struct ColSpec {
    int col_id = -1;
    std::string name;
};

struct StreamSpec {
    BuildSpec build;
    ColSpec col;
};

const std::vector<ColSpec> kColsMuRefresh = {
    {0, "3st_bwd"},
    {1, "3st_fwd"},
    {2, "4st_bwd"},
    {3, "4st_fwd"},
};

const std::vector<ColSpec> kColsOfficialE = {
    {0, "3st_bwd"},
    {1, "3st_fwd"},
};

const ColSpec kCol3StMerge = {4, "3st_merge"};
const ColSpec kCol4StMerge = {5, "4st_merge"};

// HitSet bit layout from NtupleDumperAlg.cxx:
//   hitSet.set(23 - (station * 6 + layer * 2 + side))
// Station 0: bits 23..18 (0xFC0000), Station 1: bits 17..12 (0x03F000),
// Station 2: bits 11..6  (0x000FC0), Station 3: bits  5..0  (0x00003F).
constexpr unsigned long long kMaskSt1 = 0x03F000ULL;
constexpr unsigned long long kMaskSt2 = 0x000FC0ULL;
constexpr unsigned long long kMaskSt3 = 0x00003FULL;

constexpr double kMaxAlignDpMeV = 1e-3;
constexpr double kMeVToGeV = 1e-3;
constexpr float kSentinelLarge = 999999.0f;
constexpr float kMinPurityF32 = 0.70f;

struct CliOptions {
    ReduceMode mode = ReduceMode::None;
    std::string mode_str;
    std::string builds_csv;
    std::vector<BuildSpec> builds;
    int dataset_id = -1;
    int file_id = -1;
    int skip = -1;
    int n_events = -1;
    int n_subchunks = -1;
    std::string work_dir;
    std::string out_root;
    std::string out_json;
    std::string subchunk_manifest;
};

int parseIntArg(const std::string& flag, const std::string& val) {
    size_t idx = 0;
    long parsed = 0;
    try {
        parsed = std::stol(val, &idx, 10);
    } catch (const std::exception&) {
        throw std::runtime_error("Invalid integer for " + flag + ": " + val);
    }
    if (idx != val.size() || parsed < std::numeric_limits<int>::min() ||
        parsed > std::numeric_limits<int>::max()) {
        throw std::runtime_error("Out-of-range integer for " + flag + ": " + val);
    }
    return static_cast<int>(parsed);
}

std::string trimCopy(const std::string& s) {
    const auto first = s.find_first_not_of(" \t\r\n");
    if (first == std::string::npos) {
        return "";
    }
    const auto last = s.find_last_not_of(" \t\r\n");
    return s.substr(first, last - first + 1);
}

int canonicalBuildId(const std::string& name) {
    if (name == "official_master") {
        return 0;
    }
    if (name == "s16_unrot") {
        return 1;
    }
    if (name == "s16_rot") {
        return 2;
    }
    if (name == "s16_unrot_unmod_merge") {
        return 3;
    }
    if (name == "s16_rot_unmod_merge") {
        return 4;
    }
    throw std::runtime_error(
        "Unsupported build name '" + name +
        "'; expected one of official_master, s16_unrot, s16_rot, "
        "s16_unrot_unmod_merge, s16_rot_unmod_merge");
}

std::vector<StreamSpec> buildStreamList(const CliOptions& opt) {
    std::vector<StreamSpec> streams;
    if (opt.mode == ReduceMode::Mc24MuRefresh) {
        for (const auto& bspec : opt.builds) {
            for (const auto& cspec : kColsMuRefresh) {
                streams.push_back(StreamSpec{bspec, cspec});
            }
        }
    } else if (opt.mode == ReduceMode::OfficialE) {
        for (const auto& bspec : opt.builds) {
            for (const auto& cspec : kColsOfficialE) {
                streams.push_back(StreamSpec{bspec, cspec});
            }
        }
    } else if (opt.mode == ReduceMode::Mc24MuMerge) {
        for (const auto& bspec : opt.builds) {
            streams.push_back(StreamSpec{bspec, kCol3StMerge});
            if (bspec.build_id != 0) {
                streams.push_back(StreamSpec{bspec, kCol4StMerge});
            }
        }
    }
    return streams;
}

std::vector<BuildSpec> parseBuildsCsv(const std::string& csv) {
    std::vector<BuildSpec> out;
    std::stringstream ss(csv);
    std::string tok;
    while (std::getline(ss, tok, ',')) {
        const std::string clean = trimCopy(tok);
        if (clean.empty()) {
            continue;
        }
        const int bid = canonicalBuildId(clean);
        for (const auto& existing : out) {
            if (existing.build_id == bid) {
                throw std::runtime_error("Duplicate build in --builds: " + clean);
            }
        }
        out.push_back(BuildSpec{bid, clean});
    }
    if (out.empty()) {
        throw std::runtime_error("--builds must specify at least one valid build");
    }
    return out;
}

CliOptions parseArgs(int argc, char** argv) {
    CliOptions opt;
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        auto requireVal = [&](const std::string& flag) -> std::string {
            if (i + 1 >= argc) {
                throw std::runtime_error("Missing value for " + flag);
            }
            return std::string(argv[++i]);
        };
        if (arg == "--mode") {
            opt.mode_str = requireVal(arg);
            if (opt.mode_str == "mc24_mu_refresh") {
                opt.mode = ReduceMode::Mc24MuRefresh;
            } else if (opt.mode_str == "official_e") {
                opt.mode = ReduceMode::OfficialE;
            } else if (opt.mode_str == "mc24_mu_merge") {
                opt.mode = ReduceMode::Mc24MuMerge;
            } else {
                throw std::runtime_error(
                    "Unknown --mode '" + opt.mode_str +
                    "' (expected mc24_mu_refresh, official_e, or mc24_mu_merge)");
            }
        } else if (arg == "--builds") {
            opt.builds_csv = requireVal(arg);
        } else if (arg == "--dataset-id") {
            opt.dataset_id = parseIntArg(arg, requireVal(arg));
        } else if (arg == "--file-id") {
            opt.file_id = parseIntArg(arg, requireVal(arg));
        } else if (arg == "--skip") {
            opt.skip = parseIntArg(arg, requireVal(arg));
        } else if (arg == "--n-events") {
            opt.n_events = parseIntArg(arg, requireVal(arg));
        } else if (arg == "--n-subchunks") {
            opt.n_subchunks = parseIntArg(arg, requireVal(arg));
        } else if (arg == "--work-dir") {
            opt.work_dir = requireVal(arg);
        } else if (arg == "--out-root") {
            opt.out_root = requireVal(arg);
        } else if (arg == "--out-json") {
            opt.out_json = requireVal(arg);
        } else if (arg == "--subchunk-manifest") {
            opt.subchunk_manifest = requireVal(arg);
        } else if (arg == "-h" || arg == "--help") {
            std::cout
                << "Usage: stage16_official_reduce"
                << " --mode <mc24_mu_refresh|official_e|mc24_mu_merge>"
                << " [--builds <csv>]"
                << " --dataset-id <int> --file-id <int> --skip <int>"
                << " --n-events <int> --n-subchunks <int>"
                << " --work-dir <path> --out-root <path> --out-json <path>"
                << " [--subchunk-manifest <json>]\n";
            std::exit(0);
        } else {
            throw std::runtime_error("Unknown CLI argument: " + arg);
        }
    }

    if (opt.mode == ReduceMode::None) {
        throw std::runtime_error(
            "--mode is required (mc24_mu_refresh, official_e, or mc24_mu_merge)");
    }
    if (opt.builds_csv.empty()) {
        opt.builds_csv = (opt.mode == ReduceMode::Mc24MuRefresh)
                             ? "s16_unrot,s16_rot"
                             : "official_master,s16_unrot,s16_rot";
    }
    opt.builds = parseBuildsCsv(opt.builds_csv);
    if (opt.mode != ReduceMode::Mc24MuMerge) {
        for (const auto& b : opt.builds) {
            if (b.build_id >= 3) {
                throw std::runtime_error(
                    "Build '" + b.name + "' is only supported in --mode mc24_mu_merge");
            }
        }
    }

    if (opt.dataset_id <= 0) {
        throw std::runtime_error("--dataset-id must be > 0");
    }
    if (opt.file_id < 0) {
        throw std::runtime_error("--file-id must be >= 0");
    }
    if (opt.skip < 0) {
        throw std::runtime_error("--skip must be >= 0");
    }
    if (opt.n_events <= 0) {
        throw std::runtime_error("--n-events must be > 0");
    }
    if (opt.n_subchunks <= 0) {
        throw std::runtime_error("--n-subchunks must be > 0");
    }
    if (opt.work_dir.empty() || opt.out_root.empty() || opt.out_json.empty()) {
        throw std::runtime_error("--work-dir, --out-root, and --out-json are required");
    }
    return opt;
}

inline Short_t clampShort(long long v) {
    if (v < std::numeric_limits<Short_t>::min()) {
        return std::numeric_limits<Short_t>::min();
    }
    if (v > std::numeric_limits<Short_t>::max()) {
        return std::numeric_limits<Short_t>::max();
    }
    return static_cast<Short_t>(v);
}

inline Char_t clampChar(long long v) {
    if (v < -128) {
        return static_cast<Char_t>(-128);
    }
    if (v > 127) {
        return static_cast<Char_t>(127);
    }
    return static_cast<Char_t>(v);
}

std::string jsonEscape(const std::string& s) {
    std::ostringstream oss;
    for (unsigned char c : s) {
        switch (c) {
            case '"': oss << "\\\""; break;
            case '\\': oss << "\\\\"; break;
            case '\b': oss << "\\b"; break;
            case '\f': oss << "\\f"; break;
            case '\n': oss << "\\n"; break;
            case '\r': oss << "\\r"; break;
            case '\t': oss << "\\t"; break;
            default:
                if (c < 0x20) {
                    oss << "\\u" << std::hex << std::setw(4) << std::setfill('0')
                        << static_cast<int>(c) << std::dec;
                } else {
                    oss << static_cast<char>(c);
                }
        }
    }
    return oss.str();
}

enum class BarcodeVecKind {
    None,
    ULong,
    ULLong,
    Long,
    LLong,
    UInt,
    Int,
};

enum class HitSetVecKind {
    None,
    ULong,
    ULLong,
};

// Safe typed reader for NtupleDumperAlg's `nt` TTree.
struct PhysReader {
    std::unique_ptr<TFile> file;
    TTree* tree = nullptr;
    std::string path;
    Long64_t n_entries = 0;

    // Event scalars (all /I in NtupleDumperAlg.cxx)
    Int_t eventID = 0;
    Int_t longTracks = 0;
    Int_t propError = 0;
    std::array<Int_t, 4> nClusters = {0, 0, 0, 0};

    bool has_propError = false;
    std::array<bool, 4> has_nClusters = {false, false, false, false};

    // Truth vectors
    std::vector<int>* truth_pdg = nullptr;
    std::vector<double>* truth_P = nullptr;
    std::vector<double>* truth_px = nullptr;
    std::vector<double>* truth_py = nullptr;
    std::vector<double>* truth_pz = nullptr;
    std::vector<double>* truth_theta = nullptr;
    std::vector<double>* truth_phi = nullptr;
    std::vector<bool>* truth_isFiducial = nullptr;

    // Production vertex vectors (mm)
    std::vector<double>* truth_prod_x = nullptr;
    std::vector<double>* truth_prod_y = nullptr;
    std::vector<double>* truth_prod_z = nullptr;

    // Dynamic truth barcode binding (`truth_barcode`, fallback `truthParticleBarcode`)
    BarcodeVecKind barcode_kind = BarcodeVecKind::None;
    bool barcode_from_fallback = false;
    std::vector<unsigned long>* truth_bc_ul = nullptr;
    std::vector<unsigned long long>* truth_bc_ull = nullptr;
    std::vector<long>* truth_bc_l = nullptr;
    std::vector<long long>* truth_bc_ll = nullptr;
    std::vector<unsigned int>* truth_bc_ui = nullptr;
    std::vector<int>* truth_bc_i = nullptr;

    // Truth station positions (mm) and momenta (MeV)
    std::array<std::vector<double>*, 4> truth_st_x = {nullptr, nullptr, nullptr, nullptr};
    std::array<std::vector<double>*, 4> truth_st_y = {nullptr, nullptr, nullptr, nullptr};
    std::array<std::vector<double>*, 4> truth_st_z = {nullptr, nullptr, nullptr, nullptr};
    std::array<std::vector<double>*, 4> truth_st_px = {nullptr, nullptr, nullptr, nullptr};
    std::array<std::vector<double>*, 4> truth_st_py = {nullptr, nullptr, nullptr, nullptr};
    std::array<std::vector<double>*, 4> truth_st_pz = {nullptr, nullptr, nullptr, nullptr};

    // Track vectors
    std::vector<double>* Track_p0 = nullptr;
    std::vector<double>* Track_p1 = nullptr;
    std::vector<double>* Track_px0 = nullptr;
    std::vector<double>* Track_py0 = nullptr;
    std::vector<double>* Track_pz0 = nullptr;
    std::vector<double>* Track_Chi2 = nullptr;
    std::vector<double>* Track_nDoF = nullptr;
    std::vector<unsigned int>* Track_nMeasurements = nullptr;
    std::vector<unsigned int>* Track_nLayers = nullptr;
    std::vector<int>* Track_charge = nullptr;
    std::array<std::vector<unsigned int>*, 4> Track_InStation = {
        nullptr, nullptr, nullptr, nullptr};
    std::vector<double>* Track_r_atMaxRadius = nullptr;
    std::vector<double>* Track_X_atVetoNu = nullptr;
    std::vector<double>* Track_Y_atVetoNu = nullptr;
    std::vector<double>* Track_z0 = nullptr;
    std::vector<double>* Track_z1 = nullptr;
    std::vector<bool>* Track_isForward = nullptr;

    HitSetVecKind hitset_kind = HitSetVecKind::None;
    std::vector<unsigned long>* Track_hitSet_ul = nullptr;
    std::vector<unsigned long long>* Track_hitSet_ull = nullptr;

    // Track truth match vectors
    std::vector<int>* t_barcode = nullptr;
    std::vector<int>* t_pdg = nullptr;
    std::vector<double>* t_truthHitRatio = nullptr;

    template <typename T>
    bool bindBranch(const char* name, T* addr, bool required) {
        TBranch* br = tree->GetBranch(name);
        if (!br) {
            if (required) {
                throw std::runtime_error(
                    "Missing required branch '" + std::string(name) + "' in " + path);
            }
            return false;
        }
        tree->SetBranchStatus(name, 1);
        const Int_t rc = tree->SetBranchAddress(name, addr);
        if (rc < 0) {
            throw std::runtime_error(
                "SetBranchAddress failed (rc=" + std::to_string(rc) + ") for branch '" +
                std::string(name) + "' (class='" + std::string(br->GetClassName()) +
                "') in " + path);
        }
        return true;
    }

    void bindTruthBarcode() {
        const char* bname = "truth_barcode";
        TBranch* br = tree->GetBranch(bname);
        barcode_from_fallback = false;
        if (!br) {
            bname = "truthParticleBarcode";
            br = tree->GetBranch(bname);
            if (!br) {
                barcode_kind = BarcodeVecKind::None;
                return;
            }
            barcode_from_fallback = true;
        }
        tree->SetBranchStatus(bname, 1);
        const std::string cls = br->GetClassName();
        Int_t rc = -1;
        if (cls.find("unsigned long long") != std::string::npos ||
            cls.find("ULong64_t") != std::string::npos) {
            barcode_kind = BarcodeVecKind::ULLong;
            rc = tree->SetBranchAddress(bname, &truth_bc_ull);
        } else if (cls.find("unsigned long") != std::string::npos ||
                   cls.find("uint64_t") != std::string::npos) {
            barcode_kind = BarcodeVecKind::ULong;
            rc = tree->SetBranchAddress(bname, &truth_bc_ul);
        } else if (cls.find("long long") != std::string::npos ||
                   cls.find("Long64_t") != std::string::npos) {
            barcode_kind = BarcodeVecKind::LLong;
            rc = tree->SetBranchAddress(bname, &truth_bc_ll);
        } else if (cls.find("long") != std::string::npos) {
            barcode_kind = BarcodeVecKind::Long;
            rc = tree->SetBranchAddress(bname, &truth_bc_l);
        } else if (cls.find("unsigned int") != std::string::npos ||
                   cls.find("UInt_t") != std::string::npos) {
            barcode_kind = BarcodeVecKind::UInt;
            rc = tree->SetBranchAddress(bname, &truth_bc_ui);
        } else {
            barcode_kind = BarcodeVecKind::Int;
            rc = tree->SetBranchAddress(bname, &truth_bc_i);
        }
        if (rc < 0) {
            throw std::runtime_error(
                "SetBranchAddress failed (rc=" + std::to_string(rc) +
                ") for " + std::string(bname) + " (class='" + cls + "') in " + path);
        }
    }

    void bindHitSet() {
        TBranch* br = tree->GetBranch("Track_hitSet");
        if (!br) {
            hitset_kind = HitSetVecKind::None;
            return;
        }
        tree->SetBranchStatus("Track_hitSet", 1);
        const std::string cls = br->GetClassName();
        Int_t rc = -1;
        if (cls.find("unsigned long long") != std::string::npos ||
            cls.find("ULong64_t") != std::string::npos) {
            hitset_kind = HitSetVecKind::ULLong;
            rc = tree->SetBranchAddress("Track_hitSet", &Track_hitSet_ull);
        } else {
            hitset_kind = HitSetVecKind::ULong;
            rc = tree->SetBranchAddress("Track_hitSet", &Track_hitSet_ul);
        }
        if (rc < 0) {
            throw std::runtime_error(
                "SetBranchAddress failed (rc=" + std::to_string(rc) +
                ") for Track_hitSet (class='" + cls + "') in " + path);
        }
    }

    size_t truthBarcodeSize() const {
        switch (barcode_kind) {
            case BarcodeVecKind::ULong: return truth_bc_ul ? truth_bc_ul->size() : 0;
            case BarcodeVecKind::ULLong: return truth_bc_ull ? truth_bc_ull->size() : 0;
            case BarcodeVecKind::Long: return truth_bc_l ? truth_bc_l->size() : 0;
            case BarcodeVecKind::LLong: return truth_bc_ll ? truth_bc_ll->size() : 0;
            case BarcodeVecKind::UInt: return truth_bc_ui ? truth_bc_ui->size() : 0;
            case BarcodeVecKind::Int: return truth_bc_i ? truth_bc_i->size() : 0;
            case BarcodeVecKind::None: return 0;
        }
        return 0;
    }

    int64_t truthBarcodeAt(size_t i) const {
        switch (barcode_kind) {
            case BarcodeVecKind::ULong: return static_cast<int64_t>((*truth_bc_ul)[i]);
            case BarcodeVecKind::ULLong: return static_cast<int64_t>((*truth_bc_ull)[i]);
            case BarcodeVecKind::Long: return static_cast<int64_t>((*truth_bc_l)[i]);
            case BarcodeVecKind::LLong: return static_cast<int64_t>((*truth_bc_ll)[i]);
            case BarcodeVecKind::UInt: return static_cast<int64_t>((*truth_bc_ui)[i]);
            case BarcodeVecKind::Int: return static_cast<int64_t>((*truth_bc_i)[i]);
            case BarcodeVecKind::None: return -1;
        }
        return -1;
    }

    size_t hitSetSize() const {
        switch (hitset_kind) {
            case HitSetVecKind::ULong: return Track_hitSet_ul ? Track_hitSet_ul->size() : 0;
            case HitSetVecKind::ULLong: return Track_hitSet_ull ? Track_hitSet_ull->size() : 0;
            case HitSetVecKind::None: return 0;
        }
        return 0;
    }

    unsigned long long hitSetAt(size_t i) const {
        switch (hitset_kind) {
            case HitSetVecKind::ULong: return static_cast<unsigned long long>((*Track_hitSet_ul)[i]);
            case HitSetVecKind::ULLong: return (*Track_hitSet_ull)[i];
            case HitSetVecKind::None: return 0ULL;
        }
        return 0ULL;
    }

    void open(const std::string& fpath, ReduceMode mode) {
        path = fpath;
        file.reset(TFile::Open(fpath.c_str(), "READ"));
        if (!file || file->IsZombie()) {
            throw std::runtime_error("Failed to open PHYS ROOT file: " + fpath);
        }
        tree = dynamic_cast<TTree*>(file->Get("nt"));
        if (!tree) {
            throw std::runtime_error("Missing TTree 'nt' in " + fpath);
        }
        n_entries = tree->GetEntries();
        tree->SetBranchStatus("*", 0);

        // Mandatory event scalars
        bindBranch("eventID", &eventID, true);
        bindBranch("longTracks", &longTracks, true);
        has_propError = bindBranch("Track_PropagationError", &propError, false);
        has_nClusters[0] = bindBranch("nClusters0", &nClusters[0], false);
        has_nClusters[1] = bindBranch("nClusters1", &nClusters[1], false);
        has_nClusters[2] = bindBranch("nClusters2", &nClusters[2], false);
        has_nClusters[3] = bindBranch("nClusters3", &nClusters[3], false);

        // Truth vectors
        bindBranch("truth_pdg", &truth_pdg, true);
        bindTruthBarcode();
        bindBranch("truth_P", &truth_P, true);
        bindBranch("truth_px", &truth_px, true);
        bindBranch("truth_py", &truth_py, true);
        bindBranch("truth_pz", &truth_pz, true);
        bindBranch("truth_theta", &truth_theta, false);
        bindBranch("truth_phi", &truth_phi, false);
        bindBranch("truth_isFiducial", &truth_isFiducial, false);

        if (mode == ReduceMode::OfficialE) {
            bindBranch("truth_prod_x", &truth_prod_x, false);
            bindBranch("truth_prod_y", &truth_prod_y, false);
            bindBranch("truth_prod_z", &truth_prod_z, false);
            bindBranch("truth_st1_x", &truth_st_x[1], false);
            bindBranch("truth_st1_y", &truth_st_y[1], false);
            bindBranch("truth_st1_z", &truth_st_z[1], false);
            bindBranch("truth_st1_px", &truth_st_px[1], false);
            bindBranch("truth_st1_py", &truth_st_py[1], false);
            bindBranch("truth_st1_pz", &truth_st_pz[1], false);
        } else {
            for (int s = 0; s < 4; ++s) {
                const std::string pfx = "truth_st" + std::to_string(s) + "_";
                bindBranch((pfx + "px").c_str(), &truth_st_px[s], false);
                bindBranch((pfx + "py").c_str(), &truth_st_py[s], false);
                bindBranch((pfx + "pz").c_str(), &truth_st_pz[s], false);
            }
        }

        // Track vectors
        bindBranch("Track_p0", &Track_p0, true);
        bindBranch("Track_p1", &Track_p1, true);
        bindBranch("Track_px0", &Track_px0, true);
        bindBranch("Track_py0", &Track_py0, true);
        bindBranch("Track_pz0", &Track_pz0, true);
        bindBranch("Track_Chi2", &Track_Chi2, true);
        bindBranch("Track_nDoF", &Track_nDoF, true);
        bindBranch("Track_nMeasurements", &Track_nMeasurements, false);
        bindHitSet();
        bindBranch("Track_nLayers", &Track_nLayers, true);
        bindBranch("Track_charge", &Track_charge, true);
        bindBranch("Track_InStation0", &Track_InStation[0], true);
        bindBranch("Track_InStation1", &Track_InStation[1], true);
        bindBranch("Track_InStation2", &Track_InStation[2], true);
        bindBranch("Track_InStation3", &Track_InStation[3], true);
        bindBranch("Track_r_atMaxRadius", &Track_r_atMaxRadius, true);
        bindBranch("Track_X_atVetoNu", &Track_X_atVetoNu, false);
        bindBranch("Track_Y_atVetoNu", &Track_Y_atVetoNu, false);
        if (mode == ReduceMode::Mc24MuMerge) {
            bindBranch("Track_z0", &Track_z0, false);
            bindBranch("Track_z1", &Track_z1, false);
        }
        bindBranch("Track_isForward", &Track_isForward, false);

        // Track truth match
        bindBranch("t_barcode", &t_barcode, false);
        bindBranch("t_pdg", &t_pdg, false);
        bindBranch("t_truthHitRatio", &t_truthHitRatio, false);
    }

    void getEntry(Long64_t e) {
        const Int_t bytes = tree->GetEntry(e);
        if (bytes < 0) {
            throw std::runtime_error(
                "TTree::GetEntry failed (rc=" + std::to_string(bytes) +
                ") at entry " + std::to_string(e) + " in " + path);
        }
    }
};

struct PrimaryMuonTruth {
    int idx = -1;
    int pdg = 0;
    Char_t q_true = 0;
    int barcode = -1;
    Char_t is_fiducial = 0;
    double p_MeV = -1.0;
    double px_MeV = 0.0;
    double py_MeV = 0.0;
    double pz_MeV = 0.0;
    float theta_rad = -1.0f;
    float phi_rad = -1.0f;
    std::array<float, 4> p_st_GeV = {-1.0f, -1.0f, -1.0f, -1.0f};
    float theta_st1_rad = -1.0f;
};

PrimaryMuonTruth extractPrimaryMuon(const PhysReader& r) {
    PrimaryMuonTruth pt;
    if (!r.truth_pdg || !r.truth_P || !r.truth_px || !r.truth_py || !r.truth_pz) {
        return pt;
    }
    const size_t n = r.truth_pdg->size();
    if (n == 0 || r.truth_P->size() != n || r.truth_px->size() != n ||
        r.truth_py->size() != n || r.truth_pz->size() != n) {
        throw std::runtime_error(
            "Inconsistent truth vector sizes in " + r.path +
            " (pdg=" + std::to_string(n) + ", P=" + std::to_string(r.truth_P->size()) + ")");
    }

    int chosen = -1;
    int64_t best_bc = std::numeric_limits<int64_t>::max();
    const bool has_bc = (r.barcode_kind != BarcodeVecKind::None && r.truthBarcodeSize() == n);

    if (has_bc) {
        for (size_t i = 0; i < n; ++i) {
            if (std::abs((*r.truth_pdg)[i]) != 13) {
                continue;
            }
            const int64_t bc = r.truthBarcodeAt(i);
            if (bc > 0 && bc < 200000 && bc < best_bc) {
                best_bc = bc;
                chosen = static_cast<int>(i);
            }
        }
    }

    if (chosen < 0) {
        for (size_t i = 0; i < n; ++i) {
            if (std::abs((*r.truth_pdg)[i]) == 13) {
                chosen = static_cast<int>(i);
                break;
            }
        }
    }

    if (chosen < 0) {
        return pt;
    }

    const size_t u = static_cast<size_t>(chosen);
    pt.idx = chosen;
    pt.pdg = (*r.truth_pdg)[u];
    pt.q_true = (pt.pdg == 13) ? static_cast<Char_t>(-1)
                               : ((pt.pdg == -13) ? static_cast<Char_t>(1) : static_cast<Char_t>(0));

    if (has_bc) {
        const int64_t bc = r.truthBarcodeAt(u);
        if (bc >= 0 && bc <= static_cast<int64_t>(std::numeric_limits<Int_t>::max())) {
            pt.barcode = static_cast<Int_t>(bc);
        } else {
            pt.barcode = -1;
        }
    } else {
        pt.barcode = -1;
    }

    if (r.truth_isFiducial && u < r.truth_isFiducial->size()) {
        pt.is_fiducial = (*r.truth_isFiducial)[u] ? static_cast<Char_t>(1) : static_cast<Char_t>(0);
    } else {
        pt.is_fiducial = 0;
    }

    pt.p_MeV = (*r.truth_P)[u];
    pt.px_MeV = (*r.truth_px)[u];
    pt.py_MeV = (*r.truth_py)[u];
    pt.pz_MeV = (*r.truth_pz)[u];

    if (r.truth_theta && u < r.truth_theta->size() && std::isfinite((*r.truth_theta)[u])) {
        pt.theta_rad = static_cast<float>((*r.truth_theta)[u]);
    } else if (std::isfinite(pt.px_MeV) && std::isfinite(pt.py_MeV) && std::isfinite(pt.pz_MeV) &&
               pt.p_MeV > 0.0) {
        pt.theta_rad = static_cast<float>(std::atan2(std::hypot(pt.px_MeV, pt.py_MeV), pt.pz_MeV));
    }

    if (r.truth_phi && u < r.truth_phi->size() && std::isfinite((*r.truth_phi)[u])) {
        pt.phi_rad = static_cast<float>((*r.truth_phi)[u]);
    } else if (std::isfinite(pt.px_MeV) && std::isfinite(pt.py_MeV) && pt.p_MeV > 0.0) {
        pt.phi_rad = static_cast<float>(std::atan2(pt.py_MeV, pt.px_MeV));
    }

    for (int s = 0; s < 4; ++s) {
        if (r.truth_st_px[s] && r.truth_st_py[s] && r.truth_st_pz[s] &&
            u < r.truth_st_px[s]->size() && u < r.truth_st_py[s]->size() &&
            u < r.truth_st_pz[s]->size()) {
            const double spx = (*r.truth_st_px[s])[u];
            const double spy = (*r.truth_st_py[s])[u];
            const double spz = (*r.truth_st_pz[s])[u];
            if (std::isfinite(spx) && std::isfinite(spy) && std::isfinite(spz)) {
                const double sp = std::hypot(spx, spy, spz);
                if (std::isfinite(sp) && sp > 0.0) {
                    pt.p_st_GeV[s] = static_cast<float>(sp * kMeVToGeV);
                    if (s == 1 && std::fabs(spz) > 0.0) {
                        pt.theta_st1_rad = static_cast<float>(std::hypot(spx, spy) / std::fabs(spz));
                    }
                }
            }
        }
    }
    return pt;
}

struct PrimaryElectronTruth {
    size_t raw_idx = 0;
    Int_t pdg = 0;
    Char_t q_true = 0;
    Int_t barcode = -1;
    Char_t is_fiducial = 0;
    Char_t in_dv = 0;
    double p_MeV = -1.0;
    double px_MeV = 0.0;
    double py_MeV = 0.0;
    double pz_MeV = 0.0;
    float theta_rad = -1.0f;
    float phi_rad = -1.0f;
    double prod_x_mm = kSentinelLarge;
    double prod_y_mm = kSentinelLarge;
    double prod_z_mm = kSentinelLarge;
    double st1_x_mm = std::numeric_limits<double>::quiet_NaN();
    double st1_y_mm = std::numeric_limits<double>::quiet_NaN();
    double st1_z_mm = std::numeric_limits<double>::quiet_NaN();
    float p_st1_GeV = -1.0f;
    float dr_partner_s1_mm = -1.0f;
    float dy_partner_s1_mm = -1.0f;
};

std::vector<PrimaryElectronTruth> extractPrimaryElectrons(const PhysReader& r) {
    std::vector<PrimaryElectronTruth> out;
    if (!r.truth_pdg || !r.truth_P || !r.truth_px || !r.truth_py || !r.truth_pz) {
        return out;
    }
    const size_t n = r.truth_pdg->size();
    if (n == 0) {
        return out;
    }
    if (r.truth_P->size() != n || r.truth_px->size() != n ||
        r.truth_py->size() != n || r.truth_pz->size() != n) {
        throw std::runtime_error(
            "Inconsistent truth vector sizes in " + r.path +
            " (pdg=" + std::to_string(n) + ", P=" + std::to_string(r.truth_P->size()) + ")");
    }

    const bool has_bc = (r.barcode_kind != BarcodeVecKind::None && r.truthBarcodeSize() == n);

    struct Cand {
        int64_t sort_bc;
        size_t idx;
    };
    std::vector<Cand> cands;
    if (has_bc) {
        for (size_t i = 0; i < n; ++i) {
            if (std::abs((*r.truth_pdg)[i]) != 11) {
                continue;
            }
            const int64_t bc = r.truthBarcodeAt(i);
            if (bc > 0 && bc < 200000) {
                cands.push_back(Cand{bc, i});
            }
        }
        std::sort(cands.begin(), cands.end(), [](const Cand& a, const Cand& b) {
            if (a.sort_bc != b.sort_bc) {
                return a.sort_bc < b.sort_bc;
            }
            return a.idx < b.idx;
        });
    } else {
        // Fallback when neither truth_barcode nor size-matched truthParticleBarcode is present
        for (size_t i = 0; i < n; ++i) {
            if (std::abs((*r.truth_pdg)[i]) == 11) {
                cands.push_back(Cand{static_cast<int64_t>(i), i});
            }
        }
    }

    out.reserve(cands.size());
    const double qnan = std::numeric_limits<double>::quiet_NaN();
    for (const auto& c : cands) {
        const size_t u = c.idx;
        PrimaryElectronTruth pe;
        pe.raw_idx = u;
        pe.pdg = (*r.truth_pdg)[u];
        pe.q_true = (pe.pdg == 11) ? static_cast<Char_t>(-1)
                                   : ((pe.pdg == -11) ? static_cast<Char_t>(1) : static_cast<Char_t>(0));
        if (has_bc) {
            const int64_t bc = r.truthBarcodeAt(u);
            if (bc > 0 && bc <= static_cast<int64_t>(std::numeric_limits<Int_t>::max())) {
                pe.barcode = static_cast<Int_t>(bc);
            } else {
                pe.barcode = -1;
            }
        } else {
            pe.barcode = -1;
        }

        if (r.truth_isFiducial && u < r.truth_isFiducial->size()) {
            pe.is_fiducial = (*r.truth_isFiducial)[u] ? static_cast<Char_t>(1) : static_cast<Char_t>(0);
        }

        pe.p_MeV = (*r.truth_P)[u];
        pe.px_MeV = (*r.truth_px)[u];
        pe.py_MeV = (*r.truth_py)[u];
        pe.pz_MeV = (*r.truth_pz)[u];

        if (r.truth_theta && u < r.truth_theta->size() && std::isfinite((*r.truth_theta)[u])) {
            pe.theta_rad = static_cast<float>((*r.truth_theta)[u]);
        } else if (std::isfinite(pe.px_MeV) && std::isfinite(pe.py_MeV) && std::isfinite(pe.pz_MeV) &&
                   pe.p_MeV > 0.0) {
            pe.theta_rad = static_cast<float>(std::atan2(std::hypot(pe.px_MeV, pe.py_MeV), pe.pz_MeV));
        }

        if (r.truth_phi && u < r.truth_phi->size() && std::isfinite((*r.truth_phi)[u])) {
            pe.phi_rad = static_cast<float>((*r.truth_phi)[u]);
        } else if (std::isfinite(pe.px_MeV) && std::isfinite(pe.py_MeV) && pe.p_MeV > 0.0) {
            pe.phi_rad = static_cast<float>(std::atan2(pe.py_MeV, pe.px_MeV));
        }

        if (r.truth_prod_x && u < r.truth_prod_x->size()) {
            pe.prod_x_mm = (*r.truth_prod_x)[u];
        }
        if (r.truth_prod_y && u < r.truth_prod_y->size()) {
            pe.prod_y_mm = (*r.truth_prod_y)[u];
        }
        if (r.truth_prod_z && u < r.truth_prod_z->size()) {
            pe.prod_z_mm = (*r.truth_prod_z)[u];
        }

        pe.st1_x_mm = (r.truth_st_x[1] && u < r.truth_st_x[1]->size()) ? (*r.truth_st_x[1])[u] : qnan;
        pe.st1_y_mm = (r.truth_st_y[1] && u < r.truth_st_y[1]->size()) ? (*r.truth_st_y[1])[u] : qnan;
        pe.st1_z_mm = (r.truth_st_z[1] && u < r.truth_st_z[1]->size()) ? (*r.truth_st_z[1])[u] : qnan;

        if (r.truth_st_px[1] && r.truth_st_py[1] && r.truth_st_pz[1] &&
            u < r.truth_st_px[1]->size() && u < r.truth_st_py[1]->size() &&
            u < r.truth_st_pz[1]->size()) {
            const double spx = (*r.truth_st_px[1])[u];
            const double spy = (*r.truth_st_py[1])[u];
            const double spz = (*r.truth_st_pz[1])[u];
            if (std::isfinite(spx) && std::isfinite(spy) && std::isfinite(spz)) {
                const double sp = std::hypot(spx, spy, spz);
                if (std::isfinite(sp) && sp > 0.0) {
                    pe.p_st1_GeV = static_cast<float>(sp * kMeVToGeV);
                }
            }
        }

        // Decay-volume definition from Stage 16 Contract (#547 §0.4 & §2.C):
        //   -1550.0 < prod_z_mm < 0.0 && isfinite(st1_x_mm) && isfinite(st1_y_mm)
        const bool dv_ok = std::isfinite(pe.prod_z_mm) &&
                           (pe.prod_z_mm > -1550.0) && (pe.prod_z_mm < 0.0) &&
                           std::isfinite(pe.st1_x_mm) && std::isfinite(pe.st1_y_mm);
        pe.in_dv = dv_ok ? static_cast<Char_t>(1) : static_cast<Char_t>(0);

        out.push_back(pe);
    }

    // Compute exact partner separation at Station 1 (mm)
    if (out.size() == 1) {
        // Single-electron event (e.g., MC22 100020): isolated by definition
        out[0].dr_partner_s1_mm = kSentinelLarge;
        out[0].dy_partner_s1_mm = kSentinelLarge;
    } else if (out.size() >= 2) {
        for (size_t a = 0; a < out.size(); ++a) {
            out[a].dr_partner_s1_mm = -1.0f;
            out[a].dy_partner_s1_mm = -1.0f;
            if (!std::isfinite(out[a].st1_x_mm) || !std::isfinite(out[a].st1_y_mm)) {
                continue;
            }
            double best_dr = std::numeric_limits<double>::infinity();
            double best_dy = -1.0;
            for (size_t b = 0; b < out.size(); ++b) {
                if (b == a) {
                    continue;
                }
                if (!std::isfinite(out[b].st1_x_mm) || !std::isfinite(out[b].st1_y_mm)) {
                    continue;
                }
                const double dx = out[a].st1_x_mm - out[b].st1_x_mm;
                const double dy = out[a].st1_y_mm - out[b].st1_y_mm;
                const double dr = std::hypot(dx, dy);
                if (std::isfinite(dr) && dr < best_dr) {
                    best_dr = dr;
                    best_dy = std::fabs(dy);
                }
            }
            if (std::isfinite(best_dr)) {
                out[a].dr_partner_s1_mm = static_cast<float>(best_dr);
                out[a].dy_partner_s1_mm = static_cast<float>(best_dy);
            }
        }
    }
    return out;
}

struct StreamStats {
    int64_t n_events_with_tracks = 0;
    int64_t n_tracks_total = 0;
    // mc24_mu_refresh / mc24_mu_merge counters
    int64_t n_prl_good = 0;
    int64_t n_prl_flip = 0;
    int64_t n_prl_full4st_good = 0;
    int64_t n_prl_full4st_flip = 0;
    int64_t n_in_st0_nonzero = 0;
    int64_t n_is_forward_tracks = 0;
    int64_t n_is_backward_tracks = 0;
    // official_e counters
    int64_t n_good95_matched = 0;
    int64_t n_good95_flip = 0;
    // HitSet / nMeasurements diagnostics
    int64_t n_nmeas_hitset_realigned = 0;
    int64_t n_nmeas_ndof_fallback = 0;
};

// Resolve per-track measurement count cleanly, guarding against the upstream
// NtupleDumperAlg.cxx quirk where m_hitSet and m_nMeasurements are pushed
// BEFORE the 3-station filter `if (st1==0 || st2==0 || st3==0) continue;`.
std::vector<Short_t> resolveNMeasurements(
    const PhysReader& r, size_t n_tracks, StreamStats& stats) {
    std::vector<Short_t> out(n_tracks, 0);
    if (n_tracks == 0) {
        return out;
    }

    if (r.Track_nMeasurements && r.Track_nMeasurements->size() == n_tracks) {
        for (size_t i = 0; i < n_tracks; ++i) {
            out[i] = clampShort(static_cast<long long>((*r.Track_nMeasurements)[i]));
        }
        return out;
    }

    if (r.Track_nMeasurements && r.hitset_kind != HitSetVecKind::None &&
        r.hitSetSize() == r.Track_nMeasurements->size() &&
        r.Track_nMeasurements->size() > n_tracks) {
        std::vector<Short_t> filtered;
        filtered.reserve(n_tracks);
        for (size_t j = 0; j < r.Track_nMeasurements->size(); ++j) {
            const unsigned long long hs = r.hitSetAt(j);
            if ((hs & kMaskSt1) && (hs & kMaskSt2) && (hs & kMaskSt3)) {
                filtered.push_back(
                    clampShort(static_cast<long long>((*r.Track_nMeasurements)[j])));
            }
        }
        if (filtered.size() == n_tracks) {
            stats.n_nmeas_hitset_realigned += 1;
            return filtered;
        }
    }

    stats.n_nmeas_ndof_fallback += 1;
    for (size_t i = 0; i < n_tracks; ++i) {
        const double nd = (*r.Track_nDoF)[i];
        const long long est = std::isfinite(nd) ? (std::llround(nd) + 5LL) : 0LL;
        out[i] = clampShort(est);
    }
    return out;
}

std::string readValidatedJsonObject(const std::string& path) {
    if (path.empty()) {
        return "";
    }
    std::ifstream ifs(path);
    if (!ifs) {
        throw std::runtime_error("Failed to open --subchunk-manifest: " + path);
    }
    std::ostringstream oss;
    oss << ifs.rdbuf();
    std::string content = trimCopy(oss.str());
    if (content.empty()) {
        return "";
    }
    if (content.front() != '{' || content.back() != '}') {
        throw std::runtime_error("--subchunk-manifest must contain a JSON object: " + path);
    }
    return content;
}

void writeAtomicJson(const std::string& out_json, const std::string& payload) {
    const std::string tmp_json =
        out_json + ".tmp." + std::to_string(static_cast<long long>(getpid()));
    {
        std::ofstream ofs(tmp_json, std::ios::binary | std::ios::trunc);
        if (!ofs) {
            throw std::runtime_error("Failed to open temp summary JSON: " + tmp_json);
        }
        ofs << payload;
        ofs.flush();
        if (!ofs.good()) {
            throw std::runtime_error("Write failure on temp summary JSON: " + tmp_json);
        }
    }
    if (std::rename(tmp_json.c_str(), out_json.c_str()) != 0) {
        std::remove(tmp_json.c_str());
        throw std::runtime_error("Atomic rename failed for summary JSON: " + out_json);
    }
}

void validateTrackVectorLengths(const PhysReader& r, size_t n_tracks, Int_t event_row) {
    if (r.Track_p1->size() != n_tracks || r.Track_px0->size() != n_tracks ||
        r.Track_py0->size() != n_tracks || r.Track_pz0->size() != n_tracks ||
        r.Track_Chi2->size() != n_tracks || r.Track_nDoF->size() != n_tracks ||
        r.Track_nLayers->size() != n_tracks || r.Track_charge->size() != n_tracks ||
        r.Track_InStation[0]->size() != n_tracks || r.Track_InStation[1]->size() != n_tracks ||
        r.Track_InStation[2]->size() != n_tracks || r.Track_InStation[3]->size() != n_tracks ||
        r.Track_r_atMaxRadius->size() != n_tracks) {
        throw std::runtime_error(
            "Inconsistent track vector lengths at event_row=" +
            std::to_string(event_row) + " in " + r.path);
    }
}

int runMc24Mu(
    const CliOptions& opt,
    const std::vector<StreamSpec>& streams,
    const std::vector<Long64_t>& subchunk_entries,
    const std::string& manifest_raw) {
    const size_t n_builds = opt.builds.size();
    const size_t n_streams = streams.size();
    const bool is_merge_mode = (opt.mode == ReduceMode::Mc24MuMerge);

    size_t clus_reader_idx = 0;
    if (is_merge_mode) {
        for (size_t s_idx = 0; s_idx < n_streams; ++s_idx) {
            if (streams[s_idx].build.build_id != 0) {
                clus_reader_idx = s_idx;
                break;
            }
        }
    }

    const Int_t comp_settings =
        ROOT::CompressionSettings(ROOT::RCompressionSetting::EAlgorithm::kZSTD, 9);
    std::unique_ptr<TFile> out_file(
        TFile::Open(opt.out_root.c_str(), "RECREATE", "", comp_settings));
    if (!out_file || out_file->IsZombie()) {
        throw std::runtime_error("Failed to create output ROOT file: " + opt.out_root);
    }

    // TTree 1: mc24_events (BIT-IDENTICAL 23-branch schema to Stage 15)
    TTree* ev_tree = new TTree(
        "mc24_events",
        is_merge_mode ? "Stage 16 MC24 muon merge events" : "Stage 16 MC24 muon refresh events");
    Int_t ev_dataset_id = opt.dataset_id;
    Int_t ev_file_id = opt.file_id;
    Int_t ev_source_entry = 0;
    Int_t ev_event_id = 0;
    Int_t ev_primary_pdg = 0;
    Char_t ev_q_true = 0;
    Int_t ev_primary_barcode = -1;
    Char_t ev_truth_is_fiducial = 0;
    Float_t ev_p_gen_GeV = -1.0f;
    Float_t ev_px_gen_GeV = 0.0f;
    Float_t ev_py_gen_GeV = 0.0f;
    Float_t ev_pz_gen_GeV = 0.0f;
    Float_t ev_theta_gen_rad = -1.0f;
    Float_t ev_phi_gen_rad = -1.0f;
    Float_t ev_p_st0_GeV = -1.0f;
    Float_t ev_p_st1_GeV = -1.0f;
    Float_t ev_p_st2_GeV = -1.0f;
    Float_t ev_p_st3_GeV = -1.0f;
    Float_t ev_theta_st1_rad = -1.0f;
    Int_t ev_n_clus_0 = 0;
    Int_t ev_n_clus_1 = 0;
    Int_t ev_n_clus_2 = 0;
    Int_t ev_n_clus_3 = 0;

    ev_tree->Branch("dataset_id", &ev_dataset_id, "dataset_id/I");
    ev_tree->Branch("file_id", &ev_file_id, "file_id/I");
    ev_tree->Branch("source_entry", &ev_source_entry, "source_entry/I");
    ev_tree->Branch("event_id", &ev_event_id, "event_id/I");
    ev_tree->Branch("primary_pdg", &ev_primary_pdg, "primary_pdg/I");
    ev_tree->Branch("q_true", &ev_q_true, "q_true/B");
    ev_tree->Branch("primary_barcode", &ev_primary_barcode, "primary_barcode/I");
    ev_tree->Branch("truth_is_fiducial", &ev_truth_is_fiducial, "truth_is_fiducial/B");
    ev_tree->Branch("p_gen_GeV", &ev_p_gen_GeV, "p_gen_GeV/F");
    ev_tree->Branch("px_gen_GeV", &ev_px_gen_GeV, "px_gen_GeV/F");
    ev_tree->Branch("py_gen_GeV", &ev_py_gen_GeV, "py_gen_GeV/F");
    ev_tree->Branch("pz_gen_GeV", &ev_pz_gen_GeV, "pz_gen_GeV/F");
    ev_tree->Branch("theta_gen_rad", &ev_theta_gen_rad, "theta_gen_rad/F");
    ev_tree->Branch("phi_gen_rad", &ev_phi_gen_rad, "phi_gen_rad/F");
    ev_tree->Branch("p_st0_GeV", &ev_p_st0_GeV, "p_st0_GeV/F");
    ev_tree->Branch("p_st1_GeV", &ev_p_st1_GeV, "p_st1_GeV/F");
    ev_tree->Branch("p_st2_GeV", &ev_p_st2_GeV, "p_st2_GeV/F");
    ev_tree->Branch("p_st3_GeV", &ev_p_st3_GeV, "p_st3_GeV/F");
    ev_tree->Branch("theta_st1_rad", &ev_theta_st1_rad, "theta_st1_rad/F");
    ev_tree->Branch("n_clus_0", &ev_n_clus_0, "n_clus_0/I");
    ev_tree->Branch("n_clus_1", &ev_n_clus_1, "n_clus_1/I");
    ev_tree->Branch("n_clus_2", &ev_n_clus_2, "n_clus_2/I");
    ev_tree->Branch("n_clus_3", &ev_n_clus_3, "n_clus_3/I");

    // TTree 2: mc24_tracks (28-branch Stage 15 schema for mc24_mu_refresh;
    // +2 optional z0_mm/z1_mm branches = 30 branches in mc24_mu_merge mode)
    TTree* trk_tree = new TTree(
        "mc24_tracks",
        is_merge_mode ? "Stage 16 MC24 muon merge tracks" : "Stage 16 MC24 muon refresh tracks");
    Int_t trk_event_row = 0;
    Int_t trk_source_entry = 0;
    Char_t trk_build_id = 0;
    Char_t trk_col_id = 0;
    Short_t trk_long_tracks = 0;
    Short_t trk_track_idx = 0;
    Char_t trk_q_reco = 0;
    Float_t trk_p0_GeV = 0.0f;
    Float_t trk_p1_GeV = 0.0f;
    Float_t trk_px0_GeV = 0.0f;
    Float_t trk_py0_GeV = 0.0f;
    Float_t trk_pz0_GeV = 0.0f;
    Float_t trk_chi2 = 0.0f;
    Short_t trk_ndof = 0;
    Short_t trk_n_meas = 0;
    Short_t trk_n_layers = 0;
    Short_t trk_in_st0 = 0;
    Short_t trk_in_st1 = 0;
    Short_t trk_in_st2 = 0;
    Short_t trk_in_st3 = 0;
    Float_t trk_r_max_mm = 0.0f;
    Float_t trk_x_vetonu_mm = kSentinelLarge;
    Float_t trk_y_vetonu_mm = kSentinelLarge;
    Char_t trk_is_forward = 0;
    Char_t trk_prop_err = 0;
    Int_t trk_truth_bc = -1;
    Int_t trk_truth_pdg = 0;
    Float_t trk_truth_hit_ratio = -1.0f;
    Float_t trk_z0_mm = std::numeric_limits<float>::quiet_NaN();
    Float_t trk_z1_mm = std::numeric_limits<float>::quiet_NaN();

    trk_tree->Branch("event_row", &trk_event_row, "event_row/I");
    trk_tree->Branch("source_entry", &trk_source_entry, "source_entry/I");
    trk_tree->Branch("build_id", &trk_build_id, "build_id/B");
    trk_tree->Branch("col_id", &trk_col_id, "col_id/B");
    trk_tree->Branch("long_tracks", &trk_long_tracks, "long_tracks/S");
    trk_tree->Branch("track_idx", &trk_track_idx, "track_idx/S");
    trk_tree->Branch("q_reco", &trk_q_reco, "q_reco/B");
    trk_tree->Branch("p0_GeV", &trk_p0_GeV, "p0_GeV/F");
    trk_tree->Branch("p1_GeV", &trk_p1_GeV, "p1_GeV/F");
    trk_tree->Branch("px0_GeV", &trk_px0_GeV, "px0_GeV/F");
    trk_tree->Branch("py0_GeV", &trk_py0_GeV, "py0_GeV/F");
    trk_tree->Branch("pz0_GeV", &trk_pz0_GeV, "pz0_GeV/F");
    trk_tree->Branch("chi2", &trk_chi2, "chi2/F");
    trk_tree->Branch("ndof", &trk_ndof, "ndof/S");
    trk_tree->Branch("n_meas", &trk_n_meas, "n_meas/S");
    trk_tree->Branch("n_layers", &trk_n_layers, "n_layers/S");
    trk_tree->Branch("in_st0", &trk_in_st0, "in_st0/S");
    trk_tree->Branch("in_st1", &trk_in_st1, "in_st1/S");
    trk_tree->Branch("in_st2", &trk_in_st2, "in_st2/S");
    trk_tree->Branch("in_st3", &trk_in_st3, "in_st3/S");
    trk_tree->Branch("r_max_mm", &trk_r_max_mm, "r_max_mm/F");
    trk_tree->Branch("x_vetonu_mm", &trk_x_vetonu_mm, "x_vetonu_mm/F");
    trk_tree->Branch("y_vetonu_mm", &trk_y_vetonu_mm, "y_vetonu_mm/F");
    trk_tree->Branch("is_forward", &trk_is_forward, "is_forward/B");
    trk_tree->Branch("prop_err", &trk_prop_err, "prop_err/B");
    trk_tree->Branch("track_truth_bc", &trk_truth_bc, "track_truth_bc/I");
    trk_tree->Branch("track_truth_pdg", &trk_truth_pdg, "track_truth_pdg/I");
    trk_tree->Branch("truth_hit_ratio", &trk_truth_hit_ratio, "truth_hit_ratio/F");
    if (is_merge_mode) {
        trk_tree->Branch("z0_mm", &trk_z0_mm, "z0_mm/F");
        trk_tree->Branch("z1_mm", &trk_z1_mm, "z1_mm/F");
    }

    std::vector<StreamStats> stream_stats(n_streams);
    double max_align_dp_MeV = 0.0;
    int64_t n_primary_pdg_mismatch = 0;
    int64_t n_missing_primary_muon = 0;
    Int_t event_row = 0;

    const int expected_pdg =
        (opt.dataset_id == 100047) ? 13 : ((opt.dataset_id == 100048) ? -13 : 0);

    for (int c = 0; c < opt.n_subchunks; ++c) {
        std::vector<PhysReader> readers(n_streams);
        for (size_t s_idx = 0; s_idx < n_streams; ++s_idx) {
            const std::string fpath =
                opt.work_dir + "/sub_c" + std::to_string(c) + "_" +
                streams[s_idx].build.name + "/phys_" + streams[s_idx].col.name + ".root";
            readers[s_idx].open(fpath, opt.mode);
        }

        const Long64_t n_local = subchunk_entries[static_cast<size_t>(c)];
        for (Long64_t e = 0; e < n_local; ++e) {
            for (size_t s_idx = 0; s_idx < n_streams; ++s_idx) {
                readers[s_idx].getEntry(e);
            }

            const PrimaryMuonTruth pt0 = extractPrimaryMuon(readers[0]);
            if (pt0.idx < 0) {
                n_missing_primary_muon += 1;
            }
            if (expected_pdg != 0 && pt0.pdg != expected_pdg) {
                n_primary_pdg_mismatch += 1;
            }

            for (size_t s_idx = 1; s_idx < n_streams; ++s_idx) {
                if (readers[s_idx].eventID != readers[0].eventID) {
                    throw std::runtime_error(
                        "eventID desync at subchunk=" + std::to_string(c) +
                        " local_entry=" + std::to_string(e) +
                        " global_row=" + std::to_string(event_row) +
                        " stream=" + std::to_string(s_idx) +
                        " (" + readers[s_idx].path + "): got " +
                        std::to_string(readers[s_idx].eventID) + ", expected " +
                        std::to_string(readers[0].eventID));
                }
                const PrimaryMuonTruth ptk = extractPrimaryMuon(readers[s_idx]);
                if (ptk.pdg != pt0.pdg) {
                    throw std::runtime_error(
                        "Primary truth_pdg desync at subchunk=" + std::to_string(c) +
                        " local_entry=" + std::to_string(e) +
                        " stream=" + std::to_string(s_idx) +
                        ": got " + std::to_string(ptk.pdg) + ", expected " +
                        std::to_string(pt0.pdg));
                }
                if (!std::isfinite(pt0.p_MeV) || !std::isfinite(ptk.p_MeV)) {
                    throw std::runtime_error(
                        "Non-finite primary truth_P at subchunk=" + std::to_string(c) +
                        " local_entry=" + std::to_string(e) +
                        " stream=" + std::to_string(s_idx));
                }
                const double dp = std::fabs(ptk.p_MeV - pt0.p_MeV);
                if (dp > max_align_dp_MeV) {
                    max_align_dp_MeV = dp;
                }
                if (dp >= kMaxAlignDpMeV) {
                    throw std::runtime_error(
                        "Primary truth_P desync (|dp|=" + std::to_string(dp) +
                        " MeV >= 1e-3 MeV) at subchunk=" + std::to_string(c) +
                        " local_entry=" + std::to_string(e) +
                        " stream=" + std::to_string(s_idx));
                }
            }

            ev_dataset_id = opt.dataset_id;
            ev_file_id = opt.file_id;
            ev_source_entry = opt.skip + event_row;
            ev_event_id = readers[0].eventID;
            ev_primary_pdg = pt0.pdg;
            ev_q_true = pt0.q_true;
            ev_primary_barcode = pt0.barcode;
            ev_truth_is_fiducial = pt0.is_fiducial;
            ev_p_gen_GeV = (pt0.p_MeV >= 0.0) ? static_cast<Float_t>(pt0.p_MeV * kMeVToGeV) : -1.0f;
            ev_px_gen_GeV = static_cast<Float_t>(pt0.px_MeV * kMeVToGeV);
            ev_py_gen_GeV = static_cast<Float_t>(pt0.py_MeV * kMeVToGeV);
            ev_pz_gen_GeV = static_cast<Float_t>(pt0.pz_MeV * kMeVToGeV);
            ev_theta_gen_rad = pt0.theta_rad;
            ev_phi_gen_rad = pt0.phi_rad;
            ev_p_st0_GeV = pt0.p_st_GeV[0];
            ev_p_st1_GeV = pt0.p_st_GeV[1];
            ev_p_st2_GeV = pt0.p_st_GeV[2];
            ev_p_st3_GeV = pt0.p_st_GeV[3];
            ev_theta_st1_rad = pt0.theta_st1_rad;
            ev_n_clus_0 =
                readers[clus_reader_idx].has_nClusters[0] ? readers[clus_reader_idx].nClusters[0] : 0;
            ev_n_clus_1 =
                readers[clus_reader_idx].has_nClusters[1] ? readers[clus_reader_idx].nClusters[1] : 0;
            ev_n_clus_2 =
                readers[clus_reader_idx].has_nClusters[2] ? readers[clus_reader_idx].nClusters[2] : 0;
            ev_n_clus_3 =
                readers[clus_reader_idx].has_nClusters[3] ? readers[clus_reader_idx].nClusters[3] : 0;
            ev_tree->Fill();

            const float qnan_f = std::numeric_limits<float>::quiet_NaN();
            for (size_t s_idx = 0; s_idx < n_streams; ++s_idx) {
                const int bid = streams[s_idx].build.build_id;
                const int cid = streams[s_idx].col.col_id;
                const PhysReader& r = readers[s_idx];
                StreamStats& st = stream_stats[s_idx];

                const size_t n_tracks = r.Track_p0->size();
                validateTrackVectorLengths(r, n_tracks, event_row);

                if (n_tracks > 0) {
                    st.n_events_with_tracks += 1;
                    st.n_tracks_total += static_cast<int64_t>(n_tracks);
                }

                const std::vector<Short_t> n_meas_vec = resolveNMeasurements(r, n_tracks, st);
                const Char_t default_fwd =
                    (cid == 4 || cid == 5)
                        ? static_cast<Char_t>(-1)
                        : ((cid == 1 || cid == 3) ? static_cast<Char_t>(1)
                                                  : static_cast<Char_t>(0));

                for (size_t i = 0; i < n_tracks; ++i) {
                    trk_event_row = event_row;
                    trk_source_entry = ev_source_entry;
                    trk_build_id = static_cast<Char_t>(bid);
                    trk_col_id = static_cast<Char_t>(cid);
                    trk_long_tracks = clampShort(r.longTracks);
                    trk_track_idx = clampShort(static_cast<long long>(i));

                    const int q_raw = (*r.Track_charge)[i];
                    trk_q_reco = (q_raw > 0)
                                     ? static_cast<Char_t>(1)
                                     : ((q_raw < 0) ? static_cast<Char_t>(-1)
                                                    : static_cast<Char_t>(0));

                    trk_p0_GeV = static_cast<Float_t>((*r.Track_p0)[i] * kMeVToGeV);
                    trk_p1_GeV = static_cast<Float_t>((*r.Track_p1)[i] * kMeVToGeV);
                    trk_px0_GeV = static_cast<Float_t>((*r.Track_px0)[i] * kMeVToGeV);
                    trk_py0_GeV = static_cast<Float_t>((*r.Track_py0)[i] * kMeVToGeV);
                    trk_pz0_GeV = static_cast<Float_t>((*r.Track_pz0)[i] * kMeVToGeV);
                    trk_chi2 = static_cast<Float_t>((*r.Track_Chi2)[i]);
                    const double ndof_d = (*r.Track_nDoF)[i];
                    trk_ndof = std::isfinite(ndof_d) ? clampShort(std::llround(ndof_d))
                                                     : static_cast<Short_t>(0);
                    trk_n_meas = n_meas_vec[i];
                    trk_n_layers = clampShort(static_cast<long long>((*r.Track_nLayers)[i]));
                    trk_in_st0 = clampShort(static_cast<long long>((*r.Track_InStation[0])[i]));
                    trk_in_st1 = clampShort(static_cast<long long>((*r.Track_InStation[1])[i]));
                    trk_in_st2 = clampShort(static_cast<long long>((*r.Track_InStation[2])[i]));
                    trk_in_st3 = clampShort(static_cast<long long>((*r.Track_InStation[3])[i]));
                    trk_r_max_mm = static_cast<Float_t>((*r.Track_r_atMaxRadius)[i]);
                    trk_x_vetonu_mm = (r.Track_X_atVetoNu && i < r.Track_X_atVetoNu->size())
                                          ? static_cast<Float_t>((*r.Track_X_atVetoNu)[i])
                                          : kSentinelLarge;
                    trk_y_vetonu_mm = (r.Track_Y_atVetoNu && i < r.Track_Y_atVetoNu->size())
                                          ? static_cast<Float_t>((*r.Track_Y_atVetoNu)[i])
                                          : kSentinelLarge;
                    trk_is_forward =
                        (r.Track_isForward && i < r.Track_isForward->size())
                            ? ((*r.Track_isForward)[i] ? static_cast<Char_t>(1)
                                                       : static_cast<Char_t>(0))
                            : default_fwd;
                    trk_prop_err =
                        r.has_propError ? clampChar(r.propError) : static_cast<Char_t>(0);
                    trk_truth_bc =
                        (r.t_barcode && i < r.t_barcode->size()) ? (*r.t_barcode)[i] : -1;
                    trk_truth_pdg = (r.t_pdg && i < r.t_pdg->size()) ? (*r.t_pdg)[i] : 0;
                    trk_truth_hit_ratio =
                        (r.t_truthHitRatio && i < r.t_truthHitRatio->size())
                            ? static_cast<Float_t>((*r.t_truthHitRatio)[i])
                            : -1.0f;
                    if (is_merge_mode) {
                        trk_z0_mm = (r.Track_z0 && i < r.Track_z0->size())
                                        ? static_cast<Float_t>((*r.Track_z0)[i])
                                        : qnan_f;
                        trk_z1_mm = (r.Track_z1 && i < r.Track_z1->size())
                                        ? static_cast<Float_t>((*r.Track_z1)[i])
                                        : qnan_f;
                    }

                    trk_tree->Fill();

                    if (trk_is_forward == 1) {
                        st.n_is_forward_tracks += 1;
                    } else if (trk_is_forward == 0) {
                        st.n_is_backward_tracks += 1;
                    }

                    if (trk_in_st0 > 0) {
                        st.n_in_st0_nonzero += 1;
                    }

                    // Exact Stage 15 PRL 2412.03186 Charge-ID + primary-match closure count
                    const bool vetonu_ok =
                        std::isfinite(trk_x_vetonu_mm) && std::isfinite(trk_y_vetonu_mm) &&
                        std::fabs(trk_x_vetonu_mm) < 1.0e5f &&
                        std::fabs(trk_y_vetonu_mm) < 1.0e5f &&
                        std::hypot(static_cast<double>(trk_x_vetonu_mm),
                                   static_cast<double>(trk_y_vetonu_mm)) < 120.0;
                    const bool angle_ok =
                        std::isfinite(trk_px0_GeV) && std::isfinite(trk_py0_GeV) &&
                        std::isfinite(trk_pz0_GeV) && std::fabs(trk_pz0_GeV) > 0.0f &&
                        (std::hypot(static_cast<double>(trk_px0_GeV),
                                    static_cast<double>(trk_py0_GeV)) /
                         std::fabs(static_cast<double>(trk_pz0_GeV))) < 0.025;
                    const bool chi2_ok =
                        trk_ndof > 0 && std::isfinite(trk_chi2) &&
                        (static_cast<double>(trk_chi2) / static_cast<double>(trk_ndof)) < 25.0;
                    const bool rmax_ok =
                        std::isfinite(trk_r_max_mm) && (trk_r_max_mm >= 0.0f) &&
                        (trk_r_max_mm < 95.0f);
                    const bool base_prl =
                        (trk_long_tracks == 1) && chi2_ok && (trk_n_layers >= 7) &&
                        (trk_n_meas >= 14) && rmax_ok && vetonu_ok && angle_ok &&
                        (trk_in_st1 > 0) && (trk_in_st2 > 0) && (trk_in_st3 > 0);
                    const bool primary_ok =
                        (ev_primary_barcode > 0) &&
                        (trk_truth_bc == ev_primary_barcode) &&
                        ((trk_truth_hit_ratio < 0.0f) || (trk_truth_hit_ratio >= kMinPurityF32));
                    const bool valid_q = (trk_q_reco != 0 && ev_q_true != 0);

                    if (base_prl && primary_ok && valid_q) {
                        ++st.n_prl_good;
                        if (trk_q_reco != ev_q_true) {
                            ++st.n_prl_flip;
                        }
                        if (trk_in_st0 > 0) {
                            ++st.n_prl_full4st_good;
                            if (trk_q_reco != ev_q_true) {
                                ++st.n_prl_full4st_flip;
                            }
                        }
                    }
                }
            }

            event_row += 1;
        }
    }

    if (event_row != opt.n_events) {
        throw std::runtime_error(
            "Internal error: wrote " + std::to_string(event_row) +
            " events, expected " + std::to_string(opt.n_events));
    }

    out_file->cd();
    ev_tree->Write("", TObject::kOverwrite);
    trk_tree->Write("", TObject::kOverwrite);
    const bool write_err = out_file->TestBit(TFile::kWriteError);
    out_file->Close();
    out_file.reset();
    if (write_err) {
        throw std::runtime_error("TFile write error while closing " + opt.out_root);
    }

    const uint64_t compact_bytes = std::filesystem::file_size(std::filesystem::path(opt.out_root));
    if (compact_bytes == 0) {
        throw std::runtime_error("Output compact ROOT file is empty: " + opt.out_root);
    }

    std::ostringstream js;
    js << std::setprecision(10);
    js << "{\n";
    js << "  \"schema_version\": 1,\n";
    js << "  \"status\": \"ok\",\n";
    js << "  \"mode\": \"" << jsonEscape(opt.mode_str) << "\",\n";
    js << "  \"dataset_id\": " << opt.dataset_id << ",\n";
    js << "  \"file_id\": " << opt.file_id << ",\n";
    js << "  \"skip\": " << opt.skip << ",\n";
    js << "  \"n_events\": " << opt.n_events << ",\n";
    js << "  \"n_subchunks\": " << opt.n_subchunks << ",\n";
    js << "  \"builds\": [";
    for (size_t bi = 0; bi < n_builds; ++bi) {
        if (bi > 0) js << ", ";
        js << "\"" << jsonEscape(opt.builds[bi].name) << "\"";
    }
    js << "],\n";
    js << "  \"n_primary_pdg_mismatch\": " << n_primary_pdg_mismatch << ",\n";
    js << "  \"n_missing_primary_muon\": " << n_missing_primary_muon << ",\n";
    js << "  \"max_event_alignment_dp_MeV\": " << max_align_dp_MeV << ",\n";
    js << "  \"all_streams_aligned\": true,\n";
    js << "  \"compact_root\": \"" << jsonEscape(opt.out_root) << "\",\n";
    js << "  \"compact_root_bytes\": " << compact_bytes << ",\n";
    js << "  \"subchunk_entries\": [";
    for (int c = 0; c < opt.n_subchunks; ++c) {
        if (c > 0) js << ", ";
        js << subchunk_entries[static_cast<size_t>(c)];
    }
    js << "],\n";
    js << "  \"streams\": {\n";
    for (size_t s_idx = 0; s_idx < n_streams; ++s_idx) {
        const StreamSpec& sspec = streams[s_idx];
        const StreamStats& st = stream_stats[s_idx];
        const std::string key = sspec.build.name + "_" + sspec.col.name;
        js << "    \"" << key << "\": {\n";
        js << "      \"build_id\": " << sspec.build.build_id << ",\n";
        js << "      \"build_name\": \"" << sspec.build.name << "\",\n";
        js << "      \"col_id\": " << sspec.col.col_id << ",\n";
        js << "      \"col_name\": \"" << sspec.col.name << "\",\n";
        js << "      \"n_events_with_tracks\": " << st.n_events_with_tracks << ",\n";
        js << "      \"n_tracks_total\": " << st.n_tracks_total << ",\n";
        js << "      \"n_prl_good\": " << st.n_prl_good << ",\n";
        js << "      \"n_prl_flip\": " << st.n_prl_flip << ",\n";
        js << "      \"n_prl_full4st_good\": " << st.n_prl_full4st_good << ",\n";
        js << "      \"n_prl_full4st_flip\": " << st.n_prl_full4st_flip << ",\n";
        js << "      \"n_in_st0_nonzero\": " << st.n_in_st0_nonzero << ",\n";
        if (is_merge_mode) {
            js << "      \"n_is_forward_tracks\": " << st.n_is_forward_tracks << ",\n";
            js << "      \"n_is_backward_tracks\": " << st.n_is_backward_tracks << ",\n";
        }
        js << "      \"n_nmeas_hitset_realigned\": " << st.n_nmeas_hitset_realigned << ",\n";
        js << "      \"n_nmeas_ndof_fallback\": " << st.n_nmeas_ndof_fallback << "\n";
        js << "    }" << ((s_idx + 1 < n_streams) ? "," : "") << "\n";
    }
    js << "  }";
    if (!manifest_raw.empty()) {
        js << ",\n  \"subchunk_manifest\": " << manifest_raw << "\n";
    } else {
        js << "\n";
    }
    js << "}\n";

    writeAtomicJson(opt.out_json, js.str());
    std::cout << "[stage16_official_reduce] OK mode=" << opt.mode_str
              << " dataset=" << opt.dataset_id
              << " file=" << opt.file_id << " skip=" << opt.skip << " events=" << opt.n_events
              << " builds=" << opt.builds_csv << " max_align_dp_MeV=" << max_align_dp_MeV
              << " compact_bytes=" << compact_bytes << "\n";
    return 0;
}

int runOfficialE(
    const CliOptions& opt,
    const std::vector<ColSpec>& cols,
    const std::vector<Long64_t>& subchunk_entries,
    const std::string& manifest_raw) {
    const size_t n_builds = opt.builds.size();
    const size_t n_cols = cols.size();
    const size_t n_streams = n_builds * n_cols;

    const Int_t comp_settings =
        ROOT::CompressionSettings(ROOT::RCompressionSetting::EAlgorithm::kZSTD, 9);
    std::unique_ptr<TFile> out_file(
        TFile::Open(opt.out_root.c_str(), "RECREATE", "", comp_settings));
    if (!out_file || out_file->IsZombie()) {
        throw std::runtime_error("Failed to create output ROOT file: " + opt.out_root);
    }

    // TTree 1: official_e_events (14 branches, exact #547 §2.C schema)
    TTree* ev_tree = new TTree("official_e_events", "Stage 16 official electron events");
    Int_t ev_dataset_id = opt.dataset_id;
    Int_t ev_file_id = opt.file_id;
    Int_t ev_source_entry = 0;
    Int_t ev_event_id = 0;
    Char_t ev_n_primary_e = 0;
    Char_t ev_pair_in_dv = 0;
    Float_t ev_pair_prod_z_mm = kSentinelLarge;
    Float_t ev_pair_dr_s1_mm = -1.0f;
    Float_t ev_pair_dx_s1_mm = -1.0f;
    Float_t ev_pair_dy_s1_mm = -1.0f;
    Int_t ev_n_clus_0 = 0;
    Int_t ev_n_clus_1 = 0;
    Int_t ev_n_clus_2 = 0;
    Int_t ev_n_clus_3 = 0;

    ev_tree->Branch("dataset_id", &ev_dataset_id, "dataset_id/I");
    ev_tree->Branch("file_id", &ev_file_id, "file_id/I");
    ev_tree->Branch("source_entry", &ev_source_entry, "source_entry/I");
    ev_tree->Branch("event_id", &ev_event_id, "event_id/I");
    ev_tree->Branch("n_primary_e", &ev_n_primary_e, "n_primary_e/B");
    ev_tree->Branch("pair_in_dv", &ev_pair_in_dv, "pair_in_dv/B");
    ev_tree->Branch("pair_prod_z_mm", &ev_pair_prod_z_mm, "pair_prod_z_mm/F");
    ev_tree->Branch("pair_dr_s1_mm", &ev_pair_dr_s1_mm, "pair_dr_s1_mm/F");
    ev_tree->Branch("pair_dx_s1_mm", &ev_pair_dx_s1_mm, "pair_dx_s1_mm/F");
    ev_tree->Branch("pair_dy_s1_mm", &ev_pair_dy_s1_mm, "pair_dy_s1_mm/F");
    ev_tree->Branch("n_clus_0", &ev_n_clus_0, "n_clus_0/I");
    ev_tree->Branch("n_clus_1", &ev_n_clus_1, "n_clus_1/I");
    ev_tree->Branch("n_clus_2", &ev_n_clus_2, "n_clus_2/I");
    ev_tree->Branch("n_clus_3", &ev_n_clus_3, "n_clus_3/I");

    // TTree 2: official_e_truth (23 branches, exact #547 §2.C schema)
    TTree* truth_tree = new TTree("official_e_truth", "Stage 16 primary truth electrons");
    Int_t tr_event_row = 0;
    Int_t tr_source_entry = 0;
    Char_t tr_truth_idx = 0;
    Int_t tr_pdg = 0;
    Char_t tr_q_true = 0;
    Int_t tr_barcode = -1;
    Char_t tr_is_fiducial = 0;
    Char_t tr_in_dv = 0;
    Float_t tr_p_gen_GeV = -1.0f;
    Float_t tr_px_gen_GeV = 0.0f;
    Float_t tr_py_gen_GeV = 0.0f;
    Float_t tr_pz_gen_GeV = 0.0f;
    Float_t tr_theta_gen_rad = -1.0f;
    Float_t tr_phi_gen_rad = -1.0f;
    Float_t tr_prod_x_mm = kSentinelLarge;
    Float_t tr_prod_y_mm = kSentinelLarge;
    Float_t tr_prod_z_mm = kSentinelLarge;
    Float_t tr_st1_x_mm = std::numeric_limits<float>::quiet_NaN();
    Float_t tr_st1_y_mm = std::numeric_limits<float>::quiet_NaN();
    Float_t tr_st1_z_mm = std::numeric_limits<float>::quiet_NaN();
    Float_t tr_p_st1_GeV = -1.0f;
    Float_t tr_dr_partner_s1_mm = -1.0f;
    Float_t tr_dy_partner_s1_mm = -1.0f;

    truth_tree->Branch("event_row", &tr_event_row, "event_row/I");
    truth_tree->Branch("source_entry", &tr_source_entry, "source_entry/I");
    truth_tree->Branch("truth_idx", &tr_truth_idx, "truth_idx/B");
    truth_tree->Branch("pdg", &tr_pdg, "pdg/I");
    truth_tree->Branch("q_true", &tr_q_true, "q_true/B");
    truth_tree->Branch("barcode", &tr_barcode, "barcode/I");
    truth_tree->Branch("is_fiducial", &tr_is_fiducial, "is_fiducial/B");
    truth_tree->Branch("in_dv", &tr_in_dv, "in_dv/B");
    truth_tree->Branch("p_gen_GeV", &tr_p_gen_GeV, "p_gen_GeV/F");
    truth_tree->Branch("px_gen_GeV", &tr_px_gen_GeV, "px_gen_GeV/F");
    truth_tree->Branch("py_gen_GeV", &tr_py_gen_GeV, "py_gen_GeV/F");
    truth_tree->Branch("pz_gen_GeV", &tr_pz_gen_GeV, "pz_gen_GeV/F");
    truth_tree->Branch("theta_gen_rad", &tr_theta_gen_rad, "theta_gen_rad/F");
    truth_tree->Branch("phi_gen_rad", &tr_phi_gen_rad, "phi_gen_rad/F");
    truth_tree->Branch("prod_x_mm", &tr_prod_x_mm, "prod_x_mm/F");
    truth_tree->Branch("prod_y_mm", &tr_prod_y_mm, "prod_y_mm/F");
    truth_tree->Branch("prod_z_mm", &tr_prod_z_mm, "prod_z_mm/F");
    truth_tree->Branch("st1_x_mm", &tr_st1_x_mm, "st1_x_mm/F");
    truth_tree->Branch("st1_y_mm", &tr_st1_y_mm, "st1_y_mm/F");
    truth_tree->Branch("st1_z_mm", &tr_st1_z_mm, "st1_z_mm/F");
    truth_tree->Branch("p_st1_GeV", &tr_p_st1_GeV, "p_st1_GeV/F");
    truth_tree->Branch("dr_partner_s1_mm", &tr_dr_partner_s1_mm, "dr_partner_s1_mm/F");
    truth_tree->Branch("dy_partner_s1_mm", &tr_dy_partner_s1_mm, "dy_partner_s1_mm/F");

    // TTree 3: official_e_tracks (29 branches, exact #547 §2.C schema)
    TTree* trk_tree = new TTree("official_e_tracks", "Stage 16 official electron reco tracks");
    Int_t trk_event_row = 0;
    Int_t trk_source_entry = 0;
    Char_t trk_build_id = 0;
    Char_t trk_col_id = 0;
    Short_t trk_long_tracks = 0;
    Short_t trk_track_idx = 0;
    Char_t trk_q_reco = 0;
    Float_t trk_p0_GeV = 0.0f;
    Float_t trk_p1_GeV = 0.0f;
    Float_t trk_px0_GeV = 0.0f;
    Float_t trk_py0_GeV = 0.0f;
    Float_t trk_pz0_GeV = 0.0f;
    Float_t trk_chi2 = 0.0f;
    Short_t trk_ndof = 0;
    Short_t trk_n_meas = 0;
    Short_t trk_n_layers = 0;
    Short_t trk_in_st0 = 0;
    Short_t trk_in_st1 = 0;
    Short_t trk_in_st2 = 0;
    Short_t trk_in_st3 = 0;
    Float_t trk_r_max_mm = 0.0f;
    Float_t trk_x_vetonu_mm = kSentinelLarge;
    Float_t trk_y_vetonu_mm = kSentinelLarge;
    Char_t trk_is_forward = 0;
    Char_t trk_prop_err = 0;
    Int_t trk_truth_bc = -1;
    Int_t trk_truth_pdg = 0;
    Float_t trk_truth_hit_ratio = -1.0f;
    Char_t trk_matched_truth_idx = -1;

    trk_tree->Branch("event_row", &trk_event_row, "event_row/I");
    trk_tree->Branch("source_entry", &trk_source_entry, "source_entry/I");
    trk_tree->Branch("build_id", &trk_build_id, "build_id/B");
    trk_tree->Branch("col_id", &trk_col_id, "col_id/B");
    trk_tree->Branch("long_tracks", &trk_long_tracks, "long_tracks/S");
    trk_tree->Branch("track_idx", &trk_track_idx, "track_idx/S");
    trk_tree->Branch("q_reco", &trk_q_reco, "q_reco/B");
    trk_tree->Branch("p0_GeV", &trk_p0_GeV, "p0_GeV/F");
    trk_tree->Branch("p1_GeV", &trk_p1_GeV, "p1_GeV/F");
    trk_tree->Branch("px0_GeV", &trk_px0_GeV, "px0_GeV/F");
    trk_tree->Branch("py0_GeV", &trk_py0_GeV, "py0_GeV/F");
    trk_tree->Branch("pz0_GeV", &trk_pz0_GeV, "pz0_GeV/F");
    trk_tree->Branch("chi2", &trk_chi2, "chi2/F");
    trk_tree->Branch("ndof", &trk_ndof, "ndof/S");
    trk_tree->Branch("n_meas", &trk_n_meas, "n_meas/S");
    trk_tree->Branch("n_layers", &trk_n_layers, "n_layers/S");
    trk_tree->Branch("in_st0", &trk_in_st0, "in_st0/S");
    trk_tree->Branch("in_st1", &trk_in_st1, "in_st1/S");
    trk_tree->Branch("in_st2", &trk_in_st2, "in_st2/S");
    trk_tree->Branch("in_st3", &trk_in_st3, "in_st3/S");
    trk_tree->Branch("r_max_mm", &trk_r_max_mm, "r_max_mm/F");
    trk_tree->Branch("x_vetonu_mm", &trk_x_vetonu_mm, "x_vetonu_mm/F");
    trk_tree->Branch("y_vetonu_mm", &trk_y_vetonu_mm, "y_vetonu_mm/F");
    trk_tree->Branch("is_forward", &trk_is_forward, "is_forward/B");
    trk_tree->Branch("prop_err", &trk_prop_err, "prop_err/B");
    trk_tree->Branch("track_truth_bc", &trk_truth_bc, "track_truth_bc/I");
    trk_tree->Branch("track_truth_pdg", &trk_truth_pdg, "track_truth_pdg/I");
    trk_tree->Branch("truth_hit_ratio", &trk_truth_hit_ratio, "truth_hit_ratio/F");
    trk_tree->Branch("matched_truth_idx", &trk_matched_truth_idx, "matched_truth_idx/B");

    std::vector<StreamStats> stream_stats(n_streams);
    double max_align_dp_MeV = 0.0;
    int64_t n_primary_e_total = 0;
    int64_t n_primary_e_in_dv = 0;
    int64_t n_primary_e_isolated_05mm = 0;
    Int_t event_row = 0;

    for (int c = 0; c < opt.n_subchunks; ++c) {
        std::vector<PhysReader> readers(n_streams);
        for (size_t bi = 0; bi < n_builds; ++bi) {
            for (size_t ci = 0; ci < n_cols; ++ci) {
                const size_t s_idx = bi * n_cols + ci;
                const std::string fpath =
                    opt.work_dir + "/sub_c" + std::to_string(c) + "_" + opt.builds[bi].name +
                    "/phys_" + cols[ci].name + ".root";
                readers[s_idx].open(fpath, opt.mode);
            }
        }

        const Long64_t n_local = subchunk_entries[static_cast<size_t>(c)];
        for (Long64_t e = 0; e < n_local; ++e) {
            for (size_t s_idx = 0; s_idx < n_streams; ++s_idx) {
                readers[s_idx].getEntry(e);
            }

            const std::vector<PrimaryElectronTruth> primaries0 =
                extractPrimaryElectrons(readers[0]);

            // Hard event-by-event alignment check across all active streams
            for (size_t s_idx = 1; s_idx < n_streams; ++s_idx) {
                if (readers[s_idx].eventID != readers[0].eventID) {
                    throw std::runtime_error(
                        "eventID desync at subchunk=" + std::to_string(c) +
                        " local_entry=" + std::to_string(e) +
                        " global_row=" + std::to_string(event_row) +
                        " stream=" + std::to_string(s_idx) +
                        " (" + readers[s_idx].path + "): got " +
                        std::to_string(readers[s_idx].eventID) + ", expected " +
                        std::to_string(readers[0].eventID));
                }
                const std::vector<PrimaryElectronTruth> primariesk =
                    extractPrimaryElectrons(readers[s_idx]);
                if (primariesk.size() != primaries0.size()) {
                    throw std::runtime_error(
                        "Primary electron count desync at subchunk=" + std::to_string(c) +
                        " local_entry=" + std::to_string(e) +
                        " stream=" + std::to_string(s_idx) + ": got " +
                        std::to_string(primariesk.size()) + ", expected " +
                        std::to_string(primaries0.size()));
                }
                for (size_t p = 0; p < primaries0.size(); ++p) {
                    if (primariesk[p].pdg != primaries0[p].pdg) {
                        throw std::runtime_error(
                            "Primary electron PDG desync at subchunk=" + std::to_string(c) +
                            " local_entry=" + std::to_string(e) +
                            " stream=" + std::to_string(s_idx) +
                            " truth_idx=" + std::to_string(p));
                    }
                    if (!std::isfinite(primaries0[p].p_MeV) ||
                        !std::isfinite(primariesk[p].p_MeV)) {
                        throw std::runtime_error(
                            "Non-finite primary electron truth_P at subchunk=" +
                            std::to_string(c) + " local_entry=" + std::to_string(e) +
                            " stream=" + std::to_string(s_idx));
                    }
                    const double dp = std::fabs(primariesk[p].p_MeV - primaries0[p].p_MeV);
                    if (dp > max_align_dp_MeV) {
                        max_align_dp_MeV = dp;
                    }
                    if (dp >= kMaxAlignDpMeV) {
                        throw std::runtime_error(
                            "Primary electron truth_P desync (|dp|=" + std::to_string(dp) +
                            " MeV >= 1e-3 MeV) at subchunk=" + std::to_string(c) +
                            " local_entry=" + std::to_string(e) +
                            " stream=" + std::to_string(s_idx));
                    }
                }
            }

            // Populate official_e_events row
            ev_dataset_id = opt.dataset_id;
            ev_file_id = opt.file_id;
            ev_source_entry = opt.skip + event_row;
            ev_event_id = readers[0].eventID;
            ev_n_primary_e = clampChar(static_cast<long long>(primaries0.size()));

            if (primaries0.size() >= 2) {
                ev_pair_in_dv = (primaries0[0].in_dv && primaries0[1].in_dv)
                                    ? static_cast<Char_t>(1)
                                    : static_cast<Char_t>(0);
                if (std::isfinite(primaries0[0].prod_z_mm) &&
                    std::isfinite(primaries0[1].prod_z_mm)) {
                    ev_pair_prod_z_mm =
                        static_cast<Float_t>(0.5 * (primaries0[0].prod_z_mm + primaries0[1].prod_z_mm));
                } else {
                    ev_pair_prod_z_mm = static_cast<Float_t>(primaries0[0].prod_z_mm);
                }
                if (std::isfinite(primaries0[0].st1_x_mm) && std::isfinite(primaries0[0].st1_y_mm) &&
                    std::isfinite(primaries0[1].st1_x_mm) && std::isfinite(primaries0[1].st1_y_mm)) {
                    const double dx = primaries0[0].st1_x_mm - primaries0[1].st1_x_mm;
                    const double dy = primaries0[0].st1_y_mm - primaries0[1].st1_y_mm;
                    ev_pair_dx_s1_mm = static_cast<Float_t>(std::fabs(dx));
                    ev_pair_dy_s1_mm = static_cast<Float_t>(std::fabs(dy));
                    ev_pair_dr_s1_mm = static_cast<Float_t>(std::hypot(dx, dy));
                } else {
                    ev_pair_dx_s1_mm = -1.0f;
                    ev_pair_dy_s1_mm = -1.0f;
                    ev_pair_dr_s1_mm = -1.0f;
                }
            } else if (primaries0.size() == 1) {
                ev_pair_in_dv = primaries0[0].in_dv;
                ev_pair_prod_z_mm = static_cast<Float_t>(primaries0[0].prod_z_mm);
                ev_pair_dx_s1_mm = kSentinelLarge;
                ev_pair_dy_s1_mm = kSentinelLarge;
                ev_pair_dr_s1_mm = kSentinelLarge;
            } else {
                ev_pair_in_dv = 0;
                ev_pair_prod_z_mm = kSentinelLarge;
                ev_pair_dx_s1_mm = -1.0f;
                ev_pair_dy_s1_mm = -1.0f;
                ev_pair_dr_s1_mm = -1.0f;
            }

            ev_n_clus_0 = readers[0].has_nClusters[0] ? readers[0].nClusters[0] : 0;
            ev_n_clus_1 = readers[0].has_nClusters[1] ? readers[0].nClusters[1] : 0;
            ev_n_clus_2 = readers[0].has_nClusters[2] ? readers[0].nClusters[2] : 0;
            ev_n_clus_3 = readers[0].has_nClusters[3] ? readers[0].nClusters[3] : 0;
            ev_tree->Fill();

            // Populate official_e_truth rows (1 row per primary truth electron)
            for (size_t p = 0; p < primaries0.size(); ++p) {
                const PrimaryElectronTruth& pe = primaries0[p];
                tr_event_row = event_row;
                tr_source_entry = ev_source_entry;
                tr_truth_idx = clampChar(static_cast<long long>(p));
                tr_pdg = pe.pdg;
                tr_q_true = pe.q_true;
                tr_barcode = pe.barcode;
                tr_is_fiducial = pe.is_fiducial;
                tr_in_dv = pe.in_dv;
                tr_p_gen_GeV =
                    (pe.p_MeV >= 0.0) ? static_cast<Float_t>(pe.p_MeV * kMeVToGeV) : -1.0f;
                tr_px_gen_GeV = static_cast<Float_t>(pe.px_MeV * kMeVToGeV);
                tr_py_gen_GeV = static_cast<Float_t>(pe.py_MeV * kMeVToGeV);
                tr_pz_gen_GeV = static_cast<Float_t>(pe.pz_MeV * kMeVToGeV);
                tr_theta_gen_rad = pe.theta_rad;
                tr_phi_gen_rad = pe.phi_rad;
                tr_prod_x_mm = static_cast<Float_t>(pe.prod_x_mm);
                tr_prod_y_mm = static_cast<Float_t>(pe.prod_y_mm);
                tr_prod_z_mm = static_cast<Float_t>(pe.prod_z_mm);
                tr_st1_x_mm = static_cast<Float_t>(pe.st1_x_mm);
                tr_st1_y_mm = static_cast<Float_t>(pe.st1_y_mm);
                tr_st1_z_mm = static_cast<Float_t>(pe.st1_z_mm);
                tr_p_st1_GeV = pe.p_st1_GeV;
                tr_dr_partner_s1_mm = pe.dr_partner_s1_mm;
                tr_dy_partner_s1_mm = pe.dy_partner_s1_mm;
                truth_tree->Fill();

                n_primary_e_total += 1;
                if (pe.in_dv != 0) {
                    n_primary_e_in_dv += 1;
                    if (std::isfinite(pe.dr_partner_s1_mm) && pe.dr_partner_s1_mm > 0.5f) {
                        n_primary_e_isolated_05mm += 1;
                    }
                }
            }

            // Populate official_e_tracks rows across all active streams (NEVER drop long_tracks >= 2)
            for (size_t bi = 0; bi < n_builds; ++bi) {
                const int bid = opt.builds[bi].build_id;
                for (size_t ci = 0; ci < n_cols; ++ci) {
                    const int cid = cols[ci].col_id;
                    const size_t s_idx = bi * n_cols + ci;
                    const PhysReader& r = readers[s_idx];
                    StreamStats& st = stream_stats[s_idx];

                    const size_t n_tracks = r.Track_p0->size();
                    validateTrackVectorLengths(r, n_tracks, event_row);

                    if (n_tracks > 0) {
                        st.n_events_with_tracks += 1;
                        st.n_tracks_total += static_cast<int64_t>(n_tracks);
                    }

                    const std::vector<Short_t> n_meas_vec = resolveNMeasurements(r, n_tracks, st);
                    const Char_t default_fwd =
                        (cid == 1) ? static_cast<Char_t>(1) : static_cast<Char_t>(0);

                    for (size_t i = 0; i < n_tracks; ++i) {
                        trk_event_row = event_row;
                        trk_source_entry = ev_source_entry;
                        trk_build_id = static_cast<Char_t>(bid);
                        trk_col_id = static_cast<Char_t>(cid);
                        trk_long_tracks = clampShort(r.longTracks);
                        trk_track_idx = clampShort(static_cast<long long>(i));

                        const int q_raw = (*r.Track_charge)[i];
                        trk_q_reco = (q_raw > 0)
                                         ? static_cast<Char_t>(1)
                                         : ((q_raw < 0) ? static_cast<Char_t>(-1)
                                                        : static_cast<Char_t>(0));

                        trk_p0_GeV = static_cast<Float_t>((*r.Track_p0)[i] * kMeVToGeV);
                        trk_p1_GeV = static_cast<Float_t>((*r.Track_p1)[i] * kMeVToGeV);
                        trk_px0_GeV = static_cast<Float_t>((*r.Track_px0)[i] * kMeVToGeV);
                        trk_py0_GeV = static_cast<Float_t>((*r.Track_py0)[i] * kMeVToGeV);
                        trk_pz0_GeV = static_cast<Float_t>((*r.Track_pz0)[i] * kMeVToGeV);
                        trk_chi2 = static_cast<Float_t>((*r.Track_Chi2)[i]);
                        const double ndof_d = (*r.Track_nDoF)[i];
                        trk_ndof = std::isfinite(ndof_d) ? clampShort(std::llround(ndof_d))
                                                         : static_cast<Short_t>(0);
                        trk_n_meas = n_meas_vec[i];
                        trk_n_layers = clampShort(static_cast<long long>((*r.Track_nLayers)[i]));
                        trk_in_st0 = clampShort(static_cast<long long>((*r.Track_InStation[0])[i]));
                        trk_in_st1 = clampShort(static_cast<long long>((*r.Track_InStation[1])[i]));
                        trk_in_st2 = clampShort(static_cast<long long>((*r.Track_InStation[2])[i]));
                        trk_in_st3 = clampShort(static_cast<long long>((*r.Track_InStation[3])[i]));
                        trk_r_max_mm = static_cast<Float_t>((*r.Track_r_atMaxRadius)[i]);
                        trk_x_vetonu_mm = (r.Track_X_atVetoNu && i < r.Track_X_atVetoNu->size())
                                              ? static_cast<Float_t>((*r.Track_X_atVetoNu)[i])
                                              : kSentinelLarge;
                        trk_y_vetonu_mm = (r.Track_Y_atVetoNu && i < r.Track_Y_atVetoNu->size())
                                              ? static_cast<Float_t>((*r.Track_Y_atVetoNu)[i])
                                              : kSentinelLarge;
                        trk_is_forward =
                            (r.Track_isForward && i < r.Track_isForward->size())
                                ? ((*r.Track_isForward)[i] ? static_cast<Char_t>(1)
                                                           : static_cast<Char_t>(0))
                                : default_fwd;
                        trk_prop_err =
                            r.has_propError ? clampChar(r.propError) : static_cast<Char_t>(0);
                        trk_truth_bc =
                            (r.t_barcode && i < r.t_barcode->size()) ? (*r.t_barcode)[i] : -1;
                        trk_truth_pdg = (r.t_pdg && i < r.t_pdg->size()) ? (*r.t_pdg)[i] : 0;
                        trk_truth_hit_ratio =
                            (r.t_truthHitRatio && i < r.t_truthHitRatio->size())
                                ? static_cast<Float_t>((*r.t_truthHitRatio)[i])
                                : -1.0f;

                        int matched_idx = -1;
                        if (trk_truth_bc > 0) {
                            for (size_t p = 0; p < primaries0.size(); ++p) {
                                if (primaries0[p].barcode > 0 &&
                                    primaries0[p].barcode == trk_truth_bc) {
                                    matched_idx = static_cast<int>(p);
                                    break;
                                }
                            }
                        }
                        trk_matched_truth_idx =
                            (matched_idx >= 0) ? clampChar(matched_idx) : static_cast<Char_t>(-1);

                        trk_tree->Fill();

                        // Summary-level Good95 + primary electron match count (NO long_tracks==1 cut)
                        const bool chi2_ok =
                            trk_ndof > 0 && std::isfinite(trk_chi2) &&
                            (static_cast<double>(trk_chi2) / static_cast<double>(trk_ndof)) < 25.0;
                        const bool rmax_ok =
                            std::isfinite(trk_r_max_mm) && (trk_r_max_mm >= 0.0f) &&
                            (trk_r_max_mm < 95.0f);
                        const bool good95_ok =
                            chi2_ok && (trk_n_layers >= 7) && (trk_n_meas >= 12) && rmax_ok &&
                            (trk_in_st1 > 0) && (trk_in_st2 > 0) && (trk_in_st3 > 0);
                        const bool purity_ok =
                            (trk_truth_hit_ratio < 0.0f) || (trk_truth_hit_ratio >= kMinPurityF32);
                        if (good95_ok && matched_idx >= 0 && purity_ok) {
                            const Char_t q_true = primaries0[static_cast<size_t>(matched_idx)].q_true;
                            if (trk_q_reco != 0 && q_true != 0) {
                                ++st.n_good95_matched;
                                if (trk_q_reco != q_true) {
                                    ++st.n_good95_flip;
                                }
                            }
                        }
                    }
                }
            }

            event_row += 1;
        }
    }

    if (event_row != opt.n_events) {
        throw std::runtime_error(
            "Internal error: wrote " + std::to_string(event_row) +
            " events, expected " + std::to_string(opt.n_events));
    }

    out_file->cd();
    ev_tree->Write("", TObject::kOverwrite);
    truth_tree->Write("", TObject::kOverwrite);
    trk_tree->Write("", TObject::kOverwrite);
    const bool write_err = out_file->TestBit(TFile::kWriteError);
    out_file->Close();
    out_file.reset();
    if (write_err) {
        throw std::runtime_error("TFile write error while closing " + opt.out_root);
    }

    const uint64_t compact_bytes = std::filesystem::file_size(std::filesystem::path(opt.out_root));
    if (compact_bytes == 0) {
        throw std::runtime_error("Output compact ROOT file is empty: " + opt.out_root);
    }

    std::ostringstream js;
    js << std::setprecision(10);
    js << "{\n";
    js << "  \"schema_version\": 1,\n";
    js << "  \"status\": \"ok\",\n";
    js << "  \"mode\": \"official_e\",\n";
    js << "  \"dataset_id\": " << opt.dataset_id << ",\n";
    js << "  \"file_id\": " << opt.file_id << ",\n";
    js << "  \"skip\": " << opt.skip << ",\n";
    js << "  \"n_events\": " << opt.n_events << ",\n";
    js << "  \"n_subchunks\": " << opt.n_subchunks << ",\n";
    js << "  \"builds\": [";
    for (size_t bi = 0; bi < n_builds; ++bi) {
        if (bi > 0) js << ", ";
        js << "\"" << jsonEscape(opt.builds[bi].name) << "\"";
    }
    js << "],\n";
    js << "  \"n_primary_e_total\": " << n_primary_e_total << ",\n";
    js << "  \"n_primary_e_in_dv\": " << n_primary_e_in_dv << ",\n";
    js << "  \"n_primary_e_isolated_05mm\": " << n_primary_e_isolated_05mm << ",\n";
    js << "  \"max_event_alignment_dp_MeV\": " << max_align_dp_MeV << ",\n";
    js << "  \"all_streams_aligned\": true,\n";
    js << "  \"compact_root\": \"" << jsonEscape(opt.out_root) << "\",\n";
    js << "  \"compact_root_bytes\": " << compact_bytes << ",\n";
    js << "  \"subchunk_entries\": [";
    for (int c = 0; c < opt.n_subchunks; ++c) {
        if (c > 0) js << ", ";
        js << subchunk_entries[static_cast<size_t>(c)];
    }
    js << "],\n";
    js << "  \"streams\": {\n";
    for (size_t bi = 0; bi < n_builds; ++bi) {
        for (size_t ci = 0; ci < n_cols; ++ci) {
            const size_t s_idx = bi * n_cols + ci;
            const StreamStats& st = stream_stats[s_idx];
            const std::string key = opt.builds[bi].name + "_" + cols[ci].name;
            js << "    \"" << key << "\": {\n";
            js << "      \"build_id\": " << opt.builds[bi].build_id << ",\n";
            js << "      \"build_name\": \"" << opt.builds[bi].name << "\",\n";
            js << "      \"col_id\": " << cols[ci].col_id << ",\n";
            js << "      \"col_name\": \"" << cols[ci].name << "\",\n";
            js << "      \"n_events_with_tracks\": " << st.n_events_with_tracks << ",\n";
            js << "      \"n_tracks_total\": " << st.n_tracks_total << ",\n";
            js << "      \"n_good95_matched\": " << st.n_good95_matched << ",\n";
            js << "      \"n_good95_flip\": " << st.n_good95_flip << ",\n";
            js << "      \"n_nmeas_hitset_realigned\": " << st.n_nmeas_hitset_realigned << ",\n";
            js << "      \"n_nmeas_ndof_fallback\": " << st.n_nmeas_ndof_fallback << "\n";
            js << "    }" << ((s_idx + 1 < n_streams) ? "," : "") << "\n";
        }
    }
    js << "  }";
    if (!manifest_raw.empty()) {
        js << ",\n  \"subchunk_manifest\": " << manifest_raw << "\n";
    } else {
        js << "\n";
    }
    js << "}\n";

    writeAtomicJson(opt.out_json, js.str());
    std::cout << "[stage16_official_reduce] OK mode=official_e dataset=" << opt.dataset_id
              << " file=" << opt.file_id << " skip=" << opt.skip << " events=" << opt.n_events
              << " n_primary_e=" << n_primary_e_total << " in_dv=" << n_primary_e_in_dv
              << " iso05=" << n_primary_e_isolated_05mm
              << " max_align_dp_MeV=" << max_align_dp_MeV
              << " compact_bytes=" << compact_bytes << "\n";
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        const CliOptions opt = parseArgs(argc, argv);
        const std::string manifest_raw = readValidatedJsonObject(opt.subchunk_manifest);

        const std::filesystem::path out_root_path(opt.out_root);
        if (out_root_path.has_parent_path()) {
            std::filesystem::create_directories(out_root_path.parent_path());
        }
        const std::filesystem::path out_json_path(opt.out_json);
        if (out_json_path.has_parent_path()) {
            std::filesystem::create_directories(out_json_path.parent_path());
        }

        const std::vector<StreamSpec> streams = buildStreamList(opt);
        if (streams.empty()) {
            throw std::runtime_error("Internal error: empty stream list for mode " + opt.mode_str);
        }

        // Phase 1: Pre-verify all n_subchunks * streams.size() files exist and sum to n_events
        std::vector<Long64_t> subchunk_entries(static_cast<size_t>(opt.n_subchunks), 0);
        Long64_t total_entries = 0;

        for (int c = 0; c < opt.n_subchunks; ++c) {
            Long64_t expected_c = -1;
            for (const auto& sspec : streams) {
                const std::string fpath =
                    opt.work_dir + "/sub_c" + std::to_string(c) + "_" + sspec.build.name +
                    "/phys_" + sspec.col.name + ".root";
                std::unique_ptr<TFile> f(TFile::Open(fpath.c_str(), "READ"));
                if (!f || f->IsZombie()) {
                    throw std::runtime_error("Cannot open subchunk PHYS file: " + fpath);
                }
                TTree* t = dynamic_cast<TTree*>(f->Get("nt"));
                if (!t) {
                    throw std::runtime_error("Missing TTree 'nt' in " + fpath);
                }
                const Long64_t n = t->GetEntries();
                if (expected_c < 0) {
                    expected_c = n;
                } else if (n != expected_c) {
                    throw std::runtime_error(
                        "Entry count mismatch in subchunk " + std::to_string(c) + ": " +
                        fpath + " has " + std::to_string(n) + ", expected " +
                        std::to_string(expected_c));
                }
            }
            subchunk_entries[static_cast<size_t>(c)] = expected_c;
            total_entries += expected_c;
        }

        if (total_entries != static_cast<Long64_t>(opt.n_events)) {
            throw std::runtime_error(
                "Total entries across " + std::to_string(opt.n_subchunks) +
                " subchunks = " + std::to_string(total_entries) +
                ", expected --n-events = " + std::to_string(opt.n_events));
        }

        if (opt.mode == ReduceMode::Mc24MuRefresh || opt.mode == ReduceMode::Mc24MuMerge) {
            return runMc24Mu(opt, streams, subchunk_entries, manifest_raw);
        }
        return runOfficialE(opt, kColsOfficialE, subchunk_entries, manifest_raw);
    } catch (const std::exception& ex) {
        std::cerr << "[stage16_official_reduce] ERROR: " << ex.what() << "\n";
        return 1;
    }
}
