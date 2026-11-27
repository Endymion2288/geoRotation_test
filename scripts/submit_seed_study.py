#!/usr/bin/env python3
"""Freeze Stage 09 Phase 1 MC24 seed-truth manifest (94 shards, 580,000 events),
compile seed_truth_reduce under Athena 24.0.41 ABI, select the least-loaded
compatible EL9 bigbird schedd, and prepare/submit HTCondor jobs.

Supports:
  --dry-run           Prepare frozen manifest, compiled binary, submit file, and schedd ranking
  --submit            Submit prepared jobs via condor_submit -name <schedd>
  --resubmit-missing  Scan shards for missing/non-ok summary.json or empty *_seeds.root and resubmit only those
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
DEFAULT_CALYPSO_SRC = Path("/eos/home-x/xcheng/FASER/geoRotation_calypso_latest_fix_v1")
DEFAULT_CALYPSO_RUN = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/calypso_sazhang_mr/run")
DEFAULT_CALYPSO_COMMIT = "218813c2bcfc656fb8c395a167affcc033250867"
DEFAULT_ROTATED_MATERIAL_MAP = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/calypso_master_sync_v1/material/material-maps-alma9-rotated-rowmajor.json"
)
DEFAULT_RESULTS_BASE = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma")

# Exact 94-shard / 580,000-event Phase 1 MC24 dataset matrix (stage09_seed_sigma_plan.md §1.2)
# Each tuple: (dsid, species, truth_class, rel_rdo_dir, shards_per_file_list, events_per_shard)
PHASE1_DATASET_SPECS: Sequence[dict[str, Any]] = (
    {
        "dsid": 210010,
        "species": "fluka_mu",
        "truth_class": "B",
        "rel_dir": "fluka/210010/rdo/s0013",
        "shards_per_file": [4, 4, 3, 3, 3, 3],  # 6 files -> 20 shards x 10k = 200,000
        "events_per_shard": 10000,
    },
    {
        "dsid": 100047,
        "species": "pg_mumi_5mrad",
        "truth_class": "B",
        "rel_dir": "particle_gun/100047/rdo/s0013",
        "shards_per_file": [5, 5],  # f0-f1 -> 10 shards x 10k = 100,000
        "events_per_shard": 10000,
    },
    {
        "dsid": 100048,
        "species": "pg_mupl_5mrad",
        "truth_class": "B",
        "rel_dir": "particle_gun/100048/rdo/s0013",
        "shards_per_file": [5, 5],  # f0-f1 -> 10 shards x 10k = 100,000
        "events_per_shard": 10000,
    },
    {
        "dsid": 100116,
        "species": "pg_mupl_2d",
        "truth_class": "B",
        "rel_dir": "particle_gun/100116/rdo/s0012",
        "shards_per_file": [1, 1, 1, 1, 1],  # all 5 files -> 5 shards x 10k = 50,000
        "events_per_shard": 10000,
    },
    {
        "dsid": 100117,
        "species": "pg_mumi_2d",
        "truth_class": "B",
        "rel_dir": "particle_gun/100117/rdo/s0012",
        "shards_per_file": [1, 1, 1, 1, 1],  # all 5 files -> 5 shards x 10k = 50,000
        "events_per_shard": 10000,
    },
    {
        "dsid": 110038,
        "species": "aprime_100MeV_1e-5",
        "truth_class": "A",
        "rel_dir": "foresee/110038/rdo/master_dev",
        "shards_per_file": [1] * 10,  # all 10 files -> 10 shards x 2k = 20,000
        "events_per_shard": 2000,
    },
    {
        "dsid": 110033,
        "species": "aprime_10MeV_1e-5",
        "truth_class": "A",
        "rel_dir": "foresee/110033/rdo/master_dev",
        "shards_per_file": [1] * 10,  # all 10 files -> 10 shards x 2k = 20,000
        "events_per_shard": 2000,
    },
    {
        "dsid": 110051,
        "species": "aprime_10MeV_1e-4",
        "truth_class": "A",
        "rel_dir": "foresee/110051/rdo/master_dev",
        "shards_per_file": [1] * 20,  # all 20 files -> 20 shards x 1k = 20,000
        "events_per_shard": 1000,
    },
    {
        "dsid": 100130,
        "species": "pg_kshort",
        "truth_class": "B",
        "rel_dir": "particle_gun/100130/rdo/s0013",
        "shards_per_file": [1, 1, 1, 1],  # f0-f3 -> 4 shards x 5k = 20,000
        "events_per_shard": 5000,
    },
)


def rank_bigbird_schedds(
    schedd_output: str,
    exclude_schedds: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Filter and rank compatible ordinary 2-digit EL9 bigbirdNN.cern.ch schedds."""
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
            running = int(running_s)
            idle = int(idle_s)
            cap = int(cap_s)
        except ValueError:
            continue
        if cap <= 0:
            continue
        total = running + idle
        candidates.append((total, idle, running, cap, name, machine))
    candidates.sort()
    return [
        {
            "name": c[4],
            "machine": c[5],
            "running": c[2],
            "idle": c[1],
            "total": c[0],
            "capacity": c[3],
        }
        for c in candidates
    ]


