#!/usr/bin/env python3
"""Shard merger, statistical engine, and Gate P1 evaluator for Stage 10 MR refactor matrix.

Capabilities:
  1. Strict Shard Merger:
     - Enforces collision-proof `EventKey = (dataset_id, canonical_file_id, source_entry)`
       with zero overlapping entry ranges, zero duplicate shards, zero cross-arm
       fingerprint mismatches, and provenance/coverage assertions.
     - Merges raw counts, p-binned tables, histograms (`counts`, `sumw`, `sumw2`,
       `underflow`, `overflow`, `invalid`), 9-layer P/F/S histograms, seed metrics,
       4x4 transition matrices, and per-event cluster records.
  2. Statistical Uncertainty Engine:
     - Exact Wilson score interval (`wilson_interval`)
     - Paired McNemar difference, standard error & p-value (`mcnemar_paired_stats`)
     - Event-Cluster Bootstrap (`event_cluster_bootstrap`) grouping tracks/states
       strictly by `EventKey`
  3. Gate P1 Summary JSON Generator:
     - Evaluates all Blueprint §6.2 Gate P1 physics criteria across the 16-arm
       (+ exploratory) matrix and produces a frozen `gate_p1_summary.json`.
  4. `bitwise-gate` subcommand delegating to `analysis/mr_matrix_bitwise_gate.py`.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import datetime
import json
import math
from pathlib import Path
import sys
from typing import Any, Callable, Mapping, Sequence

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis import mr_matrix_bitwise_gate  # noqa: E402


# ---------------------------------------------------------------------------
# Statistical functions: Wilson, McNemar, Event-Cluster Bootstrap
# ---------------------------------------------------------------------------

def wilson_interval(k: int, n: int, z: float = 1.959963984540054) -> dict[str, float | None]:
    """Compute exact Wilson score confidence interval for binomial proportion k/n."""
    if n < 0 or k < 0 or k > n:
        raise ValueError(f"Invalid binomial counts: k={k}, n={n}")
    if n == 0:
        return {"rate": None, "lo": None, "hi": None, "err_lo": None, "err_hi": None, "k": 0, "n": 0}
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) / n) + (z2 / (4.0 * n * n)))
    lo = 0.0 if k == 0 else max(0.0, center - half)
    hi = 1.0 if k == n else min(1.0, center + half)
    return {
        "rate": p,
        "lo": lo,
        "hi": hi,
        "err_lo": max(0.0, p - lo),
        "err_hi": max(0.0, hi - p),
        "k": int(k),
        "n": int(n),
    }


def mcnemar_paired_stats(
    both_pass: int,
    gained: int,
    lost: int,
    both_fail: int,
    z: float = 1.959963984540054,
) -> dict[str, Any]:
    """Compute paired rate difference (test - ref), McNemar SE, CI, and two-sided p-value."""
    for v in (both_pass, gained, lost, both_fail):
        if v < 0:
            raise ValueError("McNemar cell counts must be non-negative")
    n = both_pass + gained + lost + both_fail
    if n == 0:
        return {
            "n": 0,
            "both_pass": 0,
            "gained": 0,
            "lost": 0,
            "both_fail": 0,
            "rate_ref": None,
            "rate_test": None,
            "delta": None,
            "se": None,
            "ci_lo": None,
            "ci_hi": None,
            "chi2_cc": None,
            "p_value": None,
        }
    rate_ref = (both_pass + lost) / n
    rate_test = (both_pass + gained) / n
    diff = gained - lost
    delta = diff / n
    # Exact asymptotic variance of paired proportion difference
    var_num = max(0.0, (gained + lost) - (diff * diff) / n)
    se = math.sqrt(var_num) / n
    ci_lo = delta - z * se
    ci_hi = delta + z * se

    disc = gained + lost
    if disc == 0:
        chi2_cc = 0.0
        p_val = 1.0
    elif disc <= 40:
        # Exact two-sided binomial McNemar p-value for small discordant counts
        m = min(gained, lost)
        tail = sum(math.comb(disc, i) for i in range(0, m + 1)) * (0.5 ** disc)
        p_val = min(1.0, 2.0 * tail)
        chi2_cc = ((max(0.0, abs(diff) - 1.0)) ** 2) / disc
    else:
        chi2_cc = ((max(0.0, abs(diff) - 1.0)) ** 2) / disc
        p_val = math.erfc(math.sqrt(chi2_cc / 2.0))

    return {
        "n": int(n),
        "both_pass": int(both_pass),
        "gained": int(gained),
        "lost": int(lost),
        "both_fail": int(both_fail),
        "rate_ref": rate_ref,
        "rate_test": rate_test,
        "delta": delta,
        "se": se,
        "ci_lo": ci_lo,
        "ci_hi": ci_hi,
        "chi2_cc": chi2_cc,
        "p_value": p_val,
    }


def event_cluster_bootstrap(
    cluster_rows: Sequence[Sequence[float]],
    *,
    col_weight: int = 2,
    col_sum: int = 3,
    n_boot: int = 1000,
    seed: int = 42,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Event-Cluster Bootstrap over per-EventKey cluster rows `[hash, entry, n_pairs, sum_val, ...]`.

    Computes ratio estimator `sum(sum_val) / sum(n_pairs)` across resampled event
    clusters, preserving within-event multi-track/multi-state correlation.
    """
    n_clusters = len(cluster_rows)
    if n_clusters == 0:
        return {
            "n_clusters": 0,
            "n_observations": 0,
            "estimate": None,
            "se": None,
            "ci_lo": None,
            "ci_hi": None,
            "n_boot": int(n_boot),
        }
    arr = np.asarray(cluster_rows, dtype=np.float64)
    w = arr[:, col_weight]
    s = arr[:, col_sum]
    tot_w = float(np.sum(w))
    if tot_w <= 0.0:
        return {
            "n_clusters": int(n_clusters),
            "n_observations": 0,
            "estimate": None,
            "se": None,
            "ci_lo": None,
            "ci_hi": None,
            "n_boot": int(n_boot),
        }
    est = float(np.sum(s) / tot_w)
    if n_clusters == 1:
        return {
            "n_clusters": 1,
            "n_observations": int(round(tot_w)),
            "estimate": est,
            "se": 0.0,
            "ci_lo": est,
            "ci_hi": est,
            "n_boot": int(n_boot),
        }

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n_clusters, size=(n_boot, n_clusters))
    boot_w = np.sum(w[idx], axis=1)
    boot_s = np.sum(s[idx], axis=1)
    valid = boot_w > 0.0
    boot_est = boot_s[valid] / boot_w[valid]
    lo = float(np.quantile(boot_est, alpha / 2.0))
    hi = float(np.quantile(boot_est, 1.0 - alpha / 2.0))
    se = float(np.std(boot_est, ddof=1)) if boot_est.size > 1 else 0.0
    return {
        "n_clusters": int(n_clusters),
        "n_observations": int(round(tot_w)),
        "estimate": est,
        "se": se,
        "ci_lo": lo,
        "ci_hi": hi,
        "n_boot": int(n_boot),
    }


