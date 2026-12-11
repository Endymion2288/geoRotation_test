#!/usr/bin/env python3
"""Comprehensive unit & end-to-end tests for Stage 15 Module M4 (`analysis/stage15_analyze.py`).

Uses strictly synthetic `compact.root` shards (jagged `wafer_vol_vec` in `{2, 25, 27, 29}`,
`rmax_hit_mm`, embedded CRLB branches, `summary.json`) + synthetic MC24 (`100116`/`100117`) JSON
shards + synthetic Stage 14/13/12 baselines (ZERO EOS data dependencies), verifying:
  1. Exact Newton-Raphson `compute_gaussian_mixture_iqr68` (`|G(q)| < 1e-13`, MC closure,
     pure-stdlib `math.erf` fallback parity).
  2. Mutually-exclusive 4-ST station topology classification (`full_4st`, `no_s3`, `no_ift`,
     `no_s1_s2`) and dual selection masks (`full_station_good95` vs `inclusive_good95`).
  3. Parallel `spawn` shard loader, jagged `wafer_vol_vec` extraction, strict EventKey uniqueness,
     and `_build_crlb_subprocess_env` RPATH isolation.
  4. `topology_breakdown_10_60` (Anomaly 2 `10 GeV` `Full-4ST` vs `Inclusive`, charge-split
     `bias_mup`/`bias_mum`, `rot_4st_bwd`, `+33.5 MeV` & `I4` straggling benchmarks).
  5. `material_closure_s14_vs_s15` including outer-bore `rmax in [80, 95] mm` rim resolution
     and `pull_qop` recovery (NdFeB yoke chimera removal).
  6. `--mode canary` end-to-end (`canary_gate_report.json` + `stage15_summary.json` +
     `bin_counts.json`, `G-B0` PASS + targeted FAIL verdicts).
  7. `--mode full` end-to-end (`S15-B1` 14-pt 3-ST + `S15-B2` 14-pt 4-ST + `S15-B3` MC24 +
     `S15-B0` canary + `crlb_grid_stage15.json` + `crlb_grid_stage14.json` + `.json.gz` 2D G4),
     verifying complete frozen schema, `< 1e-12` waterfall & reconciliation closure, and
     `G-B1-3ST`, `G-B2-4ST`, `G-B3-MC24` PASS + targeted FAIL verdicts.
  8. Exact 1-to-1 CLI flag compatibility with `scripts/submit_stage15_wrapup.py`.
"""

from __future__ import annotations

import gzip
import json
import math
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Mapping, Sequence
import unittest
from unittest import mock

import awkward as ak
import numpy as np
import uproot

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import analysis.stage15_analyze as s15  # noqa: E402
from analysis.stage15_analyze import (  # noqa: E402
    ACTS_BETHE_VS_G4_MEDIAN_SHIFT_MEV,
    CANARY_3ST_ENERGIES_GEV,
    CANARY_4ST_ENERGIES_GEV,
    ENERGIES_14PT_GEV,
    EXTRAPOLATION_STATIONS,
    IFT_VOLUME_ID,
    MC24_DATASETS,
    MC_MODES,
    P_BIN_LABELS,
    S1_VOLUME_ID,
    S2_VOLUME_ID,
    S3_VOLUME_ID,
    SELECTION_FULL_STATION,
    SELECTION_INCLUSIVE,
    TOPOLOGY_ENERGIES_10_60_GEV,
    TOPOLOGY_NAMES,
    build_arg_parser,
    build_crlb_subprocess_env,
    build_material_closure_s14_vs_s15,
    build_topology_breakdown_10_60,
    classify_4st_station_topologies,
    compute_gaussian_mixture_iqr68,
    evaluate_g_b0_canary_gate,
    evaluate_g_b1_3st_gate,
    evaluate_g_b2_4st_gate,
    evaluate_g_b3_mc24_gate,
    extract_material_profiles_for_bin_counts,
    load_stage15_gun_batch,
    main as stage15_main,
    selection_mask_for_arm,
)


# ---------------------------------------------------------------------------
# Synthetic Fixture Builders (Zero EOS Dependencies)
# ---------------------------------------------------------------------------


def _synthetic_crlb_grid_stage15() -> dict[str, Any]:
    """Build a realistic synthetic `crlb_grid_stage15.json` (`mix_iqr68` + `rms` + `in_bore`)."""
    p_grid = [float(p) for p in ENERGIES_14PT_GEV]

    def _c3(p: float, scale: float) -> float:
        return float(scale * math.hypot(0.0110, 7.2e-5 * p))

    def _c4(p: float, scale: float) -> float:
        # With I4 straggling + complete material, slightly below 3ST everywhere
        return float(scale * math.hypot(0.0106, 2.0e-5 * p))

    def _sub(fn, stat_scale: float, l2a_acts_fac: float = 0.94) -> dict[str, list[float]]:
        return {
            "L2a_ACTS": [fn(p, stat_scale * 1.05 * l2a_acts_fac) for p in p_grid],
            "L2a_G4": [fn(p, stat_scale * 1.05) for p in p_grid],
            "L2b_global": [fn(p, stat_scale * 1.02) for p in p_grid],
            "L2b_width": [fn(p, stat_scale * 1.00) for p in p_grid],
            "L2b_sandwich": [fn(p, stat_scale * 1.04) for p in p_grid],
        }

    return {
        "schema_version": 2,
        "p_grid_GeV": p_grid,
        "constants": {
            "n_vogel_rays": 400,
            "aperture_stat": "mix_iqr68",
            "eloss_straggling_enabled": True,
        },
        "analytic": {
            "L0_std": [float(math.hypot(0.015, 1.9e-4 * p)) for p in p_grid],
            "L1_aperture": [_c3(p, 0.92) for p in p_grid],
            "L1_4st_pb": [_c4(p, 0.90) for p in p_grid],
            "L1_4st_nopb": [float(math.hypot(0.001, 2.0e-5 * p)) for p in p_grid],
        },
        "level2": {
            "3st_inner_bore_r50": {
                "L2a_ACTS_rms": [_c3(p, 1.05 * 0.94) for p in p_grid],
                "L2a_G4_rms": [_c3(p, 1.05) for p in p_grid],
                "L2a_ACTS_mix_iqr68": [_c3(p, 1.00 * 0.94) for p in p_grid],
                "L2a_G4_mix_iqr68": [_c3(p, 1.00) for p in p_grid],
            },
            "4st_inner_bore_r50": {
                "L2a_ACTS_rms": [_c4(p, 1.05 * 0.94) for p in p_grid],
                "L2a_G4_rms": [_c4(p, 1.05) for p in p_grid],
                "L2a_ACTS_mix_iqr68": [_c4(p, 1.00 * 0.94) for p in p_grid],
                "L2a_G4_mix_iqr68": [_c4(p, 1.00) for p in p_grid],
            },
        },
        "3st": {
            "aperture": _sub(_c3, 1.00),
            "aperture_mix_iqr68": _sub(_c3, 1.00),
            "aperture_rms": _sub(_c3, 1.22),
            "aperture_in_bore_mix_iqr68": _sub(_c3, 0.99),
            "aperture_in_bore_rms": _sub(_c3, 1.20),
        },
        "4st_pb": {
            "aperture": _sub(_c4, 1.00),
            "aperture_mix_iqr68": _sub(_c4, 1.00),
            "aperture_rms": _sub(_c4, 1.21),
            "aperture_in_bore_mix_iqr68": _sub(_c4, 0.98),
            "aperture_in_bore_rms": _sub(_c4, 1.19),
        },
        "4st_no_pb": {
            "aperture": _sub(_c4, 0.80),
            "aperture_mix_iqr68": _sub(_c4, 0.80),
            "aperture_rms": _sub(_c4, 0.96),
            "aperture_in_bore_mix_iqr68": _sub(_c4, 0.79),
            "aperture_in_bore_rms": _sub(_c4, 0.95),
        },
    }


def _synthetic_crlb_grid_stage14() -> dict[str, Any]:
    """Synthetic Stage 14 grid mirroring real Stage 14 schema:
    - `aperture` is full-bore r=85 mm RMS (with NdFeB yoke chimera overshooting L2a_ACTS/G4 to ~1.0-1.85),
    - `level2.{3st,4st}_inner_bore_r50` is clean inner-bore RMS showing true 0.74 material deficit!
    """
    p_grid = [float(p) for p in ENERGIES_14PT_GEV]

    def _c3(p: float, scale: float) -> float:
        return float(scale * math.hypot(0.0110, 7.2e-5 * p))

    def _c4(p: float, scale: float) -> float:
        return float(scale * math.hypot(0.0106, 2.0e-5 * p))

    return {
        "schema_version": 1,
        "p_grid_GeV": p_grid,
        "level2": {
            "3st_inner_bore_r50": {
                "L2a_ACTS_rms": [_c3(p, 1.05 * 0.75) for p in p_grid],
                "L2a_G4_rms": [_c3(p, 1.05) for p in p_grid],
            },
            "4st_inner_bore_r50": {
                "L2a_ACTS_rms": [_c4(p, 1.05 * 0.73) for p in p_grid],
                "L2a_G4_rms": [_c4(p, 1.05) for p in p_grid],
            },
        },
        "3st": {
            "aperture": {
                "L2a_ACTS": [_c3(p, 1.29 * 1.05 * 1.01) for p in p_grid],
                "L2a_G4": [_c3(p, 1.29 * 1.05) for p in p_grid],
                "L2b_width": [_c3(p, 1.29) for p in p_grid],
                "L2b_sandwich": [_c3(p, 1.29 * 1.04) for p in p_grid],
            }
        },
        "4st_pb": {
            "aperture": {
                "L2a_ACTS": [_c4(p, 1.28 * 1.05 * (1.85 if p == 10.0 else 1.15)) for p in p_grid],
                "L2a_G4": [_c4(p, 1.28 * 1.05) for p in p_grid],
                "L2b_width": [_c4(p, 1.28) for p in p_grid],
                "L2b_sandwich": [_c4(p, 1.28 * 1.04) for p in p_grid],
            }
        },
    }


def _sigma_emp_3st(p_gev: float) -> float:
    return float(1.18 * math.hypot(0.0110, 7.2e-5 * p_gev))


def _sigma_emp_4st(p_gev: float) -> float:
    return float(1.16 * math.hypot(0.0106, 2.0e-5 * p_gev))


