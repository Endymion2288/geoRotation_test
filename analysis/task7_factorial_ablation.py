#!/usr/bin/env python3
"""Stage 11 Task 7: Comprehensive 10-Arm (+2 Fixed-Cov) Factorial Ablation & Same-Track Comparison.

Delivers:
  1. Full 10-arm (+2 fixed-covariance) factorial matrix F0..F9b across 100116, 100117, 100044,
     110051, 110033 (plus 4-arm subset on 110038), with explicit seed-covariance disclosure on
     every arm and pair (never claiming U0 vs R0 shares identical finite angular covariance!).
  2. Read-only Wave 4 cross-tabulation of U2/R2 (FixGetYNaN), U5/R5 (FixSeedLocCovariance),
     and U6/R6 (UseAnisotropicSeedAngles) alongside F8a->F8b and F9a->F9b, PLUS exact Wave 4
     consistency verification on all 10 overlapping arms across identical files/slices.
  3. Same-track paired analysis via compiled stage11_paired_bootstrap (28-thread OpenMP):
       - Deterministic candidate selection: (n_maj_hits DESC, purity DESC, chi2/ndf ASC, track_nr ASC)
       - Purity sensitivity across {0.50, 0.70, 0.90}
       - Strict 5-way taxonomy C1..C5 asserting sum(C1..C5) == N_fid & 0 fingerprint mismatches
       - Exact McNemar chi2 & exact two-sided binomial p-values
       - 10,000-replicate event-cluster paired bootstrap 95% CIs
       - Deadband-aware Improved/Degraded/Unchanged at eps_num=1e-4 and eps_phys=0.005
  4. 2D correlation heatmaps (p_base vs p_new) and (res_base vs res_new) split by C1 (exact
     same-hit) vs C1+C2 (all common), event-by-event Delta p and Delta |r|, and Lost (C3) vs
     Gained (C4) kinematic profiles in (p_truth, r_max, theta_X, theta_Y, dR_S1).
  5. Exact test_pResolution (commit 33ca2281: chi2Sum/NDF<20 && rMax_smt<90 && NDF>9, 100 bins
     [-1.2, 1.2], P=green / F=red / S=blue) 9-layer P/F/S factorial comparisons on 110051 & 100116.
  6. Five publication-grade English figures (300 dpi PNG + vector PDF + task07_ablation_report.pdf)
     plus machine-readable summary.json, bin_counts.json, and wave4_anchors.json.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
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
from matplotlib.colors import LogNorm
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.task3_tangent_charge import (  # noqa: E402
    DEFAULT_BOOTSTRAP_BIN,
    DEFAULT_TUPLES_ROOT,
    discover_shard_tuples,
    load_dsid_tables,
    load_skipped_extreme_events,
    run_cpp_paired_bootstrap,
    setup_faser_style,
)
from configs.stage11_arm_configs import (  # noqa: E402
    TASK7_FACTORIAL_MAP,
    generate_stage11_matrix,
)

DEFAULT_WAVE4_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0"
)
DEFAULT_OUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task07_ablation"
)

FACTORIAL_ORDER: tuple[tuple[str, str, str], ...] = (
    ("F0", "U0_baseline", "F0: Official Master (U0, legacy cov)"),
    ("F1", "R0_rot_only", "F1: Rotation Only (R0, MR1 iso cov)"),
    ("F2", "U1_smoothing", "F2: Smoothing Only (U1, fixed F0 cov)"),
    ("F3", "U4_seedb", "F3: B-Field Only (U4, fixed F0 cov, [EXP])"),
    ("F4", "U3_localtan", "F4: LocalTan Only (U3, fixed F0 cov)"),
    ("F5", "R1_smoothing", "F5: Rot + Smoothing (R1, fixed F1 cov)"),
    ("F6", "R4_seedb", "F6: Rot + B-Field (R4, fixed F1 cov, [EXP])"),
    ("F7", "R3_localtan", "F7: Rot + LocalTan (R3, fixed F1 cov)"),
    ("F8a", "U_134_fixedcov", "F8a: Unrot Smooth+B+Tan (fixed F0 cov, [EXP])"),
    ("F8b", "U7_all_mr2", "F8b: Unrot Full MR2 (U7, SPD aniso cov, [EXP])"),
    ("F9a", "R_134_fixedcov", "F9a: Rot Smooth+B+Tan (fixed F1 cov, [EXP])"),
    ("F9b", "R7_all_stage09", "F9b: Rot Full Stage09 (R7, aniso cov, [EXP])"),
)

FACTORIAL_ARM_IDS: tuple[str, ...] = tuple(a for _, a, _ in FACTORIAL_ORDER)

# Core paired comparisons (Arm A -> Arm B) with explicit covariance disclosure
TASK7_KEY_PAIRS: tuple[tuple[str, str, str], ...] = (
    ("U0_baseline", "R0_rot_only", "Native MR1 Transition (U0 static pole covPhi=0.1089 -> R0 iso covPhi=8.41e-6)"),
    ("U0_baseline", "U1_smoothing", "Unrot Smoothing Isolation (fixed U0 cov)"),
    ("U0_baseline", "U4_seedb", "Unrot B-Field Isolation (fixed U0 cov, [EXP])"),
    ("U0_baseline", "U3_localtan", "Unrot LocalTan Isolation (fixed U0 cov)"),
    ("U0_baseline", "U_134_fixedcov", "Unrot Combined 3-Switch (fixed U0 cov, [EXP])"),
    ("U_134_fixedcov", "U7_all_mr2", "Unrot Cov+NaN Upgrade (F8a -> F8b: FixGetYNaN+FixCovLoc+SPD)"),
    ("R0_rot_only", "R1_smoothing", "Rot Smoothing Isolation (fixed R0 cov)"),
    ("R0_rot_only", "R4_seedb", "Rot B-Field Isolation (fixed R0 cov, [EXP])"),
    ("R0_rot_only", "R3_localtan", "Rot LocalTan Isolation (fixed R0 cov)"),
    ("R0_rot_only", "R_134_fixedcov", "Rot Combined 3-Switch (fixed R0 cov, [EXP])"),
    ("R_134_fixedcov", "R7_all_stage09", "Rot Cov+NaN Upgrade (F9a -> F9b: FixGetYNaN+FixCovLoc+Aniso)"),
    ("U0_baseline", "R7_all_stage09", "End-to-End Official Master -> Full Stage 09 (U0 -> R7)"),
    ("R0_rot_only", "R7_all_stage09", "Rotated Baseline -> Full Stage 09 (R0 -> R7)"),
    ("U7_all_mr2", "R7_all_stage09", "Matched Anisotropic Physical-Slope Cov Cross-Frame (U7 -> R7)"),
)

WAVE4_EXTRA_ARMS: tuple[str, ...] = (
    "U2_fixnan",
    "U5_covloc",
    "U6_angcov",
    "R2_fixnan",
    "R5_covloc",
    "R6_angcov",
)

OVERLAPPING_WAVE4_ARMS: tuple[str, ...] = (
    "U0_baseline", "U1_smoothing", "U3_localtan", "U4_seedb", "U7_all_mr2",
    "R0_rot_only", "R1_smoothing", "R3_localtan", "R4_seedb", "R7_all_stage09",
)


# ---------------------------------------------------------------------------
# 1. Read-Only Wave 4 Anchor Extractor (Zero Interference with Wave 4!)
# ---------------------------------------------------------------------------

def extract_wave4_anchors(
    wave4_root: Path = DEFAULT_WAVE4_ROOT,
    dsids: Sequence[str] = ("100116", "100117", "100044", "110051", "110033", "110038"),
) -> dict[str, Any]:
    """Read-only aggregation of Wave 4 *_metrics.json per DSID and arm (16 core arms)."""
    shards_root = wave4_root / "shards"
    out: dict[str, Any] = {
        "wave4_root": str(wave4_root),
        "read_only": True,
        "extracted_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "datasets": {},
    }
    if not shards_root.exists():
        return out

    sub_by_dsid = {
        "100116": "muon_mc",
        "100117": "muon_mc",
        "100044": "muon_mc",
        "110051": "dark_photon_mc",
        "110033": "dark_photon_mc",
        "110038": "dark_photon_mc",
    }

    target_arms = set(OVERLAPPING_WAVE4_ARMS) | set(WAVE4_EXTRA_ARMS)

    for dsid in dsids:
        sub = sub_by_dsid.get(dsid, "muon_mc")
        base = shards_root / sub / dsid / "3station_forward"
        if not base.exists():
            continue
        # Deduplicate by (arm_id, file_id, skip_events, n_events)
        arm_chunks: dict[str, dict[tuple[str, int, int], dict[str, Any]]] = defaultdict(dict)
        for p in sorted(base.rglob("*_metrics.json")):
            if p.name.startswith("cross_"):
                continue
            try:
                d = json.loads(p.read_text())
            except Exception:
                continue
            if d.get("status") != "ok":
                continue
            aid = str(d.get("arm_id", ""))
            if aid not in target_arms:
                continue
            evk = d.get("event_key_spec", {})
            cnt = d.get("counts", {})
            fid = str(evk.get("canonical_file_id", ""))
            skip = int(evk.get("skip_events", 0))
            nev = int(cnt.get("n_events", 0))
            ckey = (fid, skip, nev)
            # Keep deterministic first/latest chunk per slice
            arm_chunks[aid][ckey] = {
                "counts": cnt,
                "path": str(p.relative_to(wave4_root)),
            }

        ds_arms: dict[str, Any] = {}
        for aid, chunks in sorted(arm_chunks.items()):
            tot: dict[str, int] = defaultdict(int)
            slices_list = []
            for (fid, skip, nev), info in sorted(chunks.items()):
                slices_list.append([fid, skip, nev])
                c = info["counts"]
                for k in (
                    "n_events", "n_fid_total", "n_fid_reco", "n_fid_reco_p05", "n_fid_reco_p09",
                    "n_tracks_all", "n_tracks_refit_failed", "n_tracks_good95",
                    "n_tracks_good95_primary", "n_tracks_good95_duplicate", "n_tracks_good95_fake",
                    "n_half_tail", "n_tail_08", "charge_denom", "charge_misid",
                    "charge_pos_denom", "charge_pos_misid", "charge_neg_denom", "charge_neg_misid",
                    "n_events_fid2", "n_events_good2", "n_events_c2r_os", "n_events_fid2_c2r_os",
                ):
                    tot[k] += int(c.get(k, 0))
            nfid = max(tot["n_fid_total"], 1)
            ng95 = max(tot["n_tracks_good95"], 1)
            nrec = max(tot["n_fid_reco"], 1)
            qden = max(tot["charge_denom"], 1)
            ds_arms[aid] = {
                "n_chunks": len(chunks),
                "slices": slices_list,
                "counts": dict(tot),
                "rates": {
                    "eff": tot["n_fid_reco"] / nfid if tot["n_fid_total"] > 0 else None,
                    "eff_p05": tot["n_fid_reco_p05"] / nfid if tot["n_fid_total"] > 0 else None,
                    "eff_p09": tot["n_fid_reco_p09"] / nfid if tot["n_fid_total"] > 0 else None,
                    "half_tail": tot["n_half_tail"] / nrec if tot["n_fid_reco"] > 0 else None,
                    "cond_charge_misid": tot["charge_misid"] / qden if tot["charge_denom"] > 0 else None,
                    "fake_rate": tot["n_tracks_good95_fake"] / ng95 if tot["n_tracks_good95"] > 0 else None,
                    "dup_rate": tot["n_tracks_good95_duplicate"] / ng95 if tot["n_tracks_good95"] > 0 else None,
                    "eff_fid2_os": (tot["n_events_fid2_c2r_os"] / tot["n_events_fid2"]) if tot["n_events_fid2"] > 0 else None,
                },
            }
        out["datasets"][dsid] = ds_arms
    return out


# ---------------------------------------------------------------------------
# 2. Same-Track Extraction for 2D Correlations & Lost/Gained Kinematics
# ---------------------------------------------------------------------------

def extract_same_track_arrays(
    truth: Mapping[str, np.ndarray],
    tracks_a: Mapping[str, np.ndarray],
    tracks_b: Mapping[str, np.ndarray],
    purity_min: float = 0.70,
) -> dict[str, Any]:
    """Build exact deterministic C1..C5 per-fiducial-particle arrays for 2D plots & Lost/Gained kinematics."""
    if not truth or len(truth.get("source_entry", [])) == 0:
        return {}

    fid_mask = np.asarray(truth["is_fiducial"], dtype=bool)
    fid_idx = np.nonzero(fid_mask)[0]
    t_fids = truth["file_id"]
    t_se = truth["source_entry"]
    t_bc = truth["barcode"]
    t_p = truth["p_prod"]
    t_rmax = truth.get("r_max_truth", np.full(len(t_se), np.nan))
    t_tx = truth.get("st1_tx_F", np.full(len(t_se), np.nan))
    t_ty = truth.get("st1_ty_F", np.full(len(t_se), np.nan))
    t_dr = truth.get("dR_s1_pair", np.full(len(t_se), np.nan))

    tkey_to_fpos: dict[tuple[str, int, int], int] = {}
    for pos, idx in enumerate(fid_idx):
        tkey_to_fpos[(str(t_fids[idx]), int(t_se[idx]), int(t_bc[idx]))] = pos

    def match_best(tk: Mapping[str, np.ndarray]) -> list[int | None]:
        best_rank: list[tuple[int, float, float, int] | None] = [None] * len(fid_idx)
        best_i: list[int | None] = [None] * len(fid_idx)
        if not tk or len(tk.get("source_entry", [])) == 0:
            return best_i
        n = len(tk["source_entry"])
        hf = tk.get("has_fit", np.ones(n, dtype=np.int32))
        g95 = tk.get("is_good95", np.ones(n, dtype=np.int32))
        pur = tk.get("purity", np.zeros(n))
        mbc = tk.get("maj_bc", np.zeros(n, dtype=np.uint64))
        nmaj = tk.get("n_maj_hits", np.zeros(n, dtype=np.int32))
        chi2 = tk.get("chi2_ndof", np.full(n, np.nan))
        tnr = tk.get("track_nr", np.arange(n, dtype=np.int32))
        fids = tk["file_id"]
        se = tk["source_entry"]
        for i in range(n):
            if not (hf[i] and g95[i]) or pur[i] < purity_min or mbc[i] == 0:
                continue
            fpos = tkey_to_fpos.get((str(fids[i]), int(se[i]), int(mbc[i])))
            if fpos is None:
                continue
            cval = float(chi2[i]) if math.isfinite(float(chi2[i])) else 1.0e18
            rk = (int(nmaj[i]), float(pur[i]), -cval, -int(tnr[i]))
            if best_rank[fpos] is None or rk > best_rank[fpos]:
                best_rank[fpos] = rk
                best_i[fpos] = i
        return best_i

    ba = match_best(tracks_a)
    bb = match_best(tracks_b)

    pa_arr = tracks_a.get("p_reco", np.zeros(0))
    pb_arr = tracks_b.get("p_reco", np.zeros(0))
    ha_arr = tracks_a.get("hit_hash64", np.zeros(0, dtype=np.uint64))
    hb_arr = tracks_b.get("hit_hash64", np.zeros(0, dtype=np.uint64))

    # Category code: 1=C1, 2=C2, 3=C3(Lost), 4=C4(Gained), 5=C5(Neither)
    cat = np.full(len(fid_idx), 5, dtype=np.int8)
    p_a = np.full(len(fid_idx), np.nan, dtype=np.float64)
    p_b = np.full(len(fid_idx), np.nan, dtype=np.float64)
    for pos in range(len(fid_idx)):
        ia, ib = ba[pos], bb[pos]
        if ia is not None and ib is not None:
            p_a[pos] = float(pa_arr[ia])
            p_b[pos] = float(pb_arr[ib])
            same_h = (len(ha_arr) > ia and len(hb_arr) > ib and int(ha_arr[ia]) != 0 and int(ha_arr[ia]) == int(hb_arr[ib]))
            cat[pos] = 1 if same_h else 2
        elif ia is not None:
            p_a[pos] = float(pa_arr[ia])
            cat[pos] = 3
        elif ib is not None:
            p_b[pos] = float(pb_arr[ib])
            cat[pos] = 4

    pt = np.asarray(t_p[fid_idx], dtype=np.float64)
    r_a = (p_a - pt) / np.where(pt > 0, pt, np.nan)
    r_b = (p_b - pt) / np.where(pt > 0, pt, np.nan)
    return {
        "cat": cat,
        "p_truth": pt,
        "p_a": p_a,
        "p_b": p_b,
        "r_a": r_a,
        "r_b": r_b,
        "r_max": np.asarray(t_rmax[fid_idx], dtype=np.float64),
        "theta_x": np.asarray(t_tx[fid_idx], dtype=np.float64),
        "theta_y": np.asarray(t_ty[fid_idx], dtype=np.float64),
        "dR_s1": np.asarray(t_dr[fid_idx], dtype=np.float64),
    }


# ---------------------------------------------------------------------------
# 3. 9-Layer test_pResolution Histogram Merger (from shard pRes9layer.json)
# ---------------------------------------------------------------------------

def merge_pres9layer_jsons(shards: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Merge exact test_pResolution 9-layer P/F/S TH1 histograms per arm across shards."""
    merged: dict[str, Any] = {}
    for sh in shards:
        jp = sh.get("pres_json_path")
        if not jp or not Path(jp).is_file():
            continue
        try:
            d = json.loads(Path(jp).read_text())
        except Exception:
            continue
        arms_dict = d.get("arms") or d.get("states_9layer_by_arm") or d
        if not isinstance(arms_dict, dict):
            continue
        for aid, payload in arms_dict.items():
            if not isinstance(payload, dict):
                continue
            # Support either nested payload["states_9layer"] or direct {"prt": ..., "flt": ..., "smt": ...}
            s9 = payload.get("states_9layer", payload)
            if not isinstance(s9, dict):
                continue
            dst = merged.setdefault(aid, {"n_tracks_pass_macro_cut": 0, "hists": {}})
            dst["n_tracks_pass_macro_cut"] += int(s9.get("n_tracks_pass_macro_cut", payload.get("n_tracks_pass_macro_cut", 0)))

            def _accum_hist(comp_std: str, lay_key: str, h: Mapping[str, Any]) -> None:
                if not isinstance(h, dict) or "counts" not in h:
                    return
                slot = dst["hists"].setdefault(comp_std, {}).get(lay_key)
                if slot is None:
                    dst["hists"].setdefault(comp_std, {})[lay_key] = {
                        "xmin": float(h.get("xmin", -1.2)),
                        "xmax": float(h.get("xmax", 1.2)),
                        "nbins": int(h.get("nbins", len(h["counts"]))),
                        "counts": [int(x) for x in h["counts"]],
                        "sumw": [float(x) for x in h.get("sumw", h["counts"])],
                        "sumw2": [float(x) for x in h.get("sumw2", h["counts"])],
                        "raw_entries": int(h.get("raw_entries", sum(h["counts"]))),
                        "finite_entries": int(h.get("finite_entries", sum(h["counts"]))),
                        "underflow": int(h.get("underflow", 0)),
                        "overflow": int(h.get("overflow", 0)),
                        "invalid": int(h.get("invalid", 0)),
                    }
                else:
                    for i, c in enumerate(h["counts"]):
                        slot["counts"][i] += int(c)
                    for i, w in enumerate(h.get("sumw", h["counts"])):
                        slot["sumw"][i] += float(w)
                    for i, w2 in enumerate(h.get("sumw2", h["counts"])):
                        slot["sumw2"][i] += float(w2)
                    slot["raw_entries"] += int(h.get("raw_entries", sum(h["counts"])))
                    slot["finite_entries"] += int(h.get("finite_entries", sum(h["counts"])))
                    slot["underflow"] += int(h.get("underflow", 0))
                    slot["overflow"] += int(h.get("overflow", 0))
                    slot["invalid"] += int(h.get("invalid", 0))

            # Exact stage11_tuple_reduce.cpp schema: states_9layer.histograms["S1L0_prt".."S3L2_smt"]
            flat_hists = s9.get("histograms")
            if isinstance(flat_hists, dict):
                for hkey, h in flat_hists.items():
                    for comp_std in ("prt", "flt", "smt"):
                        suf = f"_{comp_std}"
                        if hkey.endswith(suf):
                            _accum_hist(comp_std, hkey[:-len(suf)], h)
                            break
                continue

            # Fallback nested schema: states_9layer["prt"/"flt"/"smt"]["S1L0"]
            if not any(k in s9 for k in ("prt", "flt", "smt", "predicted", "filtered", "smoothed")):
                continue
            for comp_std, comp_aliases in (("prt", ("prt", "predicted")), ("flt", ("flt", "filtered")), ("smt", ("smt", "smoothed"))):
                cobj = next((s9[a] for a in comp_aliases if a in s9), None)
                if not isinstance(cobj, dict):
                    continue
                for lay_key, h in cobj.items():
                    _accum_hist(comp_std, lay_key, h)
    return merged


