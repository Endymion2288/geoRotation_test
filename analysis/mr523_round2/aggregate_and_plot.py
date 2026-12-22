#!/usr/bin/env python3
"""Post-Job Aggregator & English Figure Generator for MR !523 Round-2 (Stages 2-5).

Reads compact JSON & NPZ outputs from:
  /eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/round2_validation_92edaf0d/condor/

Produces:
  - `report/mr523_round2_summary.json`   (frozen numerical summary & acceptance gates)
  - `report/bin_counts.json`             (frozen histogram bin counts for all figures)
  - `report/mr523_round2_tables.md`      (concise Markdown tables ready for workbook/MR)
  - `stage3_ablation/ablation_summary.json`, `discordant_30_events.json`, `discordant_30_events.csv`
  - `report/figures/*.png`, `*.pdf`, and multi-page `report/figures/mr523_round2_figures.pdf`

Run under LCG_107 (`source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh`).
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
import math
from math import comb
from pathlib import Path
import socket
import sys
from typing import Any

import matplotlib
matplotlib.use("Agg")
from matplotlib.backends.backend_pdf import PdfPages
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "mr523_round2"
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
from config import (  # noqa: E402
    ABLATION_LADDER,
    ALL_FIVE_ARMS,
    ARM_SPECS,
    CUT_FAIL_CODES,
    DEFAULT_RESULTS_ROOT,
    DISCORDANT_30_EVENTS,
    EXTRAP_TARGETS,
    FINAL_SHA,
    MASTER_SHA,
    MAX_ALIGN_DP_MEV,
    STAGE5_MT_ARMS,
    STAGE5_MT_COLLECTIONS,
    V1_DATASETS,
    V1_SLICES,
    V2_DATASETS,
    V3_DATASETS,
    V3_PRODUCERS,
    V5_ARMS,
    V5_DATASETS,
    atomic_write_json,
)

ARM_COLORS: dict[str, str] = {
    "master": "#4D4D4D",
    "cand_unrot_legacy": "#D95F02",
    "cand_rot_legacy": "#7570B3",
    "cand_unrot_tuned": "#1B9E77",
    "cand_rot_tuned": "#2B5C8F",
}
ARM_SHORT: dict[str, str] = {a: ARM_SPECS[a]["short_label"] for a in ALL_FIVE_ARMS}


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _exact_binomial_p(gained: int, lost: int) -> float:
    n = gained + lost
    if n == 0:
        return 1.0
    tail = sum(comb(n, k) for k in range(min(gained, lost) + 1))
    return float(min(1.0, 2.0 * tail / (2**n)))


def _check_unique_event_keys(ds_arr: np.ndarray, ent_arr: np.ndarray, label: str) -> None:
    keys = np.column_stack((ds_arr, ent_arr))
    uniq = np.unique(keys, axis=0)
    if len(uniq) != len(keys):
        raise RuntimeError(
            f"[{label}] Duplicate (dataset_id, source_entry) keys detected: "
            f"{len(keys) - len(uniq)} duplicates out of {len(keys)} rows"
        )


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


def _tail_stats(vals: np.ndarray) -> dict[str, float | None]:
    fin = vals[np.isfinite(vals)]
    if fin.size == 0:
        return {"rms": None, "p05": None, "p50": None, "p95": None, "p99_abs": None}
    return {
        "rms": float(np.sqrt(np.mean(fin * fin))),
        "p05": float(np.percentile(fin, 5.0)),
        "p50": float(np.percentile(fin, 50.0)),
        "p95": float(np.percentile(fin, 95.0)),
        "p99_abs": float(np.percentile(np.abs(fin), 99.0)),
    }


# ---------------------------------------------------------------------------
# Stage 2: Same-Worker Matched Timing
# ---------------------------------------------------------------------------

def aggregate_stage2_timing(results_root: Path) -> dict[str, Any]:
    path = results_root / "stage2_timing" / "timing_matched.json"
    d = _load_json(path)
    if d is None or d.get("status") != "ok":
        return {"complete": False, "missing": [str(path)]}
    return {"complete": True, "source_json": str(path), **d}


# ---------------------------------------------------------------------------
# Stage 3: Single-Factor A0..A5 Ablation
# ---------------------------------------------------------------------------

def aggregate_stage3_ablation(results_root: Path) -> dict[str, Any]:
    st3_root = results_root / "stage3_ablation"
    missing: list[str] = []
    arm_ids = [a["arm_id"] for a in ABLATION_LADDER]
    arm_streams: dict[str, dict[str, np.ndarray]] = {}
    arm_cfgs: dict[str, Any] = {}

    for arm_id in arm_ids:
        chunks: list[dict[str, np.ndarray]] = []
        for dsid in ("100047", "100048"):
            sdir = st3_root / arm_id / f"ds{dsid}"
            sj = _load_json(sdir / "summary.json")
            npz_p = sdir / "shard_v1.npz"
            if sj is None or sj.get("status") != "ok" or not npz_p.is_file():
                missing.append(f"stage3_ablation/{arm_id}/ds{dsid}")
                continue
            if sj.get("ablation_applied_config") is not None:
                arm_cfgs[arm_id] = sj["ablation_applied_config"]
            with np.load(npz_p) as z:
                chunks.append({k: z[k] for k in z.files})
        if len(chunks) == 2:
            keys = chunks[0].keys()
            merged = {k: np.concatenate([c[k] for c in chunks]) for k in keys}
            _check_unique_event_keys(merged["dataset_id"], merged["source_entry"], f"stage3:{arm_id}")
            arm_streams[arm_id] = merged

    if missing or len(arm_streams) != len(arm_ids):
        return {"complete": False, "missing_shards": missing, "available_arms": sorted(arm_streams.keys())}

    ref = arm_streams["A0_master"]
    for arm_id in arm_ids[1:]:
        cur = arm_streams[arm_id]
        for k in ("dataset_id", "source_entry", "event_id", "primary_bc"):
            if not np.array_equal(cur[k], ref[k]):
                raise RuntimeError(f"Stage 3 alignment mismatch on {k} for {arm_id}")
        dp = float(np.max(np.abs(cur["p_gen_mev"] - ref["p_gen_mev"])))
        if dp >= MAX_ALIGN_DP_MEV:
            raise RuntimeError(f"Stage 3 |Delta p_gen|={dp} MeV in {arm_id}")

    p_gen_gev = ref["p_gen_mev"] * 1.0e-3
    q_true = ref["q_true"]
    m_1tev = p_gen_gev >= 1000.0
    m_ctrl500 = ref["source_entry"] < 250  # 250 evts of 100047 + 250 evts of 100048
    m_ctrl500_1tev = m_ctrl500 & m_1tev

    base_fwd_pass = ref["fwd_prl_pass"].astype(bool)
    base_bwd_pass = ref["bwd_prl_pass"].astype(bool)

    rng = np.random.default_rng(20261222)
    ladder_summary: dict[str, Any] = {}
    for arm_spec in ABLATION_LADDER:
        arm_id = arm_spec["arm_id"]
        st = arm_streams[arm_id]

        def _eval_subset(mask: np.ndarray, pfx: str, base_p: np.ndarray) -> dict[str, Any]:
            p_cur = st[f"{pfx}_prl_pass"].astype(bool)
            q_cur = st[f"{pfx}_prl_q"]
            p0_cur = st[f"{pfx}_prl_p0_gev"]
            m_acc = mask & p_cur
            m_base = mask & base_p
            gained = int(np.sum(m_acc & ~m_base))
            lost = int(np.sum(m_base & ~m_acc))
            n_acc = int(np.sum(m_acc))
            n_wrong = int(np.sum(m_acc & (q_cur != q_true)))
            n_right = n_acc - n_wrong
            res, fin = compute_signed_qop_residual_from_qp(q_true, p_gen_gev, q_cur, p0_cur)
            r_fin = res[m_acc & fin]
            iqr68 = compute_iqr68_stats(r_fin, n_boot=500, rng=rng)
            c2_acc = st[f"{pfx}_cand_chi2_ndof"][m_acc]
            c2_fin = c2_acc[np.isfinite(c2_acc)]
            return {
                "n_eligible": int(np.sum(mask)),
                "n_prl_pass": n_acc,
                "n_prl_right_charge": n_right,
                "n_wrong_charge": n_wrong,
                "wrong_charge_rate": (n_wrong / n_acc) if n_acc > 0 else 0.0,
                "gained_vs_A0": gained,
                "lost_vs_A0": lost,
                "net_delta_vs_A0": gained - lost,
                "binomial_p_vs_A0": _exact_binomial_p(gained, lost),
                "lost_with_chi2_gt_25": int(np.sum(m_base & ~m_acc & (st[f"{pfx}_cand_chi2_ndof"] > 25.0))),
                "iqr68_qop": iqr68["val"],
                "median_chi2_ndof": float(np.median(c2_fin)) if c2_fin.size else None,
            }

        ladder_summary[arm_id] = {
            "label": arm_spec["label"],
            "description": arm_spec["description"],
            "applied_config": arm_cfgs.get(arm_id),
            "full_5k_ge_1TeV_fwd": _eval_subset(m_1tev, "fwd", base_fwd_pass),
            "full_5k_ge_1TeV_bwd": _eval_subset(m_1tev, "bwd", base_bwd_pass),
            "control_500_all_fwd": _eval_subset(m_ctrl500, "fwd", base_fwd_pass),
            "control_500_ge_1TeV_fwd": _eval_subset(m_ctrl500_1tev, "fwd", base_fwd_pass),
        }

    # Build exact per-event table for ALL 30 frozen Round-1 discordant events
    index_lookup = {
        (int(ref["dataset_id"][i]), int(ref["source_entry"][i])): i
        for i in range(len(ref["dataset_id"]))
    }
    disc_rows: list[dict[str, Any]] = []
    disc_recovery: dict[str, dict[str, int]] = {
        arm_id: {"r1_lost_24_recovered": 0, "r1_gained_6_kept": 0} for arm_id in arm_ids
    }
    for ev_spec in DISCORDANT_30_EVENTS:
        key = (int(ev_spec["dataset_id"]), int(ev_spec["source_entry"]))
        idx = index_lookup[key]
        row: dict[str, Any] = {
            "tag": ev_spec["tag"],
            "r1_kind": ev_spec["r1_kind"],
            "dataset_id": int(ev_spec["dataset_id"]),
            "source_entry": int(ev_spec["source_entry"]),
            "event_id": int(ref["event_id"][idx]),
            "p_gen_GeV": round(float(p_gen_gev[idx]), 2),
            "q_true": int(q_true[idx]),
            "arms": {},
        }
        for arm_id in arm_ids:
            st = arm_streams[arm_id]
            passed = bool(st["fwd_prl_pass"][idx])
            c2 = float(st["fwd_cand_chi2_ndof"][idx])
            p0 = float(st["fwd_cand_p0_gev"][idx])
            row["arms"][arm_id] = {
                "prl_pass": passed,
                "q_rec": int(st["fwd_cand_q"][idx]),
                "right_charge": bool(passed and int(st["fwd_prl_q"][idx]) == int(q_true[idx])),
                "fail_reason": CUT_FAIL_CODES[int(st["fwd_fail_code"][idx])],
                "long_tracks": int(st["fwd_long_tracks"][idx]),
                "n_meas": int(st["fwd_cand_n_meas"][idx]),
                "chi2_ndof": round(c2, 3) if math.isfinite(c2) else None,
                "p0_GeV": round(p0, 2) if math.isfinite(p0) else None,
            }
            if ev_spec["r1_kind"] == "lost" and passed:
                disc_recovery[arm_id]["r1_lost_24_recovered"] += 1
            elif ev_spec["r1_kind"] == "gained" and passed:
                disc_recovery[arm_id]["r1_gained_6_kept"] += 1
        disc_rows.append(row)

    ablation_payload = {
        "complete": True,
        "schema_version": "mr523_round2_stage3_ablation_v1",
        "final_sha": FINAL_SHA,
        "master_sha": MASTER_SHA,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "n_events_total": int(len(ref["event_id"])),
        "n_events_ge_1TeV": int(np.sum(m_1tev)),
        "n_events_control_500": int(np.sum(m_ctrl500)),
        "arm_order": arm_ids,
        "ladder": ladder_summary,
        "discordant_30_recovery": disc_recovery,
    }
    atomic_write_json(st3_root / "ablation_summary.json", ablation_payload)
    atomic_write_json(
        st3_root / "discordant_30_events.json",
        {"schema_version": "mr523_round2_discordant_30_v1", "events": disc_rows},
    )

    # Write flat CSV table for quick visual inspection
    csv_path = st3_root / "discordant_30_events.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as cf:
        fieldnames = ["tag", "r1_kind", "dataset_id", "source_entry", "event_id", "p_gen_GeV", "q_true"]
        for aid in arm_ids:
            fieldnames.extend([f"{aid}_pass", f"{aid}_chi2", f"{aid}_fail"])
        writer = csv.DictWriter(cf, fieldnames=fieldnames)
        writer.writeheader()
        for r in disc_rows:
            flat = {k: r[k] for k in ("tag", "r1_kind", "dataset_id", "source_entry", "event_id", "p_gen_GeV", "q_true")}
            for aid in arm_ids:
                ar = r["arms"][aid]
                flat[f"{aid}_pass"] = int(ar["prl_pass"])
                flat[f"{aid}_chi2"] = "" if ar["chi2_ndof"] is None else ar["chi2_ndof"]
                flat[f"{aid}_fail"] = ar["fail_reason"]
            writer.writerow(flat)

    ablation_payload["discordant_30_rows"] = disc_rows
    return ablation_payload


# ---------------------------------------------------------------------------
# Stage 4 V1: Full 5-Arm 3-Station Physics Matrix (5,000 events)
# ---------------------------------------------------------------------------

def aggregate_stage4_v1(results_root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    v1_root = results_root / "stage4_v1_3st"
    missing_shards: list[str] = []
    arm_streams: dict[str, dict[str, np.ndarray]] = {}
    arm_summaries: dict[str, list[dict[str, Any]]] = {}

    for arm in ALL_FIVE_ARMS:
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
                    missing_shards.append(f"stage4_v1_3st/{arm}/ds{dsid}_s{s_idx:02d}")
                    continue
                arm_summaries[arm].append(sj)
                with np.load(npz_p) as z:
                    chunks.append({k: z[k] for k in z.files})
        if chunks:
            keys = chunks[0].keys()
            merged = {k: np.concatenate([c[k] for c in chunks]) for k in keys}
            _check_unique_event_keys(merged["dataset_id"], merged["source_entry"], f"v1:{arm}")
            arm_streams[arm] = merged

    if missing_shards or len(arm_streams) != len(ALL_FIVE_ARMS):
        return {"complete": False, "missing_shards": missing_shards, "available_arms": sorted(arm_streams.keys())}, {}

    ref = arm_streams["master"]
    n_total = int(len(ref["event_id"]))
    max_dp = 0.0
    for arm in ALL_FIVE_ARMS[1:]:
        cur = arm_streams[arm]
        for k in ("dataset_id", "source_entry", "event_id", "primary_bc"):
            if not np.array_equal(cur[k], ref[k]):
                raise RuntimeError(f"Stage 4 V1 alignment mismatch on {k} in {arm}")
        dp = float(np.max(np.abs(cur["p_gen_mev"] - ref["p_gen_mev"])))
        max_dp = max(max_dp, dp)
        if dp >= MAX_ALIGN_DP_MEV:
            raise RuntimeError(f"Stage 4 V1 |Delta p_gen|={dp} MeV in {arm}")

    q_true_all = ref["q_true"]
    p_gen_gev_all = ref["p_gen_mev"] * 1.0e-3
    rng = np.random.default_rng(20261222)

    metrics: dict[str, Any] = {}
    plot_cache: dict[str, Any] = {"p_gen_gev": p_gen_gev_all, "q_true": q_true_all, "arms": {}}

    for arm in ALL_FIVE_ARMS:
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
        plot_cache["arms"][arm] = {}

        arm_cols: dict[str, Any] = {}
        for col_key, pfx in (("3st_bwd", "bwd"), ("3st_fwd", "fwd")):
            prl_pass = st[f"{pfx}_prl_pass"].astype(bool)
            prl_q = st[f"{pfx}_prl_q"]
            prl_p0 = st[f"{pfx}_prl_p0_gev"]
            c2_all = st[f"{pfx}_cand_chi2_ndof"]
            res_all, fin_all = compute_signed_qop_residual_from_qp(q_true_all, p_gen_gev_all, prl_q, prl_p0)

            plot_cache["arms"][arm][col_key] = {
                "prl_pass": prl_pass,
                "prl_q": prl_q,
                "res_qop": res_all,
                "fin_qop": fin_all,
                "chi2_ndof": c2_all,
            }

            slices_out: dict[str, Any] = {}
            for s_name, p_lo, p_hi in V1_SLICES:
                s_mask = (p_gen_gev_all >= p_lo) if math.isinf(p_hi) else ((p_gen_gev_all >= p_lo) & (p_gen_gev_all < p_hi))
                m = s_mask & prl_pass
                m_fin = m & fin_all
                r_fin = res_all[m_fin]
                iqr68 = compute_iqr68_stats(r_fin, n_boot=2000, rng=rng)
                gauss = fit_truncated_poisson_gaussian(r_fin, include_brem_asym=False, n_boot=500, rng=rng)
                misid = compute_charge_misid_stats(q_true_all[m], prl_q[m])
                n_good = int(np.sum(m))
                n_wrong = int(misid["k"])
                c2_fin = c2_all[m][np.isfinite(c2_all[m])]
                slices_out[s_name] = {
                    "p_lo_GeV": p_lo,
                    "p_hi_GeV": None if math.isinf(p_hi) else p_hi,
                    "n_events_in_slice": int(np.sum(s_mask)),
                    "n_prl_good": n_good,
                    "n_prl_right_charge": n_good - n_wrong,
                    "n_finite_qop": int(np.sum(m_fin)),
                    "iqr68": iqr68,
                    "gauss_fit": gauss,
                    "tails": _tail_stats(r_fin),
                    "charge_misid": misid,
                    "chi2_ndof_median": float(np.median(c2_fin)) if c2_fin.size else None,
                    "chi2_ndof_p95": float(np.percentile(c2_fin, 95.0)) if c2_fin.size else None,
                }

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
            fail_codes = st[f"{pfx}_fail_code"]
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
                "cut_fail_breakdown_all": {name: int(np.sum(fail_codes == idx)) for idx, name in enumerate(CUT_FAIL_CODES)},
                "extrapolation_closure": extrap_merged,
                "n_prop_err_events": int(np.sum(st[f"{pfx}_prop_err"] != 0)),
            }

        metrics[arm] = {
            "ckf_counters": ckf_merged,
            "total_reco_overlap_errors": total_reco_overlaps,
            "total_ntup_overlap_errors": total_ntup_overlaps,
            "total_fatal": total_fatal,
            "collections": arm_cols,
        }

    # Paired comparisons of ALL 4 candidate arms vs master (plus rot vs unrot controls)
    pair_specs = (
        ("cand_unrot_legacy_vs_master", "cand_unrot_legacy", "master"),
        ("cand_rot_legacy_vs_master", "cand_rot_legacy", "master"),
        ("cand_unrot_tuned_vs_master", "cand_unrot_tuned", "master"),
        ("cand_rot_tuned_vs_master", "cand_rot_tuned", "master"),
        ("cand_rot_legacy_vs_cand_unrot_legacy", "cand_rot_legacy", "cand_unrot_legacy"),
        ("cand_rot_tuned_vs_cand_unrot_tuned", "cand_rot_tuned", "cand_unrot_tuned"),
    )
    paired: dict[str, Any] = {}
    for pname, arm_num, arm_den in pair_specs:
        paired[pname] = {}
        for col_key, pfx in (("3st_bwd", "bwd"), ("3st_fwd", "fwd")):
            paired[pname][col_key] = {}
            st_num, st_den = arm_streams[arm_num], arm_streams[arm_den]
            p_num = st_num[f"{pfx}_prl_pass"].astype(bool)
            p_den = st_den[f"{pfx}_prl_pass"].astype(bool)
            q_num = st_num[f"{pfx}_prl_q"]
            q_den = st_den[f"{pfx}_prl_q"]
            for s_name, p_lo, p_hi in V1_SLICES:
                s_mask = (p_gen_gev_all >= p_lo) if math.isinf(p_hi) else ((p_gen_gev_all >= p_lo) & (p_gen_gev_all < p_hi))
                p_vals = p_gen_gev_all[s_mask]
                p_ctr = float(np.mean(p_vals)) if p_vals.size else p_lo
                p_mis = compute_paired_misid_ratio(
                    q_true_all, p_num, q_num, p_den, q_den, s_mask,
                    bin_key=s_name, p_lo_gev=p_lo, p_hi_gev=5000.0 if math.isinf(p_hi) else p_hi, p_center_gev=p_ctr,
                )
                m_num = metrics[arm_num]["collections"][col_key]["slices"][s_name]
                m_den = metrics[arm_den]["collections"][col_key]["slices"][s_name]
                iqr_n, iqr_d = m_num["iqr68"]["val"], m_den["iqr68"]["val"]
                iqr_fac = (float(iqr_d) / float(iqr_n)) if (iqr_n and iqr_d and iqr_n > 0.0) else None
                gained = int(np.sum(s_mask & p_num & ~p_den))
                lost = int(np.sum(s_mask & ~p_num & p_den))
                paired[pname][col_key][s_name] = {
                    "gained": gained,
                    "lost": lost,
                    "net_delta": gained - lost,
                    "binomial_p": _exact_binomial_p(gained, lost),
                    "iqr68_improvement_factor": iqr_fac,
                    "paired_misid": p_mis,
                }

    out = {
        "complete": True,
        "n_events_total": n_total,
        "max_align_dp_mev": max_dp,
        "arms": metrics,
        "paired": paired,
    }
    return out, plot_cache


# ---------------------------------------------------------------------------
# Stage 4 V2: Full 5-Arm 4-Station + 3-Station Physics Matrix (2,000 events)
# ---------------------------------------------------------------------------

def aggregate_stage4_v2(results_root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    v2_root = results_root / "stage4_v2_4st"
    missing: list[str] = []
    arm_streams: dict[str, dict[str, np.ndarray]] = {}
    arm_summaries: dict[str, list[dict[str, Any]]] = {}

    for arm in ALL_FIVE_ARMS:
        arm_summaries[arm] = []
        chunks: list[dict[str, np.ndarray]] = []
        for ds in V2_DATASETS:
            dsid = ds["dataset_id"]
            n_shards = int(ds["total_events"]) // int(ds["shard_size"])
            for s_idx in range(n_shards):
                sdir = v2_root / arm / f"ds{dsid}_s{s_idx:02d}"
                sj = _load_json(sdir / "summary.json")
                npz_p = sdir / "shard_v2.npz"
                if sj is None or sj.get("status") != "ok" or not npz_p.is_file():
                    missing.append(f"stage4_v2_4st/{arm}/ds{dsid}_s{s_idx:02d}")
                    continue
                arm_summaries[arm].append(sj)
                with np.load(npz_p) as z:
                    chunks.append({k: z[k] for k in z.files})
        if chunks:
            keys = chunks[0].keys()
            merged = {k: np.concatenate([c[k] for c in chunks]) for k in keys}
            _check_unique_event_keys(merged["dataset_id"], merged["source_entry"], f"v2:{arm}")
            arm_streams[arm] = merged

    if missing or len(arm_streams) != len(ALL_FIVE_ARMS):
        return {"complete": False, "missing_shards": missing, "available_arms": sorted(arm_streams.keys())}, {}

    ref = arm_streams["master"]
    n_total = int(len(ref["event_id"]))
    max_dp_v2 = 0.0
    for arm in ALL_FIVE_ARMS[1:]:
        cur = arm_streams[arm]
        for k in ("dataset_id", "source_entry", "event_id", "primary_bc"):
            if not np.array_equal(cur[k], ref[k]):
                raise RuntimeError(f"Stage 4 V2 alignment mismatch on {k} in {arm}")
        dp = float(np.max(np.abs(cur["p_gen_mev"] - ref["p_gen_mev"])))
        max_dp_v2 = max(max_dp_v2, dp)
        if dp >= MAX_ALIGN_DP_MEV:
            raise RuntimeError(f"Stage 4 V2 |Delta p_gen|={dp} MeV in {arm}")

    q_true_all = ref["q_true"]
    p_gen_gev_all = ref["p_gen_mev"] * 1.0e-3
    rng = np.random.default_rng(20261223)

    arms_out: dict[str, Any] = {}
    plot_cache: dict[str, Any] = {"p_gen_gev": p_gen_gev_all, "q_true": q_true_all, "arms": {}}
    for arm in ALL_FIVE_ARMS:
        st = arm_streams[arm]
        s_list = arm_summaries[arm]
        plot_cache["arms"][arm] = {}
        cols_out: dict[str, Any] = {}
        for col in ("4st_bwd", "4st_fwd", "3st_bwd", "3st_fwd"):
            prl_pass = st[f"{col}_prl_pass"].astype(bool)
            prl_q = st[f"{col}_prl_q"]
            prl_p0 = st[f"{col}_prl_p0_gev"]
            res_all, fin_all = compute_signed_qop_residual_from_qp(q_true_all, p_gen_gev_all, prl_q, prl_p0)
            plot_cache["arms"][arm][col] = {"prl_pass": prl_pass, "prl_q": prl_q, "res_qop": res_all, "fin_qop": fin_all}

            slices_out: dict[str, Any] = {}
            for s_name, p_lo, p_hi in (("all_momenta", 0.0, float("inf")), ("ge_1TeV", 1000.0, float("inf"))):
                s_mask = p_gen_gev_all >= p_lo
                m = s_mask & prl_pass
                m_fin = m & fin_all
                r_fin = res_all[m_fin]
                misid = compute_charge_misid_stats(q_true_all[m], prl_q[m])
                n_good = int(np.sum(m))
                slices_out[s_name] = {
                    "n_events_in_slice": int(np.sum(s_mask)),
                    "n_prl_good": n_good,
                    "n_prl_right_charge": n_good - int(misid["k"]),
                    "iqr68": compute_iqr68_stats(r_fin, n_boot=1000, rng=rng),
                    "tails": _tail_stats(r_fin),
                    "charge_misid": misid,
                }

            n_trk = sum(int(s["collections"][col]["n_total_tracks"]) for s in s_list)
            n_nh0 = sum(int(s["collections"][col]["n_tracks_nhit0_gt0"]) for s in s_list)
            n_ift_start = sum(int(s["collections"][col]["n_tracks_ift_start_z0"]) for s in s_list)
            up_sent = sum(
                int(s["collections"][col]["extrap_ift_start_tracks"][t]["sentinel_or_nan"])
                for s in s_list
                for t in ("VetoNu", "VetoStation1", "VetoStation2", "Trig")
            )
            cols_out[col] = {
                "n_total_tracks": n_trk,
                "n_tracks_nhit0_gt0": n_nh0,
                "frac_nhit0_gt0": (n_nh0 / n_trk) if n_trk else 0.0,
                "n_tracks_ift_start_z0": n_ift_start,
                "ift_upstream_sentinel_or_nan": up_sent,
                "slices": slices_out,
            }

        probes = [s["unbiased_residual_probe"] for s in s_list if s.get("unbiased_residual_probe")]
        arms_out[arm] = {
            "total_overlap_errors": sum(int(s["total_overlap_errors"]) for s in s_list),
            "ckf_counters": _sum_ckf_counters(s_list),
            "collections": cols_out,
            "unbiased_probes": probes,
        }

    return {"complete": True, "n_events_total": n_total, "max_align_dp_mev": max_dp_v2, "arms": arms_out}, plot_cache


# ---------------------------------------------------------------------------
# Stage 5: 5A AthenaMT Determinism, 5B V3 Cross-Frame + Indexing, 5C V5 Writers
# ---------------------------------------------------------------------------

def aggregate_stage5_mt(results_root: Path) -> dict[str, Any]:
    mt_root = results_root / "stage5_mt"
    missing: list[str] = []
    by_arm: dict[str, Any] = {}
    for arm in STAGE5_MT_ARMS:
        sj = _load_json(mt_root / arm / "summary.json")
        if sj is None or sj.get("status") != "ok":
            missing.append(f"stage5_mt/{arm}")
            continue
        by_arm[arm] = sj
    if missing:
        return {"complete": False, "missing": missing, "by_arm": by_arm}
    all_pass = all(bool(by_arm[a]["deterministic_pass"]) for a in STAGE5_MT_ARMS)
    return {"complete": True, "all_deterministic_pass": all_pass, "by_arm": by_arm}


def aggregate_stage5_mt_isolated(results_root: Path) -> dict[str, Any]:
    path = results_root / "stage5_mt_isolated" / "mt_isolated_summary.json"
    d = _load_json(path)
    if d is None or d.get("status") != "ok":
        return {"complete": False, "missing": [str(path)]}
    return {"complete": True, "source_json": str(path), **d}


def aggregate_stage5_v3(results_root: Path) -> dict[str, Any]:
    v3_root = results_root / "stage5_v3"
    missing: list[str] = []
    by_ds: dict[str, Any] = {}
    for ds in V3_DATASETS:
        dsid = ds["dataset_id"]
        sj = _load_json(v3_root / f"ds{dsid}" / "summary.json")
        if sj is None or sj.get("status") != "ok":
            missing.append(f"stage5_v3/ds{dsid}")
            continue
        by_ds[dsid] = sj
    if missing:
        return {"complete": False, "missing": missing, "by_dataset": by_ds}
    all_gates = all(all(by_ds[d["dataset_id"]]["gates"].values()) for d in V3_DATASETS)
    return {"complete": True, "all_gates_passed": all_gates, "by_dataset": by_ds}


def aggregate_stage5_v5(results_root: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    v5_root = results_root / "stage5_v5"
    missing: list[str] = []
    by_arm: dict[str, Any] = {}
    plot_cache: dict[str, dict[str, np.ndarray]] = {}

    for arm in V5_ARMS:
        ds_recs: dict[str, Any] = {}
        npz_chunks: list[dict[str, np.ndarray]] = []
        for ds in V5_DATASETS:
            dsid = ds["dataset_id"]
            sdir = v5_root / arm / f"ds{dsid}"
            sj = _load_json(sdir / "summary.json")
            npz_p = sdir / "v5_residuals.npz"
            if sj is None or sj.get("status") != "ok" or not npz_p.is_file():
                missing.append(f"stage5_v5/{arm}/ds{dsid}")
                continue
            ds_recs[dsid] = sj
            with np.load(npz_p) as z:
                npz_chunks.append({k: z[k] for k in z.files})
        if len(ds_recs) == len(V5_DATASETS):
            all_keys = sorted({k for c in npz_chunks for k in c.keys()})
            plot_cache[arm] = {
                k: np.concatenate([c[k] for c in npz_chunks if k in c]) for k in all_keys
            }
            all_gates = {
                g: all(bool(ds_recs[d["dataset_id"]]["gates"][g]) for d in V5_DATASETS)
                for g in next(iter(ds_recs.values()))["gates"].keys()
            }
            max_time_err = max(
                (
                    ds_recs[d["dataset_id"]]["streams"][s]["states"]["state_types"][st]["time_unit_closure"]["max_abs_res_eT_closure_err_mm"] or 0.0
                    for d in V5_DATASETS
                    for s in ("3st_fwd", "3st_bwd")
                    for st in ("ePredicted", "eFiltered", "eSmoothed", "eUnbiased")
                ),
                default=0.0,
            )
            max_sum_time_err = max(
                (
                    ds_recs[d["dataset_id"]]["streams"][s]["summary"]["time_unit_closure"]["max_abs_res_eT_fit_closure_err_mm"] or 0.0
                    for d in V5_DATASETS
                    for s in ("3st_fwd", "3st_bwd")
                ),
                default=0.0,
            )
            by_arm[arm] = {
                "n_events_total": sum(int(d["nevents"]) for d in V5_DATASETS),
                "gates": all_gates,
                "all_gates_passed": all(all_gates.values()),
                "max_states_res_eT_closure_err_mm": max_time_err,
                "max_summary_res_eT_fit_closure_err_mm": max_sum_time_err,
                "by_dataset": ds_recs,
            }

    if missing or len(by_arm) != len(V5_ARMS):
        return {"complete": False, "missing": missing, "by_arm": by_arm}, plot_cache
    return {
        "complete": True,
        "all_gates_passed": all(by_arm[a]["all_gates_passed"] for a in V5_ARMS),
        "by_arm": by_arm,
    }, plot_cache


# ---------------------------------------------------------------------------
# English Publication Figures (PNG + individual PDF + multi-page PDF + bin_counts.json)
# ---------------------------------------------------------------------------

def _save_fig(fig: plt.Figure, fig_dir: Path, stem: str, pdf_pages: PdfPages) -> dict[str, str]:
    png_p = fig_dir / f"{stem}.png"
    pdf_p = fig_dir / f"{stem}.pdf"
    fig.savefig(png_p, dpi=180, bbox_inches="tight")
    fig.savefig(pdf_p, bbox_inches="tight")
    pdf_pages.savefig(fig, bbox_inches="tight")
    plt.close(fig)
    return {"png": str(png_p), "pdf": str(pdf_p)}


def generate_figures(
    *,
    stage2: dict[str, Any],
    stage3: dict[str, Any],
    stage4_v1: dict[str, Any],
    v1_cache: dict[str, Any],
    stage4_v2: dict[str, Any],
    v2_cache: dict[str, Any],
    stage5_v5: dict[str, Any],
    v5_cache: dict[str, Any],
    fig_dir: Path,
) -> tuple[dict[str, dict[str, str]], dict[str, Any]]:
    fig_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 10, "axes.grid": True, "grid.alpha": 0.25})
    saved: dict[str, dict[str, str]] = {}
    bin_counts: dict[str, Any] = {}
    multipage_pdf = fig_dir / "mr523_round2_figures.pdf"

    with PdfPages(multipage_pdf) as pdf:
        # Fig 1: Stage 2 Same-Worker Matched Timing
        if stage2.get("complete"):
            fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
            x = np.arange(len(ALL_FIVE_ARMS))
            labels = [ARM_SHORT[a] for a in ALL_FIVE_ARMS]
            colors = [ARM_COLORS[a] for a in ALL_FIVE_ARMS]

            cpu_med = [stage2["by_arm"][a]["warm_cpu_ms_per_evt"]["median"] or 0.0 for a in ALL_FIVE_ARMS]
            cpu_std = [stage2["by_arm"][a]["warm_cpu_ms_per_evt"]["std"] or 0.0 for a in ALL_FIVE_ARMS]
            evl_med = [stage2["by_arm"][a]["warm_event_loop_ms_per_evt"]["median"] or 0.0 for a in ALL_FIVE_ARMS]
            axes[0].bar(x - 0.18, cpu_med, width=0.35, yerr=cpu_std, capsize=3, color=colors, alpha=0.85, label="Total CPU / evt (warm med)")
            axes[0].bar(x + 0.18, evl_med, width=0.35, color=colors, alpha=0.45, hatch="//", edgecolor="black", label="Event-loop wall / evt")
            axes[0].set_xticks(x)
            axes[0].set_xticklabels(labels, rotation=18, ha="right")
            axes[0].set_ylabel("Time per event [ms/evt]")
            top_y = max(c + s for c, s in zip(cpu_med, cpu_std))
            axes[0].set_ylim(0.0, top_y * 1.24)
            axes[0].set_title(f"Same-Worker Matched Timing (5 warm rounds, {stage2.get('nevents', 100)} evts)")
            axes[0].legend(loc="upper right", fontsize=8, framealpha=0.92)

            p50 = [stage2["by_arm"][a]["perevent_tails"]["p50_ms"] or 0.0 for a in ALL_FIVE_ARMS]
            p95 = [stage2["by_arm"][a]["perevent_tails"]["p95_ms"] or 0.0 for a in ALL_FIVE_ARMS]
            p99 = [stage2["by_arm"][a]["perevent_tails"]["p99_ms"] or 0.0 for a in ALL_FIVE_ARMS]
            axes[1].plot(x, p50, "o-", label="p50 [ms/evt]", color="#1B9E77")
            axes[1].plot(x, p95, "s-", label="p95 [ms/evt]", color="#D95F02")
            axes[1].plot(x, p99, "^-", label="p99 [ms/evt]", color="#7570B3")
            axes[1].set_xticks(x)
            axes[1].set_xticklabels(labels, rotation=18, ha="right")
            axes[1].set_ylabel("Per-event wall time [ms]")
            axes[1].set_title(f"Per-Event Wall Tails ({stage2.get('host_info', {}).get('cpu_model', 'EL9 worker')})")
            axes[1].legend(fontsize=8)
            fig.suptitle(f"MR !523 Round-2 Stage 2: Same-Worker Timing ({FINAL_SHA[:8]} vs {MASTER_SHA[:8]})", y=1.02)
            saved["fig01_stage2_matched_timing"] = _save_fig(fig, fig_dir, "fig01_stage2_matched_timing", pdf)

        # Fig 2: Stage 3 A0..A5 Ablation Ladder & 30 Discordant Events
        if stage3.get("complete"):
            arm_ids = stage3["arm_order"]
            fig, axes = plt.subplots(1, 2, figsize=(14, 5.2))
            x = np.arange(len(arm_ids))
            y_raw = [stage3["ladder"][a]["full_5k_ge_1TeV_fwd"]["n_prl_pass"] for a in arm_ids]
            y_right = [stage3["ladder"][a]["full_5k_ge_1TeV_fwd"]["n_prl_right_charge"] for a in arm_ids]
            y_wrong = [stage3["ladder"][a]["full_5k_ge_1TeV_fwd"]["n_wrong_charge"] for a in arm_ids]
            b1 = axes[0].bar(x - 0.18, y_raw, width=0.36, color="#2B5C8F", alpha=0.8, label="Raw PRL pass (p >= 1 TeV fwd)")
            b2 = axes[0].bar(x + 0.18, y_right, width=0.36, color="#1B9E77", alpha=0.85, label="Right-charge PRL pass")
            axes[0].set_xticks(x)
            axes[0].set_xticklabels([a.split("_", 1)[0] for a in arm_ids], rotation=0)
            axes[0].set_ylabel(f"Accepted events (out of {stage3['n_events_ge_1TeV']:,} >= 1 TeV)")
            axes[0].set_ylim(min(y_right) - 45, max(y_raw) + 55)
            axes[0].set_title("Single-Factor A0..A5 Yield & Right-Charge Attribution")
            ax0_r = axes[0].twinx()
            l1 = ax0_r.plot(x, y_wrong, "D--", color="#D95F02", label="Wrong-charge count")
            ax0_r.set_ylabel("Wrong-charge events", color="#D95F02")
            ax0_r.set_ylim(-5, max(y_wrong) * 1.25)
            handles = [b1, b2, l1[0]]
            lbls = [h.get_label() for h in handles]
            axes[0].legend(handles, lbls, loc="upper right", fontsize=8, framealpha=0.92)

            # 30-event pass/fail heatmap
            rows = stage3.get("discordant_30_rows", [])
            if rows:
                mat = np.array([[1 if r["arms"][a]["prl_pass"] else 0 for a in arm_ids] for r in rows])
                axes[1].imshow(mat, aspect="auto", cmap="RdYlGn", vmin=0, vmax=1)
                axes[1].set_xticks(x)
                axes[1].set_xticklabels([a.split("_", 1)[0] for a in arm_ids], fontsize=8)
                axes[1].set_yticks(np.arange(len(rows)))
                axes[1].set_yticklabels([r["tag"] for r in rows], fontsize=6.5)
                axes[1].set_title("30 Round-1 Discordant Events (Green=Pass, Red=Fail)")
            fig.suptitle("MR !523 Round-2 Stage 3: Single-Factor A0..A5 Ablation (3-st Forward, MC24 100047+100048)", y=1.02)
            saved["fig02_stage3_ablation_ladder"] = _save_fig(fig, fig_dir, "fig02_stage3_ablation_ladder", pdf)

        # Fig 3: Stage 4 V1 3-Station >= 1 TeV Dimensionless Signed q/p Residuals (All 5 Arms)
        if stage4_v1.get("complete") and v1_cache:
            fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.0))
            edges = np.linspace(-1.5, 1.5, 61)
            bin_counts["fig03_v1_qop_1TeV"] = {"edges": edges.tolist(), "arms": {}}
            m_1tev = v1_cache["p_gen_gev"] >= 1000.0
            for ax, col_key, title in zip(axes, ("3st_fwd", "3st_bwd"), ("3-Station Forward (p_gen >= 1 TeV)", "3-Station Backward (p_gen >= 1 TeV)")):
                bin_counts["fig03_v1_qop_1TeV"]["arms"][col_key] = {}
                for arm in ALL_FIVE_ARMS:
                    ac = v1_cache["arms"][arm][col_key]
                    vals = ac["res_qop"][m_1tev & ac["prl_pass"] & ac["fin_qop"]]
                    h, _ = np.histogram(vals, bins=edges)
                    bin_counts["fig03_v1_qop_1TeV"]["arms"][col_key][arm] = {
                        "counts": h.tolist(),
                        "entries": int(vals.size),
                        "underflow": int(np.sum(vals < edges[0])),
                        "overflow": int(np.sum(vals >= edges[-1])),
                    }
                    iqr_v = stage4_v1["arms"][arm]["collections"][col_key]["slices"]["ge_1TeV"]["iqr68"]["val"]
                    lbl = f"{ARM_SHORT[arm]} (N={vals.size}, IQR68={iqr_v:.3f})" if iqr_v else ARM_SHORT[arm]
                    ax.hist(vals, bins=edges, histtype="step", linewidth=1.8, color=ARM_COLORS[arm], label=lbl)
                ax.set_xlabel(r"Signed Curvature Residual $r_{q/p} = q_{\mathrm{true}} p_{\mathrm{gen}} (q/p)_{\mathrm{reco}} - 1$")
                ax.set_ylabel("Tracks / bin")
                ax.set_ylim(0.0, ax.get_ylim()[1] * 1.28)
                ax.set_title(title)
                ax.legend(loc="upper right", fontsize=7.5, framealpha=0.92)
            fig.suptitle("MR !523 Round-2 Stage 4 V1: 3-Station Signed Curvature Residuals (5,000 aligned MC24 events, Physical FASER frame)", y=1.02)
            saved["fig03_stage4_v1_qop_residuals_1TeV"] = _save_fig(fig, fig_dir, "fig03_stage4_v1_qop_residuals_1TeV", pdf)

            # Fig 4: Charge Mis-ID vs Momentum & chi2/ndof (All 5 Arms)
            fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.8))
            mom_bins = ("100_300", "300_1000", "1000_5000")
            x_m = np.arange(len(mom_bins))
            for arm in ALL_FIVE_ARMS:
                rates = [100.0 * (stage4_v1["arms"][arm]["collections"]["3st_fwd"]["slices"][b]["charge_misid"]["rate"] or 0.0) for b in mom_bins]
                axes[0].plot(x_m, rates, "o-", linewidth=2.0, color=ARM_COLORS[arm], label=ARM_SHORT[arm])
            axes[0].set_xticks(x_m)
            axes[0].set_xticklabels(["100-300 GeV", "300-1000 GeV", "1-5 TeV"])
            axes[0].set_ylabel("Wrong-charge rate [%]")
            axes[0].set_title("3-Station Forward Wrong-Charge Rate vs Truth Momentum")
            axes[0].legend(fontsize=8)

            c2_edges = np.linspace(0.0, 25.0, 51)
            bin_counts["fig04_v1_chi2_ndof_fwd"] = {"edges": c2_edges.tolist(), "arms": {}}
            for arm in ALL_FIVE_ARMS:
                ac = v1_cache["arms"][arm]["3st_fwd"]
                c2_v = ac["chi2_ndof"][m_1tev & ac["prl_pass"]]
                c2_v = c2_v[np.isfinite(c2_v)]
                h, _ = np.histogram(c2_v, bins=c2_edges)
                bin_counts["fig04_v1_chi2_ndof_fwd"]["arms"][arm] = h.tolist()
                axes[1].hist(c2_v, bins=c2_edges, histtype="step", linewidth=1.7, color=ARM_COLORS[arm], label=f"{ARM_SHORT[arm]} (med={np.median(c2_v):.2f})" if c2_v.size else ARM_SHORT[arm])
            axes[1].set_xlabel(r"Track $\chi^2/\mathrm{ndof}$ (PRL-selected, $p_{\mathrm{gen}} \geq 1$ TeV)")
            axes[1].set_ylabel("Tracks / bin")
            axes[1].set_title("3-Station Forward Track Fit Quality (5 Arms)")
            axes[1].legend(fontsize=8)
            fig.suptitle("MR !523 Round-2 Stage 4 V1: Charge Mis-ID & Fit Quality (MC24 100047+100048, FASERNU-04)", y=1.02)
            saved["fig04_stage4_v1_charge_misid_and_chi2"] = _save_fig(fig, fig_dir, "fig04_stage4_v1_charge_misid_and_chi2", pdf)

        # Fig 5: Stage 4 V2 4-Station Physics & IFT Closure (All 5 Arms)
        if stage4_v2.get("complete") and v2_cache:
            fig, axes = plt.subplots(1, 2, figsize=(13.5, 4.8))
            edges = np.linspace(-1.2, 1.2, 49)
            bin_counts["fig05_v2_4st_qop_1TeV"] = {"edges": edges.tolist(), "arms": {}}
            m_1tev = v2_cache["p_gen_gev"] >= 1000.0
            for arm in ALL_FIVE_ARMS:
                ac = v2_cache["arms"][arm]["4st_fwd"]
                vals = ac["res_qop"][m_1tev & ac["prl_pass"] & ac["fin_qop"]]
                h, _ = np.histogram(vals, bins=edges)
                bin_counts["fig05_v2_4st_qop_1TeV"]["arms"][arm] = h.tolist()
                iqr_v = stage4_v2["arms"][arm]["collections"]["4st_fwd"]["slices"]["ge_1TeV"]["iqr68"]["val"]
                lbl = f"{ARM_SHORT[arm]} (N={vals.size}, IQR68={iqr_v:.3f})" if iqr_v else ARM_SHORT[arm]
                axes[0].hist(vals, bins=edges, histtype="step", linewidth=1.8, color=ARM_COLORS[arm], label=lbl)
            axes[0].set_xlabel(r"Signed Curvature Residual $r_{q/p} = q_{\mathrm{true}} p_{\mathrm{gen}} (q/p)_{\mathrm{reco}} - 1$")
            axes[0].set_ylabel("Tracks / bin")
            axes[0].set_ylim(0.0, axes[0].get_ylim()[1] * 1.25)
            axes[0].set_title("4-Station Forward Signed Curvature Residuals (p_gen >= 1 TeV)")
            axes[0].legend(loc="upper right", fontsize=7.5, framealpha=0.92)

            x = np.arange(len(ALL_FIVE_ARMS))
            w_4fwd = [100.0 * (stage4_v2["arms"][a]["collections"]["4st_fwd"]["slices"]["ge_1TeV"]["charge_misid"]["rate"] or 0.0) for a in ALL_FIVE_ARMS]
            w_4bwd = [100.0 * (stage4_v2["arms"][a]["collections"]["4st_bwd"]["slices"]["ge_1TeV"]["charge_misid"]["rate"] or 0.0) for a in ALL_FIVE_ARMS]
            axes[1].bar(x - 0.18, w_4fwd, width=0.35, color="#2B5C8F", label="4-st Forward (>= 1 TeV)")
            axes[1].bar(x + 0.18, w_4bwd, width=0.35, color="#1B9E77", label="4-st Backward (>= 1 TeV)")
            for xi, (vf, vb) in enumerate(zip(w_4fwd, w_4bwd)):
                if vf == 0.0:
                    axes[1].text(xi - 0.18, 0.015, "0%", ha="center", va="bottom", fontsize=7.5, color="#2B5C8F")
                if vb == 0.0:
                    axes[1].text(xi + 0.18, 0.015, "0%", ha="center", va="bottom", fontsize=7.5, color="#1B9E77")
            axes[1].set_xticks(x)
            axes[1].set_xticklabels([ARM_SHORT[a] for a in ALL_FIVE_ARMS], rotation=18, ha="right")
            axes[1].set_ylabel("Wrong-charge rate [%]")
            axes[1].set_ylim(0.0, max(max(w_4fwd), max(w_4bwd), 0.1) * 1.20)
            axes[1].set_title("4-Station Wrong-Charge Rate (2,000 aligned MC24 events)")
            axes[1].legend(loc="upper left", fontsize=8, framealpha=0.92)
            fig.suptitle("MR !523 Round-2 Stage 4 V2: 4-Station IFT Physics Matrix (FASERNU-04, OFLCOND-FASER-06)", y=1.02)
            saved["fig05_stage4_v2_4st_physics"] = _save_fig(fig, fig_dir, "fig05_stage4_v2_4st_physics", pdf)

        # Fig 6: Stage 5C V5 Writers + §2.2 Time-Unit Closure
        if stage5_v5.get("complete") and v5_cache:
            fig, axes = plt.subplots(1, 3, figsize=(15.5, 4.6))
            q_edges = np.linspace(-0.02, 0.02, 81)
            phi_edges = np.linspace(-math.pi, math.pi, 65)
            bin_counts["fig06_v5_writers"] = {"qop_edges": q_edges.tolist(), "phi_edges": phi_edges.tolist(), "arms": {}}
            for arm in V5_ARMS:
                c = v5_cache[arm]
                q_pos = c.get("3st_fwd_res_eQOP_smt_pos", np.empty(0))
                q_neg = c.get("3st_fwd_res_eQOP_smt_neg", np.empty(0))
                r_phi = c.get("3st_fwd_res_ePHI_smt", np.empty(0))
                t_err = c.get("3st_fwd_res_eT_closure_err_smt", np.empty(0))
                hp, _ = np.histogram(q_pos, bins=q_edges)
                hn, _ = np.histogram(q_neg, bins=q_edges)
                hphi, _ = np.histogram(r_phi, bins=phi_edges)
                bin_counts["fig06_v5_writers"]["arms"][arm] = {"qop_pos": hp.tolist(), "qop_neg": hn.tolist(), "phi": hphi.tolist()}

                axes[0].hist(q_pos, bins=q_edges, histtype="step", linewidth=1.6, color=ARM_COLORS[arm], label=f"{ARM_SHORT[arm]} q>0")
                axes[0].hist(q_neg, bins=q_edges, histtype="step", linestyle="--", linewidth=1.4, color=ARM_COLORS[arm], label=f"{ARM_SHORT[arm]} q<0")
                axes[1].hist(r_phi, bins=phi_edges, histtype="step", linewidth=1.6, color=ARM_COLORS[arm], label=f"{ARM_SHORT[arm]} (N={len(r_phi)})")
                if t_err.size:
                    axes[2].hist(np.clip(t_err, 1e-7, 1e1), bins=np.logspace(-7, 0, 50), histtype="step", linewidth=1.7, color=ARM_COLORS[arm], label=f"{ARM_SHORT[arm]} (max={np.max(t_err):.2e} mm)")

            axes[0].set_xlabel(r"StatesWriter $\mathrm{res\_eQOP\_smt}$ [GeV$^{-1}$]")
            axes[0].set_ylabel("States / bin")
            axes[0].set_ylim(0.0, axes[0].get_ylim()[1] * 1.15)
            axes[0].set_title("q/p Unit Closure (1000x MeV^-1 -> GeV^-1)")
            axes[0].legend(loc="upper right", fontsize=7.5, framealpha=0.92)

            axes[1].set_xlabel(r"StatesWriter $\mathrm{res\_ePHI\_smt}$ [rad]")
            axes[1].set_ylabel("States / bin")
            axes[1].set_ylim(0.0, axes[1].get_ylim()[1] * 1.15)
            axes[1].set_title(r"Periodic $\Delta\phi \in [-\pi, +\pi]$")
            axes[1].legend(loc="upper right", fontsize=7.5, framealpha=0.92)

            axes[2].set_xscale("log")
            axes[2].set_xlabel(r"$|\mathrm{res\_eT\_smt} - (\mathrm{eT\_smt} - 299.792458 \cdot \mathrm{t\_eT})|$ [mm]")
            axes[2].set_ylabel("States / bin")
            axes[2].set_ylim(0.0, axes[2].get_ylim()[1] * 1.15)
            axes[2].set_title(r"§2.2 Time-Unit Closure ($t$ [ns] $\to$ $c\cdot t$ [mm])")
            axes[2].legend(loc="upper right", fontsize=7.5, framealpha=0.92)

            fig.suptitle("MR !523 Round-2 Stage 5C V5: Diagnostic Writers & Time-Unit Closure (200 MC24 events)", y=1.02)
            saved["fig06_stage5_v5_writers_and_time"] = _save_fig(fig, fig_dir, "fig06_stage5_v5_writers_and_time", pdf)

    saved["multipage_pdf"] = {"pdf": str(multipage_pdf)}
    return saved, bin_counts


def write_markdown_tables(summary: dict[str, Any], out_md: Path) -> None:
    lines: list[str] = [
        f"# MR !523 Round-2 Validation Summary Tables (`{FINAL_SHA[:8]}` vs `{MASTER_SHA[:8]}`)",
        "",
        f"- Generated UTC: `{summary['timestamp_utc']}`",
        "",
    ]

    st2 = summary.get("stage2_timing", {})
    if st2.get("complete"):
        lines.extend([
            "## Stage 2: Same-Worker Matched Timing (5 Warm Interleaved Rounds, 100 evts)",
            "",
            "| Arm | Warm Wall Med [s] | Startup Med [s] | EvLoop Med [s] | CPU [ms/evt] | Max RSS [MB] | p50 / p95 / p99 [ms/evt] |",
            "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ])
        for arm in ALL_FIVE_ARMS:
            ba = st2["by_arm"][arm]
            pe = ba["perevent_tails"]
            lines.append(
                f"| `{arm}` | {ba['warm_wall_s']['median']} | {ba['warm_startup_wall_s']['median']} | "
                f"{ba['warm_event_loop_wall_s']['median']} | {ba['warm_cpu_ms_per_evt']['median']} | "
                f"{ba['warm_max_rss_mb']['median']} | {pe['p50_ms']} / {pe['p95_ms']} / {pe['p99_ms']} |"
            )
        lines.append("")

    st3 = summary.get("stage3_ablation", {})
    if st3.get("complete"):
        lines.extend([
            "## Stage 3: Single-Factor A0..A5 Ablation (`p_gen >= 1 TeV`, 3-Station Forward)",
            "",
            "| Arm | Raw Pass | Right-Charge | Wrong-Charge | Gained / Lost vs A0 | Chi2>25 Lost | R1-Lost Recovered (/24) |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for aid in st3["arm_order"]:
            r = st3["ladder"][aid]["full_5k_ge_1TeV_fwd"]
            rec = st3["discordant_30_recovery"][aid]["r1_lost_24_recovered"]
            lines.append(
                f"| `{aid}` | {r['n_prl_pass']} | {r['n_prl_right_charge']} | {r['n_wrong_charge']} | "
                f"+{r['gained_vs_A0']} / -{r['lost_vs_A0']} | {r['lost_with_chi2_gt_25']} | {rec}/24 |"
            )
        lines.append("")

    st4_v1 = summary.get("stage4_v1_3st", {})
    if st4_v1.get("complete"):
        lines.extend([
            "## Stage 4 V1: Full 5-Arm 3-Station Matrix (`p_gen >= 1 TeV`, 5,000 Aligned Events)",
            "",
            "| Arm | Fwd Pass (Right-q) | Fwd Wrong-q (%) | Fwd IQR68 (dimless) | Bwd Pass (Right-q) | Bwd Wrong-q (%) | Bwd IQR68 (dimless) |",
            "| --- | --- | ---: | ---: | --- | ---: | ---: |",
        ])
        for arm in ALL_FIVE_ARMS:
            sf = st4_v1["arms"][arm]["collections"]["3st_fwd"]["slices"]["ge_1TeV"]
            sb = st4_v1["arms"][arm]["collections"]["3st_bwd"]["slices"]["ge_1TeV"]
            lines.append(
                f"| `{arm}` | {sf['n_prl_good']} ({sf['n_prl_right_charge']}) | "
                f"{sf['charge_misid']['k']} ({100*(sf['charge_misid']['rate'] or 0):.2f}%) | "
                f"{(sf['iqr68']['val'] or 0):.3f} | "
                f"{sb['n_prl_good']} ({sb['n_prl_right_charge']}) | "
                f"{sb['charge_misid']['k']} ({100*(sb['charge_misid']['rate'] or 0):.2f}%) | "
                f"{(sb['iqr68']['val'] or 0):.3f} |"
            )
        lines.append("")

    st4_v2 = summary.get("stage4_v2_4st", {})
    if st4_v2.get("complete"):
        lines.extend([
            "## Stage 4 V2: Full 5-Arm 4-Station IFT Matrix (`p_gen >= 1 TeV`, 2,000 Aligned Events)",
            "",
            "| Arm | 4st Fwd Pass (Right-q) | 4st Fwd Wrong-q | 4st Fwd IQR68 (dimless) | 4st Fwd nHit0>0 | IFT Upstream Sentinels | Overlaps |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ])
        for arm in ALL_FIVE_ARMS:
            c = st4_v2["arms"][arm]["collections"]["4st_fwd"]
            sf = c["slices"]["ge_1TeV"]
            lines.append(
                f"| `{arm}` | {sf['n_prl_good']} ({sf['n_prl_right_charge']}) | "
                f"{sf['charge_misid']['k']} | {(sf['iqr68']['val'] or 0):.3f} | "
                f"{c['n_tracks_nhit0_gt0']}/{c['n_total_tracks']} | {c['ift_upstream_sentinel_or_nan']} | "
                f"{st4_v2['arms'][arm]['total_overlap_errors']} |"
            )
        lines.append("")

    st5_iso = summary.get("stage5_mt_isolated", {})
    if st5_iso.get("complete"):
        up = st5_iso["stage_a_upstream_isolation"]
        m_res = st5_iso["stage_b_post_segment_master"]
        lines.extend([
            "## Stage 5A-bis: Isolated 200-Event AthenaMT Determinism (`NumThreads=0` vs `4, NumConcurrentEvents=4`)",
            "",
            f"- Upstream `t0` vs `t4` (`100047`, 200 evts): `Clusters` diffs = `{up['cluster_event_diffs']}/200`, "
            f"`SpacePoints` diffs = `{up['spacepoint_event_diffs']}/200`, "
            f"`SegmentFit` diffs = `{up['segmentfit_event_diffs']}/200` (max `dpos = {up['segmentfit_max_pos_diff_mm']} mm`).",
            f"- Post-`SegmentFitAlg` `master dbe925de`: `t0 rc = {m_res['t0_exit_code']}`, `t4 rc = {m_res['t4_exit_code']}` (`crashed = {m_res['t4_crashed']}`).",
            "",
            "| Arm (`92edaf0d`, Post-`SegmentFitAlg`) | Events (`t0`/`t4`) | Event Diffs | Total Tracks (4 col) | Total States | Total Hits | Max Pos/Mom/Cov/Chi2 Diff | Pass |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- | --- |",
        ])
        for arm in ("cand_unrot_legacy", "cand_rot_tuned"):
            cd = st5_iso["stage_b_post_segment_92edaf0d"][arm]
            cols = cd["collections"]
            tot_tr = sum(c["n_tracks_t0"] for c in cols.values())
            tot_st = sum(c["n_states_compared"] for c in cols.values())
            tot_ht = sum(c["n_hits_compared"] for c in cols.values())
            mpos = max(c["max_pos_diff_mm"] for c in cols.values())
            mmom = max(c["max_mom_diff_mev"] for c in cols.values())
            mcov = max(c["max_cov_abs_diff"] for c in cols.values())
            mc2 = max(c["max_chi2_diff"] for c in cols.values())
            lines.append(
                f"| `{arm}` | {cd['n_events_t0']}/{cd['n_events_t4']} | {cd['n_events_with_any_diff']} | "
                f"{tot_tr} | {tot_st} | {tot_ht} | {mpos}/{mmom}/{mcov}/{mc2} | **{cd['deterministic_pass']}** |"
            )
        lines.append("")

    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate MR !523 Round-2 Stages 2-5 outputs & generate English plots.")
    parser.add_argument("--results-root", type=Path, default=DEFAULT_RESULTS_ROOT)
    parser.add_argument("--report-dir", type=Path, default=None)
    args = parser.parse_args()

    report_dir = args.report_dir or (args.results_root / "report")
    fig_dir = report_dir / "figures"
    report_dir.mkdir(parents=True, exist_ok=True)

    stage2 = aggregate_stage2_timing(args.results_root)
    stage3 = aggregate_stage3_ablation(args.results_root)
    stage4_v1, v1_cache = aggregate_stage4_v1(args.results_root)
    stage4_v2, v2_cache = aggregate_stage4_v2(args.results_root)
    stage5_mt = aggregate_stage5_mt(args.results_root)
    stage5_mt_isolated = aggregate_stage5_mt_isolated(args.results_root)
    stage5_v3 = aggregate_stage5_v3(args.results_root)
    stage5_v5, v5_cache = aggregate_stage5_v5(args.results_root)

    figs, bin_counts = generate_figures(
        stage2=stage2,
        stage3=stage3,
        stage4_v1=stage4_v1,
        v1_cache=v1_cache,
        stage4_v2=stage4_v2,
        v2_cache=v2_cache,
        stage5_v5=stage5_v5,
        v5_cache=v5_cache,
        fig_dir=fig_dir,
    )

    # Strip verbose per-event array before saving top-level summary JSON
    stage3_compact = {k: v for k, v in stage3.items() if k != "discordant_30_rows"}

    summary = {
        "schema_version": "mr523_round2_report_v1",
        "final_sha": FINAL_SHA,
        "master_sha": MASTER_SHA,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "results_root": str(args.results_root),
        "completeness": {
            "stage2_timing": bool(stage2.get("complete")),
            "stage3_ablation": bool(stage3.get("complete")),
            "stage4_v1_3st": bool(stage4_v1.get("complete")),
            "stage4_v2_4st": bool(stage4_v2.get("complete")),
            "stage5_mt": bool(stage5_mt.get("complete")),
            "stage5_mt_isolated": bool(stage5_mt_isolated.get("complete")),
            "stage5_v3": bool(stage5_v3.get("complete")),
            "stage5_v5": bool(stage5_v5.get("complete")),
        },
        "stage2_timing": stage2,
        "stage3_ablation": stage3_compact,
        "stage4_v1_3st": stage4_v1,
        "stage4_v2_4st": stage4_v2,
        "stage5_mt": stage5_mt,
        "stage5_mt_isolated": stage5_mt_isolated,
        "stage5_v3": stage5_v3,
        "stage5_v5": stage5_v5,
        "figures": figs,
    }

    atomic_write_json(report_dir / "mr523_round2_summary.json", summary)
    atomic_write_json(report_dir / "bin_counts.json", bin_counts)
    write_markdown_tables(summary, report_dir / "mr523_round2_tables.md")

    print(f"[aggregate_and_plot] Completeness: {summary['completeness']}")
    print(f"[aggregate_and_plot] Summary -> {report_dir / 'mr523_round2_summary.json'}")
    print(f"[aggregate_and_plot] Figures -> {fig_dir} ({len(figs)} outputs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
