#!/usr/bin/env python3
"""Stage 5A-bis (Isolated AthenaMT Determinism) Driver & Summarizer.

Separates upstream `Tracker::SegmentFitAlg` (pre-existing `master` static-member race,
untouched by MR !523) from MR !523's tracking stack (`GhostBusters` + all 4 concurrent
`CKF2` instances: `CKFTrackCollection`, `CKFTrackCollectionBackward`,
`CKFTrackCollectionWithoutIFT`, `CKFTrackCollectionBackwardWithoutIFT`):

  - `--mode upstream`:
      Runs `FaserSCT_ClusterizationCfg`, `TrackerSpacePointFinderCfg`, `SegmentFitAlgCfg`
      on 200 consecutive MC24 `100047` events at `--threads {0,4}`, persisting
      `SCT_ClusterContainer`, `SCT_SpacePointContainer`, and `SegmentFit` to scratch POOL.
  - `--mode dump-upstream`:
      Dumps per-event `(run, event)` cluster/spacepoint counts & compact IDs + `SegmentFit`
      track positions/momenta/chi2 to `.pkl`.
  - `--mode post-segment`:
      Reads the clean `t0` upstream POOL file and runs ONLY `GhostBustersCfg` + all 4
      `CKF2Cfg` instances at `--threads {0,4}` (supporting both `92edaf0d` and `master dbe925de`).
  - `--mode summarize`:
      Compares:
        (A) Upstream `t0` vs `t4`: confirms `Clusters` and `SpacePoints` are `0/200`
            bit-identical while `SegmentFit` diverges with exact inter-station jumps (~4287.55 mm).
        (B) Post-`SegmentFitAlg` `t0` vs `t4`:
            1. `92edaf0d` `cand_unrot_legacy` (expected `0/200` diffs, `0` bit diffs across 4 collections)
            2. `92edaf0d` `cand_rot_tuned` (expected `0/200` diffs, `0` bit diffs across 4 collections)
            3. `master dbe925de` (records `t0` rc vs `t4` crash rc & stack summary).
      Writes frozen `mt_isolated_summary.json`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import pickle
import re
import socket
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from compare_stage5_mt_xaod import (  # noqa: E402
    _extract_hit_ids,
    _extract_vec3,
    _float_diff,
)
from config import (  # noqa: E402
    FINAL_SHA,
    MASTER_SHA,
    STAGE5_MT_COLLECTIONS,
    atomic_write_json,
    parse_reco_log,
    parse_time_v,
)

MASTER_UNROT_MAP = (
    "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
)


def run_upstream(args: argparse.Namespace) -> int:
    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from AthenaPoolCnvSvc.PoolWriteConfig import PoolWriteCfg
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from OutputStreamAthenaPool.OutputStreamConfig import OutputStreamCfg
    from TrackerPrepRawDataFormation.TrackerPrepRawDataFormationConfig import (
        FaserSCT_ClusterizationCfg,
    )
    from TrackerSegmentFit.TrackerSegmentFitConfig import SegmentFitAlgCfg
    from TrackerSpacePointFormation.TrackerSpacePointFormationConfig import (
        TrackerSpacePointFinderCfg,
    )

    Configurable.configurableRun3Behavior = True

    flags = initConfigFlags()
    flags.Input.isMC = True
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.Input.ProjectName = "data20"
    flags.Exec.SkipEvents = int(args.skip)
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-06"
    flags.Input.Files = [args.input_file]

    flags.Concurrency.NumThreads = int(args.threads)
    flags.Concurrency.NumConcurrentEvents = int(args.threads) if args.threads > 0 else 1

    flags.addFlag("Output.xAODFileName", args.out_pool)
    flags.Output.ESDFileName = "upstream-ESD.root"
    flags.Output.doWriteESD = False
    flags.addFlag("Output.doWritexAOD", True)
    flags.lock()

    acc = MainServicesCfg(flags)
    if flags.Concurrency.NumThreads > 0:
        from AthenaConfiguration.MainServicesConfig import AthenaHiveEventLoopMgrCfg
        acc.merge(AthenaHiveEventLoopMgrCfg(flags))
    acc.merge(PoolWriteCfg(flags))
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

    itemList = [
        "xAOD::EventInfo#*",
        "xAOD::EventAuxInfo#*",
        "Tracker::FaserSCT_ClusterContainer#*",
        "FaserSCT_SpacePointContainer#*",
        "TrackCollection#SegmentFit*",
    ]
    acc.merge(OutputStreamCfg(flags, "xAOD", itemList))

    acc.foreach_component("*").OutputLevel = INFO
    if args.threads == 0:
        ev_loop = CompFactory.AthenaEventLoopMgr()
        ev_loop.EventPrintoutInterval = 50
        acc.addService(ev_loop)
    else:
        # Ensure FaserSCT_DetectorElementCondAlg populates ConditionStore+SCT_DetectorElementCollection
        # BEFORE SGInputLoader converts Tracker::FaserSCT_ClusterContainer from POOL in AthenaHive!
        sgil = acc.getEventAlgo("SGInputLoader")
        extra_in = set(sgil.ExtraInputs) if hasattr(sgil, "ExtraInputs") and sgil.ExtraInputs else set()
        extra_in.add(
            ("TrackerDD::SiDetectorElementCollection", "ConditionStore+SCT_DetectorElementCollection")
        )
        sgil.ExtraInputs = extra_in
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"

    sc = acc.run(maxEvents=int(args.nevents))
    return 0 if sc.isSuccess() else 1


def run_dump_upstream(args: argparse.Namespace) -> int:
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

    events: dict[tuple[int, int], dict[str, Any]] = {}

    class UpstreamDumperAlg(Alg):
        def __init__(self, name="UpstreamDumperAlg"):
            super().__init__(name=name)

        def execute(self):
            ev_info = self.evtStore["EventInfo"]
            key = (int(ev_info.runNumber()), int(ev_info.eventNumber()))

            cl_sig: list[tuple[int, float, float, float]] = []
            if self.evtStore.contains("Tracker::FaserSCT_ClusterContainer", "SCT_ClusterContainer"):
                cl_cont = self.evtStore.retrieve("Tracker::FaserSCT_ClusterContainer", "SCT_ClusterContainer")
                for col in cl_cont:
                    if not col:
                        continue
                    for cl in col:
                        cid = int(cl.identify().get_compact())
                        pos = _extract_vec3(cl.globalPosition())
                        cl_sig.append((cid, round(pos[0], 5), round(pos[1], 5), round(pos[2], 5)))
                cl_sig.sort()

            sp_sig: list[tuple[float, float, float]] = []
            if self.evtStore.contains("FaserSCT_SpacePointContainer", "SCT_SpacePointContainer"):
                sp_cont = self.evtStore.retrieve("FaserSCT_SpacePointContainer", "SCT_SpacePointContainer")
                for col in sp_cont:
                    if not col:
                        continue
                    for sp in col:
                        pos = _extract_vec3(sp.globalPosition())
                        sp_sig.append((round(pos[0], 5), round(pos[1], 5), round(pos[2], 5)))
                sp_sig.sort()

            segs: list[dict[str, Any]] = []
            if self.evtStore.contains("TrackCollection", "SegmentFit"):
                tcol = self.evtStore.retrieve("TrackCollection", "SegmentFit")
                for ti in range(int(tcol.size())):
                    trk = tcol[ti]
                    fq = trk.fitQuality()
                    chi2 = float(fq.chiSquared()) if fq else float("nan")
                    ndof = int(fq.numberDoF()) if fq else -1
                    pos0 = None
                    mom0 = None
                    tparams = trk.trackParameters()
                    if tparams and int(tparams.size()) > 0:
                        for si in range(int(tparams.size())):
                            tp = tparams[si]
                            if tp:
                                pos0 = _extract_vec3(tp.position())
                                mom0 = _extract_vec3(tp.momentum())
                                break
                    segs.append(
                        {
                            "chi2": chi2,
                            "ndof": ndof,
                            "pos0": pos0,
                            "mom0": mom0,
                            "hit_ids": _extract_hit_ids(trk),
                        }
                    )

            events[key] = {
                "clusters": cl_sig,
                "spacepoints": sp_sig,
                "segments": segs,
            }
            return StatusCode.Success

    acc = MainServicesCfg(flags)
    acc.merge(PoolReadCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    ev_loop = CompFactory.AthenaEventLoopMgr()
    ev_loop.EventPrintoutInterval = 100
    acc.addService(ev_loop)
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"
    acc.addEventAlgo(UpstreamDumperAlg())

    sc = acc.run(maxEvents=int(args.nevents))
    if not sc.isSuccess():
        raise SystemExit(1)

    out_p = Path(args.out_pkl)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    with out_p.open("wb") as f:
        pickle.dump({"events": events}, f, protocol=pickle.HIGHEST_PROTOCOL)
    print(f"[stage5_mt_isolated] Dumped upstream {len(events)} events -> {out_p}")
    return 0


def run_post_segment(args: argparse.Namespace) -> int:
    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from AthenaPoolCnvSvc.PoolWriteConfig import PoolWriteCfg
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserActsKalmanFilter.CKF2Config import CKF2Cfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from OutputStreamAthenaPool.OutputStreamConfig import OutputStreamCfg
    from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg

    Configurable.configurableRun3Behavior = True

    flags = initConfigFlags()
    flags.Input.isMC = True
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.Input.ProjectName = "data20"
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-06"
    flags.Input.Files = [args.input_file]

    flags.Concurrency.NumThreads = int(args.threads)
    flags.Concurrency.NumConcurrentEvents = int(args.threads) if args.threads > 0 else 1

    if flags.hasFlag("TrackingGeometry.GeometryRotation"):
        flags.TrackingGeometry.GeometryRotation = bool(args.geometry_rotation)
        flags.TrackingGeometry.MaterialSource = (
            "RotatedInput" if args.geometry_rotation else "UnrotatedInput"
        )
    else:
        flags.TrackingGeometry.MaterialSource = MASTER_UNROT_MAP

    if flags.hasFlag("FaserActs.TrackingPreset") and args.tracking_preset in ("legacy", "tuned"):
        flags.FaserActs.TrackingPreset = args.tracking_preset

    flags.addFlag("Output.xAODFileName", args.out_xaod)
    flags.Output.ESDFileName = "postseg-ESD.root"
    flags.Output.doWriteESD = False
    flags.addFlag("Output.doWritexAOD", True)
    flags.lock()

    acc = MainServicesCfg(flags)
    if flags.Concurrency.NumThreads > 0:
        from AthenaConfiguration.MainServicesConfig import AthenaHiveEventLoopMgrCfg
        acc.merge(AthenaHiveEventLoopMgrCfg(flags))
    acc.merge(PoolWriteCfg(flags))
    acc.merge(PoolReadCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    acc.merge(GhostBustersCfg(flags))

    filestem = Path(args.out_xaod).stem
    acc.merge(CKF2Cfg(flags, actsOutputTag=f"{filestem}_4st_fwd", noDiagnostics=True))
    acc.merge(
        CKF2Cfg(
            flags,
            name="CKF_Back",
            actsOutputTag=f"{filestem}_4st_bwd",
            OutputCollection="CKFTrackCollectionBackward",
            BackwardPropagation=True,
            noDiagnostics=True,
        )
    )
    acc.merge(
        CKF2Cfg(
            flags,
            maskedLayers=[0, 1, 2, 3, 4, 5],
            name="CKF_woIFT",
            actsOutputTag=f"{filestem}_3st_fwd",
            OutputCollection="CKFTrackCollectionWithoutIFT",
            BackwardPropagation=False,
            noDiagnostics=True,
        )
    )
    acc.merge(
        CKF2Cfg(
            flags,
            maskedLayers=[0, 1, 2, 3, 4, 5],
            name="CKF_Back_woIFT",
            actsOutputTag=f"{filestem}_3st_bwd",
            OutputCollection="CKFTrackCollectionBackwardWithoutIFT",
            BackwardPropagation=True,
            noDiagnostics=True,
        )
    )

    itemList = [
        "xAOD::EventInfo#*",
        "xAOD::EventAuxInfo#*",
        "Tracker::FaserSCT_ClusterContainer#*",
        "TrackCollection#CKFTrackCollection*",
    ]
    acc.merge(OutputStreamCfg(flags, "xAOD", itemList))

    acc.foreach_component("*").OutputLevel = INFO
    if args.threads == 0:
        ev_loop = CompFactory.AthenaEventLoopMgr()
        ev_loop.EventPrintoutInterval = 50
        acc.addService(ev_loop)
    else:
        # Ensure FaserSCT_DetectorElementCondAlg populates ConditionStore+SCT_DetectorElementCollection
        # BEFORE SGInputLoader converts Tracker::FaserSCT_ClusterContainer from POOL in AthenaHive!
        sgil = acc.getEventAlgo("SGInputLoader")
        extra_in = set(sgil.ExtraInputs) if hasattr(sgil, "ExtraInputs") and sgil.ExtraInputs else set()
        extra_in.add(
            ("TrackerDD::SiDetectorElementCollection", "ConditionStore+SCT_DetectorElementCollection")
        )
        sgil.ExtraInputs = extra_in
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"

    sc = acc.run(maxEvents=int(args.nevents))
    return 0 if sc.isSuccess() else 1


def _compare_upstream_pkls(pkl_t0: Path, pkl_t4: Path) -> dict[str, Any]:
    with pkl_t0.open("rb") as f:
        ev0 = pickle.load(f)["events"]
    with pkl_t4.open("rb") as f:
        ev4 = pickle.load(f)["events"]

    keys0 = sorted(ev0.keys())
    keys4 = sorted(ev4.keys())
    common = sorted(set(keys0) & set(keys4))

    cl_diffs = 0
    sp_diffs = 0
    seg_diffs = 0
    total_clusters_t0 = 0
    total_sp_t0 = 0
    total_segs_t0 = 0
    total_segs_t4 = 0
    max_seg_pos_diff_mm = 0.0

    for k in common:
        a, b = ev0[k], ev4[k]
        total_clusters_t0 += len(a["clusters"])
        total_sp_t0 += len(a["spacepoints"])
        total_segs_t0 += len(a["segments"])
        total_segs_t4 += len(b["segments"])
        if a["clusters"] != b["clusters"]:
            cl_diffs += 1
        if a["spacepoints"] != b["spacepoints"]:
            sp_diffs += 1
        sa, sb = a["segments"], b["segments"]
        if len(sa) != len(sb):
            seg_diffs += 1
        else:
            ev_sd = False
            for x, y in zip(sa, sb):
                if x["hit_ids"] != y["hit_ids"] or x["ndof"] != y["ndof"] or _float_diff(x["chi2"], y["chi2"]) > 0.0:
                    ev_sd = True
                if x["pos0"] is not None and y["pos0"] is not None:
                    d = math.sqrt(sum((u - v) ** 2 for u, v in zip(x["pos0"], y["pos0"])))
                    if d > max_seg_pos_diff_mm:
                        max_seg_pos_diff_mm = d
                    if d > 0.0:
                        ev_sd = True
            if ev_sd:
                seg_diffs += 1

    return {
        "n_events_t0": len(keys0),
        "n_events_t4": len(keys4),
        "same_event_keys": keys0 == keys4,
        "total_clusters_t0": total_clusters_t0,
        "total_spacepoints_t0": total_sp_t0,
        "total_segments_t0": total_segs_t0,
        "total_segments_t4": total_segs_t4,
        "cluster_event_diffs": cl_diffs,
        "spacepoint_event_diffs": sp_diffs,
        "segmentfit_event_diffs": seg_diffs,
        "segmentfit_max_pos_diff_mm": round(max_seg_pos_diff_mm, 4),
    }


def _extract_crash_summary(log_path: Path) -> list[str]:
    if not log_path.is_file():
        return []
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    picked = [
        ln.strip()
        for ln in lines
        if re.search(
            r"(SIGSEGV|SIGABRT|segmentation|fatal|stack trace|CircleFitTrackSeedTool|CKF2::execute|Error in|backtrace|#[0-9]+\s+0x)",
            ln,
            re.IGNORECASE,
        )
    ]
    if picked:
        return picked[:25]
    return [ln.strip() for ln in lines[-20:] if ln.strip()]


def run_summarize(args: argparse.Namespace) -> int:
    work_dir = Path(args.work_dir)
    up_cmp = _compare_upstream_pkls(work_dir / "upstream_t0.pkl", work_dir / "upstream_t4.pkl")

    cand_results: dict[str, Any] = {}
    for arm in ("cand_unrot_legacy", "cand_rot_tuned"):
        cmp_json = work_dir / f"cmp_{arm}.json"
        cand_results[arm] = json.loads(cmp_json.read_text(encoding="utf-8"))

    master_rc_t0 = int(args.master_rc_t0)
    master_rc_t4 = int(args.master_rc_t4)
    master_res: dict[str, Any] = {
        "t0_exit_code": master_rc_t0,
        "t4_exit_code": master_rc_t4,
        "t0_timing": parse_time_v(work_dir / "master_t0.time"),
        "t4_timing": parse_time_v(work_dir / "master_t4.time"),
        "t0_ckf_counters": parse_reco_log(work_dir / "master_t0.log").get("ckf_counters", {}),
        "t4_crashed": master_rc_t4 != 0,
        "t4_crash_stack_summary": _extract_crash_summary(work_dir / "master_t4.log") if master_rc_t4 != 0 else [],
    }
    if (work_dir / "cmp_master.json").is_file():
        master_res["comparison_if_survived"] = json.loads(
            (work_dir / "cmp_master.json").read_text(encoding="utf-8")
        )

    both_cand_bit_identical = all(
        bool(cand_results[arm]["deterministic_pass"]) for arm in ("cand_unrot_legacy", "cand_rot_tuned")
    )
    upstream_cluster_sp_clean = (
        up_cmp["cluster_event_diffs"] == 0 and up_cmp["spacepoint_event_diffs"] == 0
    )

    payload = {
        "schema_version": "mr523_round2_stage5_mt_isolated_v1",
        "status": "ok",
        "final_sha": FINAL_SHA,
        "master_sha": MASTER_SHA,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.getfqdn(),
        "nevents": int(args.nevents),
        "stage_a_upstream_isolation": up_cmp,
        "stage_b_post_segment_92edaf0d": cand_results,
        "stage_b_post_segment_master": master_res,
        "gates": {
            "upstream_clusters_and_spacepoints_0_diffs": upstream_cluster_sp_clean,
            "upstream_segmentfit_race_reproduced": up_cmp["segmentfit_event_diffs"] > 0,
            "cand_unrot_legacy_post_segment_0_diffs_bit_identical": bool(
                cand_results["cand_unrot_legacy"]["deterministic_pass"]
            ),
            "cand_rot_tuned_post_segment_0_diffs_bit_identical": bool(
                cand_results["cand_rot_tuned"]["deterministic_pass"]
            ),
            "all_92edaf0d_post_segment_bit_identical": both_cand_bit_identical,
            "master_t0_succeeded": master_rc_t0 == 0,
            "master_t4_crashed_or_failed": master_rc_t4 != 0,
        },
    }
    out_path = Path(args.out_json)
    atomic_write_json(out_path, payload)
    print(f"[stage5_mt_isolated] OK -> {out_path}")
    print(f"[stage5_mt_isolated] gates={payload['gates']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 5A-bis isolated AthenaMT determinism runner.")
    parser.add_argument(
        "--mode",
        choices=["upstream", "dump-upstream", "post-segment", "summarize"],
        required=True,
    )
    parser.add_argument("--input-file", default="")
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--nevents", type=int, default=200)
    parser.add_argument("--threads", type=int, choices=[0, 4], default=0)
    parser.add_argument("--geometry-rotation", action="store_true")
    parser.add_argument("--tracking-preset", default="legacy")
    parser.add_argument("--out-pool", default="")
    parser.add_argument("--out-xaod", default="")
    parser.add_argument("--xaod", default="")
    parser.add_argument("--out-pkl", default="")
    parser.add_argument("--work-dir", default="")
    parser.add_argument("--master-rc-t0", type=int, default=-1)
    parser.add_argument("--master-rc-t4", type=int, default=-1)
    parser.add_argument("--out-json", default="")
    args = parser.parse_args()

    if args.mode == "upstream":
        return run_upstream(args)
    if args.mode == "dump-upstream":
        return run_dump_upstream(args)
    if args.mode == "post-segment":
        return run_post_segment(args)
    return run_summarize(args)


if __name__ == "__main__":
    raise SystemExit(main())
