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
    VAL_RUNS_ROOT,
    VALID_GROUPS,
    atomic_write_json,
    build_suite_shards,
    sha_matches,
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


def _read_build_manifest(setup_sh: str) -> dict[str, Any] | None:
    manifest_p = Path(setup_sh).parent / "build_manifest.json"
    if not manifest_p.is_file():
        return None
    try:
        data = json.loads(manifest_p.read_text())
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _read_build_manifest_sha(setup_sh: str) -> str | None:
    manifest = _read_build_manifest(setup_sh)
    if manifest is None:
        return None
    sha = manifest.get("git_sha")
    return str(sha).strip() if isinstance(sha, str) and sha.strip() else None


def _sha_matches(obs_sha: str | None, exp_sha: str | None) -> bool:
    return sha_matches(obs_sha, exp_sha)


def _shard_provenance_matches(
    summary: dict[str, Any],
    expected_prov: dict[str, Any],
    *,
    allow_unverified_baseline: bool = False,
) -> tuple[bool, list[str]]:
    """Verify full shard provenance before `--only-missing` skips/reuses an existing shard."""
    reasons: list[str] = []
    if summary.get("status") != "ok":
        reasons.append(f"status={summary.get('status')}")

    obs_sha = summary.get("git_sha") or summary.get("build_git_sha")
    exp_sha = expected_prov.get("git_sha")
    if exp_sha:
        if not isinstance(obs_sha, str) or not _sha_matches(obs_sha, exp_sha):
            reasons.append(f"git_sha(obs={obs_sha},exp={exp_sha})")
    elif not allow_unverified_baseline:
        reasons.append("git_sha_missing")

    for k in ("arm", "shard_tag", "input_file", "mode"):
        if summary.get(k) != expected_prov.get(k):
            reasons.append(f"{k}(obs={summary.get(k)},exp={expected_prov.get(k)})")

    obs_skip = summary.get("skip")
    if obs_skip is None or int(obs_skip) != int(expected_prov["skip"]):
        reasons.append(f"skip(obs={obs_skip},exp={expected_prov['skip']})")

    obs_nev = summary.get("nevents_requested", summary.get("nevents"))
    if obs_nev is None or int(obs_nev) != int(expected_prov["nevents"]):
        reasons.append(f"nevents(obs={obs_nev},exp={expected_prov['nevents']})")

    if "rotated" not in summary or bool(summary["rotated"]) != bool(expected_prov["rotated"]):
        reasons.append(f"rotated(obs={summary.get('rotated')},exp={expected_prov['rotated']})")

    if "mrd_enabled" not in summary or bool(summary["mrd_enabled"]) != bool(expected_prov["mrd_enabled"]):
        reasons.append(f"mrd_enabled(obs={summary.get('mrd_enabled')},exp={expected_prov['mrd_enabled']})")

    obs_mrd_sw = summary.get("mrd_switches") or {}
    exp_mrd_sw = expected_prov.get("mrd_switches") or {}
    if obs_mrd_sw != exp_mrd_sw:
        reasons.append(f"mrd_switches(obs={obs_mrd_sw},exp={exp_mrd_sw})")

    obs_abl = summary.get("ablation_switches") or {}
    exp_abl = expected_prov.get("ablation_switches") or {}
    if obs_abl != exp_abl:
        reasons.append(f"ablation_switches(obs={obs_abl},exp={exp_abl})")

    obs_mat = str(summary.get("material_map") or "")
    exp_mat = str(expected_prov.get("material_map") or "")
    if obs_mat != exp_mat:
        reasons.append(f"material_map(obs={obs_mat},exp={exp_mat})")

    if expected_prov.get("b1_compat_ntup") and expected_prov.get("mode") != "overlay":
        obs_rm = summary.get("ntup_readout_mode")
        obs_rot = summary.get("ntup_readout_acts_rotation")
        if obs_rm != "inject_b1_rot":
            reasons.append(f"ntup_readout_mode(obs={obs_rm},exp=inject_b1_rot)")
        if obs_rot is not True:
            reasons.append(f"ntup_readout_acts_rotation(obs={obs_rot},exp=True)")

    return (len(reasons) == 0), reasons


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare Phase F / F-v2 / F-v3 HTCondor validation tasks.")
    parser.add_argument("--run-id", default="phase_f_v2", help="Run identifier under validation_runs/")
    parser.add_argument(
        "--suite",
        default="v2_part2",
        choices=("v2_part2", "v2_part1", "v1_pilot", "v3_core", "v3_mrd", "v3_b1ift", "v4_aligned_mat"),
        help="Validation suite preset: v2_part2/v3_core (8 arms, 31 shards), v2_part1 (16 B1 ablation arms, 12 shards), v3_mrd (4 MR D arms, 12 shards), v3_b1ift (B1_ift, 7 4-st shards), v4_aligned_mat (B0_prereq_aligned_mat, 7 4-st shards), v1_pilot (legacy)",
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
        help="Skip (arm, shard) pairs that already have status=='ok' AND full matching provenance in summary.json",
    )
    parser.add_argument(
        "--allow-unverified-baseline",
        action="store_true",
        help="Allow legacy/dry-run preparation when build_manifest.json or expected_git_sha verification is unavailable (default: strict fail-closed)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Verify inputs/paths without submitting")
    parser.add_argument("--submit", action="store_true", help="Submit generated .sub files to HTCondor")
    parser.add_argument("--schedd", default=None, help="Explicit HTCondor schedd name (required with --submit)")
    args = parser.parse_args()

    default_arms, suite_shards = build_suite_shards(args.suite)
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

    all_shards = [s for s in suite_shards if s["group"] in set(args.groups)]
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

    # 2. Check arm setup.sh availability & verify expected_git_sha against build_manifest.json (fail-closed!)
    arm_setup_status: dict[str, dict[str, Any]] = {}
    for arm_id in args.arms:
        spec = dict(ARM_SPECS[arm_id])
        if arm_id in setup_overrides:
            spec["setup_sh"] = setup_overrides[arm_id]
        exists = os.path.isfile(spec["setup_sh"])
        manifest_obj = _read_build_manifest(spec["setup_sh"]) if exists else None
        manifest_sha = (
            str(manifest_obj.get("git_sha")).strip()
            if (manifest_obj and isinstance(manifest_obj.get("git_sha"), str) and manifest_obj.get("git_sha").strip())
            else None
        )
        expected_sha = spec.get("expected_git_sha")
        sha_match: bool | None = None
        if expected_sha and manifest_sha:
            sha_match = _sha_matches(manifest_sha, expected_sha)
        manifest_status_ok = bool(
            manifest_obj is not None
            and manifest_obj.get("status", "ok") == "ok"
            and int(manifest_obj.get("verify_rc", 0)) == 0
            and int(manifest_obj.get("ctest_rc", 0)) == 0
        )
        arm_mat = str(spec.get("material_map") or "")
        if arm_mat and not os.path.isfile(arm_mat):
            print(f"ERROR: Arm {arm_id} material_map missing: {arm_mat}", file=sys.stderr)
            return 2
        arm_setup_status[arm_id] = {
            "setup_sh": spec["setup_sh"],
            "exists": exists,
            "expected_git_sha": expected_sha,
            "manifest_git_sha": manifest_sha,
            "sha_match": sha_match,
            "manifest_status_ok": manifest_status_ok,
            "material_map": arm_mat or None,
        }
        if not args.allow_unverified_baseline:
            if not exists:
                print(f"ERROR: Arm {arm_id} setup.sh missing: {spec['setup_sh']}", file=sys.stderr)
                return 3
            if manifest_sha is None:
                print(
                    f"ERROR: Arm {arm_id} missing verified build_manifest.json/git_sha for {spec['setup_sh']} "
                    "(pass --allow-unverified-baseline only for legacy dry-run/tests)",
                    file=sys.stderr,
                )
                return 5
            if sha_match is not True:
                print(
                    f"ERROR: Arm {arm_id} build SHA verification failed (sha_match={sha_match}): "
                    f"expected={expected_sha}, manifest={manifest_sha} in {spec['setup_sh']}",
                    file=sys.stderr,
                )
                return 5
            if not manifest_status_ok:
                print(
                    f"ERROR: Arm {arm_id} build_manifest.json status/verify_rc/ctest_rc not ok in {spec['setup_sh']}: "
                    f"status={manifest_obj.get('status')} verify_rc={manifest_obj.get('verify_rc')} ctest_rc={manifest_obj.get('ctest_rc')}",
                    file=sys.stderr,
                )
                return 5
        else:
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
    stale_requeued = 0
    for arm_id in args.arms:
        spec = dict(ARM_SPECS[arm_id])
        if arm_id in setup_overrides:
            spec["setup_sh"] = setup_overrides[arm_id]
        eff_git_sha = arm_setup_status[arm_id]["manifest_git_sha"] or spec.get("expected_git_sha")
        for shard in all_shards:
            out_dir = run_dir / "shards" / arm_id / shard["shard_tag"]
            expected_prov = {
                "git_sha": eff_git_sha,
                "arm": arm_id,
                "shard_tag": shard["shard_tag"],
                "input_file": shard["input_file"],
                "skip": shard["skip"],
                "nevents": shard["nevents"],
                "mode": shard["mode"],
                "rotated": bool(spec.get("rotated", False)),
                "mrd_enabled": bool(spec.get("mrd_enabled", False)),
                "mrd_switches": dict(spec.get("mrd_switches", {})),
                "ablation_switches": dict(spec.get("ablation_switches", {})),
                "material_map": str(spec.get("material_map") or ""),
                "b1_compat_ntup": bool(spec.get("b1_compat_ntup", False)),
            }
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
                        s_obj = json.loads(sj.read_text())
                        ls_obj = json.loads(lsj.read_text())
                        logs_ok = (
                            not ls_obj.get("any_log_missing")
                            and not ls_obj.get("any_log_empty")
                            and not ls_obj.get("any_terminal_failed")
                        )
                        prov_ok, _ = _shard_provenance_matches(
                            s_obj,
                            expected_prov,
                            allow_unverified_baseline=args.allow_unverified_baseline,
                        )
                        if logs_ok and prov_ok:
                            skipped_ok += 1
                            continue
                        stale_requeued += 1
                    except Exception:
                        stale_requeued += 1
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
                "expected_git_sha": eff_git_sha,
                "rotated": bool(spec.get("rotated", False)),
                "flag_style": spec.get("flag_style", "none"),
                "reco_extra": list(spec.get("reco_extra", [])),
                "ntup_extra": list(spec.get("ntup_extra", [])),
                "material_map": str(spec.get("material_map") or ""),
                "b1_compat_ntup": bool(spec.get("b1_compat_ntup", False)),
                "expect_merge_native": bool(spec.get("expect_merge_native", False)),
                "overlay_rot_arg": spec.get("overlay_rot_arg", "none"),
                "mrd_enabled": bool(spec.get("mrd_enabled", False)),
                "mrd_switches": dict(spec.get("mrd_switches", {})),
                "ablation_switches": dict(spec.get("ablation_switches", {})),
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
        "allow_unverified_baseline": bool(args.allow_unverified_baseline),
        "arms": args.arms,
        "groups": args.groups,
        "worker_sh": str(worker_sh),
        "n_unique_inputs_verified": len(unique_inputs),
        "n_shards_per_arm": len(all_shards),
        "shards": [
            {
                "shard_tag": s["shard_tag"],
                "group": s["group"],
                "mode": s["mode"],
                "dataset_id": s["dataset_id"],
                "input_file": s["input_file"],
                "skip": s["skip"],
                "nevents": s["nevents"],
                "run_bwd": bool(s.get("run_bwd", s["mode"] in ("mc_3st", "mc_4st"))),
                "run_merge": bool(s.get("run_merge", s["mode"] == "mc_4st")),
                "run_roundtrip": bool(s.get("run_roundtrip", False)),
                "expect_poca_roundtrip": bool(s.get("expect_poca_roundtrip", False)),
                "expect_pixelps_roundtrip": bool(s.get("expect_pixelps_roundtrip", False)),
            }
            for s in all_shards
        ],
        "n_total_tasks": len(tasks),
        "skipped_ok": skipped_ok,
        "stale_requeued": stale_requeued,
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
