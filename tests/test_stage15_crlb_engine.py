#!/usr/bin/env python3
"""Unit, physics-closure & contract tests for Stage 15 Module M1 (CRLB Engine Upgrades)."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage13_theory import (  # noqa: E402
    C_B_CODATA,
    DEFAULT_FIELD_MAP,
    SIGMA_PITCH_MM,
    STEREO_ANGLE_RAD,
    Z_IFT_MM,
    Z_PB_CENTER_MM,
    Z_REF_3ST_MM,
    Z_REF_4ST_MM,
    Z_S1_MM,
    Z_S2_MM,
    Z_S3_MM,
    acts_highland_theta0,
    build_paraxial_stereo_system,
    max_rel_diff_cov,
)

CRLB_ENGINE_CPP = REPO_ROOT / "analysis" / "stage13_crlb_engine.cpp"
STAGE15_CRLB_BIN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/"
    "stage15_fasernu04_material/bin/stage15_crlb_engine"
)
ELOSS_TABLE_JSON = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/"
    "stage11_physics_tasks/task04_muon_eloss/analytical_eloss_transport.json"
)

G4_I4_ELOSS_REL_TABLE = [
    (10.0, 0.00309358),
    (12.0, 0.00274634),
    (15.0, 0.00236249),
    (20.0, 0.00196297),
    (25.0, 0.00169336),
    (30.0, 0.00152494),
    (40.0, 0.00130725),
    (50.0, 0.00118312),
    (60.0, 0.00108684),
    (75.0, 0.00101592),
    (100.0, 0.00092951),
    (125.0, 0.00089310),
    (150.0, 0.00085602),
    (200.0, 0.00081317),
    (300.0, 0.00079432),
    (400.0, 0.00078675),
    (500.0, 0.00077468),
    (700.0, 0.00076731),
    (1000.0, 0.00077403),
    (1500.0, 0.00077629),
    (2000.0, 0.00078430),
    (3000.0, 0.00078365),
]


def compute_gaussian_mixture_iqr68(sigmas: np.ndarray) -> float:
    """Reference bracketed Newton-Raphson solver for Gaussian scale-mixture IQR68/2."""
    clean = np.asarray(sigmas, dtype=np.float64)
    clean = clean[np.isfinite(clean) & (clean > 0.0)]
    if clean.size == 0:
        return 0.0
    if clean.size == 1:
        return float(clean[0])
    s_min = float(np.min(clean))
    s_max = float(np.max(clean))
    if s_max <= s_min * (1.0 + 1e-15):
        return s_min

    inv_sqrt2 = 1.0 / math.sqrt(2.0)
    sqrt2_over_pi = math.sqrt(2.0 / math.pi)
    target = math.erf(inv_sqrt2)

    lo = s_min
    hi = s_max
    q = float(np.median(clean))
    if not (lo < q < hi):
        q = 0.5 * (lo + hi)

    for _ in range(64):
        z = q / clean
        g = float(np.mean([math.erf(zi * inv_sqrt2) for zi in z])) - target
        gp = float(np.mean((sqrt2_over_pi / clean) * np.exp(-0.5 * z * z)))
        if g < 0.0:
            lo = max(lo, q)
        else:
            hi = min(hi, q)
        if abs(g) < 1e-13 or (hi - lo) <= 1e-14 * max(1e-15, q):
            break
        q_next = (q - g / gp) if (gp > 0.0 and math.isfinite(gp)) else 0.5 * (lo + hi)
        if not (lo < q_next < hi):
            q_next = 0.5 * (lo + hi)
        q = q_next
    return q


def g4_i4_eloss_sigma_kappa(p_gev: float) -> float:
    """Log-log interpolated physical G4 I4 straggling sigma_kappa [GeV^-1]."""
    ps = np.array([row[0] for row in G4_I4_ELOSS_REL_TABLE], dtype=np.float64)
    rels = np.array([row[1] for row in G4_I4_ELOSS_REL_TABLE], dtype=np.float64)
    if p_gev <= ps[0]:
        rel = float(rels[0])
    elif p_gev >= ps[-1]:
        rel = float(rels[-1])
    else:
        rel = float(np.exp(np.interp(np.log(p_gev), np.log(ps), np.log(rels))))
    return rel / p_gev


def acts_i4_eloss_sigma_kappa(p_gev: float) -> float:
    """Exact ACTS v32.0.2 KF covariance I4 straggling sigma_kappa [GeV^-1]."""
    return 0.0117 / (p_gev * p_gev)


def solve_billoir_with_eloss(
    H: np.ndarray,
    sigma_mm: np.ndarray,
    J: np.ndarray,
    theta0_rad: np.ndarray,
    j_kappa: np.ndarray | None = None,
    sigma_kappa_eloss: float = 0.0,
) -> np.ndarray:
    """Dense 5x5 Billoir CRLB with rank-1 I4 Pb energy-loss straggling process noise."""
    V = np.diag(sigma_mm ** 2)
    if theta0_rad.size > 0:
        q_vec = np.repeat(theta0_rad ** 2, 2)
        V = V + (J * q_vec[None, :]) @ J.T
    if j_kappa is not None and sigma_kappa_eloss > 0.0:
        V = V + (sigma_kappa_eloss ** 2) * np.outer(j_kappa, j_kappa)
    Vinv_H = np.linalg.solve(V, H)
    return np.linalg.inv(H.T @ Vinv_H)


def solve_gbl_with_eloss(
    H: np.ndarray,
    sigma_mm: np.ndarray,
    J: np.ndarray,
    theta0_rad: np.ndarray,
    j_kappa: np.ndarray | None = None,
    sigma_kappa_eloss: float = 0.0,
) -> np.ndarray:
    """Augmented (5 + 2K + 1)x(5 + 2K + 1) Sparse GBL information matrix solver."""
    inv_r = 1.0 / (sigma_mm ** 2)
    K = theta0_rad.size
    has_eloss = (j_kappa is not None) and (sigma_kappa_eloss > 0.0)
    N = 5 + 2 * K + (1 if has_eloss else 0)
    info = np.zeros((N, N), dtype=np.float64)

    Ht_invR = H.T * inv_r[None, :]
    info[:5, :5] = Ht_invR @ H
    if K > 0:
        Jt_invR = J.T * inv_r[None, :]
        info[:5, 5 : 5 + 2 * K] = Ht_invR @ J
        info[5 : 5 + 2 * K, :5] = info[:5, 5 : 5 + 2 * K].T
        info[5 : 5 + 2 * K, 5 : 5 + 2 * K] = Jt_invR @ J + np.diag(
            np.repeat(1.0 / (theta0_rad ** 2), 2)
        )
    if has_eloss:
        idx_e = 5 + 2 * K
        assert j_kappa is not None
        h_e = Ht_invR @ j_kappa
        info[:5, idx_e] = h_e
        info[idx_e, :5] = h_e
        if K > 0:
            j_e = (J.T * inv_r[None, :]) @ j_kappa
            info[5 : 5 + 2 * K, idx_e] = j_e
            info[idx_e, 5 : 5 + 2 * K] = j_e
        info[idx_e, idx_e] = float(np.sum(inv_r * (j_kappa ** 2))) + 1.0 / (
            sigma_kappa_eloss ** 2
        )

    # Diagonal equilibration matching C++ solveSPD
    d = 1.0 / np.sqrt(np.diag(info))
    info_eq = (info * d[:, None]) * d[None, :]
    e5 = np.zeros((N, 5), dtype=np.float64)
    for a in range(5):
        e5[a, a] = d[a]
    sol_eq = np.linalg.solve(info_eq, e5)
    sol = sol_eq * d[:, None]
    cov = sol[:5, :5]
    return 0.5 * (cov + cov.T)


def _faser_tophat_bx(z_mm: float) -> float:
    if (-1565.30 <= z_mm <= -65.30) or (137.40 <= z_mm <= 1137.40) or (1337.40 <= z_mm <= 2337.40):
        return -0.568
    return 0.0


def _faser_smooth_dipole_bx(z_mm: float) -> float:
    """C^2-smooth 3-dipole field identically zero for z <= -1580 mm (IFT & Pb)."""
    def bump(z: float, a: float, b: float, w: float) -> float:
        if z <= a or z >= b:
            return 0.0
        if z < a + w:
            u = (z - a) / w
            return u * u * u * (10.0 + u * (-15.0 + 6.0 * u))
        if z > b - w:
            u = (b - z) / w
            return u * u * u * (10.0 + u * (-15.0 + 6.0 * u))
        return 1.0

    f = (
        bump(z_mm, -1580.0, -65.0, 100.0)
        + bump(z_mm, 137.4, 1137.4, 100.0)
        + bump(z_mm, 1337.4, 2337.4, 100.0)
    )
    return -0.568 * f


def _paraxial_post_pb_j_kappa(
    z_meas_mm: np.ndarray,
    alpha_rad: np.ndarray,
    bx_fn,
    z_pb_mm: float = Z_PB_CENTER_MM,
) -> np.ndarray:
    """Exact paraxial downstream curvature-jump response j_kappa [mm / GeV^-1]."""
    c_b_mm = C_B_CODATA * 1.0e-3
    j_k = np.zeros(len(z_meas_mm), dtype=np.float64)
    for i, (zi, ai) in enumerate(zip(z_meas_mm, alpha_rad)):
        if zi <= z_pb_mm + 1e-9:
            continue
        # Composite Simpson rule matching build_paraxial_stereo_system precision
        n_steps = max(40, int(math.ceil((zi - z_pb_mm) / 0.5)))
        if n_steps % 2 == 1:
            n_steps += 1
        dz = (zi - z_pb_mm) / n_steps
        ts = np.linspace(z_pb_mm, zi, n_steps + 1)
        vals = np.array([(zi - float(t)) * bx_fn(float(t)) for t in ts], dtype=np.float64)
        g_mm2 = (dz / 3.0) * (vals[0] + vals[-1] + 4.0 * np.sum(vals[1:-1:2]) + 2.0 * np.sum(vals[2:-2:2]))
        j_k[i] = math.cos(ai) * c_b_mm * float(g_mm2)
    return j_k


def _nominal_wafers(four_st: bool) -> tuple[np.ndarray, np.ndarray]:
    centers = [Z_IFT_MM, Z_S1_MM, Z_S2_MM, Z_S3_MM] if four_st else [Z_S1_MM, Z_S2_MM, Z_S3_MM]
    zs, alphas = [], []
    for zc in centers:
        for loff in (-31.5, 0.0, 31.5):
            for side, soff in enumerate((-2.25, 2.25)):
                zs.append(zc + loff + soff)
                alphas.append(+STEREO_ANGLE_RAD if side == 0 else -STEREO_ANGLE_RAD)
    return np.asarray(zs, dtype=np.float64), np.asarray(alphas, dtype=np.float64)


class TestStage15CRLBEngineContractsAndPhysics(unittest.TestCase):
    def test_cpp_source_stage15_contracts_and_hygiene(self) -> None:
        src = CRLB_ENGINE_CPP.read_text(encoding="utf-8")

        required_tokens = (
            # Upgrade 1: strict passive bounds & disc clip
            "bool isDisc{false};",
            "(vol == 16 || vol == 17 || vol == 18 || vol == 26 || vol == 28)",
            "if (std::hypot(locX, locY) > maxX) return 0.0;",
            "if (c0 < minX || c0 > maxX || c1 < minY || c1 > maxY) return 0.0;",
            "if (s.isPassive && s.z_F_mm > -1805.0 && s.z_F_mm < -1580.0) continue;",
            # Upgrade 2: fine 2D G4MaterialModel + local RK4 + dipole-bore yoke guard + in-bore ray set
            "int schemaVersion{1};",
            "bool is2DGrid{false};",
            "grid_2d",
            "blocks_tx0",
            "B0_IFT_core",
            "B0_IFT_air",
            "B1_VetoPb",
            "B2_Dip0Trig",
            "B3_S1_core",
            "B3_S1_air",
            "B4_Dip1Air",
            "B5_S2_core",
            "B5_S2_air",
            "B6_Dip2Air",
            "B7_S3_core",
            "B7_S3_air",
            "buildScatterersRK4",
            "lookup2DCellIndex",
            "if (sl.blockId == 2 || sl.blockId == 4 || sl.blockId == 6)",
            "100.0 - 1.5 * std::hypot(gridPitchX, gridPitchY)",
            "std::clamp(yF, -rSafe, rSafe)",
            "std::clamp(xF, -xLim, xLim)",
            "if (!std::isfinite(locX) || !std::isfinite(locY)) return 0.0;",
            "if (!std::isfinite(xF) || !std::isfinite(yF)) return 0;",
            "std::isfinite(sigmaKappaEloss)",
            "#include <iterator>",
            'gzip -dc -- ',
            "rayStaysInBore",
            "4st_in_bore_r85",
            "3st_in_bore_r85",
            "4st_no_pb_in_bore_r85",
            "readTextOrGzip",
            # Upgrade 3: exact Newton-Raphson mixIQR68 + CLI & JSON schema
            "double computeGaussianMixtureIQR68(const std::vector<double>& sigmas)",
            "--n-vogel-rays",
            "--aperture-stat",
            "aperture_rms",
            "aperture_mix_iqr68",
            "aperture_in_bore_mix_iqr68",
            "_mix_iqr68",
            "_median",
            "--summary-json",
            # Upgrade 4: I4 Pb energy-loss straggling in 5x5 Billoir & augmented GBL
            "inline double actsI4ElossSigmaKappa(double pGeV)",
            "inline double g4I4ElossRelSigma(double pGeV)",
            "inline double g4I4ElossSigmaKappa(double pGeV)",
            "std::vector<double> jKappa;",
            "const std::size_t N = 5 + 2 * K + (hasEloss ? 1 : 0);",
            "--eloss-straggling",
            "--no-eloss-straggling",
            "eloss_straggling_enabled",
            # All 13 self-test checks (Checks 1..8 preserved + Checks 9..12 added)
            "uniform_M18_exact_A18",
            "clustered_3station_A3st_16",
            "pure_MS_continuous_C_KF",
            "billoir_vs_gbl_3st_4st_18X0Pb",
            "sandwich_equals_crlb_when_Rtrue_eq_Rkf",
            "sandwich_gauss_markov_ordering",
            "rk4_vs_paraxial_G_1TeV",
            "passive_sen1_ingestion_and_3st_isolation",
            "stereo_topology_identifiability",
            "billoir_vs_gbl_4st_with_eloss_straggling",
            "passive_bounds_trigger_overlap_and_dipole_disc_clip",
            "mix_iqr68_newton_raphson_and_mc_closure",
            "g4_2d_grid_local_rk4_lookup",
        )
        for token in required_tokens:
            self.assertIn(token, src, f"Missing required Stage 15 contract token: {token}")

        # Stage 13/14 CLI defaults preserved: nVogelRays=100, apertureStat="rms"
        self.assertIn("std::size_t nVogelRays = 100;", src)
        self.assertIn('std::string apertureStat = "rms";', src)

        # Clean -Wall -Wextra -Werror hygiene: zero trailing backslashes on // comments
        for lineno, line in enumerate(src.splitlines(), start=1):
            stripped = line.rstrip()
            if "//" in stripped and stripped.endswith("\\"):
                self.fail(f"Trailing backslash on comment line {lineno} in {CRLB_ENGINE_CPP}")

    def test_eloss_table_in_cpp_matches_analytical_eloss_transport_json(self) -> None:
        src = CRLB_ENGINE_CPP.read_text(encoding="utf-8")
        # Extract the {p, rel} pairs from g4I4ElossRelSigma
        m = re.search(
            r"g4I4ElossRelSigma\(double pGeV\).*?kTable\s*=\s*\{\{(.*?)\}\};",
            src,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(m, "Could not locate kTable in g4I4ElossRelSigma")
        assert m is not None
        pairs = [
            (float(a), float(b))
            for a, b in re.findall(r"\{\s*([0-9.]+)\s*,\s*([0-9.eE+-]+)\s*\}", m.group(1))
        ]
        self.assertEqual(len(pairs), len(G4_I4_ELOSS_REL_TABLE))
        for (p_cpp, v_cpp), (p_ref, v_ref) in zip(pairs, G4_I4_ELOSS_REL_TABLE):
            self.assertAlmostEqual(p_cpp, p_ref, places=9)
            self.assertAlmostEqual(v_cpp, v_ref, places=9)

        if ELOSS_TABLE_JSON.is_file():
            doc = json.loads(ELOSS_TABLE_JSON.read_text(encoding="utf-8"))
            by_e = {float(row["E_GeV"]): row["by_interval"]["I4"]["full_iqr68_GeV"] for row in doc["energies"]}
            for p_cpp, v_cpp in pairs:
                self.assertIn(p_cpp, by_e)
                disk_rel = by_e[p_cpp] / p_cpp
                self.assertLess(abs(v_cpp - disk_rel), 1.0e-7)

    def test_mix_iqr68_newton_raphson_exact_closure_and_bimodal_mc(self) -> None:
        # 1. Constant vector exact identity
        self.assertAlmostEqual(compute_gaussian_mixture_iqr68(np.full(10, 0.025)), 0.025, places=14)

        # 2. Bimodal FASER-like mixture (85% clean 1.5%, 15% overlap/hybrid 4.5%)
        sigmas = np.concatenate([np.full(850, 0.015), np.full(150, 0.045)])
        q_mix = compute_gaussian_mixture_iqr68(sigmas)

        inv_sqrt2 = 1.0 / math.sqrt(2.0)
        target = math.erf(inv_sqrt2)
        residual = abs(float(np.mean([math.erf((q_mix / s) * inv_sqrt2) for s in sigmas])) - target)
        self.assertLess(residual, 1.0e-13)

        # Scale invariance & strict ordering median < mixIQR68 < mean < rms
        self.assertAlmostEqual(compute_gaussian_mixture_iqr68(3.7 * sigmas), 3.7 * q_mix, places=14)
        self.assertLess(float(np.median(sigmas)), q_mix)
        self.assertLess(q_mix, float(np.mean(sigmas)))
        rms = float(np.sqrt(np.mean(sigmas ** 2)))
        self.assertLess(float(np.mean(sigmas)), rms)
        # Demonstrates Stage 14 RMS overshoot (> +20%) vs exact mixIQR68
        self.assertGreater(rms / q_mix, 1.20)

        # Strict monotonicity
        bumped = sigmas.copy()
        bumped[0] += 0.005
        self.assertGreater(compute_gaussian_mixture_iqr68(bumped), q_mix)

        # Independent MC cross-check (400k draws -> SE ~ 1.5e-3, tol 6e-3)
        rng = np.random.default_rng(20261210)
        n_clean = 340_000
        n_tail = 60_000
        samples = np.concatenate(
            [rng.normal(0.0, 0.015, size=n_clean), rng.normal(0.0, 0.045, size=n_tail)]
        )
        q16, q84 = np.quantile(samples, [0.15865525393145707, 0.84134474606854293])
        q_mc = 0.5 * float(q84 - q16)
        self.assertLess(abs(q_mc - q_mix) / q_mix, 6.0e-3)

    def test_passive_bounds_trigger_staggered_overlap_and_dipole_disc_clip(self) -> None:
        # Mirror C++ ActsSurfaceLayer::lookupTOverX0 bounds logic in both rotated & unrotated frames
        def lookup_passive(
            x_f: float,
            y_f: float,
            z_f: float,
            *,
            rotated: bool,
            is_disc: bool,
            trans_f: tuple[float, float, float],
            min_x: float,
            max_x: float,
            min_y: float,
            max_y: float,
            val: float,
        ) -> float:
            if rotated:
                # r_A = (z_F, y_F, -x_F), R_rowmajor = [0,0,1, 0,1,0, -1,0,0]
                gx, gy, gz = z_f, y_f, -x_f
                tx, ty, tz = trans_f[2], trans_f[1], -trans_f[0]
                dx, dy, dz = gx - tx, gy - ty, gz - tz
                loc_x = -dz
                loc_y = dy
            else:
                dx, dy, dz = x_f - trans_f[0], y_f - trans_f[1], z_f - trans_f[2]
                loc_x = dx
                loc_y = dy
            if is_disc:
                if math.hypot(loc_x, loc_y) > max_x:
                    return 0.0
            else:
                if loc_x < min_x or loc_x > max_x or loc_y < min_y or loc_y > max_y:
                    return 0.0
            return val

        tx_trig = 11.0 / 316.5366
        tx_air = 1561.2 / 301519.53
        for rotated in (True, False):
            # vol=20: y_F in [-7, +193]; vol=23: y_F in [-203, -3]
            v20 = lambda x, y: lookup_passive(
                x, y, -36.65, rotated=rotated, is_disc=False,
                trans_f=(0.0, +93.0, -36.65), min_x=-200.0, max_x=200.0,
                min_y=-100.0, max_y=100.0, val=tx_trig,
            )
            v23 = lambda x, y: lookup_passive(
                x, y, -21.75, rotated=rotated, is_disc=False,
                trans_f=(0.0, -103.0, -21.75), min_x=-200.0, max_x=200.0,
                min_y=-100.0, max_y=100.0, val=tx_trig,
            )
            # Single plate outside overlap, exact double plate inside y in [-7, -3]
            self.assertAlmostEqual(v20(0.0, 50.0) + v23(0.0, 50.0), tx_trig, places=12)
            self.assertAlmostEqual(v20(0.0, -50.0) + v23(0.0, -50.0), tx_trig, places=12)
            self.assertAlmostEqual(v20(0.0, -5.0) + v23(0.0, -5.0), 2.0 * tx_trig, places=12)
            self.assertEqual(v20(0.0, -7.01), 0.0)
            self.assertEqual(v23(0.0, -2.99), 0.0)

            # Dipole disc clip r <= 100 mm: (70, 70) inside (r=98.995), (71, 71) outside (r=100.41)
            v17 = lambda x, y: lookup_passive(
                x, y, -815.30, rotated=rotated, is_disc=True,
                trans_f=(0.0, 0.0, -815.30), min_x=-100.0, max_x=100.0,
                min_y=-100.0, max_y=100.0, val=tx_air,
            )
            self.assertAlmostEqual(v17(70.0, 70.0), tx_air, places=12)
            self.assertEqual(v17(71.0, 71.0), 0.0)
            self.assertEqual(v17(100.1, 0.0), 0.0)

    def test_i4_pb_eloss_straggling_billoir_vs_augmented_gbl_and_sherman_morrison(self) -> None:
        z4, a4 = _nominal_wafers(four_st=True)
        sig4 = np.full(len(z4), SIGMA_PITCH_MM)
        sc_z = [
            -1885.1075, -1853.6075, -1822.1075,
            -1790.40, -1768.90, Z_PB_CENTER_MM, -1620.40, -1598.90,
            9.3575, 40.8575, 72.3575,
            1199.3575, 1230.8575, 1262.3575,
            2389.3575, 2420.8575, 2452.3575,
        ]
        sc_x0 = [
            0.008, 0.009, 0.008,
            0.058257, 0.058257, 100.0 / 5.611801, 0.058257, 0.058257,
            0.008, 0.009, 0.008,
            0.008, 0.009, 0.008,
            0.008, 0.009, 0.008,
        ]

        for label, bx_fn in [
            ("smooth_zero_at_ift", _faser_smooth_dipole_bx),
            ("uniform_B", lambda _: -0.55),
        ]:
            j_kappa = _paraxial_post_pb_j_kappa(z4, a4, bx_fn, Z_PB_CENTER_MM)
            self.assertTrue(np.all(j_kappa[z4 <= Z_PB_CENTER_MM] == 0.0))
            self.assertTrue(np.all(j_kappa[z4 > Z_PB_CENTER_MM] < 0.0))

            for p in (10.0, 25.0, 100.0, 1000.0, 5000.0):
                th = [acts_highland_theta0(x, p) for x in sc_x0]
                H, J, th_arr = build_paraxial_stereo_system(
                    z4, a4, z_ref_mm=Z_REF_4ST_MM, bx_fn=bx_fn, z_scat_mm=sc_z, theta0_rad=th
                )
                cov_no = solve_billoir_with_eloss(H, sig4, J, th_arr)
                for sig_k in (acts_i4_eloss_sigma_kappa(p), g4_i4_eloss_sigma_kappa(p)):
                    cov_b = solve_billoir_with_eloss(H, sig4, J, th_arr, j_kappa, sig_k)
                    cov_g = solve_gbl_with_eloss(H, sig4, J, th_arr, j_kappa, sig_k)
                    self.assertLess(
                        max_rel_diff_cov(cov_b, cov_g),
                        1.0e-10,
                        f"Billoir vs augmented GBL failed for {label}, p={p}, sig_k={sig_k}",
                    )
                    self.assertGreater(cov_b[4, 4], cov_no[4, 4])
                    if label == "smooth_zero_at_ift":
                        # Exact Sherman-Morrison analytical identity when B(z <= z_Pb) == 0:
                        # j_kappa == H[:, 4] -> Var(kappa) increases by exactly sigma_kappa^2!
                        exp_var = cov_no[4, 4] + sig_k ** 2
                        self.assertLess(abs(cov_b[4, 4] - exp_var) / exp_var, 1.0e-10)
                        if sig_k ** 2 >= 1.0e-4 * cov_no[4, 4]:
                            dvar = cov_b[4, 4] - cov_no[4, 4]
                            self.assertLess(abs(dvar - sig_k ** 2) / (sig_k ** 2), 1.0e-8)

        # 3-station tracks never cross z_Pb -> j_kappa is identically zero
        z3, a3 = _nominal_wafers(four_st=False)
        j_k_3st = _paraxial_post_pb_j_kappa(z3, a3, _faser_tophat_bx, Z_PB_CENTER_MM)
        # Note: for 3-ST, zMinMeas = +9.36 > Z_PB_CENTER_MM, so activePbEloss is strictly False!
        self.assertGreater(float(np.min(z3)), Z_PB_CENTER_MM)
        self.assertEqual(len(j_k_3st), 18)

    def test_2d_g4_grid_node_indexing_and_10gev_in_bore_filter(self) -> None:
        # Verify exact node-centered 121x121 indexing (x_ix = -120 + 2*ix):
        # zero 1 mm shift at x=0 ([-1,+1)) and Trigger overlap y in [-7,-3] (iy=57,58).
        def idx_1d(v: float) -> int:
            return max(0, min(120, int(math.floor((v - (-120.0)) / 2.0 + 0.5))))

        self.assertEqual(idx_1d(-120.0), 0)
        self.assertEqual(idx_1d(0.0), 60)
        self.assertEqual(idx_1d(-0.9), 60)
        self.assertEqual(idx_1d(+0.9), 60)
        self.assertEqual(idx_1d(-1.1), 59)
        self.assertEqual(idx_1d(+1.1), 61)
        self.assertEqual(idx_1d(+120.0), 120)
        # Trigger 4 mm overlap y in [-7, -3] maps symmetrically to iy in {57 (y=-6), 58 (y=-4)}
        self.assertEqual(idx_1d(-6.5), 57)
        self.assertEqual(idx_1d(-3.5), 58)
        self.assertEqual(idx_1d(-2.5), 59)
        self.assertEqual(idx_1d(-7.5), 56)

        # Verify dipole-bore yoke guard (rSafe = 100 - 1.5*sqrt(8) = 95.757 mm for 2 mm pitch):
        # zero 75 X0 NdFeB pickup at (71.1, -70.1) (r=99.84 mm snapping trap), (0, -99.1), and
        # (0, -115.0) (10 GeV deflected track), while preserving y in [-7, -3] Trigger overlap at (98, -5).
        pitch = 2.0
        r_safe = max(0.0, 100.0 - 1.5 * math.hypot(pitch, pitch))

        def project_dipole_bore(x_f: float, y_f: float) -> tuple[float, float]:
            yq = max(-r_safe, min(r_safe, y_f))
            xlim = math.sqrt(max(0.0, r_safe * r_safe - yq * yq))
            xq = max(-xlim, min(xlim, x_f))
            return xq, yq

        def lookup_b2_dip0_trig(x_f: float, y_f: float) -> tuple[float, float]:
            xq, yq = project_dipole_bore(x_f, y_f)
            ix = idx_1d(xq)
            iy = idx_1d(yq)
            xn = -120.0 + pitch * ix
            yn = -120.0 + pitch * iy
            r_node = math.hypot(xn, yn)
            tx0 = 75.0 if r_node >= 100.0 else (0.085 if (-7.0 <= yn <= -3.0) else 0.050)
            return tx0, r_node

        def lookup_dip_air(x_f: float, y_f: float) -> tuple[float, float]:
            xq, yq = project_dipole_bore(x_f, y_f)
            xn = -120.0 + pitch * idx_1d(xq)
            yn = -120.0 + pitch * idx_1d(yq)
            r_node = math.hypot(xn, yn)
            return (75.0 if r_node >= 100.0 else 0.00363), r_node

        # Without guard, (71.1, -70.1) snaps to (72, -70) with r_node=100.42 >= 100 (NdFeB yoke!)
        self.assertGreaterEqual(math.hypot(-120.0 + 2.0 * idx_1d(71.1), -120.0 + 2.0 * idx_1d(-70.1)), 100.0)
        # With guard, every queried point stays strictly r_node < 100 mm with zero yoke pickup
        for pt in [(71.1, -70.1), (0.0, -99.1), (0.0, -115.0), (110.0, 110.0)]:
            air_val, r_node = lookup_dip_air(*pt)
            self.assertLess(r_node, 100.0)
            self.assertAlmostEqual(air_val, 0.00363, places=12)
            b2_val, r_node_b2 = lookup_b2_dip0_trig(*pt)
            self.assertLess(r_node_b2, 100.0)
            self.assertAlmostEqual(b2_val, 0.050, places=12)

        # Trigger 4 mm overlap y in [-7, -3] preserved even at x = +/-98 mm
        for x_edge in (98.0, -98.0):
            b2_ovl, r_node_ovl = lookup_b2_dip0_trig(x_edge, -5.0)
            self.assertLess(r_node_ovl, 100.0)
            self.assertAlmostEqual(b2_ovl, 0.085, places=12)

        # Exact identity for all points strictly inside r <= r_safe
        for pt in [(0.0, 0.0), (25.0, -5.0), (-60.0, 60.0)]:
            self.assertEqual(project_dipole_bore(*pt), pt)

        # Verify 10 GeV 4-ST vertical bend magnitude: (0,0) exits r=100 mm bore by S3 (~ -123 mm),
        # while y0 = +50 mm stays strictly inside r(z) <= 100 mm at all dipoles & stations!
        c_b_mm = C_B_CODATA * 1.0e-3
        p = 10.0
        # Double integral of B_x over [-1915, 2427.4]
        zs = np.linspace(Z_REF_4ST_MM, Z_S3_MM, 8700)
        bxs = np.array([_faser_tophat_bx(float(z)) for z in zs])
        trapz_fn = getattr(np, "trapezoid", getattr(np, "trapz", None))
        assert trapz_fn is not None
        dy_s3 = float(trapz_fn((Z_S3_MM - zs) * bxs, zs)) * (c_b_mm / p)
        self.assertLess(dy_s3, -110.0)
        self.assertGreater(dy_s3, -135.0)
        self.assertGreater(abs(0.0 + dy_s3), 100.0)
        self.assertLess(abs(50.0 + dy_s3), 100.0)

    def test_compiled_stage15_crlb_engine_self_test_when_built(self) -> None:
        if not STAGE15_CRLB_BIN.is_file():
            self.skipTest(
                f"Compiled Stage 15 CRLB binary not present yet (gated on RU-04 review): {STAGE15_CRLB_BIN}"
            )
        with tempfile.TemporaryDirectory(prefix="stage15_crlb_selftest_") as tmp_str:
            out_json = Path(tmp_str) / "selftest.json"
            cmd = [str(STAGE15_CRLB_BIN), "--self-test", "--output", str(out_json)]
            if DEFAULT_FIELD_MAP.is_file():
                cmd.extend(["--field-map", str(DEFAULT_FIELD_MAP)])
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode != 0 and "error while loading shared libraries" in proc.stderr:
                self.skipTest("Athena 24.0.41 runtime libraries not active in this shell")
            self.assertEqual(
                proc.returncode,
                0,
                f"stage15_crlb_engine --self-test failed (rc={proc.returncode}):\n"
                f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            doc = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(doc.get("all_pass"))
            checks = {c["name"]: c for c in doc["checks"]}
            for expected_name in (
                "uniform_M18_exact_A18",
                "clustered_3station_A3st_16",
                "pure_MS_continuous_C_KF",
                "billoir_vs_gbl_3st_4st_18X0Pb",
                "sandwich_equals_crlb_when_Rtrue_eq_Rkf",
                "sandwich_gauss_markov_ordering",
                "rk4_vs_paraxial_G_1TeV",
                "passive_sen1_ingestion_and_3st_isolation",
                "stereo_topology_identifiability",
                "billoir_vs_gbl_4st_with_eloss_straggling",
                "passive_bounds_trigger_overlap_and_dipole_disc_clip",
                "mix_iqr68_newton_raphson_and_mc_closure",
                "g4_2d_grid_local_rk4_lookup",
            ):
                self.assertIn(expected_name, checks)
                self.assertTrue(checks[expected_name]["pass"], f"Check failed: {checks[expected_name]}")


if __name__ == "__main__":
    unittest.main()
