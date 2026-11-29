#!/usr/bin/env python3
"""Real-data RAW -> scratch xAOD -> PHYS (and xAOD -> PHYS) matrix runner.

Follows Blueprint §5.1, §5.3–5.4 and repo conventions:
  - Always processes full ByteStream `.raw` segments with `--nevents -1` (never
    `--skip` on ByteStream, avoiding ByteStream seek pitfalls).
  - Supports TWO RAW->xAOD reconstruction drivers (`--reco-driver {auto,cli,athena}`):
      * `cli`: invokes official `faser_reco.py` CLI and fails fast via
        `assert_realdata_arm_supported_by_cli()` if the arm has non-default MR2
        `FaserActs.*` switches (preventing silent flag drop).
      * `athena`: builds the exact `faser_reco.py` real-data RAW->xAOD
        `ComponentAccumulator` (ByteStream/LHC/Waveforms/Calo/Pixel/Tracker/CKF2
        for 3-station & 4-station IFT + xAOD output + TriggerFilter + DBReplicaSvc)
        while applying `configFlags.FaserActs.*` AND all `CKF2`/`TrackSeed`/
        `KalmanFitterTool1`/`CreateTrkTrackTool` properties from `arm_cfg` before
        `acc.run()`, failing fast if any required MR2 property is unsupported.
      * `auto` (default): uses `athena` whenever the arm has non-default MR2
        `FaserActs.*` flags (`U1..U7`, `R1..R7`, `E1..E3`), and `cli` for
        default-flag arms (`U0_baseline`, `R0_rot_only`).
  - Writes intermediate xAOD strictly in worker scratch (`tempfile.mkdtemp`)
    and removes it unconditionally in `finally:` before exit.
  - Supports 3-station (`--noIFT --noBackward`), 4-station IFT forward, and
    4-station IFT merge (`--useIFT --CKFTrackType merge`), period-aware
    `--timingPreset`, `--geometryRotation`, and `--materialMap`.
  - Verifies 100% unique `eventID` in the output PHYS `nt` tree, attaches
    `TNamed("faser_effective_config_json", ...)`, logs `FASER_EFFECTIVE_CONFIG_JSON`,
    and writes `run_manifest.json`.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import inspect
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs.matrix_tracking_runner import (  # noqa: E402
    _set_prop_if_supported,
    apply_geometry_rotation_flag,
    attach_effective_config_to_root,
    build_effective_config_payload,
    call_ckf2_cfg_compat,
    collect_loaded_libs,
    detect_calypso_git_sha,
    emit_effective_config_log,
    resolve_geometry,
    resolve_masked_layers,
)
from configs.mr_matrix_configs import (  # noqa: E402
    DEFAULT_ROTATED_MATERIAL_MAP,
    DEFAULT_UNROTATED_MATERIAL_MAP,
    default_faser_acts_flags,
    get_arm_config,
    validate_arm_config,
)


def detect_non_default_mr2_flags(arm_cfg: Mapping[str, Any]) -> dict[str, Any]:
    """Return any FaserActs.* switches in arm_cfg that deviate from official master defaults."""
    defaults = default_faser_acts_flags()
    actual = arm_cfg.get("faser_acts", {})
    diffs: dict[str, Any] = {}
    for k, def_val in defaults.items():
        if k in actual and actual[k] != def_val:
            diffs[k] = actual[k]
    return diffs


def assert_realdata_arm_supported_by_cli(
    arm_cfg: Mapping[str, Any],
    *,
    input_type: str,
    allow_ntuple_only_arm: bool = False,
) -> None:
    """Fail fast if non-default MR2 FaserActs.* switches would be silently ignored by faser_reco.py CLI."""
    non_default = detect_non_default_mr2_flags(arm_cfg)
    if not non_default:
        return
    if input_type == "xaod" and allow_ntuple_only_arm:
        return
    raise ValueError(
        f"Arm {arm_cfg.get('arm_id')!r} specifies non-default MR2/FaserActs.* flags "
        f"{sorted(non_default.keys())} ({non_default}), which faser_reco.py CLI "
        f"cannot apply. Refusing to silently drop arm switches and mislabel output. "
        f"Use --reco-driver athena (or auto) for MR2 real-data arms, or U0_baseline/R0_rot_only for --reco-driver cli."
    )


def resolve_reco_driver(
    reco_driver: str,
    arm_cfg: Mapping[str, Any],
    *,
    input_type: str,
    allow_ntuple_only_arm: bool = False,
) -> str:
    """Resolve effective RAW->xAOD driver ('cli', 'athena', or 'none' for xaod input)."""
    if input_type == "xaod":
        assert_realdata_arm_supported_by_cli(
            arm_cfg, input_type="xaod", allow_ntuple_only_arm=allow_ntuple_only_arm
        )
        return "none"
    if reco_driver == "cli":
        assert_realdata_arm_supported_by_cli(arm_cfg, input_type="raw")
        return "cli"
    if reco_driver == "athena":
        return "athena"
    if reco_driver == "auto":
        return "athena" if detect_non_default_mr2_flags(arm_cfg) else "cli"
    raise ValueError(f"Unsupported reco_driver: {reco_driver!r}")


def apply_faser_acts_config_flags(configFlags: Any, arm_cfg: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Apply `TrackingGeometry.GeometryRotation` and `FaserActs.*` flags via `hasFlag()`.

    Returns `(applied_flags, missing_non_default_flags)`.
    """
    apply_geometry_rotation_flag(configFlags, bool(arm_cfg["geometry_rotation"]))

    has_flag_fn = getattr(configFlags, "hasFlag", None)
    applied: dict[str, Any] = {}
    missing_non_default: list[str] = []
    non_default = detect_non_default_mr2_flags(arm_cfg)

    for key, val in arm_cfg["faser_acts"].items():
        full_name = f"FaserActs.{key}"
        has_flag = bool(has_flag_fn(full_name)) if callable(has_flag_fn) else False
        if has_flag:
            setattr(configFlags.FaserActs, key, val)
            applied[key] = val
        elif key in non_default:
            missing_non_default.append(key)

    return applied, missing_non_default


