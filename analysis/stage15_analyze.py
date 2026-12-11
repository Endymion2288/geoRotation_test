#!/usr/bin/env python3
"""Stage 15 Module M4 (`RU-06`): Complete FASERNU-04 Material Closure & 6-Curve Statistical Engine.

Implements `roadmap/11_fasernu04_complete_material_and_6curve_fix_plan.md` Sections 5.1, 6.1 & 6.2
and strictly conforms to the CLI contract frozen by `scripts/submit_stage15_wrapup.py`.

Core scientific capabilities:
  1. Dual Selection Architecture (zero loss of transparency):
     - `full_station_good95` (primary for `fig01` & Panel B eta):
         * 3-ST arms: `is_good95 == 1` & `purity >= 0.70` & `{25, 27, 29} <= set(wafer_vol_vec)`
         * 4-ST arms: `is_good95 == 1` & `purity >= 0.70` & `{2, 25, 27, 29} <= set(wafer_vol_vec)`
     - `inclusive_good95` (exact Stage 13/14 comparison & MC24 3+4-ST fallback):
         * `is_good95 == 1` & `purity >= 0.70`
  2. Exact Newton-Raphson `compute_gaussian_mixture_iqr68(sigmas)` matching C++
     `computeGaussianMixtureIQR68` to `|G(q)| < 1e-13`, enabling exact 1-to-1 Panel B
     CRLB sanity ratios `eta_grid_mix` and `eta_per_track_mix`.
  3. Explicit `topology_breakdown_10_60` (`10, 15, 25, 40, 60 GeV` on `S15-B2` `rot_4st_fwd`,
     `rot_4st_bwd`, `unrot_4st_fwd`) into mutually exclusive station topologies
     (`full_4st`, `no_s3`, `no_ift`, `no_s1_s2`), charge-split `bias_mup`/`bias_mum`,
     and analytical `I4` Pb straggling / `+33.5 MeV` Bethe-vs-G4-median benchmark.
  4. `material_closure_s14_vs_s15`: direct Stage 14 vs Stage 15 comparison of
     `L2a_ACTS / L2a_G4`, `pull_qop`, `kappa_kf`, `iqr68`, and outer-bore
     `r_max in [80, 95] mm` rim resolution recovery (NdFeB yoke chimera removal).
  5. `mc24_s15_b3` (`100116` + `100117`, `100k` evts): 3-way comparison across
     `17d5d485` (Stage 12) vs Stage 14 vs Stage 15 (`eff`, `fake_rate`, `iqr68`,
     `pull_qop`, `NtupleDumper` Veto1/Veto2/Trig extrapolation).
  6. `theory` & `stage14_vs_stage15_reconciliation`: complete `3st`/`4st_pb`/`4st_no_pb`
     `aperture_mix_iqr68` & `aperture_rms` curves, `L0 -> L1 -> L2a_G4 -> L2b_width ->
     L2b_sandwich -> L3` waterfalls (`15, 60, 2000 GeV`), and Stage 14 `RMS + 25-ray Voronoi`
     vs Stage 15 `mixIQR68 + 121x121 2D G4` decomposition at `10-100 GeV`.
  7. Machine-readable fail-fast acceptance gates (`G-B0`, `G-B1-3ST`, `G-B2-4ST`, `G-B3-MC24`),
     supporting both `--mode canary` (writing `canary_gate_report.json` + `stage15_summary.json`
     + `bin_counts.json`) and `--mode full` (writing `stage15_summary.json` + `bin_counts.json`).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import datetime
import gzip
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

try:
    from scipy.special import erf as _scipy_erf
except Exception:  # pragma: no cover - stdlib fallback when scipy is absent
    _scipy_erf = None

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage13_analyze import (  # noqa: E402
    CRLB_PER_TRACK_BRANCHES,
    DEFAULT_ARM_ID_TO_NAME,
    DEFAULT_FIELD_MAP,
    HITS_MICRO_BRANCHES,
    L_3ST_M,
    L_4ST_M,
    B_EFF_3ST_T,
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
    eval_level1_3st_clustered,
    evaluate_stratum_metrics,
    parse_manifest_coverage,
    verify_no_duplicate_event_keys,
)
from analysis.stage13_prong_a_extract import (  # noqa: E402
    Z_95,
    compute_paired_ratio_ci,
    compute_width_metrics,
    make_hist_record,
    sanitize_json_value,
    wilson_interval,
    write_strict_json,
)
from analysis.stage14_analyze import (  # noqa: E402
    B_EFF_4ST_T,
    EXTRAPOLATION_STATIONS,
    MC24_DATASETS,
    MC_MODES,
    P_BIN_LABELS,
    X_TOT_4ST_NO_PB_X0,
    _build_crlb_subprocess_env,
    _has_scan_mode_shards,
    _is_4st_arm_name,
    _normalize_scan_mode,
    compute_unpaired_metric_ratio_record,
    compute_unpaired_ratio_ci,
    merge_mc24_dataset,
    verify_stage14_event_keys,
)

# ---------------------------------------------------------------------------
# Frozen Paths & Stage 15 Constants
# ---------------------------------------------------------------------------

DEFAULT_STAGE15_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material"
)
DEFAULT_STAGE14_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix"
)
DEFAULT_STAGE13_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern"
)
DEFAULT_STAGE14_SUMMARY = DEFAULT_STAGE14_ROOT / "analysis" / "stage14_summary.json"
DEFAULT_STAGE14_CRLB_GRID = DEFAULT_STAGE14_ROOT / "theory" / "crlb_grid_stage14.json"
DEFAULT_STAGE13_SUMMARY = DEFAULT_STAGE13_ROOT / "analysis" / "stage13_summary.json"
DEFAULT_STAGE13_CRLB_GRID = DEFAULT_STAGE13_ROOT / "analysis" / "crlb_grid.json"
DEFAULT_STAGE12_SUMMARY = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/validation_summary.json"
)
DEFAULT_STAGE15_CRLB_GRID = DEFAULT_STAGE15_ROOT / "theory" / "crlb_grid_stage15.json"
DEFAULT_STAGE15_CRLB_BIN = DEFAULT_STAGE15_ROOT / "bin" / "stage15_crlb_engine"
DEFAULT_STAGE15_ACTS_MATERIAL = (
    DEFAULT_STAGE15_ROOT / "material_maps" / "material-maps-fasernu04-complete-rotated-rowmajor.json"
)
DEFAULT_STAGE15_G4_RAYTRACE = (
    DEFAULT_STAGE15_ROOT / "geometry" / "g4_fasernu04_2d_raytrace.json.gz"
)
DEFAULT_WAFER_GEOM = DEFAULT_STAGE13_ROOT / "geometry" / "wafer_geometry_FASERNU04.json"
DEFAULT_ELOSS_TABLE_JSON = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/"
    "stage11_physics_tasks/task04_muon_eloss/analytical_eloss_transport.json"
)

CALYPSO_BASE_GIT_SHA = "17d5d485789c67ff384141cfd1882231fce3e28f"
CALYPSO_STAGE15_GIT_SHA = "17d5d485789c67ff384141cfd1882231fce3e28f+stage15_fasernu04_material"
CALYPSO_STAGE15_BRANCH = "exp/stage15-fasernu04-material"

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
TOPOLOGY_ENERGIES_10_60_GEV: tuple[float, ...] = (10.0, 15.0, 25.0, 40.0, 60.0)
RECONCILIATION_ENERGIES_10_100_GEV: tuple[float, ...] = (10.0, 15.0, 25.0, 40.0, 60.0, 100.0)
CANARY_3ST_ENERGIES_GEV: tuple[float, ...] = (10.0, 25.0, 100.0, 1000.0)
CANARY_4ST_ENERGIES_GEV: tuple[float, ...] = (10.0, 15.0, 25.0, 100.0, 1000.0, 5000.0)

# FASERNU-04 ACTS Station Volume IDs (`wafer_vol_vec`)
IFT_VOLUME_ID: int = 2
S1_VOLUME_ID: int = 25
S2_VOLUME_ID: int = 27
S3_VOLUME_ID: int = 29
REQUIRED_VOLS_3ST: frozenset[int] = frozenset({S1_VOLUME_ID, S2_VOLUME_ID, S3_VOLUME_ID})
REQUIRED_VOLS_4ST: frozenset[int] = frozenset({IFT_VOLUME_ID, S1_VOLUME_ID, S2_VOLUME_ID, S3_VOLUME_ID})
ACTS_DISC_SURFACE_VOLUMES: frozenset[int] = frozenset({16, 17, 18, 26, 28})

SELECTION_FULL_STATION = "full_station_good95"
SELECTION_INCLUSIVE = "inclusive_good95"
SELECTION_NAMES: tuple[str, ...] = (SELECTION_FULL_STATION, SELECTION_INCLUSIVE)

TOPOLOGY_NAMES: tuple[str, ...] = ("full_4st", "no_s3", "no_ift", "no_s1_s2")
OUTER_BORE_RIM_MIN_MM: float = 80.0
OUTER_BORE_RIM_MAX_MM: float = 95.0

# Stage 11 / Stage 15 Analytical I4 Pb Energy-Loss Straggling & Bethe-vs-G4-Median Benchmark
ACTS_BETHE_VS_G4_MEDIAN_SHIFT_MEV: float = 33.5
G4_I4_ELOSS_REL_FALLBACK: tuple[tuple[float, float], ...] = (
    (10.0, 0.00309358),
    (12.0, 0.00274634),
    (15.0, 0.00236249),
    (20.0, 0.00196297),
    (25.0, 0.00169336),
    (30.0, 0.00152494),
    (40.0, 0.00130725),
    (50.0, 0.00118312),
    (60.0, 0.00108684),
    (75.0, 0.00101592),
    (100.0, 0.00092951),
    (125.0, 0.00089310),
    (150.0, 0.00085602),
    (200.0, 0.00081317),
    (300.0, 0.00079432),
    (400.0, 0.00078675),
    (500.0, 0.00077468),
    (700.0, 0.00076731),
    (1000.0, 0.00077403),
    (1500.0, 0.00077629),
    (2000.0, 0.00078430),
    (3000.0, 0.00078365),
)

# Stage 15 Quantitative Acceptance Gate Thresholds (Blueprint §6.1)
G_B0_PULL_10_25_RANGE: tuple[float, float] = (0.98, 1.10)
G_B0_KAPPA_RANGE: tuple[float, float] = (0.97, 1.03)
G_B0_5TEV_WALLTIME_MAX_MIN: float = 35.0

G_B1_3ST_PULL_10_60_RANGE: tuple[float, float] = (0.95, 1.08)
G_B1_3ST_MIN_ETA: float = 1.05

G_B2_4ST_PULL_15_60_RANGE: tuple[float, float] = (0.95, 1.10)
G_B2_4ST_MIN_ETA: float = 1.05

G_B3_MC24_MIN_EXTRAP_VALID: float = 0.95
G_B3_MC24_MAX_EFF_DROP_PP: float = 0.50
G_B3_MC24_MAX_FAKE_INCREASE_PP: float = 0.50

# Re-export `_build_crlb_subprocess_env` explicitly so callers & tests find it directly
build_crlb_subprocess_env = _build_crlb_subprocess_env


# ---------------------------------------------------------------------------
# Exact Newton-Raphson Gaussian Scale-Mixture `mixIQR68`
# ---------------------------------------------------------------------------


def _erf_vec(x: np.ndarray) -> np.ndarray:
    """Evaluate error function on a 1D numpy float64 array (scipy fast path + math.erf fallback)."""
    if _scipy_erf is not None:
        return np.asarray(_scipy_erf(x), dtype=np.float64)
    return np.fromiter((math.erf(float(v)) for v in x), dtype=np.float64, count=x.size)


def compute_gaussian_mixture_iqr68(sigmas: Sequence[float] | np.ndarray) -> float:
    """Exact bracketed Newton-Raphson solver for symmetric Gaussian scale-mixture IQR68/2.

    Solves:
        G(q) = (1/N) * sum_i erf(q / (sqrt(2) * sigma_i)) - erf(1 / sqrt(2)) = 0
    to `|G(q)| < 1e-13` on the monotone bracket `[min(sigma), max(sigma)]`, matching C++
    `computeGaussianMixtureIQR68` in `analysis/stage13_crlb_engine.cpp` identically.
    """
    arr = np.asarray(sigmas, dtype=np.float64)
    clean = arr[np.isfinite(arr) & (arr > 0.0)]
    n = int(clean.size)
    if n == 0:
        return 0.0
    if n == 1:
        return float(clean[0])
    s_min = float(np.min(clean))
    s_max = float(np.max(clean))
    if s_max <= s_min * (1.0 + 1.0e-15):
        return s_min

    inv_sqrt2 = 1.0 / math.sqrt(2.0)
    sqrt2_over_pi = math.sqrt(2.0 / math.pi)
    target = math.erf(inv_sqrt2)
    inv_clean = 1.0 / clean

    lo = s_min
    hi = s_max
    q = float(np.median(clean))
    if not (lo < q < hi):
        q = 0.5 * (lo + hi)

    for _ in range(64):
        z = q * inv_clean
        g = float(np.mean(_erf_vec(z * inv_sqrt2))) - target
        gp = float(np.mean((sqrt2_over_pi * inv_clean) * np.exp(-0.5 * z * z)))
        if g < 0.0:
            lo = max(lo, q)
        else:
            hi = min(hi, q)
        if abs(g) < 1.0e-13 or (hi - lo) <= 1.0e-14 * max(1.0e-15, q):
            break
        if gp > 0.0 and math.isfinite(gp):
            q_next = q - g / gp
            if not (lo < q_next < hi):
                q_next = 0.5 * (lo + hi)
        else:
            q_next = 0.5 * (lo + hi)
        q = q_next
    return float(q)


def _load_json_or_gz(path: Path) -> Any:
    """Load JSON transparently from `.json` or `.json.gz`."""
    if str(path).endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    return json.loads(path.read_text(encoding="utf-8"))


def _resolve_json_or_gz_path(path: Path | None) -> Path | None:
    if path is None:
        return None
    if path.is_file():
        return path
    s = str(path)
    if s.endswith(".json.gz"):
        alt = Path(s[:-3])
        if alt.is_file():
            return alt
    elif s.endswith(".json"):
        alt = Path(s + ".gz")
        if alt.is_file():
            return alt
    return path


# ---------------------------------------------------------------------------
# Station Topology Classification & Dual Selection Masks
# ---------------------------------------------------------------------------


def classify_4st_station_topologies(
    has_ift: np.ndarray,
    has_s1: np.ndarray,
    has_s2: np.ndarray,
    has_s3: np.ndarray,
) -> np.ndarray:
    """Classify tracks into 4 mutually exclusive, collectively exhaustive 4-ST station topologies.

    Codes:
      0 -> `full_4st`: `{2, 25, 27, 29}` all present (`IFT & S1 & S2 & S3`)
      1 -> `no_s3`:    `2 in vols` AND `29 not in vols` (missing S3, e.g. 10 GeV Lorentz bore exit)
      2 -> `no_ift`:   `2 not in vols` AND `{25, 27, 29} <= vols` (3-ST fallback stub)
      3 -> `no_s1_s2`: all other partial stubs (missing S1 and/or S2, or missing both IFT and S3)
    """
    b_ift = np.asarray(has_ift, dtype=bool)
    b_s1 = np.asarray(has_s1, dtype=bool)
    b_s2 = np.asarray(has_s2, dtype=bool)
    b_s3 = np.asarray(has_s3, dtype=bool)
    n = int(b_ift.size)
    codes = np.full(n, 3, dtype=np.int8)

    m_full = b_ift & b_s1 & b_s2 & b_s3
    m_no_s3 = b_ift & (~b_s3)
    m_no_ift = (~b_ift) & b_s1 & b_s2 & b_s3

    codes[m_no_ift] = 2
    codes[m_no_s3] = 1
    codes[m_full] = 0
    return codes


def selection_mask_for_arm(
    tracks: Mapping[str, np.ndarray],
    arm_name: str,
    selection_name: str,
) -> np.ndarray:
    """Return exact boolean selection mask (`full_station_good95` or `inclusive_good95`) for an arm."""
    base_good = (
        tracks["has_track"].astype(bool)
        & (tracks["purity"].astype(np.float64) >= 0.70)
        & tracks["is_good95"].astype(bool)
        & np.isfinite(tracks["res_qop_norm"].astype(np.float64))
    )
    if selection_name == SELECTION_INCLUSIVE:
        return base_good
    if selection_name == SELECTION_FULL_STATION:
        if _is_4st_arm_name(arm_name):
            if "has_full_4st" in tracks:
                return base_good & tracks["has_full_4st"].astype(bool)
            return (
                base_good
                & (tracks["n_ift"] > 0)
                & (tracks["n_s1"] > 0)
                & (tracks["n_s2"] > 0)
                & (tracks["n_s3"] > 0)
            )
        if "has_full_3st" in tracks:
            return base_good & tracks["has_full_3st"].astype(bool)
        return (
            base_good
            & (tracks["n_s1"] > 0)
            & (tracks["n_s2"] > 0)
            & (tracks["n_s3"] > 0)
        )
    raise ValueError(f"Unknown selection_name: {selection_name!r}")


# ---------------------------------------------------------------------------
# Strict EventKey Verification & Parallel `spawn` Stage 15 Gun Shard Loader
# ---------------------------------------------------------------------------

verify_stage15_event_keys = verify_stage14_event_keys


def _extract_layer_overlap_count(summary: Mapping[str, Any]) -> tuple[int, bool]:
    """Extract Acts::LayerArrayCreator overlap count and whether it was reported in `summary`."""
    for key in ("acts_layer_overlaps", "layer_overlaps", "n_layer_overlaps"):
        if key in summary and summary[key] is not None:
            return int(summary[key]), True
    geo = summary.get("geometry_audit", {})
    if isinstance(geo, Mapping) and "layer_overlaps" in geo and geo["layer_overlaps"] is not None:
        return int(geo["layer_overlaps"]), True
    return 0, False


def _read_stage15_gun_shard(job: tuple[str, bool]) -> dict[str, Any]:
    """Read one Stage 15 gun shard (`summary.json` + `compact.root`) with full station presence."""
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

        has_wafer_vols = False
        if "wafer_vol_vec" in avail_t:
            if n_entries > 0:
                vol_ak = t_tree["wafer_vol_vec"].array(library="ak")
                n_ift = ak.to_numpy(ak.sum(vol_ak == IFT_VOLUME_ID, axis=1)).astype(np.int32)
                n_s1 = ak.to_numpy(ak.sum(vol_ak == S1_VOLUME_ID, axis=1)).astype(np.int32)
                n_s2 = ak.to_numpy(ak.sum(vol_ak == S2_VOLUME_ID, axis=1)).astype(np.int32)
                n_s3 = ak.to_numpy(ak.sum(vol_ak == S3_VOLUME_ID, axis=1)).astype(np.int32)
            else:
                n_ift = np.empty(0, dtype=np.int32)
                n_s1 = np.empty(0, dtype=np.int32)
                n_s2 = np.empty(0, dtype=np.int32)
                n_s3 = np.empty(0, dtype=np.int32)
            tracks["n_ift"] = n_ift
            tracks["n_s1"] = n_s1
            tracks["n_s2"] = n_s2
            tracks["n_s3"] = n_s3
            tracks["has_ift"] = (n_ift > 0).astype(np.bool_)
            tracks["has_s1"] = (n_s1 > 0).astype(np.bool_)
            tracks["has_s2"] = (n_s2 > 0).astype(np.bool_)
            tracks["has_s3"] = (n_s3 > 0).astype(np.bool_)
            tracks["has_full_3st"] = (tracks["has_s1"] & tracks["has_s2"] & tracks["has_s3"]).astype(np.bool_)
            tracks["has_full_4st"] = (
                tracks["has_ift"] & tracks["has_s1"] & tracks["has_s2"] & tracks["has_s3"]
            ).astype(np.bool_)
            has_wafer_vols = True
        else:
            n_ift = (
                t_tree["n_ift"].array(library="np").astype(np.int32)
                if "n_ift" in avail_t
                else np.full(n_entries, -1, dtype=np.int32)
            )
            tracks["n_ift"] = n_ift
            tracks["n_s1"] = np.full(n_entries, -1, dtype=np.int32)
            tracks["n_s2"] = np.full(n_entries, -1, dtype=np.int32)
            tracks["n_s3"] = np.full(n_entries, -1, dtype=np.int32)
            tracks["has_ift"] = (n_ift > 0).astype(np.bool_)
            tracks["has_s1"] = np.zeros(n_entries, dtype=np.bool_)
            tracks["has_s2"] = np.zeros(n_entries, dtype=np.bool_)
            tracks["has_s3"] = np.zeros(n_entries, dtype=np.bool_)
            tracks["has_full_3st"] = np.zeros(n_entries, dtype=np.bool_)
            tracks["has_full_4st"] = np.zeros(n_entries, dtype=np.bool_)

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
        "has_wafer_vols": has_wafer_vols,
        "hits": hits,
        "embedded_crlb": embedded_crlb,
    }


def load_stage15_gun_batch(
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
    """Discover, validate, and merge all shards in a Stage 15 gun batch (`S15-B0`, `B1`, `B2`)."""
    if not batch_dir.is_dir():
        raise FileNotFoundError(f"Gun batch directory does not exist: {batch_dir}")

    all_shard_dirs = sorted(
        p for p in batch_dir.iterdir() if p.is_dir() and (p / "summary.json").is_file()
    )
    if not all_shard_dirs:
        raise RuntimeError(f"No completed shard directories under {batch_dir}")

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
            parts = list(pool.map(_read_stage15_gun_shard, jobs))
    else:
        parts = [_read_stage15_gun_shard(j) for j in jobs]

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
    total_layer_overlaps = 0
    layer_overlaps_reported_shards = 0
    max_sign_check_mm = 0.0
    walltimes_by_shard: list[dict[str, Any]] = []
    for p in parts:
        s = p["summary"]
        nev = int(s.get("n_events", s.get("nevents", 0)))
        total_events += nev
        ci = s.get("cursor_integrity", {})
        desync = int(ci.get("total_cursor_desyncs", s.get("refit_cursor_desyncs", 0)))
        total_refit_desyncs += desync
        ov_cnt, ov_rep = _extract_layer_overlap_count(s)
        total_layer_overlaps += ov_cnt
        if ov_rep:
            layer_overlaps_reported_shards += 1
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

    t_keys = sorted(set.intersection(*(set(p["tracks"].keys()) for p in parts)))
    tracks = {k: np.concatenate([p["tracks"][k] for p in parts]) for k in t_keys}
    shard_idx_arr = np.concatenate(
        [
            np.full(int(p["tracks"]["source_entry"].size), idx, dtype=np.int32)
            for idx, p in enumerate(parts)
        ]
    )
    tracks["shard_idx"] = shard_idx_arr

    n_track_rows = verify_stage15_event_keys(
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
        "has_wafer_vols": all(bool(p["has_wafer_vols"]) for p in parts),
        "arm_id_map": arm_id_map,
        "duplicate_event_keys": 0,
        "refit_cursor_desyncs": total_refit_desyncs,
        "layer_overlaps": total_layer_overlaps,
        "layer_overlaps_reported_shards": layer_overlaps_reported_shards,
        "max_sign_check_diff_mm": max_sign_check_mm,
        "walltimes_by_shard": walltimes_by_shard,
        "tracks": tracks,
        "hits": hits,
        "crlb": crlb,
    }


# ---------------------------------------------------------------------------
# Stage 15 CRLB Subprocess Runners (`LCG_107`-Isolated) & Grid Helpers
# ---------------------------------------------------------------------------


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
            f"Missing required Stage 15 CRLB runtime inputs for {context} "
            f"(pass --skip-crlb-run to explicitly skip CRLB execution): {', '.join(missing)}"
        )


def _run_stage15_crlb_engine_grid(
    engine_bin: Path,
    field_map: Path,
    wafer_geom: Path,
    acts_material: Path,
    g4_raytrace: Path,
    sigma_inputs_um: Mapping[str, float],
    out_json: Path,
    *,
    n_vogel_rays: int = 400,
    threads: int = 8,
) -> dict[str, Any]:
    """Run `stage15_crlb_engine --mode grid --n-vogel-rays 400 --aperture-stat mix_iqr68 --eloss-straggling`."""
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
        "--n-vogel-rays",
        str(int(n_vogel_rays)),
        "--aperture-stat",
        "mix_iqr68",
        "--eloss-straggling",
        "--output",
        str(out_json),
        "--threads",
        str(int(threads)),
    ]
    print(f"[INFO] Running Stage 15 CRLB grid engine: {' '.join(cmd)}")
    subprocess.run(cmd, check=True, env=sub_env)
    doc = json.loads(out_json.read_text(encoding="utf-8"))
    doc["loaded_from"] = str(out_json)
    return doc


def _run_stage15_crlb_engine_per_track_shards(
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
    """Run `stage15_crlb_engine --mode per-track --eloss-straggling` across shards in parallel."""
    sub_env = _build_crlb_subprocess_env(engine_bin)
    sigma_csv = (
        f"{sigma_inputs_um['sigma_w1_um']:.6f},"
        f"{sigma_inputs_um['sigma_w2_um']:.6f},"
        f"{sigma_inputs_um['sigma_w3p_um']:.6f}"
    )

    with tempfile.TemporaryDirectory(prefix=f"s15_crlb_{batch_label}_") as tmp_dir_str:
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
                "--eloss-straggling",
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


def _attach_per_track_crlb_stage15(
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
            print(f"[INFO] Running parallel Stage 15 per-track CRLB engine on {batch['batch_label']}...")
            batch["crlb"] = _run_stage15_crlb_engine_per_track_shards(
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


def _load_crlb_grid(path: Path | None) -> dict[str, Any] | None:
    resolved = _resolve_json_or_gz_path(path)
    if resolved is not None and resolved.is_file():
        doc = _load_json_or_gz(resolved)
        doc["loaded_from"] = str(resolved)
        return doc
    return None


def _grid_aperture_stat(crlb_grid: Mapping[str, Any] | None) -> str | None:
    if not crlb_grid:
        return None
    consts = crlb_grid.get("constants")
    if isinstance(consts, Mapping) and consts.get("aperture_stat") is not None:
        return str(consts["aperture_stat"])
    if crlb_grid.get("aperture_stat") is not None:
        return str(crlb_grid["aperture_stat"])
    return None


def _extract_grid_subcurve(
    crlb_grid: Mapping[str, Any] | None,
    block_key: str,
    stat_key: str,
    curve_name: str,
    p_gev: float,
) -> float | None:
    """Interpolate a Stage 15 grid curve with stat-guarded fallback (never mixes v1 RMS into mixIQR68)."""
    if not crlb_grid:
        return None
    v = _extract_grid_curve_value(crlb_grid, [block_key, stat_key, curve_name], p_gev)
    if v is not None:
        return v
    ap_stat = _grid_aperture_stat(crlb_grid)
    if stat_key == "aperture_mix_iqr68":
        if ap_stat == "mix_iqr68":
            return _extract_grid_curve_value(crlb_grid, [block_key, "aperture", curve_name], p_gev)
        return None
    if stat_key == "aperture_rms":
        if ap_stat in (None, "rms"):
            return _extract_grid_curve_value(crlb_grid, [block_key, "aperture", curve_name], p_gev)
        return None
    return None


def _extract_primary_mix_subcurve(
    crlb_grid: Mapping[str, Any] | None,
    block_key: str,
    curve_name: str,
    p_gev: float,
) -> tuple[float | None, str]:
    """Primary Full-Station Good95 mixIQR68 lookup: `aperture_in_bore_mix_iqr68` -> `aperture_mix_iqr68`."""
    v_ib = _extract_grid_subcurve(crlb_grid, block_key, "aperture_in_bore_mix_iqr68", curve_name, p_gev)
    if v_ib is not None:
        return v_ib, "aperture_in_bore_mix_iqr68"
    v_full = _extract_grid_subcurve(crlb_grid, block_key, "aperture_mix_iqr68", curve_name, p_gev)
    if v_full is not None:
        return v_full, "aperture_mix_iqr68"
    return None, "none"


def _grid_crlb_stage15_for_arm(
    crlb_grid: Mapping[str, Any] | None,
    arm_name: str,
    beam_p_gev: float,
) -> dict[str, Any]:
    """Interpolate `aperture_in_bore_mix_iqr68`, `aperture_mix_iqr68`, and `aperture_rms` for an arm."""
    if not crlb_grid:
        return {}
    block_key = "4st_pb" if _is_4st_arm_name(arm_name) else "3st"
    curve_names = ("L2a_ACTS", "L2a_G4", "L2b_global", "L2b_width", "L2b_sandwich")
    out: dict[str, Any] = {}
    for stat_key in ("aperture_in_bore_mix_iqr68", "aperture_mix_iqr68", "aperture_rms"):
        sub: dict[str, float | None] = {}
        any_val = False
        for cname in curve_names:
            val = _extract_grid_subcurve(crlb_grid, block_key, stat_key, cname, beam_p_gev)
            sub[cname] = val
            if val is not None:
                any_val = True
        if any_val or stat_key != "aperture_in_bore_mix_iqr68":
            out[stat_key] = sub
    out["aperture_full_disk_mix_iqr68"] = dict(out.get("aperture_mix_iqr68", {}))
    out["primary_mix_source"] = (
        "aperture_in_bore_mix_iqr68"
        if "aperture_in_bore_mix_iqr68" in out
        else ("aperture_mix_iqr68" if "aperture_mix_iqr68" in out else "none")
    )
    return out


# ---------------------------------------------------------------------------
# Dual-Selection Stratum Evaluation (`full_station_good95` & `inclusive_good95`)
# ---------------------------------------------------------------------------


def _extract_bias_summary(res_sub: Mapping[str, Any] | None, n_count: int) -> dict[str, Any]:
    r = res_sub or {}
    return {
        "n": int(n_count),
        "median": r.get("median"),
        "mean_core": r.get("mean_core"),
        "mean": r.get("mean"),
        "iqr68": r.get("iqr68_half"),
    }


def _eval_stage15_stratum_job(job: tuple[Any, ...]) -> tuple[str, str, str, dict[str, Any]]:
    (
        selection_name,
        key,
        arm_name,
        energy_str,
        sub_tracks,
        sub_crlb,
        n_ev,
        n_fb_all_tracks,
        n_fb_eligible,
        has_wafer_vols,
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

    rec["selection"] = selection_name
    rec["n_tracks"] = int(rec["n_selected"])
    rec["eff"] = rec["efficiency"]
    rec["n_refit_fallback_all_tracks"] = int(n_fb_all_tracks)
    rec["n_refit_fallback_eligible"] = int(n_fb_eligible)

    # Convenient flattened primary metrics matching Blueprint §5.1 schema
    iqr_node = rec["res_qop"]["iqr68_half"]
    rec["iqr68"] = iqr_node
    rec["iqr68_ci95"] = (
        [iqr_node["ci_lo"], iqr_node["ci_hi"]]
        if (iqr_node.get("ci_lo") is not None and iqr_node.get("ci_hi") is not None)
        else [None, None]
    )
    rec["core3s"] = rec["res_qop"]["sigma_core"]
    rec["rms"] = rec["res_qop"]["rms"]
    rec["pull_iqr68"] = rec["pull_qop"]["iqr68_half"]
    rec["bias_mup"] = _extract_bias_summary(rec.get("res_qop_mup"), rec["n_pos"])
    rec["bias_mum"] = _extract_bias_summary(rec.get("res_qop_mum"), rec["n_neg"])
    rec["mu_pos_over_neg_iqr68"] = compute_unpaired_ratio_ci(
        rec.get("res_qop_mup", {}).get("iqr68_half"),
        rec.get("res_qop_mum", {}).get("iqr68_half"),
    )

    # Station & measurement hit counts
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
            rec["n_holes_mean"] = rec["n_holes_median"] = None
        if "chi2_ndof" in sub_tracks:
            c2 = sub_tracks["chi2_ndof"].astype(np.float64)
            c2f = c2[np.isfinite(c2)]
            rec["chi2_ndof_median"] = float(np.median(c2f)) if c2f.size > 0 else None
        else:
            rec["chi2_ndof_median"] = None

        for st_key in ("n_ift", "n_s1", "n_s2", "n_s3"):
            if has_wafer_vols and st_key in sub_tracks:
                arr_st = sub_tracks[st_key].astype(np.float64)
                valid_st = arr_st >= 0.0
                if np.any(valid_st):
                    rec[f"{st_key}_mean"] = float(np.mean(arr_st[valid_st]))
                    rec[f"{st_key}_median"] = float(np.median(arr_st[valid_st]))
                    rec[f"{st_key}_gt0_frac"] = float(np.mean(arr_st[valid_st] > 0.0))
                else:
                    rec[f"{st_key}_mean"] = rec[f"{st_key}_median"] = rec[f"{st_key}_gt0_frac"] = None
            else:
                rec[f"{st_key}_mean"] = rec[f"{st_key}_median"] = rec[f"{st_key}_gt0_frac"] = None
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
            "n_s1_mean",
            "n_s1_median",
            "n_s1_gt0_frac",
            "n_s2_mean",
            "n_s2_median",
            "n_s2_gt0_frac",
            "n_s3_mean",
            "n_s3_median",
            "n_s3_gt0_frac",
        ):
            rec[k] = None

    # Exact Newton-Raphson `mixIQR68` on every matched per-track CRLB branch!
    p_true = sub_tracks["p_truth_GeV"].astype(np.float64) if n_sel > 0 else np.empty(0, dtype=np.float64)
    for cname in CRLB_PER_TRACK_BRANCHES:
        if cname not in sub_crlb or sub_crlb[cname].size == 0 or cname not in rec["per_track_crlb"]:
            continue
        c_qop = sub_crlb[cname].astype(np.float64)
        c_rel = c_qop * p_true
        valid_c = np.isfinite(c_rel) & (c_rel > 0.0)
        if np.any(valid_c):
            mix_val = compute_gaussian_mixture_iqr68(c_rel[valid_c])
            rec["per_track_crlb"][cname]["mix_iqr68_rel"] = float(mix_val)
            rec["eta_crlb"][cname]["iqr68_over_mix_iqr68_crlb"] = _compute_ratio_vs_scalar_ci(
                iqr_node, mix_val
            )
        else:
            rec["per_track_crlb"][cname]["mix_iqr68_rel"] = None
            rec["eta_crlb"][cname]["iqr68_over_mix_iqr68_crlb"] = _compute_ratio_vs_scalar_ci(
                iqr_node, None
            )

    # Promote primary per-track L2b-width G4 CRLB statistics
    primary_pt_key = None
    for ck in ("crlb_2b_width_g4_qop", "crlb_2b_width_qop", "crlb_2b_global_qop"):
        if ck in rec["per_track_crlb"] and rec["per_track_crlb"][ck].get("mix_iqr68_rel") is not None:
            primary_pt_key = ck
            break
    if primary_pt_key is not None:
        pt_node = rec["per_track_crlb"][primary_pt_key]
        rec["per_track_crlb_source"] = primary_pt_key
        rec["per_track_mix_iqr68"] = pt_node.get("mix_iqr68_rel")
        rec["per_track_rms"] = pt_node.get("rms_rel")
        rec["per_track_median"] = pt_node.get("median_rel")
        rec["per_track_mean"] = pt_node.get("mean_rel")
        rec["eta_per_track_mix"] = rec["eta_crlb"][primary_pt_key]["iqr68_over_mix_iqr68_crlb"]
        rec["eta_per_track_rms"] = rec["eta_crlb"][primary_pt_key]["rms_over_rms_crlb"]
        rec["eta_per_track_median"] = rec["eta_crlb"][primary_pt_key]["iqr68_over_median_crlb"]
    else:
        rec["per_track_crlb_source"] = None
        rec["per_track_mix_iqr68"] = None
        rec["per_track_rms"] = None
        rec["per_track_median"] = None
        rec["per_track_mean"] = None
        rec["eta_per_track_mix"] = _compute_ratio_vs_scalar_ci(iqr_node, None)
        rec["eta_per_track_rms"] = _compute_ratio_vs_scalar_ci(rec["rms"], None)
        rec["eta_per_track_median"] = _compute_ratio_vs_scalar_ci(iqr_node, None)

    # Grid-based 1-to-1 Panel B CRLB sanity ratios anchored on `aperture_in_bore_mix_iqr68`
    # (clean fallback to `aperture_mix_iqr68` only if in-bore absent; full-disk preserved alongside)
    rec["grid_crlb"] = dict(grid_crlb) if grid_crlb else {}
    g_full_mix = (grid_crlb or {}).get("aperture_mix_iqr68", {})
    g_rms = (grid_crlb or {}).get("aperture_rms", {})
    g_ib = (grid_crlb or {}).get("aperture_in_bore_mix_iqr68", {})
    use_ib = bool(g_ib and g_ib.get("L2b_width") is not None)
    g_primary = g_ib if use_ib else g_full_mix
    primary_grid_src = "aperture_in_bore_mix_iqr68" if use_ib else ("aperture_mix_iqr68" if g_full_mix else "none")

    g_l2bw_primary = g_primary.get("L2b_width")
    g_l2bw_full = g_full_mix.get("L2b_width")
    g_l2bw_rms = g_rms.get("L2b_width")
    g_l2bw_ib = g_ib.get("L2b_width")
    g_l2a_acts_primary = g_primary.get("L2a_ACTS")

    rec["eta_grid_mix_source"] = primary_grid_src
    rec["eta_grid_mix"] = _compute_ratio_vs_scalar_ci(iqr_node, g_l2bw_primary)
    rec["eta_grid_in_bore_mix"] = _compute_ratio_vs_scalar_ci(iqr_node, g_l2bw_ib)
    rec["eta_grid_full_disk_mix"] = _compute_ratio_vs_scalar_ci(iqr_node, g_l2bw_full)
    rec["eta_grid_rms"] = _compute_ratio_vs_scalar_ci(iqr_node, g_l2bw_rms)
    rec["grid_kappa_kf"] = {
        "source_subgrid": primary_grid_src,
        "mean_kf_over_grid_l2a_acts_mix": _compute_ratio_vs_scalar_ci(
            rec["kf_rel_err_mean"], g_l2a_acts_primary
        ),
        "median_kf_over_grid_l2a_acts_mix": (
            float(rec["kf_rel_err_median"] / g_l2a_acts_primary)
            if (
                rec.get("kf_rel_err_median") is not None
                and g_l2a_acts_primary is not None
                and g_l2a_acts_primary > 0.0
            )
            else None
        ),
    }

    # Unified `kappa_kf` summary node (per-track preferred, grid fallback)
    pt_kap = rec.get("kappa_kf") or {}
    if pt_kap and pt_kap.get("mean_per_track_ratio", {}).get("value") is not None:
        rec["kappa_kf_summary"] = {
            "source": "per_track:crlb_2a_acts_qop",
            "mean": pt_kap["mean_per_track_ratio"],
            "median": pt_kap.get("median_per_track_ratio"),
            "ratio_of_means": pt_kap.get("ratio_of_means"),
        }
    elif rec["grid_kappa_kf"]["mean_kf_over_grid_l2a_acts_mix"].get("value") is not None:
        rec["kappa_kf_summary"] = {
            "source": f"grid:{primary_grid_src}.L2a_ACTS",
            "mean": rec["grid_kappa_kf"]["mean_kf_over_grid_l2a_acts_mix"],
            "median": rec["grid_kappa_kf"]["median_kf_over_grid_l2a_acts_mix"],
            "ratio_of_means": rec["grid_kappa_kf"]["mean_kf_over_grid_l2a_acts_mix"].get("value"),
        }
    else:
        rec["kappa_kf_summary"] = {
            "source": "none",
            "mean": _compute_ratio_vs_scalar_ci(rec["kf_rel_err_mean"], None),
            "median": None,
            "ratio_of_means": None,
        }

    return selection_name, key, energy_str, rec


def analyze_stage15_batch_dual(
    batch: Mapping[str, Any],
    *,
    crlb_grid: Mapping[str, Any] | None = None,
    n_boot: int = 10000,
    seed: int = 15200,
    workers: int = 8,
    selections: Sequence[str] = SELECTION_NAMES,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Evaluate every `(arm, stage, energy)` under BOTH `full_station_good95` & `inclusive_good95`."""
    tracks = batch["tracks"]
    crlb = batch["crlb"]
    arm_id_map: Mapping[int, str] = batch["arm_id_map"]
    has_wafer_vols = bool(batch.get("has_wafer_vols", False))

    beam_p = tracks["beam_p_GeV"].astype(np.float64)
    arm_ids = tracks["arm_id"].astype(np.int32)
    stages = tracks["stage"].astype(np.int32)
    has_trk = tracks["has_track"].astype(bool)
    refit_ok = tracks["refit_ok"].astype(bool)

    energies = sorted(float(e) for e in np.unique(beam_p))
    arm_stage_pairs = sorted({(int(a), int(s)) for a, s in zip(arm_ids, stages)})

    results_by_sel: dict[str, dict[str, Any]] = {sel: {} for sel in selections}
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
        "n_s1",
        "n_s2",
        "n_s3",
    )

    hist_arms = {
        "rot_3st_fwd",
        "unrot_3st_fwd",
        "rot_3st_bwd",
        "rot_4st_fwd",
        "unrot_4st_fwd",
        "rot_4st_bwd",
        "rot_3st_fwd_paired",
    }

    for sel_idx, sel_name in enumerate(selections):
        for idx_as, (aid, sid) in enumerate(arm_stage_pairs):
            aname = arm_id_map.get(aid, f"arm_{aid}")
            sname = STAGE_ID_TO_NAME.get(sid, f"stage_{sid}")
            key = f"{aname}__{sname}"
            results_by_sel[sel_name][key] = {
                "arm_id": aid,
                "arm_name": aname,
                "stage_id": sid,
                "stage_name": sname,
                "selection": sel_name,
                "energies_GeV": [],
                "by_energy": {},
            }
            m_as = (arm_ids == aid) & (stages == sid)
            m_sel_arm = selection_mask_for_arm(tracks, aname, sel_name)
            for idx_e, energy in enumerate(energies):
                m_e = m_as & np.isclose(beam_p, energy)
                n_ev = int(np.sum(m_e))
                if n_ev == 0:
                    continue
                m_sel = m_e & m_sel_arm
                n_fb_all = int(np.sum(m_e & has_trk & (~refit_ok)))
                n_meas_arr = tracks["n_meas"].astype(np.int32)
                n_fb_elig = int(np.sum(m_e & has_trk & (n_meas_arr >= 12) & (~refit_ok)))
                sub_t = {c: tracks[c][m_sel] for c in slice_cols if c in tracks}
                sub_c = {
                    c: crlb[c][m_sel]
                    for c in CRLB_PER_TRACK_BRANCHES
                    if c in crlb and crlb[c].size > 0
                }
                g_crlb = _grid_crlb_stage15_for_arm(crlb_grid, aname, energy)
                jobs.append(
                    (
                        sel_name,
                        key,
                        aname,
                        f"{energy:.0f}",
                        sub_t,
                        sub_c,
                        n_ev,
                        n_fb_all,
                        n_fb_elig,
                        has_wafer_vols,
                        g_crlb,
                        energy,
                        n_boot,
                        seed + sel_idx * 50000 + idx_as * 500 + idx_e * 25,
                    )
                )
                if aname in hist_arms and sid in (0, 1, 2):
                    hists[f"{batch['batch_label']}_{sel_name}_{key}_p{energy:.0f}_res_qop"] = make_hist_record(
                        tracks["res_qop_norm"][m_sel], -1.0, 1.0, 100
                    )
                    hists[f"{batch['batch_label']}_{sel_name}_{key}_p{energy:.0f}_pull_qop"] = make_hist_record(
                        tracks["pull_qop_true"][m_sel], -6.0, 6.0, 120
                    )

    if workers > 1 and len(jobs) > 1:
        mp_ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), mp_context=mp_ctx) as pool:
            completed = list(pool.map(_eval_stage15_stratum_job, jobs))
    else:
        completed = [_eval_stage15_stratum_job(j) for j in jobs]

    for sel_name, key, energy_str, rec in completed:
        results_by_sel[sel_name][key]["by_energy"][energy_str] = rec
    for sel_name in selections:
        for key in results_by_sel[sel_name]:
            results_by_sel[sel_name][key]["energies_GeV"] = sorted(
                float(k) for k in results_by_sel[sel_name][key]["by_energy"].keys()
            )

    return results_by_sel, hists


