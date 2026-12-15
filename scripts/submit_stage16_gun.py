#!/usr/bin/env python3
"""HTCondor Submitter for Stage 16 Private Multi-Species Gun Matrix.

Batches (`#547` §4, tuned per live canary timing `#608`):
  - `gun_canary` (`5` jobs, `3,700` evts, `+JobFlavour = "workday"`):
      1 x 3st mu+ (100 GeV, 4x200=800) + 1 x 4st mu- (25 GeV, 4x200=800)
    + 1 x 3st e+  (100 GeV, 4x200=800)
    + 2 x 4st e Pb-absorption canary (e- & e+, {10, 100, 1000, 3500} GeV -> [300, 200, 100, 50] = 650/job -> 1,300 total)
  - `gun_mu_3st` (`160` jobs, `392,000` evts, `+JobFlavour = "longlunch"`):
      {10..2000} GeV  :  5 jobs/(E,q) x (4x700 = 2,800) = 120 jobs (28,000 evts/E)
      {3500, 5000} GeV: 10 jobs/(E,q) x (4x350 = 1,400) =  40 jobs (28,000 evts/E)
      (rot + unrot + official_master)
  - `gun_mu_4st` (`172` jobs, `434,000` evts, `+JobFlavour = "workday"`, NO official_master):
      {10, 15, 25} GeV:  7 jobs/(E,q) x (4x750 = 3,000) =  42 jobs (42,000 evts/E)
      {40..2000} GeV  :  5 jobs/(E,q) x (4x700 = 2,800) =  90 jobs (28,000 evts/E)
      {3500, 5000} GeV: 10 jobs/(E,q) x (4x350 = 1,400) =  40 jobs (28,000 evts/E)
  - `gun_e_3st` (`364` jobs, `392,000` evts, `+JobFlavour = "workday"`):
      {10..300} GeV         : 10 jobs/(E,q) x (4x350 = 1,400) = 160 jobs (28,000 evts/E)
      {500..1500} GeV       : 14 jobs/(E,q) x (4x250 = 1,000) =  84 jobs (28,000 evts/E)
      {2000, 3500, 5000} GeV: 20 jobs/(E,q) x (4x175 =   700) = 120 jobs (28,000 evts/E)
      (rot + unrot + official_master)

Strict Guardrails (AGENTS.md & Stage 15/16):
  - Disjoint Stage 16 seeds (`1600001 + global_sub_idx * 1009`) and run numbers
    (`1600000 + global_sub_idx`) with strictly disjoint index blocks across all 4 batches.
  - Multi-schedd round-robin spreading across top N (default 4; configurable 4..6)
    healthy idle EL9 `bigbird` schedds, HARD-EXCLUDING `bigbird20.cern.ch` AND `bigbird21.cern.ch`.
  - AFS-only `.sub` (`0` `/eos/` paths asserted), `should_transfer_files = NO`, `getenv = False`,
    `RequestCpus = 4`, `RequestMemory = 8000`, `RequestDisk = 24GB`, batch-tuned `+JobFlavour`
    (`longlunch` for `gun_mu_3st`; `workday` for `gun_canary`, `gun_mu_4st`, `gun_e_3st`).
  - Dry-run is default; explicit `--submit` is required to invoke `condor_submit`.
"""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs.stage16_gun_runner import (  # noqa: E402
    DEFAULT_RADIUS_MM,
    DEFAULT_THETA_HALF_RAD,
    STAGE16_RUN_BASE,
    STAGE16_SEED_BASE,
    STAGE16_SEED_STRIDE,
    compute_subchunk_run_number,
    compute_subchunk_seed,
    pdg_to_charge,
    pdg_to_species,
)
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

# Explicit Stage 16 hard-exclusion assertion
STAGE16_HARD_EXCLUDED_SCHEDDS: frozenset[str] = STAGE15_HARD_EXCLUDED_SCHEDDS
assert "bigbird20.cern.ch" in STAGE16_HARD_EXCLUDED_SCHEDDS, "bigbird20.cern.ch must be hard-excluded"
assert "bigbird21.cern.ch" in STAGE16_HARD_EXCLUDED_SCHEDDS, "bigbird21.cern.ch must be hard-excluded"