# ---------------------------------------------------------------------------
# Strict Shard Merging & EventKey Collision Protection
# ---------------------------------------------------------------------------

def _merge_hist(dst: dict[str, Any], src: Mapping[str, Any]) -> None:
    if dst["nbins"] != src["nbins"] or dst["xmin"] != src["xmin"] or dst["xmax"] != src["xmax"]:
        raise ValueError("Histogram binning mismatch across shards")
    for k in ("raw_entries", "finite_entries", "underflow", "overflow", "invalid"):
        dst[k] = int(dst.get(k, 0)) + int(src.get(k, 0))
    dst["counts"] = [int(a) + int(b) for a, b in zip(dst["counts"], src["counts"])]
    dst["sumw"] = [float(a) + float(b) for a, b in zip(dst["sumw"], src["sumw"])]
    dst["sumw2"] = [float(a) + float(b) for a, b in zip(dst["sumw2"], src["sumw2"])]


def hist_quantiles_from_bins(hist: Mapping[str, Any]) -> dict[str, float | None]:
    """Compute approximate median / IQR68 / Q95 / Q99 from merged histogram bins."""
    counts = np.asarray(hist["counts"], dtype=np.float64)
    total = float(np.sum(counts))
    if total <= 0.0:
        return {"median": None, "iqr68": None, "q95": None, "q99": None}
    edges = np.linspace(float(hist["xmin"]), float(hist["xmax"]), int(hist["nbins"]) + 1)
    cdf = np.cumsum(counts) / total

    def _q(prob: float) -> float:
        idx = int(np.searchsorted(cdf, prob, side="left"))
        idx = min(idx, len(counts) - 1)
        prev = float(cdf[idx - 1]) if idx > 0 else 0.0
        span = float(cdf[idx] - prev)
        frac = (prob - prev) / span if span > 0.0 else 0.5
        return float(edges[idx] + frac * (edges[idx + 1] - edges[idx]))

    return {
        "median": _q(0.5),
        "iqr68": 0.5 * (_q(0.84135) - _q(0.15865)),
        "q95": _q(0.95),
        "q99": _q(0.99),
    }


