#!/usr/bin/env python3
"""Wave 4 HTCondor campaign launcher for Stage 10 MR refactor validation.

Supports two phases:
  - `--phase canary`: 6 fast fail-fast jobs covering every worker code path
    (Muon MC multi-arm + states/seeds/measurements, Dark Photon 110051 + E1/E2/E3
    unrotated exploratory, Overlay + overlay_acts_to_faser, Real Data xAOD->PHYS,
    110051 TI12MC05 PixelPreshower via Athena driver, Real Data xAOD Cluster-Jaccard
    cross-frame pairing).
  - `--phase full`: Full Wave 4 Performance Test Matrix (8 batches, 844 jobs)
    under `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/<run_id>/`.

Writes tiny (<1 KB) `.sub` files under `~/condor/geoRotation_test/stage10_mr_refactor/<run_id>/`,
hard-excludes `bigbird21.cern.ch`, and saves consolidated `condor_manifest.json`.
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

from configs.mr_matrix_configs import (  # noqa: E402
    CORE_ARM_IDS,
    DEFAULT_ROTATED_MATERIAL_MAP,
    DEFAULT_UNROTATED_MATERIAL_MAP,
    EXPLORATORY_ARM_IDS,
    EXPLORATORY_UNROT_ARM_IDS,
    KEY_FOUR_ARMS,
)
from scripts.submit_mr_matrix import (  # noqa: E402
    DEFAULT_CALYPSO_RUN,
    DEFAULT_CALYPSO_SRC,
    DEFAULT_RESULTS_BASE,
    DEFAULT_SAMPLES_JSON,
    DEFAULT_SUBMIT_BASE,
    HARD_EXCLUDED_SCHEDDS,
    build_genie_tasks,
    build_mc_tasks,
    build_overlay_tasks,
    build_realdata_tasks,
    query_best_schedd,
    write_submit_file,
)

CALYPSO_COMMIT = "e74961b0caf0"
PREBUILT_REDUCE = DEFAULT_RESULTS_BASE / "bin" / "mr_matrix_reduce_athena24"
PREBUILT_ACTS_TO_FASER = DEFAULT_RESULTS_BASE / "bin" / "overlay_acts_to_faser_athena24"


def freeze_shared_assets(out_root: Path) -> tuple[Path, Path, Path]:
    frozen_code = out_root / "frozen_code"
    frozen_bin = out_root / "frozen_bin"
    frozen_code.mkdir(parents=True, exist_ok=True)
    frozen_bin.mkdir(parents=True, exist_ok=True)

    for rel in (
        "configs/mr_matrix_samples.json",
        "configs/mr_matrix_configs.py",
        "configs/matrix_tracking_runner.py",
        "configs/matrix_overlay_runner.py",
        "configs/matrix_realdata_runner.py",
    ):
        shutil.copy2(REPO_ROOT / rel, frozen_code / Path(rel).name)

    frozen_worker = frozen_code / "mr_matrix_worker.sh"
    shutil.copy2(REPO_ROOT / "scripts" / "mr_matrix_worker.sh", frozen_worker)
    frozen_worker.chmod(0o755)

    for src, dst_name in (
        (PREBUILT_REDUCE, "mr_matrix_reduce"),
        (PREBUILT_ACTS_TO_FASER, "overlay_acts_to_faser"),
    ):
        if not src.is_file():
            raise FileNotFoundError(f"Missing prebuilt binary: {src}")
        dst = frozen_bin / dst_name
        shutil.copy2(src, dst)
        dst.chmod(0o755)

    return frozen_code, frozen_bin, frozen_worker


def make_cross_frame_mc_tasks(
    samples: dict[str, Any],
    *,
    category: str,
    datasets: set[str],
    tracking_mode: str,
    out_root: Path,
    frozen_code: Path,
    frozen_bin: Path,
    calypso_run: Path,
    max_files: int | None = None,
    max_events: int | None = None,
) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for ds in samples[category]:
        dsid = str(ds["dataset_id"])
        if dsid not in datasets:
            continue
        files_slice = ds["files"][:max_files] if max_files is not None else ds["files"]
        for fspec in files_slice:
            fid = str(fspec["file_id"])
            nev = int(max_events) if max_events is not None else int(fspec["matrix_nevents"])
            tid = f"crosspair_{dsid}_{tracking_mode}_{fid}"
            sdir = out_root / "shards" / "cross_frame_paired" / dsid / tracking_mode / fid
            pairs = [
                ["U0_baseline", "R0_rot_only"],
                ["U0_baseline", "R7_all_stage09"],
                ["U7_all_mr2", "R7_all_stage09"],
            ]
            expected = [str(sdir / f"{a}_vs_{b}_metrics.json") for a, b in pairs]
            tasks.append(
                {
                    "task_id": tid,
                    "task_kind": "cross_frame_pair",
                    "category": "cross_frame_pair",
                    "dataset_id": dsid,
                    "file_id": fid,
                    "input_file": str(fspec["path"]),
                    "skip_events": int(fspec["matrix_skip"]),
                    "nevents": nev,
                    "tracking_mode": tracking_mode,
                    "geom": str(ds["geom_preset"]),
                    "cond_tag": str(ds["conditions"]),
                    "abs_pdg": int(ds.get("abs_pdg_signal", 13)),
                    "is_mc": True,
                    "unrot_arm_ids": ["U0_baseline", "U7_all_mr2"],
                    "rot_arm_ids": ["R0_rot_only", "R7_all_stage09"],
                    "cross_pairs": pairs,
                    "write_measurements": True,
                    "unrotated_material_map": DEFAULT_UNROTATED_MATERIAL_MAP,
                    "rotated_material_map": DEFAULT_ROTATED_MATERIAL_MAP,
                    "output_dir": str(sdir),
                    "expected_outputs": expected,
                    "calypso_source": str(DEFAULT_CALYPSO_SRC),
                    "calypso_run": str(calypso_run),
                    "overlay_calypso_run": "",
                    "calypso_commit": CALYPSO_COMMIT,
                    "runner_script": str(frozen_code / "matrix_tracking_runner.py"),
                    "reduce_bin": str(frozen_bin / "mr_matrix_reduce"),
                    "flavour": "longlunch",
                    "memory_mb": 3500,
                    "disk_gb": 8,
                }
            )
    return tasks


def make_pixel_preshower_tasks(
    samples: dict[str, Any],
    *,
    arm_ids: Sequence[str],
    out_root: Path,
    frozen_code: Path,
    calypso_run: Path,
    nevents: int = 1000,
) -> list[dict[str, Any]]:
    ds_110051 = next(d for d in samples["dark_photon_mc"] if str(d["dataset_id"]) == "110051")
    f0 = ds_110051["files"][0]
    tasks: list[dict[str, Any]] = []
    for aid in arm_ids:
        geom_rot = aid.startswith("R")
        tid = f"pixelps_110051_TI12MC05_{aid}"
        sdir = out_root / "shards" / "pixel_preshower_110051" / aid
        out_phys = str(sdir / f"{tid}_phys.root")
        tasks.append(
            {
                "task_id": tid,
                "task_kind": "real_data",
                "category": "pixel_preshower_check",
                "input_type": "raw",
                "reco_driver": "athena",
                "arm_id": aid,
                "dataset_id": "110051_TI12MC05",
                "is_mc": True,
                "input_file": str(f0["path"]),
                "nevents": int(nevents),
                "tracking_mode": "3station_forward",
                "geom": "TI12MC04",
                "cond_tag": "OFLCOND-FASER-05",
                "ntp_geom": "TI12MC05",
                "ntp_cond": "OFLCOND-FASER-06",
                "timing_preset": "mc",
                "geometry_rotation": geom_rot,
                "unrotated_material_map": DEFAULT_UNROTATED_MATERIAL_MAP,
                "rotated_material_map": DEFAULT_ROTATED_MATERIAL_MAP,
                "output_dir": str(sdir),
                "output_phys": out_phys,
                "expected_outputs": [out_phys],
                "calypso_source": str(DEFAULT_CALYPSO_SRC),
                "calypso_run": str(calypso_run),
                "overlay_calypso_run": "",
                "calypso_commit": CALYPSO_COMMIT,
                "runner_script": str(frozen_code / "matrix_realdata_runner.py"),
                "flavour": "longlunch",
                "memory_mb": 3500,
                "disk_gb": 8,
            }
        )
    return tasks


def make_realdata_jaccard_tasks(
    samples: dict[str, Any],
    *,
    datasets: Sequence[str],
    tracking_modes: Sequence[str],
    out_root: Path,
    frozen_code: Path,
    frozen_bin: Path,
    calypso_run: Path,
    nevents: int = -1,
    chunk_size: int | None = None,
) -> list[dict[str, Any]]:
    periods = {str(p["dataset_id"]): p for p in samples["real_data"]["periods"]}
    tasks: list[dict[str, Any]] = []
    for dsid in datasets:
        p = periods[dsid]
        total_ev = int(p.get("expected_xaod_entries", 0))
        if chunk_size is not None and nevents < 0 and total_ev > 0:
            chunks: list[tuple[str, int, int]] = []
            cidx = 0
            skip = 0
            while skip < total_ev:
                nev = min(chunk_size, total_ev - skip)
                chunks.append((f"c{cidx:02d}", skip, nev))
                skip += nev
                cidx += 1
        else:
            chunks = [("full", 0, int(nevents))]

        for tmode in tracking_modes:
            for ctag, skip, nev in chunks:
                tid = f"realdata_jaccard_{dsid}_{tmode}_{ctag}"
                sdir = out_root / "shards" / "real_data_jaccard" / dsid / tmode / ctag
                pairs = [
                    ["U0_baseline", "U7_all_mr2"],
                    ["R0_rot_only", "R7_all_stage09"],
                    ["U0_baseline", "R0_rot_only"],
                    ["U0_baseline", "R7_all_stage09"],
                    ["U7_all_mr2", "R7_all_stage09"],
                ]
                expected = [str(sdir / f"{a}_vs_{b}_metrics.json") for a, b in pairs]
                tasks.append(
                    {
                        "task_id": tid,
                        "task_kind": "cross_frame_pair",
                        "category": "real_data_jaccard",
                        "dataset_id": dsid,
                        "file_id": f"{dsid}_seg00010",
                        "input_file": str(p["xaod_path"]),
                        "skip_events": int(skip),
                        "nevents": int(nev),
                        "tracking_mode": tmode,
                        "geom": str(p["geom_preset"]),
                        "cond_tag": str(p["conditions"]),
                        "abs_pdg": 13,
                        "is_mc": False,
                        "unrot_arm_ids": ["U0_baseline", "U7_all_mr2"],
                        "rot_arm_ids": ["R0_rot_only", "R7_all_stage09"],
                        "cross_pairs": pairs,
                        "write_measurements": True,
                        "unrotated_material_map": DEFAULT_UNROTATED_MATERIAL_MAP,
                        "rotated_material_map": DEFAULT_ROTATED_MATERIAL_MAP,
                        "output_dir": str(sdir),
                        "expected_outputs": expected,
                        "calypso_source": str(DEFAULT_CALYPSO_SRC),
                        "calypso_run": str(calypso_run),
                        "overlay_calypso_run": "",
                        "calypso_commit": CALYPSO_COMMIT,
                        "runner_script": str(frozen_code / "matrix_tracking_runner.py"),
                        "reduce_bin": str(frozen_bin / "mr_matrix_reduce"),
                        "flavour": "workday" if (nev < 0 or nev > 25000) else "longlunch",
                        "memory_mb": 4000,
                        "disk_gb": 12,
                    }
                )
    return tasks


def submit_batch(
    batch_name: str,
    tasks: list[dict[str, Any]],
    *,
    out_root: Path,
    submit_root: Path,
    frozen_worker: Path,
    schedd: str,
    do_submit: bool,
) -> dict[str, Any]:
    b_out = out_root / "batches" / batch_name
    b_logs = b_out / "condor_logs"
    b_sub_dir = submit_root / batch_name
    b_out.mkdir(parents=True, exist_ok=True)
    b_logs.mkdir(parents=True, exist_ok=True)
    b_sub_dir.mkdir(parents=True, exist_ok=True)

    for t in tasks:
        Path(t["output_dir"]).mkdir(parents=True, exist_ok=True)

    tasks_json = b_out / "tasks.json"
    tasks_json.write_text(json.dumps(tasks, indent=2) + "\n")

    max_mem = max((int(t.get("memory_mb", 3500)) for t in tasks), default=3500)
    max_disk = max((int(t.get("disk_gb", 8)) for t in tasks), default=8)
    flavour = "workday" if any(t.get("flavour") == "workday" for t in tasks) else "longlunch"

    sub_file = b_sub_dir / f"{batch_name}.sub"
    write_submit_file(
        sub_file,
        executable=frozen_worker,
        tasks_json=tasks_json,
        n_tasks=len(tasks),
        logs_dir=b_logs,
        log_prefix=batch_name,
        stage_label=f"S10_Wave4_{batch_name}",
        memory_mb=max_mem,
        disk_gb=max_disk,
        flavour=flavour,
    )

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

    expected_shards = sum(len(t.get("expected_outputs", [])) for t in tasks)
    rec = {
        "batch_name": batch_name,
        "n_jobs": len(tasks),
        "n_expected_outputs": expected_shards,
        "memory_mb": max_mem,
        "disk_gb": max_disk,
        "flavour": flavour,
        "tasks_json": str(tasks_json),
        "logs_dir": str(b_logs),
        "submit_file": str(sub_file),
        "submit_file_bytes": sub_file.stat().st_size,
        "schedd": schedd,
        "cluster_id": cluster_id,
        "cluster_stdout": cluster_stdout,
        "submitted": bool(do_submit and tasks),
    }
    (b_out / "batch_submission.json").write_text(json.dumps(rec, indent=2) + "\n")
    return rec


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch Stage 10 Wave 4 HTCondor validation campaign.")
    parser.add_argument("--phase", required=True, choices=["canary", "full"])
    parser.add_argument("--run-id", default="wave4_mr_integration_e74961b0")
    parser.add_argument("--calypso-run", type=Path, default=DEFAULT_CALYPSO_RUN)
    parser.add_argument("--exclude-schedd", action="append", default=[])
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.submit and args.dry_run:
        parser.error("Cannot specify both --submit and --dry-run")

    samples = json.loads(DEFAULT_SAMPLES_JSON.read_text())
    run_id = f"{args.run_id}_canary" if args.phase == "canary" else args.run_id
    out_root = DEFAULT_RESULTS_BASE / run_id
    submit_root = DEFAULT_SUBMIT_BASE / run_id
    out_root.mkdir(parents=True, exist_ok=True)
    submit_root.mkdir(parents=True, exist_ok=True)

    frozen_code, frozen_bin, frozen_worker = freeze_shared_assets(out_root)
    schedd, ranked = query_best_schedd(out_root, exclude_schedds=args.exclude_schedd, suffix=f"_{args.phase}")

    batches: list[tuple[str, list[dict[str, Any]]]] = []
    if args.phase == "canary":
        canary_tasks: list[dict[str, Any]] = []
        canary_tasks.extend(
            build_mc_tasks(
                samples,
                category="muon_mc",
                arm_ids=["R0_rot_only", "R7_all_stage09"],
                tracking_modes=["3station_forward"],
                out_root=out_root,
                frozen_code=frozen_code,
                frozen_bin=frozen_bin,
                calypso_source=DEFAULT_CALYPSO_SRC,
                calypso_run=args.calypso_run,
                overlay_calypso_run=None,
                calypso_commit=CALYPSO_COMMIT,
                write_states=True,
                write_seeds=True,
                write_measurements=True,
                dataset_filter={"100116"},
                max_files=1,
                max_events=200,
            )
        )
        canary_tasks.extend(
            build_mc_tasks(
                samples,
                category="dark_photon_mc",
                arm_ids=["U0_baseline", "U7_all_mr2", "E1_prefilter_unrot", "E2_dedup_unrot", "E3_stripfit_unrot"],
                tracking_modes=["3station_forward"],
                out_root=out_root,
                frozen_code=frozen_code,
                frozen_bin=frozen_bin,
                calypso_source=DEFAULT_CALYPSO_SRC,
                calypso_run=args.calypso_run,
                overlay_calypso_run=None,
                calypso_commit=CALYPSO_COMMIT,
                write_states=True,
                write_seeds=True,
                write_measurements=True,
                dataset_filter={"110051"},
                max_files=1,
                max_events=100,
            )
        )
        ov_one = build_overlay_tasks(
            samples,
            subset="tier2_36",
            arm_ids=["R7_all_stage09"],
            out_root=out_root,
            frozen_code=frozen_code,
            frozen_bin=frozen_bin,
            calypso_source=DEFAULT_CALYPSO_SRC,
            calypso_run=args.calypso_run,
            overlay_calypso_run=None,
            calypso_commit=CALYPSO_COMMIT,
        )[:1]
        ov_one[0]["nevents"] = -1
        canary_tasks.extend(ov_one)

        canary_tasks.extend(
            build_realdata_tasks(
                samples,
                arm_ids=["R0_rot_only"],
                tracking_modes=["3station_forward"],
                out_root=out_root,
                frozen_code=frozen_code,
                calypso_source=DEFAULT_CALYPSO_SRC,
                calypso_run=args.calypso_run,
                overlay_calypso_run=None,
                calypso_commit=CALYPSO_COMMIT,
                input_type="xaod",
                dataset_filter={"data_2024_caloNu_015849"},
                max_events=500,
            )
        )
        canary_tasks.extend(
            make_pixel_preshower_tasks(
                samples,
                arm_ids=["R7_all_stage09"],
                out_root=out_root,
                frozen_code=frozen_code,
                calypso_run=args.calypso_run,
                nevents=100,
            )
        )
        canary_tasks.extend(
            make_realdata_jaccard_tasks(
                samples,
                datasets=["data_2024_caloNu_015849"],
                tracking_modes=["3station_forward"],
                out_root=out_root,
                frozen_code=frozen_code,
                frozen_bin=frozen_bin,
                calypso_run=args.calypso_run,
                nevents=200,
            )
        )
        batches.append(("canary", canary_tasks))
    else:
        all22 = list(CORE_ARM_IDS) + list(EXPLORATORY_ARM_IDS) + list(EXPLORATORY_UNROT_ARM_IDS)

        # Batch 1: Muon MC (100116, 100117, 100044) x {3st, 4st} x 16 core arms
        b1 = build_mc_tasks(
            samples,
            category="muon_mc",
            arm_ids=CORE_ARM_IDS,
            tracking_modes=["3station_forward", "4station_ift_forward"],
            out_root=out_root,
            frozen_code=frozen_code,
            frozen_bin=frozen_bin,
            calypso_source=DEFAULT_CALYPSO_SRC,
            calypso_run=args.calypso_run,
            overlay_calypso_run=None,
            calypso_commit=CALYPSO_COMMIT,
            write_states=True,
            write_seeds=True,
            write_measurements=True,
        )
        batches.append(("batch01_muon_mc", b1))

        # Batch 2a: Dark Photon 110051 (all 20 files = 20k) x {3st, 4st} x 16 core arms (fast longlunch)
        b2a = build_mc_tasks(
            samples,
            category="dark_photon_mc",
            arm_ids=CORE_ARM_IDS,
            tracking_modes=["3station_forward", "4station_ift_forward"],
            out_root=out_root,
            frozen_code=frozen_code,
            frozen_bin=frozen_bin,
            calypso_source=DEFAULT_CALYPSO_SRC,
            calypso_run=args.calypso_run,
            overlay_calypso_run=None,
            calypso_commit=CALYPSO_COMMIT,
            write_states=True,
            write_seeds=True,
            write_measurements=True,
            dataset_filter={"110051"},
        )
        for t in b2a:
            t["memory_mb"] = 4000
        batches.append(("batch02a_dp_110051_core16", b2a))

        # Batch 2b: Dark Photon 110051 (all 20 files = 20k) x {3st, 4st} x E1_prefilter & E2_dedup (rot & unrot)
        e12_arms = ["E1_prefilter", "E2_dedup", "E1_prefilter_unrot", "E2_dedup_unrot"]
        b2b = build_mc_tasks(
            samples,
            category="dark_photon_mc",
            arm_ids=e12_arms,
            tracking_modes=["3station_forward", "4station_ift_forward"],
            out_root=out_root,
            frozen_code=frozen_code,
            frozen_bin=frozen_bin,
            calypso_source=DEFAULT_CALYPSO_SRC,
            calypso_run=args.calypso_run,
            overlay_calypso_run=None,
            calypso_commit=CALYPSO_COMMIT,
            write_states=True,
            write_seeds=True,
            write_measurements=True,
            dataset_filter={"110051"},
        )
        for t in b2b:
            t["task_id"] = f"{t['task_id']}_e12"
            old_dir = Path(t["output_dir"])
            sdir = old_dir.parent.with_name(f"{old_dir.parent.name}_e12") / old_dir.name
            t["output_dir"] = str(sdir)
            t["expected_outputs"] = [str(sdir / f"{aid}_metrics.json") for aid in t["arm_ids"]]
            t["memory_mb"] = 4000
        batches.append(("batch02b_dp_110051_e1_e2", b2b))

        # Batch 2c: Dark Photon 110051 (all 20 files = 20k) x {3st, 4st} x E3_stripfit (rot & unrot),
        # split into 500-event half-shards so every job finishes in ~50 min on workday.
        b2c_base = build_mc_tasks(
            samples,
            category="dark_photon_mc",
            arm_ids=["E3_stripfit", "E3_stripfit_unrot"],
            tracking_modes=["3station_forward", "4station_ift_forward"],
            out_root=out_root,
            frozen_code=frozen_code,
            frozen_bin=frozen_bin,
            calypso_source=DEFAULT_CALYPSO_SRC,
            calypso_run=args.calypso_run,
            overlay_calypso_run=None,
            calypso_commit=CALYPSO_COMMIT,
            write_states=True,
            write_seeds=True,
            write_measurements=True,
            dataset_filter={"110051"},
        )
        b2c: list[dict[str, Any]] = []
        for t in b2c_base:
            old_dir = Path(t["output_dir"])
            for hidx, (skip, nev) in enumerate(((0, 500), (500, 500))):
                ht = dict(t)
                ht["task_id"] = f"{t['task_id']}_e3_h{hidx}"
                ht["skip_events"] = skip
                ht["nevents"] = nev
                sdir = old_dir.parent.with_name(f"{old_dir.parent.name}_e3") / f"{old_dir.name}_h{hidx}"
                ht["output_dir"] = str(sdir)
                ht["expected_outputs"] = [str(sdir / f"{aid}_metrics.json") for aid in ht["arm_ids"]]
                ht["memory_mb"] = 4000
                ht["flavour"] = "workday"
                b2c.append(ht)
        batches.append(("batch02c_dp_110051_e3_stripfit", b2c))

        # Batch 3: Dark Photon 110033 (10k) x 3st x 16 core arms
        b3 = build_mc_tasks(
            samples,
            category="dark_photon_mc",
            arm_ids=CORE_ARM_IDS,
            tracking_modes=["3station_forward"],
            out_root=out_root,
            frozen_code=frozen_code,
            frozen_bin=frozen_bin,
            calypso_source=DEFAULT_CALYPSO_SRC,
            calypso_run=args.calypso_run,
            overlay_calypso_run=None,
            calypso_commit=CALYPSO_COMMIT,
            write_states=True,
            write_seeds=True,
            write_measurements=True,
            dataset_filter={"110033"},
        )
        batches.append(("batch03_dp_110033", b3))

        # Batch 4: Dark Photon 110038 (all 10 files = 20k) x 3st x 4 key arms (dense EM stress test)
        b4 = build_mc_tasks(
            samples,
            category="dark_photon_mc",
            arm_ids=KEY_FOUR_ARMS,
            tracking_modes=["3station_forward"],
            out_root=out_root,
            frozen_code=frozen_code,
            frozen_bin=frozen_bin,
            calypso_source=DEFAULT_CALYPSO_SRC,
            calypso_run=args.calypso_run,
            overlay_calypso_run=None,
            calypso_commit=CALYPSO_COMMIT,
            write_states=True,
            write_seeds=True,
            write_measurements=True,
            dataset_filter={"110038"},
        )
        for t in b4:
            t["memory_mb"] = 4500
            t["disk_gb"] = 12
            t["flavour"] = "workday"
        batches.append(("batch04_dp_110038", b4))

        # Batch 5: Cross-frame exact same-event/same-track paired 3-subset + 110051 TI12MC05 PixelPreshower
        b5: list[dict[str, Any]] = []
        b5.extend(
            make_cross_frame_mc_tasks(
                samples,
                category="muon_mc",
                datasets={"100116", "100117", "100044"},
                tracking_mode="3station_forward",
                out_root=out_root,
                frozen_code=frozen_code,
                frozen_bin=frozen_bin,
                calypso_run=args.calypso_run,
            )
        )
        b5.extend(
            make_cross_frame_mc_tasks(
                samples,
                category="dark_photon_mc",
                datasets={"110051", "110033"},
                tracking_mode="3station_forward",
                out_root=out_root,
                frozen_code=frozen_code,
                frozen_bin=frozen_bin,
                calypso_run=args.calypso_run,
            )
        )
        b5.extend(
            make_pixel_preshower_tasks(
                samples,
                arm_ids=KEY_FOUR_ARMS,
                out_root=out_root,
                frozen_code=frozen_code,
                calypso_run=args.calypso_run,
                nevents=1000,
            )
        )
        batches.append(("batch05_crosspair_and_pixelps", b5))

        # Batch 6: Overlay Tier-2 36 shards (908,731 evts) x 16 core arms
        b6 = build_overlay_tasks(
            samples,
            subset="tier2_36",
            arm_ids=CORE_ARM_IDS,
            out_root=out_root,
            frozen_code=frozen_code,
            frozen_bin=frozen_bin,
            calypso_source=DEFAULT_CALYPSO_SRC,
            calypso_run=args.calypso_run,
            overlay_calypso_run=None,
            calypso_commit=CALYPSO_COMMIT,
        )
        batches.append(("batch06_overlay_tier2_36", b6))

        # Batch 7: Real Data full-segment RAW -> scratch xAOD -> PHYS (015849 & 020012)
        b7: list[dict[str, Any]] = []
        b7.extend(
            build_realdata_tasks(
                samples,
                arm_ids=KEY_FOUR_ARMS,
                tracking_modes=["3station_forward", "4station_ift_forward"],
                out_root=out_root,
                frozen_code=frozen_code,
                calypso_source=DEFAULT_CALYPSO_SRC,
                calypso_run=args.calypso_run,
                overlay_calypso_run=None,
                calypso_commit=CALYPSO_COMMIT,
                reco_driver="auto",
                input_type="raw",
                dataset_filter={"data_2024_caloNu_015849", "data_2025_020012"},
            )
        )
        b7.extend(
            build_realdata_tasks(
                samples,
                arm_ids=["U0_baseline", "R7_all_stage09"],
                tracking_modes=["4station_ift_merge"],
                out_root=out_root,
                frozen_code=frozen_code,
                calypso_source=DEFAULT_CALYPSO_SRC,
                calypso_run=args.calypso_run,
                overlay_calypso_run=None,
                calypso_commit=CALYPSO_COMMIT,
                reco_driver="auto",
                input_type="raw",
                dataset_filter={"data_2024_caloNu_015849", "data_2025_020012"},
            )
        )
        for t in b7:
            t["memory_mb"] = 4000
            t["disk_gb"] = 12
            t["flavour"] = "workday"
        batches.append(("batch07_realdata_raw_tracking", b7))

        # Batch 8: Multi-period Reduced Charge + Blinding + MC24 GENIE + Real Data Cluster-Jaccard
        b8: list[dict[str, Any]] = []
        b8.extend(
            build_realdata_tasks(
                samples,
                arm_ids=["U0_baseline", "R0_rot_only"],
                tracking_modes=["3station_forward"],
                out_root=out_root,
                frozen_code=frozen_code,
                calypso_source=DEFAULT_CALYPSO_SRC,
                calypso_run=args.calypso_run,
                overlay_calypso_run=None,
                calypso_commit=CALYPSO_COMMIT,
                input_type="xaod",
                dataset_filter={
                    "data_2022_007961",
                    "data_2023_011523",
                    "data_2024_pre_015387",
                    "data_2024_post_016963",
                    "data_2026_022404",
                },
            )
        )
        # Explicit unblind controls for 015849 and 015387 to compare blinded vs unblinded counts
        unblind_ctrl = build_realdata_tasks(
            samples,
            arm_ids=["U0_baseline"],
            tracking_modes=["3station_forward"],
            out_root=out_root,
            frozen_code=frozen_code,
            calypso_source=DEFAULT_CALYPSO_SRC,
            calypso_run=args.calypso_run,
            overlay_calypso_run=None,
            calypso_commit=CALYPSO_COMMIT,
            input_type="xaod",
            dataset_filter={"data_2024_caloNu_015849", "data_2024_pre_015387"},
        )
        for t in unblind_ctrl:
            t["unblind"] = True
            t["task_id"] = t["task_id"] + "_unblind"
            sdir = Path(t["output_dir"]).with_name(Path(t["output_dir"]).name + "_unblind")
            out_phys = str(sdir / f"{t['task_id']}_phys.root")
            t["output_dir"] = str(sdir)
            t["output_phys"] = out_phys
            t["expected_outputs"] = [out_phys]
        b8.extend(unblind_ctrl)

        b8.extend(
            build_genie_tasks(
                samples,
                arm_ids=["U0_baseline", "R0_rot_only"],
                out_root=out_root,
                frozen_code=frozen_code,
                calypso_source=DEFAULT_CALYPSO_SRC,
                calypso_run=args.calypso_run,
                overlay_calypso_run=None,
                calypso_commit=CALYPSO_COMMIT,
            )
        )
        b8.extend(
            make_realdata_jaccard_tasks(
                samples,
                datasets=["data_2024_caloNu_015849", "data_2025_020012"],
                tracking_modes=["3station_forward", "4station_ift_forward"],
                out_root=out_root,
                frozen_code=frozen_code,
                frozen_bin=frozen_bin,
                calypso_run=args.calypso_run,
                nevents=-1,
                chunk_size=20000,
            )
        )
        batches.append(("batch08_realdata_ntuple_and_jaccard", b8))

    batch_records: list[dict[str, Any]] = []
    for bname, btasks in batches:
        batch_records.append(
            submit_batch(
                bname,
                btasks,
                out_root=out_root,
                submit_root=submit_root,
                frozen_worker=frozen_worker,
                schedd=schedd,
                do_submit=bool(args.submit),
            )
        )

    manifest = {
        "schema_version": 1,
        "phase": args.phase,
        "run_id": run_id,
        "calypso_commit": CALYPSO_COMMIT,
        "calypso_run": str(args.calypso_run),
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "schedd": schedd,
        "hard_excluded_schedds": sorted(HARD_EXCLUDED_SCHEDDS),
        "top_schedds": ranked[:5],
        "out_root": str(out_root),
        "submit_root": str(submit_root),
        "total_jobs": sum(b["n_jobs"] for b in batch_records),
        "total_expected_outputs": sum(b["n_expected_outputs"] for b in batch_records),
        "batches": batch_records,
    }
    manifest_path = out_root / "condor_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
