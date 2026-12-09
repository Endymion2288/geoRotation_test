#!/usr/bin/env python3
"""Unit & physics closure tests for Stage 13 Module M2 (Gluckstern / Billoir / GBL CRLB Engine)."""

from __future__ import annotations

import math
from pathlib import Path
import sys
import unittest

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage13_theory import (  # noqa: E402
    B_EFF_ON_AXIS_T,
    C_B_CODATA,
    DEFAULT_CRLB_BIN,
    DEFAULT_FIELD_MAP,
    L_3ST_M,
    MUON_MASS_GEV,
    PRONG_B_3ST_ENERGIES_GEV,
    PRONG_B_4ST_ENERGIES_GEV,
    SIGMA_PITCH_MM,
    SIGMA_PITCH_UM,
    STAGE13_MOMENTUM_GRID_GEV,
    STEREO_ANGLE_RAD,
    Z_IFT_MM,
    Z_PB_CENTER_MM,
    Z_REF_3ST_MM,
    Z_REF_4ST_MM,
    Z_S1_MM,
    Z_S2_MM,
    Z_S3_MM,
    acts_highland_theta0,
    asymmetric_3station_meas_var_k,
    build_paraxial_stereo_system,
    clustered_A_3station,
    compute_waterfall_factors,
    expected_mc_heteroscedastic_crlb,
    g4_block_slice_theta0,
    gluckstern_A_exact,
    gluckstern_A_pdg_approx,
    gluckstern_C_exact,
    highland_theta0,
    level0_ambiguity_band,
    level0_gluckstern,
    level1_3station_faser,
    level1_3station_presets,
    level1_4station_pb_screened,
    max_rel_diff_cov,
    muon_beta,
    run_crlb_engine_self_test,
    solve_billoir_5param,
    solve_gbl_5param,
    solve_huber_white_sandwich,
)


def _faser_tophat_bx(z_mm: float, b_core_T: float = 0.568) -> float:
    """FASERNU-04 3-dipole top-hat B_x(z) [T] in physical FASER frame F."""
    if (-1565.30 <= z_mm <= -65.30) or (137.40 <= z_mm <= 1137.40) or (1337.40 <= z_mm <= 2337.40):
        return -abs(b_core_T)
    return 0.0


def _nominal_wafers(four_station: bool) -> tuple[np.ndarray, np.ndarray]:
    """Return nominal (z_mm, stereo_rad) arrays for 18 (3-st) or 24 (4-st) FASER wafers."""
    centers = [Z_IFT_MM, Z_S1_MM, Z_S2_MM, Z_S3_MM] if four_station else [Z_S1_MM, Z_S2_MM, Z_S3_MM]
    zs: list[float] = []
    alphas: list[float] = []
    for zc in centers:
        for lay_off in (-31.5, 0.0, 31.5):
            for side_idx, side_off in enumerate((-2.25, 2.25)):
                zs.append(zc + lay_off + side_off)
                alphas.append(+STEREO_ANGLE_RAD if side_idx == 0 else -STEREO_ANGLE_RAD)
    return np.asarray(zs, dtype=np.float64), np.asarray(alphas, dtype=np.float64)


