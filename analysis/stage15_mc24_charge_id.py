#!/usr/bin/env python3
"""Official GitLab `master` + Stage 15 4-Config MC24 Muon Charge-ID Analyzer.

Ingests sharded `compact.root` + `summary.json` outputs (100% paired across
3 builds x 4 track collections = 12 streams per MC24 event) produced by
`analysis/stage15_mc24_phys_reduce.cpp`, verifies zero duplicate event keys and
zero per-shard `summary.json` mismatches, and computes:

  1. 6 curves x 2 directions (`bwd` [PRIMARY, arXiv:2412.03186] & `fwd` [EOS phy]):
       - `master_3st`, `master_4st` (`build_id = 0`)
       - `s15_unrot_3st`, `s15_unrot_4st` (`build_id = 1`)
       - `s15_rot_3st`, `s15_rot_4st` (`build_id = 2`)
  2. Official FASER Charge-ID selection ladder applied identically across builds:
       - `prl2412_matched` (PRIMARY: arXiv:2412.03186 + primary truth match;
         Full-4ST `in_st0..3 > 0` for `s15_*_4st`, `in_st1..3 > 0` for `3st` and
         `master_4st` with explicit `ift_hit_fraction` recording)
       - `prl2412_matched_3streq` (uniform `in_st1..3 > 0` across all 6 curves)
       - `prl2412_matched_full4st` (strict `in_st0..3 > 0` on 4ST curves, exposing
         official `master_4st` IFT-strip `N ~ 0`)
       - `prl2412_event_leading` (arXiv:2412.03186 without primary-barcode match)
       - `prl2412_p100` (`prl2412_matched` + `p0_GeV > 100.0`)
       - `good95_matched` (NtupleDumperAlg Good95 + primary match; best track)
       - `tight_chi2_n18` (`prl2412_matched` + `chi2/ndof < 2.0` + `n_meas >= 18`)
       - `all_reconstructed` (`long_tracks > 0`, best track, no quality cuts)
  3. 15 physics-optimized `p_gen_GeV` bins (`[10..4400]` GeV) + `[3500, 4400]`
     supplementary check + `p_st1_GeV` local-tracker-entry cross-check + pooled
     windows, with exact Clopper-Pearson 95% CIs, exact 95% CL ULs (`k == 0`),
     `mu+`/`mu-` split, 50/50 charge-balanced rate, `ift_hit_fraction`, `q/p`
     `sigma_68`, `p_reco / p_gen` median, and catastrophic bremsstrahlung rate.
  4. 6 exact same-event paired ratios + two-sided exact McNemar tests + paired
     Katz/delta-method 95% CIs + conservative Bonferroni >=95% CL lower bounds.
  5. Root-cause diagnostics:
       - Polar-angle singularity scan (`theta_st1_mrad` & `theta_gen_mrad`) in
         `[0, 0.75, 1.5, 2.5, 3.75, 5.0]` mrad for `p_gen in [1000, 3000)` GeV
       - Optional direct event-by-event EOS `s0013-r0022` closure check
       - Stratified `mu+` vs `mu-` Cochran-Mantel-Haenszel (CMH) test
       - Tungsten shower multiplicity (`n_clus_0 <= 12` vs `> 12`), outer ring
         (`r_max < 85` vs `85 <= r_max < 95 mm`), and secondary-e substitution
       - Log-logit momentum thresholds (`p_0.5%`, `p_1%`, `p_5%`, `p_10%`)
       - Stage 15 mono-gun & CRLB benchmark embedding
       - HTCondor CPU efficiency / walltime / RSS aggregation
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import datetime
import glob
import json
import math
import multiprocessing
import os
from pathlib import Path
import socket
import sys
from typing import Any, Mapping, Sequence

import numpy as np
import uproot

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage15_charge_misid import (  # noqa: E402
    Z_95,
    atomic_write_strict_json,
    binomial_rate_record,
    clopper_pearson_interval,
    compute_all_thresholds,
    exact_fisher_2x2_pvalue,
    exact_mcnemar_pvalue,
    onesided_clopper_pearson_ul,
    sanitize_json_value,
    _iqr68_half_np,
)


# ---------------------------------------------------------------------------
# Frozen Schema, Curve Definitions, and Physics Binning Constants
# ---------------------------------------------------------------------------

SCHEMA_VERSION = "stage15_mc24_charge_id_v1"

DEFAULT_STAGE15_GUN_JSON_CANDIDATES: tuple[Path, ...] = (
    Path(
        "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material"
        "/charge_misid/analysis/charge_misid_summary.json"
    ),
    Path(
        "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material"
        "/charge_misid/charge_misid_summary.json"
    ),
)

DEFAULT_EOS_R0022_BASE = Path("/eos/experiment/faser/data0/sim/mc24/particle_gun")

BUILD_ID_TO_NAME: dict[int, str] = {
    0: "official_master",
    1: "s15_unrot",
    2: "s15_rot",
}

COL_ID_TO_NAME: dict[int, str] = {
    0: "3st_bwd",
    1: "3st_fwd",
    2: "4st_bwd",
    3: "4st_fwd",
}

DIRECTIONS: tuple[str, ...] = ("bwd", "fwd")

CURVE_ORDER: tuple[str, ...] = (
    "master_3st",
    "master_4st",
    "s15_unrot_3st",
    "s15_unrot_4st",
    "s15_rot_3st",
    "s15_rot_4st",
)

CURVE_SPECS: dict[str, dict[str, Any]] = {
    "master_3st": {
        "build_id": 0,
        "build_name": "official_master",
        "topology": "3st",
        "col_by_dir": {"bwd": 0, "fwd": 1},
        "full4st_primary": False,
        "label": "Official Master 3ST",
    },
    "master_4st": {
        "build_id": 0,
        "build_name": "official_master",
        "topology": "4st",
        "col_by_dir": {"bwd": 2, "fwd": 3},
        "full4st_primary": False,  # master strips IFT hits; in_st0==0 for ~100% of tracks
        "label": "Official Master 4ST (IFT-stripped)",
    },
    "s15_unrot_3st": {
        "build_id": 1,
        "build_name": "s15_unrot",
        "topology": "3st",
        "col_by_dir": {"bwd": 0, "fwd": 1},
        "full4st_primary": False,
        "label": "S15 3ST Unrotated",
    },
    "s15_unrot_4st": {
        "build_id": 1,
        "build_name": "s15_unrot",
        "topology": "4st",
        "col_by_dir": {"bwd": 2, "fwd": 3},
        "full4st_primary": True,
        "label": "S15 4ST Unrotated",
    },
    "s15_rot_3st": {
        "build_id": 2,
        "build_name": "s15_rot",
        "topology": "3st",
        "col_by_dir": {"bwd": 0, "fwd": 1},
        "full4st_primary": False,
        "label": "S15 3ST Rotated",
    },
    "s15_rot_4st": {
        "build_id": 2,
        "build_name": "s15_rot",
        "topology": "4st",
        "col_by_dir": {"bwd": 2, "fwd": 3},
        "full4st_primary": True,
        "label": "S15 4ST Rotated",
    },
}

SELECTION_ORDER: tuple[str, ...] = (
    "prl2412_matched",
    "prl2412_matched_3streq",
    "prl2412_matched_full4st",
    "prl2412_event_leading",
    "prl2412_p100",
    "good95_matched",
    "tight_chi2_n18",
    "all_reconstructed",
)

PAIRED_RATIO_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("master_3st_over_s15_unrot_3st", "master_3st", "s15_unrot_3st", "Official Master 3ST / S15 3ST Unrot"),
    ("master_4st_over_s15_unrot_4st", "master_4st", "s15_unrot_4st", "Official Master 4ST / S15 4ST Unrot"),
    ("master_3st_over_s15_rot_3st", "master_3st", "s15_rot_3st", "Official Master 3ST / S15 3ST Rot"),
    ("s15_unrot_3st_over_s15_rot_3st", "s15_unrot_3st", "s15_rot_3st", "S15 3ST Unrot / S15 3ST Rot"),
    ("s15_unrot_4st_over_s15_rot_4st", "s15_unrot_4st", "s15_rot_4st", "S15 4ST Unrot / S15 4ST Rot"),
    ("s15_rot_3st_over_s15_rot_4st", "s15_rot_3st", "s15_rot_4st", "S15 3ST Rot / S15 4ST Rot"),
)

# 15 physics-optimized momentum bins [GeV]
P_GEN_BIN_EDGES_GEV: tuple[float, ...] = (
    10.0,
    25.0,
    50.0,
    100.0,
    200.0,
    350.0,
    500.0,
    750.0,
    1000.0,
    1300.0,
    1650.0,
    2000.0,
    2500.0,
    3000.0,
    3400.0,
    4400.0,
)

SUPP_HIGH_P_BIN_GEV: tuple[float, float] = (3500.0, 4400.0)

POOLED_WINDOWS_GEV: tuple[tuple[str, float, float], ...] = (
    ("all_p", 10.0, float("inf")),
    ("ge_1000_GeV", 1000.0, float("inf")),
    ("1000_3000_GeV", 1000.0, 3000.0),
    ("ge_2000_GeV", 2000.0, float("inf")),
)

THETA_MRAD_EDGES: tuple[float, ...] = (0.0, 0.75, 1.5, 2.5, 3.75, 5.0)
THETA_SCAN_P_RANGE_GEV: tuple[float, float] = (1000.0, 3000.0)

EVENT_BRANCHES: tuple[str, ...] = (
    "dataset_id",
    "file_id",
    "source_entry",
    "event_id",
    "primary_pdg",
    "q_true",
    "primary_barcode",
    "truth_is_fiducial",
    "p_gen_GeV",
    "px_gen_GeV",
    "py_gen_GeV",
    "pz_gen_GeV",
    "theta_gen_rad",
    "phi_gen_rad",
    "p_st0_GeV",
    "p_st1_GeV",
    "p_st2_GeV",
    "p_st3_GeV",
    "theta_st1_rad",
    "n_clus_0",
    "n_clus_1",
    "n_clus_2",
    "n_clus_3",
)

TRACK_BRANCHES: tuple[str, ...] = (
    "event_row",
    "source_entry",
    "build_id",
    "col_id",
    "long_tracks",
    "track_idx",
    "q_reco",
    "p0_GeV",
    "p1_GeV",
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
    "prop_err",
    "track_truth_bc",
    "track_truth_pdg",
    "truth_hit_ratio",
)


# ---------------------------------------------------------------------------
# Vectorized Track Selection & Per-Shard Compact Reduction
# ---------------------------------------------------------------------------


def _bin_key(lo: float, hi: float) -> str:
    lo_s = str(int(round(lo))) if abs(lo - round(lo)) < 1e-6 else f"{lo:g}"
    hi_s = str(int(round(hi))) if abs(hi - round(hi)) < 1e-6 else f"{hi:g}"
    return f"{lo_s}_{hi_s}"


def _select_best_track_per_event(
    n_events: int,
    event_row: np.ndarray,
    n_meas: np.ndarray,
    chi2_ndof: np.ndarray,
    track_idx: np.ndarray,
    eligible_mask: np.ndarray,
) -> np.ndarray:
    """Return int32 array of length `n_events` giving winning track row index (-1 if none).

    Deterministic tie-break: (n_meas desc, chi2/ndof asc, track_idx asc).
    Fully vectorized via numpy `lexsort` + first-occurrence indexing.
    """
    out = np.full(n_events, -1, dtype=np.int32)
    idx = np.flatnonzero(eligible_mask)
    if idx.size == 0:
        return out
    ev = event_row[idx]
    c2 = chi2_ndof[idx].astype(np.float64, copy=False)
    c2_clean = np.where(np.isfinite(c2), c2, np.inf)
    nm = n_meas[idx].astype(np.int32, copy=False)
    ti = track_idx[idx].astype(np.int32, copy=False)
    # lexsort sorts by last key first -> primary key is ev, then -nm, then c2_clean, then ti
    order = np.lexsort((ti, c2_clean, -nm, ev))
    ev_sorted = ev[order]
    idx_sorted = idx[order]
    first = np.empty(ev_sorted.size, dtype=np.bool_)
    first[0] = True
    if ev_sorted.size > 1:
        first[1:] = ev_sorted[1:] != ev_sorted[:-1]
    out[ev_sorted[first]] = idx_sorted[first].astype(np.int32)
    return out


def _compute_track_flags(
    tracks: Mapping[str, np.ndarray],
    events: Mapping[str, np.ndarray],
) -> dict[str, np.ndarray]:
    """Compute exact vectorized selection flags on `mc24_tracks`."""
    ev_row = tracks["event_row"].astype(np.int32, copy=False)
    n_t = ev_row.size

    if n_t == 0:
        empty_b = np.empty(0, dtype=np.bool_)
        empty_f = np.empty(0, dtype=np.float64)
        return {
            "chi2_ndof": empty_f,
            "st123_ok": empty_b,
            "st0123_ok": empty_b,
            "good95_base": empty_b,
            "prl2412_base": empty_b,
            "primary_match": empty_b,
            "tight_extra": empty_b,
            "p100_extra": empty_b,
            "has_st0": empty_b,
        }

    chi2 = tracks["chi2"].astype(np.float64, copy=False)
    ndof = tracks["ndof"].astype(np.int32, copy=False)
    n_meas = tracks["n_meas"].astype(np.int32, copy=False)
    n_layers = tracks["n_layers"].astype(np.int32, copy=False)
    in_st0 = tracks["in_st0"].astype(np.int32, copy=False)
    in_st1 = tracks["in_st1"].astype(np.int32, copy=False)
    in_st2 = tracks["in_st2"].astype(np.int32, copy=False)
    in_st3 = tracks["in_st3"].astype(np.int32, copy=False)
    r_max = tracks["r_max_mm"].astype(np.float64, copy=False)
    xv = tracks["x_vetonu_mm"].astype(np.float64, copy=False)
    yv = tracks["y_vetonu_mm"].astype(np.float64, copy=False)
    px0 = tracks["px0_GeV"].astype(np.float64, copy=False)
    py0 = tracks["py0_GeV"].astype(np.float64, copy=False)
    pz0 = tracks["pz0_GeV"].astype(np.float64, copy=False)
    p0 = tracks["p0_GeV"].astype(np.float64, copy=False)
    lt = tracks["long_tracks"].astype(np.int32, copy=False)
    t_bc = tracks["track_truth_bc"].astype(np.int32, copy=False)
    t_ratio = tracks["truth_hit_ratio"].astype(np.float32, copy=False)

    ev_primary_bc = events["primary_barcode"].astype(np.int32, copy=False)[ev_row]

    with np.errstate(divide="ignore", invalid="ignore"):
        chi2_ndof = np.where(ndof > 0, chi2 / ndof, np.inf)
        theta_reco = np.where(np.abs(pz0) > 0.0, np.hypot(px0, py0) / np.abs(pz0), np.inf)

    st123_ok = (in_st1 > 0) & (in_st2 > 0) & (in_st3 > 0)
    has_st0 = in_st0 > 0
    st0123_ok = has_st0 & st123_ok

    rmax_ok = np.isfinite(r_max) & (r_max >= 0.0) & (r_max < 95.0)
    chi2_ok = (ndof > 0) & np.isfinite(chi2) & (chi2_ndof < 25.0)

    good95_base = chi2_ok & (n_layers >= 7) & (n_meas >= 12) & rmax_ok & st123_ok

    vetonu_ok = (
        np.isfinite(xv)
        & np.isfinite(yv)
        & (np.abs(xv) < 1.0e5)
        & (np.abs(yv) < 1.0e5)
        & (np.hypot(xv, yv) < 120.0)
    )
    theta_ok = (
        np.isfinite(px0)
        & np.isfinite(py0)
        & np.isfinite(pz0)
        & (np.abs(pz0) > 0.0)
        & (theta_reco < 0.025)
    )

    prl2412_base = (
        (lt == 1)
        & chi2_ok
        & (n_layers >= 7)
        & (n_meas >= 14)
        & rmax_ok
        & vetonu_ok
        & theta_ok
        & st123_ok
    )

    primary_match = (
        (ev_primary_bc > 0)
        & (t_bc == ev_primary_bc)
        & ((t_ratio < np.float32(0.0)) | (t_ratio >= np.float32(0.70)))
    )
    tight_extra = np.isfinite(chi2_ndof) & (chi2_ndof < 2.0) & (n_meas >= 18)
    p100_extra = np.isfinite(p0) & (p0 > 100.0)

    return {
        "chi2_ndof": chi2_ndof,
        "st123_ok": st123_ok,
        "st0123_ok": st0123_ok,
        "good95_base": good95_base,
        "prl2412_base": prl2412_base,
        "primary_match": primary_match,
        "tight_extra": tight_extra,
        "p100_extra": p100_extra,
        "has_st0": has_st0,
    }


def _check_shard_summary_closure(
    summary: Mapping[str, Any],
    events: Mapping[str, np.ndarray],
    tracks: Mapping[str, np.ndarray],
    flags: Mapping[str, np.ndarray],
    shard_name: str,
) -> list[str]:
    """Verify exact closure between `compact.root` and shard `summary.json`."""
    mismatches: list[str] = []
    n_ev = int(events["source_entry"].size)

    if "n_events" in summary and int(summary["n_events"]) != n_ev:
        mismatches.append(f"{shard_name}: n_events summary={summary['n_events']} vs root={n_ev}")

    if n_ev > 0:
        if "dataset_id" in summary:
            uniq_ds = np.unique(events["dataset_id"])
            if uniq_ds.size != 1 or int(uniq_ds[0]) != int(summary["dataset_id"]):
                mismatches.append(
                    f"{shard_name}: dataset_id summary={summary['dataset_id']} vs root={uniq_ds.tolist()}"
                )
        if "file_id" in summary:
            uniq_fi = np.unique(events["file_id"])
            if uniq_fi.size != 1 or int(uniq_fi[0]) != int(summary["file_id"]):
                mismatches.append(
                    f"{shard_name}: file_id summary={summary['file_id']} vs root={uniq_fi.tolist()}"
                )
        if "skip" in summary:
            min_se = int(np.min(events["source_entry"]))
            if min_se != int(summary["skip"]):
                mismatches.append(f"{shard_name}: skip summary={summary['skip']} vs min(source_entry)={min_se}")

    # Check event_row -> source_entry integrity
    ev_row = tracks["event_row"].astype(np.int32, copy=False)
    if ev_row.size > 0:
        if int(np.min(ev_row)) < 0 or int(np.max(ev_row)) >= n_ev:
            mismatches.append(
                f"{shard_name}: event_row out of bounds [0, {n_ev}): "
                f"[{int(np.min(ev_row))}, {int(np.max(ev_row))}]"
            )
        else:
            ev_se = events["source_entry"][ev_row]
            if not np.array_equal(ev_se, tracks["source_entry"]):
                n_bad = int(np.sum(ev_se != tracks["source_entry"]))
                mismatches.append(f"{shard_name}: {n_bad} tracks have source_entry != mc24_events[event_row]")

    # Locate optional per-stream summary table (handles dict or list layouts cleanly)
    stream_entries: list[tuple[int, int, Mapping[str, Any]]] = []
    for cand_key in ("streams", "by_stream", "per_stream", "stream_counts", "collections"):
        node = summary.get(cand_key)
        if isinstance(node, list):
            for rec in node:
                if isinstance(rec, Mapping) and "build_id" in rec and "col_id" in rec:
                    stream_entries.append((int(rec["build_id"]), int(rec["col_id"]), rec))
            break
        if isinstance(node, Mapping):
            for k, rec in node.items():
                if not isinstance(rec, Mapping):
                    continue
                if "build_id" in rec and "col_id" in rec:
                    stream_entries.append((int(rec["build_id"]), int(rec["col_id"]), rec))
                else:
                    # Try parsing "<build_name>__<col_name>" or "<build_name>/<col_name>"
                    for b_id, b_name in BUILD_ID_TO_NAME.items():
                        for c_id, c_name in COL_ID_TO_NAME.items():
                            if str(k) in (f"{b_name}__{c_name}", f"{b_name}_{c_name}", f"{b_name}/{c_name}"):
                                stream_entries.append((b_id, c_id, rec))
            break

    if stream_entries:
        b_arr = tracks["build_id"].astype(np.int8, copy=False)
        c_arr = tracks["col_id"].astype(np.int8, copy=False)
        in_st0 = tracks["in_st0"].astype(np.int32, copy=False)
        q_r_arr = tracks["q_reco"].astype(np.int8, copy=False)
        q_t_ev = events["q_true"].astype(np.int8, copy=False)[ev_row] if ev_row.size > 0 else np.empty(0, dtype=np.int8)
        valid_q = (q_r_arr != 0) & (q_t_ev != 0)
        for b_id, c_id, srec in stream_entries:
            m = (b_arr == b_id) & (c_arr == c_id)
            n_trk = int(np.sum(m))
            if "n_tracks_total" in srec and int(srec["n_tracks_total"]) != n_trk:
                mismatches.append(
                    f"{shard_name} (b={b_id},c={c_id}): n_tracks_total summary={srec['n_tracks_total']} vs root={n_trk}"
                )
            if "n_events_with_tracks" in srec:
                n_ev_t = int(np.unique(ev_row[m]).size) if n_trk > 0 else 0
                if int(srec["n_events_with_tracks"]) != n_ev_t:
                    mismatches.append(
                        f"{shard_name} (b={b_id},c={c_id}): n_events_with_tracks summary={srec['n_events_with_tracks']} vs root={n_ev_t}"
                    )
            if "n_in_st0_nonzero" in srec:
                n_st0 = int(np.sum(m & (in_st0 > 0)))
                if int(srec["n_in_st0_nonzero"]) != n_st0:
                    mismatches.append(
                        f"{shard_name} (b={b_id},c={c_id}): n_in_st0_nonzero summary={srec['n_in_st0_nonzero']} vs root={n_st0}"
                    )
            m_prl_ok = m & flags["prl2412_base"] & flags["primary_match"] & valid_q
            if "n_prl_good" in srec:
                n_pg = int(np.sum(m_prl_ok))
                if int(srec["n_prl_good"]) != n_pg:
                    mismatches.append(
                        f"{shard_name} (b={b_id},c={c_id}): n_prl_good summary={srec['n_prl_good']} vs root={n_pg}"
                    )
            if "n_prl_flip" in srec:
                n_pf = int(np.sum(m_prl_ok & (q_r_arr != q_t_ev)))
                if int(srec["n_prl_flip"]) != n_pf:
                    mismatches.append(
                        f"{shard_name} (b={b_id},c={c_id}): n_prl_flip summary={srec['n_prl_flip']} vs root={n_pf}"
                    )
            if "n_prl_full4st_good" in srec:
                n_p4g = int(np.sum(m_prl_ok & (in_st0 > 0)))
                if int(srec["n_prl_full4st_good"]) != n_p4g:
                    mismatches.append(
                        f"{shard_name} (b={b_id},c={c_id}): n_prl_full4st_good summary={srec['n_prl_full4st_good']} vs root={n_p4g}"
                    )
            if "n_prl_full4st_flip" in srec:
                n_p4f = int(np.sum(m_prl_ok & (in_st0 > 0) & (q_r_arr != q_t_ev)))
                if int(srec["n_prl_full4st_flip"]) != n_p4f:
                    mismatches.append(
                        f"{shard_name} (b={b_id},c={c_id}): n_prl_full4st_flip summary={srec['n_prl_full4st_flip']} vs root={n_p4f}"
                    )

    return mismatches


def _extract_telemetry(summary: Mapping[str, Any], shard_name: str) -> dict[str, Any]:
    """Extract HTCondor CPU efficiency / walltime / RSS telemetry from shard summary.json."""
    out: dict[str, Any] = {"shard": shard_name}
    sources: list[Mapping[str, Any]] = [summary]
    for sub in ("telemetry", "resources", "runtime", "performance", "htcondor"):
        node = summary.get(sub)
        if isinstance(node, Mapping):
            sources.append(node)
    for field in ("cpu_efficiency_pct", "wall_s", "max_rss_mb", "total_cpu_s", "rdo_stage_wall_s", "cpu_user_s", "cpu_sys_s", "cpu_total_s"):
        val = None
        for src in sources:
            if field in src and src[field] is not None:
                try:
                    fv = float(src[field])
                    if math.isfinite(fv):
                        val = fv
                        break
                except (TypeError, ValueError):
                    pass
        out[field] = val
    return out


def _pack_stream_arrays(
    n_events: int,
    tracks: Mapping[str, np.ndarray],
    flags: Mapping[str, np.ndarray],
    stream_mask: np.ndarray,
    *,
    full4st_primary: bool,
    capture_lead_for_r0022: bool,
) -> dict[str, np.ndarray]:
    """Reduce one (build_id, col_id) stream in a shard to compact `n_events`-aligned arrays.

    Because every `prl2412_*` selection requires `long_tracks == 1`, at most 1 track
    exists per event for all PRL selections. For multi-track selections (`good95_matched`
    and `all_reconstructed`), picks the exact best track per event deterministically by
    `(n_meas desc, chi2/ndof asc, track_idx asc)`.
    """
    ev_row = tracks["event_row"].astype(np.int32, copy=False)
    n_meas = tracks["n_meas"].astype(np.int16, copy=False)
    chi2_ndof = flags["chi2_ndof"]
    track_idx = tracks["track_idx"].astype(np.int16, copy=False)
    q_reco = tracks["q_reco"].astype(np.int8, copy=False)
    p0 = tracks["p0_GeV"].astype(np.float32, copy=False)
    r_max = tracks["r_max_mm"].astype(np.float32, copy=False)
    in_st0 = tracks["in_st0"].astype(np.int16, copy=False)
    t_pdg = tracks["track_truth_pdg"].astype(np.int32, copy=False)
    lt = tracks["long_tracks"].astype(np.int16, copy=False)

    st_primary = flags["st0123_ok"] if full4st_primary else flags["st123_ok"]
    m_prl_3st = stream_mask & flags["prl2412_base"]
    m_prl_prim = m_prl_3st & st_primary
    m_prl_full4 = m_prl_3st & flags["st0123_ok"]
    m_g95_match = stream_mask & flags["good95_base"] & st_primary & flags["primary_match"]
    m_all = stream_mask & (lt > 0)

    # Best track index per event for each category
    idx_prl = _select_best_track_per_event(n_events, ev_row, n_meas, chi2_ndof, track_idx, m_prl_3st)
    idx_g95 = _select_best_track_per_event(n_events, ev_row, n_meas, chi2_ndof, track_idx, m_g95_match)
    idx_all = _select_best_track_per_event(n_events, ev_row, n_meas, chi2_ndof, track_idx, m_all)

    # Pack selection bitmask + PRL track payload (compact!)
    # Bit flags per event:
    #   bit 0 (1):  prl2412_matched (primary station req)
    #   bit 1 (2):  prl2412_matched_3streq
    #   bit 2 (4):  prl2412_matched_full4st
    #   bit 3 (8):  prl2412_event_leading (primary station req, no primary_match)
    #   bit 4 (16): prl2412_p100 (prl2412_matched + p0 > 100 GeV)
    #   bit 5 (32): tight_chi2_n18 (prl2412_matched + chi2/ndof < 2 + n_meas >= 18)
    #   bit 6 (64): good95_matched
    #   bit 7 (128): all_reconstructed
    sel_bits = np.zeros(n_events, dtype=np.uint8)
    prl_q = np.zeros(n_events, dtype=np.int8)
    prl_p0 = np.full(n_events, np.nan, dtype=np.float32)
    prl_rmax = np.full(n_events, np.nan, dtype=np.float32)
    prl_has_st0 = np.zeros(n_events, dtype=np.bool_)
    prl_tpdg = np.zeros(n_events, dtype=np.int32)

    valid_prl_ev = np.flatnonzero(idx_prl >= 0)
    if valid_prl_ev.size > 0:
        t_i = idx_prl[valid_prl_ev]
        prl_q[valid_prl_ev] = q_reco[t_i]
        prl_p0[valid_prl_ev] = p0[t_i]
        prl_rmax[valid_prl_ev] = r_max[t_i]
        prl_has_st0[valid_prl_ev] = in_st0[t_i] > 0
        prl_tpdg[valid_prl_ev] = t_pdg[t_i]

        pm = flags["primary_match"][t_i]
        st_p = st_primary[t_i]
        st_4 = flags["st0123_ok"][t_i]
        p100 = flags["p100_extra"][t_i]
        tight = flags["tight_extra"][t_i]

        bits = np.zeros(valid_prl_ev.size, dtype=np.uint8)
        bits |= np.where(st_p & pm, np.uint8(1), np.uint8(0))
        bits |= np.where(pm, np.uint8(2), np.uint8(0))
        bits |= np.where(st_4 & pm, np.uint8(4), np.uint8(0))
        bits |= np.where(st_p, np.uint8(8), np.uint8(0))
        bits |= np.where(st_p & pm & p100, np.uint8(16), np.uint8(0))
        bits |= np.where(st_p & pm & tight, np.uint8(32), np.uint8(0))
        sel_bits[valid_prl_ev] |= bits

    g95_q = np.zeros(n_events, dtype=np.int8)
    g95_p0 = np.full(n_events, np.nan, dtype=np.float32)
    g95_has_st0 = np.zeros(n_events, dtype=np.bool_)
    valid_g95_ev = np.flatnonzero(idx_g95 >= 0)
    if valid_g95_ev.size > 0:
        t_i = idx_g95[valid_g95_ev]
        sel_bits[valid_g95_ev] |= np.uint8(64)
        g95_q[valid_g95_ev] = q_reco[t_i]
        g95_p0[valid_g95_ev] = p0[t_i]
        g95_has_st0[valid_g95_ev] = in_st0[t_i] > 0

    all_q = np.zeros(n_events, dtype=np.int8)
    all_p0 = np.full(n_events, np.nan, dtype=np.float32)
    all_has_st0 = np.zeros(n_events, dtype=np.bool_)
    valid_all_ev = np.flatnonzero(idx_all >= 0)
    if valid_all_ev.size > 0:
        t_i = idx_all[valid_all_ev]
        sel_bits[valid_all_ev] |= np.uint8(128)
        all_q[valid_all_ev] = q_reco[t_i]
        all_p0[valid_all_ev] = p0[t_i]
        all_has_st0[valid_all_ev] = in_st0[t_i] > 0

    out: dict[str, np.ndarray] = {
        "sel_bits": sel_bits,
        "prl_q": prl_q,
        "prl_p0": prl_p0,
        "prl_rmax": prl_rmax,
        "prl_has_st0": prl_has_st0,
        "prl_tpdg": prl_tpdg,
        "g95_q": g95_q,
        "g95_p0": g95_p0,
        "g95_has_st0": g95_has_st0,
        "all_q": all_q,
        "all_p0": all_p0,
        "all_has_st0": all_has_st0,
    }

    if capture_lead_for_r0022:
        lead_lt = np.zeros(n_events, dtype=np.int16)
        lead_q = np.zeros(n_events, dtype=np.int8)
        lead_p0 = np.full(n_events, np.nan, dtype=np.float32)
        m_lead = stream_mask & (track_idx == 0)
        idx_lead = np.flatnonzero(m_lead)
        if idx_lead.size > 0:
            ev_l = ev_row[idx_lead]
            lead_lt[ev_l] = lt[idx_lead]
            lead_q[ev_l] = q_reco[idx_lead]
            lead_p0[ev_l] = p0[idx_lead]
        out["lead_lt"] = lead_lt
        out["lead_q"] = lead_q
        out["lead_p0"] = lead_p0

    return out


def _read_mc24_shard(shard_dir_str: str) -> dict[str, Any]:
    """Worker function: ingest one MC24 shard (`compact.root` + `summary.json`) cleanly."""
    sdir = Path(shard_dir_str)
    sum_path = sdir / "summary.json"
    root_path = sdir / "compact.root"
    if not sum_path.is_file() or not root_path.is_file():
        raise FileNotFoundError(f"Incomplete shard directory {sdir}: missing summary.json or compact.root")

    summary = json.loads(sum_path.read_text(encoding="utf-8"))
    if "status" in summary and summary["status"] != "ok":
        raise RuntimeError(f"Non-ok shard status in {sum_path}: {summary['status']}")

    with uproot.open(root_path) as rf:
        if "mc24_events" not in rf:
            raise KeyError(f"TTree 'mc24_events' missing in {root_path}")
        if "mc24_tracks" not in rf:
            raise KeyError(f"TTree 'mc24_tracks' missing in {root_path}")

        ev_tree = rf["mc24_events"]
        tr_tree = rf["mc24_tracks"]

        ev_avail = set(ev_tree.keys())
        missing_ev = [b for b in EVENT_BRANCHES if b not in ev_avail]
        if missing_ev:
            raise KeyError(f"Missing mc24_events branches in {root_path}: {missing_ev}")
        events = ev_tree.arrays(list(EVENT_BRANCHES), library="np")

        tr_avail = set(tr_tree.keys())
        missing_tr = [b for b in TRACK_BRANCHES if b not in tr_avail]
        if missing_tr:
            raise KeyError(f"Missing mc24_tracks branches in {root_path}: {missing_tr}")
        tracks = tr_tree.arrays(list(TRACK_BRANCHES), library="np")

    n_events = int(events["source_entry"].size)
    flags = _compute_track_flags(tracks, events)
    mismatches = _check_shard_summary_closure(summary, events, tracks, flags, sdir.name)
    telemetry = _extract_telemetry(summary, sdir.name)

    b_arr = tracks["build_id"].astype(np.int8, copy=False)
    c_arr = tracks["col_id"].astype(np.int8, copy=False)

    streams: dict[tuple[str, str], dict[str, np.ndarray]] = {}
    for curve_key in CURVE_ORDER:
        spec = CURVE_SPECS[curve_key]
        b_id = int(spec["build_id"])
        full4 = bool(spec["full4st_primary"])
        for direction in DIRECTIONS:
            c_id = int(spec["col_by_dir"][direction])
            m_stream = (b_arr == b_id) & (c_arr == c_id)
            cap_r0022 = (curve_key == "master_3st")
            streams[(curve_key, direction)] = _pack_stream_arrays(
                n_events,
                tracks,
                flags,
                m_stream,
                full4st_primary=full4,
                capture_lead_for_r0022=cap_r0022,
            )

    # Keep only event branches needed downstream
    keep_ev_keys = (
        "dataset_id",
        "file_id",
        "source_entry",
        "event_id",
        "primary_pdg",
        "q_true",
        "truth_is_fiducial",
        "p_gen_GeV",
        "theta_gen_rad",
        "p_st1_GeV",
        "theta_st1_rad",
        "n_clus_0",
    )
    compact_events = {k: events[k] for k in keep_ev_keys}

    return {
        "shard_name": sdir.name,
        "n_events": n_events,
        "n_tracks_raw": int(tracks["event_row"].size),
        "mismatches": mismatches,
        "telemetry": telemetry,
        "events": compact_events,
        "streams": streams,
    }


def discover_shard_dirs(shards_dir: Path) -> list[Path]:
    """Discover all shard directories containing `compact.root` + `summary.json`."""
    if not shards_dir.is_dir():
        raise FileNotFoundError(f"Shards directory does not exist: {shards_dir}")
    if (shards_dir / "compact.root").is_file() and (shards_dir / "summary.json").is_file():
        return [shards_dir]
    found: list[Path] = []
    for p in sorted(shards_dir.iterdir()):
        if p.is_dir() and (p / "compact.root").is_file() and (p / "summary.json").is_file():
            found.append(p)
    if not found:
        # Check one level deeper (e.g. shards/<dsid>/<shard>/)
        for root_file in sorted(shards_dir.glob("**/compact.root")):
            p = root_file.parent
            if (p / "summary.json").is_file():
                found.append(p)
    return found


def load_all_shards(
    shards_dir: Path,
    *,
    workers: int = 4,
    expected_shards: int | None = None,
) -> dict[str, Any]:
    """Ingest all shards in parallel (`spawn`), concatenate, and assert zero duplicates/mismatches."""
    shard_dirs = discover_shard_dirs(shards_dir)
    if not shard_dirs:
        raise RuntimeError(f"No valid shard directories (compact.root + summary.json) found under {shards_dir}")
    if expected_shards is not None and expected_shards > 0 and len(shard_dirs) != int(expected_shards):
        raise RuntimeError(
            f"Expected {expected_shards} shards under {shards_dir}, found {len(shard_dirs)}"
        )

    shard_strs = [str(p) for p in shard_dirs]
    n_workers = max(1, min(int(workers), len(shard_strs)))
    if n_workers == 1:
        results = [_read_mc24_shard(s) for s in shard_strs]
    else:
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=n_workers, mp_context=ctx) as ex:
            results = list(ex.map(_read_mc24_shard, shard_strs))

    all_mismatches: list[str] = []
    telemetry_rows: list[dict[str, Any]] = []
    total_tracks_raw = 0
    for r in results:
        all_mismatches.extend(r["mismatches"])
        telemetry_rows.append(r["telemetry"])
        total_tracks_raw += int(r["n_tracks_raw"])

    if all_mismatches:
        preview = "; ".join(all_mismatches[:5])
        raise RuntimeError(f"Shard summary.json closure failed ({len(all_mismatches)} mismatches): {preview}")

    ev_keys = list(results[0]["events"].keys())
    events = {k: np.concatenate([r["events"][k] for r in results]) for k in ev_keys}
    n_events = int(events["source_entry"].size)

    # Assert 0 duplicate (dataset_id, file_id, source_entry) keys
    key_dt = np.dtype([("ds", np.int32), ("fi", np.int32), ("se", np.int32)])
    ev_id_keys = np.empty(n_events, dtype=key_dt)
    ev_id_keys["ds"] = events["dataset_id"].astype(np.int32, copy=False)
    ev_id_keys["fi"] = events["file_id"].astype(np.int32, copy=False)
    ev_id_keys["se"] = events["source_entry"].astype(np.int32, copy=False)
    n_unique = int(np.unique(ev_id_keys).size)
    n_duplicates = n_events - n_unique
    if n_duplicates != 0:
        raise RuntimeError(
            f"Detected {n_duplicates} duplicate (dataset_id, file_id, source_entry) keys across {len(results)} shards!"
        )

    streams: dict[tuple[str, str], dict[str, np.ndarray]] = {}
    for curve_key in CURVE_ORDER:
        for direction in DIRECTIONS:
            sk = (curve_key, direction)
            arr_keys = list(results[0]["streams"][sk].keys())
            streams[sk] = {
                ak: np.concatenate([r["streams"][sk][ak] for r in results])
                for ak in arr_keys
            }

    return {
        "n_shards": len(results),
        "shard_names": [r["shard_name"] for r in results],
        "n_events": n_events,
        "n_tracks_raw": total_tracks_raw,
        "n_duplicate_event_keys": n_duplicates,
        "n_summary_mismatches": len(all_mismatches),
        "telemetry_rows": telemetry_rows,
        "events": events,
        "streams": streams,
    }


# ---------------------------------------------------------------------------
# Statistical Engines: Strata, Paired Ratios, CMH, Thresholds
# ---------------------------------------------------------------------------


def _selection_arrays(
    stream: Mapping[str, np.ndarray],
    sel_name: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return `(pass_mask, q_reco, p0_GeV, has_st0)` for a selection name."""
    bits = stream["sel_bits"]
    if sel_name == "prl2412_matched":
        return (bits & np.uint8(1)) != 0, stream["prl_q"], stream["prl_p0"], stream["prl_has_st0"]
    if sel_name == "prl2412_matched_3streq":
        return (bits & np.uint8(2)) != 0, stream["prl_q"], stream["prl_p0"], stream["prl_has_st0"]
    if sel_name == "prl2412_matched_full4st":
        return (bits & np.uint8(4)) != 0, stream["prl_q"], stream["prl_p0"], stream["prl_has_st0"]
    if sel_name == "prl2412_event_leading":
        return (bits & np.uint8(8)) != 0, stream["prl_q"], stream["prl_p0"], stream["prl_has_st0"]
    if sel_name == "prl2412_p100":
        return (bits & np.uint8(16)) != 0, stream["prl_q"], stream["prl_p0"], stream["prl_has_st0"]
    if sel_name == "tight_chi2_n18":
        return (bits & np.uint8(32)) != 0, stream["prl_q"], stream["prl_p0"], stream["prl_has_st0"]
    if sel_name == "good95_matched":
        return (bits & np.uint8(64)) != 0, stream["g95_q"], stream["g95_p0"], stream["g95_has_st0"]
    if sel_name == "all_reconstructed":
        return (bits & np.uint8(128)) != 0, stream["all_q"], stream["all_p0"], stream["all_has_st0"]
    raise ValueError(f"Unknown selection name: {sel_name!r}")


