#!/usr/bin/env python3
"""Stage 16B MC24 Native Merge Canary Comparator (`BUG-M2..M5` Before/After Diff).

Compares fixed `MergeTracksAlg` builds against unmodified-merge controls on IDENTICAL
events `(dataset_id, file_id, source_entry)` produced by `mc24_mu_merge_canary`:
  - `build_id=1` (`s16_unrot`) vs `build_id=3` (`s16_unrot_unmod_merge`)
  - `build_id=2` (`s16_rot`)   vs `build_id=4` (`s16_rot_unmod_merge`)
across both `col_id=4` (`3st_merge`) and `col_id=5` (`4st_merge`):
  - `n_tracks`, `n_events_with_tracks`, `n_prl_good`, `n_prl_flip`,
    `n_prl_full4st_good`, `n_prl_full4st_flip`, `n_in_st0_nonzero`
  - `is_forward` breakdown & per-event direction flips
  - `z0_mm` / `z1_mm` distributions & per-event shifts (`|Δz0| > 1 mm`)
  - Rescued `BUG-M3` events (`unmod` 0 tracks -> `fixed` >= 1 track, especially in `4st_merge`)
  - `official_master` `3st_merge` (`build_id=0, col_id=4`) sanity check against
    frozen Stage 15 `official_master` `3st_bwd` (`col_id=0`) & `3st_fwd` (`col_id=1`).

All physical quantities are in the FASER / NtupleDumper frame (`p` in GeV, positions in mm).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
from pathlib import Path
import sys
from typing import Any, Sequence

import numpy as np

BUILD_ID_TO_NAME: dict[int, str] = {
    0: "official_master",
    1: "s16_unrot",
    2: "s16_rot",
    3: "s16_unrot_unmod_merge",
    4: "s16_rot_unmod_merge",
}

COL_ID_TO_NAME: dict[int, str] = {
    0: "3st_bwd",
    1: "3st_fwd",
    2: "4st_bwd",
    3: "4st_fwd",
    4: "3st_merge",
    5: "4st_merge",
}

CANARY_PAIRS: tuple[tuple[str, int, int], ...] = (
    ("s16_unrot_fixed_vs_unmod", 1, 3),
    ("s16_rot_fixed_vs_unmod", 2, 4),
)

MERGE_COLS: tuple[int, ...] = (4, 5)
MIN_PURITY_F32 = np.float32(0.70)
MAX_ALIGN_DP_MEV = 1e-3

EVENT_BRANCHES: tuple[str, ...] = (
    "dataset_id",
    "file_id",
    "source_entry",
    "event_id",
    "primary_pdg",
    "q_true",
    "primary_barcode",
    "p_gen_GeV",
)

TRACK_BASE_BRANCHES: tuple[str, ...] = (
    "event_row",
    "source_entry",
    "build_id",
    "col_id",
    "long_tracks",
    "track_idx",
    "q_reco",
    "p0_GeV",
    "px0_GeV",
    "py0_GeV",
    "pz0_GeV",
    "chi2",
    "ndof",
    "n_meas",
    "n_layers",
    "in_st0",
    "in_st1",
    "in_st2",
    "in_st3",
    "r_max_mm",
    "x_vetonu_mm",
    "y_vetonu_mm",
    "is_forward",
    "track_truth_bc",
    "truth_hit_ratio",
)


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def compute_prl_masks(
    events: dict[str, np.ndarray],
    tracks: dict[str, np.ndarray],
) -> dict[str, np.ndarray]:
    """Compute exact Stage 15/16 PRL2412 selection masks for every track row."""
    n_trk = len(tracks["event_row"])
    if n_trk == 0:
        empty = np.zeros(0, dtype=bool)
        return {
            "prl_good": empty,
            "prl_flip": empty,
            "prl_full4st_good": empty,
            "prl_full4st_flip": empty,
        }

    ev_idx = tracks["event_row"].astype(np.int64, copy=False)
    ev_bc = events["primary_barcode"][ev_idx]
    ev_q = events["q_true"][ev_idx]

    x_v = tracks["x_vetonu_mm"].astype(np.float64, copy=False)
    y_v = tracks["y_vetonu_mm"].astype(np.float64, copy=False)
    vetonu_ok = (
        np.isfinite(x_v)
        & np.isfinite(y_v)
        & (np.abs(x_v) < 1.0e5)
        & (np.abs(y_v) < 1.0e5)
        & (np.hypot(x_v, y_v) < 120.0)
    )

    px = tracks["px0_GeV"].astype(np.float64, copy=False)
    py = tracks["py0_GeV"].astype(np.float64, copy=False)
    pz = tracks["pz0_GeV"].astype(np.float64, copy=False)
    with np.errstate(divide="ignore", invalid="ignore"):
        angle = np.hypot(px, py) / np.abs(pz)
    angle_ok = (
        np.isfinite(px)
        & np.isfinite(py)
        & np.isfinite(pz)
        & (np.abs(pz) > 0.0)
        & (angle < 0.025)
    )

    chi2 = tracks["chi2"].astype(np.float64, copy=False)
    ndof = tracks["ndof"].astype(np.float64, copy=False)
    with np.errstate(divide="ignore", invalid="ignore"):
        red_chi2 = chi2 / ndof
    chi2_ok = (ndof > 0.0) & np.isfinite(chi2) & (red_chi2 < 25.0)

    rmax = tracks["r_max_mm"].astype(np.float64, copy=False)
    rmax_ok = np.isfinite(rmax) & (rmax >= 0.0) & (rmax < 95.0)

    base_prl = (
        (tracks["long_tracks"] == 1)
        & chi2_ok
        & (tracks["n_layers"] >= 7)
        & (tracks["n_meas"] >= 14)
        & rmax_ok
        & vetonu_ok
        & angle_ok
        & (tracks["in_st1"] > 0)
        & (tracks["in_st2"] > 0)
        & (tracks["in_st3"] > 0)
    )

    purity = tracks["truth_hit_ratio"].astype(np.float32, copy=False)
    primary_ok = (
        (ev_bc > 0)
        & (tracks["track_truth_bc"] == ev_bc)
        & ((purity < np.float32(0.0)) | (purity >= MIN_PURITY_F32))
    )

    q_reco = tracks["q_reco"]
    valid_q = (q_reco != 0) & (ev_q != 0)
    prl_good = base_prl & primary_ok & valid_q
    prl_flip = prl_good & (q_reco != ev_q)
    prl_full4st_good = prl_good & (tracks["in_st0"] > 0)
    prl_full4st_flip = prl_full4st_good & (q_reco != ev_q)
    return {
        "prl_good": prl_good,
        "prl_flip": prl_flip,
        "prl_full4st_good": prl_full4st_good,
        "prl_full4st_flip": prl_full4st_flip,
    }


def summarize_stream(
    n_events: int,
    tracks: dict[str, np.ndarray],
    masks: dict[str, np.ndarray],
    sel: np.ndarray,
) -> dict[str, Any]:
    """Compute aggregate metrics for one (build_id, col_id) stream slice."""
    idx = np.flatnonzero(sel)
    n_tracks = int(idx.size)
    if n_tracks == 0:
        return {
            "n_tracks": 0,
            "n_events_with_tracks": 0,
            "n_prl_good": 0,
            "n_prl_flip": 0,
            "n_prl_full4st_good": 0,
            "n_prl_full4st_flip": 0,
            "n_in_st0_nonzero": 0,
            "n_is_forward": 0,
            "n_is_backward": 0,
            "n_is_forward_missing": 0,
            "frac_is_forward": None,
            "n_finite_z0": 0,
            "median_z0_mm": None,
            "mean_z0_mm": None,
            "frac_z0_lt_m1500": None,
            "n_finite_z1": 0,
            "median_z1_mm": None,
        }

    ev_rows = tracks["event_row"][idx]
    n_ev_with_trk = int(np.unique(ev_rows).size)
    is_fwd = tracks["is_forward"][idx]
    n_fwd = int(np.count_nonzero(is_fwd == 1))
    n_bwd = int(np.count_nonzero(is_fwd == 0))
    n_fwd_missing = int(np.count_nonzero((is_fwd != 0) & (is_fwd != 1)))
    denom_dir = n_fwd + n_bwd
    frac_fwd = (float(n_fwd) / float(denom_dir)) if denom_dir > 0 else None

    z0 = tracks.get("z0_mm")
    z1 = tracks.get("z1_mm")
    if z0 is not None:
        z0_sub = z0[idx].astype(np.float64, copy=False)
        z0_fin = z0_sub[np.isfinite(z0_sub)]
        n_fin_z0 = int(z0_fin.size)
        med_z0 = float(np.median(z0_fin)) if n_fin_z0 > 0 else None
        mean_z0 = float(np.mean(z0_fin)) if n_fin_z0 > 0 else None
        frac_z0_lt = float(np.mean(z0_fin < -1500.0)) if n_fin_z0 > 0 else None
    else:
        n_fin_z0 = 0
        med_z0 = None
        mean_z0 = None
        frac_z0_lt = None

    if z1 is not None:
        z1_sub = z1[idx].astype(np.float64, copy=False)
        z1_fin = z1_sub[np.isfinite(z1_sub)]
        n_fin_z1 = int(z1_fin.size)
        med_z1 = float(np.median(z1_fin)) if n_fin_z1 > 0 else None
    else:
        n_fin_z1 = 0
        med_z1 = None

    return {
        "n_tracks": n_tracks,
        "n_events_with_tracks": n_ev_with_trk,
        "n_prl_good": int(np.count_nonzero(masks["prl_good"][idx])),
        "n_prl_flip": int(np.count_nonzero(masks["prl_flip"][idx])),
        "n_prl_full4st_good": int(np.count_nonzero(masks["prl_full4st_good"][idx])),
        "n_prl_full4st_flip": int(np.count_nonzero(masks["prl_full4st_flip"][idx])),
        "n_in_st0_nonzero": int(np.count_nonzero(tracks["in_st0"][idx] > 0)),
        "n_is_forward": n_fwd,
        "n_is_backward": n_bwd,
        "n_is_forward_missing": n_fwd_missing,
        "frac_is_forward": round(frac_fwd, 6) if frac_fwd is not None else None,
        "n_finite_z0": n_fin_z0,
        "median_z0_mm": round(med_z0, 3) if med_z0 is not None else None,
        "mean_z0_mm": round(mean_z0, 3) if mean_z0 is not None else None,
        "frac_z0_lt_m1500": round(frac_z0_lt, 6) if frac_z0_lt is not None else None,
        "n_finite_z1": n_fin_z1,
        "median_z1_mm": round(med_z1, 3) if med_z1 is not None else None,
    }


def _per_event_counts(
    n_events: int,
    ev_rows: np.ndarray,
    weights: np.ndarray | None = None,
) -> np.ndarray:
    if ev_rows.size == 0:
        return np.zeros(n_events, dtype=np.int64)
    if weights is None:
        return np.bincount(ev_rows, minlength=n_events).astype(np.int64, copy=False)
    return np.bincount(ev_rows, weights=weights.astype(np.int64), minlength=n_events).astype(
        np.int64, copy=False
    )


def compare_stream_pair(
    events: dict[str, np.ndarray],
    tracks: dict[str, np.ndarray],
    masks: dict[str, np.ndarray],
    *,
    fixed_build_id: int,
    unmod_build_id: int,
    col_id: int,
    max_examples: int = 20,
) -> dict[str, Any]:
    """Compare fixed vs unmodified merge build on identical events for one collection."""
    n_events = len(events["source_entry"])
    sel_fix = (tracks["build_id"] == fixed_build_id) & (tracks["col_id"] == col_id)
    sel_unm = (tracks["build_id"] == unmod_build_id) & (tracks["col_id"] == col_id)

    fix_stats = summarize_stream(n_events, tracks, masks, sel_fix)
    unm_stats = summarize_stream(n_events, tracks, masks, sel_unm)

    idx_fix = np.flatnonzero(sel_fix)
    idx_unm = np.flatnonzero(sel_unm)
    ev_fix = tracks["event_row"][idx_fix].astype(np.int64, copy=False)
    ev_unm = tracks["event_row"][idx_unm].astype(np.int64, copy=False)

    cnt_fix = _per_event_counts(n_events, ev_fix)
    cnt_unm = _per_event_counts(n_events, ev_unm)

    prl_fix = _per_event_counts(n_events, ev_fix, masks["prl_good"][idx_fix])
    prl_unm = _per_event_counts(n_events, ev_unm, masks["prl_good"][idx_unm])

    prl4_fix = _per_event_counts(n_events, ev_fix, masks["prl_full4st_good"][idx_fix])
    prl4_unm = _per_event_counts(n_events, ev_unm, masks["prl_full4st_good"][idx_unm])

    rescued_zero_mask = (cnt_unm == 0) & (cnt_fix > 0)
    lost_zero_mask = (cnt_unm > 0) & (cnt_fix == 0)

    # 1-to-1 single-track event comparison for is_forward and z0_mm shifts
    one_to_one_mask = (cnt_fix == 1) & (cnt_unm == 1)
    n_one_to_one = int(np.count_nonzero(one_to_one_mask))
    n_is_forward_changed = 0
    n_z0_changed_gt_1mm = 0
    if n_one_to_one > 0:
        fix_is_fwd_arr = np.full(n_events, -2, dtype=np.int8)
        unm_is_fwd_arr = np.full(n_events, -2, dtype=np.int8)
        fix_one_sel = one_to_one_mask[ev_fix]
        unm_one_sel = one_to_one_mask[ev_unm]
        fix_is_fwd_arr[ev_fix[fix_one_sel]] = tracks["is_forward"][idx_fix[fix_one_sel]]
        unm_is_fwd_arr[ev_unm[unm_one_sel]] = tracks["is_forward"][idx_unm[unm_one_sel]]
        n_is_forward_changed = int(
            np.count_nonzero(one_to_one_mask & (fix_is_fwd_arr != unm_is_fwd_arr))
        )

        if "z0_mm" in tracks:
            fix_z0_arr = np.full(n_events, np.nan, dtype=np.float64)
            unm_z0_arr = np.full(n_events, np.nan, dtype=np.float64)
            fix_z0_arr[ev_fix[fix_one_sel]] = tracks["z0_mm"][idx_fix[fix_one_sel]]
            unm_z0_arr[ev_unm[unm_one_sel]] = tracks["z0_mm"][idx_unm[unm_one_sel]]
            both_fin = one_to_one_mask & np.isfinite(fix_z0_arr) & np.isfinite(unm_z0_arr)
            n_z0_changed_gt_1mm = int(
                np.count_nonzero(both_fin & (np.abs(fix_z0_arr - unm_z0_arr) > 1.0))
            )

    # Compact sample of rescued BUG-M3 events (unmod 0 tracks -> fixed >= 1 track)
    rescued_ev_rows = np.flatnonzero(rescued_zero_mask)
    rescued_examples: list[dict[str, Any]] = []
    if rescued_ev_rows.size > 0 and max_examples > 0:
        first_trk_for_ev: dict[int, int] = {}
        wanted_set = set(int(r) for r in rescued_ev_rows[:max_examples])
        for t_i in idx_fix:
            er = int(tracks["event_row"][t_i])
            if er in wanted_set and er not in first_trk_for_ev:
                first_trk_for_ev[er] = int(t_i)
        z0_col = tracks.get("z0_mm")
        for er in rescued_ev_rows[:max_examples]:
            eri = int(er)
            ti = first_trk_for_ev.get(eri, -1)
            z0_val: float | None = None
            if ti >= 0 and z0_col is not None and np.isfinite(z0_col[ti]):
                z0_val = round(float(z0_col[ti]), 3)
            p_gen_raw = float(events["p_gen_GeV"][eri])
            p_gen_val = round(p_gen_raw, 4) if np.isfinite(p_gen_raw) else None
            rescued_examples.append(
                {
                    "dataset_id": int(events["dataset_id"][eri]),
                    "file_id": int(events["file_id"][eri]),
                    "source_entry": int(events["source_entry"][eri]),
                    "event_id": int(events["event_id"][eri]),
                    "p_gen_GeV": p_gen_val,
                    "unmod_n_tracks": int(cnt_unm[eri]),
                    "fixed_n_tracks": int(cnt_fix[eri]),
                    "fixed_n_meas": int(tracks["n_meas"][ti]) if ti >= 0 else None,
                    "fixed_in_st0": int(tracks["in_st0"][ti]) if ti >= 0 else None,
                    "fixed_is_forward": int(tracks["is_forward"][ti]) if ti >= 0 else None,
                    "fixed_z0_mm": z0_val,
                    "fixed_prl_good": int(prl_fix[eri]),
                    "fixed_prl_full4st_good": int(prl4_fix[eri]),
                }
            )

    delta_keys = (
        "n_tracks",
        "n_events_with_tracks",
        "n_prl_good",
        "n_prl_flip",
        "n_prl_full4st_good",
        "n_prl_full4st_flip",
        "n_in_st0_nonzero",
        "n_is_forward",
        "n_is_backward",
    )
    deltas = {k: int(fix_stats[k] - unm_stats[k]) for k in delta_keys}

    return {
        "fixed_build_id": int(fixed_build_id),
        "fixed_build_name": BUILD_ID_TO_NAME[fixed_build_id],
        "unmod_build_id": int(unmod_build_id),
        "unmod_build_name": BUILD_ID_TO_NAME[unmod_build_id],
        "col_id": int(col_id),
        "col_name": COL_ID_TO_NAME[col_id],
        "fixed": fix_stats,
        "unmod": unm_stats,
        "delta_fixed_minus_unmod": deltas,
        "event_diff": {
            "n_events_total": int(n_events),
            "n_events_track_count_changed": int(np.count_nonzero(cnt_fix != cnt_unm)),
            "n_events_gained_tracks": int(np.count_nonzero(cnt_fix > cnt_unm)),
            "n_events_lost_tracks": int(np.count_nonzero(cnt_fix < cnt_unm)),
            "n_events_rescued_from_zero_tracks": int(rescued_ev_rows.size),
            "n_events_lost_to_zero_tracks": int(np.count_nonzero(lost_zero_mask)),
            "n_events_rescued_prl_good": int(np.count_nonzero((prl_unm == 0) & (prl_fix > 0))),
            "n_events_lost_prl_good": int(np.count_nonzero((prl_unm > 0) & (prl_fix == 0))),
            "n_events_rescued_prl_full4st_good": int(
                np.count_nonzero((prl4_unm == 0) & (prl4_fix > 0))
            ),
            "n_events_lost_prl_full4st_good": int(
                np.count_nonzero((prl4_unm > 0) & (prl4_fix == 0))
            ),
            "n_events_one_to_one": n_one_to_one,
            "n_events_is_forward_changed": n_is_forward_changed,
            "n_events_z0_changed_gt_1mm": n_z0_changed_gt_1mm,
        },
        "rescued_bug_m3_examples": rescued_examples,
    }


def compare_master_merge_vs_stage15(
    canary_events: dict[str, np.ndarray],
    canary_tracks: dict[str, np.ndarray],
    canary_masks: dict[str, np.ndarray],
    s15_events: dict[str, np.ndarray],
    s15_tracks: dict[str, np.ndarray],
    s15_masks: dict[str, np.ndarray],
) -> dict[str, Any]:
    """Compare official_master 3st_merge (col=4) vs Stage 15 frozen 3st_bwd (0) & 3st_fwd (1)."""
    n_events = len(canary_events["source_entry"])
    if len(s15_events["source_entry"]) != n_events:
        raise ValueError(
            f"Stage 15 event count mismatch: canary={n_events}, stage15={len(s15_events['source_entry'])}"
        )

    for key in ("dataset_id", "file_id", "source_entry", "event_id", "q_true"):
        if not np.array_equal(canary_events[key], s15_events[key]):
            raise ValueError(f"Stage 15 alignment mismatch on branch '{key}'")

    dp_mev = np.abs(
        canary_events["p_gen_GeV"].astype(np.float64) - s15_events["p_gen_GeV"].astype(np.float64)
    ) * 1000.0
    max_dp_mev = float(np.max(dp_mev)) if dp_mev.size > 0 else 0.0
    if not np.isfinite(max_dp_mev) or max_dp_mev >= MAX_ALIGN_DP_MEV:
        raise ValueError(
            f"Stage 15 truth p_gen alignment failed: max |dp|={max_dp_mev:.6g} MeV >= {MAX_ALIGN_DP_MEV}"
        )

    sel_m = (canary_tracks["build_id"] == 0) & (canary_tracks["col_id"] == 4)
    sel_bwd = (s15_tracks["build_id"] == 0) & (s15_tracks["col_id"] == 0)
    sel_fwd = (s15_tracks["build_id"] == 0) & (s15_tracks["col_id"] == 1)

    m_stats = summarize_stream(n_events, canary_tracks, canary_masks, sel_m)
    bwd_stats = summarize_stream(n_events, s15_tracks, s15_masks, sel_bwd)
    fwd_stats = summarize_stream(n_events, s15_tracks, s15_masks, sel_fwd)

    idx_m = np.flatnonzero(sel_m)
    idx_bwd = np.flatnonzero(sel_bwd)
    idx_fwd = np.flatnonzero(sel_fwd)

    ev_m = canary_tracks["event_row"][idx_m].astype(np.int64, copy=False)
    ev_bwd = s15_tracks["event_row"][idx_bwd].astype(np.int64, copy=False)
    ev_fwd = s15_tracks["event_row"][idx_fwd].astype(np.int64, copy=False)

    has_m = _per_event_counts(n_events, ev_m) > 0
    has_bwd = _per_event_counts(n_events, ev_bwd) > 0
    has_fwd = _per_event_counts(n_events, ev_fwd) > 0
    has_union = has_bwd | has_fwd

    prl_m = _per_event_counts(n_events, ev_m, canary_masks["prl_good"][idx_m]) > 0
    prl_bwd = _per_event_counts(n_events, ev_bwd, s15_masks["prl_good"][idx_bwd]) > 0
    prl_fwd = _per_event_counts(n_events, ev_fwd, s15_masks["prl_good"][idx_fwd]) > 0
    prl_union = prl_bwd | prl_fwd

    n_bwd_ev = int(np.count_nonzero(has_bwd))
    n_m_ev = int(np.count_nonzero(has_m))
    n_bwd_prl = int(np.count_nonzero(prl_bwd))
    n_m_prl = int(np.count_nonzero(prl_m))

    return {
        "n_events_aligned": int(n_events),
        "max_align_dp_MeV": round(max_dp_mev, 8),
        "official_master_3st_merge": m_stats,
        "stage15_official_master_3st_bwd": bwd_stats,
        "stage15_official_master_3st_fwd": fwd_stats,
        "event_has_track_breakdown": {
            "n_bwd_only": int(np.count_nonzero(has_bwd & ~has_fwd)),
            "n_fwd_only": int(np.count_nonzero(~has_bwd & has_fwd)),
            "n_both_bwd_fwd": int(np.count_nonzero(has_bwd & has_fwd)),
            "n_union_bwd_fwd": int(np.count_nonzero(has_union)),
            "n_merge": n_m_ev,
            "n_merge_recovers_fwd_only": int(np.count_nonzero(~has_bwd & has_fwd & has_m)),
            "n_merge_recovers_bwd_only": int(np.count_nonzero(has_bwd & ~has_fwd & has_m)),
            "n_merge_outside_union": int(np.count_nonzero(has_m & ~has_union)),
            "merge_over_bwd_ratio": round(n_m_ev / n_bwd_ev, 6) if n_bwd_ev > 0 else None,
        },
        "event_prl_good_breakdown": {
            "n_bwd_only": int(np.count_nonzero(prl_bwd & ~prl_fwd)),
            "n_fwd_only": int(np.count_nonzero(~prl_bwd & prl_fwd)),
            "n_both_bwd_fwd": int(np.count_nonzero(prl_bwd & prl_fwd)),
            "n_union_bwd_fwd": int(np.count_nonzero(prl_union)),
            "n_merge": n_m_prl,
            "n_merge_recovers_fwd_only": int(np.count_nonzero(~prl_bwd & prl_fwd & prl_m)),
            "n_merge_recovers_bwd_only": int(np.count_nonzero(prl_bwd & ~prl_fwd & prl_m)),
            "n_merge_outside_union": int(np.count_nonzero(prl_m & ~prl_union)),
            "merge_over_bwd_ratio": round(n_m_prl / n_bwd_prl, 6) if n_bwd_prl > 0 else None,
        },
    }


def _discover_shard_dirs(shards_root: Path) -> list[Path]:
    if not shards_root.is_dir():
        raise FileNotFoundError(f"Shards directory does not exist: {shards_root}")
    out: list[Path] = []
    if (shards_root / "compact.root").is_file():
        return [shards_root]
    for child in sorted(shards_root.iterdir()):
        if child.is_dir() and (child / "compact.root").is_file():
            out.append(child)
    if not out:
        raise FileNotFoundError(f"No shard subdirectories containing compact.root under {shards_root}")
    return out


def _read_compact_shards(
    shard_dirs: Sequence[Path],
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray], list[dict[str, Any]]]:
    try:
        import uproot  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "uproot is required to read compact.root shards (source LCG_107 first)"
        ) from exc

    ev_chunks: list[dict[str, np.ndarray]] = []
    trk_chunks: list[dict[str, np.ndarray]] = []
    summaries: list[dict[str, Any]] = []
    event_offset = 0
    has_z0 = True

    for sdir in shard_dirs:
        root_p = sdir / "compact.root"
        sum_p = sdir / "summary.json"
        if sum_p.is_file():
            summaries.append(json.loads(sum_p.read_text(encoding="utf-8")))
        with uproot.open(root_p) as rf:
            ev_tree = rf["mc24_events"]
            trk_tree = rf["mc24_tracks"]
            ev_arrs = ev_tree.arrays(list(EVENT_BRANCHES), library="np")
            trk_keys = set(trk_tree.keys())
            cols_to_read = list(TRACK_BASE_BRANCHES)
            if "z0_mm" in trk_keys and "z1_mm" in trk_keys:
                cols_to_read.extend(["z0_mm", "z1_mm"])
            else:
                has_z0 = False
            trk_arrs = trk_tree.arrays(cols_to_read, library="np")

        n_ev = len(ev_arrs["source_entry"])
        trk_arrs["event_row"] = trk_arrs["event_row"].astype(np.int64) + event_offset
        event_offset += n_ev
        ev_chunks.append(ev_arrs)
        trk_chunks.append(trk_arrs)

    events = {k: np.concatenate([c[k] for c in ev_chunks]) for k in EVENT_BRANCHES}
    trk_cols = list(TRACK_BASE_BRANCHES) + (["z0_mm", "z1_mm"] if has_z0 else [])
    tracks = {
        k: np.concatenate([c[k] for c in trk_chunks])
        for k in trk_cols
    }

    # Sort events deterministically by (dataset_id, file_id, source_entry) and remap event_row
    order = np.lexsort((events["source_entry"], events["file_id"], events["dataset_id"]))
    if not np.array_equal(order, np.arange(len(order))):
        inv = np.empty_like(order)
        inv[order] = np.arange(len(order))
        events = {k: v[order] for k, v in events.items()}
        tracks["event_row"] = inv[tracks["event_row"]]

    # Verify strict uniqueness of (dataset_id, file_id, source_entry) across all loaded shards
    if len(events["source_entry"]) > 1:
        dup_mask = (
            (events["dataset_id"][1:] == events["dataset_id"][:-1])
            & (events["file_id"][1:] == events["file_id"][:-1])
            & (events["source_entry"][1:] == events["source_entry"][:-1])
        )
        n_dups = int(np.count_nonzero(dup_mask))
        if n_dups > 0:
            first_i = int(np.flatnonzero(dup_mask)[0])
            raise ValueError(
                f"Duplicate (dataset_id, file_id, source_entry) keys detected ({n_dups} duplicates; "
                f"first={(int(events['dataset_id'][first_i]), int(events['file_id'][first_i]), int(events['source_entry'][first_i]))})"
            )

    return events, tracks, summaries


def _select_matching_stage15_shards(
    stage15_root: Path,
    canary_events: dict[str, np.ndarray],
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    """Load only Stage 15 shards covering the canary (dataset_id, file_id, source_entry) keys."""
    wanted_pairs = set(
        zip(
            canary_events["dataset_id"].tolist(),
            canary_events["file_id"].tolist(),
        )
    )
    wanted_keys = {
        (int(d), int(f), int(s)): idx
        for idx, (d, f, s) in enumerate(
            zip(
                canary_events["dataset_id"].tolist(),
                canary_events["file_id"].tolist(),
                canary_events["source_entry"].tolist(),
            )
        )
    }

    all_s15_dirs = _discover_shard_dirs(stage15_root)
    matching_dirs: list[Path] = []
    for sdir in all_s15_dirs:
        sum_p = sdir / "summary.json"
        if sum_p.is_file():
            try:
                s = json.loads(sum_p.read_text(encoding="utf-8"))
                dsid = int(s.get("dataset_id", -1))
                fid = int(s.get("file_id", -1))
                skip = int(s.get("skip", 0))
                nev = int(s.get("n_events", 0))
                if (dsid, fid) not in wanted_pairs:
                    continue
                if not any((dsid, fid, e) in wanted_keys for e in range(skip, skip + nev)):
                    continue
            except Exception:
                pass
        matching_dirs.append(sdir)

    if not matching_dirs:
        raise FileNotFoundError(
            f"No Stage 15 shards in {stage15_root} match canary (dataset_id, file_id)={sorted(wanted_pairs)}"
        )

    s15_ev_all, s15_trk_all, _ = _read_compact_shards(matching_dirs)

    # Subset Stage 15 events/tracks strictly to the exact canary event keys in canary order
    n_canary = len(canary_events["source_entry"])
    s15_row_to_canary = np.full(len(s15_ev_all["source_entry"]), -1, dtype=np.int64)
    canary_to_s15 = np.full(n_canary, -1, dtype=np.int64)
    for s_idx, (d, f, e) in enumerate(
        zip(
            s15_ev_all["dataset_id"].tolist(),
            s15_ev_all["file_id"].tolist(),
            s15_ev_all["source_entry"].tolist(),
        )
    ):
        c_idx = wanted_keys.get((int(d), int(f), int(e)))
        if c_idx is not None:
            s15_row_to_canary[s_idx] = c_idx
            canary_to_s15[c_idx] = s_idx

    missing_n = int(np.count_nonzero(canary_to_s15 < 0))
    if missing_n > 0:
        raise ValueError(
            f"Stage 15 frozen shards missing {missing_n}/{n_canary} canary events"
        )

    s15_ev = {k: v[canary_to_s15] for k, v in s15_ev_all.items()}
    mapped_ev_rows = s15_row_to_canary[s15_trk_all["event_row"]]
    keep_trk = mapped_ev_rows >= 0
    s15_trk = {k: v[keep_trk] for k, v in s15_trk_all.items()}
    s15_trk["event_row"] = mapped_ev_rows[keep_trk]
    return s15_ev, s15_trk


def _reconcile_summaries(
    summaries: Sequence[dict[str, Any]],
    n_events: int,
    tracks: dict[str, np.ndarray],
    masks: dict[str, np.ndarray],
) -> dict[str, Any]:
    """Cross-check summed summary.json stream counters against recomputed ROOT stream counters."""
    if not summaries:
        return {"checked": False, "ok": True, "mismatches": []}

    agg_json: dict[tuple[int, int], dict[str, int]] = {}
    for s in summaries:
        for _sname, srec in (s.get("streams") or {}).items():
            key = (int(srec["build_id"]), int(srec["col_id"]))
            acc = agg_json.setdefault(
                key,
                {
                    "n_tracks": 0,
                    "n_events_with_tracks": 0,
                    "n_prl_good": 0,
                    "n_prl_flip": 0,
                    "n_prl_full4st_good": 0,
                    "n_prl_full4st_flip": 0,
                    "n_is_forward": 0,
                    "n_is_backward": 0,
                },
            )
            acc["n_tracks"] += int(srec.get("n_tracks_total", 0))
            acc["n_events_with_tracks"] += int(srec.get("n_events_with_tracks", 0))
            acc["n_prl_good"] += int(srec.get("n_prl_good", 0))
            acc["n_prl_flip"] += int(srec.get("n_prl_flip", 0))
            acc["n_prl_full4st_good"] += int(srec.get("n_prl_full4st_good", 0))
            acc["n_prl_full4st_flip"] += int(srec.get("n_prl_full4st_flip", 0))
            if "n_is_forward_tracks" in srec:
                acc["n_is_forward"] += int(srec["n_is_forward_tracks"])
            if "n_is_backward_tracks" in srec:
                acc["n_is_backward"] += int(srec["n_is_backward_tracks"])

    mismatches: list[dict[str, Any]] = []
    for (bid, cid), expected in sorted(agg_json.items()):
        sel = (tracks["build_id"] == bid) & (tracks["col_id"] == cid)
        actual = summarize_stream(n_events, tracks, masks, sel)
        for field in (
            "n_tracks",
            "n_events_with_tracks",
            "n_prl_good",
            "n_prl_flip",
            "n_prl_full4st_good",
            "n_prl_full4st_flip",
            "n_is_forward",
            "n_is_backward",
        ):
            if int(actual[field]) != int(expected[field]):
                mismatches.append(
                    {
                        "build_id": bid,
                        "col_id": cid,
                        "field": field,
                        "summary_json": int(expected[field]),
                        "compact_root": int(actual[field]),
                    }
                )
    return {
        "checked": True,
        "ok": len(mismatches) == 0,
        "n_shards_with_summary": len(summaries),
        "mismatches": mismatches,
    }


def analyze_canary_arrays(
    events: dict[str, np.ndarray],
    tracks: dict[str, np.ndarray],
    *,
    summaries: Sequence[dict[str, Any]] = (),
    s15_events: dict[str, np.ndarray] | None = None,
    s15_tracks: dict[str, np.ndarray] | None = None,
    max_examples: int = 20,
) -> dict[str, Any]:
    """Run full Stage 16B merge canary comparison on loaded numpy arrays."""
    n_events = len(events["source_entry"])
    masks = compute_prl_masks(events, tracks)

    comparisons: dict[str, Any] = {}
    missing_is_forward_total = 0
    for pair_name, fixed_bid, unmod_bid in CANARY_PAIRS:
        pair_entry: dict[str, Any] = {}
        for cid in MERGE_COLS:
            cname = COL_ID_TO_NAME[cid]
            comp = compare_stream_pair(
                events,
                tracks,
                masks,
                fixed_build_id=fixed_bid,
                unmod_build_id=unmod_bid,
                col_id=cid,
                max_examples=max_examples,
            )
            pair_entry[cname] = comp
            missing_is_forward_total += int(comp["fixed"]["n_is_forward_missing"])
            missing_is_forward_total += int(comp["unmod"]["n_is_forward_missing"])
        comparisons[pair_name] = pair_entry

    sel_master = (tracks["build_id"] == 0) & (tracks["col_id"] == 4)
    master_standalone = summarize_stream(n_events, tracks, masks, sel_master)
    missing_is_forward_total += int(master_standalone["n_is_forward_missing"])

    master_vs_s15: dict[str, Any] | None = None
    if s15_events is not None and s15_tracks is not None:
        s15_masks = compute_prl_masks(s15_events, s15_tracks)
        master_vs_s15 = compare_master_merge_vs_stage15(
            events, tracks, masks, s15_events, s15_tracks, s15_masks
        )

    reconciliation = _reconcile_summaries(summaries, n_events, tracks, masks)

    return {
        "schema_version": 1,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "frame": "FASER / NtupleDumper (p in GeV, z0/z1/r in mm)",
        "n_events": int(n_events),
        "datasets_present": sorted(int(x) for x in np.unique(events["dataset_id"]).tolist()),
        "has_z0_z1": ("z0_mm" in tracks and "z1_mm" in tracks),
        "n_is_forward_missing_total": int(missing_is_forward_total),
        "summary_reconciliation": reconciliation,
        "pair_comparisons": comparisons,
        "official_master_3st_merge": master_standalone,
        "official_master_vs_stage15": master_vs_s15,
    }


def format_report_text(report: dict[str, Any]) -> str:
    lines = [
        f"Stage 16B Merge Canary Report | n_events={report['n_events']} | datasets={report['datasets_present']}",
        f"  has_z0_z1={report['has_z0_z1']} | is_forward_missing={report['n_is_forward_missing_total']} | "
        f"summary_reconciliation_ok={report['summary_reconciliation']['ok']}",
    ]
    for pair_name, cols in report["pair_comparisons"].items():
        lines.append(f"\n[{pair_name}]")
        for cname, comp in cols.items():
            fx = comp["fixed"]
            un = comp["unmod"]
            dl = comp["delta_fixed_minus_unmod"]
            ed = comp["event_diff"]
            lines.append(
                f"  {cname}: tracks {un['n_tracks']}->{fx['n_tracks']} ({dl['n_tracks']:+d}), "
                f"prl_good {un['n_prl_good']}->{fx['n_prl_good']} ({dl['n_prl_good']:+d}), "
                f"full4st_good {un['n_prl_full4st_good']}->{fx['n_prl_full4st_good']} ({dl['n_prl_full4st_good']:+d}), "
                f"fwd_frac {un['frac_is_forward']}->{fx['frac_is_forward']}, "
                f"med_z0 {un['median_z0_mm']}->{fx['median_z0_mm']} mm"
            )
            lines.append(
                f"    event_diff: rescued_0->1+={ed['n_events_rescued_from_zero_tracks']} "
                f"(lost_1+->0={ed['n_events_lost_to_zero_tracks']}), "
                f"rescued_prl={ed['n_events_rescued_prl_good']} "
                f"(lost_prl={ed['n_events_lost_prl_good']}), "
                f"is_fwd_flipped={ed['n_events_is_forward_changed']}, "
                f"z0_shift>1mm={ed['n_events_z0_changed_gt_1mm']}"
            )
    m = report["official_master_3st_merge"]
    lines.append(
        f"\n[official_master 3st_merge] tracks={m['n_tracks']}, ev_with_trk={m['n_events_with_tracks']}, "
        f"prl_good={m['n_prl_good']}, prl_flip={m['n_prl_flip']}, "
        f"fwd_frac={m['frac_is_forward']}, med_z0={m['median_z0_mm']} mm"
    )
    m15 = report.get("official_master_vs_stage15")
    if m15 is not None:
        pb = m15["event_prl_good_breakdown"]
        lines.append(
            f"  vs Stage 15 (max_dp={m15['max_align_dp_MeV']} MeV): "
            f"prl_good bwd={m15['stage15_official_master_3st_bwd']['n_prl_good']}, "
            f"fwd={m15['stage15_official_master_3st_fwd']['n_prl_good']}, "
            f"union={pb['n_union_bwd_fwd']}, merge={pb['n_merge']} "
            f"(recovers fwd_only={pb['n_merge_recovers_fwd_only']}, "
            f"bwd_only={pb['n_merge_recovers_bwd_only']}, outside_union={pb['n_merge_outside_union']}, "
            f"merge/bwd={pb['merge_over_bwd_ratio']})"
        )
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compare Stage 16B MC24 merge canary fixed vs unmodified MergeTracksAlg builds "
            "(build 1 vs 3, build 2 vs 4 on 3st_merge & 4st_merge) and sanity-check "
            "official_master 3st_merge vs Stage 15 frozen bwd/fwd."
        )
    )
    parser.add_argument(
        "--canary-shards-dir",
        type=Path,
        required=True,
        help="Directory containing mc24_mu_merge_canary shard subdirectories with compact.root.",
    )
    parser.add_argument(
        "--stage15-frozen-dir",
        type=Path,
        default=None,
        help="Optional frozen Stage 15 MC24 shards directory for official_master 3st_merge vs bwd/fwd check.",
    )
    parser.add_argument(
        "--out-json",
        type=Path,
        default=None,
        help="Optional output path for atomic JSON comparison report.",
    )
    parser.add_argument(
        "--max-examples",
        type=int,
        default=20,
        help="Maximum number of rescued BUG-M3 example events per comparison (default: 20).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if summary reconciliation fails, z0_mm/z1_mm are missing, or is_forward==-1.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    canary_dirs = _discover_shard_dirs(args.canary_shards_dir)
    events, tracks, summaries = _read_compact_shards(canary_dirs)

    s15_events: dict[str, np.ndarray] | None = None
    s15_tracks: dict[str, np.ndarray] | None = None
    if args.stage15_frozen_dir is not None:
        s15_events, s15_tracks = _select_matching_stage15_shards(args.stage15_frozen_dir, events)

    report = analyze_canary_arrays(
        events,
        tracks,
        summaries=summaries,
        s15_events=s15_events,
        s15_tracks=s15_tracks,
        max_examples=int(args.max_examples),
    )
    report["canary_shards_dir"] = str(args.canary_shards_dir)
    report["canary_shard_names"] = [d.name for d in canary_dirs]
    if args.stage15_frozen_dir is not None:
        report["stage15_frozen_dir"] = str(args.stage15_frozen_dir)

    if args.out_json is not None:
        atomic_write_json(args.out_json, report)

    print(format_report_text(report))

    if args.strict:
        failures: list[str] = []
        if not report["summary_reconciliation"]["ok"]:
            failures.append("summary_reconciliation failed")
        if not report["has_z0_z1"]:
            failures.append("missing z0_mm/z1_mm branches in compact.root")
        if report["n_is_forward_missing_total"] > 0:
            failures.append(
                f"is_forward missing (-1) on {report['n_is_forward_missing_total']} tracks"
            )
        if failures:
            print("STRICT CHECK FAILED: " + "; ".join(failures), file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
