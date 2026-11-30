#!/usr/bin/env python3
"""Stage 11 Task 1: Build and execute the real Calypso L1-L5 controlled field ladder.

[CONTROLLED LADDER DIAGNOSTIC]
Compiles `patches/Stage11FieldLadderHelper.cxx` in `/dev/shm/mr_bld_task1_helper`
(with CCACHE_DISABLE=1, strictly read-only against `mr_integration/run`, cleaning
`/dev/shm/mr_bld_task1_helper` afterward), then runs real Athena components:
  - FaserActsExtrapolationTool (L4 10,000-ray + 4-station IFT + 2-station closure)
  - Real SCT_DetectorManager 18 stereo wafers + 80 um strip quantization +
    real Tracker::SegmentFitAlg + real CircleFitTrackSeedTool (L5)
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

MR_INTEGRATION_RUN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr_integration/run"
)
DEFAULT_OUTDIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield"
)
DEFAULT_HELPER_SRC = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test/patches/Stage11FieldLadderHelper.cxx"
)
DEFAULT_MATERIAL_MAP = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/calypso_master_sync_v1/material/"
    "material-maps-alma9-rotated-rowmajor.json"
)
DEFAULT_RDO_INPUT = Path(
    "/eos/experiment/faser/data0/sim/mc24/particle_gun/100116/rdo/s0012/"
    "FaserMC-MC24_PG_mupl_fasernu_2D_fluka-100116-00000-00009-s0012-RDO.root"
)
DEFAULT_KALMAN_SRC = MR_INTEGRATION_RUN / "src/Tracking/Acts/FaserActsKalmanFilter/src"


def build_helper(helper_src: Path, helper_lib: Path) -> None:
    """Compile Stage11FieldLadderHelper.cxx against read-only mr_integration/run."""
    build_dir = Path("/dev/shm/mr_bld_task1_helper")
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)

    helper_lib.parent.mkdir(parents=True, exist_ok=True)
    try:
        # Discover exact Athena / LCG include & library paths from active environment
        env = os.environ.copy()
        env["CCACHE_DISABLE"] = "1"
        athena_dir = Path(env["Athena_DIR"])
        athena_inc = athena_dir / "include"
        athena_lib = athena_dir / "lib"

        # Find Acts, Eigen, Boost, CLHEP, Gaudi, nlohmann_json headers from CMAKE_PREFIX_PATH / LCG
        prefix_paths = [Path(p) for p in env.get("CMAKE_PREFIX_PATH", "").split(":") if p]
        include_flags = [
            f"-I{MR_INTEGRATION_RUN / 'include'}",
            f"-I{DEFAULT_KALMAN_SRC}",
            f"-I{athena_inc}",
        ]
        lib_flags = [
            f"-L{MR_INTEGRATION_RUN / 'lib'}",
            f"-L{athena_lib}",
            f"-Wl,-rpath,{MR_INTEGRATION_RUN / 'lib'}",
            f"-Wl,-rpath,{athena_lib}",
        ]
        for p in prefix_paths:
            inc = p / "include"
            if inc.is_dir():
                include_flags.append(f"-I{inc}")
            eig = p / "include/eigen3"
            if eig.is_dir():
                include_flags.append(f"-I{eig}")
            lib = p / "lib"
            if lib.is_dir():
                lib_flags.append(f"-L{lib}")
            lib64 = p / "lib64"
            if lib64.is_dir():
                lib_flags.append(f"-L{lib64}")

        # Add AthenaExternals and LCG_104d_ATLAS_7 include/lib directories
        athena_ext = Path(
            "/cvmfs/atlas.cern.ch/repo/sw/software/24.0/AthenaExternals/24.0.41/InstallArea/x86_64-el9-gcc13-opt"
        )
        if (athena_ext / "include").is_dir():
            include_flags.append(f"-I{athena_ext / 'include'}")
        if (athena_ext / "lib").is_dir():
            lib_flags.append(f"-L{athena_ext / 'lib'}")
            lib_flags.append(f"-Wl,-rpath,{athena_ext / 'lib'}")

        tdaq_ext = Path(
            "/cvmfs/atlas.cern.ch/repo/sw/tdaq/offline/tdaq-common/tdaq-common-11-02-01/"
            "installed/external/x86_64-el9-gcc13-opt"
        )
        if (tdaq_ext / "include").is_dir():
            include_flags.append(f"-I{tdaq_ext / 'include'}")
        if (tdaq_ext / "lib").is_dir():
            lib_flags.append(f"-L{tdaq_ext / 'lib'}")

        lcg_root = Path("/cvmfs/atlas.cern.ch/repo/sw/software/24.0/sw/lcg/releases/LCG_104d_ATLAS_7")
        for pkg in ("eigen", "Boost", "clhep", "jsonmcpp", "rangev3", "tbb", "ROOT", "fmt", "cppgsl", "hepmc3", "XercesC"):
            pkg_dir = lcg_root / pkg
            if not pkg_dir.is_dir():
                continue
            for plat in sorted(pkg_dir.glob("*/x86_64-el9-gcc13-opt")):
                for sub in ("include/eigen3", "include"):
                    if (plat / sub).is_dir():
                        include_flags.append(f"-I{plat / sub}")
                for sub in ("lib", "lib64"):
                    if (plat / sub).is_dir():
                        lib_flags.append(f"-L{plat / sub}")

        # Deduplicate flags while preserving order
        include_flags = list(dict.fromkeys(include_flags))
        lib_flags = list(dict.fromkeys(lib_flags))

        obj_path = build_dir / "Stage11FieldLadderHelper.o"
        compile_cmd = [
            "g++",
            "-march=x86-64-v2",
            "-DNDEBUG",
            "-O2",
            "-g",
            "-std=c++20",
            "-fPIC",
            "-DCLHEP_MAX_MIN_DEFINED",
            "-DHEPMC3=1",
            *include_flags,
            "-c",
            str(helper_src),
            "-o",
            str(obj_path),
        ]
        print("[build_helper] Compiling Stage11FieldLadderHelper.cxx...", flush=True)
        subprocess.run(compile_cmd, env=env, check=True)

        # Link CircleFit.cxx alongside (exact mr_integration/run ABI)
        circle_obj = build_dir / "CircleFit.o"
        circle_src = DEFAULT_KALMAN_SRC / "CircleFit.cxx"
        subprocess.run(
            [
                "g++",
                "-march=x86-64-v2",
                "-DNDEBUG",
                "-O2",
                "-g",
                "-std=c++20",
                "-fPIC",
                *include_flags,
                "-c",
                str(circle_src),
                "-o",
                str(circle_obj),
            ],
            env=env,
            check=True,
        )

        link_cmd = [
            "g++",
            "-march=x86-64-v2",
            "-shared",
            "-fPIC",
            str(obj_path),
            str(circle_obj),
            *lib_flags,
            "-lFaserActsGeometryLib",
            "-lTrackerReadoutGeometry",
            "-lTrackerPrepRawData",
            "-lTrackerSpacePoint",
            "-lTrackerIdentifier",
            "-lIdentifier",
            "-lActsCore",
            "-lGaudiKernel",
            "-lStoreGateLib",
            "-lCLHEP",
            "-o",
            str(helper_lib),
        ]
        print(f"[build_helper] Linking {helper_lib}...", flush=True)
        subprocess.run(link_cmd, env=env, check=True)
        print(f"[build_helper] Built {helper_lib} successfully.", flush=True)
    finally:
        if build_dir.exists():
            shutil.rmtree(build_dir, ignore_errors=True)
            print("[build_helper] Cleaned /dev/shm/mr_bld_task1_helper.", flush=True)


def run_athena_ladder(
    helper_lib: Path,
    rk4_csv: Path,
    outdir: Path,
    rdo_input: Path,
    material_map: Path,
    n_l5_rays: int,
) -> int:
    """Execute Athena sequence with real FaserActsExtrapolationTool, SegmentFitAlg, CircleFitTrackSeedTool."""
    import AthenaPython.PyAthena as PyAthena
    from AthenaCommon.Configurable import Configurable
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserActsGeometry.ActsGeometryConfig import (
        ActsTrackingGeometrySvcCfg,
        ActsTrackingGeometryToolCfg,
    )
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from FaserSCT_GeoModel.FaserSCT_GeoModelConfig import FaserSCT_GeometryCfg
    from MagFieldServices.MagFieldServicesConfig import MagneticFieldSvcCfg

    shared_state: dict[str, Any] = {
        "lib": None,
        "handle": None,
        "event_idx": 0,
        "last_n_clusters": 0,
        "l4_json_path": "",
        "l5_rows": [],
    }

    class Stage11L5InjectAlg(PyAthena.Alg):
        def initialize(self):
            lib = ctypes.CDLL(str(helper_lib))
            lib.stage11_ladder_create.argtypes = [ctypes.c_char_p, ctypes.c_int]
            lib.stage11_ladder_create.restype = ctypes.c_void_p
            lib.stage11_ladder_run_l4.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
            lib.stage11_ladder_run_l4.restype = ctypes.c_char_p
            lib.stage11_ladder_inject_l5.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib.stage11_ladder_inject_l5.restype = ctypes.c_int
            lib.stage11_ladder_eval_l5.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
            lib.stage11_ladder_eval_l5.restype = ctypes.c_char_p
            lib.stage11_ladder_delete.argtypes = [ctypes.c_void_p]

            handle = lib.stage11_ladder_create(str(rk4_csv).encode(), int(n_l5_rays))
            shared_state["lib"] = lib
            shared_state["handle"] = handle
            return PyAthena.StatusCode.Success

        def execute(self):
            lib = shared_state["lib"]
            handle = shared_state["handle"]
            ev = shared_state["event_idx"]
            if ev == 0:
                l4_path = lib.stage11_ladder_run_l4(handle, str(outdir).encode()).decode()
                shared_state["l4_json_path"] = l4_path
                print(f"[Stage11Ladder] Completed L4 10k-ray ACTS closure -> {l4_path}", flush=True)
            n_cl = lib.stage11_ladder_inject_l5(handle, ev)
            shared_state["last_n_clusters"] = int(n_cl)
            return PyAthena.StatusCode.Success

    class Stage11L5EvalAlg(PyAthena.Alg):
        def execute(self):
            lib = shared_state["lib"]
            handle = shared_state["handle"]
            ev = shared_state["event_idx"]
            n_cl = shared_state["last_n_clusters"]
            row_str = lib.stage11_ladder_eval_l5(handle, ev, n_cl).decode()
            shared_state["l5_rows"].append(json.loads(row_str))
            shared_state["event_idx"] = ev + 1
            if (ev + 1) % 250 == 0 or (ev + 1) == n_l5_rays:
                print(f"[Stage11Ladder] L5 evaluated {ev + 1}/{n_l5_rays} rays", flush=True)
            return PyAthena.StatusCode.Success

        def finalize(self):
            lib = shared_state["lib"]
            handle = shared_state["handle"]
            if lib is not None and handle is not None:
                lib.stage11_ladder_delete(handle)
                shared_state["handle"] = None

            rows = shared_state["l5_rows"]
            import numpy as np

            valid = [r for r in rows if r.get("has_seed") and r.get("bL5_local_T", 0.0) > 0.0]
            b_vals = np.array([r["bL5_local_T"] for r in valid], dtype=float)
            p_vals = np.array([r["p_GeV"] for r in valid], dtype=float)
            res_055 = np.array([r["res_055"] for r in valid], dtype=float)
            res_4737 = np.array([r["res_0473662"] for r in valid], dtype=float)

            def stats_dict(arr: np.ndarray) -> dict[str, Any]:
                arr = arr[np.isfinite(arr)]
                if len(arr) == 0:
                    return {"n": 0}
                q05, q16, q50, q84, q95 = np.quantile(arr, [0.05, 0.16, 0.50, 0.84, 0.95])
                return {
                    "n": int(len(arr)),
                    "mean": float(np.mean(arr)),
                    "sd": float(np.std(arr)),
                    "q05": float(q05),
                    "q16": float(q16),
                    "median": float(q50),
                    "q84": float(q84),
                    "q95": float(q95),
                    "iqr68": float(0.5 * (q84 - q16)),
                }

            # Per-momentum-bin breakdown showing Jensen 1/R_meas onset at p > 1 TeV
            p_edges = [10, 20, 35, 50, 75, 100, 150, 250, 400, 700, 1200, 3000]
            p_bins = []
            for lo, hi in zip(p_edges[:-1], p_edges[1:]):
                m = (p_vals >= lo) & (p_vals < hi)
                p_bins.append(
                    {
                        "p_lo_GeV": lo,
                        "p_hi_GeV": hi,
                        "n": int(np.sum(m)),
                        "bL5_local_T": stats_dict(b_vals[m]),
                        "res_055": stats_dict(res_055[m]),
                        "res_0473662": stats_dict(res_4737[m]),
                    }
                )

            loaded_libs = sorted(
                {
                    line.split()[-1]
                    for line in Path("/proc/self/maps").read_text().splitlines()
                    if any(
                        tok in line
                        for tok in ["libFaserActs", "libStage11FieldLadder", "libActsCore"]
                    )
                    and ".so" in line
                }
            )

            l5_summary = {
                "tag": "[CONTROLLED LADDER DIAGNOSTIC]",
                "description": (
                    "L5: L4 real ACTS EigenStepper rays intersected with all 18 real "
                    "SCT_DetectorManager stereo wafers (+/-20 mrad), quantized to 80 um "
                    "strip pitch, reconstructed by real Tracker::SegmentFitAlg and real "
                    "CircleFitTrackSeedTool."
                ),
                "n_rays_evaluated": len(rows),
                "n_seeds_found": len(valid),
                "seed_efficiency": float(len(valid) / max(len(rows), 1)),
                "bL5_local_all_T": stats_dict(b_vals),
                "bL5_local_p_le_500_T": stats_dict(b_vals[p_vals <= 500.0]),
                "bL5_local_p_gt_1200_T": stats_dict(b_vals[p_vals > 1200.0]),
                "res_055_all": stats_dict(res_055),
                "res_0473662_all": stats_dict(res_4737),
                "res_0473662_p_le_500": stats_dict(res_4737[p_vals <= 500.0]),
                "per_p_bin": p_bins,
                "loaded_libraries": loaded_libs,
            }
            (outdir / "acts_l5_wafer_seeds.json").write_text(json.dumps(l5_summary, indent=2) + "\n")

            with (outdir / "acts_l5_wafer_seeds.csv").open("w") as f:
                f.write(
                    "ray_idx,p_GeV,q,rMax3St_mm,bL4_9pt_rk4_T,n_clusters,has_seed,"
                    "q_seed,r_taubin_mm,bL5_local_T,p_seed_055_GeV,p_seed_0473662_GeV,res_055,res_0473662\n"
                )
                for r in rows:
                    f.write(
                        f"{r['ray_idx']},{r['p_GeV']:.6f},{r['q']:.0f},{r['rMax3St_mm']:.4f},"
                        f"{r['bL4_9pt_rk4_T']:.8f},{r['n_clusters']},{int(r['has_seed'])},"
                        f"{r.get('q_seed', 0.0):.0f},{r.get('r_taubin_mm', 0.0):.6f},"
                        f"{r.get('bL5_local_T', 0.0):.8f},{r.get('p_seed_055_GeV', 0.0):.6f},"
                        f"{r.get('p_seed_0473662_GeV', 0.0):.6f},{r.get('res_055', 0.0):.8f},"
                        f"{r.get('res_0473662', 0.0):.8f}\n"
                    )
            print(
                f"[Stage11Ladder] L5 done: {len(valid)}/{len(rows)} seeded, "
                f"median B_L5(p<=500)={l5_summary['bL5_local_p_le_500_T'].get('median', 0):.6f} T",
                flush=True,
            )
            return PyAthena.StatusCode.Success

    Configurable.configurableRun3Behavior = True
    flags = initConfigFlags()
    flags.Input.Files = [str(rdo_input)]
    flags.Input.isMC = True
    flags.Input.ProjectName = "mc24"
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-05"
    flags.TrackingGeometry.MaterialSource = str(material_map)
    flags.TrackingGeometry.GeometryRotation = True
    flags.lock()

    acc = MainServicesCfg(flags)
    acc.merge(PoolReadCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    acc.merge(FaserSCT_GeometryCfg(flags))
    acc.merge(MagneticFieldSvcCfg(flags))
    acc.merge(ActsTrackingGeometrySvcCfg(flags))
    geo_acc, geo_tool = ActsTrackingGeometryToolCfg(flags)
    acc.merge(geo_acc)

    extrapolator = CompFactory.FaserActsExtrapolationTool(
        "Stage11FieldExtrapolator",
        TrackingGeometryTool=geo_tool,
        MaxSteps=2000,
        MaxStepSize=0.01,
        InteractionMultiScatering=False,
        InteractionEloss=False,
    )
    acc.addPublicTool(extrapolator)

    seed_tool = CompFactory.CircleFitTrackSeedTool(
        "Stage11L5SeedTool",
        TrackingGeometryTool=geo_tool,
        TrackCollection="Stage11L5_SegmentFit",
        ClusterContainer="Stage11L5_SCT_ClusterContainer",
        SpacePoints="Stage11L5_SCT_SpacePointContainer",
        SeedBFieldTesla=0.55,
        UseLocalTangent=True,
        FixGetYNaN=True,
        covLoc0=1.9e-2 ** 2,
        covLoc1=9.0e-1 ** 2,
        covPhi=1.0e-4 ** 2,
        covTheta=2.9e-4 ** 2,
    )
    acc.addPublicTool(seed_tool)

    seg_alg = CompFactory.Tracker.SegmentFitAlg(
        "Stage11L5SegmentFitAlg",
        ClustersName="Stage11L5_SCT_ClusterContainer",
        OutputCollection="Stage11L5_SegmentFit",
    )

    acc.addEventAlgo(Stage11L5InjectAlg("Stage11L5InjectAlg"))
    acc.addEventAlgo(seg_alg)
    acc.addEventAlgo(Stage11L5EvalAlg("Stage11L5EvalAlg"))

    sc = acc.run(maxEvents=n_l5_rays)
    return 0 if sc.isSuccess() else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 11 Task 1 real Calypso L1-L5 ladder runner")
    parser.add_argument("--outdir", type=Path, default=DEFAULT_OUTDIR)
    parser.add_argument("--helper-src", type=Path, default=DEFAULT_HELPER_SRC)
    parser.add_argument("--rk4-csv", type=Path, default=None)
    parser.add_argument("--rdo-input", type=Path, default=DEFAULT_RDO_INPUT)
    parser.add_argument("--material-map", type=Path, default=DEFAULT_MATERIAL_MAP)
    parser.add_argument("--n-l5-rays", type=int, default=2000)
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--build-only", action="store_true")
    args = parser.parse_args()

    args.outdir.mkdir(parents=True, exist_ok=True)
    helper_lib = args.outdir / "bin/libStage11FieldLadderHelper.so"
    rk4_csv = args.rk4_csv or (args.outdir / "rk4_rays_10k.csv")

    if not args.skip_build:
        build_helper(args.helper_src, helper_lib)
    if args.build_only:
        return 0
    if not rk4_csv.exists():
        raise FileNotFoundError(f"Missing RK4 ray CSV: {rk4_csv} (run rk4_field_reference first)")
    return run_athena_ladder(
        helper_lib=helper_lib,
        rk4_csv=rk4_csv,
        outdir=args.outdir,
        rdo_input=args.rdo_input,
        material_map=args.material_map,
        n_l5_rays=args.n_l5_rays,
    )


if __name__ == "__main__":
    raise SystemExit(main())
