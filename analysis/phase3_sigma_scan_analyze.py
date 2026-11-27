#!/usr/bin/env python3
"""Stage 09 Phase 3 Operating-Point Scan Aggregator (MC + 18-Shard Diagonal Overlay).

Combines:
  1. All 7 operating points x 38 MC shard metrics JSONs (`phase3_scan_v1/mc_shards/`)
     across 100047+100048, 100116+100117, 110038, 110051, 110038+110051.
  2. All 8 paired diagonal overlay arms (`Baseline-Jul8`, `pt0_ref` [Stage 08],
     `pt1_core3..pt4_aniso15`, `pt5_sym29` [Stage 08], `pt6_th45`) evaluated by
     the compiled 16-thread OpenMP C++17 `phase3_overlay_scan_eval` binary.

Writes `phase3_scan_summary.json` (strict allow_nan=False) and tidy CSV tables
under `phase3_tables/` matching `stage09_phase3_schema.md`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import datetime as dt
import json
import math
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats

SCHEMA_VERSION = "stage09_phase3_scan_v1"
CL_1SIGMA = 0.6826894921370859
ALPHA_1SIGMA = 1.0 - CL_1SIGMA

POINTS_META: list[dict[str, Any]] = [
    {"label": "pt1_core3",   "sigma_phi": 3.0e-5, "sigma_theta": 2.9e-4, "is_phi_scan": True,  "short_label": "3.0e-5"},
    {"label": "pt2_conv5",   "sigma_phi": 5.0e-5, "sigma_theta": 2.9e-4, "is_phi_scan": True,  "short_label": "5.0e-5"},
    {"label": "pt3_aniso10", "sigma_phi": 1.0e-4, "sigma_theta": 2.9e-4, "is_phi_scan": True,  "short_label": "1.0e-4"},
    {"label": "pt4_aniso15", "sigma_phi": 1.5e-4, "sigma_theta": 2.9e-4, "is_phi_scan": True,  "short_label": "1.5e-4"},
    {"label": "pt5_sym29",   "sigma_phi": 2.9e-4, "sigma_theta": 2.9e-4, "is_phi_scan": True,  "short_label": "2.9e-4"},
    {"label": "pt0_ref",     "sigma_phi": 3.3e-2, "sigma_theta": 2.9e-4, "is_phi_scan": True,  "short_label": "3.3e-2 (Pre-Fix)"},
    {"label": "pt6_th45",    "sigma_phi": 1.5e-4, "sigma_theta": 4.5e-4, "is_phi_scan": False, "short_label": "1.5e-4 / 4.5e-4"},
]
POINTS_PHI_SCAN_ORDER = ["pt1_core3", "pt2_conv5", "pt3_aniso10", "pt4_aniso15", "pt5_sym29", "pt0_ref"]

MC_GROUP_MAP: dict[str, tuple[int, ...]] = {
    "100047+100048": (100047, 100048),
    "100116+100117": (100116, 100117),
    "110038": (110038,),
    "110051": (110051,),
    "110038+110051": (110038, 110051),
    "100047": (100047,),
    "100048": (100048,),
    "100116": (100116,),
    "100117": (100117,),
}


def sanitize_json(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_json(v) for v in obj]
    if isinstance(obj, (bool, np.bool_)):
        return bool(obj)
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        return v if math.isfinite(v) else None
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    return obj


def clopper_pearson(k: int, n: int) -> tuple[float | None, float, float]:
    if n <= 0:
        return None, 0.0, 0.0
    eff = k / n
    lo_val = 0.0 if k == 0 else float(stats.beta.ppf(0.5 * ALPHA_1SIGMA, k, n - k + 1))
    hi_val = 1.0 if k == n else float(stats.beta.ppf(1.0 - 0.5 * ALPHA_1SIGMA, k + 1, n - k))
    return eff, max(0.0, eff - lo_val), max(0.0, hi_val - eff)


def hist_quantile(hist: dict[str, Any], q: float) -> float | None:
    """Linearly interpolated quantile on a 1D histogram including underflow/overflow."""
    counts = np.asarray(hist["counts"], dtype=np.float64)
    uf = float(hist["underflow"])
    of = float(hist["overflow"])
    tot = uf + float(np.sum(counts)) + of
    if tot <= 0.0:
        return None
    target = q * tot
    xmin = float(hist["xmin"])
    xmax = float(hist["xmax"])
    nb = int(hist["nbins"])
    w = (xmax - xmin) / nb
    if target <= uf:
        return xmin
    cum = uf
    for i, c in enumerate(counts):
        if cum + c >= target and c > 0.0:
            frac = (target - cum) / c
            return xmin + (i + frac) * w
        cum += c
    return xmax


def merge_hists(hists: list[dict[str, Any]]) -> dict[str, Any]:
    h0 = hists[0]
    counts = np.zeros(int(h0["nbins"]), dtype=np.int64)
    uf = 0
    of = 0
    for h in hists:
        counts += np.asarray(h["counts"], dtype=np.int64)
        uf += int(h["underflow"])
        of += int(h["overflow"])
    return {
        "xmin": float(h0["xmin"]),
        "xmax": float(h0["xmax"]),
        "nbins": int(h0["nbins"]),
        "underflow": int(uf),
        "overflow": int(of),
        "counts": [int(v) for v in counts],
    }


def aggregate_mc_group(records: list[dict[str, Any]]) -> dict[str, Any]:
    if not records:
        return {"n_shards": 0, "n_events": 0}

    def ssum(key: str) -> int:
        return int(sum(int(r.get(key, 0)) for r in records))

    n_fid_tot = ssum("n_fid_total")
    n_fid_rec = ssum("n_fid_reco")
    fid_eff, fid_lo, fid_hi = clopper_pearson(n_fid_rec, n_fid_tot)

    n_matched = ssum("n_tracks_good95_matched")
    n_half = ssum("n_half_tail")
    ht_frac, ht_lo, ht_hi = clopper_pearson(n_half, n_matched)

    c_den = ssum("charge_denom")
    c_mis = ssum("charge_misid")
    c_rate, c_lo, c_hi = clopper_pearson(c_mis, c_den)
    cp_den, cp_mis = ssum("charge_pos_denom"), ssum("charge_pos_misid")
    cn_den, cn_mis = ssum("charge_neg_denom"), ssum("charge_neg_misid")

    ev_fid2 = ssum("n_events_fid2")
    ev_f2_g2 = ssum("n_events_fid2_good2")
    ev_f2_c2r = ssum("n_events_fid2_c2r_os")
    c2r_eff, c2r_lo, c2r_hi = clopper_pearson(ev_f2_c2r, ev_fid2)
    g2_eff, _, _ = clopper_pearson(ev_f2_g2, ev_fid2)

    hp = merge_hists([r["hist_p_ratio"] for r in records])
    hc = merge_hists([r["hist_chi2_ndof"] for r in records])
    hq = merge_hists([r["hist_pull_qop"] for r in records])

    p_med = hist_quantile(hp, 0.5)
    p_q16 = hist_quantile(hp, 0.15865525393145707)
    p_q84 = hist_quantile(hp, 0.8413447460685429)
    p_rel_med = (p_med - 1.0) if p_med is not None else None
    p_rel_iqr68 = (0.5 * (p_q84 - p_q16)) if (p_q16 is not None and p_q84 is not None) else None

    chi2_med = hist_quantile(hc, 0.5)
    pq16 = hist_quantile(hq, 0.15865525393145707)
    pq84 = hist_quantile(hq, 0.8413447460685429)
    pull_iqr68 = (0.5 * (pq84 - pq16)) if (pq16 is not None and pq84 is not None) else None

    pbins_out = []
    n_pb = len(records[0]["p_bins"])
    for bi in range(n_pb):
        b0 = records[0]["p_bins"][bi]
        btot = int(sum(int(r["p_bins"][bi]["n_fid_total"]) for r in records))
        brec = int(sum(int(r["p_bins"][bi]["n_fid_reco"]) for r in records))
        bm = int(sum(int(r["p_bins"][bi]["n_matched"]) for r in records))
        bht = int(sum(int(r["p_bins"][bi]["n_half_tail"]) for r in records))
        beff, blo, bhi = clopper_pearson(brec, btot)
        bhf, bhlo, bhhi = clopper_pearson(bht, bm)
        pbins_out.append({
            "label": b0["label"],
            "p_low": float(b0["p_low"]),
            "p_high": float(b0["p_high"]),
            "n_fid_total": btot,
            "n_fid_reco": brec,
            "fid_eff": beff,
            "fid_eff_err_lo": blo,
            "fid_eff_err_hi": bhi,
            "n_matched": bm,
            "n_half_tail": bht,
            "half_tail_frac": bhf,
            "half_tail_err_lo": bhlo,
            "half_tail_err_hi": bhhi,
        })

    return {
        "n_shards": len(records),
        "n_events": ssum("n_events"),
        "n_length_mismatch_events": ssum("n_length_mismatch_events"),
        "n_fid_total": n_fid_tot,
        "n_fid_reco": n_fid_rec,
        "fid_eff": fid_eff,
        "fid_eff_err_lo": fid_lo,
        "fid_eff_err_hi": fid_hi,
        "n_tracks_all": ssum("n_tracks_all"),
        "n_tracks_good95": ssum("n_tracks_good95"),
        "n_tracks_good95_matched": n_matched,
        "n_half_tail": n_half,
        "half_tail_frac": ht_frac,
        "half_tail_err_lo": ht_lo,
        "half_tail_err_hi": ht_hi,
        "charge_denom": c_den,
        "charge_misid": c_mis,
        "charge_misid_rate": c_rate,
        "charge_misid_err_lo": c_lo,
        "charge_misid_err_hi": c_hi,
        "charge_pos_denom": cp_den,
        "charge_pos_misid": cp_mis,
        "charge_pos_misid_rate": (cp_mis / cp_den) if cp_den > 0 else None,
        "charge_neg_denom": cn_den,
        "charge_neg_misid": cn_mis,
        "charge_neg_misid_rate": (cn_mis / cn_den) if cn_den > 0 else None,
        "n_events_fid2": ev_fid2,
        "n_events_good2": ssum("n_events_good2"),
        "n_events_c2r_os": ssum("n_events_c2r_os"),
        "n_events_fid2_good2": ev_f2_g2,
        "n_events_fid2_c2r_os": ev_f2_c2r,
        "c2r_os_eff": c2r_eff,
        "c2r_os_err_lo": c2r_lo,
        "c2r_os_err_hi": c2r_hi,
        "good2_eff": g2_eff,
        "p_rel_median": p_rel_med,
        "p_rel_iqr68": p_rel_iqr68,
        "chi2_ndof_median": chi2_med,
        "pull_qop_iqr68": pull_iqr68,
        "p_bins": pbins_out,
        "hist_p_ratio": hp,
        "hist_chi2_ndof": hc,
        "hist_pull_qop": hq,
    }


def compact_mc_metrics(agg: dict[str, Any]) -> dict[str, Any]:
    """Return scalar MC metrics without full histogram/p_bin arrays."""
    keys = (
        "n_shards", "n_events", "n_length_mismatch_events",
        "n_fid_total", "n_fid_reco", "fid_eff", "fid_eff_err_lo", "fid_eff_err_hi",
        "n_tracks_all", "n_tracks_good95", "n_tracks_good95_matched",
        "n_half_tail", "half_tail_frac", "half_tail_err_lo", "half_tail_err_hi",
        "charge_denom", "charge_misid", "charge_misid_rate", "charge_misid_err_lo", "charge_misid_err_hi",
        "n_events_fid2", "n_events_fid2_good2", "n_events_fid2_c2r_os",
        "c2r_os_eff", "c2r_os_err_lo", "c2r_os_err_hi", "good2_eff",
        "p_rel_median", "p_rel_iqr68", "chi2_ndof_median", "pull_qop_iqr68",
    )
    return {k: agg.get(k) for k in keys}


def build_common_110038_check(
    mc_records_by_point_dsid: dict[str, dict[int, list[tuple[str, dict[str, Any]]]]],
) -> dict[str, Any]:
    """Compare all 7 points on shared 110038 event intersections.

    - Primary 19,900-evt intersection: excludes `f03_s01_m07` (timed out on all 7 points)
      and `f01_s03_m03` (timed out on pt6_th45). Six points (`pt0_ref`, `pt2_conv5`,
      `pt3_aniso10`, `pt4_aniso15`, `pt5_sym29`, `pt6_th45`) match the exact 19,900-evt
      intersection; `pt1_core3` has `f01_s03` unsplit at 500 evts and is transparently
      flagged (`exact_19900_intersection: False`, `n_events: 19950`).
    - Companion 19,450-evt strict 7-point intersection: excludes the entire `f01_s03`
      500-evt block (plus `f03_s01_m07`) across all 7 points so `pt1_core3` is also
      compared on identical events.
    """
    per_point_19900: dict[str, Any] = {}
    per_point_19450: dict[str, Any] = {}

    for pt in POINTS_META:
        lbl = pt["label"]
        pairs = mc_records_by_point_dsid.get(lbl, {}).get(110038, [])
        has_unsplit_f01_s03 = any(tid.endswith("_f01_s03") for tid, _ in pairs)

        recs_19900 = [
            rec for tid, rec in pairs
            if not tid.endswith("_f01_s03_m03") and not tid.endswith("_f03_s01_m07")
        ]
        agg_19900 = compact_mc_metrics(aggregate_mc_group(recs_19900))
        exact_19900 = (not has_unsplit_f01_s03) and (agg_19900["n_events"] == 19900)
        note = (
            "Exact 19,900-event 110038 intersection (excludes f03_s01_m07 and f01_s03_m03)."
            if exact_19900
            else (
                "f01_s03 is unsplit at 500 events on pt1_core3, so 50-evt f01_s03_m03 cannot be "
                "dropped individually (contains 19,950 events); see per_point_19450_all7_exact "
                "for an exact 7-point identical-event comparison."
            )
        )
        per_point_19900[lbl] = {
            "exact_19900_intersection": exact_19900,
            "has_unsplit_f01_s03": has_unsplit_f01_s03,
            "note": note,
            **agg_19900,
        }

        recs_19450 = [
            rec for tid, rec in pairs
            if "_f01_s03" not in tid and not tid.endswith("_f03_s01_m07")
        ]
        agg_19450 = compact_mc_metrics(aggregate_mc_group(recs_19450))
        per_point_19450[lbl] = {
            "exact_19450_intersection": agg_19450["n_events"] == 19450,
            **agg_19450,
        }

    p6 = per_point_19900.get("pt6_th45", {})
    p4 = per_point_19900.get("pt4_aniso15", {})

    def _diff(key: str) -> float | None:
        v6, v4 = p6.get(key), p4.get(key)
        if v6 is None or v4 is None:
            return None
        return float(v6) - float(v4)

    return {
        "description": (
            "Common-event 110038 cross-check isolating the 50-event f01_s03_m03 difference "
            "between pt6_th45 (19,900 evts) and pt0..pt5 (19,950 evts)."
        ),
        "excluded_suffixes_19900": ["f03_s01_m07", "f01_s03_m03"],
        "excluded_patterns_19450_all7": ["f03_s01_m07", "f01_s03*"],
        "exact_19900_points": [
            pt["label"] for pt in POINTS_META
            if per_point_19900[pt["label"]]["exact_19900_intersection"]
        ],
        "unsplit_f01_s03_points": [
            pt["label"] for pt in POINTS_META
            if per_point_19900[pt["label"]]["has_unsplit_f01_s03"]
        ],
        "pt6_th45_vs_pt4_aniso15_exact_19900": {
            "n_events_pt6_th45": p6.get("n_events"),
            "n_events_pt4_aniso15": p4.get("n_events"),
            "n_fid_total_pt6_th45": p6.get("n_fid_total"),
            "n_fid_total_pt4_aniso15": p4.get("n_fid_total"),
            "n_events_fid2_pt6_th45": p6.get("n_events_fid2"),
            "n_events_fid2_pt4_aniso15": p4.get("n_events_fid2"),
            "delta_fid_eff": _diff("fid_eff"),
            "delta_c2r_os_eff": _diff("c2r_os_eff"),
            "delta_good2_eff": _diff("good2_eff"),
            "delta_half_tail_frac": _diff("half_tail_frac"),
            "delta_charge_misid_rate": _diff("charge_misid_rate"),
            "delta_p_rel_median": _diff("p_rel_median"),
            "delta_p_rel_iqr68": _diff("p_rel_iqr68"),
            "delta_chi2_ndof_median": _diff("chi2_ndof_median"),
            "delta_pull_qop_iqr68": _diff("pull_qop_iqr68"),
        },
        "per_point_19900": per_point_19900,
        "per_point_19450_all7_exact": per_point_19450,
    }


def write_phase3_csvs(summary: dict[str, Any], out_dir: Path) -> None:
    tdir = out_dir / "phase3_tables"
    tdir.mkdir(parents=True, exist_ok=True)

    # 1. mc_summary.csv
    with (tdir / "mc_summary.csv").open("w", newline="") as fh:
        fields = [
            "point", "sigma_phi", "sigma_theta", "group", "n_shards", "n_events",
            "n_fid_total", "n_fid_reco", "fid_eff", "fid_eff_err_lo", "fid_eff_err_hi",
            "half_tail_frac", "charge_misid_rate", "c2r_os_eff",
            "p_rel_median", "p_rel_iqr68", "chi2_ndof_median", "pull_qop_iqr68",
        ]
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for pt in summary["points"]:
            lbl = pt["label"]
            for grp in ("100047+100048", "100116+100117", "110038", "110051", "110038+110051"):
                d = summary["mc_benchmarks"][lbl][grp]
                w.writerow({
                    "point": lbl,
                    "sigma_phi": pt["sigma_phi"],
                    "sigma_theta": pt["sigma_theta"],
                    "group": grp,
                    **{k: d.get(k) for k in fields[4:]},
                })

    # 2. mc_p_bins.csv
    with (tdir / "mc_p_bins.csv").open("w", newline="") as fh:
        fields = [
            "point", "sigma_phi", "sigma_theta", "group", "p_label",
            "n_fid_total", "n_fid_reco", "fid_eff", "fid_eff_err_lo", "fid_eff_err_hi",
            "n_matched", "n_half_tail", "half_tail_frac",
        ]
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for pt in summary["points"]:
            lbl = pt["label"]
            for grp in ("100047+100048", "100116+100117", "110038", "110051"):
                for b in summary["mc_benchmarks"][lbl][grp].get("p_bins", []):
                    w.writerow({
                        "point": lbl,
                        "sigma_phi": pt["sigma_phi"],
                        "sigma_theta": pt["sigma_theta"],
                        "group": grp,
                        "p_label": b["label"],
                        **{k: b.get(k) for k in fields[5:]},
                    })

    # 3. overlay_regimes.csv
    ov = summary.get("overlay_benchmark")
    if ov and "per_dataset" in ov:
        with (tdir / "overlay_regimes.csv").open("w", newline="") as fh:
            fields = [
                "dataset", "arm", "regime", "n_den",
                "c2r_eff", "c2r_lo", "c2r_hi",
                "ge2_eff", "matched_eff", "lt0_rate", "ckf_lost_rate",
                "delta_c2r_vs_jul8", "delta_err_vs_jul8",
                "delta_c2r_vs_sym29", "delta_err_vs_sym29",
            ]
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            for ds in ov["datasets"]:
                for arm in ov["arms"]:
                    for reg in ov["regimes"]:
                        r = ov["per_dataset"][ds]["arms"][arm]["regimes"][reg]
                        w.writerow({
                            "dataset": ds,
                            "arm": arm,
                            "regime": reg,
                            "n_den": r["n_den"],
                            "c2r_eff": r["c2r"]["eff"],
                            "c2r_lo": r["c2r"]["lo"],
                            "c2r_hi": r["c2r"]["hi"],
                            "ge2_eff": r["ge2"]["eff"],
                            "matched_eff": r["matched"]["eff"],
                            "lt0_rate": r["lt0_rate"],
                            "ckf_lost_rate": r["ckf_lost_rate"],
                            "delta_c2r_vs_jul8": r["delta_c2r_vs_jul8"]["delta"],
                            "delta_err_vs_jul8": r["delta_c2r_vs_jul8"]["err"],
                            "delta_c2r_vs_sym29": r["delta_c2r_vs_sym29"]["delta"],
                            "delta_err_vs_sym29": r["delta_c2r_vs_sym29"]["err"],
                        })

        # 4. overlay_curves.csv
        with (tdir / "overlay_curves.csv").open("w", newline="") as fh:
            fields = [
                "dataset", "arm", "curve", "bin_idx", "x_center",
                "den", "pass_c2r", "eff_c2r", "lo_c2r", "hi_c2r",
                "delta_vs_jul8", "delta_err_vs_jul8",
            ]
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            for ds in ov["datasets"]:
                for arm in ov["arms"]:
                    curves = ov["per_dataset"][ds]["arms"][arm].get("curves", {})
                    for cname, c in curves.items():
                        nb = int(c["nbins"])
                        xmin = float(c["xmin"])
                        xmax = float(c["xmax"])
                        step = (xmax - xmin) / nb
                        for bi in range(nb):
                            w.writerow({
                                "dataset": ds,
                                "arm": arm,
                                "curve": cname,
                                "bin_idx": bi,
                                "x_center": xmin + (bi + 0.5) * step,
                                "den": c["den"][bi],
                                "pass_c2r": c["pass_c2r"][bi],
                                "eff_c2r": c["eff_c2r"][bi],
                                "lo_c2r": c["lo_c2r"][bi],
                                "hi_c2r": c["hi_c2r"][bi],
                                "delta_vs_jul8": c["delta_vs_jul8"][bi],
                                "delta_err_vs_jul8": c["delta_err_vs_jul8"][bi],
                            })

    # 5. mc_common_110038_check.csv
    c110038 = summary.get("mc_common_110038_check")
    if c110038 and "per_point_19900" in c110038:
        with (tdir / "mc_common_110038_check.csv").open("w", newline="") as fh:
            fields = [
                "slice", "point", "sigma_phi", "sigma_theta",
                "exact_intersection", "n_shards", "n_events",
                "n_fid_total", "n_fid_reco", "fid_eff",
                "n_events_fid2", "n_events_fid2_c2r_os", "c2r_os_eff",
                "half_tail_frac", "charge_misid_rate", "p_rel_iqr68", "chi2_ndof_median",
            ]
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            for sl_name, src_key, exact_key in (
                ("common_19900", "per_point_19900", "exact_19900_intersection"),
                ("common_19450_all7", "per_point_19450_all7_exact", "exact_19450_intersection"),
            ):
                src = c110038.get(src_key, {})
                for pt in summary["points"]:
                    lbl = pt["label"]
                    d = src.get(lbl, {})
                    w.writerow({
                        "slice": sl_name,
                        "point": lbl,
                        "sigma_phi": pt["sigma_phi"],
                        "sigma_theta": pt["sigma_theta"],
                        "exact_intersection": d.get(exact_key),
                        **{k: d.get(k) for k in fields[5:]},
                    })


def _load_one_mc_json(task: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    jf = Path(task["output_json"])
    rec = json.loads(jf.read_text())
    if rec.get("status") != "ok":
        raise RuntimeError(f"Non-OK MC metrics JSON: {jf}")
    if rec.get("point_label") != task["point_label"]:
        raise RuntimeError(f"Point label mismatch in {jf}: {rec.get('point_label')} != {task['point_label']}")
    if int(rec.get("dsid", -1)) != int(task["dsid"]):
        raise RuntimeError(f"DSID mismatch in {jf}: {rec.get('dsid')} != {task['dsid']}")
    if int(rec.get("n_events", -1)) != int(task["nevents"]):
        raise RuntimeError(
            f"Event count mismatch in {jf}: n_events={rec.get('n_events')} != task nevents={task['nevents']}"
        )
    return task, rec


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 09 Phase 3 Operating-Point Scan Aggregator")
    parser.add_argument(
        "--mc-root",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_scan_v1"),
    )
    parser.add_argument(
        "--ov-root",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_scan_v1_ov"),
    )
    parser.add_argument(
        "--baseline-jul8-dir",
        type=Path,
        default=Path("/eos/experiment/faser/data0/overlay"),
    )
    parser.add_argument(
        "--stage08-prefix-dir",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage08_overlay_2track/run_20261125_v1/shards"),
    )
    parser.add_argument(
        "--stage08-sym29-dir",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage08_overlay_2track/run_20261125_v1_t2a_covphi/shards"),
    )
    parser.add_argument(
        "--overlay-eval-bin",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/bin/phase3_overlay_scan_eval"),
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage09_seed_sigma/phase3_analysis"),
    )
    parser.add_argument("--threads", type=int, default=16)
    parser.add_argument("--skip-overlay", action="store_true")
    args = parser.parse_args()

    t0 = time.monotonic()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load MC shard / sub-shard JSONs using canonical mc_tasks.json + parallel I/O
    mc_by_point_dsid: dict[str, dict[int, list[tuple[str, dict[str, Any]]]]] = {
        pt["label"]: {} for pt in POINTS_META
    }
    mc_shards_dir = args.mc_root / "mc_shards"
    mc_tasks_path = args.mc_root / "mc_tasks.json"
    if not mc_tasks_path.is_file():
        raise FileNotFoundError(f"Canonical mc_tasks.json not found: {mc_tasks_path}")
    canonical_tasks: list[dict[str, Any]] = json.loads(mc_tasks_path.read_text())

    # Audit disk files against canonical_tasks so stray/duplicate shards can never slip in
    canonical_paths = {Path(t["output_json"]).resolve() for t in canonical_tasks}
    disk_paths = {p.resolve() for p in mc_shards_dir.rglob("*_metrics.json")}
    extra_disk_paths = sorted(disk_paths - canonical_paths)
    if extra_disk_paths:
        raise RuntimeError(
            f"Found {len(extra_disk_paths)} unexpected MC metrics JSONs not in {mc_tasks_path}: "
            f"{extra_disk_paths[:5]}"
        )

    present_tasks: list[dict[str, Any]] = []
    skipped_timeout_shards: list[dict[str, Any]] = []
    expected_by_pt_dsid: dict[tuple[str, int], dict[str, Any]] = {}
    for t in canonical_tasks:
        lbl = str(t["point_label"])
        dsid = int(t["dsid"])
        key = (lbl, dsid)
        slot = expected_by_pt_dsid.setdefault(key, {
            "expected_shards": 0,
            "expected_events": 0,
            "missing_task_ids": [],
        })
        slot["expected_shards"] += 1
        slot["expected_events"] += int(t["nevents"])
        if Path(t["output_json"]).resolve() in disk_paths:
            present_tasks.append(t)
        else:
            slot["missing_task_ids"].append(str(t["task_id"]))
            skipped_timeout_shards.append({
                "point_label": lbl,
                "dsid": dsid,
                "task_id": str(t["task_id"]),
                "skip_events": int(t["skip_events"]),
                "nevents": int(t["nevents"]),
                "input_rdo": Path(t["input_rdo"]).name,
                "reason": "timeout_skipped_by_user_decision",
            })

    t_mc_io0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=max(1, args.threads)) as ex:
        loaded_pairs = list(ex.map(_load_one_mc_json, present_tasks))
    mc_io_elapsed = time.monotonic() - t_mc_io0

    total_loaded = len(loaded_pairs)
    for task, rec in loaded_pairs:
        lbl = str(task["point_label"])
        dsid = int(task["dsid"])
        mc_by_point_dsid.setdefault(lbl, {}).setdefault(dsid, []).append((str(task["task_id"]), rec))

    all_dsids = sorted({int(t["dsid"]) for t in canonical_tasks})
    mc_benchmarks: dict[str, Any] = {}
    per_point_comp: dict[str, Any] = {}
    for pt in POINTS_META:
        lbl = pt["label"]
        by_dsid = mc_by_point_dsid.get(lbl, {})
        per_dsid_comp: dict[str, Any] = {}
        pt_exp_shards = 0
        pt_exp_events = 0
        pt_load_shards = 0
        pt_load_events = 0
        for dsid in all_dsids:
            exp_slot = expected_by_pt_dsid.get((lbl, dsid), {
                "expected_shards": 0, "expected_events": 0, "missing_task_ids": [],
            })
            loaded_list = by_dsid.get(dsid, [])
            n_sh = len(loaded_list)
            n_ev = int(sum(int(r.get("n_events", 0)) for _, r in loaded_list))
            per_dsid_comp[str(dsid)] = {
                "expected_shards": int(exp_slot["expected_shards"]),
                "n_shards": n_sh,
                "skipped_shards": int(exp_slot["expected_shards"]) - n_sh,
                "expected_events": int(exp_slot["expected_events"]),
                "n_events": n_ev,
                "missing_task_ids": sorted(exp_slot["missing_task_ids"]),
            }
            pt_exp_shards += int(exp_slot["expected_shards"])
            pt_exp_events += int(exp_slot["expected_events"])
            pt_load_shards += n_sh
            pt_load_events += n_ev

        per_point_comp[lbl] = {
            "expected_shards": pt_exp_shards,
            "n_shards": pt_load_shards,
            "skipped_shards": pt_exp_shards - pt_load_shards,
            "expected_events": pt_exp_events,
            "n_events": pt_load_events,
            "per_dsid": per_dsid_comp,
        }
        mc_benchmarks[lbl] = {}
        for grp, dsids in MC_GROUP_MAP.items():
            recs = [r for d in dsids for _, r in by_dsid.get(d, [])]
            mc_benchmarks[lbl][grp] = aggregate_mc_group(recs)

    mc_common_110038_check = build_common_110038_check(mc_by_point_dsid)

    # 2. Run compiled C++17 8-arm paired diagonal overlay evaluator
    t_ov0 = time.monotonic()
    ov_data: dict[str, Any] = {}
    if not args.skip_overlay:
        ov_tmp_json = args.out_dir / "_phase3_overlay_raw.json"
        ov_shards_base = args.ov_root / "overlay_shards"
        cmd = [
            str(args.overlay_eval_bin),
            "--arm", f"baseline_jul8={args.baseline_jul8_dir}",
            "--arm", f"pt0_ref={args.stage08_prefix_dir}",
            "--arm", f"pt1_core3={ov_shards_base / 'pt1_core3'}",
            "--arm", f"pt2_conv5={ov_shards_base / 'pt2_conv5'}",
            "--arm", f"pt3_aniso10={ov_shards_base / 'pt3_aniso10'}",
            "--arm", f"pt4_aniso15={ov_shards_base / 'pt4_aniso15'}",
            "--arm", f"pt5_sym29={args.stage08_sym29_dir}",
            "--arm", f"pt6_th45={ov_shards_base / 'pt6_th45'}",
            "--out-json", str(ov_tmp_json),
            "--threads", str(args.threads),
        ]
        subprocess.run(cmd, check=True)
        ov_data = json.loads(ov_tmp_json.read_text())
        ov_tmp_json.unlink(missing_ok=True)
    ov_elapsed = time.monotonic() - t_ov0

    points_out = []
    for pt in POINTS_META:
        sp = float(pt["sigma_phi"])
        st = float(pt["sigma_theta"])
        points_out.append({
            **pt,
            "sigma_phi_eff": 10.0 * sp,
            "sigma_theta_eff": 10.0 * st,
            "cov_phi": 100.0 * sp * sp,
            "cov_theta": 100.0 * st * st,
        })

    summary = sanitize_json({
        "schema_version": SCHEMA_VERSION,
        "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "calypso_commit": "218813c2bcfc656fb8c395a167affcc033250867",
        "points": points_out,
        "points_phi_scan_order": POINTS_PHI_SCAN_ORDER,
        "analytical_bounds": {
            "upper_stability_bound_phi_rad": 1.9e-3,
            "strict_safe_phi_rad": 5.0e-4,
            "phase2_mu_highp_iqr68_rad": 2.27e-5,
            "phase2_mu_100116_iqr68_rad": 9.71e-5,
            "phase2_ap_110038_q95_rad": 1.22e-4,
        },
        "mc_completeness": {
            "canonical_tasks_manifest": str(mc_tasks_path),
            "canonical_tasks_total": len(canonical_tasks),
            "total_shards_loaded": total_loaded,
            "skipped_timeout_shards_count": len(skipped_timeout_shards),
            "skipped_timeout_shards": skipped_timeout_shards,
            "expected_events_per_dsid": 20000,
            "expected_events_per_point": 120000,
            "per_point": per_point_comp,
        },
        "mc_common_110038_check": mc_common_110038_check,
        "mc_benchmarks": mc_benchmarks,
        "overlay_benchmark": ov_data,
    })

    out_json = args.out_dir / "phase3_scan_summary.json"
    serialized = json.dumps(summary, indent=2, allow_nan=False)
    out_json.write_text(serialized + "\n")
    json.loads(serialized)

    write_phase3_csvs(summary, args.out_dir)
    total_elapsed = time.monotonic() - t0
    print(
        f"[phase3_sigma_scan_analyze] Loaded {total_loaded}/{len(canonical_tasks)} MC shards "
        f"(skipped={len(skipped_timeout_shards)}) in {mc_io_elapsed:.2f}s; "
        f"overlay_eval={ov_elapsed:.2f}s; total={total_elapsed:.2f}s -> "
        f"{out_json} and {args.out_dir / 'phase3_tables'}"
    )


if __name__ == "__main__":
    main()
