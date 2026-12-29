#!/usr/bin/env python3
"""Inline Athena 2-track overlay runner compatible with ALL Phase F arms (B0-B7 + A1).

Matches proven `geoRotation_test/configs/overlay_reco_ntuple.py` parity with
`faser_reco.py --isOverlay`: runs Clusterization -> SpacePoint -> SegmentFit ->
GhostBusters -> 3-station forward CKF2 -> inline `TwoTrackOverlayNTuplerAlg`
directly on StoreGate (zero xAOD written).
Supports:
  - none (B0, A1)
  - acts_flag_false / acts_flag_true (B1, B4, B5, B6, B7)
  - legacy_flag_false / legacy_flag_true_tuned (B2, B3)
"""

from __future__ import annotations

import argparse
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input_file")
    parser.add_argument("--outfile", required=True)
    parser.add_argument("--isMC", action="store_true")
    parser.add_argument("--cond", default="OFLCOND-FASER-05")
    parser.add_argument("--nevents", type=int, default=-1)
    parser.add_argument(
        "--rot-mode",
        default="none",
        choices=(
            "none",
            "acts_flag_false",
            "acts_flag_true",
            "legacy_flag_false",
            "legacy_flag_true_tuned",
        ),
    )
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
    try:
        from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg
    except ImportError:
        from FaserActsKalmanFilter.GhostBustersConfig import GhostBustersCfg
    from TrackerSegmentFit.TrackerSegmentFitConfig import SegmentFitAlgCfg
    from TrackerSpacePointFormation.TrackerSpacePointFormationConfig import (
        TrackerSpacePointFinderCfg,
    )

    Configurable.configurableRun3Behavior = True

    flags = initConfigFlags()
    flags.Input.Files = [args.input_file]
    flags.Input.isMC = args.isMC
    flags.Input.ProjectName = "data20"
    flags.IOVDb.GlobalTag = args.cond
    flags.IOVDb.DatabaseInstance = "OFLP200" if args.isMC else "CONDBR3"
    flags.GeoModel.FaserVersion = "FASERNU-04"

    if not args.isMC:
        flags.Input.TypedCollections = []
        flags.Input.MetadataItems = []

    if args.rot_mode in ("acts_flag_false", "acts_flag_true"):
        rot_val = args.rot_mode == "acts_flag_true"
        flags.TrackingGeometry.MaterialSource = (
            "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
        )
        if not flags.hasFlag("TrackingGeometry.ActsGeometryRotation"):
            flags.addFlag("TrackingGeometry.ActsGeometryRotation", rot_val)
        else:
            flags.TrackingGeometry.ActsGeometryRotation = rot_val
    elif args.rot_mode in ("legacy_flag_false", "legacy_flag_true_tuned"):
        rot_val = args.rot_mode == "legacy_flag_true_tuned"
        flags.TrackingGeometry.MaterialSource = (
            "RotatedInput" if rot_val else "UnrotatedInput"
        )
        if flags.hasFlag("TrackingGeometry.GeometryRotation"):
            flags.TrackingGeometry.GeometryRotation = rot_val
        if rot_val and flags.hasFlag("FaserActs.TrackingPreset"):
            flags.FaserActs.TrackingPreset = "tuned"
    else:
        flags.TrackingGeometry.MaterialSource = (
            "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
        )

    flags.lock()

    acc = MainServicesCfg(flags)
    acc.merge(PoolReadCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    acc.merge(
        FaserSCT_ClusterizationCfg(
            flags,
            DataObjectName="SCT_RDOs",
            checkBadChannels=True,
        )
    )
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
    acc.merge(
        CKF2Cfg(
            flags,
            name="CKF_woIFT",
            actsOutputTag="overlay_ckf2",
            maskedLayers=[0, 1, 2, 3, 4, 5],
            BackwardPropagation=False,
            noDiagnostics=True,
            OutputCollection="CKFTrackCollectionWithoutIFT",
        )
    )

    acc.addEventAlgo(CompFactory.TwoTrackOverlayNTuplerAlg("TwoTrackOverlayNTuplerAlg"))
    hist_svc = CompFactory.THistSvc()
    hist_svc.Output += [f"HIST DATAFILE='{args.outfile}' OPT='RECREATE'"]
    acc.addService(hist_svc)

    if not args.isMC:
        replica_svc = acc.getService("DBReplicaSvc")
        replica_svc.COOLSQLiteVetoPattern = ""
        replica_svc.UseCOOLSQLite = True
        replica_svc.UseCOOLFrontier = False
        replica_svc.UseGeomSQLite = True

    acc.foreach_component("*").OutputLevel = INFO
    sc = acc.run(maxEvents=args.nevents)
    return 0 if sc.isSuccess() else 1


if __name__ == "__main__":
    sys.exit(main())
