// Stage 09 Phase 2: High-Speed 16-Thread OpenMP C++17 Seed Residual Aggregator
//
// Reads compact flat TTree("seeds") ROOT shards produced by seed_truth_reduce.cpp
// according to stage09_seed_schema.md (rotated ACTS frame at targetZPosition).
// Computes exact full-population histograms, robust scales (median, MAD, IQR68),
// trimmed/raw RMS, tail quantiles (Q68..Q99.5), excess tail enrichment (R_3sigma, R_5sigma),
// skewness/kurtosis, iterative +-2sigma core Gaussian, Q-Q coordinates, momentum scaling,
// charge-signed circle-fit bias, central vs edge material split, truth-reference closure,
// and exact CKF candidate coverage fractions. Exports deterministic quantile-preserving
// strided subsamples (<= 50,000 per stratum) in a compact binary file for Python
// scipy.stats normality tests, Student-t MLE, and 2-component GMM fits.
//
// IMPORTANT: Never reads RootSeedWriteTool's buggy t_p or t_pT branches.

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
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <map>
#include <numeric>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr double kPi = 3.14159265358979323846;
constexpr double kTwoPi = 2.0 * kPi;
constexpr double kMadToSigma = 1.482602218505602;
constexpr double kGauss3SigmaTail = 0.0026997960632601866;   // erfc(3 / sqrt(2))
constexpr double kGauss5SigmaTail = 5.733031437583866e-7;    // erfc(5 / sqrt(2))
constexpr int kHistNBins = 400;
constexpr std::size_t kMaxExportSample = 50000;

constexpr int kNGroups = 6;
const std::array<std::string, kNGroups> kGroupNames = {
    "210010", "100047+100048", "100116+100117", "110038", "110033+110051", "100130"
};

constexpr int kNSlices = 5;
const std::array<std::string, kNSlices> kSliceNames = {
    "pure_3st", "high_purity_3st", "impure_3st", "2st", "all_matched"
};

constexpr int kNParams = 5;
struct ParamSpec {
    const char* name;
    const char* unit;
    const char* plot_unit;
    double scale_to_plot;
    double ckf_sigma_current;
    double ckf_inflation;
    double hist_min;
    double hist_max;
    double trim10;
    double trim50;
};

const std::array<ParamSpec, kNParams> kParamSpecs = {{
    {"dphi",   "rad",    "mrad",   1e3, 3.3e-2, 100.0,  -0.010,  0.010, 0.010, 0.050},
    {"dtheta", "rad",    "mrad",   1e3, 2.9e-4, 100.0,  -0.010,  0.010, 0.010, 0.050},
    {"dloc0",  "mm",     "mm",     1.0, 1.9e-2, 100.0,  -1.0,    1.0,   1.0,   5.0},
    {"dloc1",  "mm",     "mm",     1.0, 9.0e-1, 100.0,  -10.0,   10.0,  10.0,  50.0},
    {"dqop",   "GeV^-1", "GeV^-1", 1.0, 1.0e-4, 1000.0, -0.05,   0.05,  0.05,  0.25}
}};

constexpr int kNPBins = 8;
const std::array<double, kNPBins + 1> kPEdges = {
    0.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 1.0e9
};
const std::array<std::string, kNPBins> kPLabels = {
    "<20", "20-50", "50-100", "100-200", "200-500", "500-1000", "1000-2000", ">2000"
};

const std::vector<double> kQQZGrid = []() {
    std::vector<double> g;
    for (int i = -18; i <= 18; ++i) {
        g.push_back(0.25 * static_cast<double>(i));
    }
    return g;
}();

const std::vector<double> kPhiCandidates = {
    3.0e-5, 5.0e-5, 1.0e-4, 1.5e-4, 2.0e-4, 2.9e-4, 5.0e-4, 3.3e-2
};
const std::vector<double> kThetaCandidates = {
    2.0e-4, 2.9e-4, 4.0e-4, 5.0e-4, 6.0e-4, 1.0e-3
};

inline double wrapPhi(double dphi) {
    return std::remainder(dphi, kTwoPi);
}

inline int dsidToGroup(int dsid) {
    switch (dsid) {
        case 210010: return 0;
        case 100047:
        case 100048: return 1;
        case 100116:
        case 100117: return 2;
        case 110038: return 3;
        case 110033:
        case 110051: return 4;
        case 100130: return 5;
        default: return -1;
    }
}

inline int findPBin(double p) {
    if (!std::isfinite(p) || p < 0.0) return -1;
    for (int i = 0; i < kNPBins; ++i) {
        if (p < kPEdges[i + 1]) return i;
    }
    return kNPBins - 1;
}

inline double normalCdf(double z) {
    return 0.5 * std::erfc(-z / std::sqrt(2.0));
}

std::string jsonEscape(const std::string& s) {
    std::string out;
    out.reserve(s.size() + 8);
    for (unsigned char c : s) {
        switch (c) {
            case '\"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b"; break;
            case '\f': out += "\\f"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20) {
                    char buf[8];
                    std::snprintf(buf, sizeof(buf), "\\u%04x", c);
                    out += buf;
                } else {
                    out.push_back(static_cast<char>(c));
                }
        }
    }
    return out;
}

std::string jsonNum(double v) {
    if (!std::isfinite(v)) return "null";
    std::ostringstream oss;
    oss << std::setprecision(10) << v;
    return oss.str();
}

// Quantile on a sorted non-empty vector using linear interpolation (NumPy default).
double sortedQuantile(const std::vector<double>& sorted, double q) {
    if (sorted.empty()) return std::numeric_limits<double>::quiet_NaN();
    if (sorted.size() == 1) return sorted[0];
    double pos = q * static_cast<double>(sorted.size() - 1);
    std::size_t lo = static_cast<std::size_t>(std::floor(pos));
    std::size_t hi = std::min(lo + 1, sorted.size() - 1);
    double frac = pos - static_cast<double>(lo);
    return sorted[lo] * (1.0 - frac) + sorted[hi] * frac;
}

struct SampleBucket {
    std::vector<double> vals;
    std::uint64_t n_nonfinite = 0;

    void add(double v) {
        if (std::isfinite(v)) {
            vals.push_back(v);
        } else {
            ++n_nonfinite;
        }
    }

    void mergeFrom(SampleBucket& other) {
        n_nonfinite += other.n_nonfinite;
        if (!other.vals.empty()) {
            vals.insert(vals.end(), other.vals.begin(), other.vals.end());
            std::vector<double>().swap(other.vals);
        }
    }
};

struct PBucket {
    SampleBucket res;
    std::vector<double> p_vals;

    void add(double r, double p) {
        if (std::isfinite(r)) {
            res.vals.push_back(r);
            p_vals.push_back(p);
        } else {
            ++res.n_nonfinite;
        }
    }

    void mergeFrom(PBucket& other) {
        res.mergeFrom(other.res);
        if (!other.p_vals.empty()) {
            p_vals.insert(p_vals.end(), other.p_vals.begin(), other.p_vals.end());
            std::vector<double>().swap(other.p_vals);
        }
    }
};

struct DsidCounter {
    int truth_class = -1;
    std::uint64_t n_shards = 0;
    std::uint64_t n_events = 0;
    std::uint64_t n_seeds = 0;
    std::uint64_t n_matched = 0;
    std::uint64_t n_unmatched = 0;
    std::uint64_t n_pure_3st = 0;
    std::uint64_t n_2st = 0;

