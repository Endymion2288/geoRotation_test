#!/usr/bin/env python3
"""Multi-instance single-pass Athena tracking runner for Stage 10 MR refactor matrix.

Architecture (Blueprint §4.4, §5.1, Gate C4):
  - Shares FaserSCT_Clusterization -> TrackerSpacePointFinder -> SegmentFitAlg ->
    GhostBusters (-> optional xAODTruthCnv on MC) ONCE per event for all arms that
    share the same `GeometryRotation` frame.
  - Mounts one strictly isolated `CKF2Cfg` instance per arm with unique algorithm
    name, StoreGate `OutputCollection`, `actsOutputTag`, and uniquely named
    private sub-tools (`TrackSeed`, `CreateTrkTrackTool`, `KalmanFitterTool1`,
    `RootSeedWriterTool`, `RootTrajectoryStatesWriterTool`,
    `RootTrajectorySummaryWriterTool`, `RootAlignmentDerivativesWriterTool`),
    guaranteeing zero cross-arm state bleed.
  - Supports `--single-arm <arm_id>` for single-process Gate C4 bitwise closure
    checks against the multi-instance single-pass runner.
  - Emits single-line `FASER_EFFECTIVE_CONFIG_JSON={...}`, records loaded `.so`
    paths from `/proc/self/maps`, writes `run_manifest.json`, and persists
    `TNamed("faser_effective_config_json", json_str)` in every output ROOT file.
"""

from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs.mr_matrix_configs import (  # noqa: E402
    DEFAULT_ROTATED_MATERIAL_MAP,
    DEFAULT_UNROTATED_MATERIAL_MAP,
    EXPERIMENTAL_TAG,
    get_arm_config,
    validate_arm_config,
)

GEOMETRY_PRESET_MAP: dict[str, str] = {
    "TI12Data03": "FASERNU-03",
    "TI12MC03": "FASERNU-03",
    "TI12Data04": "FASERNU-04",
    "TI12MC04": "FASERNU-04",
    "TI12Data05": "FASERNU-05",
    "TI12MC05": "FASERNU-05",
    "TI12DataCaloNu": "FASERNU-CALONU",
    "TI12MCCaloNu": "FASERNU-CALONU",
    "FASERNU-03": "FASERNU-03",
    "FASERNU-04": "FASERNU-04",
    "FASERNU-05": "FASERNU-05",
    "FASERNU-CALONU": "FASERNU-CALONU",
}

TRACKING_LIB_KEYWORDS: tuple[str, ...] = (
    "FaserActs",
    "RootWriterTools",
    "TrackingTruthUtils",
    "TrackerSegmentFit",
    "NtupleDumper",
    "FaserGeoModel",
)


def resolve_geometry(geom_spec: str) -> str:
    if geom_spec not in GEOMETRY_PRESET_MAP:
        raise ValueError(
            f"Unsupported geometry {geom_spec!r}; expected one of {sorted(GEOMETRY_PRESET_MAP)}"
        )
    return GEOMETRY_PRESET_MAP[geom_spec]


def resolve_masked_layers(tracking_mode: str, custom_mask: str | None = None) -> list[int]:
    if custom_mask is not None and custom_mask.strip() != "":
        return [int(tok.strip()) for tok in custom_mask.split(",") if tok.strip() != ""]
    if tracking_mode == "3station_forward":
        return [0, 1, 2, 3, 4, 5]
    if tracking_mode == "4station_ift_forward":
        return []
    if tracking_mode == "4station_ift_merge":
        raise ValueError(
            "tracking_mode='4station_ift_merge' requires forward+backward CKF2 + MergeTracksCfg "
            "and is not supported by matrix_tracking_runner.py; use configs/matrix_realdata_runner.py"
        )
    raise ValueError(f"Unknown tracking_mode: {tracking_mode!r}")


def apply_geometry_rotation_flag(configFlags: Any, geometry_rotation: bool) -> None:
    """Safely apply TrackingGeometry.GeometryRotation via hasFlag(); never silently fall back."""
    has_flag_fn = getattr(configFlags, "hasFlag", None)
    has_rot_flag = bool(has_flag_fn("TrackingGeometry.GeometryRotation")) if callable(has_flag_fn) else False
    if geometry_rotation and not has_rot_flag:
        raise RuntimeError(
            "Requested geometry_rotation=True, but active Calypso ConfigFlags lacks "
            "'TrackingGeometry.GeometryRotation' — refusing silent unrotated fallback"
        )
    if has_rot_flag:
        configFlags.TrackingGeometry.GeometryRotation = bool(geometry_rotation)


