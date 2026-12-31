#!/usr/bin/env python3
"""Vectorized Phase F / Phase F-v2 aggregator, event-by-event comparator, and English plotter.

Fixes all audit findings:
  - Runnable directly from repo root (`python3 analysis/mr523_audit/aggregate_and_plot.py --help`).
  - Fixes `qmis_hi` variable shadowing (separate global `qmis_lo/hi` and `qmis_ge1TeV_lo/hi` Wilson CIs).
  - Exact fiducial efficiency `len(matched & fiducial) / len(fiducial)` with NO clamping to 100%,
    separately reporting non-fiducial matched, duplicates (excluded from resolution/tails/qmis via
    best-purity/lowest-chi2 deduplication), high-purity secondaries, and low-purity fakes.
  - Exact 64-bit structured keys `(file_id, entry, barcode)` — ZERO 16-bit CRC32/entry wrap collisions!
  - Includes ALL directions (`fwd_`, `bwd_`, AND 4-station `merge_`), ALL groups (including P5 hadronic,
    overlay, real data), POCA validity masks & common-vertex z/x/y/chi2 shifts, and non-truncated
    `rmax_bins` (`>=95 mm` bin included).
  - Exact two-sided McNemar p-values on common paired particle/event keys.
  - Binned Poisson MLE core Gaussian fit (Cash deviance over all bins incl. zeros) with `fit_converged`.
  - Dynamic plot labels/titles (zero hardcoded numbers in `fig06`), honest `B7 vs B6` & `B8 vs B7` labels.
  - `--strict-gates` returns non-zero exit code on ANY missing shard, missing log, NaN, roundtrip failure,
    or zero-drift gate violation (including `B4_vs_B0` across `fwd`, `bwd`, `merge`, `P3`, `P4`, `P5`, `POCA`).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import sys
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np
from scipy.optimize import minimize
from scipy.stats import binomtest

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
SCRIPTS_AUDIT_DIR = REPO_ROOT / "scripts" / "mr523_audit"
for _p in (SCRIPT_DIR, SCRIPTS_AUDIT_DIR):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from phase_f_config import (  # noqa: E402
    ALL_ARMS,
    ARM_SPECS,
    PHASE_F_V1_ARMS,
    PHASE_F_V2_ARMS,
    PHASE_F_V2_PART1_ARMS,
    PHASE_F_V3_B1IFT_ARMS,
    PHASE_F_V3_CORE_ARMS,
    PHASE_F_V3_MRD_ARMS,
    PHASE_F_V4_ALIGNED_MAT_ARMS,
    VAL_RUNS_ROOT,
    atomic_write_json,
    build_ablation_shards,
    build_b1_ift_shards,
    build_pilot_shards,
    build_suite_shards,
    is_rotatable_roundtrip_arm,
)

_ALL_KNOWN_SHARDS = build_pilot_shards() + build_ablation_shards() + build_b1_ift_shards()
SHARD_GROUP_BY_TAG: dict[str, str] = {s["shard_tag"]: s["group"] for s in _ALL_KNOWN_SHARDS}
SHARD_INPUT_FILE_BY_TAG: dict[str, str] = {s["shard_tag"]: s["input_file"] for s in _ALL_KNOWN_SHARDS}

MIN_PURITY = 0.70
EXTRAP_SENTINEL = 9.0e5
EXTRAP_TARGETS = (
    "VetoNu",
    "VetoStation1",
    "VetoStation2",
    "Trig",
    "Preshower1",
    "Preshower2",
    "Calo",
    "PixelLayer0",
    "PixelLayer1",
    "PixelLayer2",
    "PixelLayer3",
    "PreshowerFront",
    "PreshowerRear",
)

MOM_EDGES_GEV = np.array([10.0, 50.0, 100.0, 300.0, 1000.0, np.inf], dtype=np.float64)
MOM_LABELS = ("[10,50)", "[50,100)", "[100,300)", "[300,1000)", ">=1000")
# Non-truncated r_max bins: includes >=95 mm overflow bin so ~24% of muons are NEVER dropped!
RMAX_EDGES_MM = np.array([0.0, 40.0, 70.0, 95.0, np.inf], dtype=np.float64)
RMAX_LABELS = ("[0,40)", "[40,70)", "[70,95)", ">=95")
THETA_EDGES_MRAD = np.array([0.0, 1.0, 3.0, 6.0, np.inf], dtype=np.float64)
THETA_LABELS = ("[0,1)", "[1,3)", "[3,6)", ">=6")

TRK_KEY_DTYPE = np.dtype([("file_id", "<i8"), ("entry", "<i8"), ("barcode", "<i8")])
EVT_KEY_DTYPE = np.dtype([("file_id", "<i8"), ("entry", "<i8")])

ZERO_DRIFT_PAIRS: frozenset[str] = frozenset({
    "B4_vs_B0",
    "B0_prereq_vs_B0",
    "B4_vs_B0_prereq",
    "B4_vs_B0_prereq_aligned_mat",
    "B8_def_vs_B7",
})

# Explicitly documented, verified bugfix deltas that are NOT unintentional drift.
# Every single exempted (pair, group) is STILL computed, reported in JSON/CSV, and recorded
# in `summary["strict_gates"]["documented_intentional_deltas"]`; all un-affected subsets
# remain hard-gated via `real_data_fasernu04_fwd`, `real_data_fasernu04`, `real_data_fasernu05`,
# and `B4_vs_B0_prereq` (so 100% of unaffected shards/directions remain strictly 0.0-gated).
INTENTIONAL_BUGFIX_EXEMPTIONS: dict[tuple[str, str], str] = {
    ("B0_prereq_vs_B0", "mc_4st_muons_merge"): "MR B0 bugfix C-1: fixes broken faser_ntuple_maker.py:372-383 4-st merge CLI (master passed wrong container)",
    ("B0_prereq_vs_B0", "real_data"): "MR B0 bugfix C-1 on Run 015849 merge (fwd strictly gated via real_data_fasernu04_fwd & real_data_fasernu05)",
    ("B0_prereq_vs_B0", "real_data_fasernu04"): "MR B0 bugfix C-1 on Run 015849 merge (fwd strictly gated via real_data_fasernu04_fwd)",
    ("B4_vs_B0_prereq", "real_data"): "MR A Option 2B-Slim restores FASERNU-05 silicon material 3/12 -> 12/12 (FASERNU-04 fwd+merge bounded-gated via real_data_fasernu04)",
    ("B4_vs_B0_prereq", "real_data_fasernu05"): "MR A Option 2B-Slim restores FASERNU-05 silicon material 3/12 -> 12/12",
    ("B4_vs_B0", "mc_4st_muons_merge"): "Inherited MR B0 bugfix C-1 (pure MR A 4-st merge bounded-gated via B4_vs_B0_prereq:mc_4st_muons_merge)",
    ("B4_vs_B0", "real_data"): "Inherited MR B0 C-1 + MR A FASERNU-05 3/12->12/12 fix (FASERNU-04 bounded-gated via B4_vs_B0_prereq:real_data_fasernu04 & B4_vs_B0:real_data_fasernu04_fwd)",
    ("B4_vs_B0", "real_data_fasernu04"): "Inherited MR B0 C-1 on Run 015849 merge (FASERNU-04 fwd bounded-gated via real_data_fasernu04_fwd; merge via B4_vs_B0_prereq:real_data_fasernu04)",
    ("B4_vs_B0", "real_data_fasernu05"): "MR A Option 2B-Slim restores FASERNU-05 silicon material 3/12 -> 12/12",
}

# Quantitative bounded gates (NEVER blind exemptions!) for the 8 FASERNU-04 4-station
# (pair, group) entries affected by MR A C7 R4's passive-surface mismatch guard rejecting
# 4 mislocated all-zero passive maps (vol=4 dz=-21 mm, vol=7 dz=-169 mm, vol=8 dz=-193 mm,
# vol=10 dz=-1604 mm) between IFT and Dipole 1. Removing those 4 bogus Navigator stops yields
# RK4 step perturbations of median |dp/p| ~ 1e-7 on st0>0 tracks, while ALL 3-station MC,
# overlay (110,875), and st0==0 4-station tracks remain 100% strictly 0.0-gated!
_R4_PASSIVE_GUARD_REASON = (
    "MR A C7 R4 passive-surface mismatch guard intentionally rejects 4 mislocated all-zero "
    "passive maps on FASERNU-04 (vol=4 dz=-21 mm, vol=7 dz=-169 mm, vol=8 dz=-193 mm, "
    "vol=10 dz=-1604 mm), removing 4 bogus Navigator stops for st0>0 tracks while all 3-st MC, "
    "overlay, and st0==0 tracks remain bit-exact 0.0"
)
_MC_4ST_R4_SPEC: dict[str, Any] = {
    "kind": "mc_4st",
    "max_median_rel_dp": 1e-5,
    "max_p95_rel_dp": 1e-3,
    "max_n_rel_dp_gt_10pct": 10,
    "max_gained": 2,
    "max_lost": 2,
    "max_abs_net_delta": 2,
    "max_charge_flips": 2,
    "max_med_abs_dx0_mm": 1e-4,
    "max_med_abs_dy0_mm": 1e-4,
    "max_abs_dx0_mm": 5.0,
    "max_abs_dy0_mm": 5.0,
    "max_abs_dz0_mm": 5.0,
    "max_extrap_mask_diffs": 25,
    "max_poca_gained": 0,
    "max_poca_lost": 0,
    "max_poca_drifted": 5,
    "reason": _R4_PASSIVE_GUARD_REASON,
}
_RD_4ST_R4_SPEC: dict[str, Any] = {
    "kind": "rd_4st",
    "max_median_rel_dp": 1e-4,
    "max_abs_rel_dp": 0.05,
    "max_abs_dpos_mm": 5.0,
    "max_abs_dx0_mm": 5.0,
    "max_abs_dy0_mm": 5.0,
    "max_abs_dz0_mm": 5.0,
    "max_charge_flips": 0,
    "max_extrap_mask_diffs": 0,
    "reason": _R4_PASSIVE_GUARD_REASON,
}
BOUNDED_R4_PASSIVE_GUARD_GATES: dict[tuple[str, str], dict[str, Any]] = {
    ("B4_vs_B0_prereq", "mc_4st_muons"): dict(_MC_4ST_R4_SPEC),
    ("B4_vs_B0_prereq", "mc_4st_muons_bwd"): dict(_MC_4ST_R4_SPEC),
    ("B4_vs_B0_prereq", "mc_4st_muons_merge"): dict(_MC_4ST_R4_SPEC),
    ("B4_vs_B0_prereq", "real_data_fasernu04"): dict(_RD_4ST_R4_SPEC),
    ("B4_vs_B0_prereq", "real_data_fasernu04_fwd"): dict(_RD_4ST_R4_SPEC),
    ("B4_vs_B0", "mc_4st_muons"): dict(_MC_4ST_R4_SPEC),
    ("B4_vs_B0", "mc_4st_muons_bwd"): dict(_MC_4ST_R4_SPEC),
    ("B4_vs_B0", "real_data_fasernu04_fwd"): dict(_RD_4ST_R4_SPEC),
}

PART2_COMPARISON_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("B0_prereq", "B0", "Zero-Drift Gate: MR B0 Prereq vs Master"),
    ("B4", "B0_prereq", "Zero-Drift Gate: Pure MR A OFF (BASE_A) vs MR B0 Prereq"),
    ("B4", "B0_prereq_aligned_mat", "Zero-Drift Gate: MR A OFF (BASE_A) vs MR B0 Prereq (Aligned Material Map, -4 Passive)"),
    ("B4", "B0", "Zero-Drift Gate: MR A OFF (BASE_A) vs Master"),
    ("B5", "B4", "MR A ON vs MR A OFF (Rotation + Equatorial covPhi, Same IFT Merge Rule)"),
    ("B5", "B1", "MR A ON vs Draft !529 ON"),
    ("B5", "B1_ift", "MR A ON vs B0_v2+!529 ON (Same IFT Merge Rule)"),
    ("B6", "B0", "MR A+B OFF vs Master"),
    ("B7", "B6", "MR A+B ON vs OFF (Rotation + Equatorial covPhi)"),
    ("B7", "B5", "MR B Impact in Rotated Frame: MR A+B ON vs MR A ON"),
    ("B8", "B7", "MR D (Optional Features) ON vs MR A+B ON"),
    ("B8_def", "B7", "Zero-Drift Gate: MR D Default-OFF vs MR A+B ON"),
    ("B8_tan", "B7", "MR D Decomposition: +UseLocalTangent vs MR A+B ON"),
    ("B8_tancov", "B7", "MR D Decomposition: +UseLocalTangent+anisotropicRotatedCovPhi vs MR A+B ON"),
    ("B8_tancov", "B8_tan", "MR D Marginal: +anisotropicRotatedCovPhi vs +UseLocalTangent"),
    ("B8_smooth", "B7", "MR D Decomposition: +IsolateCandidateSmoothing vs MR A+B ON"),
    ("B3", "B7", "Legacy !523 (92edaf0d) ON tuned vs MR A+B ON (Cross-Branch Ref)"),
    ("A1", "B0", "Ablation: MR B1 (Fitter+covLoc) OFF vs Master"),
)

PART1_COMPARISON_PAIRS: tuple[tuple[str, str, str], ...] = (
    # OFF Leave-One-In vs OFF_Base
    ("OFF_onlyF2", "OFF_Base", "Part 1 LOI (OFF): +F2 FullMatrixInflation vs OFF_Base"),
    ("OFF_onlyF3", "OFF_Base", "Part 1 LOI (OFF): +F3 SwapSeedCovLoc01 vs OFF_Base"),
    ("OFF_onlyF4a", "OFF_Base", "Part 1 LOI (OFF): +F4a RefitTransportMode=1 vs OFF_Base"),
    ("OFF_onlyF4b", "OFF_Base", "Part 1 LOI (OFF): +F4b RefitTransportMode=2 vs OFF_Base"),
    ("OFF_onlyF6", "OFF_Base", "Part 1 LOI (OFF): +F6 PreUpdateOutlierChi2 vs OFF_Base"),
    ("OFF_FullB1", "OFF_Base", "Part 1 Full B1 (OFF) vs OFF_Base"),
    # OFF Leave-One-Out vs OFF_FullB1
    ("OFF_noF2", "OFF_FullB1", "Part 1 LOO (OFF): -F2 FullMatrixInflation vs OFF_FullB1"),
    ("OFF_noF3", "OFF_FullB1", "Part 1 LOO (OFF): -F3 SwapSeedCovLoc01 vs OFF_FullB1"),
    ("OFF_noF4", "OFF_FullB1", "Part 1 LOO (OFF): -F4 RefitTransportMode vs OFF_FullB1"),
    ("OFF_noF6", "OFF_FullB1", "Part 1 LOO (OFF): -F6 PreUpdateOutlierChi2 vs OFF_FullB1"),
    # ON Leave-One-In & Leave-One-Out
    ("ON_onlyF2", "ON_Base", "Part 1 LOI (ON): +F2 FullMatrixInflation vs ON_Base"),
    ("ON_onlyF3", "ON_Base", "Part 1 LOI (ON): +F3 SwapSeedCovLoc01 vs ON_Base"),
    ("ON_FullB1", "ON_Base", "Part 1 Full B1 (ON) vs ON_Base"),
    ("ON_noF3", "ON_FullB1", "Part 1 LOO (ON): -F3 SwapSeedCovLoc01 vs ON_FullB1"),
)

COMPARISON_PAIRS: tuple[tuple[str, str, str], ...] = PART2_COMPARISON_PAIRS + PART1_COMPARISON_PAIRS

MC_PAIRWISE_KEYS: tuple[str, ...] = (
    "mc_3st_muons",
    "mc_3st_muons_bwd",
    "mc_4st_muons",
    "mc_4st_muons_bwd",
    "mc_4st_muons_merge",
    "mc_3st_dark_photon",
    "mc_3st_dark_photon_bwd",
    "mc_3st_hadronic_p5",
    "mc_3st_hadronic_p5_bwd",
)


def _to_float(val: Any, default: float = math.nan) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float, float]:
    """Return (rate, lo, hi) in [0, 1] using Wilson score interval."""
    if n <= 0:
        return (math.nan, math.nan, math.nan)
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (p, max(0.0, center - half), min(1.0, center + half))


def exact_mcnemar_pvalue(n_pos: int, n_neg: int) -> float:
    """Exact two-sided McNemar p-value via binomial test on discordant pairs."""
    n_disc = int(n_pos) + int(n_neg)
    if n_disc <= 0:
        return 1.0
    k = min(int(n_pos), int(n_neg))
    return float(binomtest(k, n_disc, 0.5, alternative="two-sided").pvalue)


def iterative_core_gaussian(values: np.ndarray, n_bins: int = 60) -> dict[str, Any]:
    """Iterative core Gaussian fit within [mu - 2*sigma, mu + 2*sigma] using binned
    Poisson MLE (Baker-Cousins Cash deviance over ALL bins including zero bins) + IQR68.
    """
    v = values[np.isfinite(values)]
    n = int(v.size)
    if n < 20:
        return {
            "n": n,
            "median": float(np.median(v)) if n else math.nan,
            "iqr68": float((np.percentile(v, 84.1345) - np.percentile(v, 15.8655)) / 2.0) if n >= 2 else math.nan,
            "gauss_mu": math.nan,
            "gauss_mu_err": math.nan,
            "gauss_sigma": math.nan,
            "gauss_sigma_err": math.nan,
            "fit_converged": False,
        }

    med = float(np.median(v))
    iqr68 = float((np.percentile(v, 84.1345) - np.percentile(v, 15.8655)) / 2.0)
    mu = med
    sig = max(iqr68, 1e-9)
    mu_err = math.nan
    sig_err = math.nan
    converged = False

    for _ in range(3):
        lo, hi = mu - 2.0 * sig, mu + 2.0 * sig
        core = v[(v >= lo) & (v <= hi)]
        if core.size < 15:
            break
        hist, edges = np.histogram(core, bins=n_bins, range=(lo, hi))
        y = hist.astype(np.float64)
        centers = 0.5 * (edges[:-1] + edges[1:])
        bw = float(edges[1] - edges[0])
        if np.sum(y > 0) < 5 or bw <= 0.0:
            break

        # Parameterize in log(amp), mu, log(sigma) for unconstrained stability
        amp0 = max(float(np.max(y)), 1.0)
        p0 = np.array([math.log(amp0), mu, math.log(max(sig, 1e-12))], dtype=np.float64)
        bounds = [
            (math.log(1e-6), math.log(max(float(core.size) * 10.0, 100.0))),
            (lo, hi),
            (math.log(max(bw * 0.2, 1e-12)), math.log((hi - lo) * 2.0)),
        ]

        def _neg_log_lik(params: np.ndarray) -> float:
            log_a, m_val, log_s = params
            s_val = math.exp(log_s)
            z = (centers - m_val) / s_val
            lam = np.exp(np.clip(log_a - 0.5 * z * z, -500.0, 500.0))
            lam = np.maximum(lam, 1e-300)
            # Baker-Cousins Poisson deviance / 2 (drops constant y*ln(y)-y)
            return float(np.sum(lam - y * np.log(lam)))

        try:
            res = minimize(_neg_log_lik, p0, method="L-BFGS-B", bounds=bounds)
            if not res.success or not np.all(np.isfinite(res.x)):
                break
            amp_f = math.exp(float(res.x[0]))
            mu_f = float(res.x[1])
            sig_f = math.exp(float(res.x[2]))
            # Analytical Fisher information matrix for Poisson(lam(amp, mu, sig))
            z = (centers - mu_f) / sig_f
            lam = np.maximum(amp_f * np.exp(-0.5 * z * z), 1e-300)
            d_amp = lam / max(amp_f, 1e-300)
            d_mu = lam * (z / sig_f)
            d_sig = lam * ((z * z) / sig_f)
            J = np.vstack([d_amp, d_mu, d_sig])  # (3, n_bins)
            F = (J / lam) @ J.T  # exact expected Fisher information
            try:
                cov = np.linalg.inv(F)
                m_err = math.sqrt(max(float(cov[1, 1]), 0.0))
                s_err = math.sqrt(max(float(cov[2, 2]), 0.0))
            except np.linalg.LinAlgError:
                m_err = math.nan
                s_err = math.nan
            mu = mu_f
            sig = sig_f
            mu_err = m_err
            sig_err = s_err
            converged = True
        except Exception:
            break

    return {
        "n": n,
        "median": med,
        "iqr68": iqr68,
        "gauss_mu": mu if converged else math.nan,
        "gauss_mu_err": mu_err if converged else math.nan,
        "gauss_sigma": sig if converged else math.nan,
        "gauss_sigma_err": sig_err if converged else math.nan,
        "fit_converged": bool(converged),
    }


def _canonical_file_registry(records_lists: list[list[dict[str, Any]]]) -> dict[str, int]:
    """Assign deterministic int64 file_id per canonical input file (or shard_tag fallback)."""
    names: set[str] = set()
    for recs in records_lists:
        for r in recs:
            meta = r["meta"]
            tag = meta.get("shard_tag", "")
            inp = meta.get("input_file") or SHARD_INPUT_FILE_BY_TAG.get(tag) or tag
            names.add(str(inp))
    return {name: idx + 1 for idx, name in enumerate(sorted(names))}


def _scan_arm_shards(
    run_dir: Path, arm: str
) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str]]:
    """Scan ALL shard subdirectories under `run_dir / "shards" / arm`.

    Returns `(ok_records, bad_shards, missing_log_summary_tags)` so failed, incomplete,
    or missing-artifact shards are NEVER silently ignored under `--strict-gates`.
    """
    arm_dir = run_dir / "shards" / arm
    if not arm_dir.is_dir():
        return [], [], []
    records: list[dict[str, Any]] = []
    bad_shards: list[dict[str, str]] = []
    missing_log_summary_tags: list[str] = []

    for sub in sorted(arm_dir.iterdir()):
        if not sub.is_dir() or sub.name.startswith(".") or sub.name == "__pycache__":
            continue
        summary_path = sub / "summary.json"
        npz_path = sub / "shard.npz"
        log_summary_path = sub / "log_summary.json"

        if not summary_path.is_file() or summary_path.stat().st_size == 0:
            bad_shards.append({"shard_tag": sub.name, "reason": "missing_summary_json"})
            continue
        try:
            meta = json.loads(summary_path.read_text())
        except Exception as exc:
            bad_shards.append({"shard_tag": sub.name, "reason": f"invalid_summary_json:{exc}"})
            continue
        if meta.get("status") != "ok":
            bad_shards.append({"shard_tag": sub.name, "reason": f"status={meta.get('status')}"})
            continue
        meta_arm = meta.get("arm")
        if meta_arm != arm:
            bad_shards.append({"shard_tag": sub.name, "reason": f"arm_mismatch(meta={meta_arm},dir={arm})"})
            continue
        meta_tag = meta.get("shard_tag")
        if meta_tag != sub.name:
            bad_shards.append({"shard_tag": sub.name, "reason": f"shard_tag_mismatch(meta={meta_tag},dir={sub.name})"})
            continue
        if not npz_path.is_file() or npz_path.stat().st_size == 0:
            bad_shards.append({"shard_tag": sub.name, "reason": "missing_shard_npz"})
            continue
        if "group" not in meta:
            meta["group"] = SHARD_GROUP_BY_TAG.get(meta.get("shard_tag", sub.name), "UNKNOWN")
        if log_summary_path.is_file() and log_summary_path.stat().st_size > 0:
            try:
                meta["_log_summary"] = json.loads(log_summary_path.read_text())
            except Exception as exc:
                bad_shards.append({"shard_tag": sub.name, "reason": f"invalid_log_summary_json:{exc}"})
                continue
        else:
            missing_log_summary_tags.append(str(meta.get("shard_tag", sub.name)))
            meta["_log_summary_missing"] = True
        records.append({"meta": meta, "npz_path": npz_path})
    return records, bad_shards, missing_log_summary_tags


def _inspect_shard_npz_directions(npz_path: Path) -> dict[str, bool]:
    """Check whether `fwd_`, `bwd_`, and `merge_` direction arrays exist and are non-empty."""
    flags = {"fwd": False, "bwd": False, "merge": False}
    try:
        with np.load(npz_path) as z:
            files = set(z.files)
            for pref in ("fwd", "bwd", "merge"):
                if f"{pref}_trk_p0" not in files:
                    continue
                if f"{pref}_evt_source_entry" in files and int(z[f"{pref}_evt_source_entry"].size) > 0:
                    flags[pref] = True
                elif f"{pref}_evt_event_id" in files and int(z[f"{pref}_evt_event_id"].size) > 0:
                    flags[pref] = True
    except Exception:
        pass
    return flags


def _compute_npz_frame_sanity(npz_path: Path, meta: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Return per-direction frame sanity dicts (`fwd`/`bwd`/`merge`), preferring saved
    `summary.json` metrics and computing directly from `shard.npz` when absent."""
    if isinstance(meta, dict) and meta.get("mode") == "overlay":
        return {}
    out: dict[str, dict[str, Any]] = {}
    if isinstance(meta, dict):
        for pref in ("fwd", "bwd", "merge"):
            fs = meta.get(f"frame_sanity_{pref}")
            if isinstance(fs, dict) and "n_tracks" in fs:
                out[pref] = dict(fs)
    missing_prefs = [p for p in ("fwd", "bwd", "merge") if p not in out]
    if not missing_prefs:
        return out
    try:
        with np.load(npz_path) as z:
            files = set(z.files)
            for pref in missing_prefs:
                if f"{pref}_trk_p0" not in files:
                    continue
                n_trk = int(z[f"{pref}_trk_p0"].size)
                if n_trk == 0:
                    out[pref] = {
                        "n_tracks": 0,
                        "median_abs_x0_mm": math.nan,
                        "median_abs_y0_mm": math.nan,
                        "median_abs_z0_mm": math.nan,
                        "frac_rmax_lt_95": math.nan,
                        "n_extrap_x_branches": 0,
                        "frac_all_extrap_sentinel": None,
                    }
                    continue
                def _med(col_name: str) -> float:
                    if col_name not in files:
                        return math.nan
                    v = z[col_name]
                    fin = v[np.isfinite(v)]
                    return float(np.median(np.abs(fin))) if fin.size > 0 else math.nan

                if f"{pref}_trk_rmax" in files:
                    rm = z[f"{pref}_trk_rmax"]
                    frac_r95 = float(np.mean(np.isfinite(rm) & (rm < 95.0)))
                else:
                    frac_r95 = math.nan
                x_cols = [
                    z[f"{pref}_trk_X_at{t}"]
                    for t in EXTRAP_TARGETS
                    if f"{pref}_trk_X_at{t}" in files and int(z[f"{pref}_trk_X_at{t}"].size) == n_trk
                ]
                if x_cols:
                    all_sent = np.ones(n_trk, dtype=bool)
                    for col in x_cols:
                        all_sent &= (~np.isfinite(col)) | (np.abs(col) >= EXTRAP_SENTINEL)
                    frac_sent: float | None = float(np.mean(all_sent))
                else:
                    frac_sent = None
                out[pref] = {
                    "n_tracks": n_trk,
                    "median_abs_x0_mm": _med(f"{pref}_trk_x0"),
                    "median_abs_y0_mm": _med(f"{pref}_trk_y0"),
                    "median_abs_z0_mm": _med(f"{pref}_trk_z0"),
                    "frac_rmax_lt_95": frac_r95,
                    "n_extrap_x_branches": len(x_cols),
                    "frac_all_extrap_sentinel": frac_sent,
                }
    except Exception:
        pass
    return out


