#!/usr/bin/env python3
"""Stage 14 Module M4: 6-Curve Gluckstern-Billoir Analysis & Canary/Full Gate Engine.

Strictly implements `roadmap/10_4st_fix_and_6curve_gluckstern_plan.md` Sections 3.3, 3.4, 4, and 5,
reusing proven Stage 13 exact statistical primitives (`analysis.stage13_analyze`,
`analysis.stage13_prong_a_extract`) and Stage 10/12 MC24 shard merger
(`analysis.mr_matrix_analyze.merge_arm_shards`) without duplicating bootstrap/IQR/pull/shrinkage math.

Two clean operating modes:
  1. `--mode canary`:
     Evaluates `S14-B0` Canary (`4 x 3st` + `6 x 4st` shards under `stage14_4st_fix/canary/shards/`)
     against frozen Stage 13 `S13-B1` & `S13-B2` (`stage13_summary.json`), writing
     `canary_gate_report.json` with exact non-vacuous pass/fail verdicts for `G-B0-3ST` and
     `G-B0-4ST`, including the `5 TeV` walltime check (`< 35 min`, else recommends `--split-high-p`).
  2. `--mode full`:
     Merges:
       - Frozen `S13-B1` (`3ST`, 112 shards, `39,200` evts, `10-5000 GeV`),
       - New `S14-B1` (`4ST Fixed`, 124 or 140 shards, `43,400` evts, all 14 energies `10-5000 GeV`),
       - Frozen `S13-B2` (`4ST Before 17d5d485`, 87 shards, `30,450` evts, `15-5000 GeV`) for exact
         Before-vs-After deltas,
       - New `S14-B0` 3-ST Canary vs `S13-B1` parity table (for `fig05_3st_regression_parity`),
       - New `S14-B2` (`100k` MC24 `100116` + `100117` shards under `stage14_4st_fix/mc24_val/shards/mc/`)
         vs frozen Stage 12 `17d5d485` summary, including `VetoNu/VetoStation1/VetoStation2/Trig`
         extrapolation telemetry,
       - New `stage14_4st_fix/theory/crlb_grid_stage14.json` (and frozen Stage 13 `crlb_grid.json`).
     Computes all metrics for the 6-Curve Hero Figure & 4 companion figures, paired & unpaired
     event-level bootstrap ratios (including `rot_over_unrot_4st_ckf` closing Stage 13 gap A6),
     exact `L0 -> L1 -> L2a_G4 -> L2b_width -> L2b_sandwich -> L3` 4-ST waterfalls at `15`, `60`,
     and `2000 GeV`, strict EventKey uniqueness & coverage checks, quantitative `G-B1-FULL` and
     `G-B2-MC24` gates, and writes `stage14_summary.json` + `bin_counts.json`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import datetime
import json
import math
import multiprocessing
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any, Mapping, Sequence
import zlib

import awkward as ak
import numpy as np
import uproot

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.mr_matrix_analyze import merge_arm_shards  # noqa: E402
from analysis.stage13_analyze import (  # noqa: E402
    CRLB_PER_TRACK_BRANCHES,
    DEFAULT_ARM_ID_TO_NAME,
    DEFAULT_FIELD_MAP,
    DEFAULT_G4_RAYTRACE,
    HITS_MICRO_BRANCHES,
    L_4ST_M,
    SIGMA_PITCH_UM,
    STAGE_ID_TO_NAME,
    TRACK_SCALAR_BRANCHES,
    _compute_ratio_vs_scalar_ci,
    _extract_arm_id_map,
    _extract_grid_curve_value,
    _load_precomputed_crlb_root,
    _pair_arm_rows,
    analyze_microscopic_hits,
    build_analytic_l0_l1_grid,
    eval_level0_gluckstern,
    evaluate_stratum_metrics,
    parse_manifest_coverage,
    verify_no_duplicate_event_keys,
)
from analysis.stage13_prong_a_extract import (  # noqa: E402
    Z_95,
    compute_paired_ratio_ci,
    make_hist_record,
    sanitize_json_value,
    wilson_interval,
    write_strict_json,
)

# ---------------------------------------------------------------------------
# Frozen Paths & Stage 14 Constants
# ---------------------------------------------------------------------------

DEFAULT_STAGE14_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix")
DEFAULT_STAGE13_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern")
DEFAULT_STAGE13_SUMMARY = DEFAULT_STAGE13_ROOT / "analysis" / "stage13_summary.json"
DEFAULT_STAGE13_CRLB_GRID = DEFAULT_STAGE13_ROOT / "analysis" / "crlb_grid.json"
DEFAULT_STAGE12_SUMMARY = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/validation_summary.json"
)
DEFAULT_STAGE14_CRLB_GRID = DEFAULT_STAGE14_ROOT / "theory" / "crlb_grid_stage14.json"
DEFAULT_STAGE14_CRLB_BIN = DEFAULT_STAGE14_ROOT / "bin" / "stage14_crlb_engine"
DEFAULT_STAGE14_ACTS_MATERIAL = (
    DEFAULT_STAGE14_ROOT / "material_maps" / "material-maps-alma9-4st-fixed-rotated-rowmajor.json"
)
DEFAULT_WAFER_GEOM = DEFAULT_STAGE13_ROOT / "geometry" / "wafer_geometry_FASERNU04.json"

CALYPSO_STAGE14_GIT_SHA = "17d5d485789c67ff384141cfd1882231fce3e28f+stage14_4st_fix"
CALYPSO_STAGE14_BRANCH = "exp/stage14-4st-fix"

ENERGIES_14PT_GEV: tuple[float, ...] = (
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
CANARY_3ST_ENERGIES_GEV: tuple[float, ...] = (10.0, 100.0, 1000.0, 5000.0)
CANARY_4ST_ENERGIES_GEV: tuple[float, ...] = (10.0, 15.0, 25.0, 100.0, 1000.0, 5000.0)

# FASERNU-04 ACTS Station_0 (IFT) volume ID (`roadmap/10_4st_fix_and_6curve_gluckstern_plan.md` §1.2)
IFT_VOLUME_ID: int = 2
# Stage 14 4-ST effective dipole field for L0 uniform 24-plane anchor (Roadmap §2.2)
B_EFF_4ST_T: float = 0.48236
X_TOT_4ST_NO_PB_X0: float = 0.152  # 4 stations x Si+CFRP uniform L0 anchor

# MC24 Validation constants (matching configs/sazhang_val_runners.py & analysis/sazhang_val_wrapup.py)
MC24_DATASETS: tuple[str, ...] = ("100116", "100117")
MC_MODES: tuple[str, ...] = (
    "3station_forward",
    "3station_backward",
    "4station_ift_forward",
    "4station_ift_backward",
)
P_BIN_LABELS: tuple[str, ...] = ("<20", "20-50", "50-100", "100-300", ">300")
EXTRAPOLATION_STATIONS: tuple[str, ...] = ("VetoNu", "VetoStation1", "VetoStation2", "Trig")

# Stage 14 Canary & Full Gate Thresholds (Roadmap §4)
CANARY_5TEV_WALLTIME_MAX_MIN: float = 35.0
G_B0_3ST_MAX_ABS_DEFF: float = 0.005  # 0.5 pp
G_B0_3ST_MAX_REL_DIQR: float = 0.015  # 1.5%
G_B0_4ST_MIN_N_IFT: float = 5.4
G_B0_4ST_15GEV_MAX_NOUT: float = 0.20
G_B0_4ST_15GEV_PULL_RANGE: tuple[float, float] = (0.95, 1.35)
G_B0_4ST_1TEV_MAX_IQR68: float = 0.048
G_B0_4ST_5TEV_MAX_IQR68: float = 0.195
G_B0_4ST_MAX_BWD_FWD_DIFF: float = 0.04

G_B1_FULL_MIN_ETA: float = 1.00
G_B1_FULL_KAPPA_RANGE: tuple[float, float] = (0.94, 1.06)
G_B1_FULL_PULL_LOW_RANGE: tuple[float, float] = (0.95, 1.30)
G_B1_FULL_PULL_HIGH_RANGE: tuple[float, float] = (0.95, 1.15)
G_B1_FULL_MAX_SHRINK_DEV: float = 0.005
G_B1_FULL_4OVER3_LOW_RANGE: tuple[float, float] = (0.95, 1.05)
G_B1_FULL_4OVER3_TEV_MAX: float = 0.32
G_B1_FULL_MAX_UNROT_FB: int = 5
G_B1_FULL_MAX_ROT_FB: int = 0
G_B1_FULL_MAX_BWD_FWD_DIFF: float = 0.03
G_B1_FULL_MIN_N_IFT: float = 5.4

G_B2_MC24_MIN_FAKE_DROP_PP: float = 2.0
G_B2_MC24_MAX_FAKE_RATE: float = 0.130
G_B2_MC24_MIN_EXTRAP_VALID: float = 0.95


# ---------------------------------------------------------------------------
# Strict EventKey Verification & Enhanced Stage 14 Gun Shard Loader
# ---------------------------------------------------------------------------


def verify_stage14_event_keys(
    shard_indices: np.ndarray,
    shard_hashes: np.ndarray,
    source_entries: np.ndarray,
    arm_ids: np.ndarray,
    stages: np.ndarray,
    shard_id_by_index: Sequence[str] | None = None,
    context_label: str = "tracks_s13",
) -> int:
    """Strictly enforce zero duplicate `(shard_id, source_entry, arm_id, stage)` AND
    zero duplicate `(shard_hash, source_entry, arm_id, stage)` keys."""
    n_rows = int(source_entries.size)
    if n_rows == 0:
        return 0
    if not (
        shard_indices.size == n_rows
        and shard_hashes.size == n_rows
        and arm_ids.size == n_rows
        and stages.size == n_rows
    ):
        raise ValueError(f"Mismatched array lengths in {context_label} EventKey verification")

    # 1. Verify (shard_id_idx, source_entry, arm_id, stage) uniqueness
    key_dtype = np.dtype(
        [
            ("shard_idx", np.int32),
            ("source_entry", np.int32),
            ("arm_id", np.int16),
            ("stage", np.int8),
        ]
    )
    keys = np.empty(n_rows, dtype=key_dtype)
    keys["shard_idx"] = np.asarray(shard_indices, dtype=np.int32)
    keys["source_entry"] = np.asarray(source_entries, dtype=np.int32)
    keys["arm_id"] = np.asarray(arm_ids, dtype=np.int16)
    keys["stage"] = np.asarray(stages, dtype=np.int8)

    uniq, counts = np.unique(keys, return_counts=True)
    if uniq.size != n_rows:
        dup_mask = counts > 1
        n_dup_groups = int(np.sum(dup_mask))
        first_dup = uniq[dup_mask][0]
        s_idx = int(first_dup["shard_idx"])
        s_lbl = (
            shard_id_by_index[s_idx]
            if (shard_id_by_index is not None and 0 <= s_idx < len(shard_id_by_index))
            else str(s_idx)
        )
        raise ValueError(
            f"Duplicate EventKeys detected in {context_label}: "
            f"{n_rows - uniq.size} duplicate rows across {n_dup_groups} keys; "
            f"first duplicate=(shard_id={s_lbl!r}, "
            f"source_entry={int(first_dup['source_entry'])}, "
            f"arm_id={int(first_dup['arm_id'])}, stage={int(first_dup['stage'])})"
        )

    # 2. Also verify (shard_hash, source_entry, arm_id, stage) via Stage 13 primitive
    verify_no_duplicate_event_keys(
        shard_hashes,
        source_entries,
        arm_ids,
        stages,
        context_label=context_label,
    )
    return n_rows


def _read_stage14_gun_shard(job: tuple[str, bool]) -> dict[str, Any]:
    """Read one gun shard (`summary.json` + `compact.root`), extracting `n_ift` from `wafer_vol_vec`."""
    shard_dir_str, read_hits = job
    sdir = Path(shard_dir_str)
    sum_path = sdir / "summary.json"
    root_path = sdir / "compact.root"
    if not sum_path.is_file() or not root_path.is_file():
        raise FileNotFoundError(
            f"Incomplete shard directory {sdir}: missing summary.json or compact.root"
        )
    summary = json.loads(sum_path.read_text(encoding="utf-8"))
    if summary.get("status") != "ok":
        raise RuntimeError(f"Non-ok shard status in {sum_path}: {summary.get('status')}")

    with uproot.open(root_path) as rf:
        if "tracks_s13" not in rf:
            raise KeyError(f"TTree 'tracks_s13' missing in {root_path}")
        t_tree = rf["tracks_s13"]
        avail_t = set(t_tree.keys())
        read_t = [b for b in TRACK_SCALAR_BRANCHES if b in avail_t]
        tracks = t_tree.arrays(read_t, library="np")
        n_entries = int(t_tree.num_entries)

        # Extract per-track IFT measurement count (`n_ift`) from scalar branch or `wafer_vol_vec == 2`
        has_n_ift = False
        if "n_ift" in avail_t:
            tracks["n_ift"] = t_tree["n_ift"].array(library="np").astype(np.int32)
            has_n_ift = True
        elif "wafer_vol_vec" in avail_t:
            if n_entries > 0:
                vol_ak = t_tree["wafer_vol_vec"].array(library="ak")
                n_ift_arr = ak.to_numpy(ak.sum(vol_ak == IFT_VOLUME_ID, axis=1)).astype(np.int32)
            else:
                n_ift_arr = np.empty(0, dtype=np.int32)
            tracks["n_ift"] = n_ift_arr
            has_n_ift = True
        else:
            tracks["n_ift"] = np.full(n_entries, -1, dtype=np.int32)

        hits: dict[str, np.ndarray] = {}
        if read_hits and "hits_micro" in rf:
            h_tree = rf["hits_micro"]
            avail_h = set(h_tree.keys())
            read_h = [b for b in HITS_MICRO_BRANCHES if b in avail_h]
            if read_h and h_tree.num_entries > 0:
                hits = h_tree.arrays(read_h, library="np")
                sh_val = (
                    np.uint64(tracks["shard_hash"][0])
                    if ("shard_hash" in tracks and tracks["shard_hash"].size > 0)
                    else np.uint64(zlib.crc32(sdir.name.encode("utf-8")) & 0xFFFFFFFF)
                )
                hits["shard_hash"] = np.full(h_tree.num_entries, sh_val, dtype=np.uint64)

        embedded_crlb: dict[str, np.ndarray] = {}
        for cb in CRLB_PER_TRACK_BRANCHES:
            if cb in avail_t:
                embedded_crlb[cb] = t_tree[cb].array(library="np")

    return {
        "shard_name": sdir.name,
        "shard_id": str(summary.get("shard_id", sdir.name)),
        "root_path": str(root_path),
        "summary": summary,
        "tracks": tracks,
        "has_n_ift": has_n_ift,
        "hits": hits,
        "embedded_crlb": embedded_crlb,
    }


def _normalize_scan_mode(raw: Any) -> str:
    s = str(raw).strip().lower()
    if s in ("3", "3st", "scan3st"):
        return "3st"
    if s in ("4", "4st", "scan4st"):
        return "4st"
    return s


def load_stage14_gun_batch(
    batch_dir: Path,
    batch_label: str,
    *,
    manifest_path: Path | None = None,
    scan_mode_filter: str | None = None,
    workers: int = 8,
    allow_partial: bool = False,
    read_hits: bool = True,
    raise_on_desync: bool = False,
) -> dict[str, Any]:
    """Discover, validate, and merge all shards in a Stage 14 gun batch (`S14-B0` or `S14-B1`)."""
    if not batch_dir.is_dir():
        raise FileNotFoundError(f"Gun batch directory does not exist: {batch_dir}")

    all_shard_dirs = sorted(
        p for p in batch_dir.iterdir() if p.is_dir() and (p / "summary.json").is_file()
    )
    if not all_shard_dirs:
        raise RuntimeError(f"No completed shard directories under {batch_dir}")

    # Optional scan_mode filtering (used to split S14-B0 canary into 4 x 3st and 6 x 4st)
    if scan_mode_filter is not None:
        target_mode = _normalize_scan_mode(scan_mode_filter)
        shard_dirs: list[Path] = []
        for p in all_shard_dirs:
            s_peek = json.loads((p / "summary.json").read_text(encoding="utf-8"))
            sm = _normalize_scan_mode(s_peek.get("scan_mode", s_peek.get("scan_mode_int", "")))
            if sm == target_mode:
                shard_dirs.append(p)
        if not shard_dirs:
            raise RuntimeError(
                f"No shards matching scan_mode={target_mode!r} under {batch_dir}"
            )
    else:
        shard_dirs = all_shard_dirs

    # Manifest coverage verification (respecting scan_mode_filter if provided)
    expected_shards: set[str] | None = None
    expected_events: int | None = None
    missing_shards: list[str] = []
    extra_shards: list[str] = []
    if manifest_path is not None:
        if not manifest_path.is_file():
            raise FileNotFoundError(
                f"Explicit manifest not found for {batch_label}: {manifest_path}"
            )
        if scan_mode_filter is None:
            expected_shards, expected_events = parse_manifest_coverage(manifest_path)
        else:
            mdata = json.loads(manifest_path.read_text(encoding="utf-8"))
            tasks = mdata if isinstance(mdata, list) else mdata.get("tasks", [])
            target_mode = _normalize_scan_mode(scan_mode_filter)
            expected_shards = set()
            expected_events = 0
            for t in tasks:
                if _normalize_scan_mode(t.get("scan_mode", "")) == target_mode:
                    sid = str(t["shard_id"])
                    if sid in expected_shards:
                        raise ValueError(f"Duplicate shard_id {sid!r} in manifest {manifest_path}")
                    expected_shards.add(sid)
                    expected_events += int(t.get("n_events", t.get("events", t.get("nevents", 0))))

    found_names = {p.name for p in shard_dirs}
    if expected_shards is not None:
        missing_shards = sorted(expected_shards - found_names)
        extra_shards = sorted(found_names - expected_shards)
        if missing_shards and not allow_partial:
            raise RuntimeError(
                f"Incomplete coverage in {batch_label}: missing {len(missing_shards)} shards "
                f"(first 5: {missing_shards[:5]})"
            )
        if extra_shards:
            raise RuntimeError(
                f"Unexpected extra shards in {batch_label} not in manifest: {extra_shards[:5]}"
            )

    jobs = [(str(p), read_hits) for p in shard_dirs]
    if workers > 1 and len(jobs) > 1:
        mp_ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), mp_context=mp_ctx) as pool:
            parts = list(pool.map(_read_stage14_gun_shard, jobs))
    else:
        parts = [_read_stage14_gun_shard(j) for j in jobs]

    # Enforce unique shard_id across loaded shards
    seen_shard_ids: set[str] = set()
    shard_id_list: list[str] = []
    for p in parts:
        sid = p["shard_id"]
        if sid in seen_shard_ids:
            raise ValueError(f"Duplicate shard_id {sid!r} detected across shards in {batch_label}")
        seen_shard_ids.add(sid)
        shard_id_list.append(sid)

    summaries = [p["summary"] for p in parts]
    arm_id_map = _extract_arm_id_map(summaries)

    total_events = 0
    total_refit_desyncs = 0
    max_sign_check_mm = 0.0
    walltimes_by_shard: list[dict[str, Any]] = []
    for p in parts:
        s = p["summary"]
        nev = int(s.get("n_events", s.get("nevents", 0)))
        total_events += nev
        ci = s.get("cursor_integrity", {})
        desync = int(ci.get("total_cursor_desyncs", s.get("refit_cursor_desyncs", 0)))
        total_refit_desyncs += desync
        mh = s.get("micro_hits", {})
        sc_um = mh.get("max_abs_du_check_diff_um")
        if sc_um is not None and math.isfinite(float(sc_um)):
            max_sign_check_mm = max(max_sign_check_mm, float(sc_um) * 1.0e-3)
        sc_mm = s.get("max_abs_du_hit_check_diff_mm")
        if sc_mm is not None and math.isfinite(float(sc_mm)):
            max_sign_check_mm = max(max_sign_check_mm, float(sc_mm))
        sw = s.get("step_wall_seconds", {})
        tot_s = sw.get("total")
        walltimes_by_shard.append(
            {
                "shard_id": p["shard_id"],
                "shard_name": p["shard_name"],
                "scan_mode": _normalize_scan_mode(s.get("scan_mode", s.get("scan_mode_int", ""))),
                "beam_p_GeV": float(s.get("beam_p_GeV", math.nan)),
                "pdg": int(s.get("pdg", 0)),
                "n_events": nev,
                "wall_total_s": float(tot_s) if (tot_s is not None and math.isfinite(float(tot_s))) else None,
                "wall_total_min": (
                    float(tot_s) / 60.0 if (tot_s is not None and math.isfinite(float(tot_s))) else None
                ),
                "step_wall_seconds": sw,
                "peak_rss_kb": s.get("peak_rss_kb"),
            }
        )

    if total_refit_desyncs != 0 and raise_on_desync:
        raise RuntimeError(
            f"Refit cursor desync detected in {batch_label}: total_refit_desyncs={total_refit_desyncs}"
        )
    if expected_events is not None and not allow_partial and total_events != expected_events:
        raise RuntimeError(
            f"Event coverage mismatch in {batch_label}: got {total_events}, expected {expected_events}"
        )

    # Concatenate tracks_s13 and build explicit contiguous shard_idx array
    t_keys = sorted(set.intersection(*(set(p["tracks"].keys()) for p in parts)))
    tracks = {k: np.concatenate([p["tracks"][k] for p in parts]) for k in t_keys}
    shard_idx_arr = np.concatenate(
        [
            np.full(int(p["tracks"]["source_entry"].size), idx, dtype=np.int32)
            for idx, p in enumerate(parts)
        ]
    )
    tracks["shard_idx"] = shard_idx_arr

    # Strict zero-duplicate EventKey verification on BOTH (shard_id, entry) and (shard_hash, entry)
    n_track_rows = verify_stage14_event_keys(
        shard_idx_arr,
        tracks["shard_hash"],
        tracks["source_entry"],
        tracks["arm_id"],
        tracks["stage"],
        shard_id_by_index=shard_id_list,
        context_label=f"{batch_label}/tracks_s13",
    )

    hit_parts = [p["hits"] for p in parts if p["hits"]]
    hits: dict[str, np.ndarray] = {}
    if hit_parts:
        h_keys = sorted(set.intersection(*(set(h.keys()) for h in hit_parts)))
        hits = {k: np.concatenate([h[k] for h in hit_parts]) for k in h_keys}
        if "du_hit_mc_mm" in hits and "du_hit_check_mm" in hits:
            diff_arr = np.abs(hits["du_hit_mc_mm"] - hits["du_hit_check_mm"])
            fin_d = diff_arr[np.isfinite(diff_arr)]
            if fin_d.size > 0:
                max_sign_check_mm = max(max_sign_check_mm, float(np.max(fin_d)))

    crlb: dict[str, np.ndarray] = {}
    if all(p["embedded_crlb"] for p in parts):
        c_keys = sorted(set.intersection(*(set(p["embedded_crlb"].keys()) for p in parts)))
        crlb = {k: np.concatenate([p["embedded_crlb"][k] for p in parts]) for k in c_keys}

    return {
        "batch_label": batch_label,
        "n_shards": len(parts),
        "expected_shards": len(expected_shards) if expected_shards is not None else None,
        "missing_shards": missing_shards,
        "extra_shards": extra_shards,
        "shard_ids": shard_id_list,
        "shard_roots": [p["root_path"] for p in parts],
        "total_events": total_events,
        "expected_events": expected_events,
        "n_track_rows": n_track_rows,
        "n_hit_rows": int(hits["source_entry"].size) if "source_entry" in hits else 0,
        "has_n_ift": all(bool(p["has_n_ift"]) for p in parts),
        "arm_id_map": arm_id_map,
        "duplicate_event_keys": 0,
        "refit_cursor_desyncs": total_refit_desyncs,
        "max_sign_check_diff_mm": max_sign_check_mm,
        "walltimes_by_shard": walltimes_by_shard,
        "tracks": tracks,
        "hits": hits,
        "crlb": crlb,
    }


def extract_lightweight_hit_counts_from_shards(
    batch_dir: Path,
    *,
    workers: int = 8,
) -> dict[str, dict[str, dict[str, float | int | None]]]:
    """Fast lightweight extraction of `(n_meas, n_ift, n_outliers, n_holes, chi2_ndof)` means/medians
    from frozen Stage 13 shards (`S13-B1` / `S13-B2`) with ZERO re-bootstrapping."""
    if not batch_dir.is_dir():
        return {}
    batch = load_stage14_gun_batch(
        batch_dir,
        f"lightweight_{batch_dir.name}",
        workers=workers,
        allow_partial=True,
        read_hits=False,
        raise_on_desync=False,
    )
    tracks = batch["tracks"]
    arm_id_map: Mapping[int, str] = batch["arm_id_map"]
    beam_p = tracks["beam_p_GeV"].astype(np.float64)
    arm_ids = tracks["arm_id"].astype(np.int32)
    stages = tracks["stage"].astype(np.int32)
    good = (
        tracks["has_track"].astype(bool)
        & (tracks["purity"].astype(np.float64) >= 0.70)
        & tracks["is_good95"].astype(bool)
        & np.isfinite(tracks["res_qop_norm"].astype(np.float64))
    )
    n_meas = tracks["n_meas"].astype(np.float64)
    n_out = tracks["n_outliers"].astype(np.float64)
    n_holes = tracks["n_holes"].astype(np.float64) if "n_holes" in tracks else None
    chi2_ndof = tracks["chi2_ndof"].astype(np.float64) if "chi2_ndof" in tracks else None
    n_ift = tracks["n_ift"].astype(np.float64) if batch["has_n_ift"] else None

    out: dict[str, dict[str, dict[str, float | int | None]]] = {}
    energies = sorted(float(e) for e in np.unique(beam_p))
    pairs = sorted({(int(a), int(s)) for a, s in zip(arm_ids, stages)})
    for aid, sid in pairs:
        aname = arm_id_map.get(aid, f"arm_{aid}")
        sname = STAGE_ID_TO_NAME.get(sid, f"stage_{sid}")
        key = f"{aname}__{sname}"
        out[key] = {}
        m_as = (arm_ids == aid) & (stages == sid) & good
        for energy in energies:
            m = m_as & np.isclose(beam_p, energy)
            n_sel = int(np.sum(m))
            if n_sel == 0:
                continue
            rec: dict[str, float | int | None] = {
                "n_selected": n_sel,
                "n_meas_mean": float(np.mean(n_meas[m])),
                "n_meas_median": float(np.median(n_meas[m])),
                "n_outliers_mean": float(np.mean(n_out[m])),
                "n_outliers_median": float(np.median(n_out[m])),
                "n_holes_mean": float(np.mean(n_holes[m])) if n_holes is not None else None,
                "chi2_ndof_median": (
                    float(np.median(chi2_ndof[m][np.isfinite(chi2_ndof[m])]))
                    if (chi2_ndof is not None and np.any(np.isfinite(chi2_ndof[m])))
                    else None
                ),
            }
            if n_ift is not None:
                v_ift = n_ift[m]
                rec["n_ift_mean"] = float(np.mean(v_ift))
                rec["n_ift_median"] = float(np.median(v_ift))
                rec["n_ift_gt0_frac"] = float(np.mean(v_ift > 0.0))
                rec["n_ift_zero_frac"] = float(np.mean(v_ift == 0.0))
            else:
                rec["n_ift_mean"] = None
                rec["n_ift_median"] = None
                rec["n_ift_gt0_frac"] = None
                rec["n_ift_zero_frac"] = None
            out[key][f"{energy:.0f}"] = rec
    return out


# ---------------------------------------------------------------------------
# Stage 14 Stratum Evaluation (Reusing Stage 13 Exact Primitives + Hit/Grid Stats)
# ---------------------------------------------------------------------------


def _is_4st_arm_name(arm_name: str) -> bool:
    return "4st" in arm_name.lower()


def _grid_crlb_for_arm(
    crlb_grid: Mapping[str, Any] | None,
    arm_name: str,
    beam_p_gev: float,
) -> dict[str, float | None]:
    """Interpolate aperture CRLB curves (`L2a_ACTS`, `L2a_G4`, `L2b_width`, `L2b_sandwich`) for an arm."""
    if not crlb_grid:
        return {}
    block_key = "4st_pb" if _is_4st_arm_name(arm_name) else "3st"
    out: dict[str, float | None] = {}
    for cname in ("L2a_ACTS", "L2a_G4", "L2b_global", "L2b_width", "L2b_sandwich"):
        v = _extract_grid_curve_value(crlb_grid, [block_key, "aperture", cname], beam_p_gev)
        if v is None and block_key == "4st_pb" and cname == "L2b_width":
            v = _extract_grid_curve_value(crlb_grid, ["curves_rel_qop", "L2b_width_4st_pb"], beam_p_gev)
        elif v is None and block_key == "3st":
            v = _extract_grid_curve_value(crlb_grid, ["curves_rel_qop", f"{cname}_3st"], beam_p_gev)
        out[cname] = v
    return out


def compute_unpaired_ratio_ci(
    num_ci: Mapping[str, Any] | None,
    den_ci: Mapping[str, Any] | None,
) -> dict[str, float | None]:
    """Exact log-normal delta-method 95% CI for ratio `A / B` of two independent positive estimates."""
    empty = {"value": None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}
    if not num_ci or not den_ci:
        return empty
    vn = num_ci.get("value")
    vd = den_ci.get("value")
    if vn is None or vd is None or not (math.isfinite(float(vn)) and math.isfinite(float(vd))):
        return empty
    fn, fd = float(vn), float(vd)
    if fn <= 0.0 or fd <= 0.0:
        return empty
    ratio = fn / fd
    sn = num_ci.get("se")
    sd = den_ci.get("se")
    if sn is None or sd is None or not (math.isfinite(float(sn)) and math.isfinite(float(sd))):
        return {"value": ratio, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}
    rel_var = (float(sn) / fn) ** 2 + (float(sd) / fd) ** 2
    rel_se = math.sqrt(max(0.0, rel_var))
    se_r = ratio * rel_se
    ci_lo = ratio * math.exp(-Z_95 * rel_se)
    ci_hi = ratio * math.exp(+Z_95 * rel_se)
    return {
        "value": float(ratio),
        "se": float(se_r),
        "ci_lo": float(ci_lo),
        "ci_hi": float(ci_hi),
        "err_lo": float(max(0.0, ratio - ci_lo)),
        "err_hi": float(max(0.0, ci_hi - ratio)),
    }


def compute_unpaired_metric_ratio_record(
    num_rec: Mapping[str, Any],
    den_rec: Mapping[str, Any],
    beam_p_gev: float,
) -> dict[str, Any]:
    """Compute unpaired ratio record matching `compute_paired_ratio_ci` schema."""
    num_res = num_rec.get("res_qop", {})
    den_res = den_rec.get("res_qop", {})
    return {
        "beam_p_GeV": float(beam_p_gev),
        "paired": False,
        "n_num": int(num_rec.get("n_selected", 0)),
        "n_den": int(den_rec.get("n_selected", 0)),
        "iqr68_ratio": compute_unpaired_ratio_ci(num_res.get("iqr68_half"), den_res.get("iqr68_half")),
        "core_ratio": compute_unpaired_ratio_ci(num_res.get("sigma_core"), den_res.get("sigma_core")),
        "rms_ratio": compute_unpaired_ratio_ci(num_res.get("rms"), den_res.get("rms")),
    }


def _eval_stage14_energy_job(job: tuple[Any, ...]) -> tuple[str, str, dict[str, Any]]:
    (
        key,
        arm_name,
        energy_str,
        sub_tracks,
        sub_crlb,
        n_ev,
        n_fb_all_tracks,
        has_n_ift,
        grid_crlb,
        energy,
        n_boot,
        seed,
    ) = job
    n_sel = int(sub_tracks["res_qop_norm"].size)
    all_true = np.ones(n_sel, dtype=bool)
    rec = evaluate_stratum_metrics(
        sub_tracks,
        sub_crlb,
        all_true,
        n_total_events=n_ev,
        beam_p_gev=energy,
        n_boot=n_boot,
        seed=seed,
    )

    # Enrich with exact measurement/IFT/outlier/hole/chi2 telemetry
    rec["n_refit_fallback_all_tracks"] = int(n_fb_all_tracks)
    if n_sel > 0:
        nm = sub_tracks["n_meas"].astype(np.float64)
        no = sub_tracks["n_outliers"].astype(np.float64)
        rec["n_meas_mean"] = float(np.mean(nm))
        rec["n_meas_median"] = float(np.median(nm))
        rec["n_outliers_mean"] = float(np.mean(no))
        rec["n_outliers_median"] = float(np.median(no))
        if "n_holes" in sub_tracks:
            nh = sub_tracks["n_holes"].astype(np.float64)
            rec["n_holes_mean"] = float(np.mean(nh))
            rec["n_holes_median"] = float(np.median(nh))
        else:
            rec["n_holes_mean"] = None
            rec["n_holes_median"] = None
        if "chi2_ndof" in sub_tracks:
            c2 = sub_tracks["chi2_ndof"].astype(np.float64)
            c2f = c2[np.isfinite(c2)]
            rec["chi2_ndof_median"] = float(np.median(c2f)) if c2f.size > 0 else None
        else:
            rec["chi2_ndof_median"] = None

        if has_n_ift and "n_ift" in sub_tracks:
            ni = sub_tracks["n_ift"].astype(np.float64)
            valid_ni = ni >= 0.0
            if np.any(valid_ni):
                rec["n_ift_mean"] = float(np.mean(ni[valid_ni]))
                rec["n_ift_median"] = float(np.median(ni[valid_ni]))
                rec["n_ift_gt0_frac"] = float(np.mean(ni[valid_ni] > 0.0))
                rec["n_ift_zero_frac"] = float(np.mean(ni[valid_ni] == 0.0))
            else:
                rec["n_ift_mean"] = rec["n_ift_median"] = rec["n_ift_gt0_frac"] = rec["n_ift_zero_frac"] = None
        else:
            rec["n_ift_mean"] = rec["n_ift_median"] = rec["n_ift_gt0_frac"] = rec["n_ift_zero_frac"] = None
    else:
        for k in (
            "n_meas_mean",
            "n_meas_median",
            "n_outliers_mean",
            "n_outliers_median",
            "n_holes_mean",
            "n_holes_median",
            "chi2_ndof_median",
            "n_ift_mean",
            "n_ift_median",
            "n_ift_gt0_frac",
            "n_ift_zero_frac",
        ):
            rec[k] = None

    # mu+/mu- resolution ratio
    rec["mu_pos_over_neg_iqr68"] = compute_unpaired_ratio_ci(
        rec.get("res_qop_mup", {}).get("iqr68_half"),
        rec.get("res_qop_mum", {}).get("iqr68_half"),
    )

    # Grid-based CRLB telemetry (always attached; serves as fallback when per-track CRLB is skipped)
    if grid_crlb:
        g_2bw = grid_crlb.get("L2b_width")
        g_2a = grid_crlb.get("L2a_ACTS")
        rec["grid_crlb"] = dict(grid_crlb)
        rec["grid_eta_2bw"] = {
            "iqr68_over_grid_l2b_width": _compute_ratio_vs_scalar_ci(rec["res_qop"]["iqr68_half"], g_2bw),
            "core_over_grid_l2b_width": _compute_ratio_vs_scalar_ci(rec["res_qop"]["sigma_core"], g_2bw),
            "rms_over_grid_l2b_width": _compute_ratio_vs_scalar_ci(rec["res_qop"]["rms"], g_2bw),
        }
        rec["grid_kappa_kf"] = {
            "mean_kf_over_grid_l2a_acts": _compute_ratio_vs_scalar_ci(rec["kf_rel_err_mean"], g_2a),
            "median_kf_over_grid_l2a_acts": (
                float(rec["kf_rel_err_median"] / g_2a)
                if (rec.get("kf_rel_err_median") is not None and g_2a is not None and g_2a > 0.0)
                else None
            ),
        }
    else:
        rec["grid_crlb"] = {}
        rec["grid_eta_2bw"] = {}
        rec["grid_kappa_kf"] = {}

    return key, energy_str, rec


def analyze_stage14_batch_arms(
    batch: Mapping[str, Any],
    *,
    crlb_grid: Mapping[str, Any] | None = None,
    n_boot: int = 10000,
    seed: int = 14200,
    workers: int = 8,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Parallel 10k-bootstrap Golden-Sanity evaluation for every `(arm, stage, beam_p)` in a batch."""
    tracks = batch["tracks"]
    crlb = batch["crlb"]
    arm_id_map: Mapping[int, str] = batch["arm_id_map"]
    has_n_ift = bool(batch.get("has_n_ift", False))

    beam_p = tracks["beam_p_GeV"].astype(np.float64)
    arm_ids = tracks["arm_id"].astype(np.int32)
    stages = tracks["stage"].astype(np.int32)
    has_trk = tracks["has_track"].astype(bool)
    refit_ok = tracks["refit_ok"].astype(bool)
    is_g95 = tracks["is_good95"].astype(bool)
    purity = tracks["purity"].astype(np.float64)
    res_fin = np.isfinite(tracks["res_qop_norm"].astype(np.float64))

    energies = sorted(float(e) for e in np.unique(beam_p))
    arm_stage_pairs = sorted({(int(a), int(s)) for a, s in zip(arm_ids, stages)})

    results: dict[str, Any] = {}
    hists: dict[str, Any] = {}
    jobs: list[tuple[Any, ...]] = []

    slice_cols = (
        "shard_hash",
        "source_entry",
        "res_qop_norm",
        "pull_qop_true",
        "q_true",
        "q_reco",
        "qop_fit",
        "qop_truth_GeVinv",
        "err_qop_fit",
        "p_truth_GeV",
        "refit_ok",
        "n_meas",
        "n_outliers",
        "n_holes",
        "chi2_ndof",
        "n_ift",
    )

    for idx_as, (aid, sid) in enumerate(arm_stage_pairs):
        aname = arm_id_map.get(aid, f"arm_{aid}")
        sname = STAGE_ID_TO_NAME.get(sid, f"stage_{sid}")
        key = f"{aname}__{sname}"
        results[key] = {
            "arm_id": aid,
            "arm_name": aname,
            "stage_id": sid,
            "stage_name": sname,
            "energies_GeV": [],
            "by_energy": {},
        }
        m_as = (arm_ids == aid) & (stages == sid)
        for idx_e, energy in enumerate(energies):
            m_e = m_as & np.isclose(beam_p, energy)
            n_ev = int(np.sum(m_e))
            if n_ev == 0:
                continue
            m_g95 = m_e & has_trk & (purity >= 0.70) & is_g95 & res_fin
            n_fb_all = int(np.sum(m_e & has_trk & (~refit_ok)))
            sub_t = {c: tracks[c][m_g95] for c in slice_cols if c in tracks}
            sub_c = {
                c: crlb[c][m_g95]
                for c in CRLB_PER_TRACK_BRANCHES
                if c in crlb and crlb[c].size > 0
            }
            g_crlb = _grid_crlb_for_arm(crlb_grid, aname, energy)
            jobs.append(
                (
                    key,
                    aname,
                    f"{energy:.0f}",
                    sub_t,
                    sub_c,
                    n_ev,
                    n_fb_all,
                    has_n_ift,
                    g_crlb,
                    energy,
                    n_boot,
                    seed + idx_as * 500 + idx_e * 25,
                )
            )
            if aname in ("rot_4st_fwd", "unrot_4st_fwd", "rot_4st_bwd", "rot_3st_fwd_paired", "rot_3st_fwd") and sid in (0, 1, 2):
                hists[f"{batch['batch_label']}_{key}_p{energy:.0f}_res_qop"] = make_hist_record(
                    tracks["res_qop_norm"][m_g95], -1.0, 1.0, 100
                )
                hists[f"{batch['batch_label']}_{key}_p{energy:.0f}_pull_qop"] = make_hist_record(
                    tracks["pull_qop_true"][m_g95], -6.0, 6.0, 120
                )

    if workers > 1 and len(jobs) > 1:
        mp_ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), mp_context=mp_ctx) as pool:
            completed = list(pool.map(_eval_stage14_energy_job, jobs))
    else:
        completed = [_eval_stage14_energy_job(j) for j in jobs]

    for key, energy_str, rec in completed:
        results[key]["by_energy"][energy_str] = rec
    for key in results:
        results[key]["energies_GeV"] = sorted(float(k) for k in results[key]["by_energy"].keys())

    return results, hists


