#!/usr/bin/env python3
"""Isolated diagnostic Athena tracking runner for Stage 11 Task 8C Oracle Hit Association.

Runs one or more same-frame arms across `DiagnosticOracleHitMode` values `{0, 1, 2, 3}`
in a single Athena pass (sharing Clusterization -> SpacePoints -> SegmentFit -> GhostBusters
ONCE per event), with strictly isolated per-(arm, mode) `CKF2` instances and private tools.

Also supports `--single-arm <arm_id> --oracle-modes 0` for Gate D0 0-ULP bitwise parity
verification against unmodified `mr_integration/run`.

Every Mode > 0 configuration and output is explicitly tagged `[DIAGNOSTIC-ONLY]` in
`FASER_EFFECTIVE_CONFIG_JSON`, `run_manifest.json`, and ROOT `TNamed` metadata.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import inspect
import json
import os
from pathlib import Path
import socket
import sys
import time
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs.matrix_tracking_runner import (  # noqa: E402
    apply_geometry_rotation_flag,
    attach_effective_config_to_root,
    build_effective_config_payload,
    call_ckf2_cfg_compat,
    collect_loaded_libs,
    detect_calypso_git_sha,
    emit_effective_config_log,
    resolve_geometry,
    resolve_masked_layers,
    validate_frame_homogeneity,
)
from configs.mr_matrix_configs import (  # noqa: E402
    DEFAULT_ROTATED_MATERIAL_MAP,
    DEFAULT_UNROTATED_MATERIAL_MAP,
    get_arm_config,
    validate_arm_config,
)

DIAGNOSTIC_ONLY_TAG = "[DIAGNOSTIC-ONLY]"

ORACLE_MODE_LABELS: dict[int, str] = {
    0: "nominal_off",
    1: "all_station_per_seed_oracle",
    2: "station2_only_per_seed_oracle",
    3: "pure_seed_all_station_oracle",
}


def parse_oracle_modes(spec: str) -> list[int]:
    modes: list[int] = []
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        m = int(tok)
        if m not in ORACLE_MODE_LABELS:
            raise ValueError(f"Unsupported oracle mode {m}; expected subset of {sorted(ORACLE_MODE_LABELS)}")
        if m not in modes:
            modes.append(m)
    if not modes:
        raise ValueError("At least one oracle mode must be specified")
    return modes


def make_variant_id(arm_id: str, oracle_mode: int, *, single_mode_legacy_name: bool = False) -> str:
    if single_mode_legacy_name and oracle_mode == 0:
        return arm_id
    return f"{arm_id}_m{oracle_mode}"


def build_variant_output_paths(
    output_dir: Path,
    variant_id: str,
    *,
    write_summary: bool = True,
    write_states: bool = True,
    write_seeds: bool = True,
) -> dict[str, str | None]:
    return {
        "summary_root": str(output_dir / f"{variant_id}_summary.root") if write_summary else None,
        "states_root": str(output_dir / f"{variant_id}_states.root") if write_states else None,
        "seeds_root": str(output_dir / f"{variant_id}_seeds.root") if write_seeds else None,
    }


def _set_prop(comp: Any, name: str, value: Any, *, strict: bool = False) -> bool:
    if hasattr(comp, name):
        setattr(comp, name, value)
        return True
    if strict:
        raise AttributeError(
            f"Component {getattr(comp, 'name', comp)!r} lacks required property {name!r}; "
            "verify diag_task8_oracle/run/setup.sh is sourced atop mr_integration/run!"
        )
    return False


def _configure_oracle_ckf_variant(
    acc: Any,
    configFlags: Any,
    *,
    arm_cfg: Mapping[str, Any],
    oracle_mode: int,
    pure_seed_min_purity: float,
    variant_id: str,
    variant_paths: Mapping[str, str | None],
    masked_layers: Sequence[int],
    backward: bool,
    write_measurements: bool,
    single_arm_mode: bool,
    filestem: str,
) -> tuple[Any, dict[str, Any]]:
    from FaserActsKalmanFilter.CKF2Config import CKF2Cfg

    faser_acts = arm_cfg["faser_acts"]
    seed_cov = arm_cfg["seed_covariance"]
    abs_pdg = int(faser_acts["AbsPdgHypothesis"])

    write_summary = variant_paths["summary_root"] is not None
    write_states = variant_paths["states_root"] is not None
    write_seeds = variant_paths["seeds_root"] is not None
    any_diag = write_summary or write_states or write_seeds

    if single_arm_mode:
        alg_name = "CKF_woIFT" if masked_layers else "CKF_wIFT"
        out_coll = "CKFTrackCollectionWithoutIFT" if masked_layers else "CKFTrackCollection"
    else:
        alg_name = f"CKF2_{variant_id}"
        out_coll = f"CKFTrackCollection_{variant_id}"

    seed_tool_kwargs: dict[str, Any] = {
        "covLoc0": float(seed_cov["covLoc0"]),
        "covLoc1": float(seed_cov["covLoc1"]),
        "covPhi": float(seed_cov["covPhi"]),
        "covTheta": float(seed_cov["covTheta"]),
        "covQOverP": float(seed_cov["covQOverP"]),
    }

    ckf_kwargs: dict[str, Any] = dict(
        maskedLayers=list(masked_layers),
        name=alg_name,
        actsOutputTag=f"{filestem}_{variant_id}",
        OutputCollection=out_coll,
        BackwardPropagation=bool(backward),
        noDiagnostics=not any_diag,
        seedWriter=write_seeds,
        StatesWriter=write_states,
        SummaryWriter=write_summary,
    )

    sig = inspect.signature(CKF2Cfg)
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
        ckf_kwargs["seedToolKwargs"] = seed_tool_kwargs
        ckf_kwargs["absPdgHypothesis"] = abs_pdg
        ckf_kwargs["initialVarianceInflation"] = list(seed_cov["initialVarianceInflation"])

    ckf_acc = call_ckf2_cfg_compat(CKF2Cfg, configFlags, ckf_kwargs)
    ckf_alg = ckf_acc.getEventAlgo(alg_name)

    if not single_arm_mode:
        ckf_alg.TrackSeed = ckf_alg.TrackSeed.clone(f"TrackSeed_{variant_id}")
        ckf_alg.CreateTrkTrackTool = ckf_alg.CreateTrkTrackTool.clone(f"ckfCreateTrkTool_{variant_id}")
        fitter = ckf_alg.KalmanFitterTool1.clone(f"fitterTool1_{variant_id}")
        if hasattr(fitter, "CreateTrkTrackTool"):
            fitter.CreateTrkTrackTool = fitter.CreateTrkTrackTool.clone(f"refitCreateTrkTool_{variant_id}")
        ckf_alg.KalmanFitterTool1 = fitter
        ckf_alg.RootSeedWriterTool = ckf_alg.RootSeedWriterTool.clone(f"SeedWriter_{variant_id}")
        ckf_alg.RootTrajectoryStatesWriterTool = ckf_alg.RootTrajectoryStatesWriterTool.clone(
            f"StatesWriter_{variant_id}"
        )
        ckf_alg.RootTrajectorySummaryWriterTool = ckf_alg.RootTrajectorySummaryWriterTool.clone(
            f"SummaryWriter_{variant_id}"
        )
        if hasattr(ckf_alg, "RootAlignmentDerivativesWriterTool"):
            ckf_alg.RootAlignmentDerivativesWriterTool = ckf_alg.RootAlignmentDerivativesWriterTool.clone(
                f"AlignWriter_{variant_id}"
            )

    _set_prop(ckf_alg, "AbsPdgHypothesis", abs_pdg)
    _set_prop(ckf_alg.CreateTrkTrackTool, "AbsPdgHypothesis", abs_pdg)
    if hasattr(ckf_alg.KalmanFitterTool1, "CreateTrkTrackTool"):
        _set_prop(ckf_alg.KalmanFitterTool1.CreateTrkTrackTool, "AbsPdgHypothesis", abs_pdg)
    _set_prop(ckf_alg, "IsolateCandidateSmoothing", bool(faser_acts["IsolateCandidateSmoothing"]))
    _set_prop(ckf_alg, "CkfMultipleScattering", bool(faser_acts["CkfMultipleScattering"]))
    _set_prop(ckf_alg, "CkfEnergyLoss", bool(faser_acts["CkfEnergyLoss"]))
    _set_prop(ckf_alg, "MaxSharedClusters", int(faser_acts["MaxSharedClusters"]))
    _set_prop(ckf_alg, "MinNumberMeasurements", int(faser_acts["MinNumberMeasurements"]))

    # Diagnostic per-seed Oracle Hit Association controls (strict when mode > 0)
    _set_prop(ckf_alg, "DiagnosticOracleHitMode", int(oracle_mode), strict=(oracle_mode > 0))
    if oracle_mode > 0:
        _set_prop(
            ckf_alg,
            "DiagnosticOraclePureSeedMinPurity",
            float(pure_seed_min_purity),
            strict=True,
        )

    ts = ckf_alg.TrackSeed
    ts.covLoc0 = float(seed_cov["covLoc0"])
    ts.covLoc1 = float(seed_cov["covLoc1"])
    ts.covPhi = float(seed_cov["covPhi"])
    ts.covTheta = float(seed_cov["covTheta"])
    ts.covQOverP = float(seed_cov["covQOverP"])
    _set_prop(ts, "std_cluster", float(faser_acts["std_cluster"]))
    _set_prop(ts, "OriginOffsetMm", float(faser_acts["OriginOffsetMm"]))
    _set_prop(ts, "BackwardOriginZMm", float(faser_acts["BackwardOriginZMm"]))
    _set_prop(ts, "MinSeedClusters", int(faser_acts["MinSeedClusters"]))
    _set_prop(ts, "MaxSharedSeedClusters", int(faser_acts["MaxSharedSeedClusters"]))
    _set_prop(ts, "AbsPdgHypothesis", abs_pdg)
    _set_prop(ts, "FixGetYNaN", bool(faser_acts["FixGetYNaN"]))
    _set_prop(ts, "UseLocalTangent", bool(faser_acts["UseLocalTangent"]))
    _set_prop(ts, "SeedBFieldTesla", float(faser_acts["SeedBFieldTesla"]))
    _set_prop(ts, "UsePhysicalSlopeCovariance", bool(seed_cov["UsePhysicalSlopeCovariance"]))
    _set_prop(ts, "SeedSlopeVarTy", float(seed_cov["SeedSlopeVarTy"]))
    _set_prop(ts, "SeedSlopeVarTx", float(seed_cov["SeedSlopeVarTx"]))
    _set_prop(ts, "SeedPoleFloor", float(seed_cov["SeedPoleFloor"]))
    _set_prop(ts, "SeedPreFilter", bool(faser_acts["SeedPreFilter"]))
    _set_prop(ts, "PreFilterMaxTx", float(faser_acts["PreFilterMaxTx"]))
    _set_prop(ts, "PreFilterMaxDeltaTx", float(faser_acts["PreFilterMaxDeltaTx"]))
    _set_prop(ts, "PreFilterMaxXSagittaMm", float(faser_acts["PreFilterMaxXSagittaMm"]))
    _set_prop(ts, "SeedImprovedDedup", bool(faser_acts["SeedImprovedDedup"]))
    _set_prop(ts, "MaxSharedS23Clusters", int(faser_acts["MaxSharedS23Clusters"]))
    _set_prop(ts, "SeedMaxReducedChi2", float(faser_acts["SeedMaxReducedChi2"]))
    _set_prop(ts, "SeedStripFieldFit", bool(faser_acts["SeedStripFieldFit"]))
    _set_prop(ts, "FieldGridZMinMm", float(faser_acts["FieldGridZMinMm"]))
    _set_prop(ts, "FieldGridZMaxMm", float(faser_acts["FieldGridZMaxMm"]))
    _set_prop(ts, "FieldGridStepMm", float(faser_acts["FieldGridStepMm"]))

    ckf_alg.RootTrajectorySummaryWriterTool.noDiagnostics = not write_summary
    if write_summary:
        ckf_alg.RootTrajectorySummaryWriterTool.FilePath = str(variant_paths["summary_root"])
        _set_prop(ckf_alg.RootTrajectorySummaryWriterTool, "writeMeasurements", bool(write_measurements))

    ckf_alg.RootTrajectoryStatesWriterTool.noDiagnostics = not write_states
    if write_states:
        ckf_alg.RootTrajectoryStatesWriterTool.FilePath = str(variant_paths["states_root"])

    ckf_alg.RootSeedWriterTool.noDiagnostics = not write_seeds
    if write_seeds:
        ckf_alg.RootSeedWriterTool.FilePath = str(variant_paths["seeds_root"])

    ckf_alg.KalmanFitterTool1.noDiagnostics = True
    ckf_alg.KalmanFitterTool1.StatesWriter = False
    ckf_alg.KalmanFitterTool1.SummaryWriter = False
    _set_prop(ckf_alg.KalmanFitterTool1, "AbsPdgHypothesis", abs_pdg)
    _set_prop(ckf_alg.KalmanFitterTool1, "RefitCovarianceScale", float(faser_acts["RefitCovarianceScale"]))
    _set_prop(ckf_alg.KalmanFitterTool1, "OriginOffsetMm", float(faser_acts["OriginOffsetMm"]))

    acc.merge(ckf_acc)
    applied_cov = {
        "covLoc0": float(ts.covLoc0),
        "covLoc1": float(ts.covLoc1),
        "covPhi": float(ts.covPhi),
        "covTheta": float(ts.covTheta),
        "covQOverP": float(ts.covQOverP),
    }
    return ckf_alg, applied_cov


def main(argv: Sequence[str] | None = None) -> int:
    t_start = time.monotonic()

    parser = argparse.ArgumentParser(
        description="Stage 11 Task 8C Per-Seed Oracle Hit Association Athena runner ([DIAGNOSTIC-ONLY])."
    )
    parser.add_argument("input_file", help="Input MC RDO POOL file path")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for ROOTs & manifest")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--arms", help="Comma-separated same-frame arm IDs (e.g. R0_rot_only)")
    group.add_argument("--single-arm", help="Single arm in exact single-arm Gate D0 parity mode")
    parser.add_argument(
        "--oracle-modes",
        default="0,1,2,3",
        help="Comma-separated DiagnosticOracleHitMode values from {0,1,2,3} (default: 0,1,2,3)",
    )
    parser.add_argument("--pure-seed-min-purity", type=float, default=0.85)
    parser.add_argument("--geom", default="TI12MC04")
    parser.add_argument("--cond", default="OFLCOND-FASER-05")
    parser.add_argument(
        "--tracking-mode",
        default="3station_forward",
        choices=["3station_forward", "4station_ift_forward"],
    )
    parser.add_argument("--masked-layers", default="")
    parser.add_argument("--backward", action="store_true")
    parser.add_argument("--abs-pdg", type=int, default=13)
    parser.add_argument("--unrotated-material-map", default=DEFAULT_UNROTATED_MATERIAL_MAP)
    parser.add_argument("--rotated-material-map", default=DEFAULT_ROTATED_MATERIAL_MAP)
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("-n", "--nevents", type=int, default=-1)
    parser.add_argument("--write-summary", type=int, choices=[0, 1], default=1)
    parser.add_argument("--write-states", type=int, choices=[0, 1], default=1)
    parser.add_argument("--write-seeds", type=int, choices=[0, 1], default=1)
    parser.add_argument("--write-measurements", type=int, choices=[0, 1], default=1)
    parser.add_argument("--calypso-source", default="")
    parser.add_argument("--calypso-git-sha", default="")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    faser_version = resolve_geometry(args.geom)
    masked_layers = resolve_masked_layers(args.tracking_mode, args.masked_layers)
    oracle_modes = parse_oracle_modes(args.oracle_modes)
    single_arm_mode = (args.single_arm is not None) and (len(oracle_modes) == 1)
    arm_ids = [args.single_arm] if args.single_arm else [x.strip() for x in args.arms.split(",") if x.strip()]

    arm_configs: list[dict[str, Any]] = []
    for aid in arm_ids:
        cfg = get_arm_config(
            aid,
            unrotated_material_map=args.unrotated_material_map,
            rotated_material_map=args.rotated_material_map,
            abs_pdg_hypothesis=args.abs_pdg,
            geometry=faser_version,
            conditions=args.cond,
            tracking_mode=args.tracking_mode,
        )
        validate_arm_config(cfg, require_material_exists=False)
        arm_configs.append(cfg)

    geometry_rotation = validate_frame_homogeneity(arm_configs)
    material_path = arm_configs[0]["material_map"]["path"]

    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO, VERBOSE
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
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
    configFlags.Input.isMC = True
    configFlags.IOVDb.DatabaseInstance = "OFLP200"
    configFlags.Input.ProjectName = "mc24"
    configFlags.Exec.SkipEvents = int(args.skip)
    configFlags.GeoModel.FaserVersion = faser_version
    configFlags.IOVDb.GlobalTag = args.cond
    configFlags.Concurrency.NumThreads = 0
    configFlags.Concurrency.NumConcurrentEvents = 1
    configFlags.Output.doWriteESD = False

    apply_geometry_rotation_flag(configFlags, geometry_rotation)
    configFlags.TrackingGeometry.MaterialSource = material_path
    configFlags.Input.Files = [args.input_file]
    configFlags.lock()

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

    filestem = Path(args.input_file).stem
    if filestem.endswith("-RDO"):
        filestem = filestem[:-4]

    variant_records: list[dict[str, Any]] = []
    variant_outputs: dict[str, dict[str, str | None]] = {}
    variant_applied_cov: dict[str, dict[str, Any]] = {}

    for arm_cfg in arm_configs:
        aid = arm_cfg["arm_id"]
        for mode in oracle_modes:
            vid = make_variant_id(aid, mode, single_mode_legacy_name=single_arm_mode)
            paths = build_variant_output_paths(
                args.output_dir,
                vid,
                write_summary=bool(args.write_summary),
                write_states=bool(args.write_states),
                write_seeds=bool(args.write_seeds),
            )
            variant_outputs[vid] = paths
            _, applied_cov = _configure_oracle_ckf_variant(
                acc,
                configFlags,
                arm_cfg=arm_cfg,
                oracle_mode=mode,
                pure_seed_min_purity=float(args.pure_seed_min_purity),
                variant_id=vid,
                variant_paths=paths,
                masked_layers=masked_layers,
                backward=bool(args.backward),
                write_measurements=bool(args.write_measurements),
                single_arm_mode=single_arm_mode,
                filestem=filestem,
            )
            variant_applied_cov[vid] = applied_cov
            variant_records.append(
                {
                    "variant_id": vid,
                    "arm_id": aid,
                    "arm_cfg": arm_cfg,
                    "oracle_mode": mode,
                    "oracle_mode_label": ORACLE_MODE_LABELS[mode],
                    "is_diagnostic_only": bool(mode > 0),
                    "diagnostic_tag": DIAGNOSTIC_ONLY_TAG if mode > 0 else None,
                }
            )

    if args.verbose:
        acc.foreach_component("*").OutputLevel = VERBOSE
    else:
        acc.foreach_component("*").OutputLevel = INFO
        event_loop = CompFactory.AthenaEventLoopMgr()
        event_loop.EventPrintoutInterval = 500
        acc.addService(event_loop)

    acc.foreach_component("*ClassID*").OutputLevel = INFO
    msg_svc = acc.getService("MessageSvc")
    msg_svc.Format = "% F%40W%S%7W%R%T %0W%M"
    msg_svc.defaultLimit = 20

    git_sha = args.calypso_git_sha or detect_calypso_git_sha(args.calypso_source)
    sc = acc.run(maxEvents=int(args.nevents))
    wall_s = time.monotonic() - t_start
    loaded_libs = collect_loaded_libs()

    effective_configs: dict[str, dict[str, Any]] = {}
    for rec in variant_records:
        vid = rec["variant_id"]
        mode = rec["oracle_mode"]
        payload = build_effective_config_payload(
            arm_config=rec["arm_cfg"],
            geom=faser_version,
            cond=args.cond,
            tracking_mode=args.tracking_mode,
            masked_layers=masked_layers,
            calypso_git_sha=git_sha,
            loaded_libs=loaded_libs,
            extra={
                "runner": "stage11_oracle_runner.py",
                "variant_id": vid,
                "single_arm_mode": single_arm_mode,
                "DiagnosticOracleHitMode": mode,
                "DiagnosticOracleHitModeLabel": ORACLE_MODE_LABELS[mode],
                "DiagnosticOraclePureSeedMinPurity": float(args.pure_seed_min_purity),
                "is_diagnostic_only": bool(mode > 0),
                "diagnostic_tag": DIAGNOSTIC_ONLY_TAG if mode > 0 else None,
                "input_file": args.input_file,
                "skip_events": int(args.skip),
                "nevents_requested": int(args.nevents),
                "applied_seed_covariance": variant_applied_cov[vid],
            },
        )
        effective_configs[vid] = payload
        emit_effective_config_log(payload)
        if mode > 0:
            print(
                f"WARNING {DIAGNOSTIC_ONLY_TAG} ORACLE HIT ASSOCIATION variant={vid} "
                f"mode={mode} ({ORACLE_MODE_LABELS[mode]}) — NOT PRODUCTION RECO",
                flush=True,
            )
        if sc.isSuccess():
            for out_path in variant_outputs[vid].values():
                if out_path and Path(out_path).is_file():
                    attach_effective_config_to_root(out_path, payload)

    manifest = {
        "schema_version": 1,
        "runner": "stage11_oracle_runner.py",
        "status": "ok" if sc.isSuccess() else "failed",
        "diagnostic_scope": DIAGNOSTIC_ONLY_TAG if any(m > 0 for m in oracle_modes) else "nominal_parity",
        "single_arm_mode": single_arm_mode,
        "geometry_rotation": geometry_rotation,
        "geometry": faser_version,
        "conditions": args.cond,
        "tracking_mode": args.tracking_mode,
        "masked_layers": masked_layers,
        "input_file": args.input_file,
        "skip_events": int(args.skip),
        "nevents_requested": int(args.nevents),
        "arm_ids": arm_ids,
        "oracle_modes": oracle_modes,
        "variant_ids": [r["variant_id"] for r in variant_records],
        "variant_outputs": variant_outputs,
        "effective_configs": effective_configs,
        "calypso_git_sha": git_sha,
        "loaded_libs": loaded_libs,
        "athena_version": os.environ.get("AtlasVersion"),
        "hostname": socket.getfqdn(),
        "wall_s": round(wall_s, 3),
        "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    (args.output_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return 0 if sc.isSuccess() else 1


if __name__ == "__main__":
    raise SystemExit(main())
