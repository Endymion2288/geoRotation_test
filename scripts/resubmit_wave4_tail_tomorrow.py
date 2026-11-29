#!/usr/bin/env python3
"""Final tail resubmitter (`tomorrow` 24h + 2-3 arm group splitting) for Wave 4.

For any remaining incomplete tasks from:
  - retry1_100044_core16 (8-arm -> 4 arm-groups of 2-3 arms keeping ref arm, same [skip,skip+2500))
  - retry1_110051_core16 (8-arm -> 4 arm-groups of 2-3 arms keeping ref arm, same [skip,skip+200))
  - retry1_110051_e1_e2 (2-arm -> 1 arm per job, same [skip,skip+500))
  - retry1_crosspair (2-arm+2-arm -> kept intact on `tomorrow`, or 2x event split for 500->250)
  - retry2_110038_sharded (only if any failed/removed; currently running healthy!)

Uses `frozen_code/mr_matrix_worker_v2.sh` (so live running jobs are untouched), preserves exact
within-frame paired 3-subset (`U1..U7 vs U0` and `R1..R7 vs R0`) and identical EventKey ranges,
and sets `+JobFlavour = "tomorrow"` (24h limit) for 100% completion guarantee.
"""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import shutil
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.launch_wave4_mr_matrix import submit_batch  # noqa: E402
from scripts.resubmit_wave4_sharded import split_task_events  # noqa: E402
from scripts.submit_mr_matrix import (  # noqa: E402
    DEFAULT_RESULTS_BASE,
    DEFAULT_SUBMIT_BASE,
    HARD_EXCLUDED_SCHEDDS,
    query_best_schedd,
    task_is_complete,
)