# Frozen Stage 16 Matrix Roots & Build Defaults
STAGE16_MATRIX_RESULTS_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage16_matrix"
)
STAGE16_MATRIX_AFS_ROOT = Path.home() / "condor" / "geoRotation_test" / "stage16_matrix"

GUN_RESULTS_ROOT_DEFAULT = STAGE16_MATRIX_RESULTS_ROOT / "gun"
GUN_AFS_SUBMIT_ROOT_DEFAULT = STAGE16_MATRIX_AFS_ROOT / "gun"

BASE_CALYPSO_RUN_DEFAULT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/base_9efc808c/run"
)
CALYPSO_OVERLAY_RUN_DEFAULT = STAGE16_MATRIX_RESULTS_ROOT / "builds" / "exp_stage16_kf_fix" / "run"
CALYPSO_STAGE16_GIT_SHA = "17d5d485789c67ff384141cfd1882231fce3e28f+stage16_kf_fix"
BASE_CALYPSO_GIT_SHA = "9efc808c"
LCG_SETUP = "/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh"

WORKER_SRC_DEFAULT = REPO_ROOT / "scripts" / "stage16_gun_worker.sh"
GUN_RUNNER_SRC_DEFAULT = REPO_ROOT / "configs" / "stage16_gun_runner.py"
REDUCE_BIN_DEFAULT = STAGE16_MATRIX_RESULTS_ROOT / "bin" / "stage16_gun_reduce"

# Uniform 4-core worker sizing (`#547` §4 + canary walltime tuning `#608`)
WORKER_CPUS = 4
WORKER_MEMORY_MB = 8000
WORKER_DISK_GB = 24
WORKER_FLAVOUR = "longlunch"
BATCH_DEFAULT_FLAVOUR: dict[str, str] = {
    "gun_canary": "workday",
    "gun_mu_3st": "longlunch",
    "gun_mu_4st": "workday",
    "gun_e_3st": "workday",
}
N_SUBCHUNKS = 4
DEFAULT_PROD_N_SCHEDDS = 4

# Canonical arms per scan mode (NO master_4st!)
ARMS_3ST: tuple[str, ...] = (
    "rot_3st_fwd",
    "rot_3st_bwd",
    "unrot_3st_fwd",
    "unrot_3st_bwd",
    "master_3st_fwd",
    "master_3st_bwd",
)
ARMS_4ST: tuple[str, ...] = (
    "rot_4st_fwd",
    "rot_4st_bwd",
    "unrot_4st_fwd",
    "unrot_4st_bwd",
)

# Frozen 14-point momentum grid [GeV]
ENERGIES_STAGE16_GEV: tuple[float, ...] = (
    10.0,
    15.0,
    25.0,
    40.0,
    60.0,
    100.0,
    150.0,
    300.0,
    500.0,
    1000.0,
    1500.0,
    2000.0,
    3500.0,
    5000.0,
)
MU_3ST_HIGH_P_GEV: frozenset[int] = frozenset({3500, 5000})
MU_4ST_LOW_P_GEV: frozenset[int] = frozenset({10, 15, 25})
MU_4ST_HIGH_P_GEV: frozenset[int] = frozenset({3500, 5000})
E_3ST_MID_P_GEV: frozenset[int] = frozenset({500, 1000, 1500})
E_3ST_HIGH_P_GEV: frozenset[int] = frozenset({2000, 3500, 5000})
PB_CANARY_SPECS: tuple[tuple[float, int], ...] = (
    (10.0, 300),
    (100.0, 200),
    (1000.0, 100),
    (3500.0, 50),
)
PB_CANARY_ENERGIES_GEV: tuple[float, ...] = tuple(e for e, _ in PB_CANARY_SPECS)

MUON_PDG_SPECS: tuple[tuple[int, str], ...] = ((-13, "mup"), (13, "mum"))
ELECTRON_PDG_SPECS: tuple[tuple[int, str], ...] = ((-11, "ep"), (11, "em"))

