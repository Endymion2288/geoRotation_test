#!/usr/bin/env python3
"""HTCondor Submitter Suite for Stage 13 Gluckstern / Billoir CRLB Resolution Study.

Batches (Blueprint §2.2 & §2.3, unmodified Tier-3 `feat/georotation-tracking-mr`, `17d5d485`):
  - `canary`  (`S13-B0`,   8 jobs,  2,000 evts, microcentury, 1 CPU / 4000 MB / 8 GB):
      4 x 3st (`z_F=-10.0 mm`, 10/100/1000/5000 GeV, 250 evts/job, prior ablation on 10/100/1000)
    + 4 x 4st (`z_F=-1915.0 mm`, 15/100/1000/5000 GeV, 250 evts/job)
  - `scan3st` (`S13-B1`, 112 jobs, 39,200 evts, longlunch, 1 CPU / 4000 MB / 8 GB):
      14 energies [10..5000 GeV] x 2 charges (-13,+13) x 4 shards x 350 evts/shard
      (includes `prior100` & `prior10k` ablation arms on {10, 100, 1000, 3500} GeV -> 32 jobs)
  - `scan4st` (`S13-B2`,  88 jobs, 30,800 evts, longlunch, 1 CPU / 4000 MB / 8 GB):
      10 energies [15..5000 GeV] x 2 charges (-13,+13) x (6 shards at 15,25 GeV; 4 shards at 40..5000 GeV) x 350 evts

Strict Guardrails (AGENTS.md & RU-05):
  - Queries live `condor_status -schedd` and `condor_q -name <schedd> -totals` before every run.
  - HARD-EXCLUDES `bigbird21.cern.ch` unconditionally.
  - Writes `.sub`, copied `worker.sh`, copied `tasks.json`, and stdio logs strictly on AFS
    `~/condor/geoRotation_test/stage13_gluckstern/<batch>/` (`should_transfer_files = NO`,
    zero `/eos/` paths inside `.sub`).
  - Freezes scripts, binary, and `wafer_geometry_FASERNU04.json` into EOS `frozen/` and writes
    physics outputs & manifests under `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/`.
  - Dry-run is the default; explicit `--submit` is required to invoke `condor_submit`.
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
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.submit_mr_matrix import HARD_EXCLUDED_SCHEDDS, rank_bigbird_schedds  # noqa: E402

assert "bigbird21.cern.ch" in HARD_EXCLUDED_SCHEDDS, "bigbird21.cern.ch must be hard-excluded"

# Frozen Stage 13 anchor paths (Blueprint §0.1)
TIER3_CALYPSO_RUN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run"
)
CALYPSO_GIT_SHA = "17d5d485789c67ff384141cfd1882231fce3e28f"
CALYPSO_ASETUP_FASER = Path("/eos/home-x/xcheng/FASER/calypso/asetup.faser")

RESULTS_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern")
AFS_SUBMIT_ROOT = Path.home() / "condor" / "geoRotation_test" / "stage13_gluckstern"

WAFER_GEOM_JSON = RESULTS_ROOT / "geometry" / "wafer_geometry_FASERNU04.json"
BIN_DIR = RESULTS_ROOT / "bin"
REDUCE_BIN_DEFAULT = BIN_DIR / "stage13_gun_reduce"
CRLB_BIN_DEFAULT = BIN_DIR / "stage13_crlb_engine"

BUNDLED_ROTATED_MAT = (
    TIER3_CALYPSO_RUN / "data" / "FaserActsGeometry" / "material-maps-alma9-rotated-rowmajor.json.gz"
)
UNROTATED_MAT = Path("/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json")
FIELD_MAP_ROOT = Path(
    "/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/MagneticFieldMaps/FaserFieldTable_v2.root"
)
G4_RAYTRACE_JSON = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/g4_material_raytrace.json"
)
LCG_SETUP = "/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh"
FASER_MPL_STYLE_SRC = "/eos/home-x/xcheng/FASER/faser-mpl-style/src"

# Verified clean spectrometer-entrance air-gap vertices (Blueprint §0.2.1)
GUN_Z_3ST_MM = -10.0
GUN_Z_4ST_MM = -1915.0
RADIUS_MM = 85.0
THETA_HALF_RAD = 0.002

# Frozen Prong B momentum grids & charge pairs (Blueprint §2.2)
ENERGIES_3ST_GEV: tuple[float, ...] = (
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
PRIOR_ABLATION_3ST_GEV: frozenset[int] = frozenset({10, 100, 1000, 3500})

ENERGIES_4ST_GEV: tuple[float, ...] = (
    15.0,
    25.0,
    40.0,
    60.0,
    100.0,
    300.0,
    1000.0,
    2000.0,
    3500.0,
    5000.0,
)
LOW_P_4ST_SIX_SHARD_GEV: frozenset[int] = frozenset({15, 25})
HIGH_P_SPLIT_GEV: frozenset[int] = frozenset({3500, 5000})

PDG_SPECS: tuple[tuple[int, str], ...] = ((-13, "mup"), (13, "mum"))

# Permanently disjoint global task-index bases across batches so separate submissions
# (with or without --split-high-p) can NEVER collide on RNG seed or run_number.
GLOBAL_IDX_BASE_B1 = 0
GLOBAL_IDX_BASE_B2 = 500
GLOBAL_IDX_BASE_B0 = 900

# Canary S13-B0 matrix: 4 x 3st + 4 x 4st = 8 jobs, 250 evts/job = 2,000 evts
CANARY_SPECS: tuple[tuple[str, float, int, str, bool], ...] = (
    ("3st", 10.0, -13, "mup", True),
    ("3st", 100.0, 13, "mum", True),
    ("3st", 1000.0, -13, "mup", True),
    ("3st", 5000.0, 13, "mum", False),
    ("4st", 15.0, -13, "mup", False),
    ("4st", 100.0, 13, "mum", False),
    ("4st", 1000.0, -13, "mup", False),
    ("4st", 5000.0, 13, "mum", False),
)


def is_hard_excluded_schedd(name: str) -> bool:
    """Return True if schedd matches any entry in HARD_EXCLUDED_SCHEDDS."""
    norm = name.strip().lower()
    short = norm.split(".")[0]
    for ex in HARD_EXCLUDED_SCHEDDS:
        ex_norm = ex.strip().lower()
        if norm == ex_norm or short == ex_norm.split(".")[0]:
            return True
    return False


def _expand_excluded_schedds(exclude_schedds: Sequence[str]) -> set[str]:
    """Expand short hostnames (e.g. 'bigbird22') to include '<short>.cern.ch' and lower-case."""
    expanded: set[str] = set()
    for raw in list(HARD_EXCLUDED_SCHEDDS) + list(exclude_schedds):
        norm = raw.strip().lower()
        if not norm:
            continue
        short = norm.split(".")[0]
        expanded.add(norm)
        expanded.add(short)
        if "." not in norm:
            expanded.add(f"{short}.cern.ch")
    return expanded


def query_best_schedd(
    out_root: Path,
    exclude_schedds: Sequence[str] = (),
    suffix: str = "",
    requested_schedd: str = "",
) -> dict[str, Any]:
    """Query live condor_status & condor_q, hard-excluding bigbird21.cern.ch."""
    out_root.mkdir(parents=True, exist_ok=True)
    query_ts = datetime.datetime.now(datetime.timezone.utc).isoformat()

    load_txt = subprocess.check_output(
        [
            "condor_status",
            "-schedd",
            "-af",
            "Name",
            "Machine",
            "TotalRunningJobs",
            "TotalIdleJobs",
            "MaxJobsRunning",
        ],
        text=True,
    )
    load_path = out_root / f"schedd_load{suffix}.txt"
    load_path.write_text(load_txt)

    expanded_excludes = _expand_excluded_schedds(exclude_schedds)
    ranked = rank_bigbird_schedds(load_txt, exclude_schedds=expanded_excludes)
    ranked = [
        c
        for c in ranked
        if not is_hard_excluded_schedd(c["name"])
        and c["name"].strip().lower() not in expanded_excludes
        and c["name"].strip().lower().split(".")[0] not in expanded_excludes
    ]

    failed_probes: list[dict[str, str]] = []
    if requested_schedd:
        if is_hard_excluded_schedd(requested_schedd):
            raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {requested_schedd}")
        selected = requested_schedd
        queue_txt = subprocess.check_output(["condor_q", "-name", selected, "-totals"], text=True)
        matched = next((c for c in ranked if c["name"] == selected), None)
        if matched:
            rationale = (
                f"Explicitly requested compatible EL9 schedd {selected} "
                f"(running={matched['running']}, idle={matched['idle']}, "
                f"total={matched['total']}, capacity={matched['capacity']}); "
                f"hard-excluded {sorted(HARD_EXCLUDED_SCHEDDS)}."
            )
        else:
            rationale = (
                f"Explicitly requested schedd {selected} (verified not in "
                f"HARD_EXCLUDED_SCHEDDS={sorted(HARD_EXCLUDED_SCHEDDS)})."
            )
    else:
        if not ranked:
            raise RuntimeError(
                "No healthy 2-digit EL9 bigbird schedd available after hard-excluding "
                f"{sorted(HARD_EXCLUDED_SCHEDDS)} and user excludes {list(exclude_schedds)}"
            )
        selected = ""
        queue_txt = ""
        selected_row: dict[str, Any] | None = None
        for cand in ranked:
            cname = cand["name"]
            if is_hard_excluded_schedd(cname):
                continue
            try:
                queue_txt = subprocess.check_output(["condor_q", "-name", cname, "-totals"], text=True)
                selected = cname
                selected_row = cand
                break
            except subprocess.CalledProcessError as exc:
                failed_probes.append({"schedd": cname, "error": str(exc)})
        if not selected or selected_row is None:
            raise RuntimeError(
                f"All ranked bigbird schedds failed condor_q probe: {failed_probes}"
            )
        rationale = (
            f"Lowest combined load (total={selected_row['total']}, idle={selected_row['idle']}, "
            f"running={selected_row['running']}, capacity={selected_row['capacity']}) among "
            f"{len(ranked)} compatible 2-digit EL9 bigbird schedds after hard-excluding "
            f"{sorted(HARD_EXCLUDED_SCHEDDS)}"
            + (f" and user excludes {list(exclude_schedds)}" if exclude_schedds else "")
            + "."
        )

    queue_path = out_root / f"schedd_queue{suffix}.txt"
    queue_path.write_text(queue_txt)

    return {
        "query_timestamp_utc": query_ts,
        "schedd": selected,
        "selection_rationale": rationale,
        "hard_excluded_schedds": sorted(HARD_EXCLUDED_SCHEDDS),
        "user_excluded_schedds": list(exclude_schedds),
        "candidate_schedds": ranked,
        "failed_probes": failed_probes,
        "schedd_load_file": str(load_path),
        "schedd_queue_file": str(queue_path),
        "schedd_queue_totals": queue_txt.strip(),
    }


def _validate_gun_z(scan_mode: str, gun_z_mm: float) -> None:
    """Enforce verified clean air-gap gun vertices (Blueprint §0.2.1)."""
    if scan_mode == "3st":
        if not (-16.25 < gun_z_mm < 0.0):
            raise ValueError(
                f"3st gun_z_mm={gun_z_mm} violates clean air gap (-16.25, 0.0) mm "
                "(Trigger ends at -16.25 mm; S1 wrapping starts at 0.0 mm)"
            )
    elif scan_mode == "4st":
        if not (-1925.68 < gun_z_mm < -1907.55):
            raise ValueError(
                f"4st gun_z_mm={gun_z_mm} violates clean air gap (-1925.68, -1907.55) mm "
                "(Emulsion BoxBack ends at -1925.68 mm; IFT wrapping starts at -1907.55 mm)"
            )
    else:
        raise ValueError(f"Unsupported scan_mode={scan_mode!r}; expected '3st' or '4st'")


def arms_for_task(scan_mode: str, include_prior_ablation: bool) -> tuple[list[str], str]:
    """Return (ordered arm list, primary_hit_arm) matching Blueprint §2.2 & M4."""
    if scan_mode == "3st":
        arms = ["rot_3st_fwd", "rot_3st_bwd"]
        if include_prior_ablation:
            arms.extend(["rot_3st_fwd_prior100", "rot_3st_fwd_prior10k"])
        arms.append("unrot_3st_fwd")
        return arms, "rot_3st_fwd"
    if scan_mode == "4st":
        if include_prior_ablation:
            raise ValueError("Prior-inflation ablation arms are defined for 3st scan mode only")
        arms = ["rot_4st_fwd", "rot_4st_bwd", "rot_3st_fwd_paired", "unrot_4st_fwd"]
        return arms, "rot_4st_fwd"
    raise ValueError(f"Unsupported scan_mode={scan_mode!r}")


def atomic_copy_file(src: Path, dst: Path, *, executable: bool = False) -> None:
    """Atomically copy src -> dst via PID-scoped sibling temp file + os.replace.

    Prevents truncating live frozen binaries/scripts on EOS while running HTCondor jobs read them.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.tmp.{os.getpid()}")
    try:
        shutil.copy2(src, tmp)
        if executable:
            tmp.chmod(0o755)
        os.replace(tmp, dst)
    except Exception:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def freeze_assets(
    results_root: Path,
    *,
    reduce_bin_src: Path,
    wafer_geom_src: Path,
    allow_unbuilt: bool,
) -> tuple[Path, Path, Path]:
    """Verify and atomically freeze runner script, C++17 reducer, and 192-wafer geometry table."""
    if not (TIER3_CALYPSO_RUN / "setup.sh").is_file():
        raise FileNotFoundError(
            f"Missing unmodified Tier-3 Calypso setup.sh: {TIER3_CALYPSO_RUN / 'setup.sh'}"
        )

    runner_src = REPO_ROOT / "configs" / "stage13_muon_gun_runner.py"
    frozen_code = results_root / "frozen" / "code"
    frozen_bin = results_root / "frozen" / "bin"
    frozen_geom = results_root / "frozen" / "geometry"
    for d in (frozen_code, frozen_bin, frozen_geom):
        d.mkdir(parents=True, exist_ok=True)

    runner_dst = frozen_code / "stage13_muon_gun_runner.py"
    reduce_dst = frozen_bin / "stage13_gun_reduce"
    geom_dst = frozen_geom / "wafer_geometry_FASERNU04.json"

    for src, dst, is_exec, label in (
        (runner_src, runner_dst, True, "M3 runner script"),
        (reduce_bin_src, reduce_dst, True, "M4 compiled reducer binary"),
        (wafer_geom_src, geom_dst, False, "M1 192-wafer geometry JSON"),
    ):
        if src.is_file():
            atomic_copy_file(src, dst, executable=is_exec)
        elif allow_unbuilt:
            print(f"[WARN] --allow-unbuilt dry-run: missing {label} at {src}", file=sys.stderr)
        else:
            raise FileNotFoundError(f"Missing required {label}: {src}")

    return runner_dst, reduce_dst, geom_dst