def build_phase1_manifest(
    mc24_root: Path,
    out_root: Path,
    *,
    cond_tag: str,
    geom: str,
    material_map: Path,
    calypso_source: Path,
    calypso_run: Path,
    calypso_commit: str,
    extract_script: Path,
    reduce_bin: Path,
    seed_cov_phi: float | None = None,
    seed_cov_theta: float | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Discover MC24 RDOs and freeze exact non-overlapping (file, skip, nevents) shards."""
    tasks: list[dict[str, Any]] = []
    per_dsid_summary: dict[str, Any] = {}
    seen_ranges: set[tuple[str, int, int]] = set()

    for spec in PHASE1_DATASET_SPECS:
        dsid = int(spec["dsid"])
        species = str(spec["species"])
        truth_class = str(spec["truth_class"])
        rdo_dir = mc24_root / spec["rel_dir"]
        if not rdo_dir.is_dir():
            raise FileNotFoundError(f"Missing MC24 RDO dir for DSID {dsid}: {rdo_dir}")

        rdo_files = sorted(
            p for p in rdo_dir.iterdir() if p.is_file() and p.name.endswith("-RDO.root")
        )
        shards_per_file: list[int] = list(spec["shards_per_file"])
        nev = int(spec["events_per_shard"])
        if len(rdo_files) < len(shards_per_file):
            raise RuntimeError(
                f"DSID {dsid}: expected at least {len(shards_per_file)} RDO files in {rdo_dir}, found {len(rdo_files)}"
            )

        ds_shards = 0
        ds_events = 0
        for fidx, n_file_shards in enumerate(shards_per_file):
            rdo_path = rdo_files[fidx]
            for sidx in range(n_file_shards):
                skip = sidx * nev
                range_key = (str(rdo_path), skip, nev)
                if range_key in seen_ranges:
                    raise RuntimeError(f"Duplicate shard range detected: {range_key}")
                seen_ranges.add(range_key)

                task_id = f"dsid{dsid}_f{fidx:02d}_s{sidx:02d}"
                shard_dir = out_root / "shards" / str(dsid) / task_id
                out_root_file = shard_dir / f"{task_id}_seeds.root"

                tasks.append(
                    {
                        "shard_id": len(tasks),
                        "task_id": task_id,
                        "dsid": dsid,
                        "species": species,
                        "truth_class": truth_class,
                        "file_index": fidx,
                        "shard_in_file": sidx,
                        "skip_events": skip,
                        "nevents": nev,
                        "input_rdo": str(rdo_path),
                        "output_dir": str(shard_dir),
                        "output_root": str(out_root_file),
                        "cond_tag": cond_tag,
                        "geom": geom,
                        "material_map": str(material_map),
                        "calypso_source": str(calypso_source),
                        "calypso_run": str(calypso_run),
                        "calypso_commit": calypso_commit,
                        "extract_script": str(extract_script),
                        "reduce_bin": str(reduce_bin),
                        "seed_cov_phi": seed_cov_phi,
                        "seed_cov_theta": seed_cov_theta,
                    }
                )
                ds_shards += 1
                ds_events += nev

        per_dsid_summary[str(dsid)] = {
            "species": species,
            "truth_class": truth_class,
            "rdo_dir": str(rdo_dir),
            "files_used": len(shards_per_file),
            "shards": ds_shards,
            "events_per_shard": nev,
            "total_events": ds_events,
        }

    meta = {
        "schema_version": 1,
        "stage": "S09_Phase1_SeedTruth",
        "total_shards": len(tasks),
        "total_events": sum(t["nevents"] for t in tasks),
        "datasets": per_dsid_summary,
    }
    return tasks, meta


def shard_is_complete(task: dict[str, Any]) -> bool:
    out_file = Path(task["output_root"])
    summary_file = Path(task["output_dir"]) / "summary.json"
    if not (out_file.is_file() and out_file.stat().st_size > 0 and summary_file.is_file()):
        return False
    try:
        data = json.loads(summary_file.read_text())
    except Exception:
        return False
    return data.get("status") == "ok"


def compile_seed_truth_reduce(src_cpp: Path, out_bin: Path, calypso_source: Path) -> None:
    """Compile seed_truth_reduce inside Athena 24.0.41 CVMFS environment so
    the frozen binary matches the exact GCC 13 / ROOT ABI on every EL9 worker."""
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    tmp_env = out_bin.parent / f".compile_env_{os.getpid()}"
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


def query_best_schedd(
    out_root: Path, exclude_schedds: Sequence[str], suffix: str = ""
) -> tuple[str, list[dict[str, Any]], str]:
    load_txt = subprocess.check_output(
        [
            "condor_status",
            "-schedd",
            "-af",
            "Name",
            "Machine",
            "TotalRunningJobs",
            "TotalIdleJobs",
            "MaxJobsRunning",
        ],
        text=True,
    )
    (out_root / f"schedd_load{suffix}.txt").write_text(load_txt)
    ranked = rank_bigbird_schedds(load_txt, exclude_schedds=exclude_schedds)
    if not ranked:
        raise RuntimeError("No compatible ordinary 2-digit EL9 bigbird schedd found")
    best = ranked[0]["name"]
    queue_txt = subprocess.check_output(["condor_q", "-name", best, "-totals"], text=True)
    (out_root / f"schedd_queue{suffix}.txt").write_text(queue_txt)
    return best, ranked, queue_txt


def write_submit_file(
    sub_path: Path,
    *,
    executable: Path,
    tasks_json: Path,
    n_tasks: int,
    logs_dir: Path,
    log_prefix: str,
    stage_label: str,
    cpus: int,
    memory_mb: int,
    disk_gb: int,
    flavour: str,
) -> None:
    sub_path.parent.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    content = f"""universe = vanilla
executable = {executable}
arguments = {tasks_json} $(Process)
request_cpus = {cpus}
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
    sub_path.write_text(content)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prepare and submit Stage 09 Phase 1 MC24 seed-truth extraction HTCondor jobs."
    )
    parser.add_argument("--run-id", default="phase1_seeds", help="Subdirectory under stage09_seed_sigma/")
    parser.add_argument("--out-root", type=Path, default=None, help="Override EOS output root")
    parser.add_argument("--submit-dir", type=Path, default=None, help="Override AFS submit dir")
    parser.add_argument("--mc24-root", type=Path, default=DEFAULT_MC24_ROOT)
    parser.add_argument("--calypso-source", type=Path, default=DEFAULT_CALYPSO_SRC)
    parser.add_argument("--calypso-run", type=Path, default=DEFAULT_CALYPSO_RUN)
    parser.add_argument("--calypso-commit", default=DEFAULT_CALYPSO_COMMIT)
    parser.add_argument("--geom", default="TI12MC04")
    parser.add_argument("--cond-tag", default="OFLCOND-FASER-05")
    parser.add_argument("--material-map", type=Path, default=DEFAULT_ROTATED_MATERIAL_MAP)
    parser.add_argument("--seed-cov-phi", type=float, default=None)
    parser.add_argument("--seed-cov-theta", type=float, default=None)
    parser.add_argument("--flavour", default="longlunch")
    parser.add_argument("--memory-mb", type=int, default=3000)
    parser.add_argument("--disk-gb", type=int, default=4)
    parser.add_argument("--exclude-schedd", action="append", default=[])
    parser.add_argument("--dry-run", action="store_true", help="Prepare frozen artifacts & submit files without submitting")
    parser.add_argument("--submit", action="store_true", help="Submit prepared jobs to HTCondor")
    parser.add_argument("--resubmit-missing", action="store_true", help="Resubmit only incomplete/failed shards")
    args = parser.parse_args()

    if args.submit and args.dry_run:
        parser.error("Cannot specify both --submit and --dry-run")

    repo = Path(__file__).resolve().parents[1]
    out_root = args.out_root or (DEFAULT_RESULTS_BASE / args.run_id)
    submit_dir = args.submit_dir or (Path.home() / "condor" / "geoRotation_test" / f"stage09_{args.run_id}")

    if not args.material_map.is_file():
        raise FileNotFoundError(f"Material map not found: {args.material_map}")
    if not (args.calypso_run / "setup.sh").is_file():
        raise FileNotFoundError(f"Missing Calypso run setup.sh: {args.calypso_run / 'setup.sh'}")

    frozen_code = out_root / "frozen_code"
    frozen_bin = out_root / "frozen_bin"
    logs_dir = out_root / "condor_logs"
    for d in (out_root, frozen_code, frozen_bin, logs_dir, submit_dir):
        d.mkdir(parents=True, exist_ok=True)

    frozen_extract = frozen_code / "seed_truth_extract.py"
    frozen_worker = frozen_code / "seed_truth_worker.sh"
    frozen_reduce_bin = frozen_bin / "seed_truth_reduce"

    if not args.resubmit_missing or not frozen_reduce_bin.is_file():
        shutil.copy2(repo / "configs" / "seed_truth_extract.py", frozen_extract)
        frozen_extract.chmod(0o755)
        shutil.copy2(repo / "scripts" / "seed_truth_worker.sh", frozen_worker)
        frozen_worker.chmod(0o755)
        compile_seed_truth_reduce(
            repo / "analysis" / "seed_truth_reduce.cpp",
            frozen_reduce_bin,
            args.calypso_source,
        )

    tasks_json = out_root / "tasks.json"
    manifest_json = out_root / "manifest.json"

    if args.resubmit_missing:
        if not tasks_json.is_file():
            raise FileNotFoundError(f"--resubmit-missing requires existing {tasks_json}")
        all_tasks = json.loads(tasks_json.read_text())
        tasks_to_run = [t for t in all_tasks if not shard_is_complete(t)]
        retry_idx = 1
        while (out_root / f"submission_retry_{retry_idx}.json").exists():
            retry_idx += 1
        suffix = f"_retry_{retry_idx}"
        active_tasks_json = out_root / f"tasks{suffix}.json"
        sub_path = submit_dir / f"jobs_phase1_seeds{suffix}.sub"
        log_prefix = f"phase1_seeds{suffix}"
        if tasks_to_run:
            active_tasks_json.write_text(json.dumps(tasks_to_run, indent=2) + "\n")
    else:
        all_tasks, manifest_meta = build_phase1_manifest(
            args.mc24_root,
            out_root,
            cond_tag=args.cond_tag,
            geom=args.geom,
            material_map=args.material_map,
            calypso_source=args.calypso_source,
            calypso_run=args.calypso_run,
            calypso_commit=args.calypso_commit,
            extract_script=frozen_extract,
            reduce_bin=frozen_reduce_bin,
            seed_cov_phi=args.seed_cov_phi,
            seed_cov_theta=args.seed_cov_theta,
        )
        for t in all_tasks:
            Path(t["output_dir"]).mkdir(parents=True, exist_ok=True)
        tasks_json.write_text(json.dumps(all_tasks, indent=2) + "\n")
        manifest_meta["run_id"] = args.run_id
        manifest_meta["created_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        manifest_meta["cond_tag"] = args.cond_tag
        manifest_meta["geom"] = args.geom
        manifest_meta["material_map"] = str(args.material_map)
        manifest_meta["calypso_source"] = str(args.calypso_source)
        manifest_meta["calypso_run"] = str(args.calypso_run)
        manifest_meta["calypso_commit"] = args.calypso_commit
        manifest_meta["seed_cov_phi"] = args.seed_cov_phi
        manifest_meta["seed_cov_theta"] = args.seed_cov_theta
        manifest_json.write_text(json.dumps(manifest_meta, indent=2) + "\n")

        tasks_to_run = all_tasks
        suffix = ""
        active_tasks_json = tasks_json
        sub_path = submit_dir / "jobs_phase1_seeds.sub"
        log_prefix = "phase1_seeds"

    schedd, top_schedds, _ = query_best_schedd(out_root, args.exclude_schedd, suffix=suffix)

    if tasks_to_run:
        write_submit_file(
            sub_path,
            executable=frozen_worker,
            tasks_json=active_tasks_json,
            n_tasks=len(tasks_to_run),
            logs_dir=logs_dir,
            log_prefix=log_prefix,
            stage_label="S09_Phase1_SeedTruth",
            cpus=1,
            memory_mb=args.memory_mb,
            disk_gb=args.disk_gb,
            flavour=args.flavour,
        )

    submission_record: dict[str, Any] = {
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "run_id": args.run_id,
        "mode": "resubmit_missing" if args.resubmit_missing else ("submit" if args.submit else "dry_run"),
        "out_root": str(out_root),
        "submit_dir": str(submit_dir),
        "schedd": schedd,
        "top_schedds": top_schedds[:5],
        "excluded_schedds": list(args.exclude_schedd),
        "selection_basis": "Minimum (TotalRunningJobs + TotalIdleJobs) among ordinary 2-digit EL9 bigbirdNN schedds",
        "tasks": len(tasks_to_run),
        "total_events": sum(t["nevents"] for t in tasks_to_run),
        "tasks_json": str(active_tasks_json) if tasks_to_run else None,
        "submit_file": str(sub_path) if tasks_to_run else None,
        "submit_bytes": sub_path.stat().st_size if tasks_to_run and sub_path.exists() else 0,
        "frozen_extract_script": str(frozen_extract),
        "frozen_worker_script": str(frozen_worker),
        "frozen_reduce_bin": str(frozen_reduce_bin),
        "submitted": False,
        "cluster_stdout": None,
    }

    if args.submit and tasks_to_run:
        res = subprocess.check_output(["condor_submit", "-name", schedd, str(sub_path)], text=True)
        submission_record["cluster_stdout"] = res.strip()
        submission_record["submitted"] = True

    sub_json = out_root / f"submission{suffix}.json"
    sub_json.write_text(json.dumps(submission_record, indent=2) + "\n")
    print(json.dumps(submission_record, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