def evaluate_stratum(
    events: Mapping[str, np.ndarray],
    sel_mask: np.ndarray,
    q_reco: np.ndarray,
    p0_gev: np.ndarray,
    has_st0: np.ndarray,
    bin_mask: np.ndarray,
    *,
    p_axis_arr: np.ndarray | None = None,
    p_lo: float | None = None,
    p_hi: float | None = None,
) -> dict[str, Any]:
    """Evaluate full charge-ID statistics on `bin_mask & sel_mask`."""
    m = bin_mask & sel_mask
    n_selected = int(np.sum(m))
    n_events_in_bin = int(np.sum(bin_mask))

    q_t = events["q_true"][m].astype(np.int8, copy=False)
    q_r = q_reco[m].astype(np.int8, copy=False)
    p_gen = events["p_gen_GeV"][m].astype(np.float64, copy=False)
    p_st1 = events["p_st1_GeV"][m].astype(np.float64, copy=False)
    p_rec = p0_gev[m].astype(np.float64, copy=False)
    st0 = has_st0[m].astype(np.bool_, copy=False)
    p_ax = (p_axis_arr[m].astype(np.float64, copy=False) if p_axis_arr is not None else p_gen)

    q_t_valid = np.isin(q_t, (-1, 1))
    q_r_valid = np.isin(q_r, (-1, 1))
    valid = q_t_valid & q_r_valid
    misid = valid & (q_r != q_t)

    denom = int(np.sum(valid))
    k_misid = int(np.sum(misid))
    n_q_invalid = int(np.sum(~q_r_valid))

    rec = binomial_rate_record(k_misid, denom, n_q_reco_zero_or_invalid=n_q_invalid)
    rec["N"] = denom
    rec["k"] = k_misid
    rec["n_selected"] = n_selected
    rec["n_events_in_bin"] = n_events_in_bin
    rec["cid_eff"] = (1.0 - float(rec["rate"])) if rec["rate"] is not None else None
    if p_lo is not None:
        rec["p_lo_GeV"] = float(p_lo)
    if p_hi is not None and math.isfinite(p_hi):
        rec["p_hi_GeV"] = float(p_hi)

    # Track-weighted momentum moments on valid tracks
    p_v = p_ax[valid]
    p_v_fin = p_v[np.isfinite(p_v) & (p_v > 0.0)]
    if p_v_fin.size > 0:
        rec["p_mean_GeV"] = float(np.mean(p_v_fin))
        rec["p_median_GeV"] = float(np.median(p_v_fin))
    else:
        rec["p_mean_GeV"] = None
        rec["p_median_GeV"] = None

    # mu+ / mu- separate counts & 50/50 charge-balanced rate
    m_pos = valid & (q_t == 1)
    m_neg = valid & (q_t == -1)
    d_pos = int(np.sum(m_pos))
    k_pos = int(np.sum(m_pos & (q_r != q_t)))
    d_neg = int(np.sum(m_neg))
    k_neg = int(np.sum(m_neg & (q_r != q_t)))
    mup_rec = binomial_rate_record(k_pos, d_pos)
    mum_rec = binomial_rate_record(k_neg, d_neg)
    rec["mup"] = mup_rec
    rec["mum"] = mum_rec
    rec["fisher_mup_vs_mum_p"] = exact_fisher_2x2_pvalue(k_pos, d_pos, k_neg, d_neg)

    if d_pos > 0 and d_neg > 0:
        rp = float(k_pos) / float(d_pos)
        rm = float(k_neg) / float(d_neg)
        r_bal = 0.5 * (rp + rm)
        se_bal = 0.5 * math.sqrt(rp * (1.0 - rp) / float(d_pos) + rm * (1.0 - rm) / float(d_neg))
        rec["rate_50_50_balanced"] = float(r_bal)
        rec["se_50_50_balanced"] = float(se_bal)
    else:
        rec["rate_50_50_balanced"] = rec["rate"]
        rec["se_50_50_balanced"] = None

    # IFT hit fraction
    n_st0_pos = int(np.sum(valid & st0))
    rec["n_in_st0_gt0"] = n_st0_pos
    rec["ift_hit_fraction"] = (float(n_st0_pos) / float(denom)) if denom > 0 else None

    # q/p resolution sigma_68 and p_reco / p_gen median
    m_kin = valid & np.isfinite(p_gen) & (p_gen > 0.0) & np.isfinite(p_rec) & (p_rec > 0.0)
    if np.any(m_kin):
        p_g_k = p_gen[m_kin]
        p_r_k = p_rec[m_kin]
        q_t_k = q_t[m_kin].astype(np.float64)
        q_r_k = q_r[m_kin].astype(np.float64)
        res_qop = (q_r_k / p_r_k - q_t_k / p_g_k) / (1.0 / p_g_k)
        # Signed relative curvature residual: q_true * (q_reco/p_reco - q_true/p_true) / (1/p_true)
        res_qop_signed = q_t_k * res_qop
        rec["qop_sigma_68"] = _iqr68_half_np(res_qop_signed)
        rec["p_reco_over_p_gen_median"] = float(np.median(p_r_k / p_g_k))
    else:
        rec["qop_sigma_68"] = None
        rec["p_reco_over_p_gen_median"] = None

    # Catastrophic bremsstrahlung (p_st1 > 0 and p_st1 / p_gen < 0.5)
    m_has_st1 = valid & np.isfinite(p_st1) & (p_st1 > 0.0) & np.isfinite(p_gen) & (p_gen > 0.0)
    n_has_st1 = int(np.sum(m_has_st1))
    m_brems = m_has_st1 & ((p_st1 / p_gen) < 0.5)
    n_brems = int(np.sum(m_brems))
    k_brems = int(np.sum(m_brems & (q_r != q_t)))
    m_nobrems = m_has_st1 & (~m_brems)
    n_nobrems = int(np.sum(m_nobrems))
    k_nobrems = int(np.sum(m_nobrems & (q_r != q_t)))
    rec["catastrophic_brems"] = {
        "n_with_p_st1": n_has_st1,
        "n_brems": n_brems,
        "frac_brems": (float(n_brems) / float(n_has_st1)) if n_has_st1 > 0 else None,
        "k_brems_flip": k_brems,
        "rate_brems_flip": (float(k_brems) / float(n_brems)) if n_brems > 0 else None,
        "n_non_brems": n_nobrems,
        "k_non_brems_flip": k_nobrems,
        "rate_non_brems_flip": (float(k_nobrems) / float(n_nobrems)) if n_nobrems > 0 else None,
    }

    return rec