def validate_no_eventkey_overlap(shards: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Enforce zero duplicate or overlapping (dataset_id, canonical_file_id, entry_range) shards."""
    ranges_by_file: dict[tuple[str, str], list[tuple[int, int, str]]] = {}
    fingerprints_by_range: dict[tuple[str, str, int, int], str] = {}
    total_events = 0

    for idx, sh in enumerate(shards):
        if sh.get("status") != "ok":
            raise ValueError(f"Shard #{idx} has non-ok status: {sh.get('status')!r}")
        eks = sh.get("event_key_spec")
        if not eks:
            raise ValueError(f"Shard #{idx} missing event_key_spec")
        ds = str(eks["dataset_id"])
        fid = str(eks["canonical_file_id"])
        start = int(eks["entry_start"])
        end = int(eks["entry_end_exclusive"])
        n_ev = int(eks["n_events"])
        if end - start != n_ev or n_ev < 0:
            raise ValueError(f"Malformed entry range in shard ({ds}, {fid}): [{start}, {end}) vs n_events={n_ev}")
        fp = str(eks.get("shard_fingerprint_hash", ""))
        ranges_by_file.setdefault((ds, fid), []).append((start, end, fp))
        fingerprints_by_range[(ds, fid, start, end)] = fp
        total_events += n_ev

    for (ds, fid), intervals in ranges_by_file.items():
        intervals.sort(key=lambda t: (t[0], t[1]))
        for i in range(1, len(intervals)):
            prev_s, prev_e, _ = intervals[i - 1]
            cur_s, cur_e, _ = intervals[i]
            if cur_s < prev_e:
                raise ValueError(
                    f"Duplicate/overlapping EventKey range detected for ({ds}, {fid}): "
                    f"[{prev_s}, {prev_e}) overlaps [{cur_s}, {cur_e})"
                )

    return {
        "n_shards": len(shards),
        "n_unique_files": len(ranges_by_file),
        "total_events": int(total_events),
        "fingerprints_by_range": {
            f"{ds}|{fid}|{s}:{e}": fp for (ds, fid, s, e), fp in sorted(fingerprints_by_range.items())
        },
    }


def merge_arm_shards(
    shards: Sequence[Mapping[str, Any]],
    *,
    expected_events: int | None = None,
    n_boot: int = 500,
    boot_seed: int = 42,
) -> dict[str, Any]:
    """Merge all per-shard reducer JSONs for one arm with strict integrity checks."""
    if not shards:
        raise ValueError("No shards provided to merge_arm_shards")

    coverage = validate_no_eventkey_overlap(shards)
    if expected_events is not None and coverage["total_events"] != int(expected_events):
        raise ValueError(
            f"Event coverage mismatch: merged {coverage['total_events']} != expected {expected_events}"
        )

    first = shards[0]
    arm_id = str(first["arm_id"])
    ref_arm_id = str(first.get("ref_arm_id", ""))
    geom_rot = bool(first["geometry_rotation"])
    is_data = bool(first.get("is_data", False))
    eff_cfg = first.get("effective_config_json")

    for i, sh in enumerate(shards[1:], start=1):
        if str(sh["arm_id"]) != arm_id:
            raise ValueError(f"Arm ID mismatch at shard #{i}: {sh['arm_id']} != {arm_id}")
        if bool(sh["geometry_rotation"]) != geom_rot:
            raise ValueError(f"GeometryRotation mismatch at shard #{i} for arm {arm_id}")
        if eff_cfg is not None and sh.get("effective_config_json") is not None:
            if eff_cfg.get("calypso_git_sha") != sh["effective_config_json"].get("calypso_git_sha"):
                raise ValueError(f"Calypso git SHA mismatch across shards of arm {arm_id}")

    counts: dict[str, int] = {k: 0 for k in first["counts"].keys()}
    for sh in shards:
        for k, v in sh["counts"].items():
            counts[k] = counts.get(k, 0) + int(v)

    p_bins = deepcopy(first["p_bins"])
    for b in p_bins:
        for k in ("n_fid_total", "n_fid_reco", "n_matched", "n_half_tail", "charge_denom", "charge_misid"):
            b[k] = 0
    for sh in shards:
        for dst_b, src_b in zip(p_bins, sh["p_bins"]):
            for k in ("n_fid_total", "n_fid_reco", "n_matched", "n_half_tail", "charge_denom", "charge_misid"):
                dst_b[k] += int(src_b[k])

    histograms = deepcopy(first["histograms"])
    for sh in shards[1:]:
        for hname, hsrc in sh["histograms"].items():
            _merge_hist(histograms[hname], hsrc)

    # Merge optional 9-layer states
    states_9layer: dict[str, Any] = {"present": False}
    if any(sh.get("states_9layer", {}).get("present") for sh in shards):
        st_shards = [sh["states_9layer"] for sh in shards if sh.get("states_9layer", {}).get("present")]
        states_9layer = deepcopy(st_shards[0])
        for st in st_shards[1:]:
            states_9layer["n_tracks_total"] += int(st["n_tracks_total"])
            states_9layer["n_tracks_pass_macro_cut"] += int(st["n_tracks_pass_macro_cut"])
            for lname, lhist in st["layers"].items():
                _merge_hist(states_9layer["layers"][lname], lhist)

    # Merge optional seed histograms/counts
    seed_metrics: dict[str, Any] = {"present": False}
    if any(sh.get("seed_metrics", {}).get("present") for sh in shards):
        sd_shards = [sh["seed_metrics"] for sh in shards if sh.get("seed_metrics", {}).get("present")]
        seed_metrics = deepcopy(sd_shards[0])
        for sd in sd_shards[1:]:
            seed_metrics["n_events"] += int(sd["n_events"])
            seed_metrics["n_seeds_total"] += int(sd["n_seeds_total"])
            seed_metrics["n_seeds_matched"] += int(sd["n_seeds_matched"])
            for hkey in ("hist_res_ty", "hist_res_tx", "hist_res_p_rel", "hist_pull_ty", "hist_pull_tx"):
                if hkey in seed_metrics and hkey in sd:
                    _merge_hist(seed_metrics[hkey], sd[hkey])

    # Derived rates & Wilson intervals
    rates = {
        "single_track_eff": wilson_interval(counts["n_fid_reco"], counts["n_fid_total"]),
        "single_track_eff_p05": wilson_interval(counts["n_fid_reco_p05"], counts["n_fid_total"]),
        "single_track_eff_p09": wilson_interval(counts["n_fid_reco_p09"], counts["n_fid_total"]),
        "pair_eff_good2": wilson_interval(counts["n_events_fid2_good2"], counts["n_events_fid2"]),
        "pair_eff_c2r_os": wilson_interval(counts["n_events_fid2_c2r_os"], counts["n_events_fid2"]),
        "pair_eff_both_matched": wilson_interval(counts["n_events_fid2_both_matched"], counts["n_events_fid2"]),
        "fake_rate": wilson_interval(counts["n_tracks_good95_fake"], counts["n_tracks_good95"]),
        "duplicate_rate": wilson_interval(
            counts["n_tracks_good95_duplicate"],
            counts["n_tracks_good95_primary"] + counts["n_tracks_good95_duplicate"],
        ),
        "half_tail_frac": wilson_interval(counts["n_half_tail"], counts["n_tracks_good95_primary"]),
        "tail_08_frac": wilson_interval(counts["n_tail_08"], counts["n_tracks_good95_primary"]),
        "charge_misid": wilson_interval(counts["charge_misid"], counts["charge_denom"]),
        "charge_pos_misid": wilson_interval(counts["charge_pos_misid"], counts["charge_pos_denom"]),
        "charge_neg_misid": wilson_interval(counts["charge_neg_misid"], counts["charge_neg_denom"]),
        "refit_fail_rate": wilson_interval(counts["n_tracks_refit_failed"], counts["n_tracks_all"]),
        "invalid_qop_rate": wilson_interval(counts["n_tracks_invalid_qop"], counts["n_tracks_all"]),
    }

    for b in p_bins:
        b["eff"] = wilson_interval(b["n_fid_reco"], b["n_fid_total"])
        b["half_tail"] = wilson_interval(b["n_half_tail"], b["n_matched"])
        b["charge_misid_rate"] = wilson_interval(b["charge_misid"], b["charge_denom"])

    # Distribution quantiles (exact if 1 shard, histogram-based across multi-shard)
    if len(shards) == 1 and "distributions" in first:
        dist_summary = deepcopy(first["distributions"])
    else:
        p_q = hist_quantiles_from_bins(histograms["p_ratio"])
        chi2_q = hist_quantiles_from_bins(histograms["chi2_ndof"])
        pull_q = hist_quantiles_from_bins(histograms["pull_qop"])
        dist_summary = {
            "p_rel_err": {
                "n": histograms["p_ratio"]["finite_entries"],
                "median": None if p_q["median"] is None else (p_q["median"] - 1.0),
                "iqr68": p_q["iqr68"],
                "q95": None if p_q["q95"] is None else (p_q["q95"] - 1.0),
                "q99": None if p_q["q99"] is None else (p_q["q99"] - 1.0),
            },
            "chi2_ndof": {
                "n": histograms["chi2_ndof"]["finite_entries"],
                "median": chi2_q["median"],
                "iqr68": chi2_q["iqr68"],
                "q95": chi2_q["q95"],
                "q99": chi2_q["q99"],
            },
            "pull_qop": {
                "n": histograms["pull_qop"]["finite_entries"],
                "median": pull_q["median"],
                "iqr68": pull_q["iqr68"],
                "q95": pull_q["q95"],
                "q99": pull_q["q99"],
            },
        }

    # Merge optional paired 3-subset tables + compute McNemar & Event-Cluster Bootstrap
    paired: dict[str, Any] = {"present": False}
    if any(sh.get("paired", {}).get("present") for sh in shards):
        p_shards = [sh["paired"] for sh in shards if sh.get("paired", {}).get("present")]
        trans = [[0] * 4 for _ in range(4)]
        mcn_keys = ("mcnemar_eff_good", "mcnemar_eff_good_correct_q", "mcnemar_half_tail", "mcnemar_charge_misid")
        mcn_tot = {k: {"both_pass": 0, "gained": 0, "lost": 0, "both_fail": 0} for k in mcn_keys}
        common_clusters: list[list[float]] = []
        same_hit_clusters: list[list[float]] = []
        n_common = 0
        n_exact = 0
        n_reassigned = 0
        n_gained = 0
        n_lost = 0
        n_fp_mismatch = 0
        n_ev_cmp = 0
        hit_avail = True

        for ps in p_shards:
            n_ev_cmp += int(ps["n_events_compared"])
            n_fp_mismatch += int(ps["n_fingerprint_mismatches"])
            hit_avail = hit_avail and bool(ps.get("hit_info_available", False))
            for r in range(4):
                for c in range(4):
                    trans[r][c] += int(ps["subset1_transition_4x4"][r][c])
            for k in mcn_keys:
                for ck in ("both_pass", "gained", "lost", "both_fail"):
                    mcn_tot[k][ck] += int(ps[k][ck])
            s2 = ps["subset2_common_intersection"]
            s3 = ps["subset3_hit_identity"]
            n_common += int(s2["n_pairs"])
            n_exact += int(s3["n_exact_same_hit"])
            n_reassigned += int(s3["n_hit_reassigned"])
            n_gained += int(s3["n_gained_tracks"])
            n_lost += int(s3["n_lost_tracks"])
            common_clusters.extend(s2.get("event_clusters", []))
            same_hit_clusters.extend(s3.get("same_hit_event_clusters", []))

        if n_fp_mismatch > 0:
            raise ValueError(f"Non-zero paired fingerprint mismatches ({n_fp_mismatch}) in arm {arm_id}")

        paired = {
            "present": True,
            "ref_arm_id": ref_arm_id,
            "hit_info_available": hit_avail,
            "n_events_compared": n_ev_cmp,
            "n_fingerprint_mismatches": n_fp_mismatch,
            "subset1_transition_4x4": trans,
            "subset1_mcnemar": {
                k: mcnemar_paired_stats(
                    mcn_tot[k]["both_pass"],
                    mcn_tot[k]["gained"],
                    mcn_tot[k]["lost"],
                    mcn_tot[k]["both_fail"],
                )
                for k in mcn_keys
            },
            "subset2_common_intersection": {
                "n_pairs": n_common,
                "boot_delta_abs_p_err": event_cluster_bootstrap(
                    common_clusters, col_weight=2, col_sum=3, n_boot=n_boot, seed=boot_seed
                ),
                "boot_delta_chi2_ndof": event_cluster_bootstrap(
                    common_clusters, col_weight=2, col_sum=4, n_boot=n_boot, seed=boot_seed + 1
                ),
                "boot_delta_half_tail": event_cluster_bootstrap(
                    common_clusters, col_weight=2, col_sum=5, n_boot=n_boot, seed=boot_seed + 2
                ),
                "boot_delta_misid": event_cluster_bootstrap(
                    common_clusters, col_weight=2, col_sum=6, n_boot=n_boot, seed=boot_seed + 3
                ),
            },
            "subset3_hit_identity": {
                "n_exact_same_hit": n_exact,
                "n_hit_reassigned": n_reassigned,
                "n_gained_tracks": n_gained,
                "n_lost_tracks": n_lost,
                "exact_same_hit_fraction": (n_exact / n_common) if (hit_avail and n_common > 0) else None,
                "boot_same_hit_delta_abs_p_err": event_cluster_bootstrap(
                    same_hit_clusters, col_weight=2, col_sum=3, n_boot=n_boot, seed=boot_seed + 10
                ),
                "boot_same_hit_delta_chi2_ndof": event_cluster_bootstrap(
                    same_hit_clusters, col_weight=2, col_sum=4, n_boot=n_boot, seed=boot_seed + 11
                ),
            },
        }

    return {
        "schema_version": 1,
        "arm_id": arm_id,
        "ref_arm_id": ref_arm_id,
        "geometry_rotation": geom_rot,
        "is_data": is_data,
        "coverage": coverage,
        "effective_config_json": eff_cfg,
        "counts": counts,
        "rates": rates,
        "distributions": dist_summary,
        "p_bins": p_bins,
        "histograms": histograms,
        "states_9layer": states_9layer,
        "seed_metrics": seed_metrics,
        "paired": paired,
    }


def verify_cross_arm_fingerprints(merged_arms: Mapping[str, Mapping[str, Any]]) -> None:
    """Assert every arm processed the exact same shard ranges and physical event fingerprints."""
    arm_ids = sorted(merged_arms.keys())
    if len(arm_ids) < 2:
        return
    ref_id = arm_ids[0]
    ref_fp = merged_arms[ref_id]["coverage"]["fingerprints_by_range"]
    for aid in arm_ids[1:]:
        cur_fp = merged_arms[aid]["coverage"]["fingerprints_by_range"]
        if cur_fp != ref_fp:
            raise ValueError(
                f"Cross-arm EventKey/fingerprint mismatch between {ref_id} and {aid}: "
                f"keys differ or event content differs"
            )


def evaluate_gate_p1(
    merged_arms: Mapping[str, Mapping[str, Any]],
    *,
    dataset_id: str = "unknown",
    tracking_mode: str = "3station_forward",
) -> dict[str, Any]:
    """Generate Gate P1 machine-readable physics validation summary (Blueprint §6.2)."""
    verify_cross_arm_fingerprints(merged_arms)

    checks: dict[str, dict[str, Any]] = {}
    u0 = merged_arms.get("U0_baseline")
    u7 = merged_arms.get("U7_all_mr2")
    r0 = merged_arms.get("R0_rot_only")
    r7 = merged_arms.get("R7_all_stage09")

    # Check 1: All unrotated MR2 arms ran cleanly with non-zero events & finite rates
    unrot_arms = [a for a in sorted(merged_arms) if a.startswith("U")]
    checks["mr2_unrotated_clean"] = {
        "passed": bool(unrot_arms) and all(
            merged_arms[a]["coverage"]["total_events"] > 0
            and merged_arms[a]["counts"]["n_length_mismatch_events"] == 0
            for a in unrot_arms
        ),
        "arms_checked": unrot_arms,
    }

    # Check 2: U7_all_mr2 vs U0_baseline (MR2 net improvement in unrotated frame)
    if u0 and u7:
        eff_u0 = u0["rates"]["single_track_eff"]["rate"]
        eff_u7 = u7["rates"]["single_track_eff"]["rate"]
        tail_u0 = u0["rates"]["half_tail_frac"]["rate"]
        tail_u7 = u7["rates"]["half_tail_frac"]["rate"]
        checks["mr2_unrotated_no_regression"] = {
            "passed": (
                eff_u0 is not None
                and eff_u7 is not None
                and (eff_u7 - eff_u0) >= -0.01
                and (tail_u0 is None or tail_u7 is None or tail_u7 <= tail_u0 + 0.01)
            ),
            "eff_u0": eff_u0,
            "eff_u7": eff_u7,
            "delta_eff": None if (eff_u0 is None or eff_u7 is None) else (eff_u7 - eff_u0),
            "tail_u0": tail_u0,
            "tail_u7": tail_u7,
        }

    # Check 3: R0_rot_only vs U0_baseline (MR1 pure rotation green: no efficiency crater, charge misID <= U0 + tol)
    if u0 and r0:
        eff_u0 = u0["rates"]["single_track_eff"]["rate"]
        eff_r0 = r0["rates"]["single_track_eff"]["rate"]
        mis_u0 = u0["rates"]["charge_misid"]["rate"]
        mis_r0 = r0["rates"]["charge_misid"]["rate"]
        checks["mr1_pure_rotation_green"] = {
            "passed": (
                eff_u0 is not None
                and eff_r0 is not None
                and (eff_r0 - eff_u0) >= -0.01
                and (mis_u0 is None or mis_r0 is None or mis_r0 <= mis_u0 + 0.005)
            ),
            "eff_u0": eff_u0,
            "eff_r0": eff_r0,
            "delta_eff": None if (eff_u0 is None or eff_r0 is None) else (eff_r0 - eff_u0),
            "misid_u0": mis_u0,
            "misid_r0": mis_r0,
        }

    # Check 4: R7_all_stage09 vs U0_baseline (full integration reproduces Stage 04/08/09 improvements)
    if u0 and r7:
        eff_u0 = u0["rates"]["single_track_eff"]["rate"]
        eff_r7 = r7["rates"]["single_track_eff"]["rate"]
        tail_u0 = u0["rates"]["half_tail_frac"]["rate"]
        tail_r7 = r7["rates"]["half_tail_frac"]["rate"]
        mis_u0 = u0["rates"]["charge_misid"]["rate"]
        mis_r7 = r7["rates"]["charge_misid"]["rate"]
        checks["integration_stage09_green"] = {
            "passed": (
                eff_u0 is not None
                and eff_r7 is not None
                and (eff_r7 >= eff_u0 - 0.005)
                and (tail_u0 is None or tail_r7 is None or tail_r7 <= tail_u0 + 0.005)
                and (mis_u0 is None or mis_r7 is None or mis_r7 <= mis_u0 + 0.005)
            ),
            "eff_u0": eff_u0,
            "eff_r7": eff_r7,
            "delta_eff": None if (eff_u0 is None or eff_r7 is None) else (eff_r7 - eff_u0),
            "tail_u0": tail_u0,
            "tail_r7": tail_r7,
            "misid_u0": mis_u0,
            "misid_r7": mis_r7,
        }

    overall_passed = bool(checks) and all(c["passed"] for c in checks.values())
    return {
        "schema_version": 1,
        "gate": "P1",
        "dataset_id": dataset_id,
        "tracking_mode": tracking_mode,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "passed": overall_passed,
        "checks": checks,
        "arms": merged_arms,
    }


def _cmd_merge(args: argparse.Namespace) -> int:
    input_dir: Path = args.input_dir
    json_files = sorted(input_dir.rglob(args.glob))
    if not json_files:
        raise FileNotFoundError(f"No shard JSON files matching {args.glob!r} under {input_dir}")

    by_arm: dict[str, list[dict[str, Any]]] = {}
    for p in json_files:
        data = json.loads(p.read_text())
        if data.get("status") != "ok":
            raise ValueError(f"Non-ok shard file {p}: status={data.get('status')!r}")
        aid = str(data["arm_id"])
        by_arm.setdefault(aid, []).append(data)

    merged_arms: dict[str, dict[str, Any]] = {}
    for aid, sh_list in sorted(by_arm.items()):
        merged_arms[aid] = merge_arm_shards(
            sh_list,
            expected_events=args.expected_events,
            n_boot=args.n_boot,
            boot_seed=args.boot_seed,
        )

    summary = evaluate_gate_p1(
        merged_arms,
        dataset_id=args.dataset_id,
        tracking_mode=args.tracking_mode,
    )
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Merged {len(json_files)} shards across {len(merged_arms)} arms -> {args.output_json} (Gate P1 passed={summary['passed']})")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 10 MR refactor matrix analyzer and gate evaluator.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_merge = sub.add_parser("merge", help="Merge per-shard reducer JSONs and evaluate Gate P1")
    p_merge.add_argument("--input-dir", type=Path, required=True)
    p_merge.add_argument("--glob", default="*_metrics.json")
    p_merge.add_argument("--output-json", type=Path, required=True)
    p_merge.add_argument("--dataset-id", default="unknown")
    p_merge.add_argument("--tracking-mode", default="3station_forward")
    p_merge.add_argument("--expected-events", type=int, default=None)
    p_merge.add_argument("--n-boot", type=int, default=500)
    p_merge.add_argument("--boot-seed", type=int, default=42)

    p_bit = sub.add_parser("bitwise-gate", help="Run Gate C0-C4 bitwise ROOT comparison")
    p_bit.add_argument("--ref-root", type=Path, required=True)
    p_bit.add_argument("--test-root", type=Path, required=True)
    p_bit.add_argument("--tree", default="tree")
    p_bit.add_argument("--gate", default="C0", choices=["C0", "C1", "C2", "C3", "C4"])
    p_bit.add_argument("--branches", default="")
    p_bit.add_argument("--allow-diff", default="")
    p_bit.add_argument("--tol", type=float, default=0.0)
    p_bit.add_argument("--output-json", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.command == "merge":
        return _cmd_merge(args)
    if args.command == "bitwise-gate":
        bit_argv = [
            "--ref-root", str(args.ref_root),
            "--test-root", str(args.test_root),
            "--tree", args.tree,
            "--gate", args.gate,
            "--tol", str(args.tol),
        ]
        if args.branches:
            bit_argv.extend(["--branches", args.branches])
        if args.allow_diff:
            bit_argv.extend(["--allow-diff", args.allow_diff])
        if args.output_json:
            bit_argv.extend(["--output-json", str(args.output_json)])
        return mr_matrix_bitwise_gate.main(bit_argv)
    raise ValueError(f"Unknown command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
