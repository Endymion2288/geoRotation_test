#!/usr/bin/env python3
"""Stage 09 Phase 2: Formal Normality, Non-Gaussianity & Parameter-Derivation Engine.

Consumes the C++17 OpenMP aggregator outputs (phase2_raw_agg.json + phase2_samples.bin)
and produces the frozen Stage 09 Phase 2 master JSON (seed_residuals_summary.json)
and tidy CSV archive (seed_distributions/*.csv) matching stage09_seed_schema.md.

Coordinate frame: rotated ACTS (x_A = z_F, y_A = y_F, z_A = -x_F)
Reference surface: FaserActs::makeTargetPlaneSurface(targetZPosition, rotated=true)
Residual sign: seed - truth
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import struct
from pathlib import Path
from typing import Any

import numpy as np
from scipy import optimize, special, stats

SCHEMA_VERSION = "stage09_seed_phase2_v1"
MAD_TO_SIGMA = 1.482602218505602
TRUNC_2SIGMA_CORR = 0.8796256610342398
GAUSS_3SIGMA_TAIL = float(special.erfc(3.0 / math.sqrt(2.0)))
GAUSS_5SIGMA_TAIL = float(special.erfc(5.0 / math.sqrt(2.0)))

DATASET_GROUPS = [
    "210010",
    "100047+100048",
    "100116+100117",
    "110038",
    "110033+110051",
    "100130",
]
SLICES = ["pure_3st", "high_purity_3st", "impure_3st", "2st", "all_matched"]
P_BINS_GEV = [0.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 1.0e9]
P_BIN_LABELS = ["<20", "20-50", "50-100", "100-200", "200-500", "500-1000", "1000-2000", ">2000"]
QQ_Z_GRID = [round(0.25 * i, 2) for i in range(-18, 19)]

PARAM_DEFINITIONS: dict[str, dict[str, Any]] = {
    "dphi": {
        "unit": "rad",
        "plot_unit": "mrad",
        "scale_to_plot": 1e3,
        "ckf_sigma_current": 3.3e-2,
        "ckf_inflation": 100.0,
        "hist_min": -0.010,
        "hist_max": 0.010,
        "hist_nbins": 400,
    },
    "dtheta": {
        "unit": "rad",
        "plot_unit": "mrad",
        "scale_to_plot": 1e3,
        "ckf_sigma_current": 2.9e-4,
        "ckf_inflation": 100.0,
        "hist_min": -0.010,
        "hist_max": 0.010,
        "hist_nbins": 400,
    },
    "dloc0": {
        "unit": "mm",
        "plot_unit": "mm",
        "scale_to_plot": 1.0,
        "ckf_sigma_current": 1.9e-2,
        "ckf_inflation": 100.0,
        "hist_min": -1.0,
        "hist_max": 1.0,
        "hist_nbins": 400,
    },
    "dloc1": {
        "unit": "mm",
        "plot_unit": "mm",
        "scale_to_plot": 1.0,
        "ckf_sigma_current": 9.0e-1,
        "ckf_inflation": 100.0,
        "hist_min": -10.0,
        "hist_max": 10.0,
        "hist_nbins": 400,
    },
    "dqop": {
        "unit": "GeV^-1",
        "plot_unit": "GeV^-1",
        "scale_to_plot": 1.0,
        "ckf_sigma_current": 1.0e-4,
        "ckf_inflation": 1000.0,
        "hist_min": -0.05,
        "hist_max": 0.05,
        "hist_nbins": 400,
    },
}


def sanitize_json(obj: Any) -> Any:
    """Recursively replace non-finite floats with None for strict RFC 8259 JSON."""
    if isinstance(obj, dict):
        return {k: sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_json(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return v if math.isfinite(v) else None
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    return obj


def load_samples_bin(path: Path) -> dict[str, tuple[int, np.ndarray]]:
    """Read compact S09SAMP1 binary sample archive written by seed_residual_analyze."""
    records: dict[str, tuple[int, np.ndarray]] = {}
    with path.open("rb") as fh:
        magic = fh.read(8)
        if magic != b"S09SAMP1":
            raise ValueError(f"Invalid magic in {path}: {magic!r}")
        (n_rec,) = struct.unpack("<I", fh.read(4))
        for _ in range(n_rec):
            (klen,) = struct.unpack("<I", fh.read(4))
            key = fh.read(klen).decode("ascii")
            total_n, samp_n = struct.unpack("<QI", fh.read(12))
            buf = fh.read(samp_n * 8)
            arr = np.frombuffer(buf, dtype="<f8").copy()
            records[key] = (int(total_n), arr)
    return records


def fit_gaussian_core(x: np.ndarray) -> dict[str, Any]:
    """Iterative +-2 sigma truncated Gaussian core fit with exact truncation correction."""
    x = np.asarray(x, dtype=np.float64)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 5:
        return {"mu": None, "sigma": None, "n_in_core": 0}
    med = float(np.median(x))
    mad = MAD_TO_SIGMA * float(np.median(np.abs(x - med)))
    q16, q84 = np.quantile(x, [0.15865525393145707, 0.8413447460685429])
    iqr68 = 0.5 * float(q84 - q16)
    mu = med
    sig = mad if mad > 0.0 else iqr68
    in_core = 0
    if sig <= 0.0:
        return {"mu": mu, "sigma": 0.0, "n_in_core": n}
    for _ in range(10):
        mask = (x >= mu - 2.0 * sig) & (x <= mu + 2.0 * sig)
        cnt = int(np.sum(mask))
        if cnt < 5:
            break
        sub = x[mask]
        new_mu = float(np.mean(sub))
        new_sig = float(np.std(sub, ddof=0)) / TRUNC_2SIGMA_CORR
        in_core = cnt
        if new_sig <= 0.0:
            break
        converged = abs(new_mu - mu) < 1e-6 * sig and abs(new_sig - sig) < 1e-5 * sig
        mu, sig = new_mu, new_sig
        if converged:
            break
    return {"mu": mu, "sigma": sig, "n_in_core": in_core}


def compute_basic_stats(x: np.ndarray) -> dict[str, Any]:
    """Standalone exact non-parametric & tail metrics (used by tests & cross-checks)."""
    x = np.asarray(x, dtype=np.float64)
    x = x[np.isfinite(x)]
    n = len(x)
    if n == 0:
        return {"n": 0}
    med = float(np.median(x))
    mean = float(np.mean(x))
    mad_sig = MAD_TO_SIGMA * float(np.median(np.abs(x - med)))
    q16, q84 = np.quantile(x, [0.15865525393145707, 0.8413447460685429])
    iqr68 = 0.5 * float(q84 - q16)
    abs_x = np.abs(x)
    q68, q90, q95, q99, q995 = [
        float(v) for v in np.quantile(abs_x, [0.6826894921370859, 0.90, 0.95, 0.99, 0.995])
    ]
    core = fit_gaussian_core(x)
    ref_sig = core["sigma"] if (core["sigma"] and core["sigma"] > 0.0) else iqr68
    if ref_sig > 0.0:
        r_3sigma = float(np.mean(np.abs(x - med) > 3.0 * ref_sig)) / GAUSS_3SIGMA_TAIL
        r_5sigma = float(np.mean(np.abs(x - med) > 5.0 * ref_sig)) / GAUSS_5SIGMA_TAIL
    else:
        r_3sigma = None
        r_5sigma = None
    rms_raw = float(np.std(x, ddof=0))
    skew_raw = float(stats.skew(x, bias=True)) if n >= 4 and rms_raw > 0 else None
    kurt_raw = float(stats.kurtosis(x, fisher=True, bias=True)) if n >= 4 and rms_raw > 0 else None
    return {
        "n": n,
        "median": med,
        "mean": mean,
        "mad_sigma": mad_sig,
        "iqr68": iqr68,
        "rms_raw": rms_raw,
        "q68": q68,
        "q90": q90,
        "q95": q95,
        "q99": q99,
        "q995": q995,
        "r_3sigma": r_3sigma,
        "r_5sigma": r_5sigma,
        "skewness_raw": skew_raw,
        "excess_kurtosis_raw": kurt_raw,
        "gaussian_core": core,
    }


def fit_gaussian_full(x: np.ndarray) -> dict[str, Any]:
    """MLE single Gaussian fit with exact logL, AIC, BIC."""
    n = len(x)
    if n < 5:
        return {"mu": None, "sigma": None, "logL": None, "aic": None, "bic": None}
    mu = float(np.mean(x))
    sigma = float(np.std(x, ddof=0))
    if sigma <= 0.0:
        return {"mu": mu, "sigma": 0.0, "logL": None, "aic": None, "bic": None}
    logL = float(-0.5 * n * (math.log(2.0 * math.pi) + 2.0 * math.log(sigma) + 1.0))
    aic = 4.0 - 2.0 * logL
    bic = 2.0 * math.log(n) - 2.0 * logL
    return {"mu": mu, "sigma": sigma, "logL": logL, "aic": aic, "bic": bic}


def fit_student_t(x: np.ndarray, gauss_bic: float | None = None) -> dict[str, Any]:
    """Fast, numerically guarded Student-t MLE using direct L-BFGS-B in standardized coords."""
    n = len(x)
    if n < 10:
        return {
            "df": None,
            "loc": None,
            "scale": None,
            "logL": None,
            "aic": None,
            "bic": None,
            "delta_bic_vs_gauss": None,
        }
    med = float(np.median(x))
    q16, q84 = np.quantile(x, [0.15865525393145707, 0.8413447460685429])
    s0 = 0.5 * float(q84 - q16)
    if s0 <= 0.0:
        s0 = float(np.std(x, ddof=0))
    if s0 <= 0.0:
        return {
            "df": None,
            "loc": med,
            "scale": 0.0,
            "logL": None,
            "aic": None,
            "bic": None,
            "delta_bic_vs_gauss": None,
        }

    # Standardize to O(1) for rock-solid convergence across micro-radian scales
    z = (x - med) / s0
    log_s0 = math.log(s0)

    def neg_log_lik(params: np.ndarray) -> float:
        log_df, loc_z, log_sc_z = params
        df = math.exp(log_df)
        sc = math.exp(log_sc_z)
        u = (z - loc_z) / sc
        # Exact Student-t log-pdf in standardized units
        c = (
            special.gammaln(0.5 * (df + 1.0))
            - special.gammaln(0.5 * df)
            - 0.5 * math.log(df * math.pi)
            - log_sc_z
        )
        ll = n * c - 0.5 * (df + 1.0) * float(np.sum(np.log1p((u * u) / df)))
        return -ll

    # Bounds: df in [0.5, 5000], loc_z in [-5, 5], scale_z in [0.05, 20]
    bounds = [(math.log(0.5), math.log(5000.0)), (-5.0, 5.0), (math.log(0.05), math.log(20.0))]
    best_res = None
    for df_init in (2.5, 10.0, 100.0):
        x0 = np.array([math.log(df_init), 0.0, 0.0], dtype=np.float64)
        res = optimize.minimize(neg_log_lik, x0, method="L-BFGS-B", bounds=bounds)
        if best_res is None or (math.isfinite(res.fun) and res.fun < best_res.fun):
            best_res = res

    if best_res is None or not math.isfinite(best_res.fun):
        return {
            "df": None,
            "loc": None,
            "scale": None,
            "logL": None,
            "aic": None,
            "bic": None,
            "delta_bic_vs_gauss": None,
        }

    df = math.exp(float(best_res.x[0]))
    loc = med + s0 * float(best_res.x[1])
    scale = s0 * math.exp(float(best_res.x[2]))
    # Convert standardized logL back to original coordinate density: -n * log(s0)
    logL = float(-best_res.fun) - n * log_s0
    aic = 6.0 - 2.0 * logL
    bic = 3.0 * math.log(n) - 2.0 * logL
    delta_bic = (bic - gauss_bic) if gauss_bic is not None else None
    return {
        "df": df,
        "loc": loc,
        "scale": scale,
        "logL": logL,
        "aic": aic,
        "bic": bic,
        "delta_bic_vs_gauss": delta_bic,
    }


def fit_gmm2(
    x: np.ndarray,
    gauss_bic: float | None = None,
    max_iter: int = 200,
    tol: float = 1e-7,
) -> dict[str, Any]:
    """Deterministic 2-component 1D Gaussian Mixture EM ordered by sigma1 <= sigma2."""
    n = len(x)
    if n < 20:
        return {
            "w": None,
            "mu1": None,
            "sigma1": None,
            "mu2": None,
            "sigma2": None,
            "logL": None,
            "aic": None,
            "bic": None,
            "delta_bic_vs_gauss": None,
        }
    med = float(np.median(x))
    q16, q84 = np.quantile(x, [0.15865525393145707, 0.8413447460685429])
    s0 = 0.5 * float(q84 - q16)
    if s0 <= 0.0:
        s0 = float(np.std(x, ddof=0))
    if s0 <= 0.0:
        return {
            "w": None,
            "mu1": None,
            "sigma1": None,
            "mu2": None,
            "sigma2": None,
            "logL": None,
            "aic": None,
            "bic": None,
            "delta_bic_vs_gauss": None,
        }

    # Standardize for numerical precision
    z = (x - med) / s0
    log_s0 = math.log(s0)
    q95_z = float(np.quantile(np.abs(z), 0.95))

    w = 0.75
    mu1 = 0.0
    mu2 = 0.0
    sig1 = 0.7
    sig2 = max(2.5, q95_z / 1.5)
    min_sig = 1e-4
    prev_ll = -1e300
    log_2pi = math.log(2.0 * math.pi)

    for _ in range(max_iter):
        log_p1 = math.log(max(w, 1e-12)) - 0.5 * (log_2pi + 2.0 * math.log(sig1) + ((z - mu1) / sig1) ** 2)
        log_p2 = math.log(max(1.0 - w, 1e-12)) - 0.5 * (log_2pi + 2.0 * math.log(sig2) + ((z - mu2) / sig2) ** 2)
        m = np.maximum(log_p1, log_p2)
        log_tot = m + np.log(np.exp(log_p1 - m) + np.exp(log_p2 - m))
        ll = float(np.sum(log_tot))

        gamma1 = np.exp(log_p1 - log_tot)
        gamma2 = 1.0 - gamma1
        n1 = float(np.sum(gamma1))
        n2 = float(np.sum(gamma2))
        if n1 < 2.0 or n2 < 2.0:
            break

        w = min(max(n1 / n, 1e-4), 1.0 - 1e-4)
        mu1 = float(np.sum(gamma1 * z)) / n1
        mu2 = float(np.sum(gamma2 * z)) / n2
        v1 = float(np.sum(gamma1 * (z - mu1) ** 2)) / n1
        v2 = float(np.sum(gamma2 * (z - mu2) ** 2)) / n2
        sig1 = max(math.sqrt(max(v1, 0.0)), min_sig)
        sig2 = max(math.sqrt(max(v2, 0.0)), min_sig)

        if abs(ll - prev_ll) < tol * max(1.0, abs(ll)):
            prev_ll = ll
            break
        prev_ll = ll

    # Final exact logL
    log_p1 = math.log(max(w, 1e-12)) - 0.5 * (log_2pi + 2.0 * math.log(sig1) + ((z - mu1) / sig1) ** 2)
    log_p2 = math.log(max(1.0 - w, 1e-12)) - 0.5 * (log_2pi + 2.0 * math.log(sig2) + ((z - mu2) / sig2) ** 2)
    m = np.maximum(log_p1, log_p2)
    ll_z = float(np.sum(m + np.log(np.exp(log_p1 - m) + np.exp(log_p2 - m))))

    # Enforce sigma1 <= sigma2 (component 1 = narrow core, component 2 = wide tail)
    if sig1 > sig2:
        w = 1.0 - w
        mu1, mu2 = mu2, mu1
        sig1, sig2 = sig2, sig1

    logL = ll_z - n * log_s0
    aic = 10.0 - 2.0 * logL
    bic = 5.0 * math.log(n) - 2.0 * logL
    delta_bic = (bic - gauss_bic) if gauss_bic is not None else None
    return {
        "w": w,
        "mu1": med + s0 * mu1,
        "sigma1": s0 * sig1,
        "mu2": med + s0 * mu2,
        "sigma2": s0 * sig2,
        "logL": logL,
        "aic": aic,
        "bic": bic,
        "delta_bic_vs_gauss": delta_bic,
    }


def compute_normality_tests(
    x: np.ndarray,
    core_mu: float | None,
    core_sigma: float | None,
    median: float | None,
    iqr68: float | None,
) -> dict[str, Any]:
    """Formal Anderson-Darling, KS (core & IQR Gaussian), and D'Agostino-Pearson K^2."""
    n = len(x)
    out: dict[str, Any] = {
        "n_tested": n,
        "anderson_darling_stat": None,
        "anderson_darling_crit_1pct": 1.092,
        "ks_core_stat": None,
        "ks_core_p": None,
        "ks_iqr_stat": None,
        "ks_iqr_p": None,
        "dagostino_k2": None,
        "dagostino_p": None,
    }
    if n < 20 or float(np.std(x)) <= 0.0:
        return out

    ad = stats.anderson(x, dist="norm")
    out["anderson_darling_stat"] = float(ad.statistic)
    if len(ad.critical_values) >= 5:
        out["anderson_darling_crit_1pct"] = float(ad.critical_values[-1])

    if core_mu is not None and core_sigma is not None and core_sigma > 0.0:
        ks_c = stats.kstest(x, "norm", args=(core_mu, core_sigma))
        out["ks_core_stat"] = float(ks_c.statistic)
        out["ks_core_p"] = float(ks_c.pvalue)

    if median is not None and iqr68 is not None and iqr68 > 0.0:
        ks_i = stats.kstest(x, "norm", args=(median, iqr68))
        out["ks_iqr_stat"] = float(ks_i.statistic)
        out["ks_iqr_p"] = float(ks_i.pvalue)

    k2_stat, k2_p = stats.normaltest(x)
    out["dagostino_k2"] = float(k2_stat)
    out["dagostino_p"] = float(k2_p)
    return out


