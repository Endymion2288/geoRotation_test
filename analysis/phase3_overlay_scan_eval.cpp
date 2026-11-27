// Stage 09 Phase 3: 16-Thread OpenMP C++17 Paired 8-Arm Diagonal Overlay Evaluator
//
// Evaluates all 8 arms simultaneously on the exact 18 diagonal overlay shards
// (9 x 008749 Data + 9 x 10004X MC = 470,667 events), enforcing strict event-by-event
// og_Track identity across ALL 8 arms:
//   0: baseline_jul8  (Unrotated EOS OverlaidNTPs)
//   1: pt0_ref        (Stage 08 run_20261125_v1, covPhi=0.1089)
//   2: pt1_core3      (Phase 3 overlay, sigma_phi=3.0e-5, sigma_theta=2.9e-4)
//   3: pt2_conv5      (Phase 3 overlay, sigma_phi=5.0e-5, sigma_theta=2.9e-4)
//   4: pt3_aniso10    (Phase 3 overlay, sigma_phi=1.0e-4, sigma_theta=2.9e-4)
//   5: pt4_aniso15    (Phase 3 overlay, sigma_phi=1.5e-4, sigma_theta=2.9e-4)
//   6: pt5_sym29      (Stage 08 run_20261125_v1_t2a_covphi, sigma_phi=2.9e-4)
//   7: pt6_th45       (Phase 3 overlay, sigma_phi=1.5e-4, sigma_theta=4.5e-4)

#include <Math/QuantFuncMathCore.h>
#include <TFile.h>
#include <TROOT.h>
#include <TTree.h>
#include <TTreeReader.h>
#include <TTreeReaderValue.h>

#include <omp.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <memory>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr double kCl1Sigma = 0.6826894921370859;
constexpr double kAlpha1Sigma = 1.0 - kCl1Sigma;

constexpr int kNRegimes = 6;
const std::array<std::string, kNRegimes> kRegimeNames = {
    "global", "crater", "small_dY0", "small_dR1", "plateau", "large_dX0"
};

constexpr int kNMetrics = 4;  // 0=c2r, 1=lt2, 2=ge2, 3=matched
constexpr int kNCurves = 2;   // 0=abs_dY0_zoom, 1=dR1_zoom
constexpr int kCurveBins = 40;
constexpr double kCurveXMin = 0.0;
constexpr double kCurveXMax = 20.0;
const std::array<std::string, kNCurves> kCurveNames = {"abs_dY0_zoom", "dR1_zoom"};

inline void clopperPearson1Sigma(long long k, long long n, double& eff, double& lo, double& hi) {
    if (n <= 0) {
        eff = std::numeric_limits<double>::quiet_NaN();
        lo = 0.0;
        hi = 0.0;
        return;
    }
    eff = static_cast<double>(k) / static_cast<double>(n);
    double l = (k == 0) ? 0.0
                        : ROOT::Math::beta_quantile(0.5 * kAlpha1Sigma, static_cast<double>(k),
                                                    static_cast<double>(n - k + 1));
    double h = (k == n) ? 1.0
                        : ROOT::Math::beta_quantile(1.0 - 0.5 * kAlpha1Sigma, static_cast<double>(k + 1),
                                                    static_cast<double>(n - k));
    lo = std::max(0.0, eff - l);
    hi = std::max(0.0, h - eff);
}

inline void mcnemarDelta(long long bp, long long g, long long l, long long bf, double& d, double& e) {
    long long n = bp + g + l + bf;
    if (n <= 0) {
        d = std::numeric_limits<double>::quiet_NaN();
        e = std::numeric_limits<double>::quiet_NaN();
        return;
    }
    double dn = static_cast<double>(n);
    double diff = static_cast<double>(g - l);
    d = diff / dn;
    e = std::sqrt(std::max(0.0, static_cast<double>(g + l) - (diff * diff) / dn)) / dn;
}

inline std::string fmtD(double v) {
    if (!std::isfinite(v)) return "null";
    std::ostringstream oss;
    oss << std::setprecision(10) << v;
    return oss.str();
}

inline int stationOfZ(double z) {
    if (z < 600.0) return 0;
    if (z < 1800.0) return 1;
    if (z < 3000.0) return 2;
    return -1;
}