def call_ckf2_cfg_compat(ckf2_cfg_fn: Any, configFlags: Any, ckf_kwargs: Mapping[str, Any]) -> Any:
    """Call CKF2Cfg with refactored kwargs, falling back cleanly on TypeError/AttributeError for base master."""
    kw = dict(ckf_kwargs)
    try:
        return ckf2_cfg_fn(configFlags, **kw)
    except (TypeError, AttributeError):
        kw.pop("seedToolKwargs", None)
        kw.pop("absPdgHypothesis", None)
        kw.pop("initialVarianceInflation", None)
        return ckf2_cfg_fn(configFlags, **kw)


def validate_frame_homogeneity(arm_configs: Sequence[Mapping[str, Any]]) -> bool:
    """Ensure all arms mounted in a single Athena process share one GeometryRotation frame."""
    if not arm_configs:
        raise ValueError("At least one arm must be specified")
    frames = {bool(a["geometry_rotation"]) for a in arm_configs}
    if len(frames) != 1:
        ids = [(a["arm_id"], bool(a["geometry_rotation"])) for a in arm_configs]
        raise ValueError(
            f"Cannot mix rotated and unrotated arms in one Athena process (FaserActsTrackingGeometrySvc "
            f"is process-global): {ids}"
        )
    return next(iter(frames))


def parse_proc_maps_libs(
    proc_maps_text: str,
    keywords: Sequence[str] = TRACKING_LIB_KEYWORDS,
) -> list[str]:
    """Extract sorted unique loaded `.so` library paths matching FASER tracking packages."""
    libs: set[str] = set()
    for line in proc_maps_text.splitlines():
        parts = line.split()
        if not parts:
            continue
        path = parts[-1]
        if ".so" not in path or not path.startswith("/"):
            continue
        if any(f"/lib{kw}" in path or f"/{kw}" in path for kw in keywords):
            libs.add(path)
    return sorted(libs)


def collect_loaded_libs() -> list[str]:
    proc_maps = Path("/proc/self/maps")
    if not proc_maps.is_file():
        return []
    try:
        return parse_proc_maps_libs(proc_maps.read_text(errors="replace"))
    except OSError:
        return []


def detect_calypso_git_sha(calypso_source: str | Path | None = None) -> str:
    env_sha = os.environ.get("FASER_CALYPSO_GIT_SHA") or os.environ.get("CALYPSO_GIT_SHA")
    if env_sha:
        return env_sha.strip()
    if calypso_source:
        src = Path(calypso_source)
        if src.exists():
            try:
                return subprocess.check_output(
                    ["git", "-C", str(src), "rev-parse", "HEAD"],
                    text=True,
                    stderr=subprocess.DEVNULL,
                ).strip()
            except Exception:
                pass
    return "unknown"


def build_arm_output_paths(
    output_dir: Path,
    arm_id: str,
    *,
    write_summary: bool = True,
    write_states: bool = False,
    write_seeds: bool = False,
) -> dict[str, str | None]:
    """Return deterministic, collision-free per-arm ROOT output paths."""
    return {
        "summary_root": str(output_dir / f"{arm_id}_summary.root") if write_summary else None,
        "states_root": str(output_dir / f"{arm_id}_states.root") if write_states else None,
        "seeds_root": str(output_dir / f"{arm_id}_seeds.root") if write_seeds else None,
    }


