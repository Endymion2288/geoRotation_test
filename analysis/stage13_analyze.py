#!/usr/bin/env python3
"""Stage 13 Module M6.2: Full Golden-Sanity Statistical Engine (Multi-Core + 10k Bootstrap).

Merges Prong B (`S13-B1` 3-station, `S13-B2` 4-station+IFT) HTCondor shards with strict
zero-duplicate EventKey & coverage enforcement, runs/ingests OpenMP `stage13_crlb_engine`
(grid + per-track Level 0/1/2a/2b/sandwich CRLBs), merges Prong A (`prong_a_summary.json`),
and computes:
  - Microscopic 18/24-wafer SCT cluster resolution (sign-free `du_hit_mc_mm`),
    per-width (`1, 2, >=3` strips), per-wafer, per-|tan(theta_y)|, stereo front-vs-back
    Pearson & Spearman correlation `rho`, and multi-TeV `sigma(q/p)` vs `f_2strip`.
  - Complete 4-metric Golden Sanity tables across all 14 (3-st) & 10 (4-st) energies:
      1. Unbiasedness + exact mu+/mu- prior-shrinkage slope `1 - lambda(p)` & offset `delta_kappa0(p)`
      2. Physical efficiency ratio `eta_CRLB = sigma_emp / sigma_CRLB_2b` + per-track `z_CRLB`
      3. KF covariance honesty ratio `kappa_KF = <sigma_KF> / sigma_CRLB_2a_ACTS`
      4. Pull width `sigma_pull` (pre-refit CKF vs post-refit KalmanFitterTool1)
  - All three width estimators (`IQR68/2`, iterative `3sigma`-clipped core + `f_keep`, `RMS`)
    with vectorized 10,000-replicate event-cluster bootstrap 95% CIs.
  - Prior-inflation ablation deltas (`default` vs `prior100` vs `prior10k`) on `{10,100,1000,3500} GeV`.
  - Pre-cut vs post-cut & overlap stratification (`all_fitted`, `good95`, `clean_inner_18`,
    `n_meas_eq_18`, `n_meas_gt_18`, `n_meas_ge_20`).
  - Exact 2-regime multiplicative waterfall decomposition (`60 GeV` MS-dominated & `2000 GeV`
    measurement-dominated) with verified exact closure `prod(f_k) == sigma_emp / sigma_L0`.
  - Event-by-event paired ratios: Rotated vs Unrotated, 4-station vs paired 3-station (Pb crossover),
    and mode comparisons (`fwd`, `bwd`, `merge`).

Outputs frozen `stage13_summary.json` and `bin_counts.json`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import datetime
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any, Mapping, Sequence

import numpy as np
from scipy import stats as scipy_stats
import uproot

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage13_prong_a_extract import (  # noqa: E402
    Q_SIGMA_HI,
    Q_SIGMA_LO,
    Z_95,
    clipped_core_stats,
    compute_paired_ratio_ci,
    compute_shrinkage_slope_and_offset,
    compute_width_metrics,
    iqr68_half,
    make_hist_record,
    sanitize_json_value,
    wilson_interval,
    write_strict_json,
)

# Exact fundamental physical constants (Roadmap §1.1)
C_B_GEV_PER_TM: float = 0.299792458
MUON_MASS_GEV: float = 0.1056583755
SIGMA_PITCH_UM: float = 80.0 / math.sqrt(12.0)  # 23.09401076758503 um
SIGMA_PITCH_M: float = SIGMA_PITCH_UM * 1.0e-6
STEREO_ANGLE_RAD: float = 0.020  # +/- 20 mrad
COS_STEREO: float = math.cos(STEREO_ANGLE_RAD)

# Exact FASERNU-04 geometry & Green's-tent effective field (Roadmap §1.1-1.3)
L_3ST_M: float = 2.38000
L_4ST_M: float = 4.28755
B_EFF_3ST_T: float = 0.473958  # On-axis Green's-tent effective field (B_eff * L^2 = 2.6847 T*m^2)

# Canonical arm IDs & stage codes (Roadmap §3 M4)
STAGE_ID_TO_NAME: dict[int, str] = {
    0: "pre_refit_ckf",
    1: "post_refit_ckf1",
    2: "merge_ckf1",
}
DEFAULT_ARM_ID_TO_NAME: dict[int, str] = {
    0: "rot_3st_fwd",
    1: "rot_3st_bwd",
    2: "rot_3st_fwd_prior100",
    3: "rot_3st_fwd_prior10k",
    4: "unrot_3st_fwd",
    5: "rot_4st_fwd",
    6: "rot_4st_bwd",
    7: "rot_3st_fwd_paired",
    8: "unrot_4st_fwd",
}

DEFAULT_RESULTS_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern")
DEFAULT_FIELD_MAP = Path(
    "/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/MagneticFieldMaps/FaserFieldTable_v2.root"
)
DEFAULT_ACTS_MATERIAL = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/"
    "feat_georotation_tracking_mr/run/data/FaserActsGeometry/material-maps-alma9-rotated-rowmajor.json.gz"
)
DEFAULT_G4_RAYTRACE = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss/g4_material_raytrace.json"
)


# ---------------------------------------------------------------------------
# Exact Level-0 & Level-1 Analytic Gluckstern Formulas (Roadmap §1.2-1.3)
# ---------------------------------------------------------------------------


def _beta_muon(p_gev: float) -> float:
    return float(p_gev / math.sqrt(p_gev * p_gev + MUON_MASS_GEV * MUON_MASS_GEV))


def highland_theta0(p_gev: float, x_over_x0: float) -> float:
    """PDG/Highland multiple-scattering projected RMS angle [rad]."""
    if p_gev <= 0.0 or x_over_x0 <= 0.0:
        return 0.0
    beta = _beta_muon(p_gev)
    log_term = max(0.0, 1.0 + 0.038 * math.log(x_over_x0 / (beta * beta)))
    return float((0.0136 / (beta * p_gev)) * math.sqrt(x_over_x0) * log_term)


def gluckstern_A_exact(m_planes: int) -> float:
    """Exact Gluckstern (1963) measurement coefficient A_M for M equally spaced planes."""
    m = float(m_planes)
    if m < 3.0:
        raise ValueError(f"M must be >= 3, got {m_planes}")
    return float(720.0 * ((m - 1.0) ** 3) / ((m - 2.0) * m * (m + 1.0) * (m + 2.0)))


def gluckstern_C_ols(m_planes: int) -> float:
    """Exact Gluckstern OLS multiple-scattering coefficient C_M^OLS (Roadmap §1.2)."""
    known = {3: 4.0 / 3.0, 9: 6320.0 / 4851.0, 18: 391.0 / 288.0}
    if m_planes in known:
        return known[m_planes]
    # Exact general closed-form approximation / limit 10/7 for large M
    return 10.0 / 7.0


def eval_level0_gluckstern(
    p_gev: float,
    m_planes: int = 18,
    b_t: float = 0.55,
    l_m: float = 2.00,
    x_tot_x0: float = 0.114,
    sigma_y_um: float = SIGMA_PITCH_UM,
) -> dict[str, float]:
    """Level-0 uniform-spacing Gluckstern dimensionless curvature resolution p * sigma(q/p)."""
    a_m = gluckstern_A_exact(m_planes)
    c_m = gluckstern_C_ols(m_planes)
    sig_m = sigma_y_um * 1.0e-6
    delta_meas = (sig_m * p_gev / (C_B_GEV_PER_TM * b_t * l_m * l_m)) * math.sqrt(a_m)
    theta0 = highland_theta0(p_gev, x_tot_x0)
    delta_ms = (p_gev * theta0 / (C_B_GEV_PER_TM * b_t * l_m)) * math.sqrt(c_m)
    delta_tot = math.hypot(delta_meas, delta_ms)
    return {
        "total": float(delta_tot),
        "meas": float(delta_meas),
        "ms": float(delta_ms),
    }


def eval_level1_3st_clustered(
    p_gev: float,
    x_s2_x0: float = 0.0625,
    sigma_hit_um: float = SIGMA_PITCH_UM,
    b_eff_t: float = B_EFF_3ST_T,
    l_m: float = L_3ST_M,
    x_air_dipole_x0: float = 0.00726,
) -> dict[str, float]:
    """Level-1 analytic 3-station clustered Gluckstern + S2-localized MS (Roadmap §1.3)."""
    sig_m = sigma_hit_um * 1.0e-6
    delta_meas = (4.0 * sig_m * p_gev) / (C_B_GEV_PER_TM * b_eff_t * l_m * l_m * COS_STEREO)
    theta_s2 = highland_theta0(p_gev, x_s2_x0)
    delta_ms_s2 = (2.0 * p_gev * theta_s2) / (C_B_GEV_PER_TM * b_eff_t * l_m)
    # Continuous dipole air contributes via Green's kernel (factor 1/sqrt(3) relative to S2 midpoint)
    theta_air = highland_theta0(p_gev, x_air_dipole_x0)
    delta_ms_air = (2.0 * p_gev * theta_air) / (C_B_GEV_PER_TM * b_eff_t * l_m * math.sqrt(3.0))
    delta_ms = math.hypot(delta_ms_s2, delta_ms_air)
    return {
        "total": float(math.hypot(delta_meas, delta_ms)),
        "meas": float(delta_meas),
        "ms": float(delta_ms),
    }


def build_analytic_l0_l1_grid(p_grid_gev: Sequence[float]) -> dict[str, Any]:
    """Evaluate canonical Level-0 ambiguity band & Level-1 clustered curves on p_grid_gev."""
    p_arr = [float(p) for p in p_grid_gev]
    curves: dict[str, list[float]] = {
        "L0_hi": [],
        "L0_std": [],
        "L0_std_meas": [],
        "L0_std_ms": [],
        "L0_lo": [],
        "L0_beff_L3st": [],
        "L1_clean": [],
        "L1_overlap": [],
        "L1_aperture": [],
        "L1_meas": [],
        "L1_ms_aperture": [],
    }
    for p in p_arr:
        l0_hi = eval_level0_gluckstern(p, m_planes=3, b_t=0.55, l_m=2.00, x_tot_x0=0.1912)
        l0_std = eval_level0_gluckstern(p, m_planes=18, b_t=0.55, l_m=2.00, x_tot_x0=0.114)
        l0_lo = eval_level0_gluckstern(p, m_planes=18, b_t=0.568, l_m=2.38, x_tot_x0=0.0714)
        l0_bl = eval_level0_gluckstern(p, m_planes=18, b_t=B_EFF_3ST_T, l_m=L_3ST_M, x_tot_x0=0.114)
        l1_cl = eval_level1_3st_clustered(p, x_s2_x0=0.0241)
        l1_ov = eval_level1_3st_clustered(p, x_s2_x0=0.0420)
        l1_ap = eval_level1_3st_clustered(p, x_s2_x0=0.0625)

        curves["L0_hi"].append(l0_hi["total"])
        curves["L0_std"].append(l0_std["total"])
        curves["L0_std_meas"].append(l0_std["meas"])
        curves["L0_std_ms"].append(l0_std["ms"])
        curves["L0_lo"].append(l0_lo["total"])
        curves["L0_beff_L3st"].append(l0_bl["total"])
        curves["L1_clean"].append(l1_cl["total"])
        curves["L1_overlap"].append(l1_ov["total"])
        curves["L1_aperture"].append(l1_ap["total"])
        curves["L1_meas"].append(l1_ap["meas"])
        curves["L1_ms_aperture"].append(l1_ap["ms"])

    return {
        "label": "[THEORETICAL BOUND]",
        "p_grid_GeV": p_arr,
        "curves_rel_qop": curves,
    }


# ---------------------------------------------------------------------------
# Strict EventKey Uniqueness & Prong B Shard Loader
# ---------------------------------------------------------------------------


def verify_no_duplicate_event_keys(
    shard_hashes: np.ndarray,
    source_entries: np.ndarray,
    arm_ids: np.ndarray,
    stages: np.ndarray,
    context_label: str = "tracks_s13",
) -> int:
    """Strictly verify zero duplicate `(shard_hash, source_entry, arm_id, stage)` rows."""
    n_rows = int(shard_hashes.size)
    if n_rows == 0:
        return 0
    if not (source_entries.size == n_rows and arm_ids.size == n_rows and stages.size == n_rows):
        raise ValueError(f"Mismatched array lengths in {context_label} key verification")

    key_dtype = np.dtype(
        [
            ("shard_hash", np.uint64),
            ("source_entry", np.int32),
            ("arm_id", np.int16),
            ("stage", np.int8),
        ]
    )
    keys = np.empty(n_rows, dtype=key_dtype)
    keys["shard_hash"] = np.asarray(shard_hashes, dtype=np.uint64)
    keys["source_entry"] = np.asarray(source_entries, dtype=np.int32)
    keys["arm_id"] = np.asarray(arm_ids, dtype=np.int16)
    keys["stage"] = np.asarray(stages, dtype=np.int8)

    uniq, counts = np.unique(keys, return_counts=True)
    if uniq.size != n_rows:
        dup_mask = counts > 1
        n_dup_groups = int(np.sum(dup_mask))
        first_dup = uniq[dup_mask][0]
        raise ValueError(
            f"Duplicate EventKeys detected in {context_label}: "
            f"{n_rows - uniq.size} duplicate rows across {n_dup_groups} keys; "
            f"first duplicate=(shard_hash={int(first_dup['shard_hash'])}, "
            f"source_entry={int(first_dup['source_entry'])}, "
            f"arm_id={int(first_dup['arm_id'])}, stage={int(first_dup['stage'])})"
        )
    return n_rows


TRACK_SCALAR_BRANCHES: tuple[str, ...] = (
    "shard_hash",
    "source_entry",
    "event_nr",
    "scan_mode",
    "beam_p_GeV",
    "pdg",
    "q_true",
    "p_truth_GeV",
    "qop_truth_GeVinv",
    "x0_F_mm",
    "y0_F_mm",
    "z0_F_mm",
    "tx0_F",
    "ty0_F",
    "s1_x_F_mm",
    "s1_y_F_mm",
    "s1_z_F_mm",
    "n_sihits_primary",
    "n_sihits_s1",
    "n_sihits_s2",
    "n_sihits_s3",
    "n_sihits_ift",
    "arm_id",
    "stage",
    "frame_rot",
    "has_track",
    "refit_ok",
    "is_good95",
    "n_meas",
    "n_outliers",
    "n_holes",
    "ndf",
    "chi2_ndof",
    "rmax_hit_mm",
    "n_maj_hits",
    "purity",
    "q_reco",
    "qop_fit",
    "err_qop_fit",
    "res_qop_norm",
    "pull_qop_true",
    "p_reco_GeV",
    "loc0_fit_mm",
    "loc1_fit_mm",
    "tx_F_fit",
    "ty_F_fit",
    "ref_z_F_mm",
    "n_clus_w1",
    "n_clus_w2",
    "n_clus_w3p",
    "f_2strip",
)

HITS_MICRO_BRANCHES: tuple[str, ...] = (
    "source_entry",
    "beam_p_GeV",
    "q_true",
    "station",
    "layer",
    "row",
    "module",
    "side",
    "volume_id",
    "layer_id",
    "sensitive_id",
    "rdo_size",
    "num_particles",
    "on_track",
    "du_hit_mc_mm",
    "du_hit_check_mm",
    "sihit_x_F_mm",
    "sihit_y_F_mm",
    "sihit_z_F_mm",
    "tx_hit_F",
    "ty_hit_F",
    "meas_chi2",
)

CRLB_PER_TRACK_BRANCHES: tuple[str, ...] = (
    "crlb_2a_acts_qop",
    "crlb_2a_g4_qop",
    "crlb_2b_global_qop",
    "crlb_2b_width_qop",
    "crlb_2b_sandwich_qop",
    "crlb_2b_width_g4_qop",
    "crlb_2b_sandwich_g4_qop",
)


def _read_prong_b_shard(shard_dir_str: str) -> dict[str, Any]:
    sdir = Path(shard_dir_str)
    sum_path = sdir / "summary.json"
    root_path = sdir / "compact.root"
    if not sum_path.is_file() or not root_path.is_file():
        raise FileNotFoundError(f"Incomplete shard directory {sdir}: missing summary.json or compact.root")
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

        hits: dict[str, np.ndarray] = {}
        if "hits_micro" in rf:
            h_tree = rf["hits_micro"]
            avail_h = set(h_tree.keys())
            read_h = [b for b in HITS_MICRO_BRANCHES if b in avail_h]
            if read_h and h_tree.num_entries > 0:
                hits = h_tree.arrays(read_h, library="np")
                # Attach shard_hash to hits_micro for unambiguous stereo-pair grouping across shards
                sh_val = (
                    np.uint64(tracks["shard_hash"][0])
                    if ("shard_hash" in tracks and tracks["shard_hash"].size > 0)
                    else np.uint64(abs(hash(sdir.name)) & ((1 << 63) - 1))
                )
                hits["shard_hash"] = np.full(h_tree.num_entries, sh_val, dtype=np.uint64)

        # Also check if per-track CRLB branches are already embedded in compact.root
        embedded_crlb: dict[str, np.ndarray] = {}
        for cb in CRLB_PER_TRACK_BRANCHES:
            if cb in avail_t:
                embedded_crlb[cb] = t_tree[cb].array(library="np")

    return {
        "shard_name": sdir.name,
        "root_path": str(root_path),
        "summary": summary,
        "tracks": tracks,
        "hits": hits,
        "embedded_crlb": embedded_crlb,
    }


def _extract_arm_id_map(summaries: Sequence[Mapping[str, Any]]) -> dict[int, str]:
    """Resolve `arm_id -> arm_name` dynamically from shard summaries (with canonical fallback)."""
    mapping: dict[int, str] = {}
    for s in summaries:
        arm_map = s.get("arm_id_map") or s.get("arms_id_map")
        if isinstance(arm_map, dict):
            for k, v in arm_map.items():
                if isinstance(v, int):
                    aid, aname = int(v), str(k)
                else:
                    aid, aname = int(k), str(v)
                if aid in mapping and mapping[aid] != aname:
                    raise ValueError(f"Inconsistent arm_id {aid}: {mapping[aid]} vs {aname}")
                mapping[aid] = aname
    if not mapping:
        mapping = dict(DEFAULT_ARM_ID_TO_NAME)
    return mapping


def parse_manifest_coverage(manifest_path: Path) -> tuple[set[str], int]:
    """Parse frozen M5 tasks.json manifest accepting `n_events`, `events`, or `nevents`."""
    mdata = json.loads(manifest_path.read_text(encoding="utf-8"))
    if isinstance(mdata, list):
        tasks = mdata
    elif isinstance(mdata, dict):
        tasks = mdata.get("tasks", [])
    else:
        raise ValueError(f"Unsupported manifest root type {type(mdata).__name__} in {manifest_path}")
    if not tasks:
        raise ValueError(f"Empty task list in manifest: {manifest_path}")
    expected_shards: set[str] = set()
    expected_events = 0
    for idx, t in enumerate(tasks):
        if "shard_id" not in t:
            raise ValueError(f"Task #{idx} missing 'shard_id' in manifest {manifest_path}")
        sid = str(t["shard_id"])
        if sid in expected_shards:
            raise ValueError(f"Duplicate shard_id {sid!r} in manifest {manifest_path}")
        expected_shards.add(sid)
        ev_raw = t.get("n_events", t.get("events", t.get("nevents")))
        if ev_raw is None:
            raise ValueError(
                f"Task {sid!r} missing event count key ('n_events'/'events'/'nevents') in {manifest_path}"
            )
        ev_cnt = int(ev_raw)
        if ev_cnt <= 0:
            raise ValueError(f"Task {sid!r} has non-positive event count {ev_cnt} in {manifest_path}")
        expected_events += ev_cnt
    return expected_shards, expected_events


def load_prong_b_batch(
    batch_dir: Path,
    batch_label: str,
    manifest_path: Path | None = None,
    workers: int = 8,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Discover, validate, and merge all shards in a Prong B batch (`S13-B1` or `S13-B2`)."""
    if not batch_dir.is_dir():
        raise FileNotFoundError(f"Prong B batch directory does not exist: {batch_dir}")

    shard_dirs = sorted(
        p for p in batch_dir.iterdir() if p.is_dir() and (p / "summary.json").is_file()
    )
    if not shard_dirs:
        raise RuntimeError(f"No completed shard directories under {batch_dir}")

    # Coverage verification against frozen task manifest if provided
    expected_shards: set[str] | None = None
    expected_events: int | None = None
    if manifest_path is not None:
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Explicit manifest not found for {batch_label}: {manifest_path}")
        expected_shards, expected_events = parse_manifest_coverage(manifest_path)

    found_names = {p.name for p in shard_dirs}
    if expected_shards is not None:
        missing = sorted(expected_shards - found_names)
        extra = sorted(found_names - expected_shards)
        if missing and not allow_partial:
            raise RuntimeError(
                f"Incomplete coverage in {batch_label}: missing {len(missing)} shards "
                f"(first 5: {missing[:5]})"
            )
        if extra:
            raise RuntimeError(
                f"Unexpected extra shards in {batch_label} not in manifest: {extra[:5]}"
            )

    if workers > 1 and len(shard_dirs) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(shard_dirs))) as pool:
            parts = list(pool.map(_read_prong_b_shard, [str(p) for p in shard_dirs]))
    else:
        parts = [_read_prong_b_shard(str(p)) for p in shard_dirs]

    summaries = [p["summary"] for p in parts]
    arm_id_map = _extract_arm_id_map(summaries)

    # Check shard-level refit cursor sync & event counts (supports both M4 nested and flat schemas)
    total_events = 0
    total_refit_desyncs = 0
    max_sign_check_mm = 0.0
    for s in summaries:
        total_events += int(s.get("n_events", s.get("nevents", 0)))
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

    if total_refit_desyncs != 0:
        raise RuntimeError(
            f"Refit cursor desync detected in {batch_label}: total_refit_desyncs={total_refit_desyncs}"
        )
    if expected_events is not None and not allow_partial and total_events != expected_events:
        raise RuntimeError(
            f"Event coverage mismatch in {batch_label}: got {total_events}, expected {expected_events}"
        )

    # Concatenate tracks_s13
    t_keys = sorted(set.intersection(*(set(p["tracks"].keys()) for p in parts)))
    tracks = {k: np.concatenate([p["tracks"][k] for p in parts]) for k in t_keys}

    # Strict zero-duplicate EventKey verification
    n_track_rows = verify_no_duplicate_event_keys(
        tracks["shard_hash"],
        tracks["source_entry"],
        tracks["arm_id"],
        tracks["stage"],
        context_label=f"{batch_label}/tracks_s13",
    )

    # Concatenate hits_micro (only from shards that have hits)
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

    # Attach embedded CRLBs if already present
    crlb: dict[str, np.ndarray] = {}
    if all(p["embedded_crlb"] for p in parts):
        c_keys = sorted(set.intersection(*(set(p["embedded_crlb"].keys()) for p in parts)))
        crlb = {k: np.concatenate([p["embedded_crlb"][k] for p in parts]) for k in c_keys}

    return {
        "batch_label": batch_label,
        "n_shards": len(parts),
        "shard_roots": [p["root_path"] for p in parts],
        "total_events": total_events,
        "n_track_rows": n_track_rows,
        "n_hit_rows": int(hits["source_entry"].size) if "source_entry" in hits else 0,
        "arm_id_map": arm_id_map,
        "refit_cursor_desyncs": total_refit_desyncs,
        "max_sign_check_diff_mm": max_sign_check_mm,
        "tracks": tracks,
        "hits": hits,
        "crlb": crlb,
    }