# Disjoint global subchunk index blocks across ALL 4 Stage 16 gun batches:
#   gun_canary : 0    .. 19   (  5 jobs x 4 subchunks =    20)
#   gun_mu_3st : 1000 .. 1639 (160 jobs x 4 subchunks =   640)
#   gun_mu_4st : 3000 .. 3687 (172 jobs x 4 subchunks =   688)
#   gun_e_3st  : 5000 .. 6455 (364 jobs x 4 subchunks = 1,456)
GLOBAL_SUB_BASE_CANARY = 0
GLOBAL_SUB_BASE_MU_3ST = 1000
GLOBAL_SUB_BASE_MU_4ST = 3000
GLOBAL_SUB_BASE_E_3ST = 5000

VALID_BATCHES: tuple[str, ...] = ("gun_canary", "gun_mu_3st", "gun_mu_4st", "gun_e_3st")


def _energy_tag(p_gev: float) -> str:
    return f"{int(p_gev)}GeV" if float(p_gev).is_integer() else f"{p_gev:g}GeV"


def _make_gun_task(
    *,
    batch_id: str,
    batch_name: str,
    task_id: str,
    scan_mode: str,
    pdg: int,
    subchunk_specs: Sequence[tuple[float, int]],
    global_sub_start: int,
    shards_dir: Path,
    gun_runner_py: Path,
    base_calypso_run: Path,
    tier3_calypso_run: Path,
    calypso_overlay_run: Path,
    reduce_bin: Path,
    timeout_s: int = 0,
) -> dict[str, Any]:
    if scan_mode not in ("3st", "4st"):
        raise ValueError(f"Unsupported scan_mode={scan_mode!r}")
    if len(subchunk_specs) != N_SUBCHUNKS:
        raise ValueError(f"Expected {N_SUBCHUNKS} subchunks, got {len(subchunk_specs)}")

    out_dir = shards_dir / task_id
    arms = list(ARMS_3ST if scan_mode == "3st" else ARMS_4ST)
    run_master = scan_mode == "3st"

    subchunks: list[dict[str, Any]] = []
    for c, (p_gev, c_nev) in enumerate(subchunk_specs):
        g_idx = int(global_sub_start) + c
        subchunks.append(
            {
                "subchunk_idx": c,
                "global_sub_idx": g_idx,
                "beam_p_GeV": float(p_gev),
                "pdg": int(pdg),
                "n_events": int(c_nev),
                "seed": compute_subchunk_seed(g_idx),
                "run_number": compute_subchunk_run_number(g_idx),
            }
        )

    total_events = sum(sc["n_events"] for sc in subchunks)
    unique_energies = sorted({sc["beam_p_GeV"] for sc in subchunks})
    return {
        "batch_id": batch_id,
        "batch_name": batch_name,
        "task_id": task_id,
        "shard_id": task_id,
        "scan_mode": scan_mode,
        "species": pdg_to_species(pdg),
        "pdg": int(pdg),
        "charge_true": pdg_to_charge(pdg),
        "beam_p_GeV": unique_energies[0] if len(unique_energies) == 1 else None,
        "beam_p_grid_GeV": unique_energies,
        "n_events": int(total_events),
        "events": int(total_events),
        "n_subchunks": len(subchunks),
        "cpus": WORKER_CPUS,
        "arms": arms,
        "run_official_master": run_master,
        "radius_mm": DEFAULT_RADIUS_MM,
        "theta_half_rad": DEFAULT_THETA_HALF_RAD,
        "subchunks": subchunks,
        "output_dir": str(out_dir),
        "expected_outputs": [
            str(out_dir / "summary.json"),
            str(out_dir / "gun_compact.root"),
        ],
        "gun_runner_py": str(gun_runner_py),
        "base_calypso_run": str(base_calypso_run),
        "master_git_sha": BASE_CALYPSO_GIT_SHA,
        "tier3_calypso_run": str(tier3_calypso_run),
        "calypso_overlay_run": str(calypso_overlay_run),
        "calypso_git_sha": CALYPSO_STAGE16_GIT_SHA,
        "asetup_faser": str(CALYPSO_ASETUP_FASER),
        "reduce_bin": str(reduce_bin),
        "lcg_setup": LCG_SETUP,
        "timeout_s": int(timeout_s),
    }