def build_effective_config_payload(
    *,
    arm_config: Mapping[str, Any],
    geom: str,
    cond: str,
    tracking_mode: str,
    masked_layers: Sequence[int],
    calypso_git_sha: str,
    loaded_libs: Sequence[str],
    reduced_charge: Mapping[str, Any] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build Blueprint §4.4 schema-compliant `FASER_EFFECTIVE_CONFIG_JSON` payload."""
    mat = dict(arm_config["material_map"])
    mat_path = str(mat.get("path", ""))
    size_bytes = Path(mat_path).stat().st_size if mat_path and Path(mat_path).is_file() else None
    mat_meta = {
        "path": mat_path,
        "frame": mat.get("frame"),
        "source_flag": mat.get("source_flag"),
        "size_bytes": size_bytes,
    }
    payload: dict[str, Any] = {
        "schema_version": 1,
        "arm_id": arm_config["arm_id"],
        "calypso_git_sha": calypso_git_sha,
        "loaded_libs": list(loaded_libs),
        "geom": geom,
        "cond": cond,
        "geometry_rotation": bool(arm_config["geometry_rotation"]),
        "material_map": mat_meta,
        "tracking_mode": tracking_mode,
        "masked_layers": [int(x) for x in masked_layers],
        "faser_acts": dict(arm_config["faser_acts"]),
        "seed_covariance": dict(arm_config["seed_covariance"]),
        "reduced_charge": dict(reduced_charge) if reduced_charge else {},
        "is_experimental": bool(arm_config.get("is_experimental", False)),
        "experimental_tag": arm_config.get("experimental_tag"),
        "experimental_overrides": list(arm_config.get("experimental_override_labels", [])),
    }
    if extra:
        payload.update(extra)
    return payload


def emit_effective_config_log(payload: Mapping[str, Any]) -> str:
    """Print single-line structured `FASER_EFFECTIVE_CONFIG_JSON={...}` log and return line."""
    compact = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    line = f"FASER_EFFECTIVE_CONFIG_JSON={compact}"
    print(line, flush=True)
    if payload.get("is_experimental"):
        print(
            f"WARNING {EXPERIMENTAL_TAG} arm={payload.get('arm_id')} "
            f"overrides={payload.get('experimental_overrides')}",
            flush=True,
        )
    return line


def attach_effective_config_to_root(root_path: str | Path, payload: Mapping[str, Any]) -> bool:
    """Persist `TNamed("faser_effective_config_json", json_str)` into an existing ROOT file."""
    p = Path(root_path)
    if not p.is_file() or p.stat().st_size == 0:
        return False
    import ROOT  # local import so pure-Python unit tests can run without PyROOT

    json_str = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    f = ROOT.TFile.Open(str(p), "UPDATE")
    if not f or f.IsZombie():
        raise RuntimeError(f"Failed to open ROOT file for metadata update: {p}")
    try:
        f.cd()
        named = ROOT.TNamed("faser_effective_config_json", json_str)
        named.Write("faser_effective_config_json", ROOT.TObject.kOverwrite)
        f.Write("", ROOT.TObject.kOverwrite)
    finally:
        f.Close()
    return True


def _set_prop_if_supported(comp: Any, name: str, value: Any, strict: bool = False) -> bool:
    if hasattr(comp, name):
        setattr(comp, name, value)
        return True
    if strict:
        raise AttributeError(f"Component {getattr(comp, 'name', comp)!r} lacks required property {name!r}")
    return False


def _configure_isolated_ckf_arm(
    acc: Any,
    configFlags: Any,
    *,
    arm_cfg: Mapping[str, Any],
    arm_paths: Mapping[str, str | None],
    masked_layers: Sequence[int],
    backward: bool,
    write_measurements: bool,
    single_arm_mode: bool,
    filestem: str,
) -> tuple[Any, dict[str, Any]]:
    """Mount a strictly isolated CKF2Cfg instance for one arm."""
    from AthenaConfiguration.ComponentFactory import CompFactory
    from FaserActsKalmanFilter.CKF2Config import CKF2Cfg

    arm_id = arm_cfg["arm_id"]
    faser_acts = arm_cfg["faser_acts"]
    seed_cov = arm_cfg["seed_covariance"]
    abs_pdg = int(faser_acts["AbsPdgHypothesis"])

    write_summary = arm_paths["summary_root"] is not None
    write_states = arm_paths["states_root"] is not None
    write_seeds = arm_paths["seeds_root"] is not None
    any_diag = write_summary or write_states or write_seeds

    if single_arm_mode:
        alg_name = "CKF_woIFT" if masked_layers else "CKF_wIFT"
        out_coll = "CKFTrackCollectionWithoutIFT" if masked_layers else "CKFTrackCollection"
    else:
        alg_name = f"CKF2_{arm_id}"
        out_coll = f"CKFTrackCollection_{arm_id}"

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
        actsOutputTag=f"{filestem}_{arm_id}",
        OutputCollection=out_coll,
        BackwardPropagation=bool(backward),
        noDiagnostics=not any_diag,
        seedWriter=write_seeds,
        StatesWriter=write_states,
        SummaryWriter=write_summary,
    )

    # Pass optional kwargs supported by refactored CKF2Config.py (or fall back cleanly on base master)
    import inspect

    sig = inspect.signature(CKF2Cfg)
    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
    if has_var_kw:
        ckf_kwargs["seedToolKwargs"] = seed_tool_kwargs
        ckf_kwargs["absPdgHypothesis"] = abs_pdg
        ckf_kwargs["initialVarianceInflation"] = list(seed_cov["initialVarianceInflation"])

    ckf_acc = call_ckf2_cfg_compat(CKF2Cfg, configFlags, ckf_kwargs)
    ckf_alg = ckf_acc.getEventAlgo(alg_name)

    # Clone private sub-tools with arm-unique names so multi-instance runs have 0 tool collision
    if not single_arm_mode:
        ckf_alg.TrackSeed = ckf_alg.TrackSeed.clone(f"TrackSeed_{arm_id}")
        ckf_alg.CreateTrkTrackTool = ckf_alg.CreateTrkTrackTool.clone(f"ckfCreateTrkTool_{arm_id}")
        fitter = ckf_alg.KalmanFitterTool1.clone(f"fitterTool1_{arm_id}")
        if hasattr(fitter, "CreateTrkTrackTool"):
            fitter.CreateTrkTrackTool = fitter.CreateTrkTrackTool.clone(f"refitCreateTrkTool_{arm_id}")
        ckf_alg.KalmanFitterTool1 = fitter
        ckf_alg.RootSeedWriterTool = ckf_alg.RootSeedWriterTool.clone(f"SeedWriter_{arm_id}")
        ckf_alg.RootTrajectoryStatesWriterTool = ckf_alg.RootTrajectoryStatesWriterTool.clone(f"StatesWriter_{arm_id}")
        ckf_alg.RootTrajectorySummaryWriterTool = ckf_alg.RootTrajectorySummaryWriterTool.clone(f"SummaryWriter_{arm_id}")
        if hasattr(ckf_alg, "RootAlignmentDerivativesWriterTool"):
            ckf_alg.RootAlignmentDerivativesWriterTool = ckf_alg.RootAlignmentDerivativesWriterTool.clone(
                f"AlignWriter_{arm_id}"
            )

    # Explicitly apply every CKF2 / CreateTrkTrackTool / KalmanFitter / TrackSeed property for this arm
    _set_prop_if_supported(ckf_alg, "AbsPdgHypothesis", abs_pdg)
    _set_prop_if_supported(ckf_alg.CreateTrkTrackTool, "AbsPdgHypothesis", abs_pdg)
    if hasattr(ckf_alg.KalmanFitterTool1, "CreateTrkTrackTool"):
        _set_prop_if_supported(ckf_alg.KalmanFitterTool1.CreateTrkTrackTool, "AbsPdgHypothesis", abs_pdg)
    _set_prop_if_supported(ckf_alg, "IsolateCandidateSmoothing", bool(faser_acts["IsolateCandidateSmoothing"]))
    _set_prop_if_supported(ckf_alg, "CkfMultipleScattering", bool(faser_acts["CkfMultipleScattering"]))
    _set_prop_if_supported(ckf_alg, "CkfEnergyLoss", bool(faser_acts["CkfEnergyLoss"]))
    _set_prop_if_supported(ckf_alg, "MaxSharedClusters", int(faser_acts["MaxSharedClusters"]))
    _set_prop_if_supported(ckf_alg, "MinNumberMeasurements", int(faser_acts["MinNumberMeasurements"]))

    ts = ckf_alg.TrackSeed
    ts.covLoc0 = float(seed_cov["covLoc0"])
    ts.covLoc1 = float(seed_cov["covLoc1"])
    ts.covPhi = float(seed_cov["covPhi"])
    ts.covTheta = float(seed_cov["covTheta"])
    ts.covQOverP = float(seed_cov["covQOverP"])
    _set_prop_if_supported(ts, "std_cluster", float(faser_acts["std_cluster"]))
    _set_prop_if_supported(ts, "OriginOffsetMm", float(faser_acts["OriginOffsetMm"]))
    _set_prop_if_supported(ts, "BackwardOriginZMm", float(faser_acts["BackwardOriginZMm"]))
    _set_prop_if_supported(ts, "MinSeedClusters", int(faser_acts["MinSeedClusters"]))
    _set_prop_if_supported(ts, "MaxSharedSeedClusters", int(faser_acts["MaxSharedSeedClusters"]))
    _set_prop_if_supported(ts, "AbsPdgHypothesis", abs_pdg)
    _set_prop_if_supported(ts, "FixGetYNaN", bool(faser_acts["FixGetYNaN"]))
    _set_prop_if_supported(ts, "UseLocalTangent", bool(faser_acts["UseLocalTangent"]))
    _set_prop_if_supported(ts, "SeedBFieldTesla", float(faser_acts["SeedBFieldTesla"]))
    _set_prop_if_supported(ts, "UsePhysicalSlopeCovariance", bool(seed_cov["UsePhysicalSlopeCovariance"]))
    _set_prop_if_supported(ts, "SeedSlopeVarTy", float(seed_cov["SeedSlopeVarTy"]))
    _set_prop_if_supported(ts, "SeedSlopeVarTx", float(seed_cov["SeedSlopeVarTx"]))
    _set_prop_if_supported(ts, "SeedPoleFloor", float(seed_cov["SeedPoleFloor"]))
    _set_prop_if_supported(ts, "SeedPreFilter", bool(faser_acts["SeedPreFilter"]))
    _set_prop_if_supported(ts, "PreFilterMaxTx", float(faser_acts["PreFilterMaxTx"]))
    _set_prop_if_supported(ts, "PreFilterMaxDeltaTx", float(faser_acts["PreFilterMaxDeltaTx"]))
    _set_prop_if_supported(ts, "PreFilterMaxXSagittaMm", float(faser_acts["PreFilterMaxXSagittaMm"]))
    _set_prop_if_supported(ts, "SeedImprovedDedup", bool(faser_acts["SeedImprovedDedup"]))
    _set_prop_if_supported(ts, "MaxSharedS23Clusters", int(faser_acts["MaxSharedS23Clusters"]))
    _set_prop_if_supported(ts, "SeedMaxReducedChi2", float(faser_acts["SeedMaxReducedChi2"]))
    _set_prop_if_supported(ts, "SeedStripFieldFit", bool(faser_acts["SeedStripFieldFit"]))
    _set_prop_if_supported(ts, "FieldGridZMinMm", float(faser_acts["FieldGridZMinMm"]))
    _set_prop_if_supported(ts, "FieldGridZMaxMm", float(faser_acts["FieldGridZMaxMm"]))
    _set_prop_if_supported(ts, "FieldGridStepMm", float(faser_acts["FieldGridStepMm"]))

    # Configure diagnostic writers strictly per arm
    ckf_alg.RootTrajectorySummaryWriterTool.noDiagnostics = not write_summary
    if write_summary:
        ckf_alg.RootTrajectorySummaryWriterTool.FilePath = str(arm_paths["summary_root"])
        _set_prop_if_supported(ckf_alg.RootTrajectorySummaryWriterTool, "writeMeasurements", bool(write_measurements))

    ckf_alg.RootTrajectoryStatesWriterTool.noDiagnostics = not write_states
    if write_states:
        ckf_alg.RootTrajectoryStatesWriterTool.FilePath = str(arm_paths["states_root"])

    ckf_alg.RootSeedWriterTool.noDiagnostics = not write_seeds
    if write_seeds:
        ckf_alg.RootSeedWriterTool.FilePath = str(arm_paths["seeds_root"])

    # Disable internal KalmanFitter1 duplicate diagnostic files
    ckf_alg.KalmanFitterTool1.noDiagnostics = True
    ckf_alg.KalmanFitterTool1.StatesWriter = False
    ckf_alg.KalmanFitterTool1.SummaryWriter = False
    _set_prop_if_supported(ckf_alg.KalmanFitterTool1, "AbsPdgHypothesis", abs_pdg)
    _set_prop_if_supported(ckf_alg.KalmanFitterTool1, "RefitCovarianceScale", float(faser_acts["RefitCovarianceScale"]))
    _set_prop_if_supported(ckf_alg.KalmanFitterTool1, "OriginOffsetMm", float(faser_acts["OriginOffsetMm"]))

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
        description="Multi-instance single-pass (and --single-arm) Athena tracking runner for Stage 10 MR matrix."
    )
    parser.add_argument("input_file", help="Input MC RDO or Data POOL file path")
    parser.add_argument("--output-dir", type=Path, required=True, help="Directory for per-arm ROOT outputs and run_manifest.json")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--arms", help="Comma-separated list of same-frame arm IDs to run in one Athena pass")
    group.add_argument("--single-arm", help="Run a single arm in isolated single-arm mode (Gate C4 verification)")
    parser.add_argument("--geom", default="TI12MC04", help="Geometry preset or FASERNU version (default: TI12MC04)")
    parser.add_argument("--cond", default="OFLCOND-FASER-05", help="Global conditions tag")
    parser.add_argument("--is-data", action="store_true", help="Input is real data (CONDBR3) instead of MC (OFLP200)")
    parser.add_argument(
        "--tracking-mode",
        default="3station_forward",
        choices=["3station_forward", "4station_ift_forward"],
    )
    parser.add_argument("--masked-layers", default="", help="Optional comma-separated masked layers override")
    parser.add_argument("--backward", action="store_true", help="Enable backward propagation")
    parser.add_argument("--abs-pdg", type=int, default=13, help="Particle hypothesis |PDG| (default: 13)")
    parser.add_argument("--material-map", default="", help="Explicit material map path override")
    parser.add_argument("--unrotated-material-map", default=DEFAULT_UNROTATED_MATERIAL_MAP)
    parser.add_argument("--rotated-material-map", default=DEFAULT_ROTATED_MATERIAL_MAP)
    parser.add_argument("--skip", type=int, default=0, help="Events to skip")
    parser.add_argument("-n", "--nevents", type=int, default=-1, help="Max events (-1 for all)")
    parser.add_argument("--write-summary", type=int, choices=[0, 1], default=1)
    parser.add_argument("--write-states", type=int, choices=[0, 1], default=0)
    parser.add_argument("--write-seeds", type=int, choices=[0, 1], default=0)
    parser.add_argument("--write-measurements", type=int, choices=[0, 1], default=0)
    parser.add_argument("--enable-truth-cnv", action="store_true", help="Merge xAODTruthCnvAlgCfg when MC")
    parser.add_argument("--calypso-source", default="", help="Optional Calypso source path for git SHA provenance")
    parser.add_argument("--calypso-git-sha", default="", help="Explicit Calypso git SHA for provenance")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    faser_version = resolve_geometry(args.geom)
    masked_layers = resolve_masked_layers(args.tracking_mode, args.masked_layers)
    is_mc = not bool(args.is_data)
    single_arm_mode = args.single_arm is not None
    arm_ids = [args.single_arm] if single_arm_mode else [x.strip() for x in args.arms.split(",") if x.strip()]

    arm_configs: list[dict[str, Any]] = []
    for aid in arm_ids:
        cfg = get_arm_config(
            aid,
            unrotated_material_map=args.material_map or args.unrotated_material_map,
            rotated_material_map=args.material_map or args.rotated_material_map,
            abs_pdg_hypothesis=args.abs_pdg,
            geometry=faser_version,
            conditions=args.cond,
            tracking_mode=args.tracking_mode,
        )
        validate_arm_config(cfg, require_material_exists=False)
        arm_configs.append(cfg)

    geometry_rotation = validate_frame_homogeneity(arm_configs)
    material_path = args.material_map or arm_configs[0]["material_map"]["path"]

    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO, VERBOSE
    from AthenaCommon.Logging import log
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
    configFlags.Input.isMC = is_mc
    configFlags.IOVDb.DatabaseInstance = "OFLP200" if is_mc else "CONDBR3"
    configFlags.Input.ProjectName = "mc24" if is_mc else "data20"
    configFlags.Exec.SkipEvents = int(args.skip)
    configFlags.GeoModel.FaserVersion = faser_version
    configFlags.IOVDb.GlobalTag = args.cond
    configFlags.Concurrency.NumThreads = 0
    configFlags.Concurrency.NumConcurrentEvents = 1
    configFlags.Output.doWriteESD = False

    apply_geometry_rotation_flag(configFlags, geometry_rotation)
    configFlags.TrackingGeometry.MaterialSource = material_path
    configFlags.Input.Files = [args.input_file]
    if not is_mc:
        configFlags.Input.TypedCollections = []
        configFlags.Input.MetadataItems = []

    configFlags.lock()
    if args.verbose:
        configFlags.dump()

    acc = MainServicesCfg(configFlags)
    acc.merge(PoolReadCfg(configFlags))
    acc.merge(FaserGeometryCfg(configFlags))

    # Shared upstream tracker chain (executed ONCE per event across all mounted arms)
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

    if is_mc and args.enable_truth_cnv:
        try:
            from xAODTruthCnv.xAODTruthCnvConfig import GEN_EVNT2xAODCfg

            acc.merge(GEN_EVNT2xAODCfg(configFlags, name="GEN_EVNT2xAOD"))
        except Exception as exc:
            log.warning(f"Skipping optional GEN_EVNT2xAODCfg: {exc}")

    filestem = Path(args.input_file).stem
    if filestem.endswith("-RDO"):
        filestem = filestem[:-4]

    arm_outputs: dict[str, dict[str, str | None]] = {}
    arm_applied_cov: dict[str, dict[str, Any]] = {}
    for arm_cfg in arm_configs:
        aid = arm_cfg["arm_id"]
        paths = build_arm_output_paths(
            args.output_dir,
            aid,
            write_summary=bool(args.write_summary),
            write_states=bool(args.write_states),
            write_seeds=bool(args.write_seeds),
        )
        arm_outputs[aid] = paths
        _, applied_cov = _configure_isolated_ckf_arm(
            acc,
            configFlags,
            arm_cfg=arm_cfg,
            arm_paths=paths,
            masked_layers=masked_layers,
            backward=bool(args.backward),
            write_measurements=bool(args.write_measurements),
            single_arm_mode=single_arm_mode,
            filestem=filestem,
        )
        arm_applied_cov[aid] = applied_cov

    if not is_mc:
        replica_svc = acc.getService("DBReplicaSvc")
        replica_svc.COOLSQLiteVetoPattern = ""
        replica_svc.UseCOOLSQLite = True
        replica_svc.UseCOOLFrontier = False
        replica_svc.UseGeomSQLite = True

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

    git_sha = args.calypso_git_sha or detect_calypso_git_sha(args.calypso_source)
    sc = acc.run(maxEvents=int(args.nevents))
    wall_s = time.monotonic() - t_start
    loaded_libs = collect_loaded_libs()

    effective_configs: dict[str, dict[str, Any]] = {}
    for arm_cfg in arm_configs:
        aid = arm_cfg["arm_id"]
        payload = build_effective_config_payload(
            arm_config=arm_cfg,
            geom=faser_version,
            cond=args.cond,
            tracking_mode=args.tracking_mode,
            masked_layers=masked_layers,
            calypso_git_sha=git_sha,
            loaded_libs=loaded_libs,
            extra={
                "runner": "matrix_tracking_runner.py",
                "single_arm_mode": single_arm_mode,
                "input_file": args.input_file,
                "skip_events": int(args.skip),
                "nevents_requested": int(args.nevents),
                "applied_seed_covariance": arm_applied_cov[aid],
            },
        )
        effective_configs[aid] = payload
        emit_effective_config_log(payload)
        if sc.isSuccess():
            for out_path in arm_outputs[aid].values():
                if out_path and Path(out_path).is_file():
                    attach_effective_config_to_root(out_path, payload)

    manifest = {
        "schema_version": 1,
        "runner": "matrix_tracking_runner.py",
        "status": "ok" if sc.isSuccess() else "failed",
        "single_arm_mode": single_arm_mode,
        "geometry_rotation": geometry_rotation,
        "geometry": faser_version,
        "conditions": args.cond,
        "is_mc": is_mc,
        "tracking_mode": args.tracking_mode,
        "masked_layers": masked_layers,
        "input_file": args.input_file,
        "skip_events": int(args.skip),
        "nevents_requested": int(args.nevents),
        "arm_ids": arm_ids,
        "arm_outputs": arm_outputs,
        "effective_configs": effective_configs,
        "calypso_git_sha": git_sha,
        "loaded_libs": loaded_libs,
        "athena_version": os.environ.get("AtlasVersion"),
        "hostname": socket.getfqdn(),
        "wall_s": round(wall_s, 3),
        "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    manifest_path = args.output_dir / "run_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    return 0 if sc.isSuccess() else 1


if __name__ == "__main__":
    raise SystemExit(main())
