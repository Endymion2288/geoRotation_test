#!/usr/bin/env python3
"""Master HTCondor Preparation & Submission Launcher for MR !523 Review Fixes (V1-V5).

Generates frozen task manifests for all 5 validation arms:
  - V1 (40 jobs): 5,000 aligned MC24 events (100047 2,500 + 100048 2,500, 500 evts/shard) x 4 arms
  - V2 (12 jobs): 2,000 aligned MC24 events (100047 1,000 + 100048 1,000, 500 evts/shard) x 3 arms (4-st IFT)
  - V3 ( 3 jobs): Cross-frame POOL-to-ntuple matrix + mixed input list (100047 250, 100048 250, 110051 100 for POCA)
  - V4 ( 9 jobs): 3 archived slow events of 110051 (f05:685, f19:678, f02:666) x 3 arms (1200 s timeout)
  - V5 ( 8 jobs): 200 MC24 muon + pion/kaon/GENIE events (50 x 4 datasets) x 2 candidate arms (States+Summary writers)
  Total = 72 parallel HTCondor jobs!

Strict AFS & EOS hygiene:
  - Tiny HTCondor `.sub` files live in `~/condor/geoRotation_test/mr523_review_fixes/`.
  - ALL Condor stdout/stderr/event logs & compact JSON/NPZ results live on EOS under
    `/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/`.
  - Queries live EL9 bigbird schedds immediately before submission, hard-excludes `bigbird21.cern.ch`,
    records full schedd selection evidence in `submission_manifest.json`, and submits with
    `condor_submit -name <schedd> <sub_file>`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import subprocess
import sys
from typing import Any, Iterable, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from datasets import (  # noqa: E402
    ARM_SPECS,
    DEFAULT_AFS_SUBMIT_ROOT,
    DEFAULT_RESULTS_ROOT,
    V1_ARMS,
    V1_DATASETS,
    V2_ARMS,
    V2_DATASETS,
    V3_DATASETS,
    V4_ARMS,
    V4_SLOW_EVENTS,
    V5_ARMS,
    V5_DATASETS,
    atomic_write_json,
)

# HARD EXCLUSION: bigbird21.cern.ch rejects EOS paths and must never be selected.
HARD_EXCLUDED_SCHEDDS: frozenset[str] = frozenset({"bigbird21.cern.ch"})


def rank_el9_bigbird_schedds(
    schedd_output: str,
    exclude_schedds: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Parse `condor_status -schedd -af Name Machine TotalRunningJobs TotalIdleJobs MaxJobsRunning`
    and rank compatible EL9 bigbird schedds by lowest (running + idle), then lowest idle."""
    excluded = set(exclude_schedds) | set(HARD_EXCLUDED_SCHEDDS)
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
        if int(short[7:9]) >= 100:
            continue
        if name in excluded or machine in excluded or f"{short}.cern.ch" in excluded:
            continue
        try:
            running = int(running_s)
            idle = int(idle_s)
            cap = int(cap_s)
        except ValueError:
            continue
        if cap <= 0 or running >= cap:
            continue
        candidates.append((running + idle, idle, running, cap, name, machine))
    candidates.sort()
    return [
        {
            "name": c[4],
            "machine": c[5],
            "running": c[2],
            "idle": c[1],
            "total_load": c[0],
            "max_jobs_running": c[3],
        }
        for c in candidates
    ]


def query_live_schedd(
    results_root: Path,
    exclude_schedds: Sequence[str] = (),
) -> tuple[str, list[dict[str, Any]], str, str]:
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
    results_root.mkdir(parents=True, exist_ok=True)
    (results_root / "schedd_status.txt").write_text(load_txt, encoding="utf-8")

    ranked = rank_el9_bigbird_schedds(load_txt, exclude_schedds=exclude_schedds)
    if not ranked:
        raise RuntimeError("No compatible EL9 bigbird schedd available after excluding bigbird21.cern.ch")
    best = ranked[0]["name"]
    if best in HARD_EXCLUDED_SCHEDDS:
        raise RuntimeError(f"Refusing hard-excluded schedd: {best}")
    queue_txt = subprocess.check_output(["condor_q", "-name", best, "-totals"], text=True)
    (results_root / "schedd_queue_totals.txt").write_text(queue_txt, encoding="utf-8")
    return best, ranked, load_txt, queue_txt