inline void hermitePredict(double z, double z0, double x0, double y0, double tx0, double ty0,
                           double z1, double x1, double y1, double tx1, double ty1,
                           double& xp, double& yp) {
    double dz = z1 - z0;
    if (std::abs(dz) < 1e-6) {
        xp = x0;
        yp = y0;
        return;
    }
    double t = (z - z0) / dz;
    double t2 = t * t, t3 = t2 * t;
    double h00 = 2 * t3 - 3 * t2 + 1;
    double h10 = t3 - 2 * t2 + t;
    double h01 = -2 * t3 + 3 * t2;
    double h11 = t3 - t2;
    xp = h00 * x0 + h10 * dz * tx0 + h01 * x1 + h11 * dz * tx1;
    yp = h00 * y0 + h10 * dz * ty0 + h01 * y1 + h11 * dz * ty1;
}

struct PairedCell {
    long long bp = 0, g = 0, l = 0, bf = 0;
    void add(bool ref_pass, bool test_pass) {
        if (ref_pass && test_pass) ++bp;
        else if (!ref_pass && test_pass) ++g;
        else if (ref_pass && !test_pass) ++l;
        else ++bf;
    }
    void merge(const PairedCell& o) {
        bp += o.bp;
        g += o.g;
        l += o.l;
        bf += o.bf;
    }
};

struct StageLossCounts {
    long long n_den = 0, pass_c2R = 0, lt2_fail_c2R = 0, lt_ge3 = 0, lt0 = 0, lt1_total = 0;
    long long lt1_miss_seg = 0, lt1_killed_by_gb = 0, lt1_all3gb_lost_in_ckf = 0, lt1_unmatched_kept = 0;
    void addCode(int code) {
        ++n_den;
        switch (code) {
            case 0: ++pass_c2R; break;
            case 1: ++lt2_fail_c2R; break;
            case 2: ++lt_ge3; break;
            case 3: ++lt0; break;
            case 4:
            case 5:
            case 6:
            case 7: ++lt1_total; ++lt1_miss_seg; break;
            case 8: ++lt1_total; ++lt1_killed_by_gb; break;
            case 9: ++lt1_total; ++lt1_all3gb_lost_in_ckf; break;
            default: ++lt1_total; ++lt1_unmatched_kept; break;
        }
    }
    void merge(const StageLossCounts& o) {
        n_den += o.n_den;
        pass_c2R += o.pass_c2R;
        lt2_fail_c2R += o.lt2_fail_c2R;
        lt_ge3 += o.lt_ge3;
        lt0 += o.lt0;
        lt1_total += o.lt1_total;
        lt1_miss_seg += o.lt1_miss_seg;
        lt1_killed_by_gb += o.lt1_killed_by_gb;
        lt1_all3gb_lost_in_ckf += o.lt1_all3gb_lost_in_ckf;
        lt1_unmatched_kept += o.lt1_unmatched_kept;
    }
};

struct EvalEv {
    bool pass[kNMetrics] = {false, false, false, false};
    int stage_code = 0;
};

