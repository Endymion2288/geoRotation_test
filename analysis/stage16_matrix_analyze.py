#!/usr/bin/env python3
"""Unified Stage 16 Matrix Analyzer (5 Datasets x Dual Resolution + Charge Mis-ID + Theory).

Ingests sharded compact ROOT + `summary.json` outputs in parallel (`ProcessPoolExecutor`
with `spawn` context via `uproot` batch numpy arrays) across all 5 Stage 16 datasets:

  1. `private_muon`:
       Private `3ST` + `4ST` mono-energetic gun muons (`gun_compact.root`, `tracks_s16`).
       Primary direction `fwd` (`bwd` also computed), `stage = 1` (post-KF1) + `stage = 0`
       (pre-CKF cross-check), primary selection `full_station_good95` + `inclusive_good95`.
       Curves: `master_3st`, `s16_unrot_3st`, `s16_rot_3st`, `s16_unrot_4st`, `s16_rot_4st`.
  2. `mc24_muon`:
       Official MC24 FLUKA muons (`100047/100048`), joining frozen Stage 15 `official_master`
       (+ any unchanged build) with Stage 16 KF-fix refresh shards on exact
       `(dataset_id, file_id, source_entry)` asserting identical `event_id` and
       `|Delta p_gen| < 1e-3 MeV`. Primary direction `bwd` (`fwd` also computed),
       primary selection `prl2412_matched` + `good95_matched` across 15 `p_gen` bins.
  3. `private_electron`:
       Private `3ST` mono-energetic gun electrons (`gun_compact.root`, `tracks_s16`) +
       `4ST` Veto-Pb absorption canary (`--gun-e-4st-canary-dir`). `has_4st_empirical=False`.
       Primary direction `fwd`, primary selection `full_station_good95` + `inclusive_good95`.
  4. `official_mc24_electron`:
       Official MC24 FORESEE decay-volume `e+e-` (`110033 + 110038 + 111245`,
       `official_e_compact.root`). Multi-particle truth matching per primary `e+/-`
       (NEVER applies `long_tracks == 1`!). Primary direction `bwd`, primary selection
       `dv_isolated_good95_matched` (`in_dv == 1 & dr_partner_s1_mm > 0.5`) +
       `dr_02mm` & `dv_inclusive` cross-checks across 12 log `p_gen` bins.
  5. `official_mc22_100020_electron`:
       Official MC22 `100020` (`PG_elec_logE`) single-electron MDC control
       (`official_e_compact.root`). Primary direction `bwd`, primary selection
       `good95_matched` + `single_track_good95` & `mdc_4hits_per_st` across 13 log bins.

On EVERY point of EVERY dataset, computes:
  - Exact signed curvature residual:
        r_{q/p} = q_true * p_ref * (q/p)_fit - 1
    (`r < -1` = charge flip, `r > 0` = bremsstrahlung energy loss for BOTH `q = +/-1`).
  - Dual resolution estimators:
      (1) `IQR68 = (Q_84.1345 - Q_15.8655) / 2.0` (NEVER `/ 1.349`!) with exact
          seeded 2,000-rep order-statistic bootstrap 95% CI, plus `median` and `rms`.
      (2) `Direct Gaussian Fit sigma`: HSM init -> 3-iteration truncated binned
          Baker-Cousins Poisson-NLL Gaussian fit on `[mu - 2*sigma, mu + 2*sigma]`
          (100 bins, `|Delta sigma| / sigma < 1e-4`), exact 3x3 Poisson Fisher SE,
          500-rep bootstrap 95% CI, `chi2_ndof`, `core_frac`, plus electron asymmetric
          bremsstrahlung core check on `[mu - 2.5*sigma, mu + 1.5*sigma]`.
  - Exact Charge Mis-ID:
      `P_misID = k / N`, exact unclamped Clopper-Pearson 95% CI, exact one-sided 95% CL UL
      (`k == 0`: `1 - 0.05**(1/N)`), `k_pos/n_pos` & `k_neg/n_neg`, plus paired McNemar
      exact p-values and conservative Bonferroni >=95% CL lower bounds.
  - Embeds `build_theory_payload(...)` from `analysis/stage16_unified_gluckstern.py` into
    every `stage16_dataset_summary.json` and the unified `stage16_matrix_summary.json`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import datetime
import json
import math
import multiprocessing
import os
from pathlib import Path
import socket
import sys
from typing import Any, Mapping, Sequence

import numpy as np
from scipy import optimize as _scipy_opt
from scipy.special import erfc as _scipy_erfc
import uproot

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage15_charge_misid import (  # noqa: E402
    Q_SIGMA_HI,
    Q_SIGMA_LO,
    Z_95,
    atomic_write_strict_json,
    clopper_pearson_interval,
    energy_key,
    exact_fisher_2x2_pvalue,
    exact_mcnemar_pvalue,
    onesided_clopper_pearson_ul,
)


# ---------------------------------------------------------------------------
# Frozen Schema Constants, Curves, Arm IDs, and Binning
# ---------------------------------------------------------------------------

SCHEMA_VERSION = "stage16_matrix_v1"

DATASET_CHOICES: tuple[str, ...] = (
    "private_muon",
    "mc24_muon",
    "private_electron",
    "official_mc24_electron",
    "official_mc22_100020_electron",
    "mc24_muon_eloss",
)

# Exact 5 empirical curves (NO master_4st per Stage 16 Contract #547)
EMPIRICAL_CURVES_5: tuple[str, ...] = (
    "master_3st",
    "s16_unrot_3st",
    "s16_rot_3st",
    "s16_unrot_4st",
    "s16_rot_4st",
)
EMPIRICAL_CURVES_3ST: tuple[str, ...] = (
    "master_3st",
    "s16_unrot_3st",
    "s16_rot_3st",
)

ENERGIES_14PT_GEV: tuple[float, ...] = (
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
    1500.0,
    2000.0,
    3500.0,
    5000.0,
)

# 15 physics-optimized p_gen bins for official MC24 muons [GeV]
MC24_MU_BIN_EDGES_GEV: tuple[float, ...] = (
    10.0,
    25.0,
    50.0,
    100.0,
    200.0,
    350.0,
    500.0,
    750.0,
    1000.0,
    1300.0,
    1650.0,
    2000.0,
    2500.0,
    3000.0,
    3400.0,
    4400.0,
)

# 12 log bins for official MC24 FORESEE decay-volume electrons [GeV]
MC24_E_BIN_EDGES_GEV: tuple[float, ...] = (
    10.0,
    25.0,
    50.0,
    100.0,
    200.0,
    350.0,
    500.0,
    750.0,
    1000.0,
    1500.0,
    2000.0,
    3000.0,
    4500.0,
)

# 13 log bins for official MC22 100020 single-electron MDC control [GeV]
MC22_E_BIN_EDGES_GEV: tuple[float, ...] = (
    10.0,
    25.0,
    50.0,
    100.0,
    200.0,
    350.0,
    500.0,
    750.0,
    1000.0,
    1500.0,
    2000.0,
    3000.0,
    4000.0,
    5100.0,
)

# Frozen private gun arm_id mapping (#547 §1 & §2.A)
GUN_ARM_MAP: dict[tuple[str, str], int] = {
    ("s16_rot_3st", "fwd"): 0,
    ("s16_rot_3st", "bwd"): 1,
    ("s16_unrot_3st", "fwd"): 4,
    ("s16_unrot_3st", "bwd"): 9,
    ("master_3st", "fwd"): 10,
    ("master_3st", "bwd"): 11,
    ("s16_rot_4st", "fwd"): 5,
    ("s16_rot_4st", "bwd"): 6,
    ("s16_unrot_4st", "fwd"): 8,
    ("s16_unrot_4st", "bwd"): 12,
}
GUN_ARM_ID_TO_NAME: dict[int, str] = {
    0: "rot_3st_fwd",
    1: "rot_3st_bwd",
    4: "unrot_3st_fwd",
    5: "rot_4st_fwd",
    6: "rot_4st_bwd",
    8: "unrot_4st_fwd",
    9: "unrot_3st_bwd",
    10: "master_3st_fwd",
    11: "master_3st_bwd",
    12: "unrot_4st_bwd",
}
GUN_ARM_NAME_TO_ID: dict[str, int] = {v: k for k, v in GUN_ARM_ID_TO_NAME.items()}

# Required branches per ROOT schema
GUN_TRACK_BRANCHES: tuple[str, ...] = (
    "shard_hash",
    "subchunk_idx",
    "source_entry",
    "event_nr",
    "scan_mode",
    "beam_p_GeV",
    "pdg",
    "q_true",
    "p_truth_GeV",
    "arm_id",
    "stage",
    "frame_rot",
    "is_backward",
    "has_track",
    "refit_ok",
    "is_good95",
    "n_meas",
    "ndf",
    "chi2_ndof",
    "rmax_hit_mm",
    "in_st0",
    "in_st1",
    "in_st2",
    "in_st3",
    "maj_bc_match",
    "purity",
    "q_reco",
    "qop_fit",
    "res_qop_signed",
)

MC24_EVENT_BRANCHES: tuple[str, ...] = (
    "dataset_id",
    "file_id",
    "source_entry",
    "event_id",
    "primary_pdg",
    "q_true",
    "primary_barcode",
    "truth_is_fiducial",
    "p_gen_GeV",
    "p_st1_GeV",
    "theta_gen_rad",
    "theta_st1_rad",
    "n_clus_0",
)

MC24_TRACK_BRANCHES: tuple[str, ...] = (
    "event_row",
    "source_entry",
    "build_id",
    "col_id",
    "long_tracks",
    "track_idx",
    "q_reco",
    "p0_GeV",
    "px0_GeV",
    "py0_GeV",
    "pz0_GeV",
    "chi2",
    "ndof",
    "n_meas",
    "n_layers",
    "in_st0",
    "in_st1",
    "in_st2",
    "in_st3",
    "r_max_mm",
    "x_vetonu_mm",
    "y_vetonu_mm",
    "is_forward",
    "prop_err",
    "track_truth_bc",
    "track_truth_pdg",
    "truth_hit_ratio",
)

OFFICIAL_E_EVENT_BRANCHES: tuple[str, ...] = (
    "dataset_id",
    "file_id",
    "source_entry",
    "event_id",
    "n_primary_e",
    "pair_in_dv",
    "pair_dr_s1_mm",
)

OFFICIAL_E_TRUTH_BRANCHES: tuple[str, ...] = (
    "event_row",
    "source_entry",
    "truth_idx",
    "pdg",
    "q_true",
    "barcode",
    "is_fiducial",
    "in_dv",
    "p_gen_GeV",
    "p_st1_GeV",
    "dr_partner_s1_mm",
    "dy_partner_s1_mm",
)

OFFICIAL_E_TRACK_BRANCHES: tuple[str, ...] = (
    "event_row",
    "source_entry",
    "build_id",
    "col_id",
    "long_tracks",
    "track_idx",
    "q_reco",
    "p0_GeV",
    "chi2",
    "ndof",
    "n_meas",
    "n_layers",
    "in_st0",
    "in_st1",
    "in_st2",
    "in_st3",
    "r_max_mm",
    "is_forward",
    "prop_err",
    "track_truth_bc",
    "track_truth_pdg",
    "truth_hit_ratio",
    "matched_truth_idx",
)

MC24_MU_CURVE_SPECS: dict[str, dict[str, Any]] = {
    "master_3st": {"build_id": 0, "topology": "3st", "col_by_dir": {"bwd": 0, "fwd": 1, "merge": 4}, "req_st0": False},
    "s16_unrot_3st": {"build_id": 1, "topology": "3st", "col_by_dir": {"bwd": 0, "fwd": 1, "merge": 4}, "req_st0": False},
    "s16_rot_3st": {"build_id": 2, "topology": "3st", "col_by_dir": {"bwd": 0, "fwd": 1, "merge": 4}, "req_st0": False},
    "s16_unrot_4st": {"build_id": 1, "topology": "4st", "col_by_dir": {"bwd": 2, "fwd": 3, "merge": 5}, "req_st0": True},
    "s16_rot_4st": {"build_id": 2, "topology": "4st", "col_by_dir": {"bwd": 2, "fwd": 3, "merge": 5}, "req_st0": True},
}

OFFICIAL_E_CURVE_SPECS: dict[str, dict[str, Any]] = {
    "master_3st": {"build_id": 0, "topology": "3st", "col_by_dir": {"bwd": 0, "fwd": 1}},
    "s16_unrot_3st": {"build_id": 1, "topology": "3st", "col_by_dir": {"bwd": 0, "fwd": 1}},
    "s16_rot_3st": {"build_id": 2, "topology": "3st", "col_by_dir": {"bwd": 0, "fwd": 1}},
}

BUILD_ID_TO_NAME: dict[int, str] = {
    0: "official_master",
    1: "s16_unrot",
    2: "s16_rot",
}
COL_ID_TO_NAME: dict[int, str] = {
    0: "3st_bwd",
    1: "3st_fwd",
    2: "4st_bwd",
    3: "4st_fwd",
    4: "3st_merge",
    5: "4st_merge",
}

# Frozen Stage 11 Task 4 Fermi-plateau + screened-radiative muon energy-loss fit (#705 / #712)
#   dE_med(E) = c0 + c1 * ln(16 * E / (E + E_F)) + c2 * E^2 / (E + E_s)  [E in GeV]
MC24_ELOSS_FIT_PARAMS: dict[str, dict[str, Any]] = {
    "upstream_S1": {
        "c0": 3.2035309,
        "c1": 0.2284445,
        "c2": 0.0133255,
        "E_s": 69.5025376,
        "E_F": 150.0,
        "intervals": "I0..I5",
        "mass_g_cm2": 1965.82,
        "X0": 258.38,
        "topology": "3st",
    },
    "upstream_IFT": {
        "c0": 3.0009144,
        "c1": 0.2086253,
        "c2": 0.0121415,
        "E_s": 69.5314543,
        "E_F": 150.0,
        "intervals": "I0..I3",
        "mass_g_cm2": 1841.21,
        "X0": 240.28,
        "topology": "4st",
    },
}

MC24_ELOSS_TRUTH_P_LABEL = r"$p_{\mathrm{corr}} = p_{\mathrm{gen}} - \Delta E_{\mathrm{med}}(p_{\mathrm{gen}})$ [Stage 11 Task 4 fit]"

DEFAULT_MC24_FROZEN_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material"
    "/mc24_charge_id/prod/shards"
)
DEFAULT_OUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix/analysis"
)

VETO_PB_X0: float = 17.82
MIN_GAUSS_FIT_ENTRIES: int = 30
GAUSS_FIT_BINS: int = 100
GAUSS_FIT_MAX_ITER: int = 3
GAUSS_FIT_TOL: float = 1.0e-4
INV_SQRT_2: float = 1.0 / math.sqrt(2.0)
INV_SQRT_2PI: float = 1.0 / math.sqrt(2.0 * math.pi)


# ---------------------------------------------------------------------------
# Stage 11 Task 4 Muon Energy-Loss Model (`upstream_S1` & `upstream_IFT`)
# ---------------------------------------------------------------------------


def compute_mc24_muon_eloss_gev(
    p_gen_gev: float | np.ndarray,
    surface: str = "upstream_S1",
) -> float | np.ndarray:
    """Evaluate Stage 11 Task 4 median muon energy loss dE_med(E) [GeV].

    Formula (`#705` / `#712`):
      dE_med(E) = c0 + c1 * ln(16 * E / (E + E_F)) + c2 * E^2 / (E + E_s)
    for `surface` in `{"upstream_S1", "upstream_IFT"}`.
    """
    if surface not in MC24_ELOSS_FIT_PARAMS:
        raise ValueError(
            f"Unknown MC24 eloss surface {surface!r}; expected one of {tuple(MC24_ELOSS_FIT_PARAMS)}"
        )
    p = MC24_ELOSS_FIT_PARAMS[surface]
    c0 = float(p["c0"])
    c1 = float(p["c1"])
    c2 = float(p["c2"])
    e_s = float(p["E_s"])
    e_f = float(p["E_F"])

    is_scalar = np.ndim(p_gen_gev) == 0
    arr = np.asarray(p_gen_gev, dtype=np.float64)
    out = np.full(arr.shape, np.nan, dtype=np.float64)
    valid = np.isfinite(arr) & (arr > 0.0)
    if np.any(valid):
        e = arr[valid]
        out[valid] = c0 + c1 * np.log((16.0 * e) / (e + e_f)) + c2 * (e * e) / (e + e_s)
    if is_scalar:
        return float(out.reshape(-1)[0])
    return out


def compute_mc24_muon_p_corr_gev(
    p_gen_gev: float | np.ndarray,
    surface: str = "upstream_S1",
) -> float | np.ndarray:
    """Evaluate post-absorber truth momentum p_corr = p_gen - dE_med(p_gen) [GeV]."""
    eloss = compute_mc24_muon_eloss_gev(p_gen_gev, surface=surface)
    if np.ndim(p_gen_gev) == 0:
        e_val = float(p_gen_gev)
        de_val = float(eloss)
        return float(e_val - de_val) if (math.isfinite(e_val) and math.isfinite(de_val)) else float("nan")
    return np.asarray(p_gen_gev, dtype=np.float64) - np.asarray(eloss, dtype=np.float64)


# ---------------------------------------------------------------------------
# Unified Theory Bridge (`analysis/stage16_unified_gluckstern.py`)
# ---------------------------------------------------------------------------


def _load_gluckstern_module() -> Any:
    """Import `analysis.stage16_unified_gluckstern` lazily so Unit 1 owns theory."""
    from analysis import stage16_unified_gluckstern as ug  # noqa: PLC0415

    return ug


def build_normalized_theory_payload(
    p_min_gev: float = 10.0,
    p_max_gev: float = 5100.0,
    p_grid_14pt: Sequence[float] = ENERGIES_14PT_GEV,
) -> dict[str, Any]:
    """Build canonical `#547` §2.D `theory` payload from `stage16_unified_gluckstern`."""
    ug = _load_gluckstern_module()
    p_grid_40 = np.geomspace(float(p_min_gev), float(p_max_gev), 40).tolist()
    raw = ug.build_theory_payload(p_grid_40pt=p_grid_40, p_grid_14pt=list(p_grid_14pt))

    # Guarantee canonical `#547` §2.D top-level keys regardless of minor alias names
    out = dict(raw)
    if "p_grid_40pt_GeV" not in out:
        out["p_grid_40pt_GeV"] = p_grid_40
    for key_t, alt in (("theory_3st", "3st"), ("theory_4st", "4st")):
        if key_t not in out and alt in out:
            out[key_t] = out[alt]
    return out


def evaluate_theory_at_p(p_gev: float) -> dict[str, float]:
    """Evaluate exact Unified Gluckstern delta_rel and Gaussian mis-ID at scalar `p_gev`."""
    ug = _load_gluckstern_module()
    res = ug.evaluate_unified_gluckstern(float(p_gev))

    def _to_scalar(v: Any) -> float:
        arr = np.asarray(v, dtype=np.float64)
        return float(arr.reshape(-1)[0])

    return {
        "delta_3st": _to_scalar(res["delta_3st"]),
        "delta_4st": _to_scalar(res["delta_4st"]),
        "misid_3st": _to_scalar(res["misid_3st"]),
        "misid_4st": _to_scalar(res["misid_4st"]),
    }


# ---------------------------------------------------------------------------
# Exact Signed Residual & Dual Resolution Estimators (IQR68 + Truncated Poisson Gauss)
# ---------------------------------------------------------------------------


def compute_signed_qop_residual_from_qop(
    q_true: np.ndarray,
    p_ref_gev: np.ndarray,
    qop_fit: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Exact signed residual r_{q/p} = q_true * p_ref * (q/p)_fit - 1 and finite mask.

    `r < -1` corresponds to charge mis-ID; `r > 0` corresponds to bremsstrahlung energy
    loss for BOTH `q_true = +1` and `q_true = -1`.
    """
    qt = np.asarray(q_true, dtype=np.float64)
    pr = np.asarray(p_ref_gev, dtype=np.float64)
    qf = np.asarray(qop_fit, dtype=np.float64)
    valid = (
        np.isin(np.rint(qt), (-1.0, 1.0))
        & np.isfinite(pr)
        & (pr > 0.0)
        & np.isfinite(qf)
        & (qf != 0.0)
    )
    res = np.full(qt.shape, np.nan, dtype=np.float64)
    if np.any(valid):
        res[valid] = qt[valid] * pr[valid] * qf[valid] - 1.0
    valid = valid & np.isfinite(res)
    return res, valid


