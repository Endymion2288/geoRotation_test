#!/usr/bin/env python3
"""Athena 24.0.41 Single-Factor Ablation Runner for Stage 3 (`A2a..A2d`).

Mirrors `faser_reco.py --isMC --geom TI12MC04 --noIFT` 1-to-1 on candidate `92edaf0d`
(`FASERNU-04`, `OFLP200`, `OFLCOND-FASER-06`, `GeometryRotation=False`,
`MaterialSource="UnrotatedInput"`, `TrackingPreset="legacy"`) and applies ONLY the
explicitly requested single-factor real Athena/Gaudi override:
  - `--refit-cov-scale <float>`          : `CKF*.KalmanFitterTool1.SeedCovarianceScale`
  - `--isolate-candidate-smoothing`      : `flags.FaserActs.IsolateCandidateSmoothing = True`
  - `--fix-seed-loc-covariance`          : `flags.FaserActs.FixSeedLocCovariance = True`
  - `--seed-b-field <float>`             : `flags.FaserActs.SeedBFieldTesla = <float>`
  - `--use-local-tangent`                : `flags.FaserActs.UseLocalTangent = True`
  - `--fix-get-y-nan`                    : `flags.FaserActs.FixGetYNaN = True`

Prints `ABLATION_APPLIED_CONFIG_JSON=...` to stdout for full provenance auditing.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 3 single-factor ablation Athena runner (3-st).")
    parser.add_argument("--input-file", required=True)
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--nevents", type=int, default=2500)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--geometry-rotation", action="store_true")
    parser.add_argument("--tracking-preset", choices=["legacy", "tuned"], default="legacy")
    parser.add_argument("--refit-cov-scale", type=float, default=None)
    parser.add_argument("--isolate-candidate-smoothing", action="store_true")
    parser.add_argument("--fix-seed-loc-covariance", action="store_true")
    parser.add_argument("--seed-b-field", type=float, default=None)
    parser.add_argument("--use-local-tangent", action="store_true")
    parser.add_argument("--fix-get-y-nan", action="store_true")
    parser.add_argument("--out-xaod", required=True)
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

    flags.TrackingGeometry.GeometryRotation = bool(args.geometry_rotation)
    flags.TrackingGeometry.MaterialSource = (
        "RotatedInput" if args.geometry_rotation else "UnrotatedInput"
    )
    flags.FaserActs.TrackingPreset = args.tracking_preset

    # Apply ONLY the explicitly requested single-factor ConfigFlags overrides
    if args.isolate_candidate_smoothing:
        flags.FaserActs.IsolateCandidateSmoothing = True
    if args.fix_seed_loc_covariance:
        flags.FaserActs.FixSeedLocCovariance = True
    if args.seed_b_field is not None:
        flags.FaserActs.SeedBFieldTesla = float(args.seed_b_field)
    if args.use_local_tangent:
        flags.FaserActs.UseLocalTangent = True
    if args.fix_get_y_nan:
        flags.FaserActs.FixGetYNaN = True

    flags.addFlag("Output.xAODFileName", args.out_xaod)
    flags.Output.ESDFileName = "ablation-ESD.root"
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
    acc.merge(
        CKF2Cfg(
            flags,
            maskedLayers=[0, 1, 2, 3, 4, 5],
            name="CKF_woIFT",
            actsOutputTag=f"{filestem}_3station_forward",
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
            actsOutputTag=f"{filestem}_3station_backward",
            OutputCollection="CKFTrackCollectionBackwardWithoutIFT",
            BackwardPropagation=True,
            noDiagnostics=True,
        )
    )

    if args.refit_cov_scale is not None:
        for alg_name in ("CKF_woIFT", "CKF_Back_woIFT"):
            ckf_alg = acc.getEventAlgo(alg_name)
            ckf_alg.KalmanFitterTool1.SeedCovarianceScale = float(args.refit_cov_scale)

    # Audit actual applied properties on CKF_woIFT
    ckf_fwd = acc.getEventAlgo("CKF_woIFT")
    applied = {
        "arm": args.arm,
        "geometry_rotation": bool(flags.TrackingGeometry.GeometryRotation),
        "material_source": str(flags.TrackingGeometry.MaterialSource),
        "tracking_preset": str(flags.FaserActs.TrackingPreset),
        "SeedBFieldTesla": float(ckf_fwd.TrackSeed.SeedBFieldTesla),
        "UseLocalTangent": bool(ckf_fwd.TrackSeed.UseLocalTangent),
        "FixGetYNaN": bool(ckf_fwd.TrackSeed.FixGetYNaN),
        "covLoc0": float(ckf_fwd.TrackSeed.covLoc0),
        "covLoc1": float(ckf_fwd.TrackSeed.covLoc1),
        "covPhi": float(ckf_fwd.TrackSeed.covPhi),
        "covTheta": float(ckf_fwd.TrackSeed.covTheta),
        "covQOverP": float(ckf_fwd.TrackSeed.covQOverP),
        "IsolateCandidateSmoothing": bool(ckf_fwd.IsolateCandidateSmoothing),
        "RefitSeedCovarianceScale": float(ckf_fwd.KalmanFitterTool1.SeedCovarianceScale),
    }
    print(f"ABLATION_APPLIED_CONFIG_JSON={json.dumps(applied, sort_keys=True)}", flush=True)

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

    acc.foreach_component("*").OutputLevel = INFO
    ev_loop = CompFactory.AthenaEventLoopMgr()
    ev_loop.EventPrintoutInterval = 100
    acc.addService(ev_loop)
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"

    sc = acc.run(maxEvents=int(args.nevents))
    return 0 if sc.isSuccess() else 1


if __name__ == "__main__":
    raise SystemExit(main())
