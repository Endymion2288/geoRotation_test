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
    VAL_RUNS_ROOT,
    atomic_write_json,
    build_ablation_shards,
    build_pilot_shards,
)

_ALL_KNOWN_SHARDS = build_pilot_shards() + build_ablation_shards()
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

ZERO_DRIFT_PAIRS: frozenset[str] = frozenset({"B4_vs_B0", "B0_prereq_vs_B0", "B4_vs_B0_prereq"})

# Explicitly documented, verified bugfix deltas that are NOT unintentional drift.
# Every single exempted (pair, group) is STILL computed, reported in JSON/CSV, and recorded
# in `summary["strict_gates"]["documented_intentional_deltas"]`; all un-affected subsets
# remain hard-gated via `real_data_fasernu04_fwd`, `real_data_fasernu04`, `real_data_fasernu05`,
# and `B4_vs_B0_prereq` (so 100% of unaffected shards/directions remain strictly 0.0-gated).
INTENTIONAL_BUGFIX_EXEMPTIONS: dict[tuple[str, str], str] = {
    ("B0_prereq_vs_B0", "mc_4st_muons_merge"): "MR B0 bugfix C-1: fixes broken faser_ntuple_maker.py:372-383 4-st merge CLI (master passed wrong container)",
    ("B0_prereq_vs_B0", "real_data"): "MR B0 bugfix C-1 on Run 015849 merge (fwd strictly gated via real_data_fasernu04_fwd & real_data_fasernu05)",
    ("B0_prereq_vs_B0", "real_data_fasernu04"): "MR B0 bugfix C-1 on Run 015849 merge (fwd strictly gated via real_data_fasernu04_fwd)",
    ("B4_vs_B0_prereq", "real_data"): "MR A Option 2B-Slim restores FASERNU-05 silicon material 3/12 -> 12/12 (FASERNU-04 fwd+merge strictly gated via real_data_fasernu04)",
    ("B4_vs_B0_prereq", "real_data_fasernu05"): "MR A Option 2B-Slim restores FASERNU-05 silicon material 3/12 -> 12/12",
    ("B4_vs_B0", "mc_4st_muons_merge"): "Inherited MR B0 bugfix C-1 (pure MR A delta strictly 0.0-gated via B4_vs_B0_prereq:mc_4st_muons_merge)",
    ("B4_vs_B0", "real_data"): "Inherited MR B0 C-1 + MR A FASERNU-05 3/12->12/12 fix (FASERNU-04 fwd gated via real_data_fasernu04_fwd; merge via B4_vs_B0_prereq:real_data_fasernu04)",
    ("B4_vs_B0", "real_data_fasernu04"): "Inherited MR B0 C-1 on Run 015849 merge (fwd strictly gated via real_data_fasernu04_fwd; merge via B4_vs_B0_prereq:real_data_fasernu04)",
    ("B4_vs_B0", "real_data_fasernu05"): "MR A Option 2B-Slim restores FASERNU-05 silicon material 3/12 -> 12/12",
}

