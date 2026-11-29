#!/usr/bin/env python3
"""HTCondor batch submitter for Stage 10 MR refactor validation matrix (Blueprint §5.5).

Key guarantees:
  - Always queries live `condor_status -schedd` and `condor_q -name <schedd> -totals`
    before submission, saving `schedd_load*.txt` and `schedd_queue*.txt` in manifest.
  - HARD-EXCLUDES `bigbird21.cern.ch` unconditionally (rejects EOS paths).
  - Writes tiny (<1 KB) `.sub` files to `~/condor/geoRotation_test/stage10_mr_refactor/<run_id>/`.
  - Freezes framework scripts (`frozen_code/`) and Athena-compiled C++17 binaries
    (`frozen_bin/`) to EOS `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/<run_id>/`.
  - Supports multi-instance single-pass batching (`--multi-arm-pass`, grouping arms
    by `GeometryRotation` frame for ~5x throughput) as well as `--single-arm` jobs.
  - Supports `--dry-run`, `--submit`, and idempotent `--resubmit-missing`.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs.matrix_realdata_runner import resolve_reco_driver  # noqa: E402
from configs.mr_matrix_configs import (  # noqa: E402
    CORE_ARM_IDS,
    DEFAULT_ROTATED_MATERIAL_MAP,
    DEFAULT_UNROTATED_MATERIAL_MAP,
    EXPLORATORY_ARM_IDS,
    EXPLORATORY_UNROT_ARM_IDS,
    KEY_FOUR_ARMS,
    generate_matrix,
    group_arms_by_frame,
)

# HARD EXCLUSION: bigbird21.cern.ch rejects EOS paths and must NEVER be selected.
HARD_EXCLUDED_SCHEDDS: frozenset[str] = frozenset({"bigbird21.cern.ch"})

DEFAULT_SAMPLES_JSON = REPO_ROOT / "configs" / "mr_matrix_samples.json"
DEFAULT_RESULTS_BASE = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor")
DEFAULT_SUBMIT_BASE = Path.home() / "condor" / "geoRotation_test" / "stage10_mr_refactor"
DEFAULT_CALYPSO_SRC = Path("/eos/home-x/xcheng/FASER/calypso")
DEFAULT_CALYPSO_RUN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/mr_integration/run"
)


def rank_bigbird_schedds(
    schedd_output: str,
    exclude_schedds: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Filter and rank ordinary 2-digit EL9 bigbirdNN.cern.ch schedds, hard-excluding bigbird21."""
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


def query_best_schedd(
    out_root: Path,
    exclude_schedds: Sequence[str] = (),
    suffix: str = "",
) -> tuple[str, list[dict[str, Any]]]:
    load_txt = subprocess.check_output(
        ["condor_status", "-schedd", "-af", "Name", "Machine", "TotalRunningJobs", "TotalIdleJobs", "MaxJobsRunning"],
        text=True,
    )
    (out_root / f"schedd_load{suffix}.txt").write_text(load_txt)
    ranked = rank_bigbird_schedds(load_txt, exclude_schedds=exclude_schedds)
    if not ranked:
        raise RuntimeError("No compatible ordinary 2-digit EL9 bigbird schedd available (after hard-excluding bigbird21)")
    best = ranked[0]["name"]
    if best in HARD_EXCLUDED_SCHEDDS:
        raise RuntimeError(f"Refusing hard-excluded schedd {best}")
    queue_txt = subprocess.check_output(["condor_q", "-name", best, "-totals"], text=True)
    (out_root / f"schedd_queue{suffix}.txt").write_text(queue_txt)
    return best, ranked


