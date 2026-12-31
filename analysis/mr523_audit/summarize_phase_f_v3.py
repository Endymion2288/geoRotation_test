#!/usr/bin/env python3
"""Cross-suite Phase F-v3 quantitative synthesizer and Stage 21 companion plotter.

Reads ONLY frozen Phase F-v3 shard artifacts (`phase_f_v3_core`, `phase_f_v3_mrd`,
`phase_f_v3_b1ift` — 303 shards across 13 arms; never touches legacy v1/v2 runs) and
produces:
  1. `phase_f_v3_cross_suite_summary.json` with:
     - Official strict-gate verdicts for all 3 suites
     - Exact R8 40-hex SHA provenance audit across all 303/303 shards
     - Exact R1 branch-length mismatch & low-hit (`nDoF < 0` / non-finite purity) ledger
       across all 13 arms (`B0`/`B1` pre-fix vs 0 across all 11 R1-fixed arms)
     - Exact R2 covariance-check status (`cov_status="not_in_ntuple"`, `n_real_cov_branches=0`)
       + separated `mc_poca` (10) vs `real_data_extrap_only` (15) roundtrip tables
     - Exact `B8_def vs B7` zero-drift table across all 12 `v3_mrd` shards (slicing `B7`
       from `phase_f_v3_core` to the exact same `(input_file, entry)` event sets)
     - Exact single-factor MR D decomposition (`B7` == `B8_def` -> `B8_tan` -> `B8_tancov`
       -> `B8_smooth` -> `B8`) on the exact same 12 high-power shards
     - Exact R9 4-station (`fwd`, `bwd`, `merge`) & 3-station controls (`B0_prereq vs B0`,
       `B4 vs B0_prereq`, `B5 vs B4`, `B5 vs B1_ift`, `B5 vs B1`, `B7 vs B1_ift`)
     - Exact R10 core comparison tables (`B6 vs B0_prereq`, `B6 vs B0`, `B7 vs B5`,
       `B7 vs B6`, `B8 vs B7`, `B4 vs B0_prereq`, `B5 vs B4`) across all groups & datasets
       with exact Wilson 95% CIs, non-Gaussian tails, and paired McNemar p-values
  2. Two publication-quality English Stage 21 companion figures (PNG + per-figure PDF):
     - `fig_v3_mrd_decomposition.{png,pdf}`
     - `fig_v3_r9_4st_and_b5_controls.{png,pdf}`
     bundled together with all `phase_f_v3_core` figures into
     `phase_f_v3_core/plots/phase_f_v3_report.pdf`.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
SCRIPTS_AUDIT_DIR = REPO_ROOT / "scripts" / "mr523_audit"
for _p in (SCRIPT_DIR, SCRIPTS_AUDIT_DIR):
    if _p.is_dir() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from phase_f_config import (  # noqa: E402
    ARM_SPECS,
    PHASE_F_V3_B1IFT_ARMS,
    PHASE_F_V3_CORE_ARMS,
    PHASE_F_V3_MRD_ARMS,
    PHASE_F_V4_ALIGNED_MAT_ARMS,
    VAL_RUNS_ROOT,
    atomic_write_json,
)
from aggregate_and_plot import (  # noqa: E402
    _canonical_file_registry,
    _classify_roundtrip_category,
    _compare_rd_prefix,
    _compute_npz_frame_sanity,
    _concat_mc_group,
    _dedup_matched_indices,
    _scan_arm_shards,
    compare_event_by_event,
    compare_overlay_arms,
    compare_real_data_arms,
    exact_mcnemar_pvalue,
    summarize_mc_arrays,
    wilson_ci,
)

CORE_RUN_DIR = VAL_RUNS_ROOT / "phase_f_v3_core"
MRD_RUN_DIR = VAL_RUNS_ROOT / "phase_f_v3_mrd"
B1IFT_RUN_DIR = VAL_RUNS_ROOT / "phase_f_v3_b1ift"

ALL_13_ARMS: tuple[str, ...] = (
    "B0", "B0_prereq", "B1", "B1_ift", "B4", "B5", "B6", "B7", "B8",
    "B8_def", "B8_tan", "B8_tancov", "B8_smooth",
)

# Exact 1-to-1 mapping from the 12 v3_mrd shards to their corresponding phase_f_v3_core shards.
MRD_TO_CORE_SHARD_MAP: dict[str, tuple[str, int | None]] = {
    "p4_ov_008749_b00": ("p4_ov_008749_b00", None),
    "p4_ov_008749_b22": ("p4_ov_008749_b22", None),
    "p4_ov_10004X_b00": ("p4_ov_10004X_b00", None),
    "p4_ov_10004X_b22": ("p4_ov_10004X_b22", None),
    "abl_p3_3st_110051_f00": ("p3_3st_110051_f00", 500),
    "abl_p3_3st_110051_f02": ("p3_3st_110051_f02", 500),
    "abl_p3_3st_110038_f00": ("p3_3st_110038_f00_s0", 500),
    "abl_p3_3st_110038_f01": ("p3_3st_110038_f01_s0", 500),
    "abl_p1_3st_100047": ("p1_3st_100047_s0", 500),
    "abl_p1_4st_100048": ("p1_4st_100048_s0", 500),
    "abl_p2_3st_100116": ("p2_3st_100116_s0", 500),
    "abl_p2_4st_100117": ("p2_4st_100117_s0", 500),
}


def _f(val: Any, default: float = math.nan) -> float:
    if val is None:
        return default
    try:
        v = float(val)
        return v
    except (TypeError, ValueError):
        return default


def _finite_rms_stats(arr: dict[str, np.ndarray]) -> dict[str, float]:
    """Compute finite unclipped & |rel_p|<5 clipped RMS/mean on deduplicated matched tracks."""
    _, dedup_idx = _dedup_matched_indices(arr)
    if dedup_idx.size == 0:
        return {"n": 0, "rel_p_mean": math.nan, "rel_p_rms": math.nan, "rel_p_rms_clip5": math.nan}
    p_reco = arr["trk_p0"][dedup_idx] * 1e-3
    p_true = arr["trk_p_true"][dedup_idx] * 1e-3
    rel_p = (p_reco - p_true) / np.where(p_true > 0, p_true, 1.0)
    v = rel_p[np.isfinite(rel_p)]
    if v.size == 0:
        return {"n": 0, "rel_p_mean": math.nan, "rel_p_rms": math.nan, "rel_p_rms_clip5": math.nan}
    vc = v[np.abs(v) < 5.0]
    return {
        "n": int(v.size),
        "rel_p_mean": float(np.mean(v)),
        "rel_p_rms": float(np.sqrt(np.mean(v * v))),
        "rel_p_std": float(np.std(v)),
        "rel_p_rms_clip5": float(np.sqrt(np.mean(vc * vc))) if vc.size else math.nan,
        "rel_p_std_clip5": float(np.std(vc)) if vc.size else math.nan,
    }


def _slice_mc_arrays_to_entries(
    arr: dict[str, np.ndarray],
    allowed_entries: np.ndarray,
) -> dict[str, np.ndarray]:
    """Slice concatenated single-shard MC arrays strictly to `allowed_entries`."""
    out: dict[str, np.ndarray] = {}
    if arr["evt_entry_key"].size == 0:
        return arr
    evt_mask = np.isin(arr["evt_entry_key"], allowed_entries)
    trk_mask = np.isin(arr["trk_entry_key"], allowed_entries)
    tr_mask = np.isin(arr["truth_entry_key"], allowed_entries)
    for k, v in arr.items():
        if k.startswith("_"):
            out[k] = v
        elif k.startswith("evt_"):
            out[k] = v[evt_mask]
        elif k.startswith("trk_"):
            out[k] = v[trk_mask]
        elif k.startswith("truth_"):
            out[k] = v[tr_mask]
        else:
            out[k] = v
    return out


def _concat_array_dicts(arrs: list[dict[str, np.ndarray]]) -> dict[str, np.ndarray]:
    """Concatenate a list of per-shard array dicts preserving common keys."""
    valid = [a for a in arrs if a and a.get("evt_file_id", np.empty(0)).size > 0]
    if not valid:
        return {"evt_file_id": np.empty(0, dtype=np.int64), "trk_p0": np.empty(0, dtype=np.float64)}
    keys = [k for k in valid[0].keys() if not k.startswith("_") and all(k in a for a in valid)]
    out: dict[str, np.ndarray] = {k: np.concatenate([a[k] for a in valid]) for k in keys}
    out["_n_duplicate_shard_events"] = np.array(
        [sum(int(a.get("_n_duplicate_shard_events", np.array([0]))[0]) for a in valid)],
        dtype=np.int64,
    )
    return out


def _summarize_overlay_recs(ov_recs: list[dict[str, Any]]) -> dict[str, Any]:
    if not ov_recs:
        return {"n_events": 0}
    out: dict[str, Any] = {
        "n_events": int(sum(r["meta"]["overlay_stats"]["n_events"] for r in ov_recs)),
    }
    for key in ("global_c2r", "crater_12p5_18p5", "small_dY0_lt2", "small_dR1_lt5", "plateau_dR1_30_70"):
        den = int(sum(r["meta"]["overlay_stats"][key]["den"] for r in ov_recs))
        num = int(sum(r["meta"]["overlay_stats"][key]["num"] for r in ov_recs))
        r, lo, hi = wilson_ci(num, den)
        out[key] = {
            "num": num,
            "den": den,
            "eff_pct": r * 100.0,
            "eff_lo_pct": lo * 100.0,
            "eff_hi_pct": hi * 100.0,
        }
    return out


def _timing_summary(recs: list[dict[str, Any]]) -> dict[str, Any]:
    by_mode: dict[str, list[dict[str, Any]]] = {}
    for r in recs:
        by_mode.setdefault(r["meta"]["mode"], []).append(r)
    out: dict[str, Any] = {
        "n_shards": len(recs),
        "total_wall_s": 0.0,
        "total_user_s": 0.0,
        "max_rss_mb": math.nan,
        "by_mode": {},
    }
    all_rss: list[float] = []
    for r in recs:
        t = r["meta"].get("timing") or {}
        ws = _f(t.get("wall_s"))
        us = _f(t.get("user_s"))
        rm = _f(t.get("max_rss_mb"))
        if math.isfinite(ws):
            out["total_wall_s"] += ws
        if math.isfinite(us):
            out["total_user_s"] += us
        if math.isfinite(rm):
            all_rss.append(rm)
    if all_rss:
        out["max_rss_mb"] = float(max(all_rss))
    for mode, mrecs in sorted(by_mode.items()):
        wpe = []
        upe = []
        w_tot = 0.0
        u_tot = 0.0
        e_tot = 0
        for r in mrecs:
            t = r["meta"].get("timing") or {}
            ne = int(r["meta"].get("n_events") or (r["meta"].get("overlay_stats") or {}).get("n_events") or 0)
            ws = _f(t.get("wall_s"))
            us = _f(t.get("user_s"))
            if ne > 0 and math.isfinite(ws):
                wpe.append(ws / ne)
                w_tot += ws
                e_tot += ne
            if ne > 0 and math.isfinite(us):
                upe.append(us / ne)
                u_tot += us
        out["by_mode"][mode] = {
            "n_shards": len(mrecs),
            "n_events": e_tot,
            "total_wall_s": w_tot,
            "total_user_s": u_tot,
            "mean_wall_s_per_evt": (w_tot / e_tot) if e_tot > 0 else math.nan,
            "median_wall_s_per_evt": float(np.median(wpe)) if wpe else math.nan,
            "mean_user_s_per_evt": (u_tot / e_tot) if e_tot > 0 else math.nan,
            "median_user_s_per_evt": float(np.median(upe)) if upe else math.nan,
        }
    return out


def _compact_mc_stats(arr: dict[str, np.ndarray], *, is_4st: bool = False) -> dict[str, Any]:
    s = summarize_mc_arrays(arr, is_4st=is_4st)
    rms = _finite_rms_stats(arr)
    s["rel_p_rms_stats"] = rms
    return s


def _audit_r1_and_r8_and_r2(
    all_arm_recs: dict[str, list[dict[str, Any]]]
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Compute exact R1 branch-mismatch & low-hit ledger, R8 SHA provenance, and R2 cov/roundtrip."""
    r1_arms: dict[str, Any] = {}
    r8_arms: dict[str, Any] = {}
    arms_order = [a for a in ALL_13_ARMS if a in all_arm_recs] + [
        a for a in all_arm_recs if a not in ALL_13_ARMS
    ]

    r2_total_shards = 0
    r2_not_in_ntuple_shards = 0
    r2_max_cov_branches = 0
    r2_cov_status_values: set[str] = set()
    rt_mc_poca: list[dict[str, Any]] = []
    rt_rd_extrap: list[dict[str, Any]] = []
    rt_other: list[dict[str, Any]] = []

    tot_shards = 0
    tot_sha_match = 0
    tot_sha_mismatch = 0
    tot_sha_unverified = 0

    for arm in arms_order:
        recs = all_arm_recs.get(arm, [])
        spec = ARM_SPECS[arm]
        exp_sha = spec.get("expected_git_sha")
        branch_sync = bool(spec.get("branch_sync_supported", False))

        # R8 provenance
        obs_shas: set[str] = set()
        n_match = 0
        n_mis = 0
        n_unv = 0

        # R1 branch mismatches & NPZ low-hit checks
        by_dir_events = {"fwd": 0, "bwd": 0, "merge": 0}
        by_dir_shards = {"fwd": 0, "bwd": 0, "merge": 0}
        by_branch: dict[str, dict[str, int]] = {}
        n_tracks_tot = 0
        n_ndof_lt0 = 0
        n_ndof_eq0 = 0
        n_nmeas_lt0 = 0
        n_nonfin_pur = 0
        n_nonfin_p0 = 0
        n_nonfin_chi2 = 0
        n_nonfin_ndof = 0

        for rec in recs:
            meta = rec["meta"]
            tot_shards += 1
            r2_total_shards += 1

            # R8 check
            obs_sha = meta.get("installed_manifest_git_sha") or meta.get("git_sha")
            if isinstance(obs_sha, str) and len(obs_sha) == 40:
                obs_shas.add(obs_sha)
                if exp_sha and obs_sha == exp_sha:
                    n_match += 1
                    tot_sha_match += 1
                elif exp_sha:
                    n_mis += 1
                    tot_sha_mismatch += 1
                else:
                    n_unv += 1
                    tot_sha_unverified += 1
            else:
                n_unv += 1
                tot_sha_unverified += 1

            # R2 shard-level cov status
            c_st = meta.get("cov_status")
            if c_st is not None:
                r2_cov_status_values.add(str(c_st))
                if c_st == "not_in_ntuple":
                    r2_not_in_ntuple_shards += 1
            else:
                # Overlay shards do not extract full ntuple cov branches; still verify 0 real cov branches
                if meta.get("mode") == "overlay":
                    r2_not_in_ntuple_shards += 1
            n_rcb = int(meta.get("n_real_cov_branches") or 0)
            r2_max_cov_branches = max(r2_max_cov_branches, n_rcb)

            # R2 roundtrip entries
            rt = meta.get("roundtrip_off_vs_on")
            if isinstance(rt, dict):
                rt_rcb = int(rt.get("n_real_cov_branches") or 0)
                r2_max_cov_branches = max(r2_max_cov_branches, rt_rcb)
                if rt.get("cov_status") is not None:
                    r2_cov_status_values.add(str(rt.get("cov_status")))
                entry = {
                    "arm": arm,
                    "shard_tag": meta.get("shard_tag"),
                    "group": meta.get("group"),
                    "mode": meta.get("mode"),
                    "roundtrip": rt,
                }
                cat = _classify_roundtrip_category(entry)
                if cat == "mc_poca":
                    rt_mc_poca.append(entry)
                elif cat == "real_data_extrap_only":
                    rt_rd_extrap.append(entry)
                else:
                    rt_other.append(entry)

            # R1 branch length mismatches from shard summary.json
            for dname in ("fwd", "bwd", "merge"):
                bm = meta.get(f"branch_length_mismatches_{dname}") or {}
                if bm:
                    d_ev = sum(int(v.get("n_mismatched_events", 0)) for v in bm.values())
                    by_dir_events[dname] += d_ev
                    if d_ev > 0:
                        by_dir_shards[dname] += 1
                    for bname, binfo in bm.items():
                        be = by_branch.setdefault(
                            bname,
                            {"n_mismatched_events": 0, "total_branch_entries": 0, "total_selected_tracks": 0},
                        )
                        be["n_mismatched_events"] += int(binfo.get("n_mismatched_events", 0))
                        be["total_branch_entries"] += int(binfo.get("total_branch_entries", 0))
                        be["total_selected_tracks"] += int(binfo.get("total_selected_tracks", 0))

            # R1 NPZ low-hit (`nDoF < 0` / non-finite purity) scan across all directions
            if meta.get("mode") != "overlay":
                with np.load(rec["npz_path"]) as z:
                    for pref in ("fwd_", "bwd_", "merge_"):
                        if f"{pref}trk_p0" not in z:
                            continue
                        p0 = z[f"{pref}trk_p0"]
                        n_t = int(p0.size)
                        n_tracks_tot += n_t
                        if n_t == 0:
                            continue
                        n_nonfin_p0 += int(np.sum(~np.isfinite(p0)))
                        if f"{pref}trk_ndof" in z:
                            nd = z[f"{pref}trk_ndof"]
                            n_nonfin_ndof += int(np.sum(~np.isfinite(nd)))
                            fin_nd = nd[np.isfinite(nd)]
                            n_ndof_lt0 += int(np.sum(fin_nd < 0))
                            n_ndof_eq0 += int(np.sum(fin_nd == 0))
                        if f"{pref}trk_nmeas" in z:
                            nm = z[f"{pref}trk_nmeas"]
                            n_nmeas_lt0 += int(np.sum(nm < 0))
                        if f"{pref}trk_t_purity" in z:
                            pur = z[f"{pref}trk_t_purity"]
                            n_nonfin_pur += int(np.sum(~np.isfinite(pur)))
                        if f"{pref}trk_chi2" in z:
                            c2 = z[f"{pref}trk_chi2"]
                            n_nonfin_chi2 += int(np.sum(~np.isfinite(c2)))

        for binfo in by_branch.values():
            binfo["excess_entries"] = binfo["total_branch_entries"] - binfo["total_selected_tracks"]

        r8_arms[arm] = {
            "git_ref": spec.get("git_ref"),
            "expected_git_sha": exp_sha,
            "observed_git_shas": sorted(obs_shas),
            "n_shards": len(recs),
            "n_matched": n_match,
            "n_mismatched": n_mis,
            "n_unverified": n_unv,
            "all_match": (len(recs) > 0 and n_match == len(recs) and n_mis == 0 and n_unv == 0),
        }

        r1_arms[arm] = {
            "branch_sync_supported": branch_sync,
            "n_shards": len(recs),
            "total_mismatched_events": sum(by_dir_events.values()),
            "mismatched_events_by_dir": by_dir_events,
            "mismatched_shards_by_dir": by_dir_shards,
            "by_branch": by_branch,
            "total_tracks_scanned": n_tracks_tot,
            "n_ndof_lt0": n_ndof_lt0,
            "n_ndof_eq0": n_ndof_eq0,
            "n_nmeas_lt0_sentinel": n_nmeas_lt0,
            "n_nonfinite_purity": n_nonfin_pur,
            "n_nonfinite_p0": n_nonfin_p0,
            "n_nonfinite_chi2": n_nonfin_chi2,
            "n_nonfinite_ndof": n_nonfin_ndof,
        }

    def _agg_rt_group(entries: list[dict[str, Any]], include_poca: bool) -> dict[str, Any]:
        keys_max = [
            "max_abs_extrap_mm", "max_abs_extrap_theta",
            "max_abs_dx0_mm", "max_abs_dy0_mm", "max_abs_dz0_mm",
            "max_abs_dpx0_mev", "max_abs_dpy0_mev", "max_abs_dpz0_mev",
            "max_abs_dp0_mev", "max_abs_dcharge", "max_abs_dchi2",
            "max_abs_dndof", "max_abs_drmax_mm",
        ]
        if include_poca:
            keys_max += [
                "max_abs_dvtx_x_mm", "max_abs_dvtx_y_mm", "max_abs_dvtx_z_mm",
                "max_abs_dvtx_chi2", "max_abs_dvtx_p_mev",
            ]
        max_vals: dict[str, float] = {}
        for k in keys_max:
            vals = [_f(e["roundtrip"].get(k)) for e in entries]
            fvals = [v for v in vals if math.isfinite(v)]
            max_vals[k] = float(max(fvals)) if fvals else math.nan
        by_arm: dict[str, int] = {}
        for e in entries:
            by_arm[e["arm"]] = by_arm.get(e["arm"], 0) + 1
        out: dict[str, Any] = {
            "n_total": len(entries),
            "n_passed": sum(1 for e in entries if e["roundtrip"].get("roundtrip_pass") is True),
            "counts_by_arm": by_arm,
            "total_tracks_compared": sum(int(e["roundtrip"].get("n_tracks_primary") or 0) for e in entries),
            "total_extrap_compared": sum(int(e["roundtrip"].get("n_compared_extrap") or 0) for e in entries),
            "total_mask_mismatches": sum(int(e["roundtrip"].get("n_mask_mismatches") or 0) for e in entries),
            "max_diffs": max_vals,
            "checks": [
                {
                    "arm": e["arm"],
                    "shard_tag": e["shard_tag"],
                    "pass": bool(e["roundtrip"].get("roundtrip_pass")),
                    "n_tracks": e["roundtrip"].get("n_tracks_primary"),
                    "n_valid_poca_common": e["roundtrip"].get("n_valid_poca_common"),
                    "max_abs_extrap_mm": e["roundtrip"].get("max_abs_extrap_mm"),
                    "max_abs_extrap_theta": e["roundtrip"].get("max_abs_extrap_theta"),
                    "max_abs_dp0_mev": e["roundtrip"].get("max_abs_dp0_mev"),
                    "max_abs_dvtx_z_mm": e["roundtrip"].get("max_abs_dvtx_z_mm"),
                    "max_abs_dvtx_chi2": e["roundtrip"].get("max_abs_dvtx_chi2"),
                    "pixelps_targets_checked": e["roundtrip"].get("pixelps_targets_checked", []),
                    "cov_status": e["roundtrip"].get("cov_status"),
                    "n_real_cov_branches": e["roundtrip"].get("n_real_cov_branches"),
                }
                for e in entries
            ],
        }
        if include_poca:
            out["total_valid_poca_common"] = sum(
                int(e["roundtrip"].get("n_valid_poca_common") or 0) for e in entries
            )
            out["total_poca_mask_mismatches"] = sum(
                int(e["roundtrip"].get("n_poca_mask_mismatches") or 0) for e in entries
            )
        return out

    pre_fix_arms = [a for a in arms_order if not ARM_SPECS[a].get("branch_sync_supported", False)]
    r1_fixed_arms = [a for a in arms_order if ARM_SPECS[a].get("branch_sync_supported", False)]

    r1_ledger = {
        "pre_fix_arms": pre_fix_arms,
        "r1_fixed_arms": r1_fixed_arms,
        "pre_fix_total_mismatched_events": sum(r1_arms[a]["total_mismatched_events"] for a in pre_fix_arms),
        "r1_fixed_total_mismatched_events": sum(r1_arms[a]["total_mismatched_events"] for a in r1_fixed_arms),
        "all_11_r1_fixed_arms_zero_mismatch": all(
            r1_arms[a]["total_mismatched_events"] == 0 for a in r1_fixed_arms
        ),
        "by_arm": r1_arms,
    }

    r8_provenance = {
        "total_shards": tot_shards,
        "total_matched": tot_sha_match,
        "total_mismatched": tot_sha_mismatch,
        "total_unverified": tot_sha_unverified,
        "pct_matched": (100.0 * tot_sha_match / tot_shards) if tot_shards else 0.0,
        "all_100pct_verified": (tot_shards > 0 and tot_sha_match == tot_shards and tot_sha_mismatch == 0 and tot_sha_unverified == 0),
        "by_arm": r8_arms,
    }

    r2_status = {
        "n_shards_checked": r2_total_shards,
        "n_shards_cov_not_in_ntuple_or_overlay": r2_not_in_ntuple_shards,
        "max_n_real_cov_branches": r2_max_cov_branches,
        "cov_status": "not_in_ntuple" if r2_max_cov_branches == 0 else "measured",
        "observed_cov_status_values": sorted(r2_cov_status_values),
        "n_roundtrips_total": len(rt_mc_poca) + len(rt_rd_extrap) + len(rt_other),
        "mc_poca": _agg_rt_group(rt_mc_poca, include_poca=True),
        "real_data_extrap_only": _agg_rt_group(rt_rd_extrap, include_poca=False),
        "other": _agg_rt_group(rt_other, include_poca=False) if rt_other else {"n_total": 0, "n_passed": 0},
    }

    return r1_ledger, r8_provenance, r2_status