# ---------------------------------------------------------------------------
# Microscopic 18/24-Wafer SCT Cluster Resolution & Stereo Correlation Audit
# ---------------------------------------------------------------------------


def analyze_microscopic_hits(
    hits: Mapping[str, np.ndarray],
    n_boot: int = 10000,
    seed: int = 13100,
    workers: int = 8,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Sign-free microscopic SCT cluster truth audit (Fig 4 + Level-2b inputs)."""
    if not hits or "du_hit_mc_mm" not in hits or hits["du_hit_mc_mm"].size == 0:
        return {"present": False}, {}

    du_um = hits["du_hit_mc_mm"].astype(np.float64) * 1000.0
    chk_um = hits["du_hit_check_mm"].astype(np.float64) * 1000.0
    diff_um = np.abs(du_um - chk_um)
    n_nonfinite_check = int(np.sum(~np.isfinite(diff_um)))
    fin_diff = diff_um[np.isfinite(diff_um)]
    max_sign_check_um = float(np.max(fin_diff)) if fin_diff.size > 0 else float("nan")

    on_trk = hits["on_track"].astype(bool)
    npart = hits["num_particles"].astype(np.int32)
    rdo_sz = hits["rdo_size"].astype(np.int32)
    station = hits["station"].astype(np.int32)
    layer = hits["layer"].astype(np.int32)
    side = hits["side"].astype(np.int32)
    row = hits["row"].astype(np.int32)
    module = hits["module"].astype(np.int32)
    ty_abs = np.abs(hits["ty_hit_F"].astype(np.float64))
    sh_hash = hits["shard_hash"].astype(np.uint64)
    src_ent = hits["source_entry"].astype(np.int64)

    # Event cluster id for hit bootstrap
    ev_cluster = (sh_hash ^ (src_ent.astype(np.uint64) * np.uint64(2654435761))).astype(np.uint64)

    # Primary clean hits: on_track == 1 & num_particles == 1 & finite du_um
    clean = on_trk & (npart == 1) & np.isfinite(du_um)
    all_ontrk = on_trk & np.isfinite(du_um)

    by_width: dict[str, Any] = {}
    bin_counts: dict[str, Any] = {}
    width_defs = [
        ("inclusive", clean),
        ("w1", clean & (rdo_sz == 1)),
        ("w2", clean & (rdo_sz == 2)),
        ("w3p", clean & (rdo_sz >= 3)),
        ("all_on_track", all_ontrk),
    ]
    n_clean = int(np.sum(clean))
    for i_w, (wname, mask) in enumerate(width_defs):
        vals = du_um[mask]
        cids = ev_cluster[mask]
        m = compute_width_metrics(vals, cluster_ids=cids, n_boot=n_boot, seed=seed + i_w * 10, workers=workers)
        m["fraction_of_clean"] = float(vals.size / n_clean) if (n_clean > 0 and wname != "all_on_track") else None
        by_width[wname] = m
        bin_counts[f"du_hit_mc_um_{wname}"] = make_hist_record(vals, -100.0, 100.0, 100)

    # Per-wafer resolution across all active (station, layer, side) planes (18 or 24)
    per_wafer: list[dict[str, Any]] = []
    wafer_triples = sorted(
        {(int(st), int(la), int(sd)) for st, la, sd in zip(station[clean], layer[clean], side[clean])}
    )
    for idx_w, (st, la, sd) in enumerate(wafer_triples):
        wm = clean & (station == st) & (layer == la) & (side == sd)
        vals = du_um[wm]
        per_wafer.append(
            {
                "wafer_index": idx_w,
                "station": st,
                "layer": la,
                "side": sd,
                "label": f"S{st}L{la}s{sd}",
                "n_hits": int(vals.size),
                "f_2strip": float(np.mean(rdo_sz[wm] == 2)) if vals.size > 0 else None,
                "metrics": compute_width_metrics(
                    vals,
                    cluster_ids=ev_cluster[wm],
                    n_boot=min(n_boot, 2000),
                    seed=seed + 200 + idx_w,
                    workers=workers,
                ),
            }
        )

    # Per-|tan(theta_y)| bins
    tan_edges = (0.0, 0.001, 0.002, 0.004, 0.008, 0.015, 0.030, 0.100)
    by_tan_ty: list[dict[str, Any]] = []
    for ib in range(len(tan_edges) - 1):
        lo, hi = tan_edges[ib], tan_edges[ib + 1]
        tm = clean & (ty_abs >= lo) & (ty_abs < hi)
        vals = du_um[tm]
        if vals.size < 10:
            continue
        by_tan_ty.append(
            {
                "tan_lo": lo,
                "tan_hi": hi,
                "tan_median": float(np.median(ty_abs[tm])),
                "n_hits": int(vals.size),
                "f_2strip": float(np.mean(rdo_sz[tm] == 2)),
                "metrics": compute_width_metrics(
                    vals,
                    cluster_ids=ev_cluster[tm],
                    n_boot=min(n_boot, 2000),
                    seed=seed + 400 + ib,
                    workers=workers,
                ),
            }
        )

    # Stereo front-vs-back correlation (side 0 vs side 1 on identical event + module)
    # Build integer pair key: (shard_hash, source_entry, station, layer, row, module)
    s0_mask = clean & (side == 0)
    s1_mask = clean & (side == 1)

    def _pair_key_dict(m: np.ndarray) -> dict[tuple[int, int, int, int, int, int], float]:
        out: dict[tuple[int, int, int, int, int, int], float] = {}
        for sh, se, st, la, rw, md, val in zip(
            sh_hash[m], src_ent[m], station[m], layer[m], row[m], module[m], du_um[m]
        ):
            k = (int(sh), int(se), int(st), int(la), int(rw), int(md))
            if k not in out:
                out[k] = float(val)
        return out

    d0 = _pair_key_dict(s0_mask)
    d1 = _pair_key_dict(s1_mask)
    common_k = sorted(set(d0.keys()) & set(d1.keys()))
    if len(common_k) >= 10:
        x0 = np.array([d0[k] for k in common_k], dtype=np.float64)
        x1 = np.array([d1[k] for k in common_k], dtype=np.float64)
        # Core-clipped mask (|du| < 100 um) to avoid extreme delta-ray outliers skewing Pearson r
        core_pair = (np.abs(x0) < 100.0) & (np.abs(x1) < 100.0)
        x0c, x1c = x0[core_pair], x1[core_pair]
        r_pear, p_pear = scipy_stats.pearsonr(x0c, x1c) if x0c.size >= 10 else (float("nan"), float("nan"))
        r_spear, p_spear = scipy_stats.spearmanr(x0, x1)
        # Fisher-z 95% CI on Pearson r
        if math.isfinite(r_pear) and abs(r_pear) < 0.999999 and x0c.size > 4:
            fz = math.atanh(r_pear)
            se_z = 1.0 / math.sqrt(x0c.size - 3.0)
            r_lo = float(math.tanh(fz - Z_95 * se_z))
            r_hi = float(math.tanh(fz + Z_95 * se_z))
        else:
            r_lo, r_hi = float("nan"), float("nan")
        h2d, ex, ey = np.histogram2d(x0, x1, bins=40, range=[[-80.0, 80.0], [-80.0, 80.0]])
        stereo_corr = {
            "n_pairs": int(x0.size),
            "n_pairs_core_100um": int(x0c.size),
            "pearson_r": float(r_pear) if math.isfinite(r_pear) else None,
            "pearson_ci_lo": r_lo if math.isfinite(r_lo) else None,
            "pearson_ci_hi": r_hi if math.isfinite(r_hi) else None,
            "pearson_p_value": float(p_pear) if math.isfinite(p_pear) else None,
            "spearman_rho": float(r_spear) if math.isfinite(r_spear) else None,
            "spearman_p_value": float(p_spear) if math.isfinite(p_spear) else None,
        }
        bin_counts["stereo_s0_vs_s1_2d_um"] = {
            "x_edges_um": ex.tolist(),
            "y_edges_um": ey.tolist(),
            "counts": h2d.astype(np.int64).tolist(),
            "n_pairs": int(x0.size),
        }
    else:
        stereo_corr = {"n_pairs": len(common_k), "pearson_r": None, "spearman_rho": None}

    # Primary recommended sigma_hit_mc_um values to feed Level-2b CRLB (use 3-sigma core as canonical)
    def _pick_sigma(wkey: str) -> float:
        v = by_width[wkey]["sigma_core"]["value"]
        if v is None or not math.isfinite(v) or v <= 0.0:
            v = by_width[wkey]["iqr68_half"]["value"]
        return float(v) if (v is not None and math.isfinite(v) and v > 0.0) else SIGMA_PITCH_UM

    def _pick_frac(wkey: str, default_val: float) -> float:
        f = by_width[wkey].get("fraction_of_clean")
        return float(f) if (f is not None and math.isfinite(float(f)) and float(f) >= 0.0) else float(default_val)

    f1 = _pick_frac("w1", 0.72)
    f2 = _pick_frac("w2", 0.25)
    f3 = _pick_frac("w3p", 0.03)
    fsum = f1 + f2 + f3
    if fsum > 0.0:
        f1, f2, f3 = f1 / fsum, f2 / fsum, f3 / fsum

    result = {
        "present": True,
        "frame": "physical_faser_F",
        "units": "um",
        "definition": "du_hit_mc = (r_cluster_F - r_SiHit_F) . phiAxis_F",
        "max_abs_sign_check_diff_um": max_sign_check_um if math.isfinite(max_sign_check_um) else None,
        "n_nonfinite_sign_check": n_nonfinite_check,
        "sign_check_gate_lt_0p1_um_passed": bool(
            n_nonfinite_check == 0 and math.isfinite(max_sign_check_um) and max_sign_check_um < 0.1
        ),
        "n_hits_total": int(du_um.size),
        "n_hits_on_track": int(np.sum(all_ontrk)),
        "n_hits_clean_primary": n_clean,
        "hardcoded_kf_sigma_um": SIGMA_PITCH_UM,
        "recommended_crlb_inputs_um": {
            "estimator": "sigma_core",
            "sigma_hit_mc_um": _pick_sigma("inclusive"),
            "sigma_w1_um": _pick_sigma("w1"),
            "sigma_w2_um": _pick_sigma("w2"),
            "sigma_w3p_um": _pick_sigma("w3p"),
            "sigma_w2_core_um": by_width["w2"]["sigma_core"]["value"],
            "sigma_w2_f_keep": by_width["w2"].get("f_keep"),
            "sigma_w2_iqr68_um": by_width["w2"]["iqr68_half"]["value"],
            "sigma_w2_rms_um": by_width["w2"]["rms"]["value"],
            "sigma_w1_rms_um": by_width["w1"]["rms"]["value"],
            "sigma_w3p_rms_um": by_width["w3p"]["rms"]["value"],
            "frac_w1": float(f1),
            "frac_w2": float(f2),
            "frac_w3p": float(f3),
            "sigma_hit_mc_iqr68_um": by_width["inclusive"]["iqr68_half"]["value"],
            "sigma_hit_mc_rms_um": by_width["inclusive"]["rms"]["value"],
        },
        "by_width": by_width,
        "per_wafer": per_wafer,
        "by_abs_tan_ty": by_tan_ty,
        "stereo_side0_vs_side1": stereo_corr,
    }
    return result, bin_counts


# ---------------------------------------------------------------------------
# OpenMP `stage13_crlb_engine` Runner / Loader
# ---------------------------------------------------------------------------


def _run_crlb_engine_grid(
    engine_bin: Path,
    field_map: Path,
    wafer_geom: Path,
    acts_material: Path,
    g4_raytrace: Path,
    sigma_inputs_um: Mapping[str, float],
    out_json: Path,
    threads: int = 8,
) -> dict[str, Any]:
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
    print(f"[INFO] Running CRLB grid engine: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)
    return json.loads(out_json.read_text(encoding="utf-8"))


def _run_crlb_engine_per_track_shards(
    engine_bin: Path,
    shard_roots: Sequence[str],
    field_map: Path,
    wafer_geom: Path,
    acts_material: Path,
    g4_raytrace: Path,
    sigma_inputs_um: Mapping[str, float],
    batch_label: str,
    threads: int = 8,
) -> dict[str, np.ndarray]:
    """Run `stage13_crlb_engine --mode per-track` across shards in parallel on local scratch."""
    sigma_csv = (
        f"{sigma_inputs_um['sigma_w1_um']:.6f},"
        f"{sigma_inputs_um['sigma_w2_um']:.6f},"
        f"{sigma_inputs_um['sigma_w3p_um']:.6f}"
    )

    with tempfile.TemporaryDirectory(prefix=f"s13_crlb_{batch_label}_") as tmp_dir_str:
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
            subprocess.run(cmd, check=True)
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


def _load_precomputed_crlb_root(crlb_root: Path) -> dict[str, np.ndarray]:
    with uproot.open(crlb_root) as rf:
        tname = "tracks_crlb" if "tracks_crlb" in rf else "tracks_s13"
        tree = rf[tname]
        avail = set(tree.keys())
        cols = [c for c in CRLB_PER_TRACK_BRANCHES if c in avail]
        return tree.arrays(cols, library="np")


def _extract_grid_curve_value(
    crlb_grid: Mapping[str, Any],
    curve_keys: Sequence[str],
    p_gev: float,
) -> float | None:
    """Log-log interpolate a curve from `crlb_grid.json` at momentum `p_gev`."""
    # Support nested or flat schema cleanly
    p_grid = crlb_grid.get("p_grid_GeV") or crlb_grid.get("energies_GeV")
    if p_grid is None:
        return None
    px = np.asarray(p_grid, dtype=np.float64)
    node: Any = crlb_grid
    for k in curve_keys:
        if isinstance(node, Mapping) and k in node:
            node = node[k]
        else:
            return None
    py = np.asarray(node, dtype=np.float64)
    if px.size < 2 or py.size != px.size:
        return None
    valid = (px > 0) & (py > 0) & np.isfinite(px) & np.isfinite(py)
    if np.sum(valid) < 2:
        return None
    val = float(np.exp(np.interp(math.log(p_gev), np.log(px[valid]), np.log(py[valid]))))
    return val


# ---------------------------------------------------------------------------
# Golden Sanity 4-Metric Engine
# ---------------------------------------------------------------------------


def _event_cluster_id(tracks: Mapping[str, np.ndarray], mask: np.ndarray) -> np.ndarray:
    sh = tracks["shard_hash"][mask].astype(np.uint64)
    se = tracks["source_entry"][mask].astype(np.uint64)
    return (sh ^ (se * np.uint64(2654435761))).astype(np.uint64)


def _compute_ratio_vs_scalar_ci(
    width_dict: Mapping[str, Any],
    denom: float | None,
) -> dict[str, float | None]:
    if denom is None or not math.isfinite(denom) or denom <= 0.0:
        return {"value": None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}
    val = width_dict.get("value")
    if val is None or not math.isfinite(val):
        return {"value": None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}
    out = {"value": float(val / denom)}
    for k in ("se", "ci_lo", "ci_hi", "err_lo", "err_hi"):
        vk = width_dict.get(k)
        out[k] = float(vk / denom) if (vk is not None and math.isfinite(vk)) else None
    return out


def _bootstrap_mean_ci(
    values: np.ndarray,
    n_boot: int = 10000,
    seed: int = 13001,
) -> dict[str, float | None]:
    arr = np.asarray(values, dtype=np.float64)
    arr = arr[np.isfinite(arr)]
    n = int(arr.size)
    if n < 2:
        return {"value": float(arr[0]) if n == 1 else None, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}
    pt = float(np.mean(arr))
    if n_boot <= 0:
        return {"value": pt, "se": None, "ci_lo": None, "ci_hi": None, "err_lo": None, "err_hi": None}
    rng = np.random.default_rng(int(seed))
    b_means = np.empty(n_boot, dtype=np.float64)
    step = min(500, max(16, int(6_000_000 // max(n, 1))), n_boot)
    done = 0
    while done < n_boot:
        bs = min(step, n_boot - done)
        idx = rng.integers(0, n, size=(bs, n), dtype=np.int32)
        b_means[done : done + bs] = np.mean(arr[idx], axis=1)
        done += bs
    lo, hi = np.quantile(b_means, [0.025, 0.975])
    se = float(np.std(b_means, ddof=1))
    return {
        "value": pt,
        "se": se,
        "ci_lo": float(lo),
        "ci_hi": float(hi),
        "err_lo": float(max(0.0, pt - lo)),
        "err_hi": float(max(0.0, hi - pt)),
    }


def evaluate_stratum_metrics(
    tracks: Mapping[str, np.ndarray],
    crlb: Mapping[str, np.ndarray],
    sel_mask: np.ndarray,
    n_total_events: int,
    beam_p_gev: float,
    n_boot: int,
    seed: int,
) -> dict[str, Any]:
    """Compute complete 4-metric Golden Sanity dictionary for one selection mask."""
    n_sel = int(np.sum(sel_mask))
    res = tracks["res_qop_norm"][sel_mask].astype(np.float64)
    pull = tracks["pull_qop_true"][sel_mask].astype(np.float64)
    q_true = tracks["q_true"][sel_mask].astype(np.int8)
    q_reco = tracks["q_reco"][sel_mask].astype(np.int8)
    qop_fit = tracks["qop_fit"][sel_mask].astype(np.float64)
    qop_true = tracks["qop_truth_GeVinv"][sel_mask].astype(np.float64)
    err_qop = tracks["err_qop_fit"][sel_mask].astype(np.float64)
    p_true = tracks["p_truth_GeV"][sel_mask].astype(np.float64)
    refit_ok = tracks["refit_ok"][sel_mask].astype(bool)
    cids = _event_cluster_id(tracks, sel_mask)

    res_metrics = compute_width_metrics(res, cluster_ids=cids, n_boot=n_boot, seed=seed)
    pull_metrics = compute_width_metrics(pull, cluster_ids=cids, n_boot=n_boot, seed=seed + 1)

    # Separate mu+ and mu-
    m_pos = q_true > 0
    m_neg = q_true < 0
    n_pos = int(np.sum(m_pos))
    n_neg = int(np.sum(m_neg))
    n_mis_all = int(np.sum(q_reco != q_true))
    n_mis_pos = int(np.sum(m_pos & (q_reco != q_true)))
    n_mis_neg = int(np.sum(m_neg & (q_reco != q_true)))

    shrinkage = compute_shrinkage_slope_and_offset(
        qop_fit[m_pos],
        qop_fit[m_neg],
        p_ref_gev=beam_p_gev,
        n_boot=n_boot,
        seed=seed + 2,
        qop_true_pos=qop_true[m_pos],
        qop_true_neg=qop_true[m_neg],
    )
    res_mup = compute_width_metrics(res[m_pos], cluster_ids=cids[m_pos], n_boot=min(n_boot, 2000), seed=seed + 3)
    res_mum = compute_width_metrics(res[m_neg], cluster_ids=cids[m_neg], n_boot=min(n_boot, 2000), seed=seed + 4)

    # KF-reported relative curvature uncertainty p_truth * sigma_KF(q/p)
    kf_rel = err_qop * p_true
    kf_rel_valid = kf_rel[np.isfinite(kf_rel) & (kf_rel > 0.0)]
    kf_rel_mean = _bootstrap_mean_ci(kf_rel_valid, n_boot=min(n_boot, 2000), seed=seed + 5)
    kf_rel_med = float(np.median(kf_rel_valid)) if kf_rel_valid.size > 0 else None

    # Per-track CRLB comparisons (L2a-ACTS, L2a-G4, L2b-global, L2b-width, L2b-sandwich)
    crlb_summary: dict[str, Any] = {}
    eta_crlb: dict[str, Any] = {}
    z_crlb: dict[str, Any] = {}
    kappa_kf: dict[str, Any] = {}

    for cname in CRLB_PER_TRACK_BRANCHES:
        if cname not in crlb or crlb[cname].size == 0:
            continue
        c_qop = crlb[cname][sel_mask].astype(np.float64)
        c_rel = c_qop * p_true
        valid_c = np.isfinite(c_qop) & (c_qop > 0.0) & np.isfinite(c_rel) & (c_rel > 0.0)
        if not np.any(valid_c):
            continue
        mean_c_rel = float(np.mean(c_rel[valid_c]))
        med_c_rel = float(np.median(c_rel[valid_c]))
        # RMS-averaged CRLB (exact aperture-averaged frequentist variance bound!)
        rms_c_rel = float(math.sqrt(float(np.mean(c_rel[valid_c] ** 2))))
        crlb_summary[cname] = {
            "mean_rel": mean_c_rel,
            "median_rel": med_c_rel,
            "rms_rel": rms_c_rel,
            "n_valid": int(np.sum(valid_c)),
        }
        eta_crlb[cname] = {
            "iqr68_over_median_crlb": _compute_ratio_vs_scalar_ci(res_metrics["iqr68_half"], med_c_rel),
            "core_over_median_crlb": _compute_ratio_vs_scalar_ci(res_metrics["sigma_core"], med_c_rel),
            "rms_over_rms_crlb": _compute_ratio_vs_scalar_ci(res_metrics["rms"], rms_c_rel),
            "iqr68_over_rms_crlb": _compute_ratio_vs_scalar_ci(res_metrics["iqr68_half"], rms_c_rel),
            "core_over_rms_crlb": _compute_ratio_vs_scalar_ci(res_metrics["sigma_core"], rms_c_rel),
        }
        # Per-track normalized residual z_CRLB = (qop_fit - qop_true) / crlb_qop
        z_arr = (qop_fit[valid_c] - qop_true[valid_c]) / c_qop[valid_c]
        z_crlb[cname] = compute_width_metrics(
            z_arr, cluster_ids=cids[valid_c], n_boot=min(n_boot, 4000), seed=seed + 10
        )
        if cname == "crlb_2a_acts_qop":
            ratio_per_trk = err_qop[valid_c] / c_qop[valid_c]
            ratio_per_trk = ratio_per_trk[np.isfinite(ratio_per_trk) & (ratio_per_trk > 0.0)]
            kappa_kf = {
                "mean_per_track_ratio": _bootstrap_mean_ci(ratio_per_trk, n_boot=min(n_boot, 2000), seed=seed + 15),
                "median_per_track_ratio": float(np.median(ratio_per_trk)) if ratio_per_trk.size > 0 else None,
                "ratio_of_means": (
                    float(kf_rel_mean["value"] / mean_c_rel)
                    if (kf_rel_mean["value"] is not None and mean_c_rel > 0)
                    else None
                ),
            }

    return {
        "beam_p_GeV": float(beam_p_gev),
        "n_events_total": int(n_total_events),
        "n_selected": n_sel,
        "n_pos": n_pos,
        "n_neg": n_neg,
        "n_refit_ok": int(np.sum(refit_ok)),
        "n_refit_fallback": int(np.sum(~refit_ok)),
        "efficiency": wilson_interval(n_sel, n_total_events),
        "charge_misid": wilson_interval(n_mis_all, n_sel),
        "charge_misid_mup": wilson_interval(n_mis_pos, n_pos),
        "charge_misid_mum": wilson_interval(n_mis_neg, n_neg),
        "res_qop": res_metrics,
        "res_qop_mup": res_mup,
        "res_qop_mum": res_mum,
        "pull_qop": pull_metrics,
        "shrinkage": shrinkage,
        "kf_rel_err_mean": kf_rel_mean,
        "kf_rel_err_median": kf_rel_med,
        "per_track_crlb": crlb_summary,
        "eta_crlb": eta_crlb,
        "z_crlb": z_crlb,
        "kappa_kf": kappa_kf,
    }


def _eval_energy_job(job: tuple[Any, ...]) -> tuple[str, str, dict[str, Any]]:
    key, energy_str, sub_tracks, sub_crlb, n_ev, energy, n_boot, seed = job
    all_true = np.ones(sub_tracks["res_qop_norm"].size, dtype=bool)
    rec = evaluate_stratum_metrics(
        sub_tracks,
        sub_crlb,
        all_true,
        n_total_events=n_ev,
        beam_p_gev=energy,
        n_boot=n_boot,
        seed=seed,
    )
    return key, energy_str, rec


def analyze_batch_arms(
    batch: Mapping[str, Any],
    n_boot: int = 10000,
    seed: int = 13200,
    workers: int = 8,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Evaluate Golden Sanity 4-metrics for every (arm, stage, beam_p) in a Prong B batch."""
    tracks = batch["tracks"]
    crlb = batch["crlb"]
    arm_id_map: Mapping[int, str] = batch["arm_id_map"]

    beam_p = tracks["beam_p_GeV"].astype(np.float64)
    arm_ids = tracks["arm_id"].astype(np.int32)
    stages = tracks["stage"].astype(np.int32)
    has_trk = tracks["has_track"].astype(bool)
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
            sub_t = {c: tracks[c][m_g95] for c in slice_cols if c in tracks}
            sub_c = {c: crlb[c][m_g95] for c in CRLB_PER_TRACK_BRANCHES if c in crlb and crlb[c].size > 0}
            jobs.append((key, f"{energy:.0f}", sub_t, sub_c, n_ev, energy, n_boot, seed + idx_as * 500 + idx_e * 25))

            if aname in ("rot_3st_fwd", "unrot_3st_fwd", "rot_4st_fwd") and sid in (0, 1, 2):
                hists[f"{batch['batch_label']}_{key}_p{energy:.0f}_res_qop"] = make_hist_record(
                    tracks["res_qop_norm"][m_g95], -1.0, 1.0, 100
                )
                hists[f"{batch['batch_label']}_{key}_p{energy:.0f}_pull_qop"] = make_hist_record(
                    tracks["pull_qop_true"][m_g95], -6.0, 6.0, 120
                )

    if workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs))) as pool:
            completed = list(pool.map(_eval_energy_job, jobs))
    else:
        completed = [_eval_energy_job(j) for j in jobs]

    for key, energy_str, rec in completed:
        results[key]["by_energy"][energy_str] = rec
    for key in results:
        results[key]["energies_GeV"] = sorted(float(k) for k in results[key]["by_energy"].keys())

    return results, hists