def fit_sigma_quadrature(
    p_vals: list[float],
    sig_vals: list[float],
    sig_errs: list[float],
    bin_indices: list[int],
) -> dict[str, Any]:
    """Weighted nonlinear least squares fit of sigma(p) = sqrt(a^2 + (b/p)^2)."""
    pts = [
        (p, s, e, bi)
        for p, s, e, bi in zip(p_vals, sig_vals, sig_errs, bin_indices)
        if p is not None and s is not None and e is not None
        and math.isfinite(p) and math.isfinite(s) and math.isfinite(e)
        and p > 0.0 and s > 0.0 and e > 0.0
    ]
    if len(pts) < 3:
        return {
            "model": "sqrt(a^2 + (b/p)^2)",
            "a": None,
            "a_err": None,
            "b_gev": None,
            "b_gev_err": None,
            "chi2": None,
            "ndof": 0,
            "fit_bins_used": [],
        }
    p_arr = np.array([t[0] for t in pts], dtype=np.float64)
    s_arr = np.array([t[1] for t in pts], dtype=np.float64)
    e_arr = np.array([t[2] for t in pts], dtype=np.float64)
    used = [t[3] for t in pts]

    def model(p: np.ndarray, a: float, b: float) -> np.ndarray:
        return np.sqrt(a * a + (b / p) ** 2)

    a0 = float(np.min(s_arr))
    b0 = float(max(0.0, s_arr[0] * p_arr[0]))
    try:
        popt, pcov = optimize.curve_fit(
            model,
            p_arr,
            s_arr,
            p0=[a0, b0],
            sigma=e_arr,
            absolute_sigma=True,
            bounds=([0.0, 0.0], [np.inf, np.inf]),
            maxfev=5000,
        )
        pred = model(p_arr, *popt)
        chi2 = float(np.sum(((s_arr - pred) / e_arr) ** 2))
        perr = np.sqrt(np.maximum(np.diag(pcov), 0.0))
        return {
            "model": "sqrt(a^2 + (b/p)^2)",
            "a": float(popt[0]),
            "a_err": float(perr[0]),
            "b_gev": float(popt[1]),
            "b_gev_err": float(perr[1]),
            "chi2": chi2,
            "ndof": len(pts) - 2,
            "fit_bins_used": used,
        }
    except Exception:
        return {
            "model": "sqrt(a^2 + (b/p)^2)",
            "a": None,
            "a_err": None,
            "b_gev": None,
            "b_gev_err": None,
            "chi2": None,
            "ndof": 0,
            "fit_bins_used": used,
        }


