#!/usr/bin/env python3
"""HTCondor Submitter for Stage 16 Official MC Pipelines & 8-Core Matrix Wrapup.

Batches (Stage 16 Engineering Contract `#547` §1 & §4):
  - `official_canary` (4 jobs, 7,000 evts, 4c / 8000 MB / 24 GB / longlunch):
      1 x 100047 f00 [0..1999] (mc24_mu_refresh, TI12MC04, 4x500)
    + 1 x 110038 f00 [0..1999] (official_e, TI12MC04 --noIFT, 3 builds, 4x500)
    + 1 x 111245 f00 [0..999]  (official_e, TI12MC04 --noIFT, 3 builds, 4x250)
    + 1 x 100020 f00 [0..1999] (official_e, TI12MC03 --noIFT, 3 builds, 4x500)
  - `mc24_mu_refresh` (100 jobs x 5,000 = 500,000 evts, 4c / 8000 MB / 24 GB / longlunch):
      Exact 100 frozen Stage 15 (dataset_id, file_id, skip_events, n_events=5000) shards
      (100047/100048, f00..f04, 10x5,000/file, 4x1,250 subchunks). Configurable `--builds`
      (default: `s16_unrot,s16_rot`; pass `s16_unrot` if rotated is KF-fix invariant),
      reusing frozen Stage 15 `official_master` (build_id=0).
  - `official_mc24_e` (130 jobs, 90,000 evts, 4c / 8000 MB / 24 GB / longlunch):
      ALL verified EOS FORESEE e+e- RDOs (`--geom TI12MC04 --noIFT`, 3 builds):
        110033 (10f x 4 jobs x 500 = 20,000, 4x125, 40 jobs)
      + 110038 (10f x 4 jobs x 500 = 20,000, 4x125, 40 jobs)
      + 111245 (50f x 1 job  x 1,000 = 50,000, 4x250, 50 jobs)
  - `official_mc22_e` (32 jobs, 40,000 evts, 4c / 8000 MB / 24 GB / longlunch):
      ALL 16 verified EOS MC22 100020 PG_elec_logE RDOs (16f x 2 jobs x 1,250 = 40,000,
      4 subchunks [313, 313, 312, 312]), `--geom TI12MC03 --noIFT`, 3 builds,
      configurable `--mc22-rot-material-map` / `--mc22-unrot-material-map`.
  - `mc24_mu_merge_canary` (2 jobs x 5,000 = 10,000 evts, 4c / 8000 MB / 24 GB / workday):
      100047 f00 [0..4999] + 100048 f00 [0..4999], 5 builds (`official_master`, `s16_unrot`,
      `s16_rot`, `s16_unrot_unmod_merge`, `s16_rot_unmod_merge`), comparing fixed vs unmodified
      `MergeTracksAlg` on identical events (`3st_merge` & `4st_merge`).
  - `mc24_mu_merge` (100 jobs x 5,000 = 500,000 evts, 4c / 8000 MB / 24 GB / workday):
      Exact 100 frozen Stage 15 / Stage 16 `mc24_mu_refresh` shards, 3 builds (`official_master`
      forced `--noIFT` `3st_merge` ONLY + `s16_unrot`/`s16_rot` `3st_merge` + `4st_merge`),
      spread across 4 lowest-load EL9 bigbird schedds (excluding `bigbird20/21`).
  - `wrapup` (1 job, 8c / 16000 MB / 16 GB / longlunch):
      Stages repo scripts, faser-mpl-style/src, and shard inputs onto local SSD scratch
      BEFORE sourcing LCG_107, then runs `analysis/stage16_matrix_analyze.py` and
      `analysis/stage16_matrix_figures.py` (including `--wrapup-dataset mc24_muon_eloss`
      with `--mc24-mu-merge-dir`, `--wrapup-tag`, and `--all-directions`).

Strict Guardrails (AGENTS.md & Stage 15/16):
  - Queries live `condor_status -schedd` and `condor_q -name <schedd> -totals`.
  - HARD-EXCLUDES BOTH `bigbird20.cern.ch` AND `bigbird21.cern.ch` unconditionally.
  - Spreads large batches across top N distinct lowest-load healthy EL9 bigbird schedds.
  - Writes `.sub`, copied `worker.sh` / `run_wrapup.sh`, copied `tasks.json`, and stdio logs
    strictly on AFS `~/condor/geoRotation_test/stage16_matrix/`
    (`should_transfer_files = NO`, `getenv = False`, ZERO `/eos/` paths inside ANY `.sub`).
  - Dry-run is default; explicit `--submit` is required to invoke `condor_submit`.
"""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.submit_stage15_fasernu04_material import (  # noqa: E402
    CALYPSO_ASETUP_FASER,
    STAGE15_HARD_EXCLUDED_SCHEDDS,
    TIER3_CALYPSO_RUN,
    atomic_copy_file,
    atomic_write_json,
    is_hard_excluded_schedd,
    query_best_schedd,
    query_top_n_schedds,
)

STAGE16_HARD_EXCLUDED_SCHEDDS: frozenset[str] = frozenset(
    set(STAGE15_HARD_EXCLUDED_SCHEDDS) | {"bigbird20.cern.ch", "bigbird21.cern.ch"}
)
assert "bigbird20.cern.ch" in STAGE16_HARD_EXCLUDED_SCHEDDS, "bigbird20.cern.ch must be hard-excluded"
assert "bigbird21.cern.ch" in STAGE16_HARD_EXCLUDED_SCHEDDS, "bigbird21.cern.ch must be hard-excluded"

# Frozen Stage 16 study roots & build anchors
STAGE16_RESULTS_ROOT_DEFAULT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix"
)
STAGE16_AFS_SUBMIT_ROOT_DEFAULT = Path.home() / "condor" / "geoRotation_test" / "stage16_matrix"

BASE_CALYPSO_RUN_DEFAULT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/base_9efc808c/run"
)
BASE_CALYPSO_GIT_SHA = "9efc808c"
STAGE16_OVERLAY_RUN_DEFAULT = STAGE16_RESULTS_ROOT_DEFAULT / "builds" / "exp_stage16_kf_fix" / "run"
STAGE16_MERGE_OVERLAY_RUN_DEFAULT = (
    STAGE16_RESULTS_ROOT_DEFAULT / "builds" / "exp_stage16_kf_merge_fix" / "run"
)
STAGE15_MC24_FROZEN_SHARDS_DEFAULT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material"
    "/mc24_charge_id/prod/shards"
)

LCG_SETUP = "/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh"
FASER_MPL_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")

WORKER_SRC_DEFAULT = REPO_ROOT / "scripts" / "stage16_official_worker.sh"
REDUCE_BIN_DEFAULT = STAGE16_RESULTS_ROOT_DEFAULT / "bin" / "stage16_official_reduce"
ANALYZE_SCRIPT_DEFAULT = REPO_ROOT / "analysis" / "stage16_matrix_analyze.py"
FIGURES_SCRIPT_DEFAULT = REPO_ROOT / "analysis" / "stage16_matrix_figures.py"

VALID_BUILD_NAMES: tuple[str, ...] = ("official_master", "s16_unrot", "s16_rot")
MERGE_VALID_BUILD_NAMES: tuple[str, ...] = (
    "official_master",
    "s16_unrot",
    "s16_rot",
    "s16_unrot_unmod_merge",
    "s16_rot_unmod_merge",
)
DEFAULT_MU_REFRESH_BUILDS: tuple[str, ...] = ("s16_unrot", "s16_rot")
DEFAULT_MU_MERGE_BUILDS: tuple[str, ...] = ("official_master", "s16_unrot", "s16_rot")
MERGE_CANARY_BUILDS: tuple[str, ...] = (
    "official_master",
    "s16_unrot",
    "s16_rot",
    "s16_unrot_unmod_merge",
    "s16_rot_unmod_merge",
)
ALL_THREE_BUILDS: tuple[str, ...] = ("official_master", "s16_unrot", "s16_rot")

# Verified live EOS RDO anchors
SIM_EOS_ROOT_DEFAULT = Path("/eos/experiment/faser/data0/sim")

# MC24 Particle-Gun Muons (250,000 evts/file; Stage 15 frozen 100-shard grid)
MC24_MU_DATASET_SPECS: tuple[tuple[int, str, int], ...] = (
    (100047, "mumi", 13),
    (100048, "mupl", -13),
)
MC24_MU_FILE_IDS: tuple[int, ...] = (0, 1, 2, 3, 4)
MC24_MU_CHUNKS_PER_FILE = 10
MC24_MU_EVENTS_PER_JOB = 5000

# MC24 FORESEE e+e- RDOs (verified exact counts on EOS: 10*2k + 10*2k + 50*1k = 90,000 evts;
# walltime-tuned to 40x500 + 40x500 + 50x1000 = 130 jobs, ~20-30 min/job on longlunch)
MC24_FORESEE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "dataset_id": 110033,
        "subdir": "mc24/foresee/110033/rdo/master_dev",
        "prefix": "FaserMC-MC24_FS_Aee_010MeV_1Em5-110033",
        "tag": "master_dev",
        "n_files": 10,
        "step": 2,
        "events_per_file": 2000,
        "chunks_per_file": 4,
    },
    {
        "dataset_id": 110038,
        "subdir": "mc24/foresee/110038/rdo/master_dev",
        "prefix": "FaserMC-MC24_FS_Aee_100MeV_1Em5-110038",
        "tag": "master_dev",
        "n_files": 10,
        "step": 4,
        "events_per_file": 2000,
        "chunks_per_file": 4,
    },
    {
        "dataset_id": 111245,
        "subdir": "mc24/foresee/111245/rdo/s0016",
        "prefix": "FaserMC-MC24_FS_FlatE_Aee_500MeV_110mm_4m-111245",
        "tag": "s0016",
        "n_files": 50,
        "step": 10,
        "events_per_file": 1000,
        "chunks_per_file": 1,
    },
)

# MC22 Single-Electron MDC Control (verified exact counts on EOS: 16 * 2,500 = 40,000 evts;
# walltime-tuned to 16 * 2 * 1,250 = 32 jobs, ~28 min/job on longlunch)
MC22_E_SPEC: dict[str, Any] = {
    "dataset_id": 100020,
    "subdir": "mc22/particle_gun/100020/rdo/s0008",
    "prefix": "FaserMC-MC22_PG_elec_logE-100020",
    "tag": "s0008",
    "n_files": 16,
    "step": 5,
    "events_per_file": 2500,
    "chunks_per_file": 2,
}

DEFAULT_SUBCHUNKS = 4

WORKER_CPUS = 4
WORKER_MEMORY_MB = 8000
WORKER_DISK_GB = 24
WORKER_FLAVOUR = "longlunch"
MERGE_WORKER_FLAVOUR = "workday"

WRAPUP_CPUS = 8
WRAPUP_MEMORY_MB = 16000
WRAPUP_DISK_GB = 16
WRAPUP_FLAVOUR = "longlunch"


def parse_builds_csv(
    builds_csv: str,
    *,
    allowed_builds: Sequence[str] = VALID_BUILD_NAMES,
) -> list[str]:
    """Parse and validate comma-separated build names in canonical non-duplicated order."""
    out: list[str] = []
    allowed_tuple = tuple(allowed_builds)
    for raw in builds_csv.split(","):
        name = raw.strip()
        if not name:
            continue
        if name not in allowed_tuple:
            raise ValueError(
                f"Unsupported build name {name!r}; expected subset of {allowed_tuple}"
            )
        if name in out:
            raise ValueError(f"Duplicate build name in --builds: {name!r}")
        out.append(name)
    if not out:
        raise ValueError("--builds must specify at least one valid build")
    return out