def _write_synthetic_s15_gun_shard(
    shard_dir: Path,
    *,
    shard_id: str,
    shard_hash: int,
    scan_mode: str,
    beam_p_gev: float,
    pdg: int,
    n_events: int = 80,
    rng_seed: int = 2001,
    wall_total_s: float = 600.0,
    rot_scale: float = 1.0,
    unrot_scale: float = 1.32,
    pull_scale: float = 1.03,
    kappa_scale: float = 1.00,
    rim_sigma_mult: float = 1.02,
    rim_pull_mult: float = 1.02,
    frac_no_s3_4st: float = 0.0,
    frac_no_ift_4st: float = 0.0,
    frac_no_s1s2_4st: float = 0.0,
    no_s3_sigma_mult: float = 2.4,
    rot_fb_count: int = 0,
    cursor_desyncs: int = 0,
    layer_overlaps: int = 0,
    inject_dup_entry: bool = False,
) -> None:
    """Write a realistic synthetic Stage 15 gun shard (`summary.json` + `compact.root`)."""
    shard_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(rng_seed)
    q_true = 1 if pdg == -13 else -1
    qop_true = float(q_true) / float(beam_p_gev)

    if scan_mode == "3st":
        arm_id_map = {"rot_3st_fwd": 0, "rot_3st_bwd": 1, "unrot_3st_fwd": 4}
        s3 = _sigma_emp_3st(beam_p_gev) * rot_scale
        arm_specs = [
            (0, "rot_3st_fwd", 0, 1, s3 * 1.02, 0.98, 0),
            (0, "rot_3st_fwd", 1, 1, s3, 0.98, rot_fb_count),
            (0, "rot_3st_fwd", 2, 1, s3 * 1.002, 0.98, 0),
            (1, "rot_3st_bwd", 1, 1, s3 * 1.004, 0.98, 0),
            (4, "unrot_3st_fwd", 0, 0, s3 * unrot_scale * 1.02, 0.98, 0),
            (4, "unrot_3st_fwd", 1, 0, s3 * unrot_scale, 0.98, 0),
        ]
    else:
        arm_id_map = {
            "rot_4st_fwd": 5,
            "rot_4st_bwd": 6,
            "rot_3st_fwd_paired": 7,
            "unrot_4st_fwd": 8,
        }
        s4 = _sigma_emp_4st(beam_p_gev) * rot_scale
        s3 = _sigma_emp_3st(beam_p_gev)
        arm_specs = [
            (5, "rot_4st_fwd", 0, 1, s4 * 1.02, 0.98, 0),
            (5, "rot_4st_fwd", 1, 1, s4, 0.98, rot_fb_count),
            (5, "rot_4st_fwd", 2, 1, s4 * 1.002, 0.98, 0),
            (6, "rot_4st_bwd", 1, 1, s4 * 1.005, 0.98, 0),
            (7, "rot_3st_fwd_paired", 0, 1, s3 * 1.02, 0.97, 0),
            (7, "rot_3st_fwd_paired", 1, 1, s3, 0.97, 0),
            (8, "unrot_4st_fwd", 0, 0, s4 * unrot_scale * 1.02, 0.98, 0),
            (8, "unrot_4st_fwd", 1, 0, s4 * unrot_scale, 0.98, 0),
        ]

    z_event = rng.normal(0.0, 1.0, size=n_events)
    # Assign deterministic outer-bore rim `[80, 95] mm` to 25% of events and inner `< 80 mm` to 75%
    is_rim_ev = np.array([(i % 4 == 0) for i in range(n_events)], dtype=bool)
    rmax_ev = np.where(is_rim_ev, rng.uniform(81.0, 94.0, size=n_events), rng.uniform(15.0, 75.0, size=n_events))

    cols: dict[str, list[Any]] = {
        k: []
        for k in (
            "shard_hash", "source_entry", "event_nr", "scan_mode", "beam_p_GeV", "pdg", "q_true",
            "p_truth_GeV", "qop_truth_GeVinv", "x0_F_mm", "y0_F_mm", "z0_F_mm", "tx0_F", "ty0_F",
            "s1_x_F_mm", "s1_y_F_mm", "s1_z_F_mm",
            "n_sihits_primary", "n_sihits_s1", "n_sihits_s2", "n_sihits_s3", "n_sihits_ift",
            "arm_id", "stage", "frame_rot", "has_track", "refit_ok", "is_good95",
            "n_meas", "n_outliers", "n_holes", "ndf", "chi2_ndof", "rmax_hit_mm",
            "n_maj_hits", "purity", "q_reco", "qop_fit", "err_qop_fit", "res_qop_norm",
            "pull_qop_true", "p_reco_GeV", "loc0_fit_mm", "loc1_fit_mm", "tx_F_fit", "ty_F_fit",
            "ref_z_F_mm", "n_clus_w1", "n_clus_w2", "n_clus_w3p", "f_2strip",
            "crlb_2a_acts_qop", "crlb_2a_g4_qop", "crlb_2b_global_qop",
            "crlb_2b_width_qop", "crlb_2b_sandwich_qop",
            "crlb_2b_width_g4_qop", "crlb_2b_sandwich_g4_qop",
        )
    }
    wafer_vol_lists: list[list[int]] = []

    for aid, aname, sid, frot, sig_rel, eff, fb_cnt in arm_specs:
        is_4 = "4st" in aname
        eps = 0.02 if aname.startswith("rot_") else 0.38
        raw_noise = math.sqrt(1.0 - eps**2) * z_event + eps * rng.normal(0.0, 1.0, size=n_events)
        n_good = int(round(eff * n_events))

        # Assign 4-ST station topologies cleanly inside the Good95 prefix
        n_no_s3 = int(round(frac_no_s3_4st * n_good)) if is_4 else 0
        n_no_ift = int(round(frac_no_ift_4st * n_good)) if is_4 else 0
        n_no_s1s2 = int(round(frac_no_s1s2_4st * n_good)) if is_4 else 0
        n_full = max(4, n_good - n_no_s3 - n_no_ift - n_no_s1s2)

        # Normalize noise strictly on the Full-Station Good95 prefix so IQR68 == sig_rel precisely
        sub_n = raw_noise[:n_full]
        q16, q84 = np.quantile(sub_n, [0.15865525393145707, 0.8413447460685429])
        iqr_n = max(0.5 * (q84 - q16), 1.0e-6)
        noise = (raw_noise - np.median(sub_n)) / iqr_n

        # Small Bethe-vs-G4-median bias on 4-ST tracks (`-q * 0.0335 / p`)
        bethe_bias = (-q_true * 0.0335 / beam_p_gev) if is_4 else 0.0

        for i in range(n_events):
            entry_id = 0 if (inject_dup_entry and i == 1 and aid == arm_specs[0][0] and sid == arm_specs[0][2]) else i
            is_g = 1 if i < n_good else 0
            rok = 0 if i < fb_cnt else 1

            # Determine station topology & wafer_vol_vec
            if is_4:
                if i < n_full:
                    vols = [IFT_VOLUME_ID] * 6 + [S1_VOLUME_ID] * 6 + [S2_VOLUME_ID] * 6 + [S3_VOLUME_ID] * 6
                    topo_sig_mult = 1.0
                elif i < n_full + n_no_s3:
                    vols = [IFT_VOLUME_ID] * 6 + [S1_VOLUME_ID] * 6 + [S2_VOLUME_ID] * 6
                    topo_sig_mult = no_s3_sigma_mult
                elif i < n_full + n_no_s3 + n_no_ift:
                    vols = [S1_VOLUME_ID] * 6 + [S2_VOLUME_ID] * 6 + [S3_VOLUME_ID] * 6
                    topo_sig_mult = 1.15
                else:
                    vols = [IFT_VOLUME_ID] * 6 + [S2_VOLUME_ID] * 6 + [S3_VOLUME_ID] * 6
                    topo_sig_mult = 1.80
            else:
                vols = [S1_VOLUME_ID] * 6 + [S2_VOLUME_ID] * 6 + [S3_VOLUME_ID] * 6
                topo_sig_mult = 1.0

            eff_sig = sig_rel * topo_sig_mult * (rim_sigma_mult if is_rim_ev[i] else 1.0)
            eff_pull = pull_scale * (rim_pull_mult if is_rim_ev[i] else 1.0)
            res_val = float(eff_sig * noise[i] + bethe_bias)
            dqop = res_val * abs(qop_true)
            qop_f = qop_true + dqop
            q_rec = 1 if qop_f >= 0.0 else -1
            p_rec = abs(1.0 / qop_f) if abs(qop_f) > 1.0e-9 else beam_p_gev
            err_q = float(abs(eff_sig * abs(qop_true)) / max(eff_pull, 1.0e-6))
            c_2a_acts = err_q / max(kappa_scale, 1.0e-6)
            c_2bw = abs(qop_true) * (
                math.hypot(0.0106, 2.0e-5 * beam_p_gev) if is_4 else math.hypot(0.0110, 7.2e-5 * beam_p_gev)
            )
            pull_v = float((dqop - bethe_bias * abs(qop_true)) / err_q)

            cols["shard_hash"].append(np.uint64(shard_hash))
            cols["source_entry"].append(np.int32(entry_id))
            cols["event_nr"].append(np.int32(entry_id + 1))
            cols["scan_mode"].append(np.int32(3 if scan_mode == "3st" else 4))
            cols["beam_p_GeV"].append(np.float64(beam_p_gev))
            cols["pdg"].append(np.int32(pdg))
            cols["q_true"].append(np.int8(q_true))
            cols["p_truth_GeV"].append(np.float64(beam_p_gev))
            cols["qop_truth_GeVinv"].append(np.float64(qop_true))
            cols["x0_F_mm"].append(np.float64(0.0))
            cols["y0_F_mm"].append(np.float64(0.0))
            cols["z0_F_mm"].append(np.float64(-1915.0 if scan_mode == "4st" else -10.0))
            cols["tx0_F"].append(np.float64(0.0))
            cols["ty0_F"].append(np.float64(0.0))
            cols["s1_x_F_mm"].append(np.float64(0.0))
            cols["s1_y_F_mm"].append(np.float64(0.0))
            cols["s1_z_F_mm"].append(np.float64(9.0))
            cols["n_sihits_primary"].append(np.int32(len(vols)))
            cols["n_sihits_s1"].append(np.int32(vols.count(S1_VOLUME_ID)))
            cols["n_sihits_s2"].append(np.int32(vols.count(S2_VOLUME_ID)))
            cols["n_sihits_s3"].append(np.int32(vols.count(S3_VOLUME_ID)))
            cols["n_sihits_ift"].append(np.int32(vols.count(IFT_VOLUME_ID)))
            cols["arm_id"].append(np.int16(aid))
            cols["stage"].append(np.int8(sid))
            cols["frame_rot"].append(np.int8(frot))
            cols["has_track"].append(np.int8(1))
            cols["refit_ok"].append(np.int8(rok))
            cols["is_good95"].append(np.int8(is_g))
            cols["n_meas"].append(np.int32(len(vols)))
            cols["n_outliers"].append(np.int32(0))
            cols["n_holes"].append(np.int32(0))
            cols["ndf"].append(np.int32(max(1, len(vols) - 5)))
            cols["chi2_ndof"].append(np.float64(1.02))
            cols["rmax_hit_mm"].append(np.float64(rmax_ev[i]))
            cols["n_maj_hits"].append(np.int32(len(vols)))
            cols["purity"].append(np.float64(1.0))
            cols["q_reco"].append(np.int8(q_rec))
            cols["qop_fit"].append(np.float64(qop_f))
            cols["err_qop_fit"].append(np.float64(err_q))
            cols["res_qop_norm"].append(np.float64(res_val))
            cols["pull_qop_true"].append(np.float64(pull_v))
            cols["p_reco_GeV"].append(np.float64(p_rec))
            cols["loc0_fit_mm"].append(np.float64(0.0))
            cols["loc1_fit_mm"].append(np.float64(0.0))
            cols["tx_F_fit"].append(np.float64(0.0))
            cols["ty_F_fit"].append(np.float64(0.0))
            cols["ref_z_F_mm"].append(np.float64(-1908.0 if is_4 else 0.0))
            cols["n_clus_w1"].append(np.int32(12))
            cols["n_clus_w2"].append(np.int32(5))
            cols["n_clus_w3p"].append(np.int32(1))
            cols["f_2strip"].append(np.float64(5.0 / 18.0))
            cols["crlb_2a_acts_qop"].append(np.float64(c_2a_acts))
            cols["crlb_2a_g4_qop"].append(np.float64(c_2a_acts / 0.94))
            cols["crlb_2b_global_qop"].append(np.float64(c_2bw * 1.02))
            cols["crlb_2b_width_qop"].append(np.float64(c_2bw))
            cols["crlb_2b_sandwich_qop"].append(np.float64(c_2bw * 1.04))
            cols["crlb_2b_width_g4_qop"].append(np.float64(c_2bw))
            cols["crlb_2b_sandwich_g4_qop"].append(np.float64(c_2bw * 1.04))
            wafer_vol_lists.append(vols)

    tree_dict: dict[str, Any] = {k: np.asarray(v) for k, v in cols.items()}
    tree_dict["wafer_vol_vec"] = ak.Array(wafer_vol_lists)
    with uproot.recreate(shard_dir / "compact.root") as rf:
        rf.mktree("tracks_s13", tree_dict)

    summary = {
        "schema_version": 1,
        "status": "ok",
        "shard_id": shard_id,
        "shard_hash": int(shard_hash),
        "scan_mode": scan_mode,
        "scan_mode_int": 3 if scan_mode == "3st" else 4,
        "beam_p_GeV": float(beam_p_gev),
        "pdg": int(pdg),
        "n_events": int(n_events),
        "arm_id_map": arm_id_map,
        "cursor_integrity": {"total_cursor_desyncs": int(cursor_desyncs)},
        "layer_overlaps": int(layer_overlaps),
        "step_wall_seconds": {"total": float(wall_total_s)},
        "peak_rss_kb": 1500000,
    }
    (shard_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def _synthetic_hist(xmin: float, xmax: float, nbins: int, sigma: float, n_entries: int = 200) -> dict[str, Any]:
    edges = np.linspace(xmin, xmax, nbins + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])
    weights = np.exp(-0.5 * (centers / sigma) ** 2)
    counts = np.round(weights / np.sum(weights) * n_entries).astype(np.int64)
    tot = int(np.sum(counts))
    return {
        "xmin": float(xmin),
        "xmax": float(xmax),
        "nbins": int(nbins),
        "raw_entries": tot,
        "finite_entries": tot,
        "underflow": 0,
        "overflow": 0,
        "invalid": 0,
        "counts": counts.tolist(),
        "sumw": counts.astype(float).tolist(),
        "sumw2": counts.astype(float).tolist(),
    }