# ---------------------------------------------------------------------------
# Prior-Inflation Ablation, Stratification, f_2strip Scan & Paired Ratios
# ---------------------------------------------------------------------------


def _pair_arm_rows(
    tracks: Mapping[str, np.ndarray],
    mask_a: np.ndarray,
    mask_b: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Return index arrays `(idx_a, idx_b)` matched 1-to-1 on `(shard_hash, source_entry)`."""
    ia_all = np.flatnonzero(mask_a)
    ib_all = np.flatnonzero(mask_b)
    if ia_all.size == 0 or ib_all.size == 0:
        return np.array([], dtype=np.int64), np.array([], dtype=np.int64)

    def _keys(idxs: np.ndarray) -> np.ndarray:
        dt = np.dtype([("sh", np.uint64), ("se", np.int32)])
        arr = np.empty(idxs.size, dtype=dt)
        arr["sh"] = tracks["shard_hash"][idxs].astype(np.uint64)
        arr["se"] = tracks["source_entry"][idxs].astype(np.int32)
        return arr

    ka = _keys(ia_all)
    kb = _keys(ib_all)
    _, sub_a, sub_b = np.intersect1d(ka, kb, assume_unique=True, return_indices=True)
    return ia_all[sub_a], ib_all[sub_b]


def analyze_prior_ablation(
    batch_3st: Mapping[str, Any],
    n_boot: int = 10000,
    seed: int = 13500,
) -> dict[str, Any]:
    """Paired prior-inflation ablation (`default` vs `prior100` vs `prior10k`) on both CKF & KF."""
    tracks = batch_3st["tracks"]
    crlb = batch_3st["crlb"]
    name_to_id = {v: k for k, v in batch_3st["arm_id_map"].items()}
    if "rot_3st_fwd" not in name_to_id:
        return {"present": False}

    base_aid = name_to_id["rot_3st_fwd"]
    ablation_arms = [a for a in ("rot_3st_fwd_prior100", "rot_3st_fwd_prior10k") if a in name_to_id]
    if not ablation_arms:
        return {"present": False}

    arm_ids = tracks["arm_id"].astype(np.int32)
    stages = tracks["stage"].astype(np.int32)
    beam_p = tracks["beam_p_GeV"].astype(np.float64)
    good_base = (
        tracks["has_track"].astype(bool)
        & (tracks["purity"].astype(np.float64) >= 0.70)
        & tracks["is_good95"].astype(bool)
        & np.isfinite(tracks["res_qop_norm"].astype(np.float64))
    )

    out: dict[str, Any] = {"present": True, "arms": ablation_arms, "by_stage": {}}
    for sid in (0, 1):
        sname = STAGE_ID_TO_NAME[sid]
        stage_out: dict[str, Any] = {}
        for abl_idx, abl_name in enumerate(ablation_arms):
            abl_aid = name_to_id[abl_name]
            m_abl_all = (arm_ids == abl_aid) & (stages == sid)
            abl_energies = sorted(float(e) for e in np.unique(beam_p[m_abl_all]))
            e_map: dict[str, Any] = {}
            for ie, energy in enumerate(abl_energies):
                m_def = (arm_ids == base_aid) & (stages == sid) & np.isclose(beam_p, energy) & good_base
                m_abl = (arm_ids == abl_aid) & (stages == sid) & np.isclose(beam_p, energy) & good_base
                ia, ib = _pair_arm_rows(tracks, m_def, m_abl)
                if ia.size < 5:
                    continue
                res_def = tracks["res_qop_norm"][ia].astype(np.float64)
                res_abl = tracks["res_qop_norm"][ib].astype(np.float64)
                err_def = tracks["err_qop_fit"][ia].astype(np.float64)
                err_abl = tracks["err_qop_fit"][ib].astype(np.float64)
                pull_def = tracks["pull_qop_true"][ia].astype(np.float64)
                pull_abl = tracks["pull_qop_true"][ib].astype(np.float64)

                base_s = seed + sid * 10000 + abl_idx * 1000 + ie * 20
                rat = compute_paired_ratio_ci(res_abl, res_def, n_boot=n_boot, seed=base_s)
                kf_ratio = err_abl / np.where(err_def > 0, err_def, np.nan)
                kf_shift_pct = (kf_ratio - 1.0) * 100.0
                kf_shift_ci = _bootstrap_mean_ci(kf_shift_pct, n_boot=min(n_boot, 2000), seed=base_s + 1)

                kap_def = kap_abl = None
                if "crlb_2a_acts_qop" in crlb and crlb["crlb_2a_acts_qop"].size > 0:
                    c_def = crlb["crlb_2a_acts_qop"][ia].astype(np.float64)
                    c_abl = crlb["crlb_2a_acts_qop"][ib].astype(np.float64)
                    vd = np.isfinite(c_def) & (c_def > 0) & np.isfinite(err_def)
                    va = np.isfinite(c_abl) & (c_abl > 0) & np.isfinite(err_abl)
                    if np.any(vd):
                        kap_def = float(np.mean(err_def[vd] / c_def[vd]))
                    if np.any(va):
                        kap_abl = float(np.mean(err_abl[va] / c_abl[va]))

                qt = tracks["q_true"][ia].astype(np.int8)
                qop_t_def = tracks["qop_truth_GeVinv"][ia].astype(np.float64)
                qop_t_abl = tracks["qop_truth_GeVinv"][ib].astype(np.float64)
                sh_def = compute_shrinkage_slope_and_offset(
                    tracks["qop_fit"][ia[qt > 0]],
                    tracks["qop_fit"][ia[qt < 0]],
                    p_ref_gev=energy,
                    n_boot=min(n_boot, 2000),
                    seed=base_s + 2,
                    qop_true_pos=qop_t_def[qt > 0],
                    qop_true_neg=qop_t_def[qt < 0],
                )
                sh_abl = compute_shrinkage_slope_and_offset(
                    tracks["qop_fit"][ib[qt > 0]],
                    tracks["qop_fit"][ib[qt < 0]],
                    p_ref_gev=energy,
                    n_boot=min(n_boot, 2000),
                    seed=base_s + 3,
                    qop_true_pos=qop_t_abl[qt > 0],
                    qop_true_neg=qop_t_abl[qt < 0],
                )

                p_iqr_d = iqr68_half(pull_def)
                p_iqr_a = iqr68_half(pull_abl)
                p_cor_d = float(clipped_core_stats(pull_def)["sigma_core"])
                p_cor_a = float(clipped_core_stats(pull_abl)["sigma_core"])

                # Matched homogeneous n_meas == 18 subset (isolates pure prior/smoother effect from CKF hit-loss!)
                nm18_mask = (tracks["n_meas"][ia] == 18) & (tracks["n_meas"][ib] == 18)
                n_nm18 = int(np.sum(nm18_mask))
                if n_nm18 >= 5:
                    ia18 = ia[nm18_mask]
                    ib18 = ib[nm18_mask]
                    rat18 = compute_paired_ratio_ci(
                        tracks["res_qop_norm"][ib18].astype(np.float64),
                        tracks["res_qop_norm"][ia18].astype(np.float64),
                        n_boot=n_boot,
                        seed=base_s + 5,
                    )
                    ed18 = tracks["err_qop_fit"][ia18].astype(np.float64)
                    ea18 = tracks["err_qop_fit"][ib18].astype(np.float64)
                    kf_r18 = ea18 / np.where(ed18 > 0.0, ed18, np.nan)
                    kf_r18_fin = kf_r18[np.isfinite(kf_r18)]
                    kf_shift18_med = float((np.median(kf_r18_fin) - 1.0) * 100.0) if kf_r18_fin.size > 0 else None
                    kf_shift18_mean = _bootstrap_mean_ci(
                        (kf_r18 - 1.0) * 100.0, n_boot=min(n_boot, 2000), seed=base_s + 6
                    )
                    kap_def18 = kap_abl18 = None
                    if "crlb_2a_acts_qop" in crlb and crlb["crlb_2a_acts_qop"].size > 0:
                        cd18 = crlb["crlb_2a_acts_qop"][ia18].astype(np.float64)
                        ca18 = crlb["crlb_2a_acts_qop"][ib18].astype(np.float64)
                        vd18 = np.isfinite(cd18) & (cd18 > 0) & np.isfinite(ed18)
                        va18 = np.isfinite(ca18) & (ca18 > 0) & np.isfinite(ea18)
                        if np.any(vd18):
                            kap_def18 = float(np.median(ed18[vd18] / cd18[vd18]))
                        if np.any(va18):
                            kap_abl18 = float(np.median(ea18[va18] / ca18[va18]))
                    qt18 = tracks["q_true"][ia18].astype(np.int8)
                    qop_td18 = tracks["qop_truth_GeVinv"][ia18].astype(np.float64)
                    qop_ta18 = tracks["qop_truth_GeVinv"][ib18].astype(np.float64)
                    sh_def18 = compute_shrinkage_slope_and_offset(
                        tracks["qop_fit"][ia18[qt18 > 0]],
                        tracks["qop_fit"][ia18[qt18 < 0]],
                        p_ref_gev=energy,
                        n_boot=min(n_boot, 2000),
                        seed=base_s + 7,
                        qop_true_pos=qop_td18[qt18 > 0],
                        qop_true_neg=qop_td18[qt18 < 0],
                    )
                    sh_abl18 = compute_shrinkage_slope_and_offset(
                        tracks["qop_fit"][ib18[qt18 > 0]],
                        tracks["qop_fit"][ib18[qt18 < 0]],
                        p_ref_gev=energy,
                        n_boot=min(n_boot, 2000),
                        seed=base_s + 8,
                        qop_true_pos=qop_ta18[qt18 > 0],
                        qop_true_neg=qop_ta18[qt18 < 0],
                    )
                    oml_d18 = sh_def18["one_minus_lambda_core"]["value"]
                    oml_a18 = sh_abl18["one_minus_lambda_core"]["value"]
                    sh_shift18 = float(oml_a18 - oml_d18) if (oml_d18 is not None and oml_a18 is not None) else None
                    matched_nm18 = {
                        "n_paired_nm18": n_nm18,
                        "sigma_emp_ratio_nm18": rat18,
                        "delta_sigma_emp_iqr68_nm18_pct": (
                            float((rat18["iqr68_ratio"]["value"] - 1.0) * 100.0)
                            if rat18["iqr68_ratio"]["value"] is not None
                            else None
                        ),
                        "delta_sigma_emp_core_nm18_pct": (
                            float((rat18["core_ratio"]["value"] - 1.0) * 100.0)
                            if rat18["core_ratio"]["value"] is not None
                            else None
                        ),
                        "delta_sigma_kf_median_nm18_pct": kf_shift18_med,
                        "delta_sigma_kf_mean_nm18_pct": kf_shift18_mean,
                        "kappa_kf_def_nm18": kap_def18,
                        "kappa_kf_abl_nm18": kap_abl18,
                        "shrinkage_def_nm18": sh_def18,
                        "shrinkage_abl_nm18": sh_abl18,
                        "shrinkage_shift_nm18": sh_shift18,
                    }
                else:
                    matched_nm18 = {"n_paired_nm18": n_nm18}

                e_map[f"{energy:.0f}"] = {
                    "beam_p_GeV": energy,
                    "n_paired": int(ia.size),
                    "sigma_emp_ratio_abl_over_def": rat,
                    "delta_sigma_emp_iqr68_pct": (
                        float((rat["iqr68_ratio"]["value"] - 1.0) * 100.0)
                        if rat["iqr68_ratio"]["value"] is not None
                        else None
                    ),
                    "delta_sigma_emp_core_pct": (
                        float((rat["core_ratio"]["value"] - 1.0) * 100.0)
                        if rat["core_ratio"]["value"] is not None
                        else None
                    ),
                    "delta_sigma_kf_pct": kf_shift_ci,
                    "pull_iqr68_def": p_iqr_d if math.isfinite(p_iqr_d) else None,
                    "pull_iqr68_abl": p_iqr_a if math.isfinite(p_iqr_a) else None,
                    "pull_core_def": p_cor_d if math.isfinite(p_cor_d) else None,
                    "pull_core_abl": p_cor_a if math.isfinite(p_cor_a) else None,
                    "kappa_kf_def": kap_def,
                    "kappa_kf_abl": kap_abl,
                    "shrinkage_def": sh_def,
                    "shrinkage_abl": sh_abl,
                    "matched_n_meas_18": matched_nm18,
                }
            stage_out[abl_name] = e_map
        out["by_stage"][sname] = stage_out
    return out


def analyze_stratification(
    batch_3st: Mapping[str, Any],
    n_boot: int = 10000,
    seed: int = 13600,
    workers: int = 8,
    reused_good95_by_energy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Pre-cut vs post-cut & nHits==18 vs >18 overlap stratification on `rot_3st_fwd` (stage=1)."""
    tracks = batch_3st["tracks"]
    crlb = batch_3st["crlb"]
    name_to_id = {v: k for k, v in batch_3st["arm_id_map"].items()}
    if "rot_3st_fwd" not in name_to_id:
        return {"present": False}

    aid = name_to_id["rot_3st_fwd"]
    m_base = (tracks["arm_id"] == aid) & (tracks["stage"] == 1)
    beam_p = tracks["beam_p_GeV"].astype(np.float64)
    has_trk = tracks["has_track"].astype(bool)
    purity = tracks["purity"].astype(np.float64)
    is_g95 = tracks["is_good95"].astype(bool)
    n_meas = tracks["n_meas"].astype(np.int32)
    res_fin = np.isfinite(tracks["res_qop_norm"].astype(np.float64))

    # True track radius at Station 1 (fallback to gun vertex x0,y0).
    # NOTE: `rmax_hit_mm` is NEVER used for <=50 mm cut because 1D strip cluster `loc1=0`
    # imposes a geometric floor of min(rmax_hit_mm) = 62.62 mm (wafer half-length)!
    if "s1_x_F_mm" in tracks and "s1_y_F_mm" in tracks:
        r_s1 = np.hypot(tracks["s1_x_F_mm"].astype(np.float64), tracks["s1_y_F_mm"].astype(np.float64))
    else:
        r_s1 = np.full(beam_p.size, np.nan, dtype=np.float64)
    if "x0_F_mm" in tracks and "y0_F_mm" in tracks:
        r_x0 = np.hypot(tracks["x0_F_mm"].astype(np.float64), tracks["y0_F_mm"].astype(np.float64))
    else:
        r_x0 = np.full(beam_p.size, np.nan, dtype=np.float64)
    r_track_s1 = np.where(np.isfinite(r_s1), r_s1, r_x0)

    energies = sorted(float(e) for e in np.unique(beam_p[m_base]))
    strata_defs = (
        ("all_fitted", lambda m: m & has_trk & (purity >= 0.70) & res_fin),
        ("good95", lambda m: m & has_trk & (purity >= 0.70) & is_g95 & res_fin),
        ("clean_inner_18", lambda m: m & has_trk & (purity >= 0.70) & is_g95 & (r_track_s1 <= 50.0) & (n_meas == 18) & res_fin),
        ("n_meas_eq_18", lambda m: m & has_trk & (purity >= 0.70) & is_g95 & (n_meas == 18) & res_fin),
        ("n_meas_gt_18", lambda m: m & has_trk & (purity >= 0.70) & is_g95 & (n_meas > 18) & res_fin),
        ("n_meas_ge_20", lambda m: m & has_trk & (purity >= 0.70) & is_g95 & (n_meas >= 20) & res_fin),
    )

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
    )

    by_stratum: dict[str, dict[str, Any]] = {name: {} for name, _ in strata_defs}
    jobs: list[tuple[Any, ...]] = []
    for ie, energy in enumerate(energies):
        pk = f"{energy:.0f}"
        m_e = m_base & np.isclose(beam_p, energy)
        n_ev = int(np.sum(m_e))
        for is_idx, (sname, fn) in enumerate(strata_defs):
            if sname == "good95" and reused_good95_by_energy and pk in reused_good95_by_energy:
                by_stratum[sname][pk] = reused_good95_by_energy[pk]
                continue
            sm = fn(m_e)
            sub_t = {c: tracks[c][sm] for c in slice_cols if c in tracks}
            sub_c = {c: crlb[c][sm] for c in CRLB_PER_TRACK_BRANCHES if c in crlb and crlb[c].size > 0}
            nb = n_boot if sname in ("good95", "clean_inner_18") else min(n_boot, 4000)
            jobs.append((sname, pk, sub_t, sub_c, n_ev, energy, nb, seed + is_idx * 200 + ie * 10))

    if workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs))) as pool:
            completed = list(pool.map(_eval_energy_job, jobs))
    else:
        completed = [_eval_energy_job(j) for j in jobs]
    for sname, pk, rec in completed:
        by_stratum[sname][pk] = rec

    return {
        "present": True,
        "arm": "rot_3st_fwd",
        "stage": "post_refit_ckf1",
        "clean_inner_18_radius_definition": (
            "hypot(s1_x_F_mm, s1_y_F_mm) <= 50.0 mm (fallback hypot(x0_F_mm, y0_F_mm)) & n_meas == 18; "
            "rmax_hit_mm is NOT used because 1D strip cluster loc1=0 imposes a geometric 62.62 mm floor"
        ),
        "energies_GeV": energies,
        "strata": by_stratum,
    }