def _compare_npz_fields_for_pair(
    arm_shard_rec: dict[str, dict[str, dict[str, Any]]],
    test_arm: str,
    ref_arm: str,
    allowed_entries_by_tag: dict[str, dict[str, np.ndarray]],
) -> dict[str, Any]:
    """Compare EVERY exported NPZ array element-by-element across all 12 aligned shards
    (tracking exact array/element counts and per-field diffs including `rmax` for P2-1)."""
    n_arrays = 0
    n_elements = 0
    n_diff_elements = 0
    field_diffs: dict[str, dict[str, Any]] = {}
    shape_mismatches: list[str] = []

    for mtag in MRD_TO_CORE_SHARD_MAP:
        rec_t = arm_shard_rec[test_arm][mtag]
        rec_r = arm_shard_rec[ref_arm][mtag]
        is_ov = mtag.startswith("p4_ov_")
        with np.load(rec_t["npz_path"]) as zt, np.load(rec_r["npz_path"]) as zr:
            common_keys = sorted(set(zt.files) & set(zr.files))
            if is_ov:
                for k in common_keys:
                    at = zt[k]
                    ar = zr[k]
                    n_arrays += 1
                    if at.shape != ar.shape:
                        shape_mismatches.append(f"{mtag}:{k}({at.shape}!={ar.shape})")
                        continue
                    n_elements += int(at.size)
                    if at.size == 0:
                        continue
                    if np.issubdtype(at.dtype, np.floating) or np.issubdtype(ar.dtype, np.floating):
                        fa = at.astype(np.float64)
                        fb = ar.astype(np.float64)
                        eq = (fa == fb) | (np.isnan(fa) & np.isnan(fb))
                        nd = int(np.sum(~eq))
                        if nd > 0:
                            n_diff_elements += nd
                            fin = np.isfinite(fa) & np.isfinite(fb) & (~eq)
                            mabs = float(np.max(np.abs(fa[fin] - fb[fin]))) if np.any(fin) else math.nan
                            fd = field_diffs.setdefault(k, {"n_diff": 0, "max_abs_diff": 0.0, "shards": []})
                            fd["n_diff"] += nd
                            if math.isfinite(mabs):
                                fd["max_abs_diff"] = max(float(fd["max_abs_diff"]), mabs)
                            if mtag not in fd["shards"]:
                                fd["shards"].append(mtag)
                    else:
                        nd = int(np.sum(at != ar))
                        if nd > 0:
                            n_diff_elements += nd
                            fd = field_diffs.setdefault(k, {"n_diff": 0, "max_abs_diff": 0.0, "shards": []})
                            fd["n_diff"] += nd
                            fd["max_abs_diff"] = max(
                                float(fd["max_abs_diff"]),
                                float(np.max(np.abs(at.astype(np.int64) - ar.astype(np.int64)))),
                            )
                            if mtag not in fd["shards"]:
                                fd["shards"].append(mtag)
            else:
                for pref, allowed_e in allowed_entries_by_tag[mtag].items():
                    ev_t = zt[f"{pref}evt_source_entry"].astype(np.int64)
                    ev_r = zr[f"{pref}evt_source_entry"].astype(np.int64)
                    tr_t = zt[f"{pref}trk_source_entry"].astype(np.int64)
                    tr_r = zr[f"{pref}trk_source_entry"].astype(np.int64)
                    th_t = zt[f"{pref}truth_source_entry"].astype(np.int64) if f"{pref}truth_source_entry" in zt else np.empty(0, dtype=np.int64)
                    th_r = zr[f"{pref}truth_source_entry"].astype(np.int64) if f"{pref}truth_source_entry" in zr else np.empty(0, dtype=np.int64)
                    em_t = np.isin(ev_t, allowed_e)
                    em_r = np.isin(ev_r, allowed_e)
                    tm_t = np.isin(tr_t, allowed_e)
                    tm_r = np.isin(tr_r, allowed_e)
                    hm_t = np.isin(th_t, allowed_e)
                    hm_r = np.isin(th_r, allowed_e)

                    for k in common_keys:
                        if not k.startswith(pref):
                            continue
                        sub = k[len(pref):]
                        if sub.startswith("evt_"):
                            at, ar = zt[k][em_t], zr[k][em_r]
                        elif sub.startswith("trk_"):
                            at, ar = zt[k][tm_t], zr[k][tm_r]
                        elif sub.startswith("truth_"):
                            at, ar = zt[k][hm_t], zr[k][hm_r]
                        else:
                            continue
                        n_arrays += 1
                        if at.shape != ar.shape:
                            shape_mismatches.append(f"{mtag}:{k}({at.shape}!={ar.shape})")
                            continue
                        n_elements += int(at.size)
                        if at.size == 0:
                            continue
                        if np.issubdtype(at.dtype, np.floating) or np.issubdtype(ar.dtype, np.floating):
                            fa = at.astype(np.float64)
                            fb = ar.astype(np.float64)
                            eq = (fa == fb) | (np.isnan(fa) & np.isnan(fb))
                            nd = int(np.sum(~eq))
                            if nd > 0:
                                n_diff_elements += nd
                                fin = np.isfinite(fa) & np.isfinite(fb) & (~eq)
                                mabs = float(np.max(np.abs(fa[fin] - fb[fin]))) if np.any(fin) else math.nan
                                fd = field_diffs.setdefault(k, {"n_diff": 0, "max_abs_diff": 0.0, "shards": []})
                                fd["n_diff"] += nd
                                if math.isfinite(mabs):
                                    fd["max_abs_diff"] = max(float(fd["max_abs_diff"]), mabs)
                                if mtag not in fd["shards"]:
                                    fd["shards"].append(mtag)
                        else:
                            nd = int(np.sum(at != ar))
                            if nd > 0:
                                n_diff_elements += nd
                                fd = field_diffs.setdefault(k, {"n_diff": 0, "max_abs_diff": 0.0, "shards": []})
                                fd["n_diff"] += nd
                                fd["max_abs_diff"] = max(
                                    float(fd["max_abs_diff"]),
                                    float(np.max(np.abs(at.astype(np.int64) - ar.astype(np.int64)))),
                                )
                                if mtag not in fd["shards"]:
                                    fd["shards"].append(mtag)

    rmax_summary = {
        k: v for k, v in field_diffs.items() if k.endswith("_trk_rmax")
    }
    return {
        "test_arm": test_arm,
        "ref_arm": ref_arm,
        "n_arrays_compared": n_arrays,
        "n_elements_compared": n_elements,
        "n_diff_elements": n_diff_elements,
        "n_shape_mismatches": len(shape_mismatches),
        "shape_mismatches": shape_mismatches[:20],
        "all_exact_zero": (n_arrays > 0 and n_diff_elements == 0 and len(shape_mismatches) == 0),
        "rmax_diffs": rmax_summary,
        "diff_fields": field_diffs,
    }


