#!/usr/bin/env python3
"""HTCondor Submitter Suite for Stage 15 Complete FASERNU-04 Material Map & 6-Curve Closure.

Batches (`roadmap/11_fasernu04_complete_material_and_6curve_fix_plan.md` §4):
  - `canary`  (`S15-B0`,  10 jobs,   2,500 evts, microcentury, 1 CPU / 4000 MB / 8 GB):
      4 x 3st (`z_F=-10.0 mm`, 10/25/100/1000 GeV, 250 evts/job)
    + 6 x 4st (`z_F=-1915.0 mm`, 10/15/25/100/1000/5000 GeV, 250 evts/job)
  - `scan3st` (`S15-B1`, 112 jobs,  39,200 evts, longlunch,    1 CPU / 4000 MB / 8 GB):
      Full 14-point 3-ST grid (`10..5000 GeV`) x 2 charges (-13,+13) x 4 shards x 350 evts/shard
      (arms: `rot_3st_fwd/bwd`, `unrot_3st_fwd` + `prior100/10k` at `{10, 100, 1000, 3500}` GeV)
  - `scan4st` (`S15-B2`, 140 jobs,  43,400 evts, longlunch,    1 CPU / 4000 MB / 8 GB):
      Full 14-point 4-ST grid (`10..5000 GeV`) x 2 charges (-13,+13) with `--split-high-p` default True:
        {10, 15, 25} GeV (6 x 350/q) + {40..2000} GeV (4 x 350/q) + {3500, 5000} GeV (8 x 175/q)
      (`--no-split-high-p` yields 124 jobs, 43,400 evts)
  - `mc24`    (`S15-B3`, 100 jobs, 100,000 evts, longlunch,    1 CPU / 4000 MB / 8 GB):
      Frozen 100116 (50k = 50 x 1000) + 100117 (50k = 50 x 1000) via `sazhang_val_worker.sh`
      + `sazhang_val_runners.py` chaining `CALYPSO_OVERLAY_RUN` (`exp_stage15_fasernu04_material/run`).

Strict Guardrails (AGENTS.md & RU-05):
  - Queries live `condor_status -schedd` and `condor_q -name <schedd> -totals`.
  - HARD-EXCLUDES BOTH `bigbird20.cern.ch` AND `bigbird21.cern.ch` unconditionally.
  - Supports `--select-top-n-schedds N` and `--schedd-slot K` so `S15-B1`, `S15-B2`, `S15-B3`
    land cleanly on 3 distinct healthy idle 2-digit EL9 bigbird schedds.
  - Disjoint Stage 15 RNG seeds (`1500001 + global_idx * 1009`) & run numbers (`1500000 + global_idx`):
    `B0: 0..9`, `B1: 100..211`, `B2: 300..439`, provably collision-free with Stage 13 & Stage 14.
  - Writes `.sub`, copied `worker.sh`, copied `tasks.json`, and stdio logs strictly on AFS
    `~/condor/geoRotation_test/stage15_fasernu04_material/<batch>/` (`should_transfer_files = NO`,
    `getenv = False`, ZERO `/eos/` paths inside `.sub`).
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

from configs.stage13_muon_gun_runner import (  # noqa: E402
    DEFAULT_FIXED_4ST_UNROTATED_MATERIAL_SOURCE,
    DEFAULT_ROTATED_MATERIAL_SOURCE,
    EXPECTED_STAGE14_SEED_BFIELD_4ST_TESLA,
    resolve_frame_and_material,
)
from scripts.submit_mr_matrix import HARD_EXCLUDED_SCHEDDS, rank_bigbird_schedds  # noqa: E402

# Stage 15 HARD EXCLUSION: BOTH bigbird20.cern.ch (stalled) AND bigbird21.cern.ch (rejects EOS)
STAGE15_HARD_EXCLUDED_SCHEDDS: frozenset[str] = frozenset(
    set(HARD_EXCLUDED_SCHEDDS) | {"bigbird20.cern.ch", "bigbird21.cern.ch"}
)
assert "bigbird20.cern.ch" in STAGE15_HARD_EXCLUDED_SCHEDDS, "bigbird20.cern.ch must be hard-excluded"
assert "bigbird21.cern.ch" in STAGE15_HARD_EXCLUDED_SCHEDDS, "bigbird21.cern.ch must be hard-excluded"

# Frozen Stage 15 anchors (`roadmap/11_fasernu04_complete_material_and_6curve_fix_plan.md` §0.1)
TIER3_CALYPSO_RUN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run"
)
RESULTS_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material"
)
AFS_SUBMIT_ROOT = Path.home() / "condor" / "geoRotation_test" / "stage15_fasernu04_material"
STAGE15_OVERLAY_RUN_DEFAULT = (
    RESULTS_ROOT / "builds" / "exp_stage15_fasernu04_material" / "run"
)
CALYPSO_BASE_GIT_SHA = "17d5d485789c67ff384141cfd1882231fce3e28f"
CALYPSO_STAGE15_GIT_SHA = "17d5d485789c67ff384141cfd1882231fce3e28f+stage15_fasernu04_material"
CALYPSO_ASETUP_FASER = Path("/eos/home-x/xcheng/FASER/calypso/asetup.faser")

# Frozen read-only helper binaries & geometry tables
STAGE13_RESULTS_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern")
STAGE14_RESULTS_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix")
WAFER_GEOM_DEFAULT = STAGE13_RESULTS_ROOT / "geometry" / "wafer_geometry_FASERNU04.json"
GUN_REDUCE_BIN_DEFAULT = STAGE13_RESULTS_ROOT / "bin" / "stage13_gun_reduce"
MC_REDUCE_BIN_DEFAULT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/bin/mr_matrix_reduce_athena24"
)
SAMPLES_JSON_DEFAULT = REPO_ROOT / "configs" / "mr_matrix_samples.json"

# Verified clean spectrometer-entrance air-gap vertices (physical FASER z_F [mm])
GUN_Z_3ST_MM = -10.0
GUN_Z_4ST_MM = -1915.0
RADIUS_MM = 85.0
THETA_HALF_RAD = 0.002

# Full 14-point momentum grids for both S15-B1 (3ST) and S15-B2 (4ST)
ENERGIES_STAGE15_GEV: tuple[float, ...] = (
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
LOW_P_4ST_SIX_SHARD_GEV: frozenset[int] = frozenset({10, 15, 25})
HIGH_P_SPLIT_GEV: frozenset[int] = frozenset({3500, 5000})
PDG_SPECS: tuple[tuple[int, str], ...] = ((-13, "mup"), (13, "mum"))

# Stage 15 seeding constants:
#   (1500001 - 1300001) % 1009 == 218 != 0  (disjoint from ALL Stage 13 seeds)
#   (1500001 - 1400001) % 1009 == 109 != 0  (disjoint from ALL Stage 14 seeds)
# Strictly disjoint global_idx blocks: B0 (0..9), B1 (100..211), B2 (300..439).
STAGE15_SEED_BASE = 1500001
STAGE15_SEED_STRIDE = 1009
STAGE15_RUN_BASE = 1500000
GLOBAL_IDX_BASE_S15_B0 = 0
GLOBAL_IDX_BASE_S15_B1 = 100
GLOBAL_IDX_BASE_S15_B2 = 300

# Canary S15-B0 matrix: 4 x 3st [10, 25, 100, 1000] + 6 x 4st [10, 15, 25, 100, 1000, 5000]
# = 10 jobs x 250 evts/job = 2,500 evts
CANARY_SPECS_S15: tuple[tuple[str, float, int, str], ...] = (
    ("3st", 10.0, -13, "mup"),
    ("3st", 25.0, 13, "mum"),
    ("3st", 100.0, -13, "mup"),
    ("3st", 1000.0, 13, "mum"),
    ("4st", 10.0, -13, "mup"),
    ("4st", 15.0, 13, "mum"),
    ("4st", 25.0, -13, "mup"),
    ("4st", 100.0, 13, "mum"),
    ("4st", 1000.0, -13, "mup"),
    ("4st", 5000.0, 13, "mum"),
)

MC24_DATASETS: tuple[str, ...] = ("100116", "100117")
MC24_CHUNK_EVENTS: int = 1000


def is_hard_excluded_schedd(name: str) -> bool:
    """Return True if schedd matches STAGE15_HARD_EXCLUDED_SCHEDDS (bigbird20 & bigbird21)."""
    norm = name.strip().lower()
    short = norm.split(".")[0]
    for ex in STAGE15_HARD_EXCLUDED_SCHEDDS:
        ex_norm = ex.strip().lower()
        if norm == ex_norm or short == ex_norm.split(".")[0]:
            return True
    return False


def _expand_excluded_schedds(exclude_schedds: Sequence[str]) -> set[str]:
    expanded: set[str] = set()
    for raw in list(STAGE15_HARD_EXCLUDED_SCHEDDS) + list(exclude_schedds):
        norm = raw.strip().lower()
        if not norm:
            continue
        short = norm.split(".")[0]
        expanded.add(norm)
        expanded.add(short)
        if "." not in norm:
            expanded.add(f"{short}.cern.ch")
    return expanded


def _filter_ranked_schedds(
    load_txt: str,
    exclude_schedds: Sequence[str] = (),
) -> list[dict[str, Any]]:
    expanded_excludes = _expand_excluded_schedds(exclude_schedds)
    ranked = rank_bigbird_schedds(load_txt, exclude_schedds=expanded_excludes)
    return [
        c
        for c in ranked
        if not is_hard_excluded_schedd(c["name"])
        and c["name"].strip().lower() not in expanded_excludes
        and c["name"].strip().lower().split(".")[0] not in expanded_excludes
    ]


def query_top_n_schedds(
    out_root: Path,
    n: int = 3,
    exclude_schedds: Sequence[str] = (),
    suffix: str = "",
) -> dict[str, Any]:
    """Query live condor_status & condor_q and return N distinct healthy idle EL9 bigbird schedds."""
    req_n = int(n)
    if req_n <= 0:
        raise ValueError(f"n must be positive, got {n!r}")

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

    ranked = _filter_ranked_schedds(load_txt, exclude_schedds=exclude_schedds)
    if not ranked:
        raise RuntimeError(
            "No healthy 2-digit EL9 bigbird schedd available after hard-excluding "
            f"{sorted(STAGE15_HARD_EXCLUDED_SCHEDDS)} and user excludes {list(exclude_schedds)}"
        )

    selected_schedds: list[str] = []
    selected_rows: list[dict[str, Any]] = []
    queue_files: dict[str, str] = {}
    queue_totals: dict[str, str] = {}
    failed_probes: list[dict[str, str]] = []

    for cand in ranked:
        cname = cand["name"]
        if is_hard_excluded_schedd(cname) or cname in selected_schedds:
            continue
        try:
            q_txt = subprocess.check_output(["condor_q", "-name", cname, "-totals"], text=True)
        except subprocess.CalledProcessError as exc:
            failed_probes.append({"schedd": cname, "error": str(exc)})
            continue
        short = cname.split(".")[0]
        q_path = out_root / f"schedd_queue{suffix}_{short}.txt"
        q_path.write_text(q_txt)
        selected_schedds.append(cname)
        selected_rows.append(cand)
        queue_files[cname] = str(q_path)
        queue_totals[cname] = q_txt.strip()
        if len(selected_schedds) >= req_n:
            break

    if len(selected_schedds) < req_n:
        raise RuntimeError(
            f"Requested {req_n} distinct healthy EL9 bigbird schedds, but only "
            f"{len(selected_schedds)} responded ({selected_schedds}); "
            f"failed_probes={failed_probes}"
        )

    return {
        "query_timestamp_utc": query_ts,
        "requested_n": req_n,
        "schedds": selected_schedds,
        "selected_rows": selected_rows,
        "hard_excluded_schedds": sorted(STAGE15_HARD_EXCLUDED_SCHEDDS),
        "user_excluded_schedds": list(exclude_schedds),
        "candidate_schedds": ranked,
        "failed_probes": failed_probes,
        "schedd_load_file": str(load_path),
        "schedd_queue_files": queue_files,
        "schedd_queue_totals": queue_totals,
    }


def query_best_schedd(
    out_root: Path,
    exclude_schedds: Sequence[str] = (),
    suffix: str = "",
    requested_schedd: str = "",
    schedd_slot: int = 1,
) -> dict[str, Any]:
    """Query live condor_status & condor_q, hard-excluding BOTH bigbird20 & bigbird21."""
    slot = int(schedd_slot)
    if slot <= 0:
        raise ValueError(f"schedd_slot must be >= 1, got {schedd_slot!r}")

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

    ranked = _filter_ranked_schedds(load_txt, exclude_schedds=exclude_schedds)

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
                f"hard-excluded {sorted(STAGE15_HARD_EXCLUDED_SCHEDDS)}."
            )
        else:
            rationale = (
                f"Explicitly requested schedd {selected} (verified not in "
                f"STAGE15_HARD_EXCLUDED_SCHEDDS={sorted(STAGE15_HARD_EXCLUDED_SCHEDDS)})."
            )
    else:
        if not ranked:
            raise RuntimeError(
                "No healthy 2-digit EL9 bigbird schedd available after hard-excluding "
                f"{sorted(STAGE15_HARD_EXCLUDED_SCHEDDS)} and user excludes {list(exclude_schedds)}"
            )
        healthy: list[tuple[dict[str, Any], str]] = []
        for cand in ranked:
            cname = cand["name"]
            if is_hard_excluded_schedd(cname):
                continue
            try:
                q_txt = subprocess.check_output(["condor_q", "-name", cname, "-totals"], text=True)
                healthy.append((cand, q_txt))
                if len(healthy) >= slot:
                    break
            except subprocess.CalledProcessError as exc:
                failed_probes.append({"schedd": cname, "error": str(exc)})
        if len(healthy) < slot:
            raise RuntimeError(
                f"Requested schedd_slot={slot}, but only {len(healthy)} healthy bigbird "
                f"schedds responded to condor_q probe: {failed_probes}"
            )
        selected_row, queue_txt = healthy[slot - 1]
        selected = selected_row["name"]
        rationale = (
            f"Rank #{slot} lowest combined load (total={selected_row['total']}, "
            f"idle={selected_row['idle']}, running={selected_row['running']}, "
            f"capacity={selected_row['capacity']}) among {len(ranked)} compatible 2-digit "
            f"EL9 bigbird schedds after hard-excluding {sorted(STAGE15_HARD_EXCLUDED_SCHEDDS)}"
            + (f" and user excludes {list(exclude_schedds)}" if exclude_schedds else "")
            + "."
        )

    queue_path = out_root / f"schedd_queue{suffix}.txt"
    queue_path.write_text(queue_txt)

    return {
        "query_timestamp_utc": query_ts,
        "schedd": selected,
        "schedd_slot": slot,
        "selection_rationale": rationale,
        "hard_excluded_schedds": sorted(STAGE15_HARD_EXCLUDED_SCHEDDS),
        "user_excluded_schedds": list(exclude_schedds),
        "candidate_schedds": ranked,
        "failed_probes": failed_probes,
        "schedd_load_file": str(load_path),
        "schedd_queue_file": str(queue_path),
        "schedd_queue_totals": queue_txt.strip(),
    }


def atomic_copy_file(src: Path, dst: Path, *, executable: bool = False) -> None:
    """Atomically copy src -> dst via PID-scoped sibling temp file + os.replace."""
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


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(json.dumps(payload, indent=2) + "\n")
        os.replace(tmp, path)
    except Exception:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
        raise


def _validate_gun_z(scan_mode: str, gun_z_mm: float) -> None:
    if scan_mode == "3st":
        if not (-16.25 < gun_z_mm < 0.0):
            raise ValueError(f"3st gun_z_mm={gun_z_mm} outside clean air gap (-16.25, 0.0) mm")
    elif scan_mode == "4st":
        if not (-1925.68 < gun_z_mm < -1907.55):
            raise ValueError(f"4st gun_z_mm={gun_z_mm} outside clean air gap (-1925.68, -1907.55) mm")
    else:
        raise ValueError(f"Unsupported scan_mode={scan_mode!r}")


def arms_for_gun_task(scan_mode: str, *, include_prior_ablation: bool = False) -> tuple[list[str], str]:
    if scan_mode == "3st":
        arms = ["rot_3st_fwd", "rot_3st_bwd"]
        if include_prior_ablation:
            arms.extend(["rot_3st_fwd_prior100", "rot_3st_fwd_prior10k"])
        arms.append("unrot_3st_fwd")
        return arms, "rot_3st_fwd"
    if scan_mode == "4st":
        if include_prior_ablation:
            raise ValueError("Prior-inflation ablation arms are defined for 3st scan mode only")
        return ["rot_4st_fwd", "rot_4st_bwd", "rot_3st_fwd_paired", "unrot_4st_fwd"], "rot_4st_fwd"
    raise ValueError(f"Unsupported scan_mode={scan_mode!r}")


def freeze_stage15_assets(
    results_root: Path,
    *,
    batch: str,
    calypso_overlay_run: Path,
    gun_reduce_bin_src: Path,
    wafer_geom_src: Path,
    mc_reduce_bin_src: Path,
    allow_unbuilt: bool,
) -> dict[str, Path]:
    """Verify required Calypso builds and atomically freeze runner/binaries/tables into EOS."""
    for req_setup, label in (
        (TIER3_CALYPSO_RUN / "setup.sh", "base Tier-3 Calypso setup.sh"),
        (calypso_overlay_run / "setup.sh", "Stage 15 Calypso overlay setup.sh"),
    ):
        if not req_setup.is_file():
            if allow_unbuilt:
                print(f"[WARN] --allow-unbuilt dry-run: missing {label} at {req_setup}", file=sys.stderr)
            else:
                raise FileNotFoundError(f"Missing required {label}: {req_setup}")

    frozen_code = results_root / "frozen" / "code"
    frozen_bin = results_root / "frozen" / "bin"
    frozen_geom = results_root / "frozen" / "geometry"
    for d in (frozen_code, frozen_bin, frozen_geom):
        d.mkdir(parents=True, exist_ok=True)

    assets: dict[str, Path] = {}
    if batch in ("canary", "scan3st", "scan4st"):
        items = (
            ("runner_script", REPO_ROOT / "configs" / "stage13_muon_gun_runner.py", frozen_code / "stage13_muon_gun_runner.py", True, "muon gun runner script"),
            ("reduce_bin", gun_reduce_bin_src, frozen_bin / "stage13_gun_reduce", True, "stage13_gun_reduce binary"),
            ("wafer_geom_json", wafer_geom_src, frozen_geom / "wafer_geometry_FASERNU04.json", False, "192-wafer geometry JSON"),
        )
    elif batch == "mc24":
        items = (
            ("runner_script", REPO_ROOT / "configs" / "sazhang_val_runners.py", frozen_code / "sazhang_val_runners.py", True, "sazhang_val_runners.py"),
            ("reduce_bin", mc_reduce_bin_src, frozen_bin / "mr_matrix_reduce", True, "mr_matrix_reduce binary"),
        )
    else:
        raise ValueError(f"Unsupported batch={batch!r}")

    for key, src, dst, is_exec, label in items:
        if src.is_file():
            atomic_copy_file(src, dst, executable=is_exec)
        elif allow_unbuilt:
            print(f"[WARN] --allow-unbuilt dry-run: missing {label} at {src}", file=sys.stderr)
        else:
            raise FileNotFoundError(f"Missing required {label}: {src}")
        assets[key] = dst

    return assets


def make_stage15_gun_task(
    *,
    batch_id: str,
    global_idx: int,
    shard_id: str,
    scan_mode: str,
    pdg: int,
    species: str,
    p_gev: float,
    events: int,
    shards_dir: Path,
    runner_script: Path,
    reduce_bin: Path,
    wafer_geom_json: Path,
    calypso_overlay_run: Path,
    include_prior_ablation: bool = False,
    calypso_git_sha: str = CALYPSO_STAGE15_GIT_SHA,
    material_map_rot: str = DEFAULT_ROTATED_MATERIAL_SOURCE,
    material_map_unrot: str = DEFAULT_FIXED_4ST_UNROTATED_MATERIAL_SOURCE,
    seed_bfield_4st: float = EXPECTED_STAGE14_SEED_BFIELD_4ST_TESLA,
    strip_ift_in_refit: bool = False,
    use_fixed_4st_material_map: bool = True,
    use_complete_fasernu04_material_map: bool = True,
    timeout_s: int = 0,
) -> dict[str, Any]:
    gun_z_mm = GUN_Z_3ST_MM if scan_mode == "3st" else GUN_Z_4ST_MM
    _validate_gun_z(scan_mode, gun_z_mm)
    # Fail-fast frame parity validation on both material map overrides
    resolve_frame_and_material(
        "rotated",
        use_fixed_4st_material_map=use_fixed_4st_material_map,
        use_complete_fasernu04_material_map=use_complete_fasernu04_material_map,
        material_map_rot=material_map_rot,
        material_map_unrot=material_map_unrot,
    )
    resolve_frame_and_material(
        "unrotated",
        use_fixed_4st_material_map=use_fixed_4st_material_map,
        use_complete_fasernu04_material_map=use_complete_fasernu04_material_map,
        material_map_rot=material_map_rot,
        material_map_unrot=material_map_unrot,
    )

    arms, primary_hit_arm = arms_for_gun_task(
        scan_mode,
        include_prior_ablation=bool(include_prior_ablation),
    )
    seed = STAGE15_SEED_BASE + int(global_idx) * STAGE15_SEED_STRIDE
    run_number = STAGE15_RUN_BASE + int(global_idx)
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
        "calypso_overlay_run": str(calypso_overlay_run),
        "require_calypso_overlay": True,
        "calypso_git_sha": str(calypso_git_sha),
        "asetup_faser": str(CALYPSO_ASETUP_FASER),
        "use_fixed_4st_material_map": bool(use_fixed_4st_material_map),
        "use_complete_fasernu04_material_map": bool(use_complete_fasernu04_material_map),
        "strip_ift_in_refit": bool(strip_ift_in_refit),
        "seed_bfield_4st": float(seed_bfield_4st),
        "material_map_rot": str(material_map_rot),
        "material_map_unrot": str(material_map_unrot),
        "runner_script": str(runner_script),
        "reduce_bin": str(reduce_bin),
        "wafer_geom_json": str(wafer_geom_json),
        "output_dir": str(out_dir),
        "expected_outputs": expected,
        "timeout_s": int(timeout_s),
    }


def _assert_unique_gun_tasks(tasks: Sequence[dict[str, Any]]) -> None:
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
    calypso_overlay_run: Path,
    calypso_git_sha: str = CALYPSO_STAGE15_GIT_SHA,
    material_map_rot: str = DEFAULT_ROTATED_MATERIAL_SOURCE,
    material_map_unrot: str = DEFAULT_FIXED_4ST_UNROTATED_MATERIAL_SOURCE,
    events_per_shard: int = 250,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build S15-B0 canary batch (10 jobs = 4 x 3st [10,25,100,1000] + 6 x 4st [10,15,25,100,1000,5000], 2,500 evts)."""
    shards_dir = results_root / "canary" / "shards"
    tasks: list[dict[str, Any]] = []
    for i, (scan_mode, p_gev, pdg, species) in enumerate(CANARY_SPECS_S15):
        global_idx = GLOBAL_IDX_BASE_S15_B0 + i
        shard_id = f"s15_canary_{scan_mode}_p{int(round(p_gev)):04d}_{species}"
        tasks.append(
            make_stage15_gun_task(
                batch_id="S15-B0",
                global_idx=global_idx,
                shard_id=shard_id,
                scan_mode=scan_mode,
                pdg=pdg,
                species=species,
                p_gev=p_gev,
                events=events_per_shard,
                shards_dir=shards_dir,
                runner_script=runner_script,
                reduce_bin=reduce_bin,
                wafer_geom_json=wafer_geom_json,
                calypso_overlay_run=calypso_overlay_run,
                include_prior_ablation=False,
                calypso_git_sha=calypso_git_sha,
                material_map_rot=material_map_rot,
                material_map_unrot=material_map_unrot,
                timeout_s=timeout_s,
            )
        )
    _assert_unique_gun_tasks(tasks)
    return tasks


