#!/usr/bin/env python3
"""Compact Stage 5B (V3) Cross-Frame POOL-to-Ntuple Matrix, Mixed Input, POCA &
§2.5d NtupleDumper Track-Indexing Verifier.

Verifies:
  1. Single-file 3 producers (`master`, `cand_unrot_legacy` exact default CLI, `cand_rot_tuned`)
     x 2 candidate reader frames (`unrot` default CLI vs `rot --geometryRotation`) x 4 modes
     (`3st_fwd`, `3st_bwd`, `4st_fwd`, `4st_bwd`): exact physical track identity, extrapolation
     closure, and POCA vertex closure.
  2. Mixed input list (`master + cand_unrot_legacy + cand_rot_tuned` in ONE ntuple job) read in
     both frames across all 4 modes: total entries == 3 * N_events, slice-vs-standalone exact
     identity, and cross-frame exact identity.
  3. POOL 5x5 covariance persistence & cross-reader bit-identity (and default `COOL` MaterialSource).
  4. NEW (§2.5d) NtupleDumperAlg track-indexing contract on EVERY ntuple:
       - Presence of `Track_rawTrackIndex`, `Track_selectedHitSet`, `Track_selectedNMeasurements`,
         alongside legacy `Track_hitSet`, `Track_nMeasurements`, `longTracks`.
       - Per-event invariants:
           * len(Track_hitSet) == len(Track_nMeasurements)
           * len(Track_rawTrackIndex) == len(Track_selectedHitSet)
             == len(Track_selectedNMeasurements) == longTracks
           * For all k in [0, longTracks):
               r = Track_rawTrackIndex[k] < len(Track_hitSet)
               Track_selectedHitSet[k] == Track_hitSet[r]
               Track_selectedNMeasurements[k] == Track_nMeasurements[r]
       - Cross-frame readback parity (`unrot` vs `rot`) on all 5 indexing branches!
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import socket
import sys
from typing import Any

import numpy as np
import uproot

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from config import (  # noqa: E402
    EXTRAP_TARGETS,
    FINAL_SHA,
    SENTINEL_LIMIT,
    STAGE5_MT_COLLECTIONS,
    V3_PRODUCERS,
    atomic_write_json,
    parse_reco_log,
)

MODES = ("3st_fwd", "3st_bwd", "4st_fwd", "4st_bwd")

EXACT_TRACK_BRANCHES = (
    "Track_x0",
    "Track_y0",
    "Track_z0",
    "Track_px0",
    "Track_py0",
    "Track_pz0",
    "Track_p0",
    "Track_x1",
    "Track_y1",
    "Track_z1",
    "Track_px1",
    "Track_py1",
    "Track_pz1",
    "Track_p1",
    "Track_charge",
    "Track_Chi2",
    "Track_nDoF",
    "Track_nLayers",
    "Track_r_atMaxRadius",
    "Track_x_atMaxRadius",
    "Track_y_atMaxRadius",
    "Track_z_atMaxRadius",
)

INDEXING_BRANCHES = (
    "Track_hitSet",
    "Track_nMeasurements",
    "Track_rawTrackIndex",
    "Track_selectedHitSet",
    "Track_selectedNMeasurements",
)

VERTEX_BRANCHES = (
    "vertex_x",
    "vertex_y",
    "vertex_z",
    "vertex_chi2",
    "vertex_px0",
    "vertex_py0",
    "vertex_pz0",
    "vertex_p0",
    "vertex_px1",
    "vertex_py1",
    "vertex_pz1",
    "vertex_p1",
)


def _load_ntuple(fpath: Path) -> dict[str, Any]:
    with uproot.open(fpath) as rf:
        if "nt" not in rf:
            raise RuntimeError(f"Missing TTree 'nt' in {fpath}")
        tree = rf["nt"]
        avail = set(tree.keys())
        want = ["eventID", "longTracks"] + list(EXACT_TRACK_BRANCHES)
        for b in INDEXING_BRANCHES + ("Track_PropagationError",):
            if b in avail:
                want.append(b)
        for tgt in EXTRAP_TARGETS:
            for qty in ("X", "Y", "ThetaX", "ThetaY"):
                bn = f"Track_{qty}_at{tgt}"
                if bn in avail:
                    want.append(bn)
        for vb in VERTEX_BRANCHES:
            if vb in avail:
                want.append(vb)
        data = tree.arrays(want, library="np")
    return data


def _slice_ntuple(data: dict[str, Any], lo: int, hi: int) -> dict[str, Any]:
    return {k: v[lo:hi] for k, v in data.items()}


def _check_indexing_invariants(data: dict[str, Any]) -> dict[str, Any]:
    """Verify §2.5d NtupleDumperAlg track-indexing contract on one ntuple."""
    missing = [b for b in INDEXING_BRANCHES if b not in data]
    if missing:
        return {
            "branches_present": False,
            "missing_branches": missing,
            "invariants_passed": False,
        }
    n_ent = int(len(data["eventID"]))
    n_raw_len_mismatch = 0
    n_sel_len_mismatch = 0
    n_oob_index = 0
    n_non_monotonic_index = 0
    n_hitset_mismatch = 0
    n_nmeas_mismatch = 0
    n_events_raw_gt_selected = 0
    n_selected_tracks_checked = 0
    n_raw_tracks_total = 0

    lt_arr = data["longTracks"]
    hs_arr = data["Track_hitSet"]
    nm_arr = data["Track_nMeasurements"]
    ri_arr = data["Track_rawTrackIndex"]
    sh_arr = data["Track_selectedHitSet"]
    sn_arr = data["Track_selectedNMeasurements"]

    for ev in range(n_ent):
        lt = int(lt_arr[ev])
        hs = hs_arr[ev]
        nm = nm_arr[ev]
        ri = ri_arr[ev]
        sh = sh_arr[ev]
        sn = sn_arr[ev]
        n_raw = len(hs)
        n_raw_tracks_total += n_raw
        if len(nm) != n_raw:
            n_raw_len_mismatch += 1
            continue
        if len(ri) != lt or len(sh) != lt or len(sn) != lt:
            n_sel_len_mismatch += 1
            continue
        if n_raw > lt:
            n_events_raw_gt_selected += 1
        prev_r = -1
        for k in range(lt):
            n_selected_tracks_checked += 1
            r = int(ri[k])
            if r <= prev_r:
                n_non_monotonic_index += 1
            prev_r = r
            if r < 0 or r >= n_raw:
                n_oob_index += 1
                continue
            if int(sh[k]) != int(hs[r]):
                n_hitset_mismatch += 1
            if int(sn[k]) != int(nm[r]):
                n_nmeas_mismatch += 1

    ok = (
        n_raw_len_mismatch == 0
        and n_sel_len_mismatch == 0
        and n_oob_index == 0
        and n_non_monotonic_index == 0
        and n_hitset_mismatch == 0
        and n_nmeas_mismatch == 0
    )
    return {
        "branches_present": True,
        "missing_branches": [],
        "n_events": n_ent,
        "n_raw_tracks_total": n_raw_tracks_total,
        "n_selected_tracks_checked": n_selected_tracks_checked,
        "n_events_raw_gt_selected": n_events_raw_gt_selected,
        "n_raw_len_mismatch": n_raw_len_mismatch,
        "n_sel_len_mismatch": n_sel_len_mismatch,
        "n_oob_index": n_oob_index,
        "n_non_monotonic_index": n_non_monotonic_index,
        "n_hitset_mismatch": n_hitset_mismatch,
        "n_nmeas_mismatch": n_nmeas_mismatch,
        "invariants_passed": ok,
    }


def _compare_pair(a: dict[str, Any], b: dict[str, Any], label: str) -> dict[str, Any]:
    n_a = int(len(a["eventID"]))
    n_b = int(len(b["eventID"]))
    if n_a != n_b:
        raise RuntimeError(f"[{label}] Entry count mismatch: {n_a} vs {n_b}")
    if not np.array_equal(a["eventID"], b["eventID"]):
        raise RuntimeError(f"[{label}] eventID mismatch!")
    if not np.array_equal(a["longTracks"], b["longTracks"]):
        raise RuntimeError(f"[{label}] longTracks mismatch!")

    n_tracks_total = 0
    max_exact_diff: dict[str, float] = {br: 0.0 for br in EXACT_TRACK_BRANCHES}
    max_slope_diff = {"tx0": 0.0, "ty0": 0.0, "tx1": 0.0, "ty1": 0.0}
    n_phys_violations = 0
    n_charge_mismatch = 0
    indexing_parity_mismatches: dict[str, int] = {br: 0 for br in INDEXING_BRANCHES}

    for ev in range(n_a):
        for ibr in INDEXING_BRANCHES:
            if ibr in a and ibr in b:
                va_i = np.asarray(a[ibr][ev], dtype=np.int64)
                vb_i = np.asarray(b[ibr][ev], dtype=np.int64)
                if not np.array_equal(va_i, vb_i):
                    indexing_parity_mismatches[ibr] += 1

        na_t = int(len(a["Track_p0"][ev]))
        nb_t = int(len(b["Track_p0"][ev]))
        if na_t != nb_t:
            raise RuntimeError(f"[{label}] ev {ev}: track count mismatch {na_t} vs {nb_t}")
        n_tracks_total += na_t
        if na_t == 0:
            continue

        for br in EXACT_TRACK_BRANCHES:
            va = np.asarray(a[br][ev], dtype=np.float64)
            vb = np.asarray(b[br][ev], dtype=np.float64)
            if not (np.all(np.isfinite(va)) and np.all(np.isfinite(vb))):
                n_phys_violations += 1
                continue
            d = float(np.max(np.abs(va - vb)))
            if d > max_exact_diff[br]:
                max_exact_diff[br] = d

        qa = np.asarray(a["Track_charge"][ev], dtype=np.int64)
        qb = np.asarray(b["Track_charge"][ev], dtype=np.int64)
        n_charge_mismatch += int(np.sum(qa != qb))

        for sfx in ("0", "1"):
            xa = np.asarray(a[f"Track_x{sfx}"][ev], dtype=np.float64)
            ya = np.asarray(a[f"Track_y{sfx}"][ev], dtype=np.float64)
            za = np.asarray(a[f"Track_z{sfx}"][ev], dtype=np.float64)
            pxa = np.asarray(a[f"Track_px{sfx}"][ev], dtype=np.float64)
            pya = np.asarray(a[f"Track_py{sfx}"][ev], dtype=np.float64)
            pza = np.asarray(a[f"Track_pz{sfx}"][ev], dtype=np.float64)
            pxb = np.asarray(b[f"Track_px{sfx}"][ev], dtype=np.float64)
            pyb = np.asarray(b[f"Track_py{sfx}"][ev], dtype=np.float64)
            pzb = np.asarray(b[f"Track_pz{sfx}"][ev], dtype=np.float64)

            if np.any(np.abs(xa) >= 250.0) or np.any(np.abs(ya) >= 250.0) or np.any((za < -2100.0) | (za > 2600.0)):
                n_phys_violations += 1
            if np.any(np.abs(pza) <= np.abs(pxa)):
                n_phys_violations += 1

            ok_z = (np.abs(pza) > 0.0) & (np.abs(pzb) > 0.0)
            if np.any(ok_z):
                dtx = float(np.max(np.abs(pxa[ok_z] / pza[ok_z] - pxb[ok_z] / pzb[ok_z])))
                dty = float(np.max(np.abs(pya[ok_z] / pza[ok_z] - pyb[ok_z] / pzb[ok_z])))
                max_slope_diff[f"tx{sfx}"] = max(max_slope_diff[f"tx{sfx}"], dtx)
                max_slope_diff[f"ty{sfx}"] = max(max_slope_diff[f"ty{sfx}"], dty)

    extrap_closure: dict[str, Any] = {}
    for tgt in EXTRAP_TARGETS:
        bx = f"Track_X_at{tgt}"
        by = f"Track_Y_at{tgt}"
        btx = f"Track_ThetaX_at{tgt}"
        bty = f"Track_ThetaY_at{tgt}"
        if bx not in a or bx not in b:
            continue
        dx_list: list[float] = []
        dy_list: list[float] = []
        dtx_list: list[float] = []
        dty_list: list[float] = []
        n_valid_a = n_valid_b = n_valid_both = n_sent_a = n_sent_b = 0
        for ev in range(n_a):
            xa, ya = a[bx][ev], a[by][ev]
            xb, yb = b[bx][ev], b[by][ev]
            txa, tya = a[btx][ev], a[bty][ev]
            txb, tyb = b[btx][ev], b[bty][ev]
            m_len = min(len(xa), len(xb))
            for i in range(m_len):
                va = math.isfinite(float(xa[i])) and math.isfinite(float(ya[i])) and abs(float(xa[i])) < SENTINEL_LIMIT and abs(float(ya[i])) < SENTINEL_LIMIT
                vb = math.isfinite(float(xb[i])) and math.isfinite(float(yb[i])) and abs(float(xb[i])) < SENTINEL_LIMIT and abs(float(yb[i])) < SENTINEL_LIMIT
                if va:
                    n_valid_a += 1
                else:
                    n_sent_a += 1
                if vb:
                    n_valid_b += 1
                else:
                    n_sent_b += 1
                if va and vb:
                    n_valid_both += 1
                    dx_list.append(abs(float(xa[i]) - float(xb[i])))
                    dy_list.append(abs(float(ya[i]) - float(yb[i])))
                    dtx_list.append(abs(float(txa[i]) - float(txb[i])))
                    dty_list.append(abs(float(tya[i]) - float(tyb[i])))
        extrap_closure[tgt] = {
            "n_valid_a": n_valid_a,
            "n_valid_b": n_valid_b,
            "n_valid_both": n_valid_both,
            "n_sent_a": n_sent_a,
            "n_sent_b": n_sent_b,
            "max_abs_dx_mm": float(max(dx_list)) if dx_list else None,
            "max_abs_dy_mm": float(max(dy_list)) if dy_list else None,
            "p99_abs_dx_mm": float(np.percentile(dx_list, 99.0)) if dx_list else None,
            "p99_abs_dy_mm": float(np.percentile(dy_list, 99.0)) if dy_list else None,
            "max_abs_dthetax_rad": float(max(dtx_list)) if dtx_list else None,
            "max_abs_dthetay_rad": float(max(dty_list)) if dty_list else None,
        }

    poca_closure: dict[str, Any] = {
        "n_valid_a": 0,
        "n_valid_b": 0,
        "n_valid_both": 0,
        "max_abs_dvx_mm": None,
        "max_abs_dvy_mm": None,
        "max_abs_dvz_mm": None,
        "max_abs_dchi2": None,
        "max_abs_dp0_MeV": None,
    }
    if all(vb in a and vb in b for vb in ("vertex_x", "vertex_y", "vertex_z", "vertex_chi2")):
        dvx, dvy, dvz, dvc, dp0 = [], [], [], [], []
        for ev in range(n_a):
            vxa, vya, vza, vca = float(a["vertex_x"][ev]), float(a["vertex_y"][ev]), float(a["vertex_z"][ev]), float(a["vertex_chi2"][ev])
            vxb, vyb, vzb, vcb = float(b["vertex_x"][ev]), float(b["vertex_y"][ev]), float(b["vertex_z"][ev]), float(b["vertex_chi2"][ev])
            has_2t = int(len(a["Track_p0"][ev])) >= 2
            oka = has_2t and all(math.isfinite(v) and abs(v) < SENTINEL_LIMIT for v in (vxa, vya, vza, vca)) and (vca >= 0.0) and (abs(vxa) + abs(vya) + abs(vza) > 0.0)
            okb = has_2t and all(math.isfinite(v) and abs(v) < SENTINEL_LIMIT for v in (vxb, vyb, vzb, vcb)) and (vcb >= 0.0) and (abs(vxb) + abs(vyb) + abs(vzb) > 0.0)
            if oka:
                poca_closure["n_valid_a"] += 1
            if okb:
                poca_closure["n_valid_b"] += 1
            if oka and okb:
                poca_closure["n_valid_both"] += 1
                dvx.append(abs(vxa - vxb))
                dvy.append(abs(vya - vyb))
                dvz.append(abs(vza - vzb))
                dvc.append(abs(vca - vcb))
                if "vertex_p0" in a and "vertex_p0" in b:
                    pa, pb = float(a["vertex_p0"][ev]), float(b["vertex_p0"][ev])
                    if math.isfinite(pa) and math.isfinite(pb):
                        dp0.append(abs(pa - pb))
        if dvx:
            poca_closure["max_abs_dvx_mm"] = float(max(dvx))
            poca_closure["max_abs_dvy_mm"] = float(max(dvy))
            poca_closure["max_abs_dvz_mm"] = float(max(dvz))
            poca_closure["max_abs_dchi2"] = float(max(dvc))
            poca_closure["p99_abs_dvz_mm"] = float(np.percentile(dvz, 99.0))
        if dp0:
            poca_closure["max_abs_dp0_MeV"] = float(max(dp0))

    worst_exact = max(max_exact_diff.values()) if max_exact_diff else 0.0
    worst_slope = max(max_slope_diff.values()) if max_slope_diff else 0.0
    idx_a = _check_indexing_invariants(a)
    idx_b = _check_indexing_invariants(b)
    idx_parity_ok = all(v == 0 for v in indexing_parity_mismatches.values())

    return {
        "n_events": n_a,
        "n_tracks_total": n_tracks_total,
        "n_phys_violations": n_phys_violations,
        "n_charge_mismatch": n_charge_mismatch,
        "worst_exact_branch_diff": worst_exact,
        "worst_slope_diff": worst_slope,
        "exact_branch_max_diffs": max_exact_diff,
        "slope_max_diffs": max_slope_diff,
        "exact_physical_identity": bool(
            worst_exact == 0.0 and worst_slope == 0.0 and n_charge_mismatch == 0 and n_phys_violations == 0
        ),
        "indexing_invariants_a": idx_a,
        "indexing_invariants_b": idx_b,
        "indexing_cross_frame_parity_mismatches": indexing_parity_mismatches,
        "indexing_all_ok": bool(idx_a["invariants_passed"] and idx_b["invariants_passed"] and idx_parity_ok),
        "extrapolation_closure": extrap_closure,
        "poca_closure": poca_closure,
    }


def _compare_pool_cov_pair(unrot_json: Path, rot_json: Path) -> dict[str, Any]:
    u = json.loads(unrot_json.read_text(encoding="utf-8"))
    r = json.loads(rot_json.read_text(encoding="utf-8"))
    out: dict[str, Any] = {}
    for col, su in u["collections"].items():
        sr = r["collections"][col]
        max_pos_diff = max_mom_diff = max_cov_diff = 0.0
        rec_u = su["sample_records"]
        rec_r = sr["sample_records"]
        n_cmp = min(len(rec_u), len(rec_r))
        for i in range(n_cmp):
            max_pos_diff = max(max_pos_diff, float(np.max(np.abs(np.array(rec_u[i]["pos"]) - np.array(rec_r[i]["pos"])))))
            max_mom_diff = max(max_mom_diff, float(np.max(np.abs(np.array(rec_u[i]["mom"]) - np.array(rec_r[i]["mom"])))))
            if rec_u[i]["cov_flat"] is not None and rec_r[i]["cov_flat"] is not None:
                max_cov_diff = max(
                    max_cov_diff,
                    float(np.max(np.abs(np.array(rec_u[i]["cov_flat"]) - np.array(rec_r[i]["cov_flat"])))),
                )
        out[col] = {
            "n_tracks": su["n_tracks"],
            "n_valid_phys": su["n_valid_phys"],
            "n_phys_violations": su["n_phys_violations"],
            "n_cov_5x5": su["n_cov_5x5"],
            "n_cov_finite": su["n_cov_finite"],
            "n_cov_symmetric": su["n_cov_symmetric"],
            "n_cov_pos_diag": su["n_cov_pos_diag"],
            "n_cov_psd": su["n_cov_psd"],
            "max_sym_err": su["max_sym_err"],
            "min_eig_ratio": su["min_eig_ratio"],
            "material_source_unrot": u.get("material_source_default"),
            "material_source_rot": r.get("material_source_default"),
            "reader_invariance_n_compared": n_cmp,
            "reader_invariance_max_pos_diff": max_pos_diff,
            "reader_invariance_max_mom_diff": max_mom_diff,
            "reader_invariance_max_cov_diff": max_cov_diff,
            "bit_identical_across_readers": bool(
                su["n_tracks"] == sr["n_tracks"]
                and max_pos_diff == 0.0
                and max_mom_diff == 0.0
                and max_cov_diff == 0.0
            ),
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Stage 5B (V3) cross-frame, mixed input & indexing.")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--nevents", type=int, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    single_matrix: dict[str, dict[str, Any]] = {}
    cached_single: dict[tuple[str, str, str], dict[str, Any]] = {}

    for prod in V3_PRODUCERS:
        single_matrix[prod] = {}
        for mode in MODES:
            f_unr = args.work_dir / f"phys_{prod}_unrot_{mode}.root"
            f_rot = args.work_dir / f"phys_{prod}_rot_{mode}.root"
            d_unr = _load_ntuple(f_unr)
            d_rot = _load_ntuple(f_rot)
            cached_single[(prod, "unrot", mode)] = d_unr
            cached_single[(prod, "rot", mode)] = d_rot
            single_matrix[prod][mode] = _compare_pair(
                d_unr, d_rot, label=f"{prod}:{mode}:unrot_vs_rot"
            )

    mixed_matrix: dict[str, Any] = {}
    for mode in MODES:
        fm_unr = args.work_dir / f"phys_mixed_unrot_{mode}.root"
        fm_rot = args.work_dir / f"phys_mixed_rot_{mode}.root"
        dm_unr = _load_ntuple(fm_unr)
        dm_rot = _load_ntuple(fm_rot)

        n_mix_u = int(len(dm_unr["eventID"]))
        n_mix_r = int(len(dm_rot["eventID"]))
        expected_mix = len(V3_PRODUCERS) * args.nevents
        if n_mix_u != expected_mix or n_mix_r != expected_mix:
            raise RuntimeError(
                f"Mixed {mode} entry count mismatch: unrot={n_mix_u}, rot={n_mix_r}, expected={expected_mix}"
            )

        mixed_vs_frame = _compare_pair(dm_unr, dm_rot, label=f"mixed:{mode}:unrot_vs_rot")
        slice_checks: dict[str, Any] = {}
        for idx, prod in enumerate(V3_PRODUCERS):
            lo = idx * args.nevents
            hi = (idx + 1) * args.nevents
            s_unr = _slice_ntuple(dm_unr, lo, hi)
            s_rot = _slice_ntuple(dm_rot, lo, hi)
            slice_checks[f"{prod}_unrot_vs_single"] = _compare_pair(
                s_unr, cached_single[(prod, "unrot", mode)], label=f"mixed_slice:{prod}:{mode}:unrot"
            )
            slice_checks[f"{prod}_rot_vs_single"] = _compare_pair(
                s_rot, cached_single[(prod, "rot", mode)], label=f"mixed_slice:{prod}:{mode}:rot"
            )
        mixed_matrix[mode] = {
            "n_mixed_events": n_mix_u,
            "mixed_unrot_vs_rot": mixed_vs_frame,
            "slice_vs_standalone": slice_checks,
        }

    pool_cov: dict[str, Any] = {}
    for prod in V3_PRODUCERS:
        u_p = args.work_dir / f"pool_cov_{prod}_reader_unrot.json"
        r_p = args.work_dir / f"pool_cov_{prod}_reader_rot.json"
        if u_p.is_file() and r_p.is_file():
            pool_cov[prod] = _compare_pool_cov_pair(u_p, r_p)

    reco_logs = {prod: parse_reco_log(args.work_dir / f"reco_{prod}.log") for prod in V3_PRODUCERS}

    all_single_exact = all(
        single_matrix[p][m]["exact_physical_identity"] for p in V3_PRODUCERS for m in MODES
    )
    all_mixed_exact = all(
        mixed_matrix[m]["mixed_unrot_vs_rot"]["exact_physical_identity"]
        and all(
            mixed_matrix[m]["slice_vs_standalone"][k]["exact_physical_identity"]
            for k in mixed_matrix[m]["slice_vs_standalone"]
        )
        for m in MODES
    )
    all_indexing_ok = all(
        single_matrix[p][m]["indexing_all_ok"] for p in V3_PRODUCERS for m in MODES
    ) and all(
        mixed_matrix[m]["mixed_unrot_vs_rot"]["indexing_all_ok"] for m in MODES
    )
    all_pool_cov_ok = (
        len(pool_cov) == len(V3_PRODUCERS)
        and all(prod in pool_cov for prod in V3_PRODUCERS)
        and all(
            all(cname in pool_cov[prod] for cname in STAGE5_MT_COLLECTIONS)
            and sum(pool_cov[prod][cname]["n_tracks"] for cname in STAGE5_MT_COLLECTIONS) > 0
            for prod in V3_PRODUCERS
        )
        and all(
            col_rec["n_phys_violations"] == 0
            and col_rec["n_cov_5x5"] == col_rec["n_tracks"]
            and col_rec["n_cov_finite"] == col_rec["n_tracks"]
            and col_rec["n_cov_symmetric"] == col_rec["n_tracks"]
            and col_rec["n_cov_pos_diag"] == col_rec["n_tracks"]
            and col_rec["n_cov_psd"] == col_rec["n_tracks"]
            and col_rec["material_source_unrot"] == "COOL"
            and col_rec["material_source_rot"] == "COOL"
            and col_rec["bit_identical_across_readers"]
            for prod_rec in pool_cov.values()
            for col_rec in prod_rec.values()
        )
    )

    summary = {
        "schema_version": "mr523_round2_v3_crossframe_v1",
        "status": "ok",
        "final_sha": FINAL_SHA,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "task_id": args.task_id,
        "dataset_id": args.dataset_id,
        "nevents_per_producer": args.nevents,
        "producers": list(V3_PRODUCERS),
        "gates": {
            "all_single_exact_physical_identity": all_single_exact,
            "all_mixed_exact_physical_identity": all_mixed_exact,
            "all_ntuple_indexing_invariants_and_parity": all_indexing_ok,
            "all_pool_cov_valid_and_reader_invariant": all_pool_cov_ok,
        },
        "single_file_matrix": single_matrix,
        "mixed_input_matrix": mixed_matrix,
        "pool_covariance_checks": pool_cov,
        "reco_logs": reco_logs,
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(args.out_dir / "summary.json", summary)
    print(
        f"[extract_v3] OK {args.task_id}: single_exact={all_single_exact}, "
        f"mixed_exact={all_mixed_exact}, indexing_ok={all_indexing_ok}, pool_cov_ok={all_pool_cov_ok}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