def _build_mrd_12shard_decomposition(
    core_recs: dict[str, list[dict[str, Any]]],
    mrd_recs: dict[str, list[dict[str, Any]]],
    file_registry: dict[str, int],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build exact 12-shard `B8_def vs B7` zero-drift table AND 6-arm single-factor
    MR D decomposition (`B7`, `B8_def`, `B8_tan`, `B8_tancov`, `B8_smooth`, `B8`) on the
    EXACT same 12-shard `(input_file, source_entry)` event sets!"""
    mrd_arms_all = ["B7", "B8_def", "B8_tan", "B8_tancov", "B8_smooth", "B8"]

    # Map each arm's 12 shards by canonical mrd shard_tag
    arm_shard_rec: dict[str, dict[str, dict[str, Any]]] = {}
    for arm in ("B8_def", "B8_tan", "B8_tancov", "B8_smooth"):
        arm_shard_rec[arm] = {r["meta"]["shard_tag"]: r for r in mrd_recs[arm]}
    for arm in ("B7", "B8"):
        by_core_tag = {r["meta"]["shard_tag"]: r for r in core_recs[arm]}
        arm_shard_rec[arm] = {
            mtag: by_core_tag[ctag] for mtag, (ctag, _) in MRD_TO_CORE_SHARD_MAP.items()
        }

    # Reference allowed entries from B8_def for each of the 8 MC shards
    mc_tags = [t for t in MRD_TO_CORE_SHARD_MAP if not t.startswith("p4_ov_")]
    ov_tags = [t for t in MRD_TO_CORE_SHARD_MAP if t.startswith("p4_ov_")]
    allowed_entries_by_tag: dict[str, dict[str, np.ndarray]] = {}
    for mtag in mc_tags:
        rec_ref = arm_shard_rec["B8_def"][mtag]
        allowed_entries_by_tag[mtag] = {}
        for pref in ("fwd_", "bwd_", "merge_"):
            arr = _concat_mc_group([rec_ref], pref, file_registry=file_registry)
            if arr["evt_entry_key"].size > 0:
                allowed_entries_by_tag[mtag][pref] = arr["evt_entry_key"].copy()

    # Load and slice per-arm, per-shard arrays (so B7 and B8 match B8_def event-for-event!)
    per_arm_shard_arrays: dict[str, dict[str, dict[str, dict[str, np.ndarray]]]] = {a: {} for a in mrd_arms_all}
    for arm in mrd_arms_all:
        is_core = arm in ("B7", "B8")
        for mtag in mc_tags:
            rec = arm_shard_rec[arm][mtag]
            per_arm_shard_arrays[arm][mtag] = {}
            for pref, allowed_e in allowed_entries_by_tag[mtag].items():
                arr = _concat_mc_group([rec], pref, file_registry=file_registry)
                if is_core:
                    arr = _slice_mc_arrays_to_entries(arr, allowed_e)
                if not np.array_equal(arr["evt_entry_key"], allowed_e):
                    raise RuntimeError(
                        f"Event entry misalignment on {arm}:{mtag}:{pref}: "
                        f"len {arr['evt_entry_key'].size} vs {allowed_e.size}"
                    )
                per_arm_shard_arrays[arm][mtag][pref] = arr

    # Group definitions on the 12 shards
    group_defs: list[tuple[str, list[str], str, bool]] = [
        ("mc_3st_muons", ["abl_p1_3st_100047", "abl_p2_3st_100116"], "fwd_", False),
        ("mc_3st_muons_bwd", ["abl_p1_3st_100047", "abl_p2_3st_100116"], "bwd_", False),
        ("mc_4st_muons", ["abl_p1_4st_100048", "abl_p2_4st_100117"], "fwd_", True),
        ("mc_4st_muons_bwd", ["abl_p1_4st_100048", "abl_p2_4st_100117"], "bwd_", True),
        ("mc_4st_muons_merge", ["abl_p1_4st_100048", "abl_p2_4st_100117"], "merge_", True),
        ("mc_3st_dark_photon", ["abl_p3_3st_110051_f00", "abl_p3_3st_110051_f02", "abl_p3_3st_110038_f00", "abl_p3_3st_110038_f01"], "fwd_", False),
        ("mc_3st_dark_photon_bwd", ["abl_p3_3st_110051_f00", "abl_p3_3st_110051_f02", "abl_p3_3st_110038_f00", "abl_p3_3st_110038_f01"], "bwd_", False),
        ("mc_all_fwd", mc_tags, "fwd_", False),
    ]

    arm_grp_arrays: dict[str, dict[str, dict[str, np.ndarray]]] = {a: {} for a in mrd_arms_all}
    arm_ov_recs: dict[str, list[dict[str, Any]]] = {
        a: [arm_shard_rec[a][t] for t in ov_tags] for a in mrd_arms_all
    }
    for arm in mrd_arms_all:
        for gname, tags, pref, _ in group_defs:
            arm_grp_arrays[arm][gname] = _concat_array_dicts(
                [per_arm_shard_arrays[arm][t][pref] for t in tags if pref in per_arm_shard_arrays[arm][t]]
            )

    # 1. Exact B8_def vs B7 zero-drift table (group-level + per-shard across all 12 shards)
    b8def_vs_b7_groups: dict[str, Any] = {}
    for gname, _, _, is_4st in group_defs:
        cmp_g = compare_event_by_event(arm_grp_arrays["B8_def"][gname], arm_grp_arrays["B7"][gname])
        s_def = _compact_mc_stats(arm_grp_arrays["B8_def"][gname], is_4st=is_4st)
        s_b7 = _compact_mc_stats(arm_grp_arrays["B7"][gname], is_4st=is_4st)
        b8def_vs_b7_groups[gname] = {
            "comparison": cmp_g,
            "B8_def": {
                "n_events": s_def["n_events"],
                "n_tracks": s_def["n_tracks"],
                "n_unique_matched": s_def["n_unique_matched"],
                "fid_eff_pct": s_def["fid_eff_pct"],
                "gauss_sigma": s_def["rel_p_global"]["gauss_sigma"],
                "iqr68": s_def["rel_p_global"]["iqr68"],
                "qmis_pct": s_def["qmis_pct"],
                "qmis_k": s_def["qmis_k"],
                "qmis_n": s_def["qmis_n"],
                "median_chi2_ndof": s_def["median_chi2_ndof"],
            },
            "B7": {
                "n_events": s_b7["n_events"],
                "n_tracks": s_b7["n_tracks"],
                "n_unique_matched": s_b7["n_unique_matched"],
                "fid_eff_pct": s_b7["fid_eff_pct"],
                "gauss_sigma": s_b7["rel_p_global"]["gauss_sigma"],
                "iqr68": s_b7["rel_p_global"]["iqr68"],
                "qmis_pct": s_b7["qmis_pct"],
                "qmis_k": s_b7["qmis_k"],
                "qmis_n": s_b7["qmis_n"],
                "median_chi2_ndof": s_b7["median_chi2_ndof"],
            },
        }

    ov_cmp_b8def_b7 = compare_overlay_arms(arm_ov_recs["B8_def"], arm_ov_recs["B7"])
    b8def_vs_b7_groups["overlay"] = {
        "comparison": ov_cmp_b8def_b7,
        "B8_def": _summarize_overlay_recs(arm_ov_recs["B8_def"]),
        "B7": _summarize_overlay_recs(arm_ov_recs["B7"]),
    }

    per_shard_rows: list[dict[str, Any]] = []
    for mtag, (ctag, max_n) in MRD_TO_CORE_SHARD_MAP.items():
        r_def = arm_shard_rec["B8_def"][mtag]
        r_b7 = arm_shard_rec["B7"][mtag]
        w_def = _f((r_def["meta"].get("timing") or {}).get("wall_s"))
        w_b7 = _f((r_b7["meta"].get("timing") or {}).get("wall_s"))
        ne_def = int(r_def["meta"].get("n_events") or (r_def["meta"].get("overlay_stats") or {}).get("n_events") or 0)
        ne_b7_full = int(r_b7["meta"].get("n_events") or (r_b7["meta"].get("overlay_stats") or {}).get("n_events") or 0)
        if mtag.startswith("p4_ov_"):
            ov_c = compare_overlay_arms([r_def], [r_b7])
            per_shard_rows.append({
                "mrd_shard_tag": mtag,
                "core_shard_tag": ctag,
                "mode": "overlay",
                "n_events_compared": ov_c["n_common_events"],
                "n_gained": ov_c["improved"],
                "n_lost": ov_c["degraded"],
                "n_lt_diff": ov_c["n_lt_diff"],
                "max_abs_rel_dp": 0.0 if ov_c["zero_drift_pass"] else math.nan,
                "zero_drift_pass": ov_c["zero_drift_pass"],
                "wall_s_per_evt_B8_def": (w_def / ne_def) if ne_def else math.nan,
                "wall_s_per_evt_B7": (w_b7 / ne_b7_full) if ne_b7_full else math.nan,
            })
        else:
            dirs_out: dict[str, Any] = {}
            all_dir_ok = True
            for pref in allowed_entries_by_tag[mtag]:
                c = compare_event_by_event(
                    per_arm_shard_arrays["B8_def"][mtag][pref],
                    per_arm_shard_arrays["B7"][mtag][pref],
                )
                all_dir_ok = all_dir_ok and bool(c["zero_drift_pass"])
                dirs_out[pref.rstrip("_")] = {
                    "n_common_matched": c["n_common_matched"],
                    "n_gained": c["n_gained"],
                    "n_lost": c["n_lost"],
                    "max_abs_rel_dp": c.get("common_max_abs_rel_dp"),
                    "max_abs_dx_mm": c.get("common_max_abs_dx_mm"),
                    "n_charge_flips": c["n_charge_flips"],
                    "poca_drifted": (c.get("poca") or {}).get("n_drifted", 0),
                    "zero_drift_pass": c["zero_drift_pass"],
                }
            per_shard_rows.append({
                "mrd_shard_tag": mtag,
                "core_shard_tag": ctag,
                "mode": r_def["meta"]["mode"],
                "n_events_compared": int(allowed_entries_by_tag[mtag]["fwd_"].size),
                "core_shard_full_nevents": ne_b7_full,
                "directions": dirs_out,
                "zero_drift_pass": all_dir_ok,
                "wall_s_per_evt_B8_def": (w_def / ne_def) if ne_def else math.nan,
                "wall_s_per_evt_B7": (w_b7 / ne_b7_full) if ne_b7_full else math.nan,
            })

    b8def_vs_b7_npz = _compare_npz_fields_for_pair(
        arm_shard_rec, "B8_def", "B7", allowed_entries_by_tag
    )
    b8smooth_vs_b8def_npz = _compare_npz_fields_for_pair(
        arm_shard_rec, "B8_smooth", "B8_def", allowed_entries_by_tag
    )
    b8_vs_b8tancov_npz = _compare_npz_fields_for_pair(
        arm_shard_rec, "B8", "B8_tancov", allowed_entries_by_tag
    )

    b8def_vs_b7 = {
        "n_shards": len(per_shard_rows),
        "all_12_shards_zero_drift_pass": all(r["zero_drift_pass"] for r in per_shard_rows),
        "all_groups_zero_drift_pass": all(
            v["comparison"]["zero_drift_pass"] for v in b8def_vs_b7_groups.values()
        ),
        "full_npz_field_closure": b8def_vs_b7_npz,
        "timing": {
            "B8_def": _timing_summary([arm_shard_rec["B8_def"][t] for t in MRD_TO_CORE_SHARD_MAP]),
            "B7_full_core_shards": _timing_summary([arm_shard_rec["B7"][t] for t in MRD_TO_CORE_SHARD_MAP]),
        },
        "by_group": b8def_vs_b7_groups,
        "by_shard": per_shard_rows,
    }

    # 2. Single-factor MR D decomposition across all 6 arms on the exact same 12 shards
    decomp_arms: dict[str, Any] = {}
    for arm in mrd_arms_all:
        a_out: dict[str, Any] = {
            "label": ARM_SPECS[arm]["label"],
            "mrd_switches": ARM_SPECS[arm].get("mrd_switches", {}),
            "timing": _timing_summary([arm_shard_rec[arm][t] for t in MRD_TO_CORE_SHARD_MAP]),
            "overlay": _summarize_overlay_recs(arm_ov_recs[arm]),
        }
        for gname, _, _, is_4st in group_defs:
            a_out[gname] = _compact_mc_stats(arm_grp_arrays[arm][gname], is_4st=is_4st)
        decomp_arms[arm] = a_out

    decomp_pairs_spec = [
        ("B8_def", "B7"),
        ("B8_tan", "B8_def"),
        ("B8_tancov", "B8_def"),
        ("B8_tancov", "B8_tan"),
        ("B8_smooth", "B8_def"),
        ("B8", "B8_def"),
        ("B8", "B7"),
        ("B8", "B8_tancov"),
        ("B8", "B8_smooth"),
    ]
    decomp_pairs: dict[str, Any] = {}
    for ta, ra in decomp_pairs_spec:
        pk = f"{ta}_vs_{ra}"
        pe: dict[str, Any] = {}
        for gname, _, _, _ in group_defs:
            pe[gname] = compare_event_by_event(arm_grp_arrays[ta][gname], arm_grp_arrays[ra][gname])
        pe["overlay"] = compare_overlay_arms(arm_ov_recs[ta], arm_ov_recs[ra])
        decomp_pairs[pk] = pe

    mrd_decomp = {
        "arms": mrd_arms_all,
        "n_shards": 12,
        "shard_tags": list(MRD_TO_CORE_SHARD_MAP.keys()),
        "by_arm": decomp_arms,
        "pairwise": decomp_pairs,
        "full_npz_field_diffs": {
            "B8_def_vs_B7": b8def_vs_b7_npz,
            "B8_smooth_vs_B8_def": b8smooth_vs_b8def_npz,
            "B8_vs_B8_tancov": b8_vs_b8tancov_npz,
        },
    }
    return b8def_vs_b7, mrd_decomp


def _build_r9_and_r10(
    core_recs: dict[str, list[dict[str, Any]]],
    b1ift_recs: list[dict[str, Any]],
    file_registry: dict[str, int],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build exact R9 4-st & B5 control tables AND R10 core comparison tables across all groups & datasets."""
    all_recs = {**core_recs, "B1_ift": b1ift_recs}

    # Build group arrays for all 9 arms (8 core + B1_ift)
    group_arrays: dict[str, dict[str, dict[str, np.ndarray]]] = {}
    ov_recs_by_arm: dict[str, list[dict[str, Any]]] = {}
    rd_recs_by_arm: dict[str, list[dict[str, Any]]] = {}
    ds_arrays: dict[str, dict[str, dict[str, np.ndarray]]] = {}

    for arm, recs in all_recs.items():
        group_arrays[arm] = {}
        ds_arrays[arm] = {}
        mu3 = [r for r in recs if r["meta"]["mode"] == "mc_3st" and r["meta"]["group"] in ("P1", "P2")]
        mu4 = [r for r in recs if r["meta"]["mode"] == "mc_4st" and r["meta"]["group"] in ("P1", "P2")]
        dp = [r for r in recs if r["meta"]["group"] == "P3"]
        had = [r for r in recs if r["meta"]["mode"] == "mc_3st" and r["meta"]["group"] == "P5"]
        ov_recs_by_arm[arm] = [r for r in recs if r["meta"]["mode"] == "overlay"]
        rd_recs_by_arm[arm] = [r for r in recs if r["meta"]["mode"] == "real_data"]

        for gname, grecs, prefs in (
            ("mc_3st_muons", mu3, ("fwd_", "bwd_")),
            ("mc_4st_muons", mu4, ("fwd_", "bwd_", "merge_")),
            ("mc_3st_dark_photon", dp, ("fwd_", "bwd_")),
            ("mc_3st_hadronic_p5", had, ("fwd_", "bwd_")),
        ):
            if not grecs:
                continue
            for pref in prefs:
                arr = _concat_mc_group(grecs, pref, file_registry=file_registry)
                if arr["evt_file_id"].size == 0:
                    continue
                k = gname if pref == "fwd_" else f"{gname}_{pref.rstrip('_')}"
                group_arrays[arm][k] = arr

            # Also per-dataset arrays (e.g., 100047_3st_fwd, 100047_4st_merge, 110051_fwd, etc.)
            ds_ids = sorted({str(r["meta"].get("dataset_id", "")) for r in grecs})
            mode_tag = "4st" if "4st" in gname else "3st"
            for dsid in ds_ids:
                drecs = [r for r in grecs if str(r["meta"].get("dataset_id", "")) == dsid]
                for pref in prefs:
                    arr = _concat_mc_group(drecs, pref, file_registry=file_registry)
                    if arr["evt_file_id"].size == 0:
                        continue
                    dk = f"{dsid}_{mode_tag}_{pref.rstrip('_')}"
                    ds_arrays[arm][dk] = arr

    # Cache per-(arm, key) MC summaries so each arm's group/dataset is fitted ONCE (not per pair!)
    _grp_stats_cache: dict[tuple[str, str], dict[str, Any]] = {}
    _ds_stats_cache: dict[tuple[str, str], dict[str, Any]] = {}
    _ov_stats_cache: dict[str, dict[str, Any]] = {}

    def _get_grp_stats(arm: str, gk: str) -> dict[str, Any]:
        ck = (arm, gk)
        if ck not in _grp_stats_cache:
            _grp_stats_cache[ck] = _compact_mc_stats(group_arrays[arm][gk], is_4st=gk.startswith("mc_4st"))
        return _grp_stats_cache[ck]

    def _get_ds_stats(arm: str, dk: str) -> dict[str, Any]:
        ck = (arm, dk)
        if ck not in _ds_stats_cache:
            _ds_stats_cache[ck] = _compact_mc_stats(ds_arrays[arm][dk], is_4st=("_4st_" in dk))
        return _ds_stats_cache[ck]

    def _get_ov_stats(arm: str) -> dict[str, Any]:
        if arm not in _ov_stats_cache:
            _ov_stats_cache[arm] = _summarize_overlay_recs(ov_recs_by_arm[arm])
        return _ov_stats_cache[arm]

    def _compare_pair_full(ta: str, ra: str, include_datasets: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {"test_arm": ta, "ref_arm": ra, "groups": {}}
        common_g = [k for k in group_arrays.get(ta, {}) if k in group_arrays.get(ra, {})]
        for gk in common_g:
            cmp_g = compare_event_by_event(group_arrays[ta][gk], group_arrays[ra][gk])
            st_t = _get_grp_stats(ta, gk)
            st_r = _get_grp_stats(ra, gk)
            out["groups"][gk] = {
                "comparison": cmp_g,
                "test_stats": {
                    k: st_t[k]
                    for k in (
                        "n_events", "n_tracks", "n_fid_truth", "n_fid_matched", "n_unique_matched",
                        "fid_eff_pct", "fid_eff_lo_pct", "fid_eff_hi_pct",
                        "fake_rate_pct", "secondary_rate_pct", "dup_rate_pct",
                        "median_chi2_ndof", "rel_p_global", "rel_p_rms_stats",
                        "left_tail_lt0p5_pct", "right_tail_gt2p0_pct",
                        "qmis_k", "qmis_n", "qmis_pct", "qmis_lo_pct", "qmis_hi_pct",
                        "qmis_ge1TeV_k", "qmis_ge1TeV_n", "qmis_ge1TeV_pct", "qmis_ge1TeV_lo_pct", "qmis_ge1TeV_hi_pct",
                        "dtx_global", "dty_global", "ift_match_frac_pct", "n_valid_poca_vertices",
                    )
                    if k in st_t
                },
                "ref_stats": {
                    k: st_r[k]
                    for k in (
                        "n_events", "n_tracks", "n_fid_truth", "n_fid_matched", "n_unique_matched",
                        "fid_eff_pct", "fid_eff_lo_pct", "fid_eff_hi_pct",
                        "fake_rate_pct", "secondary_rate_pct", "dup_rate_pct",
                        "median_chi2_ndof", "rel_p_global", "rel_p_rms_stats",
                        "left_tail_lt0p5_pct", "right_tail_gt2p0_pct",
                        "qmis_k", "qmis_n", "qmis_pct", "qmis_lo_pct", "qmis_hi_pct",
                        "qmis_ge1TeV_k", "qmis_ge1TeV_n", "qmis_ge1TeV_pct", "qmis_ge1TeV_lo_pct", "qmis_ge1TeV_hi_pct",
                        "dtx_global", "dty_global", "ift_match_frac_pct", "n_valid_poca_vertices",
                    )
                    if k in st_r
                },
            }

        if ov_recs_by_arm.get(ta) and ov_recs_by_arm.get(ra):
            out["groups"]["overlay"] = {
                "comparison": compare_overlay_arms(ov_recs_by_arm[ta], ov_recs_by_arm[ra]),
                "test_stats": _get_ov_stats(ta),
                "ref_stats": _get_ov_stats(ra),
            }

        rd_t = rd_recs_by_arm.get(ta, [])
        rd_r = rd_recs_by_arm.get(ra, [])
        common_rd_tags = sorted({r["meta"]["shard_tag"] for r in rd_t} & {r["meta"]["shard_tag"] for r in rd_r})
        if common_rd_tags:
            rd_t_c = [r for r in rd_t if r["meta"]["shard_tag"] in common_rd_tags]
            rd_r_c = [r for r in rd_r if r["meta"]["shard_tag"] in common_rd_tags]
            out["groups"]["real_data_common"] = {
                "shard_tags": common_rd_tags,
                "comparison": compare_real_data_arms(rd_t_c, rd_r_c),
                "test_tracks": {
                    r["meta"]["shard_tag"]: {
                        "n_events": r["meta"].get("n_events"),
                        "n_tracks_fwd": r["meta"].get("n_tracks_fwd"),
                        "n_tracks_merge": r["meta"].get("n_tracks_merge"),
                    }
                    for r in rd_t_c
                },
                "ref_tracks": {
                    r["meta"]["shard_tag"]: {
                        "n_events": r["meta"].get("n_events"),
                        "n_tracks_fwd": r["meta"].get("n_tracks_fwd"),
                        "n_tracks_merge": r["meta"].get("n_tracks_merge"),
                    }
                    for r in rd_r_c
                },
            }
            rd04_t = [r for r in rd_t_c if "fasernu05" not in r["meta"]["shard_tag"]]
            rd04_r = [r for r in rd_r_c if "fasernu05" not in r["meta"]["shard_tag"]]
            if rd04_t and rd04_r:
                by_t = {r["meta"]["shard_tag"]: r for r in rd04_t}
                by_r = {r["meta"]["shard_tag"]: r for r in rd04_r}
                out["groups"]["real_data_fasernu04"] = {
                    "comparison": compare_real_data_arms(rd04_t, rd04_r),
                    "fwd_only": _compare_rd_prefix(sorted(by_t), by_t, by_r, "fwd_", True),
                }
            rd05_t = [r for r in rd_t_c if "fasernu05" in r["meta"]["shard_tag"]]
            rd05_r = [r for r in rd_r_c if "fasernu05" in r["meta"]["shard_tag"]]
            if rd05_t and rd05_r:
                out["groups"]["real_data_fasernu05"] = {
                    "comparison": compare_real_data_arms(rd05_t, rd05_r),
                }

        if include_datasets:
            out["by_dataset"] = {}
            common_ds = sorted(set(ds_arrays.get(ta, {})) & set(ds_arrays.get(ra, {})))
            for dk in common_ds:
                c = compare_event_by_event(ds_arrays[ta][dk], ds_arrays[ra][dk])
                st_t = _get_ds_stats(ta, dk)
                st_r = _get_ds_stats(ra, dk)
                out["by_dataset"][dk] = {
                    "n_events": st_t["n_events"],
                    "test_n_tracks": st_t["n_tracks"],
                    "ref_n_tracks": st_r["n_tracks"],
                    "test_fid_eff_pct": st_t["fid_eff_pct"],
                    "ref_fid_eff_pct": st_r["fid_eff_pct"],
                    "test_sigma_G": st_t["rel_p_global"]["gauss_sigma"],
                    "ref_sigma_G": st_r["rel_p_global"]["gauss_sigma"],
                    "test_iqr68": st_t["rel_p_global"]["iqr68"],
                    "ref_iqr68": st_r["rel_p_global"]["iqr68"],
                    "test_left_tail_pct": st_t["left_tail_lt0p5_pct"],
                    "ref_left_tail_pct": st_r["left_tail_lt0p5_pct"],
                    "test_right_tail_pct": st_t["right_tail_gt2p0_pct"],
                    "ref_right_tail_pct": st_r["right_tail_gt2p0_pct"],
                    "test_qmis_pct": st_t["qmis_pct"],
                    "ref_qmis_pct": st_r["qmis_pct"],
                    "test_qmis_k_n": [st_t["qmis_k"], st_t["qmis_n"]],
                    "ref_qmis_k_n": [st_r["qmis_k"], st_r["qmis_n"]],
                    "n_common_matched": c["n_common_matched"],
                    "n_gained": c["n_gained"],
                    "n_lost": c["n_lost"],
                    "net_delta": c["net_delta"],
                    "common_max_abs_rel_dp": c.get("common_max_abs_rel_dp"),
                    "qmis_mcnemar": c.get("qmis_mcnemar"),
                    "fid_eff_mcnemar": c.get("fid_eff_mcnemar"),
                    "zero_drift_pass": c["zero_drift_pass"],
                }
        return out

    # Arm-level 4-st & 3-st summaries for plotting R9
    arm_4st_summary: dict[str, Any] = {}
    for arm in ("B0", "B0_prereq", "B1", "B1_ift", "B4", "B5", "B6", "B7", "B8"):
        entry: dict[str, Any] = {}
        for gk in ("mc_4st_muons", "mc_4st_muons_bwd", "mc_4st_muons_merge", "mc_3st_muons", "mc_3st_dark_photon"):
            if gk in group_arrays.get(arm, {}):
                entry[gk] = _get_grp_stats(arm, gk)
        if ov_recs_by_arm.get(arm):
            entry["overlay"] = _get_ov_stats(arm)
        rd_015849 = [r for r in rd_recs_by_arm.get(arm, []) if r["meta"]["shard_tag"] == "p5_data_015849_4st"]
        if rd_015849:
            m = rd_015849[0]["meta"]
            entry["data_015849_4st"] = {
                "n_events": m.get("n_events"),
                "n_tracks_fwd": m.get("n_tracks_fwd"),
                "n_tracks_merge": m.get("n_tracks_merge"),
            }
        arm_4st_summary[arm] = entry

    r9 = {
        "arm_summaries": arm_4st_summary,
        "comparisons": {
            "B0_prereq_vs_B0": _compare_pair_full("B0_prereq", "B0", include_datasets=False),
            "B4_vs_B0_prereq": _compare_pair_full("B4", "B0_prereq", include_datasets=False),
            "B5_vs_B4": _compare_pair_full("B5", "B4", include_datasets=True),
            "B5_vs_B1_ift": _compare_pair_full("B5", "B1_ift", include_datasets=True),
            "B5_vs_B1": _compare_pair_full("B5", "B1", include_datasets=False),
            "B1_ift_vs_B1": _compare_pair_full("B1_ift", "B1", include_datasets=False),
            "B7_vs_B1_ift": _compare_pair_full("B7", "B1_ift", include_datasets=True),
        },
    }

    r10 = {
        "comparisons": {
            "B6_vs_B0_prereq": _compare_pair_full("B6", "B0_prereq", include_datasets=True),
            "B6_vs_B0": _compare_pair_full("B6", "B0", include_datasets=False),
            "B7_vs_B5": _compare_pair_full("B7", "B5", include_datasets=True),
            "B7_vs_B6": _compare_pair_full("B7", "B6", include_datasets=True),
            "B8_vs_B7": _compare_pair_full("B8", "B7", include_datasets=True),
            "B4_vs_B0_prereq": _compare_pair_full("B4", "B0_prereq", include_datasets=False),
            "B5_vs_B4": _compare_pair_full("B5", "B4", include_datasets=False),
        },
    }
    b4_4st_detail = _compute_b4_vs_b0prereq_4st_detail(group_arrays)
    b1_ift_audit = _audit_b1_ift_frame_and_b1_agreement(b1ift_recs, group_arrays)

    return r9, r10, b4_4st_detail, b1_ift_audit


def _compute_b4_vs_b0prereq_4st_detail(
    group_arrays: dict[str, dict[str, dict[str, np.ndarray]]],
) -> dict[str, Any]:
    """Compute full 4-station direction tail stats (`>1%`, `>10%`, charge improved/degraded,
    and exact `st0 == 0` counts across `fwd`/`bwd`/`merge` for independent review §2)."""
    out: dict[str, Any] = {}
    if "B4" not in group_arrays or "B0_prereq" not in group_arrays:
        return out
    for dname, gk in (
        ("fwd", "mc_4st_muons"),
        ("bwd", "mc_4st_muons_bwd"),
        ("merge", "mc_4st_muons_merge"),
    ):
        at = group_arrays["B4"].get(gk)
        ar = group_arrays["B0_prereq"].get(gk)
        if not at or not ar:
            continue
        cmp_d = compare_event_by_event(at, ar)
        kt, it = _dedup_matched_indices(at)
        kr, ir = _dedup_matched_indices(ar)
        common, ct, cr = np.intersect1d(kt, kr, assume_unique=True, return_indices=True)
        ti = it[ct]
        ri = ir[cr]
        st0_r = ar["trk_st0"][ri]
        st0_t = at["trk_st0"][ti]
        m_st0_zero = (st0_r == 0) & (st0_t == 0)
        p_t = at["trk_p0"][ti]
        p_r = ar["trk_p0"][ri]
        dp_st0 = (
            np.abs(p_t[m_st0_zero] - p_r[m_st0_zero]) / np.maximum(np.abs(p_r[m_st0_zero]), 1e-9)
            if np.any(m_st0_zero)
            else np.empty(0, dtype=np.float64)
        )
        n_changed_st0 = int(np.sum(p_t[m_st0_zero] != p_r[m_st0_zero])) if np.any(m_st0_zero) else 0
        # Also count fiducial subset among st0==0
        fid_mask_r = (ar["truth_fid"] == 1) & (ar["truth_p"] > 0) & (np.abs(ar["truth_q"]) > 0)
        fid_idx_r = np.nonzero(fid_mask_r)[0]
        if fid_idx_r.size > 0 and np.any(m_st0_zero):
            from aggregate_and_plot import _make_truth_keys
            fid_keys_r = np.unique(_make_truth_keys(ar, fid_idx_r))
            n_fid_st0_zero = int(np.sum(np.isin(common[m_st0_zero], fid_keys_r)))
        else:
            n_fid_st0_zero = 0

        qm = cmp_d.get("qmis_mcnemar") or {}
        out[dname] = {
            "group_key": gk,
            "n_common_matched": cmp_d["n_common_matched"],
            "n_gained": cmp_d["n_gained"],
            "n_lost": cmp_d["n_lost"],
            "median_rel_dp": cmp_d.get("common_median_abs_rel_dp"),
            "p95_rel_dp": cmp_d.get("p95_rel_dp"),
            "max_rel_dp": cmp_d.get("common_max_abs_rel_dp"),
            "n_rel_dp_gt_1pct": cmp_d.get("n_rel_dp_gt_1pct"),
            "n_rel_dp_gt_10pct": cmp_d.get("n_rel_dp_gt_10pct"),
            "n_charge_flips": cmp_d.get("n_charge_flips"),
            "charge_improved": qm.get("improved", 0),
            "charge_degraded": qm.get("degraded", 0),
            "st0_eq_0": {
                "n_common_st0_eq_0": int(np.sum(m_st0_zero)),
                "n_fid_st0_eq_0": n_fid_st0_zero,
                "n_p0_changed": n_changed_st0,
                "max_abs_rel_dp": float(np.max(dp_st0)) if dp_st0.size > 0 else 0.0,
            },
        }
    return out


def _audit_b1_ift_frame_and_b1_agreement(
    b1ift_recs: list[dict[str, Any]],
    group_arrays: dict[str, dict[str, dict[str, np.ndarray]]],
) -> dict[str, Any]:
    """Audit P1-3 frame sanity across all `B1_ift` shards and exact common `fwd`/`bwd`
    coordinate & momentum agreement between `B1_ift` and `B1`."""
    shard_checks: list[dict[str, Any]] = []
    all_frame_ok = True
    frame_failures: list[str] = []

    for rec in b1ift_recs:
        meta = rec["meta"]
        tag = str(meta.get("shard_tag", ""))
        fs_map = _compute_npz_frame_sanity(rec["npz_path"], meta)
        shard_entry: dict[str, Any] = {
            "shard_tag": tag,
            "mode": meta.get("mode"),
            "ntup_readout_mode": meta.get("ntup_readout_mode"),
            "ntup_readout_acts_rotation": meta.get("ntup_readout_acts_rotation"),
            "directions": fs_map,
        }
        for dname, fs in fs_map.items():
            n_trk = int(fs.get("n_tracks") or 0)
            if n_trk < 20:
                continue
            med_x0 = _f(fs.get("median_abs_x0_mm"))
            frac_r95 = _f(fs.get("frac_rmax_lt_95"))
            frac_sent_raw = fs.get("frac_all_extrap_sentinel")
            if not math.isfinite(med_x0) or med_x0 >= 200.0:
                all_frame_ok = False
                frame_failures.append(f"{tag}:{dname}:median_abs_x0_mm={med_x0}")
            if not math.isfinite(frac_r95) or frac_r95 <= 0.1:
                all_frame_ok = False
                frame_failures.append(f"{tag}:{dname}:frac_rmax_lt_95={frac_r95}")
            if frac_sent_raw is not None or int(fs.get("n_extrap_x_branches") or 0) > 0:
                frac_sent = _f(frac_sent_raw)
                if not math.isfinite(frac_sent) or frac_sent >= 0.25:
                    all_frame_ok = False
                    frame_failures.append(f"{tag}:{dname}:frac_all_extrap_sentinel={frac_sent}")
        shard_checks.append(shard_entry)

    b1_agreement: dict[str, Any] = {}
    all_b1_agree = True
    for dname, gk in (("fwd", "mc_4st_muons"), ("bwd", "mc_4st_muons_bwd")):
        at = group_arrays.get("B1_ift", {}).get(gk)
        ar = group_arrays.get("B1", {}).get(gk)
        if not at or not ar:
            all_b1_agree = False
            b1_agreement[dname] = {"present": False}
            continue
        c = compare_event_by_event(at, ar)
        dx = _f(c.get("max_abs_dx0_mm", c.get("common_max_abs_dx_mm")))
        dy = _f(c.get("max_abs_dy0_mm", c.get("common_max_abs_dy_mm")))
        dz = _f(c.get("max_abs_dz0_mm", c.get("common_max_abs_dz_mm")))
        dp = _f(c.get("common_max_abs_rel_dp"))
        n_c = int(c.get("n_common_matched") or 0)
        ok_d = (
            n_c > 0
            and math.isfinite(dx) and dx <= 1e-12
            and math.isfinite(dy) and dy <= 1e-12
            and math.isfinite(dz) and dz <= 1e-12
            and math.isfinite(dp) and dp <= 1e-12
        )
        if not ok_d:
            all_b1_agree = False
        b1_agreement[dname] = {
            "present": True,
            "n_common_matched": n_c,
            "n_gained": c.get("n_gained"),
            "n_lost": c.get("n_lost"),
            "max_abs_dx0_mm": dx,
            "max_abs_dy0_mm": dy,
            "max_abs_dz0_mm": dz,
            "max_abs_rel_dp": dp,
            "agree_1e12": ok_d,
        }

    return {
        "n_shards": len(shard_checks),
        "all_frame_sanity_pass": all_frame_ok,
        "frame_failures": frame_failures,
        "shards": shard_checks,
        "b1_ift_vs_b1_common_agreement": b1_agreement,
        "all_b1_common_agree_1e12": all_b1_agree,
    }


def _build_b4_vs_aligned_mat(
    core_b4_recs: list[dict[str, Any]],
    aligned_recs: list[dict[str, Any]],
    file_registry: dict[str, int],
) -> dict[str, Any]:
    """Compare `B4` vs `B0_prereq_aligned_mat` across all 4-st MC (4,000 evts: fwd/bwd/merge)
    and Run 015849 4-st real data (500 evts: fwd/merge) under strict zero-drift."""
    b4_mu4 = [r for r in core_b4_recs if r["meta"]["mode"] == "mc_4st" and r["meta"]["group"] in ("P1", "P2")]
    am_mu4 = [r for r in aligned_recs if r["meta"]["mode"] == "mc_4st" and r["meta"]["group"] in ("P1", "P2")]
    b4_rd = [r for r in core_b4_recs if r["meta"]["shard_tag"] == "p5_data_015849_4st"]
    am_rd = [r for r in aligned_recs if r["meta"]["shard_tag"] == "p5_data_015849_4st"]

    groups: dict[str, Any] = {}
    for gk, pref in (
        ("mc_4st_muons", "fwd_"),
        ("mc_4st_muons_bwd", "bwd_"),
        ("mc_4st_muons_merge", "merge_"),
    ):
        at = _concat_mc_group(b4_mu4, pref, file_registry=file_registry)
        ar = _concat_mc_group(am_mu4, pref, file_registry=file_registry)
        groups[gk] = compare_event_by_event(at, ar)

    rd_cmp = compare_real_data_arms(b4_rd, am_rd) if (b4_rd and am_rd) else {"zero_drift_pass": False}
    groups["real_data_fasernu04"] = rd_cmp

    all_ok = all(bool(g.get("zero_drift_pass", False)) for g in groups.values())
    return {
        "n_shards_aligned_mat": len(aligned_recs),
        "all_strict_zero_drift_pass": all_ok,
        "groups": groups,
    }


def evaluate_cross_suite_strict(result: dict[str, Any]) -> list[str]:
    """Fail-closed cross-suite gate verifier (exits non-zero under `--strict` on ANY failure)."""
    violations: list[str] = []

    # 1. All required suites must pass strict_gates with 0 violations
    suite_status = result.get("suite_gate_status") or {}
    required_suites = ["phase_f_v3_core", "phase_f_v3_mrd", "phase_f_v3_b1ift"]
    if "b4_vs_b0_prereq_aligned_mat" in result and result["b4_vs_b0_prereq_aligned_mat"] is not None:
        required_suites.append("phase_f_v4_aligned_mat")
    for sname in required_suites:
        st = suite_status.get(sname)
        if not isinstance(st, dict):
            violations.append(f"missing_suite_summary:{sname}")
            continue
        sg = st.get("strict_gates")
        if not isinstance(sg, dict) or sg.get("passed") is not True or int(sg.get("n_violations", 1)) != 0:
            violations.append(
                f"suite_strict_gates_fail:{sname}(passed={sg.get('passed') if isinstance(sg, dict) else None},"
                f"n_violations={sg.get('n_violations') if isinstance(sg, dict) else None})"
            )

    # 2. R8 SHA provenance 100% exact match across all shards
    r8 = result.get("r8_provenance") or {}
    if (
        r8.get("all_100pct_verified") is not True
        or int(r8.get("total_mismatched", 1)) != 0
        or int(r8.get("total_unverified", 1)) != 0
    ):
        violations.append(
            f"r8_provenance_fail(matched={r8.get('total_matched')}/{r8.get('total_shards')},"
            f"mismatched={r8.get('total_mismatched')},unverified={r8.get('total_unverified')})"
        )

    # 3. B8_def vs B7 exact 0.0 default-OFF closure (incl. full NPZ array / rmax closure!)
    b8d = result.get("b8_def_vs_b7_zero_drift") or {}
    if b8d.get("all_12_shards_zero_drift_pass") is not True:
        violations.append("b8_def_vs_b7_shards_zero_drift_fail")
    if b8d.get("all_groups_zero_drift_pass") is not True:
        violations.append("b8_def_vs_b7_groups_zero_drift_fail")
    npz_cl = b8d.get("full_npz_field_closure")
    if not isinstance(npz_cl, dict) or npz_cl.get("all_exact_zero") is not True:
        violations.append(
            f"b8_def_vs_b7_full_npz_fail(n_diff={npz_cl.get('n_diff_elements') if isinstance(npz_cl, dict) else None},"
            f"rmax={npz_cl.get('rmax_diffs') if isinstance(npz_cl, dict) else None})"
        )

    # 4. B1_ift frame sanity AND B1_ift vs B1 common fwd/bwd coordinate agreement
    b1a = result.get("b1_ift_frame_and_b1_agreement")
    if not isinstance(b1a, dict):
        violations.append("missing_b1_ift_frame_and_b1_agreement")
    else:
        if b1a.get("all_frame_sanity_pass") is not True:
            violations.append(f"b1_ift_frame_sanity_fail:{b1a.get('frame_failures')}")
        if b1a.get("all_b1_common_agree_1e12") is not True:
            violations.append(f"b1_ift_vs_b1_agreement_fail:{b1a.get('b1_ift_vs_b1_common_agreement')}")

    # 5. Optional aligned_mat control: B4 vs B0_prereq_aligned_mat strict zero-drift!
    am = result.get("b4_vs_b0_prereq_aligned_mat")
    if am is not None:
        if not isinstance(am, dict):
            violations.append("invalid_b4_vs_b0_prereq_aligned_mat")
        else:
            grps = am.get("groups") or {}
            for gk in ("mc_4st_muons", "mc_4st_muons_bwd", "mc_4st_muons_merge"):
                g = grps.get(gk)
                if not isinstance(g, dict):
                    violations.append(f"aligned_mat_missing:{gk}")
                    continue
                poca = g.get("poca") or {}
                dx = _f(g.get("max_abs_dx0_mm", g.get("common_max_abs_dx_mm")))
                dp = _f(g.get("common_max_abs_rel_dp"))
                if (
                    g.get("zero_drift_pass") is not True
                    or int(g.get("n_common_matched") or 0) <= 0
                    or int(g.get("n_gained") or 0) != 0
                    or int(g.get("n_lost") or 0) != 0
                    or int(g.get("n_charge_flips") or 0) != 0
                    or int(g.get("n_extrap_mask_diffs", g.get("n_extrap_mask_mismatches")) or 0) != 0
                    or int(poca.get("n_lost") or 0) != 0
                    or int(poca.get("n_gained") or 0) != 0
                    or not math.isfinite(dp) or dp > 1e-6
                    or not math.isfinite(dx) or dx > 1e-6
                ):
                    violations.append(
                        f"aligned_mat_zero_drift_fail:{gk}(gained={g.get('n_gained')},"
                        f"lost={g.get('n_lost')},qflips={g.get('n_charge_flips')},"
                        f"max_dp={dp},max_dx={dx},zdp={g.get('zero_drift_pass')})"
                    )
            rd = grps.get("real_data_fasernu04")
            if not isinstance(rd, dict) or rd.get("zero_drift_pass") is not True:
                violations.append(f"aligned_mat_zero_drift_fail:real_data_fasernu04")
            else:
                for tag_rd, blk in (("fwd", rd), ("merge", rd.get("merge"))):
                    if not isinstance(blk, dict):
                        violations.append(f"aligned_mat_rd_missing:{tag_rd}")
                        continue
                    dx_r = _f(blk.get("max_abs_dpos_mm", blk.get("max_abs_dx0_mm")))
                    dp_r = _f(blk.get("max_abs_rel_dp"))
                    if (
                        blk.get("zero_drift_pass") is not True
                        or int(blk.get("n_events_only_test") or 0) != 0
                        or int(blk.get("n_events_only_ref") or 0) != 0
                        or int(blk.get("n_charge_flips") or 0) != 0
                        or int(blk.get("n_extrap_mask_diffs") or 0) != 0
                        or not math.isfinite(dp_r) or dp_r > 1e-6
                        or not math.isfinite(dx_r) or dx_r > 1e-6
                    ):
                        violations.append(
                            f"aligned_mat_rd_fail:{tag_rd}(max_dp={dp_r},max_dx={dx_r},"
                            f"qflips={blk.get('n_charge_flips')},ex_diffs={blk.get('n_extrap_mask_diffs')})"
                        )

    return violations


def _fmt_p(p: float | None) -> str:
    if p is None or not math.isfinite(p):
        return "n/a"
    if p < 1e-4:
        return f"{p:.1e}"
    return f"{p:.4f}"


def _plot_mrd_decomposition(
    b8def_vs_b7: dict[str, Any],
    mrd_decomp: dict[str, Any],
    plots_dir: Path,
) -> tuple[Path, Path]:
    """Generate `fig_v3_mrd_decomposition.{png,pdf}`."""
    arms = ["B7", "B8_def", "B8_tan", "B8_tancov", "B8_smooth", "B8"]
    xlabels = [
        "B7\n(MR A+B)",
        "B8_def\n(MR D OFF)",
        "B8_tan\n(+LocTan)",
        "B8_tancov\n(+Tan+Cov)",
        "B8_smooth\n(+IsoSmooth)",
        "B8\n(All 3 ON)",
    ]
    colors = ["#2ca02c", "#17becf", "#ff7f0e", "#d62728", "#9467bd", "#8c564b"]
    idx = np.arange(len(arms))

    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(14.6, 9.6))
    by_arm = mrd_decomp["by_arm"]
    pw = mrd_decomp["pairwise"]

    # Panel A: Momentum resolution sigma_G across P3 Dark Photons, P1+P2 3-st Muons, P1+P2 4-st Merge
    w = 0.25
    grp_specs = (
        ("mc_3st_dark_photon", "Dark Photons (P3, N=2,000)", "#d62728", -w),
        ("mc_3st_muons", "3-st Muons (P1+P2, N=1,000)", "#1f77b4", 0.0),
        ("mc_4st_muons_merge", "4-st Muons Merge (P1+P2, N=1,000)", "#2ca02c", +w),
    )
    max_sig = 0.0
    for gk, lbl, col, dx in grp_specs:
        ys = [_f(by_arm[a][gk]["rel_p_global"]["gauss_sigma"]) for a in arms]
        es = [_f(by_arm[a][gk]["rel_p_global"]["gauss_sigma_err"]) for a in arms]
        bars = ax1.bar(idx + dx, ys, yerr=es, width=w, capsize=2.2, color=col, alpha=0.88, edgecolor="black", linewidth=0.5, label=lbl)
        for r, yv, ev in zip(bars, ys, es):
            if math.isfinite(yv):
                top = yv + (ev if math.isfinite(ev) else 0.0)
                max_sig = max(max_sig, top)
                ax1.text(r.get_x() + r.get_width() / 2, top + 0.006, f"{yv:.3f}", ha="center", va="bottom", fontsize=6.6, rotation=90)
    ax1.set_xticks(idx)
    ax1.set_xticklabels(xlabels, fontsize=8.3, fontweight="bold")
    ax1.set_ylabel(r"Core Gaussian $\sigma((p_{\mathrm{reco}} - p_{\mathrm{true}})/p_{\mathrm{true}})$", fontsize=9.5)
    ax1.set_title("(a) Momentum Resolution Decomposition (FASER Frame, Purity >= 0.70)", fontsize=10.5, fontweight="bold")
    ax1.set_ylim(0, max_sig * 1.40)
    ax1.grid(True, axis="y", alpha=0.3)
    ax1.legend(fontsize=8.2, loc="upper left")

    # Zero-drift callout box for B8_def == B7
    zd_all = b8def_vs_b7["all_12_shards_zero_drift_pass"]
    dp_zd = b8def_vs_b7["by_group"]["mc_all_fwd"]["comparison"]
    ov_zd = b8def_vs_b7["by_group"]["overlay"]["comparison"]
    box_txt = (
        f"B8_def vs B7 Zero-Drift Gate: {'PASS (12/12 shards)' if zd_all else 'FAIL'}\n"
        f"MC fwd common={dp_zd['n_common_matched']:,}, gained={dp_zd['n_gained']}, lost={dp_zd['n_lost']}\n"
        f"max |dp/p| = {dp_zd.get('common_max_abs_rel_dp', math.nan):.1e}, "
        f"overlay diff = {ov_zd['improved']}/{ov_zd['degraded']}"
    )
    ax1.text(
        0.985, 0.96, box_txt, transform=ax1.transAxes, ha="right", va="top", fontsize=7.6,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#eef9ee" if zd_all else "#fdecec", edgecolor="#2ca02c" if zd_all else "#d62728", linewidth=1.0),
    )

    # Panel B: Charge Mis-ID (P3 Dark Photons All p & >= 1 TeV + Pooled MC fwd) with McNemar p vs B8_def
    w2 = 0.25
    q_specs = (
        ("mc_3st_dark_photon", "qmis", "Dark Photons All p", "#d62728", -w2),
        ("mc_3st_dark_photon", "qmis_ge1TeV", r"Dark Photons $p_{\mathrm{true}}\geq 1$ TeV", "#ff9896", 0.0),
        ("mc_all_fwd", "qmis", "All MC fwd Pooled (N=4,000)", "#1f77b4", +w2),
    )
    max_q = 0.0
    for gk, qpref, lbl, col, dx in q_specs:
        ys = [_f(by_arm[a][gk][f"{qpref}_pct"]) for a in arms]
        lo = [max(0.0, _f(by_arm[a][gk][f"{qpref}_pct"]) - _f(by_arm[a][gk][f"{qpref}_lo_pct"])) for a in arms]
        hi = [max(0.0, _f(by_arm[a][gk][f"{qpref}_hi_pct"]) - _f(by_arm[a][gk][f"{qpref}_pct"])) for a in arms]
        bars = ax2.bar(idx + dx, ys, yerr=[lo, hi], width=w2, capsize=2.2, color=col, alpha=0.88, edgecolor="black", linewidth=0.5, label=lbl)
        for i_a, (r, yv, hv) in enumerate(zip(bars, ys, hi)):
            if math.isfinite(yv):
                top = yv + (hv if math.isfinite(hv) else 0.0)
                max_q = max(max_q, top)
                ax2.text(r.get_x() + r.get_width() / 2, top + 0.35, f"{yv:.1f}%", ha="center", va="bottom", fontsize=6.6, rotation=90)
    # Annotate exact McNemar p-values on Dark Photons All p vs B8_def
    mc_lines = []
    for a in ("B8_tan", "B8_tancov", "B8_smooth", "B8"):
        qm = pw[f"{a}_vs_B8_def"]["mc_3st_dark_photon"].get("qmis_mcnemar", {})
        mc_lines.append(
            f"{a} vs B8_def: +{qm.get('improved',0)}/-{qm.get('degraded',0)} (p={_fmt_p(qm.get('p_value'))})"
        )
    ax2.text(
        0.015, 0.97, "DP Charge Mis-ID McNemar vs B8_def:\n" + "\n".join(mc_lines),
        transform=ax2.transAxes, ha="left", va="top", fontsize=7.4,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#f8f9fa", edgecolor="#888888", linewidth=0.8),
    )
    ax2.set_xticks(idx)
    ax2.set_xticklabels(xlabels, fontsize=8.3, fontweight="bold")
    ax2.set_ylabel("Charge Mis-ID Rate [%] (Wilson 95% CI)", fontsize=9.5)
    ax2.set_title("(b) Charge Mis-ID Rate & Exact Paired McNemar Tests", fontsize=10.5, fontweight="bold")
    ax2.set_ylim(0, max(max_q * 1.42, 18.0))
    ax2.grid(True, axis="y", alpha=0.3)
    ax2.legend(fontsize=8.0, loc="upper right")

    # Panel C: 2-Track Overlay c2R Efficiency (Global & 16 mm Crater) across the 6 arms
    w3 = 0.34
    ov_g = [_f(by_arm[a]["overlay"]["global_c2r"]["eff_pct"]) for a in arms]
    ov_g_lo = [max(0.0, ov_g[i] - _f(by_arm[a]["overlay"]["global_c2r"]["eff_lo_pct"])) for i, a in enumerate(arms)]
    ov_g_hi = [max(0.0, _f(by_arm[a]["overlay"]["global_c2r"]["eff_hi_pct"]) - ov_g[i]) for i, a in enumerate(arms)]
    ov_c = [_f(by_arm[a]["overlay"]["crater_12p5_18p5"]["eff_pct"]) for a in arms]
    ov_c_lo = [max(0.0, ov_c[i] - _f(by_arm[a]["overlay"]["crater_12p5_18p5"]["eff_lo_pct"])) for i, a in enumerate(arms)]
    ov_c_hi = [max(0.0, _f(by_arm[a]["overlay"]["crater_12p5_18p5"]["eff_hi_pct"]) - ov_c[i]) for i, a in enumerate(arms)]

    b_g = ax3.bar(idx - w3 / 2, ov_g, yerr=[ov_g_lo, ov_g_hi], width=w3, capsize=2.5, color="#1f77b4", edgecolor="black", linewidth=0.5, label="Global c2R (N=110,875)")
    b_c = ax3.bar(idx + w3 / 2, ov_c, yerr=[ov_c_lo, ov_c_hi], width=w3, capsize=2.5, color="#d62728", edgecolor="black", linewidth=0.5, label=r"16 mm Crater $|\Delta Y_0|\in[12.5,18.5]$ mm")
    for r, yv, hv in zip(b_g, ov_g, ov_g_hi):
        if math.isfinite(yv):
            ax3.text(r.get_x() + r.get_width() / 2 - 0.03, yv + hv + 1.0, f"{yv:.1f}%", ha="center", va="bottom", fontsize=7.0, fontweight="bold")
    for r, yv, hv in zip(b_c, ov_c, ov_c_hi):
        if math.isfinite(yv):
            ax3.text(r.get_x() + r.get_width() / 2 + 0.03, yv + hv + 3.6, f"{yv:.1f}%", ha="center", va="bottom", fontsize=7.0, color="#b01c1c")
    ax3.set_xticks(idx)
    ax3.set_xticklabels(xlabels, fontsize=8.3, fontweight="bold")
    ax3.set_ylabel("Two-Track c2R Efficiency [%] (Wilson 95% CI)", fontsize=9.5)
    ax3.set_title("(c) 2-Track Diagonal Overlay Performance (4 Shards, N=110,875)", fontsize=10.5, fontweight="bold")
    ax3.set_ylim(0, 114)
    ax3.grid(True, axis="y", alpha=0.3)
    ax3.legend(fontsize=8.2, loc="lower right")

    # Panel D: Paired Track Churn & Matched |dp/p| Median/p95 vs B8_def (All MC fwd pooled, N=4,000)
    cmp_arms = ["B7", "B8_tan", "B8_tancov", "B8_smooth", "B8"]
    cmp_x = np.arange(len(cmp_arms))
    gained = []
    lost = []
    p95_dp = []
    med_dp = []
    for a in cmp_arms:
        if a == "B7":
            c = pw["B8_def_vs_B7"]["mc_all_fwd"]
            # B7 vs B8_def swaps gained/lost (both 0 anyway)
            gained.append(c["n_lost"])
            lost.append(-c["n_gained"])
        else:
            c = pw[f"{a}_vs_B8_def"]["mc_all_fwd"]
            gained.append(c["n_gained"])
            lost.append(-c["n_lost"])
        p95_dp.append(_f(c.get("common_p95_abs_rel_dp")) * 100.0)
        med_dp.append(_f(c.get("common_median_abs_rel_dp")) * 100.0)

    ax4.bar(cmp_x - 0.16, gained, width=0.30, color="#2ca02c", alpha=0.88, edgecolor="black", linewidth=0.5, label="Matched Tracks Gained (+)")
    ax4.bar(cmp_x - 0.16, lost, width=0.30, color="#d62728", alpha=0.75, edgecolor="black", linewidth=0.5, label="Matched Tracks Lost (-)")
    ax4.axhline(0, color="black", linewidth=0.8)
    for x_i, g_v, l_v in zip(cmp_x - 0.16, gained, lost):
        ax4.text(x_i, g_v + max(max(gained, default=1) * 0.04, 0.4), f"+{g_v}", ha="center", va="bottom", fontsize=7.5, color="#1a6b1a", fontweight="bold")
        ax4.text(x_i, l_v - max(max(gained, default=1) * 0.04, 0.4), f"{l_v}", ha="center", va="top", fontsize=7.5, color="#a01515", fontweight="bold")

    ax4_r = ax4.twinx()
    ax4_r.plot(cmp_x + 0.16, p95_dp, marker="s", color="#1f77b4", linewidth=1.6, markersize=6, label="95th pct |dp/p| vs B8_def [%]")
    ax4_r.plot(cmp_x + 0.16, med_dp, marker="o", color="#ff7f0e", linewidth=1.4, linestyle="--", markersize=5.5, label="Median |dp/p| vs B8_def [%]")
    for x_i, p_v in zip(cmp_x + 0.16, p95_dp):
        if math.isfinite(p_v):
            ax4_r.text(x_i, p_v + max(max(p95_dp, default=1.0) * 0.04, 0.15), f"{p_v:.2f}%", ha="center", va="bottom", fontsize=7.3, color="#1f77b4")

    ax4.set_xticks(cmp_x)
    ax4.set_xticklabels(["B7\n(vs B8_def)", "B8_tan\n(+LocTan)", "B8_tancov\n(+Tan+Cov)", "B8_smooth\n(+IsoSmooth)", "B8\n(All 3 ON)"], fontsize=8.3, fontweight="bold")
    ax4.set_ylabel("Matched Tracks vs B8_def (+Gained / -Lost)", fontsize=9.2)
    ax4_r.set_ylabel("Matched-Track |dp/p| vs B8_def [%]", fontsize=9.2, color="#1f77b4")
    ax4.set_title("(d) Paired Track Churn & Kinematics Shift vs B8_def (MC fwd, N=4,000)", fontsize=10.5, fontweight="bold")
    y_abs_max = max([abs(v) for v in gained + lost] + [5])
    ax4.set_ylim(-y_abs_max * 1.45, y_abs_max * 1.45)
    ax4_r.set_ylim(0, max([v for v in p95_dp if math.isfinite(v)] + [1.0]) * 1.32)
    ax4.grid(True, axis="y", alpha=0.3)
    h1, l1 = ax4.get_legend_handles_labels()
    h2, l2 = ax4_r.get_legend_handles_labels()
    ax4.legend(h1 + h2, l1 + l2, fontsize=7.4, loc="upper left", ncol=2)

    fig.suptitle(
        "Phase F-v3 Single-Factor MR D Decomposition (12 High-Power Shards: 4,000 MC + 110,875 Overlay Events/Arm, FASER Frame)",
        fontsize=12.0, fontweight="bold", y=0.992,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.962])

    png_path = plots_dir / "fig_v3_mrd_decomposition.png"
    pdf_path = plots_dir / "fig_v3_mrd_decomposition.pdf"
    fig.savefig(png_path, dpi=180, bbox_inches="tight")
    fig.savefig(pdf_path, bbox_inches="tight")
    plt.close(fig)
    return png_path, pdf_path