def build_scan3st_tasks(
    *,
    results_root: Path,
    runner_script: Path,
    reduce_bin: Path,
    wafer_geom_json: Path,
    calypso_overlay_run: Path,
    calypso_git_sha: str = CALYPSO_STAGE15_GIT_SHA,
    material_map_rot: str = DEFAULT_ROTATED_MATERIAL_SOURCE,
    material_map_unrot: str = DEFAULT_FIXED_4ST_UNROTATED_MATERIAL_SOURCE,
    events_per_shard: int = 350,
    start_global_idx: int = GLOBAL_IDX_BASE_S15_B1,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build S15-B1 full 14-point 3-ST scan (112 jobs, 39,200 evts, prior100/10k at 10/100/1000/3500 GeV)."""
    shards_dir = results_root / "shards" / "scan3st"
    tasks: list[dict[str, Any]] = []
    idx = int(start_global_idx)
    for p_gev in ENERGIES_STAGE15_GEV:
        p_int = int(round(p_gev))
        prior_flag = p_int in PRIOR_ABLATION_3ST_GEV
        for pdg, species in PDG_SPECS:
            for s in range(4):
                shard_id = f"s15_3st_p{p_int:04d}_{species}_s{s:02d}"
                tasks.append(
                    make_stage15_gun_task(
                        batch_id="S15-B1",
                        global_idx=idx,
                        shard_id=shard_id,
                        scan_mode="3st",
                        pdg=pdg,
                        species=species,
                        p_gev=p_gev,
                        events=events_per_shard,
                        shards_dir=shards_dir,
                        runner_script=runner_script,
                        reduce_bin=reduce_bin,
                        wafer_geom_json=wafer_geom_json,
                        calypso_overlay_run=calypso_overlay_run,
                        include_prior_ablation=prior_flag,
                        calypso_git_sha=calypso_git_sha,
                        material_map_rot=material_map_rot,
                        material_map_unrot=material_map_unrot,
                        timeout_s=timeout_s,
                    )
                )
                idx += 1
    _assert_unique_gun_tasks(tasks)
    return tasks


def build_scan4st_tasks(
    *,
    results_root: Path,
    runner_script: Path,
    reduce_bin: Path,
    wafer_geom_json: Path,
    calypso_overlay_run: Path,
    calypso_git_sha: str = CALYPSO_STAGE15_GIT_SHA,
    material_map_rot: str = DEFAULT_ROTATED_MATERIAL_SOURCE,
    material_map_unrot: str = DEFAULT_FIXED_4ST_UNROTATED_MATERIAL_SOURCE,
    events_per_shard: int = 350,
    split_high_p: bool = True,
    start_global_idx: int = GLOBAL_IDX_BASE_S15_B2,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build S15-B2 full 14-point 4-ST scan (140 jobs w/ split_high_p=True default, 124 w/ False; 43,400 evts)."""
    shards_dir = results_root / "shards" / "scan4st"
    tasks: list[dict[str, Any]] = []
    idx = int(start_global_idx)
    for p_gev in ENERGIES_STAGE15_GEV:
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
                shard_id = f"s15_4st_p{p_int:04d}_{species}_s{s:02d}"
                tasks.append(
                    make_stage15_gun_task(
                        batch_id="S15-B2",
                        global_idx=idx,
                        shard_id=shard_id,
                        scan_mode="4st",
                        pdg=pdg,
                        species=species,
                        p_gev=p_gev,
                        events=nev,
                        shards_dir=shards_dir,
                        runner_script=runner_script,
                        reduce_bin=reduce_bin,
                        wafer_geom_json=wafer_geom_json,
                        calypso_overlay_run=calypso_overlay_run,
                        include_prior_ablation=False,
                        calypso_git_sha=calypso_git_sha,
                        material_map_rot=material_map_rot,
                        material_map_unrot=material_map_unrot,
                        timeout_s=timeout_s,
                    )
                )
                idx += 1
    _assert_unique_gun_tasks(tasks)
    return tasks


def build_mc24_tasks(
    samples: dict[str, Any],
    *,
    results_root: Path,
    runner_script: Path,
    reduce_bin: Path,
    calypso_overlay_run: Path,
    calypso_git_sha: str = CALYPSO_STAGE15_GIT_SHA,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build S15-B3 MC24 validation batch (100 jobs: 100116 50k + 100117 50k = 100,000 evts)."""
    shards_root = results_root / "mc24_val" / "shards"
    tasks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_ranges: set[tuple[str, int, int]] = set()

    for dsid in MC24_DATASETS:
        ds = next(d for d in samples["muon_mc"] if d["dataset_id"] == dsid)
        geom = str(ds.get("geom_preset", "TI12MC04"))
        cond_tag = str(ds.get("conditions", "OFLCOND-FASER-05"))
        for fspec in ds["files"]:
            file_id = str(fspec["file_id"])
            input_file = str(fspec["path"])
            start_skip = int(fspec["matrix_skip"])
            total = int(fspec["matrix_nevents"])
            for idx, skip in enumerate(range(start_skip, start_skip + total, MC24_CHUNK_EVENTS)):
                nev = min(MC24_CHUNK_EVENTS, start_skip + total - skip)
                chunk_tag = f"c{idx:02d}"
                tid = f"mc_{dsid}_{file_id}_{chunk_tag}"
                sdir = shards_root / "mc" / dsid / f"{file_id}_{chunk_tag}"
                range_key = (input_file, skip, nev)
                if tid in seen_ids:
                    raise AssertionError(f"Duplicate MC24 task_id: {tid}")
                if range_key in seen_ranges:
                    raise AssertionError(f"Duplicate MC24 input range: {range_key}")
                seen_ids.add(tid)
                seen_ranges.add(range_key)
                expected = [
                    str(sdir / "summary.json"),
                    str(sdir / "mc_extra_and_phys.json"),
                    str(sdir / "3station_forward_metrics.json"),
                    str(sdir / "3station_backward_metrics.json"),
                    str(sdir / "4station_ift_forward_metrics.json"),
                    str(sdir / "4station_ift_backward_metrics.json"),
                ]
                tasks.append(
                    {
                        "batch_id": "S15-B3",
                        "task_id": tid,
                        "task_kind": "mc",
                        "dataset_id": dsid,
                        "file_id": file_id,
                        "input_file": input_file,
                        "skip_events": int(skip),
                        "nevents": int(nev),
                        "events": int(nev),
                        "write_states": False,
                        "geom": geom,
                        "cond_tag": cond_tag,
                        "is_mc": True,
                        "geometry_rotation": True,
                        "output_dir": str(sdir),
                        "expected_outputs": expected,
                        "calypso_run": str(TIER3_CALYPSO_RUN),
                        "calypso_overlay_run": str(calypso_overlay_run),
                        "require_calypso_overlay": True,
                        "calypso_git_sha": str(calypso_git_sha),
                        "runner_script": str(runner_script),
                        "reduce_bin": str(reduce_bin),
                        "acts_to_faser_bin": "",
                        "timeout_s": int(timeout_s),
                    }
                )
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
    expected = task.get("expected_outputs") or [str(s_p)]
    return all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in expected)


def write_and_submit_batch(
    *,
    batch_id: str,
    batch_name: str,
    worker_src: Path,
    tasks: list[dict[str, Any]],
    eos_batch_dir: Path,
    afs_batch_dir: Path,
    flavour: str,
    memory_mb: int,
    disk_gb: int,
    schedd: str,
    do_submit: bool,
) -> dict[str, Any]:
    """Write frozen tasks.json (EOS + AFS), AFS worker.sh & compact AFS-only .sub, optionally submit."""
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

    eos_tasks_json = eos_batch_dir / "tasks.json"
    afs_tasks_json = afs_batch_dir / "tasks.json"
    atomic_write_json(eos_tasks_json, tasks)
    atomic_write_json(afs_tasks_json, tasks)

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
        f'+GeoRotationStage = "Stage15_FASERNU04Mat_{batch_id}_{batch_name}"\n'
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

    total_events = sum(int(t.get("events", t.get("nevents", 0))) for t in tasks)
    return {
        "batch_id": batch_id,
        "batch_name": batch_name,
        "worker_source": str(worker_src),
        "n_jobs": len(tasks),
        "total_events": int(total_events),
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


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Stage 15 Complete FASERNU-04 Material Map HTCondor Submitter "
            "(Canary S15-B0: 10 jobs, 3ST Scan S15-B1: 112 jobs, "
            "4ST Scan S15-B2: 140 jobs, MC24 S15-B3: 100 jobs)."
        )
    )
    parser.add_argument(
        "--batch",
        default="",
        choices=["", "canary", "scan3st", "scan4st", "mc24"],
        help=(
            "Batch to prepare/submit: canary (S15-B0, 10 jobs), scan3st (S15-B1, 112 jobs), "
            "scan4st (S15-B2, 140 jobs), mc24 (S15-B3, 100 jobs). Optional only when "
            "--select-top-n-schedds > 0 is used in query-only mode."
        ),
    )
    parser.add_argument(
        "--split-high-p",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "For scan4st (S15-B2): split 3500/5000 GeV into 8 x 175 evts/q = 140 jobs total "
            "(default: True; pass --no-split-high-p for 124 jobs)."
        ),
    )
    parser.add_argument(
        "--select-top-n-schedds",
        type=int,
        default=0,
        help=(
            "Query & print top N distinct healthy idle EL9 bigbird schedds (hard-excluding "
            "bigbird20/21). When --batch is omitted, exits after printing the JSON selection."
        ),
    )
    parser.add_argument(
        "--schedd-slot",
        type=int,
        default=1,
        help=(
            "1-indexed rank among healthy idle EL9 bigbird schedds to pick when --schedd is omitted "
            "(e.g. 1 for S15-B1, 2 for S15-B2, 3 for S15-B3)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Prepare frozen tasks, AFS .sub, and EOS manifest without submitting (default behavior).",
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
        help="Submit only incomplete/missing shards for the selected batch.",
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
        "--schedd",
        default="",
        help="Optional manual schedd override (bigbird20.cern.ch & bigbird21.cern.ch are always hard-rejected).",
    )
    parser.add_argument(
        "--exclude-schedd",
        action="append",
        default=[],
        help="Additional schedd to exclude (repeatable; bigbird20/21 are always excluded).",
    )
    parser.add_argument("--timeout-s", type=int, default=0, help="Optional per-step worker timeout in seconds.")
    parser.add_argument("--results-root", type=Path, default=RESULTS_ROOT)
    parser.add_argument("--afs-submit-root", type=Path, default=AFS_SUBMIT_ROOT)
    parser.add_argument("--calypso-overlay-run", type=Path, default=STAGE15_OVERLAY_RUN_DEFAULT)
    parser.add_argument("--calypso-git-sha", default=CALYPSO_STAGE15_GIT_SHA)
    parser.add_argument("--material-map-rot", default=DEFAULT_ROTATED_MATERIAL_SOURCE)
    parser.add_argument("--material-map-unrot", default=DEFAULT_FIXED_4ST_UNROTATED_MATERIAL_SOURCE)
    parser.add_argument("--gun-reduce-bin", type=Path, default=GUN_REDUCE_BIN_DEFAULT)
    parser.add_argument("--wafer-geom", type=Path, default=WAFER_GEOM_DEFAULT)
    parser.add_argument("--mc-reduce-bin", type=Path, default=MC_REDUCE_BIN_DEFAULT)
    parser.add_argument("--samples-json", type=Path, default=SAMPLES_JSON_DEFAULT)
    parser.add_argument(
        "--allow-unbuilt",
        action="store_true",
        help="Dry-run only: allow generating manifests before overlay build or binaries exist.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.submit and args.dry_run:
        parser.error("Cannot pass both --submit and --dry-run")
    if args.submit and args.allow_unbuilt:
        parser.error("Cannot pass --allow-unbuilt with --submit; all frozen assets must exist before submission")
    if args.schedd_slot <= 0:
        parser.error(f"--schedd-slot must be >= 1, got {args.schedd_slot}")
    if not args.batch and args.select_top_n_schedds <= 0:
        parser.error("Either --batch or --select-top-n-schedds N (> 0) must be specified")

    results_root: Path = args.results_root
    results_root.mkdir(parents=True, exist_ok=True)

    # Query-only multi-schedd selection mode (e.g. --select-top-n-schedds 3 for S15-B1/B2/B3)
    if args.select_top_n_schedds > 0 and not args.batch:
        top_info = query_top_n_schedds(
            results_root,
            n=args.select_top_n_schedds,
            exclude_schedds=args.exclude_schedd,
            suffix=f"_top{args.select_top_n_schedds}",
        )
        atomic_write_json(results_root / f"schedd_top{args.select_top_n_schedds}.json", top_info)
        print(json.dumps(top_info, indent=2))
        return 0

    afs_root: Path = args.afs_submit_root
    afs_root.mkdir(parents=True, exist_ok=True)

    assets = freeze_stage15_assets(
        results_root,
        batch=args.batch,
        calypso_overlay_run=args.calypso_overlay_run,
        gun_reduce_bin_src=args.gun_reduce_bin,
        wafer_geom_src=args.wafer_geom,
        mc_reduce_bin_src=args.mc_reduce_bin,
        allow_unbuilt=args.allow_unbuilt,
    )

    retry_tag = args.retry_tag.strip()
    if args.retry_missing and not retry_tag:
        idx_r = 1
        while (results_root / f"condor_manifest_{args.batch}_retry{idx_r}.json").exists():
            idx_r += 1
        retry_tag = f"retry{idx_r}"

    query_suffix = f"_{args.batch}" + (f"_{retry_tag}" if args.retry_missing else "")
    top_n_info: dict[str, Any] | None = None
    if args.select_top_n_schedds > 0 and not args.schedd:
        req_n = max(int(args.select_top_n_schedds), int(args.schedd_slot))
        top_n_info = query_top_n_schedds(
            results_root,
            n=req_n,
            exclude_schedds=args.exclude_schedd,
            suffix=query_suffix,
        )
        selected_schedd = top_n_info["schedds"][int(args.schedd_slot) - 1]
        selected_row = top_n_info["selected_rows"][int(args.schedd_slot) - 1]
        schedd_info = {
            "query_timestamp_utc": top_n_info["query_timestamp_utc"],
            "schedd": selected_schedd,
            "schedd_slot": int(args.schedd_slot),
            "selection_rationale": (
                f"Slot #{args.schedd_slot}/{req_n} from distinct top-{req_n} EL9 bigbird schedds "
                f"({top_n_info['schedds']}): {selected_schedd} "
                f"(total={selected_row['total']}, idle={selected_row['idle']}, "
                f"running={selected_row['running']}, capacity={selected_row['capacity']}); "
                f"hard-excluded {sorted(STAGE15_HARD_EXCLUDED_SCHEDDS)}."
            ),
            "hard_excluded_schedds": top_n_info["hard_excluded_schedds"],
            "user_excluded_schedds": top_n_info["user_excluded_schedds"],
            "candidate_schedds": top_n_info["candidate_schedds"],
            "failed_probes": top_n_info["failed_probes"],
            "schedd_load_file": top_n_info["schedd_load_file"],
            "schedd_queue_file": top_n_info["schedd_queue_files"][selected_schedd],
            "schedd_queue_totals": top_n_info["schedd_queue_totals"][selected_schedd],
            "top_n_schedds": top_n_info["schedds"],
        }
    else:
        schedd_info = query_best_schedd(
            results_root,
            exclude_schedds=args.exclude_schedd,
            suffix=query_suffix,
            requested_schedd=args.schedd,
            schedd_slot=args.schedd_slot,
        )
    schedd = schedd_info["schedd"]

    if args.batch == "canary":
        batch_id = "S15-B0"
        flavour = "microcentury"
        worker_src = REPO_ROOT / "scripts" / "stage13_gun_worker.sh"
        btasks = build_canary_tasks(
            results_root=results_root,
            runner_script=assets["runner_script"],
            reduce_bin=assets["reduce_bin"],
            wafer_geom_json=assets["wafer_geom_json"],
            calypso_overlay_run=args.calypso_overlay_run,
            calypso_git_sha=args.calypso_git_sha,
            material_map_rot=args.material_map_rot,
            material_map_unrot=args.material_map_unrot,
            events_per_shard=250,
            timeout_s=args.timeout_s,
        )
    elif args.batch == "scan3st":
        batch_id = "S15-B1"
        flavour = "longlunch"
        worker_src = REPO_ROOT / "scripts" / "stage13_gun_worker.sh"
        btasks = build_scan3st_tasks(
            results_root=results_root,
            runner_script=assets["runner_script"],
            reduce_bin=assets["reduce_bin"],
            wafer_geom_json=assets["wafer_geom_json"],
            calypso_overlay_run=args.calypso_overlay_run,
            calypso_git_sha=args.calypso_git_sha,
            material_map_rot=args.material_map_rot,
            material_map_unrot=args.material_map_unrot,
            events_per_shard=350,
            start_global_idx=GLOBAL_IDX_BASE_S15_B1,
            timeout_s=args.timeout_s,
        )
    elif args.batch == "scan4st":
        batch_id = "S15-B2"
        flavour = "longlunch"
        worker_src = REPO_ROOT / "scripts" / "stage13_gun_worker.sh"
        btasks = build_scan4st_tasks(
            results_root=results_root,
            runner_script=assets["runner_script"],
            reduce_bin=assets["reduce_bin"],
            wafer_geom_json=assets["wafer_geom_json"],
            calypso_overlay_run=args.calypso_overlay_run,
            calypso_git_sha=args.calypso_git_sha,
            material_map_rot=args.material_map_rot,
            material_map_unrot=args.material_map_unrot,
            events_per_shard=350,
            split_high_p=bool(args.split_high_p),
            start_global_idx=GLOBAL_IDX_BASE_S15_B2,
            timeout_s=args.timeout_s,
        )
    elif args.batch == "mc24":
        batch_id = "S15-B3"
        flavour = "longlunch"
        worker_src = REPO_ROOT / "scripts" / "sazhang_val_worker.sh"
        samples = json.loads(args.samples_json.read_text())
        btasks = build_mc24_tasks(
            samples,
            results_root=results_root,
            runner_script=assets["runner_script"],
            reduce_bin=assets["reduce_bin"],
            calypso_overlay_run=args.calypso_overlay_run,
            calypso_git_sha=args.calypso_git_sha,
            timeout_s=args.timeout_s,
        )
    else:
        parser.error(f"Unsupported batch: {args.batch}")
        return 2

    eos_orig_tasks_json = results_root / "batches" / args.batch / "tasks.json"
    if args.retry_missing:
        base_tasks = json.loads(eos_orig_tasks_json.read_text()) if eos_orig_tasks_json.is_file() else btasks
        missing: list[dict[str, Any]] = []
        for t in base_tasks:
            if not task_complete(t):
                updated = dict(t)
                updated["runner_script"] = str(assets["runner_script"])
                updated["reduce_bin"] = str(assets["reduce_bin"])
                if "wafer_geom_json" in assets:
                    updated["wafer_geom_json"] = str(assets["wafer_geom_json"])
                updated["calypso_overlay_run"] = str(args.calypso_overlay_run)
                if args.timeout_s > 0:
                    updated["timeout_s"] = int(args.timeout_s)
                missing.append(updated)
        btasks = missing
        bname_eff = f"{args.batch}_{retry_tag}"
        if args.retry_flavour:
            flavour = args.retry_flavour
    else:
        bname_eff = args.batch

    batch_records: list[dict[str, Any]] = []
    if btasks:
        rec = write_and_submit_batch(
            batch_id=batch_id,
            batch_name=bname_eff,
            worker_src=worker_src,
            tasks=btasks,
            eos_batch_dir=results_root / "batches" / bname_eff,
            afs_batch_dir=afs_root / bname_eff,
            flavour=flavour,
            memory_mb=4000,
            disk_gb=8,
            schedd=schedd,
            do_submit=bool(args.submit),
        )
        batch_records.append(rec)
    else:
        print(f"[INFO] Batch {batch_id} ({args.batch}): 0 missing shards; skipping.", file=sys.stderr)

    manifest = {
        "schema_version": 1,
        "stage": "stage15_fasernu04_material",
        "batch": args.batch,
        "batch_id": batch_id,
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
        "calypso_overlay_run": str(args.calypso_overlay_run),
        "calypso_base_git_sha": CALYPSO_BASE_GIT_SHA,
        "calypso_git_sha": str(args.calypso_git_sha),
        "results_root": str(results_root),
        "afs_submit_root": str(afs_root),
        "frozen_assets": {k: str(v) for k, v in assets.items()},
        "schedd": schedd,
        "schedd_slot": schedd_info["schedd_slot"],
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
    if top_n_info is not None:
        manifest["top_n_schedds"] = top_n_info["schedds"]

    manifest_name = (
        f"condor_manifest_{args.batch}_{retry_tag}.json"
        if args.retry_missing
        else f"condor_manifest_{args.batch}.json"
    )
    atomic_write_json(results_root / manifest_name, manifest)
    if not args.retry_missing:
        atomic_write_json(results_root / "condor_manifest.json", manifest)

    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