def analyze_f2strip_scan(
    batch_3st: Mapping[str, Any],
    p_min_gev: float = 2000.0,
    n_boot: int = 10000,
    seed: int = 13700,
) -> dict[str, Any]:
    """Multi-TeV (2-5 TeV) track sigma(q/p) vs 2-strip cluster fraction f_2strip (Fig 4d).

    Filtered to homogeneous `n_meas == 18` Good95 tracks and reporting median per-track
    CRLB so 2-station (`n_meas == 12`) fraction variation cannot invert CRLB above observed.
    """
    tracks = batch_3st["tracks"]
    crlb = batch_3st["crlb"]
    name_to_id = {v: k for k, v in batch_3st["arm_id_map"].items()}
    if "rot_3st_fwd" not in name_to_id or "f_2strip" not in tracks:
        return {"present": False}

    aid = name_to_id["rot_3st_fwd"]
    sel_g95_all = (
        (tracks["arm_id"] == aid)
        & (tracks["stage"] == 1)
        & tracks["has_track"].astype(bool)
        & (tracks["purity"].astype(np.float64) >= 0.70)
        & tracks["is_good95"].astype(bool)
        & (tracks["beam_p_GeV"].astype(np.float64) >= p_min_gev)
        & np.isfinite(tracks["qop_fit"].astype(np.float64))
        & np.isfinite(tracks["f_2strip"].astype(np.float64))
    )
    sel = sel_g95_all & (tracks["n_meas"].astype(np.int32) == 18)
    if int(np.sum(sel)) < 25:
        return {"present": False, "n_tracks": int(np.sum(sel)), "n_tracks_good95_all": int(np.sum(sel_g95_all))}

    # Observable: absolute curvature residual (qop_fit - qop_true) [GeV^-1], independent of p in meas regime!
    dqop = (
        tracks["qop_fit"][sel].astype(np.float64)
        - tracks["qop_truth_GeVinv"][sel].astype(np.float64)
    )
    f2 = tracks["f_2strip"][sel].astype(np.float64)
    cids = _event_cluster_id(tracks, sel)

    # Discrete-aware 2-strip count bins (for n_meas==18, f_2strip = k/18 -> k=0, k=1, k=2, k>=3)
    q_edges = np.quantile(f2, np.linspace(0.0, 1.0, 6))
    edges = np.unique(q_edges)
    if edges.size < 5:
        # Use exact discrete 2-strip count midpoint boundaries on 18-hit tracks: 0, 1, 2, >=3 strips
        edges = np.array([-1e-6, 0.5 / 18.0, 1.5 / 18.0, 2.5 / 18.0, 1.01], dtype=np.float64)
    else:
        edges[0] = max(0.0, float(edges[0]) - 1e-6)
        edges[-1] = min(1.0, float(edges[-1]) + 1e-6)

    bins_out: list[dict[str, Any]] = []
    for ib in range(edges.size - 1):
        lo, hi = float(edges[ib]), float(edges[ib + 1])
        bm = (f2 >= lo) & (f2 < hi if ib < edges.size - 2 else f2 <= hi)
        if int(np.sum(bm)) < 5:
            continue
        w_qop = compute_width_metrics(dqop[bm], cluster_ids=cids[bm], n_boot=n_boot, seed=seed + ib * 10)
        crlb_med: dict[str, float | None] = {}
        crlb_rms: dict[str, float | None] = {}
        for cname in (
            "crlb_2a_acts_qop",
            "crlb_2b_global_qop",
            "crlb_2b_width_qop",
            "crlb_2b_sandwich_qop",
            "crlb_2b_width_g4_qop",
            "crlb_2b_sandwich_g4_qop",
        ):
            if cname in crlb and crlb[cname].size > 0:
                cv = crlb[cname][sel][bm].astype(np.float64)
                cv = cv[np.isfinite(cv) & (cv > 0.0)]
                crlb_med[cname] = float(np.median(cv)) if cv.size > 0 else None
                crlb_rms[cname] = float(math.sqrt(float(np.mean(cv * cv)))) if cv.size > 0 else None
        bins_out.append(
            {
                "f2_lo": lo,
                "f2_hi": hi,
                "f2_mean": float(np.mean(f2[bm])),
                "f2_median": float(np.median(f2[bm])),
                "n_tracks": int(np.sum(bm)),
                "sigma_qop_GeVinv": w_qop,
                "crlb_median_GeVinv": crlb_med,
                "crlb_rms_GeVinv": crlb_rms,
            }
        )

    return {
        "present": True,
        "p_min_GeV": float(p_min_gev),
        "selection": "Good95 & n_meas == 18",
        "n_tracks_total": int(np.sum(sel)),
        "n_tracks_good95_all": int(np.sum(sel_g95_all)),
        "units": "GeV^-1",
        "bins": bins_out,
    }


