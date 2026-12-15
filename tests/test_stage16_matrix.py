#!/usr/bin/env python3
"""Comprehensive End-to-End Unit Tests for Stage 16 Unified Matrix Analyzer & 36+9 Figure Engine.

Covers:
  1. Exact signed curvature residual `r_{q/p} = q_true * p_ref * (q/p)_fit - 1` for q = +/-1
     with one-sided positive bremsstrahlung tail and negative charge-flip region (`r < -1`).
  2. Exact `IQR68 = (Q_84.1345 - Q_15.8655) / 2` (never `/1.349`) and Dirichlet order-stat
     bootstrap parity against brute-force resampling.
  3. 3-iteration truncated Baker-Cousins Poisson-NLL Gaussian fit recovers known `sigma_true`
     to `< 3%` even under a 15% one-sided positive Bethe-Heitler bremsstrahlung tail, plus
     asymmetric electron core check and `N < 30` null guard.
  4. `mc24_muon` exact refresh join: succeeds on aligned frozen+refresh shards (replacing
     only refreshed build_id), and hard-fails on `event_id` mismatch or `|Delta p_gen| >= 1e-3 MeV`.
  5. Official FORESEE multi-electron `dr_partner_s1_mm > 0.5` isolation with `long_tracks == 2`
     (retaining BOTH primary `e-` and `e+` tracks per event!).
  6. Full end-to-end execution of `analysis/stage16_matrix_analyze.py` +
     `analysis/stage16_matrix_figures.py` across synthetic `private_muon`, `mc24_muon`,
     `private_electron` (with 4ST Veto-Pb canary), and `official_mc24_electron`, asserting
     all 9 figures per dataset, `reconciliation_ok == True`, `max_rel_diff <= 1e-12`,
     `faser_mpl_style_active == True`, and zero `master_4st` contamination.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
import uproot

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis import stage16_matrix_analyze as s16a  # noqa: E402
from analysis import stage16_matrix_figures as s16f  # noqa: E402
from analysis import stage16_unified_gluckstern as s16ug  # noqa: E402


# ---------------------------------------------------------------------------
# Synthetic ROOT Shard Producers Matching Frozen Unit 2 & Unit 3 Schemas
# ---------------------------------------------------------------------------


def _write_synthetic_gun_shard(
    shard_dir: Path,
    *,
    shard_hash: int,
    scan_mode: int,
    beam_p_gev: float,
    species: str,
    n_events_per_sub: int,
    n_subchunks: int,
    rng: np.random.Generator,
    zero_survival_4st_pb: bool = False,
) -> None:
    """Create a synthetic `gun_compact.root` (`tracks_s16`) + exact `summary.json`."""
    shard_dir.mkdir(parents=True, exist_ok=True)

    if scan_mode == 3:
        arm_specs = [
            (0, "rot_3st_fwd", True, False, 0.025, 0.002),
            (1, "rot_3st_bwd", True, True, 0.026, 0.002),
            (4, "unrot_3st_fwd", False, False, 0.032, 0.010),
            (9, "unrot_3st_bwd", False, True, 0.033, 0.010),
            (10, "master_3st_fwd", False, False, 0.031, 0.009),
            (11, "master_3st_bwd", False, True, 0.032, 0.009),
        ]
    else:
        arm_specs = [
            (5, "rot_4st_fwd", True, False, 0.014, 0.001),
            (6, "rot_4st_bwd", True, True, 0.015, 0.001),
            (8, "unrot_4st_fwd", False, False, 0.020, 0.005),
            (12, "unrot_4st_bwd", False, True, 0.021, 0.005),
        ]

    # Scale resolution realistically with momentum so plots span multiple decades cleanly
    p_scale = math.sqrt((2.5e-4 * beam_p_gev) ** 2 + 0.012 ** 2) / 0.03
    if species == "electron":
        p_scale *= 1.15

    cols: dict[str, list[Any]] = {k: [] for k in s16a.GUN_TRACK_BRANCHES}
    per_arm_stage: dict[str, dict[str, Any]] = {}

    for aid, aname, f_rot, is_bwd, base_sig, base_flip in arm_specs:
        for stg in (0, 1):
            n_full_g95 = 0
            n_misid = 0
            sig = base_sig * p_scale * (1.12 if stg == 0 else 1.0)
            p_flip = min(0.25, base_flip * (beam_p_gev / 500.0) ** 1.4)
            if beam_p_gev < 100.0:
                p_flip = 0.0

            for sc in range(n_subchunks):
                for se in range(n_events_per_sub):
                    q_true = 1 if ((sc * n_events_per_sub + se) % 2 == 0) else -1
                    pdg = (-13 if q_true == 1 else 13) if species == "muon" else (-11 if q_true == 1 else 11)
                    p_truth = float(beam_p_gev)

                    if zero_survival_4st_pb:
                        has_trk = 0
                        is_g95 = 0
                        in0 = in1 = in2 = in3 = 0
                        q_reco = 0
                        qop_fit = float("nan")
                        res_signed = float("nan")
                    else:
                        has_trk = 1
                        is_g95 = 1
                        in0 = 6 if scan_mode == 4 else 0
                        in1 = in2 = in3 = 6

                        # Inject Gaussian core + 12% positive brem tail for electrons
                        r = float(rng.normal(0.0, sig))
                        if species == "electron" and rng.random() < 0.12:
                            r += float(rng.exponential(0.18))
                        if rng.random() < p_flip:
                            # Force explicit charge flip: r < -1
                            r = -2.0 - abs(float(rng.normal(0.0, 0.25)))

                        qop_fit = (r + 1.0) / (float(q_true) * p_truth)
                        q_reco = 1 if qop_fit > 0.0 else -1
                        res_signed = float(q_true) * p_truth * qop_fit - 1.0
                        n_full_g95 += 1
                        if q_reco != q_true:
                            n_misid += 1

                    cols["shard_hash"].append(np.uint64(shard_hash))
                    cols["subchunk_idx"].append(np.int8(sc))
                    cols["source_entry"].append(np.int32(se))
                    cols["event_nr"].append(np.uint32(se))
                    cols["scan_mode"].append(np.int8(scan_mode))
                    cols["beam_p_GeV"].append(np.float32(beam_p_gev))
                    cols["pdg"].append(np.int32(pdg))
                    cols["q_true"].append(np.int8(q_true))
                    cols["p_truth_GeV"].append(np.float64(p_truth))
                    cols["arm_id"].append(np.int16(aid))
                    cols["stage"].append(np.int8(stg))
                    cols["frame_rot"].append(np.int8(1 if f_rot else 0))
                    cols["is_backward"].append(np.int8(1 if is_bwd else 0))
                    cols["has_track"].append(np.uint8(has_trk))
                    cols["refit_ok"].append(np.uint8(has_trk))
                    cols["is_good95"].append(np.uint8(is_g95))
                    cols["n_meas"].append(np.uint16(24 if scan_mode == 4 else 18))
                    cols["ndf"].append(np.uint16(19 if scan_mode == 4 else 13))
                    cols["chi2_ndof"].append(np.float32(1.15))
                    cols["rmax_hit_mm"].append(np.float32(42.0))
                    cols["in_st0"].append(np.uint8(in0))
                    cols["in_st1"].append(np.uint8(in1))
                    cols["in_st2"].append(np.uint8(in2))
                    cols["in_st3"].append(np.uint8(in3))
                    cols["maj_bc_match"].append(np.uint8(has_trk))
                    cols["purity"].append(np.float32(0.95 if has_trk else 0.0))
                    cols["q_reco"].append(np.int8(q_reco))
                    cols["qop_fit"].append(np.float64(qop_fit))
                    cols["res_qop_signed"].append(np.float64(res_signed))

            per_arm_stage[f"{aname}_stage{stg}"] = {
                "arm_name": aname,
                "arm_id": aid,
                "stage": stg,
                "n_full_station_good95": n_full_g95,
                "n_misid": n_misid,
            }

    tree_dict = {
        "shard_hash": np.asarray(cols["shard_hash"], dtype=np.uint64),
        "subchunk_idx": np.asarray(cols["subchunk_idx"], dtype=np.int8),
        "source_entry": np.asarray(cols["source_entry"], dtype=np.int32),
        "event_nr": np.asarray(cols["event_nr"], dtype=np.uint32),
        "scan_mode": np.asarray(cols["scan_mode"], dtype=np.int8),
        "beam_p_GeV": np.asarray(cols["beam_p_GeV"], dtype=np.float32),
        "pdg": np.asarray(cols["pdg"], dtype=np.int32),
        "q_true": np.asarray(cols["q_true"], dtype=np.int8),
        "p_truth_GeV": np.asarray(cols["p_truth_GeV"], dtype=np.float64),
        "arm_id": np.asarray(cols["arm_id"], dtype=np.int16),
        "stage": np.asarray(cols["stage"], dtype=np.int8),
        "frame_rot": np.asarray(cols["frame_rot"], dtype=np.int8),
        "is_backward": np.asarray(cols["is_backward"], dtype=np.int8),
        "has_track": np.asarray(cols["has_track"], dtype=np.uint8),
        "refit_ok": np.asarray(cols["refit_ok"], dtype=np.uint8),
        "is_good95": np.asarray(cols["is_good95"], dtype=np.uint8),
        "n_meas": np.asarray(cols["n_meas"], dtype=np.uint16),
        "ndf": np.asarray(cols["ndf"], dtype=np.uint16),
        "chi2_ndof": np.asarray(cols["chi2_ndof"], dtype=np.float32),
        "rmax_hit_mm": np.asarray(cols["rmax_hit_mm"], dtype=np.float32),
        "in_st0": np.asarray(cols["in_st0"], dtype=np.uint8),
        "in_st1": np.asarray(cols["in_st1"], dtype=np.uint8),
        "in_st2": np.asarray(cols["in_st2"], dtype=np.uint8),
        "in_st3": np.asarray(cols["in_st3"], dtype=np.uint8),
        "maj_bc_match": np.asarray(cols["maj_bc_match"], dtype=np.uint8),
        "purity": np.asarray(cols["purity"], dtype=np.float32),
        "q_reco": np.asarray(cols["q_reco"], dtype=np.int8),
        "qop_fit": np.asarray(cols["qop_fit"], dtype=np.float64),
        "res_qop_signed": np.asarray(cols["res_qop_signed"], dtype=np.float64),
    }

    with uproot.recreate(shard_dir / "gun_compact.root") as rf:
        rf["tracks_s16"] = tree_dict

    summary = {
        "status": "ok",
        "n_events": n_events_per_sub * n_subchunks,
        "n_subchunks": n_subchunks,
        "per_arm_stage": per_arm_stage,
        "cpu_efficiency_pct": 93.5,
        "wall_s": 12.0,
        "max_rss_mb": 1400.0,
    }
    (shard_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def _write_synthetic_mc24_mu_shard(
    shard_dir: Path,
    *,
    dataset_id: int,
    file_id: int,
    skip: int,
    n_events: int,
    builds: tuple[int, ...],
    rng: np.random.Generator,
    p_gen_override: np.ndarray | None = None,
    event_id_override: np.ndarray | None = None,
    unrot_sigma_scale: float = 1.0,
    rot_sigma_scale: float = 1.0,
    col_ids: tuple[int, ...] = (0, 1, 2, 3),
    include_z_branches: bool = False,
    merge_fwd_frac: float = 0.65,
) -> tuple[np.ndarray, np.ndarray]:
    """Create a synthetic MC24 muon `compact.root` (`mc24_events` + `mc24_tracks`) + `summary.json`."""
    shard_dir.mkdir(parents=True, exist_ok=True)

    source_entry = np.arange(skip, skip + n_events, dtype=np.int32)
    event_id = (
        np.asarray(event_id_override, dtype=np.int32)
        if event_id_override is not None
        else (100000 + source_entry).astype(np.int32)
    )
    q_true = np.where((source_entry % 2) == 0, 1, -1).astype(np.int8)
    primary_pdg = np.where(q_true == 1, -13, 13).astype(np.int32)
    primary_bc = np.full(n_events, 10001, dtype=np.int32)
    if p_gen_override is not None:
        p_gen = np.asarray(p_gen_override, dtype=np.float32)
    else:
        # Spread across low, mid, and high momentum bins
        p_choices = np.array([18.0, 70.0, 260.0, 850.0, 1450.0, 2200.0, 3800.0], dtype=np.float32)
        p_gen = p_choices[source_entry % p_choices.size]

    ev_dict = {
        "dataset_id": np.full(n_events, dataset_id, dtype=np.int32),
        "file_id": np.full(n_events, file_id, dtype=np.int32),
        "source_entry": source_entry,
        "event_id": event_id,
        "primary_pdg": primary_pdg,
        "q_true": q_true,
        "primary_barcode": primary_bc,
        "truth_is_fiducial": np.ones(n_events, dtype=np.int8),
        "p_gen_GeV": p_gen,
        "p_st1_GeV": (p_gen * 0.99).astype(np.float32),
        "theta_gen_rad": np.full(n_events, 0.002, dtype=np.float32),
        "theta_st1_rad": np.full(n_events, 0.002, dtype=np.float32),
        "n_clus_0": np.full(n_events, 4, dtype=np.int32),
    }

    tr_branch_names = list(s16a.MC24_TRACK_BRANCHES) + (["z0_mm", "z1_mm"] if include_z_branches else [])
    tr_lists: dict[str, list[Any]] = {k: [] for k in tr_branch_names}
    streams_summary: dict[str, dict[str, Any]] = {}

    for b_id in builds:
        for c_id in col_ids:
            if b_id == 0 and c_id == 5:
                # official_master merge runs --noIFT (3st_merge only, col_id=4)
                continue
            is_4st = c_id in (2, 3, 5)
            is_merge = c_id in (4, 5)
            is_fwd_default = c_id in (1, 3)
            n_prl_good = 0
            n_prl_flip = 0
            n_prl_4_good = 0
            n_prl_4_flip = 0
            n_trk_tot = 0

            for ev_i in range(n_events):
                pg = float(p_gen[ev_i])
                qt = int(q_true[ev_i])
                base_sig = (0.015 if is_4st else 0.032) * (math.sqrt((2.5e-4 * pg) ** 2 + 0.015 ** 2) / 0.03)
                if b_id == 1:
                    base_sig *= 1.15 * unrot_sigma_scale
                elif b_id == 2:
                    base_sig *= rot_sigma_scale
                elif b_id == 0:
                    base_sig *= 1.20
                r = float(rng.normal(0.0, base_sig))
                p_flip = 0.08 if (pg >= 2000.0 and not is_4st and b_id != 2) else (0.02 if pg >= 2000.0 else 0.0)
                if rng.random() < p_flip:
                    r = -2.1
                qop = (r + 1.0) / (float(qt) * pg)
                qr = 1 if qop > 0.0 else -1
                p0 = abs(1.0 / qop)
                in0 = 6 if (is_4st and b_id != 0) else 0
                is_fwd_flag = (1 if (float((ev_i * 7 + c_id) % 100) / 100.0) < merge_fwd_frac else 0) if is_merge else (1 if is_fwd_default else 0)

                tr_lists["event_row"].append(np.int32(ev_i))
                tr_lists["source_entry"].append(np.int32(source_entry[ev_i]))
                tr_lists["build_id"].append(np.int8(b_id))
                tr_lists["col_id"].append(np.int8(c_id))
                tr_lists["long_tracks"].append(np.int16(1))
                tr_lists["track_idx"].append(np.int16(0))
                tr_lists["q_reco"].append(np.int8(qr))
                tr_lists["p0_GeV"].append(np.float32(p0))
                tr_lists["px0_GeV"].append(np.float32(p0 * 0.001))
                tr_lists["py0_GeV"].append(np.float32(p0 * 0.001))
                tr_lists["pz0_GeV"].append(np.float32(p0))
                tr_lists["chi2"].append(np.float32(14.0))
                tr_lists["ndof"].append(np.int16(13))
                tr_lists["n_meas"].append(np.int16(24 if in0 > 0 else 18))
                tr_lists["n_layers"].append(np.int16(12 if in0 > 0 else 9))
                tr_lists["in_st0"].append(np.int16(in0))
                tr_lists["in_st1"].append(np.int16(6))
                tr_lists["in_st2"].append(np.int16(6))
                tr_lists["in_st3"].append(np.int16(6))
                tr_lists["r_max_mm"].append(np.float32(45.0))
                tr_lists["x_vetonu_mm"].append(np.float32(12.0))
                tr_lists["y_vetonu_mm"].append(np.float32(-10.0))
                tr_lists["is_forward"].append(np.int8(is_fwd_flag))
                tr_lists["prop_err"].append(np.int8(0))
                tr_lists["track_truth_bc"].append(np.int32(10001))
                tr_lists["track_truth_pdg"].append(np.int32(primary_pdg[ev_i]))
                tr_lists["truth_hit_ratio"].append(np.float32(0.95))
                if include_z_branches:
                    tr_lists["z0_mm"].append(np.float32(-1900.0 if in0 > 0 else 15.0))
                    tr_lists["z1_mm"].append(np.float32(2450.0))

                n_trk_tot += 1
                n_prl_good += 1
                if qr != qt:
                    n_prl_flip += 1
                if in0 > 0:
                    n_prl_4_good += 1
                    if qr != qt:
                        n_prl_4_flip += 1

            skey = f"{s16a.BUILD_ID_TO_NAME[b_id]}_{s16a.COL_ID_TO_NAME[c_id]}"
            streams_summary[skey] = {
                "build_id": b_id,
                "col_id": c_id,
                "n_tracks_total": n_trk_tot,
                "n_prl_good": n_prl_good,
                "n_prl_flip": n_prl_flip,
                "n_prl_full4st_good": n_prl_4_good,
                "n_prl_full4st_flip": n_prl_4_flip,
            }

    float_cols = {
        "p0_GeV",
        "px0_GeV",
        "py0_GeV",
        "pz0_GeV",
        "chi2",
        "r_max_mm",
        "x_vetonu_mm",
        "y_vetonu_mm",
        "truth_hit_ratio",
        "z0_mm",
        "z1_mm",
    }
    tr_dict = {
        k: np.asarray(v, dtype=(np.float32 if k in float_cols else np.int32))
        for k, v in tr_lists.items()
    }
    for k in ("build_id", "col_id", "q_reco", "is_forward", "prop_err"):
        tr_dict[k] = tr_dict[k].astype(np.int8)
    for k in ("long_tracks", "track_idx", "ndof", "n_meas", "n_layers", "in_st0", "in_st1", "in_st2", "in_st3"):
        tr_dict[k] = tr_dict[k].astype(np.int16)

    with uproot.recreate(shard_dir / "compact.root") as rf:
        rf["mc24_events"] = ev_dict
        rf["mc24_tracks"] = tr_dict

    summary = {
        "status": "ok",
        "dataset_id": dataset_id,
        "file_id": file_id,
        "skip": skip,
        "n_events": n_events,
        "builds": list(builds),
        "streams": streams_summary,
    }
    (shard_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return p_gen, event_id


def _write_synthetic_foresee_e_shard(
    shard_dir: Path,
    *,
    dataset_id: int,
    file_id: int,
    skip: int,
    n_events: int,
    rng: np.random.Generator,
) -> dict[str, int]:
    """Create a synthetic FORESEE `official_e_compact.root` with 2 primary e+/- (`long_tracks==2`)."""
    shard_dir.mkdir(parents=True, exist_ok=True)

    ev_cols: dict[str, list[Any]] = {k: [] for k in s16a.OFFICIAL_E_EVENT_BRANCHES}
    th_cols: dict[str, list[Any]] = {k: [] for k in s16a.OFFICIAL_E_TRUTH_BRANCHES}
    tr_cols: dict[str, list[Any]] = {k: [] for k in s16a.OFFICIAL_E_TRACK_BRANCHES}

    p_bins_sample = np.array([18.0, 75.0, 280.0, 880.0, 1750.0, 3400.0], dtype=np.float32)
    n_prim_tot = 0
    n_prim_dv = 0
    n_prim_iso05 = 0
    n_prim_dr02 = 0

    streams_summary: dict[str, dict[str, Any]] = {}
    for b_id in (0, 1, 2):
        for c_id in (0, 1):
            skey = f"{s16a.BUILD_ID_TO_NAME[b_id]}_{s16a.COL_ID_TO_NAME[c_id]}"
            streams_summary[skey] = {
                "build_id": b_id,
                "col_id": c_id,
                "n_tracks_total": 0,
                "n_events_with_tracks": 0,
                "n_good95_matched": 0,
                "n_good95_flip": 0,
            }

    for ev_i in range(n_events):
        se = skip + ev_i
        # Category cycling:
        #   mod 4 in {0, 1}: in_dv=1, dr_s1=3.5 mm (isolated!)
        #   mod 4 == 2:      in_dv=1, dr_s1=0.3 mm (fails >0.5, passes >0.2!)
        #   mod 4 == 3:      in_dv=0, dr_s1=5.0 mm (outside DV!)
        cat = ev_i % 4
        in_dv = 1 if cat in (0, 1, 2) else 0
        dr_s1 = 3.5 if cat in (0, 1) else (0.3 if cat == 2 else 5.0)
        p_base = float(p_bins_sample[ev_i % p_bins_sample.size])

        ev_cols["dataset_id"].append(np.int32(dataset_id))
        ev_cols["file_id"].append(np.int32(file_id))
        ev_cols["source_entry"].append(np.int32(se))
        ev_cols["event_id"].append(np.int32(500000 + se))
        ev_cols["n_primary_e"].append(np.int8(2))
        ev_cols["pair_in_dv"].append(np.int8(in_dv))
        ev_cols["pair_dr_s1_mm"].append(np.float32(dr_s1))

        # Two primary truth electrons: truth_idx=0 (bc=2, e-, q=-1) and truth_idx=1 (bc=3, e+, q=+1)
        primaries = [(0, 11, -1, 2, p_base), (1, -11, +1, 3, p_base)]
        for tidx, pdg, qt, bc, pg in primaries:
            th_cols["event_row"].append(np.int32(ev_i))
            th_cols["source_entry"].append(np.int32(se))
            th_cols["truth_idx"].append(np.int8(tidx))
            th_cols["pdg"].append(np.int32(pdg))
            th_cols["q_true"].append(np.int8(qt))
            th_cols["barcode"].append(np.int32(bc))
            th_cols["is_fiducial"].append(np.int8(1))
            th_cols["in_dv"].append(np.int8(in_dv))
            th_cols["p_gen_GeV"].append(np.float32(pg))
            th_cols["p_st1_GeV"].append(np.float32(pg * 0.96))
            th_cols["dr_partner_s1_mm"].append(np.float32(dr_s1))
            th_cols["dy_partner_s1_mm"].append(np.float32(dr_s1 * 0.8))
            n_prim_tot += 1
            if in_dv == 1:
                n_prim_dv += 1
                if dr_s1 > 0.5:
                    n_prim_iso05 += 1
                if dr_s1 > 0.2:
                    n_prim_dr02 += 1

        # Two reconstructed tracks per (build_id, col_id), so long_tracks == 2!
        for b_id in (0, 1, 2):
            for c_id in (0, 1):
                skey = f"{s16a.BUILD_ID_TO_NAME[b_id]}_{s16a.COL_ID_TO_NAME[c_id]}"
                streams_summary[skey]["n_events_with_tracks"] += 1
                for tidx, pdg, qt, bc, pg in primaries:
                    sig = 0.030 * (math.sqrt((2.5e-4 * pg) ** 2 + 0.018 ** 2) / 0.03)
                    if b_id == 0:
                        sig *= 1.15
                    elif b_id == 1:
                        sig *= 1.10
                    r = float(rng.normal(0.0, sig))
                    if rng.random() < 0.14:
                        r += float(rng.exponential(0.20))  # positive brem tail for BOTH e+ and e-!
                    if pg >= 1500.0 and rng.random() < (0.04 if b_id == 2 else 0.09):
                        r = -2.2
                    qop = (r + 1.0) / (float(qt) * pg)
                    qr = 1 if qop > 0.0 else -1
                    p0 = abs(1.0 / qop)

                    tr_cols["event_row"].append(np.int32(ev_i))
                    tr_cols["source_entry"].append(np.int32(se))
                    tr_cols["build_id"].append(np.int8(b_id))
                    tr_cols["col_id"].append(np.int8(c_id))
                    tr_cols["long_tracks"].append(np.int16(2))  # CRITICAL: long_tracks == 2!
                    tr_cols["track_idx"].append(np.int16(tidx))
                    tr_cols["q_reco"].append(np.int8(qr))
                    tr_cols["p0_GeV"].append(np.float32(p0))
                    tr_cols["chi2"].append(np.float32(15.0))
                    tr_cols["ndof"].append(np.int16(13))
                    tr_cols["n_meas"].append(np.int16(18))
                    tr_cols["n_layers"].append(np.int16(9))
                    tr_cols["in_st0"].append(np.int16(0))
                    tr_cols["in_st1"].append(np.int16(6))
                    tr_cols["in_st2"].append(np.int16(6))
                    tr_cols["in_st3"].append(np.int16(6))
                    tr_cols["r_max_mm"].append(np.float32(48.0))
                    tr_cols["is_forward"].append(np.int8(1 if c_id == 1 else 0))
                    tr_cols["prop_err"].append(np.int8(0))
                    tr_cols["track_truth_bc"].append(np.int32(bc))
                    tr_cols["track_truth_pdg"].append(np.int32(pdg))
                    tr_cols["truth_hit_ratio"].append(np.float32(0.92))
                    tr_cols["matched_truth_idx"].append(np.int8(tidx))

                    streams_summary[skey]["n_tracks_total"] += 1
                    streams_summary[skey]["n_good95_matched"] += 1
                    if qr != qt:
                        streams_summary[skey]["n_good95_flip"] += 1

    ev_tree = {k: np.asarray(v) for k, v in ev_cols.items()}
    th_tree = {k: np.asarray(v) for k, v in th_cols.items()}
    tr_tree = {k: np.asarray(v) for k, v in tr_cols.items()}

    with uproot.recreate(shard_dir / "official_e_compact.root") as rf:
        rf["official_e_events"] = ev_tree
        rf["official_e_truth"] = th_tree
        rf["official_e_tracks"] = tr_tree

    summary = {
        "status": "ok",
        "mode": "official_e",
        "dataset_id": dataset_id,
        "file_id": file_id,
        "skip": skip,
        "n_events": n_events,
        "n_primary_e_total": n_prim_tot,
        "n_primary_e_in_dv": n_prim_dv,
        "n_primary_e_isolated_05mm": n_prim_iso05,
        "all_streams_aligned": True,
        "streams": streams_summary,
    }
    (shard_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return {
        "n_primary_e_total": n_prim_tot,
        "n_primary_e_in_dv": n_prim_dv,
        "n_primary_e_isolated_05mm": n_prim_iso05,
        "n_primary_e_dr02mm": n_prim_dr02,
    }


def _write_synthetic_mc22_e_shard(
    shard_dir: Path,
    *,
    dataset_id: int = 100020,
    file_id: int = 0,
    skip: int = 0,
    n_events: int = 240,
    rng: np.random.Generator,
) -> dict[str, int]:
    """Create a synthetic MC22 100020 single-electron `official_e_compact.root` + `summary.json`."""
    shard_dir.mkdir(parents=True, exist_ok=True)

    ev_cols: dict[str, list[Any]] = {k: [] for k in s16a.OFFICIAL_E_EVENT_BRANCHES}
    th_cols: dict[str, list[Any]] = {k: [] for k in s16a.OFFICIAL_E_TRUTH_BRANCHES}
    tr_cols: dict[str, list[Any]] = {k: [] for k in s16a.OFFICIAL_E_TRACK_BRANCHES}

    p_bins_sample = np.array([15.0, 45.0, 95.0, 175.0, 320.0, 620.0, 1300.0, 2600.0], dtype=np.float32)
    n_single = 0
    n_mdc4 = 0

    streams_summary: dict[str, dict[str, Any]] = {}
    for b_id in (0, 1, 2):
        for c_id in (0, 1):
            skey = f"{s16a.BUILD_ID_TO_NAME[b_id]}_{s16a.COL_ID_TO_NAME[c_id]}"
            streams_summary[skey] = {
                "build_id": b_id,
                "col_id": c_id,
                "n_tracks_total": 0,
                "n_events_with_tracks": 0,
                "n_good95_matched": 0,
                "n_good95_flip": 0,
            }

    for ev_i in range(n_events):
        se = skip + ev_i
        pg = float(p_bins_sample[ev_i % p_bins_sample.size])
        qt = 1 if (ev_i % 2 == 0) else -1
        pdg = -11 if qt == 1 else 11
        bc = 10001
        lt = 1 if (ev_i % 3 != 0) else 2
        hits_per_st = 6 if (ev_i % 4 != 0) else 3  # 3 fails mdc_4hits_per_st (>=4) while passing good95 (>=12 total via st2/3)
        st1_h = hits_per_st
        st2_h = 6
        st3_h = 6
        if lt == 1:
            n_single += 1
        if st1_h >= 4 and st2_h >= 4 and st3_h >= 4:
            n_mdc4 += 1

        ev_cols["dataset_id"].append(np.int32(dataset_id))
        ev_cols["file_id"].append(np.int32(file_id))
        ev_cols["source_entry"].append(np.int32(se))
        ev_cols["event_id"].append(np.int32(700000 + se))
        ev_cols["n_primary_e"].append(np.int8(1))
        ev_cols["pair_in_dv"].append(np.int8(0))
        ev_cols["pair_dr_s1_mm"].append(np.float32(-1.0))

        th_cols["event_row"].append(np.int32(ev_i))
        th_cols["source_entry"].append(np.int32(se))
        th_cols["truth_idx"].append(np.int8(0))
        th_cols["pdg"].append(np.int32(pdg))
        th_cols["q_true"].append(np.int8(qt))
        th_cols["barcode"].append(np.int32(bc))
        th_cols["is_fiducial"].append(np.int8(1))
        th_cols["in_dv"].append(np.int8(0))
        th_cols["p_gen_GeV"].append(np.float32(pg))
        th_cols["p_st1_GeV"].append(np.float32(pg * 0.95))
        th_cols["dr_partner_s1_mm"].append(np.float32(-1.0))
        th_cols["dy_partner_s1_mm"].append(np.float32(-1.0))

        for b_id in (0, 1, 2):
            for c_id in (0, 1):
                skey = f"{s16a.BUILD_ID_TO_NAME[b_id]}_{s16a.COL_ID_TO_NAME[c_id]}"
                streams_summary[skey]["n_events_with_tracks"] += 1
                sig = 0.030 * (math.sqrt((2.5e-4 * pg) ** 2 + 0.018 ** 2) / 0.03)
                if b_id == 0:
                    sig *= 1.15
                elif b_id == 1:
                    sig *= 1.10
                r = float(rng.normal(0.0, sig))
                if rng.random() < 0.14:
                    r += float(rng.exponential(0.20))
                if pg >= 1200.0 and rng.random() < (0.04 if b_id == 2 else 0.09):
                    r = -2.2
                qop = (r + 1.0) / (float(qt) * pg)
                qr = 1 if qop > 0.0 else -1
                p0 = abs(1.0 / qop)

                tr_cols["event_row"].append(np.int32(ev_i))
                tr_cols["source_entry"].append(np.int32(se))
                tr_cols["build_id"].append(np.int8(b_id))
                tr_cols["col_id"].append(np.int8(c_id))
                tr_cols["long_tracks"].append(np.int16(lt))
                tr_cols["track_idx"].append(np.int16(0))
                tr_cols["q_reco"].append(np.int8(qr))
                tr_cols["p0_GeV"].append(np.float32(p0))
                tr_cols["chi2"].append(np.float32(14.5))
                tr_cols["ndof"].append(np.int16(13))
                tr_cols["n_meas"].append(np.int16(st1_h + st2_h + st3_h))
                tr_cols["n_layers"].append(np.int16(8 if st1_h == 3 else 9))
                tr_cols["in_st0"].append(np.int16(0))
                tr_cols["in_st1"].append(np.int16(st1_h))
                tr_cols["in_st2"].append(np.int16(st2_h))
                tr_cols["in_st3"].append(np.int16(st3_h))
                tr_cols["r_max_mm"].append(np.float32(45.0))
                tr_cols["is_forward"].append(np.int8(1 if c_id == 1 else 0))
                tr_cols["prop_err"].append(np.int8(0))
                tr_cols["track_truth_bc"].append(np.int32(bc))
                tr_cols["track_truth_pdg"].append(np.int32(pdg))
                tr_cols["truth_hit_ratio"].append(np.float32(0.95))
                tr_cols["matched_truth_idx"].append(np.int8(0))

                streams_summary[skey]["n_tracks_total"] += 1
                streams_summary[skey]["n_good95_matched"] += 1
                if qr != qt:
                    streams_summary[skey]["n_good95_flip"] += 1

    with uproot.recreate(shard_dir / "official_e_compact.root") as rf:
        rf["official_e_events"] = {k: np.asarray(v) for k, v in ev_cols.items()}
        rf["official_e_truth"] = {k: np.asarray(v) for k, v in th_cols.items()}
        rf["official_e_tracks"] = {k: np.asarray(v) for k, v in tr_cols.items()}

    summary = {
        "status": "ok",
        "mode": "official_e",
        "dataset_id": dataset_id,
        "file_id": file_id,
        "skip": skip,
        "n_events": n_events,
        "n_primary_e_total": n_events,
        "all_streams_aligned": True,
        "streams": streams_summary,
    }
    (shard_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return {"n_total": n_events, "n_single": n_single, "n_mdc4": n_mdc4}


# ---------------------------------------------------------------------------
# Test Cases
# ---------------------------------------------------------------------------


class TestStage16MatrixEstimatorsAndPipeline(unittest.TestCase):
    def test_signed_residual_parity_and_invalid_counting(self) -> None:
        """r_{q/p} = q_true * p_ref * (q/p)_fit - 1 sends brem positive & flip < -1 for BOTH q=+/-1."""
        q_true = np.array([+1, -1, +1, -1, +1, -1], dtype=np.int8)
        p_ref = np.array([100.0, 100.0, 200.0, 200.0, 100.0, 100.0], dtype=np.float64)
        # 0,1: 30% brem loss -> p_reco = 70 GeV, same sign
        # 2,3: charge flip -> p_reco = 250 GeV, opposite sign
        # 4: zero qop_fit (invalid), 5: NaN qop_fit (invalid)
        qop_fit = np.array([+1.0 / 70.0, -1.0 / 70.0, -1.0 / 250.0, +1.0 / 250.0, 0.0, np.nan], dtype=np.float64)

        res, fin = s16a.compute_signed_qop_residual_from_qop(q_true, p_ref, qop_fit)
        self.assertEqual(int(np.sum(fin)), 4)
        self.assertFalse(bool(fin[4]))
        self.assertFalse(bool(fin[5]))

        # Both e+ and e- bremsstrahlung energy loss are identically POSITIVE!
        expected_brem = 100.0 / 70.0 - 1.0
        self.assertAlmostEqual(float(res[0]), expected_brem, places=12)
        self.assertAlmostEqual(float(res[1]), expected_brem, places=12)
        self.assertGreater(float(res[0]), 0.0)
        self.assertGreater(float(res[1]), 0.0)

        # Both q=+1 and q=-1 charge flips are identically < -1!
        expected_flip = -200.0 / 250.0 - 1.0
        self.assertAlmostEqual(float(res[2]), expected_flip, places=12)
        self.assertAlmostEqual(float(res[3]), expected_flip, places=12)
        self.assertLess(float(res[2]), -1.0)
        self.assertLess(float(res[3]), -1.0)

        # Also check q_reco / p0_GeV helper gives bit-identical values
        q_reco = np.array([+1, -1, -1, +1, 0, +1], dtype=np.int8)
        p0 = np.array([70.0, 70.0, 250.0, 250.0, 100.0, np.nan], dtype=np.float64)
        res2, fin2 = s16a.compute_signed_qop_residual_from_qp(q_true, p_ref, q_reco, p0)
        self.assertTrue(np.array_equal(fin, fin2))
        self.assertTrue(np.allclose(res[fin], res2[fin2], rtol=0.0, atol=1e-14))

    def test_iqr68_definition_and_order_stat_bootstrap_parity(self) -> None:
        """IQR68 = (Q84.1345 - Q15.8655)/2 (NEVER /1.349!) and exact bootstrap parity."""
        rng = np.random.default_rng(12345)
        sigma_true = 0.05
        r = rng.normal(0.0, sigma_true, size=2000)

        stats = s16a.compute_iqr68_stats(r, n_boot=2000, rng=np.random.default_rng(99))
        q_lo, q_hi = np.quantile(r, [0.15865525393145707, 0.8413447460685429])
        expected = 0.5 * float(q_hi - q_lo)
        self.assertAlmostEqual(stats["val"], expected, places=12)
        self.assertAlmostEqual(stats["val"], sigma_true, delta=0.004)
        self.assertLess(stats["ci_lo"], stats["val"])
        self.assertGreater(stats["ci_hi"], stats["val"])

        # Compare exact Dirichlet order-stat bootstrap width against brute-force resampling
        rng_bf = np.random.default_rng(77)
        idx = rng_bf.integers(0, r.size, size=(800, r.size))
        q_bf = np.quantile(r[idx], [0.15865525393145707, 0.8413447460685429], axis=1)
        iqr_bf = 0.5 * (q_bf[1] - q_bf[0])
        bf_lo, bf_hi = np.quantile(iqr_bf, [0.025, 0.975])
        w_dir = stats["ci_hi"] - stats["ci_lo"]
        w_bf = float(bf_hi - bf_lo)
        self.assertLess(abs(w_dir - w_bf) / w_bf, 0.15)

    def test_direct_gaussian_fit_recovers_sigma_with_15pct_brem_tail(self) -> None:
        """Truncated Poisson-NLL Gaussian fit recovers sigma_true to < 3% under 15% Bethe-Heitler tail."""
        rng = np.random.default_rng(20260416)
        n = 20000
        sigma_true = 0.040
        core = rng.normal(0.0, sigma_true, size=n)

        # Pure Gaussian unbiasedness check (< 2% rel error)
        g_pure = s16a.fit_truncated_poisson_gaussian(core, include_brem_asym=False, n_boot=200, rng=np.random.default_rng(5))
        self.assertTrue(g_pure["converged"])
        self.assertLess(abs(g_pure["sigma"] - sigma_true) / sigma_true, 0.02)

        # 15% one-sided positive Bethe-Heitler bremsstrahlung radiative tail (energy loss > ~9%)
        is_brem = rng.random(n) < 0.15
        r = core + np.where(is_brem, 0.10 + rng.exponential(0.35, size=n), 0.0)

        iqr = s16a.compute_iqr68_stats(r, n_boot=500, rng=np.random.default_rng(11))
        gfit = s16a.fit_truncated_poisson_gaussian(
            r, include_brem_asym=True, n_boot=500, rng=np.random.default_rng(22)
        )

        self.assertTrue(gfit["converged"])
        self.assertIsNotNone(gfit["sigma"])
        self.assertIsNotNone(gfit["brem_asym_sigma"])
        rel_err = abs(gfit["sigma"] - sigma_true) / sigma_true
        self.assertLess(rel_err, 0.03, f"Expected <3% error on Gaussian core sigma, got {rel_err:.4%}")
        self.assertLess(abs(gfit["brem_asym_sigma"] - sigma_true) / sigma_true, 0.03)
        # Positive tail widens IQR68 relative to core Gaussian sigma
        self.assertGreater(iqr["val"], sigma_true * 1.08)
        self.assertLess(gfit["sigma_ci_lo"], gfit["sigma"])
        self.assertGreater(gfit["sigma_ci_hi"], gfit["sigma"])
        self.assertGreater(gfit["core_frac"], 0.70)
        self.assertLess(gfit["core_frac"], 0.95)

        # Require n_finite_qop >= 30 (null otherwise)
        small = s16a.fit_truncated_poisson_gaussian(r[:25], include_brem_asym=True, n_boot=50)
        self.assertIsNone(small["sigma"])
        self.assertFalse(small["converged"])

    def test_mc24_muon_refresh_join_alignment_and_mismatch_guards(self) -> None:
        """mc24_muon refresh join succeeds when aligned and catches event_id / p_gen mismatches."""
        rng = np.random.default_rng(31415)
        with tempfile.TemporaryDirectory(prefix="s16_mc24_join_") as tmp:
            root = Path(tmp)
            frozen_dir = root / "frozen" / "shard_00"
            refresh_ok = root / "refresh_ok" / "shard_00"
            refresh_bad_ev = root / "refresh_bad_ev" / "shard_00"
            refresh_bad_p = root / "refresh_bad_p" / "shard_00"

            p_gen, ev_id = _write_synthetic_mc24_mu_shard(
                frozen_dir,
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=350,
                builds=(0, 1, 2),
                rng=rng,
                unrot_sigma_scale=2.5,  # deliberately inflated unrot in frozen
            )
            # Aligned refresh of ONLY build_id=1 (s16_unrot) with fixed resolution!
            _write_synthetic_mc24_mu_shard(
                refresh_ok,
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=350,
                builds=(1,),
                rng=rng,
                p_gen_override=p_gen,
                event_id_override=ev_id,
                unrot_sigma_scale=1.0,
            )

            res_frozen_only = s16a._analyze_mc24_muon(
                frozen_dir=root / "frozen",
                refresh_dir=None,
                workers=1,
                n_boot_iqr=100,
                n_boot_gauss=50,
                seed=1,
            )
            res_joined = s16a._analyze_mc24_muon(
                frozen_dir=root / "frozen",
                refresh_dir=root / "refresh_ok",
                workers=1,
                n_boot_iqr=100,
                n_boot_gauss=50,
                seed=1,
            )
            self.assertEqual(res_joined["metadata"]["refreshed_builds"], [1])
            self.assertNotIn("master_4st", res_joined["curves"])
            self.assertEqual(
                set(res_joined["curves"].keys()),
                {"master_3st", "s16_unrot_3st", "s16_rot_3st", "s16_unrot_4st", "s16_rot_4st"},
            )
            # Verify master_3st & s16_rot_4st stayed identical while s16_unrot_4st improved!
            m_f = res_frozen_only["curves"]["master_3st"]["by_direction"]["bwd"]["by_selection"]["prl2412_matched"]["points"]
            m_j = res_joined["curves"]["master_3st"]["by_direction"]["bwd"]["by_selection"]["prl2412_matched"]["points"]
            u_f = res_frozen_only["curves"]["s16_unrot_4st"]["by_direction"]["bwd"]["by_selection"]["prl2412_matched"]["points"]
            u_j = res_joined["curves"]["s16_unrot_4st"]["by_direction"]["bwd"]["by_selection"]["prl2412_matched"]["points"]
            self.assertAlmostEqual(m_f[0]["iqr68"]["val"], m_j[0]["iqr68"]["val"], places=12)
            self.assertLess(u_j[0]["iqr68"]["val"], u_f[0]["iqr68"]["val"] * 0.65)

            # Mismatched event_id must fail hard!
            bad_ev = ev_id.copy()
            bad_ev[10] += 999
            _write_synthetic_mc24_mu_shard(
                refresh_bad_ev,
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=350,
                builds=(1,),
                rng=rng,
                p_gen_override=p_gen,
                event_id_override=bad_ev,
            )
            with self.assertRaisesRegex(RuntimeError, "event_id mismatch"):
                s16a._analyze_mc24_muon(
                    frozen_dir=root / "frozen",
                    refresh_dir=root / "refresh_bad_ev",
                    workers=1,
                    n_boot_iqr=50,
                    n_boot_gauss=50,
                    seed=1,
                )

            # |Delta p_gen| = 0.05 MeV (>= 1e-3 MeV) at p_gen[0]=18 GeV (float32 ULP ~ 1.9e-6 GeV) must fail hard!
            bad_p = p_gen.copy()
            bad_p[0] = np.float32(float(bad_p[0]) + 5.0e-5)  # +0.05 MeV (exact in float32 at 18 GeV)
            _write_synthetic_mc24_mu_shard(
                refresh_bad_p,
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=350,
                builds=(1,),
                rng=rng,
                p_gen_override=bad_p,
                event_id_override=ev_id,
            )
            with self.assertRaisesRegex(RuntimeError, "Delta p_gen"):
                s16a._analyze_mc24_muon(
                    frozen_dir=root / "frozen",
                    refresh_dir=root / "refresh_bad_p",
                    workers=1,
                    n_boot_iqr=50,
                    n_boot_gauss=50,
                    seed=1,
                )

    def test_foresee_multi_electron_isolation_with_long_tracks_eq_2(self) -> None:
        """FORESEE dr_partner_s1_mm > 0.5 isolation retains BOTH primary e- & e+ with long_tracks==2."""
        rng = np.random.default_rng(888)
        with tempfile.TemporaryDirectory(prefix="s16_foresee_") as tmp:
            sdir = Path(tmp) / "mc24_e" / "shard_110038_f00"
            counts = _write_synthetic_foresee_e_shard(
                sdir,
                dataset_id=110038,
                file_id=0,
                skip=0,
                n_events=240,
                rng=rng,
            )
            summary = s16a._analyze_official_electron(
                dataset_id="official_mc24_electron",
                shards_dir=Path(tmp) / "mc24_e",
                canary_4st_dir=None,
                workers=1,
                n_boot_iqr=100,
                n_boot_gauss=50,
                seed=7,
            )
            self.assertFalse(summary["has_4st_empirical"])
            bwd_sels = summary["curves"]["s16_rot_3st"]["by_direction"]["bwd"]["by_selection"]
            n_iso05 = sum(p["n_selected"] for p in bwd_sels["dv_isolated_good95_matched"]["points"])
            n_dr02 = sum(p["n_selected"] for p in bwd_sels["dr_02mm"]["points"])
            n_dvinc = sum(p["n_selected"] for p in bwd_sels["dv_inclusive"]["points"])

            # 240 events x 2 primary e+/- = 480; 2/4 are iso05 (240), 3/4 are dr02 & dv_inc (360)
            self.assertEqual(n_iso05, counts["n_primary_e_isolated_05mm"])
            self.assertEqual(n_iso05, 240)
            self.assertEqual(n_dr02, 360)
            self.assertEqual(n_dvinc, 360)
            # Both positive and negative electrons matched per event!
            tot_pos = sum(p["charge_misid"]["n_pos"] for p in bwd_sels["dv_isolated_good95_matched"]["points"])
            tot_neg = sum(p["charge_misid"]["n_neg"] for p in bwd_sels["dv_isolated_good95_matched"]["points"])
            self.assertEqual(tot_pos, 120)
            self.assertEqual(tot_neg, 120)

    def test_full_e2e_4datasets_analyze_and_36_figures_reconciliation(self) -> None:
        """Full E2E: synthetic private_muon + mc24_muon + private_electron(+4ST Pb canary) + official_mc24_electron."""
        rng = np.random.default_rng(20260416)
        with tempfile.TemporaryDirectory(prefix="s16_e2e_") as tmp:
            root = Path(tmp)
            mu_3st = root / "gun_mu_3st"
            mu_4st = root / "gun_mu_4st"
            e_3st = root / "gun_e_3st"
            e_4st_can = root / "gun_e_4st_canary"
            mc24_frz = root / "mc24_mu_frozen"
            mc24_ref = root / "mc24_mu_refresh"
            mc24_e = root / "mc24_e"
            out_ana = root / "analysis"
            out_fig = root / "figures"

            # 1. Private gun muons (3ST + 4ST across 4 representative energies: 25, 100, 1000, 3500 GeV)
            for idx, p_val in enumerate((25.0, 100.0, 1000.0, 3500.0)):
                _write_synthetic_gun_shard(
                    mu_3st / f"shard_p{int(p_val)}",
                    shard_hash=1000 + idx,
                    scan_mode=3,
                    beam_p_gev=p_val,
                    species="muon",
                    n_events_per_sub=40,
                    n_subchunks=2,
                    rng=rng,
                )
                _write_synthetic_gun_shard(
                    mu_4st / f"shard_p{int(p_val)}",
                    shard_hash=2000 + idx,
                    scan_mode=4,
                    beam_p_gev=p_val,
                    species="muon",
                    n_events_per_sub=40,
                    n_subchunks=2,
                    rng=rng,
                )
                _write_synthetic_gun_shard(
                    e_3st / f"shard_p{int(p_val)}",
                    shard_hash=3000 + idx,
                    scan_mode=3,
                    beam_p_gev=p_val,
                    species="electron",
                    n_events_per_sub=40,
                    n_subchunks=2,
                    rng=rng,
                )

            # 2. Private 4ST electron Veto-Pb absorption canary (0 surviving full-4ST tracks!)
            #    Also include a surviving 4ST muon shard inside the same canary dir to verify
            #    strict `abs(pdg) == 11 & scan_mode == 4` filtering prevents muon contamination!
            for idx, p_val in enumerate((10.0, 100.0, 1000.0, 3500.0)):
                _write_synthetic_gun_shard(
                    e_4st_can / f"canary_p{int(p_val)}",
                    shard_hash=4000 + idx,
                    scan_mode=4,
                    beam_p_gev=p_val,
                    species="electron",
                    n_events_per_sub=30,
                    n_subchunks=2,
                    rng=rng,
                    zero_survival_4st_pb=True,
                )
            _write_synthetic_gun_shard(
                e_4st_can / "canary_4st_mu_contaminant",
                shard_hash=4999,
                scan_mode=4,
                beam_p_gev=25.0,
                species="muon",
                n_events_per_sub=30,
                n_subchunks=2,
                rng=rng,
                zero_survival_4st_pb=False,
            )

            # 3. Official MC24 muons (frozen + aligned refresh)
            p_gen, ev_id = _write_synthetic_mc24_mu_shard(
                mc24_frz / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=420,
                builds=(0, 1, 2),
                rng=rng,
            )
            _write_synthetic_mc24_mu_shard(
                mc24_ref / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=420,
                builds=(1,),
                rng=rng,
                p_gen_override=p_gen,
                event_id_override=ev_id,
            )

            # 4. Official MC24 FORESEE electrons
            _write_synthetic_foresee_e_shard(
                mc24_e / "shard_110038_f00",
                dataset_id=110038,
                file_id=0,
                skip=0,
                n_events=360,
                rng=rng,
            )

            # Run Unified Matrix Analyzer (`--workers 2` exercises ProcessPoolExecutor spawn!)
            rc_ana = s16a.main(
                [
                    "--dataset",
                    "all",
                    "--workers",
                    "2",
                    "--gun-mu-3st-dir",
                    str(mu_3st),
                    "--gun-mu-4st-dir",
                    str(mu_4st),
                    "--gun-e-3st-dir",
                    str(e_3st),
                    "--gun-e-4st-canary-dir",
                    str(e_4st_can),
                    "--mc24-mu-frozen-dir",
                    str(mc24_frz),
                    "--mc24-mu-refresh-dir",
                    str(mc24_ref),
                    "--mc24-e-dir",
                    str(mc24_e),
                    "--out-dir",
                    str(out_ana),
                    "--bootstrap-iqr-reps",
                    "200",
                    "--bootstrap-gauss-reps",
                    "100",
                ]
            )
            self.assertEqual(rc_ana, 0)

            matrix_json = out_ana / "stage16_matrix_summary.json"
            self.assertTrue(matrix_json.is_file())
            matrix = json.loads(matrix_json.read_text(encoding="utf-8"))
            self.assertEqual(
                set(matrix["datasets_present"]),
                {"private_muon", "mc24_muon", "private_electron", "official_mc24_electron"},
            )
            self.assertEqual(matrix["integrity"]["n_duplicate_keys"], 0)
            self.assertEqual(matrix["integrity"]["n_summary_mismatches"], 0)

            # Check private_electron 4ST Pb canary exact UL95
            pe_sum = json.loads(
                (out_ana / "private_electron" / "stage16_dataset_summary.json").read_text(encoding="utf-8")
            )
            self.assertFalse(pe_sum["has_4st_empirical"])
            canary = pe_sum["canary_4st_pb_note"]
            self.assertTrue(canary["present"])
            self.assertEqual(canary["n_events"], 240)
            self.assertEqual(canary["n_surviving_rot_4st"], 0)
            expected_ul95_pct = 100.0 * (1.0 - 0.05 ** (1.0 / 240.0))
            self.assertAlmostEqual(canary["ul95_pct"], expected_ul95_pct, places=8)

            # Run Unified 36+9 Publication Figure Engine via `--summary-json` (exact wrapup CLI, real faser_mpl_style!)
            rc_fig = s16f.main(
                [
                    "--summary-json",
                    str(matrix_json),
                    "--output-dir",
                    str(out_fig),
                ]
            )
            self.assertEqual(rc_fig, 0)

            master_idx = json.loads((out_fig / "matrix_figures_index.json").read_text(encoding="utf-8"))
            self.assertEqual(master_idx["n_datasets"], 4)
            self.assertEqual(master_idx["total_figures"], 36)
            self.assertTrue(master_idx["all_reconciliation_ok"])
            self.assertLessEqual(master_idx["max_rel_diff"], 1.0e-12)
            self.assertTrue(master_idx["faser_mpl_style_active"])

            # Verify every single dataset produced all 9 PNGs + 9 PDFs + 9-page report PDF with relative paths
            self.assertEqual(matrix["out_dir"], ".")
            self.assertEqual(master_idx["output_dir"], ".")
            self.assertEqual(master_idx["matrix_json"], "stage16_matrix_summary.json")
            for ds_id in ("private_muon", "mc24_muon", "private_electron", "official_mc24_electron"):
                self.assertEqual(matrix["dataset_summary_paths"][ds_id], f"{ds_id}/stage16_dataset_summary.json")
                ds_dir = out_fig / ds_id
                fidx = json.loads((ds_dir / "figures_index.json").read_text(encoding="utf-8"))
                self.assertEqual(fidx["n_figures"], 9)
                self.assertEqual(fidx["output_dir"], ds_id)
                self.assertEqual(fidx["report_pdf"], f"stage16_{ds_id}_report.pdf")
                self.assertTrue(fidx["reconciliation_ok"])
                self.assertLessEqual(fidx["max_rel_diff"], 1.0e-12)
                self.assertTrue(fidx["faser_mpl_style_active"])
                self.assertGreater(fidx["total_points_checked"], 0)
                self.assertTrue((ds_dir / f"stage16_{ds_id}_report.pdf").is_file())
                self.assertGreater((ds_dir / f"stage16_{ds_id}_report.pdf").stat().st_size, 5000)
                self.assertTrue((ds_dir / "bin_counts.json").is_file())
                for f_row in fidx["figures"]:
                    self.assertFalse(Path(f_row["png"]).is_absolute())
                    self.assertFalse(Path(f_row["pdf"]).is_absolute())
                    self.assertTrue((ds_dir / f_row["png"]).is_file())
                    self.assertTrue((ds_dir / f_row["pdf"]).is_file())
                    self.assertLessEqual(f_row["max_rel_diff"], 1.0e-12)

    def test_interp_theory_closed_form_misid_accuracy_and_fallback(self) -> None:
        """P1-1: _interp_theory_at_x evaluates exact closed-form delta_th & erfc misid (< 1e-12 across 2-4 TeV)."""
        theory = s16a.build_normalized_theory_payload(p_min_gev=10.0, p_max_gev=5100.0)
        summary = {"theory": theory}
        x_vals = np.array([2000.0, 2250.0, 2500.0, 2750.0, 3000.0, 3500.0, 4000.0], dtype=np.float64)
        exact = s16ug.evaluate_unified_gluckstern(x_vals)

        for topo in ("3st", "4st"):
            got_delta = s16f._interp_theory_at_x(summary, topo, "iqr68", x_vals)
            ref_delta = np.asarray(exact[f"delta_{topo}"], dtype=np.float64)
            rel_delta = np.max(np.abs(got_delta - ref_delta) / np.maximum(np.abs(ref_delta), 1e-30))
            self.assertLess(rel_delta, 1.0e-12)

            got_misid = s16f._interp_theory_at_x(summary, topo, "misid", x_vals)
            ref_misid = np.asarray(exact[f"misid_{topo}"], dtype=np.float64)
            pos = ref_misid > 0.0
            self.assertTrue(np.any(pos))
            rel_misid = np.max(np.abs(got_misid[pos] - ref_misid[pos]) / ref_misid[pos])
            self.assertLess(rel_misid, 1.0e-12, f"{topo} misid closed-form rel err={rel_misid:.3e}")

        # Fallback path when coefficients are absent: log-log delta_rel interpolation + 0.5 * erfc(...)
        th_no_coeff = {k: v for k, v in theory.items() if k != "coefficients"}
        got_fb = s16f._interp_theory_at_x({"theory": th_no_coeff}, "3st", "misid", x_vals)
        ref_3st = np.asarray(exact["misid_3st"], dtype=np.float64)
        rel_fb = np.max(np.abs(got_fb - ref_3st) / ref_3st)
        self.assertLess(rel_fb, 1.0e-3, f"delta_rel fallback misid rel err={rel_fb:.3e}")

    def test_electron_combined_ratio_omits_4st_theory_and_3st_misid_below_floor_note(self) -> None:
        """P1-2: Electron Combined ratio omits 4ST/3ST Gluckstern Theory; 3ST misid displays below-floor note."""
        rng = np.random.default_rng(7070)
        with tempfile.TemporaryDirectory(prefix="s16_p12_") as tmp:
            root = Path(tmp)
            e_3st = root / "e_3st"
            mu_3st = root / "mu_3st"
            mu_4st = root / "mu_4st"
            # Low momentum (25 GeV) guarantees Gaussian theory P_misID < 1e-6 for 3ST below-floor note check,
            # while 100 GeV gives second point for smooth resolution lines.
            for idx, p_val in enumerate((25.0, 100.0)):
                _write_synthetic_gun_shard(
                    e_3st / f"e_p{int(p_val)}",
                    shard_hash=5000 + idx,
                    scan_mode=3,
                    beam_p_gev=p_val,
                    species="electron",
                    n_events_per_sub=35,
                    n_subchunks=2,
                    rng=rng,
                )
                _write_synthetic_gun_shard(
                    mu_3st / f"mu3_p{int(p_val)}",
                    shard_hash=6000 + idx,
                    scan_mode=3,
                    beam_p_gev=p_val,
                    species="muon",
                    n_events_per_sub=35,
                    n_subchunks=2,
                    rng=rng,
                )
                _write_synthetic_gun_shard(
                    mu_4st / f"mu4_p{int(p_val)}",
                    shard_hash=7000 + idx,
                    scan_mode=4,
                    beam_p_gev=p_val,
                    species="muon",
                    n_events_per_sub=35,
                    n_subchunks=2,
                    rng=rng,
                )

            sum_e = s16a._analyze_gun_dataset(
                dataset_id="private_electron",
                species="electron",
                dir_3st=e_3st,
                dir_4st=None,
                canary_4st_dir=None,
                workers=1,
                n_boot_iqr=100,
                n_boot_gauss=50,
                seed=11,
            )
            sum_mu = s16a._analyze_gun_dataset(
                dataset_id="private_muon",
                species="muon",
                dir_3st=mu_3st,
                dir_4st=mu_4st,
                canary_4st_dir=None,
                workers=1,
                n_boot_iqr=100,
                n_boot_gauss=50,
                seed=12,
            )

            captured: dict[str, dict[str, Any]] = {}
            orig_save = s16f._save_fig

            def _spy_save_fig(fig, out_dir, pdf_report, fig_id, title, desc, idx_rows, tracker):
                ax_bot = fig.axes[1]
                _, bot_labels = ax_bot.get_legend_handles_labels()
                captured[f"{out_dir.name}/{fig_id}"] = {
                    "bot_ylabel": ax_bot.get_ylabel(),
                    "bot_labels": list(bot_labels),
                    "bot_texts": [t.get_text() for t in ax_bot.texts],
                }
                return orig_save(fig, out_dir, pdf_report, fig_id, title, desc, idx_rows, tracker)

            with mock.patch.object(s16f, "_save_fig", side_effect=_spy_save_fig):
                s16f.render_dataset_suite(sum_e, root / "fig_e")
                s16f.render_dataset_suite(sum_mu, root / "fig_mu")

            for comb_id in ("fig03_res_iqr68_combined", "fig06_res_gauss_combined"):
                e_meta = captured[f"fig_e/{comb_id}"]
                self.assertEqual(e_meta["bot_ylabel"], "Ratio to 3ST Rot")
                self.assertNotIn("4ST / 3ST Gluckstern Theory", e_meta["bot_labels"])

                mu_meta = captured[f"fig_mu/{comb_id}"]
                self.assertEqual(mu_meta["bot_ylabel"], "4ST / 3ST Ratio")
                self.assertIn("4ST / 3ST Gluckstern Theory", mu_meta["bot_labels"])

            # Verify L1303 relaxation: electron 3ST fig07 displays below-floor note when n_obs_over_th == 0
            e_fig07 = captured["fig_e/fig07_misid_3st"]
            self.assertTrue(
                any("Gaussian theory P_misID < 1e-4%" in t for t in e_fig07["bot_texts"]),
                f"Expected below-floor note in fig07_misid_3st texts, got {e_fig07['bot_texts']!r}",
            )

    def test_mc24_muon_partial_stream_raises_and_two_build_refresh_join(self) -> None:
        """P1-3a: Partial stream coverage across MC24 shards raises RuntimeError; 2-build [1, 2] refresh joins cleanly."""
        rng = np.random.default_rng(4242)
        with tempfile.TemporaryDirectory(prefix="s16_mc24_p13_") as tmp:
            root = Path(tmp)
            frz = root / "frozen"
            ref_partial = root / "refresh_partial"
            ref_both = root / "refresh_both"

            p_list: list[np.ndarray] = []
            ev_list: list[np.ndarray] = []
            for fid in (0, 1):
                pg, eid = _write_synthetic_mc24_mu_shard(
                    frz / f"shard_f{fid}",
                    dataset_id=100047,
                    file_id=fid,
                    skip=0,
                    n_events=210,
                    builds=(0, 1, 2),
                    rng=rng,
                    unrot_sigma_scale=2.5,
                    rot_sigma_scale=2.5,
                )
                p_list.append(pg)
                ev_list.append(eid)

            # Partial stream coverage: shard 0 has builds (1, 2) while shard 1 has only (1,)
            _write_synthetic_mc24_mu_shard(
                ref_partial / "shard_f0",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=210,
                builds=(1, 2),
                rng=rng,
                p_gen_override=p_list[0],
                event_id_override=ev_list[0],
            )
            _write_synthetic_mc24_mu_shard(
                ref_partial / "shard_f1",
                dataset_id=100047,
                file_id=1,
                skip=0,
                n_events=210,
                builds=(1,),
                rng=rng,
                p_gen_override=p_list[1],
                event_id_override=ev_list[1],
            )
            with self.assertRaisesRegex(RuntimeError, "Inconsistent MC24 stream coverage"):
                s16a._load_mc24_mu_dir(ref_partial, workers=1)

            # Complete 2-build [1, 2] refresh across both shards
            for fid in (0, 1):
                _write_synthetic_mc24_mu_shard(
                    ref_both / f"shard_f{fid}",
                    dataset_id=100047,
                    file_id=fid,
                    skip=0,
                    n_events=210,
                    builds=(1, 2),
                    rng=rng,
                    p_gen_override=p_list[fid],
                    event_id_override=ev_list[fid],
                    unrot_sigma_scale=1.0,
                    rot_sigma_scale=1.0,
                )

            res_frz = s16a._analyze_mc24_muon(
                frozen_dir=frz, refresh_dir=None, workers=1, n_boot_iqr=100, n_boot_gauss=50, seed=3
            )
            res_both = s16a._analyze_mc24_muon(
                frozen_dir=frz, refresh_dir=ref_both, workers=1, n_boot_iqr=100, n_boot_gauss=50, seed=3
            )
            self.assertEqual(res_both["metadata"]["refreshed_builds"], [1, 2])
            m_f = res_frz["curves"]["master_3st"]["by_direction"]["bwd"]["by_selection"]["prl2412_matched"]["points"]
            m_b = res_both["curves"]["master_3st"]["by_direction"]["bwd"]["by_selection"]["prl2412_matched"]["points"]
            u_f = res_frz["curves"]["s16_unrot_4st"]["by_direction"]["bwd"]["by_selection"]["prl2412_matched"]["points"]
            u_b = res_both["curves"]["s16_unrot_4st"]["by_direction"]["bwd"]["by_selection"]["prl2412_matched"]["points"]
            r_f = res_frz["curves"]["s16_rot_4st"]["by_direction"]["bwd"]["by_selection"]["prl2412_matched"]["points"]
            r_b = res_both["curves"]["s16_rot_4st"]["by_direction"]["bwd"]["by_selection"]["prl2412_matched"]["points"]
            self.assertAlmostEqual(m_f[0]["iqr68"]["val"], m_b[0]["iqr68"]["val"], places=12)
            self.assertLess(u_b[0]["iqr68"]["val"], u_f[0]["iqr68"]["val"] * 0.65)
            self.assertLess(r_b[0]["iqr68"]["val"], r_f[0]["iqr68"]["val"] * 0.65)

    def test_official_e_shard_zero_truth_and_truncated_zero_track_closure(self) -> None:
        """P1-3b: n_truth==0 with n_tr>0 does not raise IndexError; truncated 0-track ROOT fails summary closure."""
        with tempfile.TemporaryDirectory(prefix="s16_offe_p13_") as tmp:
            root = Path(tmp)

            # Case A: n_truth == 0 with n_tr > 0 (must not raise IndexError)
            s_zero_th = root / "zero_truth" / "shard_00"
            s_zero_th.mkdir(parents=True)
            n_ev = 5
            ev_tree = {
                "dataset_id": np.full(n_ev, 110038, dtype=np.int32),
                "file_id": np.zeros(n_ev, dtype=np.int32),
                "source_entry": np.arange(n_ev, dtype=np.int32),
                "event_id": np.arange(100, 100 + n_ev, dtype=np.int32),
                "n_primary_e": np.zeros(n_ev, dtype=np.int8),
                "pair_in_dv": np.zeros(n_ev, dtype=np.int8),
                "pair_dr_s1_mm": np.full(n_ev, -1.0, dtype=np.float32),
            }
            th_empty = {
                "event_row": np.empty(0, dtype=np.int32),
                "source_entry": np.empty(0, dtype=np.int32),
                "truth_idx": np.empty(0, dtype=np.int8),
                "pdg": np.empty(0, dtype=np.int32),
                "q_true": np.empty(0, dtype=np.int8),
                "barcode": np.empty(0, dtype=np.int32),
                "is_fiducial": np.empty(0, dtype=np.int8),
                "in_dv": np.empty(0, dtype=np.int8),
                "p_gen_GeV": np.empty(0, dtype=np.float32),
                "p_st1_GeV": np.empty(0, dtype=np.float32),
                "dr_partner_s1_mm": np.empty(0, dtype=np.float32),
                "dy_partner_s1_mm": np.empty(0, dtype=np.float32),
            }
            n_tr = 3
            tr_some = {
                "event_row": np.array([0, 1, 2], dtype=np.int32),
                "source_entry": np.array([0, 1, 2], dtype=np.int32),
                "build_id": np.array([2, 2, 2], dtype=np.int8),
                "col_id": np.array([0, 0, 0], dtype=np.int8),
                "long_tracks": np.array([1, 1, 1], dtype=np.int16),
                "track_idx": np.array([0, 0, 0], dtype=np.int16),
                "q_reco": np.array([1, -1, 1], dtype=np.int8),
                "p0_GeV": np.array([100.0, 200.0, 300.0], dtype=np.float32),
                "chi2": np.array([12.0, 13.0, 14.0], dtype=np.float32),
                "ndof": np.array([13, 13, 13], dtype=np.int16),
                "n_meas": np.array([18, 18, 18], dtype=np.int16),
                "n_layers": np.array([9, 9, 9], dtype=np.int16),
                "in_st0": np.array([0, 0, 0], dtype=np.int16),
                "in_st1": np.array([6, 6, 6], dtype=np.int16),
                "in_st2": np.array([6, 6, 6], dtype=np.int16),
                "in_st3": np.array([6, 6, 6], dtype=np.int16),
                "r_max_mm": np.array([40.0, 40.0, 40.0], dtype=np.float32),
                "is_forward": np.array([0, 0, 0], dtype=np.int8),
                "prop_err": np.array([0, 0, 0], dtype=np.int8),
                "track_truth_bc": np.array([99, 99, 99], dtype=np.int32),
                "track_truth_pdg": np.array([11, -11, 11], dtype=np.int32),
                "truth_hit_ratio": np.array([0.95, 0.95, 0.95], dtype=np.float32),
                "matched_truth_idx": np.array([-1, -1, -1], dtype=np.int8),
            }
            with uproot.recreate(s_zero_th / "official_e_compact.root") as rf:
                rf["official_e_events"] = ev_tree
                rf["official_e_truth"] = th_empty
                rf["official_e_tracks"] = tr_some
            (s_zero_th / "summary.json").write_text(
                json.dumps(
                    {
                        "status": "ok",
                        "n_events": n_ev,
                        "n_primary_e_total": 0,
                        "streams": {
                            "s16_rot_CKFTrack": {
                                "build_id": 2,
                                "col_id": 0,
                                "n_tracks_total": 3,
                                "n_events_with_tracks": 3,
                                "n_good95_matched": 0,
                                "n_good95_flip": 0,
                            }
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            out_a = s16a._read_official_e_shard(str(s_zero_th))
            self.assertEqual(out_a["n_truth"], 0)
            self.assertEqual(out_a["mismatches"], [])

            # Case B: truncated 0-track ROOT against non-zero summary.json must fail closure!
            s_trunc = root / "trunc_zero_tr" / "shard_00"
            s_trunc.mkdir(parents=True)
            tr_empty = {k: np.empty(0, dtype=v.dtype) for k, v in tr_some.items()}
            with uproot.recreate(s_trunc / "official_e_compact.root") as rf:
                rf["official_e_events"] = ev_tree
                rf["official_e_truth"] = th_empty
                rf["official_e_tracks"] = tr_empty
            (s_trunc / "summary.json").write_text(
                json.dumps(
                    {
                        "status": "ok",
                        "n_events": n_ev,
                        "n_primary_e_total": 0,
                        "streams": {
                            "s16_rot_CKFTrack": {
                                "build_id": 2,
                                "col_id": 0,
                                "n_tracks_total": 5,
                                "n_events_with_tracks": 5,
                                "n_good95_matched": 4,
                                "n_good95_flip": 0,
                            }
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            out_b = s16a._read_official_e_shard(str(s_trunc))
            self.assertGreaterEqual(len(out_b["mismatches"]), 3)
            self.assertTrue(any("n_tracks_total mismatch" in m for m in out_b["mismatches"]))
            with self.assertRaisesRegex(RuntimeError, "summary closure failed"):
                s16a._analyze_official_electron(
                    dataset_id="official_mc24_electron",
                    shards_dir=root / "trunc_zero_tr",
                    canary_4st_dir=None,
                    workers=1,
                    n_boot_iqr=50,
                    n_boot_gauss=50,
                    seed=1,
                )

    def test_official_mc22_100020_electron_e2e(self) -> None:
        """Full E2E for `official_mc22_100020_electron` (analyzer + 9-figure engine + selection closure)."""
        rng = np.random.default_rng(100020)
        with tempfile.TemporaryDirectory(prefix="s16_mc22_e_") as tmp:
            root = Path(tmp)
            mc22_dir = root / "mc22_e"
            out_ana = root / "analysis"
            out_fig = root / "figures"

            counts = _write_synthetic_mc22_e_shard(
                mc22_dir / "shard_100020_f00",
                dataset_id=100020,
                file_id=0,
                skip=0,
                n_events=320,
                rng=rng,
            )

            rc_ana = s16a.main(
                [
                    "--dataset",
                    "official_mc22_100020_electron",
                    "--workers",
                    "1",
                    "--mc22-e-dir",
                    str(mc22_dir),
                    "--out-dir",
                    str(out_ana),
                    "--bootstrap-iqr-reps",
                    "150",
                    "--bootstrap-gauss-reps",
                    "80",
                ]
            )
            self.assertEqual(rc_ana, 0)

            ds_json = out_ana / "official_mc22_100020_electron" / "stage16_dataset_summary.json"
            self.assertTrue(ds_json.is_file())
            ds_sum = json.loads(ds_json.read_text(encoding="utf-8"))
            self.assertEqual(ds_sum["dataset_id"], "official_mc22_100020_electron")
            self.assertFalse(ds_sum["has_4st_empirical"])
            self.assertEqual(ds_sum["primary_selection"], "good95_matched")
            self.assertEqual(set(ds_sum["curves"].keys()), {"master_3st", "s16_unrot_3st", "s16_rot_3st"})

            bwd_sels = ds_sum["curves"]["s16_rot_3st"]["by_direction"]["bwd"]["by_selection"]
            n_g95 = sum(p["n_selected"] for p in bwd_sels["good95_matched"]["points"])
            n_sng = sum(p["n_selected"] for p in bwd_sels["single_track_good95"]["points"])
            n_mdc = sum(p["n_selected"] for p in bwd_sels["mdc_4hits_per_st"]["points"])
            self.assertEqual(n_g95, counts["n_total"])
            self.assertEqual(n_sng, counts["n_single"])
            self.assertEqual(n_mdc, counts["n_mdc4"])

            rc_fig = s16f.main(
                [
                    "--dataset-json",
                    str(ds_json),
                    "--output-dir",
                    str(out_fig),
                ]
            )
            self.assertEqual(rc_fig, 0)
            fidx = json.loads((out_fig / "figures_index.json").read_text(encoding="utf-8"))
            self.assertEqual(fidx["n_figures"], 9)
            self.assertTrue(fidx["reconciliation_ok"])
            self.assertLessEqual(fidx["max_rel_diff"], 1.0e-12)
            self.assertTrue(fidx["faser_mpl_style_active"])
            self.assertEqual(fidx["report_pdf"], "stage16_official_mc22_100020_electron_report.pdf")
            self.assertTrue((out_fig / "stage16_official_mc22_100020_electron_report.pdf").is_file())

    def test_mc24_eloss_formula_closure_against_stage11_task04_json(self) -> None:
        """Stage 11 Task 4 Fermi-plateau + screened-radiative fit closes < 0.06% on BOTH S1 and IFT."""
        task4_json = Path(
            "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks"
            "/task04_muon_eloss/analytical_eloss_transport_aperture_mean.json"
        )
        self.assertTrue(task4_json.is_file(), f"Frozen Stage 11 Task 4 JSON missing: {task4_json}")
        data = json.loads(task4_json.read_text(encoding="utf-8"))
        nodes = data["energies"]
        self.assertEqual(len(nodes), 22)

        e_arr = np.array([float(n["E_GeV"]) for n in nodes], dtype=np.float64)
        for surface, ref_extractor in (
            ("upstream_S1", lambda n: float(n["upstream_S1"]["full_median_GeV"])),
            ("upstream_IFT", lambda n: float(n["cumulative_after"]["I3"]["full_median_GeV"])),
        ):
            ref_de = np.array([ref_extractor(n) for n in nodes], dtype=np.float64)
            pred_de = s16a.compute_mc24_muon_eloss_gev(e_arr, surface)
            pred_pcorr = s16a.compute_mc24_muon_p_corr_gev(e_arr, surface)
            ref_pcorr = e_arr - ref_de
            rel_err = np.abs(pred_de - ref_de) / ref_pcorr
            max_err = float(np.max(rel_err))
            self.assertLess(
                max_err,
                0.0006,
                f"{surface} Task 4 eloss closure failed: max |pred - ref| / p_corr = {max_err:.6f} >= 0.0006",
            )
            self.assertTrue(np.allclose(pred_pcorr, e_arr - pred_de, rtol=0.0, atol=1.0e-12))

            # Scalar vs vector parity
            for i in (0, 10, 21):
                self.assertAlmostEqual(
                    float(s16a.compute_mc24_muon_eloss_gev(float(e_arr[i]), surface)),
                    float(pred_de[i]),
                    places=12,
                )
                self.assertAlmostEqual(
                    float(s16a.compute_mc24_muon_p_corr_gev(float(e_arr[i]), surface)),
                    float(pred_pcorr[i]),
                    places=12,
                )

        # Invalid surface and non-positive energy guards
        with self.assertRaises(ValueError):
            s16a.compute_mc24_muon_eloss_gev(100.0, "unknown_surface")
        self.assertTrue(math.isnan(float(s16a.compute_mc24_muon_eloss_gev(-5.0, "upstream_S1"))))

    def test_mc24_muon_eloss_three_source_join_and_pcorr_drop(self) -> None:
        """mc24_muon_eloss joins frozen+refresh+merge, drops p_corr<10 GeV (never floors), records merge_diagnostics."""
        rng = np.random.default_rng(162026)
        with tempfile.TemporaryDirectory(prefix="s16_eloss_join_") as tmp:
            root = Path(tmp)
            frz = root / "frozen"
            ref = root / "refresh"
            mrg = root / "merge"
            mrg_bad_ev = root / "merge_bad_ev"
            mrg_bad_p = root / "merge_bad_p"

            # Include 40 events at p_gen=11.0 GeV (p_corr_S1 ~ 7.75 GeV < 10, p_corr_IFT ~ 7.95 GeV < 10!)
            # plus 420 events spanning [18..3800] GeV
            n_low = 40
            n_hi = 420
            p_choices = np.array([18.0, 70.0, 260.0, 850.0, 1450.0, 2200.0, 3800.0], dtype=np.float32)
            p_gen_all = np.concatenate(
                [np.full(n_low, 11.0, dtype=np.float32), p_choices[np.arange(n_hi) % p_choices.size]]
            )
            n_tot = int(p_gen_all.size)

            p_gen, ev_id = _write_synthetic_mc24_mu_shard(
                frz / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=n_tot,
                builds=(0, 1, 2),
                rng=rng,
                p_gen_override=p_gen_all,
                col_ids=(0, 1, 2, 3),
                include_z_branches=False,
            )
            _write_synthetic_mc24_mu_shard(
                ref / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=n_tot,
                builds=(1, 2),
                rng=rng,
                p_gen_override=p_gen,
                event_id_override=ev_id,
                col_ids=(0, 1, 2, 3),
                include_z_branches=False,
            )
            _write_synthetic_mc24_mu_shard(
                mrg / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=n_tot,
                builds=(0, 1, 2),
                rng=rng,
                p_gen_override=p_gen,
                event_id_override=ev_id,
                col_ids=(4, 5),
                include_z_branches=True,
                merge_fwd_frac=0.70,
            )

            summary = s16a._analyze_mc24_muon_eloss(
                frozen_dir=frz,
                refresh_dir=ref,
                merge_dir=mrg,
                workers=1,
                n_boot_iqr=100,
                n_boot_gauss=50,
                seed=42,
            )
            self.assertEqual(summary["dataset_id"], "mc24_muon_eloss")
            self.assertEqual(summary["primary_direction"], "merge")
            self.assertEqual(summary["available_directions"], ["bwd", "fwd", "merge"])
            self.assertEqual(set(summary["curves"].keys()), set(s16a.EMPIRICAL_CURVES_5))
            for ckey in s16a.EMPIRICAL_CURVES_5:
                self.assertEqual(set(summary["curves"][ckey]["by_direction"].keys()), {"bwd", "fwd", "merge"})

            # Check p_corr < 10 GeV dropped (never floored!)
            emeta = summary["metadata"]["eloss_model"]
            self.assertEqual(emeta["n_dropped_p_corr_lt_10_s1"], n_low)
            self.assertEqual(emeta["n_dropped_p_corr_lt_10_ift"], n_low)
            for ckey in s16a.EMPIRICAL_CURVES_5:
                for d in ("bwd", "fwd", "merge"):
                    pts = summary["curves"][ckey]["by_direction"][d]["by_selection"]["prl2412_matched"]["points"]
                    tot_sel = sum(p["n_selected"] for p in pts)
                    self.assertEqual(tot_sel, n_hi, f"{ckey}/{d} should exclude all {n_low} p_corr<10 events")
                    # First bin [10, 25) should have mean p_corr strictly below 18.0 GeV (after eloss subtraction)
                    self.assertGreater(pts[0]["p_center_GeV"], 10.0)
                    self.assertLess(pts[0]["p_center_GeV"], 16.0)

            # Check merge_diagnostics populated cleanly from z0_mm and is_forward
            mdiag = summary["metadata"]["merge_diagnostics"]
            self.assertEqual(set(mdiag.keys()), set(s16a.EMPIRICAL_CURVES_5))
            self.assertAlmostEqual(mdiag["s16_rot_3st"]["frac_is_forward"], 0.70, delta=0.05)
            self.assertAlmostEqual(mdiag["s16_rot_3st"]["median_z0_mm"], 15.0, places=3)
            self.assertAlmostEqual(mdiag["s16_rot_3st"]["frac_z0_lt_m1500"], 0.0, places=6)
            self.assertAlmostEqual(mdiag["s16_rot_4st"]["median_z0_mm"], -1900.0, places=3)
            self.assertAlmostEqual(mdiag["s16_rot_4st"]["frac_z0_lt_m1500"], 1.0, places=6)

            # Check paired ratios exist for all 3 directions
            self.assertEqual(set(summary["paired_ratios"].keys()), {"bwd", "fwd", "merge"})
            self.assertIn("s16_rot_3st_over_s16_rot_4st", summary["paired_ratios"]["merge"]["prl2412_matched"])

            # Join mismatch guards on merge_dir
            bad_ev = ev_id.copy()
            bad_ev[5] += 777
            _write_synthetic_mc24_mu_shard(
                mrg_bad_ev / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=n_tot,
                builds=(0, 1, 2),
                rng=rng,
                p_gen_override=p_gen,
                event_id_override=bad_ev,
                col_ids=(4, 5),
                include_z_branches=True,
            )
            with self.assertRaisesRegex(RuntimeError, "event_id mismatch"):
                s16a._analyze_mc24_muon_eloss(
                    frozen_dir=frz, refresh_dir=ref, merge_dir=mrg_bad_ev, workers=1, n_boot_iqr=50, n_boot_gauss=50, seed=1
                )

            bad_p = p_gen.copy()
            bad_p[0] = np.float32(float(bad_p[0]) + 5.0e-5)
            _write_synthetic_mc24_mu_shard(
                mrg_bad_p / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=n_tot,
                builds=(0, 1, 2),
                rng=rng,
                p_gen_override=bad_p,
                event_id_override=ev_id,
                col_ids=(4, 5),
                include_z_branches=True,
            )
            with self.assertRaisesRegex(RuntimeError, "Delta p_gen"):
                s16a._analyze_mc24_muon_eloss(
                    frozen_dir=frz, refresh_dir=ref, merge_dir=mrg_bad_p, workers=1, n_boot_iqr=50, n_boot_gauss=50, seed=1
                )

            # CLI --dataset all gating check: excluded without --mc24-mu-merge-dir/--include-eloss, included with either
            out_no = root / "out_no_eloss"
            s16a.main(
                [
                    "--dataset", "all", "--workers", "1",
                    "--mc24-mu-frozen-dir", str(frz), "--mc24-mu-refresh-dir", str(ref),
                    "--out-dir", str(out_no), "--bootstrap-iqr-reps", "60", "--bootstrap-gauss-reps", "40",
                ]
            )
            m_no = json.loads((out_no / "stage16_matrix_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(m_no["datasets_present"], ["mc24_muon"])

            out_yes = root / "out_with_eloss"
            s16a.main(
                [
                    "--dataset", "all", "--workers", "1",
                    "--mc24-mu-frozen-dir", str(frz), "--mc24-mu-refresh-dir", str(ref),
                    "--include-eloss",
                    "--out-dir", str(out_yes), "--bootstrap-iqr-reps", "60", "--bootstrap-gauss-reps", "40",
                ]
            )
            m_yes = json.loads((out_yes / "stage16_matrix_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(set(m_yes["datasets_present"]), {"mc24_muon", "mc24_muon_eloss"})

    def test_polish_fixes_handlelength_bonferroni_lb_and_relative_paths(self) -> None:
        """Polish Fix 1 (handlelength=2.8), Fix 2 (Bonferroni LB filtering), Fix 3 (relative paths + resolver)."""
        rng = np.random.default_rng(7122026)
        with tempfile.TemporaryDirectory(prefix="s16_polish_") as tmp:
            root = Path(tmp)
            frz = root / "frozen"
            mrg = root / "merge"

            p_gen, ev_id = _write_synthetic_mc24_mu_shard(
                frz / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=350,
                builds=(0, 1, 2),
                rng=rng,
                col_ids=(0, 1, 2, 3),
            )
            _write_synthetic_mc24_mu_shard(
                mrg / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=350,
                builds=(0, 1, 2),
                rng=rng,
                p_gen_override=p_gen,
                event_id_override=ev_id,
                col_ids=(4, 5),
                include_z_branches=True,
            )

            summary = s16a._analyze_mc24_muon_eloss(
                frozen_dir=frz,
                refresh_dir=None,
                merge_dir=mrg,
                workers=1,
                n_boot_iqr=80,
                n_boot_gauss=50,
                seed=9,
            )

            # Inject 4 synthetic k_den==0 Bonferroni LB rows into s16_unrot_3st_over_s16_rot_3st (bwd):
            #   1) k_num=1, lb95=0.05 -> suppressed (both k_num<3 and lb95<0.2)
            #   2) k_num=2, lb95=0.60 -> suppressed (k_num<3)
            #   3) k_num=4, lb95=0.15 -> suppressed (lb95<0.2)
            #   4) k_num=5, lb95=0.45 -> KEPT!
            synthetic_rows = [
                {"bin_key": "10_25", "p_center_GeV": 16.0, "k_num": 1, "k_den": 0, "ratio": None, "ratio_ci95": [None, None], "ratio_lb95_bonferroni": 0.05},
                {"bin_key": "25_50", "p_center_GeV": 36.0, "k_num": 2, "k_den": 0, "ratio": None, "ratio_ci95": [None, None], "ratio_lb95_bonferroni": 0.60},
                {"bin_key": "50_100", "p_center_GeV": 72.0, "k_num": 4, "k_den": 0, "ratio": None, "ratio_ci95": [None, None], "ratio_lb95_bonferroni": 0.15},
                {"bin_key": "100_200", "p_center_GeV": 140.0, "k_num": 5, "k_den": 0, "ratio": None, "ratio_ci95": [None, None], "ratio_lb95_bonferroni": 0.45},
            ]
            summary["paired_ratios"]["bwd"]["prl2412_matched"]["s16_unrot_3st_over_s16_rot_3st"] = list(synthetic_rows)

            legend_handlelengths: list[tuple[str, float]] = []
            orig_save = s16f._save_fig

            def _spy_save_fig(fig, out_dir, pdf_report, fig_id, title, reference, idx_rows, tracker):
                for ax_i, ax in enumerate(fig.axes):
                    leg = ax.get_legend()
                    if leg is not None:
                        legend_handlelengths.append((f"{fig_id}:ax{ax_i}", float(leg.handlelength)))
                return orig_save(fig, out_dir, pdf_report, fig_id, title, reference, idx_rows, tracker)

            with mock.patch.object(s16f, "_save_fig", side_effect=_spy_save_fig):
                fidx = s16f.render_dataset_suite(summary, root / "fig_bwd", direction="bwd")
                cmp_idx = s16f.render_eloss_direction_compare(summary, root / "fig_cmp", directions=("bwd", "fwd", "merge"))

            # Polish Fix 1: ALL legends across resolution, Mis-ID, and comparison have handlelength == 2.8
            self.assertGreater(len(legend_handlelengths), 15)
            for tag, hl in legend_handlelengths:
                self.assertAlmostEqual(hl, 2.8, places=6, msg=f"Legend {tag} had handlelength={hl}, expected 2.8")

            # Polish Fix 2: ONLY (k_num=5, lb95=0.45) plotted; 3 suppressed recorded in bin_counts.json; summary unchanged!
            bc = json.loads((root / "fig_bwd" / "bin_counts.json").read_text(encoding="utf-8"))
            r_entry = bc["figures"]["fig09_misid_combined"]["ratios"]["s16_unrot_3st_over_s16_rot_3st"]
            self.assertEqual(r_entry["lb_x"], [140.0])
            self.assertEqual(r_entry["lb_y"], [0.45])
            self.assertEqual(r_entry["lb_suppressed_count"], 3)
            self.assertGreaterEqual(bc["figures"]["fig09_misid_combined"]["lb_suppressed_count"], 3)
            # Summary JSON rows untouched
            self.assertEqual(len(summary["paired_ratios"]["bwd"]["prl2412_matched"]["s16_unrot_3st_over_s16_rot_3st"]), 4)

            # Polish Fix 3: relative paths in figures_index.json & resolver relative-first + absolute compat
            self.assertEqual(fidx["output_dir"], "fig_bwd")
            self.assertEqual(fidx["report_pdf"], "stage16_mc24_muon_eloss_report.pdf")
            self.assertEqual(cmp_idx["output_dir"], "fig_cmp")
            self.assertEqual(cmp_idx["figures"][0]["png"], "fig10_eloss_direction_compare.png")
            self.assertEqual(cmp_idx["figures"][0]["pdf"], "fig10_eloss_direction_compare.pdf")

            # Test _resolve_dataset_summary_path with relative path (preferred) and legacy absolute path
            mat_dir = root / "mat_dir"
            ds_file = mat_dir / "mc24_muon_eloss" / "stage16_dataset_summary.json"
            ds_file.parent.mkdir(parents=True)
            ds_file.write_text("{}\n", encoding="utf-8")
            mat_path = mat_dir / "stage16_matrix_summary.json"
            self.assertEqual(
                s16f._resolve_dataset_summary_path(mat_path, "mc24_muon_eloss", "mc24_muon_eloss/stage16_dataset_summary.json"),
                ds_file,
            )
            self.assertEqual(
                s16f._resolve_dataset_summary_path(mat_path, "mc24_muon_eloss", str(ds_file)),
                ds_file,
            )
            # Relocated legacy absolute path pointing to nonexistent /pool/condor/...
            self.assertEqual(
                s16f._resolve_dataset_summary_path(mat_path, "mc24_muon_eloss", "/pool/condor/old/mc24_muon_eloss/stage16_dataset_summary.json"),
                ds_file,
            )

    def test_mc24_muon_eloss_three_direction_and_fig10_reconciliation(self) -> None:
        """Non-overwriting 3-direction rendering (bwd/fwd/merge) + global shared ylim + fig10 reconciliation."""
        rng = np.random.default_rng(20261215)
        with tempfile.TemporaryDirectory(prefix="s16_eloss_3dir_") as tmp:
            root = Path(tmp)
            frz = root / "frozen"
            ref = root / "refresh"
            mrg = root / "merge"
            out_ana = root / "analysis"
            out_fig = root / "figures"

            p_gen, ev_id = _write_synthetic_mc24_mu_shard(
                frz / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=350,
                builds=(0, 1, 2),
                rng=rng,
                col_ids=(0, 1, 2, 3),
            )
            _write_synthetic_mc24_mu_shard(
                ref / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=350,
                builds=(1, 2),
                rng=rng,
                p_gen_override=p_gen,
                event_id_override=ev_id,
                col_ids=(0, 1, 2, 3),
            )
            _write_synthetic_mc24_mu_shard(
                mrg / "shard_100047_f00",
                dataset_id=100047,
                file_id=0,
                skip=0,
                n_events=350,
                builds=(0, 1, 2),
                rng=rng,
                p_gen_override=p_gen,
                event_id_override=ev_id,
                col_ids=(4, 5),
                include_z_branches=True,
            )

            # 1) Single-dataset --dataset mc24_muon_eloss + --all-directions must NOT touch figures/mc24_muon/
            sentinel_dir = out_fig / "mc24_muon"
            sentinel_dir.mkdir(parents=True)
            sentinel = sentinel_dir / "sentinel.txt"
            sentinel.write_text("do-not-overwrite\n", encoding="utf-8")

            rc_ana = s16a.main(
                [
                    "--dataset", "mc24_muon_eloss", "--workers", "1",
                    "--mc24-mu-frozen-dir", str(frz),
                    "--mc24-mu-refresh-dir", str(ref),
                    "--mc24-mu-merge-dir", str(mrg),
                    "--out-dir", str(out_ana),
                    "--bootstrap-iqr-reps", "100", "--bootstrap-gauss-reps", "60",
                ]
            )
            self.assertEqual(rc_ana, 0)
            eloss_json = out_ana / "mc24_muon_eloss" / "stage16_dataset_summary.json"
            self.assertTrue(eloss_json.is_file())

            # Verify dynamic single-line desc per direction
            self.assertEqual(
                s16f._get_dataset_title_and_desc("mc24_muon_eloss", "bwd", "prl2412_matched")[1],
                "Official MC24 Muons (Post-W p_corr), Backward PRL2412",
            )
            self.assertEqual(
                s16f._get_dataset_title_and_desc("mc24_muon_eloss", "fwd", "prl2412_matched")[1],
                "Official MC24 Muons (Post-W p_corr), Forward PRL2412",
            )
            self.assertEqual(
                s16f._get_dataset_title_and_desc("mc24_muon_eloss", "merge", "prl2412_matched")[1],
                "Official MC24 Muons (Post-W p_corr), Merged PRL2412",
            )

            rc_fig = s16f.main(
                [
                    "--dataset-json", str(eloss_json),
                    "--output-dir", str(out_fig),
                    "--all-directions",
                ]
            )
            self.assertEqual(rc_fig, 0)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "do-not-overwrite\n")

            res_ylims: list[list[float]] = []
            mis_ylims: list[list[float]] = []
            for d in ("bwd", "fwd", "merge"):
                sub = out_fig / f"mc24_muon_eloss_{d}"
                fidx = json.loads((sub / "figures_index.json").read_text(encoding="utf-8"))
                self.assertEqual(fidx["n_figures"], 9)
                self.assertEqual(fidx["direction"], d)
                self.assertEqual(fidx["output_dir"], f"mc24_muon_eloss_{d}")
                self.assertEqual(fidx["report_pdf"], f"stage16_mc24_muon_eloss_{d}_report.pdf")
                self.assertTrue(fidx["reconciliation_ok"])
                self.assertLessEqual(fidx["max_rel_diff"], 1.0e-12)
                self.assertTrue(fidx["faser_mpl_style_active"])
                self.assertTrue((sub / f"stage16_mc24_muon_eloss_{d}_report.pdf").is_file())
                self.assertTrue((sub / "bin_counts.json").is_file())
                for row in fidx["figures"]:
                    self.assertFalse(Path(row["png"]).is_absolute())
                    self.assertTrue((sub / row["png"]).is_file())
                    self.assertTrue((sub / row["pdf"]).is_file())
                res_ylims.append(fidx["shared_resolution_ylim"])
                mis_ylims.append(fidx["shared_misid_ylim_pct"])

            # Global shared y-limits identical across all 3 directions!
            self.assertEqual(res_ylims[0], res_ylims[1])
            self.assertEqual(res_ylims[0], res_ylims[2])
            self.assertEqual(mis_ylims[0], mis_ylims[1])
            self.assertEqual(mis_ylims[0], mis_ylims[2])

            # Check bonus comparison fig10
            cmp_dir = out_fig / "mc24_muon_eloss_compare"
            cidx = json.loads((cmp_dir / "figures_index.json").read_text(encoding="utf-8"))
            self.assertEqual(cidx["n_figures"], 1)
            self.assertTrue(cidx["reconciliation_ok"])
            self.assertLessEqual(cidx["max_rel_diff"], 1.0e-12)
            self.assertTrue(cidx["faser_mpl_style_active"])
            self.assertGreater(cidx["total_points_checked"], 0)
            self.assertTrue((cmp_dir / "fig10_eloss_direction_compare.png").is_file())
            self.assertTrue((cmp_dir / "fig10_eloss_direction_compare.pdf").is_file())
            self.assertTrue((cmp_dir / "bin_counts.json").is_file())

            # 2) Matrix mode (--dataset all + --mc24-mu-merge-dir) auto-renders mc24_muon + 3-dir eloss + fig10!
            out_ana_m = root / "analysis_mat"
            out_fig_m = root / "figures_mat"
            rc_am = s16a.main(
                [
                    "--dataset", "all", "--workers", "1",
                    "--mc24-mu-frozen-dir", str(frz),
                    "--mc24-mu-refresh-dir", str(ref),
                    "--mc24-mu-merge-dir", str(mrg),
                    "--out-dir", str(out_ana_m),
                    "--bootstrap-iqr-reps", "80", "--bootstrap-gauss-reps", "50",
                ]
            )
            self.assertEqual(rc_am, 0)
            rc_fm = s16f.main(
                [
                    "--matrix-json", str(out_ana_m / "stage16_matrix_summary.json"),
                    "--output-dir", str(out_fig_m),
                ]
            )
            self.assertEqual(rc_fm, 0)
            midx = json.loads((out_fig_m / "matrix_figures_index.json").read_text(encoding="utf-8"))
            self.assertEqual(midx["output_dir"], ".")
            self.assertEqual(midx["matrix_json"], "stage16_matrix_summary.json")
            self.assertEqual(
                set(midx["datasets"].keys()),
                {"mc24_muon", "mc24_muon_eloss_bwd", "mc24_muon_eloss_fwd", "mc24_muon_eloss_merge", "mc24_muon_eloss_compare"},
            )
            self.assertEqual(midx["total_figures"], 9 + 27 + 1)
            self.assertTrue(midx["all_reconciliation_ok"])
            self.assertLessEqual(midx["max_rel_diff"], 1.0e-12)


if __name__ == "__main__":
    unittest.main()