def rdo_path_for(
    dataset_id: int,
    file_id: int,
    sim_root: Path = SIM_EOS_ROOT_DEFAULT,
) -> Path:
    """Return canonical verified EOS RDO path for any Stage 16 official dataset_id and file_id."""
    if file_id < 0:
        raise ValueError(f"file_id must be >= 0, got {file_id!r}")

    mu_tags = {dsid: tag for dsid, tag, _ in MC24_MU_DATASET_SPECS}
    if dataset_id in mu_tags:
        s0 = file_id * 50
        s1 = s0 + 49
        tag = mu_tags[dataset_id]
        fname = f"FaserMC-MC24_PG_{tag}_fasernu_5mrad_flukaE-{dataset_id}-{s0:05d}-{s1:05d}-s0013-RDO.root"
        return sim_root / "mc24" / "particle_gun" / str(dataset_id) / "rdo" / "s0013" / fname

    for spec in MC24_FORESEE_SPECS:
        if dataset_id == spec["dataset_id"]:
            if file_id >= spec["n_files"]:
                raise ValueError(
                    f"file_id={file_id} out of range for dataset {dataset_id} (n_files={spec['n_files']})"
                )
            step = spec["step"]
            s0 = file_id * step
            s1 = s0 + step - 1
            fname = f"{spec['prefix']}-{s0:05d}-{s1:05d}-{spec['tag']}-RDO.root"
            return sim_root / spec["subdir"] / fname

    if dataset_id == MC22_E_SPEC["dataset_id"]:
        if file_id >= MC22_E_SPEC["n_files"]:
            raise ValueError(
                f"file_id={file_id} out of range for dataset 100020 (n_files={MC22_E_SPEC['n_files']})"
            )
        step = MC22_E_SPEC["step"]
        s0 = file_id * step
        s1 = s0 + step - 1
        fname = f"{MC22_E_SPEC['prefix']}-{s0:05d}-{s1:05d}-{MC22_E_SPEC['tag']}-RDO.root"
        return sim_root / MC22_E_SPEC["subdir"] / fname

    raise ValueError(f"Unsupported Stage 16 official dataset_id={dataset_id!r}")


def _assert_unique_nonoverlapping_tasks(tasks: Sequence[dict[str, Any]]) -> None:
    """Fail-fast invariant check: unique task_ids, unique output_dirs, zero overlapping event ranges."""
    seen_ids: set[str] = set()
    seen_out: set[str] = set()
    by_file: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for t in tasks:
        tid = str(t["task_id"])
        out_dir = str(t["output_dir"])
        if tid in seen_ids:
            raise AssertionError(f"Duplicate task_id: {tid}")
        if out_dir in seen_out:
            raise AssertionError(f"Duplicate output_dir: {out_dir}")
        seen_ids.add(tid)
        seen_out.add(out_dir)

        dsid = int(t["dataset_id"])
        fid = int(t["file_id"])
        skip = int(t["skip_events"])
        nev = int(t["n_events"])
        if skip < 0 or nev <= 0:
            raise AssertionError(f"Invalid range in {tid}: skip={skip}, n_events={nev}")
        by_file.setdefault((dsid, fid), []).append((skip, skip + nev))

    for key, intervals in by_file.items():
        intervals.sort()
        for (a0, a1), (b0, b1) in zip(intervals, intervals[1:]):
            if b0 < a1:
                raise AssertionError(
                    f"Overlapping event ranges for (dataset_id, file_id)={key}: "
                    f"[{a0}, {a1}) overlaps [{b0}, {b1})"
                )


def _make_official_worker_task(
    *,
    batch_id: str,
    task_id: str,
    mode: str,
    geom: str,
    builds: Sequence[str],
    use_no_ift: bool,
    dataset_id: int,
    file_id: int,
    skip_events: int,
    n_events: int,
    n_subchunks: int,
    shards_dir: Path,
    base_calypso_run: Path,
    tier3_calypso_run: Path,
    overlay_run: Path,
    reduce_bin: Path,
    stage15_overlay_run: Path | None = None,
    unmod_overlay_run: Path | None = None,
    rot_material_map: str = "RotatedInput",
    unrot_material_map: str = "UnrotatedInput",
    use_complete_fasernu04: bool | None = None,
    sim_root: Path = SIM_EOS_ROOT_DEFAULT,
    timeout_s: int = 0,
) -> dict[str, Any]:
    if mode not in ("mc24_mu_refresh", "official_e", "mc24_mu_merge"):
        raise ValueError(f"Unsupported mode={mode!r}")
    if geom not in ("TI12MC04", "TI12MC03"):
        raise ValueError(f"Unsupported geom={geom!r}")

    compact_filename = (
        "compact.root"
        if mode in ("mc24_mu_refresh", "mc24_mu_merge")
        else "official_e_compact.root"
    )
    out_dir = shards_dir / task_id
    input_file = rdo_path_for(dataset_id, file_id, sim_root=sim_root)
    complete_flag = (geom == "TI12MC04") if use_complete_fasernu04 is None else bool(use_complete_fasernu04)

    return {
        "batch_id": batch_id,
        "task_id": task_id,
        "mode": mode,
        "geom": geom,
        "builds": list(builds),
        "use_no_ift": bool(use_no_ift),
        "rot_material_map": str(rot_material_map),
        "unrot_material_map": str(unrot_material_map),
        "use_complete_fasernu04": complete_flag,
        "compact_filename": compact_filename,
        "dataset_id": int(dataset_id),
        "file_id": int(file_id),
        "input_file": str(input_file),
        "skip_events": int(skip_events),
        "n_events": int(n_events),
        "events": int(n_events),
        "n_subchunks": int(n_subchunks),
        "cpus": WORKER_CPUS,
        "output_dir": str(out_dir),
        "expected_outputs": [
            str(out_dir / "summary.json"),
            str(out_dir / compact_filename),
        ],
        "base_calypso_run": str(base_calypso_run),
        "base_calypso_git_sha": BASE_CALYPSO_GIT_SHA,
        "tier3_calypso_run": str(tier3_calypso_run),
        "stage15_overlay_run": str(stage15_overlay_run) if stage15_overlay_run else "",
        "overlay_run": str(overlay_run),
        "unmod_overlay_run": str(unmod_overlay_run) if unmod_overlay_run else "",
        "asetup_faser": str(CALYPSO_ASETUP_FASER),
        "reduce_bin": str(reduce_bin),
        "lcg_setup": LCG_SETUP,
        "timeout_s": int(timeout_s),
    }