def _load_arm_shards(run_dir: Path, arm: str) -> list[dict[str, Any]]:
    records, _, _ = _scan_arm_shards(run_dir, arm)
    return records


def _concat_mc_group(
    records: list[dict[str, Any]],
    prefix: str = "fwd_",
    file_registry: dict[str, int] | None = None,
) -> dict[str, np.ndarray]:
    """Concatenate vectorized track, truth, and event arrays with exact int64 `(file_id, entry)` keys."""
    if file_registry is None:
        file_registry = _canonical_file_registry([records])

    trk_keys = (
        "trk_source_entry", "trk_event_id", "trk_run_number", "trk_cand_idx",
        "trk_x0", "trk_y0", "trk_z0",
        "trk_px0", "trk_py0", "trk_pz0", "trk_p0",
        "trk_charge", "trk_chi2", "trk_ndof", "trk_nlayers", "trk_nmeas",
        "trk_st0", "trk_st1", "trk_st2", "trk_st3", "trk_rmax",
        "trk_t_barcode", "trk_t_purity", "trk_matched", "trk_is_hp_secondary",
        "trk_p_true", "trk_q_true", "trk_pdg_true", "trk_tx_true", "trk_ty_true",
    )
    truth_keys = (
        "truth_source_entry", "truth_event_id", "truth_barcode", "truth_pdg",
        "truth_p", "truth_px", "truth_py", "truth_pz", "truth_q", "truth_fid",
    )
    evt_keys = (
        "evt_source_entry", "evt_event_id", "evt_run_number",
        "evt_n_long", "evt_prop_err",
        "evt_vertex_x", "evt_vertex_y", "evt_vertex_z", "evt_vertex_chi2",
        "evt_vertex_px0", "evt_vertex_py0", "evt_vertex_pz0", "evt_vertex_p0",
        "evt_vertex_px1", "evt_vertex_py1", "evt_vertex_pz1", "evt_vertex_p1",
        "evt_valid_poca",
    )
    extrap_keys: list[str] = []
    for tgt in EXTRAP_TARGETS:
        for q in ("X", "Y", "ThetaX", "ThetaY"):
            extrap_keys.append(f"trk_{q}_at{tgt}")

    all_keys = trk_keys + truth_keys + evt_keys + tuple(extrap_keys)
    buckets: dict[str, list[np.ndarray]] = {k: [] for k in all_keys}
    buckets["trk_file_id"] = []
    buckets["truth_file_id"] = []
    buckets["evt_file_id"] = []
    buckets["trk_entry_key"] = []
    buckets["truth_entry_key"] = []
    buckets["evt_entry_key"] = []

    present_extrap: set[str] = set()
    for rec in records:
        meta = rec["meta"]
        tag = meta.get("shard_tag", "")
        inp = meta.get("input_file") or SHARD_INPUT_FILE_BY_TAG.get(tag) or tag
        file_id = int(file_registry[str(inp)])
        with np.load(rec["npz_path"]) as z:
            if f"{prefix}trk_p0" not in z:
                continue
            n_t = int(z[f"{prefix}trk_p0"].size)
            n_tr = int(z[f"{prefix}truth_barcode"].size) if f"{prefix}truth_barcode" in z else 0
            n_ev = int(z[f"{prefix}evt_source_entry"].size) if f"{prefix}evt_source_entry" in z else 0

            # Event identity key: unfiltered uses source_entry (>=0), filtered uses event_id
            ev_src = z[f"{prefix}evt_source_entry"].astype(np.int64) if f"{prefix}evt_source_entry" in z else np.full(n_ev, -1, dtype=np.int64)
            ev_eid = z[f"{prefix}evt_event_id"].astype(np.int64) if f"{prefix}evt_event_id" in z else np.arange(n_ev, dtype=np.int64)
            ev_key = np.where(ev_src >= 0, ev_src, ev_eid)

            trk_src = z[f"{prefix}trk_source_entry"].astype(np.int64) if f"{prefix}trk_source_entry" in z else np.full(n_t, -1, dtype=np.int64)
            if f"{prefix}trk_event_id" in z:
                trk_eid = z[f"{prefix}trk_event_id"].astype(np.int64)
            elif f"{prefix}trk_evt_idx" in z and n_ev > 0:
                trk_eid = ev_eid[z[f"{prefix}trk_evt_idx"].astype(np.int64)]
            else:
                trk_eid = np.full(n_t, -1, dtype=np.int64)
            trk_key = np.where(trk_src >= 0, trk_src, trk_eid)

            tr_src = z[f"{prefix}truth_source_entry"].astype(np.int64) if f"{prefix}truth_source_entry" in z else np.full(n_tr, -1, dtype=np.int64)
            if f"{prefix}truth_event_id" in z:
                tr_eid = z[f"{prefix}truth_event_id"].astype(np.int64)
            elif f"{prefix}truth_evt_idx" in z and n_ev > 0:
                tr_eid = ev_eid[z[f"{prefix}truth_evt_idx"].astype(np.int64)]
            else:
                tr_eid = np.full(n_tr, -1, dtype=np.int64)
            tr_key = np.where(tr_src >= 0, tr_src, tr_eid)

            buckets["trk_file_id"].append(np.full(n_t, file_id, dtype=np.int64))
            buckets["truth_file_id"].append(np.full(n_tr, file_id, dtype=np.int64))
            buckets["evt_file_id"].append(np.full(n_ev, file_id, dtype=np.int64))
            buckets["trk_entry_key"].append(trk_key)
            buckets["truth_entry_key"].append(tr_key)
            buckets["evt_entry_key"].append(ev_key)

            for k in trk_keys:
                fk = f"{prefix}{k}"
                if fk in z:
                    buckets[k].append(z[fk])
                elif k == "trk_event_id":
                    buckets[k].append(trk_eid)
                elif k == "trk_run_number":
                    buckets[k].append(np.zeros(n_t, dtype=np.int64))
                elif k == "trk_cand_idx":
                    buckets[k].append(np.arange(n_t, dtype=np.int32))
                elif k == "trk_is_hp_secondary":
                    t_bc = z[f"{prefix}trk_t_barcode"] if f"{prefix}trk_t_barcode" in z else np.full(n_t, -1, dtype=np.int64)
                    t_pur = z[f"{prefix}trk_t_purity"] if f"{prefix}trk_t_purity" in z else np.zeros(n_t, dtype=np.float64)
                    m_ok = z[f"{prefix}trk_matched"] == 1 if f"{prefix}trk_matched" in z else np.zeros(n_t, dtype=bool)
                    buckets[k].append(((t_bc > 0) & (t_pur >= MIN_PURITY) & (~m_ok)).astype(np.int8))
                else:
                    buckets[k].append(np.full(n_t, math.nan, dtype=np.float64))

            for k in truth_keys:
                fk = f"{prefix}{k}"
                if fk in z:
                    buckets[k].append(z[fk])
                elif k == "truth_event_id":
                    buckets[k].append(tr_eid)
                else:
                    buckets[k].append(np.full(n_tr, math.nan, dtype=np.float64))

            for k in evt_keys:
                fk = f"{prefix}{k}"
                if fk in z:
                    buckets[k].append(z[fk])
                elif k == "evt_run_number":
                    buckets[k].append(np.zeros(n_ev, dtype=np.int64))
                elif k == "evt_valid_poca":
                    vc2 = z[f"{prefix}evt_vertex_chi2"] if f"{prefix}evt_vertex_chi2" in z else np.full(n_ev, math.nan)
                    vx = z[f"{prefix}evt_vertex_x"] if f"{prefix}evt_vertex_x" in z else np.full(n_ev, math.nan)
                    vy = z[f"{prefix}evt_vertex_y"] if f"{prefix}evt_vertex_y" in z else np.full(n_ev, math.nan)
                    vz = z[f"{prefix}evt_vertex_z"] if f"{prefix}evt_vertex_z" in z else np.full(n_ev, math.nan)
                    vp = (
                        np.isfinite(vc2) & (vc2 >= 0.0)
                        & np.isfinite(vx) & np.isfinite(vy) & np.isfinite(vz)
                        & (np.abs(vz) < 1e4)
                    ).astype(np.int8)
                    buckets[k].append(vp)
                else:
                    buckets[k].append(np.full(n_ev, math.nan, dtype=np.float64))

            for ek in extrap_keys:
                fk = f"{prefix}{ek}"
                if fk in z:
                    present_extrap.add(ek)
                    buckets[ek].append(z[fk].astype(np.float64))
                else:
                    buckets[ek].append(np.full(n_t, math.nan, dtype=np.float64))

    out: dict[str, np.ndarray] = {}
    for k, lst in buckets.items():
        if k in extrap_keys and k not in present_extrap:
            continue
        out[k] = np.concatenate(lst) if lst else np.empty(0, dtype=np.float64)

    # Verify zero duplicate (file_id, entry) keys across concatenated shards
    n_ev_tot = int(out["evt_file_id"].size)
    if n_ev_tot > 0:
        ev_k = np.empty(n_ev_tot, dtype=EVT_KEY_DTYPE)
        ev_k["file_id"] = out["evt_file_id"].astype(np.int64)
        ev_k["entry"] = out["evt_entry_key"].astype(np.int64)
        n_dup_ev = int(n_ev_tot - np.unique(ev_k).size)
        out["_n_duplicate_shard_events"] = np.array([n_dup_ev], dtype=np.int64)
    else:
        out["_n_duplicate_shard_events"] = np.array([0], dtype=np.int64)

    return out


def _make_trk_keys(arr: dict[str, np.ndarray], idx: np.ndarray) -> np.ndarray:
    keys = np.empty(idx.size, dtype=TRK_KEY_DTYPE)
    keys["file_id"] = arr["trk_file_id"][idx].astype(np.int64)
    keys["entry"] = arr["trk_entry_key"][idx].astype(np.int64)
    keys["barcode"] = arr["trk_t_barcode"][idx].astype(np.int64)
    return keys


def _make_truth_keys(arr: dict[str, np.ndarray], idx: np.ndarray) -> np.ndarray:
    keys = np.empty(idx.size, dtype=TRK_KEY_DTYPE)
    keys["file_id"] = arr["truth_file_id"][idx].astype(np.int64)
    keys["entry"] = arr["truth_entry_key"][idx].astype(np.int64)
    keys["barcode"] = arr["truth_barcode"][idx].astype(np.int64)
    return keys


def _make_evt_keys(arr: dict[str, np.ndarray]) -> np.ndarray:
    n = int(arr["evt_file_id"].size)
    keys = np.empty(n, dtype=EVT_KEY_DTYPE)
    keys["file_id"] = arr["evt_file_id"].astype(np.int64)
    keys["entry"] = arr["evt_entry_key"].astype(np.int64)
    return keys


