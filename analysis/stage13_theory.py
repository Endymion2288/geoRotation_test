#!/usr/bin/env python3
"""Stage 13 Module M2: 5-Level Gluckstern / Billoir / GBL CRLB Theoretical Engine (Python).

[THEORETICAL BOUND] / [ANALYTICAL REFERENCE]
Provides exact closed-form & matrix-level theoretical resolution bounds in linear
curvature q/p [GeV^-1] and dimensionless fractional curvature resolution
delta_qop(p) = p_truth * sigma(q/p) = sigma(q/p) / |q/p|:

  - Level 0: Naive textbook uniform-spacing Gluckstern (exact M-plane A_M,
    Brownian C_M^{OLS} and Drasal-Riegler C_M^{KF}) plus the canonical L0
    ambiguity band (L0-lo, L0-std, L0-hi).
  - Level 1: Analytic 3-station clustered Gluckstern (A_3st = 288/M, A_opt = 256/M,
    asymmetric 3-station, S2-localized MS + Green's-kernel dipole air) AND exact
    diagonal-gauge 4-station Pb-screened analytic formula (18.046 X_0 Veto Pb wall).
  - Level 2 (Pure-Python Reference): Exact 5-parameter 3D-stereo Dense Billoir,
    Sparse GBL (Kleinwort 2012), and Huber-White misspecified-KF sandwich variance
    solvers for unit/closure verification and cross-checks against the compiled
    C++17 OpenMP engine (`stage13_crlb_engine`).
  - Waterfall calculator & subprocess interface to `stage13_crlb_engine`.

Coordinate Frames & Units:
  - Physical FASER frame F: (x_F, y_F, z_F) [mm]; z_F beam, y_F vertical bending,
    x_F horizontal dipole (B_x ~ -0.568 T).
  - Track state at z_ref: theta = (x0 [mm], tx [rad], y0 [mm], ty [rad], kappa = q/p [GeV^-1]).
  - Exact CODATA Lorentz constant: c_B = 0.299792458 GeV / (c * T * m).
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np


# ============================================================================
# 1. Exact Physical & FASERNU-04 Geometry Constants
# ============================================================================
THEORY_LABEL = "[THEORETICAL BOUND]"

C_B_CODATA: float = 0.299792458          # Exact CODATA 1e-9 * c [GeV / (c * T * m)]
C_B_CODATA_MM: float = 0.299792458e-3    # [GeV / (c * T * mm)]
MUON_MASS_GEV: float = 0.1056583755      # PDG 2024 muon mass [GeV/c^2]
STRIP_PITCH_UM: float = 80.0             # ATLAS SCT strip pitch [um]
SIGMA_PITCH_UM: float = STRIP_PITCH_UM / math.sqrt(12.0)  # 23.09401076758503 um
SIGMA_PITCH_MM: float = SIGMA_PITCH_UM * 1.0e-3
STEREO_ANGLE_RAD: float = 0.020          # +/- 20 mrad stereo tilt
HIGHLAND_CONST_GEV: float = 0.0136       # Lynch-Dahl / ACTS Highland constant [GeV]
HIGHLAND_LOG_COEFF: float = 0.038        # Lynch-Dahl / ACTS log coefficient

# FASERNU-04 exact station centers in physical FASER frame F [mm]
Z_IFT_MM: float = -1860.15
Z_S1_MM: float = 47.40
Z_S2_MM: float = 1237.40
Z_S3_MM: float = 2427.40
L_3ST_M: float = (Z_S3_MM - Z_S1_MM) * 1.0e-3   # 2.38000 m
L_4ST_M: float = (Z_S3_MM - Z_IFT_MM) * 1.0e-3  # 4.28755 m
Z_REF_3ST_MM: float = -10.0
Z_REF_4ST_MM: float = -1915.0
Z_PB_CENTER_MM: float = -1694.65
PB_THICKNESS_MM: float = 100.0
X0_VETO_PB_DEFAULT: float = 18.046

# On-axis Green's-tent effective field over [z_S1, z_S3] from FaserFieldTable_v2.root
B_EFF_ON_AXIS_T: float = 0.473958
B_CORE_HALBACH_T: float = 0.5680

# Official FASER PRL 131 (2023) 031801 ideal-alignment 3-station benchmarks
FASER_PRL131_BENCHMARKS: dict[float, float] = {
    100.0: 0.021,
    300.0: 0.047,
    1000.0: 0.164,
}

# Exact Prong B energy grids & dense 40-point Stage 13 log grid [GeV]
PRONG_B_3ST_ENERGIES_GEV: tuple[float, ...] = (
    10.0, 15.0, 25.0, 40.0, 60.0, 100.0, 150.0,
    300.0, 500.0, 1000.0, 1500.0, 2000.0, 3500.0, 5000.0,
)
PRONG_B_4ST_ENERGIES_GEV: tuple[float, ...] = (
    15.0, 25.0, 40.0, 60.0, 100.0, 300.0, 1000.0, 2000.0, 3500.0, 5000.0,
)
STAGE13_MOMENTUM_GRID_GEV: tuple[float, ...] = (
    10.0, 12.0, 15.0, 18.0, 21.0, 25.0, 30.0, 35.0, 40.0, 50.0,
    60.0, 75.0, 90.0, 100.0, 120.0, 150.0, 180.0, 220.0, 260.0, 300.0,
    360.0, 420.0, 500.0, 600.0, 720.0, 850.0, 1000.0, 1200.0, 1350.0, 1500.0,
    1750.0, 2000.0, 2300.0, 2650.0, 3000.0, 3500.0, 3900.0, 4300.0, 4650.0, 5000.0,
)

# Default frozen EOS/CVMFS resource paths
DEFAULT_FIELD_MAP = Path(
    "/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/"
    "MagneticFieldMaps/FaserFieldTable_v2.root"
)
DEFAULT_ACTS_MATERIAL = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/"
    "builds/feat_georotation_tracking_mr/run/data/FaserActsGeometry/"
    "material-maps-alma9-rotated-rowmajor.json.gz"
)
DEFAULT_G4_RAYTRACE = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/"
    "task04_muon_eloss/g4_material_raytrace.json"
)
DEFAULT_WAFER_GEOM = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/"
    "geometry/wafer_geometry_FASERNU04.json"
)
DEFAULT_CRLB_BIN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/"
    "bin/stage13_crlb_engine"
)


# ============================================================================
# 2. Kinematics & Exact Highland-Lynch-Dahl / ACTS v32.0.2 Multiple Scattering
# ============================================================================
def muon_beta(p_gev: float | np.ndarray, mass_gev: float = MUON_MASS_GEV) -> float | np.ndarray:
    """Relativistic velocity beta = p / sqrt(p^2 + m^2)."""
    p_arr = np.asarray(p_gev, dtype=np.float64)
    beta = p_arr / np.sqrt(p_arr * p_arr + mass_gev * mass_gev)
    return float(beta) if np.ndim(p_gev) == 0 else beta


def highland_theta0(
    x_over_x0: float,
    p_gev: float | np.ndarray,
    charge: float = 1.0,
    mass_gev: float = MUON_MASS_GEV,
    pdg2024_beta2_log: bool = True,
    clamp_zero: bool = True,
) -> float | np.ndarray:
    """Projected planar RMS scattering angle theta_0 [rad] (Lynch & Dahl 1991 / PDG 2024).

    theta_0 = (0.0136 / (beta * p)) * |q| * sqrt(x/X0) * [1 + 0.038 * ln(x * q^2 / (X0 * beta^2))]
    """
    is_scalar = np.ndim(p_gev) == 0
    p_arr = np.asarray(p_gev, dtype=np.float64)
    abs_q = abs(float(charge))
    if x_over_x0 <= 0.0 or abs_q <= 0.0:
        out = np.zeros_like(p_arr, dtype=np.float64)
        return float(out) if is_scalar else out

    beta = np.asarray(muon_beta(p_arr, mass_gev=mass_gev), dtype=np.float64)
    arg = (x_over_x0 * abs_q * abs_q) / (beta * beta) if pdg2024_beta2_log else float(x_over_x0)
    log_factor = 1.0 + HIGHLAND_LOG_COEFF * np.log(arg)
    if clamp_zero:
        log_factor = np.maximum(log_factor, 0.0)
    theta0 = (HIGHLAND_CONST_GEV / (beta * p_arr)) * abs_q * math.sqrt(x_over_x0) * log_factor
    return float(theta0) if is_scalar else theta0


def acts_highland_theta0(
    x_over_x0: float,
    p_gev: float | np.ndarray,
    charge: float = 1.0,
    mass_gev: float = MUON_MASS_GEV,
) -> float | np.ndarray:
    """Exact ACTS v32.0.2 Acts::computeMultipleScatteringTheta0 for non-electron particles.

    Verified directly against libActsCore.so in Athena 24.0.41:
      theta0 = (0.0136 / p) * (|q| / beta) * sqrt(x/X0) * (1 + 0.038 * ln(x * q^2 / (X0 * beta^2)))
    """
    return highland_theta0(
        x_over_x0=x_over_x0,
        p_gev=p_gev,
        charge=charge,
        mass_gev=mass_gev,
        pdg2024_beta2_log=True,
        clamp_zero=True,
    )


def g4_block_slice_theta0(
    slice_x_over_x0: float,
    block_x_over_x0: float,
    p_gev: float | np.ndarray,
    charge: float = 1.0,
    mass_gev: float = MUON_MASS_GEV,
) -> float | np.ndarray:
    """Lynch-Dahl additive sub-slice RMS scattering angle using block-level log thickness.

    Guarantees exact variance additivity across sub-slices:
      sum_k theta0_k^2 == highland_theta0(block_x_over_x0)^2.
    """
    is_scalar = np.ndim(p_gev) == 0
    p_arr = np.asarray(p_gev, dtype=np.float64)
    abs_q = abs(float(charge))
    if slice_x_over_x0 <= 0.0 or block_x_over_x0 <= 0.0 or abs_q <= 0.0:
        out = np.zeros_like(p_arr, dtype=np.float64)
        return float(out) if is_scalar else out

    beta = np.asarray(muon_beta(p_arr, mass_gev=mass_gev), dtype=np.float64)
    log_factor = np.maximum(
        1.0 + HIGHLAND_LOG_COEFF * np.log((block_x_over_x0 * abs_q * abs_q) / (beta * beta)),
        0.0,
    )
    th = (HIGHLAND_CONST_GEV / (beta * p_arr)) * abs_q * math.sqrt(slice_x_over_x0) * log_factor
    return float(th) if is_scalar else th


# ============================================================================
# 3. Level 0 — Naive Uniform-Spacing Gluckstern & Ambiguity Band
# ============================================================================
def gluckstern_A_exact(M: int) -> float:
    """Exact measurement-error variance factor A_M for M equally spaced planes (N = M - 1 intervals).

    A_M = 720 * (M - 1)^3 / ((M - 2) * M * (M + 1) * (M + 2)),  M >= 3.
    Exact rational values: A_3 = 96, A_4 = 81, A_9 = 4096/77, A_18 = 4913/152, A_24 = 36501/1430.
    """
    if M < 3:
        raise ValueError(f"gluckstern_A_exact requires M >= 3 measurement planes, got M={M}")
    m = float(M)
    return 720.0 * ((m - 1.0) ** 3) / ((m - 2.0) * m * (m + 1.0) * (m + 2.0))


def gluckstern_A_pdg_approx(M: int) -> float:
    """PDG large-M asymptotic formula 720 / (M + 4) == Gluckstern 720 / (N + 5) with N = M - 1."""
    if M < 3:
        raise ValueError(f"gluckstern_A_pdg_approx requires M >= 3, got M={M}")
    return 720.0 / (float(M) + 4.0)


def gluckstern_C_exact(M: int) -> tuple[float, float]:
    """Exact continuous-MS curvature variance factors (C_M^{OLS}, C_M^{KF}) for M uniform planes.

    Computed directly from the M x M Brownian-motion position covariance matrix
      S_{ij} = min(u_i, u_j)^2 * (3 * max(u_i, u_j) - min(u_i, u_j)) / 6,  u_i = i / (M - 1).
    Returns:
      (C_M_ols, C_M_kf):
        - C_M_ols: Gluckstern (1963) unweighted parabola fit (-> 10/7 = 1.42857 as M -> inf)
        - C_M_kf:  Optimal BLUE / Kalman filter (Drasal & Riegler 2018; -> 1.00000 as M -> inf)
    """
    if M < 3:
        raise ValueError(f"gluckstern_C_exact requires M >= 3, got M={M}")
    u = np.linspace(0.0, 1.0, M, dtype=np.float64)
    lo = np.minimum.outer(u, u)
    hi = np.maximum.outer(u, u)
    S = (lo * lo) * (3.0 * hi - lo) / 6.0

    # Unweighted OLS parabola fit: y(u) = a + b*u + 0.5*k*u^2
    H = np.column_stack([np.ones(M), u, 0.5 * u * u])
    W_ols = np.linalg.solve(H.T @ H, H.T)
    c_ols = float((W_ols @ S @ W_ols.T)[2, 2])

    # Optimal BLUE / Kalman filter on relative coordinates w_j = y_j - y_0 (j = 1..M-1)
    Ht = np.column_stack([u[1:], 0.5 * u[1:] * u[1:]])
    St = S[1:, 1:]
    info = Ht.T @ np.linalg.solve(St, Ht)
    c_kf = float(np.linalg.inv(info)[1, 1])
    return c_ols, c_kf


def level0_gluckstern(
    p_gev: float | np.ndarray,
    M: int = 18,
    B_T: float = 0.55,
    L_m: float = 2.00,
    X_over_X0: float = 0.114,
    sigma_um: float = SIGMA_PITCH_UM,
    use_kf_ms: bool = False,
) -> dict[str, Any]:
    """Level 0 naive uniform-spacing, uniform-B, continuous-MS Gluckstern bound."""
    is_scalar = np.ndim(p_gev) == 0
    p_arr = np.asarray(p_gev, dtype=np.float64)
    A_M = gluckstern_A_exact(M)
    C_ols, C_kf = gluckstern_C_exact(M)
    C_M = C_kf if use_kf_ms else C_ols

    sigma_m = sigma_um * 1.0e-6
    delta_meas = (sigma_m * p_arr / (C_B_CODATA * B_T * L_m * L_m)) * math.sqrt(A_M)
    th0 = np.asarray(acts_highland_theta0(X_over_X0, p_arr, charge=1.0), dtype=np.float64)
    delta_ms = (p_arr * th0 / (C_B_CODATA * B_T * L_m)) * math.sqrt(C_M)
    delta_total = np.hypot(delta_meas, delta_ms)
    sigma_qop = delta_total / p_arr

    def _conv(x: np.ndarray) -> float | np.ndarray:
        return float(x) if is_scalar else x

    return {
        "label": THEORY_LABEL,
        "level": "L0",
        "frame": "physical_faser_F_mm",
        "M": M,
        "B_T": B_T,
        "L_m": L_m,
        "X_over_X0": X_over_X0,
        "sigma_um": sigma_um,
        "A_M": A_M,
        "C_M": C_M,
        "C_M_ols": C_ols,
        "C_M_kf": C_kf,
        "delta_meas": _conv(delta_meas),
        "delta_ms": _conv(delta_ms),
        "delta_total": _conv(delta_total),
        "sigma_qop_GeVinv": _conv(sigma_qop),
    }


def level0_ambiguity_band(p_gev: float | np.ndarray) -> dict[str, dict[str, Any]]:
    """Canonical Stage 13 Level-0 ambiguity band (roadmap/09_gluckstern_resolution_plan.md §1.2).

      - L0-hi  (conservative naive): M=3,  B=0.55 T,  L=2.00 m, X/X0=0.1912
      - L0-std (canonical anchor):   M=18, B=0.55 T,  L=2.00 m, X/X0=0.1140
      - L0-lo  (optimistic naive):   M=18, B=0.568 T, L=2.38 m, X/X0=0.0714
    """
    return {
        "L0-hi": level0_gluckstern(p_gev, M=3, B_T=0.55, L_m=2.00, X_over_X0=0.1912),
        "L0-std": level0_gluckstern(p_gev, M=18, B_T=0.55, L_m=2.00, X_over_X0=0.1140),
        "L0-lo": level0_gluckstern(p_gev, M=18, B_T=0.568, L_m=2.38, X_over_X0=0.0714),
    }


# ============================================================================
# 4. Level 1 — Analytic 3-Station Clustered, Asymmetric, & 4-Station Pb-Screened
# ============================================================================
def clustered_A_3station(
    M: int,
    weights: tuple[float, float, float] = (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0),
) -> float:
    """Gluckstern (1963 §4) 3-cluster measurement factor at z = (-L/2, 0, +L/2).

    A_3cluster(M) = (64 / M) * (1/w2 + 1/(4*w1) + 1/(4*w3)).
      - Optimal (1/4, 1/2, 1/4): A_opt = 256 / M
      - Equal 3-station (1/3, 1/3, 1/3): A_3st = 288 / M (= 16.0 for M=18)
    """
    w1, w2, w3 = weights
    if M < 3 or w1 <= 0.0 or w2 <= 0.0 or w3 <= 0.0:
        raise ValueError("M must be >= 3 and all cluster weights must be > 0")
    if abs((w1 + w2 + w3) - 1.0) > 1.0e-9:
        raise ValueError(f"Cluster weights must sum to 1.0, got {w1 + w2 + w3}")
    return (64.0 / float(M)) * (1.0 / w2 + 1.0 / (4.0 * w1) + 1.0 / (4.0 * w3))


def asymmetric_3station_meas_var_k(
    L1_m: float,
    L2_m: float,
    m1: int,
    m2: int,
    m3: int,
    sigma_y_m: float,
) -> float:
    """Exact curvature variance Var_meas(k) [m^-2] for asymmetric 3 stations at z = 0, L1, L1+L2.

    Var_meas(k) = (4 * sigma_y^2 / L^2) * (1/(m1*L1^2) + L^2/(m2*L1^2*L2^2) + 1/(m3*L2^2)).
    """
    if L1_m <= 0.0 or L2_m <= 0.0 or min(m1, m2, m3) <= 0:
        raise ValueError("Station lever arms and hit counts must be strictly positive")
    L_m = L1_m + L2_m
    return (4.0 * sigma_y_m * sigma_y_m / (L_m * L_m)) * (
        1.0 / (m1 * L1_m * L1_m)
        + (L_m * L_m) / (m2 * L1_m * L1_m * L2_m * L2_m)
        + 1.0 / (m3 * L2_m * L2_m)
    )


def level1_3station_faser(
    p_gev: float | np.ndarray,
    sigma_um: float = SIGMA_PITCH_UM,
    B_eff_T: float = B_EFF_ON_AXIS_T,
    L_m: float = L_3ST_M,
    x_s2_over_x0: float = 0.0241,
    x_air_over_x0: float = 0.00726,
    M: int = 18,
    stereo_rad: float = STEREO_ANGLE_RAD,
) -> dict[str, Any]:
    """Level 1 analytic 3-station clustered Gluckstern + Station-2 localized MS + dipole air."""
    is_scalar = np.ndim(p_gev) == 0
    p_arr = np.asarray(p_gev, dtype=np.float64)
    A_3st = clustered_A_3station(M, weights=(1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0))
    sigma_y_m = (sigma_um * 1.0e-6) / math.cos(stereo_rad)

    delta_meas = (sigma_y_m * p_arr / (C_B_CODATA * B_eff_T * L_m * L_m)) * math.sqrt(A_3st)
    th_s2 = np.asarray(acts_highland_theta0(x_s2_over_x0, p_arr, charge=1.0), dtype=np.float64)
    delta_ms_s2 = (2.0 * p_arr * th_s2) / (C_B_CODATA * B_eff_T * L_m)

    # Uniform dipole air across [z_S1, z_S3] integrated against triangular Green's kernel -> sqrt(4/3)
    th_air = np.asarray(acts_highland_theta0(x_air_over_x0, p_arr, charge=1.0), dtype=np.float64)
    delta_ms_air = math.sqrt(4.0 / 3.0) * (p_arr * th_air) / (C_B_CODATA * B_eff_T * L_m)
    delta_ms = np.hypot(delta_ms_s2, delta_ms_air)
    delta_total = np.hypot(delta_meas, delta_ms)
    sigma_qop = delta_total / p_arr

    def _conv(x: np.ndarray) -> float | np.ndarray:
        return float(x) if is_scalar else x

    return {
        "label": THEORY_LABEL,
        "level": "L1-3st",
        "frame": "physical_faser_F_mm",
        "M": M,
        "A_3st": A_3st,
        "B_eff_T": B_eff_T,
        "L_m": L_m,
        "x_s2_over_x0": x_s2_over_x0,
        "x_air_over_x0": x_air_over_x0,
        "sigma_um": sigma_um,
        "stereo_rad": stereo_rad,
        "delta_meas": _conv(delta_meas),
        "delta_ms_s2": _conv(delta_ms_s2),
        "delta_ms_air": _conv(delta_ms_air),
        "delta_ms": _conv(delta_ms),
        "delta_total": _conv(delta_total),
        "sigma_qop_GeVinv": _conv(sigma_qop),
    }


def level1_3station_presets(
    p_gev: float | np.ndarray,
    sigma_um: float = SIGMA_PITCH_UM,
    B_eff_T: float = B_EFF_ON_AXIS_T,
) -> dict[str, dict[str, Any]]:
    """Standard Stage 13 Level-1 material strata (roadmap/09_gluckstern_resolution_plan.md §1.3)."""
    return {
        "L1-clean": level1_3station_faser(p_gev, sigma_um=sigma_um, B_eff_T=B_eff_T, x_s2_over_x0=0.0241),
        "L1-overlap": level1_3station_faser(p_gev, sigma_um=sigma_um, B_eff_T=B_eff_T, x_s2_over_x0=0.0420),
        "L1-aperture": level1_3station_faser(p_gev, sigma_um=sigma_um, B_eff_T=B_eff_T, x_s2_over_x0=0.0625),
    }


def _tophat_double_integral_G_m2(
    z_m: float,
    z_ref_m: float,
    dipoles: Sequence[tuple[float, float, float]],
) -> float:
    """Exact analytic double integral G(z) = int_{z_ref}^{z} (z - t) B_x(t) dt [T * m^2]
    for piecewise-constant dipole zones [(z_lo_m, z_hi_m, B_x_T), ...].
    """
    sign = 1.0 if z_m >= z_ref_m else -1.0
    a, b = (z_ref_m, z_m) if z_m >= z_ref_m else (z_m, z_ref_m)
    total = 0.0
    for zlo, zhi, bx in dipoles:
        lo = max(a, zlo)
        hi = min(b, zhi)
        if hi <= lo:
            continue
        # int_{lo}^{hi} (z_m - t) dt = z_m*(hi - lo) - 0.5*(hi^2 - lo^2)
        total += sign * bx * (z_m * (hi - lo) - 0.5 * (hi * hi - lo * lo))
    return total


def level1_4station_pb_screened(
    p_gev: float | np.ndarray,
    sigma_um: float = SIGMA_PITCH_UM,
    x_pb_over_x0: float = X0_VETO_PB_DEFAULT,
    x_s2_over_x0: float = 0.0241,
    b_core_T: float = B_CORE_HALBACH_T,
    m_per_station: int = 6,
    stereo_rad: float = STEREO_ANGLE_RAD,
    include_pb: bool = True,
) -> dict[str, Any]:
    """Exact closed-form 4-station Pb-screened analytic resolution formula (IFT + S1–S3).

    Anchored on the S1–S2 segment between the two localized scatterers (Veto 100 mm Pb wall
    at z_Pb = -1694.65 mm between IFT and S1; Station 2 at z_S2 = +1237.40 mm between S1 and S3),
    the 4-station covariance matrix is strictly diagonal:
      V_4st = diag(sigma_st^2 + d_eff_Pb^2 * theta_Pb^2,
                   sigma_st^2,
                   sigma_st^2,
                   sigma_st^2 + L2^2 * theta_S2^2),
    where d_eff_Pb = sqrt((z_Pb - z_IFT)^2 + t_Pb^2 / 12) = 167.99 mm is the exact RMS
    backward lever arm from the 100 mm Pb radiator to IFT.
    Inverting the 3x3 diagonal-weighted normal matrix yields the exact Schur-complement form:
      1 / Var(kappa) = S_gg - (S_zz S_g^2 - 2 S_z S_g S_zg + S_0 S_zg^2) / (S_0 S_zz - S_z^2).

    Limits:
      - x_pb_over_x0 -> inf (w_0 -> 0): reduces identically to 3-station S1–S2–S3 resolution.
      - include_pb = False (or p >> p_crossover ~ 1.1 TeV): unlocks full 4.29 m lever arm.
    """
    is_scalar = np.ndim(p_gev) == 0
    p_arr = np.asarray(p_gev, dtype=np.float64)

    # FASERNU-04 3 dipole zones [m]: Upstream 1.5 m, Central 1.0 m, Downstream 1.0 m
    dipoles = (
        (-1.56530, -0.06530, -abs(b_core_T)),
        (0.13740, 1.13740, -abs(b_core_T)),
        (1.33740, 2.33740, -abs(b_core_T)),
    )
    z_st = np.array([Z_IFT_MM, Z_S1_MM, Z_S2_MM, Z_S3_MM], dtype=np.float64) * 1.0e-3
    z_rel = z_st - z_st[1]  # anchored at S1
    g_m = np.array(
        [C_B_CODATA * _tophat_double_integral_G_m2(float(z), float(z_st[1]), dipoles) for z in z_st],
        dtype=np.float64,
    )

    sigma_st_m = (sigma_um * 1.0e-6) / (math.sqrt(float(m_per_station)) * math.cos(stereo_rad))
    d_eff_pb_m = math.sqrt(
        ((Z_PB_CENTER_MM - Z_IFT_MM) ** 2 + (PB_THICKNESS_MM ** 2) / 12.0)
    ) * 1.0e-3
    L2_m = (Z_S3_MM - Z_S2_MM) * 1.0e-3

    th_s2 = np.asarray(acts_highland_theta0(x_s2_over_x0, p_arr, charge=1.0), dtype=np.float64)
    if include_pb and x_pb_over_x0 > 0.0:
        th_pb = np.asarray(acts_highland_theta0(x_pb_over_x0, p_arr, charge=1.0), dtype=np.float64)
    else:
        th_pb = np.zeros_like(p_arr)

    def _eval_weighted(w0: np.ndarray, w1: np.ndarray, w2: np.ndarray, w3: np.ndarray) -> np.ndarray:
        W = np.stack([w0, w1, w2, w3], axis=-1)  # (..., 4)
        s0 = np.sum(W, axis=-1)
        sz = np.sum(W * z_rel, axis=-1)
        szz = np.sum(W * z_rel * z_rel, axis=-1)
        sg = np.sum(W * g_m, axis=-1)
        szg = np.sum(W * z_rel * g_m, axis=-1)
        sgg = np.sum(W * g_m * g_m, axis=-1)
        det = s0 * szz - sz * sz
        info_k = sgg - (szz * sg * sg - 2.0 * sz * sg * szg + s0 * szg * szg) / det
        return 1.0 / np.sqrt(np.maximum(info_k, 1.0e-30))

    ones = np.ones_like(p_arr)
    w0_4st = 1.0 / (sigma_st_m * sigma_st_m + (d_eff_pb_m * th_pb) ** 2)
    w1 = ones / (sigma_st_m * sigma_st_m)
    w2 = ones / (sigma_st_m * sigma_st_m)
    w3 = 1.0 / (sigma_st_m * sigma_st_m + (L2_m * th_s2) ** 2)

    sigma_qop_4st = _eval_weighted(w0_4st, w1, w2, w3)
    sigma_qop_3st = _eval_weighted(np.zeros_like(p_arr), w1, w2, w3)
    delta_4st = p_arr * sigma_qop_4st
    delta_3st = p_arr * sigma_qop_3st
    ratio = delta_4st / delta_3st

    # Exact crossover momentum where d_eff_Pb * theta_Pb(p) == sigma_st_m
    if include_pb and x_pb_over_x0 > 0.0:
        pb_const = HIGHLAND_CONST_GEV * math.sqrt(x_pb_over_x0) * (
            1.0 + HIGHLAND_LOG_COEFF * math.log(x_pb_over_x0)
        )
        p_crossover = (d_eff_pb_m * pb_const) / sigma_st_m
    else:
        p_crossover = 0.0

    def _conv(x: np.ndarray) -> float | np.ndarray:
        return float(x) if is_scalar else x

    return {
        "label": THEORY_LABEL,
        "level": "L1-4st-Pb" if include_pb else "L1-4st-noPb",
        "frame": "physical_faser_F_mm",
        "x_pb_over_x0": x_pb_over_x0 if include_pb else 0.0,
        "x_s2_over_x0": x_s2_over_x0,
        "d_eff_ift_pb_mm": d_eff_pb_m * 1.0e3,
        "p_crossover_GeV": p_crossover,
        "delta_4st": _conv(delta_4st),
        "delta_3st_ref": _conv(delta_3st),
        "ratio_4st_over_3st": _conv(ratio),
        "sigma_qop_4st_GeVinv": _conv(sigma_qop_4st),
        "sigma_qop_3st_GeVinv": _conv(sigma_qop_3st),
    }


# ============================================================================
# 5. Pure-Python 5-Parameter 3D-Stereo Billoir, Sparse GBL, & Sandwich Solvers
# ============================================================================
def _solve_spd_equilibrated(A: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Solve SPD system A @ X = B using diagonal equilibration for machine precision."""
    diag = np.diag(A)
    if np.any(diag <= 0.0) or not np.all(np.isfinite(diag)):
        raise np.linalg.LinAlgError("Matrix diagonal is not strictly positive")
    d = 1.0 / np.sqrt(diag)
    At = (A * d[:, None]) * d[None, :]
    Bt = B * d[:, None] if B.ndim == 2 else B * d
    try:
        L = np.linalg.cholesky(At)
        Y = np.linalg.solve(L, Bt)
        Xt = np.linalg.solve(L.T, Y)
    except np.linalg.LinAlgError:
        Xt = np.linalg.solve(At, Bt)
    return Xt * d[:, None] if B.ndim == 2 else Xt * d


