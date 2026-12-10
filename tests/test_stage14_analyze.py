#!/usr/bin/env python3
"""Comprehensive unit & end-to-end tests for Stage 14 Module M4 (`analysis/stage14_analyze.py`).

Uses strictly synthetic `compact.root` shards (with jagged `wafer_vol_vec`, embedded CRLB branches,
and `summary.json`) + synthetic MC24 (`100116`/`100117`) JSON shards with `extrapolation_telemetry`,
verifying:
  1. Strict EventKey uniqueness (`(shard_id, entry)` & `(shard_hash, entry)`), duplicate shard_id,
     hash collision, manifest coverage (full vs `--allow-partial`), and jagged `wafer_vol_vec==2`
     `n_ift` extraction.
  2. Exact event-level paired ratios (`rot_over_unrot_4st_kf`, `rot_over_unrot_4st_ckf`,
     `fourst_over_threest_rot_kf`, `bwd_over_fwd_4st_kf`, `merge_over_fwd_4st_kf`) and unpaired
     log-normal CIs (`fourst_over_threest_rot_kf_unpaired`, `fourst_over_threest_unrot_kf`,
     `fourst_over_threest_crlb`).
  3. Exact 4-ST multiplicative waterfall closure (`< 1e-12` across `iqr68`, `core3s`, `rms`)
     at `15`, `60`, and `2000 GeV`.
  4. `--mode canary` end-to-end: `G-B0-3ST` & `G-B0-4ST` PASS, `5 TeV` walltime `> 35 min`
     triggering `recommend_split_high_p=True`, and targeted FAIL cases.
  5. `--mode full` end-to-end: 6-curve hero table across all 14 energies, Before-vs-After deltas,
     3-ST canary parity table, MC24 `100116`/`100117` shard merger + Veto/Trig extrapolation
     telemetry + range-overlap rejection, `bin_counts.json`, and `G-B1-FULL` / `G-B2-MC24`
     PASS + FAIL (including non-vacuous empty-input rejection).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from typing import Any, Mapping, Sequence

import awkward as ak
import numpy as np
import uproot

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage14_analyze import (  # noqa: E402
    CANARY_3ST_ENERGIES_GEV,
    CANARY_4ST_ENERGIES_GEV,
    ENERGIES_14PT_GEV,
    EXTRAPOLATION_STATIONS,
    MC24_DATASETS,
    MC_MODES,
    P_BIN_LABELS,
    _attach_per_track_crlb_if_available,
    _build_crlb_subprocess_env,
    _has_scan_mode_shards,
    _merge_hist_dicts,
    _resolve_s13_sibling_shard_dir,
    analyze_stage14_batch_arms,
    analyze_stage14_paired_ratios,
    build_4st_waterfalls,
    compute_4st_waterfall_decomposition,
    compute_unpaired_ratio_ci,
    evaluate_canary_3st_parity_and_gate,
    evaluate_canary_4st_gate,
    evaluate_g_b1_full_gate,
    evaluate_g_b2_mc24_gate,
    load_stage14_gun_batch,
    main as stage14_main,
    merge_mc24_dataset,
    merge_mc24_stage14_suite,
    verify_stage14_event_keys,
)


# ---------------------------------------------------------------------------
# Synthetic Test Fixture Builders (Zero EOS Data Dependencies)
# ---------------------------------------------------------------------------


def _synthetic_crlb_grid() -> dict[str, Any]:
    """Build a physically realistic synthetic `crlb_grid_stage14.json` across 10..5000 GeV."""
    p_grid = [float(p) for p in ENERGIES_14PT_GEV]

    def _curve_3st(p: float, scale: float) -> float:
        return float(scale * math.hypot(0.0115, 7.2e-5 * p))

    def _curve_4st(p: float, scale: float) -> float:
        # Pb-screened at low p (~0.0115), 3.6x better at multi-TeV (~2.0e-5 * p)
        return float(scale * math.hypot(0.0114, 2.0e-5 * p))

    return {
        "schema_version": 1,
        "p_grid_GeV": p_grid,
        "analytic": {
            "L0_std": [float(math.hypot(0.015, 1.9e-4 * p)) for p in p_grid],
            "L1_4st_pb": [_curve_4st(p, 0.90) for p in p_grid],
            "L1_4st_nopb": [float(math.hypot(0.001, 2.0e-5 * p)) for p in p_grid],
        },
        "3st": {
            "aperture": {
                "L2a_ACTS": [_curve_3st(p, 1.05) for p in p_grid],
                "L2a_G4": [_curve_3st(p, 1.06) for p in p_grid],
                "L2b_global": [_curve_3st(p, 1.02) for p in p_grid],
                "L2b_width": [_curve_3st(p, 1.00) for p in p_grid],
                "L2b_sandwich": [_curve_3st(p, 1.04) for p in p_grid],
            }
        },
        "4st_pb": {
            "aperture": {
                "L2a_ACTS": [_curve_4st(p, 1.05) for p in p_grid],
                "L2a_G4": [_curve_4st(p, 1.06) for p in p_grid],
                "L2b_global": [_curve_4st(p, 1.02) for p in p_grid],
                "L2b_width": [_curve_4st(p, 1.00) for p in p_grid],
                "L2b_sandwich": [_curve_4st(p, 1.04) for p in p_grid],
            }
        },
    }


def _sigma_ref_3st(p_gev: float) -> float:
    return float(1.15 * math.hypot(0.0115, 7.2e-5 * p_gev))


def _sigma_ref_4st(p_gev: float) -> float:
    return float(1.14 * math.hypot(0.0114, 2.0e-5 * p_gev))


def _write_synthetic_gun_shard(
    shard_dir: Path,
    *,
    shard_id: str,
    shard_hash: int,
    scan_mode: str,
    beam_p_gev: float,
    pdg: int,
    n_events: int = 80,
    rng_seed: int = 1001,
    wall_total_s: float = 600.0,
    n_ift_hits_4st: int = 6,
    n_outliers_4st: int = 0,
    rot_scale_4st: float = 1.0,
    unrot_scale_4st: float = 1.35,
    bwd_scale_4st: float = 1.005,
    pull_scale_4st: float = 1.05,
    kappa_scale_4st: float = 1.00,
    rot_eff_4st: float = 0.98,
    rot_fb_count: int = 0,
    unrot_fb_count: int = 0,
    cursor_desyncs: int = 0,
    inject_dup_entry: bool = False,
    three_st_eff: float = 0.97,
    three_st_sigma_scale: float = 1.0,
) -> None:
    """Write a realistic synthetic Stage 14 gun shard (`summary.json` + `compact.root`)."""
    shard_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(rng_seed)
    q_true = 1 if pdg == -13 else -1
    qop_true = float(q_true) / float(beam_p_gev)

    if scan_mode == "3st":
        arm_id_map = {"rot_3st_fwd": 0, "rot_3st_bwd": 1, "unrot_3st_fwd": 4}
        arm_specs = [
            (0, "rot_3st_fwd", 0, 1, _sigma_ref_3st(beam_p_gev) * three_st_sigma_scale * 1.02, three_st_eff, 0, 0),
            (0, "rot_3st_fwd", 1, 1, _sigma_ref_3st(beam_p_gev) * three_st_sigma_scale, three_st_eff, 0, rot_fb_count),
            (0, "rot_3st_fwd", 2, 1, _sigma_ref_3st(beam_p_gev) * three_st_sigma_scale, three_st_eff, 0, 0),
            (1, "rot_3st_bwd", 1, 1, _sigma_ref_3st(beam_p_gev) * three_st_sigma_scale * 1.005, three_st_eff, 0, 0),
            (4, "unrot_3st_fwd", 1, 0, _sigma_ref_3st(beam_p_gev) * 1.45, three_st_eff, 0, unrot_fb_count),
        ]
    else:
        arm_id_map = {
            "rot_4st_fwd": 5,
            "rot_4st_bwd": 6,
            "rot_3st_fwd_paired": 7,
            "unrot_4st_fwd": 8,
        }
        s4 = _sigma_ref_4st(beam_p_gev) * rot_scale_4st
        s3 = _sigma_ref_3st(beam_p_gev)
        arm_specs = [
            (5, "rot_4st_fwd", 0, 1, s4 * 1.03, rot_eff_4st, n_ift_hits_4st, 0),
            (5, "rot_4st_fwd", 1, 1, s4, rot_eff_4st, n_ift_hits_4st, rot_fb_count),
            (5, "rot_4st_fwd", 2, 1, s4 * 1.002, rot_eff_4st, n_ift_hits_4st, 0),
            (6, "rot_4st_bwd", 1, 1, s4 * bwd_scale_4st, rot_eff_4st, n_ift_hits_4st, 0),
            (7, "rot_3st_fwd_paired", 0, 1, s3 * 1.02, 0.97, 0, 0),
            (7, "rot_3st_fwd_paired", 1, 1, s3, 0.97, 0, 0),
            (8, "unrot_4st_fwd", 0, 0, s4 * unrot_scale_4st * 1.02, rot_eff_4st, n_ift_hits_4st, 0),
            (8, "unrot_4st_fwd", 1, 0, s4 * unrot_scale_4st, rot_eff_4st, n_ift_hits_4st, unrot_fb_count),
        ]

    # Shared base standard-normal noise per event so paired ratios have realistic event correlation
    z_event = rng.normal(0.0, 1.0, size=n_events)
    rows_cols: dict[str, list[Any]] = {
        "shard_hash": [],
        "source_entry": [],
        "event_nr": [],
        "scan_mode": [],
        "beam_p_GeV": [],
        "pdg": [],
        "q_true": [],
        "p_truth_GeV": [],
        "qop_truth_GeVinv": [],
        "x0_F_mm": [],
        "y0_F_mm": [],
        "z0_F_mm": [],
        "tx0_F": [],
        "ty0_F": [],
        "s1_x_F_mm": [],
        "s1_y_F_mm": [],
        "s1_z_F_mm": [],
        "n_sihits_primary": [],
        "n_sihits_s1": [],
        "n_sihits_s2": [],
        "n_sihits_s3": [],
        "n_sihits_ift": [],
        "arm_id": [],
        "stage": [],
        "frame_rot": [],
        "has_track": [],
        "refit_ok": [],
        "is_good95": [],
        "n_meas": [],
        "n_outliers": [],
        "n_holes": [],
        "ndf": [],
        "chi2_ndof": [],
        "rmax_hit_mm": [],
        "n_maj_hits": [],
        "purity": [],
        "q_reco": [],
        "qop_fit": [],
        "err_qop_fit": [],
        "res_qop_norm": [],
        "pull_qop_true": [],
        "p_reco_GeV": [],
        "loc0_fit_mm": [],
        "loc1_fit_mm": [],
        "tx_F_fit": [],
        "ty_F_fit": [],
        "ref_z_F_mm": [],
        "n_clus_w1": [],
        "n_clus_w2": [],
        "n_clus_w3p": [],
        "f_2strip": [],
        "crlb_2a_acts_qop": [],
        "crlb_2a_g4_qop": [],
        "crlb_2b_global_qop": [],
        "crlb_2b_width_qop": [],
        "crlb_2b_sandwich_qop": [],
        "crlb_2b_width_g4_qop": [],
        "crlb_2b_sandwich_g4_qop": [],
    }
    wafer_vol_lists: list[list[int]] = []

    crlb_base_4 = math.hypot(0.0114, 2.0e-5 * beam_p_gev) / beam_p_gev
    crlb_base_3 = math.hypot(0.0115, 7.2e-5 * beam_p_gev) / beam_p_gev

    for aid, aname, sid, frot, sig_rel, eff, n_ift_h, fb_cnt in arm_specs:
        is_4 = "4st" in aname
        c_base = crlb_base_4 if is_4 else crlb_base_3
        err_qop_val = c_base * 1.05 * (kappa_scale_4st if is_4 else 1.0)
        # Realistic per-arm independent noise amplitude eps relative to shared event residual z_event
        if aname in ("rot_4st_fwd", "rot_4st_bwd", "rot_3st_fwd", "rot_3st_bwd"):
            eps = 0.015
        elif aname == "rot_3st_fwd_paired":
            eps = 0.06
        else:
            eps = 0.40
        noise = math.sqrt(1.0 - eps**2) * z_event + eps * rng.normal(0.0, 1.0, size=n_events)
        # Scale noise strictly on the selected Good95 prefix so empirical IQR68 == sig_rel exactly
        n_good = int(round(eff * n_events))
        if n_good >= 4:
            sub_n = noise[:n_good]
            q16, q84 = np.quantile(sub_n, [0.15865525393145707, 0.8413447460685429])
            iqr_n = max(0.5 * (q84 - q16), 1e-6)
            noise = (noise - np.median(sub_n)) / iqr_n
        else:
            q16, q84 = np.quantile(noise, [0.15865525393145707, 0.8413447460685429])
            iqr_n = max(0.5 * (q84 - q16), 1e-6)
            noise = (noise - np.median(noise)) / iqr_n

        for i in range(n_events):
            entry_id = 0 if (inject_dup_entry and i == 1 and aid == arm_specs[0][0] and sid == arm_specs[0][2]) else i
            is_g = 1 if i < n_good else 0
            rok = 0 if (i < fb_cnt) else 1
            res_val = float(sig_rel * noise[i])
            dqop = res_val * abs(qop_true)
            qop_f = qop_true + dqop
            q_rec = 1 if qop_f >= 0.0 else -1
            p_rec = abs(1.0 / qop_f) if abs(qop_f) > 1e-9 else beam_p_gev
            err_q = float(abs(sig_rel * abs(qop_true)) / max(pull_scale_4st if is_4 else 1.05, 1e-6))
            # Keep kappa_kf = err_q / crlb_2a_acts_qop == kappa_scale_4st
            c_2a_acts = err_q / max(kappa_scale_4st if is_4 else 1.0, 1e-6)
            c_2bw = abs(qop_true) * (math.hypot(0.0114, 2.0e-5 * beam_p_gev) if is_4 else math.hypot(0.0115, 7.2e-5 * beam_p_gev))
            pull_v = float(dqop / err_q)

            rows_cols["shard_hash"].append(np.uint64(shard_hash))
            rows_cols["source_entry"].append(np.int32(entry_id))
            rows_cols["event_nr"].append(np.int32(entry_id + 1))
            rows_cols["scan_mode"].append(np.int32(3 if scan_mode == "3st" else 4))
            rows_cols["beam_p_GeV"].append(np.float64(beam_p_gev))
            rows_cols["pdg"].append(np.int32(pdg))
            rows_cols["q_true"].append(np.int8(q_true))
            rows_cols["p_truth_GeV"].append(np.float64(beam_p_gev))
            rows_cols["qop_truth_GeVinv"].append(np.float64(qop_true))
            rows_cols["x0_F_mm"].append(np.float64(0.0))
            rows_cols["y0_F_mm"].append(np.float64(0.0))
            rows_cols["z0_F_mm"].append(np.float64(-10.0 if scan_mode == "3st" else -1915.0))
            rows_cols["tx0_F"].append(np.float64(0.0))
            rows_cols["ty0_F"].append(np.float64(0.0))
            rows_cols["s1_x_F_mm"].append(np.float64(10.0))
            rows_cols["s1_y_F_mm"].append(np.float64(10.0))
            rows_cols["s1_z_F_mm"].append(np.float64(10.0))
            rows_cols["n_sihits_primary"].append(np.int32(18 + n_ift_h))
            rows_cols["n_sihits_s1"].append(np.int32(6))
            rows_cols["n_sihits_s2"].append(np.int32(6))
            rows_cols["n_sihits_s3"].append(np.int32(6))
            rows_cols["n_sihits_ift"].append(np.int32(n_ift_h))
            rows_cols["arm_id"].append(np.int16(aid))
            rows_cols["stage"].append(np.int8(sid))
            rows_cols["frame_rot"].append(np.int8(frot))
            rows_cols["has_track"].append(np.int8(is_g))
            rows_cols["refit_ok"].append(np.int8(rok))
            rows_cols["is_good95"].append(np.int8(is_g))
            rows_cols["n_meas"].append(np.int32(18 + n_ift_h))
            rows_cols["n_outliers"].append(np.int32(n_outliers_4st if is_4 else 0))
            rows_cols["n_holes"].append(np.int32(0))
            rows_cols["ndf"].append(np.int32(13 + n_ift_h))
            rows_cols["chi2_ndof"].append(np.float64(1.05))
            rows_cols["rmax_hit_mm"].append(np.float64(65.0))
            rows_cols["n_maj_hits"].append(np.int32(18 + n_ift_h))
            rows_cols["purity"].append(np.float64(1.0 if is_g else 0.0))
            rows_cols["q_reco"].append(np.int8(q_rec))
            rows_cols["qop_fit"].append(np.float64(qop_f))
            rows_cols["err_qop_fit"].append(np.float64(err_q))
            rows_cols["res_qop_norm"].append(np.float64(res_val))
            rows_cols["pull_qop_true"].append(np.float64(pull_v))
            rows_cols["p_reco_GeV"].append(np.float64(p_rec))
            rows_cols["loc0_fit_mm"].append(np.float64(0.0))
            rows_cols["loc1_fit_mm"].append(np.float64(0.0))
            rows_cols["tx_F_fit"].append(np.float64(0.0))
            rows_cols["ty_F_fit"].append(np.float64(0.0))
            rows_cols["ref_z_F_mm"].append(np.float64(-1908.0 if is_4 else 0.0))
            rows_cols["n_clus_w1"].append(np.int32(14))
            rows_cols["n_clus_w2"].append(np.int32(4))
            rows_cols["n_clus_w3p"].append(np.int32(0))
            rows_cols["f_2strip"].append(np.float64(4.0 / 18.0))
            rows_cols["crlb_2a_acts_qop"].append(np.float64(c_2a_acts))
            rows_cols["crlb_2a_g4_qop"].append(np.float64(c_2a_acts * 1.005))
            rows_cols["crlb_2b_global_qop"].append(np.float64(c_2bw * 1.02))
            rows_cols["crlb_2b_width_qop"].append(np.float64(c_2bw))
            rows_cols["crlb_2b_sandwich_qop"].append(np.float64(c_2bw * 1.04))
            rows_cols["crlb_2b_width_g4_qop"].append(np.float64(c_2bw))
            rows_cols["crlb_2b_sandwich_g4_qop"].append(np.float64(c_2bw * 1.04))

            # Build realistic jagged wafer_vol_vec (vol=2 for IFT, vol=25/27/29 for S1/S2/S3)
            wafer_vol_lists.append([2] * n_ift_h + [25] * 6 + [27] * 6 + [29] * 6)

    tree_data: dict[str, Any] = {k: np.asarray(v) for k, v in rows_cols.items()}
    tree_data["wafer_vol_vec"] = ak.Array(wafer_vol_lists)

    with uproot.recreate(shard_dir / "compact.root") as wf:
        wf["tracks_s13"] = tree_data

    summary = {
        "schema_version": 1,
        "status": "ok",
        "shard_id": shard_id,
        "shard_hash": str(shard_hash),
        "scan_mode": scan_mode,
        "scan_mode_int": 3 if scan_mode == "3st" else 4,
        "beam_p_GeV": float(beam_p_gev),
        "pdg": int(pdg),
        "q_true": int(q_true),
        "n_events": int(n_events),
        "arm_id_map": arm_id_map,
        "cursor_integrity": {"total_cursor_desyncs": int(cursor_desyncs)},
        "step_wall_seconds": {
            "sim": int(wall_total_s * 0.4),
            "digi": int(wall_total_s * 0.2),
            "reco_rot": int(wall_total_s * 0.25),
            "reco_unrot": int(wall_total_s * 0.1),
            "reduce": int(wall_total_s * 0.05),
            "total": int(wall_total_s),
        },
        "peak_rss_kb": 1500000,
    }
    (shard_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def _build_synthetic_s13_summary(crlb_grid: Mapping[str, Any]) -> dict[str, Any]:
    """Build a synthetic frozen `stage13_summary.json` matching real Stage 13 schema."""
    rot_3st_by_e: dict[str, Any] = {}
    unrot_3st_by_e: dict[str, Any] = {}
    rot_4st_bef_by_e: dict[str, Any] = {}
    unrot_4st_bef_by_e: dict[str, Any] = {}
    rot_over_unrot_3st: dict[str, Any] = {}

    for p in ENERGIES_14PT_GEV:
        pk = f"{p:.0f}"
        s3 = _sigma_ref_3st(p)
        s3_u = s3 * 1.45
        # Stage 13 4-ST Before had ~2x worse resolution at 1-5 TeV (due to B1 IFT stripping!)
        s4_b = _sigma_ref_4st(p) * (2.05 if p >= 1000.0 else 1.15)
        s4_bu = s4_b * 1.40

        def _mk_rec(sig: float, eff: float, pull_v: float = 1.05, fb: int = 0) -> dict[str, Any]:
            se = sig * 0.02
            return {
                "beam_p_GeV": float(p),
                "n_events_total": 2800,
                "n_selected": int(round(eff * 2800)),
                "n_refit_ok": int(round(eff * 2800)) - fb,
                "n_refit_fallback": fb,
                "efficiency": {"k": int(round(eff * 2800)), "n": 2800, "rate": eff, "ci_lo": eff - 0.005, "ci_hi": min(1.0, eff + 0.005)},
                "charge_misid": {"k": 0, "n": int(round(eff * 2800)), "rate": 0.0, "ci_lo": 0.0, "ci_hi": 0.001},
                "res_qop": {
                    "iqr68_half": {"value": sig, "se": se, "ci_lo": sig - 1.96 * se, "ci_hi": sig + 1.96 * se, "err_lo": 1.96 * se, "err_hi": 1.96 * se},
                    "sigma_core": {"value": sig * 0.98, "se": se, "ci_lo": sig * 0.98 - 1.96 * se, "ci_hi": sig * 0.98 + 1.96 * se, "err_lo": 1.96 * se, "err_hi": 1.96 * se},
                    "rms": {"value": sig * 1.12, "se": se, "ci_lo": sig * 1.12 - 1.96 * se, "ci_hi": sig * 1.12 + 1.96 * se, "err_lo": 1.96 * se, "err_hi": 1.96 * se},
                    "median": {"value": 0.0005, "se": 0.0002, "ci_lo": 0.0001, "ci_hi": 0.0009},
                    "mean_core": {"value": 0.0004, "se": 0.0002, "ci_lo": 0.0, "ci_hi": 0.0008},
                    "mean": 0.0005,
                },
                "res_qop_mup": {"iqr68_half": {"value": sig, "se": se, "ci_lo": sig - 1.96 * se, "ci_hi": sig + 1.96 * se}},
                "res_qop_mum": {"iqr68_half": {"value": sig, "se": se, "ci_lo": sig - 1.96 * se, "ci_hi": sig + 1.96 * se}},
                "pull_qop": {
                    "iqr68_half": {"value": pull_v, "se": 0.015, "ci_lo": pull_v - 0.03, "ci_hi": pull_v + 0.03},
                    "sigma_core": {"value": pull_v, "se": 0.015, "ci_lo": pull_v - 0.03, "ci_hi": pull_v + 0.03},
                    "rms": {"value": pull_v * 1.05, "se": 0.02, "ci_lo": pull_v, "ci_hi": pull_v + 0.1},
                    "median": {"value": 0.0, "se": 0.01, "ci_lo": -0.02, "ci_hi": 0.02},
                },
                "shrinkage": {
                    "one_minus_lambda_core": {"value": 1.0002, "se": 0.001, "ci_lo": 0.998, "ci_hi": 1.002},
                    "one_minus_lambda_median": {"value": 1.0001, "se": 0.001, "ci_lo": 0.998, "ci_hi": 1.002},
                },
                "kappa_kf": {
                    "mean_per_track_ratio": {"value": 0.995, "se": 0.002, "ci_lo": 0.991, "ci_hi": 0.999},
                    "median_per_track_ratio": 0.995,
                    "ratio_of_means": 0.995,
                },
                "eta_crlb": {
                    "crlb_2b_width_g4_qop": {
                        "iqr68_over_median_crlb": {"value": 1.15, "se": 0.02, "ci_lo": 1.11, "ci_hi": 1.19},
                        "core_over_median_crlb": {"value": 1.12, "se": 0.02, "ci_lo": 1.08, "ci_hi": 1.16},
                        "iqr68_over_rms_crlb": {"value": 1.14, "se": 0.02, "ci_lo": 1.10, "ci_hi": 1.18},
                        "rms_over_rms_crlb": {"value": 1.25, "se": 0.03, "ci_lo": 1.19, "ci_hi": 1.31},
                    }
                },
                "z_crlb": {
                    "crlb_2b_width_g4_qop": {
                        "iqr68_half": {"value": 1.15, "se": 0.02, "ci_lo": 1.11, "ci_hi": 1.19},
                        "sigma_core": {"value": 1.12, "se": 0.02, "ci_lo": 1.08, "ci_hi": 1.16},
                        "rms": {"value": 1.25, "se": 0.03, "ci_lo": 1.19, "ci_hi": 1.31},
                    }
                },
            }

        rot_3st_by_e[pk] = _mk_rec(s3, 0.97)
        unrot_3st_by_e[pk] = _mk_rec(s3_u, 0.96)
        if p >= 15.0:
            rot_4st_bef_by_e[pk] = _mk_rec(s4_b, 0.95, pull_v=2.41 if p == 15.0 else 1.20)
            unrot_4st_bef_by_e[pk] = _mk_rec(s4_bu, 0.94, fb=4)
        rot_over_unrot_3st[pk] = {
            "beam_p_GeV": float(p),
            "n_paired": 2400,
            "iqr68_ratio": {"value": s3 / s3_u, "se": 0.015, "ci_lo": s3 / s3_u - 0.03, "ci_hi": s3 / s3_u + 0.03},
            "core_ratio": {"value": s3 / s3_u, "se": 0.015, "ci_lo": s3 / s3_u - 0.03, "ci_hi": s3 / s3_u + 0.03},
            "rms_ratio": {"value": s3 / s3_u, "se": 0.02, "ci_lo": s3 / s3_u - 0.04, "ci_hi": s3 / s3_u + 0.04},
        }

    return {
        "schema_version": 1,
        "coverage": {
            "b1_3st": {"n_shards": 112, "total_events": 39200},
            "b2_4st": {"n_shards": 87, "total_events": 30450},
        },
        "crlb_grid": crlb_grid,
        "prong_b_3st": {
            "rot_3st_fwd__post_refit_ckf1": {"by_energy": rot_3st_by_e},
            "unrot_3st_fwd__post_refit_ckf1": {"by_energy": unrot_3st_by_e},
        },
        "prong_b_4st": {
            "rot_4st_fwd__post_refit_ckf1": {"by_energy": rot_4st_bef_by_e},
            "unrot_4st_fwd__post_refit_ckf1": {"by_energy": unrot_4st_bef_by_e},
        },
        "paired_ratios": {
            "rot_over_unrot_3st_kf": {"present": True, "by_energy": rot_over_unrot_3st},
            "rot_over_unrot_3st_ckf": {"present": True, "by_energy": rot_over_unrot_3st},
        },
    }


def _make_hist_gauss(sigma: float, n: int = 2000, xmin: float = -1.5, xmax: float = 1.5, nbins: int = 120, seed: int = 7) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    vals = rng.normal(0.0, sigma, size=n)
    edges = np.linspace(xmin, xmax, nbins + 1)
    cnt, _ = np.histogram(vals, bins=edges)
    uf = int(np.sum(vals < xmin))
    of = int(np.sum(vals >= xmax))
    return {
        "xmin": xmin,
        "xmax": xmax,
        "nbins": nbins,
        "raw_entries": n,
        "finite_entries": n,
        "underflow": uf,
        "overflow": of,
        "invalid": 0,
        "counts": cnt.astype(int).tolist(),
        "sumw": cnt.astype(float).tolist(),
        "sumw2": cnt.astype(float).tolist(),
    }


def _write_synthetic_mc24_shard(
    shard_dir: Path,
    *,
    dataset_id: str,
    file_id: str,
    skip_events: int,
    nevents: int,
    eff_4st_fwd: float = 0.81,
    fake_4st_fwd: float = 0.115,
    eff_4st_merge: float = 0.895,
    iqr_hi_p: float = 0.045,
    extrap_rates: Mapping[str, float] | None = None,
) -> None:
    """Write a complete synthetic MC24 shard compatible with `merge_arm_shards` and `merge_mc24_dataset`."""
    shard_dir.mkdir(parents=True, exist_ok=True)
    er = dict(extrap_rates or {"VetoNu": 0.99, "VetoStation1": 0.985, "VetoStation2": 0.982, "Trig": 0.978})

    summary = {
        "status": "ok",
        "dataset_id": dataset_id,
        "file_id": file_id,
        "skip_events": int(skip_events),
        "nevents": int(nevents),
        "default_flags": {"GeometryRotation": True, "UseFixed4StMaterialMap": True},
    }
    (shard_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    n_fid = int(round(0.60 * nevents))
    for mode in MC_MODES:
        eff = eff_4st_fwd if mode == "4station_ift_forward" else 0.86
        fake = fake_4st_fwd if mode == "4station_ift_forward" else 0.05
        n_reco = int(round(eff * n_fid))
        n_fake = int(round((fake / max(1.0 - fake, 1e-6)) * n_reco))
        n_g95 = n_reco + n_fake
        metrics = {
            "schema_version": 1,
            "status": "ok",
            "mode": mode,
            "is_data": False,
            "arm_id": mode,
            "ref_arm_id": "",
            "geometry_rotation": True,
            "event_key_spec": {
                "dataset_id": dataset_id,
                "canonical_file_id": file_id,
                "skip_events": int(skip_events),
                "n_events": int(nevents),
                "entry_start": int(skip_events),
                "entry_end_exclusive": int(skip_events + nevents),
                "shard_fingerprint_hash": str(abs(hash((dataset_id, file_id, skip_events, mode)))),
            },
            "effective_config_json": {"calypso_git_sha": "17d5d485789c67ff384141cfd1882231fce3e28f+stage14_4st_fix"},
            "matching_policy": "majority_hit",
            "counts": {
                "n_events": int(nevents),
                "n_length_mismatch_events": 0,
                "n_duplicate_event_nr": 0,
                "n_fid_total": n_fid,
                "n_fid_reco": n_reco,
                "n_fid_reco_p05": n_reco,
                "n_fid_reco_p09": n_reco,
                "n_tracks_all": n_g95 + 20,
                "n_tracks_refit_failed": 0,
                "n_tracks_invalid_qop": 0,
                "n_tracks_good95": n_g95,
                "n_tracks_good95_primary": n_reco,
                "n_tracks_good95_duplicate": 0,
                "n_tracks_good95_fake": n_fake,
                "n_half_tail": 2,
                "n_tail_08": 10,
                "charge_denom": n_reco,
                "charge_misid": 0,
                "charge_pos_denom": n_reco if dataset_id == "100116" else 0,
                "charge_pos_misid": 0,
                "charge_neg_denom": n_reco if dataset_id == "100117" else 0,
                "charge_neg_misid": 0,
                "n_events_fid2": 0,
                "n_events_good2": 0,
                "n_events_c2r_os": 0,
                "n_events_fid2_good2": 0,
                "n_events_fid2_c2r_os": 0,
                "n_events_fid2_both_matched": 0,
            },
            "distributions": {},
            "p_bins": [
                {
                    "label": lbl,
                    "p_low": 0,
                    "p_high": 1000,
                    "n_fid_total": max(1, n_fid // 5),
                    "n_fid_reco": max(1, n_reco // 5),
                    "n_matched": max(1, n_reco // 5),
                    "n_half_tail": 0,
                    "charge_denom": max(1, n_reco // 5),
                    "charge_misid": 0,
                }
                for lbl in P_BIN_LABELS
            ],
            "histograms": {
                "p_ratio": _make_hist_gauss(0.05, n=max(n_reco, 10), xmin=0.0, xmax=2.0, nbins=80, seed=11),
                "chi2_ndof": _make_hist_gauss(0.3, n=max(n_reco, 10), xmin=0.0, xmax=10.0, nbins=50, seed=12),
                "pull_qop": _make_hist_gauss(1.05, n=max(n_reco, 10), xmin=-6.0, xmax=6.0, nbins=60, seed=13),
                "tan_theta_y_phys": _make_hist_gauss(0.002, n=max(n_reco, 10), xmin=-0.05, xmax=0.05, nbins=50, seed=14),
                "legacy_angle": _make_hist_gauss(0.002, n=max(n_reco, 10), xmin=-0.05, xmax=0.05, nbins=50, seed=15),
            },
            "states_9layer": {},
            "seed_metrics": {},
            "paired": {},
        }
        (shard_dir / f"{mode}_metrics.json").write_text(json.dumps(metrics) + "\n", encoding="utf-8")

    # mc_extra_and_phys.json
    summary_extra: dict[str, Any] = {}
    for mode in MC_MODES:
        by_p = {}
        for idx, lbl in enumerate(P_BIN_LABELS):
            sig = iqr_hi_p if lbl in ("100-300", ">300") else 0.025
            by_p[lbl] = {"hist": _make_hist_gauss(sig, n=500, seed=100 + idx)}
        summary_extra[mode] = {
            "n_events": int(nevents),
            "n_fid_total": n_fid,
            "n_primary": int(round(eff_4st_fwd * n_fid)),
            "n_half_tail": 2,
            "charge_matrix": {
                "true_pos_total": n_fid if dataset_id == "100116" else 0,
                "true_pos_reco_pos": int(round(eff_4st_fwd * n_fid)) if dataset_id == "100116" else 0,
                "true_pos_reco_neg": 0,
                "true_neg_total": n_fid if dataset_id == "100117" else 0,
                "true_neg_reco_pos": 0,
                "true_neg_reco_neg": int(round(eff_4st_fwd * n_fid)) if dataset_id == "100117" else 0,
            },
            "hist_qop_res": _make_hist_gauss(0.032, n=1000, seed=55),
            "hist_p_ratio": _make_hist_gauss(0.05, n=1000, xmin=0.0, xmax=2.0, nbins=80, seed=56),
            "qop_res_by_p": by_p,
        }

    phys_modes: dict[str, Any] = {}
    for pk in ("3station_merge", "4station_ift_merge"):
        n_tracks = int(round(0.95 * nevents))
        n_g95_t = int(round(0.88 * nevents))
        extrap_block = {}
        for st_name in EXTRAPOLATION_STATIONS:
            r = float(er[st_name]) if pk == "4station_ift_merge" else 0.995
            nv = int(round(r * n_tracks))
            ngv = int(round(r * n_g95_t))
            extrap_block[st_name] = {
                "branches_present": True,
                "n_tracks": n_tracks,
                "n_valid": nv,
                "valid_fraction": nv / max(n_tracks, 1),
                "n_good95": n_g95_t,
                "n_good95_valid": ngv,
                "good95_valid_fraction": ngv / max(n_g95_t, 1),
            }
        mm_reco = int(round((eff_4st_merge if pk == "4station_ift_merge" else 0.93) * n_fid))
        phys_modes[pk] = {
            "n_events": int(nevents),
            "total_long_tracks": n_tracks,
            "events_ge1_track": n_tracks,
            "events_ge2_tracks": 2,
            "n_good95_tracks": n_g95_t,
            "events_good95_ge1": n_g95_t,
            "events_good95_ge2": 1,
            "muon_merge_truth": {
                "n_fid_events": n_fid,
                "n_reco": mm_reco,
                "n_correct_q": mm_reco,
                "n_wrong_q": 0,
                "n_half_tail": 1,
                "hist_qop_res": _make_hist_gauss(0.030, n=1000, seed=77),
                "qop_res_by_p": {
                    lbl: {"hist": _make_hist_gauss(iqr_hi_p if lbl in ("100-300", ">300") else 0.024, n=400, seed=80 + idx)}
                    for idx, lbl in enumerate(P_BIN_LABELS)
                },
            },
            "extrapolation_telemetry": extrap_block,
        }

    (shard_dir / "mc_extra_and_phys.json").write_text(
        json.dumps({"summary_extra": summary_extra, "phys_modes": phys_modes}) + "\n",
        encoding="utf-8",
    )


def _build_synthetic_s12_summary() -> dict[str, Any]:
    """Synthetic frozen Stage 12 `validation_summary.json` matching `17d5d485` benchmarks."""
    mc_out: dict[str, Any] = {}
    for dsid, eff_f, fake_f, eff_m in (
        ("100116", 0.7742, 0.1526, 0.8708),
        ("100117", 0.7764, 0.1450, 0.8720),
    ):
        mc_out[dsid] = {
            "dataset_id": dsid,
            "modes": {
                mode: {
                    "rates": {
                        "single_track_eff": {"rate": eff_f if mode == "4station_ift_forward" else 0.85},
                        "fake_rate": {"rate": fake_f if mode == "4station_ift_forward" else 0.05},
                        "charge_misid": {"rate": 0.0004},
                    }
                }
                for mode in MC_MODES
            },
            "extra": {
                mode: {
                    "qop_res_iqr68": 0.045,
                    "qop_res_by_p": {
                        lbl: {"iqr68": 0.085 if lbl in ("100-300", ">300") else 0.026}
                        for lbl in P_BIN_LABELS
                    },
                }
                for mode in MC_MODES
            },
            "phys": {
                "3station_merge": {
                    "muon_merge_truth": {
                        "eff": {"rate": 0.925},
                        "qop_res_iqr68": 0.032,
                        "qop_res_by_p": {lbl: {"iqr68": 0.05} for lbl in P_BIN_LABELS},
                    }
                },
                "4station_ift_merge": {
                    "muon_merge_truth": {
                        "eff": {"rate": eff_m},
                        "qop_res_iqr68": 0.042,
                        "qop_res_by_p": {
                            lbl: {"iqr68": 0.080 if lbl in ("100-300", ">300") else 0.025}
                            for lbl in P_BIN_LABELS
                        },
                    }
                },
            },
        }
    return {"schema_version": 1, "mc": mc_out}


# ---------------------------------------------------------------------------
# Unit & Integration Tests
# ---------------------------------------------------------------------------


class TestStage14EventKeyAndShardLoading(unittest.TestCase):
    """Test EventKey uniqueness, jagged `wafer_vol_vec` `n_ift` extraction, and manifest coverage."""

    def test_duplicate_event_key_and_hash_collision_rejected(self) -> None:
        # 1. Duplicate (shard_idx, entry, arm, stage)
        with self.assertRaises(ValueError):
            verify_stage14_event_keys(
                np.array([0, 0], dtype=np.int32),
                np.array([101, 101], dtype=np.uint64),
                np.array([5, 5], dtype=np.int32),
                np.array([5, 5], dtype=np.int16),
                np.array([1, 1], dtype=np.int8),
                shard_id_by_index=["sh0"],
            )

        # 2. Hash collision across two distinct shard_ids with same entry
        with self.assertRaises(ValueError):
            verify_stage14_event_keys(
                np.array([0, 1], dtype=np.int32),
                np.array([999, 999], dtype=np.uint64),
                np.array([7, 7], dtype=np.int32),
                np.array([5, 5], dtype=np.int16),
                np.array([1, 1], dtype=np.int8),
                shard_id_by_index=["sh0", "sh1"],
            )

        # 3. Duplicate row inside synthetic compact.root raises ValueError on load
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_synthetic_gun_shard(
                root / "sh_dup",
                shard_id="sh_dup",
                shard_hash=12345,
                scan_mode="4st",
                beam_p_gev=100.0,
                pdg=-13,
                n_events=20,
                inject_dup_entry=True,
            )
            with self.assertRaises(ValueError):
                load_stage14_gun_batch(root, "dup_test", workers=1)

    def test_duplicate_shard_id_and_manifest_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_synthetic_gun_shard(
                root / "sh_a", shard_id="same_id", shard_hash=111, scan_mode="4st", beam_p_gev=100.0, pdg=-13, n_events=20
            )
            _write_synthetic_gun_shard(
                root / "sh_b", shard_id="same_id", shard_hash=222, scan_mode="4st", beam_p_gev=100.0, pdg=13, n_events=20
            )
            with self.assertRaises(ValueError):
                load_stage14_gun_batch(root, "dup_sid", workers=1)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _write_synthetic_gun_shard(
                root / "s14_4st_p0100_mup_s00",
                shard_id="s14_4st_p0100_mup_s00",
                shard_hash=333,
                scan_mode="4st",
                beam_p_gev=100.0,
                pdg=-13,
                n_events=30,
                n_ift_hits_4st=6,
            )
            manifest = root / "tasks.json"
            manifest.write_text(
                json.dumps(
                    [
                        {"shard_id": "s14_4st_p0100_mup_s00", "scan_mode": "4st", "n_events": 30},
                        {"shard_id": "s14_4st_p0100_mum_s00", "scan_mode": "4st", "n_events": 30},
                    ]
                ),
                encoding="utf-8",
            )
            # Missing shard MUST fail when allow_partial=False
            with self.assertRaises(RuntimeError):
                load_stage14_gun_batch(root, "cov_test", manifest_path=manifest, workers=1, allow_partial=False)

            # Succeeds when allow_partial=True and extracts exact n_ift==6 from jagged wafer_vol_vec
            batch = load_stage14_gun_batch(root, "cov_test", manifest_path=manifest, workers=1, allow_partial=True)
            self.assertTrue(batch["has_n_ift"])
            self.assertEqual(batch["missing_shards"], ["s14_4st_p0100_mum_s00"])
            m_rot4 = (batch["tracks"]["arm_id"] == 5) & (batch["tracks"]["stage"] == 1)
            self.assertTrue(np.all(batch["tracks"]["n_ift"][m_rot4] == 6))
            m_3pair = (batch["tracks"]["arm_id"] == 7) & (batch["tracks"]["stage"] == 1)
            self.assertTrue(np.all(batch["tracks"]["n_ift"][m_3pair] == 0))


class TestStage14RatiosAndWaterfall(unittest.TestCase):
    """Test paired & unpaired ratios (including Gap A6 `rot_over_unrot_4st_ckf`) and 4-ST waterfall."""

    def test_paired_and_unpaired_ratios_accuracy(self) -> None:
        crlb_grid = _synthetic_crlb_grid()
        s13 = _build_synthetic_s13_summary(crlb_grid)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for idx, (pdg, tag) in enumerate(((-13, "mup"), (13, "mum"))):
                _write_synthetic_gun_shard(
                    root / f"sh_1000_{tag}",
                    shard_id=f"sh_1000_{tag}",
                    shard_hash=5000 + idx,
                    scan_mode="4st",
                    beam_p_gev=1000.0,
                    pdg=pdg,
                    n_events=120,
                    rng_seed=700 + idx,
                    rot_scale_4st=1.0,
                    unrot_scale_4st=1.50,
                    bwd_scale_4st=1.01,
                )
            batch = load_stage14_gun_batch(root, "ratio_test", workers=1, read_hits=False)
            arms, _ = analyze_stage14_batch_arms(batch, crlb_grid=crlb_grid, n_boot=300, seed=1401, workers=1)
            paired = analyze_stage14_paired_ratios(
                batch, s13_summary=s13, s14_4st_arms=arms, crlb_grid=crlb_grid, n_boot=300, seed=1402, workers=1
            )

            # Check ALL required ratio keys exist
            for key in (
                "rot_over_unrot_3st_kf",
                "rot_over_unrot_4st_kf",
                "rot_over_unrot_4st_ckf",
                "fourst_over_threest_rot_kf",
                "fourst_over_threest_rot_kf_paired",
                "fourst_over_threest_rot_kf_unpaired",
                "fourst_over_threest_unrot_kf",
                "fourst_over_threest_crlb",
                "bwd_over_fwd_4st_kf",
                "merge_over_fwd_4st_kf",
            ):
                self.assertIn(key, paired)
                self.assertTrue(paired[key]["present"], f"Expected present=True for {key}")

            # Verify numerical values at 1000 GeV
            r_kf = paired["rot_over_unrot_4st_kf"]["by_energy"]["1000"]["iqr68_ratio"]["value"]
            r_ckf = paired["rot_over_unrot_4st_ckf"]["by_energy"]["1000"]["iqr68_ratio"]["value"]
            r_bf = paired["bwd_over_fwd_4st_kf"]["by_energy"]["1000"]["iqr68_ratio"]["value"]
            r_43_p = paired["fourst_over_threest_rot_kf_paired"]["by_energy"]["1000"]["iqr68_ratio"]["value"]
            r_43_u = paired["fourst_over_threest_rot_kf_unpaired"]["by_energy"]["1000"]["iqr68_ratio"]["value"]
            r_43_c = paired["fourst_over_threest_crlb"]["by_energy"]["1000"]["L2b_width"]

            self.assertAlmostEqual(r_kf, 1.0 / 1.50, delta=0.05)
            self.assertAlmostEqual(r_ckf, 1.03 / (1.50 * 1.02), delta=0.05)
            self.assertAlmostEqual(r_bf, 1.01, delta=0.03)
            self.assertLess(r_43_p, 0.35)
            self.assertAlmostEqual(r_43_p, r_43_u, delta=0.04)
            self.assertLess(r_43_c, 0.35)

        # Direct test of unpaired log-normal CI
        ci = compute_unpaired_ratio_ci({"value": 0.20, "se": 0.01}, {"value": 0.50, "se": 0.02})
        self.assertAlmostEqual(ci["value"], 0.40, places=9)
        self.assertLess(ci["ci_lo"], 0.40)
        self.assertGreater(ci["ci_hi"], 0.40)

    def test_4st_waterfall_exact_closure_all_3_regimes(self) -> None:
        wf = compute_4st_waterfall_decomposition(
            p_gev=2000.0,
            regime_label="Meas 2 TeV",
            sigma_l0_4st=0.088,
            sigma_l1_4st_pb=0.065,
            sigma_l2a_g4=0.066,
            sigma_l2a_acts=0.0655,
            sigma_l2b_width=0.055,
            sigma_l2b_sandwich=0.057,
            sigma_emp_iqr68=0.062,
            sigma_emp_core=0.061,
            sigma_emp_rms=0.070,
        )
        self.assertEqual(len(wf["anchors"]), 6)
        self.assertEqual(len(wf["steps"]), 5)
        for est in ("iqr68_half", "sigma_core", "rms"):
            self.assertLess(wf["estimators_final"][est]["closure_abs_diff"], 1e-12)


class TestStage14CanaryModeAndGates(unittest.TestCase):
    """End-to-end tests for `--mode canary` (`G-B0-3ST`, `G-B0-4ST`, walltime, pass & fail)."""

    def _populate_canary_dir(
        self,
        canary_dir: Path,
        *,
        wall_5tev_s: float = 1200.0,
        n_ift_4st: int = 6,
        n_out_15: int = 0,
        unrot_scale_4st: float = 1.40,
        bwd_scale_4st: float = 1.008,
        pull_scale_15: float = 1.08,
        three_st_eff: float = 0.97,
        three_st_sigma_scale: float = 1.0,
        rot_fb_3st: int = 0,
    ) -> None:
        # 4 x 3st canary shards
        for idx, p in enumerate(CANARY_3ST_ENERGIES_GEV):
            pdg, tag = (-13, "mup") if idx % 2 == 0 else (13, "mum")
            sid = f"s14_canary_3st_p{int(p):04d}_{tag}"
            _write_synthetic_gun_shard(
                canary_dir / sid,
                shard_id=sid,
                shard_hash=14000 + idx,
                scan_mode="3st",
                beam_p_gev=p,
                pdg=pdg,
                n_events=100,
                rng_seed=14100 + idx,
                wall_total_s=400.0,
                three_st_eff=three_st_eff,
                three_st_sigma_scale=three_st_sigma_scale,
                rot_fb_count=rot_fb_3st if idx == 0 else 0,
            )
        # 6 x 4st canary shards
        for idx, p in enumerate(CANARY_4ST_ENERGIES_GEV):
            pdg, tag = (-13, "mup") if idx % 2 == 0 else (13, "mum")
            sid = f"s14_canary_4st_p{int(p):04d}_{tag}"
            _write_synthetic_gun_shard(
                canary_dir / sid,
                shard_id=sid,
                shard_hash=14100 + idx,
                scan_mode="4st",
                beam_p_gev=p,
                pdg=pdg,
                n_events=100,
                rng_seed=14200 + idx,
                wall_total_s=wall_5tev_s if math.isclose(p, 5000.0) else 500.0,
                n_ift_hits_4st=n_ift_4st,
                n_outliers_4st=n_out_15 if math.isclose(p, 15.0) else 0,
                unrot_scale_4st=unrot_scale_4st,
                bwd_scale_4st=bwd_scale_4st,
                pull_scale_4st=pull_scale_15 if math.isclose(p, 15.0) else 1.05,
            )

    def test_canary_pass_and_walltime_recommendation(self) -> None:
        crlb_grid = _synthetic_crlb_grid()
        s13 = _build_synthetic_s13_summary(crlb_grid)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cdir = root / "canary" / "shards"
            out_dir = root / "canary_out"
            s13_path = root / "stage13_summary.json"
            crlb_path = root / "crlb_grid_stage14.json"
            s13_path.write_text(json.dumps(s13), encoding="utf-8")
            crlb_path.write_text(json.dumps(crlb_grid), encoding="utf-8")

            # Case 1: Clean PASS with 5 TeV walltime = 20 min (< 35 min)
            self._populate_canary_dir(cdir, wall_5tev_s=1200.0)
            rc = stage14_main(
                [
                    "--mode", "canary",
                    "--canary-dir", str(cdir),
                    "--stage13-summary", str(s13_path),
                    "--crlb-grid-json", str(crlb_path),
                    "--output-dir", str(out_dir),
                    "--n-boot", "200",
                    "--workers", "2",
                    "--fail-on-gate",
                ]
            )
            self.assertEqual(rc, 0)
            rep = json.loads((out_dir / "canary_gate_report.json").read_text(encoding="utf-8"))
            self.assertTrue(rep["gates"]["G-B0-3ST"]["passed"], rep["gates"]["G-B0-3ST"])
            self.assertTrue(rep["gates"]["G-B0-4ST"]["passed"], rep["gates"]["G-B0-4ST"])
            self.assertTrue(rep["gates"]["G-B0-4ST"]["walltime_5tev_lt_35min"])
            self.assertFalse(rep["gates"]["recommend_split_high_p"])
            self.assertEqual(rep["gates"]["next_action"], "proceed_scan4st_124_shards")

            # Case 2: 5 TeV walltime = 42 min (> 35 min) -> recommends --split-high-p!
            cdir_slow = root / "canary_slow" / "shards"
            out_slow = root / "canary_slow_out"
            self._populate_canary_dir(cdir_slow, wall_5tev_s=2520.0)
            rc2 = stage14_main(
                [
                    "--mode", "canary",
                    "--canary-dir", str(cdir_slow),
                    "--stage13-summary", str(s13_path),
                    "--crlb-grid-json", str(crlb_path),
                    "--output-dir", str(out_slow),
                    "--n-boot", "200",
                    "--workers", "2",
                ]
            )
            self.assertEqual(rc2, 0)
            rep2 = json.loads((out_slow / "canary_gate_report.json").read_text(encoding="utf-8"))
            self.assertTrue(rep2["gates"]["G-B0-4ST"]["physics_passed"])
            self.assertFalse(rep2["gates"]["G-B0-4ST"]["walltime_5tev_lt_35min"])
            self.assertTrue(rep2["gates"]["recommend_split_high_p"])
            self.assertEqual(rep2["gates"]["next_action"], "proceed_scan4st_with_split_high_p_140_shards")

    def test_canary_gate_failures_detected(self) -> None:
        crlb_grid = _synthetic_crlb_grid()
        s13 = _build_synthetic_s13_summary(crlb_grid)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s13_path = root / "stage13_summary.json"
            crlb_path = root / "crlb_grid_stage14.json"
            s13_path.write_text(json.dumps(s13), encoding="utf-8")
            crlb_path.write_text(json.dumps(crlb_grid), encoding="utf-8")

            # Fail 4ST gate: stripped IFT (n_ift=0), unrot beats rot (0.90), 15 GeV outliers=2, bwd/fwd=1.08
            # Fail 3ST gate: eff drop 3 pp, refit fallback=1
            cdir = root / "canary_fail" / "shards"
            out_dir = root / "canary_fail_out"
            self._populate_canary_dir(
                cdir,
                n_ift_4st=0,
                n_out_15=2,
                unrot_scale_4st=0.90,
                bwd_scale_4st=1.08,
                pull_scale_15=1.60,
                three_st_eff=0.94,
                rot_fb_3st=1,
            )
            rc = stage14_main(
                [
                    "--mode", "canary",
                    "--canary-dir", str(cdir),
                    "--stage13-summary", str(s13_path),
                    "--crlb-grid-json", str(crlb_path),
                    "--output-dir", str(out_dir),
                    "--n-boot", "200",
                    "--workers", "2",
                    "--fail-on-gate",
                ]
            )
            self.assertEqual(rc, 1)
            rep = json.loads((out_dir / "canary_gate_report.json").read_text(encoding="utf-8"))
            g3 = rep["gates"]["G-B0-3ST"]
            g4 = rep["gates"]["G-B0-4ST"]
            self.assertFalse(g3["passed"])
            self.assertFalse(g3["checks"]["zero_refit_fallbacks"])
            self.assertFalse(g3["checks"]["abs_delta_eff_lt_0p5_pp"])
            self.assertFalse(g4["passed"])
            self.assertFalse(g4["checks"]["n_ift_gt_5p4_all_points"])
            self.assertFalse(g4["checks"]["rot_beats_unrot_all_points"])
            self.assertFalse(g4["checks"]["p15_n_outliers_lt_0p20"])
            self.assertFalse(g4["checks"]["p15_pull_in_0p95_1p35"])
            self.assertFalse(g4["checks"]["p1000_bwd_over_fwd_within_4pct"])
            self.assertEqual(g4["next_action"], "HARD_STOP_diagnose_before_B1")
            # P2: When BOTH G-B0-3ST and G-B0-4ST fail, combined next_action MUST prioritize HARD_STOP!
            self.assertEqual(rep["gates"]["next_action"], "HARD_STOP_diagnose_before_B1")
            # P1 #4: Canary parity table uses per-track CRLB (apples-to-apples kappa_KF)
            p10 = rep["canary_3st_vs_s13_b1_parity"]["by_energy"]["10"]
            self.assertEqual(p10["s14_canary"]["kappa_KF"]["source"], "per_track:crlb_2a_acts_qop")


class TestStage14FullModeAndMC24(unittest.TestCase):
    """End-to-end `--mode full` + MC24 merger + Veto/Trig telemetry + `G-B1-FULL` / `G-B2-MC24`."""

    def test_mc24_overlap_rejected_and_extrapolation_aggregated(self) -> None:
        s12 = _build_synthetic_s12_summary()
        with tempfile.TemporaryDirectory() as td:
            mc_root = Path(td)
            # Overlap test: [0, 500) and [400, 900) MUST raise ValueError
            _write_synthetic_mc24_shard(
                mc_root / "mc" / "100116" / "f00_c00",
                dataset_id="100116", file_id="100116_f00", skip_events=0, nevents=500,
            )
            _write_synthetic_mc24_shard(
                mc_root / "mc" / "100116" / "f00_c01",
                dataset_id="100116", file_id="100116_f00", skip_events=400, nevents=500,
            )
            with self.assertRaises(ValueError):
                merge_mc24_dataset(mc_root, "100116", expected_events=1000)

        # Clean 2-shard per dataset aggregation + exact Veto/Trig Wilson rates + G-B2-MC24 PASS & FAIL
        with tempfile.TemporaryDirectory() as td:
            mc_root = Path(td)
            for dsid in MC24_DATASETS:
                for c in range(2):
                    _write_synthetic_mc24_shard(
                        mc_root / "mc" / dsid / f"{dsid}_f00_c0{c}",
                        dataset_id=dsid,
                        file_id=f"{dsid}_f00",
                        skip_events=c * 500,
                        nevents=500,
                        eff_4st_fwd=0.815,
                        fake_4st_fwd=0.110,
                        eff_4st_merge=0.900,
                        iqr_hi_p=0.045,
                        extrap_rates={"VetoNu": 0.990, "VetoStation1": 0.985, "VetoStation2": 0.980, "Trig": 0.975},
                    )
            suite = merge_mc24_stage14_suite(
                mc_root, stage12_summary=s12, expected_events_per_ds=1000, n_boot=100
            )
            self.assertEqual(suite["total_shards"], 4)
            self.assertEqual(suite["total_events"], 2000)
            for st in EXTRAPOLATION_STATIONS:
                rate = suite["combined_4st_merge_extrapolation"][st]["valid_rate"]["rate"]
                self.assertGreater(rate, 0.97)
            gate_pass = evaluate_g_b2_mc24_gate(suite, expected_shards_total=4)
            self.assertTrue(gate_pass["passed"], gate_pass)

            # Fail case: VetoStation1 drops to 0.40 (broken extrapolation!)
            mc_bad = Path(td) / "bad"
            for dsid in MC24_DATASETS:
                _write_synthetic_mc24_shard(
                    mc_bad / "mc" / dsid / f"{dsid}_f00_c00",
                    dataset_id=dsid,
                    file_id=f"{dsid}_f00",
                    skip_events=0,
                    nevents=1000,
                    eff_4st_fwd=0.815,
                    fake_4st_fwd=0.140,  # fails <= 13% and >= 2pp drop
                    eff_4st_merge=0.900,
                    iqr_hi_p=0.045,
                    extrap_rates={"VetoNu": 0.99, "VetoStation1": 0.40, "VetoStation2": 0.98, "Trig": 0.98},
                )
            suite_bad = merge_mc24_stage14_suite(
                mc_bad, stage12_summary=s12, expected_events_per_ds=1000, n_boot=50
            )
            gate_fail = evaluate_g_b2_mc24_gate(suite_bad, expected_shards_total=2)
            self.assertFalse(gate_fail["passed"])
            self.assertFalse(gate_fail["checks"]["fake_rate_le_13p0_pct"])
            self.assertFalse(gate_fail["checks"]["veto1_veto2_trig_extrap_gt_95pct"])

            # Non-vacuous empty MC24 gate must FAIL
            self.assertFalse(evaluate_g_b2_mc24_gate({"present": False})["passed"])

    def test_full_mode_14pt_end_to_end_and_gate_pass_fail(self) -> None:
        crlb_grid = _synthetic_crlb_grid()
        s13 = _build_synthetic_s13_summary(crlb_grid)
        s12 = _build_synthetic_s12_summary()

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b1_dir = root / "shards" / "scan4st"
            mc_dir = root / "mc24_val" / "shards"
            out_dir = root / "analysis"
            s13_path = root / "stage13_summary.json"
            s12_path = root / "stage12_summary.json"
            crlb_path = root / "crlb_grid_stage14.json"
            s13_path.write_text(json.dumps(s13), encoding="utf-8")
            s12_path.write_text(json.dumps(s12), encoding="utf-8")
            crlb_path.write_text(json.dumps(crlb_grid), encoding="utf-8")

            # Generate 28 shards (14 energies x mu+/mu-) for S14-B1
            sh_idx = 0
            for p in ENERGIES_14PT_GEV:
                for pdg, tag in ((-13, "mup"), (13, "mum")):
                    sid = f"s14_4st_p{int(p):04d}_{tag}_s00"
                    _write_synthetic_gun_shard(
                        b1_dir / sid,
                        shard_id=sid,
                        shard_hash=20000 + sh_idx,
                        scan_mode="4st",
                        beam_p_gev=p,
                        pdg=pdg,
                        n_events=80,
                        rng_seed=21000 + sh_idx,
                        n_ift_hits_4st=6,
                        n_outliers_4st=0,
                        rot_scale_4st=1.0,
                        unrot_scale_4st=1.35,
                        bwd_scale_4st=1.005,
                        pull_scale_4st=1.06,
                        kappa_scale_4st=1.00,
                        rot_fb_count=0,
                        unrot_fb_count=1 if sh_idx < 2 else 0,  # total unrot FB = 2 <= 5
                    )
                    sh_idx += 1

            # Generate 4 MC24 shards (2 per dataset)
            for dsid in MC24_DATASETS:
                for c in range(2):
                    _write_synthetic_mc24_shard(
                        mc_dir / "mc" / dsid / f"{dsid}_f00_c0{c}",
                        dataset_id=dsid,
                        file_id=f"{dsid}_f00",
                        skip_events=c * 500,
                        nevents=500,
                        eff_4st_fwd=0.815,
                        fake_4st_fwd=0.110,
                        eff_4st_merge=0.900,
                        iqr_hi_p=0.045,
                    )

            rc = stage14_main(
                [
                    "--mode", "full",
                    "--b1-dir", str(b1_dir),
                    "--expected-b1-shards", "28",
                    "--mc24-dir", str(mc_dir),
                    "--mc24-expected-events-per-ds", "1000",
                    "--expected-mc24-shards", "4",
                    "--stage13-summary", str(s13_path),
                    "--stage12-summary", str(s12_path),
                    "--crlb-grid-json", str(crlb_path),
                    "--output-dir", str(out_dir),
                    "--n-boot", "200",
                    "--workers", "2",
                    "--skip-crlb-run",
                    "--fail-on-gate",
                ]
            )
            self.assertEqual(rc, 0)

            summary = json.loads((out_dir / "stage14_summary.json").read_text(encoding="utf-8"))
            bin_counts = json.loads((out_dir / "bin_counts.json").read_text(encoding="utf-8"))

            # Verify acceptance gates PASSED
            self.assertTrue(summary["acceptance_gates"]["G-B1-FULL"]["passed"], summary["acceptance_gates"]["G-B1-FULL"])
            self.assertTrue(summary["acceptance_gates"]["G-B2-MC24"]["passed"], summary["acceptance_gates"]["G-B2-MC24"])
            self.assertTrue(summary["acceptance_gates"]["all_passed"])

            # Verify all 6 curves across all 14 energies
            curves = summary["six_curves"]["curves"]
            self.assertEqual(
                set(curves.keys()),
                {
                    "3st_crlb_l2b_width",
                    "3st_rot_kf",
                    "3st_unrot_kf",
                    "4st_crlb_l2b_width",
                    "4st_rot_kf",
                    "4st_unrot_kf",
                },
            )
            for cname in ("3st_rot_kf", "3st_unrot_kf", "4st_rot_kf", "4st_unrot_kf"):
                self.assertEqual(len(curves[cname]["by_energy"]), 14, f"{cname} should have 14 energies")

            # Spot-check all required flattened metrics on 4st_rot_kf @ 1000 GeV
            pt1000 = curves["4st_rot_kf"]["by_energy"]["1000"]
            for fld in (
                "iqr68", "core3s", "rms", "bias", "pull", "kappa_KF",
                "eta_2bw", "z_2bw", "one_minus_lambda", "eff",
                "n_meas", "n_ift", "n_outliers", "qMis", "FB", "mu_pos_over_neg",
            ):
                self.assertIn(fld, pt1000)
            self.assertAlmostEqual(pt1000["n_ift"], 6.0, delta=0.05)

            # Verify 4-ST waterfalls at 15, 60, and 2000 GeV
            wf_regs = summary["waterfall_4st"]["regimes"]
            for rk in ("pb_screened_15GeV", "ms_dominated_60GeV", "meas_dominated_2000GeV"):
                self.assertIn(rk, wf_regs)
                self.assertLess(wf_regs[rk]["estimators_final"]["iqr68_half"]["closure_abs_diff"], 1e-12)

            # Verify Before-vs-After 4ST improvement factor at 1000 GeV (~2x better!)
            bva_1000 = summary["before_vs_after_4st"]["arms"]["rot_4st_fwd__post_refit_ckf1"]["by_energy"]["1000"]
            self.assertLess(bva_1000["iqr68_after_over_before"]["value"], 0.55)

            # Verify bin_counts populated
            self.assertIn("s14_b1_4st_fixed", bin_counts)
            self.assertIn("mc24_s14_b2", bin_counts)

            # Non-vacuous G-B1-FULL FAIL tests:
            # (a) Empty input MUST fail
            g_empty = evaluate_g_b1_full_gate({"n_shards": 0}, {}, {}, expected_shards=124)
            self.assertFalse(g_empty["passed"])

            # (b) Sub-CRLB ghost prior (eta < 1.0) + excess unrot FB (> 5) MUST fail
            s14_arms_bad = json.loads(json.dumps(summary["s14_b1_4st_fixed_arms"]))
            s14_arms_bad["rot_4st_fwd__post_refit_ckf1"]["by_energy"]["1000"]["eta_crlb"]["crlb_2b_width_g4_qop"]["iqr68_over_median_crlb"]["value"] = 0.85
            s14_arms_bad["unrot_4st_fwd__post_refit_ckf1"]["by_energy"]["1000"]["n_refit_fallback"] = 12
            g_bad = evaluate_g_b1_full_gate(
                {"n_shards": 28, "expected_shards": 28, "missing_shards": [], "refit_cursor_desyncs": 0, "duplicate_event_keys": 0},
                s14_arms_bad,
                summary["paired_ratios"],
                expected_shards=28,
            )
            self.assertFalse(g_bad["passed"])
            self.assertFalse(g_bad["checks"]["eta_crlb_ge_1p00_all"])
            self.assertFalse(g_bad["checks"]["unrot_refit_fallbacks_le_5"])

            # (c) P1 #6: Missing unrot_4st_fwd arm MUST NOT vacuously pass unrot_refit_fallbacks_le_5!
            s14_arms_no_unrot = json.loads(json.dumps(summary["s14_b1_4st_fixed_arms"]))
            del s14_arms_no_unrot["unrot_4st_fwd__post_refit_ckf1"]
            g_no_unrot = evaluate_g_b1_full_gate(
                {"n_shards": 28, "expected_shards": 28, "missing_shards": [], "extra_shards": [], "refit_cursor_desyncs": 0, "duplicate_event_keys": 0},
                s14_arms_no_unrot,
                summary["paired_ratios"],
                expected_shards=28,
            )
            self.assertFalse(g_no_unrot["passed"])
            self.assertFalse(g_no_unrot["checks"]["unrot_refit_fallbacks_le_5"])

            # (d) P1 #6: Extra shards or n_shards != expected_shards MUST fail shards_complete!
            g_extra = evaluate_g_b1_full_gate(
                {"n_shards": 29, "expected_shards": 28, "missing_shards": [], "extra_shards": ["stray_shard"], "refit_cursor_desyncs": 0, "duplicate_event_keys": 0},
                summary["s14_b1_4st_fixed_arms"],
                summary["paired_ratios"],
                expected_shards=28,
            )
            self.assertFalse(g_extra["passed"])
            self.assertFalse(g_extra["checks"]["shards_complete"])


class TestStage14RU05Guardrails(unittest.TestCase):
    """Targeted regression tests for all RU-05 P0/P1/P2 audit findings."""

    def test_build_crlb_subprocess_env_lcg_isolation(self) -> None:
        """P0 #1: Isolate Athena ROOT 6.28 RPATH from LCG_107 ROOT 6.32 caller env."""
        athena_lib = "/cvmfs/atlas.cern.ch/repo/sw/software/24.0/sw/lcg/releases/LCG_104d_ATLAS_7/ROOT/6.28.12/x86_64-el9-gcc13-opt/lib"
        athena_root = "/cvmfs/atlas.cern.ch/repo/sw/software/24.0/sw/lcg/releases/LCG_104d_ATLAS_7/ROOT/6.28.12/x86_64-el9-gcc13-opt"
        fake_readelf = subprocess.CompletedProcess(
            args=["readelf", "-d", "/fake/stage14_crlb_engine"],
            returncode=0,
            stdout=f" 0x000000000000000f (RPATH)              Library rpath: [{athena_lib}]\n",
            stderr="",
        )
        lcg_env = {
            "ROOTSYS": "/cvmfs/sft.cern.ch/lcg/releases/ROOT/6.32.10/x86_64-el9-gcc13-opt",
            "ROOT_INCLUDE_PATH": "/cvmfs/sft.cern.ch/lcg/views/LCG_107/include",
            "CLING_STANDARD_PCH": "/tmp/bad.pch",
            "LD_LIBRARY_PATH": "/cvmfs/sft.cern.ch/lcg/views/LCG_107/lib:/usr/lib64",
        }
        with mock.patch("analysis.stage14_analyze.subprocess.run", return_value=fake_readelf):
            out_env = _build_crlb_subprocess_env(Path("/fake/stage14_crlb_engine"), base_env=lcg_env)
        self.assertEqual(out_env["ROOTSYS"], athena_root)
        self.assertNotIn("ROOT_INCLUDE_PATH", out_env)
        self.assertNotIn("CLING_STANDARD_PCH", out_env)
        ld_parts = out_env["LD_LIBRARY_PATH"].split(":")
        self.assertEqual(ld_parts[0], athena_lib)
        self.assertIn("/cvmfs/sft.cern.ch/lcg/views/LCG_107/lib", ld_parts)

    def test_no_legacy_chimera_fallback_and_fail_fast_crlb(self) -> None:
        """P1 #5: Refuse legacy Stage 13 chimera fallback and fail fast on missing CRLB assets."""
        crlb_grid = _synthetic_crlb_grid()
        s13 = _build_synthetic_s13_summary(crlb_grid)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b1_dir = root / "b1"
            s13_path = root / "stage13_summary.json"
            s13_path.write_text(json.dumps(s13), encoding="utf-8")
            _write_synthetic_gun_shard(
                b1_dir / "sh0", shard_id="sh0", shard_hash=9001, scan_mode="4st", beam_p_gev=100.0, pdg=-13, n_events=20
            )
            # Missing --crlb-grid-json with --skip-crlb-run MUST raise FileNotFoundError (no legacy fallback!)
            with self.assertRaises(FileNotFoundError):
                stage14_main(
                    [
                        "--mode", "full",
                        "--b1-dir", str(b1_dir),
                        "--stage13-summary", str(s13_path),
                        "--crlb-grid-json", str(root / "does_not_exist.json"),
                        "--output-dir", str(root / "out"),
                        "--n-boot", "20",
                        "--workers", "1",
                        "--skip-crlb-run",
                        "--allow-partial",
                    ]
                )
            # Missing CRLB binary with skip_crlb_run=False on un-embedded batch MUST raise FileNotFoundError!
            dummy_batch = {"batch_label": "test", "crlb": {}, "n_track_rows": 10, "shard_roots": []}
            with self.assertRaises(FileNotFoundError):
                _attach_per_track_crlb_if_available(
                    dummy_batch,
                    crlb_root=None,
                    crlb_bin=root / "missing_bin",
                    wafer_geom=root / "missing_geom.json",
                    field_map=root / "missing_field.root",
                    acts_material=root / "missing_mat.json",
                    g4_raytrace=root / "missing_g4.json",
                    sigma_inputs={"sigma_hit_mc_um": 23.09, "sigma_w1_um": 23.09, "sigma_w2_um": 15.0, "sigma_w3p_um": 23.09},
                    skip_crlb_run=False,
                    workers=1,
                )

    def test_sibling_s13_shard_autoresolve_hist_validation_and_scan_mode_peek(self) -> None:
        """P1 #5 sibling auto-resolve + P2 histogram binning guard + P2 scan_mode peek."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s13_sum = root / "analysis" / "stage13_summary.json"
            s13_sum.parent.mkdir(parents=True)
            s13_sum.write_text("{}", encoding="utf-8")
            scan3 = root / "shards" / "scan3st"
            scan3.mkdir(parents=True)
            resolved = _resolve_s13_sibling_shard_dir(None, s13_sum, "scan3st", "--s13-b1-dir")
            self.assertEqual(resolved, scan3.resolve())
            self.assertIsNone(_resolve_s13_sibling_shard_dir(None, s13_sum, "scan4st", "--s13-b2-dir"))
            with self.assertRaises(FileNotFoundError):
                _resolve_s13_sibling_shard_dir(root / "nonexistent", s13_sum, "scan3st", "--s13-b1-dir")

            # P2: _merge_hist_dicts rejects mismatched binning
            h1 = {"nbins": 10, "xmin": -1.0, "xmax": 1.0, "counts": [1] * 10}
            h2 = {"nbins": 12, "xmin": -1.0, "xmax": 1.0, "counts": [1] * 12}
            with self.assertRaises(ValueError):
                _merge_hist_dicts([h1, h2])

            # P2: _has_scan_mode_shards distinguishes 3st vs 4st cleanly
            cdir = root / "cshards"
            _write_synthetic_gun_shard(
                cdir / "sh4", shard_id="sh4", shard_hash=7001, scan_mode="4st", beam_p_gev=100.0, pdg=-13, n_events=10
            )
            self.assertFalse(_has_scan_mode_shards(cdir, "3st"))
            self.assertTrue(_has_scan_mode_shards(cdir, "4st"))


if __name__ == "__main__":
    unittest.main()