def compile_in_athena(src_cpp: Path, out_bin: Path, calypso_source: Path) -> None:
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    tmp_env = out_bin.parent / f".compile_env_{os.getpid()}_{out_bin.name}"
    tmp_env.mkdir(parents=True, exist_ok=True)
    try:
        asetup_input = calypso_source / "asetup.faser"
        asetup_arg = f'--input="{asetup_input}"' if asetup_input.is_file() else ""
        build_script = f"""
export CCACHE_DISABLE=1
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
cd "{tmp_env}"
source "${{ATLAS_LOCAL_ROOT_BASE}}/user/atlasLocalSetup.sh" --quiet
source "${{AtlasSetup}}/scripts/asetup.sh" {asetup_arg} Athena,24.0.41
set -euo pipefail
g++ -O3 -std=c++17 -Wall -Wextra -Wno-unused-parameter -fopenmp "{src_cpp}" -o "{out_bin}" $(root-config --cflags --libs) -lm
"""
        subprocess.run(["bash", "-c", build_script], check=True)
        out_bin.chmod(0o755)
    finally:
        shutil.rmtree(tmp_env, ignore_errors=True)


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


def task_is_complete(task: Mapping[str, Any]) -> bool:
    summary_file = Path(task["output_dir"]) / "summary.json"
    if not summary_file.is_file():
        return False
    try:
        data = json.loads(summary_file.read_text())
        if data.get("status") != "ok":
            return False
    except Exception:
        return False
    for expected in task.get("expected_outputs", []):
        p = Path(expected)
        if not (p.is_file() and p.stat().st_size > 0):
            return False
    return True


def build_mc_tasks(
    samples: Mapping[str, Any],
    *,
    category: str,
    arm_ids: Sequence[str],
    tracking_modes: Sequence[str],
    out_root: Path,
    frozen_code: Path,
    frozen_bin: Path,
    calypso_source: Path,
    calypso_run: Path,
    overlay_calypso_run: Path | None,
    calypso_commit: str,
    multi_arm_pass: bool = True,
    write_states: bool = False,
    write_seeds: bool = False,
    write_measurements: bool = False,
    unrotated_material_map: str = DEFAULT_UNROTATED_MATERIAL_MAP,
    rotated_material_map: str = DEFAULT_ROTATED_MATERIAL_MAP,
    dataset_filter: set[str] | None = None,
    max_files: int | None = None,
    max_events: int | None = None,
) -> list[dict[str, Any]]:
    """Build frozen HTCondor task list for Muon MC or Dark Photon MC."""
    ds_list = samples[category]
    matrix = generate_matrix(include_exploratory=True, include_unrot_exploratory=True)
    arm_batches: list[tuple[str, list[str]]] = []
    if multi_arm_pass:
        grouped = group_arms_by_frame(arm_ids, matrix)
        for frame_name in ("unrotated", "rotated"):
            if grouped[frame_name]:
                arm_batches.append((frame_name, grouped[frame_name]))
    else:
        for aid in arm_ids:
            frame_name = "rotated" if matrix["arms"][aid]["geometry_rotation"] else "unrotated"
            arm_batches.append((f"{frame_name}_{aid}", [aid]))

    tasks: list[dict[str, Any]] = []
    for ds in ds_list:
        dsid = str(ds["dataset_id"])
        if dataset_filter is not None and dsid not in dataset_filter:
            continue
        supported_modes = set(ds.get("supported_tracking_modes", ["3station_forward"]))
        files_slice = ds["files"][:max_files] if max_files is not None else ds["files"]
        for tmode in tracking_modes:
            if tmode not in supported_modes:
                continue
            for batch_label, batch_arms in arm_batches:
                geom_rot = bool(matrix["arms"][batch_arms[0]]["geometry_rotation"])
                ref_arm = "R0_rot_only" if geom_rot else "U0_baseline"
                for fspec in files_slice:
                    fid = str(fspec["file_id"])
                    nev = int(max_events) if max_events is not None else int(fspec["matrix_nevents"])
                    tid = f"{category}_{dsid}_{tmode}_{batch_label}_{fid}"
                    sdir = out_root / "shards" / category / dsid / tmode / batch_label / fid
                    expected_outputs = [str(sdir / f"{aid}_metrics.json") for aid in batch_arms]
                    tasks.append(
                        {
                            "task_id": tid,
                            "task_kind": "mc_tracking",
                            "category": category,
                            "dataset_id": dsid,
                            "file_id": fid,
                            "input_file": str(fspec["path"]),
                            "skip_events": int(fspec["matrix_skip"]),
                            "nevents": nev,
                            "tracking_mode": tmode,
                            "geom": str(ds["geom_preset"]),
                            "cond_tag": str(ds["conditions"]),
                            "abs_pdg": int(ds.get("abs_pdg_signal", 13)),
                            "is_mc": True,
                            "arm_ids": list(batch_arms),
                            "ref_arm_id": ref_arm if ref_arm in batch_arms else "",
                            "geometry_rotation": geom_rot,
                            "single_arm_mode": (not multi_arm_pass),
                            "write_states": bool(write_states),
                            "write_seeds": bool(write_seeds),
                            "write_measurements": bool(write_measurements),
                            "unrotated_material_map": unrotated_material_map,
                            "rotated_material_map": rotated_material_map,
                            "output_dir": str(sdir),
                            "expected_outputs": expected_outputs,
                            "calypso_source": str(calypso_source),
                            "calypso_run": str(calypso_run),
                            "overlay_calypso_run": str(overlay_calypso_run) if overlay_calypso_run else "",
                            "calypso_commit": calypso_commit,
                            "runner_script": str(frozen_code / "matrix_tracking_runner.py"),
                            "reduce_bin": str(frozen_bin / "mr_matrix_reduce"),
                            "flavour": str(ds.get("condor_flavour", "longlunch")),
                            "memory_mb": int(ds.get("request_memory_mb", 3500)),
                            "disk_gb": int(ds.get("request_disk_gb", 8)),
                        }
                    )
    return tasks