    void mergeFrom(const DsidCounter& o) {
        if (truth_class < 0) truth_class = o.truth_class;
        n_shards += o.n_shards;
        n_events += o.n_events;
        n_seeds += o.n_seeds;
        n_matched += o.n_matched;
        n_unmatched += o.n_unmatched;
        n_pure_3st += o.n_pure_3st;
        n_2st += o.n_2st;
    }
};

struct ThreadData {
    std::map<int, DsidCounter> per_dsid;
    std::uint64_t n_shards = 0;
    std::uint64_t n_events_total = 0;
    std::uint64_t n_seeds_total = 0;
    std::uint64_t n_seeds_matched = 0;
    std::uint64_t n_seeds_unmatched = 0;
    std::uint64_t n_seeds_invalid_residual = 0;

    // [group][slice][param]
    SampleBucket strata[kNGroups][kNSlices][kNParams];

    // Momentum dependence: [group][2 slices: 0=pure_3st, 1=2st][param][pbin]
    PBucket p_dep[kNGroups][2][kNParams][kNPBins];

    // Charge bias vs p: [group][0=pos, 1=neg][pbin] for pure_3st dphi
    PBucket charge_dphi[kNGroups][2][kNPBins];

    // Region split: [group][0=central, 1=edge][param] pooled, plus [param=0,1][pbin]
    SampleBucket region_pooled[kNGroups][2][kNParams];
    PBucket region_pbin[kNGroups][2][2][kNPBins];

    // Truth-reference closure:
    // Class A (ext - st1) on high-p non-brems 110038/110051: dphi, dtheta, dloc0, dloc1
    SampleBucket classA_closure[4];
    // Class B upstream MCS contrast: [0=210010, 1=100047+100048][0=dphi_st1, 1=dphi_ext, 2=dtheta_st1, 3=dtheta_ext]
    SampleBucket classB_contrast[2][4];

    void mergeFrom(ThreadData& o) {
        n_shards += o.n_shards;
        n_events_total += o.n_events_total;
        n_seeds_total += o.n_seeds_total;
        n_seeds_matched += o.n_seeds_matched;
        n_seeds_unmatched += o.n_seeds_unmatched;
        n_seeds_invalid_residual += o.n_seeds_invalid_residual;
        for (const auto& kv : o.per_dsid) {
            per_dsid[kv.first].mergeFrom(kv.second);
        }
        for (int g = 0; g < kNGroups; ++g) {
            for (int s = 0; s < kNSlices; ++s) {
                for (int p = 0; p < kNParams; ++p) {
                    strata[g][s][p].mergeFrom(o.strata[g][s][p]);
                }
            }
            for (int s = 0; s < 2; ++s) {
                for (int p = 0; p < kNParams; ++p) {
                    for (int b = 0; b < kNPBins; ++b) {
                        p_dep[g][s][p][b].mergeFrom(o.p_dep[g][s][p][b]);
                    }
                }
            }
            for (int c = 0; c < 2; ++c) {
                for (int b = 0; b < kNPBins; ++b) {
                    charge_dphi[g][c][b].mergeFrom(o.charge_dphi[g][c][b]);
                }
            }
            for (int r = 0; r < 2; ++r) {
                for (int p = 0; p < kNParams; ++p) {
                    region_pooled[g][r][p].mergeFrom(o.region_pooled[g][r][p]);
                }
                for (int p = 0; p < 2; ++p) {
                    for (int b = 0; b < kNPBins; ++b) {
                        region_pbin[g][r][p][b].mergeFrom(o.region_pbin[g][r][p][b]);
                    }
                }
            }
        }
        for (int k = 0; k < 4; ++k) {
            classA_closure[k].mergeFrom(o.classA_closure[k]);
        }
        for (int g = 0; g < 2; ++g) {
            for (int k = 0; k < 4; ++k) {
                classB_contrast[g][k].mergeFrom(o.classB_contrast[g][k]);
            }
        }
    }
};

struct ComputedStats {
    std::uint64_t n = 0;
    std::uint64_t n_nonfinite = 0;
    double median = std::numeric_limits<double>::quiet_NaN();
    double mean = std::numeric_limits<double>::quiet_NaN();
    double mad_sigma = std::numeric_limits<double>::quiet_NaN();
    double iqr68 = std::numeric_limits<double>::quiet_NaN();
    double iqr68_err = std::numeric_limits<double>::quiet_NaN();
    double rms_raw = std::numeric_limits<double>::quiet_NaN();
    double rms_trim10 = std::numeric_limits<double>::quiet_NaN();
    double rms_trim50 = std::numeric_limits<double>::quiet_NaN();
    double q68 = std::numeric_limits<double>::quiet_NaN();
    double q90 = std::numeric_limits<double>::quiet_NaN();
    double q95 = std::numeric_limits<double>::quiet_NaN();
    double q99 = std::numeric_limits<double>::quiet_NaN();
    double q995 = std::numeric_limits<double>::quiet_NaN();
    double r_3sigma = std::numeric_limits<double>::quiet_NaN();
    double r_5sigma = std::numeric_limits<double>::quiet_NaN();
    double skew_raw = std::numeric_limits<double>::quiet_NaN();
    double skew_trim10 = std::numeric_limits<double>::quiet_NaN();
    double skew_q995 = std::numeric_limits<double>::quiet_NaN();
    double kurt_raw = std::numeric_limits<double>::quiet_NaN();
    double kurt_trim10 = std::numeric_limits<double>::quiet_NaN();
    double kurt_q995 = std::numeric_limits<double>::quiet_NaN();
    double core_mu = std::numeric_limits<double>::quiet_NaN();
    double core_sigma = std::numeric_limits<double>::quiet_NaN();
    std::uint64_t core_n = 0;
    std::vector<double> qq_z_emp_iqr;
    std::vector<double> qq_z_emp_core;
    double hist_xmin = 0.0;
    double hist_xmax = 0.0;
    int hist_nbins = kHistNBins;
    std::uint64_t hist_underflow = 0;
    std::uint64_t hist_overflow = 0;
    std::vector<std::uint64_t> hist_counts;
};

void computeMoments(const std::vector<double>& vals, double abs_cut,
                    double& out_rms, double& out_skew, double& out_kurt) {
    std::uint64_t cnt = 0;
    long double sum = 0.0L;
    for (double v : vals) {
        if (abs_cut > 0.0 && std::abs(v) >= abs_cut) continue;
        sum += v;
        ++cnt;
    }
    if (cnt < 2) {
        out_rms = std::numeric_limits<double>::quiet_NaN();
        out_skew = std::numeric_limits<double>::quiet_NaN();
        out_kurt = std::numeric_limits<double>::quiet_NaN();
        return;
    }
    long double mu = sum / static_cast<long double>(cnt);
    long double m2 = 0.0L, m3 = 0.0L, m4 = 0.0L;
    for (double v : vals) {
        if (abs_cut > 0.0 && std::abs(v) >= abs_cut) continue;
        long double d = static_cast<long double>(v) - mu;
        long double d2 = d * d;
        m2 += d2;
        m3 += d2 * d;
        m4 += d2 * d2;
    }
    long double var = m2 / static_cast<long double>(cnt);
    out_rms = std::sqrt(static_cast<double>(var));
    if (cnt >= 4 && var > 0.0L) {
        long double sd = std::sqrt(var);
        out_skew = static_cast<double>((m3 / static_cast<long double>(cnt)) / (sd * sd * sd));
        out_kurt = static_cast<double>((m4 / static_cast<long double>(cnt)) / (var * var) - 3.0L);
    } else {
        out_skew = std::numeric_limits<double>::quiet_NaN();
        out_kurt = std::numeric_limits<double>::quiet_NaN();
    }
}