def compute_signed_qop_residual_from_qp(
    q_true: np.ndarray,
    p_ref_gev: np.ndarray,
    q_reco: np.ndarray,
    p0_gev: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Exact signed residual r_{q/p} = q_true * p_ref * (q_reco / p0) - 1 and finite mask."""
    qt = np.asarray(q_true, dtype=np.float64)
    pr = np.asarray(p_ref_gev, dtype=np.float64)
    qr = np.asarray(q_reco, dtype=np.float64)
    p0 = np.asarray(p0_gev, dtype=np.float64)
    valid = (
        np.isin(np.rint(qt), (-1.0, 1.0))
        & np.isin(np.rint(qr), (-1.0, 1.0))
        & np.isfinite(pr)
        & (pr > 0.0)
        & np.isfinite(p0)
        & (p0 > 0.0)
    )
    res = np.full(qt.shape, np.nan, dtype=np.float64)
    if np.any(valid):
        res[valid] = qt[valid] * pr[valid] * (qr[valid] / p0[valid]) - 1.0
    valid = valid & np.isfinite(res)
    return res, valid


def compute_iqr68_stats(
    residuals: np.ndarray,
    *,
    n_boot: int = 2000,
    rng: np.random.Generator | None = None,
) -> dict[str, Any]:
    """Exact IQR68 = (Q_84.1345 - Q_15.8655) / 2.0 with seeded exact order-stat bootstrap CI.

    Uses the exact Dirichlet / Gamma order-statistic representation of the nonparametric
    bootstrap on sorted residuals (`O(N log N + B)` time, mathematically identical in
    distribution to drawing `B` size-`N` resamples with replacement and calling `np.quantile`).
    NEVER divides by 1.349.
    """
    r = np.asarray(residuals, dtype=np.float64)
    r = r[np.isfinite(r)]
    n = int(r.size)
    if n == 0:
        return {
            "val": None,
            "ci_lo": None,
            "ci_hi": None,
            "median": None,
            "rms": None,
            "n_boot": 0,
            "definition": "(Q84.1345 - Q15.8655) / 2.0",
        }
    if n == 1:
        return {
            "val": None,
            "ci_lo": None,
            "ci_hi": None,
            "median": float(r[0]),
            "rms": None,
            "n_boot": 0,
            "definition": "(Q84.1345 - Q15.8655) / 2.0",
        }

    rs = np.sort(r)
    q_lo_idx = Q_SIGMA_LO * float(n - 1)
    q_hi_idx = Q_SIGMA_HI * float(n - 1)
    i0 = int(math.floor(q_lo_idx))
    i1 = int(math.ceil(q_lo_idx))
    f_lo = q_lo_idx - float(i0)
    i2 = int(math.floor(q_hi_idx))
    i3 = int(math.ceil(q_hi_idx))
    f_hi = q_hi_idx - float(i2)

    q_lo = float(rs[i0] * (1.0 - f_lo) + rs[i1] * f_lo)
    q_hi = float(rs[i2] * (1.0 - f_hi) + rs[i3] * f_hi)
    val = 0.5 * (q_hi - q_lo)
    median = float(np.median(rs))
    rms = float(np.std(rs, ddof=1))

    ci_lo: float | None = None
    ci_hi: float | None = None
    n_b = int(max(0, n_boot))
    if n_b > 0 and n >= 4:
        if rng is None:
            rng = np.random.default_rng(20260416)
        a0 = i0 + 1
        a1 = i1 - i0
        a2 = i2 - i1
        a3 = i3 - i2
        a4 = n - i3

        g0 = rng.gamma(float(a0), 1.0, size=n_b)
        g1 = rng.gamma(float(a1), 1.0, size=n_b) if a1 > 0 else np.zeros(n_b, dtype=np.float64)
        g2 = rng.gamma(float(a2), 1.0, size=n_b) if a2 > 0 else np.zeros(n_b, dtype=np.float64)
        g3 = rng.gamma(float(a3), 1.0, size=n_b) if a3 > 0 else np.zeros(n_b, dtype=np.float64)
        g4 = rng.gamma(float(a4), 1.0, size=n_b)

        s1 = g0 + g1
        s2 = s1 + g2
        s3 = s2 + g3
        tot = s3 + g4

        k0 = np.minimum(n - 1, np.floor((g0 / tot) * float(n)).astype(np.int64))
        k1 = np.minimum(n - 1, np.floor((s1 / tot) * float(n)).astype(np.int64))
        k2 = np.minimum(n - 1, np.floor((s2 / tot) * float(n)).astype(np.int64))
        k3 = np.minimum(n - 1, np.floor((s3 / tot) * float(n)).astype(np.int64))

        q_lo_b = rs[k0] * (1.0 - f_lo) + rs[k1] * f_lo
        q_hi_b = rs[k2] * (1.0 - f_hi) + rs[k3] * f_hi
        iqr_b = 0.5 * (q_hi_b - q_lo_b)
        b_lo, b_hi = np.quantile(iqr_b, [0.025, 0.975])
        ci_lo = float(b_lo)
        ci_hi = float(b_hi)

    return {
        "val": float(val) if (math.isfinite(val) and val > 0.0) else None,
        "ci_lo": ci_lo if (ci_lo is not None and math.isfinite(ci_lo)) else None,
        "ci_hi": ci_hi if (ci_hi is not None and math.isfinite(ci_hi)) else None,
        "median": median if math.isfinite(median) else None,
        "rms": rms if math.isfinite(rms) else None,
        "n_boot": n_b if ci_lo is not None else 0,
        "definition": "(Q84.1345 - Q15.8655) / 2.0",
    }


def half_sample_mode(sorted_vals: np.ndarray) -> float:
    """Robertson-Cryer recursive Half-Sample Mode (HSM) with fine-histogram peak fallback."""
    x = np.asarray(sorted_vals, dtype=np.float64)
    n_tot = int(x.size)
    if n_tot == 0:
        return float("nan")
    if n_tot == 1:
        return float(x[0])

    lo = 0
    hi = n_tot
    while hi - lo > 3:
        n = hi - lo
        h = (n + 1) // 2
        widths = x[lo + h - 1 : hi] - x[lo : hi - h + 1]
        best = int(np.argmin(widths))
        lo = lo + best
        hi = lo + h

    sub = x[lo:hi]
    if sub.size == 1:
        est = float(sub[0])
    elif sub.size == 2:
        est = float(0.5 * (sub[0] + sub[1]))
    else:
        d0 = float(sub[1] - sub[0])
        d1 = float(sub[2] - sub[1])
        if d0 < d1:
            est = float(0.5 * (sub[0] + sub[1]))
        elif d1 < d0:
            est = float(0.5 * (sub[1] + sub[2]))
        else:
            est = float(sub[1])

    # Sanity check against central [Q05, Q95] core; fallback to fine histogram peak if needed
    q05, q95 = np.quantile(x, [0.05, 0.95])
    if math.isfinite(est) and (q05 <= est <= q95):
        return est

    if q95 > q05:
        n_hb = min(200, max(20, int(math.sqrt(n_tot))))
        cnt, ed = np.histogram(x, bins=n_hb, range=(float(q05), float(q95)))
        peak = int(np.argmax(cnt))
        return float(0.5 * (ed[peak] + ed[peak + 1]))
    return float(np.median(x))


def _gaussian_bin_probs_and_derivs(
    edges: np.ndarray,
    mu: float,
    sigma: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Exact bin-integrated Gaussian probabilities p_i and edge normal densities."""
    u = (edges - mu) / sigma
    cdf = 0.5 * _scipy_erfc(-u * INV_SQRT_2)
    p = np.maximum(np.diff(cdf), 1.0e-300)
    phi = INV_SQRT_2PI * np.exp(-0.5 * u * u)
    return p, u, phi, cdf


def _fit_binned_poisson_gaussian_once(
    counts: np.ndarray,
    edges: np.ndarray,
    mu_init: float,
    sigma_init: float,
) -> dict[str, Any] | None:
    """Single-window Baker-Cousins Poisson-NLL Gaussian fit with exact 3x3 Fisher SE."""
    c = np.asarray(counts, dtype=np.float64)
    n_tot = float(np.sum(c))
    n_bins = int(c.size)
    if n_tot < 15.0 or n_bins < 5:
        return None

    span = float(edges[-1] - edges[0])
    if not math.isfinite(span) or span <= 0.0:
        return None
    dx = span / float(n_bins)

    sig_lo = max(dx * 0.25, 1.0e-12)
    sig_hi = max(span * 5.0, sig_lo * 10.0)
    mu_lo = float(edges[0]) - 0.5 * span
    mu_hi = float(edges[-1]) + 0.5 * span

    mu0 = float(min(max(mu_init, mu_lo + 1.0e-12), mu_hi - 1.0e-12))
    sig0 = float(min(max(sigma_init, sig_lo * 1.01), sig_hi * 0.99))
    nz = c > 0.0
    c_nz = c[nz]

    def _nll_and_grad(params: np.ndarray) -> tuple[float, np.ndarray]:
        mu_v = float(params[0])
        sig_v = math.exp(float(params[1]))
        p, u, phi, _ = _gaussian_bin_probs_and_derivs(edges, mu_v, sig_v)
        p_sum = float(np.sum(p))
        if not math.isfinite(p_sum) or p_sum <= 1.0e-300:
            return 1.0e30, np.array([0.0, 0.0], dtype=np.float64)
        amp = n_tot / p_sum
        lam = np.maximum(amp * p, 1.0e-300)
        # Baker-Cousins half-deviance (0.5 * D)
        nll = float(np.sum(lam - c) + np.sum(c_nz * np.log(c_nz / lam[nz])))
        # Exact analytical gradient by envelope theorem (dL/dA = 0 at profiled A)
        scale = amp / sig_v
        dlam_dmu = -scale * (phi[1:] - phi[:-1])
        dlam_dsig = -scale * (u[1:] * phi[1:] - u[:-1] * phi[:-1])
        w = 1.0 - c / lam
        g_mu = float(np.sum(w * dlam_dmu))
        g_lsig = float(sig_v * np.sum(w * dlam_dsig))
        if not (math.isfinite(nll) and math.isfinite(g_mu) and math.isfinite(g_lsig)):
            return 1.0e30, np.array([0.0, 0.0], dtype=np.float64)
        return nll, np.array([g_mu, g_lsig], dtype=np.float64)

    bounds = [(mu_lo, mu_hi), (math.log(sig_lo), math.log(sig_hi))]
    x0 = np.array([mu0, math.log(sig0)], dtype=np.float64)

    res = _scipy_opt.minimize(
        _nll_and_grad,
        x0,
        method="L-BFGS-B",
        jac=True,
        bounds=bounds,
        options={"ftol": 1.0e-10, "gtol": 1.0e-6, "maxiter": 200},
    )
    if (not res.success) or (not np.all(np.isfinite(res.x))):
        res_p = _scipy_opt.minimize(
            lambda z: _nll_and_grad(z)[0],
            x0,
            method="Powell",
            bounds=bounds,
            options={"ftol": 1.0e-10, "xtol": 1.0e-8, "maxiter": 500},
        )
        cur_f = float(res.fun) if math.isfinite(float(res.fun)) else 1.0e30
        if np.all(np.isfinite(res_p.x)) and float(res_p.fun) <= cur_f + 1.0e-9:
            res = res_p

    if not np.all(np.isfinite(res.x)):
        return None

    mu_hat = float(res.x[0])
    sig_hat = math.exp(float(res.x[1]))
    if not (math.isfinite(mu_hat) and math.isfinite(sig_hat) and sig_hat > 0.0):
        return None

    _, final_grad = _nll_and_grad(np.array([mu_hat, math.log(sig_hat)], dtype=np.float64))
    grad_ok = bool(np.all(np.isfinite(final_grad)) and float(np.max(np.abs(final_grad))) < 1.0e-2 * max(1.0, math.sqrt(n_tot)))

    p, u, phi, _ = _gaussian_bin_probs_and_derivs(edges, mu_hat, sig_hat)
    p_sum = float(np.sum(p))
    if not math.isfinite(p_sum) or p_sum <= 1.0e-300:
        return None
    amp_hat = n_tot / p_sum
    lam = np.maximum(amp_hat * p, 1.0e-300)
    chi2_poisson = float(2.0 * (np.sum(lam - c) + np.sum(c_nz * np.log(c_nz / lam[nz]))))
    ndof = max(1, n_bins - 3)
    chi2_ndof = chi2_poisson / float(ndof)

    # Exact 3x3 Poisson Fisher information matrix for (A, mu, sigma)
    scale = amp_hat / sig_hat
    dlam_dA = p
    dlam_dmu = -scale * (phi[1:] - phi[:-1])
    dlam_dsig = -scale * (u[1:] * phi[1:] - u[:-1] * phi[:-1])
    jac_3 = np.vstack([dlam_dA, dlam_dmu, dlam_dsig])
    fisher = (jac_3 / lam) @ jac_3.T

    sigma_se: float | None = None
    mu_se: float | None = None
    try:
        cov = np.linalg.inv(fisher)
        if math.isfinite(float(cov[2, 2])) and float(cov[2, 2]) > 0.0:
            sigma_se = math.sqrt(float(cov[2, 2]))
        if math.isfinite(float(cov[1, 1])) and float(cov[1, 1]) > 0.0:
            mu_se = math.sqrt(float(cov[1, 1]))
    except np.linalg.LinAlgError:
        try:
            cov = np.linalg.pinv(fisher)
            if math.isfinite(float(cov[2, 2])) and float(cov[2, 2]) > 0.0:
                sigma_se = math.sqrt(float(cov[2, 2]))
            if math.isfinite(float(cov[1, 1])) and float(cov[1, 1]) > 0.0:
                mu_se = math.sqrt(float(cov[1, 1]))
        except Exception:
            pass

    return {
        "amp": amp_hat,
        "mu": mu_hat,
        "mu_se": mu_se,
        "sigma": sig_hat,
        "sigma_se": sigma_se,
        "chi2_poisson": chi2_poisson,
        "ndof": ndof,
        "chi2_ndof": chi2_ndof,
        "converged": bool((res.success or grad_ok) and sigma_se is not None and math.isfinite(sigma_se)),
        "counts": c,
        "edges": edges,
    }


def _bootstrap_poisson_gaussian_sigma(
    counts: np.ndarray,
    edges: np.ndarray,
    n_total_sample: int,
    amp_hat: float,
    mu_hat: float,
    sigma_hat: float,
    *,
    n_boot: int,
    rng: np.random.Generator,
) -> tuple[float | None, float | None]:
    """Fast vectorized 3x3 Fisher-scoring bootstrap for truncated Poisson Gaussian sigma."""
    n_b = int(n_boot)
    n_win = int(round(float(np.sum(counts))))
    if n_b <= 0 or n_win < 20 or n_total_sample < 30:
        return None, None

    p_win = min(1.0, max(1.0e-6, float(n_win) / float(n_total_sample)))
    probs = np.asarray(counts, dtype=np.float64) / float(n_win)
    probs = probs / float(np.sum(probs))

    n_win_b = rng.binomial(n_total_sample, p_win, size=n_b)
    n_win_b = np.maximum(n_win_b, 15)
    c_b = rng.multinomial(n_win_b, probs).astype(np.float64)  # (B, n_bins)

    amp = np.full(n_b, float(amp_hat), dtype=np.float64)
    mu = np.full(n_b, float(mu_hat), dtype=np.float64)
    sig = np.full(n_b, float(sigma_hat), dtype=np.float64)
    ed = edges[None, :]  # (1, n_bins + 1)
    span = float(edges[-1] - edges[0])
    sig_min = max(span / float(counts.size) * 0.25, 1.0e-12)
    sig_max = span * 5.0

    active = np.ones(n_b, dtype=np.bool_)
    for _ in range(10):
        idx = np.flatnonzero(active)
        if idx.size == 0:
            break
        m_i = mu[idx, None]
        s_i = sig[idx, None]
        a_i = amp[idx, None]
        u = (ed - m_i) / s_i
        cdf = 0.5 * _scipy_erfc(-u * INV_SQRT_2)
        p = np.maximum(np.diff(cdf, axis=1), 1.0e-300)
        lam = np.maximum(a_i * p, 1.0e-300)
        phi = INV_SQRT_2PI * np.exp(-0.5 * u * u)

        scale = a_i / s_i
        j0 = p
        j1 = -scale * (phi[:, 1:] - phi[:, :-1])
        j2 = -scale * (u[:, 1:] * phi[:, 1:] - u[:, :-1] * phi[:, :-1])

        w = (c_b[idx] / lam) - 1.0
        g0 = np.sum(w * j0, axis=1)
        g1 = np.sum(w * j1, axis=1)
        g2 = np.sum(w * j2, axis=1)

        inv_lam = 1.0 / lam
        f00 = np.sum(inv_lam * j0 * j0, axis=1)
        f01 = np.sum(inv_lam * j0 * j1, axis=1)
        f02 = np.sum(inv_lam * j0 * j2, axis=1)
        f11 = np.sum(inv_lam * j1 * j1, axis=1)
        f12 = np.sum(inv_lam * j1 * j2, axis=1)
        f22 = np.sum(inv_lam * j2 * j2, axis=1)

        F = np.empty((idx.size, 3, 3), dtype=np.float64)
        F[:, 0, 0] = f00
        F[:, 0, 1] = f01
        F[:, 0, 2] = f02
        F[:, 1, 0] = f01
        F[:, 1, 1] = f11
        F[:, 1, 2] = f12
        F[:, 2, 0] = f02
        F[:, 2, 1] = f12
        F[:, 2, 2] = f22
        g = np.stack([g0, g1, g2], axis=1)

        # Solve batched 3x3 systems safely with tiny diagonal regularization if needed
        reg = 1.0e-12 * np.maximum(1.0, np.abs(F[:, 0, 0]) + np.abs(F[:, 1, 1]) + np.abs(F[:, 2, 2]))
        F[:, 0, 0] += reg
        F[:, 1, 1] += reg
        F[:, 2, 2] += reg
        try:
            delta = np.linalg.solve(F, g)
        except np.linalg.LinAlgError:
            break

        # Damped step to guarantee stability on small-N bins
        d_amp = np.clip(delta[:, 0], -0.5 * amp[idx], 0.5 * amp[idx])
        d_mu = np.clip(delta[:, 1], -0.4 * sig[idx], 0.4 * sig[idx])
        d_sig = np.clip(delta[:, 2], -0.35 * sig[idx], 0.35 * sig[idx])

        amp[idx] = np.maximum(1.0, amp[idx] + d_amp)
        mu[idx] = mu[idx] + d_mu
        sig[idx] = np.clip(sig[idx] + d_sig, sig_min, sig_max)

        rel_step = np.abs(d_sig) / np.maximum(sig[idx], 1.0e-15)
        done = rel_step < 1.0e-5
        active[idx[done]] = False

    good = np.isfinite(sig) & (sig > sig_min * 1.01) & (sig < sig_max * 0.99)
    if int(np.sum(good)) < max(20, int(0.75 * n_b)):
        return None, None
    lo, hi = np.quantile(sig[good], [0.025, 0.975])
    return float(lo), float(hi)


def fit_truncated_poisson_gaussian(
    residuals: np.ndarray,
    *,
    include_brem_asym: bool = False,
    n_boot: int = 500,
    rng: np.random.Generator | None = None,
) -> dict[str, Any]:
    """3-iteration truncated binned Baker-Cousins Poisson-NLL Gaussian fit (`#547` §3.3)."""
    r = np.asarray(residuals, dtype=np.float64)
    r = r[np.isfinite(r)]
    n = int(r.size)

    empty_res: dict[str, Any] = {
        "sigma": None,
        "sigma_se": None,
        "sigma_ci_lo": None,
        "sigma_ci_hi": None,
        "mu": None,
        "chi2_ndof": None,
        "core_frac": None,
        "converged": False,
        "brem_asym_sigma": None,
    }
    if n < MIN_GAUSS_FIT_ENTRIES:
        return empty_res

    rs = np.sort(r)
    mu_0 = half_sample_mode(rs)
    q_lo, q_hi = np.quantile(rs, [Q_SIGMA_LO, Q_SIGMA_HI])
    sig_0 = 0.5 * float(q_hi - q_lo)
    if not (math.isfinite(sig_0) and sig_0 > 0.0):
        sig_0 = float(np.std(rs, ddof=1))
    if not (math.isfinite(sig_0) and sig_0 > 0.0 and math.isfinite(mu_0)):
        return empty_res

    def _run_iterative(n_lo_sig: float, n_hi_sig: float) -> dict[str, Any] | None:
        mu_k = float(mu_0)
        sig_k = float(sig_0)
        best_fit: dict[str, Any] | None = None
        for _ in range(GAUSS_FIT_MAX_ITER):
            w_lo = mu_k - n_lo_sig * sig_k
            w_hi = mu_k + n_hi_sig * sig_k
            if not (math.isfinite(w_lo) and math.isfinite(w_hi) and w_hi > w_lo):
                break
            counts, edges = np.histogram(rs, bins=GAUSS_FIT_BINS, range=(w_lo, w_hi))
            if int(np.sum(counts)) < 15:
                break
            fit_k = _fit_binned_poisson_gaussian_once(counts, edges, mu_k, sig_k)
            if fit_k is None:
                break
            best_fit = fit_k
            rel_d = abs(fit_k["sigma"] - sig_k) / max(sig_k, 1.0e-15)
            mu_k = float(fit_k["mu"])
            sig_k = float(fit_k["sigma"])
            if rel_d < GAUSS_FIT_TOL:
                break
        return best_fit

    sym = _run_iterative(2.0, 2.0)
    if sym is None:
        return empty_res

    sig_hat = float(sym["sigma"])
    mu_hat = float(sym["mu"])
    sig_se = sym["sigma_se"]
    w_lo_f = mu_hat - 2.0 * sig_hat
    w_hi_f = mu_hat + 2.0 * sig_hat
    core_frac = float(np.sum((rs >= w_lo_f) & (rs <= w_hi_f))) / float(n)

    if rng is None:
        rng = np.random.default_rng(20260416)

    ci_lo, ci_hi = _bootstrap_poisson_gaussian_sigma(
        sym["counts"],
        sym["edges"],
        n,
        sym["amp"],
        mu_hat,
        sig_hat,
        n_boot=n_boot,
        rng=rng,
    )
    if (ci_lo is None or ci_hi is None) and sig_se is not None and math.isfinite(sig_se):
        ci_lo = max(0.0, sig_hat - Z_95 * sig_se)
        ci_hi = sig_hat + Z_95 * sig_se

    brem_asym_sigma: float | None = None
    if include_brem_asym:
        asym = _run_iterative(2.5, 1.5)
        if asym is not None and math.isfinite(float(asym["sigma"])):
            brem_asym_sigma = float(asym["sigma"])

    return {
        "sigma": sig_hat,
        "sigma_se": sig_se,
        "sigma_ci_lo": ci_lo,
        "sigma_ci_hi": ci_hi,
        "mu": mu_hat,
        "chi2_ndof": float(sym["chi2_ndof"]),
        "core_frac": core_frac,
        "converged": bool(sym["converged"]),
        "brem_asym_sigma": brem_asym_sigma,
    }


def compute_charge_misid_stats(
    q_true: np.ndarray,
    q_reco: np.ndarray,
) -> dict[str, Any]:
    """Exact Charge Mis-ID rate, unclamped CP95 CI, exact UL95, and q=+1/-1 split."""
    qt = np.asarray(q_true, dtype=np.int8)
    qr = np.asarray(q_reco, dtype=np.int8)
    valid = np.isin(qt, (-1, 1)) & np.isin(qr, (-1, 1))
    n = int(np.sum(valid))
    k = int(np.sum(valid & (qr != qt)))

    m_pos = valid & (qt == 1)
    m_neg = valid & (qt == -1)
    n_pos = int(np.sum(m_pos))
    k_pos = int(np.sum(m_pos & (qr != qt)))
    n_neg = int(np.sum(m_neg))
    k_neg = int(np.sum(m_neg & (qr != qt)))

    rate = (float(k) / float(n)) if n > 0 else None
    cp_lo, cp_hi = clopper_pearson_interval(k, n, alpha=0.05)
    ul95 = onesided_clopper_pearson_ul(k, n, cl=0.95)
    fisher_p = exact_fisher_2x2_pvalue(k_pos, n_pos, k_neg, n_neg)

    return {
        "k": k,
        "n": n,
        "rate": rate,
        "cp95_lo": cp_lo,
        "cp95_hi": cp_hi,
        "ul95": ul95,
        "k_pos": k_pos,
        "n_pos": n_pos,
        "k_neg": k_neg,
        "n_neg": n_neg,
        "fisher_pos_vs_neg_p": fisher_p,
    }


def evaluate_point_metrics(
    *,
    bin_key: str,
    p_lo_gev: float,
    p_hi_gev: float,
    p_center_default: float,
    n_selected: int,
    q_true: np.ndarray,
    q_reco: np.ndarray,
    p_ref_gev: np.ndarray,
    residuals: np.ndarray,
    finite_qop_mask: np.ndarray,
    species: str,
    n_boot_iqr: int,
    n_boot_gauss: int,
    rng: np.random.Generator,
) -> dict[str, Any]:
    """Assemble one canonical `#547` §2.D point record (IQR68 + Gauss Fit + Charge Mis-ID)."""
    n_fin = int(np.sum(finite_qop_mask))
    n_inv = int(n_selected - n_fin)

    r_fin = residuals[finite_qop_mask]
    p_fin = p_ref_gev[finite_qop_mask]
    p_fin_pos = p_fin[np.isfinite(p_fin) & (p_fin > 0.0)]
    p_center = float(np.mean(p_fin_pos)) if p_fin_pos.size > 0 else float(p_center_default)

    iqr68 = compute_iqr68_stats(r_fin, n_boot=n_boot_iqr, rng=rng)
    gauss = fit_truncated_poisson_gaussian(
        r_fin,
        include_brem_asym=(species == "electron"),
        n_boot=n_boot_gauss,
        rng=rng,
    )
    misid = compute_charge_misid_stats(q_true, q_reco)

    return {
        "bin_key": bin_key,
        "p_lo_GeV": float(p_lo_gev),
        "p_hi_GeV": float(p_hi_gev),
        "p_center_GeV": float(p_center),
        "n_selected": int(n_selected),
        "n_finite_qop": n_fin,
        "n_invalid_qop": n_inv,
        "iqr68": iqr68,
        "gauss_fit": gauss,
        "charge_misid": misid,
    }


def compute_paired_misid_ratio(
    q_true: np.ndarray,
    pass_num: np.ndarray,
    q_num: np.ndarray,
    pass_den: np.ndarray,
    q_den: np.ndarray,
    bin_mask: np.ndarray,
    *,
    bin_key: str,
    p_lo_gev: float,
    p_hi_gev: float,
    p_center_gev: float,
) -> dict[str, Any]:
    """Exact same-event paired 2x2 table, McNemar p-value, Katz CI, and Bonferroni >=95% CL LB."""
    valid_q = np.isin(q_true, (-1, 1)) & np.isin(q_num, (-1, 1)) & np.isin(q_den, (-1, 1))
    both = bin_mask & pass_num & pass_den & valid_q
    n_both = int(np.sum(both))

    f_num = (q_num[both] != q_true[both]) if n_both > 0 else np.empty(0, dtype=np.bool_)
    f_den = (q_den[both] != q_true[both]) if n_both > 0 else np.empty(0, dtype=np.bool_)

    n_both_ok = int(np.sum((~f_num) & (~f_den)))
    n_num_only = int(np.sum(f_num & (~f_den)))
    n_den_only = int(np.sum((~f_num) & f_den))
    n_both_flip = int(np.sum(f_num & f_den))
    n_disc = n_num_only + n_den_only

    k_num = n_num_only + n_both_flip
    k_den = n_den_only + n_both_flip

    ci_num = list(clopper_pearson_interval(k_num, n_both))
    ci_den = list(clopper_pearson_interval(k_den, n_both))
    mcnemar_p = exact_mcnemar_pvalue(n_num_only, n_den_only) if n_both > 0 else None

    ratio: float | None = None
    ci_lo: float | None = None
    ci_hi: float | None = None
    lb95: float | None = None
    ub95: float | None = None

    if n_both > 0 and k_num > 0 and k_den > 0:
        ratio = float(k_num) / float(k_den)
        if n_disc > 0:
            se_log = math.sqrt(float(n_disc) / float(k_num * k_den))
            ci_lo = float(ratio * math.exp(-Z_95 * se_log))
            ci_hi = float(ratio * math.exp(+Z_95 * se_log))
        else:
            ci_lo = ratio
            ci_hi = ratio
    elif n_both > 0 and k_num > 0 and k_den == 0:
        if ci_num[0] is not None and ci_den[1] is not None and ci_den[1] > 0.0:
            lb95 = float(ci_num[0]) / float(ci_den[1])
    elif n_both > 0 and k_num == 0 and k_den > 0:
        ratio = 0.0
        if ci_num[1] is not None and ci_den[0] is not None and ci_den[0] > 0.0:
            ub95 = float(ci_num[1]) / float(ci_den[0])

    return {
        "bin_key": bin_key,
        "p_lo_GeV": float(p_lo_gev),
        "p_hi_GeV": float(p_hi_gev),
        "p_center_GeV": float(p_center_gev),
        "paired": True,
        "n_both_pass": n_both,
        "n_both_ok": n_both_ok,
        "n_num_only_flip": n_num_only,
        "n_den_only_flip": n_den_only,
        "n_both_flip": n_both_flip,
        "k_num": k_num,
        "k_den": k_den,
        "ci95_cp_num": ci_num,
        "ci95_cp_den": ci_den,
        "ratio": ratio,
        "ratio_ci95": [ci_lo, ci_hi],
        "ratio_lb95_bonferroni": lb95,
        "ratio_ub95_bonferroni": ub95,
        "mcnemar_exact_p": mcnemar_p,
    }


# ---------------------------------------------------------------------------
# Generic Helpers: Shard Discovery, Telemetry, Best-Track Vectorized Selector
# ---------------------------------------------------------------------------


def _bin_key(lo: float, hi: float) -> str:
    lo_s = str(int(round(lo))) if abs(lo - round(lo)) < 1.0e-6 else f"{lo:g}"
    hi_s = str(int(round(hi))) if abs(hi - round(hi)) < 1.0e-6 else f"{hi:g}"
    return f"{lo_s}_{hi_s}"


def discover_shards(shards_dir: Path, root_filename: str) -> list[Path]:
    """Discover shard directories containing `<root_filename>` + `summary.json`."""
    if not shards_dir.is_dir():
        raise FileNotFoundError(f"Shards directory does not exist: {shards_dir}")
    if (shards_dir / root_filename).is_file() and (shards_dir / "summary.json").is_file():
        return [shards_dir]
    found: list[Path] = []
    for p in sorted(shards_dir.iterdir()):
        if p.is_dir() and (p / root_filename).is_file() and (p / "summary.json").is_file():
            found.append(p)
    if not found:
        for rf in sorted(shards_dir.glob(f"**/{root_filename}")):
            p = rf.parent
            if (p / "summary.json").is_file():
                found.append(p)
    return found


def _extract_telemetry(summary: Mapping[str, Any], shard_name: str) -> dict[str, Any]:
    out: dict[str, Any] = {"shard": shard_name}
    sources: list[Mapping[str, Any]] = [summary]
    for sub in ("telemetry", "resources", "runtime", "performance", "htcondor"):
        node = summary.get(sub)
        if isinstance(node, Mapping):
            sources.append(node)
    for field in ("cpu_efficiency_pct", "wall_s", "max_rss_mb", "cpu_user_s", "cpu_sys_s", "cpu_total_s"):
        val = None
        for src in sources:
            if field in src and src[field] is not None:
                try:
                    fv = float(src[field])
                    if math.isfinite(fv):
                        val = fv
                        break
                except (TypeError, ValueError):
                    pass
        out[field] = val
    return out


def _select_best_track_per_entity(
    n_entities: int,
    entity_row: np.ndarray,
    n_meas: np.ndarray,
    chi2_ndof: np.ndarray,
    track_idx: np.ndarray,
    eligible_mask: np.ndarray,
) -> np.ndarray:
    """Return int32 array of length `n_entities` giving best track index (-1 if none).

    Deterministic tie-break: `(n_meas desc, chi2/ndof asc, track_idx asc)`.
    """
    out = np.full(n_entities, -1, dtype=np.int32)
    idx = np.flatnonzero(eligible_mask)
    if idx.size == 0:
        return out
    ent = entity_row[idx].astype(np.int32, copy=False)
    valid_ent = (ent >= 0) & (ent < n_entities)
    idx = idx[valid_ent]
    ent = ent[valid_ent]
    if idx.size == 0:
        return out

    c2 = chi2_ndof[idx].astype(np.float64, copy=False)
    c2_clean = np.where(np.isfinite(c2), c2, np.inf)
    nm = n_meas[idx].astype(np.int32, copy=False)
    ti = track_idx[idx].astype(np.int32, copy=False)

    order = np.lexsort((ti, c2_clean, -nm, ent))
    ent_sorted = ent[order]
    idx_sorted = idx[order]
    first = np.empty(ent_sorted.size, dtype=np.bool_)
    first[0] = True
    if ent_sorted.size > 1:
        first[1:] = ent_sorted[1:] != ent_sorted[:-1]
    out[ent_sorted[first]] = idx_sorted[first].astype(np.int32)
    return out


# ---------------------------------------------------------------------------
# 1. Private Gun Ingestion (`gun_compact.root`, `tracks_s16`)
# ---------------------------------------------------------------------------


def _gun_selection_masks(arr: Mapping[str, np.ndarray], req_st0: bool) -> dict[str, np.ndarray]:
    has_trk = arr["has_track"].astype(np.int16, copy=False) == 1
    good95 = arr["is_good95"].astype(np.int16, copy=False) == 1
    bc_ok = arr["maj_bc_match"].astype(np.int16, copy=False) == 1
    pur_ok = arr["purity"].astype(np.float32, copy=False) >= np.float32(0.70)
    st123 = (
        (arr["in_st1"].astype(np.int16, copy=False) > 0)
        & (arr["in_st2"].astype(np.int16, copy=False) > 0)
        & (arr["in_st3"].astype(np.int16, copy=False) > 0)
    )
    st0 = arr["in_st0"].astype(np.int16, copy=False) > 0
    inc = has_trk & good95 & bc_ok & pur_ok & st123
    full = (inc & st0) if req_st0 else inc
    return {"full_station_good95": full, "inclusive_good95": inc}


def _check_gun_shard_summary(
    summary: Mapping[str, Any],
    arr: Mapping[str, np.ndarray],
    shard_name: str,
) -> list[str]:
    mismatches: list[str] = []
    n_rows = int(arr["source_entry"].size)

    # Unique events in this shard = unique (subchunk_idx, source_entry)
    if n_rows > 0:
        ev_dt = np.dtype([("sc", np.int16), ("se", np.int32)])
        ev_k = np.empty(n_rows, dtype=ev_dt)
        ev_k["sc"] = arr["subchunk_idx"].astype(np.int16, copy=False)
        ev_k["se"] = arr["source_entry"].astype(np.int32, copy=False)
        n_ev_root = int(np.unique(ev_k).size)
        n_sc_root = int(np.unique(arr["subchunk_idx"]).size)
    else:
        n_ev_root = 0
        n_sc_root = 0

    if "n_events" in summary and int(summary["n_events"]) != n_ev_root:
        mismatches.append(f"{shard_name}: n_events summary={summary['n_events']} vs root={n_ev_root}")
    if "n_subchunks" in summary and n_ev_root > 0 and int(summary["n_subchunks"]) != n_sc_root:
        mismatches.append(f"{shard_name}: n_subchunks summary={summary['n_subchunks']} vs root={n_sc_root}")

    # Optional per_arm_stage count closure
    pas = summary.get("per_arm_stage")
    entries: list[tuple[int, int, Mapping[str, Any]]] = []
    if isinstance(pas, list):
        for rec in pas:
            if isinstance(rec, Mapping) and "arm_id" in rec and "stage" in rec:
                entries.append((int(rec["arm_id"]), int(rec["stage"]), rec))
    elif isinstance(pas, Mapping):
        for k, rec in pas.items():
            if not isinstance(rec, Mapping):
                continue
            if "arm_id" in rec and "stage" in rec:
                entries.append((int(rec["arm_id"]), int(rec["stage"]), rec))
            else:
                # Parse "<arm_name>__stage<s_id>" or "<arm_name>/stage<s_id>"
                ks = str(k)
                for aname, aid in GUN_ARM_NAME_TO_ID.items():
                    for st_id in (0, 1):
                        if ks in (f"{aname}__stage{st_id}", f"{aname}_stage{st_id}", f"{aname}:{st_id}"):
                            entries.append((aid, st_id, rec))

    if entries and n_rows > 0:
        arm_arr = arr["arm_id"].astype(np.int16, copy=False)
        stg_arr = arr["stage"].astype(np.int8, copy=False)
        qt_arr = arr["q_true"].astype(np.int8, copy=False)
        qr_arr = arr["q_reco"].astype(np.int8, copy=False)
        valid_q = np.isin(qt_arr, (-1, 1)) & np.isin(qr_arr, (-1, 1))
        for aid, st_id, rec in entries:
            m_as = (arm_arr == aid) & (stg_arr == st_id)
            req_st0 = aid in (5, 6, 8, 12)
            sel = _gun_selection_masks(arr, req_st0=req_st0)["full_station_good95"]
            m_sel = m_as & sel
            if "n_full_station_good95" in rec:
                n_g = int(np.sum(m_sel))
                if int(rec["n_full_station_good95"]) != n_g:
                    mismatches.append(
                        f"{shard_name} (arm={aid},stg={st_id}): "
                        f"n_full_station_good95 summary={rec['n_full_station_good95']} vs root={n_g}"
                    )
            if "n_misid" in rec:
                n_m = int(np.sum(m_sel & valid_q & (qr_arr != qt_arr)))
                if int(rec["n_misid"]) != n_m:
                    mismatches.append(
                        f"{shard_name} (arm={aid},stg={st_id}): "
                        f"n_misid summary={rec['n_misid']} vs root={n_m}"
                    )

    return mismatches


def _read_gun_shard(shard_dir_str: str) -> dict[str, Any]:
    """Worker: ingest one `gun_compact.root` + `summary.json` shard cleanly."""
    sdir = Path(shard_dir_str)
    sum_path = sdir / "summary.json"
    root_path = sdir / "gun_compact.root"
    if not sum_path.is_file() or not root_path.is_file():
        raise FileNotFoundError(f"Incomplete gun shard {sdir}: missing gun_compact.root or summary.json")

    summary = json.loads(sum_path.read_text(encoding="utf-8"))
    if "status" in summary and summary["status"] != "ok":
        raise RuntimeError(f"Non-ok shard status in {sum_path}: {summary['status']}")

    with uproot.open(root_path) as rf:
        if "tracks_s16" not in rf:
            raise KeyError(f"TTree 'tracks_s16' missing in {root_path}")
        tree = rf["tracks_s16"]
        avail = set(tree.keys())
        missing = [b for b in GUN_TRACK_BRANCHES if b not in avail]
        if missing:
            raise KeyError(f"Missing tracks_s16 branches in {root_path}: {missing}")
        arr = tree.arrays(list(GUN_TRACK_BRANCHES), library="np")

    mismatches = _check_gun_shard_summary(summary, arr, sdir.name)
    telemetry = _extract_telemetry(summary, sdir.name)

    keep_keys = (
        "shard_hash",
        "subchunk_idx",
        "source_entry",
        "scan_mode",
        "beam_p_GeV",
        "pdg",
        "q_true",
        "p_truth_GeV",
        "arm_id",
        "stage",
        "has_track",
        "refit_ok",
        "is_good95",
        "in_st0",
        "in_st1",
        "in_st2",
        "in_st3",
        "maj_bc_match",
        "purity",
        "q_reco",
        "qop_fit",
        "res_qop_signed",
    )
    compact = {k: arr[k] for k in keep_keys}
    return {
        "shard_name": sdir.name,
        "n_rows": int(arr["source_entry"].size),
        "mismatches": mismatches,
        "telemetry": telemetry,
        "data": compact,
    }


def load_gun_shards(shards_dir: Path, *, workers: int = 8) -> dict[str, Any]:
    """Ingest all `gun_compact.root` shards in parallel (`spawn`), checking zero dupes/mismatches."""
    shard_dirs = discover_shards(shards_dir, "gun_compact.root")
    if not shard_dirs:
        raise RuntimeError(f"No gun shards found under {shards_dir}")

    shard_strs = [str(p) for p in shard_dirs]
    n_workers = max(1, min(int(workers), len(shard_strs)))
    if n_workers == 1:
        results = [_read_gun_shard(s) for s in shard_strs]
    else:
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=n_workers, mp_context=ctx) as ex:
            results = list(ex.map(_read_gun_shard, shard_strs))

    mismatches: list[str] = []
    telemetry: list[dict[str, Any]] = []
    for r in results:
        mismatches.extend(r["mismatches"])
        telemetry.append(r["telemetry"])
    if mismatches:
        raise RuntimeError(f"Gun shard summary.json closure failed ({len(mismatches)}): {'; '.join(mismatches[:5])}")

    keys = list(results[0]["data"].keys())
    data = {k: np.concatenate([r["data"][k] for r in results]) for k in keys}
    n_rows = int(data["source_entry"].size)

    # Assert 0 duplicate (shard_hash, subchunk_idx, source_entry, arm_id, stage) keys
    n_dups = 0
    if n_rows > 0:
        row_dt = np.dtype(
            [
                ("sh", np.uint64),
                ("sc", np.int16),
                ("se", np.int32),
                ("arm", np.int16),
                ("stg", np.int8),
            ]
        )
        rkeys = np.empty(n_rows, dtype=row_dt)
        rkeys["sh"] = data["shard_hash"].astype(np.uint64, copy=False)
        rkeys["sc"] = data["subchunk_idx"].astype(np.int16, copy=False)
        rkeys["se"] = data["source_entry"].astype(np.int32, copy=False)
        rkeys["arm"] = data["arm_id"].astype(np.int16, copy=False)
        rkeys["stg"] = data["stage"].astype(np.int8, copy=False)
        n_dups = n_rows - int(np.unique(rkeys).size)
        if n_dups != 0:
            raise RuntimeError(f"Detected {n_dups} duplicate gun track keys under {shards_dir}!")

    # Count unique events
    if n_rows > 0:
        ev_dt = np.dtype([("sh", np.uint64), ("sc", np.int16), ("se", np.int32)])
        ekeys = np.empty(n_rows, dtype=ev_dt)
        ekeys["sh"] = data["shard_hash"].astype(np.uint64, copy=False)
        ekeys["sc"] = data["subchunk_idx"].astype(np.int16, copy=False)
        ekeys["se"] = data["source_entry"].astype(np.int32, copy=False)
        n_events = int(np.unique(ekeys).size)
    else:
        n_events = 0

    return {
        "n_shards": len(results),
        "n_rows": n_rows,
        "n_events": n_events,
        "n_duplicate_keys": n_dups,
        "n_summary_mismatches": 0,
        "telemetry": telemetry,
        "data": data,
    }


