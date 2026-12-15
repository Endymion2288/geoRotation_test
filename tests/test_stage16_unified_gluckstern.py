#!/usr/bin/env python3
"""Unit tests for Stage 16 Unit 1: Unified Geometry-Aware Gluckstern Theory Engine."""

from __future__ import annotations

import array
import json
import math
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import warnings
from pathlib import Path

import numpy as np

from analysis import stage16_unified_gluckstern as ug


AUDIT_P_GEV = (10.0, 25.0, 60.0, 100.0, 300.0, 500.0, 1000.0, 2000.0, 3500.0, 5000.0)

# #541 Section 3 verification table values (in percent -> converted to fraction below)
REF_3ST_X2161_PCT = (1.071, 1.103, 1.268, 1.566, 3.605, 5.838, 11.529, 22.984, 40.193, 57.409)
REF_3ST_X2414_PCT = (1.130, 1.161, 1.319, 1.607, 3.623, 5.849, 11.535, 22.987, 40.195, 57.410)
REF_4ST_NOTRIG_X2161_PCT = (0.993, 1.015, 1.118, 1.272, 1.842, 2.288, 3.576, 6.518, 11.138, 15.815)
REF_4ST_TRIG_X2161_PCT = (1.003, 1.025, 1.135, 1.300, 1.917, 2.366, 3.633, 6.551, 11.158, 15.829)

# #541 Section 2 explicit rational coefficients for x_st = 0.02414, +Trigger
REF_SEC2_A3 = 1.31786e-8
REF_SEC2_B3 = 1.26238e-4
REF_SEC2_A4 = 9.88678e-10
REF_SEC2_B4 = 3.73466e-4
REF_SEC2_C4 = 3.37601
REF_SEC2_D4 = 30771.9