PART2_COMPARISON_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("B0_prereq", "B0", "Zero-Drift Gate: MR B0 Prereq vs Master"),
    ("B4", "B0_prereq", "Zero-Drift Gate: Pure MR A OFF (BASE_A) vs MR B0 Prereq"),
    ("B4", "B0", "Zero-Drift Gate: MR A OFF (BASE_A) vs Master"),
    ("B5", "B1", "MR A ON vs Draft !529 ON"),
    ("B6", "B0", "MR A+B OFF vs Master"),
    ("B7", "B6", "MR A+B ON vs OFF (Rotation + Equatorial covPhi)"),
    ("B7", "B5", "MR B Impact in Rotated Frame: MR A+B ON vs MR A ON"),
    ("B8", "B7", "MR D (Optional Features) ON vs MR A+B ON"),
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
        "n_truth_p_mismatches": 0,
        "n_nan_mismatches_kin": 0,
        "n_extrap_compared": 0,
        "n_extrap_mask_mismatches": 0,
        "max_abs_extrap_mm": math.nan,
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
            out["common_median_abs_rel_dp"] = float(np.median(dp_rel))
        else:
            out["common_max_abs_rel_dp"] = math.nan
            out["common_p95_abs_rel_dp"] = math.nan
            out["common_median_abs_rel_dp"] = math.nan

        for coord, out_k in (("trk_x0", "common_max_abs_dx_mm"), ("trk_y0", "common_max_abs_dy_mm"), ("trk_z0", "common_max_abs_dz_mm")):
            dmax, mmis, _ = _strict_diff_arrays(arr_test[coord][it], arr_ref[coord][ir])
            out[out_k] = dmax
            nan_mis += mmis

        # Verify truth momentum consistency on paired keys
        tp_dmax, tp_mmis, _ = _strict_diff_arrays(arr_test["trk_p_true"][it], arr_ref["trk_p_true"][ir])
        out["n_truth_p_mismatches"] = int(tp_mmis + (1 if (math.isfinite(tp_dmax) and tp_dmax > 1e-3) else 0))
        out["n_nan_mismatches_kin"] = nan_mis

        qt = arr_test["trk_charge"][it]
        qr = arr_ref["trk_charge"][ir]
        q_both = np.isfinite(qt) & np.isfinite(qr)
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
        for tgt in EXTRAP_TARGETS:
            for q in ("X", "Y"):
                ek = f"trk_{q}_at{tgt}"
                if ek in arr_test and ek in arr_ref:
                    dmax, mmis, ncmp = _strict_diff_arrays(
                        arr_test[ek][it], arr_ref[ek][ir], sentinel=EXTRAP_SENTINEL
                    )
                    ex_mis += mmis
                    if ncmp > 0 and math.isfinite(dmax):
                        max_ex = max(max_ex, dmax)
                        n_ex_cmp += ncmp
        out["n_extrap_compared"] = n_ex_cmp
        out["n_extrap_mask_mismatches"] = ex_mis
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


def _rd_event_keys(z: Any, prefix: str) -> np.ndarray:
    ev = z[f"{prefix}evt_event_id"].astype(np.int64)
    rn = (
        z[f"{prefix}evt_run_number"].astype(np.int64)
        if f"{prefix}evt_run_number" in z
        else np.zeros(ev.size, dtype=np.int64)
    )
    dt = np.dtype([("r", "<i8"), ("e", "<i8")])
    k = np.empty(ev.size, dtype=dt)
    k["r"] = rn
    k["e"] = ev
    return k


def _rd_track_keys(z: Any, prefix: str) -> np.ndarray:
    n_t = int(z[f"{prefix}trk_p0"].size)
    dt = np.dtype([("r", "<i8"), ("e", "<i8"), ("c", "<i8")])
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
    return k