def _evaluate_gun_4st_pb_canary(canary_dir: Path | None, *, workers: int = 4) -> dict[str, Any]:
    """Compute exact 4ST Veto-Pb electron survival & 95% CL upper bounds from canary shards."""
    if canary_dir is None or not canary_dir.is_dir():
        return {
            "present": False,
            "veto_pb_x0": VETO_PB_X0,
            "n_events": 0,
            "n_surviving_rot_4st": 0,
            "n_surviving_unrot_4st": 0,
            "survival_pct": None,
            "ul95_pct": None,
            "survival_by_p": {},
        }

    loaded = load_gun_shards(canary_dir, workers=workers)
    d = loaded["data"]
    n_rows = int(d["source_entry"].size)
    if n_rows == 0:
        return {
            "present": True,
            "veto_pb_x0": VETO_PB_X0,
            "n_events": 0,
            "n_surviving_rot_4st": 0,
            "n_surviving_unrot_4st": 0,
            "survival_pct": None,
            "ul95_pct": None,
            "survival_by_p": {},
        }

    # Evaluate post-KF1 (stage=1) STRICTLY on 4ST electrons (abs(pdg)==11 & scan_mode==4)
    # so passing a mixed `gun_canary/shards` dir can never contaminate the Pb canary with 4ST muons!
    stg = d["stage"].astype(np.int8, copy=False)
    arm = d["arm_id"].astype(np.int16, copy=False)
    is_4st_e = (np.abs(d["pdg"].astype(np.int32, copy=False)) == 11) & (
        d["scan_mode"].astype(np.int8, copy=False) == 4
    )
    if not np.any(is_4st_e):
        return {
            "present": False,
            "canary_dir": str(canary_dir),
            "veto_pb_x0": VETO_PB_X0,
            "n_events": 0,
            "n_surviving_rot_4st": 0,
            "n_surviving_unrot_4st": 0,
            "survival_pct": None,
            "ul95_pct": None,
            "survival_by_p": {},
        }

    bp = np.round(d["beam_p_GeV"].astype(np.float64, copy=False), 3)
    sel_4st = _gun_selection_masks(d, req_st0=True)["full_station_good95"]

    energies = sorted(float(v) for v in np.unique(bp[is_4st_e]))
    survival_by_p: dict[str, Any] = {}
    tot_n = 0
    tot_k_rot = 0
    tot_k_unrot = 0

    for p_val in energies:
        m_p = is_4st_e & (bp == p_val)
        # Count unique gun events at this energy
        ev_dt = np.dtype([("sh", np.uint64), ("sc", np.int16), ("se", np.int32)])
        ek = np.empty(int(np.sum(m_p)), dtype=ev_dt)
        ek["sh"] = d["shard_hash"][m_p].astype(np.uint64, copy=False)
        ek["sc"] = d["subchunk_idx"][m_p].astype(np.int16, copy=False)
        ek["se"] = d["source_entry"][m_p].astype(np.int32, copy=False)
        n_ev_p = int(np.unique(ek).size)

        k_rot = int(np.sum(m_p & (stg == 1) & (arm == 5) & sel_4st))
        k_unrot = int(np.sum(m_p & (stg == 1) & (arm == 8) & sel_4st))
        k_max = max(k_rot, k_unrot)
        ul_p = onesided_clopper_pearson_ul(k_rot, n_ev_p, cl=0.95)
        survival_by_p[energy_key(p_val)] = {
            "p_GeV": p_val,
            "n_events": n_ev_p,
            "n_surviving_rot_4st": k_rot,
            "n_surviving_unrot_4st": k_unrot,
            "survival_rot_pct": (100.0 * float(k_rot) / float(n_ev_p)) if n_ev_p > 0 else None,
            "survival_unrot_pct": (100.0 * float(k_unrot) / float(n_ev_p)) if n_ev_p > 0 else None,
            "ul95_rot_pct": (100.0 * float(ul_p)) if ul_p is not None else None,
            "k_max": k_max,
        }
        tot_n += n_ev_p
        tot_k_rot += k_rot
        tot_k_unrot += k_unrot

    ul_tot = onesided_clopper_pearson_ul(tot_k_rot, tot_n, cl=0.95)
    return {
        "present": True,
        "canary_dir": str(canary_dir),
        "n_shards": loaded["n_shards"],
        "veto_pb_x0": VETO_PB_X0,
        "n_events": tot_n,
        "n_surviving_rot_4st": tot_k_rot,
        "n_surviving_unrot_4st": tot_k_unrot,
        "survival_pct": (100.0 * float(tot_k_rot) / float(tot_n)) if tot_n > 0 else None,
        "ul95_pct": (100.0 * float(ul_tot)) if ul_tot is not None else None,
        "survival_by_p": survival_by_p,
    }


