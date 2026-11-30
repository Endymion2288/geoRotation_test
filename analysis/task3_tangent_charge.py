#!/usr/bin/env python3
"""Stage 11 Task 3: Seed Direction Reconstruction (Chord vs Local Tangent) & Charge Identification.

Delivers:
  1. First-principles analytical closure of S1->S2 chord bias vs local tangent directly from
     FaserFieldTable_v2.root:
       Delta t_y^chord(z1) = -q * Lambda_1(x,y) / p_bend,   Lambda_1(0,0) = 85.593 MeV*rad
       Delta y_orig        = -Delta z_0 * Delta t_y
     plus the zEval=origin fringe over-rotation residual (~+q * 3.8 MeV*rad / p).
  2. Strict reference-plane audit: |origin_z_F(OFF) - origin_z_F(ON)| == 0.0 mm (0 exceptions).
  3. Dual single-factor isolation (exact seed covariance explicitly disclosed on every pair):
       - Add-One-In:    R0_rot_only vs R3_localtan,  U0_baseline vs U3_localtan
       - Leave-One-Out: R7_no_localtan vs R7_all_stage09,  U7_no_localtan vs U7_all_mr2
  4. BOTH 2x2 Conditional (truth-matched) AND 2x3 Unconditional (full fiducial denominator N_fid)
     Charge Confusion Matrices at BOTH Seed and Track levels across e-, e+, mu-, mu+
     (110051, 110033, 110038, 100116, 100117), with explicit accounting of 1-station fallback
     seeds and post-CKF refit fallbacks.
  5. Dark Photon pair topology (110051, 110033, 110038): 2-track eff, OS eff, SS++ / SS-- rates,
     and true double-flip e+e- charge-swap rates binned vs p_min and Station-1 separation dR_S1.
  6. Exact paired McNemar chi2 & two-sided binomial p-values and 10,000-replicate event-cluster
     paired bootstrap 95% CIs via compiled stage11_paired_bootstrap across purity in {0.50, 0.70, 0.90}.
  7. Four publication-grade English figures (300 dpi PNG + vector PDF + combined multi-page PDF)
     plus machine-readable summary.json and bin_counts.json.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import datetime
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from typing import Any, Mapping, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np
import uproot

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs.stage11_arm_configs import (  # noqa: E402
    ARM_ID_TO_INT,
    INT_TO_ARM_ID,
    generate_stage11_matrix,
)

DEFAULT_BFIELD_ROOT = Path(
    "/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/"
    "MagneticFieldMaps/FaserFieldTable_v2.root"
)
DEFAULT_TUPLES_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples"
)
DEFAULT_OUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task03_tangent"
)
DEFAULT_BOOTSTRAP_BIN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/bin/stage11_paired_bootstrap"
)

# Exact FASERNU-04 geometry & CODATA constants
C_CODATA_MEV_PER_T_MM = 0.299792458  # e * 1 T * 1 mm = 0.299792458 MeV/c
Z1_MM = 47.4
Z2_MM = 1237.4
Z3_MM = 2427.4
ARM_LENGTH_MM = Z2_MM - Z1_MM  # 1190.0 mm
B_EFF_NOMINAL_T = 0.473662

# Dual single-factor isolation pairs (OFF -> ON)
TASK3_ISOLATION_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("R0_rot_only", "R3_localtan", "Rotated Add-One-In (R0 -> R3, fixed R0 cov: covPhi=8.41e-6, covLoc0=81)"),
    ("U0_baseline", "U3_localtan", "Unrotated Add-One-In (U0 -> U3, fixed U0 cov: covPhi=0.1089, covLoc0=81)"),
    ("R7_no_localtan", "R7_all_stage09", "Rotated Leave-One-Out (R7_no_localtan -> R7, fixed R7 tight cov: sigma_phi=100 urad)"),
    ("U7_no_localtan", "U7_all_mr2", "Unrotated Leave-One-Out (U7_no_localtan -> U7, fixed U7 SPD cov: sigma_ty=100 urad)"),
)

TASK3_ARMS: tuple[str, ...] = (
    "U0_baseline",
    "U3_localtan",
    "U7_no_localtan",
    "U7_all_mr2",
    "R0_rot_only",
    "R3_localtan",
    "R7_no_localtan",
    "R7_all_stage09",
)

P_BINS_GEV = np.array([10.0, 20.0, 35.0, 50.0, 75.0, 100.0, 150.0, 250.0, 400.0, 700.0, 1200.0, 3000.0])
INV_P_BINS_GEVINV = np.array([0.0, 0.001, 0.002, 0.004, 0.007, 0.012, 0.020, 0.035, 0.060, 0.100])
DP_PMIN_BINS_GEV = np.array([10.0, 25.0, 50.0, 100.0, 200.0, 400.0, 800.0, 3500.0])
DP_DR_BINS_MM = np.array([0.0, 0.5, 1.0, 2.0, 4.0, 8.0, 15.0, 40.0, 120.0])

SPECIES_META: dict[str, dict[str, Any]] = {
    "e-": {"pdg": 11, "charge": -1, "label": r"$e^-$", "color": "faser:blue"},
    "e+": {"pdg": -11, "charge": +1, "label": r"$e^+$", "color": "faser:red"},
    "mu-": {"pdg": 13, "charge": -1, "label": r"$\mu^-$", "color": "faser:green"},
    "mu+": {"pdg": -13, "charge": +1, "label": r"$\mu^+$", "color": "faser:orange"},
}

FASER_MPL_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")


def setup_faser_style(scale_multipanel: float = 0.72):
    """Apply mandatory FASER Collaboration Matplotlib style (/eos/home-x/xcheng/FASER/faser-mpl-style)."""
    if str(FASER_MPL_STYLE_SRC) not in sys.path:
        sys.path.insert(0, str(FASER_MPL_STYLE_SRC))
    import faser_mpl_style as fms  # noqa: E402

    fms.use_faser_style("faser")
    plt.rcParams.update({
        "font.size": 15.0 * scale_multipanel,
        "axes.labelsize": 17.0 * scale_multipanel,
        "axes.titlesize": 15.5 * scale_multipanel,
        "xtick.labelsize": 13.5 * scale_multipanel,
        "ytick.labelsize": 13.5 * scale_multipanel,
        "legend.fontsize": 11.5 * scale_multipanel,
        "figure.titlesize": 16.5 * scale_multipanel,
    })
    return fms


# ---------------------------------------------------------------------------
# 1. First-Principles Analytical Field Integrals from FaserFieldTable_v2.root
# ---------------------------------------------------------------------------

def compute_analytical_field_integrals(
    bfield_root: Path = DEFAULT_BFIELD_ROOT,
) -> dict[str, Any]:
    """Compute exact Lambda_1(x, y), B_eff(x, y), and zEval=origin fringe residual from FaserFieldTable_v2.root."""
    with uproot.open(bfield_root) as f:
        arr = f["BFieldMap"].arrays(library="np")

    mx = np.asarray(arr["meshx"][0], dtype=np.float64)
    my = np.asarray(arr["meshy"][0], dtype=np.float64)
    mz = np.asarray(arr["meshz"][0], dtype=np.float64)
    nx, ny, nz = len(mx), len(my), len(mz)
    bscale_T = float(arr["bscale"][0]) * 1.0e3  # kT -> T
    bx_xyz = np.asarray(arr["fieldx"][0], dtype=np.float64).reshape((nx, ny, nz)) * bscale_T

    z_12 = np.linspace(Z1_MM, Z2_MM, 2381)  # 0.5 mm step
    w_chord = 1.0 - (z_12 - Z1_MM) / ARM_LENGTH_MM
    z_13 = np.linspace(Z1_MM, Z3_MM, 4761)
    w_tent = np.minimum(z_13 - Z1_MM, Z3_MM - z_13)

    def eval_xy(x_mm: float, y_mm: float) -> dict[str, float]:
        ix = int(np.argmin(np.abs(mx - x_mm)))
        iy = int(np.argmin(np.abs(my - y_mm)))
        prof = np.abs(bx_xyz[ix, iy, :])
        bx_12 = np.interp(z_12, mz, prof)
        bx_13 = np.interp(z_13, mz, prof)
        lam1 = float(C_CODATA_MEV_PER_T_MM * np.trapz(w_chord * bx_12, z_12))
        int_bx_12 = float(np.trapz(bx_12, z_12) * 1.0e-3)  # T*m
        beff_tent = float((C_CODATA_MEV_PER_T_MM / 0.3) * np.trapz(w_tent * bx_13, z_13) / (ARM_LENGTH_MM ** 2))
        fringe = {}
        for dz0 in (26.0, 35.0, 57.0):
            zf = np.linspace(Z1_MM - dz0, Z1_MM, int(round(dz0 * 2)) + 1)
            b_bar = float(np.trapz(np.interp(zf, mz, prof), zf) / dz0)
            # Local tangent evaluated at zEval = z1 - dz0 using circle curvature B_eff_nom over-rotates
            # by +q * c_CODATA * (B_eff - B_bar_01) * dz0 / p
            fringe[f"dz_{int(dz0)}mm"] = {
                "b_bar_T": b_bar,
                "coeff_MeV_rad": float(C_CODATA_MEV_PER_T_MM * (beff_tent - b_bar) * dz0),
            }
        return {
            "x_mm": float(mx[ix]),
            "y_mm": float(my[iy]),
            "lambda1_MeV_rad": lam1,
            "int_bx_s1_s2_Tm": int_bx_12,
            "b_eff_tent_codata_T": beff_tent,
            "fringe_zeval_origin": fringe,
        }

    probe_pts = [(0, 0), (30, 0), (0, 30), (50, 0), (0, 50), (65, 65), (80, 0), (0, 80), (95, 0), (0, 95)]
    profiles = {f"x{x}_y{y}": eval_xy(x, y) for (x, y) in probe_pts}

    # 2D grid inside r <= 100 mm (step 10 mm)
    grid_vals = np.linspace(-100.0, 100.0, 21)
    lam1_grid = np.full((len(grid_vals), len(grid_vals)), np.nan, dtype=np.float64)
    for i, xv in enumerate(grid_vals):
        for j, yv in enumerate(grid_vals):
            if math.hypot(xv, yv) <= 100.5:
                lam1_grid[i, j] = eval_xy(xv, yv)["lambda1_MeV_rad"]

    lam0 = profiles["x0_y0"]["lambda1_MeV_rad"]
    fr35 = profiles["x0_y0"]["fringe_zeval_origin"]["dz_35mm"]["coeff_MeV_rad"]

    # Reference benchmark momentum table
    p_refs = [15.0, 20.0, 50.0, 100.0, 200.0, 500.0, 921.0, 1000.0, 2000.0]
    ref_table = []
    for p_gev in p_refs:
        dt_mrad = lam0 / p_gev  # MeV*rad / GeV = mrad!
        fr_mrad = fr35 / p_gev
        dy35_um = 35.0 * dt_mrad  # mm * mrad = um!
        ref_table.append({
            "p_bend_GeV": p_gev,
            "abs_delta_ty_chord_mrad": dt_mrad,
            "abs_delta_ty_fringe_dz35_mrad": fr_mrad,
            "chord_over_fringe_ratio": dt_mrad / fr_mrad if fr_mrad > 0 else float("nan"),
            "abs_delta_y_orig_dz35_um": dy35_um,
            "chord_in_units_of_sigma_phi_100urad": dt_mrad / 0.10,
            "chord_in_units_of_ckf_gate_1mrad": dt_mrad / 1.0,
        })

    return {
        "tag": "[ANALYTICAL REFERENCE]",
        "bfield_map": str(bfield_root),
        "frame": "FASER physical F: (x_F, y_F, z_F), B_x < 0",
        "station_z_mm": {"z1": Z1_MM, "z2": Z2_MM, "z3": Z3_MM, "L": ARM_LENGTH_MM},
        "c_codata_MeV_per_T_mm": C_CODATA_MEV_PER_T_MM,
        "lambda1_on_axis_MeV_rad": lam0,
        "uniform_circle_approx_MeV_rad": 0.15 * B_EFF_NOMINAL_T * ARM_LENGTH_MM,
        "fringe_zeval_origin_dz35_on_axis_MeV_rad": fr35,
        "chord_to_fringe_ratio_on_axis": lam0 / fr35,
        "profiles": profiles,
        "reference_momentum_table": ref_table,
        "grid_xy_mm": grid_vals.tolist(),
        "lambda1_grid_MeV_rad": [[None if not math.isfinite(v) else round(float(v), 4) for v in row] for row in lam1_grid],
    }


def analytical_chord_bias_mrad(p_bend_gev: np.ndarray, charge: int, lambda1_mev_rad: float = 85.5928) -> np.ndarray:
    """Return Delta t_y^chord = -q * Lambda_1 / p_bend in mrad (note: MeV*rad / GeV == mrad)."""
    return -float(charge) * float(lambda1_mev_rad) / np.asarray(p_bend_gev, dtype=np.float64)


def analytical_fringe_residual_mrad(p_bend_gev: np.ndarray, charge: int, fringe_mev_rad: float = 3.5782) -> np.ndarray:
    """Return zEval=origin fringe over-rotation residual +q * C_fringe / p_bend in mrad."""
    return +float(charge) * float(fringe_mev_rad) / np.asarray(p_bend_gev, dtype=np.float64)


# ---------------------------------------------------------------------------
# 2. Compact Tuple Discovery & Flexible Loader
# ---------------------------------------------------------------------------

def _pick_branch(tree: Any, candidates: Sequence[str], required: bool = False) -> str | None:
    keys = set(tree.keys())
    for c in candidates:
        if c in keys:
            return c
    if required:
        raise KeyError(f"None of branches {candidates} found in TTree {tree.name!r}; available={sorted(keys)}")
    return None


def _decode_arm_ids(raw_arr: np.ndarray) -> np.ndarray:
    """Normalize arm_id branch (int code or string/bytes) into canonical string arm IDs."""
    if raw_arr.dtype.kind in ("i", "u"):
        return np.array([INT_TO_ARM_ID.get(int(v), f"arm_{int(v)}") for v in raw_arr], dtype=object)
    out = []
    for v in raw_arr:
        s = v.decode("utf-8") if isinstance(v, (bytes, bytearray)) else str(v)
        out.append(s)
    return np.array(out, dtype=object)


def _decode_str_ids(raw_arr: np.ndarray, default_val: str) -> np.ndarray:
    if raw_arr is None:
        return np.array([default_val], dtype=object)
    if raw_arr.dtype.kind in ("i", "u"):
        return np.array([str(int(v)) for v in raw_arr], dtype=object)
    return np.array([v.decode("utf-8") if isinstance(v, (bytes, bytearray)) else str(v) for v in raw_arr], dtype=object)


def discover_shard_tuples(
    tuples_root: Path,
    dsids: Sequence[str],
    include_b0_smoke: bool = False,
    exclude_arm_groups: Sequence[str] = ("G_T4_mat",),
) -> dict[str, list[dict[str, Any]]]:
    """Discover completed compact.root + summary.json shards per DSID under 00_shared_tuples."""
    by_dsid: dict[str, list[dict[str, Any]]] = {d: [] for d in dsids}
    if not tuples_root.exists():
        return by_dsid
    excl_groups = set(exclude_arm_groups)
    for summary_path in sorted(tuples_root.rglob("summary.json")):
        if not include_b0_smoke and "b0_smoke" in summary_path.parts:
            continue
        try:
            meta = json.loads(summary_path.read_text())
        except Exception:
            continue
        if meta.get("status") != "ok":
            continue
        if not include_b0_smoke and str(meta.get("batch_id", "")) == "b0":
            continue
        arm_group = str(meta.get("arm_group", ""))
        if arm_group in excl_groups:
            continue
        dsid = str(meta.get("dataset_id", ""))
        if dsid not in by_dsid:
            continue
        sdir = summary_path.parent
        # Locate compact ROOT file in the same directory
        root_candidates = sorted(sdir.glob("*.root"))
        if not root_candidates:
            continue
        json_candidates = [p for p in sorted(sdir.glob("*.json")) if p.name not in ("summary.json", "run_manifest.json")]
        by_dsid[dsid].append({
            "task_id": meta.get("task_id", sdir.name),
            "batch_id": meta.get("batch_id", ""),
            "dataset_id": dsid,
            "file_id": str(meta.get("file_id", "")),
            "chunk_tag": sdir.name,
            "arm_group": arm_group,
            "root_path": root_candidates[0],
            "pres_json_path": json_candidates[0] if json_candidates else None,
            "summary": meta,
        })
    return by_dsid


def load_skipped_extreme_events(tuples_root: Path) -> dict[str, set[tuple[str, int]]]:
    """Load optional skipped_extreme_events.json for exact symmetric event exclusion across all arms."""
    by_dsid: dict[str, set[tuple[str, int]]] = defaultdict(set)
    candidates = [
        tuples_root / "skipped_extreme_events.json",
        tuples_root / "manifests" / "skipped_extreme_events.json",
        tuples_root / "manifests" / "batch_b2_dp" / "skipped_extreme_events.json",
    ]
    for p in candidates:
        if not p.is_file():
            continue
        try:
            doc = json.loads(p.read_text())
        except Exception:
            continue
        entries: list[dict[str, Any]] = []
        if isinstance(doc, list):
            entries = [x for x in doc if isinstance(x, dict)]
        elif isinstance(doc, dict):
            if isinstance(doc.get("s11_b2_symmetric_exclusion"), list):
                entries = [x for x in doc["s11_b2_symmetric_exclusion"] if isinstance(x, dict)]
            elif isinstance(doc.get("skipped_events"), list):
                entries = [x for x in doc["skipped_events"] if isinstance(x, dict)]
            elif isinstance(doc.get("events"), list):
                entries = [x for x in doc["events"] if isinstance(x, dict)]
            else:
                for dk, dv in doc.items():
                    if "t4_mat_only" in dk:
                        continue
                    if isinstance(dv, list):
                        for item in dv:
                            if isinstance(item, dict):
                                entries.append({"dataset_id": dk, **item})
        for item in entries:
            dsid = str(item.get("dataset_id", ""))
            fid = str(item.get("file_id", ""))
            if not dsid or not fid:
                continue
            if "source_entry" in item and item["source_entry"] is not None:
                by_dsid[dsid].add((fid, int(item["source_entry"])))
            elif "source_entries" in item and isinstance(item["source_entries"], list):
                for se in item["source_entries"]:
                    by_dsid[dsid].add((fid, int(se)))
            elif "skip_events" in item and "nevents" in item:
                sk = int(item["skip_events"])
                nv = int(item["nevents"])
                for se in range(sk, sk + nv):
                    by_dsid[dsid].add((fid, se))
    return dict(by_dsid)


def apply_symmetric_event_exclusion(
    tables: dict[str, Any],
    excluded_events: set[tuple[str, int]],
) -> dict[str, Any]:
    """Symmetrically remove excluded (file_id, source_entry) events from truth, seeds, and tracks."""
    if not excluded_events:
        return {"n_excluded_events": 0, "n_truth_rows_dropped": 0, "n_seed_rows_dropped": 0, "n_track_rows_dropped": 0}

    def _filter_dict(d: dict[str, np.ndarray]) -> int:
        if not d or len(d.get("source_entry", [])) == 0:
            return 0
        fids = d["file_id"]
        se = d["source_entry"]
        keep = np.array([(str(fids[i]), int(se[i])) not in excluded_events for i in range(len(se))], dtype=bool)
        dropped = int(len(se) - np.sum(keep))
        if dropped > 0:
            for k in list(d.keys()):
                d[k] = d[k][keep]
        return dropped

    n_t = _filter_dict(tables.get("truth", {}))
    n_s = sum(_filter_dict(v) for v in tables.get("seeds", {}).values())
    n_k = sum(_filter_dict(v) for v in tables.get("tracks", {}).values())
    return {
        "n_excluded_events": len(excluded_events),
        "n_truth_rows_dropped": n_t,
        "n_seed_rows_dropped": n_s,
        "n_track_rows_dropped": n_k,
    }


def load_dsid_tables(
    shards: Sequence[Mapping[str, Any]],
    arms_needed: set[str],
    load_seeds: bool = True,
    load_tracks: bool = True,
    excluded_events: set[tuple[str, int]] | None = None,
) -> dict[str, Any]:
    """Load event-deduplicated truth_particles and per-arm seeds_compact / tracks_compact for one DSID.

    Uses exact (file_id, source_entry) event-level deduplication so mixed shard splits
    (e.g., 1x500 chunk in G2_U_comb vs 5x100 split sub-chunks in G1_U_core) never double-count
    or drop any event.
    """
    truth_chunks: list[dict[str, np.ndarray]] = []
    seen_truth_events: set[tuple[str, int]] = set()
    seen_seed_arm_events: dict[str, set[tuple[str, int]]] = defaultdict(set)
    seen_trk_arm_events: dict[str, set[tuple[str, int]]] = defaultdict(set)
    seeds_by_arm: dict[str, list[dict[str, np.ndarray]]] = defaultdict(list)
    tracks_by_arm: dict[str, list[dict[str, np.ndarray]]] = defaultdict(list)

    for sh in shards:
        rpath = Path(sh["root_path"])
        fallback_fid = str(sh["file_id"] or rpath.stem)
        with uproot.open(rpath) as f:
            tkeys = {k.split(";")[0] for k in f.keys()}

            # 1) truth_particles (exact per-(file_id, source_entry) deduplication across arm groups & sub-chunks)
            if "truth_particles" in tkeys:
                tt = f["truth_particles"]
                if tt.num_entries > 0:
                    b_fid = _pick_branch(tt, ["file_id", "canonical_file_id", "file_idx"])
                    b_se = _pick_branch(tt, ["source_entry"], required=True)
                    b_bc = _pick_branch(tt, ["barcode", "canonical_barcode"], required=True)
                    b_pdg = _pick_branch(tt, ["pdg", "pdg_id"], required=True)
                    b_q = _pick_branch(tt, ["charge"], required=True)
                    b_isfid = _pick_branch(tt, ["is_fiducial"], required=True)
                    b_p = _pick_branch(tt, ["p_prod", "p_truth"], required=True)
                    opt_cols = {
                        "px_prod": ["px_prod"],
                        "py_prod": ["py_prod"],
                        "pz_prod": ["pz_prod"],
                        "vtx_z_F": ["vtx_z_F", "vtx_z"],
                        "st1_x_F": ["st1_x_F", "st1_x"],
                        "st1_y_F": ["st1_y_F", "st1_y"],
                        "st1_z_F": ["st1_z_F", "st1_z"],
                        "st1_tx_F": ["st1_tx_F", "st1_tx"],
                        "st1_ty_F": ["st1_ty_F", "st1_ty"],
                        "r_max_truth": ["r_max_truth"],
                        "dR_s1_pair": ["dR_s1_pair"],
                        "dy_s1_pair": ["dy_s1_pair"],
                        "p_disc_st1": ["p_disc_st1"],
                        "p_disc_min": ["p_disc_min"],
                    }
                    req = [b for b in [b_fid, b_se, b_bc, b_pdg, b_q, b_isfid, b_p] if b is not None]
                    opt_map: dict[str, str] = {}
                    for k, cands in opt_cols.items():
                        b = _pick_branch(tt, cands)
                        if b:
                            opt_map[k] = b
                            req.append(b)
                    arr = tt.arrays(list(dict.fromkeys(req)), library="np")
                    se = np.asarray(arr[b_se], dtype=np.int64)
                    n = len(se)
                    fids = np.full(n, fallback_fid, dtype=object) if b_fid is None else _decode_str_ids(arr[b_fid], fallback_fid)
                    if fids.size > 0 and str(fids[0]).isdigit() and fallback_fid:
                        fids = np.full(n, fallback_fid, dtype=object)
                    # Keep all rows belonging to events not yet seen in seen_truth_events
                    new_evts_here: set[tuple[str, int]] = set()
                    keep = np.zeros(n, dtype=bool)
                    for i in range(n):
                        ek = (str(fids[i]), int(se[i]))
                        if ek not in seen_truth_events:
                            keep[i] = True
                            new_evts_here.add(ek)
                    seen_truth_events.update(new_evts_here)
                    if np.any(keep):
                        rec = {
                            "file_id": fids[keep],
                            "source_entry": se[keep],
                            "barcode": np.asarray(arr[b_bc][keep], dtype=np.uint64) % 1000000,
                            "pdg": np.asarray(arr[b_pdg][keep], dtype=np.int32),
                            "charge": np.asarray(arr[b_q][keep], dtype=np.int32),
                            "is_fiducial": np.asarray(arr[b_isfid][keep], dtype=np.int32) != 0,
                            "p_prod": np.asarray(arr[b_p][keep], dtype=np.float64),
                        }
                        for k, b in opt_map.items():
                            rec[k] = np.asarray(arr[b][keep], dtype=np.float64)
                        truth_chunks.append(rec)

            # 2) seeds_compact (strictly skipping buggy t_p / t_pT!)
            if load_seeds and "seeds_compact" in tkeys:
                ts = f["seeds_compact"]
                if ts.num_entries > 0:
                    b_arm = _pick_branch(ts, ["arm_id", "arm_int"], required=True)
                    b_se = _pick_branch(ts, ["source_entry"], required=True)
                    b_fid = _pick_branch(ts, ["file_id", "canonical_file_id", "file_idx"])
                    s_opt = {
                        "seed_idx": ["seed_idx"],
                        "n_stations": ["n_stations"],
                        "n_clusters": ["n_clusters"],
                        "q_seed": ["q_seed"],
                        "p_seed": ["p_seed"],
                        "loc0_mm": ["loc0_mm", "loc0"],
                        "loc1_mm": ["loc1_mm", "loc1"],
                        "tx_F": ["tx_F"],
                        "ty_F": ["ty_F"],
                        "origin_z_F": ["origin_z_F"],
                        "maj_bc": ["maj_bc"],
                        "n_maj_hits": ["n_maj_hits"],
                        "purity": ["purity"],
                        "is_pure_3st": ["is_pure_3st"],
                        "t_qop_extrap": ["t_qop_extrap"],
                        "t_charge_extrap": ["t_charge_extrap"],
                        "t_loc0": ["t_loc0"],
                        "t_loc1": ["t_loc1"],
                        "t_tx_F": ["t_tx_F"],
                        "t_ty_F": ["t_ty_F"],
                        "chi2": ["chi2"],
                    }
                    req = [b for b in [b_arm, b_se, b_fid] if b is not None]
                    smap: dict[str, str] = {}
                    for k, cands in s_opt.items():
                        b = _pick_branch(ts, cands)
                        if b:
                            smap[k] = b
                            req.append(b)
                    arr = ts.arrays(list(dict.fromkeys(req)), library="np")
                    arm_strs = _decode_arm_ids(arr[b_arm])
                    se = np.asarray(arr[b_se], dtype=np.int64)
                    n = len(se)
                    fids = np.full(n, fallback_fid, dtype=object) if b_fid is None else _decode_str_ids(arr[b_fid], fallback_fid)
                    if fids.size > 0 and str(fids[0]).isdigit() and fallback_fid:
                        fids = np.full(n, fallback_fid, dtype=object)
                    for aid in sorted(set(arm_strs) & arms_needed):
                        amask = arm_strs == aid
                        a_idx = np.nonzero(amask)[0]
                        seen_ev = seen_seed_arm_events[aid]
                        new_ev: set[tuple[str, int]] = set()
                        keep_idx = []
                        for idx in a_idx:
                            ek = (str(fids[idx]), int(se[idx]))
                            if ek not in seen_ev:
                                keep_idx.append(idx)
                                new_ev.add(ek)
                        seen_ev.update(new_ev)
                        if not keep_idx:
                            continue
                        sel = np.array(keep_idx, dtype=np.int64)
                        rec = {"file_id": fids[sel], "source_entry": se[sel]}
                        for k, b in smap.items():
                            v = arr[b][sel]
                            if k == "maj_bc":
                                rec[k] = np.asarray(v, dtype=np.uint64) % 1000000
                            elif k in ("seed_idx", "n_stations", "n_clusters", "q_seed", "n_maj_hits", "is_pure_3st", "t_charge_extrap"):
                                rec[k] = np.asarray(v, dtype=np.int32)
                            else:
                                rec[k] = np.asarray(v, dtype=np.float64)
                        seeds_by_arm[aid].append(rec)

            # 3) tracks_compact
            if load_tracks and "tracks_compact" in tkeys:
                tk = f["tracks_compact"]
                if tk.num_entries > 0:
                    b_arm = _pick_branch(tk, ["arm_id", "arm_int"], required=True)
                    b_se = _pick_branch(tk, ["source_entry"], required=True)
                    b_fid = _pick_branch(tk, ["file_id", "canonical_file_id", "file_idx"])
                    t_opt = {
                        "track_nr": ["track_nr"],
                        "seed_nr": ["seed_nr"],
                        "has_fit": ["has_fit"],
                        "is_good95": ["is_good95"],
                        "n_meas": ["n_meas"],
                        "ndf": ["ndf"],
                        "chi2_ndof": ["chi2_ndof"],
                        "rmax_hit": ["rmax_hit"],
                        "q_reco": ["q_reco"],
                        "qop_fit": ["qop_fit"],
                        "err_qop_fit": ["err_qop_fit"],
                        "pull_qop_fit": ["pull_qop_fit"],
                        "p_reco": ["p_reco"],
                        "tx_F_fit": ["tx_F_fit"],
                        "ty_F_fit": ["ty_F_fit"],
                        "ref_z_F": ["ref_z_F"],
                        "maj_bc": ["maj_bc"],
                        "n_maj_hits": ["n_maj_hits"],
                        "purity": ["purity"],
                        "hit_hash64": ["hit_hash64"],
                        "t_p_extrap": ["t_p_extrap"],
                        "t_charge_extrap": ["t_charge_extrap"],
                        "refit_fallback": ["refit_fallback", "is_refit_fallback"],
                    }
                    req = [b for b in [b_arm, b_se, b_fid] if b is not None]
                    tmap: dict[str, str] = {}
                    for k, cands in t_opt.items():
                        b = _pick_branch(tk, cands)
                        if b:
                            tmap[k] = b
                            req.append(b)
                    arr = tk.arrays(list(dict.fromkeys(req)), library="np")
                    arm_strs = _decode_arm_ids(arr[b_arm])
                    se = np.asarray(arr[b_se], dtype=np.int64)
                    n = len(se)
                    fids = np.full(n, fallback_fid, dtype=object) if b_fid is None else _decode_str_ids(arr[b_fid], fallback_fid)
                    if fids.size > 0 and str(fids[0]).isdigit() and fallback_fid:
                        fids = np.full(n, fallback_fid, dtype=object)
                    for aid in sorted(set(arm_strs) & arms_needed):
                        amask = arm_strs == aid
                        a_idx = np.nonzero(amask)[0]
                        seen_ev = seen_trk_arm_events[aid]
                        new_ev: set[tuple[str, int]] = set()
                        keep_idx = []
                        for idx in a_idx:
                            ek = (str(fids[idx]), int(se[idx]))
                            if ek not in seen_ev:
                                keep_idx.append(idx)
                                new_ev.add(ek)
                        seen_ev.update(new_ev)
                        if not keep_idx:
                            continue
                        sel = np.array(keep_idx, dtype=np.int64)
                        rec = {"file_id": fids[sel], "source_entry": se[sel]}
                        for k, b in tmap.items():
                            v = arr[b][sel]
                            if k in ("maj_bc",):
                                rec[k] = np.asarray(v, dtype=np.uint64) % 1000000
                            elif k == "hit_hash64":
                                rec[k] = np.asarray(v, dtype=np.uint64)
                            elif k in ("track_nr", "seed_nr", "has_fit", "is_good95", "n_meas", "ndf", "q_reco", "n_maj_hits", "t_charge_extrap", "refit_fallback"):
                                rec[k] = np.asarray(v, dtype=np.int32)
                            else:
                                rec[k] = np.asarray(v, dtype=np.float64)
                        tracks_by_arm[aid].append(rec)

    def _concat_dicts(chunks: list[dict[str, np.ndarray]]) -> dict[str, np.ndarray]:
        if not chunks:
            return {}
        keys = sorted(set().union(*[c.keys() for c in chunks]))
        out: dict[str, np.ndarray] = {}
        for k in keys:
            if all(k in c for c in chunks):
                out[k] = np.concatenate([c[k] for c in chunks])
        return out

    result = {
        "truth": _concat_dicts(truth_chunks),
        "seeds": {aid: _concat_dicts(v) for aid, v in seeds_by_arm.items()},
        "tracks": {aid: _concat_dicts(v) for aid, v in tracks_by_arm.items()},
    }
    if excluded_events:
        result["symmetric_exclusion_stats"] = apply_symmetric_event_exclusion(result, excluded_events)
    else:
        result["symmetric_exclusion_stats"] = {
            "n_excluded_events": 0, "n_truth_rows_dropped": 0, "n_seed_rows_dropped": 0, "n_track_rows_dropped": 0,
        }
    return result


# ---------------------------------------------------------------------------
# 3. C++ Paired Bootstrap Subprocess Bridge (S11PB001 Packed Binary)
# ---------------------------------------------------------------------------

def run_cpp_paired_bootstrap(
    truth: Mapping[str, np.ndarray],
    tracks_a: Mapping[str, np.ndarray],
    tracks_b: Mapping[str, np.ndarray],
    arm_a: str,
    arm_b: str,
    *,
    bootstrap_bin: Path = DEFAULT_BOOTSTRAP_BIN,
    purity_grid: Sequence[float] = (0.50, 0.70, 0.90),
    n_bootstrap: int = 10000,
    threads: int = 28,
    seed: int = 20261128,
) -> dict[str, Any]:
    """Pack truth + tracks_a + tracks_b into S11PB001 binary and run stage11_paired_bootstrap."""
    if not truth or len(truth.get("source_entry", [])) == 0:
        raise ValueError("Empty truth table passed to run_cpp_paired_bootstrap")

    # Assign contiguous event_idx for every unique (file_id, source_entry) across truth AND tracks
    # so fake Good95 tracks in non-fiducial events are 100% preserved in n_fake / fake_rate!
    t_fids = truth["file_id"]
    t_se = truth["source_entry"]
    evt_map: dict[tuple[str, int], int] = {}
    t_eidx = np.empty(len(t_se), dtype=np.uint32)
    evt_se_list: list[int] = []
    evt_hash_list: list[int] = []

    def _register_evt(fid_s: str, se_i: int) -> int:
        key = (fid_s, se_i)
        idx = evt_map.get(key)
        if idx is None:
            idx = len(evt_se_list)
            evt_map[key] = idx
            evt_se_list.append(se_i)
            evt_hash_list.append(abs(hash(key)) & 0xFFFFFFFFFFFFFFFF)
        return idx

    for i in range(len(t_se)):
        t_eidx[i] = _register_evt(str(t_fids[i]), int(t_se[i]))

    for tk in (tracks_a, tracks_b):
        if tk and len(tk.get("source_entry", [])) > 0:
            fids = tk["file_id"]
            se = tk["source_entry"]
            for i in range(len(se)):
                _register_evt(str(fids[i]), int(se[i]))

    n_ev = len(evt_se_list)
    ev_arr = np.zeros(
        n_ev,
        dtype=[("h", "<u8"), ("fa", "<u8"), ("fb", "<u8"), ("se", "<i8"), ("idx", "<u4"), ("fl", "<u4")],
    )
    ev_arr["h"] = np.array(evt_hash_list, dtype=np.uint64)
    ev_arr["fa"] = ev_arr["h"]
    ev_arr["fb"] = ev_arr["h"]
    ev_arr["se"] = np.array(evt_se_list, dtype=np.int64)
    ev_arr["idx"] = np.arange(n_ev, dtype=np.uint32)

    tr_arr = np.zeros(
        len(t_se),
        dtype=[("idx", "<u4"), ("pdg", "<i4"), ("q", "<i4"), ("fid", "<i4"), ("bc", "<u8"), ("p", "<f8")],
    )
    tr_arr["idx"] = t_eidx
    tr_arr["pdg"] = np.asarray(truth["pdg"], dtype=np.int32)
    tr_arr["q"] = np.asarray(truth["charge"], dtype=np.int32)
    tr_arr["fid"] = np.asarray(truth["is_fiducial"], dtype=np.int32)
    tr_arr["bc"] = np.asarray(truth["barcode"], dtype=np.uint64) % 1000000
    tr_arr["p"] = np.asarray(truth["p_prod"], dtype=np.float64)

    tk_dtype = np.dtype([
        ("idx", "<u4"), ("tnr", "<u4"), ("nmaj", "<u4"), ("qr", "<i4"),
        ("hf", "<i4"), ("g95", "<i4"), ("mbc", "<u8"), ("hh", "<u8"),
        ("pur", "<f8"), ("chi2", "<f8"), ("pr", "<f8"), ("qop", "<f8"),
    ])

    def pack_tracks(tk: Mapping[str, np.ndarray]) -> np.ndarray:
        if not tk or len(tk.get("source_entry", [])) == 0:
            return np.zeros(0, dtype=tk_dtype)
        fids = tk["file_id"]
        se = tk["source_entry"]
        keep_idx = []
        keep_eidx = []
        for i in range(len(se)):
            eidx = evt_map.get((str(fids[i]), int(se[i])))
            if eidx is not None:
                keep_idx.append(i)
                keep_eidx.append(eidx)
        if not keep_idx:
            return np.zeros(0, dtype=tk_dtype)
        sel = np.array(keep_idx, dtype=np.int64)
        out = np.zeros(len(sel), dtype=tk_dtype)
        out["idx"] = np.array(keep_eidx, dtype=np.uint32)
        out["tnr"] = np.asarray(tk.get("track_nr", np.arange(len(se)))[sel], dtype=np.uint32)
        out["nmaj"] = np.asarray(tk.get("n_maj_hits", np.zeros(len(se)))[sel], dtype=np.uint32)
        out["qr"] = np.asarray(tk.get("q_reco", np.zeros(len(se)))[sel], dtype=np.int32)
        out["hf"] = np.asarray(tk.get("has_fit", np.ones(len(se)))[sel], dtype=np.int32)
        out["g95"] = np.asarray(tk.get("is_good95", np.ones(len(se)))[sel], dtype=np.int32)
        out["mbc"] = np.asarray(tk.get("maj_bc", np.zeros(len(se)))[sel], dtype=np.uint64) % 1000000
        out["hh"] = np.asarray(tk.get("hit_hash64", np.zeros(len(se)))[sel], dtype=np.uint64)
        out["pur"] = np.asarray(tk.get("purity", np.zeros(len(se)))[sel], dtype=np.float64)
        out["chi2"] = np.asarray(tk.get("chi2_ndof", np.full(len(se), np.nan))[sel], dtype=np.float64)
        out["pr"] = np.asarray(tk.get("p_reco", np.full(len(se), np.nan))[sel], dtype=np.float64)
        out["qop"] = np.asarray(tk.get("qop_fit", np.full(len(se), np.nan))[sel], dtype=np.float64)
        return out

    tka = pack_tracks(tracks_a)
    tkb = pack_tracks(tracks_b)

    with tempfile.TemporaryDirectory(prefix="s11_boot_") as td:
        bf = Path(td) / "pair.bin"
        jf = Path(td) / "pair.json"
        with open(bf, "wb") as f:
            f.write(struct.pack("<8sIIQQQQ", b"S11PB001", 1, 0, len(ev_arr), len(tr_arr), len(tka), len(tkb)))
            f.write(ev_arr.tobytes())
            f.write(tr_arr.tobytes())
            f.write(tka.tobytes())
            f.write(tkb.tobytes())
        pgrid_str = ",".join(f"{p:.2f}" for p in purity_grid)
        cmd = [
            str(bootstrap_bin),
            "--bin-input", str(bf),
            "--arm-a", arm_a,
            "--arm-b", arm_b,
            "--purity-grid", pgrid_str,
            "--n-bootstrap", str(n_bootstrap),
            "--seed", str(seed),
            "--threads", str(threads),
            "--output-json", str(jf),
        ]
        subprocess.run(cmd, check=True)
        return json.loads(jf.read_text())


# ---------------------------------------------------------------------------
# 4. Task 3 Physics Analyses: Reference-Plane Audit, Seed Closure, Charge ID, DP Pairs
# ---------------------------------------------------------------------------

def audit_origin_z_identity(
    seeds_off: Mapping[str, np.ndarray],
    seeds_on: Mapping[str, np.ndarray],
) -> dict[str, Any]:
    """Verify |origin_z_F(OFF) - origin_z_F(ON)| == 0.0 mm across all multi-station paired events.

    Separately accounts for rare 1-station fallback seeds (n_stations==1, p_seed=9,999,999 GeV).
    """
    if not seeds_off or not seeds_on or "origin_z_F" not in seeds_off or "origin_z_F" not in seeds_on:
        return {"n_paired_events": 0, "n_exceptions": 0, "max_abs_diff_mm": None, "passed": False}

    def evt_origin_map(s: Mapping[str, np.ndarray]) -> dict[tuple[str, int], tuple[int, float]]:
        out: dict[tuple[str, int], tuple[int, float]] = {}
        fids = s["file_id"]
        se = s["source_entry"]
        oz = s["origin_z_F"]
        nst = s.get("n_stations", np.full(len(se), 3, dtype=np.int32))
        for i in range(len(se)):
            k = (str(fids[i]), int(se[i]))
            if k not in out and math.isfinite(float(oz[i])):
                out[k] = (int(nst[i]), float(oz[i]))
        return out

    m_off = evt_origin_map(seeds_off)
    m_on = evt_origin_map(seeds_on)
    common = set(m_off.keys()) & set(m_on.keys())
    diffs_all = []
    diffs_multi = []
    n_exc_1st = 0
    for k in common:
        n1, z1 = m_off[k]
        n2, z2 = m_on[k]
        d = abs(z1 - z2)
        diffs_all.append(d)
        if n1 >= 2 and n2 >= 2:
            diffs_multi.append(d)
        elif d > 1.0e-9:
            n_exc_1st += 1
    d_multi = np.array(diffs_multi, dtype=np.float64) if diffs_multi else np.zeros(0)
    d_all = np.array(diffs_all, dtype=np.float64) if diffs_all else np.zeros(0)
    n_exc_multi = int(np.sum(d_multi > 1.0e-9)) if len(d_multi) else 0
    max_diff_multi = float(np.max(d_multi)) if len(d_multi) else 0.0
    max_diff_all = float(np.max(d_all)) if len(d_all) else 0.0
    return {
        "n_events_off": len(m_off),
        "n_events_on": len(m_on),
        "n_paired_events": len(common),
        "n_paired_multi_station": len(diffs_multi),
        "n_exceptions_multi_station": n_exc_multi,
        "n_exceptions_1st_fallback": n_exc_1st,
        "n_exceptions": n_exc_multi,
        "max_abs_diff_mm": max_diff_multi,
        "max_abs_diff_all_mm": max_diff_all,
        "passed": (len(diffs_multi) > 0 and n_exc_multi == 0 and max_diff_multi <= 1.0e-9),
    }


def _weighted_median_iqr(vals: np.ndarray) -> dict[str, Any]:
    v = vals[np.isfinite(vals)]
    if len(v) == 0:
        return {"n": 0, "mean": None, "median": None, "iqr68": None, "q16": None, "q84": None}
    q16, q50, q84 = np.percentile(v, [15.865525, 50.0, 84.134475])
    return {
        "n": int(len(v)),
        "mean": float(np.mean(v)),
        "median": float(q50),
        "iqr68": float(0.5 * (q84 - q16)),
        "q16": float(q16),
        "q84": float(q84),
    }


def compute_seed_direction_closure(
    truth: Mapping[str, np.ndarray],
    seeds: Mapping[str, np.ndarray],
    *,
    geometry_rotation: bool,
    seed_b_tesla: float = 0.55,
    purity_min: float = 0.70,
) -> dict[str, Any]:
    """Compute clean 3-station seed Delta t_y [mrad] and Delta y_orig [um] vs 1/p_bend per species.

    Note on upstream material deconfounding:
      - For e+/- (born in decay volume downstream of FASERnu/Veto), extrapolated t_ty_F and p_bend
        have no upstream FASERnu energy loss.
      - For mu+/- (born at z=-3990 mm upstream of ~1965 g/cm^2 FASERnu+Concrete+Pb), zero-eloss
        extrapolated t_ty_F is shifted by upstream-dipole bending; we therefore evaluate mu+/-
        against local Station-1 FaserSiHit slope st1_ty_F (when finite) and local spectrometer
        momentum p_loc = p_seed * (0.473662 / seed_b_tesla), while also recording raw t_ty_F.
    """
    if not seeds or not truth or len(seeds.get("source_entry", [])) == 0:
        return {"by_species": {}, "n_1st_fallback": 0, "n_seeds_total": 0}

    # Map (file_id, source_entry, canonical_barcode) -> truth particle info
    t_map: dict[tuple[str, int, int], tuple[int, int, float, float, bool, float]] = {}
    t_fids = truth["file_id"]
    t_se = truth["source_entry"]
    t_bc = truth["barcode"]
    t_pdg = truth["pdg"]
    t_q = truth["charge"]
    t_p = truth["p_prod"]
    t_fid = truth["is_fiducial"]
    t_py = truth.get("py_prod")
    t_pz = truth.get("pz_prod")
    t_st1_ty = truth.get("st1_ty_F")
    for i in range(len(t_se)):
        p_tot = float(t_p[i])
        if t_py is not None and t_pz is not None and math.isfinite(float(t_py[i])) and math.isfinite(float(t_pz[i])):
            p_bend = math.hypot(float(t_py[i]), float(t_pz[i]))
        else:
            p_bend = p_tot
        st1_ty = float(t_st1_ty[i]) if t_st1_ty is not None else float("nan")
        t_map[(str(t_fids[i]), int(t_se[i]), int(t_bc[i]))] = (
            int(t_pdg[i]),
            int(t_q[i]),
            p_tot,
            p_bend,
            bool(t_fid[i]),
            st1_ty,
        )

    s_fids = seeds["file_id"]
    s_se = seeds["source_entry"]
    n_seeds = len(s_se)
    nst = seeds.get("n_stations", np.full(n_seeds, 3, dtype=np.int32))
    p_seed = seeds.get("p_seed", np.full(n_seeds, np.nan))
    q_seed = seeds.get("q_seed", np.zeros(n_seeds, dtype=np.int32))
    pur = seeds.get("purity", np.zeros(n_seeds))
    mbc = seeds.get("maj_bc", np.zeros(n_seeds, dtype=np.uint64))
    ty_s = seeds.get("ty_F", np.full(n_seeds, np.nan))
    ty_t = seeds.get("t_ty_F", np.full(n_seeds, np.nan))
    if geometry_rotation:
        y_s = seeds.get("loc0_mm", np.full(n_seeds, np.nan))
        y_t = seeds.get("t_loc0", np.full(n_seeds, np.nan))
    else:
        y_s = seeds.get("loc1_mm", np.full(n_seeds, np.nan))
        y_t = seeds.get("t_loc1", np.full(n_seeds, np.nan))
    tqop = seeds.get("t_qop_extrap", np.full(n_seeds, np.nan))
    nmaj = seeds.get("n_maj_hits", np.zeros(n_seeds, dtype=np.int32))
    chi2 = seeds.get("chi2", np.full(n_seeds, np.nan))

    n_1st_fallback = int(np.sum((nst == 1) | (p_seed > 1.0e6)))

    best_seed_for_tkey: dict[tuple[str, int, int], tuple[tuple[int, int, float, float], int]] = {}
    sp_data: dict[str, dict[str, list[float]]] = {
        sp: {"inv_p": [], "dty_mrad": [], "dy_um": []} for sp in SPECIES_META
    }
    b_scale_loc = B_EFF_NOMINAL_T / float(seed_b_tesla) if seed_b_tesla > 0 else 1.0

    for i in range(n_seeds):
        if pur[i] < purity_min or mbc[i] == 0:
            continue
        tkey = (str(s_fids[i]), int(s_se[i]), int(mbc[i]))
        tinfo = t_map.get(tkey)
        if tinfo is None:
            continue
        pdg, q_true, p_tot, p_bend, is_fid, st1_ty = tinfo
        if is_fid:
            cval = float(chi2[i]) if math.isfinite(float(chi2[i])) else 1.0e18
            rank = (int(nst[i]), int(nmaj[i]), float(pur[i]), -cval)
            prev = best_seed_for_tkey.get(tkey)
            if prev is None or rank > prev[0]:
                best_seed_for_tkey[tkey] = (rank, i)

        # Clean 3-station seeds for analytical chord-vs-tangent closure
        if int(nst[i]) == 3 and math.isfinite(float(ty_s[i])):
            sp_name = None
            for k_sp, meta in SPECIES_META.items():
                if meta["pdg"] == pdg:
                    sp_name = k_sp
                    break
            if sp_name is None:
                continue
            # Muons suffer ~3 GeV upstream FASERnu energy loss -> use local Station-1 truth slope & local p
            if abs(pdg) == 13 and math.isfinite(st1_ty) and math.isfinite(float(p_seed[i])) and 5.0 < float(p_seed[i]) < 5.0e5:
                ty_ref = st1_ty
                p_ref = float(p_seed[i]) * b_scale_loc
            else:
                if not math.isfinite(float(ty_t[i])):
                    continue
                ty_ref = float(ty_t[i])
                p_ref = p_bend
                if not (math.isfinite(p_ref) and p_ref > 0.0):
                    if math.isfinite(float(tqop[i])) and abs(float(tqop[i])) > 0.0:
                        p_ref = 1.0 / abs(float(tqop[i]))
            if not (math.isfinite(p_ref) and p_ref >= 10.0):
                continue
            dty_mrad = (float(ty_s[i]) - ty_ref) * 1.0e3
            dy_um = (float(y_s[i]) - float(y_t[i])) * 1.0e3 if (math.isfinite(float(y_s[i])) and math.isfinite(float(y_t[i]))) else float("nan")
            sp_data[sp_name]["inv_p"].append(1.0 / p_ref)
            sp_data[sp_name]["dty_mrad"].append(dty_mrad)
            sp_data[sp_name]["dy_um"].append(dy_um)

    # Seed-level 2x3 unconditional & 2x2 conditional charge confusion matrices
    seed_mat2x3 = [[0, 0, 0], [0, 0, 0]]  # [true+, true-] x [reco+, reco-, unreco]
    seed_mat_by_species: dict[str, list[int]] = {sp: [0, 0, 0] for sp in SPECIES_META}
    seed_p_bins: dict[str, list[dict[str, Any]]] = {sp: [] for sp in SPECIES_META}
    sp_p_records: dict[str, list[tuple[float, int, int]]] = {sp: [] for sp in SPECIES_META}

    for tkey, (pdg, q_true, p_tot, _, is_fid, _) in t_map.items():
        if not is_fid or q_true not in (+1, -1):
            continue
        qrow = 0 if q_true > 0 else 1
        sp_name = next((k for k, m in SPECIES_META.items() if m["pdg"] == pdg), None)
        best = best_seed_for_tkey.get(tkey)
        if best is None:
            seed_mat2x3[qrow][2] += 1
            if sp_name:
                seed_mat_by_species[sp_name][2] += 1
                sp_p_records[sp_name].append((p_tot, q_true, 0))
        else:
            qs = int(q_seed[best[1]])
            qcol = 0 if qs > 0 else (1 if qs < 0 else 2)
            seed_mat2x3[qrow][qcol] += 1
            if sp_name:
                seed_mat_by_species[sp_name][qcol] += 1
                sp_p_records[sp_name].append((p_tot, q_true, qs))

    for sp_name, recs in sp_p_records.items():
        if not recs:
            continue
        p_arr = np.array([r[0] for r in recs])
        qt_arr = np.array([r[1] for r in recs])
        qr_arr = np.array([r[2] for r in recs])
        for bi in range(len(P_BINS_GEV) - 1):
            lo, hi = float(P_BINS_GEV[bi]), float(P_BINS_GEV[bi + 1])
            m = (p_arr >= lo) & (p_arr < hi)
            n_fid_b = int(np.sum(m))
            m_rec = m & (qr_arr != 0)
            n_rec_b = int(np.sum(m_rec))
            n_ok_b = int(np.sum(m_rec & (qr_arr == qt_arr)))
            n_mis_b = int(np.sum(m_rec & (qr_arr == -qt_arr)))
            seed_p_bins[sp_name].append({
                "p_lo": lo, "p_hi": hi, "n_fid": n_fid_b, "n_matched": n_rec_b,
                "n_right": n_ok_b, "n_wrong": n_mis_b,
                "cond_misid": (n_mis_b / n_rec_b) if n_rec_b > 0 else None,
                "uncond_qid_eff": (n_ok_b / n_fid_b) if n_fid_b > 0 else None,
            })

    # Summarize binned closure & linear slope d(Delta t_y) / d(1/p) per species
    by_species: dict[str, Any] = {}
    for sp_name, dd in sp_data.items():
        inv_p = np.array(dd["inv_p"], dtype=np.float64)
        dty = np.array(dd["dty_mrad"], dtype=np.float64)
        dy = np.array(dd["dy_um"], dtype=np.float64)
        if len(inv_p) == 0:
            continue
        bins_out = []
        for bi in range(len(INV_P_BINS_GEVINV) - 1):
            lo, hi = float(INV_P_BINS_GEVINV[bi]), float(INV_P_BINS_GEVINV[bi + 1])
            m = (inv_p >= lo) & (inv_p < hi)
            st_ty = _weighted_median_iqr(dty[m])
            st_y = _weighted_median_iqr(dy[m])
            bins_out.append({
                "inv_p_lo": lo,
                "inv_p_hi": hi,
                "inv_p_med": float(np.median(inv_p[m])) if np.any(m) else None,
                "dty_mrad": st_ty,
                "dy_um": st_y,
            })
        # Robust median-bin linear slope d(dty_mrad)/d(inv_p) in MeV*rad
        xs = np.array([b["inv_p_med"] for b in bins_out if b["dty_mrad"]["n"] >= 20], dtype=np.float64)
        ys = np.array([b["dty_mrad"]["median"] for b in bins_out if b["dty_mrad"]["n"] >= 20], dtype=np.float64)
        slope_mev_rad = float(np.sum(xs * ys) / np.sum(xs * xs)) if len(xs) >= 2 and np.sum(xs * xs) > 0 else None
        by_species[sp_name] = {
            "overall_dty_mrad": _weighted_median_iqr(dty),
            "overall_dy_um": _weighted_median_iqr(dy),
            "fitted_slope_MeV_rad": slope_mev_rad,
            "inv_p_bins": bins_out,
        }

    return {
        "n_seeds_total": n_seeds,
        "n_1st_fallback": n_1st_fallback,
        "seed_charge_2x3_uncond": {
            "true_pos": {"reco_pos": seed_mat2x3[0][0], "reco_neg": seed_mat2x3[0][1], "unreco": seed_mat2x3[0][2]},
            "true_neg": {"reco_pos": seed_mat2x3[1][0], "reco_neg": seed_mat2x3[1][1], "unreco": seed_mat2x3[1][2]},
        },
        "seed_charge_by_species": {
            sp: {"reco_pos": c[0], "reco_neg": c[1], "unreco": c[2]} for sp, c in seed_mat_by_species.items()
        },
        "seed_charge_vs_p": seed_p_bins,
        "by_species_closure": by_species,
    }


def compute_track_charge_and_dp_profiles(
    truth: Mapping[str, np.ndarray],
    tracks: Mapping[str, np.ndarray],
    *,
    purity_min: float = 0.70,
) -> dict[str, Any]:
    """Compute per-p-bin Track Charge ID & signed q/p residual + Dark Photon pair OS/SS/swap vs p_min & dR_S1."""
    if not truth or not tracks or len(truth.get("source_entry", [])) == 0:
        return {"n_refit_fallback": 0, "vs_p": {}, "dp_vs_pmin": [], "dp_vs_dr": []}

    # Build event -> fiducial truth map
    evt_truth: dict[tuple[str, int], dict[int, dict[str, Any]]] = defaultdict(dict)
    t_fids = truth["file_id"]
    t_se = truth["source_entry"]
    t_bc = truth["barcode"]
    t_pdg = truth["pdg"]
    t_q = truth["charge"]
    t_p = truth["p_prod"]
    t_fid = truth["is_fiducial"]
    t_dr = truth.get("dR_s1_pair")
    t_dy = truth.get("dy_s1_pair")
    t_s1x = truth.get("st1_x_F")
    t_s1y = truth.get("st1_y_F")
    for i in range(len(t_se)):
        if not bool(t_fid[i]):
            continue
        ek = (str(t_fids[i]), int(t_se[i]))
        evt_truth[ek][int(t_bc[i])] = {
            "pdg": int(t_pdg[i]),
            "charge": int(t_q[i]),
            "p_prod": float(t_p[i]),
            "dR_s1": float(t_dr[i]) if t_dr is not None and math.isfinite(float(t_dr[i])) else float("nan"),
            "dy_s1": float(t_dy[i]) if t_dy is not None and math.isfinite(float(t_dy[i])) else float("nan"),
            "s1x": float(t_s1x[i]) if t_s1x is not None else float("nan"),
            "s1y": float(t_s1y[i]) if t_s1y is not None else float("nan"),
        }

    # Deterministic best Good95 track per (event, barcode): (n_maj_hits DESC, purity DESC, chi2/ndf ASC, track_nr ASC)
    n_trk = len(tracks.get("source_entry", []))
    has_fit = tracks.get("has_fit", np.ones(n_trk, dtype=np.int32))
    is_g95 = tracks.get("is_good95", np.ones(n_trk, dtype=np.int32))
    refit_fb = tracks.get("refit_fallback")
    n_refit_fallback = int(np.sum(refit_fb != 0)) if refit_fb is not None else int(np.sum(has_fit == 0))

    best_trk: dict[tuple[str, int, int], tuple[tuple[int, float, float, int], int]] = {}
    tk_fids = tracks["file_id"]
    tk_se = tracks["source_entry"]
    tk_mbc = tracks.get("maj_bc", np.zeros(n_trk, dtype=np.uint64))
    tk_pur = tracks.get("purity", np.zeros(n_trk))
    tk_nmaj = tracks.get("n_maj_hits", np.zeros(n_trk, dtype=np.int32))
    tk_chi2 = tracks.get("chi2_ndof", np.full(n_trk, np.nan))
    tk_tnr = tracks.get("track_nr", np.arange(n_trk, dtype=np.int32))
    tk_qr = tracks.get("q_reco", np.zeros(n_trk, dtype=np.int32))
    tk_qop = tracks.get("qop_fit", np.full(n_trk, np.nan))
    tk_pr = tracks.get("p_reco", np.full(n_trk, np.nan))

    for i in range(n_trk):
        if not (has_fit[i] and is_g95[i]):
            continue
        if tk_pur[i] < purity_min or tk_mbc[i] == 0:
            continue
        ek = (str(tk_fids[i]), int(tk_se[i]))
        bc = int(tk_mbc[i])
        if bc not in evt_truth.get(ek, {}):
            continue
        cval = float(tk_chi2[i]) if math.isfinite(float(tk_chi2[i])) else 1.0e18
        rank = (int(tk_nmaj[i]), float(tk_pur[i]), -cval, -int(tk_tnr[i]))
        tkey = (ek[0], ek[1], bc)
        prev = best_trk.get(tkey)
        if prev is None or rank > prev[0]:
            best_trk[tkey] = (rank, i)

    # Per-species momentum-binned Charge ID & signed q/p residual
    sp_recs: dict[str, list[tuple[float, int, int, float]]] = defaultdict(list)
    dp_pair_recs: list[tuple[float, float, float, int, int]] = []  # (p_min, dR_s1, |dy_s1|, q_reco_pos, q_reco_neg)

    for ek, bc_map in evt_truth.items():
        pos_list = []
        neg_list = []
        for bc, ti in bc_map.items():
            q_true = ti["charge"]
            p_true = ti["p_prod"]
            sp_name = next((k for k, m in SPECIES_META.items() if m["pdg"] == ti["pdg"]), None)
            bt = best_trk.get((ek[0], ek[1], bc))
            qr = 0
            dqop_rel = float("nan")
            if bt is not None:
                idx = bt[1]
                qr = int(tk_qr[idx])
                qop_r = float(tk_qop[idx])
                if not math.isfinite(qop_r) and math.isfinite(float(tk_pr[idx])) and float(tk_pr[idx]) > 0.0:
                    qop_r = float(qr) / float(tk_pr[idx])
                if math.isfinite(qop_r) and p_true > 0.0 and q_true in (+1, -1):
                    qop_t = float(q_true) / p_true
                    dqop_rel = (qop_r - qop_t) / abs(qop_t)
            if sp_name:
                sp_recs[sp_name].append((p_true, q_true, qr, dqop_rel))
            if q_true > 0:
                pos_list.append((ti, qr))
            elif q_true < 0:
                neg_list.append((ti, qr))

        if pos_list and neg_list:
            # Primary pair = highest-p fiducial positive and negative leptons
            tp_pos, qr_pos = max(pos_list, key=lambda x: x[0]["p_prod"])
            tp_neg, qr_neg = max(neg_list, key=lambda x: x[0]["p_prod"])
            p_min = min(tp_pos["p_prod"], tp_neg["p_prod"])
            dr_s1 = tp_pos["dR_s1"]
            dy_s1 = abs(tp_pos["dy_s1"]) if math.isfinite(tp_pos["dy_s1"]) else float("nan")
            if not math.isfinite(dr_s1) and all(math.isfinite(v) for v in (tp_pos["s1x"], tp_pos["s1y"], tp_neg["s1x"], tp_neg["s1y"])):
                dr_s1 = math.hypot(tp_pos["s1x"] - tp_neg["s1x"], tp_pos["s1y"] - tp_neg["s1y"])
                dy_s1 = abs(tp_pos["s1y"] - tp_neg["s1y"])
            dp_pair_recs.append((p_min, dr_s1, dy_s1, qr_pos, qr_neg))

    vs_p_out: dict[str, list[dict[str, Any]]] = {}
    for sp_name, recs in sp_recs.items():
        p_arr = np.array([r[0] for r in recs])
        qt_arr = np.array([r[1] for r in recs])
        qr_arr = np.array([r[2] for r in recs])
        dq_arr = np.array([r[3] for r in recs])
        bins = []
        for bi in range(len(P_BINS_GEV) - 1):
            lo, hi = float(P_BINS_GEV[bi]), float(P_BINS_GEV[bi + 1])
            m = (p_arr >= lo) & (p_arr < hi)
            n_fid_b = int(np.sum(m))
            m_rec = m & (qr_arr != 0)
            n_rec_b = int(np.sum(m_rec))
            n_ok_b = int(np.sum(m_rec & (qr_arr == qt_arr)))
            n_mis_b = int(np.sum(m_rec & (qr_arr == -qt_arr)))
            bins.append({
                "p_lo": lo, "p_hi": hi, "n_fid": n_fid_b, "n_matched": n_rec_b,
                "n_right": n_ok_b, "n_wrong": n_mis_b,
                "cond_qid_eff": (n_ok_b / n_rec_b) if n_rec_b > 0 else None,
                "cond_misid": (n_mis_b / n_rec_b) if n_rec_b > 0 else None,
                "uncond_qid_eff": (n_ok_b / n_fid_b) if n_fid_b > 0 else None,
                "uncond_misid": (n_mis_b / n_fid_b) if n_fid_b > 0 else None,
                "dqop_rel": _weighted_median_iqr(dq_arr[m_rec]),
            })
        vs_p_out[sp_name] = bins

    def bin_dp_pairs(var_idx: int, edges: np.ndarray) -> list[dict[str, Any]]:
        if not dp_pair_recs:
            return []
        vals = np.array([r[var_idx] for r in dp_pair_recs], dtype=np.float64)
        qp = np.array([r[3] for r in dp_pair_recs], dtype=np.int32)
        qn = np.array([r[4] for r in dp_pair_recs], dtype=np.int32)
        out = []
        for bi in range(len(edges) - 1):
            lo, hi = float(edges[bi]), float(edges[bi + 1])
            m = np.isfinite(vals) & (vals >= lo) & (vals < hi)
            n_fid_b = int(np.sum(m))
            m2 = m & (qp != 0) & (qn != 0)
            n_2 = int(np.sum(m2))
            n_os = int(np.sum(m2 & (qp * qn < 0)))
            n_ss_pp = int(np.sum(m2 & (qp > 0) & (qn > 0)))
            n_ss_mm = int(np.sum(m2 & (qp < 0) & (qn < 0)))
            n_swap = int(np.sum(m2 & (qp < 0) & (qn > 0)))
            out.append({
                "lo": lo, "hi": hi, "n_fid_pairs": n_fid_b,
                "n_2trk": n_2, "n_os": n_os, "n_ss_pp": n_ss_pp, "n_ss_mm": n_ss_mm, "n_swap": n_swap,
                "eff_2trk": (n_2 / n_fid_b) if n_fid_b > 0 else None,
                "eff_os": (n_os / n_fid_b) if n_fid_b > 0 else None,
                "rate_ss_pp": (n_ss_pp / n_fid_b) if n_fid_b > 0 else None,
                "rate_ss_mm": (n_ss_mm / n_fid_b) if n_fid_b > 0 else None,
                "rate_ss_tot": ((n_ss_pp + n_ss_mm) / n_fid_b) if n_fid_b > 0 else None,
                "rate_swap": (n_swap / n_fid_b) if n_fid_b > 0 else None,
                "swap_frac_of_os": (n_swap / n_os) if n_os > 0 else None,
            })
        return out

    return {
        "n_tracks_total": n_trk,
        "n_refit_fallback": n_refit_fallback,
        "vs_p": vs_p_out,
        "dp_vs_pmin": bin_dp_pairs(0, DP_PMIN_BINS_GEV),
        "dp_vs_dr": bin_dp_pairs(1, DP_DR_BINS_MM),
        "dp_vs_dy": bin_dp_pairs(2, DP_DR_BINS_MM),
    }


# ---------------------------------------------------------------------------
# 5. Publication-Grade English Figures (PNG 300 dpi + Vector PDF + Report PDF)
# ---------------------------------------------------------------------------

def _save_fig_pair(fig: plt.Figure, out_dir: Path, stem: str, pdf_report: PdfPages | None) -> dict[str, str]:
    png_p = out_dir / f"{stem}.png"
    pdf_p = out_dir / f"{stem}.pdf"
    fig.savefig(png_p, dpi=300, bbox_inches="tight")
    fig.savefig(pdf_p, bbox_inches="tight")
    if pdf_report is not None:
        pdf_report.savefig(fig, bbox_inches="tight")
    plt.close(fig)
    return {"png": str(png_p), "pdf": str(pdf_p)}


def plot_fig01_chord_vs_tangent(
    analytical: Mapping[str, Any],
    seed_closures_by_arm: Mapping[str, Mapping[str, Any]],
    out_dir: Path,
    pdf_report: PdfPages | None,
    fms: Any = None,
) -> dict[str, str]:
    """Fig 01: Analytical closure of Delta t_y and Delta y_orig vs 1/p_bend (OFF vs ON)."""
    fig, axes = plt.subplots(2, 2, figsize=(14.0, 9.8))
    inv_p_grid = np.linspace(0.0, 0.085, 300)
    lam0 = analytical["lambda1_on_axis_MeV_rad"]
    fr35 = analytical["fringe_zeval_origin_dz35_on_axis_MeV_rad"]

    arm_off = "R0_rot_only" if "R0_rot_only" in seed_closures_by_arm else next(iter(seed_closures_by_arm), "")
    arm_on = "R3_localtan" if "R3_localtan" in seed_closures_by_arm else ""

    for ax, sp_pair, title in [
        (axes[0, 0], ("e-", "e+"), r"(a) Electrons & Positrons ($A'\to e^+e^-$): $\Delta t_y$ vs $1/p_{\mathrm{bend}}$"),
        (axes[0, 1], ("mu-", "mu+"), r"(b) Muons ($\mu^\pm$, local $t_{y,\mathrm{S1}}$): $\Delta t_y$ vs $1/p_{\mathrm{loc}}$"),
    ]:
        ax.axhline(0.0, color="faser:gray", lw=0.9, ls=":")
        for sp in sp_pair:
            q = SPECIES_META[sp]["charge"]
            col = SPECIES_META[sp]["color"]
            lbl = SPECIES_META[sp]["label"]
            ax.plot(inv_p_grid, -q * lam0 * inv_p_grid, color=col, ls="--", lw=1.7,
                    label=f"[ANALYTICAL] {lbl} chord ({-q*lam0:+.2f}/p)")
            for aid, marker, mfc, tag in [(arm_off, "o", col, "OFF"), (arm_on, "s", "white", "ON")]:
                sc = seed_closures_by_arm.get(aid, {}).get("by_species_closure", {}).get(sp)
                if not sc:
                    continue
                xs, ys, ye = [], [], []
                for b in sc["inv_p_bins"]:
                    if b["dty_mrad"]["n"] >= 10 and b["inv_p_med"] is not None:
                        xs.append(b["inv_p_med"])
                        ys.append(b["dty_mrad"]["median"])
                        ye.append(b["dty_mrad"]["iqr68"] / math.sqrt(b["dty_mrad"]["n"]))
                if xs:
                    ax.errorbar(xs, ys, yerr=ye, fmt=marker, color=col, mfc=mfc, ms=5.5, capsize=2.5,
                                label=f"{lbl} {tag} ({aid})")
        ax.set_xlabel(r"$1 / p_{\mathrm{bend}}$ [$\mathrm{GeV}^{-1}$]")
        ax.set_ylabel(r"Median $\Delta t_y = t_{y,\mathrm{seed}} - t_{y,\mathrm{truth}}$ [mrad]")
        ax.set_title(title, fontsize=10.5)
        ax.set_xlim(0, 0.085)
        ax.grid(True, alpha=0.25)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(fontsize=7.6, ncol=1, loc="best")
    if fms is not None:
        fms.draw_faser_label(ax=axes[0, 0], status="Simulation Internal", loc="lower left", fontsize=10.5)

    # Panel C: Delta y_orig back-projection bias vs 1/p (e+/- only, free of upstream FASERnu dipole eloss)
    ax = axes[1, 0]
    ax.axhline(0.0, color="faser:gray", lw=0.9, ls=":")
    for q, col, lbl in [(-1, "faser:blue", "q = -1"), (+1, "faser:red", "q = +1")]:
        ax.plot(inv_p_grid, q * 35.0 * lam0 * inv_p_grid, color=col, ls="--", lw=1.7,
                label=rf"[ANALYTICAL] {lbl}, $\Delta z_0=35$ mm ($\pm {35.0*lam0:.0f}\ \mu\mathrm{{m}}\cdot\mathrm{{GeV}}/p$)")
    for sp in ("e-", "e+"):
        col = SPECIES_META[sp]["color"]
        for aid, marker, mfc, tag in [(arm_off, "o", col, "OFF"), (arm_on, "s", "white", "ON")]:
            sc = seed_closures_by_arm.get(aid, {}).get("by_species_closure", {}).get(sp)
            if not sc:
                continue
            xs, ys = [], []
            for b in sc["inv_p_bins"]:
                if b["dy_um"]["n"] >= 10 and b["inv_p_med"] is not None:
                    xs.append(b["inv_p_med"])
                    ys.append(b["dy_um"]["median"])
            if xs:
                ax.plot(xs, ys, marker=marker, ls="none", color=col, mfc=mfc, ms=5.4,
                        label=f"{SPECIES_META[sp]['label']} {tag} ({aid})")
    ax.set_xlabel(r"$1 / p_{\mathrm{bend}}$ [$\mathrm{GeV}^{-1}$]")
    ax.set_ylabel(r"Median $\Delta y_{\mathrm{orig}}$ at targetSurface [$\mu$m]")
    ax.set_title(r"(c) $e^\pm$ Back-Projection Bias $\Delta y_{\mathrm{orig}} = -\Delta z_0\,\Delta t_y$ (no upstream FASERnu)", fontsize=10.3)
    ax.set_xlim(0, 0.085)
    ax.set_ylim(-350, 350)
    ax.grid(True, alpha=0.25)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(fontsize=7.3, ncol=2, loc="best")

    # Panel D: Zoom on LocalTangent=ON revealing zEval=origin fringe residual (~+q * 3.58 MeV*rad/p)
    ax = axes[1, 1]
    ax.axhline(0.0, color="faser:gray", lw=0.9, ls=":")
    for q, col, lbl in [(-1, "faser:blue", "q = -1"), (+1, "faser:red", "q = +1")]:
        ax.plot(inv_p_grid, +q * fr35 * inv_p_grid, color=col, ls="-.", lw=1.7,
                label=rf"[ANALYTICAL] {lbl} $z_{{\mathrm{{eval}}}}=\mathrm{{origin}}$ fringe ({+q*fr35:+.2f} MeV$\cdot$rad$/p$)")
    for sp in ("e-", "e+", "mu-", "mu+"):
        col = SPECIES_META[sp]["color"]
        sc = seed_closures_by_arm.get(arm_on, {}).get("by_species_closure", {}).get(sp)
        if not sc:
            continue
        xs, ys, ye = [], [], []
        for b in sc["inv_p_bins"]:
            if b["dty_mrad"]["n"] >= 10 and b["inv_p_med"] is not None:
                xs.append(b["inv_p_med"])
                ys.append(b["dty_mrad"]["median"])
                ye.append(b["dty_mrad"]["iqr68"] / math.sqrt(b["dty_mrad"]["n"]))
        if xs:
            ax.errorbar(xs, ys, yerr=ye, fmt="s", color=col, mfc="white", ms=5.2, capsize=2.5,
                        label=f"{SPECIES_META[sp]['label']} ON ({arm_on})")
    ax.set_xlabel(r"$1 / p_{\mathrm{bend}}$ [$\mathrm{GeV}^{-1}$]")
    ax.set_ylabel(r"Residual $\Delta t_y$ with LocalTangent=ON [mrad]")
    ax.set_title(rf"(d) LocalTangent=ON Zoom: $z_{{\mathrm{{eval}}}}=\mathrm{{origin}}$ Fringe Residual ($\sim 24\times$ smaller)", fontsize=10.5)
    ax.set_xlim(0, 0.085)
    ax.set_ylim(-0.6, 0.6)
    ax.grid(True, alpha=0.25)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(fontsize=7.4, loc="best")

    fig.suptitle(
        "Stage 11 Task 3: S1->S2 Chord vs Local Circle Tangent Analytical Closure\n"
        "Frame: Physical FASER F | Ref Surface: Seed targetSurface (z_F = minZ - 10 mm) | Truth: Extrapolated e+/- & Local S1 mu+/-",
        fontsize=11.8, fontweight="bold", y=1.01,
    )
    fig.tight_layout()
    return _save_fig_pair(fig, out_dir, "fig01_chord_vs_tangent_analytical_closure", pdf_report)


def plot_fig02_charge_confusion_matrices(
    seed_matrices: Mapping[str, Mapping[str, Any]],
    track_matrices: Mapping[str, Mapping[str, Any]],
    out_dir: Path,
    pdf_report: PdfPages | None,
    fms: Any = None,
) -> dict[str, str]:
    """Fig 02: 2x3 Unconditional & 2x2 Conditional Charge Confusion Matrices (Seed & Track) for R0/R3 & R7nl/R7."""
    arms_show = [a for a in ("R0_rot_only", "R3_localtan", "R7_no_localtan", "R7_all_stage09")
                 if a in track_matrices or a in seed_matrices]
    if not arms_show:
        arms_show = ["R0_rot_only", "R3_localtan", "R7_no_localtan", "R7_all_stage09"]

    fig, axes = plt.subplots(2, len(arms_show), figsize=(4.4 * len(arms_show), 8.0))
    if len(arms_show) == 1:
        axes = np.array([[axes[0]], [axes[1]]])

    arm_cov_short = {
        "R0_rot_only": "R0 (OFF)\ncovPhi=8.41e-6, covLoc0=81",
        "R3_localtan": "R3 (ON)\ncovPhi=8.41e-6, covLoc0=81",
        "R7_no_localtan": "R7_no_localtan (OFF)\nsigma_phi=100 urad, covLoc0=0.036",
        "R7_all_stage09": "R7_all_stage09 (ON)\nsigma_phi=100 urad, covLoc0=0.036",
    }
    cmap_name = "faser_blues" if fms is not None else "Blues"

    for row_idx, (lvl_name, src_map) in enumerate([("Seed-Level (2x3 Uncond.)", seed_matrices), ("Track-Level Good95 (2x3 Uncond.)", track_matrices)]):
        for col_idx, aid in enumerate(arms_show):
            ax = axes[row_idx, col_idx]
            m23 = src_map.get(aid, {"true_pos": {"reco_pos": 0, "reco_neg": 0, "unreco": 0},
                                    "true_neg": {"reco_pos": 0, "reco_neg": 0, "unreco": 0}})
            counts = np.array([
                [m23["true_pos"]["reco_pos"], m23["true_pos"]["reco_neg"], m23["true_pos"]["unreco"]],
                [m23["true_neg"]["reco_pos"], m23["true_neg"]["reco_neg"], m23["true_neg"]["unreco"]],
            ], dtype=np.float64)
            row_sums = np.maximum(counts.sum(axis=1, keepdims=True), 1.0)
            pct = 100.0 * counts / row_sums
            ax.imshow(pct, cmap=cmap_name, vmin=0.0, vmax=100.0, aspect="auto")
            for r in range(2):
                matched_r = max(counts[r, 0] + counts[r, 1], 1.0)
                for c in range(3):
                    val = pct[r, c]
                    txt = f"{val:.2f}%\n({int(counts[r, c]):,})"
                    if c < 2:
                        cond_p = 100.0 * counts[r, c] / matched_r
                        txt += f"\n[cond {cond_p:.2f}%]"
                    ax.text(c, r, txt, ha="center", va="center", fontsize=7.8,
                            color="white" if val > 52 else "black")
            ax.set_xticks([0, 1, 2])
            ax.set_xticklabels(["Reco +", "Reco -", "Lost/Unreco"], fontsize=8.8)
            ax.set_yticks([0, 1])
            ax.set_yticklabels(["True +", "True -"], fontsize=8.8)
            ax.tick_params(which="minor", bottom=False, top=False, left=False, right=False)
            if row_idx == 0:
                ax.set_title(arm_cov_short.get(aid, aid), fontsize=9.4, fontweight="bold")
            if col_idx == 0:
                ax.set_ylabel(lvl_name, fontsize=9.4, fontweight="bold")

    fig.text(0.015, 0.995, r"$\mathbf{\it{FASER}}$ Simulation Internal", fontsize=11.0, va="top", ha="left")
    fig.suptitle(
        "Stage 11 Task 3: Seed & Track 2x3 Unconditional (+ 2x2 Conditional) Charge Confusion Matrices\n"
        "Combined Fiducial Lepton Sample (e+, e-, mu+, mu-) | Matching: SDO majority purity >= 0.70 (charge excluded)",
        fontsize=11.5, fontweight="bold", y=1.04,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.965])
    return _save_fig_pair(fig, out_dir, "fig02_seed_track_charge_confusion_matrices", pdf_report)


def plot_fig03_charge_id_and_qop_vs_p(
    track_profiles_by_arm: Mapping[str, Mapping[str, Any]],
    out_dir: Path,
    pdf_report: PdfPages | None,
    fms: Any = None,
) -> dict[str, str]:
    """Fig 03: Conditional/Unconditional Charge ID & signed q/p residual vs p_truth across U0/U3, R0/R3, U7nl/U7, R7nl/R7."""
    fig, axes = plt.subplots(2, 2, figsize=(14.0, 9.6))
    arm_styles = [
        ("U0_baseline", "faser:gray", "--", "o"),
        ("U3_localtan", "faser:blue", "-", "s"),
        ("R0_rot_only", "faser:orange", "--", "^"),
        ("R3_localtan", "faser:red", "-", "v"),
        ("U7_no_localtan", "faser:sky", ":", "D"),
        ("U7_all_mr2", "faser:purple", "-", "P"),
        ("R7_no_localtan", "faser:coral", ":", "<"),
        ("R7_all_stage09", "faser:green", "-", "*"),
    ]

    def combine_species_bins(prof: Mapping[str, Any], sp_list: Sequence[str]) -> list[dict[str, Any]]:
        vs_p = prof.get("vs_p", {})
        nb = len(P_BINS_GEV) - 1
        out = []
        for bi in range(nb):
            nf = nm = nr = nw = 0
            dq_meds = []
            for sp in sp_list:
                if sp in vs_p and bi < len(vs_p[sp]):
                    b = vs_p[sp][bi]
                    nf += b["n_fid"]; nm += b["n_matched"]; nr += b["n_right"]; nw += b["n_wrong"]
                    if b["dqop_rel"]["median"] is not None and b["dqop_rel"]["n"] > 0:
                        dq_meds.append((b["dqop_rel"]["median"], b["dqop_rel"]["n"]))
            med_dq = (sum(m * n for m, n in dq_meds) / sum(n for _, n in dq_meds)) if dq_meds else None
            out.append({
                "p_mid": math.sqrt(P_BINS_GEV[bi] * P_BINS_GEV[bi + 1]),
                "n_fid": nf, "n_matched": nm,
                "uncond_qid": (nr / nf) if nf > 0 else None,
                "cond_misid": (nw / nm) if nm > 0 else None,
                "dqop_med": med_dq,
            })
        return out

    panels = [
        (axes[0, 0], ("e-", "e+"), "uncond_qid", "Unconditional Charge-ID Eff. (N_right / N_fid)", r"(a) $e^\pm$: Unconditional Charge-ID Eff. vs $p_{\mathrm{prod}}$", False),
        (axes[0, 1], ("e-", "e+"), "cond_misid", "Conditional Charge misID (N_wrong / N_matched)", r"(b) $e^\pm$: Conditional Charge misID vs $p_{\mathrm{prod}}$", True),
        (axes[1, 0], ("mu-", "mu+"), "uncond_qid", "Unconditional Charge-ID Eff. (N_right / N_fid)", r"(c) $\mu^\pm$: Unconditional Charge-ID Eff. vs $p_{\mathrm{prod}}$", False),
        (axes[1, 1], ("mu-", "mu+"), "dqop_med", r"Median $(q/p_{\mathrm{reco}} - q/p_{\mathrm{prod}})/|q/p_{\mathrm{prod}}|$", r"(d) $\mu^\pm$: Signed $q/p$ Residual vs $p_{\mathrm{prod}}$", False),
    ]

    for ax, sps, metric, ylabel, title, is_log_y in panels:
        for aid, col, ls, mk in arm_styles:
            if aid not in track_profiles_by_arm:
                continue
            bins = combine_species_bins(track_profiles_by_arm[aid], sps)
            xs = [b["p_mid"] for b in bins if b[metric] is not None and b["n_fid"] >= 10]
            ys = [b[metric] for b in bins if b[metric] is not None and b["n_fid"] >= 10]
            if xs:
                if is_log_y:
                    ys = [max(y, 1.0e-4) for y in ys]
                ax.plot(xs, ys, color=col, ls=ls, marker=mk, ms=4.8, lw=1.5, label=aid)
        ax.set_xscale("log")
        if is_log_y:
            ax.set_yscale("log")
            ax.set_ylim(1.0e-4, 0.5)
        ax.set_xlim(10, 3000)
        ax.set_xlabel(r"Truth $p_{\mathrm{prod}}$ [GeV]")
        ax.set_ylabel(ylabel)
        ax.set_title(title, fontsize=10.3)
        ax.grid(True, which="both", alpha=0.25)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(fontsize=7.4, ncol=2, loc="best")
    if fms is not None:
        fms.draw_faser_label(ax=axes[0, 0], status="Simulation Internal", loc="lower right", fontsize=10.2)

    fig.suptitle(
        "Stage 11 Task 3: Track-Level Charge Identification & Signed q/p Residual vs Momentum\n"
        "Dual Single-Factor Isolation: U0/U3, R0/R3 (legacy cov) & U7_no_localtan/U7, R7_no_localtan/R7 (tight sigma_phi=100 urad)",
        fontsize=11.5, fontweight="bold", y=1.01,
    )
    fig.tight_layout()
    return _save_fig_pair(fig, out_dir, "fig03_charge_id_and_qop_vs_momentum", pdf_report)


def plot_fig04_dark_photon_pair_topology(
    dp_profiles_by_arm: Mapping[str, Mapping[str, Any]],
    out_dir: Path,
    pdf_report: PdfPages | None,
    fms: Any = None,
) -> dict[str, str]:
    """Fig 04: Dark Photon 110051+110033+110038 2-track, OS, SS++/SS--, and true double-flip swap vs p_min & dR_S1."""
    fig, axes = plt.subplots(2, 2, figsize=(14.0, 9.6))
    arms_plot = [
        ("R0_rot_only", "faser:orange", "--", "^"),
        ("R3_localtan", "faser:red", "-", "v"),
        ("R7_no_localtan", "faser:purple", ":", "s"),
        ("R7_all_stage09", "faser:green", "-", "o"),
        ("U0_baseline", "faser:gray", "--", "d"),
        ("U7_all_mr2", "faser:blue", "-", "P"),
    ]

    for row_idx, (key, x_lbl, x_log) in enumerate([
        ("dp_vs_pmin", r"Pair $p_{\min} = \min(p_{e^+}, p_{e^-})$ [GeV]", True),
        ("dp_vs_dr", r"Station-1 Pair Separation $\Delta R_{\mathrm{S1}}$ [mm]", False),
    ]):
        ax_eff = axes[row_idx, 0]
        ax_mis = axes[row_idx, 1]
        for aid, col, ls, mk in arms_plot:
            if aid not in dp_profiles_by_arm:
                continue
            bins = dp_profiles_by_arm[aid].get(key, [])
            xs, y_os, y_ss, y_sw = [], [], [], []
            for b in bins:
                if b["n_fid_pairs"] < 10:
                    continue
                xm = math.sqrt(max(b["lo"], 0.2) * b["hi"]) if x_log else 0.5 * (b["lo"] + b["hi"])
                xs.append(xm)
                y_os.append(b["eff_os"] if b["eff_os"] is not None else np.nan)
                y_ss.append(b["rate_ss_tot"] if b["rate_ss_tot"] is not None else np.nan)
                y_sw.append(b["rate_swap"] if b["rate_swap"] is not None else np.nan)
            if xs:
                ax_eff.plot(xs, y_os, color=col, ls=ls, marker=mk, ms=5.0, lw=1.6, label=f"{aid} (OS)")
                ax_mis.plot(xs, y_ss, color=col, ls=ls, marker=mk, ms=5.0, lw=1.6, label=f"{aid} (SS++ & SS--)")
                if aid in ("R0_rot_only", "R7_no_localtan", "R7_all_stage09"):
                    ax_mis.plot(xs, y_sw, color=col, ls="-.", marker="x", ms=5.8, lw=1.2, label=f"{aid} (Double-Flip Swap)")
        for ax, yl, tt in [
            (ax_eff, "Opposite-Sign (OS) Pair Efficiency", f"Dark Photon OS Pair Efficiency vs {x_lbl}"),
            (ax_mis, "Same-Sign (SS) & True Double-Flip Swap Rate", f"Dark Photon SS & Charge-Swap Rate vs {x_lbl}"),
        ]:
            if x_log:
                ax.set_xscale("log")
            ax.set_xlabel(x_lbl)
            ax.set_ylabel(yl)
            ax.set_title(tt, fontsize=10.1)
            ax.grid(True, which="both", alpha=0.25)
            if ax.get_legend_handles_labels()[0]:
                ax.legend(fontsize=7.2, ncol=2, loc="best")
    if fms is not None:
        fms.draw_faser_label(ax=axes[0, 0], status="Simulation Internal", loc="lower left", fontsize=10.2)

    fig.suptitle(
        "Stage 11 Task 3: Dark Photon (110051 + 110033 + 110038) Pair Topology & Charge-Swap Analysis\n"
        "Denominator: Events with >=1 fiducial e+ and >=1 fiducial e- | Good95 purity >= 0.70",
        fontsize=11.5, fontweight="bold", y=1.01,
    )
    fig.tight_layout()
    return _save_fig_pair(fig, out_dir, "fig04_dark_photon_pair_os_ss_swap", pdf_report)


# ---------------------------------------------------------------------------
# 6. Main Driver
# ---------------------------------------------------------------------------

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 11 Task 3: Seed Direction & Charge-ID Analysis.")
    parser.add_argument("--tuples-root", type=Path, default=DEFAULT_TUPLES_ROOT)
    parser.add_argument("--bfield-root", type=Path, default=DEFAULT_BFIELD_ROOT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--bootstrap-bin", type=Path, default=DEFAULT_BOOTSTRAP_BIN)
    parser.add_argument("--dsids", default="100116,100117,110051,110033,110038")
    parser.add_argument("--n-bootstrap", type=int, default=10000)
    parser.add_argument("--threads", type=int, default=28)
    parser.add_argument("--analytical-only", action="store_true", help="Compute analytical FaserFieldTable_v2 integrals only.")
    args = parser.parse_args(argv)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    analytical = compute_analytical_field_integrals(args.bfield_root)
    (args.output_dir / "analytical_field_integrals.json").write_text(json.dumps(analytical, indent=2) + "\n")

    if args.analytical_only:
        print(f"[task3] Analytical Lambda_1(0,0) = {analytical['lambda1_on_axis_MeV_rad']:.4f} MeV*rad, "
              f"fringe(dz=35mm) = {analytical['fringe_zeval_origin_dz35_on_axis_MeV_rad']:.4f} MeV*rad")
        return 0

    arm_matrix = generate_stage11_matrix()
    dsids = [d.strip() for d in args.dsids.split(",") if d.strip()]
    shards_by_dsid = discover_shard_tuples(args.tuples_root, dsids)
    skipped_by_dsid = load_skipped_extreme_events(args.tuples_root)

    dsid_results: dict[str, Any] = {}
    combined_seed_closures: dict[str, Any] = {}
    combined_seed_2x3: dict[str, dict[str, dict[str, int]]] = defaultdict(
        lambda: {"true_pos": {"reco_pos": 0, "reco_neg": 0, "unreco": 0},
                 "true_neg": {"reco_pos": 0, "reco_neg": 0, "unreco": 0}}
    )
    combined_trk_2x3: dict[str, dict[str, dict[str, int]]] = defaultdict(
        lambda: {"true_pos": {"reco_pos": 0, "reco_neg": 0, "unreco": 0},
                 "true_neg": {"reco_pos": 0, "reco_neg": 0, "unreco": 0}}
    )
    all_tables_for_plots: dict[str, dict[str, Any]] = {}

    for dsid in dsids:
        shards = shards_by_dsid.get(dsid, [])
        if not shards:
            print(f"[task3] WARNING: no completed shards found for DSID {dsid}; skipping.")
            continue
        print(f"[task3] Loading DSID {dsid} ({len(shards)} shards, skipped_excl={len(skipped_by_dsid.get(dsid, set()))})...")
        tables = load_dsid_tables(
            shards, set(TASK3_ARMS), load_seeds=True, load_tracks=True,
            excluded_events=skipped_by_dsid.get(dsid, set()),
        )
        all_tables_for_plots[dsid] = tables
        truth = tables["truth"]
        seeds = tables["seeds"]
        tracks = tables["tracks"]

        origin_audits = {}
        paired_boot = {}
        for arm_off, arm_on, pair_desc in TASK3_ISOLATION_PAIRS:
            pkey = f"{arm_off}_vs_{arm_on}"
            if arm_off in seeds and arm_on in seeds:
                origin_audits[pkey] = audit_origin_z_identity(seeds[arm_off], seeds[arm_on])
            if arm_off in tracks and arm_on in tracks:
                boot_res = run_cpp_paired_bootstrap(
                    truth, tracks[arm_off], tracks[arm_on], arm_off, arm_on,
                    bootstrap_bin=args.bootstrap_bin,
                    purity_grid=(0.50, 0.70, 0.90),
                    n_bootstrap=args.n_bootstrap,
                    threads=args.threads,
                )
                boot_res["pair_description"] = pair_desc
                boot_res["cov_arm_a"] = arm_matrix["arms"][arm_off]["seed_covariance"]
                boot_res["cov_arm_b"] = arm_matrix["arms"][arm_on]["seed_covariance"]
                paired_boot[pkey] = boot_res

                # Accumulate Track 2x3 matrices at p=0.70
                for aid, key_a in [(arm_off, "arm_a"), (arm_on, "arm_b")]:
                    m23 = boot_res["by_purity"]["0.70"][key_a]["charge_2x3_uncond"]
                    # Avoid double-counting if arm already accumulated from another pair on same dsid
                    if (dsid, aid) not in combined_seed_closures:
                        pass

        seed_closures = {}
        trk_profiles = {}
        for aid in TASK3_ARMS:
            rot = bool(arm_matrix["arms"][aid]["geometry_rotation"])
            b_arm = float(arm_matrix["arms"][aid]["faser_acts"]["SeedBFieldTesla"])
            if aid in seeds:
                sc = compute_seed_direction_closure(truth, seeds[aid], geometry_rotation=rot, seed_b_tesla=b_arm, purity_min=0.70)
                seed_closures[aid] = sc
                m23 = sc["seed_charge_2x3_uncond"]
                for rk in ("true_pos", "true_neg"):
                    for ck in ("reco_pos", "reco_neg", "unreco"):
                        combined_seed_2x3[aid][rk][ck] += int(m23[rk][ck])
            if aid in tracks:
                tp = compute_track_charge_and_dp_profiles(truth, tracks[aid], purity_min=0.70)
                trk_profiles[aid] = tp
                # Single-arm track 2x3 from paired_boot if available
                for pkey, bres in paired_boot.items():
                    if bres["meta"]["arm_a"] == aid:
                        m23 = bres["by_purity"]["0.70"]["arm_a"]["charge_2x3_uncond"]
                        for rk in ("true_pos", "true_neg"):
                            for ck in ("reco_pos", "reco_neg", "unreco"):
                                combined_trk_2x3[aid][rk][ck] += int(m23[rk][ck])
                        break
                    if bres["meta"]["arm_b"] == aid:
                        m23 = bres["by_purity"]["0.70"]["arm_b"]["charge_2x3_uncond"]
                        for rk in ("true_pos", "true_neg"):
                            for ck in ("reco_pos", "reco_neg", "unreco"):
                                combined_trk_2x3[aid][rk][ck] += int(m23[rk][ck])
                        break

        dsid_results[dsid] = {
            "n_shards": len(shards),
            "symmetric_exclusion": tables.get("symmetric_exclusion_stats", {}),
            "n_truth_rows": len(truth.get("source_entry", [])),
            "n_fid_total": int(np.sum(truth.get("is_fiducial", []))) if truth else 0,
            "origin_z_audits": origin_audits,
            "seed_closures": seed_closures,
            "track_profiles": trk_profiles,
            "paired_bootstrap": paired_boot,
        }

    # Build combined multi-DSID seed closure, track vs-p, and DP pair profiles for figures
    def merge_tables(dsid_subset: Sequence[str]) -> dict[str, Any]:
        sub_t = [all_tables_for_plots[d]["truth"] for d in dsid_subset if d in all_tables_for_plots and all_tables_for_plots[d]["truth"]]
        if not sub_t:
            return {"truth": {}, "seeds": {}, "tracks": {}}
        t_keys = sorted(set.intersection(*[set(c.keys()) for c in sub_t]))
        truth_m = {k: np.concatenate([c[k] for c in sub_t]) for k in t_keys}
        seeds_m: dict[str, dict[str, np.ndarray]] = {}
        tracks_m: dict[str, dict[str, np.ndarray]] = {}
        for aid in TASK3_ARMS:
            ss = [all_tables_for_plots[d]["seeds"][aid] for d in dsid_subset
                  if d in all_tables_for_plots and aid in all_tables_for_plots[d]["seeds"] and all_tables_for_plots[d]["seeds"][aid]]
            if ss:
                sk = sorted(set.intersection(*[set(c.keys()) for c in ss]))
                seeds_m[aid] = {k: np.concatenate([c[k] for c in ss]) for k in sk}
            ts = [all_tables_for_plots[d]["tracks"][aid] for d in dsid_subset
                  if d in all_tables_for_plots and aid in all_tables_for_plots[d]["tracks"] and all_tables_for_plots[d]["tracks"][aid]]
            if ts:
                tk = sorted(set.intersection(*[set(c.keys()) for c in ts]))
                tracks_m[aid] = {k: np.concatenate([c[k] for c in ts]) for k in tk}
        return {"truth": truth_m, "seeds": seeds_m, "tracks": tracks_m}

    merged_all = merge_tables(dsids)
    merged_dp = merge_tables([d for d in dsids if d in ("110051", "110033", "110038")])

    for aid in TASK3_ARMS:
        rot = bool(arm_matrix["arms"][aid]["geometry_rotation"])
        b_arm = float(arm_matrix["arms"][aid]["faser_acts"]["SeedBFieldTesla"])
        if aid in merged_all["seeds"]:
            combined_seed_closures[aid] = compute_seed_direction_closure(
                merged_all["truth"], merged_all["seeds"][aid], geometry_rotation=rot, seed_b_tesla=b_arm, purity_min=0.70
            )
    combined_trk_profiles = {
        aid: compute_track_charge_and_dp_profiles(merged_all["truth"], merged_all["tracks"][aid], purity_min=0.70)
        for aid in TASK3_ARMS if aid in merged_all["tracks"]
    }
    combined_dp_profiles = {
        aid: compute_track_charge_and_dp_profiles(merged_dp["truth"], merged_dp["tracks"][aid], purity_min=0.70)
        for aid in TASK3_ARMS if aid in merged_dp["tracks"]
    }

    # Generate all 4 English figures using mandatory FASER Collaboration style + combined PDF report
    fms = setup_faser_style(scale_multipanel=0.72)
    report_pdf = args.output_dir / "task03_tangent_report.pdf"
    figures: dict[str, dict[str, str]] = {}
    with PdfPages(report_pdf) as pdf:
        figures["fig01"] = plot_fig01_chord_vs_tangent(analytical, combined_seed_closures, args.output_dir, pdf, fms=fms)
        figures["fig02"] = plot_fig02_charge_confusion_matrices(dict(combined_seed_2x3), dict(combined_trk_2x3), args.output_dir, pdf, fms=fms)
        figures["fig03"] = plot_fig03_charge_id_and_qop_vs_p(combined_trk_profiles, args.output_dir, pdf, fms=fms)
        figures["fig04"] = plot_fig04_dark_photon_pair_topology(combined_dp_profiles, args.output_dir, pdf, fms=fms)

    summary = {
        "schema_version": 1,
        "task": "Stage 11 Task 3: Seed Direction (Chord vs Local Tangent) & Charge Identification",
        "plot_style": "faser-mpl-style (faser, Simulation Internal)",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "dsids_requested": dsids,
        "dsids_processed": sorted(dsid_results.keys()),
        "frame": "FASER physical F (x_F, y_F, z_F); rotated ACTS A=(z_F, y_F, -x_F)",
        "reference_surface": "Seed targetSurface (z_F = minZ - 10 mm) & Good95 fitted track",
        "truth_definition": "HepMC production vertex p_prod; extrapolated targetSurface via 1/|t_QoverP| (t_p/t_pT skipped); local S1 FaserSiHit slope for muons",
        "seed_covariances_disclosed": {
            aid: arm_matrix["arms"][aid]["seed_covariance"] for aid in TASK3_ARMS
        },
        "analytical_reference": analytical,
        "combined_seed_charge_2x3": dict(combined_seed_2x3),
        "combined_track_charge_2x3": dict(combined_trk_2x3),
        "dsid_results": dsid_results,
        "figures": figures,
        "report_pdf": str(report_pdf),
    }
    bin_counts = {
        "schema_version": 1,
        "p_bins_GeV": P_BINS_GEV.tolist(),
        "inv_p_bins_GeVinv": INV_P_BINS_GEVINV.tolist(),
        "dp_pmin_bins_GeV": DP_PMIN_BINS_GEV.tolist(),
        "dp_dr_bins_mm": DP_DR_BINS_MM.tolist(),
        "fig01_analytical_and_seed_closure": {
            "lambda1_on_axis_MeV_rad": analytical["lambda1_on_axis_MeV_rad"],
            "fringe_dz35_on_axis_MeV_rad": analytical["fringe_zeval_origin_dz35_on_axis_MeV_rad"],
            "combined_seed_closures": combined_seed_closures,
        },
        "fig02_charge_confusion_matrices": {
            "seed_2x3_uncond": dict(combined_seed_2x3),
            "track_2x3_uncond": dict(combined_trk_2x3),
        },
        "fig03_charge_id_vs_p": combined_trk_profiles,
        "fig04_dark_photon_pairs": combined_dp_profiles,
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (args.output_dir / "bin_counts.json").write_text(json.dumps(bin_counts, indent=2) + "\n")
    print(f"[task3] Completed cleanly -> {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
