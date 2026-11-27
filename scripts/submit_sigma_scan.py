#!/usr/bin/env python3
"""Prepare and submit Stage 09 Phase 3 (sigma_phi, sigma_theta) operating-point scan.

Runs any user-specified list of `(label, sigma_phi, sigma_theta)` operating points
(`cov = 100.0 * sigma^2`, matching CKF2Config initialVarianceInflation=[100,100,100,100,1000])
on unmodified `calypso_sazhang_mr/run` (218813c2, zero Calypso rebuild!) across all 4
Phase 3 orthogonal stress tests:
  1. MC24 210010 FLUKA mu (5 shards x 10k = 50,000 events)
  2. MC24 100116 + 100117 2D mu (2+2 shards x 10k = 40,000 events)
  3. MC24 110038 + 110051 A'->e+e- (10x2k + 20x1k = 40,000 events)
  4. Two-Track Overlay 18 diagonal shards (9 x 008749 + 9 x 10004X = 470,667 events)
     reusing frozen `overlay_reco_ntuple.py` + `overlay_worker.sh` + `overlay_acts_to_faser`.

Supports --dry-run, --submit, --resubmit-missing, --skip-mc, --skip-overlay.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Iterable, Sequence

DEFAULT_MC24_ROOT = Path("/eos/experiment/faser/data0/sim/mc24")
DEFAULT_OVERLAY_ROOT = Path("/eos/experiment/faser/data0/overlay")
DEFAULT_CALYPSO_SRC = Path("/eos/home-x/xcheng/FASER/geoRotation_calypso_latest_fix_v1")
DEFAULT_CALYPSO_RUN = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/calypso_sazhang_mr/run")
DEFAULT_CALYPSO_COMMIT = "218813c2bcfc656fb8c395a167affcc033250867"
DEFAULT_ROTATED_MATERIAL_MAP = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/calypso_master_sync_v1/material/material-maps-alma9-rotated-rowmajor.json"
)
DEFAULT_RESULTS_BASE = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma")

INFLATION_PHI = 100.0
INFLATION_THETA = 100.0

PHASE3_MC_SPECS: Sequence[dict[str, Any]] = (
    {"dsid": 100047, "rel_dir": "particle_gun/100047/rdo/s0013", "n_files": 2, "events_per_file": 10000},
    {"dsid": 100048, "rel_dir": "particle_gun/100048/rdo/s0013", "n_files": 2, "events_per_file": 10000},
    {"dsid": 100116, "rel_dir": "particle_gun/100116/rdo/s0012", "n_files": 2, "events_per_file": 10000},
    {"dsid": 100117, "rel_dir": "particle_gun/100117/rdo/s0012", "n_files": 2, "events_per_file": 10000},
    {"dsid": 110038, "rel_dir": "foresee/110038/rdo/master_dev", "n_files": 10, "events_per_file": 2000},
    {"dsid": 110051, "rel_dir": "foresee/110051/rdo/master_dev", "n_files": 20, "events_per_file": 1000},
)

PHASE3_OVERLAY_DATASETS: Sequence[dict[str, Any]] = (
    {"name": "008749", "is_mc": False},
    {"name": "10004X", "is_mc": True},
)
DIAGONAL_BINS = list(range(9))

DEFAULT_POINTS_STR = (
    "pt0_prefix:3.3e-2:2.9e-4,"
    "pt1_core:4.0e-5:2.9e-4,"
    "pt2_iqr:1.0e-4:2.9e-4,"
    "pt3_tailsafe:1.5e-4:2.9e-4,"
    "pt4_sym29:2.9e-4:2.9e-4,"
    "pt5_th40:1.5e-4:4.0e-4"
)


def parse_points(points_str: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in points_str.split(","):
        tok = raw.strip()
        if not tok:
            continue
        parts = tok.split(":")
        if len(parts) != 3:
            raise ValueError(f"Expected label:sigma_phi:sigma_theta, got {tok!r}")
        label, sp_s, st_s = parts[0].strip(), parts[1].strip(), parts[2].strip()
        if label in seen:
            raise ValueError(f"Duplicate point label: {label}")
        seen.add(label)
        sp = float(sp_s)
        st = float(st_s)
        out.append(
            {
                "label": label,
                "sigma_phi": sp,
                "sigma_theta": st,
                "cov_phi": INFLATION_PHI * sp * sp,
                "cov_theta": INFLATION_THETA * st * st,
            }
        )
    if not out:
        raise ValueError("No operating points specified")
    return out


def rank_bigbird_schedds(schedd_output: str, exclude_schedds: Iterable[str] = ()) -> list[dict[str, Any]]:
    excluded = set(exclude_schedds)
    candidates: list[tuple[int, int, int, int, str, str]] = []
    for raw_line in schedd_output.splitlines():
        parts = raw_line.split()
        if len(parts) not in (4, 5):
            continue
        if len(parts) == 5:
            name, machine, running_s, idle_s, cap_s = parts
        else:
            name, running_s, idle_s, cap_s = parts
            machine = name
        short = name.split(".")[0]
        if not (short.startswith("bigbird") and len(short) == 9 and short[7:9].isdigit()):
            continue
        if int(short[7:9]) >= 100 or name in excluded:
            continue
        try:
            running, idle, cap = int(running_s), int(idle_s), int(cap_s)
        except ValueError:
            continue
        if cap <= 0:
            continue
        candidates.append((running + idle, idle, running, cap, name, machine))
    candidates.sort()
    return [
        {"name": c[4], "machine": c[5], "running": c[2], "idle": c[1], "total": c[0], "capacity": c[3]}
        for c in candidates
    ]


def compile_in_athena(src_cpp: Path, out_bin: Path, calypso_source: Path) -> None:
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    tmp_env = out_bin.parent / f".compile_env_{os.getpid()}_{out_bin.name}"
    tmp_env.mkdir(parents=True, exist_ok=True)
    try:
        build_script = f"""
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
cd "{tmp_env}"
source "${{ATLAS_LOCAL_ROOT_BASE}}/user/atlasLocalSetup.sh" --quiet
source "${{AtlasSetup}}/scripts/asetup.sh" --input="{calypso_source}/asetup.faser" Athena,24.0.41
set -euo pipefail
g++ -O3 -std=c++17 -Wall -Wextra "{src_cpp}" -o "{out_bin}" $(root-config --cflags --libs)
"""
        subprocess.run(["bash", "-c", build_script], check=True)
        out_bin.chmod(0o755)
    finally:
        shutil.rmtree(tmp_env, ignore_errors=True)


def query_best_schedd(out_root: Path, exclude_schedds: Sequence[str], suffix: str = "") -> tuple[str, list[dict[str, Any]]]:
    load_txt = subprocess.check_output(
        ["condor_status", "-schedd", "-af", "Name", "Machine", "TotalRunningJobs", "TotalIdleJobs", "MaxJobsRunning"],
        text=True,
    )
    (out_root / f"schedd_load{suffix}.txt").write_text(load_txt)
    ranked = rank_bigbird_schedds(load_txt, exclude_schedds=exclude_schedds)
    if not ranked:
        raise RuntimeError("No compatible ordinary 2-digit EL9 bigbird schedd found")
    best = ranked[0]["name"]
    queue_txt = subprocess.check_output(["condor_q", "-name", best, "-totals"], text=True)
    (out_root / f"schedd_queue{suffix}.txt").write_text(queue_txt)
    return best, ranked


def write_submit_file(
    sub_path: Path,
    *,
    executable: Path,
    tasks_json: Path,
    n_tasks: int,
    logs_dir: Path,
    log_prefix: str,
    stage_label: str,
    memory_mb: int,
    disk_gb: int,
    flavour: str,
) -> None:
    sub_path.parent.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    sub_path.write_text(
        f"""universe = vanilla
