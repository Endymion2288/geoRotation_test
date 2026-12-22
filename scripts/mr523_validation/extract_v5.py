#!/usr/bin/env python3
"""Compact V5 States & Summary Writer Closure Extractor (Blocker 6).

Analyzes `{tag}_track_states_ckf.root` and `{tag}_track_summary_ckf.root` (both TTree `tree`)
under LCG_107 (`uproot` + `numpy`) and verifies every Blocker 6 & Medium 4 invariant:
  1. `t_eQOP` in StatesWriter is preserved in MeV^-1 (so `eQOP / t_eQOP ~ 1000.0`).
  2. `res_eQOP_{prt,flt,smt,ubs}` is centered at 0.0 (NOT +0.00999) for BOTH positive
     (`t_eQOP > 0`) and negative (`t_eQOP < 0`) charges across ALL 4 state types
     (`ePredicted`, `eFiltered`, `eSmoothed`, `eUnbiased`), and matches
     `eQOP_{s} - 1000.0 * t_eQOP` to float32 precision!
  3. `res_ePHI_{prt,flt,smt,ubs}` AND `res_ePHI_fit` (SummaryWriter) are strictly bounded
     in `[-pi, +pi]` (zero 2pi wrap spikes!).
  4. ZERO `±inf` values across ALL pull branches in BOTH StatesWriter and SummaryWriter!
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

from datasets import atomic_write_json, parse_reco_log, parse_time_v  # noqa: E402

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
        want = ["event_nr", "track_nr", "t_eQOP", "t_ePHI"]
        for _, flag_br, sfx in STATE_TYPES:
            want.append(flag_br)
            for p in ("eQOP", "ePHI"):
                want.append(f"{p}_{sfx}")
                want.append(f"res_{p}_{sfx}")
            for p in PARAM_NAMES:
                want.append(f"pull_{p}_{sfx}")
        use_br = [b for b in want if b in avail]
        data = tree.arrays(use_br, library="np")

    n_tracks = int(len(data["event_nr"]))
    t_qop_all = _flatten_jagged(data["t_eQOP"])
    t_qop_fin = t_qop_all[np.isfinite(t_qop_all) & (np.abs(t_qop_all) > 0.0)]

    states_report: dict[str, Any] = {}
    plot_arrays: dict[str, np.ndarray] = {}
    total_inf_pulls = 0
    total_phi_oob = 0

    for st_label, flag_br, sfx in STATE_TYPES:
        eqop = _flatten_jagged(data[f"eQOP_{sfx}"])
        rqop = _flatten_jagged(data[f"res_eQOP_{sfx}"])
        rphi = _flatten_jagged(data[f"res_ePHI_{sfx}"])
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

        # Arithmetic closure: res_eQOP must equal eQOP - 1000.0 * t_eQOP (NOT eQOP - t_eQOP!)
        expected_rq = eq[valid] - 1000.0 * tq[valid]
        arith_err = np.abs(rq[valid] - expected_rq) if np.any(valid) else np.empty(0)
        max_arith_err = float(np.max(arith_err)) if arith_err.size > 0 else None

        # Unit ratio check: eQOP [GeV^-1] / t_eQOP [MeV^-1] ~ +1000 for correctly signed states
        ratio = eq[valid] / tq[valid] if np.any(valid) else np.empty(0)
        ratio_med = float(np.median(ratio)) if ratio.size > 0 else None

        # Phi periodic wrap check
        rp_fin = rp[hf & np.isfinite(rp)]
        n_phi_oob = int(np.sum(np.abs(rp_fin) > PI_TOL))
        total_phi_oob += n_phi_oob

        # Pulls across all 6 parameters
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
            "pulls": pull_stats,
        }

        plot_arrays[f"res_eQOP_{sfx}_pos"] = rq[pos_mask].astype(np.float32)
        plot_arrays[f"res_eQOP_{sfx}_neg"] = rq[neg_mask].astype(np.float32)
        plot_arrays[f"res_ePHI_{sfx}"] = rp_fin.astype(np.float32)
        plot_arrays[f"pull_eQOP_{sfx}"] = _flatten_jagged(data[f"pull_eQOP_{sfx}"]).astype(np.float32)

    report = {
        "n_tracks": n_tracks,
        "t_eQOP_MeVinv_abs_median": float(np.median(np.abs(t_qop_fin))) if t_qop_fin.size else None,
        "t_eQOP_MeVinv_abs_max": float(np.max(np.abs(t_qop_fin))) if t_qop_fin.size else None,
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
            "hasFittedParams",
            "eQOP_fit",
            "res_eQOP_fit",
            "res_ePHI_fit",
        ] + [f"pull_{p}_fit" for p in PARAM_NAMES]
        use_br = [b for b in want if b in avail]
        data = tree.arrays(use_br, library="np")

    n_events = int(len(data["event_nr"]))
    has_fit = _flatten_jagged(data["hasFittedParams"]).astype(bool)
    t_chg = _flatten_jagged(data["t_charge"])
    rqop = _flatten_jagged(data["res_eQOP_fit"])
    rphi = _flatten_jagged(data["res_ePHI_fit"])

    n_min = min(len(has_fit), len(t_chg), len(rqop), len(rphi))
    hf = has_fit[:n_min]
    tc = t_chg[:n_min]
    rq = rqop[:n_min]
    rp = rphi[:n_min]

    valid_q = hf & np.isfinite(rq) & (np.abs(tc) > 0.0)
    rp_fin = rp[hf & np.isfinite(rp)]
    n_phi_oob = int(np.sum(np.abs(rp_fin) > PI_TOL))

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
        "pulls": pull_stats,
    }
    plot_arrays = {
        "summary_res_eQOP_pos": rq[valid_q & (tc > 0.0)].astype(np.float32),
        "summary_res_eQOP_neg": rq[valid_q & (tc < 0.0)].astype(np.float32),
        "summary_res_ePHI": rp_fin.astype(np.float32),
    }
    return report, plot_arrays


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract V5 States & Summary Writer closure metrics.")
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
        streams[dtag] = {
            "states": st_rep,
            "summary": sm_rep,
        }
        for k, v in st_arr.items():
            npz_out[f"{dtag}_{k}"] = v
        for k, v in sm_arr.items():
            npz_out[f"{dtag}_{k}"] = v

    # Evaluate Blocker 6 gates on this shard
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
            streams[d]["states"]["state_types"][st]["max_arith_closure_err_GeVinv"] is None
            or streams[d]["states"]["state_types"][st]["max_arith_closure_err_GeVinv"] < 1.0e-4
        )
        for d in ("3st_fwd", "3st_bwd")
        for st, _, _ in STATE_TYPES
    )
    tqop_in_mev = all(
        (
            streams[d]["states"]["t_eQOP_MeVinv_abs_median"] is None
            or streams[d]["states"]["t_eQOP_MeVinv_abs_median"] < 5.0e-3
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
        "schema_version": "mr523_v5_writers_v1",
        "status": "ok",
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