def assert_unique_gun_tasks(tasks: Sequence[dict[str, Any]]) -> None:
    """Fail-fast invariant check: unique task_ids, output_dirs, global_sub_idx, seeds, and runs."""
    seen_ids: set[str] = set()
    seen_out: set[str] = set()
    seen_gidx: set[int] = set()
    seen_seeds: set[int] = set()
    seen_runs: set[int] = set()

    for t in tasks:
        tid = str(t["task_id"])
        od = str(t["output_dir"])
        if tid in seen_ids:
            raise AssertionError(f"Duplicate task_id: {tid}")
        if od in seen_out:
            raise AssertionError(f"Duplicate output_dir: {od}")
        seen_ids.add(tid)
        seen_out.add(od)

        if t["scan_mode"] == "4st" and (
            t["run_official_master"] or any(a.startswith("master_") for a in t["arms"])
        ):
            raise AssertionError(f"4st task {tid} illegally enables official_master!")

        for sc in t["subchunks"]:
            gidx = int(sc["global_sub_idx"])
            seed = int(sc["seed"])
            run_nr = int(sc["run_number"])
            if gidx in seen_gidx:
                raise AssertionError(f"Duplicate global_sub_idx={gidx} in {tid}")
            if seed in seen_seeds:
                raise AssertionError(f"Duplicate RNG seed={seed} in {tid}")
            if run_nr in seen_runs:
                raise AssertionError(f"Duplicate run_number={run_nr} in {tid}")
            if seed != STAGE16_SEED_BASE + gidx * STAGE16_SEED_STRIDE:
                raise AssertionError(f"Seed formula mismatch in {tid}: {seed} vs gidx={gidx}")
            if run_nr != STAGE16_RUN_BASE + gidx:
                raise AssertionError(f"Run number formula mismatch in {tid}: {run_nr} vs gidx={gidx}")
            seen_gidx.add(gidx)
            seen_seeds.add(seed)
            seen_runs.add(run_nr)


