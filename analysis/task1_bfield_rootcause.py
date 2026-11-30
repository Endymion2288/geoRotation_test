#!/usr/bin/env python3
"""Stage 11 Task 1: Effective B-Field Calibration Validity & Root Cause (0.55 T vs 0.473662 T).

Answers collaborator questions:
  - Oscar (Circularity): Proves 0-ULP invariance of R_taubin, chi2, charge, origin_z_F,
    and seed count between R0 (0.55 T) and R4 (0.473662 T), < 0.1% fixed-hit (C1) CKF
    smoothed shift, and transparently demonstrates the historical `good-seed` selection bias.
  - Michaela (Tunable Parameter): Zero-free-parameter 6-digit waterfall from 0.550000 T to
    0.473662 T, 6-level controlled complexity ladder (L1-L5 [CONTROLLED LADDER DIAGNOSTIC] +
    L6 [REAL CALYPSO MC24]), < 50 ppm ACTS vs RK4 vs Green's tent closure, and 3-station vs
    4-station (IFT) vs 2-station effective field generalization.

All figures in English: PNG (300 dpi), vector PDF, multi-page report PDF,
summary.json, and bin_counts.json.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np

FASER_MPL_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")
if FASER_MPL_STYLE_SRC.exists() and str(FASER_MPL_STYLE_SRC) not in sys.path:
    sys.path.insert(0, str(FASER_MPL_STYLE_SRC))

DEFAULT_TASK1_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield"
)
DEFAULT_TUPLES_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples/shards"
)
DEFAULT_WAVE4_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0"
)
DEFAULT_SKIPPED_EVENTS_JSON = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples/skipped_extreme_events.json"
)


def _parse_fidx(val: Any) -> int:
    if isinstance(val, (bytes, str)):
        s_val = val.decode() if isinstance(val, bytes) else val
        if "_f" in s_val:
            return int(s_val.split("_f")[-1])
        return int(s_val)
    return int(val)


def load_skipped_events(skipped_json: Path | None) -> set[tuple[str, int, int]]:
    """Load symmetrically excluded extreme outlier events (dataset_id, file_idx, source_entry)."""
    excluded: set[tuple[str, int, int]] = set()
    if skipped_json is None or not skipped_json.exists():
        return excluded
    raw = json.loads(skipped_json.read_text())
    items = raw if isinstance(raw, list) else (
        raw.get("s11_b2_symmetric_exclusion")
        or raw.get("skipped_events")
        or raw.get("excluded_events")
        or raw.get("events")
        or raw.get("entries")
        or []
    )
    for item in items:
        if isinstance(item, (list, tuple)) and len(item) >= 3:
            excluded.add((str(item[0]), _parse_fidx(item[1]), int(item[2])))
        elif isinstance(item, dict):
            ds = str(item.get("dataset_id") or item.get("dsid") or "")
            fi_raw = item.get("file_idx", item.get("file_id"))
            if not ds or fi_raw is None:
                continue
            fi = _parse_fidx(fi_raw)
            if "source_entry" in item and item["source_entry"] is not None:
                excluded.add((ds, fi, int(item["source_entry"])))
            elif "source_entries" in item and item["source_entries"]:
                for se in item["source_entries"]:
                    excluded.add((ds, fi, int(se)))
            elif "skip_events" in item and "n_events" in item:
                sk = int(item["skip_events"])
                ne = int(item["n_events"])
                for se in range(sk, sk + ne):
                    excluded.add((ds, fi, se))
    return excluded

CALYPSO_SEED_CONST = 0.3e-3  # GeV / (T * mm)
OFFICIAL_B_T = 0.55
EXP_B_T = 0.473662

# Arm integer codes from configs/stage11_arm_configs.py
ARM_R0 = 7   # R0_rot_only
ARM_R4 = 10  # R4_seedb
ARM_U0 = 0   # U0_baseline
ARM_U4 = 3   # U4_seedb
ARM_R7 = 14  # R7_all_stage09


def set_pub_style() -> Any:
    import faser_mpl_style as fms

    fms.use_faser_style("faser")
    plt.rcParams.update(
        {
            "font.size": 10.5,
            "axes.titlesize": 11.0,
            "axes.labelsize": 10.5,
            "legend.fontsize": 8.6,
            "xtick.labelsize": 9.4,
            "ytick.labelsize": 9.4,
            "axes.grid": True,
            "grid.alpha": 0.22,
            "savefig.bbox": "tight",
        }
    )
    return fms


def dist_stats(arr: np.ndarray) -> dict[str, Any]:
    raw_n = int(len(arr))
    finite = arr[np.isfinite(arr)]
    fin_n = int(len(finite))
    if fin_n == 0:
        return {"raw_entries": raw_n, "finite_entries": 0, "invalid": raw_n}
    q05, q16, q50, q84, q95 = np.quantile(finite, [0.05, 0.16, 0.50, 0.84, 0.95])
    return {
        "raw_entries": raw_n,
        "finite_entries": fin_n,
        "invalid": raw_n - fin_n,
        "mean": float(np.mean(finite)),
        "sd": float(np.std(finite)),
        "q05": float(q05),
        "q16": float(q16),
        "median": float(q50),
        "q84": float(q84),
        "q95": float(q95),
        "iqr68": float(0.5 * (q84 - q16)),
        "q95_abs": float(np.quantile(np.abs(finite), 0.95)),
        "frac_abs_gt_020": float(np.mean(np.abs(finite) > 0.20)),
        "frac_lt_m050": float(np.mean(finite < -0.50)),
    }


def make_hist_record(
    arr: np.ndarray,
    edges: np.ndarray,
    label: str,
    selection: str,
    frame: str,
    truth_ref: str,
    unit: str,
) -> dict[str, Any]:
    raw_n = int(len(arr))
    finite = arr[np.isfinite(arr)]
    fin_n = int(len(finite))
    invalid = raw_n - fin_n
    underflow = int(np.sum(finite < edges[0]))
    overflow = int(np.sum(finite >= edges[-1]))
    counts, _ = np.histogram(finite, bins=edges)
    counts_list = [int(c) for c in counts]
    return {
        "label": label,
        "selection": selection,
        "frame": frame,
        "truth_ref": truth_ref,
        "unit": unit,
        "bin_edges": [float(x) for x in edges],
        "counts": counts_list,
        "sumw": [float(c) for c in counts],
        "sumw2": [float(c) for c in counts],
        "underflow": underflow,
        "overflow": overflow,
        "invalid": invalid,
        "raw_entries": raw_n,
        "finite_entries": fin_n,
        "stats": dist_stats(arr),
    }


def _discover_tuple_files(tuples_dir: Path, dsids: tuple[str, ...]) -> dict[str, list[Path]]:
    found: dict[str, list[Path]] = {d: [] for d in dsids}
    if not tuples_dir.exists():
        return found
    for p in sorted(tuples_dir.rglob("*.root")):
        name = p.name
        parent = str(p)
        if "/b0_smoke/" in parent or "/G_T4_mat/" in parent or "G_T4_mat" in name:
            continue
        for d in dsids:
            if f"/{d}/" in parent or f"_{d}_" in name or name.startswith(f"{d}_"):
                found[d].append(p)
                break
    return found


def _safe_branch(tree: Any, candidates: list[str], default_val: float = np.nan) -> np.ndarray | None:
    keys = set(tree.keys())
    for c in candidates:
        if c in keys:
            return tree[c].array(library="np")
    return None


def analyze_l6_and_circularity(
    tuples_dir: Path,
    dsids: tuple[str, ...] = ("110051", "110033", "100116", "100117", "100044"),
    skipped_events: set[tuple[str, int, int]] | None = None,
) -> dict[str, Any]:
    """Read real Calypso 00_shared_tuples/ to compute L6 B_local, R0 vs R4 0-ULP circularity
    proof, fixed-hit C1 smoothed shift, and good-seed selection-conditioning bias."""
    files_by_dsid = _discover_tuple_files(tuples_dir, dsids)
    total_files = sum(len(v) for v in files_by_dsid.values())
    if total_files == 0:
        return {"available": False, "reason": f"No shared tuple ROOT files found under {tuples_dir}"}

    import uproot

    skipped_set = skipped_events or set()
    skipped_seen: set[tuple[str, int, int]] = set()
    per_dsid_l6: dict[str, Any] = {}
    circ_max_dr = 0.0
    circ_max_dchi2 = 0.0
    circ_max_dz = 0.0
    circ_charge_mismatches = 0
    circ_seed_count_mismatches = 0
    circ_n_paired_seeds = 0
    circ_n_paired_events = 0

    all_c1_rel_dp: list[np.ndarray] = []
    goodseed_r0_tracks: list[np.ndarray] = []
    goodseed_r4_tracks: list[np.ndarray] = []
    uncond_r0_tracks: list[np.ndarray] = []
    uncond_r4_tracks: list[np.ndarray] = []
    r0_seed_res_110051: list[np.ndarray] = []
    r4_seed_res_110051: list[np.ndarray] = []

    for dsid, paths in files_by_dsid.items():
        if not paths:
            continue
        # Group shards by (file_id, source_entry) using per-shard dictionaries
        b_local_raw_list = []
        b_local_clean_list = []
        seed_res_055_list = []
        seed_res_4737_list = []
        dsid_c1_dp = []
        dsid_n_events = 0

        for path in paths:
            with uproot.open(path) as rf:
                tkeys = {k.split(";")[0] for k in rf.keys()}
                if "seeds_compact" not in tkeys or "tracks_compact" not in tkeys:
                    continue

                # Truth lookup for unradiated e+/- filter (p_disc_min / p_prod >= 0.99)
                truth_map: dict[tuple[int, int, int], tuple[float, float, int]] = {}
                if "truth_particles" in tkeys:
                    tt = rf["truth_particles"]
                    t_fid = _safe_branch(tt, ["file_id", "file_idx"])
                    t_ent = _safe_branch(tt, ["source_entry"])
                    t_bc = _safe_branch(tt, ["barcode", "canonical_barcode"])
                    t_pp = _safe_branch(tt, ["p_prod"])
                    t_pdmin = _safe_branch(tt, ["p_disc_min", "p_disc_st1"])
                    t_pdg = _safe_branch(tt, ["pdg"])
                    if t_ent is not None and t_bc is not None and t_pp is not None:
                        fid_arr = t_fid if t_fid is not None else np.zeros_like(t_ent)
                        pdmin_arr = t_pdmin if t_pdmin is not None else t_pp
                        pdg_arr = t_pdg if t_pdg is not None else np.zeros_like(t_ent)
                        for fi, en, bc, pp, pdm, pdg in zip(
                            fid_arr, t_ent, t_bc, t_pp, pdmin_arr, pdg_arr
                        ):
                            key = (int(fi) if not isinstance(fi, (str, bytes)) else hash(fi), int(en), int(bc) % 1000000)
                            truth_map[key] = (float(pp), float(pdm), int(pdg))

                # ---- Seeds: R0 vs R4 circularity + L6 B_local ----
                st = rf["seeds_compact"]
                s_arm = _safe_branch(st, ["arm_id", "arm_int"])
                s_ent = _safe_branch(st, ["source_entry"])
                s_fid = _safe_branch(st, ["file_id", "file_idx"])
                s_idx = _safe_branch(st, ["seed_idx"])
                s_nst = _safe_branch(st, ["n_stations"])
                s_r = _safe_branch(st, ["r_taubin_mm"])
                s_chi2 = _safe_branch(st, ["chi2"])
                s_q = _safe_branch(st, ["q_seed"])
                s_p = _safe_branch(st, ["p_seed"])
                s_oz = _safe_branch(st, ["origin_z_F"])
                s_bc = _safe_branch(st, ["maj_bc"])
                s_pur = _safe_branch(st, ["purity"])
                s_tqop = _safe_branch(st, ["t_qop_extrap"])
                s_pure3 = _safe_branch(st, ["is_pure_3st"])

                if s_arm is None or s_ent is None or s_r is None:
                    continue

                # Determine whether arm_id is int or string
                if s_arm.dtype.kind in ("U", "S", "O"):
                    is_r0 = np.array([str(a) == "R0_rot_only" for a in s_arm])
                    is_r4 = np.array([str(a) == "R4_seedb" for a in s_arm])
                else:
                    is_r0 = s_arm == ARM_R0
                    is_r4 = s_arm == ARM_R4

                if not (np.any(is_r0) and np.any(is_r4)):
                    continue

                fid_arr = s_fid if s_fid is not None else np.zeros_like(s_ent)
                # Map R0 seeds by (fid, source_entry, seed_idx)
                r0_map: dict[tuple[int, int, int], tuple[float, float, float, float, float]] = {}
                r0_ev_counts: dict[tuple[int, int], int] = {}
                r4_ev_counts: dict[tuple[int, int], int] = {}

                for i in np.where(is_r0)[0]:
                    fi = _parse_fidx(fid_arr[i])
                    en = int(s_ent[i])
                    if (dsid, fi, en) in skipped_set:
                        skipped_seen.add((dsid, fi, en))
                        continue
                    si = int(s_idx[i]) if s_idx is not None else 0
                    r0_map[(fi, en, si)] = (
                        float(s_r[i]),
                        float(s_chi2[i]) if s_chi2 is not None else 0.0,
                        float(s_q[i]) if s_q is not None else 0.0,
                        float(s_oz[i]) if s_oz is not None else 0.0,
                        float(s_p[i]) if s_p is not None else 0.0,
                    )
                    r0_ev_counts[(fi, en)] = r0_ev_counts.get((fi, en), 0) + 1

                for i in np.where(is_r4)[0]:
                    fi = _parse_fidx(fid_arr[i])
                    en = int(s_ent[i])
                    if (dsid, fi, en) in skipped_set:
                        skipped_seen.add((dsid, fi, en))
                        continue
                    si = int(s_idx[i]) if s_idx is not None else 0
                    r4_ev_counts[(fi, en)] = r4_ev_counts.get((fi, en), 0) + 1
                    rec0 = r0_map.get((fi, en, si))
                    if rec0 is not None:
                        r0_r, r0_c2, r0_q, r0_oz, _ = rec0
                        r4_r = float(s_r[i])
                        r4_c2 = float(s_chi2[i]) if s_chi2 is not None else 0.0
                        r4_q = float(s_q[i]) if s_q is not None else 0.0
                        r4_oz = float(s_oz[i]) if s_oz is not None else 0.0
                        if np.isfinite(r0_r) and np.isfinite(r4_r):
                            circ_max_dr = max(circ_max_dr, abs(r4_r - r0_r))
                        if np.isfinite(r0_c2) and np.isfinite(r4_c2):
                            circ_max_dchi2 = max(circ_max_dchi2, abs(r4_c2 - r0_c2))
                        if np.isfinite(r0_oz) and np.isfinite(r4_oz):
                            circ_max_dz = max(circ_max_dz, abs(r4_oz - r0_oz))
                        if r0_q != r4_q:
                            circ_charge_mismatches += 1
                        circ_n_paired_seeds += 1

                ev_keys = set(r0_ev_counts.keys()) | set(r4_ev_counts.keys())
                circ_n_paired_events += len(ev_keys)
                dsid_n_events += len(ev_keys)
                for ek in ev_keys:
                    if r0_ev_counts.get(ek, 0) != r4_ev_counts.get(ek, 0):
                        circ_seed_count_mismatches += 1

                # L6 B_local from pure 3-station matched seeds (R0 — B-independent since using R_taubin!)
                if s_tqop is not None and s_pur is not None:
                    m_sel = is_r0 & (s_pur >= 0.70) & (s_r > 0) & (np.abs(s_tqop) > 0)
                    if s_nst is not None:
                        m_sel &= s_nst >= 3
                    if s_pure3 is not None:
                        m_sel &= s_pure3 > 0
                    idx_sel = np.where(m_sel)[0]
                    if len(idx_sel) > 0:
                        if skipped_set:
                            idx_sel = np.array(
                                [ii for ii in idx_sel if (dsid, _parse_fidx(fid_arr[ii]), int(s_ent[ii])) not in skipped_set],
                                dtype=int,
                            )
                    if len(idx_sel) > 0:
                        p_ref = 1.0 / np.abs(s_tqop[idx_sel])
                        r_mm = s_r[idx_sel]
                        b_loc = p_ref / (CALYPSO_SEED_CONST * r_mm)
                        p055 = CALYPSO_SEED_CONST * OFFICIAL_B_T * r_mm
                        p4737 = CALYPSO_SEED_CONST * EXP_B_T * r_mm
                        b_local_raw_list.append(b_loc)
                        seed_res_055_list.append(p055 / p_ref - 1.0)
                        seed_res_4737_list.append(p4737 / p_ref - 1.0)

                        if dsid == "110051":
                            r0_seed_res_110051.append(p055 / p_ref - 1.0)
                            r4_seed_res_110051.append(p4737 / p_ref - 1.0)

                        # Unradiated clean subset for e+/- using truth_map
                        clean_vals = []
                        for ii, bl in zip(idx_sel, b_loc):
                            fi = int(fid_arr[ii]) if not isinstance(fid_arr[ii], (str, bytes)) else hash(fid_arr[ii])
                            bc = int(s_bc[ii]) % 1000000 if s_bc is not None else 0
                            tm = truth_map.get((fi, int(s_ent[ii]), bc))
                            if tm is not None and tm[0] > 0 and tm[1] / tm[0] >= 0.99:
                                clean_vals.append(bl)
                        if clean_vals:
                            b_local_clean_list.append(np.array(clean_vals, dtype=float))

                # ---- Tracks: Fixed-hit C1 smoothed shift & good-seed conditioning ----
                tr = rf["tracks_compact"]
                tr_arm = _safe_branch(tr, ["arm_id", "arm_int"])
                tr_ent = _safe_branch(tr, ["source_entry"])
                tr_fid = _safe_branch(tr, ["file_id", "file_idx"])
                tr_bc = _safe_branch(tr, ["maj_bc"])
                tr_pur = _safe_branch(tr, ["purity"])
                tr_good = _safe_branch(tr, ["is_good95"])
                tr_p = _safe_branch(tr, ["p_reco"])
                tr_tp = _safe_branch(tr, ["t_p_extrap"])
                tr_hh = _safe_branch(tr, ["hit_hash64"])
                tr_snr = _safe_branch(tr, ["seed_nr"])

                if tr_arm is None or tr_ent is None or tr_p is None or tr_hh is None:
                    continue

                if tr_arm.dtype.kind in ("U", "S", "O"):
                    tr_r0 = np.array([str(a) == "R0_rot_only" for a in tr_arm])
                    tr_r4 = np.array([str(a) == "R4_seedb" for a in tr_arm])
                else:
                    tr_r0 = tr_arm == ARM_R0
                    tr_r4 = tr_arm == ARM_R4

                tfid_arr = tr_fid if tr_fid is not None else np.zeros_like(tr_ent)
                # Map R0 good matched tracks by (fid, ent, bc, hit_hash64)
                r0_tr_map: dict[tuple[int, int, int, int], tuple[float, float]] = {}
                for i in np.where(tr_r0)[0]:
                    if tr_good is not None and not tr_good[i]:
                        continue
                    if tr_pur is not None and tr_pur[i] < 0.70:
                        continue
                    fi = _parse_fidx(tfid_arr[i])
                    en = int(tr_ent[i])
                    if (dsid, fi, en) in skipped_set:
                        skipped_seen.add((dsid, fi, en))
                        continue
                    bc = int(tr_bc[i]) % 1000000 if tr_bc is not None else 0
                    hh = int(tr_hh[i])
                    pr = float(tr_p[i])
                    pt = float(tr_tp[i]) if tr_tp is not None else np.nan
                    r0_tr_map[(fi, en, bc, hh)] = (pr, pt)

                    # Good-seed conditioning demo on 110051
                    if dsid == "110051" and np.isfinite(pt) and pt > 0 and tr_snr is not None:
                        rec0 = r0_map.get((fi, en, int(tr_snr[i])))
                        if rec0 is not None:
                            p_s0 = rec0[4]
                            res_tr = pr / pt - 1.0
                            uncond_r0_tracks.append(res_tr)
                            if abs(p_s0 / pt - 1.0) < 0.10:
                                goodseed_r0_tracks.append(res_tr)

                for i in np.where(tr_r4)[0]:
                    if tr_good is not None and not tr_good[i]:
                        continue
                    if tr_pur is not None and tr_pur[i] < 0.70:
                        continue
                    fi = _parse_fidx(tfid_arr[i])
                    en = int(tr_ent[i])
                    if (dsid, fi, en) in skipped_set:
                        skipped_seen.add((dsid, fi, en))
                        continue
                    bc = int(tr_bc[i]) % 1000000 if tr_bc is not None else 0
                    hh = int(tr_hh[i])
                    pr4 = float(tr_p[i])
                    pt = float(tr_tp[i]) if tr_tp is not None else np.nan
                    rec0 = r0_tr_map.get((fi, en, bc, hh))
                    if rec0 is not None and rec0[0] > 0:
                        dsid_c1_dp.append((pr4 - rec0[0]) / rec0[0])

                    if dsid == "110051" and np.isfinite(pt) and pt > 0 and tr_snr is not None:
                        rec_s0 = r0_map.get((fi, en, int(tr_snr[i])))
                        if rec_s0 is not None:
                            p_s4 = rec_s0[0] * CALYPSO_SEED_CONST * EXP_B_T
                            res_tr = pr4 / pt - 1.0
                            uncond_r4_tracks.append(res_tr)
                            if abs(p_s4 / pt - 1.0) < 0.10:
                                goodseed_r4_tracks.append(res_tr)

        c1_arr = np.array(dsid_c1_dp, dtype=float)
        if len(c1_arr) > 0:
            all_c1_rel_dp.append(c1_arr)

        b_raw = np.concatenate(b_local_raw_list) if b_local_raw_list else np.array([])
        b_cln = np.concatenate(b_local_clean_list) if b_local_clean_list else np.array([])
        r055 = np.concatenate(seed_res_055_list) if seed_res_055_list else np.array([])
        r4737 = np.concatenate(seed_res_4737_list) if seed_res_4737_list else np.array([])

        per_dsid_l6[dsid] = {
            "n_files": len(paths),
            "n_paired_events": dsid_n_events,
            "b_local_raw_T": dist_stats(b_raw),
            "b_local_unradiated_T": dist_stats(b_cln),
            "seed_res_055": dist_stats(r055),
            "seed_res_0473662": dist_stats(r4737),
            "c1_fixed_hit_dp_over_p": dist_stats(c1_arr),
        }

    all_c1 = np.concatenate(all_c1_rel_dp) if all_c1_rel_dp else np.array([])
    c1_med = float(np.median(all_c1)) if len(all_c1) > 0 else float("nan")
    circ_pass = (
        circ_n_paired_seeds > 0
        and circ_max_dr < 1e-12
        and circ_max_dchi2 < 1e-12
        and circ_max_dz < 1e-12
        and circ_charge_mismatches == 0
        and circ_seed_count_mismatches == 0
        and (len(all_c1) == 0 or abs(c1_med) < 0.001)
    )

    return {
        "available": True,
        "tag": "[REAL CALYPSO MC24 mr/integration]",
        "symmetric_skipped_events": {
            "n_configured": len(skipped_set),
            "n_excluded_seen_in_tuples": len(skipped_seen),
        },
        "per_dsid": per_dsid_l6,
        "circularity_proof_R0_vs_R4": {
            "n_paired_events": circ_n_paired_events,
            "n_paired_seeds": circ_n_paired_seeds,
            "max_abs_delta_r_taubin_mm": circ_max_dr,
            "max_abs_delta_chi2": circ_max_dchi2,
            "max_abs_delta_origin_z_mm": circ_max_dz,
            "charge_mismatches": circ_charge_mismatches,
            "seed_count_mismatches": circ_seed_count_mismatches,
            "c1_fixed_hit_smoothed_dp_over_p": dist_stats(all_c1),
            "pass_criteria": circ_pass,
        },
        "good_seed_conditioning_110051": {
            "unconditioned_R0": dist_stats(np.array(uncond_r0_tracks, dtype=float)),
            "unconditioned_R4": dist_stats(np.array(uncond_r4_tracks, dtype=float)),
            "good_seed_gate_R0_055T": dist_stats(np.array(goodseed_r0_tracks, dtype=float)),
            "good_seed_gate_R4_0473662T": dist_stats(np.array(goodseed_r4_tracks, dtype=float)),
            "_raw_arrays": {
                "c1_rel_dp": all_c1,
                "uncond_r0": np.array(uncond_r0_tracks, dtype=float),
                "uncond_r4": np.array(uncond_r4_tracks, dtype=float),
                "goodseed_r0": np.array(goodseed_r0_tracks, dtype=float),
                "goodseed_r4": np.array(goodseed_r4_tracks, dtype=float),
                "seed_res_r0": np.concatenate(r0_seed_res_110051) if r0_seed_res_110051 else np.array([]),
                "seed_res_r4": np.concatenate(r4_seed_res_110051) if r4_seed_res_110051 else np.array([]),
            },
        },
    }


def plot_fig01(rk4_data: dict[str, Any], outdir: Path, pdf: PdfPages, fms: Any) -> dict[str, Any]:
    prof = rk4_data["profile_1d"]
    z = np.array([p["z"] for p in prof])
    bx0 = np.abs(np.array([p["bx_0_0"] for p in prof]))
    bx50 = np.abs(np.array([p["bx_50_0"] for p in prof]))
    bx80 = np.abs(np.array([p["bx_80_0"] for p in prof]))
    bx95 = np.abs(np.array([p["bx_95_0"] for p in prof]))
    by95 = np.abs(np.array([p["bx_0_95"] for p in prof]))
    tw = np.array([p["tent_w"] for p in prof])

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(11.0, 7.0), sharex=True, gridspec_kw={"height_ratios": [1.35, 1.0]}
    )

    dipoles = [(-1565.3, -65.3, "Upstream Dipole (1.5 m)"),
               (137.4, 1137.4, "Central Dipole (1.0 m)"),
               (1337.4, 2337.4, "Downstream Dipole (1.0 m)")]
    for z0, z1, lbl in dipoles:
        ax1.axvspan(z0, z1, color="faser:sky", alpha=0.22, zorder=0)
        ax2.axvspan(z0, z1, color="faser:sky", alpha=0.18, zorder=0)
        ax1.text(0.5 * (z0 + z1), 0.672, lbl, ha="center", va="top", fontsize=8.4, color="faser:tango-blue", fontweight="bold")

    stations = [(-1860.15, "IFT", 0.595), (47.4, "S1", 0.595), (1237.4, "S2", 0.595), (2427.4, "S3", 0.595)]
    for zs, slbl, ylbl in stations:
        ax1.axvline(zs, color="faser:red", ls="--", lw=1.1, alpha=0.85)
        ax2.axvline(zs, color="faser:red", ls="--", lw=1.1, alpha=0.85)
        ax1.text(zs + 25, ylbl, slbl, color="faser:tango-red", fontsize=8.8, fontweight="bold")

    ax1.plot(z, bx0, color="black", lw=2.1, label=r"On-axis $(x_F, y_F) = (0, 0)$ mm")
    ax1.plot(z, bx50, color="faser:blue", lw=1.4, ls="--", label=r"$(50, 0)$ mm ($<0.01\%$ flat)")
    ax1.plot(z, bx80, color="faser:green", lw=1.4, ls="-.", label=r"$(80, 0)$ mm ($-0.45\%$)")
    ax1.plot(z, bx95, color="faser:red", lw=1.6, ls=":", label=r"$(95, 0)$ mm ($-5.36\%$ Halbach edge)")
    ax1.plot(z, by95, color="faser:purple", lw=1.4, ls="--", label=r"$(0, 95)$ mm ($+0.87\%$ Halbach saddle)")
    ax1.axhline(0.55, color="faser:gray", ls=":", lw=1.1, label="Nominal uniform 0.550 T")
    ax1.set_ylabel(r"$|B_{x,F}(x_F, y_F, z_F)|$ [T]")
    ax1.set_ylim(0.0, 0.70)
    ax1.legend(loc="lower left", ncol=2, frameon=True, framealpha=0.94, fontsize=8.2)
    fms.draw_faser_label(ax=ax1, status="Simulation Internal", loc="outside", fontsize=11.5)
    ax1.text(
        1.0, 1.025,
        r"FASERNU-04 Field Profile & Green's Tent Kernel [ANALYTICAL REF] (Frame $F$)",
        transform=ax1.transAxes, ha="right", va="bottom", fontsize=9.8,
    )

    ax2.plot(z, tw, color="faser:blue", lw=2.1, label=r"Normalized Tent Kernel $W_3(z)/L = \min(z-z_1, z_3-z)/L$")
    ax2.fill_between(z, 0, tw * bx0 / 0.568, color="faser:sky", alpha=0.35,
                     label=r"Weighted Field Contribution $W_3(z)\,|B_x(0,0,z)| / (L\,B_{\mathrm{core}})$")
    boxcar_frac = rk4_data["constants"]["boxcar_tent_fraction"]
    ax2.text(
        -1780, 0.14,
        f"Exact Boxcar Filling Factor (S1-S3):\n"
        f"$\\frac{{1}}{{L^2}}\\int_{{mag}} W_3(z)\\,dz = \\frac{{1,180,000}}{{1,416,100}} = {boxcar_frac*100:.2f}\\%$\n"
        f"$0.5680\\,\\mathrm{{T}} \\times {boxcar_frac:.6f} = 0.473300\\,\\mathrm{{T}}$\n"
        f"+ Fringe + 9-pt + CODATA $c/0.3 \\Rightarrow 0.473637\\,\\mathrm{{T}}$",
        fontsize=8.5, va="bottom",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="white", alpha=0.92, edgecolor="faser:existing-edge"),
    )
    ax2.set_xlabel(r"Physical FASER Longitudinal Coordinate $z_F$ [mm]")
    ax2.set_ylabel(r"Normalized Kernel Weight")
    ax2.set_xlim(-1950, 2550)
    ax2.set_ylim(0.0, 1.14)
    ax2.legend(loc="upper left", frameon=True, framealpha=0.92)

    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(outdir / f"fig01_field_profile_and_tent_kernel.{ext}", dpi=300)
    pdf.savefig(fig)
    plt.close(fig)
    return {
        "fig01_field_profile_1d": {
            "source": "FaserFieldTable_v2.root [ANALYTICAL REFERENCE]",
            "frame": "Physical FASER frame F (x_F, y_F, z_F) [mm, T]",
            "n_points": int(len(z)),
            "z_mm": [float(v) for v in z],
            "abs_bx_0_0_T": [float(v) for v in bx0],
            "abs_bx_50_0_T": [float(v) for v in bx50],
            "abs_bx_80_0_T": [float(v) for v in bx80],
            "abs_bx_95_0_T": [float(v) for v in bx95],
            "abs_bx_0_95_T": [float(v) for v in by95],
            "tent_weight": [float(v) for v in tw],
        }
    }


def plot_fig02(rk4_data: dict[str, Any], outdir: Path, pdf: PdfPages, fms: Any) -> dict[str, Any]:
    wf = rk4_data["waterfall_6digit"]
    short_labels = [
        "Nominal\nTDR\n(c=0.3)",
        "Halbach\nCore\nPeak",
        "Station-\nDipole\nGaps",
        "Real\nFringe\n(3-pt)",
        "9-pt\n±30 mm\nTaubin",
        "CODATA\nc / 0.3\nRatio",
        "Inner-Bore\nr≤60 mm\nAverage",
        "Historical\n110051 f00\nMedian",
    ]
    vals = [w["B_eff_T"] for w in wf]
    deltas = [w["delta_uT"] for w in wf]

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(12.6, 5.4), gridspec_kw={"width_ratios": [1.65, 1.0]}
    )

    x = np.arange(len(vals))
    colors = [
        "faser:gray", "faser:blue", "faser:red", "faser:green",
        "faser:sky", "faser:orange", "faser:purple", "black",
    ]
    bars = ax1.bar(x, vals, width=0.66, color=colors, edgecolor="black", linewidth=0.7)
    for i, (b, v, d) in enumerate(zip(bars, vals, deltas)):
        ax1.text(b.get_x() + b.get_width() / 2, v + 0.003, f"{v:.6f} T", ha="center", va="bottom",
                 fontsize=7.3, fontweight="bold")
        if i > 0:
            sign = "+" if d >= 0 else ""
            unit_lbl = f"{sign}{d/1e3:.1f} mT" if abs(d) >= 1000 else f"{sign}{d:.0f} µT"
            ax1.text(b.get_x() + b.get_width() / 2, v - 0.015, unit_lbl, ha="center", va="top",
                     fontsize=6.9, color="white", fontweight="bold")
    ax1.axhline(EXP_B_T, color="black", ls="--", lw=1.0, alpha=0.7)
    ax1.set_xticks(x)
    ax1.set_xticklabels(short_labels, fontsize=7.9)
    ax1.set_ylim(0.42, 0.598)
    ax1.set_ylabel(r"Effective Magnetic Field $B_{\mathrm{eff}}$ [T]")
    fms.draw_faser_label(ax=ax1, status="Simulation Internal", loc="outside", fontsize=11.0)
    ax1.set_title("(A) 6-Digit Accounting [ANALYTICAL REF]", loc="right", fontsize=10.2)

    zx = np.arange(6)
    zvals = vals[2:]
    zlabels = short_labels[2:]
    zcolors = colors[2:]
    offsets = [(18, -14), (-6, 10), (4, 10), (0, -16), (0, 10), (-12, -16)]
    ax2.plot(zx, zvals, "o-", color="black", lw=1.8, ms=7)
    for xi, zv, zc, off in zip(zx, zvals, zcolors, offsets):
        ax2.plot(xi, zv, "o", color=zc, ms=9, zorder=5)
        ax2.annotate(f"{zv:.6f} T", (xi, zv), textcoords="offset points",
                     xytext=off, ha="center", fontsize=7.8, fontweight="bold")
    ax2.axhline(EXP_B_T, color="black", ls="--", lw=1.0, alpha=0.6, label=f"110051 f00 ref: {EXP_B_T:.6f} T")
    ax2.set_xticks(zx)
    ax2.set_xticklabels(zlabels, fontsize=7.6)
    ax2.set_xlim(-0.55, 5.55)
    ax2.set_ylim(0.4730, 0.4743)
    ax2.set_ylabel(r"Zoomed $B_{\mathrm{eff}}$ [T]")
    ax2.set_title("(B) Sub-mT Resolution Closure (±8 µT, 0.0017%)", fontsize=10.2)
    ax2.legend(loc="lower right", fontsize=8.0, frameon=True)

    fig.suptitle(
        "Parameter-Free Physical Origin of Effective Field 0.473662 T  (FASERNU-04, Physical Frame F)",
        fontsize=11.5, y=1.04,
    )
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(outdir / f"fig02_bfield_waterfall_6digits.{ext}", dpi=300)
    pdf.savefig(fig)
    plt.close(fig)
    return {
        "fig02_waterfall_6digit": {
            "source": "FaserFieldTable_v2.root [ANALYTICAL REFERENCE]",
            "steps": [
                {"label": lbl.replace("\n", " "), "B_eff_T": float(v), "delta_uT": float(d)}
                for lbl, v, d in zip(short_labels, vals, deltas)
            ],
        }
    }


def plot_fig03(
    rk4_data: dict[str, Any],
    acts_l4: dict[str, Any] | None,
    acts_l5: dict[str, Any] | None,
    l6_data: dict[str, Any],
    outdir: Path,
    pdf: PdfPages,
    fms: Any,
) -> dict[str, Any]:
    l_all = rk4_data["ladder_10k_all_r100"]

    labels = [
        "L1: Uniform 0.55T\n(3-pt Helix)",
        "L2: Uniform 0.55T\n(9-pt ±30mm)",
        "L3a: Top-Hat\n0.550T + Gaps",
        "L3b: Top-Hat\n0.568T + Gaps",
        "L4: 3D Field\n(RK4 9-pt)",
        "L4: 3D Field\n(Green Tent)",
    ]
    meds = [
        l_all["L1_uniform055_3pt_T"]["median"],
        l_all["L2_uniform055_9pt_T"]["median"],
        l_all["L3_tophat055_9pt_T"]["median"],
        l_all["L3_tophat0568_9pt_T"]["median"],
        l_all["L4_rk4_9pt_T"]["median"],
        l_all["L4_green_T"]["median"],
    ]
    errs = [
        l_all["L1_uniform055_3pt_T"]["iqr68"],
        l_all["L2_uniform055_9pt_T"]["iqr68"],
        l_all["L3_tophat055_9pt_T"]["iqr68"],
        l_all["L3_tophat0568_9pt_T"]["iqr68"],
        l_all["L4_rk4_9pt_T"]["iqr68"],
        l_all["L4_green_T"]["iqr68"],
    ]
    bar_colors = ["faser:gray", "faser:gray", "faser:orange", "faser:orange", "faser:blue", "faser:sky"]

    if acts_l4 is not None:
        labels.append("L4: 3D Field\n(ACTS EigenStepper)")
        meds.append(acts_l4["summary_r100"]["bActs_9pt_T"]["median"])
        errs.append(acts_l4["summary_r100"]["bActs_9pt_T"]["iqr68"])
        bar_colors.append("faser:tango-blue")

    if acts_l5 is not None and acts_l5.get("bL5_local_p_le_500_T", {}).get("n", 0) > 0:
        labels.append("L5: 18 Wafers 80µm\n+Real SegFit/Seed")
        meds.append(acts_l5["bL5_local_p_le_500_T"]["median"])
        errs.append(acts_l5["bL5_local_p_le_500_T"]["iqr68"])
        bar_colors.append("faser:green")

    if l6_data.get("available"):
        per_d = l6_data.get("per_dsid", {})
        if "110051" in per_d and per_d["110051"]["b_local_unradiated_T"].get("finite_entries", 0) > 0:
            labels.append("L6: Real MC24\n110051 e± (clean)")
            meds.append(per_d["110051"]["b_local_unradiated_T"]["median"])
            errs.append(per_d["110051"]["b_local_unradiated_T"]["iqr68"])
            bar_colors.append("faser:purple")
        if "100116" in per_d and per_d["100116"]["b_local_raw_T"].get("finite_entries", 0) > 0:
            labels.append("L6: Real MC24\n100116 μ+ (p_prod)")
            meds.append(per_d["100116"]["b_local_raw_T"]["median"])
            errs.append(per_d["100116"]["b_local_raw_T"]["iqr68"])
            bar_colors.append("faser:red")

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(13.2, 5.6), gridspec_kw={"width_ratios": [1.55, 1.0]}
    )

    y = np.arange(len(labels))
    ax1.errorbar(meds, y, xerr=errs, fmt="o", color="black", ecolor="faser:gray", capsize=3.5, lw=1.4, ms=6)
    for yi, m, err, c in zip(y, meds, errs, bar_colors):
        ax1.plot(m, yi, "o", color=c, ms=8.5, zorder=5)
        ax1.text(
            m + max(err, 0.002) + 0.0025, yi, f"{m:.5f} T",
            va="center", ha="left", fontsize=7.9, fontweight="bold",
            bbox=dict(facecolor="white", edgecolor="none", pad=0.6, alpha=0.88),
            zorder=6,
        )
    ax1.axvline(OFFICIAL_B_T, color="faser:red", ls=":", lw=1.3, label="Legacy 0.550 T")
    ax1.axvline(EXP_B_T, color="faser:green", ls="--", lw=1.4, label="Effective 0.473662 T")
    ax1.set_yticks(y)
    ax1.set_yticklabels(labels, fontsize=8.2)
    ax1.invert_yaxis()
    ax1.set_xlim(0.445, 0.592)
    ax1.set_xlabel(r"Median $B_{\mathrm{local}} = p_{\mathrm{ref}} / (0.3\times 10^{-3}\,R_{\mathrm{Taubin}})$ [T]  ($\pm\mathrm{IQR}_{68}$)")
    fms.draw_faser_label(ax=ax1, status="Simulation Internal", loc="outside", fontsize=11.0)
    ax1.set_title("(A) Six-Level Ladder (L1–L5 [DIAG] + L6 [MC24])", loc="right", fontsize=10.0)
    ax1.legend(loc="center right", fontsize=8.2, frameon=True)

    topo_labels = [
        "3-Station\nS1+S2+S3\n(9-pt)",
        "4-Station IFT\nS0+S1+S2+S3\n(12-pt)",
        "2-Station Up\nS1+S2\n(6-pt)",
        "2-Station Dn\nS2+S3\n(6-pt)",
    ]
    rk4_topos = [
        l_all["L4_rk4_9pt_T"]["median"],
        l_all["station4_IFT_12pt_T"]["median"],
        l_all["station2_S1S2_6pt_T"]["median"],
        l_all["station2_S2S3_6pt_T"]["median"],
    ]
    acts_topos: list[float] | None = None
    tx = np.arange(len(topo_labels))
    w = 0.34
    ax2.bar(tx - w / 2, rk4_topos, width=w, color="faser:blue", edgecolor="black", lw=0.6, label="Standalone RK4 [ANALYTICAL REF]")
    if acts_l4 is not None:
        s4 = acts_l4["summary_r100"]
        acts_topos = [
            s4["bActs_9pt_T"]["median"],
            s4["bActs_4st_12pt_T"]["median"],
            s4["bActs_2st_S1S2_6pt_T"]["median"],
            s4["bActs_2st_S2S3_6pt_T"]["median"],
        ]
        ax2.bar(tx + w / 2, acts_topos, width=w, color="faser:green", edgecolor="black", lw=0.6, label="Real ACTS EigenStepper [DIAG]")
        ppm_med = s4["ppm_acts_vs_rk4_9pt"]["median"]
        ppm_iqr = s4["ppm_acts_vs_rk4_9pt"]["iqr68"]
        ax2.text(
            0.03, 0.78,
            f"L4 ACTS vs RK4 (10k rays):\nmed = {ppm_med:+.1f} ppm\nIQR68 = {ppm_iqr:.1f} ppm",
            transform=ax2.transAxes, va="top", fontsize=7.9,
            bbox=dict(boxstyle="round,pad=0.28", facecolor="#f0fdf4", edgecolor="faser:green"),
        )
    for xi, val in zip(tx, rk4_topos):
        rel = 100.0 * (val / rk4_topos[0] - 1.0)
        ax2.text(xi, val + 0.0005, f"{val:.4f} T\n({rel:+.2f}%)", ha="center", va="bottom", fontsize=7.8, fontweight="bold")
    ax2.axhline(EXP_B_T, color="black", ls="--", lw=1.0, alpha=0.6)
    ax2.set_xticks(tx)
    ax2.set_xticklabels(topo_labels, fontsize=8.0)
    ax2.set_ylim(0.467, 0.492)
    ax2.set_ylabel(r"Effective Field $B_{\mathrm{eff}}$ [T]")
    ax2.set_title("(B) Topology Generalization: 3-st vs 4-st IFT vs 2-st", fontsize=10.2)
    ax2.legend(loc="upper right", fontsize=7.6, frameon=True)

    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(outdir / f"fig03_six_level_ladder_closure.{ext}", dpi=300)
    pdf.savefig(fig)
    plt.close(fig)
    return {
        "fig03_six_level_ladder": {
            "levels": [
                {"label": lbl.replace("\n", " "), "median_T": float(m), "iqr68_T": float(e)}
                for lbl, m, e in zip(labels, meds, errs)
            ],
            "topologies": [
                {
                    "topology": tlbl.replace("\n", " "),
                    "rk4_B_eff_T": float(rv),
                    "acts_B_eff_T": float(acts_topos[i]) if acts_topos is not None else None,
                }
                for i, (tlbl, rv) in enumerate(zip(topo_labels, rk4_topos))
            ],
        }
    }


def plot_fig04(l6_data: dict[str, Any], outdir: Path, pdf: PdfPages, fms: Any) -> dict[str, Any]:
    """Plot R0 vs R4 0-ULP non-circularity proof and good-seed selection-conditioning panel."""
    bin_counts: dict[str, Any] = {}
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.0, 5.3))

    if not l6_data.get("available"):
        ax1.text(0.5, 0.5, "Pending S11-B1/B2 Shared Tuples\nfor L6 Circularity Proof",
                 ha="center", va="center", fontsize=12)
        ax2.text(0.5, 0.5, "Pending S11-B2 110051 Shared Tuples\nfor Good-Seed Conditioning Panel",
                 ha="center", va="center", fontsize=12)
        fms.draw_faser_label(ax=ax1, status="Simulation Internal", loc="outside", fontsize=11.0)
        fig.tight_layout()
        for ext in ("png", "pdf"):
            fig.savefig(outdir / f"fig04_non_circularity_proof.{ext}", dpi=300)
        pdf.savefig(fig)
        plt.close(fig)
        return bin_counts

    circ = l6_data["circularity_proof_R0_vs_R4"]
    raw = l6_data["good_seed_conditioning_110051"]["_raw_arrays"]
    c1_dp = raw["c1_rel_dp"]

    edges_c1 = np.linspace(-0.01, 0.01, 81)
    if len(c1_dp) > 0:
        ax1.hist(c1_dp * 100.0, bins=edges_c1 * 100.0, color="faser:blue", alpha=0.72, edgecolor="black", lw=0.35)
        med_pct = float(np.median(c1_dp) * 100.0)
        iqr_pct = float(0.5 * (np.quantile(c1_dp, 0.84) - np.quantile(c1_dp, 0.16)) * 100.0)
        ax1.axvline(med_pct, color="faser:red", ls="--", lw=1.6, label=f"Median = {med_pct:+.4f}%, IQR68 = {iqr_pct:.4f}%")
        bin_counts["fig04_panelA_c1_fixed_hit_dp"] = make_hist_record(
            c1_dp, edges_c1, "C1 fixed-hit (p_R4 - p_R0)/p_R0",
            "Matched Good95 exact same hit_hash64 (R0 vs R4)",
            "Rotated ACTS frame A (FASERNU-04)", "Pairwise R4 vs R0", "dimensionless",
        )
    ax1.set_yscale("log")
    ax1.set_xlabel(r"Fixed-Hit (C1) Post-CKF Track Shift $(p_{R4} - p_{R0})/p_{R0}$ [%]")
    ax1.set_ylabel("Paired Tracks / Bin (log)")
    fms.draw_faser_label(ax=ax1, status="Simulation Internal", loc="outside", fontsize=11.0)
    ax1.set_title("(A) R0 vs R4 Non-Circularity [REAL CALYPSO]", loc="right", fontsize=10.0)
    ax1.legend(loc="upper right", fontsize=8.2, frameon=True)
    ax1.text(
        0.03, 0.96,
        f"Seed-Level Exact 0-ULP Invariance:\n"
        f"  Paired events: {circ['n_paired_events']:,}\n"
        f"  Paired seeds:  {circ['n_paired_seeds']:,}\n"
        f"  max |ΔR_taubin| = {circ['max_abs_delta_r_taubin_mm']:.1e} mm\n"
        f"  max |Δchi2|     = {circ['max_abs_delta_chi2']:.1e}\n"
        f"  max |Δorigin_z| = {circ['max_abs_delta_origin_z_mm']:.1e} mm\n"
        f"  Δcharge / ΔN    = {circ['charge_mismatches']} / {circ['seed_count_mismatches']}",
        transform=ax1.transAxes, va="top", fontsize=7.8, family="monospace",
        bbox=dict(boxstyle="round,pad=0.30", facecolor="white", alpha=0.92, edgecolor="faser:existing-edge"),
    )

    edges_res = np.linspace(-0.8, 0.8, 81)
    u_r0 = raw["uncond_r0"]
    u_r4 = raw["uncond_r4"]
    g_r0 = raw["goodseed_r0"]
    g_r4 = raw["goodseed_r4"]
    if len(u_r0) > 0:
        ax2.hist(u_r0, bins=edges_res, density=True, histtype="step", lw=1.7, color="faser:gray",
                 label=f"R0 (0.55 T) Unconditioned (med={np.median(u_r0)*100:+.2f}%)")
        ax2.hist(u_r4, bins=edges_res, density=True, histtype="step", lw=1.7, ls="--", color="faser:blue",
                 label=f"R4 (0.4737 T) Unconditioned (med={np.median(u_r4)*100:+.2f}%)")
        bin_counts["fig04_panelB_uncond_r0"] = make_hist_record(
            u_r0, edges_res, "110051 R0 (0.55T) Unconditioned",
            "110051 Good95 matched", "Rotated ACTS frame A", "p_prod (t_p_extrap)", "dimensionless",
        )
        bin_counts["fig04_panelB_uncond_r4"] = make_hist_record(
            u_r4, edges_res, "110051 R4 (0.473662T) Unconditioned",
            "110051 Good95 matched", "Rotated ACTS frame A", "p_prod (t_p_extrap)", "dimensionless",
        )
    if len(g_r0) > 0:
        ax2.hist(g_r0, bins=edges_res, density=True, histtype="stepfilled", alpha=0.24, color="faser:red",
                 edgecolor="faser:red", lw=1.5,
                 label=f"R0 + good-seed |r_seed|<0.1 (med={np.median(g_r0)*100:+.2f}%, BIAS!)")
        bin_counts["fig04_panelB_goodseed_r0"] = make_hist_record(
            g_r0, edges_res, "110051 R0 (0.55T) + good-seed |r_seed|<0.1",
            "110051 Good95 matched, |p_seed(0.55T)/p_truth - 1| < 0.10",
            "Rotated ACTS frame A", "p_prod (t_p_extrap)", "dimensionless",
        )
    if len(g_r4) > 0:
        ax2.hist(g_r4, bins=edges_res, density=True, histtype="step", lw=1.8, color="faser:green",
                 label=f"R4 + good-seed |r_seed|<0.1 (med={np.median(g_r4)*100:+.2f}%)")
        bin_counts["fig04_panelB_goodseed_r4"] = make_hist_record(
            g_r4, edges_res, "110051 R4 (0.473662T) + good-seed |r_seed|<0.1",
            "110051 Good95 matched, |p_seed(0.473662T)/p_truth - 1| < 0.10",
            "Rotated ACTS frame A", "p_prod (t_p_extrap)", "dimensionless",
        )
    ax2.axvline(0.0, color="black", ls=":", lw=1.1)
    ax2.set_ylim(0.0, ax2.get_ylim()[1] * 1.24)
    ax2.set_xlabel(r"Post-CKF Track Momentum Residual $(p_{\mathrm{reco}} - p_{\mathrm{truth}}) / p_{\mathrm{truth}}$")
    ax2.set_ylabel("Normalized Density")
    ax2.set_title("(B) Selection-Conditioning Trap: Good-Seed Gate (110051 e±)", fontsize=10.2)
    ax2.legend(loc="upper left", fontsize=7.8, frameon=True)

    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(outdir / f"fig04_non_circularity_proof.{ext}", dpi=300)
    pdf.savefig(fig)
    plt.close(fig)
    return bin_counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 11 Task 1 root-cause analysis & figures")
    parser.add_argument("--outdir", type=Path, default=DEFAULT_TASK1_DIR)
    parser.add_argument("--tuples-dir", type=Path, default=DEFAULT_TUPLES_DIR)
    parser.add_argument("--skipped-events", type=Path, default=DEFAULT_SKIPPED_EVENTS_JSON)
    parser.add_argument("--dsids", type=str, default="110051,110033,100116,100117,100044")
    parser.add_argument("--ladder-only", action="store_true")
    args = parser.parse_args()
    dsids = tuple(x.strip() for x in args.dsids.split(",") if x.strip())
    skipped_events = load_skipped_events(args.skipped_events)

    fms = set_pub_style()
    args.outdir.mkdir(parents=True, exist_ok=True)

    rk4_path = args.outdir / "rk4_field_reference.json"
    if not rk4_path.exists():
        raise FileNotFoundError(f"Missing {rk4_path}; run rk4_field_reference first.")
    rk4_data = json.loads(rk4_path.read_text())

    l4_path = args.outdir / "acts_l4_closure.json"
    acts_l4 = json.loads(l4_path.read_text()) if l4_path.exists() else None

    l5_path = args.outdir / "acts_l5_wafer_seeds.json"
    acts_l5 = json.loads(l5_path.read_text()) if l5_path.exists() else None

    l6_data = (
        {"available": False, "reason": "ladder-only mode"}
        if args.ladder_only
        else analyze_l6_and_circularity(args.tuples_dir, dsids=dsids, skipped_events=skipped_events)
    )

    report_pdf = args.outdir / "task01_bfield_report.pdf"
    bin_counts: dict[str, Any] = {
        "task": "Stage 11 Task 1: Effective B-Field Root Cause & Non-Circularity",
        "frame": "Physical FASER frame F (x_F, y_F, z_F) [mm, T, GeV] & Rotated ACTS frame A",
    }

    with PdfPages(report_pdf) as pdf:
        bin_counts.update(plot_fig01(rk4_data, args.outdir, pdf, fms))
        bin_counts.update(plot_fig02(rk4_data, args.outdir, pdf, fms))
        bin_counts.update(plot_fig03(rk4_data, acts_l4, acts_l5, l6_data, args.outdir, pdf, fms))
        bin_counts.update(plot_fig04(l6_data, args.outdir, pdf, fms))

    # Strip internal numpy arrays before JSON serialization
    l6_clean = json.loads(
        json.dumps(
            {
                k: (
                    {sk: sv for sk, sv in v.items() if sk != "_raw_arrays"}
                    if isinstance(v, dict)
                    else v
                )
                for k, v in l6_data.items()
            }
        )
    )

    # Compute physics closure pass check
    on_axis_max_ppm = max(
        abs(b["ppm_rk4_vs_green"]) for b in rk4_data["on_axis_benchmarks"] if b["p_GeV"] >= 20.0
    )
    acts_vs_rk4_ppm = (
        abs(acts_l4["summary_r100"]["ppm_acts_vs_rk4_9pt"]["median"]) if acts_l4 else float("nan")
    )
    wf_inner = rk4_data["waterfall_6digit"][6]["B_eff_T"]
    wf_rel_err_pct = 100.0 * abs(wf_inner - EXP_B_T) / EXP_B_T

    summary = {
        "task": "Stage 11 Task 1 — Effective B-Field Calibration Validity & Root Cause",
        "frame": "Physical FASER frame F (x_F, y_F, z_F) [mm, T, GeV] & Rotated ACTS frame A",
        "tags": {
            "L1_to_L5": "[CONTROLLED LADDER DIAGNOSTIC] [ANALYTICAL REFERENCE]",
            "L6": "[REAL CALYPSO MC24 mr/integration]",
        },
        "waterfall_6digit": rk4_data["waterfall_6digit"],
        "constants": rk4_data["constants"],
        "closure_checks": {
            "on_axis_rk4_vs_green_max_ppm_p_ge_20": on_axis_max_ppm,
            "acts_vs_rk4_9pt_median_ppm": acts_vs_rk4_ppm,
            "waterfall_inner_bore_T": wf_inner,
            "historical_110051_T": EXP_B_T,
            "waterfall_rel_diff_pct": wf_rel_err_pct,
            "physics_closure_pass": bool(
                on_axis_max_ppm < 50.0
                and wf_rel_err_pct < 0.02
                and (acts_l4 is None or acts_vs_rk4_ppm < 50.0)
            ),
        },
        "ladder_rk4_r100": rk4_data["ladder_10k_all_r100"],
        "ladder_rk4_r60": rk4_data["ladder_10k_inner_r60"],
        "ladder_acts_l4": acts_l4["summary_r100"] if acts_l4 else None,
        "ladder_acts_l5": {
            k: v for k, v in acts_l5.items() if k != "loaded_libraries"
        } if acts_l5 else None,
        "l6_mc24_and_circularity": l6_clean,
        "figures": [
            "fig01_field_profile_and_tent_kernel.{png,pdf}",
            "fig02_bfield_waterfall_6digits.{png,pdf}",
            "fig03_six_level_ladder_closure.{png,pdf}",
            "fig04_non_circularity_proof.{png,pdf}",
            "task01_bfield_report.pdf",
        ],
    }

    (args.outdir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (args.outdir / "bin_counts.json").write_text(json.dumps(bin_counts, indent=2) + "\n")
    print(f"[task1_bfield_rootcause] Wrote summary.json, bin_counts.json, and 4 figures -> {args.outdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