def _compare_rd_prefix(
    common_tags: list[str],
    by_tag_t: dict[str, dict[str, Any]],
    by_tag_r: dict[str, dict[str, Any]],
    prefix: str,
    shard_tags_match: bool,
) -> dict[str, Any]:
    """Compare one real-data prefix (`fwd_` or `merge_`) aligned strictly by `(run, eventID)`
    and `(run, eventID, cand_idx)` — NEVER silently skipping track checks on order differences."""
    n_common_ev = 0
    n_ev_only_t = 0
    n_ev_only_r = 0
    n_trk_cnt_diff = 0
    max_dp_rel = math.nan
    max_dpos = math.nan
    max_poca_diff = math.nan
    n_poca_common = 0
    n_poca_mismatch = 0
    compared_any = False
    compared_tracks_any = False
    event_alignment_ok = True
    track_alignment_ok = True
    presence_mismatch = False
    n_shards_with_prefix = 0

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

            ekt = _rd_event_keys(zt, prefix)
            ekr = _rd_event_keys(zr, prefix)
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

            # Strict track alignment & kinematics check on (run, eventID, cand_idx)
            tkt = _rd_track_keys(zt, prefix)
            tkr = _rd_track_keys(zr, prefix)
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
            pt = zt[f"{prefix}trk_p0"][ord_t]
            pr = zr[f"{prefix}trk_p0"][ord_r]
            fin_t = np.isfinite(pt)
            fin_r = np.isfinite(pr)
            if not np.array_equal(fin_t, fin_r) or not np.all(fin_t):
                track_alignment_ok = False
                max_dp_rel = math.nan
            else:
                drel = np.abs(pt - pr) / np.maximum(np.abs(pr), 1e-9)
                dmax_p = float(np.max(drel))
                if track_alignment_ok:
                    max_dp_rel = dmax_p if not math.isfinite(max_dp_rel) else max(max_dp_rel, dmax_p)
            for ck in (f"{prefix}trk_x0", f"{prefix}trk_y0", f"{prefix}trk_z0"):
                dmax, mmis, ncmp = _strict_diff_arrays(zt[ck][ord_t], zr[ck][ord_r])
                if mmis > 0 or ncmp != tkt.size or not math.isfinite(dmax):
                    track_alignment_ok = False
                    max_dpos = math.nan
                elif track_alignment_ok:
                    max_dpos = dmax if not math.isfinite(max_dpos) else max(max_dpos, dmax)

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
        and poca_ok
        and math.isfinite(max_dp_rel)
        and max_dp_rel < 1e-6
        and math.isfinite(max_dpos)
        and max_dpos < 1e-6
    )
    return {
        "n_shards_compared": n_shards_with_prefix,
        "presence_mismatch": presence_mismatch,
        "event_alignment_ok": event_alignment_ok,
        "track_alignment_ok": track_alignment_ok,
        "compared_tracks_any": compared_tracks_any,
        "n_common_events": n_common_ev,
        "n_events_only_test": n_ev_only_t,
        "n_events_only_ref": n_ev_only_r,
        "n_track_count_diffs": n_trk_cnt_diff,
        "max_abs_rel_dp": max_dp_rel,
        "max_abs_dpos_mm": max_dpos,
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


def evaluate_strict_gates(
    summary: dict[str, Any],
    *,
    expected_arms: list[str] | None = None,
    expected_shards_per_arm: int | None = None,
    check_branch_mismatches: bool = False,
) -> list[str]:
    """Evaluate all fail-closed validation gates and return a list of violation messages.

    Any non-empty list causes `--strict-gates` to exit with a non-zero code!
    """
    violations: list[str] = []
    arms_dict = summary.get("arms", {})

    if len(arms_dict) == 0:
        violations.append("no_arms_loaded")

    for bad_arm, bad_info in (summary.get("failed_only_arms") or {}).items():
        violations.append(f"failed_only_arm:{bad_arm}({bad_info})")

    if expected_arms:
        for a in expected_arms:
            if a not in arms_dict:
                violations.append(f"missing_arm:{a}")

    for arm, a_data in arms_dict.items():
        if expected_shards_per_arm is not None and a_data.get("n_shards_ok", 0) < expected_shards_per_arm:
            violations.append(
                f"missing_shards:{arm}({a_data.get('n_shards_ok', 0)}/{expected_shards_per_arm})"
            )
        if a_data.get("n_failed_or_incomplete_shards", 0) > 0:
            violations.append(
                f"incomplete_or_failed_shards:{arm}({a_data['n_failed_or_incomplete_shards']})"
            )
        if a_data.get("n_missing_log_summary", 0) > 0:
            violations.append(
                f"missing_log_summary:{arm}({a_data['n_missing_log_summary']})"
            )
        if a_data.get("n_missing_logs", 0) > 0:
            violations.append(f"missing_logs:{arm}({a_data['n_missing_logs']})")
        if a_data.get("n_refit_closure_failures", 0) > 0:
            violations.append(
                f"refit_closure_fail:{arm}({a_data['n_refit_closure_failures']})"
            )
        if check_branch_mismatches and a_data.get("total_branch_length_mismatches", 0) > 0:
            violations.append(
                f"branch_length_mismatches:{arm}({a_data['total_branch_length_mismatches']})"
            )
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
        # Check all cross-frame roundtrip verdicts (P3 + P5 real data)
        for rt_entry in a_data.get("roundtrip_checks", []):
            rt = rt_entry.get("roundtrip")
            if rt is not None and not rt.get("roundtrip_pass", False):
                violations.append(
                    f"roundtrip_fail:{arm}:{rt_entry.get('shard_tag')}:{rt.get('failure_reasons')}"
                )

    # Check ALL zero-drift pairwise gates across ALL directions & ALL groups (incl. POCA!)
    pw = summary.get("pairwise_comparisons", {})
    for pair_key, pv in pw.items():
        if pair_key not in ZERO_DRIFT_PAIRS:
            continue
        for grp_key, g_val in pv.items():
            if grp_key == "description" or not isinstance(g_val, dict):
                continue
            if (pair_key, grp_key) in INTENTIONAL_BUGFIX_EXEMPTIONS:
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


def collect_documented_intentional_deltas(summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Record every observed delta on explicitly documented bugfix-exempted pairs/groups."""
    out: list[dict[str, Any]] = []
    pw = summary.get("pairwise_comparisons", {})
    for (pair_key, grp_key), reason in INTENTIONAL_BUGFIX_EXEMPTIONS.items():
        g_val = (pw.get(pair_key) or {}).get(grp_key)
        if not isinstance(g_val, dict):
            continue
        out.append({
            "pair": pair_key,
            "group": grp_key,
            "zero_drift_pass": bool(g_val.get("zero_drift_pass", False)),
            "reason": reason,
            "n_common": g_val.get("n_common_matched", g_val.get("n_common_events")),
            "n_gained_or_only_test": g_val.get("n_gained", g_val.get("n_events_only_test")),
            "n_lost_or_only_ref": g_val.get("n_lost", g_val.get("n_events_only_ref")),
        })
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
            if pair in ZERO_DRIFT_PAIRS and (pair, grp) not in INTENTIONAL_BUGFIX_EXEMPTIONS and zdp != "true":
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

                # Dynamically summarize B4_vs_B0 / B4_vs_B0_prereq gate status (NEVER hardcode "0/0/0"!)
                b4_b0 = pw.get("B4_vs_B0", {})
                if b4_b0:
                    all_pass = all(
                        v.get("zero_drift_pass", False)
                        for gk, v in b4_b0.items()
                        if gk != "description"
                        and isinstance(v, dict)
                        and ("B4_vs_B0", gk) not in INTENTIONAL_BUGFIX_EXEMPTIONS
                    )
                    b4_p = pw.get("B4_vs_B0_prereq", {})
                    if b4_p:
                        all_pass = all_pass and all(
                            v.get("zero_drift_pass", False)
                            for gk, v in b4_p.items()
                            if gk != "description"
                            and isinstance(v, dict)
                            and ("B4_vs_B0_prereq", gk) not in INTENTIONAL_BUGFIX_EXEMPTIONS
                        )
                    b4_status = "B4 OFF Gate: PASS" if all_pass else "B4 OFF Gate: FAIL"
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
                for a in arms_present:
                    for rt_item in summary["arms"][a].get("roundtrip_checks", []):
                        rt = rt_item.get("roundtrip")
                        if rt is not None:
                            rt_count += 1
                            if not rt.get("roundtrip_pass", False):
                                rt_all_pass = False
                            ex = rt.get("max_abs_extrap_mm")
                            if ex is not None and math.isfinite(float(ex)):
                                rt_vals.append(float(ex))
                if rt_count > 0 and rt_vals:
                    rt_tag = "PASS" if rt_all_pass else "FAIL"
                    rt_line = f"Cross-Frame Roundtrip ({rt_count} checks, {rt_tag}): max|dExtrap| = {max(rt_vals):.2e} mm"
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


def _aggregate_log_metrics(recs: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate ERROR/WARNING/FATAL/overlap/refit/CKF2 counters across shards.

    Flags missing reco OR ntuple logs (`log_summary.json["any_log_missing"]`) AND
    broken CKF2 refit counter closure (`refit_closure_ok is False`).
    """
    n_missing_logs = 0
    n_refit_closure_failures = 0
    refit_closure_failed_shards: list[str] = []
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

        # Check refit_closure_ok on reco log_stats AND any sub-log inside log_summary.json
        closure_bad = ls.get("refit_closure_ok") is False or any(
            isinstance(lg, dict) and lg.get("refit_closure_ok") is False for lg in sub_logs.values()
        )
        if closure_bad:
            n_refit_closure_failures += 1
            refit_closure_failed_shards.append(shard_tag)

        if ls.get("log_missing") is not True:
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
        "n_missing_logs": n_missing_logs,
        "n_refit_closure_failures": n_refit_closure_failures,
        "refit_closure_failed_shards": refit_closure_failed_shards,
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
        choices=("v2_part1", "v2_part2", "v1_pilot"),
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
    elif effective_suite == "v2_part1":
        expected_arms = list(PHASE_F_V2_PART1_ARMS)
        arms_to_scan = list(PHASE_F_V2_PART1_ARMS)
    elif effective_suite == "v2_part2":
        expected_arms = list(PHASE_F_V2_ARMS)
        arms_to_scan = list(PHASE_F_V2_ARMS)
    elif effective_suite == "v1_pilot":
        expected_arms = list(PHASE_F_V1_ARMS)
        arms_to_scan = list(PHASE_F_V1_ARMS)
    else:
        ordered = [a for a in ALL_ARMS if a in found_dirs] + [a for a in found_dirs if a not in ALL_ARMS]
        expected_arms = ordered if ordered else None
        arms_to_scan = ordered if ordered else list(PHASE_F_V2_ARMS)

    if args.expected_shards is not None:
        expected_shards_per_arm: int | None = int(args.expected_shards)
    elif manifest_data.get("n_shards_per_arm") is not None:
        expected_shards_per_arm = int(manifest_data["n_shards_per_arm"])
    elif effective_suite == "v2_part1":
        expected_shards_per_arm = len(build_ablation_shards())
    elif effective_suite in ("v2_part2", "v1_pilot"):
        expected_shards_per_arm = len(build_pilot_shards())
    else:
        expected_shards_per_arm = None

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

        log_agg = _aggregate_log_metrics(recs)
        wall_vals = _finite_timing_vals(recs, "wall_s")
        rss_vals = _finite_timing_vals(recs, "max_rss_mb")
        arm_out: dict[str, Any] = {
            "n_shards_ok": len(recs),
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
                arm_out["roundtrip_checks"].append({
                    "shard_tag": r["meta"]["shard_tag"],
                    "group": r["meta"]["group"],
                    "mode": r["meta"]["mode"],
                    "roundtrip": rt,
                })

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
    mc_cmp_keys = (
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
    for test_arm, ref_arm, desc in COMPARISON_PAIRS:
        pair_key = f"{test_arm}_vs_{ref_arm}"
        pair_entry: dict[str, Any] = {"description": desc}
        for gk in mc_cmp_keys:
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

    # Evaluate strict gates using auto-loaded manifest/--suite expectations
    violations = evaluate_strict_gates(
        summary,
        expected_arms=expected_arms,
        expected_shards_per_arm=expected_shards_per_arm,
        check_branch_mismatches=args.check_branch_mismatches,
    )
    summary["strict_gates"] = {
        "passed": len(violations) == 0,
        "n_violations": len(violations),
        "violations": violations,
        "documented_intentional_deltas": collect_documented_intentional_deltas(summary),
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
            "common_max_abs_rel_dp", "common_p95_abs_rel_dp", "common_max_abs_dx_mm",
            "n_charge_flips", "max_abs_extrap_mm", "poca_common_valid", "poca_drifted",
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
                    g.get("net_delta"), g.get("common_max_abs_rel_dp", g.get("max_abs_rel_dp")),
                    g.get("common_p95_abs_rel_dp"), g.get("common_max_abs_dx_mm", g.get("max_abs_dpos_mm")),
                    g.get("n_charge_flips"), g.get("max_abs_extrap_mm"),
                    poca.get("n_common_valid"), poca.get("n_drifted"),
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