def compute_paired_ratio_cell(
    q_true: np.ndarray,
    p_gen: np.ndarray,
    pass_num: np.ndarray,
    q_num: np.ndarray,
    pass_den: np.ndarray,
    q_den: np.ndarray,
    bin_mask: np.ndarray,
    *,
    p_lo: float | None = None,
    p_hi: float | None = None,
) -> dict[str, Any]:
    """Exact same-event paired 2x2 table, McNemar p-value, ratio CI, and Bonferroni >=95% CL LB."""
    valid_q = np.isin(q_true, (-1, 1)) & np.isin(q_num, (-1, 1)) & np.isin(q_den, (-1, 1))
    both = bin_mask & pass_num & pass_den & valid_q
    n_both = int(np.sum(both))

    f_num = (q_num[both] != q_true[both]) if n_both > 0 else np.empty(0, dtype=np.bool_)
    f_den = (q_den[both] != q_true[both]) if n_both > 0 else np.empty(0, dtype=np.bool_)

    n_both_ok = int(np.sum((~f_num) & (~f_den)))
    n_num_only_flip = int(np.sum(f_num & (~f_den)))
    n_den_only_flip = int(np.sum((~f_num) & f_den))
    n_both_flip = int(np.sum(f_num & f_den))
    n_disc = n_num_only_flip + n_den_only_flip

    k_num = n_num_only_flip + n_both_flip
    k_den = n_den_only_flip + n_both_flip

    p_num = (float(k_num) / float(n_both)) if n_both > 0 else None
    p_den = (float(k_den) / float(n_both)) if n_both > 0 else None
    ci_num = list(clopper_pearson_interval(k_num, n_both))
    ci_den = list(clopper_pearson_interval(k_den, n_both))
    mcnemar_p = exact_mcnemar_pvalue(n_num_only_flip, n_den_only_flip) if n_both > 0 else None

    ratio: float | None = None
    ratio_ci95_paired: list[float | None] = [None, None]
    ratio_lb95_bonferroni: float | None = None
    ratio_ub95_bonferroni: float | None = None

    if n_both > 0 and k_num > 0 and k_den > 0:
        ratio = float(k_num) / float(k_den)
        # Exact paired delta-method SE of log(p_num / p_den): sqrt((b + c) / (k_num * k_den))
        if n_disc > 0:
            se_log_r = math.sqrt(float(n_disc) / float(k_num * k_den))
            ratio_ci95_paired = [
                float(ratio * math.exp(-Z_95 * se_log_r)),
                float(ratio * math.exp(+Z_95 * se_log_r)),
            ]
        else:
            ratio_ci95_paired = [float(ratio), float(ratio)]
    elif n_both > 0 and k_num > 0 and k_den == 0:
        # Conservative Bonferroni >= 95% CL lower bound: ci95_cp_num[0] / ci95_cp_den[1]
        if ci_num[0] is not None and ci_den[1] is not None and ci_den[1] > 0.0:
            ratio_lb95_bonferroni = float(ci_num[0]) / float(ci_den[1])
    elif n_both > 0 and k_num == 0 and k_den > 0:
        ratio = 0.0
        if ci_num[1] is not None and ci_den[0] is not None and ci_den[0] > 0.0:
            ratio_ub95_bonferroni = float(ci_num[1]) / float(ci_den[0])

    p_v = p_gen[both] if n_both > 0 else np.empty(0, dtype=np.float64)
    p_v = p_v[np.isfinite(p_v) & (p_v > 0.0)]
    p_mean = float(np.mean(p_v)) if p_v.size > 0 else None

    out: dict[str, Any] = {
        "n_both_pass": n_both,
        "n_paired": n_both,
        "n_both_ok": n_both_ok,
        "n_num_only_flip": n_num_only_flip,
        "n_den_only_flip": n_den_only_flip,
        "n_both_flip": n_both_flip,
        "n_discordant": n_disc,
        "k_num": k_num,
        "k_den": k_den,
        "p_num": p_num,
        "ci95_cp_num": ci_num,
        "p_den": p_den,
        "ci95_cp_den": ci_den,
        "ratio": ratio,
        "ratio_ci95_paired": ratio_ci95_paired,
        "ratio_lb95_bonferroni": ratio_lb95_bonferroni,
        "ratio_ub95_bonferroni": ratio_ub95_bonferroni,
        "lb95_method": "bonferroni_cp95_lo_over_cp95_hi",
        "mcnemar_exact_p": mcnemar_p,
        "p_mean_GeV": p_mean,
    }
    if p_lo is not None:
        out["p_lo_GeV"] = float(p_lo)
    if p_hi is not None and math.isfinite(p_hi):
        out["p_hi_GeV"] = float(p_hi)
    return out