def _write_synthetic_mc24_suite(
    mc24_root: Path,
    *,
    n_shards_per_ds: int = 2,
    events_per_shard: int = 500,
    eff_4st: float = 0.855,
    fake_4st: float = 0.105,
    pull_4st_iqr68: float = 1.04,
    extrap_valid_rate: float = 0.985,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Write synthetic `S15-B3` MC24 shards + matching Stage 14 & Stage 12 comparison summaries."""
    s14_mc_datasets: dict[str, Any] = {}
    s12_mc: dict[str, Any] = {}

    for dsid in MC24_DATASETS:
        ds_dir = mc24_root / "mc" / dsid
        ds_dir.mkdir(parents=True, exist_ok=True)
        for sh_i in range(n_shards_per_ds):
            sdir = ds_dir / f"shard_{sh_i:03d}"
            sdir.mkdir(parents=True, exist_ok=True)
            skip_ev = sh_i * events_per_shard
            fid = f"file_{dsid}_00"
            (sdir / "summary.json").write_text(
                json.dumps(
                    {
                        "status": "ok",
                        "dataset_id": dsid,
                        "file_id": fid,
                        "skip_events": skip_ev,
                        "nevents": events_per_shard,
                        "default_flags": {"UseCompleteFASERNU04MaterialMap": True},
                    }
                )
            )
            # Write mr_matrix_reduce JSONs for all 4 MC_MODES (exact `merge_arm_shards` schema)
            for mode in MC_MODES:
                n_fid = int(events_per_shard * 0.8)
                n_trk = int(round(n_fid * (eff_4st if "4station" in mode else 0.90)))
                fk_r = fake_4st if "4station" in mode else 0.05
                n_fake = int(round((fk_r / max(1.0 - fk_r, 1.0e-6)) * n_trk))
                n_g95 = n_trk + n_fake
                pull_val = pull_4st_iqr68 if "4station" in mode else 1.03
                h_pull = _synthetic_hist(-6.0, 6.0, 240, pull_val, n_entries=max(n_trk, 200))
                m_doc = {
                    "schema_version": 1,
                    "status": "ok",
                    "mode": mode,
                    "arm_id": mode,
                    "ref_arm_id": "",
                    "geometry_rotation": True,
                    "is_data": False,
                    "event_key_spec": {
                        "dataset_id": dsid,
                        "canonical_file_id": fid,
                        "skip_events": int(skip_ev),
                        "n_events": int(events_per_shard),
                        "entry_start": int(skip_ev),
                        "entry_end_exclusive": int(skip_ev + events_per_shard),
                        "shard_fingerprint_hash": str(abs(hash((dsid, fid, skip_ev, mode)))),
                    },
                    "effective_config_json": {
                        "calypso_git_sha": "17d5d485789c67ff384141cfd1882231fce3e28f+stage15_fasernu04_material"
                    },
                    "matching_policy": "majority_hit",
                    "counts": {
                        "n_events": int(events_per_shard),
                        "n_length_mismatch_events": 0,
                        "n_duplicate_event_nr": 0,
                        "n_fid_total": n_fid,
                        "n_fid_reco": n_trk,
                        "n_fid_reco_p05": n_trk,
                        "n_fid_reco_p09": n_trk,
                        "n_tracks_all": n_g95 + 10,
                        "n_tracks_refit_failed": 0,
                        "n_tracks_invalid_qop": 0,
                        "n_tracks_good95": n_g95,
                        "n_tracks_good95_primary": n_trk,
                        "n_tracks_good95_duplicate": 0,
                        "n_tracks_good95_fake": n_fake,
                        "n_half_tail": 2,
                        "n_tail_08": 5,
                        "charge_denom": n_trk,
                        "charge_misid": 2,
                        "charge_pos_denom": n_trk if dsid == "100116" else 0,
                        "charge_pos_misid": 1 if dsid == "100116" else 0,
                        "charge_neg_denom": n_trk if dsid == "100117" else 0,
                        "charge_neg_misid": 1 if dsid == "100117" else 0,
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
                            "n_fid_reco": max(1, n_trk // 5),
                            "n_matched": max(1, n_trk // 5),
                            "n_half_tail": 0,
                            "charge_denom": max(1, n_trk // 5),
                            "charge_misid": 0,
                        }
                        for lbl in P_BIN_LABELS
                    ],
                    "histograms": {
                        "p_ratio": _synthetic_hist(0.0, 2.0, 80, 0.05, n_entries=max(n_trk, 50)),
                        "chi2_ndof": _synthetic_hist(0.0, 10.0, 50, 1.0, n_entries=max(n_trk, 50)),
                        "pull_qop": h_pull,
                        "tan_theta_y_phys": _synthetic_hist(-0.05, 0.05, 50, 0.002, n_entries=max(n_trk, 50)),
                        "legacy_angle": _synthetic_hist(-0.05, 0.05, 50, 0.002, n_entries=max(n_trk, 50)),
                    },
                    "states_9layer": {},
                    "seed_metrics": {},
                    "paired": {},
                }
                (sdir / f"{mode}_metrics.json").write_text(json.dumps(m_doc))

            # Write mc_extra_and_phys.json
            sum_extra = {}
            for mode in MC_MODES:
                sig = 0.045 if "4station" in mode else 0.060
                sum_extra[mode] = {
                    "n_events": events_per_shard,
                    "n_fid_total": int(events_per_shard * 0.8),
                    "n_primary": int(events_per_shard * 0.7),
                    "n_half_tail": 2,
                    "charge_matrix": {
                        "true_pos_total": 150,
                        "true_pos_reco_pos": 149,
                        "true_pos_reco_neg": 1,
                        "true_neg_total": 150,
                        "true_neg_reco_pos": 1,
                        "true_neg_reco_neg": 149,
                    },
                    "hist_qop_res": _synthetic_hist(-1.0, 1.0, 200, sig, 300),
                    "hist_p_ratio": _synthetic_hist(0.0, 2.0, 100, 0.05, 300),
                    "qop_res_by_p": {
                        lbl: {"hist": _synthetic_hist(-1.0, 1.0, 200, sig, 60)} for lbl in P_BIN_LABELS
                    },
                }
            n_g95_tr = 350
            n_ext_v = int(round(n_g95_tr * extrap_valid_rate))
            extrap_block = {
                st: {
                    "branches_present": True,
                    "n_tracks": n_g95_tr,
                    "n_valid": n_ext_v,
                    "n_good95": n_g95_tr,
                    "n_good95_valid": n_ext_v,
                }
                for st in EXTRAPOLATION_STATIONS
            }
            phys_modes = {}
            for pk in ("3station_merge", "4station_ift_merge"):
                n_fid_m = int(events_per_shard * 0.8)
                n_rec_m = int(round(n_fid_m * (eff_4st if "4station" in pk else 0.90)))
                phys_modes[pk] = {
                    "n_events": events_per_shard,
                    "total_long_tracks": n_rec_m,
                    "events_ge1_track": n_rec_m,
                    "events_ge2_tracks": 10,
                    "n_good95_tracks": n_g95_tr,
                    "events_good95_ge1": n_g95_tr,
                    "events_good95_ge2": 5,
                    "muon_merge_truth": {
                        "n_fid_events": n_fid_m,
                        "n_reco": n_rec_m,
                        "n_correct_q": n_rec_m - 1,
                        "n_wrong_q": 1,
                        "n_half_tail": 1,
                        "hist_qop_res": _synthetic_hist(-1.0, 1.0, 200, 0.045, n_rec_m),
                        "qop_res_by_p": {
                            lbl: {"hist": _synthetic_hist(-1.0, 1.0, 200, 0.045, 60)} for lbl in P_BIN_LABELS
                        },
                    },
                    "extrapolation_telemetry": extrap_block,
                }
            (sdir / "mc_extra_and_phys.json").write_text(
                json.dumps({"summary_extra": sum_extra, "phys_modes": phys_modes})
            )

        # Synthetic Stage 14 MC24 baseline (pull_qop = 1.24 > Stage 15's 1.04!)
        s14_mc_datasets[dsid] = {
            "modes": {
                m: {
                    "rates": {
                        "single_track_eff": {"rate": eff_4st - 0.001 if "4station" in m else 0.90},
                        "fake_rate": {"rate": fake_4st + 0.002 if "4station" in m else 0.05},
                        "charge_misid": {"rate": 0.006},
                    },
                    "distributions": {"pull_qop": {"n": 500, "median": 0.0, "iqr68": 1.24 if "4station" in m else 1.20}},
                }
                for m in MC_MODES
            },
            "extra": {
                m: {
                    "qop_res_iqr68": 0.048,
                    "qop_res_by_p": {lbl: {"iqr68": 0.048} for lbl in P_BIN_LABELS},
                }
                for m in MC_MODES
            },
            "phys": {
                pk: {
                    "muon_merge_truth": {
                        "eff": {"rate": eff_4st - 0.001 if "4station" in pk else 0.90},
                        "qop_res_iqr68": 0.048,
                    }
                }
                for pk in ("3station_merge", "4station_ift_merge")
            },
        }
        s12_mc[dsid] = {
            "modes": {
                m: {
                    "rates": {
                        "single_track_eff": {"rate": 0.80 if "4station" in m else 0.90},
                        "fake_rate": {"rate": 0.16 if "4station" in m else 0.05},
                        "charge_misid": {"rate": 0.01},
                    },
                    "distributions": {"pull_qop": {"n": 500, "median": 0.0, "iqr68": 1.45}},
                }
                for m in MC_MODES
            },
            "extra": {
                m: {
                    "qop_res_iqr68": 0.065,
                    "qop_res_by_p": {lbl: {"iqr68": 0.065} for lbl in P_BIN_LABELS},
                }
                for m in MC_MODES
            },
            "phys": {
                pk: {
                    "muon_merge_truth": {
                        "eff": {"rate": 0.80 if "4station" in pk else 0.90},
                        "qop_res_iqr68": 0.065,
                    }
                }
                for pk in ("3station_merge", "4station_ift_merge")
            },
        }

    return {"mc24_validation": {"datasets": s14_mc_datasets}}, {"mc": s12_mc}


# ---------------------------------------------------------------------------
# Unit & End-to-End Tests
# ---------------------------------------------------------------------------


class TestStage15Analyze(unittest.TestCase):
    def test_compute_gaussian_mixture_iqr68_exact_and_stdlib_fallback(self) -> None:
        # Edge cases
        self.assertEqual(compute_gaussian_mixture_iqr68([]), 0.0)
        self.assertEqual(compute_gaussian_mixture_iqr68([np.nan, -1.0, 0.0]), 0.0)
        self.assertAlmostEqual(compute_gaussian_mixture_iqr68([0.025]), 0.025, places=15)
        self.assertAlmostEqual(compute_gaussian_mixture_iqr68(np.full(12, 0.03)), 0.03, places=14)

        # Bimodal FASER-like mixture
        sigmas = np.concatenate([np.full(850, 0.015), np.full(150, 0.045)])
        q_mix = compute_gaussian_mixture_iqr68(sigmas)

        inv_sqrt2 = 1.0 / math.sqrt(2.0)
        target = math.erf(inv_sqrt2)
        residual = abs(float(np.mean([math.erf((q_mix / s) * inv_sqrt2) for s in sigmas])) - target)
        self.assertLess(residual, 1.0e-13)

        # Scale invariance & ordering median < mixIQR68 < mean < rms
        self.assertAlmostEqual(compute_gaussian_mixture_iqr68(2.5 * sigmas), 2.5 * q_mix, places=14)
        self.assertLess(float(np.median(sigmas)), q_mix)
        self.assertLess(q_mix, float(np.mean(sigmas)))
        rms = float(np.sqrt(np.mean(sigmas**2)))
        self.assertGreater(rms / q_mix, 1.20)

        # Pure-stdlib `math.erf` fallback agrees to < 1e-14
        with mock.patch.object(s15, "_scipy_erf", None):
            q_fallback = compute_gaussian_mixture_iqr68(sigmas)
        self.assertLess(abs(q_fallback - q_mix), 1.0e-14)

        # Independent MC cross-check (400k draws)
        rng = np.random.default_rng(151515)
        samples = np.concatenate(
            [rng.normal(0.0, 0.015, size=340_000), rng.normal(0.0, 0.045, size=60_000)]
        )
        q16, q84 = np.quantile(samples, [0.15865525393145707, 0.84134474606854293])
        q_mc = 0.5 * float(q84 - q16)
        self.assertLess(abs(q_mc - q_mix) / q_mix, 6.0e-3)

    def test_station_topology_classification_and_dual_selection_masks(self) -> None:
        # Exhaustively test all 16 combinations of (has_ift, has_s1, has_s2, has_s3)
        combos = [(i, s1, s2, s3) for i in (0, 1) for s1 in (0, 1) for s2 in (0, 1) for s3 in (0, 1)]
        arr = np.asarray(combos, dtype=bool)
        codes = classify_4st_station_topologies(arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3])
        self.assertEqual(codes.size, 16)
        for (i, s1, s2, s3), c in zip(combos, codes):
            if i and s1 and s2 and s3:
                self.assertEqual(int(c), 0)  # full_4st
            elif i and (not s3):
                self.assertEqual(int(c), 1)  # no_s3
            elif (not i) and s1 and s2 and s3:
                self.assertEqual(int(c), 2)  # no_ift
            else:
                self.assertEqual(int(c), 3)  # no_s1_s2

        # Dual selection mask verification
        tracks = {
            "has_track": np.ones(16, dtype=np.int8),
            "purity": np.ones(16, dtype=np.float64),
            "is_good95": np.ones(16, dtype=np.int8),
            "res_qop_norm": np.zeros(16, dtype=np.float64),
            "has_full_3st": arr[:, 1] & arr[:, 2] & arr[:, 3],
            "has_full_4st": arr[:, 0] & arr[:, 1] & arr[:, 2] & arr[:, 3],
        }
        m3_full = selection_mask_for_arm(tracks, "rot_3st_fwd", SELECTION_FULL_STATION)
        m3_incl = selection_mask_for_arm(tracks, "rot_3st_fwd", SELECTION_INCLUSIVE)
        m4_full = selection_mask_for_arm(tracks, "rot_4st_fwd", SELECTION_FULL_STATION)
        m4_incl = selection_mask_for_arm(tracks, "rot_4st_fwd", SELECTION_INCLUSIVE)

        self.assertEqual(int(np.sum(m3_incl)), 16)
        self.assertEqual(int(np.sum(m4_incl)), 16)
        self.assertEqual(int(np.sum(m3_full)), 2)  # (ift=0/1, s1=1, s2=1, s3=1)
        self.assertEqual(int(np.sum(m4_full)), 1)  # (ift=1, s1=1, s2=1, s3=1)

    def test_shard_loader_wafer_vol_vec_and_event_key_uniqueness(self) -> None:
        with tempfile.TemporaryDirectory(prefix="s15_loader_") as tmp:
            root = Path(tmp)
            _write_synthetic_s15_gun_shard(
                root / "s0",
                shard_id="s0",
                shard_hash=101,
                scan_mode="4st",
                beam_p_gev=10.0,
                pdg=-13,
                n_events=60,
                frac_no_s3_4st=0.20,
                frac_no_ift_4st=0.10,
                frac_no_s1s2_4st=0.05,
            )
            _write_synthetic_s15_gun_shard(
                root / "s1",
                shard_id="s1",
                shard_hash=102,
                scan_mode="4st",
                beam_p_gev=10.0,
                pdg=13,
                n_events=60,
                frac_no_s3_4st=0.20,
            )
            # Load with spawn multiprocessing (`workers=2`)
            batch = load_stage15_gun_batch(root, "test_4st", workers=2, read_hits=False)
            self.assertEqual(batch["n_shards"], 2)
            self.assertEqual(batch["total_events"], 120)
            self.assertEqual(batch["duplicate_event_keys"], 0)
            self.assertTrue(batch["has_wafer_vols"])
            self.assertIn("has_full_4st", batch["tracks"])
            self.assertIn("has_full_3st", batch["tracks"])

            # Duplicate EventKey injection MUST fail loudly
            bad_root = Path(tmp) / "dup_test"
            _write_synthetic_s15_gun_shard(
                bad_root / "s_dup",
                shard_id="s_dup",
                shard_hash=999,
                scan_mode="4st",
                beam_p_gev=10.0,
                pdg=-13,
                n_events=20,
                inject_dup_entry=True,
            )
            with self.assertRaises(ValueError):
                load_stage15_gun_batch(bad_root, "dup_batch", workers=1, read_hits=False)

    def test_crlb_subprocess_env_rpath_isolation(self) -> None:
        fake_readelf = (
            " 0x000000000000001d (RUNPATH) Library runpath: "
            "[/cvmfs/atlas.cern.ch/repo/sw/tdaq/ROOT/6.28.12/x86_64-el9-gcc13-opt/lib:/opt/extra/lib]\n"
        )
        base_env = {
            "ROOTSYS": "/cvmfs/sft.cern.ch/lcg/releases/ROOT/6.32.10",
            "ROOT_INCLUDE_PATH": "/lcg/include",
            "CLING_STANDARD_PCH": "/lcg/pch",
            "LD_LIBRARY_PATH": "/lcg/lib",
        }
        fake_proc = mock.Mock(returncode=0, stdout=fake_readelf)
        with mock.patch("subprocess.run", return_value=fake_proc):
            env = build_crlb_subprocess_env(Path("/fake/stage15_crlb_engine"), base_env=base_env)
        self.assertEqual(
            env["ROOTSYS"],
            "/cvmfs/atlas.cern.ch/repo/sw/tdaq/ROOT/6.28.12/x86_64-el9-gcc13-opt",
        )
        self.assertNotIn("ROOT_INCLUDE_PATH", env)
        self.assertNotIn("CLING_STANDARD_PCH", env)
        self.assertTrue(env["LD_LIBRARY_PATH"].startswith("/cvmfs/atlas.cern.ch/repo/sw/tdaq/ROOT/6.28.12"))

    def test_topology_breakdown_10_60_and_dual_selection_anomaly2(self) -> None:
        with tempfile.TemporaryDirectory(prefix="s15_topo_") as tmp:
            root = Path(tmp)
            for idx, (p, pdg) in enumerate([(10.0, -13), (10.0, 13), (15.0, -13), (25.0, 13)]):
                _write_synthetic_s15_gun_shard(
                    root / f"s_{idx}",
                    shard_id=f"s_{idx}",
                    shard_hash=300 + idx,
                    scan_mode="4st",
                    beam_p_gev=p,
                    pdg=pdg,
                    n_events=120,
                    rng_seed=5000 + idx,
                    frac_no_s3_4st=0.35 if p == 10.0 else 0.05,
                    frac_no_ift_4st=0.05,
                    frac_no_s1s2_4st=0.03,
                    no_s3_sigma_mult=2.8,
                )
            batch = load_stage15_gun_batch(root, "topo_test", workers=1, read_hits=False)
            topo, hists = build_topology_breakdown_10_60(batch, n_boot=200, seed=15600)
            self.assertTrue(topo["present"])
            p10 = topo["arms"]["rot_4st_fwd"]["by_energy"]["10"]
            self.assertTrue(p10["partition_sum_verified"])
            sum_n = sum(p10["topologies"][t]["n_tracks"] for t in TOPOLOGY_NAMES)
            self.assertEqual(sum_n, p10["n_inclusive_good95"])
            # Anomaly 2 proof: Full-4ST IQR68 is significantly smaller than Inclusive IQR68 at 10 GeV!
            full_iqr = p10["full_station_iqr68"]["value"]
            incl_iqr = p10["inclusive_iqr68"]["value"]
            self.assertIsNotNone(full_iqr)
            self.assertIsNotNone(incl_iqr)
            self.assertLess(full_iqr, incl_iqr * 0.90)
            # Charge-split bias matches opposite sign (- for mu+, + for mu-)
            bmup = p10["topologies"]["full_4st"]["bias_mup"]["median"]["value"]
            bmum = p10["topologies"]["full_4st"]["bias_mum"]["median"]["value"]
            self.assertLess(bmup, 0.0)
            self.assertGreater(bmum, 0.0)
            # Analytical +33.5 MeV & I4 straggling benchmarks present
            el10 = topo["eloss_benchmarks"]["by_energy_10_60"]["10"]
            self.assertAlmostEqual(el10["acts_bethe_vs_g4_median_shift_MeV"], ACTS_BETHE_VS_G4_MEDIAN_SHIFT_MEV)
            self.assertAlmostEqual(el10["bethe_vs_median_rel_mag"], 0.00335, places=6)
            self.assertGreater(el10["i4_rel_straggling"], 0.0025)
            self.assertIn("rot_4st_fwd_p10_full_4st_res_qop", hists)

    def test_outer_bore_rim_80_95mm_material_closure(self) -> None:
        with tempfile.TemporaryDirectory(prefix="s15_rim_") as tmp:
            s14_dir = Path(tmp) / "s14_b1"
            s15_dir = Path(tmp) / "s15_b2"
            # Stage 14 baseline has strong NdFeB yoke chimera on rim rmax in [80, 95] mm
            _write_synthetic_s15_gun_shard(
                s14_dir / "s14_p25",
                shard_id="s14_p25",
                shard_hash=701,
                scan_mode="4st",
                beam_p_gev=25.0,
                pdg=-13,
                n_events=200,
                rng_seed=7100,
                pull_scale=1.22,
                rim_sigma_mult=1.90,
                rim_pull_mult=1.40,
            )
            # Stage 15 chimera-free map restores clean rim resolution & pull ~ 1.03
            _write_synthetic_s15_gun_shard(
                s15_dir / "s15_p25",
                shard_id="s15_p25",
                shard_hash=702,
                scan_mode="4st",
                beam_p_gev=25.0,
                pdg=-13,
                n_events=200,
                rng_seed=7200,
                pull_scale=1.03,
                rim_sigma_mult=1.02,
                rim_pull_mult=1.01,
            )
            batch_s15 = load_stage15_gun_batch(s15_dir, "s15_4st", workers=1, read_hits=False)
            mc, rim_hists = build_material_closure_s14_vs_s15(
                arms_3st_by_sel={},
                arms_4st_by_sel={},
                batch_3st=None,
                batch_4st=batch_s15,
                theory={},
                s14_summary=None,
                s13_summary=None,
                s14_b1_dir=s14_dir,
                s13_b1_dir=None,
                workers=1,
                n_boot=200,
            )
            rim4 = mc["outer_bore_rim_80_95mm"]["4st"]["selections"][SELECTION_FULL_STATION]["by_energy"]["25"]
            self.assertLess(rim4["iqr68_ratio_s15_over_baseline"]["value"], 0.70)
            self.assertLess(rim4["delta_pull_qop"], -0.25)
            self.assertIn("s15_4st_p25_rim_res_qop", rim_hists)
            self.assertIn("s14_4st_baseline_p25_rim_res_qop", rim_hists)

    def test_canary_mode_end_to_end_pass_and_fail_gates(self) -> None:
        with tempfile.TemporaryDirectory(prefix="s15_canary_") as tmp:
            root = Path(tmp)
            canary_dir = root / "canary" / "shards"
            out_dir = root / "out_canary"
            grid_path = root / "crlb_grid_stage15.json"
            grid_path.write_text(json.dumps(_synthetic_crlb_grid_stage15()))

            # Write exact 4 x 3st + 6 x 4st = 10 canary shards
            for idx, p in enumerate(CANARY_3ST_ENERGIES_GEV):
                _write_synthetic_s15_gun_shard(
                    canary_dir / f"c3_{idx}",
                    shard_id=f"c3_{idx}",
                    shard_hash=1000 + idx,
                    scan_mode="3st",
                    beam_p_gev=p,
                    pdg=-13 if idx % 2 == 0 else 13,
                    n_events=80,
                    rng_seed=8000 + idx,
                    wall_total_s=400.0,
                    pull_scale=1.03,
                    kappa_scale=1.00,
                )
            for idx, p in enumerate(CANARY_4ST_ENERGIES_GEV):
                _write_synthetic_s15_gun_shard(
                    canary_dir / f"c4_{idx}",
                    shard_id=f"c4_{idx}",
                    shard_hash=2000 + idx,
                    scan_mode="4st",
                    beam_p_gev=p,
                    pdg=-13 if idx % 2 == 0 else 13,
                    n_events=80,
                    rng_seed=8100 + idx,
                    wall_total_s=1200.0 if p == 5000.0 else 500.0,
                    pull_scale=1.04,
                    kappa_scale=1.00,
                    frac_no_s3_4st=0.25 if p == 10.0 else 0.0,
                )

            rc = stage15_main(
                [
                    "--mode", "canary",
                    "--results-root", str(root),
                    "--canary-dir", str(canary_dir),
                    "--crlb-grid-json", str(grid_path),
                    "--output-dir", str(out_dir),
                    "--n-boot", "100",
                    "--workers", "1",
                    "--skip-crlb-run",
                    "--fail-on-gate",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "canary_gate_report.json").is_file())
            self.assertTrue((out_dir / "stage15_summary.json").is_file())
            self.assertTrue((out_dir / "bin_counts.json").is_file())
            rep = json.loads((out_dir / "canary_gate_report.json").read_text())
            self.assertTrue(rep["gates"]["G-B0"]["passed"])
            self.assertTrue(rep["gates"]["all_passed"])
            self.assertTrue(all(rep["gates"]["G-B0"]["checks"].values()))

            # Targeted FAIL test: 5 TeV walltime > 35 min & layer_overlaps = 1 -> exit code 1
            _write_synthetic_s15_gun_shard(
                canary_dir / "c4_5",
                shard_id="c4_5",
                shard_hash=2005,
                scan_mode="4st",
                beam_p_gev=5000.0,
                pdg=13,
                n_events=80,
                rng_seed=8105,
                wall_total_s=2400.0,  # 40 min > 35 min
                layer_overlaps=1,
            )
            rc_fail = stage15_main(
                [
                    "--mode", "canary",
                    "--results-root", str(root),
                    "--canary-dir", str(canary_dir),
                    "--crlb-grid-json", str(grid_path),
                    "--output-dir", str(out_dir),
                    "--n-boot", "100",
                    "--workers", "1",
                    "--skip-crlb-run",
                    "--fail-on-gate",
                ]
            )
            self.assertEqual(rc_fail, 1)
            rep_f = json.loads((out_dir / "canary_gate_report.json").read_text())
            self.assertFalse(rep_f["gates"]["G-B0"]["passed"])
            self.assertFalse(rep_f["gates"]["G-B0"]["checks"]["walltime_5tev_lt_35min"])
            self.assertFalse(rep_f["gates"]["G-B0"]["checks"]["zero_layer_overlaps"])

    def test_full_mode_end_to_end_all_14_energies_schema_and_gates(self) -> None:
        with tempfile.TemporaryDirectory(prefix="s15_full_") as tmp:
            root = Path(tmp)
            b1_dir = root / "shards" / "scan3st"
            b2_dir = root / "shards" / "scan4st"
            mc24_dir = root / "mc24_val" / "shards"
            out_dir = root / "analysis"

            # Synthetic 14-energy S15-B1 (14 shards) & S15-B2 (14 shards)
            for idx, p in enumerate(ENERGIES_14PT_GEV):
                _write_synthetic_s15_gun_shard(
                    b1_dir / f"s15_3st_p{int(p):04d}",
                    shard_id=f"s15_3st_p{int(p):04d}",
                    shard_hash=3000 + idx,
                    scan_mode="3st",
                    beam_p_gev=p,
                    pdg=-13 if idx % 2 == 0 else 13,
                    n_events=60,
                    rng_seed=9000 + idx,
                    pull_scale=1.03,
                    kappa_scale=1.00,
                )
                _write_synthetic_s15_gun_shard(
                    b2_dir / f"s15_4st_p{int(p):04d}",
                    shard_id=f"s15_4st_p{int(p):04d}",
                    shard_hash=4000 + idx,
                    scan_mode="4st",
                    beam_p_gev=p,
                    pdg=-13 if idx % 2 == 0 else 13,
                    n_events=60,
                    rng_seed=9500 + idx,
                    pull_scale=1.04,
                    kappa_scale=1.00,
                    frac_no_s3_4st=0.25 if p == 10.0 else 0.0,
                )

            # Synthetic MC24 S15-B3 (2 shards x 500 evts per dataset = 2,000 evts total)
            s14_sum_doc, s12_sum_doc = _write_synthetic_mc24_suite(
                mc24_dir, n_shards_per_ds=2, events_per_shard=500, pull_4st_iqr68=1.04
            )
            # Attach realistic Stage 14 per_track_crlb (0.74 deficit) & pull_qop (1.25) baselines
            s14_sum_doc["s13_b1_3st_frozen_arms"] = {
                "rot_3st_fwd__post_refit_ckf1": {
                    "by_energy": {
                        f"{p:.0f}": {
                            "pull_qop": {"iqr68_half": {"value": 1.21}},
                            "res_qop": {"iqr68_half": {"value": _sigma_emp_3st(p), "se": 0.0002}},
                            "kappa_kf": {"mean_per_track_ratio": {"value": 0.99}},
                            "per_track_crlb": {
                                "crlb_2a_acts_qop": {"median_rel": 0.010 * 0.76},
                                "crlb_2a_g4_qop": {"median_rel": 0.010},
                            },
                        }
                        for p in ENERGIES_14PT_GEV
                    }
                }
            }
            s14_sum_doc["s14_b1_4st_fixed_arms"] = {
                "rot_4st_fwd__post_refit_ckf1": {
                    "by_energy": {
                        f"{p:.0f}": {
                            "pull_qop": {"iqr68_half": {"value": 1.29}},
                            "res_qop": {"iqr68_half": {"value": _sigma_emp_4st(p), "se": 0.0002}},
                            "kappa_kf": {"mean_per_track_ratio": {"value": 0.99}},
                            "per_track_crlb": {
                                "crlb_2a_acts_qop": {"median_rel": 0.010 * 0.72},
                                "crlb_2a_g4_qop": {"median_rel": 0.010},
                            },
                        }
                        for p in ENERGIES_14PT_GEV
                    }
                }
            }
            s14_sum_path = root / "stage14_summary.json"
            s12_sum_path = root / "stage12_summary.json"
            s14_sum_path.write_text(json.dumps(s14_sum_doc))
            s12_sum_path.write_text(json.dumps(s12_sum_doc))

            # Synthetic CRLB grids + gzipped 2D G4 raytrace + real-schema ACTS material map (value.material.data + None cells!)
            grid15_path = root / "crlb_grid_stage15.json"
            grid14_path = root / "crlb_grid_stage14.json"
            grid15_path.write_text(json.dumps(_synthetic_crlb_grid_stage15()))
            grid14_path.write_text(json.dumps(_synthetic_crlb_grid_stage14()))

            g4_gz_path = root / "g4_fasernu04_2d_raytrace.json.gz"
            with gzip.open(g4_gz_path, "wt", encoding="utf-8") as fh:
                json.dump(
                    {
                        "schema_version": 2,
                        "grid_2d": {"x_min_mm": -2.0, "x_max_mm": 2.0, "nx": 3, "y_min_mm": -2.0, "y_max_mm": 2.0, "ny": 3, "pitch_mm": 2.0},
                        "blocks_definition": [{"key": "B1_VetoPb", "z_min_mm": -1805.0, "z_max_mm": -1580.0}],
                        "blocks_tx0": {"B1_VetoPb": [18.05] * 9},
                        "axis_z_profile": [{"z_mm": -1694.65, "tx0": 17.81959}],
                        "axis_z_profile_x0": [{"z_mm": -1694.65, "tx0": 17.81959}],
                    },
                    fh,
                )
            acts_mat_path = root / "acts_material.json"
            acts_mat_path.write_text(
                json.dumps(
                    {
                        "Surfaces": {
                            "entries": [
                                {
                                    "volume": 9,
                                    "layer": 2,
                                    "approach": 0,
                                    "sensitive": 1,
                                    "value": {
                                        "material": {
                                            "type": "BinnedSurfaceMaterial",
                                            "data": [
                                                [
                                                    {"material": None, "thickness": 0.0},
                                                    {"material": [5.611801, 182.47, 207.19, 82.0, 5.478e-5], "thickness": 100.0},
                                                ]
                                            ],
                                        }
                                    },
                                }
                            ]
                        }
                    }
                )
            )

            rc = stage15_main(
                [
                    "--mode", "full",
                    "--results-root", str(root),
                    "--stage14-summary", str(s14_sum_path),
                    "--stage12-summary", str(s12_sum_path),
                    "--stage14-crlb-grid-json", str(grid14_path),
                    "--b1-dir", str(b1_dir),
                    "--expected-b1-shards", "14",
                    "--b2-dir", str(b2_dir),
                    "--expected-b2-shards", "14",
                    "--mc24-dir", str(mc24_dir),
                    "--expected-mc24-shards", "4",
                    "--mc24-expected-events-per-ds", "1000",
                    "--crlb-grid-json", str(grid15_path),
                    "--acts-material", str(acts_mat_path),
                    "--g4-raytrace", str(g4_gz_path),
                    "--output-dir", str(out_dir),
                    "--n-boot", "100",
                    "--workers", "1",
                    "--skip-crlb-run",
                    "--fail-on-gate",
                ]
            )
            self.assertEqual(rc, 0)

            summary = json.loads((out_dir / "stage15_summary.json").read_text())
            bc = json.loads((out_dir / "bin_counts.json").read_text())

            # Verify frozen top-level schema (Blueprint §5.1)
            for req_key in (
                "metadata",
                "theory",
                "six_curves",
                "scan3st_s15_b1",
                "scan4st_s15_b2",
                "topology_breakdown_10_60",
                "material_closure_s14_vs_s15",
                "mc24_s15_b3",
                "gates",
            ):
                self.assertIn(req_key, summary, f"Missing top-level key {req_key}")

            self.assertTrue(summary["metadata"]["zero_duplicate_event_keys_verified"])
            self.assertTrue(summary["gates"]["G-B1-3ST"]["passed"])
            self.assertTrue(summary["gates"]["G-B2-4ST"]["passed"])
            self.assertTrue(summary["gates"]["G-B3-MC24"]["passed"])
            self.assertTrue(summary["gates"]["all_passed"])

            # Verify dual selections exist at all 14 energies
            for batch_key, arm_key in (
                ("scan3st_s15_b1", "rot_3st_fwd__post_refit_ckf1"),
                ("scan4st_s15_b2", "rot_4st_fwd__post_refit_ckf1"),
            ):
                for sel in (SELECTION_FULL_STATION, SELECTION_INCLUSIVE):
                    by_e = summary[batch_key]["selections"][sel]["arms"][arm_key]["by_energy"]
                    self.assertEqual(len(by_e), 14)
                    pt10 = by_e["10"]
                    self.assertIsNotNone(pt10["per_track_mix_iqr68"])
                    self.assertIsNotNone(pt10["eta_grid_mix"]["value"])
                    self.assertIsNotNone(pt10["eta_per_track_mix"]["value"])
                    self.assertGreater(pt10["eta_grid_mix"]["value"], 1.05)

            # Verify exact waterfall closure < 1e-12
            for topo in ("3st", "4st"):
                wf = summary["theory"]["waterfalls"][topo]
                self.assertTrue(wf["present"])
                self.assertEqual(len(wf["regimes"]), 3)
                for reg in wf["regimes"].values():
                    for est in ("iqr68_half", "sigma_core", "rms"):
                        self.assertLess(reg["estimators_final"][est]["closure_abs_diff"], 1.0e-12)

            # Verify Stage 14 -> 15 reconciliation exact multiplicative decomposition
            rec_3st_25 = summary["theory"]["stage14_vs_stage15_reconciliation"]["by_topology"]["3st"]["by_energy_10_100"]["25"]
            prod_check = rec_3st_25["voronoi_to_2d_rms_ratio"] * rec_3st_25["rms_to_mix_iqr68_ratio"]
            self.assertLess(abs(prod_check - rec_3st_25["total_s15_mix_over_s14_rms_ratio"]), 1.0e-12)

            # Verify bin_counts completeness & real ACTS `value.material.data` parsing with None cells
            for bk in ("s15_b1_scan3st", "s15_b2_scan4st", "topology_10_60", "mc24_s15_b3", "material_profiles", "curves"):
                self.assertIn(bk, bc)
            self.assertTrue(bc["material_profiles"]["present"])
            self.assertNotIn("acts_s15_error", bc["material_profiles"])
            self.assertEqual(bc["material_profiles"]["acts_s15"]["n_nonzero_surfaces"], 1)
            self.assertAlmostEqual(
                bc["material_profiles"]["acts_s15"]["surfaces"][0]["mean_tx0"],
                100.0 / 5.611801,
                places=4,
            )
            self.assertIn("tx0_at_25_0", bc["material_profiles"]["acts_s15"]["surfaces"][0])
            self.assertIn("tx0_at_0_0", bc["material_profiles"]["acts_s15"]["surfaces"][0])
            self.assertIsNone(bc["material_profiles"]["acts_s15"]["surfaces"][0]["tx0_at_25_0"])
            self.assertIsNone(bc["material_profiles"]["acts_s15"]["surfaces"][0]["tx0_at_0_0"])

            # Verify matched-estimator material_closure_s14_vs_s15.l2a_acts_over_g4 & baseline_selection tag
            l2a_mc = summary["material_closure_s14_vs_s15"]["l2a_acts_over_g4"]
            self.assertEqual(l2a_mc["primary_method"], "per_track_median")
            self.assertAlmostEqual(l2a_mc["4st_pb"]["15"]["s14_L2a_ACTS_over_G4"], 0.72, places=3)
            self.assertAlmostEqual(l2a_mc["4st_pb"]["15"]["s15_L2a_ACTS_over_G4"], 0.94, places=3)
            r50_4st_15 = l2a_mc["by_method"]["inner_bore_r50"]["4st_pb"]["15"]
            self.assertAlmostEqual(r50_4st_15["s14_L2a_ACTS_over_G4"], 0.73, places=3)
            self.assertAlmostEqual(r50_4st_15["s15_L2a_ACTS_over_G4"], 0.94, places=3)
            self.assertIn("caveat", l2a_mc["by_method"]["aperture_rms"])
            self.assertEqual(
                summary["material_closure_s14_vs_s15"]["arm_deltas"]["4st"]["selections"][SELECTION_FULL_STATION]["baseline_selection"],
                SELECTION_INCLUSIVE,
            )

            # Verify targeted FAIL on G-B1-3ST (eta_grid & eta_per_track <= 1.05), G-B2-4ST (4ST >= 3ST at 10 GeV), G-B3-MC24 (pull worse)
            bad_arms_3 = json.loads(json.dumps(summary["scan3st_s15_b1"]["selections"]))
            bad_arms_3[SELECTION_FULL_STATION]["arms"]["rot_3st_fwd__post_refit_ckf1"]["by_energy"]["25"]["eta_grid_mix"]["value"] = 0.99
            bad_arms_3[SELECTION_FULL_STATION]["arms"]["rot_3st_fwd__post_refit_ckf1"]["by_energy"]["25"]["eta_per_track_mix"]["value"] = 0.98
            g1_fail = evaluate_g_b1_3st_gate(
                {"n_shards": 14, "missing_shards": [], "extra_shards": [], "refit_cursor_desyncs": 0, "duplicate_event_keys": 0},
                {k: v["arms"] for k, v in bad_arms_3.items()},
                summary["scan3st_s15_b1"]["paired_ratios"],
                expected_shards=14,
            )
            self.assertFalse(g1_fail["passed"])
            self.assertFalse(g1_fail["checks"]["eta_gt_1p05_all_14_energies"])
            self.assertFalse(g1_fail["checks"]["eta_per_track_gt_1p05_when_present"])

            bad_arms_4 = json.loads(json.dumps(summary["scan4st_s15_b2"]["selections"]))
            bad_arms_4[SELECTION_FULL_STATION]["arms"]["rot_4st_fwd__post_refit_ckf1"]["by_energy"]["10"]["iqr68"]["value"] = 0.050
            g2_fail = evaluate_g_b2_4st_gate(
                {"n_shards": 14, "missing_shards": [], "extra_shards": [], "refit_cursor_desyncs": 0, "duplicate_event_keys": 0},
                {k: v["arms"] for k, v in bad_arms_4.items()},
                summary["scan4st_s15_b2"]["paired_ratios"],
                arms_3st_by_sel={k: v["arms"] for k, v in summary["scan3st_s15_b1"]["selections"].items()},
                expected_shards=14,
            )
            self.assertFalse(g2_fail["passed"])
            self.assertFalse(g2_fail["checks"]["st4_rot_lt_st3_rot_all_14_energies"])

            bad_mc24 = json.loads(json.dumps(summary["mc24_s15_b3"]))
            bad_mc24["comparison_3way"]["100116"]["modes"]["4station_ift_forward"]["pull_qop_closer_to_1_than_s14"] = False
            g3_fail = evaluate_g_b3_mc24_gate(bad_mc24, expected_shards_total=4)
            self.assertFalse(g3_fail["passed"])
            self.assertFalse(g3_fail["checks"]["pull_qop_4st_closer_to_1_than_stage14"])

    def test_in_bore_vs_full_disk_divergence_v1_guard_and_eligible_fb_gate(self) -> None:
        # 1. v1 RMS-only grid must NEVER silently satisfy `aperture_mix_iqr68`
        g_v1 = _synthetic_crlb_grid_stage14()
        self.assertIsNone(s15._extract_grid_subcurve(g_v1, "4st_pb", "aperture_mix_iqr68", "L2b_width", 10.0))
        self.assertIsNotNone(s15._extract_grid_subcurve(g_v1, "4st_pb", "aperture_rms", "L2b_width", 10.0))

        # 2. Explicit 10 GeV divergence between `aperture_in_bore_mix_iqr68` (0.0111) and `aperture_mix_iqr68` (0.0101)
        g_div = _synthetic_crlb_grid_stage15()
        g_div["4st_pb"]["aperture_in_bore_mix_iqr68"]["L2b_width"][0] = 0.0111
        g_div["4st_pb"]["aperture_mix_iqr68"]["L2b_width"][0] = 0.0101
        g_div["4st_pb"]["aperture_in_bore_mix_iqr68"]["L2a_ACTS"][0] = 0.0105
        g_div["4st_pb"]["aperture_mix_iqr68"]["L2a_ACTS"][0] = 0.0070

        theory = s15.build_theory_and_reconciliation(g_div, crlb_grid_s14=g_v1)
        six = s15.build_six_curve_summary_stage15(
            arms_3st_by_sel={SELECTION_FULL_STATION: {}, SELECTION_INCLUSIVE: {}},
            arms_4st_by_sel={SELECTION_FULL_STATION: {}, SELECTION_INCLUSIVE: {}},
            paired_3st_by_sel={SELECTION_FULL_STATION: {}, SELECTION_INCLUSIVE: {}},
            paired_4st_by_sel={SELECTION_FULL_STATION: {}, SELECTION_INCLUSIVE: {}},
            theory=theory,
        )
        c4 = six["curves"]["4st_crlb_l2b_width_mix_iqr68"]
        self.assertEqual(c4["grid_source"], "aperture_in_bore_mix_iqr68")
        self.assertAlmostEqual(c4["by_energy"]["10"]["L2b_width_mix_iqr68"], 0.0111, places=8)
        self.assertAlmostEqual(c4["by_energy"]["10"]["L2b_width_in_bore_mix_iqr68"], 0.0111, places=8)
        self.assertAlmostEqual(c4["by_energy"]["10"]["L2b_width_full_disk_mix_iqr68"], 0.0101, places=8)
        self.assertAlmostEqual(c4["dense_L2b_width_mix_iqr68"][0], 0.0111, places=8)
        self.assertAlmostEqual(c4["dense_L2b_width_full_disk_mix_iqr68"][0], 0.0101, places=8)

        # 3. G-B0 catches an eligible (`n_meas >= 12`) refit fallback on a non-good95 track OR `rot_4st_bwd`
        arms_3_fake = {
            SELECTION_FULL_STATION: {"rot_3st_fwd__post_refit_ckf1": {"by_energy": {"10": {"iqr68": {"value": 0.014}, "pull_iqr68": {"value": 1.03}, "kappa_kf_summary": {"mean": {"value": 1.0}}}}}},
            SELECTION_INCLUSIVE: {"rot_3st_fwd__post_refit_ckf1": {"by_energy": {"10": {"n_refit_fallback": 0, "n_refit_fallback_all_tracks": 5, "n_refit_fallback_eligible": 0}}}},
        }
        arms_4_fake = {
            SELECTION_FULL_STATION: {"rot_4st_fwd__post_refit_ckf1": {"by_energy": {"10": {"iqr68": {"value": 0.013}, "pull_iqr68": {"value": 1.03}, "kappa_kf_summary": {"mean": {"value": 1.0}}}}}},
            SELECTION_INCLUSIVE: {
                "rot_4st_fwd__post_refit_ckf1": {"by_energy": {"10": {"n_refit_fallback": 0, "n_refit_fallback_all_tracks": 12, "n_refit_fallback_eligible": 0}}},
                "rot_4st_bwd__post_refit_ckf1": {"by_energy": {"10": {"n_refit_fallback": 0, "n_refit_fallback_all_tracks": 1, "n_refit_fallback_eligible": 1}}},
            },
        }
        b3_meta = {"n_shards": 4, "refit_cursor_desyncs": 0, "duplicate_event_keys": 0, "layer_overlaps": 0, "layer_overlaps_reported_shards": 0, "walltimes_by_shard": []}
        b4_meta = {"n_shards": 6, "refit_cursor_desyncs": 0, "duplicate_event_keys": 0, "layer_overlaps": 0, "layer_overlaps_reported_shards": 0, "walltimes_by_shard": [{"beam_p_GeV": 5000.0, "wall_total_min": 20.0}]}
        gb0_fb = evaluate_g_b0_canary_gate(b3_meta, b4_meta, arms_3_fake, arms_4_fake, allow_partial=True)
        self.assertFalse(gb0_fb["checks"]["zero_rot_refit_fallbacks"])
        self.assertEqual(gb0_fb["total_rot_fb_eligible"], 1)
        self.assertEqual(gb0_fb["total_rot_fb_good95"], 0)
        self.assertEqual(gb0_fb["total_rot_fb_all_tracks"], 18)
        self.assertEqual(gb0_fb["layer_overlaps_reported_shards"], 0)

    def test_crlb_engine_subprocess_cli_flags(self) -> None:
        with tempfile.TemporaryDirectory(prefix="s15_crlb_cli_") as tmp:
            root = Path(tmp)
            out_grid = root / "grid.json"
            captured_cmds: list[list[str]] = []

            def _fake_run(cmd, check=True, env=None, **kwargs):
                captured_cmds.append(list(cmd))
                if "--mode" in cmd and cmd[cmd.index("--mode") + 1] == "grid":
                    out_p = Path(cmd[cmd.index("--output") + 1])
                    out_p.write_text(json.dumps(_synthetic_crlb_grid_stage15()))
                elif "--mode" in cmd and cmd[cmd.index("--mode") + 1] == "per-track":
                    out_r = Path(cmd[cmd.index("--output-root") + 1])
                    with uproot.recreate(out_r) as rf:
                        rf.mktree(
                            "tracks_s13",
                            {
                                "crlb_2a_acts_qop": np.array([1.0e-4, 1.1e-4]),
                                "crlb_2a_g4_qop": np.array([1.05e-4, 1.15e-4]),
                                "crlb_2b_width_g4_qop": np.array([1.0e-4, 1.1e-4]),
                            },
                        )
                return mock.Mock(returncode=0)

            sig = {
                "sigma_hit_mc_um": 20.0,
                "sigma_w1_um": 22.0,
                "sigma_w2_um": 14.0,
                "sigma_w3p_um": 23.0,
                "frac_w1": 0.72,
                "frac_w2": 0.25,
                "frac_w3p": 0.03,
            }
            with mock.patch("subprocess.run", side_effect=_fake_run), mock.patch.object(
                s15, "_build_crlb_subprocess_env", return_value={}
            ):
                s15._run_stage15_crlb_engine_grid(
                    Path("/bin/stage15_crlb_engine"),
                    Path("/f.root"),
                    Path("/w.json"),
                    Path("/a.json"),
                    Path("/g.json"),
                    sig,
                    out_grid,
                    n_vogel_rays=400,
                    threads=4,
                )
                pt = s15._run_stage15_crlb_engine_per_track_shards(
                    Path("/bin/stage15_crlb_engine"),
                    ["/s0/compact.root"],
                    Path("/f.root"),
                    Path("/w.json"),
                    Path("/a.json"),
                    Path("/g.json"),
                    sig,
                    "test_pt",
                    threads=1,
                )

            self.assertEqual(len(captured_cmds), 2)
            grid_cmd, pt_cmd = captured_cmds
            self.assertIn("--n-vogel-rays", grid_cmd)
            self.assertEqual(grid_cmd[grid_cmd.index("--n-vogel-rays") + 1], "400")
            self.assertIn("--aperture-stat", grid_cmd)
            self.assertEqual(grid_cmd[grid_cmd.index("--aperture-stat") + 1], "mix_iqr68")
            self.assertIn("--eloss-straggling", grid_cmd)
            self.assertIn("--eloss-straggling", pt_cmd)
            self.assertIn("--sigma-by-width", pt_cmd)
            self.assertEqual(pt["crlb_2b_width_g4_qop"].size, 2)

    def test_extract_material_profiles_tx0_at_25_0_rotated_and_unrotated(self) -> None:
        """Verify exact `(25,0)` / `(0,0)` lookup on rotated & unrotated SCT + Trigger + Disc maps."""
        rot_geo = [0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0]

        def _make_cell(tx0: float) -> dict[str, Any]:
            x0_mm = 100.0
            return {
                "material": [x0_mm, 500.0, 28.0, 14.0, 0.001],
                "thickness": float(tx0 * x0_mm),
            }

        def _make_transform(t_f: tuple[float, float, float], rotated: bool) -> dict[str, Any]:
            if rotated:
                return {
                    "rotation": list(rot_geo),
                    "translation": [float(t_f[2]), float(t_f[1]), float(-t_f[0])],
                }
            return {
                "rotation": None,
                "translation": [float(t_f[0]), float(t_f[1]), float(t_f[2])],
            }

        def _build_sct_data() -> list[list[dict[str, Any]]]:
            nx, ny = 60, 120
            x_min, x_max = -122.88, 122.88
            dx = (x_max - x_min) / nx
            row_cells: list[dict[str, Any]] = []
            for ix in range(nx):
                xc = x_min + (ix + 0.5) * dx
                if abs(xc) < 4.5:
                    row_cells.append(_make_cell(0.0102))  # spine at (0, 0)
                elif abs(xc) < 50.5:
                    row_cells.append(_make_cell(0.0073))  # clean Si at (25, 0) -> 3*0.0073 = 0.0219 X0
                else:
                    row_cells.append(_make_cell(0.0400))  # heavy hybrid/frame (>50% of grid -> median 0.040)
            return [list(row_cells) for _ in range(ny)]

        def _build_uniform_2x2(tx0: float) -> list[list[dict[str, Any]]]:
            c = _make_cell(tx0)
            return [[dict(c), dict(c)], [dict(c), dict(c)]]

        def _build_map(rotated: bool) -> dict[str, Any]:
            sct_data = _build_sct_data()
            entries: list[dict[str, Any]] = []
            for lay, z_mm in ((2, 9.3575), (4, 40.8575), (6, 72.3575)):
                entries.append(
                    {
                        "volume": S1_VOLUME_ID,
                        "layer": lay,
                        "approach": 1,
                        "value": {
                            "material": {
                                "type": "BinnedSurfaceMaterial",
                                "binUtility": {
                                    "transform": _make_transform((0.0, 0.0, z_mm), rotated),
                                    "binningdata": [
                                        {"bins": 60, "min": -122.88, "max": 122.88, "value": "binX"},
                                        {"bins": 120, "min": -126.09, "max": 126.09, "value": "binY"},
                                    ],
                                },
                                "data": sct_data,
                            }
                        },
                    }
                )
            # Trigger scintillators: vol=20 (y=+93 ± 100 -> covers y=0) vs vol=23 (y=-103 ± 100 -> misses y=0)
            for vol, y_off, z_mm in ((20, 93.0, -36.65), (23, -103.0, -21.75)):
                entries.append(
                    {
                        "volume": vol,
                        "layer": 2,
                        "sensitive": 1,
                        "value": {
                            "material": {
                                "type": "BinnedSurfaceMaterial",
                                "binUtility": {
                                    "transform": _make_transform((0.0, y_off, z_mm), rotated),
                                    "binningdata": [
                                        {"bins": 2, "min": -200.0, "max": 200.0, "value": "binX"},
                                        {"bins": 2, "min": -100.0, "max": 100.0, "value": "binY"},
                                    ],
                                },
                                "data": _build_uniform_2x2(0.034751),
                            }
                        },
                    }
                )
            # Dipole Disc surfaces: vol=26 (R=100, hits (25,0) & (0,0), misses (80,80)) and vol=16 (R=20, hits (0,0), misses (25,0))
            for vol, r_max, z_mm, tx0 in (
                (26, 100.0, 637.4, 0.003632),
                (16, 20.0, -1565.5, 0.001677),
            ):
                entries.append(
                    {
                        "volume": vol,
                        "layer": 2,
                        "sensitive": 1,
                        "value": {
                            "material": {
                                "type": "BinnedSurfaceMaterial",
                                "binUtility": {
                                    "transform": _make_transform((0.0, 0.0, z_mm), rotated),
                                    "binningdata": [
                                        {"bins": 2, "min": -r_max, "max": r_max, "value": "binX"},
                                        {"bins": 2, "min": -r_max, "max": r_max, "value": "binY"},
                                    ],
                                },
                                "data": _build_uniform_2x2(tx0),
                            }
                        },
                    }
                )
            return {"Surfaces": {"entries": entries}}

        with tempfile.TemporaryDirectory(prefix="s15_mat_tx0_") as tmp:
            root = Path(tmp)
            rot_path = root / "acts_rot.json"
            unrot_path = root / "acts_unrot.json"
            rot_doc = _build_map(rotated=True)
            unrot_doc = _build_map(rotated=False)
            rot_path.write_text(json.dumps(rot_doc), encoding="utf-8")
            unrot_path.write_text(json.dumps(unrot_doc), encoding="utf-8")

            prof_rot = extract_material_profiles_for_bin_counts(None, rot_path)
            prof_unrot = extract_material_profiles_for_bin_counts(None, unrot_path)
            self.assertNotIn("acts_s15_error", prof_rot)
            self.assertNotIn("acts_s15_error", prof_unrot)

            by_key_rot = {(s["volume"], s["layer"]): s for s in prof_rot["acts_s15"]["surfaces"]}
            by_key_unrot = {(s["volume"], s["layer"]): s for s in prof_unrot["acts_s15"]["surfaces"]}
            self.assertEqual(set(by_key_rot.keys()), set(by_key_unrot.keys()))
            self.assertEqual(len(by_key_rot), 7)

            # Rotated vs unrotated parity < 1e-12 on every surface
            for k in by_key_rot:
                self.assertLess(abs(by_key_rot[k]["tx0_at_25_0"] - by_key_unrot[k]["tx0_at_25_0"]), 1.0e-12)
                self.assertLess(abs(by_key_rot[k]["tx0_at_0_0"] - by_key_unrot[k]["tx0_at_0_0"]), 1.0e-12)

            # SCT: median_tx0 ~ 0.040 (hybrid/frame majority) vs tx0_at_25_0 == 0.0073 (station sum 0.0219 X0)
            s1_sum_25 = 0.0
            for lay in (2, 4, 6):
                rec = by_key_rot[(S1_VOLUME_ID, lay)]
                self.assertAlmostEqual(rec["median_tx0"], 0.0400, places=6)
                self.assertAlmostEqual(rec["tx0_at_25_0"], 0.0073, places=6)
                self.assertAlmostEqual(rec["tx0_at_0_0"], 0.0102, places=6)
                s1_sum_25 += rec["tx0_at_25_0"]
            self.assertAlmostEqual(s1_sum_25, 0.0219, places=6)

            # Trigger staggered bounds: vol=20 hits 0.034751, vol=23 returns 0.0
            self.assertAlmostEqual(by_key_rot[(20, 2)]["tx0_at_25_0"], 0.034751, places=6)
            self.assertAlmostEqual(by_key_rot[(20, 2)]["tx0_at_0_0"], 0.034751, places=6)
            self.assertEqual(by_key_rot[(23, 2)]["tx0_at_25_0"], 0.0)
            self.assertEqual(by_key_rot[(23, 2)]["tx0_at_0_0"], 0.0)
            self.assertAlmostEqual(by_key_rot[(23, 2)]["median_tx0"], 0.034751, places=6)

            # Dipole discs: circular hypot(locX, locY) <= maxX check
            self.assertAlmostEqual(by_key_rot[(26, 2)]["tx0_at_25_0"], 0.003632, places=6)
            self.assertAlmostEqual(by_key_rot[(26, 2)]["tx0_at_0_0"], 0.003632, places=6)
            self.assertAlmostEqual(by_key_rot[(16, 2)]["tx0_at_0_0"], 0.001677, places=6)
            self.assertEqual(by_key_rot[(16, 2)]["tx0_at_25_0"], 0.0)

            # Direct circular corner test on vol=26 (R=100): (80, 80) has |x|,|y|<=100 but hypot=113.14 > 100 -> 0.0
            vol26_ent_rot = [e for e in rot_doc["Surfaces"]["entries"] if e["volume"] == 26][0]
            vol26_ent_unrot = [e for e in unrot_doc["Surfaces"]["entries"] if e["volume"] == 26][0]
            self.assertEqual(
                s15._eval_acts_surface_tx0_at_faser_xy(vol26_ent_rot, vol26_ent_rot["value"]["material"], 80.0, 80.0),
                0.0,
            )
            self.assertEqual(
                s15._eval_acts_surface_tx0_at_faser_xy(
                    vol26_ent_unrot, vol26_ent_unrot["value"]["material"], 80.0, 80.0
                ),
                0.0,
            )

    def test_cli_contract_matches_submit_stage15_wrapup(self) -> None:
        wrapup_py = REPO_ROOT / "scripts" / "submit_stage15_wrapup.py"
        self.assertTrue(wrapup_py.is_file(), f"Missing {wrapup_py}")
        src = wrapup_py.read_text(encoding="utf-8")
        m = re.search(r"ANALYZE_CMD=\((.*?)TS1=", src, flags=re.DOTALL)
        self.assertIsNotNone(m, "Could not locate ANALYZE_CMD block in submit_stage15_wrapup.py")
        assert m is not None
        flags = sorted(set(re.findall(r"--[a-z0-9-]+", m.group(1))))
        self.assertGreaterEqual(len(flags), 25)

        parser = build_arg_parser()
        known_opts = set(parser._option_string_actions.keys())
        missing = [f for f in flags if f not in known_opts]
        self.assertEqual(missing, [], f"CLI flags in submit_stage15_wrapup.py missing from stage15_analyze.py: {missing}")


if __name__ == "__main__":
    unittest.main()