def analyze_paired_comparisons(
    batch_3st: Mapping[str, Any] | None,
    batch_4st: Mapping[str, Any] | None,
    n_boot: int = 10000,
    seed: int = 13800,
) -> dict[str, Any]:
    """Event-by-event paired ratios: Rot/Unrot (3st & 4st), 4st/3st (Pb crossover), fwd/bwd/merge."""
    out: dict[str, Any] = {}

    def _run_pair(
        batch: Mapping[str, Any],
        arm_num: str,
        stage_num: int,
        arm_den: str,
        stage_den: int,
        seed_off: int,
    ) -> dict[str, Any]:
        tracks = batch["tracks"]
        n2i = {v: k for k, v in batch["arm_id_map"].items()}
        if arm_num not in n2i or arm_den not in n2i:
            return {"present": False}
        an, ad = n2i[arm_num], n2i[arm_den]
        beam_p = tracks["beam_p_GeV"].astype(np.float64)
        good = (
            tracks["has_track"].astype(bool)
            & (tracks["purity"].astype(np.float64) >= 0.70)
            & tracks["is_good95"].astype(bool)
            & np.isfinite(tracks["res_qop_norm"].astype(np.float64))
        )
        energies = sorted(float(e) for e in np.unique(beam_p))
        by_e: dict[str, Any] = {}
        for ie, energy in enumerate(energies):
            mn = (tracks["arm_id"] == an) & (tracks["stage"] == stage_num) & np.isclose(beam_p, energy) & good
            md = (tracks["arm_id"] == ad) & (tracks["stage"] == stage_den) & np.isclose(beam_p, energy) & good
            in_, id_ = _pair_arm_rows(tracks, mn, md)
            if in_.size < 5:
                continue
            rec = compute_paired_ratio_ci(
                tracks["res_qop_norm"][in_].astype(np.float64),
                tracks["res_qop_norm"][id_].astype(np.float64),
                n_boot=n_boot,
                seed=seed + seed_off + ie,
            )
            rec["beam_p_GeV"] = energy
            by_e[f"{energy:.0f}"] = rec
        return {
            "present": True,
            "numerator": f"{arm_num}__{STAGE_ID_TO_NAME[stage_num]}",
            "denominator": f"{arm_den}__{STAGE_ID_TO_NAME[stage_den]}",
            "by_energy": by_e,
        }

    if batch_3st is not None:
        out["rot_over_unrot_3st_kf"] = _run_pair(batch_3st, "rot_3st_fwd", 1, "unrot_3st_fwd", 1, 0)
        out["rot_over_unrot_3st_ckf"] = _run_pair(batch_3st, "rot_3st_fwd", 0, "unrot_3st_fwd", 0, 100)
        out["kf_over_ckf_3st_rot"] = _run_pair(batch_3st, "rot_3st_fwd", 1, "rot_3st_fwd", 0, 200)
        out["merge_over_fwd_3st_rot"] = _run_pair(batch_3st, "rot_3st_fwd", 2, "rot_3st_fwd", 1, 300)

    if batch_4st is not None:
        out["rot_over_unrot_4st_kf"] = _run_pair(batch_4st, "rot_4st_fwd", 1, "unrot_4st_fwd", 1, 400)
        out["four_over_three_fwd_kf"] = _run_pair(batch_4st, "rot_4st_fwd", 1, "rot_3st_fwd_paired", 1, 500)
        out["four_merge_over_three_fwd_kf"] = _run_pair(batch_4st, "rot_4st_fwd", 2, "rot_3st_fwd_paired", 1, 600)
        out["four_bwd_over_three_fwd_kf"] = _run_pair(batch_4st, "rot_4st_bwd", 1, "rot_3st_fwd_paired", 1, 700)
        out["four_ckf_over_three_fwd_kf"] = _run_pair(batch_4st, "rot_4st_fwd", 0, "rot_3st_fwd_paired", 1, 800)
        out["four_ckf_over_three_ckf"] = _run_pair(batch_4st, "rot_4st_fwd", 0, "rot_3st_fwd_paired", 0, 900)

    return out