def apply_arm_to_ckf_algorithm(
    ckf_alg: Any,
    arm_cfg: Mapping[str, Any],
    *,
    strict_mr2: bool = True,
) -> dict[str, Any]:
    """Apply all arm_cfg properties onto a CKF2 algorithm + TrackSeed + KalmanFitter + CreateTrkTrackTool.

    When `strict_mr2=True`, raises `RuntimeError` if any non-default MR2 switch in
    `arm_cfg` cannot be set on the corresponding Gaudi component (zero silent drop).
    """
    faser_acts = arm_cfg["faser_acts"]
    seed_cov = arm_cfg["seed_covariance"]
    non_default = detect_non_default_mr2_flags(arm_cfg)
    abs_pdg = int(faser_acts["AbsPdgHypothesis"])

    ckf_props = {
        "AbsPdgHypothesis": abs_pdg,
        "IsolateCandidateSmoothing": bool(faser_acts["IsolateCandidateSmoothing"]),
        "CkfMultipleScattering": bool(faser_acts["CkfMultipleScattering"]),
        "CkfEnergyLoss": bool(faser_acts["CkfEnergyLoss"]),
        "MaxSharedClusters": int(faser_acts["MaxSharedClusters"]),
        "MinNumberMeasurements": int(faser_acts["MinNumberMeasurements"]),
    }
    ts_props = {
        "std_cluster": float(faser_acts["std_cluster"]),
        "OriginOffsetMm": float(faser_acts["OriginOffsetMm"]),
        "BackwardOriginZMm": float(faser_acts["BackwardOriginZMm"]),
        "MinSeedClusters": int(faser_acts["MinSeedClusters"]),
        "MaxSharedSeedClusters": int(faser_acts["MaxSharedSeedClusters"]),
        "AbsPdgHypothesis": abs_pdg,
        "FixGetYNaN": bool(faser_acts["FixGetYNaN"]),
        "UseLocalTangent": bool(faser_acts["UseLocalTangent"]),
        "SeedBFieldTesla": float(faser_acts["SeedBFieldTesla"]),
        "UsePhysicalSlopeCovariance": bool(seed_cov["UsePhysicalSlopeCovariance"]),
        "SeedSlopeVarTy": float(seed_cov["SeedSlopeVarTy"]),
        "SeedSlopeVarTx": float(seed_cov["SeedSlopeVarTx"]),
        "SeedPoleFloor": float(seed_cov["SeedPoleFloor"]),
        "SeedPreFilter": bool(faser_acts["SeedPreFilter"]),
        "PreFilterMaxTx": float(faser_acts["PreFilterMaxTx"]),
        "PreFilterMaxDeltaTx": float(faser_acts["PreFilterMaxDeltaTx"]),
        "PreFilterMaxXSagittaMm": float(faser_acts["PreFilterMaxXSagittaMm"]),
        "SeedImprovedDedup": bool(faser_acts["SeedImprovedDedup"]),
        "MaxSharedS23Clusters": int(faser_acts["MaxSharedS23Clusters"]),
        "SeedMaxReducedChi2": float(faser_acts["SeedMaxReducedChi2"]),
        "SeedStripFieldFit": bool(faser_acts["SeedStripFieldFit"]),
        "FieldGridZMinMm": float(faser_acts["FieldGridZMinMm"]),
        "FieldGridZMaxMm": float(faser_acts["FieldGridZMaxMm"]),
        "FieldGridStepMm": float(faser_acts["FieldGridStepMm"]),
    }

    missing: list[str] = []
    for k, v in ckf_props.items():
        ok = _set_prop_if_supported(ckf_alg, k, v)
        if strict_mr2 and (not ok) and k in non_default:
            missing.append(f"CKF2.{k}")

    if hasattr(ckf_alg, "CreateTrkTrackTool"):
        _set_prop_if_supported(ckf_alg.CreateTrkTrackTool, "AbsPdgHypothesis", abs_pdg)
    if hasattr(ckf_alg, "KalmanFitterTool1"):
        kf = ckf_alg.KalmanFitterTool1
        _set_prop_if_supported(kf, "AbsPdgHypothesis", abs_pdg)
        _set_prop_if_supported(kf, "RefitCovarianceScale", float(faser_acts["RefitCovarianceScale"]))
        _set_prop_if_supported(kf, "OriginOffsetMm", float(faser_acts["OriginOffsetMm"]))
        if hasattr(kf, "CreateTrkTrackTool"):
            _set_prop_if_supported(kf.CreateTrkTrackTool, "AbsPdgHypothesis", abs_pdg)

    ts = ckf_alg.TrackSeed
    ts.covLoc0 = float(seed_cov["covLoc0"])
    ts.covLoc1 = float(seed_cov["covLoc1"])
    ts.covPhi = float(seed_cov["covPhi"])
    ts.covTheta = float(seed_cov["covTheta"])
    ts.covQOverP = float(seed_cov["covQOverP"])

    for k, v in ts_props.items():
        ok = _set_prop_if_supported(ts, k, v)
        if strict_mr2 and (not ok):
            if k in non_default or (k == "UsePhysicalSlopeCovariance" and bool(seed_cov["UsePhysicalSlopeCovariance"])):
                missing.append(f"TrackSeed.{k}")

    if strict_mr2 and missing:
        raise RuntimeError(
            f"Athena real-data driver cannot apply required MR2 properties for arm {arm_cfg.get('arm_id')!r}: "
            f"{missing} (active Calypso build does not expose these properties)"
        )

    return {
        "covLoc0": float(ts.covLoc0),
        "covLoc1": float(ts.covLoc1),
        "covPhi": float(ts.covPhi),
        "covTheta": float(ts.covTheta),
        "covQOverP": float(ts.covQOverP),
    }