def _analyze_gun_dataset(
    *,
    dataset_id: str,
    species: str,
    dir_3st: Path | None,
    dir_4st: Path | None,
    canary_4st_dir: Path | None,
    workers: int,
    n_boot_iqr: int,
    n_boot_gauss: int,
    seed: int,
) -> dict[str, Any]:
    """Analyze `private_muon` (`3ST` + `4ST`) or `private_electron` (`3ST` + `4ST` Pb canary)."""
    rng = np.random.default_rng(seed)
    loaded_3st = load_gun_shards(dir_3st, workers=workers) if dir_3st is not None else None
    loaded_4st = load_gun_shards(dir_4st, workers=workers) if (dir_4st is not None and species == "muon") else None
    if loaded_3st is None and loaded_4st is None:
        raise RuntimeError(f"Dataset {dataset_id} requires at least one gun shard directory")

    has_4st_emp = bool(species == "muon" and loaded_4st is not None)
    canary_note = (
        _evaluate_gun_4st_pb_canary(canary_4st_dir, workers=workers)
        if species == "electron"
        else None
    )

    # Collect sorted discrete beam energies across loaded topologies
    e_set: set[float] = set()
    for ld in (loaded_3st, loaded_4st):
        if ld is not None and ld["n_rows"] > 0:
            for v in np.unique(np.round(ld["data"]["beam_p_GeV"].astype(np.float64), 3)):
                e_set.add(float(v))
    energies = sorted(e_set)

    curve_sources: list[tuple[str, dict[str, Any] | None, bool]] = [
        ("master_3st", loaded_3st, False),
        ("s16_unrot_3st", loaded_3st, False),
        ("s16_rot_3st", loaded_3st, False),
    ]
    if has_4st_emp:
        curve_sources.extend(
            [
                ("s16_unrot_4st", loaded_4st, True),
                ("s16_rot_4st", loaded_4st, True),
            ]
        )

    curves_out: dict[str, Any] = {}
    pre_ckf_out: dict[str, Any] = {}

    for ckey, ld, req_st0 in curve_sources:
        if ld is None:
            continue
        d = ld["data"]
        arm_arr = d["arm_id"].astype(np.int16, copy=False)
        stg_arr = d["stage"].astype(np.int8, copy=False)
        bp_arr = np.round(d["beam_p_GeV"].astype(np.float64, copy=False), 3)
        sel_masks = _gun_selection_masks(d, req_st0=req_st0)

        by_dir: dict[str, Any] = {}
        by_dir_pre: dict[str, Any] = {}
        for direction in ("fwd", "bwd"):
            aid = GUN_ARM_MAP[(ckey, direction)]
            m_arm_post = (arm_arr == aid) & (stg_arr == 1)
            m_arm_pre = (arm_arr == aid) & (stg_arr == 0)

            by_sel: dict[str, Any] = {}
            for sel_name in ("full_station_good95", "inclusive_good95"):
                pts: list[dict[str, Any]] = []
                m_base = m_arm_post & sel_masks[sel_name]
                for p_val in energies:
                    m_bin = m_base & (bp_arr == p_val)
                    n_sel = int(np.sum(m_bin))
                    if n_sel == 0:
                        empty_i = np.empty(0, dtype=np.int8)
                        empty_f = np.empty(0, dtype=np.float64)
                        empty_b = np.empty(0, dtype=np.bool_)
                        pts.append(
                            evaluate_point_metrics(
                                bin_key=energy_key(p_val),
                                p_lo_gev=p_val,
                                p_hi_gev=p_val,
                                p_center_default=p_val,
                                n_selected=0,
                                q_true=empty_i,
                                q_reco=empty_i,
                                p_ref_gev=empty_f,
                                residuals=empty_f,
                                finite_qop_mask=empty_b,
                                species=species,
                                n_boot_iqr=n_boot_iqr,
                                n_boot_gauss=n_boot_gauss,
                                rng=rng,
                            )
                        )
                        continue
                    qt = d["q_true"][m_bin].astype(np.int8, copy=False)
                    qr = d["q_reco"][m_bin].astype(np.int8, copy=False)
                    pt = d["p_truth_GeV"][m_bin].astype(np.float64, copy=False)
                    qf = d["qop_fit"][m_bin].astype(np.float64, copy=False)
                    res, fin_m = compute_signed_qop_residual_from_qop(qt, pt, qf)
                    pts.append(
                        evaluate_point_metrics(
                            bin_key=energy_key(p_val),
                            p_lo_gev=p_val,
                            p_hi_gev=p_val,
                            p_center_default=p_val,
                            n_selected=n_sel,
                            q_true=qt,
                            q_reco=qr,
                            p_ref_gev=pt,
                            residuals=res,
                            finite_qop_mask=fin_m,
                            species=species,
                            n_boot_iqr=n_boot_iqr,
                            n_boot_gauss=n_boot_gauss,
                            rng=rng,
                        )
                    )
                by_sel[sel_name] = {"points": pts}
            by_dir[direction] = {"by_selection": by_sel}

            # Stage 0 pre-CKF check (primary selection only, fast bootstrap)
            pts_pre: list[dict[str, Any]] = []
            m_pre_base = m_arm_pre & sel_masks["full_station_good95"]
            for p_val in energies:
                m_bin = m_pre_base & (bp_arr == p_val)
                n_sel = int(np.sum(m_bin))
                qt = d["q_true"][m_bin].astype(np.int8, copy=False)
                qr = d["q_reco"][m_bin].astype(np.int8, copy=False)
                pt = d["p_truth_GeV"][m_bin].astype(np.float64, copy=False)
                qf = d["qop_fit"][m_bin].astype(np.float64, copy=False)
                res, fin_m = compute_signed_qop_residual_from_qop(qt, pt, qf)
                pts_pre.append(
                    evaluate_point_metrics(
                        bin_key=energy_key(p_val),
                        p_lo_gev=p_val,
                        p_hi_gev=p_val,
                        p_center_default=p_val,
                        n_selected=n_sel,
                        q_true=qt,
                        q_reco=qr,
                        p_ref_gev=pt,
                        residuals=res,
                        finite_qop_mask=fin_m,
                        species=species,
                        n_boot_iqr=min(n_boot_iqr, 400),
                        n_boot_gauss=min(n_boot_gauss, 200),
                        rng=rng,
                    )
                )
            by_dir_pre[direction] = {"by_selection": {"full_station_good95": {"points": pts_pre}}}

        curves_out[ckey] = {"by_direction": by_dir}
        pre_ckf_out[ckey] = {"by_direction": by_dir_pre}

    # Exact same-event paired ratios within 3ST and within 4ST (post-KF1)
    paired_ratios: dict[str, Any] = {"fwd": {}, "bwd": {}}
    topo_pairs: list[tuple[str, str, str, dict[str, Any] | None, bool]] = [
        ("master_3st_over_s16_unrot_3st", "master_3st", "s16_unrot_3st", loaded_3st, False),
        ("master_3st_over_s16_rot_3st", "master_3st", "s16_rot_3st", loaded_3st, False),
        ("s16_unrot_3st_over_s16_rot_3st", "s16_unrot_3st", "s16_rot_3st", loaded_3st, False),
    ]
    if has_4st_emp:
        topo_pairs.append(("s16_unrot_4st_over_s16_rot_4st", "s16_unrot_4st", "s16_rot_4st", loaded_4st, True))

    for direction in ("fwd", "bwd"):
        paired_ratios[direction]["full_station_good95"] = {}
        for rkey, c_num, c_den, ld, req_st0 in topo_pairs:
            if ld is None or ld["n_rows"] == 0:
                continue
            d = ld["data"]
            stg = d["stage"].astype(np.int8, copy=False)
            arm = d["arm_id"].astype(np.int16, copy=False)
            aid_n = GUN_ARM_MAP[(c_num, direction)]
            aid_d = GUN_ARM_MAP[(c_den, direction)]
            m_n = (stg == 1) & (arm == aid_n)
            m_d = (stg == 1) & (arm == aid_d)
            if not np.any(m_n) or not np.any(m_d):
                continue

            # Align numerator & denominator rows on exact (shard_hash, subchunk_idx, source_entry)
            ev_dt = np.dtype([("sh", np.uint64), ("sc", np.int16), ("se", np.int32)])
            idx_n = np.flatnonzero(m_n)
            idx_d = np.flatnonzero(m_d)
            kn = np.empty(idx_n.size, dtype=ev_dt)
            kn["sh"] = d["shard_hash"][idx_n]
            kn["sc"] = d["subchunk_idx"][idx_n]
            kn["se"] = d["source_entry"][idx_n]
            kd = np.empty(idx_d.size, dtype=ev_dt)
            kd["sh"] = d["shard_hash"][idx_d]
            kd["sc"] = d["subchunk_idx"][idx_d]
            kd["se"] = d["source_entry"][idx_d]

            _, pos_n, pos_d = np.intersect1d(kn, kd, assume_unique=True, return_indices=True)
            in_a = idx_n[pos_n]
            id_a = idx_d[pos_d]
            sel_all = _gun_selection_masks(d, req_st0=req_st0)["full_station_good95"]
            qt_a = d["q_true"][in_a].astype(np.int8, copy=False)
            bp_a = np.round(d["beam_p_GeV"][in_a].astype(np.float64, copy=False), 3)
            pass_n = sel_all[in_a]
            pass_d = sel_all[id_a]
            qn = d["q_reco"][in_a].astype(np.int8, copy=False)
            qd = d["q_reco"][id_a].astype(np.int8, copy=False)

            r_pts = [
                compute_paired_misid_ratio(
                    qt_a,
                    pass_n,
                    qn,
                    pass_d,
                    qd,
                    bp_a == p_val,
                    bin_key=energy_key(p_val),
                    p_lo_gev=p_val,
                    p_hi_gev=p_val,
                    p_center_gev=p_val,
                )
                for p_val in energies
            ]
            paired_ratios[direction]["full_station_good95"][rkey] = r_pts

    p_max_th = max(5000.0, max(energies) if energies else 5000.0)
    theory = build_normalized_theory_payload(p_min_gev=10.0, p_max_gev=p_max_th, p_grid_14pt=ENERGIES_14PT_GEV)

    n_ev_3st = loaded_3st["n_events"] if loaded_3st is not None else 0
    n_ev_4st = loaded_4st["n_events"] if loaded_4st is not None else 0
    telemetry_all = (loaded_3st["telemetry"] if loaded_3st else []) + (loaded_4st["telemetry"] if loaded_4st else [])

    out: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": dataset_id,
        "species": species,
        "primary_direction": "fwd",
        "primary_selection": "full_station_good95",
        "truth_p_label": "p_gun (clean air gap)",
        "has_4st_empirical": has_4st_emp,
        "bin_edges_GeV": energies,
        "is_discrete_gun": True,
        "theory": theory,
        "curves": curves_out,
        "pre_ckf_check": pre_ckf_out,
        "paired_ratios": paired_ratios,
        "metadata": {
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "hostname": socket.gethostname(),
            "dir_3st": str(dir_3st) if dir_3st is not None else None,
            "dir_4st": str(dir_4st) if dir_4st is not None else None,
            "n_shards_3st": loaded_3st["n_shards"] if loaded_3st else 0,
            "n_shards_4st": loaded_4st["n_shards"] if loaded_4st else 0,
            "n_events_3st": n_ev_3st,
            "n_events_4st": n_ev_4st,
            "n_events_total": n_ev_3st + n_ev_4st,
            "n_duplicate_keys": 0,
            "n_summary_mismatches": 0,
            "n_boot_iqr": n_boot_iqr,
            "n_boot_gauss": n_boot_gauss,
            "seed": seed,
            "telemetry_n_shards": len(telemetry_all),
        },
    }
    if canary_note is not None:
        out["canary_4st_pb_note"] = canary_note
    return out