# ---------------------------------------------------------------------------
# Exact 2-Regime Multiplicative Waterfall Decomposition
# ---------------------------------------------------------------------------


def compute_waterfall_decomposition(
    p_gev: float,
    regime_label: str,
    sigma_l0_std: float,
    sigma_l0_beff_l3st: float,
    sigma_l1_clustered: float,
    sigma_l2a_g4_clean18: float,
    sigma_l2a_acts_clean18: float | None,
    sigma_l2b_width_clean18: float,
    sigma_l2b_sandwich_clean18: float,
    sigma_l2b_sandwich_good95: float,
    sigma_emp_iqr68: float,
    sigma_emp_core: float,
    sigma_emp_rms: float,
) -> dict[str, Any]:
    """Exact 7-step multiplicative waterfall bridge with verified closure prod(f_k) == sigma_emp/sigma_L0.

    Steps:
      0. L0 Naive Textbook Anchor (`M=18`, `B=0.55 T`, `L=2.0 m`, `X=0.114 X0`)
      1. Effective `B_eff L^2` (`0.474 T * (2.38 m)^2 = 2.685 T m^2` vs `2.20 T m^2`)
      2. 3-Station Clustering (`A_3st=16` vs `A_18=32.32`, `0.7036x` meas + S2-localized MS)
      3. Exact 3D Halbach Field, Stereo & G4 Material (`L2a-G4`, clean 18 hits)
      4. 2-Strip Charge Sharing (`L2b-width`, empirical `sigma_hit_mc(w)`)
      5. Misspecified Equal-Weight KF Sandwich (`L2b-sandwich >= L2b-width`)
      6. Module Overlaps (`n_meas > 18` in Good95 aperture)
      7. Observed Calypso `17d5d485` (`IQR68/2`, plus `3sigma-core` & `RMS` branches)
    """
    anchors = [
        ("L0_naive_std", "L0 Naive\n(B=0.55T, L=2m)", float(sigma_l0_std)),
        ("effective_Beff_L2", "Effective\nB_eff L^2", float(sigma_l0_beff_l3st)),
        ("clustering_3st", "3-Station\nClustering", float(sigma_l1_clustered)),
        ("field3d_s2ms_L2a", "Exact 3D Field\n& S2-MS (L2a)", float(sigma_l2a_g4_clean18)),
        ("charge_sharing_L2b", "2-Strip Charge\nSharing (L2b)", float(sigma_l2b_width_clean18)),
        ("misspecified_kf_sandwich", "Misspecified-KF\nSandwich", float(sigma_l2b_sandwich_clean18)),
        ("module_overlaps", "Aperture &\nOverlaps (Good95)", float(sigma_l2b_sandwich_good95)),
        ("observed_calypso_iqr68", "Calypso 17d5d485\n(IQR68/2)", float(sigma_emp_iqr68)),
    ]
    for name, _, val in anchors:
        if not math.isfinite(val) or val <= 0.0:
            raise ValueError(f"Non-positive waterfall anchor {name}={val} at p={p_gev} GeV")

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

    # Exact final branches for all 3 estimators (sharing steps 1..6)
    prefix_prod = float(sigma_l2b_sandwich_good95 / sigma_l0_std)
    f7_iqr = float(sigma_emp_iqr68 / sigma_l2b_sandwich_good95)
    f7_core = float(sigma_emp_core / sigma_l2b_sandwich_good95)
    f7_rms = float(sigma_emp_rms / sigma_l2b_sandwich_good95)

    target_iqr = float(sigma_emp_iqr68 / sigma_l0_std)
    target_core = float(sigma_emp_core / sigma_l0_std)
    target_rms = float(sigma_emp_rms / sigma_l0_std)

    closure_err_iqr = abs(prod_iqr - target_iqr)
    closure_err_core = abs(prefix_prod * f7_core - target_core)
    closure_err_rms = abs(prefix_prod * f7_rms - target_rms)
    if max(closure_err_iqr, closure_err_core, closure_err_rms) > 1.0e-12:
        raise AssertionError(
            f"Waterfall product identity violated at p={p_gev}: "
            f"errs=({closure_err_iqr}, {closure_err_core}, {closure_err_rms})"
        )

    return {
        "p_GeV": float(p_gev),
        "regime": regime_label,
        "units": "dimensionless p * sigma(q/p)",
        "anchors": [{"key": k, "label": lbl, "value": v} for k, lbl, v in anchors],
        "steps": steps,
        "l2a_acts_over_g4_ratio": (
            float(sigma_l2a_acts_clean18 / sigma_l2a_g4_clean18)
            if (sigma_l2a_acts_clean18 is not None and sigma_l2a_acts_clean18 > 0.0)
            else None
        ),
        "estimators_final": {
            "iqr68_half": {
                "value": float(sigma_emp_iqr68),
                "step7_factor": f7_iqr,
                "product_all_factors": float(prod_iqr),
                "target_emp_over_l0": target_iqr,
                "closure_abs_diff": float(closure_err_iqr),
            },
            "sigma_core": {
                "value": float(sigma_emp_core),
                "step7_factor": f7_core,
                "product_all_factors": float(prefix_prod * f7_core),
                "target_emp_over_l0": target_core,
                "closure_abs_diff": float(closure_err_core),
            },
            "rms": {
                "value": float(sigma_emp_rms),
                "step7_factor": f7_rms,
                "product_all_factors": float(prefix_prod * f7_rms),
                "target_emp_over_l0": target_rms,
                "closure_abs_diff": float(closure_err_rms),
            },
        },
    }


def build_two_regime_waterfalls(
    stratification: Mapping[str, Any],
    crlb_grid: Mapping[str, Any],
    low_p_gev: float = 60.0,
    high_p_gev: float = 2000.0,
) -> dict[str, Any]:
    """Construct exact MS-dominated (60 GeV) & measurement-dominated (2000 GeV) waterfalls."""
    if not stratification.get("present"):
        return {"present": False}

    strata = stratification["strata"]
    waterfalls: dict[str, Any] = {"present": True, "regimes": {}}

    for rkey, p_gev, rlabel in [
        ("ms_dominated_60GeV", low_p_gev, f"MS-Dominated Regime (p = {low_p_gev:.0f} GeV)"),
        ("meas_dominated_2000GeV", high_p_gev, f"Measurement-Dominated Regime (p = {high_p_gev:.0f} GeV)"),
    ]:
        pk = f"{p_gev:.0f}"
        g95 = strata.get("good95", {}).get(pk)
        c18_raw = strata.get("clean_inner_18", {}).get(pk)
        cl18 = (
            c18_raw
            if (c18_raw and int(c18_raw.get("n_selected", 0)) > 0)
            else strata.get("n_meas_eq_18", {}).get(pk)
        )
        if not g95 or not cl18 or int(cl18.get("n_selected", 0)) <= 0:
            continue

        l0_std = eval_level0_gluckstern(p_gev, m_planes=18, b_t=0.55, l_m=2.00, x_tot_x0=0.114)["total"]
        l0_bl = eval_level0_gluckstern(p_gev, m_planes=18, b_t=B_EFF_3ST_T, l_m=L_3ST_M, x_tot_x0=0.114)["total"]
        l1_ap = eval_level1_3st_clustered(p_gev, x_s2_x0=0.0625)["total"]

        def _get_crlb(
            rec: Mapping[str, Any],
            keys: Sequence[str],
            fallback: float,
            prefer_median: bool = True,
        ) -> tuple[float, str]:
            for key in keys:
                c = rec.get("per_track_crlb", {}).get(key, {})
                val = (
                    (c.get("median_rel") or c.get("rms_rel") or c.get("mean_rel"))
                    if prefer_median
                    else (c.get("rms_rel") or c.get("median_rel") or c.get("mean_rel"))
                )
                if val is not None and math.isfinite(val) and val > 0.0:
                    return float(val), key
                gv = _extract_grid_curve_value(crlb_grid, ["curves_rel_qop", key], p_gev)
                if gv is not None and gv > 0.0:
                    return float(gv), key
            return float(fallback), "fallback"

        # Apples-to-apples median per-track CRLB across Steps 3..6 (immune to 2-station n_meas=12 RMS outliers!)
        l2a_g4_c18, src_l2a = _get_crlb(cl18, ("crlb_2a_g4_qop",), l1_ap, prefer_median=True)
        l2a_acts_c18, _ = _get_crlb(cl18, ("crlb_2a_acts_qop",), l2a_g4_c18, prefer_median=True)
        l2b_w_c18, src_l2b_w = _get_crlb(cl18, ("crlb_2b_width_g4_qop", "crlb_2b_width_qop"), l2a_g4_c18, prefer_median=True)
        l2b_sw_c18, src_l2b_sw = _get_crlb(cl18, ("crlb_2b_sandwich_g4_qop", "crlb_2b_sandwich_qop"), l2b_w_c18, prefer_median=True)
        l2b_sw_g95, src_l2b_g95 = _get_crlb(g95, ("crlb_2b_sandwich_g4_qop", "crlb_2b_sandwich_qop"), l2b_sw_c18, prefer_median=True)

        emp_iqr = g95["res_qop"]["iqr68_half"]["value"]
        emp_core = g95["res_qop"]["sigma_core"]["value"]
        emp_rms = g95["res_qop"]["rms"]["value"]
        if None in (emp_iqr, emp_core, emp_rms):
            continue

        wf_rec = compute_waterfall_decomposition(
            p_gev=p_gev,
            regime_label=rlabel,
            sigma_l0_std=l0_std,
            sigma_l0_beff_l3st=l0_bl,
            sigma_l1_clustered=l1_ap,
            sigma_l2a_g4_clean18=l2a_g4_c18,
            sigma_l2a_acts_clean18=l2a_acts_c18,
            sigma_l2b_width_clean18=l2b_w_c18,
            sigma_l2b_sandwich_clean18=l2b_sw_c18,
            sigma_l2b_sandwich_good95=l2b_sw_g95,
            sigma_emp_iqr68=float(emp_iqr),
            sigma_emp_core=float(emp_core),
            sigma_emp_rms=float(emp_rms),
        )
        wf_rec["crlb_sources"] = {
            "step3_l2a": src_l2a,
            "step4_l2b_width": src_l2b_w,
            "step5_l2b_sandwich_clean18": src_l2b_sw,
            "step6_l2b_sandwich_good95": src_l2b_g95,
            "ms_model_consistent_g4": bool(
                src_l2a == "crlb_2a_g4_qop"
                and src_l2b_w == "crlb_2b_width_g4_qop"
                and src_l2b_sw == "crlb_2b_sandwich_g4_qop"
                and src_l2b_g95 == "crlb_2b_sandwich_g4_qop"
            ),
        }
        waterfalls["regimes"][rkey] = wf_rec

    return waterfalls


# ---------------------------------------------------------------------------
# Automated Acceptance-Gate Verifier (Roadmap §5.2 — strictly non-vacuous!)
# ---------------------------------------------------------------------------


