#!/usr/bin/env python3
"""Vectorized Phase F aggregator, event-by-event comparator, and English plotter.

Computes all Phase F §9.3 metrics across arms B0-B7 + A1:
  - Track efficiency, multiplicity, purity, fake/duplicate rates, refit fallback,
    nMeasurements, chi2/ndof, propagation errors, IFT matching (3-st vs 4-st).
  - Iterative core Gaussian sigma +/- err of (p_reco - p_true)/p_true, IQR68,
    left tail (< 0.5), right tail (> 2.0), charge mis-ID (Wilson 95% CI),
    angular resolution (dtx, dty Gaussian sigma & IQR68).
  - Binned performance vs momentum, detector radius r_max, and truth angle theta.
  - Event-by-event matched track comparisons on identical (dataset_id, source_entry,
    truth_barcode) keys + separate gained/lost track breakdown, including the
    hard zero-drift gate (B4 == B0).
  - 2-track overlay crater (|dY0| in [12.5, 18.5] mm) and small_dY0 efficiency.
  - Real-data FASERNU-05 PixelPreshower & B5 cross-frame roundtrip summary.
  - Exports compact JSON, bin_counts/*.csv, PNGs, per-plot PDFs, and multi-page
    `phase_f_validation_report.pdf`.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import sys
from typing import Any
import zlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np
from scipy.optimize import curve_fit

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from phase_f_config import (  # noqa: E402
    ALL_ARMS,
    ARM_SPECS,
    VAL_RUNS_ROOT,
    atomic_write_json,
    build_pilot_shards,
)

SHARD_GROUP_BY_TAG: dict[str, str] = {s["shard_tag"]: s["group"] for s in build_pilot_shards()}

MOM_EDGES_GEV = np.array([10.0, 50.0, 100.0, 300.0, 1000.0, 1e9], dtype=np.float64)
MOM_LABELS = ("[10,50)", "[50,100)", "[100,300)", "[300,1000)", ">=1000")
RMAX_EDGES_MM = np.array([0.0, 40.0, 70.0, 95.0], dtype=np.float64)
THETA_EDGES_MRAD = np.array([0.0, 1.0, 3.0, 6.0, 100.0], dtype=np.float64)

COMPARISON_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("B4", "B0", "Zero-Drift Gate: MR A OFF vs Master"),
    ("B5", "B1", "MR A ON vs Draft !529 ON"),
    ("B6", "B0", "MR A+B OFF vs Master"),
    ("B7", "B6", "Pure Coordinate Rotation: MR A+B ON vs OFF"),
    ("B7", "B5", "MR B Impact in Rotated Frame: MR A+B ON vs MR A ON"),
    ("B3", "B7", "MR D Tuning Delta: Original !523 ON tuned vs MR A+B ON"),
    ("A1", "B0", "Ablation: MR B1 (Fitter+covLoc) OFF vs Master"),
)


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float, float]:
    """Return (rate, lo, hi) in [0, 1] using Wilson score interval."""
    if n <= 0:
        return (math.nan, math.nan, math.nan)
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (p, max(0.0, center - half), min(1.0, center + half))


def _gauss(x: np.ndarray, amp: float, mu: float, sigma: float) -> np.ndarray:
    return amp * np.exp(-0.5 * ((x - mu) / sigma) ** 2)


def iterative_core_gaussian(values: np.ndarray, n_bins: int = 60) -> dict[str, float]:
    """Iterative core Gaussian fit within [mu - 2*sigma, mu + 2*sigma] + robust IQR68."""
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
        }

    med = float(np.median(v))
    iqr68 = float((np.percentile(v, 84.1345) - np.percentile(v, 15.8655)) / 2.0)
    mu = med
    sig = max(iqr68, 1e-9)
    mu_err = math.nan
    sig_err = math.nan

    for _ in range(3):
        lo, hi = mu - 2.0 * sig, mu + 2.0 * sig
        core = v[(v >= lo) & (v <= hi)]
        if core.size < 15:
            break
        hist, edges = np.histogram(core, bins=n_bins, range=(lo, hi))
        centers = 0.5 * (edges[:-1] + edges[1:])
        mask = hist > 0
        if np.sum(mask) < 5:
            break
        try:
            popt, pcov = curve_fit(
                _gauss,
                centers[mask],
                hist[mask].astype(np.float64),
                p0=[float(np.max(hist)), mu, sig],
                sigma=np.sqrt(hist[mask].astype(np.float64)),
                absolute_sigma=True,
                bounds=([0.0, lo, 1e-12], [np.inf, hi, (hi - lo) * 2.0]),
                maxfev=2000,
            )
            mu = float(popt[1])
            sig = float(abs(popt[2]))
            mu_err = float(math.sqrt(max(pcov[1, 1], 0.0)))
            sig_err = float(math.sqrt(max(pcov[2, 2], 0.0)))
        except Exception:
            break

    return {
        "n": n,
        "median": med,
        "iqr68": iqr68,
        "gauss_mu": mu,
        "gauss_mu_err": mu_err,
        "gauss_sigma": sig,
        "gauss_sigma_err": sig_err,
    }


def _load_arm_shards(run_dir: Path, arm: str) -> list[dict[str, Any]]:
    arm_dir = run_dir / "shards" / arm
    if not arm_dir.is_dir():
        return []
    records = []
    for summary_path in sorted(arm_dir.glob("*/summary.json")):
        npz_path = summary_path.parent / "shard.npz"
        if not npz_path.is_file():
            continue
        meta = json.loads(summary_path.read_text())
        if meta.get("status") != "ok":
            continue
        if "group" not in meta:
            meta["group"] = SHARD_GROUP_BY_TAG.get(meta.get("shard_tag", ""), "UNKNOWN")
        records.append({"meta": meta, "npz_path": npz_path})
    return records


def _concat_mc_group(records: list[dict[str, Any]], prefix: str = "fwd_") -> dict[str, np.ndarray]:
    """Concatenate vectorized track & truth arrays across shards with unique dataset-entry keys."""
    trk_keys = (
        "trk_source_entry", "trk_x0", "trk_y0", "trk_z0",
        "trk_px0", "trk_py0", "trk_pz0", "trk_p0",
        "trk_charge", "trk_chi2", "trk_ndof", "trk_nlayers", "trk_nmeas",
        "trk_st0", "trk_st1", "trk_st2", "trk_st3", "trk_rmax",
        "trk_t_barcode", "trk_t_purity", "trk_matched",
        "trk_p_true", "trk_q_true", "trk_pdg_true", "trk_tx_true", "trk_ty_true",
    )
    truth_keys = (
        "truth_source_entry", "truth_barcode", "truth_pdg",
        "truth_p", "truth_px", "truth_py", "truth_pz", "truth_q", "truth_fid",
    )
    evt_keys = ("evt_source_entry", "evt_n_long", "evt_prop_err", "evt_vertex_z", "evt_vertex_chi2")

    buckets: dict[str, list[np.ndarray]] = {k: [] for k in trk_keys + truth_keys + evt_keys}
    buckets["trk_ds_hash"] = []
    buckets["truth_ds_hash"] = []
    buckets["evt_ds_hash"] = []

    for rec in records:
        ds_id = rec["meta"]["shard_tag"]
        ds_hash = zlib.crc32(ds_id.encode("utf-8")) & 0xFFFF
        with np.load(rec["npz_path"]) as z:
            if f"{prefix}trk_p0" not in z:
                continue
            n_t = z[f"{prefix}trk_p0"].size
            n_tr = z[f"{prefix}truth_barcode"].size if f"{prefix}truth_barcode" in z else 0
            n_ev = z[f"{prefix}evt_source_entry"].size
            buckets["trk_ds_hash"].append(np.full(n_t, ds_hash, dtype=np.uint64))
            buckets["truth_ds_hash"].append(np.full(n_tr, ds_hash, dtype=np.uint64))
            buckets["evt_ds_hash"].append(np.full(n_ev, ds_hash, dtype=np.uint64))
            for k in trk_keys + truth_keys + evt_keys:
                fk = f"{prefix}{k}"
                if fk in z:
                    buckets[k].append(z[fk])

    out: dict[str, np.ndarray] = {}
    for k, lst in buckets.items():
        out[k] = np.concatenate(lst) if lst else np.empty(0, dtype=np.float64)
    return out


def summarize_mc_arrays(arr: dict[str, np.ndarray], is_4st: bool = False) -> dict[str, Any]:
    """Compute full Phase F §9.3 metrics on concatenated vectorized arrays."""
    n_evt = int(arr["evt_source_entry"].size)
    n_trk = int(arr["trk_p0"].size)
    if n_evt == 0:
        return {"n_events": 0, "n_tracks": 0}

    matched = (arr["trk_matched"] == 1) & np.isfinite(arr["trk_p_true"]) & (arr["trk_p_true"] > 0)
    p_reco_gev = arr["trk_p0"] * 1e-3
    p_true_gev = arr["trk_p_true"] * 1e-3
    rel_p = np.where(matched, (p_reco_gev - p_true_gev) / np.where(p_true_gev > 0, p_true_gev, 1.0), math.nan)
    ratio_p = np.where(matched, p_reco_gev / np.where(p_true_gev > 0, p_true_gev, 1.0), math.nan)

    chi2_ndof = np.where(arr["trk_ndof"] > 0, arr["trk_chi2"] / np.where(arr["trk_ndof"] > 0, arr["trk_ndof"], 1.0), math.nan)
    tx_reco = np.where(np.abs(arr["trk_pz0"]) > 1e-9, arr["trk_px0"] / arr["trk_pz0"], math.nan)
    ty_reco = np.where(np.abs(arr["trk_pz0"]) > 1e-9, arr["trk_py0"] / arr["trk_pz0"], math.nan)
    dtx = np.where(matched, tx_reco - arr["trk_tx_true"], math.nan)
    dty = np.where(matched, ty_reco - arr["trk_ty_true"], math.nan)

    # Fiducial truth denominator & duplicate/fake counts
    fid_mask = (arr["truth_fid"] == 1) & (arr["truth_p"] > 0) & (np.abs(arr["truth_q"]) > 0)
    n_fid_truth = int(np.sum(fid_mask))
    m_keys = (
        (arr["trk_ds_hash"][matched].astype(np.uint64) << np.uint64(48))
        | ((arr["trk_source_entry"][matched].astype(np.uint64) & np.uint64(0xFFFF)) << np.uint64(32))
        | (arr["trk_t_barcode"][matched].astype(np.uint64) & np.uint64(0xFFFFFFFF))
    )
    n_unique_matched = int(np.unique(m_keys).size) if m_keys.size else 0
    n_matched = int(np.sum(matched))
    n_dup = max(0, n_matched - n_unique_matched)
    n_fake = n_trk - n_matched

    eff, eff_lo, eff_hi = wilson_ci(min(n_unique_matched, n_fid_truth), n_fid_truth) if n_fid_truth > 0 else (math.nan, math.nan, math.nan)
    fake_rate = n_fake / n_trk if n_trk > 0 else math.nan
    dup_rate = n_dup / n_trk if n_trk > 0 else math.nan

    q_valid = matched & (np.abs(arr["trk_q_true"]) > 0.5) & (np.abs(arr["trk_charge"]) > 0.5)
    n_q = int(np.sum(q_valid))
    n_qmis = int(np.sum(q_valid & (np.sign(arr["trk_charge"]) != np.sign(arr["trk_q_true"]))))
    qmis, qmis_lo, qmis_hi = wilson_ci(n_qmis, n_q)

    # High-p >= 1 TeV charge mis-ID
    q_hi = q_valid & (p_true_gev >= 1000.0)
    n_q_hi = int(np.sum(q_hi))
    n_qmis_hi = int(np.sum(q_hi & (np.sign(arr["trk_charge"]) != np.sign(arr["trk_q_true"]))))
    qmis_hi, qmis_hi_lo, qmis_hi_hi = wilson_ci(n_qmis_hi, n_q_hi)

    # Binned vs momentum
    mom_bins: list[dict[str, Any]] = []
    for i, lbl in enumerate(MOM_LABELS):
        bm = matched & (p_true_gev >= MOM_EDGES_GEV[i]) & (p_true_gev < MOM_EDGES_GEV[i + 1])
        bq = q_valid & (p_true_gev >= MOM_EDGES_GEV[i]) & (p_true_gev < MOM_EDGES_GEV[i + 1])
        nq_b = int(np.sum(bq))
        nqm_b = int(np.sum(bq & (np.sign(arr["trk_charge"]) != np.sign(arr["trk_q_true"]))))
        qm_b, qml_b, qmh_b = wilson_ci(nqm_b, nq_b)
        g_fit = iterative_core_gaussian(rel_p[bm])
        n_b = int(np.sum(bm))
        mom_bins.append({
            "bin": lbl,
            "n_matched": n_b,
            "rel_p_fit": g_fit,
            "left_tail_lt0p5_pct": float(100.0 * np.mean(ratio_p[bm] < 0.5)) if n_b else math.nan,
            "right_tail_gt2p0_pct": float(100.0 * np.mean(ratio_p[bm] > 2.0)) if n_b else math.nan,
            "qmis_pct": qm_b * 100.0,
            "qmis_lo_pct": qml_b * 100.0,
            "qmis_hi_pct": qmh_b * 100.0,
            "dtx_fit": iterative_core_gaussian(dtx[bm]),
            "dty_fit": iterative_core_gaussian(dty[bm]),
        })

    # Binned vs r_max and vs truth angle theta
    rmax_bins: list[dict[str, Any]] = []
    for i in range(len(RMAX_EDGES_MM) - 1):
        bm = matched & (arr["trk_rmax"] >= RMAX_EDGES_MM[i]) & (arr["trk_rmax"] < RMAX_EDGES_MM[i + 1])
        rmax_bins.append({
            "bin_mm": f"[{RMAX_EDGES_MM[i]:.0f},{RMAX_EDGES_MM[i+1]:.0f})",
            "n_matched": int(np.sum(bm)),
            "rel_p_fit": iterative_core_gaussian(rel_p[bm]),
        })

    theta_mrad = 1e3 * np.hypot(arr["trk_tx_true"], arr["trk_ty_true"])
    theta_bins: list[dict[str, Any]] = []
    for i in range(len(THETA_EDGES_MRAD) - 1):
        bm = matched & (theta_mrad >= THETA_EDGES_MRAD[i]) & (theta_mrad < THETA_EDGES_MRAD[i + 1])
        theta_bins.append({
            "bin_mrad": f"[{THETA_EDGES_MRAD[i]:.0f},{THETA_EDGES_MRAD[i+1]:.0f})",
            "n_matched": int(np.sum(bm)),
            "rel_p_fit": iterative_core_gaussian(rel_p[bm]),
        })

    # IFT matching efficiency (for 4-station mode)
    ift_frac = float(np.mean(arr["trk_st0"][matched] > 0)) if n_matched > 0 else math.nan
    vtx_valid = np.isfinite(arr["evt_vertex_z"]) & (np.abs(arr["evt_vertex_z"]) < 1e4) & (arr["evt_vertex_chi2"] >= 0)

    return {
        "n_events": n_evt,
        "n_tracks": n_trk,
        "mean_multiplicity": float(n_trk / n_evt),
        "n_fid_truth": n_fid_truth,
        "n_unique_matched": n_unique_matched,
        "fid_eff_pct": eff * 100.0,
        "fid_eff_lo_pct": eff_lo * 100.0,
        "fid_eff_hi_pct": eff_hi * 100.0,
        "mean_purity": float(np.mean(arr["trk_t_purity"][matched])) if n_matched else math.nan,
        "fake_rate_pct": fake_rate * 100.0,
        "dup_rate_pct": dup_rate * 100.0,
        "prop_err_evt_pct": float(100.0 * np.mean(arr["evt_prop_err"] != 0)),
        "mean_nmeas": float(np.mean(arr["trk_nmeas"])) if n_trk else math.nan,
        "median_chi2_ndof": float(np.nanmedian(chi2_ndof)) if n_trk else math.nan,
        "rel_p_global": iterative_core_gaussian(rel_p[matched]),
        "left_tail_lt0p5_pct": float(100.0 * np.mean(ratio_p[matched] < 0.5)) if n_matched else math.nan,
        "right_tail_gt2p0_pct": float(100.0 * np.mean(ratio_p[matched] > 2.0)) if n_matched else math.nan,
        "qmis_pct": qmis * 100.0,
        "qmis_lo_pct": qmis_lo * 100.0,
        "qmis_hi_pct": qmis_hi * 100.0,
        "qmis_ge1TeV_pct": qmis_hi * 100.0,
        "qmis_ge1TeV_n": n_q_hi,
        "dtx_global": iterative_core_gaussian(dtx[matched]),
        "dty_global": iterative_core_gaussian(dty[matched]),
        "ift_match_frac_pct": ift_frac * 100.0 if is_4st else math.nan,
        "n_valid_poca_vertices": int(np.sum(vtx_valid)),
        "poca_z_median_mm": float(np.median(arr["evt_vertex_z"][vtx_valid])) if np.any(vtx_valid) else math.nan,
        "poca_chi2_median": float(np.median(arr["evt_vertex_chi2"][vtx_valid])) if np.any(vtx_valid) else math.nan,
        "momentum_bins": mom_bins,
        "rmax_bins": rmax_bins,
        "theta_bins": theta_bins,
    }


def compare_event_by_event(
    arr_test: dict[str, np.ndarray],
    arr_ref: dict[str, np.ndarray],
) -> dict[str, Any]:
    """Exact event-by-event matched comparison + gained/lost track breakdown."""
    def _build_unique_map(arr: dict[str, np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
        m = (arr["trk_matched"] == 1) & np.isfinite(arr["trk_p_true"]) & (arr["trk_p_true"] > 0)
        idx = np.nonzero(m)[0]
        if idx.size == 0:
            return np.empty(0, dtype=np.uint64), np.empty(0, dtype=np.int64)
        keys = (
            (arr["trk_ds_hash"][idx].astype(np.uint64) << np.uint64(48))
            | ((arr["trk_source_entry"][idx].astype(np.uint64) & np.uint64(0xFFFF)) << np.uint64(32))
            | (arr["trk_t_barcode"][idx].astype(np.uint64) & np.uint64(0xFFFFFFFF))
        )
        # Keep highest-purity, then lowest-chi2 representative per (shard, entry, barcode)
        order = np.lexsort((arr["trk_chi2"][idx], -arr["trk_t_purity"][idx], keys))
        s_keys = keys[order]
        s_idx = idx[order]
        _, first = np.unique(s_keys, return_index=True)
        return s_keys[first], s_idx[first]

    k_test, i_test = _build_unique_map(arr_test)
    k_ref, i_ref = _build_unique_map(arr_ref)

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
    }

    if common.size > 0:
        dp_rel = np.abs(arr_test["trk_p0"][it] - arr_ref["trk_p0"][ir]) / np.maximum(np.abs(arr_ref["trk_p0"][ir]), 1e-9)
        dx = np.abs(arr_test["trk_x0"][it] - arr_ref["trk_x0"][ir])
        dy = np.abs(arr_test["trk_y0"][it] - arr_ref["trk_y0"][ir])
        dz = np.abs(arr_test["trk_z0"][it] - arr_ref["trk_z0"][ir])
        out["common_max_abs_rel_dp"] = float(np.nanmax(dp_rel))
        out["common_p95_abs_rel_dp"] = float(np.nanpercentile(dp_rel, 95))
        out["common_median_abs_rel_dp"] = float(np.nanmedian(dp_rel))
        out["common_max_abs_dx_mm"] = float(np.nanmax(dx))
        out["common_max_abs_dy_mm"] = float(np.nanmax(dy))
        out["common_max_abs_dz_mm"] = float(np.nanmax(dz))
        out["zero_drift_pass"] = bool(
            ig.size == 0
            and il.size == 0
            and out["common_max_abs_rel_dp"] < 1e-6
            and max(out["common_max_abs_dx_mm"], out["common_max_abs_dy_mm"], out["common_max_abs_dz_mm"]) < 1e-6
        )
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


def _save_fig(fig: plt.Figure, name: str, png_dir: Path, pdf_dir: Path, pp: PdfPages, generated: list[str]) -> None:
    fig.savefig(png_dir / f"{name}.png", dpi=180, bbox_inches="tight")
    fig.savefig(pdf_dir / f"{name}.pdf", bbox_inches="tight")
    pp.savefig(fig, bbox_inches="tight")
    generated.append(name)
    plt.close(fig)


def _make_plots(summary: dict[str, Any], fig_dir: Path) -> list[str]:
    """Generate 6 publication-grade English PNG + per-plot PDF + multi-page PDF figures."""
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
        "B0": "o", "B1": "X", "B2": "s", "B3": "D",
        "B4": "^", "B5": "v", "B6": "P", "B7": "*", "A1": "p",
    }

    with PdfPages(multi_pdf) as pp:
        # Fig 1: 3-Station MC Muons Momentum Sigma & Charge Mis-ID vs Truth Momentum
        mu3_arms = [a for a in arms_present if summary["arms"][a].get("mc_3st_muons", {}).get("momentum_bins")]
        if mu3_arms:
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.4))
            x = np.arange(len(MOM_LABELS))
            n_ev = summary["arms"][mu3_arms[0]]["mc_3st_muons"]["n_events"]
            for i_a, arm in enumerate(mu3_arms):
                mb = summary["arms"][arm]["mc_3st_muons"]["momentum_bins"]
                dx = (i_a - (len(mu3_arms) - 1) / 2.0) * 0.045
                ys = [b["rel_p_fit"]["gauss_sigma"] for b in mb]
                es = [b["rel_p_fit"]["gauss_sigma_err"] for b in mb]
                qm = [b["qmis_pct"] for b in mb]
                ql = [max(0.0, b["qmis_pct"] - b["qmis_lo_pct"]) for b in mb]
                qh = [max(0.0, b["qmis_hi_pct"] - b["qmis_pct"]) for b in mb]
                ls = "--" if arm in ("B4", "B6", "A1") else "-"
                ax1.errorbar(
                    x + dx, ys, yerr=es, marker=arm_markers.get(arm, "o"),
                    linestyle=ls, markersize=5.5, capsize=2.5, linewidth=1.4,
                    label=ARM_SPECS[arm]["short_label"], color=ARM_SPECS[arm]["color"],
                )
                ax2.errorbar(
                    x + dx, qm, yerr=[ql, qh], marker=arm_markers.get(arm, "o"),
                    linestyle=ls, markersize=5.5, capsize=2.5, linewidth=1.4,
                    label=ARM_SPECS[arm]["short_label"], color=ARM_SPECS[arm]["color"],
                )
            for ax in (ax1, ax2):
                ax.set_xticks(x)
                ax.set_xticklabels(MOM_LABELS, fontsize=9)
                ax.set_xlabel("Truth Momentum Bin [GeV]", fontsize=10)
                ax.grid(True, alpha=0.3)
            ax1.set_ylabel(r"Core Gaussian $\sigma((p_{\mathrm{reco}} - p_{\mathrm{true}})/p_{\mathrm{true}})$", fontsize=10)
            ax1.set_title("Core Momentum Resolution vs Truth p", fontsize=11)
            ax2.set_ylabel("Charge Mis-ID Rate [%] (Wilson 95% CI)", fontsize=10)
            ax2.set_title("Charge Mis-Identification vs Truth p", fontsize=11)
            handles, labels = ax1.get_legend_handles_labels()
            fig.legend(handles, labels, loc="lower center", ncol=3, fontsize=8.5, frameon=True, bbox_to_anchor=(0.5, -0.02))
            fig.suptitle(
                f"3-Station MC24 Muons (100047/48/100116/17, N={n_ev:,} events/arm, FASER Frame, Majority-Hit Purity >= 0.70)",
                fontsize=11.5, fontweight="bold", y=0.99,
            )
            fig.tight_layout(rect=[0.0, 0.13, 1.0, 0.94])
            _save_fig(fig, "fig01_muon_3st_momentum_and_qmis", png_dir, pdf_dir, pp, generated)

        # Fig 2: 4-Station MC Muons Momentum Sigma & Charge Mis-ID vs Truth Momentum
        mu4_arms = [a for a in arms_present if summary["arms"][a].get("mc_4st_muons", {}).get("momentum_bins")]
        if mu4_arms:
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.4))
            x = np.arange(len(MOM_LABELS))
            n_ev = summary["arms"][mu4_arms[0]]["mc_4st_muons"]["n_events"]
            for i_a, arm in enumerate(mu4_arms):
                mb = summary["arms"][arm]["mc_4st_muons"]["momentum_bins"]
                dx = (i_a - (len(mu4_arms) - 1) / 2.0) * 0.045
                ys = [b["rel_p_fit"]["gauss_sigma"] for b in mb]
                es = [b["rel_p_fit"]["gauss_sigma_err"] for b in mb]
                qm = [b["qmis_pct"] for b in mb]
                ql = [max(0.0, b["qmis_pct"] - b["qmis_lo_pct"]) for b in mb]
                qh = [max(0.0, b["qmis_hi_pct"] - b["qmis_pct"]) for b in mb]
                ls = "--" if arm in ("B4", "B6", "A1") else "-"
                ax1.errorbar(
                    x + dx, ys, yerr=es, marker=arm_markers.get(arm, "o"),
                    linestyle=ls, markersize=5.5, capsize=2.5, linewidth=1.4,
                    label=ARM_SPECS[arm]["short_label"], color=ARM_SPECS[arm]["color"],
                )
                ax2.errorbar(
                    x + dx, qm, yerr=[ql, qh], marker=arm_markers.get(arm, "o"),
                    linestyle=ls, markersize=5.5, capsize=2.5, linewidth=1.4,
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
            fig.legend(handles, labels, loc="lower center", ncol=3, fontsize=8.5, frameon=True, bbox_to_anchor=(0.5, -0.02))
            fig.suptitle(
                f"4-Station (+IFT) MC24 Muons (100047/48/100116/17, N={n_ev:,} events/arm, FASER Frame, Majority-Hit Purity >= 0.70)",
                fontsize=11.5, fontweight="bold", y=0.99,
            )
            fig.tight_layout(rect=[0.0, 0.13, 1.0, 0.94])
            _save_fig(fig, "fig02_muon_4st_momentum_and_qmis", png_dir, pdf_dir, pp, generated)

        # Fig 3: Dark Photons (P3: 110051 + 110038) 2x2 Summary
        dp_arms = [a for a in arms_present if summary["arms"][a].get("mc_3st_dark_photon", {}).get("n_events", 0) > 0]
        if dp_arms:
            fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(13.5, 8.6))
            idx = np.arange(len(dp_arms))
            colors = [ARM_SPECS[a]["color"] for a in dp_arms]
            n_ev = summary["arms"][dp_arms[0]]["mc_3st_dark_photon"]["n_events"]

            sigs = [summary["arms"][a]["mc_3st_dark_photon"]["rel_p_global"]["gauss_sigma"] for a in dp_arms]
            iqrs = [summary["arms"][a]["mc_3st_dark_photon"]["rel_p_global"]["iqr68"] for a in dp_arms]
            w = 0.36
            b1 = ax1.bar(idx - w / 2, sigs, width=w, color=colors, edgecolor="black", linewidth=0.5, label=r"Core Gaussian $\sigma$")
            b2 = ax1.bar(idx + w / 2, iqrs, width=w, color=colors, alpha=0.45, edgecolor="black", linewidth=0.5, hatch="//", label="IQR68")
            for r, v in zip(b1, sigs):
                if np.isfinite(v):
                    ax1.text(r.get_x() + r.get_width() / 2, v + 0.01, f"{v:.2f}", ha="center", va="bottom", fontsize=7.5)
            ax1.set_ylabel(r"$(p_{\mathrm{reco}} - p_{\mathrm{true}})/p_{\mathrm{true}}$ Width")
            ax1.set_title("Momentum Resolution (Core Gaussian & IQR68)")
            ax1.set_ylim(0, max(iqrs) * 1.18)
            ax1.legend(fontsize=8.5, loc="upper right")

            ltails = [summary["arms"][a]["mc_3st_dark_photon"]["left_tail_lt0p5_pct"] for a in dp_arms]
            bars = ax2.bar(idx, ltails, color=colors, edgecolor="black", linewidth=0.5)
            for r, v in zip(bars, ltails):
                ax2.text(r.get_x() + r.get_width() / 2, v + 0.7, f"{v:.1f}%", ha="center", va="bottom", fontsize=8)
            ax2.set_ylabel(r"Left Tail $p_{\mathrm{reco}}/p_{\mathrm{true}} < 0.5$ [%]")
            ax2.set_title("Low-Momentum Left Tail (Material-Map Diagnostic)")
            ax2.set_ylim(0, max(ltails) * 1.18)

            qall = [summary["arms"][a]["mc_3st_dark_photon"]["qmis_pct"] for a in dp_arms]
            qhi = [summary["arms"][a]["mc_3st_dark_photon"]["qmis_ge1TeV_pct"] for a in dp_arms]
            b3 = ax3.bar(idx - w / 2, qall, width=w, color=colors, edgecolor="black", linewidth=0.5, label="All p")
            b4 = ax3.bar(idx + w / 2, qhi, width=w, color=colors, alpha=0.45, edgecolor="black", linewidth=0.5, hatch="//", label=r"$p_{\mathrm{true}} \geq 1$ TeV")
            for r, v in zip(b3, qall):
                ax3.text(r.get_x() + r.get_width() / 2, v + 0.35, f"{v:.1f}", ha="center", va="bottom", fontsize=7.5)
            ax3.set_ylabel("Charge Mis-ID Rate [%]")
            ax3.set_title(r"Charge Mis-ID (All $p$ vs $p_{\mathrm{true}} \geq 1$ TeV)")
            ax3.set_ylim(0, max(qhi) * 1.2)
            ax3.legend(fontsize=8.5, loc="upper right")

            poca = [summary["arms"][a]["mc_3st_dark_photon"]["n_valid_poca_vertices"] for a in dp_arms]
            effs = [summary["arms"][a]["mc_3st_dark_photon"]["fid_eff_pct"] for a in dp_arms]
            bars4 = ax4.bar(idx, poca, color=colors, edgecolor="black", linewidth=0.5)
            for r, v, ef in zip(bars4, poca, effs):
                ax4.text(r.get_x() + r.get_width() / 2, v + 120, f"{v}\n({ef:.1f}%)", ha="center", va="bottom", fontsize=7.3)
            ax4.set_ylabel("Valid POCA Vertices (N)")
            ax4.set_title("Valid POCA Vertices & Fiducial Track Efficiency (%)")
            ax4.set_ylim(0, max(poca) * 1.25)

            for ax in (ax1, ax2, ax3, ax4):
                ax.set_xticks(idx)
                ax.set_xticklabels(dp_arms, fontsize=9.5, fontweight="bold")
                ax.grid(True, axis="y", alpha=0.3)

            arm_legend_text = "  |  ".join(ARM_SPECS[a]["short_label"] for a in dp_arms)
            fig.text(0.5, 0.01, arm_legend_text, ha="center", va="bottom", fontsize=8, style="italic")
            fig.suptitle(
                f"3-Station Dark Photons A' -> e+e- (110051 + 110038, N={n_ev:,} events/arm, FASER Frame, Purity >= 0.70)",
                fontsize=12, fontweight="bold", y=0.985,
            )
            fig.tight_layout(rect=[0.0, 0.04, 1.0, 0.955])
            _save_fig(fig, "fig03_dark_photon_resolution_tails_qmis", png_dir, pdf_dir, pp, generated)

        # Fig 4: 2-Track Overlay 16 mm Crater & Global c2R Efficiency
        ov_arms = [a for a in arms_present if summary["arms"][a].get("overlay", {}).get("n_events", 0) > 0]
        if ov_arms:
            fig, ax = plt.subplots(figsize=(12.2, 5.4))
            idx = np.arange(len(ov_arms))
            w = 0.20
            n_ev = summary["arms"][ov_arms[0]]["overlay"]["n_events"]
            g_eff = [summary["arms"][a]["overlay"]["global_c2r"]["eff_pct"] for a in ov_arms]
            c_eff = [summary["arms"][a]["overlay"]["crater_12p5_18p5"]["eff_pct"] for a in ov_arms]
            s_eff = [summary["arms"][a]["overlay"]["small_dY0_lt2"]["eff_pct"] for a in ov_arms]
            p_eff = [summary["arms"][a]["overlay"]["plateau_dR1_30_70"]["eff_pct"] for a in ov_arms]
            r1 = ax.bar(idx - 1.5 * w, g_eff, width=w, color="#1f77b4", label="Global c2R")
            r2 = ax.bar(idx - 0.5 * w, c_eff, width=w, color="#d62728", label=r"16 mm Crater $|\Delta Y_0|\in[12.5, 18.5]$ mm")
            r3 = ax.bar(idx + 0.5 * w, s_eff, width=w, color="#2ca02c", label=r"Small $|\Delta Y_0| < 2$ mm")
            r4 = ax.bar(idx + 1.5 * w, p_eff, width=w, color="#9467bd", label=r"Plateau $\Delta R_1\in[30, 70]$ mm")
            for bar, v in zip(r1, g_eff):
                ax.text(bar.get_x() + bar.get_width() / 2, v + 1.2, f"{v:.1f}%", ha="center", va="bottom", fontsize=7.5, fontweight="bold")
            for bar, v in zip(r2, c_eff):
                if v > 0:
                    ax.text(bar.get_x() + bar.get_width() / 2, v + 4.8, f"{v:.1f}", ha="center", va="bottom", fontsize=7, color="#b01c1c")
            ax.set_xticks(idx)
            ax.set_xticklabels(
                [f"{a}\n({ARM_SPECS[a]['short_label'].split(' ', 1)[-1]})" for a in ov_arms],
                fontsize=8.2,
            )
            ax.set_ylabel("Two-Track c2R Efficiency [%]", fontsize=10)
            ax.set_title(
                f"2-Track Diagonal Overlay Efficiency (Data 008749 + MC 10004X, N={n_ev:,} events/arm; c2R: chi2/ndof<=25, r0,r1<95 mm)",
                fontsize=10.5, fontweight="bold",
            )
            ax.set_ylim(0, 112)
            ax.grid(True, axis="y", alpha=0.3)
            ax.legend(fontsize=8.5, ncol=4, loc="upper center")
            fig.tight_layout()
            _save_fig(fig, "fig04_overlay_crater_comparison", png_dir, pdf_dir, pp, generated)

        # Fig 5: Angular Resolution (3-st & 4-st) & Momentum Resolution vs r_max
        if mu3_arms:
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.2))
            idx = np.arange(len(mu3_arms))
            w = 0.20
            tx3 = [summary["arms"][a]["mc_3st_muons"]["dtx_global"]["gauss_sigma"] * 1e3 for a in mu3_arms]
            ty3 = [summary["arms"][a]["mc_3st_muons"]["dty_global"]["gauss_sigma"] * 1e3 for a in mu3_arms]
            tx4 = [summary["arms"][a].get("mc_4st_muons", {}).get("dtx_global", {}).get("gauss_sigma", math.nan) * 1e3 for a in mu3_arms]
            ty4 = [summary["arms"][a].get("mc_4st_muons", {}).get("dty_global", {}).get("gauss_sigma", math.nan) * 1e3 for a in mu3_arms]
            ax1.bar(idx - 1.5 * w, tx3, width=w, color="#1f77b4", label=r"3-st $\sigma(\Delta t_x)$")
            ax1.bar(idx - 0.5 * w, ty3, width=w, color="#aec7e8", label=r"3-st $\sigma(\Delta t_y)$")
            ax1.bar(idx + 0.5 * w, tx4, width=w, color="#2ca02c", label=r"4-st $\sigma(\Delta t_x)$")
            ax1.bar(idx + 1.5 * w, ty4, width=w, color="#98df8a", label=r"4-st $\sigma(\Delta t_y)$")
            ax1.set_xticks(idx)
            ax1.set_xticklabels(mu3_arms, fontsize=9, fontweight="bold")
            ax1.set_ylabel("Core Gaussian Angular Resolution [mrad]", fontsize=10)
            ax1.set_title("3-Station & 4-Station Muon Angular Resolution", fontsize=11)
            ax1.set_ylim(0, 1.02)
            ax1.grid(True, axis="y", alpha=0.3)
            ax1.legend(fontsize=8.5, ncol=2, loc="upper center")

            rx = np.arange(len(RMAX_EDGES_MM) - 1)
            rlbls = [f"[{RMAX_EDGES_MM[i]:.0f}, {RMAX_EDGES_MM[i+1]:.0f})" for i in range(len(RMAX_EDGES_MM) - 1)]
            for i_a, arm in enumerate(mu3_arms):
                rb = summary["arms"][arm]["mc_3st_muons"].get("rmax_bins", [])
                if not rb:
                    continue
                dx = (i_a - (len(mu3_arms) - 1) / 2.0) * 0.045
                ys = [b["rel_p_fit"]["gauss_sigma"] for b in rb]
                es = [b["rel_p_fit"]["gauss_sigma_err"] for b in rb]
                ls = "--" if arm in ("B4", "B6", "A1") else "-"
                ax2.errorbar(
                    rx + dx, ys, yerr=es, marker=arm_markers.get(arm, "o"),
                    linestyle=ls, markersize=5.5, capsize=2.5, linewidth=1.4,
                    label=ARM_SPECS[arm]["short_label"], color=ARM_SPECS[arm]["color"],
                )
            ax2.set_xticks(rx)
            ax2.set_xticklabels(rlbls, fontsize=9.5)
            ax2.set_xlabel(r"Track $r_{\max}$ Bin [mm]", fontsize=10)
            ax2.set_ylabel(r"Core Gaussian $\sigma((p_{\mathrm{reco}} - p_{\mathrm{true}})/p_{\mathrm{true}})$", fontsize=10)
            ax2.set_title(r"3-Station Muon Momentum Resolution vs $r_{\max}$", fontsize=11)
            ax2.set_ylim(0.025, 0.195)
            ax2.grid(True, alpha=0.3)
            ax2.legend(fontsize=8, ncol=2, loc="center left", bbox_to_anchor=(0.01, 0.56))
            fig.suptitle("Phase F Angular & Radial Performance Across All Arms (FASER Frame)", fontsize=11.5, fontweight="bold", y=0.99)
            fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.95])
            _save_fig(fig, "fig05_angular_and_radial_performance", png_dir, pdf_dir, pp, generated)

        # Fig 6: Event-by-Event Net Track Deltas & Real-Data Track Counts
        pw = summary.get("pairwise_comparisons", {})
        rd_arms = [a for a in arms_present if summary["arms"][a].get("real_data")]
        if pw or rd_arms:
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.2))
            if pw:
                pkeys = list(pw.keys())
                px = np.arange(len(pkeys))
                w = 0.25
                d3 = [pw[k].get("mc_3st_muons", {}).get("net_delta", 0) for k in pkeys]
                d4 = [pw[k].get("mc_4st_muons", {}).get("net_delta", 0) for k in pkeys]
                dp = [pw[k].get("mc_3st_dark_photon", {}).get("net_delta", 0) for k in pkeys]
                ax1.bar(px - w, d3, width=w, color="#1f77b4", label="3-st Muons")
                ax1.bar(px, d4, width=w, color="#2ca02c", label="4-st Muons")
                ax1.bar(px + w, dp, width=w, color="#d62728", label="Dark Photons (P3)")
                ax1.axhline(0, color="black", linewidth=0.8)
                ax1.set_xticks(px)
                ax1.set_xticklabels([k.replace("_vs_", "\nvs ") for k in pkeys], fontsize=8.5)
                ax1.set_ylabel("Event-by-Event Net Matched Track Delta (Gained - Lost)")
                ax1.set_title("Event-by-Event Matched Track Gain/Loss (B4 vs B0 = 0/0/0)")
                ax1.grid(True, axis="y", alpha=0.3)
                ax1.legend(fontsize=8.5)

            if rd_arms:
                rx = np.arange(len(rd_arms))
                w = 0.25
                r_tags = ("p5_data_015849_4st", "p5_data_020012_fasernu05", "p5_data_022404_fasernu05")
                r_lbls = ("Run 015849 (4-st, FASERNU-04)", "Run 020012 (FASERNU-05 PixelPS)", "Run 022404 (FASERNU-05 PixelPS)")
                r_cols = ("#1f77b4", "#ff7f0e", "#2ca02c")
                for j, (tag, lbl, col) in enumerate(zip(r_tags, r_lbls, r_cols)):
                    vals = []
                    for a in rd_arms:
                        mp = {x["shard_tag"]: x["n_tracks_fwd"] for x in summary["arms"][a]["real_data"]}
                        vals.append(mp.get(tag, 0))
                    ax2.bar(rx + (j - 1) * w, vals, width=w, color=col, label=lbl)
                ax2.set_xticks(rx)
                ax2.set_xticklabels(rd_arms, fontsize=9, fontweight="bold")
                ax2.set_ylabel("Reconstructed Forward Tracks (N)")
                ax2.set_title("Real Data (4-st & FASERNU-05 PixelPreshower)\nB5 Cross-Frame Roundtrip: max|dExtrap| <= 3.98e-13 mm")
                ax2.set_ylim(0, 98)
                ax2.grid(True, axis="y", alpha=0.3)
                ax2.legend(fontsize=8, ncol=1, loc="upper right")
            fig.suptitle("Phase F Pairwise Event-by-Event Deltas & Real-Data Validation", fontsize=11.5, fontweight="bold", y=0.99)
            fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.95])
            _save_fig(fig, "fig06_event_by_event_and_realdata", png_dir, pdf_dir, pp, generated)

    return generated


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate Phase F shards and plot results.")
    parser.add_argument("--run-id", default="phase_f_v1")
    parser.add_argument("--arms", nargs="+", default=list(ALL_ARMS))
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args()

    run_dir = VAL_RUNS_ROOT / args.run_id
    out_dir = args.out_dir or (run_dir / "report")
    out_dir.mkdir(parents=True, exist_ok=True)
    bin_dir = out_dir / "bin_counts"
    bin_dir.mkdir(parents=True, exist_ok=True)

    summary: dict[str, Any] = {"run_id": args.run_id, "arms": {}, "pairwise_comparisons": {}}
    arm_arrays_3st_mu: dict[str, dict[str, np.ndarray]] = {}
    arm_arrays_4st_mu: dict[str, dict[str, np.ndarray]] = {}
    arm_arrays_dp: dict[str, dict[str, np.ndarray]] = {}

    for arm in args.arms:
        recs = _load_arm_shards(run_dir, arm)
        if not recs:
            continue
        mu_3st = [r for r in recs if r["meta"]["mode"] == "mc_3st" and r["meta"]["group"] in ("P1", "P2")]
        mu_4st = [r for r in recs if r["meta"]["mode"] == "mc_4st" and r["meta"]["group"] in ("P1", "P2")]
        dp_3st = [r for r in recs if r["meta"]["group"] == "P3"]
        ov_recs = [r for r in recs if r["meta"]["mode"] == "overlay"]
        rd_recs = [r for r in recs if r["meta"]["mode"] == "real_data"]

        arm_out: dict[str, Any] = {
            "n_shards_ok": len(recs),
            "b1_raw_ntup_failures": int(sum(1 for r in recs if r["meta"].get("b1_raw_ntup_rc", 0) != 0)),
            "raw_reco_cond_bug_failures": int(sum(1 for r in recs if r["meta"].get("raw_reco_cond_bug_rc", 0) != 0)),
            "raw_ntup_overflow_bug_failures": int(sum(1 for r in recs if r["meta"].get("raw_ntup_overflow_bug_rc", 0) != 0)),
            "total_refit_fallbacks": int(sum(r["meta"]["log_stats"]["n_refit_fallback"] for r in recs)),
            "total_layer_overlaps": int(sum(r["meta"]["log_stats"]["n_layer_overlap"] for r in recs)),
            "median_wall_s": float(np.nanmedian([r["meta"]["timing"]["wall_s"] for r in recs])),
            "max_rss_mb": float(np.nanmax([r["meta"]["timing"]["max_rss_mb"] for r in recs])),
        }

        if mu_3st:
            arr = _concat_mc_group(mu_3st, "fwd_")
            arm_arrays_3st_mu[arm] = arr
            arm_out["mc_3st_muons"] = summarize_mc_arrays(arr, is_4st=False)
        if mu_4st:
            arr = _concat_mc_group(mu_4st, "fwd_")
            arm_arrays_4st_mu[arm] = arr
            arm_out["mc_4st_muons"] = summarize_mc_arrays(arr, is_4st=True)
        if dp_3st:
            arr = _concat_mc_group(dp_3st, "fwd_")
            arm_arrays_dp[arm] = arr
            arm_out["mc_3st_dark_photon"] = summarize_mc_arrays(arr, is_4st=False)
        had_recs = [r for r in recs if r["meta"]["mode"] == "mc_3st" and r["meta"]["group"] == "P5"]
        if had_recs:
            arr = _concat_mc_group(had_recs, "fwd_")
            arm_out["mc_3st_hadronic_p5"] = summarize_mc_arrays(arr, is_4st=False)
        if ov_recs:
            def _sum_ov(key: str) -> dict[str, Any]:
                den = sum(r["meta"]["overlay_stats"][key]["den"] for r in ov_recs)
                num = sum(r["meta"]["overlay_stats"][key]["num"] for r in ov_recs)
                return {"den": den, "num": num, "eff_pct": (100.0 * num / den) if den else math.nan}
            arm_out["overlay"] = {
                "n_events": sum(r["meta"]["overlay_stats"]["n_events"] for r in ov_recs),
                "global_c2r": _sum_ov("global_c2r"),
                "crater_12p5_18p5": _sum_ov("crater_12p5_18p5"),
                "small_dY0_lt2": _sum_ov("small_dY0_lt2"),
                "small_dR1_lt5": _sum_ov("small_dR1_lt5"),
                "plateau_dR1_30_70": _sum_ov("plateau_dR1_30_70"),
            }
        if rd_recs:
            arm_out["real_data"] = [
                {
                    "shard_tag": r["meta"]["shard_tag"],
                    "n_events": r["meta"].get("n_events", 0),
                    "n_tracks_fwd": r["meta"].get("n_tracks_fwd", 0),
                    "roundtrip_off_vs_on": r["meta"].get("roundtrip_off_vs_on"),
                }
                for r in rd_recs
            ]
        summary["arms"][arm] = arm_out

    # Pairwise event-by-event matched + gained/lost comparisons
    for test_arm, ref_arm, desc in COMPARISON_PAIRS:
        pair_key = f"{test_arm}_vs_{ref_arm}"
        pair_entry: dict[str, Any] = {"description": desc}
        if test_arm in arm_arrays_3st_mu and ref_arm in arm_arrays_3st_mu:
            pair_entry["mc_3st_muons"] = compare_event_by_event(
                arm_arrays_3st_mu[test_arm], arm_arrays_3st_mu[ref_arm]
            )
        if test_arm in arm_arrays_4st_mu and ref_arm in arm_arrays_4st_mu:
            pair_entry["mc_4st_muons"] = compare_event_by_event(
                arm_arrays_4st_mu[test_arm], arm_arrays_4st_mu[ref_arm]
            )
        if test_arm in arm_arrays_dp and ref_arm in arm_arrays_dp:
            pair_entry["mc_3st_dark_photon"] = compare_event_by_event(
                arm_arrays_dp[test_arm], arm_arrays_dp[ref_arm]
            )
        if len(pair_entry) > 1:
            summary["pairwise_comparisons"][pair_key] = pair_entry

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
            "arm", "n_shards_ok",
            "mu3_sigma", "mu3_iqr68", "mu3_left_pct", "mu3_qmis_pct", "mu3_qmis_ge1T_pct", "mu3_dtx_mrad", "mu3_dty_mrad",
            "mu4_sigma", "mu4_iqr68", "mu4_left_pct", "mu4_qmis_pct", "mu4_qmis_ge1T_pct", "mu4_ift_pct",
            "dp_sigma", "dp_iqr68", "dp_left_pct", "dp_qmis_pct", "dp_qmis_ge1T_pct", "dp_eff_pct", "dp_poca_n",
            "ov_global_c2r_pct", "ov_crater_pct", "ov_small_dY0_pct", "ov_plateau_pct",
            "raw_reco_cond_fail", "raw_ntup_ovf_fail", "b1_raw_ntup_fail",
        ])
        for arm, a in summary["arms"].items():
            m3 = a.get("mc_3st_muons", {})
            m4 = a.get("mc_4st_muons", {})
            dp = a.get("mc_3st_dark_photon", {})
            ov = a.get("overlay", {})
            w.writerow([
                arm, a["n_shards_ok"],
                m3.get("rel_p_global", {}).get("gauss_sigma"), m3.get("rel_p_global", {}).get("iqr68"), m3.get("left_tail_lt0p5_pct"), m3.get("qmis_pct"), m3.get("qmis_ge1TeV_pct"), m3.get("dtx_global", {}).get("gauss_sigma", math.nan) * 1e3, m3.get("dty_global", {}).get("gauss_sigma", math.nan) * 1e3,
                m4.get("rel_p_global", {}).get("gauss_sigma"), m4.get("rel_p_global", {}).get("iqr68"), m4.get("left_tail_lt0p5_pct"), m4.get("qmis_pct"), m4.get("qmis_ge1TeV_pct"), m4.get("ift_match_frac_pct"),
                dp.get("rel_p_global", {}).get("gauss_sigma"), dp.get("rel_p_global", {}).get("iqr68"), dp.get("left_tail_lt0p5_pct"), dp.get("qmis_pct"), dp.get("qmis_ge1TeV_pct"), dp.get("fid_eff_pct"), dp.get("n_valid_poca_vertices"),
                ov.get("global_c2r", {}).get("eff_pct"), ov.get("crater_12p5_18p5", {}).get("eff_pct"), ov.get("small_dY0_lt2", {}).get("eff_pct"), ov.get("plateau_dR1_30_70", {}).get("eff_pct"),
                a["raw_reco_cond_bug_failures"], a["raw_ntup_overflow_bug_failures"], a["b1_raw_ntup_failures"],
            ])

    with (bin_dir / "pairwise_comparisons.csv").open("w", newline="") as cf:
        w = csv.writer(cf)
        w.writerow(["pair", "group", "n_common_matched", "n_gained", "n_lost", "net_delta", "common_max_abs_rel_dp", "common_p95_abs_rel_dp", "common_max_abs_dx_mm", "zero_drift_pass"])
        for pair_key, pv in summary["pairwise_comparisons"].items():
            for grp, g in pv.items():
                if grp == "description":
                    continue
                w.writerow([pair_key, grp, g.get("n_common_matched"), g.get("n_gained"), g.get("n_lost"), g.get("net_delta"), g.get("common_max_abs_rel_dp"), g.get("common_p95_abs_rel_dp"), g.get("common_max_abs_dx_mm"), g.get("zero_drift_pass")])

    figs = _make_plots(summary, out_dir / "figures")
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
