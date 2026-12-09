#!/usr/bin/env python3
"""Stage 13 Module M6.1: Fast Multi-Core Prong A Frozen Artifact Extractor.

Reuses frozen Stage 11 & Stage 12 artifacts with zero Calypso recomputation:
  1. S11-B4 (`task04_muon_eloss/s11_b4_shards/*/events_compact.json.gz`):
     6,000 mono-energetic muons (15, 30, 60, 150, 400, 1000 GeV) with exact
     local G4 truth momentum `p_G4(S1)` (`sensor_truth.S1.p_first_GeV` with
     fallback to `planes.z_p47_4_s1.p_GeV`) vs upstream `p_prod` (`z=-3990 mm`,
     258.4 X0).
  2. S11-B1/B2 (`00_shared_tuples/shards/{100116,100117,100044,110033,110051}/`):
     150k muons + 30k dark photons (A' -> e+e-) for both `R7_all_stage09`
     (Rotated) and `U0_baseline` (Unrotated), filtered to signal PDG species,
     strictly binned in truth momentum (zero Eddington bias), comparing
     `p_disc_st1` vs `p_prod`, computing paired R7/U0 ratios, and NEVER reading
     `seeds_compact` (`t_p`/`t_pT` bug guard).
  3. Stage 12 (`sazhang_combined_mr/validation/validation_summary.json`):
     Frozen 130k MC cross-check anchor for `3st`/`4st` x `fwd`/`bwd`/`merge`.

All width metrics report ALL THREE estimators (`IQR68/2`, iterative `3sigma`
clipped Gaussian core + `f_keep`, full sample `RMS`) with exact pre-sorted
weighted / vectorized 10,000-replicate event-cluster bootstrap 95% CIs.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import datetime
import gzip
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import uproot

# Exact Gaussian +/- 1 sigma cumulative quantiles: 0.5 * (1 +/- erf(1/sqrt(2)))
Q_SIGMA_LO: float = 0.15865525393145707
Q_SIGMA_HI: float = 0.8413447460685429
Z_95: float = 1.959963984540054

# Canonical Stage 11 shared-tuple arm groups containing full-coverage R7 & U0.
# Explicitly excludes partial diagnostic subsets such as `100116/G_T4_mat`.
CANONICAL_S11_GROUPS: dict[str, dict[str, str]] = {
    "100116": {"R7_all_stage09": "G_R_all8", "U0_baseline": "G_U_all7"},
    "100117": {"R7_all_stage09": "G_R_all8", "U0_baseline": "G_U_all7"},
    "100044": {"R7_all_stage09": "G4_R_comb", "U0_baseline": "G1_U_core"},
    "110033": {"R7_all_stage09": "G4_R_comb", "U0_baseline": "G1_U_core"},
    "110051": {"R7_all_stage09": "G4_R_comb", "U0_baseline": "G1_U_core"},
}

S11_DATASET_META: dict[str, dict[str, Any]] = {
    "100116": {"species": "mu+", "pdg_abs": 13, "expected_events": 50000, "role": "S11-B1"},
    "100117": {"species": "mu-", "pdg_abs": 13, "expected_events": 50000, "role": "S11-B1"},
    "100044": {"species": "mu+", "pdg_abs": 13, "expected_events": 50000, "role": "S11-B1"},
    "110033": {"species": "A'->e+e-", "pdg_abs": 11, "expected_events": 10000, "role": "S11-B2"},
    "110051": {"species": "A'->e+e-", "pdg_abs": 11, "expected_events": 19980, "role": "S11-B2"},
}

# 10 logarithmic truth-momentum bins spanning 10 GeV to 3 TeV (strictly truth-binned)
TRUTH_P_BIN_EDGES_GEV: tuple[float, ...] = (
    10.0,
    15.0,
    25.0,
    40.0,
    60.0,
    100.0,
    150.0,
    300.0,
    500.0,
    1000.0,
    3000.0,
)

S12_P_BIN_LABELS: tuple[str, ...] = ("<20", "20-50", "50-100", "100-300", ">300")
S12_P_BIN_CENTERS_GEV: dict[str, float] = {
    "<20": 15.0,
    "20-50": 32.0,
    "50-100": 71.0,
    "100-300": 173.0,
    ">300": 500.0,
}

DEFAULT_S11_B4_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/s11_b4_shards"
)
DEFAULT_S11_TUPLES_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples/shards"
)
DEFAULT_S12_SUMMARY = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/validation_summary.json"
)
DEFAULT_OUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/prong_a"
)


# ---------------------------------------------------------------------------
# JSON Sanitization & Core Statistical Primitives (reused by stage13_analyze.py)
# ---------------------------------------------------------------------------


def sanitize_json_value(obj: Any) -> Any:
    """Recursively convert non-finite floats (NaN/Inf) and NumPy scalars for strict RFC-8259 JSON."""
    if isinstance(obj, dict):
        return {str(k): sanitize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_json_value(v) for v in obj]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        fv = float(obj)
        return fv if math.isfinite(fv) else None
    if isinstance(obj, np.ndarray):
        return sanitize_json_value(obj.tolist())
    return obj


def write_strict_json(path: Path, payload: Any) -> None:
    """Atomically write strict RFC-8259 JSON (`allow_nan=False`)."""
    clean = sanitize_json_value(payload)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(clean, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def wilson_interval(k: int, n: int, z: float = Z_95) -> dict[str, float | int | None]:
    """Exact Wilson score 95% binomial confidence interval."""
    k_int = int(k)
    n_int = int(n)
    if n_int <= 0:
        return {
            "k": k_int,
            "n": n_int,
            "rate": None,
            "ci_lo": None,
            "ci_hi": None,
            "err_lo": None,
            "err_hi": None,
        }
    p = k_int / n_int
    z2 = z * z
    denom = 1.0 + z2 / n_int
    center = (p + 0.5 * z2 / n_int) / denom
    half = (z * math.sqrt((p * (1.0 - p) + 0.25 * z2 / n_int) / n_int)) / denom
    lo = max(0.0, center - half)
    hi = min(1.0, center + half)
    return {
        "k": k_int,
        "n": n_int,
        "rate": float(p),
        "ci_lo": float(lo),
        "ci_hi": float(hi),
        "err_lo": float(max(0.0, p - lo)),
        "err_hi": float(max(0.0, hi - p)),
    }


def iqr68_half(values: np.ndarray) -> float:
    """Half the central 68.2689% interquantile range: (Q84.1345 - Q15.8655) / 2."""
    arr = np.asarray(values, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    if arr.size < 2:
        return float("nan")
    q_lo, q_hi = np.quantile(arr, [Q_SIGMA_LO, Q_SIGMA_HI])
    return float(0.5 * (q_hi - q_lo))


def clipped_core_mask(
    values: np.ndarray,
    n_sigma: float = 3.0,
    tol: float = 1e-4,
    max_iter: int = 50,
) -> tuple[np.ndarray, float, float, int]:
    """Iterative n_sigma-clipped core mask, `(mask, sigma_core, mean_core, n_iter)` on finite array."""
    arr = np.asarray(values, dtype=np.float64)
    n_tot = int(arr.size)
    if n_tot < 2:
        mu = float(arr[0]) if n_tot == 1 else float("nan")
        return np.ones(n_tot, dtype=bool), float("nan"), mu, 0

    mu = float(np.median(arr))
    sig = iqr68_half(arr)
    if not math.isfinite(sig) or sig <= 0.0:
        sig = float(np.std(arr, ddof=1))
    if not math.isfinite(sig) or sig <= 0.0:
        return np.ones(n_tot, dtype=bool), 0.0, mu, 0

    mask = np.ones(n_tot, dtype=bool)
    n_iter = 0
    for it in range(1, max_iter + 1):
        n_iter = it
        new_mask = np.abs(arr - mu) <= n_sigma * sig
        if int(np.sum(new_mask)) < 2:
            break
        sub = arr[new_mask]
        mu_new = float(np.mean(sub))
        sig_new = float(np.std(sub, ddof=1))
        rel_diff = abs(sig_new - sig) / max(sig, 1e-12)
        mu_diff = abs(mu_new - mu) / max(sig, 1e-12)
        mask = new_mask
        mu = mu_new
        sig = sig_new
        if sig <= 0.0 or (rel_diff < tol and mu_diff < tol):
            break

    return mask, float(sig), float(mu), n_iter


def clipped_core_stats(
    values: np.ndarray,
    n_sigma: float = 3.0,
    tol: float = 1e-4,
    max_iter: int = 50,
) -> dict[str, float | int]:
    """Iterative n_sigma-clipped Gaussian core mean & std (ddof=1), converged to < tol."""
    arr = np.asarray(values, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    n_tot = int(arr.size)
    if n_tot < 2:
        return {
            "sigma_core": float("nan"),
            "mean_core": float(arr[0]) if n_tot == 1 else float("nan"),
            "f_keep": float(n_tot),
            "n_keep": n_tot,
            "n_iter": 0,
        }
    mask, sig, mu, n_iter = clipped_core_mask(arr, n_sigma=n_sigma, tol=tol, max_iter=max_iter)
    n_keep = int(np.sum(mask))
    return {
        "sigma_core": float(sig),
        "mean_core": float(mu),
        "f_keep": float(n_keep / n_tot),
        "n_keep": n_keep,
        "n_iter": n_iter,
    }


def _vectorized_clipped_core_batch(
    mat: np.ndarray,
    n_sigma: float = 3.0,
    tol: float = 1e-4,
    max_iter: int = 25,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized iterative 3-sigma clipping over rows of `mat` (shape: B x N).

    Returns `(sig, mu, final_keep_mask)`.
    """
    b_size, n_pts = mat.shape
    keep_all = np.ones((b_size, n_pts), dtype=bool)
    if n_pts < 2:
        nan_vec = np.full(b_size, np.nan, dtype=np.float64)
        return nan_vec, nan_vec, keep_all

    q16, q50, q84 = np.quantile(mat, [Q_SIGMA_LO, 0.5, Q_SIGMA_HI], axis=1)
    mu = q50.astype(np.float64, copy=True)
    sig = (0.5 * (q84 - q16)).astype(np.float64, copy=True)
    zero_s = sig <= 0.0
    if np.any(zero_s):
        sig[zero_s] = np.std(mat[zero_s], axis=1, ddof=1)

    active = sig > 0.0
    for _ in range(max_iter):
        if not np.any(active):
            break
        m_act = mat[active]
        mu_a = mu[active][:, None]
        sig_a = sig[active][:, None]
        keep = np.abs(m_act - mu_a) <= (n_sigma * sig_a)
        cnt = keep.sum(axis=1)
        valid = cnt >= 2
        if not np.any(valid):
            break

        cnt_f = np.maximum(cnt, 1).astype(np.float64)
        mu_new = np.where(keep, m_act, 0.0).sum(axis=1) / cnt_f
        diff = np.where(keep, m_act - mu_new[:, None], 0.0)
        denom = np.maximum(cnt - 1, 1).astype(np.float64)
        sig_new = np.sqrt((diff * diff).sum(axis=1) / denom)

        idx_act = np.flatnonzero(active)
        upd_idx = idx_act[valid]
        prev_sig = sig[upd_idx]
        prev_mu = mu[upd_idx]
        mu[upd_idx] = mu_new[valid]
        sig[upd_idx] = sig_new[valid]
        keep_all[upd_idx] = keep[valid]

        conv = (
            (sig_new[valid] <= 0.0)
            | (
                (np.abs(sig_new[valid] - prev_sig) / np.maximum(prev_sig, 1e-12) < tol)
                & (np.abs(mu_new[valid] - prev_mu) / np.maximum(prev_sig, 1e-12) < tol)
            )
        )
        still_active = active.copy()
        still_active[idx_act[~valid]] = False
        still_active[upd_idx[conv]] = False
        active = still_active

    return sig, mu, keep_all