def build_overlay_tasks(
    samples: Mapping[str, Any],
    *,
    subset: str,
    arm_ids: Sequence[str],
    out_root: Path,
    frozen_code: Path,
    frozen_bin: Path,
    calypso_source: Path,
    calypso_run: Path,
    overlay_calypso_run: Path | None,
    calypso_commit: str,
    unrotated_material_map: str = DEFAULT_UNROTATED_MATERIAL_MAP,
    rotated_material_map: str = DEFAULT_ROTATED_MATERIAL_MAP,
) -> list[dict[str, Any]]:
    ov = samples["overlay"]
    root_dir = ov["root_dir"]
    rdo_pat = ov["rdo_pattern"]
    ds_meta = {d["dataset_id"]: d for d in ov["datasets"]}
    sub_spec = ov["subsets"][subset]
    matrix = generate_matrix(include_exploratory=True, include_unrot_exploratory=True)

    pairs_by_ds: list[tuple[str, int, int]] = []
    if subset == "tier2_36":
        for ds in sub_spec["datasets"]:
            for pb, nb in sub_spec["pairs"]:
                pairs_by_ds.append((ds, int(pb), int(nb)))
    elif subset == "common_322":
        for ds in sub_spec["datasets"]:
            dmeta = ds_meta[ds]
            missing = {tuple(x) for x in dmeta.get("missing_rdo_pairs", [])}
            excl = {tuple(x) for x in dmeta.get("excluded_non_common_pairs", [])}
            for pb in sub_spec["grid_bins"]:
                for nb in sub_spec["grid_bins"]:
                    if (pb, nb) in missing or (pb, nb) in excl:
                        continue
                    pairs_by_ds.append((ds, int(pb), int(nb)))
    else:
        raise ValueError(f"Unknown overlay subset: {subset!r}")

    tasks: list[dict[str, Any]] = []
    for aid in arm_ids:
        geom_rot = bool(matrix["arms"][aid]["geometry_rotation"])
        for ds, pb, nb in pairs_by_ds:
            dmeta = ds_meta[ds]
            rdo_path = rdo_pat.format(root_dir=root_dir, dataset=ds, pos_bin=pb, neg_bin=nb)
            tid = f"overlay_{aid}_{ds}_PosBin{pb}_NegBin{nb}"
            sdir = out_root / "shards" / "overlay" / aid / ds / f"PosBin{pb}_NegBin{nb}"
            out_nt = str(sdir / f"{tid}_nt.root")
            tasks.append(
                {
                    "task_id": tid,
                    "task_kind": "overlay",
                    "category": "overlay",
                    "arm_id": aid,
                    "dataset_id": ds,
                    "is_mc": bool(dmeta["is_mc"]),
                    "pos_bin": pb,
                    "neg_bin": nb,
                    "input_file": rdo_path,
                    "output_dir": str(sdir),
                    "output_ntuple": out_nt,
                    "expected_outputs": [out_nt],
                    "geom": str(ov["geom_preset"]),
                    "cond_tag": str(ov["conditions"]),
                    "geometry_rotation": geom_rot,
                    "unrotated_material_map": unrotated_material_map,
                    "rotated_material_map": rotated_material_map,
                    "calypso_source": str(calypso_source),
                    "calypso_run": str(calypso_run),
                    "overlay_calypso_run": str(overlay_calypso_run) if overlay_calypso_run else "",
                    "calypso_commit": calypso_commit,
                    "runner_script": str(frozen_code / "matrix_overlay_runner.py"),
                    "acts_to_faser_bin": str(frozen_bin / "overlay_acts_to_faser"),
                    "flavour": str(ov.get("condor_flavour", "longlunch")),
                    "memory_mb": int(ov.get("request_memory_mb", 3500)),
                    "disk_gb": int(ov.get("request_disk_gb", 8)),
                }
            )
    return tasks