def split_by_arm_groups(task: dict[str, Any], groups: Sequence[Sequence[str]]) -> list[dict[str, Any]]:
    """Split an 8-arm task into smaller arm-groups while preserving `ref_arm_id` pairing."""
    ref_arm = str(task.get("ref_arm_id", ""))
    old_dir = Path(task["output_dir"])
    out: list[dict[str, Any]] = []
    for gidx, save_arms in enumerate(groups):
        save_list = [a for a in save_arms if a in task["arm_ids"]]
        if not save_list:
            continue
        run_arms = list(save_list)
        if ref_arm and ref_arm not in run_arms:
            run_arms = [ref_arm] + run_arms
        nt = dict(task)
        nt["task_id"] = f"{task['task_id']}_g{gidx}"
        nt["arm_ids"] = run_arms
        nt["save_arm_ids"] = save_list
        sdir = old_dir.parent / f"{old_dir.name}_g{gidx}"
        nt["output_dir"] = str(sdir)
        nt["expected_outputs"] = [str(sdir / f"{aid}_metrics.json") for aid in save_list]
        nt["flavour"] = "tomorrow"
        nt["memory_mb"] = max(int(task.get("memory_mb", 4000)), 4000)
        out.append(nt)
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Submit arm-group sharded tomorrow retries for remaining Wave 4 tail.")
    parser.add_argument("--run-id", default="wave4_mr_integration_e74961b0")
    parser.add_argument("--include-110038", action="store_true", help="Also include incomplete retry2_110038_sharded tasks")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.submit and args.dry_run:
        parser.error("Cannot specify both --submit and --dry-run")

    out_root = DEFAULT_RESULTS_BASE / args.run_id
    submit_root = DEFAULT_SUBMIT_BASE / args.run_id

    # Freeze worker v2 cleanly without touching frozen_code/mr_matrix_worker.sh used by running jobs
    worker_v2 = out_root / "frozen_code" / "mr_matrix_worker_v2.sh"
    shutil.copy2(REPO_ROOT / "scripts" / "mr_matrix_worker.sh", worker_v2)
    worker_v2.chmod(0o755)

    unrot_groups = [
        ("U0_baseline", "U1_smoothing", "U2_fixnan"),
        ("U3_localtan", "U4_seedb"),
        ("U5_covloc", "U6_angcov"),
        ("U7_all_mr2",),
    ]
    rot_groups = [
        ("R0_rot_only", "R1_smoothing", "R2_fixnan"),
        ("R3_localtan", "R4_seedb"),
        ("R5_covloc", "R6_angcov"),
        ("R7_all_stage09",),
    ]

    schedd, ranked = query_best_schedd(out_root, suffix="_retry3_tail")

    def _load_missing(bname: str) -> list[dict[str, Any]]:
        tasks = json.loads((out_root / "batches" / bname / "tasks.json").read_text())
        return [t for t in tasks if not task_is_complete(t)]

    batches: list[tuple[str, list[dict[str, Any]]]] = []

    # 1. Missing 100044 (split by arm groups -> 2x-4x faster + tomorrow)
    m_44 = _load_missing("retry1_100044_core16")
    t_44: list[dict[str, Any]] = []
    for t in m_44:
        grps = rot_groups if t["geometry_rotation"] else unrot_groups
        t_44.extend(split_by_arm_groups(t, grps))
    if t_44:
        batches.append(("retry3_100044_tail", t_44))

    # 2. Missing 110051 core16 (split by arm groups -> 3x-4x faster + tomorrow)
    m_51 = _load_missing("retry1_110051_core16")
    t_51: list[dict[str, Any]] = []
    for t in m_51:
        grps = rot_groups if t["geometry_rotation"] else unrot_groups
        t_51.extend(split_by_arm_groups(t, grps))
    if t_51:
        batches.append(("retry3_110051_core16_tail", t_51))

    # 3. Missing 110051 E1/E2 (split 2 arms -> 1 arm per job + tomorrow)
    m_e12 = _load_missing("retry1_110051_e1_e2")
    t_e12: list[dict[str, Any]] = []
    for t in m_e12:
        t_e12.extend(split_by_arm_groups(t, [(a,) for a in t["arm_ids"]]))
    if t_e12:
        batches.append(("retry3_110051_e1_e2_tail", t_e12))

    # 4. Missing crosspair (split 500 -> 2x250 evts + tomorrow)
    m_cp = _load_missing("retry1_crosspair")
    t_cp: list[dict[str, Any]] = []
    for t in m_cp:
        for st in split_task_events(t, 2):
            st["flavour"] = "tomorrow"
            t_cp.append(st)
    if t_cp:
        batches.append(("retry3_crosspair_tail", t_cp))

    if args.include_110038:
        m_38 = _load_missing("retry2_110038_sharded")
        t_38: list[dict[str, Any]] = []
        for t in m_38:
            for st in split_task_events(t, 2):
                st["flavour"] = "tomorrow"
                st["memory_mb"] = 4500
                st["disk_gb"] = 12
                t_38.append(st)
        if t_38:
            batches.append(("retry3_110038_tail", t_38))

    # Verify zero output_dir collisions
    seen_dirs: set[str] = set()
    for _, btasks in batches:
        for t in btasks:
            assert t["output_dir"] not in seen_dirs, f"Dup output_dir: {t['output_dir']}"
            seen_dirs.add(t["output_dir"])

    records: list[dict[str, Any]] = []
    for bname, btasks in batches:
        rec = submit_batch(
            bname,
            btasks,
            out_root=out_root,
            submit_root=submit_root,
            frozen_worker=worker_v2,
            schedd=schedd,
            do_submit=False,
        )
        # Override flavour in .sub to "tomorrow" (submit_batch defaults to workday/longlunch)
        sub_p = Path(rec["submit_file"])
        sub_p.write_text(sub_p.read_text().replace('+JobFlavour = "longlunch"', '+JobFlavour = "tomorrow"').replace('+JobFlavour = "workday"', '+JobFlavour = "tomorrow"'))
        rec["flavour"] = "tomorrow"
        if args.submit and btasks:
            import subprocess
            out_s = subprocess.check_output(["condor_submit", "-name", schedd, str(sub_p)], text=True).strip()
            rec["cluster_stdout"] = out_s
            rec["submitted"] = True
            for tok in out_s.split():
                if tok.endswith(".") and tok[:-1].isdigit():
                    rec["cluster_id"] = int(tok[:-1])
                    break
        (out_root / "batches" / bname / "batch_submission.json").write_text(json.dumps(rec, indent=2) + "\n")
        records.append(rec)

    manifest = {
        "schema_version": 1,
        "phase": "retry3_tail_tomorrow",
        "run_id": args.run_id,
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "schedd": schedd,
        "hard_excluded_schedds": sorted(HARD_EXCLUDED_SCHEDDS),
        "top_schedds": ranked[:5],
        "total_jobs": sum(r["n_jobs"] for r in records),
        "total_expected_outputs": sum(r["n_expected_outputs"] for r in records),
        "batches": records,
    }
    (out_root / "condor_manifest_retry3_tail.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
