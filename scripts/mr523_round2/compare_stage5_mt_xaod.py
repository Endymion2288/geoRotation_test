#!/usr/bin/env python3
"""PyAthena xAOD Dumper & Bit-Identical Comparator for Stage 5A (AthenaMT Determinism).

Mode `--mode dump`:
  Reads an xAOD POOL file under Athena 24.0.41 and dumps EVERY event keyed by
  `(run_number, event_number)` across ALL 4 CKF TrackCollections:
    - CKFTrackCollection
    - CKFTrackCollectionBackward
    - CKFTrackCollectionWithoutIFT
    - CKFTrackCollectionBackwardWithoutIFT
  For every track, captures exact:
    - fitQuality (`chi2`, `ndof`)
    - measurement hit identifiers (`tsos.measurementOnTrack()` compact IDs)
    - every non-null `Trk::TrackParameters` (`pos[3]`, `mom[3]`, `charge`, `cov5x5[25]`).

Mode `--mode compare`:
  Compares `t0` (NumThreads=0) vs `t4` (NumThreads=4, NumConcurrentEvents=4) dumps
  event-by-event (matched by event key so out-of-order MT writeback is handled cleanly)
  and verifies 0/200 event diffs, bit-identical track counts, hits, parameters, chi2/ndof,
  and 5x5 covariance matrices!
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import pickle
import socket
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from config import (  # noqa: E402
    FINAL_SHA,
    STAGE5_MT_COLLECTIONS,
    atomic_write_json,
    parse_reco_log,
    parse_time_v,
)


def _extract_vec3(vec: Any) -> list[float]:
    if hasattr(vec, "coeff"):
        return [float(vec.coeff(0)), float(vec.coeff(1)), float(vec.coeff(2))]
    return [float(vec[0]), float(vec[1]), float(vec[2])]


def _extract_mat_elem(mat: Any, row: int, col: int) -> float:
    if hasattr(mat, "coeff"):
        return float(mat.coeff(row, col))
    return float(mat(row, col))


def _extract_hit_ids(trk: Any) -> list[Any]:
    hit_ids: list[Any] = []
    tsos_vec = trk.trackStateOnSurfaces()
    if not tsos_vec:
        return hit_ids
    for i in range(int(tsos_vec.size())):
        tsos = tsos_vec[i]
        if not tsos:
            continue
        meas = tsos.measurementOnTrack()
        if not meas:
            continue
        ident: Any = None
        if hasattr(meas, "identify"):
            try:
                id_obj = meas.identify()
                if hasattr(id_obj, "get_compact"):
                    ident = int(id_obj.get_compact())
                else:
                    ident = int(id_obj)
            except Exception:
                ident = None
        if ident is None and hasattr(meas, "associatedSurface"):
            try:
                c = _extract_vec3(meas.associatedSurface().center())
                # Deterministic value tuple (never Python's salted hash())
                ident = ("surf", round(c[0], 3), round(c[1], 3), round(c[2], 3))
            except Exception:
                ident = -1
        hit_ids.append(-1 if ident is None else ident)
    return hit_ids


def run_dump(args: argparse.Namespace) -> int:
    from AthenaCommon.Configurable import Configurable
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from AthenaPython.PyAthena import Alg, StatusCode
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg

    Configurable.configurableRun3Behavior = True

    flags = initConfigFlags()
    flags.Input.Files = [args.xaod]
    flags.Input.isMC = True
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.Input.ProjectName = "data21"
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-06"
    flags.Common.isOnline = False
    flags.Detector.GeometryFaserSCT = True
    flags.lock()

    events_dump: dict[tuple[int, int], dict[str, list[dict[str, Any]]]] = {}
    collection_present_counts: dict[str, int] = {c: 0 for c in STAGE5_MT_COLLECTIONS}
    duplicate_keys: list[tuple[int, int]] = []

    class TrackDumperAlg(Alg):
        def __init__(self, name="TrackDumperAlg"):
            super().__init__(name=name)
            self._seq = 0

        def execute(self):
            ev_info = self.evtStore["EventInfo"]
            key = (int(ev_info.runNumber()), int(ev_info.eventNumber()))
            if key in events_dump:
                duplicate_keys.append(key)
                key = (key[0], key[1] * 1000000 + self._seq)
            self._seq += 1

            ev_rec: dict[str, list[dict[str, Any]]] = {}
            for cname in STAGE5_MT_COLLECTIONS:
                tracks_out: list[dict[str, Any]] = []
                if self.evtStore.contains("TrackCollection", cname):
                    collection_present_counts[cname] += 1
                    tcol = self.evtStore.retrieve("TrackCollection", cname)
                    for ti in range(int(tcol.size())):
                        trk = tcol[ti]
                        fq = trk.fitQuality()
                        chi2 = float(fq.chiSquared()) if fq else float("nan")
                        ndof = int(fq.numberDoF()) if fq else -1
                        hit_ids = _extract_hit_ids(trk)
                        params_out: list[dict[str, Any]] = []
                        tparams = trk.trackParameters()
                        if tparams:
                            for si in range(int(tparams.size())):
                                tp = tparams[si]
                                if not tp:
                                    continue
                                cov_ptr = tp.covariance()
                                cov_flat = None
                                if cov_ptr:
                                    cov_flat = [
                                        _extract_mat_elem(cov_ptr, r, c)
                                        for r in range(5)
                                        for c in range(5)
                                    ]
                                params_out.append(
                                    {
                                        "pos": _extract_vec3(tp.position()),
                                        "mom": _extract_vec3(tp.momentum()),
                                        "q": float(tp.charge()),
                                        "cov": cov_flat,
                                    }
                                )
                        tracks_out.append(
                            {
                                "chi2": chi2,
                                "ndof": ndof,
                                "n_hits": len(hit_ids),
                                "hit_ids": hit_ids,
                                "params": params_out,
                            }
                        )
                ev_rec[cname] = tracks_out
            events_dump[key] = ev_rec
            return StatusCode.Success

    acc = MainServicesCfg(flags)
    acc.merge(PoolReadCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    ev_loop = CompFactory.AthenaEventLoopMgr()
    ev_loop.EventPrintoutInterval = 100
    acc.addService(ev_loop)
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"
    acc.addEventAlgo(TrackDumperAlg())

    sc = acc.run(maxEvents=int(args.nevents))
    if not sc.isSuccess():
        raise SystemExit(1)

    out_p = Path(args.out_pkl)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with out_p.open("wb") as f:
        pickle.dump(
            {
                "events": events_dump,
                "collection_present_counts": collection_present_counts,
                "duplicate_keys": duplicate_keys,
            },
            f,
            protocol=pickle.HIGHEST_PROTOCOL,
        )
    print(f"[compare_stage5_mt] Dumped {len(events_dump)} events -> {out_p}")
    return 0


def _float_diff(a: float, b: float) -> float:
    if math.isnan(a) and math.isnan(b):
        return 0.0
    if not (math.isfinite(a) and math.isfinite(b)):
        return float("inf")
    return abs(a - b)


def run_compare(args: argparse.Namespace) -> int:
    with Path(args.pkl_t0).open("rb") as f:
        d0 = pickle.load(f)
    with Path(args.pkl_t4).open("rb") as f:
        d4 = pickle.load(f)

    ev0 = d0["events"]
    ev4 = d4["events"]
    keys0 = sorted(ev0.keys())
    keys4 = sorted(ev4.keys())
    same_keys = keys0 == keys4

    pres0 = d0.get("collection_present_counts", {})
    pres4 = d4.get("collection_present_counts", {})
    per_collection: dict[str, dict[str, Any]] = {
        c: {
            "n_events_present_t0": int(pres0.get(c, 0)),
            "n_events_present_t4": int(pres4.get(c, 0)),
            "n_tracks_t0": 0,
            "n_tracks_t4": 0,
            "n_states_compared": 0,
            "n_hits_compared": 0,
            "n_event_diffs": 0,
            "n_track_count_diffs": 0,
            "n_hit_diffs": 0,
            "n_ndof_diffs": 0,
            "n_charge_diffs": 0,
            "n_param_len_diffs": 0,
            "n_bit_diffs": 0,
            "max_chi2_diff": 0.0,
            "max_pos_diff_mm": 0.0,
            "max_mom_diff_mev": 0.0,
            "max_cov_abs_diff": 0.0,
        }
        for c in STAGE5_MT_COLLECTIONS
    }

    n_events_with_any_diff = 0
    diff_samples: list[dict[str, Any]] = []

    common_keys = sorted(set(keys0) & set(keys4))
    for k in common_keys:
        ev_has_diff = False
        for cname in STAGE5_MT_COLLECTIONS:
            st = per_collection[cname]
            t0_list = ev0[k].get(cname, [])
            t4_list = ev4[k].get(cname, [])
            st["n_tracks_t0"] += len(t0_list)
            st["n_tracks_t4"] += len(t4_list)
            col_diff = False

            if len(t0_list) != len(t4_list):
                st["n_track_count_diffs"] += 1
                col_diff = True
            else:
                for ti, (tr0, tr4) in enumerate(zip(t0_list, t4_list)):
                    dc2 = _float_diff(tr0["chi2"], tr4["chi2"])
                    if dc2 > st["max_chi2_diff"]:
                        st["max_chi2_diff"] = dc2
                    if dc2 > 0.0:
                        st["n_bit_diffs"] += 1
                        col_diff = True
                    if tr0["ndof"] != tr4["ndof"]:
                        st["n_ndof_diffs"] += 1
                        col_diff = True
                    st["n_hits_compared"] += len(tr0["hit_ids"])
                    if tr0["hit_ids"] != tr4["hit_ids"]:
                        st["n_hit_diffs"] += 1
                        col_diff = True

                    p0_list = tr0["params"]
                    p4_list = tr4["params"]
                    if len(p0_list) != len(p4_list):
                        st["n_param_len_diffs"] += 1
                        col_diff = True
                    else:
                        for p0, p4 in zip(p0_list, p4_list):
                            st["n_states_compared"] += 1
                            if p0["q"] != p4["q"]:
                                st["n_charge_diffs"] += 1
                                col_diff = True
                            for a, b in zip(p0["pos"], p4["pos"]):
                                d = _float_diff(a, b)
                                if d > st["max_pos_diff_mm"]:
                                    st["max_pos_diff_mm"] = d
                                if d > 0.0:
                                    st["n_bit_diffs"] += 1
                                    col_diff = True
                            for a, b in zip(p0["mom"], p4["mom"]):
                                d = _float_diff(a, b)
                                if d > st["max_mom_diff_mev"]:
                                    st["max_mom_diff_mev"] = d
                                if d > 0.0:
                                    st["n_bit_diffs"] += 1
                                    col_diff = True
                            c0, c4 = p0["cov"], p4["cov"]
                            if (c0 is None) != (c4 is None):
                                st["n_bit_diffs"] += 1
                                col_diff = True
                            elif c0 is not None and c4 is not None:
                                for a, b in zip(c0, c4):
                                    d = _float_diff(a, b)
                                    if d > st["max_cov_abs_diff"]:
                                        st["max_cov_abs_diff"] = d
                                    if d > 0.0:
                                        st["n_bit_diffs"] += 1
                                        col_diff = True
            if col_diff:
                st["n_event_diffs"] += 1
                ev_has_diff = True
                if len(diff_samples) < 20:
                    diff_samples.append({"event_key": list(k), "collection": cname})
        if ev_has_diff:
            n_events_with_any_diff += 1

    log_t0 = parse_reco_log(Path(args.log_t0)) if args.log_t0 else {}
    log_t4 = parse_reco_log(Path(args.log_t4)) if args.log_t4 else {}
    time_t0 = parse_time_v(Path(args.time_t0)) if args.time_t0 else {}
    time_t4 = parse_time_v(Path(args.time_t4)) if args.time_t4 else {}

    exp_n = int(args.expected_nevents)
    all_col_zero = all(
        st["n_events_present_t0"] == exp_n
        and st["n_events_present_t4"] == exp_n
        and st["n_tracks_t0"] > 0
        and st["n_tracks_t0"] == st["n_tracks_t4"]
        and st["n_event_diffs"] == 0
        and st["n_track_count_diffs"] == 0
        and st["n_hit_diffs"] == 0
        and st["n_ndof_diffs"] == 0
        and st["n_charge_diffs"] == 0
        and st["n_param_len_diffs"] == 0
        and st["n_bit_diffs"] == 0
        for st in per_collection.values()
    )
    deterministic_pass = bool(
        same_keys
        and len(keys0) == int(args.expected_nevents)
        and len(d0["duplicate_keys"]) == 0
        and len(d4["duplicate_keys"]) == 0
        and n_events_with_any_diff == 0
        and all_col_zero
    )

    summary = {
        "schema_version": "mr523_round2_stage5_mt_v1",
        "status": "ok",
        "final_sha": FINAL_SHA,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "task_id": args.task_id,
        "arm": args.arm,
        "expected_nevents": int(args.expected_nevents),
        "n_events_t0": len(keys0),
        "n_events_t4": len(keys4),
        "same_event_keys": same_keys,
        "duplicate_keys_t0": len(d0["duplicate_keys"]),
        "duplicate_keys_t4": len(d4["duplicate_keys"]),
        "n_events_with_any_diff": n_events_with_any_diff,
        "deterministic_pass": deterministic_pass,
        "collections": per_collection,
        "diff_samples": diff_samples,
        "timing_t0": time_t0,
        "timing_t4": time_t4,
        "reco_log_t0": log_t0,
        "reco_log_t4": log_t4,
    }
    atomic_write_json(Path(args.out_json), summary)
    print(
        f"[compare_stage5_mt] OK {args.task_id}: n_events={len(keys0)}, "
        f"event_diffs={n_events_with_any_diff}, deterministic_pass={deterministic_pass}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 5A AthenaMT xAOD dumper & bit-identical comparator.")
    parser.add_argument("--mode", choices=["dump", "compare"], required=True)
    parser.add_argument("--xaod", default="")
    parser.add_argument("--nevents", type=int, default=-1)
    parser.add_argument("--out-pkl", default="")
    parser.add_argument("--pkl-t0", default="")
    parser.add_argument("--pkl-t4", default="")
    parser.add_argument("--log-t0", default="")
    parser.add_argument("--log-t4", default="")
    parser.add_argument("--time-t0", default="")
    parser.add_argument("--time-t4", default="")
    parser.add_argument("--task-id", default="")
    parser.add_argument("--arm", default="")
    parser.add_argument("--expected-nevents", type=int, default=200)
    parser.add_argument("--out-json", default="")
    args = parser.parse_args()

    if args.mode == "dump":
        return run_dump(args)
    return run_compare(args)


if __name__ == "__main__":
    raise SystemExit(main())
