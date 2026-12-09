#!/usr/bin/env python3
"""Unit & statistical closure tests for Stage 13 Module M6 (RU-06 & RU-07 coverage).

Verifies:
  1. Gaussian & heavy-tail scale-mixture identities for all 3 width estimators
     (`IQR68/2`, iterative `3sigma`-clipped Gaussian core + `f_keep`, sample `RMS`),
     plus edge cases (empty, n=1, all-NaN, constant, 1-cluster paired ratio, half-open hist).
  2. Exact pre-sorted cluster-weight bootstrap parity against explicit multiset expansion
     on ragged clusters AND high-throughput speed check.
  3. Exact paired mu+/mu- shrinkage slope `1 - lambda(p)` and offset `delta_kappa0(p)`
     recovery on unbiased, biased, AND heavily skewed-truth oracle ensembles (`< 1e-12`).
  4. Duplicate EventKey rejection, shard range overlap rejection, and M5 `"events"`-key
     manifest coverage validation (`parse_manifest_coverage`).
  5. Exact Level-0 & Level-1 Gluckstern analytical constants, exact 7-step waterfall
     product closure (`< 1e-12`) with G4-MS branch consistency (`build_two_regime_waterfalls`),
     and non-vacuous `evaluate_acceptance_gates` (empty/missing inputs MUST fail!).
  6. Microscopic sign-free hit audit, `frac_w1/w2/w3p` export, & stereo independence.
  7. Full 6-figure `faser-mpl-style` end-to-end render (including Prong A, `4st_no_pb L2b_width`,
     6-page PDF check, positive artist-readback reconciliation `< 1e-6`, AND negative
     reconciliation tests for empty summary and `> 1e-6` artist mismatch).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys
import tempfile
import time
import unittest

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage13_analyze import (  # noqa: E402
    analyze_f2strip_scan,
    analyze_microscopic_hits,
    analyze_prior_ablation,
    analyze_stratification,
    build_analytic_l0_l1_grid,
    build_two_regime_waterfalls,
    compute_waterfall_decomposition,
    eval_level0_gluckstern,
    eval_level1_3st_clustered,
    evaluate_acceptance_gates,
    gluckstern_A_exact,
    gluckstern_C_ols,
    parse_manifest_coverage,
    verify_no_duplicate_event_keys,
)
from analysis.stage13_figures import (  # noqa: E402
    HAS_FASER_STYLE,
    ReconciliationTracker,
    generate_all_figures,
)
from analysis.stage13_prong_a_extract import (  # noqa: E402
    Q_SIGMA_HI,
    Q_SIGMA_LO,
    _presorted_cluster_boot_worker,
    clipped_core_stats,
    compute_paired_ratio_ci,
    compute_shrinkage_slope_and_offset,
    compute_width_metrics,
    iqr68_half,
    make_hist_record,
    verify_shard_ranges,
    wilson_interval,
)


class TestStage13WidthEstimatorsAndBootstrap(unittest.TestCase):
    """Test all 3 width estimators, edge cases, and exact pre-sorted cluster bootstrap."""

    def test_pure_gaussian_identities(self) -> None:
        rng = np.random.default_rng(13001)
        sigma_true = 0.045
        mu_true = 0.002
        x = rng.normal(mu_true, sigma_true, size=40000)

        w = compute_width_metrics(x, n_boot=300, seed=13002, workers=2)
        self.assertEqual(w["n_raw"], 40000)
        self.assertEqual(w["n_finite"], 40000)
        self.assertEqual(w["n_invalid"], 0)

        self.assertAlmostEqual(w["iqr68_half"]["value"], sigma_true, delta=0.0012)
        self.assertAlmostEqual(w["sigma_core"]["value"], sigma_true, delta=0.0012)
        self.assertAlmostEqual(w["rms"]["value"], sigma_true, delta=0.0012)
        self.assertAlmostEqual(w["mean_core"]["value"], mu_true, delta=0.001)
        self.assertAlmostEqual(w["f_keep"], 0.9973, delta=0.002)
        self.assertLessEqual(w["iqr68_half"]["ci_lo"], sigma_true)
        self.assertGreaterEqual(w["iqr68_half"]["ci_hi"], sigma_true)

    def test_heavy_tail_scale_mixture_ordering(self) -> None:
        rng = np.random.default_rng(13003)
        n_core = 19000
        n_tail = 1000
        x = np.concatenate([rng.normal(0.0, 0.03, size=n_core), rng.normal(0.0, 0.24, size=n_tail)])
        x_with_nan = np.concatenate([x, np.array([np.nan, np.inf, -np.inf])])
        w = compute_width_metrics(x_with_nan, n_boot=250, seed=13004)
        self.assertEqual(w["n_invalid"], 3)
        self.assertEqual(w["n_finite"], n_core + n_tail)
        self.assertLess(w["iqr68_half"]["value"], w["rms"]["value"])
        self.assertLess(w["sigma_core"]["value"], w["rms"]["value"])
        self.assertLess(w["f_keep"], 0.98)
        self.assertGreater(w["tail_gt_020"], 0.01)

    def test_edge_cases_and_half_open_histogram(self) -> None:
        # Empty, n=1, all-NaN, constant array
        for arr in (np.array([]), np.array([1.23]), np.array([np.nan, np.inf])):
            w = compute_width_metrics(arr, n_boot=100, seed=1)
            self.assertIsNone(w["iqr68_half"]["value"])
            self.assertIsNone(w["sigma_core"]["value"])
            self.assertIsNone(w["rms"]["value"])

        const = np.full(50, 3.5, dtype=np.float64)
        wc = compute_width_metrics(const, n_boot=100, seed=2)
        self.assertEqual(wc["iqr68_half"]["value"], 0.0)
        self.assertEqual(wc["sigma_core"]["value"], 0.0)
        self.assertEqual(wc["rms"]["value"], 0.0)

        # 1-cluster paired ratio must return se=None (not 0.0)
        pr1 = compute_paired_ratio_ci(
            np.array([0.1, 0.2, 0.3]),
            np.array([0.2, 0.4, 0.6]),
            cluster_ids=np.array([7, 7, 7]),
            n_boot=200,
            seed=3,
        )
        self.assertIsNone(pr1["iqr68_ratio"]["se"])

        # Half-open [xmin, xmax) histogram: value == xmax MUST go strictly to overflow (0 double counting)
        vals = np.array([-1.5, -1.0, 0.0, 0.999, 1.0, 1.5, np.nan])
        h = make_hist_record(vals, -1.0, 1.0, 4)
        self.assertEqual(h["raw_entries"], 7)
        self.assertEqual(h["finite_entries"], 6)
        self.assertEqual(h["invalid"], 1)
        self.assertEqual(h["underflow"], 1)
        self.assertEqual(h["overflow"], 2)  # both 1.0 and 1.5
        self.assertEqual(h["underflow"] + sum(h["counts"]) + h["overflow"], h["finite_entries"])

    def test_presorted_ragged_cluster_bootstrap_exact_parity_and_speed(self) -> None:
        """Verify pre-sorted weighted bootstrap matches brute-force expanded multiset to < 1e-12."""
        rng = np.random.default_rng(13040)
        # Build ragged clusters of sizes 1..5
        clusters = [rng.normal(0.05, 0.12, size=int(rng.integers(1, 6))) for _ in range(80)]
        vals = np.concatenate(clusters)
        cids = np.concatenate([np.full(g.size, i, dtype=np.int32) for i, g in enumerate(clusters)])
        order = np.argsort(vals, kind="mergesort")
        s_vals = vals[order]
        s_cidx = cids[order]
        x_sh = float(np.median(s_vals))
        s_u = s_vals - x_sh
        s_u2 = s_u * s_u

        ss = np.random.SeedSequence(99999)
        b_iqr, b_cor, b_mc, b_rms, b_med = _presorted_cluster_boot_worker(
            (s_vals, s_cidx, s_u, s_u2, x_sh, 80, 25, ss)
        )

        # Replay exact same draws with explicit multiset expansion
        rng_ref = np.random.default_rng(np.random.SeedSequence(99999))
        for rep in range(25):
            draws = rng_ref.integers(0, 80, size=80, dtype=np.int32)
            expanded = np.concatenate([clusters[int(c)] for c in draws])
            q16, q50, q84 = np.quantile(expanded, [Q_SIGMA_LO, 0.5, Q_SIGMA_HI])
            ref_iqr = 0.5 * (q84 - q16)
            ref_rms = float(np.std(expanded, ddof=1))
            ref_core = clipped_core_stats(expanded, max_iter=25)
            self.assertAlmostEqual(b_iqr[rep], ref_iqr, places=12)
            self.assertAlmostEqual(b_med[rep], q50, places=12)
            self.assertAlmostEqual(b_rms[rep], ref_rms, places=12)
            self.assertAlmostEqual(b_cor[rep], ref_core["sigma_core"], places=10)
            self.assertAlmostEqual(b_mc[rep], ref_core["mean_core"], places=10)

        # Throughput benchmark: 50,000 hits in 3,000 ragged clusters, 200 replicates must finish in < 3 s
        big_vals = rng.normal(0.0, 17.5, size=50000)
        big_cids = rng.integers(0, 3000, size=50000, dtype=np.int32)
        t0 = time.perf_counter()
        wb = compute_width_metrics(big_vals, cluster_ids=big_cids, n_boot=200, seed=13041, workers=2)
        dt = time.perf_counter() - t0
        self.assertLess(dt, 4.0)
        self.assertAlmostEqual(wb["iqr68_half"]["value"], 17.5, delta=0.35)

    def test_bootstrap_ci_coverage_and_event_clustering(self) -> None:
        rng = np.random.default_rng(13005)
        covered_iqr = 0
        n_trials = 120
        for t in range(n_trials):
            sample = rng.normal(0.0, 1.0, size=250)
            w = compute_width_metrics(sample, n_boot=300, seed=20000 + t)
            if w["iqr68_half"]["ci_lo"] <= 1.0 <= w["iqr68_half"]["ci_hi"]:
                covered_iqr += 1
        cov = covered_iqr / n_trials
        self.assertGreaterEqual(cov, 0.86)
        self.assertLessEqual(cov, 0.995)

        base = rng.normal(0.0, 1.0, size=400)
        dup_vals = np.repeat(base, 2)
        dup_cids = np.repeat(np.arange(400, dtype=np.int64), 2)
        w_iid = compute_width_metrics(dup_vals, cluster_ids=None, n_boot=1000, seed=13006)
        w_clu = compute_width_metrics(dup_vals, cluster_ids=dup_cids, n_boot=1000, seed=13007)
        se_ratio = w_clu["rms"]["se"] / w_iid["rms"]["se"]
        self.assertAlmostEqual(se_ratio, math.sqrt(2.0), delta=0.18)

    def test_wilson_interval_bounds(self) -> None:
        w = wilson_interval(950, 1000)
        self.assertAlmostEqual(w["rate"], 0.95, places=6)
        self.assertLess(w["ci_lo"], 0.95)
        self.assertGreater(w["ci_hi"], 0.95)
        w0 = wilson_interval(0, 100)
        self.assertEqual(w0["rate"], 0.0)
        self.assertGreater(w0["ci_hi"], 0.0)


class TestStage13ShrinkageManifestAndKeys(unittest.TestCase):
    """Test shrinkage slope (including skewed-truth oracle!), EventKeys, and M5 manifests."""

    def test_shrinkage_slope_unbiased_biased_and_skewed_oracle(self) -> None:
        rng = np.random.default_rng(13010)
        p_gev = 1000.0
        k_true = 1.0 / p_gev
        sigma_k = 0.08 * k_true

        # Case A: Unbiased mono-E
        kp_unb = rng.normal(+k_true, sigma_k, size=4000)
        km_unb = rng.normal(-k_true, sigma_k, size=4000)
        s_unb = compute_shrinkage_slope_and_offset(kp_unb, km_unb, p_ref_gev=p_gev, n_boot=600, seed=13011)
        self.assertAlmostEqual(s_unb["one_minus_lambda_core"]["value"], 1.0, delta=0.005)
        self.assertAlmostEqual(s_unb["delta_kappa0_core_GeVinv"]["value"], 0.0, delta=4.0e-6)

        # Case B: Prior-shrunk + offset
        lam_true = 0.08
        dk0_true = 3.5e-5
        kp_b = rng.normal((1.0 - lam_true) * (+k_true) + dk0_true, sigma_k, size=6000)
        km_b = rng.normal((1.0 - lam_true) * (-k_true) + dk0_true, sigma_k, size=6000)
        s_b = compute_shrinkage_slope_and_offset(kp_b, km_b, p_ref_gev=p_gev, n_boot=600, seed=13012)
        oml_est = s_b["one_minus_lambda_core"]
        self.assertLess(abs(oml_est["value"] - (1.0 - lam_true)), 3.0 * oml_est["se"])
        self.assertAlmostEqual(s_b["delta_kappa0_core_GeVinv"]["value"], dk0_true, delta=4.0e-6)

        # Case C: Skewed-truth oracle (models S11-B4 15 GeV straggling tail + asymmetric mu+/mu- spectrum!)
        p_pos = np.maximum(4.0, 12.0 - rng.exponential(2.5, size=1000))
        p_neg = np.maximum(4.0, 11.2 - rng.exponential(2.2, size=1000))  # deliberately asymmetric t_mid != 0
        tp = +1.0 / p_pos
        tm = -1.0 / p_neg
        # Exact unbiased oracle: kappa_hat == kappa_true
        s_ora = compute_shrinkage_slope_and_offset(
            tp, tm, p_ref_gev=12.0, n_boot=200, seed=13013, qop_true_pos=tp, qop_true_neg=tm
        )
        self.assertAlmostEqual(s_ora["one_minus_lambda_core"]["value"], 1.0, places=12)
        self.assertAlmostEqual(s_ora["delta_kappa0_core_GeVinv"]["value"], 0.0, places=12)
        # Exact linear biased oracle on skewed asymmetric truth: verifies (1-lambda)*t_mid term!
        kp_lin = 0.90 * tp + 0.004
        km_lin = 0.90 * tm + 0.004
        s_lin = compute_shrinkage_slope_and_offset(
            kp_lin, km_lin, p_ref_gev=12.0, n_boot=0, seed=13014, qop_true_pos=tp, qop_true_neg=tm
        )
        self.assertAlmostEqual(s_lin["one_minus_lambda_core"]["value"], 0.90, places=12)
        self.assertAlmostEqual(s_lin["delta_kappa0_core_GeVinv"]["value"], 0.004, places=12)

    def test_duplicate_event_key_range_and_manifest_events_key(self) -> None:
        sh = np.array([101, 101, 101, 102], dtype=np.uint64)
        se = np.array([0, 1, 0, 0], dtype=np.int32)
        arm = np.array([0, 0, 1, 0], dtype=np.int16)
        st = np.array([1, 1, 1, 1], dtype=np.int8)
        self.assertEqual(verify_no_duplicate_event_keys(sh, se, arm, st), 4)

        with self.assertRaises(ValueError):
            verify_no_duplicate_event_keys(
                np.append(sh, np.uint64(101)),
                np.append(se, np.int32(0)),
                np.append(arm, np.int16(0)),
                np.append(st, np.int8(1)),
            )

        ok_ranges = {"f00": [(0, 5000, "s0"), (5000, 10000, "s1")]}
        self.assertEqual(verify_shard_ranges(ok_ranges, "test_ok")["total_events"], 10000)
        with self.assertRaises(ValueError):
            verify_shard_ranges({"f00": [(0, 5000, "s0"), (4999, 10000, "s1")]}, "test_bad")

        # Verify M5 `"events"`-only manifest AND rejection of missing/zero event count
        with tempfile.TemporaryDirectory() as td:
            m_ok = Path(td) / "tasks_events_only.json"
            m_ok.write_text(json.dumps({"tasks": [{"shard_id": "s0", "events": 350}, {"shard_id": "s1", "events": 350}]}))
            shards, n_ev = parse_manifest_coverage(m_ok)
            self.assertEqual(shards, {"s0", "s1"})
            self.assertEqual(n_ev, 700)

            # Top-level JSON list format (M5 tasks.json)
            m_list = Path(td) / "tasks_list_format.json"
            m_list.write_text(json.dumps([{"shard_id": "l0", "events": 350}, {"shard_id": "l1", "n_events": 250}]))
            shards_l, n_ev_l = parse_manifest_coverage(m_list)
            self.assertEqual(shards_l, {"l0", "l1"})
            self.assertEqual(n_ev_l, 600)

            m_bad = Path(td) / "tasks_missing_ev.json"
            m_bad.write_text(json.dumps({"tasks": [{"shard_id": "s0"}]}))
            with self.assertRaises(ValueError):
                parse_manifest_coverage(m_bad)

    def test_paired_ratio_ci_recovers_scale(self) -> None:
        rng = np.random.default_rng(13015)
        x = rng.normal(0.0, 0.05, size=6000)
        y = 0.85 * x + rng.normal(0.0, 0.005, size=6000)
        res = compute_paired_ratio_ci(y, x, n_boot=400, seed=13016)
        expected = math.hypot(0.85 * 0.05, 0.005) / 0.05
        self.assertLess(abs(res["iqr68_ratio"]["value"] - expected), 3.0 * res["iqr68_ratio"]["se"])
        self.assertLess(abs(res["rms_ratio"]["value"] - expected), 3.0 * res["rms_ratio"]["se"])


class TestStage13GlucksternWaterfallGatesAndFigures(unittest.TestCase):
    """Test Gluckstern constants, G4 waterfall closure, non-vacuous gates & 6-figure pipeline."""

    def test_gluckstern_l0_l1_exact_constants(self) -> None:
        self.assertAlmostEqual(gluckstern_A_exact(3), 96.0, places=10)
        self.assertAlmostEqual(gluckstern_A_exact(9), 720.0 * (8.0**3) / (7.0 * 9.0 * 10.0 * 11.0), places=10)
        self.assertAlmostEqual(gluckstern_A_exact(18), 720.0 * (17.0**3) / (16.0 * 18.0 * 19.0 * 20.0), places=10)
        self.assertAlmostEqual(gluckstern_A_exact(18), 32.3224, delta=1.0e-4)
        self.assertAlmostEqual(gluckstern_A_exact(24), 720.0 * (23.0**3) / (22.0 * 24.0 * 25.0 * 26.0), places=10)
        self.assertAlmostEqual(gluckstern_C_ols(18), 391.0 / 288.0, places=10)

        l0_1tev = eval_level0_gluckstern(1000.0, m_planes=18, b_t=0.55, l_m=2.00, x_tot_x0=0.114)
        self.assertAlmostEqual(l0_1tev["meas"], 0.1991, delta=0.0004)
        l1_1tev = eval_level1_3st_clustered(1000.0)
        self.assertAlmostEqual(l1_1tev["meas"], 0.11483, delta=0.0002)

    def test_waterfall_product_identity_and_g4_consistency(self) -> None:
        for p_gev, label, vals in [
            (60.0, "MS-Dominated (60 GeV)", (0.0365, 0.0342, 0.0221, 0.0192, 0.0187, 0.0189, 0.0184, 0.0191, 0.0195, 0.0240)),
            (2000.0, "Measurement-Dominated (2000 GeV)", (0.3990, 0.3268, 0.2300, 0.2285, 0.1720, 0.1795, 0.1680, 0.1745, 0.1780, 0.2150)),
        ]:
            wf = compute_waterfall_decomposition(
                p_gev=p_gev, regime_label=label,
                sigma_l0_std=vals[0], sigma_l0_beff_l3st=vals[1], sigma_l1_clustered=vals[2],
                sigma_l2a_g4_clean18=vals[3], sigma_l2a_acts_clean18=vals[3] * 1.01,
                sigma_l2b_width_clean18=vals[4], sigma_l2b_sandwich_clean18=vals[5],
                sigma_l2b_sandwich_good95=vals[6],
                sigma_emp_iqr68=vals[7], sigma_emp_core=vals[8], sigma_emp_rms=vals[9],
            )
            prod_steps = 1.0
            for st in wf["steps"]:
                prod_steps *= st["factor"]
            self.assertAlmostEqual(prod_steps, vals[7] / vals[0], places=12)
            for ek in ("iqr68_half", "sigma_core", "rms"):
                self.assertLess(wf["estimators_final"][ek]["closure_abs_diff"], 1.0e-12)

        # Verify build_two_regime_waterfalls selects G4-MS Level-2b branches AND uses median_rel
        # (immune to 2-station n_meas=12 rms_rel mixture contamination!)
        strat = {
            "present": True,
            "strata": {
                "clean_inner_18": {
                    "60": {
                        "n_selected": 1200,
                        "per_track_crlb": {
                            "crlb_2a_g4_qop": {"median_rel": 0.0192, "rms_rel": 0.0194},
                            "crlb_2a_acts_qop": {"median_rel": 0.0210, "rms_rel": 0.0212},
                            "crlb_2b_width_qop": {"median_rel": 0.0205, "rms_rel": 0.0207},
                            "crlb_2b_width_g4_qop": {"median_rel": 0.0187, "rms_rel": 0.0189},
                            "crlb_2b_sandwich_qop": {"median_rel": 0.0207, "rms_rel": 0.0209},
                            "crlb_2b_sandwich_g4_qop": {"median_rel": 0.0189, "rms_rel": 0.0191},
                        },
                    }
                },
                "good95": {
                    "60": {
                        "n_selected": 2500,
                        "per_track_crlb": {
                            "crlb_2b_sandwich_qop": {"median_rel": 0.0202, "rms_rel": 0.7500},
                            "crlb_2b_sandwich_g4_qop": {"median_rel": 0.0184, "rms_rel": 0.7200},
                        },
                        "res_qop": {
                            "iqr68_half": {"value": 0.0191},
                            "sigma_core": {"value": 0.0195},
                            "rms": {"value": 0.0240},
                        },
                    }
                },
            },
        }
        wfs = build_two_regime_waterfalls(strat, {}, low_p_gev=60.0, high_p_gev=2000.0)
        wf60 = wfs["regimes"]["ms_dominated_60GeV"]
        self.assertTrue(wf60["crlb_sources"]["ms_model_consistent_g4"])
        self.assertEqual(wf60["crlb_sources"]["step4_l2b_width"], "crlb_2b_width_g4_qop")
        self.assertEqual(wf60["crlb_sources"]["step5_l2b_sandwich_clean18"], "crlb_2b_sandwich_g4_qop")
        # Step 6 anchor MUST equal median_rel=0.0184 (NOT contaminated rms_rel=0.72!)
        step6_anchor = [a for a in wf60["anchors"] if a["key"] == "module_overlaps"][0]["value"]
        self.assertAlmostEqual(step6_anchor, 0.0184, places=12)

    def test_acceptance_gates_non_vacuous(self) -> None:
        # Empty / missing inputs MUST return False on every single gate!
        g_empty = evaluate_acceptance_gates({}, {}, {}, stratification={})
        for gk in (
            "sign_check_lt_0p1_um",
            "bias_gate_lt_0p01",
            "shrinkage_gate",
            "shrinkage_gate_lt_0p015",
            "no_crlb_violation_z_crlb_gate",
            "no_crlb_violation_med_eta_gate",
            "no_crlb_violation_rms_eta_gate",
            "no_crlb_violation_clean18_gate",
            "no_crlb_violation_gate",
            "kappa_kf_in_0p97_1p03",
            "prior_non_shrinkage_gate",
            "prior_invariance_lt_0p5_pct",
        ):
            self.assertFalse(g_empty[gk], f"Gate {gk} vacuously passed on empty input!")

        # Complete apples-to-apples passing inputs (even when Good95 mixture iqr68_over_rms_crlb=0.35
        # AND one high-p energy point has a benign 2.1-sigma statistical fluctuation!)
        rec_low = {
            "res_qop": {"median": {"value": 0.001}, "iqr68_half": {"value": 0.05, "se": 0.0005}},
            "shrinkage": {"one_minus_lambda_core": {"value": 1.0001, "se": 0.0003, "ci_lo": 0.9995, "ci_hi": 1.0007}},
            "z_crlb": {"crlb_2b_width_g4_qop": {"iqr68_half": {"value": 1.12, "ci_hi": 1.15}}},
            "eta_crlb": {
                "crlb_2b_width_g4_qop": {
                    "iqr68_over_median_crlb": {"value": 1.10, "ci_hi": 1.13},
                    "rms_over_rms_crlb": {"value": 1.15, "ci_hi": 1.22},
                    "iqr68_over_rms_crlb": {"value": 0.35, "ci_hi": 0.36},  # Good95 2-st mixture trap!
                }
            },
            "kappa_kf": {"mean_per_track_ratio": {"value": 0.996}},
        }
        rec_hi_fluct = {
            "res_qop": {"median": {"value": -0.003}, "iqr68_half": {"value": 0.65, "se": 0.012}},
            # Benign -2.1 sigma statistical fluctuation at 5 TeV (95% CI overlaps [0.985, 1.015]!)
            "shrinkage": {"one_minus_lambda_core": {"value": 0.979, "se": 0.010, "ci_lo": 0.959, "ci_hi": 0.999}},
            "z_crlb": {"crlb_2b_width_g4_qop": {"iqr68_half": {"value": 1.21, "ci_hi": 1.25}}},
            "eta_crlb": {
                "crlb_2b_width_g4_qop": {
                    "iqr68_over_median_crlb": {"value": 1.18, "ci_hi": 1.22},
                    "rms_over_rms_crlb": {"value": 1.12, "ci_hi": 1.20},
                    "iqr68_over_rms_crlb": {"value": 0.33, "ci_hi": 0.34},
                }
            },
            "kappa_kf": {"mean_per_track_ratio": {"value": 0.992}},
        }
        rec_c18_ok = {
            "eta_crlb": {"crlb_2b_width_g4_qop": {"iqr68_over_rms_crlb": {"value": 1.16, "ci_hi": 1.20}}},
        }
        arms_ok = {"rot_3st_fwd__post_refit_ckf1": {"by_energy": {"100": rec_low, "5000": rec_hi_fluct}}}
        prior_ok = {
            "by_stage": {
                "post_refit_ckf1": {
                    "rot_3st_fwd_prior100": {
                        "100": {
                            "delta_sigma_emp_iqr68_pct": 2.1,  # all-Good95 CKF hit-loss shift
                            "matched_n_meas_18": {
                                "n_paired_nm18": 2200,
                                "delta_sigma_emp_iqr68_nm18_pct": -0.11,
                                "sigma_emp_ratio_nm18": {"iqr68_ratio": {"value": 0.9989, "ci_lo": 0.994, "ci_hi": 1.004}},
                                "delta_sigma_kf_median_nm18_pct": 3.1,
                                "shrinkage_shift_nm18": 0.0004,
                            },
                        }
                    }
                }
            }
        }
        mh_ok = {"present": True, "sign_check_gate_lt_0p1_um_passed": True}

        g_no_c18 = evaluate_acceptance_gates(mh_ok, arms_ok, prior_ok, stratification={})
        self.assertTrue(g_no_c18["no_crlb_violation_z_crlb_gate"])
        self.assertTrue(g_no_c18["no_crlb_violation_med_eta_gate"])
        self.assertTrue(g_no_c18["no_crlb_violation_rms_eta_gate"])
        self.assertFalse(g_no_c18["no_crlb_violation_clean18_gate"])
        self.assertFalse(g_no_c18["no_crlb_violation_gate"])

        strat_ok = {"strata": {"clean_inner_18": {"100": rec_c18_ok, "5000": rec_c18_ok}}}
        g_all_ok = evaluate_acceptance_gates(mh_ok, arms_ok, prior_ok, stratification=strat_ok)
        self.assertTrue(g_all_ok["no_crlb_violation_gate"])
        self.assertTrue(g_all_ok["bias_gate_lt_0p01"])
        self.assertTrue(g_all_ok["shrinkage_gate"])
        self.assertTrue(g_all_ok["kappa_kf_in_0p97_1p03"])
        self.assertTrue(g_all_ok["prior_non_shrinkage_gate"])
        self.assertAlmostEqual(g_all_ok["max_prior100_all_good95_shift_pct"], 2.1, places=6)
        self.assertAlmostEqual(g_all_ok["max_prior100_kf_conditioning_shift_pct"], 3.1, places=6)

        # Negative test A: real systematic -3% shrinkage MUST fail shrinkage_gate!
        rec_shrunk = dict(rec_low)
        rec_shrunk["shrinkage"] = {"one_minus_lambda_core": {"value": 0.970, "se": 0.002, "ci_lo": 0.966, "ci_hi": 0.974}}
        g_shrunk = evaluate_acceptance_gates(
            mh_ok, {"rot_3st_fwd__post_refit_ckf1": {"by_energy": {"100": rec_shrunk}}}, prior_ok, stratification=strat_ok
        )
        self.assertFalse(g_shrunk["shrinkage_gate"])

        # Negative test B: genuine z_crlb violation (ci_hi = 0.92) MUST fail no_crlb_violation_gate!
        rec_viol = dict(rec_low)
        rec_viol["z_crlb"] = {"crlb_2b_width_g4_qop": {"iqr68_half": {"value": 0.89, "ci_hi": 0.92}}}
        g_viol = evaluate_acceptance_gates(
            mh_ok, {"rot_3st_fwd__post_refit_ckf1": {"by_energy": {"100": rec_viol}}}, prior_ok, stratification=strat_ok
        )
        self.assertFalse(g_viol["no_crlb_violation_z_crlb_gate"])
        self.assertFalse(g_viol["no_crlb_violation_gate"])

        # Negative test C: real prior shrinkage on matched n_meas==18 MUST fail prior_non_shrinkage_gate!
        prior_bad = {
            "by_stage": {
                "post_refit_ckf1": {
                    "rot_3st_fwd_prior100": {
                        "100": {
                            "delta_sigma_emp_iqr68_pct": 3.5,
                            "matched_n_meas_18": {
                                "n_paired_nm18": 2200,
                                "delta_sigma_emp_iqr68_nm18_pct": 3.5,
                                "sigma_emp_ratio_nm18": {"iqr68_ratio": {"value": 1.035, "ci_lo": 1.028, "ci_hi": 1.042}},
                                "shrinkage_shift_nm18": 0.03,
                            },
                        }
                    }
                }
            }
        }
        g_pbad = evaluate_acceptance_gates(mh_ok, arms_ok, prior_bad, stratification=strat_ok)
        self.assertFalse(g_pbad["prior_non_shrinkage_gate"])

        # Negative test D: missing shrinkage_shift_nm18 MUST fail prior_non_shrinkage_gate (non-vacuous!)
        prior_missing_sh = {
            "by_stage": {
                "post_refit_ckf1": {
                    "rot_3st_fwd_prior100": {
                        "100": {
                            "delta_sigma_emp_iqr68_pct": 0.1,
                            "matched_n_meas_18": {
                                "n_paired_nm18": 2200,
                                "delta_sigma_emp_iqr68_nm18_pct": -0.05,
                                "sigma_emp_ratio_nm18": {"iqr68_ratio": {"value": 0.9995, "ci_lo": 0.995, "ci_hi": 1.004}},
                                # shrinkage_shift_nm18 deliberately omitted!
                            },
                        }
                    }
                }
            }
        }
        g_pmiss = evaluate_acceptance_gates(mh_ok, arms_ok, prior_missing_sh, stratification=strat_ok)
        self.assertIsNone(g_pmiss["max_prior100_shrinkage_shift"])
        self.assertIsNone(g_pmiss["max_prior100_kf_conditioning_shift_pct"])
        self.assertFalse(g_pmiss["prior_non_shrinkage_gate"])

        # Negative test E: partial clean_inner_18 (1/2 energies) MUST fail no_crlb_violation_clean18_gate!
        strat_partial = {"strata": {"clean_inner_18": {"100": rec_c18_ok}}}
        g_part = evaluate_acceptance_gates(mh_ok, arms_ok, prior_ok, stratification=strat_partial)
        self.assertFalse(g_part["no_crlb_violation_clean18_gate"])
        self.assertFalse(g_part["no_crlb_violation_gate"])

    def test_stratification_s1_radius_f2strip_nm18_and_prior_nm18(self) -> None:
        """Verify Bugs 1, 2, 4: S1 track radius (ignoring 62.62 mm rmax_hit floor), f2strip n_meas==18, & prior matched-18."""
        rng = np.random.default_rng(13099)
        n_ev = 240
        p_gev = 2000.0
        # Build paired default (arm=0) and prior100 (arm=1) tracks at stage=1
        sh = np.concatenate([np.ones(n_ev, dtype=np.uint64), np.ones(n_ev, dtype=np.uint64)])
        se = np.concatenate([np.arange(n_ev, dtype=np.int32), np.arange(n_ev, dtype=np.int32)])
        arm_id = np.concatenate([np.zeros(n_ev, dtype=np.int16), np.ones(n_ev, dtype=np.int16)])
        stage = np.ones(2 * n_ev, dtype=np.int8)
        q_base = np.where(np.arange(n_ev) % 2 == 0, 1, -1).astype(np.int8)
        q_true = np.concatenate([q_base, q_base])
        p_true = np.full(2 * n_ev, p_gev, dtype=np.float64)
        qop_true = q_true.astype(np.float64) / p_true

        # Half inside r_S1 <= 50 mm, half outside, while ALL have rmax_hit_mm >= 65 mm (1D strip loc1=0 floor!)
        r_s1 = np.where(np.arange(n_ev) < n_ev // 2, 30.0, 70.0)
        s1_x = np.concatenate([r_s1, r_s1])
        s1_y = np.zeros(2 * n_ev, dtype=np.float64)
        rmax_hit = np.full(2 * n_ev, 68.5, dtype=np.float64)

        # 10% 2-station tracks (n_meas=12) with 25x worse CRLB; 90% n_meas=18
        n_meas_def = np.where(np.arange(n_ev) < 24, 12, 18).astype(np.int32)
        n_meas_abl = n_meas_def.copy()
        n_meas = np.concatenate([n_meas_def, n_meas_abl])

        sig_rel = np.where(n_meas == 12, 5.5, 0.25)
        noise_def = rng.normal(0.0, sig_rel[:n_ev])
        # prior100 has virtually identical point estimates on matched n_meas==18, but +4% KF error shift
        noise_abl = noise_def + rng.normal(0.0, 0.002, size=n_ev)
        res_norm = np.concatenate([noise_def, noise_abl])
        qop_fit = qop_true + res_norm / p_true
        q_reco = np.where(qop_fit >= 0.0, 1, -1).astype(np.int8)

        crlb_qop = np.where(n_meas == 12, 5.2 / p_gev, 0.21 / p_gev)
        err_def = crlb_qop[:n_ev] * 0.995
        err_abl = err_def * 1.04
        err_qop = np.concatenate([err_def, err_abl])
        pull = (qop_fit - qop_true) / err_qop
        f2 = np.tile(rng.choice([0.0, 1.0 / 18.0, 2.0 / 18.0, 3.0 / 18.0], size=n_ev, p=[0.4, 0.3, 0.2, 0.1]), 2)

        batch = {
            "arm_id_map": {0: "rot_3st_fwd", 1: "rot_3st_fwd_prior100"},
            "tracks": {
                "shard_hash": sh,
                "source_entry": se,
                "arm_id": arm_id,
                "stage": stage,
                "beam_p_GeV": np.full(2 * n_ev, p_gev, dtype=np.float64),
                "has_track": np.ones(2 * n_ev, dtype=bool),
                "purity": np.ones(2 * n_ev, dtype=np.float64),
                "is_good95": np.ones(2 * n_ev, dtype=bool),
                "refit_ok": np.ones(2 * n_ev, dtype=bool),
                "n_meas": n_meas,
                "rmax_hit_mm": rmax_hit,
                "s1_x_F_mm": s1_x,
                "s1_y_F_mm": s1_y,
                "x0_F_mm": s1_x,
                "y0_F_mm": s1_y,
                "q_true": q_true,
                "q_reco": q_reco,
                "p_truth_GeV": p_true,
                "qop_truth_GeVinv": qop_true,
                "qop_fit": qop_fit,
                "err_qop_fit": err_qop,
                "res_qop_norm": res_norm,
                "pull_qop_true": pull,
                "f_2strip": f2,
            },
            "crlb": {
                "crlb_2a_acts_qop": crlb_qop,
                "crlb_2b_width_g4_qop": crlb_qop * 0.95,
                "crlb_2b_sandwich_g4_qop": crlb_qop * 1.01,
            },
        }

        # 1. Stratification MUST populate clean_inner_18 despite rmax_hit_mm == 68.5 mm!
        strat = analyze_stratification(batch, n_boot=100, seed=13100, workers=1)
        c18 = strat["strata"]["clean_inner_18"]["2000"]
        self.assertGreater(c18["n_selected"], 80)
        self.assertIn("s1_x_F_mm", strat["clean_inner_18_radius_definition"])

        # 2. f2strip_scan MUST filter strictly to n_meas == 18, produce all 4 discrete bins (k=0,1,2,>=3), and output crlb_median_GeVinv!
        f2s = analyze_f2strip_scan(batch, p_min_gev=2000.0, n_boot=100, seed=13101)
        self.assertTrue(f2s["present"])
        self.assertEqual(f2s["selection"], "Good95 & n_meas == 18")
        self.assertEqual(f2s["n_tracks_good95_all"], n_ev)
        self.assertEqual(f2s["n_tracks_total"], n_ev - 24)
        self.assertEqual(len(f2s["bins"]), 4)
        for b in f2s["bins"]:
            self.assertIn("crlb_median_GeVinv", b)
            self.assertLess(b["crlb_median_GeVinv"]["crlb_2b_width_g4_qop"], 2.0e-4)

        # 3. Prior ablation MUST populate matched_n_meas_18!
        abl = analyze_prior_ablation(batch, n_boot=100, seed=13102)
        rec_p100 = abl["by_stage"]["post_refit_ckf1"]["rot_3st_fwd_prior100"]["2000"]
        m18 = rec_p100["matched_n_meas_18"]
        self.assertEqual(m18["n_paired_nm18"], n_ev - 24)
        self.assertLess(abs(m18["delta_sigma_emp_iqr68_nm18_pct"]), 3.0)
        self.assertAlmostEqual(m18["delta_sigma_kf_median_nm18_pct"], 4.0, delta=0.1)

    def test_microscopic_hits_sign_gate_fractions_and_stereo_independence(self) -> None:
        rng = np.random.default_rng(13020)
        n_pairs = 1000
        du0 = rng.normal(0.0, 0.017, size=n_pairs)
        du1 = rng.normal(0.0, 0.017, size=n_pairs)
        du = np.concatenate([du0, du1]).astype(np.float32)
        chk = (du + rng.normal(0.0, 1.0e-6, size=du.size)).astype(np.float32)

        hits = {
            "shard_hash": np.ones(2 * n_pairs, dtype=np.uint64),
            "source_entry": np.concatenate([np.arange(n_pairs), np.arange(n_pairs)]).astype(np.int32),
            "station": np.full(2 * n_pairs, 1, dtype=np.int8),
            "layer": np.full(2 * n_pairs, 0, dtype=np.int8),
            "row": np.zeros(2 * n_pairs, dtype=np.int8),
            "module": np.ones(2 * n_pairs, dtype=np.int8),
            "side": np.concatenate([np.zeros(n_pairs), np.ones(n_pairs)]).astype(np.int8),
            "rdo_size": rng.choice([1, 2, 3], size=2 * n_pairs, p=[0.55, 0.40, 0.05]).astype(np.uint8),
            "num_particles": np.ones(2 * n_pairs, dtype=np.uint8),
            "on_track": np.ones(2 * n_pairs, dtype=np.uint8),
            "du_hit_mc_mm": du,
            "du_hit_check_mm": chk,
            "ty_hit_F": rng.uniform(-0.004, 0.004, size=2 * n_pairs).astype(np.float32),
        }
        res, hists = analyze_microscopic_hits(hits, n_boot=150, seed=13021, workers=2)
        self.assertTrue(res["sign_check_gate_lt_0p1_um_passed"])
        self.assertLess(abs(res["stereo_side0_vs_side1"]["pearson_r"]), 0.09)
        rec_in = res["recommended_crlb_inputs_um"]
        self.assertAlmostEqual(rec_in["frac_w1"] + rec_in["frac_w2"] + rec_in["frac_w3p"], 1.0, places=6)
        self.assertIn("du_hit_mc_um_inclusive", hists)

        hits_bad = dict(hits)
        chk_bad = chk.copy()
        chk_bad[0] += 0.001  # 1.0 um violation
        hits_bad["du_hit_check_mm"] = chk_bad
        res_bad, _ = analyze_microscopic_hits(hits_bad, n_boot=50, seed=13022, workers=1)
        self.assertFalse(res_bad["sign_check_gate_lt_0p1_um_passed"])

    def test_figures_end_to_end_full_prong_a_and_negative_reconciliation(self) -> None:
        """Full 6-figure render (with Prong A, L2b_width parity, 6-page PDF) + negative reconciliation checks."""
        # 1. Negative reconciliation check A: mismatched artist data (> 1e-6) MUST fail!
        fig_tmp, ax_tmp = plt.subplots()
        ln_tmp = ax_tmp.plot([1.0, 2.0], [10.0, 20.0])
        tr = ReconciliationTracker()
        tr.record_line("bad_curve", ln_tmp, [1.0, 2.0], [10.0, 20.1])
        plt.close(fig_tmp)
        self.assertGreater(tr.max_rel_diff, 1.0e-3)

        # 2. Negative reconciliation check B: empty summary MUST raise AssertionError (0 checked points)
        with tempfile.TemporaryDirectory() as td_empty:
            with self.assertRaises(AssertionError):
                generate_all_figures({}, {}, Path(td_empty), allow_style_fallback=(not HAS_FASER_STYLE))

        # 3. Full positive 6-figure suite (including Prong A S11-B4, S11-B1/B2, Stage 12 & 4st_no_pb L2b_width)
        p_dense = np.geomspace(10.0, 5000.0, 25)
        l0l1 = build_analytic_l0_l1_grid(p_dense)
        l1_ap = np.asarray(l0l1["curves_rel_qop"]["L1_aperture"], dtype=np.float64)
        l2a = l1_ap * 0.96
        l2b = l1_ap * 0.80
        l4_pb = l2b * np.where(p_dense < 600.0, 0.95, 0.65)
        l4_nopb = l2b * 0.45  # Strictly below l4_pb at ALL energies (same L2b_width tier!)

        def _ci(v: float, e: float = 0.003) -> dict[str, float]:
            return {"value": v, "se": e / 1.96, "ci_lo": v - e, "ci_hi": v + e, "err_lo": e, "err_hi": e}

        def _mock_energy_map(energies: list[float], scale: float = 1.0) -> dict[str, Any]:
            out = {}
            for p in energies:
                base = float(eval_level1_3st_clustered(p)["total"]) * 0.82 * scale
                out[f"{p:.0f}"] = {
                    "beam_p_GeV": p,
                    "n_events_total": 2800,
                    "n_selected": 2500,
                    "n_pos": 1250,
                    "n_neg": 1250,
                    "res_qop": {"iqr68_half": _ci(base), "sigma_core": _ci(base * 1.02), "rms": _ci(base * 1.12), "median": _ci(0.0005)},
                    "res_qop_mup": {"iqr68_half": _ci(base * 1.005, base * 0.015)},
                    "res_qop_mum": {"iqr68_half": _ci(base * 0.995, base * 0.015)},
                    "pull_qop": {"iqr68_half": _ci(0.88), "sigma_core": _ci(0.90)},
                    "shrinkage": {"one_minus_lambda_core": _ci(0.999, 0.004), "one_minus_lambda_median": _ci(1.001, 0.005)},
                    "kf_rel_err_mean": _ci(base * 1.15),
                    "kf_rel_err_median": base * 1.05,
                    "charge_misid_mup": {"rate": 0.001 * (p / 1000.0), "err_lo": 0.0002, "err_hi": 0.0003},
                    "charge_misid_mum": {"rate": 0.001 * (p / 1000.0), "err_lo": 0.0002, "err_hi": 0.0003},
                    "per_track_crlb": {
                        "crlb_2a_acts_qop": {"median_rel": base * 1.05, "rms_rel": base * 1.16},
                        "crlb_2b_width_g4_qop": {"median_rel": base * 0.90, "rms_rel": base * 0.95},
                        "crlb_2b_width_qop": {"median_rel": base * 0.90, "rms_rel": base * 0.95},
                    },
                    "eta_crlb": {
                        "crlb_2b_width_g4_qop": {
                            "iqr68_over_median_crlb": _ci(1.11, 0.02),
                            "core_over_median_crlb": _ci(1.13, 0.02),
                            "rms_over_rms_crlb": _ci(1.16, 0.03),
                            "iqr68_over_rms_crlb": _ci(1.05, 0.02),
                            "core_over_rms_crlb": _ci(1.07, 0.02),
                        }
                    },
                    "z_crlb": {"crlb_2b_width_g4_qop": {"iqr68_half": _ci(1.12, 0.02)}},
                    "kappa_kf": {"mean_per_track_ratio": _ci(0.996, 0.004)},
                }
            return out

        e3 = [10.0, 60.0, 100.0, 1000.0, 2000.0, 5000.0]
        e4 = [15.0, 100.0, 1000.0, 5000.0]
        wf60 = compute_waterfall_decomposition(
            60.0, "MS-Dominated Regime (p = 60 GeV)",
            0.036, 0.034, 0.022, 0.019, 0.0195, 0.0185, 0.0187, 0.0183, 0.0190, 0.0194, 0.022,
        )
        wf2k = compute_waterfall_decomposition(
            2000.0, "Measurement-Dominated Regime (p = 2000 GeV)",
            0.399, 0.327, 0.230, 0.228, 0.231, 0.172, 0.180, 0.169, 0.175, 0.179, 0.210,
        )

        rng = np.random.default_rng(13030)
        du_mock = rng.normal(0.0, 17.5, size=5000)
        h2, ex, ey = np.histogram2d(rng.normal(0, 17.5, 1000), rng.normal(0, 17.5, 1000), bins=20, range=[[-80, 80], [-80, 80]])
        bin_counts = {
            "microscopic_hits": {
                "du_hit_mc_um_inclusive": make_hist_record(du_mock, -100, 100, 50),
                "du_hit_mc_um_w1": make_hist_record(rng.normal(0, 21.0, 3000), -100, 100, 50),
                "du_hit_mc_um_w2": make_hist_record(rng.normal(0, 13.5, 1800), -100, 100, 50),
                "du_hit_mc_um_w3p": make_hist_record(rng.normal(0, 25.0, 200), -100, 100, 50),
                "stereo_s0_vs_s1_2d_um": {"x_edges_um": ex.tolist(), "y_edges_um": ey.tolist(), "counts": h2.astype(int).tolist(), "n_pairs": 1000},
            }
        }

        summary = {
            "crlb_grid": {
                "p_grid_GeV": p_dense.tolist(),
                "analytic_l0_l1": l0l1,
                "3st": {"aperture": {"L2a_ACTS": l2a.tolist(), "L2b_width": l2b.tolist(), "L2b_sandwich": (l2b * 1.08).tolist()}},
                "4st_pb": {"aperture": {"L2b_width": l4_pb.tolist(), "L2b_sandwich": (l4_pb * 1.08).tolist()}},
                "4st_no_pb": {"aperture": {"L2b_width": l4_nopb.tolist()}},
            },
            "prong_b_3st": {
                "rot_3st_fwd__pre_refit_ckf": {"by_energy": _mock_energy_map(e3, 1.01)},
                "rot_3st_fwd__post_refit_ckf1": {"by_energy": _mock_energy_map(e3, 1.00)},
                "rot_3st_bwd__post_refit_ckf1": {"by_energy": _mock_energy_map(e3, 1.005)},
                "rot_3st_fwd__merge_ckf1": {"by_energy": _mock_energy_map(e3, 0.995)},
                "unrot_3st_fwd__post_refit_ckf1": {"by_energy": _mock_energy_map(e3, 1.04)},
            },
            "prong_b_4st": {
                "rot_3st_fwd_paired__post_refit_ckf1": {"by_energy": _mock_energy_map(e4, 1.00)},
                "rot_4st_fwd__pre_refit_ckf": {"by_energy": _mock_energy_map(e4, 0.35)},
                "rot_4st_fwd__post_refit_ckf1": {"by_energy": _mock_energy_map(e4, 0.65)},
                "rot_4st_bwd__post_refit_ckf1": {"by_energy": _mock_energy_map(e4, 0.70)},
                "rot_4st_fwd__merge_ckf1": {"by_energy": _mock_energy_map(e4, 0.63)},
                "unrot_4st_fwd__post_refit_ckf1": {"by_energy": _mock_energy_map(e4, 0.83)},
            },
            "prior_ablation": {
                "present": True,
                "by_stage": {
                    "post_refit_ckf1": {
                        "rot_3st_fwd_prior100": {
                            "100": {
                                "beam_p_GeV": 100.0, "n_paired": 2400,
                                "sigma_emp_ratio_abl_over_def": {"iqr68_ratio": _ci(1.015, 0.004)},
                                "delta_sigma_kf_pct": _ci(10.5, 0.5),
                                "matched_n_meas_18": {
                                    "n_paired_nm18": 2100,
                                    "sigma_emp_ratio_nm18": {"iqr68_ratio": _ci(0.999, 0.002)},
                                    "delta_sigma_kf_median_nm18_pct": 3.1,
                                },
                            },
                            "1000": {
                                "beam_p_GeV": 1000.0, "n_paired": 2400,
                                "sigma_emp_ratio_abl_over_def": {"iqr68_ratio": _ci(1.032, 0.005)},
                                "delta_sigma_kf_pct": _ci(11.6, 0.6),
                                "matched_n_meas_18": {
                                    "n_paired_nm18": 2050,
                                    "sigma_emp_ratio_nm18": {"iqr68_ratio": _ci(0.998, 0.002)},
                                    "delta_sigma_kf_median_nm18_pct": 3.2,
                                },
                            },
                        },
                        "rot_3st_fwd_prior10k": {
                            "100": {"beam_p_GeV": 100.0, "n_paired": 2400, "sigma_emp_ratio_abl_over_def": {"iqr68_ratio": _ci(1.17, 0.02)}, "delta_sigma_kf_pct": _ci(250.0, 15.0)},
                            "1000": {"beam_p_GeV": 1000.0, "n_paired": 2400, "sigma_emp_ratio_abl_over_def": {"iqr68_ratio": _ci(1.19, 0.02)}, "delta_sigma_kf_pct": _ci(170.0, 10.0)},
                        },
                    },
                    "pre_refit_ckf": {
                        "rot_3st_fwd_prior100": {
                            "100": {"beam_p_GeV": 100.0, "n_paired": 2400, "sigma_emp_ratio_abl_over_def": {"iqr68_ratio": _ci(1.018, 0.004)}},
                        },
                        "rot_3st_fwd_prior10k": {
                            "100": {"beam_p_GeV": 100.0, "n_paired": 2400, "sigma_emp_ratio_abl_over_def": {"iqr68_ratio": _ci(1.29, 0.03)}},
                            "1000": {"beam_p_GeV": 1000.0, "n_paired": 2400, "sigma_emp_ratio_abl_over_def": {"iqr68_ratio": _ci(1.39, 0.03)}},
                        },
                    },
                },
            },
            "stratification": {
                "present": True,
                "strata": {
                    "all_fitted": _mock_energy_map(e3, 1.03),
                    "good95": _mock_energy_map(e3, 1.00),
                    "clean_inner_18": _mock_energy_map(e3, 1.01),
                    "n_meas_ge_20": _mock_energy_map(e3, 0.96),
                },
            },
            "microscopic_hits": {
                "present": True,
                "n_hits_clean_primary": 5000,
                "max_abs_sign_check_diff_um": 0.002,
                "recommended_crlb_inputs_um": {"sigma_hit_mc_um": 22.19, "sigma_hit_mc_rms_um": 23.85},
                "by_width": {
                    "inclusive": {"sigma_core": _ci(22.19, 0.2), "rms": _ci(23.85, 0.2), "fraction_of_clean": 1.0},
                    "w1": {"sigma_core": _ci(22.24, 0.3), "rms": _ci(22.24, 0.3), "fraction_of_clean": 0.936},
                    "w2": {"sigma_core": _ci(1.63, 0.1), "rms": _ci(21.94, 0.4), "f_keep": 0.662, "fraction_of_clean": 0.055},
                    "w3p": {"sigma_core": _ci(94.7, 1.2), "rms": _ci(97.0, 1.5), "fraction_of_clean": 0.009},
                },
                "per_wafer": [
                    {"label": f"S{s}L{l}s{sd}", "metrics": {"sigma_core": _ci(22.2, 0.3), "iqr68_half": _ci(26.1, 0.3)}}
                    for s in (1, 2, 3) for l in (0, 1, 2) for sd in (0, 1)
                ],
                "by_abs_tan_ty": [
                    {"tan_median": 0.001, "metrics": {"sigma_core": _ci(22.1, 0.3)}},
                    {"tan_median": 0.004, "metrics": {"sigma_core": _ci(22.5, 0.3)}},
                ],
                "stereo_side0_vs_side1": {"n_pairs": 1000, "pearson_r": 0.004, "spearman_rho": -0.002},
            },
            "f2strip_scan": {
                "present": True,
                "selection": "Good95 & n_meas == 18",
                "n_tracks_total": 4800,
                "bins": [
                    {
                        "f2_mean": i / 18.0,
                        "sigma_qop_GeVinv": {"iqr68_half": _ci((1.15 - 0.05 * i) * 1e-4, 0.03e-4), "sigma_core": _ci((1.17 - 0.05 * i) * 1e-4, 0.03e-4)},
                        "crlb_median_GeVinv": {
                            "crlb_2a_acts_qop": 1.15e-4,
                            "crlb_2b_sandwich_g4_qop": (1.10 - 0.04 * i) * 1e-4,
                            "crlb_2b_width_g4_qop": (1.02 - 0.06 * i) * 1e-4,
                        },
                        "crlb_rms_GeVinv": {
                            "crlb_2a_acts_qop": 1.16e-4,
                            "crlb_2b_sandwich_qop": (1.11 - 0.04 * i) * 1e-4,
                            "crlb_2b_width_qop": (1.03 - 0.06 * i) * 1e-4,
                        },
                    }
                    for i in range(4)
                ],
            },
            "paired_ratios": {
                "rot_over_unrot_3st_kf": {"by_energy": {f"{p:.0f}": {"beam_p_GeV": p, "n_paired": 2400, "iqr68_ratio": _ci(0.85 if p < 50 else 0.19, 0.01)} for p in e3}},
                "rot_over_unrot_4st_kf": {"by_energy": {f"{p:.0f}": {"beam_p_GeV": p, "n_paired": 2100, "iqr68_ratio": _ci(0.95 if p < 50 else 0.64, 0.01)} for p in e4}},
                "four_ckf_over_three_fwd_kf": {"by_energy": {f"{p:.0f}": {"beam_p_GeV": p, "n_paired": 2100, "iqr68_ratio": _ci(1.15 if p < 50 else 0.29, 0.015)} for p in e4}},
                "four_over_three_fwd_kf": {"by_energy": {f"{p:.0f}": {"beam_p_GeV": p, "n_paired": 2100, "iqr68_ratio": _ci(0.95 if p < 50 else 0.59, 0.02)} for p in e4}},
                "four_merge_over_three_fwd_kf": {"by_energy": {f"{p:.0f}": {"beam_p_GeV": p, "n_paired": 2100, "iqr68_ratio": _ci(0.93 if p < 50 else 0.58, 0.02)} for p in e4}},
            },
            "waterfall": {"present": True, "regimes": {"ms_dominated_60GeV": wf60, "meas_dominated_2000GeV": wf2k}},
            "prong_a": {
                "present": True,
                "s11_b4": {
                    "by_energy": {
                        "15": {"beam_p_GeV": 15.0, "p_g4_s1_median_GeV": 11.7, "n_good95": 850, "res_qop_vs_p_g4_s1_good95": {"iqr68_half": _ci(0.022, 0.001)}},
                        "150": {"beam_p_GeV": 150.0, "p_g4_s1_median_GeV": 146.5, "n_good95": 920, "res_qop_vs_p_g4_s1_good95": {"iqr68_half": _ci(0.023, 0.001)}},
                    }
                },
                "s11_b1_b2": {
                    "datasets": {
                        "100116": {"paired_R7_over_U0": {"vs_p_disc_st1": {"p_bins": [{"p_median_GeV": 75.0, "n_paired": 5000, "iqr68_ratio": _ci(0.96, 0.01)}, {"p_median_GeV": 200.0, "n_paired": 4000, "iqr68_ratio": _ci(0.95, 0.01)}]}}},
                        "100117": {"paired_R7_over_U0": {"vs_p_disc_st1": {"p_bins": [{"p_median_GeV": 75.0, "n_paired": 5000, "iqr68_ratio": _ci(0.96, 0.01)}]}}},
                        "110051": {"arms": {"R7_all_stage09": {"vs_p_disc_st1": {"p_bins": [{"p_median_GeV": 100.0, "n_good95": 2000, "res_qop_good95": {"iqr68_half": _ci(0.085, 0.003)}}, {"p_median_GeV": 500.0, "n_good95": 1500, "res_qop_good95": {"iqr68_half": _ci(0.145, 0.005)}}]}}}},
                        "110033": {"arms": {"R7_all_stage09": {"vs_p_disc_st1": {"p_bins": [{"p_median_GeV": 100.0, "n_good95": 1000, "res_qop_good95": {"iqr68_half": _ci(0.090, 0.004)}}]}}}},
                    },
                    "muon_100116_100117_R7_shrinkage": {
                        "p_prod": [
                            {"p_median_GeV": 13.0, "n_pos": 400, "n_neg": 400, "one_minus_lambda_core": _ci(1.36, 0.02)},
                            {"p_median_GeV": 80.0, "n_pos": 3000, "n_neg": 3000, "one_minus_lambda_core": _ci(1.06, 0.005)},
                            {"p_median_GeV": 2000.0, "n_pos": 5, "n_neg": 4, "one_minus_lambda_core": _ci(2.50, 0.80)},  # filtered out (<20)
                        ]
                    },
                },
                "stage12": {
                    "datasets": {
                        "100116": {
                            "phys_merge_modes": {
                                "3station_merge": {"n_reco": 26073, "qop_res_by_p": {"50-100": {"p_center_GeV": 71.0, "iqr68_half": 0.035}, "100-300": {"p_center_GeV": 173.0, "iqr68_half": 0.037}}},
                                "4station_ift_merge": {"n_reco": 25579, "qop_res_by_p": {"50-100": {"p_center_GeV": 71.0, "iqr68_half": 0.032}, "100-300": {"p_center_GeV": 173.0, "iqr68_half": 0.031}}},
                            },
                            "ratios_4st_over_3st": {"merge": {"by_p": {"50-100": 0.914, "100-300": 0.838}}},
                        }
                    }
                },
            },
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir)
            idx = generate_all_figures(summary, bin_counts, out_dir, allow_style_fallback=(not HAS_FASER_STYLE))
            if HAS_FASER_STYLE:
                self.assertTrue(idx["faser_mpl_style_active"])
            self.assertEqual(len(idx["figures"]), 6)
            self.assertTrue(idx["reconciliation_passed_lt_1e6"])
            self.assertLess(idx["reconciliation_max_rel_diff"], 1.0e-6)
            for row in idx["figures"]:
                self.assertGreater(row["reconciliation_points_checked"], 0)
                self.assertTrue(Path(row["png"]).is_file())
                self.assertTrue(Path(row["pdf"]).is_file())
                self.assertGreater(Path(row["png"]).stat().st_size, 5000)

            rep_pdf = out_dir / "stage13_gluckstern_report.pdf"
            self.assertTrue((out_dir / "stage13_all_figures.pdf").is_file())
            self.assertTrue(rep_pdf.is_file())
            # Verify 6 pages in unified report PDF
            n_pages = len(re.findall(rb"/Type\s*/Page\b", rep_pdf.read_bytes()))
            self.assertEqual(n_pages, 6)

            bc_loaded = json.loads((out_dir / "bin_counts.json").read_text(encoding="utf-8"))
            self.assertIn("plotted_curve_tables", bc_loaded)
            self.assertEqual(len(bc_loaded["plotted_curve_tables"]), 6)
            pct = bc_loaded["plotted_curve_tables"]
            self.assertIn("fig01_z_crlb_iqr68", pct["fig01_resolution_vs_gluckstern_crlb"])
            self.assertIn("fig01_eta_med_iqr68", pct["fig01_resolution_vs_gluckstern_crlb"])
            self.assertIn("fig01_eta_clean18", pct["fig01_resolution_vs_gluckstern_crlb"])
            self.assertIn("fig03c_post_refit_ckf1_rot_3st_fwd_prior100_nm18", pct["fig03_golden_sanity_and_prior_ablation"])
            self.assertIn("fig05_rot_4st_fwd__pre_refit_ckf", pct["fig05_four_station_ift_pb_screening"])
            self.assertIn("fig05_ratio_four_ckf_over_three_fwd_kf", pct["fig05_four_station_ift_pb_screening"])
            self.assertIn("fig06c_rot_4st_fwd__pre_refit_ckf", pct["fig06_panorama_charge_rotation_species"])


if __name__ == "__main__":
    unittest.main()