def run_athena_raw_to_xaod(
    *,
    raw_input: str,
    xaod_output: Path,
    arm_cfg: Mapping[str, Any],
    geom: str,
    cond: str,
    tracking_mode: str,
    material_map: str,
    is_mc: bool = False,
    nevents: int = -1,
    trigger_mask: int = 127,
    check_next: bool = False,
    prescale_waveforms: int = 23,
    keep_all_waveforms: bool = False,
    keep_overflow: bool = False,
    mc_calib_tag: str = "",
    verbose: bool = False,
) -> dict[str, Any]:
    """Run real-data RAW -> scratch xAOD directly via Athena ComponentAccumulator mirroring faser_reco.py."""
    if not is_mc and nevents != -1 and raw_input.endswith(".raw"):
        raise ValueError(
            "Real-data ByteStream .raw reconstruction must use full-segment nevents=-1 (Blueprint §5.3)"
        )
    if tracking_mode not in ("3station_forward", "4station_ift_forward", "4station_ift_merge"):
        raise ValueError(f"Unsupported tracking_mode: {tracking_mode!r}")

    faser_version = resolve_geometry(geom)
    use_ift = tracking_mode in ("4station_ift_forward", "4station_ift_merge")
    use_backward = tracking_mode == "4station_ift_merge"
    use_cal = faser_version in ("FASERNU-03", "FASERNU-04", "FASERNU-05", "FASERNU-CALONU")
    use_lhc = use_cal and (not is_mc)

    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO, VERBOSE
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolWriteConfig import PoolWriteCfg
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserActsKalmanFilter.CKF2Config import CKF2Cfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from OutputStreamAthenaPool.OutputStreamConfig import OutputStreamCfg, outputStreamName
    from TrackerPrepRawDataFormation.TrackerPrepRawDataFormationConfig import (
        FaserSCT_ClusterizationCfg,
    )
    if importlib.util.find_spec("TrackerSegmentFit.GhostBustersConfig"):
        from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg
    else:
        from FaserActsKalmanFilter.GhostBustersConfig import GhostBustersCfg
    from TrackerSegmentFit.TrackerSegmentFitConfig import SegmentFitAlgCfg
    from TrackerSpacePointFormation.TrackerSpacePointFormationConfig import (
        TrackerSpacePointFinderCfg,
    )

    Configurable.configurableRun3Behavior = True

    configFlags = initConfigFlags()
    configFlags.Input.isMC = bool(is_mc)
    configFlags.IOVDb.DatabaseInstance = "OFLP200" if is_mc else "CONDBR3"
    configFlags.Input.ProjectName = "data20"
    configFlags.Exec.SkipEvents = 0
    configFlags.GeoModel.FaserVersion = faser_version
    configFlags.IOVDb.GlobalTag = cond
    configFlags.TrackingGeometry.MaterialSource = material_map
    configFlags.Input.Files = [raw_input]

    applied_flags, missing_flags = apply_faser_acts_config_flags(configFlags, arm_cfg)

    configFlags.addFlag("Output.xAODFileName", str(xaod_output))
    configFlags.Output.ESDFileName = str(xaod_output.with_name(f"{xaod_output.stem}-ESD.root"))
    configFlags.Output.doWriteESD = False
    configFlags.addFlag("Output.doWritexAOD", True)
    if not is_mc:
        configFlags.Input.TypedCollections = []
        configFlags.Input.MetadataItems = []

    configFlags.lock()
    if verbose:
        configFlags.dump()

    acc = MainServicesCfg(configFlags)
    acc.merge(PoolWriteCfg(configFlags))

    if is_mc:
        from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg

        acc.merge(PoolReadCfg(configFlags))
    else:
        from FaserByteStreamCnvSvc.FaserByteStreamCnvSvcConfig import FaserByteStreamCnvSvcCfg

        acc.merge(FaserByteStreamCnvSvcCfg(configFlags))

    acc.merge(FaserGeometryCfg(configFlags))
    if use_lhc:
        from LHCDataAlgs.LHCDataAlgConfig import LHCDataAlgCfg

        acc.merge(LHCDataAlgCfg(configFlags))

    from WaveRecAlgs.WaveRecAlgsConfig import WaveformReconstructionCfg, WaveformReconstructionOutputCfg

    acc.merge(
        WaveformReconstructionCfg(
            configFlags,
            KeepAll=keep_all_waveforms,
            Prescale=prescale_waveforms,
            KeepOverflow=keep_overflow,
        )
    )
    if use_cal:
        from CaloRecAlgs.CaloRecAlgsConfig import (
            CalorimeterReconstructionCfg,
            CalorimeterReconstructionOutputCfg,
        )

        acc.merge(CalorimeterReconstructionCfg(configFlags, MC_calibTag=mc_calib_tag))

    if configFlags.Detector.EnableFaserPixel:
        from PixelPrepRawData.PixelPrepRawDataAlgConfig import PixelPrepRawDataCfg

        acc.merge(PixelPrepRawDataCfg(configFlags))

    acc.merge(FaserSCT_ClusterizationCfg(configFlags, DataObjectName="SCT_RDOs", checkBadChannels=True))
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

    filestem = Path(raw_input).stem
    seed_cov = arm_cfg["seed_covariance"]
    abs_pdg = int(arm_cfg["faser_acts"]["AbsPdgHypothesis"])
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in inspect.signature(CKF2Cfg).parameters.values())

    def _mount_ckf(alg_name: str, extra_kw: dict[str, Any]) -> dict[str, Any]:
        kw = dict(extra_kw)
        kw["noDiagnostics"] = True
        if has_var_kw:
            kw["seedToolKwargs"] = {
                "covLoc0": float(seed_cov["covLoc0"]),
                "covLoc1": float(seed_cov["covLoc1"]),
                "covPhi": float(seed_cov["covPhi"]),
                "covTheta": float(seed_cov["covTheta"]),
                "covQOverP": float(seed_cov["covQOverP"]),
            }
            kw["absPdgHypothesis"] = abs_pdg
            kw["initialVarianceInflation"] = list(seed_cov["initialVarianceInflation"])
        ckf_acc = call_ckf2_cfg_compat(CKF2Cfg, configFlags, kw)
        ckf_alg = ckf_acc.getEventAlgo(alg_name)
        cov_applied = apply_arm_to_ckf_algorithm(ckf_alg, arm_cfg, strict_mr2=True)
        acc.merge(ckf_acc)
        return cov_applied

    mounted_ckf_cov: dict[str, dict[str, Any]] = {}
    if use_ift:
        mounted_ckf_cov["CKF2"] = _mount_ckf(
            "CKF2",
            {"actsOutputTag": f"{filestem}_4station_forward"},
        )
        if use_backward:
            mounted_ckf_cov["CKF_Back"] = _mount_ckf(
                "CKF_Back",
                {
                    "name": "CKF_Back",
                    "actsOutputTag": f"{filestem}_4station_backward",
                    "OutputCollection": "CKFTrackCollectionBackward",
                    "BackwardPropagation": True,
                },
            )

    mounted_ckf_cov["CKF_woIFT"] = _mount_ckf(
        "CKF_woIFT",
        {
            "maskedLayers": [0, 1, 2, 3, 4, 5],
            "name": "CKF_woIFT",
            "actsOutputTag": f"{filestem}_3station_forward",
            "OutputCollection": "CKFTrackCollectionWithoutIFT",
            "BackwardPropagation": False,
        },
    )
    if use_backward:
        mounted_ckf_cov["CKF_Back_woIFT"] = _mount_ckf(
            "CKF_Back_woIFT",
            {
                "maskedLayers": [0, 1, 2, 3, 4, 5],
                "name": "CKF_Back_woIFT",
                "actsOutputTag": f"{filestem}_3station_backward",
                "OutputCollection": "CKFTrackCollectionBackwardWithoutIFT",
                "BackwardPropagation": True,
            },
        )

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
    ]
    if use_lhc:
        itemList.extend(["xAOD::FaserLHCData#*", "xAOD::FaserLHCDataAux#*"])
    if is_mc:
        from Reconstruction.xAODTruthCnvAlgConfig import xAODTruthCnvAlgCfg

        acc.merge(xAODTruthCnvAlgCfg(configFlags))
        itemList.extend(
            ["McEventCollection#*", "TrackerSimDataCollection#*", "PixelTruthCollection#PixelTruth"]
        )

    acc.merge(OutputStreamCfg(configFlags, "xAOD", itemList))
    if is_mc:
        from xAODMetaDataCnv.InfileMetaDataConfig import SetupMetaDataForStreamCfg

        acc.merge(SetupMetaDataForStreamCfg(configFlags, "xAOD"))

    acc.merge(WaveformReconstructionOutputCfg(configFlags))
    if use_cal:
        acc.merge(CalorimeterReconstructionOutputCfg(configFlags))

    if not is_mc:
        replicaSvc = acc.getService("DBReplicaSvc")
        replicaSvc.COOLSQLiteVetoPattern = ""
        replicaSvc.UseCOOLSQLite = True
        replicaSvc.UseCOOLFrontier = False
        replicaSvc.UseGeomSQLite = True

    if verbose:
        acc.foreach_component("*").OutputLevel = VERBOSE
    else:
        acc.foreach_component("*").OutputLevel = INFO
        eventLoop = CompFactory.AthenaEventLoopMgr()
        eventLoop.EventPrintoutInterval = 1000
        acc.addService(eventLoop)
    acc.foreach_component("*ClassID*").OutputLevel = INFO

    if not is_mc:
        from Reconstruction.FaserTriggerFilter import FaserTriggerFilter

        filt = FaserTriggerFilter(name="TriggerFilter", TriggerMask=int(trigger_mask), CheckNext=bool(check_next))
        acc.addEventAlgo(filt, sequenceName="AthAlgSeq")
        stream_xaod = acc.getEventAlgo(outputStreamName("xAOD"))
        stream_xaod.AcceptAlgs += ["TriggerFilter"]

    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"

    sc = acc.run(maxEvents=int(nevents))
    if not sc.isSuccess():
        raise RuntimeError(f"Athena real-data RAW->xAOD execution failed for arm {arm_cfg['arm_id']}")
    return {
        "applied_config_flags": applied_flags,
        "missing_config_flags": missing_flags,
        "mounted_ckf_algorithms": sorted(mounted_ckf_cov.keys()),
        "mounted_ckf_covariance": mounted_ckf_cov,
        "loaded_libs": collect_loaded_libs(),
    }


