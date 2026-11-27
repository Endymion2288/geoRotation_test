#!/usr/bin/env python3
"""Single-step Athena MC24 seed-vs-truth extraction via unmodified RootSeedWriterTool.

Runs unmodified GeoRotation Calypso (`calypso_sazhang_mr/run`, 218813c2) with:
  - FaserSCT_Clusterization -> TrackerSpacePointFinder -> SegmentFitAlg -> GhostBusters
  - 3-station forward CKF2 (`maskedLayers=[0,1,2,3,4,5]`, `BackwardPropagation=False`)
  - `seedWriter=True`, `noDiagnostics=False`, `StatesWriter=False`, `SummaryWriter=False`
  - Zero xAOD output, zero extra track_states/track_summary files

Produces only the raw `RootSeedWriterTool` ROOT file inside worker local scratch,
which is immediately reduced to a compact flat `TTree("seeds")` by `seed_truth_reduce`
and deleted before staging to EOS.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time


def resolve_geometry(runtype: str) -> str:
    mapping = {
        "TI12Data03": "FASERNU-03",
        "TI12MC03": "FASERNU-03",
        "TI12Data04": "FASERNU-04",
        "TI12MC04": "FASERNU-04",
        "TI12Data05": "FASERNU-05",
        "TI12MC05": "FASERNU-05",
        "TI12DataCaloNu": "FASERNU-CALONU",
        "TI12MCCaloNu": "FASERNU-CALONU",
    }
    if runtype not in mapping:
        raise ValueError(f"Unsupported geometry runtype {runtype!r}; expected one of {sorted(mapping)}")
    return mapping[runtype]


def main() -> int:
    t_start = time.time()

    parser = argparse.ArgumentParser(
        description="Single-step FASER MC24 seed-truth extraction via RootSeedWriterTool (zero xAOD)."
    )
    parser.add_argument("file_path", help="Input MC24 RDO POOL file path")
    parser.add_argument(
        "-o",
        "--output",
        default="seed_summary_raw.root",
        help="Output raw RootSeedWriterTool ROOT file path (default: seed_summary_raw.root)",
    )
    parser.add_argument(
        "-g",
        "--geom",
        default="TI12MC04",
        help="Geometry preset (default: TI12MC04 -> FASERNU-04)",
    )
    parser.add_argument(
        "-c",
        "--cond",
        default="OFLCOND-FASER-05",
        help="Global conditions tag (default: OFLCOND-FASER-05)",
    )
    parser.add_argument(
        "--isMC",
        action="store_true",
        help="Input is MC (uses OFLP200 and enables MC truth in RootSeedWriterTool)",
    )
    parser.add_argument(
        "--materialMap",
        default="",
        help="Override ACTS rotated material map JSON/.json.gz path (default: RotatedInput)",
    )
    parser.add_argument(
        "--skip",
        type=int,
        default=0,
        help="Number of input events to skip (default: 0)",
    )
    parser.add_argument(
        "-n",
        "--nevents",
        type=int,
        default=-1,
        help="Max events to process (default: -1 for all remaining)",
    )
    parser.add_argument(
        "--seed-cov-phi",
        type=float,
        default=None,
        help="Optional override for CircleFitTrackSeedTool.covPhi [rad^2]",
    )
    parser.add_argument(
        "--seed-cov-theta",
        type=float,
        default=None,
        help="Optional override for CircleFitTrackSeedTool.covTheta [rad^2]",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable VERBOSE Athena output")
    args = parser.parse_args()

    filepath = Path(args.file_path)
    faser_version = resolve_geometry(args.geom)
    filestem = filepath.stem
    if filestem.endswith("-RDO"):
        filestem = filestem[:-4]

    is_mc = bool(args.isMC)
    print(
        f"Starting MC seed-truth extraction of {filepath.name} "
        f"(geom={args.geom} -> {faser_version}, cond={args.cond}, isMC={is_mc}, "
        f"skip={args.skip}, nevents={args.nevents}, output={args.output})"
    )

    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO, VERBOSE
    from AthenaCommon.Logging import log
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

    configFlags = initConfigFlags()
    configFlags.Input.isMC = is_mc
    configFlags.IOVDb.DatabaseInstance = "OFLP200" if is_mc else "CONDBR3"
    configFlags.Input.ProjectName = "mc24" if is_mc else "data20"
    configFlags.Exec.SkipEvents = args.skip
    configFlags.GeoModel.FaserVersion = faser_version
    configFlags.IOVDb.GlobalTag = args.cond
    configFlags.Concurrency.NumThreads = 0
    configFlags.Concurrency.NumConcurrentEvents = 1
    configFlags.Output.doWriteESD = False

    material_source = args.materialMap if args.materialMap else "RotatedInput"
    configFlags.TrackingGeometry.MaterialSource = material_source
    print(f">>> Using ACTS material source: {material_source} <<<")

    # Keep original string (pathlib collapses double slashes in XRootD URLs).
    configFlags.Input.Files = [args.file_path]
    configFlags.lock()
    if args.verbose:
        configFlags.dump()

    acc = MainServicesCfg(configFlags)
    acc.merge(PoolReadCfg(configFlags))
    acc.merge(FaserGeometryCfg(configFlags))

    acc.merge(
        FaserSCT_ClusterizationCfg(
            configFlags,
            DataObjectName="SCT_RDOs",
            checkBadChannels=True,
        )
    )
    acc.merge(TrackerSpacePointFinderCfg(configFlags))
    acc.merge(
        SegmentFitAlgCfg(
            configFlags,
            ReducedChi2Cut=25.0,
            SharedHitFraction=0.61,
            MinClustersPerFit=5,
            TanThetaXZCut=0.083,
        )
    )
    acc.merge(GhostBustersCfg(configFlags))

    seed_tool_kwargs = {}
    if args.seed_cov_phi is not None:
        seed_tool_kwargs["covPhi"] = float(args.seed_cov_phi)
    if args.seed_cov_theta is not None:
        seed_tool_kwargs["covTheta"] = float(args.seed_cov_theta)

    ckf_kwargs = dict(
        maskedLayers=[0, 1, 2, 3, 4, 5],
        name="CKF_woIFT",
        actsOutputTag=f"{filestem}_3station_forward",
        OutputCollection="CKFTrackCollectionWithoutIFT",
        BackwardPropagation=False,
        noDiagnostics=False,
        seedWriter=True,
        StatesWriter=False,
        SummaryWriter=False,
    )
    if seed_tool_kwargs:
        ckf_kwargs["seedToolKwargs"] = seed_tool_kwargs

    acc.merge(CKF2Cfg(configFlags, **ckf_kwargs))

    ckf_alg = acc.getEventAlgo("CKF_woIFT")
    # Ensure ONLY RootSeedWriterTool opens an output ROOT file.
    ckf_alg.RootSeedWriterTool.FilePath = args.output
    ckf_alg.RootSeedWriterTool.noDiagnostics = False
    ckf_alg.RootTrajectoryStatesWriterTool.noDiagnostics = True
    ckf_alg.RootTrajectorySummaryWriterTool.noDiagnostics = True
    ckf_alg.KalmanFitterTool1.noDiagnostics = True
    ckf_alg.KalmanFitterTool1.StatesWriter = False
    ckf_alg.KalmanFitterTool1.SummaryWriter = False

    print(
        f">>> CKF_woIFT TrackSeed covariance: covLoc0={ckf_alg.TrackSeed.covLoc0}, "
        f"covLoc1={ckf_alg.TrackSeed.covLoc1}, covPhi={ckf_alg.TrackSeed.covPhi}, "
        f"covTheta={ckf_alg.TrackSeed.covTheta}, covQOverP={ckf_alg.TrackSeed.covQOverP} <<<"
    )
    print(
        f">>> CKF_woIFT TrackSeed settings: SeedBFieldTesla={ckf_alg.TrackSeed.SeedBFieldTesla}, "
        f"UseLocalTangent={ckf_alg.TrackSeed.UseLocalTangent}, "
        f"std_cluster={ckf_alg.TrackSeed.std_cluster} <<<"
    )

    if args.verbose:
        acc.foreach_component("*").OutputLevel = VERBOSE
    else:
        acc.foreach_component("*").OutputLevel = INFO
        event_loop = CompFactory.AthenaEventLoopMgr()
        event_loop.EventPrintoutInterval = 1000
        acc.addService(event_loop)

    acc.foreach_component("*ClassID*").OutputLevel = INFO
    msg_svc = acc.getService("MessageSvc")
    msg_svc.Format = "% F%40W%S%7W%R%T %0W%M"
    msg_svc.defaultLimit = 20

    sc = acc.run(maxEvents=args.nevents)

    elapsed = time.time() - t_start
    log.info(f"Finish execution in {elapsed:.3f} seconds")
    if sc.isSuccess():
        log.info("Execution succeeded")
        return 0
    log.error("Execution failed, return 1")
    return 1


if __name__ == "__main__":
    sys.exit(main())
