#!/usr/bin/env python3
"""Inline Athena 2-track overlay runner compatible with ALL Phase F / F-v2 arms
(B0, B0_prereq, B1..B8, A1, and Part 1 single-factor B1 ablation F2..F6).

Uses uniform CVMFS material map across arms by default (preventing material-source
confounding), accepts explicit `--geom`, sets MC vs data ProjectName cleanly, and
forwards Part 1 ablation Gaudi::Property switches when provided.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from run_phase_f_reco import (  # noqa: E402
    apply_and_verify_ckf2_switches,
    prepare_ckf2_kwargs,
)

CVMFS_MATERIAL_MAP = (
    "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
)


def _geom_to_faser_version(geom: str) -> str:
    g = geom.strip().upper()
    if "05" in g:
        return "FASERNU-05"
    if "04" in g:
        return "FASERNU-04"
    if "03" in g:
        return "FASERNU-03"
    if "TB" in g:
        return "FASER-TB01"
    return "FASER-01"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input_file")
    parser.add_argument("--outfile", required=True)
    parser.add_argument("--isMC", action="store_true")
    parser.add_argument("--geom", default=None, help="Geometry tag (e.g. TI12MC04, TI12Data04, TI12Data05)")
    parser.add_argument("--cond", default="OFLCOND-FASER-05")
    parser.add_argument("--nevents", type=int, default=-1)
    parser.add_argument("--material-source", default=CVMFS_MATERIAL_MAP)
    parser.add_argument("--mrd-switches-json", default=None, help="JSON dict of individual MR D switches")
    parser.add_argument("--ablation-json", default=None, help="JSON dict of Part 1 B1 ablation switches (F2..F6)")
    parser.add_argument(
        "--rot-mode",
        default="none",
        choices=(
            "none",
            "acts_flag_false",
            "acts_flag_true",
            "acts_flag_true_mrd",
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

    geom_tag = args.geom or ("TI12MC04" if args.isMC else "TI12Data04")

    flags = initConfigFlags()
    flags.Input.Files = [args.input_file]
    flags.Input.isMC = args.isMC
    flags.Input.ProjectName = "mc24_13p6TeV" if args.isMC else "data20"
    flags.IOVDb.GlobalTag = args.cond
    flags.IOVDb.DatabaseInstance = "OFLP200" if args.isMC else "CONDBR3"
    flags.GeoModel.FaserVersion = _geom_to_faser_version(geom_tag)

    if not args.isMC:
        flags.Input.TypedCollections = []
        flags.Input.MetadataItems = []

    if args.rot_mode in ("acts_flag_false", "acts_flag_true", "acts_flag_true_mrd"):
        rot_val = args.rot_mode in ("acts_flag_true", "acts_flag_true_mrd")
        flags.TrackingGeometry.MaterialSource = args.material_source
        if not flags.hasFlag("TrackingGeometry.ActsGeometryRotation"):
            flags.addFlag("TrackingGeometry.ActsGeometryRotation", rot_val)
        else:
            flags.TrackingGeometry.ActsGeometryRotation = rot_val
    elif args.rot_mode in ("legacy_flag_false", "legacy_flag_true_tuned"):
        rot_val = args.rot_mode == "legacy_flag_true_tuned"
        flags.TrackingGeometry.MaterialSource = args.material_source
        if flags.hasFlag("TrackingGeometry.GeometryRotation"):
            flags.TrackingGeometry.GeometryRotation = rot_val
        if rot_val and flags.hasFlag("FaserActs.TrackingPreset"):
            flags.FaserActs.TrackingPreset = "tuned"
    else:
        flags.TrackingGeometry.MaterialSource = args.material_source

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

    ckf_kwargs = dict(
        name="CKF_woIFT",
        actsOutputTag="overlay_ckf2",
        maskedLayers=[0, 1, 2, 3, 4, 5],
        BackwardPropagation=False,
        noDiagnostics=True,
        OutputCollection="CKFTrackCollectionWithoutIFT",
    )

    # Apply Part 1 single-factor B1 ablation & MR D runtime switches cleanly & fail-closed
    abl_raw = args.ablation_json or os.environ.get("MR523_ABLATION_JSON", "")
    abl = json.loads(abl_raw) if abl_raw and abl_raw.strip() not in ("", "{}") else {}
    mrd_sw_raw = args.mrd_switches_json or os.environ.get("MR523_MRD_SWITCHES_JSON", "")
    mrd_switches = json.loads(mrd_sw_raw) if mrd_sw_raw and mrd_sw_raw.strip() not in ("", "{}") else {}
    mrd_enabled = (
        args.rot_mode == "acts_flag_true_mrd"
        or os.environ.get("MR523_MRD_ENABLED") == "1"
    )

    ckf_kwargs = prepare_ckf2_kwargs(ckf_kwargs, mrd_enabled=mrd_enabled, mrd_switches=mrd_switches)
    ckf_acc = CKF2Cfg(flags, **ckf_kwargs)

    # Apply/verify TrackSeed (covLoc0/covLoc1, UseLocalTangent, covPhi) and
    # CKF_woIFT / KalmanFitterTool switches — raises RuntimeError if ANY switch is unapplied!
    if abl or mrd_enabled or mrd_switches:
        ckf_alg = ckf_acc.getEventAlgo("CKF_woIFT")
        rotated = bool(
            flags.hasFlag("TrackingGeometry.ActsGeometryRotation")
            and flags.TrackingGeometry.ActsGeometryRotation
        )
        applied = apply_and_verify_ckf2_switches(
            ckf_alg,
            ablation=abl,
            mrd_enabled=mrd_enabled,
            mrd_switches=mrd_switches,
            rotated=rotated,
        )
        print(
            f"[overlay_phase_f] Applied switches to CKF_woIFT (rotated={rotated}): {sorted(applied)}",
            flush=True,
        )

    acc.merge(ckf_acc)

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