def fit_charge_bias(pos_bins: list[dict[str, Any]], neg_bins: list[dict[str, Any]]) -> dict[str, Any]:
    """Simultaneous weighted linear fit med(dphi | q, p) = c0 + q * c1_gev / p."""
    xs = []
    ys = []
    es = []
    for q_sign, bins in ((+1.0, pos_bins), (-1.0, neg_bins)):
        for b in bins:
            if b.get("n", 0) < 20:
                continue
            p = b.get("p_median")
            m = b.get("median")
            e = b.get("median_err")
            if p and m is not None and e and p > 0 and e > 0:
                xs.append(q_sign / float(p))
                ys.append(float(m))
                es.append(float(e))
    if len(xs) < 3:
        return {
            "model": "c0 + q * c1_gev / p",
            "c0": None,
            "c0_err": None,
            "c1_gev": None,
            "c1_gev_err": None,
            "chi2": None,
            "ndof": 0,
        }
    x_arr = np.array(xs, dtype=np.float64)
    y_arr = np.array(ys, dtype=np.float64)
    e_arr = np.array(es, dtype=np.float64)
    w = 1.0 / (e_arr * e_arr)
    A = np.column_stack([np.ones_like(x_arr), x_arr])
    ATW = A.T * w
    cov = np.linalg.inv(ATW @ A)
    beta = cov @ (ATW @ y_arr)
    pred = A @ beta
    chi2 = float(np.sum(((y_arr - pred) / e_arr) ** 2))
    return {
        "model": "c0 + q * c1_gev / p",
        "c0": float(beta[0]),
        "c0_err": float(math.sqrt(max(cov[0, 0], 0.0))),
        "c1_gev": float(beta[1]),
        "c1_gev_err": float(math.sqrt(max(cov[1, 1], 0.0))),
        "chi2": chi2,
        "ndof": len(xs) - 2,
    }