def build_paraxial_stereo_system(
    z_meas_mm: Sequence[float],
    stereo_rad: Sequence[float],
    z_ref_mm: float,
    bx_fn: Callable[[float], float],
    z_scat_mm: Sequence[float] = (),
    theta0_rad: Sequence[float] = (),
    quad_step_mm: float = 0.5,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build exact paraxial 5-parameter 3D-stereo design matrix H (M x 5) and scattering
    propagation matrix J (M x 2K) in physical FASER frame F (mm, rad, GeV^-1).

    H_i = [sin(a_i), (z_i - z_ref)*sin(a_i), cos(a_i), (z_i - z_ref)*cos(a_i), c_B_mm * G(z_i) * cos(a_i)]
    J_{i,k} = (z_i - z_k) * [sin(a_i), cos(a_i)]  for z_i > z_k, else [0, 0].
    """
    z_m = np.asarray(z_meas_mm, dtype=np.float64)
    a_m = np.asarray(stereo_rad, dtype=np.float64)
    M = len(z_m)
    if M < 5:
        raise ValueError(f"Need at least 5 stereo measurements for 5-param fit, got {M}")

    # Compute double integral G(z_i) = int_{z_ref}^{z_i} (z_i - t) B_x(t) dt [T * mm^2]
    order = np.argsort(z_m)
    z_sorted = z_m[order]
    G_sorted = np.zeros(M, dtype=np.float64)
    cur_z = float(z_ref_mm)
    int_b = 0.0
    int_tb = 0.0
    for idx, zt in enumerate(z_sorted):
        span = float(zt) - cur_z
        if abs(span) > 1.0e-12:
            n_steps = max(2, int(math.ceil(abs(span) / quad_step_mm)))
            dz = span / float(n_steps)
            for s in range(n_steps):
                za = cur_z + s * dz
                zb = za + dz
                zm = 0.5 * (za + zb)
                ba, bm, bb = bx_fn(za), bx_fn(zm), bx_fn(zb)
                int_b += (dz / 6.0) * (ba + 4.0 * bm + bb)
                int_tb += (dz / 6.0) * (za * ba + 4.0 * zm * bm + zb * bb)
            cur_z = float(zt)
        G_sorted[idx] = float(zt) * int_b - int_tb

    G_mm2 = np.zeros(M, dtype=np.float64)
    G_mm2[order] = G_sorted

    dz_ref = z_m - float(z_ref_mm)
    sa = np.sin(a_m)
    ca = np.cos(a_m)
    H = np.column_stack([
        sa,
        dz_ref * sa,
        ca,
        dz_ref * ca,
        C_B_CODATA_MM * G_mm2 * ca,
    ])

    z_min = float(np.min(z_m))
    z_max = float(np.max(z_m))
    act_z: list[float] = []
    act_th: list[float] = []
    for zk, thk in zip(z_scat_mm, theta0_rad):
        if thk > 0.0 and z_min + 1.0e-9 < zk < z_max - 1.0e-9:
            act_z.append(float(zk))
            act_th.append(float(thk))
    K = len(act_z)
    J = np.zeros((M, 2 * K), dtype=np.float64)
    for k, zk in enumerate(act_z):
        mask = z_m > zk + 1.0e-9
        dz_k = np.where(mask, z_m - zk, 0.0)
        J[:, 2 * k] = dz_k * sa
        J[:, 2 * k + 1] = dz_k * ca

    return H, J, np.asarray(act_th, dtype=np.float64)


def build_covariance_V(
    sigma_u_mm: Sequence[float] | np.ndarray,
    J: np.ndarray,
    theta0_rad: Sequence[float] | np.ndarray,
) -> np.ndarray:
    """Build dense total covariance V = diag(sigma_u^2) + J @ diag(theta0^2) @ J^T."""
    sig = np.asarray(sigma_u_mm, dtype=np.float64)
    V = np.diag(sig * sig)
    th = np.asarray(theta0_rad, dtype=np.float64)
    if len(th) > 0:
        q_diag = np.repeat(th * th, 2)
        V = V + (J * q_diag[None, :]) @ J.T
    return 0.5 * (V + V.T)


def solve_billoir_5param(
    H: np.ndarray,
    sigma_u_mm: Sequence[float] | np.ndarray,
    J: np.ndarray,
    theta0_rad: Sequence[float] | np.ndarray,
) -> np.ndarray:
    """Dense Billoir Fisher CRLB: C = (H^T (R + Sigma_MS)^-1 H)^-1 (5 x 5)."""
    V = build_covariance_V(sigma_u_mm, J, theta0_rad)
    VinvH = _solve_spd_equilibrated(V, H)
    info = H.T @ VinvH
    info = 0.5 * (info + info.T)
    cov = _solve_spd_equilibrated(info, np.eye(5, dtype=np.float64))
    return 0.5 * (cov + cov.T)


def solve_gbl_5param(
    H: np.ndarray,
    sigma_u_mm: Sequence[float] | np.ndarray,
    J: np.ndarray,
    theta0_rad: Sequence[float] | np.ndarray,
) -> np.ndarray:
    """Sparse General Broken Lines / breakpoint information matrix (Kleinwort 2012).

    Forms the (5 + 2K) x (5 + 2K) augmented precision matrix and returns top-left 5x5 block.
    Algebraically identical to Dense Billoir via the Woodbury identity.
    """
    sig = np.asarray(sigma_u_mm, dtype=np.float64)
    th = np.asarray(theta0_rad, dtype=np.float64)
    inv_r = 1.0 / (sig * sig)
    K = len(th)
    N = 5 + 2 * K
    if K == 0:
        info = (H.T * inv_r[None, :]) @ H
        cov = _solve_spd_equilibrated(0.5 * (info + info.T), np.eye(5, dtype=np.float64))
        return 0.5 * (cov + cov.T)

    A = np.hstack([H, J])
    I_gbl = (A.T * inv_r[None, :]) @ A
    p_psi = np.repeat(1.0 / (th * th), 2)
    I_gbl[5:, 5:] += np.diag(p_psi)
    I_gbl = 0.5 * (I_gbl + I_gbl.T)

    E5 = np.zeros((N, 5), dtype=np.float64)
    E5[:5, :] = np.eye(5, dtype=np.float64)
    sol = _solve_spd_equilibrated(I_gbl, E5)
    cov = sol[:5, :]
    return 0.5 * (cov + cov.T)


def solve_huber_white_sandwich(
    H: np.ndarray,
    sigma_kf_mm: Sequence[float] | np.ndarray,
    J_kf: np.ndarray,
    theta0_kf_rad: Sequence[float] | np.ndarray,
    sigma_true_mm: Sequence[float] | np.ndarray,
    J_true: np.ndarray | None = None,
    theta0_true_rad: Sequence[float] | np.ndarray | None = None,
) -> np.ndarray:
    """Exact Huber-White misspecified-KF sandwich covariance:
      W = (H^T V_KF^-1 H)^-1 H^T V_KF^-1,   C_sandwich = W @ V_true @ W^T.
    """
    if J_true is None:
        J_true = J_kf
    if theta0_true_rad is None:
        theta0_true_rad = theta0_kf_rad

    V_kf = build_covariance_V(sigma_kf_mm, J_kf, theta0_kf_rad)
    V_true = build_covariance_V(sigma_true_mm, J_true, theta0_true_rad)

    X = _solve_spd_equilibrated(V_kf, H)  # V_KF^-1 H (M x 5)
    info_kf = 0.5 * ((H.T @ X) + (H.T @ X).T)
    C_kf = _solve_spd_equilibrated(info_kf, np.eye(5, dtype=np.float64))
    Wt = X @ C_kf  # (M x 5), W = Wt^T
    C_sand = Wt.T @ V_true @ Wt
    return 0.5 * (C_sand + C_sand.T)


def max_rel_diff_cov(cov_a: np.ndarray, cov_b: np.ndarray) -> float:
    """Maximum entrywise relative difference max|A - B| / max|A|."""
    scale = float(np.max(np.abs(cov_a)))
    diff = float(np.max(np.abs(cov_a - cov_b)))
    return diff / scale if scale > 0.0 else diff


def expected_mc_heteroscedastic_crlb(
    H: np.ndarray,
    J_kf: np.ndarray,
    theta0_kf_rad: Sequence[float] | np.ndarray,
    sigma_by_width_um: tuple[float, float, float],
    width_fractions: tuple[float, float, float],
    sigma_kf_um: float = SIGMA_PITCH_UM,
    J_true: np.ndarray | None = None,
    theta0_true_rad: Sequence[float] | np.ndarray | None = None,
    n_mc: int = 256,
    seed: int = 13001,
) -> dict[str, float]:
    """Deterministic MC expectation of heteroscedastic L2b-width CRLB and Huber-White sandwich.

    Computes sqrt(E[(F_draw^-1)_{44}]) over independent per-wafer (w1, w2, w3+) width draws,
    eliminating the Matrix Jensen inequality bias (E[F^-1] >> (E[F])^-1) that occurs when
    assigning the harmonic-mean sigma simultaneously to all M wafers.
    """
    if J_true is None:
        J_true = J_kf
    if theta0_true_rad is None:
        theta0_true_rad = theta0_kf_rad
    M = H.shape[0]
    f_arr = np.asarray(width_fractions, dtype=np.float64)
    f_arr = f_arr / np.sum(f_arr)
    sig_cats_mm = np.asarray(sigma_by_width_um, dtype=np.float64) * 1.0e-3

    zeros_m = np.zeros(M, dtype=np.float64)
    sigma_ms_kf = build_covariance_V(zeros_m, J_kf, theta0_kf_rad)
    sigma_ms_true = build_covariance_V(zeros_m, J_true, theta0_true_rad)
    V_kf = sigma_ms_kf + np.diag(np.full(M, (sigma_kf_um * 1.0e-3) ** 2))

    X_kf = _solve_spd_equilibrated(V_kf, H)
    info_kf = 0.5 * ((H.T @ X_kf) + (H.T @ X_kf).T)
    C_kf = _solve_spd_equilibrated(info_kf, np.eye(5, dtype=np.float64))
    w4 = (X_kf @ C_kf)[:, 4]
    sand_ms_44 = float(w4 @ sigma_ms_true @ w4)

    rng = np.random.default_rng(seed)
    cdf1 = float(f_arr[0])
    cdf12 = float(f_arr[0] + f_arr[1])
    var_w = np.empty(n_mc, dtype=np.float64)
    var_s = np.empty(n_mc, dtype=np.float64)
    for m in range(n_mc):
        u = rng.random(M)
        sig_draw = np.where(u < cdf1, sig_cats_mm[0], np.where(u < cdf12, sig_cats_mm[1], sig_cats_mm[2]))
        V_draw = sigma_ms_true + np.diag(sig_draw * sig_draw)
        VinvH = _solve_spd_equilibrated(V_draw, H)
        info = 0.5 * ((H.T @ VinvH) + (H.T @ VinvH).T)
        cov = _solve_spd_equilibrated(info, np.eye(5, dtype=np.float64))
        var_w[m] = float(cov[4, 4])
        var_s[m] = sand_ms_44 + float(np.sum((w4 * w4) * (sig_draw * sig_draw)))

    return {
        "sigma_2b_width_qop": float(np.sqrt(np.mean(var_w))),
        "sigma_2b_sandwich_qop": float(np.sqrt(np.mean(var_s))),
        "sigma_2b_width_median_qop": float(np.median(np.sqrt(var_w))),
    }


# ============================================================================
# 6. Two-Regime Multiplicative Waterfall Factor Calculator
# ============================================================================
def compute_waterfall_factors(
    p_gev: float,
    ordered_stages: Sequence[tuple[str, float]],
) -> dict[str, Any]:
    """Compute exact step-by-step multiplicative waterfall factors.

    Given ordered_stages = [(name_0, val_0), (name_1, val_1), ..., (name_K, val_K)],
    computes f_k = val_k / val_{k-1} so that prod_k f_k == val_K / val_0 identically.
    """
    if len(ordered_stages) < 2:
        raise ValueError("Waterfall requires at least 2 ordered stages")
    steps: list[dict[str, Any]] = []
    prod_f = 1.0
    for idx in range(1, len(ordered_stages)):
        prev_name, prev_val = ordered_stages[idx - 1]
        cur_name, cur_val = ordered_stages[idx]
        if prev_val <= 0.0 or cur_val <= 0.0:
            raise ValueError(f"All waterfall values must be > 0 (got {prev_val}, {cur_val})")
        factor = cur_val / prev_val
        prod_f *= factor
        steps.append({
            "from": prev_name,
            "to": cur_name,
            "val_from": float(prev_val),
            "val_to": float(cur_val),
            "factor": float(factor),
            "pct_change": float(100.0 * (factor - 1.0)),
        })
    start_val = float(ordered_stages[0][1])
    end_val = float(ordered_stages[-1][1])
    total_ratio = end_val / start_val
    return {
        "p_GeV": float(p_gev),
        "start_stage": ordered_stages[0][0],
        "start_val": start_val,
        "end_stage": ordered_stages[-1][0],
        "end_val": end_val,
        "steps": steps,
        "product_of_factors": float(prod_f),
        "total_ratio": float(total_ratio),
        "closure_rel_err": float(abs(prod_f - total_ratio) / total_ratio),
    }


# ============================================================================
# 7. Subprocess Wrapper & Cross-Check Harness for `stage13_crlb_engine` Binary
# ============================================================================
def run_crlb_engine_self_test(
    bin_path: Path = DEFAULT_CRLB_BIN,
    field_map: Path | None = None,
    output_json: Path | None = None,
) -> dict[str, Any]:
    """Run compiled `stage13_crlb_engine --self-test` and return parsed JSON report."""
    cmd = [str(bin_path), "--self-test"]
    if field_map is not None:
        cmd.extend(["--field-map", str(field_map)])
    if output_json is not None:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        cmd.extend(["--output", str(output_json)])
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    result: dict[str, Any] = {
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "command": cmd,
    }
    if output_json is not None and output_json.exists():
        result["report"] = json.loads(output_json.read_text())
    if proc.returncode != 0:
        raise RuntimeError(
            f"stage13_crlb_engine --self-test failed (rc={proc.returncode}):\n"
            f"{proc.stdout}\n{proc.stderr}"
        )
    return result


def run_crlb_engine_grid(
    output_json: Path,
    bin_path: Path = DEFAULT_CRLB_BIN,
    field_map: Path = DEFAULT_FIELD_MAP,
    wafer_geom: Path = DEFAULT_WAFER_GEOM,
    acts_material: Path = DEFAULT_ACTS_MATERIAL,
    g4_raytrace: Path = DEFAULT_G4_RAYTRACE,
    sigma_hit_mc_um: float = 18.0,
    sigma_w1_um: float = 21.5,
    sigma_w2_um: float = 12.5,
    sigma_w3p_um: float = 28.0,
    frac_w1: float = 0.72,
    frac_w2: float = 0.25,
    frac_w3p: float = 0.03,
    step_mm: float = 0.5,
    threads: int = 8,
) -> dict[str, Any]:
    """Invoke compiled `stage13_crlb_engine --mode grid` and return parsed JSON grid."""
    output_json.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(bin_path),
        "--mode", "grid",
        "--field-map", str(field_map),
        "--wafer-geom", str(wafer_geom),
        "--acts-material", str(acts_material),
        "--g4-raytrace", str(g4_raytrace),
        "--sigma-hit-mc-um", f"{sigma_hit_mc_um:.6f}",
        "--sigma-w1-um", f"{sigma_w1_um:.6f}",
        "--sigma-w2-um", f"{sigma_w2_um:.6f}",
        "--sigma-w3p-um", f"{sigma_w3p_um:.6f}",
        "--frac-w1", f"{frac_w1:.6f}",
        "--frac-w2", f"{frac_w2:.6f}",
        "--frac-w3p", f"{frac_w3p:.6f}",
        "--step-mm", f"{step_mm:.4f}",
        "--threads", str(threads),
        "--output", str(output_json),
    ]
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"stage13_crlb_engine --mode grid failed (rc={proc.returncode}):\n"
            f"{proc.stdout}\n{proc.stderr}"
        )
    return json.loads(output_json.read_text())


def run_crlb_engine_per_track(
    tracks_root: Path,
    output_root: Path,
    bin_path: Path = DEFAULT_CRLB_BIN,
    field_map: Path = DEFAULT_FIELD_MAP,
    wafer_geom: Path = DEFAULT_WAFER_GEOM,
    acts_material: Path = DEFAULT_ACTS_MATERIAL,
    g4_raytrace: Path | None = DEFAULT_G4_RAYTRACE,
    sigma_hit_mc_um: float = 18.0,
    sigma_by_width_um: tuple[float, float, float] = (21.5, 12.5, 28.0),
    step_mm: float = 0.5,
    threads: int = 8,
) -> Path:
    """Invoke compiled `stage13_crlb_engine --mode per-track` to attach per-track CRLBs."""
    output_root.parent.mkdir(parents=True, exist_ok=True)
    w1, w2, w3p = sigma_by_width_um
    cmd = [
        str(bin_path),
        "--mode", "per-track",
        "--tracks-root", str(tracks_root),
        "--output-root", str(output_root),
        "--field-map", str(field_map),
        "--wafer-geom", str(wafer_geom),
        "--acts-material", str(acts_material),
        "--sigma-hit-mc-um", f"{sigma_hit_mc_um:.6f}",
        "--sigma-by-width", f"{w1:.6f},{w2:.6f},{w3p:.6f}",
        "--step-mm", f"{step_mm:.4f}",
        "--threads", str(threads),
    ]
    if g4_raytrace is not None:
        cmd.extend(["--g4-raytrace", str(g4_raytrace)])
    proc = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"stage13_crlb_engine --mode per-track failed (rc={proc.returncode}):\n"
            f"{proc.stdout}\n{proc.stderr}"
        )
    return output_root


def crosscheck_engine_grid_vs_theory(
    grid_data: dict[str, Any],
    rtol_analytic: float = 1.0e-7,
    max_billoir_gbl_tol: float = 1.0e-10,
) -> dict[str, Any]:
    """Cross-check C++ `stage13_crlb_engine --mode grid` JSON against Python `stage13_theory`."""
    p_raw = grid_data.get("p_grid_GeV") or grid_data.get("p_GeV")
    p_arr = np.asarray(p_raw, dtype=np.float64)
    b_eff = float(grid_data["constants"]["B_eff_on_axis_T"])
    analytic = grid_data["analytic"]

    band = level0_ambiguity_band(p_arr)
    l1 = level1_3station_presets(p_arr, B_eff_T=b_eff)

    checks: dict[str, float] = {}
    for py_key, cpp_key in [("L0-hi", "L0_hi"), ("L0-std", "L0_std"), ("L0-lo", "L0_lo")]:
        ref = np.asarray(band[py_key]["delta_total"], dtype=np.float64)
        got = np.asarray(analytic[cpp_key], dtype=np.float64)
        checks[cpp_key] = float(np.max(np.abs(got - ref) / ref))

    for py_key, cpp_key in [
        ("L1-clean", "L1_clean"),
        ("L1-overlap", "L1_overlap"),
        ("L1-aperture", "L1_aperture"),
    ]:
        ref = np.asarray(l1[py_key]["delta_total"], dtype=np.float64)
        got = np.asarray(analytic[cpp_key], dtype=np.float64)
        checks[cpp_key] = float(np.max(np.abs(got - ref) / ref))

    max_gbl_diff = float(grid_data["constants"]["max_billoir_gbl_reldiff"])
    all_ok = (
        max(checks.values()) < rtol_analytic
        and max_gbl_diff < max_billoir_gbl_tol
    )

    # Verify Gauss-Markov inequality L2b_width <= L2b_sandwich across every ray set
    # for BOTH ACTS and G4 material models (and both mean and rms aggregations).
    gm_violations = 0
    g4_loaded = bool(grid_data.get("constants", {}).get("g4_material_loaded", False))
    series_pairs = [
        ("L2b_width_ACTS_mean", "L2b_sandwich_ACTS_mean"),
        ("L2b_width_ACTS_rms", "L2b_sandwich_ACTS_rms"),
    ]
    if g4_loaded:
        series_pairs.extend([
            ("L2b_width_G4_mean", "L2b_sandwich_G4_mean"),
            ("L2b_width_G4_rms", "L2b_sandwich_G4_rms"),
        ])
    for name, block in grid_data["level2"].items():
        for w_key, s_key in series_pairs:
            if w_key not in block or s_key not in block:
                continue
            w = np.asarray(block[w_key], dtype=np.float64)
            s = np.asarray(block[s_key], dtype=np.float64)
            if np.any(w > s * (1.0 + 1.0e-12)):
                gm_violations += 1
                checks[f"gm_violation_{name}_{w_key}"] = float(np.max(w - s))

    return {
        "all_pass": bool(all_ok and gm_violations == 0),
        "analytic_max_rel_err": checks,
        "max_billoir_gbl_reldiff": max_gbl_diff,
        "gauss_markov_violations": gm_violations,
    }


if __name__ == "__main__":
    p_sample = np.array([10.0, 60.0, 100.0, 300.0, 1000.0, 2000.0, 5000.0])
    band = level0_ambiguity_band(p_sample)
    l1 = level1_3station_presets(p_sample)
    l1_4st = level1_4station_pb_screened(p_sample, include_pb=True)
    l1_4st_nopb = level1_4station_pb_screened(p_sample, include_pb=False)
    print(f"{THEORY_LABEL} Stage 13 Analytic Reference Table (delta_qop = p * sigma(q/p)):")
    print(f"{'p [GeV]':>8s}  {'L0-std':>8s}  {'L1-clean':>8s}  {'L1-ap':>8s}  {'4st-Pb':>8s}  {'4st-noPb':>8s}  {'4st/3st':>7s}")
    for i, p in enumerate(p_sample):
        print(
            f"{p:8.0f}  {100.0 * band['L0-std']['delta_total'][i]:7.2f}%  "
            f"{100.0 * l1['L1-clean']['delta_total'][i]:7.2f}%  "
            f"{100.0 * l1['L1-aperture']['delta_total'][i]:7.2f}%  "
            f"{100.0 * l1_4st['delta_4st'][i]:7.2f}%  "
            f"{100.0 * l1_4st_nopb['delta_4st'][i]:7.2f}%  "
            f"{l1_4st['ratio_4st_over_3st'][i]:7.3f}"
        )