class TestStage13TheoryAndCRLB(unittest.TestCase):
    def test_constants_and_units(self) -> None:
        self.assertAlmostEqual(C_B_CODATA, 0.299792458, places=12)
        self.assertAlmostEqual(SIGMA_PITCH_UM, 80.0 / math.sqrt(12.0), places=12)
        self.assertAlmostEqual(SIGMA_PITCH_MM, SIGMA_PITCH_UM * 1.0e-3, places=15)
        self.assertAlmostEqual(L_3ST_M, 2.380, places=9)
        self.assertLess(muon_beta(1.0), 1.0)
        self.assertAlmostEqual(
            muon_beta(10.0), 10.0 / math.sqrt(100.0 + MUON_MASS_GEV ** 2), places=15
        )
        # All Prong B energies must be explicitly present in the 40-point grid
        self.assertEqual(len(STAGE13_MOMENTUM_GRID_GEV), 40)
        grid_set = set(STAGE13_MOMENTUM_GRID_GEV)
        for p in PRONG_B_3ST_ENERGIES_GEV:
            self.assertIn(p, grid_set)
        for p in PRONG_B_4ST_ENERGIES_GEV:
            self.assertIn(p, grid_set)

    def test_highland_and_g4_block_additivity(self) -> None:
        # Verify ACTS v32.0.2 formula matches PDG 2024 Lynch-Dahl with beta^2 in log
        x_val = 0.025
        p_val = 50.0
        beta = muon_beta(p_val)
        expected = (0.0136 / (beta * p_val)) * math.sqrt(x_val) * (
            1.0 + 0.038 * math.log(x_val / (beta * beta))
        )
        self.assertAlmostEqual(acts_highland_theta0(x_val, p_val), expected, places=15)
        self.assertAlmostEqual(highland_theta0(x_val, p_val), expected, places=15)
        # Zero/negative thickness -> 0
        self.assertEqual(acts_highland_theta0(0.0, 100.0), 0.0)

        # Verify Lynch-Dahl block-level sub-slice additivity: sum_k theta0_k^2 == theta0(X_block)^2
        n_sub = 10
        x_block = 18.046
        var_sum = sum(
            g4_block_slice_theta0(x_block / n_sub, x_block, 100.0) ** 2 for _ in range(n_sub)
        )
        var_whole = acts_highland_theta0(x_block, 100.0) ** 2
        self.assertAlmostEqual(var_sum, var_whole, places=15)

    def test_exact_gluckstern_A_and_C_rational_coefficients(self) -> None:
        # Exact A_M rational table verified in Phase 1 (#6)
        self.assertAlmostEqual(gluckstern_A_exact(3), 96.0, places=12)
        self.assertAlmostEqual(gluckstern_A_exact(4), 81.0, places=12)
        self.assertAlmostEqual(gluckstern_A_exact(9), 4096.0 / 77.0, places=12)
        self.assertAlmostEqual(gluckstern_A_exact(18), 4913.0 / 152.0, places=12)
        self.assertAlmostEqual(gluckstern_A_exact(24), 36501.0 / 1430.0, places=12)
        # PDG 720/(M+4) vs Gluckstern 720/(N+5) with N=M-1
        self.assertAlmostEqual(gluckstern_A_pdg_approx(18), 720.0 / 22.0, places=12)

        # Exact C_M^{OLS} and C_M^{KF} Brownian coefficients
        c3_ols, c3_kf = gluckstern_C_exact(3)
        self.assertAlmostEqual(c3_ols, 4.0 / 3.0, places=12)
        self.assertAlmostEqual(c3_kf, 4.0 / 3.0, places=12)

        c4_ols, c4_kf = gluckstern_C_exact(4)
        self.assertAlmostEqual(c4_ols, 5.0 / 4.0, places=12)
        self.assertAlmostEqual(c4_kf, 5.0 / 4.0, places=12)

        c9_ols, c9_kf = gluckstern_C_exact(9)
        self.assertAlmostEqual(c9_ols, 6320.0 / 4851.0, places=12)
        self.assertAlmostEqual(c9_kf, 97.0 / 90.0, places=12)

        c18_ols, c18_kf = gluckstern_C_exact(18)
        self.assertAlmostEqual(c18_ols, 391.0 / 288.0, places=12)
        self.assertAlmostEqual(c18_kf, 1.0351557318, places=8)

        c24_ols, c24_kf = gluckstern_C_exact(24)
        self.assertAlmostEqual(c24_ols, 4715.0 / 3432.0, places=12)
        self.assertLess(c24_kf, c18_kf)

        # Large-M asymptotes: C_inf^{OLS} -> 10/7, C_inf^{KF} -> 1.000
        c200_ols, c200_kf = gluckstern_C_exact(200)
        self.assertAlmostEqual(c200_ols, 10.0 / 7.0, delta=0.01)
        self.assertAlmostEqual(c200_kf, 1.0, delta=0.005)

    def test_level0_ambiguity_band_and_canonical_anchor(self) -> None:
        p = np.array([20.0, 100.0, 1000.0, 5000.0])
        band = level0_ambiguity_band(p)
        # Strict ordering L0-lo < L0-std < L0-hi across all momenta
        self.assertTrue(np.all(band["L0-lo"]["delta_total"] < band["L0-std"]["delta_total"]))
        self.assertTrue(np.all(band["L0-std"]["delta_total"] < band["L0-hi"]["delta_total"]))
        # Canonical L0-std measurement term at 1 TeV == 19.91% (roadmap §1.2)
        l0_1tev = level0_gluckstern(1000.0, M=18, B_T=0.55, L_m=2.00, X_over_X0=0.114)
        self.assertAlmostEqual(l0_1tev["delta_meas"], 0.19913, delta=2.0e-4)

    def test_level1_3station_clustered_and_asymmetric_formulas(self) -> None:
        # A_3st(18) = 288/18 = 16.0; optimal (1/4,1/2,1/4) = 256/18
        self.assertAlmostEqual(clustered_A_3station(18), 16.0, places=12)
        self.assertAlmostEqual(
            clustered_A_3station(18, weights=(0.25, 0.50, 0.25)), 256.0 / 18.0, places=12
        )
        # Clustering beats 18-plane uniform by sqrt(16 / A_18) = 0.70357
        ratio_clust = math.sqrt(clustered_A_3station(18) / gluckstern_A_exact(18))
        self.assertAlmostEqual(ratio_clust, 0.70357, delta=1.0e-4)

        # Asymmetric 3-station formula reduces identically to equal 3-station when L1=L2, m1=m2=m3=6
        sig_y = SIGMA_PITCH_MM * 1.0e-3 / math.cos(STEREO_ANGLE_RAD)
        var_k_asym = asymmetric_3station_meas_var_k(1.19, 1.19, 6, 6, 6, sig_y)
        sigma_qop_asym = math.sqrt(var_k_asym) / (C_B_CODATA * B_EFF_ON_AXIS_T)
        l1_ref = level1_3station_faser(1000.0, B_eff_T=B_EFF_ON_AXIS_T)
        self.assertAlmostEqual(1000.0 * sigma_qop_asym, l1_ref["delta_meas"], places=12)

        # Level-1 measurement slope at 1 TeV (~11.48%) and S2 MS presets
        self.assertAlmostEqual(l1_ref["delta_meas"], 0.11483, delta=2.0e-4)
        presets = level1_3station_presets(100.0)
        self.assertAlmostEqual(presets["L1-clean"]["delta_ms_s2"], 0.01066, delta=5.0e-4)
        self.assertLess(presets["L1-clean"]["delta_ms"], presets["L1-overlap"]["delta_ms"])
        self.assertLess(presets["L1-overlap"]["delta_ms"], presets["L1-aperture"]["delta_ms"])

    def test_billoir_uniform_M18_exact_gluckstern_limit(self) -> None:
        # Uniform B, zero MS, M=18 equally spaced balanced (+alpha, -alpha) stereo doublets
        # Decouples (x0, tx) identically from (y0, ty, kappa) -> exact A_18 / (2 cos^2(alpha))
        M = 18
        B0 = 0.55
        z_m = np.repeat(np.linspace(0.0, 2380.0, M), 2)
        a_m = np.tile([+STEREO_ANGLE_RAD, -STEREO_ANGLE_RAD], M)
        H, J, th = build_paraxial_stereo_system(
            z_m, a_m, z_ref_mm=0.0, bx_fn=lambda _: -B0
        )
        sig = np.full(2 * M, SIGMA_PITCH_MM)
        cov_b = solve_billoir_5param(H, sig, J, th)
        cov_g = solve_gbl_5param(H, sig, J, th)
        self.assertLess(max_rel_diff_cov(cov_b, cov_g), 1.0e-12)

        sigma_qop_num = math.sqrt(cov_b[4, 4])
        sigma_plane_m = (SIGMA_PITCH_MM * 1.0e-3) / (math.sqrt(2.0) * math.cos(STEREO_ANGLE_RAD))
        sigma_qop_exact = (
            sigma_plane_m / (C_B_CODATA * B0 * (2.380 ** 2))
            * math.sqrt(gluckstern_A_exact(M))
        )
        rel_err = abs(sigma_qop_num - sigma_qop_exact) / sigma_qop_exact
        self.assertLess(rel_err, 1.0e-10)

    def test_billoir_3station_clustered_meas_and_ms_limits(self) -> None:
        # 1. Pure measurement limit: 6+6+6 planes at z = 0, L/2, L -> exact A_3st = 16.0
        B0 = 0.55
        L_mm = 2380.0
        L_m = 2.380
        zs = [z for z in (0.0, 0.5 * L_mm, L_mm) for _ in range(6)]
        alphas = [+STEREO_ANGLE_RAD if j % 2 == 0 else -STEREO_ANGLE_RAD for _ in range(3) for j in range(6)]
        H, J, th = build_paraxial_stereo_system(zs, alphas, z_ref_mm=0.0, bx_fn=lambda _: -B0)
        sig = np.full(18, SIGMA_PITCH_MM)
        cov = solve_billoir_5param(H, sig, J, th)
        sigma_meas_exact = (4.0 * SIGMA_PITCH_MM * 1.0e-3) / (
            C_B_CODATA * B0 * L_m * L_m * math.cos(STEREO_ANGLE_RAD)
        )
        self.assertLess(abs(math.sqrt(cov[4, 4]) - sigma_meas_exact) / sigma_meas_exact, 1.0e-10)

        # 2. Pure S2-localized MS limit (tiny sigma_y -> 0): exact C_3st = 4/3 -> 2*theta_S2/(c_B*B*L)
        p_ms = 50.0
        th_s2 = acts_highland_theta0(0.025, p_ms)
        H_ms, J_ms, th_ms = build_paraxial_stereo_system(
            zs, alphas, z_ref_mm=0.0, bx_fn=lambda _: -B0,
            z_scat_mm=[0.5 * L_mm], theta0_rad=[th_s2],
        )
        sig_tiny = np.full(18, 1.0e-5)  # 10 nm -> well-conditioned pure MS limit
        cov_ms = solve_gbl_5param(H_ms, sig_tiny, J_ms, th_ms)
        sigma_ms_exact = (2.0 * th_s2) / (C_B_CODATA * B0 * L_m)
        self.assertLess(abs(math.sqrt(cov_ms[4, 4]) - sigma_ms_exact) / sigma_ms_exact, 1.0e-7)

    def test_gbl_continuous_MS_limit_matches_drasal_riegler_C_KF(self) -> None:
        # M=40 balanced stereo doublets in continuous MS -> GBL closes against exact C_40^{KF}
        M = 40
        B0 = 0.55
        L_mm = 2380.0
        L_m = 2.380
        p_ms = 50.0
        th_tot = acts_highland_theta0(0.05, p_ms)
        z_m = np.repeat(np.linspace(0.0, L_mm, M), 2)
        a_m = np.tile([+STEREO_ANGLE_RAD, -STEREO_ANGLE_RAD], M)
        n_scat = 160
        z_sc = L_mm * (np.arange(n_scat) + 0.5) / n_scat
        th_sc = np.full(n_scat, th_tot / math.sqrt(n_scat))
        H, J, th = build_paraxial_stereo_system(
            z_m, a_m, z_ref_mm=0.0, bx_fn=lambda _: -B0, z_scat_mm=z_sc, theta0_rad=th_sc
        )
        sig_tiny = np.full(2 * M, 1.0e-4)
        cov_gbl = solve_gbl_5param(H, sig_tiny, J, th)
        _, c_kf = gluckstern_C_exact(M)
        sigma_exact = (th_tot / (C_B_CODATA * B0 * L_m)) * math.sqrt(c_kf)
        rel_err = abs(math.sqrt(cov_gbl[4, 4]) - sigma_exact) / sigma_exact
        self.assertLess(rel_err, 5.0e-3)

    def test_dense_billoir_vs_sparse_gbl_closure_3st_and_4st_18X0_pb(self) -> None:
        for four_st in (False, True):
            z_w, a_w = _nominal_wafers(four_st)
            z_ref = Z_REF_4ST_MM if four_st else Z_REF_3ST_MM
            sig = np.full(len(z_w), SIGMA_PITCH_MM)
            for p in (10.0, 100.0, 1000.0, 5000.0):
                z_sc = [9.3575, 40.8575, 72.3575, 1199.3575, 1230.8575, 1262.3575,
                        2389.3575, 2420.8575, 2452.3575]
                x0_sc = [0.028, 0.009, 0.009, 0.008, 0.009, 0.009, 0.008, 0.009, 0.009]
                if four_st:
                    z_sc = [-1885.1075, -1853.6075, -1822.1075] + z_sc
                    x0_sc = [0.008, 0.009, 17.984] + x0_sc
                th_sc = [acts_highland_theta0(x, p) for x in x0_sc]
                H, J, th = build_paraxial_stereo_system(
                    z_w, a_w, z_ref_mm=z_ref, bx_fn=_faser_tophat_bx,
                    z_scat_mm=z_sc, theta0_rad=th_sc,
                )
                cov_b = solve_billoir_5param(H, sig, J, th)
                cov_g = solve_gbl_5param(H, sig, J, th)
                rel = max_rel_diff_cov(cov_b, cov_g)
                self.assertLess(
                    rel, 1.0e-10,
                    f"Billoir vs GBL mismatch ({rel:.3e}) at four_st={four_st}, p={p} GeV",
                )

    def test_low_station_stub_and_s2s3_billoir_vs_gbl_conditioning(self) -> None:
        # Regression test for S13-B3 wrapup finding: 6-hit S3 stub (uniqV=[29]) and 12-hit S2+S3
        # track (uniqV=[27,29]) at 15 GeV must keep Billoir vs GBL < 1e-12 when anchored at
        # firstHitZ - 1 mm with strictly interior scatterers (z_min_meas < z_k < z_max_meas).
        z_3st, a_3st = _nominal_wafers(four_station=False)
        sc_z_all = [9.3575, 40.8575, 72.3575, 1199.3575, 1230.8575, 1262.3575,
                    2389.3575, 2420.8575, 2452.3575]
        sc_x_all = [0.028, 0.009, 0.009, 0.008, 0.009, 0.009, 0.008, 0.009, 0.009]
        p = 15.0
        th_all = [acts_highland_theta0(x, p) for x in sc_x_all]

        # Realistic Halbach fringe field at Station 3 (FaserFieldTable_v2.root: bx_S3 ~ -0.0768 T)
        def _faser_with_s3_fringe(z_mm: float) -> float:
            b = _faser_tophat_bx(z_mm)
            return b if b != 0.0 else (-0.0768 if z_mm > 2337.4 else -0.130)

        # 6-hit single-station Station-3 stub (wafers 12..17) and 12-hit S2+S3 track (wafers 6..17)
        for label, sl in [("s3_stub_6hit", slice(12, 18)), ("s2s3_12hit", slice(6, 18))]:
            zs = z_3st[sl]
            alphas = a_3st[sl]
            z_ref = float(np.min(zs)) - 1.0
            H, J, th = build_paraxial_stereo_system(
                zs, alphas, z_ref_mm=z_ref, bx_fn=_faser_with_s3_fringe,
                z_scat_mm=sc_z_all, theta0_rad=th_all,
            )
            # Upstream S1 (and S2 for S3 stub) scatterers must be excluded automatically
            self.assertEqual(len(th), 2 if label == "s3_stub_6hit" else 5)
            sig = np.full(len(zs), SIGMA_PITCH_MM)
            cov_b = solve_billoir_5param(H, sig, J, th)
            cov_g = solve_gbl_5param(H, sig, J, th)
            rel = max_rel_diff_cov(cov_b, cov_g)
            self.assertLess(rel, 1.0e-12, f"{label} Billoir vs GBL rel={rel:.3e}")

    def test_huber_white_sandwich_identities_and_gauss_markov(self) -> None:
        z_w, a_w = _nominal_wafers(four_station=False)
        p = 2000.0
        th_sc = [acts_highland_theta0(0.025, p)]
        H, J, th = build_paraxial_stereo_system(
            z_w, a_w, z_ref_mm=Z_REF_3ST_MM, bx_fn=_faser_tophat_bx,
            z_scat_mm=[Z_S2_MM], theta0_rad=th_sc,
        )
        sig_kf = np.full(18, SIGMA_PITCH_MM)

        # 1. Exact reduction to CRLB when R_true == R_KF
        cov_2a = solve_billoir_5param(H, sig_kf, J, th)
        cov_sand_eq = solve_huber_white_sandwich(H, sig_kf, J, th, sig_kf)
        self.assertLess(max_rel_diff_cov(cov_2a, cov_sand_eq), 1.0e-12)

        # 2. Gauss-Markov optimality: sigma_CRLB(R_true) < sigma_sandwich(R_KF, R_true) < sigma_CRLB(R_KF)
        sig_het = np.array(
            [0.0125 if (i % 4 == 0) else (0.0280 if (i % 9 == 0) else 0.0215) for i in range(18)]
        )
        cov_opt = solve_billoir_5param(H, sig_het, J, th)
        cov_sand = solve_huber_white_sandwich(H, sig_kf, J, th, sig_het)
        s_opt = math.sqrt(cov_opt[4, 4])
        s_sand = math.sqrt(cov_sand[4, 4])
        s_2a = math.sqrt(cov_2a[4, 4])
        self.assertLess(s_opt, s_sand)
        self.assertLess(s_sand, s_2a)

        # 3. Uniform smaller hit error (17 um) at 50 TeV (pure meas limit): sandwich/2a == 17/23.094
        H_hi, J_hi, th_hi = build_paraxial_stereo_system(
            z_w, a_w, z_ref_mm=Z_REF_3ST_MM, bx_fn=_faser_tophat_bx
        )
        sig_17 = np.full(18, 0.017)
        c2a_hi = solve_billoir_5param(H_hi, sig_kf, J_hi, th_hi)
        csand_hi = solve_huber_white_sandwich(H_hi, sig_kf, J_hi, th_hi, sig_17)
        self.assertAlmostEqual(
            math.sqrt(csand_hi[4, 4] / c2a_hi[4, 4]), 17.0 / SIGMA_PITCH_UM, places=10
        )

        # 4. Material-misspecified Huber-White sandwich (J_true != J_kf):
        #    ACTS KF places 17.984 X0 Pb at z=-1822.1075 mm (vol=2, lay=6, app=1),
        #    while true G4 places 100 mm Pb (18.046 X0) at z=-1694.65 mm (10 slices).
        #    By Gauss-Markov optimality, optimal CRLB(V_true) < sandwich(V_KF, V_true)!
        z_4st, a_4st = _nominal_wafers(four_station=True)
        p_pb = 300.0
        th_s2_300 = acts_highland_theta0(0.025, p_pb)
        th_pb_acts = acts_highland_theta0(17.984, p_pb)
        th_pb_g4 = acts_highland_theta0(18.046, p_pb)
        H_kf, J_kf, th_kf = build_paraxial_stereo_system(
            z_4st, a_4st, z_ref_mm=Z_REF_4ST_MM, bx_fn=_faser_tophat_bx,
            z_scat_mm=[-1822.1075, Z_S2_MM], theta0_rad=[th_pb_acts, th_s2_300],
        )
        z_pb_slices = list(np.linspace(Z_PB_CENTER_MM - 45.0, Z_PB_CENTER_MM + 45.0, 10))
        th_pb_slices = [th_pb_g4 / math.sqrt(10.0)] * 10
        H_true, J_true, th_true = build_paraxial_stereo_system(
            z_4st, a_4st, z_ref_mm=Z_REF_4ST_MM, bx_fn=_faser_tophat_bx,
            z_scat_mm=z_pb_slices + [Z_S2_MM], theta0_rad=th_pb_slices + [th_s2_300],
        )
        np.testing.assert_allclose(H_kf, H_true, rtol=1.0e-12, atol=1.0e-12)
        sig_kf_24 = np.full(24, SIGMA_PITCH_MM)
        sig_true_24 = np.full(24, 0.018)
        cov_opt_g4 = solve_billoir_5param(H_true, sig_true_24, J_true, th_true)
        cov_sand_mis = solve_huber_white_sandwich(
            H_kf, sig_kf_24, J_kf, th_kf, sig_true_24, J_true=J_true, theta0_true_rad=th_true
        )
        self.assertLess(math.sqrt(cov_opt_g4[4, 4]), math.sqrt(cov_sand_mis[4, 4]))

    def test_mc_heteroscedastic_width_avoids_matrix_jensen_underestimate(self) -> None:
        # Regression test for Bug 3 (#125/#126): using FASER's actual measured cluster-width
        # fractions (f1=0.9363, f2=0.0553, f3=0.0084) and core widths (22.24, 1.626, 94.70 um)
        # at p = 2000 GeV on 18 wafers:
        #   - Naive harmonic-mean sigma_opt (~6.62 um on ALL 18 wafers) violates Matrix Jensen
        #     E[F^-1] >> (E[F])^-1, giving a bogus ~0.067 delta_qop (3.2x underestimate!).
        #   - Exact per-wafer MC expectation gives delta_qop ~ 0.19-0.22 and strictly obeys
        #     L2b_width <= L2b_sandwich (Gauss-Markov).
        z_w, a_w = _nominal_wafers(four_station=False)
        p = 2000.0
        th_s2 = acts_highland_theta0(0.025, p)
        H, J, th = build_paraxial_stereo_system(
            z_w, a_w, z_ref_mm=Z_REF_3ST_MM, bx_fn=_faser_tophat_bx,
            z_scat_mm=[Z_S2_MM], theta0_rad=[th_s2],
        )
        sig_by_w = (22.240135, 1.626052, 94.703578)
        fracs = (0.936275, 0.055321, 0.008404)

        mc_res = expected_mc_heteroscedastic_crlb(
            H, J, th, sigma_by_width_um=sig_by_w, width_fractions=fracs, n_mc=256, seed=20261209
        )
        delta_mc_width = p * mc_res["sigma_2b_width_qop"]
        delta_mc_sand = p * mc_res["sigma_2b_sandwich_qop"]

        # Naive harmonic-mean proxy (broken Matrix Jensen bound)
        eff_inv_var = sum(f / (s * s) for f, s in zip(fracs, sig_by_w))
        sig_harm_mm = (1.0 / math.sqrt(eff_inv_var)) * 1.0e-3
        cov_harm = solve_billoir_5param(H, np.full(18, sig_harm_mm), J, th)
        delta_harm = p * math.sqrt(cov_harm[4, 4])

        # Confirm exact physics range (~0.19-0.22, NOT ~0.067), Jensen separation, and Gauss-Markov
        self.assertGreater(delta_mc_width, 0.18)
        self.assertLess(delta_mc_width, 0.23)
        self.assertLess(delta_harm, 0.5 * delta_mc_width)
        self.assertLessEqual(delta_mc_width, delta_mc_sand)

    def test_four_station_18X0_pb_screening_physics_and_matrix_closure(self) -> None:
        # 1. Analytic 4-station Pb-screened screening behavior:
        #    - Strongly screened at low p (30 GeV: 4st/3st > 0.85, whereas no-Pb is ~0.3-0.5)
        #    - Unlocks full 4.29 m lever arm at 5 TeV (4st/3st < 0.55)
        p_grid = np.array([30.0, 100.0, 1000.0, 5000.0])
        res_pb = level1_4station_pb_screened(p_grid, include_pb=True)
        res_nopb = level1_4station_pb_screened(p_grid, include_pb=False)

        self.assertGreater(res_pb["ratio_4st_over_3st"][0], 0.85)
        self.assertLess(res_nopb["ratio_4st_over_3st"][0], 0.65)
        self.assertLess(res_pb["ratio_4st_over_3st"][-1], 0.55)
        self.assertGreater(res_pb["p_crossover_GeV"], 800.0)
        self.assertLess(res_pb["p_crossover_GeV"], 1500.0)

        # 2. Infinite Pb thickness limit -> converges identically to 3-station
        res_inf_pb = level1_4station_pb_screened(100.0, x_pb_over_x0=1.0e8, include_pb=True)
        self.assertAlmostEqual(res_inf_pb["ratio_4st_over_3st"], 1.0, places=7)

        # 3. Cross-check analytic 4-station Pb-screened formula against 24-wafer 5-param Billoir!
        #    Place 6 wafers at each exact station center (IFT, S1, S2, S3) with thin Pb at Z_PB_CENTER
        z_4st = [z for z in (Z_IFT_MM, Z_S1_MM, Z_S2_MM, Z_S3_MM) for _ in range(6)]
        a_4st = [+STEREO_ANGLE_RAD if j % 2 == 0 else -STEREO_ANGLE_RAD for _ in range(4) for j in range(6)]
        for p in (50.0, 500.0, 3000.0):
            # 10-slice 100 mm Pb wall matching d_eff = sqrt(d0^2 + t^2/12) + S2 scatterer
            th_pb = acts_highland_theta0(18.046, p)
            th_s2 = acts_highland_theta0(0.0241, p)
            z_pb_slices = np.linspace(Z_PB_CENTER_MM - 45.0, Z_PB_CENTER_MM + 45.0, 10)
            z_sc = list(z_pb_slices) + [Z_S2_MM]
            th_sc = [th_pb / math.sqrt(10.0)] * 10 + [th_s2]
            H, J, th = build_paraxial_stereo_system(
                z_4st, a_4st, z_ref_mm=Z_REF_4ST_MM, bx_fn=_faser_tophat_bx,
                z_scat_mm=z_sc, theta0_rad=th_sc,
            )
            cov_b = solve_billoir_5param(H, np.full(24, SIGMA_PITCH_MM), J, th)
            delta_billoir = p * math.sqrt(cov_b[4, 4])
            delta_analytic = level1_4station_pb_screened(p, x_pb_over_x0=18.046, x_s2_over_x0=0.0241)["delta_4st"]
            # Exact closure (< 0.1% — tiny residual only from 10-slice discrete trapezoid vs continuous t^2/12)
            self.assertLess(abs(delta_billoir - delta_analytic) / delta_analytic, 2.0e-3)

    def test_waterfall_multiplicative_closure(self) -> None:
        stages = [
            ("L0_std", 0.398),
            ("L0_Beff", 0.326),
            ("L1_3st", 0.230),
            ("L2a_ACTS", 0.228),
            ("L2b_global", 0.178),
            ("L2b_sandwich", 0.181),
            ("emp_obs", 0.185),
        ]
        wf = compute_waterfall_factors(2000.0, stages)
        self.assertEqual(len(wf["steps"]), len(stages) - 1)
        self.assertLess(wf["closure_rel_err"], 1.0e-12)
        self.assertAlmostEqual(wf["product_of_factors"], 0.185 / 0.398, places=12)

    def test_compiled_cpp_engine_self_test_when_built(self) -> None:
        if not DEFAULT_CRLB_BIN.exists():
            self.skipTest(
                f"Compiled C++ binary not present yet (gated on RU-02 review): {DEFAULT_CRLB_BIN}"
            )
        field = DEFAULT_FIELD_MAP if DEFAULT_FIELD_MAP.exists() else None
        try:
            out = run_crlb_engine_self_test(bin_path=DEFAULT_CRLB_BIN, field_map=field)
        except RuntimeError as exc:
            if "error while loading shared libraries" in str(exc):
                self.skipTest(
                    "Athena 24.0.41 runtime libraries (LD_LIBRARY_PATH) not active in this shell"
                )
            raise
        self.assertEqual(out["returncode"], 0)


if __name__ == "__main__":
    unittest.main()
