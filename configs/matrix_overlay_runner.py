#!/usr/bin/env python3
"""Overlay MC & Data matrix runner wrapping Calypso TwoTrackOverlayNTuplerAlg and overlay_acts_to_faser.

Reuses the exact `configs/overlay_reco_ntuple.py` inline zero-xAOD reconstruction
chain (FaserSCT_Clusterization -> TrackerSpacePointFinder -> SegmentFitAlg ->
GhostBusters -> 3-station forward CKF2 -> TwoTrackOverlayNTuplerAlg), configured
programmatically from `configs/mr_matrix_configs.py` arm specifications.

When `geometry_rotation=True`, invokes `overlay_acts_to_faser --rotate 1` to
normalize the 12 reconstructed `Track_{x,y,z,px,py,pz}{0,1}` branches back to
the physical FASER frame (`x_F=-z_A, y_F=y_A, z_F=x_A`) and deletes the scratch
raw ntuple before staging. Attaches `TNamed("faser_effective_config_json", ...)`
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
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any, Sequence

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
)
from configs.mr_matrix_configs import (  # noqa: E402
    DEFAULT_ROTATED_MATERIAL_MAP,
    DEFAULT_UNROTATED_MATERIAL_MAP,
    get_arm_config,
    validate_arm_config,
)


def build_acts_to_faser_cmd(
    *,
    acts_to_faser_bin: str | Path,
    raw_ntuple: str | Path,
    output_ntuple: str | Path,
    rdo_path: str | Path,
    geometry_rotation: bool,
    stats_json: str | Path | None = None,
    calypso_git_sha: str = "unknown",
    cond_tag: str = "OFLCOND-FASER-05",
    material_map: str = "",
    dataset: str = "",
    pos_bin: str = "",
    neg_bin: str = "",
) -> list[str]:
    cmd = [
        str(acts_to_faser_bin),
        "--input",
        str(raw_ntuple),
        "--output",
        str(output_ntuple),
        "--rdo",
        str(rdo_path),
        "--rotate",
        "1" if geometry_rotation else "0",
        "--meta-frame",
        "FASER",
        "--meta-calypso-commit",
        calypso_git_sha,
        "--meta-cond-tag",
        cond_tag,
        "--meta-material-map",
        material_map,
        "--meta-source-rdo",
        str(rdo_path),
    ]
    if stats_json:
        cmd.extend(["--stats-json", str(stats_json)])
    if dataset:
        cmd.extend(["--meta-dataset", dataset])
    if pos_bin != "":
        cmd.extend(["--meta-pos-bin", str(pos_bin)])
    if neg_bin != "":
        cmd.extend(["--meta-neg-bin", str(neg_bin)])
    return cmd


def main(argv: Sequence[str] | None = None) -> int:
    t_start = time.monotonic()

    parser = argparse.ArgumentParser(
        description="Stage 10 MR matrix overlay runner (inline zero-xAOD reco + frame normalizer)."
    )
    parser.add_argument("input_rdo", help="Input OverlaidRDO POOL file path")
    parser.add_argument("--arm", required=True, help="Matrix arm ID (e.g. U0_baseline, R0_rot_only, R7_all_stage09)")
    parser.add_argument("--output", type=Path, required=True, help="Final normalized FASER-frame nt ROOT output")
    parser.add_argument("--manifest", type=Path, default=None, help="Output run_manifest.json path")
    parser.add_argument("--acts-to-faser-bin", type=Path, default=None, help="Compiled overlay_acts_to_faser binary")
    parser.add_argument("--geom", default="TI12MC04")
    parser.add_argument("--cond", default="OFLCOND-FASER-05")
    parser.add_argument("--isMC", action="store_true", help="Overlay MC (10004X) using OFLP200")
    parser.add_argument("--dataset", default="", help="Overlay dataset name (e.g. 008749, 10004X)")
    parser.add_argument("--pos-bin", default="", help="PosBin index")
    parser.add_argument("--neg-bin", default="", help="NegBin index")
    parser.add_argument("--material-map", default="")
    parser.add_argument("--unrotated-material-map", default=DEFAULT_UNROTATED_MATERIAL_MAP)
    parser.add_argument("--rotated-material-map", default=DEFAULT_ROTATED_MATERIAL_MAP)
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("-n", "--nevents", type=int, default=-1)
    parser.add_argument("--calypso-source", default="")
    parser.add_argument("--calypso-git-sha", default="")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    faser_version = resolve_geometry(args.geom)
    arm_cfg = get_arm_config(
        args.arm,
        unrotated_material_map=args.material_map or args.unrotated_material_map,
        rotated_material_map=args.material_map or args.rotated_material_map,
        geometry=faser_version,
        conditions=args.cond,
        tracking_mode="3station_forward",
    )
    validate_arm_config(arm_cfg, require_material_exists=False)
    geometry_rotation = bool(arm_cfg["geometry_rotation"])
    material_path = args.material_map or arm_cfg["material_map"]["path"]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = args.manifest or (args.output.parent / f"{args.arm}_run_manifest.json")

    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO, VERBOSE
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserActsKalmanFilter.CKF2Config import CKF2Cfg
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

    with tempfile.TemporaryDirectory(prefix=f"overlay_{args.arm}_") as tmp_dir:
        raw_nt = Path(tmp_dir) / "nt_raw.root"
        stats_json = Path(tmp_dir) / "normalizer_stats.json"

        Configurable.configurableRun3Behavior = True
        configFlags = initConfigFlags()
        configFlags.Input.isMC = bool(args.isMC)
        configFlags.IOVDb.DatabaseInstance = "OFLP200" if args.isMC else "CONDBR3"
        configFlags.Input.ProjectName = "data20"
        configFlags.Exec.SkipEvents = int(args.skip)
        configFlags.GeoModel.FaserVersion = faser_version
        configFlags.IOVDb.GlobalTag = args.cond
        apply_geometry_rotation_flag(configFlags, geometry_rotation)
        configFlags.TrackingGeometry.MaterialSource = material_path
        configFlags.Input.Files = [args.input_rdo]
        if not args.isMC:
            configFlags.Input.TypedCollections = []
            configFlags.Input.MetadataItems = []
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

        faser_acts = arm_cfg["faser_acts"]
        seed_cov = arm_cfg["seed_covariance"]
        filestem = Path(args.input_rdo).stem
        ckf_kwargs: dict[str, Any] = dict(
            maskedLayers=[0, 1, 2, 3, 4, 5],
            name="CKF_woIFT",
            actsOutputTag=f"{filestem}_{args.arm}",
            OutputCollection="CKFTrackCollectionWithoutIFT",
            BackwardPropagation=False,
            noDiagnostics=True,
        )
        sig = inspect.signature(CKF2Cfg)
        if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
            ckf_kwargs["seedToolKwargs"] = {
                "covLoc0": float(seed_cov["covLoc0"]),
                "covLoc1": float(seed_cov["covLoc1"]),
                "covPhi": float(seed_cov["covPhi"]),
                "covTheta": float(seed_cov["covTheta"]),
                "covQOverP": float(seed_cov["covQOverP"]),
            }
        acc.merge(call_ckf2_cfg_compat(CKF2Cfg, configFlags, ckf_kwargs))

        ckf_alg = acc.getEventAlgo("CKF_woIFT")
        _set_prop_if_supported(ckf_alg, "IsolateCandidateSmoothing", bool(faser_acts["IsolateCandidateSmoothing"]))
        ts = ckf_alg.TrackSeed
        ts.covLoc0 = float(seed_cov["covLoc0"])
        ts.covLoc1 = float(seed_cov["covLoc1"])
        ts.covPhi = float(seed_cov["covPhi"])
        ts.covTheta = float(seed_cov["covTheta"])
        ts.covQOverP = float(seed_cov["covQOverP"])
        _set_prop_if_supported(ts, "FixGetYNaN", bool(faser_acts["FixGetYNaN"]))
        _set_prop_if_supported(ts, "UseLocalTangent", bool(faser_acts["UseLocalTangent"]))
        _set_prop_if_supported(ts, "SeedBFieldTesla", float(faser_acts["SeedBFieldTesla"]))
        _set_prop_if_supported(ts, "UsePhysicalSlopeCovariance", bool(seed_cov["UsePhysicalSlopeCovariance"]))
        _set_prop_if_supported(ts, "SeedSlopeVarTy", float(seed_cov["SeedSlopeVarTy"]))
        _set_prop_if_supported(ts, "SeedSlopeVarTx", float(seed_cov["SeedSlopeVarTx"]))
        _set_prop_if_supported(ts, "SeedPoleFloor", float(seed_cov["SeedPoleFloor"]))
        _set_prop_if_supported(ts, "SeedPreFilter", bool(faser_acts["SeedPreFilter"]))
        _set_prop_if_supported(ts, "SeedImprovedDedup", bool(faser_acts["SeedImprovedDedup"]))
        _set_prop_if_supported(ts, "SeedStripFieldFit", bool(faser_acts["SeedStripFieldFit"]))

        acc.addEventAlgo(CompFactory.TwoTrackOverlayNTuplerAlg("TwoTrackOverlayNTuplerAlg"))
        thist_svc = CompFactory.THistSvc()
        thist_svc.Output += [f"HIST DATAFILE='{raw_nt}' OPT='RECREATE'"]
        acc.addService(thist_svc)

        if not args.isMC:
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
        acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"

        sc = acc.run(maxEvents=int(args.nevents))
        git_sha = args.calypso_git_sha or detect_calypso_git_sha(args.calypso_source)
        loaded_libs = collect_loaded_libs()
        norm_stats: dict[str, Any] | None = None

        if sc.isSuccess():
            if args.acts_to_faser_bin:
                cmd = build_acts_to_faser_cmd(
                    acts_to_faser_bin=args.acts_to_faser_bin,
                    raw_ntuple=raw_nt,
                    output_ntuple=args.output,
                    rdo_path=args.input_rdo,
                    geometry_rotation=geometry_rotation,
                    stats_json=stats_json,
                    calypso_git_sha=git_sha,
                    cond_tag=args.cond,
                    material_map=material_path,
                    dataset=args.dataset,
                    pos_bin=args.pos_bin,
                    neg_bin=args.neg_bin,
                )
                subprocess.run(cmd, check=True)
                if stats_json.is_file():
                    norm_stats = json.loads(stats_json.read_text())
            elif not geometry_rotation:
                tmp_out = args.output.with_suffix(".root.tmp")
                tmp_out.write_bytes(raw_nt.read_bytes())
                tmp_out.replace(args.output)
            else:
                raise RuntimeError(
                    "geometry_rotation=True requires --acts-to-faser-bin to normalize overlay nt back to FASER frame"
                )

        payload = build_effective_config_payload(
            arm_config=arm_cfg,
            geom=faser_version,
            cond=args.cond,
            tracking_mode="3station_forward",
            masked_layers=[0, 1, 2, 3, 4, 5],
            calypso_git_sha=git_sha,
            loaded_libs=loaded_libs,
            extra={
                "runner": "matrix_overlay_runner.py",
                "input_rdo": args.input_rdo,
                "dataset": args.dataset,
                "pos_bin": args.pos_bin,
                "neg_bin": args.neg_bin,
                "is_mc": bool(args.isMC),
            },
        )
        emit_effective_config_log(payload)
        if sc.isSuccess() and args.output.is_file():
            attach_effective_config_to_root(args.output, payload)

        manifest = {
            "schema_version": 1,
            "runner": "matrix_overlay_runner.py",
            "status": "ok" if sc.isSuccess() else "failed",
            "arm_id": args.arm,
            "input_rdo": args.input_rdo,
            "output_ntuple": str(args.output),
            "normalizer_stats": norm_stats,
            "effective_config": payload,
            "hostname": socket.getfqdn(),
            "wall_s": round(time.monotonic() - t_start, 3),
            "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
        return 0 if sc.isSuccess() else 1


if __name__ == "__main__":
    raise SystemExit(main())