def build_faser_reco_cmd(
    *,
    reco_script: str | Path,
    raw_input: str,
    geom: str,
    cond: str,
    tracking_mode: str,
    geometry_rotation: bool,
    material_map: str,
    is_mc: bool = False,
    nevents: int = -1,
    pass_geometry_rotation_cli: bool = True,
) -> list[str]:
    """Build deterministic `faser_reco.py` CLI command for full-segment RAW reconstruction."""
    if not is_mc and nevents != -1 and raw_input.endswith(".raw"):
        raise ValueError(
            "Real-data ByteStream .raw reconstruction must use full-segment nevents=-1 (Blueprint §5.3)"
        )
    cmd = [
        sys.executable,
        str(reco_script),
        raw_input,
        "--nevents",
        str(int(nevents)),
        "--geom",
        geom,
        "--cond",
        cond,
    ]
    if is_mc:
        cmd.append("--isMC")
    if tracking_mode == "3station_forward":
        cmd.extend(["--noIFT", "--noBackward"])
    elif tracking_mode == "4station_ift_forward":
        cmd.append("--noBackward")
    elif tracking_mode == "4station_ift_merge":
        pass  # forward + backward + IFT enabled
    else:
        raise ValueError(f"Unsupported tracking_mode: {tracking_mode!r}")

    if pass_geometry_rotation_cli and geometry_rotation:
        cmd.append("--geometryRotation")
    if material_map:
        cmd.extend(["--materialMap", material_map])
    return cmd