def compute_cmh_stratified_test(
    strata_tables: Sequence[tuple[int, int, int, int]],
) -> dict[str, Any]:
    """Stratified Cochran-Mantel-Haenszel test for `mu+` vs `mu-` across momentum bins.

    Each element of `strata_tables` is `(k_mup, n_mup, k_mum, n_mum)`.
    Returns exact CMH chi2, continuity-corrected chi2, p-values, common Mantel-Haenszel
    odds ratio `OR(mu+ / mu-)` with Robins-Breslow-Greenland 95% CI, and naive unstratified
    pooled Fisher test for Simpson's paradox comparison.
    """
    sum_num = 0.0
    sum_var = 0.0
    mh_num = 0.0
    mh_den = 0.0
    rbg_s1 = 0.0
    rbg_s2 = 0.0
    rbg_s3 = 0.0
    n_informative = 0

    tot_kp = tot_np = tot_km = tot_nm = 0
    for kp, np_, km, nm in strata_tables:
        tot_kp += int(kp)
        tot_np += int(np_)
        tot_km += int(km)
        tot_nm += int(nm)

        a = float(kp)
        b = float(np_ - kp)
        c = float(km)
        d = float(nm - km)
        n1 = float(np_)
        n2 = float(nm)
        m1 = a + c
        m2 = b + d
        n = n1 + n2
        if n <= 1.0 or n1 <= 0.0 or n2 <= 0.0 or m1 <= 0.0 or m2 <= 0.0:
            continue
        n_informative += 1
        e_a = n1 * m1 / n
        v_a = (n1 * n2 * m1 * m2) / (n * n * (n - 1.0))
        sum_num += a - e_a
        sum_var += v_a

        r_i = a * d / n
        s_i = b * c / n
        mh_num += r_i
        mh_den += s_i
        p_i = (a + d) / n
        q_i = (b + c) / n
        rbg_s1 += p_i * r_i
        rbg_s2 += p_i * s_i + q_i * r_i
        rbg_s3 += q_i * s_i

    if sum_var > 0.0:
        chi2_raw = (sum_num * sum_num) / sum_var
        chi2_cc = (max(0.0, abs(sum_num) - 0.5) ** 2) / sum_var
        p_raw = float(math.erfc(math.sqrt(chi2_raw / 2.0)))
        p_cc = float(math.erfc(math.sqrt(chi2_cc / 2.0)))
    else:
        chi2_raw = 0.0
        chi2_cc = 0.0
        p_raw = 1.0
        p_cc = 1.0

    mh_or: float | None = None
    mh_or_ci95: list[float | None] = [None, None]
    if mh_num > 0.0 and mh_den > 0.0:
        mh_or = float(mh_num / mh_den)
        var_log_or = (
            rbg_s1 / (2.0 * mh_num * mh_num)
            + rbg_s2 / (2.0 * mh_num * mh_den)
            + rbg_s3 / (2.0 * mh_den * mh_den)
        )
        if var_log_or >= 0.0 and math.isfinite(var_log_or):
            se_log_or = math.sqrt(var_log_or)
            mh_or_ci95 = [
                float(mh_or * math.exp(-Z_95 * se_log_or)),
                float(mh_or * math.exp(+Z_95 * se_log_or)),
            ]

    naive_p = exact_fisher_2x2_pvalue(tot_kp, tot_np, tot_km, tot_nm)
    rate_p = (float(tot_kp) / float(tot_np)) if tot_np > 0 else None
    rate_m = (float(tot_km) / float(tot_nm)) if tot_nm > 0 else None

    return {
        "n_strata_total": len(strata_tables),
        "n_strata_informative": n_informative,
        "cmh_chi2": float(chi2_raw),
        "cmh_p": p_raw,
        "cmh_chi2_cc": float(chi2_cc),
        "cmh_p_cc": p_cc,
        "sum_observed_minus_expected_mup": float(sum_num),
        "sum_variance": float(sum_var),
        "mh_common_odds_ratio_mup_over_mum": mh_or,
        "mh_common_or_ci95": mh_or_ci95,
        "naive_pooled_mup": binomial_rate_record(tot_kp, tot_np),
        "naive_pooled_mum": binomial_rate_record(tot_km, tot_nm),
        "naive_ratio_mup_over_mum": (
            float(rate_p / rate_m) if (rate_p is not None and rate_m is not None and rate_m > 0.0) else None
        ),
        "naive_pooled_fisher_p": naive_p,
    }