def _weighted_quantile_from_cw(
    sorted_vals: np.ndarray,
    cw: np.ndarray,
    total_w: int,
    qs: Sequence[float],
) -> np.ndarray:
    """Exact NumPy linear-interpolation quantiles on a pre-sorted integer-weighted multiset."""
    q_arr = np.asarray(qs, dtype=np.float64)
    idx_f = q_arr * float(total_w - 1)
    i_lo = np.floor(idx_f).astype(np.int64)
    i_hi = np.ceil(idx_f).astype(np.int64)
    frac = idx_f - i_lo
    pos_lo = np.searchsorted(cw, i_lo, side="right")
    pos_hi = np.searchsorted(cw, i_hi, side="right")
    v_lo = sorted_vals[pos_lo]
    v_hi = sorted_vals[pos_hi]
    return v_lo + frac * (v_hi - v_lo)


def _presorted_cluster_boot_worker(
    job: tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, int, int, np.random.SeedSequence],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Exact pre-sorted cluster-weight bootstrap worker (ZERO sorting, O(log N) 3sigma core)."""
    sorted_vals, sorted_cidx, sorted_u, sorted_u2, x_shift, n_clusters, n_reps, seed_seq = job
    rng = np.random.default_rng(seed_seq)
    n_pts = int(sorted_vals.size)

    b_iqr = np.empty(n_reps, dtype=np.float64)
    b_core = np.empty(n_reps, dtype=np.float64)
    b_mcore = np.empty(n_reps, dtype=np.float64)
    b_rms = np.empty(n_reps, dtype=np.float64)
    b_med = np.empty(n_reps, dtype=np.float64)

    # Pre-allocate prefix-sum buffers (index 0 == 0.0 so interval [L, R) is buf[R] - buf[L])
    cw_pad = np.empty(n_pts + 1, dtype=np.int64)
    cwu_pad = np.empty(n_pts + 1, dtype=np.float64)
    cwu2_pad = np.empty(n_pts + 1, dtype=np.float64)
    cw_pad[0] = 0
    cwu_pad[0] = 0.0
    cwu2_pad[0] = 0.0

    for rep in range(n_reps):
        c_draw = rng.integers(0, n_clusters, size=n_clusters, dtype=np.int32)
        w_cl = np.bincount(c_draw, minlength=n_clusters)
        w = w_cl[sorted_cidx]
        np.cumsum(w, out=cw_pad[1:])
        tot_w = int(cw_pad[n_pts])
        if tot_w < 2:
            b_iqr[rep] = b_core[rep] = b_mcore[rep] = b_rms[rep] = b_med[rep] = np.nan
            continue

        # Exact weighted quantiles via O(log N) binary search on cw_pad[1:]
        q16, q50, q84 = _weighted_quantile_from_cw(
            sorted_vals, cw_pad[1:], tot_w, (Q_SIGMA_LO, 0.5, Q_SIGMA_HI)
        )
        iqr_v = 0.5 * (q84 - q16)
        b_iqr[rep] = iqr_v
        b_med[rep] = q50

        # Exact shifted prefix sums for numerically stable variance & O(log N) iterative 3-sigma core
        wf = w.astype(np.float64)
        np.cumsum(wf * sorted_u, out=cwu_pad[1:])
        np.cumsum(wf * sorted_u2, out=cwu2_pad[1:])

        sum_u = float(cwu_pad[n_pts])
        sum_u2 = float(cwu2_pad[n_pts])
        mean_u = sum_u / float(tot_w)
        var_all = max(0.0, (sum_u2 - sum_u * mean_u) / float(tot_w - 1))
        rms_v = math.sqrt(var_all)
        b_rms[rep] = rms_v

        mu = float(q50)
        sig = float(iqr_v) if (math.isfinite(iqr_v) and iqr_v > 0.0) else rms_v
        if not math.isfinite(sig) or sig <= 0.0:
            b_core[rep] = 0.0
            b_mcore[rep] = mu
            continue

        for _ in range(25):
            lo_cut = mu - 3.0 * sig
            hi_cut = mu + 3.0 * sig
            left = int(np.searchsorted(sorted_vals, lo_cut, side="left"))
            right = int(np.searchsorted(sorted_vals, hi_cut, side="right"))
            cnt = int(cw_pad[right] - cw_pad[left])
            if cnt < 2:
                break
            su = float(cwu_pad[right] - cwu_pad[left])
            su2 = float(cwu2_pad[right] - cwu2_pad[left])
            mu_u_new = su / float(cnt)
            mu_new = x_shift + mu_u_new
            var_new = max(0.0, (su2 - su * mu_u_new) / float(cnt - 1))
            sig_new = math.sqrt(var_new)
            rel_s = abs(sig_new - sig) / max(sig, 1e-12)
            rel_m = abs(mu_new - mu) / max(sig, 1e-12)
            mu = mu_new
            sig = sig_new
            if sig <= 0.0 or (rel_s < 1e-4 and rel_m < 1e-4):
                break

        b_core[rep] = sig
        b_mcore[rep] = mu

    return b_iqr, b_core, b_mcore, b_rms, b_med


def _presorted_paired_cluster_boot_worker(
    job: tuple[
        np.ndarray, np.ndarray, np.ndarray, np.ndarray, float,
        np.ndarray, np.ndarray, np.ndarray, np.ndarray, float,
        int, int, np.random.SeedSequence,
    ],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Exact pre-sorted paired cluster-weight bootstrap worker for sigma(num)/sigma(den)."""
    (
        sa, ca, ua, u2a, sh_a,
        sb, cb, ub, u2b, sh_b,
        n_clusters, n_reps, seed_seq,
    ) = job
    rng = np.random.default_rng(seed_seq)
    n_pts = int(sa.size)

    bi = np.empty(n_reps, dtype=np.float64)
    bc = np.empty(n_reps, dtype=np.float64)
    br = np.empty(n_reps, dtype=np.float64)

    cw_a = np.empty(n_pts + 1, dtype=np.int64)
    cwu_a = np.empty(n_pts + 1, dtype=np.float64)
    cwu2_a = np.empty(n_pts + 1, dtype=np.float64)
    cw_b = np.empty(n_pts + 1, dtype=np.int64)
    cwu_b = np.empty(n_pts + 1, dtype=np.float64)
    cwu2_b = np.empty(n_pts + 1, dtype=np.float64)
    cw_a[0] = cw_b[0] = 0
    cwu_a[0] = cwu2_a[0] = cwu_b[0] = cwu2_b[0] = 0.0

    def _one_side(
        s_vals: np.ndarray,
        s_u: np.ndarray,
        s_u2: np.ndarray,
        x_sh: float,
        w: np.ndarray,
        cw_p: np.ndarray,
        cwu_p: np.ndarray,
        cwu2_p: np.ndarray,
    ) -> tuple[float, float, float]:
        np.cumsum(w, out=cw_p[1:])
        tw = int(cw_p[n_pts])
        if tw < 2:
            return float("nan"), float("nan"), float("nan")
        q16, q50, q84 = _weighted_quantile_from_cw(s_vals, cw_p[1:], tw, (Q_SIGMA_LO, 0.5, Q_SIGMA_HI))
        iqr_v = float(0.5 * (q84 - q16))
        wf = w.astype(np.float64)
        np.cumsum(wf * s_u, out=cwu_p[1:])
        np.cumsum(wf * s_u2, out=cwu2_p[1:])
        su = float(cwu_p[n_pts])
        su2 = float(cwu2_p[n_pts])
        rms_v = math.sqrt(max(0.0, (su2 - su * (su / float(tw))) / float(tw - 1)))
        mu = float(q50)
        sig = iqr_v if (math.isfinite(iqr_v) and iqr_v > 0.0) else rms_v
        if not math.isfinite(sig) or sig <= 0.0:
            return iqr_v, 0.0, rms_v
        for _ in range(25):
            left = int(np.searchsorted(s_vals, mu - 3.0 * sig, side="left"))
            right = int(np.searchsorted(s_vals, mu + 3.0 * sig, side="right"))
            cnt = int(cw_p[right] - cw_p[left])
            if cnt < 2:
                break
            lu = float(cwu_p[right] - cwu_p[left])
            lu2 = float(cwu2_p[right] - cwu2_p[left])
            mu_u = lu / float(cnt)
            mu_n = x_sh + mu_u
            sig_n = math.sqrt(max(0.0, (lu2 - lu * mu_u) / float(cnt - 1)))
            if sig_n <= 0.0 or (
                abs(sig_n - sig) / max(sig, 1e-12) < 1e-4
                and abs(mu_n - mu) / max(sig, 1e-12) < 1e-4
            ):
                sig = sig_n
                break
            mu, sig = mu_n, sig_n
        return iqr_v, sig, rms_v

    for rep in range(n_reps):
        c_draw = rng.integers(0, n_clusters, size=n_clusters, dtype=np.int32)
        w_cl = np.bincount(c_draw, minlength=n_clusters)
        ia, ca_v, ra = _one_side(sa, ua, u2a, sh_a, w_cl[ca], cw_a, cwu_a, cwu2_a)
        ib, cb_v, rb = _one_side(sb, ub, u2b, sh_b, w_cl[cb], cw_b, cwu_b, cwu2_b)
        bi[rep] = (ia / ib) if (math.isfinite(ia) and math.isfinite(ib) and ib > 0.0) else np.nan
        bc[rep] = (ca_v / cb_v) if (math.isfinite(ca_v) and math.isfinite(cb_v) and cb_v > 0.0) else np.nan
        br[rep] = (ra / rb) if (math.isfinite(ra) and math.isfinite(rb) and rb > 0.0) else np.nan

    return bi, bc, br


def _ci_summary(point: float, boot_draws: np.ndarray) -> dict[str, float | None]:
    """Format point estimate + bootstrap SE + 95% percentile CI."""
    if not math.isfinite(point):
        return {"value": None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}
    good = boot_draws[np.isfinite(boot_draws)]
    if good.size < 10:
        return {
            "value": float(point),
            "se": None,
            "ci_lo": None,
            "ci_hi": None,
            "err_lo": None,
            "err_hi": None,
        }
    lo, hi = np.quantile(good, [0.025, 0.975])
    se = float(np.std(good, ddof=1))
    return {
        "value": float(point),
        "se": se,
        "ci_lo": float(lo),
        "ci_hi": float(hi),
        "err_lo": float(max(0.0, point - lo)),
        "err_hi": float(max(0.0, hi - point)),
    }


