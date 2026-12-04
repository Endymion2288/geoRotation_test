#!/usr/bin/env python3
"""HTCondor Phase 4B Validation Launcher for `feat/georotation-tracking-mr` (Tier-3 EOS install).

Phases:
  - `--phase canary`: 5 fast fail-fast shards (Muon 100116, Dark Photon 110051 w/ 9-layer & POCA,
    Overlay 008749, Real Data 020012 rotated default + unrotated).
  - `--phase full`: Full 200-shard validation campaign:
      * Batch A (`mc_overlay`, 196 shards, longlunch):
          - 100116 (50k = 50x1000), 100117 (50k = 50x1000)
          - 110051 (20k = 40x500 w/ 9-layer states + POCA), 110033 (10k = 20x500 w/ POCA)
          - Overlay Tier-2 36 shards (008749 + 10004X, 908,731 evts)
      * Batch B (`realdata_full`, 4 shards, workday):
          - Full RAW segments of 015849 (rot default & --no-geometryRotation) and
            020012 FASERNU-05 PixelPreshower (rot default & --no-geometryRotation)

Strict HTCondor & AFS rules:
  - Queries live schedds (`condor_status -schedd` & `condor_q -totals`) and HARD EXCLUDES `bigbird21.cern.ch`.
  - Places `.sub`, `executable`, `output`, `error`, `log`, and `initialdir` strictly on AFS
    `~/condor/geoRotation_test/sazhang_combined_mr/` (tiny footprint).
  - Passes EOS output directories via frozen `tasks.json`; saves manifest to
    `/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/condor_manifest.json`.
"""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.submit_mr_matrix import HARD_EXCLUDED_SCHEDDS, rank_bigbird_schedds  # noqa: E402

SAMPLES_JSON = REPO_ROOT / "configs" / "mr_matrix_samples.json"
TIER3_CALYPSO_RUN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run"
)
CALYPSO_GIT_SHA = "17d5d485789c67ff384141cfd1882231fce3e28f"
VAL_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation")
AFS_SUBMIT_ROOT = Path.home() / "condor" / "geoRotation_test" / "sazhang_combined_mr"
PREBUILT_REDUCE = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/bin/mr_matrix_reduce_athena24")
PREBUILT_ACTS_TO_FASER = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/bin/overlay_acts_to_faser_athena24"
)


def query_best_schedd(out_root: Path, exclude_schedds: Sequence[str], suffix: str) -> tuple[str, list[dict[str, Any]], str, str]:
    load_txt = subprocess.check_output(
        ["condor_status", "-schedd", "-af", "Name", "Machine", "TotalRunningJobs", "TotalIdleJobs", "MaxJobsRunning"],
        text=True,
    )
    (out_root / f"schedd_load{suffix}.txt").write_text(load_txt)
    ranked = rank_bigbird_schedds(load_txt, exclude_schedds=exclude_schedds)
    if not ranked:
        raise RuntimeError("No healthy 2-digit EL9 bigbird schedd available after hard-excluding bigbird21.cern.ch")
    best = ranked[0]["name"]
    if best in HARD_EXCLUDED_SCHEDDS:
        raise RuntimeError(f"HARD EXCLUDED schedd selected: {best}")
    queue_txt = subprocess.check_output(["condor_q", "-name", best, "-totals"], text=True)
    (out_root / f"schedd_queue{suffix}.txt").write_text(queue_txt)
    return best, ranked, load_txt, queue_txt


def freeze_assets(val_root: Path) -> tuple[Path, Path, Path]:
    frozen_code = val_root / "frozen" / "code"
    frozen_bin = val_root / "frozen" / "bin"
    frozen_code.mkdir(parents=True, exist_ok=True)
    frozen_bin.mkdir(parents=True, exist_ok=True)

    runner_dst = frozen_code / "sazhang_val_runners.py"
    shutil.copy2(REPO_ROOT / "configs" / "sazhang_val_runners.py", runner_dst)
    runner_dst.chmod(0o755)

    for src, name in ((PREBUILT_REDUCE, "mr_matrix_reduce"), (PREBUILT_ACTS_TO_FASER, "overlay_acts_to_faser")):
        if not src.is_file():
            raise FileNotFoundError(f"Missing prebuilt binary: {src}")
        dst = frozen_bin / name
        shutil.copy2(src, dst)
        dst.chmod(0o755)

    return runner_dst, frozen_bin / "mr_matrix_reduce", frozen_bin / "overlay_acts_to_faser"


