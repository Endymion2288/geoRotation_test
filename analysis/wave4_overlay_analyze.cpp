// Fast C++17 OpenMP 16-Arm (+ Jul8 official baseline) Tier-2 36-Shard Overlay Analyzer
// for Stage 10 MR Refactor Wave 4 Validation (Blueprint §5.3–5.4, Gate P1).
//
// Reads all 16 core arms (U0_baseline..U7_all_mr2, R0_rot_only..R7_all_stage09) plus the
// official unrotated Jul8 baseline across the 36 Tier-2 shards (18 pairs x {008749, 10004X},
// 908,731 events), asserts 0 event-count and 0 og_Track physical fingerprint mismatches,
// and computes:
//   - Global & per-dataset (008749 Data, 10004X MC, Combined) 2-track C2R, lt>=2, lt==2,
//     matched 2-track, lt0 (zero-track), and lt1 (ckf_lost) efficiencies + Wilson 95% CIs
//   - All 7 phase-space regions (Global, Crater |dY0| in [13,21] mm, Small |dY0|<8 mm,
//     Large |dY0|>=25 mm, Close dR1<5 mm, Mid dR1 in [5,20) mm, Wide dR1>=20 mm)
//   - Fine |dY0| (0..50 mm, 25 bins) and dR1 (0..50 mm, 25 bins) efficiency profiles
//   - Exact same-event paired McNemar differences for key arm pairs (R0-U0, U7-U0, R7-U0,
//     R7-U7, U1..U6-U0, R1..R6-R0, U0-Jul8)

#include <TFile.h>
#include <TROOT.h>
#include <TTree.h>
#include <TTreeReader.h>
#include <TTreeReaderValue.h>

#include <omp.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr int N_ARMS = 17;  // 0..15 core16 + 16=Jul8_baseline
const std::array<std::string, N_ARMS> ARM_NAMES = {
    "U0_baseline", "U1_smoothing", "U2_fixnan", "U3_localtan",
    "U4_seedb",    "U5_covloc",    "U6_angcov", "U7_all_mr2",
    "R0_rot_only", "R1_smoothing", "R2_fixnan", "R3_localtan",
    "R4_seedb",    "R5_covloc",    "R6_angcov", "R7_all_stage09",
    "Jul8_official_baseline",
};

constexpr int N_REGIONS = 7;
const std::array<const char*, N_REGIONS> REGION_NAMES = {
    "global",
    "crater_dY0_13_21mm",
    "small_dY0_lt8mm",
    "large_dY0_ge25mm",
    "close_dR1_lt5mm",
    "mid_dR1_5_20mm",
    "wide_dR1_ge20mm",
};

constexpr int N_SPLITS = 3;  // 0=008749 (Data), 1=10004X (MC), 2=Combined
const std::array<const char*, N_SPLITS> SPLIT_NAMES = {"008749", "10004X", "combined"};

constexpr int N_PROF_BINS = 25;  // 0..50 mm in 2 mm bins
constexpr double PROF_XMAX = 50.0;

// Key paired comparisons: {ref_idx, test_idx, label}
struct PairDef {
    int ref_idx;
    int test_idx;
    const char* name;
};
const std::vector<PairDef> PAIR_DEFS = {
    {16, 0, "Jul8_vs_U0_baseline"},
    {0, 1, "U0_vs_U1_smoothing"},
    {0, 2, "U0_vs_U2_fixnan"},
    {0, 3, "U0_vs_U3_localtan"},
    {0, 4, "U0_vs_U4_seedb"},
    {0, 5, "U0_vs_U5_covloc"},
    {0, 6, "U0_vs_U6_angcov"},
    {0, 7, "U0_vs_U7_all_mr2"},
    {0, 8, "U0_vs_R0_rot_only"},
    {0, 15, "U0_vs_R7_all_stage09"},
    {7, 15, "U7_vs_R7_all_stage09"},
    {8, 9, "R0_vs_R1_smoothing"},
    {8, 10, "R0_vs_R2_fixnan"},
    {8, 11, "R0_vs_R3_localtan"},
    {8, 12, "R0_vs_R4_seedb"},
    {8, 13, "R0_vs_R5_covloc"},
    {8, 14, "R0_vs_R6_angcov"},
    {8, 15, "R0_vs_R7_all_stage09"},
};