def compute_width_metrics(
    values: np.ndarray,
    cluster_ids: np.ndarray | None = None,
    n_boot: int = 10000,
    seed: int = 13001,
    chunk_size: int = 250,
    workers: int = 1,
) -> dict[str, Any]:
    """Compute all 3 width estimators + tails + exact event-cluster bootstrap 95% CIs.

    Uses exact pre-sorted cluster-weight bootstrap (O(N) cumulative weights + O(log N)
    searchsorted quantiles & 3-sigma core) for ragged clusters or large N, optionally
    split across `workers` CPU cores with deterministic `SeedSequence.spawn(...)`.
    """
    raw = np.asarray(values, dtype=np.float64)
    n_raw = int(raw.size)
    finite_mask = np.isfinite(raw)
    arr = raw[finite_mask]
    n_finite = int(arr.size)
    n_invalid = n_raw - n_finite

    if n_finite < 2:
        empty_ci = {"value": None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}
        return {
            "n_raw": n_raw,
            "n_finite": n_finite,
            "n_invalid": n_invalid,
            "n_clusters": int(n_finite),
            "n_boot": int(n_boot),
            "iqr68_half": dict(empty_ci),
            "sigma_core": dict(empty_ci),
            "rms": dict(empty_ci),
            "rms_uncentered": None,
            "median": dict(empty_ci),
            "mean": float(arr[0]) if n_finite == 1 else None,
            "mean_core": dict(empty_ci),
            "f_keep": None,
            "n_keep": n_finite,
            "q95_abs": None,
            "tail_gt_020": None,
            "tail_gt_050": None,
        }

    pt_iqr = iqr68_half(arr)
    core = clipped_core_stats(arr)
    pt_core = float(core["sigma_core"])
    pt_mcore = float(core["mean_core"])
    pt_rms = float(np.std(arr, ddof=1))
    pt_rms_unc = float(np.sqrt(np.mean(arr * arr)))
    pt_med = float(np.median(arr))
    pt_mean = float(np.mean(arr))
    abs_arr = np.abs(arr)
    pt_q95 = float(np.quantile(abs_arr, 0.95))
    pt_t20 = float(np.mean(abs_arr > 0.20))
    pt_t50 = float(np.mean(abs_arr > 0.50))

    # Map cluster IDs to contiguous 0..n_clusters-1 indices
    use_clusters = False
    n_clusters = n_finite
    cidx_contiguous: np.ndarray | None = None
    if cluster_ids is not None:
        cids = np.asarray(cluster_ids)[finite_mask]
        _, inv_cidx = np.unique(cids, return_inverse=True)
        n_clusters = int(np.max(inv_cidx)) + 1 if inv_cidx.size > 0 else 0
        if n_clusters < n_finite:
            use_clusters = True
            cidx_contiguous = inv_cidx.astype(np.int32)

    if n_boot <= 0 or n_clusters < 2:
        def _no_boot(v: float) -> dict[str, float | None]:
            return {"value": float(v) if math.isfinite(v) else None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}

        return {
            "n_raw": n_raw,
            "n_finite": n_finite,
            "n_invalid": n_invalid,
            "n_clusters": n_clusters,
            "n_boot": 0,
            "iqr68_half": _no_boot(pt_iqr),
            "sigma_core": _no_boot(pt_core),
            "rms": _no_boot(pt_rms),
            "rms_uncentered": pt_rms_unc,
            "median": _no_boot(pt_med),
            "mean": pt_mean,
            "mean_core": _no_boot(pt_mcore),
            "f_keep": float(core["f_keep"]),
            "n_keep": int(core["n_keep"]),
            "q95_abs": pt_q95,
            "tail_gt_020": pt_t20,
            "tail_gt_050": pt_t50,
        }

    # For small-to-medium 1-to-1 samples (N <= 20,000), dense rectangular chunked NumPy is fastest;
    # for ragged clusters OR very large N (> 20,000), exact pre-sorted weighted bootstrap avoids O(N log N) sorting!
    if (not use_clusters) and n_finite <= 20000:
        rng = np.random.default_rng(int(seed))
        b_iqr = np.empty(n_boot, dtype=np.float64)
        b_core = np.empty(n_boot, dtype=np.float64)
        b_mcore = np.empty(n_boot, dtype=np.float64)
        b_rms = np.empty(n_boot, dtype=np.float64)
        b_med = np.empty(n_boot, dtype=np.float64)
        max_rows = max(16, int(6_000_000 // max(n_finite, 1)))
        step = min(chunk_size, max_rows, n_boot)
        done = 0
        while done < n_boot:
            bs = min(step, n_boot - done)
            idx = rng.integers(0, n_finite, size=(bs, n_finite), dtype=np.int32)
            mat = arr[idx]
            qs = np.quantile(mat, [Q_SIGMA_LO, 0.5, Q_SIGMA_HI], axis=1)
            b_iqr[done : done + bs] = 0.5 * (qs[2] - qs[0])
            b_med[done : done + bs] = qs[1]
            b_rms[done : done + bs] = np.std(mat, axis=1, ddof=1)
            cs, cm, _ = _vectorized_clipped_core_batch(mat)
            b_core[done : done + bs] = cs
            b_mcore[done : done + bs] = cm
            done += bs
    else:
        # Exact pre-sorted cluster-weight bootstrap (handles both ragged clusters & large N in seconds!)
        order = np.argsort(arr, kind="mergesort")
        sorted_vals = arr[order]
        if cidx_contiguous is not None:
            sorted_cidx = cidx_contiguous[order]
        else:
            sorted_cidx = np.arange(n_finite, dtype=np.int32)
            n_clusters = n_finite
        x_shift = float(pt_med)
        sorted_u = sorted_vals - x_shift
        sorted_u2 = sorted_u * sorted_u

        n_splits = max(1, min(int(workers), n_boot))
        ss = np.random.SeedSequence(int(seed))
        child_seeds = ss.spawn(n_splits)
        base_reps = n_boot // n_splits
        rem = n_boot % n_splits
        jobs = [
            (
                sorted_vals,
                sorted_cidx,
                sorted_u,
                sorted_u2,
                x_shift,
                n_clusters,
                base_reps + (1 if i < rem else 0),
                child_seeds[i],
            )
            for i in range(n_splits)
        ]
        if n_splits > 1 and n_boot >= 200:
            with ProcessPoolExecutor(max_workers=n_splits) as pool:
                chunks = list(pool.map(_presorted_cluster_boot_worker, jobs))
        else:
            chunks = [_presorted_cluster_boot_worker(j) for j in jobs]
        b_iqr = np.concatenate([c[0] for c in chunks])
        b_core = np.concatenate([c[1] for c in chunks])
        b_mcore = np.concatenate([c[2] for c in chunks])
        b_rms = np.concatenate([c[3] for c in chunks])
        b_med = np.concatenate([c[4] for c in chunks])

    return {
        "n_raw": n_raw,
        "n_finite": n_finite,
        "n_invalid": n_invalid,
        "n_clusters": n_clusters,
        "n_boot": int(n_boot),
        "iqr68_half": _ci_summary(pt_iqr, b_iqr),
        "sigma_core": _ci_summary(pt_core, b_core),
        "rms": _ci_summary(pt_rms, b_rms),
        "rms_uncentered": pt_rms_unc,
        "median": _ci_summary(pt_med, b_med),
        "mean": pt_mean,
        "mean_core": _ci_summary(pt_mcore, b_mcore),
        "f_keep": float(core["f_keep"]),
        "n_keep": int(core["n_keep"]),
        "q95_abs": pt_q95,
        "tail_gt_020": pt_t20,
        "tail_gt_050": pt_t50,
    }


def compute_shrinkage_slope_and_offset(
    qop_pos: np.ndarray,
    qop_neg: np.ndarray,
    p_ref_gev: float,
    n_boot: int = 10000,
    seed: int = 13001,
    qop_true_pos: np.ndarray | None = None,
    qop_true_neg: np.ndarray | None = None,
) -> dict[str, Any]:
    """Exact paired mu+/mu- prior-shrinkage slope (1 - lambda) and offset delta_kappa_0.

    Model: E[kappa_hat | kappa_true] = (1 - lambda) * kappa_true + delta_kappa_0.
    Solving the paired mu+ / mu- system:
        1 - lambda = (<kappa_hat>_+ - <kappa_hat>_-) / (<kappa_true>_+ - <kappa_true>_-)
        delta_kappa_0 = 0.5*(<kappa_hat>_+ + <kappa_hat>_-) - (1 - lambda) * 0.5*(<kappa_true>_+ + <kappa_true>_-)

    When `qop_true_pos` / `qop_true_neg` are provided, iterative 3-sigma clipping is
    performed strictly on the residuals `kappa_hat - kappa_true`, and BOTH numerator
    and denominator are averaged on the EXACT SAME core mask — eliminating skewed-truth
    clipping bias (guaranteed 1 - lambda == 1.0 and delta_kappa_0 == 0.0 to <1e-12 on
    an unbiased oracle `kappa_hat == kappa_true` for any truth spectrum!).
    """
    kp = np.asarray(qop_pos, dtype=np.float64)
    km = np.asarray(qop_neg, dtype=np.float64)
    mp = np.isfinite(kp)
    mm = np.isfinite(km)
    kp = kp[mp]
    km = km[mm]

    if qop_true_pos is not None and qop_true_neg is not None:
        tp = np.asarray(qop_true_pos, dtype=np.float64)[mp]
        tm = np.asarray(qop_true_neg, dtype=np.float64)[mm]
        vp = np.isfinite(tp)
        vm = np.isfinite(tm)
        kp, tp = kp[vp], tp[vp]
        km, tm = km[vm], tm[vm]
        use_per_track_truth = True
    else:
        tp = np.full(kp.size, +1.0 / p_ref_gev, dtype=np.float64) if p_ref_gev > 0 else np.full(kp.size, np.nan)
        tm = np.full(km.size, -1.0 / p_ref_gev, dtype=np.float64) if p_ref_gev > 0 else np.full(km.size, np.nan)
        use_per_track_truth = False

    n_p = int(kp.size)
    n_m = int(km.size)
    if n_p < 2 or n_m < 2 or not math.isfinite(p_ref_gev) or p_ref_gev <= 0.0:
        empty_ci = {"value": None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}
        return {
            "n_pos": n_p,
            "n_neg": n_m,
            "p_ref_GeV": float(p_ref_gev) if math.isfinite(p_ref_gev) else None,
            "one_minus_lambda_core": dict(empty_ci),
            "one_minus_lambda_median": dict(empty_ci),
            "delta_kappa0_core_GeVinv": dict(empty_ci),
            "delta_kappa0_median_GeVinv": dict(empty_ci),
            "p_times_delta_kappa0_core": dict(empty_ci),
            "p_times_delta_kappa0_median": dict(empty_ci),
        }

    # Point estimates: clip on residuals (kp - tp) / (km - tm) so truth & reco share exact masks!
    if use_per_track_truth:
        mask_p, _, _, _ = clipped_core_mask(kp - tp)
        mask_m, _, _, _ = clipped_core_mask(km - tm)
        mp_core = float(np.mean(kp[mask_p]))
        mm_core = float(np.mean(km[mask_m]))
        tp_bar_c = float(np.mean(tp[mask_p]))
        tm_bar_c = float(np.mean(tm[mask_m]))
        denom_core = tp_bar_c - tm_bar_c
        t_mid_core = 0.5 * (tp_bar_c + tm_bar_c)

        mp_med = float(np.median(kp))
        mm_med = float(np.median(km))
        tp_med = float(np.median(tp))
        tm_med = float(np.median(tm))
        denom_med = tp_med - tm_med
        t_mid_med = 0.5 * (tp_med + tm_med)
    else:
        cp = clipped_core_stats(kp)
        cm = clipped_core_stats(km)
        mp_core, mm_core = float(cp["mean_core"]), float(cm["mean_core"])
        mp_med, mm_med = float(np.median(kp)), float(np.median(km))
        denom_core = 2.0 / p_ref_gev
        denom_med = 2.0 / p_ref_gev
        t_mid_core = 0.0
        t_mid_med = 0.0

    oml_core = (mp_core - mm_core) / denom_core if abs(denom_core) > 1.0e-15 else float("nan")
    oml_med = (mp_med - mm_med) / denom_med if abs(denom_med) > 1.0e-15 else float("nan")
    dk0_core = (0.5 * (mp_core + mm_core) - oml_core * t_mid_core) if math.isfinite(oml_core) else float("nan")
    dk0_med = (0.5 * (mp_med + mm_med) - oml_med * t_mid_med) if math.isfinite(oml_med) else float("nan")

    if n_boot <= 0:
        def _nb(v: float) -> dict[str, float | None]:
            return {"value": float(v) if math.isfinite(v) else None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}

        return {
            "n_pos": n_p,
            "n_neg": n_m,
            "p_ref_GeV": float(p_ref_gev),
            "one_minus_lambda_core": _nb(oml_core),
            "one_minus_lambda_median": _nb(oml_med),
            "delta_kappa0_core_GeVinv": _nb(dk0_core),
            "delta_kappa0_median_GeVinv": _nb(dk0_med),
            "p_times_delta_kappa0_core": _nb(p_ref_gev * dk0_core),
            "p_times_delta_kappa0_median": _nb(p_ref_gev * dk0_med),
        }

    rng = np.random.default_rng(int(seed))
    b_oml_c = np.empty(n_boot, dtype=np.float64)
    b_oml_m = np.empty(n_boot, dtype=np.float64)
    b_dk0_c = np.empty(n_boot, dtype=np.float64)
    b_dk0_m = np.empty(n_boot, dtype=np.float64)

    res_p = kp - tp
    res_m = km - tm
    max_rows = max(16, int(4_000_000 // max(n_p, n_m, 1)))
    step = min(250, max_rows, n_boot)
    done = 0
    while done < n_boot:
        bs = min(step, n_boot - done)
        ip = rng.integers(0, n_p, size=(bs, n_p), dtype=np.int32)
        im = rng.integers(0, n_m, size=(bs, n_m), dtype=np.int32)
        mat_p = kp[ip]
        mat_m = km[im]
        mu_pm = np.median(mat_p, axis=1)
        mu_mm = np.median(mat_m, axis=1)

        if use_per_track_truth:
            tp_b = tp[ip]
            tm_b = tm[im]
            _, _, kp_mask = _vectorized_clipped_core_batch(res_p[ip])
            _, _, km_mask = _vectorized_clipped_core_batch(res_m[im])
            cnt_p = np.maximum(kp_mask.sum(axis=1), 1).astype(np.float64)
            cnt_m = np.maximum(km_mask.sum(axis=1), 1).astype(np.float64)
            mu_pc = np.where(kp_mask, mat_p, 0.0).sum(axis=1) / cnt_p
            mu_mc = np.where(km_mask, mat_m, 0.0).sum(axis=1) / cnt_m
            tp_c = np.where(kp_mask, tp_b, 0.0).sum(axis=1) / cnt_p
            tm_c = np.where(km_mask, tm_b, 0.0).sum(axis=1) / cnt_m
            d_c = tp_c - tm_c
            tmid_c = 0.5 * (tp_c + tm_c)

            tp_med_b = np.median(tp_b, axis=1)
            tm_med_b = np.median(tm_b, axis=1)
            d_m = tp_med_b - tm_med_b
            tmid_m = 0.5 * (tp_med_b + tm_med_b)
        else:
            _, mu_pc, _ = _vectorized_clipped_core_batch(mat_p)
            _, mu_mc, _ = _vectorized_clipped_core_batch(mat_m)
            d_c = np.full(bs, denom_core, dtype=np.float64)
            d_m = np.full(bs, denom_med, dtype=np.float64)
            tmid_c = np.zeros(bs, dtype=np.float64)
            tmid_m = np.zeros(bs, dtype=np.float64)

        oml_c_b = np.where(np.abs(d_c) > 1.0e-15, (mu_pc - mu_mc) / d_c, np.nan)
        oml_m_b = np.where(np.abs(d_m) > 1.0e-15, (mu_pm - mu_mm) / d_m, np.nan)
        b_oml_c[done : done + bs] = oml_c_b
        b_oml_m[done : done + bs] = oml_m_b
        b_dk0_c[done : done + bs] = 0.5 * (mu_pc + mu_mc) - oml_c_b * tmid_c
        b_dk0_m[done : done + bs] = 0.5 * (mu_pm + mu_mm) - oml_m_b * tmid_m
        done += bs

    return {
        "n_pos": n_p,
        "n_neg": n_m,
        "p_ref_GeV": float(p_ref_gev),
        "one_minus_lambda_core": _ci_summary(oml_core, b_oml_c),
        "one_minus_lambda_median": _ci_summary(oml_med, b_oml_m),
        "delta_kappa0_core_GeVinv": _ci_summary(dk0_core, b_dk0_c),
        "delta_kappa0_median_GeVinv": _ci_summary(dk0_med, b_dk0_m),
        "p_times_delta_kappa0_core": _ci_summary(p_ref_gev * dk0_core, p_ref_gev * b_dk0_c),
        "p_times_delta_kappa0_median": _ci_summary(p_ref_gev * dk0_med, p_ref_gev * b_dk0_m),
    }


def compute_paired_ratio_ci(
    vals_num: np.ndarray,
    vals_den: np.ndarray,
    cluster_ids: np.ndarray | None = None,
    n_boot: int = 10000,
    seed: int = 13001,
    workers: int = 1,
) -> dict[str, Any]:
    """Paired bootstrap CI on width ratio sigma(num) / sigma(den) on identical events."""
    a = np.asarray(vals_num, dtype=np.float64)
    b = np.asarray(vals_den, dtype=np.float64)
    good = np.isfinite(a) & np.isfinite(b)
    a = a[good]
    b = b[good]
    n_pair = int(a.size)
    if n_pair < 2:
        empty = {"value": None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}
        return {"n_paired": n_pair, "n_clusters": n_pair, "iqr68_ratio": dict(empty), "core_ratio": dict(empty), "rms_ratio": dict(empty)}

    ia, ib = iqr68_half(a), iqr68_half(b)
    ca = float(clipped_core_stats(a)["sigma_core"])
    cb = float(clipped_core_stats(b)["sigma_core"])
    ra, rb = float(np.std(a, ddof=1)), float(np.std(b, ddof=1))

    pt_iqr = ia / ib if (math.isfinite(ia) and math.isfinite(ib) and ib > 0.0) else float("nan")
    pt_core = ca / cb if (math.isfinite(ca) and math.isfinite(cb) and cb > 0.0) else float("nan")
    pt_rms = ra / rb if (math.isfinite(ra) and math.isfinite(rb) and rb > 0.0) else float("nan")

    use_clusters = False
    n_clusters = n_pair
    cidx_contiguous: np.ndarray | None = None
    if cluster_ids is not None:
        cids = np.asarray(cluster_ids)[good]
        _, inv_cidx = np.unique(cids, return_inverse=True)
        n_clusters = int(np.max(inv_cidx)) + 1 if inv_cidx.size > 0 else 0
        if n_clusters < n_pair:
            use_clusters = True
            cidx_contiguous = inv_cidx.astype(np.int32)

    if n_boot <= 0 or n_clusters < 2:
        def _nb(v: float) -> dict[str, float | None]:
            return {"value": float(v) if math.isfinite(v) else None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}

        return {"n_paired": n_pair, "n_clusters": n_clusters, "iqr68_ratio": _nb(pt_iqr), "core_ratio": _nb(pt_core), "rms_ratio": _nb(pt_rms)}

    if (not use_clusters) and n_pair <= 20000:
        rng = np.random.default_rng(int(seed))
        bi = np.empty(n_boot, dtype=np.float64)
        bc = np.empty(n_boot, dtype=np.float64)
        br = np.empty(n_boot, dtype=np.float64)
        max_rows = max(16, int(4_000_000 // max(n_pair, 1)))
        step = min(250, max_rows, n_boot)
        done = 0
        while done < n_boot:
            bs = min(step, n_boot - done)
            idx = rng.integers(0, n_pair, size=(bs, n_pair), dtype=np.int32)
            ma = a[idx]
            mb = b[idx]
            qa = np.quantile(ma, [Q_SIGMA_LO, Q_SIGMA_HI], axis=1)
            qb = np.quantile(mb, [Q_SIGMA_LO, Q_SIGMA_HI], axis=1)
            ia_b = 0.5 * (qa[1] - qa[0])
            ib_b = 0.5 * (qb[1] - qb[0])
            bi[done : done + bs] = np.where(ib_b > 0, ia_b / ib_b, np.nan)
            ca_b, _, _ = _vectorized_clipped_core_batch(ma)
            cb_b, _, _ = _vectorized_clipped_core_batch(mb)
            bc[done : done + bs] = np.where(cb_b > 0, ca_b / cb_b, np.nan)
            ra_b = np.std(ma, axis=1, ddof=1)
            rb_b = np.std(mb, axis=1, ddof=1)
            br[done : done + bs] = np.where(rb_b > 0, ra_b / rb_b, np.nan)
            done += bs
    else:
        ord_a = np.argsort(a, kind="mergesort")
        ord_b = np.argsort(b, kind="mergesort")
        sa, sb = a[ord_a], b[ord_b]
        if cidx_contiguous is not None:
            ca_idx = cidx_contiguous[ord_a]
            cb_idx = cidx_contiguous[ord_b]
        else:
            base_idx = np.arange(n_pair, dtype=np.int32)
            ca_idx = base_idx[ord_a]
            cb_idx = base_idx[ord_b]
            n_clusters = n_pair
        sh_a, sh_b = float(np.median(sa)), float(np.median(sb))
        ua, ub = sa - sh_a, sb - sh_b
        u2a, u2b = ua * ua, ub * ub

        n_splits = max(1, min(int(workers), n_boot))
        ss = np.random.SeedSequence(int(seed))
        child_seeds = ss.spawn(n_splits)
        base_reps = n_boot // n_splits
        rem = n_boot % n_splits
        jobs = [
            (
                sa, ca_idx, ua, u2a, sh_a,
                sb, cb_idx, ub, u2b, sh_b,
                n_clusters, base_reps + (1 if i < rem else 0), child_seeds[i],
            )
            for i in range(n_splits)
        ]
        if n_splits > 1 and n_boot >= 200:
            with ProcessPoolExecutor(max_workers=n_splits) as pool:
                chunks = list(pool.map(_presorted_paired_cluster_boot_worker, jobs))
        else:
            chunks = [_presorted_paired_cluster_boot_worker(j) for j in jobs]
        bi = np.concatenate([c[0] for c in chunks])
        bc = np.concatenate([c[1] for c in chunks])
        br = np.concatenate([c[2] for c in chunks])

    return {
        "n_paired": n_pair,
        "n_clusters": n_clusters,
        "iqr68_ratio": _ci_summary(pt_iqr, bi),
        "core_ratio": _ci_summary(pt_core, bc),
        "rms_ratio": _ci_summary(pt_rms, br),
    }


def make_hist_record(values: np.ndarray, xmin: float, xmax: float, nbins: int) -> dict[str, Any]:
    """Build standard half-open `[xmin, xmax)` bin-counts record matching ROOT TH1.

    Guarantees `underflow + sum(counts) + overflow == finite_entries` with zero double-counting at `xmax`.
    """
    raw = np.asarray(values, dtype=np.float64)
    n_raw = int(raw.size)
    fin_mask = np.isfinite(raw)
    arr = raw[fin_mask]
    n_fin = int(arr.size)
    n_inv = n_raw - n_fin
    uf = int(np.sum(arr < xmin))
    of = int(np.sum(arr >= xmax))
    in_range = arr[(arr >= xmin) & (arr < xmax)]
    edges = np.linspace(float(xmin), float(xmax), int(nbins) + 1)
    counts, _ = np.histogram(in_range, bins=edges)
    counts_i = counts.astype(np.int64)
    return {
        "xmin": float(xmin),
        "xmax": float(xmax),
        "nbins": int(nbins),
        "raw_entries": n_raw,
        "finite_entries": n_fin,
        "underflow": uf,
        "overflow": of,
        "invalid": n_inv,
        "counts": counts_i.tolist(),
        "sumw": counts_i.astype(np.float64).tolist(),
        "sumw2": counts_i.astype(np.float64).tolist(),
    }


def verify_shard_ranges(
    ranges_by_file: Mapping[str, Sequence[tuple[int, int, str]]],
    context_label: str,
) -> dict[str, int]:
    """Verify zero overlapping `(skip_events, skip_events + n_events)` intervals per file_id."""
    total_events = 0
    for fid, ivals in ranges_by_file.items():
        ordered = sorted(ivals, key=lambda x: (x[0], x[1]))
        for prev, cur in zip(ordered, ordered[1:]):
            if cur[0] < prev[1]:
                raise ValueError(
                    f"Overlapping shard event range in {context_label}/{fid}: "
                    f"{prev} overlaps {cur}"
                )
        for lo, hi, _ in ordered:
            if hi <= lo:
                raise ValueError(f"Non-positive event range in {context_label}/{fid}: {(lo, hi)}")
            total_events += int(hi - lo)
    return {"n_file_ids": len(ranges_by_file), "total_events": int(total_events)}


# ---------------------------------------------------------------------------
# Prong A.1: S11-B4 (6,000 mono-E muons with exact local G4 truth p_G4(S1))
# ---------------------------------------------------------------------------


def _read_s11_b4_shard(path_str: str) -> dict[str, Any]:
    fp = Path(path_str)
    with gzip.open(fp, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    shard_id = str(data["shard_id"])
    beam_p = float(data["beam_p_GeV"])
    pdg = int(data["pdg"])
    rows: list[dict[str, Any]] = []
    for ev in data["events"]:
        src_entry = int(ev["source_entry"])
        q_true = int(ev["charge_true"])
        p_prod = float(ev["prod"]["p_GeV"])
        s1_sensor = ev.get("sensor_truth", {}).get("S1", {}).get("p_first_GeV")
        s1_plane = ev.get("planes", {}).get("z_p47_4_s1", {}).get("p_GeV")
        p_g4_s1 = float(s1_sensor) if s1_sensor is not None else (float(s1_plane) if s1_plane is not None else float("nan"))
        p_g4_s1_src = "sensor_S1_first" if s1_sensor is not None else "plane_z47_4"
        arm_r7 = ev.get("arms", {}).get("R7_all_stage09", {})
        trk = arm_r7.get("track")
        has_trk = trk is not None
        rows.append(
            {
                "shard_id": shard_id,
                "source_entry": src_entry,
                "beam_p_GeV": beam_p,
                "pdg": pdg,
                "q_true": q_true,
                "p_prod_GeV": p_prod,
                "p_g4_s1_GeV": p_g4_s1,
                "p_g4_s1_source": p_g4_s1_src,
                "has_track": bool(has_trk),
                "is_good95": bool(trk["is_good95"]) if has_trk else False,
                "n_meas": int(trk["n_meas"]) if has_trk else 0,
                "chi2_ndof": float(trk["chi2_ndof"]) if has_trk else float("nan"),
                "rmax_hit_mm": float(trk["rmax_hit_mm"]) if has_trk else float("nan"),
                "purity": float(trk["purity"]) if has_trk else 0.0,
                "q_reco": int(trk["q_reco"]) if has_trk else 0,
                "qop_fit": float(trk["qop_fit"]) if has_trk else float("nan"),
                "err_qop_fit": float(trk["err_qop_fit"]) if has_trk else float("nan"),
                "p_reco_GeV": float(trk["p_reco_GeV"]) if has_trk else float("nan"),
            }
        )
    return {
        "shard_id": shard_id,
        "beam_p_GeV": beam_p,
        "pdg": pdg,
        "n_events": int(data["n_events"]),
        "rows": rows,
    }


def extract_s11_b4(
    s11_b4_root: Path,
    workers: int = 8,
    n_boot: int = 10000,
    seed: int = 13001,
) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    """Extract S11-B4 (6k mono-E muons, exact local p_G4(S1) vs p_prod)."""
    shard_files = sorted(s11_b4_root.glob("*/events_compact.json.gz"))
    if not shard_files:
        raise FileNotFoundError(f"No S11-B4 events_compact.json.gz under {s11_b4_root}")

    if workers > 1 and len(shard_files) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(shard_files))) as pool:
            parsed = list(pool.map(_read_s11_b4_shard, [str(p) for p in shard_files]))
    else:
        parsed = [_read_s11_b4_shard(str(p)) for p in shard_files]

    seen_keys: set[tuple[str, int]] = set()
    all_rows: list[dict[str, Any]] = []
    for sh in parsed:
        for r in sh["rows"]:
            key = (r["shard_id"], r["source_entry"])
            if key in seen_keys:
                raise ValueError(f"Duplicate S11-B4 EventKey detected: {key}")
            seen_keys.add(key)
            all_rows.append(r)

    n_total = len(all_rows)
    beam_p = np.array([r["beam_p_GeV"] for r in all_rows], dtype=np.float64)
    q_true = np.array([r["q_true"] for r in all_rows], dtype=np.int8)
    p_prod = np.array([r["p_prod_GeV"] for r in all_rows], dtype=np.float64)
    p_s1 = np.array([r["p_g4_s1_GeV"] for r in all_rows], dtype=np.float64)
    has_trk = np.array([r["has_track"] for r in all_rows], dtype=bool)
    is_g95 = np.array([r["is_good95"] for r in all_rows], dtype=bool)
    purity = np.array([r["purity"] for r in all_rows], dtype=np.float64)
    q_reco = np.array([r["q_reco"] for r in all_rows], dtype=np.int8)
    qop_fit = np.array([r["qop_fit"] for r in all_rows], dtype=np.float64)
    err_qop = np.array([r["err_qop_fit"] for r in all_rows], dtype=np.float64)
    n_meas = np.array([r["n_meas"] for r in all_rows], dtype=np.int16)

    qop_s1 = np.where(p_s1 > 0.0, q_true / p_s1, np.nan)
    qop_prod = np.where(p_prod > 0.0, q_true / p_prod, np.nan)
    res_s1 = (qop_fit - qop_s1) / np.abs(qop_s1)
    res_prod = (qop_fit - qop_prod) / np.abs(qop_prod)
    pull_s1 = np.where(err_qop > 0.0, (qop_fit - qop_s1) / err_qop, np.nan)
    kf_rel_s1 = err_qop * p_s1
    straggling = (p_s1 - p_prod) / p_prod

    energies = sorted(float(e) for e in np.unique(beam_p))
    by_energy: dict[str, Any] = {}
    for idx_e, energy in enumerate(energies):
        sel_e = np.isclose(beam_p, energy)
        sel_match = sel_e & has_trk & (purity >= 0.70) & np.isfinite(qop_fit)
        sel_g95 = sel_match & is_g95
        sel_g95_s1 = sel_g95 & np.isfinite(p_s1) & (p_s1 > 0.0)

        p_s1_med = float(np.median(p_s1[sel_g95_s1])) if np.any(sel_g95_s1) else energy
        n_e = int(np.sum(sel_e))
        n_g95 = int(np.sum(sel_g95_s1))
        n_mis = int(np.sum(sel_g95_s1 & (q_reco != q_true)))

        pos_mask = sel_g95_s1 & (q_true > 0)
        neg_mask = sel_g95_s1 & (q_true < 0)
        strag_iqr = iqr68_half(straggling[sel_g95_s1]) if n_g95 >= 2 else float("nan")

        by_energy[f"{energy:.0f}"] = {
            "beam_p_GeV": energy,
            "p_g4_s1_median_GeV": p_s1_med,
            "p_g4_s1_mean_GeV": float(np.mean(p_s1[sel_g95_s1])) if n_g95 > 0 else None,
            "n_events": n_e,
            "n_matched": int(np.sum(sel_match)),
            "n_good95": n_g95,
            "eff_good95": wilson_interval(n_g95, n_e),
            "charge_misid_good95": wilson_interval(n_mis, n_g95),
            "eloss_frac_s1_vs_prod_median": float(np.median(straggling[sel_g95_s1])) if n_g95 > 0 else None,
            "eloss_frac_s1_vs_prod_iqr68": strag_iqr if math.isfinite(strag_iqr) else None,
            "res_qop_vs_p_g4_s1_good95": compute_width_metrics(
                res_s1[sel_g95_s1], n_boot=n_boot, seed=seed + 100 + idx_e
            ),
            "res_qop_vs_p_g4_s1_all_matched": compute_width_metrics(
                res_s1[sel_match], n_boot=n_boot, seed=seed + 200 + idx_e
            ),
            "res_qop_vs_p_prod_good95": compute_width_metrics(
                res_prod[sel_g95_s1], n_boot=n_boot, seed=seed + 300 + idx_e
            ),
            "pull_qop_vs_p_g4_s1_good95": compute_width_metrics(
                pull_s1[sel_g95_s1], n_boot=n_boot, seed=seed + 400 + idx_e
            ),
            "kf_rel_err_s1_mean": float(np.mean(kf_rel_s1[sel_g95_s1])) if n_g95 > 0 else None,
            "kf_rel_err_s1_median": float(np.median(kf_rel_s1[sel_g95_s1])) if n_g95 > 0 else None,
            "shrinkage_vs_p_g4_s1": compute_shrinkage_slope_and_offset(
                qop_fit[pos_mask],
                qop_fit[neg_mask],
                p_ref_gev=p_s1_med,
                n_boot=n_boot,
                seed=seed + 500 + idx_e,
                qop_true_pos=qop_s1[pos_mask],
                qop_true_neg=qop_s1[neg_mask],
            ),
            "shrinkage_vs_p_prod": compute_shrinkage_slope_and_offset(
                qop_fit[pos_mask],
                qop_fit[neg_mask],
                p_ref_gev=energy,
                n_boot=n_boot,
                seed=seed + 600 + idx_e,
                qop_true_pos=qop_prod[pos_mask],
                qop_true_neg=qop_prod[neg_mask],
            ),
        }

    summary = {
        "source": str(s11_b4_root),
        "arm": "R7_all_stage09",
        "stage": "pre_refit_ckf_3st_fwd",
        "calypso_git_sha": "e74961b0caf0b00c5582d6391015e7047419ce14",
        "frame": "physical_faser_F",
        "units": {"p": "GeV", "qop": "GeV^-1"},
        "truth_reference": "exact_local_G4_p_at_S1_vs_upstream_p_prod_z_m3990mm",
        "selection": "has_track & purity>=0.70 & is_good95 (primary); also all_matched",
        "n_shards": len(shard_files),
        "n_events": n_total,
        "energies_GeV": energies,
        "by_energy": by_energy,
    }
    arrays = {
        "s11_b4_beam_p_GeV": beam_p,
        "s11_b4_q_true": q_true,
        "s11_b4_p_prod_GeV": p_prod,
        "s11_b4_p_g4_s1_GeV": p_s1,
        "s11_b4_has_track": has_trk,
        "s11_b4_is_good95": is_g95,
        "s11_b4_purity": purity,
        "s11_b4_q_reco": q_reco,
        "s11_b4_qop_fit": qop_fit,
        "s11_b4_err_qop_fit": err_qop,
        "s11_b4_n_meas": n_meas,
    }
    return summary, arrays


# ---------------------------------------------------------------------------
# Prong A.2: S11-B1/B2 (`00_shared_tuples/shards/{100116,100117,100044,110033,110051}`)
# ---------------------------------------------------------------------------


def _read_s11_tuple_file(args_tuple: tuple[str, str, float, int]) -> dict[str, Any]:
    """Worker: read one S11 shared-tuple ROOT file for one target arm & signal PDG species.

    NEVER touches `seeds_compact` (strictly immune to RootSeedWriteTool `t_p` bug).
    Filters fiducial `truth_particles` strictly to `|pdg| == target_pdg_abs` so non-signal
    secondaries (`e-/p/pi+`) never contaminate muon/dark-photon ensembles.
    """
    path_str, arm_name, purity_cut, target_pdg_abs = args_tuple
    fp = Path(path_str)
    with uproot.open(fp) as rf:
        schema_obj = rf["stage11_schema_json"]
        schema = json.loads(schema_obj.member("fTitle"))
        if not schema.get("seed_bug_guard_t_p_disabled", False):
            raise RuntimeError(f"Seed bug guard missing in {fp}")
        arm_id_map = schema.get("arm_id_map", {})
        if arm_name not in arm_id_map:
            raise KeyError(f"Arm {arm_name!r} absent from {fp} (has {list(arm_id_map.keys())})")
        target_arm_id = int(arm_id_map[arm_name])

        tp = rf["truth_particles"].arrays(
            [
                "file_id",
                "source_entry",
                "barcode",
                "pdg",
                "charge",
                "is_fiducial",
                "p_prod",
                "p_disc_st1",
            ],
            library="np",
        )
        tc = rf["tracks_compact"].arrays(
            [
                "file_id",
                "source_entry",
                "arm_id",
                "has_fit",
                "is_good95",
                "n_meas",
                "chi2_ndof",
                "q_reco",
                "qop_fit",
                "err_qop_fit",
                "maj_bc",
                "purity",
            ],
            library="np",
        )

    fid_all = tp["is_fiducial"] == 1
    pdg_all = tp["pdg"].astype(np.int32)
    fid_mask = fid_all & (np.abs(pdg_all) == int(target_pdg_abs))
    n_non_signal_dropped = int(np.sum(fid_all & ~fid_mask))

    t_fid = tp["file_id"][fid_mask].astype(np.int64)
    t_ent = tp["source_entry"][fid_mask].astype(np.int64)
    t_bc = tp["barcode"][fid_mask].astype(np.int64)
    t_pdg = pdg_all[fid_mask]
    t_q = tp["charge"][fid_mask].astype(np.int8)
    t_p_prod = tp["p_prod"][fid_mask].astype(np.float64)
    t_p_st1 = tp["p_disc_st1"][fid_mask].astype(np.float64)
    t_p_st1_eff = np.where(np.isfinite(t_p_st1) & (t_p_st1 > 0.0), t_p_st1, t_p_prod)

    truth_index: dict[tuple[int, int, int], int] = {}
    for i in range(t_fid.size):
        truth_index[(int(t_fid[i]), int(t_ent[i]), int(t_bc[i]))] = i

    trk_mask = (
        (tc["arm_id"] == target_arm_id)
        & (tc["has_fit"] == 1)
        & (tc["purity"] >= purity_cut)
        & np.isfinite(tc["qop_fit"])
    )
    c_fid = tc["file_id"][trk_mask]
    c_ent = tc["source_entry"][trk_mask]
    c_bc = tc["maj_bc"][trk_mask]
    c_g95 = tc["is_good95"][trk_mask]
    c_nmeas = tc["n_meas"][trk_mask]
    c_chi2 = tc["chi2_ndof"][trk_mask]
    c_qr = tc["q_reco"][trk_mask]
    c_qop = tc["qop_fit"][trk_mask]
    c_err = tc["err_qop_fit"][trk_mask]
    c_pur = tc["purity"][trk_mask]

    n_t = int(t_fid.size)
    best_nmeas = np.full(n_t, -1, dtype=np.int32)
    best_chi2 = np.full(n_t, np.inf, dtype=np.float64)
    matched = np.zeros(n_t, dtype=bool)
    out_g95 = np.zeros(n_t, dtype=bool)
    out_qr = np.zeros(n_t, dtype=np.int8)
    out_qop = np.full(n_t, np.nan, dtype=np.float64)
    out_err = np.full(n_t, np.nan, dtype=np.float64)
    out_pur = np.zeros(n_t, dtype=np.float32)
    out_nmeas = np.zeros(n_t, dtype=np.int16)

    for j in range(c_fid.size):
        idx = truth_index.get((int(c_fid[j]), int(c_ent[j]), int(c_bc[j])))
        if idx is None:
            continue
        nm = int(c_nmeas[j])
        ch = float(c_chi2[j]) if math.isfinite(float(c_chi2[j])) else 1e9
        if (nm > best_nmeas[idx]) or (nm == best_nmeas[idx] and ch < best_chi2[idx]):
            best_nmeas[idx] = nm
            best_chi2[idx] = ch
            matched[idx] = True
            out_g95[idx] = bool(c_g95[j])
            out_qr[idx] = int(c_qr[j])
            out_qop[idx] = float(c_qop[j])
            out_err[idx] = float(c_err[j])
            out_pur[idx] = float(c_pur[j])
            out_nmeas[idx] = nm

    # Collision-proof uint64 EventKey & ParticleKey: file_id (12b) | source_entry (24b) | barcode (28b)
    if t_fid.size > 0:
        if int(np.max(t_fid)) >= (1 << 12) or int(np.min(t_fid)) < 0:
            raise ValueError(f"file_id out of 12-bit packing range in {fp}")
        if int(np.max(t_ent)) >= (1 << 24) or int(np.min(t_ent)) < 0:
            raise ValueError(f"source_entry out of 24-bit packing range in {fp}")
        if int(np.max(t_bc)) >= (1 << 28) or int(np.min(t_bc)) < 0:
            raise ValueError(f"barcode out of 28-bit packing range in {fp}")
    ev_key = (t_fid.astype(np.uint64) << np.uint64(24)) | t_ent.astype(np.uint64)
    part_key = (ev_key << np.uint64(28)) | t_bc.astype(np.uint64)

    return {
        "file_id_str": str(schema["file_id"]),
        "skip_events": int(schema["skip_events"]),
        "n_events": int(schema["n_events"]),
        "shard_name": fp.name,
        "n_non_signal_dropped": n_non_signal_dropped,
        "ev_key": ev_key,
        "part_key": part_key,
        "pdg": t_pdg,
        "q_true": t_q,
        "p_prod": t_p_prod,
        "p_disc_st1": t_p_st1_eff,
        "matched": matched,
        "is_good95": out_g95,
        "q_reco": out_qr,
        "qop_fit": out_qop,
        "err_qop_fit": out_err,
        "purity": out_pur,
        "n_meas": out_nmeas,
    }


def _load_s11_dataset_arm(
    tuples_root: Path,
    dsid: str,
    arm_name: str,
    workers: int = 8,
    purity_cut: float = 0.70,
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    group = CANONICAL_S11_GROUPS[dsid][arm_name]
    target_pdg_abs = int(S11_DATASET_META[dsid]["pdg_abs"])
    ds_dir = tuples_root / dsid
    rfiles = sorted(ds_dir.glob(f"*/{group}/*/*.root"))
    if not rfiles:
        raise FileNotFoundError(f"No S11 tuple ROOT files found for {dsid}/{arm_name} ({group}) under {ds_dir}")

    job_args = [(str(p), arm_name, float(purity_cut), target_pdg_abs) for p in rfiles]
    if workers > 1 and len(job_args) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(job_args))) as pool:
            parts = list(pool.map(_read_s11_tuple_file, job_args))
    else:
        parts = [_read_s11_tuple_file(a) for a in job_args]

    ranges_by_file: dict[str, list[tuple[int, int, str]]] = {}
    n_dropped_sec = 0
    for pt in parts:
        sk = int(pt["skip_events"])
        nv = int(pt["n_events"])
        n_dropped_sec += int(pt["n_non_signal_dropped"])
        ranges_by_file.setdefault(pt["file_id_str"], []).append((sk, sk + nv, pt["shard_name"]))
    cov = verify_shard_ranges(ranges_by_file, f"S11/{dsid}/{arm_name}/{group}")

    keys = (
        "ev_key",
        "part_key",
        "pdg",
        "q_true",
        "p_prod",
        "p_disc_st1",
        "matched",
        "is_good95",
        "q_reco",
        "qop_fit",
        "err_qop_fit",
        "purity",
        "n_meas",
    )
    merged = {k: np.concatenate([p[k] for p in parts]) for k in keys}
    if merged["part_key"].size > 0:
        uniq = np.unique(merged["part_key"])
        if uniq.size != merged["part_key"].size:
            raise ValueError(
                f"Duplicate ParticleKeys in S11/{dsid}/{arm_name}: "
                f"{merged['part_key'].size - uniq.size} duplicates"
            )
    cov["n_shards"] = len(rfiles)
    cov["arm_group"] = group
    cov["signal_pdg_abs"] = target_pdg_abs
    cov["n_non_signal_secondaries_dropped"] = n_dropped_sec
    cov["n_fiducial_truth"] = int(merged["ev_key"].size)
    return merged, cov


def _summarize_s11_arm_bins(
    arr: Mapping[str, np.ndarray],
    truth_col: str,
    n_boot: int,
    seed: int,
    workers: int = 8,
) -> dict[str, Any]:
    """Compute truth-p binned & inclusive metrics for one S11 dataset/arm."""
    p_true = arr[truth_col]
    q_true = arr["q_true"]
    matched = arr["matched"]
    is_g95 = arr["is_good95"]
    q_reco = arr["q_reco"]
    qop_fit = arr["qop_fit"]
    err_qop = arr["err_qop_fit"]
    ev_key = arr["ev_key"]

    valid_p = np.isfinite(p_true) & (p_true > 0.0) & (q_true != 0)
    qop_true = np.where(valid_p, q_true / p_true, np.nan)
    res_qop = (qop_fit - qop_true) / np.abs(qop_true)
    pull_qop = np.where(err_qop > 0.0, (qop_fit - qop_true) / err_qop, np.nan)
    kf_rel = err_qop * p_true

    sel_g95 = valid_p & matched & is_g95 & np.isfinite(res_qop)
    n_fid = int(np.sum(valid_p))
    n_m = int(np.sum(valid_p & matched))
    n_g95 = int(np.sum(sel_g95))
    n_mis = int(np.sum(sel_g95 & (q_reco != q_true)))

    inclusive = {
        "n_fiducial": n_fid,
        "n_matched": n_m,
        "n_good95": n_g95,
        "eff_matched": wilson_interval(n_m, n_fid),
        "eff_good95": wilson_interval(n_g95, n_fid),
        "charge_misid_good95": wilson_interval(n_mis, n_g95),
        "res_qop_good95": compute_width_metrics(
            res_qop[sel_g95], cluster_ids=ev_key[sel_g95], n_boot=n_boot, seed=seed, workers=workers
        ),
        "pull_qop_good95": compute_width_metrics(
            pull_qop[sel_g95], cluster_ids=ev_key[sel_g95], n_boot=n_boot, seed=seed + 1, workers=workers
        ),
        "kf_rel_err_median": float(np.median(kf_rel[sel_g95])) if n_g95 > 0 else None,
        "kf_rel_err_mean": float(np.mean(kf_rel[sel_g95])) if n_g95 > 0 else None,
    }

    p_bins: list[dict[str, Any]] = []
    for ib in range(len(TRUTH_P_BIN_EDGES_GEV) - 1):
        p_lo = TRUTH_P_BIN_EDGES_GEV[ib]
        p_hi = TRUTH_P_BIN_EDGES_GEV[ib + 1]
        in_bin = valid_p & (p_true >= p_lo) & (p_true < p_hi)
        in_m = in_bin & matched
        in_g = in_bin & sel_g95
        nb_fid = int(np.sum(in_bin))
        nb_m = int(np.sum(in_m))
        nb_g = int(np.sum(in_g))
        nb_mis = int(np.sum(in_g & (q_reco != q_true)))
        p_bins.append(
            {
                "label": f"{p_lo:.0f}-{p_hi:.0f}",
                "p_lo_GeV": p_lo,
                "p_hi_GeV": p_hi,
                "p_center_geom_GeV": float(math.sqrt(p_lo * p_hi)),
                "p_median_GeV": float(np.median(p_true[in_g])) if nb_g > 0 else float(math.sqrt(p_lo * p_hi)),
                "n_fiducial": nb_fid,
                "n_matched": nb_m,
                "n_good95": nb_g,
                "eff_good95": wilson_interval(nb_g, nb_fid),
                "charge_misid_good95": wilson_interval(nb_mis, nb_g),
                "res_qop_good95": compute_width_metrics(
                    res_qop[in_g], cluster_ids=ev_key[in_g], n_boot=n_boot, seed=seed + 10 + ib, workers=workers
                ),
                "pull_qop_good95": compute_width_metrics(
                    pull_qop[in_g], cluster_ids=ev_key[in_g], n_boot=n_boot, seed=seed + 50 + ib, workers=workers
                ),
                "kf_rel_err_median": float(np.median(kf_rel[in_g])) if nb_g > 0 else None,
                "kf_rel_err_mean": float(np.mean(kf_rel[in_g])) if nb_g > 0 else None,
            }
        )

    return {"truth_column": truth_col, "inclusive": inclusive, "p_bins": p_bins}


def _paired_r7_vs_u0_bins(
    arr_r7: Mapping[str, np.ndarray],
    arr_u0: Mapping[str, np.ndarray],
    truth_col: str,
    n_boot: int,
    seed: int,
    workers: int = 8,
) -> dict[str, Any]:
    """Paired event-by-event R7 / U0 curvature resolution ratio on common Good95 truth particles."""
    m_r = arr_r7["matched"] & arr_r7["is_good95"] & np.isfinite(arr_r7["qop_fit"])
    m_u = arr_u0["matched"] & arr_u0["is_good95"] & np.isfinite(arr_u0["qop_fit"])
    pk_r = arr_r7["part_key"][m_r]
    pk_u = arr_u0["part_key"][m_u]
    common, idx_r_sub, idx_u_sub = np.intersect1d(pk_r, pk_u, assume_unique=True, return_indices=True)
    idx_r = np.flatnonzero(m_r)[idx_r_sub]
    idx_u = np.flatnonzero(m_u)[idx_u_sub]

    p_true = arr_r7[truth_col][idx_r]
    q_true = arr_r7["q_true"][idx_r]
    ev_key = arr_r7["ev_key"][idx_r]
    valid = np.isfinite(p_true) & (p_true > 0.0) & (q_true != 0)
    idx_r = idx_r[valid]
    idx_u = idx_u[valid]
    p_true = p_true[valid]
    q_true = q_true[valid]
    ev_key = ev_key[valid]

    qop_t = q_true / p_true
    res_r7 = (arr_r7["qop_fit"][idx_r] - qop_t) / np.abs(qop_t)
    res_u0 = (arr_u0["qop_fit"][idx_u] - qop_t) / np.abs(qop_t)

    inc = compute_paired_ratio_ci(res_r7, res_u0, cluster_ids=ev_key, n_boot=n_boot, seed=seed, workers=workers)
    p_bins: list[dict[str, Any]] = []
    for ib in range(len(TRUTH_P_BIN_EDGES_GEV) - 1):
        p_lo = TRUTH_P_BIN_EDGES_GEV[ib]
        p_hi = TRUTH_P_BIN_EDGES_GEV[ib + 1]
        in_b = (p_true >= p_lo) & (p_true < p_hi)
        rec = compute_paired_ratio_ci(
            res_r7[in_b], res_u0[in_b], cluster_ids=ev_key[in_b], n_boot=n_boot, seed=seed + 10 + ib, workers=workers
        )
        rec["label"] = f"{p_lo:.0f}-{p_hi:.0f}"
        rec["p_lo_GeV"] = p_lo
        rec["p_hi_GeV"] = p_hi
        rec["p_median_GeV"] = float(np.median(p_true[in_b])) if np.any(in_b) else float(math.sqrt(p_lo * p_hi))
        p_bins.append(rec)
    return {"n_common_good95": int(common.size), "inclusive": inc, "p_bins": p_bins}


def extract_s11_b1_b2(
    tuples_root: Path,
    datasets: Sequence[str] = ("100116", "100117", "100044", "110033", "110051"),
    workers: int = 8,
    n_boot: int = 10000,
    seed: int = 13001,
) -> dict[str, Any]:
    """Extract S11-B1 (150k muons) & S11-B2 (30k A'->e+e-) for R7_all_stage09 & U0_baseline."""
    ds_results: dict[str, Any] = {}
    cached_muon_r7: dict[str, dict[str, np.ndarray]] = {}

    for d_idx, dsid in enumerate(datasets):
        meta = S11_DATASET_META[dsid]
        arr_r7, cov_r7 = _load_s11_dataset_arm(tuples_root, dsid, "R7_all_stage09", workers=workers)
        arr_u0, cov_u0 = _load_s11_dataset_arm(tuples_root, dsid, "U0_baseline", workers=workers)

        if dsid in ("100116", "100117"):
            cached_muon_r7[dsid] = arr_r7

        base_seed = seed + 10000 + d_idx * 1000
        ds_results[dsid] = {
            "dataset_id": dsid,
            "species": meta["species"],
            "role": meta["role"],
            "coverage": {"R7_all_stage09": cov_r7, "U0_baseline": cov_u0},
            "arms": {
                "R7_all_stage09": {
                    "vs_p_disc_st1": _summarize_s11_arm_bins(arr_r7, "p_disc_st1", n_boot=n_boot, seed=base_seed, workers=workers),
                    "vs_p_prod": _summarize_s11_arm_bins(arr_r7, "p_prod", n_boot=n_boot, seed=base_seed + 100, workers=workers),
                },
                "U0_baseline": {
                    "vs_p_disc_st1": _summarize_s11_arm_bins(arr_u0, "p_disc_st1", n_boot=n_boot, seed=base_seed + 200, workers=workers),
                    "vs_p_prod": _summarize_s11_arm_bins(arr_u0, "p_prod", n_boot=n_boot, seed=base_seed + 300, workers=workers),
                },
            },
            "paired_R7_over_U0": {
                "vs_p_disc_st1": _paired_r7_vs_u0_bins(arr_r7, arr_u0, "p_disc_st1", n_boot=n_boot, seed=base_seed + 400, workers=workers),
                "vs_p_prod": _paired_r7_vs_u0_bins(arr_r7, arr_u0, "p_prod", n_boot=n_boot, seed=base_seed + 500, workers=workers),
            },
        }

    # Upstream-contaminated 100116 (mu+, q_true > 0) + 100117 (mu-, q_true < 0) shrinkage slope
    muon_pair_shrinkage: dict[str, Any] = {}
    if "100116" in cached_muon_r7 and "100117" in cached_muon_r7:
        ap = cached_muon_r7["100116"]
        am = cached_muon_r7["100117"]
        for truth_col in ("p_prod", "p_disc_st1"):
            bins_sh: list[dict[str, Any]] = []
            mp_all = (
                ap["matched"]
                & ap["is_good95"]
                & (ap["q_true"] > 0)
                & np.isfinite(ap["qop_fit"])
                & (ap[truth_col] > 0)
            )
            mm_all = (
                am["matched"]
                & am["is_good95"]
                & (am["q_true"] < 0)
                & np.isfinite(am["qop_fit"])
                & (am[truth_col] > 0)
            )
            for ib in range(len(TRUTH_P_BIN_EDGES_GEV) - 1):
                p_lo = TRUTH_P_BIN_EDGES_GEV[ib]
                p_hi = TRUTH_P_BIN_EDGES_GEV[ib + 1]
                sp = mp_all & (ap[truth_col] >= p_lo) & (ap[truth_col] < p_hi)
                sm = mm_all & (am[truth_col] >= p_lo) & (am[truth_col] < p_hi)
                p_all_bin = np.concatenate([ap[truth_col][sp], am[truth_col][sm]])
                p_med = float(np.median(p_all_bin)) if p_all_bin.size > 0 else float(math.sqrt(p_lo * p_hi))
                sh = compute_shrinkage_slope_and_offset(
                    ap["qop_fit"][sp],
                    am["qop_fit"][sm],
                    p_ref_gev=p_med,
                    n_boot=n_boot,
                    seed=seed + 30000 + ib,
                    qop_true_pos=ap["q_true"][sp] / ap[truth_col][sp],
                    qop_true_neg=am["q_true"][sm] / am[truth_col][sm],
                )
                sh["label"] = f"{p_lo:.0f}-{p_hi:.0f}"
                sh["p_lo_GeV"] = p_lo
                sh["p_hi_GeV"] = p_hi
                sh["p_median_GeV"] = p_med
                res_p = (ap["qop_fit"][sp] - ap["q_true"][sp] / ap[truth_col][sp]) * ap[truth_col][sp]
                res_m = (am["qop_fit"][sm] - am["q_true"][sm] / am[truth_col][sm]) * am[truth_col][sm]
                sh["median_res_qop_mup"] = float(np.median(res_p)) if res_p.size > 0 else None
                sh["median_res_qop_mum"] = float(np.median(res_m)) if res_m.size > 0 else None
                bins_sh.append(sh)
            muon_pair_shrinkage[truth_col] = bins_sh

    return {
        "source": str(tuples_root),
        "stage": "pre_refit_ckf_3st_fwd",
        "calypso_git_sha": "e74961b0caf0b00c5582d6391015e7047419ce14",
        "frame": "physical_faser_F",
        "units": {"p": "GeV", "qop": "GeV^-1"},
        "truth_p_bin_edges_GeV": list(TRUTH_P_BIN_EDGES_GEV),
        "selection": "is_fiducial==1 & |pdg|==signal_pdg & has_fit==1 & purity>=0.70 & is_good95 (best track by n_meas desc, chi2_ndof asc)",
        "seed_bug_guard": "seeds_compact NEVER read; t_p/t_pT disabled verified in stage11_schema_json",
        "datasets": ds_results,
        "muon_100116_100117_R7_shrinkage": muon_pair_shrinkage,
    }


# ---------------------------------------------------------------------------
# Prong A.3: Stage 12 MR Validation Summary Cross-Check Anchor
# ---------------------------------------------------------------------------


def extract_stage12_anchor(s12_summary_path: Path) -> dict[str, Any]:
    """Extract compact frozen cross-check tables from Stage 12 validation_summary.json."""
    if not s12_summary_path.is_file():
        raise FileNotFoundError(f"Stage 12 validation_summary.json not found: {s12_summary_path}")
    raw = json.loads(s12_summary_path.read_text(encoding="utf-8"))
    mc = raw.get("mc", {})

    datasets_out: dict[str, Any] = {}
    for dsid in ("100116", "100117", "110051", "110033"):
        if dsid not in mc:
            continue
        ds = mc[dsid]
        extra_modes: dict[str, Any] = {}
        for mode in (
            "3station_forward",
            "3station_backward",
            "4station_ift_forward",
            "4station_ift_backward",
        ):
            ex = ds.get("extra", {}).get(mode)
            if not ex:
                continue
            by_p = {}
            for lbl in S12_P_BIN_LABELS:
                rec = ex.get("qop_res_by_p", {}).get(lbl, {})
                by_p[lbl] = {
                    "p_center_GeV": S12_P_BIN_CENTERS_GEV[lbl],
                    "iqr68_half": rec.get("iqr68"),
                    "median": rec.get("median"),
                    "n": int(rec.get("n", 0)),
                }
            rates = ds.get("modes", {}).get(mode, {}).get("rates", {})
            extra_modes[mode] = {
                "n_events": int(ex.get("n_events", 0)),
                "n_fid_total": int(ex.get("n_fid_total", 0)),
                "n_primary": int(ex.get("n_primary", 0)),
                "iqr68_half": ex.get("qop_res_iqr68"),
                "median": ex.get("qop_res_median"),
                "single_track_eff": rates.get("single_track_eff"),
                "charge_misid": rates.get("charge_misid"),
                "qop_res_by_p": by_p,
            }

        phys_modes: dict[str, Any] = {}
        for pmode in ("3station_merge", "4station_ift_merge"):
            pm = ds.get("phys", {}).get(pmode, {}).get("muon_merge_truth")
            if not pm:
                continue
            by_p = {}
            for lbl in S12_P_BIN_LABELS:
                rec = pm.get("qop_res_by_p", {}).get(lbl, {})
                by_p[lbl] = {
                    "p_center_GeV": S12_P_BIN_CENTERS_GEV[lbl],
                    "iqr68_half": rec.get("iqr68"),
                    "median": rec.get("median"),
                    "n": int(rec.get("n", 0)),
                }
            phys_modes[pmode] = {
                "n_fid_events": int(pm.get("n_fid_events", 0)),
                "n_reco": int(pm.get("n_reco", 0)),
                "iqr68_half": pm.get("qop_res_iqr68"),
                "median": pm.get("qop_res_median"),
                "eff": pm.get("eff"),
                "charge_misid": pm.get("charge_misid"),
                "qop_res_by_p": by_p,
            }

        ratios_4st_over_3st: dict[str, Any] = {}
        if "3station_forward" in extra_modes and "4station_ift_forward" in extra_modes:
            r3 = extra_modes["3station_forward"]["iqr68_half"]
            r4 = extra_modes["4station_ift_forward"]["iqr68_half"]
            by_p_rat = {}
            for lbl in S12_P_BIN_LABELS:
                a3 = extra_modes["3station_forward"]["qop_res_by_p"][lbl]["iqr68_half"]
                a4 = extra_modes["4station_ift_forward"]["qop_res_by_p"][lbl]["iqr68_half"]
                by_p_rat[lbl] = (a4 / a3) if (a3 and a4 and a3 > 0) else None
            ratios_4st_over_3st["forward"] = {
                "inclusive": (r4 / r3) if (r3 and r4 and r3 > 0) else None,
                "by_p": by_p_rat,
            }
        if "3station_merge" in phys_modes and "4station_ift_merge" in phys_modes:
            r3 = phys_modes["3station_merge"]["iqr68_half"]
            r4 = phys_modes["4station_ift_merge"]["iqr68_half"]
            by_p_rat = {}
            for lbl in S12_P_BIN_LABELS:
                a3 = phys_modes["3station_merge"]["qop_res_by_p"][lbl]["iqr68_half"]
                a4 = phys_modes["4station_ift_merge"]["qop_res_by_p"][lbl]["iqr68_half"]
                by_p_rat[lbl] = (a4 / a3) if (a3 and a4 and a3 > 0) else None
            ratios_4st_over_3st["merge"] = {
                "inclusive": (r4 / r3) if (r3 and r4 and r3 > 0) else None,
                "by_p": by_p_rat,
            }

        datasets_out[dsid] = {
            "n_shards": int(ds.get("n_shards", 0)),
            "ckf_modes": extra_modes,
            "phys_merge_modes": phys_modes,
            "ratios_4st_over_3st": ratios_4st_over_3st,
        }

    return {
        "source": str(s12_summary_path),
        "branch": raw.get("branch"),
        "calypso_git_sha": raw.get("calypso_git_sha"),
        "frame": "physical_faser_F",
        "units": {"p": "GeV", "qop": "GeV^-1"},
        "p_bin_labels": list(S12_P_BIN_LABELS),
        "datasets": datasets_out,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage 13 Prong A Multi-Core Extractor (S11-B4, S11-B1/B2, Stage 12)."
    )
    parser.add_argument("--s11-b4-root", type=Path, default=DEFAULT_S11_B4_ROOT)
    parser.add_argument("--s11-tuples-root", type=Path, default=DEFAULT_S11_TUPLES_ROOT)
    parser.add_argument("--s12-summary", type=Path, default=DEFAULT_S12_SUMMARY)
    parser.add_argument("--results-root", type=Path, default=None, help="Stage 13 results root (sets default output dir)")
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None, help="Explicit output path for prong_a_summary.json")
    parser.add_argument("--workers", "--threads", dest="workers", type=int, default=8)
    parser.add_argument("--n-boot", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=13001)
    parser.add_argument(
        "--datasets",
        type=str,
        default="100116,100117,100044,110033,110051",
        help="Comma-separated Stage 11 shared-tuple DSIDs to extract.",
    )
    parser.add_argument("--skip-npz", action="store_true", help="Do not write prong_a_arrays.npz")
    args = parser.parse_args(argv)

    if args.output is not None:
        summary_path = args.output
        out_dir = summary_path.parent
    else:
        if args.output_dir is not None:
            out_dir = args.output_dir
        elif args.results_root is not None:
            out_dir = args.results_root / "analysis"
        else:
            out_dir = DEFAULT_OUT_DIR
        summary_path = out_dir / "prong_a_summary.json"
    out_dir.mkdir(parents=True, exist_ok=True)
    datasets = tuple(d.strip() for d in args.datasets.split(",") if d.strip())

    print("[INFO] Extracting Prong A.1: S11-B4 (6k mono-E muons, exact p_G4(S1))...")
    s11_b4, b4_arrays = extract_s11_b4(
        args.s11_b4_root, workers=args.workers, n_boot=args.n_boot, seed=args.seed
    )

    print(f"[INFO] Extracting Prong A.2: S11-B1/B2 ({', '.join(datasets)})...")
    s11_b1_b2 = extract_s11_b1_b2(
        args.s11_tuples_root,
        datasets=datasets,
        workers=args.workers,
        n_boot=args.n_boot,
        seed=args.seed,
    )

    print("[INFO] Extracting Prong A.3: Stage 12 validation_summary.json...")
    s12_anchor = extract_stage12_anchor(args.s12_summary)

    payload = {
        "schema_version": 1,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "n_boot": int(args.n_boot),
        "seed": int(args.seed),
        "workers": int(args.workers),
        "s11_b4": s11_b4,
        "s11_b1_b2": s11_b1_b2,
        "stage12": s12_anchor,
    }

    write_strict_json(summary_path, payload)
    print(f"[INFO] Wrote {summary_path}")

    if not args.skip_npz:
        npz_path = out_dir / "prong_a_arrays.npz"
        np.savez_compressed(npz_path, **b4_arrays)
        print(f"[INFO] Wrote {npz_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