EvalEv evaluateArm(
    int lt,
    const std::vector<double>& c2, const std::vector<double>& nd,
    const std::vector<double>& x0, const std::vector<double>& y0,
    const std::vector<double>& x1, const std::vector<double>& y1,
    const std::vector<double>& ox0, const std::vector<double>& oy0, const std::vector<double>& oz0,
    const std::vector<double>& opx0, const std::vector<double>& opy0, const std::vector<double>& opz0,
    const std::vector<double>& ox1, const std::vector<double>& oy1, const std::vector<double>& oz1,
    const std::vector<double>& opx1, const std::vector<double>& opy1, const std::vector<double>& opz1,
    const std::vector<double>& sx, const std::vector<double>& sy, const std::vector<double>& sz,
    const std::vector<double>& gx, const std::vector<double>& gy, const std::vector<double>& gz) {
    EvalEv ev;
    int ntr = static_cast<int>(x0.size());
    auto okC2R = [&](int j) {
        return (j >= 0 && j < ntr && nd[j] > 0.0 && (c2[j] / nd[j]) <= 25.0 &&
                std::hypot(x0[j], y0[j]) < 95.0 && std::hypot(x1[j], y1[j]) < 95.0);
    };
    ev.pass[1] = (lt == 2);
    ev.pass[2] = (lt >= 2);
    if (lt == 2 && ntr == 2 && okC2R(0) && okC2R(1)) ev.pass[0] = true;

    if (lt >= 2 && ntr >= 2) {
        for (int a = 0; a < ntr && !ev.pass[3]; ++a) {
            if (!okC2R(a)) continue;
            if (std::hypot(x0[a] - ox0[0], y0[a] - oy0[0]) >= 5.0 ||
                std::hypot(x1[a] - ox1[0], y1[a] - oy1[0]) >= 5.0) continue;
            for (int b = 0; b < ntr; ++b) {
                if (b == a || !okC2R(b)) continue;
                if (std::hypot(x0[b] - ox0[1], y0[b] - oy0[1]) < 5.0 &&
                    std::hypot(x1[b] - ox1[1], y1[b] - oy1[1]) < 5.0) {
                    ev.pass[3] = true;
                    break;
                }
            }
        }
    }

    if (ev.pass[0]) ev.stage_code = 0;
    else if (lt == 2) ev.stage_code = 1;
    else if (lt >= 3) ev.stage_code = 2;
    else if (lt <= 0) ev.stage_code = 3;
    else {
        int kept = -1;
        if (ntr >= 1) {
            double d0 = std::hypot(x0[0] - ox0[0], y0[0] - oy0[0]) + std::hypot(x1[0] - ox1[0], y1[0] - oy1[0]);
            double d1 = std::hypot(x0[0] - ox0[1], y0[0] - oy0[1]) + std::hypot(x1[0] - ox1[1], y1[0] - oy1[1]);
            if (std::min(d0, d1) < 15.0) kept = (d0 <= d1) ? 0 : 1;
        }
        if (kept < 0) ev.stage_code = 10;
        else {
            int lost = 1 - kept;
            double tx0 = std::abs(opz0[lost]) > 1e-3 ? opx0[lost] / opz0[lost] : 0.0;
            double ty0 = std::abs(opz0[lost]) > 1e-3 ? opy0[lost] / opz0[lost] : 0.0;
            double tx1 = std::abs(opz1[lost]) > 1e-3 ? opx1[lost] / opz1[lost] : 0.0;
            double ty1 = std::abs(opz1[lost]) > 1e-3 ? opy1[lost] / opz1[lost] : 0.0;
            bool sh[3] = {false, false, false};
            for (size_t k = 0; k < sz.size(); ++k) {
                int st = stationOfZ(sz[k]);
                if (st < 0 || sh[st]) continue;
                double xp = 0.0, yp = 0.0;
                hermitePredict(sz[k], oz0[lost], ox0[lost], oy0[lost], tx0, ty0,
                               oz1[lost], ox1[lost], oy1[lost], tx1, ty1, xp, yp);
                if (std::hypot(sx[k] - xp, sy[k] - yp) < 5.0) sh[st] = true;
            }
            if (!sh[0] || !sh[1] || !sh[2]) {
                ev.stage_code = 4;
            } else {
                bool gh[3] = {false, false, false};
                for (size_t k = 0; k < gz.size(); ++k) {
                    int st = stationOfZ(gz[k]);
                    if (st < 0 || gh[st]) continue;
                    double xp = 0.0, yp = 0.0;
                    hermitePredict(gz[k], oz0[lost], ox0[lost], oy0[lost], tx0, ty0,
                                   oz1[lost], ox1[lost], oy1[lost], tx1, ty1, xp, yp);
                    if (std::hypot(gx[k] - xp, gy[k] - yp) < 5.0) gh[st] = true;
                }
                ev.stage_code = (gh[0] && gh[1] && gh[2]) ? 9 : 8;
            }
        }
    }
    return ev;
}

struct TreeBind {
    std::unique_ptr<TFile> file;
    std::unique_ptr<TTreeReader> reader;
    std::unique_ptr<TTreeReaderValue<Int_t>> lt, og_lt;
    std::unique_ptr<TTreeReaderValue<std::vector<double>>> c2, nd, x0, y0, x1, y1;
    std::unique_ptr<TTreeReaderValue<std::vector<double>>> ox0, oy0, oz0, opx0, opy0, opz0;
    std::unique_ptr<TTreeReaderValue<std::vector<double>>> ox1, oy1, oz1, opx1, opy1, opz1;
    std::unique_ptr<TTreeReaderValue<std::vector<double>>> sx, sy, sz, gx, gy, gz;
    Long64_t n_entries = 0;