def build_ntuple_maker_cmd(
    *,
    ntuple_script: str | Path,
    xaod_input: str | Path,
    output_phys: str | Path,
    geom: str,
    cond: str,
    tracking_mode: str,
    timing_preset: str,
    geometry_rotation: bool,
    material_map: str,
    is_mc: bool = False,
    unblind: bool = False,
    no_stable: bool = True,
    nevents: int = -1,
    pass_geometry_rotation_cli: bool = True,
    pass_timing_preset_cli: bool = True,
) -> list[str]:
    """Build deterministic `faser_ntuple_maker.py` CLI command."""
    cmd = [
        sys.executable,
        str(ntuple_script),
        str(xaod_input),
        "--outfile",
        str(output_phys),
        "--geom",
        geom,
        "--cond",
        cond,
    ]
    if nevents > 0:
        cmd.extend(["--nevents", str(int(nevents))])
    if is_mc:
        cmd.append("--isMC")
    if no_stable and not is_mc:
        cmd.append("--no_stable")
    if unblind and not is_mc:
        cmd.append("--unblind")
    if tracking_mode == "4station_ift_merge":
        cmd.extend(["--useIFT", "--CKFTrackType", "merge"])
    elif tracking_mode == "4station_ift_forward":
        cmd.append("--useIFT")
    if pass_timing_preset_cli and timing_preset:
        cmd.extend(["--timingPreset", timing_preset])
    if pass_geometry_rotation_cli and geometry_rotation:
        cmd.append("--geometryRotation")
    if material_map:
        cmd.extend(["--materialMap", material_map])
    return cmd