# ---------------------------------------------------------------------------
# 2. Official MC24 Muon Ingestion + Exact Refresh Join (`compact.root`)
# ---------------------------------------------------------------------------


def _compute_mc24_track_flags(
    tracks: Mapping[str, np.ndarray],
    events: Mapping[str, np.ndarray],
) -> dict[str, np.ndarray]:
    ev_row = tracks["event_row"].astype(np.int32, copy=False)
    n_t = int(ev_row.size)
    if n_t == 0:
        eb = np.empty(0, dtype=np.bool_)
        ef = np.empty(0, dtype=np.float64)
        return {
            "chi2_ndof": ef,
            "st123_ok": eb,
            "st0123_ok": eb,
            "good95_base": eb,
            "prl2412_base": eb,
            "primary_match": eb,
        }

    chi2 = tracks["chi2"].astype(np.float64, copy=False)
    ndof = tracks["ndof"].astype(np.int32, copy=False)
    n_meas = tracks["n_meas"].astype(np.int32, copy=False)
    n_layers = tracks["n_layers"].astype(np.int32, copy=False)
    in_st0 = tracks["in_st0"].astype(np.int32, copy=False)
    in_st1 = tracks["in_st1"].astype(np.int32, copy=False)
    in_st2 = tracks["in_st2"].astype(np.int32, copy=False)
    in_st3 = tracks["in_st3"].astype(np.int32, copy=False)
    r_max = tracks["r_max_mm"].astype(np.float64, copy=False)
    xv = tracks["x_vetonu_mm"].astype(np.float64, copy=False)
    yv = tracks["y_vetonu_mm"].astype(np.float64, copy=False)
    px0 = tracks["px0_GeV"].astype(np.float64, copy=False)
    py0 = tracks["py0_GeV"].astype(np.float64, copy=False)
    pz0 = tracks["pz0_GeV"].astype(np.float64, copy=False)
    lt = tracks["long_tracks"].astype(np.int32, copy=False)
    t_bc = tracks["track_truth_bc"].astype(np.int32, copy=False)
    t_ratio = tracks["truth_hit_ratio"].astype(np.float32, copy=False)
    ev_bc = events["primary_barcode"].astype(np.int32, copy=False)[ev_row]

    with np.errstate(divide="ignore", invalid="ignore"):
        chi2_ndof = np.where(ndof > 0, chi2 / ndof, np.inf)
        theta_reco = np.where(np.abs(pz0) > 0.0, np.hypot(px0, py0) / np.abs(pz0), np.inf)

    st123_ok = (in_st1 > 0) & (in_st2 > 0) & (in_st3 > 0)
    st0123_ok = (in_st0 > 0) & st123_ok
    rmax_ok = np.isfinite(r_max) & (r_max >= 0.0) & (r_max < 95.0)
    chi2_ok = (ndof > 0) & np.isfinite(chi2) & (chi2_ndof < 25.0)
    good95_base = chi2_ok & (n_layers >= 7) & (n_meas >= 12) & rmax_ok & st123_ok
    vetonu_ok = (
        np.isfinite(xv)
        & np.isfinite(yv)
        & (np.abs(xv) < 1.0e5)
        & (np.abs(yv) < 1.0e5)
        & (np.hypot(xv, yv) < 120.0)
    )
    theta_ok = (
        np.isfinite(px0)
        & np.isfinite(py0)
        & np.isfinite(pz0)
        & (np.abs(pz0) > 0.0)
        & (theta_reco < 0.025)
    )
    prl2412_base = (
        (lt == 1)
        & chi2_ok
        & (n_layers >= 7)
        & (n_meas >= 14)
        & rmax_ok
        & vetonu_ok
        & theta_ok
        & st123_ok
    )
    primary_match = (
        (ev_bc > 0)
        & (t_bc == ev_bc)
        & ((t_ratio < np.float32(0.0)) | (t_ratio >= np.float32(0.70)))
    )
    return {
        "chi2_ndof": chi2_ndof,
        "st123_ok": st123_ok,
        "st0123_ok": st0123_ok,
        "good95_base": good95_base,
        "prl2412_base": prl2412_base,
        "primary_match": primary_match,
    }


def _check_mc24_shard_summary(
    summary: Mapping[str, Any],
    events: Mapping[str, np.ndarray],
    tracks: Mapping[str, np.ndarray],
    flags: Mapping[str, np.ndarray],
    shard_name: str,
) -> list[str]:
    mismatches: list[str] = []
    n_ev = int(events["source_entry"].size)
    if "n_events" in summary and int(summary["n_events"]) != n_ev:
        mismatches.append(f"{shard_name}: n_events summary={summary['n_events']} vs root={n_ev}")
    if n_ev > 0:
        if "dataset_id" in summary:
            u = np.unique(events["dataset_id"])
            if u.size != 1 or int(u[0]) != int(summary["dataset_id"]):
                mismatches.append(f"{shard_name}: dataset_id mismatch")
        if "file_id" in summary:
            u = np.unique(events["file_id"])
            if u.size != 1 or int(u[0]) != int(summary["file_id"]):
                mismatches.append(f"{shard_name}: file_id mismatch")
        if "skip" in summary:
            if int(np.min(events["source_entry"])) != int(summary["skip"]):
                mismatches.append(f"{shard_name}: skip mismatch")

    ev_row = tracks["event_row"].astype(np.int32, copy=False)
    if ev_row.size > 0:
        if int(np.min(ev_row)) < 0 or int(np.max(ev_row)) >= n_ev:
            mismatches.append(f"{shard_name}: event_row out of bounds")
        else:
            if not np.array_equal(events["source_entry"][ev_row], tracks["source_entry"]):
                mismatches.append(f"{shard_name}: tracks source_entry != events[event_row]")

    stream_entries: list[tuple[int, int, Mapping[str, Any]]] = []
    for ck in ("streams", "by_stream", "per_stream", "stream_counts", "collections"):
        node = summary.get(ck)
        if isinstance(node, list):
            for rec in node:
                if isinstance(rec, Mapping) and "build_id" in rec and "col_id" in rec:
                    stream_entries.append((int(rec["build_id"]), int(rec["col_id"]), rec))
            break
        if isinstance(node, Mapping):
            for rec in node.values():
                if isinstance(rec, Mapping) and "build_id" in rec and "col_id" in rec:
                    stream_entries.append((int(rec["build_id"]), int(rec["col_id"]), rec))
            break

    if stream_entries:
        b_arr = tracks["build_id"].astype(np.int8, copy=False)
        c_arr = tracks["col_id"].astype(np.int8, copy=False)
        in_st0 = tracks["in_st0"].astype(np.int32, copy=False)
        qr = tracks["q_reco"].astype(np.int8, copy=False)
        qt = events["q_true"].astype(np.int8, copy=False)[ev_row] if ev_row.size > 0 else np.empty(0, dtype=np.int8)
        valid_q = np.isin(qr, (-1, 1)) & np.isin(qt, (-1, 1))
        for b_id, c_id, srec in stream_entries:
            m = (b_arr == b_id) & (c_arr == c_id)
            if "n_tracks_total" in srec and int(srec["n_tracks_total"]) != int(np.sum(m)):
                mismatches.append(f"{shard_name} (b={b_id},c={c_id}): n_tracks_total mismatch")
            m_prl = m & flags["prl2412_base"] & flags["primary_match"] & valid_q
            if "n_prl_good" in srec and int(srec["n_prl_good"]) != int(np.sum(m_prl)):
                mismatches.append(f"{shard_name} (b={b_id},c={c_id}): n_prl_good mismatch")
            if "n_prl_flip" in srec and int(srec["n_prl_flip"]) != int(np.sum(m_prl & (qr != qt))):
                mismatches.append(f"{shard_name} (b={b_id},c={c_id}): n_prl_flip mismatch")
            if "n_prl_full4st_good" in srec and int(srec["n_prl_full4st_good"]) != int(np.sum(m_prl & (in_st0 > 0))):
                mismatches.append(f"{shard_name} (b={b_id},c={c_id}): n_prl_full4st_good mismatch")
            if "n_prl_full4st_flip" in srec and int(srec["n_prl_full4st_flip"]) != int(
                np.sum(m_prl & (in_st0 > 0) & (qr != qt))
            ):
                mismatches.append(f"{shard_name} (b={b_id},c={c_id}): n_prl_full4st_flip mismatch")
    return mismatches


def _pack_mc24_stream(
    n_events: int,
    tracks: Mapping[str, np.ndarray],
    flags: Mapping[str, np.ndarray],
    stream_mask: np.ndarray,
    *,
    req_st0: bool,
    include_merge_diag: bool = False,
) -> dict[str, np.ndarray]:
    ev_row = tracks["event_row"].astype(np.int32, copy=False)
    n_meas = tracks["n_meas"].astype(np.int16, copy=False)
    chi2_ndof = flags["chi2_ndof"]
    track_idx = tracks["track_idx"].astype(np.int16, copy=False)
    q_reco = tracks["q_reco"].astype(np.int8, copy=False)
    p0 = tracks["p0_GeV"].astype(np.float32, copy=False)

    st_ok = flags["st0123_ok"] if req_st0 else flags["st123_ok"]
    m_prl = stream_mask & flags["prl2412_base"] & st_ok & flags["primary_match"]
    m_g95 = stream_mask & flags["good95_base"] & st_ok & flags["primary_match"]

    idx_prl = _select_best_track_per_entity(n_events, ev_row, n_meas, chi2_ndof, track_idx, m_prl)
    idx_g95 = _select_best_track_per_entity(n_events, ev_row, n_meas, chi2_ndof, track_idx, m_g95)

    prl_pass = idx_prl >= 0
    prl_q = np.zeros(n_events, dtype=np.int8)
    prl_p0 = np.full(n_events, np.nan, dtype=np.float32)
    if np.any(prl_pass):
        ti = idx_prl[prl_pass]
        prl_q[prl_pass] = q_reco[ti]
        prl_p0[prl_pass] = p0[ti]

    g95_pass = idx_g95 >= 0
    g95_q = np.zeros(n_events, dtype=np.int8)
    g95_p0 = np.full(n_events, np.nan, dtype=np.float32)
    if np.any(g95_pass):
        ti = idx_g95[g95_pass]
        g95_q[g95_pass] = q_reco[ti]
        g95_p0[g95_pass] = p0[ti]

    out: dict[str, np.ndarray] = {
        "prl_pass": prl_pass,
        "prl_q": prl_q,
        "prl_p0": prl_p0,
        "g95_pass": g95_pass,
        "g95_q": g95_q,
        "g95_p0": g95_p0,
    }
    if include_merge_diag:
        is_fwd_arr = tracks["is_forward"].astype(np.int8, copy=False)
        has_z0 = "z0_mm" in tracks
        has_z1 = "z1_mm" in tracks
        prl_is_fwd = np.full(n_events, -1, dtype=np.int8)
        prl_z0_mm = np.full(n_events, np.nan, dtype=np.float32)
        prl_z1_mm = np.full(n_events, np.nan, dtype=np.float32)
        if np.any(prl_pass):
            ti = idx_prl[prl_pass]
            prl_is_fwd[prl_pass] = is_fwd_arr[ti]
            if has_z0:
                prl_z0_mm[prl_pass] = tracks["z0_mm"][ti].astype(np.float32, copy=False)
            if has_z1:
                prl_z1_mm[prl_pass] = tracks["z1_mm"][ti].astype(np.float32, copy=False)
        out["prl_is_fwd"] = prl_is_fwd
        out["prl_z0_mm"] = prl_z0_mm
        out["prl_z1_mm"] = prl_z1_mm
    return out


def _summarize_merge_stream_diagnostics(stream_arrs: Mapping[str, np.ndarray]) -> dict[str, Any]:
    """Compute merge diagnostics (`frac_is_forward`, `median_z0_mm`, `frac_z0_lt_m1500`) on PRL-selected tracks."""
    prl_pass = stream_arrs["prl_pass"]
    n_sel = int(np.sum(prl_pass))
    if n_sel == 0 or "prl_is_fwd" not in stream_arrs:
        return {
            "n_prl_selected": n_sel,
            "n_is_forward": 0,
            "n_is_backward": 0,
            "n_is_forward_unknown": 0,
            "frac_is_forward": None,
            "n_z0_finite": 0,
            "median_z0_mm": None,
            "frac_z0_lt_m1500": None,
        }
    fwd_sel = stream_arrs["prl_is_fwd"][prl_pass]
    n_fwd = int(np.sum(fwd_sel == 1))
    n_bwd = int(np.sum(fwd_sel == 0))
    n_unk = int(n_sel - n_fwd - n_bwd)
    n_known = n_fwd + n_bwd
    frac_fwd = (float(n_fwd) / float(n_known)) if n_known > 0 else None

    z0_sel = stream_arrs["prl_z0_mm"][prl_pass].astype(np.float64, copy=False)
    z0_fin = z0_sel[np.isfinite(z0_sel)]
    n_z0 = int(z0_fin.size)
    med_z0 = float(np.median(z0_fin)) if n_z0 > 0 else None
    frac_z0_lt = float(np.mean(z0_fin < -1500.0)) if n_z0 > 0 else None

    return {
        "n_prl_selected": n_sel,
        "n_is_forward": n_fwd,
        "n_is_backward": n_bwd,
        "n_is_forward_unknown": n_unk,
        "frac_is_forward": frac_fwd,
        "n_z0_finite": n_z0,
        "median_z0_mm": med_z0,
        "frac_z0_lt_m1500": frac_z0_lt,
    }