def analytical_reference_69() -> dict[str, Any]:
    """First-principles rotated 3-station muon seed resolution curves from #69."""
    p_grid = [10.0, 15.0, 20.0, 30.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 3000.0]
    L_mm = 1190.0
    sigma_y_st = 0.011  # mm (19 um / sqrt(3))
    sigma_x_st = 0.430  # mm (~745 um / sqrt(3))
    sig_phi_hit = math.sqrt(26.0) / (2.0 * L_mm) * sigma_y_st  # ~2.36e-5 rad
    sig_theta_hit = sigma_x_st / (math.sqrt(2.0) * L_mm)       # ~2.56e-4 rad

    # Highland MCS propagated into 3-station seed slopes (factor sqrt(1.25) = 1.118)
    # Central 2.1% X0: 1.68 MeV/p -> 1.88e-3 GeV/p
    # Edge 21.5% X0:   5.94 MeV/p -> 6.64e-3 GeV/p
    b_mcs_cent = 1.88e-3  # GeV
    b_mcs_edge = 6.64e-3  # GeV
    b_model_cent = 6.8e-3   # GeV (0.3 * 0.4737 * 0.0475)
    b_model_edge = 12.0e-3  # GeV (upper fringe-field range)

    sig_phi_cent = [math.sqrt(sig_phi_hit**2 + ((b_mcs_cent / p) ** 2) + ((b_model_cent / p) ** 2)) for p in p_grid]
    sig_phi_edge = [math.sqrt(sig_phi_hit**2 + ((b_mcs_edge / p) ** 2) + ((b_model_edge / p) ** 2)) for p in p_grid]
    sig_th_cent = [math.sqrt(sig_theta_hit**2 + (b_mcs_cent / p) ** 2) for p in p_grid]
    sig_th_edge = [math.sqrt(sig_theta_hit**2 + (b_mcs_edge / p) ** 2) for p in p_grid]

    return {
        "p_grid_gev": p_grid,
        "sigma_phi_hit_rad": sig_phi_hit,
        "sigma_theta_hit_rad": sig_theta_hit,
        "sigma_phi_central_rad": sig_phi_cent,
        "sigma_phi_edge_rad": sig_phi_edge,
        "sigma_theta_central_rad": sig_th_cent,
        "sigma_theta_edge_rad": sig_th_edge,
        "circle_bias_mev_range": [6.8, 12.0],
    }