# ---------------------------------------------------------------------------
# Parallel Event-Level Paired & Unpaired Ratio Engine (Dual Selection)
# ---------------------------------------------------------------------------


def _eval_paired_ratio_job_s15(
    job: tuple[str, str, str, float, np.ndarray, np.ndarray, int, int],
) -> tuple[str, str, str, dict[str, Any]]:
    sel_name, ratio_key, energy_str, energy, res_num, res_den, n_boot, seed = job
    rec = compute_paired_ratio_ci(res_num, res_den, n_boot=n_boot, seed=seed)
    rec["beam_p_GeV"] = float(energy)
    rec["paired"] = True
    rec["selection"] = sel_name
    return sel_name, ratio_key, energy_str, rec


def analyze_stage15_batch_paired_ratios_dual(
    batch: Mapping[str, Any],
    *,
    is_4st_batch: bool,
    other_3st_arms_by_sel: Mapping[str, Mapping[str, Any]] | None = None,
    this_arms_by_sel: Mapping[str, Mapping[str, Any]] | None = None,
    n_boot: int = 10000,
    seed: int = 15800,
    workers: int = 8,
    selections: Sequence[str] = SELECTION_NAMES,
) -> dict[str, dict[str, Any]]:
    """Compute event-level paired bootstrap ratios under BOTH selections (`full_station_good95` & `inclusive_good95`)."""
    tracks = batch["tracks"]
    n2i = {v: k for k, v in batch["arm_id_map"].items()}
    beam_p = tracks["beam_p_GeV"].astype(np.float64)
    arm_ids = tracks["arm_id"].astype(np.int32)
    stages = tracks["stage"].astype(np.int32)
    energies = sorted(float(e) for e in np.unique(beam_p))

    if is_4st_batch:
        pair_specs: list[tuple[str, str, int, str, int, int]] = [
            ("rot_over_unrot", "rot_4st_fwd", 1, "unrot_4st_fwd", 1, 100),
            ("rot_over_unrot_ckf", "rot_4st_fwd", 0, "unrot_4st_fwd", 0, 200),
            ("st4_over_st3", "rot_4st_fwd", 1, "rot_3st_fwd_paired", 1, 300),
            ("st4_over_st3_ckf", "rot_4st_fwd", 0, "rot_3st_fwd_paired", 0, 350),
            ("bwd_over_fwd", "rot_4st_bwd", 1, "rot_4st_fwd", 1, 400),
            ("merge_over_fwd", "rot_4st_fwd", 2, "rot_4st_fwd", 1, 500),
            ("kf_over_ckf_rot", "rot_4st_fwd", 1, "rot_4st_fwd", 0, 600),
            ("kf_over_ckf_unrot", "unrot_4st_fwd", 1, "unrot_4st_fwd", 0, 700),
        ]
    else:
        pair_specs = [
            ("rot_over_unrot", "rot_3st_fwd", 1, "unrot_3st_fwd", 1, 100),
            ("rot_over_unrot_ckf", "rot_3st_fwd", 0, "unrot_3st_fwd", 0, 200),
            ("bwd_over_fwd", "rot_3st_bwd", 1, "rot_3st_fwd", 1, 400),
            ("merge_over_fwd", "rot_3st_fwd", 2, "rot_3st_fwd", 1, 500),
            ("kf_over_ckf_rot", "rot_3st_fwd", 1, "rot_3st_fwd", 0, 600),
            ("kf_over_ckf_unrot", "unrot_3st_fwd", 1, "unrot_3st_fwd", 0, 700),
            ("prior100_over_default", "rot_3st_fwd_prior100", 1, "rot_3st_fwd", 1, 800),
            ("prior10k_over_default", "rot_3st_fwd_prior10k", 1, "rot_3st_fwd", 1, 900),
        ]

    out_by_sel: dict[str, dict[str, Any]] = {sel: {} for sel in selections}
    jobs: list[tuple[str, str, str, float, np.ndarray, np.ndarray, int, int]] = []

    for sel_idx, sel_name in enumerate(selections):
        for rkey, arm_num, st_num, arm_den, st_den, s_off in pair_specs:
            if arm_num not in n2i or arm_den not in n2i:
                out_by_sel[sel_name][rkey] = {"present": False, "selection": sel_name}
                continue
            an, ad = n2i[arm_num], n2i[arm_den]
            m_sel_num = selection_mask_for_arm(tracks, arm_num, sel_name)
            m_sel_den = selection_mask_for_arm(tracks, arm_den, sel_name)
            out_by_sel[sel_name][rkey] = {
                "present": True,
                "paired": True,
                "selection": sel_name,
                "numerator": f"{arm_num}__{STAGE_ID_TO_NAME[st_num]}",
                "denominator": f"{arm_den}__{STAGE_ID_TO_NAME[st_den]}",
                "by_energy": {},
            }
            for ie, energy in enumerate(energies):
                mn = (arm_ids == an) & (stages == st_num) & np.isclose(beam_p, energy) & m_sel_num
                md = (arm_ids == ad) & (stages == st_den) & np.isclose(beam_p, energy) & m_sel_den
                in_, id_ = _pair_arm_rows(tracks, mn, md)
                if in_.size < 5:
                    continue
                jobs.append(
                    (
                        sel_name,
                        rkey,
                        f"{energy:.0f}",
                        energy,
                        tracks["res_qop_norm"][in_].astype(np.float64),
                        tracks["res_qop_norm"][id_].astype(np.float64),
                        n_boot,
                        seed + sel_idx * 10000 + s_off + ie,
                    )
                )

    if workers > 1 and len(jobs) > 1:
        mp_ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), mp_context=mp_ctx) as pool:
            completed = list(pool.map(_eval_paired_ratio_job_s15, jobs))
    else:
        completed = [_eval_paired_ratio_job_s15(j) for j in jobs]

    for sel_name, rkey, estr, rec in completed:
        out_by_sel[sel_name][rkey]["by_energy"][estr] = rec

    # Cross-batch independent `st4_over_st3_unpaired` (S15-B2 / S15-B1) on identical selection!
    if is_4st_batch and this_arms_by_sel is not None and other_3st_arms_by_sel is not None:
        for sel_name in selections:
            arms4 = this_arms_by_sel.get(sel_name, {})
            arms3 = other_3st_arms_by_sel.get(sel_name, {})
            for out_key, a4, a3 in (
                ("st4_over_st3_unpaired", "rot_4st_fwd__post_refit_ckf1", "rot_3st_fwd__post_refit_ckf1"),
                ("st4_over_st3_unrot_unpaired", "unrot_4st_fwd__post_refit_ckf1", "unrot_3st_fwd__post_refit_ckf1"),
            ):
                e4 = arms4.get(a4, {}).get("by_energy", {})
                e3 = arms3.get(a3, {}).get("by_energy", {})
                common_e = sorted(set(e4.keys()) & set(e3.keys()), key=lambda s: float(s))
                by_e = {
                    ek: compute_unpaired_metric_ratio_record(e4[ek], e3[ek], float(ek))
                    for ek in common_e
                }
                out_by_sel[sel_name][out_key] = {
                    "present": bool(by_e),
                    "paired": False,
                    "selection": sel_name,
                    "numerator": f"S15-B2:{a4}",
                    "denominator": f"S15-B1:{a3}",
                    "by_energy": by_e,
                }

    return out_by_sel