    void open(const std::string& path) {
        file.reset(TFile::Open(path.c_str(), "READ"));
        if (!file || file->IsZombie()) throw std::runtime_error("Cannot open " + path);
        TTree* t = dynamic_cast<TTree*>(file->Get("nt"));
        if (!t) throw std::runtime_error("Missing TTree 'nt' in " + path);
        n_entries = t->GetEntries();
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
        oz0 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_z0");
        opx0 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_px0");
        opy0 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_py0");
        opz0 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_pz0");
        ox1 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_x1");
        oy1 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_y1");
        oz1 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_z1");
        opx1 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_px1");
        opy1 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_py1");
        opz1 = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "og_Track_pz1");
        sx = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "TrackSegment_x");
        sy = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "TrackSegment_y");
        sz = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "TrackSegment_z");
        gx = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "GhostBustedTrackSegment_x");
        gy = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "GhostBustedTrackSegment_y");
        gz = std::make_unique<TTreeReaderValue<std::vector<double>>>(*reader, "GhostBustedTrackSegment_z");
    }
};

struct ArmAgg {
    long long reg_den[kNRegimes] = {};
    long long reg_pass[kNRegimes][kNMetrics] = {};
    StageLossCounts reg_stage[kNRegimes];
    PairedCell reg_vs_jul8[kNRegimes];
    PairedCell reg_vs_sym29[kNRegimes];
    long long curve_den[kNCurves][kCurveBins] = {};
    long long curve_pass_c2r[kNCurves][kCurveBins] = {};
    PairedCell curve_vs_jul8[kNCurves][kCurveBins];

    void merge(const ArmAgg& o) {
        for (int r = 0; r < kNRegimes; ++r) {
            reg_den[r] += o.reg_den[r];
            for (int m = 0; m < kNMetrics; ++m) reg_pass[r][m] += o.reg_pass[r][m];
            reg_stage[r].merge(o.reg_stage[r]);
            reg_vs_jul8[r].merge(o.reg_vs_jul8[r]);
            reg_vs_sym29[r].merge(o.reg_vs_sym29[r]);
        }
        for (int c = 0; c < kNCurves; ++c) {
            for (int b = 0; b < kCurveBins; ++b) {
                curve_den[c][b] += o.curve_den[c][b];
                curve_pass_c2r[c][b] += o.curve_pass_c2r[c][b];
                curve_vs_jul8[c][b].merge(o.curve_vs_jul8[c][b]);
            }
        }
    }
};

struct DatasetAgg {
    int n_files = 0;
    long long n_events_raw = 0;
    long long n_events_den = 0;
    std::vector<ArmAgg> arms;
    explicit DatasetAgg(size_t n_arms = 0) : arms(n_arms) {}
    void merge(const DatasetAgg& o) {
        n_files += o.n_files;
        n_events_raw += o.n_events_raw;
        n_events_den += o.n_events_den;
        for (size_t a = 0; a < arms.size(); ++a) arms[a].merge(o.arms[a]);
    }
};

std::map<std::string, std::string> indexDiagonalRootDir(const std::string& dir) {
    std::map<std::string, std::string> out;
    if (dir.empty() || !fs::exists(dir)) return out;
    std::regex re("/(008749|10004X)/.*PosBin([0-8])_NegBin([0-8])");
    std::vector<fs::path> roots;
    if (fs::exists(fs::path(dir) / "008749" / "OverlaidNTPs") ||
        fs::exists(fs::path(dir) / "10004X" / "OverlaidNTPs")) {
        for (const char* ds : {"008749", "10004X"}) {
            fs::path sub = fs::path(dir) / ds / "OverlaidNTPs";
            if (fs::exists(sub)) roots.push_back(sub);
        }
    } else {
        roots.push_back(fs::path(dir));
    }
    for (const auto& r : roots) {
        for (const auto& e : fs::recursive_directory_iterator(r)) {
            if (!e.is_regular_file()) continue;
            std::string p = e.path().string();
            if (p.size() < 5 || p.substr(p.size() - 5) != ".root") continue;
            if (p.find("raw") != std::string::npos || p.find("Pos_008749-Neg_010698") != std::string::npos) continue;
            std::smatch sm;
            if (std::regex_search(p, sm, re)) {
                if (sm[2].str() == sm[3].str()) {
                    out[sm[1].str() + "_PosBin" + sm[2].str() + "_NegBin" + sm[3].str()] = p;
                }
            }
        }
    }
    return out;
}

void writeMetricJson(std::ostream& os, long long k, long long n) {
    double eff, lo, hi;
    clopperPearson1Sigma(k, n, eff, lo, hi);
    os << "{\"k\":" << k << ",\"eff\":" << fmtD(eff)
       << ",\"lo\":" << fmtD(lo) << ",\"hi\":" << fmtD(hi) << "}";
}

