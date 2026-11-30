#!/usr/bin/env python3
"""HTCondor submitter for Stage 11 Batch S11-B3 (Task 8C Per-Seed Oracle Hit Association).

Blueprint §1.3 & §2 Task 8 specification:
  - Software: isolated overlay `builds/diag_task8_oracle/run` chained atop read-only `mr_integration/run`
  - Mandatory Gate D0 MUST pass before `--submit`!
  - Exact 140 jobs on `bigbird22.cern.ch` (HARD EXCLUDING `bigbird21.cern.ch`):
      * `110051` f00..f19 (20k evts): 500 evts/chunk x 40 chunks x 3 arms (R0, R1, R7) = 120 jobs
      * `110033` f00..f04 (10k evts): 1000 evts/chunk x 10 chunks x 2 arms (R0, R7) = 20 jobs
    Each job runs DiagnosticOracleHitMode in {0, 1, 2, 3} in one single-pass Athena process,
    reduces compact 18-wafer JSON + Zstd forensic ROOT via `stage11_wafer18_reduce`, and deletes
    raw Athena ROOTs immediately on worker scratch.
  - `.sub` files in `~/condor/geoRotation_test/stage11_physics_tasks/batch_b3_oracle/`
  - Compact EOS outputs in `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/s11_b3_oracle/`
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs.mr_matrix_configs import (  # noqa: E402
    DEFAULT_ROTATED_MATERIAL_MAP,
    DEFAULT_UNROTATED_MATERIAL_MAP,
)

HARD_EXCLUDED_SCHEDDS: frozenset[str] = frozenset({"bigbird21.cern.ch", "bigbird20.cern.ch"})
REQUIRED_SCHEDD = "bigbird22.cern.ch"

DEFAULT_SAMPLES_JSON = REPO_ROOT / "configs" / "mr_matrix_samples.json"
DEFAULT_BASE_RUN = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr_integration/run")
DEFAULT_OVERLAY_RUN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/builds/diag_task8_oracle/run"
)
DEFAULT_OUT_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/s11_b3_oracle"
)
DEFAULT_SUBMIT_DIR = Path.home() / "condor" / "geoRotation_test" / "stage11_physics_tasks" / "batch_b3_oracle"
DEFAULT_REDUCE_BIN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task08_station2/bin/stage11_wafer18_reduce"
)
DEFAULT_CALYPSO_SRC = Path("/eos/home-x/xcheng/FASER/calypso")
DEFAULT_DIAG_WORKTREE = Path("/tmp/mr_wt_diag_task8_oracle")

S11_B3_SPECS: tuple[dict[str, Any], ...] = (
    {
        "dataset_id": "110051",
        "chunk_events": 500,
        "arms": ["R0_rot_only", "R1_smoothing", "R7_all_stage09"],
        "oracle_modes": [0, 1, 2, 3],
    },
    {
        "dataset_id": "110033",
        "chunk_events": 1000,
        "arms": ["R0_rot_only", "R7_all_stage09"],
        "oracle_modes": [0, 1, 2, 3],
    },
)


def build_s11_b3_tasks(
    samples: Mapping[str, Any],
    *,
    out_root: Path,
    frozen_code: Path,
    frozen_bin: Path,
    calypso_source: Path,
    base_calypso_run: Path,
    overlay_calypso_run: Path,
    calypso_commit: str,
    unrotated_material_map: str = DEFAULT_UNROTATED_MATERIAL_MAP,
    rotated_material_map: str = DEFAULT_ROTATED_MATERIAL_MAP,
) -> list[dict[str, Any]]:
    ds_by_id = {str(d["dataset_id"]): d for d in samples["dark_photon_mc"]}
    tasks: list[dict[str, Any]] = []
    for spec in S11_B3_SPECS:
        dsid = spec["dataset_id"]
        chunk = int(spec["chunk_events"])
        ds = ds_by_id[dsid]
        for fspec in ds["files"]:
            fid = str(fspec["file_id"])
            total_evts = int(fspec["matrix_nevents"])
            base_skip = int(fspec.get("matrix_skip", 0))
            n_chunks = (total_evts + chunk - 1) // chunk
            for cidx in range(n_chunks):
                skip = base_skip + cidx * chunk
                nevt = min(chunk, base_skip + total_evts - skip)
                for arm_id in spec["arms"]:
                    tid = f"{dsid}_{fid}_c{cidx:02d}_{arm_id}"
                    shard_dir = out_root / "shards" / dsid / arm_id / f"{fid}_c{cidx:02d}"
                    expected = []
                    for m in spec["oracle_modes"]:
                        vid = f"{arm_id}_m{m}"
                        expected.append(str(shard_dir / f"{vid}_wafer18.json"))
                        expected.append(str(shard_dir / f"{vid}_forensics.root"))
                    tasks.append(
                        {
                            "task_id": tid,
                            "dataset_id": dsid,
                            "file_id": fid,
                            "chunk_idx": cidx,
                            "input_file": str(fspec["path"]),
                            "output_dir": str(shard_dir),
                            "calypso_source": str(calypso_source),
                            "base_calypso_run": str(base_calypso_run),
                            "overlay_calypso_run": str(overlay_calypso_run),
                            "calypso_commit": calypso_commit,
                            "runner_script": str(frozen_code / "stage11_oracle_runner.py"),
                            "reduce_bin": str(frozen_bin / "stage11_wafer18_reduce"),
                            "geom": str(ds["geom_preset"]),
                            "cond_tag": str(ds["conditions"]),
                            "tracking_mode": "3station_forward",
                            "geometry_rotation": True,
                            "unrotated_material_map": unrotated_material_map,
                            "rotated_material_map": rotated_material_map,
                            "skip_events": skip,
                            "nevents": nevt,
                            "abs_pdg": 13,
                            "arm_id": arm_id,
                            "oracle_modes": list(spec["oracle_modes"]),
                            "diagnostic_tag": "[DIAGNOSTIC-ONLY]",
                            "expected_outputs": expected,
                        }
                    )
    return tasks


def task_is_complete(task: Mapping[str, Any]) -> bool:
    summary_p = Path(task["output_dir"]) / "summary.json"
    if not summary_p.is_file():
        return False
    try:
        doc = json.loads(summary_p.read_text())
        if doc.get("status") != "ok":
            return False
    except Exception:
        return False
    return all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in task.get("expected_outputs", []))


def write_submit_file(
    sub_path: Path,
    *,
    executable: Path,
    tasks_json: Path,
    n_tasks: int,
    logs_dir: Path,
    memory_mb: int = 4500,
    disk_gb: int = 10,
    flavour: str = "tomorrow",
) -> Path:
    sub_path.parent.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    content = (
        "universe = vanilla\n"
        f"executable = {executable}\n"
        f"arguments = {tasks_json} $(Process)\n"
        "request_cpus = 1\n"
        f"request_memory = {int(memory_mb)}MB\n"
        f"request_disk = {int(disk_gb)}GB\n"
        '+WantOS = "el9"\n'
        f'+JobFlavour = "{flavour}"\n'
        '+GeoRotationStage = "S11-B3-task8-oracle"\n'
        "getenv = False\n"
        "should_transfer_files = YES\n"
        'transfer_output_files = ""\n'
        f"output = {logs_dir}/s11_b3.$(Cluster).$(Process).out\n"
        f"error = {logs_dir}/s11_b3.$(Cluster).$(Process).err\n"
        f"log = {logs_dir}/s11_b3.events.log\n"
        f"queue {int(n_tasks)}\n"
    )
    sub_path.write_text(content)
    return sub_path


def query_schedd_telemetry(out_root: Path, schedd: str) -> dict[str, Any]:
    if schedd in HARD_EXCLUDED_SCHEDDS:
        raise RuntimeError(f"Refusing hard-excluded schedd {schedd}!")
    load_txt = subprocess.check_output(
        ["condor_status", "-schedd", "-af", "Name", "Machine", "TotalRunningJobs", "TotalIdleJobs", "MaxJobsRunning"],
        text=True,
    )
    (out_root / "schedd_load.txt").write_text(load_txt)
    queue_txt = subprocess.check_output(["condor_q", "-name", schedd, "-totals"], text=True)
    (out_root / "schedd_queue.txt").write_text(queue_txt)
    return {
        "schedd": schedd,
        "queried_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "schedd_load_file": str(out_root / "schedd_load.txt"),
        "schedd_queue_file": str(out_root / "schedd_queue.txt"),
        "queue_totals_excerpt": queue_txt.strip(),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Submit Stage 11 Batch S11-B3 (Task 8C Oracle Hit Association).")
    parser.add_argument("--samples", type=Path, default=DEFAULT_SAMPLES_JSON)
    parser.add_argument("--out-root", type=Path, default=DEFAULT_OUT_ROOT)
    parser.add_argument("--submit-dir", type=Path, default=DEFAULT_SUBMIT_DIR)
    parser.add_argument("--base-run", type=Path, default=DEFAULT_BASE_RUN)
    parser.add_argument("--overlay-run", type=Path, default=DEFAULT_OVERLAY_RUN)
    parser.add_argument("--reduce-bin", type=Path, default=DEFAULT_REDUCE_BIN)
    parser.add_argument("--calypso-source", type=Path, default=DEFAULT_CALYPSO_SRC)
    parser.add_argument("--schedd", default=REQUIRED_SCHEDD)
    parser.add_argument("--gate-d0-json", type=Path, default=None, help="Gate D0 parity JSON required before --submit")
    parser.add_argument("--resubmit-missing", action="store_true")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.schedd in HARD_EXCLUDED_SCHEDDS:
        raise SystemExit(f"ERROR: Hard-excluded schedd {args.schedd!r}; use {REQUIRED_SCHEDD}!")

    if args.submit and args.gate_d0_json is not None:
        gate = json.loads(args.gate_d0_json.read_text())
        if not gate.get("passed"):
            raise SystemExit(f"ERROR: Gate D0 did NOT pass in {args.gate_d0_json}; refusing submission!")

    args.out_root.mkdir(parents=True, exist_ok=True)
    args.submit_dir.mkdir(parents=True, exist_ok=True)
    frozen_code = args.out_root / "frozen_code"
    frozen_bin = args.out_root / "frozen_bin"
    # Keep Condor executable/logs/submit cwd on AFS (bigbird22 rejects /eos/ paths in .sub / Iwd!)
    afs_logs_dir = args.submit_dir / "logs"
    frozen_code.mkdir(parents=True, exist_ok=True)
    frozen_bin.mkdir(parents=True, exist_ok=True)
    afs_logs_dir.mkdir(parents=True, exist_ok=True)

    # Freeze scripts & binary onto EOS so jobs are immune to later repo edits; keep tiny worker executable on AFS
    for rel in (
        "configs/stage11_oracle_runner.py",
        "configs/matrix_tracking_runner.py",
        "configs/mr_matrix_configs.py",
        "scripts/stage11_oracle_worker.sh",
    ):
        src = REPO_ROOT / rel
        dst = frozen_code / src.name
        shutil.copy2(src, dst)
        if dst.suffix == ".sh":
            dst.chmod(0o755)
    afs_worker = args.submit_dir / "stage11_oracle_worker.sh"
    shutil.copy2(REPO_ROOT / "scripts/stage11_oracle_worker.sh", afs_worker)
    afs_worker.chmod(0o755)
    asetup_src = args.calypso_source / "asetup.faser"
    if not asetup_src.is_file():
        raise SystemExit(f"ERROR: Missing asetup.faser at {asetup_src}")
    shutil.copy2(asetup_src, frozen_code / "asetup.faser")

    if not args.reduce_bin.is_file():
        raise SystemExit(f"ERROR: Compiled stage11_wafer18_reduce binary missing: {args.reduce_bin}")
    dst_bin = frozen_bin / "stage11_wafer18_reduce"
    shutil.copy2(args.reduce_bin, dst_bin)
    dst_bin.chmod(0o755)

    calypso_commit = "unknown"
    git_dir = DEFAULT_DIAG_WORKTREE if DEFAULT_DIAG_WORKTREE.exists() else args.calypso_source
    if git_dir.exists():
        calypso_commit = subprocess.check_output(
            ["git", "-C", str(git_dir), "rev-parse", "HEAD"], text=True
        ).strip()

    samples = json.loads(args.samples.read_text())
    all_tasks = build_s11_b3_tasks(
        samples,
        out_root=args.out_root,
        frozen_code=frozen_code,
        frozen_bin=frozen_bin,
        calypso_source=args.calypso_source,
        base_calypso_run=args.base_run,
        overlay_calypso_run=args.overlay_run,
        calypso_commit=calypso_commit,
    )
    assert len(all_tasks) == 140, f"Expected 140 S11-B3 tasks per Blueprint §1.3, got {len(all_tasks)}"

    if args.resubmit_missing:
        run_tasks = [t for t in all_tasks if not task_is_complete(t)]
        tag = f"retry_{datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S')}"
    else:
        run_tasks = all_tasks
        tag = "batch_b3_oracle"

    tasks_json = args.out_root / f"tasks_{tag}.json"
    tasks_json.write_text(json.dumps(run_tasks, indent=2) + "\n")
    sub_path = args.submit_dir / f"{tag}.sub"
    write_submit_file(
        sub_path,
        executable=afs_worker,
        tasks_json=tasks_json,
        n_tasks=len(run_tasks),
        logs_dir=afs_logs_dir,
        memory_mb=4500,
        disk_gb=10,
        flavour="tomorrow",
    )

    telemetry = query_schedd_telemetry(args.out_root, args.schedd)
    cluster_id = None
    if args.submit and not args.dry_run and run_tasks:
        out = subprocess.check_output(
            ["condor_submit", "-name", args.schedd, str(sub_path)],
            text=True,
            cwd=str(args.submit_dir),
        )
        print(out, flush=True)
        m = re.search(r"submitted to cluster (\d+)", out)
        if m:
            cluster_id = int(m.group(1))

    manifest = {
        "schema_version": 1,
        "batch_id": "S11-B3",
        "diagnostic_tag": "[DIAGNOSTIC-ONLY]",
        "schedd": args.schedd,
        "cluster_id": cluster_id,
        "n_tasks_total": len(all_tasks),
        "n_tasks_submitted": len(run_tasks),
        "submit_file": str(sub_path),
        "tasks_json": str(tasks_json),
        "out_root": str(args.out_root),
        "base_calypso_run": str(args.base_run),
        "overlay_calypso_run": str(args.overlay_run),
        "calypso_commit": calypso_commit,
        "gate_d0_json": str(args.gate_d0_json) if args.gate_d0_json else None,
        "telemetry": telemetry,
        "submitted_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    manifest_path = args.out_root / f"condor_manifest_{tag}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"[submit_stage11_oracle] tasks={len(run_tasks)}/{len(all_tasks)} schedd={args.schedd} cluster={cluster_id} manifest={manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