// Compute exact full-sample statistics; sorts bucket.vals in-place!
ComputedStats computeFullStats(SampleBucket& bucket, const ParamSpec& spec, bool with_hist_and_qq) {
    ComputedStats st;
    st.n = bucket.vals.size();
    st.n_nonfinite = bucket.n_nonfinite;
    st.hist_xmin = spec.hist_min;
    st.hist_xmax = spec.hist_max;
    st.hist_nbins = kHistNBins;
    if (with_hist_and_qq) {
        st.hist_counts.assign(kHistNBins, 0);
        st.qq_z_emp_iqr.assign(kQQZGrid.size(), std::numeric_limits<double>::quiet_NaN());
        st.qq_z_emp_core.assign(kQQZGrid.size(), std::numeric_limits<double>::quiet_NaN());
    }
    if (st.n == 0) return st;

    auto& v = bucket.vals;
    std::sort(v.begin(), v.end());

    long double sum = 0.0L;
    for (double x : v) sum += x;
    st.mean = static_cast<double>(sum / static_cast<long double>(st.n));
    st.median = sortedQuantile(v, 0.5);

    double q16 = sortedQuantile(v, 0.15865525393145707);
    double q84 = sortedQuantile(v, 0.8413447460685429);
    st.iqr68 = 0.5 * (q84 - q16);
    // Asymptotic SE of (Q84-Q16)/2 for a normal distribution is ~1.106 * sigma / sqrt(n)
    st.iqr68_err = (st.n > 1) ? (1.106 * st.iqr68 / std::sqrt(static_cast<double>(st.n))) : 0.0;

    std::vector<double> abs_dev(st.n);
    std::vector<double> abs_val(st.n);
    for (std::size_t i = 0; i < st.n; ++i) {
        abs_dev[i] = std::abs(v[i] - st.median);
        abs_val[i] = std::abs(v[i]);
    }
    std::sort(abs_dev.begin(), abs_dev.end());
    std::sort(abs_val.begin(), abs_val.end());

    st.mad_sigma = kMadToSigma * sortedQuantile(abs_dev, 0.5);
    st.q68 = sortedQuantile(abs_val, 0.6826894921370859);
    st.q90 = sortedQuantile(abs_val, 0.90);
    st.q95 = sortedQuantile(abs_val, 0.95);
    st.q99 = sortedQuantile(abs_val, 0.99);
    st.q995 = sortedQuantile(abs_val, 0.995);

    computeMoments(v, -1.0, st.rms_raw, st.skew_raw, st.kurt_raw);
    computeMoments(v, spec.trim10, st.rms_trim10, st.skew_trim10, st.kurt_trim10);
    double dummy_skew = 0.0, dummy_kurt = 0.0;
    computeMoments(v, spec.trim50, st.rms_trim50, dummy_skew, dummy_kurt);
    double dummy_rms = 0.0;
    double q995_cut = (st.q995 > 0.0) ? st.q995 : -1.0;
    computeMoments(v, q995_cut, dummy_rms, st.skew_q995, st.kurt_q995);

    // Iterative +-2 sigma truncated core Gaussian (correcting for +-2sigma truncation factor 0.879626)
    // For X ~ N(0,1) truncated to |X| < 2: Var(X | |X| < 2) = 1 - 2*2*phi(2)/(2*Phi(2)-1) = 0.7737413 -> sd = 0.87962566
    constexpr double kTrunc2SigmaCorrection = 0.8796256610342398;
    double mu = st.median;
    double sig = (st.mad_sigma > 0.0) ? st.mad_sigma : st.iqr68;
    std::uint64_t in_core = 0;
    if (sig > 0.0 && st.n >= 10) {
        for (int iter = 0; iter < 8; ++iter) {
            double lo = mu - 2.0 * sig;
            double hi = mu + 2.0 * sig;
            auto it_lo = std::lower_bound(v.begin(), v.end(), lo);
            auto it_hi = std::upper_bound(v.begin(), v.end(), hi);
            std::uint64_t cnt = static_cast<std::uint64_t>(it_hi - it_lo);
            if (cnt < 5) break;
            long double s1 = 0.0L;
            for (auto it = it_lo; it != it_hi; ++it) s1 += *it;
            double new_mu = static_cast<double>(s1 / static_cast<long double>(cnt));
            long double s2 = 0.0L;
            for (auto it = it_lo; it != it_hi; ++it) {
                long double d = static_cast<long double>(*it) - new_mu;
                s2 += d * d;
            }
            double trunc_sd = std::sqrt(static_cast<double>(s2 / static_cast<long double>(cnt)));
            double new_sig = trunc_sd / kTrunc2SigmaCorrection;
            in_core = cnt;
            if (new_sig <= 0.0) break;
            bool conv = (std::abs(new_mu - mu) < 1e-6 * sig) && (std::abs(new_sig - sig) < 1e-5 * sig);
            mu = new_mu;
            sig = new_sig;
            if (conv) break;
        }
    }
    st.core_mu = mu;
    st.core_sigma = sig;
    st.core_n = in_core;

    double ref_sig = (st.core_sigma > 0.0) ? st.core_sigma : st.iqr68;
    if (ref_sig > 0.0) {
        std::uint64_t gt3 = 0, gt5 = 0;
        double t3 = 3.0 * ref_sig;
        double t5 = 5.0 * ref_sig;
        for (double x : v) {
            double ad = std::abs(x - st.median);
            if (ad > t3) ++gt3;
            if (ad > t5) ++gt5;
        }
        st.r_3sigma = (static_cast<double>(gt3) / static_cast<double>(st.n)) / kGauss3SigmaTail;
        st.r_5sigma = (static_cast<double>(gt5) / static_cast<double>(st.n)) / kGauss5SigmaTail;
    }

    if (with_hist_and_qq) {
        double width = (spec.hist_max - spec.hist_min) / static_cast<double>(kHistNBins);
        for (double x : v) {
            if (x < spec.hist_min) {
                ++st.hist_underflow;
            } else if (x >= spec.hist_max) {
                ++st.hist_overflow;
            } else {
                int bin = static_cast<int>((x - spec.hist_min) / width);
                if (bin < 0) bin = 0;
                if (bin >= kHistNBins) bin = kHistNBins - 1;
                ++st.hist_counts[bin];
            }
        }
        for (std::size_t i = 0; i < kQQZGrid.size(); ++i) {
            double p = normalCdf(kQQZGrid[i]);
            double qv = sortedQuantile(v, p);
            if (st.iqr68 > 0.0) {
                st.qq_z_emp_iqr[i] = (qv - st.median) / st.iqr68;
            }
            if (st.core_sigma > 0.0) {
                st.qq_z_emp_core[i] = (qv - st.core_mu) / st.core_sigma;
            }
        }
    }
    return st;
}

