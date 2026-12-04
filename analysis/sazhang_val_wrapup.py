#!/usr/bin/env python3
"""Phase 4B HTCondor Wrapup Merger, Baseline Cross-Checker & 6-Figure `faser-mpl-style` Suite.

Merges all 200 HTCondor validation shards under:
  `/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/shards/`
Cross-checks against frozen Stage 10/11 baselines (`base_9efc808c` U0_baseline & `mr_integration` R7_all_stage09),
and produces:
  - `validation_summary.json`
  - `bin_counts.json`
  - `figure_index.json`
  - 6 English `faser-mpl-style` figures (PNG + per-figure PDF) + multipage `all_figures.pdf`:
      1. `fig01_muon_resolution_charge`
      2. `fig02_darkphoton_110051_9layer_pfs`
      3. `fig03_darkphoton_110051_110033_poca`
      4. `fig04_overlay_2track_separation`
      5. `fig05_realdata_015849_020012_pixelpreshower`
      6. `fig06_branch_parity_summary`
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np

FASER_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")
if FASER_STYLE_SRC.is_dir() and str(FASER_STYLE_SRC) not in sys.path:
    sys.path.insert(0, str(FASER_STYLE_SRC))

import faser_mpl_style as fms  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.mr_matrix_analyze import merge_arm_shards, wilson_interval  # noqa: E402

STAGE10_ANALYSIS = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0/analysis"
)
STAGE11_TASK07 = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation/summary.json"
)
P_BIN_LABELS: tuple[str, ...] = ("<20", "20-50", "50-100", "100-300", ">300")
MC_MODES: tuple[str, ...] = (
    "3station_forward",
    "3station_backward",
    "4station_ift_forward",
    "4station_ift_backward",
)


def merge_hist(hists: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if not hists:
        return {}
    first = hists[0]
    nb = int(first["nbins"])
    counts = np.zeros(nb, dtype=np.int64)
    sumw = np.zeros(nb, dtype=np.float64)
    sumw2 = np.zeros(nb, dtype=np.float64)
    raw = finite = uf = of = inv = 0
    for h in hists:
        if not h:
            continue
        counts += np.asarray(h["counts"], dtype=np.int64)
        sumw += np.asarray(h["sumw"], dtype=np.float64)
        sumw2 += np.asarray(h["sumw2"], dtype=np.float64)
        raw += int(h.get("raw_entries", 0))
        finite += int(h.get("finite_entries", 0))
        uf += int(h.get("underflow", 0))
        of += int(h.get("overflow", 0))
        inv += int(h.get("invalid", 0))
    return {
        "xmin": float(first["xmin"]),
        "xmax": float(first["xmax"]),
        "nbins": nb,
        "raw_entries": int(raw),
        "finite_entries": int(finite),
        "underflow": int(uf),
        "overflow": int(of),
        "invalid": int(inv),
        "counts": counts.tolist(),
        "sumw": sumw.tolist(),
        "sumw2": sumw2.tolist(),
    }


def hist_quantiles(hist: Mapping[str, Any], qs: Sequence[float] = (0.15865, 0.5, 0.84135, 0.95)) -> dict[str, float | None]:
    if not hist or not hist.get("counts"):
        return {f"q{int(round(q * 100))}": None for q in qs}
    cnt = np.asarray(hist["counts"], dtype=np.float64)
    uf = float(hist.get("underflow", 0))
    of = float(hist.get("overflow", 0))
    tot = uf + float(np.sum(cnt)) + of
    if tot <= 0:
        return {f"q{int(round(q * 100))}": None for q in qs}
    xmin = float(hist["xmin"])
    xmax = float(hist["xmax"])
    edges = np.linspace(xmin, xmax, int(hist["nbins"]) + 1)
    cdf = np.cumsum(cnt) + uf
    out: dict[str, float | None] = {}
    for q in qs:
        target = q * tot
        if target <= uf:
            val = xmin
        elif target >= uf + float(np.sum(cnt)):
            val = xmax
        else:
            idx = int(np.searchsorted(cdf, target, side="left"))
            idx = min(max(idx, 0), len(cnt) - 1)
            prev = uf if idx == 0 else float(cdf[idx - 1])
            frac = (target - prev) / max(float(cnt[idx]), 1.0)
            val = float(edges[idx] + frac * (edges[idx + 1] - edges[idx]))
        out[f"q{int(round(q * 100))}"] = val
    return out


def hist_iqr68_median(hist: Mapping[str, Any]) -> tuple[float | None, float | None]:
    q = hist_quantiles(hist, (0.15865, 0.5, 0.84135))
    q16, q50, q84 = q["q16"], q["q50"], q["q84"]
    if q16 is None or q50 is None or q84 is None:
        return None, None
    return 0.5 * (q84 - q16), q50


def merge_mc_dataset(shards_root: Path, dataset_id: str, expected_events: int) -> dict[str, Any]:
    ds_dir = shards_root / "mc" / dataset_id
    if not ds_dir.is_dir():
        raise FileNotFoundError(f"Missing MC shard directory: {ds_dir}")

    shard_dirs = sorted(p for p in ds_dir.iterdir() if p.is_dir() and (p / "summary.json").is_file())
    if not shard_dirs:
        raise RuntimeError(f"No completed shards under {ds_dir}")

    # Enforce 0 duplicate (file_id, entry) coverage across mixed 200/250-evt & 50-evt sub-shards
    seen_ranges: dict[str, list[tuple[int, int, str]]] = {}
    total_ev_check = 0
    for sd in shard_dirs:
        s = json.loads((sd / "summary.json").read_text())
        if s.get("status") != "ok":
            raise RuntimeError(f"Non-ok shard summary: {sd}")
        fid = str(s["file_id"])
        sk = int(s["skip_events"])
        nv = int(s["nevents"])
        seen_ranges.setdefault(fid, []).append((sk, sk + nv, sd.name))
        total_ev_check += nv
    for fid, ivals in seen_ranges.items():
        ivals.sort()
        for prev, cur in zip(ivals, ivals[1:]):
            if cur[0] < prev[1]:
                raise ValueError(f"Overlapping shard range in {dataset_id}/{fid}: {prev} vs {cur}")
    if total_ev_check != expected_events:
        raise ValueError(f"Total event coverage mismatch for {dataset_id}: got {total_ev_check}, expected {expected_events}")

    # 1. Merge mr_matrix_reduce outputs for all 4 CKF modes (enforces 0 duplicate EventKeys & exact coverage)
    modes_reduced: dict[str, Any] = {}
    for mode in MC_MODES:
        sh_list = [json.loads((sd / f"{mode}_metrics.json").read_text()) for sd in shard_dirs]
        modes_reduced[mode] = merge_arm_shards(sh_list, expected_events=expected_events, n_boot=500)

    # 2. Merge mc_extra_and_phys.json (q/p hists, dp_pair OS/SS/swap, 3st/4st merge PHYS, POCA vertexing)
    extras = [json.loads((sd / "mc_extra_and_phys.json").read_text()) for sd in shard_dirs]
    summaries = [json.loads((sd / "summary.json").read_text()) for sd in shard_dirs]

    extra_merged: dict[str, Any] = {}
    for mode in MC_MODES:
        elist = [e["summary_extra"][mode] for e in extras]
        h_qop = merge_hist([x["hist_qop_res"] for x in elist])
        h_prat = merge_hist([x["hist_p_ratio"] for x in elist])
        iqr_qop, med_qop = hist_iqr68_median(h_qop)

        qop_by_p: dict[str, Any] = {}
        for lbl in P_BIN_LABELS:
            hp = merge_hist([x["qop_res_by_p"][lbl]["hist"] for x in elist])
            iqr_p, med_p = hist_iqr68_median(hp)
            qop_by_p[lbl] = {"hist": hp, "iqr68": iqr_p, "median": med_p, "n": hp.get("finite_entries", 0)}

        cm = {
            k: sum(int(x["charge_matrix"][k]) for x in elist)
            for k in (
                "true_pos_total",
                "true_pos_reco_pos",
                "true_pos_reco_neg",
                "true_neg_total",
                "true_neg_reco_pos",
                "true_neg_reco_neg",
            )
        }
        dp = {
            k: sum(int(x["dp_pair"][k]) for x in elist)
            for k in ("n_events_os_fid", "n_events_2trk", "n_events_os", "n_events_ss_pp", "n_events_ss_mm", "n_events_swap")
        }
        n_os_fid = dp["n_events_os_fid"]
        dp_rates = {
            "eff_2trk": wilson_interval(dp["n_events_2trk"], n_os_fid),
            "eff_os": wilson_interval(dp["n_events_os"], n_os_fid),
            "rate_ss": wilson_interval(dp["n_events_ss_pp"] + dp["n_events_ss_mm"], n_os_fid),
            "rate_swap": wilson_interval(dp["n_events_swap"], n_os_fid),
        }
        extra_merged[mode] = {
            "n_events": sum(int(x["n_events"]) for x in elist),
            "n_fid_total": sum(int(x["n_fid_total"]) for x in elist),
            "n_primary": sum(int(x["n_primary"]) for x in elist),
            "n_half_tail": sum(int(x["n_half_tail"]) for x in elist),
            "charge_matrix": cm,
            "dp_pair": dp,
            "dp_pair_rates": dp_rates,
            "qop_res_iqr68": iqr_qop,
            "qop_res_median": med_qop,
            "hist_qop_res": h_qop,
            "hist_p_ratio": h_prat,
            "qop_res_by_p": qop_by_p,
        }

    # Merge PHYS modes (3station_merge, 4station_ift_merge, and 3station_forward_phys for DP)
    phys_keys = sorted(extras[0]["phys_modes"].keys())
    phys_merged: dict[str, Any] = {}
    for pk in phys_keys:
        plist = [e["phys_modes"][pk] for e in extras]
        mm_fid = sum(int(x["muon_merge_truth"]["n_fid_events"]) for x in plist)
        mm_reco = sum(int(x["muon_merge_truth"]["n_reco"]) for x in plist)
        mm_cq = sum(int(x["muon_merge_truth"]["n_correct_q"]) for x in plist)
        mm_wq = sum(int(x["muon_merge_truth"]["n_wrong_q"]) for x in plist)
        mm_ht = sum(int(x["muon_merge_truth"]["n_half_tail"]) for x in plist)
        mm_hqop = merge_hist([x["muon_merge_truth"]["hist_qop_res"] for x in plist])
        mm_iqr, mm_med = hist_iqr68_median(mm_hqop)
        mm_by_p = {}
        for lbl in P_BIN_LABELS:
            hp = merge_hist([x["muon_merge_truth"]["qop_res_by_p"][lbl]["hist"] for x in plist])
            iqr_p, med_p = hist_iqr68_median(hp)
            mm_by_p[lbl] = {"hist": hp, "iqr68": iqr_p, "median": med_p, "n": hp.get("finite_entries", 0)}

        # POCA vertex histograms & summary
        n_vtx = sum(int(x["poca_vertex"]["n_vertices"]) for x in plist)
        h_vx = merge_hist([x["poca_vertex"]["hist_vertex_x"] for x in plist])
        h_vy = merge_hist([x["poca_vertex"]["hist_vertex_y"] for x in plist])
        h_vz = merge_hist([x["poca_vertex"]["hist_vertex_z"] for x in plist])
        h_vdz = merge_hist([x["poca_vertex"]["hist_vertex_dz_truth"] for x in plist])
        h_vc2 = merge_hist([x["poca_vertex"]["hist_vertex_chi2"] for x in plist])
        h_vpz0 = merge_hist([x["poca_vertex"]["hist_vertex_pz0"] for x in plist])
        vx_iqr, vx_med = hist_iqr68_median(h_vx)
        vy_iqr, vy_med = hist_iqr68_median(h_vy)
        vz_iqr, vz_med = hist_iqr68_median(h_vz)
        vdz_iqr, vdz_med = hist_iqr68_median(h_vdz)
        vc2_iqr, vc2_med = hist_iqr68_median(h_vc2)
        vpz0_iqr, vpz0_med = hist_iqr68_median(h_vpz0)

        phys_merged[pk] = {
            "n_events": sum(int(x["n_events"]) for x in plist),
            "total_long_tracks": sum(int(x["total_long_tracks"]) for x in plist),
            "events_ge1_track": sum(int(x["events_ge1_track"]) for x in plist),
            "events_ge2_tracks": sum(int(x["events_ge2_tracks"]) for x in plist),
            "n_good95_tracks": sum(int(x["n_good95_tracks"]) for x in plist),
            "events_good95_ge1": sum(int(x["events_good95_ge1"]) for x in plist),
            "events_good95_ge2": sum(int(x["events_good95_ge2"]) for x in plist),
            "muon_merge_truth": {
                "n_fid_events": mm_fid,
                "n_reco": mm_reco,
                "n_correct_q": mm_cq,
                "n_wrong_q": mm_wq,
                "n_half_tail": mm_ht,
                "eff": wilson_interval(mm_reco, mm_fid),
                "charge_misid": wilson_interval(mm_wq, mm_reco),
                "half_tail": wilson_interval(mm_ht, mm_reco),
                "qop_res_iqr68": mm_iqr,
                "qop_res_median": mm_med,
                "hist_qop_res": mm_hqop,
                "qop_res_by_p": mm_by_p,
            },
            "poca_vertex": {
                "n_vertices": n_vtx,
                "vertex_rate": wilson_interval(n_vtx, sum(int(x["n_events"]) for x in plist)),
                "vertex_x_median_mm": vx_med,
                "vertex_x_iqr68_mm": vx_iqr,
                "vertex_y_median_mm": vy_med,
                "vertex_y_iqr68_mm": vy_iqr,
                "vertex_z_median_mm": vz_med,
                "vertex_z_iqr68_mm": vz_iqr,
                "vertex_dz_truth_median_mm": vdz_med,
                "vertex_dz_truth_iqr68_mm": vdz_iqr,
                "vertex_chi2_median": vc2_med,
                "vertex_pz0_median_GeV": vpz0_med,
                "hist_vertex_x": h_vx,
                "hist_vertex_y": h_vy,
                "hist_vertex_z": h_vz,
                "hist_vertex_dz_truth": h_vdz,
                "hist_vertex_chi2": h_vc2,
                "hist_vertex_pz0": h_vpz0,
            },
        }

    return {
        "dataset_id": dataset_id,
        "n_shards": len(shard_dirs),
        "default_flags_verified": summaries[0].get("default_flags", {}),
        "modes": modes_reduced,
        "extra": extra_merged,
        "phys": phys_merged,
    }


def merge_overlay(shards_root: Path) -> dict[str, Any]:
    ov_root = shards_root / "overlay"
    files = sorted(ov_root.rglob("overlay_metrics.json"))
    if not files:
        raise FileNotFoundError(f"No overlay_metrics.json under {ov_root}")

    reg_names = (
        "global",
        "crater_dY0_13_21mm",
        "small_dY0_lt8mm",
        "large_dY0_ge25mm",
        "close_dR1_lt5mm",
        "mid_dR1_5_20mm",
        "wide_dR1_ge20mm",
    )
    cnt_keys = ("den", "pass_c2r", "pass_lt2", "pass_ge2", "pass_matched", "lt0", "lt1", "lt_ge3", "lt2_fail_c2r")

    splits: dict[str, dict[str, Any]] = {}
    for sp in ("008749", "10004X", "combined"):
        splits[sp] = {
            "raw_events": 0,
            "den_events": 0,
            "n_shards": 0,
            "regions": {r: {k: 0 for k in cnt_keys} for r in reg_names},
            "profile_dy0": {k: [0] * 25 for k in ("den", "pass_c2r", "pass_ge2", "pass_matched")},
            "profile_dr1": {k: [0] * 25 for k in ("den", "pass_c2r", "pass_ge2", "pass_matched")},
        }

    for fp in files:
        d = json.loads(fp.read_text())
        ds = str(d["dataset_id"])
        for sp in (ds, "combined"):
            t = splits[sp]
            t["raw_events"] += int(d["raw_events"])
            t["den_events"] += int(d["den_events"])
            t["n_shards"] += 1
            for r in reg_names:
                for k in cnt_keys:
                    t["regions"][r][k] += int(d["regions"][r][k])
            for pk in ("profile_dy0", "profile_dr1"):
                for k in ("den", "pass_c2r", "pass_ge2", "pass_matched"):
                    for b in range(25):
                        t[pk][k][b] += int(d[pk][k][b])

    # Add Wilson intervals
    for sp, t in splits.items():
        reg_rates: dict[str, Any] = {}
        for r, rc in t["regions"].items():
            den = rc["den"]
            reg_rates[r] = {
                **rc,
                "c2r": wilson_interval(rc["pass_c2r"], den),
                "ge2": wilson_interval(rc["pass_ge2"], den),
                "lt2": wilson_interval(rc["pass_lt2"], den),
                "matched": wilson_interval(rc["pass_matched"], den),
            }
        t["regions_rates"] = reg_rates

    return {
        "n_shards": len(files),
        "total_events_raw": splits["combined"]["raw_events"],
        "total_events_den": splits["combined"]["den_events"],
        "splits": splits,
    }


def match_realdata_pixel_preshower(rot_npz: Path, unrot_npz: Path) -> dict[str, Any]:
    """EventID-matched track comparison between rotated default and --no-geometryRotation on real data."""
    if not (rot_npz.is_file() and unrot_npz.is_file()):
        return {"present": False}
    dr = np.load(rot_npz)
    du = np.load(unrot_npz)

    # Index single-track events by eventID for unambiguous 1-to-1 matching
    def single_track_index(d: Any) -> dict[int, int]:
        eids = d["eventID"]
        vals, cnts = np.unique(eids, return_counts=True)
        single = set(int(v) for v, c in zip(vals, cnts) if c == 1)
        return {int(eid): idx for idx, eid in enumerate(eids) if int(eid) in single}

    ir = single_track_index(dr)
    iu = single_track_index(du)
    common_eids = sorted(set(ir.keys()) & set(iu.keys()))
    if not common_eids:
        return {"present": True, "n_matched_single_track_events": 0}

    r_idx = np.asarray([ir[e] for e in common_eids], dtype=np.int64)
    u_idx = np.asarray([iu[e] for e in common_eids], dtype=np.int64)

    pix_cols = [k for k in dr.files if k.startswith("Track_X_at") or k.startswith("Track_Y_at")]
    diffs: dict[str, Any] = {}
    for col in sorted(pix_cols):
        if col not in du.files:
            continue
        vr = dr[col][r_idx].astype(np.float64)
        vu = du[col][u_idx].astype(np.float64)
        ok = np.isfinite(vr) & np.isfinite(vu) & (np.abs(vr) < 1e5) & (np.abs(vu) < 1e5)
        if not np.any(ok):
            diffs[col] = {"n_matched_valid": 0}
            continue
        ad = np.abs(vr[ok] - vu[ok])
        sd = vr[ok] - vu[ok]
        diffs[col] = {
            "n_matched_valid": int(np.sum(ok)),
            "median_abs_diff_mm": float(np.median(ad)),
            "q95_abs_diff_mm": float(np.quantile(ad, 0.95)),
            "max_abs_diff_mm": float(np.max(ad)),
            "mean_signed_diff_mm": float(np.mean(sd)),
            "iqr68_signed_diff_mm": float(0.5 * (np.quantile(sd, 0.84135) - np.quantile(sd, 0.15865))),
            "hist_signed_diff_mm": {
                "xmin": -2.0,
                "xmax": 2.0,
                "nbins": 80,
                "counts": np.histogram(sd, bins=80, range=(-2.0, 2.0))[0].tolist(),
            },
        }

    # Also momentum ratio on matched single-track events
    pr = dr["Track_p0_GeV"][r_idx].astype(np.float64)
    pu = du["Track_p0_GeV"][u_idx].astype(np.float64)
    okp = np.isfinite(pr) & np.isfinite(pu) & (pr > 0) & (pu > 0)
    dp_rel = (pr[okp] - pu[okp]) / pu[okp] if np.any(okp) else np.asarray([])
    return {
        "present": True,
        "n_matched_single_track_events": len(common_eids),
        "p_rel_diff_median": float(np.median(dp_rel)) if dp_rel.size else None,
        "p_rel_diff_iqr68": float(0.5 * (np.quantile(dp_rel, 0.84135) - np.quantile(dp_rel, 0.15865))) if dp_rel.size else None,
        "pixel_preshower_matched_diffs": diffs,
    }


def merge_realdata(shards_root: Path) -> dict[str, Any]:
    rd_root = shards_root / "realdata"
    out: dict[str, Any] = {"datasets": {}, "matched_comparisons": {}}
    for dsid in ("data_2024_caloNu_015849", "data_2025_020012"):
        out["datasets"][dsid] = {}
        for tag in ("rot_default", "unrot_ctrl"):
            mp = rd_root / dsid / tag / "realdata_metrics.json"
            if mp.is_file():
                out["datasets"][dsid][tag] = json.loads(mp.read_text())
        rot_npz = rd_root / dsid / "rot_default" / "4station_ift_merge_tracks_compact.npz"
        unr_npz = rd_root / dsid / "unrot_ctrl" / "4station_ift_merge_tracks_compact.npz"
        out["matched_comparisons"][dsid] = match_realdata_pixel_preshower(rot_npz, unr_npz)
    return out


def load_frozen_baselines() -> dict[str, Any]:
    """Load frozen Stage 10 (Wave 4) & Stage 11 (Task 07) U0_baseline & R7_all_stage09 baselines."""
    base: dict[str, Any] = {"mc": {}, "overlay": {}, "realdata": {}, "stage11_110051": {}}
    for ds, tm in (
        ("100116", "3station_forward"),
        ("100116", "4station_ift_forward"),
        ("100117", "3station_forward"),
        ("100117", "4station_ift_forward"),
        ("110051", "3station_forward"),
        ("110051", "4station_ift_forward"),
        ("110033", "3station_forward"),
    ):
        p = STAGE10_ANALYSIS / f"gate_p1_{ds}_{tm}.json"
        if p.is_file():
            d = json.loads(p.read_text())
            base["mc"][f"{ds}_{tm}"] = {
                "U0_baseline": d["arms"]["U0_baseline"],
                "R7_all_stage09": d["arms"]["R7_all_stage09"],
            }
    ov_p = STAGE10_ANALYSIS / "overlay_tier2_36_16arm_summary.json"
    if ov_p.is_file():
        d = json.loads(ov_p.read_text())
        base["overlay"] = {
            arm: d["arms"][arm]
            for arm in ("Jul8_official_baseline", "U0_baseline", "R0_rot_only", "R7_all_stage09")
            if arm in d["arms"]
        }
    rd_p = STAGE10_ANALYSIS / "realdata_and_pixelps_summary.json"
    if rd_p.is_file():
        d = json.loads(rd_p.read_text())
        base["realdata"] = d.get("raw_tracking", {})
    if STAGE11_TASK07.is_file():
        d = json.loads(STAGE11_TASK07.read_text())
        if "110051" in d.get("dsid_results", {}):
            am = d["dsid_results"]["110051"]["arm_metrics"]
            base["stage11_110051"] = {
                k: am[k]["summary"] for k in ("U0_baseline", "R7_all_stage09") if k in am
            }
    return base


def _apply_style() -> None:
    fms.use_faser_style("faser")
    plt.rcParams.update(
        {
            "font.size": 10.0,
            "axes.titlesize": 10.5,
            "axes.labelsize": 9.8,
            "xtick.labelsize": 8.6,
            "ytick.labelsize": 8.6,
            "legend.fontsize": 7.8,
            "savefig.dpi": 300,
        }
    )


def _stamp(ax: plt.Axes, status: str = "Simulation Internal", desc: str = "", loc: str = "upper left") -> None:
    fms.draw_faser_label(ax=ax, experiment="FASER", status=status, desc=desc, loc=loc, fontsize=8.5)


def _save(fig: plt.Figure, out_dir: Path, pdf: PdfPages, fig_id: str, title: str, ref: str, idx_rows: list[dict[str, str]]) -> None:
    png_p = out_dir / f"{fig_id}.png"
    pdf_p = out_dir / f"{fig_id}.pdf"
    fig.savefig(png_p, dpi=300, bbox_inches="tight", facecolor="white")
    fig.savefig(pdf_p, bbox_inches="tight", facecolor="white")
    pdf.savefig(fig, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    idx_rows.append({"fig_id": fig_id, "title": title, "reference": ref, "png": str(png_p), "pdf": str(pdf_p)})


def plot_fig01_muon(mc: Mapping[str, Any], base: Mapping[str, Any], out_dir: Path, pdf: PdfPages, idx_rows: list[dict[str, str]], bin_counts: dict[str, Any]) -> None:
    _apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.6))

    # Panel (a): Normalized q/p residual across modes for 100116 & 100117
    ax = axes[0, 0]
    mode_styles = [
        ("100116", "3station_forward", "100116 $\\mu^+$ 3-st fwd", "faser:blue", "-"),
        ("100117", "3station_forward", "100117 $\\mu^-$ 3-st fwd", "faser:red", "--"),
        ("100116", "4station_ift_forward", "100116 $\\mu^+$ 4-st fwd", "faser:green", "-"),
        ("100116", "3station_backward", "100116 $\\mu^+$ 3-st bwd", "faser:orange", ":"),
    ]
    bin_counts["fig01_qop_res"] = {}
    for ds, md, lbl, col, ls in mode_styles:
        h = mc[ds]["extra"][md]["hist_qop_res"]
        edges = np.linspace(h["xmin"], h["xmax"], h["nbins"] + 1)
        cnt = np.asarray(h["counts"], dtype=np.float64)
        norm = cnt / max(np.sum(cnt) * (edges[1] - edges[0]), 1.0)
        iqr = mc[ds]["extra"][md]["qop_res_iqr68"]
        ax.stairs(norm, edges, label=f"{lbl} (IQR68={iqr:.3f})" if iqr is not None else lbl, color=col, linestyle=ls, lw=1.6)
        bin_counts["fig01_qop_res"][f"{ds}_{md}"] = h
    ax.set_xlim(-1.0, 1.0)
    ax.set_yscale("log")
    ax.set_xlabel(r"$(q/p_{\mathrm{reco}} - q/p_{\mathrm{truth}}) / |q/p_{\mathrm{truth}}|$")
    ax.set_ylabel("Normalized Density")
    ax.set_title("(a) Muon $q/p$ Resolution Core & Tail (Default ON, 50k each)")
    ax.legend(frameon=False, loc="upper right")
    ax.text(0.03, 0.05, r"Note: $dE/dx$ shifts $\mu^+$ right, $\mu^-$ left in signed $q/p$", transform=ax.transAxes, fontsize=7.2, color="#333333")
    ax.grid(alpha=0.25)
    _stamp(ax, "Simulation Internal", "100116 / 100117, 50k evts")

    # Panel (b): p-binned q/p IQR68
    ax = axes[0, 1]
    x = np.arange(len(P_BIN_LABELS))
    for ds, md, lbl, col, mk in [
        ("100116", "3station_forward", "New Default ON (100116 3-st fwd)", "faser:red", "o"),
        ("100117", "3station_forward", "New Default ON (100117 3-st fwd)", "faser:blue", "s"),
        ("100116", "4station_ift_forward", "New Default ON (100116 4-st fwd)", "faser:green", "^"),
        ("100116", "4station_ift_merge", "New Default ON (100116 4-st merge)", "faser:purple", "D"),
    ]:
        if md.endswith("merge"):
            ys = [mc[ds]["phys"][md]["muon_merge_truth"]["qop_res_by_p"][lb]["iqr68"] or np.nan for lb in P_BIN_LABELS]
        else:
            ys = [mc[ds]["extra"][md]["qop_res_by_p"][lb]["iqr68"] or np.nan for lb in P_BIN_LABELS]
        ax.plot(x, ys, marker=mk, lw=1.7, color=col, label=lbl)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{lb} GeV" for lb in P_BIN_LABELS])
    ax.set_ylabel(r"$\mathrm{IQR}_{68}[(q/p_{\mathrm{reco}} - q/p_{\mathrm{truth}})/|q/p_{\mathrm{truth}}|]$")
    ax.set_title("(b) Momentum Resolution vs $p_{\\mathrm{truth}}$ (3-st / 4-st / Merge)")
    ax.legend(frameon=False, loc="upper left")
    ax.grid(alpha=0.25)

    # Panel (c): Charge Mis-ID vs p_truth (New Default ON vs Frozen U0 & R7)
    ax = axes[1, 0]
    u0_116 = base["mc"]["100116_3station_forward"]["U0_baseline"]["p_bins"]
    r7_116 = base["mc"]["100116_3station_forward"]["R7_all_stage09"]["p_bins"]
    n_116 = mc["100116"]["modes"]["3station_forward"]["p_bins"]
    n_117 = mc["100117"]["modes"]["3station_forward"]["p_bins"]
    for series, lbl, col, mk, ls in [
        (u0_116, "Frozen base_9efc808c U0 (100116 3-st)", "faser:blue", "o", "--"),
        (r7_116, "Frozen mr_integration R7 (100116 3-st)", "faser:orange", "s", "-."),
        (n_116, "New Default ON (100116 $\\mu^+$ 3-st)", "faser:red", "o", "-"),
        (n_117, "New Default ON (100117 $\\mu^-$ 3-st)", "faser:green", "^", "-"),
    ]:
        by_lbl = {b["label"]: b for b in series} if isinstance(series, list) else series
        ys, elo, ehi = [], [], []
        for lb in P_BIN_LABELS:
            rec = by_lbl.get(lb, {})
            cmr = rec.get("charge_misid_rate") or (rec.get("charge_misid") if isinstance(rec.get("charge_misid"), dict) else {})
            r_val = cmr.get("rate")
            ys.append(r_val * 100.0 if r_val is not None else np.nan)
            elo.append((cmr.get("err_lo") or 0.0) * 100.0)
            ehi.append((cmr.get("err_hi") or 0.0) * 100.0)
        ax.errorbar(x, ys, yerr=[elo, ehi], marker=mk, linestyle=ls, lw=1.6, capsize=3, color=col, label=lbl)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{lb} GeV" for lb in P_BIN_LABELS])
    ax.set_ylabel("Charge Mis-ID Rate [%]")
    ax.set_title("(c) Charge Mis-ID vs $p_{\\mathrm{truth}}$ (95% Wilson CI)")
    ax.legend(frameon=False, loc="upper left")
    ax.grid(alpha=0.25)

    # Panel (d): Efficiency & Charge Asymmetry across all 6 modes vs baselines
    ax = axes[1, 1]
    cats = ["U0 3st", "R7 3st", "New 3st\nfwd", "New 3st\nbwd", "New 3st\nmerge", "New 4st\nfwd", "New 4st\nbwd", "New 4st\nmerge"]
    c116 = [
        base["mc"]["100116_3station_forward"]["U0_baseline"]["rates"]["charge_misid"]["rate"] * 100.0,
        base["mc"]["100116_3station_forward"]["R7_all_stage09"]["rates"]["charge_misid"]["rate"] * 100.0,
        mc["100116"]["modes"]["3station_forward"]["rates"]["charge_misid"]["rate"] * 100.0,
        mc["100116"]["modes"]["3station_backward"]["rates"]["charge_misid"]["rate"] * 100.0,
        mc["100116"]["phys"]["3station_merge"]["muon_merge_truth"]["charge_misid"]["rate"] * 100.0,
        mc["100116"]["modes"]["4station_ift_forward"]["rates"]["charge_misid"]["rate"] * 100.0,
        mc["100116"]["modes"]["4station_ift_backward"]["rates"]["charge_misid"]["rate"] * 100.0,
        mc["100116"]["phys"]["4station_ift_merge"]["muon_merge_truth"]["charge_misid"]["rate"] * 100.0,
    ]
    c117 = [
        base["mc"]["100117_3station_forward"]["U0_baseline"]["rates"]["charge_misid"]["rate"] * 100.0,
        base["mc"]["100117_3station_forward"]["R7_all_stage09"]["rates"]["charge_misid"]["rate"] * 100.0,
        mc["100117"]["modes"]["3station_forward"]["rates"]["charge_misid"]["rate"] * 100.0,
        mc["100117"]["modes"]["3station_backward"]["rates"]["charge_misid"]["rate"] * 100.0,
        mc["100117"]["phys"]["3station_merge"]["muon_merge_truth"]["charge_misid"]["rate"] * 100.0,
        mc["100117"]["modes"]["4station_ift_forward"]["rates"]["charge_misid"]["rate"] * 100.0,
        mc["100117"]["modes"]["4station_ift_backward"]["rates"]["charge_misid"]["rate"] * 100.0,
        mc["100117"]["phys"]["4station_ift_merge"]["muon_merge_truth"]["charge_misid"]["rate"] * 100.0,
    ]
    xi = np.arange(len(cats))
    w = 0.36
    ax.bar(xi - w / 2, c116, width=w, color="faser:blue", label="100116 ($\\mu^+$)")
    ax.bar(xi + w / 2, c117, width=w, color="faser:red", label="100117 ($\\mu^-$)")
    for i_c, (a, b) in enumerate(zip(c116, c117)):
        ax.text(i_c, max(a, b) + 0.015, f"|Δ|={abs(a - b):.3f}%", ha="center", va="bottom", fontsize=7.0, rotation=0)
    ax.set_xticks(xi)
    ax.set_xticklabels(cats, fontsize=7.6)
    ax.set_ylim(0.0, 0.72)
    ax.set_ylabel("Inclusive Charge Mis-ID [%]")
    ax.set_title("(d) $\\mu^+$ vs $\\mu^-$ Charge Mis-ID & Asymmetry $|\\Delta_{\\mathrm{asym}}|$")
    ax.legend(frameon=False, loc="upper right")
    ax.grid(axis="y", alpha=0.25)

    fig.suptitle("Muon MC Validation (100116 & 100117, 50k each): feat/georotation-tracking-mr Default CLI ON", fontsize=12.5, y=1.01)
    fig.tight_layout()
    _save(fig, out_dir, pdf, "fig01_muon_resolution_charge", "Muon MC 100116/100117 Resolution, Efficiency & Charge Asymmetry", "Blueprint §5.3 / Alma9 Val", idx_rows)


def plot_fig02_9layer(mc: Mapping[str, Any], base: Mapping[str, Any], out_dir: Path, pdf: PdfPages, idx_rows: list[dict[str, str]], bin_counts: dict[str, Any]) -> None:
    _apply_style()
    st_new = mc["110051"]["modes"]["3station_forward"]["states_9layer"]
    st_u0 = base["mc"]["110051_3station_forward"]["U0_baseline"]["states_9layer"]
    bin_counts["fig02_110051_9layer_pfs"] = st_new

    fig, axes = plt.subplots(3, 3, figsize=(14.5, 11.2), sharex=True)
    for si in range(3):
        for li in range(3):
            ax = axes[si, li]
            # Exact test_pResolution (commit 33ca2281): Predicted (blue), Filtered (green), Smoothed (red)
            for ckey, lbl, col, lw in [
                ("prt", "Predicted", "faser:blue", 1.3),
                ("flt", "Filtered", "faser:green", 1.3),
                ("smt", "Smoothed (Default ON)", "faser:red", 1.7),
            ]:
                h = st_new["layers"][f"{ckey}_st{si + 1}_l{li}"]
                edges = np.linspace(h["xmin"], h["xmax"], h["nbins"] + 1)
                cnt = np.asarray(h["counts"], dtype=np.float64)
                ax.stairs(cnt, edges, color=col, lw=lw, label=f"{lbl} ({h['raw_entries']:,})" if (si == 0 and li == 0) else None)
            # Dashed U0 Smoothed reference
            hu0 = st_u0["layers"][f"smt_st{si + 1}_l{li}"]
            edges_u = np.linspace(hu0["xmin"], hu0["xmax"], hu0["nbins"] + 1)
            ax.stairs(np.asarray(hu0["counts"], dtype=np.float64), edges_u, color="#444444", ls="--", lw=1.2, label=f"U0 Smoothed ({hu0['raw_entries']:,})" if (si == 0 and li == 0) else None)

            h_smt = st_new["layers"][f"smt_st{si + 1}_l{li}"]
            ax.set_title(f"Station {si + 1}, Layer {li}  (raw={h_smt['raw_entries']:,})", fontsize=9.5)
            ax.axvline(0.0, color="gray", ls=":", lw=0.8)
            ax.grid(alpha=0.2)
            if si == 2:
                ax.set_xlabel(r"$(p_{\mathrm{state}} - p_{\mathrm{truth}}) / p_{\mathrm{truth}}$")
            if li == 0:
                ax.set_ylabel("Raw Entries / Bin")
    axes[0, 0].legend(frameon=False, fontsize=7.6, loc="upper right")
    n_ev_110051 = mc["110051"]["modes"]["3station_forward"]["coverage"]["total_events"]
    _stamp(axes[0, 2], "Simulation Internal", f"110051 (20 files, {n_ev_110051:,}/20k)")
    fig.suptitle(
        f"Dark Photon 110051 ({n_ev_110051:,}/20,000 evts): Exact test_pResolution 9-Layer P/F/S Residuals\n"
        r"(Cut: $\chi^2/\mathrm{NDF}<20,\ r_{\max}^{\mathrm{smt}}<90\ \mathrm{mm},\ \mathrm{NDF}>9$; 100 bins in $[-1.2,1.2]$)",
        fontsize=12.0,
        y=1.01,
    )
    fig.tight_layout()
    _save(fig, out_dir, pdf, "fig02_darkphoton_110051_9layer_pfs", "Dark Photon 110051 Full 20k Exact test_pResolution 9-Layer P/F/S", "geometryRotation.pdf p17; test_pResolution 33ca2281", idx_rows)


def plot_fig03_darkphoton_poca(mc: Mapping[str, Any], base: Mapping[str, Any], out_dir: Path, pdf: PdfPages, idx_rows: list[dict[str, str]], bin_counts: dict[str, Any]) -> None:
    _apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.6))

    # Panel (a): 110051 & 110033 p_reco / p_truth (log scale)
    ax = axes[0, 0]
    h_u0 = base["mc"]["110051_3station_forward"]["U0_baseline"]["histograms"]["p_ratio"]
    h_r7 = base["mc"]["110051_3station_forward"]["R7_all_stage09"]["histograms"]["p_ratio"]
    h_110051 = mc["110051"]["modes"]["3station_forward"]["histograms"]["p_ratio"]
    h_110033 = mc["110033"]["modes"]["3station_forward"]["histograms"]["p_ratio"]
    bin_counts["fig03_dp_p_ratio"] = {"110051_new": h_110051, "110033_new": h_110033}

    for h, lbl, col, ls in [
        (h_u0, f"110051 Frozen U0 (tail<0.5={base['mc']['110051_3station_forward']['U0_baseline']['rates']['half_tail_frac']['rate']*100:.2f}%)", "faser:blue", "--"),
        (h_r7, f"110051 Frozen R7 (tail<0.5={base['mc']['110051_3station_forward']['R7_all_stage09']['rates']['half_tail_frac']['rate']*100:.2f}%)", "faser:orange", "-."),
        (h_110051, f"110051 New Default ON (tail<0.5={mc['110051']['modes']['3station_forward']['rates']['half_tail_frac']['rate']*100:.2f}%)", "faser:red", "-"),
        (h_110033, f"110033 New Default ON (tail<0.5={mc['110033']['modes']['3station_forward']['rates']['half_tail_frac']['rate']*100:.2f}%)", "faser:green", "-"),
    ]:
        edges = np.linspace(h["xmin"], h["xmax"], h["nbins"] + 1)
        cnt = np.asarray(h["counts"], dtype=np.float64)
        norm = cnt / max(np.sum(cnt), 1.0)
        ax.stairs(norm, edges, color=col, linestyle=ls, lw=1.6, label=lbl)
    ax.axvline(0.5, color="black", ls=":", lw=1.0)
    ax.set_yscale("log")
    ax.set_xlim(0.0, 2.5)
    ax.set_xlabel(r"$p_{\mathrm{reco}} / p_{\mathrm{truth}}$")
    ax.set_ylabel("Fraction / Bin")
    ax.set_title("(a) Dark Photon Momentum Ratio $p_{\\mathrm{reco}}/p_{\\mathrm{truth}}$ (3-st fwd)")
    ax.legend(frameon=False, loc="upper right", fontsize=7.4)
    ax.grid(alpha=0.25)
    _stamp(ax, "Simulation Internal", "110051 (20k) & 110033 (10k)")

    # Panel (b): 2-Track OS / SS / Swap & Half-Tail Scorecard
    ax = axes[0, 1]
    labels = ["110051\nOS Eff", "110051\nSS Rate", "110051\nHalf-Tail", "110033\nOS Eff", "110033\nHalf-Tail"]
    s11_u0 = base["stage11_110051"].get("U0_baseline", {})
    s11_r7 = base["stage11_110051"].get("R7_all_stage09", {})
    u0_vals = [
        s11_u0.get("dp_pair", {}).get("eff_os", 0.4016) * 100.0,
        s11_u0.get("dp_pair", {}).get("rate_ss", 0.0831) * 100.0,
        base["mc"]["110051_3station_forward"]["U0_baseline"]["rates"]["half_tail_frac"]["rate"] * 100.0,
        base["mc"]["110033_3station_forward"]["U0_baseline"]["rates"]["pair_eff_c2r_os"]["rate"] * 100.0,
        base["mc"]["110033_3station_forward"]["U0_baseline"]["rates"]["half_tail_frac"]["rate"] * 100.0,
    ]
    r7_vals = [
        s11_r7.get("dp_pair", {}).get("eff_os", 0.4959) * 100.0,
        s11_r7.get("dp_pair", {}).get("rate_ss", 0.0215) * 100.0,
        base["mc"]["110051_3station_forward"]["R7_all_stage09"]["rates"]["half_tail_frac"]["rate"] * 100.0,
        base["mc"]["110033_3station_forward"]["R7_all_stage09"]["rates"]["pair_eff_c2r_os"]["rate"] * 100.0,
        base["mc"]["110033_3station_forward"]["R7_all_stage09"]["rates"]["half_tail_frac"]["rate"] * 100.0,
    ]
    new_vals = [
        mc["110051"]["extra"]["3station_forward"]["dp_pair_rates"]["eff_os"]["rate"] * 100.0,
        mc["110051"]["extra"]["3station_forward"]["dp_pair_rates"]["rate_ss"]["rate"] * 100.0,
        mc["110051"]["modes"]["3station_forward"]["rates"]["half_tail_frac"]["rate"] * 100.0,
        mc["110033"]["modes"]["3station_forward"]["rates"]["pair_eff_c2r_os"]["rate"] * 100.0,
        mc["110033"]["modes"]["3station_forward"]["rates"]["half_tail_frac"]["rate"] * 100.0,
    ]
    xi = np.arange(len(labels))
    w = 0.26
    ax.bar(xi - w, u0_vals, width=w, color="faser:blue", label="Frozen U0 (base_9efc808c)")
    ax.bar(xi, r7_vals, width=w, color="faser:orange", label="Frozen R7 (mr_integration)")
    ax.bar(xi + w, new_vals, width=w, color="faser:red", label="New Default ON (feat/georot-mr)")
    for i_x, nv in enumerate(new_vals):
        ax.text(i_x + w, nv + 0.8, f"{nv:.2f}%", ha="center", va="bottom", fontsize=7.0)
    ax.set_xticks(xi)
    ax.set_xticklabels(labels)
    ax.set_ylim(0.0, 84.0)
    ax.set_ylabel("Rate / Fraction [%]")
    ax.set_title("(b) Dark Photon 2-Track OS, SS & Half-Tail Benchmark")
    ax.legend(frameon=False, loc="upper right", fontsize=7.5)
    ax.grid(axis="y", alpha=0.25)

    # Panel (c): POCA vertex_z & dz_truth in physical FASER frame
    ax = axes[1, 0]
    bin_counts["fig03_poca_z"] = {}
    for ds, pmode, lbl, col, ls in [
        ("110051", "3station_forward_phys", "110051 3-st fwd", "faser:red", "-"),
        ("110051", "4station_ift_merge", "110051 4-st merge", "faser:blue", "--"),
        ("110033", "3station_forward_phys", "110033 3-st fwd", "faser:green", "-."),
    ]:
        pv = mc[ds]["phys"][pmode]["poca_vertex"]
        h = pv["hist_vertex_z"]
        edges = np.linspace(h["xmin"], h["xmax"], h["nbins"] + 1)
        cnt = np.asarray(h["counts"], dtype=np.float64)
        ax.stairs(cnt / max(np.sum(cnt), 1.0), edges, color=col, linestyle=ls, lw=1.6, label=f"{lbl} (N_vtx={pv['n_vertices']:,})")
        bin_counts["fig03_poca_z"][f"{ds}_{pmode}"] = h
    ax.set_xlabel(r"POCA Reconstructed $z_{\mathrm{vertex}}$ [mm] (Physical FASER Frame)")
    ax.set_ylabel("Fraction / Bin")
    ax.set_title("(c) POCA Vertex Longitudinal Coordinate $z_{\\mathrm{FASER}}$")
    ax.legend(frameon=False, loc="upper left")
    ax.grid(alpha=0.25)

    # Panel (d): POCA vertex z residual (z_reco - z_truth) and vertex_pz0
    ax = axes[1, 1]
    for ds, pmode, lbl, col, ls in [
        ("110051", "3station_forward_phys", "110051 3-st fwd", "faser:red", "-"),
        ("110051", "3station_merge", "110051 3-st merge", "faser:orange", "--"),
        ("110033", "3station_forward_phys", "110033 3-st fwd", "faser:green", "-."),
    ]:
        pv = mc[ds]["phys"][pmode]["poca_vertex"]
        h = pv["hist_vertex_dz_truth"]
        edges = np.linspace(h["xmin"], h["xmax"], h["nbins"] + 1)
        cnt = np.asarray(h["counts"], dtype=np.float64)
        med = pv["vertex_dz_truth_median_mm"]
        iqr = pv["vertex_dz_truth_iqr68_mm"]
        ax.stairs(cnt / max(np.sum(cnt), 1.0), edges, color=col, linestyle=ls, lw=1.6,
                  label=f"{lbl} (med={med:.1f}, IQR68={iqr:.1f} mm)" if med is not None else lbl)
    ax.axvline(0.0, color="gray", ls=":", lw=1.0)
    ax.set_xlabel(r"$z_{\mathrm{POCA}} - z_{\mathrm{truth}}$ [mm] (Physical FASER Frame)")
    ax.set_ylabel("Fraction / Bin")
    ax.set_title("(d) POCA Vertex $z$ Residual vs Truth Decay Vertex")
    ax.legend(frameon=False, loc="upper right", fontsize=7.5)
    ax.grid(alpha=0.25)

    fig.suptitle("Dark Photon MC (110051 20k & 110033 10k): 2-Track Pair Performance & POCA Vertexing", fontsize=12.5, y=1.01)
    fig.tight_layout()
    _save(fig, out_dir, pdf, "fig03_darkphoton_110051_110033_poca", "Dark Photon 110051/110033 2-Track OS/SS/Swap, Half-Tail & POCA Vertexing", "Blueprint §5.3 POCA & Dark Photon", idx_rows)


def plot_fig04_overlay(ov: Mapping[str, Any], base: Mapping[str, Any], out_dir: Path, pdf: PdfPages, idx_rows: list[dict[str, str]], bin_counts: dict[str, Any]) -> None:
    _apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.6))
    centers = np.arange(25) * 2.0 + 1.0

    def _prof_rate(prof: Mapping[str, Any], key: str = "pass_c2r") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        den = np.asarray(prof["den"], dtype=np.float64)
        k = np.asarray(prof[key], dtype=np.float64)
        rates, elo, ehi = [], [], []
        for ki, di in zip(k, den):
            wi = wilson_interval(int(ki), int(di))
            rates.append((wi["rate"] or np.nan) * 100.0)
            elo.append((wi["err_lo"] or 0.0) * 100.0)
            ehi.append((wi["err_hi"] or 0.0) * 100.0)
        return np.asarray(rates), np.asarray(elo), np.asarray(ehi)

    b_ov = base["overlay"]
    new_comb = ov["splits"]["combined"]
    bin_counts["fig04_overlay_profiles"] = {"profile_dy0": new_comb["profile_dy0"], "profile_dr1": new_comb["profile_dr1"]}

    # Panel (a): C2R efficiency vs |dY0| (16 mm crater check!)
    ax = axes[0, 0]
    ax.axvspan(13.0, 21.0, color="faser:red", alpha=0.10, label="16 mm Crater [13, 21] mm")
    for prof, lbl, col, mk, ls in [
        (b_ov["Jul8_official_baseline"]["combined"]["profile_dy0"], "Jul8 Official Baseline", "#595959", "v", ":"),
        (b_ov["U0_baseline"]["combined"]["profile_dy0"], "Frozen U0 (base_9efc808c)", "faser:blue", "o", "--"),
        (b_ov["R7_all_stage09"]["combined"]["profile_dy0"], "Frozen R7 (mr_integration)", "faser:orange", "s", "-."),
        (new_comb["profile_dy0"], "New Default ON (feat/georot-mr)", "faser:red", "o", "-"),
    ]:
        r, el, eh = _prof_rate(prof)
        ax.errorbar(centers, r, yerr=[el, eh], color=col, marker=mk, ms=4, linestyle=ls, lw=1.6, capsize=2, label=lbl)
    ax.set_xlim(0.0, 50.0)
    ax.set_ylim(45.0, 102.0)
    ax.set_xlabel(r"Truth Pair Separation $|\Delta y_0|$ [mm]")
    ax.set_ylabel("2-Track C2R Efficiency [%]")
    ax.set_title("(a) Overlay 2-Track Efficiency vs $|\\Delta y_0|$ (16 mm Crater Elimination)")
    ax.legend(frameon=False, loc="lower right", fontsize=7.5)
    ax.grid(alpha=0.25)
    _stamp(ax, "Internal", "36 Tier-2 Shards (908,731 evts)")

    # Panel (b): C2R efficiency vs dR1
    ax = axes[0, 1]
    ax.axvspan(0.0, 5.0, color="faser:blue", alpha=0.09, label="Close Pair $\\Delta r_1 < 5$ mm")
    for prof, lbl, col, mk, ls in [
        (b_ov["U0_baseline"]["combined"]["profile_dr1"], "Frozen U0 (base_9efc808c)", "faser:blue", "o", "--"),
        (b_ov["R7_all_stage09"]["combined"]["profile_dr1"], "Frozen R7 (mr_integration)", "faser:orange", "s", "-."),
        (new_comb["profile_dr1"], "New Default ON (feat/georot-mr)", "faser:red", "o", "-"),
    ]:
        r, el, eh = _prof_rate(prof)
        ax.errorbar(centers, r, yerr=[el, eh], color=col, marker=mk, ms=4, linestyle=ls, lw=1.6, capsize=2, label=lbl)
    ax.set_xlim(0.0, 50.0)
    ax.set_ylim(20.0, 102.0)
    ax.set_xlabel(r"Truth Pair Separation $\Delta r_1$ at Station 1 [mm]")
    ax.set_ylabel("2-Track C2R Efficiency [%]")
    ax.set_title("(b) Overlay 2-Track Efficiency vs $\\Delta r_1$")
    ax.legend(frameon=False, loc="lower right", fontsize=7.6)
    ax.grid(alpha=0.25)

    # Panel (c): Data 008749 vs MC 10004X in Crater & Close Pair
    ax = axes[1, 0]
    for sp, lbl_sp, col, ls in [("008749", "Data 008749 (New Default ON)", "faser:red", "-"), ("10004X", "MC 10004X (New Default ON)", "faser:green", "-")]:
        r, el, eh = _prof_rate(ov["splits"][sp]["profile_dy0"])
        ax.errorbar(centers, r, yerr=[el, eh], color=col, marker="o", ms=4, ls=ls, lw=1.6, label=lbl_sp)
    for sp, lbl_sp, col in [("008749", "Data 008749 (Frozen U0)", "faser:blue"), ("10004X", "MC 10004X (Frozen U0)", "#7f7f7f")]:
        r, el, eh = _prof_rate(b_ov["U0_baseline"][sp]["profile_dy0"])
        ax.plot(centers, r, color=col, ls="--", lw=1.3, label=lbl_sp)
    ax.axvspan(13.0, 21.0, color="faser:red", alpha=0.08)
    ax.set_xlim(0.0, 50.0)
    ax.set_ylim(45.0, 102.0)
    ax.set_xlabel(r"$|\Delta y_0|$ [mm]")
    ax.set_ylabel("2-Track C2R Efficiency [%]")
    ax.set_title("(c) Overlay Data (008749) vs MC (10004X) Breakdown")
    ax.legend(frameon=False, loc="lower right", fontsize=7.6)
    ax.grid(alpha=0.25)

    # Panel (d): 7-region scorecard bars
    ax = axes[1, 1]
    rkeys = ["global", "crater_dY0_13_21mm", "small_dY0_lt8mm", "large_dY0_ge25mm", "close_dR1_lt5mm", "mid_dR1_5_20mm", "wide_dR1_ge20mm"]
    rlbls = ["Global", "Crater\n13-21", "|Δy0|\n<8", "|Δy0|\n>=25", "Δr1\n<5", "Δr1\n5-20", "Δr1\n>=20"]
    u0_r = [b_ov["U0_baseline"]["combined"]["regions"][k]["c2r"]["rate"] * 100.0 for k in rkeys]
    r7_r = [b_ov["R7_all_stage09"]["combined"]["regions"][k]["c2r"]["rate"] * 100.0 for k in rkeys]
    nw_r = [new_comb["regions_rates"][k]["c2r"]["rate"] * 100.0 for k in rkeys]
    xi = np.arange(len(rkeys))
    w = 0.26
    ax.bar(xi - w, u0_r, width=w, color="faser:blue", label="Frozen U0")
    ax.bar(xi, r7_r, width=w, color="faser:orange", label="Frozen R7")
    ax.bar(xi + w, nw_r, width=w, color="faser:red", label="New Default ON")
    for i_x, nv in enumerate(nw_r):
        ax.text(i_x + w, nv + 0.8, f"{nv:.1f}", ha="center", va="bottom", fontsize=6.8)
    ax.set_xticks(xi)
    ax.set_xticklabels(rlbls, fontsize=8.0)
    ax.set_ylim(0.0, 115.0)
    ax.set_ylabel("2-Track C2R Efficiency [%]")
    ax.set_title("(d) 7-Region 2-Track Efficiency Scorecard (Combined 36 Shards)")
    ax.legend(frameon=False, loc="upper center", ncol=3, fontsize=7.6)
    ax.grid(axis="y", alpha=0.25)

    fig.suptitle("Overlay Tier-2 Validation (36 Shards, 008749 + 10004X, 908,731 Events)", fontsize=12.5, y=1.01)
    fig.tight_layout()
    _save(fig, out_dir, pdf, "fig04_overlay_2track_separation", "Overlay 36-Shard 2-Track Efficiency vs Separation & 16 mm Dip Elimination", "Stage 08/09/10 Overlay Protocol", idx_rows)


def plot_fig05_realdata(rd: Mapping[str, Any], base: Mapping[str, Any], out_dir: Path, pdf: PdfPages, idx_rows: list[dict[str, str]], bin_counts: dict[str, Any]) -> None:
    _apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(13.5, 9.6))

    d49_rot = rd["datasets"]["data_2024_caloNu_015849"]["rot_default"]["modes"]["4station_ift_merge"]
    d49_unr = rd["datasets"]["data_2024_caloNu_015849"]["unrot_ctrl"]["modes"]["4station_ift_merge"]
    d12_rot = rd["datasets"]["data_2025_020012"]["rot_default"]["modes"]["4station_ift_merge"]
    d12_unr = rd["datasets"]["data_2025_020012"]["unrot_ctrl"]["modes"]["4station_ift_merge"]
    bin_counts["fig05_realdata"] = {
        "015849_rot_log10p": d49_rot["hist_track_log10p"],
        "020012_rot_log10p": d12_rot["hist_track_log10p"],
        "020012_unr_log10p": d12_unr["hist_track_log10p"],
    }

    # Panel (a): Track log10(p) spectrum on full segments 015849 & 020012
    ax = axes[0, 0]
    for m, lbl, col, ls in [
        (d49_rot, f"015849 Rot Default ON (N={d49_rot['total_long_tracks']:,}, med={d49_rot['track_p_GeV_stats']['median']:.0f} GeV)", "faser:red", "-"),
        (d49_unr, f"015849 --no-geoRot (N={d49_unr['total_long_tracks']:,}, med={d49_unr['track_p_GeV_stats']['median']:.0f} GeV)", "faser:blue", "--"),
        (d12_rot, f"020012 Rot Default ON (N={d12_rot['total_long_tracks']:,}, med={d12_rot['track_p_GeV_stats']['median']:.0f} GeV)", "faser:green", "-"),
        (d12_unr, f"020012 --no-geoRot (N={d12_unr['total_long_tracks']:,}, med={d12_unr['track_p_GeV_stats']['median']:.0f} GeV)", "faser:orange", ":"),
    ]:
        h = m["hist_track_log10p"]
        edges = np.linspace(h["xmin"], h["xmax"], h["nbins"] + 1)
        cnt = np.asarray(h["counts"], dtype=np.float64)
        ax.stairs(cnt / max(np.sum(cnt), 1.0), edges, color=col, ls=ls, lw=1.5, label=lbl)
    ax.set_xlabel(r"$\log_{10}(p_{\mathrm{reco}}\ [\mathrm{GeV}])$")
    ax.set_ylabel("Fraction / Bin")
    ax.set_ylim(0.0, 0.042)
    ax.set_title("(a) Full-Segment Real Data Momentum Spectrum (4-st IFT Merge)")
    ax.legend(frameon=False, loc="upper right", fontsize=6.9)
    ax.grid(alpha=0.25)
    _stamp(ax, "Internal", "015849 (2024) & 020012 (2025)", loc="upper left")

    # Panel (b): chi2/ndof spectrum
    ax = axes[0, 1]
    for m, lbl, col, ls in [
        (d49_rot, f"015849 Rot Default (med={d49_rot['track_chi2_ndof_stats']['median']:.2f})", "faser:red", "-"),
        (d49_unr, f"015849 --no-geoRot (med={d49_unr['track_chi2_ndof_stats']['median']:.2f})", "faser:blue", "--"),
        (d12_rot, f"020012 Rot Default (med={d12_rot['track_chi2_ndof_stats']['median']:.2f})", "faser:green", "-"),
        (d12_unr, f"020012 --no-geoRot (med={d12_unr['track_chi2_ndof_stats']['median']:.2f})", "faser:orange", ":"),
    ]:
        h = m["hist_chi2_ndof"]
        edges = np.linspace(h["xmin"], h["xmax"], h["nbins"] + 1)
        cnt = np.asarray(h["counts"], dtype=np.float64)
        ax.stairs(cnt / max(np.sum(cnt), 1.0), edges, color=col, ls=ls, lw=1.5, label=lbl)
    ax.set_xlim(0.0, 10.0)
    ax.set_xlabel(r"Track $\chi^2 / \mathrm{NDF}$")
    ax.set_ylabel("Fraction / Bin")
    ax.set_title("(b) Full-Segment Real Data Track $\\chi^2/\\mathrm{NDF}$ (4-st IFT Merge)")
    ax.legend(frameon=False, loc="upper right", fontsize=7.5)
    ax.grid(alpha=0.25)

    # Panel (c): 020012 FASERNU-05 PixelLayer0 & PreshowerFront X/Y distributions (Rot vs Unrot)
    ax = axes[1, 0]
    for br, lbl, col, ls in [
        ("Track_X_atPixelLayer0", "PixelLayer0 X (Rot Default)", "faser:red", "-"),
        ("Track_X_atPixelLayer0", "PixelLayer0 X (--no-geoRot)", "faser:blue", "--"),
        ("Track_Y_atPixelLayer0", "PixelLayer0 Y (Rot Default)", "faser:green", "-"),
        ("Track_Y_atPixelLayer0", "PixelLayer0 Y (--no-geoRot)", "faser:orange", ":"),
    ]:
        src = d12_rot if "Rot Default" in lbl else d12_unr
        if br in src["pixel_preshower"]:
            h = src["pixel_preshower"][br]["hist"]
            edges = np.linspace(h["xmin"], h["xmax"], h["nbins"] + 1)
            cnt = np.asarray(h["counts"], dtype=np.float64)
            ax.stairs(cnt / max(np.sum(cnt), 1.0), edges, color=col, ls=ls, lw=1.5, label=lbl)
    ax.set_xlabel("Extrapolated Coordinate at PixelLayer0 [mm] (Physical FASER Frame)")
    ax.set_ylabel("Fraction / Bin")
    ax.set_title("(c) Run 020012 FASERNU-05 PixelPreshower Extrapolation (Rot vs Unrot)")
    ax.legend(frameon=False, loc="upper right", fontsize=7.5)
    ax.grid(alpha=0.25)

    # Panel (d): Exact eventID-matched |X_rot - X_unrot| & |Y_rot - Y_unrot| across PixelLayer0..3 & PreshowerFront/Rear
    ax = axes[1, 1]
    mc12 = rd["matched_comparisons"].get("data_2025_020012", {})
    pdiffs = mc12.get("pixel_preshower_matched_diffs", {})
    planes = [
        ("PixelLayer0", "L0"),
        ("PixelLayer1", "L1"),
        ("PixelLayer2", "L2"),
        ("PixelLayer3", "L3"),
        ("PreshowerFront", "PS-F"),
        ("PreshowerRear", "PS-R"),
    ]
    med_x = [pdiffs.get(f"Track_X_at{p}", {}).get("median_abs_diff_mm", np.nan) for p, _ in planes]
    med_y = [pdiffs.get(f"Track_Y_at{p}", {}).get("median_abs_diff_mm", np.nan) for p, _ in planes]
    xi = np.arange(len(planes))
    w = 0.36
    ax.bar(xi - w / 2, med_x, width=w, color="faser:blue", label="Median $|X_{\\mathrm{rot}} - X_{\\mathrm{unrot}}|$ [mm]")
    ax.bar(xi + w / 2, med_y, width=w, color="faser:red", label="Median $|Y_{\\mathrm{rot}} - Y_{\\mathrm{unrot}}|$ [mm]")
    for i_x, (vx, vy) in enumerate(zip(med_x, med_y)):
        if math.isfinite(vx):
            ax.text(i_x - w / 2, vx + 0.005, f"{vx:.3f}", ha="center", va="bottom", fontsize=7.0)
        if math.isfinite(vy):
            ax.text(i_x + w / 2, vy + 0.005, f"{vy:.3f}", ha="center", va="bottom", fontsize=7.0)
    ax.set_xticks(xi)
    ax.set_xticklabels([s for _, s in planes])
    ax.set_ylim(0.0, 0.215)
    ax.set_ylabel("Matched Median $|\\Delta|$ [mm]")
    n_m = mc12.get("n_matched_single_track_events", 0)
    ax.set_title(f"(d) Run 020012 Matched Rot vs Unrot PixelPreshower Diff (N={n_m:,})")
    ax.legend(frameon=False, loc="upper right", fontsize=7.5)
    ax.grid(axis="y", alpha=0.25)

    fig.suptitle("Real Data Full-Segment Validation: Run 015849 (2024 FASERNU-04) & Run 020012 (2025 FASERNU-05 PixelPreshower)", fontsize=12.0, y=1.01)
    fig.tight_layout()
    _save(fig, out_dir, pdf, "fig05_realdata_015849_020012_pixelpreshower", "Real Data 015849 & 020012 Full-Segment Spectra & PixelPreshower Benchmark", "Blueprint §5.3 Real Data & FASERNU-05", idx_rows)


def plot_fig06_parity(mc: Mapping[str, Any], ov: Mapping[str, Any], rd: Mapping[str, Any], base: Mapping[str, Any], out_dir: Path, pdf: PdfPages, idx_rows: list[dict[str, str]]) -> dict[str, Any]:
    _apply_style()

    rows = [
        (
            "100116 μ+ Eff (3-st) [%]",
            base["mc"]["100116_3station_forward"]["U0_baseline"]["rates"]["single_track_eff"]["rate"] * 100.0,
            base["mc"]["100116_3station_forward"]["R7_all_stage09"]["rates"]["single_track_eff"]["rate"] * 100.0,
            mc["100116"]["modes"]["3station_forward"]["rates"]["single_track_eff"]["rate"] * 100.0,
        ),
        (
            "100116 μ+ cMis (3-st) [%]",
            base["mc"]["100116_3station_forward"]["U0_baseline"]["rates"]["charge_misid"]["rate"] * 100.0,
            base["mc"]["100116_3station_forward"]["R7_all_stage09"]["rates"]["charge_misid"]["rate"] * 100.0,
            mc["100116"]["modes"]["3station_forward"]["rates"]["charge_misid"]["rate"] * 100.0,
        ),
        (
            "100117 μ- cMis (3-st) [%]",
            base["mc"]["100117_3station_forward"]["U0_baseline"]["rates"]["charge_misid"]["rate"] * 100.0,
            base["mc"]["100117_3station_forward"]["R7_all_stage09"]["rates"]["charge_misid"]["rate"] * 100.0,
            mc["100117"]["modes"]["3station_forward"]["rates"]["charge_misid"]["rate"] * 100.0,
        ),
        (
            "100116/117 |Δ_asym| [%]",
            abs(
                base["mc"]["100116_3station_forward"]["U0_baseline"]["rates"]["charge_misid"]["rate"]
                - base["mc"]["100117_3station_forward"]["U0_baseline"]["rates"]["charge_misid"]["rate"]
            ) * 100.0,
            abs(
                base["mc"]["100116_3station_forward"]["R7_all_stage09"]["rates"]["charge_misid"]["rate"]
                - base["mc"]["100117_3station_forward"]["R7_all_stage09"]["rates"]["charge_misid"]["rate"]
            ) * 100.0,
            abs(
                mc["100116"]["modes"]["3station_forward"]["rates"]["charge_misid"]["rate"]
                - mc["100117"]["modes"]["3station_forward"]["rates"]["charge_misid"]["rate"]
            ) * 100.0,
        ),
        (
            "110051 Eff (3-st) [%]",
            base["mc"]["110051_3station_forward"]["U0_baseline"]["rates"]["single_track_eff"]["rate"] * 100.0,
            base["mc"]["110051_3station_forward"]["R7_all_stage09"]["rates"]["single_track_eff"]["rate"] * 100.0,
            mc["110051"]["modes"]["3station_forward"]["rates"]["single_track_eff"]["rate"] * 100.0,
        ),
        (
            "110051 Half-Tail <0.5 [%]",
            base["mc"]["110051_3station_forward"]["U0_baseline"]["rates"]["half_tail_frac"]["rate"] * 100.0,
            base["mc"]["110051_3station_forward"]["R7_all_stage09"]["rates"]["half_tail_frac"]["rate"] * 100.0,
            mc["110051"]["modes"]["3station_forward"]["rates"]["half_tail_frac"]["rate"] * 100.0,
        ),
        (
            "110051 Pair OS Eff [%]",
            base["stage11_110051"].get("U0_baseline", {}).get("dp_pair", {}).get("eff_os", 0.4016) * 100.0,
            base["stage11_110051"].get("R7_all_stage09", {}).get("dp_pair", {}).get("eff_os", 0.4959) * 100.0,
            mc["110051"]["extra"]["3station_forward"]["dp_pair_rates"]["eff_os"]["rate"] * 100.0,
        ),
        (
            "110033 Half-Tail <0.5 [%]",
            base["mc"]["110033_3station_forward"]["U0_baseline"]["rates"]["half_tail_frac"]["rate"] * 100.0,
            base["mc"]["110033_3station_forward"]["R7_all_stage09"]["rates"]["half_tail_frac"]["rate"] * 100.0,
            mc["110033"]["modes"]["3station_forward"]["rates"]["half_tail_frac"]["rate"] * 100.0,
        ),
        (
            "Overlay Global C2R [%]",
            base["overlay"]["U0_baseline"]["combined"]["regions"]["global"]["c2r"]["rate"] * 100.0,
            base["overlay"]["R7_all_stage09"]["combined"]["regions"]["global"]["c2r"]["rate"] * 100.0,
            ov["splits"]["combined"]["regions_rates"]["global"]["c2r"]["rate"] * 100.0,
        ),
        (
            "Overlay 16mm Crater C2R [%]",
            base["overlay"]["U0_baseline"]["combined"]["regions"]["crater_dY0_13_21mm"]["c2r"]["rate"] * 100.0,
            base["overlay"]["R7_all_stage09"]["combined"]["regions"]["crater_dY0_13_21mm"]["c2r"]["rate"] * 100.0,
            ov["splits"]["combined"]["regions_rates"]["crater_dY0_13_21mm"]["c2r"]["rate"] * 100.0,
        ),
        (
            "015849 4-st Merge Tracks",
            float(base["realdata"].get("U0_baseline_data_2024_caloNu_015849_4station_ift_merge", {}).get("total_long_tracks", 0)),
            float(base["realdata"].get("R7_all_stage09_data_2024_caloNu_015849_4station_ift_merge", {}).get("total_long_tracks", 0)),
            float(rd["datasets"]["data_2024_caloNu_015849"]["rot_default"]["modes"]["4station_ift_merge"]["total_long_tracks"]),
        ),
        (
            "020012 4-st Merge Tracks",
            float(base["realdata"].get("U0_baseline_data_2025_020012_4station_ift_merge", {}).get("total_long_tracks", 0)),
            float(base["realdata"].get("R7_all_stage09_data_2025_020012_4station_ift_merge", {}).get("total_long_tracks", 0)),
            float(rd["datasets"]["data_2025_020012"]["rot_default"]["modes"]["4station_ift_merge"]["total_long_tracks"]),
        ),
    ]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.2, 6.8), gridspec_kw={"width_ratios": [1.15, 1.35]})

    # Left: Percentage metrics horizontal grouped bar chart (first 10 rows)
    pct_rows = rows[:10]
    y = np.arange(len(pct_rows))
    h = 0.26
    ax1.barh(y + h, [r[1] for r in pct_rows], height=h, color="faser:blue", label="official/master (base_9efc808c U0)")
    ax1.barh(y, [r[2] for r in pct_rows], height=h, color="faser:orange", label="mr_integration (R7_all_stage09)")
    ax1.barh(y - h, [r[3] for r in pct_rows], height=h, color="faser:red", label="feat/georotation-tracking-mr (Default ON)")
    ax1.set_yticks(y)
    ax1.set_yticklabels([r[0] for r in pct_rows], fontsize=8.5)
    ax1.invert_yaxis()
    ax1.set_xlim(0.0, 105.0)
    ax1.set_xlabel("Metric Value [%]")
    ax1.set_title("(a) 3-Way Physics Benchmark Comparison", pad=18)
    ax1.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.48, -0.14), ncol=1, fontsize=8.0)
    ax1.grid(axis="x", alpha=0.25)
    _stamp(ax1, "Internal", "3-Way Branch Parity", loc="outside")

    # Right: Clean numerical scorecard table
    ax2.axis("off")
    col_labels = ["Physics Benchmark Metric", "U0 Base", "R7 Stage10", "New Def ON", "Δ(New−R7)"]
    cell_text = []
    scorecard_json = []
    for name, u0v, r7v, nwv in rows:
        diff = nwv - r7v
        if "Tracks" in name:
            row_s = [name, f"{u0v:,.0f}", f"{r7v:,.0f}", f"{nwv:,.0f}", f"{diff:+,.0f}"]
        else:
            row_s = [name, f"{u0v:.3f}", f"{r7v:.3f}", f"{nwv:.3f}", f"{diff:+.3f}"]
        cell_text.append(row_s)
        scorecard_json.append({"metric": name, "U0_base": u0v, "R7_stage10": r7v, "new_default_on": nwv, "delta_new_minus_r7": diff})

    tbl = ax2.table(cellText=cell_text, colLabels=col_labels, loc="center", cellLoc="right", colWidths=[0.42, 0.14, 0.15, 0.15, 0.14])
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(8.3)
    tbl.scale(1.0, 1.55)
    for (ri, ci), cell in tbl.get_celld().items():
        if ri == 0:
            cell.set_facecolor("#2b3e50")
            cell.set_text_props(color="white", weight="bold")
        elif ri % 2 == 0:
            cell.set_facecolor("#f4f6f9")
        if ci == 0 and ri > 0:
            cell.get_text().set_ha("left")
    ax2.set_title("(b) Exact Numerical 3-Way Parity Scorecard\n(Note: 110051/110033 Stage10 used AbsPdgHypothesis=11; Default ON uses muon=13)", fontsize=9.5, pad=10)

    fig.suptitle("3-Way Branch Parity Scorecard: official/master vs mr_integration R7 vs feat/georotation-tracking-mr Default ON", fontsize=12.2, y=1.01)
    fig.tight_layout()
    _save(fig, out_dir, pdf, "fig06_branch_parity_summary", "3-Way Branch Parity Scorecard (base_9efc808c vs mr_integration R7 vs New Default ON)", "Blueprint §5.3 Acceptance Scorecard", idx_rows)
    return {"rows": scorecard_json}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Merge Phase 4B HTCondor shards and produce 6 faser-mpl-style figures.")
    parser.add_argument(
        "--val-root",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation"),
    )
    parser.add_argument("--figures-only", action="store_true", help="Reload existing validation_summary.json and redraw figures only")
    args = parser.parse_args(argv)

    shards_root = args.val_root / "shards"
    fig_dir = args.val_root / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    print("[INFO] Loading frozen Stage 10/11 baselines...")
    baselines = load_frozen_baselines()

    multipage_pdf = args.val_root / "all_figures.pdf"
    if args.figures_only:
        summary = json.loads((args.val_root / "validation_summary.json").read_text())
        mc_results = summary["mc"]
        ov_results = summary["overlay"]
        rd_results = summary["realdata"]
        skipped_doc = summary.get("skipped_extreme_events", {})
    else:
        print("[INFO] Checking skipped_extreme_events.json...")
        skipped_path = args.val_root / "skipped_extreme_events.json"
        skipped_doc = json.loads(skipped_path.read_text()) if skipped_path.is_file() else {"total_skipped_events": 0, "skipped_events": []}
        n_skip_110051 = sum(1 for e in skipped_doc.get("skipped_events", []) if str(e.get("dataset_id")) == "110051")
        expected_110051 = 20000 - n_skip_110051
        print(f"[INFO] 110051 expected events = {expected_110051} (20000 - {n_skip_110051} skipped extreme EM-shower events)")

        print("[INFO] Merging MC datasets (100116, 100117, 110051, 110033)...")
        mc_results = {
            "100116": merge_mc_dataset(shards_root, "100116", expected_events=50000),
            "100117": merge_mc_dataset(shards_root, "100117", expected_events=50000),
            "110051": merge_mc_dataset(shards_root, "110051", expected_events=expected_110051),
            "110033": merge_mc_dataset(shards_root, "110033", expected_events=10000),
        }

        print("[INFO] Merging Overlay Tier-2 36 shards...")
        ov_results = merge_overlay(shards_root)

        print("[INFO] Merging Real Data full segments (015849 & 020012)...")
        rd_results = merge_realdata(shards_root)

        # Persist merged validation_summary.json BEFORE plotting so merged stats are always saved!
        summary = {
            "schema_version": 1,
            "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "val_root": str(args.val_root),
            "branch": "feat/georotation-tracking-mr",
            "calypso_git_sha": "17d5d485789c67ff384141cfd1882231fce3e28f",
            "tier3_install": "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/builds/feat_georotation_tracking_mr/run",
            "skipped_extreme_events": skipped_doc,
            "mc": mc_results,
            "overlay": ov_results,
            "realdata": rd_results,
            "multipage_pdf": str(multipage_pdf),
        }
        (args.val_root / "validation_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"[INFO] Pre-saved merged summary to {args.val_root / 'validation_summary.json'}")

    print("[INFO] Generating 6 faser-mpl-style figures...")
    idx_rows: list[dict[str, str]] = []
    bin_counts: dict[str, Any] = {}
    with PdfPages(multipage_pdf) as pdf:
        plot_fig01_muon(mc_results, baselines, fig_dir, pdf, idx_rows, bin_counts)
        plot_fig02_9layer(mc_results, baselines, fig_dir, pdf, idx_rows, bin_counts)
        plot_fig03_darkphoton_poca(mc_results, baselines, fig_dir, pdf, idx_rows, bin_counts)
        plot_fig04_overlay(ov_results, baselines, fig_dir, pdf, idx_rows, bin_counts)
        plot_fig05_realdata(rd_results, baselines, fig_dir, pdf, idx_rows, bin_counts)
        scorecard = plot_fig06_parity(mc_results, ov_results, rd_results, baselines, fig_dir, pdf, idx_rows)

    (args.val_root / "bin_counts.json").write_text(json.dumps(bin_counts, indent=2) + "\n")
    (args.val_root / "figure_index.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "multipage_pdf": str(multipage_pdf),
                "figures": idx_rows,
            },
            indent=2,
        )
        + "\n"
    )
    summary["scorecard_3way"] = scorecard
    summary["figures"] = idx_rows
    (args.val_root / "validation_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"[INFO] COMPLETE! Summary saved to {args.val_root / 'validation_summary.json'}")
    print(json.dumps(scorecard, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