def _plot_r9_4st_and_b5_controls(
    r9: dict[str, Any],
    plots_dir: Path,
) -> tuple[Path, Path]:
    """Generate `fig_v3_r9_4st_and_b5_controls.{png,pdf}`."""
    arms = ["B4", "B5", "B1", "B1_ift", "B7"]
    xlabels = [
        "B4\n(MR A OFF)",
        "B5\n(MR A ON)",
        "B1\n(!529 ON)",
        "B1_ift\n(!529+B0 ON)",
        "B7\n(MR A+B ON)",
    ]
    arm_s = r9["arm_summaries"]
    cmps = r9["comparisons"]
    idx = np.arange(len(arms))

    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(14.6, 9.6))

    # Panel A: 4-Station MC Muons (N=4,000/arm): fwd, bwd, merge Core Gaussian sigma_G
    w = 0.25
    dirs = (
        ("mc_4st_muons", "4-st Forward (fwd)", "#1f77b4", -w),
        ("mc_4st_muons_bwd", "4-st Backward (bwd)", "#ff7f0e", 0.0),
        ("mc_4st_muons_merge", "4-st Native Merge (merge)", "#2ca02c", +w),
    )
    max_s = 0.0
    for gk, lbl, col, dx in dirs:
        ys = []
        es = []
        for a in arms:
            g = arm_s.get(a, {}).get(gk)
            ys.append(_f(g["rel_p_global"]["gauss_sigma"]) if g else math.nan)
            es.append(_f(g["rel_p_global"]["gauss_sigma_err"]) if g else math.nan)
        bars = ax1.bar(idx + dx, [y if math.isfinite(y) else 0.0 for y in ys], yerr=[e if math.isfinite(e) else 0.0 for e in es],
                       width=w, capsize=2.2, color=col, alpha=0.88, edgecolor="black", linewidth=0.5, label=lbl)
        for i_a, (r, yv, ev) in enumerate(zip(bars, ys, es)):
            if math.isfinite(yv):
                top = yv + (ev if math.isfinite(ev) else 0.0)
                max_s = max(max_s, top)
                ax1.text(r.get_x() + r.get_width() / 2, top + 0.004, f"{yv:.3f}", ha="center", va="bottom", fontsize=7.0, rotation=90)
            elif gk == "mc_4st_muons_merge" and arms[i_a] == "B1":
                ax1.text(r.get_x() + r.get_width() / 2, 0.012, "No native\nmerge", ha="center", va="bottom", fontsize=6.6, color="#b01c1c", fontweight="bold")
    ax1.set_xticks(idx)
    ax1.set_xticklabels(xlabels, fontsize=8.5, fontweight="bold")
    ax1.set_ylabel(r"Core Gaussian $\sigma((p_{\mathrm{reco}} - p_{\mathrm{true}})/p_{\mathrm{true}})$", fontsize=9.5)
    ax1.set_title("(a) 4-Station MC Muons (100047/48/100116/17, N=4,000/arm): fwd / bwd / merge", fontsize=10.2, fontweight="bold")
    ax1.set_ylim(0, max_s * 1.32)
    ax1.grid(True, axis="y", alpha=0.3)
    ax1.legend(fontsize=8.2, loc="upper right")

    # Panel B: 4-Station Charge Mis-ID (fwd, bwd, merge) & Fiducial Efficiency annotations
    max_q4 = 0.0
    for gk, lbl, col, dx in dirs:
        ys, lo, hi = [], [], []
        for a in arms:
            g = arm_s.get(a, {}).get(gk)
            if g:
                y = _f(g["qmis_pct"])
                ys.append(y)
                lo.append(max(0.0, y - _f(g["qmis_lo_pct"])))
                hi.append(max(0.0, _f(g["qmis_hi_pct"]) - y))
            else:
                ys.append(math.nan)
                lo.append(0.0)
                hi.append(0.0)
        bars = ax2.bar(idx + dx, [y if math.isfinite(y) else 0.0 for y in ys], yerr=[lo, hi],
                       width=w, capsize=2.2, color=col, alpha=0.88, edgecolor="black", linewidth=0.5, label=lbl)
        for i_a, (r, yv, hv) in enumerate(zip(bars, ys, hi)):
            if math.isfinite(yv):
                top = yv + hv
                max_q4 = max(max_q4, top)
                ax2.text(r.get_x() + r.get_width() / 2, top + 0.12, f"{yv:.2f}%", ha="center", va="bottom", fontsize=7.0, rotation=90)
            elif gk == "mc_4st_muons_merge" and arms[i_a] == "B1":
                ax2.text(r.get_x() + r.get_width() / 2, 0.25, "N/A", ha="center", va="bottom", fontsize=7.0, color="#b01c1c", fontweight="bold")
    # Annotate Run 015849 4-st real data merge counts & 4-st merge fid eff
    rd_lines = []
    for a in arms:
        d49 = arm_s.get(a, {}).get("data_015849_4st", {})
        m_eff = _f((arm_s.get(a, {}).get("mc_4st_muons_merge") or {}).get("fid_eff_pct"))
        m_trk = d49.get("n_tracks_merge")
        eff_s = f"{m_eff:.2f}%" if math.isfinite(m_eff) else "N/A"
        trk_s = f"{m_trk}" if m_trk is not None else "N/A"
        rd_lines.append(f"{a:6s}: 4-st merge eff={eff_s}, Run015849 fwd/merge={d49.get('n_tracks_fwd')}/{trk_s}")
    ax2.text(
        0.015, 0.97, "\n".join(rd_lines), transform=ax2.transAxes, ha="left", va="top", fontsize=7.2, family="monospace",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#f8f9fa", edgecolor="#888888", linewidth=0.8),
    )
    ax2.set_xticks(idx)
    ax2.set_xticklabels(xlabels, fontsize=8.5, fontweight="bold")
    ax2.set_ylabel("Charge Mis-ID Rate [%] (Wilson 95% CI)", fontsize=9.5)
    ax2.set_title("(b) 4-Station Charge Mis-ID & Run 015849 4-st Merge Tracks (N=500)", fontsize=10.2, fontweight="bold")
    ax2.set_ylim(0, max(max_q4 * 1.55, 6.0))
    ax2.grid(True, axis="y", alpha=0.3)
    ax2.legend(fontsize=8.0, loc="upper right")

    # Panel C: 3-Station Controls (`B4`, `B5`, `B1`, `B7`): Muons (N=10,000), Dark Photons (N=8,000), Overlay Crater
    arms3 = ["B4", "B5", "B1", "B7"]
    x3 = np.arange(len(arms3))
    w3 = 0.25
    s_mu3 = [_f(arm_s[a]["mc_3st_muons"]["rel_p_global"]["gauss_sigma"]) for a in arms3]
    e_mu3 = [_f(arm_s[a]["mc_3st_muons"]["rel_p_global"]["gauss_sigma_err"]) for a in arms3]
    s_dp = [_f(arm_s[a]["mc_3st_dark_photon"]["rel_p_global"]["gauss_sigma"]) for a in arms3]
    e_dp = [_f(arm_s[a]["mc_3st_dark_photon"]["rel_p_global"]["gauss_sigma_err"]) for a in arms3]
    b_m3 = ax3.bar(x3 - w3 / 2, s_mu3, yerr=e_mu3, width=w3, capsize=2.5, color="#1f77b4", edgecolor="black", linewidth=0.5, label=r"3-st Muons $\sigma_G$ (N=10,000)")
    b_dp = ax3.bar(x3 + w3 / 2, s_dp, yerr=e_dp, width=w3, capsize=2.5, color="#d62728", edgecolor="black", linewidth=0.5, label=r"Dark Photons $\sigma_G$ (N=8,000)")
    for r, yv, ev in zip(b_m3, s_mu3, e_mu3):
        ax3.text(r.get_x() + r.get_width() / 2, yv + ev + 0.006, f"{yv:.3f}", ha="center", va="bottom", fontsize=7.5)
    for r, yv, ev in zip(b_dp, s_dp, e_dp):
        ax3.text(r.get_x() + r.get_width() / 2, yv + ev + 0.006, f"{yv:.3f}", ha="center", va="bottom", fontsize=7.5)

    ax3_r = ax3.twinx()
    crater = [_f(arm_s[a]["overlay"]["crater_12p5_18p5"]["eff_pct"]) for a in arms3]
    cr_lo = [max(0.0, crater[i] - _f(arm_s[a]["overlay"]["crater_12p5_18p5"]["eff_lo_pct"])) for i, a in enumerate(arms3)]
    cr_hi = [max(0.0, _f(arm_s[a]["overlay"]["crater_12p5_18p5"]["eff_hi_pct"]) - crater[i]) for i, a in enumerate(arms3)]
    ax3_r.errorbar(x3, crater, yerr=[cr_lo, cr_hi], marker="D", color="#2ca02c", linewidth=1.8, markersize=7, capsize=3.0, label="Overlay 16 mm Crater c2R [%]")
    for xi, cv, ch, arm_k in zip(x3, crater, cr_hi, arms3):
        if arm_k == "B1" and cv == 0.0:
            ax3_r.text(
                xi, 6.5, "0.0%\n(!529 broken)", ha="center", va="bottom",
                fontsize=7.6, color="#b01c1c", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.2", facecolor="#fff5f5", edgecolor="#d62728", linewidth=0.7),
            )
        else:
            ax3_r.text(xi, cv + ch + 2.2, f"{cv:.1f}%", ha="center", va="bottom", fontsize=8.0, color="#1a6b1a", fontweight="bold")

    ax3.set_xticks(x3)
    ax3.set_xticklabels(["B4\n(MR A OFF)", "B5\n(MR A ON)", "B1\n(!529 ON)", "B7\n(MR A+B ON)"], fontsize=8.8, fontweight="bold")
    ax3.set_ylabel(r"Core Gaussian $\sigma((p_{\mathrm{reco}} - p_{\mathrm{true}})/p_{\mathrm{true}})$", fontsize=9.5)
    ax3_r.set_ylabel("Overlay 16 mm Crater c2R Efficiency [%]", fontsize=9.5, color="#1a6b1a")
    ax3.set_title("(c) 3-Station Momentum Resolution & 16 mm Overlay Crater (B1_ift is 4-st Only)", fontsize=10.2, fontweight="bold")
    ax3.set_ylim(0, max(s_mu3 + s_dp) * 1.48)
    ax3_r.set_ylim(0, 128)
    ax3.grid(True, axis="y", alpha=0.3)
    h1, l1 = ax3.get_legend_handles_labels()
    h2, l2 = ax3_r.get_legend_handles_labels()
    ax3.legend(h1 + h2, l1 + l2, fontsize=7.8, loc="upper right", ncol=1)

    # Panel D: Paired Event-by-Event Track Churn (+Gained / -Lost) on 4-st Merge & 4-st fwd + Closure Box
    pair_specs = [
        ("B4_vs_B0_prereq", "B4 vs\nB0_prereq\n(Zero-Drift)"),
        ("B5_vs_B4", "B5 vs B4\n(MR A\nON vs OFF)"),
        ("B5_vs_B1_ift", "B5 vs\nB1_ift\n(Same IFT)"),
        ("B5_vs_B1", "B5 vs B1\n(B1 broken\nmerge)"),
        ("B7_vs_B1_ift", "B7 vs\nB1_ift\n(A+B vs !529)"),
    ]
    px = np.arange(len(pair_specs))
    w4 = 0.34
    max_g4, min_l4 = 0, 0
    for j, (gk, glbl, col) in enumerate((
        ("mc_4st_muons", "4-st Muons fwd (+gained / -lost)", "#1f77b4"),
        ("mc_4st_muons_merge", "4-st Muons merge (+gained / -lost)", "#2ca02c"),
    )):
        g_vals, l_vals = [], []
        for pk, _ in pair_specs:
            c = (cmps.get(pk, {}).get("groups", {}).get(gk) or {}).get("comparison")
            g_vals.append(c["n_gained"] if c else 0)
            l_vals.append(-c["n_lost"] if c else 0)
        max_g4 = max(max_g4, max(g_vals, default=0))
        min_l4 = min(min_l4, min(l_vals, default=0))
        xpos = px + (j - 0.5) * w4
        ax4.bar(xpos, g_vals, width=w4, color=col, alpha=0.88, edgecolor="black", linewidth=0.5, label=glbl)
        ax4.bar(xpos, l_vals, width=w4, color=col, alpha=0.35, hatch="///", edgecolor=col, linewidth=0.6)
        for xi, gv, lv in zip(xpos, g_vals, l_vals):
            if gv > 0 or lv < 0:
                ax4.text(xi, gv + 2.5, f"+{gv}", ha="center", va="bottom", fontsize=7.0, fontweight="bold")
                ax4.text(xi, lv - 2.5, f"{lv}", ha="center", va="top", fontsize=7.0)

    b4_groups = cmps["B4_vs_B0_prereq"]["groups"]
    b4_m = b4_groups["mc_4st_muons_merge"]["comparison"]
    b5_b1ift_m = cmps["B5_vs_B1_ift"]["groups"]["mc_4st_muons_merge"]["comparison"]
    b5_b4_m = cmps["B5_vs_B4"]["groups"]["mc_4st_muons_merge"]["comparison"]
    b4_med = _f(b4_m.get("common_median_abs_rel_dp"))
    st3_ovl_keys = [
        k for k in ("mc_3st_muons", "mc_3st_muons_bwd", "mc_3st_dark_photon", "mc_3st_dark_photon_bwd", "mc_3st_hadronic_p5", "mc_3st_hadronic_p5_bwd", "overlay")
        if k in b4_groups
    ]
    st3_ovl_ok = bool(st3_ovl_keys) and all(
        bool((b4_groups[k].get("comparison") or {}).get("zero_drift_pass", False))
        for k in st3_ovl_keys
    )
    st3_ovl_lbl = "3-st/Ovl=0.0, PASS" if st3_ovl_ok else "3-st/Ovl FAIL"
    closure_txt = (
        f"B4 vs B0_prereq (4-st merge): R4 passive-guard RK4 step delta\n"
        f"  (med={b4_med:.1e}, {b4_m['n_lost']} lost merge; {st3_ovl_lbl})\n"
        f"B5 vs B1_ift (4-st merge): common={b5_b1ift_m['n_common_matched']:,}, "
        f"+{b5_b1ift_m['n_gained']}/-{b5_b1ift_m['n_lost']}, "
        f"qmis p={_fmt_p((b5_b1ift_m.get('qmis_mcnemar') or {}).get('p_value'))}\n"
        f"B5 vs B4 (4-st merge): common={b5_b4_m['n_common_matched']:,}, "
        f"+{b5_b4_m['n_gained']}/-{b5_b4_m['n_lost']}, "
        f"eff p={_fmt_p((b5_b4_m.get('fid_eff_mcnemar') or {}).get('p_value'))}"
    )
    ax4.text(
        0.015, 0.975, closure_txt, transform=ax4.transAxes, ha="left", va="top", fontsize=6.9,
        bbox=dict(boxstyle="round,pad=0.32", facecolor="#eef9ee", edgecolor="#2ca02c", linewidth=0.9),
    )
    ax4.axhline(0, color="black", linewidth=0.8)
    ax4.set_xticks(px)
    ax4.set_xticklabels([lbl for _, lbl in pair_specs], fontsize=8.0, fontweight="bold")
    ax4.set_ylabel("Paired 4-st Matched Tracks (+Gained / -Lost)", fontsize=9.5)
    ax4.set_title("(d) R9 Paired Event-by-Event 4-Station Comparisons (FASER Frame)", fontsize=10.2, fontweight="bold")
    ax4.set_ylim(min(min_l4 * 1.35, -85), max(max_g4 * 1.72, 280))
    ax4.grid(True, axis="y", alpha=0.3)
    ax4.legend(fontsize=7.4, loc="upper right")

    fig.suptitle(
        "Phase F-v3 R9 4-Station (fwd / bwd / merge) & B5 / B1_ift Apples-to-Apples Controls (FASER Frame, Purity >= 0.70)",
        fontsize=12.0, fontweight="bold", y=0.992,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.962])

    png_path = plots_dir / "fig_v3_r9_4st_and_b5_controls.png"
    pdf_path = plots_dir / "fig_v3_r9_4st_and_b5_controls.pdf"
    fig.savefig(png_path, dpi=180, bbox_inches="tight")
    fig.savefig(pdf_path, bbox_inches="tight")
    plt.close(fig)
    return png_path, pdf_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Cross-suite Phase F-v3/v4 synthesizer with fail-closed --strict verification."
    )
    parser.add_argument("--core-run-dir", type=Path, default=CORE_RUN_DIR)
    parser.add_argument("--mrd-run-dir", type=Path, default=MRD_RUN_DIR)
    parser.add_argument("--b1ift-run-dir", type=Path, default=B1IFT_RUN_DIR)
    parser.add_argument("--aligned-mat-run-dir", type=Path, default=None, help="Optional v4_aligned_mat run directory (B0_prereq_aligned_mat)")
    parser.add_argument("--out-json", type=Path, default=VAL_RUNS_ROOT / "phase_f_v3_cross_suite_summary.json")
    parser.add_argument("--plots-dir", type=Path, default=None)
    parser.add_argument("--replot-only", action="store_true")
    parser.add_argument("--no-plots", action="store_true", help="Skip figure generation & pdfunite")
    parser.add_argument("--strict", dest="strict", action="store_true", default=True, help="Fail closed (exit 1) on any gate/provenance/closure failure (default: True)")
    parser.add_argument("--no-strict", dest="strict", action="store_false", help="Report violations in JSON without non-zero exit")
    args = parser.parse_args(argv)

    core_run_dir = args.core_run_dir
    mrd_run_dir = args.mrd_run_dir
    b1ift_run_dir = args.b1ift_run_dir
    aligned_mat_run_dir = args.aligned_mat_run_dir
    out_json = args.out_json
    plots_dir = args.plots_dir or (core_run_dir / "plots")
    plots_dir.mkdir(parents=True, exist_ok=True)
    core_fig_pdf_dir = core_run_dir / "report" / "figures" / "pdf"
    bundled_pdf = plots_dir / "phase_f_v3_report.pdf"

    if args.replot_only:
        d = json.loads(out_json.read_text())
        fig_mrd_png, fig_mrd_pdf = _plot_mrd_decomposition(
            d["b8_def_vs_b7_zero_drift"], d["mrd_single_factor_decomposition"], plots_dir
        )
        fig_r9_png, fig_r9_pdf = _plot_r9_4st_and_b5_controls(
            d["r9_4st_and_b5_controls"], plots_dir
        )
        core_pdfs = sorted(core_fig_pdf_dir.glob("fig*.pdf"))
        pdf_inputs = [str(p) for p in core_pdfs] + [str(fig_mrd_pdf), str(fig_r9_pdf)]
        subprocess.run(["pdfunite", *pdf_inputs, str(bundled_pdf)], check=True)
        print(f"Replotted {fig_mrd_png}, {fig_r9_png} and bundled {len(pdf_inputs)} PDFs -> {bundled_pdf}")
        return 0

    # 1. Load official strict-gate suite summaries
    suite_specs: list[tuple[str, Path]] = [
        ("phase_f_v3_core", core_run_dir),
        ("phase_f_v3_mrd", mrd_run_dir),
        ("phase_f_v3_b1ift", b1ift_run_dir),
    ]
    if aligned_mat_run_dir is not None:
        suite_specs.append(("phase_f_v4_aligned_mat", aligned_mat_run_dir))

    suite_summaries: dict[str, Any] = {}
    for run_id, run_dir in suite_specs:
        sp = run_dir / "report" / "phase_f_summary.json"
        if not sp.is_file():
            raise FileNotFoundError(f"Missing official suite summary: {sp}")
        s = json.loads(sp.read_text())
        suite_summaries[run_id] = {
            "suite": s.get("suite"),
            "n_arms": len(s.get("arms", {})),
            "n_shards_ok": sum(int(a.get("n_shards_ok", 0)) for a in s.get("arms", {}).values()),
            "strict_gates": s.get("strict_gates"),
            "roundtrip_summary": s.get("roundtrip_summary"),
            "generated_figures": s.get("generated_figures", []),
        }

    # 2. Scan all frozen shards across all arms
    core_recs: dict[str, list[dict[str, Any]]] = {}
    mrd_recs: dict[str, list[dict[str, Any]]] = {}
    for arm in PHASE_F_V3_CORE_ARMS:
        recs, bad, _ = _scan_arm_shards(core_run_dir, arm)
        if bad or len(recs) != 31:
            raise RuntimeError(f"phase_f_v3_core:{arm} unexpected shards: ok={len(recs)}, bad={bad}")
        core_recs[arm] = recs
    for arm in PHASE_F_V3_MRD_ARMS:
        recs, bad, _ = _scan_arm_shards(mrd_run_dir, arm)
        if bad or len(recs) != 12:
            raise RuntimeError(f"phase_f_v3_mrd:{arm} unexpected shards: ok={len(recs)}, bad={bad}")
        mrd_recs[arm] = recs
    b1ift_recs, bad_b1, _ = _scan_arm_shards(b1ift_run_dir, "B1_ift")
    if bad_b1 or len(b1ift_recs) != 7:
        raise RuntimeError(f"phase_f_v3_b1ift:B1_ift unexpected shards: ok={len(b1ift_recs)}, bad={bad_b1}")

    all_arm_recs: dict[str, list[dict[str, Any]]] = {
        **core_recs,
        **mrd_recs,
        "B1_ift": b1ift_recs,
    }
    aligned_recs: list[dict[str, Any]] | None = None
    if aligned_mat_run_dir is not None:
        aligned_recs, bad_am, _ = _scan_arm_shards(aligned_mat_run_dir, "B0_prereq_aligned_mat")
        if bad_am or len(aligned_recs) != 7:
            raise RuntimeError(
                f"phase_f_v4_aligned_mat:B0_prereq_aligned_mat unexpected shards: ok={len(aligned_recs)}, bad={bad_am}"
            )
        all_arm_recs["B0_prereq_aligned_mat"] = aligned_recs

    file_registry = _canonical_file_registry(list(all_arm_recs.values()))

    # 3. Compute R1, R8, R2, B8_def vs B7, MR D decomposition, R9, R10, B4 §2 detail, B1_ift frame audit, & aligned_mat
    r1_ledger, r8_provenance, r2_status = _audit_r1_and_r8_and_r2(all_arm_recs)
    b8def_vs_b7, mrd_decomp = _build_mrd_12shard_decomposition(core_recs, mrd_recs, file_registry)
    r9, r10, b4_4st_detail, b1_ift_audit = _build_r9_and_r10(core_recs, b1ift_recs, file_registry)
    b4_vs_aligned_mat = (
        _build_b4_vs_aligned_mat(core_recs["B4"], aligned_recs, file_registry)
        if aligned_recs is not None
        else None
    )

    # 4. Generate 2 Stage 21 companion plots + bundle into phase_f_v3_core/plots/phase_f_v3_report.pdf
    companion_figs: list[dict[str, str]] = []
    pdf_inputs: list[str] = []
    if not args.no_plots:
        fig_mrd_png, fig_mrd_pdf = _plot_mrd_decomposition(b8def_vs_b7, mrd_decomp, plots_dir)
        fig_r9_png, fig_r9_pdf = _plot_r9_4st_and_b5_controls(r9, plots_dir)
        companion_figs = [
            {"name": "fig_v3_mrd_decomposition", "png": str(fig_mrd_png), "pdf": str(fig_mrd_pdf)},
            {"name": "fig_v3_r9_4st_and_b5_controls", "png": str(fig_r9_png), "pdf": str(fig_r9_pdf)},
        ]
        core_pdfs = sorted(core_fig_pdf_dir.glob("fig*.pdf"))
        pdf_inputs = [str(p) for p in core_pdfs] + [str(fig_mrd_pdf), str(fig_r9_pdf)]
        subprocess.run(["pdfunite", *pdf_inputs, str(bundled_pdf)], check=True)

    # 5. Assemble & evaluate fail-closed cross-suite strict gates
    result: dict[str, Any] = {
        "schema_version": 2,
        "total_shards_verified": sum(len(v) for v in all_arm_recs.values()),
        "arms_verified": list(all_arm_recs.keys()),
        "arms_13": list(ALL_13_ARMS),
        "suite_gate_status": suite_summaries,
        "r8_provenance": r8_provenance,
        "r1_branch_mismatch_and_low_hit_ledger": r1_ledger,
        "r2_covariance_and_roundtrip_status": r2_status,
        "b8_def_vs_b7_zero_drift": b8def_vs_b7,
        "mrd_single_factor_decomposition": mrd_decomp,
        "b4_vs_b0_prereq_4st_detail": b4_4st_detail,
        "b1_ift_frame_and_b1_agreement": b1_ift_audit,
        "b4_vs_b0_prereq_aligned_mat": b4_vs_aligned_mat,
        "r9_4st_and_b5_controls": r9,
        "r10_core_comparisons": r10,
        "exported_artifacts": {
            "cross_suite_summary_json": str(out_json),
            "bundled_report_pdf": str(bundled_pdf) if not args.no_plots else None,
            "companion_figures": companion_figs,
            "core_figures_png": sorted(str(p) for p in (core_run_dir / "report" / "figures" / "png").glob("*.png")),
            "mrd_figures_png": sorted(str(p) for p in (mrd_run_dir / "report" / "figures" / "png").glob("*.png")),
            "b1ift_figures_png": sorted(str(p) for p in (b1ift_run_dir / "report" / "figures" / "png").glob("*.png")),
        },
    }
    strict_violations = evaluate_cross_suite_strict(result)
    result["cross_suite_strict_gates"] = {
        "strict_mode": bool(args.strict),
        "passed": len(strict_violations) == 0,
        "n_violations": len(strict_violations),
        "violations": strict_violations,
    }
    atomic_write_json(out_json, result)
    print(f"Wrote {out_json}")
    if not args.no_plots:
        print(f"Bundled {len(pdf_inputs)} PDFs -> {bundled_pdf}")
    if strict_violations:
        print(f"CROSS-SUITE STRICT GATE FAIL ({len(strict_violations)} violations):", file=sys.stderr)
        for v in strict_violations:
            print(f"  FAIL: {v}", file=sys.stderr)
        if args.strict:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
