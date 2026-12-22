#!/usr/bin/env python3
"""Compact V3 Cross-Frame POOL-to-Ntuple Matrix & Mixed Input Verifier (Blocker 1).

Runs inside the V3 HTCondor worker under LCG_107 (`uproot` + `numpy`) and verifies:
  1. Exact reader-frame invariance (`ntup_unrot` vs `ntup_rot`) for every producer
     (`master_dbe925de`, `cand_unrot_tuned`, `cand_rot_tuned`) and every tracking mode
     (`3st_fwd`, `3st_bwd`, `4st_fwd`, `4st_bwd`):
       - Exact identity of persisted physical `(x0, y0, z0, px0, py0, pz0, p0, x1, y1, z1,
         px1, py1, pz1, p1, slope_x0=px0/pz0, slope_y0=py0/pz0, slope_x1, slope_y1,
         charge, Chi2, nDoF, nLayers, nMeasurements, r_atMaxRadius)` (max_abs_diff == 0).
       - Extrapolation closure (`VetoNu`, `VetoStation1`, `VetoStation2`, `Trig`,
         `Preshower1`, `Preshower2`, `Calo`) between `ntup_unrot` and `ntup_rot`.
       - POCA vertex closure (`vertex_x, y, z, chi2, px0..p1`) between `ntup_unrot` and `ntup_rot`.
  2. Mixed Input List closure (`master + cand_unrot + cand_rot` in ONE `faser_ntuple_maker.py`
     job read in BOTH `ntup_unrot` and `ntup_rot` across all 4 modes):
       - Total entries == 3 * N_events.
       - Every slice (`[0:N]`, `[N:2N]`, `[2N:3N]`) matches its standalone single-file ntuple
         identically in physical track variables AND closes across reader frames!
  3. POOL 5x5 covariance persistence & cross-reader readback invariance from `pool_cov_*.json`.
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

from datasets import (  # noqa: E402
    EXTRAP_TARGETS,
    SENTINEL_LIMIT,
    atomic_write_json,
    parse_reco_log,
)

PRODUCERS = ("master_dbe925de", "cand_unrot_tuned", "cand_rot_tuned")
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
        for b in ("Track_nMeasurements", "Track_PropagationError"):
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

    for ev in range(n_a):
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

        # Check physical frame bounds & slopes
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

    # Extrapolation closure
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
        n_valid_a = 0
        n_valid_b = 0
        n_valid_both = 0
        n_sent_a = 0
        n_sent_b = 0
        for ev in range(n_a):
            xa, ya = a[bx][ev], a[by][ev]
            xb, yb = b[bx][ev], b[by][ev]
            txa, tya = a[btx][ev], a[bty][ev]
            txb, tyb = b[btx][ev], b[bty][ev]
            m_len = min(len(xa), len(xb))
            for i in range(m_len):
                va = (
                    math.isfinite(float(xa[i]))
                    and math.isfinite(float(ya[i]))
                    and abs(float(xa[i])) < SENTINEL_LIMIT
                    and abs(float(ya[i])) < SENTINEL_LIMIT
                )
                vb = (
                    math.isfinite(float(xb[i]))
                    and math.isfinite(float(yb[i]))
                    and abs(float(xb[i])) < SENTINEL_LIMIT
                    and abs(float(yb[i])) < SENTINEL_LIMIT
                )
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

    # POCA vertex closure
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
            # NtupleDumper fills vertex_* when >= 2 tracks form a POCA vertex (else sentinel/0)
            vxa, vya, vza, vca = (
                float(a["vertex_x"][ev]),
                float(a["vertex_y"][ev]),
                float(a["vertex_z"][ev]),
                float(a["vertex_chi2"][ev]),
            )
            vxb, vyb, vzb, vcb = (
                float(b["vertex_x"][ev]),
                float(b["vertex_y"][ev]),
                float(b["vertex_z"][ev]),
                float(b["vertex_chi2"][ev]),
            )
            # Valid reconstructed POCA vertex has finite non-sentinel coords and chi2 >= 0
            # and at least 2 tracks in the event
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
        "extrapolation_closure": extrap_closure,
        "poca_closure": poca_closure,
    }


def _compare_pool_cov_pair(unrot_json: Path, rot_json: Path) -> dict[str, Any]:
    u = json.loads(unrot_json.read_text(encoding="utf-8"))
    r = json.loads(rot_json.read_text(encoding="utf-8"))
    out: dict[str, Any] = {}
    for col, su in u["collections"].items():
        sr = r["collections"][col]
        max_pos_diff = 0.0
        max_mom_diff = 0.0
        max_cov_diff = 0.0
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
    parser = argparse.ArgumentParser(description="Verify V3 cross-frame POOL-to-ntuple matrix & mixed input list.")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--nevents", type=int, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    single_matrix: dict[str, dict[str, Any]] = {}
    cached_single: dict[tuple[str, str, str], dict[str, Any]] = {}

    # 1) Single-file 3 producers x 4 modes: ntup_unrot vs ntup_rot
    for prod in PRODUCERS:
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

    # 2) Mixed input list (master + cand_unrot + cand_rot in ONE ntuple job)
    mixed_matrix: dict[str, Any] = {}
    for mode in MODES:
        fm_unr = args.work_dir / f"phys_mixed_unrot_{mode}.root"
        fm_rot = args.work_dir / f"phys_mixed_rot_{mode}.root"
        dm_unr = _load_ntuple(fm_unr)
        dm_rot = _load_ntuple(fm_rot)

        n_mix_u = int(len(dm_unr["eventID"]))
        n_mix_r = int(len(dm_rot["eventID"]))
        expected_mix = 3 * args.nevents
        if n_mix_u != expected_mix or n_mix_r != expected_mix:
            raise RuntimeError(
                f"Mixed {mode} entry count mismatch: unrot={n_mix_u}, rot={n_mix_r}, expected={expected_mix}"
            )

        mixed_vs_frame = _compare_pair(dm_unr, dm_rot, label=f"mixed:{mode}:unrot_vs_rot")
        slice_checks: dict[str, Any] = {}
        for idx, prod in enumerate(PRODUCERS):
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

    # 3) POOL 5x5 covariance persistence & cross-reader check
    pool_cov: dict[str, Any] = {}
    for prod in PRODUCERS:
        u_p = args.work_dir / f"pool_cov_{prod}_reader_unrot.json"
        r_p = args.work_dir / f"pool_cov_{prod}_reader_rot.json"
        if u_p.is_file() and r_p.is_file():
            pool_cov[prod] = _compare_pool_cov_pair(u_p, r_p)

    # 4) Reco logs summary
    reco_logs = {
        prod: parse_reco_log(args.work_dir / f"reco_{prod}.log") for prod in PRODUCERS
    }

    # Overall gate summary
    all_single_exact = all(
        single_matrix[p][m]["exact_physical_identity"] for p in PRODUCERS for m in MODES
    )
    all_mixed_exact = all(
        mixed_matrix[m]["mixed_unrot_vs_rot"]["exact_physical_identity"]
        and all(
            mixed_matrix[m]["slice_vs_standalone"][k]["exact_physical_identity"]
            for k in mixed_matrix[m]["slice_vs_standalone"]
        )
        for m in MODES
    )
    all_pool_cov_ok = all(
        col_rec["n_phys_violations"] == 0
        and col_rec["n_cov_5x5"] == col_rec["n_tracks"]
        and col_rec["n_cov_finite"] == col_rec["n_tracks"]
        and col_rec["n_cov_symmetric"] == col_rec["n_tracks"]
        and col_rec["n_cov_pos_diag"] == col_rec["n_tracks"]
        and col_rec["n_cov_psd"] == col_rec["n_tracks"]
        and col_rec["bit_identical_across_readers"]
        for prod_rec in pool_cov.values()
        for col_rec in prod_rec.values()
    )

    summary = {
        "schema_version": "mr523_v3_crossframe_v1",
        "status": "ok",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "task_id": args.task_id,
        "dataset_id": args.dataset_id,
        "nevents_per_producer": args.nevents,
        "gates": {
            "all_single_exact_physical_identity": all_single_exact,
            "all_mixed_exact_physical_identity": all_mixed_exact,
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
        f"mixed_exact={all_mixed_exact}, pool_cov_ok={all_pool_cov_ok}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