class TestStage16UnifiedGluckstern(unittest.TestCase):
    def test_geometry_constants_and_design_matrix_sufficiency(self) -> None:
        self.assertAlmostEqual(ug.L1_M, 1.90755, places=12)
        self.assertAlmostEqual(ug.L2_M, 1.19000, places=12)
        self.assertAlmostEqual(ug.L3_M, 1.19000, places=12)
        self.assertAlmostEqual(ug.SIGMA_ST_M, 9.42998e-6, delta=5.0e-11)

        T = ug.build_design_matrix_T()
        self.assertEqual(T.shape, (2, 4))
        ones = np.ones(4, dtype=np.float64)
        z_vec = np.asarray(ug.Z_STATIONS_M, dtype=np.float64)
        np.testing.assert_allclose(T @ ones, np.zeros(2), atol=1e-15)
        np.testing.assert_allclose(T @ z_vec, np.zeros(2), atol=1e-15)
        self.assertEqual(np.linalg.matrix_rank(T), 2)

        R = ug.build_measurement_covariance_R()
        self.assertAlmostEqual(R[0, 0], 2.52815e-10, delta=5.0e-15)
        self.assertAlmostEqual(R[1, 1], 3.76772e-10, delta=5.0e-15)
        self.assertAlmostEqual(R[0, 1], -2.27560e-10, delta=5.0e-15)
        self.assertAlmostEqual(R[0, 1], R[1, 0], places=20)
        rho_R = R[0, 1] / math.sqrt(R[0, 0] * R[1, 1])
        self.assertAlmostEqual(rho_R, -0.7373, delta=1.0e-4)

    def test_matrix_blue_matches_closed_form_to_machine_precision(self) -> None:
        p_dense = np.geomspace(10.0, 5000.0, 120)
        for x_st in (ug.X_OVER_X0_STATION, ug.X_OVER_X0_STATION_NONOVERLAP):
            for include_trigger in (True, False):
                res = ug.evaluate_unified_gluckstern(
                    p_dense,
                    x_over_x0_station=x_st,
                    include_trigger=include_trigger,
                )
                c = res["coeffs"]
                d4_closed = res["delta_4st"]
                d4_mat = ug.delta_4st_matrix_blue(p_dense, c["R"], c["Q"], (c["h1"], c["h2"]))
                rel_err = np.abs(d4_closed - d4_mat) / d4_mat
                self.assertLess(float(np.max(rel_err)), 1.0e-13)
                self.assertLess(c["max_matrix_vs_closed_rel_diff"], 1.0e-13)

                # Scalar path matches array path exactly
                res_scalar = ug.evaluate_unified_gluckstern(
                    1000.0,
                    x_over_x0_station=x_st,
                    include_trigger=include_trigger,
                )
                d4_scalar_mat = ug.delta_4st_matrix_blue(1000.0, c["R"], c["Q"], (c["h1"], c["h2"]))
                self.assertIsInstance(res_scalar["delta_4st"], float)
                self.assertLess(abs(res_scalar["delta_4st"] - d4_scalar_mat) / d4_scalar_mat, 1.0e-13)

    def test_right_hand_rule_sign_and_h_sign_invariance(self) -> None:
        R = ug.build_measurement_covariance_R()
        Q, _ = ug.build_scattering_covariance_Q()
        h = np.array([ug.H1_GEV, ug.H2_GEV], dtype=np.float64)

        # Positive charge (mu+, kappa > 0) bends toward -y_F in B_x < 0 => D = -h * kappa < 0
        for p_true, q_true in ((100.0, +1.0), (100.0, -1.0), (2000.0, +1.0), (2000.0, -1.0)):
            kappa_true = q_true / p_true
            D_noiseless = -h * kappa_true
            kappa_hat = ug.blue_kappa_estimator(D_noiseless, p_true, R, Q, h)
            self.assertAlmostEqual(kappa_hat, kappa_true, delta=1e-15 * abs(kappa_true))

        # Flipping h -> -h leaves delta_3st, delta_4st, and all coefficients invariant
        p_grid = np.array(AUDIT_P_GEV, dtype=np.float64)
        res_pos = ug.evaluate_unified_gluckstern(p_grid, h1_gev=+ug.H1_GEV, h2_gev=+ug.H2_GEV)
        res_neg = ug.evaluate_unified_gluckstern(p_grid, h1_gev=-ug.H1_GEV, h2_gev=-ug.H2_GEV)
        np.testing.assert_allclose(res_pos["delta_3st"], res_neg["delta_3st"], rtol=1e-15, atol=0.0)
        np.testing.assert_allclose(res_pos["delta_4st"], res_neg["delta_4st"], rtol=1e-15, atol=0.0)

    def test_equal_spacing_uniform_field_recovers_exact_A_3st_288_over_M(self) -> None:
        L_total = 2.38
        B0 = 0.55
        sigma_hit = 23.09401076758503e-6  # 80 um / sqrt(12)
        z_eq = (-1.5 * L_total, 0.0, 0.5 * L_total, L_total)
        # Uniform field B(z) = B0 -> h_2 = c_B * B0 * integral K_2(z) dz = 0.5 * c_B * B0 * L_total
        h2_unif = 0.5 * ug.C_B_CODATA * B0 * L_total
        h1_unif = 0.5 * ug.C_B_CODATA * B0 * ((z_eq[1] - z_eq[0]) + (z_eq[2] - z_eq[1]))

        for M in (6, 12, 18, 24, 30):
            planes_per_station = M / 3.0
            sigma_st = sigma_hit / math.sqrt(planes_per_station)
            res = ug.evaluate_unified_gluckstern(
                1000.0,
                z_stations_m=z_eq,
                sigma_st_m=sigma_st,
                h1_gev=h1_unif,
                h2_gev=h2_unif,
                x_over_x0_station=0.0,
                include_trigger=False,
                include_pb=False,
                include_air=False,
            )
            a3 = res["coeffs"]["a3"]
            A_3st_recovered = a3 * ((ug.C_B_CODATA * B0 * (L_total ** 2)) / sigma_hit) ** 2
            self.assertAlmostEqual(A_3st_recovered, 288.0 / M, delta=1.0e-12)
            if M == 18:
                self.assertAlmostEqual(A_3st_recovered, 16.0, delta=1.0e-12)

    def test_physical_limits_and_strict_4st_improvement(self) -> None:
        p_grid = np.array(AUDIT_P_GEV, dtype=np.float64)
        base = ug.evaluate_unified_gluckstern(p_grid)
        c = base["coeffs"]

        # 1. lambda_Pb -> inf => delta_4st -> delta_3st
        res_inf_pb = ug.evaluate_unified_gluckstern(p_grid, lambda_pb_gev_override=1.0e8)
        np.testing.assert_allclose(
            res_inf_pb["delta_4st"],
            res_inf_pb["delta_3st"],
            rtol=1.0e-10,
            atol=0.0,
        )

        # 2. p -> 0 limits: delta_3st -> sqrt(b3), delta_4st -> sqrt(c4 / d4)
        p_tiny = 1.0e-4
        res_low = ug.evaluate_unified_gluckstern(p_tiny)
        self.assertAlmostEqual(res_low["delta_3st"], math.sqrt(c["b3"]), delta=1.0e-10)
        self.assertAlmostEqual(res_low["delta_4st"], math.sqrt(c["c4"] / c["d4"]), delta=1.0e-10)

        # 3. p -> inf limits: delta_3st / p -> sqrt(a3), delta_4st / p -> sqrt(a4)
        p_huge = 1.0e9
        res_high = ug.evaluate_unified_gluckstern(p_huge)
        self.assertAlmostEqual(res_high["delta_3st"] / p_huge, math.sqrt(c["a3"]), delta=1.0e-13)
        self.assertAlmostEqual(res_high["delta_4st"] / p_huge, math.sqrt(c["a4"]), delta=1.0e-13)

        # 4. Strict inequality delta_4st(p) < delta_3st(p) for all p > 0
        p_wide = np.geomspace(1.0e-3, 1.0e6, 200)
        res_wide = ug.evaluate_unified_gluckstern(p_wide)
        self.assertTrue(np.all(res_wide["delta_4st"] < res_wide["delta_3st"]))
        self.assertTrue(np.all(res_wide["misid_4st"] <= res_wide["misid_3st"]))

        # 5. Trigger ablation affects 4ST only (reduces Q_11 -> lowers delta_4st), 3ST unchanged
        res_notrig = ug.evaluate_unified_gluckstern(p_grid, include_trigger=False)
        np.testing.assert_allclose(res_notrig["delta_3st"], base["delta_3st"], rtol=0.0, atol=1e-15)
        self.assertTrue(np.all(res_notrig["delta_4st"] < base["delta_4st"]))

    def test_misid_gauss_prob_behaviour_and_stability(self) -> None:
        self.assertEqual(ug.misid_gauss_prob(0.0), 0.0)
        self.assertEqual(ug.misid_gauss_prob(1.0e-12), 0.0)
        self.assertEqual(ug.misid_gauss_prob(float("inf")), 0.5)
        self.assertAlmostEqual(ug.misid_gauss_prob(1.0), 0.5 * math.erfc(1.0 / math.sqrt(2.0)), places=15)

        deltas = np.array([1.0e-6, 0.01, 0.05, 0.10, 0.25, 0.50, 1.0, 5.0], dtype=np.float64)
        probs = ug.misid_gauss_prob(deltas)
        self.assertTrue(np.all(np.isfinite(probs)))
        self.assertTrue(np.all(probs >= 0.0))
        self.assertTrue(np.all(probs <= 0.5))
        self.assertTrue(np.all(np.diff(probs) >= 0.0))

    def test_audit_541_numerical_table_and_coefficients(self) -> None:
        p_arr = np.asarray(AUDIT_P_GEV, dtype=np.float64)

        # x_st = 0.02161 (with Trigger and without Trigger) vs #541 Section 3 table (< 5e-4 rel tol)
        res_2161 = ug.evaluate_unified_gluckstern(
            p_arr, x_over_x0_station=ug.X_OVER_X0_STATION_NONOVERLAP, include_trigger=True
        )
        res_2161_nt = ug.evaluate_unified_gluckstern(
            p_arr, x_over_x0_station=ug.X_OVER_X0_STATION_NONOVERLAP, include_trigger=False
        )
        for p_val, got, ref_pct in zip(AUDIT_P_GEV, res_2161["delta_3st"], REF_3ST_X2161_PCT):
            ref = ref_pct / 100.0
            self.assertLess(abs(got - ref) / ref, 5.0e-4, f"3ST x=0.02161 mismatch at p={p_val}")
        for p_val, got, ref_pct in zip(AUDIT_P_GEV, res_2161_nt["delta_4st"], REF_4ST_NOTRIG_X2161_PCT):
            ref = ref_pct / 100.0
            self.assertLess(abs(got - ref) / ref, 5.0e-4, f"4ST no-Trig x=0.02161 mismatch at p={p_val}")
        for p_val, got, ref_pct in zip(AUDIT_P_GEV, res_2161["delta_4st"], REF_4ST_TRIG_X2161_PCT):
            ref = ref_pct / 100.0
            self.assertLess(abs(got - ref) / ref, 5.0e-4, f"4ST +Trig x=0.02161 mismatch at p={p_val}")

        # x_st = 0.02414 (default active-wafer mean, +Trigger)
        res_2414 = ug.evaluate_unified_gluckstern(
            p_arr, x_over_x0_station=ug.X_OVER_X0_STATION, include_trigger=True
        )
        for p_val, got, ref_pct in zip(AUDIT_P_GEV, res_2414["delta_3st"], REF_3ST_X2414_PCT):
            ref = ref_pct / 100.0
            self.assertLess(abs(got - ref) / ref, 5.0e-4, f"3ST x=0.02414 mismatch at p={p_val}")

        # Verify #541 Section 2 explicit rational coefficients & 4ST curve (< 2e-4 rel tol on 4ST)
        c = res_2414["coeffs"]
        self.assertLess(abs(c["a3"] - REF_SEC2_A3) / REF_SEC2_A3, 5.0e-4)
        self.assertLess(abs(math.sqrt(c["b3"]) - math.sqrt(REF_SEC2_B3)) / math.sqrt(REF_SEC2_B3), 1.0e-3)
        self.assertLess(abs(c["a4"] - REF_SEC2_A4) / REF_SEC2_A4, 1.0e-5)
        self.assertLess(abs(c["b4"] - REF_SEC2_B4) / REF_SEC2_B4, 1.0e-4)
        self.assertLess(abs(c["c4"] - REF_SEC2_C4) / REF_SEC2_C4, 5.0e-4)
        self.assertLess(abs(c["d4"] - REF_SEC2_D4) / REF_SEC2_D4, 1.0e-4)
        self.assertAlmostEqual(100.0 * c["sqrt_b3"], 1.124, delta=0.001)
        self.assertAlmostEqual(c["sqrt_d4_GeV"], 175.4, delta=0.1)
        self.assertAlmostEqual(100.0 * c["sqrt_c4_over_d4"], 1.047, delta=0.001)

        d4_ref_sec2 = ug.delta_4st_closed_form(
            p_arr, REF_SEC2_A4, REF_SEC2_B4, REF_SEC2_C4, REF_SEC2_D4
        )
        for p_val, got, ref in zip(AUDIT_P_GEV, res_2414["delta_4st"], d4_ref_sec2):
            self.assertLess(abs(got - ref) / ref, 2.0e-4, f"4ST +Trig x=0.02414 mismatch at p={p_val}")

    def test_field_map_root_peano_integrals_match_frozen_defaults(self) -> None:
        if not ug.DEFAULT_FIELD_MAP_ROOT.is_file():
            self.skipTest(f"CVMFS field map unavailable: {ug.DEFAULT_FIELD_MAP_ROOT}")
        res_f = ug.compute_peano_field_integrals_from_root(ug.DEFAULT_FIELD_MAP_ROOT)
        self.assertLess(abs(res_f["h1_GeV"] - ug.H1_GEV) / ug.H1_GEV, 1.0e-7)
        self.assertLess(abs(res_f["h2_GeV"] - ug.H2_GEV) / ug.H2_GEV, 1.0e-7)
        self.assertAlmostEqual(res_f["b_eff1_T"], 0.487650, places=5)
        self.assertAlmostEqual(res_f["b_eff2_T"], 0.473958, places=5)
        self.assertLess(res_f["bx_max_T"], 0.0)

        # End-to-end evaluation using live field map matches frozen defaults to < 1e-7
        p_test = np.array([10.0, 100.0, 1000.0, 5000.0], dtype=np.float64)
        res_frozen = ug.evaluate_unified_gluckstern(p_test)
        res_live = ug.evaluate_unified_gluckstern(p_test, field_map_path=ug.DEFAULT_FIELD_MAP_ROOT)
        np.testing.assert_allclose(res_live["delta_3st"], res_frozen["delta_3st"], rtol=1.0e-7)
        np.testing.assert_allclose(res_live["delta_4st"], res_frozen["delta_4st"], rtol=1.0e-7)

    def test_payload_schema_and_cli_atomic_json(self) -> None:
        payload = ug.build_theory_payload()
        self.assertEqual(payload["schema_version"], ug.SCHEMA_VERSION)
        self.assertEqual(len(payload["p_grid_40pt_GeV"]), 40)
        self.assertEqual(len(payload["p_grid_14pt_GeV"]), 14)

        for key in ("theory_3st", "theory_4st"):
            self.assertEqual(len(payload[key]["delta_rel"]), 40)
            self.assertEqual(len(payload[key]["misid_gauss_prob"]), 40)
        for key in ("theory_3st_14pt", "theory_4st_14pt"):
            self.assertEqual(len(payload[key]["delta_rel"]), 14)
            self.assertEqual(len(payload[key]["misid_gauss_prob"]), 14)

        for coeff_key in ("a3", "b3", "a4", "b4", "c4", "d4", "R", "Q", "h1", "h2", "sigma_st_m"):
            self.assertIn(coeff_key, payload["coefficients"])
        self.assertLess(payload["closure"]["max_matrix_vs_closed_rel_diff_40pt"], 1.0e-13)
        self.assertLess(payload["closure"]["max_matrix_vs_closed_rel_diff_14pt"], 1.0e-13)

        # Ensure pure JSON round-trip and CLI execution
        with tempfile.TemporaryDirectory() as tmpdir:
            out_json = Path(tmpdir) / "nested" / "theory_unified_gluckstern.json"
            proc = subprocess.run(
                [sys.executable, str(Path("analysis/stage16_unified_gluckstern.py")), "--output-json", str(out_json)],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertIn("wrote", proc.stdout)
            self.assertTrue(out_json.is_file())
            loaded = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(loaded["p_grid_40pt_GeV"], payload["p_grid_40pt_GeV"])
            self.assertEqual(loaded["theory_4st"]["delta_rel"], payload["theory_4st"]["delta_rel"])

    def test_invalid_momenta_tiny_p_and_empty_inputs(self) -> None:
        base = ug.evaluate_unified_gluckstern(100.0)
        c = base["coeffs"]
        R, Q, h = c["R"], c["Q"], (c["h1"], c["h2"])

        bad_scalars = (0.0, -10.0, float("nan"), float("inf"), float("-inf"))
        for bad in bad_scalars:
            with self.assertRaises(ValueError):
                ug.delta_3st_closed_form(bad, c["a3"], c["b3"])
            with self.assertRaises(ValueError):
                ug.delta_4st_closed_form(bad, c["a4"], c["b4"], c["c4"], c["d4"])
            with self.assertRaises(ValueError):
                ug.delta_4st_matrix_blue(bad, R, Q, h)
            with self.assertRaises(ValueError):
                ug.blue_kappa_estimator((0.0, 0.0), bad, R, Q, h)
            with self.assertRaises(ValueError):
                ug.evaluate_unified_gluckstern(bad)

        bad_arrays = (
            [],
            np.array([], dtype=np.float64),
            [10.0, 0.0],
            [10.0, -5.0],
            [10.0, float("nan")],
            [10.0, float("inf")],
        )
        for arr in bad_arrays:
            with self.assertRaises(ValueError):
                ug.delta_3st_closed_form(arr, c["a3"], c["b3"])
            with self.assertRaises(ValueError):
                ug.delta_4st_closed_form(arr, c["a4"], c["b4"], c["c4"], c["d4"])
            with self.assertRaises(ValueError):
                ug.delta_4st_matrix_blue(arr, R, Q, h)
            with self.assertRaises(ValueError):
                ug.evaluate_unified_gluckstern(arr)

        # Extreme tiny positive momentum p = 1e-200: zero RuntimeWarning and exact sqrt(c4/d4)
        expected_low = math.sqrt(c["c4"] / c["d4"])
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            d4_tiny = ug.delta_4st_closed_form(1.0e-200, c["a4"], c["b4"], c["c4"], c["d4"])
            res_tiny = ug.evaluate_unified_gluckstern(1.0e-200)
            res_mixed = ug.evaluate_unified_gluckstern(
                np.array([1.0e-200, 1.0, 100.0, 1.0e9], dtype=np.float64)
            )
        runtime_warns = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        self.assertEqual(runtime_warns, [], f"Unexpected RuntimeWarnings: {runtime_warns}")
        self.assertTrue(math.isfinite(d4_tiny))
        self.assertAlmostEqual(d4_tiny, expected_low, delta=1.0e-15)
        self.assertAlmostEqual(res_tiny["delta_4st"], expected_low, delta=1.0e-15)
        self.assertLess(res_tiny["coeffs"]["max_matrix_vs_closed_rel_diff"], 1.0e-13)
        self.assertTrue(np.all(np.isfinite(res_mixed["delta_4st"])))
        self.assertAlmostEqual(float(res_mixed["delta_4st"][0]), expected_low, delta=1.0e-15)
        self.assertLess(res_mixed["coeffs"]["max_matrix_vs_closed_rel_diff"], 1.0e-13)

    def test_pyroot_fallback_int16_fieldx_and_single_read_in_payload(self) -> None:
        # 1. Mock PyROOT int16 Short_t buffer fallback (runs even if ROOT is not installed)
        class _FakeTree:
            nmeshx = 2
            nmeshy = 2
            nmeshz = 3
            meshx = array.array("d", [-100.0, 100.0])
            meshy = array.array("d", [-100.0, 100.0])
            meshz = array.array("d", [-2000.0, 0.0, 3000.0])
            bscale = 1.0e-6
            fieldx = array.array("h", [-500] * (2 * 2 * 3))

            def GetEntries(self) -> int:
                return 1

            def GetEntry(self, _idx: int) -> int:
                return 1

        class _FakeTFile:
            def IsZombie(self) -> bool:
                return False

            def Get(self, name: str):
                return _FakeTree() if name == "BFieldMap" else None

            def Close(self) -> None:
                return None

        class _FakeROOT:
            class TFile:
                @staticmethod
                def Open(_path: str, _mode: str):
                    return _FakeTFile()

        with tempfile.TemporaryDirectory() as tmpdir:
            dummy_root = Path(tmpdir) / "dummy_field.root"
            dummy_root.write_bytes(b"ROOT")
            with mock.patch.dict(sys.modules, {"uproot": None, "ROOT": _FakeROOT}):
                mx, my, mz, fx, bscale = ug._load_field_table_arrays(dummy_root)
            self.assertEqual(mx.shape, (2,))
            self.assertEqual(my.shape, (2,))
            self.assertEqual(mz.shape, (3,))
            self.assertEqual(fx.shape, (2, 2, 3))
            self.assertEqual(fx.dtype, np.float64)
            self.assertEqual(bscale, 1.0e-6)
            np.testing.assert_allclose(fx, np.full((2, 2, 3), -500.0, dtype=np.float64))

        # 2. Live PyROOT fallback against FaserFieldTable_v2.root when ROOT is importable
        if ug.DEFAULT_FIELD_MAP_ROOT.is_file():
            try:
                import ROOT  # noqa: F401
                has_root = True
            except ImportError:
                has_root = False
            if has_root:
                with mock.patch.dict(sys.modules, {"uproot": None}):
                    res_pyroot = ug.compute_peano_field_integrals_from_root(ug.DEFAULT_FIELD_MAP_ROOT)
                self.assertLess(abs(res_pyroot["h1_GeV"] - ug.H1_GEV) / ug.H1_GEV, 1.0e-7)
                self.assertLess(abs(res_pyroot["h2_GeV"] - ug.H2_GEV) / ug.H2_GEV, 1.0e-7)

        # 3. build_theory_payload reads field_map_path only once
        if ug.DEFAULT_FIELD_MAP_ROOT.is_file():
            with mock.patch.object(
                ug,
                "compute_peano_field_integrals_from_root",
                wraps=ug.compute_peano_field_integrals_from_root,
            ) as spy:
                payload = ug.build_theory_payload(field_map_path=ug.DEFAULT_FIELD_MAP_ROOT)
            self.assertEqual(spy.call_count, 1)
            self.assertEqual(
                payload["parameters"]["field_map_source"], str(ug.DEFAULT_FIELD_MAP_ROOT)
            )


if __name__ == "__main__":
    unittest.main()