def _read_mc24_mu_shard(shard_dir_str: str) -> dict[str, Any]:
    sdir = Path(shard_dir_str)
    sum_path = sdir / "summary.json"
    root_path = sdir / "compact.root"
    if not sum_path.is_file() or not root_path.is_file():
        raise FileNotFoundError(f"Incomplete MC24 shard {sdir}")

    summary = json.loads(sum_path.read_text(encoding="utf-8"))
    if "status" in summary and summary["status"] != "ok":
        raise RuntimeError(f"Non-ok shard status in {sum_path}: {summary['status']}")

    with uproot.open(root_path) as rf:
        ev_tree = rf["mc24_events"]
        tr_tree = rf["mc24_tracks"]
        tr_avail = set(tr_tree.keys())
        opt_branches = [b for b in ("z0_mm", "z1_mm") if b in tr_avail]
        events = ev_tree.arrays(list(MC24_EVENT_BRANCHES), library="np")
        tracks = tr_tree.arrays(list(MC24_TRACK_BRANCHES) + opt_branches, library="np")

    n_ev = int(events["source_entry"].size)
    flags = _compute_mc24_track_flags(tracks, events)
    mismatches = _check_mc24_shard_summary(summary, events, tracks, flags, sdir.name)
    telemetry = _extract_telemetry(summary, sdir.name)

    b_arr = tracks["build_id"].astype(np.int8, copy=False)
    c_arr = tracks["col_id"].astype(np.int8, copy=False)

    # Detect exact present (build_id, col_id) stream pairs from tracks and summary.json
    present_stream_pairs: set[tuple[int, int]] = set()
    if b_arr.size > 0:
        bc_dt = np.dtype([("b", np.int8), ("c", np.int8)])
        bc = np.empty(b_arr.size, dtype=bc_dt)
        bc["b"] = b_arr
        bc["c"] = c_arr
        for pair in np.unique(bc):
            present_stream_pairs.add((int(pair["b"]), int(pair["c"])))

    present_builds: set[int] = {b_id for b_id, _ in present_stream_pairs}
    for b_key in ("builds", "active_builds"):
        if isinstance(summary.get(b_key), list):
            for b_item in summary[b_key]:
                if isinstance(b_item, int):
                    present_builds.add(b_item)
                elif isinstance(b_item, str):
                    for bid, bname in BUILD_ID_TO_NAME.items():
                        if b_item in (bname, bname.replace("s16_", "s15_")):
                            present_builds.add(bid)

    for ck in ("streams", "by_stream", "per_stream", "stream_counts", "collections"):
        streams_node = summary.get(ck)
        if isinstance(streams_node, list):
            for rec in streams_node:
                if isinstance(rec, Mapping) and "build_id" in rec:
                    bid = int(rec["build_id"])
                    present_builds.add(bid)
                    if "col_id" in rec:
                        present_stream_pairs.add((bid, int(rec["col_id"])))
            break
        if isinstance(streams_node, Mapping):
            for rec in streams_node.values():
                if isinstance(rec, Mapping) and "build_id" in rec:
                    bid = int(rec["build_id"])
                    present_builds.add(bid)
                    if "col_id" in rec:
                        present_stream_pairs.add((bid, int(rec["col_id"])))
            break

    # Fallback for legacy 0-track shards that list `builds` without `streams`
    if not present_stream_pairs and present_builds:
        for bid in present_builds:
            for cid in (0, 1, 2, 3):
                present_stream_pairs.add((bid, cid))

    streams: dict[tuple[str, str], dict[str, np.ndarray]] = {}
    merge_diagnostics: dict[str, dict[str, Any]] = {}
    for ckey, spec in MC24_MU_CURVE_SPECS.items():
        b_id = int(spec["build_id"])
        for direction, c_id in spec["col_by_dir"].items():
            if (b_id, int(c_id)) not in present_stream_pairs:
                continue
            m = (b_arr == b_id) & (c_arr == int(c_id))
            packed = _pack_mc24_stream(
                n_ev,
                tracks,
                flags,
                m,
                req_st0=bool(spec["req_st0"]),
                include_merge_diag=(direction == "merge"),
            )
            streams[(ckey, direction)] = packed
            if direction == "merge":
                merge_diagnostics[ckey] = _summarize_merge_stream_diagnostics(packed)

    keep_ev = ("dataset_id", "file_id", "source_entry", "event_id", "primary_barcode", "q_true", "p_gen_GeV", "p_st1_GeV")
    return {
        "shard_name": sdir.name,
        "n_events": n_ev,
        "present_builds": sorted(present_builds),
        "present_stream_pairs": sorted(present_stream_pairs),
        "has_z_branches": bool(opt_branches),
        "merge_diagnostics": merge_diagnostics,
        "mismatches": mismatches,
        "telemetry": telemetry,
        "events": {k: events[k] for k in keep_ev},
        "streams": streams,
    }


def _load_mc24_mu_dir(shards_dir: Path, *, workers: int) -> dict[str, Any]:
    shard_dirs = discover_shards(shards_dir, "compact.root")
    if not shard_dirs:
        raise RuntimeError(f"No MC24 muon shards found under {shards_dir}")
    shard_strs = [str(p) for p in shard_dirs]
    n_workers = max(1, min(int(workers), len(shard_strs)))
    if n_workers == 1:
        results = [_read_mc24_mu_shard(s) for s in shard_strs]
    else:
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=n_workers, mp_context=ctx) as ex:
            results = list(ex.map(_read_mc24_mu_shard, shard_strs))

    mismatches: list[str] = []
    telemetry: list[dict[str, Any]] = []
    present_builds: set[int] = set()
    present_stream_pairs: set[tuple[int, int]] = set()
    for r in results:
        mismatches.extend(r["mismatches"])
        telemetry.append(r["telemetry"])
        present_builds.update(r["present_builds"])
        present_stream_pairs.update(tuple(p) for p in r.get("present_stream_pairs", ()))
    if mismatches:
        raise RuntimeError(f"MC24 shard summary closure failed ({len(mismatches)}): {'; '.join(mismatches[:5])}")

    ev_keys = list(results[0]["events"].keys())
    events = {k: np.concatenate([r["events"][k] for r in results]) for k in ev_keys}
    n_ev = int(events["source_entry"].size)

    key_dt = np.dtype([("ds", np.int32), ("fi", np.int32), ("se", np.int32)])
    ek = np.empty(n_ev, dtype=key_dt)
    ek["ds"] = events["dataset_id"].astype(np.int32, copy=False)
    ek["fi"] = events["file_id"].astype(np.int32, copy=False)
    ek["se"] = events["source_entry"].astype(np.int32, copy=False)
    n_dups = n_ev - int(np.unique(ek).size)
    if n_dups != 0:
        raise RuntimeError(f"Detected {n_dups} duplicate (dataset_id, file_id, source_entry) keys under {shards_dir}!")

    # Sort canonically by (ds, fi, se) so joins are exact and deterministic
    order = np.argsort(ek)
    ek_sorted = ek[order]
    events_sorted = {k: v[order] for k, v in events.items()}

    stream_keys = sorted({sk for r in results for sk in r["streams"].keys()})
    streams_sorted: dict[tuple[str, str], dict[str, np.ndarray]] = {}
    merge_diagnostics: dict[str, dict[str, Any]] = {}
    for sk in stream_keys:
        missing = [r["shard_name"] for r in results if sk not in r["streams"]]
        if missing:
            raise RuntimeError(
                f"Inconsistent MC24 stream coverage under {shards_dir}: stream {sk!r} "
                f"present in {len(results) - len(missing)}/{len(results)} shards "
                f"(missing in: {', '.join(missing[:5])})"
            )
        arr_keys = list(results[0]["streams"][sk].keys())
        streams_sorted[sk] = {
            ak: np.concatenate([r["streams"][sk][ak] for r in results])[order]
            for ak in arr_keys
        }
        ckey, direction = sk
        if direction == "merge":
            merge_diagnostics[ckey] = _summarize_merge_stream_diagnostics(streams_sorted[sk])

    return {
        "n_shards": len(results),
        "n_events": n_ev,
        "present_builds": sorted(present_builds),
        "present_stream_pairs": sorted(present_stream_pairs),
        "merge_diagnostics": merge_diagnostics,
        "event_keys": ek_sorted,
        "events": events_sorted,
        "streams": streams_sorted,
        "telemetry": telemetry,
    }


def _assert_mc24_join_alignment(
    base: Mapping[str, Any],
    other: Mapping[str, Any],
    *,
    label: str,
) -> float:
    """Assert exact 1-to-1 event alignment between two MC24 shard directories."""
    if other["n_events"] != base["n_events"] or not np.array_equal(
        other["event_keys"], base["event_keys"]
    ):
        raise RuntimeError(
            f"MC24 {label} event key mismatch! frozen_n={base['n_events']} vs {label}_n={other['n_events']}"
        )
    if not np.array_equal(other["events"]["event_id"], base["events"]["event_id"]):
        n_bad = int(np.sum(other["events"]["event_id"] != base["events"]["event_id"]))
        raise RuntimeError(f"MC24 {label} join event_id mismatch on {n_bad} events!")
    dp_mev = (
        np.abs(
            other["events"]["p_gen_GeV"].astype(np.float64)
            - base["events"]["p_gen_GeV"].astype(np.float64)
        )
        * 1000.0
    )
    max_dp_mev = float(np.max(dp_mev)) if dp_mev.size > 0 else 0.0
    if not math.isfinite(max_dp_mev) or max_dp_mev >= 1.0e-3:
        raise RuntimeError(
            f"MC24 {label} join |Delta p_gen| >= 1e-3 MeV! max |Delta p_gen| = {max_dp_mev:.6g} MeV"
        )
    if not np.array_equal(other["events"]["q_true"], base["events"]["q_true"]):
        raise RuntimeError(f"MC24 {label} join q_true mismatch!")
    return max_dp_mev


def _analyze_mc24_muon(
    *,
    frozen_dir: Path,
    refresh_dir: Path | None,
    workers: int,
    n_boot_iqr: int,
    n_boot_gauss: int,
    seed: int,
) -> dict[str, Any]:
    """Join frozen Stage 15 MC24 muon shards with Stage 16 KF-fix refresh shards and analyze."""
    rng = np.random.default_rng(seed)
    frozen = _load_mc24_mu_dir(frozen_dir, workers=workers)
    events = frozen["events"]
    streams = dict(frozen["streams"])
    refreshed_builds: list[int] = []

    if refresh_dir is not None:
        refresh = _load_mc24_mu_dir(refresh_dir, workers=workers)
        _assert_mc24_join_alignment(frozen, refresh, label="refresh")
        refreshed_builds = list(refresh["present_builds"])
        for sk, s_arrs in refresh["streams"].items():
            streams[sk] = s_arrs

    edges = list(MC24_MU_BIN_EDGES_GEV)
    p_gen = events["p_gen_GeV"].astype(np.float64, copy=False)
    q_true = events["q_true"].astype(np.int8, copy=False)

    curves_out: dict[str, Any] = {}
    for ckey in EMPIRICAL_CURVES_5:
        by_dir: dict[str, Any] = {}
        for direction in ("bwd", "fwd"):
            st = streams.get((ckey, direction))
            if st is None:
                continue
            by_sel: dict[str, Any] = {}
            for sel_name, pfx in (("prl2412_matched", "prl"), ("good95_matched", "g95")):
                pass_m = st[f"{pfx}_pass"]
                q_r = st[f"{pfx}_q"]
                p0 = st[f"{pfx}_p0"].astype(np.float64, copy=False)
                pts: list[dict[str, Any]] = []
                for b_i in range(len(edges) - 1):
                    lo, hi = edges[b_i], edges[b_i + 1]
                    b_mask = (p_gen >= lo) & (p_gen < hi if b_i < len(edges) - 2 else p_gen <= hi)
                    m = b_mask & pass_m
                    n_sel = int(np.sum(m))
                    qt_m = q_true[m]
                    qr_m = q_r[m]
                    pg_m = p_gen[m]
                    p0_m = p0[m]
                    res, fin_m = compute_signed_qop_residual_from_qp(qt_m, pg_m, qr_m, p0_m)
                    pts.append(
                        evaluate_point_metrics(
                            bin_key=_bin_key(lo, hi),
                            p_lo_gev=lo,
                            p_hi_gev=hi,
                            p_center_default=math.sqrt(lo * hi),
                            n_selected=n_sel,
                            q_true=qt_m,
                            q_reco=qr_m,
                            p_ref_gev=pg_m,
                            residuals=res,
                            finite_qop_mask=fin_m,
                            species="muon",
                            n_boot_iqr=n_boot_iqr,
                            n_boot_gauss=n_boot_gauss,
                            rng=rng,
                        )
                    )
                by_sel[sel_name] = {"points": pts}
            by_dir[direction] = {"by_selection": by_sel}
        if by_dir:
            curves_out[ckey] = {"by_direction": by_dir}

    # Same-event paired ratios across all 5 curves
    pair_defs = (
        ("master_3st_over_s16_unrot_3st", "master_3st", "s16_unrot_3st"),
        ("master_3st_over_s16_rot_3st", "master_3st", "s16_rot_3st"),
        ("s16_unrot_3st_over_s16_rot_3st", "s16_unrot_3st", "s16_rot_3st"),
        ("s16_unrot_4st_over_s16_rot_4st", "s16_unrot_4st", "s16_rot_4st"),
        ("s16_rot_3st_over_s16_rot_4st", "s16_rot_3st", "s16_rot_4st"),
        ("s16_unrot_3st_over_s16_unrot_4st", "s16_unrot_3st", "s16_unrot_4st"),
    )
    paired_ratios: dict[str, Any] = {"bwd": {}, "fwd": {}}
    for direction in ("bwd", "fwd"):
        for sel_name, pfx in (("prl2412_matched", "prl"), ("good95_matched", "g95")):
            paired_ratios[direction][sel_name] = {}
            for rkey, c_num, c_den in pair_defs:
                s_n = streams.get((c_num, direction))
                s_d = streams.get((c_den, direction))
                if s_n is None or s_d is None:
                    continue
                r_pts = []
                for b_i in range(len(edges) - 1):
                    lo, hi = edges[b_i], edges[b_i + 1]
                    b_mask = (p_gen >= lo) & (p_gen < hi if b_i < len(edges) - 2 else p_gen <= hi)
                    both_p = p_gen[b_mask & s_n[f"{pfx}_pass"] & s_d[f"{pfx}_pass"]]
                    p_ctr = float(np.mean(both_p)) if both_p.size > 0 else math.sqrt(lo * hi)
                    r_pts.append(
                        compute_paired_misid_ratio(
                            q_true,
                            s_n[f"{pfx}_pass"],
                            s_n[f"{pfx}_q"],
                            s_d[f"{pfx}_pass"],
                            s_d[f"{pfx}_q"],
                            b_mask,
                            bin_key=_bin_key(lo, hi),
                            p_lo_gev=lo,
                            p_hi_gev=hi,
                            p_center_gev=p_ctr,
                        )
                    )
                paired_ratios[direction][sel_name][rkey] = r_pts

    theory = build_normalized_theory_payload(p_min_gev=10.0, p_max_gev=4500.0, p_grid_14pt=ENERGIES_14PT_GEV)
    return {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": "mc24_muon",
        "species": "muon",
        "primary_direction": "bwd",
        "primary_selection": "prl2412_matched",
        "truth_p_label": "p_gen (pre-FASERnu W)",
        "has_4st_empirical": True,
        "bin_edges_GeV": edges,
        "is_discrete_gun": False,
        "theory": theory,
        "curves": curves_out,
        "paired_ratios": paired_ratios,
        "metadata": {
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "hostname": socket.gethostname(),
            "frozen_dir": str(frozen_dir),
            "refresh_dir": str(refresh_dir) if refresh_dir is not None else None,
            "refreshed_builds": refreshed_builds,
            "n_shards_frozen": frozen["n_shards"],
            "n_events_total": frozen["n_events"],
            "n_duplicate_keys": 0,
            "n_summary_mismatches": 0,
            "n_boot_iqr": n_boot_iqr,
            "n_boot_gauss": n_boot_gauss,
            "seed": seed,
        },
    }