# ---------------------------------------------------------------------------
# Diagnostics: Polar-Angle Scan, Shower/Outer-Ring, Secondary-e, EOS r0022
# ---------------------------------------------------------------------------


def compute_polar_angle_scan(
    events: Mapping[str, np.ndarray],
    streams: Mapping[tuple[str, str], Mapping[str, np.ndarray]],
    *,
    sel_name: str = "prl2412_matched",
) -> dict[str, Any]:
    """Scan P_misID vs `theta_st1_mrad` & `theta_gen_mrad` at `p_gen in [1000, 3000)` GeV."""
    p_gen = events["p_gen_GeV"].astype(np.float64, copy=False)
    p_lo, p_hi = THETA_SCAN_P_RANGE_GEV
    m_pwin = np.isfinite(p_gen) & (p_gen >= p_lo) & (p_gen < p_hi)

    theta_sources = {
        "theta_st1_mrad": events["theta_st1_rad"].astype(np.float64, copy=False) * 1000.0,
        "theta_gen_mrad": events["theta_gen_rad"].astype(np.float64, copy=False) * 1000.0,
    }

    out: dict[str, Any] = {
        "selection": sel_name,
        "p_range_GeV": [p_lo, p_hi],
        "theta_edges_mrad": list(THETA_MRAD_EDGES),
        "by_angle_var": {},
    }

    for var_name, th_mrad in theta_sources.items():
        by_dir: dict[str, Any] = {}
        for direction in DIRECTIONS:
            by_curve: dict[str, Any] = {}
            for curve_key in CURVE_ORDER:
                st = streams[(curve_key, direction)]
                sel_m, q_r, p0, has_st0 = _selection_arrays(st, sel_name)
                bins_out: list[dict[str, Any]] = []
                for i in range(len(THETA_MRAD_EDGES) - 1):
                    t_lo = THETA_MRAD_EDGES[i]
                    t_hi = THETA_MRAD_EDGES[i + 1]
                    if i < len(THETA_MRAD_EDGES) - 2:
                        m_th = m_pwin & np.isfinite(th_mrad) & (th_mrad >= t_lo) & (th_mrad < t_hi)
                    else:
                        m_th = m_pwin & np.isfinite(th_mrad) & (th_mrad >= t_lo) & (th_mrad <= t_hi)
                    rec = evaluate_stratum(events, sel_m, q_r, p0, has_st0, m_th)
                    th_v = th_mrad[m_th & sel_m]
                    th_v = th_v[np.isfinite(th_v) & (th_v >= 0.0)]
                    rec["theta_lo_mrad"] = float(t_lo)
                    rec["theta_hi_mrad"] = float(t_hi)
                    rec["theta_center_mrad"] = 0.5 * float(t_lo + t_hi)
                    rec["theta_mean_mrad"] = float(np.mean(th_v)) if th_v.size > 0 else None
                    bins_out.append(rec)
                by_curve[curve_key] = bins_out
            by_dir[direction] = by_curve
        out["by_angle_var"][var_name] = by_dir
    return out