# ---------------------------------------------------------------------------
# 4. Five Publication-Grade English Figures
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


def plot_fig01_factorial_dashboard(
    factorial_summary: Mapping[str, Mapping[str, Any]],
    out_dir: Path,
    pdf_report: PdfPages | None,
    fms: Any = None,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Fig 01: Multi-metric forest/lollipop summary across F0..F9b with 95% bootstrap CIs."""
    metrics_spec = [
        ("eff", "Single-Track Eff.", 100.0, "%"),
        ("half_tail", "Half-Tail f(p/p_t<0.5)", 100.0, "%"),
        ("iqr68_r", "Momentum IQR68", 100.0, "%"),
        ("cond_charge_misid", "Cond. Charge misID", 100.0, "%"),
        ("dp_eff_os", "Dark Photon OS Eff.", 100.0, "%"),
        ("fake_rate", "Good95 Fake Rate", 100.0, "%"),
    ]
    fig, axes = plt.subplots(2, 3, figsize=(16.0, 9.6), sharey=True)
    axes_flat = axes.ravel()

    y_pos = np.arange(len(FACTORIAL_ORDER))
    y_labels = [lbl for _, _, lbl in FACTORIAL_ORDER]
    groups = [("muon_combined", "Muons (100116+100117)", "faser:blue", -0.14, "o"),
              ("dp_combined", "Dark Photons (110051+110033)", "faser:red", +0.14, "s")]
    plotted_bins: dict[str, Any] = {}

    for ax, (mkey, mtitle, scale, unit) in zip(axes_flat, metrics_spec):
        plotted_bins[mkey] = {}
        for gkey, glbl, col, yoff, mk in groups:
            if mkey == "dp_eff_os" and gkey == "muon_combined":
                continue
            gdata = factorial_summary.get(gkey, {})
            xs, xlo, xhi, ys = [], [], [], []
            series_rows = []
            for yi, (fid, aid, _) in enumerate(FACTORIAL_ORDER):
                arm_m = gdata.get(aid, {}).get(mkey)
                if not arm_m or arm_m.get("point") is None:
                    continue
                pt = arm_m["point"] * scale
                lo = arm_m.get("ci95_lo", arm_m["point"]) * scale
                hi = arm_m.get("ci95_hi", arm_m["point"]) * scale
                xs.append(pt)
                xlo.append(max(0.0, pt - lo))
                xhi.append(max(0.0, hi - pt))
                ys.append(yi + yoff)
                series_rows.append({"id": fid, "arm_id": aid, "val_pct": pt, "ci95_lo_pct": lo, "ci95_hi_pct": hi})
            plotted_bins[mkey][gkey] = series_rows
            if xs:
                ax.errorbar(xs, ys, xerr=[xlo, xhi], fmt=mk, color=col, ms=5.2, capsize=2.5, lw=1.4, label=glbl)
        ax.set_title(f"{mtitle} [{unit}]", fontsize=10.5, fontweight="bold")
        ax.grid(True, axis="x", alpha=0.28)
        ax.set_yticks(y_pos)
        ax.set_yticklabels(y_labels, fontsize=8.0)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(fontsize=7.6, loc="best")
    axes_flat[0].invert_yaxis()
    fig.text(0.015, 0.995, r"$\mathbf{\it{FASER}}$ Simulation Internal", fontsize=11.0, va="top", ha="left")
    fig.suptitle(
        "Stage 11 Task 7: 10-Arm (+2 Fixed-Cov) Factorial Ablation Dashboard (95% Event-Cluster Bootstrap CIs)\n"
        "Explicit Covariance Disclosed: F0/F2/F3/F4/F8a fixed U0 cov | F1/F5/F6/F7/F9a fixed R0 cov | F8b/F9b aniso cov",
        fontsize=11.6, fontweight="bold", y=1.04,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.965])
    return _save_fig_pair(fig, out_dir, "fig01_10arm_factorial_dashboard", pdf_report), plotted_bins


def plot_fig02_2d_correlations(
    pair_arrays: Mapping[str, Mapping[str, Any]],
    pair_boot: Mapping[str, Mapping[str, Any]],
    out_dir: Path,
    pdf_report: PdfPages | None,
    fms: Any = None,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Fig 02: 2D log-density correlation heatmaps (p_base vs p_new) & (res_base vs res_new), split by C1 vs C1+C2."""
    pairs_show = [
        ("U0_baseline_vs_R0_rot_only", "U0 -> R0\n(MR1 native cov)"),
        ("R0_rot_only_vs_R_134_fixedcov", "R0 -> R_134_fixedcov\n(fixed R0 cov)"),
        ("U0_baseline_vs_R7_all_stage09", "U0 -> R7_all_stage09\n(End-to-End)"),
        ("R0_rot_only_vs_R7_all_stage09", "R0 -> R7_all_stage09\n(Rot Full)"),
    ]
    fig, axes = plt.subplots(2, 4, figsize=(17.5, 8.6))
    cmap_top = "faser_bird" if fms is not None else "viridis"
    cmap_bot = "faser_blues" if fms is not None else "magma"
    edges_p = np.geomspace(10.0, 2500.0, 55)
    edges_r = np.linspace(-1.0, 0.6, 65)
    plotted_bins: dict[str, Any] = {
        "edges_p_GeV": edges_p.tolist(),
        "edges_r": edges_r.tolist(),
        "pairs": {},
    }

    for col_i, (pkey, title) in enumerate(pairs_show):
        arr = pair_arrays.get(pkey, {})
        b70 = pair_boot.get(pkey, {}).get("by_purity", {}).get("0.70", {})
        ax_p = axes[0, col_i]
        ax_r = axes[1, col_i]
        p_rec: dict[str, Any] = {}

        if arr and len(arr.get("cat", [])) > 0:
            cat = arr["cat"]
            m_all = (cat == 1) | (cat == 2)
            m_c1 = (cat == 1)
            pa, pb = arr["p_a"][m_all], arr["p_b"][m_all]
            good_p = np.isfinite(pa) & np.isfinite(pb) & (pa > 5) & (pb > 5) & (pa < 3000) & (pb < 3000)
            if np.any(good_p):
                h, xe, ye = np.histogram2d(pa[good_p], pb[good_p], bins=[edges_p, edges_p])
                p_rec["p_2d_c1c2"] = {
                    "n_in_range": int(np.sum(h)),
                    "n_total_finite": int(np.sum(good_p)),
                    "counts_2d": h.astype(int).tolist(),
                }
                z_mask = np.ma.masked_where(h.T <= 0, h.T)
                ax_p.pcolormesh(xe, ye, z_mask, norm=LogNorm(vmin=1.0, vmax=max(h.max(), 2.0)), cmap=cmap_top)
                ax_p.plot([10, 2500], [10, 2500], color="faser:red", ls="--", lw=1.1)
                ax_p.set_xscale("log"); ax_p.set_yscale("log")
                st_all = b70.get("same_track", {}).get("C1_plus_C2_common", {})
                rp = st_all.get("spearman_p")
                ax_p.text(0.04, 0.94, f"C1+C2 N={int(np.sum(good_p)):,}\nSpearman rho={rp:.4f}" if rp is not None else f"N={int(np.sum(good_p)):,}",
                          transform=ax_p.transAxes, va="top", fontsize=7.8,
                          bbox=dict(boxstyle="round,pad=0.22", fc="white", alpha=0.86))

            ra_c1, rb_c1 = arr["r_a"][m_c1], arr["r_b"][m_c1]
            good_r = np.isfinite(ra_c1) & np.isfinite(rb_c1)
            if np.any(good_r):
                h2, xe2, ye2 = np.histogram2d(np.clip(ra_c1[good_r], -1.0, 0.6), np.clip(rb_c1[good_r], -1.0, 0.6), bins=[edges_r, edges_r])
                p_rec["res_2d_c1"] = {
                    "n_total_finite": int(np.sum(good_r)),
                    "counts_2d": h2.astype(int).tolist(),
                }
                z2_mask = np.ma.masked_where(h2.T <= 0, h2.T)
                ax_r.pcolormesh(xe2, ye2, z2_mask, norm=LogNorm(vmin=1.0, vmax=max(h2.max(), 2.0)), cmap=cmap_bot)
                ax_r.plot([-1.0, 0.6], [-1.0, 0.6], color="faser:red", ls="--", lw=1.1)
                ax_r.axhline(0, color="faser:gray", lw=0.6, ls=":"); ax_r.axvline(0, color="faser:gray", lw=0.6, ls=":")
                st_c1 = b70.get("same_track", {}).get("C1_same_hit", {})
                rr = st_c1.get("spearman_r")
                ax_r.text(0.04, 0.94, f"C1 Exact-Hit N={int(np.sum(good_r)):,}\nSpearman rho={rr:.4f}" if rr is not None else f"C1 N={int(np.sum(good_r)):,}",
                          transform=ax_r.transAxes, va="top", fontsize=7.8,
                          bbox=dict(boxstyle="round,pad=0.22", fc="white", alpha=0.86))

        plotted_bins["pairs"][pkey] = p_rec
        ax_p.set_title(title, fontsize=9.8, fontweight="bold")
        ax_p.set_xlabel("Baseline $p_{\\mathrm{reco}}$ [GeV]")
        if col_i == 0:
            ax_p.set_ylabel("New $p_{\\mathrm{reco}}$ [GeV] (C1+C2 Common)")
            ax_r.set_ylabel("New Residual $r_B$ (C1 Exact Same-Hit)")
        ax_r.set_xlabel("Baseline Residual $r_A = (p_A - p_{\\mathrm{prod}})/p_{\\mathrm{prod}}$")
        ax_p.grid(True, alpha=0.2); ax_r.grid(True, alpha=0.2)

    fig.text(0.015, 0.995, r"$\mathbf{\it{FASER}}$ Simulation Internal", fontsize=11.0, va="top", ha="left")
    fig.suptitle(
        "Stage 11 Task 7: Same-Track 2D Momentum & Residual Correlations (C1+C2 Common & C1 Exact Same-Hit)\n"
        "Deterministic Best Match (n_maj_hits DESC, purity DESC, chi2/ndf ASC, track_nr ASC), purity >= 0.70",
        fontsize=11.6, fontweight="bold", y=1.04,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.965])
    return _save_fig_pair(fig, out_dir, "fig02_2d_correlation_p_and_res", pdf_report), plotted_bins


