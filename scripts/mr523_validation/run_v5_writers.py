#!/usr/bin/env python3
"""Athena 24.0.41 Reconstruction Runner for V5 (States & Summary Writer Closure, Blocker 6).

Runs real `CKF2Cfg(..., noDiagnostics=False, StatesWriter=True, SummaryWriter=True)` in
3-station forward AND backward modes on MC24 muon + pion/kaon/GENIE datasets without writing
any large xAOD output file.
"""

from __future__ import annotations

import argparse
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="Run V5 CKF2 with StatesWriter & SummaryWriter enabled.")
    parser.add_argument("--input-file", required=True)
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--nevents", type=int, default=50)
    parser.add_argument("--geometry-rotation", action="store_true")
    parser.add_argument("--tracking-preset", choices=["legacy", "tuned"], default="tuned")
    parser.add_argument("--tag", default="v5")
    args = parser.parse_args()

    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserActsKalmanFilter.CKF2Config import CKF2Cfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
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
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-06"
    flags.Exec.SkipEvents = int(args.skip)
    flags.Input.Files = [args.input_file]

    flags.TrackingGeometry.GeometryRotation = bool(args.geometry_rotation)
    flags.TrackingGeometry.MaterialSource = (
        "RotatedInput" if args.geometry_rotation else "UnrotatedInput"
    )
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

    # 3-station forward CKF2 with StatesWriter & SummaryWriter enabled
    acc.merge(
        CKF2Cfg(
            flags,
            maskedLayers=[0, 1, 2, 3, 4, 5],
            name="CKF_V5_3st_fwd",
            actsOutputTag=f"{args.tag}_3st_fwd",
            OutputCollection="CKFTrackCollectionWithoutIFT",
            BackwardPropagation=False,
            noDiagnostics=False,
            StatesWriter=True,
            SummaryWriter=True,
        )
    )
    # 3-station backward CKF2 with StatesWriter & SummaryWriter enabled
    acc.merge(
        CKF2Cfg(
            flags,
            maskedLayers=[0, 1, 2, 3, 4, 5],
            name="CKF_V5_3st_bwd",
            actsOutputTag=f"{args.tag}_3st_bwd",
            OutputCollection="CKFTrackCollectionBackwardWithoutIFT",
            BackwardPropagation=True,
            noDiagnostics=False,
            StatesWriter=True,
            SummaryWriter=True,
        )
    )

    acc.foreach_component("*").OutputLevel = INFO
    ev_loop = CompFactory.AthenaEventLoopMgr()
    ev_loop.EventPrintoutInterval = 10
    acc.addService(ev_loop)
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"

    sc = acc.run(maxEvents=int(args.nevents))
    return 0 if sc.isSuccess() else 1


if __name__ == "__main__":
    raise SystemExit(main())