struct ExportRecord {
    std::string key;
    std::uint64_t total_n;
    std::vector<double> sample;
};

void appendExportSample(std::vector<ExportRecord>& records, const std::string& key,
                        const std::vector<double>& sorted_vals) {
    if (sorted_vals.empty()) return;
    ExportRecord rec;
    rec.key = key;
    rec.total_n = sorted_vals.size();
    if (sorted_vals.size() <= kMaxExportSample) {
        rec.sample = sorted_vals;
    } else {
        rec.sample.resize(kMaxExportSample);
        double step = static_cast<double>(sorted_vals.size()) / static_cast<double>(kMaxExportSample);
        for (std::size_t i = 0; i < kMaxExportSample; ++i) {
            std::size_t idx = static_cast<std::size_t>((static_cast<double>(i) + 0.5) * step);
            if (idx >= sorted_vals.size()) idx = sorted_vals.size() - 1;
            rec.sample[i] = sorted_vals[idx];
        }
    }
    records.push_back(std::move(rec));
}

void writeStatsJson(std::ostream& os, const ComputedStats& st, bool with_hist_and_qq) {
    os << "{";
    os << "\"n\":" << st.n
       << ",\"n_nonfinite\":" << st.n_nonfinite
       << ",\"median\":" << jsonNum(st.median)
       << ",\"mean\":" << jsonNum(st.mean)
       << ",\"mad_sigma\":" << jsonNum(st.mad_sigma)
       << ",\"iqr68\":" << jsonNum(st.iqr68)
       << ",\"iqr68_err\":" << jsonNum(st.iqr68_err)
       << ",\"rms_raw\":" << jsonNum(st.rms_raw)
       << ",\"rms_trim10\":" << jsonNum(st.rms_trim10)
       << ",\"rms_trim50\":" << jsonNum(st.rms_trim50)
       << ",\"q68\":" << jsonNum(st.q68)
       << ",\"q90\":" << jsonNum(st.q90)
       << ",\"q95\":" << jsonNum(st.q95)
       << ",\"q99\":" << jsonNum(st.q99)
       << ",\"q995\":" << jsonNum(st.q995)
       << ",\"r_3sigma\":" << jsonNum(st.r_3sigma)
       << ",\"r_5sigma\":" << jsonNum(st.r_5sigma)
       << ",\"skewness_raw\":" << jsonNum(st.skew_raw)
       << ",\"skewness_trim10\":" << jsonNum(st.skew_trim10)
       << ",\"skewness_q995\":" << jsonNum(st.skew_q995)
       << ",\"excess_kurtosis_raw\":" << jsonNum(st.kurt_raw)
       << ",\"excess_kurtosis_trim10\":" << jsonNum(st.kurt_trim10)
       << ",\"excess_kurtosis_q995\":" << jsonNum(st.kurt_q995)
       << ",\"gaussian_core\":{\"mu\":" << jsonNum(st.core_mu)
       << ",\"sigma\":" << jsonNum(st.core_sigma)
       << ",\"n_in_core\":" << st.core_n << "}";
    if (with_hist_and_qq) {
        os << ",\"qq\":{\"z_theo\":[";
        for (std::size_t i = 0; i < kQQZGrid.size(); ++i) {
            if (i) os << ",";
            os << jsonNum(kQQZGrid[i]);
        }
        os << "],\"z_emp_iqr\":[";
        for (std::size_t i = 0; i < st.qq_z_emp_iqr.size(); ++i) {
            if (i) os << ",";
            os << jsonNum(st.qq_z_emp_iqr[i]);
        }
        os << "],\"z_emp_core\":[";
        for (std::size_t i = 0; i < st.qq_z_emp_core.size(); ++i) {
            if (i) os << ",";
            os << jsonNum(st.qq_z_emp_core[i]);
        }
        os << "]}";

        os << ",\"hist\":{\"xmin\":" << jsonNum(st.hist_xmin)
           << ",\"xmax\":" << jsonNum(st.hist_xmax)
           << ",\"nbins\":" << st.hist_nbins
           << ",\"underflow\":" << st.hist_underflow
           << ",\"overflow\":" << st.hist_overflow
           << ",\"counts\":[";
        for (std::size_t i = 0; i < st.hist_counts.size(); ++i) {
            if (i) os << ",";
            os << st.hist_counts[i];
        }
        os << "]}";
    }
    os << "}";
}

void writeCoverageArray(std::ostream& os, const std::vector<double>& sorted_vals,
                        const std::vector<double>& candidates, double inflation) {
    os << "[";
    double mult = std::sqrt(inflation);
    std::size_t n = sorted_vals.size();
    for (std::size_t i = 0; i < candidates.size(); ++i) {
        if (i) os << ",";
        double sig = candidates[i];
        double sig_eff = mult * sig;
        double f1 = 0.0, f2 = 0.0, f3 = 0.0;
        if (n > 0) {
            auto countWithin = [&](double w) -> double {
                auto lo = std::lower_bound(sorted_vals.begin(), sorted_vals.end(), -w);
                auto hi = std::upper_bound(sorted_vals.begin(), sorted_vals.end(), w);
                return static_cast<double>(hi - lo) / static_cast<double>(n);
            };
            f1 = countWithin(1.0 * sig_eff);
            f2 = countWithin(2.0 * sig_eff);
            f3 = countWithin(3.0 * sig_eff);
        }
        os << "{\"sigma\":" << jsonNum(sig)
           << ",\"sigma_eff\":" << jsonNum(sig_eff)
           << ",\"n\":" << n
           << ",\"frac_1sigma_eff\":" << jsonNum(f1)
           << ",\"frac_2sigma_eff\":" << jsonNum(f2)
           << ",\"frac_3sigma_eff\":" << jsonNum(f3) << "}";
    }
    os << "]";
}