def make_mc_task(
    *,
    dataset_id: str,
    file_id: str,
    input_file: str,
    skip: int,
    nevents: int,
    chunk_tag: str,
    write_states: bool,
    shards_root: Path,
    runner_script: Path,
    reduce_bin: Path,
) -> dict[str, Any]:
    tid = f"mc_{dataset_id}_{file_id}_{chunk_tag}"
    sdir = shards_root / "mc" / dataset_id / f"{file_id}_{chunk_tag}"
    expected = [
        str(sdir / "summary.json"),
        str(sdir / "mc_extra_and_phys.json"),
        str(sdir / "3station_forward_metrics.json"),
        str(sdir / "3station_backward_metrics.json"),
        str(sdir / "4station_ift_forward_metrics.json"),
        str(sdir / "4station_ift_backward_metrics.json"),
    ]
    return {
        "task_id": tid,
        "task_kind": "mc",
        "dataset_id": dataset_id,
        "file_id": file_id,
        "input_file": input_file,
        "skip_events": int(skip),
        "nevents": int(nevents),
        "write_states": bool(write_states),
        "geom": "TI12MC04",
        "cond_tag": "OFLCOND-FASER-05",
        "is_mc": True,
        "geometry_rotation": True,
        "output_dir": str(sdir),
        "expected_outputs": expected,
        "calypso_run": str(TIER3_CALYPSO_RUN),
        "calypso_git_sha": CALYPSO_GIT_SHA,
        "runner_script": str(runner_script),
        "reduce_bin": str(reduce_bin),
        "acts_to_faser_bin": "",
    }


def make_overlay_task(
    *,
    dataset_id: str,
    pos_bin: int,
    neg_bin: int,
    is_mc: bool,
    input_file: str,
    nevents: int,
    shards_root: Path,
    runner_script: Path,
    acts_to_faser_bin: Path,
) -> dict[str, Any]:
    tid = f"overlay_{dataset_id}_PosBin{pos_bin}_NegBin{neg_bin}"
    sdir = shards_root / "overlay" / dataset_id / f"PosBin{pos_bin}_NegBin{neg_bin}"
    return {
        "task_id": tid,
        "task_kind": "overlay",
        "dataset_id": dataset_id,
        "file_id": f"{dataset_id}_P{pos_bin}_N{neg_bin}",
        "pos_bin": int(pos_bin),
        "neg_bin": int(neg_bin),
        "is_mc": bool(is_mc),
        "input_file": input_file,
        "nevents": int(nevents),
        "geom": "TI12MC04",
        "cond_tag": "OFLCOND-FASER-05",
        "geometry_rotation": True,
        "output_dir": str(sdir),
        "expected_outputs": [
            str(sdir / "summary.json"),
            str(sdir / "overlay_metrics.json"),
        ],
        "calypso_run": str(TIER3_CALYPSO_RUN),
        "calypso_git_sha": CALYPSO_GIT_SHA,
        "runner_script": str(runner_script),
        "reduce_bin": "",
        "acts_to_faser_bin": str(acts_to_faser_bin),
    }


def make_realdata_task(
    *,
    dataset_id: str,
    input_file: str,
    geom: str,
    cond_tag: str,
    geometry_rotation: bool,
    nevents: int,
    shards_root: Path,
    runner_script: Path,
) -> dict[str, Any]:
    tag = "rot_default" if geometry_rotation else "unrot_ctrl"
    tid = f"realdata_{dataset_id}_{tag}"
    sdir = shards_root / "realdata" / dataset_id / tag
    return {
        "task_id": tid,
        "task_kind": "realdata",
        "dataset_id": dataset_id,
        "file_id": f"{dataset_id}_seg00010",
        "input_file": input_file,
        "geom": geom,
        "cond_tag": cond_tag,
        "is_mc": False,
        "geometry_rotation": bool(geometry_rotation),
        "nevents": int(nevents),
        "output_dir": str(sdir),
        "expected_outputs": [
            str(sdir / "summary.json"),
            str(sdir / "realdata_metrics.json"),
            str(sdir / "4station_ift_merge_tracks_compact.npz"),
        ],
        "calypso_run": str(TIER3_CALYPSO_RUN),
        "calypso_git_sha": CALYPSO_GIT_SHA,
        "runner_script": str(runner_script),
        "reduce_bin": "",
        "acts_to_faser_bin": "",
    }