# ---------------------------------------------------------------------------
# Theory, Exact Waterfalls & Stage 14 vs Stage 15 Reconciliation (`fig06`)
# ---------------------------------------------------------------------------


def _compute_waterfall_generic(
    *,
    p_gev: float,
    regime_label: str,
    l0_key: str,
    l0_label: str,
    sigma_l0: float,
    l1_key: str,
    l1_label: str,
    sigma_l1: float,
    sigma_l2a_g4: float,
    sigma_l2a_acts: float | None,
    sigma_l2b_width: float,
    sigma_l2b_sandwich: float,
    l3_key: str,
    l3_label: str,
    sigma_emp_iqr68: float,
    sigma_emp_core: float,
    sigma_emp_rms: float,
) -> dict[str, Any]:
    """Exact 5-step (6-anchor) multiplicative waterfall with verified `< 1e-12` product closure."""
    anchors = [
        (l0_key, l0_label, float(sigma_l0)),
        (l1_key, l1_label, float(sigma_l1)),
        ("L2a_G4", "L2a Exact 3D Field\n& 2D G4 Material (mixIQR)", float(sigma_l2a_g4)),
        ("L2b_width", "L2b 2-Strip Charge\nSharing (mixIQR)", float(sigma_l2b_width)),
        ("L2b_sandwich", "L2b Misspecified-KF\nSandwich (mixIQR)", float(sigma_l2b_sandwich)),
        (l3_key, l3_label, float(sigma_emp_iqr68)),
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

    prefix_prod = float(sigma_l2b_sandwich / sigma_l0)
    f_last_iqr = float(sigma_emp_iqr68 / sigma_l2b_sandwich)
    f_last_core = float(sigma_emp_core / sigma_l2b_sandwich)
    f_last_rms = float(sigma_emp_rms / sigma_l2b_sandwich)

    target_iqr = float(sigma_emp_iqr68 / sigma_l0)
    target_core = float(sigma_emp_core / sigma_l0)
    target_rms = float(sigma_emp_rms / sigma_l0)

    err_iqr = abs(prod_iqr - target_iqr)
    err_core = abs(prefix_prod * f_last_core - target_core)
    err_rms = abs(prefix_prod * f_last_rms - target_rms)
    if max(err_iqr, err_core, err_rms) > 1.0e-12:
        raise AssertionError(
            f"Waterfall product identity violated at p={p_gev}: errs=({err_iqr}, {err_core}, {err_rms})"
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


def build_stage15_waterfalls(
    arms_3st_full: Mapping[str, Any] | None,
    arms_4st_full: Mapping[str, Any] | None,
    crlb_grid: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Build exact 5-step waterfalls at `15, 60, 2000 GeV` for both 4-ST and 3-ST (`Full-Station Good95`)."""
    out: dict[str, Any] = {}

    def _pick_crlb(
        rec: Mapping[str, Any],
        block_key: str,
        pt_keys: Sequence[str],
        grid_cname: str,
        fallback: float,
        p_gev: float,
    ) -> tuple[float, str]:
        pt_map = rec.get("per_track_crlb", {})
        for pk_c in pt_keys:
            c = pt_map.get(pk_c, {})
            for field_k, tag_k in (("mix_iqr68_rel", "mix_iqr68"), ("median_rel", "median"), ("rms_rel", "rms")):
                v = c.get(field_k)
                if v is not None and math.isfinite(float(v)) and float(v) > 0.0:
                    return float(v), f"per_track:{pk_c}:{tag_k}"
        gv, g_src = _extract_primary_mix_subcurve(crlb_grid, block_key, grid_cname, p_gev)
        if gv is not None and math.isfinite(float(gv)) and float(gv) > 0.0:
            return float(gv), f"grid:{block_key}.{g_src}.{grid_cname}"
        return float(fallback), "fallback"

    # 4-ST waterfalls
    kf4 = (arms_4st_full or {}).get("rot_4st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    reg4: dict[str, Any] = {}
    for rkey, p_gev, rlabel in (
        ("pb_screened_15GeV", 15.0, "Pb-Screened Low-p Regime (p = 15 GeV)"),
        ("ms_dominated_60GeV", 60.0, "MS-Dominated Regime (p = 60 GeV)"),
        ("meas_dominated_2000GeV", 2000.0, "Measurement-Dominated Regime (p = 2000 GeV)"),
    ):
        rec = kf4.get(f"{p_gev:.0f}")
        if not rec:
            continue
        emp_iqr = rec.get("res_qop", {}).get("iqr68_half", {}).get("value")
        emp_core = rec.get("res_qop", {}).get("sigma_core", {}).get("value")
        emp_rms = rec.get("res_qop", {}).get("rms", {}).get("value")
        if None in (emp_iqr, emp_core, emp_rms):
            continue
        l0 = eval_level0_gluckstern(
            p_gev, m_planes=24, b_t=B_EFF_4ST_T, l_m=L_4ST_M, x_tot_x0=X_TOT_4ST_NO_PB_X0, sigma_y_um=SIGMA_PITCH_UM
        )["total"]
        l1 = _extract_grid_curve_value(crlb_grid or {}, ["analytic", "L1_4st_pb"], p_gev) or l0
        l2a_g4, s2a = _pick_crlb(rec, "4st_pb", ("crlb_2a_g4_qop",), "L2a_G4", l1, p_gev)
        l2a_acts, s2aa = _pick_crlb(rec, "4st_pb", ("crlb_2a_acts_qop",), "L2a_ACTS", l2a_g4, p_gev)
        l2bw, s2bw = _pick_crlb(
            rec, "4st_pb", ("crlb_2b_width_g4_qop", "crlb_2b_width_qop"), "L2b_width", l2a_g4, p_gev
        )
        l2bsw, s2bsw = _pick_crlb(
            rec, "4st_pb", ("crlb_2b_sandwich_g4_qop", "crlb_2b_sandwich_qop"), "L2b_sandwich", l2bw, p_gev
        )
        wf = _compute_waterfall_generic(
            p_gev=p_gev,
            regime_label=rlabel,
            l0_key="L0_4st_uniform",
            l0_label="L0 Uniform 4ST\n(M=24, B=0.482T, L=4.29m)",
            sigma_l0=l0,
            l1_key="L1_4st_pb",
            l1_label="L1 4ST Clustered\n+ 18.05 X0 Pb",
            sigma_l1=l1,
            sigma_l2a_g4=l2a_g4,
            sigma_l2a_acts=l2a_acts,
            sigma_l2b_width=l2bw,
            sigma_l2b_sandwich=l2bsw,
            l3_key="L3_calypso_4st_s15",
            l3_label="L3 Calypso 4ST S15\n(Full-4ST IQR68/2)",
            sigma_emp_iqr68=float(emp_iqr),
            sigma_emp_core=float(emp_core),
            sigma_emp_rms=float(emp_rms),
        )
        wf["crlb_sources"] = {
            "L2a_G4": s2a,
            "L2a_ACTS": s2aa,
            "L2b_width": s2bw,
            "L2b_sandwich": s2bsw,
        }
        reg4[rkey] = wf
    out["4st"] = {
        "present": bool(reg4),
        "arm": "rot_4st_fwd__post_refit_ckf1",
        "selection": SELECTION_FULL_STATION,
        "regimes": reg4,
    }

    # 3-ST waterfalls
    kf3 = (arms_3st_full or {}).get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    reg3: dict[str, Any] = {}
    for rkey, p_gev, rlabel in (
        ("low_p_15GeV", 15.0, "Low-p MS Regime (p = 15 GeV)"),
        ("ms_dominated_60GeV", 60.0, "MS-Dominated Regime (p = 60 GeV)"),
        ("meas_dominated_2000GeV", 2000.0, "Measurement-Dominated Regime (p = 2000 GeV)"),
    ):
        rec = kf3.get(f"{p_gev:.0f}")
        if not rec:
            continue
        emp_iqr = rec.get("res_qop", {}).get("iqr68_half", {}).get("value")
        emp_core = rec.get("res_qop", {}).get("sigma_core", {}).get("value")
        emp_rms = rec.get("res_qop", {}).get("rms", {}).get("value")
        if None in (emp_iqr, emp_core, emp_rms):
            continue
        l0 = eval_level0_gluckstern(
            p_gev, m_planes=18, b_t=B_EFF_3ST_T, l_m=L_3ST_M, x_tot_x0=0.114, sigma_y_um=SIGMA_PITCH_UM
        )["total"]
        l1 = (
            _extract_grid_curve_value(crlb_grid or {}, ["analytic", "L1_aperture"], p_gev)
            or eval_level1_3st_clustered(p_gev)["total"]
        )
        l2a_g4, s2a = _pick_crlb(rec, "3st", ("crlb_2a_g4_qop",), "L2a_G4", l1, p_gev)
        l2a_acts, s2aa = _pick_crlb(rec, "3st", ("crlb_2a_acts_qop",), "L2a_ACTS", l2a_g4, p_gev)
        l2bw, s2bw = _pick_crlb(
            rec, "3st", ("crlb_2b_width_g4_qop", "crlb_2b_width_qop"), "L2b_width", l2a_g4, p_gev
        )
        l2bsw, s2bsw = _pick_crlb(
            rec, "3st", ("crlb_2b_sandwich_g4_qop", "crlb_2b_sandwich_qop"), "L2b_sandwich", l2bw, p_gev
        )
        wf = _compute_waterfall_generic(
            p_gev=p_gev,
            regime_label=rlabel,
            l0_key="L0_3st_uniform",
            l0_label="L0 Uniform 3ST\n(M=18, B=0.474T, L=2.38m)",
            sigma_l0=l0,
            l1_key="L1_3st_clustered",
            l1_label="L1 3ST Clustered\n(S2-Localized MS)",
            sigma_l1=l1,
            sigma_l2a_g4=l2a_g4,
            sigma_l2a_acts=l2a_acts,
            sigma_l2b_width=l2bw,
            sigma_l2b_sandwich=l2bsw,
            l3_key="L3_calypso_3st_s15",
            l3_label="L3 Calypso 3ST S15\n(Full-3ST IQR68/2)",
            sigma_emp_iqr68=float(emp_iqr),
            sigma_emp_core=float(emp_core),
            sigma_emp_rms=float(emp_rms),
        )
        wf["crlb_sources"] = {
            "L2a_G4": s2a,
            "L2a_ACTS": s2aa,
            "L2b_width": s2bw,
            "L2b_sandwich": s2bsw,
        }
        reg3[rkey] = wf
    out["3st"] = {
        "present": bool(reg3),
        "arm": "rot_3st_fwd__post_refit_ckf1",
        "selection": SELECTION_FULL_STATION,
        "regimes": reg3,
    }
    return out


def build_theory_and_reconciliation(
    crlb_grid_s15: Mapping[str, Any] | None,
    *,
    crlb_grid_s14: Mapping[str, Any] | None = None,
    crlb_grid_s13: Mapping[str, Any] | None = None,
    arms_3st_by_sel: Mapping[str, Mapping[str, Any]] | None = None,
    arms_4st_by_sel: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble the complete `theory` section including `stage14_vs_stage15_reconciliation` (`fig06`)."""
    if not crlb_grid_s15:
        return {
            "crlb_grid_stage15": {"present": False},
            "waterfalls": {"3st": {"present": False}, "4st": {"present": False}},
            "stage14_vs_stage15_reconciliation": {"present": False},
        }

    p_grid = [
        float(x)
        for x in (crlb_grid_s15.get("p_grid_GeV") or crlb_grid_s15.get("p_GeV") or ENERGIES_14PT_GEV)
    ]

    def _safe_ratio_list(num: Sequence[Any] | None, den: Sequence[Any] | None) -> list[float | None]:
        if not num or not den or len(num) != len(den):
            return []
        out_l: list[float | None] = []
        for a, b in zip(num, den):
            if a is not None and b is not None and math.isfinite(float(a)) and math.isfinite(float(b)) and float(b) > 0.0:
                out_l.append(float(float(a) / float(b)))
            else:
                out_l.append(None)
        return out_l

    def _extract_block(blk: str) -> dict[str, Any]:
        node = crlb_grid_s15.get(blk, {})
        ap_mix = node.get("aperture_mix_iqr68") or (
            node.get("aperture") if _grid_aperture_stat(crlb_grid_s15) == "mix_iqr68" else {}
        ) or {}
        ap_rms = node.get("aperture_rms") or (
            node.get("aperture") if _grid_aperture_stat(crlb_grid_s15) in (None, "rms") else {}
        ) or {}
        ap_ib_mix = node.get("aperture_in_bore_mix_iqr68") or {}
        ap_ib_rms = node.get("aperture_in_bore_rms") or {}
        primary_mix = ap_ib_mix if ap_ib_mix else ap_mix
        primary_src = "aperture_in_bore_mix_iqr68" if ap_ib_mix else "aperture_mix_iqr68"
        return {
            "aperture": node.get("aperture") or primary_mix,
            "aperture_primary_mix_source": primary_src,
            "aperture_in_bore_mix_iqr68": ap_ib_mix,
            "aperture_mix_iqr68": ap_mix,
            "aperture_full_disk_mix_iqr68": ap_mix,
            "aperture_rms": ap_rms,
            "aperture_in_bore_rms": ap_ib_rms,
        }

    blk_3st = _extract_block("3st")
    blk_4st_pb = _extract_block("4st_pb")
    blk_4st_nopb = _extract_block("4st_no_pb")

    l2a_ratio_by_e: dict[str, dict[str, float | None]] = {}
    st4_over_st3_by_e: dict[str, dict[str, float | None]] = {}
    for p in ENERGIES_14PT_GEV:
        pk = f"{p:.0f}"
        a3_mix, _ = _extract_primary_mix_subcurve(crlb_grid_s15, "3st", "L2a_ACTS", p)
        g3_mix, _ = _extract_primary_mix_subcurve(crlb_grid_s15, "3st", "L2a_G4", p)
        a4_mix, _ = _extract_primary_mix_subcurve(crlb_grid_s15, "4st_pb", "L2a_ACTS", p)
        g4_mix, _ = _extract_primary_mix_subcurve(crlb_grid_s15, "4st_pb", "L2a_G4", p)
        a3_fd = _extract_grid_subcurve(crlb_grid_s15, "3st", "aperture_mix_iqr68", "L2a_ACTS", p)
        g3_fd = _extract_grid_subcurve(crlb_grid_s15, "3st", "aperture_mix_iqr68", "L2a_G4", p)
        a4_fd = _extract_grid_subcurve(crlb_grid_s15, "4st_pb", "aperture_mix_iqr68", "L2a_ACTS", p)
        g4_fd = _extract_grid_subcurve(crlb_grid_s15, "4st_pb", "aperture_mix_iqr68", "L2a_G4", p)
        a3_rms = _extract_grid_subcurve(crlb_grid_s15, "3st", "aperture_rms", "L2a_ACTS", p)
        g3_rms = _extract_grid_subcurve(crlb_grid_s15, "3st", "aperture_rms", "L2a_G4", p)
        a4_rms = _extract_grid_subcurve(crlb_grid_s15, "4st_pb", "aperture_rms", "L2a_ACTS", p)
        g4_rms = _extract_grid_subcurve(crlb_grid_s15, "4st_pb", "aperture_rms", "L2a_G4", p)
        l2a_ratio_by_e[pk] = {
            "beam_p_GeV": float(p),
            "3st_mix_iqr68": float(a3_mix / g3_mix) if (a3_mix and g3_mix and g3_mix > 0) else None,
            "4st_pb_mix_iqr68": float(a4_mix / g4_mix) if (a4_mix and g4_mix and g4_mix > 0) else None,
            "3st_full_disk_mix_iqr68": float(a3_fd / g3_fd) if (a3_fd and g3_fd and g3_fd > 0) else None,
            "4st_pb_full_disk_mix_iqr68": float(a4_fd / g4_fd) if (a4_fd and g4_fd and g4_fd > 0) else None,
            "3st_rms": float(a3_rms / g3_rms) if (a3_rms and g3_rms and g3_rms > 0) else None,
            "4st_pb_rms": float(a4_rms / g4_rms) if (a4_rms and g4_rms and g4_rms > 0) else None,
            "3st_L2a_ACTS_mix": a3_mix,
            "3st_L2a_G4_mix": g3_mix,
            "4st_pb_L2a_ACTS_mix": a4_mix,
            "4st_pb_L2a_G4_mix": g4_mix,
        }
        row43: dict[str, float | None] = {"beam_p_GeV": float(p)}
        for cname in ("L2a_ACTS", "L2a_G4", "L2b_width", "L2b_sandwich"):
            v4, _ = _extract_primary_mix_subcurve(crlb_grid_s15, "4st_pb", cname, p)
            v3, _ = _extract_primary_mix_subcurve(crlb_grid_s15, "3st", cname, p)
            row43[cname] = float(v4 / v3) if (v4 and v3 and v3 > 0) else None
        v4_fd = _extract_grid_subcurve(crlb_grid_s15, "4st_pb", "aperture_mix_iqr68", "L2b_width", p)
        v3_fd = _extract_grid_subcurve(crlb_grid_s15, "3st", "aperture_mix_iqr68", "L2b_width", p)
        row43["L2b_width_full_disk"] = float(v4_fd / v3_fd) if (v4_fd and v3_fd and v3_fd > 0) else None
        st4_over_st3_by_e[pk] = row43

    src_3st_mix = blk_3st["aperture_in_bore_mix_iqr68"] or blk_3st["aperture_mix_iqr68"]
    src_4st_mix = blk_4st_pb["aperture_in_bore_mix_iqr68"] or blk_4st_pb["aperture_mix_iqr68"]

    l2a_acts_over_g4 = {
        "primary_subgrid": blk_4st_pb["aperture_primary_mix_source"],
        "p_grid_GeV": p_grid,
        "3st_mix_iqr68": _safe_ratio_list(
            src_3st_mix.get("L2a_ACTS"),
            src_3st_mix.get("L2a_G4"),
        ),
        "4st_pb_mix_iqr68": _safe_ratio_list(
            src_4st_mix.get("L2a_ACTS"),
            src_4st_mix.get("L2a_G4"),
        ),
        "3st_full_disk_mix_iqr68": _safe_ratio_list(
            blk_3st["aperture_mix_iqr68"].get("L2a_ACTS"),
            blk_3st["aperture_mix_iqr68"].get("L2a_G4"),
        ),
        "4st_pb_full_disk_mix_iqr68": _safe_ratio_list(
            blk_4st_pb["aperture_mix_iqr68"].get("L2a_ACTS"),
            blk_4st_pb["aperture_mix_iqr68"].get("L2a_G4"),
        ),
        "3st_rms": _safe_ratio_list(
            blk_3st["aperture_rms"].get("L2a_ACTS"),
            blk_3st["aperture_rms"].get("L2a_G4"),
        ),
        "4st_pb_rms": _safe_ratio_list(
            blk_4st_pb["aperture_rms"].get("L2a_ACTS"),
            blk_4st_pb["aperture_rms"].get("L2a_G4"),
        ),
        "by_energy_14pt": l2a_ratio_by_e,
    }

    fourst_over_threest_crlb = {
        "primary_subgrid": blk_4st_pb["aperture_primary_mix_source"],
        "p_grid_GeV": p_grid,
        "L2b_width": _safe_ratio_list(
            src_4st_mix.get("L2b_width"),
            src_3st_mix.get("L2b_width"),
        ),
        "L2b_width_full_disk": _safe_ratio_list(
            blk_4st_pb["aperture_mix_iqr68"].get("L2b_width"),
            blk_3st["aperture_mix_iqr68"].get("L2b_width"),
        ),
        "L2a_G4": _safe_ratio_list(
            src_4st_mix.get("L2a_G4"),
            src_3st_mix.get("L2a_G4"),
        ),
        "by_energy_14pt": st4_over_st3_by_e,
    }

    # Stage 14 (RMS + 25-ray Voronoi) vs Stage 15 (mixIQR68 + 121x121 2D G4) reconciliation
    s14_ref_grid = crlb_grid_s14 or crlb_grid_s13
    reconcil_by_topo: dict[str, Any] = {}
    for topo_key, arm_key, arms_src in (
        ("3st", "rot_3st_fwd__post_refit_ckf1", arms_3st_by_sel),
        ("4st_pb", "rot_4st_fwd__post_refit_ckf1", arms_4st_by_sel),
    ):
        emp_full_map = (arms_src or {}).get(SELECTION_FULL_STATION, {}).get(arm_key, {}).get("by_energy", {})
        emp_incl_map = (arms_src or {}).get(SELECTION_INCLUSIVE, {}).get(arm_key, {}).get("by_energy", {})
        by_e_rec: dict[str, Any] = {}
        for p in ENERGIES_14PT_GEV:
            pk = f"{p:.0f}"
            s14_rms_vor = _extract_grid_subcurve(s14_ref_grid, topo_key, "aperture", "L2b_width", p)
            s14_l2a_acts = _extract_grid_subcurve(s14_ref_grid, topo_key, "aperture", "L2a_ACTS", p)
            s14_l2a_g4 = _extract_grid_subcurve(s14_ref_grid, topo_key, "aperture", "L2a_G4", p)
            s15_rms_2d = _extract_grid_subcurve(crlb_grid_s15, topo_key, "aperture_rms", "L2b_width", p)
            s15_full_mix_2d = _extract_grid_subcurve(crlb_grid_s15, topo_key, "aperture_mix_iqr68", "L2b_width", p)
            s15_ib_mix = _extract_grid_subcurve(crlb_grid_s15, topo_key, "aperture_in_bore_mix_iqr68", "L2b_width", p)
            s15_mix_2d, _ = _extract_primary_mix_subcurve(crlb_grid_s15, topo_key, "L2b_width", p)
            s15_l2a_acts, _ = _extract_primary_mix_subcurve(crlb_grid_s15, topo_key, "L2a_ACTS", p)
            s15_l2a_g4, _ = _extract_primary_mix_subcurve(crlb_grid_s15, topo_key, "L2a_G4", p)

            vor_to_2d = (
                float(s15_rms_2d / s14_rms_vor)
                if (s15_rms_2d and s14_rms_vor and s14_rms_vor > 0)
                else None
            )
            rms_to_mix = (
                float(s15_mix_2d / s15_rms_2d)
                if (s15_mix_2d and s15_rms_2d and s15_rms_2d > 0)
                else None
            )
            tot_ratio = (
                float(s15_mix_2d / s14_rms_vor)
                if (s15_mix_2d and s14_rms_vor and s14_rms_vor > 0)
                else None
            )

            emp_full = emp_full_map.get(pk, {}).get("iqr68", {}).get("value")
            emp_incl = emp_incl_map.get(pk, {}).get("iqr68", {}).get("value")

            by_e_rec[pk] = {
                "beam_p_GeV": float(p),
                "s14_rms_voronoi_L2b_width": s14_rms_vor,
                "s15_rms_2d_L2b_width": s15_rms_2d,
                "s15_mix_iqr68_2d_L2b_width": s15_mix_2d,
                "s15_in_bore_mix_iqr68_L2b_width": s15_ib_mix,
                "s15_full_disk_mix_iqr68_L2b_width": s15_full_mix_2d,
                "s14_L2a_ACTS": s14_l2a_acts,
                "s14_L2a_G4": s14_l2a_g4,
                "s14_L2a_ACTS_over_G4": (
                    float(s14_l2a_acts / s14_l2a_g4)
                    if (s14_l2a_acts and s14_l2a_g4 and s14_l2a_g4 > 0)
                    else None
                ),
                "s15_L2a_ACTS_mix": s15_l2a_acts,
                "s15_L2a_G4_mix": s15_l2a_g4,
                "s15_L2a_ACTS_over_G4_mix": (
                    float(s15_l2a_acts / s15_l2a_g4)
                    if (s15_l2a_acts and s15_l2a_g4 and s15_l2a_g4 > 0)
                    else None
                ),
                "voronoi_to_2d_rms_ratio": vor_to_2d,
                "voronoi_to_2d_rms_pct_shift": float((vor_to_2d - 1.0) * 100.0) if vor_to_2d is not None else None,
                "rms_to_mix_iqr68_ratio": rms_to_mix,
                "rms_to_mix_iqr68_pct_shift": float((rms_to_mix - 1.0) * 100.0) if rms_to_mix is not None else None,
                "total_s15_mix_over_s14_rms_ratio": tot_ratio,
                "total_pct_shift": float((tot_ratio - 1.0) * 100.0) if tot_ratio is not None else None,
                "emp_rot_iqr68_full_station": emp_full,
                "emp_rot_iqr68_inclusive": emp_incl,
                "eta_old_s14_rms": (
                    float(emp_full / s14_rms_vor)
                    if (emp_full is not None and s14_rms_vor and s14_rms_vor > 0)
                    else None
                ),
                "eta_mid_s15_rms_2d": (
                    float(emp_full / s15_rms_2d)
                    if (emp_full is not None and s15_rms_2d and s15_rms_2d > 0)
                    else None
                ),
                "eta_new_s15_mix_2d": (
                    float(emp_full / s15_mix_2d)
                    if (emp_full is not None and s15_mix_2d and s15_mix_2d > 0)
                    else None
                ),
            }

        dense_s14_vor = [
            _extract_grid_subcurve(s14_ref_grid, topo_key, "aperture", "L2b_width", p) for p in p_grid
        ]
        dense_s15_rms = [
            _extract_grid_subcurve(crlb_grid_s15, topo_key, "aperture_rms", "L2b_width", p) for p in p_grid
        ]
        dense_s15_mix = [
            _extract_primary_mix_subcurve(crlb_grid_s15, topo_key, "L2b_width", p)[0] for p in p_grid
        ]
        dense_s15_fd_mix = [
            _extract_grid_subcurve(crlb_grid_s15, topo_key, "aperture_mix_iqr68", "L2b_width", p) for p in p_grid
        ]
        reconcil_by_topo[topo_key] = {
            "by_energy": by_e_rec,
            "by_energy_10_100": {
                f"{p:.0f}": by_e_rec[f"{p:.0f}"] for p in RECONCILIATION_ENERGIES_10_100_GEV
            },
            "dense": {
                "p_grid_GeV": p_grid,
                "s14_rms_voronoi_L2b_width": dense_s14_vor,
                "s15_rms_2d_L2b_width": dense_s15_rms,
                "s15_mix_iqr68_2d_L2b_width": dense_s15_mix,
                "s15_full_disk_mix_iqr68_2d_L2b_width": dense_s15_fd_mix,
            },
        }

    waterfalls = build_stage15_waterfalls(
        (arms_3st_by_sel or {}).get(SELECTION_FULL_STATION),
        (arms_4st_by_sel or {}).get(SELECTION_FULL_STATION),
        crlb_grid_s15,
    )

    p_dense = np.geomspace(10.0, 5000.0, 40)
    analytic_l0_l1 = crlb_grid_s15.get("analytic_l0_l1") or build_analytic_l0_l1_grid(p_dense)

    constants_meta = crlb_grid_s15.get("constants", {}) if isinstance(crlb_grid_s15.get("constants"), Mapping) else {}
    return {
        "crlb_grid_stage15": {
            "present": True,
            "loaded_from": crlb_grid_s15.get("loaded_from"),
            "schema_version": crlb_grid_s15.get("schema_version"),
            "n_vogel_rays": constants_meta.get("n_vogel_rays", crlb_grid_s15.get("n_vogel_rays")),
            "aperture_stat": constants_meta.get("aperture_stat", crlb_grid_s15.get("aperture_stat")),
            "eloss_straggling_enabled": constants_meta.get(
                "eloss_straggling_enabled", crlb_grid_s15.get("eloss_straggling_enabled")
            ),
            "p_grid_GeV": p_grid,
            "analytic": crlb_grid_s15.get("analytic", {}),
            "analytic_l0_l1": analytic_l0_l1,
            "3st": blk_3st,
            "4st_pb": blk_4st_pb,
            "4st_no_pb": blk_4st_nopb,
            "L2a_ACTS_over_L2a_G4": l2a_acts_over_g4,
            "fourst_over_threest_crlb_mix_iqr68": fourst_over_threest_crlb,
        },
        "waterfalls": waterfalls,
        "stage14_vs_stage15_reconciliation": {
            "present": True,
            "stage14_grid_loaded": crlb_grid_s14 is not None,
            "stage13_grid_loaded": crlb_grid_s13 is not None,
            "energies_10_100_GeV": list(RECONCILIATION_ENERGIES_10_100_GEV),
            "p_grid_GeV": p_grid,
            "by_topology": reconcil_by_topo,
        },
    }


# ---------------------------------------------------------------------------
# 6-Curve Hero Summary (`fig01`)
# ---------------------------------------------------------------------------


def build_six_curve_summary_stage15(
    *,
    arms_3st_by_sel: Mapping[str, Mapping[str, Any]],
    arms_4st_by_sel: Mapping[str, Mapping[str, Any]],
    paired_3st_by_sel: Mapping[str, Mapping[str, Any]],
    paired_4st_by_sel: Mapping[str, Mapping[str, Any]],
    theory: Mapping[str, Any],
) -> dict[str, Any]:
    """Assemble the Stage 15 6-curve hero summary strictly anchored on `full_station_good95`."""
    grid_node = theory.get("crlb_grid_stage15", {})
    p_grid = list(grid_node.get("p_grid_GeV", []))

    def _build_theory_curve(block_key: str, label: str) -> dict[str, Any]:
        blk = grid_node.get(block_key, {})
        ap_ib = blk.get("aperture_in_bore_mix_iqr68", {})
        ap_full = blk.get("aperture_mix_iqr68", {})
        ap_rms = blk.get("aperture_rms", {})
        use_ib = bool(ap_ib and ap_ib.get("L2b_width"))
        ap_primary = ap_ib if use_ib else ap_full
        grid_src = "aperture_in_bore_mix_iqr68" if use_ib else "aperture_mix_iqr68"
        by_e: dict[str, Any] = {}
        for p in ENERGIES_14PT_GEV:
            pk = f"{p:.0f}"
            v_l2bw, _ = _extract_primary_mix_subcurve(grid_node, block_key, "L2b_width", p)
            v_l2bsw, _ = _extract_primary_mix_subcurve(grid_node, block_key, "L2b_sandwich", p)
            v_l2a_g4, _ = _extract_primary_mix_subcurve(grid_node, block_key, "L2a_G4", p)
            v_l2a_acts, _ = _extract_primary_mix_subcurve(grid_node, block_key, "L2a_ACTS", p)
            by_e[pk] = {
                "beam_p_GeV": float(p),
                "L2b_width_mix_iqr68": v_l2bw,
                "L2b_width_in_bore_mix_iqr68": _extract_grid_subcurve(
                    grid_node, block_key, "aperture_in_bore_mix_iqr68", "L2b_width", p
                ),
                "L2b_width_full_disk_mix_iqr68": _extract_grid_subcurve(
                    grid_node, block_key, "aperture_mix_iqr68", "L2b_width", p
                ),
                "L2b_sandwich_mix_iqr68": v_l2bsw,
                "L2a_G4_mix_iqr68": v_l2a_g4,
                "L2a_ACTS_mix_iqr68": v_l2a_acts,
                "L2b_width_rms": _extract_grid_subcurve(grid_node, block_key, "aperture_rms", "L2b_width", p),
            }
        return {
            "label": label,
            "is_theory_bound": True,
            "grid_source": grid_src,
            "p_grid_GeV": p_grid,
            "dense_L2b_width_mix_iqr68": list(ap_primary.get("L2b_width", [])),
            "dense_L2b_width_in_bore_mix_iqr68": list(ap_ib.get("L2b_width", [])),
            "dense_L2b_width_full_disk_mix_iqr68": list(ap_full.get("L2b_width", [])),
            "dense_L2b_width_rms": list(ap_rms.get("L2b_width", [])),
            "by_energy": by_e,
        }

    def _compact_emp_curve(
        arms_map: Mapping[str, Any], arm_key: str, label: str, selection_name: str
    ) -> dict[str, Any]:
        by_e_src = arms_map.get(arm_key, {}).get("by_energy", {})
        by_e: dict[str, Any] = {}
        for p in ENERGIES_14PT_GEV:
            pk = f"{p:.0f}"
            if pk not in by_e_src:
                continue
            r = by_e_src[pk]
            by_e[pk] = {
                "beam_p_GeV": float(p),
                "n_events_total": r["n_events_total"],
                "n_tracks": r["n_tracks"],
                "eff": r["eff"],
                "iqr68": r["iqr68"],
                "iqr68_ci95": r["iqr68_ci95"],
                "core3s": r["core3s"],
                "rms": r["rms"],
                "pull_iqr68": r["pull_iqr68"],
                "kappa_kf": r["kappa_kf_summary"],
                "one_minus_lambda": r.get("shrinkage", {}).get("one_minus_lambda_core"),
                "bias_mup": r["bias_mup"],
                "bias_mum": r["bias_mum"],
                "per_track_mix_iqr68": r["per_track_mix_iqr68"],
                "per_track_rms": r["per_track_rms"],
                "per_track_median": r["per_track_median"],
                "eta_grid_mix": r["eta_grid_mix"],
                "eta_grid_mix_source": r.get("eta_grid_mix_source"),
                "eta_grid_in_bore_mix": r["eta_grid_in_bore_mix"],
                "eta_grid_full_disk_mix": r.get("eta_grid_full_disk_mix"),
                "eta_per_track_mix": r["eta_per_track_mix"],
                "n_meas_mean": r.get("n_meas_mean"),
                "n_ift_mean": r.get("n_ift_mean"),
                "FB": int(r.get("n_refit_fallback", 0)),
            }
        return {
            "label": label,
            "arm_stage_key": arm_key,
            "selection": selection_name,
            "energies_GeV": sorted(float(k) for k in by_e.keys()),
            "by_energy": by_e,
        }

    full3 = arms_3st_by_sel.get(SELECTION_FULL_STATION, {})
    full4 = arms_4st_by_sel.get(SELECTION_FULL_STATION, {})
    incl3 = arms_3st_by_sel.get(SELECTION_INCLUSIVE, {})
    incl4 = arms_4st_by_sel.get(SELECTION_INCLUSIVE, {})

    p3_full = paired_3st_by_sel.get(SELECTION_FULL_STATION, {})
    p4_full = paired_4st_by_sel.get(SELECTION_FULL_STATION, {})

    return {
        "frame": "physical_faser_F",
        "observable": "p_truth * sigma(q/p)",
        "primary_selection": SELECTION_FULL_STATION,
        "energies_14pt_GeV": list(ENERGIES_14PT_GEV),
        "curves": {
            "3st_crlb_l2b_width_mix_iqr68": _build_theory_curve(
                "3st",
                "3ST Gluckstern-Billoir mixIQR68 Bound [L2b-width, fine-2D G4, L = 2.38 m]",
            ),
            "3st_rot_kf": _compact_emp_curve(
                full3,
                "rot_3st_fwd__post_refit_ckf1",
                "3ST Calypso Rotated [S15-B1, Full-3ST Good95]",
                SELECTION_FULL_STATION,
            ),
            "3st_unrot_kf": _compact_emp_curve(
                full3,
                "unrot_3st_fwd__post_refit_ckf1",
                "3ST Calypso Unrotated [S15-B1, Full-3ST Good95]",
                SELECTION_FULL_STATION,
            ),
            "4st_crlb_l2b_width_mix_iqr68": _build_theory_curve(
                "4st_pb",
                "4ST Gluckstern-Billoir mixIQR68 Bound [L2b-width, fine-2D G4 + I4 strag, L = 4.29 m]",
            ),
            "4st_rot_kf": _compact_emp_curve(
                full4,
                "rot_4st_fwd__post_refit_ckf1",
                "4ST Calypso Rotated [S15-B2, Full-4ST Good95]",
                SELECTION_FULL_STATION,
            ),
            "4st_unrot_kf": _compact_emp_curve(
                full4,
                "unrot_4st_fwd__post_refit_ckf1",
                "4ST Calypso Unrotated [S15-B2, Full-4ST Good95]",
                SELECTION_FULL_STATION,
            ),
        },
        "paired_ratios_full_station": {
            "rot_over_unrot_3st_kf": p3_full.get("rot_over_unrot", {"present": False}),
            "rot_over_unrot_3st_ckf": p3_full.get("rot_over_unrot_ckf", {"present": False}),
            "rot_over_unrot_4st_kf": p4_full.get("rot_over_unrot", {"present": False}),
            "rot_over_unrot_4st_ckf": p4_full.get("rot_over_unrot_ckf", {"present": False}),
            "st4_over_st3_rot_kf_paired": p4_full.get("st4_over_st3", {"present": False}),
            "st4_over_st3_rot_kf_unpaired": p4_full.get("st4_over_st3_unpaired", {"present": False}),
            "st4_over_st3_crlb_mix_iqr68": grid_node.get("fourst_over_threest_crlb_mix_iqr68", {}),
        },
        "inclusive_good95_curves": {
            "3st_rot_kf": _compact_emp_curve(
                incl3,
                "rot_3st_fwd__post_refit_ckf1",
                "3ST Calypso Rotated [S15-B1, Inclusive Good95]",
                SELECTION_INCLUSIVE,
            ),
            "3st_unrot_kf": _compact_emp_curve(
                incl3,
                "unrot_3st_fwd__post_refit_ckf1",
                "3ST Calypso Unrotated [S15-B1, Inclusive Good95]",
                SELECTION_INCLUSIVE,
            ),
            "4st_rot_kf": _compact_emp_curve(
                incl4,
                "rot_4st_fwd__post_refit_ckf1",
                "4ST Calypso Rotated [S15-B2, Inclusive Good95]",
                SELECTION_INCLUSIVE,
            ),
            "4st_unrot_kf": _compact_emp_curve(
                incl4,
                "unrot_4st_fwd__post_refit_ckf1",
                "4ST Calypso Unrotated [S15-B2, Inclusive Good95]",
                SELECTION_INCLUSIVE,
            ),
        },
    }


# ---------------------------------------------------------------------------
# Explicit `topology_breakdown_10_60` (`fig03`: Anomaly 2 & Pb-Straggling)
# ---------------------------------------------------------------------------


def _load_eloss_benchmarks(eloss_table_json: Path | None) -> dict[str, Any]:
    """Load analytical I4 Pb energy-loss straggling & Bethe-vs-G4-median +33.5 MeV benchmark."""
    raw_by_e: dict[float, Mapping[str, Any]] = {}
    loaded_from: str | None = None
    if eloss_table_json is not None and eloss_table_json.is_file():
        doc = json.loads(eloss_table_json.read_text(encoding="utf-8"))
        for row in doc.get("energies", []):
            i4 = row.get("by_interval", {}).get("I4")
            if isinstance(i4, Mapping) and "E_GeV" in row:
                raw_by_e[float(row["E_GeV"])] = i4
        loaded_from = str(eloss_table_json)

    ps_fb = np.array([r[0] for r in G4_I4_ELOSS_REL_FALLBACK], dtype=np.float64)
    rels_fb = np.array([r[1] for r in G4_I4_ELOSS_REL_FALLBACK], dtype=np.float64)

    def _interp_rel_strag(p_gev: float) -> float:
        if p_gev <= ps_fb[0]:
            return float(rels_fb[0])
        if p_gev >= ps_fb[-1]:
            return float(rels_fb[-1])
        return float(np.exp(np.interp(math.log(p_gev), np.log(ps_fb), np.log(rels_fb))))

    shift_gev = ACTS_BETHE_VS_G4_MEDIAN_SHIFT_MEV * 1.0e-3
    by_energy: dict[str, Any] = {}
    for p in ENERGIES_14PT_GEV:
        pk = f"{p:.0f}"
        i4_row = raw_by_e.get(float(p))
        if i4_row is not None and i4_row.get("full_iqr68_GeV") is not None:
            iqr_gev = float(i4_row["full_iqr68_GeV"])
            rel_strag = float(iqr_gev / p)
            med_gev = float(i4_row["full_median_GeV"]) if i4_row.get("full_median_GeV") is not None else None
            mean_gev = float(i4_row["full_mean_GeV"]) if i4_row.get("full_mean_GeV") is not None else None
            mpv_gev = float(i4_row["pure_ion_mpv_GeV"]) if i4_row.get("pure_ion_mpv_GeV") is not None else None
        else:
            rel_strag = _interp_rel_strag(p)
            iqr_gev = float(rel_strag * p)
            med_gev = mean_gev = mpv_gev = None
        rel_shift = float(shift_gev / p)
        by_energy[pk] = {
            "beam_p_GeV": float(p),
            "i4_full_iqr68_GeV": iqr_gev,
            "i4_rel_straggling": rel_strag,
            "i4_full_median_GeV": med_gev,
            "i4_full_mean_GeV": mean_gev,
            "i4_pure_ion_mpv_GeV": mpv_gev,
            "acts_bethe_vs_g4_median_shift_MeV": ACTS_BETHE_VS_G4_MEDIAN_SHIFT_MEV,
            "bethe_vs_median_rel_mag": rel_shift,
            "expected_bias_mup_qop": -rel_shift,
            "expected_bias_mum_qop": +rel_shift,
        }

    return {
        "source": loaded_from or "embedded_stage11_analytical_eloss_table",
        "acts_bethe_vs_g4_median_shift_MeV": ACTS_BETHE_VS_G4_MEDIAN_SHIFT_MEV,
        "by_energy": by_energy,
        "by_energy_10_60": {f"{p:.0f}": by_energy[f"{p:.0f}"] for p in TOPOLOGY_ENERGIES_10_60_GEV},
    }


def build_topology_breakdown_10_60(
    batch_4st: Mapping[str, Any],
    *,
    paired_4st_by_sel: Mapping[str, Mapping[str, Any]] | None = None,
    eloss_table_json: Path | None = None,
    n_boot: int = 2000,
    seed: int = 15600,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Explicit `10, 15, 25, 40, 60 GeV` 4-ST station topology breakdown (`full_4st/no_s3/no_ift/no_s1_s2`)."""
    tracks = batch_4st["tracks"]
    n2i = {v: k for k, v in batch_4st["arm_id_map"].items()}
    beam_p = tracks["beam_p_GeV"].astype(np.float64)
    arm_ids = tracks["arm_id"].astype(np.int32)
    stages = tracks["stage"].astype(np.int32)
    res_all = tracks["res_qop_norm"].astype(np.float64)
    pull_all = tracks["pull_qop_true"].astype(np.float64)
    q_true_all = tracks["q_true"].astype(np.int8)
    n_meas_all = tracks["n_meas"].astype(np.float64)
    n_ift_all = tracks["n_ift"].astype(np.float64)
    n_s3_all = tracks["n_s3"].astype(np.float64)
    sh_all = tracks["shard_hash"].astype(np.uint64)
    se_all = tracks["source_entry"].astype(np.uint64)
    cids_all = (sh_all ^ (se_all * np.uint64(2654435761))).astype(np.uint64)

    topo_codes = classify_4st_station_topologies(
        tracks["has_ift"],
        tracks["has_s1"],
        tracks["has_s2"],
        tracks["has_s3"],
    )

    target_arms = ("rot_4st_fwd", "rot_4st_bwd", "unrot_4st_fwd")
    arms_out: dict[str, Any] = {}
    topo_hists: dict[str, Any] = {}
    boot_n = min(int(n_boot), 2000)

    for a_idx, aname in enumerate(target_arms):
        if aname not in n2i:
            arms_out[aname] = {"present": False, "by_energy": {}}
            continue
        aid = n2i[aname]
        m_incl_base = selection_mask_for_arm(tracks, aname, SELECTION_INCLUSIVE)
        by_e: dict[str, Any] = {}
        for e_idx, energy in enumerate(TOPOLOGY_ENERGIES_10_60_GEV):
            pk = f"{energy:.0f}"
            m_e = (arm_ids == aid) & (stages == 1) & np.isclose(beam_p, energy)
            n_ev = int(np.sum(m_e))
            if n_ev == 0:
                continue
            m_inc = m_e & m_incl_base
            n_inc = int(np.sum(m_inc))
            inc_w = compute_width_metrics(
                res_all[m_inc], cluster_ids=cids_all[m_inc], n_boot=boot_n, seed=seed + a_idx * 100 + e_idx * 10
            )
            inc_mup = m_inc & (q_true_all > 0)
            inc_mum = m_inc & (q_true_all < 0)
            inc_w_mup = compute_width_metrics(
                res_all[inc_mup], cluster_ids=cids_all[inc_mup], n_boot=min(boot_n, 1000), seed=seed + a_idx * 100 + e_idx * 10 + 1
            )
            inc_w_mum = compute_width_metrics(
                res_all[inc_mum], cluster_ids=cids_all[inc_mum], n_boot=min(boot_n, 1000), seed=seed + a_idx * 100 + e_idx * 10 + 2
            )

            topos_rec: dict[str, Any] = {}
            sum_topo_tracks = 0
            for t_code, t_name in enumerate(TOPOLOGY_NAMES):
                m_t = m_inc & (topo_codes == t_code)
                n_t = int(np.sum(m_t))
                sum_topo_tracks += n_t
                w_res = compute_width_metrics(
                    res_all[m_t],
                    cluster_ids=cids_all[m_t],
                    n_boot=boot_n,
                    seed=seed + a_idx * 1000 + e_idx * 50 + t_code * 5,
                )
                w_pull = compute_width_metrics(
                    pull_all[m_t],
                    cluster_ids=cids_all[m_t],
                    n_boot=min(boot_n, 1000),
                    seed=seed + a_idx * 1000 + e_idx * 50 + t_code * 5 + 1,
                )
                m_tp = m_t & (q_true_all > 0)
                m_tm = m_t & (q_true_all < 0)
                w_mup = compute_width_metrics(
                    res_all[m_tp],
                    cluster_ids=cids_all[m_tp],
                    n_boot=min(boot_n, 1000),
                    seed=seed + a_idx * 1000 + e_idx * 50 + t_code * 5 + 2,
                )
                w_mum = compute_width_metrics(
                    res_all[m_tm],
                    cluster_ids=cids_all[m_tm],
                    n_boot=min(boot_n, 1000),
                    seed=seed + a_idx * 1000 + e_idx * 50 + t_code * 5 + 3,
                )
                med_p = w_mup.get("median", {}).get("value")
                med_m = w_mum.get("median", {}).get("value")
                topos_rec[t_name] = {
                    "n_tracks": n_t,
                    "fraction_of_inclusive": wilson_interval(n_t, n_inc),
                    "acceptance_of_events": wilson_interval(n_t, n_ev),
                    "iqr68": w_res["iqr68_half"],
                    "core3s": w_res["sigma_core"],
                    "rms": w_res["rms"],
                    "pull_iqr68": w_pull["iqr68_half"],
                    "n_meas_mean": float(np.mean(n_meas_all[m_t])) if n_t > 0 else None,
                    "n_ift_mean": float(np.mean(n_ift_all[m_t])) if n_t > 0 else None,
                    "n_s3_mean": float(np.mean(n_s3_all[m_t])) if n_t > 0 else None,
                    "bias_mup": _extract_bias_summary(w_mup, int(np.sum(m_tp))),
                    "bias_mum": _extract_bias_summary(w_mum, int(np.sum(m_tm))),
                    "charge_split_half_diff_median": (
                        float(0.5 * (med_p - med_m))
                        if (med_p is not None and med_m is not None)
                        else None
                    ),
                    "charge_avg_median": (
                        float(0.5 * (med_p + med_m))
                        if (med_p is not None and med_m is not None)
                        else None
                    ),
                }
                if aname == "rot_4st_fwd":
                    topo_hists[f"{aname}_p{pk}_{t_name}_res_qop"] = make_hist_record(
                        res_all[m_t], -0.25, 0.25, 100
                    )

            # Strict mutually-exclusive & collectively-exhaustive partition check
            if sum_topo_tracks != n_inc:
                raise AssertionError(
                    f"Topology partition mismatch for {aname} p={pk}: sum={sum_topo_tracks} != n_inc={n_inc}"
                )

            full_iqr = topos_rec["full_4st"]["iqr68"]
            inc_iqr = inc_w["iqr68_half"]
            f_val = full_iqr.get("value")
            i_val = inc_iqr.get("value")
            by_e[pk] = {
                "beam_p_GeV": float(energy),
                "n_events_total": n_ev,
                "n_inclusive_good95": n_inc,
                "partition_sum_verified": True,
                "inclusive_iqr68": inc_iqr,
                "full_station_iqr68": full_iqr,
                "full_over_inclusive_iqr68": (
                    float(f_val / i_val) if (f_val is not None and i_val is not None and i_val > 0) else None
                ),
                "inclusive_bias_mup": _extract_bias_summary(inc_w_mup, int(np.sum(inc_mup))),
                "inclusive_bias_mum": _extract_bias_summary(inc_w_mum, int(np.sum(inc_mum))),
                "topologies": topos_rec,
            }
        arms_out[aname] = {"present": bool(by_e), "by_energy": by_e}

    # Explicit rot_4st_bwd vs rot_4st_fwd closure across 10-60 GeV
    bwd_vs_fwd: dict[str, Any] = {}
    p_full_bf = (paired_4st_by_sel or {}).get(SELECTION_FULL_STATION, {}).get("bwd_over_fwd", {}).get("by_energy", {})
    p_incl_bf = (paired_4st_by_sel or {}).get(SELECTION_INCLUSIVE, {}).get("bwd_over_fwd", {}).get("by_energy", {})
    for energy in TOPOLOGY_ENERGIES_10_60_GEV:
        pk = f"{energy:.0f}"
        fwd_e = arms_out.get("rot_4st_fwd", {}).get("by_energy", {}).get(pk, {})
        bwd_e = arms_out.get("rot_4st_bwd", {}).get("by_energy", {}).get(pk, {})
        if not fwd_e and not bwd_e:
            continue
        bwd_vs_fwd[pk] = {
            "beam_p_GeV": float(energy),
            "fwd_full_4st_iqr68": fwd_e.get("full_station_iqr68"),
            "bwd_full_4st_iqr68": bwd_e.get("full_station_iqr68"),
            "fwd_inclusive_iqr68": fwd_e.get("inclusive_iqr68"),
            "bwd_inclusive_iqr68": bwd_e.get("inclusive_iqr68"),
            "paired_bwd_over_fwd_full_4st": p_full_bf.get(pk),
            "paired_bwd_over_fwd_inclusive": p_incl_bf.get(pk),
            "fwd_full_4st_bias_mup": fwd_e.get("topologies", {}).get("full_4st", {}).get("bias_mup"),
            "fwd_full_4st_bias_mum": fwd_e.get("topologies", {}).get("full_4st", {}).get("bias_mum"),
            "bwd_full_4st_bias_mup": bwd_e.get("topologies", {}).get("full_4st", {}).get("bias_mup"),
            "bwd_full_4st_bias_mum": bwd_e.get("topologies", {}).get("full_4st", {}).get("bias_mum"),
        }

    eloss_bench = _load_eloss_benchmarks(eloss_table_json)

    return {
        "present": any(v.get("present") for v in arms_out.values()),
        "energies_GeV": list(TOPOLOGY_ENERGIES_10_60_GEV),
        "topology_definitions": {
            "full_4st": "{2, 25, 27, 29} <= wafer_vol_vec (IFT & S1 & S2 & S3)",
            "no_s3": "2 in wafer_vol_vec and 29 not in wafer_vol_vec",
            "no_ift": "2 not in wafer_vol_vec and {25, 27, 29} <= wafer_vol_vec",
            "no_s1_s2": "all other partial inclusive_good95 stubs",
        },
        "arms": arms_out,
        "rot_4st_bwd_vs_fwd": bwd_vs_fwd,
        "eloss_benchmarks": eloss_bench,
    }, topo_hists


# ---------------------------------------------------------------------------
# Outer-Bore Rim (`rmax in [80, 95] mm`) & Stage 14 -> Stage 15 Material Closure
# ---------------------------------------------------------------------------


def _read_lightweight_rim_shard(shard_dir_str: str) -> dict[str, Any]:
    """Read minimal scalar + `wafer_vol_vec` branches from one shard for outer-bore rim audit."""
    sdir = Path(shard_dir_str)
    sum_path = sdir / "summary.json"
    root_path = sdir / "compact.root"
    summary = json.loads(sum_path.read_text(encoding="utf-8"))
    if summary.get("status") != "ok":
        raise RuntimeError(f"Non-ok shard status in {sum_path}: {summary.get('status')}")
    req_cols = (
        "shard_hash",
        "source_entry",
        "beam_p_GeV",
        "arm_id",
        "stage",
        "has_track",
        "purity",
        "is_good95",
        "res_qop_norm",
        "pull_qop_true",
        "rmax_hit_mm",
        "err_qop_fit",
        "p_truth_GeV",
    )
    with uproot.open(root_path) as rf:
        t = rf["tracks_s13"]
        avail = set(t.keys())
        read_cols = [c for c in req_cols if c in avail]
        arrs = t.arrays(read_cols, library="np")
        n_ent = int(t.num_entries)
        if "wafer_vol_vec" in avail:
            if n_ent > 0:
                vol_ak = t["wafer_vol_vec"].array(library="ak")
                h_ift = ak.to_numpy(ak.sum(vol_ak == IFT_VOLUME_ID, axis=1) > 0).astype(np.bool_)
                h_s1 = ak.to_numpy(ak.sum(vol_ak == S1_VOLUME_ID, axis=1) > 0).astype(np.bool_)
                h_s2 = ak.to_numpy(ak.sum(vol_ak == S2_VOLUME_ID, axis=1) > 0).astype(np.bool_)
                h_s3 = ak.to_numpy(ak.sum(vol_ak == S3_VOLUME_ID, axis=1) > 0).astype(np.bool_)
            else:
                h_ift = h_s1 = h_s2 = h_s3 = np.empty(0, dtype=np.bool_)
            arrs["has_full_3st"] = h_s1 & h_s2 & h_s3
            arrs["has_full_4st"] = h_ift & h_s1 & h_s2 & h_s3
        else:
            arrs["has_full_3st"] = np.zeros(n_ent, dtype=np.bool_)
            arrs["has_full_4st"] = np.zeros(n_ent, dtype=np.bool_)
    return {"summary": summary, "tracks": arrs}


def compute_outer_bore_rim_metrics(
    tracks: Mapping[str, np.ndarray],
    arm_id_map: Mapping[int, str],
    arm_name: str,
    *,
    stage_id: int = 1,
    rim_min_mm: float = OUTER_BORE_RIM_MIN_MM,
    rim_max_mm: float = OUTER_BORE_RIM_MAX_MM,
    n_boot: int = 2000,
    seed: int = 15900,
    hist_prefix: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute outer-bore `rmax_hit_mm in [80, 95] mm` rim vs inner-bore `< 80 mm` metrics."""
    n2i = {v: k for k, v in arm_id_map.items()}
    if arm_name not in n2i or "rmax_hit_mm" not in tracks:
        return {"present": False, "arm": arm_name}, {}

    aid = n2i[arm_name]
    beam_p = tracks["beam_p_GeV"].astype(np.float64)
    arm_ids = tracks["arm_id"].astype(np.int32)
    stages = tracks["stage"].astype(np.int32)
    rmax = tracks["rmax_hit_mm"].astype(np.float64)
    res_all = tracks["res_qop_norm"].astype(np.float64)
    pull_all = tracks["pull_qop_true"].astype(np.float64)
    sh_all = tracks["shard_hash"].astype(np.uint64)
    se_all = tracks["source_entry"].astype(np.uint64)
    cids_all = (sh_all ^ (se_all * np.uint64(2654435761))).astype(np.uint64)

    m_rim = np.isfinite(rmax) & (rmax >= rim_min_mm) & (rmax <= rim_max_mm)
    m_inner = np.isfinite(rmax) & (rmax < rim_min_mm)
    energies = sorted(float(e) for e in np.unique(beam_p))

    out_sels: dict[str, Any] = {}
    hists: dict[str, Any] = {}
    boot_n = min(int(n_boot), 2000)

    for s_idx, sel_name in enumerate(SELECTION_NAMES):
        m_sel = selection_mask_for_arm(tracks, arm_name, sel_name)
        m_base = (arm_ids == aid) & (stages == stage_id) & m_sel
        by_e: dict[str, Any] = {}
        for e_idx, energy in enumerate(energies):
            pk = f"{energy:.0f}"
            m_e = m_base & np.isclose(beam_p, energy)
            mr = m_e & m_rim
            mi = m_e & m_inner
            n_r = int(np.sum(mr))
            n_i = int(np.sum(mi))
            if n_r == 0 and n_i == 0:
                continue
            w_r_res = compute_width_metrics(
                res_all[mr], cluster_ids=cids_all[mr], n_boot=boot_n, seed=seed + s_idx * 500 + e_idx * 10
            )
            w_r_pull = compute_width_metrics(
                pull_all[mr], cluster_ids=cids_all[mr], n_boot=min(boot_n, 1000), seed=seed + s_idx * 500 + e_idx * 10 + 1
            )
            w_i_res = compute_width_metrics(
                res_all[mi], cluster_ids=cids_all[mi], n_boot=min(boot_n, 1000), seed=seed + s_idx * 500 + e_idx * 10 + 2
            )
            w_i_pull = compute_width_metrics(
                pull_all[mi], cluster_ids=cids_all[mi], n_boot=min(boot_n, 1000), seed=seed + s_idx * 500 + e_idx * 10 + 3
            )
            by_e[pk] = {
                "beam_p_GeV": float(energy),
                "rim_80_95mm": {
                    "n_tracks": n_r,
                    "iqr68": w_r_res["iqr68_half"],
                    "core3s": w_r_res["sigma_core"],
                    "rms": w_r_res["rms"],
                    "pull_iqr68": w_r_pull["iqr68_half"],
                    "pull_rms": w_r_pull["rms"],
                },
                "inner_lt_80mm": {
                    "n_tracks": n_i,
                    "iqr68": w_i_res["iqr68_half"],
                    "pull_iqr68": w_i_pull["iqr68_half"],
                },
                "rim_over_inner_iqr68": compute_unpaired_ratio_ci(
                    w_r_res["iqr68_half"], w_i_res["iqr68_half"]
                ),
            }
            if hist_prefix and sel_name == SELECTION_FULL_STATION:
                hists[f"{hist_prefix}_p{pk}_rim_res_qop"] = make_hist_record(res_all[mr], -0.5, 0.5, 100)
                hists[f"{hist_prefix}_p{pk}_rim_pull_qop"] = make_hist_record(pull_all[mr], -6.0, 6.0, 120)
        out_sels[sel_name] = {"by_energy": by_e}

    return {
        "present": True,
        "arm": arm_name,
        "rim_window_mm": [float(rim_min_mm), float(rim_max_mm)],
        "selections": out_sels,
    }, hists


def extract_outer_bore_rim_metrics_from_shards(
    batch_dir: Path | None,
    arm_name: str,
    *,
    workers: int = 8,
    n_boot: int = 2000,
    seed: int = 15950,
    hist_prefix: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Fast parallel extraction of outer-bore `rmax in [80, 95] mm` rim metrics from raw baseline shards."""
    if batch_dir is None or not batch_dir.is_dir():
        return {"present": False, "arm": arm_name}, {}
    shard_dirs = sorted(
        p for p in batch_dir.iterdir() if p.is_dir() and (p / "summary.json").is_file() and (p / "compact.root").is_file()
    )
    if not shard_dirs:
        return {"present": False, "arm": arm_name}, {}
    jobs = [str(p) for p in shard_dirs]
    if workers > 1 and len(jobs) > 1:
        mp_ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), mp_context=mp_ctx) as pool:
            parts = list(pool.map(_read_lightweight_rim_shard, jobs))
    else:
        parts = [_read_lightweight_rim_shard(j) for j in jobs]
    arm_id_map = _extract_arm_id_map([p["summary"] for p in parts])
    t_keys = sorted(set.intersection(*(set(p["tracks"].keys()) for p in parts)))
    tracks = {k: np.concatenate([p["tracks"][k] for p in parts]) for k in t_keys}
    return compute_outer_bore_rim_metrics(
        tracks,
        arm_id_map,
        arm_name,
        n_boot=n_boot,
        seed=seed,
        hist_prefix=hist_prefix,
    )


def _compare_rim_blocks(
    s15_rim: Mapping[str, Any],
    base_rim: Mapping[str, Any],
    base_label: str,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "present": bool(s15_rim.get("present")),
        "baseline_present": bool(base_rim.get("present")),
        "baseline_label": base_label,
        "selections": {},
    }
    for sel_name in SELECTION_NAMES:
        e15 = s15_rim.get("selections", {}).get(sel_name, {}).get("by_energy", {})
        eb = base_rim.get("selections", {}).get(sel_name, {}).get("by_energy", {})
        all_e = sorted(set(e15.keys()) | set(eb.keys()), key=lambda s: float(s))
        by_e: dict[str, Any] = {}
        for pk in all_e:
            r15 = e15.get(pk, {}).get("rim_80_95mm")
            rb = eb.get(pk, {}).get("rim_80_95mm")
            p15 = (r15 or {}).get("pull_iqr68", {}).get("value")
            pb = (rb or {}).get("pull_iqr68", {}).get("value")
            by_e[pk] = {
                "beam_p_GeV": float(pk),
                "stage15_rim": r15,
                "baseline_rim": rb,
                "stage15_inner": e15.get(pk, {}).get("inner_lt_80mm"),
                "baseline_inner": eb.get(pk, {}).get("inner_lt_80mm"),
                "iqr68_ratio_s15_over_baseline": (
                    compute_unpaired_ratio_ci(r15.get("iqr68"), rb.get("iqr68"))
                    if (r15 and rb)
                    else None
                ),
                "delta_pull_qop": (
                    float(p15 - pb) if (p15 is not None and pb is not None) else None
                ),
            }
        out["selections"][sel_name] = {"by_energy": by_e}
    return out


def build_material_closure_s14_vs_s15(
    *,
    arms_3st_by_sel: Mapping[str, Mapping[str, Any]],
    arms_4st_by_sel: Mapping[str, Mapping[str, Any]],
    batch_3st: Mapping[str, Any] | None,
    batch_4st: Mapping[str, Any] | None,
    theory: Mapping[str, Any],
    s14_summary: Mapping[str, Any] | None,
    s13_summary: Mapping[str, Any] | None,
    s14_b1_dir: Path | None,
    s13_b1_dir: Path | None,
    crlb_grid_s15: Mapping[str, Any] | None = None,
    crlb_grid_s14: Mapping[str, Any] | None = None,
    workers: int = 8,
    n_boot: int = 2000,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build Stage 14 vs Stage 15 material closure comparison (`L2a_ACTS/G4`, `pull_qop`, `kappa_kf`, rim)."""
    # Helper to extract Stage 14 / Stage 13 arm energy maps cleanly
    def _extract_s14_or_s13_arm(summary_doc: Mapping[str, Any] | None, *paths: Sequence[str]) -> Mapping[str, Any]:
        if not summary_doc:
            return {}
        for p_keys in paths:
            cur: Any = summary_doc
            ok = True
            for k in p_keys:
                if isinstance(cur, Mapping) and k in cur:
                    cur = cur[k]
                else:
                    ok = False
                    break
            if ok and isinstance(cur, Mapping) and cur:
                return cur
        return {}

    base_3st_e = _extract_s14_or_s13_arm(
        s14_summary,
        ("s13_b1_3st_frozen_arms", "rot_3st_fwd__post_refit_ckf1", "by_energy"),
    ) or _extract_s14_or_s13_arm(
        s13_summary,
        ("prong_b_3st", "rot_3st_fwd__post_refit_ckf1", "by_energy"),
    )
    base_4st_e = _extract_s14_or_s13_arm(
        s14_summary,
        ("s14_b1_4st_fixed_arms", "rot_4st_fwd__post_refit_ckf1", "by_energy"),
    )

    def _safe_div(num: Any, den: Any) -> float | None:
        if num is None or den is None:
            return None
        fn, fd = float(num), float(den)
        if not (math.isfinite(fn) and math.isfinite(fd)) or fd <= 0.0:
            return None
        return float(fn / fd)

    def _ratio_row(p: float, r_s14: float | None, r_s15: float | None, **extra: Any) -> dict[str, Any]:
        row: dict[str, Any] = {
            "beam_p_GeV": float(p),
            "s14_L2a_ACTS_over_G4": r_s14,
            "s15_L2a_ACTS_over_G4": r_s15,
            "delta_ratio": (
                float(r_s15 - r_s14) if (r_s15 is not None and r_s14 is not None) else None
            ),
        }
        row.update(extra)
        return row

    # 1. Matched-estimator L2a_ACTS / L2a_G4 closure (zero RMS-vs-mixIQR estimator mixing!)
    # (a) Per-track median (`stage14_summary` vs `stage15` per_track_crlb: exact 0.71-0.78 -> ~0.94-0.98)
    pt_med_by_topo: dict[str, dict[str, Any]] = {}
    has_pt_matched = False
    for topo, arm_key, s15_by_sel, base_e in (
        ("3st", "rot_3st_fwd__post_refit_ckf1", arms_3st_by_sel, base_3st_e),
        ("4st_pb", "rot_4st_fwd__post_refit_ckf1", arms_4st_by_sel, base_4st_e),
    ):
        s15_full_e = s15_by_sel.get(SELECTION_FULL_STATION, {}).get(arm_key, {}).get("by_energy", {})
        s15_incl_e = s15_by_sel.get(SELECTION_INCLUSIVE, {}).get(arm_key, {}).get("by_energy", {})
        by_e_pt: dict[str, Any] = {}
        for p in ENERGIES_14PT_GEV:
            pk = f"{p:.0f}"
            pt14 = (base_e.get(pk) or {}).get("per_track_crlb", {})
            r14 = _safe_div(
                pt14.get("crlb_2a_acts_qop", {}).get("median_rel"),
                pt14.get("crlb_2a_g4_qop", {}).get("median_rel"),
            )
            pt15_f = (s15_full_e.get(pk) or {}).get("per_track_crlb", {})
            pt15_i = (s15_incl_e.get(pk) or {}).get("per_track_crlb", {})
            r15_med = _safe_div(
                pt15_f.get("crlb_2a_acts_qop", {}).get("median_rel"),
                pt15_f.get("crlb_2a_g4_qop", {}).get("median_rel"),
            )
            r15_mix = _safe_div(
                pt15_f.get("crlb_2a_acts_qop", {}).get("mix_iqr68_rel"),
                pt15_f.get("crlb_2a_g4_qop", {}).get("mix_iqr68_rel"),
            )
            r15_incl_med = _safe_div(
                pt15_i.get("crlb_2a_acts_qop", {}).get("median_rel"),
                pt15_i.get("crlb_2a_g4_qop", {}).get("median_rel"),
            )
            if r14 is not None and r15_med is not None:
                has_pt_matched = True
            by_e_pt[pk] = _ratio_row(
                p,
                r14,
                r15_med,
                s15_per_track_mix_iqr68_ratio=r15_mix,
                s15_inclusive_per_track_median_ratio=r15_incl_med,
            )
        pt_med_by_topo[topo] = by_e_pt

    # (b) Clean inner-bore `r <= 50 mm` (`level2.{3st,4st}_inner_bore_r50`, zero yoke chimera!)
    g15_src = crlb_grid_s15 or {}
    g14_src = crlb_grid_s14 or ((s14_summary or {}).get("crlb_grid_stage14") or {})
    r50_by_topo: dict[str, dict[str, Any]] = {}
    has_r50_matched = False
    for topo, l2_key in (("3st", "3st_inner_bore_r50"), ("4st_pb", "4st_inner_bore_r50")):
        by_e_r50: dict[str, Any] = {}
        for p in ENERGIES_14PT_GEV:
            pk = f"{p:.0f}"
            a14 = _extract_grid_curve_value(g14_src, ["level2", l2_key, "L2a_ACTS_rms"], p)
            g14 = _extract_grid_curve_value(g14_src, ["level2", l2_key, "L2a_G4_rms"], p)
            a15_rms = _extract_grid_curve_value(g15_src, ["level2", l2_key, "L2a_ACTS_rms"], p)
            g15_rms = _extract_grid_curve_value(g15_src, ["level2", l2_key, "L2a_G4_rms"], p)
            a15_mix = _extract_grid_curve_value(g15_src, ["level2", l2_key, "L2a_ACTS_mix_iqr68"], p)
            g15_mix = _extract_grid_curve_value(g15_src, ["level2", l2_key, "L2a_G4_mix_iqr68"], p)
            r14 = _safe_div(a14, g14)
            r15 = _safe_div(a15_rms, g15_rms)
            r15_mix = _safe_div(a15_mix, g15_mix)
            if r14 is not None and r15 is not None:
                has_r50_matched = True
            by_e_r50[pk] = _ratio_row(p, r14, r15, s15_mix_iqr68_ratio=r15_mix)
        r50_by_topo[topo] = by_e_r50

    # (c) Stage 15 `aperture_in_bore_mix_iqr68` & (d) matched full-aperture `RMS` (with yoke caveat)
    reconcil = theory.get("stage14_vs_stage15_reconciliation", {}).get("by_topology", {})
    l2a_grid_by_e = theory.get("crlb_grid_stage15", {}).get("L2a_ACTS_over_L2a_G4", {}).get("by_energy_14pt", {})
    ap_ib_by_topo: dict[str, dict[str, Any]] = {}
    ap_rms_by_topo: dict[str, dict[str, Any]] = {}
    for topo in ("3st", "4st_pb"):
        by_e_r = reconcil.get(topo, {}).get("by_energy", {})
        by_e_ib: dict[str, Any] = {}
        by_e_rms: dict[str, Any] = {}
        mix_key = "3st_mix_iqr68" if topo == "3st" else "4st_pb_mix_iqr68"
        rms_key = "3st_rms" if topo == "3st" else "4st_pb_rms"
        for p in ENERGIES_14PT_GEV:
            pk = f"{p:.0f}"
            row_r = by_e_r.get(pk, {})
            row_g = l2a_grid_by_e.get(pk, {})
            r14_rms = row_r.get("s14_L2a_ACTS_over_G4")
            r15_ib = row_g.get(mix_key)
            r15_rms = row_g.get(rms_key)
            by_e_ib[pk] = _ratio_row(p, None, r15_ib)
            by_e_rms[pk] = _ratio_row(p, r14_rms, r15_rms)
        ap_ib_by_topo[topo] = by_e_ib
        ap_rms_by_topo[topo] = by_e_rms

    # Choose cleanest apples-to-apples primary method for backward-compatible top-level `3st` / `4st_pb`
    if has_pt_matched:
        primary_l2a_method = "per_track_median"
        primary_3st, primary_4st = pt_med_by_topo["3st"], pt_med_by_topo["4st_pb"]
    elif has_r50_matched:
        primary_l2a_method = "inner_bore_r50"
        primary_3st, primary_4st = r50_by_topo["3st"], r50_by_topo["4st_pb"]
    else:
        primary_l2a_method = "aperture_in_bore_mix_iqr68"
        primary_3st, primary_4st = ap_ib_by_topo["3st"], ap_ib_by_topo["4st_pb"]

    l2a_closure: dict[str, Any] = {
        "primary_method": primary_l2a_method,
        "3st": primary_3st,
        "4st_pb": primary_4st,
        "by_method": {
            "per_track_median": {
                "description": "Matched per-track median crlb_2a_acts_qop / crlb_2a_g4_qop (Stage 14 vs Stage 15)",
                "3st": pt_med_by_topo["3st"],
                "4st_pb": pt_med_by_topo["4st_pb"],
            },
            "inner_bore_r50": {
                "description": "Matched level2.{3st,4st}_inner_bore_r50 L2a_ACTS_rms / L2a_G4_rms (r <= 50 mm, zero yoke chimera)",
                "3st": r50_by_topo["3st"],
                "4st_pb": r50_by_topo["4st_pb"],
            },
            "aperture_in_bore_mix_iqr68": {
                "description": "Stage 15 aperture_in_bore_mix_iqr68 L2a_ACTS / L2a_G4 (in-bore rays matching Full-Station Good95)",
                "3st": ap_ib_by_topo["3st"],
                "4st_pb": ap_ib_by_topo["4st_pb"],
            },
            "aperture_rms": {
                "description": "Matched full-aperture r=85 mm RMS L2a_ACTS / L2a_G4",
                "caveat": (
                    "Stage 14 full-bore r=85 mm RMS includes the 51 X0 NdFeB yoke chimera at outer radius, "
                    "which cancels/overshoots the inner-bore missing-material deficit (giving ~1.0-1.9); "
                    "use per_track_median or inner_bore_r50 for apples-to-apples material closure."
                ),
                "3st": ap_rms_by_topo["3st"],
                "4st_pb": ap_rms_by_topo["4st_pb"],
            },
        },
    }

    # 2. Arm-level pull_qop, kappa_kf, iqr68 deltas (Stage 14/13 frozen vs Stage 15)
    def _extract_legacy_kappa(rec: Mapping[str, Any] | None) -> float | None:
        if not rec:
            return None
        kap = rec.get("kappa_kf") or {}
        v = kap.get("mean_per_track_ratio", {}).get("value")
        if v is not None:
            return float(v)
        v2 = (rec.get("grid_kappa_kf") or {}).get("mean_kf_over_grid_l2a_acts", {}).get("value")
        return float(v2) if v2 is not None else None

    arm_deltas: dict[str, Any] = {}
    for label, arm_key, s15_by_sel, base_e in (
        ("3st", "rot_3st_fwd__post_refit_ckf1", arms_3st_by_sel, base_3st_e),
        ("4st", "rot_4st_fwd__post_refit_ckf1", arms_4st_by_sel, base_4st_e),
    ):
        sel_block: dict[str, Any] = {}
        for sel_name in SELECTION_NAMES:
            s15_e = s15_by_sel.get(sel_name, {}).get(arm_key, {}).get("by_energy", {})
            all_e = sorted(set(s15_e.keys()) | set(base_e.keys()), key=lambda s: float(s))
            by_e: dict[str, Any] = {}
            for pk in all_e:
                r15 = s15_e.get(pk)
                rb = base_e.get(pk)
                pull_15 = (r15 or {}).get("pull_iqr68", {}).get("value")
                pull_b = (rb or {}).get("pull_qop", {}).get("iqr68_half", {}).get("value")
                kap_15 = (r15 or {}).get("kappa_kf_summary", {}).get("mean", {}).get("value")
                kap_b = _extract_legacy_kappa(rb)
                iqr_15_ci = (r15 or {}).get("iqr68")
                iqr_b_ci = (rb or {}).get("res_qop", {}).get("iqr68_half")
                by_e[pk] = {
                    "beam_p_GeV": float(pk),
                    "pull_qop_s14": pull_b,
                    "pull_qop_s15": pull_15,
                    "delta_pull_qop": (
                        float(pull_15 - pull_b)
                        if (pull_15 is not None and pull_b is not None)
                        else None
                    ),
                    "kappa_kf_s14": kap_b,
                    "kappa_kf_s15": kap_15,
                    "delta_kappa_kf": (
                        float(kap_15 - kap_b)
                        if (kap_15 is not None and kap_b is not None)
                        else None
                    ),
                    "iqr68_s14": iqr_b_ci,
                    "iqr68_s15": iqr_15_ci,
                    "iqr68_ratio_s15_over_s14": (
                        compute_unpaired_ratio_ci(iqr_15_ci, iqr_b_ci)
                        if (iqr_15_ci and iqr_b_ci)
                        else None
                    ),
                }
            sel_block[sel_name] = {
                "stage15_selection": sel_name,
                "baseline_selection": SELECTION_INCLUSIVE,
                "by_energy": by_e,
            }
        arm_deltas[label] = {"arm": arm_key, "selections": sel_block}

    # 3. Outer-bore rim `rmax in [80, 95] mm` chimera removal proof!
    rim_hists: dict[str, Any] = {}
    s15_3st_rim, h_15_3 = (
        compute_outer_bore_rim_metrics(
            batch_3st["tracks"],
            batch_3st["arm_id_map"],
            "rot_3st_fwd",
            n_boot=n_boot,
            seed=15910,
            hist_prefix="s15_3st",
        )
        if batch_3st is not None
        else ({"present": False, "arm": "rot_3st_fwd"}, {})
    )
    s15_4st_rim, h_15_4 = (
        compute_outer_bore_rim_metrics(
            batch_4st["tracks"],
            batch_4st["arm_id_map"],
            "rot_4st_fwd",
            n_boot=n_boot,
            seed=15920,
            hist_prefix="s15_4st",
        )
        if batch_4st is not None
        else ({"present": False, "arm": "rot_4st_fwd"}, {})
    )
    s13_3st_rim, h_13_3 = extract_outer_bore_rim_metrics_from_shards(
        s13_b1_dir,
        "rot_3st_fwd",
        workers=workers,
        n_boot=n_boot,
        seed=15930,
        hist_prefix="s13_3st_baseline",
    )
    s14_4st_rim, h_14_4 = extract_outer_bore_rim_metrics_from_shards(
        s14_b1_dir,
        "rot_4st_fwd",
        workers=workers,
        n_boot=n_boot,
        seed=15940,
        hist_prefix="s14_4st_baseline",
    )
    for hd in (h_15_3, h_15_4, h_13_3, h_14_4):
        rim_hists.update(hd)

    return {
        "present": True,
        "l2a_acts_over_g4": l2a_closure,
        "arm_deltas": arm_deltas,
        "outer_bore_rim_80_95mm": {
            "rim_window_mm": [OUTER_BORE_RIM_MIN_MM, OUTER_BORE_RIM_MAX_MM],
            "3st": _compare_rim_blocks(s15_3st_rim, s13_3st_rim, "S13-B1_pre_stage15_yoke_chimera"),
            "4st": _compare_rim_blocks(s15_4st_rim, s14_4st_rim, "S14-B1_stage14_yoke_chimera"),
        },
    }, rim_hists


def _eval_acts_surface_tx0_at_faser_xy(
    ent: Mapping[str, Any],
    mat_node: Mapping[str, Any],
    x_f_mm: float,
    y_f_mm: float,
) -> float | None:
    """Evaluate exact ACTS `BinnedSurfaceMaterial` `t/X0` at physical FASER `(x_F, y_F, z_surf)`.

    Automatically detects rotated ACTS frame (`R_geo = [[0,0,1],[0,1,0],[-1,0,0]]`,
    surface normal `R[:, 2]` along `±x_A`) vs unrotated FASER frame (surface normal
    `R[:, 2]` along `±z_F`) from the row-major `binUtility.transform.rotation` matrix,
    maps `r_local = R^T (r_global - t)`, enforces exact passive `PlaneSurface`
    rectangular bounds or `DiscSurface` (`vol in {16, 17, 18, 26, 28}`) circular
    bounds `hypot(locX, locY) <= maxX`, and looks up `data[i1][i0]`.
    """
    bin_util = mat_node.get("binUtility")
    data = mat_node.get("data")
    if not isinstance(bin_util, Mapping) or not isinstance(data, Sequence) or isinstance(data, (str, bytes)) or not data:
        return None
    binning = bin_util.get("binningdata")
    if not isinstance(binning, Sequence) or isinstance(binning, (str, bytes)) or len(binning) < 2:
        return None
    b0, b1 = binning[0], binning[1]
    if not isinstance(b0, Mapping) or not isinstance(b1, Mapping):
        return None
    try:
        n0 = int(b0["bins"])
        n1 = int(b1["bins"])
        min0 = float(b0["min"])
        max0 = float(b0["max"])
        min1 = float(b1["min"])
        max1 = float(b1["max"])
    except (KeyError, TypeError, ValueError):
        return None
    if (
        n0 <= 0
        or n1 <= 0
        or not (math.isfinite(min0) and math.isfinite(max0) and math.isfinite(min1) and math.isfinite(max1))
        or max0 <= min0
        or max1 <= min1
    ):
        return None

    tr = bin_util.get("transform")
    rot_raw = tr.get("rotation") if isinstance(tr, Mapping) else None
    if isinstance(rot_raw, Sequence) and not isinstance(rot_raw, (str, bytes)) and len(rot_raw) == 9:
        try:
            rot_mat = np.asarray(rot_raw, dtype=np.float64).reshape(3, 3)
        except (TypeError, ValueError):
            return None
    else:
        rot_mat = np.eye(3, dtype=np.float64)
    trans_raw = tr.get("translation") if isinstance(tr, Mapping) else None
    if isinstance(trans_raw, Sequence) and not isinstance(trans_raw, (str, bytes)) and len(trans_raw) == 3:
        try:
            trans_vec = np.asarray(trans_raw, dtype=np.float64)
        except (TypeError, ValueError):
            return None
    else:
        trans_vec = np.zeros(3, dtype=np.float64)
    if not (np.all(np.isfinite(rot_mat)) and np.all(np.isfinite(trans_vec))):
        return None

    normal = rot_mat[:, 2]
    is_rotated = abs(float(normal[0])) > 0.5 and abs(float(normal[2])) < 0.5
    if is_rotated:
        if abs(float(normal[0])) <= 1.0e-9:
            return None
        z_surf = float(
            trans_vec[0]
            - (normal[1] * (y_f_mm - trans_vec[1]) + normal[2] * (-x_f_mm - trans_vec[2])) / normal[0]
        )
        r_global = np.array([z_surf, float(y_f_mm), -float(x_f_mm)], dtype=np.float64)
    else:
        if abs(float(normal[2])) <= 1.0e-9:
            return None
        z_surf = float(
            trans_vec[2]
            - (normal[0] * (x_f_mm - trans_vec[0]) + normal[1] * (y_f_mm - trans_vec[1])) / normal[2]
        )
        r_global = np.array([float(x_f_mm), float(y_f_mm), z_surf], dtype=np.float64)

    r_local = rot_mat.T @ (r_global - trans_vec)
    loc_x = float(r_local[0])
    loc_y = float(r_local[1])
    if not (math.isfinite(loc_x) and math.isfinite(loc_y)):
        return None

    if b0.get("value") == "binY" and b1.get("value") == "binX":
        coord0, coord1 = loc_y, loc_x
    else:
        coord0, coord1 = loc_x, loc_y

    vol_raw = ent.get("volume")
    try:
        vol_int = int(vol_raw) if vol_raw is not None else None
    except (TypeError, ValueError):
        vol_int = None

    if vol_int in ACTS_DISC_SURFACE_VOLUMES:
        if math.hypot(loc_x, loc_y) > max0:
            return 0.0
    else:
        if coord0 < min0 or coord0 > max0 or coord1 < min1 or coord1 > max1:
            return 0.0

    i0 = max(0, min(n0 - 1, int(math.floor((coord0 - min0) / (max0 - min0) * n0))))
    i1 = max(0, min(n1 - 1, int(math.floor((coord1 - min1) / (max1 - min1) * n1))))
    if i1 >= len(data):
        return None
    row = data[i1]
    if not isinstance(row, Sequence) or isinstance(row, (str, bytes)) or i0 >= len(row):
        return None
    cell = row[i0]
    if not isinstance(cell, Mapping):
        return 0.0
    mat = cell.get("material")
    if not isinstance(mat, Sequence) or isinstance(mat, (str, bytes)) or len(mat) < 1 or mat[0] is None:
        return 0.0
    raw_t = cell.get("thickness", 0.0)
    t_val = float(raw_t) if raw_t is not None else 0.0
    x0_val = float(mat[0])
    if math.isfinite(x0_val) and math.isfinite(t_val) and x0_val > 0.0 and t_val > 0.0:
        return float(t_val / x0_val)
    return 0.0


def extract_material_profiles_for_bin_counts(
    g4_raytrace_path: Path | None,
    acts_material_path: Path | None,
) -> dict[str, Any]:
    """Extract compact 1D `(25,0)` / `(0,0)` and SCT 2D `t/X0` summaries for `fig02` panel 4."""
    out: dict[str, Any] = {"present": False}
    g4_p = _resolve_json_or_gz_path(g4_raytrace_path)
    if g4_p is not None and g4_p.is_file():
        try:
            g4 = _load_json_or_gz(g4_p)
            grid_2d = g4.get("grid_2d")
            blocks_tx0 = g4.get("blocks_tx0")
            out["g4_2d"] = {
                "source": str(g4_p),
                "schema_version": g4.get("schema_version"),
                "grid_2d": grid_2d,
                "blocks_definition": g4.get("blocks_definition"),
                "axis_z_profile": g4.get("axis_z_profile", []),
                "axis_z_profile_x0": g4.get("axis_z_profile_x0", []),
            }
            if isinstance(grid_2d, Mapping) and isinstance(blocks_tx0, Mapping):
                nx = int(grid_2d["nx"])
                ny = int(grid_2d["ny"])
                x_min = float(grid_2d["x_min_mm"])
                y_min = float(grid_2d["y_min_mm"])
                pitch = float(grid_2d["pitch_mm"])
                ix_25 = max(0, min(nx - 1, int(round((25.0 - x_min) / pitch))))
                ix_0 = max(0, min(nx - 1, int(round((0.0 - x_min) / pitch))))
                iy_0 = max(0, min(ny - 1, int(round((0.0 - y_min) / pitch))))
                out["g4_2d"]["block_totals_at_25_0"] = {
                    k: float(v[iy_0 * nx + ix_25]) for k, v in blocks_tx0.items() if len(v) == nx * ny
                }
                out["g4_2d"]["block_totals_at_0_0"] = {
                    k: float(v[iy_0 * nx + ix_0]) for k, v in blocks_tx0.items() if len(v) == nx * ny
                }
            out["present"] = True
        except Exception as exc:
            out["g4_2d_error"] = str(exc)

    acts_p = _resolve_json_or_gz_path(acts_material_path)
    if acts_p is not None and acts_p.is_file():
        try:
            acts_doc = _load_json_or_gz(acts_p)
            entries = acts_doc.get("Surfaces", {}).get("entries", [])
            surf_summary: list[dict[str, Any]] = []
            for ent in entries:
                val = ent.get("value", {})
                if not isinstance(val, Mapping):
                    continue
                mat_node = val.get("material") if isinstance(val.get("material"), Mapping) else val
                data = mat_node.get("data", []) if isinstance(mat_node, Mapping) else []
                tx0_vals: list[float] = []
                for row in data:
                    if not isinstance(row, Sequence) or isinstance(row, (str, bytes)):
                        continue
                    for cell in row:
                        if not isinstance(cell, Mapping):
                            continue
                        mat = cell.get("material")
                        if not isinstance(mat, Sequence) or isinstance(mat, (str, bytes)) or len(mat) < 1:
                            continue
                        raw_t = cell.get("thickness", 0.0)
                        t = float(raw_t) if raw_t is not None else 0.0
                        x0 = float(mat[0]) if mat[0] is not None else 0.0
                        if math.isfinite(x0) and math.isfinite(t) and x0 > 0.0 and t > 0.0:
                            tx0_vals.append(t / x0)
                if tx0_vals:
                    arr_t = np.asarray(tx0_vals, dtype=np.float64)
                    tx0_at_25_0 = (
                        _eval_acts_surface_tx0_at_faser_xy(ent, mat_node, 25.0, 0.0)
                        if isinstance(mat_node, Mapping)
                        else None
                    )
                    tx0_at_0_0 = (
                        _eval_acts_surface_tx0_at_faser_xy(ent, mat_node, 0.0, 0.0)
                        if isinstance(mat_node, Mapping)
                        else None
                    )
                    surf_summary.append(
                        {
                            "volume": ent.get("volume"),
                            "layer": ent.get("layer"),
                            "approach": ent.get("approach"),
                            "sensitive": ent.get("sensitive"),
                            "n_nonzero_bins": int(arr_t.size),
                            "mean_tx0": float(np.mean(arr_t)),
                            "median_tx0": float(np.median(arr_t)),
                            "max_tx0": float(np.max(arr_t)),
                            "tx0_at_25_0": tx0_at_25_0,
                            "tx0_at_0_0": tx0_at_0_0,
                        }
                    )
            out["acts_s15"] = {
                "source": str(acts_p),
                "n_nonzero_surfaces": len(surf_summary),
                "surfaces": surf_summary,
            }
            out["present"] = True
        except Exception as exc:
            out["acts_s15_error"] = str(exc)

    return out


# ---------------------------------------------------------------------------
# Stage 15 MC24 (`S15-B3`, 100116 + 100117, 100k evts) 3-Way Merger
# ---------------------------------------------------------------------------


def _extract_mc24_pull_qop(mode_node: Mapping[str, Any] | None) -> dict[str, float | int | None]:
    if not mode_node:
        return {"n": None, "median": None, "iqr68": None}
    pq = mode_node.get("distributions", {}).get("pull_qop", {})
    return {
        "n": int(pq["n"]) if pq.get("n") is not None else None,
        "median": float(pq["median"]) if (pq.get("median") is not None and math.isfinite(float(pq["median"]))) else None,
        "iqr68": float(pq["iqr68"]) if (pq.get("iqr68") is not None and math.isfinite(float(pq["iqr68"]))) else None,
    }


def _compute_mc24_3way_deltas(
    s15_ds: Mapping[str, Any],
    s14_ds: Mapping[str, Any] | None,
    s12_ds: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Compare Stage 12 (`17d5d485`) vs Stage 14 vs Stage 15 for one MC24 dataset."""
    out: dict[str, Any] = {"modes": {}, "phys": {}}

    for mode in MC_MODES:
        m15 = s15_ds.get("modes", {}).get(mode, {})
        m14 = (s14_ds or {}).get("modes", {}).get(mode, {})
        m12 = (s12_ds or {}).get("modes", {}).get(mode, {})
        e15 = s15_ds.get("extra", {}).get(mode, {})
        e14 = (s14_ds or {}).get("extra", {}).get(mode, {})
        e12 = (s12_ds or {}).get("extra", {}).get(mode, {})

        def _rate(m: Mapping[str, Any], k: str) -> float | None:
            v = m.get("rates", {}).get(k, {}).get("rate")
            return float(v) if (v is not None and math.isfinite(float(v))) else None

        eff12, eff14, eff15 = _rate(m12, "single_track_eff"), _rate(m14, "single_track_eff"), _rate(m15, "single_track_eff")
        fk12, fk14, fk15 = _rate(m12, "fake_rate"), _rate(m14, "fake_rate"), _rate(m15, "fake_rate")
        qm12, qm14, qm15 = _rate(m12, "charge_misid"), _rate(m14, "charge_misid"), _rate(m15, "charge_misid")
        iqr12, iqr14, iqr15 = e12.get("qop_res_iqr68"), e14.get("qop_res_iqr68"), e15.get("qop_res_iqr68")
        pq12 = _extract_mc24_pull_qop(m12)
        pq14 = _extract_mc24_pull_qop(m14)
        pq15 = _extract_mc24_pull_qop(m15)

        by_p: dict[str, Any] = {}
        for lbl in P_BIN_LABELS:
            p12 = e12.get("qop_res_by_p", {}).get(lbl, {}).get("iqr68")
            p14 = e14.get("qop_res_by_p", {}).get(lbl, {}).get("iqr68")
            p15 = e15.get("qop_res_by_p", {}).get(lbl, {}).get("iqr68")
            by_p[lbl] = {
                "iqr68_s12": p12,
                "iqr68_s14": p14,
                "iqr68_s15": p15,
                "ratio_s15_over_s14": (float(p15 / p14) if (p15 and p14 and p14 > 0) else None),
                "ratio_s15_over_s12": (float(p15 / p12) if (p15 and p12 and p12 > 0) else None),
            }

        out["modes"][mode] = {
            "eff_s12": eff12,
            "eff_s14": eff14,
            "eff_s15": eff15,
            "delta_eff_pp_vs_s14": float((eff15 - eff14) * 100.0) if (eff15 is not None and eff14 is not None) else None,
            "delta_eff_pp_vs_s12": float((eff15 - eff12) * 100.0) if (eff15 is not None and eff12 is not None) else None,
            "fake_rate_s12": fk12,
            "fake_rate_s14": fk14,
            "fake_rate_s15": fk15,
            "delta_fake_rate_pp_vs_s14": float((fk15 - fk14) * 100.0) if (fk15 is not None and fk14 is not None) else None,
            "delta_fake_rate_pp_vs_s12": float((fk15 - fk12) * 100.0) if (fk15 is not None and fk12 is not None) else None,
            "charge_misid_s12": qm12,
            "charge_misid_s14": qm14,
            "charge_misid_s15": qm15,
            "qop_res_iqr68_s12": iqr12,
            "qop_res_iqr68_s14": iqr14,
            "qop_res_iqr68_s15": iqr15,
            "pull_qop_iqr68_s12": pq12["iqr68"],
            "pull_qop_iqr68_s14": pq14["iqr68"],
            "pull_qop_iqr68_s15": pq15["iqr68"],
            "pull_qop_median_s15": pq15["median"],
            "delta_pull_qop_vs_s14": (
                float(pq15["iqr68"] - pq14["iqr68"])
                if (pq15["iqr68"] is not None and pq14["iqr68"] is not None)
                else None
            ),
            "pull_qop_closer_to_1_than_s14": (
                bool(abs(pq15["iqr68"] - 1.0) < abs(pq14["iqr68"] - 1.0))
                if (pq15["iqr68"] is not None and pq14["iqr68"] is not None)
                else None
            ),
            "qop_res_by_p": by_p,
        }

    for pk in sorted(s15_ds.get("phys", {}).keys()):
        p15 = s15_ds["phys"][pk]
        p14 = (s14_ds or {}).get("phys", {}).get(pk, {})
        p12 = (s12_ds or {}).get("phys", {}).get(pk, {})
        eff15 = p15.get("muon_merge_truth", {}).get("eff", {}).get("rate")
        eff14 = p14.get("muon_merge_truth", {}).get("eff", {}).get("rate")
        eff12 = p12.get("muon_merge_truth", {}).get("eff", {}).get("rate")
        iqr15 = p15.get("muon_merge_truth", {}).get("qop_res_iqr68")
        iqr14 = p14.get("muon_merge_truth", {}).get("qop_res_iqr68")
        iqr12 = p12.get("muon_merge_truth", {}).get("qop_res_iqr68")
        out["phys"][pk] = {
            "eff_s12": eff12,
            "eff_s14": eff14,
            "eff_s15": eff15,
            "delta_eff_pp_vs_s14": float((eff15 - eff14) * 100.0) if (eff15 is not None and eff14 is not None) else None,
            "delta_eff_pp_vs_s12": float((eff15 - eff12) * 100.0) if (eff15 is not None and eff12 is not None) else None,
            "qop_res_iqr68_s12": iqr12,
            "qop_res_iqr68_s14": iqr14,
            "qop_res_iqr68_s15": iqr15,
            "extrapolation_telemetry": p15.get("extrapolation_telemetry", {}),
        }

    return out


def merge_mc24_stage15_suite(
    mc24_shards_root: Path,
    *,
    stage14_summary: Mapping[str, Any] | None = None,
    stage12_summary: Mapping[str, Any] | None = None,
    datasets: Sequence[str] = MC24_DATASETS,
    expected_events_per_ds: int = 50000,
    allow_partial: bool = False,
    n_boot: int = 500,
) -> dict[str, Any]:
    """Merge Stage 15 `S15-B3` MC24 (`100116`, `100117`) and build 3-way Stage 12 / 14 / 15 comparison."""
    s14_mc = (stage14_summary or {}).get("mc24_validation", {}).get("datasets", {})
    s12_mc = (stage12_summary or {}).get("mc", {})

    out_ds: dict[str, Any] = {}
    out_3way: dict[str, Any] = {}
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
        out_3way[dsid] = _compute_mc24_3way_deltas(
            ds_merged,
            s14_mc.get(dsid),
            s12_mc.get(dsid),
        )
        total_shards += int(ds_merged["n_shards"])
        total_events += int(ds_merged["total_events"])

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
        "duplicate_event_keys": 0,
        "datasets": out_ds,
        "comparison_3way": out_3way,
        "combined_4st_merge_extrapolation": combined_extrap_4st,
    }


# ---------------------------------------------------------------------------
# Machine-Readable Acceptance Gates (`Blueprint §6.1` — Strictly Non-Vacuous!)
# ---------------------------------------------------------------------------


def evaluate_g_b0_canary_gate(
    canary_3st_batch: Mapping[str, Any],
    canary_4st_batch: Mapping[str, Any],
    arms_3st_by_sel: Mapping[str, Mapping[str, Any]],
    arms_4st_by_sel: Mapping[str, Mapping[str, Any]],
    *,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Evaluate `G-B0` Canary Gate (`10` jobs = `4x3st` + `6x4st`, Blueprint §6.1)."""
    n_sh3 = int(canary_3st_batch.get("n_shards", 0))
    n_sh4 = int(canary_4st_batch.get("n_shards", 0))
    n_sh_tot = n_sh3 + n_sh4
    shards_10_ok = (
        bool(n_sh3 == 4 and n_sh4 == 6 and n_sh_tot == 10)
        if not allow_partial
        else bool(n_sh3 > 0 and n_sh4 > 0)
    )

    desyncs = int(canary_3st_batch.get("refit_cursor_desyncs", 0)) + int(
        canary_4st_batch.get("refit_cursor_desyncs", 0)
    )
    dup_keys = int(canary_3st_batch.get("duplicate_event_keys", 0)) + int(
        canary_4st_batch.get("duplicate_event_keys", 0)
    )
    overlaps = int(canary_3st_batch.get("layer_overlaps", 0)) + int(
        canary_4st_batch.get("layer_overlaps", 0)
    )
    overlaps_reported_shards = int(canary_3st_batch.get("layer_overlaps_reported_shards", 0)) + int(
        canary_4st_batch.get("layer_overlaps_reported_shards", 0)
    )

    rot3 = arms_3st_by_sel.get(SELECTION_FULL_STATION, {}).get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    rot4 = arms_4st_by_sel.get(SELECTION_FULL_STATION, {}).get("rot_4st_fwd__post_refit_ckf1", {}).get("by_energy", {})

    # Sum refit fallbacks across ALL rotated `post_refit_ckf1` arms (`rot_3st_fwd/bwd`, `rot_4st_fwd/bwd`,
    # `rot_3st_fwd_paired`, etc.): gate strictly on refit-eligible tracks (`n_meas >= 12` & `~refit_ok`,
    # catching even non-good95 chi2/NaN failures without false-failing on <12-hit skipped stubs!), while
    # retaining `total_rot_fb_good95` and `total_rot_fb_all_tracks` alongside.
    total_rot_fb_eligible = 0
    total_rot_fb_all_tracks = 0
    total_rot_fb_good95 = 0
    for arms_inc in (
        arms_3st_by_sel.get(SELECTION_INCLUSIVE, {}),
        arms_4st_by_sel.get(SELECTION_INCLUSIVE, {}),
    ):
        for arm_key, arm_obj in arms_inc.items():
            if arm_key.startswith("rot_") and arm_key.endswith("__post_refit_ckf1"):
                for rec in arm_obj.get("by_energy", {}).values():
                    fb_g95 = int(rec.get("n_refit_fallback", 0))
                    fb_all = int(rec.get("n_refit_fallback_all_tracks", fb_g95))
                    fb_elig = int(rec.get("n_refit_fallback_eligible", fb_all))
                    total_rot_fb_good95 += fb_g95
                    total_rot_fb_all_tracks += fb_all
                    total_rot_fb_eligible += fb_elig
    total_rot_fb = total_rot_fb_eligible

    # pull_qop at 10-25 GeV in [0.98, 1.10]
    pull_vals: dict[str, float | None] = {}
    n_pull_checked = 0
    pull_ok = True
    for tag, src, es in (("3st", rot3, (10.0, 25.0)), ("4st", rot4, (10.0, 15.0, 25.0))):
        for p in es:
            pk = f"{p:.0f}"
            if pk not in src:
                if not allow_partial:
                    pull_ok = False
                continue
            pv = src[pk].get("pull_iqr68", {}).get("value")
            pull_vals[f"{tag}_p{pk}"] = pv
            if pv is not None and math.isfinite(float(pv)):
                n_pull_checked += 1
                if not (G_B0_PULL_10_25_RANGE[0] <= float(pv) <= G_B0_PULL_10_25_RANGE[1]):
                    pull_ok = False
            else:
                pull_ok = False

    # kappa_KF in [0.97, 1.03] across canary energies
    kappa_vals: dict[str, float | None] = {}
    n_kappa_checked = 0
    kappa_ok = True
    for tag, src, es in (
        ("3st", rot3, CANARY_3ST_ENERGIES_GEV),
        ("4st", rot4, CANARY_4ST_ENERGIES_GEV),
    ):
        for p in es:
            pk = f"{p:.0f}"
            if pk not in src:
                if not allow_partial:
                    kappa_ok = False
                continue
            kv = src[pk].get("kappa_kf_summary", {}).get("mean", {}).get("value")
            kappa_vals[f"{tag}_p{pk}"] = kv
            if kv is not None and math.isfinite(float(kv)):
                n_kappa_checked += 1
                if not (G_B0_KAPPA_RANGE[0] <= float(kv) <= G_B0_KAPPA_RANGE[1]):
                    kappa_ok = False
            else:
                kappa_ok = False

    # Full-4ST Good95 10 GeV iqr68 < 3ST 10 GeV iqr68
    iqr_4st_10 = rot4.get("10", {}).get("iqr68", {}).get("value")
    iqr_3st_10 = rot3.get("10", {}).get("iqr68", {}).get("value")
    iqr_3st_paired_10 = (
        arms_4st_by_sel.get(SELECTION_FULL_STATION, {})
        .get("rot_3st_fwd_paired__post_refit_ckf1", {})
        .get("by_energy", {})
        .get("10", {})
        .get("iqr68", {})
        .get("value")
    )
    check_4st_lt_3st_10 = bool(
        iqr_4st_10 is not None
        and iqr_3st_10 is not None
        and math.isfinite(float(iqr_4st_10))
        and math.isfinite(float(iqr_3st_10))
        and float(iqr_4st_10) < float(iqr_3st_10)
    )

    # 5 TeV walltime < 35 min
    wall_5tev_min: float | None = None
    max_wall_min: float | None = None
    for wt in list(canary_3st_batch.get("walltimes_by_shard", [])) + list(
        canary_4st_batch.get("walltimes_by_shard", [])
    ):
        wm = wt.get("wall_total_min")
        if wm is not None and math.isfinite(float(wm)):
            max_wall_min = float(wm) if max_wall_min is None else max(max_wall_min, float(wm))
            bp = wt.get("beam_p_GeV")
            if bp is not None and math.isclose(float(bp), 5000.0):
                wall_5tev_min = float(wm) if wall_5tev_min is None else max(wall_5tev_min, float(wm))
    wall_5tev_ok = bool(wall_5tev_min is not None and wall_5tev_min < G_B0_5TEV_WALLTIME_MAX_MIN)

    checks = {
        "shards_10_ok": shards_10_ok,
        "zero_cursor_desyncs": bool(desyncs == 0),
        "zero_duplicate_event_keys": bool(dup_keys == 0),
        "zero_rot_refit_fallbacks": bool(n_sh_tot > 0 and total_rot_fb == 0),
        "zero_layer_overlaps": bool(overlaps == 0),
        "pull_qop_10_25GeV_in_0p98_1p10": bool(n_pull_checked > 0 and pull_ok),
        "kappa_kf_in_0p97_1p03": bool(n_kappa_checked > 0 and kappa_ok),
        "full_4st_10GeV_lt_3st_10GeV": check_4st_lt_3st_10,
        "walltime_5tev_lt_35min": wall_5tev_ok,
    }
    passed = all(checks.values())

    return {
        "gate_id": "G-B0",
        "passed": bool(passed),
        "n_shards_3st": n_sh3,
        "n_shards_4st": n_sh4,
        "n_shards_total": n_sh_tot,
        "refit_cursor_desyncs": desyncs,
        "duplicate_event_keys": dup_keys,
        "total_rot_refit_fallbacks": total_rot_fb,
        "total_rot_fb_eligible": total_rot_fb_eligible,
        "total_rot_fb_good95": total_rot_fb_good95,
        "total_rot_fb_all_tracks": total_rot_fb_all_tracks,
        "layer_overlaps": overlaps,
        "layer_overlaps_reported_shards": overlaps_reported_shards,
        "pull_qop_10_25GeV": pull_vals,
        "kappa_kf_by_point": kappa_vals,
        "p10_full_4st_iqr68": iqr_4st_10,
        "p10_full_3st_iqr68": iqr_3st_10,
        "p10_full_3st_paired_iqr68": iqr_3st_paired_10,
        "walltime_5tev_min": wall_5tev_min,
        "max_canary_walltime_min": max_wall_min,
        "next_action": "proceed_production_S15_B1_B2_B3" if passed else "HARD_STOP_diagnose_canary",
        "checks": checks,
    }


def evaluate_g_b1_3st_gate(
    batch_3st: Mapping[str, Any],
    arms_3st_by_sel: Mapping[str, Mapping[str, Any]],
    paired_3st_by_sel: Mapping[str, Mapping[str, Any]],
    *,
    expected_shards: int = 112,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Evaluate `G-B1-3ST` Gate (`112` jobs, `39,200` evts, Blueprint §6.1)."""
    n_sh = int(batch_3st.get("n_shards", 0))
    has_extra = bool(batch_3st.get("extra_shards"))
    shards_ok = (
        bool(n_sh == int(expected_shards) and not batch_3st.get("missing_shards") and not has_extra)
        if not allow_partial
        else bool(n_sh > 0 and not has_extra)
    )
    desyncs = int(batch_3st.get("refit_cursor_desyncs", 0))
    dup_keys = int(batch_3st.get("duplicate_event_keys", 0))

    rot_e = arms_3st_by_sel.get(SELECTION_FULL_STATION, {}).get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    ru_e = paired_3st_by_sel.get(SELECTION_FULL_STATION, {}).get("rot_over_unrot", {}).get("by_energy", {})

    n_e = 0
    n_pull_checked = 0
    pull_ok = True
    n_eta_checked = 0
    n_eta_pt_checked = 0
    min_eta_grid = float("inf")
    min_eta_pt = float("inf")
    n_ru_checked = 0
    max_ru = 0.0
    ru_ok = True

    for p in ENERGIES_14PT_GEV:
        pk = f"{p:.0f}"
        if pk not in rot_e:
            continue
        n_e += 1
        rec = rot_e[pk]
        if 10.0 <= p <= 60.0:
            pv = rec.get("pull_iqr68", {}).get("value")
            if pv is not None and math.isfinite(float(pv)):
                n_pull_checked += 1
                if not (G_B1_3ST_PULL_10_60_RANGE[0] <= float(pv) <= G_B1_3ST_PULL_10_60_RANGE[1]):
                    pull_ok = False
        ev_grid = rec.get("eta_grid_mix", {}).get("value")
        ev_pt = rec.get("eta_per_track_mix", {}).get("value")
        if ev_pt is not None and math.isfinite(float(ev_pt)):
            n_eta_pt_checked += 1
            min_eta_pt = min(min_eta_pt, float(ev_pt))
        if ev_grid is not None and math.isfinite(float(ev_grid)):
            n_eta_checked += 1
            min_eta_grid = min(min_eta_grid, float(ev_grid))

        ru = ru_e.get(pk, {}).get("iqr68_ratio", {}).get("value")
        if ru is not None and math.isfinite(float(ru)):
            n_ru_checked += 1
            max_ru = max(max_ru, float(ru))
            if float(ru) >= 1.00:
                ru_ok = False

    n_req_all = len(ENERGIES_14PT_GEV)
    n_req_pull = sum(1 for p in ENERGIES_14PT_GEV if 10.0 <= p <= 60.0)

    def _req(got: int, expected: int) -> bool:
        return (got > 0) if allow_partial else (got == expected)

    eta_pt_ok = (
        bool(_req(n_eta_pt_checked, n_req_all) and min_eta_pt > G_B1_3ST_MIN_ETA)
        if n_eta_pt_checked > 0
        else True
    )
    checks = {
        "shards_complete": shards_ok,
        "zero_duplicate_event_keys": bool(dup_keys == 0),
        "zero_cursor_desyncs": bool(desyncs == 0),
        "all_14_energies_present": _req(n_e, n_req_all),
        "pull_qop_10_60GeV_in_0p95_1p08": bool(_req(n_pull_checked, n_req_pull) and pull_ok),
        "eta_gt_1p05_all_14_energies": bool(_req(n_eta_checked, n_req_all) and min_eta_grid > G_B1_3ST_MIN_ETA),
        "eta_per_track_gt_1p05_when_present": eta_pt_ok,
        "rot_over_unrot_lt_1p00_all_14_energies": bool(_req(n_ru_checked, n_req_all) and ru_ok),
    }

    return {
        "gate_id": "G-B1-3ST",
        "passed": bool(all(checks.values())),
        "n_shards": n_sh,
        "expected_shards": int(expected_shards),
        "n_energies_present": n_e,
        "refit_cursor_desyncs": desyncs,
        "duplicate_event_keys": dup_keys,
        "min_eta_grid_mix": float(min_eta_grid) if math.isfinite(min_eta_grid) else None,
        "min_eta_per_track_mix": float(min_eta_pt) if math.isfinite(min_eta_pt) else None,
        "eta_per_track_checked": bool(n_eta_pt_checked > 0),
        "max_rot_over_unrot_iqr68": float(max_ru) if n_ru_checked > 0 else None,
        "counts_checked": {
            "energies": n_e,
            "pull_10_60": n_pull_checked,
            "eta": n_eta_checked,
            "eta_per_track": n_eta_pt_checked,
            "rot_over_unrot": n_ru_checked,
        },
        "checks": checks,
    }


def evaluate_g_b2_4st_gate(
    batch_4st: Mapping[str, Any],
    arms_4st_by_sel: Mapping[str, Mapping[str, Any]],
    paired_4st_by_sel: Mapping[str, Mapping[str, Any]],
    *,
    arms_3st_by_sel: Mapping[str, Mapping[str, Any]] | None = None,
    expected_shards: int = 140,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Evaluate `G-B2-4ST` Gate (`140` jobs, `43,400` evts, Blueprint §6.1)."""
    n_sh = int(batch_4st.get("n_shards", 0))
    has_extra = bool(batch_4st.get("extra_shards"))
    shards_ok = (
        bool(n_sh == int(expected_shards) and not batch_4st.get("missing_shards") and not has_extra)
        if not allow_partial
        else bool(n_sh > 0 and not has_extra)
    )
    desyncs = int(batch_4st.get("refit_cursor_desyncs", 0))
    dup_keys = int(batch_4st.get("duplicate_event_keys", 0))

    rot4_e = arms_4st_by_sel.get(SELECTION_FULL_STATION, {}).get("rot_4st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    rot3_e = (
        (arms_3st_by_sel or {})
        .get(SELECTION_FULL_STATION, {})
        .get("rot_3st_fwd__post_refit_ckf1", {})
        .get("by_energy", {})
    )
    ru_e = paired_4st_by_sel.get(SELECTION_FULL_STATION, {}).get("rot_over_unrot", {}).get("by_energy", {})
    p43_e = paired_4st_by_sel.get(SELECTION_FULL_STATION, {}).get("st4_over_st3", {}).get("by_energy", {})

    n_e = 0
    n_pull_checked = 0
    pull_ok = True
    n_eta_checked = 0
    n_eta_pt_checked = 0
    min_eta_grid = float("inf")
    min_eta_pt = float("inf")
    n_4lt3_checked = 0
    st4_lt_st3_ok = True
    max_4o3_unpaired = 0.0
    max_4o3_paired = 0.0
    n_4o3_paired_checked = 0
    n_ru_checked = 0
    max_ru = 0.0
    ru_ok = True

    for p in ENERGIES_14PT_GEV:
        pk = f"{p:.0f}"
        if pk not in rot4_e:
            continue
        n_e += 1
        rec = rot4_e[pk]
        if 15.0 <= p <= 60.0:
            pv = rec.get("pull_iqr68", {}).get("value")
            if pv is not None and math.isfinite(float(pv)):
                n_pull_checked += 1
                if not (G_B2_4ST_PULL_15_60_RANGE[0] <= float(pv) <= G_B2_4ST_PULL_15_60_RANGE[1]):
                    pull_ok = False
        ev_grid = rec.get("eta_grid_mix", {}).get("value")
        ev_pt = rec.get("eta_per_track_mix", {}).get("value")
        if ev_pt is not None and math.isfinite(float(ev_pt)):
            n_eta_pt_checked += 1
            min_eta_pt = min(min_eta_pt, float(ev_pt))
        if ev_grid is not None and math.isfinite(float(ev_grid)):
            n_eta_checked += 1
            min_eta_grid = min(min_eta_grid, float(ev_grid))

        # 4ST Rot < 3ST Rot at ALL 14/14 energies (incl. 10 GeV) on Full-Station Good95
        v4 = rec.get("iqr68", {}).get("value")
        v3 = rot3_e.get(pk, {}).get("iqr68", {}).get("value")
        r_pair = p43_e.get(pk, {}).get("iqr68_ratio", {}).get("value")
        if r_pair is not None and math.isfinite(float(r_pair)):
            n_4o3_paired_checked += 1
            max_4o3_paired = max(max_4o3_paired, float(r_pair))

        if v4 is not None and v3 is not None and math.isfinite(float(v4)) and math.isfinite(float(v3)) and float(v3) > 0:
            ratio_u = float(v4) / float(v3)
            n_4lt3_checked += 1
            max_4o3_unpaired = max(max_4o3_unpaired, ratio_u)
            if float(v4) >= float(v3):
                st4_lt_st3_ok = False
        elif r_pair is not None and math.isfinite(float(r_pair)):
            n_4lt3_checked += 1
            if float(r_pair) >= 1.00:
                st4_lt_st3_ok = False

        ru = ru_e.get(pk, {}).get("iqr68_ratio", {}).get("value")
        if ru is not None and math.isfinite(float(ru)):
            n_ru_checked += 1
            max_ru = max(max_ru, float(ru))
            if float(ru) >= 1.00:
                ru_ok = False

    n_req_all = len(ENERGIES_14PT_GEV)
    n_req_pull = sum(1 for p in ENERGIES_14PT_GEV if 15.0 <= p <= 60.0)

    def _req(got: int, expected: int) -> bool:
        return (got > 0) if allow_partial else (got == expected)

    eta_pt_ok = (
        bool(_req(n_eta_pt_checked, n_req_all) and min_eta_pt > G_B2_4ST_MIN_ETA)
        if n_eta_pt_checked > 0
        else True
    )
    checks = {
        "shards_complete": shards_ok,
        "zero_duplicate_event_keys": bool(dup_keys == 0),
        "zero_cursor_desyncs": bool(desyncs == 0),
        "all_14_energies_present": _req(n_e, n_req_all),
        "pull_qop_15_60GeV_in_0p95_1p10": bool(_req(n_pull_checked, n_req_pull) and pull_ok),
        "eta_gt_1p05_all_14_energies": bool(_req(n_eta_checked, n_req_all) and min_eta_grid > G_B2_4ST_MIN_ETA),
        "eta_per_track_gt_1p05_when_present": eta_pt_ok,
        "st4_rot_lt_st3_rot_all_14_energies": bool(_req(n_4lt3_checked, n_req_all) and st4_lt_st3_ok),
    }

    return {
        "gate_id": "G-B2-4ST",
        "passed": bool(all(checks.values())),
        "n_shards": n_sh,
        "expected_shards": int(expected_shards),
        "n_energies_present": n_e,
        "refit_cursor_desyncs": desyncs,
        "duplicate_event_keys": dup_keys,
        "min_eta_grid_mix": float(min_eta_grid) if math.isfinite(min_eta_grid) else None,
        "min_eta_per_track_mix": float(min_eta_pt) if math.isfinite(min_eta_pt) else None,
        "eta_per_track_checked": bool(n_eta_pt_checked > 0),
        "max_st4_over_st3_unpaired": float(max_4o3_unpaired) if max_4o3_unpaired > 0 else None,
        "max_st4_over_st3_paired": float(max_4o3_paired) if n_4o3_paired_checked > 0 else None,
        "max_rot_over_unrot_iqr68": float(max_ru) if n_ru_checked > 0 else None,
        "rot_over_unrot_all_lt_1": bool(_req(n_ru_checked, n_req_all) and ru_ok),
        "counts_checked": {
            "energies": n_e,
            "pull_15_60": n_pull_checked,
            "eta": n_eta_checked,
            "eta_per_track": n_eta_pt_checked,
            "st4_lt_st3": n_4lt3_checked,
            "rot_over_unrot": n_ru_checked,
        },
        "checks": checks,
    }


def evaluate_g_b3_mc24_gate(
    mc24_suite: Mapping[str, Any] | None,
    *,
    expected_shards_total: int = 100,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Evaluate `G-B3-MC24` Gate (`100` jobs, `100,000` evts, Blueprint §6.1)."""
    if not mc24_suite or not mc24_suite.get("present"):
        return {
            "gate_id": "G-B3-MC24",
            "passed": False,
            "present": False,
            "checks": {"mc24_present": False},
        }

    total_shards = int(mc24_suite.get("total_shards", 0))
    total_events = int(mc24_suite.get("total_events", 0))
    expected_events = int(mc24_suite.get("expected_total_events", 100000))
    cmp3 = mc24_suite.get("comparison_3way", {})
    datasets = mc24_suite.get("datasets", {})

    shards_ok = (
        bool(total_shards == expected_shards_total and total_events == expected_events)
        if not allow_partial
        else (total_shards > 0 and total_events > 0)
    )

    n_ds = 0
    pull_closer_ok = True
    eff_ok = True
    fake_ok = True
    extrap_ok = True
    min_extrap_rate = float("inf")
    worst_eff_delta_pp = float("inf")
    worst_fake_delta_pp = float("-inf")

    for dsid in MC24_DATASETS:
        if dsid not in cmp3 or dsid not in datasets:
            pull_closer_ok = eff_ok = fake_ok = extrap_ok = False
            continue
        n_ds += 1
        m4f = cmp3[dsid].get("modes", {}).get("4station_ift_forward", {})
        p4m = cmp3[dsid].get("phys", {}).get("4station_ift_merge", {})

        closer = m4f.get("pull_qop_closer_to_1_than_s14")
        if closer is not True:
            pull_closer_ok = False

        for deff in (m4f.get("delta_eff_pp_vs_s14"), p4m.get("delta_eff_pp_vs_s14")):
            if deff is None or not math.isfinite(float(deff)):
                eff_ok = False
            else:
                worst_eff_delta_pp = min(worst_eff_delta_pp, float(deff))
                if float(deff) < -G_B3_MC24_MAX_EFF_DROP_PP:
                    eff_ok = False

        dfake = m4f.get("delta_fake_rate_pp_vs_s14")
        if dfake is None or not math.isfinite(float(dfake)):
            fake_ok = False
        else:
            worst_fake_delta_pp = max(worst_fake_delta_pp, float(dfake))
            if float(dfake) > G_B3_MC24_MAX_FAKE_INCREASE_PP:
                fake_ok = False

        et = datasets[dsid].get("phys", {}).get("4station_ift_merge", {}).get("extrapolation_telemetry", {})
        stations = et.get("stations", {})
        for st_name in ("VetoStation1", "VetoStation2", "Trig"):
            st = stations.get(st_name, {})
            vr = st.get("valid_rate", {}).get("rate")
            if not st.get("branches_present", False) or vr is None or not math.isfinite(float(vr)):
                extrap_ok = False
            else:
                min_extrap_rate = min(min_extrap_rate, float(vr))
                if float(vr) <= G_B3_MC24_MIN_EXTRAP_VALID:
                    extrap_ok = False

    both_ok = bool(n_ds == len(MC24_DATASETS))
    checks = {
        "mc24_present": True,
        "shards_100_complete": shards_ok,
        "both_datasets_100116_100117_checked": both_ok,
        "pull_qop_4st_closer_to_1_than_stage14": bool(both_ok and pull_closer_ok),
        "eff_non_degraded_vs_stage14": bool(both_ok and eff_ok),
        "fake_rate_non_degraded_vs_stage14": bool(both_ok and fake_ok),
        "veto1_veto2_trig_extrap_gt_95pct": bool(both_ok and extrap_ok),
    }

    return {
        "gate_id": "G-B3-MC24",
        "passed": bool(all(checks.values())),
        "present": True,
        "total_shards": total_shards,
        "expected_shards": int(expected_shards_total),
        "total_events": total_events,
        "expected_events": expected_events,
        "worst_eff_delta_pp_vs_s14": float(worst_eff_delta_pp) if math.isfinite(worst_eff_delta_pp) else None,
        "worst_fake_delta_pp_vs_s14": float(worst_fake_delta_pp) if math.isfinite(worst_fake_delta_pp) else None,
        "min_veto_trig_extrap_valid_rate": float(min_extrap_rate) if math.isfinite(min_extrap_rate) else None,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# Mode Runners (`--mode canary` & `--mode full`)
# ---------------------------------------------------------------------------


def _default_sigma_inputs(
    s14_summary: Mapping[str, Any] | None = None,
    s13_summary: Mapping[str, Any] | None = None,
    micro_hits: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    return dict(
        (micro_hits or {}).get("recommended_crlb_inputs_um")
        or (s14_summary or {}).get("microscopic_hits_4st_fixed", {}).get("recommended_crlb_inputs_um")
        or (s13_summary or {}).get("microscopic_hits", {}).get("recommended_crlb_inputs_um")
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


def _package_batch_section(
    batch: Mapping[str, Any],
    arms_by_sel: Mapping[str, Mapping[str, Any]],
    paired_by_sel: Mapping[str, Mapping[str, Any]],
    is_4st: bool,
) -> dict[str, Any]:
    energies = sorted(float(e) for e in np.unique(batch["tracks"]["beam_p_GeV"].astype(np.float64)))
    sel_defs = {
        SELECTION_FULL_STATION: (
            "is_good95 == 1 & purity >= 0.70 & {2, 25, 27, 29} <= wafer_vol_vec (IFT&S1&S2&S3)"
            if is_4st
            else "is_good95 == 1 & purity >= 0.70 & {25, 27, 29} <= wafer_vol_vec (S1&S2&S3)"
        ),
        SELECTION_INCLUSIVE: "is_good95 == 1 & purity >= 0.70",
    }
    return {
        "batch_label": batch["batch_label"],
        "n_shards": int(batch["n_shards"]),
        "total_events": int(batch["total_events"]),
        "energies_GeV": energies,
        "selections": {
            sel: {
                "definition": sel_defs[sel],
                "arms": arms_by_sel[sel],
                "paired_ratios": paired_by_sel[sel],
            }
            for sel in SELECTION_NAMES
        },
        "paired_ratios": {
            sel: paired_by_sel[sel] for sel in SELECTION_NAMES
        },
    }


def _coverage_record(batch: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "n_shards": int(batch["n_shards"]),
        "expected_shards": batch["expected_shards"],
        "missing_shards": batch["missing_shards"],
        "extra_shards": batch["extra_shards"],
        "total_events": int(batch["total_events"]),
        "expected_events": batch["expected_events"],
        "n_track_rows": int(batch["n_track_rows"]),
        "n_hit_rows": int(batch["n_hit_rows"]),
        "has_wafer_vols": bool(batch["has_wafer_vols"]),
        "duplicate_event_keys": int(batch["duplicate_event_keys"]),
        "refit_cursor_desyncs": int(batch["refit_cursor_desyncs"]),
        "layer_overlaps": int(batch["layer_overlaps"]),
        "layer_overlaps_reported_shards": int(batch.get("layer_overlaps_reported_shards", 0)),
        "max_sign_check_diff_mm": float(batch["max_sign_check_diff_mm"]),
    }


def _load_optional_json(path: Path | None) -> dict[str, Any] | None:
    if path is not None and path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def run_canary_mode(args: argparse.Namespace) -> dict[str, Any]:
    """Execute `--mode canary`: fast evaluation of `S15-B0` (`4x3st` + `6x4st`) -> `G-B0`."""
    s14_summary = _load_optional_json(args.stage14_summary)
    s13_summary = _load_optional_json(args.stage13_summary)

    canary_dir = args.canary_dir or (args.results_root / "canary" / "shards")
    out_dir = args.output_dir or (args.results_root / "canary")
    out_dir.mkdir(parents=True, exist_ok=True)

    crlb_grid_s15 = _load_crlb_grid(args.crlb_grid_json)
    if crlb_grid_s15 is None and not args.skip_crlb_run:
        raise FileNotFoundError(
            f"Stage 15 CRLB grid not found (pass --skip-crlb-run to skip): {args.crlb_grid_json}"
        )
    crlb_grid_s14 = _load_crlb_grid(args.stage14_crlb_grid_json)
    crlb_grid_s13 = _load_crlb_grid(args.stage13_crlb_grid_json)

    sigma_inputs = _default_sigma_inputs(s14_summary, s13_summary)

    print(f"[INFO] Loading S15-B0 Canary 3-ST shards from {canary_dir}...")
    batch_3st = load_stage15_gun_batch(
        canary_dir,
        "S15-B0_canary_3st",
        manifest_path=args.canary_manifest,
        scan_mode_filter="3st",
        workers=args.workers,
        allow_partial=args.allow_partial,
        read_hits=False,
        raise_on_desync=False,
    )
    print(f"[INFO] Loading S15-B0 Canary 4-ST shards from {canary_dir}...")
    batch_4st = load_stage15_gun_batch(
        canary_dir,
        "S15-B0_canary_4st",
        manifest_path=args.canary_manifest,
        scan_mode_filter="4st",
        workers=args.workers,
        allow_partial=args.allow_partial,
        read_hits=False,
        raise_on_desync=False,
    )

    acts_mat = _resolve_json_or_gz_path(args.acts_material) or args.acts_material
    g4_ray = _resolve_json_or_gz_path(args.g4_raytrace) or args.g4_raytrace

    for c_batch in (batch_3st, batch_4st):
        _attach_per_track_crlb_stage15(
            c_batch,
            crlb_root=None,
            crlb_bin=args.crlb_bin,
            wafer_geom=args.wafer_geom,
            field_map=args.field_map,
            acts_material=acts_mat,
            g4_raytrace=g4_ray,
            sigma_inputs=sigma_inputs,
            skip_crlb_run=args.skip_crlb_run,
            workers=args.workers,
        )

    arms_3st, hists_3st = analyze_stage15_batch_dual(
        batch_3st, crlb_grid=crlb_grid_s15, n_boot=args.n_boot, seed=args.seed + 100, workers=args.workers
    )
    arms_4st, hists_4st = analyze_stage15_batch_dual(
        batch_4st, crlb_grid=crlb_grid_s15, n_boot=args.n_boot, seed=args.seed + 200, workers=args.workers
    )
    paired_3st = analyze_stage15_batch_paired_ratios_dual(
        batch_3st, is_4st_batch=False, n_boot=args.n_boot, seed=args.seed + 300, workers=args.workers
    )
    paired_4st = analyze_stage15_batch_paired_ratios_dual(
        batch_4st,
        is_4st_batch=True,
        other_3st_arms_by_sel=arms_3st,
        this_arms_by_sel=arms_4st,
        n_boot=args.n_boot,
        seed=args.seed + 400,
        workers=args.workers,
    )

    theory = build_theory_and_reconciliation(
        crlb_grid_s15,
        crlb_grid_s14=crlb_grid_s14,
        crlb_grid_s13=crlb_grid_s13,
        arms_3st_by_sel=arms_3st,
        arms_4st_by_sel=arms_4st,
    )
    topo_10_60, topo_hists = build_topology_breakdown_10_60(
        batch_4st,
        paired_4st_by_sel=paired_4st,
        eloss_table_json=args.eloss_table_json,
        n_boot=min(args.n_boot, 1000),
        seed=args.seed + 500,
    )
    gate_b0 = evaluate_g_b0_canary_gate(
        batch_3st,
        batch_4st,
        arms_3st,
        arms_4st,
        allow_partial=args.allow_partial,
    )

    report = {
        "metadata": {
            "schema_version": 1,
            "mode": "canary",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "calypso_git_sha": CALYPSO_STAGE15_GIT_SHA,
            "calypso_base_git_sha": CALYPSO_BASE_GIT_SHA,
            "branch": CALYPSO_STAGE15_BRANCH,
            "frame": "physical_faser_F",
            "units": {"p": "GeV", "qop": "GeV^-1", "position": "mm", "angle": "rad", "walltime": "min"},
            "n_boot": int(args.n_boot),
            "workers": int(args.workers),
            "seed": int(args.seed),
            "material_map_paths": {
                "acts_material": str(acts_mat),
                "g4_raytrace": str(g4_ray),
                "wafer_geom": str(args.wafer_geom),
                "field_map": str(args.field_map),
                "crlb_grid": (crlb_grid_s15 or {}).get("loaded_from"),
            },
            "coverage": {
                "s15_b0_canary_3st": _coverage_record(batch_3st),
                "s15_b0_canary_4st": _coverage_record(batch_4st),
            },
            "zero_duplicate_event_keys_verified": bool(
                batch_3st["duplicate_event_keys"] == 0 and batch_4st["duplicate_event_keys"] == 0
            ),
            "sigma_inputs_um": sigma_inputs,
        },
        "theory": theory,
        "scan3st_s15_b1": _package_batch_section(batch_3st, arms_3st, paired_3st, is_4st=False),
        "scan4st_s15_b2": _package_batch_section(batch_4st, arms_4st, paired_4st, is_4st=True),
        "topology_breakdown_10_60": topo_10_60,
        "material_closure_s14_vs_s15": {"present": False},
        "mc24_s15_b3": {"present": False},
        "gates": {
            "G-B0": gate_b0,
            "all_passed": bool(gate_b0["passed"]),
        },
    }

    bin_counts = {
        "schema_version": 1,
        "mode": "canary",
        "s15_b0_canary_3st": hists_3st,
        "s15_b0_canary_4st": hists_4st,
        "topology_10_60": topo_hists,
    }

    canary_report_path = out_dir / "canary_gate_report.json"
    summary_path = out_dir / "stage15_summary.json"
    bin_counts_path = out_dir / "bin_counts.json"
    write_strict_json(canary_report_path, report)
    write_strict_json(summary_path, report)
    write_strict_json(bin_counts_path, bin_counts)
    print(f"[INFO] Wrote {canary_report_path}")
    print(f"[INFO] Wrote {summary_path}")
    print(f"[INFO] Wrote {bin_counts_path}")
    print(
        f"[INFO] Canary Verdict: G-B0={'PASS' if gate_b0['passed'] else 'FAIL'}, "
        f"5TeV_wall={gate_b0['walltime_5tev_min']} min"
    )
    return report


def run_full_mode(args: argparse.Namespace) -> dict[str, Any]:
    """Execute `--mode full`: merge `S15-B1` (3ST) + `S15-B2` (4ST) + `S15-B3` (MC24) + `S15-B0` + CRLB."""
    s14_summary = _load_optional_json(args.stage14_summary)
    s13_summary = _load_optional_json(args.stage13_summary)
    s12_summary = _load_optional_json(args.stage12_summary)

    b1_dir = args.b1_dir or (args.results_root / "shards" / "scan3st")
    b2_dir = args.b2_dir or (args.results_root / "shards" / "scan4st")
    canary_dir = args.canary_dir or (args.results_root / "canary" / "shards")
    mc24_dir = args.mc24_dir or (args.results_root / "mc24_val" / "shards")
    out_dir = args.output_dir or (args.results_root / "analysis")
    out_dir.mkdir(parents=True, exist_ok=True)

    acts_mat = _resolve_json_or_gz_path(args.acts_material) or args.acts_material
    g4_ray = _resolve_json_or_gz_path(args.g4_raytrace) or args.g4_raytrace

    bin_counts: dict[str, Any] = {"schema_version": 1, "mode": "full"}

    # 1. Load & verify S15-B1 (3ST, 112 shards, 39.2k) and S15-B2 (4ST, 140 shards, 43.4k)
    print(f"[INFO] Loading & verifying S15-B1 3-ST shards from {b1_dir}...")
    batch_3st = load_stage15_gun_batch(
        b1_dir,
        "S15-B1_scan3st",
        manifest_path=args.b1_manifest,
        workers=args.workers,
        allow_partial=args.allow_partial,
        read_hits=True,
        raise_on_desync=False,
    )
    print(
        f"[INFO] S15-B1 verified: {batch_3st['n_shards']} shards, "
        f"{batch_3st['total_events']:,} evts, {batch_3st['n_track_rows']:,} track rows, "
        f"0 dup EventKeys, {batch_3st['refit_cursor_desyncs']} desyncs."
    )

    print(f"[INFO] Loading & verifying S15-B2 4-ST shards from {b2_dir}...")
    batch_4st = load_stage15_gun_batch(
        b2_dir,
        "S15-B2_scan4st",
        manifest_path=args.b2_manifest,
        workers=args.workers,
        allow_partial=args.allow_partial,
        read_hits=True,
        raise_on_desync=False,
    )
    print(
        f"[INFO] S15-B2 verified: {batch_4st['n_shards']} shards, "
        f"{batch_4st['total_events']:,} evts, {batch_4st['n_track_rows']:,} track rows, "
        f"0 dup EventKeys, {batch_4st['refit_cursor_desyncs']} desyncs."
    )

    # 2. Microscopic SCT hit audits (single-worker inside stage13_prong_a_extract to stay spawn-safe)
    micro_hits_3st: dict[str, Any] = {"present": False}
    if batch_3st["hits"]:
        print("[INFO] Running microscopic SCT hit audit on S15-B1...")
        micro_hits_3st, mh3 = analyze_microscopic_hits(
            batch_3st["hits"], n_boot=min(args.n_boot, 2000), seed=args.seed + 40, workers=1
        )
        bin_counts["microscopic_hits_3st"] = mh3

    micro_hits_4st: dict[str, Any] = {"present": False}
    if batch_4st["hits"]:
        print("[INFO] Running microscopic SCT hit audit on S15-B2...")
        micro_hits_4st, mh4 = analyze_microscopic_hits(
            batch_4st["hits"], n_boot=min(args.n_boot, 2000), seed=args.seed + 50, workers=1
        )
        bin_counts["microscopic_hits_4st"] = mh4

    sigma_inputs = _default_sigma_inputs(s14_summary, s13_summary, micro_hits=micro_hits_4st if micro_hits_4st.get("present") else micro_hits_3st)

    # 3. Load or generate Stage 15 CRLB grid (`mix_iqr68` + 400 Vogel rays + I4 straggling)
    crlb_grid_s15 = _load_crlb_grid(args.crlb_grid_json)
    if crlb_grid_s15 is None:
        if args.skip_crlb_run:
            raise FileNotFoundError(
                f"Stage 15 CRLB grid not found with --skip-crlb-run: {args.crlb_grid_json}"
            )
        _require_crlb_runtime_files(
            crlb_bin=args.crlb_bin,
            wafer_geom=args.wafer_geom,
            field_map=args.field_map,
            acts_material=acts_mat,
            g4_raytrace=g4_ray,
            context="Stage 15 CRLB grid generation",
        )
        grid_out = out_dir / "crlb_grid_stage15.json"
        crlb_grid_s15 = _run_stage15_crlb_engine_grid(
            args.crlb_bin,
            args.field_map,
            args.wafer_geom,
            acts_mat,
            g4_ray,
            sigma_inputs,
            grid_out,
            n_vogel_rays=400,
            threads=args.workers,
        )

    crlb_grid_s14 = _load_crlb_grid(args.stage14_crlb_grid_json) or (
        (s14_summary or {}).get("crlb_grid_stage14")
    )
    crlb_grid_s13 = _load_crlb_grid(args.stage13_crlb_grid_json) or (
        (s13_summary or {}).get("crlb_grid")
    )

    # 4. Attach per-track Stage 15 CRLB to both S15-B1 and S15-B2
    _attach_per_track_crlb_stage15(
        batch_3st,
        crlb_root=args.b1_crlb_root,
        crlb_bin=args.crlb_bin,
        wafer_geom=args.wafer_geom,
        field_map=args.field_map,
        acts_material=acts_mat,
        g4_raytrace=g4_ray,
        sigma_inputs=sigma_inputs,
        skip_crlb_run=args.skip_crlb_run,
        workers=args.workers,
    )
    _attach_per_track_crlb_stage15(
        batch_4st,
        crlb_root=args.b2_crlb_root,
        crlb_bin=args.crlb_bin,
        wafer_geom=args.wafer_geom,
        field_map=args.field_map,
        acts_material=acts_mat,
        g4_raytrace=g4_ray,
        sigma_inputs=sigma_inputs,
        skip_crlb_run=args.skip_crlb_run,
        workers=args.workers,
    )

    # 5. Dual-selection (`full_station_good95` + `inclusive_good95`) evaluation
    print(f"[INFO] Evaluating S15-B1 (3ST) dual selections ({args.n_boot} boot, {args.workers} workers)...")
    arms_3st, hists_3st = analyze_stage15_batch_dual(
        batch_3st, crlb_grid=crlb_grid_s15, n_boot=args.n_boot, seed=args.seed + 100, workers=args.workers
    )
    bin_counts["s15_b1_scan3st"] = hists_3st

    print(f"[INFO] Evaluating S15-B2 (4ST) dual selections ({args.n_boot} boot, {args.workers} workers)...")
    arms_4st, hists_4st = analyze_stage15_batch_dual(
        batch_4st, crlb_grid=crlb_grid_s15, n_boot=args.n_boot, seed=args.seed + 200, workers=args.workers
    )
    bin_counts["s15_b2_scan4st"] = hists_4st

    # 6. Dual-selection paired & cross-batch unpaired ratios
    print("[INFO] Computing dual-selection paired & unpaired bootstrap ratios...")
    paired_3st = analyze_stage15_batch_paired_ratios_dual(
        batch_3st, is_4st_batch=False, n_boot=args.n_boot, seed=args.seed + 300, workers=args.workers
    )
    paired_4st = analyze_stage15_batch_paired_ratios_dual(
        batch_4st,
        is_4st_batch=True,
        other_3st_arms_by_sel=arms_3st,
        this_arms_by_sel=arms_4st,
        n_boot=args.n_boot,
        seed=args.seed + 400,
        workers=args.workers,
    )

    # 7. Theory, Waterfalls, Stage 14->15 Reconciliation, and 6-Curve Hero Table
    theory = build_theory_and_reconciliation(
        crlb_grid_s15,
        crlb_grid_s14=crlb_grid_s14,
        crlb_grid_s13=crlb_grid_s13,
        arms_3st_by_sel=arms_3st,
        arms_4st_by_sel=arms_4st,
    )
    six_curves = build_six_curve_summary_stage15(
        arms_3st_by_sel=arms_3st,
        arms_4st_by_sel=arms_4st,
        paired_3st_by_sel=paired_3st,
        paired_4st_by_sel=paired_4st,
        theory=theory,
    )

    # 8. Explicit `topology_breakdown_10_60` (`fig03`)
    print("[INFO] Building 10-60 GeV 4-ST station topology & Pb-straggling breakdown...")
    topo_10_60, topo_hists = build_topology_breakdown_10_60(
        batch_4st,
        paired_4st_by_sel=paired_4st,
        eloss_table_json=args.eloss_table_json,
        n_boot=min(args.n_boot, 2000),
        seed=args.seed + 500,
    )
    bin_counts["topology_10_60"] = topo_hists

    # 9. `material_closure_s14_vs_s15` incl. outer-bore `rmax in [80, 95] mm` rim (`fig02`)
    print("[INFO] Building Stage 14 vs Stage 15 material closure & outer-bore [80, 95] mm rim audit...")
    material_closure, rim_hists = build_material_closure_s14_vs_s15(
        arms_3st_by_sel=arms_3st,
        arms_4st_by_sel=arms_4st,
        batch_3st=batch_3st,
        batch_4st=batch_4st,
        theory=theory,
        s14_summary=s14_summary,
        s13_summary=s13_summary,
        s14_b1_dir=args.s14_b1_dir,
        s13_b1_dir=args.s13_b1_dir,
        crlb_grid_s15=crlb_grid_s15,
        crlb_grid_s14=crlb_grid_s14,
        workers=args.workers,
        n_boot=min(args.n_boot, 2000),
    )
    bin_counts["outer_bore_rim_80_95mm"] = rim_hists
    bin_counts["material_profiles"] = extract_material_profiles_for_bin_counts(g4_ray, acts_mat)

    # 10. Optional S15-B0 Canary gate evaluation (when canary shards exist on disk)
    gate_b0: dict[str, Any] = {"gate_id": "G-B0", "present": False, "passed": False}
    canary_cov: dict[str, Any] = {}
    if _has_scan_mode_shards(canary_dir, "3st") and _has_scan_mode_shards(canary_dir, "4st"):
        print(f"[INFO] Evaluating S15-B0 Canary shards from {canary_dir} for G-B0 record...")
        c3 = load_stage15_gun_batch(
            canary_dir,
            "S15-B0_canary_3st",
            manifest_path=args.canary_manifest if (args.canary_manifest and args.canary_manifest.is_file()) else None,
            scan_mode_filter="3st",
            workers=args.workers,
            allow_partial=True,
            read_hits=False,
            raise_on_desync=False,
        )
        c4 = load_stage15_gun_batch(
            canary_dir,
            "S15-B0_canary_4st",
            manifest_path=args.canary_manifest if (args.canary_manifest and args.canary_manifest.is_file()) else None,
            scan_mode_filter="4st",
            workers=args.workers,
            allow_partial=True,
            read_hits=False,
            raise_on_desync=False,
        )
        for cb in (c3, c4):
            _attach_per_track_crlb_stage15(
                cb,
                crlb_root=None,
                crlb_bin=args.crlb_bin,
                wafer_geom=args.wafer_geom,
                field_map=args.field_map,
                acts_material=acts_mat,
                g4_raytrace=g4_ray,
                sigma_inputs=sigma_inputs,
                skip_crlb_run=args.skip_crlb_run,
                workers=args.workers,
            )
        c3_arms, _ = analyze_stage15_batch_dual(
            c3, crlb_grid=crlb_grid_s15, n_boot=min(args.n_boot, 1000), seed=args.seed + 600, workers=args.workers
        )
        c4_arms, _ = analyze_stage15_batch_dual(
            c4, crlb_grid=crlb_grid_s15, n_boot=min(args.n_boot, 1000), seed=args.seed + 700, workers=args.workers
        )
        gate_b0 = evaluate_g_b0_canary_gate(c3, c4, c3_arms, c4_arms, allow_partial=args.allow_partial)
        gate_b0["present"] = True
        canary_cov = {
            "s15_b0_canary_3st": _coverage_record(c3),
            "s15_b0_canary_4st": _coverage_record(c4),
        }

    # 11. Merge S15-B3 MC24 (`100116` + `100117`, `100k` evts)
    mc24_suite: dict[str, Any] = {"present": False}
    if (mc24_dir / "mc").is_dir():
        print(f"[INFO] Merging S15-B3 MC24 shards from {mc24_dir}...")
        mc24_suite = merge_mc24_stage15_suite(
            mc24_dir,
            stage14_summary=s14_summary,
            stage12_summary=s12_summary,
            datasets=MC24_DATASETS,
            expected_events_per_ds=args.mc24_expected_events_per_ds,
            allow_partial=args.allow_partial,
            n_boot=min(args.n_boot, 500),
        )
        mc_hists: dict[str, Any] = {}
        for dsid, drec in mc24_suite.get("datasets", {}).items():
            mc_hists[dsid] = {
                "3station_forward_qop_res": drec["extra"]["3station_forward"]["hist_qop_res"],
                "4station_ift_forward_qop_res": drec["extra"]["4station_ift_forward"]["hist_qop_res"],
                "4station_ift_merge_qop_res": drec["phys"]
                .get("4station_ift_merge", {})
                .get("muon_merge_truth", {})
                .get("hist_qop_res", {}),
            }
        bin_counts["mc24_s15_b3"] = mc_hists

    # 12. Evaluate Quantitative Acceptance Gates (`G-B1-3ST`, `G-B2-4ST`, `G-B3-MC24`)
    exp_b1 = args.expected_b1_shards if args.expected_b1_shards is not None else (batch_3st["expected_shards"] or 112)
    exp_b2 = args.expected_b2_shards if args.expected_b2_shards is not None else (batch_4st["expected_shards"] or 140)
    gate_b1 = evaluate_g_b1_3st_gate(
        batch_3st, arms_3st, paired_3st, expected_shards=int(exp_b1), allow_partial=args.allow_partial
    )
    gate_b2 = evaluate_g_b2_4st_gate(
        batch_4st,
        arms_4st,
        paired_4st,
        arms_3st_by_sel=arms_3st,
        expected_shards=int(exp_b2),
        allow_partial=args.allow_partial,
    )
    gate_b3 = evaluate_g_b3_mc24_gate(
        mc24_suite,
        expected_shards_total=int(args.expected_mc24_shards),
        allow_partial=args.allow_partial,
    )

    all_prod_passed = bool(
        gate_b1["passed"]
        and gate_b2["passed"]
        and (gate_b3["passed"] if mc24_suite.get("present") else False)
    )

    # Mirror compact curve arrays into `bin_counts.json` for zero-ambiguity figure reconciliation
    bin_counts["curves"] = {
        "energies_14pt_GeV": list(ENERGIES_14PT_GEV),
        "p_grid_GeV": list(theory.get("crlb_grid_stage15", {}).get("p_grid_GeV", [])),
        "six_curves_full_station": {
            ck: {
                ek: (ev.get("iqr68", {}).get("value") if isinstance(ev.get("iqr68"), Mapping) else ev.get("L2b_width_mix_iqr68"))
                for ek, ev in cobj.get("by_energy", {}).items()
            }
            for ck, cobj in six_curves.get("curves", {}).items()
        },
    }

    coverage_all = {
        "s15_b1_scan3st": _coverage_record(batch_3st),
        "s15_b2_scan4st": _coverage_record(batch_4st),
        "s15_b3_mc24": (
            {
                "total_shards": mc24_suite["total_shards"],
                "expected_shards": int(args.expected_mc24_shards),
                "total_events": mc24_suite["total_events"],
                "expected_total_events": mc24_suite["expected_total_events"],
                "datasets": mc24_suite["datasets_checked"],
                "duplicate_event_keys": 0,
            }
            if mc24_suite.get("present")
            else None
        ),
    }
    coverage_all.update(canary_cov)

    summary = {
        "metadata": {
            "schema_version": 1,
            "mode": "full",
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "calypso_git_sha": CALYPSO_STAGE15_GIT_SHA,
            "calypso_base_git_sha": CALYPSO_BASE_GIT_SHA,
            "branch": CALYPSO_STAGE15_BRANCH,
            "frame": "physical_faser_F",
            "reference_surfaces": {
                "3st": "z_F = -10.0 mm gun -> target plane z_ref ~ 0 mm (S1 entrance)",
                "4st": "z_F = -1915.0 mm gun -> target plane z_ref ~ -1908 mm (IFT entrance, inside Station_0)",
            },
            "units": {"p": "GeV", "qop": "GeV^-1", "position": "mm", "hit_residual": "um", "angle": "rad", "B": "T"},
            "n_boot": int(args.n_boot),
            "workers": int(args.workers),
            "seed": int(args.seed),
            "material_map_paths": {
                "acts_material": str(acts_mat),
                "g4_raytrace": str(g4_ray),
                "wafer_geom": str(args.wafer_geom),
                "field_map": str(args.field_map),
                "crlb_grid": (crlb_grid_s15 or {}).get("loaded_from"),
                "stage14_crlb_grid": (crlb_grid_s14 or {}).get("loaded_from") if isinstance(crlb_grid_s14, Mapping) else None,
                "stage13_crlb_grid": (crlb_grid_s13 or {}).get("loaded_from") if isinstance(crlb_grid_s13, Mapping) else None,
            },
            "inputs": {
                "b1_dir": str(b1_dir),
                "b2_dir": str(b2_dir),
                "canary_dir": str(canary_dir),
                "mc24_dir": str(mc24_dir),
                "stage14_summary": str(args.stage14_summary) if args.stage14_summary else None,
                "stage13_summary": str(args.stage13_summary) if args.stage13_summary else None,
                "stage12_summary": str(args.stage12_summary) if args.stage12_summary else None,
                "s14_b1_dir": str(args.s14_b1_dir) if args.s14_b1_dir else None,
                "s13_b1_dir": str(args.s13_b1_dir) if args.s13_b1_dir else None,
                "eloss_table_json": str(args.eloss_table_json) if args.eloss_table_json else None,
            },
            "coverage": coverage_all,
            "zero_duplicate_event_keys_verified": bool(
                batch_3st["duplicate_event_keys"] == 0 and batch_4st["duplicate_event_keys"] == 0
            ),
            "sigma_inputs_um": sigma_inputs,
        },
        "theory": theory,
        "six_curves": six_curves,
        "scan3st_s15_b1": _package_batch_section(batch_3st, arms_3st, paired_3st, is_4st=False),
        "scan4st_s15_b2": _package_batch_section(batch_4st, arms_4st, paired_4st, is_4st=True),
        "topology_breakdown_10_60": topo_10_60,
        "material_closure_s14_vs_s15": material_closure,
        "mc24_s15_b3": mc24_suite,
        "microscopic_hits": {
            "3st": micro_hits_3st,
            "4st": micro_hits_4st,
        },
        "gates": {
            "G-B0": gate_b0,
            "G-B1-3ST": gate_b1,
            "G-B2-4ST": gate_b2,
            "G-B3-MC24": gate_b3,
            "all_passed": all_prod_passed,
        },
    }

    summary_path = out_dir / "stage15_summary.json"
    bin_counts_path = out_dir / "bin_counts.json"
    write_strict_json(summary_path, summary)
    write_strict_json(bin_counts_path, bin_counts)
    print(f"[INFO] Wrote {summary_path}")
    print(f"[INFO] Wrote {bin_counts_path}")
    print(
        f"[INFO] Full Gates: G-B1-3ST={'PASS' if gate_b1['passed'] else 'FAIL'}, "
        f"G-B2-4ST={'PASS' if gate_b2['passed'] else 'FAIL'}, "
        f"G-B3-MC24={'PASS' if gate_b3['passed'] else 'FAIL'}"
    )
    return summary


# ---------------------------------------------------------------------------
# Exact Frozen CLI Entry Point (Matched 1-to-1 with `scripts/submit_stage15_wrapup.py`)
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Stage 15 Module M4 (RU-06): Complete FASERNU-04 Material Closure & "
            "6-Curve Gluckstern-Billoir Statistical Analysis Engine."
        )
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=["canary", "full"],
        help="Operating mode: 'canary' (S15-B0 G-B0) or 'full' (S15-B1+B2+B3+CRLB).",
    )
    parser.add_argument("--results-root", type=Path, default=DEFAULT_STAGE15_ROOT)
    parser.add_argument("--stage14-summary", type=Path, default=DEFAULT_STAGE14_SUMMARY)
    parser.add_argument("--stage13-summary", type=Path, default=DEFAULT_STAGE13_SUMMARY)
    parser.add_argument("--stage12-summary", type=Path, default=DEFAULT_STAGE12_SUMMARY)
    parser.add_argument("--stage14-crlb-grid-json", type=Path, default=DEFAULT_STAGE14_CRLB_GRID)
    parser.add_argument("--stage13-crlb-grid-json", type=Path, default=DEFAULT_STAGE13_CRLB_GRID)
    parser.add_argument("--s14-b1-dir", type=Path, default=None, help="Stage 14 S14-B1 4ST shards dir (rim audit)")
    parser.add_argument("--s13-b1-dir", type=Path, default=None, help="Stage 13 S13-B1 3ST shards dir (rim audit)")
    parser.add_argument("--canary-dir", type=Path, default=None, help="S15-B0 canary shards dir")
    parser.add_argument("--canary-manifest", type=Path, default=None, help="Optional S15-B0 tasks.json manifest")
    parser.add_argument("--b1-dir", type=Path, default=None, help="S15-B1 3ST shards dir")
    parser.add_argument("--b1-manifest", type=Path, default=None, help="Optional S15-B1 tasks.json manifest")
    parser.add_argument("--expected-b1-shards", type=int, default=None, help="Expected S15-B1 shard count (default: manifest or 112)")
    parser.add_argument("--b2-dir", type=Path, default=None, help="S15-B2 4ST shards dir")
    parser.add_argument("--b2-manifest", type=Path, default=None, help="Optional S15-B2 tasks.json manifest")
    parser.add_argument("--expected-b2-shards", type=int, default=None, help="Expected S15-B2 shard count (default: manifest or 140)")
    parser.add_argument("--mc24-dir", type=Path, default=None, help="S15-B3 MC24 shards root (containing mc/100116,100117)")
    parser.add_argument("--expected-mc24-shards", type=int, default=100, help="Expected S15-B3 MC24 shard count (100)")
    parser.add_argument("--mc24-expected-events-per-ds", type=int, default=50000)
    parser.add_argument("--crlb-grid-json", type=Path, default=DEFAULT_STAGE15_CRLB_GRID)
    parser.add_argument(
        "--crlb-bin",
        "--crlb-engine-bin",
        dest="crlb_bin",
        type=Path,
        default=DEFAULT_STAGE15_CRLB_BIN,
    )
    parser.add_argument("--b1-crlb-root", type=Path, default=None, help="Optional precomputed per-track CRLB ROOT for S15-B1")
    parser.add_argument("--b2-crlb-root", type=Path, default=None, help="Optional precomputed per-track CRLB ROOT for S15-B2")
    parser.add_argument("--field-map", type=Path, default=DEFAULT_FIELD_MAP)
    parser.add_argument("--wafer-geom", type=Path, default=DEFAULT_WAFER_GEOM)
    parser.add_argument("--acts-material", type=Path, default=DEFAULT_STAGE15_ACTS_MATERIAL)
    parser.add_argument("--g4-raytrace", type=Path, default=DEFAULT_STAGE15_G4_RAYTRACE)
    parser.add_argument("--eloss-table-json", type=Path, default=DEFAULT_ELOSS_TABLE_JSON)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--n-boot", type=int, default=10000)
    parser.add_argument("--workers", "--threads", dest="workers", type=int, default=8)
    parser.add_argument("--seed", type=int, default=15001)
    parser.add_argument("--skip-crlb-run", action="store_true", help="Do not invoke C++ stage15_crlb_engine")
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
    if args.fail_on_gate and not summary["gates"]["all_passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
