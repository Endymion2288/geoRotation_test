#!/usr/bin/env python3
"""Stage 11 Task 4: Muon Energy Loss & MC Truth Reference Bias Analysis & Figures.

Implements the complete 4-step protocol from roadmap/07_physics_investigations_plan.md:
  - Step 1: Codified MC truth reference data-model audit (RDO/HITS/writers, z_F=-3990 mm).
  - Step 2: Live FASERNU-04 G4Navigator ray-trace + PDG/NIST/GMS slab-transport reference.
  - Step 3: Quantitative comparison vs observed 100116/100117/100044 bias & 9-layer depth invariance.
  - Step 4: Two-tier independent validation:
      * 4a: TruthEvent discrete continuation p_disc_st1 re-referencing + ACTS 2x2 CkfEnergyLoss/MS ablation (G_T4_mat).
      * 4b: S11-B4 6,000-event local-truth Geant4+Digi+Reco muon closure against exact p_G4_S1.

Produces:
  - fig01_fasernu04_material_budget_raytrace.{png,pdf}
  - fig02_analytical_eloss_mean_median_mpv.{png,pdf}
  - fig03_observed_bias_vs_analytical_and_depth.{png,pdf}
  - fig04_step4_local_truth_g4_and_acts_ablation.{png,pdf}
  - task04_muon_eloss_report.pdf (multi-page report)
  - summary.json & bin_counts.json
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import math
from pathlib import Path
import sys
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

RESULTS_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss"
)
SHARED_TUPLES_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples"
)

# Canonical arm integer IDs from configs/stage11_arm_configs.py
ARM_IDS = {
    "U0_baseline": 0,
    "R0_rot_only": 7,
    "R7_all_stage09": 14,
    "R7_eloss_off": 15,
    "R7_ms_off": 16,
    "R7_eloss_ms_off": 17,
}

# Fine logarithmic momentum bins [GeV]
P_BINS_GEV = np.array([10.0, 15.0, 22.0, 32.0, 48.0, 70.0, 100.0, 150.0, 230.0, 360.0, 600.0, 1000.0, 2000.0, 3000.0])

FASER_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")
if FASER_STYLE_SRC.is_dir() and str(FASER_STYLE_SRC) not in sys.path:
    sys.path.insert(0, str(FASER_STYLE_SRC))


def apply_faser_plot_style(multi_panel: bool = True):
    """Apply official FASER Collaboration style (`faser-mpl-style`)."""
    import faser_mpl_style as fms

    fms.use_faser_style("faser")
    if multi_panel:
        plt.rcParams.update(
            {
                "font.size": 10.5,
                "axes.titlesize": 11.2,
                "axes.labelsize": 11.0,
                "legend.fontsize": 8.6,
                "xtick.labelsize": 9.5,
                "ytick.labelsize": 9.5,
                "axes.grid": True,
                "grid.alpha": 0.22,
                "figure.dpi": 150,
            }
        )
    return fms


def bootstrap_median_ci(vals: np.ndarray, n_boot: int = 2000, seed: int = 1104) -> tuple[float, float, float]:
    """Return (median, half_ci95_lo, half_ci95_hi) via deterministic bootstrap."""
    v = vals[np.isfinite(vals)]
    if len(v) == 0:
        return (float("nan"), float("nan"), float("nan"))
    med = float(np.median(v))
    if len(v) < 5:
        return (med, 0.0, 0.0)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(v), size=(n_boot, len(v)))
    meds = np.median(v[idx], axis=1)
    q025, q975 = np.percentile(meds, [2.5, 97.5])
    return (med, max(0.0, med - float(q025)), max(0.0, float(q975) - med))


def robust_stats(vals: np.ndarray, seed: int = 1104) -> dict[str, Any]:
    raw_n = int(len(vals))
    v = vals[np.isfinite(vals)]
    fin_n = int(len(v))
    if fin_n == 0:
        return {"raw_entries": raw_n, "finite_entries": 0}
    med, ci_lo, ci_hi = bootstrap_median_ci(v, n_boot=1000, seed=seed)
    q16, q84, q95 = np.percentile(v, [16.0, 84.0, 95.0])
    mean = float(np.mean(v))
    sem = float(np.std(v, ddof=1) / math.sqrt(fin_n)) if fin_n > 1 else 0.0
    return {
        "raw_entries": raw_n,
        "finite_entries": fin_n,
        "median": med,
        "median_ci95_lo": ci_lo,
        "median_ci95_hi": ci_hi,
        "mean": mean,
        "mean_sem": sem,
        "q16": float(q16),
        "q84": float(q84),
        "iqr68": 0.5 * float(q84 - q16),
        "q95": float(q95),
    }


def step1_truth_audit() -> dict[str, Any]:
    """Codified Step 1 MC truth reference audit grounded in mr/integration source & live RDO inspection."""
    return {
        "frame": "Physical FASER frame F (x_F, y_F, z_F) [mm]",
        "muon_mc_generation_z_F_mm": -3990.0,
        "datasets_audited": ["100116 (mu+ 2D)", "100117 (mu- 2D)", "100044 (mu+ 5 mrad)", "110051 (A'->e+e-)"],
        "track_record_collection_present_in_rdo_or_hits": False,
        "faser_si_hit_stores_local_momentum": False,
        "extrapolation_tool_default_eloss": False,
        "extrapolation_tool_default_ms": False,
        "writers_table": [
            {
                "tool": "RootTrajectoryStatesWriterTool.cxx:421-471",
                "branch": "t_eQOP [1/MeV]",
                "definition": "q / |p_prod| from HepMC production vertex via FaserSiHit->particleLink()",
                "eloss_applied": False,
            },
            {
                "tool": "RootTrajectorySummaryWriterTool.cxx:550-569,807-839",
                "branch": "t_p [GeV]",
                "definition": "FaserActsExtrapolationTool from production_vertex with InteractionEloss=False -> exact p_prod",
                "eloss_applied": False,
            },
            {
                "tool": "RootSeedWriteTool.cxx:712-738,907-922",
                "branch": "t_QoverP [GeV^-1] (t_p/t_pT BUGGY: missing .clear())",
                "definition": "Same zero-Eloss extrapolation -> exact q / p_prod; NEVER read t_p or t_pT",
                "eloss_applied": False,
            },
            {
                "tool": "FiducialParticleTool.cxx:45-57,143-184",
                "branch": "truth_st{0..3}_p{x,y,z}",
                "definition": "Local SiHit chord direction scaled by HepMC production magnitude |p_prod|",
                "eloss_applied": False,
            },
        ],
        "physical_conclusion": (
            "100% of muon primaries in 100116/100117/100044 originate at z_F = -3990.0 mm upstream of "
            "TrenchAndWall Concrete (827.2 mm), VetoNu, FASERnu (730 W/emulsion plates + SSteel box), IFT, "
            "Veto 100 mm Pb radiator, and Trigger (~1,965 g/cm^2, ~258.4 X_0 total). Every Calypso writer "
            "records unmodified production momentum p_prod (zero energy loss), whereas 3-station tracking "
            "measures the post-absorber local momentum p_G4(S1..S3) after multi-GeV physical energy loss."
        ),
    }


def rebucket_axis_intervals(raytrace: dict[str, Any]) -> list[dict[str, Any]]:
    """Re-partition axis_z_profile into clean physical subsystem intervals with zero double-counting."""
    defs = [
        ("I0", "TrenchAndWall Concrete", -3990.0, -3162.0),
        ("I1", "VetoNu + FASERnu BoxFront", -3162.0, -3027.0),
        ("I2", "FASERnu W/Emul/PS + Pusher/Back", -3027.0, -1920.0),
        ("I3", "IFT Station 0", -1920.0, -1805.0),
        ("I4", "Veto Scint + 100 mm Lead", -1805.0, -1580.0),
        ("I5", "Decay Volume + Trigger + Air", -1580.0, 5.0),
        ("I6", "Station 1", 5.0, 120.0),
        ("I7", "Central Dipole Air + Station 2", 120.0, 1320.0),
        ("I8", "Downstream Dipole Air + Station 3", 1320.0, 2500.0),
        ("I9", "Post-S3 / Preshower", 2500.0, 2650.0),
    ]
    rows = []
    for iv_id, label, z0, z1 in defs:
        mass = 0.0
        x0 = 0.0
        dz = 0.0
        for seg in raytrace["axis_z_profile"]:
            a = max(z0, float(seg["z0_mm"]))
            b = min(z1, float(seg["z1_mm"]))
            if b <= a:
                continue
            frac = (b - a) / max(1e-12, float(seg["dz_mm"]))
            dz += b - a
            mass += float(seg["mass_g_cm2"]) * frac
            x0 += float(seg["X0"]) * frac
        rows.append(
            {
                "id": iv_id,
                "label": label,
                "z_min_mm": z0,
                "z_max_mm": z1,
                "length_mm": round(dz, 4),
                "mass_g_cm2": round(mass, 4),
                "X0": round(x0, 4),
            }
        )
    return rows


def load_s11_b1_muon_data(tuples_root: Path) -> dict[str, Any]:
    """Load S11-B1 shared compact ROOT tuples for 100116, 100117, 100044 + G_T4_mat."""
    import uproot

    # Discover all ROOT files under tuples_root/shards or tuples_root/b1*
    root_files = sorted(
        p
        for p in tuples_root.rglob("*.root")
        if any(ds in p.name or ds in str(p) for ds in ("100116", "100117", "100044"))
        and "b0_smoke" not in str(p)
    )
    if not root_files:
        return {"available": False, "n_files": 0}

    # Group files by dataset and load necessary branches only (fast vectorized uproot!)
    ds_tracks: dict[str, dict[str, list[np.ndarray]]] = {}
    ds_truth: dict[str, dict[str, list[np.ndarray]]] = {}
    ds_wafer: dict[str, list[dict[str, np.ndarray]]] = {}
    t4_mat_tracks: list[dict[str, np.ndarray]] = []
    t4_mat_truth: list[dict[str, np.ndarray]] = []
    file_coverage: dict[str, set[str]] = {"100116": set(), "100117": set(), "100044": set()}
    seen_truth_shards: set[tuple[str, str, int]] = set()

    for rf in root_files:
        name = str(rf)
        ds = next((d for d in ("100116", "100117", "100044") if d in name), None)
        if ds is None:
            continue
        is_t4_mat = "G_T4_mat" in name
        try:
            f = uproot.open(rf)
        except Exception:
            continue
        if "tracks_compact" not in f or "truth_particles" not in f:
            continue

        # Read truth_particles
        tp = f["truth_particles"].arrays(
            ["file_id", "source_entry", "barcode", "pdg", "is_fiducial", "p_prod", "p_disc_st1", "z_disc_st1"],
            library="np",
        )
        # Read tracks_compact
        tk = f["tracks_compact"].arrays(
            [
                "file_id",
                "source_entry",
                "arm_id",
                "is_good95",
                "p_reco",
                "qop_fit",
                "maj_bc",
                "purity",
                "n_maj_hits",
                "chi2_ndof",
                "track_nr",
            ],
            library="np",
        )

        if is_t4_mat:
            t4_mat_truth.append(tp)
            t4_mat_tracks.append(tk)
            continue

        # Track file coverage (unique file_ids)
        if len(tp["file_id"]) > 0:
            for fid in np.unique(tp["file_id"]):
                file_coverage[ds].add(f"{ds}_f{int(fid):02d}")

        # Only keep R0_rot_only and R7_all_stage09 for Step 3 / Step 4a
        arm_mask = (tk["arm_id"] == ARM_IDS["R7_all_stage09"]) | (tk["arm_id"] == ARM_IDS["R0_rot_only"])
        if np.any(arm_mask):
            d_tk = ds_tracks.setdefault(ds, {k: [] for k in tk})
            for k, arr in tk.items():
                d_tk[k].append(arr[arm_mask])

            # Deduplicate truth_particles per (dataset, file_id, min_source_entry) across arm groups
            if len(tp["source_entry"]) > 0:
                shard_key = (ds, str(int(tp["file_id"][0])), int(tp["source_entry"].min()))
                if shard_key not in seen_truth_shards:
                    seen_truth_shards.add(shard_key)
                    d_tp = ds_truth.setdefault(ds, {k: [] for k in tp})
                    for k, arr in tp.items():
                        d_tp[k].append(arr)

        # Read wafer18_states if populated (100116/100117/100044 f00 slices)
        if "wafer18_states" in f and f["wafer18_states"].num_entries > 0:
            w = f["wafer18_states"].arrays(
                ["arm_id", "is_good95", "purity", "station", "layer", "has_smt", "qop_smt", "t_qop_GeVinv"],
                library="np",
            )
            w_mask = (w["arm_id"] == ARM_IDS["R7_all_stage09"]) & (w["is_good95"] == 1) & (w["purity"] >= 0.70)
            if np.any(w_mask):
                ds_wafer.setdefault(ds, []).append({k: v[w_mask] for k, v in w.items()})

    # Build per-dataset matched arrays (best Good95 track per truth particle, purity >= 0.70)
    by_ds: dict[str, Any] = {}
    for ds in ("100116", "100117", "100044"):
        if ds not in ds_tracks or ds not in ds_truth:
            continue
        tp = {k: np.concatenate(v) for k, v in ds_truth[ds].items()}
        tk = {k: np.concatenate(v) for k, v in ds_tracks[ds].items()}

        # Index truth_particles by (file_id, source_entry, barcode)
        truth_map: dict[tuple[int, int, int], tuple[float, float]] = {}
        n_fid = 0
        for i in range(len(tp["p_prod"])):
            if tp["is_fiducial"][i]:
                n_fid += 1
            key = (int(tp["file_id"][i]), int(tp["source_entry"][i]), int(tp["barcode"][i]))
            truth_map[key] = (float(tp["p_prod"][i]), float(tp["p_disc_st1"][i]))

        # Select best Good95 track per (arm_id, file_id, source_entry, maj_bc)
        best: dict[tuple[int, int, int, int], tuple[tuple[int, float, float, int], float]] = {}
        g95_mask = (tk["is_good95"] == 1) & (tk["purity"] >= 0.70) & np.isfinite(tk["p_reco"]) & (tk["p_reco"] > 0)
        idxs = np.nonzero(g95_mask)[0]
        for i in idxs:
            aid = int(tk["arm_id"][i])
            k = (aid, int(tk["file_id"][i]), int(tk["source_entry"][i]), int(tk["maj_bc"][i]))
            rank = (int(tk["n_maj_hits"][i]), float(tk["purity"][i]), -float(tk["chi2_ndof"][i]), -int(tk["track_nr"][i]))
            prev = best.get(k)
            if prev is None or rank > prev[0]:
                best[k] = (rank, float(tk["p_reco"][i]))

        p_prod_list, p_disc_list, p_reco_list = [], [], []
        for (aid, fid, se, bc), (_, p_rec) in best.items():
            if aid != ARM_IDS["R7_all_stage09"]:
                continue
            tinfo = truth_map.get((fid, se, bc))
            if tinfo is None:
                continue
            pp, pd = tinfo
            if pp > 0:
                p_prod_list.append(pp)
                p_disc_list.append(pd if (math.isfinite(pd) and pd > 0) else pp)
                p_reco_list.append(p_rec)

        p_prod_arr = np.array(p_prod_list, dtype=np.float64)
        p_disc_arr = np.array(p_disc_list, dtype=np.float64)
        p_reco_arr = np.array(p_reco_list, dtype=np.float64)

        # Bin residuals vs p_prod and vs p_disc_st1
        bin_rows = []
        for b in range(len(P_BINS_GEV) - 1):
            plo, phi = float(P_BINS_GEV[b]), float(P_BINS_GEV[b + 1])
            m = (p_prod_arr >= plo) & (p_prod_arr < phi)
            if np.sum(m) < 5:
                continue
            res_prod = (p_reco_arr[m] - p_prod_arr[m]) / p_prod_arr[m]
            res_disc = (p_reco_arr[m] - p_disc_arr[m]) / p_disc_arr[m]
            st_prod = robust_stats(res_prod, seed=1104 + b)
            st_disc = robust_stats(res_disc, seed=2104 + b)
            bin_rows.append(
                {
                    "p_min_GeV": plo,
                    "p_max_GeV": phi,
                    "p_center_GeV": float(np.median(p_prod_arr[m])),
                    "n_tracks": int(np.sum(m)),
                    "vs_p_prod": st_prod,
                    "vs_p_disc_st1": st_disc,
                }
            )

        # 9-layer depth-invariance test from wafer18_states
        layer_res: dict[str, list[float]] = {f"S{st}L{la}": [] for st in (1, 2, 3) for la in (0, 1, 2)}
        if ds in ds_wafer:
            for chunk in ds_wafer[ds]:
                for i in range(len(chunk["station"])):
                    sts = chunk["station"][i]
                    lays = chunk["layer"][i]
                    hsmt = chunk["has_smt"][i]
                    qsmt = chunk["qop_smt"][i]
                    tqop = chunk["t_qop_GeVinv"][i]
                    for j in range(len(sts)):
                        if not hsmt[j]:
                            continue
                        st = int(sts[j])
                        la = int(lays[j])
                        if st not in (1, 2, 3) or la not in (0, 1, 2):
                            continue
                        qs = float(qsmt[j])
                        qt = float(tqop[j])
                        if abs(qs) > 1e-9 and abs(qt) > 1e-9:
                            p_s = 1.0 / abs(qs)
                            p_t = 1.0 / abs(qt)
                            layer_res[f"S{st}L{la}"].append((p_s - p_t) / p_t)

        layer_summary = {}
        for k, vals in layer_res.items():
            if vals:
                layer_summary[k] = robust_stats(np.array(vals, dtype=np.float64), seed=3104)

        by_ds[ds] = {
            "files_covered": sorted(file_coverage[ds]),
            "n_fid_truth": n_fid,
            "n_matched_R7_good95": int(len(p_prod_arr)),
            "p_bins": bin_rows,
            "layers_9_depth_invariance": layer_summary,
        }

    # G_T4_mat 2x2 ACTS CkfEnergyLoss / CkfMultipleScattering ablation on 100116 f00
    acts_ablation: dict[str, Any] = {"available": False}
    if t4_mat_tracks and t4_mat_truth:
        tk_m = {k: np.concatenate([c[k] for c in t4_mat_tracks]) for k in t4_mat_tracks[0]}
        tp_m = {k: np.concatenate([c[k] for c in t4_mat_truth]) for k in t4_mat_truth[0]}
        tmap = {
            (int(tp_m["file_id"][i]), int(tp_m["source_entry"][i]), int(tp_m["barcode"][i])): float(tp_m["p_prod"][i])
            for i in range(len(tp_m["p_prod"]))
        }
        mat_arms = ["R7_all_stage09", "R7_eloss_off", "R7_ms_off", "R7_eloss_ms_off"]
        per_arm: dict[str, dict[tuple[int, int, int], float]] = {a: {} for a in mat_arms}
        best_rank: dict[tuple[str, int, int, int], tuple[int, float, float, int]] = {}
        for i in range(len(tk_m["arm_id"])):
            if not (tk_m["is_good95"][i] == 1 and tk_m["purity"][i] >= 0.70 and math.isfinite(tk_m["p_reco"][i]) and tk_m["p_reco"][i] > 0):
                continue
            aid_int = int(tk_m["arm_id"][i])
            aname = next((a for a in mat_arms if ARM_IDS[a] == aid_int), None)
            if aname is None:
                continue
            key = (int(tk_m["file_id"][i]), int(tk_m["source_entry"][i]), int(tk_m["maj_bc"][i]))
            rk = (int(tk_m["n_maj_hits"][i]), float(tk_m["purity"][i]), -float(tk_m["chi2_ndof"][i]), -int(tk_m["track_nr"][i]))
            if (aname, *key) not in best_rank or rk > best_rank[(aname, *key)]:
                best_rank[(aname, *key)] = rk
                per_arm[aname][key] = float(tk_m["p_reco"][i])

        ref = per_arm["R7_all_stage09"]
        comp = {}
        for a in mat_arms:
            common = sorted(set(ref.keys()) & set(per_arm[a].keys()))
            if not common:
                continue
            dp_GeV = np.array([per_arm[a][k] - ref[k] for k in common], dtype=np.float64)
            dp_rel = np.array([(per_arm[a][k] - ref[k]) / ref[k] for k in common], dtype=np.float64)
            res_prod = np.array([(per_arm[a][k] - tmap[k]) / tmap[k] for k in common if k in tmap and tmap[k] > 0], dtype=np.float64)
            comp[a] = {
                "n_good95": len(per_arm[a]),
                "n_common_with_R7": len(common),
                "delta_p_vs_R7_GeV": robust_stats(dp_GeV, seed=4104),
                "delta_p_rel_vs_R7": robust_stats(dp_rel, seed=4105),
                "res_vs_p_prod": robust_stats(res_prod, seed=4106),
            }
        acts_ablation = {"available": True, "dataset": "100116_f00 (10k)", "arms": comp}

    return {
        "available": len(by_ds) > 0,
        "n_files_loaded": len(root_files),
        "by_dataset": by_ds,
        "acts_2x2_ablation": acts_ablation,
    }


def load_s11_b4_data(shards_root: Path, analytical: dict[str, Any]) -> dict[str, Any]:
    """Load all completed S11-B4 local-truth muon gun shards."""
    shard_files = sorted(shards_root.glob("*/events_compact.json.gz"))
    if not shard_files:
        return {"available": False, "n_shards": 0}

    ana_by_e = {float(r["E_GeV"]): r for r in analytical["energies"]}
    events_by_e: dict[float, list[dict[str, Any]]] = {}
    total_events = 0
    for sf in shard_files:
        payload = json.loads(gzip.open(sf, "rt", encoding="utf-8").read())
        e_val = float(payload["beam_p_GeV"])
        evs = payload["events"]
        events_by_e.setdefault(e_val, []).extend(evs)
        total_events += len(evs)

    plane_keys = [
        "z_m3163_post_concrete",
        "z_m3112_vetonu",
        "z_m1970_post_fasernu",
        "z_m1860_ift",
        "z_m1600_post_veto_pb",
        "z_p47_4_s1",
        "z_p1237_4_s2",
        "z_p2427_4_s3",
    ]

    by_energy: dict[str, Any] = {}
    for e_val in sorted(events_by_e.keys()):
        evs = events_by_e[e_val]
        dE_s1_all_list = []
        dE_s1_inbore_list = []
        dE_s1_to_s3_list = []
        dE_by_plane: dict[str, list[float]] = {pk: [] for pk in plane_keys}
        r7_vs_prod, r7_vs_disc, r7_vs_s1 = [], [], []
        r0_vs_prod, r0_vs_s1 = [], []
        r7_mup_vs_s1, r7_mum_vs_s1 = [], []
        r7_minus_noeloss = []
        n_g95_r7 = 0
        n_g95_r0 = 0
        n_reach_s1 = 0
        n_inbore_s1 = 0

        for ev in evs:
            p0 = float(ev["prod"].get("p_GeV", e_val))
            pl = ev.get("planes", {})
            for pk in plane_keys:
                if pk in pl:
                    dE_by_plane[pk].append(p0 - float(pl[pk]["p_GeV"]))
            s1_rec = pl.get("z_p47_4_s1")
            s3_rec = pl.get("z_p2427_4_s3")
            veto_rec = pl.get("z_m1600_post_veto_pb")
            ps1 = s1_rec.get("p_GeV") if s1_rec else None
            ps3 = s3_rec.get("p_GeV") if s3_rec else None
            if ps1 is not None:
                n_reach_s1 += 1
                de_val = p0 - float(ps1)
                dE_s1_all_list.append(de_val)
                r_s1 = math.hypot(float(s1_rec["x_mm"]), float(s1_rec["y_mm"]))
                r_veto = math.hypot(float(veto_rec["x_mm"]), float(veto_rec["y_mm"])) if veto_rec else 0.0
                if r_s1 < 95.0 and r_veto < 100.0:
                    n_inbore_s1 += 1
                    dE_s1_inbore_list.append(de_val)
                if ps3 is not None and r_s1 < 95.0:
                    r_s3 = math.hypot(float(s3_rec["x_mm"]), float(s3_rec["y_mm"]))
                    if r_s3 < 95.0:
                        dE_s1_to_s3_list.append(float(ps1) - float(ps3))

            p_disc = ev.get("truth_disc", {}).get("p_disc_st1_GeV")
            if p_disc is None or not math.isfinite(p_disc) or p_disc <= 0:
                p_disc = p0

            t0 = ev["arms"].get("R0_rot_only", {}).get("track")
            t7 = ev["arms"].get("R7_all_stage09", {}).get("track")
            t7n = ev["arms"].get("R7_eloss_off", {}).get("track")
            if t0 and t0.get("is_good95") and t0.get("purity", 0.0) >= 0.70:
                n_g95_r0 += 1
                pr0 = float(t0["p_reco_GeV"])
                r0_vs_prod.append((pr0 - p0) / p0)
                if ps1 is not None and ps1 > 0:
                    r0_vs_s1.append((pr0 - float(ps1)) / float(ps1))
            if t7 and t7.get("is_good95") and t7.get("purity", 0.0) >= 0.70:
                n_g95_r7 += 1
                pr7 = float(t7["p_reco_GeV"])
                r7_vs_prod.append((pr7 - p0) / p0)
                r7_vs_disc.append((pr7 - float(p_disc)) / float(p_disc))
                if ps1 is not None and ps1 > 0:
                    rs1 = (pr7 - float(ps1)) / float(ps1)
                    r7_vs_s1.append(rs1)
                    if int(ev["pdg"]) == -13:
                        r7_mup_vs_s1.append(rs1)
                    else:
                        r7_mum_vs_s1.append(rs1)
                if t7n and t7n.get("is_good95") and t7n.get("purity", 0.0) >= 0.70:
                    r7_minus_noeloss.append(pr7 - float(t7n["p_reco_GeV"]))

        dE_s1_all_arr = np.array(dE_s1_all_list, dtype=np.float64)
        dE_s1_arr = np.array(dE_s1_inbore_list, dtype=np.float64)
        st_dE_all = robust_stats(dE_s1_all_arr, seed=5004 + int(e_val))
        st_dE = robust_stats(dE_s1_arr, seed=5104 + int(e_val))
        st_s13 = robust_stats(np.array(dE_s1_to_s3_list, dtype=np.float64), seed=5204 + int(e_val))
        st_r7_prod = robust_stats(np.array(r7_vs_prod, dtype=np.float64), seed=5304 + int(e_val))
        st_r7_disc = robust_stats(np.array(r7_vs_disc, dtype=np.float64), seed=5404 + int(e_val))
        st_r7_s1 = robust_stats(np.array(r7_vs_s1, dtype=np.float64), seed=5504 + int(e_val))
        st_r0_prod = robust_stats(np.array(r0_vs_prod, dtype=np.float64), seed=5604 + int(e_val))
        st_r0_s1 = robust_stats(np.array(r0_vs_s1, dtype=np.float64), seed=5704 + int(e_val))
        st_noel = robust_stats(np.array(r7_minus_noeloss, dtype=np.float64), seed=5804 + int(e_val))

        ana_u = ana_by_e[e_val]["upstream_S1"]
        ana_med = float(ana_u["full_median_GeV"])
        g4_med = float(st_dE.get("median", float("nan")))
        rel_diff = (ana_med - g4_med) / g4_med if (math.isfinite(g4_med) and g4_med > 0) else float("nan")

        # Histogram matching analytical upstream_S1_hist binning (bore-contained muons, excluding yoke punch-through)
        h_ana = ana_by_e[e_val].get("upstream_S1_hist", {})
        h_xmin = float(h_ana.get("xmin_GeV", 0.0))
        h_xmax = float(h_ana.get("xmax_GeV", min(e_val, 30.0)))
        nb = len(h_ana.get("counts", [])) or 120
        edges = np.linspace(h_xmin, h_xmax, nb + 1)
        g4_counts, _ = np.histogram(dE_s1_arr, bins=edges)
        g4_overflow = int(np.sum(dE_s1_arr >= h_xmax))

        by_energy[f"{int(e_val)}"] = {
            "E_GeV": e_val,
            "n_events": len(evs),
            "n_reach_S1": n_reach_s1,
            "n_inbore_S1": n_inbore_s1,
            "n_good95_R0": n_g95_r0,
            "n_good95_R7": n_g95_r7,
            "g4_dE_upstream_S1_GeV": st_dE,
            "g4_dE_upstream_S1_all_incl_yoke_GeV": st_dE_all,
            "g4_dE_S1_to_S3_GeV": st_s13,
            "g4_dE_by_plane_median_GeV": {
                pk: (float(np.median(v)) if v else None) for pk, v in dE_by_plane.items()
            },
            "ana_dE_upstream_S1_median_GeV": ana_med,
            "ana_dE_upstream_S1_mean_GeV": float(ana_u["full_mean_GeV"]),
            "ana_vs_g4_rel_diff": rel_diff,
            "R7_res_vs_p_prod": st_r7_prod,
            "R7_res_vs_p_disc_st1": st_r7_disc,
            "R7_res_vs_p_G4_S1": st_r7_s1,
            "R7_res_vs_p_G4_S1_median": st_r7_s1.get("median"),
            "R7_mup_vs_p_G4_S1_median": float(np.median(r7_mup_vs_s1)) if r7_mup_vs_s1 else None,
            "R7_mum_vs_p_G4_S1_median": float(np.median(r7_mum_vs_s1)) if r7_mum_vs_s1 else None,
            "R0_res_vs_p_prod": st_r0_prod,
            "R0_res_vs_p_G4_S1": st_r0_s1,
            "R7_minus_R7_eloss_off_GeV": st_noel,
            "R7_minus_R7_eloss_off_median_GeV": st_noel.get("median"),
            "g4_dE_hist": {
                "xmin_GeV": h_xmin,
                "xmax_GeV": h_xmax,
                "nbins": nb,
                "counts": [int(x) for x in g4_counts],
                "overflow": g4_overflow,
            },
        }

    return {
        "available": True,
        "n_shards": len(shard_files),
        "total_events": total_events,
        "by_energy": by_energy,
    }


def make_fig01(raytrace: dict[str, Any], clean_ivs: list[dict[str, Any]], out_dir: Path, pdf: PdfPages) -> dict[str, Any]:
    """Fig 01: Cumulative g/cm^2 and X_0 vs z_F from live FASERNU-04 G4Navigator ray-trace."""
    fms = apply_faser_plot_style(multi_panel=True)
    segs = raytrace["axis_z_profile"]
    zs = [float(segs[0]["z0_mm"])]
    cm = [0.0]
    cx = [0.0]
    for s in segs:
        zs.append(float(s["z1_mm"]))
        cm.append(float(s["cum_mass_g_cm2"]))
        cx.append(float(s["cum_X0"]))
    zs_arr = np.array(zs)
    cm_arr = np.array(cm)
    cx_arr = np.array(cx)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11.8, 7.9), sharex=True, gridspec_kw={"height_ratios": [1.1, 1.0]})

    bands = [
        (-3990, -3162.8, "faser:gray", "I0: Concrete\n(198.5 g/cm²)"),
        (-3162.8, -3027, "faser:orange", "I1: VetoNu+Box"),
        (-3027, -1920, "faser:red", "I2: FASERnu W/Emul\n(~1621 g/cm², 231 $X_0$)"),
        (-1805, -1580, "faser:purple", "I4: Veto 100mm Pb\n(122.8 g/cm², 18 $X_0$)"),
        (5, 120, "faser:green", "S1"),
        (1190, 1290, "faser:green", "S2"),
        (2380, 2480, "faser:green", "S3"),
    ]
    for ax in (ax1, ax2):
        for z0, z1, col, _ in bands:
            ax.axvspan(z0, z1, color=col, alpha=0.22, lw=0)

    ax1.plot(zs_arr, cm_arr, color="faser:blue", lw=2.3, label=r"Central axis ($x_F=0, y_F=0$)")
    ax1.set_ylabel(r"Cumulative Mass Thickness [g/cm$^2$]")
    fms.draw_faser_label(
        ax=ax1,
        status="Simulation Internal",
        loc="outside",
        fontsize=12.0,
    )
    ax1.text(
        1.0,
        1.025,
        r"FASERNU-04 Live G4Navigator Ray-Trace (Frame $F$, 25 Rays $r \leq 95$ mm)",
        transform=ax1.transAxes,
        ha="right",
        va="bottom",
        fontsize=10.2,
    )
    ax1.set_ylim(-40, 2260)
    for z0, z1, _, lbl in bands:
        zm = 0.5 * (z0 + z1)
        if "S1" in lbl or "S2" in lbl or "S3" in lbl:
            ax1.text(zm, 2070, lbl, ha="center", va="bottom", fontsize=8.8, fontweight="bold", color="faser:green")
        elif "Concrete" in lbl:
            ax1.text(zm, 420, lbl, ha="center", va="bottom", fontsize=8.2, fontweight="bold", color="faser:gray")
        elif "FASERnu" in lbl:
            ax1.text(zm - 210, 1420, lbl, ha="center", va="center", fontsize=8.4, fontweight="bold", color="faser:tango-red")
        elif "Pb" in lbl:
            ax1.annotate(
                lbl,
                xy=(zm, 1900),
                xytext=(-1320, 1480),
                arrowprops=dict(arrowstyle="->", color="faser:purple", lw=1.1),
                fontsize=8.3,
                fontweight="bold",
                color="faser:purple",
            )

    # Inset: 25-ray aperture uniformity upstream of S1
    ins = ax1.inset_axes([0.62, 0.14, 0.35, 0.42])
    rs = [r["r_F_mm"] for r in raytrace["rays"]]
    ms = [r["upstream_S1_mass_g_cm2"] for r in raytrace["rays"]]
    ins.scatter(rs, ms, s=26, color="faser:blue", edgecolor="white", lw=0.5, zorder=3)
    ins.axhline(np.mean(ms), color="faser:red", ls="--", lw=1.2)
    ins.set_title("25-Ray Transverse Uniformity (Upstream S1)", fontsize=8.2)
    ins.set_xlabel(r"$r_F$ [mm]", fontsize=7.8)
    ins.set_ylabel(r"Mass [g/cm$^2$]", fontsize=7.8)
    ins.set_ylim(1960, 1972)
    ins.tick_params(labelsize=7.5)
    ins.text(
        0.04,
        0.80,
        f"Mean = {np.mean(ms):.2f} g/cm²\nRange = [{min(ms):.1f}, {max(ms):.1f}]",
        transform=ins.transAxes,
        fontsize=7.3,
        bbox=dict(boxstyle="round,pad=0.2", fc="white", alpha=0.90, ec="faser:existing-edge"),
    )

    ax2.plot(zs_arr, cx_arr, color="faser:red", lw=2.3, label=r"Cumulative radiation lengths [$X_0$]")
    ax2.set_ylabel(r"Cumulative Radiation Length [$X_0$]")
    ax2.set_xlabel(r"Physical FASER Longitudinal Coordinate $z_F$ [mm]")
    ax2.set_xlim(-4050, 2700)
    ax2.set_ylim(-8, 288)
    ax2.annotate(
        f"Upstream of S1 (I0–I5):\n{raytrace['rays'][0]['upstream_S1_mass_g_cm2']:.1f} g/cm² ({raytrace['rays'][0]['upstream_S1_X0']:.2f} $X_0$)",
        xy=(5.0, raytrace["rays"][0]["upstream_S1_X0"]),
        xytext=(-1300, 120),
        arrowprops=dict(arrowstyle="->", color="black", lw=1.1),
        fontsize=9.0,
        bbox=dict(boxstyle="round,pad=0.3", fc="#fffdf0", ec="faser:orange"),
    )
    ax2.annotate(
        f"S1–S3 Spectrometer (I6–I8):\n{raytrace['rays'][0]['S1_to_S3_mass_g_cm2']:.2f} g/cm² ({raytrace['rays'][0]['S1_to_S3_X0']:.3f} $X_0$)\n(< 0.16% of upstream mass!)",
        xy=(1237.4, raytrace["rays"][0]["upstream_S1_X0"] + 0.1),
        xytext=(550, 95),
        arrowprops=dict(arrowstyle="->", color="faser:green", lw=1.1),
        fontsize=8.8,
        bbox=dict(boxstyle="round,pad=0.3", fc="#f0fdf4", ec="faser:green"),
    )

    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out_dir / f"fig01_fasernu04_material_budget_raytrace.{ext}", dpi=300, bbox_inches="tight")
    pdf.savefig(fig, bbox_inches="tight")
    plt.close(fig)
    return {"clean_intervals_axis": clean_ivs}


def make_fig02(analytical: dict[str, Any], out_dir: Path, pdf: PdfPages) -> dict[str, Any]:
    """Fig 02: Analytical PDG/GMS Delta E(E) and Delta E(E)/E across 10 GeV - 3 TeV."""
    fms = apply_faser_plot_style(multi_panel=True)
    rows = analytical["energies"]
    E = np.array([r["E_GeV"] for r in rows])
    ion_mpv = np.array([r["upstream_S1"]["pure_ion_mpv_GeV"] for r in rows])
    full_mpv = np.array([r["upstream_S1"]["full_mpv_GeV"] for r in rows])
    full_med = np.array([r["upstream_S1"]["full_median_GeV"] for r in rows])
    full_mean = np.array([r["upstream_S1"]["full_mean_GeV"] for r in rows])
    full_q16 = np.array([r["upstream_S1"]["full_q16_GeV"] for r in rows])
    full_q84 = np.array([r["upstream_S1"]["full_q84_GeV"] for r in rows])
    ana_ion = np.array([r["upstream_S1"]["pure_ion_mean_GeV"] for r in rows])
    ana_pair = np.array([r["upstream_S1"]["analytical_pair_mean_GeV"] for r in rows])
    ana_brems = np.array([r["upstream_S1"]["analytical_brems_mean_GeV"] for r in rows])
    ana_nucl = np.array([r["upstream_S1"]["analytical_nucl_mean_GeV"] for r in rows])

    fig, axes = plt.subplots(1, 3, figsize=(16.4, 5.5))

    # Panel A: Absolute Delta E(E) [GeV]
    ax = axes[0]
    ax.fill_between(E, full_q16, full_q84, color="faser:sky", alpha=0.28, label="Full Transport [Q16, Q84]")
    ax.plot(E, full_mean, color="faser:red", lw=2.3, label=r"Total Mean $\langle\Delta E\rangle$")
    ax.plot(E, full_med, color="faser:blue", lw=2.3, label="Full Transport Median")
    ax.plot(E, full_mpv, color="faser:tango-blue", lw=1.7, ls="--", label="Full Transport MPV")
    ax.plot(E, ion_mpv, color="faser:green", lw=1.8, ls=":", label="Pure-Ionization Landau MPV")
    ax.plot(E, ana_ion, color="faser:green", lw=1.2, ls="-.", alpha=0.8, label=r"Ionization Mean $a(E)X$")
    ax.plot(E, ana_pair, color="faser:orange", lw=1.3, ls="--", label=r"Direct $e^+e^-$ Pair Mean")
    ax.plot(E, ana_brems, color="faser:purple", lw=1.3, ls="--", label="Bremsstrahlung Mean")
    ax.plot(E, ana_nucl, color="faser:gray", lw=1.2, ls=":", label="Photonuclear Mean")
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(10, 3000)
    ax.set_ylim(0.05, 220)
    ax.set_xlabel(r"Production Muon Energy $E_{\mathrm{prod}}$ [GeV]")
    ax.set_ylabel(r"Upstream S1 Energy Loss $\Delta E$ [GeV]")
    ax.set_title("(A) Absolute Upstream S1 Energy Loss [ANALYTICAL REF]", fontsize=10.4)
    ax.legend(loc="upper left", fontsize=7.6, frameon=True, framealpha=0.92)
    fms.draw_faser_label(ax=ax, status="Simulation Internal", loc="lower right", fontsize=10.5)

    # Panel B: Relative bias -Delta E / E [%]
    ax = axes[1]
    ax.fill_between(E, -100.0 * full_q84 / E, -100.0 * full_q16 / E, color="faser:sky", alpha=0.28, label="IQR [Q16, Q84]")
    ax.plot(E, -100.0 * full_mean / E, color="faser:red", lw=2.3, label=r"Total Mean $-\langle\Delta E\rangle/E$")
    ax.plot(E, -100.0 * full_med / E, color="faser:blue", lw=2.3, label=r"Full Median $-\Delta E_{\mathrm{med}}/E$")
    ax.plot(E, -100.0 * full_mpv / E, color="faser:tango-blue", lw=1.7, ls="--", label=r"Full MPV $-\Delta E_{\mathrm{MPV}}/E$")
    ax.plot(E, -100.0 * ion_mpv / E, color="faser:green", lw=1.8, ls=":", label="Pure-Ionization MPV")
    ax.axhline(0.0, color="black", lw=0.9)
    ax.set_xscale("log")
    ax.set_xlim(10, 3000)
    ax.set_ylim(-38, 2.5)
    ax.set_xlabel(r"Production Muon Energy $E_{\mathrm{prod}}$ [GeV]")
    ax.set_ylabel(r"Induced Fractional Bias $-\Delta E / E$ [%]")
    ax.set_title(r"(B) Fractional Bias vs $E_{\mathrm{prod}}$ (Ionization $\to$ Radiative)", fontsize=10.4)
    ax.legend(loc="lower right", fontsize=8.0, frameon=True, framealpha=0.92)

    # Panel C: Stacked interval breakdown at 5 benchmark energies
    ax = axes[2]
    sel_E = [15.0, 60.0, 150.0, 400.0, 1000.0]
    row_by_e = {float(r["E_GeV"]): r for r in rows}
    x_pos = np.arange(len(sel_E))
    c_i0 = np.array([row_by_e[e]["by_interval"]["I0"]["full_mean_GeV"] for e in sel_E])
    c_fnu = np.array(
        [
            row_by_e[e]["by_interval"]["I1"]["full_mean_GeV"]
            + row_by_e[e]["by_interval"]["I2"]["full_mean_GeV"]
            + row_by_e[e]["by_interval"]["I3"]["full_mean_GeV"]
            for e in sel_E
        ]
    )
    c_pb = np.array([row_by_e[e]["by_interval"]["I4"]["full_mean_GeV"] for e in sel_E])
    c_s13 = np.array([row_by_e[e]["S1_to_S3"]["full_mean_GeV"] for e in sel_E])

    ax.bar(x_pos, c_i0, label="I0: Concrete (198.5 g/cm²)", color="faser:gray", edgecolor="black", lw=0.5)
    ax.bar(x_pos, c_fnu, bottom=c_i0, label="I1–I3: VetoNu + FASERnu W (~1642 g/cm²)", color="faser:red", edgecolor="black", lw=0.5)
    ax.bar(x_pos, c_pb, bottom=c_i0 + c_fnu, label="I4: Veto 100 mm Pb (122.8 g/cm²)", color="faser:purple", edgecolor="black", lw=0.5)
    ax.bar(x_pos, c_s13, bottom=c_i0 + c_fnu + c_pb, label="I6–I8: S1–S3 Si+CFRP (<0.01 GeV)", color="faser:green", edgecolor="black", lw=0.5)
    ax.set_xticks(x_pos)
    ax.set_xticklabels([f"{int(e)} GeV" for e in sel_E])
    ax.set_ylim(0, float(np.max(c_i0 + c_fnu + c_pb + c_s13)) * 1.16)
    ax.set_ylabel(r"Mean Energy Loss $\langle\Delta E\rangle$ [GeV]")
    ax.set_title("(C) Subsystem Decomposition (200k rays/E)", fontsize=10.4)
    ax.legend(loc="upper left", fontsize=7.8, frameon=True, framealpha=0.92)
    for i, tot in enumerate(c_i0 + c_fnu + c_pb + c_s13):
        ax.text(i, tot + 0.5, f"{tot:.1f} GeV", ha="center", va="bottom", fontsize=8.2, fontweight="bold")

    fig.suptitle(
        "[ANALYTICAL REFERENCE] PDG/NIST Bethe-Bloch + Sternheimer + Groom–Mokhov–Striganov (2001) Slab Transport on FASERNU-04",
        fontsize=11.5,
        y=1.01,
    )
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out_dir / f"fig02_analytical_eloss_mean_median_mpv.{ext}", dpi=300, bbox_inches="tight")
    pdf.savefig(fig, bbox_inches="tight")
    plt.close(fig)
    return {
        "benchmark_energies_GeV": sel_E,
        "upstream_S1_median_GeV": [float(row_by_e[e]["upstream_S1"]["full_median_GeV"]) for e in sel_E],
        "upstream_S1_mean_GeV": [float(row_by_e[e]["upstream_S1"]["full_mean_GeV"]) for e in sel_E],
    }


def make_fig03(analytical: dict[str, Any], s11_b1: dict[str, Any], out_dir: Path, pdf: PdfPages) -> dict[str, Any]:
    """Fig 03: Observed 100116/100117/100044 bias vs Step 2 analytical curves + 9-layer depth invariance."""
    fms = apply_faser_plot_style(multi_panel=True)
    rows = analytical["energies"]
    E = np.array([r["E_GeV"] for r in rows])
    rel_med = -100.0 * np.array([r["upstream_S1"]["full_median_GeV"] for r in rows]) / E
    rel_mpv = -100.0 * np.array([r["upstream_S1"]["pure_ion_mpv_GeV"] for r in rows]) / E
    rel_mean = -100.0 * np.array([r["upstream_S1"]["full_mean_GeV"] for r in rows]) / E
    rel_q16 = -100.0 * np.array([r["upstream_S1"]["full_q84_GeV"] for r in rows]) / E
    rel_q84 = -100.0 * np.array([r["upstream_S1"]["full_q16_GeV"] for r in rows]) / E

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0, 5.9), gridspec_kw={"width_ratios": [1.35, 1.0]})

    ax1.fill_between(E, rel_q16, rel_q84, color="faser:sky", alpha=0.28, label="Analytical [Q16, Q84] [ANALYTICAL REF]")
    ax1.plot(E, rel_med, color="faser:blue", lw=2.3, label=r"Analytical Full Median $-\Delta E_{\mathrm{med}}/E$")
    ax1.plot(E, rel_mean, color="faser:red", lw=1.8, ls="--", label=r"Analytical Total Mean $-\langle\Delta E\rangle/E$")
    ax1.plot(E, rel_mpv, color="faser:green", lw=1.7, ls=":", label="Analytical Pure-Ion MPV")
    ax1.axhline(0.0, color="black", lw=0.9)

    styles = {
        "100116": ("o", "faser:purple", r"100116 $\mu^+$ 2D (50k, R7 vs $p_{\mathrm{prod}}$)"),
        "100117": ("s", "faser:tango-blue", r"100117 $\mu^-$ 2D (50k, R7 vs $p_{\mathrm{prod}}$)"),
        "100044": ("^", "faser:green", r"100044 $\mu^+$ 5 mrad (50k, R7 vs $p_{\mathrm{prod}}$)"),
    }
    depth_stats = {}
    if s11_b1.get("available"):
        for ds, (mk, col, lbl) in styles.items():
            d = s11_b1["by_dataset"].get(ds)
            if not d:
                continue
            bins = d["p_bins"]
            xs = np.array([b["p_center_GeV"] for b in bins])
            ys = np.array([100.0 * b["vs_p_prod"]["median"] for b in bins])
            elo = np.array([100.0 * b["vs_p_prod"]["median_ci95_lo"] for b in bins])
            ehi = np.array([100.0 * b["vs_p_prod"]["median_ci95_hi"] for b in bins])
            ax1.errorbar(xs, ys, yerr=[elo, ehi], fmt=mk, color=col, ms=5.5, capsize=2.5, lw=1.3, label=lbl)
            if ds == "100116":
                yd = np.array([100.0 * b["vs_p_disc_st1"]["median"] for b in bins])
                ax1.plot(xs, yd, marker="D", ms=4.8, ls="-.", lw=1.4, color="faser:orange", label=r"100116 R7 vs $p_{\mathrm{disc,S1}}$ (Step 4a)")

        # Panel B: 9-layer depth invariance
        layers = [f"S{st}L{la}" for st in (1, 2, 3) for la in (0, 1, 2)]
        x_l = np.arange(len(layers))
        for ds, (mk, col, lbl_base) in styles.items():
            d = s11_b1["by_dataset"].get(ds)
            if not d or not d["layers_9_depth_invariance"]:
                continue
            lmap = d["layers_9_depth_invariance"]
            ys = [100.0 * lmap[k]["median"] if k in lmap else float("nan") for k in layers]
            elo = [100.0 * lmap[k]["median_ci95_lo"] if k in lmap else 0.0 for k in layers]
            ehi = [100.0 * lmap[k]["median_ci95_hi"] if k in lmap else 0.0 for k in layers]
            ax2.errorbar(x_l, ys, yerr=[elo, ehi], fmt=mk + "-", color=col, ms=5.5, capsize=2.5, lw=1.6, label=ds)
            if math.isfinite(ys[0]) and math.isfinite(ys[-1]):
                depth_stats[ds] = {
                    "S1L0_median_pct": ys[0],
                    "S3L2_median_pct": ys[-1],
                    "drift_S3L2_minus_S1L0_pct": ys[-1] - ys[0],
                }
        ax2.set_xticks(x_l)
        ax2.set_xticklabels(layers, rotation=30)
        ax2.set_ylabel(r"Smoothed Median $(p_{\mathrm{smt}} - p_{\mathrm{prod}}) / p_{\mathrm{prod}}$ [%]")
        ax2.set_xlabel(r"Spectrometer Layer (Station 1 $\to$ Station 3)")
        ax2.set_title("(B) 9-Layer Depth-Invariance Test (R7, f00 10k Slices)", fontsize=10.5)
        ax2.legend(loc="center right", fontsize=8.8, frameon=True, framealpha=0.92)
        if depth_stats:
            lines = [f"{k}: Δ(S3L2−S1L0) = {v['drift_S3L2_minus_S1L0_pct']:+.3f}%" for k, v in depth_stats.items()]
            ax2.text(
                0.03,
                0.44,
                "\n".join(lines),
                transform=ax2.transAxes,
                fontsize=8.4,
                bbox=dict(boxstyle="round,pad=0.3", fc="#f0fdf4", ec="faser:green"),
            )
    else:
        ax1.text(0.5, 0.5, "Awaiting S11-B1 tuples", transform=ax1.transAxes, ha="center")
        ax2.text(0.5, 0.5, "Awaiting S11-B1 wafer18 states", transform=ax2.transAxes, ha="center")

    ax1.set_xscale("log")
    ax1.set_xlim(10, 3000)
    ax1.set_ylim(-35, 3.5)
    ax1.set_xlabel(r"Production Truth Momentum $p_{\mathrm{prod}}$ [GeV] ($z_F = -3990$ mm)")
    ax1.set_ylabel("Median Fractional Momentum Residual [%]")
    ax1.set_title("(A) Observed MC24 Muon Bias (R7 Good95)", loc="right", fontsize=10.2)
    ax1.legend(loc="lower right", fontsize=7.8, frameon=True, framealpha=0.92)
    fms.draw_faser_label(ax=ax1, status="Simulation Internal", loc="outside", fontsize=11.0)

    fig.suptitle(
        "Step 3: Observed 100116 / 100117 / 100044 Bias vs Analytical Upstream Energy Loss & S1–S3 Depth Invariance",
        fontsize=11.2,
        y=1.05,
    )
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(out_dir / f"fig03_observed_bias_vs_analytical_and_depth.{ext}", dpi=300, bbox_inches="tight")
    pdf.savefig(fig, bbox_inches="tight")
    plt.close(fig)

    p_bins_out: dict[str, Any] = {}
    layers_out: dict[str, Any] = {}
    if s11_b1.get("available"):
        for ds in ("100116", "100117", "100044"):
            d = s11_b1["by_dataset"].get(ds)
            if not d:
                continue
            p_bins_out[ds] = [
                {
                    "p_min_GeV": b["p_min_GeV"],
                    "p_max_GeV": b["p_max_GeV"],
                    "p_center_GeV": b["p_center_GeV"],
                    "n_tracks": b["n_tracks"],
                    "vs_p_prod_median_pct": 100.0 * b["vs_p_prod"]["median"],
                    "vs_p_prod_ci95_lo_pct": 100.0 * b["vs_p_prod"]["median_ci95_lo"],
                    "vs_p_prod_ci95_hi_pct": 100.0 * b["vs_p_prod"]["median_ci95_hi"],
                    "vs_p_disc_st1_median_pct": 100.0 * b["vs_p_disc_st1"]["median"],
                    "vs_p_disc_st1_ci95_lo_pct": 100.0 * b["vs_p_disc_st1"]["median_ci95_lo"],
                    "vs_p_disc_st1_ci95_hi_pct": 100.0 * b["vs_p_disc_st1"]["median_ci95_hi"],
                }
                for b in d["p_bins"]
            ]
            layers_out[ds] = {
                lay: {
                    "entries": st["finite_entries"],
                    "median_pct": 100.0 * st["median"],
                    "ci95_lo_pct": 100.0 * st["median_ci95_lo"],
                    "ci95_hi_pct": 100.0 * st["median_ci95_hi"],
                }
                for lay, st in d.get("layers_9_depth_invariance", {}).items()
            }

    return {
        "panel_a_analytical_curves": {
            "E_GeV": [float(x) for x in E],
            "rel_med_pct": [float(x) for x in rel_med],
            "rel_mean_pct": [float(x) for x in rel_mean],
            "rel_mpv_pct": [float(x) for x in rel_mpv],
            "rel_q16_pct": [float(x) for x in rel_q16],
            "rel_q84_pct": [float(x) for x in rel_q84],
        },
        "panel_a_p_bins": p_bins_out,
        "panel_b_layers_9_depth_invariance": layers_out,
        "depth_invariance": depth_stats,
    }


def make_fig04(
    analytical: dict[str, Any],
    s11_b4: dict[str, Any],
    s11_b1: dict[str, Any],
    out_dir: Path,
    pdf: PdfPages,
) -> dict[str, Any]:
    """Fig 04: Step 4b S11-B4 G4 vs analytical distributions, exact p_G4_S1 closure, and ACTS 2x2 ablation."""
    fms = apply_faser_plot_style(multi_panel=True)
    ana_by_e = {float(r["E_GeV"]): r for r in analytical["energies"]}
    fig = plt.figure(figsize=(17.6, 10.6))
    gs_outer = fig.add_gridspec(2, 1, height_ratios=[1.0, 1.25], hspace=0.42, top=0.88)
    gs_row0 = gs_outer[0].subgridspec(1, 6, wspace=0.34)
    gs_row1 = gs_outer[1].subgridspec(1, 2, width_ratios=[1.48, 1.0], wspace=0.42)

    sel_energies = [15, 30, 60, 150, 400, 1000]
    for idx, e_int in enumerate(sel_energies):
        ax = fig.add_subplot(gs_row0[0, idx])
        e_key = str(e_int)
        if s11_b4.get("available") and e_key in s11_b4["by_energy"]:
            row = s11_b4["by_energy"][e_key]
            h_g4 = row["g4_dE_hist"]
            h_ana = ana_by_e[float(e_int)]["upstream_S1_hist"]
            edges = np.linspace(h_g4["xmin_GeV"], h_g4["xmax_GeV"], h_g4["nbins"] + 1)
            centers = 0.5 * (edges[:-1] + edges[1:])
            bw = edges[1] - edges[0]
            c_g4 = np.array(h_g4["counts"], dtype=np.float64)
            c_ana = np.array(h_ana["counts"], dtype=np.float64)
            if c_g4.sum() > 0:
                c_g4 /= c_g4.sum() * bw
            if c_ana.sum() > 0:
                c_ana /= c_ana.sum() * bw
            ax.step(centers, c_g4, where="mid", color="faser:blue", lw=1.5, label="G4 (S11-B4)")
            ax.plot(centers, c_ana, color="faser:red", lw=1.6, ls="--", label="PDG/GMS")
            ax.set_title(
                f"{e_int} GeV\nG4={row['g4_dE_upstream_S1_GeV']['median']:.2f}, Ana={row['ana_dE_upstream_S1_median_GeV']:.2f}\n(Δ={100*row['ana_vs_g4_rel_diff']:+.1f}%)",
                fontsize=8.4,
            )
            ax.set_xlabel(r"$\Delta E$ [GeV]", fontsize=8.4)
            if idx == 0:
                ax.set_ylabel(r"PDF [GeV$^{-1}$]", fontsize=8.8)
                ax.legend(fontsize=7.3, loc="upper right", frameon=True)
            ax.tick_params(labelsize=7.8)

    # Bottom-left: Exact S11-B4 Closure (p_prod vs p_disc vs exact p_G4_S1)
    ax_cl = fig.add_subplot(gs_row1[0, 0])
    E_grid = np.array([r["E_GeV"] for r in analytical["energies"]])
    rel_med = -100.0 * np.array([r["upstream_S1"]["full_median_GeV"] for r in analytical["energies"]]) / E_grid
    ax_cl.plot(E_grid, rel_med, color="faser:blue", lw=2.1, ls="--", label=r"Step 2 Analytical $-\Delta E_{\mathrm{med}}/E$ [ANALYTICAL REF]")
    ax_cl.axhspan(-0.15, 0.15, color="faser:onesigma", alpha=0.45, label=r"$\pm 0.15\%$ Zero-Bias Closure Target")
    ax_cl.axhline(0.0, color="faser:green", lw=1.0)

    if s11_b4.get("available"):
        es = sorted(float(k) for k in s11_b4["by_energy"].keys())
        e_arr = np.array(es)
        y_prod = np.array([100.0 * s11_b4["by_energy"][str(int(e))]["R7_res_vs_p_prod"]["median"] for e in es])
        e_prod_lo = np.array([100.0 * s11_b4["by_energy"][str(int(e))]["R7_res_vs_p_prod"]["median_ci95_lo"] for e in es])
        e_prod_hi = np.array([100.0 * s11_b4["by_energy"][str(int(e))]["R7_res_vs_p_prod"]["median_ci95_hi"] for e in es])

        y_disc = np.array([100.0 * s11_b4["by_energy"][str(int(e))]["R7_res_vs_p_disc_st1"]["median"] for e in es])
        e_disc_lo = np.array([100.0 * s11_b4["by_energy"][str(int(e))]["R7_res_vs_p_disc_st1"]["median_ci95_lo"] for e in es])
        e_disc_hi = np.array([100.0 * s11_b4["by_energy"][str(int(e))]["R7_res_vs_p_disc_st1"]["median_ci95_hi"] for e in es])

        y_s1 = np.array([100.0 * s11_b4["by_energy"][str(int(e))]["R7_res_vs_p_G4_S1"]["median"] for e in es])
        e_s1_lo = np.array([100.0 * s11_b4["by_energy"][str(int(e))]["R7_res_vs_p_G4_S1"]["median_ci95_lo"] for e in es])
        e_s1_hi = np.array([100.0 * s11_b4["by_energy"][str(int(e))]["R7_res_vs_p_G4_S1"]["median_ci95_hi"] for e in es])

        ax_cl.errorbar(e_arr, y_prod, yerr=[e_prod_lo, e_prod_hi], fmt="o-", color="faser:red", ms=6, capsize=3, lw=1.7, label=r"R7 vs $p_{\mathrm{prod}}$ ($z_F=-3990$ mm)")
        ax_cl.errorbar(e_arr, y_disc, yerr=[e_disc_lo, e_disc_hi], fmt="s-", color="faser:orange", ms=5.5, capsize=3, lw=1.6, label=r"R7 vs $p_{\mathrm{disc,S1}}$ (TruthEvent cont. vtx)")
        ax_cl.errorbar(e_arr, y_s1, yerr=[e_s1_lo, e_s1_hi], fmt="D-", color="faser:green", ms=6.5, capsize=3, lw=1.9, label=r"R7 vs Exact Local $p_{\mathrm{G4}}(\mathrm{S1})$ [CLOSURE]")
        for e, ys in zip(es, y_s1):
            off_xy = (-28, 12) if int(round(e)) == 1000 else (0, 9)
            ax_cl.annotate(f"{ys:+.2f}%", (e, ys), textcoords="offset points", xytext=off_xy, ha="center", fontsize=8.2, color="faser:green", fontweight="bold")

    ax_cl.set_xscale("log")
    ax_cl.set_xlim(11, 1450)
    ax_cl.set_ylim(-26, 7.2)
    ax_cl.set_xlabel(r"Beam Production Energy $E_0$ [GeV] (S11-B4: 6,000 $\mu^\pm$, $r \leq 100$ mm)")
    ax_cl.set_ylabel(r"Median Fractional Residual $(p_{\mathrm{reco}} - p_{\mathrm{ref}}) / p_{\mathrm{ref}}$ [%]")
    ax_cl.set_title(r"(B) S11-B4 Exact Local-Truth Closure: Upstream Energy Loss = 100% of Bias", fontsize=10.5)
    ax_cl.legend(loc="lower right", fontsize=8.3, frameon=True, framealpha=0.92)
    fms.draw_faser_label(ax=ax_cl, status="Simulation Internal", loc="upper left", fontsize=10.5)

    # Bottom-right: ACTS CkfEnergyLoss / CkfMultipleScattering 2x2 Ablation
    ax_ab = fig.add_subplot(gs_row1[0, 1])
    ab_labels = []
    ab_vals_MeV = []
    ab_errs_MeV = []
    ab_cols = []
    if s11_b1.get("available") and s11_b1["acts_2x2_ablation"].get("available"):
        arms = s11_b1["acts_2x2_ablation"]["arms"]
        for aid, lbl, col in [
            ("R7_eloss_off", "100116 G_T4_mat\nEloss OFF − ON", "faser:blue"),
            ("R7_ms_off", "100116 G_T4_mat\nMS OFF − ON", "faser:purple"),
            ("R7_eloss_ms_off", "100116 G_T4_mat\nBoth OFF − ON", "faser:sky"),
        ]:
            if aid in arms:
                st = arms[aid]["delta_p_vs_R7_GeV"]
                ab_labels.append(lbl)
                ab_vals_MeV.append(1000.0 * st["median"])
                ab_errs_MeV.append(1000.0 * max(st["median_ci95_lo"], st["median_ci95_hi"]))
                ab_cols.append(col)
    if s11_b4.get("available"):
        for e_int in (30, 150, 400):
            ek = str(e_int)
            if ek in s11_b4["by_energy"]:
                st = s11_b4["by_energy"][ek]["R7_minus_R7_eloss_off_GeV"]
                if st.get("finite_entries", 0) > 0:
                    ab_labels.append(f"S11-B4 {e_int} GeV\nEloss ON − OFF")
                    ab_vals_MeV.append(1000.0 * st["median"])
                    ab_errs_MeV.append(1000.0 * max(st["median_ci95_lo"], st["median_ci95_hi"]))
                    ab_cols.append("faser:green")

    if ab_labels:
        xp = np.arange(len(ab_labels))
        ax_ab.barh(xp, ab_vals_MeV, xerr=ab_errs_MeV, color=ab_cols, alpha=0.88, edgecolor="black", lw=0.5, capsize=3)
        ax_ab.axvline(0.0, color="black", lw=1.0)
        ax_ab.set_yticks(xp)
        ax_ab.set_yticklabels(ab_labels, fontsize=8.4)
        ax_ab.set_xlim(-11.2, 11.8)
        ax_ab.set_xlabel(r"Median Reco Momentum Shift $\Delta p$ [MeV]")
        ax_ab.set_title("(C) ACTS 3-Station CkfEnergyLoss / MS Ablation\n(MeV-scale vs >3,000 MeV Upstream G4 Loss!)", fontsize=10.3)
        for i, (v, err) in enumerate(zip(ab_vals_MeV, ab_errs_MeV)):
            off = (err + 0.35) if v >= 0 else -(err + 0.35)
            ax_ab.text(v + off, i, f"{v:+.1f} MeV", va="center", ha="left" if v >= 0 else "right", fontsize=8.2, fontweight="bold")
    else:
        ax_ab.text(0.5, 0.5, "Awaiting G_T4_mat / S11-B4", transform=ax_ab.transAxes, ha="center")

    fig.suptitle(
        "Step 4: S11-B4 Exact Geant4 Energy-Loss Validation, Local p_G4(S1) Closure, and ACTS Material-Switch Ablation",
        fontsize=11.8,
        y=0.99,
    )
    for ext in ("png", "pdf"):
        fig.savefig(out_dir / f"fig04_step4_local_truth_g4_and_acts_ablation.{ext}", dpi=300, bbox_inches="tight")
    pdf.savefig(fig, bbox_inches="tight")
    plt.close(fig)

    panel_a_hists: dict[str, Any] = {}
    panel_b_closure: dict[str, Any] = {}
    if s11_b4.get("available"):
        for e_int in sel_energies:
            ek = str(e_int)
            if ek not in s11_b4["by_energy"]:
                continue
            row = s11_b4["by_energy"][ek]
            h_ana = ana_by_e[float(e_int)]["upstream_S1_hist"]
            panel_a_hists[ek] = {
                "E_GeV": float(e_int),
                "n_inbore_S1": row["n_inbore_S1"],
                "g4_median_GeV": row["g4_dE_upstream_S1_GeV"]["median"],
                "ana_median_GeV": row["ana_dE_upstream_S1_median_GeV"],
                "ana_vs_g4_rel_diff": row["ana_vs_g4_rel_diff"],
                "g4_dE_hist": row["g4_dE_hist"],
                "ana_dE_hist": {
                    "xmin_GeV": float(h_ana["xmin_GeV"]),
                    "xmax_GeV": float(h_ana["xmax_GeV"]),
                    "nbins": len(h_ana["counts"]),
                    "counts": [int(x) for x in h_ana["counts"]],
                    "overflow": int(h_ana.get("overflow", 0)),
                },
            }
            panel_b_closure[ek] = {
                "E_GeV": float(e_int),
                "n_good95_R7": row["n_good95_R7"],
                "n_good95_R0": row["n_good95_R0"],
                "R7_res_vs_p_prod_pct": {
                    "median": 100.0 * row["R7_res_vs_p_prod"]["median"],
                    "ci95_lo": 100.0 * row["R7_res_vs_p_prod"]["median_ci95_lo"],
                    "ci95_hi": 100.0 * row["R7_res_vs_p_prod"]["median_ci95_hi"],
                    "entries": row["R7_res_vs_p_prod"]["finite_entries"],
                },
                "R7_res_vs_p_disc_st1_pct": {
                    "median": 100.0 * row["R7_res_vs_p_disc_st1"]["median"],
                    "ci95_lo": 100.0 * row["R7_res_vs_p_disc_st1"]["median_ci95_lo"],
                    "ci95_hi": 100.0 * row["R7_res_vs_p_disc_st1"]["median_ci95_hi"],
                    "entries": row["R7_res_vs_p_disc_st1"]["finite_entries"],
                },
                "R7_res_vs_p_G4_S1_pct": {
                    "median": 100.0 * row["R7_res_vs_p_G4_S1"]["median"],
                    "ci95_lo": 100.0 * row["R7_res_vs_p_G4_S1"]["median_ci95_lo"],
                    "ci95_hi": 100.0 * row["R7_res_vs_p_G4_S1"]["median_ci95_hi"],
                    "entries": row["R7_res_vs_p_G4_S1"]["finite_entries"],
                },
            }

    panel_c_ablation = [
        {
            "label": lbl.replace("\n", " "),
            "median_shift_MeV": float(v),
            "ci95_halfwidth_MeV": float(err),
        }
        for lbl, v, err in zip(ab_labels, ab_vals_MeV, ab_errs_MeV)
    ]

    return {
        "panel_a_hists": panel_a_hists,
        "panel_b_closure": panel_b_closure,
        "panel_b_analytical_ref": {
            "E_GeV": [float(x) for x in E_grid],
            "rel_med_pct": [float(x) for x in rel_med],
        },
        "panel_c_acts_ablation": panel_c_ablation,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 11 Task 4 Muon Energy Loss Analysis")
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--tuples-dir", type=Path, default=SHARED_TUPLES_DIR)
    parser.add_argument("--mode", choices=["step2", "full"], default="full")
    parser.add_argument(
        "--from-summary",
        action="store_true",
        help="Re-render all 4 figures & report PDF directly from frozen summary.json (0 numerical drift, <3s).",
    )
    args = parser.parse_args()

    out_dir = args.results_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    raytrace = json.loads((out_dir / "g4_material_raytrace.json").read_text())
    analytical = json.loads((out_dir / "analytical_eloss_transport.json").read_text())
    analytical_ap = json.loads((out_dir / "analytical_eloss_transport_aperture_mean.json").read_text())
    clean_ivs = rebucket_axis_intervals(raytrace)

    if args.from_summary:
        frozen = json.loads((out_dir / "summary.json").read_text())
        s11_b1 = frozen.get("step3_and_4a_s11_b1_muon_mc", {"available": False})
        s11_b4 = frozen.get("step4b_s11_b4_closure", {"available": False})
    else:
        s11_b1 = load_s11_b1_muon_data(args.tuples_dir) if args.mode == "full" else {"available": False}
        s11_b4 = load_s11_b4_data(out_dir / "s11_b4_shards", analytical) if args.mode == "full" else {"available": False}

    report_pdf_path = out_dir / "task04_muon_eloss_report.pdf"
    bin_counts: dict[str, Any] = {}
    with PdfPages(report_pdf_path) as pdf:
        bin_counts["fig01"] = make_fig01(raytrace, clean_ivs, out_dir, pdf)
        bin_counts["fig02"] = make_fig02(analytical, out_dir, pdf)
        if args.mode == "full":
            bin_counts["fig03"] = make_fig03(analytical, s11_b1, out_dir, pdf)
            bin_counts["fig04"] = make_fig04(analytical, s11_b4, s11_b1, out_dir, pdf)

    parity_path = out_dir / "parity_20evt_check.json"
    parity_info = json.loads(parity_path.read_text()) if parity_path.is_file() else None

    summary = {
        "task": "Stage 11 Task 4 — Muon Energy Loss & MC Truth Reference Bias",
        "mode": args.mode,
        "frame": "Physical FASER frame F (x_F, y_F, z_F) [mm], momentum [GeV]",
        "step1_truth_audit": step1_truth_audit(),
        "step2_material_and_transport": {
            "g4_raytrace_aperture_summary": raytrace["aperture_summary"],
            "clean_axis_intervals": clean_ivs,
            "analytical_tag": analytical["tag"],
            "n_rays_per_energy": analytical["n_rays_per_energy"],
            "axis_vs_aperture_mean_100GeV_GeV": {
                "axis_median": next(r["upstream_S1"]["full_median_GeV"] for r in analytical["energies"] if r["E_GeV"] == 100.0),
                "aperture_mean_median": next(r["upstream_S1"]["full_median_GeV"] for r in analytical_ap["energies"] if r["E_GeV"] == 100.0),
            },
            "gms_stopping_power_check": analytical["gms_stopping_power_check"],
        },
        "step3_and_4a_s11_b1_muon_mc": s11_b1,
        "step4b_s11_b4_closure": s11_b4,
        "parity_20evt_check": parity_info,
        "artifacts": {
            "report_pdf": str(report_pdf_path),
            "figures": [
                str(out_dir / "fig01_fasernu04_material_budget_raytrace.png"),
                str(out_dir / "fig02_analytical_eloss_mean_median_mpv.png"),
                str(out_dir / "fig03_observed_bias_vs_analytical_and_depth.png"),
                str(out_dir / "fig04_step4_local_truth_g4_and_acts_ablation.png"),
            ],
        },
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (out_dir / "bin_counts.json").write_text(json.dumps(bin_counts, indent=2) + "\n")
    print(f"[task4_muon_eloss] Wrote {out_dir / 'summary.json'} and {report_pdf_path} (mode={args.mode})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