def _setup_for_arm(arm: str, cand_setup: str, master_setup: str) -> str:
    return master_setup if ARM_SPECS[arm]["build_kind"] == "master" else cand_setup


def build_v1_tasks(results_root: Path, cand_setup: str, master_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for arm in V1_ARMS:
        spec = ARM_SPECS[arm]
        setup_sh = _setup_for_arm(arm, cand_setup, master_setup)
        for ds in V1_DATASETS:
            dsid = ds["dataset_id"]
            step = int(ds["shard_size"])
            total = int(ds["total_events"])
            for s_idx, skip in enumerate(range(0, total, step)):
                nev = min(step, total - skip)
                tid = f"v1_{arm}_ds{dsid}_s{s_idx:02d}"
                out_dir = results_root / "v1" / arm / f"ds{dsid}_s{s_idx:02d}"
                tasks.append(
                    {
                        "task_id": tid,
                        "stage": "V1",
                        "arm": arm,
                        "dataset_id": dsid,
                        "input_file": ds["input_file"],
                        "skip": skip,
                        "nevents": nev,
                        "setup_sh": setup_sh,
                        "reco_extra_args": list(spec["reco_extra_args"]),
                        "ntup_extra_args": list(spec["ntup_extra_args"]),
                        "output_dir": str(out_dir),
                    }
                )
    return tasks


def build_v2_tasks(results_root: Path, cand_setup: str, master_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for arm in V2_ARMS:
        spec = ARM_SPECS[arm]
        setup_sh = _setup_for_arm(arm, cand_setup, master_setup)
        for ds in V2_DATASETS:
            dsid = ds["dataset_id"]
            step = int(ds["shard_size"])
            total = int(ds["total_events"])
            for s_idx, skip in enumerate(range(0, total, step)):
                nev = min(step, total - skip)
                tid = f"v2_{arm}_ds{dsid}_s{s_idx:02d}"
                out_dir = results_root / "v2" / arm / f"ds{dsid}_s{s_idx:02d}"
                tasks.append(
                    {
                        "task_id": tid,
                        "stage": "V2",
                        "arm": arm,
                        "dataset_id": dsid,
                        "input_file": ds["input_file"],
                        "skip": skip,
                        "nevents": nev,
                        "setup_sh": setup_sh,
                        "geometry_rotation": bool(spec["geometry_rotation"]),
                        "tracking_preset": spec["tracking_preset"],
                        "run_unbiased_probe": (s_idx == 0),
                        "reco_extra_args": list(spec["reco_extra_args"]),
                        "ntup_extra_args": list(spec["ntup_extra_args"]),
                        "output_dir": str(out_dir),
                    }
                )
    return tasks


def build_v3_tasks(results_root: Path, cand_setup: str, master_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for ds in V3_DATASETS:
        dsid = ds["dataset_id"]
        tid = f"v3_crossframe_ds{dsid}"
        out_dir = results_root / "v3" / f"ds{dsid}"
        tasks.append(
            {
                "task_id": tid,
                "stage": "V3",
                "dataset_id": dsid,
                "species": ds["species"],
                "input_file": ds["input_file"],
                "skip": int(ds["skip"]),
                "nevents": int(ds["nevents"]),
                "master_setup_sh": master_setup,
                "cand_setup_sh": cand_setup,
                "output_dir": str(out_dir),
            }
        )
    return tasks


def build_v4_tasks(results_root: Path, cand_setup: str, master_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for arm in V4_ARMS:
        spec = ARM_SPECS[arm]
        setup_sh = _setup_for_arm(arm, cand_setup, master_setup)
        for ev in V4_SLOW_EVENTS:
            etag = ev["event_tag"]
            tid = f"v4_{arm}_{etag}"
            out_dir = results_root / "v4" / arm / etag
            tasks.append(
                {
                    "task_id": tid,
                    "stage": "V4",
                    "arm": arm,
                    "event_tag": etag,
                    "dataset_id": ev["dataset_id"],
                    "file_id": ev["file_id"],
                    "input_file": ev["input_file"],
                    "source_entry": int(ev["source_entry"]),
                    "timeout_s": 1200,
                    "setup_sh": setup_sh,
                    "reco_extra_args": list(spec["reco_extra_args"]),
                    "output_dir": str(out_dir),
                }
            )
    return tasks


def build_v5_tasks(results_root: Path, cand_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for arm in V5_ARMS:
        spec = ARM_SPECS[arm]
        for ds in V5_DATASETS:
            dsid = ds["dataset_id"]
            tid = f"v5_{arm}_ds{dsid}"
            out_dir = results_root / "v5" / arm / f"ds{dsid}"
            tasks.append(
                {
                    "task_id": tid,
                    "stage": "V5",
                    "arm": arm,
                    "dataset_id": dsid,
                    "species": ds["species"],
                    "input_file": ds["input_file"],
                    "skip": int(ds["skip"]),
                    "nevents": int(ds["nevents"]),
                    "geometry_rotation": bool(spec["geometry_rotation"]),
                    "tracking_preset": spec["tracking_preset"],
                    "setup_sh": cand_setup,
                    "output_dir": str(out_dir),
                }
            )
    return tasks


def write_and_maybe_submit_cluster(
    *,
    stage_name: str,
    worker_script: Path,
    tasks: list[dict[str, Any]],
    results_root: Path,
    afs_submit_root: Path,
    flavour: str,
    request_cpus: int,
    request_memory_mb: int,
    request_disk_gb: int,
    schedd: str | None,
    do_submit: bool,
    afs_event_log: bool,
) -> dict[str, Any]:
    batches_dir = results_root / "batches"
    eos_logs_dir = results_root / "logs" / stage_name
    batches_dir.mkdir(parents=True, exist_ok=True)
    eos_logs_dir.mkdir(parents=True, exist_ok=True)
    afs_submit_root.mkdir(parents=True, exist_ok=True)

    for t in tasks:
        Path(t["output_dir"]).mkdir(parents=True, exist_ok=True)

    tasks_json = batches_dir / f"tasks_{stage_name}.json"
    atomic_write_json(tasks_json, tasks)

    if afs_event_log:
        afs_meta_dir = afs_submit_root / "meta_logs"
        afs_meta_dir.mkdir(parents=True, exist_ok=True)
        condor_out = f"{afs_meta_dir}/{stage_name}.$(Cluster).$(Process).meta.out"
        condor_err = f"{afs_meta_dir}/{stage_name}.$(Cluster).$(Process).meta.err"
        event_log_path = afs_meta_dir / f"{stage_name}.events.log"
    else:
        condor_out = f"{eos_logs_dir}/{stage_name}.$(Cluster).$(Process).condor.out"
        condor_err = f"{eos_logs_dir}/{stage_name}.$(Cluster).$(Process).condor.err"
        event_log_path = eos_logs_dir / f"{stage_name}.events.log"

    # Tiny AFS dispatcher wrapper (~350 B) guarantees schedd never hits EOS spool issues
    # while streaming 100% of worker stdout/stderr directly into EOS logs.
    dispatch_sh = afs_submit_root / "dispatch.sh"
    dispatch_sh.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'WORKER="$1"; TASKS="$2"; STAGE="$3"; CLUSTER="$4"; PROC="$5"; EOS_LOG_DIR="$6"\n'
        'mkdir -p "$EOS_LOG_DIR"\n'
        'exec > "${EOS_LOG_DIR}/${STAGE}.${CLUSTER}.${PROC}.out" 2> "${EOS_LOG_DIR}/${STAGE}.${CLUSTER}.${PROC}.err"\n'
        'exec "$WORKER" "$TASKS" "$PROC"\n',
        encoding="utf-8",
    )
    dispatch_sh.chmod(0o755)

    sub_file = afs_submit_root / f"mr523_{stage_name}.sub"
    sub_text = (
        f"universe = vanilla\n"
        f"initialdir = {afs_submit_root}\n"
        f"executable = {dispatch_sh}\n"
        f"arguments = {worker_script} {tasks_json} {stage_name} $(Cluster) $(Process) {eos_logs_dir}\n"
        f"request_cpus = {int(request_cpus)}\n"
        f"request_memory = {int(request_memory_mb)}MB\n"
        f"request_disk = {int(request_disk_gb)}GB\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "{flavour}"\n'
        f'+GeoRotationStage = "MR523_ReviewFixes_{stage_name}"\n'
        f"getenv = False\n"
        f"should_transfer_files = NO\n"
        f'environment = "CCACHE_DISABLE=1 HOME={Path.home()}"\n'
        f"output = {condor_out}\n"
        f"error = {condor_err}\n"
        f"log = {event_log_path}\n"
        f"queue {len(tasks)}\n"
    )
    sub_file.write_text(sub_text, encoding="utf-8")

    cluster_id = None
    submit_stdout = None
    if do_submit and tasks:
        if not schedd:
            raise RuntimeError("schedd must be resolved before submission")
        submit_stdout = subprocess.check_output(
            ["condor_submit", "-name", schedd, str(sub_file)],
            text=True,
        ).strip()
        for tok in submit_stdout.split():
            if tok.endswith(".") and tok[:-1].isdigit():
                cluster_id = int(tok[:-1])
                break

    return {
        "stage": stage_name,
        "n_jobs": len(tasks),
        "flavour": flavour,
        "request_cpus": request_cpus,
        "request_memory_mb": request_memory_mb,
        "request_disk_gb": request_disk_gb,
        "worker_script": str(worker_script),
        "tasks_json": str(tasks_json),
        "submit_file": str(sub_file),
        "submit_file_bytes": sub_file.stat().st_size,
        "eos_logs_dir": str(eos_logs_dir),
        "event_log": str(event_log_path),
        "schedd": schedd,
        "cluster_id": cluster_id,
        "submit_stdout": submit_stdout,
        "submitted": bool(do_submit and tasks),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare and submit MR !523 V1-V5 HTCondor validation clusters.")
    parser.add_argument("--mode", choices=["dry-run", "submit"], default="dry-run")
    parser.add_argument("--cand-setup", default="<CANDIDATE_SETUP_SH_TBD>", help="Verified EOS Candidate setup.sh path")
    parser.add_argument("--master-setup", default="<MASTER_SETUP_SH_TBD>", help="Verified EOS Master dbe925de setup.sh path")
    parser.add_argument("--results-root", type=Path, default=DEFAULT_RESULTS_ROOT)
    parser.add_argument("--afs-submit-root", type=Path, default=DEFAULT_AFS_SUBMIT_ROOT)
    parser.add_argument("--stages", nargs="+", default=["v1", "v2", "v3", "v4", "v5"], choices=["v1", "v2", "v3", "v4", "v5"])
    parser.add_argument("--exclude-schedd", action="append", default=[])
    parser.add_argument("--force-schedd", default="", help="Optional explicit schedd override (still refuses bigbird21)")
    parser.add_argument(
        "--eos-event-log",
        action="store_true",
        help="Put Condor's internal .events.log on EOS instead of tiny AFS meta_logs/ (default uses AFS for lock safety while worker stdout/stderr always stream to EOS)",
    )
    args = parser.parse_args()
    afs_event_log = not args.eos_event_log

    do_submit = args.mode == "submit"
    if do_submit:
        for label, p_str in (("cand-setup", args.cand_setup), ("master-setup", args.master_setup)):
            p = Path(p_str)
            if not p.is_file():
                raise SystemExit(f"ERROR: --{label} does not exist: {p}")

    schedd: str | None = None
    ranked_schedds: list[dict[str, Any]] = []
    queue_totals: str | None = None
    schedd_query_utc: str | None = None

    if do_submit:
        schedd_query_utc = datetime.now(timezone.utc).isoformat()
        schedd, ranked_schedds, _, queue_totals = query_live_schedd(
            args.results_root, exclude_schedds=args.exclude_schedd
        )
        if args.force_schedd:
            if args.force_schedd in HARD_EXCLUDED_SCHEDDS:
                raise SystemExit(f"ERROR: Refusing hard-excluded schedd {args.force_schedd}")
            schedd = args.force_schedd
            queue_totals = subprocess.check_output(["condor_q", "-name", schedd, "-totals"], text=True)

    stage_builders = {
        "v1": (
            SCRIPT_DIR / "worker_v1.sh",
            build_v1_tasks(args.results_root, args.cand_setup, args.master_setup),
            {"flavour": "longlunch", "request_cpus": 1, "request_memory_mb": 4500, "request_disk_gb": 12},
        ),
        "v2": (
            SCRIPT_DIR / "worker_v2.sh",
            build_v2_tasks(args.results_root, args.cand_setup, args.master_setup),
            {"flavour": "longlunch", "request_cpus": 1, "request_memory_mb": 4500, "request_disk_gb": 12},
        ),
        "v3": (
            SCRIPT_DIR / "worker_v3.sh",
            build_v3_tasks(args.results_root, args.cand_setup, args.master_setup),
            {"flavour": "workday", "request_cpus": 1, "request_memory_mb": 4500, "request_disk_gb": 12},
        ),
        "v4": (
            SCRIPT_DIR / "worker_v4.sh",
            build_v4_tasks(args.results_root, args.cand_setup, args.master_setup),
            {"flavour": "longlunch", "request_cpus": 1, "request_memory_mb": 6000, "request_disk_gb": 8},
        ),
        "v5": (
            SCRIPT_DIR / "worker_v5.sh",
            build_v5_tasks(args.results_root, args.cand_setup),
            {"flavour": "microcentury", "request_cpus": 1, "request_memory_mb": 4500, "request_disk_gb": 8},
        ),
    }

    cluster_records: list[dict[str, Any]] = []
    for st in args.stages:
        worker, tasks, res = stage_builders[st]
        rec = write_and_maybe_submit_cluster(
            stage_name=st,
            worker_script=worker,
            tasks=tasks,
            results_root=args.results_root,
            afs_submit_root=args.afs_submit_root,
            schedd=schedd,
            do_submit=do_submit,
            afs_event_log=afs_event_log,
            **res,
        )
        cluster_records.append(rec)

    manifest = {
        "schema_version": "mr523_condor_submission_manifest_v1",
        "mode": args.mode,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "submit_host": socket.gethostname(),
        "cand_setup_sh": args.cand_setup,
        "master_setup_sh": args.master_setup,
        "results_root": str(args.results_root),
        "afs_submit_root": str(args.afs_submit_root),
        "aggregator_script": str(REPO_ROOT / "analysis" / "mr523_validation_report.py"),
        "schedd_selection": {
            "query_utc": schedd_query_utc,
            "selected_schedd": schedd,
            "selection_criterion": "Lowest (TotalRunningJobs + TotalIdleJobs), tie-break lowest TotalIdleJobs, among EL9 bigbird schedds with Running < MaxJobsRunning, hard-excluding bigbird21.cern.ch",
            "hard_excluded": sorted(HARD_EXCLUDED_SCHEDDS),
            "top_candidates": ranked_schedds[:8],
            "selected_queue_totals": queue_totals.strip() if queue_totals else None,
        },
        "total_jobs": sum(r["n_jobs"] for r in cluster_records),
        "clusters": cluster_records,
    }

    manifest_name = "submission_manifest.json" if do_submit else "dryrun_manifest.json"
    manifest_path = args.results_root / manifest_name
    atomic_write_json(manifest_path, manifest)
    print(json.dumps(manifest, indent=2))
    print(f"\n[submit_mr523_validation] Manifest written -> {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
