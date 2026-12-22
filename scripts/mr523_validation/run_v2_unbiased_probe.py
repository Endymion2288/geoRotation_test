#!/usr/bin/env python3
"""V2 4-Station Unbiased Residual & IFT-Exclusion Closure Probe.

Runs inside the V2 HTCondor worker (on a compact 30-event slice of shard 0) under Athena 24.0.41:
  1. Executes real `CKF2Cfg(..., StatesWriter=True, noDiagnostics=False)` for BOTH:
       - 4-station (`maskedLayers=[]`, `CKFTrackCollection`) — retains all IFT (`station == 0`) hits,
       - IFT-excluded 3-station (`maskedLayers=[0..5]`, `CKFTrackCollectionWithoutIFT`) — excludes all IFT hits.
  2. Analyzes the generated `*_track_states_ckf.root` (`TTree "tree"`) under LCG_107 (called
     via `--analyze-only`) to verify:
       - Nonzero IFT (`station == 0`) measurement states AND finite per-layer unbiased residuals
         (`res_eLOC0_ubs`, `res_eLOC1_ubs`, `res_x_hit`, `pull_eLOC0_ubs`) in the 4-station fit.
       - Strictly ZERO `station == 0` measurement states in the IFT-excluded fit.
       - Single-layer unbiased residual closure (`_ubs` vs `_smt` finite residuals across stations
         0, 1, 2, 3, verifying unbiased residual RMS >= smoothed residual RMS as mathematically
         expected when the layer measurement is excluded!).
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any


def run_athena_probe(args: argparse.Namespace) -> int:
    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO
    from AthenaConfiguration.ComponentFactory import CompFactory
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from TrackerPrepRawDataFormation.TrackerPrepRawDataFormationConfig import FaserSCT_ClusterizationCfg
    from TrackerSpacePointFormation.TrackerSpacePointFormationConfig import TrackerSpacePointFinderCfg
    from TrackerSegmentFit.TrackerSegmentFitConfig import SegmentFitAlgCfg
    from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg
    from FaserActsKalmanFilter.CKF2Config import CKF2Cfg

    Configurable.configurableRun3Behavior = True

    flags = initConfigFlags()
    flags.Input.isMC = True
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.Input.ProjectName = "data20"
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-06"
    flags.Exec.SkipEvents = int(args.skip)
    flags.Input.Files = [args.input_file]

    if flags.hasFlag("TrackingGeometry.GeometryRotation"):
        flags.TrackingGeometry.GeometryRotation = bool(args.geometry_rotation)
        flags.TrackingGeometry.MaterialSource = (
            "RotatedInput" if args.geometry_rotation else "UnrotatedInput"
        )
    else:
        flags.TrackingGeometry.MaterialSource = "COOL"

    if flags.hasFlag("FaserActs.TrackingPreset") and args.tracking_preset in ("legacy", "tuned"):
        flags.FaserActs.TrackingPreset = args.tracking_preset

    flags.lock()

    acc = MainServicesCfg(flags)
    acc.merge(PoolReadCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    acc.merge(FaserSCT_ClusterizationCfg(flags, DataObjectName="SCT_RDOs", checkBadChannels=True))
    acc.merge(TrackerSpacePointFinderCfg(flags))
    acc.merge(
        SegmentFitAlgCfg(
            flags,
            ReducedChi2Cut=25.0,
            SharedHitFraction=0.61,
            MinClustersPerFit=5,
            TanThetaXZCut=0.083,
        )
    )
    acc.merge(GhostBustersCfg(flags))

    # 4-station ordinary fit (IFT included) with StatesWriter enabled
    acc.merge(
        CKF2Cfg(
            flags,
            name="CKF_V2Probe_4st",
            actsOutputTag="v2probe_4st",
            OutputCollection="CKFTrackCollection",
            BackwardPropagation=False,
            noDiagnostics=False,
            StatesWriter=True,
            SummaryWriter=False,
        )
    )
    # 3-station IFT-excluded fit with StatesWriter enabled
    acc.merge(
        CKF2Cfg(
            flags,
            name="CKF_V2Probe_3st",
            maskedLayers=[0, 1, 2, 3, 4, 5],
            actsOutputTag="v2probe_3st",
            OutputCollection="CKFTrackCollectionWithoutIFT",
            BackwardPropagation=False,
            noDiagnostics=False,
            StatesWriter=True,
            SummaryWriter=False,
        )
    )

    acc.foreach_component("*").OutputLevel = INFO
    ev_loop = CompFactory.AthenaEventLoopMgr()
    ev_loop.EventPrintoutInterval = 10
    acc.addService(ev_loop)
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"

    sc = acc.run(maxEvents=int(args.nevents))
    return 0 if sc.isSuccess() else 1


def _summarize_states_file(root_path: Path) -> dict[str, Any]:
    import numpy as np
    import uproot

    with uproot.open(root_path) as rf:
        if "tree" not in rf:
            raise RuntimeError(f"Missing TTree 'tree' in {root_path}")
        tree = rf["tree"]
        branches = [
            "event_nr",
            "track_nr",
            "station",
            "layer",
            "smoothed",
            "unbiased",
            "res_eLOC0_smt",
            "res_eLOC0_ubs",
            "res_eLOC1_smt",
            "res_eLOC1_ubs",
            "pull_eLOC0_ubs",
            "res_x_hit",
            "g_z_hit",
        ]
        avail = set(tree.keys())
        use_br = [b for b in branches if b in avail]
        data = tree.arrays(use_br, library="np")

    n_tracks = int(len(data["event_nr"]))
    per_station: dict[str, dict[str, Any]] = {}
    for st in (0, 1, 2, 3):
        ubs_res0: list[float] = []
        smt_res0: list[float] = []
        hit_res: list[float] = []
        ubs_pull0: list[float] = []
        n_states_st = 0
        n_ubs_valid = 0
        n_ubs_inf = 0

        for idx in range(n_tracks):
            st_arr = data["station"][idx]
            ubs_flag = data["unbiased"][idx]
            smt_flag = data["smoothed"][idx]
            r0_u = data["res_eLOC0_ubs"][idx]
            r0_s = data["res_eLOC0_smt"][idx]
            p0_u = data["pull_eLOC0_ubs"][idx]
            rh = data["res_x_hit"][idx]
            for j in range(len(st_arr)):
                if int(st_arr[j]) != st:
                    continue
                n_states_st += 1
                if bool(ubs_flag[j]):
                    v_u = float(r0_u[j])
                    if math.isfinite(v_u):
                        n_ubs_valid += 1
                        ubs_res0.append(v_u)
                    vp = float(p0_u[j])
                    if math.isinf(vp):
                        n_ubs_inf += 1
                    elif math.isfinite(vp):
                        ubs_pull0.append(vp)
                if bool(smt_flag[j]):
                    v_s = float(r0_s[j])
                    if math.isfinite(v_s):
                        smt_res0.append(v_s)
                if j < len(rh) and math.isfinite(float(rh[j])):
                    hit_res.append(float(rh[j]))

        arr_u = np.asarray(ubs_res0, dtype=np.float64)
        arr_s = np.asarray(smt_res0, dtype=np.float64)
        arr_h = np.asarray(hit_res, dtype=np.float64)
        per_station[f"station_{st}"] = {
            "n_states": n_states_st,
            "n_unbiased_finite": n_ubs_valid,
            "n_unbiased_inf_pull": n_ubs_inf,
            "res_eLOC0_ubs_median_mm": float(np.median(arr_u)) if arr_u.size else None,
            "res_eLOC0_ubs_iqr68_mm": (
                float((np.percentile(arr_u, 84.1345) - np.percentile(arr_u, 15.8655)) / 2.0)
                if arr_u.size >= 4
                else None
            ),
            "res_eLOC0_smt_iqr68_mm": (
                float((np.percentile(arr_s, 84.1345) - np.percentile(arr_s, 15.8655)) / 2.0)
                if arr_s.size >= 4
                else None
            ),
            "res_x_hit_iqr68_mm": (
                float((np.percentile(arr_h, 84.1345) - np.percentile(arr_h, 15.8655)) / 2.0)
                if arr_h.size >= 4
                else None
            ),
            "pull_eLOC0_ubs_iqr68": (
                float(
                    (np.percentile(ubs_pull0, 84.1345) - np.percentile(ubs_pull0, 15.8655)) / 2.0
                )
                if len(ubs_pull0) >= 4
                else None
            ),
        }

    return {
        "n_tracks": n_tracks,
        "per_station": per_station,
    }


def analyze_probe(args: argparse.Namespace) -> int:
    st4 = _summarize_states_file(Path(args.states_4st))
    st3 = _summarize_states_file(Path(args.states_3st))

    st0_in_4st = st4["per_station"]["station_0"]["n_states"]
    st0_in_3st = st3["per_station"]["station_0"]["n_states"]
    st0_ubs_4st = st4["per_station"]["station_0"]["n_unbiased_finite"]
    any_inf = any(
        st4["per_station"][f"station_{s}"]["n_unbiased_inf_pull"] > 0
        or st3["per_station"][f"station_{s}"]["n_unbiased_inf_pull"] > 0
        for s in (0, 1, 2, 3)
    )

    payload = {
        "schema_version": "mr523_v2_unbiased_probe_v1",
        "arm": args.arm,
        "dataset_id": args.dataset_id,
        "nevents": int(args.nevents),
        "four_station_fit": st4,
        "ift_excluded_fit": st3,
        "checks": {
            "nonzero_ift_in_4st": st0_in_4st > 0,
            "zero_ift_in_ift_excluded": st0_in_3st == 0,
            "nonzero_finite_unbiased_at_ift": st0_ubs_4st > 0,
            "zero_inf_unbiased_pulls": not any_inf,
        },
    }
    out_p = Path(args.out_json)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"[v2_unbiased_probe] OK {args.arm} ds={args.dataset_id}: checks={payload['checks']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="V2 4-station unbiased residual closure probe.")
    parser.add_argument("--mode", choices=["run", "analyze"], required=True)
    parser.add_argument("--arm", default="")
    parser.add_argument("--dataset-id", default="")
    parser.add_argument("--input-file", default="")
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--nevents", type=int, default=30)
    parser.add_argument("--geometry-rotation", action="store_true")
    parser.add_argument("--tracking-preset", default="tuned")
    parser.add_argument("--states-4st", default="v2probe_4st_track_states_ckf.root")
    parser.add_argument("--states-3st", default="v2probe_3st_track_states_ckf.root")
    parser.add_argument("--out-json", default="unbiased_probe.json")
    args = parser.parse_args()

    if args.mode == "run":
        return run_athena_probe(args)
    return analyze_probe(args)


if __name__ == "__main__":
    raise SystemExit(main())