void processFile(const std::string& path, ThreadData& td, std::atomic<bool>& has_fatal,
                 std::string& fatal_msg) {
    TFile f(path.c_str(), "READ");
    if (f.IsZombie() || !f.IsOpen()) {
        if (!has_fatal.exchange(true)) {
            fatal_msg = "Failed to open ROOT file: " + path;
        }
        return;
    }

    TTree* seeds_tree = dynamic_cast<TTree*>(f.Get("seeds"));
    if (!seeds_tree) {
        if (!has_fatal.exchange(true)) {
            fatal_msg = "Missing TTree(\"seeds\") in: " + path;
        }
        return;
    }

    // Optional meta tree for exact processed event counts
    int meta_dsid = -1;
    Long64_t meta_events = 0;
    bool has_meta = false;
    if (TTree* meta_tree = dynamic_cast<TTree*>(f.Get("meta"))) {
        if (meta_tree->GetEntries() > 0) {
            TTreeReader mr(meta_tree);
            TTreeReaderValue<Int_t> m_dsid(mr, "dsid");
            TTreeReaderValue<Long64_t> m_ev(mr, "n_events_processed");
            if (mr.Next()) {
                meta_dsid = *m_dsid;
                meta_events = *m_ev;
                has_meta = true;
            }
        }
    }

    TTreeReader reader(seeds_tree);
    TTreeReaderValue<Int_t> b_dsid(reader, "dsid");
    TTreeReaderValue<Int_t> b_truth_class(reader, "truth_class");
    TTreeReaderValue<Int_t> b_n_segments(reader, "n_segments");
    TTreeReaderValue<Double_t> b_seed_loc0(reader, "seed_loc0");
    TTreeReaderValue<Double_t> b_seed_loc1(reader, "seed_loc1");
    TTreeReaderValue<Double_t> b_seed_phi(reader, "seed_phi");
    TTreeReaderValue<Double_t> b_seed_theta(reader, "seed_theta");
    TTreeReaderValue<Double_t> b_seed_qop(reader, "seed_qop");
    TTreeReaderValue<Double_t> b_seed_p(reader, "seed_p");
    TTreeReaderValue<Double_t> b_purity(reader, "purity");
    TTreeReaderValue<Int_t> b_has_ext(reader, "has_ext_truth");
    TTreeReaderValue<Int_t> b_has_st1(reader, "has_st1_truth");
    TTreeReaderValue<Int_t> b_matched(reader, "truth_matched");
    TTreeReaderValue<Int_t> b_truth_charge(reader, "truth_charge");
    TTreeReaderValue<Double_t> b_truth_p(reader, "truth_p");
    TTreeReaderValue<Double_t> b_ext_loc0(reader, "ext_loc0");
    TTreeReaderValue<Double_t> b_ext_loc1(reader, "ext_loc1");
    TTreeReaderValue<Double_t> b_ext_phi(reader, "ext_phi");
    TTreeReaderValue<Double_t> b_ext_theta(reader, "ext_theta");
    TTreeReaderValue<Double_t> b_ext_qop(reader, "ext_qop");
    TTreeReaderValue<Double_t> b_st1_loc0(reader, "st1_loc0");
    TTreeReaderValue<Double_t> b_st1_loc1(reader, "st1_loc1");
    TTreeReaderValue<Double_t> b_st1_phi(reader, "st1_phi");
    TTreeReaderValue<Double_t> b_st1_theta(reader, "st1_theta");
    TTreeReaderValue<Double_t> b_st1_qop(reader, "st1_qop");
    TTreeReaderValue<Int_t> b_is_edge(reader, "is_edge");

    td.n_shards += 1;
    int file_dsid = meta_dsid;
    int file_truth_class = -1;

    while (reader.Next()) {
        int dsid = *b_dsid;
        int tclass = *b_truth_class;
        if (file_dsid < 0) file_dsid = dsid;
        if (file_truth_class < 0) file_truth_class = tclass;

        auto& dc = td.per_dsid[dsid];
        if (dc.truth_class < 0) dc.truth_class = tclass;
        dc.n_seeds += 1;
        td.n_seeds_total += 1;

        int matched = *b_matched;
        if (matched != 1) {
            dc.n_unmatched += 1;
            td.n_seeds_unmatched += 1;
            continue;
        }

        dc.n_matched += 1;
        td.n_seeds_matched += 1;

        int nseg = *b_n_segments;
        double pur = *b_purity;
        bool is_pure_3st = (nseg == 3 && pur >= 0.999);
        bool is_high_3st = (nseg == 3 && pur >= 0.70);
        bool is_impure_3st = (nseg == 3 && pur < 0.70);
        bool is_2st = (nseg == 2);

        if (is_pure_3st) dc.n_pure_3st += 1;
        if (is_2st) dc.n_2st += 1;

        int grp = dsidToGroup(dsid);
        if (grp < 0) continue;

        double true_phi = (tclass == 0) ? *b_ext_phi : *b_st1_phi;
        double true_theta = (tclass == 0) ? *b_ext_theta : *b_st1_theta;
        double true_loc0 = (tclass == 0) ? *b_ext_loc0 : *b_st1_loc0;
        double true_loc1 = (tclass == 0) ? *b_ext_loc1 : *b_st1_loc1;
        double true_qop = (tclass == 0) ? *b_ext_qop : *b_st1_qop;

        std::array<double, kNParams> res = {
            wrapPhi(*b_seed_phi - true_phi),
            *b_seed_theta - true_theta,
            *b_seed_loc0 - true_loc0,
            *b_seed_loc1 - true_loc1,
            *b_seed_qop - true_qop
        };

        if (!std::isfinite(res[0]) || !std::isfinite(res[1])) {
            td.n_seeds_invalid_residual += 1;
        }

        std::array<bool, kNSlices> slice_flags = {
            is_pure_3st, is_high_3st, is_impure_3st, is_2st, true
        };
        for (int s = 0; s < kNSlices; ++s) {
            if (!slice_flags[s]) continue;
            for (int p = 0; p < kNParams; ++p) {
                td.strata[grp][s][p].add(res[p]);
            }
        }

        double tp = *b_truth_p;
        int pbin = findPBin(tp);
        if (pbin >= 0) {
            if (is_pure_3st) {
                for (int p = 0; p < kNParams; ++p) {
                    td.p_dep[grp][0][p][pbin].add(res[p], tp);
                }
                int q = *b_truth_charge;
                if (q > 0) {
                    td.charge_dphi[grp][0][pbin].add(res[0], tp);
                } else if (q < 0) {
                    td.charge_dphi[grp][1][pbin].add(res[0], tp);
                }
            }
            if (is_2st) {
                for (int p = 0; p < kNParams; ++p) {
                    td.p_dep[grp][1][p][pbin].add(res[p], tp);
                }
            }
        }

        if (is_pure_3st) {
            int edge = *b_is_edge;
            if (edge == 0 || edge == 1) {
                for (int p = 0; p < kNParams; ++p) {
                    td.region_pooled[grp][edge][p].add(res[p]);
                }
                if (pbin >= 0) {
                    td.region_pbin[grp][edge][0][pbin].add(res[0], tp);
                    td.region_pbin[grp][edge][1][pbin].add(res[1], tp);
                }
            }
        }

        // Truth-reference closure & contrast
        if (is_pure_3st && *b_has_ext == 1 && *b_has_st1 == 1) {
            if ((dsid == 110038 || dsid == 110051) && std::isfinite(tp) && tp > 500.0 &&
                std::isfinite(*b_seed_p) && std::abs(*b_seed_p / tp - 1.0) < 0.25) {
                td.classA_closure[0].add(wrapPhi(*b_ext_phi - *b_st1_phi));
                td.classA_closure[1].add(*b_ext_theta - *b_st1_theta);
                td.classA_closure[2].add(*b_ext_loc0 - *b_st1_loc0);
                td.classA_closure[3].add(*b_ext_loc1 - *b_st1_loc1);
            }
            if (dsid == 210010 || dsid == 100047 || dsid == 100048) {
                int cg = (dsid == 210010) ? 0 : 1;
                td.classB_contrast[cg][0].add(wrapPhi(*b_seed_phi - *b_st1_phi));
                td.classB_contrast[cg][1].add(wrapPhi(*b_seed_phi - *b_ext_phi));
                td.classB_contrast[cg][2].add(*b_seed_theta - *b_st1_theta);
                td.classB_contrast[cg][3].add(*b_seed_theta - *b_ext_theta);
            }
        }
    }

    if (file_dsid >= 0) {
        auto& dc = td.per_dsid[file_dsid];
        dc.n_shards += 1;
        if (has_meta) {
            dc.n_events += static_cast<std::uint64_t>(meta_events);
            td.n_events_total += static_cast<std::uint64_t>(meta_events);
        }
    }
}

