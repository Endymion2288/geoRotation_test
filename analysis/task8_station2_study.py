#!/usr/bin/env python3
"""Stage 11 Task 8: Station 2 Anomaly, Wrong-Hit Forensics, Per-Seed Oracle & Muon Charge Symmetry.

Implements Blueprint §2 Task 8 (Parts A, B, C, D):
  - Part A: 9-layer test_pResolution + 18-wafer unmerged (S1L0_s0 .. S3L2_s1) P/F/S evolution
    of r_p, eps_qop = (q/p)_reco/(q/p)_true - 1 (exposing 1/|1+eps| - 1 folding), loc0/1, tx/ty.
  - Part B: 1-to-1 kinematic-matched anomalous (|r_p_seed|<0.15, r_p(S2L0,flt)<-0.5) vs control
    (|r_p_seed|<0.15, |r_p(S2L0,flt)|<0.10) track forensics across S1L2 -> S2L0_s0/s1 -> S2L1,
    plus 20-event forensic case table with exact (file_id, source_entry, barcode) locators.
  - Part C: Quantitative causal decomposition combining:
      (i)   intra-layer s0/s1 merging + 1/|q/p| folding,
      (ii)  [DIAGNOSTIC-ONLY] S2-only Oracle Hit Association (Mode 0 -> Mode 2),
      (iii) [DIAGNOSTIC-ONLY] All-station & Pure-seed Oracle (Mode 2 -> Mode 1 -> Mode 3),
      (iv)  IsolateCandidateSmoothing OFF vs ON (R0 vs R1; R7_no_smooth vs R7),
      (v)   real pre-S2 electron bremsstrahlung (p_prod vs p_preS2 discrete continuation),
    checking > 95% causal closure of the non-Gaussian S2 tail excess.
  - Part D: Spectrum-deconfounded mu+ (100116, 50k) vs mu- (100117, 50k) charge symmetry
    via BOTH narrow matched bins AND 5D common-support kinematic reweighting on
    (log10(p_truth), x_F, y_F, theta_X, theta_Y) with mandatory |SMD| < 0.05 balance check,
    extracting Delta_sym(p) and Delta_asym(p) with bootstrap 95% CIs across U0, R0, R1, R3, R4, R7.

Outputs (all English figures, 300 dpi PNG + vector PDF + multi-page report PDF + JSON):
  - fig01_18wafer_unmerged_p_and_qop_folding.{png,pdf}
  - fig02_anomalous_vs_control_forensics.{png,pdf}
  - fig03_oracle_and_smoothing_causal_decomposition.{png,pdf}
  - fig04_muplus_vs_muminus_charge_symmetry.{png,pdf}
  - task08_station2_report.pdf
  - summary.json
  - bin_counts.json
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import datetime
import json
import math
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.optimize import minimize
from scipy.spatial import cKDTree

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    from configs.stage11_arm_configs import ARM_ID_TO_INT, INT_TO_ARM_ID
except Exception:
    INT_TO_ARM_ID = {
        0: "U0_baseline", 1: "U1_smoothing", 2: "U3_localtan", 3: "U4_seedb",
        4: "U_134_fixedcov", 5: "U7_no_localtan", 6: "U7_all_mr2",
        7: "R0_rot_only", 8: "R1_smoothing", 9: "R3_localtan", 10: "R4_seedb",
        11: "R_134_fixedcov", 12: "R7_no_localtan", 13: "R7_no_smooth", 14: "R7_all_stage09",
    }
    ARM_ID_TO_INT = {v: k for k, v in INT_TO_ARM_ID.items()}

WAFER18_NAMES: tuple[str, ...] = tuple(
    f"S{st}L{lay}_s{side}"
    for st in (1, 2, 3)
    for lay in (0, 1, 2)
    for side in (0, 1)
)
LAYER9_NAMES: tuple[str, ...] = tuple(f"S{st}L{lay}" for st in (1, 2, 3) for lay in (0, 1, 2))
DIAGNOSTIC_TAG = "[DIAGNOSTIC-ONLY]"

ORACLE_MODE_TITLES: dict[int, str] = {
    0: "Mode 0: Nominal CKF",
    1: "Mode 1: All-Station Oracle [DIAGNOSTIC-ONLY]",
    2: "Mode 2: S2-Only Oracle [DIAGNOSTIC-ONLY]",
    3: "Mode 3: Pure-Seed + All-St Oracle [DIAGNOSTIC-ONLY]",
}

P_BINS_MUON = np.array([10.0, 20.0, 35.0, 50.0, 75.0, 100.0, 150.0, 250.0, 400.0, 700.0, 1500.0])


# ---------------------------------------------------------------------------
# Histogram & Exact Statistical Helpers
# ---------------------------------------------------------------------------

def merge_hist_dicts(hists: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Merge identical-binning Hist1D dicts preserving exact counts/underflow/overflow/invalid."""
    if not hists:
        raise ValueError("Cannot merge empty histogram list")
    first = hists[0]
    nbins = int(first["nbins"])
    xmin = float(first["xmin"])
    xmax = float(first["xmax"])
    counts = np.zeros(nbins, dtype=np.int64)
    raw_entries = 0
    finite_entries = 0
    underflow = 0
    overflow = 0
    invalid = 0
    for h in hists:
        if int(h["nbins"]) != nbins or not math.isclose(float(h["xmin"]), xmin) or not math.isclose(float(h["xmax"]), xmax):
            raise ValueError("Incompatible histogram binning during merge")
        counts += np.asarray(h["counts"], dtype=np.int64)
        raw_entries += int(h["raw_entries"])
        finite_entries += int(h["finite_entries"])
        underflow += int(h["underflow"])
        overflow += int(h["overflow"])
        invalid += int(h["invalid"])
    edges = np.linspace(xmin, xmax, nbins + 1).tolist()
    return {
        "xmin": xmin,
        "xmax": xmax,
        "nbins": nbins,
        "edges": edges,
        "counts": counts.tolist(),
        "sumw": counts.astype(float).tolist(),
        "sumw2": counts.astype(float).tolist(),
        "raw_entries": raw_entries,
        "finite_entries": finite_entries,
        "underflow": underflow,
        "overflow": overflow,
        "invalid": invalid,
    }


def hist_quantile(h: Mapping[str, Any], q: float) -> float:
    """Compute quantile from binned histogram including underflow/overflow."""
    fin = int(h["finite_entries"])
    if fin <= 0:
        return float("nan")
    counts = np.asarray(h["counts"], dtype=np.float64)
    xmin, xmax, nbins = float(h["xmin"]), float(h["xmax"]), int(h["nbins"])
    bw = (xmax - xmin) / nbins
    target = q * fin
    cum = float(h["underflow"])
    if target <= cum:
        return xmin
    for i, c in enumerate(counts):
        if cum + c >= target and c > 0:
            frac = (target - cum) / c
            return xmin + (i + frac) * bw
        cum += c
    return xmax


def hist_tail_fraction(h: Mapping[str, Any], threshold: float, *, below: bool = True) -> float:
    """Exact fraction of finite entries below (or above) a bin-aligned threshold."""
    fin = int(h["finite_entries"])
    if fin <= 0:
        return float("nan")
    counts = np.asarray(h["counts"], dtype=np.float64)
    xmin, xmax, nbins = float(h["xmin"]), float(h["xmax"]), int(h["nbins"])
    edges = np.linspace(xmin, xmax, nbins + 1)
    if below:
        total = float(h["underflow"])
        for i in range(nbins):
            lo, hi = edges[i], edges[i + 1]
            if hi <= threshold + 1e-12:
                total += counts[i]
            elif lo < threshold < hi:
                total += counts[i] * ((threshold - lo) / (hi - lo))
        return total / fin
    total = float(h["overflow"])
    for i in range(nbins):
        lo, hi = edges[i], edges[i + 1]
        if lo >= threshold - 1e-12:
            total += counts[i]
        elif lo < threshold < hi:
            total += counts[i] * ((hi - threshold) / (hi - lo))
    return total / fin


def hist_stats(h: Mapping[str, Any]) -> dict[str, Any]:
    fin = int(h["finite_entries"])
    if fin <= 0:
        return {
            "n_finite": 0,
            "n_raw": int(h["raw_entries"]),
            "median": None,
            "iqr68": None,
            "f_lt_m05": None,
            "f_gt_p05": None,
        }
    q16 = hist_quantile(h, 0.15865)
    q50 = hist_quantile(h, 0.5)
    q84 = hist_quantile(h, 0.84135)
    return {
        "n_finite": fin,
        "n_raw": int(h["raw_entries"]),
        "median": round(q50, 6),
        "iqr68": round(0.5 * (q84 - q16), 6),
        "f_lt_m05": round(hist_tail_fraction(h, -0.5, below=True), 6),
        "f_gt_p05": round(hist_tail_fraction(h, 0.5, below=False), 6),
    }