def build_gun_canary_tasks(
    *,
    results_root: Path,
    gun_runner_py: Path = GUN_RUNNER_SRC_DEFAULT,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    calypso_overlay_run: Path = CALYPSO_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build `gun_canary`: 5 jobs = 3,700 evts (3ST mu, 4ST mu, 3ST e + 2 x 4ST e Pb canary)."""
    shards_dir = results_root / "gun_canary" / "shards"
    specs = [
        ("s16_canary_3st_mu_100GeV_mup", "3st", -13, [(100.0, 200)] * 4),
        ("s16_canary_4st_mu_25GeV_mum", "4st", 13, [(25.0, 200)] * 4),
        ("s16_canary_3st_e_100GeV_ep", "3st", -11, [(100.0, 200)] * 4),
        ("s16_canary_4st_e_pb_em", "4st", 11, list(PB_CANARY_SPECS)),
        ("s16_canary_4st_e_pb_ep", "4st", -11, list(PB_CANARY_SPECS)),
    ]
    tasks: list[dict[str, Any]] = []
    cursor = GLOBAL_SUB_BASE_CANARY
    for tid, mode, pdg, sub_specs in specs:
        tasks.append(
            _make_gun_task(
                batch_id="S16-GUN-CANARY",
                batch_name="gun_canary",
                task_id=tid,
                scan_mode=mode,
                pdg=pdg,
                subchunk_specs=sub_specs,
                global_sub_start=cursor,
                shards_dir=shards_dir,
                gun_runner_py=gun_runner_py,
                base_calypso_run=base_calypso_run,
                tier3_calypso_run=tier3_calypso_run,
                calypso_overlay_run=calypso_overlay_run,
                reduce_bin=reduce_bin,
                timeout_s=timeout_s,
            )
        )
        cursor += N_SUBCHUNKS
    assert_unique_gun_tasks(tasks)
    return tasks


def build_gun_mu_3st_tasks(
    *,
    results_root: Path,
    gun_runner_py: Path = GUN_RUNNER_SRC_DEFAULT,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    calypso_overlay_run: Path = CALYPSO_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build `gun_mu_3st`: 160 jobs = 392,000 evts (rot + unrot + official_master).

    Packing per (E, q):
      - {10..2000} GeV  :  5 jobs x (4 x 700 = 2,800) = 14,000 evts/(E,q) -> 28,000 evts/E
      - {3500, 5000} GeV: 10 jobs x (4 x 350 = 1,400) = 14,000 evts/(E,q) -> 28,000 evts/E
    """
    shards_dir = results_root / "gun_mu_3st" / "shards"
    packing: list[tuple[float, int, int]] = []
    for p_gev in ENERGIES_STAGE16_GEV:
        e_int = int(round(p_gev))
        if e_int in MU_3ST_HIGH_P_GEV:
            packing.append((p_gev, 10, 350))
        else:
            packing.append((p_gev, 5, 700))

    max_jobs = max(nj for _, nj, _ in packing)
    tasks: list[dict[str, Any]] = []
    cursor = GLOBAL_SUB_BASE_MU_3ST
    # Interleave by shard_idx -> energy -> pdg for balanced round-robin schedd spreading
    for shard_idx in range(max_jobs):
        for p_gev, n_jobs, ev_per_sub in packing:
            if shard_idx >= n_jobs:
                continue
            ptag = _energy_tag(p_gev)
            for pdg, qtag in MUON_PDG_SPECS:
                tid = f"s16_3st_mu_{ptag}_{qtag}_j{shard_idx:02d}"
                tasks.append(
                    _make_gun_task(
                        batch_id="S16-GUN-MU-3ST",
                        batch_name="gun_mu_3st",
                        task_id=tid,
                        scan_mode="3st",
                        pdg=pdg,
                        subchunk_specs=[(p_gev, ev_per_sub)] * N_SUBCHUNKS,
                        global_sub_start=cursor,
                        shards_dir=shards_dir,
                        gun_runner_py=gun_runner_py,
                        base_calypso_run=base_calypso_run,
                        tier3_calypso_run=tier3_calypso_run,
                        calypso_overlay_run=calypso_overlay_run,
                        reduce_bin=reduce_bin,
                        timeout_s=timeout_s,
                    )
                )
                cursor += N_SUBCHUNKS
    assert_unique_gun_tasks(tasks)
    return tasks


def build_gun_mu_4st_tasks(
    *,
    results_root: Path,
    gun_runner_py: Path = GUN_RUNNER_SRC_DEFAULT,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    calypso_overlay_run: Path = CALYPSO_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build `gun_mu_4st`: 172 jobs = 434,000 evts (NO official_master).

    Packing per (E, q):
      - {10, 15, 25} GeV:  7 jobs x (4 x 750) = 21,000 evts/(E,q) -> 42,000 evts/E
      - {40..2000} GeV  :  5 jobs x (4 x 700) = 14,000 evts/(E,q) -> 28,000 evts/E
      - {3500, 5000} GeV: 10 jobs x (4 x 350) = 14,000 evts/(E,q) -> 28,000 evts/E
    """
    shards_dir = results_root / "gun_mu_4st" / "shards"
    packing: list[tuple[float, int, int]] = []
    for p_gev in ENERGIES_STAGE16_GEV:
        e_int = int(round(p_gev))
        if e_int in MU_4ST_LOW_P_GEV:
            packing.append((p_gev, 7, 750))
        elif e_int in MU_4ST_HIGH_P_GEV:
            packing.append((p_gev, 10, 350))
        else:
            packing.append((p_gev, 5, 700))

    max_jobs = max(nj for _, nj, _ in packing)
    tasks: list[dict[str, Any]] = []
    cursor = GLOBAL_SUB_BASE_MU_4ST
    for shard_idx in range(max_jobs):
        for p_gev, n_jobs, ev_per_sub in packing:
            if shard_idx >= n_jobs:
                continue
            ptag = _energy_tag(p_gev)
            for pdg, qtag in MUON_PDG_SPECS:
                tid = f"s16_4st_mu_{ptag}_{qtag}_j{shard_idx:02d}"
                tasks.append(
                    _make_gun_task(
                        batch_id="S16-GUN-MU-4ST",
                        batch_name="gun_mu_4st",
                        task_id=tid,
                        scan_mode="4st",
                        pdg=pdg,
                        subchunk_specs=[(p_gev, ev_per_sub)] * N_SUBCHUNKS,
                        global_sub_start=cursor,
                        shards_dir=shards_dir,
                        gun_runner_py=gun_runner_py,
                        base_calypso_run=base_calypso_run,
                        tier3_calypso_run=tier3_calypso_run,
                        calypso_overlay_run=calypso_overlay_run,
                        reduce_bin=reduce_bin,
                        timeout_s=timeout_s,
                    )
                )
                cursor += N_SUBCHUNKS
    assert_unique_gun_tasks(tasks)
    return tasks


def build_gun_e_3st_tasks(
    *,
    results_root: Path,
    gun_runner_py: Path = GUN_RUNNER_SRC_DEFAULT,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    calypso_overlay_run: Path = CALYPSO_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build `gun_e_3st`: 364 jobs = 392,000 evts (rot + unrot + official_master).

    Packing per (E, q):
      - {10..300} GeV         : 10 jobs x (4 x 350 = 1,400) = 14,000 evts/(E,q) -> 28,000 evts/E
      - {500..1500} GeV       : 14 jobs x (4 x 250 = 1,000) = 14,000 evts/(E,q) -> 28,000 evts/E
      - {2000, 3500, 5000} GeV: 20 jobs x (4 x 175 =   700) = 14,000 evts/(E,q) -> 28,000 evts/E
    """
    shards_dir = results_root / "gun_e_3st" / "shards"
    packing: list[tuple[float, int, int]] = []
    for p_gev in ENERGIES_STAGE16_GEV:
        e_int = int(round(p_gev))
        if e_int in E_3ST_HIGH_P_GEV:
            packing.append((p_gev, 20, 175))
        elif e_int in E_3ST_MID_P_GEV:
            packing.append((p_gev, 14, 250))
        else:
            packing.append((p_gev, 10, 350))

    max_jobs = max(nj for _, nj, _ in packing)
    tasks: list[dict[str, Any]] = []
    cursor = GLOBAL_SUB_BASE_E_3ST
    for shard_idx in range(max_jobs):
        for p_gev, n_jobs, ev_per_sub in packing:
            if shard_idx >= n_jobs:
                continue
            ptag = _energy_tag(p_gev)
            for pdg, qtag in ELECTRON_PDG_SPECS:
                tid = f"s16_3st_e_{ptag}_{qtag}_j{shard_idx:02d}"
                tasks.append(
                    _make_gun_task(
                        batch_id="S16-GUN-E-3ST",
                        batch_name="gun_e_3st",
                        task_id=tid,
                        scan_mode="3st",
                        pdg=pdg,
                        subchunk_specs=[(p_gev, ev_per_sub)] * N_SUBCHUNKS,
                        global_sub_start=cursor,
                        shards_dir=shards_dir,
                        gun_runner_py=gun_runner_py,
                        base_calypso_run=base_calypso_run,
                        tier3_calypso_run=tier3_calypso_run,
                        calypso_overlay_run=calypso_overlay_run,
                        reduce_bin=reduce_bin,
                        timeout_s=timeout_s,
                    )
                )
                cursor += N_SUBCHUNKS
    assert_unique_gun_tasks(tasks)
    return tasks


def build_batch_tasks(batch: str, **kwargs: Any) -> tuple[str, int, list[dict[str, Any]]]:
    """Return `(batch_id, default_n_schedds, tasks)` for one Stage 16 gun batch."""
    if batch == "gun_canary":
        return "S16-GUN-CANARY", 1, build_gun_canary_tasks(**kwargs)
    if batch == "gun_mu_3st":
        return "S16-GUN-MU-3ST", DEFAULT_PROD_N_SCHEDDS, build_gun_mu_3st_tasks(**kwargs)
    if batch == "gun_mu_4st":
        return "S16-GUN-MU-4ST", DEFAULT_PROD_N_SCHEDDS, build_gun_mu_4st_tasks(**kwargs)
    if batch == "gun_e_3st":
        return "S16-GUN-E-3ST", DEFAULT_PROD_N_SCHEDDS, build_gun_e_3st_tasks(**kwargs)
    raise ValueError(f"Unsupported batch={batch!r}; expected one of {VALID_BATCHES}")


def task_complete(task: dict[str, Any]) -> bool:
    """Return True iff summary.json has status=='ok', matching n_events, and non-empty outputs."""
    out_dir = Path(task["output_dir"])
    s_p = out_dir / "summary.json"
    if not (s_p.is_file() and s_p.stat().st_size > 0):
        return False
    try:
        s = json.loads(s_p.read_text(encoding="utf-8"))
        if s.get("status") != "ok":
            return False
        if int(s.get("n_events", -1)) != int(task["n_events"]):
            return False
    except Exception:
        return False
    expected = task.get("expected_outputs") or [str(s_p), str(out_dir / "gun_compact.root")]
    return all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in expected)


def partition_tasks_across_schedds(
    tasks: Sequence[dict[str, Any]],
    schedds: Sequence[str],
) -> list[tuple[str, list[dict[str, Any]]]]:
    """Round-robin partition of tasks across distinct schedds (dropping empty buckets)."""
    if not schedds:
        raise ValueError("schedds must be non-empty")
    buckets: list[list[dict[str, Any]]] = [[] for _ in schedds]
    for i, t in enumerate(tasks):
        buckets[i % len(schedds)].append(dict(t))
    return [(s, b) for s, b in zip(schedds, buckets) if b]


def freeze_worker_assets(
    results_root: Path,
    *,
    base_calypso_run: Path,
    tier3_calypso_run: Path,
    calypso_overlay_run: Path,
    gun_runner_src: Path,
    reduce_bin_src: Path,
    need_base_master: bool,
    allow_unbuilt: bool,
) -> dict[str, Path]:
    """Verify required builds and atomically freeze `stage16_gun_runner.py` & `stage16_gun_reduce`."""
    checks: list[tuple[Path, str]] = [
        (tier3_calypso_run / "setup.sh", "Tier-3 Calypso setup.sh"),
        (calypso_overlay_run / "setup.sh", "Stage 16 overlay setup.sh"),
        (Path(LCG_SETUP), "LCG_107 setup.sh"),
        (gun_runner_src, "configs/stage16_gun_runner.py"),
    ]
    if need_base_master:
        checks.insert(0, (base_calypso_run / "setup.sh", "official_master base_9efc808c setup.sh"))

    for req_file, label in checks:
        if not req_file.is_file():
            if allow_unbuilt:
                print(f"[WARN] --allow-unbuilt dry-run: missing {label} at {req_file}", file=sys.stderr)
            else:
                raise FileNotFoundError(f"Missing required {label}: {req_file}")

    frozen_runner = results_root / "frozen" / "configs" / "stage16_gun_runner.py"
    frozen_runner.parent.mkdir(parents=True, exist_ok=True)
    if gun_runner_src.is_file():
        atomic_copy_file(gun_runner_src, frozen_runner, executable=True)

    frozen_bin = results_root / "frozen" / "bin" / "stage16_gun_reduce"
    frozen_bin.parent.mkdir(parents=True, exist_ok=True)
    if reduce_bin_src.is_file():
        atomic_copy_file(reduce_bin_src, frozen_bin, executable=True)
    elif allow_unbuilt:
        print(f"[WARN] --allow-unbuilt dry-run: missing reduce_bin at {reduce_bin_src}", file=sys.stderr)
    else:
        raise FileNotFoundError(f"Missing required compiled reducer binary: {reduce_bin_src}")

    return {
        "gun_runner_py": frozen_runner,
        "reduce_bin": frozen_bin,
    }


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
        f'+GeoRotationStage = "Stage16_Gun_{batch_id}_{slice_name}"\n'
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

    total_events = sum(int(t["n_events"]) for t in tasks)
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


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "HTCondor Submitter for Stage 16 Private Gun Matrix "
            "(gun_canary: 5 jobs, gun_mu_3st: 160 jobs, gun_mu_4st: 172 jobs, gun_e_3st: 364 jobs)."
        )
    )
    parser.add_argument(
        "--batch",
        required=True,
        choices=list(VALID_BATCHES),
        help="Stage 16 gun batch to prepare/submit.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Prepare frozen tasks, AFS-only .sub, and EOS manifest without submitting (default).",
    )
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Explicitly invoke condor_submit on selected lowest-load EL9 bigbird schedd(s).",
    )
    parser.add_argument(
        "--retry-missing",
        "--resubmit-missing",
        dest="retry_missing",
        action="store_true",
        help="Submit only incomplete or missing shards for the selected batch.",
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
        help="Number of distinct EL9 bigbird schedds to spread across (default: 4 for prod, 1 for canary).",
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
    parser.add_argument("--results-root", type=Path, default=GUN_RESULTS_ROOT_DEFAULT)
    parser.add_argument("--afs-submit-root", type=Path, default=GUN_AFS_SUBMIT_ROOT_DEFAULT)
    parser.add_argument("--worker-src", type=Path, default=WORKER_SRC_DEFAULT)
    parser.add_argument("--gun-runner-src", type=Path, default=GUN_RUNNER_SRC_DEFAULT)
    parser.add_argument("--reduce-bin", type=Path, default=REDUCE_BIN_DEFAULT)
    parser.add_argument("--base-calypso-run", type=Path, default=BASE_CALYPSO_RUN_DEFAULT)
    parser.add_argument("--tier3-calypso-run", type=Path, default=TIER3_CALYPSO_RUN)
    parser.add_argument("--calypso-overlay-run", type=Path, default=CALYPSO_OVERLAY_RUN_DEFAULT)
    parser.add_argument("--timeout-s", type=int, default=0)
    parser.add_argument(
        "--allow-unbuilt",
        action="store_true",
        help="Dry-run only: allow generating manifests before overlay or reducer binary is compiled.",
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

    results_root: Path = args.results_root
    afs_root: Path = args.afs_submit_root
    results_root.mkdir(parents=True, exist_ok=True)
    afs_root.mkdir(parents=True, exist_ok=True)

    need_base_master = args.batch in ("gun_canary", "gun_mu_3st", "gun_e_3st")
    assets = freeze_worker_assets(
        results_root,
        base_calypso_run=args.base_calypso_run,
        tier3_calypso_run=args.tier3_calypso_run,
        calypso_overlay_run=args.calypso_overlay_run,
        gun_runner_src=args.gun_runner_src,
        reduce_bin_src=args.reduce_bin,
        need_base_master=need_base_master,
        allow_unbuilt=bool(args.allow_unbuilt),
    )

    batch_id, default_n_schedds, btasks = build_batch_tasks(
        args.batch,
        results_root=results_root,
        gun_runner_py=assets["gun_runner_py"],
        base_calypso_run=args.base_calypso_run,
        tier3_calypso_run=args.tier3_calypso_run,
        calypso_overlay_run=args.calypso_overlay_run,
        reduce_bin=assets["reduce_bin"],
        timeout_s=args.timeout_s,
    )

    flavour = BATCH_DEFAULT_FLAVOUR.get(args.batch, WORKER_FLAVOUR)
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
                updated["gun_runner_py"] = str(assets["gun_runner_py"])
                updated["reduce_bin"] = str(assets["reduce_bin"])
                updated["base_calypso_run"] = str(args.base_calypso_run)
                updated["tier3_calypso_run"] = str(args.tier3_calypso_run)
                updated["calypso_overlay_run"] = str(args.calypso_overlay_run)
                if args.timeout_s > 0:
                    updated["timeout_s"] = int(args.timeout_s)
                missing_tasks.append(updated)
        btasks = missing_tasks
        bname_eff = f"{args.batch}_{retry_tag}"
        if args.retry_flavour:
            flavour = args.retry_flavour
    else:
        bname_eff = args.batch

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
        "stage": "stage16_gun",
        "batch": args.batch,
        "batch_id": batch_id,
        "mode": (
            ("retry_submit" if args.submit else "retry_dry_run")
            if args.retry_missing
            else ("submit" if args.submit else "dry_run")
        ),
        "retry_missing": bool(args.retry_missing),
        "retry_tag": retry_tag if args.retry_missing else "",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "query_timestamp_utc": query_ts,
        "base_calypso_run": str(args.base_calypso_run),
        "master_git_sha": BASE_CALYPSO_GIT_SHA,
        "tier3_calypso_run": str(args.tier3_calypso_run),
        "calypso_overlay_run": str(args.calypso_overlay_run),
        "calypso_git_sha": CALYPSO_STAGE16_GIT_SHA,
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