const std::vector<std::pair<int, int>> TIER2_PAIRS = {
    {0, 0}, {1, 1}, {2, 2}, {3, 3}, {4, 4}, {5, 5}, {6, 6}, {7, 7}, {8, 8},
    {0, 3}, {1, 2}, {5, 6}, {7, 8}, {0, 8}, {1, 7}, {2, 8}, {3, 7}, {4, 7},
};

struct RegCounts {
    long long den = 0;
    long long pass_c2r = 0;
    long long pass_lt2 = 0;
    long long pass_ge2 = 0;
    long long pass_matched = 0;
    long long lt0 = 0;
    long long lt1 = 0;
    long long lt_ge3 = 0;
    long long lt2_fail_c2r = 0;

    void merge(const RegCounts& o) {
        den += o.den;
        pass_c2r += o.pass_c2r;
        pass_lt2 += o.pass_lt2;
        pass_ge2 += o.pass_ge2;
        pass_matched += o.pass_matched;
        lt0 += o.lt0;
        lt1 += o.lt1;
        lt_ge3 += o.lt_ge3;
        lt2_fail_c2r += o.lt2_fail_c2r;
    }
};

struct ProfBins {
    std::array<long long, N_PROF_BINS> den{};
    std::array<long long, N_PROF_BINS> pass_c2r{};
    std::array<long long, N_PROF_BINS> pass_ge2{};
    long long overflow_den = 0;
    long long overflow_c2r = 0;

    void fill(double x, bool c2r, bool ge2) {
        if (!std::isfinite(x) || x < 0.0) return;
        if (x >= PROF_XMAX) {
            overflow_den++;
            if (c2r) overflow_c2r++;
            return;
        }
        int b = std::clamp(static_cast<int>(x / PROF_XMAX * N_PROF_BINS), 0, N_PROF_BINS - 1);
        den[b]++;
        if (c2r) pass_c2r[b]++;
        if (ge2) pass_ge2[b]++;
    }

    void merge(const ProfBins& o) {
        for (int i = 0; i < N_PROF_BINS; ++i) {
            den[i] += o.den[i];
            pass_c2r[i] += o.pass_c2r[i];
            pass_ge2[i] += o.pass_ge2[i];
        }
        overflow_den += o.overflow_den;
        overflow_c2r += o.overflow_c2r;
    }
};

struct PairCell {
    long long bp = 0, g = 0, l = 0, bf = 0;
    void add(bool a, bool b) {
        if (a && b) bp++;
        else if (!a && b) g++;
        else if (a && !b) l++;
        else bf++;
    }
    void merge(const PairCell& o) { bp += o.bp; g += o.g; l += o.l; bf += o.bf; }
};

struct ArmStats {
    std::array<RegCounts, N_REGIONS> reg{};
    ProfBins prof_dy0;
    ProfBins prof_dr1;
    void merge(const ArmStats& o) {
        for (int r = 0; r < N_REGIONS; ++r) reg[r].merge(o.reg[r]);
        prof_dy0.merge(o.prof_dy0);
        prof_dr1.merge(o.prof_dr1);
    }
};

struct PairStats {
    std::array<PairCell, N_REGIONS> c2r{};
    std::array<PairCell, N_REGIONS> ge2{};
    void merge(const PairStats& o) {
        for (int r = 0; r < N_REGIONS; ++r) {
            c2r[r].merge(o.c2r[r]);
            ge2[r].merge(o.ge2[r]);
        }
    }
};

struct Accum {
    long long total_events_raw = 0;
    long long total_events_den = 0;
    long long fingerprint_mismatches = 0;
    int shards_processed = 0;
    std::array<std::array<ArmStats, N_SPLITS>, N_ARMS> arms{};
    std::vector<std::array<PairStats, N_SPLITS>> pairs;