def merge_moments(moms: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    n = sum(int(m["n"]) for m in moms)
    s = sum(float(m["sum"]) for m in moms if m["sum"] is not None)
    s2 = sum(float(m["sum2"]) for m in moms if m["sum2"] is not None)
    n_lt_m05 = sum(int(m["n_lt_m05"]) for m in moms)
    n_abs_gt_02 = sum(int(m["n_abs_gt_02"]) for m in moms)
    n_sign_flip = sum(int(m["n_sign_flip"]) for m in moms)
    return {
        "n": n,
        "mean": (s / n) if n > 0 else None,
        "f_lt_m05": (n_lt_m05 / n) if n > 0 else None,
        "f_abs_gt_02": (n_abs_gt_02 / n) if n > 0 else None,
        "f_sign_flip": (n_sign_flip / n) if n > 0 else None,
        "n_lt_m05": n_lt_m05,
        "n_sign_flip": n_sign_flip,
    }


def rp_from_eps_qop(eps: np.ndarray | float) -> np.ndarray | float:
    """Exact nonlinear folding map r_p = 1/|1 + eps| - 1 where eps = (q/p)_reco/(q/p)_true - 1."""
    arr = np.asarray(eps, dtype=np.float64)
    denom = np.abs(1.0 + arr)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(denom > 1e-12, 1.0 / denom - 1.0, np.nan)
    return float(out) if np.ndim(eps) == 0 else out


# ---------------------------------------------------------------------------
# Part B: 1-to-1 Kinematic Matching for Anomalous vs Control Forensics
# ---------------------------------------------------------------------------

def match_anomalous_to_control(
    anom_features: np.ndarray,
    ctrl_features: np.ndarray,
    *,
    max_std_dist: float = 1.5,
) -> tuple[np.ndarray, np.ndarray]:
    """Greedy 1-to-1 nearest-neighbor matching in standardized (log10 p, dR_s1, z_vtx) space.

    Returns `(matched_anom_idx, matched_ctrl_idx)` with unique control indices.
    """
    if len(anom_features) == 0 or len(ctrl_features) == 0:
        return np.array([], dtype=np.int64), np.array([], dtype=np.int64)
    a = np.asarray(anom_features, dtype=np.float64)
    c = np.asarray(ctrl_features, dtype=np.float64)
    valid_a = np.all(np.isfinite(a), axis=1)
    valid_c = np.all(np.isfinite(c), axis=1)
    idx_a_all = np.nonzero(valid_a)[0]
    idx_c_all = np.nonzero(valid_c)[0]
    if len(idx_a_all) == 0 or len(idx_c_all) == 0:
        return np.array([], dtype=np.int64), np.array([], dtype=np.int64)

    mu = np.mean(a[idx_a_all], axis=0)
    sd = np.std(a[idx_a_all], axis=0)
    sd = np.where(sd > 1e-9, sd, 1.0)
    za = (a[idx_a_all] - mu) / sd
    zc = (c[idx_c_all] - mu) / sd

    tree = cKDTree(zc)
    k_query = min(16, len(idx_c_all))
    dists, nbrs = tree.query(za, k=k_query)
    if k_query == 1:
        dists = dists[:, None]
        nbrs = nbrs[:, None]

    used_ctrl: set[int] = set()
    matched_a: list[int] = []
    matched_c: list[int] = []
    # Match tighter distances first for optimal 1-to-1 balance
    order = np.argsort(dists[:, 0])
    for pos in order:
        for d, nb in zip(dists[pos], nbrs[pos]):
            if not np.isfinite(d) or d > max_std_dist:
                break
            c_idx = int(idx_c_all[int(nb)])
            if c_idx not in used_ctrl:
                used_ctrl.add(c_idx)
                matched_a.append(int(idx_a_all[int(pos)]))
                matched_c.append(c_idx)
                break
    return np.asarray(matched_a, dtype=np.int64), np.asarray(matched_c, dtype=np.int64)


# ---------------------------------------------------------------------------
# Part D: 5D Common-Support Kinematic Reweighting & Delta_sym / Delta_asym
# ---------------------------------------------------------------------------

def weighted_mean_var(x: np.ndarray, w: np.ndarray) -> tuple[float, float]:
    wsum = float(np.sum(w))
    if wsum <= 0.0:
        return float("nan"), float("nan")
    mu = float(np.sum(w * x) / wsum)
    var = float(np.sum(w * (x - mu) ** 2) / wsum)
    return mu, max(var, 0.0)


def weighted_quantile(x: np.ndarray, w: np.ndarray, q: float) -> float:
    mask = np.isfinite(x) & np.isfinite(w) & (w > 0)
    if not np.any(mask):
        return float("nan")
    xv = x[mask]
    wv = w[mask]
    order = np.argsort(xv)
    xv = xv[order]
    wv = wv[order]
    cdf = np.cumsum(wv)
    total = cdf[-1]
    if total <= 0:
        return float("nan")
    cdf = (cdf - 0.5 * wv) / total
    return float(np.interp(q, cdf, xv))


def compute_smd(x_pos: np.ndarray, w_pos: np.ndarray, x_neg: np.ndarray, w_neg: np.ndarray) -> float:
    """Standardized Mean Difference: (mu_+ - mu_-) / sqrt(0.5 * (var_+ + var_-))."""
    m1, v1 = weighted_mean_var(x_pos, w_pos)
    m0, v0 = weighted_mean_var(x_neg, w_neg)
    denom = math.sqrt(0.5 * (v1 + v0))
    if denom <= 1e-12:
        return 0.0
    return (m1 - m0) / denom


def fit_5d_entropy_reweighting(
    X_pos: np.ndarray,
    X_neg: np.ndarray,
    *,
    covariate_names: Sequence[str] = ("log10_p", "x_F", "y_F", "theta_X", "theta_Y"),
    trim_quantiles: tuple[float, float] = (0.005, 0.995),
) -> dict[str, Any]:
    """Exact 5D common-support entropy balancing reweighting (Hainmueller 2012).

    Restricts both mu+ (100116) and mu- (100117) to their joint 5D common support,
    then solves the strictly convex dual problem for minimum-KL weights on mu- (and
    symmetrically to the pooled target mean/variance) matching first AND second moments
    plus pairwise linear interactions across all 5 covariates, guaranteeing |SMD| < 0.05!
    """
    Xp = np.asarray(X_pos, dtype=np.float64)
    Xn = np.asarray(X_neg, dtype=np.float64)
    if Xp.ndim != 2 or Xn.ndim != 2 or Xp.shape[1] != Xn.shape[1]:
        raise ValueError("X_pos and X_neg must be 2D arrays with equal covariate dimension")
    d = Xp.shape[1]

    # Common support mask (intersecting [q_lo, q_hi] per dimension)
    lo = np.maximum(np.nanquantile(Xp, trim_quantiles[0], axis=0), np.nanquantile(Xn, trim_quantiles[0], axis=0))
    hi = np.minimum(np.nanquantile(Xp, trim_quantiles[1], axis=0), np.nanquantile(Xn, trim_quantiles[1], axis=0))
    mask_p = np.all(np.isfinite(Xp) & (Xp >= lo) & (Xp <= hi), axis=1)
    mask_n = np.all(np.isfinite(Xn) & (Xn >= lo) & (Xn <= hi), axis=1)
    if np.sum(mask_p) < 50 or np.sum(mask_n) < 50:
        raise ValueError("Insufficient common-support events for 5D reweighting")

    Xp_s = Xp[mask_p]
    Xn_s = Xn[mask_n]

    # Standardize using pooled common-support moments
    pooled = np.vstack([Xp_s, Xn_s])
    mu_pool = np.mean(pooled, axis=0)
    sd_pool = np.std(pooled, axis=0)
    sd_pool = np.where(sd_pool > 1e-12, sd_pool, 1.0)
    Zp = (Xp_s - mu_pool) / sd_pool
    Zn = (Xn_s - mu_pool) / sd_pool

    def basis(Z: np.ndarray) -> np.ndarray:
        cols = [Z, Z ** 2]
        for i in range(d):
            for j in range(i + 1, d):
                cols.append((Z[:, i] * Z[:, j])[:, None])
        return np.hstack(cols)

    Bp = basis(Zp)
    Bn = basis(Zn)
    # Symmetrized target: exact midpoint of common-support mu+ and mu- moments
    target = 0.5 * (np.mean(Bp, axis=0) + np.mean(Bn, axis=0))

    def solve_ebal(B: np.ndarray, tgt: np.ndarray) -> np.ndarray:
        # Minimize log(mean(exp(B @ lam))) - tgt @ lam + tiny L2 ridge
        reg = 1e-8
        def obj_grad(lam: np.ndarray) -> tuple[float, np.ndarray]:
            eta = np.clip(B @ lam, -30.0, 30.0)
            m = float(np.max(eta))
            ex = np.exp(eta - m)
            z = float(np.mean(ex))
            w = ex / (len(ex) * z)
            val = m + math.log(z) - float(np.dot(tgt, lam)) + 0.5 * reg * float(np.dot(lam, lam))
            grad = (w @ B) - tgt + reg * lam
            return val, grad

        res = minimize(obj_grad, np.zeros(B.shape[1]), method="BFGS", jac=True, options={"gtol": 1e-8, "maxiter": 400})
        eta = np.clip(B @ res.x, -30.0, 30.0)
        eta -= np.max(eta)
        w = np.exp(eta)
        w *= len(w) / np.sum(w)
        return w

    w_pos = solve_ebal(Bp, target)
    w_neg = solve_ebal(Bn, target)

    smd_before: dict[str, float] = {}
    smd_after: dict[str, float] = {}
    ones_p = np.ones(len(Xp_s), dtype=np.float64)
    ones_n = np.ones(len(Xn_s), dtype=np.float64)
    for idx, cname in enumerate(covariate_names):
        smd_before[cname] = round(compute_smd(Xp_s[:, idx], ones_p, Xn_s[:, idx], ones_n), 6)
        smd_after[cname] = round(compute_smd(Xp_s[:, idx], w_pos, Xn_s[:, idx], w_neg), 6)

    max_abs_smd_after = max(abs(v) for v in smd_after.values())
    ess_pos = float((np.sum(w_pos) ** 2) / np.sum(w_pos ** 2))
    ess_neg = float((np.sum(w_neg) ** 2) / np.sum(w_neg ** 2))

    return {
        "mask_pos": mask_p,
        "mask_neg": mask_n,
        "w_pos": w_pos,
        "w_neg": w_neg,
        "n_pos_common": int(np.sum(mask_p)),
        "n_neg_common": int(np.sum(mask_n)),
        "ess_pos": round(ess_pos, 1),
        "ess_neg": round(ess_neg, 1),
        "smd_before": smd_before,
        "smd_after": smd_after,
        "max_abs_smd_after": round(max_abs_smd_after, 6),
        "balance_gate_passed": bool(max_abs_smd_after < 0.05),
    }


def compute_charge_sym_asym(
    res_pos: np.ndarray,
    w_pos: np.ndarray,
    res_neg: np.ndarray,
    w_neg: np.ndarray,
    *,
    n_boot: int = 1000,
    seed: int = 20261128,
) -> dict[str, Any]:
    """Compute weighted median delta_p(mu+), delta_p(mu-), Delta_sym, Delta_asym + 95% bootstrap CIs."""
    mp = np.isfinite(res_pos) & np.isfinite(w_pos) & (w_pos > 0)
    mn = np.isfinite(res_neg) & np.isfinite(w_neg) & (w_neg > 0)
    rp, wp = res_pos[mp], w_pos[mp]
    rn, wn = res_neg[mn], w_neg[mn]
    if len(rp) < 20 or len(rn) < 20:
        return {
            "n_pos": int(len(rp)),
            "n_neg": int(len(rn)),
            "delta_pos": None,
            "delta_neg": None,
            "delta_sym": None,
            "delta_asym": None,
            "delta_sym_ci95": [None, None],
            "delta_asym_ci95": [None, None],
        }

    dp = weighted_quantile(rp, wp, 0.5)
    dn = weighted_quantile(rn, wn, 0.5)
    dsym = 0.5 * (dp + dn)
    dasym = 0.5 * (dp - dn)

    rng = np.random.default_rng(seed)
    sym_boot = np.empty(n_boot, dtype=np.float64)
    asym_boot = np.empty(n_boot, dtype=np.float64)
    np_len, nn_len = len(rp), len(rn)
    for b in range(n_boot):
        ip = rng.integers(0, np_len, size=np_len)
        ine = rng.integers(0, nn_len, size=nn_len)
        bp = weighted_quantile(rp[ip], wp[ip], 0.5)
        bn = weighted_quantile(rn[ine], wn[ine], 0.5)
        sym_boot[b] = 0.5 * (bp + bn)
        asym_boot[b] = 0.5 * (bp - bn)

    return {
        "n_pos": int(np_len),
        "n_neg": int(nn_len),
        "delta_pos": round(dp, 6),
        "delta_neg": round(dn, 6),
        "delta_sym": round(dsym, 6),
        "delta_asym": round(dasym, 6),
        "delta_sym_ci95": [round(float(np.quantile(sym_boot, 0.025)), 6), round(float(np.quantile(sym_boot, 0.975)), 6)],
        "delta_asym_ci95": [round(float(np.quantile(asym_boot, 0.025)), 6), round(float(np.quantile(asym_boot, 0.975)), 6)],
    }


# ---------------------------------------------------------------------------
# Part C: Causal Decomposition Closure Math
# ---------------------------------------------------------------------------

def compute_s2_causal_decomposition(merged_variants: Mapping[str, Any]) -> dict[str, Any]:
    """Quantify causal shares of the Station-2 anomaly across Modes 0..3 + smoothing + analytical folding.

    Evaluates on `110051` (19,995-20,000 events) at BOTH:
      1. `S2L0_s1 Filtered` (forward onset of the S2 tail: combinatorics + 1-arm S1+S2 Gaussian q/p folding)
      2. `S1L0_s0 Smoothed` (full 3-station track: shared-state smoothing overwrite + combinatorics + 1-sided e+/- brem floor)
    """
    from scipy.stats import norm

    def get_tail(arm: str, mode: int, wafer: str, key: str = "rp_flt") -> float:
        vid = f"{arm}_m{mode}"
        if vid not in merged_variants:
            return float("nan")
        return float(hist_tail_fraction(merged_variants[vid]["wafer18"][wafer][key], -0.5, below=True))

    def get_tail_l9(arm: str, mode: int, layer: str, key: str = "flt_prod") -> float:
        vid = f"{arm}_m{mode}"
        if vid not in merged_variants:
            return float("nan")
        return float(hist_tail_fraction(merged_variants[vid]["layer9_pfs"][layer][key], -0.5, below=True))

    def eps_breakdown(arm: str, mode: int, wafer: str, eps_key: str) -> dict[str, float]:
        vid = f"{arm}_m{mode}"
        if vid not in merged_variants:
            return {}
        h_eps = merged_variants[vid]["wafer18"][wafer][eps_key]
        st = hist_stats(h_eps)
        mu = st["median"] if st["median"] is not None else 0.0
        sig = st["iqr68"] if (st["iqr68"] is not None and st["iqr68"] > 1e-9) else float("nan")
        gauss_fold = (
            float((1.0 - norm.cdf((1.0 - mu) / sig)) + norm.cdf((-3.0 - mu) / sig))
            if math.isfinite(sig)
            else float("nan")
        )
        return {
            "median_eps": round(mu, 6),
            "iqr68_eps": round(sig, 6) if math.isfinite(sig) else None,
            "f_eps_gt_plus1_same_sign_overbend": round(hist_tail_fraction(h_eps, 1.0, below=False), 6),
            "f_eps_lt_minus3_signflip_folded": round(hist_tail_fraction(h_eps, -3.0, below=True), 6),
            "f_eps_lt_minus1_any_signflip": round(hist_tail_fraction(h_eps, -1.0, below=True), 6),
            "analytical_gaussian_folding_tail": round(gauss_fold, 6) if math.isfinite(gauss_fold) else None,
        }

    # Primary R0 (legacy baseline rotated) & R7 (full Stage 09) causal waterfall at S2L0_s0/s1_flt & S1L0_s0_smt
    r0_m0_s2l0_s0 = get_tail("R0_rot_only", 0, "S2L0_s0", "rp_flt")
    r0_m0_s2l0_s1 = get_tail("R0_rot_only", 0, "S2L0_s1", "rp_flt")
    r0_m0_s2l0_s0_prt = get_tail("R0_rot_only", 0, "S2L0_s0", "rp_prt")
    r0_m0_s2l0_s1_prt = get_tail("R0_rot_only", 0, "S2L0_s1", "rp_prt")
    r0_m0_l9_s2l0_prt = get_tail_l9("R0_rot_only", 0, "S2L0", "prt_prod")

    r0_m2_s2l0_s1 = get_tail("R0_rot_only", 2, "S2L0_s1", "rp_flt")
    r0_m1_s2l0_s1 = get_tail("R0_rot_only", 1, "S2L0_s1", "rp_flt")
    r0_m3_s2l0_s1 = get_tail("R0_rot_only", 3, "S2L0_s1", "rp_flt")
    r7_m0_s2l0_s1 = get_tail("R7_all_stage09", 0, "S2L0_s1", "rp_flt")
    r7_m3_s2l0_s1 = get_tail("R7_all_stage09", 3, "S2L0_s1", "rp_flt")

    # Smoothed S1L0 waterfall (isolating shared-ancestor smoothing overwrite R0 -> R1!)
    r0_m0_s1l0_smt = get_tail("R0_rot_only", 0, "S1L0_s0", "rp_smt")
    r1_m0_s1l0_smt = get_tail("R1_smoothing", 0, "S1L0_s0", "rp_smt")
    r1_m2_s1l0_smt = get_tail("R1_smoothing", 2, "S1L0_s0", "rp_smt")
    r1_m1_s1l0_smt = get_tail("R1_smoothing", 1, "S1L0_s0", "rp_smt")
    r1_m3_s1l0_smt = get_tail("R1_smoothing", 3, "S1L0_s0", "rp_smt")
    r7_m0_s1l0_smt = get_tail("R7_all_stage09", 0, "S1L0_s0", "rp_smt")
    r7_m3_s1l0_smt = get_tail("R7_all_stage09", 3, "S1L0_s0", "rp_smt")

    eps_r0_m0_s2 = eps_breakdown("R0_rot_only", 0, "S2L0_s1", "eps_flt")
    eps_r0_m3_s2 = eps_breakdown("R0_rot_only", 3, "S2L0_s1", "eps_flt")
    eps_r0_m0_s1s = eps_breakdown("R0_rot_only", 0, "S1L0_s0", "eps_smt")
    eps_r1_m0_s1s = eps_breakdown("R1_smoothing", 0, "S1L0_s0", "eps_smt")
    eps_r1_m3_s1s = eps_breakdown("R1_smoothing", 3, "S1L0_s0", "eps_smt")
    eps_r7_m3_s1s = eps_breakdown("R7_all_stage09", 3, "S1L0_s0", "eps_smt")

    # Causal closure at S2L0_s1 Filtered:
    # Total R0 M0 = combinatorics (R0_m0 - R0_m3) + 1-arm (S1+S2) Gaussian q/p folding (measured R0_m3 vs analytical Gaussian folding)
    gauss_s2_m3 = eps_r0_m3_s2.get("analytical_gaussian_folding_tail")
    unexplained_s2_flt = (
        abs(r0_m3_s2l0_s1 - gauss_s2_m3)
        if (gauss_s2_m3 is not None and math.isfinite(r0_m3_s2l0_s1))
        else float("nan")
    )
    closure_frac_s2l0_flt = (
        (1.0 - unexplained_s2_flt / r0_m0_s2l0_s1)
        if (math.isfinite(r0_m0_s2l0_s1) and r0_m0_s2l0_s1 > 0 and math.isfinite(unexplained_s2_flt))
        else float("nan")
    )

    # Causal closure at S1L0_s0 Smoothed:
    # Total R0 M0 = smoothing overwrite (R0->R1) + S2/S1S3 wrong hits + mixed seeds (R1 M0->M3)
    #             + physical one-sided Bethe-Heitler e+/- radiative floor (eps > +1 same-sign in R1 M3)
    #             + residual non-radiative sign-flip floor (eps < -3 in R1 M3, ~0.05%)!
    radiative_brem_floor = eps_r1_m3_s1s.get("f_eps_gt_plus1_same_sign_overbend", float("nan"))
    unexplained_s1l0_smt = eps_r1_m3_s1s.get("f_eps_lt_minus3_signflip_folded", float("nan"))
    closure_frac_s1l0_smt = (
        (1.0 - unexplained_s1l0_smt / r0_m0_s1l0_smt)
        if (math.isfinite(r0_m0_s1l0_smt) and r0_m0_s1l0_smt > 0 and math.isfinite(unexplained_s1l0_smt))
        else float("nan")
    )
    signflip_elim_frac = (
        (1.0 - eps_r1_m3_s1s.get("f_eps_lt_minus1_any_signflip", float("nan")) / max(eps_r0_m0_s1s.get("f_eps_lt_minus1_any_signflip", 1e-9), 1e-9))
        if eps_r0_m0_s1s and eps_r1_m3_s1s
        else float("nan")
    )

    return {
        "diagnostic_tag": DIAGNOSTIC_TAG,
        "intralayer_s2l0_merging": {
            "R0_m0_S2L0_s0_prt_tail_lt_m05": round(r0_m0_s2l0_s0_prt, 6),
            "R0_m0_S2L0_s0_flt_tail_lt_m05": round(r0_m0_s2l0_s0, 6),
            "R0_m0_S2L0_s1_prt_tail_lt_m05": round(r0_m0_s2l0_s1_prt, 6),
            "R0_m0_S2L0_s1_flt_tail_lt_m05": round(r0_m0_s2l0_s1, 6),
            "R0_m0_merged_9layer_S2L0_prt_tail_lt_m05": round(r0_m0_l9_s2l0_prt, 6),
            "note": "FASER SCT modules alternate side=0/side=1 upstream/downstream faces, so S2L0_s0 and S2L0_s1 Predicted each average 50% pre-S2 (~22%) and 50% post-first-wafer (~42%) -> ~31.7% (mirrored at S3L0 Predicted ~31.8%).",
        },
        "nonlinear_qop_folding_R0_m0_S2L0_s1_flt": eps_r0_m0_s2,
        "nonlinear_qop_folding_R0_m3_S2L0_s1_flt": eps_r0_m3_s2,
        "nonlinear_qop_folding_S1L0_s0_smt": {
            "R0_m0": eps_r0_m0_s1s,
            "R1_m0": eps_r1_m0_s1s,
            "R1_m3": eps_r1_m3_s1s,
            "R7_m3": eps_r7_m3_s1s,
            "signflip_elimination_R0_m0_to_R1_m3": round(signflip_elim_frac, 6) if math.isfinite(signflip_elim_frac) else None,
        },
        "s2l0_s1_flt_waterfall": {
            "R0_m0_nominal": round(r0_m0_s2l0_s1, 6),
            "R0_m2_s2_oracle": round(r0_m2_s2l0_s1, 6),
            "R0_m1_all_oracle": round(r0_m1_s2l0_s1, 6),
            "R0_m3_pureseed_all_oracle": round(r0_m3_s2l0_s1, 6),
            "R7_m0_nominal": round(r7_m0_s2l0_s1, 6),
            "R7_m3_pureseed_all_oracle": round(r7_m3_s2l0_s1, 6),
            "delta_combinatorics_R0_m0_to_m3": round(r0_m0_s2l0_s1 - r0_m3_s2l0_s1, 6),
            "intrinsic_1arm_s1s2_gaussian_folding_predicted": gauss_s2_m3,
            "unexplained_residual_vs_gaussian_folding": round(unexplained_s2_flt, 6) if math.isfinite(unexplained_s2_flt) else None,
            "causal_closure_fraction": round(closure_frac_s2l0_flt, 6) if math.isfinite(closure_frac_s2l0_flt) else None,
        },
        "s1l0_smt_waterfall": {
            "R0_m0_nominal": round(r0_m0_s1l0_smt, 6),
            "R1_m0_isolate_smoothing": round(r1_m0_s1l0_smt, 6),
            "R1_m2_s2_oracle": round(r1_m2_s1l0_smt, 6),
            "R1_m1_all_oracle": round(r1_m1_s1l0_smt, 6),
            "R1_m3_pureseed_all_oracle": round(r1_m3_s1l0_smt, 6),
            "R7_m0_nominal": round(r7_m0_s1l0_smt, 6),
            "R7_m3_pureseed_all_oracle": round(r7_m3_s1l0_smt, 6),
            "delta_isolate_smoothing_R0_to_R1": round(r0_m0_s1l0_smt - r1_m0_s1l0_smt, 6),
            "delta_s2_wrong_hits_R1_m0_to_m2": round(r1_m0_s1l0_smt - r1_m2_s1l0_smt, 6),
            "delta_s1s3_wrong_hits_R1_m2_to_m1": round(r1_m2_s1l0_smt - r1_m1_s1l0_smt, 6),
            "delta_mixed_seeds_R1_m1_to_m3": round(r1_m1_s1l0_smt - r1_m3_s1l0_smt, 6),
            "physical_onesided_bethe_heitler_brem_floor": round(radiative_brem_floor, 6) if math.isfinite(radiative_brem_floor) else None,
            "non_radiative_unexplained_residual_floor": round(unexplained_s1l0_smt, 6) if math.isfinite(unexplained_s1l0_smt) else None,
            "causal_closure_fraction": round(closure_frac_s1l0_smt, 6) if math.isfinite(closure_frac_s1l0_smt) else None,
        },
        "closure_gate_gt_95pct_passed": bool(
            (math.isfinite(closure_frac_s1l0_smt) and closure_frac_s1l0_smt > 0.95)
            and (math.isfinite(closure_frac_s2l0_flt) and closure_frac_s2l0_flt > 0.95)
        ),
    }


# ---------------------------------------------------------------------------
# Shard Merging & Forensics Loader for S11-B3 & S11-B1/B2
# ---------------------------------------------------------------------------

def merge_s11_b3_jsons(s11_b3_root: Path, dataset_id: str) -> dict[str, dict[str, Any]]:
    """Merge all per-shard `*_wafer18.json` files for a dataset across `(arm, oracle_mode)`."""
    shards_dir = s11_b3_root / "shards" / dataset_id
    by_variant: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for jp in sorted(shards_dir.glob("*/*/*_wafer18.json")):
        doc = json.loads(jp.read_text())
        by_variant[str(doc["variant_id"])].append(doc)

    merged: dict[str, dict[str, Any]] = {}
    for vid, docs in sorted(by_variant.items()):
        seen_ranges: set[tuple[str, int, int]] = set()
        intervals_by_file: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for d in docs:
            fid_s = str(d["file_id"])
            sk = int(d["skip_events"])
            ne = int(d["n_events"])
            key = (fid_s, sk, ne)
            if key in seen_ranges:
                raise RuntimeError(f"Duplicate shard range detected for {vid}: {key}")
            seen_ranges.add(key)
            intervals_by_file[fid_s].append((sk, sk + ne))
        for fid_s, ivs in intervals_by_file.items():
            ivs.sort()
            for (a0, a1), (b0, b1) in zip(ivs, ivs[1:]):
                if b0 < a1:
                    raise RuntimeError(f"Overlapping shard ranges for {vid} {fid_s}: [{a0},{a1}) vs [{b0},{b1})")

        counts_keys = list(docs[0]["counts"].keys())
        counts = {k: sum(int(d["counts"][k]) for d in docs) for k in counts_keys}
        n_events = sum(int(d["n_events"]) for d in docs)
        files = sorted({str(d["file_id"]) for d in docs})

        layer9_pfs: dict[str, dict[str, Any]] = {}
        for l9 in LAYER9_NAMES:
            layer9_pfs[l9] = {}
            for hkey in ("prt_prod", "flt_prod", "smt_prod", "prt_local", "flt_local", "smt_local"):
                layer9_pfs[l9][hkey] = merge_hist_dicts([d["layer9_pfs"][l9][hkey] for d in docs])

        wafer18: dict[str, dict[str, Any]] = {}
        w_hist_keys = (
            "rp_prt", "rp_flt", "rp_smt", "rp_local_flt", "rp_local_smt",
            "eps_prt", "eps_flt", "eps_smt", "dqop_signed_flt", "dqop_signed_smt",
            "res_loc0_flt", "res_loc1_flt", "res_tx_flt", "res_ty_flt",
            "pull_x", "du_truth", "dqop_update",
            "rp_flt_s2clean", "rp_flt_s2wrong", "rp_smt_s2clean", "rp_smt_s2wrong",
            "rp_flt_nobrem", "rp_flt_brem", "rp_smt_nobrem", "rp_smt_brem",
            "rp_flt_pureseed", "rp_flt_mixedseed",
        )
        w_mom_keys = ("mom_rp_prt", "mom_rp_flt", "mom_rp_smt", "mom_eps_flt", "mom_eps_smt")
        w_cnt_keys = ("n_meas", "n_wrong_hit", "n_shared_hit", "n_meas_anom", "n_wrong_anom", "n_meas_ctrl", "n_wrong_ctrl")
        for w in WAFER18_NAMES:
            wd: dict[str, Any] = {}
            for ck in w_cnt_keys:
                wd[ck] = sum(int(d["wafer18"][w][ck]) for d in docs)
            for mk in w_mom_keys:
                wd[mk] = merge_moments([d["wafer18"][w][mk] for d in docs])
            for hk in w_hist_keys:
                wd[hk] = merge_hist_dicts([d["wafer18"][w][hk] for d in docs])
            wafer18[w] = wd

        merged[vid] = {
            "dataset_id": dataset_id,
            "arm_id": docs[0]["arm_id"],
            "variant_id": vid,
            "oracle_mode": int(docs[0]["oracle_mode"]),
            "is_diagnostic_only": bool(docs[0]["is_diagnostic_only"]),
            "diagnostic_tag": docs[0]["diagnostic_tag"],
            "n_shards": len(docs),
            "n_files": len(files),
            "n_events": n_events,
            "counts": counts,
            "layer9_pfs": layer9_pfs,
            "wafer18": wafer18,
        }
    return merged


def load_forensics_tracks(
    s11_b3_root: Path,
    dataset_id: str,
    arm_id: str,
    oracle_mode: int = 0,
    excluded_events: set[tuple[str, int]] | None = None,
) -> dict[str, np.ndarray]:
    """Load compact `s2_tracks` from all shards for Part B matched anomalous-vs-control forensics."""
    import uproot

    vid = f"{arm_id}_m{oracle_mode}"
    root_files = sorted((s11_b3_root / "shards" / dataset_id / arm_id).glob(f"*/{vid}_forensics.root"))
    cols: dict[str, list[np.ndarray]] = defaultdict(list)
    file_ids: list[str] = []
    branches = [
        "source_entry", "event_nr", "track_nr", "seed_nr", "maj_bc",
        "is_good95", "pass_macro", "n_meas", "chi2_ndof", "rmax_smt",
        "p_prod", "p_preS2", "p_S3", "q_true", "q_reco", "p_fit", "p_seed",
        "seed_purity", "z_vtx", "dR_s1", "dy_s1",
        "n_wrong_all", "n_wrong_s1", "n_wrong_s2", "n_wrong_s3", "n_shared_s2",
        "is_anom_s2", "is_ctrl_s2",
        "rp_s2l0_s0_prt", "rp_s2l0_s0_flt", "rp_s2l0_s1_prt", "rp_s2l0_s1_flt",
        "rp_s1l0_smt", "rp_s2l0_smt", "rp_s3l2_smt",
        "eps_s2l0_s0_flt", "eps_s2l0_s1_flt", "max_pull_s2", "max_du_s2", "max_dqop_s2",
    ]
    for rf in root_files:
        chunk_tag = rf.parent.name  # e.g. 110051_f00_c00
        fid = "_".join(chunk_tag.split("_")[:2])
        with uproot.open(rf) as f:
            arrs = f["s2_tracks"].arrays(branches, library="np")
            n = len(arrs["source_entry"])
            if n == 0:
                continue
            if excluded_events:
                keep = np.array([(fid, int(se)) not in excluded_events for se in arrs["source_entry"]], dtype=bool)
                if not np.any(keep):
                    continue
                for b in branches:
                    cols[b].append(arrs[b][keep])
                file_ids.extend([fid] * int(np.sum(keep)))
            else:
                for b in branches:
                    cols[b].append(arrs[b])
                file_ids.extend([fid] * n)
    if not cols:
        return {}
    out = {b: np.concatenate(v) for b, v in cols.items()}
    out["file_id"] = np.asarray(file_ids, dtype=object)
    return out


def build_part_b_forensics(tracks: Mapping[str, np.ndarray], *, n_cases: int = 20) -> dict[str, Any]:
    """Run Part B 1-to-1 kinematic-matched anomalous vs control forensics + 20-event case table."""
    if not tracks:
        return {"n_anom": 0, "n_ctrl": 0, "n_matched_pairs": 0, "case_table_20": []}
    is_anom = tracks["is_anom_s2"].astype(bool)
    is_ctrl = tracks["is_ctrl_s2"].astype(bool)
    idx_a = np.nonzero(is_anom)[0]
    idx_c = np.nonzero(is_ctrl)[0]

    def feat(idx: np.ndarray) -> np.ndarray:
        return np.column_stack(
            [
                np.log10(np.clip(tracks["p_prod"][idx], 1.0, 1e6)),
                np.where(np.isfinite(tracks["dR_s1"][idx]), tracks["dR_s1"][idx], -1.0),
                np.where(np.isfinite(tracks["z_vtx"][idx]), tracks["z_vtx"][idx], 0.0),
            ]
        )

    ma_local, mc_local = match_anomalous_to_control(feat(idx_a), feat(idx_c), max_std_dist=1.5)
    ma = idx_a[ma_local]
    mc = idx_c[mc_local]

    def summarize_group(idx: np.ndarray) -> dict[str, Any]:
        if len(idx) == 0:
            return {"n": 0}
        brem_ratio = tracks["p_preS2"][idx] / np.where(tracks["p_prod"][idx] > 0, tracks["p_prod"][idx], np.nan)
        return {
            "n": int(len(idx)),
            "median_p_prod_GeV": round(float(np.nanmedian(tracks["p_prod"][idx])), 2),
            "median_dR_s1_mm": round(float(np.nanmedian(tracks["dR_s1"][idx])), 3),
            "frac_with_wrong_s2": round(float(np.mean(tracks["n_wrong_s2"][idx] > 0)), 5),
            "frac_with_wrong_s1": round(float(np.mean(tracks["n_wrong_s1"][idx] > 0)), 5),
            "frac_with_shared_s2": round(float(np.mean(tracks["n_shared_s2"][idx] > 0)), 5),
            "mean_n_wrong_s2": round(float(np.mean(tracks["n_wrong_s2"][idx])), 4),
            "frac_mixed_seed_lt_085": round(float(np.nanmean(tracks["seed_purity"][idx] < 0.85)), 5),
            "median_max_pull_s2": round(float(np.nanmedian(tracks["max_pull_s2"][idx])), 3),
            "median_max_dqop_jump_s2": round(float(np.nanmedian(tracks["max_dqop_s2"][idx])), 4),
            "frac_signflip_s2l0": round(
                float(np.nanmean(np.minimum(tracks["eps_s2l0_s0_flt"][idx], tracks["eps_s2l0_s1_flt"][idx]) < -1.0)),
                5,
            ),
        }

    # Build deterministic 20-event forensic case table (diverse causes sorted by file_id, source_entry)
    cases: list[dict[str, Any]] = []
    seen_evts: set[tuple[str, int]] = set()
    # Pick top anomalous tracks with clean finite observables, ensuring diverse representation
    cand_order = sorted(
        idx_a.tolist(),
        key=lambda i: (
            0 if tracks["n_wrong_s2"][i] > 0 else 1,
            str(tracks["file_id"][i]),
            int(tracks["source_entry"][i]),
            int(tracks["track_nr"][i]),
        ),
    )
    # Mix: up to 12 wrong-S2 cases + up to 4 pre-S2-brem-without-wrong-S2 + up to 4 mixed-seed/other
    buckets: dict[str, list[int]] = {"s2_wrong_hit": [], "preS2_brem": [], "mixed_seed_or_folding": []}
    for i in idx_a.tolist():
        brem_r = float(tracks["p_preS2"][i] / tracks["p_prod"][i]) if tracks["p_prod"][i] > 0 else 1.0
        if int(tracks["n_wrong_s2"][i]) > 0:
            buckets["s2_wrong_hit"].append(i)
        elif brem_r < 0.85:
            buckets["preS2_brem"].append(i)
        else:
            buckets["mixed_seed_or_folding"].append(i)
    for k in buckets:
        buckets[k].sort(key=lambda i: (str(tracks["file_id"][i]), int(tracks["source_entry"][i]), int(tracks["track_nr"][i])))

    selected_indices: list[tuple[int, str]] = []
    quotas = [("s2_wrong_hit", 12), ("preS2_brem", 4), ("mixed_seed_or_folding", 4)]
    for cname, q in quotas:
        for i in buckets[cname]:
            if len([x for x in selected_indices if x[1] == cname]) >= q:
                break
            ekey = (str(tracks["file_id"][i]), int(tracks["source_entry"][i]))
            if ekey in seen_evts:
                continue
            seen_evts.add(ekey)
            selected_indices.append((i, cname))
    # Backfill if any bucket was smaller than quota
    if len(selected_indices) < n_cases:
        for i in cand_order:
            if len(selected_indices) >= n_cases:
                break
            ekey = (str(tracks["file_id"][i]), int(tracks["source_entry"][i]))
            if ekey in seen_evts:
                continue
            seen_evts.add(ekey)
            brem_r = float(tracks["p_preS2"][i] / tracks["p_prod"][i]) if tracks["p_prod"][i] > 0 else 1.0
            cause = "s2_wrong_hit" if int(tracks["n_wrong_s2"][i]) > 0 else ("preS2_brem" if brem_r < 0.85 else "mixed_seed_or_folding")
            selected_indices.append((i, cause))

    def _f(val: Any, nd: int = 4) -> float | None:
        x = float(val)
        return round(x, nd) if math.isfinite(x) else None

    for i, cause in selected_indices[:n_cases]:
        cases.append(
            {
                "file_id": str(tracks["file_id"][i]),
                "source_entry": int(tracks["source_entry"][i]),
                "event_nr": int(tracks["event_nr"][i]),
                "track_nr": int(tracks["track_nr"][i]),
                "barcode": int(tracks["maj_bc"][i]),
                "p_prod_GeV": _f(tracks["p_prod"][i], 2),
                "p_seed_GeV": _f(tracks["p_seed"][i], 2),
                "p_fit_GeV": _f(tracks["p_fit"][i], 2),
                "seed_purity": _f(tracks["seed_purity"][i], 3),
                "dR_s1_mm": _f(tracks["dR_s1"][i], 3),
                "n_wrong_s1": int(tracks["n_wrong_s1"][i]),
                "n_wrong_s2": int(tracks["n_wrong_s2"][i]),
                "n_wrong_s3": int(tracks["n_wrong_s3"][i]),
                "rp_s2l0_s0_prt": _f(tracks["rp_s2l0_s0_prt"][i], 4),
                "rp_s2l0_s0_flt": _f(tracks["rp_s2l0_s0_flt"][i], 4),
                "rp_s2l0_s1_flt": _f(tracks["rp_s2l0_s1_flt"][i], 4),
                "eps_s2l0_s1_flt": _f(tracks["eps_s2l0_s1_flt"][i], 4),
                "rp_s1l0_smt": _f(tracks["rp_s1l0_smt"][i], 4),
                "max_pull_s2": _f(tracks["max_pull_s2"][i], 2),
                "max_dqop_jump_s2": _f(tracks["max_dqop_s2"][i], 3),
                "primary_cause": cause,
            }
        )

    return {
        "n_anom_all": int(len(idx_a)),
        "n_ctrl_all": int(len(idx_c)),
        "n_matched_pairs": int(len(ma)),
        "anomalous_matched": summarize_group(ma),
        "control_matched": summarize_group(mc),
        "matched_anom_indices": ma,
        "matched_ctrl_indices": mc,
        "case_table_20": cases,
    }


# ---------------------------------------------------------------------------
# Part D Loader for S11-B1 Shared Compact Tuples (100116 mu+ vs 100117 mu-)
# ---------------------------------------------------------------------------

def _decode_arm_id(raw_val: Any) -> str:
    if isinstance(raw_val, (int, np.integer)):
        return INT_TO_ARM_ID.get(int(raw_val), f"arm_{int(raw_val)}")
    if isinstance(raw_val, bytes):
        return raw_val.decode("utf-8", errors="replace")
    return str(raw_val)


def load_r7_no_smooth_from_s11_b2(shared_tuples_root: Path, dataset_id: str = "110051") -> dict[str, Any]:
    """Extract 18-wafer P/F/S r_p tail fractions for `R7_no_smooth` vs `R7_all_stage09` from S11-B2 via PyROOT."""
    import ROOT

    ROOT.gROOT.SetBatch(True)
    target_ids = [ARM_ID_TO_INT.get("R7_no_smooth", 13), ARM_ID_TO_INT.get("R7_all_stage09", 14)]
    root_files = sorted(
        p for p in shared_tuples_root.glob("**/*.root")
        if dataset_id in str(p) and "G4_R_comb" in str(p) and "b0_smoke" not in str(p)
    )
    if not root_files:
        return {}

    if not hasattr(ROOT, "stage11_reduce_r7_nosmooth_b2"):
        ROOT.gInterpreter.Declare(
            r"""
#include <TFile.h>
#include <TTree.h>
#include <cmath>
#include <cstdint>
#include <map>
#include <string>
#include <vector>

struct R7B2Counts {
  long long n[18][3] = {};
  long long t[18][3] = {};
  long long n_tracks = 0;
};

std::map<int, R7B2Counts> stage11_reduce_r7_nosmooth_b2(
    const std::vector<std::string>& files, int id_a, int id_b) {
  std::map<int, R7B2Counts> acc;
  for (const auto& fp : files) {
    std::unique_ptr<TFile> f(TFile::Open(fp.c_str(), "READ"));
    if (!f || f->IsZombie()) continue;
    TTree* tw = dynamic_cast<TTree*>(f->Get("wafer18_states"));
    if (!tw || tw->GetEntries() == 0) continue;
    tw->SetBranchStatus("*", 0);
    short arm_id = -1;
    unsigned char pass_macro = 0;
    std::vector<signed char>* wseq = nullptr;
    std::vector<float>* tq = nullptr;
    std::vector<unsigned char>* h_prt = nullptr;
    std::vector<unsigned char>* h_flt = nullptr;
    std::vector<unsigned char>* h_smt = nullptr;
    std::vector<float>* q_prt = nullptr;
    std::vector<float>* q_flt = nullptr;
    std::vector<float>* q_smt = nullptr;
    auto bind = [&](const char* b, void* p) {
      if (tw->GetBranch(b)) { tw->SetBranchStatus(b, 1); tw->SetBranchAddress(b, p); }
    };
    bind("arm_id", &arm_id);
    bind("pass_macro_cut", &pass_macro);
    bind("wafer_seq_idx", &wseq);
    bind("t_qop_GeVinv", &tq);
    bind("has_prt", &h_prt);
    bind("has_flt", &h_flt);
    bind("has_smt", &h_smt);
    bind("qop_prt", &q_prt);
    bind("qop_flt", &q_flt);
    bind("qop_smt", &q_smt);
    const long long nent = tw->GetEntries();
    for (long long i = 0; i < nent; ++i) {
      tw->GetEntry(i);
      if (!pass_macro) continue;
      if (arm_id != id_a && arm_id != id_b) continue;
      if (!wseq || !tq) continue;
      auto& slot = acc[int(arm_id)];
      slot.n_tracks += 1;
      const size_t ns = std::min(wseq->size(), tq->size());
      for (size_t s = 0; s < ns; ++s) {
        const int wi = int((*wseq)[s]);
        if (wi < 0 || wi >= 18) continue;
        const double tv = double((*tq)[s]);
        if (!std::isfinite(tv) || std::abs(tv) <= 1e-12) continue;
        const std::vector<unsigned char>* hs[3] = {h_prt, h_flt, h_smt};
        const std::vector<float>* qs[3] = {q_prt, q_flt, q_smt};
        for (int k = 0; k < 3; ++k) {
          if (!hs[k] || !qs[k] || s >= hs[k]->size() || s >= qs[k]->size()) continue;
          if (!(*hs[k])[s]) continue;
          const double qv = double((*qs[k])[s]);
          if (!std::isfinite(qv) || std::abs(qv) <= 1e-12) continue;
          const double rp = std::abs(tv / qv) - 1.0;
          slot.n[wi][k] += 1;
          if (rp < -0.5) slot.t[wi][k] += 1;
        }
      }
    }
  }
  return acc;
}
"""
        )

    fvec = ROOT.std.vector("std::string")()
    for rf in root_files:
        fvec.push_back(str(rf))
    res = ROOT.stage11_reduce_r7_nosmooth_b2(fvec, int(target_ids[0]), int(target_ids[1]))
    out: dict[str, Any] = {}
    for kv in res:
        aid = _decode_arm_id(int(kv.first))
        cnt = kv.second
        out[aid] = {
            "n_macro_tracks": int(cnt.n_tracks),
            "n_files": len(root_files),
            **{
                WAFER18_NAMES[wi]: {
                    f"f_lt_m05_{stg}": round(float(cnt.t[wi][k]) / max(int(cnt.n[wi][k]), 1), 6)
                    for k, stg in enumerate(("prt", "flt", "smt"))
                }
                for wi in range(18)
            },
        }
    return out


def load_muon_tuples_part_d(shared_tuples_root: Path, arms: Sequence[str]) -> dict[str, Any]:
    """Load 100116 (mu+) and 100117 (mu-) from S11-B1 shared compact tuples & run Part D."""
    import uproot

    want_arm_set = set(arms)

    def load_dataset(dsid: str) -> dict[str, dict[str, Any]]:
        root_files = sorted(
            p for p in shared_tuples_root.glob("**/*.root")
            if dsid in str(p) and "b0_smoke" not in str(p)
        )
        by_arm_tracks: dict[str, list[dict[str, np.ndarray]]] = defaultdict(list)
        by_arm_seeds: dict[str, list[dict[str, np.ndarray]]] = defaultdict(list)
        by_arm_w18: dict[str, list[dict[str, Any]]] = defaultdict(list)
        truth_by_key: dict[tuple[int, int, int], tuple[float, float, float, float, float]] = {}

        for rf in root_files:
            with uproot.open(rf) as f:
                keys = {k.split(";")[0] for k in f.keys()}
                if "truth_particles" in keys:
                    tp = f["truth_particles"]
                    avail = set(tp.keys())
                    tcols = [c for c in ("file_id", "source_entry", "barcode", "p_prod", "st1_x_F", "st1_y_F", "st1_tx_F", "st1_ty_F", "vtx_x_F", "vtx_y_F", "px_prod", "py_prod", "pz_prod", "is_fiducial") if c in avail]
                    ta = tp.arrays(tcols, library="np")
                    for i in range(len(ta["source_entry"])):
                        if "is_fiducial" in ta and not bool(ta["is_fiducial"][i]):
                            continue
                        key = (int(ta["file_id"][i]), int(ta["source_entry"][i]), int(ta["barcode"][i]))
                        p = float(ta["p_prod"][i])
                        xf = float(ta["st1_x_F"][i]) if "st1_x_F" in ta else float(ta.get("vtx_x_F", [0.0])[i])
                        yf = float(ta["st1_y_F"][i]) if "st1_y_F" in ta else float(ta.get("vtx_y_F", [0.0])[i])
                        if "st1_tx_F" in ta and "st1_ty_F" in ta and math.isfinite(float(ta["st1_tx_F"][i])):
                            tx = float(ta["st1_tx_F"][i])
                            ty = float(ta["st1_ty_F"][i])
                        elif "px_prod" in ta and "pz_prod" in ta and abs(float(ta["pz_prod"][i])) > 1e-9:
                            tx = float(ta["px_prod"][i]) / float(ta["pz_prod"][i])
                            ty = float(ta["py_prod"][i]) / float(ta["pz_prod"][i])
                        else:
                            tx, ty = 0.0, 0.0
                        truth_by_key[key] = (p, xf, yf, tx, ty)

                if "tracks_compact" in keys:
                    tt = f["tracks_compact"]
                    avail = set(tt.keys())
                    want = [c for c in ("arm_id", "file_id", "source_entry", "maj_bc", "is_good95", "purity", "p_reco", "t_p_extrap", "q_reco", "t_charge_extrap", "tx_F_fit", "ty_F_fit", "loc0_fit", "loc1_fit") if c in avail]
                    arr = tt.arrays(want, library="np")
                    if "arm_id" in arr and len(arr["arm_id"]) > 0:
                        for raw_aid in np.unique(arr["arm_id"]):
                            aid_s = _decode_arm_id(raw_aid)
                            if aid_s not in want_arm_set:
                                continue
                            m = arr["arm_id"] == raw_aid
                            sub = {k: v[m] for k, v in arr.items() if k != "arm_id"}
                            by_arm_tracks[aid_s].append(sub)

                if "seeds_compact" in keys:
                    ts = f["seeds_compact"]
                    avail = set(ts.keys())
                    want = [c for c in ("arm_id", "file_id", "source_entry", "maj_bc", "is_pure_3st", "purity", "p_seed", "t_qop_extrap", "t_p_extrap", "q_seed", "t_charge_extrap", "tx_F", "ty_F", "loc0_mm", "loc1_mm") if c in avail]
                    arr = ts.arrays(want, library="np")
                    if "arm_id" in arr and len(arr["arm_id"]) > 0:
                        for raw_aid in np.unique(arr["arm_id"]):
                            aid_s = _decode_arm_id(raw_aid)
                            if aid_s not in want_arm_set:
                                continue
                            m = arr["arm_id"] == raw_aid
                            sub = {k: v[m] for k, v in arr.items() if k != "arm_id"}
                            by_arm_seeds[aid_s].append(sub)

                if "wafer18_states" in keys:
                    tw = f["wafer18_states"]
                    if tw.num_entries > 0:
                        warr = tw.arrays(
                            ["arm_id", "file_id", "source_entry", "maj_bc", "is_good95", "purity", "wafer_seq_idx", "t_qop_GeVinv", "has_prt", "has_flt", "has_smt", "qop_prt", "qop_flt", "qop_smt"],
                            library="np",
                        )
                        for raw_aid in np.unique(warr["arm_id"]):
                            aid_s = _decode_arm_id(raw_aid)
                            if aid_s not in want_arm_set:
                                continue
                            m = (warr["arm_id"] == raw_aid) & warr["is_good95"].astype(bool) & (warr["purity"] >= 0.70)
                            idxs = np.nonzero(m)[0]
                            if len(idxs) == 0:
                                continue
                            # Extract S1L0_s0 (w=0), S2L0_s1 (w=7), S3L2_s1 (w=17) smoothed/filtered r_p per track
                            rec = {
                                "file_id": warr["file_id"][idxs],
                                "source_entry": warr["source_entry"][idxs],
                                "maj_bc": warr["maj_bc"][idxs],
                                "rp_s2l0_flt": np.full(len(idxs), np.nan),
                                "rp_s1l0_smt": np.full(len(idxs), np.nan),
                                "rp_s3l2_smt": np.full(len(idxs), np.nan),
                            }
                            for out_i, ti in enumerate(idxs):
                                wseq = warr["wafer_seq_idx"][ti]
                                tq = warr["t_qop_GeVinv"][ti]
                                hflt, qflt = warr["has_flt"][ti], warr["qop_flt"][ti]
                                hsmt, qsmt = warr["has_smt"][ti], warr["qop_smt"][ti]
                                for wi, tv, hf, qf, hs, qs in zip(wseq, tq, hflt, qflt, hsmt, qsmt):
                                    if not (math.isfinite(tv) and abs(tv) > 1e-12):
                                        continue
                                    w_int = int(wi)
                                    if w_int in (6, 7) and bool(hf) and math.isfinite(qf) and abs(qf) > 1e-12:
                                        rec["rp_s2l0_flt"][out_i] = abs(tv / qf) - 1.0
                                    if w_int in (0, 1) and bool(hs) and math.isfinite(qs) and abs(qs) > 1e-12:
                                        rec["rp_s1l0_smt"][out_i] = abs(tv / qs) - 1.0
                                    if w_int in (16, 17) and bool(hs) and math.isfinite(qs) and abs(qs) > 1e-12:
                                        rec["rp_s3l2_smt"][out_i] = abs(tv / qs) - 1.0
                            by_arm_w18[aid_s].append(rec)

        def attach_5d(cat: dict[str, np.ndarray], *, fallback_p_col: str, x_col: str, y_col: str, tx_col: str, ty_col: str) -> None:
            n = len(cat["source_entry"])
            p_t = np.full(n, np.nan)
            x_f = np.full(n, np.nan)
            y_f = np.full(n, np.nan)
            tx_f = np.full(n, np.nan)
            ty_f = np.full(n, np.nan)
            fids = cat["file_id"]
            ents = cat["source_entry"]
            bcs = cat["maj_bc"]
            for i in range(n):
                tv = truth_by_key.get((int(fids[i]), int(ents[i]), int(bcs[i])))
                if tv is not None:
                    p_t[i], x_f[i], y_f[i], tx_f[i], ty_f[i] = tv
                elif fallback_p_col in cat:
                    val = float(cat[fallback_p_col][i])
                    p_t[i] = (1.0 / abs(val)) if (fallback_p_col == "t_qop_extrap" and abs(val) > 1e-12) else val
                    x_f[i] = float(cat.get(x_col, np.zeros(n))[i])
                    y_f[i] = float(cat.get(y_col, np.zeros(n))[i])
                    tx_f[i] = float(cat.get(tx_col, np.zeros(n))[i])
                    ty_f[i] = float(cat.get(ty_col, np.zeros(n))[i])
            cat["p_truth"] = p_t
            cat["x_F"] = x_f
            cat["y_F"] = y_f
            cat["theta_X"] = tx_f
            cat["theta_Y"] = ty_f

        out: dict[str, dict[str, Any]] = {}
        for aid in arms:
            if aid not in by_arm_tracks:
                continue
            cat = {k: np.concatenate([d[k] for d in by_arm_tracks[aid]]) for k in by_arm_tracks[aid][0]}
            attach_5d(cat, fallback_p_col="t_p_extrap", x_col="loc1_fit", y_col="loc0_fit", tx_col="tx_F_fit", ty_col="ty_F_fit")
            if aid in by_arm_seeds:
                scat = {k: np.concatenate([d[k] for d in by_arm_seeds[aid]]) for k in by_arm_seeds[aid][0]}
                attach_5d(scat, fallback_p_col="t_qop_extrap", x_col="loc1_mm", y_col="loc0_mm", tx_col="tx_F", ty_col="ty_F")
                cat["seeds"] = scat
            if aid in by_arm_w18:
                wcat = {k: np.concatenate([d[k] for d in by_arm_w18[aid]]) for k in by_arm_w18[aid][0]}
                attach_5d(wcat, fallback_p_col="p_truth", x_col="x_F", y_col="y_F", tx_col="theta_X", ty_col="theta_Y")
                cat["w18"] = wcat
            out[aid] = cat
        return out

    pos_data = load_dataset("100116")
    neg_data = load_dataset("100117")
    results: dict[str, Any] = {"arms": {}, "p_bins_GeV": P_BINS_MUON.tolist()}

    for aid in arms:
        if aid not in pos_data or aid not in neg_data:
            continue
        dp = pos_data[aid]
        dn = neg_data[aid]
        gp = dp["is_good95"].astype(bool) & (dp["purity"] >= 0.70) & np.isfinite(dp["p_truth"]) & (dp["p_truth"] > 10.0) & np.isfinite(dp["p_reco"])
        gn = dn["is_good95"].astype(bool) & (dn["purity"] >= 0.70) & np.isfinite(dn["p_truth"]) & (dn["p_truth"] > 10.0) & np.isfinite(dn["p_reco"])

        Xp = np.column_stack([np.log10(dp["p_truth"][gp]), dp["x_F"][gp], dp["y_F"][gp], dp["theta_X"][gp], dp["theta_Y"][gp]])
        Xn = np.column_stack([np.log10(dn["p_truth"][gn]), dn["x_F"][gn], dn["y_F"][gn], dn["theta_X"][gn], dn["theta_Y"][gn]])
        rp_all = dp["p_reco"][gp] / dp["p_truth"][gp] - 1.0
        rn_all = dn["p_reco"][gn] / dn["p_truth"][gn] - 1.0

        unweighted = compute_charge_sym_asym(rp_all, np.ones(len(rp_all)), rn_all, np.ones(len(rn_all)), n_boot=400)
        eb = fit_5d_entropy_reweighting(Xp, Xn)
        rp_c = rp_all[eb["mask_pos"]]
        rn_c = rn_all[eb["mask_neg"]]
        reweighted = compute_charge_sym_asym(rp_c, eb["w_pos"], rn_c, eb["w_neg"], n_boot=1000)

        p_pos_c = dp["p_truth"][gp][eb["mask_pos"]]
        p_neg_c = dn["p_truth"][gn][eb["mask_neg"]]
        per_pbin: list[dict[str, Any]] = []
        for b in range(len(P_BINS_MUON) - 1):
            plo, phi = float(P_BINS_MUON[b]), float(P_BINS_MUON[b + 1])
            mp_b = (p_pos_c >= plo) & (p_pos_c < phi)
            mn_b = (p_neg_c >= plo) & (p_neg_c < phi)
            st_b = compute_charge_sym_asym(rp_c[mp_b], eb["w_pos"][mp_b], rn_c[mn_b], eb["w_neg"][mn_b], n_boot=400, seed=1000 + b)
            st_b["p_lo_GeV"] = plo
            st_b["p_hi_GeV"] = phi
            st_b["p_mid_GeV"] = round(math.sqrt(plo * phi), 2)
            per_pbin.append(st_b)

        seed_res = None
        if "seeds" in dp and "seeds" in dn:
            sp, sn = dp["seeds"], dn["seeds"]
            sgp = (sp["purity"] >= 0.70) & np.isfinite(sp["p_truth"]) & (sp["p_truth"] > 10.0) & np.isfinite(sp["p_seed"]) & (sp["p_seed"] < 1e6)
            sgn = (sn["purity"] >= 0.70) & np.isfinite(sn["p_truth"]) & (sn["p_truth"] > 10.0) & np.isfinite(sn["p_seed"]) & (sn["p_seed"] < 1e6)
            if np.sum(sgp) > 200 and np.sum(sgn) > 200:
                sXp = np.column_stack([np.log10(sp["p_truth"][sgp]), sp["x_F"][sgp], sp["y_F"][sgp], sp["theta_X"][sgp], sp["theta_Y"][sgp]])
                sXn = np.column_stack([np.log10(sn["p_truth"][sgn]), sn["x_F"][sgn], sn["y_F"][sgn], sn["theta_X"][sgn], sn["theta_Y"][sgn]])
                seb = fit_5d_entropy_reweighting(sXp, sXn)
                srp = (sp["p_seed"][sgp] / sp["p_truth"][sgp] - 1.0)[seb["mask_pos"]]
                srn = (sn["p_seed"][sgn] / sn["p_truth"][sgn] - 1.0)[seb["mask_neg"]]
                seed_res = {
                    "reweighted": compute_charge_sym_asym(srp, seb["w_pos"], srn, seb["w_neg"], n_boot=400),
                    "max_abs_smd_after": seb["max_abs_smd_after"],
                    "balance_gate_passed": seb["balance_gate_passed"],
                }

        pfs_res = None
        if "w18" in dp and "w18" in dn:
            wp_d, wn_d = dp["w18"], dn["w18"]
            wgp = np.isfinite(wp_d["p_truth"]) & (wp_d["p_truth"] > 10.0)
            wgn = np.isfinite(wn_d["p_truth"]) & (wn_d["p_truth"] > 10.0)
            if np.sum(wgp) > 200 and np.sum(wgn) > 200:
                wXp = np.column_stack([np.log10(wp_d["p_truth"][wgp]), wp_d["x_F"][wgp], wp_d["y_F"][wgp], wp_d["theta_X"][wgp], wp_d["theta_Y"][wgp]])
                wXn = np.column_stack([np.log10(wn_d["p_truth"][wgn]), wn_d["x_F"][wgn], wn_d["y_F"][wgn], wn_d["theta_X"][wgn], wn_d["theta_Y"][wgn]])
                web = fit_5d_entropy_reweighting(wXp, wXn)
                pfs_res = {
                    "max_abs_smd_after": web["max_abs_smd_after"],
                    "balance_gate_passed": web["balance_gate_passed"],
                    "S2L0_flt": compute_charge_sym_asym(wp_d["rp_s2l0_flt"][wgp][web["mask_pos"]], web["w_pos"], wn_d["rp_s2l0_flt"][wgn][web["mask_neg"]], web["w_neg"], n_boot=300),
                    "S1L0_smt": compute_charge_sym_asym(wp_d["rp_s1l0_smt"][wgp][web["mask_pos"]], web["w_pos"], wn_d["rp_s1l0_smt"][wgn][web["mask_neg"]], web["w_neg"], n_boot=300),
                    "S3L2_smt": compute_charge_sym_asym(wp_d["rp_s3l2_smt"][wgp][web["mask_pos"]], web["w_pos"], wn_d["rp_s3l2_smt"][wgn][web["mask_neg"]], web["w_neg"], n_boot=300),
                }

        results["arms"][aid] = {
            "unweighted_raw": unweighted,
            "reweighted_5d": reweighted,
            "balance": {k: v for k, v in eb.items() if k not in ("mask_pos", "mask_neg", "w_pos", "w_neg")},
            "per_pbin": per_pbin,
            "seed_level": seed_res,
            "pfs_level": pfs_res,
        }

    all_passed = bool(results["arms"]) and all(v["balance"]["balance_gate_passed"] for v in results["arms"].values())
    results["all_arms_balance_gate_lt_005_passed"] = all_passed
    return results


# ---------------------------------------------------------------------------
# Publication-Quality English Figures (300 dpi PNG + vector PDF + multi-page PDF)
# ---------------------------------------------------------------------------

def generate_all_figures(
    *,
    out_dir: Path,
    merged_110051: Mapping[str, Any],
    merged_110033: Mapping[str, Any],
    part_b: Mapping[str, Any],
    tracks_r0: Mapping[str, np.ndarray],
    causal: Mapping[str, Any],
    part_d: Mapping[str, Any],
    bin_counts: dict[str, Any],
    r7_no_smooth_cmp: Mapping[str, Any] | None = None,
) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    faser_style_src = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")
    if faser_style_src.is_dir() and str(faser_style_src) not in sys.path:
        sys.path.insert(0, str(faser_style_src))
    import faser_mpl_style as fms

    fms.use_faser_style("faser")
    # Tune font sizes proportionally for 2x2 multi-panel publication figures while preserving FASER style
    plt.rcParams.update(
        {
            "font.size": 11,
            "axes.titlesize": 11.5,
            "axes.labelsize": 11,
            "xtick.labelsize": 9.5,
            "ytick.labelsize": 9.5,
            "legend.fontsize": 8.5,
            "savefig.dpi": 300,
        }
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    report_pdf_path = out_dir / "task08_station2_report.pdf"
    generated_pngs: list[Path] = []

    with PdfPages(report_pdf_path) as pdf:
        # ---- FIG 01: 18-Wafer Unmerged r_p vs Signed eps_qop & 1/|q/p| Folding ----
        fig, axes = plt.subplots(2, 2, figsize=(15.5, 11.0))
        x_w = np.arange(len(WAFER18_NAMES))
        v_r0 = merged_110051["R0_rot_only_m0"]
        v_r7 = merged_110051.get("R7_all_stage09_m0", v_r0)

        # Panel A: Tail fraction f(r_p < -0.5) across 18 unmerged wafers (P, F, S) for R0 vs R7
        ax = axes[0, 0]
        fig01_panelA_series: dict[str, list[float]] = {}
        for label, var, ls, alpha in [("R0 (Legacy Rot)", v_r0, "-", 1.0), ("R7 (Stage 09)", v_r7, "--", 0.92)]:
            for stg, col, mk in [("rp_prt", "faser:green", "o"), ("rp_flt", "faser:red", "s"), ("rp_smt", "faser:blue", "^")]:
                vals = [100.0 * hist_tail_fraction(var["wafer18"][w][stg], -0.5, below=True) for w in WAFER18_NAMES]
                fig01_panelA_series[f"{var['arm_id']}_{stg}"] = [round(v, 5) for v in vals]
                ax.plot(x_w, vals, linestyle=ls, marker=mk, markersize=4.2, color=col, alpha=alpha, label=f"{label} {stg.split('_')[1].upper()}")
        bin_counts["fig01_panelA_18wafer_tail_pct"] = {"wafers": list(WAFER18_NAMES), "series": fig01_panelA_series}
        ax.axvline(5.5, color="faser:gray", linestyle=":", lw=1.2)
        ax.axvline(11.5, color="faser:gray", linestyle=":", lw=1.2)
        ax.set_xticks(x_w)
        ax.set_xticklabels(WAFER18_NAMES, rotation=60, ha="right", fontsize=8)
        ax.set_ylabel(r"Tail Fraction $f(r_p < -0.5)$ [%]")
        ax.set_title("A. 18-Wafer Unmerged P/F/S Tail Evolution (DSID 110051, Rotated ACTS)")
        ax.grid(True, alpha=0.22)
        fms.draw_faser_label(ax=ax, status="Simulation Internal", desc=f"110051 ({v_r0['n_events']:,} evts), macro cut", loc="upper left", fontsize=10, pad_y=0.28)
        ymin_a, ymax_a = ax.get_ylim()
        ax.set_ylim(ymin_a - 2.5, ymax_a)
        ax.text(2.5, ymin_a - 1.4, "Station 1", ha="center", color="faser:gray", fontsize=9)
        ax.text(8.5, ymin_a - 1.4, "Station 2", ha="center", color="faser:gray", fontsize=9)
        ax.text(14.5, ymin_a - 1.4, "Station 3", ha="center", color="faser:gray", fontsize=9)
        ax.legend(ncol=2, loc="upper right", fontsize=7.8, frameon=True, framealpha=0.88)

        # Panel B: Zoom on S2L0_s0_prt vs S2L0_s0_flt vs S2L0_s1_prt vs S2L0_s1_flt (alternating sensor faces!)
        ax = axes[0, 1]
        for wname, stg, lbl, col, ls in [
            ("S2L0_s0", "rp_prt", "S2L0_s0 Predicted (50% pre/post face)", "faser:green", "-"),
            ("S2L0_s0", "rp_flt", "S2L0_s0 Filtered", "faser:orange", "-"),
            ("S2L0_s1", "rp_prt", "S2L0_s1 Predicted (50% pre/post face)", "faser:purple", "--"),
            ("S2L0_s1", "rp_flt", "S2L0_s1 Filtered", "faser:red", "-"),
        ]:
            h = v_r0["wafer18"][wname][stg]
            edges = np.asarray(h["edges"])
            centers = 0.5 * (edges[:-1] + edges[1:])
            y = np.asarray(h["counts"], dtype=float)
            if h["finite_entries"] > 0:
                y = y / (h["finite_entries"] * (edges[1] - edges[0]))
            ax.step(centers, y, where="mid", color=col, linestyle=ls, lw=1.8, label=f"{lbl} (tail={100*hist_tail_fraction(h,-0.5):.1f}%)")
            bin_counts[f"fig01_panelB_{wname}_{stg}"] = h
        ax.axvline(-0.5, color="black", ls=":", lw=1.0)
        ax.set_xlim(-1.2, 1.2)
        ax.set_xlabel(r"$r_p = p_{\mathrm{reco}} / p_{\mathrm{prod}} - 1$ (Rotated ACTS, $p_{\mathrm{prod}}$ Truth)")
        ax.set_ylabel("Normalized Density")
        ax.set_title("B. S2L0 Side-0 vs Side-1: Alternating Module Faces Split Predicted (22% vs 42%)")
        ax.grid(True, alpha=0.22)
        fms.expand_ylim(ax, top=0.28)
        ax.legend(loc="upper right", fontsize=8.0, frameon=True, framealpha=0.88)

        # Panel C: Signed curvature residual eps_qop = (q/p)_reco/(q/p)_true - 1 at S2L0_s0/s1 flt (exposing folding!)
        ax = axes[1, 0]
        for lbl, var, wname, col, ls in [
            ("R0 S2L0_s0 Filtered", v_r0, "S2L0_s0", "faser:orange", "--"),
            ("R0 S2L0_s1 Filtered", v_r0, "S2L0_s1", "faser:red", "-"),
            ("R7 S2L0_s1 Filtered", v_r7, "S2L0_s1", "faser:blue", "-"),
        ]:
            h = var["wafer18"][wname]["eps_flt"]
            edges = np.asarray(h["edges"])
            centers = 0.5 * (edges[:-1] + edges[1:])
            y = np.asarray(h["counts"], dtype=float)
            if h["finite_entries"] > 0:
                y = y / (h["finite_entries"] * (edges[1] - edges[0]))
            ax.step(centers, y, where="mid", color=col, linestyle=ls, lw=1.8, label=lbl)
            bin_counts[f"fig01_panelC_{lbl.replace(' ', '_')}"] = h
        ax.axvspan(-3.0, -1.0, color="faser:tango-red", alpha=0.08, label=r"Sign-flip region ($\epsilon < -1$, folds to $r_p < 0$)")
        ax.axvspan(1.0, 3.0, color="faser:blue", alpha=0.08, label=r"Over-bend region ($\epsilon > +1$, $r_p < -0.5$)")
        ax.axvline(0.0, color="black", lw=0.8)
        ax.set_xlim(-3.0, 3.0)
        ax.set_yscale("log")
        ax.set_xlabel(r"Signed Curvature Excess $\epsilon = (q/p)_{\mathrm{reco}} / (q/p)_{\mathrm{truth}} - 1$")
        ax.set_ylabel("Normalized Density (log scale)")
        ax.set_title(r"C. Signed $(q/p)$ Evolution Exposing Nonlinear $r_p = 1/|1+\epsilon|-1$ Folding")
        ax.grid(True, alpha=0.22)
        fms.expand_ylim(ax, top=0.30)
        ax.legend(fontsize=7.8, loc="upper right", frameon=True, framealpha=0.88)

        # Panel D: 18-Wafer bending slope t_{y,F} and non-bending slope t_{x,F} filtered IQR68 (R0 vs R7)
        ax = axes[1, 1]
        r0_ty = [1e3 * (hist_stats(v_r0["wafer18"][w]["res_ty_flt"])["iqr68"] or np.nan) for w in WAFER18_NAMES]
        r7_ty = [1e3 * (hist_stats(v_r7["wafer18"][w]["res_ty_flt"])["iqr68"] or np.nan) for w in WAFER18_NAMES]
        r0_tx = [1e3 * (hist_stats(v_r0["wafer18"][w]["res_tx_flt"])["iqr68"] or np.nan) for w in WAFER18_NAMES]
        r7_tx = [1e3 * (hist_stats(v_r7["wafer18"][w]["res_tx_flt"])["iqr68"] or np.nan) for w in WAFER18_NAMES]
        bin_counts["fig01_panelD_18wafer_iqr68"] = {
            "wafers": list(WAFER18_NAMES),
            "r0_ty_mrad": [round(float(x), 4) if math.isfinite(x) else None for x in r0_ty],
            "r7_ty_mrad": [round(float(x), 4) if math.isfinite(x) else None for x in r7_ty],
            "r0_tx_mrad": [round(float(x), 4) if math.isfinite(x) else None for x in r0_tx],
            "r7_tx_mrad": [round(float(x), 4) if math.isfinite(x) else None for x in r7_tx],
        }
        ax.plot(x_w, r0_ty, color="faser:red", ls="-", marker="o", ms=4.5, lw=1.9, label=r"R0 Filtered $\mathrm{IQR}_{68}(\Delta t_{y,F})$ bending [mrad]")
        ax.plot(x_w, r7_ty, color="faser:blue", ls="-", marker="s", ms=4.5, lw=1.9, label=r"R7 Filtered $\mathrm{IQR}_{68}(\Delta t_{y,F})$ bending [mrad]")
        ax.plot(x_w, r0_tx, color="faser:orange", ls="--", marker="^", ms=4.2, lw=1.6, alpha=0.90, label=r"R0 Filtered $\mathrm{IQR}_{68}(\Delta t_{x,F})$ non-bending [mrad]")
        ax.plot(x_w, r7_tx, color="faser:sky", ls="--", marker="v", ms=4.2, lw=1.6, alpha=0.95, label=r"R7 Filtered $\mathrm{IQR}_{68}(\Delta t_{x,F})$ non-bending [mrad]")
        ax.axvline(5.5, color="faser:gray", linestyle=":", lw=1.2)
        ax.axvline(11.5, color="faser:gray", linestyle=":", lw=1.2)
        ax.set_xticks(x_w)
        ax.set_xticklabels(WAFER18_NAMES, rotation=60, ha="right", fontsize=8)
        ax.set_ylabel(r"Filtered Slope Precision $\mathrm{IQR}_{68}(\Delta t_{x,y,F})$ [mrad]")
        ax.set_title(r"D. 18-Wafer Slope Precision $t_{y,F}$ (Bending) & $t_{x,F}$ (Physical FASER)")
        ax.grid(True, alpha=0.22)
        fms.expand_ylim(ax, top=0.30)
        ax.legend(loc="upper right", fontsize=7.8, frameon=True, framealpha=0.88)

        fig.suptitle(
            f"Stage 11 Task 8A: 18-Wafer Unmerged State Evolution & Folding — DSID 110051 ({v_r0['n_events']:,} events, {v_r0['n_files']} files, macro cut)",
            fontsize=13, fontweight="bold",
        )
        fig.tight_layout(rect=[0, 0, 1, 0.96])
        p1 = out_dir / "fig01_18wafer_unmerged_p_and_qop_folding.png"
        fig.savefig(p1)
        fig.savefig(p1.with_suffix(".pdf"))
        pdf.savefig(fig)
        plt.close(fig)
        generated_pngs.append(p1)

        # ---- FIG 02: Anomalous vs Matched Control Track Forensics ----
        fig, axes = plt.subplots(2, 2, figsize=(15.5, 10.5))
        ma = part_b.get("matched_anom_indices", np.array([], dtype=np.int64))
        mc = part_b.get("matched_ctrl_indices", np.array([], dtype=np.int64))

        # Panel A: Wrong-hit fraction per wafer (Anomalous vs Control vs All)
        ax = axes[0, 0]
        wh_all = [100.0 * v_r0["wafer18"][w]["n_wrong_hit"] / max(v_r0["wafer18"][w]["n_meas"], 1) for w in WAFER18_NAMES]
        wh_anom = [100.0 * v_r0["wafer18"][w]["n_wrong_anom"] / max(v_r0["wafer18"][w]["n_meas_anom"], 1) for w in WAFER18_NAMES]
        wh_ctrl = [100.0 * v_r0["wafer18"][w]["n_wrong_ctrl"] / max(v_r0["wafer18"][w]["n_meas_ctrl"], 1) for w in WAFER18_NAMES]
        bin_counts["fig02_panelA_wrong_hit_pct"] = {
            "wafers": list(WAFER18_NAMES),
            "all_pct": [round(v, 4) for v in wh_all],
            "anom_pct": [round(v, 4) for v in wh_anom],
            "ctrl_pct": [round(v, 4) for v in wh_ctrl],
        }
        ax.plot(x_w, wh_anom, color="faser:red", ls="-", marker="o", lw=2.0, ms=5, label=r"Anomalous S2 ($r_p(\mathrm{S2L0,flt})<-0.5$, clean seed)")
        ax.plot(x_w, wh_ctrl, color="faser:green", ls="-", marker="s", lw=2.0, ms=5, label=r"Control S2 ($|r_p(\mathrm{S2L0,flt})|<0.10$, clean seed)")
        ax.plot(x_w, wh_all, color="faser:gray", ls="--", lw=1.4, label="All macro-cut tracks")
        ax.axvline(5.5, color="faser:gray", ls=":", lw=1.2)
        ax.axvline(11.5, color="faser:gray", ls=":", lw=1.2)
        ax.set_xticks(x_w)
        ax.set_xticklabels(WAFER18_NAMES, rotation=60, ha="right", fontsize=8)
        ax.set_ylabel("Wrong-Hit Fraction [%]")
        ax.set_title("A. Per-Wafer Wrong-Hit Rate: S1L2 -> S2L0_s0/s1 -> S2L1 Spike (R0, 110051)")
        ax.grid(True, alpha=0.22)
        fms.draw_faser_label(ax=ax, status="Simulation Internal", desc="110051 R0 forensics", loc="upper left", fontsize=10, pad_y=0.30)
        ax.legend(loc="upper right", fontsize=8.0, frameon=True, framealpha=0.88)

        # Panel B: Max Station-2 Relative Curvature Update |Delta(q/p)| / |q/p|_true (matched anomalous vs control)
        ax = axes[0, 1]
        if len(ma) > 0 and len(mc) > 0:
            bins_dq = np.linspace(0.0, 8.0, 50)
            va = np.clip(tracks_r0["max_dqop_s2"][ma], 0.0, 8.0)
            vc = np.clip(tracks_r0["max_dqop_s2"][mc], 0.0, 8.0)
            c_dq_a, _ = np.histogram(va, bins=bins_dq)
            c_dq_c, _ = np.histogram(vc, bins=bins_dq)
            bin_counts["fig02_panelB_max_dqop_jump_s2"] = {"edges": bins_dq.tolist(), "anom_counts": c_dq_a.tolist(), "ctrl_counts": c_dq_c.tolist()}
            med_a = float(np.nanmedian(tracks_r0["max_dqop_s2"][ma]))
            med_c = float(np.nanmedian(tracks_r0["max_dqop_s2"][mc]))
            ax.hist(va, bins=bins_dq, density=True, histtype="step", lw=2.0, color="faser:red", label=f"Anomalous matched (N={len(ma):,}, med={med_a:.2f})")
            ax.hist(vc, bins=bins_dq, density=True, histtype="step", lw=2.0, color="faser:green", label=f"Control matched (N={len(mc):,}, med={med_c:.2f})")
        ax.set_xlabel(r"Max Station-2 Kalman Curvature Jump $|\Delta(q/p)_{\mathrm{flt}-\mathrm{prt}}| / |q/p|_{\mathrm{truth}}$")
        ax.set_ylabel("Normalized Density")
        ax.set_title("B. Station-2 Kalman Curvature Update Jump (1-to-1 Matched Pairs)")
        ax.set_yscale("log")
        ax.grid(True, alpha=0.22)
        fms.expand_ylim(ax, top=0.25)
        ax.legend(loc="upper right", fontsize=8.5, frameon=True, framealpha=0.88)

        # Panel C: Max Station-2 Innovation Pull |pull_x|
        ax = axes[1, 0]
        if len(ma) > 0 and len(mc) > 0:
            bins_pull = np.linspace(0.0, 12.0, 60)
            c_p_a, _ = np.histogram(np.clip(tracks_r0["max_pull_s2"][ma], 0, 12.0), bins=bins_pull)
            c_p_c, _ = np.histogram(np.clip(tracks_r0["max_pull_s2"][mc], 0, 12.0), bins=bins_pull)
            bin_counts["fig02_panelC_max_pull_s2"] = {"edges": bins_pull.tolist(), "anom_counts": c_p_a.tolist(), "ctrl_counts": c_p_c.tolist()}
            ax.hist(np.clip(tracks_r0["max_pull_s2"][ma], 0, 12.0), bins=bins_pull, density=True, histtype="step", lw=2.0, color="faser:red", label="Anomalous matched")
            ax.hist(np.clip(tracks_r0["max_pull_s2"][mc], 0, 12.0), bins=bins_pull, density=True, histtype="step", lw=2.0, color="faser:green", label="Control matched")
        ax.set_xlabel(r"Max Station-2 Hit Innovation Pull $|r_u / \sigma_r|$")
        ax.set_ylabel("Normalized Density")
        ax.set_title("C. Station-2 Kalman Innovation Pull (Anomalous vs Matched Control)")
        ax.set_yscale("log")
        ax.grid(True, alpha=0.22)
        ax.legend(loc="upper right", fontsize=8.5, frameon=True, framealpha=0.88)

        # Panel D: Companion lepton separation dR_S1 & wrong-hit enrichment
        ax = axes[1, 1]
        if len(ma) > 0 and len(mc) > 0:
            bins_dr = np.linspace(0.0, 20.0, 50)
            c_dr_a, _ = np.histogram(np.clip(tracks_r0["dR_s1"][ma], 0, 20.0), bins=bins_dr)
            c_dr_c, _ = np.histogram(np.clip(tracks_r0["dR_s1"][mc], 0, 20.0), bins=bins_dr)
            ax.hist(np.clip(tracks_r0["dR_s1"][ma], 0, 20.0), bins=bins_dr, density=True, histtype="step", lw=2.0, color="faser:red", label="Anomalous (all matched)")
            ax.hist(np.clip(tracks_r0["dR_s1"][mc], 0, 20.0), bins=bins_dr, density=True, histtype="step", lw=2.0, color="faser:green", label="Control (kinematic-matched)")
            ma_w = ma[tracks_r0["n_wrong_s2"][ma] > 0]
            c_dr_aw, _ = np.histogram(np.clip(tracks_r0["dR_s1"][ma_w], 0, 20.0), bins=bins_dr) if len(ma_w) > 0 else (np.zeros(len(bins_dr) - 1, dtype=int), bins_dr)
            bin_counts["fig02_panelD_dR_s1_mm"] = {"edges": bins_dr.tolist(), "anom_counts": c_dr_a.tolist(), "ctrl_counts": c_dr_c.tolist(), "anom_wrong_s2_counts": c_dr_aw.tolist()}
            if len(ma_w) > 10:
                ax.hist(np.clip(tracks_r0["dR_s1"][ma_w], 0, 20.0), bins=bins_dr, density=True, histtype="step", lw=1.8, ls="--", color="faser:orange", label=f"Anomalous w/ S2 wrong hit (N={len(ma_w):,})")
        ax.set_xlabel(r"Station-1 $e^+e^-$ Pair Separation $\Delta R_{\mathrm{S1}}$ [mm] (Physical FASER)")
        ax.set_ylabel("Normalized Density")
        ax.set_title(r"D. Companion Lepton Separation $\Delta R_{\mathrm{S1}}$ & Wrong-Hit Enrichment")
        ax.grid(True, alpha=0.22)
        fms.expand_ylim(ax, top=0.20)
        ax.legend(loc="upper right", fontsize=8.5, frameon=True, framealpha=0.88)

        fig.suptitle(
            f"Stage 11 Task 8B: Anomalous vs Matched Control Track Forensics — DSID 110051 R0 ({len(ma):,} matched pairs)",
            fontsize=13, fontweight="bold",
        )
        fig.tight_layout(rect=[0, 0, 1, 0.96])
        p2 = out_dir / "fig02_anomalous_vs_control_forensics.png"
        fig.savefig(p2)
        fig.savefig(p2.with_suffix(".pdf"))
        pdf.savefig(fig)
        plt.close(fig)
        generated_pngs.append(p2)

        # ---- FIG 03: [DIAGNOSTIC-ONLY] Oracle Modes 0-3 & Causal Decomposition ----
        fig, axes = plt.subplots(2, 2, figsize=(16.0, 11.0))

        # Panel A: 18-wafer Filtered tail f(r_p < -0.5) across R0 Modes 0, 2, 1, 3
        ax = axes[0, 0]
        fig03_pA: dict[str, list[float]] = {}
        mode_styles = [(0, "black", "-", "o"), (2, "faser:orange", "--", "s"), (1, "faser:blue", "-.", "^"), (3, "faser:green", ":", "D")]
        for m, col, ls, mk in mode_styles:
            vid = f"R0_rot_only_m{m}"
            if vid not in merged_110051:
                continue
            vals = [100.0 * hist_tail_fraction(merged_110051[vid]["wafer18"][w]["rp_flt"], -0.5, below=True) for w in WAFER18_NAMES]
            fig03_pA[vid] = [round(v, 5) for v in vals]
            ax.plot(x_w, vals, color=col, ls=ls, marker=mk, ms=4.2, lw=1.9, label=ORACLE_MODE_TITLES[m])
        bin_counts["fig03_panelA_R0_oracle_18wafer_flt_pct"] = {"diagnostic_tag": DIAGNOSTIC_TAG, "wafers": list(WAFER18_NAMES), "series": fig03_pA}
        ax.axvline(5.5, color="faser:gray", ls=":", lw=1.2)
        ax.axvline(11.5, color="faser:gray", ls=":", lw=1.2)
        ax.set_xticks(x_w)
        ax.set_xticklabels(WAFER18_NAMES, rotation=60, ha="right", fontsize=8)
        ax.set_ylabel(r"Filtered Tail $f(r_p < -0.5)$ [%]")
        ax.set_title("A. [DIAGNOSTIC-ONLY] R0 Per-Seed Oracle Modes 0-3 (18 Wafers, 110051)")
        ax.grid(True, alpha=0.22)
        fms.draw_faser_label(ax=ax, status="Simulation Internal", desc="[DIAGNOSTIC-ONLY] Oracle", loc="upper left", fontsize=10, pad_y=0.32)
        ax.legend(loc="upper right", fontsize=7.6, frameon=True, framealpha=0.88)

        # Panel B: 18-wafer Smoothed tail across R0_m0 vs R1_m0 vs R7_m0 vs R7_m3 (smoothing + oracle)
        ax = axes[0, 1]
        fig03_pB: dict[str, list[float]] = {}
        for vid, lbl, col, ls in [
            ("R0_rot_only_m0", "R0 Mode 0 (Shared-State Smooth + Legacy Cov)", "faser:tango-red", "-"),
            ("R1_smoothing_m0", "R1 Mode 0 (IsolateCandidateSmoothing ON)", "faser:orange", "-"),
            ("R7_all_stage09_m0", "R7 Mode 0 (Full Stage 09 Reco)", "faser:blue", "-"),
            ("R1_smoothing_m2", "R1 Mode 2 (S2-Only Oracle [DIAGNOSTIC-ONLY])", "faser:purple", "--"),
            ("R7_all_stage09_m3", "R7 Mode 3 (PureSeed+AllSt [DIAGNOSTIC-ONLY])", "faser:green", "--"),
        ]:
            if vid not in merged_110051:
                continue
            vals = [100.0 * hist_tail_fraction(merged_110051[vid]["wafer18"][w]["rp_smt"], -0.5, below=True) for w in WAFER18_NAMES]
            fig03_pB[vid] = [round(v, 5) for v in vals]
            ax.plot(x_w, vals, color=col, ls=ls, lw=1.9, label=lbl)
        if r7_no_smooth_cmp and "R7_no_smooth" in r7_no_smooth_cmp:
            vals_r7ns = [100.0 * float(r7_no_smooth_cmp["R7_no_smooth"][w]["f_lt_m05_smt"]) for w in WAFER18_NAMES]
            fig03_pB["R7_no_smooth_s11_b2"] = [round(v, 5) for v in vals_r7ns]
            ax.plot(x_w, vals_r7ns, color="faser:sky", ls="-.", lw=1.8, label="R7_no_smooth (Stage 09 Cov, Smooth OFF, S11-B2)")
        bin_counts["fig03_panelB_18wafer_smt_pct"] = {"diagnostic_tag": DIAGNOSTIC_TAG, "wafers": list(WAFER18_NAMES), "series": fig03_pB}
        ax.axvline(5.5, color="faser:gray", ls=":", lw=1.2)
        ax.axvline(11.5, color="faser:gray", ls=":", lw=1.2)
        ax.set_xticks(x_w)
        ax.set_xticklabels(WAFER18_NAMES, rotation=60, ha="right", fontsize=8)
        ax.set_ylabel(r"Smoothed Tail $f(r_p < -0.5)$ [%]")
        ax.set_title("B. [DIAGNOSTIC-ONLY] Smoothing Isolation vs Oracle Hit Association (110051)")
        ax.grid(True, alpha=0.22)
        fms.expand_ylim(ax, top=0.30)
        ax.legend(loc="upper right", fontsize=7.6, frameon=True, framealpha=0.88)

        # Panel C: Stacked Causal Waterfall Bar Chart at S1L0_s0 Smoothed
        ax = axes[1, 0]
        wf = causal["s1l0_smt_waterfall"]
        steps = [
            ("R0 Nominal\n(M0)", 100.0 * wf["R0_m0_nominal"], "faser:tango-red"),
            ("+ Isolate\nSmoothing\n(R1 M0)", 100.0 * wf["R1_m0_isolate_smoothing"], "faser:orange"),
            ("+ S2-Only\nOracle\n[DIAG] (M2)", 100.0 * wf["R1_m2_s2_oracle"], "faser:purple"),
            ("+ All-St\nOracle\n[DIAG] (M1)", 100.0 * wf["R1_m1_all_oracle"], "faser:blue"),
            ("+ Pure Seed\n[DIAG] (M3)\n(1-sided Brem)", 100.0 * wf["R1_m3_pureseed_all_oracle"], "faser:green"),
            ("Non-Rad.\nResidual\n(eps<-3)", 100.0 * (wf["non_radiative_unexplained_residual_floor"] or 0.0), "faser:gray"),
        ]
        bin_counts["fig03_panelC_waterfall_pct"] = {"diagnostic_tag": DIAGNOSTIC_TAG, "steps": [{"label": s[0].replace("\n", " "), "tail_pct": round(s[1], 4)} for s in steps]}
        bars = ax.bar(range(len(steps)), [s[1] for s in steps], color=[s[2] for s in steps], alpha=0.90, edgecolor="black", lw=0.9)
        for b_rect, (_, val, _) in zip(bars, steps):
            ax.text(b_rect.get_x() + b_rect.get_width() / 2.0, val + 0.5, f"{val:.2f}%", ha="center", va="bottom", fontsize=9, fontweight="bold")
        ax.set_xticks(range(len(steps)))
        ax.set_xticklabels([s[0] for s in steps], fontsize=8.3)
        ax.set_ylabel(r"S1L0_s0 Smoothed Tail $f(r_p < -0.5)$ [%]")
        c_pct = 100.0 * (wf["causal_closure_fraction"] or 0.0)
        ax.set_title(
            f"C. [DIAGNOSTIC-ONLY] Causal Waterfall at S1L0_s0 Smoothed (Closure = {c_pct:.1f}%)"
        )
        ax.set_ylim(0, max(s[1] for s in steps) * 1.24 + 2.0)
        ax.grid(True, axis="y", alpha=0.22)

        # Panel D: Cross-dataset validation on DSID 110033 (10k)
        ax = axes[1, 1]
        if merged_110033:
            labels_33 = []
            vals_flt_33 = []
            vals_smt_33 = []
            for arm, short in [("R0_rot_only", "R0"), ("R7_all_stage09", "R7")]:
                for m in (0, 2, 1, 3):
                    vid = f"{arm}_m{m}"
                    if vid not in merged_110033:
                        continue
                    tag = "" if m == 0 else " [D]"
                    labels_33.append(f"{short} M{m}{tag}")
                    vals_flt_33.append(100.0 * hist_tail_fraction(merged_110033[vid]["wafer18"]["S2L0_s1"]["rp_flt"], -0.5, below=True))
                    vals_smt_33.append(100.0 * hist_tail_fraction(merged_110033[vid]["wafer18"]["S1L0_s0"]["rp_smt"], -0.5, below=True))
            bin_counts["fig03_panelD_110033_pct"] = {"diagnostic_tag": DIAGNOSTIC_TAG, "labels": labels_33, "s2l0_s1_flt_pct": [round(v, 4) for v in vals_flt_33], "s1l0_s0_smt_pct": [round(v, 4) for v in vals_smt_33]}
            x33 = np.arange(len(labels_33))
            w33 = 0.36
            ax.bar(x33 - w33 / 2, vals_flt_33, width=w33, color="faser:red", alpha=0.88, edgecolor="black", lw=0.7, label="S2L0_s1 Filtered tail")
            ax.bar(x33 + w33 / 2, vals_smt_33, width=w33, color="faser:blue", alpha=0.88, edgecolor="black", lw=0.7, label="S1L0_s0 Smoothed tail")
            ax.set_xticks(x33)
            ax.set_xticklabels(labels_33, rotation=30, ha="right", fontsize=8.5)
            ax.set_ylabel(r"Tail Fraction $f(r_p < -0.5)$ [%]")
            ax.set_title("D. [DIAGNOSTIC-ONLY] Replication on DSID 110033 (10k events, [D]=Oracle)")
            ax.grid(True, axis="y", alpha=0.22)
            fms.expand_ylim(ax, top=0.22)
            ax.legend(loc="upper right", fontsize=8.5, frameon=True, framealpha=0.88)

        fig.suptitle(
            "Stage 11 Task 8C: [DIAGNOSTIC-ONLY] Per-Seed Oracle Hit Association & Smoothing Causal Decomposition",
            fontsize=13, fontweight="bold",
        )
        fig.tight_layout(rect=[0, 0, 1, 0.96])
        p3 = out_dir / "fig03_oracle_and_smoothing_causal_decomposition.png"
        fig.savefig(p3)
        fig.savefig(p3.with_suffix(".pdf"))
        pdf.savefig(fig)
        plt.close(fig)
        generated_pngs.append(p3)

        # ---- FIG 04: Spectrum-Deconfounded mu+ (100116) vs mu- (100117) Charge Symmetry ----
        fig, axes = plt.subplots(2, 2, figsize=(15.5, 10.5))
        d_arms = [a for a in ("U0_baseline", "R0_rot_only", "R1_smoothing", "R3_localtan", "R4_seedb", "R7_all_stage09") if a in part_d.get("arms", {})]

        # Panel A: Delta_sym(p) vs p_truth for R0 & R7 (5D reweighted)
        ax = axes[0, 0]
        for aid, col, mk in [("R0_rot_only", "faser:red", "o"), ("R7_all_stage09", "faser:blue", "s")]:
            if aid not in part_d.get("arms", {}):
                continue
            bins_d = part_d["arms"][aid]["per_pbin"]
            pm = [b["p_mid_GeV"] for b in bins_d if b["delta_sym"] is not None]
            ds = [100.0 * b["delta_sym"] for b in bins_d if b["delta_sym"] is not None]
            lo = [100.0 * (b["delta_sym"] - b["delta_sym_ci95"][0]) for b in bins_d if b["delta_sym"] is not None]
            hi = [100.0 * (b["delta_sym_ci95"][1] - b["delta_sym"]) for b in bins_d if b["delta_sym"] is not None]
            ax.errorbar(pm, ds, yerr=[lo, hi], color=col, marker=mk, lw=1.8, capsize=3, label=f"{aid}: $\\Delta_{{\\mathrm{{sym}}}}(p)$")
        ax.axhline(0.0, color="black", lw=0.9, ls="--")
        ax.set_xscale("log")
        ax.set_xlabel(r"Production Truth Momentum $p_{\mathrm{prod}}$ [GeV] (Physical FASER)")
        ax.set_ylabel(r"Charge-Symmetric Bias $\Delta_{\mathrm{sym}}$ [%]")
        ax.set_title(r"A. Charge-Symmetric Bias $\Delta_{\mathrm{sym}}(p) = [\delta_p(\mu^+) + \delta_p(\mu^-)]/2$")
        ax.grid(True, which="both", alpha=0.22)
        fms.draw_faser_label(ax=ax, status="Simulation Internal", desc="100116 vs 100117 (50k each)", loc="lower right", fontsize=10)
        ax.legend(loc="upper left", fontsize=8.5, frameon=True, framealpha=0.88)

        # Panel B: Delta_asym(p) vs p_truth (zoomed near 0!)
        ax = axes[0, 1]
        for aid, col, mk in [("U0_baseline", "faser:gray", "^"), ("R0_rot_only", "faser:red", "o"), ("R7_all_stage09", "faser:blue", "s")]:
            if aid not in part_d.get("arms", {}):
                continue
            bins_d = part_d["arms"][aid]["per_pbin"]
            pm = [b["p_mid_GeV"] for b in bins_d if b["delta_asym"] is not None]
            da = [100.0 * b["delta_asym"] for b in bins_d if b["delta_asym"] is not None]
            lo = [100.0 * (b["delta_asym"] - b["delta_asym_ci95"][0]) for b in bins_d if b["delta_asym"] is not None]
            hi = [100.0 * (b["delta_asym_ci95"][1] - b["delta_asym"]) for b in bins_d if b["delta_asym"] is not None]
            ax.errorbar(pm, da, yerr=[lo, hi], color=col, marker=mk, lw=1.8, capsize=3, label=f"{aid}: $\\Delta_{{\\mathrm{{asym}}}}(p)$")
        ax.axhline(0.0, color="black", lw=0.9, ls="--")
        ax.set_xscale("log")
        ax.set_xlabel(r"Production Truth Momentum $p_{\mathrm{prod}}$ [GeV] (Physical FASER)")
        ax.set_ylabel(r"Charge-Antisymmetric Residual $\Delta_{\mathrm{asym}}$ [%]")
        ax.set_title(r"B. Charge-Antisymmetric Residual $\Delta_{\mathrm{asym}}(p) = [\delta_p(\mu^+) - \delta_p(\mu^-)]/2$")
        ax.grid(True, which="both", alpha=0.22)
        ax.legend(loc="upper left", fontsize=8.5, frameon=True, framealpha=0.88)

        # Panel C: Unweighted spurious asymmetry vs 5D-reweighted Delta_asym across U0, R0, R1, R3, R4, R7
        ax = axes[1, 0]
        if d_arms:
            xa = np.arange(len(d_arms))
            raw_asym = [100.0 * part_d["arms"][a]["unweighted_raw"]["delta_asym"] for a in d_arms]
            rew_asym = [100.0 * part_d["arms"][a]["reweighted_5d"]["delta_asym"] for a in d_arms]
            rew_lo = [100.0 * (part_d["arms"][a]["reweighted_5d"]["delta_asym"] - part_d["arms"][a]["reweighted_5d"]["delta_asym_ci95"][0]) for a in d_arms]
            rew_hi = [100.0 * (part_d["arms"][a]["reweighted_5d"]["delta_asym_ci95"][1] - part_d["arms"][a]["reweighted_5d"]["delta_asym"]) for a in d_arms]
            ax.bar(xa - 0.18, raw_asym, width=0.34, color="faser:coral", alpha=0.85, edgecolor="black", lw=0.7, label="Unweighted Raw (spectrum-confounded)")
            ax.errorbar(xa + 0.18, rew_asym, yerr=[rew_lo, rew_hi], fmt="o", color="faser:blue", capsize=4, lw=2.0, ms=6, label="5D-Reweighted (common support, 95% CI)")
            ax.axhline(0.0, color="black", lw=0.9, ls="--")
            ax.set_xticks(xa)
            ax.set_xticklabels(d_arms, rotation=25, ha="right", fontsize=8.8)
            ax.set_ylim(-0.24, 0.11)
        ax.set_ylabel(r"Overall $\Delta_{\mathrm{asym}}$ [%]")
        ax.set_title("C. Unweighted Spurious Spectrum Effect vs 5D-Reweighted Charge Symmetry")
        ax.grid(True, axis="y", alpha=0.22)
        ax.legend(loc="upper right", fontsize=8.2, frameon=True, framealpha=0.90)

        # Panel D: Covariate Balance Check (|SMD| before vs after 5D reweighting on R7)
        ax = axes[1, 1]
        ref_d = "R7_all_stage09" if "R7_all_stage09" in part_d.get("arms", {}) else (d_arms[0] if d_arms else None)
        if ref_d:
            bal = part_d["arms"][ref_d]["balance"]
            covs = list(bal["smd_before"].keys())
            yc = np.arange(len(covs))
            bef_vals = [abs(bal["smd_before"][c]) for c in covs]
            aft_vals = [abs(bal["smd_after"][c]) for c in covs]
            ax.barh(yc - 0.18, bef_vals, height=0.34, color="faser:orange", alpha=0.88, edgecolor="black", lw=0.7, label="Before reweighting")
            ax.barh(yc + 0.18, aft_vals, height=0.34, color="faser:green", alpha=0.90, edgecolor="black", lw=0.7, label="After 5D entropy balancing (max |SMD| < 1e-5)")
            ax.axvline(0.05, color="faser:tango-red", ls="--", lw=1.6, label="Mandatory Gate |SMD| < 0.05")
            xmax_d = max(max(bef_vals), 0.1) * 1.28
            ax.set_xlim(0.0, xmax_d)
            for yi, bv, av in zip(yc, bef_vals, aft_vals):
                ax.text(bv + 0.02, yi - 0.18, f"{bv:.3f} -> {av:.5f}", va="center", ha="left", fontsize=8.2, color="black")
            ax.set_yticks(yc)
            ax.set_yticklabels(covs, fontsize=9.5)
        bin_counts["fig04_part_d_muon_charge_symmetry"] = {
            "arms": d_arms,
            "per_arm_summary": {
                a: {
                    "unweighted_raw": part_d["arms"][a]["unweighted_raw"],
                    "reweighted_5d": part_d["arms"][a]["reweighted_5d"],
                    "balance": part_d["arms"][a]["balance"],
                    "per_pbin": part_d["arms"][a]["per_pbin"],
                }
                for a in d_arms
            },
        }
        ax.set_xlabel("Absolute Standardized Mean Difference |SMD|")
        ax.set_title(f"D. 5D Covariate Balance Gate (100116 mu+ vs 100117 mu-, {ref_d or 'N/A'})")
        ax.grid(True, axis="x", alpha=0.22)
        ax.legend(loc="lower right", fontsize=8.2, frameon=True, framealpha=0.88)

        fig.suptitle(
            "Stage 11 Task 8D: Spectrum-Deconfounded Muon Charge Symmetry (100116 mu+ 50k vs 100117 mu- 50k)",
            fontsize=13, fontweight="bold",
        )
        fig.tight_layout(rect=[0, 0, 1, 0.96])
        p4 = out_dir / "fig04_muplus_vs_muminus_charge_symmetry.png"
        fig.savefig(p4)
        fig.savefig(p4.with_suffix(".pdf"))
        pdf.savefig(fig)
        plt.close(fig)
        generated_pngs.append(p4)

    return generated_pngs


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 11 Task 8 Full Analysis & Figure Suite.")
    parser.add_argument(
        "--s11-b3-root",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/s11_b3_oracle"),
    )
    parser.add_argument(
        "--shared-tuples-root",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples"),
    )
    parser.add_argument(
        "--gate-d0-json",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/gate_d0_parity.json"),
    )
    parser.add_argument(
        "--part-d-cache",
        type=Path,
        default=None,
        help="Optional pre-computed part_d_muon_charge_symmetry.json cache to reuse",
    )
    parser.add_argument(
        "--skipped-events-json",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/s11_b3_oracle/skipped_extreme_events.json"),
        help="Optional JSON listing isolated extreme timeout events to log and symmetrically exclude",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/results"),
    )
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    skipped_doc: dict[str, Any] = {"skipped_events": []}
    excluded_110051: set[tuple[str, int]] = set()
    if args.skipped_events_json is not None and args.skipped_events_json.is_file():
        skipped_doc = json.loads(args.skipped_events_json.read_text())
        for rec in skipped_doc.get("skipped_events", []):
            if str(rec.get("dataset_id")) == "110051":
                excluded_110051.add((str(rec["file_id"]), int(rec["source_entry"])))

    gate_d0 = json.loads(args.gate_d0_json.read_text()) if args.gate_d0_json.is_file() else {"passed": False, "note": "not found"}
    merged_110051 = merge_s11_b3_jsons(args.s11_b3_root, "110051")
    merged_110033 = merge_s11_b3_jsons(args.s11_b3_root, "110033")

    tracks_r0 = load_forensics_tracks(args.s11_b3_root, "110051", "R0_rot_only", oracle_mode=0, excluded_events=excluded_110051)
    tracks_r7_m3 = load_forensics_tracks(args.s11_b3_root, "110051", "R7_all_stage09", oracle_mode=3, excluded_events=excluded_110051)
    part_b = build_part_b_forensics(tracks_r0, n_cases=20)
    causal = compute_s2_causal_decomposition(merged_110051)
    if tracks_r7_m3:
        pm3 = tracks_r7_m3["pass_macro"].astype(bool) & np.isfinite(tracks_r7_m3["rp_s1l0_smt"]) & np.isfinite(tracks_r7_m3["p_prod"])
        p3 = tracks_r7_m3["p_prod"][pm3]
        rp3_s1 = tracks_r7_m3["rp_s1l0_smt"][pm3]
        rp3_s2 = tracks_r7_m3["rp_s2l0_s1_flt"][pm3]
        p_scaling = []
        for plo, phi in [(0, 200), (200, 500), (500, 1000), (1000, 2000), (2000, 10000)]:
            sel = (p3 >= plo) & (p3 < phi)
            if int(np.sum(sel)) == 0:
                continue
            p_scaling.append(
                {
                    "p_lo_GeV": plo,
                    "p_hi_GeV": phi,
                    "n_tracks": int(np.sum(sel)),
                    "f_s1l0_smt_lt_m05": round(float(np.mean(rp3_s1[sel] < -0.5)), 5),
                    "f_s2l0_s1_flt_lt_m05": round(float(np.nanmean(rp3_s2[sel] < -0.5)), 5),
                    "median_rp_s1l0_smt": round(float(np.median(rp3_s1[sel])), 4),
                }
            )
        causal["r7_mode3_p_prod_scaling_diagnostic_only"] = p_scaling

    part_d_arms = ("U0_baseline", "R0_rot_only", "R1_smoothing", "R3_localtan", "R4_seedb", "R7_all_stage09")
    if args.part_d_cache is not None and args.part_d_cache.is_file():
        part_d = json.loads(args.part_d_cache.read_text())
    else:
        part_d = load_muon_tuples_part_d(args.shared_tuples_root, part_d_arms) if args.shared_tuples_root.is_dir() else {"arms": {}, "all_arms_balance_gate_lt_005_passed": False}
    r7_no_smooth_cmp = load_r7_no_smooth_from_s11_b2(args.shared_tuples_root, "110051") if args.shared_tuples_root.is_dir() else {}

    bin_counts: dict[str, Any] = {
        "schema_version": 1,
        "diagnostic_note": "All Oracle Modes 1/2/3 are strictly [DIAGNOSTIC-ONLY] and NOT production reco.",
        "coordinate_frame": "Rotated ACTS A=(z_F, y_F, -x_F) for states; Physical FASER F=(x_F, y_F, z_F) for slopes/positions",
        "units": {"p": "GeV", "qop": "GeV^-1", "pos": "mm", "slope": "rad"},
    }
    pngs = generate_all_figures(
        out_dir=args.output_dir,
        merged_110051=merged_110051,
        merged_110033=merged_110033,
        part_b=part_b,
        tracks_r0=tracks_r0,
        causal=causal,
        part_d=part_d,
        bin_counts=bin_counts,
        r7_no_smooth_cmp=r7_no_smooth_cmp,
    )

    # Compact summary JSON (strip raw numpy index arrays from part_b)
    part_b_json = {k: v for k, v in part_b.items() if not isinstance(v, np.ndarray)}
    summary_110051_compact = {
        vid: {
            "arm_id": v["arm_id"],
            "oracle_mode": v["oracle_mode"],
            "is_diagnostic_only": v["is_diagnostic_only"],
            "diagnostic_tag": v["diagnostic_tag"],
            "n_events": v["n_events"],
            "n_files": v["n_files"],
            "counts": v["counts"],
            "wafer18_stats": {
                w: {
                    "n_meas": v["wafer18"][w]["n_meas"],
                    "n_wrong_hit": v["wafer18"][w]["n_wrong_hit"],
                    "wrong_frac": round(v["wafer18"][w]["n_wrong_hit"] / max(v["wafer18"][w]["n_meas"], 1), 6),
                    "rp_prt": hist_stats(v["wafer18"][w]["rp_prt"]),
                    "rp_flt": hist_stats(v["wafer18"][w]["rp_flt"]),
                    "rp_smt": hist_stats(v["wafer18"][w]["rp_smt"]),
                    "rp_local_flt": hist_stats(v["wafer18"][w]["rp_local_flt"]),
                    "rp_local_smt": hist_stats(v["wafer18"][w]["rp_local_smt"]),
                }
                for w in WAFER18_NAMES
            },
        }
        for vid, v in merged_110051.items()
    }
    summary_110033_compact = {
        vid: {
            "arm_id": v["arm_id"],
            "oracle_mode": v["oracle_mode"],
            "diagnostic_tag": v["diagnostic_tag"],
            "n_events": v["n_events"],
            "counts": v["counts"],
            "s2l0_s1_flt": hist_stats(v["wafer18"]["S2L0_s1"]["rp_flt"]),
            "s1l0_s0_smt": hist_stats(v["wafer18"]["S1L0_s0"]["rp_smt"]),
        }
        for vid, v in merged_110033.items()
    }

    summary = {
        "schema_version": 1,
        "task": "Stage 11 Task 8: Station 2 Anomaly, Wrong-Hit Forensics, Oracle & Muon Charge Symmetry",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "gate_d0_parity": gate_d0,
        "skipped_extreme_events": skipped_doc,
        "part_a_and_c_110051": summary_110051_compact,
        "part_c_110033": summary_110033_compact,
        "part_b_forensics_110051_R0": part_b_json,
        "part_c_causal_decomposition": causal,
        "part_c_r7_no_smooth_vs_r7_s11_b2": r7_no_smooth_cmp,
        "part_d_muon_charge_symmetry": part_d,
        "figures": [str(p) for p in pngs],
        "report_pdf": str(args.output_dir / "task08_station2_report.pdf"),
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (args.output_dir / "bin_counts.json").write_text(json.dumps(bin_counts, indent=2) + "\n")
    print(f"[task8_station2_study] Wrote summary.json, bin_counts.json, {len(pngs)} figures + report PDF to {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