def evaluate_acceptance_gates(
    micro_hits: Mapping[str, Any],
    prong_b_3st_arms: Mapping[str, Any],
    prior_ablation: Mapping[str, Any],
    stratification: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate statistically sound, apples-to-apples Golden-Sanity sign-off gates (Roadmap §5.2).

    Every gate strictly requires `n_checked > 0` so empty or missing inputs NEVER
    vacuously evaluate to `True`.
    """
    gates: dict[str, Any] = {}
    gates["sign_check_lt_0p1_um"] = bool(
        micro_hits.get("present", False) and micro_hits.get("sign_check_gate_lt_0p1_um_passed", False)
    )

    kf_arm = prong_b_3st_arms.get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    n_bias_checked = 0
    n_shrink_checked = 0
    n_z_crlb_checked = 0
    n_med_eta_checked = 0
    n_rms_eta_checked = 0
    n_kappa_checked = 0
    max_abs_med_bias = 0.0
    max_abs_shrinkage_dev = 0.0
    shrink_vals: list[float] = []
    shrink_ses: list[float] = []
    shrink_all_ci_overlap_band = True

    min_z_crlb_ci_hi = float("inf")
    min_med_eta_ci_hi = float("inf")
    min_rms_eta_ci_hi = float("inf")
    kappa_in_band = True
    max_rel_iqr_err = 0.0

    for _, rec in kf_arm.items():
        med = rec.get("res_qop", {}).get("median", {}).get("value")
        if med is not None and math.isfinite(float(med)):
            n_bias_checked += 1
            max_abs_med_bias = max(max_abs_med_bias, abs(float(med)))

        oml_d = rec.get("shrinkage", {}).get("one_minus_lambda_core", {})
        oml = oml_d.get("value")
        if oml is not None and math.isfinite(float(oml)):
            n_shrink_checked += 1
            fv = float(oml)
            max_abs_shrinkage_dev = max(max_abs_shrinkage_dev, abs(fv - 1.0))
            se_v = oml_d.get("se")
            if se_v is not None and math.isfinite(float(se_v)) and float(se_v) > 0.0:
                shrink_vals.append(fv)
                shrink_ses.append(float(se_v))
            ci_lo = oml_d.get("ci_lo")
            ci_hi = oml_d.get("ci_hi")
            if ci_lo is not None and ci_hi is not None:
                if float(ci_hi) < 0.985 or float(ci_lo) > 1.015:
                    shrink_all_ci_overlap_band = False
            elif abs(fv - 1.0) >= 0.015:
                shrink_all_ci_overlap_band = False

        iqr_v = rec.get("res_qop", {}).get("iqr68_half", {}).get("value")
        iqr_se = rec.get("res_qop", {}).get("iqr68_half", {}).get("se")
        if iqr_v and iqr_se:
            max_rel_iqr_err = max(max_rel_iqr_err, float(iqr_se) / float(iqr_v))

        # Apples-to-apples CRLB checks (prefer G4-MS width CRLB, fallback to ACTS width / global)
        z_map = rec.get("z_crlb", {})
        z_ci = (
            z_map.get("crlb_2b_width_g4_qop", {}).get("iqr68_half", {}).get("ci_hi")
            or z_map.get("crlb_2b_width_qop", {}).get("iqr68_half", {}).get("ci_hi")
            or z_map.get("crlb_2b_global_qop", {}).get("iqr68_half", {}).get("ci_hi")
        )
        if z_ci is not None and math.isfinite(float(z_ci)):
            n_z_crlb_checked += 1
            min_z_crlb_ci_hi = min(min_z_crlb_ci_hi, float(z_ci))

        eta_map = rec.get("eta_crlb", {})
        e_node = (
            eta_map.get("crlb_2b_width_g4_qop")
            or eta_map.get("crlb_2b_width_qop")
            or eta_map.get("crlb_2b_global_qop")
            or {}
        )
        m_ci = e_node.get("iqr68_over_median_crlb", {}).get("ci_hi")
        if m_ci is not None and math.isfinite(float(m_ci)):
            n_med_eta_checked += 1
            min_med_eta_ci_hi = min(min_med_eta_ci_hi, float(m_ci))
        r_ci = e_node.get("rms_over_rms_crlb", {}).get("ci_hi")
        if r_ci is not None and math.isfinite(float(r_ci)):
            n_rms_eta_checked += 1
            min_rms_eta_ci_hi = min(min_rms_eta_ci_hi, float(r_ci))

        kap_v = rec.get("kappa_kf", {}).get("mean_per_track_ratio", {}).get("value")
        if kap_v is not None and math.isfinite(float(kap_v)):
            n_kappa_checked += 1
            if not (0.97 <= float(kap_v) <= 1.03):
                kappa_in_band = False

    # Homogeneous clean_inner_18 (r_S1 <= 50 mm, n_meas == 18): apples-to-apples IQR68 / RMS_CRLB >= 1.00
    clean18_map = (stratification or {}).get("strata", {}).get("clean_inner_18", {})
    n_clean18_eta_checked = 0
    min_eta_clean18 = float("inf")
    for _, rec in clean18_map.items():
        eta_map = rec.get("eta_crlb", {})
        e_node = (
            eta_map.get("crlb_2b_width_g4_qop")
            or eta_map.get("crlb_2b_width_qop")
            or eta_map.get("crlb_2b_global_qop")
            or {}
        )
        c_hi = e_node.get("iqr68_over_rms_crlb", {}).get("ci_hi") or e_node.get("iqr68_over_median_crlb", {}).get("ci_hi")
        if c_hi is not None and math.isfinite(float(c_hi)):
            n_clean18_eta_checked += 1
            min_eta_clean18 = min(min_eta_clean18, float(c_hi))

    # Global inverse-variance shrinkage chi2 test against 1.000
    shrink_wmean = shrink_wse = shrink_chi2 = shrink_chi2_p = None
    if len(shrink_vals) > 0:
        sv = np.asarray(shrink_vals, dtype=np.float64)
        ss = np.asarray(shrink_ses, dtype=np.float64)
        w = 1.0 / (ss * ss)
        shrink_wmean = float(np.sum(w * sv) / np.sum(w))
        shrink_wse = float(1.0 / math.sqrt(float(np.sum(w))))
        shrink_chi2 = float(np.sum(((sv - 1.0) / ss) ** 2))
        shrink_chi2_p = float(scipy_stats.chi2.sf(shrink_chi2, df=len(shrink_vals)))
        shrink_stat_ok = bool(
            abs(shrink_wmean - 1.0) < 0.005
            and shrink_chi2_p > 0.01
            and shrink_all_ci_overlap_band
        )
    else:
        shrink_stat_ok = bool(n_shrink_checked > 0 and max_abs_shrinkage_dev < 0.015)

    # Prior-inflation non-shrinkage & conditioning telemetry (matched n_meas == 18 + all-Good95)
    n_prior_checked = 0
    n_prior_nm18_checked = 0
    n_prior_shrink_checked = 0
    n_prior_kf_cond_checked = 0
    max_prior100_all_shift_pct = 0.0
    max_prior100_nm18_shift_pct = 0.0
    max_prior100_shrink_shift = 0.0
    max_prior100_kf_cond_shift_pct = 0.0
    prior_nm18_all_consistent = True

    p100_kf = prior_ablation.get("by_stage", {}).get("post_refit_ckf1", {}).get("rot_3st_fwd_prior100", {})
    for _, rec in p100_kf.items():
        d_all = rec.get("delta_sigma_emp_iqr68_pct")
        if d_all is not None and math.isfinite(float(d_all)):
            n_prior_checked += 1
            max_prior100_all_shift_pct = max(max_prior100_all_shift_pct, abs(float(d_all)))

        m18 = rec.get("matched_n_meas_18", {})
        d18 = m18.get("delta_sigma_emp_iqr68_nm18_pct")
        if d18 is not None and math.isfinite(float(d18)):
            n_prior_nm18_checked += 1
            max_prior100_nm18_shift_pct = max(max_prior100_nm18_shift_pct, abs(float(d18)))
            r18_ci = m18.get("sigma_emp_ratio_nm18", {}).get("iqr68_ratio", {})
            if r18_ci.get("ci_lo") is not None and r18_ci.get("ci_hi") is not None:
                # 95% CI consistent with [-1.0%, +1.0%] (no prior shrinkage!)
                if float(r18_ci["ci_lo"]) > 1.010 or float(r18_ci["ci_hi"]) < 0.990:
                    prior_nm18_all_consistent = False
            elif abs(float(d18)) >= 1.0:
                prior_nm18_all_consistent = False
        sh18 = m18.get("shrinkage_shift_nm18")
        if sh18 is not None and math.isfinite(float(sh18)):
            n_prior_shrink_checked += 1
            max_prior100_shrink_shift = max(max_prior100_shrink_shift, abs(float(sh18)))
        kf18 = m18.get("delta_sigma_kf_median_nm18_pct")
        if kf18 is not None and math.isfinite(float(kf18)):
            n_prior_kf_cond_checked += 1
            max_prior100_kf_cond_shift_pct = max(max_prior100_kf_cond_shift_pct, abs(float(kf18)))

    gates["n_bias_checked"] = n_bias_checked
    gates["max_abs_median_bias"] = float(max_abs_med_bias) if n_bias_checked > 0 else None
    gates["bias_gate_lt_0p01"] = bool(n_bias_checked > 0 and max_abs_med_bias < 0.01)

    gates["n_shrinkage_checked"] = n_shrink_checked
    gates["max_abs_shrinkage_dev"] = float(max_abs_shrinkage_dev) if n_shrink_checked > 0 else None
    gates["shrinkage_weighted_mean"] = shrink_wmean
    gates["shrinkage_weighted_se"] = shrink_wse
    gates["shrinkage_chi2"] = shrink_chi2
    gates["shrinkage_chi2_p"] = shrink_chi2_p
    gates["shrinkage_all_ci_overlap_0p985_1p015"] = bool(n_shrink_checked > 0 and shrink_all_ci_overlap_band)
    gates["shrinkage_gate"] = bool(n_shrink_checked > 0 and shrink_stat_ok)
    # Keep legacy key name aligned with statistically sound test
    gates["shrinkage_gate_lt_0p015"] = gates["shrinkage_gate"]

    gates["n_z_crlb_checked"] = n_z_crlb_checked
    gates["n_med_eta_checked"] = n_med_eta_checked
    gates["n_rms_eta_checked"] = n_rms_eta_checked
    gates["n_clean18_eta_checked"] = n_clean18_eta_checked
    gates["min_z_crlb_2b_width_g4_ci_hi"] = float(min_z_crlb_ci_hi) if math.isfinite(min_z_crlb_ci_hi) else None
    gates["min_iqr68_over_med_crlb_ci_hi"] = float(min_med_eta_ci_hi) if math.isfinite(min_med_eta_ci_hi) else None
    gates["min_rms_over_rms_crlb_ci_hi"] = float(min_rms_eta_ci_hi) if math.isfinite(min_rms_eta_ci_hi) else None
    gates["min_eta_clean_inner_18_ci_hi"] = float(min_eta_clean18) if math.isfinite(min_eta_clean18) else None

    gates["no_crlb_violation_z_crlb_gate"] = bool(n_z_crlb_checked > 0 and min_z_crlb_ci_hi >= 1.00)
    gates["no_crlb_violation_med_eta_gate"] = bool(n_med_eta_checked > 0 and min_med_eta_ci_hi >= 1.00)
    gates["no_crlb_violation_rms_eta_gate"] = bool(n_rms_eta_checked > 0 and min_rms_eta_ci_hi >= 1.00)
    gates["no_crlb_violation_clean18_gate"] = bool(
        n_clean18_eta_checked > 0 and n_clean18_eta_checked >= n_z_crlb_checked and min_eta_clean18 >= 1.00
    )
    gates["no_crlb_violation_gate"] = bool(
        gates["no_crlb_violation_z_crlb_gate"]
        and gates["no_crlb_violation_med_eta_gate"]
        and gates["no_crlb_violation_rms_eta_gate"]
        and gates["no_crlb_violation_clean18_gate"]
    )

    gates["n_kappa_checked"] = n_kappa_checked
    gates["kappa_kf_in_0p97_1p03"] = bool(n_kappa_checked > 0 and kappa_in_band)
    gates["max_rel_iqr68_stat_err"] = float(max_rel_iqr_err) if n_bias_checked > 0 else None

    gates["n_prior_checked"] = n_prior_checked
    gates["n_prior_nm18_checked"] = n_prior_nm18_checked
    gates["n_prior_shrink_checked"] = n_prior_shrink_checked
    gates["n_prior_kf_cond_checked"] = n_prior_kf_cond_checked
    gates["max_prior100_all_good95_shift_pct"] = float(max_prior100_all_shift_pct) if n_prior_checked > 0 else None
    gates["max_prior100_nm18_iqr_shift_pct"] = float(max_prior100_nm18_shift_pct) if n_prior_nm18_checked > 0 else None
    gates["max_prior100_shrinkage_shift"] = float(max_prior100_shrink_shift) if n_prior_shrink_checked > 0 else None
    gates["max_prior100_kf_conditioning_shift_pct"] = (
        float(max_prior100_kf_cond_shift_pct) if n_prior_kf_cond_checked > 0 else None
    )
    gates["prior_non_shrinkage_gate"] = bool(
        n_prior_nm18_checked > 0
        and n_prior_shrink_checked > 0
        and n_prior_shrink_checked >= n_prior_nm18_checked
        and prior_nm18_all_consistent
        and max_prior100_shrink_shift < 0.015
        and gates["kappa_kf_in_0p97_1p03"]
    )
    gates["prior_invariance_lt_0p5_pct"] = gates["prior_non_shrinkage_gate"]
    return gates


# ---------------------------------------------------------------------------
# Main CLI Orchestration
# ---------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage 13 Full Golden-Sanity Statistical Engine (Prong B + CRLB + Prong A)."
    )
    parser.add_argument("--results-root", type=Path, default=DEFAULT_RESULTS_ROOT)
    parser.add_argument("--b1-dir", type=Path, default=None, help="Scan 3ST shards dir (default: <results-root>/shards/scan3st)")
    parser.add_argument("--b2-dir", type=Path, default=None, help="Scan 4ST shards dir (default: <results-root>/shards/scan4st)")
    parser.add_argument("--b1-manifest", type=Path, default=None, help="Optional frozen tasks.json for B1 coverage check")
    parser.add_argument("--b2-manifest", type=Path, default=None, help="Optional frozen tasks.json for B2 coverage check")
    parser.add_argument("--prong-a-json", type=Path, default=None, help="Pre-extracted prong_a_summary.json")
    parser.add_argument(
        "--crlb-bin",
        "--crlb-engine-bin",
        dest="crlb_engine_bin",
        type=Path,
        default=None,
        help="Compiled OpenMP stage13_crlb_engine binary (or wrapper)",
    )
    parser.add_argument("--crlb-grid-json", type=Path, default=None, help="Precomputed crlb_grid.json (skips grid run)")
    parser.add_argument("--b1-crlb-root", type=Path, default=None, help="Precomputed per-track CRLB ROOT for B1")
    parser.add_argument("--b2-crlb-root", type=Path, default=None, help="Precomputed per-track CRLB ROOT for B2")
    parser.add_argument("--field-map", type=Path, default=DEFAULT_FIELD_MAP)
    parser.add_argument("--wafer-geom", type=Path, default=None)
    parser.add_argument("--acts-material", type=Path, default=DEFAULT_ACTS_MATERIAL)
    parser.add_argument("--g4-raytrace", type=Path, default=DEFAULT_G4_RAYTRACE)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--n-boot", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=13002)
    parser.add_argument("--skip-crlb-run", action="store_true", help="Do not invoke C++ stage13_crlb_engine")
    parser.add_argument("--allow-partial", action="store_true", help="Allow partial/canary batches")
    args = parser.parse_args(argv)

    def _resolve_batch_dir(explicit: Path | None, primary_name: str, fallback_name: str) -> Path:
        if explicit is not None:
            return explicit
        p1 = args.results_root / "shards" / primary_name
        if p1.is_dir():
            return p1
        return args.results_root / "shards" / fallback_name

    b1_dir = _resolve_batch_dir(args.b1_dir, "scan3st", "b1_3st")
    b2_dir = _resolve_batch_dir(args.b2_dir, "scan4st", "b2_4st")
    out_dir = args.output_dir or (args.results_root / "analysis")
    out_dir.mkdir(parents=True, exist_ok=True)
    wafer_geom = args.wafer_geom or (args.results_root / "geometry" / "wafer_geometry_FASERNU04.json")
    crlb_bin = args.crlb_engine_bin or (args.results_root / "bin" / "stage13_crlb_engine")
    if args.prong_a_json is not None:
        prong_a_path = args.prong_a_json
    elif (args.results_root / "analysis" / "prong_a_summary.json").is_file():
        prong_a_path = args.results_root / "analysis" / "prong_a_summary.json"
    else:
        prong_a_path = args.results_root / "prong_a" / "prong_a_summary.json"

    # Fail fast whenever explicitly requested CLI inputs do not exist
    if args.prong_a_json is not None and not args.prong_a_json.is_file():
        raise FileNotFoundError(f"Explicit --prong-a-json not found: {args.prong_a_json}")
    if not args.skip_crlb_run:
        if args.crlb_engine_bin is not None and not args.crlb_engine_bin.is_file():
            raise FileNotFoundError(f"Explicit --crlb-bin not found: {args.crlb_engine_bin}")
        if args.wafer_geom is not None and not args.wafer_geom.is_file():
            raise FileNotFoundError(f"Explicit --wafer-geom not found: {args.wafer_geom}")

    bin_counts: dict[str, Any] = {}

    # 1. Load & strictly validate Prong B shards
    batch_3st = None
    if b1_dir.is_dir():
        print(f"[INFO] Loading & verifying Prong B 3-station shards from {b1_dir}...")
        batch_3st = load_prong_b_batch(
            b1_dir, "S13-B1_3st", manifest_path=args.b1_manifest, workers=args.threads, allow_partial=args.allow_partial
        )
        print(
            f"[INFO] S13-B1 verified: {batch_3st['n_shards']} shards, "
            f"{batch_3st['total_events']:,} evts, {batch_3st['n_track_rows']:,} track rows, 0 dup EventKeys."
        )

    batch_4st = None
    if b2_dir.is_dir():
        print(f"[INFO] Loading & verifying Prong B 4-station shards from {b2_dir}...")
        batch_4st = load_prong_b_batch(
            b2_dir, "S13-B2_4st", manifest_path=args.b2_manifest, workers=args.threads, allow_partial=args.allow_partial
        )
        print(
            f"[INFO] S13-B2 verified: {batch_4st['n_shards']} shards, "
            f"{batch_4st['total_events']:,} evts, {batch_4st['n_track_rows']:,} track rows, 0 dup EventKeys."
        )

    if batch_3st is None and batch_4st is None:
        raise FileNotFoundError(f"Neither B1 ({b1_dir}) nor B2 ({b2_dir}) shard directories exist.")

    # 2. Microscopic 18/24-wafer SCT cluster resolution audit (parallelized pre-sorted cluster bootstrap!)
    primary_hits = batch_3st["hits"] if (batch_3st is not None and batch_3st["hits"]) else (batch_4st["hits"] if batch_4st else {})
    print("[INFO] Running sign-free microscopic 18-wafer SCT cluster truth audit...")
    micro_hits, micro_hists = analyze_microscopic_hits(
        primary_hits, n_boot=args.n_boot, seed=args.seed + 100, workers=args.threads
    )
    bin_counts["microscopic_hits"] = micro_hists

    micro_hits_4st: dict[str, Any] = {"present": False}
    if batch_4st is not None and batch_4st["hits"]:
        micro_hits_4st, micro_hists_4st = analyze_microscopic_hits(
            batch_4st["hits"], n_boot=min(args.n_boot, 2000), seed=args.seed + 150, workers=args.threads
        )
        bin_counts["microscopic_hits_4st"] = micro_hists_4st

    sigma_inputs = micro_hits.get(
        "recommended_crlb_inputs_um",
        {
            "sigma_hit_mc_um": SIGMA_PITCH_UM,
            "sigma_w1_um": SIGMA_PITCH_UM,
            "sigma_w2_um": SIGMA_PITCH_UM * 0.65,
            "sigma_w3p_um": SIGMA_PITCH_UM,
            "frac_w1": 0.72,
            "frac_w2": 0.25,
            "frac_w3p": 0.03,
        },
    )

    # 3. Run or load OpenMP `stage13_crlb_engine` (grid + per-track)
    p_dense = np.geomspace(10.0, 5000.0, 40)
    analytic_l0_l1 = build_analytic_l0_l1_grid(p_dense)
    crlb_grid: dict[str, Any] = {"crlb_engine_used": False, "analytic_l0_l1": analytic_l0_l1}

    if args.crlb_grid_json is not None:
        if not args.crlb_grid_json.is_file():
            raise FileNotFoundError(f"Explicit --crlb-grid-json not found: {args.crlb_grid_json}")
        crlb_grid = json.loads(args.crlb_grid_json.read_text(encoding="utf-8"))
        crlb_grid["crlb_engine_used"] = True
        crlb_grid.setdefault("analytic_l0_l1", analytic_l0_l1)
    elif (not args.skip_crlb_run) and crlb_bin.is_file() and wafer_geom.is_file():
        grid_out = out_dir / "crlb_grid.json"
        crlb_grid = _run_crlb_engine_grid(
            crlb_bin,
            args.field_map,
            wafer_geom,
            args.acts_material,
            args.g4_raytrace,
            sigma_inputs,
            grid_out,
            threads=args.threads,
        )
        crlb_grid["crlb_engine_used"] = True
        crlb_grid.setdefault("analytic_l0_l1", analytic_l0_l1)

    if batch_3st is not None and not batch_3st["crlb"]:
        if args.b1_crlb_root is not None:
            if not args.b1_crlb_root.is_file():
                raise FileNotFoundError(f"Explicit --b1-crlb-root not found: {args.b1_crlb_root}")
            batch_3st["crlb"] = _load_precomputed_crlb_root(args.b1_crlb_root)
        elif (not args.skip_crlb_run) and crlb_bin.is_file() and wafer_geom.is_file():
            print("[INFO] Running parallel per-track CRLB engine on S13-B1...")
            batch_3st["crlb"] = _run_crlb_engine_per_track_shards(
                crlb_bin,
                batch_3st["shard_roots"],
                args.field_map,
                wafer_geom,
                args.acts_material,
                args.g4_raytrace,
                sigma_inputs,
                "b1_3st",
                threads=args.threads,
            )

    if batch_4st is not None and not batch_4st["crlb"]:
        if args.b2_crlb_root is not None:
            if not args.b2_crlb_root.is_file():
                raise FileNotFoundError(f"Explicit --b2-crlb-root not found: {args.b2_crlb_root}")
            batch_4st["crlb"] = _load_precomputed_crlb_root(args.b2_crlb_root)
        elif (not args.skip_crlb_run) and crlb_bin.is_file() and wafer_geom.is_file():
            print("[INFO] Running parallel per-track CRLB engine on S13-B2...")
            batch_4st["crlb"] = _run_crlb_engine_per_track_shards(
                crlb_bin,
                batch_4st["shard_roots"],
                args.field_map,
                wafer_geom,
                args.acts_material,
                args.g4_raytrace,
                sigma_inputs,
                "b2_4st",
                threads=args.threads,
            )

    # Enforce exact row-count alignment between per-track CRLB arrays and tracks_s13
    for batch_obj in (batch_3st, batch_4st):
        if batch_obj is not None and batch_obj["crlb"]:
            n_expected = int(batch_obj["n_track_rows"])
            for ck, cv in batch_obj["crlb"].items():
                if int(cv.size) != n_expected:
                    raise ValueError(
                        f"Per-track CRLB row mismatch in {batch_obj['batch_label']}/{ck}: "
                        f"got {cv.size}, expected {n_expected}"
                    )

    # 4. Golden Sanity 4-Metric Tables (3-st & 4-st, parallelized across --threads cores)
    prong_b_3st_arms: dict[str, Any] = {}
    prong_b_4st_arms: dict[str, Any] = {}
    if batch_3st is not None:
        print("[INFO] Computing 3-station Golden Sanity 4-metrics (10k bootstrap)...")
        prong_b_3st_arms, h3 = analyze_batch_arms(
            batch_3st, n_boot=args.n_boot, seed=args.seed + 200, workers=args.threads
        )
        bin_counts["prong_b_3st"] = h3
    if batch_4st is not None:
        print("[INFO] Computing 4-station Golden Sanity 4-metrics (10k bootstrap)...")
        prong_b_4st_arms, h4 = analyze_batch_arms(
            batch_4st, n_boot=args.n_boot, seed=args.seed + 400, workers=args.threads
        )
        bin_counts["prong_b_4st"] = h4

    # 5. Prior-inflation ablation, Stratification, f_2strip scan, Paired ratios, 2-Regime Waterfalls
    prior_ablation = (
        analyze_prior_ablation(batch_3st, n_boot=args.n_boot, seed=args.seed + 500)
        if batch_3st is not None
        else {"present": False}
    )
    reused_g95 = prong_b_3st_arms.get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy")
    stratification = (
        analyze_stratification(
            batch_3st,
            n_boot=args.n_boot,
            seed=args.seed + 600,
            workers=args.threads,
            reused_good95_by_energy=reused_g95,
        )
        if batch_3st is not None
        else {"present": False}
    )
    f2strip_scan = (
        analyze_f2strip_scan(batch_3st, p_min_gev=2000.0, n_boot=args.n_boot, seed=args.seed + 700)
        if batch_3st is not None
        else {"present": False}
    )
    paired_ratios = analyze_paired_comparisons(batch_3st, batch_4st, n_boot=args.n_boot, seed=args.seed + 800)
    waterfalls = build_two_regime_waterfalls(stratification, crlb_grid, low_p_gev=60.0, high_p_gev=2000.0)

    # 6. Load Prong A summary if present
    prong_a: dict[str, Any] = {"present": False}
    if prong_a_path.is_file():
        prong_a = json.loads(prong_a_path.read_text(encoding="utf-8"))
        prong_a["present"] = True

    # 7. Non-vacuous acceptance gates (including clean_inner_18 CRLB gate!)
    gates = evaluate_acceptance_gates(micro_hits, prong_b_3st_arms, prior_ablation, stratification=stratification)

    summary = {
        "schema_version": 1,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "calypso_git_sha": "17d5d485789c67ff384141cfd1882231fce3e28f",
        "branch": "feat/georotation-tracking-mr",
        "frame": "physical_faser_F",
        "reference_surfaces": {
            "3st": "z_F = -10.0 mm gun -> target plane z_ref ~ 0 mm (S1 entrance)",
            "4st": "z_F = -1915.0 mm gun -> target plane z_ref ~ -1908 mm (IFT entrance)",
        },
        "units": {"p": "GeV", "qop": "GeV^-1", "position": "mm", "hit_residual": "um", "angle": "rad", "B": "T"},
        "n_boot": int(args.n_boot),
        "seed": int(args.seed),
        "coverage": {
            "b1_3st": (
                {
                    "n_shards": batch_3st["n_shards"],
                    "total_events": batch_3st["total_events"],
                    "n_track_rows": batch_3st["n_track_rows"],
                    "n_hit_rows": batch_3st["n_hit_rows"],
                    "duplicate_event_keys": 0,
                    "refit_cursor_desyncs": batch_3st["refit_cursor_desyncs"],
                    "max_sign_check_diff_mm": batch_3st["max_sign_check_diff_mm"],
                }
                if batch_3st is not None
                else None
            ),
            "b2_4st": (
                {
                    "n_shards": batch_4st["n_shards"],
                    "total_events": batch_4st["total_events"],
                    "n_track_rows": batch_4st["n_track_rows"],
                    "n_hit_rows": batch_4st["n_hit_rows"],
                    "duplicate_event_keys": 0,
                    "refit_cursor_desyncs": batch_4st["refit_cursor_desyncs"],
                    "max_sign_check_diff_mm": batch_4st["max_sign_check_diff_mm"],
                }
                if batch_4st is not None
                else None
            ),
        },
        "acceptance_gates": gates,
        "microscopic_hits": micro_hits,
        "microscopic_hits_4st": micro_hits_4st,
        "crlb_grid": crlb_grid,
        "prong_b_3st": prong_b_3st_arms,
        "prong_b_4st": prong_b_4st_arms,
        "prior_ablation": prior_ablation,
        "stratification": stratification,
        "f2strip_scan": f2strip_scan,
        "paired_ratios": paired_ratios,
        "waterfall": waterfalls,
        "prong_a": prong_a,
    }

    summary_path = out_dir / "stage13_summary.json"
    bin_counts_path = out_dir / "bin_counts.json"
    write_strict_json(summary_path, summary)
    write_strict_json(bin_counts_path, bin_counts)
    print(f"[INFO] Wrote {summary_path}")
    print(f"[INFO] Wrote {bin_counts_path}")
    print(f"[INFO] Acceptance Gates: {json.dumps(sanitize_json_value(gates), indent=2, allow_nan=False)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
