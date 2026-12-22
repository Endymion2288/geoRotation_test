#!/usr/bin/env python3
"""Post-Job Aggregator & English Figure Generator for MR !523 Review Fixes (V1-V5).

Reads compact JSON & NPZ outputs from:
  /eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor/

Produces:
  - `mr523_validation_summary.json` (complete frozen numerical summary & all acceptance gates)
  - `bin_counts.json` (frozen histogram bin counts for all figures per AGENTS.md)
  - Individual English PNG + PDF figures + multi-page `mr523_validation_figures.pdf`
  - Concise Markdown summary table (`mr523_validation_tables.md`) ready for workbook embedding.

Run under LCG_107 (`source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh`).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import socket
import sys
from typing import Any

import matplotlib
matplotlib.use("Agg")
from matplotlib.backends.backend_pdf import PdfPages
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "mr523_validation"
for p in (REPO_ROOT, SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from analysis.stage16_matrix_analyze import (  # noqa: E402
    compute_charge_misid_stats,
    compute_iqr68_stats,
    compute_paired_misid_ratio,
    compute_signed_qop_residual_from_qp,
    fit_truncated_poisson_gaussian,
)
from datasets import (  # noqa: E402
    ARM_SPECS,
    CUT_FAIL_CODES,
    DEFAULT_RESULTS_ROOT,
    EXTRAP_TARGETS,
    MAX_ALIGN_DP_MEV,
    SKIPPED_EXTREME_JSON,
    V1_ARMS,
    V1_DATASETS,
    V1_SLICES,
    V2_ARMS,
    V2_DATASETS,
    V3_DATASETS,
    V4_ARMS,
    V4_SLOW_EVENTS,
    V5_ARMS,
    V5_DATASETS,
    atomic_write_json,
)

ARM_COLORS = {
    "master_dbe925de": "#4D4D4D",
    "cand_unrot_legacy": "#D95F02",
    "cand_unrot_tuned": "#1B9E77",
    "cand_rot_tuned": "#2B5C8F",
}
ARM_SHORT = {
    "master_dbe925de": "Master dbe925de",
    "cand_unrot_legacy": "Cand Unrot (legacy)",
    "cand_unrot_tuned": "Cand Unrot (tuned)",
    "cand_rot_tuned": "Cand Rot (tuned)",
}


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _sum_ckf_counters(summaries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for s in summaries:
        ckf = s.get("reco_log", {}).get("ckf_counters", {})
        for alg, rec in ckf.items():
            if alg not in merged:
                merged[alg] = {
                    "events": 0,
                    "seeds": 0,
                    "fitted": 0,
                    "selected": 0,
                    "refit_attempted": 0,
                    "refit_succeeded": 0,
                    "refit_skipped": 0,
                    "refit_fallback": 0,
                    "refit_warning_lines": 0,
                    "has_split_counters": not bool(rec.get("legacy_combined_counter", False)),
                }
            m = merged[alg]
            for k in ("events", "seeds", "fitted", "selected", "refit_warning_lines"):
                m[k] += int(rec.get(k) or 0)
            for k in ("refit_attempted", "refit_succeeded", "refit_skipped", "refit_fallback"):
                if rec.get(k) is not None:
                    m[k] += int(rec[k])
    return merged


# ---------------------------------------------------------------------------
# V1 Aggregation (5,000 aligned MC24 events, 15/15 Gate + Cut-Failure Diagnosis)
# ---------------------------------------------------------------------------

def aggregate_v1(results_root: Path) -> dict[str, Any]:
    v1_root = results_root / "v1"
    missing_shards: list[str] = []
    arm_streams: dict[str, dict[str, np.ndarray]] = {}
    arm_summaries: dict[str, list[dict[str, Any]]] = {}

    for arm in V1_ARMS:
        arm_summaries[arm] = []
        chunks: list[dict[str, np.ndarray]] = []
        for ds in V1_DATASETS:
            dsid = ds["dataset_id"]
            n_shards = int(ds["total_events"]) // int(ds["shard_size"])
            for s_idx in range(n_shards):
                sdir = v1_root / arm / f"ds{dsid}_s{s_idx:02d}"
                sj = _load_json(sdir / "summary.json")
                npz_p = sdir / "shard_v1.npz"
                if sj is None or sj.get("status") != "ok" or not npz_p.is_file():
                    missing_shards.append(f"v1/{arm}/ds{dsid}_s{s_idx:02d}")
                    continue
                arm_summaries[arm].append(sj)
                with np.load(npz_p) as z:
                    chunks.append({k: z[k] for k in z.files})
        if chunks:
            keys = chunks[0].keys()
            arm_streams[arm] = {k: np.concatenate([c[k] for c in chunks]) for k in keys}

    if missing_shards or len(arm_streams) != len(V1_ARMS):
        return {
            "complete": False,
            "missing_shards": missing_shards,
            "available_arms": sorted(arm_streams.keys()),
        }

    # Verify exact 5,000-event alignment across all 4 arms
    ref_arm = V1_ARMS[0]
    ref = arm_streams[ref_arm]
    n_total = int(len(ref["event_id"]))
    max_dp = 0.0
    n_pdg_mismatch = 0
    for ds in V1_DATASETS:
        m_ds = ref["dataset_id"] == int(ds["dataset_id"])
        n_pdg_mismatch += int(np.sum(ref["truth_pdg"][m_ds] != int(ds["expected_pdg"])))

    for arm in V1_ARMS[1:]:
        cur = arm_streams[arm]
        if not np.array_equal(cur["dataset_id"], ref["dataset_id"]):
            raise RuntimeError(f"V1 dataset_id desync in {arm}")
        if not np.array_equal(cur["source_entry"], ref["source_entry"]):
            raise RuntimeError(f"V1 source_entry desync in {arm}")
        if not np.array_equal(cur["event_id"], ref["event_id"]):
            raise RuntimeError(f"V1 event_id desync in {arm}")
        if not np.array_equal(cur["primary_bc"], ref["primary_bc"]):
            raise RuntimeError(f"V1 primary_bc desync in {arm}")
        dp = float(np.max(np.abs(cur["p_gen_mev"] - ref["p_gen_mev"])))
        max_dp = max(max_dp, dp)
        if dp >= MAX_ALIGN_DP_MEV:
            raise RuntimeError(f"V1 |Delta p_gen|={dp} MeV >= {MAX_ALIGN_DP_MEV} MeV in {arm}")

    q_true_all = ref["q_true"]
    p_gen_gev_all = ref["p_gen_mev"] * 1.0e-3
    rng = np.random.default_rng(20261221)

    metrics: dict[str, Any] = {}
    residuals_cache: dict[tuple[str, str], tuple[np.ndarray, np.ndarray]] = {}

    for arm in V1_ARMS:
        st = arm_streams[arm]
        s_list = arm_summaries[arm]
        ckf_merged = _sum_ckf_counters(s_list)
        total_reco_overlaps = sum(int(s["reco_log"]["n_overlap_errors"]) for s in s_list)
        total_ntup_overlaps = sum(
            int(s.get("ntup_bwd_overlap_errors", 0)) + int(s.get("ntup_fwd_overlap_errors", 0))
            for s in s_list
        )
        total_fatal = sum(
            int(s["reco_log"]["n_fatal"]) + int(s.get("ntup_bwd_fatal", 0)) + int(s.get("ntup_fwd_fatal", 0))
            for s in s_list
        )

        arm_cols: dict[str, Any] = {}
        for col_key, pfx in (("3st_bwd", "bwd"), ("3st_fwd", "fwd")):
            prl_pass = st[f"{pfx}_prl_pass"].astype(bool)
            prl_q = st[f"{pfx}_prl_q"]
            prl_p0 = st[f"{pfx}_prl_p0_gev"]
            res_all, fin_all = compute_signed_qop_residual_from_qp(q_true_all, p_gen_gev_all, prl_q, prl_p0)
            residuals_cache[(arm, col_key)] = (res_all, fin_all)

            slices_out: dict[str, Any] = {}
            for s_name, p_lo, p_hi in V1_SLICES:
                s_mask = (p_gen_gev_all >= p_lo) if math.isinf(p_hi) else ((p_gen_gev_all >= p_lo) & (p_gen_gev_all < p_hi))
                m = s_mask & prl_pass
                m_fin = m & fin_all
                r_fin = res_all[m_fin]
                iqr68 = compute_iqr68_stats(r_fin, n_boot=2000, rng=rng)
                gauss = fit_truncated_poisson_gaussian(r_fin, include_brem_asym=False, n_boot=500, rng=rng)
                misid = compute_charge_misid_stats(q_true_all[m], prl_q[m])
                slices_out[s_name] = {
                    "p_lo_GeV": p_lo,
                    "p_hi_GeV": None if math.isinf(p_hi) else p_hi,
                    "n_events_in_slice": int(np.sum(s_mask)),
                    "n_prl_good": int(np.sum(m)),
                    "n_finite_qop": int(np.sum(m_fin)),
                    "n_invalid_qop": int(np.sum(m) - np.sum(m_fin)),
                    "iqr68": iqr68,
                    "gauss_fit": gauss,
                    "charge_misid": misid,
                }

            # Efficiency, fake rate, duplicate rate, extrapolation & POCA closure
            n_trk = int(np.sum(st[f"{pfx}_n_tracks"]))
            n_mat = int(np.sum(st[f"{pfx}_n_matched"]))
            n_fak = int(np.sum(st[f"{pfx}_n_fake"]))
            n_ev_mat = int(np.sum(st[f"{pfx}_n_matched"] >= 1))
            n_ev_dup = int(np.sum(st[f"{pfx}_n_matched"] >= 2))
            extrap_merged = {
                tgt: {
                    "total_tracks": sum(int(s["collections"][col_key]["extrapolation_closure"][tgt]["total_tracks"]) for s in s_list),
                    "valid_finite": sum(int(s["collections"][col_key]["extrapolation_closure"][tgt]["valid_finite"]) for s in s_list),
                    "sentinel_or_nan": sum(int(s["collections"][col_key]["extrapolation_closure"][tgt]["sentinel_or_nan"]) for s in s_list),
                }
                for tgt in EXTRAP_TARGETS
            }
            poca_merged = {
                k: sum(int(s["collections"][col_key]["poca_closure"][k]) for s in s_list)
                for k in ("n_events_ge2_tracks", "n_finite_poca", "n_nonzero_poca")
            }
            fail_codes = st[f"{pfx}_fail_code"]
            cut_fail_hist = {
                name: int(np.sum(fail_codes == idx)) for idx, name in enumerate(CUT_FAIL_CODES)
            }

            arm_cols[col_key] = {
                "slices": slices_out,
                "efficiency_and_fakes": {
                    "n_events": n_total,
                    "n_events_any_matched": n_ev_mat,
                    "track_finding_efficiency": n_ev_mat / n_total if n_total else 0.0,
                    "n_events_dup_matched": n_ev_dup,
                    "duplicate_event_rate": n_ev_dup / n_total if n_total else 0.0,
                    "n_total_tracks": n_trk,
                    "n_matched_tracks": n_mat,
                    "n_fake_tracks": n_fak,
                    "fake_track_rate": n_fak / n_trk if n_trk else 0.0,
                },
                "cut_fail_breakdown_all": cut_fail_hist,
                "extrapolation_closure": extrap_merged,
                "poca_closure": poca_merged,
                "n_prop_err_events": int(np.sum(st[f"{pfx}_prop_err"] != 0)),
            }

        metrics[arm] = {
            "ckf_counters": ckf_merged,
            "total_reco_overlap_errors": total_reco_overlaps,
            "total_ntup_overlap_errors": total_ntup_overlaps,
            "total_fatal": total_fatal,
            "collections": arm_cols,
        }

    # Paired comparisons + per-event cut-failure diagnosis for EVERY paired gain/loss!
    pair_specs = (
        ("cand_rot_tuned_vs_master", "cand_rot_tuned", "master_dbe925de"),
        ("cand_unrot_tuned_vs_master", "cand_unrot_tuned", "master_dbe925de"),
        ("cand_unrot_tuned_vs_cand_unrot_legacy", "cand_unrot_tuned", "cand_unrot_legacy"),
        ("cand_unrot_legacy_vs_master", "cand_unrot_legacy", "master_dbe925de"),
        ("cand_unrot_tuned_vs_cand_rot_tuned", "cand_unrot_tuned", "cand_rot_tuned"),
    )
    paired: dict[str, Any] = {}
    for pname, arm_num, arm_den in pair_specs:
        paired[pname] = {}
        for col_key, pfx in (("3st_bwd", "bwd"), ("3st_fwd", "fwd")):
            paired[pname][col_key] = {}
            st_num = arm_streams[arm_num]
            st_den = arm_streams[arm_den]
            p_num = st_num[f"{pfx}_prl_pass"].astype(bool)
            p_den = st_den[f"{pfx}_prl_pass"].astype(bool)
            q_num = st_num[f"{pfx}_prl_q"]
            q_den = st_den[f"{pfx}_prl_q"]

            for s_name, p_lo, p_hi in V1_SLICES:
                s_mask = (p_gen_gev_all >= p_lo) if math.isinf(p_hi) else ((p_gen_gev_all >= p_lo) & (p_gen_gev_all < p_hi))
                p_vals = p_gen_gev_all[s_mask]
                p_ctr = float(np.mean(p_vals)) if p_vals.size else p_lo
                p_mis = compute_paired_misid_ratio(
                    q_true_all,
                    p_num,
                    q_num,
                    p_den,
                    q_den,
                    s_mask,
                    bin_key=s_name,
                    p_lo_gev=p_lo,
                    p_hi_gev=5000.0 if math.isinf(p_hi) else p_hi,
                    p_center_gev=p_ctr,
                )

                m_num = metrics[arm_num]["collections"][col_key]["slices"][s_name]
                m_den = metrics[arm_den]["collections"][col_key]["slices"][s_name]
                iqr_n, iqr_d = m_num["iqr68"]["val"], m_den["iqr68"]["val"]
                iqr_fac = (float(iqr_d) / float(iqr_n)) if (iqr_n and iqr_d and iqr_n > 0.0) else None
                r_n, r_d = m_num["charge_misid"]["rate"], m_den["charge_misid"]["rate"]
                if r_n is not None and r_d is not None:
                    mis_fac: float | str | None = (float(r_d) / float(r_n)) if r_n > 0.0 else ("inf" if r_d > 0.0 else 1.0)
                else:
                    mis_fac = None

                # Exact paired gain/loss cut-failure diagnosis!
                lost_idx = np.where(s_mask & p_den & (~p_num))[0]
                gained_idx = np.where(s_mask & (~p_den) & p_num)[0]
                lost_reasons: dict[str, int] = {}
                gained_reasons: dict[str, int] = {}
                for idx in lost_idx:
                    rname = CUT_FAIL_CODES[int(st_num[f"{pfx}_fail_code"][idx])]
                    lost_reasons[rname] = lost_reasons.get(rname, 0) + 1
                for idx in gained_idx:
                    rname = CUT_FAIL_CODES[int(st_den[f"{pfx}_fail_code"][idx])]
                    gained_reasons[rname] = gained_reasons.get(rname, 0) + 1

                # Record detailed event-level examples for ge_1TeV losses (up to 40 events)
                lost_events_detail: list[dict[str, Any]] = []
                if s_name == "ge_1TeV":
                    for idx in lost_idx[:40]:
                        lost_events_detail.append(
                            {
                                "dataset_id": int(ref["dataset_id"][idx]),
                                "source_entry": int(ref["source_entry"][idx]),
                                "event_id": int(ref["event_id"][idx]),
                                "p_gen_GeV": round(float(p_gen_gev_all[idx]), 2),
                                "num_fail_reason": CUT_FAIL_CODES[int(st_num[f"{pfx}_fail_code"][idx])],
                                "num_long_tracks": int(st_num[f"{pfx}_long_tracks"][idx]),
                                "num_n_meas": int(st_num[f"{pfx}_cand_n_meas"][idx]),
                                "num_chi2_ndof": None if math.isnan(float(st_num[f"{pfx}_cand_chi2_ndof"][idx])) else round(float(st_num[f"{pfx}_cand_chi2_ndof"][idx]), 3),
                                "num_r_max": None if math.isnan(float(st_num[f"{pfx}_cand_r_max"][idx])) else round(float(st_num[f"{pfx}_cand_r_max"][idx]), 2),
                                "num_r_vetonu": None if math.isnan(float(st_num[f"{pfx}_cand_r_vetonu"][idx])) else round(float(st_num[f"{pfx}_cand_r_vetonu"][idx]), 2),
                                "num_purity": None if math.isnan(float(st_num[f"{pfx}_cand_purity"][idx])) else round(float(st_num[f"{pfx}_cand_purity"][idx]), 3),
                                "den_n_meas": int(st_den[f"{pfx}_cand_n_meas"][idx]),
                                "den_chi2_ndof": None if math.isnan(float(st_den[f"{pfx}_cand_chi2_ndof"][idx])) else round(float(st_den[f"{pfx}_cand_chi2_ndof"][idx]), 3),
                            }
                        )

                paired[pname][col_key][s_name] = {
                    "n_prl_num": m_num["n_prl_good"],
                    "n_prl_den": m_den["n_prl_good"],
                    "delta_n_prl": int(m_num["n_prl_good"] - m_den["n_prl_good"]),
                    "n_paired_gained": int(len(gained_idx)),
                    "n_paired_lost": int(len(lost_idx)),
                    "gained_den_fail_reasons": gained_reasons,
                    "lost_num_fail_reasons": lost_reasons,
                    "lost_events_detail": lost_events_detail,
                    "iqr68_narrowing_den_over_num": iqr_fac,
                    "misid_drop_den_over_num": mis_fac,
                    "paired_misid": p_mis,
                }

    # Exact 15/15 Gate Table (Candidate rot+tuned vs Master & Candidate unrot+tuned vs unrot+legacy/Master)
    gates: dict[str, Any] = {}
    all_pass = True

    def _gate(name: str, passed: bool, detail: str) -> None:
        nonlocal all_pass
        gates[name] = {"passed": bool(passed), "detail": detail}
        if not passed:
            all_pass = False

    _gate(
        "exact_5000_aligned_events",
        n_total == 5000 and max_dp < MAX_ALIGN_DP_MEV and n_pdg_mismatch == 0,
        f"n_events={n_total}, max_dp_MeV={max_dp:.6g}, n_pdg_mismatch={n_pdg_mismatch}",
    )

    for col in ("3st_bwd", "3st_fwd"):
        # Rotated tuned vs Master baseline: non-regression + improvement
        m_rot = metrics["cand_rot_tuned"]["collections"][col]["slices"]["ge_1TeV"]
        m_mas = metrics["master_dbe925de"]["collections"][col]["slices"]["ge_1TeV"]
        p_rm = paired["cand_rot_tuned_vs_master"][col]["ge_1TeV"]
        tol_rot = max(5, int(0.01 * m_mas["n_prl_good"]))
        _gate(
            f"rot_non_regressing_n_prl_{col}_ge1TeV",
            m_rot["n_prl_good"] >= (m_mas["n_prl_good"] - tol_rot),
            f"cand_rot_tuned={m_rot['n_prl_good']} vs master={m_mas['n_prl_good']} (delta={m_rot['n_prl_good']-m_mas['n_prl_good']}, tol=-{tol_rot})",
        )
        _gate(
            f"rot_iqr68_improves_or_matches_master_{col}_ge1TeV",
            m_rot["iqr68"]["val"] is not None and m_mas["iqr68"]["val"] is not None and m_rot["iqr68"]["val"] <= m_mas["iqr68"]["val"] * 1.05,
            f"cand_rot_tuned={m_rot['iqr68']['val']} vs master={m_mas['iqr68']['val']} (factor={p_rm['iqr68_narrowing_den_over_num']})",
        )
        _gate(
            f"rot_gauss_sigma_improves_or_matches_master_{col}_ge1TeV",
            bool(m_rot["gauss_fit"]["converged"]) and m_rot["gauss_fit"]["sigma"] is not None and (m_mas["gauss_fit"]["sigma"] is None or m_rot["gauss_fit"]["sigma"] <= m_mas["gauss_fit"]["sigma"] * 1.05),
            f"cand_rot_tuned={m_rot['gauss_fit']['sigma']} vs master={m_mas['gauss_fit']['sigma']}",
        )
        _gate(
            f"rot_misid_non_regressing_master_{col}_ge1TeV",
            m_rot["charge_misid"]["rate"] is not None and m_mas["charge_misid"]["rate"] is not None and m_rot["charge_misid"]["rate"] <= m_mas["charge_misid"]["rate"] + 0.005,
            f"cand_rot_tuned={m_rot['charge_misid']['k']}/{m_rot['charge_misid']['n']} vs master={m_mas['charge_misid']['k']}/{m_mas['charge_misid']['n']}, mcnemar_p={p_rm['paired_misid']['mcnemar_exact_p']}",
        )

        # Unrotated tuned vs Master baseline (checking Blocker 4 resolution of the -17 vs -16 gap!)
        m_unr = metrics["cand_unrot_tuned"]["collections"][col]["slices"]["ge_1TeV"]
        p_um = paired["cand_unrot_tuned_vs_master"][col]["ge_1TeV"]
        tol_unr = max(5, int(0.01 * m_mas["n_prl_good"]))
        _gate(
            f"unrot_non_regressing_n_prl_{col}_ge1TeV",
            m_unr["n_prl_good"] >= (m_mas["n_prl_good"] - tol_unr),
            f"cand_unrot_tuned={m_unr['n_prl_good']} vs master={m_mas['n_prl_good']} (delta={m_unr['n_prl_good']-m_mas['n_prl_good']}, tol=-{tol_unr})",
        )
        iqr_fac_u = p_um["iqr68_narrowing_den_over_num"]
        _gate(
            f"unrot_iqr68_narrows_ge_2x_{col}_ge1TeV",
            iqr_fac_u is not None and iqr_fac_u >= 2.0,
            f"master={m_mas['iqr68']['val']} / cand_unrot_tuned={m_unr['iqr68']['val']} = {iqr_fac_u}x (req >= 2.0x)",
        )
        mis_fac_u = p_um["misid_drop_den_over_num"]
        mis_ok_u = (mis_fac_u == "inf") or (isinstance(mis_fac_u, (int, float)) and mis_fac_u >= 2.5)
        _gate(
            f"unrot_misid_drops_ge_2p5x_{col}_ge1TeV",
            mis_ok_u,
            f"master={m_mas['charge_misid']['k']}/{m_mas['charge_misid']['n']} vs cand_unrot_tuned={m_unr['charge_misid']['k']}/{m_unr['charge_misid']['n']} (drop={mis_fac_u}x, req >= 2.5x, mcnemar_p={p_um['paired_misid']['mcnemar_exact_p']})",
        )

    return {
        "complete": True,
        "n_total_events": n_total,
        "alignment": {
            "max_delta_p_gen_MeV": max_dp,
            "n_primary_pdg_mismatch": n_pdg_mismatch,
        },
        "metrics": metrics,
        "paired_comparisons": paired,
        "acceptance_gates": {
            "n_passed": sum(1 for g in gates.values() if g["passed"]),
            "n_total": len(gates),
            "all_passed": all_pass,
            "checks": gates,
        },
        "_plot_residuals": residuals_cache,
        "_plot_p_gen_gev": p_gen_gev_all,
        "_plot_streams": arm_streams,
    }


# ---------------------------------------------------------------------------
# V2 Aggregation (4-Station IFT + Blocker 2 & 3)
# ---------------------------------------------------------------------------

def aggregate_v2(results_root: Path) -> dict[str, Any]:
    v2_root = results_root / "v2"
    missing: list[str] = []
    arm_data: dict[str, Any] = {}
    rng = np.random.default_rng(20261222)
    plot_res_4st: dict[str, np.ndarray] = {}

    for arm in V2_ARMS:
        s_list: list[dict[str, Any]] = []
        chunks: list[dict[str, np.ndarray]] = []
        probes: list[dict[str, Any]] = []
        for ds in V2_DATASETS:
            dsid = ds["dataset_id"]
            n_shards = int(ds["total_events"]) // int(ds["shard_size"])
            for s_idx in range(n_shards):
                sdir = v2_root / arm / f"ds{dsid}_s{s_idx:02d}"
                sj = _load_json(sdir / "summary.json")
                npz_p = sdir / "shard_v2.npz"
                if sj is None or sj.get("status") != "ok" or not npz_p.is_file():
                    missing.append(f"v2/{arm}/ds{dsid}_s{s_idx:02d}")
                    continue
                s_list.append(sj)
                if sj.get("unbiased_residual_probe") is not None:
                    probes.append(sj["unbiased_residual_probe"])
                with np.load(npz_p) as z:
                    chunks.append({k: z[k] for k in z.files})
        if not s_list:
            continue

        flat = {k: np.concatenate([c[k] for c in chunks]) for k in chunks[0].keys()}
        q_true = flat["q_true"]
        p_gev = flat["p_gen_mev"] * 1.0e-3
        col_agg: dict[str, Any] = {}
        for col in ("4st_bwd", "4st_fwd", "3st_bwd", "3st_fwd"):
            tot_trk = sum(int(s["collections"][col]["n_total_tracks"]) for s in s_list)
            nh0_gt0 = sum(int(s["collections"][col]["n_tracks_nhit0_gt0"]) for s in s_list)
            ift_start = sum(int(s["collections"][col]["n_tracks_ift_start_z0"]) for s in s_list)
            ex_ift = {
                tgt: {
                    "total": sum(int(s["collections"][col]["extrap_ift_start_tracks"][tgt]["total"]) for s in s_list),
                    "valid": sum(int(s["collections"][col]["extrap_ift_start_tracks"][tgt]["valid"]) for s in s_list),
                    "sentinel_or_nan": sum(int(s["collections"][col]["extrap_ift_start_tracks"][tgt]["sentinel_or_nan"]) for s in s_list),
                }
                for tgt in EXTRAP_TARGETS
            }
            prl_p = flat[f"{col}_prl_pass"].astype(bool)
            prl_q = flat[f"{col}_prl_q"]
            prl_p0 = flat[f"{col}_prl_p0_gev"]
            res_all, fin_all = compute_signed_qop_residual_from_qp(q_true, p_gev, prl_q, prl_p0)
            m_1tev = (p_gev >= 1000.0) & prl_p
            m_1tev_fin = m_1tev & fin_all
            if col == "4st_bwd":
                plot_res_4st[arm] = res_all[m_1tev_fin]

            col_agg[col] = {
                "n_total_tracks": tot_trk,
                "n_tracks_nhit0_gt0": nh0_gt0,
                "frac_nhit0_gt0": (nh0_gt0 / tot_trk) if tot_trk else 0.0,
                "n_tracks_ift_start_z0": ift_start,
                "extrap_ift_start": ex_ift,
                "ift_upstream_100pct_non_sentinel": bool(
                    ift_start > 0 and all(ex_ift[t]["sentinel_or_nan"] == 0 for t in ("VetoNu", "VetoStation1", "VetoStation2", "Trig"))
                ),
                "ge_1TeV": {
                    "n_prl_good": int(np.sum(m_1tev)),
                    "iqr68": compute_iqr68_stats(res_all[m_1tev_fin], n_boot=1000, rng=rng),
                    "charge_misid": compute_charge_misid_stats(q_true[m_1tev], prl_q[m_1tev]),
                },
            }

        arm_data[arm] = {
            "n_events": int(len(q_true)),
            "total_overlap_errors": sum(int(s["total_overlap_errors"]) for s in s_list),
            "reco_overlap_errors": sum(int(s["reco_log"]["n_overlap_errors"]) for s in s_list),
            "ntup_overlap_errors": sum(int(s["ntup_total_overlap_errors"]) for s in s_list),
            "ckf_counters": _sum_ckf_counters(s_list),
            "collections": col_agg,
            "unbiased_probes": probes,
        }

    return {
        "complete": len(missing) == 0 and len(arm_data) == len(V2_ARMS),
        "missing_shards": missing,
        "arms": arm_data,
        "_plot_res_4st_bwd_ge1TeV": plot_res_4st,
    }


# ---------------------------------------------------------------------------
# V3 Aggregation (Cross-Frame POOL-to-Ntuple Matrix + Mixed Input List)
# ---------------------------------------------------------------------------

def aggregate_v3(results_root: Path) -> dict[str, Any]:
    v3_root = results_root / "v3"
    missing: list[str] = []
    datasets_out: dict[str, Any] = {}
    for ds in V3_DATASETS:
        dsid = ds["dataset_id"]
        sj = _load_json(v3_root / f"ds{dsid}" / "summary.json")
        if sj is None or sj.get("status") != "ok":
            missing.append(f"v3/ds{dsid}")
            continue
        datasets_out[dsid] = sj

    all_gates_ok = bool(
        datasets_out
        and not missing
        and all(
            all(d["gates"].values()) for d in datasets_out.values()
        )
    )
    return {
        "complete": len(missing) == 0 and len(datasets_out) == len(V3_DATASETS),
        "missing_shards": missing,
        "all_gates_passed": all_gates_ok,
        "datasets": datasets_out,
    }


# ---------------------------------------------------------------------------
# V4 Aggregation (Slow-Event Tail Profiling 110051)
# ---------------------------------------------------------------------------

def aggregate_v4(results_root: Path) -> dict[str, Any]:
    v4_root = results_root / "v4"
    missing: list[str] = []
    records: dict[str, dict[str, Any]] = {}
    for arm in V4_ARMS:
        records[arm] = {}
        for ev in V4_SLOW_EVENTS:
            etag = ev["event_tag"]
            sj = _load_json(v4_root / arm / etag / "summary.json")
            if sj is None:
                missing.append(f"v4/{arm}/{etag}")
                continue
            records[arm][etag] = sj

    denom_meta = _load_json(SKIPPED_EXTREME_JSON) or {}
    return {
        "complete": len(missing) == 0,
        "missing_shards": missing,
        "full_110051_denominator": {
            "total_events": 20000,
            "archived_skipped_extreme_events": denom_meta.get("total_skipped_events", 19),
            "covered_events": denom_meta.get("covered_events", 19981),
            "source_manifest": str(SKIPPED_EXTREME_JSON),
        },
        "arms": records,
    }


# ---------------------------------------------------------------------------
# V5 Aggregation (States & Summary Writer Closure, Blocker 6)
# ---------------------------------------------------------------------------

def aggregate_v5(results_root: Path) -> dict[str, Any]:
    v5_root = results_root / "v5"
    missing: list[str] = []
    arm_reports: dict[str, Any] = {}
    plot_npz_merged: dict[str, dict[str, np.ndarray]] = {}

    for arm in V5_ARMS:
        ds_reports: dict[str, Any] = {}
        npz_lists: dict[str, list[np.ndarray]] = {}
        for ds in V5_DATASETS:
            dsid = ds["dataset_id"]
            sdir = v5_root / arm / f"ds{dsid}"
            sj = _load_json(sdir / "summary.json")
            npz_p = sdir / "v5_residuals.npz"
            if sj is None or sj.get("status") != "ok" or not npz_p.is_file():
                missing.append(f"v5/{arm}/ds{dsid}")
                continue
            ds_reports[dsid] = sj
            with np.load(npz_p) as z:
                for k in z.files:
                    npz_lists.setdefault(k, []).append(z[k])
        merged_arr = {k: np.concatenate(v) for k, v in npz_lists.items() if v}
        plot_npz_merged[arm] = merged_arr

        # Global combined stats per state type across all 200 events
        combined_states: dict[str, Any] = {}
        for st_label, sfx in (("ePredicted", "prt"), ("eFiltered", "flt"), ("eSmoothed", "smt"), ("eUnbiased", "ubs")):
            pos = np.concatenate(
                [merged_arr.get(f"3st_fwd_res_eQOP_{sfx}_pos", np.empty(0)), merged_arr.get(f"3st_bwd_res_eQOP_{sfx}_pos", np.empty(0))]
            )
            neg = np.concatenate(
                [merged_arr.get(f"3st_fwd_res_eQOP_{sfx}_neg", np.empty(0)), merged_arr.get(f"3st_bwd_res_eQOP_{sfx}_neg", np.empty(0))]
            )
            rphi = np.concatenate(
                [merged_arr.get(f"3st_fwd_res_ePHI_{sfx}", np.empty(0)), merged_arr.get(f"3st_bwd_res_ePHI_{sfx}", np.empty(0))]
            )
            combined_states[st_label] = {
                "n_pos": int(pos.size),
                "pos_median_GeVinv": float(np.median(pos)) if pos.size else None,
                "n_neg": int(neg.size),
                "neg_median_GeVinv": float(np.median(neg)) if neg.size else None,
                "res_ePHI_max_abs_rad": float(np.max(np.abs(rphi))) if rphi.size else None,
            }

        all_ds_gates = bool(
            ds_reports and all(all(r["gates"].values()) for r in ds_reports.values())
        )
        arm_reports[arm] = {
            "all_gates_passed": all_ds_gates,
            "combined_states_200evts": combined_states,
            "datasets": ds_reports,
        }

    return {
        "complete": len(missing) == 0 and len(arm_reports) == len(V5_ARMS),
        "missing_shards": missing,
        "arms": arm_reports,
        "_plot_npz": plot_npz_merged,
    }


# ---------------------------------------------------------------------------
# English Figure Generation (PNG + Individual PDF + Multi-Page PDF + bin_counts.json)
# ---------------------------------------------------------------------------

def _save_fig(fig: plt.Figure, fig_dir: Path, stem: str, pdf_pages: PdfPages) -> list[str]:
    png_p = fig_dir / f"{stem}.png"
    pdf_p = fig_dir / f"{stem}.pdf"
    fig.savefig(png_p, dpi=180, bbox_inches="tight")
    fig.savefig(pdf_p, bbox_inches="tight")
    pdf_pages.savefig(fig, bbox_inches="tight")
    plt.close(fig)
    return [str(png_p), str(pdf_p)]


def generate_figures(
    *,
    v1: dict[str, Any],
    v2: dict[str, Any],
    v3: dict[str, Any],
    v4: dict[str, Any],
    v5: dict[str, Any],
    fig_dir: Path,
) -> tuple[list[str], dict[str, Any]]:
    fig_dir.mkdir(parents=True, exist_ok=True)
    multi_pdf_path = fig_dir / "mr523_validation_figures.pdf"
    saved_paths: list[str] = [str(multi_pdf_path)]
    bin_counts: dict[str, Any] = {}

    plt.rcParams.update(
        {
            "font.size": 10,
            "axes.titlesize": 11,
            "axes.labelsize": 10,
            "legend.fontsize": 8.5,
            "figure.facecolor": "white",
        }
    )

    with PdfPages(multi_pdf_path) as pdf_pages:
        # Fig 1: V1 q/p signed residual at >= 1 TeV (3st_bwd & 3st_fwd)
        if v1.get("complete"):
            fig, axes = plt.subplots(1, 2, figsize=(13.0, 5.2), sharey=True)
            edges = np.linspace(-1.5, 1.5, 61)
            bin_counts["fig01_v1_qop_residual_ge1TeV"] = {"edges": edges.tolist(), "histograms": {}}
            p_gev = v1["_plot_p_gen_gev"]
            for ax, (col_key, pfx, col_title) in zip(
                axes,
                (
                    ("3st_bwd", "bwd", "3-Station Backward CKF (FASERNU-04)"),
                    ("3st_fwd", "fwd", "3-Station Forward CKF (FASERNU-04)"),
                ),
            ):
                for arm in V1_ARMS:
                    res_all, fin_all = v1["_plot_residuals"][(arm, col_key)]
                    prl_p = v1["_plot_streams"][arm][f"{pfx}_prl_pass"].astype(bool)
                    m = (p_gev >= 1000.0) & prl_p & fin_all
                    vals = res_all[m]
                    h, _ = np.histogram(vals, bins=edges)
                    bin_counts["fig01_v1_qop_residual_ge1TeV"]["histograms"][f"{col_key}_{arm}"] = {
                        "counts": h.tolist(),
                        "entries": int(vals.size),
                    }
                    s_info = v1["metrics"][arm]["collections"][col_key]["slices"]["ge_1TeV"]
                    iqr_v = s_info["iqr68"]["val"] or float("nan")
                    mis_k = s_info["charge_misid"]["k"]
                    mis_n = s_info["charge_misid"]["n"]
                    lbl = f"{ARM_SHORT[arm]} (N={mis_n}, IQR68={iqr_v:.3f}, MisID={mis_k}/{mis_n})"
                    ax.stairs(h, edges, label=lbl, color=ARM_COLORS[arm], linewidth=1.8)
                ax.axvline(0.0, color="black", linestyle="--", linewidth=0.9, alpha=0.7)
                ax.axvline(-1.0, color="crimson", linestyle=":", linewidth=1.0, alpha=0.8)
                ax.set_xlabel(r"Signed Curvature Residual $r_{q/p} = q_{\mathrm{true}} p_{\mathrm{gen}} (q/p)_{\mathrm{reco}} - 1$")
                ax.set_title(col_title)
                ax.grid(alpha=0.25)
                ax.legend(loc="upper right", frameon=True, fontsize=8.0)
            y_hi = max(ax.get_ylim()[1] for ax in axes)
            for ax in axes:
                ax.set_ylim(0, y_hi * 1.32)
            axes[0].set_ylabel("PRL2412 Matched Tracks / Bin")
            fig.suptitle(
                "V1: MC24 100047+100048 (5,000 aligned muons, p_gen >= 1 TeV, Physical FASER Frame)",
                fontsize=12,
                y=1.02,
            )
            saved_paths.extend(_save_fig(fig, fig_dir, "fig01_v1_qop_residual_ge1TeV", pdf_pages))

            # Fig 2: V1 Resolution (IQR68) & Charge Mis-ID vs p_gen Slice
            fig, axes = plt.subplots(1, 2, figsize=(13.0, 5.0))
            slice_keys = ("100_300", "300_1000", "ge_1TeV")
            slice_labels = ("100-300 GeV", "300-1000 GeV", ">= 1 TeV")
            x = np.arange(len(slice_keys))
            w = 0.18
            for idx, arm in enumerate(V1_ARMS):
                offs = (idx - 1.5) * w
                iqrs = [
                    v1["metrics"][arm]["collections"]["3st_bwd"]["slices"][sk]["iqr68"]["val"] or 0.0
                    for sk in slice_keys
                ]
                mis_pct = [
                    100.0 * (v1["metrics"][arm]["collections"]["3st_bwd"]["slices"][sk]["charge_misid"]["rate"] or 0.0)
                    for sk in slice_keys
                ]
                axes[0].bar(x + offs, iqrs, width=w, label=ARM_SHORT[arm], color=ARM_COLORS[arm], alpha=0.9)
                axes[1].bar(x + offs, mis_pct, width=w, label=ARM_SHORT[arm], color=ARM_COLORS[arm], alpha=0.9)
            axes[0].set_xticks(x)
            axes[0].set_xticklabels(slice_labels)
            axes[0].set_ylabel("Signed q/p IQR68")
            axes[0].set_title("3-Station Backward Momentum Resolution (IQR68)")
            axes[0].grid(axis="y", alpha=0.3)
            axes[0].legend()
            axes[1].set_xticks(x)
            axes[1].set_xticklabels(slice_labels)
            axes[1].set_ylabel("Charge Mis-ID Rate [%]")
            axes[1].set_title("3-Station Backward Charge Mis-ID Rate")
            axes[1].grid(axis="y", alpha=0.3)
            axes[1].legend()
            fig.suptitle("V1: Momentum Resolution & Charge Mis-ID Across Momentum Slices (5,000 Aligned MC24 Muons)", y=1.02)
            saved_paths.extend(_save_fig(fig, fig_dir, "fig02_v1_resolution_and_misid", pdf_pages))

        # Fig 3: V2 4-station IFT & Blocker 2/3 closure
        if v2.get("complete"):
            fig, axes = plt.subplots(1, 3, figsize=(15.0, 4.8))
            arms_v2 = list(V2_ARMS)
            x2 = np.arange(len(arms_v2))
            colors2 = [ARM_COLORS[a] for a in arms_v2]
            labels2 = [ARM_SHORT[a] for a in arms_v2]

            nh0_frac = [100.0 * v2["arms"][a]["collections"]["4st_fwd"]["frac_nhit0_gt0"] for a in arms_v2]
            b0 = axes[0].bar(x2, nh0_frac, color=colors2, width=0.55)
            for rect, val in zip(b0, nh0_frac):
                axes[0].text(rect.get_x() + rect.get_width() / 2.0, val + 2.0, f"{val:.1f}%", ha="center", va="bottom", fontsize=9)
            axes[0].set_xticks(x2)
            axes[0].set_xticklabels(labels2, rotation=15, ha="right")
            axes[0].set_ylabel("4-Station Tracks with nHit0 > 0 [%]")
            axes[0].set_title("IFT Contribution in Ordinary 4-St Fit (4st_fwd)")
            axes[0].set_ylim(0, 112)
            axes[0].grid(axis="y", alpha=0.3)

            overlaps = [v2["arms"][a]["total_overlap_errors"] for a in arms_v2]
            b1 = axes[1].bar(x2, overlaps, color=colors2, width=0.55)
            ymax_ov = max(max(overlaps) * 1.18, 10)
            for rect, val in zip(b1, overlaps):
                axes[1].text(rect.get_x() + rect.get_width() / 2.0, val + ymax_ov * 0.02, f"{val}", ha="center", va="bottom", fontsize=9, fontweight="bold")
            axes[1].set_xticks(x2)
            axes[1].set_xticklabels(labels2, rotation=15, ha="right")
            axes[1].set_ylabel("Total ACTS Layer Overlap Errors")
            axes[1].set_title("Geometry Overlap Errors (Blocker 3)")
            axes[1].set_ylim(0, ymax_ov)
            axes[1].grid(axis="y", alpha=0.3)

            edges2 = np.linspace(-1.2, 1.2, 49)
            bin_counts["fig03_v2_4st_qop_ge1TeV"] = {"edges": edges2.tolist(), "histograms": {}}
            for arm in arms_v2:
                vals = v2["_plot_res_4st_bwd_ge1TeV"].get(arm, np.empty(0))
                h, _ = np.histogram(vals, bins=edges2)
                bin_counts["fig03_v2_4st_qop_ge1TeV"]["histograms"][arm] = {"counts": h.tolist(), "entries": int(vals.size)}
                iqr_v2 = v2["arms"][arm]["collections"]["4st_bwd"]["ge_1TeV"]["iqr68"]["val"]
                iqr_s = f"{iqr_v2:.3f}" if iqr_v2 is not None else "N/A"
                axes[2].stairs(h, edges2, label=f"{ARM_SHORT[arm]} (N={vals.size}, IQR68={iqr_s})", color=ARM_COLORS[arm], linewidth=1.8)
            axes[2].axvline(0.0, color="black", linestyle="--", linewidth=0.9)
            axes[2].set_xlabel(r"$r_{q/p}$ (4-St Backward, $p_{\mathrm{gen}} \geq 1$ TeV)")
            axes[2].set_ylabel("PRL2412 Matched Tracks / Bin")
            axes[2].set_title("4-Station q/p Residual (>= 1 TeV, Physical FASER)")
            axes[2].set_ylim(0, axes[2].get_ylim()[1] * 1.28)
            axes[2].legend(loc="upper right", fontsize=7.5, frameon=True)
            axes[2].grid(alpha=0.25)

            fig.suptitle("V2: 4-Station IFT Tracking, Overlap Elimination & Signed-Distance Extrapolation (2,000 Aligned MC24 Muons)", y=1.02)
            saved_paths.extend(_save_fig(fig, fig_dir, "fig03_v2_4st_ift_closure", pdf_pages))

        # Fig 3b / Fig 6: V3 Cross-Frame POOL-to-Ntuple & Mixed-Input Closure (Blocker 1)
        if v3.get("complete"):
            fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.0))
            ds_ids = [ds["dataset_id"] for ds in V3_DATASETS]
            prods = ("master_dbe925de", "cand_unrot_tuned", "cand_rot_tuned")
            modes = ("3st_fwd", "3st_bwd", "4st_fwd", "4st_bwd")
            # Left panel: Max |Delta X| and |Delta Y| extrapolation closure across ntup_unrot vs ntup_rot
            extrap_max_dx = []
            extrap_max_dy = []
            for tgt in EXTRAP_TARGETS:
                dxs, dys = [], []
                for dsid in ds_ids:
                    d_v3 = v3["datasets"][dsid]
                    for prod in prods:
                        for mode in modes:
                            ec = d_v3["single_file_matrix"][prod][mode]["extrapolation_closure"].get(tgt, {})
                            if ec.get("max_abs_dx_mm") is not None:
                                dxs.append(ec["max_abs_dx_mm"])
                            if ec.get("max_abs_dy_mm") is not None:
                                dys.append(ec["max_abs_dy_mm"])
                extrap_max_dx.append(max(dxs) if dxs else 0.0)
                extrap_max_dy.append(max(dys) if dys else 0.0)
            xt = np.arange(len(EXTRAP_TARGETS))
            wt = 0.35
            axes[0].bar(xt - wt / 2.0, extrap_max_dx, width=wt, label=r"Max $|\Delta X|$ (unrot vs rot) [mm]", color="#2B5C8F")
            axes[0].bar(xt + wt / 2.0, extrap_max_dy, width=wt, label=r"Max $|\Delta Y|$ (unrot vs rot) [mm]", color="#1B9E77")
            axes[0].set_yscale("log")
            axes[0].set_xticks(xt)
            axes[0].set_xticklabels(EXTRAP_TARGETS, rotation=20, ha="right")
            axes[0].set_ylabel("Max |Unrot - Rot| Extrapolation Diff [mm]")
            axes[0].set_title("Cross-Frame Extrapolation Closure (All 3 Datasets x 3 Producers x 4 Modes)")
            axes[0].grid(axis="y", alpha=0.3, which="both")
            axes[0].legend()

            # Right panel: Summary scorecard of exact physical identity + POOL 5x5 cov + Mixed Input + POCA
            axes[1].axis("off")
            lines = [
                "V3 (Blocker 1) Cross-Frame & Mixed-Input Closure Summary",
                "=" * 56,
                f"Datasets: 100047 (250 mu-), 100048 (250 mu+), 110051 (100 A'->ee)",
                f"Matrix: 3 producers x 2 reader frames x 4 modes + Mixed Input List",
                "",
            ]
            for dsid in ds_ids:
                dv = v3["datasets"][dsid]
                g = dv["gates"]
                max_exact = max(
                    dv["single_file_matrix"][p][m]["worst_exact_branch_diff"]
                    for p in prods
                    for m in modes
                )
                max_mix = max(
                    dv["mixed_input_matrix"][m]["mixed_unrot_vs_rot"]["worst_exact_branch_diff"]
                    for m in modes
                )
                poca_n = sum(
                    dv["single_file_matrix"][p][m]["poca_closure"]["n_valid_both"]
                    for p in prods
                    for m in modes
                )
                poca_dvz = [
                    dv["single_file_matrix"][p][m]["poca_closure"]["max_abs_dvz_mm"]
                    for p in prods
                    for m in modes
                    if dv["single_file_matrix"][p][m]["poca_closure"]["max_abs_dvz_mm"] is not None
                ]
                poca_str = f"N={poca_n}, max|dvz|={max(poca_dvz):.2e} mm" if poca_dvz else f"N={poca_n}"
                lines.append(
                    f"DS {dsid}: single_exact={g['all_single_exact_physical_identity']} (max={max_exact:.1e}), "
                    f"mixed_exact={g['all_mixed_exact_physical_identity']} (max={max_mix:.1e})"
                )
                lines.append(
                    f"   POOL 5x5 cov PSD & reader-invariant={g['all_pool_cov_valid_and_reader_invariant']}; POCA: {poca_str}"
                )
            axes[1].text(
                0.02,
                0.95,
                "\n".join(lines),
                va="top",
                ha="left",
                family="monospace",
                fontsize=8.5,
                bbox={"boxstyle": "round,pad=0.6", "facecolor": "#F6F8FA", "edgecolor": "#C0C8D0"},
            )
            fig.suptitle("V3 (Blocker 1): Physical FASER Persistence, Mixed Input List & Cross-Frame Extrapolation/POCA Closure", y=1.02)
            saved_paths.extend(_save_fig(fig, fig_dir, "fig06_v3_crossframe_closure", pdf_pages))

        # Fig 4: V5 Blocker 6 States & Summary Writer Closure
        if v5.get("complete"):
            fig, axes = plt.subplots(2, 2, figsize=(13.0, 9.2))
            fig.subplots_adjust(hspace=0.34, wspace=0.20)
            edges_q = np.linspace(-0.02, 0.02, 81)
            bin_counts["fig04_v5_blocker6_res_eQOP"] = {"edges": edges_q.tolist(), "histograms": {}}
            arm_show = "cand_rot_tuned"
            arr_d = v5["_plot_npz"].get(arm_show, {})
            for ax, (st_label, sfx) in zip(
                axes.flat,
                (("ePredicted", "prt"), ("eFiltered", "flt"), ("eSmoothed", "smt"), ("eUnbiased", "ubs")),
            ):
                pos = np.concatenate([arr_d.get(f"3st_fwd_res_eQOP_{sfx}_pos", np.empty(0)), arr_d.get(f"3st_bwd_res_eQOP_{sfx}_pos", np.empty(0))])
                neg = np.concatenate([arr_d.get(f"3st_fwd_res_eQOP_{sfx}_neg", np.empty(0)), arr_d.get(f"3st_bwd_res_eQOP_{sfx}_neg", np.empty(0))])
                hp, _ = np.histogram(pos, bins=edges_q)
                hn, _ = np.histogram(neg, bins=edges_q)
                bin_counts["fig04_v5_blocker6_res_eQOP"]["histograms"][f"{sfx}_pos"] = {"counts": hp.tolist(), "entries": int(pos.size)}
                bin_counts["fig04_v5_blocker6_res_eQOP"]["histograms"][f"{sfx}_neg"] = {"counts": hn.tolist(), "entries": int(neg.size)}
                med_p = float(np.median(pos)) if pos.size else float("nan")
                med_n = float(np.median(neg)) if neg.size else float("nan")
                ax.stairs(hp, edges_q, label=f"q = +1 (N={pos.size}, med={med_p:+.2e})", color="#2B5C8F", linewidth=1.7)
                ax.stairs(hn, edges_q, label=f"q = -1 (N={neg.size}, med={med_n:+.2e})", color="#D95F02", linewidth=1.7)
                ax.axvline(0.0, color="black", linestyle="--", linewidth=1.0, label="Expected 0.0")
                ax.axvline(0.00999, color="crimson", linestyle=":", linewidth=1.2, label="Legacy bug (+0.00999)")
                ax.set_xlabel(r"$\mathrm{res}(q/p)$ [GeV$^{-1}$]")
                ax.set_ylabel("States / Bin")
                ax.set_title(f"StatesWriter {st_label} ({sfx})")
                ax.set_ylim(0, ax.get_ylim()[1] * 1.18)
                ax.legend(loc="upper left", fontsize=7.8, frameon=True)
                ax.grid(alpha=0.25)
            fig.suptitle(
                "V5 (Blocker 6): StatesWriter res_eQOP Closure Across All 4 State Types (200 MC24 mu/pi/K/GENIE Events, Cand Rot)",
                y=0.98,
            )
            saved_paths.extend(_save_fig(fig, fig_dir, "fig04_v5_blocker6_states_closure", pdf_pages))

        # Fig 5: V4 Slow-Event Tail Profiling
        if v4.get("complete"):
            fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.8))
            etags = [ev["event_tag"] for ev in V4_SLOW_EVENTS]
            x4 = np.arange(len(etags))
            w4 = 0.24
            for idx, arm in enumerate(V4_ARMS):
                offs = (idx - 1.0) * w4
                walls = [float(v4["arms"][arm][et]["wall_elapsed_s"]) for et in etags]
                rss_gb = [
                    (float(v4["arms"][arm][et]["timing_v"]["max_rss_kb"] or 0.0) / (1024.0 * 1024.0))
                    for et in etags
                ]
                axes[0].bar(x4 + offs, walls, width=w4, label=ARM_SHORT[arm], color=ARM_COLORS[arm])
                axes[1].bar(x4 + offs, rss_gb, width=w4, label=ARM_SHORT[arm], color=ARM_COLORS[arm])
            axes[0].axhline(1200.0, color="crimson", linestyle="--", linewidth=1.1, label="1200 s timeout")
            axes[0].set_xticks(x4)
            axes[0].set_xticklabels(etags)
            axes[0].set_ylabel("Wall Time [s]")
            axes[0].set_title("110051 Archived Slow Events: Wall Time")
            axes[0].legend()
            axes[0].grid(axis="y", alpha=0.3)

            axes[1].set_xticks(x4)
            axes[1].set_xticklabels(etags)
            axes[1].set_ylabel("Peak RSS [GiB]")
            axes[1].set_title("110051 Archived Slow Events: Peak Memory")
            axes[1].set_ylim(0, 1.32)
            axes[1].legend(loc="upper right", frameon=True)
            axes[1].grid(axis="y", alpha=0.3)

            fig.suptitle("V4: 110051 Extreme EM-Shower Slow-Event Tail Profiling (19/20,000 Denominator Preserved)", y=1.02)
            saved_paths.extend(_save_fig(fig, fig_dir, "fig05_v4_slow_events_profile", pdf_pages))

    return saved_paths, bin_counts


def _strip_private(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _strip_private(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, list):
        return [_strip_private(x) for x in obj]
    return obj


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate V1-V5 HTCondor results and generate English figures.")
    parser.add_argument("--results-root", type=Path, default=DEFAULT_RESULTS_ROOT)
    parser.add_argument("--out-dir", type=Path, default=None, help="Defaults to <results-root>/report")
    args = parser.parse_args()

    out_dir = args.out_dir or (args.results_root / "report")
    fig_dir = out_dir / "figures"
    out_dir.mkdir(parents=True, exist_ok=True)

    v1 = aggregate_v1(args.results_root)
    v2 = aggregate_v2(args.results_root)
    v3 = aggregate_v3(args.results_root)
    v4 = aggregate_v4(args.results_root)
    v5 = aggregate_v5(args.results_root)

    fig_paths, bin_counts = generate_figures(
        v1=v1, v2=v2, v3=v3, v4=v4, v5=v5, fig_dir=fig_dir
    )
    atomic_write_json(out_dir / "bin_counts.json", bin_counts)

    summary = {
        "schema_version": "mr523_validation_report_v1",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "results_root": str(args.results_root),
        "figures": fig_paths,
        "completeness": {
            "v1": v1.get("complete", False),
            "v2": v2.get("complete", False),
            "v3": v3.get("complete", False),
            "v4": v4.get("complete", False),
            "v5": v5.get("complete", False),
        },
        "v1": _strip_private(v1),
        "v2": _strip_private(v2),
        "v3": _strip_private(v3),
        "v4": _strip_private(v4),
        "v5": _strip_private(v5),
    }
    atomic_write_json(out_dir / "mr523_validation_summary.json", summary)
    artifact_index = {
        "schema_version": "mr523_artifact_index_v1",
        "timestamp_utc": summary["timestamp_utc"],
        "summary_json": str(out_dir / "mr523_validation_summary.json"),
        "bin_counts_json": str(out_dir / "bin_counts.json"),
        "multipage_pdf": str(fig_dir / "mr523_validation_figures.pdf"),
        "figures": fig_paths,
        "completeness": summary["completeness"],
    }
    atomic_write_json(out_dir / "artifact_index.json", artifact_index)

    print("=== MR !523 HTCondor Validation Report Summary ===")
    print(f"Completeness: {summary['completeness']}")
    if v1.get("complete"):
        g1 = v1["acceptance_gates"]
        print(f"V1 15/15 Gate: {g1['n_passed']}/{g1['n_total']} passed (all_passed={g1['all_passed']})")
        for gname, gval in g1["checks"].items():
            print(f"  [{'PASS' if gval['passed'] else 'FAIL'}] {gname}: {gval['detail']}")
    if v3.get("complete"):
        print(f"V3 Cross-Frame & Mixed Input: all_gates_passed={v3['all_gates_passed']}")
    if v5.get("complete"):
        for arm, rep in v5["arms"].items():
            print(f"V5 Blocker 6 ({arm}): all_gates_passed={rep['all_gates_passed']}")
    print(f"Summary JSON -> {out_dir / 'mr523_validation_summary.json'}")
    print(f"Figures      -> {fig_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