def plot_fig03_same_track_outcomes(
    pair_arrays: Mapping[str, Mapping[str, Any]],
    pair_boot: Mapping[str, Mapping[str, Any]],
    out_dir: Path,
    pdf_report: PdfPages | None,
    fms: Any = None,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Fig 03: Event-by-event Delta p, Delta |r|, Improved/Degraded/Unchanged (eps_num & eps_phys), and 5-way C1..C5."""
    fig, axes = plt.subplots(2, 2, figsize=(14.8, 9.8))

    key_plot = [
        ("U0_baseline_vs_R0_rot_only", "U0 -> R0", "faser:blue"),
        ("R0_rot_only_vs_R_134_fixedcov", "R0 -> R_134_fixedcov", "faser:orange"),
        ("R0_rot_only_vs_R7_all_stage09", "R0 -> R7", "faser:green"),
        ("U0_baseline_vs_R7_all_stage09", "U0 -> R7", "faser:red"),
    ]
    bins_dp = np.linspace(-0.5, 0.5, 101)
    bins_dar = np.linspace(-0.4, 0.4, 81)
    plotted_bins: dict[str, Any] = {
        "bins_dp_rel": bins_dp.tolist(),
        "bins_delta_abs_r": bins_dar.tolist(),
        "panel_a_dp_rel": {},
        "panel_b_delta_abs_r": {},
        "panel_c_deadband": {},
        "panel_d_taxonomy_5way": {},
    }

    # (a) Event-by-event Delta p / p_truth on C1+C2
    ax = axes[0, 0]
    for pkey, lbl, col in key_plot:
        arr = pair_arrays.get(pkey, {})
        if arr and len(arr.get("cat", [])) > 0:
            m = ((arr["cat"] == 1) | (arr["cat"] == 2)) & np.isfinite(arr["r_a"]) & np.isfinite(arr["r_b"])
            if np.any(m):
                drel = arr["r_b"][m] - arr["r_a"][m]
                cnt, _ = np.histogram(np.clip(drel, -0.5, 0.5), bins=bins_dp)
                plotted_bins["panel_a_dp_rel"][pkey] = {
                    "n": int(len(drel)), "median": float(np.median(drel)),
                    "underflow": int(np.sum(drel < -0.5)), "overflow": int(np.sum(drel > 0.5)),
                    "counts": cnt.astype(int).tolist(),
                }
                ax.hist(np.clip(drel, -0.5, 0.5), bins=bins_dp, histtype="step", lw=1.7, density=True, color=col,
                        label=f"{lbl} (med={np.median(drel):+.4f})")
    ax.axvline(0.0, color="faser:gray", lw=0.9, ls="--")
    ax.set_yscale("log")
    ax.set_xlabel(r"$\Delta p / p_{\mathrm{truth}} = (p_{\mathrm{new}} - p_{\mathrm{base}}) / p_{\mathrm{truth}}$")
    ax.set_ylabel("Normalized Density (log)")
    ax.set_title("(a) Event-by-Event Relative Momentum Shift (C1+C2 Common)", fontsize=10.3)
    ax.grid(True, alpha=0.25)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(fontsize=7.8, loc="upper right")
    if fms is not None:
        fms.draw_faser_label(ax=ax, status="Simulation Internal", loc="upper left", fontsize=9.8)

    # (b) Event-by-event Delta |r| = |r_new| - |r_base|
    ax = axes[0, 1]
    for pkey, lbl, col in key_plot:
        arr = pair_arrays.get(pkey, {})
        if arr and len(arr.get("cat", [])) > 0:
            m = ((arr["cat"] == 1) | (arr["cat"] == 2)) & np.isfinite(arr["r_a"]) & np.isfinite(arr["r_b"])
            if np.any(m):
                dar = np.abs(arr["r_b"][m]) - np.abs(arr["r_a"][m])
                cnt, _ = np.histogram(np.clip(dar, -0.4, 0.4), bins=bins_dar)
                plotted_bins["panel_b_delta_abs_r"][pkey] = {
                    "n": int(len(dar)), "mean": float(np.mean(dar)), "median": float(np.median(dar)),
                    "underflow": int(np.sum(dar < -0.4)), "overflow": int(np.sum(dar > 0.4)),
                    "counts": cnt.astype(int).tolist(),
                }
                ax.hist(np.clip(dar, -0.4, 0.4), bins=bins_dar, histtype="step", lw=1.7, density=True, color=col,
                        label=f"{lbl} (med={np.median(dar):+.4f})")
    ax.axvline(0.0, color="faser:gray", lw=0.9, ls="--")
    ax.axvline(-0.005, color="black", lw=0.7, ls=":")
    ax.axvline(+0.005, color="black", lw=0.7, ls=":")
    ax.set_yscale("log")
    ax.set_xlabel(r"$\Delta |r| = |r_{\mathrm{new}}| - |r_{\mathrm{base}}|$ (< 0 means improved)")
    ax.set_ylabel("Normalized Density (log)")
    ax.set_title(r"(b) Event-by-Event $|\mathrm{Residual}|$ Shift ($\pm\epsilon_{\mathrm{phys}}=0.005$ dotted)", fontsize=10.3)
    ax.grid(True, alpha=0.25)
    if ax.get_legend_handles_labels()[0]:
        ax.legend(fontsize=8.0)

    # (c) Stacked Improved / Unchanged / Degraded at eps_phys=0.005 (and record eps_num=1e-4 too!)
    ax = axes[1, 0]
    pkeys_avail = [k for k in pair_boot.keys() if "by_purity" in pair_boot[k]][:12]
    if pkeys_avail:
        y = np.arange(len(pkeys_avail))
        imp_p, unc_p, deg_p, lbls = [], [], [], []
        for pk in pkeys_avail:
            st_c = pair_boot[pk]["by_purity"]["0.70"]["same_track"]["C1_plus_C2_common"]
            db = st_c["deadband_phys"]
            plotted_bins["panel_c_deadband"][pk] = {"eps_phys": db, "eps_num": st_c["deadband_num"]}
            imp_p.append(100.0 * (db["frac_improved"] or 0.0))
            unc_p.append(100.0 * (db["frac_unchanged"] or 0.0))
            deg_p.append(100.0 * (db["frac_degraded"] or 0.0))
            lbls.append(pk.replace("_vs_", " -> "))
        imp_p, unc_p, deg_p = map(np.array, (imp_p, unc_p, deg_p))
        ax.barh(y, imp_p, color="faser:green", label="Improved (Delta|r| < -0.005)")
        ax.barh(y, unc_p, left=imp_p, color="#D9D9D9", label="Unchanged (|Delta|r|| <= 0.005)")
        ax.barh(y, deg_p, left=imp_p + unc_p, color="faser:red", label="Degraded (Delta|r| > +0.005)")
        ax.set_yticks(y); ax.set_yticklabels(lbls, fontsize=7.6)
        ax.invert_yaxis()
        ax.set_xlim(0, 100)
        ax.set_xlabel("Fraction of Common Matched Tracks [%]")
        ax.set_title(r"(c) Same-Track Outcome Breakdown ($\epsilon_{\mathrm{phys}} = 0.005$)", fontsize=10.3)
        ax.legend(fontsize=7.6, loc="lower right")

    # (d) Strict 5-way C1..C5 taxonomy stacked bar
    ax = axes[1, 1]
    if pkeys_avail:
        y = np.arange(len(pkeys_avail))
        c1s, c2s, c3s, c4s, c5s, lbls = [], [], [], [], [], []
        for pk in pkeys_avail:
            t5 = pair_boot[pk]["by_purity"]["0.70"]["taxonomy_5way"]
            plotted_bins["panel_d_taxonomy_5way"][pk] = t5
            nf = max(t5["N_fid"], 1)
            c1s.append(100.0 * t5["C1_same_hit"] / nf)
            c2s.append(100.0 * t5["C2_diff_hit"] / nf)
            c3s.append(100.0 * t5["C3_lost"] / nf)
            c4s.append(100.0 * t5["C4_gained"] / nf)
            c5s.append(100.0 * t5["C5_neither"] / nf)
            lbls.append(pk.replace("_vs_", " -> "))
        c1s, c2s, c3s, c4s, c5s = map(np.array, (c1s, c2s, c3s, c4s, c5s))
        ax.barh(y, c1s, color="faser:blue", label="C1: Same Hit Set")
        ax.barh(y, c2s, left=c1s, color="faser:sky", label="C2: Diff Hit Set")
        ax.barh(y, c3s, left=c1s + c2s, color="faser:red", label="C3: Lost (Base only)")
        ax.barh(y, c4s, left=c1s + c2s + c3s, color="faser:green", label="C4: Gained (New only)")
        ax.barh(y, c5s, left=c1s + c2s + c3s + c4s, color="#BFBFBF", label="C5: Neither Reco")
        ax.set_yticks(y); ax.set_yticklabels(lbls, fontsize=7.6)
        ax.invert_yaxis()
        ax.set_xlim(0, 100)
        ax.set_xlabel("Fraction of Full Fiducial Denominator N_fid [%]")
        ax.set_title("(d) Strict 5-Way Taxonomy (C1+C2+C3+C4+C5 == N_fid)", fontsize=10.3)
        ax.legend(fontsize=7.3, loc="lower right")

    fig.suptitle(
        "Stage 11 Task 7: Event-by-Event Momentum Shifts, Deadband Outcomes & Strict 5-Way Taxonomy",
        fontsize=11.8, fontweight="bold", y=1.01,
    )
    fig.tight_layout()
    return _save_fig_pair(fig, out_dir, "fig03_same_track_delta_p_and_outcomes", pdf_report), plotted_bins


def plot_fig04_lost_vs_gained_kinematics(
    pair_arrays: Mapping[str, Mapping[str, Any]],
    pair_boot: Mapping[str, Mapping[str, Any]],
    out_dir: Path,
    pdf_report: PdfPages | None,
    focus_pair: str = "U0_baseline_vs_R7_all_stage09",
    fms: Any = None,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Fig 04: Lost (C3) vs Gained (C4) vs Common (C1+C2) kinematics with McNemar p-values."""
    if focus_pair not in pair_arrays and pair_arrays:
        focus_pair = next(iter(pair_arrays))
    arr = pair_arrays.get(focus_pair, {})
    mc_eff = pair_boot.get(focus_pair, {}).get("by_purity", {}).get("0.70", {}).get("mcnemar", {}).get("efficiency", {})

    fig, axes = plt.subplots(2, 3, figsize=(15.5, 9.2))
    specs = [
        ("p_truth", r"Truth $p_{\mathrm{prod}}$ [GeV]", np.geomspace(10, 3000, 35), True),
        ("r_max", r"Truth Max Radius $r_{\max}$ [mm]", np.linspace(0, 100, 26), False),
        ("theta_x", r"Station-1 Slope $t_{x,F}$ [mrad]", np.linspace(-6, 6, 31), False),
        ("theta_y", r"Station-1 Slope $t_{y,F}$ [mrad]", np.linspace(-6, 6, 31), False),
        ("dR_s1", r"Station-1 Pair Separation $\Delta R_{\mathrm{S1}}$ [mm]", np.linspace(0, 15, 31), False),
    ]
    plotted_bins: dict[str, Any] = {"focus_pair": focus_pair, "mcnemar_eff": mc_eff, "kinematics": {}}

    for idx, (col_k, xlabel, bins, xlog) in enumerate(specs):
        ax = axes[idx // 3, idx % 3]
        krec: dict[str, Any] = {"edges": bins.tolist(), "categories": {}}
        if arr and len(arr.get("cat", [])) > 0:
            cat = arr["cat"]
            vals = arr[col_k] * (1e3 if col_k in ("theta_x", "theta_y") else 1.0)
            for cname, mask, lbl, col, ls in [
                ("common", (cat == 1) | (cat == 2), f"Common C1+C2 (N={int(np.sum((cat==1)|(cat==2))):,})", "faser:blue", "-"),
                ("lost", cat == 3, f"Lost C3 (N={int(np.sum(cat==3)):,})", "faser:red", "--"),
                ("gained", cat == 4, f"Gained C4 (N={int(np.sum(cat==4)):,})", "faser:green", "-."),
            ]:
                v = vals[mask & np.isfinite(vals)]
                if len(v) > 0:
                    cnt, _ = np.histogram(np.clip(v, bins[0], bins[-1]), bins=bins)
                    krec["categories"][cname] = {"n": int(len(v)), "counts": cnt.astype(int).tolist()}
                    ax.hist(np.clip(v, bins[0], bins[-1]), bins=bins, density=True, histtype="step", lw=1.8, color=col, ls=ls, label=lbl)
        plotted_bins["kinematics"][col_k] = krec
        if xlog:
            ax.set_xscale("log")
        ax.set_xlabel(xlabel)
        ax.set_ylabel("Normalized Density")
        ax.grid(True, alpha=0.25)
        if ax.get_legend_handles_labels()[0]:
            ax.legend(fontsize=7.6)
    fig.text(0.015, 0.995, r"$\mathbf{\it{FASER}}$ Simulation Internal", fontsize=11.0, va="top", ha="left")

    # Panel 6: McNemar statistical summary box across key pairs
    ax_txt = axes[1, 2]
    ax_txt.axis("off")
    lines = [f"Focus Pair: {focus_pair.replace('_vs_', ' -> ')}", ""]
    if mc_eff:
        lines.append("Efficiency McNemar:")
        lines.append(f"  Lost (C3) = {mc_eff.get('n_10', 0):,}, Gained (C4) = {mc_eff.get('n_01', 0):,}")
        lines.append(f"  chi2 = {mc_eff.get('chi2', 0.0):.2f}, p_exact = {mc_eff.get('p_exact', 1.0):.3e}")
        lines.append(f"  log10(p_exact) = {mc_eff.get('log10_p_exact', 0.0):.2f}")
    lines.append("")
    lines.append("Key Pairs Efficiency McNemar Summary:")
    for pk in ("U0_baseline_vs_R0_rot_only", "R0_rot_only_vs_R_134_fixedcov", "R0_rot_only_vs_R7_all_stage09", "U7_all_mr2_vs_R7_all_stage09"):
        m = pair_boot.get(pk, {}).get("by_purity", {}).get("0.70", {}).get("mcnemar", {}).get("efficiency")
        if m:
            lines.append(f"  {pk.replace('_vs_', '->')}: C3={m['n_10']} C4={m['n_01']} p={m['p_exact']:.2e}")
    ax_txt.text(0.03, 0.96, "\n".join(lines), va="top", family="monospace", fontsize=8.2,
                bbox=dict(boxstyle="round,pad=0.5", fc="#f7f7f7", ec="#888888"))

    fig.suptitle(
        f"Stage 11 Task 7: Lost (C3) vs Gained (C4) vs Common (C1+C2) Kinematic Profiles ({focus_pair.replace('_vs_', ' -> ')})\n"
        "Frame: Physical FASER F | Good95 purity >= 0.70 | Exact Paired McNemar Tests Annotated",
        fontsize=11.5, fontweight="bold", y=1.04,
    )
    fig.tight_layout(rect=[0.0, 0.0, 1.0, 0.965])
    return _save_fig_pair(fig, out_dir, "fig04_lost_vs_gained_kinematics", pdf_report), plotted_bins


def plot_fig05_nine_layer_pfs(
    pres9_by_dsid: Mapping[str, Mapping[str, Any]],
    out_dir: Path,
    pdf_report: PdfPages | None,
    fms: Any = None,
) -> dict[str, str]:
    """Fig 05: Exact test_pResolution (33ca2281) 9-layer P/F/S comparison across key factorial arms."""
    # Exact test_pResolution convention: P=green, F=red, S=blue (using FASER palette colors!)
    comp_colors = {"prt": ("faser:green", "Predicted (P)"), "flt": ("faser:red", "Filtered (F)"), "smt": ("faser:blue", "Smoothed (S)")}
    arm_show = [
        ("R7_all_stage09", "-", 1.7, "R7_all_stage09"),
        ("R_134_fixedcov", "-.", 1.25, "R_134_fixedcov"),
        ("R1_smoothing", ":", 1.25, "R1_smoothing"),
        ("R0_rot_only", "--", 1.25, "R0_rot_only"),
        ("U0_baseline", (0, (1, 2)), 1.05, "U0_baseline"),
    ]

    def _render_one(dsid_key: str, stem: str, title_extra: str) -> dict[str, str]:
        arms_p = pres9_by_dsid.get(dsid_key, {})
        fig, axes = plt.subplots(3, 3, figsize=(15.0, 11.4), sharex=True)
        for si in range(3):
            for li in range(3):
                ax = axes[si, li]
                lay_aliases = (f"S{si+1}L{li}", f"st{si+1}_l{li}", f"{si}_{li}", f"station{si+1}_layer{li}")
                for aid, ls, lw, albl in arm_show:
                    ad = arms_p.get(aid, {}).get("hists", {})
                    for comp in ("prt", "flt", "smt"):
                        if aid in ("R1_smoothing", "R_134_fixedcov") and comp != "smt":
                            continue
                        cdict = ad.get(comp, {})
                        h = next((cdict[k] for k in lay_aliases if k in cdict), None)
                        if h is None:
                            continue
                        counts = np.asarray(h["counts"], dtype=np.float64)
                        edges = np.linspace(h["xmin"], h["xmax"], h["nbins"] + 1)
                        centers = 0.5 * (edges[:-1] + edges[1:])
                        col, _ = comp_colors[comp]
                        if aid == "R1_smoothing":
                            col = "faser:purple"
                        elif aid == "R_134_fixedcov":
                            col = "faser:sky"
                        lbl = f"{albl} {comp.upper()} (N={h['raw_entries']:,})" if (si == 0 and li == 0) else None
                        ax.step(centers, counts, where="mid", color=col, ls=ls, lw=lw, label=lbl, alpha=0.92 if ls == "-" else 0.78)
                ax.set_title(f"Station {si+1}, Layer {li}", fontsize=10.2, fontweight="bold")
                ax.set_xlim(-1.2, 1.2)
                ax.grid(True, alpha=0.25)
                if si == 2:
                    ax.set_xlabel(r"$(p_{\mathrm{state}} - p_{\mathrm{truth}}) / p_{\mathrm{truth}}$")
                if li == 0:
                    ax.set_ylabel("Raw State Entries / Bin")
        if axes[0, 0].get_legend_handles_labels()[0]:
            axes[0, 0].legend(fontsize=6.5, ncol=1, loc="upper right")
        if fms is not None:
            fms.draw_faser_label(ax=axes[0, 0], status="Simulation Internal", loc="upper left", fontsize=9.8)
        fig.suptitle(
            f"Stage 11 Task 7: Exact test_pResolution (33ca2281) 9-Layer P/F/S Factorial Comparison ({title_extra})\n"
            "Cuts: chi2Sum/NDF < 20 && rMax_smt < 90 mm && NDF > 9 | 100 bins [-1.2, 1.2] | P=green, F=red, S=blue",
            fontsize=11.4, fontweight="bold", y=1.01,
        )
        fig.tight_layout()
        return _save_fig_pair(fig, out_dir, stem, pdf_report)

    primary_dsid = "110051" if "110051" in pres9_by_dsid and pres9_by_dsid["110051"] else next(iter(pres9_by_dsid), "")
    out_primary = _render_one(primary_dsid, "fig05_nine_layer_pfs_factorial", f"DSID {primary_dsid or 'N/A'}")
    if primary_dsid == "110051" and "100116" in pres9_by_dsid and pres9_by_dsid["100116"]:
        out_mu = _render_one("100116", "fig05b_nine_layer_pfs_factorial_muon100116", "DSID 100116 Muon 50k")
        out_primary["muon_100116_png"] = out_mu["png"]
        out_primary["muon_100116_pdf"] = out_mu["pdf"]
    return out_primary


# ---------------------------------------------------------------------------
# 5. Main Driver
# ---------------------------------------------------------------------------

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 11 Task 7: Comprehensive Factorial Ablation & Same-Track Comparison.")
    parser.add_argument("--tuples-root", type=Path, default=DEFAULT_TUPLES_ROOT)
    parser.add_argument("--wave4-root", type=Path, default=DEFAULT_WAVE4_ROOT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--bootstrap-bin", type=Path, default=DEFAULT_BOOTSTRAP_BIN)
    parser.add_argument("--dsids", default="100116,100117,100044,110051,110033,110038")
    parser.add_argument("--n-bootstrap", type=int, default=10000)
    parser.add_argument("--threads", type=int, default=28)
    parser.add_argument("--wave4-only", action="store_true", help="Extract read-only Wave 4 cross-check anchors only.")
    args = parser.parse_args(argv)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    dsids = [d.strip() for d in args.dsids.split(",") if d.strip()]

    wave4 = extract_wave4_anchors(args.wave4_root, dsids=dsids)
    (args.output_dir / "wave4_anchors.json").write_text(json.dumps(wave4, indent=2) + "\n")
    if args.wave4_only:
        for d, arms in wave4["datasets"].items():
            print(f"[task7] Wave 4 read-only DSID {d}: {len(arms)} arms extracted")
        return 0

    arm_matrix = generate_stage11_matrix()
    shards_by_dsid = discover_shard_tuples(args.tuples_root, dsids)
    skipped_by_dsid = load_skipped_extreme_events(args.tuples_root)

    dsid_results: dict[str, Any] = {}
    wave4_closure: dict[str, Any] = {}
    pres9_by_dsid: dict[str, Any] = {}
    all_tables: dict[str, dict[str, Any]] = {}

    for dsid in dsids:
        shards = shards_by_dsid.get(dsid, [])
        if not shards:
            print(f"[task7] WARNING: no completed shards for DSID {dsid}; skipping.")
            continue
        print(f"[task7] Loading DSID {dsid} ({len(shards)} shards, skipped_excl={len(skipped_by_dsid.get(dsid, set()))})...")
        tables = load_dsid_tables(
            shards, set(FACTORIAL_ARM_IDS), load_seeds=False, load_tracks=True,
            excluded_events=skipped_by_dsid.get(dsid, set()),
        )
        all_tables[dsid] = tables
        pres9_by_dsid[dsid] = merge_pres9layer_jsons(shards)
        truth = tables["truth"]
        tracks = tables["tracks"]

        paired_boot: dict[str, Any] = {}
        for arm_a, arm_b, desc in TASK7_KEY_PAIRS:
            if arm_a not in tracks or arm_b not in tracks:
                continue
            pkey = f"{arm_a}_vs_{arm_b}"
            bres = run_cpp_paired_bootstrap(
                truth, tracks[arm_a], tracks[arm_b], arm_a, arm_b,
                bootstrap_bin=args.bootstrap_bin,
                purity_grid=(0.50, 0.70, 0.90),
                n_bootstrap=args.n_bootstrap,
                threads=args.threads,
            )
            bres["pair_description"] = desc
            bres["cov_arm_a"] = arm_matrix["arms"][arm_a]["seed_covariance"]
            bres["cov_arm_b"] = arm_matrix["arms"][arm_b]["seed_covariance"]
            paired_boot[pkey] = bres

        # Per-arm factorial metrics & Wave 4 consistency diff
        arm_metrics: dict[str, Any] = {}
        w4_ds = wave4["datasets"].get(dsid, {})
        w4_diff: dict[str, Any] = {}
        for _, aid, _ in FACTORIAL_ORDER:
            # Find bootstrap result containing this arm
            found_arm = None
            found_boot = None
            for bres in paired_boot.values():
                if bres["meta"]["arm_a"] == aid:
                    found_arm = bres["by_purity"]["0.70"]["arm_a"]
                    bci = bres["by_purity"]["0.70"]["bootstrap_ci95"]
                    found_boot = {
                        "eff": bci["eff_a"],
                        "half_tail": bci["half_tail_a"],
                        "iqr68_r": bci["iqr68_r_a"],
                        "cond_charge_misid": bci["cond_charge_misid_a"],
                        "dp_eff_os": bci["dp_eff_os_a"],
                        "fake_rate": {"point": found_arm["fake_rate"], "ci95_lo": found_arm["fake_rate"], "ci95_hi": found_arm["fake_rate"]},
                    }
                    break
                if bres["meta"]["arm_b"] == aid:
                    found_arm = bres["by_purity"]["0.70"]["arm_b"]
                    bci = bres["by_purity"]["0.70"]["bootstrap_ci95"]
                    found_boot = {
                        "eff": bci["eff_b"],
                        "half_tail": bci["half_tail_b"],
                        "iqr68_r": bci["iqr68_r_b"],
                        "cond_charge_misid": bci["cond_charge_misid_b"],
                        "dp_eff_os": bci["dp_eff_os_b"],
                        "fake_rate": {"point": found_arm["fake_rate"], "ci95_lo": found_arm["fake_rate"], "ci95_hi": found_arm["fake_rate"]},
                    }
                    break
            if found_arm is not None:
                arm_metrics[aid] = {"summary": found_arm, "boot": found_boot}
                if aid in w4_ds:
                    wc = w4_ds[aid]["counts"]
                    w4_diff[aid] = {
                        "stage11_n_fid": found_arm["n_fid_total"],
                        "wave4_n_fid": wc.get("n_fid_total"),
                        "diff_n_fid": found_arm["n_fid_total"] - wc.get("n_fid_total", 0),
                        "stage11_n_primary": found_arm["n_primary"],
                        "wave4_n_fid_reco": wc.get("n_fid_reco"),
                        "diff_n_reco": found_arm["n_primary"] - wc.get("n_fid_reco", 0),
                        "stage11_n_half_tail": found_arm["n_half_tail"],
                        "wave4_n_half_tail": wc.get("n_half_tail"),
                        "diff_n_half_tail": found_arm["n_half_tail"] - wc.get("n_half_tail", 0),
                        "stage11_n_good95": found_arm["n_good95_total"],
                        "wave4_n_good95": wc.get("n_tracks_good95"),
                        "diff_n_good95": found_arm["n_good95_total"] - wc.get("n_tracks_good95", 0),
                        "stage11_n_fake": found_arm["n_fake"],
                        "wave4_n_fake": wc.get("n_tracks_good95_fake"),
                        "diff_n_fake": found_arm["n_fake"] - wc.get("n_tracks_good95_fake", 0),
                        "note": "Exact same-slice parity" if found_arm["n_fid_total"] == wc.get("n_fid_total") else "Different file/entry coverage (e.g. 100044 Wave4 f00[0,50k) vs S11 f00[0,25k)+f01[0,25k))",
                    }

        wave4_closure[dsid] = w4_diff
        dsid_results[dsid] = {
            "n_shards": len(shards),
            "symmetric_exclusion": tables.get("symmetric_exclusion_stats", {}),
            "arm_metrics": arm_metrics,
            "paired_bootstrap": paired_boot,
            "wave4_extra_arms_crosstab": {aid: w4_ds[aid] for aid in WAVE4_EXTRA_ARMS if aid in w4_ds},
        }

    # Build combined Muon (100116+100117) and Dark Photon (110051+110033) tables for headline dashboard & 2D plots
    def merge_subset(ds_sub: Sequence[str]) -> dict[str, Any]:
        ts = [all_tables[d]["truth"] for d in ds_sub if d in all_tables and all_tables[d]["truth"]]
        if not ts:
            return {"truth": {}, "tracks": {}}
        tk_keys = sorted(set.intersection(*[set(c.keys()) for c in ts]))
        t_m = {k: np.concatenate([c[k] for c in ts]) for k in tk_keys}
        tr_m: dict[str, dict[str, np.ndarray]] = {}
        for aid in FACTORIAL_ARM_IDS:
            cs = [all_tables[d]["tracks"][aid] for d in ds_sub if d in all_tables and aid in all_tables[d]["tracks"] and all_tables[d]["tracks"][aid]]
            if cs:
                ks = sorted(set.intersection(*[set(c.keys()) for c in cs]))
                tr_m[aid] = {k: np.concatenate([c[k] for c in cs]) for k in ks}
        return {"truth": t_m, "tracks": tr_m}

    mu_comb = merge_subset(["100116", "100117"])
    dp_comb = merge_subset(["110051", "110033"])

    factorial_dashboard_data: dict[str, dict[str, Any]] = {"muon_combined": {}, "dp_combined": {}}
    combined_pair_boot: dict[str, Any] = {}
    combined_pair_arrays: dict[str, Any] = {}

    for gname, gtab in [("muon_combined", mu_comb), ("dp_combined", dp_comb)]:
        if not gtab["truth"]:
            continue
        g_boot: dict[str, Any] = {}
        for arm_a, arm_b, desc in TASK7_KEY_PAIRS:
            if arm_a not in gtab["tracks"] or arm_b not in gtab["tracks"]:
                continue
            pkey = f"{arm_a}_vs_{arm_b}"
            bres = run_cpp_paired_bootstrap(
                gtab["truth"], gtab["tracks"][arm_a], gtab["tracks"][arm_b], arm_a, arm_b,
                bootstrap_bin=args.bootstrap_bin,
                purity_grid=(0.50, 0.70, 0.90),
                n_bootstrap=args.n_bootstrap,
                threads=args.threads,
            )
            bres["pair_description"] = desc
            g_boot[pkey] = bres
            # Populate dashboard entries
            for aid, side, suf in [(arm_a, "arm_a", "_a"), (arm_b, "arm_b", "_b")]:
                if aid not in factorial_dashboard_data[gname]:
                    arm_s = bres["by_purity"]["0.70"][side]
                    bci = bres["by_purity"]["0.70"]["bootstrap_ci95"]
                    factorial_dashboard_data[gname][aid] = {
                        "eff": bci[f"eff{suf}"],
                        "half_tail": bci[f"half_tail{suf}"],
                        "iqr68_r": bci[f"iqr68_r{suf}"],
                        "cond_charge_misid": bci[f"cond_charge_misid{suf}"],
                        "dp_eff_os": bci[f"dp_eff_os{suf}"],
                        "fake_rate": {"point": arm_s["fake_rate"], "ci95_lo": arm_s["fake_rate"], "ci95_hi": arm_s["fake_rate"]},
                    }
        if gname == "dp_combined" or not combined_pair_boot:
            combined_pair_boot = g_boot
            for arm_a, arm_b, _ in TASK7_KEY_PAIRS:
                if arm_a in gtab["tracks"] and arm_b in gtab["tracks"]:
                    combined_pair_arrays[f"{arm_a}_vs_{arm_b}"] = extract_same_track_arrays(
                        gtab["truth"], gtab["tracks"][arm_a], gtab["tracks"][arm_b], purity_min=0.70
                    )

    # Generate all 5 English figures using mandatory FASER Collaboration style + combined report PDF
    fms = setup_faser_style(scale_multipanel=0.72)
    report_pdf = args.output_dir / "task07_ablation_report.pdf"
    figures: dict[str, dict[str, str]] = {}
    with PdfPages(report_pdf) as pdf:
        figures["fig01"], fig01_bins = plot_fig01_factorial_dashboard(factorial_dashboard_data, args.output_dir, pdf, fms=fms)
        figures["fig02"], fig02_bins = plot_fig02_2d_correlations(combined_pair_arrays, combined_pair_boot, args.output_dir, pdf, fms=fms)
        figures["fig03"], fig03_bins = plot_fig03_same_track_outcomes(combined_pair_arrays, combined_pair_boot, args.output_dir, pdf, fms=fms)
        figures["fig04"], fig04_bins = plot_fig04_lost_vs_gained_kinematics(combined_pair_arrays, combined_pair_boot, args.output_dir, pdf, fms=fms)
        figures["fig05"] = plot_fig05_nine_layer_pfs(pres9_by_dsid, args.output_dir, pdf, fms=fms)

    summary = {
        "schema_version": 1,
        "task": "Stage 11 Task 7: Comprehensive 10-Arm Factorial Ablation & Same-Track Comparison",
        "plot_style": "faser-mpl-style (faser, Simulation Internal)",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "dsids_requested": dsids,
        "dsids_processed": sorted(dsid_results.keys()),
        "factorial_order": [{"id": fid, "arm_id": aid, "label": lbl} for fid, aid, lbl in FACTORIAL_ORDER],
        "seed_covariances_disclosed": {
            aid: arm_matrix["arms"][aid]["seed_covariance"] for aid in FACTORIAL_ARM_IDS
        },
        "wave4_consistency_closure": wave4_closure,
        "factorial_dashboard": factorial_dashboard_data,
        "dsid_results": dsid_results,
        "figures": figures,
        "report_pdf": str(report_pdf),
    }
    bin_counts = {
        "schema_version": 1,
        "fig01_factorial_dashboard": fig01_bins,
        "fig02_2d_correlations": fig02_bins,
        "fig03_same_track_outcomes": fig03_bins,
        "fig04_lost_vs_gained_kinematics": fig04_bins,
        "fig05_pres9layer_by_dsid": pres9_by_dsid,
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (args.output_dir / "bin_counts.json").write_text(json.dumps(bin_counts, indent=2) + "\n")
    print(f"[task7] Completed cleanly -> {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