executable = {executable}
arguments = {tasks_json} $(Process)
request_cpus = 1
request_memory = {memory_mb}MB
request_disk = {disk_gb}GB
+WantOS = "el9"
+JobFlavour = "{flavour}"
+GeoRotationStage = "{stage_label}"
getenv = False
should_transfer_files = YES
transfer_output_files = ""
output = {logs_dir}/{log_prefix}.$(Cluster).$(Process).out
error = {logs_dir}/{log_prefix}.$(Cluster).$(Process).err
log = {logs_dir}/{log_prefix}.events.log
queue {n_tasks}
"""
    )


def shard_is_complete(task: dict[str, Any], out_key: str) -> bool:
    out_file = Path(task[out_key])
    summary_file = Path(task["output_dir"]) / "summary.json"
    if not (out_file.is_file() and out_file.stat().st_size > 0 and summary_file.is_file()):
        return False
    try:
        return json.loads(summary_file.read_text()).get("status") == "ok"
    except Exception:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare and submit Stage 09 Phase 3 (sigma_phi, sigma_theta) scan.")
    parser.add_argument("--run-id", default="phase3_scan", help="Subdirectory under stage09_seed_sigma/")
    parser.add_argument("--points", default=DEFAULT_POINTS_STR, help="Comma-separated label:sigma_phi:sigma_theta list")
    parser.add_argument("--out-root", type=Path, default=None)
    parser.add_argument("--submit-dir", type=Path, default=None)
    parser.add_argument("--mc24-root", type=Path, default=DEFAULT_MC24_ROOT)
    parser.add_argument("--overlay-root", type=Path, default=DEFAULT_OVERLAY_ROOT)
    parser.add_argument("--calypso-source", type=Path, default=DEFAULT_CALYPSO_SRC)
    parser.add_argument("--calypso-run", type=Path, default=DEFAULT_CALYPSO_RUN)
    parser.add_argument("--calypso-commit", default=DEFAULT_CALYPSO_COMMIT)
    parser.add_argument("--geom", default="TI12MC04")
    parser.add_argument("--cond-tag", default="OFLCOND-FASER-05")
    parser.add_argument("--material-map", type=Path, default=DEFAULT_ROTATED_MATERIAL_MAP)
    parser.add_argument("--skip-mc", action="store_true")
    parser.add_argument("--skip-overlay", action="store_true")
    parser.add_argument("--flavour", default="longlunch")
    parser.add_argument("--memory-mb", type=int, default=3000)
    parser.add_argument("--disk-gb", type=int, default=4)
    parser.add_argument("--exclude-schedd", action="append", default=[])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--resubmit-missing", action="store_true")
    args = parser.parse_args()

    if args.submit and args.dry_run:
        parser.error("Cannot specify both --submit and --dry-run")

    points = parse_points(args.points)
    repo = Path(__file__).resolve().parents[1]
    out_root = args.out_root or (DEFAULT_RESULTS_BASE / args.run_id)
    submit_dir = args.submit_dir or (Path.home() / "condor" / "geoRotation_test" / f"stage09_{args.run_id}")

    frozen_code = out_root / "frozen_code"
    frozen_bin = out_root / "frozen_bin"
    logs_dir = out_root / "condor_logs"
    for d in (out_root, frozen_code, frozen_bin, logs_dir, submit_dir):
        d.mkdir(parents=True, exist_ok=True)

    frozen_mc_track = frozen_code / "mc_sigma_scan_track.py"
    frozen_mc_worker = frozen_code / "mc_sigma_scan_worker.sh"
    frozen_mc_reduce = frozen_bin / "mc_sigma_scan_reduce"

    frozen_ov_reco = frozen_code / "overlay_reco_ntuple.py"
    frozen_ov_worker = frozen_code / "overlay_worker.sh"
    frozen_ov_conv = frozen_bin / "overlay_acts_to_faser"

    if not args.resubmit_missing:
        if not args.skip_mc:
            shutil.copy2(repo / "configs" / "mc_sigma_scan_track.py", frozen_mc_track)
            frozen_mc_track.chmod(0o755)
            shutil.copy2(repo / "scripts" / "mc_sigma_scan_worker.sh", frozen_mc_worker)
            frozen_mc_worker.chmod(0o755)
            compile_in_athena(repo / "analysis" / "mc_sigma_scan_reduce.cpp", frozen_mc_reduce, args.calypso_source)
        if not args.skip_overlay:
            shutil.copy2(repo / "configs" / "overlay_reco_ntuple.py", frozen_ov_reco)
            frozen_ov_reco.chmod(0o755)
            shutil.copy2(repo / "scripts" / "overlay_worker.sh", frozen_ov_worker)
            frozen_ov_worker.chmod(0o755)
            compile_in_athena(repo / "analysis" / "overlay_acts_to_faser.cpp", frozen_ov_conv, args.calypso_source)

    mc_tasks_json = out_root / "mc_tasks.json"
    ov_tasks_json = out_root / "overlay_tasks.json"

    if args.resubmit_missing:
        mc_to_run = [t for t in json.loads(mc_tasks_json.read_text()) if not shard_is_complete(t, "output_json")] if mc_tasks_json.is_file() else []
        ov_to_run = [t for t in json.loads(ov_tasks_json.read_text()) if not shard_is_complete(t, "output_ntuple")] if ov_tasks_json.is_file() else []
        retry_idx = 1
        while (out_root / f"submission_retry_{retry_idx}.json").exists():
            retry_idx += 1
        suffix = f"_retry_{retry_idx}"
        active_mc_json = out_root / f"mc_tasks{suffix}.json"
        active_ov_json = out_root / f"overlay_tasks{suffix}.json"
        if mc_to_run:
            active_mc_json.write_text(json.dumps(mc_to_run, indent=2) + "\n")
        if ov_to_run:
            active_ov_json.write_text(json.dumps(ov_to_run, indent=2) + "\n")
    else:
        mc_to_run = []
        ov_to_run = []
        if not args.skip_mc:
            for pt in points:
                for spec in PHASE3_MC_SPECS:
                    dsid = int(spec["dsid"])
                    rdo_dir = args.mc24_root / spec["rel_dir"]
                    rdo_files = sorted(p for p in rdo_dir.iterdir() if p.is_file() and p.name.endswith("-RDO.root"))
                    for fidx in range(int(spec["n_files"])):
                        rdo_path = rdo_files[fidx]
                        tid = f"{pt['label']}_dsid{dsid}_f{fidx:02d}"
                        sdir = out_root / "mc_shards" / pt["label"] / str(dsid) / f"f{fidx:02d}"
                        sdir.mkdir(parents=True, exist_ok=True)
                        mc_to_run.append(
                            {
                                "task_id": tid,
                                "point_label": pt["label"],
                                "dsid": dsid,
                                "sigma_phi": pt["sigma_phi"],
                                "sigma_theta": pt["sigma_theta"],
                                "seed_cov_phi": pt["cov_phi"],
                                "seed_cov_theta": pt["cov_theta"],
                                "skip_events": 0,
                                "nevents": int(spec["events_per_file"]),
                                "input_rdo": str(rdo_path),
                                "output_dir": str(sdir),
                                "output_json": str(sdir / f"{tid}_metrics.json"),
                                "cond_tag": args.cond_tag,
                                "geom": args.geom,
                                "material_map": str(args.material_map),
                                "calypso_source": str(args.calypso_source),
                                "calypso_run": str(args.calypso_run),
                                "calypso_commit": args.calypso_commit,
                                "track_script": str(frozen_mc_track),
                                "reduce_bin": str(frozen_mc_reduce),
                            }
                        )
            mc_tasks_json.write_text(json.dumps(mc_to_run, indent=2) + "\n")

        if not args.skip_overlay:
            for pt in points:
                for ds_spec in PHASE3_OVERLAY_DATASETS:
                    ds = ds_spec["name"]
                    for b in DIAGONAL_BINS:
                        rdo_path = args.overlay_root / ds / "OverlaidRDOs" / f"myOverlay_PosBin{b}_NegBin{b}-RDO.pool.root"
                        if not rdo_path.is_file():
                            raise FileNotFoundError(f"Missing overlay diagonal RDO: {rdo_path}")
                        tid = f"{pt['label']}_{ds}_PosBin{b}_NegBin{b}"
                        sdir = out_root / "overlay_shards" / pt["label"] / ds / f"PosBin{b}_NegBin{b}"
                        sdir.mkdir(parents=True, exist_ok=True)
                        ov_to_run.append(
                            {
                                "task_id": tid,
                                "point_label": pt["label"],
                                "dataset": ds,
                                "is_mc": bool(ds_spec["is_mc"]),
                                "pos_bin": b,
                                "neg_bin": b,
                                "input_rdo": str(rdo_path),
                                "output_dir": str(sdir),
                                "output_ntuple": str(sdir / f"{tid}_nt.root"),
                                "cond_tag": args.cond_tag,
                                "geom": args.geom,
                                "geometry_rotation": True,
                                "material_map": str(args.material_map),
                                "calypso_source": str(args.calypso_source),
                                "calypso_run": str(args.calypso_run),
                                "calypso_commit": args.calypso_commit,
                                "overlay_reco_script": str(frozen_ov_reco),
                                "acts_to_faser_bin": str(frozen_ov_conv),
                                "nevents": -1,
                                "seed_cov_phi": pt["cov_phi"],
                                "seed_cov_theta": pt["cov_theta"],
                            }
                        )
            ov_tasks_json.write_text(json.dumps(ov_to_run, indent=2) + "\n")

        (out_root / "manifest.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "stage": "S09_Phase3_SigmaScan",
                    "run_id": args.run_id,
                    "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    "points": points,
                    "mc_shards": len(mc_to_run),
                    "overlay_shards": len(ov_to_run),
                    "calypso_commit": args.calypso_commit,
                    "material_map": str(args.material_map),
                },
                indent=2,
            )
            + "\n"
        )
        suffix = ""
        active_mc_json = mc_tasks_json
        active_ov_json = ov_tasks_json

    schedd, top_schedds = query_best_schedd(out_root, args.exclude_schedd, suffix=suffix)

    mc_sub = submit_dir / f"jobs_phase3_mc{suffix}.sub"
    ov_sub = submit_dir / f"jobs_phase3_overlay{suffix}.sub"
    if mc_to_run:
        write_submit_file(
            mc_sub,
            executable=frozen_mc_worker,
            tasks_json=active_mc_json,
            n_tasks=len(mc_to_run),
            logs_dir=logs_dir,
            log_prefix=f"phase3_mc{suffix}",
            stage_label="S09_Phase3_MCScan",
            memory_mb=args.memory_mb,
            disk_gb=args.disk_gb,
            flavour=args.flavour,
        )
    if ov_to_run:
        write_submit_file(
            ov_sub,
            executable=frozen_ov_worker,
            tasks_json=active_ov_json,
            n_tasks=len(ov_to_run),
            logs_dir=logs_dir,
            log_prefix=f"phase3_overlay{suffix}",
            stage_label="S09_Phase3_OverlayScan",
            memory_mb=args.memory_mb,
            disk_gb=args.disk_gb,
            flavour=args.flavour,
        )

    rec: dict[str, Any] = {
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "run_id": args.run_id,
        "mode": "resubmit_missing" if args.resubmit_missing else ("submit" if args.submit else "dry_run"),
        "out_root": str(out_root),
        "submit_dir": str(submit_dir),
        "schedd": schedd,
        "top_schedds": top_schedds[:5],
        "points": points,
        "mc_tasks": len(mc_to_run),
        "overlay_tasks": len(ov_to_run),
        "mc_submit_file": str(mc_sub) if mc_to_run else None,
        "mc_submit_bytes": mc_sub.stat().st_size if mc_to_run and mc_sub.exists() else 0,
        "overlay_submit_file": str(ov_sub) if ov_to_run else None,
        "overlay_submit_bytes": ov_sub.stat().st_size if ov_to_run and ov_sub.exists() else 0,
        "submitted": False,
        "mc_cluster_stdout": None,
        "overlay_cluster_stdout": None,
    }
    if args.submit:
        if mc_to_run:
            rec["mc_cluster_stdout"] = subprocess.check_output(
                ["condor_submit", "-name", schedd, str(mc_sub)], text=True
            ).strip()
        if ov_to_run:
            rec["overlay_cluster_stdout"] = subprocess.check_output(
                ["condor_submit", "-name", schedd, str(ov_sub)], text=True
            ).strip()
        rec["submitted"] = True

    (out_root / f"submission{suffix}.json").write_text(json.dumps(rec, indent=2) + "\n")
    print(json.dumps(rec, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