def build_realdata_tasks(
    samples: Mapping[str, Any],
    *,
    arm_ids: Sequence[str],
    tracking_modes: Sequence[str],
    out_root: Path,
    frozen_code: Path,
    calypso_source: Path,
    calypso_run: Path,
    overlay_calypso_run: Path | None,
    calypso_commit: str,
    reco_driver: str = "auto",
    input_type: str = "raw",
    unrotated_material_map: str = DEFAULT_UNROTATED_MATERIAL_MAP,
    rotated_material_map: str = DEFAULT_ROTATED_MATERIAL_MAP,
    dataset_filter: set[str] | None = None,
    max_events: int | None = None,
) -> list[dict[str, Any]]:
    rd = samples["real_data"]
    matrix = generate_matrix(include_exploratory=True, include_unrot_exploratory=True)
    tasks: list[dict[str, Any]] = []
    for aid in arm_ids:
        eff_driver = resolve_reco_driver(
            reco_driver,
            matrix["arms"][aid],
            input_type=input_type,
            allow_ntuple_only_arm=(input_type == "xaod"),
        )
        geom_rot = bool(matrix["arms"][aid]["geometry_rotation"])
        for p in rd["periods"]:
            dsid = str(p["dataset_id"])
            if dataset_filter is not None and dsid not in dataset_filter:
                continue
            supported = set(p.get("supported_tracking_modes", ["3station_forward"]))
            for tmode in tracking_modes:
                if tmode not in supported:
                    continue
                tid = f"realdata_{input_type}_{aid}_{dsid}_{tmode}"
                sdir = out_root / "shards" / "real_data" / aid / dsid / tmode
                out_phys = str(sdir / f"{tid}_phys.root")
                in_path = str(p["raw_path"]) if input_type == "raw" else str(p["xaod_path"])
                tasks.append(
                    {
                        "task_id": tid,
                        "task_kind": "real_data",
                        "category": "real_data",
                        "input_type": input_type,
                        "reco_driver": "auto" if eff_driver == "none" else eff_driver,
                        "allow_ntuple_only_arm": (input_type == "xaod"),
                        "arm_id": aid,
                        "dataset_id": dsid,
                        "is_mc": False,
                        "input_file": in_path,
                        "nevents": int(max_events) if (max_events is not None and input_type == "xaod") else -1,
                        "tracking_mode": tmode,
                        "geom": str(p["geom_preset"]),
                        "cond_tag": str(p["conditions"]),
                        "timing_preset": str(p["timing_preset"]),
                        "geometry_rotation": geom_rot,
                        "unrotated_material_map": unrotated_material_map,
                        "rotated_material_map": rotated_material_map,
                        "output_dir": str(sdir),
                        "output_phys": out_phys,
                        "expected_outputs": [out_phys],
                        "calypso_source": str(calypso_source),
                        "calypso_run": str(calypso_run),
                        "overlay_calypso_run": str(overlay_calypso_run) if overlay_calypso_run else "",
                        "calypso_commit": calypso_commit,
                        "runner_script": str(frozen_code / "matrix_realdata_runner.py"),
                        "flavour": "longlunch" if input_type == "xaod" else str(rd.get("condor_flavour", "workday")),
                        "memory_mb": int(rd.get("request_memory_mb", 3500)),
                        "disk_gb": 8 if input_type == "xaod" else int(rd.get("request_disk_gb", 12)),
                    }
                )
    return tasks


