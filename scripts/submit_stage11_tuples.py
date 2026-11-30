#!/usr/bin/env python3
"""HTCondor batch generator & submitter for Stage 11 Shared Compact Tuples (S11-B0/B1/B2).

Guarantees:
  - Queries live `condor_status -schedd` and `condor_q -name <schedd> -totals` before submitting.
  - HARD-EXCLUDES `bigbird21.cern.ch` (EOS mount failure) and `bigbird20.cern.ch` (Wave 4 isolation!).
  - Primary Stage 11 schedd is `bigbird22.cern.ch` (fallback `bigbird16.cern.ch`).
  - Lightweight `.sub` files ONLY in `~/condor/geoRotation_test/stage11_physics_tasks/{batch_b0_smoke,batch_b1_muon,batch_b2_dp}/`.
  - Compact Zstd ROOTs & 9-layer TH1 JSONs strictly in `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples/`.
  - Supports `--batch b0|b1|b2`, `--dry-run`, `--submit`, and idempotent `--resubmit-missing`.
  - Logs live schedd query, ranked candidates, submit files, and cluster IDs into `condor_manifest.json`.
"""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs.stage11_arm_configs import (  # noqa: E402
    ARM_ID_TO_INT,
    STAGE11_ARM_GROUPS,
    generate_stage11_matrix,
)

HARD_EXCLUDED_SCHEDDS: frozenset[str] = frozenset({"bigbird21.cern.ch", "bigbird20.cern.ch"})
PRIMARY_STAGE11_SCHEDD = "bigbird22.cern.ch"
FALLBACK_STAGE11_SCHEDD = "bigbird16.cern.ch"

DEFAULT_SAMPLES_JSON = REPO_ROOT / "configs" / "stage11_samples.json"
DEFAULT_RESULTS_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples")
DEFAULT_SUBMIT_ROOT = Path.home() / "condor" / "geoRotation_test" / "stage11_physics_tasks"

BATCH_SUBDIRS: dict[str, str] = {
    "b0": "batch_b0_smoke",
    "b1": "batch_b1_muon",
    "b2": "batch_b2_dp",
}


