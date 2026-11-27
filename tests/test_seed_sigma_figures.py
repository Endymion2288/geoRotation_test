#!/usr/bin/env python3
"""Unit tests for Stage 09 Phase 2 seed residual & non-Gaussianity plotting suite."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.seed_sigma_figures import (
    _gmm2_pdf,
    _norm_pdf,
    _phase3_scope_line,
    _student_t_pdf,
    generate_stage09_seed_figures,
)


def _make_stratum(sigma: float = 1.2e-4, df: float = 2.6, xmin: float = -0.01, xmax: float = 0.01, nbins: int = 400) -> dict:
    edges = np.linspace(xmin, xmax, nbins + 1)
    cen = 0.5 * (edges[:-1] + edges[1:])
    dx = (xmax - xmin) / nbins
    pdf = _student_t_pdf(cen, df=df, loc=0.0, scale=sigma)
    counts = np.round(pdf * dx * 50000).astype(int)
    zt = np.linspace(-4.5, 4.5, 37)
    ze = zt * (1.0 + 0.08 * (zt ** 2))
    return {
        "n": int(counts.sum()),
        "n_nonfinite": 0,
        "median": 2.0e-6,
        "mean": 1.0e-6,
        "mad_sigma": sigma * 1.05,
        "iqr68": sigma * 1.15,
        "iqr68_err": sigma * 0.02,
        "rms_raw": sigma * 3.5,
        "rms_trim10": sigma * 2.1,
        "rms_trim50": sigma * 2.5,
        "q68": sigma * 1.15,
        "q90": sigma * 2.2,
        "q95": sigma * 3.1,
        "q99": sigma * 6.5,
        "q995": sigma * 9.0,
        "r_3sigma": 12.5,
        "r_5sigma": 850.0,
        "skewness_raw": 0.01,
        "skewness_trim10": 0.01,
        "skewness_q995": 0.01,
        "excess_kurtosis_raw": 25.0,
        "excess_kurtosis_trim10": 14.0,
        "excess_kurtosis_q995": 11.5,
        "normality_tests": {"n_tested": 50000, "anderson_darling_stat": 420.0, "ks_core_stat": 0.09, "ks_core_p": 0.0},
        "fits": {
            "n_fitted": int(counts.sum()),
            "fit_window_abs": xmax,
            "gaussian_core": {"mu": 0.0, "sigma": sigma * 0.85, "n_in_core": int(counts.sum() * 0.80)},
            "gaussian_full": {"mu": 0.0, "sigma": sigma * 2.1, "logL": -1000.0, "aic": 2004.0, "bic": 2020.0},
            "student_t": {"df": df, "loc": 0.0, "scale": sigma, "logL": -400.0, "aic": 806.0, "bic": 830.0, "delta_bic_vs_gauss": -1190.0},
            "gmm2": {"w": 0.72, "mu1": 0.0, "sigma1": sigma * 0.8, "mu2": 0.0, "sigma2": sigma * 3.8, "logL": -430.0, "aic": 870.0, "bic": 910.0, "delta_bic_vs_gauss": -1110.0},
        },
        "qq": {"z_theo": zt.tolist(), "z_emp_iqr": ze.tolist(), "z_emp_core": (ze * 1.15).tolist()},
        "hist": {"xmin": xmin, "xmax": xmax, "nbins": nbins, "underflow": 15, "overflow": 12, "counts": counts.tolist()},
    }


def _make_synthetic_stage09_summary() -> dict:
    groups = ["210010", "100047+100048", "100116+100117", "110038", "110033+110051", "100130"]
    slices = ["pure_3st", "high_purity_3st", "impure_3st", "2st", "all_matched"]
    params = {
        "dphi": {"unit": "rad", "plot_unit": "mrad", "scale_to_plot": 1e3, "ckf_sigma_current": 3.3e-2, "ckf_inflation": 100, "hist_min": -0.01, "hist_max": 0.01, "hist_nbins": 400},
        "dtheta": {"unit": "rad", "plot_unit": "mrad", "scale_to_plot": 1e3, "ckf_sigma_current": 2.9e-4, "ckf_inflation": 100, "hist_min": -0.01, "hist_max": 0.01, "hist_nbins": 400},
        "dloc0": {"unit": "mm", "plot_unit": "mm", "scale_to_plot": 1.0, "ckf_sigma_current": 1.9e-2, "ckf_inflation": 100, "hist_min": -1.0, "hist_max": 1.0, "hist_nbins": 400},
        "dloc1": {"unit": "mm", "plot_unit": "mm", "scale_to_plot": 1.0, "ckf_sigma_current": 9.0e-1, "ckf_inflation": 100, "hist_min": -10.0, "hist_max": 10.0, "hist_nbins": 400},
        "dqop": {"unit": "GeV^-1", "plot_unit": "GeV^-1", "scale_to_plot": 1.0, "ckf_sigma_current": 1.0e-4, "ckf_inflation": 1000, "hist_min": -0.05, "hist_max": 0.05, "hist_nbins": 400},
    }
    p_mids = [14.0, 34.0, 72.0, 145.0, 320.0, 710.0, 1400.0, 2600.0]
    p_labels = ["<20", "20-50", "50-100", "100-200", "200-500", "500-1000", "1000-2000", ">2000"]

    strata = {}
    mom_dep = {}
    cb_vs_p = {}
    reg_split = {}
    for g in groups:
        strata[g] = {}
        for sl in slices:
            mult = 1.0 if sl == "pure_3st" else (2.5 if sl == "2st" else 1.5)
            strata[g][sl] = {
                "dphi": _make_stratum(7e-5 * mult, df=2.4 if "1100" in g else 3.0),
                "dtheta": _make_stratum(2.8e-4 * mult, df=4.2),
                "dloc0": _make_stratum(2.2e-2 * mult, df=3.5, xmin=-1.0, xmax=1.0),
                "dloc1": _make_stratum(7.5e-1 * mult, df=5.0, xmin=-10.0, xmax=10.0),
                "dqop": _make_stratum(1.5e-4 * mult, df=2.8, xmin=-0.05, xmax=0.05),
            }
        mom_dep[g] = {"pure_3st": {}}
        for pk, a_v, b_v in [("dphi", 3.2e-5, 6.0e-3), ("dtheta", 2.7e-4, 5.0e-3)]:
            bins = []
            for idx, (pm, lbl) in enumerate(zip(p_mids, p_labels)):
                sig = float(np.hypot(a_v, b_v / pm))
                bins.append({"bin_idx": idx, "label": lbl, "n": 5000, "p_median": pm, "iqr68": sig, "iqr68_err": sig * 0.03})
            mom_dep[g]["pure_3st"][pk] = {"bins": bins, "quadrature_fit": {"a": a_v, "a_err": 1e-6, "b_gev": b_v, "b_gev_err": 1e-4}}

        cb_vs_p[g] = {
            "pure_3st": {
                "dphi": {
                    "pos_bins": [{"bin_idx": i, "label": l, "n": 2500, "p_median": pm, "median": +9.0e-3 / pm, "median_err": 2e-6} for i, (pm, l) in enumerate(zip(p_mids, p_labels))],
                    "neg_bins": [{"bin_idx": i, "label": l, "n": 2500, "p_median": pm, "median": -9.0e-3 / pm, "median_err": 2e-6} for i, (pm, l) in enumerate(zip(p_mids, p_labels))],
                    "linear_fit": {"c0": 0.0, "c1_gev": 9.0e-3, "c1_gev_err": 2e-4},
                }
            }
        }
        reg_split[g] = {
            "pure_3st": {
                "central": {
                    "dphi": {"p_bins": [{"p_median": pm, "n": 3000, "iqr68": float(np.hypot(3e-5, 5e-3 / pm)), "iqr68_err": 1e-6} for pm in p_mids]},
                    "dtheta": {"p_bins": [{"p_median": pm, "n": 3000, "iqr68": float(np.hypot(2.6e-4, 4e-3 / pm)), "iqr68_err": 4e-6} for pm in p_mids]},
                },
                "edge": {
                    "dphi": {"p_bins": [{"p_median": pm, "n": 1000, "iqr68": float(np.hypot(4e-5, 1.4e-2 / pm)), "iqr68_err": 2e-6} for pm in p_mids]},
                    "dtheta": {"p_bins": [{"p_median": pm, "n": 1000, "iqr68": float(np.hypot(3.1e-4, 1.3e-2 / pm)), "iqr68_err": 6e-6} for pm in p_mids]},
                },
            }
        }

    p_ana = np.array([10.0, 15.0, 20.0, 30.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 3000.0])
    cands = [3.0e-5, 5.0e-5, 1.0e-4, 1.5e-4, 2.0e-4, 2.9e-4, 5.0e-4, 3.3e-2]
    cov_tbl = []
    for bname, base, scale in [
        ("210010_pure_3st_allp", 0.96, 8e-5),
        ("210010_pure_3st_20_50GeV", 0.88, 1.2e-4),
        ("110038_pure_3st_allp", 0.85, 1.5e-4),
        ("210010_pure_3st_ge50GeV", 0.82, 1.0e-4),
        ("210010_2st_allp", 0.80, 2.0e-4),
    ]:
        for s in cands:
            f3 = min(0.999, base + (0.998 - base) * (1.0 - np.exp(-s / scale)))
            f1 = min(0.999, (base - 0.04) + (0.995 - (base - 0.04)) * (1.0 - np.exp(-s / (scale * 1.1))))
            cov_tbl.append({
                "benchmark": bname, "sigma": s, "sigma_eff": 10.0 * s, "n": 50000,
                "frac_1sigma_eff": float(f1), "frac_2sigma_eff": float(0.5 * (f1 + f3)), "frac_3sigma_eff": float(f3),
            })

    return {
        "schema_version": "stage09_seed_phase2_v1",
        "input_summary": {"n_shards": 94, "n_events_total": 580000, "n_seeds_total": 660000, "n_seeds_matched": 620000},
        "definitions": {"dataset_groups": groups, "slices": slices, "parameters": params},
        "strata": strata,
        "momentum_dependence": mom_dep,
        "charge_bias_vs_p": cb_vs_p,
        "region_split": reg_split,
        "truth_ref_closure": {
            "classA_ext_minus_st1_highp_nonbrems": {
                "dphi": _make_stratum(1.2e-5, df=5.0, xmin=-0.001, xmax=0.001),
                "dtheta": _make_stratum(1.8e-5, df=5.0, xmin=-0.001, xmax=0.001),
            },
            "classB_upstream_mcs_contrast": {
                "per_group": {
                    "210010": {"dphi_st1": _make_stratum(8e-5, df=3.0), "dphi_ext": _make_stratum(7e-4, df=2.5)},
                    "100047+100048": {"dphi_st1": _make_stratum(6e-5, df=3.0), "dphi_ext": _make_stratum(5e-4, df=2.5)},
                }
            },
        },
        "analytical_reference_69": {
            "p_grid_gev": p_ana.tolist(),
            "sigma_phi_central_rad": np.hypot(3.0e-5, 5.0e-3 / p_ana).tolist(),
            "sigma_phi_edge_rad": np.hypot(3.5e-5, 1.5e-2 / p_ana).tolist(),
            "sigma_theta_central_rad": np.hypot(2.7e-4, 5.0e-3 / p_ana).tolist(),
            "sigma_theta_edge_rad": np.hypot(2.9e-4, 1.5e-2 / p_ana).tolist(),
            "circle_bias_mev_range": [6.8, 12.0],
        },
        "ckf_sigma_recommendation_scan": {
            "upper_stability_bound_phi_rad": 1.9e-3,
            "strict_safe_phi_rad": 5.0e-4,
            "phi_coverage_table": cov_tbl,
        },
    }


class TestSeedSigmaFigures(unittest.TestCase):
    def test_analytic_pdfs_integrate_to_unity(self) -> None:
        x = np.linspace(-0.1, 0.1, 20001)
        dx = x[1] - x[0]
        self.assertAlmostEqual(float(np.sum(_norm_pdf(x, 0.0, 1e-3)) * dx), 1.0, places=4)
        self.assertAlmostEqual(float(np.sum(_student_t_pdf(x, 3.0, 0.0, 1e-3)) * dx), 1.0, places=3)
        self.assertAlmostEqual(float(np.sum(_gmm2_pdf(x, 0.7, 0.0, 5e-4, 0.0, 3e-3)) * dx), 1.0, places=4)

    def test_generate_all_4_phase2_figures(self) -> None:
        summary = _make_synthetic_stage09_summary()
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            sp = tdp / "seed_residuals_summary.json"
            out_dir = tdp / "figs"
            sp.write_text(json.dumps(summary), encoding="utf-8")

            idx = generate_stage09_seed_figures(sp, out_dir, workers=2)
            self.assertEqual(idx["page_count"], 4)
            pdf_path = out_dir / "stage09_seed_sigma_phase2_report.pdf"
            self.assertTrue(pdf_path.is_file())
            self.assertGreater(pdf_path.stat().st_size, 30_000)
            for rec in idx["figures"]:
                self.assertTrue(Path(rec["png"]).is_file())
                self.assertTrue(Path(rec["pdf"]).is_file())

            res = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True, check=False)
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    if line.startswith("Pages:"):
                        self.assertEqual(int(line.split(":")[1].strip()), 4)

    def test_generate_6_page_phase2_plus_phase3_suite(self) -> None:
        summary = _make_synthetic_stage09_summary()
        pts = [
            {"label": "pt1_core3", "sigma_phi": 3.0e-5, "sigma_theta": 2.9e-4},
            {"label": "pt2_conv5", "sigma_phi": 5.0e-5, "sigma_theta": 2.9e-4},
            {"label": "pt3_aniso10", "sigma_phi": 1.0e-4, "sigma_theta": 2.9e-4},
            {"label": "pt4_aniso15", "sigma_phi": 1.5e-4, "sigma_theta": 2.9e-4},
            {"label": "pt5_sym29", "sigma_phi": 2.9e-4, "sigma_theta": 2.9e-4},
            {"label": "pt0_ref", "sigma_phi": 3.3e-2, "sigma_theta": 2.9e-4},
            {"label": "pt6_th45", "sigma_phi": 1.5e-4, "sigma_theta": 4.5e-4},
        ]
        pr_edges = np.linspace(0.0, 2.0, 201)
        pr_cen = 0.5 * (pr_edges[:-1] + pr_edges[1:])
        pr_cnt = np.round(np.exp(-0.5 * ((pr_cen - 1.0) / 0.08) ** 2) * 5000).astype(int).tolist()
        pq_edges = np.linspace(-10.0, 10.0, 101)
        pq_cen = 0.5 * (pq_edges[:-1] + pq_edges[1:])
        pq_cnt = np.round(np.exp(-0.5 * (pq_cen / 1.05) ** 2) * 4000).astype(int).tolist()

        mc_b = {}
        for pt in pts:
            pl = pt["label"]
            mc_b[pl] = {}
            for grp in ["100047+100048", "100116+100117", "110038", "110051"]:
                n_ev = 19900 if (grp == "110038" and pl == "pt6_th45") else (19950 if grp == "110038" else (40000 if "+" in grp else 20000))
                mc_b[pl][grp] = {
                    "n_events": n_ev,
                    "fid_eff": 0.965, "fid_eff_err_lo": 0.002, "fid_eff_err_hi": 0.002,
                    "half_tail_frac": 0.012 if "100" in grp else 0.085, "half_tail_err_lo": 0.001, "half_tail_err_hi": 0.001,
                    "charge_misid_rate": 0.004, "charge_misid_err_lo": 0.0005, "charge_misid_err_hi": 0.0005,
                    "c2r_os_eff": 0.64 if grp == "110038" else 0.52, "c2r_os_err_lo": 0.004, "c2r_os_err_hi": 0.004,
                    "p_rel_iqr68": 0.075, "chi2_ndof_median": 0.94, "pull_qop_iqr68": 1.05,
                    "p_bins": [
                        {"label": l, "fid_eff": 0.91 + 0.015 * i, "fid_eff_err_lo": 0.005, "fid_eff_err_hi": 0.005}
                        for i, l in enumerate(["<20", "20-50", "50-100", "100-300", ">300"])
                    ],
                    "hist_p_ratio": {"xmin": 0.0, "xmax": 2.0, "nbins": 200, "underflow": 0, "overflow": 0, "counts": pr_cnt},
                    "hist_pull_qop": {"xmin": -10.0, "xmax": 10.0, "nbins": 100, "underflow": 0, "overflow": 0, "counts": pq_cnt},
                }

        ov_arms = ["baseline_jul8"] + [p["label"] for p in pts]
        per_ds = {}
        for ds in ["008749_diag", "10004X_diag", "combined_diag"]:
            per_ds[ds] = {"n_files": 9, "n_events_den": 200000, "arms": {}}
            for a in ov_arms:
                regs = {}
                for rk in ["global", "crater", "small_dY0", "small_dR1", "plateau", "large_dX0"]:
                    dval = -0.22 if (a == "pt0_ref" and rk == "crater") else 0.02
                    regs[rk] = {"n_den": 20000, "delta_c2r_vs_jul8": {"delta": dval, "err": 0.002}}
                eff_arr = [0.68 if (a == "pt0_ref" and 30 <= i <= 34) else 0.93 for i in range(40)]
                per_ds[ds]["arms"][a] = {
                    "regimes": regs,
                    "curves": {"abs_dY0_zoom": {"xmin": 0.0, "xmax": 20.0, "nbins": 40, "den": [1000] * 40, "eff_c2r": eff_arr}},
                }

        p3 = {
            "schema_version": "stage09_phase3_scan_v1",
            "points": pts,
            "points_phi_scan_order": ["pt1_core3", "pt2_conv5", "pt3_aniso10", "pt4_aniso15", "pt5_sym29", "pt0_ref"],
            "analytical_bounds": {"upper_stability_bound_phi_rad": 1.9e-3, "strict_safe_phi_rad": 5.0e-4},
            "mc_completeness": {"total_shards_loaded": 938, "total_shards_expected": 946},
            "mc_benchmarks": mc_b,
            "overlay_benchmark": {"n_events_den": 470667, "per_dataset": per_ds},
        }
        scope = _phase3_scope_line(p3, "pt4_aniso15")
        self.assertIn("938/946 shards", scope)
        self.assertIn("19,950/20,000", scope)
        self.assertIn("19,900", scope)
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            sp = tdp / "seed_residuals_summary.json"
            p3p = tdp / "phase3_scan_summary.json"
            out_dir = tdp / "figs_all6"
            sp.write_text(json.dumps(summary), encoding="utf-8")
            p3p.write_text(json.dumps(p3), encoding="utf-8")
            idx = generate_stage09_seed_figures(sp, out_dir, workers=2, phase3_summary_path=p3p, selected_point="pt4_aniso15")
            self.assertEqual(idx["page_count"], 6)
            self.assertEqual(idx["figures"][4]["stats"]["n_events_110038_selected"], 19950)
            self.assertEqual(idx["figures"][4]["stats"]["n_events_110038_pt6"], 19900)
            pdf_path = out_dir / "stage09_seed_sigma_report.pdf"
            self.assertTrue(pdf_path.is_file())
            res = subprocess.run(["pdfinfo", str(pdf_path)], capture_output=True, text=True, check=False)
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    if line.startswith("Pages:"):
                        self.assertEqual(int(line.split(":")[1].strip()), 6)


if __name__ == "__main__":
    unittest.main()