# ---------------------------------------------------------------------------
# Parallel Event-Level Paired & Unpaired Ratio Engine (Closing Stage 13 Gap A6!)
# ---------------------------------------------------------------------------


def _eval_paired_ratio_job(
    job: tuple[str, str, float, np.ndarray, np.ndarray, int, int],
) -> tuple[str, str, dict[str, Any]]:
    ratio_key, energy_str, energy, res_num, res_den, n_boot, seed = job
    rec = compute_paired_ratio_ci(res_num, res_den, n_boot=n_boot, seed=seed)
    rec["beam_p_GeV"] = float(energy)
    rec["paired"] = True
    return ratio_key, energy_str, rec


def analyze_stage14_paired_ratios(
    batch_4st: Mapping[str, Any],
    *,
    s13_summary: Mapping[str, Any] | None = None,
    s14_4st_arms: Mapping[str, Any] | None = None,
    crlb_grid: Mapping[str, Any] | None = None,
    n_boot: int = 10000,
    seed: int = 14800,
    workers: int = 8,
) -> dict[str, Any]:
    """Compute all Stage 14 paired & unpaired ratios in parallel across `--workers` cores.

    Includes:
      - `rot_over_unrot_3st_kf` (reused from frozen `S13-B1` summary)
      - `rot_over_unrot_3st_ckf` (reused from frozen `S13-B1` summary)
      - `rot_over_unrot_4st_kf` (paired event-by-event on `S14-B1`)
      - `rot_over_unrot_4st_ckf` (paired event-by-event pre-refit CKF on `S14-B1` — closes Stage 13 gap A6!)
      - `fourst_over_threest_rot_kf` (paired event-by-event via `rot_3st_fwd_paired` on `S14-B1`)
      - `fourst_over_threest_rot_kf_paired` (explicit alias of paired `4ST/3ST`)
      - `fourst_over_threest_rot_kf_unpaired` (independent `S14-B1 / S13-B1` across all 14 energies)
      - `fourst_over_threest_unrot_kf` (independent `S14-B1 unrot / S13-B1 unrot` across all 14 energies)
      - `fourst_over_threest_crlb` (exact theoretical `4st_pb / 3st` ratio on dense grid + 14 energies)
      - `bwd_over_fwd_4st_kf` (paired event-by-event on `S14-B1`)
      - `merge_over_fwd_4st_kf` (paired event-by-event on `S14-B1`)
      - `kf_over_ckf_4st_rot`, `kf_over_ckf_4st_unrot`, `fourst_merge_over_threest_rot_kf_paired`,
        `fourst_bwd_over_threest_rot_kf_paired`
    """
    tracks = batch_4st["tracks"]
    n2i = {v: k for k, v in batch_4st["arm_id_map"].items()}
    beam_p = tracks["beam_p_GeV"].astype(np.float64)
    arm_ids = tracks["arm_id"].astype(np.int32)
    stages = tracks["stage"].astype(np.int32)
    good = (
        tracks["has_track"].astype(bool)
        & (tracks["purity"].astype(np.float64) >= 0.70)
        & tracks["is_good95"].astype(bool)
        & np.isfinite(tracks["res_qop_norm"].astype(np.float64))
    )
    energies = sorted(float(e) for e in np.unique(beam_p))

    pair_specs: list[tuple[str, str, int, str, int, int]] = [
        ("rot_over_unrot_4st_kf", "rot_4st_fwd", 1, "unrot_4st_fwd", 1, 100),
        ("rot_over_unrot_4st_ckf", "rot_4st_fwd", 0, "unrot_4st_fwd", 0, 200),
        ("fourst_over_threest_rot_kf_paired", "rot_4st_fwd", 1, "rot_3st_fwd_paired", 1, 300),
        ("bwd_over_fwd_4st_kf", "rot_4st_bwd", 1, "rot_4st_fwd", 1, 400),
        ("merge_over_fwd_4st_kf", "rot_4st_fwd", 2, "rot_4st_fwd", 1, 500),
        ("kf_over_ckf_4st_rot", "rot_4st_fwd", 1, "rot_4st_fwd", 0, 600),
        ("kf_over_ckf_4st_unrot", "unrot_4st_fwd", 1, "unrot_4st_fwd", 0, 700),
        ("fourst_merge_over_threest_rot_kf_paired", "rot_4st_fwd", 2, "rot_3st_fwd_paired", 1, 800),
        ("fourst_bwd_over_threest_rot_kf_paired", "rot_4st_bwd", 1, "rot_3st_fwd_paired", 1, 900),
        ("fourst_ckf_over_threest_ckf_paired", "rot_4st_fwd", 0, "rot_3st_fwd_paired", 0, 1000),
    ]

    out: dict[str, Any] = {}
    jobs: list[tuple[str, str, float, np.ndarray, np.ndarray, int, int]] = []

    for rkey, arm_num, st_num, arm_den, st_den, s_off in pair_specs:
        if arm_num not in n2i or arm_den not in n2i:
            out[rkey] = {"present": False}
            continue
        an, ad = n2i[arm_num], n2i[arm_den]
        out[rkey] = {
            "present": True,
            "paired": True,
            "numerator": f"{arm_num}__{STAGE_ID_TO_NAME[st_num]}",
            "denominator": f"{arm_den}__{STAGE_ID_TO_NAME[st_den]}",
            "by_energy": {},
        }
        for ie, energy in enumerate(energies):
            mn = (arm_ids == an) & (stages == st_num) & np.isclose(beam_p, energy) & good
            md = (arm_ids == ad) & (stages == st_den) & np.isclose(beam_p, energy) & good
            in_, id_ = _pair_arm_rows(tracks, mn, md)
            if in_.size < 5:
                continue
            jobs.append(
                (
                    rkey,
                    f"{energy:.0f}",
                    energy,
                    tracks["res_qop_norm"][in_].astype(np.float64),
                    tracks["res_qop_norm"][id_].astype(np.float64),
                    n_boot,
                    seed + s_off + ie,
                )
            )

    if workers > 1 and len(jobs) > 1:
        mp_ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), mp_context=mp_ctx) as pool:
            completed = list(pool.map(_eval_paired_ratio_job, jobs))
    else:
        completed = [_eval_paired_ratio_job(j) for j in jobs]

    for rkey, estr, rec in completed:
        out[rkey]["by_energy"][estr] = rec

    # Primary alias matching brief key name
    out["fourst_over_threest_rot_kf"] = out["fourst_over_threest_rot_kf_paired"]

    # Reuse frozen S13-B1 3-ST paired ratios
    s13_paired = (s13_summary or {}).get("paired_ratios", {})
    for k3 in ("rot_over_unrot_3st_kf", "rot_over_unrot_3st_ckf", "kf_over_ckf_3st_rot", "merge_over_fwd_3st_rot"):
        if k3 in s13_paired:
            out[k3] = s13_paired[k3]
        else:
            out[k3] = {"present": False}

    # Unpaired cross-batch ratios (S14-B1 / frozen S13-B1)
    s13_3st = (s13_summary or {}).get("prong_b_3st", {})
    if s14_4st_arms is not None:
        for out_key, arm4, arm3 in (
            ("fourst_over_threest_rot_kf_unpaired", "rot_4st_fwd__post_refit_ckf1", "rot_3st_fwd__post_refit_ckf1"),
            ("fourst_over_threest_unrot_kf", "unrot_4st_fwd__post_refit_ckf1", "unrot_3st_fwd__post_refit_ckf1"),
        ):
            e4 = s14_4st_arms.get(arm4, {}).get("by_energy", {})
            e3 = s13_3st.get(arm3, {}).get("by_energy", {})
            common_e = sorted(set(e4.keys()) & set(e3.keys()), key=lambda s: float(s))
            by_e: dict[str, Any] = {}
            for ek in common_e:
                by_e[ek] = compute_unpaired_metric_ratio_record(e4[ek], e3[ek], float(ek))
            out[out_key] = {
                "present": bool(by_e),
                "paired": False,
                "numerator": f"S14-B1:{arm4}",
                "denominator": f"S13-B1:{arm3}",
                "by_energy": by_e,
            }

    # Exact theoretical CRLB 4ST / 3ST ratio on both dense grid and discrete 14 energies
    if crlb_grid:
        p_grid = crlb_grid.get("p_grid_GeV") or crlb_grid.get("energies_GeV") or []
        dense_ratios: dict[str, list[float | None]] = {}
        by_e_crlb: dict[str, dict[str, float | None]] = {}
        for cname in ("L2a_G4", "L2a_ACTS", "L2b_width", "L2b_sandwich"):
            c4 = crlb_grid.get("4st_pb", {}).get("aperture", {}).get(cname)
            c3 = crlb_grid.get("3st", {}).get("aperture", {}).get(cname)
            if c4 and c3 and len(c4) == len(c3):
                dense_ratios[cname] = [
                    float(v4 / v3) if (v3 is not None and v4 is not None and float(v3) > 0.0) else None
                    for v4, v3 in zip(c4, c3)
                ]
        for p in ENERGIES_14PT_GEV:
            pk = f"{p:.0f}"
            row: dict[str, float | None] = {"beam_p_GeV": float(p)}
            for cname in ("L2a_G4", "L2a_ACTS", "L2b_width", "L2b_sandwich"):
                v4 = _extract_grid_curve_value(crlb_grid, ["4st_pb", "aperture", cname], p)
                v3 = _extract_grid_curve_value(crlb_grid, ["3st", "aperture", cname], p)
                row[cname] = float(v4 / v3) if (v4 is not None and v3 is not None and v3 > 0.0) else None
            by_e_crlb[pk] = row
        out["fourst_over_threest_crlb"] = {
            "present": True,
            "label": "[THEORETICAL BOUND] 4ST(IFT+Pb) / 3ST CRLB Ratio",
            "p_grid_GeV": [float(x) for x in p_grid],
            "dense_ratios": dense_ratios,
            "by_energy": by_e_crlb,
        }
    else:
        out["fourst_over_threest_crlb"] = {"present": False}

    return out