def _analyze_mc24_muon_eloss(
    *,
    frozen_dir: Path,
    refresh_dir: Path | None,
    merge_dir: Path | None,
    workers: int,
    n_boot_iqr: int,
    n_boot_gauss: int,
    seed: int,
) -> dict[str, Any]:
    """3-source join (frozen + refresh + merge) analyzed on Stage 11 Task 4 eloss-corrected p_corr."""
    rng = np.random.default_rng(seed)
    frozen = _load_mc24_mu_dir(frozen_dir, workers=workers)
    events = frozen["events"]
    streams = dict(frozen["streams"])
    refreshed_builds: list[int] = []
    merge_builds: list[int] = []
    merge_diagnostics: dict[str, Any] = dict(frozen.get("merge_diagnostics") or {})
    n_shards_refresh = 0
    n_shards_merge = 0

    if refresh_dir is not None:
        refresh = _load_mc24_mu_dir(refresh_dir, workers=workers)
        _assert_mc24_join_alignment(frozen, refresh, label="refresh")
        refreshed_builds = list(refresh["present_builds"])
        n_shards_refresh = int(refresh["n_shards"])
        for sk, s_arrs in refresh["streams"].items():
            streams[sk] = s_arrs
        for ck, mdiag in (refresh.get("merge_diagnostics") or {}).items():
            merge_diagnostics[ck] = mdiag

    if merge_dir is not None:
        merged = _load_mc24_mu_dir(merge_dir, workers=workers)
        _assert_mc24_join_alignment(frozen, merged, label="merge")
        merge_builds = list(merged["present_builds"])
        n_shards_merge = int(merged["n_shards"])
        for sk, s_arrs in merged["streams"].items():
            streams[sk] = s_arrs
        for ck, mdiag in (merged.get("merge_diagnostics") or {}).items():
            merge_diagnostics[ck] = mdiag

    available_directions = [
        d for d in ("bwd", "fwd", "merge") if any((ck, d) in streams for ck in EMPIRICAL_CURVES_5)
    ]
    if not available_directions:
        raise RuntimeError("No valid MC24 muon streams found for mc24_muon_eloss!")
    primary_direction = "merge" if "merge" in available_directions else available_directions[0]

    edges = list(MC24_MU_BIN_EDGES_GEV)
    min_p_corr = float(edges[0])  # 10.0 GeV — NEVER floor!
    p_gen = events["p_gen_GeV"].astype(np.float64, copy=False)
    q_true = events["q_true"].astype(np.int8, copy=False)
    p_corr_s1 = np.asarray(compute_mc24_muon_p_corr_gev(p_gen, "upstream_S1"), dtype=np.float64)
    p_corr_ift = np.asarray(compute_mc24_muon_p_corr_gev(p_gen, "upstream_IFT"), dtype=np.float64)

    valid_p_gen = np.isfinite(p_gen) & (p_gen > 0.0)
    n_dropped_s1 = int(np.sum(valid_p_gen & ((~np.isfinite(p_corr_s1)) | (p_corr_s1 < min_p_corr))))
    n_dropped_ift = int(np.sum(valid_p_gen & ((~np.isfinite(p_corr_ift)) | (p_corr_ift < min_p_corr))))

    curves_out: dict[str, Any] = {}
    for ckey in EMPIRICAL_CURVES_5:
        is_4st = bool(MC24_MU_CURVE_SPECS[ckey]["req_st0"])
        p_ref = p_corr_ift if is_4st else p_corr_s1
        p_ref_ok = np.isfinite(p_ref) & (p_ref >= min_p_corr)
        by_dir: dict[str, Any] = {}
        for direction in available_directions:
            st = streams.get((ckey, direction))
            if st is None:
                continue
            by_sel: dict[str, Any] = {}
            for sel_name, pfx in (("prl2412_matched", "prl"), ("good95_matched", "g95")):
                pass_m = st[f"{pfx}_pass"]
                q_r = st[f"{pfx}_q"]
                p0 = st[f"{pfx}_p0"].astype(np.float64, copy=False)
                pts: list[dict[str, Any]] = []
                for b_i in range(len(edges) - 1):
                    lo, hi = edges[b_i], edges[b_i + 1]
                    b_mask = p_ref_ok & (p_ref >= lo) & (p_ref < hi if b_i < len(edges) - 2 else p_ref <= hi)
                    m = b_mask & pass_m
                    n_sel = int(np.sum(m))
                    qt_m = q_true[m]
                    qr_m = q_r[m]
                    pr_m = p_ref[m]
                    p0_m = p0[m]
                    res, fin_m = compute_signed_qop_residual_from_qp(qt_m, pr_m, qr_m, p0_m)
                    pts.append(
                        evaluate_point_metrics(
                            bin_key=_bin_key(lo, hi),
                            p_lo_gev=lo,
                            p_hi_gev=hi,
                            p_center_default=math.sqrt(lo * hi),
                            n_selected=n_sel,
                            q_true=qt_m,
                            q_reco=qr_m,
                            p_ref_gev=pr_m,
                            residuals=res,
                            finite_qop_mask=fin_m,
                            species="muon",
                            n_boot_iqr=n_boot_iqr,
                            n_boot_gauss=n_boot_gauss,
                            rng=rng,
                        )
                    )
                by_sel[sel_name] = {"points": pts}
            by_dir[direction] = {"by_selection": by_sel}
        if by_dir:
            curves_out[ckey] = {"by_direction": by_dir}

    # Same-event paired ratios:
    #   within-3ST -> p_corr_S1, within-4ST -> p_corr_IFT, cross-topology (3ST/4ST) -> p_corr_S1 (#705 §3.4 / #712)
    pair_defs = (
        ("master_3st_over_s16_unrot_3st", "master_3st", "s16_unrot_3st", "upstream_S1"),
        ("master_3st_over_s16_rot_3st", "master_3st", "s16_rot_3st", "upstream_S1"),
        ("s16_unrot_3st_over_s16_rot_3st", "s16_unrot_3st", "s16_rot_3st", "upstream_S1"),
        ("s16_unrot_4st_over_s16_rot_4st", "s16_unrot_4st", "s16_rot_4st", "upstream_IFT"),
        ("s16_rot_3st_over_s16_rot_4st", "s16_rot_3st", "s16_rot_4st", "upstream_S1"),
        ("s16_unrot_3st_over_s16_unrot_4st", "s16_unrot_3st", "s16_unrot_4st", "upstream_S1"),
    )
    paired_ratios: dict[str, Any] = {d: {} for d in available_directions}
    for direction in available_directions:
        for sel_name, pfx in (("prl2412_matched", "prl"), ("good95_matched", "g95")):
            paired_ratios[direction][sel_name] = {}
            for rkey, c_num, c_den, pair_surface in pair_defs:
                s_n = streams.get((c_num, direction))
                s_d = streams.get((c_den, direction))
                if s_n is None or s_d is None:
                    continue
                p_pair = p_corr_ift if pair_surface == "upstream_IFT" else p_corr_s1
                p_pair_ok = np.isfinite(p_pair) & (p_pair >= min_p_corr)
                r_pts = []
                for b_i in range(len(edges) - 1):
                    lo, hi = edges[b_i], edges[b_i + 1]
                    b_mask = p_pair_ok & (p_pair >= lo) & (p_pair < hi if b_i < len(edges) - 2 else p_pair <= hi)
                    both_p = p_pair[b_mask & s_n[f"{pfx}_pass"] & s_d[f"{pfx}_pass"]]
                    p_ctr = float(np.mean(both_p)) if both_p.size > 0 else math.sqrt(lo * hi)
                    r_pts.append(
                        compute_paired_misid_ratio(
                            q_true,
                            s_n[f"{pfx}_pass"],
                            s_n[f"{pfx}_q"],
                            s_d[f"{pfx}_pass"],
                            s_d[f"{pfx}_q"],
                            b_mask,
                            bin_key=_bin_key(lo, hi),
                            p_lo_gev=lo,
                            p_hi_gev=hi,
                            p_center_gev=p_ctr,
                        )
                    )
                paired_ratios[direction][sel_name][rkey] = r_pts

    theory = build_normalized_theory_payload(p_min_gev=10.0, p_max_gev=4500.0, p_grid_14pt=ENERGIES_14PT_GEV)
    eloss_model_meta: dict[str, Any] = {
        "name": "stage11_task04_fermi_plateau_screened_radiative_median",
        "formula": "dE_med(E) = c0 + c1 * ln(16 * E / (E + E_F)) + c2 * E^2 / (E + E_s)",
        "surfaces": {
            "3st": "upstream_S1",
            "4st": "upstream_IFT",
            "paired_cross_topology": "upstream_S1",
        },
        "params": MC24_ELOSS_FIT_PARAMS,
        "min_p_corr_GeV": min_p_corr,
        "low_p_policy": "drop_p_corr_lt_10GeV_never_floor",
        "n_dropped_p_corr_lt_10_s1": n_dropped_s1,
        "n_dropped_p_corr_lt_10_ift": n_dropped_ift,
    }

    return {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": "mc24_muon_eloss",
        "species": "muon",
        "primary_direction": primary_direction,
        "available_directions": available_directions,
        "primary_selection": "prl2412_matched",
        "truth_p_label": MC24_ELOSS_TRUTH_P_LABEL,
        "has_4st_empirical": True,
        "bin_edges_GeV": edges,
        "is_discrete_gun": False,
        "theory": theory,
        "curves": curves_out,
        "paired_ratios": paired_ratios,
        "metadata": {
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "hostname": socket.gethostname(),
            "frozen_dir": str(frozen_dir),
            "refresh_dir": str(refresh_dir) if refresh_dir is not None else None,
            "merge_dir": str(merge_dir) if merge_dir is not None else None,
            "refreshed_builds": refreshed_builds,
            "merge_builds": merge_builds,
            "n_shards_frozen": frozen["n_shards"],
            "n_shards_refresh": n_shards_refresh,
            "n_shards_merge": n_shards_merge,
            "n_events_total": frozen["n_events"],
            "n_duplicate_keys": 0,
            "n_summary_mismatches": 0,
            "n_boot_iqr": n_boot_iqr,
            "n_boot_gauss": n_boot_gauss,
            "seed": seed,
            "eloss_model": eloss_model_meta,
            "merge_diagnostics": merge_diagnostics,
        },
    }


# ---------------------------------------------------------------------------
# 3. Official Electron Ingestion (`official_e_compact.root`, Multi-Particle Truth)
# ---------------------------------------------------------------------------


def _map_tracks_to_truth_rows(
    truth: Mapping[str, np.ndarray],
    tracks: Mapping[str, np.ndarray],
) -> np.ndarray:
    """Map every reco track in `official_e_tracks` to its matching `official_e_truth` row (-1 if unmatched).

    Matches on exact `(event_row, track_truth_bc == truth.barcode)` with `barcode > 0`.
    NEVER requires `long_tracks == 1`.
    """
    n_t = int(tracks["event_row"].size)
    out = np.full(n_t, -1, dtype=np.int32)
    n_truth = int(truth["event_row"].size)
    if n_t == 0 or n_truth == 0:
        return out

    t_ev = truth["event_row"].astype(np.int64, copy=False)
    t_bc = truth["barcode"].astype(np.int64, copy=False)
    valid_t = t_bc > 0
    if not np.any(valid_t):
        return out

    # Pack (event_row, barcode) into unique int64 composite keys for O(N log N) exact lookup
    t_rows = np.flatnonzero(valid_t).astype(np.int32)
    t_keys = (t_ev[valid_t] << 32) | (t_bc[valid_t] & 0xFFFFFFFF)
    order = np.argsort(t_keys)
    t_keys_s = t_keys[order]
    t_rows_s = t_rows[order]

    tr_ev = tracks["event_row"].astype(np.int64, copy=False)
    tr_bc = tracks["track_truth_bc"].astype(np.int64, copy=False)
    tr_valid = tr_bc > 0
    if not np.any(tr_valid):
        return out

    tr_idx = np.flatnonzero(tr_valid)
    tr_keys = (tr_ev[tr_idx] << 32) | (tr_bc[tr_idx] & 0xFFFFFFFF)
    pos = np.searchsorted(t_keys_s, tr_keys)
    in_b = pos < t_keys_s.size
    hit = np.zeros(tr_idx.size, dtype=np.bool_)
    hit[in_b] = t_keys_s[pos[in_b]] == tr_keys[in_b]
    if np.any(hit):
        out[tr_idx[hit]] = t_rows_s[pos[hit]]
    return out


def _read_official_e_shard(shard_dir_str: str) -> dict[str, Any]:
    sdir = Path(shard_dir_str)
    sum_path = sdir / "summary.json"
    root_path = sdir / "official_e_compact.root"
    if not sum_path.is_file() or not root_path.is_file():
        raise FileNotFoundError(f"Incomplete official_e shard {sdir}")

    summary = json.loads(sum_path.read_text(encoding="utf-8"))
    if "status" in summary and summary["status"] != "ok":
        raise RuntimeError(f"Non-ok shard status in {sum_path}: {summary['status']}")

    with uproot.open(root_path) as rf:
        ev_tree = rf["official_e_events"]
        th_tree = rf["official_e_truth"]
        tr_tree = rf["official_e_tracks"]
        events = ev_tree.arrays(list(OFFICIAL_E_EVENT_BRANCHES), library="np")
        truth = th_tree.arrays(list(OFFICIAL_E_TRUTH_BRANCHES), library="np")
        tracks = tr_tree.arrays(list(OFFICIAL_E_TRACK_BRANCHES), library="np")

    n_ev = int(events["source_entry"].size)
    n_truth = int(truth["event_row"].size)
    n_tr = int(tracks["event_row"].size)
    mismatches: list[str] = []

    if "n_events" in summary and int(summary["n_events"]) != n_ev:
        mismatches.append(f"{sdir.name}: n_events summary={summary['n_events']} vs root={n_ev}")
    if "n_primary_e_total" in summary and int(summary["n_primary_e_total"]) != n_truth:
        mismatches.append(f"{sdir.name}: n_primary_e_total summary={summary['n_primary_e_total']} vs root={n_truth}")
    if n_truth > 0:
        in_dv_b = truth["in_dv"].astype(np.int8, copy=False) == 1
        iso_05 = in_dv_b & (truth["dr_partner_s1_mm"].astype(np.float64, copy=False) > 0.5)
        if "n_primary_e_in_dv" in summary and int(summary["n_primary_e_in_dv"]) != int(np.sum(in_dv_b)):
            mismatches.append(f"{sdir.name}: n_primary_e_in_dv mismatch")
        if "n_primary_e_isolated_05mm" in summary and int(summary["n_primary_e_isolated_05mm"]) != int(np.sum(iso_05)):
            mismatches.append(f"{sdir.name}: n_primary_e_isolated_05mm mismatch")
        th_ev = truth["event_row"].astype(np.int32, copy=False)
        if not np.array_equal(events["source_entry"][th_ev], truth["source_entry"]):
            mismatches.append(f"{sdir.name}: official_e_truth source_entry != events[event_row]")

    if n_tr > 0:
        tr_ev = tracks["event_row"].astype(np.int32, copy=False)
        if not np.array_equal(events["source_entry"][tr_ev], tracks["source_entry"]):
            mismatches.append(f"{sdir.name}: official_e_tracks source_entry != events[event_row]")

    # Map every reco track to its exact primary truth e+/- row
    tr_to_truth = _map_tracks_to_truth_rows(truth, tracks)

    # Compute Good95 + purity >= float32(0.70) flags on tracks
    if n_tr > 0:
        chi2 = tracks["chi2"].astype(np.float64, copy=False)
        ndof = tracks["ndof"].astype(np.int32, copy=False)
        n_meas = tracks["n_meas"].astype(np.int32, copy=False)
        n_layers = tracks["n_layers"].astype(np.int32, copy=False)
        in_st1 = tracks["in_st1"].astype(np.int32, copy=False)
        in_st2 = tracks["in_st2"].astype(np.int32, copy=False)
        in_st3 = tracks["in_st3"].astype(np.int32, copy=False)
        r_max = tracks["r_max_mm"].astype(np.float64, copy=False)
        t_ratio = tracks["truth_hit_ratio"].astype(np.float32, copy=False)
        lt = tracks["long_tracks"].astype(np.int32, copy=False)
        t_idx = tracks["track_idx"].astype(np.int32, copy=False)
        q_reco = tracks["q_reco"].astype(np.int8, copy=False)
        p0 = tracks["p0_GeV"].astype(np.float32, copy=False)
        b_arr = tracks["build_id"].astype(np.int8, copy=False)
        c_arr = tracks["col_id"].astype(np.int8, copy=False)

        with np.errstate(divide="ignore", invalid="ignore"):
            chi2_ndof = np.where(ndof > 0, chi2 / ndof, np.inf)
        st123 = (in_st1 > 0) & (in_st2 > 0) & (in_st3 > 0)
        good95 = (
            (ndof > 0)
            & np.isfinite(chi2)
            & (chi2_ndof < 25.0)
            & (n_layers >= 7)
            & (n_meas >= 12)
            & np.isfinite(r_max)
            & (r_max >= 0.0)
            & (r_max < 95.0)
            & st123
        )
        pur_ok = (t_ratio < np.float32(0.0)) | (t_ratio >= np.float32(0.70))
        matched_ok = (tr_to_truth >= 0) & pur_ok
        mdc4 = (in_st1 >= 4) & (in_st2 >= 4) & (in_st3 >= 4)
        single_trk = lt == 1
    else:
        chi2_ndof = np.empty(0, dtype=np.float64)
        n_meas = np.empty(0, dtype=np.int32)
        t_idx = np.empty(0, dtype=np.int32)
        q_reco = np.empty(0, dtype=np.int8)
        p0 = np.empty(0, dtype=np.float32)
        b_arr = np.empty(0, dtype=np.int8)
        c_arr = np.empty(0, dtype=np.int8)
        good95 = np.empty(0, dtype=np.bool_)
        matched_ok = np.empty(0, dtype=np.bool_)
        mdc4 = np.empty(0, dtype=np.bool_)
        single_trk = np.empty(0, dtype=np.bool_)

    # Check per-stream counts in summary.json if present (dict or list layouts)
    stream_entries: list[tuple[int, int, Mapping[str, Any]]] = []
    for ck in ("streams", "by_stream", "per_stream"):
        node = summary.get(ck)
        if isinstance(node, list):
            for rec in node:
                if isinstance(rec, Mapping) and "build_id" in rec and "col_id" in rec:
                    stream_entries.append((int(rec["build_id"]), int(rec["col_id"]), rec))
            break
        if isinstance(node, Mapping):
            for rec in node.values():
                if isinstance(rec, Mapping) and "build_id" in rec and "col_id" in rec:
                    stream_entries.append((int(rec["build_id"]), int(rec["col_id"]), rec))
            break
    if stream_entries:
        qt_truth = truth["q_true"].astype(np.int8, copy=False)
        qt_trk = (
            np.where(tr_to_truth >= 0, qt_truth[np.maximum(tr_to_truth, 0)], np.int8(0))
            if (n_tr > 0 and n_truth > 0)
            else np.zeros(n_tr, dtype=np.int8)
        )
        valid_q_trk = np.isin(q_reco, (-1, 1)) & np.isin(qt_trk, (-1, 1))
        for b_id, c_id, srec in stream_entries:
            m = (b_arr == b_id) & (c_arr == c_id)
            if "n_tracks_total" in srec and int(srec["n_tracks_total"]) != int(np.sum(m)):
                mismatches.append(f"{sdir.name} (b={b_id},c={c_id}): n_tracks_total mismatch")
            if "n_events_with_tracks" in srec:
                n_ev_w = int(np.unique(tracks["event_row"][m]).size) if np.any(m) else 0
                if int(srec["n_events_with_tracks"]) != n_ev_w:
                    mismatches.append(f"{sdir.name} (b={b_id},c={c_id}): n_events_with_tracks mismatch")
            m_g95m = m & good95 & matched_ok & valid_q_trk
            if "n_good95_matched" in srec and int(srec["n_good95_matched"]) != int(np.sum(m_g95m)):
                mismatches.append(f"{sdir.name} (b={b_id},c={c_id}): n_good95_matched mismatch")
            if "n_good95_flip" in srec and int(srec["n_good95_flip"]) != int(np.sum(m_g95m & (q_reco != qt_trk))):
                mismatches.append(f"{sdir.name} (b={b_id},c={c_id}): n_good95_flip mismatch")

    # Pack best matched Good95 track per primary truth e+/- row for each (curve, direction)
    streams: dict[tuple[str, str], dict[str, np.ndarray]] = {}
    for ckey, spec in OFFICIAL_E_CURVE_SPECS.items():
        b_id = int(spec["build_id"])
        for direction in ("bwd", "fwd"):
            c_id = int(spec["col_by_dir"][direction])
            m_elig = (b_arr == b_id) & (c_arr == c_id) & good95 & matched_ok
            best = _select_best_track_per_entity(n_truth, tr_to_truth, n_meas, chi2_ndof, t_idx, m_elig)
            has_best = best >= 0
            b_q = np.zeros(n_truth, dtype=np.int8)
            b_p0 = np.full(n_truth, np.nan, dtype=np.float32)
            b_single = np.zeros(n_truth, dtype=np.bool_)
            b_mdc4 = np.zeros(n_truth, dtype=np.bool_)
            if np.any(has_best):
                ti = best[has_best]
                b_q[has_best] = q_reco[ti]
                b_p0[has_best] = p0[ti]
                b_single[has_best] = single_trk[ti]
                b_mdc4[has_best] = mdc4[ti]
            streams[(ckey, direction)] = {
                "pass": has_best,
                "q_reco": b_q,
                "p0_GeV": b_p0,
                "single_track": b_single,
                "mdc4": b_mdc4,
            }

    return {
        "shard_name": sdir.name,
        "n_events": n_ev,
        "n_truth": n_truth,
        "mismatches": mismatches,
        "telemetry": _extract_telemetry(summary, sdir.name),
        "event_keys_raw": {
            "dataset_id": events["dataset_id"],
            "file_id": events["file_id"],
            "source_entry": events["source_entry"],
        },
        "truth": {
            "q_true": truth["q_true"],
            "in_dv": truth["in_dv"],
            "p_gen_GeV": truth["p_gen_GeV"],
            "dr_partner_s1_mm": truth["dr_partner_s1_mm"],
        },
        "streams": streams,
    }


