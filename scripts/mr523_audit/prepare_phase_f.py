#!/usr/bin/env python3
"""Freeze Phase F / Phase F-v2 task manifest and generate minimal HTCondor submit files.

- Verifies EVERY frozen EOS input file exists before writing `tasks.json`.
- Points directly to `SCRIPT_DIR / "worker_phase_f.sh"` in the repository so edits are
  never silently bypassed by stale EOS copies.
- Places ONLY tiny `.sub` files (~1.5 KB each) under `~/condor/geoRotation_test/mr523_audit/`
  to protect limited AFS quota; ALL logs, manifests, and outputs go to EOS `validation_runs/`.
- NEVER submits jobs unless `--submit --schedd <schedd>` is explicitly passed.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from phase_f_config import (  # noqa: E402
    AFS_SUBMIT_ROOT,
    ALL_ARMS,
    ARM_SPECS,
    PHASE_F_V1_ARMS,
    PHASE_F_V2_ARMS,
    PHASE_F_V2_PART1_ARMS,
    VAL_RUNS_ROOT,
    VALID_GROUPS,
    atomic_write_json,
    build_ablation_shards,
    build_pilot_shards,
)


def _write_dispatch_script(dispatch_path: Path) -> None:
    dispatch_path.parent.mkdir(parents=True, exist_ok=True)
    dispatch_path.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'WORKER="$1"; TASKS="$2"; IDX="$3"; EOS_LOG_DIR="$4"\n'
        'mkdir -p "$EOS_LOG_DIR"\n'
        'exec > "${EOS_LOG_DIR}/job_${IDX}.out" 2> "${EOS_LOG_DIR}/job_${IDX}.err"\n'
        'exec "$WORKER" "$TASKS" "$IDX"\n'
    )
    os.chmod(dispatch_path, 0o755)


def _write_submit_file(
    sub_path: Path,
    dispatch_sh: Path,
    worker_sh: Path,
    tasks_json: Path,
    eos_log_dir: Path,
    flavour: str,
    tag: str,
    indices: list[int],
) -> None:
    sub_dir = sub_path.parent
    meta_dir = sub_dir / "meta_logs"
    meta_dir.mkdir(parents=True, exist_ok=True)
    eos_log_dir.mkdir(parents=True, exist_ok=True)
    home_dir = os.environ.get("HOME", str(Path.home()))
    lines = [
        "universe              = vanilla",
        f"initialdir            = {sub_dir}",
        f"executable            = {dispatch_sh}",
        f"arguments             = {worker_sh} {tasks_json} $(idx) {eos_log_dir}",
        f"output                = {meta_dir}/{tag}.$(idx).meta.out",
        f"error                 = {meta_dir}/{tag}.$(idx).meta.err",
        f"log                   = {meta_dir}/{tag}.events.log",
        "should_transfer_files = NO",
        "getenv                = False",
        f'environment           = "CCACHE_DISABLE=1 PYTHONDONTWRITEBYTECODE=1 HOME={home_dir}"',
        "request_cpus          = 1",
        "request_memory        = 5000MB",
        "request_disk          = 10GB",
        '+WantOS               = "el9"',
        f'+JobFlavour           = "{flavour}"',
        f'+GeoRotationStage     = "MR523_PhaseF_{tag}"',
        "max_retries           = 2",
        "queue idx in (",
        "  " + " ".join(str(i) for i in indices),
        ")",
    ]
    sub_path.write_text("\n".join(lines) + "\n")


def _read_build_manifest_sha(setup_sh: str) -> str | None:
    manifest_p = Path(setup_sh).parent / "build_manifest.json"
    if not manifest_p.is_file():
        return None
    try:
        return json.loads(manifest_p.read_text()).get("git_sha")
    except Exception:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare Phase F / F-v2 HTCondor validation tasks.")
    parser.add_argument("--run-id", default="phase_f_v2", help="Run identifier under validation_runs/")
    parser.add_argument(
        "--suite",
        default="v2_part2",
        choices=("v2_part2", "v2_part1", "v1_pilot"),
        help="Validation suite preset: v2_part2 (B0..B8, 31 shards), v2_part1 (16 B1 ablation arms, 12 shards), v1_pilot (legacy)",
    )
    parser.add_argument(
        "--wave",
        default=None,
        help="Optional wave tag (e.g. w1, w2) to isolate tasks/manifests/logs/sub files while sharing shards/",
    )
    parser.add_argument(
        "--arms",
        nargs="+",
        default=None,
        help="Arms to include (space- or comma-separated); defaults to suite preset",
    )
    parser.add_argument(
        "--groups",
        nargs="+",
        default=list(VALID_GROUPS),
        help="Pilot groups to include (space- or comma-separated from P1..P5)",
    )
    parser.add_argument("--a1-setup", default=None, help="Optional override setup.sh for arm A1")
    parser.add_argument(
        "--arm-setup",
        action="append",
        default=[],
        metavar="ARM=PATH",
        help="Optional per-arm setup.sh (or install dir) override (repeatable)",
    )
    parser.add_argument(
        "--only-missing",
        action="store_true",
        help="Skip (arm, shard) pairs that already have status=='ok' in shards/<arm>/<shard_tag>/summary.json",
    )
    parser.add_argument("--dry-run", action="store_true", help="Verify inputs/paths without submitting")
    parser.add_argument("--submit", action="store_true", help="Submit generated .sub files to HTCondor")
    parser.add_argument("--schedd", default=None, help="Explicit HTCondor schedd name (required with --submit)")
    args = parser.parse_args()

    default_arms = (
        PHASE_F_V2_PART1_ARMS
        if args.suite == "v2_part1"
        else (PHASE_F_V1_ARMS if args.suite == "v1_pilot" else PHASE_F_V2_ARMS)
    )
    raw_arms = args.arms if args.arms is not None else list(default_arms)

    # Accept both space-separated and comma-separated --arms / --groups with strict validation
    arms: list[str] = []
    for tok in raw_arms:
        for a in tok.split(","):
            a = a.strip()
            if not a:
                continue
            if a not in ALL_ARMS:
                parser.error(f"Unknown arm: {a} (choose from {', '.join(ALL_ARMS)})")
            if a not in arms:
                arms.append(a)
    if not arms:
        parser.error("No valid arms selected")
    args.arms = arms

    groups: list[str] = []
    for tok in args.groups:
        for g in tok.split(","):
            g = g.strip()
            if not g:
                continue
            if g not in VALID_GROUPS:
                parser.error(f"Unknown group: {g} (choose from {', '.join(VALID_GROUPS)})")
            if g not in groups:
                groups.append(g)
    if not groups:
        parser.error("No valid groups selected")
    args.groups = groups

    if args.submit and not args.schedd:
        parser.error("--submit requires explicit --schedd <schedd_name> after checking condor_status")

    def _resolve_setup(p: str) -> str:
        return str(Path(p) / "setup.sh") if os.path.isdir(p) else p

    setup_overrides: dict[str, str] = {}
    if args.a1_setup:
        setup_overrides["A1"] = _resolve_setup(args.a1_setup)
    for item in args.arm_setup:
        if "=" not in item:
            parser.error(f"Invalid --arm-setup value (expected ARM=PATH): {item}")
        k, v = item.split("=", 1)
        if k not in ARM_SPECS:
            parser.error(f"Unknown arm in --arm-setup: {k}")
        setup_overrides[k] = _resolve_setup(v)

    run_dir = VAL_RUNS_ROOT / args.run_id
    wave_suffix = f"_{args.wave}" if args.wave else ""
    log_dir = run_dir / "logs" / args.wave if args.wave else run_dir / "logs"
    tasks_json = run_dir / f"tasks{wave_suffix}.json"
    manifest_json = run_dir / f"manifest{wave_suffix}.json"
    sub_dir = AFS_SUBMIT_ROOT / args.run_id

    shard_builder = build_ablation_shards if args.suite == "v2_part1" else build_pilot_shards
    all_shards = [s for s in shard_builder() if s["group"] in set(args.groups)]
    if not all_shards:
        print(f"ERROR: No shards matched suite={args.suite} groups={args.groups}", file=sys.stderr)
        return 4

    # 1. Verify EVERY unique EOS input file exists
    unique_inputs = sorted({s["input_file"] for s in all_shards})
    missing_inputs = [p for p in unique_inputs if not os.path.isfile(p)]
    if missing_inputs:
        print("ERROR: Missing EOS input files:", file=sys.stderr)
        for p in missing_inputs:
            print(f"  MISSING: {p}", file=sys.stderr)
        return 2

    # 2. Check arm setup.sh availability & verify expected_git_sha against build_manifest.json
    arm_setup_status: dict[str, dict[str, Any]] = {}
    for arm_id in args.arms:
        spec = dict(ARM_SPECS[arm_id])
        if arm_id in setup_overrides:
            spec["setup_sh"] = setup_overrides[arm_id]
        exists = os.path.isfile(spec["setup_sh"])
        manifest_sha = _read_build_manifest_sha(spec["setup_sh"]) if exists else None
        expected_sha = spec.get("expected_git_sha")
        sha_match: bool | None = None
        if expected_sha and manifest_sha:
            sha_match = manifest_sha.startswith(expected_sha) or expected_sha.startswith(manifest_sha)
        arm_setup_status[arm_id] = {
            "setup_sh": spec["setup_sh"],
            "exists": exists,
            "expected_git_sha": expected_sha,
            "manifest_git_sha": manifest_sha,
            "sha_match": sha_match,
        }
        if args.submit and not exists:
            print(f"ERROR: Arm {arm_id} setup.sh missing: {spec['setup_sh']}", file=sys.stderr)
            return 3
        if args.submit and sha_match is False:
            print(
                f"ERROR: Arm {arm_id} SHA mismatch: expected {expected_sha}, got {manifest_sha} in {spec['setup_sh']}",
                file=sys.stderr,
            )
            return 5

    # 3. Build frozen task list (1 task = 1 (arm, shard))
    tasks: list[dict[str, Any]] = []
    by_flavour: dict[str, list[int]] = {}
    skipped_ok = 0
    for arm_id in args.arms:
        spec = dict(ARM_SPECS[arm_id])
        if arm_id in setup_overrides:
            spec["setup_sh"] = setup_overrides[arm_id]
        for shard in all_shards:
            out_dir = run_dir / "shards" / arm_id / shard["shard_tag"]
            if args.only_missing:
                sj = out_dir / "summary.json"
                npz = out_dir / "shard.npz"
                lsj = out_dir / "log_summary.json"
                if (
                    sj.is_file()
                    and npz.is_file()
                    and lsj.is_file()
                    and sj.stat().st_size > 0
                    and npz.stat().st_size > 0
                    and lsj.stat().st_size > 0
                ):
                    try:
                        if json.loads(sj.read_text()).get("status") == "ok":
                            skipped_ok += 1
                            continue
                    except Exception:
                        pass
            idx = len(tasks)
            task = {
                "index": idx,
                "task_id": f"{arm_id}_{shard['shard_tag']}",
                "arm": arm_id,
                "group": shard["group"],
                "mode": shard["mode"],
                "dataset_id": shard["dataset_id"],
                "shard_tag": shard["shard_tag"],
                "input_file": shard["input_file"],
                "skip": shard["skip"],
                "nevents": shard["nevents"],
                "is_mc": shard.get("is_mc", shard["mode"] != "real_data"),
                "use_ift": shard.get("use_ift", shard["mode"] == "mc_4st"),
                "geom": shard["geom"],
                "cond": shard["cond"],
                "flavour": shard["flavour"],
                "setup_sh": spec["setup_sh"],
                "rotated": bool(spec.get("rotated", False)),
                "flag_style": spec.get("flag_style", "none"),
                "reco_extra": list(spec.get("reco_extra", [])),
                "ntup_extra": list(spec.get("ntup_extra", [])),
                "b1_compat_ntup": bool(spec.get("b1_compat_ntup", False)),
                "expect_merge_native": bool(spec.get("expect_merge_native", False)),
                "overlay_rot_arg": spec.get("overlay_rot_arg", "none"),
                "mrd_enabled": bool(spec.get("mrd_enabled", False)),
                "ablation_switches": spec.get("ablation_switches", {}),
                "run_bwd": bool(shard.get("run_bwd", shard["mode"] in ("mc_3st", "mc_4st"))),
                "run_merge": bool(shard.get("run_merge", shard["mode"] == "mc_4st")),
                "run_roundtrip": bool(shard.get("run_roundtrip", False)),
                "expect_poca_roundtrip": bool(shard.get("expect_poca_roundtrip", False)),
                "expect_pixelps_roundtrip": bool(shard.get("expect_pixelps_roundtrip", False)),
                "out_dir": str(out_dir),
            }
            tasks.append(task)
            by_flavour.setdefault(shard["flavour"], []).append(idx)

    if len(tasks) == 0 and skipped_ok == 0:
        print("ERROR: Generated 0 tasks and 0 skipped_ok", file=sys.stderr)
        return 4

    atomic_write_json(tasks_json, tasks)

    # Always resolve worker_sh directly from this repository directory (never stale EOS copy!)
    worker_sh = SCRIPT_DIR / "worker_phase_f.sh"
    if not worker_sh.is_file():
        print(f"ERROR: Missing worker script: {worker_sh}", file=sys.stderr)
        return 6
    dispatch_sh = sub_dir / "dispatch.sh"
    _write_dispatch_script(dispatch_sh)
    sub_files: dict[str, str] = {}
    for flavour, indices in sorted(by_flavour.items()):
        tag = f"phase_f{wave_suffix}_{flavour}"
        sub_path = sub_dir / f"{tag}.sub"
        _write_submit_file(sub_path, dispatch_sh, worker_sh, tasks_json, log_dir / flavour, flavour, tag, indices)
        sub_files[flavour] = str(sub_path)

    manifest = {
        "run_id": args.run_id,
        "suite": args.suite,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dry_run": bool(args.dry_run),
        "arms": args.arms,
        "groups": args.groups,
        "worker_sh": str(worker_sh),
        "n_unique_inputs_verified": len(unique_inputs),
        "n_shards_per_arm": len(all_shards),
        "n_total_tasks": len(tasks),
        "skipped_ok": skipped_ok,
        "tasks_by_flavour": {k: len(v) for k, v in by_flavour.items()},
        "arm_setup_status": arm_setup_status,
        "tasks_json": str(tasks_json),
        "submit_files": sub_files,
        "schedd": args.schedd,
        "clusters": {},
    }

    if args.submit and not args.dry_run:
        for flavour, sub_file in sorted(sub_files.items()):
            proc = subprocess.run(
                ["condor_submit", "-name", args.schedd, sub_file],
                check=True,
                capture_output=True,
                text=True,
            )
            manifest["clusters"][flavour] = proc.stdout.strip()
            print(f"[submitted {flavour}] {proc.stdout.strip()}")

    atomic_write_json(manifest_json, manifest)

    print(f"Phase F manifest ready: {manifest_json}")
    print(f"  Suite                    : {args.suite}")
    print(f"  Worker script            : {worker_sh}")
    print(f"  Verified EOS input files : {len(unique_inputs)}/{len(unique_inputs)}")
    print(f"  Shards per arm           : {len(all_shards)} ({', '.join(args.groups)})")
    print(
        f"  Total Condor tasks       : {len(tasks)} "
        f"(skipped_ok={skipped_ok}, expected={len(args.arms) * len(all_shards)})"
    )
    print(f"  By flavour               : {manifest['tasks_by_flavour']}")
    for arm_id, st in arm_setup_status.items():
        tag = "READY" if st["exists"] else "PENDING_BUILD"
        sha_note = f" sha={st['manifest_git_sha'][:8]}" if st.get("manifest_git_sha") else ""
        print(f"  Arm {arm_id:12s}: [{tag:13s}]{sha_note} {st['setup_sh']}")
    for flav, sp in sub_files.items():
        print(f"  Submit ({flav:12s}): {sp} ({os.path.getsize(sp)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