# ---------------------------------------------------------------------------
# 6-Curve Hero Table & Before-vs-After Delta Builder
# ---------------------------------------------------------------------------


def _select_primary_eta_node(rec: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    """Select preferred `eta_2bw` node: per-track `crlb_2b_width_g4_qop` > `crlb_2b_width_qop` > grid."""
    eta_map = rec.get("eta_crlb") or {}
    for ck in ("crlb_2b_width_g4_qop", "crlb_2b_width_qop", "crlb_2b_global_qop"):
        node = eta_map.get(ck)
        if node and (
            node.get("iqr68_over_median_crlb", {}).get("value") is not None
            or node.get("iqr68_over_rms_crlb", {}).get("value") is not None
        ):
            return dict(node), f"per_track:{ck}"
    g_eta = rec.get("grid_eta_2bw") or {}
    if g_eta and g_eta.get("iqr68_over_grid_l2b_width", {}).get("value") is not None:
        return {
            "iqr68_over_median_crlb": g_eta["iqr68_over_grid_l2b_width"],
            "core_over_median_crlb": g_eta.get("core_over_grid_l2b_width"),
            "rms_over_rms_crlb": g_eta.get("rms_over_grid_l2b_width"),
            "iqr68_over_rms_crlb": g_eta["iqr68_over_grid_l2b_width"],
        }, "grid:L2b_width"
    return {}, "none"


def _select_primary_z_node(rec: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    z_map = rec.get("z_crlb") or {}
    for ck in ("crlb_2b_width_g4_qop", "crlb_2b_width_qop", "crlb_2b_global_qop"):
        node = z_map.get(ck)
        if node and node.get("iqr68_half", {}).get("value") is not None:
            return dict(node), f"per_track:{ck}"
    return {}, "none"


def _select_primary_kappa_node(rec: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    kap = rec.get("kappa_kf") or {}
    if kap and kap.get("mean_per_track_ratio", {}).get("value") is not None:
        return dict(kap), "per_track:crlb_2a_acts_qop"
    gk = rec.get("grid_kappa_kf") or {}
    if gk and gk.get("mean_kf_over_grid_l2a_acts", {}).get("value") is not None:
        return {
            "mean_per_track_ratio": gk["mean_kf_over_grid_l2a_acts"],
            "median_per_track_ratio": gk.get("median_kf_over_grid_l2a_acts"),
            "ratio_of_means": gk["mean_kf_over_grid_l2a_acts"].get("value"),
        }, "grid:L2a_ACTS"
    return {}, "none"


def _extract_curve_point(
    rec: Mapping[str, Any],
    *,
    hit_counts_override: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Flatten one energy record into the canonical 6-curve metric schema."""
    res = rec.get("res_qop", {})
    pull = rec.get("pull_qop", {})
    eta_node, eta_src = _select_primary_eta_node(rec)
    z_node, z_src = _select_primary_z_node(rec)
    kap_node, kap_src = _select_primary_kappa_node(rec)

    def _pick_hit(key: str) -> Any:
        v = rec.get(key)
        if v is not None:
            return v
        if hit_counts_override is not None:
            return hit_counts_override.get(key)
        return None

    mup_iqr = rec.get("res_qop_mup", {}).get("iqr68_half")
    mum_iqr = rec.get("res_qop_mum", {}).get("iqr68_half")
    mu_rat = rec.get("mu_pos_over_neg_iqr68") or compute_unpaired_ratio_ci(mup_iqr, mum_iqr)

    return {
        "beam_p_GeV": float(rec["beam_p_GeV"]),
        "n_events_total": int(rec.get("n_events_total", 0)),
        "n_selected": int(rec.get("n_selected", 0)),
        "iqr68": res.get("iqr68_half"),
        "core3s": res.get("sigma_core"),
        "rms": res.get("rms"),
        "bias": {
            "median": res.get("median"),
            "mean_core": res.get("mean_core"),
            "mean": res.get("mean"),
        },
        "pull": {
            "iqr68": pull.get("iqr68_half"),
            "core3s": pull.get("sigma_core"),
            "rms": pull.get("rms"),
            "median": pull.get("median"),
        },
        "kappa_KF": {
            "source": kap_src,
            "mean": kap_node.get("mean_per_track_ratio"),
            "median": kap_node.get("median_per_track_ratio"),
            "ratio_of_means": kap_node.get("ratio_of_means"),
        },
        "eta_2bw": {
            "source": eta_src,
            "iqr68_over_median": eta_node.get("iqr68_over_median_crlb"),
            "core_over_median": eta_node.get("core_over_median_crlb"),
            "iqr68_over_rms": eta_node.get("iqr68_over_rms_crlb"),
            "rms_over_rms": eta_node.get("rms_over_rms_crlb"),
        },
        "z_2bw": {
            "source": z_src,
            "iqr68": z_node.get("iqr68_half"),
            "core3s": z_node.get("sigma_core"),
            "rms": z_node.get("rms"),
        },
        "one_minus_lambda": rec.get("shrinkage", {}).get("one_minus_lambda_core"),
        "one_minus_lambda_median": rec.get("shrinkage", {}).get("one_minus_lambda_median"),
        "eff": rec.get("efficiency"),
        "n_meas": _pick_hit("n_meas_mean"),
        "n_meas_median": _pick_hit("n_meas_median"),
        "n_ift": _pick_hit("n_ift_mean"),
        "n_ift_median": _pick_hit("n_ift_median"),
        "n_ift_gt0_frac": _pick_hit("n_ift_gt0_frac"),
        "n_outliers": _pick_hit("n_outliers_mean"),
        "n_outliers_median": _pick_hit("n_outliers_median"),
        "qMis": rec.get("charge_misid"),
        "FB": int(rec.get("n_refit_fallback", 0)),
        "FB_all_tracks": rec.get("n_refit_fallback_all_tracks"),
        "mu_pos_iqr68": mup_iqr,
        "mu_neg_iqr68": mum_iqr,
        "mu_pos_over_neg": mu_rat,
    }


def build_six_curve_summary(
    *,
    s13_3st_arms: Mapping[str, Any],
    s14_4st_arms: Mapping[str, Any],
    crlb_grid: Mapping[str, Any] | None,
    s13_b1_hit_counts: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the canonical 6-Curve Gluckstern-Billoir summary table across all 14 energies."""
    p_grid = [float(x) for x in ((crlb_grid or {}).get("p_grid_GeV") or (crlb_grid or {}).get("energies_GeV") or [])]

    def _build_emp(arm_key: str, source_arms: Mapping[str, Any], hc_map: Mapping[str, Any] | None, label: str) -> dict[str, Any]:
        by_e_raw = source_arms.get(arm_key, {}).get("by_energy", {})
        hc_arm = (hc_map or {}).get(arm_key, {})
        by_e: dict[str, Any] = {}
        for p in ENERGIES_14PT_GEV:
            pk = f"{p:.0f}"
            if pk in by_e_raw:
                by_e[pk] = _extract_curve_point(by_e_raw[pk], hit_counts_override=hc_arm.get(pk))
        return {
            "label": label,
            "arm_stage_key": arm_key,
            "energies_GeV": sorted(float(k) for k in by_e.keys()),
            "by_energy": by_e,
        }

    def _build_theory(block_key: str, label: str) -> dict[str, Any]:
        dense = (crlb_grid or {}).get(block_key, {}).get("aperture", {}).get("L2b_width", [])
        by_e: dict[str, Any] = {}
        for p in ENERGIES_14PT_GEV:
            pk = f"{p:.0f}"
            by_e[pk] = {
                "beam_p_GeV": float(p),
                "L2b_width": _extract_grid_curve_value(crlb_grid or {}, [block_key, "aperture", "L2b_width"], p),
                "L2b_sandwich": _extract_grid_curve_value(crlb_grid or {}, [block_key, "aperture", "L2b_sandwich"], p),
                "L2a_G4": _extract_grid_curve_value(crlb_grid or {}, [block_key, "aperture", "L2a_G4"], p),
                "L2a_ACTS": _extract_grid_curve_value(crlb_grid or {}, [block_key, "aperture", "L2a_ACTS"], p),
            }
        return {
            "label": label,
            "is_theory_bound": True,
            "p_grid_GeV": p_grid,
            "dense_L2b_width": [float(v) for v in dense] if dense else [],
            "by_energy": by_e,
        }

    return {
        "frame": "physical_faser_F",
        "observable": "p_truth * sigma(q/p)",
        "energies_14pt_GeV": list(ENERGIES_14PT_GEV),
        "curves": {
            "3st_crlb_l2b_width": _build_theory(
                "3st", "3ST Gluckstern-Billoir Bound [Theory, L2b-width, 18 wafers, L = 2.38 m]"
            ),
            "3st_rot_kf": _build_emp(
                "rot_3st_fwd__post_refit_ckf1",
                s13_3st_arms,
                s13_b1_hit_counts,
                "3ST Calypso Rotated [S13-B1, 39.2k evts]",
            ),
            "3st_unrot_kf": _build_emp(
                "unrot_3st_fwd__post_refit_ckf1",
                s13_3st_arms,
                s13_b1_hit_counts,
                "3ST Calypso Unrotated [--no-geometryRotation]",
            ),
            "4st_crlb_l2b_width": _build_theory(
                "4st_pb", "4ST Gluckstern-Billoir Bound [Theory, L2b-width, 24 wafers + 18.05 X0 Pb, L = 4.29 m]"
            ),
            "4st_rot_kf": _build_emp(
                "rot_4st_fwd__post_refit_ckf1",
                s14_4st_arms,
                None,
                "4ST Calypso Rotated (Fixed IFT + Pb) [S14-B1, 43.4k evts]",
            ),
            "4st_unrot_kf": _build_emp(
                "unrot_4st_fwd__post_refit_ckf1",
                s14_4st_arms,
                None,
                "4ST Calypso Unrotated (Fixed IFT + Pb, --no-geometryRotation)",
            ),
        },
    }


def build_4st_before_vs_after(
    *,
    s13_4st_before_arms: Mapping[str, Any],
    s14_4st_after_arms: Mapping[str, Any],
    s13_b2_hit_counts: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Exact Before (`S13-B2`, `17d5d485`) vs After (`S14-B1`, `exp/stage14-4st-fix`) deltas."""
    arm_keys = (
        "rot_4st_fwd__post_refit_ckf1",
        "rot_4st_bwd__post_refit_ckf1",
        "rot_4st_fwd__merge_ckf1",
        "rot_4st_fwd__pre_refit_ckf",
        "unrot_4st_fwd__post_refit_ckf1",
        "unrot_4st_fwd__pre_refit_ckf",
    )
    out: dict[str, Any] = {"arms": {}}
    for ak in arm_keys:
        bef_e = s13_4st_before_arms.get(ak, {}).get("by_energy", {})
        aft_e = s14_4st_after_arms.get(ak, {}).get("by_energy", {})
        hc_bef = (s13_b2_hit_counts or {}).get(ak, {})
        all_e = sorted(set(bef_e.keys()) | set(aft_e.keys()), key=lambda s: float(s))
        by_e: dict[str, Any] = {}
        for ek in all_e:
            b_pt = _extract_curve_point(bef_e[ek], hit_counts_override=hc_bef.get(ek)) if ek in bef_e else None
            a_pt = _extract_curve_point(aft_e[ek]) if ek in aft_e else None
            iqr_ratio_after_over_before = (
                compute_unpaired_ratio_ci(a_pt["iqr68"], b_pt["iqr68"])
                if (a_pt is not None and b_pt is not None)
                else None
            )
            delta_eff_pp = None
            if (
                a_pt is not None
                and b_pt is not None
                and a_pt["eff"].get("rate") is not None
                and b_pt["eff"].get("rate") is not None
            ):
                delta_eff_pp = float((a_pt["eff"]["rate"] - b_pt["eff"]["rate"]) * 100.0)
            by_e[ek] = {
                "beam_p_GeV": float(ek),
                "before_17d5d485": b_pt,
                "after_stage14": a_pt,
                "iqr68_after_over_before": iqr_ratio_after_over_before,
                "delta_eff_pp": delta_eff_pp,
            }
        out["arms"][ak] = {"by_energy": by_e}
    return out


# ---------------------------------------------------------------------------
# Exact 4-ST Multiplicative Waterfall (`L0 -> L1 -> L2a_G4 -> L2b_width -> L2b_sandwich -> L3`)
# ---------------------------------------------------------------------------


def compute_4st_waterfall_decomposition(
    *,
    p_gev: float,
    regime_label: str,
    sigma_l0_4st: float,
    sigma_l1_4st_pb: float,
    sigma_l2a_g4: float,
    sigma_l2a_acts: float | None,
    sigma_l2b_width: float,
    sigma_l2b_sandwich: float,
    sigma_emp_iqr68: float,
    sigma_emp_core: float,
    sigma_emp_rms: float,
) -> dict[str, Any]:
    """Exact 5-step (6-anchor) 4-ST multiplicative waterfall with verified product closure `< 1e-12`."""
    anchors = [
        ("L0_4st_uniform", "L0 Uniform 4ST\n(M=24, B=0.482T, L=4.29m)", float(sigma_l0_4st)),
        ("L1_4st_pb", "L1 4ST Clustered\n+ 18.05 X0 Pb", float(sigma_l1_4st_pb)),
        ("L2a_G4", "L2a Exact 3D Field\n& G4 Material", float(sigma_l2a_g4)),
        ("L2b_width", "L2b 2-Strip Charge\nSharing (Width)", float(sigma_l2b_width)),
        ("L2b_sandwich", "L2b Misspecified-KF\nSandwich", float(sigma_l2b_sandwich)),
        ("L3_calypso_4st_fixed", "L3 Calypso 4ST Fixed\n(IQR68/2)", float(sigma_emp_iqr68)),
    ]
    for name, _, val in anchors:
        if not math.isfinite(val) or val <= 0.0:
            raise ValueError(f"Non-positive 4-ST waterfall anchor {name}={val} at p={p_gev} GeV")

    steps: list[dict[str, Any]] = []
    prod_iqr = 1.0
    for i in range(1, len(anchors)):
        prev_key, _, v_prev = anchors[i - 1]
        cur_key, cur_lbl, v_cur = anchors[i]
        factor = v_cur / v_prev
        prod_iqr *= factor
        steps.append(
            {
                "step_index": i,
                "from_stage": prev_key,
                "to_stage": cur_key,
                "label": cur_lbl,
                "value_before": v_prev,
                "value_after": v_cur,
                "factor": float(factor),
                "pct_change": float((factor - 1.0) * 100.0),
            }
        )

    prefix_prod = float(sigma_l2b_sandwich / sigma_l0_4st)
    f_last_iqr = float(sigma_emp_iqr68 / sigma_l2b_sandwich)
    f_last_core = float(sigma_emp_core / sigma_l2b_sandwich)
    f_last_rms = float(sigma_emp_rms / sigma_l2b_sandwich)

    target_iqr = float(sigma_emp_iqr68 / sigma_l0_4st)
    target_core = float(sigma_emp_core / sigma_l0_4st)
    target_rms = float(sigma_emp_rms / sigma_l0_4st)

    err_iqr = abs(prod_iqr - target_iqr)
    err_core = abs(prefix_prod * f_last_core - target_core)
    err_rms = abs(prefix_prod * f_last_rms - target_rms)
    if max(err_iqr, err_core, err_rms) > 1.0e-12:
        raise AssertionError(
            f"4-ST waterfall product identity violated at p={p_gev}: "
            f"errs=({err_iqr}, {err_core}, {err_rms})"
        )

    return {
        "p_GeV": float(p_gev),
        "regime": regime_label,
        "units": "dimensionless p * sigma(q/p)",
        "anchors": [{"key": k, "label": lbl, "value": v} for k, lbl, v in anchors],
        "steps": steps,
        "l2a_acts_over_g4_ratio": (
            float(sigma_l2a_acts / sigma_l2a_g4)
            if (sigma_l2a_acts is not None and math.isfinite(sigma_l2a_acts) and sigma_l2a_acts > 0.0)
            else None
        ),
        "estimators_final": {
            "iqr68_half": {
                "value": float(sigma_emp_iqr68),
                "final_step_factor": f_last_iqr,
                "product_all_factors": float(prod_iqr),
                "target_emp_over_l0": target_iqr,
                "closure_abs_diff": float(err_iqr),
            },
            "sigma_core": {
                "value": float(sigma_emp_core),
                "final_step_factor": f_last_core,
                "product_all_factors": float(prefix_prod * f_last_core),
                "target_emp_over_l0": target_core,
                "closure_abs_diff": float(err_core),
            },
            "rms": {
                "value": float(sigma_emp_rms),
                "final_step_factor": f_last_rms,
                "product_all_factors": float(prefix_prod * f_last_rms),
                "target_emp_over_l0": target_rms,
                "closure_abs_diff": float(err_rms),
            },
        },
    }


def build_4st_waterfalls(
    s14_4st_arms: Mapping[str, Any],
    crlb_grid: Mapping[str, Any] | None,
    *,
    regime_specs: Sequence[tuple[str, float, str]] = (
        ("pb_screened_15GeV", 15.0, "Pb-Screened Low-p Regime (p = 15 GeV)"),
        ("ms_dominated_60GeV", 60.0, "MS-Dominated Regime (p = 60 GeV)"),
        ("meas_dominated_2000GeV", 2000.0, "Measurement-Dominated Regime (p = 2000 GeV)"),
    ),
) -> dict[str, Any]:
    """Construct exact 4-ST waterfalls (`15 GeV`, `60 GeV`, `2000 GeV`) on `rot_4st_fwd__post_refit_ckf1`."""
    kf_by_e = s14_4st_arms.get("rot_4st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    if not kf_by_e:
        return {"present": False, "regimes": {}}

    regimes: dict[str, Any] = {}
    for rkey, p_gev, rlabel in regime_specs:
        pk = f"{p_gev:.0f}"
        rec = kf_by_e.get(pk)
        if not rec:
            continue
        emp_iqr = rec.get("res_qop", {}).get("iqr68_half", {}).get("value")
        emp_core = rec.get("res_qop", {}).get("sigma_core", {}).get("value")
        emp_rms = rec.get("res_qop", {}).get("rms", {}).get("value")
        if None in (emp_iqr, emp_core, emp_rms):
            continue

        l0_4st = eval_level0_gluckstern(
            p_gev,
            m_planes=24,
            b_t=B_EFF_4ST_T,
            l_m=L_4ST_M,
            x_tot_x0=X_TOT_4ST_NO_PB_X0,
            sigma_y_um=SIGMA_PITCH_UM,
        )["total"]

        l1_4st_pb = (
            _extract_grid_curve_value(crlb_grid or {}, ["analytic", "L1_4st_pb"], p_gev)
            or l0_4st
        )

        def _pick_4st_crlb(per_track_keys: Sequence[str], grid_key: str, fallback: float) -> tuple[float, str]:
            pt_map = rec.get("per_track_crlb", {})
            for pk_c in per_track_keys:
                c = pt_map.get(pk_c, {})
                v = c.get("median_rel") or c.get("rms_rel") or c.get("mean_rel")
                if v is not None and math.isfinite(float(v)) and float(v) > 0.0:
                    return float(v), f"per_track:{pk_c}"
            gv = _extract_grid_curve_value(crlb_grid or {}, ["4st_pb", "aperture", grid_key], p_gev)
            if gv is not None and math.isfinite(float(gv)) and float(gv) > 0.0:
                return float(gv), f"grid:4st_pb.{grid_key}"
            return float(fallback), "fallback"

        l2a_g4, src_2a = _pick_4st_crlb(("crlb_2a_g4_qop",), "L2a_G4", l1_4st_pb)
        l2a_acts, src_2a_acts = _pick_4st_crlb(("crlb_2a_acts_qop",), "L2a_ACTS", l2a_g4)
        l2b_w, src_2bw = _pick_4st_crlb(("crlb_2b_width_g4_qop", "crlb_2b_width_qop"), "L2b_width", l2a_g4)
        l2b_sw, src_2bsw = _pick_4st_crlb(
            ("crlb_2b_sandwich_g4_qop", "crlb_2b_sandwich_qop"), "L2b_sandwich", l2b_w
        )

        wf = compute_4st_waterfall_decomposition(
            p_gev=p_gev,
            regime_label=rlabel,
            sigma_l0_4st=l0_4st,
            sigma_l1_4st_pb=l1_4st_pb,
            sigma_l2a_g4=l2a_g4,
            sigma_l2a_acts=l2a_acts,
            sigma_l2b_width=l2b_w,
            sigma_l2b_sandwich=l2b_sw,
            sigma_emp_iqr68=float(emp_iqr),
            sigma_emp_core=float(emp_core),
            sigma_emp_rms=float(emp_rms),
        )
        wf["crlb_sources"] = {
            "L2a_G4": src_2a,
            "L2a_ACTS": src_2a_acts,
            "L2b_width": src_2bw,
            "L2b_sandwich": src_2bsw,
        }
        regimes[rkey] = wf

    return {"present": bool(regimes), "arm": "rot_4st_fwd__post_refit_ckf1", "regimes": regimes}


# ---------------------------------------------------------------------------
# Stage 14 MC24 (`S14-B2`, 100116 + 100117) Merger + Veto/Trig Extrapolation Telemetry
# ---------------------------------------------------------------------------


def _merge_hist_dicts(hists: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Sum identically binned histogram dicts from `mc_extra_and_phys.json`."""
    valid_h = [h for h in hists if h and "counts" in h]
    if not valid_h:
        return {}
    first = valid_h[0]
    nb = int(first["nbins"])
    xmin = float(first["xmin"])
    xmax = float(first["xmax"])
    counts = np.zeros(nb, dtype=np.int64)
    sumw = np.zeros(nb, dtype=np.float64)
    sumw2 = np.zeros(nb, dtype=np.float64)
    raw = finite = uf = of = inv = 0
    for idx_h, h in enumerate(valid_h):
        h_nb = int(h["nbins"])
        h_xmin = float(h["xmin"])
        h_xmax = float(h["xmax"])
        if h_nb != nb or not math.isclose(h_xmin, xmin, rel_tol=1e-9, abs_tol=1e-12) or not math.isclose(h_xmax, xmax, rel_tol=1e-9, abs_tol=1e-12):
            raise ValueError(
                f"Histogram binning mismatch at shard #{idx_h}: "
                f"got (nbins={h_nb}, xmin={h_xmin}, xmax={h_xmax}), "
                f"expected (nbins={nb}, xmin={xmin}, xmax={xmax})"
            )
        counts += np.asarray(h["counts"], dtype=np.int64)
        sumw += np.asarray(h.get("sumw", h["counts"]), dtype=np.float64)
        sumw2 += np.asarray(h.get("sumw2", h["counts"]), dtype=np.float64)
        raw += int(h.get("raw_entries", 0))
        finite += int(h.get("finite_entries", 0))
        uf += int(h.get("underflow", 0))
        of += int(h.get("overflow", 0))
        inv += int(h.get("invalid", 0))
    return {
        "xmin": float(first["xmin"]),
        "xmax": float(first["xmax"]),
        "nbins": nb,
        "raw_entries": int(raw),
        "finite_entries": int(finite),
        "underflow": int(uf),
        "overflow": int(of),
        "invalid": int(inv),
        "counts": counts.tolist(),
        "sumw": sumw.tolist(),
        "sumw2": sumw2.tolist(),
    }


def _hist_iqr68_median(hist: Mapping[str, Any]) -> tuple[float | None, float | None]:
    if not hist or not hist.get("counts"):
        return None, None
    cnt = np.asarray(hist["counts"], dtype=np.float64)
    uf = float(hist.get("underflow", 0))
    of = float(hist.get("overflow", 0))
    tot = uf + float(np.sum(cnt)) + of
    if tot <= 0.0:
        return None, None
    xmin = float(hist["xmin"])
    xmax = float(hist["xmax"])
    edges = np.linspace(xmin, xmax, int(hist["nbins"]) + 1)
    cdf = np.cumsum(cnt) + uf

    def _q(q_prob: float) -> float:
        target = q_prob * tot
        if target <= uf:
            return xmin
        if target >= uf + float(np.sum(cnt)):
            return xmax
        idx = int(np.searchsorted(cdf, target, side="left"))
        idx = min(max(idx, 0), len(cnt) - 1)
        prev = uf if idx == 0 else float(cdf[idx - 1])
        frac = (target - prev) / max(float(cnt[idx]), 1.0)
        return float(edges[idx] + frac * (edges[idx + 1] - edges[idx]))

    q16 = _q(0.15865525393145707)
    q50 = _q(0.5)
    q84 = _q(0.8413447460685429)
    return float(0.5 * (q84 - q16)), float(q50)


def _merge_extrapolation_telemetry(plist: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate VetoNu / VetoStation1 / VetoStation2 / Trig extrapolation valid fractions."""
    out: dict[str, Any] = {}
    any_present = False
    for st_name in EXTRAPOLATION_STATIONS:
        n_tracks = 0
        n_valid = 0
        n_g95 = 0
        n_g95_valid = 0
        all_branches_present = True
        n_shards_with_block = 0
        for p_rec in plist:
            et = p_rec.get("extrapolation_telemetry", {})
            st = et.get(st_name)
            if not isinstance(st, Mapping):
                all_branches_present = False
                continue
            n_shards_with_block += 1
            if not bool(st.get("branches_present", False)):
                all_branches_present = False
            n_tracks += int(st.get("n_tracks", 0))
            n_valid += int(st.get("n_valid", 0))
            n_g95 += int(st.get("n_good95", 0))
            n_g95_valid += int(st.get("n_good95_valid", 0))
        if n_shards_with_block > 0:
            any_present = True
        out[st_name] = {
            "branches_present": bool(n_shards_with_block == len(plist) and all_branches_present),
            "n_shards_with_telemetry": int(n_shards_with_block),
            "n_tracks": int(n_tracks),
            "n_valid": int(n_valid),
            "valid_rate": wilson_interval(n_valid, n_tracks),
            "n_good95": int(n_g95),
            "n_good95_valid": int(n_g95_valid),
            "good95_valid_rate": wilson_interval(n_g95_valid, n_g95),
        }
    return {"present": any_present, "stations": out}


def merge_mc24_dataset(
    mc24_shards_root: Path,
    dataset_id: str,
    *,
    expected_events: int = 50000,
    allow_partial: bool = False,
    n_boot: int = 500,
) -> dict[str, Any]:
    """Merge one MC24 dataset (`100116` or `100117`) with strict non-overlapping coverage & telemetry."""
    ds_dir = mc24_shards_root / "mc" / dataset_id
    if not ds_dir.is_dir():
        raise FileNotFoundError(f"Missing MC24 shard directory: {ds_dir}")

    shard_dirs = sorted(
        p for p in ds_dir.iterdir() if p.is_dir() and (p / "summary.json").is_file()
    )
    if not shard_dirs:
        raise RuntimeError(f"No completed MC24 shards under {ds_dir}")

    # Strict non-overlapping (file_id, skip_events, nevents) coverage verification
    seen_ranges: dict[str, list[tuple[int, int, str]]] = {}
    total_ev_check = 0
    summaries: list[dict[str, Any]] = []
    for sd in shard_dirs:
        s = json.loads((sd / "summary.json").read_text(encoding="utf-8"))
        if s.get("status") != "ok":
            raise RuntimeError(f"Non-ok MC24 shard summary in {sd}: {s.get('status')}")
        fid = str(s["file_id"])
        sk = int(s["skip_events"])
        nv = int(s["nevents"])
        if nv <= 0:
            raise ValueError(f"Non-positive nevents={nv} in {sd}")
        seen_ranges.setdefault(fid, []).append((sk, sk + nv, sd.name))
        total_ev_check += nv
        summaries.append(s)

    for fid, ivals in seen_ranges.items():
        ivals.sort()
        for prev, cur in zip(ivals, ivals[1:]):
            if cur[0] < prev[1]:
                raise ValueError(
                    f"Overlapping MC24 shard range in {dataset_id}/{fid}: {prev} vs {cur}"
                )

    if not allow_partial and total_ev_check != expected_events:
        raise ValueError(
            f"MC24 total event coverage mismatch for {dataset_id}: "
            f"got {total_ev_check}, expected {expected_events}"
        )

    # 1. Merge mr_matrix_reduce JSONs for all 4 CKF modes (enforces 0 duplicate EventKeys)
    modes_reduced: dict[str, Any] = {}
    for mode in MC_MODES:
        sh_list = [json.loads((sd / f"{mode}_metrics.json").read_text(encoding="utf-8")) for sd in shard_dirs]
        modes_reduced[mode] = merge_arm_shards(
            sh_list,
            expected_events=None if allow_partial else expected_events,
            n_boot=n_boot,
        )

    # 2. Merge mc_extra_and_phys.json (q/p hists, merge truth, POCA vertex, AND Veto/Trig extrapolation!)
    extras = [json.loads((sd / "mc_extra_and_phys.json").read_text(encoding="utf-8")) for sd in shard_dirs]

    extra_merged: dict[str, Any] = {}
    for mode in MC_MODES:
        elist = [e["summary_extra"][mode] for e in extras]
        h_qop = _merge_hist_dicts([x["hist_qop_res"] for x in elist])
        h_prat = _merge_hist_dicts([x["hist_p_ratio"] for x in elist])
        iqr_qop, med_qop = _hist_iqr68_median(h_qop)

        qop_by_p: dict[str, Any] = {}
        for lbl in P_BIN_LABELS:
            hp = _merge_hist_dicts([x["qop_res_by_p"][lbl]["hist"] for x in elist])
            iqr_p, med_p = _hist_iqr68_median(hp)
            qop_by_p[lbl] = {
                "hist": hp,
                "iqr68": iqr_p,
                "median": med_p,
                "n": int(hp.get("finite_entries", 0)),
            }

        cm = {
            k: sum(int(x.get("charge_matrix", {}).get(k, 0)) for x in elist)
            for k in (
                "true_pos_total",
                "true_pos_reco_pos",
                "true_pos_reco_neg",
                "true_neg_total",
                "true_neg_reco_pos",
                "true_neg_reco_neg",
            )
        }
        extra_merged[mode] = {
            "n_events": sum(int(x["n_events"]) for x in elist),
            "n_fid_total": sum(int(x["n_fid_total"]) for x in elist),
            "n_primary": sum(int(x["n_primary"]) for x in elist),
            "n_half_tail": sum(int(x["n_half_tail"]) for x in elist),
            "charge_matrix": cm,
            "qop_res_iqr68": iqr_qop,
            "qop_res_median": med_qop,
            "hist_qop_res": h_qop,
            "hist_p_ratio": h_prat,
            "qop_res_by_p": qop_by_p,
        }

    phys_keys = sorted(extras[0].get("phys_modes", {}).keys())
    phys_merged: dict[str, Any] = {}
    for pk in phys_keys:
        plist = [e["phys_modes"][pk] for e in extras]
        mm_fid = sum(int(x["muon_merge_truth"]["n_fid_events"]) for x in plist)
        mm_reco = sum(int(x["muon_merge_truth"]["n_reco"]) for x in plist)
        mm_cq = sum(int(x["muon_merge_truth"]["n_correct_q"]) for x in plist)
        mm_wq = sum(int(x["muon_merge_truth"]["n_wrong_q"]) for x in plist)
        mm_ht = sum(int(x["muon_merge_truth"]["n_half_tail"]) for x in plist)
        mm_hqop = _merge_hist_dicts([x["muon_merge_truth"]["hist_qop_res"] for x in plist])
        mm_iqr, mm_med = _hist_iqr68_median(mm_hqop)
        mm_by_p: dict[str, Any] = {}
        for lbl in P_BIN_LABELS:
            hp = _merge_hist_dicts([x["muon_merge_truth"]["qop_res_by_p"][lbl]["hist"] for x in plist])
            iqr_p, med_p = _hist_iqr68_median(hp)
            mm_by_p[lbl] = {
                "hist": hp,
                "iqr68": iqr_p,
                "median": med_p,
                "n": int(hp.get("finite_entries", 0)),
            }

        extrap_merged = _merge_extrapolation_telemetry(plist)
        phys_merged[pk] = {
            "n_events": sum(int(x["n_events"]) for x in plist),
            "total_long_tracks": sum(int(x["total_long_tracks"]) for x in plist),
            "events_ge1_track": sum(int(x["events_ge1_track"]) for x in plist),
            "events_ge2_tracks": sum(int(x["events_ge2_tracks"]) for x in plist),
            "n_good95_tracks": sum(int(x["n_good95_tracks"]) for x in plist),
            "events_good95_ge1": sum(int(x["events_good95_ge1"]) for x in plist),
            "events_good95_ge2": sum(int(x["events_good95_ge2"]) for x in plist),
            "muon_merge_truth": {
                "n_fid_events": mm_fid,
                "n_reco": mm_reco,
                "n_correct_q": mm_cq,
                "n_wrong_q": mm_wq,
                "n_half_tail": mm_ht,
                "eff": wilson_interval(mm_reco, mm_fid),
                "charge_misid": wilson_interval(mm_wq, mm_reco),
                "half_tail": wilson_interval(mm_ht, mm_reco),
                "qop_res_iqr68": mm_iqr,
                "qop_res_median": mm_med,
                "hist_qop_res": mm_hqop,
                "qop_res_by_p": mm_by_p,
            },
            "extrapolation_telemetry": extrap_merged,
        }

    return {
        "dataset_id": dataset_id,
        "n_shards": len(shard_dirs),
        "total_events": int(total_ev_check),
        "expected_events": int(expected_events),
        "default_flags_verified": summaries[0].get("default_flags", {}),
        "modes": modes_reduced,
        "extra": extra_merged,
        "phys": phys_merged,
    }


def _compute_mc24_deltas(
    after_ds: Mapping[str, Any],
    before_ds: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Compute Before (`Stage 12 17d5d485`) vs After (`Stage 14`) deltas for one MC24 dataset."""
    deltas: dict[str, Any] = {"modes": {}, "phys": {}}
    bef_modes = (before_ds or {}).get("modes", {})
    bef_extra = (before_ds or {}).get("extra", {})
    bef_phys = (before_ds or {}).get("phys", {})

    for mode in MC_MODES:
        am = after_ds.get("modes", {}).get(mode, {})
        bm = bef_modes.get(mode, {})
        ae = after_ds.get("extra", {}).get(mode, {})
        be = bef_extra.get(mode, {})

        eff_a = am.get("rates", {}).get("single_track_eff", {}).get("rate")
        eff_b = bm.get("rates", {}).get("single_track_eff", {}).get("rate")
        fake_a = am.get("rates", {}).get("fake_rate", {}).get("rate")
        fake_b = bm.get("rates", {}).get("fake_rate", {}).get("rate")
        qmis_a = am.get("rates", {}).get("charge_misid", {}).get("rate")
        qmis_b = bm.get("rates", {}).get("charge_misid", {}).get("rate")
        iqr_a = ae.get("qop_res_iqr68")
        iqr_b = be.get("qop_res_iqr68")

        by_p: dict[str, Any] = {}
        for lbl in P_BIN_LABELS:
            pa = ae.get("qop_res_by_p", {}).get(lbl, {}).get("iqr68")
            pb = be.get("qop_res_by_p", {}).get(lbl, {}).get("iqr68")
            by_p[lbl] = {
                "iqr68_before": pb,
                "iqr68_after": pa,
                "ratio_after_over_before": (
                    float(pa / pb) if (pa is not None and pb is not None and float(pb) > 0.0) else None
                ),
                "delta_iqr68": (float(pa - pb) if (pa is not None and pb is not None) else None),
            }

        deltas["modes"][mode] = {
            "eff_before": eff_b,
            "eff_after": eff_a,
            "delta_eff_pp": float((eff_a - eff_b) * 100.0) if (eff_a is not None and eff_b is not None) else None,
            "fake_rate_before": fake_b,
            "fake_rate_after": fake_a,
            "delta_fake_rate_pp": float((fake_a - fake_b) * 100.0) if (fake_a is not None and fake_b is not None) else None,
            "charge_misid_before": qmis_b,
            "charge_misid_after": qmis_a,
            "qop_res_iqr68_before": iqr_b,
            "qop_res_iqr68_after": iqr_a,
            "qop_res_iqr68_ratio": (
                float(iqr_a / iqr_b) if (iqr_a is not None and iqr_b is not None and float(iqr_b) > 0.0) else None
            ),
            "qop_res_by_p": by_p,
        }

    for pk in sorted(after_ds.get("phys", {}).keys()):
        ap = after_ds["phys"][pk]
        bp = bef_phys.get(pk, {})
        ammt = ap.get("muon_merge_truth", {})
        bmmt = bp.get("muon_merge_truth", {})
        eff_a = ammt.get("eff", {}).get("rate")
        eff_b = bmmt.get("eff", {}).get("rate")
        iqr_a = ammt.get("qop_res_iqr68")
        iqr_b = bmmt.get("qop_res_iqr68")
        by_p_m: dict[str, Any] = {}
        for lbl in P_BIN_LABELS:
            pa = ammt.get("qop_res_by_p", {}).get(lbl, {}).get("iqr68")
            pb = bmmt.get("qop_res_by_p", {}).get(lbl, {}).get("iqr68")
            by_p_m[lbl] = {
                "iqr68_before": pb,
                "iqr68_after": pa,
                "ratio_after_over_before": (
                    float(pa / pb) if (pa is not None and pb is not None and float(pb) > 0.0) else None
                ),
            }
        deltas["phys"][pk] = {
            "eff_before": eff_b,
            "eff_after": eff_a,
            "delta_eff_pp": float((eff_a - eff_b) * 100.0) if (eff_a is not None and eff_b is not None) else None,
            "qop_res_iqr68_before": iqr_b,
            "qop_res_iqr68_after": iqr_a,
            "qop_res_by_p": by_p_m,
            "extrapolation_telemetry": ap.get("extrapolation_telemetry", {}),
        }

    return deltas


def merge_mc24_stage14_suite(
    mc24_shards_root: Path,
    *,
    stage12_summary: Mapping[str, Any] | None = None,
    datasets: Sequence[str] = MC24_DATASETS,
    expected_events_per_ds: int = 50000,
    allow_partial: bool = False,
    n_boot: int = 500,
) -> dict[str, Any]:
    """Merge all Stage 14 `S14-B2` MC24 datasets (`100116`, `100117`) vs Stage 12 `17d5d485`."""
    s12_mc = (stage12_summary or {}).get("mc", {})
    out_ds: dict[str, Any] = {}
    out_deltas: dict[str, Any] = {}
    total_shards = 0
    total_events = 0

    for dsid in datasets:
        ds_merged = merge_mc24_dataset(
            mc24_shards_root,
            dsid,
            expected_events=expected_events_per_ds,
            allow_partial=allow_partial,
            n_boot=n_boot,
        )
        out_ds[dsid] = ds_merged
        out_deltas[dsid] = _compute_mc24_deltas(ds_merged, s12_mc.get(dsid))
        total_shards += int(ds_merged["n_shards"])
        total_events += int(ds_merged["total_events"])

    # Combined 100k extrapolation telemetry across 100116 + 100117 for 4station_ift_merge
    combined_extrap_4st: dict[str, Any] = {}
    for st_name in EXTRAPOLATION_STATIONS:
        nt = nv = ng = ngv = 0
        all_ok = True
        for dsid in datasets:
            et = out_ds[dsid].get("phys", {}).get("4station_ift_merge", {}).get("extrapolation_telemetry", {})
            st = et.get("stations", {}).get(st_name, {})
            if not st or not st.get("branches_present", False):
                all_ok = False
            nt += int(st.get("n_tracks", 0))
            nv += int(st.get("n_valid", 0))
            ng += int(st.get("n_good95", 0))
            ngv += int(st.get("n_good95_valid", 0))
        combined_extrap_4st[st_name] = {
            "branches_present": all_ok,
            "n_tracks": nt,
            "n_valid": nv,
            "valid_rate": wilson_interval(nv, nt),
            "n_good95": ng,
            "n_good95_valid": ngv,
            "good95_valid_rate": wilson_interval(ngv, ng),
        }

    return {
        "present": True,
        "datasets_checked": list(datasets),
        "total_shards": int(total_shards),
        "total_events": int(total_events),
        "expected_total_events": int(expected_events_per_ds * len(datasets)),
        "datasets": out_ds,
        "deltas_vs_stage12": out_deltas,
        "combined_4st_merge_extrapolation": combined_extrap_4st,
    }


# ---------------------------------------------------------------------------
# Quantitative Acceptance Gate Engines (Roadmap §4 — Strictly Non-Vacuous!)
# ---------------------------------------------------------------------------


def evaluate_canary_3st_parity_and_gate(
    canary_3st_batch: Mapping[str, Any],
    canary_3st_arms: Mapping[str, Any],
    s13_summary: Mapping[str, Any],
    *,
    s13_b1_hit_counts: Mapping[str, Any] | None = None,
    allow_partial: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Evaluate `S14-B0` 3-ST Canary vs Frozen `S13-B1` parity table (`fig05`) & Gate `G-B0-3ST`."""
    s14_rot = canary_3st_arms.get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    s13_rot = s13_summary.get("prong_b_3st", {}).get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    hc_s13 = (s13_b1_hit_counts or {}).get("rot_3st_fwd__post_refit_ckf1", {})

    per_energy: dict[str, Any] = {}
    n_checked = 0
    total_fb = 0
    max_abs_deff = 0.0
    max_abs_rel_diqr = 0.0
    all_eff_ok = True
    all_iqr_ok = True
    all_iqr_stat_consistent = True

    for p in CANARY_3ST_ENERGIES_GEV:
        pk = f"{p:.0f}"
        if pk not in s14_rot or pk not in s13_rot:
            continue
        n_checked += 1
        r14 = _extract_curve_point(s14_rot[pk])
        r13 = _extract_curve_point(s13_rot[pk], hit_counts_override=hc_s13.get(pk))

        fb = int(r14["FB"])
        total_fb += fb
        eff14 = r14["eff"].get("rate")
        eff13 = r13["eff"].get("rate")
        deff = float(eff14 - eff13) if (eff14 is not None and eff13 is not None) else None
        if deff is not None:
            max_abs_deff = max(max_abs_deff, abs(deff))
            if abs(deff) >= G_B0_3ST_MAX_ABS_DEFF:
                all_eff_ok = False
        else:
            all_eff_ok = False

        iqr14 = (r14["iqr68"] or {}).get("value")
        iqr13 = (r13["iqr68"] or {}).get("value")
        se14 = (r14["iqr68"] or {}).get("se")
        se13 = (r13["iqr68"] or {}).get("se")
        rel_diqr = (
            float((iqr14 - iqr13) / iqr13)
            if (iqr14 is not None and iqr13 is not None and float(iqr13) > 0.0)
            else None
        )
        z_iqr = None
        if rel_diqr is not None:
            max_abs_rel_diqr = max(max_abs_rel_diqr, abs(rel_diqr))
            if abs(rel_diqr) >= G_B0_3ST_MAX_REL_DIQR:
                all_iqr_ok = False
            if se14 is not None and se13 is not None and (float(se14) > 0.0 or float(se13) > 0.0):
                z_iqr = float((iqr14 - iqr13) / math.hypot(float(se14), float(se13)))
                if abs(z_iqr) > 2.5:
                    all_iqr_stat_consistent = False
        else:
            all_iqr_ok = False
            all_iqr_stat_consistent = False

        per_energy[pk] = {
            "beam_p_GeV": float(p),
            "s14_canary": r14,
            "s13_frozen": r13,
            "delta_eff": deff,
            "delta_eff_pp": float(deff * 100.0) if deff is not None else None,
            "rel_delta_iqr68": rel_diqr,
            "rel_delta_iqr68_pct": float(rel_diqr * 100.0) if rel_diqr is not None else None,
            "iqr68_z_score": z_iqr,
            "iqr68_ratio_s14_over_s13": compute_unpaired_ratio_ci(r14["iqr68"], r13["iqr68"]),
        }

    desyncs = int(canary_3st_batch.get("refit_cursor_desyncs", 0))
    dup_keys = int(canary_3st_batch.get("duplicate_event_keys", 0))
    total_fb_all_arms = sum(
        int(rec.get("n_refit_fallback", 0))
        for ak, aobj in canary_3st_arms.items()
        if ak.endswith("__post_refit_ckf1")
        for rec in aobj.get("by_energy", {}).values()
    )
    coverage_ok = bool(n_checked == len(CANARY_3ST_ENERGIES_GEV)) if not allow_partial else (n_checked > 0)

    checks = {
        "coverage_all_4_energies": coverage_ok,
        "zero_refit_fallbacks": bool(n_checked > 0 and total_fb == 0),
        "zero_cursor_desyncs": bool(desyncs == 0),
        "zero_duplicate_event_keys": bool(dup_keys == 0),
        "abs_delta_eff_lt_0p5_pp": bool(n_checked > 0 and all_eff_ok),
        "abs_rel_delta_iqr68_lt_1p5_pct": bool(n_checked > 0 and all_iqr_ok),
    }
    passed = all(checks.values())

    parity_table = {
        "present": bool(per_energy),
        "arm": "rot_3st_fwd__post_refit_ckf1",
        "expected_energies_GeV": list(CANARY_3ST_ENERGIES_GEV),
        "by_energy": per_energy,
    }
    gate = {
        "gate_id": "G-B0-3ST",
        "passed": bool(passed),
        "n_energies_checked": int(n_checked),
        "expected_energies_GeV": list(CANARY_3ST_ENERGIES_GEV),
        "total_refit_fallbacks": int(total_fb),
        "total_refit_fallbacks_all_3st_arms": int(total_fb_all_arms),
        "refit_cursor_desyncs": int(desyncs),
        "duplicate_event_keys": int(dup_keys),
        "max_abs_delta_eff_pp": float(max_abs_deff * 100.0) if n_checked > 0 else None,
        "max_abs_rel_delta_iqr68_pct": float(max_abs_rel_diqr * 100.0) if n_checked > 0 else None,
        "statistically_consistent_iqr68_2p5sigma": bool(n_checked > 0 and all_iqr_stat_consistent),
        "checks": checks,
    }
    return parity_table, gate


def evaluate_canary_4st_gate(
    canary_4st_batch: Mapping[str, Any],
    canary_4st_arms: Mapping[str, Any],
    canary_4st_paired: Mapping[str, Any],
    *,
    s13_summary: Mapping[str, Any] | None = None,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Evaluate `S14-B0` 4-ST Canary Gate `G-B0-4ST` (Roadmap §4), including `5 TeV` walltime."""
    rot_kf = canary_4st_arms.get("rot_4st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    r_over_u = canary_4st_paired.get("rot_over_unrot_4st_kf", {}).get("by_energy", {})
    bwd_over_fwd = canary_4st_paired.get("bwd_over_fwd_4st_kf", {}).get("by_energy", {})

    n_checked = 0
    total_rot_fb = 0
    min_n_ift = float("inf")
    max_rot_over_unrot = 0.0
    all_n_ift_ok = True
    all_rot_beats_unrot = True
    n_rot_vs_unrot_checked = 0

    for p in CANARY_4ST_ENERGIES_GEV:
        pk = f"{p:.0f}"
        if pk not in rot_kf:
            continue
        n_checked += 1
        rec = rot_kf[pk]
        total_rot_fb += int(rec.get("n_refit_fallback", 0))
        ni = rec.get("n_ift_mean")
        if ni is not None and math.isfinite(float(ni)):
            min_n_ift = min(min_n_ift, float(ni))
            if float(ni) <= G_B0_4ST_MIN_N_IFT:
                all_n_ift_ok = False
        else:
            all_n_ift_ok = False

        ru = r_over_u.get(pk, {}).get("iqr68_ratio", {}).get("value")
        if ru is not None and math.isfinite(float(ru)):
            n_rot_vs_unrot_checked += 1
            max_rot_over_unrot = max(max_rot_over_unrot, float(ru))
            if float(ru) >= 1.00:
                all_rot_beats_unrot = False
        else:
            all_rot_beats_unrot = False

    # 15 GeV checks: n_out < 0.20, pull in [0.95, 1.35]
    rec15 = rot_kf.get("15")
    nout_15 = rec15.get("n_outliers_mean") if rec15 else None
    pull_15 = rec15.get("pull_qop", {}).get("iqr68_half", {}).get("value") if rec15 else None
    check_15_nout = bool(nout_15 is not None and math.isfinite(float(nout_15)) and float(nout_15) < G_B0_4ST_15GEV_MAX_NOUT)
    check_15_pull = bool(
        pull_15 is not None
        and math.isfinite(float(pull_15))
        and G_B0_4ST_15GEV_PULL_RANGE[0] <= float(pull_15) <= G_B0_4ST_15GEV_PULL_RANGE[1]
    )

    # 1 TeV & 5 TeV resolution + bwd/fwd parity
    iqr_1tev = rot_kf.get("1000", {}).get("res_qop", {}).get("iqr68_half", {}).get("value")
    iqr_5tev = rot_kf.get("5000", {}).get("res_qop", {}).get("iqr68_half", {}).get("value")
    bf_1tev = bwd_over_fwd.get("1000", {}).get("iqr68_ratio", {}).get("value")
    bf_5tev = bwd_over_fwd.get("5000", {}).get("iqr68_ratio", {}).get("value")

    check_1tev_iqr = bool(iqr_1tev is not None and math.isfinite(float(iqr_1tev)) and float(iqr_1tev) <= G_B0_4ST_1TEV_MAX_IQR68)
    check_5tev_iqr = bool(iqr_5tev is not None and math.isfinite(float(iqr_5tev)) and float(iqr_5tev) <= G_B0_4ST_5TEV_MAX_IQR68)
    check_1tev_bf = bool(bf_1tev is not None and math.isfinite(float(bf_1tev)) and abs(float(bf_1tev) - 1.0) < G_B0_4ST_MAX_BWD_FWD_DIFF)
    check_5tev_bf = bool(bf_5tev is not None and math.isfinite(float(bf_5tev)) and abs(float(bf_5tev) - 1.0) < G_B0_4ST_MAX_BWD_FWD_DIFF)

    # 5 TeV walltime check (< 35 min -> else recommend --split-high-p!)
    wall_5tev_min: float | None = None
    wall_5tev_proj_350_min: float | None = None
    max_wall_min: float | None = None
    for wt in canary_4st_batch.get("walltimes_by_shard", []):
        wm = wt.get("wall_total_min")
        if wm is not None and math.isfinite(float(wm)):
            max_wall_min = float(wm) if max_wall_min is None else max(max_wall_min, float(wm))
            bp = wt.get("beam_p_GeV")
            if bp is not None and math.isclose(float(bp), 5000.0):
                wall_5tev_min = float(wm) if wall_5tev_min is None else max(wall_5tev_min, float(wm))
                nev = int(wt.get("n_events", 0))
                if nev > 0:
                    proj = float(wm) * (350.0 / float(nev))
                    wall_5tev_proj_350_min = proj if wall_5tev_proj_350_min is None else max(wall_5tev_proj_350_min, proj)

    wall_5tev_known = wall_5tev_min is not None
    wall_5tev_lt_35 = bool(wall_5tev_known and wall_5tev_min < CANARY_5TEV_WALLTIME_MAX_MIN)
    recommend_split_high_p = bool(wall_5tev_known and not wall_5tev_lt_35)

    desyncs = int(canary_4st_batch.get("refit_cursor_desyncs", 0))
    dup_keys = int(canary_4st_batch.get("duplicate_event_keys", 0))
    coverage_ok = bool(n_checked == len(CANARY_4ST_ENERGIES_GEV)) if not allow_partial else (n_checked > 0)

    physics_checks = {
        "coverage_all_6_energies": coverage_ok,
        "zero_cursor_desyncs": bool(desyncs == 0),
        "zero_duplicate_event_keys": bool(dup_keys == 0),
        "zero_rot_refit_fallbacks": bool(n_checked > 0 and total_rot_fb == 0),
        "n_ift_gt_5p4_all_points": bool(n_checked > 0 and all_n_ift_ok),
        "rot_beats_unrot_all_points": bool(n_rot_vs_unrot_checked == n_checked and n_checked > 0 and all_rot_beats_unrot),
        "p15_n_outliers_lt_0p20": check_15_nout,
        "p15_pull_in_0p95_1p35": check_15_pull,
        "p1000_iqr68_le_0p048": check_1tev_iqr,
        "p5000_iqr68_le_0p195": check_5tev_iqr,
        "p1000_bwd_over_fwd_within_4pct": check_1tev_bf,
        "p5000_bwd_over_fwd_within_4pct": check_5tev_bf,
    }
    physics_passed = all(physics_checks.values())

    # Before-vs-After improvement factor telemetry vs frozen S13-B2
    s13_4st = (s13_summary or {}).get("prong_b_4st", {}).get("rot_4st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    s13_1tev = s13_4st.get("1000", {}).get("res_qop", {}).get("iqr68_half", {}).get("value")
    s13_5tev = s13_4st.get("5000", {}).get("res_qop", {}).get("iqr68_half", {}).get("value")

    if not physics_passed:
        next_action = "HARD_STOP_diagnose_before_B1"
    elif recommend_split_high_p:
        next_action = "proceed_scan4st_with_split_high_p_140_shards"
    else:
        next_action = "proceed_scan4st_124_shards"

    return {
        "gate_id": "G-B0-4ST",
        "passed": bool(physics_passed),
        "physics_passed": bool(physics_passed),
        "walltime_5tev_lt_35min": bool(wall_5tev_lt_35),
        "recommend_split_high_p": bool(recommend_split_high_p),
        "next_action": next_action,
        "n_energies_checked": int(n_checked),
        "expected_energies_GeV": list(CANARY_4ST_ENERGIES_GEV),
        "total_rot_refit_fallbacks": int(total_rot_fb),
        "refit_cursor_desyncs": int(desyncs),
        "duplicate_event_keys": int(dup_keys),
        "min_n_ift_mean": float(min_n_ift) if math.isfinite(min_n_ift) else None,
        "max_rot_over_unrot_iqr68": float(max_rot_over_unrot) if n_rot_vs_unrot_checked > 0 else None,
        "p15_n_outliers_mean": nout_15,
        "p15_pull_iqr68": pull_15,
        "p1000_iqr68": iqr_1tev,
        "p1000_iqr68_s13_before": s13_1tev,
        "p1000_improvement_factor": (
            float(s13_1tev / iqr_1tev) if (s13_1tev and iqr_1tev and float(iqr_1tev) > 0.0) else None
        ),
        "p5000_iqr68": iqr_5tev,
        "p5000_iqr68_s13_before": s13_5tev,
        "p5000_improvement_factor": (
            float(s13_5tev / iqr_5tev) if (s13_5tev and iqr_5tev and float(iqr_5tev) > 0.0) else None
        ),
        "p1000_bwd_over_fwd_iqr68": bf_1tev,
        "p5000_bwd_over_fwd_iqr68": bf_5tev,
        "walltime_5tev_min": wall_5tev_min,
        "walltime_5tev_projected_350evts_min": wall_5tev_proj_350_min,
        "max_canary_4st_walltime_min": max_wall_min,
        "checks": physics_checks,
    }


def evaluate_g_b1_full_gate(
    batch_4st: Mapping[str, Any],
    s14_4st_arms: Mapping[str, Any],
    paired_ratios: Mapping[str, Any],
    *,
    expected_shards: int | None = None,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Evaluate `G-B1-FULL` acceptance gate across all 14 energies (`10-5000 GeV`, Roadmap §4)."""
    rot_kf = s14_4st_arms.get("rot_4st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    unrot_kf = s14_4st_arms.get("unrot_4st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    r_over_u = paired_ratios.get("rot_over_unrot_4st_kf", {}).get("by_energy", {})
    f_over_t = paired_ratios.get("fourst_over_threest_rot_kf_paired", {}).get("by_energy", {})
    bwd_over_fwd = paired_ratios.get("bwd_over_fwd_4st_kf", {}).get("by_energy", {})

    n_shards = int(batch_4st.get("n_shards", 0))
    exp_sh = expected_shards if expected_shards is not None else batch_4st.get("expected_shards")
    if exp_sh is None:
        exp_sh = 140 if n_shards > 124 else 124
    has_extra = bool(batch_4st.get("extra_shards"))
    shards_complete = (
        bool(n_shards == int(exp_sh) and not batch_4st.get("missing_shards") and not has_extra)
        if not allow_partial
        else bool(n_shards > 0 and not has_extra)
    )

    desyncs = int(batch_4st.get("refit_cursor_desyncs", 0))
    dup_keys = int(batch_4st.get("duplicate_event_keys", 0))

    n_energies = 0
    n_unrot_energies = 0
    n_eta_checked = 0
    min_eta_point = float("inf")
    min_eta_ci_hi = float("inf")
    min_z_point = float("inf")
    min_z_ci_hi = float("inf")
    p150_pull_iqr68: float | None = None
    n_kappa_checked = 0
    kappa_ok = True
    n_pull_low_checked = 0
    pull_low_ok = True
    n_pull_high_checked = 0
    pull_high_ok = True
    n_shrink_checked = 0
    max_shrink_dev = 0.0
    shrink_ok = True
    n_ru_checked = 0
    max_ru = 0.0
    ru_all_lt_1 = True
    n_4o3_low_checked = 0
    f4o3_low_ok = True
    n_4o3_tev_checked = 0
    f4o3_tev_ok = True
    n_bf_tev_checked = 0
    bf_tev_ok = True
    max_bf_tev_dev = 0.0
    n_ift_checked = 0
    min_n_ift = float("inf")
    n_ift_ok = True

    total_rot_fb = 0
    total_unrot_fb = 0

    for p in ENERGIES_14PT_GEV:
        pk = f"{p:.0f}"
        if pk in unrot_kf:
            n_unrot_energies += 1
            total_unrot_fb += int(unrot_kf[pk].get("n_refit_fallback", 0))
        if pk not in rot_kf:
            continue
        n_energies += 1
        rec = rot_kf[pk]
        total_rot_fb += int(rec.get("n_refit_fallback", 0))

        # n_ift > 5.4
        ni = rec.get("n_ift_mean")
        if ni is not None and math.isfinite(float(ni)):
            n_ift_checked += 1
            min_n_ift = min(min_n_ift, float(ni))
            if float(ni) <= G_B1_FULL_MIN_N_IFT:
                n_ift_ok = False

        # eta_CRLB >= 1.00 & z_CRLB telemetry
        eta_node, _ = _select_primary_eta_node(rec)
        eta_d = eta_node.get("iqr68_over_median_crlb") or eta_node.get("iqr68_over_rms_crlb") or {}
        ev = eta_d.get("value")
        ehi = eta_d.get("ci_hi")
        if ev is not None and math.isfinite(float(ev)):
            n_eta_checked += 1
            min_eta_point = min(min_eta_point, float(ev))
            eff_hi = float(ehi) if (ehi is not None and math.isfinite(float(ehi))) else float(ev)
            min_eta_ci_hi = min(min_eta_ci_hi, eff_hi)

        z_node, _ = _select_primary_z_node(rec)
        z_d = z_node.get("iqr68_half") or {}
        zv = z_d.get("value")
        zhi = z_d.get("ci_hi")
        if zv is not None and math.isfinite(float(zv)):
            min_z_point = min(min_z_point, float(zv))
            min_z_ci_hi = min(min_z_ci_hi, float(zhi) if (zhi is not None and math.isfinite(float(zhi))) else float(zv))

        # kappa_KF in [0.94, 1.06] for p >= 40 GeV
        if p >= 40.0:
            kap_node, _ = _select_primary_kappa_node(rec)
            kv = kap_node.get("mean_per_track_ratio", {}).get("value")
            if kv is not None and math.isfinite(float(kv)):
                n_kappa_checked += 1
                if not (G_B1_FULL_KAPPA_RANGE[0] <= float(kv) <= G_B1_FULL_KAPPA_RANGE[1]):
                    kappa_ok = False

        # pull: [0.95, 1.30] for 10-100 GeV, [0.95, 1.15] for >= 300 GeV
        pv = rec.get("pull_qop", {}).get("iqr68_half", {}).get("value")
        if pv is not None and math.isfinite(float(pv)):
            if 10.0 <= p <= 100.0:
                n_pull_low_checked += 1
                if not (G_B1_FULL_PULL_LOW_RANGE[0] <= float(pv) <= G_B1_FULL_PULL_LOW_RANGE[1]):
                    pull_low_ok = False
            elif p >= 300.0:
                n_pull_high_checked += 1
                if not (G_B1_FULL_PULL_HIGH_RANGE[0] <= float(pv) <= G_B1_FULL_PULL_HIGH_RANGE[1]):
                    pull_high_ok = False
            elif math.isclose(p, 150.0):
                p150_pull_iqr68 = float(pv)

        # |1 - lambda - 1| < 0.005 for 15-100 GeV
        if 15.0 <= p <= 100.0:
            oml = rec.get("shrinkage", {}).get("one_minus_lambda_core", {}).get("value")
            if oml is not None and math.isfinite(float(oml)):
                n_shrink_checked += 1
                dev = abs(float(oml) - 1.0)
                max_shrink_dev = max(max_shrink_dev, dev)
                if dev >= G_B1_FULL_MAX_SHRINK_DEV:
                    shrink_ok = False

        # Rot/Unrot < 1.00 at all 14/14 energies
        ru = r_over_u.get(pk, {}).get("iqr68_ratio", {}).get("value")
        if ru is not None and math.isfinite(float(ru)):
            n_ru_checked += 1
            max_ru = max(max_ru, float(ru))
            if float(ru) >= 1.00:
                ru_all_lt_1 = False

        # 4ST_Rot / 3ST_Rot in [0.95, 1.05] at 10-25 GeV and <= 0.32 at 1-5 TeV
        r43 = f_over_t.get(pk, {}).get("iqr68_ratio", {}).get("value")
        if r43 is not None and math.isfinite(float(r43)):
            if 10.0 <= p <= 25.0:
                n_4o3_low_checked += 1
                if not (G_B1_FULL_4OVER3_LOW_RANGE[0] <= float(r43) <= G_B1_FULL_4OVER3_LOW_RANGE[1]):
                    f4o3_low_ok = False
            elif p >= 1000.0:
                n_4o3_tev_checked += 1
                if float(r43) > G_B1_FULL_4OVER3_TEV_MAX:
                    f4o3_tev_ok = False

        # |bwd/fwd - 1| < 3% at 1-5 TeV
        if p >= 1000.0:
            bf = bwd_over_fwd.get(pk, {}).get("iqr68_ratio", {}).get("value")
            if bf is not None and math.isfinite(float(bf)):
                n_bf_tev_checked += 1
                dev_bf = abs(float(bf) - 1.0)
                max_bf_tev_dev = max(max_bf_tev_dev, dev_bf)
                if dev_bf >= G_B1_FULL_MAX_BWD_FWD_DIFF:
                    bf_tev_ok = False

    n_req_all = len(ENERGIES_14PT_GEV)
    n_req_kappa = sum(1 for p in ENERGIES_14PT_GEV if p >= 40.0)
    n_req_pull_low = sum(1 for p in ENERGIES_14PT_GEV if 10.0 <= p <= 100.0)
    n_req_pull_high = sum(1 for p in ENERGIES_14PT_GEV if p >= 300.0)
    n_req_shrink = sum(1 for p in ENERGIES_14PT_GEV if 15.0 <= p <= 100.0)
    n_req_4o3_low = sum(1 for p in ENERGIES_14PT_GEV if 10.0 <= p <= 25.0)
    n_req_tev = sum(1 for p in ENERGIES_14PT_GEV if p >= 1000.0)

    def _req(got: int, expected: int) -> bool:
        return (got > 0) if allow_partial else (got == expected)

    checks = {
        "shards_complete": shards_complete,
        "all_14_energies_present": _req(n_energies, n_req_all),
        "zero_cursor_desyncs": bool(desyncs == 0),
        "zero_duplicate_event_keys": bool(dup_keys == 0),
        "n_ift_gt_5p4_all": bool(_req(n_ift_checked, n_req_all) and n_ift_ok),
        "eta_crlb_ge_1p00_all": bool(_req(n_eta_checked, n_req_all) and min_eta_point >= G_B1_FULL_MIN_ETA),
        "kappa_kf_in_0p94_1p06_ge40GeV": bool(_req(n_kappa_checked, n_req_kappa) and kappa_ok),
        "pull_in_0p95_1p30_10_100GeV": bool(_req(n_pull_low_checked, n_req_pull_low) and pull_low_ok),
        "pull_in_0p95_1p15_ge300GeV": bool(_req(n_pull_high_checked, n_req_pull_high) and pull_high_ok),
        "shrinkage_within_0p005_15_100GeV": bool(_req(n_shrink_checked, n_req_shrink) and shrink_ok),
        "rot_beats_unrot_all_14_energies": bool(_req(n_ru_checked, n_req_all) and ru_all_lt_1),
        "fourst_over_threest_0p95_1p05_lowp": bool(_req(n_4o3_low_checked, n_req_4o3_low) and f4o3_low_ok),
        "fourst_over_threest_le_0p32_1_5TeV": bool(_req(n_4o3_tev_checked, n_req_tev) and f4o3_tev_ok),
        "unrot_refit_fallbacks_le_5": bool(_req(n_unrot_energies, n_req_all) and total_unrot_fb <= G_B1_FULL_MAX_UNROT_FB),
        "rot_refit_fallbacks_eq_0": bool(_req(n_energies, n_req_all) and total_rot_fb == G_B1_FULL_MAX_ROT_FB),
        "bwd_over_fwd_within_3pct_1_5TeV": bool(_req(n_bf_tev_checked, n_req_tev) and bf_tev_ok),
    }

    return {
        "gate_id": "G-B1-FULL",
        "passed": bool(all(checks.values())),
        "n_shards": n_shards,
        "expected_shards": int(exp_sh),
        "n_energies_present": int(n_energies),
        "refit_cursor_desyncs": int(desyncs),
        "duplicate_event_keys": int(dup_keys),
        "min_n_ift_mean": float(min_n_ift) if math.isfinite(min_n_ift) else None,
        "min_eta_2bw_point": float(min_eta_point) if math.isfinite(min_eta_point) else None,
        "min_eta_2bw_ci_hi": float(min_eta_ci_hi) if math.isfinite(min_eta_ci_hi) else None,
        "min_z_2bw_iqr68": float(min_z_point) if math.isfinite(min_z_point) else None,
        "min_z_2bw_ci_hi": float(min_z_ci_hi) if math.isfinite(min_z_ci_hi) else None,
        "p150_pull_iqr68": p150_pull_iqr68,
        "max_shrinkage_dev_15_100GeV": float(max_shrink_dev) if n_shrink_checked > 0 else None,
        "max_rot_over_unrot_iqr68": float(max_ru) if n_ru_checked > 0 else None,
        "total_unrot_refit_fallbacks": int(total_unrot_fb),
        "total_rot_refit_fallbacks": int(total_rot_fb),
        "max_bwd_over_fwd_dev_1_5TeV": float(max_bf_tev_dev) if n_bf_tev_checked > 0 else None,
        "counts_checked": {
            "eta": n_eta_checked,
            "kappa": n_kappa_checked,
            "pull_low": n_pull_low_checked,
            "pull_high": n_pull_high_checked,
            "shrinkage": n_shrink_checked,
            "rot_over_unrot": n_ru_checked,
            "fourst_over_threest_low": n_4o3_low_checked,
            "fourst_over_threest_tev": n_4o3_tev_checked,
            "bwd_over_fwd_tev": n_bf_tev_checked,
            "n_ift": n_ift_checked,
            "unrot_energies": n_unrot_energies,
        },
        "checks": checks,
    }


def evaluate_g_b2_mc24_gate(
    mc24_suite: Mapping[str, Any] | None,
    *,
    expected_shards_total: int = 100,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Evaluate `G-B2-MC24` acceptance gate across `100116` + `100117` (Roadmap §4)."""
    if not mc24_suite or not mc24_suite.get("present"):
        return {
            "gate_id": "G-B2-MC24",
            "passed": False,
            "present": False,
            "checks": {"mc24_present": False},
        }

    total_shards = int(mc24_suite.get("total_shards", 0))
    total_events = int(mc24_suite.get("total_events", 0))
    expected_events = int(mc24_suite.get("expected_total_events", 100000))
    deltas = mc24_suite.get("deltas_vs_stage12", {})
    datasets = mc24_suite.get("datasets", {})

    shards_ok = (
        bool(total_shards == expected_shards_total and total_events == expected_events)
        if not allow_partial
        else (total_shards > 0 and total_events > 0)
    )

    n_ds_checked = 0
    fake_drop_ok = True
    fake_le_13_ok = True
    eff_fwd_imp_ok = True
    eff_mrg_imp_ok = True
    iqr_hi_p_imp_ok = True
    extrap_gt_95_ok = True
    min_extrap_rate = float("inf")
    min_vetonu_rate = float("inf")
    worst_fake_rate = 0.0
    smallest_fake_drop_pp = float("inf")

    for dsid in MC24_DATASETS:
        if dsid not in deltas or dsid not in datasets:
            fake_drop_ok = fake_le_13_ok = eff_fwd_imp_ok = eff_mrg_imp_ok = iqr_hi_p_imp_ok = extrap_gt_95_ok = False
            continue
        n_ds_checked += 1
        dm_fwd = deltas[dsid].get("modes", {}).get("4station_ift_forward", {})
        dp_mrg = deltas[dsid].get("phys", {}).get("4station_ift_merge", {})

        # Fake rate drops >= 2.0 pp AND <= 13.0%
        dfake = dm_fwd.get("delta_fake_rate_pp")
        faft = dm_fwd.get("fake_rate_after")
        if dfake is not None and math.isfinite(float(dfake)):
            drop_pp = -float(dfake)
            smallest_fake_drop_pp = min(smallest_fake_drop_pp, drop_pp)
            if drop_pp < G_B2_MC24_MIN_FAKE_DROP_PP:
                fake_drop_ok = False
        else:
            fake_drop_ok = False

        if faft is not None and math.isfinite(float(faft)):
            worst_fake_rate = max(worst_fake_rate, float(faft))
            if float(faft) > G_B2_MC24_MAX_FAKE_RATE:
                fake_le_13_ok = False
        else:
            fake_le_13_ok = False

        # 4st_fwd & 4st_merge efficiency improves vs Stage 12
        deff_fwd = dm_fwd.get("delta_eff_pp")
        if deff_fwd is None or not math.isfinite(float(deff_fwd)) or float(deff_fwd) <= 0.0:
            eff_fwd_imp_ok = False
        deff_mrg = dp_mrg.get("delta_eff_pp")
        if deff_mrg is None or not math.isfinite(float(deff_mrg)) or float(deff_mrg) <= 0.0:
            eff_mrg_imp_ok = False

        # 4st IQR68 improves at > 100 GeV (`100-300` and `>300` bins)
        for pbin in ("100-300", ">300"):
            pb_rec = dm_fwd.get("qop_res_by_p", {}).get(pbin, {})
            ia = pb_rec.get("iqr68_after")
            ib = pb_rec.get("iqr68_before")
            if ia is None or ib is None or not (math.isfinite(float(ia)) and math.isfinite(float(ib))) or float(ia) >= float(ib):
                iqr_hi_p_imp_ok = False

        # NtupleDumper VetoStation1, VetoStation2, Trig valid extrapolation rate > 95%
        et = datasets[dsid].get("phys", {}).get("4station_ift_merge", {}).get("extrapolation_telemetry", {})
        stations = et.get("stations", {})
        vn_r = stations.get("VetoNu", {}).get("valid_rate", {}).get("rate")
        if vn_r is not None and math.isfinite(float(vn_r)):
            min_vetonu_rate = min(min_vetonu_rate, float(vn_r))
        for st_name in ("VetoStation1", "VetoStation2", "Trig"):
            st = stations.get(st_name, {})
            vr = st.get("valid_rate", {}).get("rate")
            if not st.get("branches_present", False) or vr is None or not math.isfinite(float(vr)):
                extrap_gt_95_ok = False
            else:
                min_extrap_rate = min(min_extrap_rate, float(vr))
                if float(vr) <= G_B2_MC24_MIN_EXTRAP_VALID:
                    extrap_gt_95_ok = False

    checks = {
        "mc24_present": True,
        "shards_100_complete": shards_ok,
        "both_datasets_100116_100117_checked": bool(n_ds_checked == len(MC24_DATASETS)),
        "fake_rate_drop_ge_2p0_pp": bool(n_ds_checked == len(MC24_DATASETS) and fake_drop_ok),
        "fake_rate_le_13p0_pct": bool(n_ds_checked == len(MC24_DATASETS) and fake_le_13_ok),
        "eff_4st_fwd_improved": bool(n_ds_checked == len(MC24_DATASETS) and eff_fwd_imp_ok),
        "eff_4st_merge_improved": bool(n_ds_checked == len(MC24_DATASETS) and eff_mrg_imp_ok),
        "iqr68_gt100GeV_improved": bool(n_ds_checked == len(MC24_DATASETS) and iqr_hi_p_imp_ok),
        "veto1_veto2_trig_extrap_gt_95pct": bool(n_ds_checked == len(MC24_DATASETS) and extrap_gt_95_ok),
    }

    return {
        "gate_id": "G-B2-MC24",
        "passed": bool(all(checks.values())),
        "present": True,
        "total_shards": total_shards,
        "expected_shards": int(expected_shards_total),
        "total_events": total_events,
        "expected_events": expected_events,
        "smallest_fake_drop_pp": float(smallest_fake_drop_pp) if math.isfinite(smallest_fake_drop_pp) else None,
        "worst_fake_rate": float(worst_fake_rate) if n_ds_checked > 0 else None,
        "min_veto_trig_extrap_valid_rate": float(min_extrap_rate) if math.isfinite(min_extrap_rate) else None,
        "min_vetonu_extrap_valid_rate": float(min_vetonu_rate) if math.isfinite(min_vetonu_rate) else None,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# Mode Runners: `--mode canary` and `--mode full`
# ---------------------------------------------------------------------------


def _build_crlb_subprocess_env(
    engine_bin: Path,
    base_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build an LCG-safe subprocess env matching `engine_bin`'s compiled ROOT RPATH.

    `stage14_crlb_engine` is linked against Athena 24.0.41's ROOT 6.28.12 with an embedded
    RPATH. Under `LCG_107` (ROOT 6.32), inheriting caller `ROOTSYS`/`LD_LIBRARY_PATH` causes
    ROOT 6.28 to `dlopen` LCG_107's `libRIO.so` and abort (`_ZTI15TVirtualMapFile`).
    Inspecting `readelf -d`, setting `ROOTSYS` to the RPATH's parent, stripping conflicting
    `ROOT_INCLUDE_PATH`/`CLING_STANDARD_PCH`, and prepending the RPATH lib dir to
    `LD_LIBRARY_PATH` guarantees clean execution while keeping `libvdt.so`/`libstdc++`.
    """
    env = dict(os.environ if base_env is None else base_env)
    rpath_entries: list[str] = []
    try:
        proc = subprocess.run(
            ["readelf", "-d", str(engine_bin)],
            check=False,
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                m = re.search(r"\((?:RPATH|RUNPATH)\).*?\[([^\]]+)\]", line)
                if m:
                    for raw in m.group(1).split(":"):
                        tok = raw.strip()
                        if tok and tok not in rpath_entries:
                            rpath_entries.append(tok)
    except OSError:
        pass

    root_lib: str | None = None
    for ent in rpath_entries:
        if "/ROOT/" in ent and ent.rstrip("/").endswith("/lib"):
            root_lib = ent.rstrip("/")
            break
    if root_lib is None:
        for ent in rpath_entries:
            p_ent = Path(ent)
            if p_ent.name == "lib" and (p_ent / "libRIO.so").is_file():
                root_lib = str(p_ent)
                break

    if root_lib is not None:
        env["ROOTSYS"] = str(Path(root_lib).parent)
        env.pop("ROOT_INCLUDE_PATH", None)
        env.pop("CLING_STANDARD_PCH", None)

    if rpath_entries:
        existing = [p for p in env.get("LD_LIBRARY_PATH", "").split(":") if p]
        merged: list[str] = []
        for p in list(rpath_entries) + existing:
            if p not in merged:
                merged.append(p)
        env["LD_LIBRARY_PATH"] = ":".join(merged)

    return env


def _run_stage14_crlb_engine_grid(
    engine_bin: Path,
    field_map: Path,
    wafer_geom: Path,
    acts_material: Path,
    g4_raytrace: Path,
    sigma_inputs_um: Mapping[str, float],
    out_json: Path,
    *,
    threads: int = 8,
) -> dict[str, Any]:
    """Run `stage14_crlb_engine --mode grid` with LCG-isolated ROOT subprocess environment."""
    sub_env = _build_crlb_subprocess_env(engine_bin)
    cmd = [
        str(engine_bin),
        "--mode",
        "grid",
        "--field-map",
        str(field_map),
        "--wafer-geom",
        str(wafer_geom),
        "--acts-material",
        str(acts_material),
        "--g4-raytrace",
        str(g4_raytrace),
        "--sigma-hit-mc-um",
        f"{sigma_inputs_um['sigma_hit_mc_um']:.6f}",
        "--sigma-w1-um",
        f"{sigma_inputs_um['sigma_w1_um']:.6f}",
        "--sigma-w2-um",
        f"{sigma_inputs_um['sigma_w2_um']:.6f}",
        "--sigma-w3p-um",
        f"{sigma_inputs_um['sigma_w3p_um']:.6f}",
        "--frac-w1",
        f"{sigma_inputs_um.get('frac_w1', 0.72):.6f}",
        "--frac-w2",
        f"{sigma_inputs_um.get('frac_w2', 0.25):.6f}",
        "--frac-w3p",
        f"{sigma_inputs_um.get('frac_w3p', 0.03):.6f}",
        "--output",
        str(out_json),
        "--threads",
        str(int(threads)),
    ]
    print(f"[INFO] Running Stage 14 CRLB grid engine: {' '.join(cmd)}")
    subprocess.run(cmd, check=True, env=sub_env)
    return json.loads(out_json.read_text(encoding="utf-8"))


def _run_stage14_crlb_engine_per_track_shards(
    engine_bin: Path,
    shard_roots: Sequence[str],
    field_map: Path,
    wafer_geom: Path,
    acts_material: Path,
    g4_raytrace: Path,
    sigma_inputs_um: Mapping[str, float],
    batch_label: str,
    *,
    threads: int = 8,
) -> dict[str, np.ndarray]:
    """Run `stage14_crlb_engine --mode per-track` across shards in parallel with LCG-isolated env."""
    sub_env = _build_crlb_subprocess_env(engine_bin)
    sigma_csv = (
        f"{sigma_inputs_um['sigma_w1_um']:.6f},"
        f"{sigma_inputs_um['sigma_w2_um']:.6f},"
        f"{sigma_inputs_um['sigma_w3p_um']:.6f}"
    )

    with tempfile.TemporaryDirectory(prefix=f"s14_crlb_{batch_label}_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        n_par = max(1, min(int(threads), len(shard_roots)))

        def _one_shard(idx_sr: tuple[int, str]) -> dict[str, np.ndarray]:
            idx, sr = idx_sr
            out_r = tmp_dir / f"{batch_label}_crlb_{idx:04d}.root"
            cmd = [
                str(engine_bin),
                "--mode",
                "per-track",
                "--tracks-root",
                str(sr),
                "--field-map",
                str(field_map),
                "--wafer-geom",
                str(wafer_geom),
                "--acts-material",
                str(acts_material),
                "--g4-raytrace",
                str(g4_raytrace),
                "--sigma-hit-mc-um",
                f"{sigma_inputs_um['sigma_hit_mc_um']:.6f}",
                "--sigma-by-width",
                sigma_csv,
                "--output-root",
                str(out_r),
                "--threads",
                "1",
            ]
            subprocess.run(cmd, check=True, env=sub_env)
            with uproot.open(out_r) as rf:
                tname = "tracks_crlb" if "tracks_crlb" in rf else "tracks_s13"
                tree = rf[tname]
                avail = set(tree.keys())
                cols = [c for c in CRLB_PER_TRACK_BRANCHES if c in avail]
                arrs = tree.arrays(cols, library="np")
            out_r.unlink(missing_ok=True)
            return arrs

        if n_par > 1 and len(shard_roots) > 1:
            with ThreadPoolExecutor(max_workers=n_par) as pool:
                parts = list(pool.map(_one_shard, list(enumerate(shard_roots))))
        else:
            parts = [_one_shard((i, sr)) for i, sr in enumerate(shard_roots)]

    c_keys = sorted(set.intersection(*(set(p.keys()) for p in parts)))
    return {k: np.concatenate([p[k] for p in parts]) for k in c_keys}


def _resolve_s13_sibling_shard_dir(
    explicit: Path | None,
    stage13_summary_path: Path,
    subdir_name: str,
    label: str,
) -> Path | None:
    """Resolve frozen Stage 13 shard directory: explicit path (fail-fast) or sibling `shards/<subdir>`."""
    if explicit is not None:
        if not explicit.is_dir():
            raise FileNotFoundError(f"Explicit {label} directory not found: {explicit}")
        return explicit
    cand = stage13_summary_path.resolve().parent.parent / "shards" / subdir_name
    if cand.is_dir():
        return cand
    return None


def _has_scan_mode_shards(batch_dir: Path, target_scan_mode: str) -> bool:
    """Return True iff `batch_dir` contains at least one shard matching `target_scan_mode`."""
    if not batch_dir.is_dir():
        return False
    norm_target = _normalize_scan_mode(target_scan_mode)
    for p in batch_dir.iterdir():
        sp = p / "summary.json"
        if p.is_dir() and sp.is_file():
            s_peek = json.loads(sp.read_text(encoding="utf-8"))
            if _normalize_scan_mode(s_peek.get("scan_mode", s_peek.get("scan_mode_int", ""))) == norm_target:
                return True
    return False


def _default_sigma_inputs(
    s13_summary: Mapping[str, Any],
    micro_hits_4st: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    return dict(
        s13_summary.get("microscopic_hits", {}).get("recommended_crlb_inputs_um")
        or (micro_hits_4st or {}).get("recommended_crlb_inputs_um")
        or {
            "sigma_hit_mc_um": SIGMA_PITCH_UM,
            "sigma_w1_um": SIGMA_PITCH_UM,
            "sigma_w2_um": SIGMA_PITCH_UM * 0.65,
            "sigma_w3p_um": SIGMA_PITCH_UM,
            "frac_w1": 0.72,
            "frac_w2": 0.25,
            "frac_w3p": 0.03,
        }
    )


def _require_crlb_runtime_files(
    *,
    crlb_bin: Path | None,
    wafer_geom: Path | None,
    field_map: Path,
    acts_material: Path,
    g4_raytrace: Path,
    context: str,
) -> None:
    missing: list[str] = []
    for name, path_obj in (
        ("crlb_bin", crlb_bin),
        ("wafer_geom", wafer_geom),
        ("field_map", field_map),
        ("acts_material", acts_material),
        ("g4_raytrace", g4_raytrace),
    ):
        if path_obj is None or not path_obj.is_file():
            missing.append(f"{name}={path_obj}")
    if missing:
        raise FileNotFoundError(
            f"Missing required Stage 14 CRLB runtime inputs for {context} "
            f"(pass --skip-crlb-run to explicitly skip CRLB execution): {', '.join(missing)}"
        )


def _load_crlb_grid(crlb_grid_path: Path | None) -> dict[str, Any] | None:
    if crlb_grid_path is not None and crlb_grid_path.is_file():
        g = json.loads(crlb_grid_path.read_text(encoding="utf-8"))
        g["loaded_from"] = str(crlb_grid_path)
        return g
    return None


def _attach_per_track_crlb_if_available(
    batch: dict[str, Any],
    *,
    crlb_root: Path | None,
    crlb_bin: Path | None,
    wafer_geom: Path | None,
    field_map: Path,
    acts_material: Path,
    g4_raytrace: Path,
    sigma_inputs: Mapping[str, float],
    skip_crlb_run: bool,
    workers: int,
) -> None:
    if not batch["crlb"]:
        if crlb_root is not None:
            if not crlb_root.is_file():
                raise FileNotFoundError(f"Explicit per-track CRLB ROOT not found: {crlb_root}")
            batch["crlb"] = _load_precomputed_crlb_root(crlb_root)
        elif not skip_crlb_run:
            _require_crlb_runtime_files(
                crlb_bin=crlb_bin,
                wafer_geom=wafer_geom,
                field_map=field_map,
                acts_material=acts_material,
                g4_raytrace=g4_raytrace,
                context=f"per-track CRLB on {batch['batch_label']}",
            )
            assert crlb_bin is not None and wafer_geom is not None
            print(f"[INFO] Running parallel Stage 14 per-track CRLB engine on {batch['batch_label']}...")
            batch["crlb"] = _run_stage14_crlb_engine_per_track_shards(
                crlb_bin,
                batch["shard_roots"],
                field_map,
                wafer_geom,
                acts_material,
                g4_raytrace,
                sigma_inputs,
                batch["batch_label"],
                threads=workers,
            )

    if batch["crlb"]:
        n_expected = int(batch["n_track_rows"])
        for ck, cv in batch["crlb"].items():
            if int(cv.size) != n_expected:
                raise ValueError(
                    f"Per-track CRLB row mismatch in {batch['batch_label']}/{ck}: "
                    f"got {cv.size}, expected {n_expected}"
                )


def run_canary_mode(args: argparse.Namespace) -> dict[str, Any]:
    """Execute `--mode canary`: evaluate `S14-B0` against frozen Stage 13 summary."""
    if not args.stage13_summary.is_file():
        raise FileNotFoundError(f"Frozen Stage 13 summary not found: {args.stage13_summary}")
    s13_summary = json.loads(args.stage13_summary.read_text(encoding="utf-8"))

    canary_dir = args.canary_dir or (args.results_root / "canary" / "shards")
    out_dir = args.output_dir or (args.results_root / "canary")
    out_dir.mkdir(parents=True, exist_ok=True)

    # Strictly load Stage 14 CRLB grid (NEVER silently fall back to legacy Stage 13 chimera grid!)
    crlb_grid = _load_crlb_grid(args.crlb_grid_json)
    if crlb_grid is None and not args.skip_crlb_run:
        raise FileNotFoundError(
            f"Stage 14 CRLB grid not found (refusing legacy Stage 13 chimera fallback): "
            f"{args.crlb_grid_json}"
        )

    sigma_inputs = _default_sigma_inputs(s13_summary)

    print(f"[INFO] Loading S14-B0 Canary 3-ST shards from {canary_dir}...")
    batch_3st = load_stage14_gun_batch(
        canary_dir,
        "S14-B0_canary_3st",
        manifest_path=args.canary_manifest,
        scan_mode_filter="3st",
        workers=args.workers,
        allow_partial=args.allow_partial,
        read_hits=False,
        raise_on_desync=False,
    )
    print(f"[INFO] Loading S14-B0 Canary 4-ST shards from {canary_dir}...")
    batch_4st = load_stage14_gun_batch(
        canary_dir,
        "S14-B0_canary_4st",
        manifest_path=args.canary_manifest,
        scan_mode_filter="4st",
        workers=args.workers,
        allow_partial=args.allow_partial,
        read_hits=False,
        raise_on_desync=False,
    )

    # Attach per-track CRLB to both canary batches for exact apples-to-apples kappa_KF & eta_2bw!
    for c_batch in (batch_3st, batch_4st):
        _attach_per_track_crlb_if_available(
            c_batch,
            crlb_root=None,
            crlb_bin=args.crlb_bin,
            wafer_geom=args.wafer_geom,
            field_map=args.field_map,
            acts_material=args.acts_material,
            g4_raytrace=args.g4_raytrace,
            sigma_inputs=sigma_inputs,
            skip_crlb_run=args.skip_crlb_run,
            workers=args.workers,
        )

    # Auto-resolve frozen Stage 13 S13-B1 shard directory for lightweight n_meas hit counts
    s13_b1_dir = _resolve_s13_sibling_shard_dir(
        args.s13_b1_dir, args.stage13_summary, "scan3st", "--s13-b1-dir"
    )
    s13_b1_hc = (
        extract_lightweight_hit_counts_from_shards(s13_b1_dir, workers=args.workers)
        if s13_b1_dir is not None
        else {}
    )

    arms_3st, _ = analyze_stage14_batch_arms(
        batch_3st, crlb_grid=crlb_grid, n_boot=args.n_boot, seed=args.seed + 100, workers=args.workers
    )
    arms_4st, _ = analyze_stage14_batch_arms(
        batch_4st, crlb_grid=crlb_grid, n_boot=args.n_boot, seed=args.seed + 200, workers=args.workers
    )
    paired_4st = analyze_stage14_paired_ratios(
        batch_4st,
        s13_summary=s13_summary,
        s14_4st_arms=arms_4st,
        crlb_grid=crlb_grid,
        n_boot=args.n_boot,
        seed=args.seed + 300,
        workers=args.workers,
    )

    parity_3st, gate_3st = evaluate_canary_3st_parity_and_gate(
        batch_3st,
        arms_3st,
        s13_summary,
        s13_b1_hit_counts=s13_b1_hc,
        allow_partial=args.allow_partial,
    )
    gate_4st = evaluate_canary_4st_gate(
        batch_4st,
        arms_4st,
        paired_4st,
        s13_summary=s13_summary,
        allow_partial=args.allow_partial,
    )

    # Prioritize 4ST HARD_STOP whenever G-B0-4ST fails (even if G-B0-3ST also failed)
    if not gate_4st["passed"]:
        combined_next_action = gate_4st["next_action"]
    elif not gate_3st["passed"]:
        combined_next_action = "INVESTIGATE_3ST_REGRESSION_BEFORE_B1"
    else:
        combined_next_action = gate_4st["next_action"]

    report = {
        "schema_version": 1,
        "mode": "canary",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "calypso_git_sha": CALYPSO_STAGE14_GIT_SHA,
        "branch": CALYPSO_STAGE14_BRANCH,
        "frame": "physical_faser_F",
        "units": {"p": "GeV", "qop": "GeV^-1", "position": "mm", "angle": "rad", "walltime": "min"},
        "n_boot": int(args.n_boot),
        "seed": int(args.seed),
        "inputs": {
            "canary_dir": str(canary_dir),
            "stage13_summary": str(args.stage13_summary),
            "crlb_grid": (crlb_grid or {}).get("loaded_from"),
            "s13_b1_hit_counts_dir": str(s13_b1_dir) if s13_b1_dir is not None else None,
        },
        "coverage": {
            "canary_3st": {
                "n_shards": batch_3st["n_shards"],
                "total_events": batch_3st["total_events"],
                "n_track_rows": batch_3st["n_track_rows"],
                "duplicate_event_keys": batch_3st["duplicate_event_keys"],
                "refit_cursor_desyncs": batch_3st["refit_cursor_desyncs"],
                "walltimes_by_shard": batch_3st["walltimes_by_shard"],
            },
            "canary_4st": {
                "n_shards": batch_4st["n_shards"],
                "total_events": batch_4st["total_events"],
                "n_track_rows": batch_4st["n_track_rows"],
                "duplicate_event_keys": batch_4st["duplicate_event_keys"],
                "refit_cursor_desyncs": batch_4st["refit_cursor_desyncs"],
                "walltimes_by_shard": batch_4st["walltimes_by_shard"],
            },
        },
        "gates": {
            "G-B0-3ST": gate_3st,
            "G-B0-4ST": gate_4st,
            "all_passed": bool(gate_3st["passed"] and gate_4st["passed"]),
            "recommend_split_high_p": bool(gate_4st["recommend_split_high_p"]),
            "next_action": combined_next_action,
        },
        "canary_3st_vs_s13_b1_parity": parity_3st,
        "canary_3st_arms": arms_3st,
        "canary_4st_arms": arms_4st,
        "canary_4st_paired_ratios": paired_4st,
    }

    report_path = out_dir / "canary_gate_report.json"
    write_strict_json(report_path, report)
    print(f"[INFO] Wrote {report_path}")
    print(
        f"[INFO] Canary Verdicts: G-B0-3ST={'PASS' if gate_3st['passed'] else 'FAIL'}, "
        f"G-B0-4ST={'PASS' if gate_4st['passed'] else 'FAIL'}, "
        f"5TeV_wall={gate_4st['walltime_5tev_min']} min, "
        f"recommend_split_high_p={gate_4st['recommend_split_high_p']}"
    )
    return report


def run_full_mode(args: argparse.Namespace) -> dict[str, Any]:
    """Execute `--mode full`: merge S13-B1 + S14-B1 + S13-B2 + S14-B0 + S14-B2 + CRLB."""
    if not args.stage13_summary.is_file():
        raise FileNotFoundError(f"Frozen Stage 13 summary not found: {args.stage13_summary}")
    s13_summary = json.loads(args.stage13_summary.read_text(encoding="utf-8"))

    s12_summary: dict[str, Any] | None = None
    if args.stage12_summary is not None and args.stage12_summary.is_file():
        s12_summary = json.loads(args.stage12_summary.read_text(encoding="utf-8"))

    b1_dir = args.b1_dir or (args.results_root / "shards" / "scan4st")
    canary_dir = args.canary_dir or (args.results_root / "canary" / "shards")
    mc24_dir = args.mc24_dir or (args.results_root / "mc24_val" / "shards")
    out_dir = args.output_dir or (args.results_root / "analysis")
    out_dir.mkdir(parents=True, exist_ok=True)

    bin_counts: dict[str, Any] = {}

    # 1. Load & verify S14-B1 (4ST Fixed, 124 or 140 shards, 43,400 evts)
    print(f"[INFO] Loading & verifying S14-B1 4-ST Fixed shards from {b1_dir}...")
    batch_4st = load_stage14_gun_batch(
        b1_dir,
        "S14-B1_4st_fixed",
        manifest_path=args.b1_manifest,
        workers=args.workers,
        allow_partial=args.allow_partial,
        read_hits=True,
        raise_on_desync=False,
    )
    print(
        f"[INFO] S14-B1 verified: {batch_4st['n_shards']} shards, "
        f"{batch_4st['total_events']:,} evts, {batch_4st['n_track_rows']:,} track rows, "
        f"0 dup EventKeys, {batch_4st['refit_cursor_desyncs']} cursor desyncs."
    )

    # 2. Microscopic 24-wafer SCT cluster resolution audit on S14-B1
    # Use workers=1 to avoid fork-after-threads inside stage13_prong_a_extract under LCG_107
    micro_hits_4st: dict[str, Any] = {"present": False}
    if batch_4st["hits"]:
        print("[INFO] Running microscopic 24-wafer SCT hit audit on S14-B1...")
        micro_hits_4st, micro_hists_4st = analyze_microscopic_hits(
            batch_4st["hits"],
            n_boot=min(args.n_boot, 2000),
            seed=args.seed + 50,
            workers=1,
        )
        bin_counts["microscopic_hits_4st_fixed"] = micro_hists_4st

    sigma_inputs = _default_sigma_inputs(s13_summary, micro_hits_4st=micro_hits_4st)

    # 3. Load or generate Stage 14 CRLB grid (NEVER silently fall back to legacy Stage 13 chimera!)
    crlb_grid_s14 = _load_crlb_grid(args.crlb_grid_json)
    if crlb_grid_s14 is None:
        if args.skip_crlb_run:
            raise FileNotFoundError(
                f"Stage 14 CRLB grid not found with --skip-crlb-run "
                f"(refusing legacy Stage 13 chimera fallback): {args.crlb_grid_json}"
            )
        _require_crlb_runtime_files(
            crlb_bin=args.crlb_bin,
            wafer_geom=args.wafer_geom,
            field_map=args.field_map,
            acts_material=args.acts_material,
            g4_raytrace=args.g4_raytrace,
            context="Stage 14 CRLB grid generation",
        )
        grid_out = out_dir / "crlb_grid_stage14.json"
        crlb_grid_s14 = _run_stage14_crlb_engine_grid(
            args.crlb_bin,
            args.field_map,
            args.wafer_geom,
            args.acts_material,
            args.g4_raytrace,
            sigma_inputs,
            grid_out,
            threads=args.workers,
        )
        crlb_grid_s14["loaded_from"] = str(grid_out)
    p_dense = np.geomspace(10.0, 5000.0, 40)
    crlb_grid_s14.setdefault("analytic_l0_l1", build_analytic_l0_l1_grid(p_dense))

    crlb_grid_s13 = _load_crlb_grid(args.stage13_crlb_grid_json) or s13_summary.get("crlb_grid")

    # 4. Attach per-track CRLB to S14-B1 (embedded, precomputed, or stage14_crlb_engine; fail fast if missing)
    _attach_per_track_crlb_if_available(
        batch_4st,
        crlb_root=args.b1_crlb_root,
        crlb_bin=args.crlb_bin,
        wafer_geom=args.wafer_geom,
        field_map=args.field_map,
        acts_material=args.acts_material,
        g4_raytrace=args.g4_raytrace,
        sigma_inputs=sigma_inputs,
        skip_crlb_run=args.skip_crlb_run,
        workers=args.workers,
    )

    # 5. Parallel 10k-bootstrap Golden-Sanity evaluation on S14-B1
    print(f"[INFO] Computing S14-B1 4-ST Fixed Golden-Sanity metrics ({args.n_boot} bootstrap, {args.workers} workers)...")
    s14_4st_arms, hists_4st = analyze_stage14_batch_arms(
        batch_4st,
        crlb_grid=crlb_grid_s14,
        n_boot=args.n_boot,
        seed=args.seed + 200,
        workers=args.workers,
    )
    bin_counts["s14_b1_4st_fixed"] = hists_4st

    # 6. Parallel paired & unpaired ratios (including rot_over_unrot_4st_ckf!)
    print("[INFO] Computing paired & unpaired event-level bootstrap ratios...")
    paired_ratios = analyze_stage14_paired_ratios(
        batch_4st,
        s13_summary=s13_summary,
        s14_4st_arms=s14_4st_arms,
        crlb_grid=crlb_grid_s14,
        n_boot=args.n_boot,
        seed=args.seed + 400,
        workers=args.workers,
    )

    # 7. Lightweight hit-count enrichment for frozen S13-B1 & S13-B2 (auto-resolved sibling dirs, no re-bootstrap!)
    s13_b1_dir = _resolve_s13_sibling_shard_dir(
        args.s13_b1_dir, args.stage13_summary, "scan3st", "--s13-b1-dir"
    )
    s13_b2_dir = _resolve_s13_sibling_shard_dir(
        args.s13_b2_dir, args.stage13_summary, "scan4st", "--s13-b2-dir"
    )
    s13_b1_hc = (
        extract_lightweight_hit_counts_from_shards(s13_b1_dir, workers=args.workers)
        if s13_b1_dir is not None
        else {}
    )
    s13_b2_hc = (
        extract_lightweight_hit_counts_from_shards(s13_b2_dir, workers=args.workers)
        if s13_b2_dir is not None
        else {}
    )

    # 8. Build 6-Curve Hero Table, Before-vs-After Deltas, and 4-ST Waterfalls (15, 60, 2000 GeV)
    six_curves = build_six_curve_summary(
        s13_3st_arms=s13_summary.get("prong_b_3st", {}),
        s14_4st_arms=s14_4st_arms,
        crlb_grid=crlb_grid_s14,
        s13_b1_hit_counts=s13_b1_hc,
    )
    before_vs_after = build_4st_before_vs_after(
        s13_4st_before_arms=s13_summary.get("prong_b_4st", {}),
        s14_4st_after_arms=s14_4st_arms,
        s13_b2_hit_counts=s13_b2_hc,
    )
    waterfalls_4st = build_4st_waterfalls(s14_4st_arms, crlb_grid_s14)

    # 9. Optional S14-B0 3-ST Canary vs S13-B1 Parity Table (for fig05_3st_regression_parity)
    # Only skip when canary_dir has no 3-ST shards (never swallow corrupt-shard RuntimeErrors!)
    canary_3st_parity: dict[str, Any] = {"present": False}
    canary_3st_gate: dict[str, Any] = {"gate_id": "G-B0-3ST", "present": False, "passed": False}
    if _has_scan_mode_shards(canary_dir, "3st"):
        c3_batch = load_stage14_gun_batch(
            canary_dir,
            "S14-B0_canary_3st",
            scan_mode_filter="3st",
            workers=args.workers,
            allow_partial=True,
            read_hits=False,
            raise_on_desync=False,
        )
        _attach_per_track_crlb_if_available(
            c3_batch,
            crlb_root=None,
            crlb_bin=args.crlb_bin,
            wafer_geom=args.wafer_geom,
            field_map=args.field_map,
            acts_material=args.acts_material,
            g4_raytrace=args.g4_raytrace,
            sigma_inputs=sigma_inputs,
            skip_crlb_run=args.skip_crlb_run,
            workers=args.workers,
        )
        c3_arms, _ = analyze_stage14_batch_arms(
            c3_batch, crlb_grid=crlb_grid_s14, n_boot=args.n_boot, seed=args.seed + 600, workers=args.workers
        )
        canary_3st_parity, canary_3st_gate = evaluate_canary_3st_parity_and_gate(
            c3_batch,
            c3_arms,
            s13_summary,
            s13_b1_hit_counts=s13_b1_hc,
            allow_partial=args.allow_partial,
        )

    # 10. Merge S14-B2 MC24 (100116 + 100117) vs frozen Stage 12 summary (if present)
    mc24_suite: dict[str, Any] = {"present": False}
    if (mc24_dir / "mc").is_dir():
        print(f"[INFO] Merging S14-B2 MC24 shards from {mc24_dir}...")
        mc24_suite = merge_mc24_stage14_suite(
            mc24_dir,
            stage12_summary=s12_summary,
            datasets=MC24_DATASETS,
            expected_events_per_ds=args.mc24_expected_events_per_ds,
            allow_partial=args.allow_partial,
            n_boot=min(args.n_boot, 500),
        )
        # Store compact MC24 q/p histograms in bin_counts.json
        mc_hists: dict[str, Any] = {}
        for dsid, drec in mc24_suite.get("datasets", {}).items():
            mc_hists[dsid] = {
                "4station_ift_forward_qop_res": drec["extra"]["4station_ift_forward"]["hist_qop_res"],
                "4station_ift_merge_qop_res": drec["phys"].get("4station_ift_merge", {}).get("muon_merge_truth", {}).get("hist_qop_res", {}),
            }
        bin_counts["mc24_s14_b2"] = mc_hists

    # 11. Evaluate Quantitative Acceptance Gates (`G-B1-FULL`, `G-B2-MC24`)
    gate_b1 = evaluate_g_b1_full_gate(
        batch_4st,
        s14_4st_arms,
        paired_ratios,
        expected_shards=args.expected_b1_shards,
        allow_partial=args.allow_partial,
    )
    gate_b2 = evaluate_g_b2_mc24_gate(
        mc24_suite,
        expected_shards_total=args.expected_mc24_shards,
        allow_partial=args.allow_partial,
    )

    summary = {
        "schema_version": 1,
        "mode": "full",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "calypso_git_sha": CALYPSO_STAGE14_GIT_SHA,
        "calypso_base_git_sha": "17d5d485789c67ff384141cfd1882231fce3e28f",
        "branch": CALYPSO_STAGE14_BRANCH,
        "frame": "physical_faser_F",
        "reference_surfaces": {
            "3st": "z_F = -10.0 mm gun -> target plane z_ref ~ 0 mm (S1 entrance)",
            "4st": "z_F = -1915.0 mm gun -> target plane z_ref ~ -1908 mm (IFT entrance, inside Station_0)",
        },
        "units": {"p": "GeV", "qop": "GeV^-1", "position": "mm", "hit_residual": "um", "angle": "rad", "B": "T"},
        "n_boot": int(args.n_boot),
        "workers": int(args.workers),
        "seed": int(args.seed),
        "coverage": {
            "s13_b1_3st_frozen": s13_summary.get("coverage", {}).get("b1_3st"),
            "s13_b2_4st_before_frozen": s13_summary.get("coverage", {}).get("b2_4st"),
            "s14_b1_4st_fixed": {
                "n_shards": batch_4st["n_shards"],
                "expected_shards": batch_4st["expected_shards"],
                "missing_shards": batch_4st["missing_shards"],
                "total_events": batch_4st["total_events"],
                "expected_events": batch_4st["expected_events"],
                "n_track_rows": batch_4st["n_track_rows"],
                "n_hit_rows": batch_4st["n_hit_rows"],
                "has_n_ift": batch_4st["has_n_ift"],
                "duplicate_event_keys": batch_4st["duplicate_event_keys"],
                "refit_cursor_desyncs": batch_4st["refit_cursor_desyncs"],
                "max_sign_check_diff_mm": batch_4st["max_sign_check_diff_mm"],
            },
            "s14_b2_mc24": (
                {
                    "total_shards": mc24_suite["total_shards"],
                    "total_events": mc24_suite["total_events"],
                    "expected_total_events": mc24_suite["expected_total_events"],
                    "datasets": mc24_suite["datasets_checked"],
                }
                if mc24_suite.get("present")
                else None
            ),
        },
        "acceptance_gates": {
            "G-B1-FULL": gate_b1,
            "G-B2-MC24": gate_b2,
            "G-B0-3ST": canary_3st_gate,
            "all_passed": bool(gate_b1["passed"] and (gate_b2["passed"] if mc24_suite.get("present") else False)),
        },
        "six_curves": six_curves,
        "paired_ratios": paired_ratios,
        "before_vs_after_4st": before_vs_after,
        "waterfall_4st": waterfalls_4st,
        "canary_3st_vs_s13_b1_parity": canary_3st_parity,
        "mc24_validation": mc24_suite,
        "crlb_grid_stage14": crlb_grid_s14,
        "crlb_grid_stage13_frozen": crlb_grid_s13,
        "microscopic_hits_4st_fixed": micro_hits_4st,
        "s14_b1_4st_fixed_arms": s14_4st_arms,
        "s13_b1_3st_frozen_arms": s13_summary.get("prong_b_3st", {}),
        "s13_b2_4st_before_frozen_arms": s13_summary.get("prong_b_4st", {}),
    }

    summary_path = out_dir / "stage14_summary.json"
    bin_counts_path = out_dir / "bin_counts.json"
    write_strict_json(summary_path, summary)
    write_strict_json(bin_counts_path, bin_counts)
    print(f"[INFO] Wrote {summary_path}")
    print(f"[INFO] Wrote {bin_counts_path}")
    print(
        f"[INFO] Full Gates: G-B1-FULL={'PASS' if gate_b1['passed'] else 'FAIL'}, "
        f"G-B2-MC24={'PASS' if gate_b2['passed'] else 'FAIL'}"
    )
    return summary


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stage 14 Module M4: 6-Curve Gluckstern-Billoir Analysis & Canary/Full Gate Engine."
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=["canary", "full"],
        help="Operating mode: 'canary' (S14-B0 G-B0-3ST/4ST) or 'full' (6-curve hero + MC24 + G-B1/B2).",
    )
    parser.add_argument("--results-root", type=Path, default=DEFAULT_STAGE14_ROOT)
    parser.add_argument("--stage13-summary", type=Path, default=DEFAULT_STAGE13_SUMMARY)
    parser.add_argument("--stage12-summary", type=Path, default=DEFAULT_STAGE12_SUMMARY)
    parser.add_argument("--s13-b1-dir", type=Path, default=None, help="Optional frozen S13-B1 shards for hit counts")
    parser.add_argument("--s13-b2-dir", type=Path, default=None, help="Optional frozen S13-B2 shards for hit counts")
    parser.add_argument("--canary-dir", type=Path, default=None, help="S14-B0 canary shards dir")
    parser.add_argument("--canary-manifest", type=Path, default=None, help="Optional S14-B0 tasks.json manifest")
    parser.add_argument("--b1-dir", type=Path, default=None, help="S14-B1 4ST Fixed shards dir")
    parser.add_argument("--b1-manifest", type=Path, default=None, help="Optional S14-B1 tasks.json manifest")
    parser.add_argument("--expected-b1-shards", type=int, default=None, help="Expected S14-B1 shard count (124 or 140)")
    parser.add_argument("--mc24-dir", type=Path, default=None, help="S14-B2 MC24 shards root (containing mc/100116,100117)")
    parser.add_argument("--mc24-expected-events-per-ds", type=int, default=50000)
    parser.add_argument("--expected-mc24-shards", type=int, default=100)
    parser.add_argument("--crlb-grid-json", type=Path, default=DEFAULT_STAGE14_CRLB_GRID)
    parser.add_argument("--stage13-crlb-grid-json", type=Path, default=DEFAULT_STAGE13_CRLB_GRID)
    parser.add_argument("--crlb-bin", "--crlb-engine-bin", dest="crlb_bin", type=Path, default=DEFAULT_STAGE14_CRLB_BIN)
    parser.add_argument("--b1-crlb-root", type=Path, default=None, help="Precomputed per-track CRLB ROOT for S14-B1")
    parser.add_argument("--field-map", type=Path, default=DEFAULT_FIELD_MAP)
    parser.add_argument("--wafer-geom", type=Path, default=DEFAULT_WAFER_GEOM)
    parser.add_argument("--acts-material", type=Path, default=DEFAULT_STAGE14_ACTS_MATERIAL)
    parser.add_argument("--g4-raytrace", type=Path, default=DEFAULT_G4_RAYTRACE)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--n-boot", type=int, default=10000)
    parser.add_argument("--workers", "--threads", dest="workers", type=int, default=8)
    parser.add_argument("--seed", type=int, default=14001)
    parser.add_argument("--skip-crlb-run", action="store_true", help="Do not invoke C++ stage14_crlb_engine")
    parser.add_argument("--allow-partial", action="store_true", help="Allow partial shard coverage")
    parser.add_argument("--fail-on-gate", action="store_true", help="Exit non-zero if acceptance gates fail")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.mode == "canary":
        report = run_canary_mode(args)
        if args.fail_on_gate and not report["gates"]["all_passed"]:
            return 1
        return 0

    summary = run_full_mode(args)
    if args.fail_on_gate and not summary["acceptance_gates"]["all_passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