def build_official_canary_tasks(
    *,
    results_root: Path,
    mu_refresh_builds: Sequence[str] = DEFAULT_MU_REFRESH_BUILDS,
    mc22_rot_material_map: str = "RotatedInput",
    mc22_unrot_material_map: str = "UnrotatedInput",
    mc22_use_complete_fasernu04: bool = False,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    stage15_overlay_run: Path | None = None,
    overlay_run: Path = STAGE16_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    sim_root: Path = SIM_EOS_ROOT_DEFAULT,
    n_subchunks: int = DEFAULT_SUBCHUNKS,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build official_canary batch: 4 jobs (100047 f00 2k, 110038 f00 2k, 111245 f00 1k, 100020 f00 2k)."""
    shards_dir = results_root / "official_canary" / "shards"
    tasks = [
        _make_official_worker_task(
            batch_id="S16-OFFICIAL-CANARY",
            task_id="s16_canary_100047_f00_s00000",
            mode="mc24_mu_refresh",
            geom="TI12MC04",
            builds=mu_refresh_builds,
            use_no_ift=False,
            dataset_id=100047,
            file_id=0,
            skip_events=0,
            n_events=2000,
            n_subchunks=n_subchunks,
            shards_dir=shards_dir,
            base_calypso_run=base_calypso_run,
            tier3_calypso_run=tier3_calypso_run,
            stage15_overlay_run=stage15_overlay_run,
            overlay_run=overlay_run,
            reduce_bin=reduce_bin,
            sim_root=sim_root,
            timeout_s=timeout_s,
        ),
        _make_official_worker_task(
            batch_id="S16-OFFICIAL-CANARY",
            task_id="s16_canary_110038_f00_s00000",
            mode="official_e",
            geom="TI12MC04",
            builds=ALL_THREE_BUILDS,
            use_no_ift=True,
            dataset_id=110038,
            file_id=0,
            skip_events=0,
            n_events=2000,
            n_subchunks=n_subchunks,
            shards_dir=shards_dir,
            base_calypso_run=base_calypso_run,
            tier3_calypso_run=tier3_calypso_run,
            stage15_overlay_run=stage15_overlay_run,
            overlay_run=overlay_run,
            reduce_bin=reduce_bin,
            sim_root=sim_root,
            timeout_s=timeout_s,
        ),
        _make_official_worker_task(
            batch_id="S16-OFFICIAL-CANARY",
            task_id="s16_canary_111245_f00_s00000",
            mode="official_e",
            geom="TI12MC04",
            builds=ALL_THREE_BUILDS,
            use_no_ift=True,
            dataset_id=111245,
            file_id=0,
            skip_events=0,
            n_events=1000,
            n_subchunks=n_subchunks,
            shards_dir=shards_dir,
            base_calypso_run=base_calypso_run,
            tier3_calypso_run=tier3_calypso_run,
            stage15_overlay_run=stage15_overlay_run,
            overlay_run=overlay_run,
            reduce_bin=reduce_bin,
            sim_root=sim_root,
            timeout_s=timeout_s,
        ),
        _make_official_worker_task(
            batch_id="S16-OFFICIAL-CANARY",
            task_id="s16_canary_100020_f00_s00000",
            mode="official_e",
            geom="TI12MC03",
            builds=ALL_THREE_BUILDS,
            use_no_ift=True,
            dataset_id=100020,
            file_id=0,
            skip_events=0,
            n_events=2000,
            n_subchunks=n_subchunks,
            shards_dir=shards_dir,
            base_calypso_run=base_calypso_run,
            tier3_calypso_run=tier3_calypso_run,
            stage15_overlay_run=stage15_overlay_run,
            overlay_run=overlay_run,
            reduce_bin=reduce_bin,
            rot_material_map=mc22_rot_material_map,
            unrot_material_map=mc22_unrot_material_map,
            use_complete_fasernu04=mc22_use_complete_fasernu04,
            sim_root=sim_root,
            timeout_s=timeout_s,
        ),
    ]
    _assert_unique_nonoverlapping_tasks(tasks)
    return tasks


def build_mc24_mu_refresh_tasks(
    *,
    results_root: Path,
    builds: Sequence[str] = DEFAULT_MU_REFRESH_BUILDS,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    stage15_overlay_run: Path | None = None,
    overlay_run: Path = STAGE16_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    sim_root: Path = SIM_EOS_ROOT_DEFAULT,
    events_per_job: int = MC24_MU_EVENTS_PER_JOB,
    chunks_per_file: int = MC24_MU_CHUNKS_PER_FILE,
    file_ids: Sequence[int] = MC24_MU_FILE_IDS,
    n_subchunks: int = DEFAULT_SUBCHUNKS,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build exact 100-shard MC24 muon KF-fix refresh batch matching frozen Stage 15 shards."""
    shards_dir = results_root / "mc24_mu_refresh" / "shards"
    tasks: list[dict[str, Any]] = []
    for fid in file_ids:
        for c_idx in range(chunks_per_file):
            skip = c_idx * events_per_job
            for dsid, _tag, _pdg in MC24_MU_DATASET_SPECS:
                tid = f"mc24_mu_refresh_{dsid}_f{fid:02d}_s{skip:05d}"
                tasks.append(
                    _make_official_worker_task(
                        batch_id="S16-MC24-MU-REFRESH",
                        task_id=tid,
                        mode="mc24_mu_refresh",
                        geom="TI12MC04",
                        builds=builds,
                        use_no_ift=False,
                        dataset_id=dsid,
                        file_id=fid,
                        skip_events=skip,
                        n_events=events_per_job,
                        n_subchunks=n_subchunks,
                        shards_dir=shards_dir,
                        base_calypso_run=base_calypso_run,
                        tier3_calypso_run=tier3_calypso_run,
                        stage15_overlay_run=stage15_overlay_run,
                        overlay_run=overlay_run,
                        reduce_bin=reduce_bin,
                        sim_root=sim_root,
                        timeout_s=timeout_s,
                    )
                )
    _assert_unique_nonoverlapping_tasks(tasks)
    return tasks


def build_mc24_mu_merge_canary_tasks(
    *,
    results_root: Path,
    builds: Sequence[str] = MERGE_CANARY_BUILDS,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    stage15_overlay_run: Path | None = None,
    merge_overlay_run: Path = STAGE16_MERGE_OVERLAY_RUN_DEFAULT,
    unmod_overlay_run: Path = STAGE16_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    sim_root: Path = SIM_EOS_ROOT_DEFAULT,
    events_per_job: int = MC24_MU_EVENTS_PER_JOB,
    n_subchunks: int = DEFAULT_SUBCHUNKS,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build 2-job (10,000-evt) MC24 muon merge canary comparing fixed vs unmodified MergeTracksAlg."""
    shards_dir = results_root / "mc24_mu_merge_canary" / "shards"
    tasks: list[dict[str, Any]] = []
    for dsid, _tag, _pdg in MC24_MU_DATASET_SPECS:
        tid = f"mc24_mu_merge_canary_{dsid}_f00_s00000"
        tasks.append(
            _make_official_worker_task(
                batch_id="S16-MC24-MU-MERGE-CANARY",
                task_id=tid,
                mode="mc24_mu_merge",
                geom="TI12MC04",
                builds=builds,
                use_no_ift=False,
                dataset_id=dsid,
                file_id=0,
                skip_events=0,
                n_events=events_per_job,
                n_subchunks=n_subchunks,
                shards_dir=shards_dir,
                base_calypso_run=base_calypso_run,
                tier3_calypso_run=tier3_calypso_run,
                stage15_overlay_run=stage15_overlay_run,
                overlay_run=merge_overlay_run,
                unmod_overlay_run=unmod_overlay_run,
                reduce_bin=reduce_bin,
                sim_root=sim_root,
                timeout_s=timeout_s,
            )
        )
    _assert_unique_nonoverlapping_tasks(tasks)
    return tasks


def build_mc24_mu_merge_tasks(
    *,
    results_root: Path,
    builds: Sequence[str] = DEFAULT_MU_MERGE_BUILDS,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    stage15_overlay_run: Path | None = None,
    merge_overlay_run: Path = STAGE16_MERGE_OVERLAY_RUN_DEFAULT,
    unmod_overlay_run: Path | None = None,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    sim_root: Path = SIM_EOS_ROOT_DEFAULT,
    events_per_job: int = MC24_MU_EVENTS_PER_JOB,
    chunks_per_file: int = MC24_MU_CHUNKS_PER_FILE,
    file_ids: Sequence[int] = MC24_MU_FILE_IDS,
    n_subchunks: int = DEFAULT_SUBCHUNKS,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build exact 100-shard (500,000-evt) MC24 muon merge batch aligned 1-to-1 with Stage 15/16."""
    shards_dir = results_root / "mc24_mu_merge" / "shards"
    tasks: list[dict[str, Any]] = []
    for fid in file_ids:
        for c_idx in range(chunks_per_file):
            skip = c_idx * events_per_job
            for dsid, _tag, _pdg in MC24_MU_DATASET_SPECS:
                tid = f"mc24_mu_merge_{dsid}_f{fid:02d}_s{skip:05d}"
                tasks.append(
                    _make_official_worker_task(
                        batch_id="S16-MC24-MU-MERGE",
                        task_id=tid,
                        mode="mc24_mu_merge",
                        geom="TI12MC04",
                        builds=builds,
                        use_no_ift=False,
                        dataset_id=dsid,
                        file_id=fid,
                        skip_events=skip,
                        n_events=events_per_job,
                        n_subchunks=n_subchunks,
                        shards_dir=shards_dir,
                        base_calypso_run=base_calypso_run,
                        tier3_calypso_run=tier3_calypso_run,
                        stage15_overlay_run=stage15_overlay_run,
                        overlay_run=merge_overlay_run,
                        unmod_overlay_run=unmod_overlay_run,
                        reduce_bin=reduce_bin,
                        sim_root=sim_root,
                        timeout_s=timeout_s,
                    )
                )
    _assert_unique_nonoverlapping_tasks(tasks)
    return tasks


def build_official_mc24_e_tasks(
    *,
    results_root: Path,
    builds: Sequence[str] = ALL_THREE_BUILDS,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    stage15_overlay_run: Path | None = None,
    overlay_run: Path = STAGE16_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    sim_root: Path = SIM_EOS_ROOT_DEFAULT,
    n_subchunks: int = DEFAULT_SUBCHUNKS,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build 130-job official MC24 FORESEE e+e- batch (110033 40x500 + 110038 40x500 + 111245 50x1k = 90k)."""
    shards_dir = results_root / "official_mc24_e" / "shards"
    tasks: list[dict[str, Any]] = []
    for spec in MC24_FORESEE_SPECS:
        dsid = int(spec["dataset_id"])
        n_files = int(spec["n_files"])
        ev_per_file = int(spec["events_per_file"])
        chunks_per_file = int(spec["chunks_per_file"])
        if ev_per_file % chunks_per_file != 0:
            raise ValueError(
                f"events_per_file={ev_per_file} not divisible by chunks_per_file={chunks_per_file} "
                f"for dataset {dsid}"
            )
        ev_per_job = ev_per_file // chunks_per_file
        for fid in range(n_files):
            for c_idx in range(chunks_per_file):
                skip = c_idx * ev_per_job
                tid = f"official_mc24_e_{dsid}_f{fid:02d}_s{skip:05d}"
                tasks.append(
                    _make_official_worker_task(
                        batch_id="S16-OFFICIAL-MC24-E",
                        task_id=tid,
                        mode="official_e",
                        geom="TI12MC04",
                        builds=builds,
                        use_no_ift=True,
                        dataset_id=dsid,
                        file_id=fid,
                        skip_events=skip,
                        n_events=ev_per_job,
                        n_subchunks=n_subchunks,
                        shards_dir=shards_dir,
                        base_calypso_run=base_calypso_run,
                        tier3_calypso_run=tier3_calypso_run,
                        stage15_overlay_run=stage15_overlay_run,
                        overlay_run=overlay_run,
                        reduce_bin=reduce_bin,
                        sim_root=sim_root,
                        timeout_s=timeout_s,
                    )
                )
    _assert_unique_nonoverlapping_tasks(tasks)
    return tasks


def build_official_mc22_e_tasks(
    *,
    results_root: Path,
    builds: Sequence[str] = ALL_THREE_BUILDS,
    rot_material_map: str = "RotatedInput",
    unrot_material_map: str = "UnrotatedInput",
    use_complete_fasernu04: bool = False,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    stage15_overlay_run: Path | None = None,
    overlay_run: Path = STAGE16_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    sim_root: Path = SIM_EOS_ROOT_DEFAULT,
    n_subchunks: int = DEFAULT_SUBCHUNKS,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build 32-job official MC22 100020 single-electron MDC control batch (16f x 2 x 1,250 = 40k, TI12MC03)."""
    shards_dir = results_root / "official_mc22_e" / "shards"
    dsid = int(MC22_E_SPEC["dataset_id"])
    n_files = int(MC22_E_SPEC["n_files"])
    ev_per_file = int(MC22_E_SPEC["events_per_file"])
    chunks_per_file = int(MC22_E_SPEC["chunks_per_file"])
    if ev_per_file % chunks_per_file != 0:
        raise ValueError(
            f"events_per_file={ev_per_file} not divisible by chunks_per_file={chunks_per_file} "
            f"for dataset {dsid}"
        )
    ev_per_job = ev_per_file // chunks_per_file
    tasks: list[dict[str, Any]] = []
    for fid in range(n_files):
        for c_idx in range(chunks_per_file):
            skip = c_idx * ev_per_job
            tid = f"official_mc22_e_{dsid}_f{fid:02d}_s{skip:05d}"
            tasks.append(
                _make_official_worker_task(
                    batch_id="S16-OFFICIAL-MC22-E",
                    task_id=tid,
                    mode="official_e",
                    geom="TI12MC03",
                    builds=builds,
                    use_no_ift=True,
                    dataset_id=dsid,
                    file_id=fid,
                    skip_events=skip,
                    n_events=ev_per_job,
                    n_subchunks=n_subchunks,
                    shards_dir=shards_dir,
                    base_calypso_run=base_calypso_run,
                    tier3_calypso_run=tier3_calypso_run,
                    stage15_overlay_run=stage15_overlay_run,
                    overlay_run=overlay_run,
                    reduce_bin=reduce_bin,
                    rot_material_map=rot_material_map,
                    unrot_material_map=unrot_material_map,
                    use_complete_fasernu04=use_complete_fasernu04,
                    sim_root=sim_root,
                    timeout_s=timeout_s,
                )
            )
    _assert_unique_nonoverlapping_tasks(tasks)
    return tasks


def task_complete(task: dict[str, Any]) -> bool:
    """Return True iff summary.json has status=='ok', matching mode/n_events/builds, and non-empty outputs."""
    out_dir = Path(task["output_dir"])
    s_p = out_dir / "summary.json"
    if not (s_p.is_file() and s_p.stat().st_size > 0):
        return False
    try:
        s = json.loads(s_p.read_text(encoding="utf-8"))
        if s.get("status") != "ok":
            return False
        if "mode" in task and s.get("mode") != task["mode"]:
            return False
        if "n_events" in task and int(s.get("n_events", -1)) != int(task["n_events"]):
            return False
        if "builds" in task and task["builds"] is not None:
            task_builds = task["builds"]
            if isinstance(task_builds, str):
                task_builds = [b.strip() for b in task_builds.split(",") if b.strip()]
            if set(s.get("builds") or []) != set(task_builds):
                return False
    except Exception:
        return False
    compact_name = task.get("compact_filename") or (
        "compact.root"
        if task.get("mode") in ("mc24_mu_refresh", "mc24_mu_merge")
        else "official_e_compact.root"
    )
    expected = task.get("expected_outputs") or [str(s_p), str(out_dir / compact_name)]
    return all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in expected)


def partition_tasks_across_schedds(
    tasks: Sequence[dict[str, Any]],
    schedds: Sequence[str],
) -> list[tuple[str, list[dict[str, Any]]]]:
    """Round-robin partition of tasks across distinct schedds (dropping empty partitions)."""
    if not schedds:
        raise ValueError("schedds must be non-empty")
    buckets: list[list[dict[str, Any]]] = [[] for _ in schedds]
    for i, t in enumerate(tasks):
        buckets[i % len(schedds)].append(dict(t))
    return [(s, b) for s, b in zip(schedds, buckets) if b]


def freeze_worker_assets(
    results_root: Path,
    *,
    builds_used: Sequence[str],
    base_calypso_run: Path,
    tier3_calypso_run: Path,
    stage15_overlay_run: Path | None,
    overlay_run: Path,
    reduce_bin_src: Path,
    allow_unbuilt: bool,
    is_merge_batch: bool = False,
    unmod_overlay_run: Path | None = None,
) -> dict[str, Path]:
    """Verify required builds and atomically freeze stage16_official_reduce binary into EOS."""
    checks: list[tuple[Path, str]] = [(Path(LCG_SETUP), "LCG_107 setup.sh")]
    if "official_master" in builds_used:
        checks.append((base_calypso_run / "setup.sh", "official_master base_9efc808c setup.sh"))
    uses_s16 = any(b in builds_used for b in ("s16_unrot", "s16_rot"))
    uses_unmod = any(b in builds_used for b in ("s16_unrot_unmod_merge", "s16_rot_unmod_merge"))
    if uses_s16 or uses_unmod:
        checks.append((tier3_calypso_run / "setup.sh", "Tier-3 Calypso setup.sh"))
        if stage15_overlay_run is not None:
            checks.append((stage15_overlay_run / "setup.sh", "Stage 15 overlay setup.sh"))
    if uses_s16:
        ov_label = (
            "Stage 16 merge-fix overlay setup.sh"
            if is_merge_batch
            else "Stage 16 KF-fix overlay setup.sh"
        )
        checks.append((overlay_run / "setup.sh", ov_label))
        if is_merge_batch:
            checks.append(
                (
                    overlay_run / "lib" / "libTrkAlgorithms.so",
                    "Stage 16 merge-fix overlay libTrkAlgorithms.so",
                )
            )
    if uses_unmod:
        if unmod_overlay_run is None:
            raise ValueError("unmod_overlay_run is required when *_unmod_merge builds are used")
        checks.append((unmod_overlay_run / "setup.sh", "Stage 16 unmodified-merge overlay setup.sh"))
        unmod_trk_so = unmod_overlay_run / "lib" / "libTrkAlgorithms.so"
        if unmod_trk_so.is_file():
            raise RuntimeError(
                f"unmod_overlay_run unexpectedly contains libTrkAlgorithms.so: {unmod_trk_so}"
            )

    for req_file, label in checks:
        if not req_file.is_file():
            if allow_unbuilt:
                print(f"[WARN] --allow-unbuilt dry-run: missing {label} at {req_file}", file=sys.stderr)
            else:
                raise FileNotFoundError(f"Missing required {label}: {req_file}")

    frozen_bin = results_root / "frozen" / "bin" / "stage16_official_reduce"
    frozen_bin.parent.mkdir(parents=True, exist_ok=True)
    if reduce_bin_src.is_file():
        atomic_copy_file(reduce_bin_src, frozen_bin, executable=True)
    elif allow_unbuilt:
        print(
            f"[WARN] --allow-unbuilt dry-run: missing reduce_bin at {reduce_bin_src}",
            file=sys.stderr,
        )
    else:
        raise FileNotFoundError(f"Missing required compiled reducer binary: {reduce_bin_src}")

    return {"reduce_bin": frozen_bin}


def write_and_submit_worker_slice(
    *,
    batch_id: str,
    slice_name: str,
    worker_src: Path,
    tasks: list[dict[str, Any]],
    eos_batch_dir: Path,
    afs_batch_dir: Path,
    flavour: str,
    cpus: int,
    memory_mb: int,
    disk_gb: int,
    schedd: str,
    do_submit: bool,
) -> dict[str, Any]:
    """Write frozen tasks.json (EOS + AFS), AFS worker.sh & AFS-only .sub, optionally submit."""
    if is_hard_excluded_schedd(schedd):
        raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {schedd}")
    if not worker_src.is_file():
        raise FileNotFoundError(f"Missing worker script: {worker_src}")

    eos_batch_dir.mkdir(parents=True, exist_ok=True)
    afs_batch_dir.mkdir(parents=True, exist_ok=True)
    afs_logs = afs_batch_dir / "logs"
    afs_logs.mkdir(parents=True, exist_ok=True)

    for t in tasks:
        Path(t["output_dir"]).mkdir(parents=True, exist_ok=True)

    eos_tasks_json = eos_batch_dir / f"tasks_{slice_name}.json"
    afs_tasks_json = afs_batch_dir / "tasks.json"
    atomic_write_json(eos_tasks_json, tasks)
    atomic_write_json(afs_tasks_json, tasks)

    afs_worker = afs_batch_dir / "worker.sh"
    atomic_copy_file(worker_src, afs_worker, executable=True)

    sub_file = afs_batch_dir / f"{slice_name}.sub"
    sub_content = (
        f"universe = vanilla\n"
        f"initialdir = {afs_batch_dir}\n"
        f"executable = {afs_worker}\n"
        f"arguments = {afs_tasks_json} $(Process)\n"
        f"request_cpus = {int(cpus)}\n"
        f"request_memory = {int(memory_mb)}\n"
        f"request_disk = {int(disk_gb)}GB\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "{flavour}"\n'
        f'+GeoRotationStage = "Stage16_Official_{batch_id}_{slice_name}"\n'
        f"getenv = False\n"
        f"should_transfer_files = NO\n"
        f'environment = "CCACHE_DISABLE=1 HOME={Path.home()}"\n'
        f"output = {afs_logs}/{slice_name}.$(Cluster).$(Process).out\n"
        f"error = {afs_logs}/{slice_name}.$(Cluster).$(Process).err\n"
        f"log = {afs_logs}/{slice_name}.events.log\n"
        f"queue {len(tasks)}\n"
    )
    if "/eos/" in sub_content:
        raise RuntimeError(
            f"Submit file {sub_file} contains an /eos/ path; violating AFS-only .sub guardrail!"
        )
    sub_file.write_text(sub_content, encoding="utf-8")

    cluster_id: int | None = None
    cluster_stdout: str | None = None
    if do_submit and tasks:
        cluster_stdout = subprocess.check_output(
            ["condor_submit", "-name", schedd, str(sub_file)],
            text=True,
        ).strip()
        for tok in cluster_stdout.split():
            if tok.endswith(".") and tok[:-1].isdigit():
                cluster_id = int(tok[:-1])
                break

    total_events = sum(int(t.get("n_events", t.get("events", 0))) for t in tasks)
    return {
        "batch_id": batch_id,
        "slice_name": slice_name,
        "worker_source": str(worker_src),
        "n_jobs": len(tasks),
        "total_events": int(total_events),
        "cpus": int(cpus),
        "memory_mb": int(memory_mb),
        "disk_gb": int(disk_gb),
        "flavour": flavour,
        "tasks_json_eos": str(eos_tasks_json),
        "tasks_json_afs": str(afs_tasks_json),
        "afs_submit_dir": str(afs_batch_dir),
        "afs_logs_dir": str(afs_logs),
        "submit_file": str(sub_file),
        "submit_file_bytes": sub_file.stat().st_size,
        "schedd": schedd,
        "cluster_id": cluster_id,
        "cluster_stdout": cluster_stdout,
        "submitted": bool(do_submit and tasks),
    }


def build_wrapup_shell_script(
    *,
    cpus: int,
    results_root: Path,
    wrapup_dataset: str,
    analyze_script: Path,
    figures_script: Path,
    gun_mu_3st_dir: Path,
    gun_mu_4st_dir: Path,
    gun_e_3st_dir: Path,
    gun_e_4st_canary_dir: Path,
    mc24_mu_frozen_dir: Path,
    mc24_mu_refresh_dir: Path,
    mc24_e_dir: Path,
    mc22_e_dir: Path,
    skip_figures: bool,
    mc24_mu_merge_dir: Path | None = None,
    wrapup_tag: str = "",
) -> str:
    """Render 8-core SSD-staged LCG_107 Stage 16 matrix wrapup script.

    Stages repo scripts, faser-mpl-style/src, and available shard trees onto local SSD
    scratch BEFORE sourcing LCG_107, then invokes `analysis/stage16_matrix_analyze.py` and
    `analysis/stage16_matrix_figures.py` with atomic EOS publication.
    """
    q = shlex.quote
    analysis_dir = results_root / "analysis"
    figures_dir = results_root / "figures"
    status_name = f"wrapup_status_{wrapup_tag}.json" if wrapup_tag else "wrapup_status.json"
    status_json = results_root / status_name
    eff_mc24_mu_merge_dir = mc24_mu_merge_dir or (results_root / "mc24_mu_merge" / "shards")

    lines = [
        "#!/usr/bin/env bash",
        "# Stage 16 8-Core SSD-Staged Unified Matrix Wrapup Worker",
        "set -euo pipefail",
        "",
        "export OMP_NUM_THREADS=1",
        "export OPENBLAS_NUM_THREADS=1",
        "export MKL_NUM_THREADS=1",
        "export NUMEXPR_NUM_THREADS=1",
        "export PYTHONDONTWRITEBYTECODE=1",
        "export CCACHE_DISABLE=1",
        "",
        'SCRATCH_BASE="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}"',
        'WORK_ROOT="${SCRATCH_BASE}/work_s16_matrix_wrapup_$$"',
        'mkdir -p "$WORK_ROOT/mplconfig" "$WORK_ROOT/out/analysis" "$WORK_ROOT/out/figures"',
        'export MPLCONFIGDIR="$WORK_ROOT/mplconfig"',
        "cleanup() {",
        "    cd / 2>/dev/null || true",
        '    rm -rf "$WORK_ROOT"',
        "}",
        "trap cleanup EXIT",
        "",
        'WORKER_HOST="$(hostname -f 2>/dev/null || hostname)"',
        f'echo "[$(date -u +%FT%TZ)] Stage 16 matrix wrapup starting on ${{WORKER_HOST}} (cpus={int(cpus)}, dataset={wrapup_dataset})"',
        "",
        f"REPO_ROOT_SRC={q(str(REPO_ROOT))}",
        f"FASER_MPL_STYLE_SRC={q(str(FASER_MPL_STYLE_SRC))}",
        f"RESULTS_ROOT={q(str(results_root))}",
        f"WRAPUP_DATASET={q(str(wrapup_dataset))}",
        f"WRAPUP_TAG={q(str(wrapup_tag))}",
        f"ANALYSIS_DIR={q(str(analysis_dir))}",
        f"FIGURES_DIR={q(str(figures_dir))}",
        f"ANALYZE_SCRIPT={q(str(analyze_script))}",
        f"FIGURES_SCRIPT={q(str(figures_script))}",
        f"GUN_MU_3ST_DIR={q(str(gun_mu_3st_dir))}",
        f"GUN_MU_4ST_DIR={q(str(gun_mu_4st_dir))}",
        f"GUN_E_3ST_DIR={q(str(gun_e_3st_dir))}",
        f"GUN_E_4ST_CANARY_DIR={q(str(gun_e_4st_canary_dir))}",
        f"MC24_MU_FROZEN_DIR={q(str(mc24_mu_frozen_dir))}",
        f"MC24_MU_REFRESH_DIR={q(str(mc24_mu_refresh_dir))}",
        f"MC24_MU_MERGE_DIR={q(str(eff_mc24_mu_merge_dir))}",
        f"MC24_E_DIR={q(str(mc24_e_dir))}",
        f"MC22_E_DIR={q(str(mc22_e_dir))}",
        f"STATUS_JSON={q(str(status_json))}",
        f"CPUS={int(cpus)}",
        f"SKIP_FIGURES={1 if skip_figures else 0}",
        'mkdir -p "$ANALYSIS_DIR" "$FIGURES_DIR"',
        "",
        "# Stage repo scripts, faser-mpl-style/src, and shard inputs onto local SSD scratch",
        "# BEFORE sourcing LCG_107 to avoid EOS FUSE contention.",
        'LOCAL_STAGE="${WORK_ROOT}/local_stage"',
        'LOCAL_REPO="${LOCAL_STAGE}/repo"',
        'LOCAL_STYLE_SRC="${LOCAL_STAGE}/faser_mpl_style_src"',
        'LOCAL_SHARDS="${LOCAL_STAGE}/shards"',
        'mkdir -p "${LOCAL_REPO}/analysis" "${LOCAL_REPO}/configs" "${LOCAL_REPO}/scripts" "${LOCAL_STYLE_SRC}" "${LOCAL_SHARDS}"',
        "",
        "stage_file() {",
        '    local src="$1"',
        '    local dst="$2"',
        "    local attempt",
        "    for attempt in 1 2 3; do",
        '        if cp -f "$src" "$dst" && [[ -s "$dst" ]]; then',
        "            return 0",
        "        fi",
        "        sleep 1",
        "    done",
        '    echo "[ERROR] Failed to stage ${src} -> ${dst}" >&2',
        "    return 1",
        "}",
        "",
        "stage_py_dir() {",
        '    local sub="$1"',
        '    local src_dir="${REPO_ROOT_SRC}/${sub}"',
        '    local dst_dir="${LOCAL_REPO}/${sub}"',
        "    local py_files=()",
        "    shopt -s nullglob",
        '    py_files=("${src_dir}"/*.py)',
        "    shopt -u nullglob",
        "    if [[ ${#py_files[@]} -eq 0 ]]; then return 0; fi",
        '    cp -f "${py_files[@]}" "${dst_dir}/"',
        "}",
        "",
        "stage_dir_tree() {",
        '    local src_dir="$1"',
        '    local dst_dir="$2"',
        "    local attempt",
        "    for attempt in 1 2 3; do",
        '        rm -rf "${dst_dir:?}" && mkdir -p "${dst_dir}"',
        '        if cp -r "${src_dir}/." "${dst_dir}/"; then',
        "            return 0",
        "        fi",
        "        sleep 1",
        "    done",
        '    echo "[ERROR] Failed to stage directory ${src_dir} -> ${dst_dir}" >&2',
        "    return 1",
        "}",
        "",
        "stage_shards_if_present() {",
        '    local src_dir="$1"',
        '    local dst_dir="$2"',
        '    if [[ -n "$src_dir" && -d "$src_dir" ]] && \\',
        '       [[ -n "$(find "$src_dir" -maxdepth 2 -type f -name \'*.root\' -size +0c -print -quit 2>/dev/null)" ]]; then',
        '        stage_dir_tree "$src_dir" "$dst_dir"',
        "        return 0",
        "    fi",
        "    return 1",
        "}",
        "",
        "stage_4st_e_canary_if_present() {",
        '    local src_dir="$1"',
        '    local dst_dir="$2"',
        '    if [[ -z "$src_dir" || ! -d "$src_dir" ]]; then',
        "        return 1",
        "    fi",
        "    local matched=()",
        "    local d",
        "    shopt -s nullglob",
        '    for d in "${src_dir}"/s16_canary_4st_e_*; do',
        '        if [[ -d "$d" ]]; then',
        '            matched+=("$d")',
        "        fi",
        "    done",
        "    shopt -u nullglob",
        '    if [[ ${#matched[@]} -gt 0 ]]; then',
        '        rm -rf "${dst_dir:?}" && mkdir -p "${dst_dir}"',
        '        for d in "${matched[@]}"; do',
        '            stage_dir_tree "$d" "${dst_dir}/$(basename "$d")"',
        "        done",
        "        return 0",
        "    fi",
        '    stage_dir_tree "$src_dir" "$dst_dir"',
        "    return 0",
        "}",
        "",
        "publish_file_atomic() {",
        '    local src="$1"',
        '    local dst="$2"',
        '    local dst_dir dst_base tmp_dst attempt',
        '    dst_dir="$(dirname "$dst")"',
        '    dst_base="$(basename "$dst")"',
        '    mkdir -p "$dst_dir"',
        '    tmp_dst="${dst_dir}/.${dst_base}.tmp.$$"',
        "    for attempt in 1 2 3; do",
        '        rm -f "$tmp_dst"',
        '        if cp -f "$src" "$tmp_dst" && [[ -s "$tmp_dst" ]] && mv -f "$tmp_dst" "$dst"; then',
        "            return 0",
        "        fi",
        "        sleep 1",
        "    done",
        '    rm -f "$tmp_dst"',
        '    echo "[ERROR] Failed atomic publish ${src} -> ${dst}" >&2',
        "    return 1",
        "}",
        "",
        "publish_dir_atomic() {",
        '    local src_dir="${1%/}"',
        '    local dst_dir="${2%/}"',
        '    mkdir -p "$dst_dir"',
        '    while IFS= read -r -d "" fpath; do',
        '        local rel="${fpath#${src_dir}/}"',
        '        publish_file_atomic "$fpath" "${dst_dir}/${rel}"',
        '    done < <(find "$src_dir" -type f -print0)',
        "}",
        "",
        "T_STAGE_0=$(date +%s)",
        "stage_py_dir analysis",
        "stage_py_dir configs",
        "stage_py_dir scripts",
        'LOCAL_ANALYZE_SCRIPT="${LOCAL_REPO}/analysis/$(basename "$ANALYZE_SCRIPT")"',
        'LOCAL_FIGURES_SCRIPT="${LOCAL_REPO}/analysis/$(basename "$FIGURES_SCRIPT")"',
        'stage_file "$ANALYZE_SCRIPT" "$LOCAL_ANALYZE_SCRIPT"',
        'if [[ "$SKIP_FIGURES" != "1" ]]; then',
        '    stage_file "$FIGURES_SCRIPT" "$LOCAL_FIGURES_SCRIPT"',
        '    stage_dir_tree "$FASER_MPL_STYLE_SRC" "$LOCAL_STYLE_SRC"',
        '    find "$LOCAL_STYLE_SRC" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true',
        "fi",
        "",
        'LOCAL_GUN_MU_3ST=""',
        'LOCAL_GUN_MU_4ST=""',
        'LOCAL_GUN_E_3ST=""',
        'LOCAL_GUN_E_4ST_CANARY=""',
        'LOCAL_MC24_MU_FROZEN=""',
        'LOCAL_MC24_MU_REFRESH=""',
        'LOCAL_MC24_MU_MERGE=""',
        'LOCAL_MC24_E=""',
        'LOCAL_MC22_E=""',
        'if [[ "$WRAPUP_DATASET" == "mc24_muon_eloss" ]]; then',
        '    if stage_shards_if_present "$MC24_MU_FROZEN_DIR" "${LOCAL_SHARDS}/mc24_mu_frozen"; then',
        '        LOCAL_MC24_MU_FROZEN="${LOCAL_SHARDS}/mc24_mu_frozen"',
        "    fi",
        '    if stage_shards_if_present "$MC24_MU_REFRESH_DIR" "${LOCAL_SHARDS}/mc24_mu_refresh"; then',
        '        LOCAL_MC24_MU_REFRESH="${LOCAL_SHARDS}/mc24_mu_refresh"',
        "    fi",
        '    if stage_shards_if_present "$MC24_MU_MERGE_DIR" "${LOCAL_SHARDS}/mc24_mu_merge"; then',
        '        LOCAL_MC24_MU_MERGE="${LOCAL_SHARDS}/mc24_mu_merge"',
        "    fi",
        "else",
        '    if stage_shards_if_present "$GUN_MU_3ST_DIR" "${LOCAL_SHARDS}/gun_mu_3st"; then',
        '        LOCAL_GUN_MU_3ST="${LOCAL_SHARDS}/gun_mu_3st"',
        "    fi",
        '    if stage_shards_if_present "$GUN_MU_4ST_DIR" "${LOCAL_SHARDS}/gun_mu_4st"; then',
        '        LOCAL_GUN_MU_4ST="${LOCAL_SHARDS}/gun_mu_4st"',
        "    fi",
        '    if stage_shards_if_present "$GUN_E_3ST_DIR" "${LOCAL_SHARDS}/gun_e_3st"; then',
        '        LOCAL_GUN_E_3ST="${LOCAL_SHARDS}/gun_e_3st"',
        "    fi",
        '    if stage_4st_e_canary_if_present "$GUN_E_4ST_CANARY_DIR" "${LOCAL_SHARDS}/gun_e_4st_canary"; then',
        '        LOCAL_GUN_E_4ST_CANARY="${LOCAL_SHARDS}/gun_e_4st_canary"',
        "    fi",
        '    if stage_shards_if_present "$MC24_MU_FROZEN_DIR" "${LOCAL_SHARDS}/mc24_mu_frozen"; then',
        '        LOCAL_MC24_MU_FROZEN="${LOCAL_SHARDS}/mc24_mu_frozen"',
        "    fi",
        '    if stage_shards_if_present "$MC24_MU_REFRESH_DIR" "${LOCAL_SHARDS}/mc24_mu_refresh"; then',
        '        LOCAL_MC24_MU_REFRESH="${LOCAL_SHARDS}/mc24_mu_refresh"',
        "    fi",
        '    if stage_shards_if_present "$MC24_MU_MERGE_DIR" "${LOCAL_SHARDS}/mc24_mu_merge"; then',
        '        LOCAL_MC24_MU_MERGE="${LOCAL_SHARDS}/mc24_mu_merge"',
        "    fi",
        '    if stage_shards_if_present "$MC24_E_DIR" "${LOCAL_SHARDS}/official_mc24_e"; then',
        '        LOCAL_MC24_E="${LOCAL_SHARDS}/official_mc24_e"',
        "    fi",
        '    if stage_shards_if_present "$MC22_E_DIR" "${LOCAL_SHARDS}/official_mc22_e"; then',
        '        LOCAL_MC22_E="${LOCAL_SHARDS}/official_mc22_e"',
        "    fi",
        "fi",
        "",
        "WALL_STAGE=$(($(date +%s) - T_STAGE_0))",
        'STAGE_SIZE="$(du -sh "$LOCAL_STAGE" | awk \'{print $1}\')"',
        'echo "[$(date -u +%FT%TZ)] Local SSD staging complete in ${WALL_STAGE}s (size=${STAGE_SIZE})"',
        'cd "$WORK_ROOT"',
        "",
        "# Source LCG_107 AFTER local SSD staging",
        "set --",
        "set +eu",
        f"source {q(LCG_SETUP)}",
        "set -eu",
        "export OMP_NUM_THREADS=1",
        "export OPENBLAS_NUM_THREADS=1",
        "export MKL_NUM_THREADS=1",
        "export NUMEXPR_NUM_THREADS=1",
        'export PYTHONPATH="${LOCAL_STYLE_SRC}:${LOCAL_REPO}:${PYTHONPATH:-}"',
        'python3 -c "import ROOT, numpy, scipy, uproot; print(\'LCG_107 stack OK: ROOT\', ROOT.__version__, \'numpy\', numpy.__version__, \'scipy\', scipy.__version__, \'uproot\', uproot.__version__)"',
        'if [[ "$SKIP_FIGURES" != "1" ]]; then',
        '    python3 -c "import faser_mpl_style, matplotlib; print(\'Figures stack OK:\', faser_mpl_style.__file__, \'matplotlib\', matplotlib.__version__)"',
        "fi",
        "",
        'LOCAL_OUT_ANALYSIS="${WORK_ROOT}/out/analysis"',
        'LOCAL_OUT_FIGURES="${WORK_ROOT}/out/figures"',
        'ANALYZE_TIME_FILE="${WORK_ROOT}/analyze.time"',
        'FIGURES_TIME_FILE="${WORK_ROOT}/figures.time"',
        "T0=$(date +%s)",
        "",
        "ANALYZE_CMD=(",
        '    python3 "$LOCAL_ANALYZE_SCRIPT"',
        '    --dataset "$WRAPUP_DATASET"',
        '    --workers "$CPUS"',
        '    --out-dir "$LOCAL_OUT_ANALYSIS"',
        ")",
        '[[ -n "$LOCAL_GUN_MU_3ST" ]] && ANALYZE_CMD+=(--gun-mu-3st-dir "$LOCAL_GUN_MU_3ST")',
        '[[ -n "$LOCAL_GUN_MU_4ST" ]] && ANALYZE_CMD+=(--gun-mu-4st-dir "$LOCAL_GUN_MU_4ST")',
        '[[ -n "$LOCAL_GUN_E_3ST" ]] && ANALYZE_CMD+=(--gun-e-3st-dir "$LOCAL_GUN_E_3ST")',
        '[[ -n "$LOCAL_GUN_E_4ST_CANARY" ]] && ANALYZE_CMD+=(--gun-e-4st-canary-dir "$LOCAL_GUN_E_4ST_CANARY")',
        '[[ -n "$LOCAL_MC24_MU_FROZEN" ]] && ANALYZE_CMD+=(--mc24-mu-frozen-dir "$LOCAL_MC24_MU_FROZEN")',
        '[[ -n "$LOCAL_MC24_MU_REFRESH" ]] && ANALYZE_CMD+=(--mc24-mu-refresh-dir "$LOCAL_MC24_MU_REFRESH")',
        '[[ -n "$LOCAL_MC24_MU_MERGE" ]] && ANALYZE_CMD+=(--mc24-mu-merge-dir "$LOCAL_MC24_MU_MERGE")',
        '[[ -n "$LOCAL_MC24_E" ]] && ANALYZE_CMD+=(--mc24-e-dir "$LOCAL_MC24_E")',
        '[[ -n "$LOCAL_MC22_E" ]] && ANALYZE_CMD+=(--mc22-e-dir "$LOCAL_MC22_E")',
        "",
        "TS1=$(date +%s)",
        'if [[ -x /usr/bin/time ]]; then',
        '    /usr/bin/time -v -o "$ANALYZE_TIME_FILE" "${ANALYZE_CMD[@]}"',
        "else",
        '    "${ANALYZE_CMD[@]}"',
        "fi",
        "WALL_ANALYZE=$(($(date +%s) - TS1))",
        'if [[ "$WRAPUP_DATASET" == "mc24_muon_eloss" ]]; then',
        '    publish_dir_atomic "$LOCAL_OUT_ANALYSIS/mc24_muon_eloss" "$ANALYSIS_DIR/mc24_muon_eloss"',
        "else",
        '    publish_dir_atomic "$LOCAL_OUT_ANALYSIS" "$ANALYSIS_DIR"',
        "fi",
        "",
        'LOCAL_SUMMARY_JSON=$(python3 - "$LOCAL_OUT_ANALYSIS" "$WRAPUP_DATASET" <<\'PY\'',
        "import sys",
        "from pathlib import Path",
        "d = Path(sys.argv[1])",
        "ds = sys.argv[2]",
        "if ds == 'mc24_muon_eloss':",
        "    p = d / 'mc24_muon_eloss' / 'stage16_dataset_summary.json'",
        "    if not (p.is_file() and p.stat().st_size > 0):",
        "        raise SystemExit(f'ERROR: Missing mc24_muon_eloss summary JSON at {p}')",
        "    print(p)",
        "    sys.exit(0)",
        "for p in (",
        "    d / 'stage16_matrix_summary.json',",
        "    d / ds / 'stage16_dataset_summary.json',",
        "    d / 'stage16_dataset_summary.json',",
        "):",
        "    if p.is_file() and p.stat().st_size > 0:",
        "        print(p)",
        "        sys.exit(0)",
        "cands = sorted(p for p in d.rglob('*summary*.json') if p.stat().st_size > 0)",
        "if not cands:",
        "    raise SystemExit(f'ERROR: No summary JSON produced in {d}')",
        "print(cands[0])",
        "PY",
        ")",
        "",
        "WALL_FIGURES=0",
        'if [[ "$SKIP_FIGURES" != "1" ]]; then',
        '    if [[ "$WRAPUP_DATASET" == "mc24_muon_eloss" ]]; then',
        "        FIGURES_CMD=(",
        '            python3 "$LOCAL_FIGURES_SCRIPT"',
        '            --dataset-json "$LOCAL_OUT_ANALYSIS/mc24_muon_eloss/stage16_dataset_summary.json"',
        '            --output-dir "$LOCAL_OUT_FIGURES"',
        "            --all-directions",
        "        )",
        "    else",
        '        if [[ "$(basename "$LOCAL_SUMMARY_JSON")" == "stage16_matrix_summary.json" ]]; then',
        '            FIGURES_INPUT_FLAG="--matrix-json"',
        "        else",
        '            FIGURES_INPUT_FLAG="--dataset-json"',
        "        fi",
        "        FIGURES_CMD=(",
        '            python3 "$LOCAL_FIGURES_SCRIPT"',
        '            "$FIGURES_INPUT_FLAG" "$LOCAL_SUMMARY_JSON"',
        '            --output-dir "$LOCAL_OUT_FIGURES"',
        "        )",
        "    fi",
        "    TS2=$(date +%s)",
        '    if [[ -x /usr/bin/time ]]; then',
        '        /usr/bin/time -v -o "$FIGURES_TIME_FILE" "${FIGURES_CMD[@]}"',
        "    else",
        '        "${FIGURES_CMD[@]}"',
        "    fi",
        "    WALL_FIGURES=$(($(date +%s) - TS2))",
        '    publish_dir_atomic "$LOCAL_OUT_FIGURES" "$FIGURES_DIR"',
        "fi",
        "",
        "WALL_TOTAL=$(($(date +%s) - T0))",
        'python3 - "$STATUS_JSON" "$WORKER_HOST" "$CPUS" "$WRAPUP_DATASET" "$WALL_STAGE" "$WALL_ANALYZE" "$WALL_FIGURES" "$WALL_TOTAL" "$STAGE_SIZE" "$ANALYZE_TIME_FILE" "$FIGURES_TIME_FILE" "$ANALYSIS_DIR" "$FIGURES_DIR" <<\'PY\'',
        "import datetime, json, os, re, sys",
        "from pathlib import Path",
        "out_s, host, cpus_s, ds, ws, wa, wf, wt, ssz, at_s, ft_s, ad_s, fd_s = sys.argv[1:]",
        "peak_rss_kb = 0",
        "for tp_s in (at_s, ft_s):",
        "    tp = Path(tp_s)",
        "    if tp.is_file():",
        '        m = re.search(r"Maximum resident set size \\(kbytes\\):\\s*(\\d+)", tp.read_text(errors="replace"))',
        "        if m:",
        "            peak_rss_kb = max(peak_rss_kb, int(m.group(1)))",
        "payload = {",
        '    "schema_version": 1,',
        '    "status": "ok",',
        '    "task": "stage16_matrix_wrapup",',
        '    "dataset": ds,',
        '    "completed_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),',
        '    "worker_host": host,',
        '    "cpus": int(cpus_s),',
        '    "local_stage_size": ssz,',
        '    "wall_seconds": {"stage": int(ws), "analyze": int(wa), "figures": int(wf), "total": int(wt)},',
        '    "peak_rss_kb": peak_rss_kb,',
        '    "analysis_dir": ad_s,',
        '    "figures_dir": fd_s,',
        "}",
        "out_p = Path(out_s)",
        "out_p.parent.mkdir(parents=True, exist_ok=True)",
        'tmp_p = out_p.with_name(f".{out_p.name}.tmp.{os.getpid()}")',
        'tmp_p.write_text(json.dumps(payload, indent=2) + "\\n", encoding="utf-8")',
        "os.replace(tmp_p, out_p)",
        "PY",
        'echo "[$(date -u +%FT%TZ)] Stage 16 matrix wrapup COMPLETE in ${WALL_TOTAL}s"',
        "",
    ]
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "HTCondor Submitter for Stage 16 Official MC Pipelines & 8-Core Wrapup "
            "(official_canary: 4 jobs, mc24_mu_refresh: 100 jobs, official_mc24_e: 130 jobs, "
            "official_mc22_e: 32 jobs, mc24_mu_merge_canary: 2 jobs, mc24_mu_merge: 100 jobs, "
            "wrapup: 1 x 8-core job)."
        )
    )
    parser.add_argument(
        "--batch",
        required=True,
        choices=[
            "official_canary",
            "mc24_mu_refresh",
            "official_mc24_e",
            "official_mc22_e",
            "mc24_mu_merge_canary",
            "mc24_mu_merge",
            "wrapup",
        ],
        help="Batch to prepare/submit.",
    )
    parser.add_argument(
        "--builds",
        default=None,
        help=(
            "Optional comma-separated build override. Defaults: 's16_unrot,s16_rot' for "
            "mc24_mu_refresh (and 100047 in official_canary); 'official_master,s16_unrot,s16_rot' "
            "for mc24_mu_merge; 5-build fixed+unmod set for mc24_mu_merge_canary."
        ),
    )
    parser.add_argument(
        "--mc22-rot-material-map",
        default="RotatedInput",
        help="Rotated material map arg for MC22 100020 (TI12MC03). Default: RotatedInput.",
    )
    parser.add_argument(
        "--mc22-unrot-material-map",
        default="UnrotatedInput",
        help="Unrotated material map arg for MC22 100020 (TI12MC03). Default: UnrotatedInput.",
    )
    parser.add_argument(
        "--mc22-use-complete-fasernu04",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Whether MC22 100020 (TI12MC03) uses complete FASERNU-04 material map profile (default: False).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Prepare frozen tasks, AFS-only .sub, and EOS manifest without submitting (default).",
    )
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Explicitly invoke condor_submit on selected lowest-load compatible EL9 bigbird schedd(s).",
    )
    parser.add_argument(
        "--retry-missing",
        "--resubmit-missing",
        dest="retry_missing",
        action="store_true",
        help="For worker batches: submit only incomplete or missing shards.",
    )
    parser.add_argument(
        "--retry-tag",
        default="",
        help="Optional suffix for --retry-missing batch directory & manifest (default: auto retry1, ...).",
    )
    parser.add_argument(
        "--retry-flavour",
        default="",
        help="Optional +JobFlavour override for --retry-missing (e.g. workday).",
    )
    parser.add_argument(
        "--n-schedds",
        type=int,
        default=0,
        help=(
            "Number of distinct EL9 bigbird schedds to spread across "
            "(default: 4 for mc24_mu_refresh/mc24_mu_merge/official_mc24_e, "
            "2 for official_mc22_e, 1 for canary/wrapup)."
        ),
    )
    parser.add_argument(
        "--schedd",
        default="",
        help="Optional manual single schedd override (bigbird20.cern.ch & bigbird21.cern.ch hard-rejected).",
    )
    parser.add_argument(
        "--exclude-schedd",
        action="append",
        default=[],
        help="Additional schedd to exclude (repeatable; bigbird20/21 are always hard-excluded).",
    )
    parser.add_argument("--results-root", type=Path, default=STAGE16_RESULTS_ROOT_DEFAULT)
    parser.add_argument("--afs-submit-root", type=Path, default=STAGE16_AFS_SUBMIT_ROOT_DEFAULT)
    parser.add_argument("--worker-src", type=Path, default=WORKER_SRC_DEFAULT)
    parser.add_argument("--reduce-bin", type=Path, default=REDUCE_BIN_DEFAULT)
    parser.add_argument("--base-calypso-run", type=Path, default=BASE_CALYPSO_RUN_DEFAULT)
    parser.add_argument("--tier3-calypso-run", type=Path, default=TIER3_CALYPSO_RUN)
    parser.add_argument(
        "--stage15-overlay-run",
        type=Path,
        default=None,
        help="Optional intermediate Stage 15 overlay run dir if exp_stage16_kf_fix chains over it.",
    )
    parser.add_argument("--overlay-run", type=Path, default=STAGE16_OVERLAY_RUN_DEFAULT)
    parser.add_argument(
        "--merge-overlay-run",
        type=Path,
        default=STAGE16_MERGE_OVERLAY_RUN_DEFAULT,
        help="Stage 16 MergeTracksAlg-fix overlay run dir for mc24_mu_merge/mc24_mu_merge_canary.",
    )
    parser.add_argument("--sim-root", type=Path, default=SIM_EOS_ROOT_DEFAULT)
    parser.add_argument("--n-subchunks", type=int, default=DEFAULT_SUBCHUNKS)
    parser.add_argument("--timeout-s", type=int, default=0)

    # Wrapup-specific options
    parser.add_argument(
        "--wrapup-dataset",
        default="all",
        choices=[
            "all",
            "private_muon",
            "mc24_muon",
            "mc24_muon_eloss",
            "private_electron",
            "official_mc24_electron",
            "official_mc22_100020_electron",
        ],
        help="Dataset flag passed to analysis/stage16_matrix_analyze.py in wrapup (default: all).",
    )
    parser.add_argument(
        "--wrapup-tag",
        default="",
        help=(
            "Optional tag isolating AFS wrapup_<tag>/, wrapup_status_<tag>.json, and "
            "condor_manifest_wrapup_<tag>.json when set."
        ),
    )
    parser.add_argument("--analyze-script", type=Path, default=ANALYZE_SCRIPT_DEFAULT)
    parser.add_argument("--figures-script", type=Path, default=FIGURES_SCRIPT_DEFAULT)
    parser.add_argument("--gun-mu-3st-dir", type=Path, default=None)
    parser.add_argument("--gun-mu-4st-dir", type=Path, default=None)
    parser.add_argument("--gun-e-3st-dir", type=Path, default=None)
    parser.add_argument("--gun-e-4st-canary-dir", type=Path, default=None)
    parser.add_argument(
        "--mc24-mu-frozen-dir",
        type=Path,
        default=STAGE15_MC24_FROZEN_SHARDS_DEFAULT,
    )
    parser.add_argument("--mc24-mu-refresh-dir", type=Path, default=None)
    parser.add_argument(
        "--mc24-mu-merge-dir",
        type=Path,
        default=None,
        help="MC24 muon merge shards directory (default: <results_root>/mc24_mu_merge/shards).",
    )
    parser.add_argument("--mc24-e-dir", type=Path, default=None)
    parser.add_argument("--mc22-e-dir", type=Path, default=None)
    parser.add_argument("--skip-figures", action="store_true")
    parser.add_argument(
        "--allow-unbuilt",
        action="store_true",
        help="Dry-run only: allow generating manifests before C++ reducer or analysis scripts exist.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.submit and args.dry_run:
        parser.error("Cannot pass both --submit and --dry-run")
    if args.submit and args.allow_unbuilt:
        parser.error("Cannot pass --allow-unbuilt with --submit; all assets must exist before submission")
    if args.schedd and is_hard_excluded_schedd(args.schedd):
        raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {args.schedd}")
    if args.batch == "wrapup" and args.retry_missing:
        parser.error("--retry-missing applies to worker batches, not wrapup")

    wrapup_tag = args.wrapup_tag.strip()
    if wrapup_tag and (
        not re.fullmatch(r"[A-Za-z0-9._-]+", wrapup_tag)
        or ".." in wrapup_tag
        or wrapup_tag == "."
    ):
        parser.error(
            f"Invalid --wrapup-tag {wrapup_tag!r}: must match ^[A-Za-z0-9._-]+$ without '..'"
        )

    if args.batch in ("mc24_mu_merge_canary", "mc24_mu_merge"):
        if args.builds is not None:
            merge_builds = parse_builds_csv(args.builds, allowed_builds=MERGE_VALID_BUILD_NAMES)
        elif args.batch == "mc24_mu_merge_canary":
            merge_builds = list(MERGE_CANARY_BUILDS)
        else:
            merge_builds = list(DEFAULT_MU_MERGE_BUILDS)
        mu_refresh_builds = list(DEFAULT_MU_REFRESH_BUILDS)
    else:
        mu_refresh_builds = (
            parse_builds_csv(args.builds)
            if args.builds is not None
            else list(DEFAULT_MU_REFRESH_BUILDS)
        )
        merge_builds = list(DEFAULT_MU_MERGE_BUILDS)

    results_root: Path = args.results_root
    afs_root: Path = args.afs_submit_root
    results_root.mkdir(parents=True, exist_ok=True)
    afs_root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Wrapup Batch (1 x 8-core SSD-staged LCG_107 job)
    # ------------------------------------------------------------------
    if args.batch == "wrapup":
        gun_mu_3st_dir = args.gun_mu_3st_dir or (results_root / "gun" / "gun_mu_3st" / "shards")
        gun_mu_4st_dir = args.gun_mu_4st_dir or (results_root / "gun" / "gun_mu_4st" / "shards")
        gun_e_3st_dir = args.gun_e_3st_dir or (results_root / "gun" / "gun_e_3st" / "shards")
        gun_e_4st_canary_dir = args.gun_e_4st_canary_dir or (results_root / "gun" / "gun_canary" / "shards")
        mc24_mu_frozen_dir = args.mc24_mu_frozen_dir
        mc24_mu_refresh_dir = args.mc24_mu_refresh_dir or (results_root / "mc24_mu_refresh" / "shards")
        mc24_mu_merge_dir = args.mc24_mu_merge_dir or (results_root / "mc24_mu_merge" / "shards")
        mc24_e_dir = args.mc24_e_dir or (results_root / "official_mc24_e" / "shards")
        mc22_e_dir = args.mc22_e_dir or (results_root / "official_mc22_e" / "shards")

        req_checks: list[tuple[str, Path, bool]] = [
            ("lcg_setup", Path(LCG_SETUP), False),
            ("analyze_script", args.analyze_script, False),
        ]
        if not args.skip_figures:
            req_checks.append(("figures_script", args.figures_script, False))
            req_checks.append(("faser_mpl_style_src", FASER_MPL_STYLE_SRC, True))
        missing = [
            f"{lbl}={p}"
            for lbl, p, is_d in req_checks
            if (not p.is_dir() if is_d else not p.is_file())
        ]
        if missing:
            if args.allow_unbuilt:
                print(f"[WARN] --allow-unbuilt dry-run: missing wrapup inputs: {missing}", file=sys.stderr)
            else:
                raise FileNotFoundError("Missing wrapup input(s): " + ", ".join(missing))

        wrapup_suffix = f"_s16_wrapup_{wrapup_tag}" if wrapup_tag else "_s16_wrapup"
        schedd_info = query_best_schedd(
            results_root,
            exclude_schedds=args.exclude_schedd,
            suffix=wrapup_suffix,
            requested_schedd=args.schedd,
        )
        schedd = schedd_info["schedd"]
        if is_hard_excluded_schedd(schedd):
            raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {schedd}")

        sub_dir = afs_root / (f"wrapup_{wrapup_tag}" if wrapup_tag else "wrapup")
        logs_dir = sub_dir / "logs"
        sub_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)

        wrapper = sub_dir / "run_wrapup.sh"
        wrapper_text = build_wrapup_shell_script(
            cpus=WRAPUP_CPUS,
            results_root=results_root,
            wrapup_dataset=args.wrapup_dataset,
            analyze_script=args.analyze_script,
            figures_script=args.figures_script,
            gun_mu_3st_dir=gun_mu_3st_dir,
            gun_mu_4st_dir=gun_mu_4st_dir,
            gun_e_3st_dir=gun_e_3st_dir,
            gun_e_4st_canary_dir=gun_e_4st_canary_dir,
            mc24_mu_frozen_dir=mc24_mu_frozen_dir,
            mc24_mu_refresh_dir=mc24_mu_refresh_dir,
            mc24_mu_merge_dir=mc24_mu_merge_dir,
            mc24_e_dir=mc24_e_dir,
            mc22_e_dir=mc22_e_dir,
            skip_figures=bool(args.skip_figures),
            wrapup_tag=wrapup_tag,
        )
        wrapper.write_text(wrapper_text, encoding="utf-8")
        wrapper.chmod(0o755)

        stage_label = f"Stage16_Matrix_Wrapup_{wrapup_tag}" if wrapup_tag else "Stage16_Matrix_Wrapup"
        sub_file = sub_dir / "stage16_matrix_wrapup.sub"
        sub_content = (
            f"universe = vanilla\n"
            f"initialdir = {sub_dir}\n"
            f"executable = {wrapper}\n"
            f"request_cpus = {WRAPUP_CPUS}\n"
            f"request_memory = {WRAPUP_MEMORY_MB}\n"
            f"request_disk = {WRAPUP_DISK_GB}GB\n"
            f'+WantOS = "el9"\n'
            f'+JobFlavour = "{WRAPUP_FLAVOUR}"\n'
            f'+GeoRotationStage = "{stage_label}"\n'
            f"getenv = False\n"
            f"should_transfer_files = NO\n"
            f'environment = "CCACHE_DISABLE=1 HOME={Path.home()}"\n'
            f"output = {logs_dir}/wrapup.$(Cluster).$(Process).out\n"
            f"error = {logs_dir}/wrapup.$(Cluster).$(Process).err\n"
            f"log = {logs_dir}/wrapup.events.log\n"
            f"queue 1\n"
        )
        if "/eos/" in sub_content:
            raise RuntimeError(
                f"Submit file {sub_file} contains an /eos/ path; violating AFS-only .sub guardrail!"
            )
        sub_file.write_text(sub_content, encoding="utf-8")

        cluster_id: int | None = None
        cluster_stdout: str | None = None
        if args.submit:
            cluster_stdout = subprocess.check_output(
                ["condor_submit", "-name", schedd, str(sub_file)],
                text=True,
            ).strip()
            for tok in cluster_stdout.split():
                if tok.endswith(".") and tok[:-1].isdigit():
                    cluster_id = int(tok[:-1])
                    break

        manifest: dict[str, Any] = {
            "schema_version": 1,
            "stage": "stage16_official",
            "batch": "wrapup",
            "wrapup_dataset": args.wrapup_dataset,
            "wrapup_tag": wrapup_tag,
            "mode": "submit" if args.submit else "dry_run",
            "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "query_timestamp_utc": schedd_info["query_timestamp_utc"],
            "results_root": str(results_root),
            "input_dirs": {
                "gun_mu_3st": str(gun_mu_3st_dir),
                "gun_mu_4st": str(gun_mu_4st_dir),
                "gun_e_3st": str(gun_e_3st_dir),
                "gun_e_4st_canary": str(gun_e_4st_canary_dir),
                "mc24_mu_frozen": str(mc24_mu_frozen_dir),
                "mc24_mu_refresh": str(mc24_mu_refresh_dir),
                "mc24_mu_merge": str(mc24_mu_merge_dir),
                "official_mc24_e": str(mc24_e_dir),
                "official_mc22_e": str(mc22_e_dir),
            },
            "afs_submit_dir": str(sub_dir),
            "afs_logs_dir": str(logs_dir),
            "wrapper_script": str(wrapper),
            "submit_file": str(sub_file),
            "submit_file_bytes": sub_file.stat().st_size,
            "cpus": WRAPUP_CPUS,
            "memory_mb": WRAPUP_MEMORY_MB,
            "disk_gb": WRAPUP_DISK_GB,
            "flavour": WRAPUP_FLAVOUR,
            "schedd": schedd,
            "schedd_selection_rationale": schedd_info["selection_rationale"],
            "hard_excluded_schedds": schedd_info["hard_excluded_schedds"],
            "user_excluded_schedds": schedd_info["user_excluded_schedds"],
            "candidate_schedds": schedd_info["candidate_schedds"],
            "submitted": bool(args.submit),
            "cluster_id": cluster_id,
            "cluster_stdout": cluster_stdout,
        }
        wrapup_manifest_name = (
            f"condor_manifest_wrapup_{wrapup_tag}.json"
            if wrapup_tag
            else "condor_manifest_wrapup.json"
        )
        atomic_write_json(results_root / wrapup_manifest_name, manifest)
        print(json.dumps(manifest, indent=2))
        return 0

    # ------------------------------------------------------------------
    # Worker Batches (4-core, 8000 MB, 24 GB)
    # ------------------------------------------------------------------
    flavour = WORKER_FLAVOUR
    is_merge_batch = args.batch in ("mc24_mu_merge_canary", "mc24_mu_merge")
    effective_overlay_run: Path = args.merge_overlay_run if is_merge_batch else args.overlay_run
    effective_unmod_overlay_run: Path | None = None

    if args.batch == "official_canary":
        batch_id = "S16-OFFICIAL-CANARY"
        default_n_schedds = 1
        builds_used = sorted(set(mu_refresh_builds) | set(ALL_THREE_BUILDS))
        btasks = build_official_canary_tasks(
            results_root=results_root,
            mu_refresh_builds=mu_refresh_builds,
            mc22_rot_material_map=args.mc22_rot_material_map,
            mc22_unrot_material_map=args.mc22_unrot_material_map,
            mc22_use_complete_fasernu04=bool(args.mc22_use_complete_fasernu04),
            base_calypso_run=args.base_calypso_run,
            tier3_calypso_run=args.tier3_calypso_run,
            stage15_overlay_run=args.stage15_overlay_run,
            overlay_run=args.overlay_run,
            reduce_bin=args.reduce_bin,
            sim_root=args.sim_root,
            n_subchunks=args.n_subchunks,
            timeout_s=args.timeout_s,
        )
    elif args.batch == "mc24_mu_refresh":
        batch_id = "S16-MC24-MU-REFRESH"
        default_n_schedds = 4
        builds_used = list(mu_refresh_builds)
        btasks = build_mc24_mu_refresh_tasks(
            results_root=results_root,
            builds=mu_refresh_builds,
            base_calypso_run=args.base_calypso_run,
            tier3_calypso_run=args.tier3_calypso_run,
            stage15_overlay_run=args.stage15_overlay_run,
            overlay_run=args.overlay_run,
            reduce_bin=args.reduce_bin,
            sim_root=args.sim_root,
            n_subchunks=args.n_subchunks,
            timeout_s=args.timeout_s,
        )
    elif args.batch == "mc24_mu_merge_canary":
        batch_id = "S16-MC24-MU-MERGE-CANARY"
        flavour = MERGE_WORKER_FLAVOUR
        default_n_schedds = 1
        builds_used = list(merge_builds)
        effective_unmod_overlay_run = args.overlay_run
        btasks = build_mc24_mu_merge_canary_tasks(
            results_root=results_root,
            builds=merge_builds,
            base_calypso_run=args.base_calypso_run,
            tier3_calypso_run=args.tier3_calypso_run,
            stage15_overlay_run=args.stage15_overlay_run,
            merge_overlay_run=args.merge_overlay_run,
            unmod_overlay_run=args.overlay_run,
            reduce_bin=args.reduce_bin,
            sim_root=args.sim_root,
            n_subchunks=args.n_subchunks,
            timeout_s=args.timeout_s,
        )
    elif args.batch == "mc24_mu_merge":
        batch_id = "S16-MC24-MU-MERGE"
        flavour = MERGE_WORKER_FLAVOUR
        default_n_schedds = 4
        builds_used = list(merge_builds)
        if any(b.endswith("_unmod_merge") for b in builds_used):
            effective_unmod_overlay_run = args.overlay_run
        btasks = build_mc24_mu_merge_tasks(
            results_root=results_root,
            builds=merge_builds,
            base_calypso_run=args.base_calypso_run,
            tier3_calypso_run=args.tier3_calypso_run,
            stage15_overlay_run=args.stage15_overlay_run,
            merge_overlay_run=args.merge_overlay_run,
            unmod_overlay_run=effective_unmod_overlay_run,
            reduce_bin=args.reduce_bin,
            sim_root=args.sim_root,
            n_subchunks=args.n_subchunks,
            timeout_s=args.timeout_s,
        )
    elif args.batch == "official_mc24_e":
        batch_id = "S16-OFFICIAL-MC24-E"
        default_n_schedds = 4
        builds_used = list(ALL_THREE_BUILDS)
        btasks = build_official_mc24_e_tasks(
            results_root=results_root,
            builds=ALL_THREE_BUILDS,
            base_calypso_run=args.base_calypso_run,
            tier3_calypso_run=args.tier3_calypso_run,
            stage15_overlay_run=args.stage15_overlay_run,
            overlay_run=args.overlay_run,
            reduce_bin=args.reduce_bin,
            sim_root=args.sim_root,
            n_subchunks=args.n_subchunks,
            timeout_s=args.timeout_s,
        )
    else:
        batch_id = "S16-OFFICIAL-MC22-E"
        default_n_schedds = 2
        builds_used = list(ALL_THREE_BUILDS)
        btasks = build_official_mc22_e_tasks(
            results_root=results_root,
            builds=ALL_THREE_BUILDS,
            rot_material_map=args.mc22_rot_material_map,
            unrot_material_map=args.mc22_unrot_material_map,
            use_complete_fasernu04=bool(args.mc22_use_complete_fasernu04),
            base_calypso_run=args.base_calypso_run,
            tier3_calypso_run=args.tier3_calypso_run,
            stage15_overlay_run=args.stage15_overlay_run,
            overlay_run=args.overlay_run,
            reduce_bin=args.reduce_bin,
            sim_root=args.sim_root,
            n_subchunks=args.n_subchunks,
            timeout_s=args.timeout_s,
        )

    assets = freeze_worker_assets(
        results_root,
        builds_used=builds_used,
        base_calypso_run=args.base_calypso_run,
        tier3_calypso_run=args.tier3_calypso_run,
        stage15_overlay_run=args.stage15_overlay_run,
        overlay_run=effective_overlay_run,
        reduce_bin_src=args.reduce_bin,
        allow_unbuilt=bool(args.allow_unbuilt),
        is_merge_batch=is_merge_batch,
        unmod_overlay_run=effective_unmod_overlay_run,
    )
    for t in btasks:
        t["reduce_bin"] = str(assets["reduce_bin"])

    retry_tag = args.retry_tag.strip()
    if args.retry_missing and not retry_tag:
        idx_r = 1
        while (results_root / f"condor_manifest_{args.batch}_retry{idx_r}.json").exists():
            idx_r += 1
        retry_tag = f"retry{idx_r}"

    eos_orig_tasks_json = results_root / "batches" / args.batch / "tasks.json"
    if args.retry_missing:
        base_tasks = (
            json.loads(eos_orig_tasks_json.read_text(encoding="utf-8"))
            if eos_orig_tasks_json.is_file()
            else btasks
        )
        missing_tasks: list[dict[str, Any]] = []
        for t in base_tasks:
            if not task_complete(t):
                updated = dict(t)
                updated["reduce_bin"] = str(assets["reduce_bin"])
                updated["base_calypso_run"] = str(args.base_calypso_run)
                updated["tier3_calypso_run"] = str(args.tier3_calypso_run)
                updated["stage15_overlay_run"] = (
                    str(args.stage15_overlay_run) if args.stage15_overlay_run else ""
                )
                updated["overlay_run"] = str(effective_overlay_run)
                if effective_unmod_overlay_run is not None:
                    updated["unmod_overlay_run"] = str(effective_unmod_overlay_run)
                if args.timeout_s > 0:
                    updated["timeout_s"] = int(args.timeout_s)
                missing_tasks.append(updated)
        btasks = missing_tasks
        bname_eff = f"{args.batch}_{retry_tag}"
        if args.retry_flavour:
            flavour = args.retry_flavour
    else:
        bname_eff = args.batch

    # Multi-schedd selection across lowest-load healthy EL9 bigbird schedds (bigbird20/21 excluded)
    req_n_schedds = args.n_schedds if args.n_schedds > 0 else default_n_schedds
    if btasks:
        req_n_schedds = min(req_n_schedds, len(btasks))
    else:
        req_n_schedds = 1

    query_suffix = f"_s16_{bname_eff}"
    if args.schedd:
        schedd_info = query_best_schedd(
            results_root,
            exclude_schedds=args.exclude_schedd,
            suffix=query_suffix,
            requested_schedd=args.schedd,
        )
        selected_schedds = [schedd_info["schedd"]]
        query_ts = schedd_info["query_timestamp_utc"]
        hard_excluded = schedd_info["hard_excluded_schedds"]
        user_excluded = schedd_info["user_excluded_schedds"]
        candidate_schedds = schedd_info["candidate_schedds"]
        failed_probes = schedd_info["failed_probes"]
        schedd_load_file = schedd_info["schedd_load_file"]
        schedd_queue_totals: Any = {selected_schedds[0]: schedd_info["schedd_queue_totals"]}
    elif req_n_schedds > 1:
        top_info = query_top_n_schedds(
            results_root,
            n=req_n_schedds,
            exclude_schedds=args.exclude_schedd,
            suffix=query_suffix,
        )
        selected_schedds = list(top_info["schedds"])
        query_ts = top_info["query_timestamp_utc"]
        hard_excluded = top_info["hard_excluded_schedds"]
        user_excluded = top_info["user_excluded_schedds"]
        candidate_schedds = top_info["candidate_schedds"]
        failed_probes = top_info["failed_probes"]
        schedd_load_file = top_info["schedd_load_file"]
        schedd_queue_totals = top_info["schedd_queue_totals"]
    else:
        schedd_info = query_best_schedd(
            results_root,
            exclude_schedds=args.exclude_schedd,
            suffix=query_suffix,
        )
        selected_schedds = [schedd_info["schedd"]]
        query_ts = schedd_info["query_timestamp_utc"]
        hard_excluded = schedd_info["hard_excluded_schedds"]
        user_excluded = schedd_info["user_excluded_schedds"]
        candidate_schedds = schedd_info["candidate_schedds"]
        failed_probes = schedd_info["failed_probes"]
        schedd_load_file = schedd_info["schedd_load_file"]
        schedd_queue_totals = {selected_schedds[0]: schedd_info["schedd_queue_totals"]}

    for s in selected_schedds:
        if is_hard_excluded_schedd(s):
            raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {s}")

    eos_batch_dir = results_root / "batches" / bname_eff
    eos_batch_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(eos_batch_dir / "tasks.json", btasks)

    slice_records: list[dict[str, Any]] = []
    if btasks:
        partitions = partition_tasks_across_schedds(btasks, selected_schedds)
        for s_idx, (schedd_name, part_tasks) in enumerate(partitions):
            slice_name = bname_eff if len(partitions) == 1 else f"{bname_eff}_s{s_idx}"
            rec = write_and_submit_worker_slice(
                batch_id=batch_id,
                slice_name=slice_name,
                worker_src=args.worker_src,
                tasks=part_tasks,
                eos_batch_dir=eos_batch_dir,
                afs_batch_dir=afs_root / slice_name,
                flavour=flavour,
                cpus=WORKER_CPUS,
                memory_mb=WORKER_MEMORY_MB,
                disk_gb=WORKER_DISK_GB,
                schedd=schedd_name,
                do_submit=bool(args.submit),
            )
            slice_records.append(rec)
    else:
        print(f"[INFO] Batch {batch_id} ({args.batch}): 0 missing shards; skipping.", file=sys.stderr)

    manifest = {
        "schema_version": 1,
        "stage": "stage16_official",
        "batch": args.batch,
        "batch_id": batch_id,
        "mode": (
            ("retry_submit" if args.submit else "retry_dry_run")
            if args.retry_missing
            else ("submit" if args.submit else "dry_run")
        ),
        "builds": builds_used,
        "retry_missing": bool(args.retry_missing),
        "retry_tag": retry_tag if args.retry_missing else "",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "query_timestamp_utc": query_ts,
        "base_calypso_run": str(args.base_calypso_run),
        "base_calypso_git_sha": BASE_CALYPSO_GIT_SHA,
        "tier3_calypso_run": str(args.tier3_calypso_run),
        "stage15_overlay_run": str(args.stage15_overlay_run) if args.stage15_overlay_run else "",
        "overlay_run": str(effective_overlay_run),
        "unmod_overlay_run": str(effective_unmod_overlay_run) if effective_unmod_overlay_run else "",
        "results_root": str(results_root),
        "afs_submit_root": str(afs_root),
        "frozen_assets": {k: str(v) for k, v in assets.items()},
        "schedds": selected_schedds,
        "hard_excluded_schedds": hard_excluded,
        "user_excluded_schedds": user_excluded,
        "candidate_schedds": candidate_schedds,
        "failed_schedd_probes": failed_probes,
        "schedd_load_file": schedd_load_file,
        "schedd_queue_totals": schedd_queue_totals,
        "total_jobs": sum(r["n_jobs"] for r in slice_records),
        "total_events": sum(r["total_events"] for r in slice_records),
        "batches": slice_records,
    }
    manifest_name = (
        f"condor_manifest_{args.batch}_{retry_tag}.json"
        if args.retry_missing
        else f"condor_manifest_{args.batch}.json"
    )
    atomic_write_json(results_root / manifest_name, manifest)
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