def _dedup_matched_indices(arr: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    """Return `(unique_keys, best_trk_indices)` deduplicated by `(file_id, entry, barcode)`
    keeping highest purity then lowest chi2 (fixes N-11 duplicate contamination)."""
    m = (arr["trk_matched"] == 1) & np.isfinite(arr["trk_p_true"]) & (arr["trk_p_true"] > 0)
    idx = np.nonzero(m)[0]
    if idx.size == 0:
        return np.empty(0, dtype=TRK_KEY_DTYPE), np.empty(0, dtype=np.int64)
    keys = _make_trk_keys(arr, idx)
    chi2_safe = np.where(np.isfinite(arr["trk_chi2"][idx]), arr["trk_chi2"][idx], np.inf)
    pur_safe = np.where(np.isfinite(arr["trk_t_purity"][idx]), arr["trk_t_purity"][idx], -np.inf)
    order = np.lexsort((chi2_safe, -pur_safe, keys["barcode"], keys["entry"], keys["file_id"]))
    s_keys = keys[order]
    s_idx = idx[order]
    _, first = np.unique(s_keys, return_index=True)
    return s_keys[first], s_idx[first]


def summarize_mc_arrays(arr: dict[str, np.ndarray], is_4st: bool = False) -> dict[str, Any]:
    """Compute full Phase F / F-v2 metrics on concatenated vectorized arrays.

    - Fiducial efficiency = `len(unique_matched_keys & fid_truth_keys) / len(fid_truth_keys)`
      with NO clamping to 100%.
    - Resolution, tails, charge mis-ID, and angular resolution are computed on deduplicated
      unique matched particles (highest purity, then lowest chi2).
    - Separately reports non-fiducial matched, duplicates, high-purity secondaries, and fakes.
    - Fixes `qmis_hi` variable shadowing: exports global `qmis_{lo,hi}_pct` AND
      `qmis_ge1TeV_{pct,lo_pct,hi_pct}`.
    """
    n_evt = int(arr["evt_file_id"].size) if "evt_file_id" in arr else 0
    n_trk = int(arr["trk_p0"].size) if "trk_p0" in arr else 0
    if n_evt == 0:
        return {"n_events": 0, "n_tracks": 0}

    matched_raw = (arr["trk_matched"] == 1) & np.isfinite(arr["trk_p_true"]) & (arr["trk_p_true"] > 0)
    n_matched_raw = int(np.sum(matched_raw))

    # Deduplicated matched particles (best purity, then lowest chi2)
    uniq_m_keys, dedup_idx = _dedup_matched_indices(arr)
    n_unique_matched = int(uniq_m_keys.size)
    n_dup = max(0, n_matched_raw - n_unique_matched)

    # Exact fiducial truth intersection (NEVER clamp with min()!)
    fid_mask = (arr["truth_fid"] == 1) & (arr["truth_p"] > 0) & (np.abs(arr["truth_q"]) > 0)
    fid_idx = np.nonzero(fid_mask)[0]
    fid_truth_keys = np.unique(_make_truth_keys(arr, fid_idx)) if fid_idx.size else np.empty(0, dtype=TRK_KEY_DTYPE)
    n_fid_truth = int(fid_truth_keys.size)
    fid_matched_keys = (
        np.intersect1d(uniq_m_keys, fid_truth_keys, assume_unique=True)
        if (n_unique_matched > 0 and n_fid_truth > 0)
        else np.empty(0, dtype=TRK_KEY_DTYPE)
    )
    n_fid_matched = int(fid_matched_keys.size)
    n_nonfid_matched = max(0, n_unique_matched - n_fid_matched)

    eff, eff_lo, eff_hi = wilson_ci(n_fid_matched, n_fid_truth) if n_fid_truth > 0 else (math.nan, math.nan, math.nan)

    # Partition unmatched tracks into high-purity secondaries vs genuine low-purity fakes (N-10)
    if "trk_is_hp_secondary" in arr and arr["trk_is_hp_secondary"].size == n_trk:
        hp_sec_mask = (arr["trk_is_hp_secondary"] == 1) & (~matched_raw)
    else:
        hp_sec_mask = (~matched_raw) & (arr["trk_t_barcode"] > 0) & (arr["trk_t_purity"] >= MIN_PURITY)
    n_hp_sec = int(np.sum(hp_sec_mask))
    n_low_purity_fake = max(0, n_trk - n_matched_raw - n_hp_sec)

    fake_rate = n_low_purity_fake / n_trk if n_trk > 0 else math.nan
    secondary_rate = n_hp_sec / n_trk if n_trk > 0 else math.nan
    dup_rate = n_dup / n_trk if n_trk > 0 else math.nan

    # Primary physics metrics evaluated on DEDUPLICATED matched particles (fixes N-11!)
    p_reco_gev = arr["trk_p0"][dedup_idx] * 1e-3
    p_true_gev = arr["trk_p_true"][dedup_idx] * 1e-3
    rel_p = (p_reco_gev - p_true_gev) / np.where(p_true_gev > 0, p_true_gev, 1.0)
    ratio_p = p_reco_gev / np.where(p_true_gev > 0, p_true_gev, 1.0)

    pz_d = arr["trk_pz0"][dedup_idx]
    tx_reco = np.where(np.abs(pz_d) > 1e-9, arr["trk_px0"][dedup_idx] / pz_d, math.nan)
    ty_reco = np.where(np.abs(pz_d) > 1e-9, arr["trk_py0"][dedup_idx] / pz_d, math.nan)
    dtx = tx_reco - arr["trk_tx_true"][dedup_idx]
    dty = ty_reco - arr["trk_ty_true"][dedup_idx]

    q_reco_d = arr["trk_charge"][dedup_idx]
    q_true_d = arr["trk_q_true"][dedup_idx]
    rmax_d = arr["trk_rmax"][dedup_idx]
    st0_d = arr["trk_st0"][dedup_idx]

    # Global charge mis-ID (FIXED: no variable shadowing of qmis_hi!)
    q_valid = (np.abs(q_true_d) > 0.5) & (np.abs(q_reco_d) > 0.5)
    n_q = int(np.sum(q_valid))
    n_qmis = int(np.sum(q_valid & (np.sign(q_reco_d) != np.sign(q_true_d))))
    qmis, qmis_lo, qmis_hi = wilson_ci(n_qmis, n_q)

    # High-p >= 1 TeV charge mis-ID (distinct variables qmis_ge1t / _lo / _hi!)
    q_ge1t_mask = q_valid & (p_true_gev >= 1000.0)
    n_q_ge1t = int(np.sum(q_ge1t_mask))
    n_qmis_ge1t = int(np.sum(q_ge1t_mask & (np.sign(q_reco_d) != np.sign(q_true_d))))
    qmis_ge1t, qmis_ge1t_lo, qmis_ge1t_hi = wilson_ci(n_qmis_ge1t, n_q_ge1t)

    # Track-level chi2/ndof & nMeasurements (ignoring sentinel -1 for mismatched branches)
    chi2_ndof = np.where(arr["trk_ndof"] > 0, arr["trk_chi2"] / np.where(arr["trk_ndof"] > 0, arr["trk_ndof"], 1.0), math.nan)
    nmeas_valid = arr["trk_nmeas"][arr["trk_nmeas"] >= 0] if "trk_nmeas" in arr else np.empty(0)
    mean_nmeas = float(np.mean(nmeas_valid)) if nmeas_valid.size > 0 else math.nan

    # Binned vs momentum (+ explicit underflow count <10 GeV)
    n_underflow_lt10 = int(np.sum(p_true_gev < MOM_EDGES_GEV[0]))
    mom_bins: list[dict[str, Any]] = []
    for i, lbl in enumerate(MOM_LABELS):
        bm = (p_true_gev >= MOM_EDGES_GEV[i]) & (p_true_gev < MOM_EDGES_GEV[i + 1])
        bq = q_valid & bm
        nq_b = int(np.sum(bq))
        nqm_b = int(np.sum(bq & (np.sign(q_reco_d) != np.sign(q_true_d))))
        qm_b, qml_b, qmh_b = wilson_ci(nqm_b, nq_b)
        n_b = int(np.sum(bm))
        mom_bins.append({
            "bin": lbl,
            "n_matched": n_b,
            "rel_p_fit": iterative_core_gaussian(rel_p[bm]),
            "left_tail_lt0p5_pct": float(100.0 * np.mean(ratio_p[bm] < 0.5)) if n_b else math.nan,
            "right_tail_gt2p0_pct": float(100.0 * np.mean(ratio_p[bm] > 2.0)) if n_b else math.nan,
            "qmis_pct": qm_b * 100.0,
            "qmis_lo_pct": qml_b * 100.0,
            "qmis_hi_pct": qmh_b * 100.0,
            "qmis_k": nqm_b,
            "qmis_n": nq_b,
            "dtx_fit": iterative_core_gaussian(dtx[bm]),
            "dty_fit": iterative_core_gaussian(dty[bm]),
        })

    # Non-truncated r_max bins (includes >=95 mm bin!)
    rmax_bins: list[dict[str, Any]] = []
    for i, rlbl in enumerate(RMAX_LABELS):
        bm = np.isfinite(rmax_d) & (rmax_d >= RMAX_EDGES_MM[i]) & (rmax_d < RMAX_EDGES_MM[i + 1])
        rmax_bins.append({
            "bin_mm": rlbl,
            "n_matched": int(np.sum(bm)),
            "rel_p_fit": iterative_core_gaussian(rel_p[bm]),
        })

    theta_mrad = 1e3 * np.hypot(arr["trk_tx_true"][dedup_idx], arr["trk_ty_true"][dedup_idx])
    theta_bins: list[dict[str, Any]] = []
    for i, tlbl in enumerate(THETA_LABELS):
        bm = np.isfinite(theta_mrad) & (theta_mrad >= THETA_EDGES_MRAD[i]) & (theta_mrad < THETA_EDGES_MRAD[i + 1])
        theta_bins.append({
            "bin_mrad": tlbl,
            "n_matched": int(np.sum(bm)),
            "rel_p_fit": iterative_core_gaussian(rel_p[bm]),
        })

    ift_frac = float(np.mean(st0_d > 0)) if n_unique_matched > 0 else math.nan
    vtx_valid = (arr["evt_valid_poca"] == 1) if "evt_valid_poca" in arr else (
        np.isfinite(arr["evt_vertex_z"]) & (np.abs(arr["evt_vertex_z"]) < 1e4) & (arr["evt_vertex_chi2"] >= 0.0)
    )

    return {
        "n_events": n_evt,
        "n_duplicate_shard_events": int(arr.get("_n_duplicate_shard_events", np.array([0]))[0]),
        "n_tracks": n_trk,
        "mean_multiplicity": float(n_trk / n_evt),
        "n_fid_truth": n_fid_truth,
        "n_fid_matched": n_fid_matched,
        "n_nonfid_matched": n_nonfid_matched,
        "n_unique_matched": n_unique_matched,
        "n_matched_raw": n_matched_raw,
        "n_duplicates": n_dup,
        "n_high_purity_secondaries": n_hp_sec,
        "n_low_purity_fakes": n_low_purity_fake,
        "fid_eff_pct": eff * 100.0,
        "fid_eff_lo_pct": eff_lo * 100.0,
        "fid_eff_hi_pct": eff_hi * 100.0,
        "mean_purity": float(np.mean(arr["trk_t_purity"][dedup_idx])) if n_unique_matched else math.nan,
        "fake_rate_pct": fake_rate * 100.0,
        "secondary_rate_pct": secondary_rate * 100.0,
        "dup_rate_pct": dup_rate * 100.0,
        "prop_err_evt_pct": float(100.0 * np.mean(arr["evt_prop_err"] != 0)),
        "mean_nmeas": mean_nmeas,
        "median_chi2_ndof": float(np.nanmedian(chi2_ndof)) if n_trk else math.nan,
        "rel_p_global": iterative_core_gaussian(rel_p),
        "left_tail_lt0p5_pct": float(100.0 * np.mean(ratio_p < 0.5)) if n_unique_matched else math.nan,
        "right_tail_gt2p0_pct": float(100.0 * np.mean(ratio_p > 2.0)) if n_unique_matched else math.nan,
        "qmis_k": n_qmis,
        "qmis_n": n_q,
        "qmis_pct": qmis * 100.0,
        "qmis_lo_pct": qmis_lo * 100.0,
        "qmis_hi_pct": qmis_hi * 100.0,
        "qmis_ge1TeV_k": n_qmis_ge1t,
        "qmis_ge1TeV_n": n_q_ge1t,
        "qmis_ge1TeV_pct": qmis_ge1t * 100.0,
        "qmis_ge1TeV_lo_pct": qmis_ge1t_lo * 100.0,
        "qmis_ge1TeV_hi_pct": qmis_ge1t_hi * 100.0,
        "dtx_global": iterative_core_gaussian(dtx),
        "dty_global": iterative_core_gaussian(dty),
        "ift_match_frac_pct": ift_frac * 100.0 if is_4st else math.nan,
        "n_valid_poca_vertices": int(np.sum(vtx_valid)),
        "poca_z_median_mm": float(np.median(arr["evt_vertex_z"][vtx_valid])) if np.any(vtx_valid) else math.nan,
        "poca_chi2_median": float(np.median(arr["evt_vertex_chi2"][vtx_valid])) if np.any(vtx_valid) else math.nan,
        "n_underflow_lt10GeV": n_underflow_lt10,
        "momentum_bins": mom_bins,
        "rmax_bins": rmax_bins,
        "theta_bins": theta_bins,
    }


def _strict_diff_arrays(
    a: np.ndarray, b: np.ndarray, sentinel: float | None = None
) -> tuple[float, int, int]:
    """Return `(max_abs_diff, n_mask_mismatches, n_both_valid)` without hiding NaN mismatches."""
    va = np.isfinite(a)
    vb = np.isfinite(b)
    if sentinel is not None:
        va &= np.abs(a) < sentinel
        vb &= np.abs(b) < sentinel
    mmis = int(np.sum(va != vb))
    both = va & vb
    n_both = int(np.sum(both))
    if n_both == 0:
        return (math.nan, mmis, 0)
    return (float(np.max(np.abs(a[both] - b[both]))), mmis, n_both)


def compare_event_by_event(
    arr_test: dict[str, np.ndarray],
    arr_ref: dict[str, np.ndarray],
) -> dict[str, Any]:
    """Exact paired event-by-event comparison on 64-bit `(file_id, entry, barcode)` &
    `(file_id, entry)` keys:
      - Kinematics, charge flips, extrapolations, and POCA validity masks + shifts (dx/dy/dz/dchi2).
      - Strict NaN-vs-finite mask checks (NEVER `np.nanmax` silently hiding NaNs!).
      - Exact two-sided McNemar p-values on common paired particles/events.
    """
    k_test, i_test = _dedup_matched_indices(arr_test)
    k_ref, i_ref = _dedup_matched_indices(arr_ref)

    common, idx_t_in_c, idx_r_in_c = np.intersect1d(k_test, k_ref, assume_unique=True, return_indices=True)
    it = i_test[idx_t_in_c]
    ir = i_ref[idx_r_in_c]

    gained_mask = ~np.isin(k_test, common)
    lost_mask = ~np.isin(k_ref, common)
    ig = i_test[gained_mask]
    il = i_ref[lost_mask]

    out: dict[str, Any] = {
        "n_common_matched": int(common.size),
        "n_gained": int(ig.size),
        "n_lost": int(il.size),
        "net_delta": int(ig.size - il.size),
        "n_charge_flips": 0,
        "charge_checked_count": 0,
        "n_truth_p_mismatches": 0,
        "n_nan_mismatches_kin": 0,
        "med_abs_dx0_mm": math.nan,
        "med_abs_dy0_mm": math.nan,
        "med_abs_dz0_mm": math.nan,
        "max_abs_dx0_mm": math.nan,
        "max_abs_dy0_mm": math.nan,
        "max_abs_dz0_mm": math.nan,
        "p95_rel_dp": math.nan,
        "n_rel_dp_gt_1pct": 0,
        "n_rel_dp_gt_10pct": 0,
        "n_extrap_compared": 0,
        "extrap_mask_checked": 0,
        "n_extrap_mask_mismatches": 0,
        "n_extrap_mask_diffs": 0,
        "max_abs_extrap_mm": math.nan,
        "poca_gained": 0,
        "poca_lost": 0,
        "poca_drifted": 0,
    }

    if common.size > 0:
        p_t = arr_test["trk_p0"][it]
        p_r = arr_ref["trk_p0"][ir]
        p_fin_t = np.isfinite(p_t)
        p_fin_r = np.isfinite(p_r)
        nan_mis = int(np.sum(p_fin_t != p_fin_r))
        both_p = p_fin_t & p_fin_r
        if np.any(both_p):
            dp_rel = np.abs(p_t[both_p] - p_r[both_p]) / np.maximum(np.abs(p_r[both_p]), 1e-9)
            out["common_max_abs_rel_dp"] = float(np.max(dp_rel))
            out["common_p95_abs_rel_dp"] = float(np.percentile(dp_rel, 95))
            out["p95_rel_dp"] = out["common_p95_abs_rel_dp"]
            out["common_median_abs_rel_dp"] = float(np.median(dp_rel))
            out["n_rel_dp_gt_1pct"] = int(np.sum(dp_rel > 0.01))
            out["n_rel_dp_gt_10pct"] = int(np.sum(dp_rel > 0.10))
        else:
            out["common_max_abs_rel_dp"] = math.nan
            out["common_p95_abs_rel_dp"] = math.nan
            out["p95_rel_dp"] = math.nan
            out["common_median_abs_rel_dp"] = math.nan

        for coord, out_k, max0_k, med0_k in (
            ("trk_x0", "common_max_abs_dx_mm", "max_abs_dx0_mm", "med_abs_dx0_mm"),
            ("trk_y0", "common_max_abs_dy_mm", "max_abs_dy0_mm", "med_abs_dy0_mm"),
            ("trk_z0", "common_max_abs_dz_mm", "max_abs_dz0_mm", "med_abs_dz0_mm"),
        ):
            va_c = arr_test[coord][it]
            vb_c = arr_ref[coord][ir]
            dmax, mmis, ncmp = _strict_diff_arrays(va_c, vb_c)
            out[out_k] = dmax
            out[max0_k] = dmax
            if ncmp > 0:
                both_c = np.isfinite(va_c) & np.isfinite(vb_c)
                out[med0_k] = float(np.median(np.abs(va_c[both_c] - vb_c[both_c])))
            else:
                out[med0_k] = math.nan
            nan_mis += mmis

        # Verify truth momentum consistency on paired keys
        tp_dmax, tp_mmis, _ = _strict_diff_arrays(arr_test["trk_p_true"][it], arr_ref["trk_p_true"][ir])
        out["n_truth_p_mismatches"] = int(tp_mmis + (1 if (math.isfinite(tp_dmax) and tp_dmax > 1e-3) else 0))
        out["n_nan_mismatches_kin"] = nan_mis

        qt = arr_test["trk_charge"][it]
        qr = arr_ref["trk_charge"][ir]
        q_both = np.isfinite(qt) & np.isfinite(qr)
        out["charge_checked_count"] = int(np.sum(q_both))
        out["n_charge_flips"] = int(np.sum(q_both & (np.sign(qt) != np.sign(qr))))

        # Paired McNemar on charge mis-ID (global & >=1 TeV)
        q_true_r = arr_ref["trk_q_true"][ir]
        p_true_gev_r = arr_ref["trk_p_true"][ir] * 1e-3
        qv = q_both & (np.abs(q_true_r) > 0.5) & (np.abs(qt) > 0.5) & (np.abs(qr) > 0.5)

        def _qmis_mcnemar(mask: np.ndarray) -> dict[str, Any]:
            if not np.any(mask):
                return {"n_common": 0, "both_ok": 0, "both_mis": 0, "improved": 0, "degraded": 0, "p_value": 1.0}
            ok_t = np.sign(qt[mask]) == np.sign(q_true_r[mask])
            ok_r = np.sign(qr[mask]) == np.sign(q_true_r[mask])
            improved = int(np.sum(ok_t & (~ok_r)))
            degraded = int(np.sum((~ok_t) & ok_r))
            return {
                "n_common": int(np.sum(mask)),
                "both_ok": int(np.sum(ok_t & ok_r)),
                "both_mis": int(np.sum((~ok_t) & (~ok_r))),
                "improved": improved,
                "degraded": degraded,
                "p_value": exact_mcnemar_pvalue(improved, degraded),
            }

        out["qmis_mcnemar"] = _qmis_mcnemar(qv)
        out["qmis_ge1TeV_mcnemar"] = _qmis_mcnemar(qv & (p_true_gev_r >= 1000.0))

        # Extrapolation comparison across all targets present in both arms
        max_ex = -1.0
        n_ex_cmp = 0
        ex_mis = 0
        ex_checked = 0
        for tgt in EXTRAP_TARGETS:
            for q in ("X", "Y"):
                ek = f"trk_{q}_at{tgt}"
                if ek in arr_test and ek in arr_ref:
                    ex_checked += int(common.size)
                    dmax, mmis, ncmp = _strict_diff_arrays(
                        arr_test[ek][it], arr_ref[ek][ir], sentinel=EXTRAP_SENTINEL
                    )
                    ex_mis += mmis
                    if ncmp > 0 and math.isfinite(dmax):
                        max_ex = max(max_ex, dmax)
                        n_ex_cmp += ncmp
        out["n_extrap_compared"] = n_ex_cmp
        out["extrap_mask_checked"] = ex_checked
        out["n_extrap_mask_mismatches"] = ex_mis
        out["n_extrap_mask_diffs"] = ex_mis
        out["max_abs_extrap_mm"] = max_ex if n_ex_cmp > 0 else math.nan

    # Fiducial efficiency paired McNemar on common fiducial truth particles
    fid_mask_r = (arr_ref["truth_fid"] == 1) & (arr_ref["truth_p"] > 0) & (np.abs(arr_ref["truth_q"]) > 0)
    fid_idx_r = np.nonzero(fid_mask_r)[0]
    fid_keys_r = np.unique(_make_truth_keys(arr_ref, fid_idx_r)) if fid_idx_r.size else np.empty(0, dtype=TRK_KEY_DTYPE)
    if fid_keys_r.size > 0:
        f_t = np.isin(fid_keys_r, k_test)
        f_r = np.isin(fid_keys_r, k_ref)
        f_gained = int(np.sum(f_t & (~f_r)))
        f_lost = int(np.sum((~f_t) & f_r))
        out["fid_eff_mcnemar"] = {
            "n_fid_common": int(fid_keys_r.size),
            "both_found": int(np.sum(f_t & f_r)),
            "both_missed": int(np.sum((~f_t) & (~f_r))),
            "gained": f_gained,
            "lost": f_lost,
            "p_value": exact_mcnemar_pvalue(f_gained, f_lost),
        }

    # Event-level POCA vertex comparison on common (file_id, entry) keys (fixes N-02!)
    ek_t = _make_evt_keys(arr_test)
    ek_r = _make_evt_keys(arr_ref)
    if ek_t.size > 0 and ek_r.size > 0:
        ut, it_u = np.unique(ek_t, return_index=True)
        ur, ir_u = np.unique(ek_r, return_index=True)
        ec, ec_t, ec_r = np.intersect1d(ut, ur, assume_unique=True, return_indices=True)
        iet = it_u[ec_t]
        ier = ir_u[ec_r]
        vp_t = (arr_test["evt_valid_poca"][iet] == 1) if "evt_valid_poca" in arr_test else np.zeros(ec.size, dtype=bool)
        vp_r = (arr_ref["evt_valid_poca"][ier] == 1) if "evt_valid_poca" in arr_ref else np.zeros(ec.size, dtype=bool)
        vp_both = vp_t & vp_r
        poca_gained = int(np.sum(vp_t & (~vp_r)))
        poca_lost = int(np.sum((~vp_t) & vp_r))
        n_poca_common = int(np.sum(vp_both))
        poca_cmp: dict[str, Any] = {
            "n_common_events": int(ec.size),
            "n_valid_test": int(np.sum(vp_t)),
            "n_valid_ref": int(np.sum(vp_r)),
            "n_common_valid": n_poca_common,
            "n_gained": poca_gained,
            "n_lost": poca_lost,
            "mcnemar_p_value": exact_mcnemar_pvalue(poca_gained, poca_lost),
            "n_drifted": 0,
            "n_nan_mismatches": 0,
            "max_abs_dx_mm": math.nan,
            "max_abs_dy_mm": math.nan,
            "max_abs_dz_mm": math.nan,
            "max_abs_dchi2": math.nan,
        }
        if n_poca_common > 0:
            drifted = np.zeros(n_poca_common, dtype=bool)
            for vk, ok_name in (
                ("evt_vertex_x", "max_abs_dx_mm"),
                ("evt_vertex_y", "max_abs_dy_mm"),
                ("evt_vertex_z", "max_abs_dz_mm"),
                ("evt_vertex_chi2", "max_abs_dchi2"),
            ):
                va = arr_test[vk][iet][vp_both]
                vb = arr_ref[vk][ier][vp_both]
                dmax, mmis, _ = _strict_diff_arrays(va, vb)
                poca_cmp[ok_name] = dmax
                poca_cmp["n_nan_mismatches"] += mmis
                drifted |= (~np.isfinite(va)) | (~np.isfinite(vb)) | (np.abs(va - vb) > 1e-6)
            poca_cmp["n_drifted"] = int(np.sum(drifted))
        out["poca"] = poca_cmp
        out["poca_gained"] = poca_gained
        out["poca_lost"] = poca_lost
        out["poca_drifted"] = poca_cmp["n_drifted"]

    # Strict zero-drift gate covering tracks, charge, NaN masks, extraps, AND POCA vertices!
    poca_info = out.get("poca", {})
    poca_ok = (
        poca_info.get("n_gained", 0) == 0
        and poca_info.get("n_lost", 0) == 0
        and poca_info.get("n_nan_mismatches", 0) == 0
        and (
            poca_info.get("n_common_valid", 0) == 0
            or (
                math.isfinite(poca_info.get("max_abs_dx_mm", math.nan))
                and math.isfinite(poca_info.get("max_abs_dy_mm", math.nan))
                and math.isfinite(poca_info.get("max_abs_dz_mm", math.nan))
                and math.isfinite(poca_info.get("max_abs_dchi2", math.nan))
                and max(
                    poca_info["max_abs_dx_mm"],
                    poca_info["max_abs_dy_mm"],
                    poca_info["max_abs_dz_mm"],
                    poca_info["max_abs_dchi2"],
                )
                < 1e-5
            )
        )
    )
    extrap_ok = out["n_extrap_mask_mismatches"] == 0 and (
        out["n_extrap_compared"] == 0
        or (math.isfinite(out["max_abs_extrap_mm"]) and out["max_abs_extrap_mm"] < 1e-5)
    )
    if common.size > 0:
        kin_ok = (
            ig.size == 0
            and il.size == 0
            and out["n_charge_flips"] == 0
            and out["n_nan_mismatches_kin"] == 0
            and out["n_truth_p_mismatches"] == 0
            and math.isfinite(out["common_max_abs_rel_dp"])
            and out["common_max_abs_rel_dp"] < 1e-6
            and math.isfinite(out["common_max_abs_dx_mm"])
            and math.isfinite(out["common_max_abs_dy_mm"])
            and math.isfinite(out["common_max_abs_dz_mm"])
            and max(out["common_max_abs_dx_mm"], out["common_max_abs_dy_mm"], out["common_max_abs_dz_mm"]) < 1e-6
        )
        out["zero_drift_pass"] = bool(kin_ok and extrap_ok and poca_ok)
    else:
        out["zero_drift_pass"] = False

    # Momentum-binned gained/lost breakdown
    g_p = arr_test["trk_p_true"][ig] * 1e-3 if ig.size else np.empty(0)
    l_p = arr_ref["trk_p_true"][il] * 1e-3 if il.size else np.empty(0)
    gl_bins = {}
    for i, lbl in enumerate(MOM_LABELS):
        ng = int(np.sum((g_p >= MOM_EDGES_GEV[i]) & (g_p < MOM_EDGES_GEV[i + 1])))
        nl = int(np.sum((l_p >= MOM_EDGES_GEV[i]) & (l_p < MOM_EDGES_GEV[i + 1])))
        gl_bins[lbl] = {"gained": ng, "lost": nl, "net": ng - nl}
    out["gained_lost_by_momentum"] = gl_bins
    return out


def compare_overlay_arms(
    recs_test: list[dict[str, Any]],
    recs_ref: list[dict[str, Any]],
) -> dict[str, Any]:
    """Paired event-by-event comparison on P4 2-track overlay shards with exact McNemar p-value.

    Fails `zero_drift_pass` if shard tags differ or `(run, eventID)` alignment differs.
    """
    by_tag_t = {r["meta"]["shard_tag"]: r for r in recs_test}
    by_tag_r = {r["meta"]["shard_tag"]: r for r in recs_ref}
    tags_t = set(by_tag_t)
    tags_r = set(by_tag_r)
    only_t = sorted(tags_t - tags_r)
    only_r = sorted(tags_r - tags_t)
    shard_tags_match = (len(only_t) == 0 and len(only_r) == 0)
    common_tags = sorted(tags_t & tags_r)
    n_common = 0
    both_pass = 0
    both_fail = 0
    improved = 0
    degraded = 0
    n_lt_diff = 0
    event_alignment_ok = True
    alignment_errors: list[str] = []

    for tag in common_tags:
        with np.load(by_tag_t[tag]["npz_path"]) as zt, np.load(by_tag_r[tag]["npz_path"]) as zr:
            pt = zt["evt_pass_c2r"].astype(np.int8)
            pr = zr["evt_pass_c2r"].astype(np.int8)
            lt_t = zt["evt_lt"].astype(np.int32)
            lt_r = zr["evt_lt"].astype(np.int32)
            if pt.size != pr.size:
                event_alignment_ok = False
                alignment_errors.append(f"size_mismatch:{tag}({pt.size}!={pr.size})")
                continue
            if "evt_event_id" in zt and "evt_event_id" in zr:
                et = zt["evt_event_id"].astype(np.int64)
                er = zr["evt_event_id"].astype(np.int64)
                rt = zt["evt_run_number"].astype(np.int64) if "evt_run_number" in zt else np.zeros(et.size, dtype=np.int64)
                rr = zr["evt_run_number"].astype(np.int64) if "evt_run_number" in zr else np.zeros(er.size, dtype=np.int64)
                if not (np.array_equal(rt, rr) and np.array_equal(et, er)):
                    event_alignment_ok = False
                    alignment_errors.append(f"run_event_id_mismatch:{tag}")
                    continue
            n_common += int(pt.size)
            both_pass += int(np.sum((pt == 1) & (pr == 1)))
            both_fail += int(np.sum((pt == 0) & (pr == 0)))
            improved += int(np.sum((pt == 1) & (pr == 0)))
            degraded += int(np.sum((pt == 0) & (pr == 1)))
            n_lt_diff += int(np.sum(lt_t != lt_r))

    return {
        "shard_tags_match": shard_tags_match,
        "tags_only_test": only_t,
        "tags_only_ref": only_r,
        "event_alignment_ok": event_alignment_ok,
        "alignment_errors": alignment_errors,
        "n_common_events": n_common,
        "both_pass": both_pass,
        "both_fail": both_fail,
        "improved": improved,
        "degraded": degraded,
        "net_delta": improved - degraded,
        "n_lt_diff": n_lt_diff,
        "mcnemar_p_value": exact_mcnemar_pvalue(improved, degraded),
        "zero_drift_pass": bool(
            shard_tags_match
            and event_alignment_ok
            and n_common > 0
            and improved == 0
            and degraded == 0
            and n_lt_diff == 0
        ),
    }


def _has_rd_5tuple(z: Any, prefix: str) -> bool:
    return (
        f"{prefix}evt_event_time" in z
        and f"{prefix}evt_event_time_ns" in z
        and f"{prefix}evt_bcid" in z
    )


def _rd_event_keys(z: Any, prefix: str, *, use_5tuple: bool = False) -> np.ndarray:
    ev = z[f"{prefix}evt_event_id"].astype(np.int64)
    rn = (
        z[f"{prefix}evt_run_number"].astype(np.int64)
        if f"{prefix}evt_run_number" in z
        else np.zeros(ev.size, dtype=np.int64)
    )
    if use_5tuple:
        dt = np.dtype([("r", "<i8"), ("e", "<i8"), ("t", "<i8"), ("tns", "<i8"), ("b", "<i8")])
        k = np.empty(ev.size, dtype=dt)
        k["r"] = rn
        k["e"] = ev
        k["t"] = z[f"{prefix}evt_event_time"].astype(np.int64)
        k["tns"] = z[f"{prefix}evt_event_time_ns"].astype(np.int64)
        k["b"] = z[f"{prefix}evt_bcid"].astype(np.int64)
        return k
    dt = np.dtype([("r", "<i8"), ("e", "<i8")])
    k = np.empty(ev.size, dtype=dt)
    k["r"] = rn
    k["e"] = ev
    return k


def _rd_track_keys(z: Any, prefix: str, *, use_5tuple: bool = False) -> np.ndarray:
    n_t = int(z[f"{prefix}trk_p0"].size)
    dt = (
        np.dtype([("r", "<i8"), ("e", "<i8"), ("t", "<i8"), ("tns", "<i8"), ("b", "<i8"), ("c", "<i8")])
        if use_5tuple
        else np.dtype([("r", "<i8"), ("e", "<i8"), ("c", "<i8")])
    )
    k = np.empty(n_t, dtype=dt)
    if n_t == 0:
        return k

    ev_ids = z[f"{prefix}evt_event_id"].astype(np.int64)
    ev_runs = (
        z[f"{prefix}evt_run_number"].astype(np.int64)
        if f"{prefix}evt_run_number" in z
        else np.zeros(ev_ids.size, dtype=np.int64)
    )
    if f"{prefix}trk_evt_idx" in z:
        eidx = z[f"{prefix}trk_evt_idx"].astype(np.int64)
    else:
        eidx = None

    if f"{prefix}trk_run_number" in z:
        tr = z[f"{prefix}trk_run_number"].astype(np.int64)
    elif eidx is not None and ev_runs.size > 0:
        tr = ev_runs[eidx]
    else:
        tr = np.zeros(n_t, dtype=np.int64)

    if f"{prefix}trk_event_id" in z:
        te = z[f"{prefix}trk_event_id"].astype(np.int64)
    elif eidx is not None and ev_ids.size > 0:
        te = ev_ids[eidx]
    else:
        te = np.arange(n_t, dtype=np.int64)

    if f"{prefix}trk_cand_idx" in z:
        tc = z[f"{prefix}trk_cand_idx"].astype(np.int64)
    elif eidx is not None:
        # Derive per-event candidate index deterministically in event order
        tc = np.zeros(n_t, dtype=np.int64)
        seen: dict[int, int] = {}
        for pos_i, ei in enumerate(eidx.tolist()):
            c_i = seen.get(ei, 0)
            tc[pos_i] = c_i
            seen[ei] = c_i + 1
    else:
        tc = np.arange(n_t, dtype=np.int64)

    k["r"] = tr
    k["e"] = te
    k["c"] = tc
    if use_5tuple:
        if f"{prefix}trk_event_time" in z:
            k["t"] = z[f"{prefix}trk_event_time"].astype(np.int64)
            k["tns"] = z[f"{prefix}trk_event_time_ns"].astype(np.int64)
            k["b"] = z[f"{prefix}trk_bcid"].astype(np.int64)
        elif eidx is not None and ev_ids.size > 0:
            k["t"] = z[f"{prefix}evt_event_time"].astype(np.int64)[eidx]
            k["tns"] = z[f"{prefix}evt_event_time_ns"].astype(np.int64)[eidx]
            k["b"] = z[f"{prefix}evt_bcid"].astype(np.int64)[eidx]
        else:
            k["t"] = np.zeros(n_t, dtype=np.int64)
            k["tns"] = np.zeros(n_t, dtype=np.int64)
            k["b"] = np.zeros(n_t, dtype=np.int64)
    return k


def _compare_rd_prefix(
    common_tags: list[str],
    by_tag_t: dict[str, dict[str, Any]],
    by_tag_r: dict[str, dict[str, Any]],
    prefix: str,
    shard_tags_match: bool,
) -> dict[str, Any]:
    """Compare one real-data prefix (`fwd_` or `merge_`) aligned strictly by 5-tuple
    `(run, eventID, eventTime, eventTimeNSOffset, BCID)` when present (falling back cleanly
    to `(run, eventID)` on legacy archived NPZs) and per-event `cand_idx`."""
    n_common_ev = 0
    n_common_tracks = 0
    n_ev_only_t = 0
    n_ev_only_r = 0
    n_trk_cnt_diff = 0
    max_dp_rel = math.nan
    drel_chunks: list[np.ndarray] = []
    max_dpos = math.nan
    max_dx0 = math.nan
    max_dy0 = math.nan
    max_dz0 = math.nan
    n_charge_flips = 0
    charge_checked_count = 0
    n_extrap_mask_diffs = 0
    extrap_mask_checked = 0
    max_poca_diff = math.nan
    n_poca_common = 0
    n_poca_mismatch = 0
    compared_any = False
    compared_tracks_any = False
    event_alignment_ok = True
    track_alignment_ok = True
    presence_mismatch = False
    n_shards_with_prefix = 0
    n_shards_5tuple = 0

    for tag in common_tags:
        with np.load(by_tag_t[tag]["npz_path"]) as zt, np.load(by_tag_r[tag]["npz_path"]) as zr:
            has_t = f"{prefix}trk_p0" in zt and f"{prefix}evt_event_id" in zt
            has_r = f"{prefix}trk_p0" in zr and f"{prefix}evt_event_id" in zr
            if has_t != has_r:
                presence_mismatch = True
                continue
            if not has_t:
                continue
            n_shards_with_prefix += 1

            use_5tuple = _has_rd_5tuple(zt, prefix) and _has_rd_5tuple(zr, prefix)
            if use_5tuple:
                n_shards_5tuple += 1

            ekt = _rd_event_keys(zt, prefix, use_5tuple=use_5tuple)
            ekr = _rd_event_keys(zr, prefix, use_5tuple=use_5tuple)
            ut, it_u = np.unique(ekt, return_index=True)
            ur, ir_u = np.unique(ekr, return_index=True)
            if ut.size != ekt.size or ur.size != ekr.size:
                event_alignment_ok = False
            ec, ec_t, ec_r = np.intersect1d(ut, ur, assume_unique=True, return_indices=True)
            n_common_ev += int(ec.size)
            n_ev_only_t += int(ut.size - ec.size)
            n_ev_only_r += int(ur.size - ec.size)
            if ec.size == 0:
                continue
            compared_any = True
            iet = it_u[ec_t]
            ier = ir_u[ec_r]
            if f"{prefix}evt_n_long" in zt and f"{prefix}evt_n_long" in zr:
                n_trk_cnt_diff += int(np.sum(zt[f"{prefix}evt_n_long"][iet] != zr[f"{prefix}evt_n_long"][ier]))

            # Compare POCA on aligned common events
            vc_t = zt[f"{prefix}evt_vertex_chi2"][iet] if f"{prefix}evt_vertex_chi2" in zt else np.full(ec.size, math.nan)
            vc_r = zr[f"{prefix}evt_vertex_chi2"][ier] if f"{prefix}evt_vertex_chi2" in zr else np.full(ec.size, math.nan)
            vp_t = np.isfinite(vc_t) & (vc_t >= 0.0)
            vp_r = np.isfinite(vc_r) & (vc_r >= 0.0)
            n_poca_mismatch += int(np.sum(vp_t != vp_r))
            vboth = vp_t & vp_r
            if np.any(vboth):
                n_poca_common += int(np.sum(vboth))
                for vk in (
                    f"{prefix}evt_vertex_x",
                    f"{prefix}evt_vertex_y",
                    f"{prefix}evt_vertex_z",
                    f"{prefix}evt_vertex_chi2",
                ):
                    if vk in zt and vk in zr:
                        dmax, mmis, _ = _strict_diff_arrays(zt[vk][iet][vboth], zr[vk][ier][vboth])
                        n_poca_mismatch += mmis
                        if math.isfinite(dmax):
                            max_poca_diff = dmax if not math.isfinite(max_poca_diff) else max(max_poca_diff, dmax)
                        else:
                            n_poca_mismatch += 1

            # Strict track alignment & kinematics check on event key + cand_idx
            tkt = _rd_track_keys(zt, prefix, use_5tuple=use_5tuple)
            tkr = _rd_track_keys(zr, prefix, use_5tuple=use_5tuple)
            if tkt.size == 0 and tkr.size == 0:
                continue
            ord_t = np.argsort(tkt, kind="mergesort")
            ord_r = np.argsort(tkr, kind="mergesort")
            tkt_s = tkt[ord_t]
            tkr_s = tkr[ord_r]
            if (
                tkt.size != tkr.size
                or np.unique(tkt_s).size != tkt_s.size
                or np.unique(tkr_s).size != tkr_s.size
                or not np.array_equal(tkt_s, tkr_s)
            ):
                track_alignment_ok = False
                continue

            compared_tracks_any = True
            n_common_tracks += int(tkt.size)
            pt = zt[f"{prefix}trk_p0"][ord_t]
            pr = zr[f"{prefix}trk_p0"][ord_r]
            fin_t = np.isfinite(pt)
            fin_r = np.isfinite(pr)
            if not np.array_equal(fin_t, fin_r) or not np.all(fin_t):
                track_alignment_ok = False
                max_dp_rel = math.nan
            else:
                drel = np.abs(pt - pr) / np.maximum(np.abs(pr), 1e-9)
                drel_chunks.append(drel)
                dmax_p = float(np.max(drel))
                if track_alignment_ok:
                    max_dp_rel = dmax_p if not math.isfinite(max_dp_rel) else max(max_dp_rel, dmax_p)
            for ck, cslot in ((f"{prefix}trk_x0", "x0"), (f"{prefix}trk_y0", "y0"), (f"{prefix}trk_z0", "z0")):
                dmax, mmis, ncmp = _strict_diff_arrays(zt[ck][ord_t], zr[ck][ord_r])
                if mmis > 0 or ncmp != tkt.size or not math.isfinite(dmax):
                    track_alignment_ok = False
                    max_dpos = math.nan
                    if cslot == "x0":
                        max_dx0 = math.nan
                    elif cslot == "y0":
                        max_dy0 = math.nan
                    else:
                        max_dz0 = math.nan
                elif track_alignment_ok:
                    max_dpos = dmax if not math.isfinite(max_dpos) else max(max_dpos, dmax)
                    if cslot == "x0":
                        max_dx0 = dmax if not math.isfinite(max_dx0) else max(max_dx0, dmax)
                    elif cslot == "y0":
                        max_dy0 = dmax if not math.isfinite(max_dy0) else max(max_dy0, dmax)
                    else:
                        max_dz0 = dmax if not math.isfinite(max_dz0) else max(max_dz0, dmax)
            if f"{prefix}trk_charge" in zt and f"{prefix}trk_charge" in zr:
                qt = zt[f"{prefix}trk_charge"][ord_t]
                qr = zr[f"{prefix}trk_charge"][ord_r]
                qb = np.isfinite(qt) & np.isfinite(qr)
                charge_checked_count += int(np.sum(qb))
                n_charge_flips += int(np.sum(qb & (np.sign(qt) != np.sign(qr))))
                if not np.all(qb):
                    n_charge_flips += int(np.sum(~qb))
            for tgt in EXTRAP_TARGETS:
                for q in ("X", "Y"):
                    ek = f"{prefix}trk_{q}_at{tgt}"
                    if ek in zt and ek in zr:
                        extrap_mask_checked += int(tkt.size)
                        _, mmis_e, _ = _strict_diff_arrays(zt[ek][ord_t], zr[ek][ord_r], sentinel=EXTRAP_SENTINEL)
                        n_extrap_mask_diffs += mmis_e

    poca_ok = n_poca_mismatch == 0 and (
        n_poca_common == 0 or (math.isfinite(max_poca_diff) and max_poca_diff < 1e-5)
    )
    zero_drift = bool(
        shard_tags_match
        and not presence_mismatch
        and compared_any
        and event_alignment_ok
        and track_alignment_ok
        and compared_tracks_any
        and n_ev_only_t == 0
        and n_ev_only_r == 0
        and n_trk_cnt_diff == 0
        and n_charge_flips == 0
        and n_extrap_mask_diffs == 0
        and poca_ok
        and math.isfinite(max_dp_rel)
        and max_dp_rel < 1e-6
        and math.isfinite(max_dpos)
        and max_dpos < 1e-6
    )
    event_key_fields = (
        ["run", "eventID", "eventTime", "eventTimeNSOffset", "BCID"]
        if (n_shards_with_prefix > 0 and n_shards_5tuple == n_shards_with_prefix)
        else ["run", "eventID"]
    )
    if track_alignment_ok and drel_chunks:
        all_drel = np.concatenate(drel_chunks)
        median_dp_rel = float(np.median(all_drel))
        p95_dp_rel = float(np.percentile(all_drel, 95))
    else:
        median_dp_rel = math.nan
        p95_dp_rel = math.nan
    return {
        "shard_tags_match": shard_tags_match,
        "n_shards_compared": n_shards_with_prefix,
        "event_key_fields": event_key_fields,
        "presence_mismatch": presence_mismatch,
        "event_alignment_ok": event_alignment_ok,
        "track_alignment_ok": track_alignment_ok,
        "compared_tracks_any": compared_tracks_any,
        "n_common_events": n_common_ev,
        "n_common_tracks": n_common_tracks,
        "n_events_only_test": n_ev_only_t,
        "n_events_only_ref": n_ev_only_r,
        "n_track_count_diffs": n_trk_cnt_diff,
        "max_abs_rel_dp": max_dp_rel,
        "median_abs_rel_dp": median_dp_rel,
        "p95_abs_rel_dp": p95_dp_rel,
        "max_abs_dpos_mm": max_dpos,
        "max_abs_dx0_mm": max_dx0,
        "max_abs_dy0_mm": max_dy0,
        "max_abs_dz0_mm": max_dz0,
        "n_charge_flips": n_charge_flips,
        "charge_checked_count": charge_checked_count,
        "n_extrap_mask_diffs": n_extrap_mask_diffs,
        "extrap_mask_checked": extrap_mask_checked,
        "n_poca_common": n_poca_common,
        "n_poca_mismatches": n_poca_mismatch,
        "max_abs_poca_diff": max_poca_diff,
        "zero_drift_pass": zero_drift,
    }


def compare_real_data_arms(
    recs_test: list[dict[str, Any]],
    recs_ref: list[dict[str, Any]],
) -> dict[str, Any]:
    """Paired event-by-event comparison on P5 real-data shards keyed strictly by `(run, eventID)`
    and `(run, eventID, cand_idx)`, including 4-station `merge_` comparison (e.g. Run 015849)."""
    by_tag_t = {r["meta"]["shard_tag"]: r for r in recs_test}
    by_tag_r = {r["meta"]["shard_tag"]: r for r in recs_ref}
    tags_t = set(by_tag_t)
    tags_r = set(by_tag_r)
    only_t = sorted(tags_t - tags_r)
    only_r = sorted(tags_r - tags_t)
    shard_tags_match = (len(only_t) == 0 and len(only_r) == 0)
    common_tags = sorted(tags_t & tags_r)

    fwd_res = _compare_rd_prefix(common_tags, by_tag_t, by_tag_r, "fwd_", shard_tags_match)
    merge_res = _compare_rd_prefix(common_tags, by_tag_t, by_tag_r, "merge_", shard_tags_match)
    has_merge = (merge_res["n_shards_compared"] > 0) or merge_res["presence_mismatch"]
    merge_ok = (not has_merge) or merge_res["zero_drift_pass"]

    out = {
        **fwd_res,
        "shard_tags_match": shard_tags_match,
        "tags_only_test": only_t,
        "tags_only_ref": only_r,
        "zero_drift_pass": bool(fwd_res["zero_drift_pass"] and merge_ok),
    }
    if has_merge:
        out["merge"] = merge_res
    return out


def _classify_roundtrip_category(rt_entry: dict[str, Any]) -> str:
    rt = rt_entry.get("roundtrip") or {}
    cat = rt.get("roundtrip_category")
    if cat in ("mc_poca", "real_data_extrap_only", "mc_extrap_only"):
        return str(cat)
    if rt.get("expect_poca") or rt.get("poca_applicable"):
        return "mc_poca"
    mode = str(rt_entry.get("mode", ""))
    if mode.startswith("mc_"):
        return "mc_extrap_only"
    return "real_data_extrap_only"


def _summarize_roundtrips(rt_entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize roundtrip checks separating MC POCA (`mc_poca`) from real-data extrap-only
    (`real_data_extrap_only`) and reporting explicit covariance status without substring false positives."""
    n_total = 0
    n_passed = 0
    n_mc_poca = 0
    n_mc_poca_passed = 0
    n_real_data_extrap_only = 0
    n_real_data_extrap_only_passed = 0
    n_other = 0
    n_other_passed = 0
    max_real_cov_branches = 0
    total_compared_cov = 0
    saw_explicit_cov_status = False

    for entry in rt_entries:
        rt = entry.get("roundtrip")
        if not isinstance(rt, dict):
            continue
        n_total += 1
        passed = bool(rt.get("roundtrip_pass", False))
        if passed:
            n_passed += 1
        cat = _classify_roundtrip_category(entry)
        if cat == "mc_poca":
            n_mc_poca += 1
            if passed:
                n_mc_poca_passed += 1
        elif cat == "real_data_extrap_only":
            n_real_data_extrap_only += 1
            if passed:
                n_real_data_extrap_only_passed += 1
        else:
            n_other += 1
            if passed:
                n_other_passed += 1

        if "cov_status" in rt or "n_real_cov_branches" in rt:
            saw_explicit_cov_status = True
            n_rb = int(rt.get("n_real_cov_branches") or 0)
            max_real_cov_branches = max(max_real_cov_branches, n_rb)
            if n_rb > 0:
                total_compared_cov += int(rt.get("n_compared_cov") or 0)

    if max_real_cov_branches > 0:
        cov_status = "measured"
    elif saw_explicit_cov_status or n_total == 0:
        cov_status = "not_in_ntuple"
    else:
        cov_status = "not_in_ntuple"

    return {
        "n_total": n_total,
        "n_passed": n_passed,
        "n_mc_poca": n_mc_poca,
        "n_mc_poca_passed": n_mc_poca_passed,
        "n_real_data_extrap_only": n_real_data_extrap_only,
        "n_real_data_extrap_only_passed": n_real_data_extrap_only_passed,
        "n_other": n_other,
        "n_other_passed": n_other_passed,
        "n_real_cov_branches": max_real_cov_branches,
        "n_compared_cov": total_compared_cov,
        "cov_status": cov_status,
    }


def _resolve_expected_shards_for_gates(
    summary: dict[str, Any],
    *,
    expected_shards: list[dict[str, Any]] | None = None,
    expected_shards_per_arm: int | None = None,
) -> list[dict[str, Any]] | None:
    if expected_shards is not None:
        return list(expected_shards)
    if isinstance(summary.get("expected_shards"), list) and summary["expected_shards"]:
        return list(summary["expected_shards"])
    suite = summary.get("suite")
    if isinstance(suite, str) and suite in ("v2_part1", "v2_part2", "v1_pilot", "v3_core", "v3_mrd", "v3_b1ift", "v4_aligned_mat"):
        _, suite_shards = build_suite_shards(suite)
        exp_n = expected_shards_per_arm if expected_shards_per_arm is not None else summary.get("expected_shards_per_arm")
        if exp_n is None or int(exp_n) == len(suite_shards):
            return suite_shards
    return None


def evaluate_strict_gates(
    summary: dict[str, Any],
    *,
    expected_arms: list[str] | None = None,
    expected_shards_per_arm: int | None = None,
    expected_shards: list[dict[str, Any]] | None = None,
    check_branch_mismatches: bool = False,
) -> list[str]:
    """Evaluate all fail-closed validation gates deriving exact required sets from the
    frozen suite/manifest (arms, shard tags, input files, skip/nevents, directions
    `fwd_`/`bwd_`/`merge_`, required roundtrips per rotatable arm, required pairwise
    comparisons, empty/missing logs, terminal completion, refit counter closure/presence,
    and zero-drift gates).

    Any non-empty list causes `--strict-gates` to exit with a non-zero code!
    """
    violations: list[str] = []
    arms_dict = summary.get("arms", {})

    if len(arms_dict) == 0:
        violations.append("no_arms_loaded")

    for bad_arm, bad_info in (summary.get("failed_only_arms") or {}).items():
        violations.append(f"failed_only_arm:{bad_arm}({bad_info})")

    eff_expected_arms: list[str] | None = (
        list(expected_arms)
        if expected_arms is not None
        else (
            list(summary["expected_arms"])
            if isinstance(summary.get("expected_arms"), list) and summary["expected_arms"]
            else None
        )
    )
    if eff_expected_arms is None and isinstance(summary.get("suite"), str):
        try:
            eff_expected_arms = list(build_suite_shards(summary["suite"])[0])
        except ValueError:
            eff_expected_arms = None

    eff_expected_shards_n = (
        int(expected_shards_per_arm)
        if expected_shards_per_arm is not None
        else (
            int(summary["expected_shards_per_arm"])
            if summary.get("expected_shards_per_arm") is not None
            else None
        )
    )
    eff_expected_shards = _resolve_expected_shards_for_gates(
        summary,
        expected_shards=expected_shards,
        expected_shards_per_arm=eff_expected_shards_n,
    )
    if eff_expected_shards_n is None and eff_expected_shards is not None:
        eff_expected_shards_n = len(eff_expected_shards)

    if eff_expected_arms:
        for a in eff_expected_arms:
            if a not in arms_dict:
                violations.append(f"missing_arm:{a}")

    exp_shard_by_tag = (
        {str(s["shard_tag"]): s for s in eff_expected_shards}
        if eff_expected_shards is not None
        else {}
    )
    req_rt_shards = (
        {str(s["shard_tag"]): s for s in eff_expected_shards if s.get("run_roundtrip")}
        if eff_expected_shards is not None
        else {}
    )

    for arm, a_data in arms_dict.items():
        if eff_expected_shards_n is not None:
            n_ok = int(a_data.get("n_shards_ok", 0) or 0)
            if n_ok < eff_expected_shards_n:
                violations.append(f"missing_shards:{arm}({n_ok}/{eff_expected_shards_n})")
            elif n_ok > eff_expected_shards_n:
                violations.append(f"extra_shards:{arm}({n_ok}/{eff_expected_shards_n})")
        if a_data.get("n_failed_or_incomplete_shards", 0) > 0:
            violations.append(
                f"incomplete_or_failed_shards:{arm}({a_data['n_failed_or_incomplete_shards']})"
            )
            for bad_item in a_data.get("failed_or_incomplete_shards") or []:
                if isinstance(bad_item, dict):
                    rsn = str(bad_item.get("reason", ""))
                    if rsn.startswith("arm_mismatch") or rsn.startswith("shard_tag_mismatch"):
                        violations.append(
                            f"shard_identity_mismatch:{arm}:{bad_item.get('shard_tag')}:{rsn}"
                        )
        if a_data.get("n_missing_log_summary", 0) > 0:
            violations.append(
                f"missing_log_summary:{arm}({a_data['n_missing_log_summary']})"
            )
        if a_data.get("n_missing_logs", 0) > 0:
            violations.append(f"missing_logs:{arm}({a_data['n_missing_logs']})")
        if a_data.get("n_empty_logs", 0) > 0:
            violations.append(f"empty_logs:{arm}({a_data['n_empty_logs']})")
        if a_data.get("n_terminal_failures", 0) > 0:
            violations.append(f"terminal_not_ok:{arm}({a_data['n_terminal_failures']})")
        if a_data.get("n_refit_closure_failures", 0) > 0:
            violations.append(
                f"refit_closure_fail:{arm}({a_data['n_refit_closure_failures']})"
            )
        if (
            ARM_SPECS.get(arm, {}).get("refit_counters_supported", False)
            and a_data.get("n_refit_closure_missing", 0) > 0
        ):
            violations.append(
                f"missing_refit_counters:{arm}({a_data['n_refit_closure_missing']})"
            )
        arm_branch_sync_supported = (
            bool(ARM_SPECS[arm].get("branch_sync_supported", False))
            if arm in ARM_SPECS
            else bool(a_data.get("branch_sync_supported", False))
        )
        if (
            check_branch_mismatches
            and arm_branch_sync_supported
            and a_data.get("total_branch_length_mismatches", 0) > 0
        ):
            violations.append(
                f"branch_length_mismatches:{arm}({a_data['total_branch_length_mismatches']})"
            )

        # Always verify shard identity AND frame sanity on shard_specs_observed when present
        obs_specs = a_data.get("shard_specs_observed")
        if isinstance(obs_specs, dict):
            for ob_tag, ob in sorted(obs_specs.items()):
                if not isinstance(ob, dict):
                    continue
                if "arm" in ob and ob["arm"] != arm:
                    violations.append(
                        f"shard_identity_mismatch:{arm}:{ob_tag}:arm(meta={ob['arm']},dir={arm})"
                    )
                if "shard_tag" in ob and ob["shard_tag"] != ob_tag:
                    violations.append(
                        f"shard_identity_mismatch:{arm}:{ob_tag}:shard_tag(meta={ob['shard_tag']},dir={ob_tag})"
                    )
                # Frame sanity gate (P1-3): catches (z, y, -x) axis swap & propagator sentinel blowup!
                if ob.get("mode") != "overlay" and isinstance(ob.get("frame_sanity"), dict):
                    for dname in ("fwd", "bwd", "merge"):
                        fs = ob["frame_sanity"].get(dname)
                        if not isinstance(fs, dict):
                            continue
                        n_trk_fs = int(fs.get("n_tracks") or 0)
                        if n_trk_fs < 20:
                            continue
                        med_x0 = _to_float(fs.get("median_abs_x0_mm"))
                        if not math.isfinite(med_x0) or med_x0 > 200.0:
                            violations.append(
                                f"frame_sanity_fail:{arm}:{ob_tag}:{dname}:median_abs_x0_mm={med_x0}"
                            )
                        frac_r95 = _to_float(fs.get("frac_rmax_lt_95"))
                        if not math.isfinite(frac_r95) or frac_r95 <= 0.0:
                            violations.append(
                                f"frame_sanity_fail:{arm}:{ob_tag}:{dname}:frac_rmax_lt_95={frac_r95}"
                            )
                        frac_sent_raw = fs.get("frac_all_extrap_sentinel")
                        if frac_sent_raw is not None or int(fs.get("n_extrap_x_branches") or 0) > 0:
                            frac_sent = _to_float(frac_sent_raw)
                            if not math.isfinite(frac_sent) or frac_sent > 0.25:
                                violations.append(
                                    f"frame_sanity_fail:{arm}:{ob_tag}:{dname}:frac_all_extrap_sentinel={frac_sent}"
                                )

        # Exact expected shard tags, input_file, skip, nevents, and per-shard directions when suite/manifest frozen
        if exp_shard_by_tag:
            obs_tags_list = a_data.get("loaded_shard_tags")
            obs_tags: set[str] | None = None
            if not isinstance(obs_tags_list, list):
                violations.append(f"missing_loaded_shard_tags:{arm}")
            else:
                obs_tags = set(obs_tags_list)
                exp_tags = set(exp_shard_by_tag)
                if len(obs_tags_list) != len(obs_tags):
                    violations.append(f"duplicate_shard_tags:{arm}")
                for miss_tag in sorted(exp_tags - obs_tags):
                    violations.append(f"missing_shard_tag:{arm}:{miss_tag}")
                for extra_tag in sorted(obs_tags - exp_tags):
                    violations.append(f"extra_unexpected_shard:{arm}:{extra_tag}")

            expect_merge_native = bool(ARM_SPECS.get(arm, {}).get("expect_merge_native", False))
            is_legacy_v1 = (summary.get("suite") == "v1_pilot")
            if not isinstance(obs_specs, dict):
                violations.append(f"missing_shard_specs_observed:{arm}")
            else:
                for extra_spec_tag in sorted(set(obs_specs) - set(exp_shard_by_tag)):
                    if obs_tags is None or extra_spec_tag not in obs_tags:
                        violations.append(f"extra_unexpected_shard:{arm}:{extra_spec_tag}")
                for tag, exp_s in sorted(exp_shard_by_tag.items()):
                    if tag not in obs_specs:
                        if obs_tags is None or tag in obs_tags:
                            violations.append(f"missing_shard_spec:{arm}:{tag}")
                        continue
                    ob = obs_specs[tag]
                    if not isinstance(ob, dict):
                        violations.append(f"invalid_shard_spec:{arm}:{tag}")
                        continue
                    if exp_s.get("input_file"):
                        obs_inp = ob.get("input_file")
                        if not isinstance(obs_inp, str) or not obs_inp.strip():
                            if not is_legacy_v1:
                                violations.append(f"shard_spec_missing:{arm}:{tag}:input_file")
                        elif obs_inp != exp_s["input_file"]:
                            violations.append(f"shard_spec_mismatch:{arm}:{tag}:input_file")
                    if exp_s.get("skip") is not None:
                        obs_skip = ob.get("skip")
                        if obs_skip is None:
                            if not is_legacy_v1:
                                violations.append(f"shard_spec_missing:{arm}:{tag}:skip")
                        elif int(obs_skip) != int(exp_s["skip"]):
                            violations.append(f"shard_spec_mismatch:{arm}:{tag}:skip")
                    if exp_s.get("nevents") is not None:
                        obs_nev = ob.get("nevents_requested", ob.get("nevents"))
                        if obs_nev is None:
                            if not is_legacy_v1:
                                violations.append(f"shard_spec_missing:{arm}:{tag}:nevents")
                        elif int(obs_nev) != int(exp_s["nevents"]):
                            violations.append(f"shard_spec_mismatch:{arm}:{tag}:nevents")

                    # Per-shard direction completeness for EVERY expected MC & merge real-data shard!
                    if exp_s.get("mode") in ("mc_3st", "mc_4st"):
                        if ob.get("has_fwd") is False:
                            violations.append(f"missing_shard_direction:{arm}:{tag}:fwd")
                        if exp_s.get("run_bwd", True) and ob.get("has_bwd") is not True:
                            violations.append(f"missing_shard_direction:{arm}:{tag}:bwd")
                        if (
                            expect_merge_native
                            and exp_s.get("run_merge", exp_s.get("mode") == "mc_4st")
                            and ob.get("has_merge") is not True
                        ):
                            violations.append(f"missing_shard_direction:{arm}:{tag}:merge")
                    elif exp_s.get("mode") == "real_data":
                        if expect_merge_native and exp_s.get("run_merge") and ob.get("has_merge") is not True:
                            violations.append(f"missing_shard_direction:{arm}:{tag}:merge")

            # Required directions (fwd_, bwd_, merge_) per frozen shard spec
            has_mu3 = [s for s in eff_expected_shards if s["mode"] == "mc_3st" and s["group"] in ("P1", "P2")]
            has_mu4 = [s for s in eff_expected_shards if s["mode"] == "mc_4st" and s["group"] in ("P1", "P2")]
            has_dp = [s for s in eff_expected_shards if s["group"] == "P3"]
            has_had = [s for s in eff_expected_shards if s["mode"] == "mc_3st" and s["group"] == "P5"]
            has_ov = [s for s in eff_expected_shards if s["mode"] == "overlay"]
            has_rd = [s for s in eff_expected_shards if s["mode"] == "real_data"]

            req_dir_keys: list[str] = []
            if has_mu3:
                req_dir_keys.append("mc_3st_muons")
                if any(s.get("run_bwd", True) for s in has_mu3):
                    req_dir_keys.append("mc_3st_muons_bwd")
            if has_mu4:
                req_dir_keys.append("mc_4st_muons")
                if any(s.get("run_bwd", True) for s in has_mu4):
                    req_dir_keys.append("mc_4st_muons_bwd")
                if expect_merge_native and any(s.get("run_merge", True) for s in has_mu4):
                    req_dir_keys.append("mc_4st_muons_merge")
            if has_dp:
                req_dir_keys.append("mc_3st_dark_photon")
                if any(s.get("run_bwd", True) for s in has_dp):
                    req_dir_keys.append("mc_3st_dark_photon_bwd")
            if has_had:
                req_dir_keys.append("mc_3st_hadronic_p5")
                if any(s.get("run_bwd", True) for s in has_had):
                    req_dir_keys.append("mc_3st_hadronic_p5_bwd")
            for dk in req_dir_keys:
                g_dir = a_data.get(dk)
                if not isinstance(g_dir, dict) or g_dir.get("n_events", 0) <= 0:
                    violations.append(f"missing_direction:{arm}:{dk}")
            if has_ov:
                ov_d = a_data.get("overlay")
                if not isinstance(ov_d, dict) or ov_d.get("n_events", 0) <= 0:
                    violations.append(f"missing_direction:{arm}:overlay")
            if has_rd:
                rd_list = a_data.get("real_data")
                if not isinstance(rd_list, list) or len(rd_list) < len(has_rd):
                    violations.append(f"missing_direction:{arm}:real_data")
                elif expect_merge_native:
                    rd_by_tag = {str(x.get("shard_tag")): x for x in rd_list}
                    for s in has_rd:
                        if s.get("run_merge"):
                            rd_item = rd_by_tag.get(s["shard_tag"])
                            if rd_item is None or rd_item.get("n_tracks_merge") is None:
                                violations.append(f"missing_direction:{arm}:real_data_merge:{s['shard_tag']}")

        # Check for NaN headline metrics in present MC groups
        for grp_k in ("mc_3st_muons", "mc_4st_muons", "mc_3st_dark_photon", "mc_3st_hadronic_p5"):
            g = a_data.get(grp_k)
            if g and g.get("n_events", 0) > 0:
                if g.get("n_duplicate_shard_events", 0) > 0:
                    violations.append(f"duplicate_shard_events:{arm}:{grp_k}({g['n_duplicate_shard_events']})")
                for mk in ("fid_eff_pct", "qmis_pct"):
                    val = g.get(mk)
                    if val is None or (isinstance(val, float) and math.isnan(val)):
                        if not (mk == "qmis_pct" and g.get("qmis_n", 0) == 0):
                            violations.append(f"nan_metric:{arm}:{grp_k}:{mk}")

        # Check all cross-frame roundtrip verdicts AND exact required roundtrip shard tags per rotatable arm
        rt_entries = a_data.get("roundtrip_checks", [])
        rt_by_tag: dict[str, dict[str, Any]] = {}
        for rt_entry in rt_entries:
            tag = str(rt_entry.get("shard_tag", ""))
            rt = rt_entry.get("roundtrip")
            if rt is not None:
                rt_by_tag[tag] = rt
                if not rt.get("roundtrip_pass", False):
                    violations.append(
                        f"roundtrip_fail:{arm}:{tag}:{rt.get('failure_reasons')}"
                    )
        if req_rt_shards and is_rotatable_roundtrip_arm(arm):
            for tag, s_spec in sorted(req_rt_shards.items()):
                if tag not in rt_by_tag:
                    violations.append(f"missing_roundtrip:{arm}:{tag}")
                elif s_spec.get("expect_poca_roundtrip") and int(rt_by_tag[tag].get("n_valid_poca_common") or 0) < 1:
                    violations.append(f"roundtrip_missing_poca:{arm}:{tag}")

    # Exact required pairwise comparison keys AND expected shared sub-groups for all expected/present arm pairs!
    pw = summary.get("pairwise_comparisons")
    arm_set = set(eff_expected_arms) if eff_expected_arms else set(arms_dict.keys())
    required_pair_tuples = [
        (t_arm, r_arm, f"{t_arm}_vs_{r_arm}")
        for t_arm, r_arm, _ in COMPARISON_PAIRS
        if t_arm in arm_set and r_arm in arm_set
    ]
    if required_pair_tuples:
        if not isinstance(pw, dict) or len(pw) == 0:
            violations.append("missing_pairwise_comparisons")
        for t_arm, r_arm, pk in required_pair_tuples:
            if not isinstance(pw, dict) or pk not in pw or not isinstance(pw[pk], dict) or len(pw[pk]) <= 1:
                violations.append(f"missing_pairwise_comparison:{pk}")
                continue
            exp_subgroups: set[str] = set()
            if eff_expected_shards is not None:
                s_mu3 = [s for s in eff_expected_shards if s["mode"] == "mc_3st" and s["group"] in ("P1", "P2")]
                s_mu4 = [s for s in eff_expected_shards if s["mode"] == "mc_4st" and s["group"] in ("P1", "P2")]
                s_dp = [s for s in eff_expected_shards if s["group"] == "P3"]
                s_had = [s for s in eff_expected_shards if s["mode"] == "mc_3st" and s["group"] == "P5"]
                s_ov = [s for s in eff_expected_shards if s["mode"] == "overlay"]
                s_rd = [s for s in eff_expected_shards if s["mode"] == "real_data"]
                if s_mu3:
                    exp_subgroups.add("mc_3st_muons")
                    if any(s.get("run_bwd", True) for s in s_mu3):
                        exp_subgroups.add("mc_3st_muons_bwd")
                if s_mu4:
                    exp_subgroups.add("mc_4st_muons")
                    if any(s.get("run_bwd", True) for s in s_mu4):
                        exp_subgroups.add("mc_4st_muons_bwd")
                    both_merge_native = (
                        bool(ARM_SPECS.get(t_arm, {}).get("expect_merge_native", False))
                        and bool(ARM_SPECS.get(r_arm, {}).get("expect_merge_native", False))
                    )
                    if both_merge_native and any(s.get("run_merge", True) for s in s_mu4):
                        exp_subgroups.add("mc_4st_muons_merge")
                if s_dp:
                    exp_subgroups.add("mc_3st_dark_photon")
                    if any(s.get("run_bwd", True) for s in s_dp):
                        exp_subgroups.add("mc_3st_dark_photon_bwd")
                if s_had:
                    exp_subgroups.add("mc_3st_hadronic_p5")
                    if any(s.get("run_bwd", True) for s in s_had):
                        exp_subgroups.add("mc_3st_hadronic_p5_bwd")
                if s_ov:
                    exp_subgroups.add("overlay")
                if s_rd:
                    exp_subgroups.add("real_data")
                    if any("fasernu05" not in str(s.get("shard_tag", "")) for s in s_rd):
                        exp_subgroups.add("real_data_fasernu04")
                        exp_subgroups.add("real_data_fasernu04_fwd")
                    if any("fasernu05" in str(s.get("shard_tag", "")) for s in s_rd):
                        exp_subgroups.add("real_data_fasernu05")

            # Union with actual shared groups present on both arms in arms_dict
            ta = arms_dict.get(t_arm)
            ra = arms_dict.get(r_arm)
            if isinstance(ta, dict) and isinstance(ra, dict):
                for gk in MC_PAIRWISE_KEYS:
                    if (
                        isinstance(ta.get(gk), dict)
                        and ta[gk].get("n_events", 0) > 0
                        and isinstance(ra.get(gk), dict)
                        and ra[gk].get("n_events", 0) > 0
                    ):
                        exp_subgroups.add(gk)
                if (
                    isinstance(ta.get("overlay"), dict)
                    and ta["overlay"].get("n_events", 0) > 0
                    and isinstance(ra.get("overlay"), dict)
                    and ra["overlay"].get("n_events", 0) > 0
                ):
                    exp_subgroups.add("overlay")
                rd_t = ta.get("real_data")
                rd_r = ra.get("real_data")
                if isinstance(rd_t, list) and rd_t and isinstance(rd_r, list) and rd_r:
                    exp_subgroups.add("real_data")
                    if (
                        any("fasernu05" not in str(x.get("shard_tag", "")) for x in rd_t)
                        and any("fasernu05" not in str(x.get("shard_tag", "")) for x in rd_r)
                    ):
                        exp_subgroups.add("real_data_fasernu04")
                        exp_subgroups.add("real_data_fasernu04_fwd")
                    if (
                        any("fasernu05" in str(x.get("shard_tag", "")) for x in rd_t)
                        and any("fasernu05" in str(x.get("shard_tag", "")) for x in rd_r)
                    ):
                        exp_subgroups.add("real_data_fasernu05")

            for sub_k in sorted(exp_subgroups):
                if not isinstance(pw[pk].get(sub_k), dict):
                    violations.append(f"missing_pairwise_subgroup:{pk}:{sub_k}")

    # Check ALL zero-drift pairwise gates across ALL directions & ALL groups (incl. POCA!)
    if isinstance(pw, dict):
        for pair_key, pv in pw.items():
            if pair_key not in ZERO_DRIFT_PAIRS:
                continue
            if not isinstance(pv, dict):
                continue
            for grp_key, g_val in pv.items():
                if grp_key == "description" or not isinstance(g_val, dict):
                    continue
                if (pair_key, grp_key) in INTENTIONAL_BUGFIX_EXEMPTIONS:
                    continue
                if (pair_key, grp_key) in BOUNDED_R4_PASSIVE_GUARD_GATES:
                    ok_r4, r4_detail = _evaluate_bounded_r4_gate(pair_key, grp_key, g_val)
                    if not ok_r4:
                        violations.append(
                            f"zero_drift_fail:{pair_key}:{grp_key}"
                            f"({r4_detail},"
                            f"med_rel_dp={g_val.get('common_median_abs_rel_dp', g_val.get('median_abs_rel_dp'))},"
                            f"max_rel_dp={g_val.get('common_max_abs_rel_dp', g_val.get('max_abs_rel_dp'))},"
                            f"poca_drifted={g_val.get('poca', {}).get('n_drifted')},"
                            f"gained={g_val.get('n_gained', g_val.get('improved'))},"
                            f"lost={g_val.get('n_lost', g_val.get('degraded'))})"
                        )
                    continue
                if not g_val.get("zero_drift_pass", False):
                    violations.append(
                        f"zero_drift_fail:{pair_key}:{grp_key}"
                        f"(max_rel_dp={g_val.get('common_max_abs_rel_dp', g_val.get('max_abs_rel_dp'))},"
                        f"poca_drifted={g_val.get('poca', {}).get('n_drifted')},"
                        f"gained={g_val.get('n_gained', g_val.get('improved'))},"
                        f"lost={g_val.get('n_lost', g_val.get('degraded'))})"
                    )

    return violations


def _req_int(d: dict[str, Any] | None, *keys: str) -> int | None:
    if not isinstance(d, dict):
        return None
    for k in keys:
        if k in d and d[k] is not None and not isinstance(d[k], bool):
            try:
                fv = float(d[k])
                if math.isfinite(fv):
                    return int(fv)
            except (TypeError, ValueError):
                return None
    return None


def _req_finite_float(d: dict[str, Any] | None, *keys: str) -> float | None:
    if not isinstance(d, dict):
        return None
    for k in keys:
        if k in d and d[k] is not None and not isinstance(d[k], bool):
            try:
                fv = float(d[k])
                if math.isfinite(fv):
                    return fv
            except (TypeError, ValueError):
                return None
    return None


def _evaluate_bounded_r4_gate(
    pair_key: str, grp_key: str, g_val: dict[str, Any]
) -> tuple[bool, str]:
    """Evaluate a hardened, fail-closed quantitative bounded gate for FASERNU-04 4-station
    entries affected by MR A C7 R4's passive-surface mismatch guard.

    FAIL-CLOSED: Rejects if ANY required field is missing/None/NaN, or if ANY bound fails
    (individual gained & lost, charge flips & charge coverage, median/max position shifts,
    extrapolation validity mask diffs & coverage, POCA gain/loss/drift, momentum median/p95/tail,
    and real-data event/track/position/charge/extrap closure).
    """
    spec = BOUNDED_R4_PASSIVE_GUARD_GATES[(pair_key, grp_key)]
    if g_val.get("zero_drift_pass", False):
        return True, "zero_drift_exact"

    kind = spec["kind"]
    if kind == "mc_4st":
        reasons: list[str] = []
        n_common = _req_int(g_val, "n_common_matched")
        gained = _req_int(g_val, "n_gained")
        lost = _req_int(g_val, "n_lost")
        q_flips = _req_int(g_val, "n_charge_flips")
        q_checked = _req_int(g_val, "charge_checked_count")
        med_dx0 = _req_finite_float(g_val, "med_abs_dx0_mm")
        med_dy0 = _req_finite_float(g_val, "med_abs_dy0_mm")
        max_dx0 = _req_finite_float(g_val, "max_abs_dx0_mm", "common_max_abs_dx_mm")
        max_dy0 = _req_finite_float(g_val, "max_abs_dy0_mm", "common_max_abs_dy_mm")
        max_dz0 = _req_finite_float(g_val, "max_abs_dz0_mm", "common_max_abs_dz_mm")
        ex_checked = _req_int(g_val, "extrap_mask_checked")
        ex_diffs = _req_int(g_val, "n_extrap_mask_diffs", "n_extrap_mask_mismatches")
        med_dp = _req_finite_float(g_val, "common_median_abs_rel_dp")
        p95_dp = _req_finite_float(g_val, "p95_rel_dp", "common_p95_abs_rel_dp")
        n_gt10 = _req_int(g_val, "n_rel_dp_gt_10pct")
        nan_mis = _req_int(g_val, "n_nan_mismatches_kin")
        tp_mis = _req_int(g_val, "n_truth_p_mismatches")
        poca = g_val.get("poca")
        poca_lost = _req_int(poca, "n_lost") if isinstance(poca, dict) else None
        poca_gained = _req_int(poca, "n_gained") if isinstance(poca, dict) else None
        poca_dr = _req_int(poca, "n_drifted") if isinstance(poca, dict) else None

        # Fail closed on ANY missing/None/NaN required field
        for fname, fval in (
            ("n_common_matched", n_common),
            ("n_gained", gained),
            ("n_lost", lost),
            ("n_charge_flips", q_flips),
            ("charge_checked_count", q_checked),
            ("med_abs_dx0_mm", med_dx0),
            ("med_abs_dy0_mm", med_dy0),
            ("max_abs_dx0_mm", max_dx0),
            ("max_abs_dy0_mm", max_dy0),
            ("max_abs_dz0_mm", max_dz0),
            ("extrap_mask_checked", ex_checked),
            ("n_extrap_mask_diffs", ex_diffs),
            ("common_median_abs_rel_dp", med_dp),
            ("p95_rel_dp", p95_dp),
            ("n_rel_dp_gt_10pct", n_gt10),
            ("n_nan_mismatches_kin", nan_mis),
            ("n_truth_p_mismatches", tp_mis),
            ("poca.n_lost", poca_lost),
            ("poca.n_gained", poca_gained),
            ("poca.n_drifted", poca_dr),
        ):
            if fval is None:
                reasons.append(f"missing:{fname}")

        if reasons:
            return False, "bounded_r4_missing_fields:" + ";".join(reasons)

        assert (
            n_common is not None and gained is not None and lost is not None
            and q_flips is not None and q_checked is not None
            and med_dx0 is not None and med_dy0 is not None
            and max_dx0 is not None and max_dy0 is not None and max_dz0 is not None
            and ex_checked is not None and ex_diffs is not None
            and med_dp is not None and p95_dp is not None and n_gt10 is not None
            and nan_mis is not None and tp_mis is not None
            and poca_lost is not None and poca_gained is not None and poca_dr is not None
        )

        if n_common <= 0:
            reasons.append(f"n_common={n_common}<=0")
        if gained > int(spec["max_gained"]):
            reasons.append(f"gained={gained}>{spec['max_gained']}")
        if lost > int(spec["max_lost"]):
            reasons.append(f"lost={lost}>{spec['max_lost']}")
        if abs(gained - lost) > int(spec["max_abs_net_delta"]):
            reasons.append(f"abs_net={abs(gained - lost)}>{spec['max_abs_net_delta']}")
        if q_checked != n_common:
            reasons.append(f"q_checked={q_checked}!=n_common={n_common}")
        if q_flips > int(spec["max_charge_flips"]):
            reasons.append(f"q_flips={q_flips}>{spec['max_charge_flips']}")
        if med_dx0 > float(spec["max_med_abs_dx0_mm"]):
            reasons.append(f"med_dx0={med_dx0}>{spec['max_med_abs_dx0_mm']}")
        if med_dy0 > float(spec["max_med_abs_dy0_mm"]):
            reasons.append(f"med_dy0={med_dy0}>{spec['max_med_abs_dy0_mm']}")
        if max_dx0 > float(spec["max_abs_dx0_mm"]):
            reasons.append(f"max_dx0={max_dx0}>{spec['max_abs_dx0_mm']}")
        if max_dy0 > float(spec["max_abs_dy0_mm"]):
            reasons.append(f"max_dy0={max_dy0}>{spec['max_abs_dy0_mm']}")
        if max_dz0 > float(spec["max_abs_dz0_mm"]):
            reasons.append(f"max_dz0={max_dz0}>{spec['max_abs_dz0_mm']}")
        if ex_checked <= 0:
            reasons.append(f"ex_checked={ex_checked}<=0")
        if ex_diffs > int(spec["max_extrap_mask_diffs"]):
            reasons.append(f"ex_diffs={ex_diffs}>{spec['max_extrap_mask_diffs']}")
        if poca_lost > int(spec["max_poca_lost"]):
            reasons.append(f"poca_lost={poca_lost}>{spec['max_poca_lost']}")
        if poca_gained > int(spec["max_poca_gained"]):
            reasons.append(f"poca_gained={poca_gained}>{spec['max_poca_gained']}")
        if poca_dr > int(spec["max_poca_drifted"]):
            reasons.append(f"poca_dr={poca_dr}>{spec['max_poca_drifted']}")
        if med_dp > float(spec["max_median_rel_dp"]):
            reasons.append(f"med_dp={med_dp}>{spec['max_median_rel_dp']}")
        if p95_dp > float(spec["max_p95_rel_dp"]):
            reasons.append(f"p95_dp={p95_dp}>{spec['max_p95_rel_dp']}")
        if n_gt10 > int(spec["max_n_rel_dp_gt_10pct"]):
            reasons.append(f"n_gt10pct={n_gt10}>{spec['max_n_rel_dp_gt_10pct']}")
        if nan_mis > 0:
            reasons.append(f"nan_mis={nan_mis}")
        if tp_mis > 0:
            reasons.append(f"truth_p_mis={tp_mis}")
        if reasons:
            return False, "bounded_r4_exceeded:" + ";".join(reasons)
        return True, "bounded_r4_pass"

    if kind == "rd_4st":
        def _check_rd_block(blk: dict[str, Any], tag: str) -> list[str]:
            errs: list[str] = []
            if blk.get("shard_tags_match") is False:
                errs.append(f"{tag}:shard_tags_mismatch")
            if blk.get("presence_mismatch") is True:
                errs.append(f"{tag}:presence_mismatch")
            if blk.get("event_alignment_ok") is not True:
                errs.append(f"{tag}:event_align_fail")
            if blk.get("track_alignment_ok") is not True:
                errs.append(f"{tag}:track_align_fail")
            n_ev_c = _req_int(blk, "n_common_events")
            n_trk_c = _req_int(blk, "n_common_tracks")
            n_only_t = _req_int(blk, "n_events_only_test")
            n_only_r = _req_int(blk, "n_events_only_ref")
            n_cnt_d = _req_int(blk, "n_track_count_diffs")
            med_dp = _req_finite_float(blk, "median_abs_rel_dp")
            max_dp = _req_finite_float(blk, "max_abs_rel_dp")
            max_dpos = _req_finite_float(blk, "max_abs_dpos_mm")
            max_dx0 = _req_finite_float(blk, "max_abs_dx0_mm")
            max_dy0 = _req_finite_float(blk, "max_abs_dy0_mm")
            max_dz0 = _req_finite_float(blk, "max_abs_dz0_mm")
            q_flips = _req_int(blk, "n_charge_flips")
            q_checked = _req_int(blk, "charge_checked_count")
            ex_diffs = _req_int(blk, "n_extrap_mask_diffs")
            ex_checked = _req_int(blk, "extrap_mask_checked")
            if n_ev_c is None or n_ev_c <= 0:
                errs.append(f"{tag}:no_common_events")
            if n_only_t is None or n_only_t != 0:
                errs.append(f"{tag}:n_only_test={n_only_t}")
            if n_only_r is None or n_only_r != 0:
                errs.append(f"{tag}:n_only_ref={n_only_r}")
            if n_cnt_d is None or n_cnt_d != 0:
                errs.append(f"{tag}:trk_cnt_diff={n_cnt_d}")
            if med_dp is None or med_dp > float(spec["max_median_rel_dp"]):
                errs.append(f"{tag}:med_dp={med_dp}>{spec['max_median_rel_dp']}")
            if max_dp is None or max_dp > float(spec["max_abs_rel_dp"]):
                errs.append(f"{tag}:max_dp={max_dp}>{spec['max_abs_rel_dp']}")
            pos_lim = float(spec.get("max_abs_dpos_mm", spec["max_abs_dx0_mm"]))
            if max_dpos is None or max_dpos > pos_lim:
                errs.append(f"{tag}:max_dpos={max_dpos}>{pos_lim}")
            if max_dx0 is None or max_dx0 > float(spec["max_abs_dx0_mm"]):
                errs.append(f"{tag}:max_dx0={max_dx0}>{spec['max_abs_dx0_mm']}")
            if max_dy0 is None or max_dy0 > float(spec.get("max_abs_dy0_mm", pos_lim)):
                errs.append(f"{tag}:max_dy0={max_dy0}>{spec.get('max_abs_dy0_mm', pos_lim)}")
            if max_dz0 is None or max_dz0 > float(spec.get("max_abs_dz0_mm", pos_lim)):
                errs.append(f"{tag}:max_dz0={max_dz0}>{spec.get('max_abs_dz0_mm', pos_lim)}")
            has_tracks = (
                (n_trk_c > 0)
                if n_trk_c is not None
                else (bool(blk.get("compared_tracks_any")) or (n_ev_c is not None and n_ev_c > 0))
            )
            if has_tracks:
                if q_checked is None or q_checked <= 0:
                    errs.append(f"{tag}:q_checked={q_checked}<=0")
                if ex_checked is None or ex_checked <= 0:
                    errs.append(f"{tag}:ex_checked={ex_checked}<=0")
            if q_flips is None or q_flips > int(spec["max_charge_flips"]):
                errs.append(f"{tag}:q_flips={q_flips}>{spec['max_charge_flips']}")
            if ex_diffs is None or ex_diffs > int(spec["max_extrap_mask_diffs"]):
                errs.append(f"{tag}:ex_diffs={ex_diffs}>{spec['max_extrap_mask_diffs']}")
            return errs

        errs = _check_rd_block(g_val, "fwd")
        if isinstance(g_val.get("merge"), dict):
            errs.extend(_check_rd_block(g_val["merge"], "merge"))
        if errs:
            return False, "bounded_r4_exceeded:" + ";".join(errs)
        return True, "bounded_r4_pass"

    return False, f"bounded_r4_unknown_kind:{kind}"


def collect_legacy_branch_mismatches(summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Transparently report branch_length_mismatches on pre-R1 legacy arms (branch_sync_supported=False)."""
    out: list[dict[str, Any]] = []
    for arm, a_data in (summary.get("arms") or {}).items():
        if not isinstance(a_data, dict):
            continue
        supported = (
            bool(ARM_SPECS[arm].get("branch_sync_supported", False))
            if arm in ARM_SPECS
            else bool(a_data.get("branch_sync_supported", False))
        )
        cnt = int(a_data.get("total_branch_length_mismatches", 0) or 0)
        if not supported and cnt > 0:
            out.append({
                "arm": arm,
                "branch_sync_supported": False,
                "total_branch_length_mismatches": cnt,
            })
    return out


def collect_documented_intentional_deltas(summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Record every observed delta on explicitly documented bugfix-exempted AND quantitatively
    bounded R4 passive-guard pairs/groups with exact measured statistics."""
    out: list[dict[str, Any]] = []
    pw = summary.get("pairwise_comparisons", {})
    for (pair_key, grp_key), reason in INTENTIONAL_BUGFIX_EXEMPTIONS.items():
        g_val = (pw.get(pair_key) or {}).get(grp_key)
        if not isinstance(g_val, dict):
            continue
        out.append({
            "pair": pair_key,
            "group": grp_key,
            "gate_type": "intentional_bugfix_exemption",
            "zero_drift_pass": bool(g_val.get("zero_drift_pass", False)),
            "reason": reason,
            "n_common": g_val.get("n_common_matched", g_val.get("n_common_events")),
            "n_gained_or_only_test": g_val.get("n_gained", g_val.get("n_events_only_test")),
            "n_lost_or_only_ref": g_val.get("n_lost", g_val.get("n_events_only_ref")),
        })
    for (pair_key, grp_key), spec in BOUNDED_R4_PASSIVE_GUARD_GATES.items():
        g_val = (pw.get(pair_key) or {}).get(grp_key)
        if not isinstance(g_val, dict):
            continue
        ok_r4, detail = _evaluate_bounded_r4_gate(pair_key, grp_key, g_val)
        entry: dict[str, Any] = {
            "pair": pair_key,
            "group": grp_key,
            "gate_type": "bounded_r4_passive_guard",
            "bounded_gate_pass": ok_r4,
            "bounded_gate_detail": detail,
            "zero_drift_pass": bool(g_val.get("zero_drift_pass", False)),
            "reason": spec["reason"],
            "n_common": g_val.get("n_common_matched", g_val.get("n_common_events")),
            "median_rel_dp": g_val.get("common_median_abs_rel_dp", g_val.get("median_abs_rel_dp")),
            "max_rel_dp": g_val.get("common_max_abs_rel_dp", g_val.get("max_abs_rel_dp")),
            "gained": g_val.get("n_gained", g_val.get("n_events_only_test")),
            "lost": g_val.get("n_lost", g_val.get("n_events_only_ref")),
            "poca_drifted": (g_val.get("poca") or {}).get("n_drifted"),
        }
        if isinstance(g_val.get("merge"), dict):
            entry["merge_n_common"] = g_val["merge"].get("n_common_events")
            entry["merge_median_rel_dp"] = g_val["merge"].get("median_abs_rel_dp")
            entry["merge_max_rel_dp"] = g_val["merge"].get("max_abs_rel_dp")
        out.append(entry)
    return out


def check_pairwise_csv_strict(csv_path: Path) -> list[str]:
    """Audit a `pairwise_comparisons.csv` file directly under strict zero-drift gates."""
    violations: list[str] = []
    if not csv_path.is_file():
        return [f"missing_csv:{csv_path}"]
    with csv_path.open("r", newline="") as cf:
        for row in csv.DictReader(cf):
            pair = row.get("pair", "")
            grp = row.get("group", "")
            zdp = str(row.get("zero_drift_pass", "")).strip().lower()
            if pair not in ZERO_DRIFT_PAIRS or (pair, grp) in INTENTIONAL_BUGFIX_EXEMPTIONS or zdp == "true":
                continue
            if (pair, grp) in BOUNDED_R4_PASSIVE_GUARD_GATES:
                spec = BOUNDED_R4_PASSIVE_GUARD_GATES[(pair, grp)]
                med_dp = _to_float(row.get("common_median_abs_rel_dp"))
                max_dp = _to_float(row.get("common_max_abs_rel_dp"))
                p95_dp = _to_float(row.get("common_p95_abs_rel_dp"))
                max_dx = _to_float(row.get("common_max_abs_dx_mm"))
                def _req_csv_int(key: str) -> int | None:
                    raw = row.get(key)
                    if raw is None or str(raw).strip() in ("", "None", "nan", "NaN"):
                        return None
                    try:
                        fv = float(raw)
                        return int(fv) if math.isfinite(fv) else None
                    except (TypeError, ValueError):
                        return None

                q_flips = _req_csv_int("n_charge_flips")
                if spec["kind"] == "mc_4st":
                    g_i = _req_csv_int("n_gained")
                    l_i = _req_csv_int("n_lost")
                    p_dr = _req_csv_int("poca_drifted")
                    ex_d = _req_csv_int("n_extrap_mask_diffs")
                    gt10 = _req_csv_int("n_rel_dp_gt_10pct")
                    p_lost = _req_csv_int("poca_lost")
                    p_gain = _req_csv_int("poca_gained")
                    if (
                        math.isfinite(med_dp)
                        and med_dp <= float(spec["max_median_rel_dp"])
                        and math.isfinite(p95_dp)
                        and p95_dp <= float(spec["max_p95_rel_dp"])
                        and math.isfinite(max_dx)
                        and max_dx <= float(spec["max_abs_dx0_mm"])
                        and g_i is not None
                        and l_i is not None
                        and g_i <= int(spec["max_gained"])
                        and l_i <= int(spec["max_lost"])
                        and abs(g_i - l_i) <= int(spec["max_abs_net_delta"])
                        and q_flips is not None
                        and q_flips <= int(spec["max_charge_flips"])
                        and p_dr is not None
                        and p_dr <= int(spec["max_poca_drifted"])
                        and p_lost is not None
                        and p_lost <= int(spec["max_poca_lost"])
                        and p_gain is not None
                        and p_gain <= int(spec["max_poca_gained"])
                        and ex_d is not None
                        and ex_d <= int(spec["max_extrap_mask_diffs"])
                        and gt10 is not None
                        and gt10 <= int(spec["max_n_rel_dp_gt_10pct"])
                    ):
                        continue
                elif spec["kind"] == "rd_4st":
                    ex_d = _req_csv_int("n_extrap_mask_diffs")
                    if (
                        math.isfinite(med_dp)
                        and med_dp <= float(spec["max_median_rel_dp"])
                        and math.isfinite(max_dp)
                        and max_dp <= float(spec["max_abs_rel_dp"])
                        and math.isfinite(max_dx)
                        and max_dx <= float(spec.get("max_abs_dpos_mm", spec["max_abs_dx0_mm"]))
                        and q_flips is not None
                        and q_flips <= int(spec["max_charge_flips"])
                        and ex_d is not None
                        and ex_d <= int(spec["max_extrap_mask_diffs"])
                    ):
                        continue
            violations.append(
                f"csv_zero_drift_fail:{pair}:{grp}(max_rel_dp={row.get('common_max_abs_rel_dp')},"
                f"max_dx={row.get('common_max_abs_dx_mm')},zero_drift_pass={row.get('zero_drift_pass')})"
            )
    return violations


def _save_fig(fig: plt.Figure, name: str, png_dir: Path, pdf_dir: Path, pp: PdfPages, generated: list[str]) -> None:
    fig.savefig(png_dir / f"{name}.png", dpi=180, bbox_inches="tight")
    fig.savefig(pdf_dir / f"{name}.pdf", bbox_inches="tight")
    pp.savefig(fig, bbox_inches="tight")
    generated.append(name)
    plt.close(fig)


def _arm_xtick_label(arm: str) -> str:
    """Format an arm x-tick label without duplicating identical names like 'OFF_Base\\n(OFF_Base)'."""
    short = ARM_SPECS.get(arm, {}).get("short_label", arm)
    if short == arm or " " not in short:
        return arm
    suffix = short.split(" ", 1)[-1]
    return f"{arm}\n({suffix})" if suffix and suffix != arm else arm


def _make_plots(summary: dict[str, Any], fig_dir: Path) -> list[str]:
    """Generate 6 English PNG + per-plot PDF + multi-page PDF figures with dynamic titles/labels."""
    png_dir = fig_dir / "png"
    pdf_dir = fig_dir / "pdf"
    png_dir.mkdir(parents=True, exist_ok=True)
    pdf_dir.mkdir(parents=True, exist_ok=True)
    multi_pdf = fig_dir / "phase_f_validation_report.pdf"
    generated: list[str] = []

    arms_present = [a for a in ALL_ARMS if a in summary.get("arms", {})]
    if not arms_present:
        return generated

    arm_markers = {
        "B0": "o", "B0_prereq": "h", "B1": "X", "B2": "s", "B3": "D",
        "B4": "^", "B5": "v", "B6": "P", "B7": "*", "B8": "d", "A1": "p",
    }

    with PdfPages(multi_pdf) as pp:
        # Fig 1: 3-Station MC Muons Momentum Sigma & Charge Mis-ID vs Truth Momentum
        mu3_arms = [a for a in arms_present if summary["arms"][a].get("mc_3st_muons", {}).get("momentum_bins")]
        if mu3_arms:
            n_arms = len(mu3_arms)
            leg_ncol = 4 if n_arms > 9 else 3
            n_leg_rows = math.ceil(n_arms / leg_ncol)
            bottom_rect = min(0.32, 0.05 + 0.045 * n_leg_rows)
            fig_h = 5.4 + max(0, n_leg_rows - 3) * 0.45
            step = min(0.045, 0.58 / max(n_arms - 1, 1))
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.8, fig_h))
            x = np.arange(len(MOM_LABELS))
            n_ev = summary["arms"][mu3_arms[0]]["mc_3st_muons"]["n_events"]
            for i_a, arm in enumerate(mu3_arms):
                mb = summary["arms"][arm]["mc_3st_muons"]["momentum_bins"]
                dx = (i_a - (n_arms - 1) / 2.0) * step
                ys = [_to_float(b["rel_p_fit"]["gauss_sigma"]) for b in mb]
                es = [_to_float(b["rel_p_fit"]["gauss_sigma_err"]) for b in mb]
                qm = [_to_float(b["qmis_pct"]) for b in mb]
                ql = [max(0.0, _to_float(b["qmis_pct"]) - _to_float(b["qmis_lo_pct"])) for b in mb]
                qh = [max(0.0, _to_float(b["qmis_hi_pct"]) - _to_float(b["qmis_pct"])) for b in mb]
                ls = "--" if (arm in ("B0_prereq", "B4", "B6", "A1") or arm.startswith("OFF_")) else "-"
                ax1.errorbar(
                    x + dx, ys, yerr=es, marker=arm_markers.get(arm, "o"),
                    linestyle=ls, markersize=5.0 if n_arms > 9 else 5.5, capsize=2.2, linewidth=1.3,
                    label=ARM_SPECS[arm]["short_label"], color=ARM_SPECS[arm]["color"],
                )
                ax2.errorbar(
                    x + dx, qm, yerr=[ql, qh], marker=arm_markers.get(arm, "o"),
                    linestyle=ls, markersize=5.0 if n_arms > 9 else 5.5, capsize=2.2, linewidth=1.3,
                    label=ARM_SPECS[arm]["short_label"], color=ARM_SPECS[arm]["color"],
                )
            for ax in (ax1, ax2):
                ax.set_xticks(x)
                ax.set_xticklabels(MOM_LABELS, fontsize=9)
                ax.set_xlabel("Truth Momentum Bin [GeV]", fontsize=10)
                ax.grid(True, alpha=0.3)
            ax1.set_ylabel(r"Core Gaussian $\sigma((p_{\mathrm{reco}} - p_{\mathrm{true}})/p_{\mathrm{true}})$", fontsize=10)
            ax1.set_title("Core Momentum Resolution vs Truth p (Deduplicated)", fontsize=11)
            ax2.set_ylabel("Charge Mis-ID Rate [%] (Wilson 95% CI)", fontsize=10)
            ax2.set_title("Charge Mis-Identification vs Truth p", fontsize=11)
            handles, labels = ax1.get_legend_handles_labels()
            fig.legend(
                handles, labels, loc="lower center", ncol=leg_ncol,
                fontsize=7.8 if n_arms > 9 else 8.5, frameon=True, bbox_to_anchor=(0.5, 0.01),
            )
            ds_lbl_3 = "/".join(summary["arms"][mu3_arms[0]]["mc_3st_muons"].get("dataset_ids", [])) or "100047/48/100116/17"
            fig.suptitle(
                f"3-Station MC24 Muons ({ds_lbl_3}, N={n_ev:,} events/arm, FASER Frame, Purity >= 0.70)",
                fontsize=11.5, fontweight="bold", y=0.99,
            )
            fig.tight_layout(rect=[0.0, bottom_rect, 1.0, 0.94])
            _save_fig(fig, "fig01_muon_3st_momentum_and_qmis", png_dir, pdf_dir, pp, generated)

        # Fig 2: 4-Station MC Muons Momentum Sigma & Charge Mis-ID vs Truth Momentum
        mu4_arms = [a for a in arms_present if summary["arms"][a].get("mc_4st_muons", {}).get("momentum_bins")]
        if mu4_arms:
            n_arms = len(mu4_arms)
            leg_ncol = 4 if n_arms > 9 else 3
            n_leg_rows = math.ceil(n_arms / leg_ncol)
            bottom_rect = min(0.32, 0.05 + 0.045 * n_leg_rows)
            fig_h = 5.4 + max(0, n_leg_rows - 3) * 0.45
            step = min(0.045, 0.58 / max(n_arms - 1, 1))
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.8, fig_h))
            x = np.arange(len(MOM_LABELS))
            n_ev = summary["arms"][mu4_arms[0]]["mc_4st_muons"]["n_events"]
            for i_a, arm in enumerate(mu4_arms):
                mb = summary["arms"][arm]["mc_4st_muons"]["momentum_bins"]
                dx = (i_a - (n_arms - 1) / 2.0) * step
                ys = [_to_float(b["rel_p_fit"]["gauss_sigma"]) for b in mb]
                es = [_to_float(b["rel_p_fit"]["gauss_sigma_err"]) for b in mb]
                qm = [_to_float(b["qmis_pct"]) for b in mb]
                ql = [max(0.0, _to_float(b["qmis_pct"]) - _to_float(b["qmis_lo_pct"])) for b in mb]
                qh = [max(0.0, _to_float(b["qmis_hi_pct"]) - _to_float(b["qmis_pct"])) for b in mb]
                ls = "--" if (arm in ("B0_prereq", "B4", "B6", "A1") or arm.startswith("OFF_")) else "-"
                ax1.errorbar(
                    x + dx, ys, yerr=es, marker=arm_markers.get(arm, "o"),
                    linestyle=ls, markersize=5.0 if n_arms > 9 else 5.5, capsize=2.2, linewidth=1.3,
                    label=ARM_SPECS[arm]["short_label"], color=ARM_SPECS[arm]["color"],
                )
                ax2.errorbar(
                    x + dx, qm, yerr=[ql, qh], marker=arm_markers.get(arm, "o"),
                    linestyle=ls, markersize=5.0 if n_arms > 9 else 5.5, capsize=2.2, linewidth=1.3,
                    label=ARM_SPECS[arm]["short_label"], color=ARM_SPECS[arm]["color"],
                )
            for ax in (ax1, ax2):
                ax.set_xticks(x)
                ax.set_xticklabels(MOM_LABELS, fontsize=9)
                ax.set_xlabel("Truth Momentum Bin [GeV]", fontsize=10)
                ax.grid(True, alpha=0.3)
            ax1.set_ylabel(r"Core Gaussian $\sigma((p_{\mathrm{reco}} - p_{\mathrm{true}})/p_{\mathrm{true}})$", fontsize=10)
            ax1.set_title("4-Station Core Momentum Resolution vs Truth p", fontsize=11)
            ax2.set_ylabel("Charge Mis-ID Rate [%] (Wilson 95% CI)", fontsize=10)
            ax2.set_title("4-Station Charge Mis-ID vs Truth p", fontsize=11)
            handles, labels = ax1.get_legend_handles_labels()
            fig.legend(
                handles, labels, loc="lower center", ncol=leg_ncol,
                fontsize=7.8 if n_arms > 9 else 8.5, frameon=True, bbox_to_anchor=(0.5, 0.01),
            )
            ds_lbl_4 = "/".join(summary["arms"][mu4_arms[0]]["mc_4st_muons"].get("dataset_ids", [])) or "100048/100117"
            fig.suptitle(
                f"4-Station (+IFT) MC24 Muons ({ds_lbl_4}, N={n_ev:,} events/arm, FASER Frame, Purity >= 0.70)",
                fontsize=11.5, fontweight="bold", y=0.99,
            )
            fig.tight_layout(rect=[0.0, bottom_rect, 1.0, 0.94])
            _save_fig(fig, "fig02_muon_4st_momentum_and_qmis", png_dir, pdf_dir, pp, generated)

        # Fig 3: Dark Photons (P3: 110051 + 110038) 2x2 Summary with true Wilson 95% CIs
        dp_arms = [a for a in arms_present if summary["arms"][a].get("mc_3st_dark_photon", {}).get("n_events", 0) > 0]
        if dp_arms:
            wide = len(dp_arms) > 9
            fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(15.0 if wide else 13.5, 9.2 if wide else 8.6))
            idx = np.arange(len(dp_arms))
            colors = [ARM_SPECS[a]["color"] for a in dp_arms]
            n_ev = summary["arms"][dp_arms[0]]["mc_3st_dark_photon"]["n_events"]

            sigs = [_to_float(summary["arms"][a]["mc_3st_dark_photon"]["rel_p_global"]["gauss_sigma"]) for a in dp_arms]
            esigs = [_to_float(summary["arms"][a]["mc_3st_dark_photon"]["rel_p_global"]["gauss_sigma_err"]) for a in dp_arms]
            iqrs = [_to_float(summary["arms"][a]["mc_3st_dark_photon"]["rel_p_global"]["iqr68"]) for a in dp_arms]
            w = 0.36
            b1 = ax1.bar(idx - w / 2, sigs, yerr=esigs, capsize=2.5, width=w, color=colors, edgecolor="black", linewidth=0.5, label=r"Core Gaussian $\sigma$")
            ax1.bar(idx + w / 2, iqrs, width=w, color=colors, alpha=0.45, edgecolor="black", linewidth=0.5, hatch="//", label="IQR68")
            for r, v, ev in zip(b1, sigs, esigs):
                if np.isfinite(v):
                    y_off = v + (ev if np.isfinite(ev) else 0.0) + 0.008
                    ax1.text(r.get_x() + r.get_width() / 2, y_off, f"{v:.2f}", ha="center", va="bottom", fontsize=6.5 if wide else 7.5)
            ax1.set_ylabel(r"$(p_{\mathrm{reco}} - p_{\mathrm{true}})/p_{\mathrm{true}}$ Width")
            ax1.set_title("Momentum Resolution (Core Gaussian & IQR68)")
            max_w = max([v for v in sigs + iqrs if np.isfinite(v)], default=1.0)
            ax1.set_ylim(0, max_w * 1.22)
            ax1.legend(fontsize=8.5, loc="upper right")

            ltails = [_to_float(summary["arms"][a]["mc_3st_dark_photon"]["left_tail_lt0p5_pct"]) for a in dp_arms]
            bars = ax2.bar(idx, ltails, color=colors, edgecolor="black", linewidth=0.5)
            for r, v in zip(bars, ltails):
                if np.isfinite(v):
                    ax2.text(r.get_x() + r.get_width() / 2, v + 0.7, f"{v:.1f}%", ha="center", va="bottom", fontsize=6.8 if wide else 8)
            ax2.set_ylabel(r"Left Tail $p_{\mathrm{reco}}/p_{\mathrm{true}} < 0.5$ [%]")
            ax2.set_title("Low-Momentum Left Tail (Material-Map Diagnostic)")
            ax2.set_ylim(0, max([v for v in ltails if np.isfinite(v)], default=10.0) * 1.2)

            qall = [_to_float(summary["arms"][a]["mc_3st_dark_photon"]["qmis_pct"]) for a in dp_arms]
            qall_lo = [max(0.0, _to_float(summary["arms"][a]["mc_3st_dark_photon"]["qmis_pct"]) - _to_float(summary["arms"][a]["mc_3st_dark_photon"]["qmis_lo_pct"])) for a in dp_arms]
            qall_hi = [max(0.0, _to_float(summary["arms"][a]["mc_3st_dark_photon"]["qmis_hi_pct"]) - _to_float(summary["arms"][a]["mc_3st_dark_photon"]["qmis_pct"])) for a in dp_arms]
            qhi = [_to_float(summary["arms"][a]["mc_3st_dark_photon"]["qmis_ge1TeV_pct"]) for a in dp_arms]
            qhi_lo = [max(0.0, _to_float(summary["arms"][a]["mc_3st_dark_photon"]["qmis_ge1TeV_pct"]) - _to_float(summary["arms"][a]["mc_3st_dark_photon"]["qmis_ge1TeV_lo_pct"])) for a in dp_arms]
            qhi_hi = [max(0.0, _to_float(summary["arms"][a]["mc_3st_dark_photon"]["qmis_ge1TeV_hi_pct"]) - _to_float(summary["arms"][a]["mc_3st_dark_photon"]["qmis_ge1TeV_pct"])) for a in dp_arms]
            b3 = ax3.bar(idx - w / 2, qall, yerr=[qall_lo, qall_hi], capsize=2.5, width=w, color=colors, edgecolor="black", linewidth=0.5, label="All p (Wilson 95% CI)")
            ax3.bar(idx + w / 2, qhi, yerr=[qhi_lo, qhi_hi], capsize=2.5, width=w, color=colors, alpha=0.45, edgecolor="black", linewidth=0.5, hatch="//", label=r"$p_{\mathrm{true}} \geq 1$ TeV (Wilson 95% CI)")
            for r, v, h in zip(b3, qall, qall_hi):
                if np.isfinite(v):
                    y_off = v + (h if np.isfinite(h) else 0.0) + 0.35
                    ax3.text(r.get_x() + r.get_width() / 2, y_off, f"{v:.1f}", ha="center", va="bottom", fontsize=6.5 if wide else 7.5)
            ax3.set_ylabel("Charge Mis-ID Rate [%]")
            ax3.set_title(r"Charge Mis-ID (All $p$ vs $p_{\mathrm{true}} \geq 1$ TeV)")
            max_q = max([v + h for v, h in zip(qhi, qhi_hi) if np.isfinite(v) and np.isfinite(h)], default=25.0)
            ax3.set_ylim(0, max_q * 1.2)
            ax3.legend(fontsize=8.0, loc="upper right")

            poca = [summary["arms"][a]["mc_3st_dark_photon"]["n_valid_poca_vertices"] for a in dp_arms]
            effs = [_to_float(summary["arms"][a]["mc_3st_dark_photon"]["fid_eff_pct"]) for a in dp_arms]
            bars4 = ax4.bar(idx, poca, color=colors, edgecolor="black", linewidth=0.5)
            max_poca = max(poca) if poca else 1
            for r, v, ef in zip(bars4, poca, effs):
                ef_lbl = f"{ef:.1f}%" if np.isfinite(ef) else "nan"
                ax4.text(r.get_x() + r.get_width() / 2, v + max_poca * 0.02, f"{v}\n({ef_lbl})", ha="center", va="bottom", fontsize=6.3 if wide else 7.3)
            ax4.set_ylabel("Valid POCA Vertices (N)")
            ax4.set_title("Valid POCA Vertices & True Fiducial Efficiency (%)")
            ax4.set_ylim(0, max_poca * 1.25)

            for ax in (ax1, ax2, ax3, ax4):
                ax.set_xticks(idx)
                if wide:
                    ax.set_xticklabels(dp_arms, fontsize=7.5, fontweight="bold", rotation=35, ha="right")
                else:
                    ax.set_xticklabels(dp_arms, fontsize=9.0, fontweight="bold")
                ax.grid(True, axis="y", alpha=0.3)

            if not wide:
                arm_legend_text = "  |  ".join(ARM_SPECS[a]["short_label"] for a in dp_arms)
                fig.text(0.5, 0.01, arm_legend_text, ha="center", va="bottom", fontsize=8, style="italic")
            fig.suptitle(
                f"3-Station Dark Photons A' -> e+e- (110051 + 110038, N={n_ev:,} events/arm, FASER Frame, Purity >= 0.70)",
                fontsize=12, fontweight="bold", y=0.985,
            )
            fig.tight_layout(rect=[0.0, 0.02 if wide else 0.04, 1.0, 0.955])
            _save_fig(fig, "fig03_dark_photon_resolution_tails_qmis", png_dir, pdf_dir, pp, generated)

        # Fig 4: 2-Track Overlay 16 mm Crater & Global c2R Efficiency with Wilson CIs
        ov_arms = [a for a in arms_present if summary["arms"][a].get("overlay", {}).get("n_events", 0) > 0]
        if ov_arms:
            wide_ov = len(ov_arms) > 9
            fig, ax = plt.subplots(figsize=(max(12.2, 0.95 * len(ov_arms)) if wide_ov else 12.2, 5.8 if wide_ov else 5.4))
            idx = np.arange(len(ov_arms))
            w = 0.20
            n_ev = summary["arms"][ov_arms[0]]["overlay"]["n_events"]

            def _ov_bar_vals(key: str) -> tuple[list[float], list[float], list[float]]:
                vals, lo_e, hi_e = [], [], []
                for a in ov_arms:
                    st = summary["arms"][a]["overlay"][key]
                    r, lo, hi = wilson_ci(st["num"], st["den"])
                    vals.append(r * 100.0)
                    lo_e.append(max(0.0, (r - lo) * 100.0))
                    hi_e.append(max(0.0, (hi - r) * 100.0))
                return vals, lo_e, hi_e

            g_v, g_lo, g_hi = _ov_bar_vals("global_c2r")
            c_v, c_lo, c_hi = _ov_bar_vals("crater_12p5_18p5")
            s_v, s_lo, s_hi = _ov_bar_vals("small_dY0_lt2")
            p_v, p_lo, p_hi = _ov_bar_vals("plateau_dR1_30_70")

            r1 = ax.bar(idx - 1.5 * w, g_v, yerr=[g_lo, g_hi], capsize=2.0, width=w, color="#1f77b4", label="Global c2R")
            r2 = ax.bar(idx - 0.5 * w, c_v, yerr=[c_lo, c_hi], capsize=2.0, width=w, color="#d62728", label=r"16 mm Crater $|\Delta Y_0|\in[12.5, 18.5]$ mm")
            ax.bar(idx + 0.5 * w, s_v, yerr=[s_lo, s_hi], capsize=2.0, width=w, color="#2ca02c", label=r"Small $|\Delta Y_0| < 2$ mm")
            ax.bar(idx + 1.5 * w, p_v, yerr=[p_lo, p_hi], capsize=2.0, width=w, color="#9467bd", label=r"Plateau $\Delta R_1\in[30, 70]$ mm")
            for bar, v in zip(r1, g_v):
                if np.isfinite(v):
                    ax.text(bar.get_x() + bar.get_width() / 2, v + 1.2, f"{v:.1f}%", ha="center", va="bottom", fontsize=6.8 if wide_ov else 7.5, fontweight="bold")
            for bar, v in zip(r2, c_v):
                if np.isfinite(v) and v > 0:
                    ax.text(bar.get_x() + bar.get_width() / 2, v + 4.8, f"{v:.1f}", ha="center", va="bottom", fontsize=6.5 if wide_ov else 7, color="#b01c1c")
            ax.set_xticks(idx)
            ov_labels = [_arm_xtick_label(a) for a in ov_arms]
            if wide_ov:
                ax.set_xticklabels(ov_labels, fontsize=7.8, rotation=30, ha="right")
            else:
                ax.set_xticklabels(ov_labels, fontsize=8.2)
            ax.set_ylabel("Two-Track c2R Efficiency [%] (Wilson 95% CI)", fontsize=10)
            ax.set_title(
                f"2-Track Diagonal Overlay Efficiency (Data 008749 + MC 10004X, N={n_ev:,} events/arm; c2R: chi2/ndof<=25, r0,r1<95 mm)",
                fontsize=10.5, fontweight="bold",
            )
            ax.set_ylim(0, 114)
            ax.grid(True, axis="y", alpha=0.3)
            ax.legend(fontsize=8.5, ncol=4, loc="upper center")
            fig.tight_layout()
            _save_fig(fig, "fig04_overlay_crater_comparison", png_dir, pdf_dir, pp, generated)

        # Fig 5: Angular Resolution (with errors) & Non-Truncated Momentum Resolution vs r_max (incl. >=95 mm!)
        if mu3_arms:
            wide5 = len(mu3_arms) > 9
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5 if wide5 else 13.5, 5.6 if wide5 else 5.2))
            idx = np.arange(len(mu3_arms))
            w = 0.20
            tx3 = [_to_float(summary["arms"][a]["mc_3st_muons"]["dtx_global"]["gauss_sigma"]) * 1e3 for a in mu3_arms]
            etx3 = [_to_float(summary["arms"][a]["mc_3st_muons"]["dtx_global"]["gauss_sigma_err"]) * 1e3 for a in mu3_arms]
            ty3 = [_to_float(summary["arms"][a]["mc_3st_muons"]["dty_global"]["gauss_sigma"]) * 1e3 for a in mu3_arms]
            ety3 = [_to_float(summary["arms"][a]["mc_3st_muons"]["dty_global"]["gauss_sigma_err"]) * 1e3 for a in mu3_arms]
            tx4 = [_to_float(summary["arms"][a].get("mc_4st_muons", {}).get("dtx_global", {}).get("gauss_sigma")) * 1e3 for a in mu3_arms]
            etx4 = [_to_float(summary["arms"][a].get("mc_4st_muons", {}).get("dtx_global", {}).get("gauss_sigma_err")) * 1e3 for a in mu3_arms]
            ty4 = [_to_float(summary["arms"][a].get("mc_4st_muons", {}).get("dty_global", {}).get("gauss_sigma")) * 1e3 for a in mu3_arms]
            ety4 = [_to_float(summary["arms"][a].get("mc_4st_muons", {}).get("dty_global", {}).get("gauss_sigma_err")) * 1e3 for a in mu3_arms]
            ax1.bar(idx - 1.5 * w, tx3, yerr=etx3, capsize=2.0, width=w, color="#1f77b4", label=r"3-st $\sigma(\Delta t_x)$")
            ax1.bar(idx - 0.5 * w, ty3, yerr=ety3, capsize=2.0, width=w, color="#aec7e8", label=r"3-st $\sigma(\Delta t_y)$")
            ax1.bar(idx + 0.5 * w, tx4, yerr=etx4, capsize=2.0, width=w, color="#2ca02c", label=r"4-st $\sigma(\Delta t_x)$")
            ax1.bar(idx + 1.5 * w, ty4, yerr=ety4, capsize=2.0, width=w, color="#98df8a", label=r"4-st $\sigma(\Delta t_y)$")
            ax1.set_xticks(idx)
            if wide5:
                ax1.set_xticklabels(mu3_arms, fontsize=7.5, fontweight="bold", rotation=35, ha="right")
            else:
                ax1.set_xticklabels(mu3_arms, fontsize=9, fontweight="bold")
            ax1.set_ylabel("Core Gaussian Angular Resolution [mrad]", fontsize=10)
            ax1.set_title("3-Station & 4-Station Muon Angular Resolution", fontsize=11)
            ang_max = max([v for v in tx3 + ty3 + tx4 + ty4 if np.isfinite(v)], default=1.0)
            ax1.set_ylim(0, ang_max * 1.25)
            ax1.grid(True, axis="y", alpha=0.3)
            ax1.legend(fontsize=8.5, ncol=2, loc="upper center")

            rx = np.arange(len(RMAX_LABELS))
            step5 = min(0.045, 0.58 / max(len(mu3_arms) - 1, 1))
            all_y_rmax: list[float] = []
            for i_a, arm in enumerate(mu3_arms):
                rb = summary["arms"][arm]["mc_3st_muons"].get("rmax_bins", [])
                if not rb:
                    continue
                dx = (i_a - (len(mu3_arms) - 1) / 2.0) * step5
                ys = [_to_float(b["rel_p_fit"]["gauss_sigma"]) for b in rb]
                es = [_to_float(b["rel_p_fit"]["gauss_sigma_err"]) for b in rb]
                for yv, ev in zip(ys, es):
                    if np.isfinite(yv):
                        all_y_rmax.append(yv + (ev if np.isfinite(ev) else 0.0))
                ls = "--" if (arm in ("B0_prereq", "B4", "B6", "A1") or arm.startswith("OFF_")) else "-"
                ax2.errorbar(
                    rx[: len(ys)] + dx, ys, yerr=es, marker=arm_markers.get(arm, "o"),
                    linestyle=ls, markersize=5.0 if wide5 else 5.5, capsize=2.2, linewidth=1.3,
                    label=ARM_SPECS[arm]["short_label"], color=ARM_SPECS[arm]["color"],
                )
            ax2.set_xticks(rx)
            ax2.set_xticklabels(RMAX_LABELS, fontsize=9.5)
            ax2.set_xlabel(r"Track $r_{\max}$ Bin [mm] (Full Range incl. $\geq 95$ mm)", fontsize=10)
            ax2.set_ylabel(r"Core Gaussian $\sigma((p_{\mathrm{reco}} - p_{\mathrm{true}})/p_{\mathrm{true}})$", fontsize=10)
            ax2.set_title(r"3-Station Muon Momentum Resolution vs $r_{\max}$", fontsize=11)
            if all_y_rmax:
                ax2.set_ylim(0.0, max(all_y_rmax) * 1.18)
            ax2.grid(True, alpha=0.3)
            ax2.legend(fontsize=7.0 if wide5 else 8.0, ncol=3 if wide5 else 2, loc="upper left")
            fig.suptitle("Phase F Angular & Radial Performance Across All Arms (FASER Frame)", fontsize=11.5, fontweight="bold", y=0.99)
            fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.95])
            _save_fig(fig, "fig05_angular_and_radial_performance", png_dir, pdf_dir, pp, generated)

        # Fig 6: Event-by-Event Gained (+), Lost (-), and Net Delta + Real-Data Track Counts
        # ALL titles & annotations computed DYNAMICALLY from summary JSON (zero hardcoded numbers!)
        pw = summary.get("pairwise_comparisons", {})
        rd_arms = [a for a in arms_present if summary["arms"][a].get("real_data")]
        if pw or rd_arms:
            wide6 = len(pw) > 8
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0 if wide6 else 13.5, 5.8 if wide6 else 5.4))
            if pw:
                pkeys = list(pw.keys())
                px = np.arange(len(pkeys))
                w = 0.25
                for j, (grp_k, lbl, col) in enumerate((
                    ("mc_3st_muons", "3-st Muons", "#1f77b4"),
                    ("mc_4st_muons", "4-st Muons", "#2ca02c"),
                    ("mc_3st_dark_photon", "Dark Photons (P3)", "#d62728"),
                )):
                    gained = [pw[k].get(grp_k, {}).get("n_gained", 0) for k in pkeys]
                    lost = [-pw[k].get(grp_k, {}).get("n_lost", 0) for k in pkeys]
                    net = [pw[k].get(grp_k, {}).get("net_delta", 0) for k in pkeys]
                    xpos = px + (j - 1) * w
                    ax1.bar(xpos, gained, width=w, color=col, alpha=0.85, label=f"{lbl} (+gained / -lost)")
                    ax1.bar(xpos, lost, width=w, color=col, alpha=0.35, hatch="///", edgecolor=col, linewidth=0.5)
                    ax1.scatter(xpos, net, color="black", marker="_", s=55, linewidths=1.8, zorder=5)

                # Dynamically reflect strict_gates["passed"] accurately (zero hardcoding!)
                sg = summary.get("strict_gates")
                has_b4 = ("B4_vs_B0_prereq" in pw) or ("B4_vs_B0" in pw)
                if isinstance(sg, dict) and "passed" in sg:
                    if sg["passed"]:
                        has_r4_bounded = any(
                            d.get("gate_type") == "bounded_r4_passive_guard"
                            for d in (sg.get("documented_intentional_deltas") or [])
                            if isinstance(d, dict)
                        )
                        if has_b4 and has_r4_bounded:
                            b4_status = "Strict Gates: PASS; 3-st/Ovl 0.0, 4-st R4-guard bounded"
                        else:
                            b4_status = "Strict Gates: PASS"
                    else:
                        b4_status = f"Strict Gates: FAIL ({sg.get('n_violations', '?')} violations)"
                else:
                    b4_status = "Paired Track Churn (+Gained / -Lost, Bar=Net)"
                ax1.axhline(0, color="black", linewidth=0.8)
                ax1.set_xticks(px)
                if wide6:
                    ax1.set_xticklabels([k.replace("_vs_", "\nvs ") for k in pkeys], fontsize=7.0, rotation=35, ha="right")
                else:
                    ax1.set_xticklabels([k.replace("_vs_", "\nvs ") for k in pkeys], fontsize=8.0)
                ax1.set_ylabel("Paired Tracks (+Gained, -Lost; Black Dash = Net)")
                ax1.set_title(f"Event-by-Event Track Churn ({b4_status})")
                ax1.grid(True, axis="y", alpha=0.3)
                ax1.legend(fontsize=8.0)

            if rd_arms:
                rx = np.arange(len(rd_arms))
                w = 0.25
                r_tags = ("p5_data_015849_4st", "p5_data_020012_fasernu05", "p5_data_022404_fasernu05")
                r_lbls = ("Run 015849 (4-st, FASERNU-04)", "Run 020012 (FASERNU-05 PixelPS)", "Run 022404 (FASERNU-05 PixelPS)")
                r_cols = ("#1f77b4", "#ff7f0e", "#2ca02c")
                max_rd = 10
                for j, (tag, lbl, col) in enumerate(zip(r_tags, r_lbls, r_cols)):
                    vals = []
                    for a in rd_arms:
                        mp = {x["shard_tag"]: x["n_tracks_fwd"] for x in summary["arms"][a]["real_data"]}
                        v = mp.get(tag, 0)
                        vals.append(v)
                        max_rd = max(max_rd, v)
                    ax2.bar(rx + (j - 1) * w, vals, width=w, color=col, label=lbl)

                # Compute cross-frame roundtrip summary DYNAMICALLY from summary JSON!
                rt_vals: list[float] = []
                rt_all_pass = True
                rt_count = 0
                rt_mc_poca = 0
                rt_rd_extrap = 0
                for a in arms_present:
                    for rt_item in summary["arms"][a].get("roundtrip_checks", []):
                        rt = rt_item.get("roundtrip")
                        if rt is not None:
                            rt_count += 1
                            cat = _classify_roundtrip_category(rt_item)
                            if cat == "mc_poca":
                                rt_mc_poca += 1
                            elif cat == "real_data_extrap_only":
                                rt_rd_extrap += 1
                            if not rt.get("roundtrip_pass", False):
                                rt_all_pass = False
                            ex = rt.get("max_abs_extrap_mm")
                            if ex is not None and math.isfinite(float(ex)):
                                rt_vals.append(float(ex))
                if rt_count > 0 and rt_vals:
                    rt_tag = "PASS" if rt_all_pass else "FAIL"
                    rt_line = (
                        f"Cross-Frame Roundtrip ({rt_mc_poca} MC POCA + {rt_rd_extrap} Data Extrap, {rt_tag}): "
                        f"max|dExtrap| = {max(rt_vals):.2e} mm"
                    )
                elif rt_count > 0:
                    rt_line = f"Cross-Frame Roundtrip ({rt_count} checks, FAIL: no finite extrap)"
                else:
                    rt_line = "Cross-Frame Roundtrip: not executed"

                ax2.set_xticks(rx)
                ax2.set_xticklabels(rd_arms, fontsize=8.5, fontweight="bold")
                ax2.set_ylabel("Reconstructed Forward Tracks (N)")
                ax2.set_title(f"Real Data (4-st & FASERNU-05 PixelPreshower)\n{rt_line}", fontsize=9.8)
                ax2.set_ylim(0, max_rd * 1.25)
                ax2.grid(True, axis="y", alpha=0.3)
                ax2.legend(fontsize=8, ncol=1, loc="upper right")
            elif pw:
                # Part 1 ablation suite has no real-data shards; show paired overlay net delta on ax2
                pkeys = [k for k in pw if "overlay" in pw[k]]
                if pkeys:
                    px2 = np.arange(len(pkeys))
                    imp = [pw[k]["overlay"].get("improved", 0) for k in pkeys]
                    deg = [-pw[k]["overlay"].get("degraded", 0) for k in pkeys]
                    net = [pw[k]["overlay"].get("net_delta", 0) for k in pkeys]
                    ax2.bar(px2, imp, width=0.55, color="#2ca02c", alpha=0.85, label="Overlay c2R Improved (+)")
                    ax2.bar(px2, deg, width=0.55, color="#d62728", alpha=0.75, label="Overlay c2R Degraded (-)")
                    ax2.scatter(px2, net, color="black", marker="_", s=65, linewidths=2.0, zorder=5, label="Net Delta")
                    ax2.axhline(0, color="black", linewidth=0.8)
                    ax2.set_xticks(px2)
                    ax2.set_xticklabels([k.replace("_vs_", "\nvs ") for k in pkeys], fontsize=7.0 if len(pkeys) > 8 else 8.0, rotation=35 if len(pkeys) > 8 else 0, ha="right" if len(pkeys) > 8 else "center")
                    ax2.set_ylabel("Paired Overlay Events (+Improved, -Degraded)")
                    ax2.set_title("Paired 2-Track Overlay c2R Event Deltas")
                    ax2.grid(True, axis="y", alpha=0.3)
                    ax2.legend(fontsize=8.0)
                else:
                    ax2.axis("off")
            fig6_title = (
                "Phase F Pairwise Event-by-Event Deltas & Real-Data Validation"
                if rd_arms
                else "Phase F Pairwise Event-by-Event Track & Overlay Deltas"
            )
            fig.suptitle(fig6_title, fontsize=11.5, fontweight="bold", y=0.99)
            fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.95])
            _save_fig(fig, "fig06_event_by_event_and_realdata", png_dir, pdf_dir, pp, generated)

    return generated


def _aggregate_log_metrics(recs: list[dict[str, Any]], *, arm: str | None = None) -> dict[str, Any]:
    """Aggregate ERROR/WARNING/FATAL/overlap/refit/CKF2 counters across shards.

    Flags missing reco OR ntuple logs (`log_missing` / `any_log_missing`), empty 0-byte logs
    (`log_empty` / `any_log_empty`), non-terminal runs (`terminal_ok is False`), broken CKF2
    refit counter closure (`refit_closure_ok is False` or mismatch errors), and missing CKF2
    refit counters on `refit_counters_supported=True` arms.
    """
    n_missing_logs = 0
    n_empty_logs = 0
    n_terminal_failures = 0
    n_refit_closure_failures = 0
    n_refit_closure_missing = 0
    refit_closure_failed_shards: list[str] = []
    refit_closure_missing_shards: list[str] = []
    tot_errors = 0
    tot_fatals = 0
    tot_warnings = 0
    tot_refit_fb = 0
    tot_overlaps = 0
    tot_branch_mis = 0
    ckf2_refit: dict[str, int | None] = {
        "refit_not_attempted": 0,
        "refit_succeeded": 0,
        "refit_failed": 0,
        "refit_fallback_ckf": 0,
        "refit_no_output": 0,
    }
    saw_ckf2_counters = False

    for r in recs:
        meta = r["meta"]
        shard_tag = str(meta.get("shard_tag", "unknown"))
        ls = meta.get("log_stats") or {}
        lt = meta.get("log_totals")
        log_sum = meta.get("_log_summary")
        sub_logs = (log_sum.get("logs") or {}) if isinstance(log_sum, dict) else {}

        shard_log_missing = (
            ls.get("log_missing") is True
            or (isinstance(log_sum, dict) and log_sum.get("any_log_missing") is True)
            or any(isinstance(lg, dict) and lg.get("log_missing") is True for lg in sub_logs.values())
        )
        if shard_log_missing:
            n_missing_logs += 1

        shard_log_empty = (
            ls.get("log_empty") is True
            or (isinstance(log_sum, dict) and log_sum.get("any_log_empty") is True)
            or any(isinstance(lg, dict) and lg.get("log_empty") is True for lg in sub_logs.values())
        )
        if shard_log_empty:
            n_empty_logs += 1

        shard_terminal_bad = (
            ls.get("terminal_ok") is False
            or (isinstance(log_sum, dict) and log_sum.get("any_terminal_failed") is True)
            or any(isinstance(lg, dict) and lg.get("terminal_ok") is False for lg in sub_logs.values())
        )
        if shard_terminal_bad:
            n_terminal_failures += 1

        # Check refit_closure_ok & mismatch errors on reco log_stats AND any sub-log inside log_summary.json
        closure_bad = (
            ls.get("refit_closure_ok") is False
            or int(ls.get("n_refit_mismatch_errors") or 0) > 0
            or any(
                isinstance(lg, dict)
                and (lg.get("refit_closure_ok") is False or int(lg.get("n_refit_mismatch_errors") or 0) > 0)
                for lg in sub_logs.values()
            )
        )
        if closure_bad:
            n_refit_closure_failures += 1
            refit_closure_failed_shards.append(shard_tag)
        elif not shard_log_missing and not shard_log_empty:
            reco_closure = ls.get("refit_closure_ok")
            if reco_closure is None and isinstance(sub_logs.get("reco"), dict):
                reco_closure = sub_logs["reco"].get("refit_closure_ok")
            if reco_closure is None:
                n_refit_closure_missing += 1
                refit_closure_missing_shards.append(shard_tag)

        if ls.get("log_missing") is not True and ls.get("log_empty") is not True:
            if lt and lt.get("n_errors") is not None:
                tot_errors += int(lt.get("n_errors") or 0)
                tot_fatals += int(lt.get("n_fatals") or 0)
                tot_warnings += int(lt.get("n_warnings") or 0)
            else:
                tot_errors += int(ls.get("n_errors") or 0)
                tot_fatals += int(ls.get("n_fatals") or 0)
                tot_warnings += int(ls.get("n_warnings") or 0)
            tot_refit_fb += int(ls.get("n_refit_fallback") or 0)
            tot_overlaps += int(ls.get("n_layer_overlap") or 0)
            if ls.get("refit_succeeded") is not None:
                saw_ckf2_counters = True
                for ck in ckf2_refit:
                    ckf2_refit[ck] = int(ckf2_refit[ck] or 0) + int(ls.get(ck) or 0)

        for dkey in ("branch_length_mismatches_fwd", "branch_length_mismatches_bwd", "branch_length_mismatches_merge"):
            bm = meta.get(dkey) or {}
            tot_branch_mis += sum(int(v.get("n_mismatched_events", 0)) for v in bm.values())

    if not saw_ckf2_counters:
        ckf2_refit = {k: None for k in ckf2_refit}

    # Per-mode wall_s / nevents (never mix 200-ev hadronic with 20k-ev overlay!)
    wall_per_evt_by_mode: dict[str, float] = {}
    modes = sorted({r["meta"]["mode"] for r in recs})
    for m in modes:
        vals = []
        for r in recs:
            if r["meta"]["mode"] != m:
                continue
            ws = (r["meta"].get("timing") or {}).get("wall_s")
            ne = r["meta"].get("n_events") or (r["meta"].get("overlay_stats") or {}).get("n_events", 0)
            ws_f = _to_float(ws)
            if math.isfinite(ws_f) and ne and ne > 0:
                vals.append(ws_f / float(ne))
        wall_per_evt_by_mode[m] = float(np.median(vals)) if vals else math.nan

    return {
        "refit_counters_supported": bool(ARM_SPECS.get(arm or "", {}).get("refit_counters_supported", False)),
        "branch_sync_supported": bool(ARM_SPECS.get(arm or "", {}).get("branch_sync_supported", False)),
        "n_missing_logs": n_missing_logs,
        "n_empty_logs": n_empty_logs,
        "n_terminal_failures": n_terminal_failures,
        "n_refit_closure_failures": n_refit_closure_failures,
        "n_refit_closure_missing": n_refit_closure_missing,
        "refit_closure_failed_shards": refit_closure_failed_shards,
        "refit_closure_missing_shards": refit_closure_missing_shards,
        "total_errors": tot_errors,
        "total_fatals": tot_fatals,
        "total_warnings": tot_warnings,
        "total_refit_fallbacks": tot_refit_fb,
        "total_layer_overlaps": tot_overlaps,
        "total_branch_length_mismatches": tot_branch_mis,
        "ckf2_refit_totals": ckf2_refit,
        "median_wall_s_per_event_by_mode": wall_per_evt_by_mode,
    }


def _finite_timing_vals(recs: list[dict[str, Any]], key: str) -> list[float]:
    vals: list[float] = []
    for r in recs:
        v = (r["meta"].get("timing") or {}).get(key)
        fv = _to_float(v)
        if math.isfinite(fv):
            vals.append(fv)
    return vals


def _scale_mrad(grp: dict[str, Any], key: str) -> float:
    fv = _to_float((grp.get(key) or {}).get("gauss_sigma"))
    return fv * 1e3 if math.isfinite(fv) else math.nan


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate Phase F / F-v2 shards, check strict gates, and plot results.")
    parser.add_argument("--run-id", default="phase_f_v2", help="Run identifier under validation_runs/")
    parser.add_argument("--run-dir", type=Path, default=None, help="Explicit run directory (overrides --run-id)")
    parser.add_argument(
        "--suite",
        default=None,
        choices=("v2_part1", "v2_part2", "v1_pilot", "v3_core", "v3_mrd", "v3_b1ift", "v4_aligned_mat"),
        help="Validation suite preset (auto-detected from run_dir/manifest.json when omitted)",
    )
    parser.add_argument("--arms", nargs="+", default=None, help="Arms to aggregate (defaults to manifest.json, --suite, or all arms found)")
    parser.add_argument("--out-dir", "--output-dir", dest="out_dir", type=Path, default=None, help="Output report directory")
    parser.add_argument("--expected-shards", type=int, default=None, help="Expected shards per arm for --strict-gates (auto-loaded from manifest.json/--suite when omitted)")
    parser.add_argument("--strict-gates", action="store_true", help="Exit non-zero on ANY missing shard, NaN, roundtrip fail, or zero-drift gate failure")
    parser.add_argument("--check-branch-mismatches", action="store_true", help="Under --strict-gates, also fail if branch_length_mismatches > 0")
    parser.add_argument("--check-pairwise-csv", type=Path, default=None, help="Directly audit an existing pairwise_comparisons.csv with --strict-gates")
    parser.add_argument("--no-plots", action="store_true", help="Skip matplotlib figure generation")
    args = parser.parse_args()

    if args.check_pairwise_csv is not None:
        violations = check_pairwise_csv_strict(args.check_pairwise_csv)
        if violations:
            print("STRICT GATE VIOLATIONS (pairwise CSV):", file=sys.stderr)
            for v in violations:
                print(f"  FAIL: {v}", file=sys.stderr)
            return 2 if args.strict_gates else 0
        print(f"Pairwise CSV strict check PASS: {args.check_pairwise_csv}")
        return 0

    run_dir = args.run_dir or (VAL_RUNS_ROOT / args.run_id)
    out_dir = args.out_dir or (run_dir / "report")
    out_dir.mkdir(parents=True, exist_ok=True)
    bin_dir = out_dir / "bin_counts"
    bin_dir.mkdir(parents=True, exist_ok=True)

    # Auto-load manifest.json when present so --strict-gates cannot silently pass on missing/partial runs
    manifest_path = run_dir / "manifest.json"
    manifest_data: dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            manifest_data = json.loads(manifest_path.read_text())
        except Exception:
            manifest_data = {}

    effective_suite = args.suite or manifest_data.get("suite")
    shards_root = run_dir / "shards"
    found_dirs = sorted(p.name for p in shards_root.iterdir() if p.is_dir()) if shards_root.is_dir() else []

    if args.arms is not None:
        expected_arms: list[str] | None = list(args.arms)
        arms_to_scan = list(args.arms)
    elif manifest_data.get("arms"):
        expected_arms = list(manifest_data["arms"])
        extra_found = [a for a in found_dirs if a not in expected_arms]
        arms_to_scan = expected_arms + extra_found
    elif effective_suite in ("v2_part1", "v2_part2", "v1_pilot", "v3_core", "v3_mrd", "v3_b1ift", "v4_aligned_mat"):
        suite_def_arms, _ = build_suite_shards(effective_suite)
        expected_arms = list(suite_def_arms)
        arms_to_scan = list(suite_def_arms)
    else:
        ordered = [a for a in ALL_ARMS if a in found_dirs] + [a for a in found_dirs if a not in ALL_ARMS]
        expected_arms = ordered if ordered else None
        arms_to_scan = ordered if ordered else list(PHASE_F_V2_ARMS)

    if args.expected_shards is not None:
        expected_shards_per_arm: int | None = int(args.expected_shards)
    elif manifest_data.get("n_shards_per_arm") is not None:
        expected_shards_per_arm = int(manifest_data["n_shards_per_arm"])
    elif effective_suite in ("v2_part1", "v2_part2", "v1_pilot", "v3_core", "v3_mrd", "v3_b1ift", "v4_aligned_mat"):
        expected_shards_per_arm = len(build_suite_shards(effective_suite)[1])
    else:
        expected_shards_per_arm = None

    expected_shards_list: list[dict[str, Any]] | None = None
    if isinstance(manifest_data.get("shards"), list) and manifest_data["shards"]:
        expected_shards_list = list(manifest_data["shards"])
    elif effective_suite in ("v2_part1", "v2_part2", "v1_pilot", "v3_core", "v3_mrd", "v3_b1ift", "v4_aligned_mat"):
        _, suite_shards = build_suite_shards(effective_suite)
        if expected_shards_per_arm is None or expected_shards_per_arm == len(suite_shards):
            expected_shards_list = suite_shards

    recs_by_arm: dict[str, list[dict[str, Any]]] = {}
    bad_by_arm: dict[str, list[dict[str, str]]] = {}
    missing_log_sum_by_arm: dict[str, list[str]] = {}
    for arm in arms_to_scan:
        ok_recs, bad_shards, miss_ls = _scan_arm_shards(run_dir, arm)
        recs_by_arm[arm] = ok_recs
        bad_by_arm[arm] = bad_shards
        missing_log_sum_by_arm[arm] = miss_ls

    file_registry = _canonical_file_registry(list(recs_by_arm.values()))

    summary: dict[str, Any] = {
        "run_id": args.run_id,
        "run_dir": str(run_dir),
        "suite": effective_suite,
        "expected_arms": expected_arms,
        "expected_shards_per_arm": expected_shards_per_arm,
        "expected_shards": expected_shards_list,
        "arms": {},
        "failed_only_arms": {},
        "pairwise_comparisons": {},
    }

    # Track arrays across ALL directions (fwd_, bwd_, merge_) and ALL groups!
    arm_arrays: dict[str, dict[str, dict[str, np.ndarray]]] = {}
    arm_ov_recs: dict[str, list[dict[str, Any]]] = {}
    arm_rd_recs: dict[str, list[dict[str, Any]]] = {}

    for arm in arms_to_scan:
        recs = recs_by_arm[arm]
        bad_shards = bad_by_arm[arm]
        miss_ls = missing_log_sum_by_arm[arm]
        if not recs:
            if bad_shards:
                summary["failed_only_arms"][arm] = bad_shards
            continue
        mu_3st = [r for r in recs if r["meta"]["mode"] == "mc_3st" and r["meta"]["group"] in ("P1", "P2")]
        mu_4st = [r for r in recs if r["meta"]["mode"] == "mc_4st" and r["meta"]["group"] in ("P1", "P2")]
        dp_3st = [r for r in recs if r["meta"]["group"] == "P3"]
        had_recs = [r for r in recs if r["meta"]["mode"] == "mc_3st" and r["meta"]["group"] == "P5"]
        ov_recs = [r for r in recs if r["meta"]["mode"] == "overlay"]
        rd_recs = [r for r in recs if r["meta"]["mode"] == "real_data"]

        log_agg = _aggregate_log_metrics(recs, arm=arm)
        wall_vals = _finite_timing_vals(recs, "wall_s")
        rss_vals = _finite_timing_vals(recs, "max_rss_mb")
        shard_specs_obs: dict[str, dict[str, Any]] = {}
        for r in recs:
            tag = str(r["meta"].get("shard_tag", ""))
            dflags = _inspect_shard_npz_directions(r["npz_path"])
            fs_map = _compute_npz_frame_sanity(r["npz_path"], r["meta"])
            shard_specs_obs[tag] = {
                "arm": r["meta"].get("arm"),
                "shard_tag": r["meta"].get("shard_tag"),
                "input_file": r["meta"].get("input_file"),
                "skip": r["meta"].get("skip"),
                "nevents_requested": r["meta"].get("nevents_requested", r["meta"].get("nevents")),
                "mode": r["meta"].get("mode"),
                "group": r["meta"].get("group"),
                "ntup_readout_mode": r["meta"].get("ntup_readout_mode"),
                "ntup_readout_acts_rotation": r["meta"].get("ntup_readout_acts_rotation"),
                "has_fwd": dflags["fwd"],
                "has_bwd": dflags["bwd"],
                "has_merge": dflags["merge"],
                "frame_sanity": fs_map,
            }
        arm_out: dict[str, Any] = {
            "n_shards_ok": len(recs),
            "loaded_shard_tags": sorted(str(r["meta"].get("shard_tag", "")) for r in recs),
            "shard_specs_observed": shard_specs_obs,
            "n_failed_or_incomplete_shards": len(bad_shards),
            "failed_or_incomplete_shards": bad_shards,
            "n_missing_log_summary": len(miss_ls),
            "missing_log_summary_shards": miss_ls,
            "b1_raw_ntup_failures": int(sum(1 for r in recs if r["meta"].get("b1_raw_ntup_rc", 0) != 0)),
            "raw_reco_cond_bug_failures": int(sum(1 for r in recs if r["meta"].get("raw_reco_cond_bug_rc", 0) != 0)),
            "raw_ntup_overflow_bug_failures": int(sum(1 for r in recs if r["meta"].get("raw_ntup_overflow_bug_rc", 0) != 0)),
            **log_agg,
            "median_wall_s": float(np.median(wall_vals)) if wall_vals else math.nan,
            "max_rss_mb": float(np.max(rss_vals)) if rss_vals else math.nan,
            "roundtrip_checks": [],
        }

        # Collect ALL roundtrip results across P3 + P5 real data
        for r in recs:
            rt = r["meta"].get("roundtrip_off_vs_on")
            if rt is not None:
                rt_entry = {
                    "shard_tag": r["meta"]["shard_tag"],
                    "group": r["meta"]["group"],
                    "mode": r["meta"]["mode"],
                    "roundtrip": rt,
                }
                rt_entry["roundtrip_category"] = _classify_roundtrip_category(rt_entry)
                arm_out["roundtrip_checks"].append(rt_entry)
        arm_out["roundtrip_summary"] = _summarize_roundtrips(arm_out["roundtrip_checks"])

        arm_arrays[arm] = {}
        group_specs = (
            ("mc_3st_muons", mu_3st, False, ("fwd_", "bwd_")),
            ("mc_4st_muons", mu_4st, True, ("fwd_", "bwd_", "merge_")),
            ("mc_3st_dark_photon", dp_3st, False, ("fwd_", "bwd_")),
            ("mc_3st_hadronic_p5", had_recs, False, ("fwd_", "bwd_")),
        )
        for grp_name, grp_recs, is_4st, prefixes in group_specs:
            if not grp_recs:
                continue
            for pref in prefixes:
                arr = _concat_mc_group(grp_recs, pref, file_registry=file_registry)
                if arr["evt_file_id"].size == 0:
                    continue
                out_key = grp_name if pref == "fwd_" else f"{grp_name}_{pref.rstrip('_')}"
                arm_arrays[arm][out_key] = arr
                stats = summarize_mc_arrays(arr, is_4st=is_4st)
                stats["dataset_ids"] = sorted({str(r["meta"].get("dataset_id", "")) for r in grp_recs if r["meta"].get("dataset_id")})
                arm_out[out_key] = stats

        if ov_recs:
            arm_ov_recs[arm] = ov_recs

            def _sum_ov(key: str) -> dict[str, Any]:
                den = sum(r["meta"]["overlay_stats"][key]["den"] for r in ov_recs)
                num = sum(r["meta"]["overlay_stats"][key]["num"] for r in ov_recs)
                rate, lo, hi = wilson_ci(num, den)
                return {
                    "den": den,
                    "num": num,
                    "eff_pct": rate * 100.0,
                    "eff_lo_pct": lo * 100.0,
                    "eff_hi_pct": hi * 100.0,
                }

            arm_out["overlay"] = {
                "n_events": sum(r["meta"]["overlay_stats"]["n_events"] for r in ov_recs),
                "global_c2r": _sum_ov("global_c2r"),
                "crater_12p5_18p5": _sum_ov("crater_12p5_18p5"),
                "small_dY0_lt2": _sum_ov("small_dY0_lt2"),
                "small_dR1_lt5": _sum_ov("small_dR1_lt5"),
                "plateau_dR1_30_70": _sum_ov("plateau_dR1_30_70"),
            }

        if rd_recs:
            arm_rd_recs[arm] = rd_recs
            arm_out["real_data"] = [
                {
                    "shard_tag": r["meta"]["shard_tag"],
                    "n_events": r["meta"].get("n_events", 0),
                    "n_tracks_fwd": r["meta"].get("n_tracks_fwd", 0),
                    "n_tracks_merge": r["meta"].get("n_tracks_merge"),
                    "roundtrip_off_vs_on": r["meta"].get("roundtrip_off_vs_on"),
                }
                for r in rd_recs
            ]
        summary["arms"][arm] = arm_out

    # Pairwise event-by-event comparisons across ALL directions, ALL MC groups, overlay, AND real data!
    for test_arm, ref_arm, desc in COMPARISON_PAIRS:
        pair_key = f"{test_arm}_vs_{ref_arm}"
        pair_entry: dict[str, Any] = {"description": desc}
        for gk in MC_PAIRWISE_KEYS:
            if gk in arm_arrays.get(test_arm, {}) and gk in arm_arrays.get(ref_arm, {}):
                pair_entry[gk] = compare_event_by_event(arm_arrays[test_arm][gk], arm_arrays[ref_arm][gk])
        if test_arm in arm_ov_recs and ref_arm in arm_ov_recs:
            pair_entry["overlay"] = compare_overlay_arms(arm_ov_recs[test_arm], arm_ov_recs[ref_arm])
        if test_arm in arm_rd_recs and ref_arm in arm_rd_recs:
            rd_t = arm_rd_recs[test_arm]
            rd_r = arm_rd_recs[ref_arm]
            pair_entry["real_data"] = compare_real_data_arms(rd_t, rd_r)
            rd04_t = [r for r in rd_t if "fasernu05" not in r["meta"]["shard_tag"]]
            rd04_r = [r for r in rd_r if "fasernu05" not in r["meta"]["shard_tag"]]
            if rd04_t and rd04_r:
                c04 = compare_real_data_arms(rd04_t, rd04_r)
                pair_entry["real_data_fasernu04"] = c04
                # Expose fwd_-only check explicitly so merge bugfix C-1 never masks fwd drift
                by_t04 = {r["meta"]["shard_tag"]: r for r in rd04_t}
                by_r04 = {r["meta"]["shard_tag"]: r for r in rd04_r}
                st_match04 = (set(by_t04) == set(by_r04))
                pair_entry["real_data_fasernu04_fwd"] = _compare_rd_prefix(
                    sorted(set(by_t04) & set(by_r04)), by_t04, by_r04, "fwd_", st_match04
                )
            rd05_t = [r for r in rd_t if "fasernu05" in r["meta"]["shard_tag"]]
            rd05_r = [r for r in rd_r if "fasernu05" in r["meta"]["shard_tag"]]
            if rd05_t and rd05_r:
                pair_entry["real_data_fasernu05"] = compare_real_data_arms(rd05_t, rd05_r)
        if len(pair_entry) > 1:
            summary["pairwise_comparisons"][pair_key] = pair_entry

    # Global roundtrip summary separating MC POCA vs real-data extrap-only & honest cov_status
    all_rt_entries: list[dict[str, Any]] = []
    for a_data in summary["arms"].values():
        all_rt_entries.extend(a_data.get("roundtrip_checks", []))
    summary["roundtrip_summary"] = _summarize_roundtrips(all_rt_entries)

    # Evaluate strict gates using auto-loaded manifest/--suite expectations
    violations = evaluate_strict_gates(
        summary,
        expected_arms=expected_arms,
        expected_shards_per_arm=expected_shards_per_arm,
        expected_shards=expected_shards_list,
        check_branch_mismatches=args.check_branch_mismatches,
    )
    summary["strict_gates"] = {
        "passed": len(violations) == 0,
        "n_violations": len(violations),
        "violations": violations,
        "documented_intentional_deltas": collect_documented_intentional_deltas(summary),
        "legacy_branch_length_mismatches": collect_legacy_branch_mismatches(summary),
    }

    # Export bin_counts CSVs & artifact index
    for grp_key, fname in (("mc_3st_muons", "muon_3st_momentum_bins.csv"), ("mc_4st_muons", "muon_4st_momentum_bins.csv")):
        csv_path = bin_dir / fname
        with csv_path.open("w", newline="") as cf:
            w = csv.writer(cf)
            w.writerow(["arm", "bin_gev", "n_matched", "gauss_mu", "gauss_sigma", "gauss_sigma_err", "iqr68", "left_tail_pct", "qmis_pct", "qmis_lo_pct", "qmis_hi_pct"])
            for arm, a_data in summary["arms"].items():
                for b in a_data.get(grp_key, {}).get("momentum_bins", []):
                    rf = b["rel_p_fit"]
                    w.writerow([arm, b["bin"], b["n_matched"], rf["gauss_mu"], rf["gauss_sigma"], rf["gauss_sigma_err"], rf["iqr68"], b["left_tail_lt0p5_pct"], b["qmis_pct"], b["qmis_lo_pct"], b["qmis_hi_pct"]])

    with (bin_dir / "arm_headline_summary.csv").open("w", newline="") as cf:
        w = csv.writer(cf)
        w.writerow([
            "arm", "n_shards_ok", "n_missing_logs", "total_errors", "total_warnings",
            "total_refit_fallbacks", "total_layer_overlaps",
            "mu3_fid_eff_pct", "mu3_sigma", "mu3_iqr68", "mu3_left_pct", "mu3_qmis_pct", "mu3_qmis_hi_pct", "mu3_qmis_ge1T_pct", "mu3_dtx_mrad", "mu3_dty_mrad",
            "mu4_fid_eff_pct", "mu4_sigma", "mu4_iqr68", "mu4_left_pct", "mu4_qmis_pct", "mu4_qmis_ge1T_pct", "mu4_ift_pct",
            "dp_fid_eff_pct", "dp_sigma", "dp_iqr68", "dp_left_pct", "dp_qmis_pct", "dp_qmis_ge1T_pct", "dp_poca_n",
            "ov_global_c2r_pct", "ov_crater_pct", "ov_small_dY0_pct", "ov_plateau_pct",
            "raw_reco_cond_fail", "raw_ntup_ovf_fail", "b1_raw_ntup_fail",
        ])
        for arm, a in summary["arms"].items():
            m3 = a.get("mc_3st_muons", {})
            m4 = a.get("mc_4st_muons", {})
            dp = a.get("mc_3st_dark_photon", {})
            ov = a.get("overlay", {})
            w.writerow([
                arm, a["n_shards_ok"], a["n_missing_logs"], a["total_errors"], a["total_warnings"],
                a["total_refit_fallbacks"], a["total_layer_overlaps"],
                m3.get("fid_eff_pct"), m3.get("rel_p_global", {}).get("gauss_sigma"), m3.get("rel_p_global", {}).get("iqr68"), m3.get("left_tail_lt0p5_pct"), m3.get("qmis_pct"), m3.get("qmis_hi_pct"), m3.get("qmis_ge1TeV_pct"), _scale_mrad(m3, "dtx_global"), _scale_mrad(m3, "dty_global"),
                m4.get("fid_eff_pct"), m4.get("rel_p_global", {}).get("gauss_sigma"), m4.get("rel_p_global", {}).get("iqr68"), m4.get("left_tail_lt0p5_pct"), m4.get("qmis_pct"), m4.get("qmis_ge1TeV_pct"), m4.get("ift_match_frac_pct"),
                dp.get("fid_eff_pct"), dp.get("rel_p_global", {}).get("gauss_sigma"), dp.get("rel_p_global", {}).get("iqr68"), dp.get("left_tail_lt0p5_pct"), dp.get("qmis_pct"), dp.get("qmis_ge1TeV_pct"), dp.get("n_valid_poca_vertices"),
                ov.get("global_c2r", {}).get("eff_pct"), ov.get("crater_12p5_18p5", {}).get("eff_pct"), ov.get("small_dY0_lt2", {}).get("eff_pct"), ov.get("plateau_dR1_30_70", {}).get("eff_pct"),
                a["raw_reco_cond_bug_failures"], a["raw_ntup_overflow_bug_failures"], a["b1_raw_ntup_failures"],
            ])

    with (bin_dir / "pairwise_comparisons.csv").open("w", newline="") as cf:
        w = csv.writer(cf)
        w.writerow([
            "pair", "group", "n_common_matched", "n_gained", "n_lost", "net_delta",
            "common_median_abs_rel_dp", "common_max_abs_rel_dp", "common_p95_abs_rel_dp",
            "n_rel_dp_gt_1pct", "n_rel_dp_gt_10pct",
            "common_max_abs_dx_mm", "n_charge_flips", "n_extrap_mask_diffs", "max_abs_extrap_mm",
            "poca_common_valid", "poca_gained", "poca_lost", "poca_drifted",
            "qmis_ge1TeV_mcnemar_p", "zero_drift_pass",
        ])
        for pair_key, pv in summary["pairwise_comparisons"].items():
            for grp, g in pv.items():
                if grp == "description" or not isinstance(g, dict):
                    continue
                poca = g.get("poca", {})
                qm_hi = g.get("qmis_ge1TeV_mcnemar", {})
                w.writerow([
                    pair_key, grp, g.get("n_common_matched", g.get("n_common_events")),
                    g.get("n_gained", g.get("improved")), g.get("n_lost", g.get("degraded")),
                    g.get("net_delta"),
                    g.get("common_median_abs_rel_dp", g.get("median_abs_rel_dp")),
                    g.get("common_max_abs_rel_dp", g.get("max_abs_rel_dp")),
                    g.get("common_p95_abs_rel_dp", g.get("p95_abs_rel_dp")),
                    g.get("n_rel_dp_gt_1pct"), g.get("n_rel_dp_gt_10pct"),
                    g.get("common_max_abs_dx_mm", g.get("max_abs_dpos_mm", g.get("max_abs_dx0_mm"))),
                    g.get("n_charge_flips"), g.get("n_extrap_mask_diffs", g.get("n_extrap_mask_mismatches")),
                    g.get("max_abs_extrap_mm"),
                    poca.get("n_common_valid"), poca.get("n_gained"), poca.get("n_lost"), poca.get("n_drifted"),
                    qm_hi.get("p_value", g.get("mcnemar_p_value")),
                    g.get("zero_drift_pass"),
                ])

    figs = [] if args.no_plots else _make_plots(summary, out_dir / "figures")
    summary["generated_figures"] = figs
    atomic_write_json(out_dir / "phase_f_summary.json", summary)
    artifact_index = {
        "run_id": args.run_id,
        "summary_json": str(out_dir / "phase_f_summary.json"),
        "multi_page_pdf": str(out_dir / "figures" / "phase_f_validation_report.pdf"),
        "figures": [
            {
                "name": f,
                "png": str(out_dir / "figures" / "png" / f"{f}.png"),
                "pdf": str(out_dir / "figures" / "pdf" / f"{f}.pdf"),
            }
            for f in figs
        ],
        "bin_counts_csvs": sorted(str(p) for p in bin_dir.glob("*.csv")),
    }
    atomic_write_json(out_dir / "artifact_index.json", artifact_index)
    print(f"Aggregated {len(summary['arms'])} arms -> {out_dir / 'phase_f_summary.json'} ({len(figs)} figures)")

    if args.strict_gates and violations:
        print(f"STRICT GATES FAILED ({len(violations)} violations):", file=sys.stderr)
        for v in violations:
            print(f"  FAIL: {v}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