def _analyze_official_electron(
    *,
    dataset_id: str,
    shards_dir: Path,
    canary_4st_dir: Path | None,
    workers: int,
    n_boot_iqr: int,
    n_boot_gauss: int,
    seed: int,
) -> dict[str, Any]:
    """Analyze `official_mc24_electron` (FORESEE) or `official_mc22_100020_electron` (MDC)."""
    rng = np.random.default_rng(seed)
    shard_dirs = discover_shards(shards_dir, "official_e_compact.root")
    if not shard_dirs:
        raise RuntimeError(f"No official_e shards found under {shards_dir}")

    shard_strs = [str(p) for p in shard_dirs]
    n_workers = max(1, min(int(workers), len(shard_strs)))
    if n_workers == 1:
        results = [_read_official_e_shard(s) for s in shard_strs]
    else:
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=n_workers, mp_context=ctx) as ex:
            results = list(ex.map(_read_official_e_shard, shard_strs))

    mismatches: list[str] = []
    telemetry: list[dict[str, Any]] = []
    for r in results:
        mismatches.extend(r["mismatches"])
        telemetry.append(r["telemetry"])
    if mismatches:
        raise RuntimeError(f"Official-e shard summary closure failed ({len(mismatches)}): {'; '.join(mismatches[:5])}")

    # Verify zero duplicate event keys across all shards
    ds_all = np.concatenate([r["event_keys_raw"]["dataset_id"] for r in results])
    fi_all = np.concatenate([r["event_keys_raw"]["file_id"] for r in results])
    se_all = np.concatenate([r["event_keys_raw"]["source_entry"] for r in results])
    n_events = int(se_all.size)
    if n_events > 0:
        kdt = np.dtype([("ds", np.int32), ("fi", np.int32), ("se", np.int32)])
        ek = np.empty(n_events, dtype=kdt)
        ek["ds"] = ds_all.astype(np.int32, copy=False)
        ek["fi"] = fi_all.astype(np.int32, copy=False)
        ek["se"] = se_all.astype(np.int32, copy=False)
        n_dups = n_events - int(np.unique(ek).size)
        if n_dups != 0:
            raise RuntimeError(f"Detected {n_dups} duplicate event keys in {shards_dir}!")

    truth_keys = list(results[0]["truth"].keys())
    truth = {k: np.concatenate([r["truth"][k] for r in results]) for k in truth_keys}
    n_truth = int(truth["p_gen_GeV"].size)

    streams: dict[tuple[str, str], dict[str, np.ndarray]] = {}
    for ckey in EMPIRICAL_CURVES_3ST:
        for direction in ("bwd", "fwd"):
            sk = (ckey, direction)
            akeys = list(results[0]["streams"][sk].keys())
            streams[sk] = {ak: np.concatenate([r["streams"][sk][ak] for r in results]) for ak in akeys}

    p_gen = truth["p_gen_GeV"].astype(np.float64, copy=False)
    q_true = truth["q_true"].astype(np.int8, copy=False)
    in_dv = truth["in_dv"].astype(np.int8, copy=False) == 1
    dr_s1 = truth["dr_partner_s1_mm"].astype(np.float64, copy=False)

    is_mc24 = dataset_id == "official_mc24_electron"
    edges = list(MC24_E_BIN_EDGES_GEV if is_mc24 else MC22_E_BIN_EDGES_GEV)
    primary_sel = "dv_isolated_good95_matched" if is_mc24 else "good95_matched"
    truth_p_label = "p_gen (DV e+/e-)" if is_mc24 else "p_gen (MC22 single e+/-)"

    def _sel_mask(st: Mapping[str, np.ndarray], sname: str) -> np.ndarray:
        base = st["pass"]
        if is_mc24:
            if sname == "dv_isolated_good95_matched":
                return base & in_dv & (dr_s1 > 0.5)
            if sname == "dr_02mm":
                return base & in_dv & (dr_s1 > 0.2)
            if sname == "dv_inclusive":
                return base & in_dv
        else:
            if sname == "good95_matched":
                return base
            if sname == "single_track_good95":
                return base & st["single_track"]
            if sname == "mdc_4hits_per_st":
                return base & st["mdc4"]
        raise ValueError(f"Unknown electron selection {sname!r}")

    sel_list = (
        ("dv_isolated_good95_matched", "dr_02mm", "dv_inclusive")
        if is_mc24
        else ("good95_matched", "single_track_good95", "mdc_4hits_per_st")
    )

    curves_out: dict[str, Any] = {}
    for ckey in EMPIRICAL_CURVES_3ST:
        by_dir: dict[str, Any] = {}
        for direction in ("bwd", "fwd"):
            st = streams[(ckey, direction)]
            q_r = st["q_reco"]
            p0 = st["p0_GeV"].astype(np.float64, copy=False)
            by_sel: dict[str, Any] = {}
            for sel_name in sel_list:
                pass_m = _sel_mask(st, sel_name)
                pts: list[dict[str, Any]] = []
                for b_i in range(len(edges) - 1):
                    lo, hi = edges[b_i], edges[b_i + 1]
                    b_mask = (p_gen >= lo) & (p_gen < hi if b_i < len(edges) - 2 else p_gen <= hi)
                    m = b_mask & pass_m
                    n_sel = int(np.sum(m))
                    qt_m = q_true[m]
                    qr_m = q_r[m]
                    pg_m = p_gen[m]
                    p0_m = p0[m]
                    res, fin_m = compute_signed_qop_residual_from_qp(qt_m, pg_m, qr_m, p0_m)
                    pts.append(
                        evaluate_point_metrics(
                            bin_key=_bin_key(lo, hi),
                            p_lo_gev=lo,
                            p_hi_gev=hi,
                            p_center_default=math.sqrt(lo * hi),
                            n_selected=n_sel,
                            q_true=qt_m,
                            q_reco=qr_m,
                            p_ref_gev=pg_m,
                            residuals=res,
                            finite_qop_mask=fin_m,
                            species="electron",
                            n_boot_iqr=n_boot_iqr,
                            n_boot_gauss=n_boot_gauss,
                            rng=rng,
                        )
                    )
                by_sel[sel_name] = {"points": pts}
            by_dir[direction] = {"by_selection": by_sel}
        curves_out[ckey] = {"by_direction": by_dir}

    # Same-particle paired ratios across the 3 empirical 3ST builds
    pair_defs = (
        ("master_3st_over_s16_unrot_3st", "master_3st", "s16_unrot_3st"),
        ("master_3st_over_s16_rot_3st", "master_3st", "s16_rot_3st"),
        ("s16_unrot_3st_over_s16_rot_3st", "s16_unrot_3st", "s16_rot_3st"),
    )
    paired_ratios: dict[str, Any] = {"bwd": {}, "fwd": {}}
    for direction in ("bwd", "fwd"):
        paired_ratios[direction][primary_sel] = {}
        for rkey, c_num, c_den in pair_defs:
            s_n = streams[(c_num, direction)]
            s_d = streams[(c_den, direction)]
            pn = _sel_mask(s_n, primary_sel)
            pd = _sel_mask(s_d, primary_sel)
            r_pts = []
            for b_i in range(len(edges) - 1):
                lo, hi = edges[b_i], edges[b_i + 1]
                b_mask = (p_gen >= lo) & (p_gen < hi if b_i < len(edges) - 2 else p_gen <= hi)
                both_p = p_gen[b_mask & pn & pd]
                p_ctr = float(np.mean(both_p)) if both_p.size > 0 else math.sqrt(lo * hi)
                r_pts.append(
                    compute_paired_misid_ratio(
                        q_true,
                        pn,
                        s_n["q_reco"],
                        pd,
                        s_d["q_reco"],
                        b_mask,
                        bin_key=_bin_key(lo, hi),
                        p_lo_gev=lo,
                        p_hi_gev=hi,
                        p_center_gev=p_ctr,
                    )
                )
            paired_ratios[direction][primary_sel][rkey] = r_pts

    canary_note = _evaluate_gun_4st_pb_canary(canary_4st_dir, workers=workers)
    theory = build_normalized_theory_payload(
        p_min_gev=10.0,
        p_max_gev=max(edges),
        p_grid_14pt=ENERGIES_14PT_GEV,
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": dataset_id,
        "species": "electron",
        "primary_direction": "bwd",
        "primary_selection": primary_sel,
        "truth_p_label": truth_p_label,
        "has_4st_empirical": False,
        "canary_4st_pb_note": canary_note,
        "bin_edges_GeV": edges,
        "is_discrete_gun": False,
        "theory": theory,
        "curves": curves_out,
        "paired_ratios": paired_ratios,
        "metadata": {
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "hostname": socket.gethostname(),
            "shards_dir": str(shards_dir),
            "n_shards": len(results),
            "n_events_total": n_events,
            "n_primary_e_total": n_truth,
            "n_duplicate_keys": 0,
            "n_summary_mismatches": 0,
            "n_boot_iqr": n_boot_iqr,
            "n_boot_gauss": n_boot_gauss,
            "seed": seed,
        },
    }


# ---------------------------------------------------------------------------
# CLI Orchestration
# ---------------------------------------------------------------------------


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Unified Stage 16 Matrix Analyzer (5 datasets x IQR68 + Gaussian sigma + Charge Mis-ID)."
    )
    ap.add_argument(
        "--dataset",
        choices=list(DATASET_CHOICES) + ["all"],
        default="all",
        help="Single dataset to analyze or 'all' (default: all supplied datasets).",
    )
    ap.add_argument("--workers", type=int, default=8, help="Parallel spawn workers (default: 8).")
    ap.add_argument("--gun-mu-3st-dir", type=Path, default=None, help="Private 3ST muon gun shards directory.")
    ap.add_argument("--gun-mu-4st-dir", type=Path, default=None, help="Private 4ST muon gun shards directory.")
    ap.add_argument("--gun-e-3st-dir", type=Path, default=None, help="Private 3ST electron gun shards directory.")
    ap.add_argument(
        "--gun-e-4st-canary-dir",
        type=Path,
        default=None,
        help="Private 4ST electron Veto-Pb absorption canary shards directory.",
    )
    ap.add_argument(
        "--mc24-mu-frozen-dir",
        type=Path,
        default=None,
        help="Frozen Stage 15 MC24 muon shards directory (build_id=0 official_master + unchanged build).",
    )
    ap.add_argument(
        "--mc24-mu-refresh-dir",
        type=Path,
        default=None,
        help="Stage 16 KF-fix refresh MC24 muon shards directory.",
    )
    ap.add_argument(
        "--mc24-mu-merge-dir",
        type=Path,
        default=None,
        help="Stage 16B native merge MC24 muon shards directory (3st_merge / 4st_merge).",
    )
    ap.add_argument(
        "--include-eloss",
        action="store_true",
        help="Include `mc24_muon_eloss` when running `--dataset all` even without `--mc24-mu-merge-dir`.",
    )
    ap.add_argument("--mc24-e-dir", type=Path, default=None, help="Official MC24 FORESEE electron shards directory.")
    ap.add_argument("--mc22-e-dir", type=Path, default=None, help="Official MC22 100020 electron shards directory.")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for summary JSONs.")
    ap.add_argument("--bootstrap-iqr-reps", type=int, default=2000, help="Bootstrap reps for IQR68 (default: 2000).")
    ap.add_argument(
        "--bootstrap-gauss-reps",
        type=int,
        default=500,
        help="Bootstrap reps for Direct Gaussian fit sigma (default: 500).",
    )
    ap.add_argument("--seed", type=int, default=20260416, help="Deterministic RNG seed (default: 20260416).")
    return ap.parse_args(argv)


def run_analysis(args: argparse.Namespace) -> dict[str, Any]:
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.dataset == "all":
        include_eloss_in_all = bool(
            getattr(args, "mc24_mu_merge_dir", None) is not None or getattr(args, "include_eloss", False)
        )
        targets = [
            ds for ds in DATASET_CHOICES if ds != "mc24_muon_eloss" or include_eloss_in_all
        ]
    else:
        targets = [args.dataset]
    explicit_single = args.dataset != "all"

    dataset_summaries: dict[str, dict[str, Any]] = {}
    dataset_json_paths: dict[str, str] = {}

    for idx, ds in enumerate(targets):
        ds_seed = int(args.seed) + idx * 10007
        if ds == "private_muon":
            if args.gun_mu_3st_dir is None and args.gun_mu_4st_dir is None:
                if explicit_single:
                    raise SystemExit("--dataset private_muon requires --gun-mu-3st-dir and/or --gun-mu-4st-dir")
                continue
            summary = _analyze_gun_dataset(
                dataset_id="private_muon",
                species="muon",
                dir_3st=args.gun_mu_3st_dir,
                dir_4st=args.gun_mu_4st_dir,
                canary_4st_dir=None,
                workers=args.workers,
                n_boot_iqr=args.bootstrap_iqr_reps,
                n_boot_gauss=args.bootstrap_gauss_reps,
                seed=ds_seed,
            )
        elif ds == "private_electron":
            if args.gun_e_3st_dir is None:
                if explicit_single:
                    raise SystemExit("--dataset private_electron requires --gun-e-3st-dir")
                continue
            summary = _analyze_gun_dataset(
                dataset_id="private_electron",
                species="electron",
                dir_3st=args.gun_e_3st_dir,
                dir_4st=None,
                canary_4st_dir=args.gun_e_4st_canary_dir,
                workers=args.workers,
                n_boot_iqr=args.bootstrap_iqr_reps,
                n_boot_gauss=args.bootstrap_gauss_reps,
                seed=ds_seed,
            )
        elif ds == "mc24_muon":
            frozen_dir = args.mc24_mu_frozen_dir
            if frozen_dir is None:
                if explicit_single:
                    frozen_dir = DEFAULT_MC24_FROZEN_DIR
                elif args.mc24_mu_refresh_dir is not None:
                    frozen_dir = DEFAULT_MC24_FROZEN_DIR
                else:
                    continue
            summary = _analyze_mc24_muon(
                frozen_dir=frozen_dir,
                refresh_dir=args.mc24_mu_refresh_dir,
                workers=args.workers,
                n_boot_iqr=args.bootstrap_iqr_reps,
                n_boot_gauss=args.bootstrap_gauss_reps,
                seed=ds_seed,
            )
        elif ds == "mc24_muon_eloss":
            frozen_dir = args.mc24_mu_frozen_dir
            merge_dir = getattr(args, "mc24_mu_merge_dir", None)
            if frozen_dir is None:
                if explicit_single or args.mc24_mu_refresh_dir is not None or merge_dir is not None:
                    frozen_dir = DEFAULT_MC24_FROZEN_DIR
                else:
                    continue
            summary = _analyze_mc24_muon_eloss(
                frozen_dir=frozen_dir,
                refresh_dir=args.mc24_mu_refresh_dir,
                merge_dir=merge_dir,
                workers=args.workers,
                n_boot_iqr=args.bootstrap_iqr_reps,
                n_boot_gauss=args.bootstrap_gauss_reps,
                seed=ds_seed,
            )
        elif ds == "official_mc24_electron":
            if args.mc24_e_dir is None:
                if explicit_single:
                    raise SystemExit("--dataset official_mc24_electron requires --mc24-e-dir")
                continue
            summary = _analyze_official_electron(
                dataset_id="official_mc24_electron",
                shards_dir=args.mc24_e_dir,
                canary_4st_dir=args.gun_e_4st_canary_dir,
                workers=args.workers,
                n_boot_iqr=args.bootstrap_iqr_reps,
                n_boot_gauss=args.bootstrap_gauss_reps,
                seed=ds_seed,
            )
        elif ds == "official_mc22_100020_electron":
            if args.mc22_e_dir is None:
                if explicit_single:
                    raise SystemExit("--dataset official_mc22_100020_electron requires --mc22-e-dir")
                continue
            summary = _analyze_official_electron(
                dataset_id="official_mc22_100020_electron",
                shards_dir=args.mc22_e_dir,
                canary_4st_dir=args.gun_e_4st_canary_dir,
                workers=args.workers,
                n_boot_iqr=args.bootstrap_iqr_reps,
                n_boot_gauss=args.bootstrap_gauss_reps,
                seed=ds_seed,
            )
        else:
            raise ValueError(f"Unsupported dataset: {ds!r}")

        ds_json = out_dir / ds / "stage16_dataset_summary.json"
        atomic_write_strict_json(ds_json, summary)
        dataset_summaries[ds] = summary
        dataset_json_paths[ds] = f"{ds}/stage16_dataset_summary.json"
        print(
            f"[stage16_matrix_analyze] Wrote {ds_json} "
            f"(curves={list(summary['curves'].keys())}, events={summary['metadata'].get('n_events_total')})",
            flush=True,
        )

    if not dataset_summaries:
        raise RuntimeError("No datasets were analyzed! Provide at least one input directory flag.")

    matrix_summary: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "out_dir": ".",
        "datasets_present": list(dataset_summaries.keys()),
        "dataset_summary_paths": dataset_json_paths,
        "theory": build_normalized_theory_payload(p_min_gev=10.0, p_max_gev=5100.0, p_grid_14pt=ENERGIES_14PT_GEV),
        "integrity": {
            "n_duplicate_keys": sum(int(s["metadata"].get("n_duplicate_keys", 0)) for s in dataset_summaries.values()),
            "n_summary_mismatches": sum(
                int(s["metadata"].get("n_summary_mismatches", 0)) for s in dataset_summaries.values()
            ),
            "all_datasets_ok": True,
        },
        "datasets_overview": {
            ds: {
                "species": s["species"],
                "primary_direction": s["primary_direction"],
                "primary_selection": s["primary_selection"],
                "truth_p_label": s["truth_p_label"],
                "has_4st_empirical": s["has_4st_empirical"],
                "curves": list(s["curves"].keys()),
                "n_events_total": s["metadata"].get("n_events_total"),
                "canary_4st_pb_note": s.get("canary_4st_pb_note"),
            }
            for ds, s in dataset_summaries.items()
        },
    }
    matrix_path = out_dir / "stage16_matrix_summary.json"
    atomic_write_strict_json(matrix_path, matrix_summary)
    print(f"[stage16_matrix_analyze] Wrote unified matrix summary: {matrix_path}", flush=True)
    return matrix_summary


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    run_analysis(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