def make_gun_task(
    *,
    batch_id: str,
    global_idx: int,
    shard_id: str,
    scan_mode: str,
    pdg: int,
    species: str,
    p_gev: float,
    events: int,
    include_prior_ablation: bool,
    shards_dir: Path,
    runner_script: Path,
    reduce_bin: Path,
    wafer_geom_json: Path,
    timeout_s: int = 0,
) -> dict[str, Any]:
    gun_z_mm = GUN_Z_3ST_MM if scan_mode == "3st" else GUN_Z_4ST_MM
    _validate_gun_z(scan_mode, gun_z_mm)
    arms, primary_hit_arm = arms_for_task(scan_mode, include_prior_ablation)

    seed = 1300001 + int(global_idx) * 1009
    run_number = 1300000 + int(global_idx)
    out_dir = shards_dir / shard_id
    expected = [
        str(out_dir / "summary.json"),
        str(out_dir / "compact.root"),
    ]
    return {
        "batch_id": batch_id,
        "global_task_index": int(global_idx),
        "shard_id": shard_id,
        "scan_mode": scan_mode,
        "pdg": int(pdg),
        "species": species,
        "p_gev": float(p_gev),
        "events": int(events),
        "n_events": int(events),
        "seed": int(seed),
        "run_number": int(run_number),
        "gun_z_mm": float(gun_z_mm),
        "radius_mm": float(RADIUS_MM),
        "theta_half_rad": float(THETA_HALF_RAD),
        "include_prior_ablation": bool(include_prior_ablation),
        "arms": arms,
        "arms_csv": ",".join(arms),
        "primary_hit_arm": primary_hit_arm,
        "calypso_run": str(TIER3_CALYPSO_RUN),
        "calypso_git_sha": CALYPSO_GIT_SHA,
        "asetup_faser": str(CALYPSO_ASETUP_FASER),
        "runner_script": str(runner_script),
        "reduce_bin": str(reduce_bin),
        "wafer_geom_json": str(wafer_geom_json),
        "output_dir": str(out_dir),
        "expected_outputs": expected,
        "timeout_s": int(timeout_s),
    }