    Accum() : pairs(PAIR_DEFS.size()) {}

    void merge(const Accum& o) {
        total_events_raw += o.total_events_raw;
        total_events_den += o.total_events_den;
        fingerprint_mismatches += o.fingerprint_mismatches;
        shards_processed += o.shards_processed;
        for (int a = 0; a < N_ARMS; ++a)
            for (int s = 0; s < N_SPLITS; ++s)
                arms[a][s].merge(o.arms[a][s]);
        for (size_t p = 0; p < PAIR_DEFS.size(); ++p)
            for (int s = 0; s < N_SPLITS; ++s)
                pairs[p][s].merge(o.pairs[p][s]);
    }
};

struct ArmReader {
    std::unique_ptr<TFile> file;
    std::unique_ptr<TTreeReader> reader;
    std::unique_ptr<TTreeReaderValue<Int_t>> lt, og_lt;
    std::unique_ptr<TTreeReaderValue<std::vector<double>>> c2, nd, x0, y0, x1, y1;
    std::unique_ptr<TTreeReaderValue<std::vector<double>>> ox0, oy0, ox1, oy1, opz0;
    Long64_t entries = 0;

    void open(const std::string& path) {
        file.reset(TFile::Open(path.c_str(), "READ"));
        if (!file || file->IsZombie()) throw std::runtime_error("Cannot open " + path);
        TTree* t = dynamic_cast<TTree*>(file->Get("nt"));
        if (!t) throw std::runtime_error("Missing TTree 'nt' in " + path);
        entries = t->GetEntries();
        reader = std::make_unique<TTreeReader>(t);
        lt = std::make_unique<TTreeReaderValue<Int_t>>(*reader, "longTracks");
        og_lt = std::make_unique<TTreeReaderValue<Int_t>>(*reader, "og_longTracks");
        c2 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "Track_Chi2");
        nd = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "Track_nDoF");
        x0 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "Track_x0");
        y0 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "Track_y0");
        x1 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "Track_x1");
        y1 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "Track_y1");
        ox0 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_x0");
        oy0 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_y0");
        ox1 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_x1");
        oy1 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_y1");
        opz0 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_pz0");
    }
};

struct EvEval {
    int lt = 0;
    bool c2r = false;
    bool lt2 = false;
    bool ge2 = false;
    bool matched = false;
    bool lt2_fail = false;
};

inline EvEval evalArm(
    int lt,
    const std::vector<double>& c2, const std::vector<double>& nd,
    const std::vector<double>& x0, const std::vector<double>& y0,
    const std::vector<double>& x1, const std::vector<double>& y1,
    const std::vector<double>& ox0, const std::vector<double>& oy0,
    const std::vector<double>& ox1, const std::vector<double>& oy1) {
    EvEval ev;
    ev.lt = lt;
    int ntr = static_cast<int>(std::min({c2.size(), nd.size(), x0.size(), y0.size(), x1.size(), y1.size()}));
    auto okC2R = [&](int j) {
        return (j >= 0 && j < ntr && nd[j] > 0.0 && (c2[j] / nd[j]) <= 25.0 &&
                std::hypot(x0[j], y0[j]) < 95.0 && std::hypot(x1[j], y1[j]) < 95.0);
    };
    ev.lt2 = (lt == 2);
    ev.ge2 = (lt >= 2);
    if (lt == 2 && ntr == 2 && okC2R(0) && okC2R(1)) {
        ev.c2r = true;
    } else if (lt == 2) {
        ev.lt2_fail = true;
    }
    if (lt >= 2 && ntr >= 2 && ox0.size() >= 2 && oy0.size() >= 2 && ox1.size() >= 2 && oy1.size() >= 2) {
        double best = 1e30;
        int ba = -1, bb = -1;
        for (int a = 0; a < ntr; ++a) {
            if (!okC2R(a)) continue;
            double da0 = std::hypot(x0[a] - ox0[0], y0[a] - oy0[0]);
            double da1 = std::hypot(x1[a] - ox1[0], y1[a] - oy1[0]);
            if (da0 >= 5.0 || da1 >= 5.0) continue;
            for (int b = 0; b < ntr; ++b) {
                if (b == a || !okC2R(b)) continue;
                double db0 = std::hypot(x0[b] - ox0[1], y0[b] - oy0[1]);
                double db1 = std::hypot(x1[b] - ox1[1], y1[b] - oy1[1]);
                if (db0 >= 5.0 || db1 >= 5.0) continue;
                double s = da0 + da1 + db0 + db1;
                if (s < best) { best = s; ba = a; bb = b; }
            }
        }
        ev.matched = (ba >= 0 && bb >= 0);
    }
    return ev;
}