def enrich_stratum(
    st_raw: dict[str, Any],
    sample: np.ndarray | None,
    fit_window_abs: float,
) -> dict[str, Any]:
    """Attach normality_tests and parametric fits (Gaussian, Student-t, 2-GMM) to a stratum."""
    st = dict(st_raw)
    core = st.pop("gaussian_core", {"mu": None, "sigma": None, "n_in_core": 0})
    if sample is None or len(sample) == 0:
        st["normality_tests"] = compute_normality_tests(np.array([]), None, None, None, None)
        st["fits"] = {
            "n_fitted": 0,
            "fit_window_abs": fit_window_abs,
            "gaussian_core": core,
            "gaussian_full": fit_gaussian_full(np.array([])),
            "student_t": fit_student_t(np.array([])),
            "gmm2": fit_gmm2(np.array([])),
        }
        return st

    # Windowed sample for fair equal-N AIC/BIC comparison & formal normality tests
    x_win = sample[np.abs(sample) <= fit_window_abs]
    if len(x_win) < 20:
        x_win = sample

    st["normality_tests"] = compute_normality_tests(
        x_win,
        core.get("mu"),
        core.get("sigma"),
        st.get("median"),
        st.get("iqr68"),
    )
    g_full = fit_gaussian_full(x_win)
    t_fit = fit_student_t(x_win, gauss_bic=g_full.get("bic"))
    gmm_fit = fit_gmm2(x_win, gauss_bic=g_full.get("bic"))
    st["fits"] = {
        "n_fitted": int(len(x_win)),
        "fit_window_abs": fit_window_abs,
        "gaussian_core": core,
        "gaussian_full": g_full,
        "student_t": t_fit,
        "gmm2": gmm_fit,
    }
    return st