void writePairedJson(std::ostream& os, const PairedCell& c) {
    double d, e;
    mcnemarDelta(c.bp, c.g, c.l, c.bf, d, e);
    os << "{\"delta\":" << fmtD(d) << ",\"err\":" << fmtD(e)
       << ",\"bp\":" << c.bp << ",\"g\":" << c.g
       << ",\"l\":" << c.l << ",\"bf\":" << c.bf << "}";
}

}  // namespace

int main(int argc, char** argv) {
    std::vector<std::string> arm_names;
    std::vector<std::string> arm_dirs;
    std::string out_json;
    int n_threads = 16;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--arm" && i + 1 < argc) {
            std::string spec = argv[++i];
            auto pos = spec.find('=');
            if (pos == std::string::npos) {
                std::cerr << "ERROR: --arm expects name=dir, got: " << spec << "\n";
                return 1;
            }
            arm_names.push_back(spec.substr(0, pos));
            arm_dirs.push_back(spec.substr(pos + 1));
        } else if (arg == "--out-json" && i + 1 < argc) {
            out_json = argv[++i];
        } else if (arg == "--threads" && i + 1 < argc) {
            n_threads = std::max(1, std::atoi(argv[++i]));
        } else {
            std::cerr << "Unknown arg: " << arg << "\n";
            return 1;
        }
    }

    if (arm_names.size() < 2 || out_json.empty()) {
        std::cerr << "Usage: " << argv[0]
                  << " --arm baseline_jul8=<dir> --arm pt0_ref=<dir> ... --out-json <file> [--threads 16]\n";
        return 1;
    }

    const size_t n_arms = arm_names.size();
    int jul8_idx = 0;
    int sym29_idx = -1;
    for (size_t a = 0; a < n_arms; ++a) {
        if (arm_names[a] == "baseline_jul8") jul8_idx = static_cast<int>(a);
        if (arm_names[a] == "pt5_sym29") sym29_idx = static_cast<int>(a);
    }
    if (sym29_idx < 0) sym29_idx = jul8_idx;

    std::vector<std::map<std::string, std::string>> arm_maps(n_arms);
    for (size_t a = 0; a < n_arms; ++a) {
        arm_maps[a] = indexDiagonalRootDir(arm_dirs[a]);
        std::cout << "[phase3_overlay_scan_eval] Arm '" << arm_names[a] << "' indexed "
                  << arm_maps[a].size() << " diagonal shards from " << arm_dirs[a] << "\n";
    }

    struct ShardTuple {
        std::string key;
        int ds_idx;  // 0=008749_diag, 1=10004X_diag
        std::vector<std::string> paths;
    };
    std::vector<ShardTuple> tuples;
    for (const auto& kv : arm_maps[0]) {
        bool all_have = true;
        std::vector<std::string> paths(n_arms);
        paths[0] = kv.second;
        for (size_t a = 1; a < n_arms; ++a) {
            auto it = arm_maps[a].find(kv.first);
            if (it == arm_maps[a].end()) {
                all_have = false;
                break;
            }
            paths[a] = it->second;
        }
        if (all_have) {
            int ds_idx = (kv.first.rfind("008749_", 0) == 0) ? 0 : 1;
            tuples.push_back({kv.first, ds_idx, std::move(paths)});
        }
    }

    if (tuples.empty()) {
        std::cerr << "[phase3_overlay_scan_eval] ERROR: 0 matched diagonal shards across all "
                  << n_arms << " arms!\n";
        return 2;
    }

    ROOT::EnableThreadSafety();
    int use_threads = std::min(n_threads, static_cast<int>(tuples.size()));
    omp_set_num_threads(use_threads);
    std::cout << "[phase3_overlay_scan_eval] Evaluating " << tuples.size()
              << " matched diagonal shards x " << n_arms << " arms with "
              << use_threads << " OpenMP threads...\n";

    std::vector<std::array<DatasetAgg, 2>> t_aggs(use_threads);
    for (int t = 0; t < use_threads; ++t) {
        t_aggs[t][0] = DatasetAgg(n_arms);
        t_aggs[t][1] = DatasetAgg(n_arms);
    }

    std::atomic<bool> has_fatal{false};
    std::string fatal_msg;