inline std::string fmtD(double x) {
    if (!std::isfinite(x)) return "null";
    std::ostringstream oss;
    oss << std::setprecision(10) << x;
    return oss.str();
}

inline void writeWilsonJson(std::ostream& os, long long k, long long n) {
    if (n <= 0) {
        os << "{\"k\":0,\"n\":0,\"rate\":null,\"lo\":null,\"hi\":null}";
        return;
    }
    constexpr double z = 1.959963984540054;
    double p = static_cast<double>(k) / static_cast<double>(n);
    double z2 = z * z;
    double denom = 1.0 + z2 / n;
    double center = (p + z2 / (2.0 * n)) / denom;
    double half = (z / denom) * std::sqrt(p * (1.0 - p) / n + z2 / (4.0 * n * n));
    double lo = (k == 0) ? 0.0 : std::max(0.0, center - half);
    double hi = (k == n) ? 1.0 : std::min(1.0, center + half);
    os << "{\"k\":" << k << ",\"n\":" << n << ",\"rate\":" << fmtD(p)
       << ",\"lo\":" << fmtD(lo) << ",\"hi\":" << fmtD(hi) << "}";
}

inline void writePairCellJson(std::ostream& os, const PairCell& c) {
    long long n = c.bp + c.g + c.l + c.bf;
    double delta = std::numeric_limits<double>::quiet_NaN();
    double se = std::numeric_limits<double>::quiet_NaN();
    if (n > 0) {
        double dn = static_cast<double>(n);
        double diff = static_cast<double>(c.g - c.l);
        delta = diff / dn;
        se = std::sqrt(std::max(0.0, static_cast<double>(c.g + c.l) - (diff * diff) / dn)) / dn;
    }
    os << "{\"n\":" << n << ",\"bp\":" << c.bp << ",\"gained\":" << c.g
       << ",\"lost\":" << c.l << ",\"bf\":" << c.bf
       << ",\"delta\":" << fmtD(delta) << ",\"se\":" << fmtD(se) << "}";
}

}  // namespace

