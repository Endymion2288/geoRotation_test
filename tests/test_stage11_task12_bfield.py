#!/usr/bin/env python3
"""Unit tests for Stage 11 Tasks 1 & 2 Effective Magnetic Field study."""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import unittest

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.task1_bfield_rootcause import (  # noqa: E402
    load_skipped_events as load_skipped_t1,
)
from analysis.task2_bfield_stability import (  # noqa: E402
    angular_beff_factor,
    assert_cal_val_zero_overlap,
    build_cal_val_file_splits,
    eval_laplace_harmonic_bfield,
    event_cluster_bootstrap_ci,
    fit_laplace_harmonic_bfield,
    load_skipped_events as load_skipped_t2,
    non_gaussian_metrics,
    paired_cluster_bootstrap_delta,
    _stat_iqr68,
    _stat_median,
    _stat_tail20,
)

TASK1_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task01_bfield"
)


class TestStage11Task12BField(unittest.TestCase):
    def test_cal_val_zero_overlap_and_counts(self) -> None:
        cal_keys, val_keys = build_cal_val_file_splits()
        assert_cal_val_zero_overlap(cal_keys, val_keys)
        self.assertEqual(len(cal_keys & val_keys), 0)
        # Verify historical 110051_f00 is strictly inside Cal, NEVER in Val
        self.assertIn(("110051", "110051_f00"), cal_keys)
        self.assertNotIn(("110051", "110051_f00"), val_keys)
        # Verify negative test catches injected overlap
        with self.assertRaises(AssertionError):
            assert_cal_val_zero_overlap(cal_keys, val_keys | {("110051", "110051_f00")})

    def test_laplace_harmonic_fit_recovers_exact_coefficients(self) -> None:
        rng = np.random.default_rng(42)
        r = 95.0 * np.sqrt(rng.uniform(0.0, 1.0, 4000))
        phi = rng.uniform(0.0, 2.0 * np.pi, 4000)
        x = r * np.cos(phi)
        y = r * np.sin(phi)
        true_coeff = np.array([0.47364, -0.0140, -0.0085])
        b_clean = eval_laplace_harmonic_bfield(x, y, true_coeff)
        # Add noise + 3% gross outliers to test Huber-IRLS robustness
        b_obs = b_clean + rng.normal(0.0, 0.0005, size=len(x))
        b_obs[:120] += 0.15
        fit_coeff = fit_laplace_harmonic_bfield(x, y, b_obs)
        np.testing.assert_allclose(fit_coeff, true_coeff, atol=5e-4)

    def test_angular_beff_factor_small_angle_limit(self) -> None:
        tx = np.array([0.0, 0.010, 0.0, 0.010])
        ty = np.array([0.0, 0.0, 0.010, 0.010])
        exact = angular_beff_factor(tx, ty)
        approx = 1.0 - 0.5 * tx**2 + ty**2
        np.testing.assert_allclose(exact, approx, atol=1e-6)
        self.assertAlmostEqual(float(exact[0]), 1.0, places=12)

    def test_event_cluster_bootstrap_deterministic_and_accurate(self) -> None:
        rng = np.random.default_rng(7)
        # 500 events with 2 tracks each
        ev_ids = np.repeat(np.arange(500), 2)
        vals = rng.normal(0.0, 0.05, size=1000)
        ci1 = event_cluster_bootstrap_ci(vals, ev_ids, _stat_median, n_boot=500, seed=1234)
        ci2 = event_cluster_bootstrap_ci(vals, ev_ids, _stat_median, n_boot=500, seed=1234)
        self.assertEqual(ci1, ci2)
        self.assertLess(ci1["ci_lo"], ci1["point"])
        self.assertGreater(ci1["ci_hi"], ci1["point"])
        # Paired bootstrap detects clear improvement
        vals_worse = vals * 2.0
        d = paired_cluster_bootstrap_delta(vals_worse, vals, ev_ids, _stat_iqr68, n_boot=500, seed=99)
        self.assertLess(d["delta"], -0.02)
        self.assertLess(d["z_score"], -5.0)
        m = non_gaussian_metrics(vals)
        self.assertEqual(m["finite_entries"], 1000)
        self.assertAlmostEqual(m["iqr68"], 0.05, delta=0.01)

    def test_rk4_field_reference_closure_and_waterfall(self) -> None:
        rk4_json = TASK1_DIR / "rk4_field_reference.json"
        if not rk4_json.exists():
            self.skipTest("rk4_field_reference.json not generated yet")
        d = json.loads(rk4_json.read_text())
        # Exact boxcar tent fraction 1,180,000 / 1,416,100
        self.assertAlmostEqual(d["constants"]["boxcar_tent_fraction"], 1180000.0 / 1416100.0, places=8)
        # Waterfall reproduces 0.473662 T within < 0.02% with zero free parameters
        wf_inner = d["waterfall_6digit"][6]["B_eff_T"]
        self.assertLess(abs(wf_inner - 0.473662) / 0.473662, 2e-4)
        # On-axis RK4 vs Green's tent closure < 50 ppm across p >= 20 GeV
        for row in d["on_axis_benchmarks"]:
            if row["p_GeV"] >= 20.0:
                self.assertLess(abs(row["ppm_rk4_vs_green"]), 50.0, f"Failed at p={row['p_GeV']}")
        # 10k-ray RK4 vs Green median agreement < 10 ppm
        self.assertLess(abs(d["ladder_10k_all_r100"]["L4_rk4_minus_green_ppm"]["median"]), 10.0)
        # 4-station IFT field is distinct (+1.8% higher than 3-station)
        b3 = d["ladder_10k_all_r100"]["L4_rk4_9pt_T"]["median"]
        b4 = d["ladder_10k_all_r100"]["station4_IFT_12pt_T"]["median"]
        self.assertGreater(b4 - b3, 0.007)

    def test_acts_l4_closure_if_present(self) -> None:
        acts_json = TASK1_DIR / "acts_l4_closure.json"
        if not acts_json.exists():
            self.skipTest("acts_l4_closure.json not generated yet")
        d = json.loads(acts_json.read_text())
        self.assertEqual(d["n_rays_fail"], 0)
        self.assertLess(abs(d["summary_r100"]["ppm_acts_vs_rk4_9pt"]["median"]), 50.0)
        self.assertLess(abs(d["summary_r100"]["ppm_acts_vs_green_3pt"]["median"]), 50.0)

    def test_load_skipped_events_formats(self) -> None:
        import tempfile

        payload = {
            "skipped_events": [
                {"dataset_id": "110051", "file_id": "110051_f13", "source_entry": 42},
                {"dsid": "110033", "file_idx": 2, "skip_events": 100, "n_events": 3},
                ["110051", "110051_f19", 777],
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "skipped.json"
            p.write_text(json.dumps(payload))
            expected = {
                ("110051", 13, 42),
                ("110033", 2, 100),
                ("110033", 2, 101),
                ("110033", 2, 102),
                ("110051", 19, 777),
            }
            self.assertEqual(load_skipped_t1(p), expected)
            self.assertEqual(load_skipped_t2(p), expected)
            self.assertEqual(load_skipped_t1(Path(td) / "nonexistent.json"), set())


if __name__ == "__main__":
    unittest.main()
