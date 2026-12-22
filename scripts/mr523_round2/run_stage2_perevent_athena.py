#!/usr/bin/env python3
"""Athena 24.0.41 Per-Event Timing & ChronoStatSvc Driver for Stage 2.

Mirrors `faser_reco.py --isMC --geom TI12MC04` (full 4-CKF reconstruction) on both
official `master` (dbe925de) and candidate `92edaf0d`, setting:
  - `AthenaEventLoopMgr.EventPrintoutInterval = 1` (emits start/done markers on every event
    so the outer line-timestamper captures exact per-event wall ms p50/p95/p99/max)
  - `ChronoAuditor` / `ChronoStatSvc` enabled (emits per-algorithm CPU summary for CKF2,
    CKF_Back, CKF_woIFT, CKF_Back_woIFT at finalize).
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

MASTER_UNROT_MAP = (
    "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 2 per-event timing driver.")
    parser.add_argument("--input-file", required=True)
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--nevents", type=int, default=100)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--geometry-rotation", action="store_true")
    parser.add_argument("--tracking-preset", default="legacy")
    parser.add_argument("--out-xaod", default="stage2_perevent-xAOD.root")
    args = parser.parse_args()

    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from AthenaPoolCnvSvc.PoolWriteConfig import PoolWriteCfg
    from CaloRecAlgs.CaloRecAlgsConfig import (
        CalorimeterReconstructionCfg,
        CalorimeterReconstructionOutputCfg,
    )
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserActsKalmanFilter.CKF2Config import CKF2Cfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from OutputStreamAthenaPool.OutputStreamConfig import OutputStreamCfg
    from Reconstruction.xAODTruthCnvAlgConfig import xAODTruthCnvAlgCfg
    from TrackerPrepRawDataFormation.TrackerPrepRawDataFormationConfig import (
        FaserSCT_ClusterizationCfg,
    )
    from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg
    from TrackerSegmentFit.TrackerSegmentFitConfig import SegmentFitAlgCfg
    from TrackerSpacePointFormation.TrackerSpacePointFormationConfig import (
        TrackerSpacePointFinderCfg,
    )
    from WaveRecAlgs.WaveRecAlgsConfig import (
        WaveformReconstructionCfg,
        WaveformReconstructionOutputCfg,
    )
    from xAODMetaDataCnv.InfileMetaDataConfig import SetupMetaDataForStreamCfg

    Configurable.configurableRun3Behavior = True

    flags = initConfigFlags()
    flags.Input.isMC = True
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.Input.ProjectName = "data20"
    flags.Exec.SkipEvents = int(args.skip)
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-06"
    flags.Input.Files = [args.input_file]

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
    flags.Output.ESDFileName = "stage2_perevent-ESD.root"
    flags.Output.doWriteESD = False
    flags.addFlag("Output.doWritexAOD", True)
    flags.lock()

    acc = MainServicesCfg(flags)
    acc.merge(PoolWriteCfg(flags))
    acc.merge(PoolReadCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    acc.merge(WaveformReconstructionCfg(flags, KeepAll=False, Prescale=23, KeepOverflow=False))
    acc.merge(CalorimeterReconstructionCfg(flags, MC_calibTag=""))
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

    acc.merge(xAODTruthCnvAlgCfg(flags))
    itemList = [
        "xAOD::EventInfo#*",
        "xAOD::EventAuxInfo#*",
        "xAOD::FaserTriggerData#*",
        "xAOD::FaserTriggerDataAux#*",
        "FaserSiHitCollection#*",
        "FaserSCT_RDO_Container#SCT_RDOs*",
        "FaserSCT_SpacePointContainer#*",
        "Tracker::FaserSCT_ClusterContainer#*",
        "TrackCollection#CKFTrackCollection*",
        "TrackCollection#SegmentFit*",
        "xAOD::FaserEventInfo#*",
        "xAOD::FaserEventInfoAux#*",
        "FaserPixel::PixelRecHitContainer#PixelRecHit",
        "McEventCollection#*",
        "TrackerSimDataCollection#*",
        "PixelTruthCollection#PixelTruth",
    ]
    acc.merge(OutputStreamCfg(flags, "xAOD", itemList))
    acc.merge(SetupMetaDataForStreamCfg(flags, "xAOD"))
    acc.merge(WaveformReconstructionOutputCfg(flags))
    acc.merge(CalorimeterReconstructionOutputCfg(flags))

    # Enable ChronoAuditor / ChronoStatSvc for per-algorithm CPU summary
    acc.addAuditor(CompFactory.ChronoAuditor())
    auditor_svc = acc.getService("AuditorSvc")
    auditor_svc.Enable = True
    chrono_svc = CompFactory.ChronoStatSvc(
        ChronoPrintOutTable=True,
        PrintUserTime=True,
        PrintSystemTime=True,
        PrintEllapsedTime=True,
        OutputLevel=INFO,
    )
    acc.addService(chrono_svc, create=True)

    acc.foreach_component("*").OutputLevel = INFO
    ev_loop = CompFactory.AthenaEventLoopMgr()
    ev_loop.EventPrintoutInterval = 1
    acc.addService(ev_loop)
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"

    sc = acc.run(maxEvents=int(args.nevents))
    return 0 if sc.isSuccess() else 1


if __name__ == "__main__":
    raise SystemExit(main())
