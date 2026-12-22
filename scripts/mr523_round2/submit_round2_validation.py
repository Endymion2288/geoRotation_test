#!/usr/bin/env python3
"""Master HTCondor Preparation & Submission Launcher for MR !523 Round-2 (Stages 2-5).

Generates frozen task manifests & HTCondor submit templates for all 7 Round-2 clusters:
  - stage2_timing  ( 1 job ): Same-worker matched timing (100 evts x 5 arms x 1 cold + 5 warm + 1 per-event pass)
  - stage3_ablation(18 jobs): Single-factor A0..A5 ablation (9 arms x 2 datasets, covering 30 discordant + 500 control + 5k)
  - stage4_v1_3st  (20 jobs): 5,000 events (20 shards x 250 evts) x ALL 5 arms event-matched on same worker (3-st)
  - stage4_v2_4st  ( 8 jobs): 2,000 events ( 8 shards x 250 evts) x ALL 5 arms event-matched on same worker (4-st + 3-st)
  - stage5_mt      ( 2 jobs): 200-event AthenaMT determinism (NumThreads=0 vs 4, 4 CPUs) in cand_unrot_legacy & cand_rot_tuned
  - stage5_v3      ( 3 jobs): Cross-frame POOL-to-ntuple, mixed input, POCA & §2.5d NtupleDumper indexing (100047/100048/110051)
  - stage5_v5      ( 8 jobs): 200-event diagnostic writers & §2.2 ns->c*t [mm] time closure (4 ds x 50 evts x 2 arms)
  Total = 60 HTCondor jobs.

Default `--mode dry-run` ONLY prepares task JSONs and submit files and NEVER calls `condor_submit`.
Use `--mode submit` ONLY after Stage 1 build & CTest pass 100%.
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

from config import (  # noqa: E402
    ABLATION_LADDER,
    ALL_FIVE_ARMS,
    ANALYSIS_DIR,
    ARM_SPECS,
    DATASET_RDO_MAP,
    DEFAULT_AFS_SUBMIT_ROOT,
    DEFAULT_CAND_SETUP,
    DEFAULT_MASTER_SETUP,
    DEFAULT_RESULTS_ROOT,
    FINAL_SHA,
    MASTER_SHA,
    RDO_100047,
    STAGE5_MT_ARMS,
    STAGE5_MT_NEVENTS,
    V1_DATASETS,
    V2_DATASETS,
    V3_DATASETS,
    V5_ARMS,
    V5_DATASETS,
    atomic_write_json,
)

# HARD EXCLUSIONS:
# - bigbird21.cern.ch rejects EOS paths.
# - bigbird24.cern.ch & bigbird103.cern.ch are EosSubmit-only and reject AFS submit paths.
HARD_EXCLUDED_SCHEDDS: frozenset[str] = frozenset({
    "bigbird21.cern.ch",
    "bigbird24.cern.ch",
    "bigbird103.cern.ch",
})

ALL_STAGES: tuple[str, ...] = (
    "stage2_timing",
    "stage3_ablation",
    "stage4_v1_3st",
    "stage4_v2_4st",
    "stage5_mt",
    "stage5_mt_isolated",
    "stage5_v3",
    "stage5_v5",
)


def rank_el9_bigbird_schedds(
    schedd_output: str,
    exclude_schedds: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Parse `condor_status -schedd -af Name Machine TotalRunningJobs TotalIdleJobs MaxJobsRunning`
    and rank compatible EL9 bigbird schedds by lowest idle, then lowest (running + idle)."""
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
        candidates.append((idle, running + idle, running, cap, name, machine))
    candidates.sort()
    return [
        {
            "name": c[4],
            "machine": c[5],
            "idle": c[0],
            "running": c[2],
            "total_load": c[1],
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


def build_stage2_timing_tasks(results_root: Path, cand_setup: str, master_setup: str) -> list[dict[str, Any]]:
    return [
        {
            "task_id": "stage2_timing_matched_100evts",
            "stage": "stage2_timing",
            "input_file": RDO_100047,
            "nevents": 100,
            "warm_rounds": 5,
            "arms": list(ALL_FIVE_ARMS),
            "master_setup_sh": master_setup,
            "cand_setup_sh": cand_setup,
            "output_dir": str(results_root / "stage2_timing"),
        }
    ]


def build_stage3_ablation_tasks(results_root: Path, cand_setup: str, master_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for arm_spec in ABLATION_LADDER:
        arm_id = arm_spec["arm_id"]
        setup_sh = master_setup if arm_spec["build_kind"] == "master" else cand_setup
        for dsid in ("100047", "100048"):
            tid = f"stage3_{arm_id}_ds{dsid}"
            out_dir = results_root / "stage3_ablation" / arm_id / f"ds{dsid}"
            tasks.append(
                {
                    "task_id": tid,
                    "stage": "stage3_ablation",
                    "arm": arm_id,
                    "mode": arm_spec["mode"],
                    "dataset_id": dsid,
                    "input_file": DATASET_RDO_MAP[dsid],
                    "skip": 0,
                    "nevents": 2500,
                    "geometry_rotation": bool(arm_spec["geometry_rotation"]),
                    "setup_sh": setup_sh,
                    "reco_extra_args": list(arm_spec["reco_extra_args"]),
                    "ntup_extra_args": list(arm_spec["ntup_extra_args"]),
                    "ablation_overrides": dict(arm_spec["ablation_overrides"]),
                    "output_dir": str(out_dir),
                }
            )
    return tasks


def build_stage4_v1_tasks(results_root: Path, cand_setup: str, master_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    stage_root = results_root / "stage4_v1_3st"
    for ds in V1_DATASETS:
        dsid = ds["dataset_id"]
        step = int(ds["shard_size"])
        total = int(ds["total_events"])
        for s_idx, skip in enumerate(range(0, total, step)):
            nev = min(step, total - skip)
            shard_tag = f"ds{dsid}_s{s_idx:02d}"
            tasks.append(
                {
                    "task_id": f"stage4_v1_{shard_tag}",
                    "stage": "stage4_v1_3st",
                    "dataset_id": dsid,
                    "shard_tag": shard_tag,
                    "input_file": ds["input_file"],
                    "skip": skip,
                    "nevents": nev,
                    "arms": list(ALL_FIVE_ARMS),
                    "master_setup_sh": master_setup,
                    "cand_setup_sh": cand_setup,
                    "stage_root": str(stage_root),
                    "output_dir": str(stage_root),
                }
            )
    return tasks


def build_stage4_v2_tasks(results_root: Path, cand_setup: str, master_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    stage_root = results_root / "stage4_v2_4st"
    for ds in V2_DATASETS:
        dsid = ds["dataset_id"]
        step = int(ds["shard_size"])
        total = int(ds["total_events"])
        for s_idx, skip in enumerate(range(0, total, step)):
            nev = min(step, total - skip)
            shard_tag = f"ds{dsid}_s{s_idx:02d}"
            tasks.append(
                {
                    "task_id": f"stage4_v2_{shard_tag}",
                    "stage": "stage4_v2_4st",
                    "dataset_id": dsid,
                    "shard_tag": shard_tag,
                    "input_file": ds["input_file"],
                    "skip": skip,
                    "nevents": nev,
                    "run_unbiased_probe": (s_idx == 0),
                    "arms": list(ALL_FIVE_ARMS),
                    "master_setup_sh": master_setup,
                    "cand_setup_sh": cand_setup,
                    "stage_root": str(stage_root),
                    "output_dir": str(stage_root),
                }
            )
    return tasks


def build_stage5_mt_tasks(results_root: Path, cand_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for arm in STAGE5_MT_ARMS:
        spec = ARM_SPECS[arm]
        tasks.append(
            {
                "task_id": f"stage5_mt_{arm}_200evts",
                "stage": "stage5_mt",
                "arm": arm,
                "dataset_id": "100047",
                "input_file": RDO_100047,
                "skip": 0,
                "nevents": STAGE5_MT_NEVENTS,
                "geometry_rotation": bool(spec["geometry_rotation"]),
                "tracking_preset": spec["tracking_preset"],
                "setup_sh": cand_setup,
                "output_dir": str(results_root / "stage5_mt" / arm),
            }
        )
    return tasks


def build_stage5_mt_isolated_tasks(
    results_root: Path, cand_setup: str, master_setup: str
) -> list[dict[str, Any]]:
    return [
        {
            "task_id": "stage5_mt_isolated_200evts",
            "stage": "stage5_mt_isolated",
            "dataset_id": "100047",
            "input_file": RDO_100047,
            "skip": 0,
            "nevents": STAGE5_MT_NEVENTS,
            "master_setup_sh": master_setup,
            "cand_setup_sh": cand_setup,
            "output_dir": str(results_root / "stage5_mt_isolated"),
        }
    ]


def build_stage5_v3_tasks(results_root: Path, cand_setup: str, master_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for ds in V3_DATASETS:
        dsid = ds["dataset_id"]
        tasks.append(
            {
                "task_id": f"stage5_v3_ds{dsid}",
                "stage": "stage5_v3",
                "dataset_id": dsid,
                "species": ds["species"],
                "input_file": ds["input_file"],
                "skip": int(ds["skip"]),
                "nevents": int(ds["nevents"]),
                "master_setup_sh": master_setup,
                "cand_setup_sh": cand_setup,
                "output_dir": str(results_root / "stage5_v3" / f"ds{dsid}"),
            }
        )
    return tasks


def build_stage5_v5_tasks(results_root: Path, cand_setup: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for arm in V5_ARMS:
        spec = ARM_SPECS[arm]
        for ds in V5_DATASETS:
            dsid = ds["dataset_id"]
            tasks.append(
                {
                    "task_id": f"stage5_v5_{arm}_ds{dsid}",
                    "stage": "stage5_v5",
                    "arm": arm,
                    "dataset_id": dsid,
                    "species": ds["species"],
                    "input_file": ds["input_file"],
                    "skip": int(ds["skip"]),
                    "nevents": int(ds["nevents"]),
                    "geometry_rotation": bool(spec["geometry_rotation"]),
                    "tracking_preset": spec["tracking_preset"],
                    "setup_sh": cand_setup,
                    "output_dir": str(results_root / "stage5_v5" / arm / f"ds{dsid}"),
                }
            )
    return tasks


def _submit_with_fallback(
    sub_file: Path,
    candidate_schedds: list[str],
    rejected_schedds: list[dict[str, str]],
) -> tuple[str, int | None, str]:
    """Submit `sub_file` to the first compatible EL9 bigbird schedd, falling back cleanly
    to the next ranked schedd if one rejects AFS/EosSubmit paths or fails submission."""
    last_err = ""
    while candidate_schedds:
        schedd = candidate_schedds[0]
        proc = subprocess.run(
            ["condor_submit", "-name", schedd, str(sub_file)],
            text=True,
            capture_output=True,
        )
        if proc.returncode == 0:
            submit_stdout = proc.stdout.strip()
            cluster_id = None
            for tok in submit_stdout.split():
                if tok.endswith(".") and tok[:-1].isdigit():
                    cluster_id = int(tok[:-1])
                    break
            return schedd, cluster_id, submit_stdout
        reason = (proc.stderr or proc.stdout or f"rc={proc.returncode}").strip()
        last_err = f"{schedd}: {reason}"
        rejected_schedds.append({"schedd": schedd, "reason": reason[:400]})
        print(
            f"[submit_round2_validation] WARNING: schedd {schedd} rejected {sub_file.name}: {reason}; "
            "falling back to next lowest-load EL9 bigbird schedd.",
            file=sys.stderr,
        )
        candidate_schedds.pop(0)
    raise RuntimeError(f"All candidate EL9 bigbird schedds rejected {sub_file}: {last_err}")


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
    candidate_schedds: list[str],
    rejected_schedds: list[dict[str, str]],
    do_submit: bool,
) -> dict[str, Any]:
    batches_dir = results_root / "batches"
    eos_logs_dir = results_root / "logs" / stage_name
    afs_meta_dir = afs_submit_root / "meta_logs"
    batches_dir.mkdir(parents=True, exist_ok=True)
    eos_logs_dir.mkdir(parents=True, exist_ok=True)
    afs_submit_root.mkdir(parents=True, exist_ok=True)
    afs_meta_dir.mkdir(parents=True, exist_ok=True)

    for t in tasks:
        Path(t["output_dir"]).mkdir(parents=True, exist_ok=True)

    tasks_json = batches_dir / f"tasks_{stage_name}.json"
    atomic_write_json(tasks_json, tasks)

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

    condor_out = f"{afs_meta_dir}/{stage_name}.$(Cluster).$(Process).meta.out"
    condor_err = f"{afs_meta_dir}/{stage_name}.$(Cluster).$(Process).meta.err"
    event_log_path = afs_meta_dir / f"{stage_name}.events.log"

    sub_file = afs_submit_root / f"mr523_r2_{stage_name}.sub"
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
        f'+GeoRotationStage = "MR523_Round2_{stage_name}"\n'
        f"getenv = False\n"
        f"should_transfer_files = NO\n"
        f'environment = "CCACHE_DISABLE=1 PYTHONDONTWRITEBYTECODE=1 HOME={Path.home()}"\n'
        f"output = {condor_out}\n"
        f"error = {condor_err}\n"
        f"log = {event_log_path}\n"
        f"queue {len(tasks)}\n"
    )
    sub_file.write_text(sub_text, encoding="utf-8")

    used_schedd: str | None = None
    cluster_id = None
    submit_stdout = None
    if do_submit and tasks:
        if not candidate_schedds:
            raise RuntimeError("No candidate EL9 bigbird schedds available before submission")
        used_schedd, cluster_id, submit_stdout = _submit_with_fallback(
            sub_file, candidate_schedds, rejected_schedds
        )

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
        "schedd": used_schedd,
        "cluster_id": cluster_id,
        "submit_stdout": submit_stdout,
        "submitted": bool(do_submit and tasks),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Prepare (dry-run) or submit MR !523 Round-2 HTCondor validation Stages 2-5."
    )
    parser.add_argument("--mode", choices=["dry-run", "submit"], default="dry-run")
    parser.add_argument("--cand-setup", default=DEFAULT_CAND_SETUP)
    parser.add_argument("--master-setup", default=DEFAULT_MASTER_SETUP)
    parser.add_argument("--results-root", type=Path, default=DEFAULT_RESULTS_ROOT)
    parser.add_argument("--afs-submit-root", type=Path, default=DEFAULT_AFS_SUBMIT_ROOT)
    parser.add_argument("--stages", nargs="+", default=list(ALL_STAGES), choices=list(ALL_STAGES))
    parser.add_argument("--exclude-schedd", action="append", default=[])
    parser.add_argument("--force-schedd", default="")
    parser.add_argument(
        "--merge-existing-manifest",
        action="store_true",
        help="Merge newly submitted clusters into existing submission_manifest.json instead of overwriting prior stages.",
    )
    args = parser.parse_args(argv)

    do_submit = args.mode == "submit"
    if do_submit:
        for label, p_str in (("cand-setup", args.cand_setup), ("master-setup", args.master_setup)):
            p = Path(p_str)
            if not p.is_file():
                raise SystemExit(f"ERROR: --{label} does not exist yet: {p}")

    schedd: str | None = None
    ranked_schedds: list[dict[str, Any]] = []
    candidate_schedds: list[str] = []
    rejected_schedds: list[dict[str, str]] = []
    queue_totals: str | None = None
    schedd_query_utc: str | None = None

    if do_submit:
        schedd_query_utc = datetime.now(timezone.utc).isoformat()
        schedd, ranked_schedds, _, queue_totals = query_live_schedd(
            args.results_root, exclude_schedds=args.exclude_schedd
        )
        candidate_schedds = [r["name"] for r in ranked_schedds]
        if args.force_schedd:
            if args.force_schedd in HARD_EXCLUDED_SCHEDDS:
                raise SystemExit(f"ERROR: Refusing hard-excluded schedd {args.force_schedd}")
            schedd = args.force_schedd
            candidate_schedds = [schedd] + [s for s in candidate_schedds if s != schedd]
            queue_totals = subprocess.check_output(["condor_q", "-name", schedd, "-totals"], text=True)

    stage_builders = {
        "stage2_timing": (
            SCRIPT_DIR / "worker_stage2_timing.sh",
            build_stage2_timing_tasks(args.results_root, args.cand_setup, args.master_setup),
            {"flavour": "workday", "request_cpus": 1, "request_memory_mb": 6000, "request_disk_gb": 15},
        ),
        "stage3_ablation": (
            SCRIPT_DIR / "worker_stage3_ablation.sh",
            build_stage3_ablation_tasks(args.results_root, args.cand_setup, args.master_setup),
            {"flavour": "workday", "request_cpus": 1, "request_memory_mb": 5000, "request_disk_gb": 20},
        ),
        "stage4_v1_3st": (
            SCRIPT_DIR / "worker_stage4_v1.sh",
            build_stage4_v1_tasks(args.results_root, args.cand_setup, args.master_setup),
            {"flavour": "workday", "request_cpus": 1, "request_memory_mb": 5000, "request_disk_gb": 20},
        ),
        "stage4_v2_4st": (
            SCRIPT_DIR / "worker_stage4_v2.sh",
            build_stage4_v2_tasks(args.results_root, args.cand_setup, args.master_setup),
            {"flavour": "workday", "request_cpus": 1, "request_memory_mb": 5000, "request_disk_gb": 20},
        ),
        "stage5_mt": (
            SCRIPT_DIR / "worker_stage5_mt.sh",
            build_stage5_mt_tasks(args.results_root, args.cand_setup),
            {"flavour": "workday", "request_cpus": 4, "request_memory_mb": 8000, "request_disk_gb": 15},
        ),
        "stage5_mt_isolated": (
            SCRIPT_DIR / "worker_stage5_mt_isolated.sh",
            build_stage5_mt_isolated_tasks(args.results_root, args.cand_setup, args.master_setup),
            {"flavour": "longlunch", "request_cpus": 4, "request_memory_mb": 8000, "request_disk_gb": 15},
        ),
        "stage5_v3": (
            SCRIPT_DIR / "worker_stage5_v3.sh",
            build_stage5_v3_tasks(args.results_root, args.cand_setup, args.master_setup),
            {"flavour": "workday", "request_cpus": 1, "request_memory_mb": 5000, "request_disk_gb": 20},
        ),
        "stage5_v5": (
            SCRIPT_DIR / "worker_stage5_v5.sh",
            build_stage5_v5_tasks(args.results_root, args.cand_setup),
            {"flavour": "longlunch", "request_cpus": 1, "request_memory_mb": 5000, "request_disk_gb": 10},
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
            candidate_schedds=candidate_schedds,
            rejected_schedds=rejected_schedds,
            do_submit=do_submit,
            **res,
        )
        cluster_records.append(rec)

    if do_submit and cluster_records and cluster_records[0]["schedd"]:
        final_schedd = cluster_records[0]["schedd"]
        if final_schedd != schedd:
            schedd = final_schedd
            queue_totals = subprocess.check_output(["condor_q", "-name", schedd, "-totals"], text=True)
            (args.results_root / "schedd_queue_totals.txt").write_text(queue_totals, encoding="utf-8")

    manifest = {
        "schema_version": "mr523_round2_condor_manifest_v1",
        "mode": args.mode,
        "final_sha": FINAL_SHA,
        "master_sha": MASTER_SHA,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "submit_host": socket.gethostname(),
        "cand_setup_sh": args.cand_setup,
        "master_setup_sh": args.master_setup,
        "results_root": str(args.results_root),
        "afs_submit_root": str(args.afs_submit_root),
        "aggregator_script": str(ANALYSIS_DIR / "aggregate_and_plot.py"),
        "schedd_selection": {
            "query_utc": schedd_query_utc,
            "selected_schedd": schedd,
            "selection_criterion": "Lowest TotalIdleJobs, tie-break lowest (TotalRunningJobs + TotalIdleJobs), among AFS-compatible EL9 bigbird schedds with Running < MaxJobsRunning, hard-excluding bigbird21/24/103 with automatic runtime fallback on AFS/EosSubmit rejection",
            "hard_excluded": sorted(HARD_EXCLUDED_SCHEDDS),
            "rejected_during_submit": rejected_schedds,
            "top_candidates": ranked_schedds[:8],
            "selected_queue_totals": queue_totals.strip() if queue_totals else None,
        },
        "total_jobs": sum(r["n_jobs"] for r in cluster_records),
        "clusters": cluster_records,
    }

    manifest_name = "submission_manifest.json" if do_submit else "dryrun_manifest.json"
    manifest_path = args.results_root / manifest_name
    if args.merge_existing_manifest and manifest_path.is_file():
        prev = json.loads(manifest_path.read_text(encoding="utf-8"))
        by_stage = {c["stage"]: c for c in prev.get("clusters", [])}
        for c in cluster_records:
            by_stage[c["stage"]] = c
        merged_clusters = [by_stage[st] for st in ALL_STAGES if st in by_stage]
        prev["clusters"] = merged_clusters
        prev["total_jobs"] = sum(c["n_jobs"] for c in merged_clusters)
        prev["last_updated_utc"] = datetime.now(timezone.utc).isoformat()
        prev.setdefault("followup_submissions", []).append(
            {
                "timestamp_utc": manifest["timestamp_utc"],
                "stages": list(args.stages),
                "schedd_selection": manifest["schedd_selection"],
                "clusters": cluster_records,
            }
        )
        manifest = prev
    atomic_write_json(manifest_path, manifest)
    print(json.dumps(manifest, indent=2))
    print(f"\n[submit_round2_validation] Manifest written -> {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