void printUsage(const char* prog) {
    std::cerr << "Usage: " << prog
              << " --input-dir <dir> --out-json <raw_agg.json> --out-samples <samples.bin>"
              << " [--threads 16] [--suffix _seeds.root]\n";
}

}  // namespace

int main(int argc, char** argv) {
    std::string input_dir;
    std::string out_json;
    std::string out_samples;
    std::string suffix = "_seeds.root";
    int n_threads = 16;

    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--input-dir" && i + 1 < argc) {
            input_dir = argv[++i];
        } else if (arg == "--out-json" && i + 1 < argc) {
            out_json = argv[++i];
        } else if (arg == "--out-samples" && i + 1 < argc) {
            out_samples = argv[++i];
        } else if (arg == "--threads" && i + 1 < argc) {
            n_threads = std::max(1, std::atoi(argv[++i]));
        } else if (arg == "--suffix" && i + 1 < argc) {
            suffix = argv[++i];
        } else {
            printUsage(argv[0]);
            return 1;
        }
    }

    if (input_dir.empty() || out_json.empty() || out_samples.empty()) {
        printUsage(argv[0]);
        return 1;
    }

    std::vector<std::string> files;
    for (const auto& entry : fs::recursive_directory_iterator(input_dir)) {
        if (!entry.is_regular_file()) continue;
        std::string p = entry.path().string();
        if (p.size() >= suffix.size() && p.compare(p.size() - suffix.size(), suffix.size(), suffix) == 0) {
            files.push_back(p);
        }
    }
    std::sort(files.begin(), files.end());
    if (files.empty()) {
        std::cerr << "[seed_residual_analyze] ERROR: No files ending in '" << suffix
                  << "' found under " << input_dir << "\n";
        return 1;
    }

    ROOT::EnableThreadSafety();
    int use_threads = std::min(n_threads, static_cast<int>(files.size()));
    omp_set_num_threads(use_threads);

    std::cout << "[seed_residual_analyze] Scanning " << files.size()
              << " ROOT files with " << use_threads << " OpenMP threads...\n";

    std::vector<ThreadData> tdata(use_threads);
    std::atomic<bool> has_fatal{false};
    std::string fatal_msg;

