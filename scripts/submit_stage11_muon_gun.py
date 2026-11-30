#!/usr/bin/env python3
"""Freeze S11-B4 (6,000-event local-truth muon gun) tasks and submit to bigbird22.cern.ch.

HARD GUARDRAILS:
  - Target schedd strictly bigbird22.cern.ch (HARD EXCLUDE bigbird21.cern.ch).
  - Lightweight .sub in ~/condor/geoRotation_test/stage11_physics_tasks/batch_b4_g4_muon/.
  - Logs & compact outputs strictly on EOS under stage11_physics_tasks/task04_muon_eloss/.
"""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss"
)
CONDOR_DIR = Path.home() / "condor/geoRotation_test/stage11_physics_tasks/batch_b4_g4_muon"
BASE_CALYPSO_RUN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr_integration/run"
)
OVERLAY_CALYPSO_RUN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/builds/diag_task4_g4/run"
)
CALYPSO_SRC = Path("/eos/home-x/xcheng/FASER/calypso")
ROTATED_MAT = (
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/calypso_master_sync_v1/material/"
    "material-maps-alma9-rotated-rowmajor.json"
)

ENERGIES_GEV = [15.0, 30.0, 60.0, 150.0, 400.0, 1000.0]
PDGS = [(-13, "mup"), (13, "mum")]


def build_tasks(events_per_shard: int = 250, shards_per_point: int = 2) -> list[dict]:
    tasks: list[dict] = []
    idx = 0
    for p_gev in ENERGIES_GEV:
        for pdg, tag in PDGS:
            for s in range(shards_per_point):
                shard_id = f"p{int(p_gev):04d}_{tag}_s{s:02d}"
                seed = 1140001 + idx * 1009
                run_number = 1104000 + idx
                tasks.append(
                    {
                        "task_index": idx,
                        "shard_id": shard_id,
                        "pdg": pdg,
                        "species": tag,
                        "p_gev": p_gev,
                        "events": events_per_shard,
                        "seed": seed,
                        "run_number": run_number,
                        "gun_z_mm": -3990.0,
                        "radius_mm": 100.0,
                        "theta_half_rad": 0.0015,
                        "base_calypso_run": str(BASE_CALYPSO_RUN),
                        "overlay_calypso_run": str(OVERLAY_CALYPSO_RUN),
                        "calypso_src": str(CALYPSO_SRC),
                        "rotated_material_map": ROTATED_MAT,
                        "repo_root": str(REPO_ROOT),
                        "output_dir": str(RESULTS_ROOT / "s11_b4_shards" / shard_id),
                    }
                )
                idx += 1
    return tasks


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare and optionally submit S11-B4 Condor batch")
    parser.add_argument("--schedd", default="bigbird22.cern.ch")
    parser.add_argument("--events-per-shard", type=int, default=250)
    parser.add_argument("--shards-per-point", type=int, default=2)
    parser.add_argument("--submit", action="store_true", help="Actually execute condor_submit")
    args = parser.parse_args()

    if "bigbird21" in args.schedd:
        raise SystemExit("ERROR: bigbird21.cern.ch is HARD EXCLUDED!")

    if not (OVERLAY_CALYPSO_RUN / "setup.sh").is_file():
        raise SystemExit(f"ERROR: Missing diag_task4_g4 overlay setup.sh: {OVERLAY_CALYPSO_RUN}")

    CONDOR_DIR.mkdir(parents=True, exist_ok=True)
    # bigbird22.cern.ch rejects /eos/ paths in .sub executable/output/error/log/Iwd!
    # Keep lightweight .sub, copied worker .sh, and small HTCondor stdio logs on AFS ~/condor/...
    log_dir = CONDOR_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    tasks = build_tasks(args.events_per_shard, args.shards_per_point)
    tasks_json = CONDOR_DIR / "s11_b4_tasks.json"
    tasks_json.write_text(json.dumps(tasks, indent=2) + "\n")
    (RESULTS_ROOT / "s11_b4_tasks.json").write_text(json.dumps(tasks, indent=2) + "\n")

    worker_src = REPO_ROOT / "scripts" / "stage11_muon_gun_worker.sh"
    worker_src.chmod(0o755)
    worker_afs = CONDOR_DIR / "stage11_muon_gun_worker.sh"
    worker_afs.write_text(worker_src.read_text())
    worker_afs.chmod(0o755)

    sub_path = CONDOR_DIR / "s11_b4_g4_muon.sub"
    sub_text = "\n".join(
        [
            "universe                = vanilla",
            f"initialdir              = {CONDOR_DIR}",
            f"executable              = {worker_afs}",
            f"arguments               = {tasks_json} $(ProcId)",
            f"output                  = {log_dir}/s11_b4_$(ClusterId)_$(ProcId).out",
            f"error                   = {log_dir}/s11_b4_$(ClusterId)_$(ProcId).err",
            f"log                     = {log_dir}/s11_b4_$(ClusterId).log",
            '+JobFlavour             = "workday"',
            "request_cpus            = 1",
            "request_memory          = 4000",
            "request_disk            = 10000000",
            'requirements            = (OpSysAndVer =?= "AlmaLinux9")',
            "should_transfer_files   = NO",
            "max_retries             = 2",
            f"queue {len(tasks)}",
            "",
        ]
    )
    sub_path.write_text(sub_text)

    manifest = {
        "batch_id": "S11-B4",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "schedd": args.schedd,
        "n_jobs": len(tasks),
        "total_events": sum(t["events"] for t in tasks),
        "tasks_json": str(tasks_json),
        "submit_file": str(sub_path),
        "log_dir": str(log_dir),
        "overlay_calypso_run": str(OVERLAY_CALYPSO_RUN),
        "cluster_id": None,
    }

    if args.submit:
        schedd_info = subprocess.check_output(
            [
                "condor_status",
                "-schedd",
                "-af",
                "Name",
                "TotalRunningJobs",
                "TotalIdleJobs",
                "MaxJobsRunning",
            ],
            text=True,
        )
        manifest["schedd_snapshot"] = [
            line for line in schedd_info.splitlines() if args.schedd in line
        ]
        res = subprocess.run(
            ["condor_submit", "-name", args.schedd, str(sub_path)],
            text=True,
            capture_output=True,
            check=True,
        )
        manifest["submit_stdout"] = res.stdout.strip()
        for tok in res.stdout.split():
            if tok.endswith(".") and tok[:-1].isdigit():
                manifest["cluster_id"] = int(tok[:-1])
        print(res.stdout.strip())
    else:
        print(f"Prepared {len(tasks)} tasks ({manifest['total_events']} evts): {sub_path}")

    (RESULTS_ROOT / "s11_b4_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