def write_csv_archive(summary: dict[str, Any], out_dir: Path) -> None:
    """Write tidy CSV tables and fine bin counts for plotting, tables, and auditing."""
    csv_dir = out_dir / "seed_distributions"
    csv_dir.mkdir(parents=True, exist_ok=True)

    # 1. Master summary_by_group_slice_param.csv
    with (csv_dir / "summary_by_group_slice_param.csv").open("w", newline="") as fh:
        fields = [
            "group", "slice", "param", "unit", "n", "n_nonfinite",
            "median", "mean", "mad_sigma", "iqr68", "sigma_core",
            "rms_raw", "rms_trim10", "rms_trim50",
            "q68", "q90", "q95", "q99", "q995",
            "r_3sigma", "r_5sigma", "skewness_q995", "excess_kurtosis_q995",
            "ad_stat", "ks_core_stat", "ks_iqr_stat", "dagostino_k2", "dagostino_p",
            "student_t_df", "student_t_scale", "delta_bic_t_vs_gauss",
            "gmm2_w", "gmm2_sigma1", "gmm2_sigma2", "delta_bic_gmm2_vs_gauss",
        ]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for grp in DATASET_GROUPS:
            for sl in SLICES:
                for par, pdef in PARAM_DEFINITIONS.items():
                    st = summary["strata"][grp][sl][par]
                    nt = st["normality_tests"]
                    ft = st["fits"]
                    writer.writerow({
                        "group": grp,
                        "slice": sl,
                        "param": par,
                        "unit": pdef["unit"],
                        "n": st["n"],
                        "n_nonfinite": st["n_nonfinite"],
                        "median": st["median"],
                        "mean": st["mean"],
                        "mad_sigma": st["mad_sigma"],
                        "iqr68": st["iqr68"],
                        "sigma_core": ft["gaussian_core"]["sigma"],
                        "rms_raw": st["rms_raw"],
                        "rms_trim10": st["rms_trim10"],
                        "rms_trim50": st["rms_trim50"],
                        "q68": st["q68"],
                        "q90": st["q90"],
                        "q95": st["q95"],
                        "q99": st["q99"],
                        "q995": st["q995"],
                        "r_3sigma": st["r_3sigma"],
                        "r_5sigma": st["r_5sigma"],
                        "skewness_q995": st["skewness_q995"],
                        "excess_kurtosis_q995": st["excess_kurtosis_q995"],
                        "ad_stat": nt["anderson_darling_stat"],
                        "ks_core_stat": nt["ks_core_stat"],
                        "ks_iqr_stat": nt["ks_iqr_stat"],
                        "dagostino_k2": nt["dagostino_k2"],
                        "dagostino_p": nt["dagostino_p"],
                        "student_t_df": ft["student_t"]["df"],
                        "student_t_scale": ft["student_t"]["scale"],
                        "delta_bic_t_vs_gauss": ft["student_t"]["delta_bic_vs_gauss"],
                        "gmm2_w": ft["gmm2"]["w"],
                        "gmm2_sigma1": ft["gmm2"]["sigma1"],
                        "gmm2_sigma2": ft["gmm2"]["sigma2"],
                        "delta_bic_gmm2_vs_gauss": ft["gmm2"]["delta_bic_vs_gauss"],
                    })

    # 2. sigma_vs_p.csv
    with (csv_dir / "sigma_vs_p.csv").open("w", newline="") as fh:
        fields = [
            "group", "slice", "param", "bin_idx", "label", "p_low", "p_high",
            "n", "p_median", "p_mean", "median", "mad_sigma", "iqr68", "iqr68_err",
            "sigma_core", "q68", "q90", "q95", "q99", "q995", "rms_trim10",
            "excess_kurtosis_q995", "student_t_df", "r_3sigma", "r_5sigma",
        ]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for grp in DATASET_GROUPS:
            for sl in ("pure_3st", "2st"):
                for par in PARAM_DEFINITIONS:
                    for b in summary["momentum_dependence"][grp][sl][par]["bins"]:
                        row = {"group": grp, "slice": sl, "param": par}
                        for k in fields[3:]:
                            row[k] = b.get(k)
                        writer.writerow(row)

    # 3. charge_bias_vs_p.csv
    with (csv_dir / "charge_bias_vs_p.csv").open("w", newline="") as fh:
        fields = ["group", "charge", "bin_idx", "label", "n", "p_median", "median", "median_err", "iqr68"]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for grp in DATASET_GROUPS:
            cb = summary["charge_bias_vs_p"][grp]["pure_3st"]["dphi"]
            for ch_label, key in (("+1", "pos_bins"), ("-1", "neg_bins")):
                for b in cb[key]:
                    writer.writerow({
                        "group": grp,
                        "charge": ch_label,
                        "bin_idx": b["bin_idx"],
                        "label": b["label"],
                        "n": b["n"],
                        "p_median": b["p_median"],
                        "median": b["median"],
                        "median_err": b["median_err"],
                        "iqr68": b["iqr68"],
                    })

    # 4. region_central_vs_edge.csv
    with (csv_dir / "region_central_vs_edge.csv").open("w", newline="") as fh:
        fields = ["group", "region", "param", "bin_idx", "label", "n", "p_median", "median", "iqr68", "iqr68_err", "q95"]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for grp in DATASET_GROUPS:
            for reg in ("central", "edge"):
                for par in ("dphi", "dtheta"):
                    for b in summary["region_split"][grp]["pure_3st"][reg][par]["p_bins"]:
                        writer.writerow({
                            "group": grp,
                            "region": reg,
                            "param": par,
                            **b,
                        })

    # 5. truth_ref_closure.csv
    with (csv_dir / "truth_ref_closure.csv").open("w", newline="") as fh:
        fields = ["check", "group", "param", "n", "median", "iqr68", "sigma_core", "q95", "q99", "rms_trim10"]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        ca = summary["truth_ref_closure"]["classA_ext_minus_st1_highp_nonbrems"]
        for par in ("dphi", "dtheta", "dloc0", "dloc1"):
            st = ca[par]
            writer.writerow({
                "check": "classA_ext_minus_st1",
                "group": "110038+110051",
                "param": par,
                "n": st["n"],
                "median": st["median"],
                "iqr68": st["iqr68"],
                "sigma_core": st["fits"]["gaussian_core"]["sigma"],
                "q95": st["q95"],
                "q99": st["q99"],
                "rms_trim10": st["rms_trim10"],
            })
        cb = summary["truth_ref_closure"]["classB_upstream_mcs_contrast"]["per_group"]
        for grp, d in cb.items():
            for par, st in d.items():
                writer.writerow({
                    "check": "classB_upstream_mcs_contrast",
                    "group": grp,
                    "param": par,
                    "n": st["n"],
                    "median": st["median"],
                    "iqr68": st["iqr68"],
                    "sigma_core": st["fits"]["gaussian_core"]["sigma"],
                    "q95": st["q95"],
                    "q99": st["q99"],
                    "rms_trim10": st["rms_trim10"],
                })

    # 6. ckf_sigma_coverage.csv
    with (csv_dir / "ckf_sigma_coverage.csv").open("w", newline="") as fh:
        fields = ["param", "benchmark", "sigma", "sigma_eff", "n", "frac_1sigma_eff", "frac_2sigma_eff", "frac_3sigma_eff"]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        rec = summary["ckf_sigma_recommendation_scan"]
        for par, key in (("phi", "phi_coverage_table"), ("theta", "theta_coverage_table")):
            for row in rec[key]:
                writer.writerow({"param": par, **row})

    # 7. Fine histogram CSVs for main panels
    for grp in DATASET_GROUPS:
        for sl in ("pure_3st", "2st"):
            pars = (
                list(PARAM_DEFINITIONS.keys())
                if (grp in ("100047+100048", "100116+100117", "210010", "110038") and sl == "pure_3st")
                else ["dphi", "dtheta"]
            )
            for par in pars:
                hist = summary["strata"][grp][sl][par]["hist"]
                safe_grp = grp.replace("+", "_")
                with (csv_dir / f"hist_{safe_grp}_{sl}_{par}.csv").open("w", newline="") as fh:
                    writer = csv.writer(fh)
                    writer.writerow(["bin_idx", "x_low", "x_high", "x_center", "count"])
                    xmin = float(hist["xmin"])
                    xmax = float(hist["xmax"])
                    nb = int(hist["nbins"])
                    w = (xmax - xmin) / nb
                    writer.writerow(["underflow", "-inf", xmin, "", hist["underflow"]])
                    for i, c in enumerate(hist["counts"]):
                        xl = xmin + i * w
                        xh = xl + w
                        writer.writerow([i, f"{xl:.10g}", f"{xh:.10g}", f"{0.5 * (xl + xh):.10g}", c])
                    writer.writerow(["overflow", xmax, "+inf", "", hist["overflow"]])


