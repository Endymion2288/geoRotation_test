#!/usr/bin/env python3
"""Compact V2 shard extractor (4-station IFT + Blocker 2 & 3).

Reads `phys_4st_bwd.root`, `phys_4st_fwd.root`, `phys_3st_bwd.root`, `phys_3st_fwd.root`
in bulk numpy arrays under LCG_107 and verifies:
  1. Nonzero IFT hits (`Track_InStation0 > 0`, i.e., `nHit0 > 0`) in ordinary 4-station
     fits (`4st_bwd`, `4st_fwd`) vs strictly 0 in 3-station fits (`3st_bwd`, `3st_fwd`).
  2. 100% non-sentinel VetoNu / VetoStation1 / VetoStation2 / Trig (and Preshower1/2,
     Calo) extrapolations specifically for tracks starting at IFT (`-1900 <= z0 <= -1800 mm`).
  3. Zero `Acts::LayerArrayCreator ERROR` / `Layers are overlapping at:` lines in reco &
     ntuple logs.
  4. 4-station PRL/Good95 q/p residuals, charge mis-ID arrays (`shard_v2.npz`), and split
     CKF2 refit counters.
  5. Optional `unbiased_probe.json` closure (IFT-excluded vs single-layer unbiased residual).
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
    MIN_PURITY,
    PRL_MAX_CHI2_NDOF,
    PRL_MAX_PT_OVER_PZ,
    PRL_MAX_RMAX_MM,
    PRL_MAX_RVETONU_MM,
    PRL_MIN_NLAYERS,
    PRL_MIN_NMEAS_3ST,
    PRL_MIN_NMEAS_4ST,
    SENTINEL_LIMIT,
    atomic_write_json,
    parse_reco_log,
    parse_time_v,
)
from extract_v1 import _extract_primary_muon, _resolve_n_measurements  # noqa: E402

IFT_Z0_MIN_MM = -1900.0
IFT_Z0_MAX_MM = -1800.0
UPSTREAM_TARGETS = ("VetoNu", "VetoStation1", "VetoStation2", "Trig")


def _analyze_phys_v2(fpath: Path, expected_n: int, require_ift: bool) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    with uproot.open(fpath) as rf:
        if "nt" not in rf:
            raise RuntimeError(f"Missing TTree 'nt' in {fpath}")
        tree = rf["nt"]
        avail = set(tree.keys())
        req = [
            "eventID",
            "longTracks",
            "truth_pdg",
            "truth_P",
            "Track_x0",
            "Track_y0",
            "Track_z0",
            "Track_p0",
            "Track_px0",
            "Track_py0",
            "Track_pz0",
            "Track_Chi2",
            "Track_nDoF",
            "Track_nLayers",
            "Track_charge",
            "Track_InStation0",
            "Track_InStation1",
            "Track_InStation2",
            "Track_InStation3",
            "Track_r_atMaxRadius",
        ]
        for b in req:
            if b not in avail:
                raise RuntimeError(f"Missing required branch '{b}' in {fpath}")

        bc_branch = (
            "truth_barcode"
            if "truth_barcode" in avail
            else ("truthParticleBarcode" if "truthParticleBarcode" in avail else None)
        )
        opt_cands = [
            bc_branch,
            "Track_nMeasurements",
            "Track_hitSet",
            "Track_PropagationError",
            "t_barcode",
            "t_truthHitRatio",
        ]
        for tgt in EXTRAP_TARGETS:
            for qty in ("X", "Y", "ThetaX", "ThetaY"):
                opt_cands.append(f"Track_{qty}_at{tgt}")
        opt = [b for b in opt_cands if b is not None and b in avail]
        data = tree.arrays(req + opt, library="np")

    n_ent = int(len(data["eventID"]))
    if n_ent != expected_n:
        raise RuntimeError(f"Entry count mismatch in {fpath}: got {n_ent}, expected {expected_n}")

    event_id = np.asarray(data["eventID"], dtype=np.int64)
    long_tracks = np.asarray(data["longTracks"], dtype=np.int32)
    prop_err = (
        np.asarray(data["Track_PropagationError"], dtype=np.int32)
        if "Track_PropagationError" in data
        else np.zeros(n_ent, dtype=np.int32)
    )

    truth_pdg = np.empty(n_ent, dtype=np.int32)
    q_true = np.empty(n_ent, dtype=np.int8)
    primary_bc = np.empty(n_ent, dtype=np.int64)
    p_gen_mev = np.empty(n_ent, dtype=np.float64)

    prl_pass = np.zeros(n_ent, dtype=np.bool_)
    prl_q = np.zeros(n_ent, dtype=np.int8)
    prl_p0_gev = np.full(n_ent, np.nan, dtype=np.float64)
    prl_nhit0 = np.zeros(n_ent, dtype=np.int16)
    prl_z0 = np.full(n_ent, np.nan, dtype=np.float32)

    has_bc = bc_branch is not None and bc_branch in data
    has_nmeas = "Track_nMeasurements" in data
    has_hitset = "Track_hitSet" in data
    has_tbc = "t_barcode" in data
    has_thr = "t_truthHitRatio" in data
    counters = {"n_nmeas_hitset_realigned": 0, "n_nmeas_ndof_fallback": 0}

    n_total_tracks = 0
    n_tracks_nhit0_gt0 = 0
    n_tracks_ift_start = 0  # tracks with z0 in [-1900, -1800] mm
    n_tracks_4st_all = 0
    nhit0_vals: list[int] = []
    z0_ift_vals: list[float] = []

    extrap_all = {
        tgt: {"total": 0, "valid": 0, "sentinel_or_nan": 0} for tgt in EXTRAP_TARGETS
    }
    extrap_ift_start = {
        tgt: {"total": 0, "valid": 0, "sentinel_or_nan": 0} for tgt in EXTRAP_TARGETS
    }

    min_nmeas_req = PRL_MIN_NMEAS_4ST if require_ift else PRL_MIN_NMEAS_3ST

    for ev in range(n_ent):
        pdg_v, qt_v, bc_v, p_v = _extract_primary_muon(
            data["truth_pdg"][ev],
            data["truth_P"][ev],
            data[bc_branch][ev] if has_bc else None,
        )
        truth_pdg[ev] = pdg_v
        q_true[ev] = qt_v
        primary_bc[ev] = bc_v
        p_gen_mev[ev] = p_v

        p0_ev = data["Track_p0"][ev]
        n_tracks = int(len(p0_ev))
        n_total_tracks += n_tracks
        if n_tracks == 0:
            continue

        z0_ev = data["Track_z0"][ev]
        px0_ev = data["Track_px0"][ev]
        py0_ev = data["Track_py0"][ev]
        pz0_ev = data["Track_pz0"][ev]
        chi2_ev = data["Track_Chi2"][ev]
        ndof_ev = data["Track_nDoF"][ev]
        nlay_ev = data["Track_nLayers"][ev]
        chg_ev = data["Track_charge"][ev]
        st0_ev = data["Track_InStation0"][ev]
        st1_ev = data["Track_InStation1"][ev]
        st2_ev = data["Track_InStation2"][ev]
        st3_ev = data["Track_InStation3"][ev]
        rmax_ev = data["Track_r_atMaxRadius"][ev]
        xvn_ev = data["Track_X_atVetoNu"][ev] if "Track_X_atVetoNu" in data else None
        yvn_ev = data["Track_Y_atVetoNu"][ev] if "Track_Y_atVetoNu" in data else None
        tbc_ev = data["t_barcode"][ev] if has_tbc else None
        thr_ev = data["t_truthHitRatio"][ev] if has_thr else None

        nmeas_list = _resolve_n_measurements(
            n_tracks,
            data["Track_nMeasurements"][ev] if has_nmeas else None,
            data["Track_hitSet"][ev] if has_hitset else None,
            ndof_ev,
            counters,
        )

        ift_mask_ev = [False] * n_tracks
        for i in range(n_tracks):
            nh0 = int(st0_ev[i])
            nhit0_vals.append(nh0)
            if nh0 > 0:
                n_tracks_nhit0_gt0 += 1
            if nh0 > 0 and int(st1_ev[i]) > 0 and int(st2_ev[i]) > 0 and int(st3_ev[i]) > 0:
                n_tracks_4st_all += 1
            z0_f = float(z0_ev[i])
            if math.isfinite(z0_f) and IFT_Z0_MIN_MM <= z0_f <= IFT_Z0_MAX_MM:
                ift_mask_ev[i] = True
                n_tracks_ift_start += 1
                z0_ift_vals.append(z0_f)

        for tgt in EXTRAP_TARGETS:
            bx = f"Track_X_at{tgt}"
            by = f"Track_Y_at{tgt}"
            if bx not in data or by not in data:
                continue
            xv = data[bx][ev]
            yv = data[by][ev]
            m_len = min(n_tracks, len(xv), len(yv))
            for i in range(m_len):
                xf = float(xv[i])
                yf = float(yv[i])
                valid = (
                    math.isfinite(xf)
                    and math.isfinite(yf)
                    and abs(xf) < SENTINEL_LIMIT
                    and abs(yf) < SENTINEL_LIMIT
                )
                extrap_all[tgt]["total"] += 1
                if valid:
                    extrap_all[tgt]["valid"] += 1
                else:
                    extrap_all[tgt]["sentinel_or_nan"] += 1
                if ift_mask_ev[i]:
                    extrap_ift_start[tgt]["total"] += 1
                    if valid:
                        extrap_ift_start[tgt]["valid"] += 1
                    else:
                        extrap_ift_start[tgt]["sentinel_or_nan"] += 1

        if int(long_tracks[ev]) != 1:
            continue

        best_key: tuple[int, float, int] | None = None
        best_q = 0
        best_p0 = float("nan")
        best_nh0 = 0
        best_z0 = float("nan")
        for i in range(n_tracks):
            nd_f = float(ndof_ev[i])
            nd_i = int(round(nd_f)) if math.isfinite(nd_f) else 0
            c2_v = float(chi2_ev[i])
            if nd_i <= 0 or not math.isfinite(c2_v):
                continue
            c2n = c2_v / float(nd_i)
            if c2n >= PRL_MAX_CHI2_NDOF:
                continue
            if int(nlay_ev[i]) < (PRL_MIN_NLAYERS + (3 if require_ift else 0)):
                continue
            if nmeas_list[i] < min_nmeas_req:
                continue
            rm_v = float(rmax_ev[i])
            if not (math.isfinite(rm_v) and 0.0 <= rm_v < PRL_MAX_RMAX_MM):
                continue
            if xvn_ev is None or yvn_ev is None or i >= len(xvn_ev) or i >= len(yvn_ev):
                continue
            xv_v, yv_v = float(xvn_ev[i]), float(yvn_ev[i])
            if not (
                math.isfinite(xv_v)
                and math.isfinite(yv_v)
                and abs(xv_v) < SENTINEL_LIMIT
                and abs(yv_v) < SENTINEL_LIMIT
                and math.hypot(xv_v, yv_v) < PRL_MAX_RVETONU_MM
            ):
                continue
            px_v, py_v, pz_v = float(px0_ev[i]), float(py0_ev[i]), float(pz0_ev[i])
            if not (
                math.isfinite(px_v)
                and math.isfinite(py_v)
                and math.isfinite(pz_v)
                and abs(pz_v) > 0.0
                and (math.hypot(px_v, py_v) / abs(pz_v)) < PRL_MAX_PT_OVER_PZ
            ):
                continue
            st_ok = int(st1_ev[i]) > 0 and int(st2_ev[i]) > 0 and int(st3_ev[i]) > 0
            if require_ift:
                st_ok = st_ok and (int(st0_ev[i]) > 0)
            if not st_ok:
                continue
            tbc_v = int(tbc_ev[i]) if (tbc_ev is not None and i < len(tbc_ev)) else -1
            thr_v = float(thr_ev[i]) if (thr_ev is not None and i < len(thr_ev)) else -1.0
            if not (bc_v > 0 and tbc_v == bc_v and (thr_v < 0.0 or thr_v >= MIN_PURITY)):
                continue
            q_raw = int(chg_ev[i])
            q_rec = 1 if q_raw > 0 else (-1 if q_raw < 0 else 0)
            if q_rec not in (-1, 1) or qt_v not in (-1, 1):
                continue

            key = (-nmeas_list[i], c2n, i)
            if best_key is None or key < best_key:
                best_key = key
                best_q = q_rec
                best_p0 = float(p0_ev[i]) * 1.0e-3
                best_nh0 = int(st0_ev[i])
                best_z0 = float(z0_ev[i])

        if best_key is not None:
            prl_pass[ev] = True
            prl_q[ev] = best_q
            prl_p0_gev[ev] = best_p0
            prl_nhit0[ev] = best_nh0
            prl_z0[ev] = best_z0

    ift_upstream_100pct = all(
        extrap_ift_start[t]["sentinel_or_nan"] == 0 for t in UPSTREAM_TARGETS
    )

    arrays = {
        "event_id": event_id,
        "truth_pdg": truth_pdg,
        "q_true": q_true,
        "primary_bc": primary_bc,
        "p_gen_mev": p_gen_mev,
        "prl_pass": prl_pass,
        "prl_q": prl_q,
        "prl_p0_gev": prl_p0_gev,
        "prl_nhit0": prl_nhit0,
        "prl_z0": prl_z0,
    }
    stats = {
        "n_events": n_ent,
        "n_total_tracks": n_total_tracks,
        "n_tracks_nhit0_gt0": n_tracks_nhit0_gt0,
        "frac_tracks_nhit0_gt0": (n_tracks_nhit0_gt0 / n_total_tracks) if n_total_tracks > 0 else 0.0,
        "n_tracks_4st_all_stations": n_tracks_4st_all,
        "n_tracks_ift_start_z0": n_tracks_ift_start,
        "mean_nhit0": float(np.mean(nhit0_vals)) if nhit0_vals else 0.0,
        "max_nhit0": int(max(nhit0_vals)) if nhit0_vals else 0,
        "ift_z0_min_mm": float(min(z0_ift_vals)) if z0_ift_vals else None,
        "ift_z0_max_mm": float(max(z0_ift_vals)) if z0_ift_vals else None,
        "n_prl_pass": int(np.sum(prl_pass)),
        "n_prop_err_events": int(np.sum(prop_err != 0)),
        "extrap_all_tracks": extrap_all,
        "extrap_ift_start_tracks": extrap_ift_start,
        "ift_upstream_100pct_non_sentinel": bool(ift_upstream_100pct and n_tracks_ift_start > 0),
        "nmeas_counters": counters,
    }
    return arrays, stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract compact V2 4-station IFT metrics.")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--skip", type=int, required=True)
    parser.add_argument("--nevents", type=int, required=True)
    parser.add_argument("--phys-4st-bwd", type=Path, required=True)
    parser.add_argument("--phys-4st-fwd", type=Path, required=True)
    parser.add_argument("--phys-3st-bwd", type=Path, required=True)
    parser.add_argument("--phys-3st-fwd", type=Path, required=True)
    parser.add_argument("--reco-log", type=Path, required=True)
    parser.add_argument("--ntup-logs", type=Path, nargs="+", required=True)
    parser.add_argument("--reco-time", type=Path, required=True)
    parser.add_argument("--unbiased-probe-json", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    col_specs = (
        ("4st_bwd", args.phys_4st_bwd, True),
        ("4st_fwd", args.phys_4st_fwd, True),
        ("3st_bwd", args.phys_3st_bwd, False),
        ("3st_fwd", args.phys_3st_fwd, False),
    )

    col_arrays: dict[str, dict[str, np.ndarray]] = {}
    col_stats: dict[str, dict[str, Any]] = {}
    for col_name, path, req_ift in col_specs:
        arr, st = _analyze_phys_v2(path, args.nevents, require_ift=req_ift)
        col_arrays[col_name] = arr
        col_stats[col_name] = st

    ref = col_arrays["4st_bwd"]
    for col_name, arr in col_arrays.items():
        if not np.array_equal(arr["event_id"], ref["event_id"]):
            raise RuntimeError(f"{args.task_id}: eventID mismatch in {col_name}")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    npz_payload: dict[str, np.ndarray] = {
        "dataset_id": np.full(args.nevents, int(args.dataset_id), dtype=np.int32),
        "source_entry": np.arange(args.skip, args.skip + args.nevents, dtype=np.int32),
        "event_id": ref["event_id"],
        "truth_pdg": ref["truth_pdg"],
        "q_true": ref["q_true"],
        "primary_bc": ref["primary_bc"],
        "p_gen_mev": ref["p_gen_mev"],
    }
    for col_name, arr in col_arrays.items():
        for k in ("prl_pass", "prl_q", "prl_p0_gev", "prl_nhit0", "prl_z0"):
            npz_payload[f"{col_name}_{k}"] = arr[k]

    npz_path = args.out_dir / "shard_v2.npz"
    tmp_npz = args.out_dir / "shard_v2.tmp.npz"
    np.savez_compressed(tmp_npz, **npz_payload)
    tmp_npz.replace(npz_path)

    reco_parsed = parse_reco_log(args.reco_log)
    ntup_overlaps = 0
    ntup_fatals = 0
    for lf in args.ntup_logs:
        p = parse_reco_log(lf)
        ntup_overlaps += p["n_overlap_errors"]
        ntup_fatals += p["n_fatal"]

    unbiased_probe = None
    if args.unbiased_probe_json is not None and args.unbiased_probe_json.is_file():
        unbiased_probe = json.loads(args.unbiased_probe_json.read_text(encoding="utf-8"))

    summary = {
        "schema_version": "mr523_v2_shard_v1",
        "status": "ok",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "task_id": args.task_id,
        "arm": args.arm,
        "dataset_id": args.dataset_id,
        "skip": args.skip,
        "nevents": args.nevents,
        "reco_log": reco_parsed,
        "ntup_total_overlap_errors": ntup_overlaps,
        "ntup_total_fatal": ntup_fatals,
        "total_overlap_errors": reco_parsed["n_overlap_errors"] + ntup_overlaps,
        "reco_timing": parse_time_v(args.reco_time),
        "collections": col_stats,
        "unbiased_residual_probe": unbiased_probe,
        "npz_file": str(npz_path),
    }
    atomic_write_json(args.out_dir / "summary.json", summary)
    print(
        f"[extract_v2] OK {args.task_id}: 4st_fwd nHit0>0={col_stats['4st_fwd']['n_tracks_nhit0_gt0']}/{col_stats['4st_fwd']['n_total_tracks']}, "
        f"ift_start={col_stats['4st_fwd']['n_tracks_ift_start_z0']}, "
        f"upstream_100pct={col_stats['4st_fwd']['ift_upstream_100pct_non_sentinel']}, "
        f"overlaps={summary['total_overlap_errors']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