def verify_phys_event_uniqueness(phys_root: str | Path, *, require_unique_event_id: bool = True) -> dict[str, Any]:
    """Verify PHYS `nt` tree exists and assert 100% unique `eventID` for real data segments."""
    import ROOT

    f = ROOT.TFile.Open(str(phys_root), "READ")
    if not f or f.IsZombie():
        raise RuntimeError(f"Failed to open PHYS ROOT: {phys_root}")
    try:
        t = f.Get("nt")
        if not t:
            raise RuntimeError(f"Missing TTree 'nt' in {phys_root}")
        n = int(t.GetEntries())
        seen: set[int] = set()
        duplicates = 0
        eid_min: int | None = None
        eid_max: int | None = None
        if n > 0 and t.GetBranch("eventID"):
            t.SetBranchStatus("*", 0)
            t.SetBranchStatus("eventID", 1)
            for i in range(n):
                t.GetEntry(i)
                eid = int(t.eventID)
                if eid in seen:
                    duplicates += 1
                else:
                    seen.add(eid)
                if eid_min is None or eid < eid_min:
                    eid_min = eid
                if eid_max is None or eid > eid_max:
                    eid_max = eid
        if require_unique_event_id and duplicates > 0:
            raise RuntimeError(f"Non-unique eventID in real-data PHYS {phys_root}: {duplicates} duplicates")
        return {
            "entries": n,
            "unique_event_ids": len(seen),
            "duplicate_event_ids": duplicates,
            "eventID_min": eid_min,
            "eventID_max": eid_max,
        }
    finally:
        f.Close()


