#!/usr/bin/env python3
"""Compact Stage 5C (V5) States & Summary Writer Closure Extractor (with §2.2 Time-Unit Closure).

Analyzes `{tag}_{3st_fwd,3st_bwd}_track_states_ckf.root` and
`{tag}_{3st_fwd,3st_bwd}_track_summary_ckf.root` (TTree `tree`) under LCG_107 and verifies:
  1. `t_eQOP` in StatesWriter is preserved in MeV^-1 (`eQOP / t_eQOP ~ 1000.0`) and
     `res_eQOP_{prt,flt,smt,ubs} == eQOP - 1000.0 * t_eQOP` to float32 precision.
  2. `res_ePHI_{prt,flt,smt,ubs}` AND `res_ePHI_fit` are strictly bounded in `[-pi, +pi]`.
  3. ZERO `±inf` values across ALL pull branches in BOTH StatesWriter and SummaryWriter.
  4. NEW (§2.2 Time-Unit Closure):
       - StatesWriter: `t_eT` preserved in `[ns]`, `eT_*`/`err_eT_*`/`res_eT_*` in ACTS
         native `c*t [mm]`, verifying:
           * `res_eT_{sfx} == eT_{sfx} - t_eT * 299.792458` across `prt`/`flt`/`smt`/`ubs`
           * `pull_eT_{sfx} == res_eT_{sfx} / err_eT_{sfx}` for `err_eT_{sfx} > 0`
           * Zero `±inf` `pull_eT_*`, and explicit contrast vs unscaled `eT - t_eT`.
       - SummaryWriter: `t_time` and `eT_fit`/`err_eT_fit`/`res_eT_fit` all in ACTS native
         `c*t [mm]`, verifying `res_eT_fit == eT_fit - t_time` and
         `pull_eT_fit == res_eT_fit / err_eT_fit`!
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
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
    ACTS_NS_TO_MM,
    FINAL_SHA,
    atomic_write_json,
    parse_reco_log,
    parse_time_v,
)

STATE_TYPES: tuple[tuple[str, str, str], ...] = (
    ("ePredicted", "predicted", "prt"),
    ("eFiltered", "filtered", "flt"),
    ("eSmoothed", "smoothed", "smt"),
    ("eUnbiased", "unbiased", "ubs"),
)
PARAM_NAMES = ("eLOC0", "eLOC1", "ePHI", "eTHETA", "eQOP", "eT")
PI_TOL = math.pi + 1.0e-5


def _flatten_jagged(arr: Any) -> np.ndarray:
    chunks = [np.asarray(x, dtype=np.float64) for x in arr if len(x) > 0]
    if not chunks:
        return np.empty(0, dtype=np.float64)
    return np.concatenate(chunks)


def _stats_1d(vals: np.ndarray) -> dict[str, Any]:
    fin = vals[np.isfinite(vals)]
    if fin.size == 0:
        return {
            "n_total": int(vals.size),
            "n_finite": 0,
            "n_nan": int(np.sum(np.isnan(vals))),
            "n_inf": int(np.sum(np.isinf(vals))),
            "median": None,
            "mean": None,
            "iqr68": None,
            "min": None,
            "max": None,
        }
    iqr68 = (
        float((np.percentile(fin, 84.1345) - np.percentile(fin, 15.8655)) / 2.0)
        if fin.size >= 4
        else float(np.std(fin))
    )
    return {
        "n_total": int(vals.size),
        "n_finite": int(fin.size),
        "n_nan": int(np.sum(np.isnan(vals))),
        "n_inf": int(np.sum(np.isinf(vals))),
        "median": float(np.median(fin)),
        "mean": float(np.mean(fin)),
        "iqr68": iqr68,
        "min": float(np.min(fin)),
        "max": float(np.max(fin)),
    }


def analyze_states_root(fpath: Path) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    with uproot.open(fpath) as rf:
        if "tree" not in rf:
            raise RuntimeError(f"Missing TTree 'tree' in {fpath}")
        tree = rf["tree"]
        avail = set(tree.keys())
        want = ["event_nr", "track_nr", "t_eQOP", "t_ePHI", "t_eT"]
        for _, flag_br, sfx in STATE_TYPES:
            want.append(flag_br)
            for p in ("eQOP", "ePHI", "eT"):
                want.append(f"{p}_{sfx}")
                want.append(f"res_{p}_{sfx}")
            want.append(f"err_eT_{sfx}")
            for p in PARAM_NAMES:
                want.append(f"pull_{p}_{sfx}")
        use_br = [b for b in want if b in avail]
        data = tree.arrays(use_br, library="np")

    n_tracks = int(len(data["event_nr"]))
    t_qop_all = _flatten_jagged(data["t_eQOP"])
    t_qop_fin = t_qop_all[np.isfinite(t_qop_all) & (np.abs(t_qop_all) > 0.0)]
    t_et_all = _flatten_jagged(data["t_eT"]) if "t_eT" in data else np.empty(0, dtype=np.float64)
    t_et_fin = t_et_all[np.isfinite(t_et_all)]

    states_report: dict[str, Any] = {}
    plot_arrays: dict[str, np.ndarray] = {}
    total_inf_pulls = 0
    total_phi_oob = 0

    for st_label, flag_br, sfx in STATE_TYPES:
        eqop = _flatten_jagged(data[f"eQOP_{sfx}"])
        rqop = _flatten_jagged(data[f"res_eQOP_{sfx}"])
        rphi = _flatten_jagged(data[f"res_ePHI_{sfx}"])
        et = _flatten_jagged(data[f"eT_{sfx}"])
        err_et = _flatten_jagged(data[f"err_eT_{sfx}"])
        res_et = _flatten_jagged(data[f"res_eT_{sfx}"])
        pull_et = _flatten_jagged(data[f"pull_eT_{sfx}"])
        has_flag = _flatten_jagged(data[flag_br]).astype(bool)

        n_min = min(len(t_qop_all), len(eqop), len(rqop), len(rphi), len(has_flag))
        tq = t_qop_all[:n_min]
        eq = eqop[:n_min]
        rq = rqop[:n_min]
        rp = rphi[:n_min]
        hf = has_flag[:n_min]

        valid = hf & np.isfinite(tq) & (np.abs(tq) > 0.0) & np.isfinite(eq) & np.isfinite(rq)
        pos_mask = valid & (tq > 0.0)
        neg_mask = valid & (tq < 0.0)

        expected_rq = eq[valid] - 1000.0 * tq[valid]
        arith_err = np.abs(rq[valid] - expected_rq) if np.any(valid) else np.empty(0)
        max_arith_err = float(np.max(arith_err)) if arith_err.size > 0 else None

        ratio = eq[valid] / tq[valid] if np.any(valid) else np.empty(0)
        ratio_med = float(np.median(ratio)) if ratio.size > 0 else None

        rp_fin = rp[hf & np.isfinite(rp)]
        n_phi_oob = int(np.sum(np.abs(rp_fin) > PI_TOL))
        total_phi_oob += n_phi_oob

        # §2.2 Time-unit closure: res_eT == eT - t_eT * 299.792458 and pull_eT == res_eT / err_eT
        nt_min = min(len(t_et_all), len(et), len(err_et), len(res_et), len(pull_et), len(has_flag))
        tt = t_et_all[:nt_min]
        et_v = et[:nt_min]
        eet_v = err_et[:nt_min]
        ret_v = res_et[:nt_min]
        pet_v = pull_et[:nt_min]
        hf_t = has_flag[:nt_min]

        valid_t = hf_t & np.isfinite(tt) & np.isfinite(et_v) & np.isfinite(ret_v)
        exp_ret = et_v[valid_t] - tt[valid_t] * ACTS_NS_TO_MM
        t_res_err = np.abs(ret_v[valid_t] - exp_ret) if np.any(valid_t) else np.empty(0)
        # Contrast against buggy unscaled formula (eT - t_eT)
        t_unscaled_diff = np.abs(ret_v[valid_t] - (et_v[valid_t] - tt[valid_t])) if np.any(valid_t) else np.empty(0)

        valid_tpull = valid_t & np.isfinite(eet_v) & (eet_v > 0.0) & np.isfinite(pet_v)
        t_pull_err = (
            np.abs(pet_v[valid_tpull] - (ret_v[valid_tpull] / eet_v[valid_tpull]))
            if np.any(valid_tpull)
            else np.empty(0)
        )

        time_closure = {
            "n_valid_time_states": int(np.sum(valid_t)),
            "n_valid_time_pulls": int(np.sum(valid_tpull)),
            "max_abs_res_eT_closure_err_mm": float(np.max(t_res_err)) if t_res_err.size else None,
            "p99_abs_res_eT_closure_err_mm": float(np.percentile(t_res_err, 99.0)) if t_res_err.size else None,
            "median_abs_diff_vs_buggy_unscaled_mm": float(np.median(t_unscaled_diff)) if t_unscaled_diff.size else None,
            "max_abs_pull_eT_closure_err": float(np.max(t_pull_err)) if t_pull_err.size else None,
            "eT_stats_mm": _stats_1d(et_v[valid_t]),
            "err_eT_stats_mm": _stats_1d(eet_v[valid_t]),
            "res_eT_stats_mm": _stats_1d(ret_v[valid_t]),
            "pull_eT_stats": _stats_1d(pet_v[hf_t]),
        }

        pull_stats: dict[str, Any] = {}
        st_inf_pulls = 0
        for p in PARAM_NAMES:
            pbr = f"pull_{p}_{sfx}"
            if pbr not in data:
                continue
            pv = _flatten_jagged(data[pbr])
            pstat = _stats_1d(pv)
            st_inf_pulls += pstat["n_inf"]
            pull_stats[p] = pstat
        total_inf_pulls += st_inf_pulls

        states_report[st_label] = {
            "suffix": sfx,
            "n_valid_qop": int(np.sum(valid)),
            "n_pos_charge": int(np.sum(pos_mask)),
            "n_neg_charge": int(np.sum(neg_mask)),
            "eQOP_over_t_eQOP_median": ratio_med,
            "max_arith_closure_err_GeVinv": max_arith_err,
            "res_eQOP_all": _stats_1d(rq[valid]),
            "res_eQOP_pos": _stats_1d(rq[pos_mask]),
            "res_eQOP_neg": _stats_1d(rq[neg_mask]),
            "res_ePHI": _stats_1d(rp[hf]),
            "n_res_ePHI_out_of_pi": n_phi_oob,
            "n_inf_pulls": st_inf_pulls,
            "time_unit_closure": time_closure,
            "pulls": pull_stats,
        }

        plot_arrays[f"res_eQOP_{sfx}_pos"] = rq[pos_mask].astype(np.float32)
        plot_arrays[f"res_eQOP_{sfx}_neg"] = rq[neg_mask].astype(np.float32)
        plot_arrays[f"res_ePHI_{sfx}"] = rp_fin.astype(np.float32)
        plot_arrays[f"pull_eQOP_{sfx}"] = _flatten_jagged(data[f"pull_eQOP_{sfx}"]).astype(np.float32)
        plot_arrays[f"res_eT_{sfx}"] = ret_v[valid_t].astype(np.float32)
        plot_arrays[f"res_eT_closure_err_{sfx}"] = t_res_err.astype(np.float32)
        plot_arrays[f"pull_eT_{sfx}"] = pet_v[valid_tpull].astype(np.float32)

    report = {
        "n_tracks": n_tracks,
        "t_eQOP_MeVinv_abs_median": float(np.median(np.abs(t_qop_fin))) if t_qop_fin.size else None,
        "t_eQOP_MeVinv_abs_max": float(np.max(np.abs(t_qop_fin))) if t_qop_fin.size else None,
        "t_eT_ns_stats": _stats_1d(t_et_fin),
        "total_phi_out_of_pi": total_phi_oob,
        "total_inf_pulls": total_inf_pulls,
        "state_types": states_report,
    }
    return report, plot_arrays


def analyze_summary_root(fpath: Path) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    with uproot.open(fpath) as rf:
        if "tree" not in rf:
            raise RuntimeError(f"Missing TTree 'tree' in {fpath}")
        tree = rf["tree"]
        avail = set(tree.keys())
        want = [
            "event_nr",
            "t_charge",
            "t_p",
            "t_time",
            "hasFittedParams",
            "eQOP_fit",
            "res_eQOP_fit",
            "res_ePHI_fit",
            "eT_fit",
            "err_eT_fit",
            "res_eT_fit",
        ] + [f"pull_{p}_fit" for p in PARAM_NAMES]
        use_br = [b for b in want if b in avail]
        data = tree.arrays(use_br, library="np")

    n_events = int(len(data["event_nr"]))
    has_fit = _flatten_jagged(data["hasFittedParams"]).astype(bool)
    t_chg = _flatten_jagged(data["t_charge"])
    rqop = _flatten_jagged(data["res_eQOP_fit"])
    rphi = _flatten_jagged(data["res_ePHI_fit"])
    t_time = _flatten_jagged(data["t_time"])
    et_fit = _flatten_jagged(data["eT_fit"])
    err_et_fit = _flatten_jagged(data["err_eT_fit"])
    res_et_fit = _flatten_jagged(data["res_eT_fit"])
    pull_et_fit = _flatten_jagged(data["pull_eT_fit"])

    n_min = min(len(has_fit), len(t_chg), len(rqop), len(rphi))
    hf = has_fit[:n_min]
    tc = t_chg[:n_min]
    rq = rqop[:n_min]
    rp = rphi[:n_min]

    valid_q = hf & np.isfinite(rq) & (np.abs(tc) > 0.0)
    rp_fin = rp[hf & np.isfinite(rp)]
    n_phi_oob = int(np.sum(np.abs(rp_fin) > PI_TOL))

    nt_min = min(len(has_fit), len(t_time), len(et_fit), len(err_et_fit), len(res_et_fit), len(pull_et_fit))
    hf_t = has_fit[:nt_min]
    tt_v = t_time[:nt_min]
    et_v = et_fit[:nt_min]
    eet_v = err_et_fit[:nt_min]
    ret_v = res_et_fit[:nt_min]
    pet_v = pull_et_fit[:nt_min]

    valid_t = hf_t & np.isfinite(tt_v) & np.isfinite(et_v) & np.isfinite(ret_v)
    t_res_err = np.abs(ret_v[valid_t] - (et_v[valid_t] - tt_v[valid_t])) if np.any(valid_t) else np.empty(0)
    valid_tpull = valid_t & np.isfinite(eet_v) & (eet_v > 0.0) & np.isfinite(pet_v)
    t_pull_err = (
        np.abs(pet_v[valid_tpull] - (ret_v[valid_tpull] / eet_v[valid_tpull]))
        if np.any(valid_tpull)
        else np.empty(0)
    )

    pull_stats: dict[str, Any] = {}
    total_inf_pulls = 0
    for p in PARAM_NAMES:
        pbr = f"pull_{p}_fit"
        if pbr not in data:
            continue
        pv = _flatten_jagged(data[pbr])
        ps = _stats_1d(pv)
        total_inf_pulls += ps["n_inf"]
        pull_stats[p] = ps

    report = {
        "n_events": n_events,
        "n_fitted_tracks": int(np.sum(hf)),
        "res_eQOP_fit_all": _stats_1d(rq[valid_q]),
        "res_eQOP_fit_pos": _stats_1d(rq[valid_q & (tc > 0.0)]),
        "res_eQOP_fit_neg": _stats_1d(rq[valid_q & (tc < 0.0)]),
        "res_ePHI_fit": _stats_1d(rp[hf]),
        "n_res_ePHI_out_of_pi": n_phi_oob,
        "total_inf_pulls": total_inf_pulls,
        "time_unit_closure": {
            "n_valid_time_tracks": int(np.sum(valid_t)),
            "n_valid_time_pulls": int(np.sum(valid_tpull)),
            "t_time_mm_stats": _stats_1d(tt_v[valid_t]),
            "eT_fit_mm_stats": _stats_1d(et_v[valid_t]),
            "res_eT_fit_mm_stats": _stats_1d(ret_v[valid_t]),
            "max_abs_res_eT_fit_closure_err_mm": float(np.max(t_res_err)) if t_res_err.size else None,
            "max_abs_pull_eT_fit_closure_err": float(np.max(t_pull_err)) if t_pull_err.size else None,
        },
        "pulls": pull_stats,
    }
    plot_arrays = {
        "summary_res_eQOP_pos": rq[valid_q & (tc > 0.0)].astype(np.float32),
        "summary_res_eQOP_neg": rq[valid_q & (tc < 0.0)].astype(np.float32),
        "summary_res_ePHI": rp_fin.astype(np.float32),
        "summary_res_eT": ret_v[valid_t].astype(np.float32),
        "summary_res_eT_closure_err": t_res_err.astype(np.float32),
    }
    return report, plot_arrays


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract Stage 5C V5 States & Summary Writer closure metrics.")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--species", required=True)
    parser.add_argument("--nevents", type=int, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--tag", default="v5")
    parser.add_argument("--reco-log", type=Path, required=True)
    parser.add_argument("--reco-time", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    streams: dict[str, Any] = {}
    npz_out: dict[str, np.ndarray] = {}
    for dtag in ("3st_fwd", "3st_bwd"):
        st_file = args.work_dir / f"{args.tag}_{dtag}_track_states_ckf.root"
        sm_file = args.work_dir / f"{args.tag}_{dtag}_track_summary_ckf.root"
        st_rep, st_arr = analyze_states_root(st_file)
        sm_rep, sm_arr = analyze_summary_root(sm_file)
        streams[dtag] = {"states": st_rep, "summary": sm_rep}
        for k, v in st_arr.items():
            npz_out[f"{dtag}_{k}"] = v
        for k, v in sm_arr.items():
            npz_out[f"{dtag}_{k}"] = v

    zero_inf = all(
        streams[d]["states"]["total_inf_pulls"] == 0 and streams[d]["summary"]["total_inf_pulls"] == 0
        for d in ("3st_fwd", "3st_bwd")
    )
    phi_in_pi = all(
        streams[d]["states"]["total_phi_out_of_pi"] == 0 and streams[d]["summary"]["n_res_ePHI_out_of_pi"] == 0
        for d in ("3st_fwd", "3st_bwd")
    )
    arith_ok = all(
        (
            streams[d]["states"]["state_types"][st]["n_valid_qop"] > 0
            and streams[d]["states"]["state_types"][st]["max_arith_closure_err_GeVinv"] is not None
            and streams[d]["states"]["state_types"][st]["max_arith_closure_err_GeVinv"] < 1.0e-4
        )
        for d in ("3st_fwd", "3st_bwd")
        for st, _, _ in STATE_TYPES
    )
    tqop_in_mev = all(
        (
            streams[d]["states"]["t_eQOP_MeVinv_abs_median"] is not None
            and streams[d]["states"]["t_eQOP_MeVinv_abs_median"] < 5.0e-3
        )
        for d in ("3st_fwd", "3st_bwd")
    )
    # §2.2 Time-unit closure gates (non-vacuous: require nonzero valid states/pulls/tracks!)
    states_time_res_ok = all(
        (
            streams[d]["states"]["state_types"][st]["time_unit_closure"]["n_valid_time_states"] > 0
            and streams[d]["states"]["state_types"][st]["time_unit_closure"]["max_abs_res_eT_closure_err_mm"] is not None
            and streams[d]["states"]["state_types"][st]["time_unit_closure"]["max_abs_res_eT_closure_err_mm"] < 2.0e-2
        )
        for d in ("3st_fwd", "3st_bwd")
        for st, _, _ in STATE_TYPES
    )
    states_time_pull_ok = all(
        (
            streams[d]["states"]["state_types"][st]["time_unit_closure"]["n_valid_time_pulls"] > 0
            and streams[d]["states"]["state_types"][st]["time_unit_closure"]["max_abs_pull_eT_closure_err"] is not None
            and streams[d]["states"]["state_types"][st]["time_unit_closure"]["max_abs_pull_eT_closure_err"] < 1.0e-3
        )
        for d in ("3st_fwd", "3st_bwd")
        for st, _, _ in STATE_TYPES
    )
    summary_time_ok = all(
        (
            streams[d]["summary"]["time_unit_closure"]["n_valid_time_tracks"] > 0
            and streams[d]["summary"]["time_unit_closure"]["n_valid_time_pulls"] > 0
            and streams[d]["summary"]["time_unit_closure"]["max_abs_res_eT_fit_closure_err_mm"] is not None
            and streams[d]["summary"]["time_unit_closure"]["max_abs_res_eT_fit_closure_err_mm"] < 2.0e-2
            and streams[d]["summary"]["time_unit_closure"]["max_abs_pull_eT_fit_closure_err"] is not None
            and streams[d]["summary"]["time_unit_closure"]["max_abs_pull_eT_fit_closure_err"] < 1.0e-3
        )
        for d in ("3st_fwd", "3st_bwd")
    )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    npz_path = args.out_dir / "v5_residuals.npz"
    tmp_npz = args.out_dir / "v5_residuals.tmp.npz"
    np.savez_compressed(tmp_npz, **npz_out)
    tmp_npz.replace(npz_path)

    reco_parsed = parse_reco_log(args.reco_log)
    summary = {
        "schema_version": "mr523_round2_v5_writers_v1",
        "status": "ok",
        "final_sha": FINAL_SHA,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "task_id": args.task_id,
        "arm": args.arm,
        "dataset_id": args.dataset_id,
        "species": args.species,
        "nevents": args.nevents,
        "gates": {
            "zero_inf_pulls": zero_inf,
            "res_ePHI_in_minus_pi_to_pi": phi_in_pi,
            "res_eQOP_unit_arith_closure": arith_ok,
            "t_eQOP_preserved_in_MeVinv": tqop_in_mev,
            "states_res_eT_ns_to_mm_closure": states_time_res_ok,
            "states_pull_eT_closure": states_time_pull_ok,
            "summary_eT_fit_vs_t_time_closure": summary_time_ok,
        },
        "streams": streams,
        "reco_log": reco_parsed,
        "reco_timing": parse_time_v(args.reco_time),
        "npz_file": str(npz_path),
    }
    atomic_write_json(args.out_dir / "summary.json", summary)
    print(
        f"[extract_v5] OK {args.task_id}: gates={summary['gates']}, "
        f"fwd_tracks={streams['3st_fwd']['states']['n_tracks']}, "
        f"bwd_tracks={streams['3st_bwd']['states']['n_tracks']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