def build_canary_tasks(
    samples: dict[str, Any],
    *,
    shards_root: Path,
    runner_script: Path,
    reduce_bin: Path,
    acts_to_faser_bin: Path,
) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    # 1. Muon MC 100116 (200 evts)
    ds_100116 = next(d for d in samples["muon_mc"] if d["dataset_id"] == "100116")
    f0 = ds_100116["files"][0]
    tasks.append(
        make_mc_task(
            dataset_id="100116",
            file_id=f0["file_id"],
            input_file=f0["path"],
            skip=0,
            nevents=200,
            chunk_tag="canary",
            write_states=False,
            shards_root=shards_root,
            runner_script=runner_script,
            reduce_bin=reduce_bin,
        )
    )
    # 2. Dark Photon MC 110051 (100 evts, with 9-layer states + POCA)
    ds_110051 = next(d for d in samples["dark_photon_mc"] if d["dataset_id"] == "110051")
    f0_dp = ds_110051["files"][0]
    tasks.append(
        make_mc_task(
            dataset_id="110051",
            file_id=f0_dp["file_id"],
            input_file=f0_dp["path"],
            skip=0,
            nevents=100,
            chunk_tag="canary",
            write_states=True,
            shards_root=shards_root,
            runner_script=runner_script,
            reduce_bin=reduce_bin,
        )
    )
    # 3. Overlay 008749 PosBin0_NegBin0 (1000 evts)
    ov = samples["overlay"]
    rdo0 = ov["rdo_pattern"].format(root_dir=ov["root_dir"], dataset="008749", pos_bin=0, neg_bin=0)
    tasks.append(
        make_overlay_task(
            dataset_id="008749",
            pos_bin=0,
            neg_bin=0,
            is_mc=False,
            input_file=rdo0,
            nevents=1000,
            shards_root=shards_root,
            runner_script=runner_script,
            acts_to_faser_bin=acts_to_faser_bin,
        )
    )
    # 4 & 5. Real Data 020012 (500 evts RAW, rotated default & --no-geometryRotation)
    p_020012 = next(p for p in samples["real_data"]["periods"] if p["dataset_id"] == "data_2025_020012")
    for rot in (True, False):
        tasks.append(
            make_realdata_task(
                dataset_id="data_2025_020012",
                input_file=p_020012["raw_path"],
                geom=p_020012["geom_preset"],
                cond_tag=p_020012["conditions"],
                geometry_rotation=rot,
                nevents=500,
                shards_root=shards_root,
                runner_script=runner_script,
            )
        )
    return tasks