#pragma omp parallel for schedule(dynamic, 1)
    for (std::size_t i = 0; i < files.size(); ++i) {
        if (has_fatal.load(std::memory_order_relaxed)) continue;
        int tid = omp_get_thread_num();
        processFile(files[i], tdata[tid], has_fatal, fatal_msg);
    }

    if (has_fatal.load()) {
        std::cerr << "[seed_residual_analyze] FATAL: " << fatal_msg << "\n";
        return 2;
    }

    ThreadData merged;
    for (int t = 0; t < use_threads; ++t) {
        merged.mergeFrom(tdata[t]);
    }

    std::cout << "[seed_residual_analyze] Merged " << merged.n_seeds_total
              << " total seeds (" << merged.n_seeds_matched << " matched, "
              << merged.n_seeds_unmatched << " unmatched). Computing exact stats...\n";

    std::vector<ExportRecord> exports;

    // Ensure output parent dirs exist
    fs::create_directories(fs::path(out_json).parent_path());
    fs::create_directories(fs::path(out_samples).parent_path());

    std::ofstream jos(out_json);
    if (!jos) {
        std::cerr << "[seed_residual_analyze] ERROR: Cannot open " << out_json << "\n";
        return 3;
    }

    jos << "{\n";
    jos << "\"input_summary\":{";
    jos << "\"n_shards\":" << merged.n_shards
        << ",\"n_events_total\":" << merged.n_events_total
        << ",\"n_seeds_total\":" << merged.n_seeds_total
        << ",\"n_seeds_matched\":" << merged.n_seeds_matched
        << ",\"n_seeds_unmatched\":" << merged.n_seeds_unmatched
        << ",\"n_seeds_invalid_residual\":" << merged.n_seeds_invalid_residual
        << ",\"per_dsid\":{";
    bool first_dsid = true;
    for (const auto& kv : merged.per_dsid) {
        if (!first_dsid) jos << ",";
        first_dsid = false;
        const auto& dc = kv.second;
        jos << "\"" << kv.first << "\":{"
            << "\"truth_class\":\"" << (dc.truth_class == 0 ? "A_ext" : "B_st1") << "\""
            << ",\"n_shards\":" << dc.n_shards
            << ",\"n_events\":" << dc.n_events
            << ",\"n_seeds\":" << dc.n_seeds
            << ",\"n_matched\":" << dc.n_matched
            << ",\"n_unmatched\":" << dc.n_unmatched
            << ",\"n_pure_3st\":" << dc.n_pure_3st
            << ",\"n_2st\":" << dc.n_2st << "}";
    }
    jos << "}},\n";

    // Strata
    jos << "\"strata\":{\n";
    for (int g = 0; g < kNGroups; ++g) {
        if (g) jos << ",\n";
        jos << "\"" << kGroupNames[g] << "\":{";
        for (int s = 0; s < kNSlices; ++s) {
            if (s) jos << ",";
            jos << "\"" << kSliceNames[s] << "\":{";
            for (int p = 0; p < kNParams; ++p) {
                if (p) jos << ",";
                auto& bucket = merged.strata[g][s][p];
                ComputedStats st = computeFullStats(bucket, kParamSpecs[p], true);
                std::string key = "strata|" + kGroupNames[g] + "|" + kSliceNames[s] + "|" + kParamSpecs[p].name;
                appendExportSample(exports, key, bucket.vals);
                jos << "\"" << kParamSpecs[p].name << "\":";
                writeStatsJson(jos, st, true);
            }
            jos << "}";
        }
        jos << "}";
    }
    jos << "\n},\n";

    // Momentum dependence (pure_3st and 2st)
    const std::array<std::string, 2> pdep_slices = {"pure_3st", "2st"};
    jos << "\"momentum_dependence\":{\n";
    for (int g = 0; g < kNGroups; ++g) {
        if (g) jos << ",\n";
        jos << "\"" << kGroupNames[g] << "\":{";
        for (int s = 0; s < 2; ++s) {
            if (s) jos << ",";
            jos << "\"" << pdep_slices[s] << "\":{";
            for (int p = 0; p < kNParams; ++p) {
                if (p) jos << ",";
                jos << "\"" << kParamSpecs[p].name << "\":{\"bins\":[";
                for (int b = 0; b < kNPBins; ++b) {
                    if (b) jos << ",";
                    auto& pb = merged.p_dep[g][s][p][b];
                    ComputedStats st = computeFullStats(pb.res, kParamSpecs[p], false);
                    if (s == 0 && (p == 0 || p == 1)) {
                        std::string key = "pbin|" + kGroupNames[g] + "|pure_3st|" +
                                          kParamSpecs[p].name + "|" + std::to_string(b);
                        appendExportSample(exports, key, pb.res.vals);
                    }
                    double p_med = std::numeric_limits<double>::quiet_NaN();
                    double p_mean = std::numeric_limits<double>::quiet_NaN();
                    if (!pb.p_vals.empty()) {
                        std::sort(pb.p_vals.begin(), pb.p_vals.end());
                        p_med = sortedQuantile(pb.p_vals, 0.5);
                        long double ps = 0.0L;
                        for (double pv : pb.p_vals) ps += pv;
                        p_mean = static_cast<double>(ps / static_cast<long double>(pb.p_vals.size()));
                    }
                    jos << "{\"bin_idx\":" << b
                        << ",\"label\":\"" << jsonEscape(kPLabels[b]) << "\""
                        << ",\"p_low\":" << jsonNum(kPEdges[b])
                        << ",\"p_high\":" << jsonNum(kPEdges[b + 1])
                        << ",\"n\":" << st.n
                        << ",\"p_median\":" << jsonNum(p_med)
                        << ",\"p_mean\":" << jsonNum(p_mean)
                        << ",\"median\":" << jsonNum(st.median)
                        << ",\"mad_sigma\":" << jsonNum(st.mad_sigma)
                        << ",\"iqr68\":" << jsonNum(st.iqr68)
                        << ",\"iqr68_err\":" << jsonNum(st.iqr68_err)
                        << ",\"sigma_core\":" << jsonNum(st.core_sigma)
                        << ",\"q68\":" << jsonNum(st.q68)
                        << ",\"q90\":" << jsonNum(st.q90)
                        << ",\"q95\":" << jsonNum(st.q95)
                        << ",\"q99\":" << jsonNum(st.q99)
                        << ",\"q995\":" << jsonNum(st.q995)
                        << ",\"rms_trim10\":" << jsonNum(st.rms_trim10)
                        << ",\"excess_kurtosis_q995\":" << jsonNum(st.kurt_q995)
                        << ",\"r_3sigma\":" << jsonNum(st.r_3sigma)
                        << ",\"r_5sigma\":" << jsonNum(st.r_5sigma) << "}";
                }
                jos << "]}";
            }
            jos << "}";
        }
        jos << "}";
    }
    jos << "\n},\n";

    // Charge bias vs p (pure_3st dphi)
    jos << "\"charge_bias_vs_p\":{\n";
    for (int g = 0; g < kNGroups; ++g) {
        if (g) jos << ",\n";
        jos << "\"" << kGroupNames[g] << "\":{\"pure_3st\":{\"dphi\":{";
        const std::array<std::string, 2> cnames = {"pos_bins", "neg_bins"};
        for (int c = 0; c < 2; ++c) {
            if (c) jos << ",";
            jos << "\"" << cnames[c] << "\":[";
            for (int b = 0; b < kNPBins; ++b) {
                if (b) jos << ",";
                auto& pb = merged.charge_dphi[g][c][b];
                ComputedStats st = computeFullStats(pb.res, kParamSpecs[0], false);
                double p_med = std::numeric_limits<double>::quiet_NaN();
                if (!pb.p_vals.empty()) {
                    std::sort(pb.p_vals.begin(), pb.p_vals.end());
                    p_med = sortedQuantile(pb.p_vals, 0.5);
                }
                double med_err = (st.n > 1 && std::isfinite(st.iqr68))
                                     ? (1.253314 * st.iqr68 / std::sqrt(static_cast<double>(st.n)))
                                     : std::numeric_limits<double>::quiet_NaN();
                jos << "{\"bin_idx\":" << b
                    << ",\"label\":\"" << jsonEscape(kPLabels[b]) << "\""
                    << ",\"n\":" << st.n
                    << ",\"p_median\":" << jsonNum(p_med)
                    << ",\"median\":" << jsonNum(st.median)
                    << ",\"median_err\":" << jsonNum(med_err)
                    << ",\"iqr68\":" << jsonNum(st.iqr68) << "}";
            }
            jos << "]";
        }
        jos << "}}}";
    }
    jos << "\n},\n";

    // Region split (central vs edge, pure_3st)
    jos << "\"region_split\":{\n";
    const std::array<std::string, 2> rnames = {"central", "edge"};
    for (int g = 0; g < kNGroups; ++g) {
        if (g) jos << ",\n";
        jos << "\"" << kGroupNames[g] << "\":{\"pure_3st\":{";
        for (int r = 0; r < 2; ++r) {
            if (r) jos << ",";
            jos << "\"" << rnames[r] << "\":{";
            for (int p = 0; p < kNParams; ++p) {
                if (p) jos << ",";
                ComputedStats st = computeFullStats(merged.region_pooled[g][r][p], kParamSpecs[p], false);
                jos << "\"" << kParamSpecs[p].name << "\":{\"summary\":";
                writeStatsJson(jos, st, false);
                if (p < 2) {
                    jos << ",\"p_bins\":[";
                    for (int b = 0; b < kNPBins; ++b) {
                        if (b) jos << ",";
                        auto& pb = merged.region_pbin[g][r][p][b];
                        ComputedStats bst = computeFullStats(pb.res, kParamSpecs[p], false);
                        double p_med = std::numeric_limits<double>::quiet_NaN();
                        if (!pb.p_vals.empty()) {
                            std::sort(pb.p_vals.begin(), pb.p_vals.end());
                            p_med = sortedQuantile(pb.p_vals, 0.5);
                        }
                        jos << "{\"bin_idx\":" << b
                            << ",\"label\":\"" << jsonEscape(kPLabels[b]) << "\""
                            << ",\"n\":" << bst.n
                            << ",\"p_median\":" << jsonNum(p_med)
                            << ",\"median\":" << jsonNum(bst.median)
                            << ",\"iqr68\":" << jsonNum(bst.iqr68)
                            << ",\"iqr68_err\":" << jsonNum(bst.iqr68_err)
                            << ",\"q95\":" << jsonNum(bst.q95) << "}";
                    }
                    jos << "]";
                }
                jos << "}";
            }
            jos << "}";
        }
        jos << "}}";
    }
    jos << "\n},\n";

    // Truth-reference closure & upstream MCS contrast
    jos << "\"truth_ref_closure\":{\n";
    jos << "\"classA_ext_minus_st1_highp_nonbrems\":{"
        << "\"selection\":\"dsid in {110038, 110051}, pure_3st, has_ext_truth==1, has_st1_truth==1, truth_p>500 GeV, |seed_p/truth_p - 1|<0.25\"";
    for (int k = 0; k < 4; ++k) {
        ComputedStats st = computeFullStats(merged.classA_closure[k], kParamSpecs[k], true);
        std::string key = std::string("closure|classA|") + kParamSpecs[k].name;
        appendExportSample(exports, key, merged.classA_closure[k].vals);
        jos << ",\"" << kParamSpecs[k].name << "\":";
        writeStatsJson(jos, st, true);
    }
    jos << "},\n";

    jos << "\"classB_upstream_mcs_contrast\":{"
        << "\"selection\":\"dsid in {210010, 100047, 100048}, pure_3st, has_ext_truth==1, has_st1_truth==1\""
        << ",\"per_group\":{";
    const std::array<std::string, 2> cb_groups = {"210010", "100047+100048"};
    const std::array<std::string, 4> cb_keys = {"dphi_st1", "dphi_ext", "dtheta_st1", "dtheta_ext"};
    const std::array<int, 4> cb_param_idx = {0, 0, 1, 1};
    for (int cg = 0; cg < 2; ++cg) {
        if (cg) jos << ",";
        jos << "\"" << cb_groups[cg] << "\":{";
        for (int k = 0; k < 4; ++k) {
            if (k) jos << ",";
            ComputedStats st = computeFullStats(merged.classB_contrast[cg][k], kParamSpecs[cb_param_idx[k]], true);
            jos << "\"" << cb_keys[k] << "\":";
            writeStatsJson(jos, st, true);
        }
        jos << "}";
    }
    jos << "}}\n},\n";

    // Exact CKF candidate coverage fractions computed directly over 100% of sorted populations
    auto buildMergedVec = [](const std::vector<const std::vector<double>*>& vecs) {
        std::vector<double> out;
        std::size_t tot = 0;
        for (const auto* vp : vecs) tot += vp->size();
        out.reserve(tot);
        for (const auto* vp : vecs) out.insert(out.end(), vp->begin(), vp->end());
        std::sort(out.begin(), out.end());
        return out;
    };

    auto phi_210010_ge50 = buildMergedVec({
        &merged.p_dep[0][0][0][2].res.vals, &merged.p_dep[0][0][0][3].res.vals,
        &merged.p_dep[0][0][0][4].res.vals, &merged.p_dep[0][0][0][5].res.vals,
        &merged.p_dep[0][0][0][6].res.vals, &merged.p_dep[0][0][0][7].res.vals});
    auto phi_100047_ge50 = buildMergedVec({
        &merged.p_dep[1][0][0][2].res.vals, &merged.p_dep[1][0][0][3].res.vals,
        &merged.p_dep[1][0][0][4].res.vals, &merged.p_dep[1][0][0][5].res.vals,
        &merged.p_dep[1][0][0][6].res.vals, &merged.p_dep[1][0][0][7].res.vals});
    auto theta_210010_ge50 = buildMergedVec({
        &merged.p_dep[0][0][1][2].res.vals, &merged.p_dep[0][0][1][3].res.vals,
        &merged.p_dep[0][0][1][4].res.vals, &merged.p_dep[0][0][1][5].res.vals,
        &merged.p_dep[0][0][1][6].res.vals, &merged.p_dep[0][0][1][7].res.vals});

    auto theta_100047_ge50 = buildMergedVec({
        &merged.p_dep[1][0][1][2].res.vals, &merged.p_dep[1][0][1][3].res.vals,
        &merged.p_dep[1][0][1][4].res.vals, &merged.p_dep[1][0][1][5].res.vals,
        &merged.p_dep[1][0][1][6].res.vals, &merged.p_dep[1][0][1][7].res.vals});

    jos << "\"ckf_coverage_exact\":{\n";
    jos << "\"phi\":{\n";
    struct CovSpec { const char* name; const std::vector<double>* vals; };
    std::vector<CovSpec> phi_cov = {
        {"100047+48_pure_3st_allp",  &merged.strata[1][0][0].vals},
        {"100047+48_pure_3st_ge50",  &phi_100047_ge50},
        {"100047+48_pure_3st_20_50", &merged.p_dep[1][0][0][1].res.vals},
        {"100047+48_pure_3st_lt20",  &merged.p_dep[1][0][0][0].res.vals},
        {"100047+48_2st_allp",       &merged.strata[1][3][0].vals},
        {"100116+17_pure_3st_allp",  &merged.strata[2][0][0].vals},
        {"210010_pure_3st_allp",     &merged.strata[0][0][0].vals},
        {"210010_pure_3st_ge50GeV",  &phi_210010_ge50},
        {"210010_pure_3st_20_50GeV", &merged.p_dep[0][0][0][1].res.vals},
        {"210010_pure_3st_lt20GeV",  &merged.p_dep[0][0][0][0].res.vals},
        {"110038_pure_3st_allp",     &merged.strata[3][0][0].vals},
        {"110033+51_pure_3st_allp",  &merged.strata[4][0][0].vals},
        {"100130_pure_3st_allp",     &merged.strata[5][0][0].vals},
        {"210010_2st_allp",          &merged.strata[0][3][0].vals}
    };
    for (std::size_t i = 0; i < phi_cov.size(); ++i) {
        if (i) jos << ",\n";
        jos << "\"" << phi_cov[i].name << "\":";
        writeCoverageArray(jos, *phi_cov[i].vals, kPhiCandidates, 100.0);
    }
    jos << "\n},\n\"theta\":{\n";
    std::vector<CovSpec> theta_cov = {
        {"100047+48_pure_3st_allp",  &merged.strata[1][0][1].vals},
        {"100047+48_pure_3st_ge50",  &theta_100047_ge50},
        {"100047+48_pure_3st_20_50", &merged.p_dep[1][0][1][1].res.vals},
        {"100047+48_2st_allp",       &merged.strata[1][3][1].vals},
        {"100116+17_pure_3st_allp",  &merged.strata[2][0][1].vals},
        {"210010_pure_3st_allp",     &merged.strata[0][0][1].vals},
        {"210010_pure_3st_ge50GeV",  &theta_210010_ge50},
        {"210010_pure_3st_20_50GeV", &merged.p_dep[0][0][1][1].res.vals},
        {"110038_pure_3st_allp",     &merged.strata[3][0][1].vals},
        {"110033+51_pure_3st_allp",  &merged.strata[4][0][1].vals},
        {"210010_2st_allp",          &merged.strata[0][3][1].vals}
    };
    for (std::size_t i = 0; i < theta_cov.size(); ++i) {
        if (i) jos << ",\n";
        jos << "\"" << theta_cov[i].name << "\":";
        writeCoverageArray(jos, *theta_cov[i].vals, kThetaCandidates, 100.0);
    }
    jos << "\n}}\n}\n";
    jos.close();

    // Write compact binary sample file for scipy.stats
    std::ofstream bos(out_samples, std::ios::binary);
    if (!bos) {
        std::cerr << "[seed_residual_analyze] ERROR: Cannot open " << out_samples << "\n";
        return 4;
    }
    const char magic[8] = {'S', '0', '9', 'S', 'A', 'M', 'P', '1'};
    bos.write(magic, 8);
    std::uint32_t n_rec = static_cast<std::uint32_t>(exports.size());
    bos.write(reinterpret_cast<const char*>(&n_rec), sizeof(n_rec));
    for (const auto& rec : exports) {
        std::uint32_t klen = static_cast<std::uint32_t>(rec.key.size());
        std::uint64_t tot_n = rec.total_n;
        std::uint32_t samp_n = static_cast<std::uint32_t>(rec.sample.size());
        bos.write(reinterpret_cast<const char*>(&klen), sizeof(klen));
        bos.write(rec.key.data(), klen);
        bos.write(reinterpret_cast<const char*>(&tot_n), sizeof(tot_n));
        bos.write(reinterpret_cast<const char*>(&samp_n), sizeof(samp_n));
        bos.write(reinterpret_cast<const char*>(rec.sample.data()),
                  static_cast<std::streamsize>(samp_n * sizeof(double)));
    }
    bos.close();

    std::cout << "[seed_residual_analyze] Wrote " << out_json << " and "
              << out_samples << " (" << exports.size() << " sample records). DONE.\n";
    return 0;
}