#pragma omp parallel for schedule(dynamic, 1)
    for (size_t ti = 0; ti < tuples.size(); ++ti) {
        if (has_fatal.load(std::memory_order_relaxed)) continue;
        int tid = omp_get_thread_num();
        const auto& tup = tuples[ti];
        try {
            std::vector<TreeBind> binds(n_arms);
            for (size_t a = 0; a < n_arms; ++a) {
                binds[a].open(tup.paths[a]);
                if (a > 0 && binds[a].n_entries != binds[0].n_entries) {
                    throw std::runtime_error("Entry mismatch on " + tup.key + " arm " + arm_names[a]);
                }
            }
            auto& dagg = t_aggs[tid][tup.ds_idx];
            dagg.n_files += 1;

            std::vector<EvalEv> evs(n_arms);
            Long64_t ievt = 0;
            while (binds[0].reader->Next()) {
                for (size_t a = 1; a < n_arms; ++a) {
                    if (!binds[a].reader->Next()) {
                        throw std::runtime_error("Premature EOF on " + tup.key + " arm " + arm_names[a]);
                    }
                }
                dagg.n_events_raw += 1;
                const auto& ox0_ref = *(*binds[0].ox0);
                const auto& oy0_ref = *(*binds[0].oy0);
                const auto& ox1_ref = *(*binds[0].ox1);
                const auto& oy1_ref = *(*binds[0].oy1);
                int og_lt_ref = *(*binds[0].og_lt);

                // Hard event-by-event og_Track identity check across all arms
                for (size_t a = 1; a < n_arms; ++a) {
                    if (*(*binds[a].og_lt) != og_lt_ref || (*binds[a].ox0)->size() != ox0_ref.size()) {
                        throw std::runtime_error("og_Track mismatch at " + tup.key + " evt " + std::to_string(ievt));
                    }
                    for (size_t k = 0; k < ox0_ref.size(); ++k) {
                        if (std::abs((*(*binds[a].ox0))[k] - ox0_ref[k]) > 1e-3 ||
                            std::abs((*(*binds[a].oy0))[k] - oy0_ref[k]) > 1e-3) {
                            throw std::runtime_error("og_Track coord mismatch at " + tup.key + " evt " + std::to_string(ievt));
                        }
                    }
                }
                ++ievt;

                // Denominator cut: og_longTracks == 2 && both original tracks inside r < 95 mm at st0 & st1
                if (og_lt_ref != 2 || ox0_ref.size() < 2 || ox1_ref.size() < 2) continue;
                if (std::hypot(ox0_ref[0], oy0_ref[0]) >= 95.0 || std::hypot(ox0_ref[1], oy0_ref[1]) >= 95.0 ||
                    std::hypot(ox1_ref[0], oy1_ref[0]) >= 95.0 || std::hypot(ox1_ref[1], oy1_ref[1]) >= 95.0) {
                    continue;
                }

                dagg.n_events_den += 1;
                double abs_dY0 = std::abs(oy0_ref[0] - oy0_ref[1]);
                double abs_dX0 = std::abs(ox0_ref[0] - ox0_ref[1]);
                double dR1 = std::hypot(ox1_ref[0] - ox1_ref[1], oy1_ref[0] - oy1_ref[1]);

                bool in_reg[kNRegimes] = {
                    true,
                    (abs_dY0 >= 12.5 && abs_dY0 <= 18.5),
                    (abs_dY0 < 2.0),
                    (dR1 < 5.0),
                    (dR1 >= 30.0 && dR1 <= 70.0),
                    (abs_dX0 > 40.0)
                };

                for (size_t a = 0; a < n_arms; ++a) {
                    auto& b = binds[a];
                    evs[a] = evaluateArm(
                        *(*b.lt), *(*b.c2), *(*b.nd), *(*b.x0), *(*b.y0), *(*b.x1), *(*b.y1),
                        *(*b.ox0), *(*b.oy0), *(*b.oz0), *(*b.opx0), *(*b.opy0), *(*b.opz0),
                        *(*b.ox1), *(*b.oy1), *(*b.oz1), *(*b.opx1), *(*b.opy1), *(*b.opz1),
                        *(*b.sx), *(*b.sy), *(*b.sz), *(*b.gx), *(*b.gy), *(*b.gz));
                }

                bool jul8_c2r = evs[jul8_idx].pass[0];
                bool sym29_c2r = evs[sym29_idx].pass[0];
                int b_dy0 = (abs_dY0 >= kCurveXMin && abs_dY0 < kCurveXMax)
                                ? std::clamp(static_cast<int>((abs_dY0 - kCurveXMin) / (kCurveXMax - kCurveXMin) * kCurveBins), 0, kCurveBins - 1)
                                : -1;
                int b_dr1 = (dR1 >= kCurveXMin && dR1 < kCurveXMax)
                                ? std::clamp(static_cast<int>((dR1 - kCurveXMin) / (kCurveXMax - kCurveXMin) * kCurveBins), 0, kCurveBins - 1)
                                : -1;

                for (size_t a = 0; a < n_arms; ++a) {
                    auto& aa = dagg.arms[a];
                    const auto& ev = evs[a];
                    for (int r = 0; r < kNRegimes; ++r) {
                        if (!in_reg[r]) continue;
                        aa.reg_den[r] += 1;
                        for (int m = 0; m < kNMetrics; ++m) {
                            if (ev.pass[m]) aa.reg_pass[r][m] += 1;
                        }
                        aa.reg_stage[r].addCode(ev.stage_code);
                        aa.reg_vs_jul8[r].add(jul8_c2r, ev.pass[0]);
                        aa.reg_vs_sym29[r].add(sym29_c2r, ev.pass[0]);
                    }
                    if (b_dy0 >= 0) {
                        aa.curve_den[0][b_dy0] += 1;
                        if (ev.pass[0]) aa.curve_pass_c2r[0][b_dy0] += 1;
                        aa.curve_vs_jul8[0][b_dy0].add(jul8_c2r, ev.pass[0]);
                    }
                    if (b_dr1 >= 0) {
                        aa.curve_den[1][b_dr1] += 1;
                        if (ev.pass[0]) aa.curve_pass_c2r[1][b_dr1] += 1;
                        aa.curve_vs_jul8[1][b_dr1].add(jul8_c2r, ev.pass[0]);
                    }
                }
            }
        } catch (const std::exception& ex) {
            if (!has_fatal.exchange(true)) fatal_msg = ex.what();
        }
    }

    if (has_fatal.load()) {
        std::cerr << "[phase3_overlay_scan_eval] FATAL: " << fatal_msg << "\n";
        return 3;
    }

    std::array<DatasetAgg, 3> merged = {DatasetAgg(n_arms), DatasetAgg(n_arms), DatasetAgg(n_arms)};
    for (int t = 0; t < use_threads; ++t) {
        merged[0].merge(t_aggs[t][0]);
        merged[1].merge(t_aggs[t][1]);
    }
    merged[2].merge(merged[0]);
    merged[2].merge(merged[1]);

    fs::create_directories(fs::path(out_json).parent_path());
    std::ofstream os(out_json);
    if (!os) {
        std::cerr << "[phase3_overlay_scan_eval] ERROR: Cannot open " << out_json << "\n";
        return 4;
    }

    const std::array<std::string, 3> ds_names = {"008749_diag", "10004X_diag", "combined_diag"};
    os << "{\n"
       << "\"n_shards_matched\":" << tuples.size()
       << ",\"n_events_raw\":" << merged[2].n_events_raw
       << ",\"n_events_den\":" << merged[2].n_events_den
       << ",\"og_identity_verified\":true"
       << ",\"arms\":[";
    for (size_t a = 0; a < n_arms; ++a) {
        if (a) os << ",";
        os << "\"" << arm_names[a] << "\"";
    }
    os << "],\"datasets\":[\"008749_diag\",\"10004X_diag\",\"combined_diag\"]"
       << ",\"regimes\":[\"global\",\"crater\",\"small_dY0\",\"small_dR1\",\"plateau\",\"large_dX0\"]"
       << ",\"per_dataset\":{\n";

    for (int d = 0; d < 3; ++d) {
        if (d) os << ",\n";
        const auto& da = merged[d];
        os << "\"" << ds_names[d] << "\":{\"n_files\":" << da.n_files
           << ",\"n_events_den\":" << da.n_events_den << ",\"arms\":{\n";
        for (size_t a = 0; a < n_arms; ++a) {
            if (a) os << ",\n";
            const auto& aa = da.arms[a];
            os << "\"" << arm_names[a] << "\":{\"regimes\":{";
            for (int r = 0; r < kNRegimes; ++r) {
                if (r) os << ",";
                long long n = aa.reg_den[r];
                const auto& st = aa.reg_stage[r];
                double lt0_r = (n > 0) ? (static_cast<double>(st.lt0) / static_cast<double>(n)) : std::numeric_limits<double>::quiet_NaN();
                double ckf_r = (n > 0) ? (static_cast<double>(st.lt1_all3gb_lost_in_ckf) / static_cast<double>(n)) : std::numeric_limits<double>::quiet_NaN();
                double gb_r = (n > 0) ? (static_cast<double>(st.lt1_killed_by_gb) / static_cast<double>(n)) : std::numeric_limits<double>::quiet_NaN();
                os << "\"" << kRegimeNames[r] << "\":{\"n_den\":" << n
                   << ",\"c2r\":"; writeMetricJson(os, aa.reg_pass[r][0], n);
                os << ",\"lt2\":"; writeMetricJson(os, aa.reg_pass[r][1], n);
                os << ",\"ge2\":"; writeMetricJson(os, aa.reg_pass[r][2], n);
                os << ",\"matched\":"; writeMetricJson(os, aa.reg_pass[r][3], n);
                os << ",\"lt0_rate\":" << fmtD(lt0_r)
                   << ",\"ckf_lost_rate\":" << fmtD(ckf_r)
                   << ",\"gb_lost_rate\":" << fmtD(gb_r)
                   << ",\"stage_loss\":{\"n_den\":" << st.n_den
                   << ",\"pass_c2R\":" << st.pass_c2R
                   << ",\"lt2_fail_c2R\":" << st.lt2_fail_c2R
                   << ",\"lt_ge3\":" << st.lt_ge3
                   << ",\"lt0\":" << st.lt0
                   << ",\"lt1_total\":" << st.lt1_total
                   << ",\"lt1_all3gb_lost_in_ckf\":" << st.lt1_all3gb_lost_in_ckf
                   << ",\"lt1_killed_by_gb\":" << st.lt1_killed_by_gb << "}"
                   << ",\"delta_c2r_vs_jul8\":"; writePairedJson(os, aa.reg_vs_jul8[r]);
                os << ",\"delta_c2r_vs_sym29\":"; writePairedJson(os, aa.reg_vs_sym29[r]);
                os << "}";
            }
            os << "},\"curves\":{";
            for (int c = 0; c < kNCurves; ++c) {
                if (c) os << ",";
                os << "\"" << kCurveNames[c] << "\":{\"xmin\":" << kCurveXMin
                   << ",\"xmax\":" << kCurveXMax << ",\"nbins\":" << kCurveBins;
                os << ",\"den\":[";
                for (int b = 0; b < kCurveBins; ++b) { if (b) os << ","; os << aa.curve_den[c][b]; }
                os << "],\"pass_c2r\":[";
                for (int b = 0; b < kCurveBins; ++b) { if (b) os << ","; os << aa.curve_pass_c2r[c][b]; }
                std::vector<double> effs(kCurveBins), los(kCurveBins), his(kCurveBins), ds(kCurveBins), es(kCurveBins);
                for (int b = 0; b < kCurveBins; ++b) {
                    clopperPearson1Sigma(aa.curve_pass_c2r[c][b], aa.curve_den[c][b], effs[b], los[b], his[b]);
                    mcnemarDelta(aa.curve_vs_jul8[c][b].bp, aa.curve_vs_jul8[c][b].g,
                                 aa.curve_vs_jul8[c][b].l, aa.curve_vs_jul8[c][b].bf, ds[b], es[b]);
                }
                os << "],\"eff_c2r\":[";
                for (int b = 0; b < kCurveBins; ++b) { if (b) os << ","; os << fmtD(effs[b]); }
                os << "],\"lo_c2r\":[";
                for (int b = 0; b < kCurveBins; ++b) { if (b) os << ","; os << fmtD(los[b]); }
                os << "],\"hi_c2r\":[";
                for (int b = 0; b < kCurveBins; ++b) { if (b) os << ","; os << fmtD(his[b]); }
                os << "],\"delta_vs_jul8\":[";
                for (int b = 0; b < kCurveBins; ++b) { if (b) os << ","; os << fmtD(ds[b]); }
                os << "],\"delta_err_vs_jul8\":[";
                for (int b = 0; b < kCurveBins; ++b) { if (b) os << ","; os << fmtD(es[b]); }
                os << "]}";
            }
            os << "}}";
        }
        os << "\n}}";
    }
    os << "\n}}\n";
    os.close();
    std::cout << "[phase3_overlay_scan_eval] Wrote " << out_json << " ("
              << merged[2].n_events_den << " denominator events x " << n_arms << " arms). DONE.\n";
    return 0;
}