def build_full_batches(
    samples: dict[str, Any],
    *,
    shards_root: Path,
    runner_script: Path,
    reduce_bin: Path,
    acts_to_faser_bin: Path,
) -> list[tuple[str, list[dict[str, Any]], dict[str, Any]]]:
    mc_ov_tasks: list[dict[str, Any]] = []

    # 1. Muon MC: 100116 (50k = 50x1000) & 100117 (50k = 50x1000)
    for dsid in ("100116", "100117"):
        ds = next(d for d in samples["muon_mc"] if d["dataset_id"] == dsid)
        for fspec in ds["files"]:
            total = int(fspec["matrix_nevents"])
            step = 1000
            for idx, skip in enumerate(range(int(fspec["matrix_skip"]), int(fspec["matrix_skip"]) + total, step)):
                nev = min(step, int(fspec["matrix_skip"]) + total - skip)
                mc_ov_tasks.append(
                    make_mc_task(
                        dataset_id=dsid,
                        file_id=fspec["file_id"],
                        input_file=fspec["path"],
                        skip=skip,
                        nevents=nev,
                        chunk_tag=f"c{idx:02d}",
                        write_states=False,
                        shards_root=shards_root,
                        runner_script=runner_script,
                        reduce_bin=reduce_bin,
                    )
                )

    # 2. Dark Photon MC: 110051 (20k = 100x200 w/ 9-layer states) & 110033 (10k = 40x250)
    # Calibrated from canary timing (~8.3 s/evt on 110051 4-CKF + 3-PHYS -> ~27 min/shard on longlunch)
    for dsid, write_st, step in (("110051", True, 200), ("110033", False, 250)):
        ds = next(d for d in samples["dark_photon_mc"] if d["dataset_id"] == dsid)
        for fspec in ds["files"]:
            total = int(fspec["matrix_nevents"])
            for idx, skip in enumerate(range(int(fspec["matrix_skip"]), int(fspec["matrix_skip"]) + total, step)):
                nev = min(step, int(fspec["matrix_skip"]) + total - skip)
                mc_ov_tasks.append(
                    make_mc_task(
                        dataset_id=dsid,
                        file_id=fspec["file_id"],
                        input_file=fspec["path"],
                        skip=skip,
                        nevents=nev,
                        chunk_tag=f"c{idx:02d}",
                        write_states=write_st,
                        shards_root=shards_root,
                        runner_script=runner_script,
                        reduce_bin=reduce_bin,
                    )
                )

    # 3. Overlay Tier-2 36 shards (008749 + 10004X, full 908,731 evts)
    ov = samples["overlay"]
    ds_meta = {d["dataset_id"]: d for d in ov["datasets"]}
    sub_spec = ov["subsets"]["tier2_36"]
    for ov_ds in sub_spec["datasets"]:
        is_mc = bool(ds_meta[ov_ds]["is_mc"])
        for pb, nb in sub_spec["pairs"]:
            rdo = ov["rdo_pattern"].format(root_dir=ov["root_dir"], dataset=ov_ds, pos_bin=pb, neg_bin=nb)
            mc_ov_tasks.append(
                make_overlay_task(
                    dataset_id=ov_ds,
                    pos_bin=int(pb),
                    neg_bin=int(nb),
                    is_mc=is_mc,
                    input_file=rdo,
                    nevents=-1,
                    shards_root=shards_root,
                    runner_script=runner_script,
                    acts_to_faser_bin=acts_to_faser_bin,
                )
            )

    # 4. Real Data Full Segments (015849 & 020012, rot default + --no-geometryRotation)
    rd_tasks: list[dict[str, Any]] = []
    periods = {p["dataset_id"]: p for p in samples["real_data"]["periods"]}
    for dsid in ("data_2024_caloNu_015849", "data_2025_020012"):
        p = periods[dsid]
        for rot in (True, False):
            rd_tasks.append(
                make_realdata_task(
                    dataset_id=dsid,
                    input_file=p["raw_path"],
                    geom=p["geom_preset"],
                    cond_tag=p["conditions"],
                    geometry_rotation=rot,
                    nevents=-1,
                    shards_root=shards_root,
                    runner_script=runner_script,
                )
            )

    return [
        ("batch_mc_overlay", mc_ov_tasks, {"flavour": "longlunch", "memory_mb": 3500, "disk_gb": 8}),
        ("batch_realdata_full", rd_tasks, {"flavour": "workday", "memory_mb": 4000, "disk_gb": 14}),
    ]


def task_complete(task: dict[str, Any]) -> bool:
    s_p = Path(task["output_dir"]) / "summary.json"
    if not s_p.is_file():
        return False
    try:
        if json.loads(s_p.read_text()).get("status") != "ok":
            return False
    except Exception:
        return False
    return all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in task.get("expected_outputs", []))