def main(argv: Sequence[str] | None = None) -> int:
    t_start = time.monotonic()

    parser = argparse.ArgumentParser(
        description="Stage 10 MR matrix real-data RAW->scratch xAOD->PHYS (and xAOD->PHYS) runner."
    )
    parser.add_argument("input_path", help="Input .raw ByteStream or -xAOD.root path")
    parser.add_argument("--input-type", choices=["raw", "xaod"], default="raw")
    parser.add_argument(
        "--reco-driver",
        choices=["auto", "cli", "athena"],
        default="auto",
        help="RAW->xAOD driver: 'cli' (faser_reco.py, fails fast on MR2 flags), 'athena' (direct ComponentAccumulator applying FaserActs.* + CKF2/Seed props), or 'auto' (default)",
    )
    parser.add_argument("--arm", default="U0_baseline", help="Matrix arm ID (default: U0_baseline)")
    parser.add_argument("--output-phys", type=Path, required=True, help="Final PHYS ntuple ROOT path")
    parser.add_argument("--manifest", type=Path, default=None, help="Output run_manifest.json path")
    parser.add_argument("--reco-script", type=Path, default=None, help="Path to faser_reco.py (required for --reco-driver cli)")
    parser.add_argument("--ntuple-script", type=Path, required=True, help="Path to faser_ntuple_maker.py")
    parser.add_argument("--geom", default="TI12Data04")
    parser.add_argument("--cond", default="OFLCOND-FASER-05")
    parser.add_argument("--ntp-geom", default="", help="Optional geometry preset override for faser_ntuple_maker.py (e.g. TI12MC05)")
    parser.add_argument("--ntp-cond", default="", help="Optional conditions tag override for faser_ntuple_maker.py (e.g. OFLCOND-FASER-06)")
    parser.add_argument("--timing-preset", default="data_default")
    parser.add_argument(
        "--tracking-mode",
        default="3station_forward",
        choices=["3station_forward", "4station_ift_forward", "4station_ift_merge"],
    )
    parser.add_argument("--isMC", action="store_true")
    parser.add_argument("--unblind", action="store_true")
    parser.add_argument("--nevents", type=int, default=-1, help="Must be -1 for real-data .raw full-segment rule")
    parser.add_argument("--trigger-mask", type=int, default=127)
    parser.add_argument("--material-map", default="")
    parser.add_argument("--unrotated-material-map", default=DEFAULT_UNROTATED_MATERIAL_MAP)
    parser.add_argument("--rotated-material-map", default=DEFAULT_ROTATED_MATERIAL_MAP)
    parser.add_argument("--calypso-source", default="")
    parser.add_argument("--calypso-git-sha", default="")
    parser.add_argument("--no-geometry-rotation-cli", action="store_true", help="Omit --geometryRotation on legacy master")
    parser.add_argument("--no-timing-preset-cli", action="store_true", help="Omit --timingPreset on legacy master")
    parser.add_argument(
        "--allow-ntuple-only-arm",
        action="store_true",
        help="For --input-type xaod only, permit an MR2 arm label when only NtupleDumper runs on pre-reconstructed xAOD",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    faser_version = resolve_geometry(args.geom)
    masked_layers = resolve_masked_layers(args.tracking_mode) if args.tracking_mode != "4station_ift_merge" else []
    arm_cfg = get_arm_config(
        args.arm,
        unrotated_material_map=args.material_map or args.unrotated_material_map,
        rotated_material_map=args.material_map or args.rotated_material_map,
        geometry=faser_version,
        conditions=args.cond,
        tracking_mode=args.tracking_mode,
    )
    validate_arm_config(arm_cfg, require_material_exists=False)
    effective_driver = resolve_reco_driver(
        args.reco_driver,
        arm_cfg,
        input_type=args.input_type,
        allow_ntuple_only_arm=bool(args.allow_ntuple_only_arm),
    )

    geometry_rotation = bool(arm_cfg["geometry_rotation"])
    material_path = args.material_map or arm_cfg["material_map"]["path"]

    args.output_phys.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = args.manifest or (args.output_phys.parent / f"{args.arm}_realdata_manifest.json")

    scratch_base = os.environ.get("_CONDOR_SCRATCH_DIR") or None
    reco_wall = 0.0
    ntp_wall = 0.0
    xaod_bytes = 0
    athena_reco_meta: dict[str, Any] | None = None
    loaded_libs: list[str] = []

    tmp_dir = Path(tempfile.mkdtemp(prefix=f"realdata_{args.arm}_", dir=scratch_base))
    try:
        reco_dir = tmp_dir / "reco"
        ntp_dir = tmp_dir / "ntp"
        reco_dir.mkdir(parents=True, exist_ok=True)
        ntp_dir.mkdir(parents=True, exist_ok=True)

        if args.input_type == "raw":
            raw_stem = Path(args.input_path).stem
            expected_xaod = reco_dir / f"{raw_stem}-xAOD.root"
            t0 = time.monotonic()
            if effective_driver == "cli":
                if not args.reco_script:
                    raise ValueError("--reco-script is required when --reco-driver=cli")
                reco_cmd = build_faser_reco_cmd(
                    reco_script=args.reco_script,
                    raw_input=args.input_path,
                    geom=args.geom,
                    cond=args.cond,
                    tracking_mode=args.tracking_mode,
                    geometry_rotation=geometry_rotation,
                    material_map=material_path,
                    is_mc=bool(args.isMC),
                    nevents=int(args.nevents),
                    pass_geometry_rotation_cli=not args.no_geometry_rotation_cli,
                )
                subprocess.run(reco_cmd, cwd=str(reco_dir), check=True)
            else:
                athena_reco_meta = run_athena_raw_to_xaod(
                    raw_input=args.input_path,
                    xaod_output=expected_xaod,
                    arm_cfg=arm_cfg,
                    geom=args.geom,
                    cond=args.cond,
                    tracking_mode=args.tracking_mode,
                    material_map=material_path,
                    is_mc=bool(args.isMC),
                    nevents=int(args.nevents),
                    trigger_mask=int(args.trigger_mask),
                    verbose=bool(args.verbose),
                )
                loaded_libs = list(athena_reco_meta.get("loaded_libs", []))
            reco_wall = time.monotonic() - t0

            if not expected_xaod.is_file():
                candidates = sorted(reco_dir.glob("*-xAOD.root"))
                if not candidates:
                    raise FileNotFoundError(f"No scratch xAOD produced in {reco_dir}")
                expected_xaod = candidates[0]
            xaod_bytes = expected_xaod.stat().st_size
            xaod_for_ntp: Path = expected_xaod
        else:
            xaod_for_ntp = Path(args.input_path)

        phys_local = ntp_dir / args.output_phys.name
        ntp_geom = args.ntp_geom or args.geom
        ntp_cond = args.ntp_cond or args.cond
        ntp_cmd = build_ntuple_maker_cmd(
            ntuple_script=args.ntuple_script,
            xaod_input=xaod_for_ntp,
            output_phys=phys_local,
            geom=ntp_geom,
            cond=ntp_cond,
            tracking_mode=args.tracking_mode,
            timing_preset=args.timing_preset,
            geometry_rotation=geometry_rotation,
            material_map=material_path,
            is_mc=bool(args.isMC),
            unblind=bool(args.unblind),
            nevents=int(args.nevents),
            pass_geometry_rotation_cli=not args.no_geometry_rotation_cli,
            pass_timing_preset_cli=not args.no_timing_preset_cli,
        )
        t1 = time.monotonic()
        subprocess.run(ntp_cmd, cwd=str(ntp_dir), check=True)
        ntp_wall = time.monotonic() - t1

        phys_stats = verify_phys_event_uniqueness(
            phys_local,
            require_unique_event_id=not bool(args.isMC),
        )
        git_sha = args.calypso_git_sha or detect_calypso_git_sha(args.calypso_source)
        payload = build_effective_config_payload(
            arm_config=arm_cfg,
            geom=faser_version,
            cond=args.cond,
            tracking_mode=args.tracking_mode,
            masked_layers=masked_layers,
            calypso_git_sha=git_sha,
            loaded_libs=loaded_libs,
            reduced_charge={"timing_preset": args.timing_preset, "unblind": bool(args.unblind)},
            extra={
                "runner": "matrix_realdata_runner.py",
                "reco_driver": effective_driver,
                "input_type": args.input_type,
                "input_path": args.input_path,
                "is_mc": bool(args.isMC),
            },
        )
        emit_effective_config_log(payload)
        attach_effective_config_to_root(phys_local, payload)

        tmp_final = args.output_phys.with_suffix(".root.tmp")
        shutil.copy2(phys_local, tmp_final)
        tmp_final.replace(args.output_phys)

        manifest = {
            "schema_version": 1,
            "runner": "matrix_realdata_runner.py",
            "reco_driver": effective_driver,
            "status": "ok",
            "arm_id": args.arm,
            "input_type": args.input_type,
            "input_path": args.input_path,
            "output_phys": str(args.output_phys),
            "phys_stats": phys_stats,
            "athena_reco_meta": athena_reco_meta,
            "reco_wall_s": round(reco_wall, 3),
            "ntp_wall_s": round(ntp_wall, 3),
            "scratch_xaod_bytes_cleaned": int(xaod_bytes),
            "phys_bytes": args.output_phys.stat().st_size,
            "effective_config": payload,
            "hostname": socket.getfqdn(),
            "wall_s": round(time.monotonic() - t_start, 3),
            "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        return 0
    finally:
        # Unconditionally delete scratch directory & intermediate xAOD
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