def compute_shower_outer_and_secondary_diagnostics(
    events: Mapping[str, np.ndarray],
    streams: Mapping[tuple[str, str], Mapping[str, np.ndarray]],
) -> dict[str, Any]:
    """Tungsten shower (`n_clus_0`), outer ring (`r_max`), and secondary-e substitution."""
    p_gen = events["p_gen_GeV"].astype(np.float64, copy=False)
    n_c0 = events["n_clus_0"].astype(np.int32, copy=False)
    q_t = events["q_true"].astype(np.int8, copy=False)

    windows = {
        "all_p": np.isfinite(p_gen) & (p_gen >= 10.0),
        "ge_1000_GeV": np.isfinite(p_gen) & (p_gen >= 1000.0),
        "1000_3000_GeV": np.isfinite(p_gen) & (p_gen >= 1000.0) & (p_gen < 3000.0),
    }

    out: dict[str, Any] = {}
    for direction in DIRECTIONS:
        dir_node: dict[str, Any] = {}
        for curve_key in CURVE_ORDER:
            st = streams[(curve_key, direction)]
            m_matched, q_m, p0_m, st0_m = _selection_arrays(st, "prl2412_matched")
            m_leading, q_l, p0_l, st0_l = _selection_arrays(st, "prl2412_event_leading")
            rmax = st["prl_rmax"].astype(np.float64, copy=False)
            tpdg = st["prl_tpdg"].astype(np.int32, copy=False)

            w_out: dict[str, Any] = {}
            for w_name, m_w in windows.items():
                # Tungsten shower multiplicity: n_clus_0 <= 12 vs > 12
                m_clean = m_w & (n_c0 >= 0) & (n_c0 <= 12)
                m_shower = m_w & (n_c0 > 12)
                r_clean = evaluate_stratum(events, m_matched, q_m, p0_m, st0_m, m_clean)
                r_shower = evaluate_stratum(events, m_matched, q_m, p0_m, st0_m, m_shower)

                # Outer ring: r_max < 85 mm vs 85 <= r_max < 95 mm
                m_core = m_w & np.isfinite(rmax) & (rmax >= 0.0) & (rmax < 85.0)
                m_outer = m_w & np.isfinite(rmax) & (rmax >= 85.0) & (rmax < 95.0)
                r_core = evaluate_stratum(events, m_matched, q_m, p0_m, st0_m, m_core)
                r_outer = evaluate_stratum(events, m_matched, q_m, p0_m, st0_m, m_outer)

                # Secondary-e substitution: prl2412_event_leading vs prl2412_matched
                r_m = evaluate_stratum(events, m_matched, q_m, p0_m, st0_m, m_w)
                r_l = evaluate_stratum(events, m_leading, q_l, p0_l, st0_l, m_w)
                m_unmatched = m_w & m_leading & (~m_matched) & np.isin(q_t, (-1, 1)) & np.isin(q_l, (-1, 1))
                n_unm = int(np.sum(m_unmatched))
                k_unm = int(np.sum(m_unmatched & (q_l != q_t)))
                abs_pdg = np.abs(tpdg[m_unmatched]) if n_unm > 0 else np.empty(0, dtype=np.int32)
                n_unm_e = int(np.sum(abs_pdg == 11))
                n_unm_mu = int(np.sum(abs_pdg == 13))
                n_unm_other = n_unm - n_unm_e - n_unm_mu

                delta_abs = (
                    float(r_l["rate"] - r_m["rate"])
                    if (r_l["rate"] is not None and r_m["rate"] is not None)
                    else None
                )

                w_out[w_name] = {
                    "tungsten_shower_nclus0": {
                        "le_12": r_clean,
                        "gt_12": r_shower,
                        "fisher_exact_p": exact_fisher_2x2_pvalue(
                            r_clean["k_misid"], r_clean["denom"], r_shower["k_misid"], r_shower["denom"]
                        ),
                    },
                    "outer_ring_rmax_mm": {
                        "lt_85": r_core,
                        "85_to_95": r_outer,
                        "fisher_exact_p": exact_fisher_2x2_pvalue(
                            r_core["k_misid"], r_core["denom"], r_outer["k_misid"], r_outer["denom"]
                        ),
                    },
                    "secondary_substitution": {
                        "prl2412_matched": {
                            "denom": r_m["denom"],
                            "k_misid": r_m["k_misid"],
                            "rate": r_m["rate"],
                            "ci95_cp": r_m["ci95_cp"],
                        },
                        "prl2412_event_leading": {
                            "denom": r_l["denom"],
                            "k_misid": r_l["k_misid"],
                            "rate": r_l["rate"],
                            "ci95_cp": r_l["ci95_cp"],
                        },
                        "unmatched_subset": binomial_rate_record(k_unm, n_unm),
                        "unmatched_pdg_counts": {
                            "abs_pdg_11_e": n_unm_e,
                            "abs_pdg_13_mu": n_unm_mu,
                            "other": n_unm_other,
                        },
                        "delta_rate_leading_minus_matched": delta_abs,
                    },
                }
            dir_node[curve_key] = w_out
        out[direction] = dir_node
    return out


