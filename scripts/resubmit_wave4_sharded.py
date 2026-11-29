#!/usr/bin/env python3
"""Sharded workday resubmitter for incomplete longlunch batches in Wave 4.

Splits any incomplete tasks from:
  - batch01_muon_mc (missing 100044: 10k -> 4x 2,500 evts)
  - batch02a_dp_110051_core16 (1k -> 5x 200 evts)
  - batch02b_dp_110051_e1_e2 (missing 1k -> 2x 500 evts)
  - batch03_dp_110033 (2k -> 5x 400 evts)
  - batch05_crosspair_and_pixelps (missing 100044 -> 2x 5k, 110051 -> 2x 500, 110033 -> 4x 500)

Guarantees:
  - Preserves all 8 arms per frame in a single pass (within-frame 3-subset pairing intact).
  - Never overlaps already-completed files (`task_is_complete(t)` skipped unconditionally).
  - Writes each sub-shard into a unique `output_dir` under the canonical dataset/mode tree
    so `wave4_analyze_and_plot.py` merges every sub-shard with 0 overlap and 100% coverage.
  - Submits with `+JobFlavour = "workday"` to the least-loaded EL9 schedd (hard-excluding bigbird21).
"""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.launch_wave4_mr_matrix import submit_batch  # noqa: E402
from scripts.submit_mr_matrix import (  # noqa: E402
    DEFAULT_RESULTS_BASE,
    DEFAULT_SUBMIT_BASE,
    HARD_EXCLUDED_SCHEDDS,
    query_best_schedd,
    task_is_complete,
)


def split_task_events(task: dict[str, Any], n_splits: int) -> list[dict[str, Any]]:
    base_skip = int(task["skip_events"])
    total_nev = int(task["nevents"])
    if total_nev <= 0 or total_nev % n_splits != 0:
        raise ValueError(f"Cannot evenly split {task['task_id']} nevents={total_nev} by {n_splits}")
    chunk = total_nev // n_splits
    old_dir = Path(task["output_dir"])
    out: list[dict[str, Any]] = []
    for k in range(n_splits):
        nt = dict(task)
        nt["task_id"] = f"{task['task_id']}_s{k}"
        nt["skip_events"] = base_skip + k * chunk
        nt["nevents"] = chunk
        sdir = old_dir.parent / f"{old_dir.name}_s{k}"
        nt["output_dir"] = str(sdir)
        nt["expected_outputs"] = [str(sdir / Path(p).name) for p in task["expected_outputs"]]
        nt["flavour"] = "workday"
        nt["memory_mb"] = max(int(task.get("memory_mb", 3500)), 4000)
        out.append(nt)
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Submit sharded workday retries for incomplete Wave 4 batches.")
    parser.add_argument("--run-id", default="wave4_mr_integration_e74961b0")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.submit and args.dry_run:
        parser.error("Cannot specify both --submit and --dry-run")

    out_root = DEFAULT_RESULTS_BASE / args.run_id
    submit_root = DEFAULT_SUBMIT_BASE / args.run_id
    frozen_worker = out_root / "frozen_code" / "mr_matrix_worker.sh"
    orig_manifest = json.loads((out_root / "condor_manifest.json").read_text())
    orig_batches = {b["batch_name"]: b for b in orig_manifest["batches"]}

    schedd, ranked = query_best_schedd(out_root, suffix="_retry1")

    retry_specs = [
        ("retry1_100044_core16", "batch01_muon_mc", lambda t: 4),
        ("retry1_110051_core16", "batch02a_dp_110051_core16", lambda t: 5),
        ("retry1_110051_e1_e2", "batch02b_dp_110051_e1_e2", lambda t: 2),
        ("retry1_110033_core16", "batch03_dp_110033", lambda t: 5),
        (
            "retry1_crosspair",
            "batch05_crosspair_and_pixelps",
            lambda t: 4 if t["dataset_id"] == "110033" else 2,
        ),
    ]

    records: list[dict[str, Any]] = []
    seen_dirs: set[str] = set()
    for rname, orig_name, split_fn in retry_specs:
        orig_tasks = json.loads(Path(orig_batches[orig_name]["tasks_json"]).read_text())
        missing = [t for t in orig_tasks if not task_is_complete(t)]
        sharded: list[dict[str, Any]] = []
        for t in missing:
            if t["task_kind"] == "real_data":
                # PixelPreshower jobs already completed; keep 1-to-1 if ever missing
                nt = dict(t)
                nt["flavour"] = "workday"
                sharded.append(nt)
            else:
                for st in split_task_events(t, split_fn(t)):
                    if not task_is_complete(st):
                        assert st["output_dir"] not in seen_dirs, f"Dup dir {st['output_dir']}"
                        seen_dirs.add(st["output_dir"])
                        sharded.append(st)
        if not sharded:
            continue
        records.append(
            submit_batch(
                rname,
                sharded,
                out_root=out_root,
                submit_root=submit_root,
                frozen_worker=frozen_worker,
                schedd=schedd,
                do_submit=bool(args.submit),
            )
        )

    retry_manifest = {
        "schema_version": 1,
        "phase": "retry1_sharded_workday",
        "run_id": args.run_id,
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "schedd": schedd,
        "hard_excluded_schedds": sorted(HARD_EXCLUDED_SCHEDDS),
        "top_schedds": ranked[:5],
        "total_jobs": sum(r["n_jobs"] for r in records),
        "total_expected_outputs": sum(r["n_expected_outputs"] for r in records),
        "batches": records,
    }
    (out_root / "condor_manifest_retry1.json").write_text(json.dumps(retry_manifest, indent=2) + "\n")
    print(json.dumps(retry_manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