def _assert_unique_tasks(tasks: Sequence[dict[str, Any]]) -> None:
    seen_shards: set[str] = set()
    seen_seeds: set[int] = set()
    seen_runs: set[int] = set()
    for t in tasks:
        sid = str(t["shard_id"])
        sd = int(t["seed"])
        rn = int(t["run_number"])
        if sid in seen_shards:
            raise AssertionError(f"Duplicate shard_id: {sid}")
        if sd in seen_seeds:
            raise AssertionError(f"Duplicate RNG seed: {sd}")
        if rn in seen_runs:
            raise AssertionError(f"Duplicate run_number: {rn}")
        seen_shards.add(sid)
        seen_seeds.add(sd)
        seen_runs.add(rn)


def build_canary_tasks(
    *,
    results_root: Path,
    runner_script: Path,
    reduce_bin: Path,
    wafer_geom_json: Path,
    events_per_shard: int = 250,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build S13-B0 canary batch (8 jobs, 2,000 events, isolated under canary/shards/)."""
    shards_dir = results_root / "canary" / "shards"
    tasks: list[dict[str, Any]] = []
    for i, (scan_mode, p_gev, pdg, species, prior_abl) in enumerate(CANARY_SPECS):
        global_idx = GLOBAL_IDX_BASE_B0 + i
        shard_id = f"canary_{scan_mode}_p{int(p_gev):04d}_{species}"
        tasks.append(
            make_gun_task(
                batch_id="S13-B0",
                global_idx=global_idx,
                shard_id=shard_id,
                scan_mode=scan_mode,
                pdg=pdg,
                species=species,
                p_gev=p_gev,
                events=events_per_shard,
                include_prior_ablation=prior_abl,
                shards_dir=shards_dir,
                runner_script=runner_script,
                reduce_bin=reduce_bin,
                wafer_geom_json=wafer_geom_json,
                timeout_s=timeout_s,
            )
        )
    _assert_unique_tasks(tasks)
    return tasks


def build_scan3st_tasks(
    *,
    results_root: Path,
    runner_script: Path,
    reduce_bin: Path,
    wafer_geom_json: Path,
    events_per_shard: int = 350,
    split_high_p: bool = False,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build S13-B1 3-station clean scan (default: 112 jobs, 39,200 events)."""
    shards_dir = results_root / "shards" / "scan3st"
    tasks: list[dict[str, Any]] = []
    idx = GLOBAL_IDX_BASE_B1
    for p_gev in ENERGIES_3ST_GEV:
        p_int = int(round(p_gev))
        prior_abl = p_int in PRIOR_ABLATION_3ST_GEV
        if split_high_p and p_int in HIGH_P_SPLIT_GEV:
            n_shards = 8
            nev = max(1, events_per_shard // 2)
        else:
            n_shards = 4
            nev = events_per_shard
        for pdg, species in PDG_SPECS:
            for s in range(n_shards):
                shard_id = f"s3st_p{p_int:04d}_{species}_s{s:02d}"
                tasks.append(
                    make_gun_task(
                        batch_id="S13-B1",
                        global_idx=idx,
                        shard_id=shard_id,
                        scan_mode="3st",
                        pdg=pdg,
                        species=species,
                        p_gev=p_gev,
                        events=nev,
                        include_prior_ablation=prior_abl,
                        shards_dir=shards_dir,
                        runner_script=runner_script,
                        reduce_bin=reduce_bin,
                        wafer_geom_json=wafer_geom_json,
                        timeout_s=timeout_s,
                    )
                )
                idx += 1
    _assert_unique_tasks(tasks)
    return tasks


def build_scan4st_tasks(
    *,
    results_root: Path,
    runner_script: Path,
    reduce_bin: Path,
    wafer_geom_json: Path,
    events_per_shard: int = 350,
    split_high_p: bool = False,
    start_global_idx: int = GLOBAL_IDX_BASE_B2,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build S13-B2 4-station clean scan (default: 88 jobs, 30,800 events; base idx=500)."""
    shards_dir = results_root / "shards" / "scan4st"
    tasks: list[dict[str, Any]] = []
    idx = int(start_global_idx)
    for p_gev in ENERGIES_4ST_GEV:
        p_int = int(round(p_gev))
        if p_int in LOW_P_4ST_SIX_SHARD_GEV:
            n_shards = 6
            nev = events_per_shard
        elif split_high_p and p_int in HIGH_P_SPLIT_GEV:
            n_shards = 8
            nev = max(1, events_per_shard // 2)
        else:
            n_shards = 4
            nev = events_per_shard
        for pdg, species in PDG_SPECS:
            for s in range(n_shards):
                shard_id = f"s4st_p{p_int:04d}_{species}_s{s:02d}"
                tasks.append(
                    make_gun_task(
                        batch_id="S13-B2",
                        global_idx=idx,
                        shard_id=shard_id,
                        scan_mode="4st",
                        pdg=pdg,
                        species=species,
                        p_gev=p_gev,
                        events=nev,
                        include_prior_ablation=False,
                        shards_dir=shards_dir,
                        runner_script=runner_script,
                        reduce_bin=reduce_bin,
                        wafer_geom_json=wafer_geom_json,
                        timeout_s=timeout_s,
                    )
                )
                idx += 1
    _assert_unique_tasks(tasks)
    return tasks


def task_complete(task: dict[str, Any]) -> bool:
    """Return True iff summary.json has status=='ok' and all expected outputs exist & non-empty."""
    s_p = Path(task["output_dir"]) / "summary.json"
    if not (s_p.is_file() and s_p.stat().st_size > 0):
        return False
    try:
        if json.loads(s_p.read_text()).get("status") != "ok":
            return False
    except Exception:
        return False
    expected = task.get("expected_outputs") or [
        str(Path(task["output_dir"]) / "summary.json"),
        str(Path(task["output_dir"]) / "compact.root"),
    ]
    return all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in expected)


def write_and_submit_batch(
    *,
    batch_id: str,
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
    """Write frozen tasks.json (EOS + AFS), AFS worker.sh & compact .sub, optionally submit."""
    if is_hard_excluded_schedd(schedd):
        raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {schedd}")

    eos_batch_dir.mkdir(parents=True, exist_ok=True)
    afs_batch_dir.mkdir(parents=True, exist_ok=True)
    afs_logs = afs_batch_dir / "logs"
    afs_logs.mkdir(parents=True, exist_ok=True)

    for t in tasks:
        Path(t["output_dir"]).mkdir(parents=True, exist_ok=True)

    tasks_payload = json.dumps(tasks, indent=2) + "\n"
    eos_tasks_json = eos_batch_dir / "tasks.json"
    afs_tasks_json = afs_batch_dir / "tasks.json"
    eos_tasks_json.write_text(tasks_payload)
    afs_tasks_json.write_text(tasks_payload)

    worker_src = REPO_ROOT / "scripts" / "stage13_gun_worker.sh"
    if not worker_src.is_file():
        raise FileNotFoundError(f"Missing worker script: {worker_src}")
    afs_worker = afs_batch_dir / "worker.sh"
    atomic_copy_file(worker_src, afs_worker, executable=True)

    sub_file = afs_batch_dir / f"{batch_name}.sub"
    sub_content = (
        f"universe = vanilla\n"
        f"initialdir = {afs_batch_dir}\n"
        f"executable = {afs_worker}\n"
        f"arguments = {afs_tasks_json} $(Process)\n"
        f"request_cpus = 1\n"
        f"request_memory = {int(memory_mb)}MB\n"
        f"request_disk = {int(disk_gb)}GB\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "{flavour}"\n'
        f'+GeoRotationStage = "Stage13_Gluckstern_{batch_id}_{batch_name}"\n'
        f"getenv = False\n"
        f"should_transfer_files = NO\n"
        f'environment = "CCACHE_DISABLE=1 HOME={Path.home()}"\n'
        f"output = {afs_logs}/{batch_name}.$(Cluster).$(Process).out\n"
        f"error = {afs_logs}/{batch_name}.$(Cluster).$(Process).err\n"
        f"log = {afs_logs}/{batch_name}.events.log\n"
        f"queue {len(tasks)}\n"
    )
    if "/eos/" in sub_content:
        raise RuntimeError(
            f"Submit file {sub_file} contains an /eos/ path; violating AFS-only .sub guardrail!"
        )
    sub_file.write_text(sub_content)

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

    return {
        "batch_id": batch_id,
        "batch_name": batch_name,
        "n_jobs": len(tasks),
        "total_events": sum(int(t["events"]) for t in tasks),
        "n_prior_ablation_jobs": sum(1 for t in tasks if t.get("include_prior_ablation")),
        "cpus": 1,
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


def _resolve_selected_batches(phase: str, batch: str) -> tuple[str, list[str]]:
    """Map (--phase, --batch) into (manifest_tag, ordered batch keys)."""
    batch_aliases = {
        "canary": "canary",
        "scan3st": "scan3st",
        "b1_3st": "scan3st",
        "scan4st": "scan4st",
        "b2_4st": "scan4st",
        "all": "all",
    }
    norm_batch = batch_aliases.get(batch, "") if batch else ""

    if phase == "canary":
        if norm_batch and norm_batch != "canary":
            raise ValueError(f"Conflicting arguments: --phase canary with --batch {batch}")
        return "canary", ["canary"]
    if phase == "full":
        if norm_batch == "canary":
            raise ValueError("Conflicting arguments: --phase full with --batch canary")
        if norm_batch == "scan3st":
            return "scan3st", ["scan3st"]
        if norm_batch == "scan4st":
            return "scan4st", ["scan4st"]
        return "full", ["scan3st", "scan4st"]

    # No --phase passed: rely on --batch
    if norm_batch == "canary":
        return "canary", ["canary"]
    if norm_batch == "scan3st":
        return "scan3st", ["scan3st"]
    if norm_batch == "scan4st":
        return "scan4st", ["scan4st"]
    if norm_batch == "all":
        return "full", ["scan3st", "scan4st"]
    raise ValueError(
        "Specify --phase {canary,full} or --batch {canary,scan3st,scan4st,b1_3st,b2_4st,all}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage 13 Gluckstern/CRLB HTCondor Submitter (Canary S13-B0, 3st S13-B1, 4st S13-B2)."
    )
    parser.add_argument(
        "--phase",
        default="",
        choices=["", "canary", "full"],
        help="Campaign phase: canary (S13-B0, 8 jobs) or full (S13-B1+B2, 200 jobs).",
    )
    parser.add_argument(
        "--batch",
        default="",
        choices=["", "canary", "scan3st", "scan4st", "b1_3st", "b2_4st", "all"],
        help="Specific batch selector (canary, scan3st/b1_3st, scan4st/b2_4st, all).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Prepare frozen tasks, .sub files, and manifest without submitting (default behavior).",
    )
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Explicitly invoke condor_submit on the selected lowest-load compatible EL9 schedd.",
    )
    parser.add_argument(
        "--retry-missing",
        "--resubmit-missing",
        dest="retry_missing",
        action="store_true",
        help="Submit only incomplete/missing shards from the selected batch(es).",
    )
    parser.add_argument(
        "--retry-tag",
        default="",
        help="Optional suffix for --retry-missing batch directory & manifest (default: auto retry1, retry2, ...).",
    )
    parser.add_argument(
        "--retry-flavour",
        default="",
        help="Optional HTCondor +JobFlavour override for --retry-missing (e.g. workday).",
    )
    parser.add_argument(
        "--split-high-p",
        action="store_true",
        help="Canary contingency: double shard count at 3500/5000 GeV (8 x 175 evts) if 5 TeV walltime > 45 min.",
    )
    parser.add_argument("--schedd", default="", help="Optional manual schedd override (bigbird21 hard-rejected).")
    parser.add_argument(
        "--exclude-schedd",
        action="append",
        default=[],
        help="Additional schedd to exclude (may be repeated; bigbird21.cern.ch is always excluded).",
    )
    parser.add_argument("--timeout-s", type=int, default=0, help="Optional per-step worker timeout in seconds.")
    parser.add_argument("--results-root", type=Path, default=RESULTS_ROOT)
    parser.add_argument("--afs-submit-root", type=Path, default=AFS_SUBMIT_ROOT)
    parser.add_argument("--reduce-bin", type=Path, default=REDUCE_BIN_DEFAULT)
    parser.add_argument("--wafer-geom", type=Path, default=WAFER_GEOM_JSON)
    parser.add_argument(
        "--allow-unbuilt",
        action="store_true",
        help="Dry-run only: allow generating manifests before M1/M3/M4 binaries/tables are built.",
    )
    args = parser.parse_args(argv)

    if args.submit and args.dry_run:
        parser.error("Cannot pass both --submit and --dry-run")
    if args.submit and args.allow_unbuilt:
        parser.error("Cannot pass --allow-unbuilt with --submit; all frozen assets must exist before submission")

    try:
        manifest_tag, selected_keys = _resolve_selected_batches(args.phase, args.batch)
    except ValueError as exc:
        parser.error(str(exc))

    results_root: Path = args.results_root
    afs_root: Path = args.afs_submit_root
    results_root.mkdir(parents=True, exist_ok=True)
    afs_root.mkdir(parents=True, exist_ok=True)

    runner_script, reduce_bin, wafer_geom_json = freeze_assets(
        results_root,
        reduce_bin_src=args.reduce_bin,
        wafer_geom_src=args.wafer_geom,
        allow_unbuilt=args.allow_unbuilt,
    )

    retry_tag = args.retry_tag.strip()
    if args.retry_missing and not retry_tag:
        idx_r = 1
        while (results_root / f"condor_manifest_{manifest_tag}_retry{idx_r}.json").exists():
            idx_r += 1
        retry_tag = f"retry{idx_r}"

    query_suffix = f"_{manifest_tag}" + (f"_{retry_tag}" if args.retry_missing else "")
    schedd_info = query_best_schedd(
        results_root,
        exclude_schedds=args.exclude_schedd,
        suffix=query_suffix,
        requested_schedd=args.schedd,
    )
    schedd = schedd_info["schedd"]

    # Construct canonical batch specs (permanently disjoint bases: B1=0.., B2=500.., B0=900..)
    all_batch_specs: dict[str, tuple[str, list[dict[str, Any]], dict[str, Any]]] = {}

    if "canary" in selected_keys:
        all_batch_specs["canary"] = (
            "S13-B0",
            build_canary_tasks(
                results_root=results_root,
                runner_script=runner_script,
                reduce_bin=reduce_bin,
                wafer_geom_json=wafer_geom_json,
                events_per_shard=250,
                timeout_s=args.timeout_s,
            ),
            {"flavour": "microcentury", "memory_mb": 4000, "disk_gb": 8},
        )
    if "scan3st" in selected_keys:
        b1_tasks = build_scan3st_tasks(
            results_root=results_root,
            runner_script=runner_script,
            reduce_bin=reduce_bin,
            wafer_geom_json=wafer_geom_json,
            events_per_shard=350,
            split_high_p=args.split_high_p,
            timeout_s=args.timeout_s,
        )
        all_batch_specs["scan3st"] = (
            "S13-B1",
            b1_tasks,
            {"flavour": "longlunch", "memory_mb": 4000, "disk_gb": 8},
        )
    if "scan4st" in selected_keys:
        all_batch_specs["scan4st"] = (
            "S13-B2",
            build_scan4st_tasks(
                results_root=results_root,
                runner_script=runner_script,
                reduce_bin=reduce_bin,
                wafer_geom_json=wafer_geom_json,
                events_per_shard=350,
                split_high_p=args.split_high_p,
                start_global_idx=GLOBAL_IDX_BASE_B2,
                timeout_s=args.timeout_s,
            ),
            {"flavour": "longlunch", "memory_mb": 4000, "disk_gb": 8},
        )

    # Cross-batch global uniqueness check when both scan3st and scan4st are built together
    if len(all_batch_specs) > 1:
        combined = [t for _, btasks, _ in all_batch_specs.values() for t in btasks]
        _assert_unique_tasks(combined)

    batch_records: list[dict[str, Any]] = []
    for bkey in selected_keys:
        batch_id, btasks, bres = all_batch_specs[bkey]
        flavour = bres["flavour"]
        eos_orig_tasks_json = results_root / "batches" / bkey / "tasks.json"

        if args.retry_missing:
            if eos_orig_tasks_json.is_file():
                base_tasks = json.loads(eos_orig_tasks_json.read_text())
            else:
                base_tasks = btasks
            missing: list[dict[str, Any]] = []
            for t in base_tasks:
                if not task_complete(t):
                    updated = dict(t)
                    updated["runner_script"] = str(runner_script)
                    updated["reduce_bin"] = str(reduce_bin)
                    updated["wafer_geom_json"] = str(wafer_geom_json)
                    if args.timeout_s > 0:
                        updated["timeout_s"] = int(args.timeout_s)
                    missing.append(updated)
            if not missing:
                print(
                    f"[INFO] Batch {batch_id} ({bkey}): 0 missing shards out of {len(base_tasks)}; skipping.",
                    file=sys.stderr,
                )
                continue
            btasks = missing
            bname_eff = f"{bkey}_{retry_tag}"
            if args.retry_flavour:
                flavour = args.retry_flavour
        else:
            bname_eff = bkey

        rec = write_and_submit_batch(
            batch_id=batch_id,
            batch_name=bname_eff,
            tasks=btasks,
            eos_batch_dir=results_root / "batches" / bname_eff,
            afs_batch_dir=afs_root / bname_eff,
            flavour=flavour,
            memory_mb=bres["memory_mb"],
            disk_gb=bres["disk_gb"],
            schedd=schedd,
            do_submit=args.submit,
        )
        batch_records.append(rec)

    manifest = {
        "schema_version": 1,
        "stage": "stage13_gluckstern",
        "manifest_tag": manifest_tag,
        "selected_batches": selected_keys,
        "mode": (
            ("retry_submit" if args.submit else "retry_dry_run")
            if args.retry_missing
            else ("submit" if args.submit else "dry_run")
        ),
        "retry_missing": bool(args.retry_missing),
        "retry_tag": retry_tag if args.retry_missing else "",
        "split_high_p": bool(args.split_high_p),
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "query_timestamp_utc": schedd_info["query_timestamp_utc"],
        "tier3_calypso_run": str(TIER3_CALYPSO_RUN),
        "calypso_git_sha": CALYPSO_GIT_SHA,
        "results_root": str(results_root),
        "afs_submit_root": str(afs_root),
        "frozen_assets": {
            "runner_script": str(runner_script),
            "reduce_bin": str(reduce_bin),
            "wafer_geom_json": str(wafer_geom_json),
        },
        "schedd": schedd,
        "schedd_selection_rationale": schedd_info["selection_rationale"],
        "hard_excluded_schedds": schedd_info["hard_excluded_schedds"],
        "user_excluded_schedds": schedd_info["user_excluded_schedds"],
        "candidate_schedds": schedd_info["candidate_schedds"],
        "failed_schedd_probes": schedd_info["failed_probes"],
        "schedd_load_file": schedd_info["schedd_load_file"],
        "schedd_queue_file": schedd_info["schedd_queue_file"],
        "schedd_queue_totals": schedd_info["schedd_queue_totals"],
        "total_jobs": sum(r["n_jobs"] for r in batch_records),
        "total_events": sum(r["total_events"] for r in batch_records),
        "batches": batch_records,
    }

    manifest_name = (
        f"condor_manifest_{manifest_tag}_{retry_tag}.json"
        if args.retry_missing
        else f"condor_manifest_{manifest_tag}.json"
    )
    manifest_path = results_root / manifest_name
    tmp_manifest = manifest_path.with_name(manifest_path.name + ".tmp")
    tmp_manifest.write_text(json.dumps(manifest, indent=2) + "\n")
    tmp_manifest.replace(manifest_path)

    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