def run_eos_r0022_closure_check(
    events: Mapping[str, np.ndarray],
    streams: Mapping[tuple[str, str], Mapping[str, np.ndarray]],
    eos_base_dir: Path,
) -> dict[str, Any]:
    """Directly compare `master_3st` `bwd`/`fwd` on `file_id==0` vs EOS `s0013-r0022` `bck`/`phy`."""
    ds_arr = events["dataset_id"].astype(np.int32, copy=False)
    fi_arr = events["file_id"].astype(np.int32, copy=False)
    se_arr = events["source_entry"].astype(np.int32, copy=False)

    results: dict[str, Any] = {
        "enabled": True,
        "eos_base_dir": str(eos_base_dir),
        "comparisons": {},
    }

    for dsid in (100047, 100048):
        m_f0 = (ds_arr == dsid) & (fi_arr == 0)
        if not np.any(m_f0):
            continue
        idx_f0 = np.flatnonzero(m_f0)
        se_f0 = se_arr[idx_f0]
        max_se = int(np.max(se_f0))

        for eos_sub, local_dir in (("bck", "bwd"), ("phy", "fwd")):
            comp_key = f"{dsid}_{local_dir}_vs_eos_{eos_sub}"
            pattern = str(eos_base_dir / str(dsid) / eos_sub / "s0013-r0022" / "*00000-00049*PHYS.root")
            matches = sorted(glob.glob(pattern))
            if not matches:
                # Fallback: any PHYS.root directly inside eos_base_dir/<dsid>/<eos_sub>/s0013-r0022/
                matches = sorted(glob.glob(str(eos_base_dir / str(dsid) / eos_sub / "s0013-r0022" / "*.root")))
            if not matches:
                results["comparisons"][comp_key] = {
                    "present": False,
                    "reason": f"No EOS r0022 file matching {pattern}",
                }
                continue

            eos_path = matches[0]
            try:
                with uproot.open(eos_path) as rf:
                    t = rf["nt"]
                    n_eos = int(t.num_entries)
                    stop = min(n_eos, max_se + 1)
                    eos_arr = t.arrays(["longTracks", "Track_charge", "Track_p0"], entry_stop=stop, library="np")
            except Exception as exc:
                results["comparisons"][comp_key] = {
                    "present": False,
                    "eos_file": eos_path,
                    "reason": f"Failed reading EOS file: {exc}",
                }
                continue

            in_range = se_f0 < stop
            idx_ov = idx_f0[in_range]
            se_ov = se_f0[in_range]
            n_ov = int(idx_ov.size)
            if n_ov == 0:
                results["comparisons"][comp_key] = {"present": False, "eos_file": eos_path, "n_overlap": 0}
                continue

            st = streams[("master_3st", local_dir)]
            loc_lt = st["lead_lt"][idx_ov].astype(np.int32)
            loc_q = st["lead_q"][idx_ov].astype(np.int32)
            loc_p0_mev = st["lead_p0"][idx_ov].astype(np.float64) * 1000.0

            eos_lt = np.asarray(eos_arr["longTracks"], dtype=np.int32)[se_ov]
            same_lt = int(np.sum(loc_lt == eos_lt))

            eos_q_obj = eos_arr["Track_charge"]
            eos_p0_obj = eos_arr["Track_p0"]
            eos_q0 = np.zeros(n_ov, dtype=np.int32)
            eos_p0 = np.full(n_ov, np.nan, dtype=np.float64)
            for j, eidx in enumerate(se_ov):
                qv = eos_q_obj[int(eidx)]
                pv = eos_p0_obj[int(eidx)]
                if len(qv) > 0:
                    eos_q0[j] = int(qv[0])
                if len(pv) > 0:
                    eos_p0[j] = float(pv[0])

            both_has = (loc_lt > 0) & (eos_lt > 0) & np.isin(loc_q, (-1, 1)) & np.isin(eos_q0, (-1, 1))
            n_both_has = int(np.sum(both_has))
            same_q = int(np.sum(both_has & (loc_q == eos_q0)))
            dp0 = np.abs(loc_p0_mev[both_has] - eos_p0[both_has])
            dp0 = dp0[np.isfinite(dp0)]

            results["comparisons"][comp_key] = {
                "present": True,
                "dataset_id": dsid,
                "local_curve": "master_3st",
                "local_direction": local_dir,
                "eos_subdir": eos_sub,
                "eos_file": eos_path,
                "n_overlap": n_ov,
                "n_same_lt": same_lt,
                "same_lt_frac": float(same_lt) / float(n_ov),
                "n_both_has_track": n_both_has,
                "n_same_q": same_q,
                "same_q_frac": (float(same_q) / float(n_both_has)) if n_both_has > 0 else None,
                "max_dp0_MeV": float(np.max(dp0)) if dp0.size > 0 else None,
                "median_dp0_MeV": float(np.median(dp0)) if dp0.size > 0 else None,
                "p95_dp0_MeV": float(np.quantile(dp0, 0.95)) if dp0.size > 0 else None,
            }

    # Aggregate headline summary across present comparisons
    present_comps = [c for c in results["comparisons"].values() if c.get("present")]
    if present_comps:
        tot_ov = sum(int(c["n_overlap"]) for c in present_comps)
        tot_lt = sum(int(c["n_same_lt"]) for c in present_comps)
        tot_bh = sum(int(c["n_both_has_track"]) for c in present_comps)
        tot_sq = sum(int(c["n_same_q"]) for c in present_comps)
        max_dps = [float(c["max_dp0_MeV"]) for c in present_comps if c.get("max_dp0_MeV") is not None]
        results["headline"] = {
            "n_comparisons": len(present_comps),
            "total_overlap": tot_ov,
            "same_lt_frac": (float(tot_lt) / float(tot_ov)) if tot_ov > 0 else None,
            "same_q_frac": (float(tot_sq) / float(tot_bh)) if tot_bh > 0 else None,
            "max_dp0_MeV": max(max_dps) if max_dps else None,
        }
    return results


def load_stage15_gun_benchmark(path: Path | None) -> dict[str, Any]:
    """Load compact Stage 15 mono-gun + CRLB benchmark curves for Fig 1 & Fig 2(c)."""
    chosen: Path | None = None
    if path is not None:
        if path.is_file():
            chosen = path
    else:
        for cand in DEFAULT_STAGE15_GUN_JSON_CANDIDATES:
            if cand.is_file():
                chosen = cand
                break

    if chosen is None:
        return {"present": False, "source_path": str(path) if path else None}

    raw = json.loads(chosen.read_text(encoding="utf-8"))
    crlb_40 = raw.get("theory_benchmarks", {}).get("crlb_grid_40pt", {})
    compact_crlb = {
        "p_grid_GeV": list(crlb_40.get("p_grid_GeV") or []),
        "3st": {
            "p_l2b_gauss": list((crlb_40.get("3st") or {}).get("p_l2b_gauss") or []),
            "p_l1_gauss": list((crlb_40.get("3st") or {}).get("p_l1_gauss") or []),
        },
        "4st_pb": {
            "p_l2b_gauss": list((crlb_40.get("4st_pb") or {}).get("p_l2b_gauss") or []),
            "p_l1_gauss": list((crlb_40.get("4st_pb") or {}).get("p_l1_gauss") or []),
        },
    }

    configs_out: dict[str, list[dict[str, Any]]] = {}
    for ckey in ("3st_rot", "3st_unrot", "4st_rot", "4st_unrot"):
        by_e = (
            raw.get("configs", {})
            .get(ckey, {})
            .get("stages", {})
            .get("post_refit_ckf1", {})
            .get("selections", {})
            .get("full_station_good95", {})
            .get("by_energy", {})
        )
        rows: list[dict[str, Any]] = []
        for ek, rec in sorted(by_e.items(), key=lambda kv: float(kv[0])):
            if not isinstance(rec, Mapping):
                continue
            rows.append(
                {
                    "beam_p_GeV": float(rec.get("beam_p_GeV", float(ek))),
                    "denom": int(rec.get("denom", 0)),
                    "k_misid": int(rec.get("k_misid", 0)),
                    "rate": rec.get("rate"),
                    "ci95_cp": rec.get("ci95_cp"),
                    "ul95_onesided": rec.get("ul95_onesided"),
                }
            )
        configs_out[ckey] = rows

    return {
        "present": True,
        "source_path": str(chosen),
        "crlb_grid_40pt": compact_crlb,
        "configs_full_station_good95_post_refit": configs_out,
    }