def rank_stage11_schedds(
    schedd_output: str,
    exclude_schedds: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Parse `condor_status -schedd` and rank compatible EL9 2-digit bigbird schedds.

    HARD-EXCLUDES `bigbird21.cern.ch` (EOS incompatible) and `bigbird20.cern.ch` (Wave 4).
    """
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
        if name in excluded or machine in excluded or f"{short}.cern.ch" in excluded:
            continue
        try:
            running = int(running_s)
            idle = int(idle_s)
            cap = int(cap_s)
        except ValueError:
            continue
        if cap <= 0:
            continue
        candidates.append((running + idle, idle, running, cap, name, machine))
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


def select_stage11_schedd(
    out_dir: Path,
    *,
    preferred_schedd: str = PRIMARY_STAGE11_SCHEDD,
    exclude_schedds: Sequence[str] = (),
    suffix: str = "",
) -> tuple[str, list[dict[str, Any]]]:
    """Query live Condor schedds, verify preferred schedd health, and log to disk."""
    load_txt = subprocess.check_output(
        ["condor_status", "-schedd", "-af", "Name", "Machine", "TotalRunningJobs", "TotalIdleJobs", "MaxJobsRunning"],
        text=True,
    )
    (out_dir / f"schedd_load{suffix}.txt").write_text(load_txt)
    ranked = rank_stage11_schedds(load_txt, exclude_schedds=exclude_schedds)
    if not ranked:
        raise RuntimeError("No compatible Stage 11 schedd available after excluding bigbird21 & bigbird20")
    by_name = {c["name"]: c for c in ranked}

    if preferred_schedd in HARD_EXCLUDED_SCHEDDS:
        raise RuntimeError(f"Refusing hard-excluded schedd {preferred_schedd}")

    chosen = None
    if preferred_schedd in by_name and by_name[preferred_schedd]["idle"] < 5000:
        chosen = preferred_schedd
    elif FALLBACK_STAGE11_SCHEDD in by_name and by_name[FALLBACK_STAGE11_SCHEDD]["idle"] < 5000:
        chosen = FALLBACK_STAGE11_SCHEDD
    else:
        chosen = ranked[0]["name"]

    if chosen in HARD_EXCLUDED_SCHEDDS:
        raise RuntimeError(f"Refusing hard-excluded schedd {chosen}")

    queue_txt = subprocess.check_output(["condor_q", "-name", chosen, "-totals"], text=True)
    (out_dir / f"schedd_queue{suffix}.txt").write_text(queue_txt)
    return chosen, ranked


def _make_task(
    *,
    batch_id: str,
    ds: Mapping[str, Any],
    fspec: Mapping[str, Any],
    arm_group: str,
    skip_events: int,
    nevents: int,
    chunk_idx: int,
    write_wafer18: bool,
    wafer18_arms: Sequence[str],
    flavour: str,
    memory_mb: int,
    disk_gb: int,
    samples: Mapping[str, Any],
    results_root: Path,
    frozen_code_dir: Path,
    reduce_bin: Path,
    matrix: Mapping[str, Any],
) -> dict[str, Any]:
    arm_ids = list(STAGE11_ARM_GROUPS[arm_group])
    arm_ints = [ARM_ID_TO_INT[a] for a in arm_ids]
    geom_rot = bool(matrix["arms"][arm_ids[0]]["geometry_rotation"])
    dsid = str(ds["dataset_id"])
    fid = str(fspec["file_id"])
    chunk_tag = f"c{chunk_idx:02d}_{skip_events}_{skip_events + nevents}"
    task_id = f"{batch_id}_{dsid}_{fid}_{chunk_tag}_{arm_group}"
    if batch_id == "b0":
        shard_dir = results_root / "b0_smoke" / task_id
    else:
        shard_dir = results_root / "shards" / dsid / fid / arm_group / chunk_tag
    out_root = shard_dir / f"{task_id}.root"
    out_json = shard_dir / f"{task_id}_pRes9layer.json"
    sw = samples["software_baseline"]
    mats = samples["material_maps"]
    return {
        "task_id": task_id,
        "batch_id": batch_id,
        "dataset_id": dsid,
        "dataset_int": int(ds["dataset_int"]),
        "file_id": fid,
        "file_idx": int(fspec["file_idx"]),
        "split": str(fspec["split"]),
        "arm_group": arm_group,
        "arm_ids": arm_ids,
        "arm_ints": arm_ints,
        "geometry_rotation": geom_rot,
        "input_file": str(fspec["path"]),
        "skip_events": int(skip_events),
        "nevents": int(nevents),
        "tracking_mode": str(ds["tracking_mode"]),
        "geom": str(ds["geom_preset"]),
        "cond_tag": str(ds["conditions"]),
        "abs_pdg": int(ds["abs_pdg_signal"]),
        "write_wafer18": bool(write_wafer18),
        "wafer18_arms": list(wafer18_arms),
        "unrotated_material_map": str(mats["unrotated"]["path"]),
        "rotated_material_map": str(mats["rotated"]["path"]),
        "calypso_source": str(sw["calypso_source"]),
        "calypso_run": str(sw["calypso_run"]),
        "calypso_commit": str(sw["calypso_commit"]),
        "frozen_code_dir": str(frozen_code_dir),
        "reduce_bin": str(reduce_bin),
        "output_dir": str(shard_dir),
        "output_root": str(out_root),
        "output_json": str(out_json),
        "expected_outputs": [str(out_root), str(out_json)],
        "flavour": str(flavour),
        "memory_mb": int(memory_mb),
        "disk_gb": int(disk_gb),
    }


def build_batch_tasks(
    batch: str,
    samples: Mapping[str, Any],
    *,
    results_root: Path,
    frozen_code_dir: Path,
    reduce_bin: Path,
    b0_nevents: int = 200,
) -> list[dict[str, Any]]:
    """Build exact Stage 11 task list per Blueprint §1.3:
      - b0: 1 smoke job (110051_f00 [0, b0_nevents), G3_R_core; default 200 for exact Wave 4 f00_s0 parity)
      - b1: 122 Muon jobs (100116: 20, 100117: 20, 100044: 80, G_T4_mat: 2)
      - b2: 320 Dark Photon jobs (110051: 160, 110033: 80, 110038: 80)
    """
    matrix = generate_stage11_matrix()
    datasets = samples["datasets"]
    tasks: list[dict[str, Any]] = []

    if batch == "b0":
        ds = datasets["110051"]
        fspec = ds["files"][0]
        tasks.append(
            _make_task(
                batch_id="b0",
                ds=ds,
                fspec=fspec,
                arm_group="G3_R_core",
                skip_events=0,
                nevents=int(b0_nevents),
                chunk_idx=0,
                write_wafer18=True,
                wafer18_arms=ds.get("wafer18_arms", []),
                flavour="microcentury",
                memory_mb=4500,
                disk_gb=8,
                samples=samples,
                results_root=results_root,
                frozen_code_dir=frozen_code_dir,
                reduce_bin=reduce_bin,
                matrix=matrix,
            )
        )
        return tasks

    for dsid, ds in datasets.items():
        if ds["batch"] != batch:
            continue
        chunk_size = int(ds["chunk_size"])
        wafer18_files = ds.get("wafer18_files", [])
        wafer18_max_entry = int(ds.get("wafer18_max_entry", 0))
        for fspec in ds["files"]:
            fid = str(fspec["file_id"])
            f_skip0 = int(fspec["skip"])
            f_nev = int(fspec["nevents"])
            if f_nev % chunk_size != 0:
                raise ValueError(f"{fid}: nevents={f_nev} not divisible by chunk_size={chunk_size}")
            n_chunks = f_nev // chunk_size
            groups = list(ds["arm_groups"])
            if int(fspec["file_idx"]) == 0:
                groups.extend(ds.get("extra_f00_groups", []))
            for arm_group in groups:
                for ci in range(n_chunks):
                    c_skip = f_skip0 + ci * chunk_size
                    in_w18_file = (wafer18_files == "all") or (fid in wafer18_files)
                    ds_w18_arms = [a for a in STAGE11_ARM_GROUPS[arm_group] if a in set(ds.get("wafer18_arms", []))]
                    write_w18 = bool(in_w18_file and (c_skip + chunk_size <= wafer18_max_entry) and len(ds_w18_arms) > 0)
                    tasks.append(
                        _make_task(
                            batch_id=batch,
                            ds=ds,
                            fspec=fspec,
                            arm_group=arm_group,
                            skip_events=c_skip,
                            nevents=chunk_size,
                            chunk_idx=ci,
                            write_wafer18=write_w18,
                            wafer18_arms=ds_w18_arms,
                            flavour=str(ds["condor_flavour"]),
                            memory_mb=int(ds["request_memory_mb"]),
                            disk_gb=int(ds["request_disk_gb"]),
                            samples=samples,
                            results_root=results_root,
                            frozen_code_dir=frozen_code_dir,
                            reduce_bin=reduce_bin,
                            matrix=matrix,
                        )
                    )
    return tasks


def task_is_complete(task: Mapping[str, Any]) -> bool:
    summary_file = Path(task["output_dir"]) / "summary.json"
    if not summary_file.is_file():
        return False
    try:
        doc = json.loads(summary_file.read_text())
        if doc.get("status") != "ok":
            return False
    except Exception:
        return False
    for p_str in task.get("expected_outputs", []):
        p = Path(p_str)
        if not (p.is_file() and p.stat().st_size > 0):
            return False
    return True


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
) -> Path:
    sub_path.parent.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    content = (
        f"universe = vanilla\n"
        f"executable = {executable}\n"
        f"arguments = {tasks_json} $(Process)\n"
        f"request_cpus = 1\n"
        f"request_memory = {int(memory_mb)}MB\n"
        f"request_disk = {int(disk_gb)}GB\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "{flavour}"\n'
        f'+GeoRotationStage = "{stage_label}"\n'
        f"getenv = False\n"
        f"should_transfer_files = YES\n"
        f'transfer_output_files = ""\n'
        f"output = {logs_dir}/{log_prefix}.$(Cluster).$(Process).out\n"
        f"error = {logs_dir}/{log_prefix}.$(Cluster).$(Process).err\n"
        f"log = {logs_dir}/{log_prefix}.events.log\n"
        f"queue {int(n_tasks)}\n"
    )
    sub_path.write_text(content)
    return sub_path


def parse_cluster_id(condor_stdout: str) -> str | None:
    m = re.search(r"submitted to cluster\s+(\d+)", condor_stdout)
    return m.group(1) if m else None


def partition_by_resources(tasks: Sequence[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    """Group tasks by (flavour, memory_mb, disk_gb) so each .sub file requests exact resources."""
    buckets: dict[tuple[str, int, int], list[dict[str, Any]]] = {}
    for t in tasks:
        key = (str(t["flavour"]), int(t["memory_mb"]), int(t["disk_gb"]))
        buckets.setdefault(key, []).append(t)
    out: list[tuple[str, list[dict[str, Any]]]] = []
    for (flav, mem, disk), tlist in sorted(buckets.items()):
        tag = f"{flav}_{mem}MB_{disk}GB"
        out.append((tag, tlist))
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Submit Stage 11 Shared Compact-Tuple Condor batches (S11-B0/B1/B2).")
    parser.add_argument("--batch", required=True, choices=["b0", "b1", "b2"])
    parser.add_argument("--samples-json", type=Path, default=DEFAULT_SAMPLES_JSON)
    parser.add_argument("--results-root", type=Path, default=DEFAULT_RESULTS_ROOT)
    parser.add_argument("--submit-root", type=Path, default=DEFAULT_SUBMIT_ROOT)
    parser.add_argument("--reduce-bin", type=Path, default=None)
    parser.add_argument("--b0-nevents", type=int, default=200, help="Events for b0 smoke (200 matches Wave 4 f00_s0)")
    parser.add_argument("--schedd", default=PRIMARY_STAGE11_SCHEDD)
    parser.add_argument("--exclude-schedd", action="append", default=[])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--resubmit-missing", action="store_true")
    parser.add_argument(
        "--only-task-ids",
        default="",
        help="Optional comma-separated task_id filter for --resubmit-missing (avoids duplicating running jobs)",
    )
    parser.add_argument(
        "--split-factor",
        type=int,
        default=1,
        help="Split each resubmitted task into N equal event sub-chunks (for 24h wall-time tail recovery)",
    )
    parser.add_argument(
        "--flavour-override",
        default="",
        help="Optional Condor JobFlavour override for resubmissions (e.g. 'testmatch')",
    )
    args = parser.parse_args(argv)

    if args.submit and args.dry_run:
        parser.error("Cannot specify both --submit and --dry-run")

    samples = json.loads(args.samples_json.read_text())
    results_root: Path = args.results_root
    batch_subdir = BATCH_SUBDIRS[args.batch]
    batch_meta_dir = results_root / "manifests" / batch_subdir
    frozen_code_dir = results_root / "frozen_code"
    submit_dir = args.submit_root / batch_subdir
    # Standard CERN batch schedds (including bigbird22.cern.ch) require executable,
    # output, error, and log in .sub to reside on AFS (only ~6 KB script + 2-line
    # stdout/stderr per job, while all ROOT/JSON/manifest/failure logs go strictly to EOS).
    logs_dir = submit_dir / "logs"
    afs_worker = args.submit_root / "stage11_tuple_worker.sh"
    reduce_bin = args.reduce_bin or (results_root / "bin" / "stage11_tuple_reduce_athena24")

    for d in (results_root, batch_meta_dir, frozen_code_dir, logs_dir, submit_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Freeze code & worker to EOS + lightweight 6 KB executable copy on AFS
    frozen_worker = frozen_code_dir / "stage11_tuple_worker.sh"
    if not args.resubmit_missing or not frozen_worker.is_file() or not afs_worker.is_file():
        for rel in (
            "configs/mr_matrix_configs.py",
            "configs/matrix_tracking_runner.py",
            "configs/stage11_arm_configs.py",
            "configs/stage11_samples.json",
        ):
            shutil.copy2(REPO_ROOT / rel, frozen_code_dir / Path(rel).name)
        shutil.copy2(REPO_ROOT / "scripts" / "stage11_tuple_worker.sh", frozen_worker)
        frozen_worker.chmod(0o755)
        shutil.copy2(REPO_ROOT / "scripts" / "stage11_tuple_worker.sh", afs_worker)
        afs_worker.chmod(0o755)

    if args.submit and not reduce_bin.is_file():
        raise FileNotFoundError(
            f"Missing compiled reducer binary {reduce_bin}. Run analysis/build_stage11_reducers.sh first."
        )

    all_tasks_path = batch_meta_dir / "tasks.json"
    if args.resubmit_missing:
        if not all_tasks_path.is_file():
            raise FileNotFoundError(f"Cannot --resubmit-missing without {all_tasks_path}")
        all_tasks = json.loads(all_tasks_path.read_text())
        active_tasks = [t for t in all_tasks if not task_is_complete(t)]
        if args.only_task_ids.strip():
            only_set = {x.strip() for x in args.only_task_ids.split(",") if x.strip()}
            active_tasks = [t for t in active_tasks if t["task_id"] in only_set]
        if args.split_factor > 1:
            n_split = int(args.split_factor)
            split_tasks: list[dict[str, Any]] = []
            for t in active_tasks:
                nev = int(t["nevents"])
                skip0 = int(t["skip_events"])
                if nev % n_split != 0:
                    raise ValueError(f"Cannot split {t['task_id']} nevents={nev} evenly by {n_split}")
                sub_nev = nev // n_split
                orig_dir = Path(t["output_dir"])
                # Remove empty stale original dir if present so globs see only clean sub-chunks
                if orig_dir.is_dir() and not any(orig_dir.iterdir()):
                    orig_dir.rmdir()
                for si in range(n_split):
                    s_skip = skip0 + si * sub_nev
                    s_tag = f"{orig_dir.name}_s{si:02d}_{s_skip}_{s_skip + sub_nev}"
                    s_tid = f"{t['task_id']}_s{si:02d}"
                    s_dir = orig_dir.parent / s_tag
                    s_dir.mkdir(parents=True, exist_ok=True)
                    nt = dict(t)
                    nt["task_id"] = s_tid
                    nt["skip_events"] = s_skip
                    nt["nevents"] = sub_nev
                    nt["output_dir"] = str(s_dir)
                    nt["output_root"] = str(s_dir / f"{s_tid}.root")
                    nt["output_json"] = str(s_dir / f"{s_tid}_pRes9layer.json")
                    nt["expected_outputs"] = [nt["output_root"], nt["output_json"]]
                    nt["flavour"] = args.flavour_override.strip() or "tomorrow"
                    split_tasks.append(nt)
            active_tasks = split_tasks
        elif args.flavour_override.strip():
            for t in active_tasks:
                t["flavour"] = args.flavour_override.strip()
        retry_idx = 1
        while (batch_meta_dir / f"condor_manifest_retry_{retry_idx}.json").exists():
            retry_idx += 1
        suffix = f"_retry_{retry_idx}"
    else:
        all_tasks = build_batch_tasks(
            args.batch,
            samples,
            results_root=results_root,
            frozen_code_dir=frozen_code_dir,
            reduce_bin=reduce_bin,
            b0_nevents=args.b0_nevents,
        )
        for t in all_tasks:
            Path(t["output_dir"]).mkdir(parents=True, exist_ok=True)
        all_tasks_path.write_text(json.dumps(all_tasks, indent=2) + "\n")
        active_tasks = all_tasks
        suffix = ""

    schedd, top_schedds = select_stage11_schedd(
        batch_meta_dir,
        preferred_schedd=args.schedd,
        exclude_schedds=args.exclude_schedd,
        suffix=suffix,
    )

    submissions: list[dict[str, Any]] = []
    if active_tasks:
        for res_tag, bucket_tasks in partition_by_resources(active_tasks):
            sub_tasks_json = batch_meta_dir / f"tasks{suffix}_{res_tag}.json"
            sub_tasks_json.write_text(json.dumps(bucket_tasks, indent=2) + "\n")
            sub_file = submit_dir / f"s11_{args.batch}{suffix}_{res_tag}.sub"
            flav = str(bucket_tasks[0]["flavour"])
            mem = int(bucket_tasks[0]["memory_mb"])
            disk = int(bucket_tasks[0]["disk_gb"])
            tasks_rel_arg = f"{batch_subdir}/{sub_tasks_json.name}"
            write_submit_file(
                sub_file,
                executable=afs_worker,
                tasks_json=Path(tasks_rel_arg),
                n_tasks=len(bucket_tasks),
                logs_dir=logs_dir,
                log_prefix=f"s11_{args.batch}{suffix}_{res_tag}",
                stage_label=f"S11_{args.batch.upper()}_{res_tag}",
                memory_mb=mem,
                disk_gb=disk,
                flavour=flav,
            )
            entry: dict[str, Any] = {
                "resource_tag": res_tag,
                "flavour": flav,
                "memory_mb": mem,
                "disk_gb": disk,
                "n_tasks": len(bucket_tasks),
                "tasks_json": str(sub_tasks_json),
                "submit_file": str(sub_file),
                "submit_file_bytes": sub_file.stat().st_size,
                "submitted": False,
                "cluster_id": None,
                "cluster_stdout": None,
            }
            if args.submit:
                out = subprocess.check_output(
                    ["condor_submit", "-name", schedd, str(sub_file)],
                    cwd=str(submit_dir),
                    text=True,
                ).strip()
                entry["submitted"] = True
                entry["cluster_stdout"] = out
                entry["cluster_id"] = parse_cluster_id(out)
            submissions.append(entry)

    manifest = {
        "schema_version": 1,
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "batch": args.batch,
        "mode": "resubmit_missing" if args.resubmit_missing else ("submit" if args.submit else "dry_run"),
        "schedd": schedd,
        "hard_excluded_schedds": sorted(HARD_EXCLUDED_SCHEDDS),
        "top_schedds": top_schedds[:6],
        "results_root": str(results_root),
        "submit_dir": str(submit_dir),
        "reduce_bin": str(reduce_bin),
        "total_batch_tasks": len(all_tasks),
        "active_tasks": len(active_tasks),
        "cluster_ids": [s["cluster_id"] for s in submissions if s.get("cluster_id")],
        "submissions": submissions,
    }
    manifest_path = batch_meta_dir / f"condor_manifest{suffix}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    if not suffix:
        (batch_meta_dir / "condor_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