def submit_one_batch(
    *,
    batch_name: str,
    tasks: list[dict[str, Any]],
    eos_batch_dir: Path,
    afs_batch_dir: Path,
    flavour: str,
    memory_mb: int,
    disk_gb: int,
    schedd: str,
    do_submit: bool,
) -> dict[str, Any]:
    eos_batch_dir.mkdir(parents=True, exist_ok=True)
    afs_batch_dir.mkdir(parents=True, exist_ok=True)
    afs_logs = afs_batch_dir / "logs"
    afs_logs.mkdir(parents=True, exist_ok=True)

    for t in tasks:
        Path(t["output_dir"]).mkdir(parents=True, exist_ok=True)

    tasks_json = eos_batch_dir / "tasks.json"
    tasks_json.write_text(json.dumps(tasks, indent=2) + "\n")

    afs_worker = afs_batch_dir / "worker.sh"
    shutil.copy2(REPO_ROOT / "scripts" / "sazhang_val_worker.sh", afs_worker)
    afs_worker.chmod(0o755)

    sub_file = afs_batch_dir / f"{batch_name}.sub"
    sub_content = (
        f"universe = vanilla\n"
        f"initialdir = {afs_batch_dir}\n"
        f"executable = {afs_worker}\n"
        f"arguments = {tasks_json} $(Process)\n"
        f"request_cpus = 1\n"
        f"request_memory = {int(memory_mb)}MB\n"
        f"request_disk = {int(disk_gb)}GB\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "{flavour}"\n'
        f'+GeoRotationStage = "SazhangMR_Phase4B_{batch_name}"\n'
        f"getenv = False\n"
        f"should_transfer_files = YES\n"
        f'transfer_output_files = ""\n'
        f"output = {afs_logs}/{batch_name}.$(Cluster).$(Process).out\n"
        f"error = {afs_logs}/{batch_name}.$(Cluster).$(Process).err\n"
        f"log = {afs_logs}/{batch_name}.events.log\n"
        f"queue {len(tasks)}\n"
    )
    sub_file.write_text(sub_content)

    cluster_id = None
    cluster_stdout = None
    if do_submit and tasks:
        cluster_stdout = subprocess.check_output(
            ["condor_submit", "-name", schedd, str(sub_file)], text=True
        ).strip()
        for tok in cluster_stdout.split():
            if tok.endswith(".") and tok[:-1].isdigit():
                cluster_id = int(tok[:-1])
                break

    return {
        "batch_name": batch_name,
        "n_jobs": len(tasks),
        "flavour": flavour,
        "memory_mb": memory_mb,
        "disk_gb": disk_gb,
        "tasks_json": str(tasks_json),
        "afs_submit_dir": str(afs_batch_dir),
        "submit_file": str(sub_file),
        "submit_file_bytes": sub_file.stat().st_size,
        "afs_logs_dir": str(afs_logs),
        "schedd": schedd,
        "cluster_id": cluster_id,
        "cluster_stdout": cluster_stdout,
        "submitted": bool(do_submit and tasks),
    }


