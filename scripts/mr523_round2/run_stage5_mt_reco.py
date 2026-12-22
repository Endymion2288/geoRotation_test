#!/usr/bin/env python3
"""Athena 24.0.41 Reconstruction Driver for Stage 5A (200-Event AthenaMT Determinism).

Runs full 4-CKF reconstruction on 200 consecutive MC24 `100047` events with either:
  - `--threads 0` (serial AthenaEventLoopMgr, NumThreads=0, NumConcurrentEvents=1)
  - `--threads 4` (AthenaMT AthenaHiveEventLoopMgr, NumThreads=4, NumConcurrentEvents=4)
in either `cand_unrot_legacy` (default unrotated + legacy) or `cand_rot_tuned` (rotated + tuned),
writing ALL 4 CKF TrackCollections (`CKFTrackCollection`, `CKFTrackCollectionBackward`,
`CKFTrackCollectionWithoutIFT`, `CKFTrackCollectionBackwardWithoutIFT`) to a local scratch xAOD.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 5A AthenaMT determinism reconstruction runner.")
    parser.add_argument("--input-file", required=True)
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--nevents", type=int, default=200)
    parser.add_argument("--threads", type=int, choices=[0, 4], required=True)
    parser.add_argument("--geometry-rotation", action="store_true")
    parser.add_argument("--tracking-preset", choices=["legacy", "tuned"], default="legacy")
    parser.add_argument("--out-xaod", required=True)
    args = parser.parse_args()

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
    from TrackerPrepRawDataFormation.TrackerPrepRawDataFormationConfig import (
        FaserSCT_ClusterizationCfg,
    )
    from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg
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

    flags.TrackingGeometry.GeometryRotation = bool(args.geometry_rotation)
    flags.TrackingGeometry.MaterialSource = (
        "RotatedInput" if args.geometry_rotation else "UnrotatedInput"
    )
    flags.FaserActs.TrackingPreset = args.tracking_preset

    flags.addFlag("Output.xAODFileName", args.out_xaod)
    flags.Output.ESDFileName = "stage5_mt-ESD.root"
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
    # Thread-safe tracker-only pipeline (WaveformReconstructionTool uses non-thread-safe TMinuit)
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
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"

    sc = acc.run(maxEvents=int(args.nevents))
    return 0 if sc.isSuccess() else 1


if __name__ == "__main__":
    raise SystemExit(main())