int main(int argc, char** argv) {
    std::string overlay_root;
    std::string jul8_root = "/eos/experiment/faser/data0/overlay";
    std::string out_json;
    int threads = 8;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--overlay-root" && i + 1 < argc) overlay_root = argv[++i];
        else if (arg == "--jul8-root" && i + 1 < argc) jul8_root = argv[++i];
        else if (arg == "--output-json" && i + 1 < argc) out_json = argv[++i];
        else if (arg == "--threads" && i + 1 < argc) threads = std::stoi(argv[++i]);
        else {
            std::cerr << "Unknown argument: " << arg << "\n";
            return 2;
        }
    }
    if (overlay_root.empty() || out_json.empty()) {
        std::cerr << "Usage: wave4_overlay_analyze --overlay-root <shards/overlay> --output-json <out.json> [--threads N]\n";
        return 2;
    }

    ROOT::EnableThreadSafety();
    omp_set_num_threads(std::max(1, threads));

    struct ShardSpec {
        int split_idx;  // 0=008749, 1=10004X
        std::string ds;
        int pb, nb;
    };
    std::vector<ShardSpec> shards;
    for (int s = 0; s < 2; ++s) {
        std::string ds = (s == 0) ? "008749" : "10004X";
        for (const auto& pr : TIER2_PAIRS) {
            shards.push_back({s, ds, pr.first, pr.second});
        }
    }

    std::vector<Accum> t_acc(static_cast<size_t>(std::max(1, threads)));
    std::string first_err;

    #pragma omp parallel for schedule(dynamic, 1)
    for (size_t idx = 0; idx < shards.size(); ++idx) {
        int tid = omp_get_thread_num();
        try {
            const auto& sh = shards[idx];
            std::array<ArmReader, N_ARMS> readers;
            for (int a = 0; a < 16; ++a) {
                std::ostringstream p;
                p << overlay_root << "/" << ARM_NAMES[a] << "/" << sh.ds
                  << "/PosBin" << sh.pb << "_NegBin" << sh.nb
                  << "/overlay_" << ARM_NAMES[a] << "_" << sh.ds
                  << "_PosBin" << sh.pb << "_NegBin" << sh.nb << "_nt.root";
                readers[a].open(p.str());
            }
            {
                std::ostringstream p;
                p << jul8_root << "/" << sh.ds << "/OverlaidNTPs/myOverlay_PosBin"
                  << sh.pb << "_NegBin" << sh.nb << "-RDO.pool-ntuple.root";
                readers[16].open(p.str());
            }

            const Long64_t nEnt = readers[0].entries;
            for (int a = 1; a < N_ARMS; ++a) {
                if (readers[a].entries != nEnt) {
                    throw std::runtime_error("Entry mismatch on " + sh.ds + " PosBin" + std::to_string(sh.pb) +
                                             "_NegBin" + std::to_string(sh.nb) + " arm=" + ARM_NAMES[a] +
                                             " (" + std::to_string(readers[a].entries) + " vs " + std::to_string(nEnt) + ")");
                }
            }

            Accum& acc = t_acc[static_cast<size_t>(tid)];
            acc.shards_processed++;
            acc.total_events_raw += nEnt;

            std::array<EvEval, N_ARMS> evals{};
            for (Long64_t e = 0; e < nEnt; ++e) {
                for (int a = 0; a < N_ARMS; ++a) {
                    if (!readers[a].reader->Next()) {
                        throw std::runtime_error("Premature EOF in arm " + ARM_NAMES[a]);
                    }
                }
                const int og_lt = **readers[0].og_lt;
                const auto& ox0 = **readers[0].ox0;
                const auto& oy0 = **readers[0].oy0;
                const auto& ox1 = **readers[0].ox1;
                const auto& oy1 = **readers[0].oy1;
                const auto& opz0 = **readers[0].opz0;

                // Fingerprint check across all 17 arms
                bool fp_ok = true;
                for (int a = 1; a < N_ARMS; ++a) {
                    if (**readers[a].og_lt != og_lt) { fp_ok = false; break; }
                    if (og_lt == 2 && ox0.size() >= 2 && (*readers[a].ox0)->size() >= 2) {
                        if (std::abs((**readers[a].ox0)[0] - ox0[0]) > 1e-4 ||
                            std::abs((**readers[a].oy0)[0] - oy0[0]) > 1e-4 ||
                            std::abs((**readers[a].opz0)[0] - opz0[0]) > 1e-2) {
                            fp_ok = false;
                            break;
                        }
                    }
                }
                if (!fp_ok) acc.fingerprint_mismatches++;

                // Canonical denominator: og_longTracks == 2 && valid truth pair
                if (og_lt != 2 || ox0.size() < 2 || oy0.size() < 2 || ox1.size() < 2 || oy1.size() < 2) {
                    continue;
                }
                if (!std::isfinite(ox0[0]) || !std::isfinite(ox0[1]) ||
                    !std::isfinite(oy0[0]) || !std::isfinite(oy0[1])) {
                    continue;
                }
                acc.total_events_den++;

                const double dy0 = std::abs(oy0[0] - oy0[1]);
                const double dr1 = std::hypot(ox1[0] - ox1[1], oy1[0] - oy1[1]);
                std::array<bool, N_REGIONS> in_reg = {
                    true,
                    (dy0 >= 13.0 && dy0 <= 21.0),
                    (dy0 < 8.0),
                    (dy0 >= 25.0),
                    (dr1 < 5.0),
                    (dr1 >= 5.0 && dr1 < 20.0),
                    (dr1 >= 20.0),
                };

                for (int a = 0; a < N_ARMS; ++a) {
                    evals[a] = evalArm(**readers[a].lt,
                                       **readers[a].c2, **readers[a].nd,
                                       **readers[a].x0, **readers[a].y0,
                                       **readers[a].x1, **readers[a].y1,
                                       ox0, oy0, ox1, oy1);
                    for (int sp : {sh.split_idx, 2}) {
                        auto& st = acc.arms[a][sp];
                        st.prof_dy0.fill(dy0, evals[a].c2r, evals[a].ge2);
                        st.prof_dr1.fill(dr1, evals[a].c2r, evals[a].ge2);
                        for (int r = 0; r < N_REGIONS; ++r) {
                            if (!in_reg[r]) continue;
                            auto& rc = st.reg[r];
                            rc.den++;
                            if (evals[a].c2r) rc.pass_c2r++;
                            if (evals[a].lt2) rc.pass_lt2++;
                            if (evals[a].ge2) rc.pass_ge2++;
                            if (evals[a].matched) rc.pass_matched++;
                            if (evals[a].lt <= 0) rc.lt0++;
                            else if (evals[a].lt == 1) rc.lt1++;
                            else if (evals[a].lt >= 3) rc.lt_ge3++;
                            else if (evals[a].lt2_fail) rc.lt2_fail_c2r++;
                        }
                    }
                }

                for (size_t p = 0; p < PAIR_DEFS.size(); ++p) {
                    const auto& ea = evals[PAIR_DEFS[p].ref_idx];
                    const auto& eb = evals[PAIR_DEFS[p].test_idx];
                    for (int sp : {sh.split_idx, 2}) {
                        auto& ps = acc.pairs[p][sp];
                        for (int r = 0; r < N_REGIONS; ++r) {
                            if (!in_reg[r]) continue;
                            ps.c2r[r].add(ea.c2r, eb.c2r);
                            ps.ge2[r].add(ea.ge2, eb.ge2);
                        }
                    }
                }
            }
        } catch (const std::exception& ex) {
            #pragma omp critical
            {
                if (first_err.empty()) first_err = ex.what();
            }
        }
    }

    if (!first_err.empty()) {
        std::cerr << "ERROR: " << first_err << "\n";
        return 1;
    }

    Accum tot;
    for (const auto& a : t_acc) tot.merge(a);
    if (tot.fingerprint_mismatches > 0) {
        std::cerr << "ERROR: fingerprint mismatches = " << tot.fingerprint_mismatches << "\n";
        return 1;
    }

    fs::create_directories(fs::path(out_json).parent_path());
    std::ofstream ofs(out_json);
    ofs << "{\n"
        << "  \"schema_version\": 1,\n"
        << "  \"subset\": \"tier2_36\",\n"
        << "  \"shards_processed\": " << tot.shards_processed << ",\n"
        << "  \"total_events_raw\": " << tot.total_events_raw << ",\n"
        << "  \"total_events_denominator\": " << tot.total_events_den << ",\n"
        << "  \"fingerprint_mismatches\": " << tot.fingerprint_mismatches << ",\n"
        << "  \"profile_binning\": {\"nbins\": " << N_PROF_BINS << ", \"xmin\": 0.0, \"xmax\": " << PROF_XMAX << "},\n"
        << "  \"arms\": {\n";

    for (int a = 0; a < N_ARMS; ++a) {
        ofs << "    \"" << ARM_NAMES[a] << "\": {\n";
        for (int s = 0; s < N_SPLITS; ++s) {
            const auto& st = tot.arms[a][s];
            ofs << "      \"" << SPLIT_NAMES[s] << "\": {\n"
                << "        \"regions\": {\n";
            for (int r = 0; r < N_REGIONS; ++r) {
                const auto& rc = st.reg[r];
                ofs << "          \"" << REGION_NAMES[r] << "\": {"
                    << "\"den\":" << rc.den
                    << ",\"c2r\":"; writeWilsonJson(ofs, rc.pass_c2r, rc.den);
                ofs << ",\"ge2\":"; writeWilsonJson(ofs, rc.pass_ge2, rc.den);
                ofs << ",\"lt2\":"; writeWilsonJson(ofs, rc.pass_lt2, rc.den);
                ofs << ",\"matched\":"; writeWilsonJson(ofs, rc.pass_matched, rc.den);
                ofs << ",\"lt0\":"; writeWilsonJson(ofs, rc.lt0, rc.den);
                ofs << ",\"lt1\":"; writeWilsonJson(ofs, rc.lt1, rc.den);
                ofs << ",\"lt_ge3\":"; writeWilsonJson(ofs, rc.lt_ge3, rc.den);
                ofs << ",\"lt2_fail_c2r\":" << rc.lt2_fail_c2r
                    << "}" << (r + 1 < N_REGIONS ? ",\n" : "\n");
            }
            auto writeProf = [&](const char* name, const ProfBins& pb) {
                ofs << "        \"" << name << "\": {\"den\":[";
                for (int i = 0; i < N_PROF_BINS; ++i) ofs << (i ? "," : "") << pb.den[i];
                ofs << "],\"pass_c2r\":[";
                for (int i = 0; i < N_PROF_BINS; ++i) ofs << (i ? "," : "") << pb.pass_c2r[i];
                ofs << "],\"pass_ge2\":[";
                for (int i = 0; i < N_PROF_BINS; ++i) ofs << (i ? "," : "") << pb.pass_ge2[i];
                ofs << "],\"overflow_den\":" << pb.overflow_den
                    << ",\"overflow_c2r\":" << pb.overflow_c2r << "}";
            };
            ofs << "        },\n";
            writeProf("profile_dy0", st.prof_dy0);
            ofs << ",\n";
            writeProf("profile_dr1", st.prof_dr1);
            ofs << "\n      }" << (s + 1 < N_SPLITS ? ",\n" : "\n");
        }
        ofs << "    }" << (a + 1 < N_ARMS ? ",\n" : "\n");
    }

    ofs << "  },\n  \"paired\": {\n";
    for (size_t p = 0; p < PAIR_DEFS.size(); ++p) {
        ofs << "    \"" << PAIR_DEFS[p].name << "\": {\n";
        for (int s = 0; s < N_SPLITS; ++s) {
            ofs << "      \"" << SPLIT_NAMES[s] << "\": {\n";
            for (int r = 0; r < N_REGIONS; ++r) {
                ofs << "        \"" << REGION_NAMES[r] << "\": {\"c2r\":";
                writePairCellJson(ofs, tot.pairs[p][s].c2r[r]);
                ofs << ",\"ge2\":";
                writePairCellJson(ofs, tot.pairs[p][s].ge2[r]);
                ofs << "}" << (r + 1 < N_REGIONS ? ",\n" : "\n");
            }
            ofs << "      }" << (s + 1 < N_SPLITS ? ",\n" : "\n");
        }
        ofs << "    }" << (p + 1 < PAIR_DEFS.size() ? ",\n" : "\n");
    }
    ofs << "  }\n}\n";

    std::cout << "wave4_overlay_analyze OK: shards=" << tot.shards_processed
              << " raw_events=" << tot.total_events_raw
              << " den_events=" << tot.total_events_den
              << " fp_mismatches=" << tot.fingerprint_mismatches << "\n";
    return 0;
}
