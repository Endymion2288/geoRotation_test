#!/usr/bin/env python3
"""Unit tests for Stage 09 Phase 2 seed residual & non-Gaussianity statistical engine."""

from __future__ import annotations

import math
import re
import unittest
from pathlib import Path

import numpy as np

from analysis import seed_distribution_stats as sds

REPO_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test")


class TestSeedSigmaStats(unittest.TestCase):
    def test_pure_gaussian_baseline(self) -> None:
        rng = np.random.default_rng(20261125)
        sigma_true = 1.2e-4
        mu_true = -2.0e-5
        x = rng.normal(mu_true, sigma_true, size=40000)

        basic = sds.compute_basic_stats(x)
        self.assertAlmostEqual(basic["median"], mu_true, delta=3e-6)
        self.assertAlmostEqual(basic["iqr68"], sigma_true, delta=4e-6)
        self.assertAlmostEqual(basic["mad_sigma"], sigma_true, delta=4e-6)
        self.assertAlmostEqual(basic["gaussian_core"]["sigma"], sigma_true, delta=5e-6)
        self.assertAlmostEqual(basic["excess_kurtosis_raw"], 0.0, delta=0.08)
        self.assertAlmostEqual(basic["r_3sigma"], 1.0, delta=0.25)

        g_full = sds.fit_gaussian_full(x)
        t_fit = sds.fit_student_t(x, gauss_bic=g_full["bic"])
        # For a true Gaussian, Student-t df should be large and BIC should NOT beat Gaussian
        self.assertGreater(t_fit["df"], 50.0)
        self.assertGreater(t_fit["delta_bic_vs_gauss"], 0.0)

        nt = sds.compute_normality_tests(
            x,
            basic["gaussian_core"]["mu"],
            basic["gaussian_core"]["sigma"],
            basic["median"],
            basic["iqr68"],
        )
        self.assertLess(nt["ks_iqr_stat"], 0.015)
        self.assertLess(nt["anderson_darling_stat"], 1.5)

    def test_heavy_tailed_student_t_recovery(self) -> None:
        rng = np.random.default_rng(20261126)
        df_true = 3.0
        scale_true = 8.0e-5
        x = rng.standard_t(df_true, size=30000) * scale_true

        basic = sds.compute_basic_stats(x)
        self.assertGreater(basic["r_3sigma"], 5.0)
        self.assertGreater(basic["excess_kurtosis_raw"], 3.0)

        g_full = sds.fit_gaussian_full(x)
        t_fit = sds.fit_student_t(x, gauss_bic=g_full["bic"])
        self.assertAlmostEqual(t_fit["df"], df_true, delta=0.25)
        self.assertAlmostEqual(t_fit["scale"], scale_true, delta=4e-6)
        # Student-t must crush single Gaussian in BIC
        self.assertLess(t_fit["delta_bic_vs_gauss"], -1000.0)

    def test_gmm2_core_plus_halo_separation(self) -> None:
        rng = np.random.default_rng(20261127)
        n = 30000
        w_true = 0.72
        s1_true = 3.5e-5
        s2_true = 3.0e-4
        n1 = int(n * w_true)
        x = np.concatenate([
            rng.normal(0.0, s1_true, size=n1),
            rng.normal(1.5e-5, s2_true, size=n - n1),
        ])

        g_full = sds.fit_gaussian_full(x)
        gmm = sds.fit_gmm2(x, gauss_bic=g_full["bic"])
        self.assertAlmostEqual(gmm["w"], w_true, delta=0.03)
        self.assertAlmostEqual(gmm["sigma1"], s1_true, delta=3e-6)
        self.assertAlmostEqual(gmm["sigma2"], s2_true, delta=1.5e-5)
        self.assertLess(gmm["delta_bic_vs_gauss"], -2000.0)

    def test_sigma_quadrature_and_charge_bias_fits(self) -> None:
        p_vals = [15.0, 35.0, 75.0, 150.0, 350.0, 750.0, 1500.0, 2500.0]
        a_true = 2.5e-5
        b_true = 7.5e-3  # 7.5 MeV
        s_vals = [math.sqrt(a_true**2 + (b_true / p) ** 2) for p in p_vals]
        e_vals = [0.02 * s for s in s_vals]
        qfit = sds.fit_sigma_quadrature(p_vals, s_vals, e_vals, list(range(len(p_vals))))
        self.assertAlmostEqual(qfit["a"], a_true, delta=1e-7)
        self.assertAlmostEqual(qfit["b_gev"], b_true, delta=1e-5)
        self.assertLess(qfit["chi2"], 1e-6)

        c0_true = -3.0e-6
        c1_true = 8.5e-3  # 8.5 MeV
        pos_bins = [
            {"n": 1000, "p_median": p, "median": c0_true + c1_true / p, "median_err": 1e-6}
            for p in p_vals
        ]
        neg_bins = [
            {"n": 1000, "p_median": p, "median": c0_true - c1_true / p, "median_err": 1e-6}
            for p in p_vals
        ]
        lfit = sds.fit_charge_bias(pos_bins, neg_bins)
        self.assertAlmostEqual(lfit["c0"], c0_true, delta=1e-8)
        self.assertAlmostEqual(lfit["c1_gev"], c1_true, delta=1e-6)

    def test_root_seed_writer_tp_bug_guard(self) -> None:
        """Ensure neither Phase 2 C++ nor Python ever reads RootSeedWriteTool's buggy t_p/t_pT."""
        forbidden_patterns = [
            re.compile(r'["\']t_p["\']'),
            re.compile(r'["\']t_pT["\']'),
            re.compile(r'\bm_t_p\b'),
            re.compile(r'\bm_t_pT\b'),
        ]
        checked_files = [
            REPO_ROOT / "analysis/seed_residual_analyze.cpp",
            REPO_ROOT / "analysis/seed_distribution_stats.py",
        ]
        for path in checked_files:
            text = path.read_text()
            for pat in forbidden_patterns:
                self.assertIsNone(
                    pat.search(text),
                    msg=f"Forbidden buggy RootSeedWriteTool branch reference {pat.pattern} found in {path}",
                )


if __name__ == "__main__":
    unittest.main()