def aggregate_htcondor_telemetry(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate shard-level CPU efficiency, walltime, and RSS telemetry."""
    out: dict[str, Any] = {"n_shards": len(rows)}
    for field in ("cpu_efficiency_pct", "wall_s", "max_rss_mb", "total_cpu_s", "rdo_stage_wall_s", "cpu_user_s", "cpu_sys_s", "cpu_total_s"):
        vals = [float(r[field]) for r in rows if r.get(field) is not None and math.isfinite(float(r[field]))]
        if vals:
            arr = np.asarray(vals, dtype=np.float64)
            out[field] = {
                "n_reported": int(arr.size),
                "sum": float(np.sum(arr)),
                "mean": float(np.mean(arr)),
                "median": float(np.median(arr)),
                "min": float(np.min(arr)),
                "max": float(np.max(arr)),
            }
        else:
            out[field] = {"n_reported": 0}
    return out


# ---------------------------------------------------------------------------
# Full Analysis Orchestrator
# ---------------------------------------------------------------------------


def run_analysis(
    shards_dir: Path,
    output_dir: Path,
    *,
    workers: int = 4,
    expected_shards: int | None = None,
    eos_r0022_check: bool = False,
    eos_r0022_dir: Path = DEFAULT_EOS_R0022_BASE,
    stage15_gun_json: Path | None = None,
) -> dict[str, Any]:
    """Run complete MC24 6-curve x 2-direction Charge-ID analysis and write summary JSON."""
    data = load_all_shards(shards_dir, workers=workers, expected_shards=expected_shards)
    events = data["events"]
    streams = data["streams"]

    p_gen = events["p_gen_GeV"].astype(np.float64, copy=False)
    p_st1 = events["p_st1_GeV"].astype(np.float64, copy=False)
    q_true = events["q_true"].astype(np.int8, copy=False)
    ds_arr = events["dataset_id"].astype(np.int32, copy=False)

    # Precompute 15 momentum bin masks (shared identically across all 6 curves)
    n_bins = len(P_GEN_BIN_EDGES_GEV) - 1
    p_gen_bin_masks: list[tuple[str, float, float, np.ndarray]] = []
    p_st1_bin_masks: list[tuple[str, float, float, np.ndarray]] = []
    for i in range(n_bins):
        lo = P_GEN_BIN_EDGES_GEV[i]
        hi = P_GEN_BIN_EDGES_GEV[i + 1]
        bk = _bin_key(lo, hi)
        if i < n_bins - 1:
            mg = np.isfinite(p_gen) & (p_gen >= lo) & (p_gen < hi)
            ms = np.isfinite(p_st1) & (p_st1 >= lo) & (p_st1 < hi)
        else:
            mg = np.isfinite(p_gen) & (p_gen >= lo) & (p_gen <= hi)
            ms = np.isfinite(p_st1) & (p_st1 >= lo) & (p_st1 <= hi)
        p_gen_bin_masks.append((bk, lo, hi, mg))
        p_st1_bin_masks.append((bk, lo, hi, ms))

    supp_lo, supp_hi = SUPP_HIGH_P_BIN_GEV
    m_supp_3500_4400 = np.isfinite(p_gen) & (p_gen >= supp_lo) & (p_gen <= supp_hi)

    pooled_masks: dict[str, tuple[float, float, np.ndarray]] = {}
    for w_name, w_lo, w_hi in POOLED_WINDOWS_GEV:
        if math.isfinite(w_hi):
            mw = np.isfinite(p_gen) & (p_gen >= w_lo) & (p_gen < w_hi)
        else:
            mw = np.isfinite(p_gen) & (p_gen >= w_lo)
        pooled_masks[w_name] = (w_lo, w_hi, mw)

    # 1. All 6 curves x 2 directions x selection ladder
    curves_out: dict[str, Any] = {}
    cmh_out: dict[str, Any] = {}

    for direction in DIRECTIONS:
        dir_curves: dict[str, Any] = {}
        dir_cmh: dict[str, Any] = {}
        for curve_key in CURVE_ORDER:
            spec = CURVE_SPECS[curve_key]
            st = streams[(curve_key, direction)]
            sels_out: dict[str, Any] = {}

            for sel_name in SELECTION_ORDER:
                sel_m, q_r, p0, has_st0 = _selection_arrays(st, sel_name)
                by_pgen: list[dict[str, Any]] = []
                p_means: list[float] = []
                rates_seq: list[float | None] = []
                ci_lo_seq: list[float | None] = []
                ci_hi_seq: list[float | None] = []
                cmh_strata: list[tuple[int, int, int, int]] = []

                for bk, lo, hi, m_bin in p_gen_bin_masks:
                    rec = evaluate_stratum(
                        events, sel_m, q_r, p0, has_st0, m_bin, p_axis_arr=p_gen, p_lo=lo, p_hi=hi
                    )
                    rec["bin_key"] = bk
                    by_pgen.append(rec)
                    if rec["p_mean_GeV"] is not None:
                        p_means.append(float(rec["p_mean_GeV"]))
                        rates_seq.append(rec["rate"])
                        ci_lo_seq.append(rec["ci95_cp"][0])
                        ci_hi_seq.append(rec["ci95_cp"][1])
                    cmh_strata.append(
                        (
                            rec["mup"]["k_misid"],
                            rec["mup"]["denom"],
                            rec["mum"]["k_misid"],
                            rec["mum"]["denom"],
                        )
                    )

                pooled_out: dict[str, Any] = {}
                for w_name, (w_lo, w_hi, mw) in pooled_masks.items():
                    pooled_out[w_name] = evaluate_stratum(
                        events, sel_m, q_r, p0, has_st0, mw, p_axis_arr=p_gen, p_lo=w_lo, p_hi=w_hi
                    )

                supp_rec = evaluate_stratum(
                    events,
                    sel_m,
                    q_r,
                    p0,
                    has_st0,
                    m_supp_3500_4400,
                    p_axis_arr=p_gen,
                    p_lo=supp_lo,
                    p_hi=supp_hi,
                )
                supp_rec["bin_key"] = _bin_key(supp_lo, supp_hi)

                thresholds = compute_all_thresholds(
                    p_means,
                    rates_seq,
                    ci_lo_rates=ci_lo_seq,
                    ci_hi_rates=ci_hi_seq,
                )

                sel_payload: dict[str, Any] = {
                    "by_p_gen": by_pgen,
                    "supp_3500_4400": supp_rec,
                    "pooled": pooled_out,
                    "thresholds_GeV": thresholds,
                }

                # Local tracker-entry momentum p_st1_GeV cross-check for primary selection
                if sel_name == "prl2412_matched":
                    by_pst1: list[dict[str, Any]] = []
                    for bk, lo, hi, m_bin in p_st1_bin_masks:
                        r_st1 = evaluate_stratum(
                            events, sel_m, q_r, p0, has_st0, m_bin, p_axis_arr=p_st1, p_lo=lo, p_hi=hi
                        )
                        r_st1["bin_key"] = bk
                        by_pst1.append(r_st1)
                    sel_payload["by_p_st1"] = by_pst1
                    dir_cmh[curve_key] = compute_cmh_stratified_test(cmh_strata)

                sels_out[sel_name] = sel_payload

            dir_curves[curve_key] = {
                "curve_key": curve_key,
                "label": spec["label"],
                "build_id": int(spec["build_id"]),
                "build_name": spec["build_name"],
                "topology": spec["topology"],
                "direction": direction,
                "col_id": int(spec["col_by_dir"][direction]),
                "full4st_primary": bool(spec["full4st_primary"]),
                "selections": sels_out,
            }
        curves_out[direction] = dir_curves
        cmh_out[direction] = dir_cmh

    # 2. Exact same-event paired ratios & McNemar tests
    paired_out: dict[str, Any] = {}
    for direction in DIRECTIONS:
        dir_paired: dict[str, Any] = {}
        for sel_name in ("prl2412_matched", "prl2412_matched_3streq"):
            sel_paired: dict[str, Any] = {}
            for rkey, num_curve, den_curve, r_lbl in PAIRED_RATIO_SPECS:
                st_num = streams[(num_curve, direction)]
                st_den = streams[(den_curve, direction)]
                p_num_m, q_num, _, _ = _selection_arrays(st_num, sel_name)
                p_den_m, q_den, _, _ = _selection_arrays(st_den, sel_name)

                by_pgen_r: list[dict[str, Any]] = []
                for bk, lo, hi, m_bin in p_gen_bin_masks:
                    cell = compute_paired_ratio_cell(
                        q_true, p_gen, p_num_m, q_num, p_den_m, q_den, m_bin, p_lo=lo, p_hi=hi
                    )
                    cell["bin_key"] = bk
                    by_pgen_r.append(cell)

                pooled_r: dict[str, Any] = {}
                for w_name, (w_lo, w_hi, mw) in pooled_masks.items():
                    pooled_r[w_name] = compute_paired_ratio_cell(
                        q_true, p_gen, p_num_m, q_num, p_den_m, q_den, mw, p_lo=w_lo, p_hi=w_hi
                    )

                sel_paired[rkey] = {
                    "ratio_key": rkey,
                    "label": r_lbl,
                    "num_curve": num_curve,
                    "den_curve": den_curve,
                    "selection": sel_name,
                    "direction": direction,
                    "by_p_gen": by_pgen_r,
                    "pooled": pooled_r,
                }
            dir_paired[sel_name] = sel_paired
        paired_out[direction] = dir_paired

    # 3. Root-cause diagnostics
    polar_scan = compute_polar_angle_scan(events, streams, sel_name="prl2412_matched")
    shower_outer_sec = compute_shower_outer_and_secondary_diagnostics(events, streams)
    eos_closure = (
        run_eos_r0022_closure_check(events, streams, eos_r0022_dir)
        if eos_r0022_check
        else {"enabled": False}
    )
    stage15_bench = load_stage15_gun_benchmark(stage15_gun_json)
    telemetry_agg = aggregate_htcondor_telemetry(data["telemetry_rows"])

    # Dataset composition metadata
    n_100047 = int(np.sum(ds_arr == 100047))
    n_100048 = int(np.sum(ds_arr == 100048))
    n_fiducial = int(np.sum(events["truth_is_fiducial"].astype(np.int8) > 0))

    summary_payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "metadata": {
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "hostname": socket.gethostname(),
            "shards_dir": str(shards_dir),
            "output_dir": str(output_dir),
            "n_shards": int(data["n_shards"]),
            "expected_shards": int(expected_shards) if expected_shards is not None else None,
            "n_events_total": int(data["n_events"]),
            "n_tracks_raw_total": int(data["n_tracks_raw"]),
            "n_events_100047_mum": n_100047,
            "n_events_100048_mup": n_100048,
            "n_events_truth_fiducial": n_fiducial,
            "frame": "FASER Physical Frame F (truth & NtupleDumper outputs)",
            "units": {"momentum": "GeV", "position": "mm", "angle": "mrad (scans) / rad (branches)"},
            "p_gen_bin_edges_GeV": list(P_GEN_BIN_EDGES_GEV),
            "supp_high_p_bin_GeV": list(SUPP_HIGH_P_BIN_GEV),
            "theta_scan_edges_mrad": list(THETA_MRAD_EDGES),
        },
        "integrity": {
            "n_duplicate_event_keys": int(data["n_duplicate_event_keys"]),
            "n_summary_mismatches": int(data["n_summary_mismatches"]),
            "integrity_ok": (
                int(data["n_duplicate_event_keys"]) == 0 and int(data["n_summary_mismatches"]) == 0
            ),
        },
        "curves": curves_out,
        "paired_ratios": paired_out,
        "diagnostics": {
            "polar_angle_singularity": polar_scan,
            "cmh_charge_symmetry": cmh_out,
            "shower_outer_secondary": shower_outer_sec,
            "eos_r0022_closure": eos_closure,
        },
        "stage15_gun_benchmark": stage15_bench,
        "htcondor_telemetry": telemetry_agg,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    out_json = output_dir / "mc24_charge_id_summary.json"
    atomic_write_strict_json(out_json, summary_payload)
    return summary_payload


def _build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Official GitLab master + Stage 15 4-Config MC24 Muon Charge-ID Analyzer"
    )
    p.add_argument(
        "--shards-dir",
        type=Path,
        required=True,
        help="Directory containing MC24 shard subdirectories (each with compact.root + summary.json).",
    )
    p.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Output directory where mc24_charge_id_summary.json will be written.",
    )
    p.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Number of spawn worker processes for parallel shard ingestion (default: 4).",
    )
    p.add_argument(
        "--expected-shards",
        type=int,
        default=None,
        help="Assert exact number of shard directories ingested (e.g. 100 for prod, 2 for canary).",
    )
    p.add_argument(
        "--eos-r0022-check",
        action="store_true",
        help="Run direct event-by-event closure check of master_3st (f00) vs EOS s0013-r0022.",
    )
    p.add_argument(
        "--eos-r0022-dir",
        type=Path,
        default=DEFAULT_EOS_R0022_BASE,
        help=f"Base directory for EOS s0013-r0022 files (default: {DEFAULT_EOS_R0022_BASE}).",
    )
    p.add_argument(
        "--stage15-gun-json",
        type=Path,
        default=None,
        help="Path to Stage 15 mono-gun charge_misid_summary.json for CRLB & Fig 2(c) overlay.",
    )
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    summary = run_analysis(
        shards_dir=args.shards_dir,
        output_dir=args.output_dir,
        workers=args.workers,
        expected_shards=args.expected_shards,
        eos_r0022_check=bool(args.eos_r0022_check),
        eos_r0022_dir=args.eos_r0022_dir,
        stage15_gun_json=args.stage15_gun_json,
    )
    meta = summary["metadata"]
    bwd_m3 = summary["curves"]["bwd"]["master_3st"]["selections"]["prl2412_matched"]["pooled"]["ge_1000_GeV"]
    bwd_r3 = summary["curves"]["bwd"]["s15_rot_3st"]["selections"]["prl2412_matched"]["pooled"]["ge_1000_GeV"]
    bwd_r4 = summary["curves"]["bwd"]["s15_rot_4st"]["selections"]["prl2412_matched"]["pooled"]["ge_1000_GeV"]

    def _fmt(r: Mapping[str, Any]) -> str:
        if r["rate"] is None:
            return "n/a"
        return f"{100.0 * r['rate']:.3f}% ({r['k_misid']}/{r['denom']})"

    print(
        f"[stage15_mc24_charge_id] OK: {meta['n_shards']} shards, {meta['n_events_total']:,} events, "
        f"0 duplicates, 0 mismatches | >=1 TeV PRL2412 Bwd: "
        f"Master3ST={_fmt(bwd_m3)}, S15Rot3ST={_fmt(bwd_r3)}, S15Rot4ST={_fmt(bwd_r4)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