def split_missing_mc_task(task: dict[str, Any], split_size: int) -> list[dict[str, Any]]:
    """Split a timed-out MC task into non-overlapping sub-shards of `split_size` events."""
    if task.get("task_kind") != "mc" or split_size <= 0 or int(task["nevents"]) <= split_size:
        return [task]
    base_dir = Path(task["output_dir"])
    parent_dir = base_dir.parent
    base_name = base_dir.name
    start_skip = int(task["skip_events"])
    total_nev = int(task["nevents"])
    out: list[dict[str, Any]] = []
    idx = 0
    cur = start_skip
    while cur < start_skip + total_nev:
        nev = min(split_size, start_skip + total_nev - cur)
        sub_name = f"{base_name}_s{idx:02d}"
        sdir = parent_dir / sub_name
        sub_t = dict(task)
        sub_t["task_id"] = f"{task['task_id']}_s{idx:02d}"
        sub_t["skip_events"] = cur
        sub_t["nevents"] = nev
        sub_t["output_dir"] = str(sdir)
        sub_t["expected_outputs"] = [
            str(sdir / Path(p).name) for p in task.get("expected_outputs", [])
        ]
        if not task_complete(sub_t):
            out.append(sub_t)
        cur += nev
        idx += 1
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Submit Phase 4B HTCondor validation jobs.")
    parser.add_argument("--phase", required=True, choices=["canary", "full"])
    parser.add_argument("--exclude-schedd", action="append", default=[])
    parser.add_argument("--resubmit-missing", action="store_true")
    parser.add_argument("--split-mc-events", type=int, default=0, help="Split missing MC tasks into sub-shards of this many events on retry")
    parser.add_argument("--retry-flavour", default="", help="Override Condor JobFlavour on --resubmit-missing (e.g. workday)")
    parser.add_argument("--retry-tag", default="retry", help="Batch suffix for --resubmit-missing")
    parser.add_argument("--only-batch", default="", help="Optional batch_name filter (e.g. batch_mc_overlay)")
    parser.add_argument("--from-tasks-json", type=Path, default=None, help="Optional existing tasks.json to filter missing tasks from")
    parser.add_argument("--timeout-s", type=int, default=0, help="Optional per-shard worker timeout in seconds")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.submit and args.dry_run:
        parser.error("Cannot pass both --submit and --dry-run")

    samples = json.loads(SAMPLES_JSON.read_text())
    val_root = VAL_ROOT / "canary" if args.phase == "canary" else VAL_ROOT
    shards_root = val_root / "shards"
    val_root.mkdir(parents=True, exist_ok=True)
    shards_root.mkdir(parents=True, exist_ok=True)
    afs_phase_root = AFS_SUBMIT_ROOT / args.phase
    afs_phase_root.mkdir(parents=True, exist_ok=True)

    runner_script, reduce_bin, acts_to_faser_bin = freeze_assets(val_root)
    suffix = f"_{args.phase}" + (f"_{args.retry_tag}" if args.resubmit_missing else "")
    schedd, ranked, _, queue_txt = query_best_schedd(val_root, args.exclude_schedd, suffix=suffix)

    if args.phase == "canary":
        batch_specs = [
            (
                "canary",
                build_canary_tasks(
                    samples,
                    shards_root=shards_root,
                    runner_script=runner_script,
                    reduce_bin=reduce_bin,
                    acts_to_faser_bin=acts_to_faser_bin,
                ),
                {"flavour": "longlunch", "memory_mb": 3500, "disk_gb": 10},
            )
        ]
    elif args.from_tasks_json is not None:
        loaded_tasks = json.loads(args.from_tasks_json.read_text())
        for t in loaded_tasks:
            t["runner_script"] = str(runner_script)
            if args.timeout_s > 0:
                t["timeout_s"] = int(args.timeout_s)
        batch_specs = [
            (
                "batch_mc_overlay",
                loaded_tasks,
                {"flavour": args.retry_flavour or "microcentury", "memory_mb": 3500, "disk_gb": 8},
            )
        ]
    else:
        batch_specs = build_full_batches(
            samples,
            shards_root=shards_root,
            runner_script=runner_script,
            reduce_bin=reduce_bin,
            acts_to_faser_bin=acts_to_faser_bin,
        )

    batch_records: list[dict[str, Any]] = []
    for bname, btasks, bres in batch_specs:
        if args.only_batch and bname != args.only_batch:
            continue
        flavour = bres["flavour"]
        if args.resubmit_missing:
            missing = [t for t in btasks if not task_complete(t)]
            if args.split_mc_events > 0:
                expanded: list[dict[str, Any]] = []
                for t in missing:
                    expanded.extend(split_missing_mc_task(t, args.split_mc_events))
                btasks = expanded
            else:
                btasks = missing
            if not btasks:
                print(f"[INFO] Batch {bname}: 0 missing tasks; skipping.")
                continue
            bname_eff = f"{bname}_{args.retry_tag}"
            if args.retry_flavour:
                flavour = args.retry_flavour
        else:
            bname_eff = bname
        rec = submit_one_batch(
            batch_name=bname_eff,
            tasks=btasks,
            eos_batch_dir=val_root / "batches" / bname_eff,
            afs_batch_dir=afs_phase_root / bname_eff,
            flavour=flavour,
            memory_mb=bres["memory_mb"],
            disk_gb=bres["disk_gb"],
            schedd=schedd,
            do_submit=args.submit,
        )
        batch_records.append(rec)

    manifest = {
        "schema_version": 1,
        "phase": args.phase,
        "resubmit_missing": bool(args.resubmit_missing),
        "split_mc_events": int(args.split_mc_events),
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "tier3_calypso_run": str(TIER3_CALYPSO_RUN),
        "calypso_git_sha": CALYPSO_GIT_SHA,
        "val_root": str(val_root),
        "afs_submit_root": str(afs_phase_root),
        "schedd": schedd,
        "hard_excluded_schedds": sorted(HARD_EXCLUDED_SCHEDDS),
        "top_schedds": ranked[:6],
        "schedd_queue_totals": queue_txt.strip(),
        "total_jobs": sum(r["n_jobs"] for r in batch_records),
        "batches": batch_records,
    }
    manifest_name = f"condor_manifest_{args.retry_tag}.json" if args.resubmit_missing else "condor_manifest.json"
    manifest_path = val_root / manifest_name
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