def build_genie_tasks(
    samples: Mapping[str, Any],
    *,
    arm_ids: Sequence[str],
    out_root: Path,
    frozen_code: Path,
    calypso_source: Path,
    calypso_run: Path,
    overlay_calypso_run: Path | None,
    calypso_commit: str,
    unrotated_material_map: str = DEFAULT_UNROTATED_MATERIAL_MAP,
    rotated_material_map: str = DEFAULT_ROTATED_MATERIAL_MAP,
    dataset_filter: set[str] | None = None,
    max_events: int | None = None,
) -> list[dict[str, Any]]:
    rd = samples["real_data"]
    matrix = generate_matrix(include_exploratory=True, include_unrot_exploratory=True)
    tasks: list[dict[str, Any]] = []
    for aid in arm_ids:
        geom_rot = bool(matrix["arms"][aid]["geometry_rotation"])
        for g in rd.get("mc24_genie_runs", []):
            dsid = str(g["dataset_id"])
            if dataset_filter is not None and dsid not in dataset_filter:
                continue
            tid = f"genie_{aid}_{dsid}"
            sdir = out_root / "shards" / "mc24_genie" / aid / dsid
            out_phys = str(sdir / f"{tid}_phys.root")
            tasks.append(
                {
                    "task_id": tid,
                    "task_kind": "real_data",
                    "category": "mc24_genie",
                    "input_type": "xaod",
                    "reco_driver": "auto",
                    "allow_ntuple_only_arm": True,
                    "arm_id": aid,
                    "dataset_id": dsid,
                    "is_mc": True,
                    "input_file": str(g["xaod_path"]),
                    "nevents": int(max_events) if max_events is not None else -1,
                    "tracking_mode": "3station_forward",
                    "geom": str(g["geom_preset"]),
                    "cond_tag": str(g["conditions"]),
                    "timing_preset": str(g["timing_preset"]),
                    "geometry_rotation": geom_rot,
                    "unrotated_material_map": unrotated_material_map,
                    "rotated_material_map": rotated_material_map,
                    "output_dir": str(sdir),
                    "output_phys": out_phys,
                    "expected_outputs": [out_phys],
                    "calypso_source": str(calypso_source),
                    "calypso_run": str(calypso_run),
                    "overlay_calypso_run": str(overlay_calypso_run) if overlay_calypso_run else "",
                    "calypso_commit": calypso_commit,
                    "runner_script": str(frozen_code / "matrix_realdata_runner.py"),
                    "flavour": "longlunch",
                    "memory_mb": 3500,
                    "disk_gb": 8,
                }
            )
    return tasks


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare and submit Stage 10 MR refactor matrix HTCondor jobs.")
    parser.add_argument("--run-id", required=True, help="Unique run ID under stage10_mr_refactor/")
    parser.add_argument(
        "--category",
        default="muon_mc",
        choices=["muon_mc", "dark_photon_mc", "overlay", "real_data", "mc24_genie", "all"],
    )
    parser.add_argument("--arms", default="core16", help="'core16', 'key4', 'all19', 'all22', or comma-separated arm IDs")
    parser.add_argument("--datasets", default="", help="Optional comma-separated dataset_id filter")
    parser.add_argument("--max-files", type=int, default=None, help="Optional max files per dataset (canary)")
    parser.add_argument("--max-events", type=int, default=None, help="Optional nevents override per shard (canary)")
    parser.add_argument("--tracking-modes", default="3station_forward", help="Comma-separated tracking modes")
    parser.add_argument("--overlay-subset", default="tier2_36", choices=["tier2_36", "common_322"])
    parser.add_argument("--realdata-input-type", default="raw", choices=["raw", "xaod"])
    parser.add_argument("--realdata-reco-driver", default="auto", choices=["auto", "cli", "athena"])
    parser.add_argument("--single-arm-jobs", action="store_true", help="Disable multi-arm single-pass batching")
    parser.add_argument("--write-states", action="store_true")
    parser.add_argument("--write-seeds", action="store_true")
    parser.add_argument("--write-measurements", action="store_true")
    parser.add_argument("--samples-json", type=Path, default=DEFAULT_SAMPLES_JSON)
    parser.add_argument("--out-root", type=Path, default=None)
    parser.add_argument("--submit-dir", type=Path, default=None)
    parser.add_argument("--calypso-source", type=Path, default=DEFAULT_CALYPSO_SRC)
    parser.add_argument("--calypso-run", type=Path, default=DEFAULT_CALYPSO_RUN)
    parser.add_argument("--overlay-calypso-run", type=Path, default=None)
    parser.add_argument("--calypso-commit", default="HEAD")
    parser.add_argument("--unrotated-material-map", default=DEFAULT_UNROTATED_MATERIAL_MAP)
    parser.add_argument("--rotated-material-map", default=DEFAULT_ROTATED_MATERIAL_MAP)
    parser.add_argument("--prebuilt-reduce-bin", type=Path, default=DEFAULT_RESULTS_BASE / "bin" / "mr_matrix_reduce_athena24")
    parser.add_argument("--prebuilt-acts-to-faser-bin", type=Path, default=DEFAULT_RESULTS_BASE / "bin" / "overlay_acts_to_faser_athena24")
    parser.add_argument("--exclude-schedd", action="append", default=[])
    parser.add_argument("--skip-compile", action="store_true", help="Skip Athena C++ compilation (dry-run / prebuilt bin)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--resubmit-missing", action="store_true")
    args = parser.parse_args(argv)

    if args.submit and args.dry_run:
        parser.error("Cannot specify both --submit and --dry-run")

    if args.arms == "core16":
        arm_ids = list(CORE_ARM_IDS)
    elif args.arms == "key4":
        arm_ids = list(KEY_FOUR_ARMS)
    elif args.arms == "all19":
        arm_ids = list(CORE_ARM_IDS) + list(EXPLORATORY_ARM_IDS)
    elif args.arms == "all22":
        arm_ids = list(CORE_ARM_IDS) + list(EXPLORATORY_ARM_IDS) + list(EXPLORATORY_UNROT_ARM_IDS)
    else:
        arm_ids = [x.strip() for x in args.arms.split(",") if x.strip()]

    ds_filter = {x.strip() for x in args.datasets.split(",") if x.strip()} if args.datasets.strip() else None

    tmodes = [x.strip() for x in args.tracking_modes.split(",") if x.strip()]
    samples = json.loads(args.samples_json.read_text())

    out_root = args.out_root or (DEFAULT_RESULTS_BASE / args.run_id)
    submit_dir = args.submit_dir or (DEFAULT_SUBMIT_BASE / args.run_id)
    frozen_code = out_root / "frozen_code"
    frozen_bin = out_root / "frozen_bin"
    logs_dir = out_root / "condor_logs"
    for d in (out_root, frozen_code, frozen_bin, logs_dir, submit_dir):
        d.mkdir(parents=True, exist_ok=True)

    frozen_worker = frozen_code / "mr_matrix_worker.sh"
    tasks_json = out_root / "tasks.json"

    if args.resubmit_missing:
        if not tasks_json.is_file():
            raise FileNotFoundError(f"Cannot --resubmit-missing without existing {tasks_json}")
        all_tasks = json.loads(tasks_json.read_text())
        active_tasks = [t for t in all_tasks if not task_is_complete(t)]
        retry_idx = 1
        while (out_root / f"submission_retry_{retry_idx}.json").exists():
            retry_idx += 1
        suffix = f"_retry_{retry_idx}"
        active_tasks_json = out_root / f"tasks{suffix}.json"
        active_tasks_json.write_text(json.dumps(active_tasks, indent=2) + "\n")
    else:
        # Freeze Python scripts + worker into EOS frozen_code/
        for rel in (
            "configs/mr_matrix_samples.json",
            "configs/mr_matrix_configs.py",
            "configs/matrix_tracking_runner.py",
            "configs/matrix_overlay_runner.py",
            "configs/matrix_realdata_runner.py",
        ):
            dst = frozen_code / Path(rel).name
            shutil.copy2(REPO_ROOT / rel, dst)
        shutil.copy2(REPO_ROOT / "scripts" / "mr_matrix_worker.sh", frozen_worker)
        frozen_worker.chmod(0o755)

        if not args.skip_compile:
            if args.prebuilt_reduce_bin and args.prebuilt_reduce_bin.is_file():
                shutil.copy2(args.prebuilt_reduce_bin, frozen_bin / "mr_matrix_reduce")
                (frozen_bin / "mr_matrix_reduce").chmod(0o755)
            else:
                compile_in_athena(
                    REPO_ROOT / "analysis" / "mr_matrix_reduce.cpp",
                    frozen_bin / "mr_matrix_reduce",
                    args.calypso_source,
                )
            if args.category in ("overlay", "all"):
                if args.prebuilt_acts_to_faser_bin and args.prebuilt_acts_to_faser_bin.is_file():
                    shutil.copy2(args.prebuilt_acts_to_faser_bin, frozen_bin / "overlay_acts_to_faser")
                    (frozen_bin / "overlay_acts_to_faser").chmod(0o755)
                else:
                    compile_in_athena(
                        REPO_ROOT / "analysis" / "overlay_acts_to_faser.cpp",
                        frozen_bin / "overlay_acts_to_faser",
                        args.calypso_source,
                    )

        active_tasks = []
        cats = ["muon_mc", "dark_photon_mc", "overlay", "real_data"] if args.category == "all" else [args.category]
        for c in cats:
            if c in ("muon_mc", "dark_photon_mc"):
                active_tasks.extend(
                    build_mc_tasks(
                        samples,
                        category=c,
                        arm_ids=arm_ids,
                        tracking_modes=tmodes,
                        out_root=out_root,
                        frozen_code=frozen_code,
                        frozen_bin=frozen_bin,
                        calypso_source=args.calypso_source,
                        calypso_run=args.calypso_run,
                        overlay_calypso_run=args.overlay_calypso_run,
                        calypso_commit=args.calypso_commit,
                        multi_arm_pass=not args.single_arm_jobs,
                        write_states=args.write_states,
                        write_seeds=args.write_seeds,
                        write_measurements=args.write_measurements,
                        unrotated_material_map=args.unrotated_material_map,
                        rotated_material_map=args.rotated_material_map,
                        dataset_filter=ds_filter,
                        max_files=args.max_files,
                        max_events=args.max_events,
                    )
                )
            elif c == "overlay":
                active_tasks.extend(
                    build_overlay_tasks(
                        samples,
                        subset=args.overlay_subset,
                        arm_ids=arm_ids,
                        out_root=out_root,
                        frozen_code=frozen_code,
                        frozen_bin=frozen_bin,
                        calypso_source=args.calypso_source,
                        calypso_run=args.calypso_run,
                        overlay_calypso_run=args.overlay_calypso_run,
                        calypso_commit=args.calypso_commit,
                        unrotated_material_map=args.unrotated_material_map,
                        rotated_material_map=args.rotated_material_map,
                    )
                )
                if args.max_files is not None:
                    active_tasks = active_tasks[: args.max_files]
                if args.max_events is not None:
                    for t in active_tasks:
                        t["nevents"] = int(args.max_events)
            elif c == "real_data":
                active_tasks.extend(
                    build_realdata_tasks(
                        samples,
                        arm_ids=arm_ids,
                        tracking_modes=tmodes,
                        out_root=out_root,
                        frozen_code=frozen_code,
                        calypso_source=args.calypso_source,
                        calypso_run=args.calypso_run,
                        overlay_calypso_run=args.overlay_calypso_run,
                        calypso_commit=args.calypso_commit,
                        reco_driver=args.realdata_reco_driver,
                        input_type=args.realdata_input_type,
                        unrotated_material_map=args.unrotated_material_map,
                        rotated_material_map=args.rotated_material_map,
                        dataset_filter=ds_filter,
                        max_events=args.max_events,
                    )
                )
            elif c == "mc24_genie":
                active_tasks.extend(
                    build_genie_tasks(
                        samples,
                        arm_ids=arm_ids,
                        out_root=out_root,
                        frozen_code=frozen_code,
                        calypso_source=args.calypso_source,
                        calypso_run=args.calypso_run,
                        overlay_calypso_run=args.overlay_calypso_run,
                        calypso_commit=args.calypso_commit,
                        unrotated_material_map=args.unrotated_material_map,
                        rotated_material_map=args.rotated_material_map,
                        dataset_filter=ds_filter,
                        max_events=args.max_events,
                    )
                )
        for t in active_tasks:
            Path(t["output_dir"]).mkdir(parents=True, exist_ok=True)
        tasks_json.write_text(json.dumps(active_tasks, indent=2) + "\n")
        suffix = ""
        active_tasks_json = tasks_json

    schedd, top_schedds = query_best_schedd(out_root, args.exclude_schedd, suffix=suffix)

    max_mem = max((int(t.get("memory_mb", 3500)) for t in active_tasks), default=3500)
    max_disk = max((int(t.get("disk_gb", 8)) for t in active_tasks), default=8)
    flavour = "workday" if any(t.get("flavour") == "workday" for t in active_tasks) else "longlunch"

    sub_file = submit_dir / f"jobs_mr_matrix{suffix}.sub"
    if active_tasks:
        write_submit_file(
            sub_file,
            executable=frozen_worker,
            tasks_json=active_tasks_json,
            n_tasks=len(active_tasks),
            logs_dir=logs_dir,
            log_prefix=f"mr_matrix{suffix}",
            stage_label=f"S10_MRRefactor_{args.run_id}",
            memory_mb=max_mem,
            disk_gb=max_disk,
            flavour=flavour,
        )

    rec: dict[str, Any] = {
        "schema_version": 1,
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "run_id": args.run_id,
        "mode": "resubmit_missing" if args.resubmit_missing else ("submit" if args.submit else "dry_run"),
        "category": args.category,
        "arms": arm_ids,
        "tracking_modes": tmodes,
        "out_root": str(out_root),
        "submit_dir": str(submit_dir),
        "schedd": schedd,
        "hard_excluded_schedds": sorted(HARD_EXCLUDED_SCHEDDS),
        "top_schedds": top_schedds[:5],
        "n_tasks": len(active_tasks),
        "submit_file": str(sub_file) if active_tasks else None,
        "submit_file_bytes": sub_file.stat().st_size if active_tasks and sub_file.exists() else 0,
        "submitted": False,
        "cluster_stdout": None,
    }
    if args.submit and active_tasks:
        rec["cluster_stdout"] = subprocess.check_output(
            ["condor_submit", "-name", schedd, str(sub_file)], text=True
        ).strip()
        rec["submitted"] = True

    (out_root / f"submission{suffix}.json").write_text(json.dumps(rec, indent=2) + "\n")
    print(json.dumps(rec, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