def run_pipeline(raw_json_path: Path, samples_bin_path: Path, out_dir: Path) -> Path:
    """Execute full Phase 2 statistical modeling and write summary JSON + CSVs."""
    raw = json.loads(raw_json_path.read_text())
    samples = load_samples_bin(samples_bin_path)

    # Enrich strata
    strata_out: dict[str, Any] = {}
    for grp in DATASET_GROUPS:
        strata_out[grp] = {}
        for sl in SLICES:
            strata_out[grp][sl] = {}
            for par, pdef in PARAM_DEFINITIONS.items():
                key = f"strata|{grp}|{sl}|{par}"
                arr = samples[key][1] if key in samples else None
                strata_out[grp][sl][par] = enrich_stratum(
                    raw["strata"][grp][sl][par],
                    arr,
                    fit_window_abs=float(pdef["hist_max"]),
                )

    # Enrich momentum_dependence (Student-t df per p-bin for pure_3st dphi/dtheta + quadrature fit)
    pdep_out: dict[str, Any] = {}
    for grp in DATASET_GROUPS:
        pdep_out[grp] = {}
        for sl in ("pure_3st", "2st"):
            pdep_out[grp][sl] = {}
            for par, pdef in PARAM_DEFINITIONS.items():
                bins_in = raw["momentum_dependence"][grp][sl][par]["bins"]
                bins_out = []
                p_list, s_list, e_list, idx_list = [], [], [], []
                for b in bins_in:
                    bo = dict(b)
                    bidx = int(b["bin_idx"])
                    t_df = None
                    if sl == "pure_3st" and par in ("dphi", "dtheta"):
                        key = f"pbin|{grp}|pure_3st|{par}|{bidx}"
                        if key in samples and len(samples[key][1]) >= 30:
                            arr = samples[key][1]
                            arr_w = arr[np.abs(arr) <= float(pdef["hist_max"])]
                            if len(arr_w) >= 30:
                                t_df = fit_student_t(arr_w).get("df")
                    bo["student_t_df"] = t_df
                    bins_out.append(bo)
                    if int(bo.get("n", 0)) >= 30:
                        p_list.append(bo.get("p_median"))
                        s_list.append(bo.get("iqr68"))
                        e_list.append(bo.get("iqr68_err"))
                        idx_list.append(bidx)
                qfit = fit_sigma_quadrature(p_list, s_list, e_list, idx_list)
                pdep_out[grp][sl][par] = {"bins": bins_out, "quadrature_fit": qfit}

    # Charge bias vs p linear fit
    cb_out: dict[str, Any] = {}
    for grp in DATASET_GROUPS:
        d = raw["charge_bias_vs_p"][grp]["pure_3st"]["dphi"]
        lfit = fit_charge_bias(d["pos_bins"], d["neg_bins"])
        cb_out[grp] = {
            "pure_3st": {
                "dphi": {
                    "pos_bins": d["pos_bins"],
                    "neg_bins": d["neg_bins"],
                    "linear_fit": lfit,
                }
            }
        }

    # Truth-reference closure enrichment
    trc_in = raw["truth_ref_closure"]
    ca_in = trc_in["classA_ext_minus_st1_highp_nonbrems"]
    ca_out: dict[str, Any] = {"selection": ca_in["selection"]}
    for par in ("dphi", "dtheta", "dloc0", "dloc1"):
        key = f"closure|classA|{par}"
        arr = samples[key][1] if key in samples else None
        ca_out[par] = enrich_stratum(ca_in[par], arr, float(PARAM_DEFINITIONS[par]["hist_max"]))

    cb_trc_in = trc_in["classB_upstream_mcs_contrast"]
    cb_trc_out: dict[str, Any] = {"selection": cb_trc_in["selection"], "per_group": {}}
    for grp, d in cb_trc_in["per_group"].items():
        cb_trc_out["per_group"][grp] = {}
        for k, st_raw in d.items():
            par = "dphi" if k.startswith("dphi") else "dtheta"
            cb_trc_out["per_group"][grp][k] = enrich_stratum(
                st_raw, None, float(PARAM_DEFINITIONS[par]["hist_max"])
            )

    # CKF candidate coverage tables + 5-parameter convention ratio comparison
    cov_exact = raw["ckf_coverage_exact"]
    phi_table = []
    for bname, rows in cov_exact["phi"].items():
        for r in rows:
            phi_table.append({"benchmark": bname, **r})
    theta_table = []
    for bname, rows in cov_exact["theta"].items():
        for r in rows:
            theta_table.append({"benchmark": bname, **r})

    conv_ratios: dict[str, Any] = {}
    ref_grp = next(
        (g for g in ("100047+100048", "100116+100117", "210010", "110038")
         if strata_out[g]["pure_3st"]["dphi"]["n"] >= 1000),
        next((g for g in DATASET_GROUPS if strata_out[g]["pure_3st"]["dphi"]["n"] > 0), "100047+100048"),
    )
    for par, pdef in PARAM_DEFINITIONS.items():
        st = strata_out[ref_grp]["pure_3st"][par]
        cur = float(pdef["ckf_sigma_current"])
        eff = math.sqrt(float(pdef["ckf_inflation"])) * cur
        sc = st["fits"]["gaussian_core"]["sigma"]
        iqr = st["iqr68"]
        q95 = st["q95"]
        q99 = st["q99"]
        conv_ratios[par] = {
            "reference_group": ref_grp,
            "ckf_sigma_current": cur,
            "ckf_sigma_eff_current": eff,
            "sigma_core": sc,
            "iqr68": iqr,
            "q95_over_2": (q95 / 2.0) if q95 is not None else None,
            "q99_over_3": (q99 / 3.0) if q99 is not None else None,
            "ratio_current_to_iqr68": (cur / iqr) if (iqr and iqr > 0) else None,
            "ratio_current_to_sigma_core": (cur / sc) if (sc and sc > 0) else None,
            "ratio_current_to_q95_over_2": (cur / (q95 / 2.0)) if (q95 and q95 > 0) else None,
        }

    summary = sanitize_json({
        "schema_version": SCHEMA_VERSION,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "coordinate_frame": "rotated_ACTS (x_A=z_F, y_A=y_F, z_A=-x_F)",
        "reference_surface": "FaserActs::makeTargetPlaneSurface(targetZPosition, rotated=true)",
        "residual_definition": "seed - truth (Class A: ext_*; Class B: st1_* back-projected to targetZPosition)",
        "input_summary": raw["input_summary"],
        "definitions": {
            "dataset_groups": DATASET_GROUPS,
            "slices": SLICES,
            "parameters": PARAM_DEFINITIONS,
            "p_bins_gev": P_BINS_GEV,
            "p_bin_labels": P_BIN_LABELS,
            "qq_z_grid": QQ_Z_GRID,
        },
        "strata": strata_out,
        "momentum_dependence": pdep_out,
        "charge_bias_vs_p": cb_out,
        "region_split": raw["region_split"],
        "truth_ref_closure": {
            "classA_ext_minus_st1_highp_nonbrems": ca_out,
            "classB_upstream_mcs_contrast": cb_trc_out,
        },
        "analytical_reference_69": analytical_reference_69(),
        "ckf_sigma_recommendation_scan": {
            "inflation_phi": 100.0,
            "inflation_theta": 100.0,
            "st1_lever_mm": 10.5,
            "sigma_loc0_mm": 0.019,
            "upper_stability_bound_phi_rad": 1.9e-3,
            "strict_safe_phi_rad": 5.0e-4,
            "candidates_phi_rad": [3.0e-5, 5.0e-5, 1.0e-4, 1.5e-4, 2.0e-4, 2.9e-4, 5.0e-4, 3.3e-2],
            "candidates_theta_rad": [2.0e-4, 2.9e-4, 4.0e-4, 5.0e-4, 6.0e-4, 1.0e-3],
            "phi_coverage_table": phi_table,
            "theta_coverage_table": theta_table,
            "all5_param_convention_ratios": conv_ratios,
        },
    })

    out_dir.mkdir(parents=True, exist_ok=True)
    out_json = out_dir / "seed_residuals_summary.json"
    serialized = json.dumps(summary, indent=2, allow_nan=False)
    out_json.write_text(serialized + "\n")
    # Strict JSON round-trip validation
    json.loads(serialized)

    write_csv_archive(summary, out_dir)
    return out_json


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 09 Phase 2 Seed Distribution Stats")
    parser.add_argument("--raw-json", type=Path, required=True, help="C++ phase2_raw_agg.json")
    parser.add_argument("--samples-bin", type=Path, required=True, help="C++ phase2_samples.bin")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output phase2_analysis directory")
    args = parser.parse_args()

    out_json = run_pipeline(args.raw_json, args.samples_bin, args.out_dir)
    print(f"[seed_distribution_stats] Wrote {out_json} and {args.out_dir / 'seed_distributions'}")


if __name__ == "__main__":
    main()
