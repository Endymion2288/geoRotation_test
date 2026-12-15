#!/usr/bin/env python3
"""Stage 16 Unit 1: Unified Geometry-Aware Gluckstern Analytical Reference Engine.

[ANALYTICAL REFERENCE]
Implements the audited Unified Geometry-Aware Gluckstern Formula (Sections 1-9
plus the three minimal verified FASERNU-04 corrections) for FASER 3-station (3ST)
and 4-station (4ST) magnetic spectrometers.

Coordinate Frame, Reference Surfaces, and Units:
  - Frame: Physical right-handed FASER frame F = (x_F, y_F, z_F), beam along +z_F,
    bending coordinate y_F (vertical), horizontal Halbach dipole field B_x(z) < 0.
  - Positive field magnitude: B(z) = -B_x(z) > 0 [T].
  - Right-hand-rule Lorentz equation:
      d^2 y / dz^2 = +c_B * kappa * B_x(z) = -c_B * kappa * B(z),
    with c_B = 0.299792458 GeV / (c * T * m) and signed curvature kappa = q / p [GeV^-1].
  - Second-difference observables D = T @ y satisfy D = -h * kappa + eps, with
    positive Peano field integrals h_i = c_B * integral K_i(z) * B(z) dz > 0 [GeV]
    and right-hand-rule BLUE estimator:
      kappa_hat = -(h^T V^{-1} D) / (h^T V^{-1} h),   V(p) = R + Q / p^2.
  - Relative curvature resolution (dimensionless):
      delta(p) = p * sigma(q/p) = [h^T (p^2 R + Q)^{-1} h]^{-1/2}.
  - Reference surfaces: Thin-station center planes at FASERNU-04 station centers
    z = (-1.86015, +0.04740, +1.23740, +2.42740) m (IFT, S1, S2, S3).
  - Units: lengths in [m], momentum in [GeV], curvature in [GeV^-1], field in [T],
    delta_rel dimensionless (fraction, not percent), misid_gauss_prob in [0, 0.5].
  - Applicability: Non-radiative minimum-ionizing (muon) analytical resolution
    reference; for electrons (e+/-), serves strictly as the non-radiative baseline
    (excluding Bethe-Heitler bremsstrahlung and Veto-Pb showering).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any, Sequence

import numpy as np


# ============================================================================
# 1. Frozen FASERNU-04 Geometry, Field, and Material Constants
# ============================================================================
SCHEMA_VERSION: str = "stage16_unified_gluckstern_v1"
MODEL_LABEL: str = "Unified Geometry-Aware Gluckstern Analytical Reference (FASERNU-04)"
COORDINATE_FRAME: str = (
    "FASER physical right-handed frame F = (x_F, y_F, z_F); "
    "beam +z_F, bending y_F, dipole B_x < 0, B(z) = -B_x(z) > 0"
)

C_B_CODATA: float = 0.299792458  # Exact CODATA 1e-9 * c [GeV / (c * T * m)]

# Station centers in physical FASER frame F [m]: (IFT, S1, S2, S3)
Z_STATIONS_M: tuple[float, float, float, float] = (
    -1.86015,
    0.04740,
    1.23740,
    2.42740,
)
L1_M: float = Z_STATIONS_M[1] - Z_STATIONS_M[0]  # 1.90755 m
L2_M: float = Z_STATIONS_M[2] - Z_STATIONS_M[1]  # 1.19000 m
L3_M: float = Z_STATIONS_M[3] - Z_STATIONS_M[2]  # 1.19000 m

# Silicon strip hit resolution & stereo doublet geometry
PITCH_M: float = 80.0e-6
ALPHA_STEREO_RAD: float = 0.020
N_PLANES_PER_STATION: int = 6
SIGMA_ST_M: float = (PITCH_M / math.sqrt(12.0)) / (
    math.sqrt(N_PLANES_PER_STATION) * math.cos(ALPHA_STEREO_RAD)
)  # 9.42998e-6 m

# Verified on-axis Peano field integrals from FaserFieldTable_v2.root (B = -B_x > 0)
H1_GEV: float = 0.22642127  # B_eff1 = 0.487650 T
H2_GEV: float = 0.16908579  # B_eff2 = 0.473958 T
B_EFF1_T: float = H1_GEV / (C_B_CODATA * 0.5 * (L1_M + L2_M))
B_EFF2_T: float = H2_GEV / (C_B_CODATA * 0.5 * (L2_M + L3_M))

# Highland multiple-scattering parameters (ultra-relativistic beta ~ 1, |q| = 1)
HIGHLAND_CONST_GEV: float = 0.0136
HIGHLAND_LOG_COEFF: float = 0.038

# Frozen FASERNU-04 G4 material budget inputs
X_OVER_X0_STATION: float = 0.02414             # Active-wafer mean (r <= 85 mm, incl. overlaps)
X_OVER_X0_STATION_NONOVERLAP: float = 0.02161  # Single non-overlap wafer ray

Z_PB_M: float = -1.69465       # Center of B1_VetoPb (100 mm Pb + flanking Veto scint/Al) [m]
T_PB_M: float = 0.100          # Pb radiator thickness [m]
X_OVER_X0_PB: float = 18.05276 # Total Veto + 100 mm Pb radiation lengths

Z_TRIG_M: float = -0.0412      # Effective z of B2_Dip0Trig (Trigger ToF + Dipole window) [m]
X_OVER_X0_TRIG: float = 0.04182

X0_AIR_M: float = 301.52       # G4 spectrometer air radiation length [m]
L_AIR_REF_M: float = L2_M + L3_M  # 2.38 m macroscopic 3ST air column anchor

DEFAULT_FIELD_MAP_ROOT: Path = Path(
    "/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/"
    "MagneticFieldMaps/FaserFieldTable_v2.root"
)

# Canonical Stage 13-16 momentum grids [GeV]
DEFAULT_P_GRID_14PT_GEV: tuple[float, ...] = (
    10.0, 15.0, 25.0, 40.0, 60.0, 100.0, 150.0,
    300.0, 500.0, 1000.0, 1500.0, 2000.0, 3500.0, 5000.0,
)
DEFAULT_P_GRID_40PT_GEV: tuple[float, ...] = (
    10.0, 12.0, 15.0, 18.0, 21.0, 25.0, 30.0, 35.0, 40.0, 50.0,
    60.0, 75.0, 90.0, 100.0, 120.0, 150.0, 180.0, 220.0, 260.0, 300.0,
    360.0, 420.0, 500.0, 600.0, 720.0, 850.0, 1000.0, 1200.0, 1350.0, 1500.0,
    1750.0, 2000.0, 2300.0, 2650.0, 3000.0, 3500.0, 3900.0, 4300.0, 4650.0, 5000.0,
)


# ============================================================================
# 2. Core Geometry, Peano Kernel, Highland MS, and Field Integral Helpers
# ============================================================================
def station_resolution_m(
    pitch_m: float = PITCH_M,
    alpha_stereo_rad: float = ALPHA_STEREO_RAD,
    n_planes: int = N_PLANES_PER_STATION,
) -> float:
    """Effective single-station bending-plane position uncertainty sigma_st [m]."""
    if pitch_m <= 0.0:
        raise ValueError(f"pitch_m must be positive, got {pitch_m}")
    if n_planes <= 0:
        raise ValueError(f"n_planes must be positive, got {n_planes}")
    cos_a = math.cos(float(alpha_stereo_rad))
    if cos_a <= 0.0:
        raise ValueError(f"cos(alpha_stereo_rad) must be positive, got {cos_a}")
    return (float(pitch_m) / math.sqrt(12.0)) / (math.sqrt(float(n_planes)) * cos_a)


def highland_lambda_gev(x_over_x0: float) -> float:
    """Momentum-independent Highland scattering constant lambda(x/X0) = p * theta_0 [GeV].

    lambda(x/X0) = 0.0136 * sqrt(x/X0) * (1 + 0.038 * ln(x/X0)) for beta = 1, |q| = 1.
    """
    x = float(x_over_x0)
    if x <= 0.0:
        return 0.0
    log_factor = max(1.0 + HIGHLAND_LOG_COEFF * math.log(x), 0.0)
    return HIGHLAND_CONST_GEV * math.sqrt(x) * log_factor


def peano_kernel(
    z_m: float | np.ndarray,
    z_left_m: float,
    z_mid_m: float,
    z_right_m: float,
) -> float | np.ndarray:
    """Piecewise-linear Peano tent kernel K_i(z) supported on [z_left, z_right].

    K_i(z) = (z - z_left) / (z_mid - z_left)   for z in [z_left, z_mid],
           = (z_right - z) / (z_right - z_mid) for z in (z_mid, z_right],
           = 0                                 otherwise.
    """
    if not (z_left_m < z_mid_m < z_right_m):
        raise ValueError(
            f"Station coordinates must be strictly increasing: "
            f"({z_left_m}, {z_mid_m}, {z_right_m})"
        )
    is_scalar = np.ndim(z_m) == 0
    z_arr = np.asarray(z_m, dtype=np.float64)
    out = np.zeros_like(z_arr, dtype=np.float64)
    left_mask = (z_arr >= z_left_m) & (z_arr <= z_mid_m)
    right_mask = (z_arr > z_mid_m) & (z_arr <= z_right_m)
    out[left_mask] = (z_arr[left_mask] - z_left_m) / (z_mid_m - z_left_m)
    out[right_mask] = (z_right_m - z_arr[right_mask]) / (z_right_m - z_mid_m)
    return float(out) if is_scalar else out


def _validate_stations(z_stations_m: Sequence[float]) -> tuple[float, float, float, float]:
    if len(z_stations_m) != 4:
        raise ValueError(f"Expected 4 station z coordinates, got {len(z_stations_m)}")
    z0, z1, z2, z3 = (float(z) for z in z_stations_m)
    if not (z0 < z1 < z2 < z3):
        raise ValueError(
            f"z_stations_m must be strictly increasing, got {(z0, z1, z2, z3)}"
        )
    return z0, z1, z2, z3


def _load_field_table_arrays(
    field_map_path: str | Path,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
    """Load (meshx_mm, meshy_mm, meshz_mm, fieldx_raw_xyz, bscale) from FaserFieldTable_v2.root."""
    path = Path(field_map_path)
    if not path.is_file():
        raise FileNotFoundError(f"Magnetic field map ROOT file not found: {path}")

    try:
        import uproot  # type: ignore

        with uproot.open(str(path)) as root_file:
            arr = root_file["BFieldMap"].arrays(
                ["meshx", "meshy", "meshz", "fieldx", "bscale"],
                library="np",
            )
            meshx = np.asarray(arr["meshx"][0], dtype=np.float64)
            meshy = np.asarray(arr["meshy"][0], dtype=np.float64)
            meshz = np.asarray(arr["meshz"][0], dtype=np.float64)
            bscale = float(arr["bscale"][0])
            fx = np.asarray(arr["fieldx"][0], dtype=np.float64).reshape(
                len(meshx), len(meshy), len(meshz)
            )
            return meshx, meshy, meshz, fx, bscale
    except ImportError:
        pass

    try:
        import ROOT  # type: ignore

        tfile = ROOT.TFile.Open(str(path), "READ")
        if not tfile or tfile.IsZombie():
            raise RuntimeError(f"ROOT failed to open field map: {path}")
        try:
            tree = tfile.Get("BFieldMap")
            if not tree or tree.GetEntries() < 1:
                raise RuntimeError(f"BFieldMap TTree missing or empty in {path}")
            tree.GetEntry(0)
            nx = int(tree.nmeshx)
            ny = int(tree.nmeshy)
            nz = int(tree.nmeshz)
            meshx = np.frombuffer(
                tree.meshx, dtype=np.dtype(getattr(tree.meshx, "typecode", "d")), count=nx
            ).astype(np.float64, copy=True)
            meshy = np.frombuffer(
                tree.meshy, dtype=np.dtype(getattr(tree.meshy, "typecode", "d")), count=ny
            ).astype(np.float64, copy=True)
            meshz = np.frombuffer(
                tree.meshz, dtype=np.dtype(getattr(tree.meshz, "typecode", "d")), count=nz
            ).astype(np.float64, copy=True)
            bscale = float(tree.bscale)
            fx = (
                np.frombuffer(
                    tree.fieldx,
                    dtype=np.dtype(getattr(tree.fieldx, "typecode", "h")),
                    count=nx * ny * nz,
                )
                .astype(np.float64, copy=True)
                .reshape(nx, ny, nz)
            )
            return meshx, meshy, meshz, fx, bscale
        finally:
            tfile.Close()
    except ImportError as exc:
        raise RuntimeError(
            "Neither uproot nor PyROOT is available to read FaserFieldTable_v2.root"
        ) from exc


def compute_peano_field_integrals_from_root(
    field_map_path: str | Path = DEFAULT_FIELD_MAP_ROOT,
    *,
    z_stations_m: Sequence[float] = Z_STATIONS_M,
    x_mm: float = 0.0,
    y_mm: float = 0.0,
) -> dict[str, Any]:
    """Compute exact Peano field integrals (h1, h2) directly from FaserFieldTable_v2.root.

    Athena/FASER BFieldMap stores fieldx * bscale in kTesla (1 kT = 1000 T).
    With physical FASER right-hand rule, B_x(z) < 0 everywhere in the dipole bore,
    so B(z) = -B_x(z) > 0 [T] and h_i = c_B * integral K_i(z) * B(z) dz > 0 [GeV].

    Integration is exact to machine precision for the piecewise-linear table
    interpolation: merging meshz with station nodes and table endpoints ensures
    K_i(z) * B(z) is piecewise quadratic on every subinterval, so Simpson's rule
    is exact.
    """
    z0, z1, z2, z3 = _validate_stations(z_stations_m)
    L1, L2, L3 = z1 - z0, z2 - z1, z3 - z2

    meshx, meshy, meshz_mm, fx_xyz, bscale = _load_field_table_arrays(field_map_path)
    if not (meshx[0] <= x_mm <= meshx[-1]) or not (meshy[0] <= y_mm <= meshy[-1]):
        raise ValueError(
            f"(x_mm, y_mm)=({x_mm}, {y_mm}) outside field map transverse bounds "
            f"[{meshx[0]}, {meshx[-1]}] x [{meshy[0]}, {meshy[-1]}] mm"
        )

    # Bilinear interpolation in (x_mm, y_mm) -> 1D profile B_x(z) [T]
    ix = int(np.searchsorted(meshx, x_mm, side="right")) - 1
    ix = min(max(ix, 0), len(meshx) - 2)
    iy = int(np.searchsorted(meshy, y_mm, side="right")) - 1
    iy = min(max(iy, 0), len(meshy) - 2)
    tx = (x_mm - meshx[ix]) / (meshx[ix + 1] - meshx[ix])
    ty = (y_mm - meshy[iy]) / (meshy[iy + 1] - meshy[iy])

    fx_profile = (
        (1.0 - tx) * (1.0 - ty) * fx_xyz[ix, iy, :]
        + tx * (1.0 - ty) * fx_xyz[ix + 1, iy, :]
        + (1.0 - tx) * ty * fx_xyz[ix, iy + 1, :]
        + tx * ty * fx_xyz[ix + 1, iy + 1, :]
    )
    bx_T = fx_profile * bscale * 1000.0  # kT -> T
    b_pos_T = -bx_T                      # B(z) = -B_x(z) > 0
    z_mesh_m = meshz_mm * 1.0e-3

    def _integrate_tent(za: float, zb: float, zc: float) -> float:
        extra = [za, zb, zc]
        for bnd in (float(z_mesh_m[0]), float(z_mesh_m[-1])):
            if za < bnd < zc:
                extra.append(bnd)
        inside = z_mesh_m[(z_mesh_m > za) & (z_mesh_m < zc)]
        nodes = np.unique(np.concatenate([inside, np.asarray(extra, dtype=np.float64)]))
        a = nodes[:-1]
        b = nodes[1:]
        mid = 0.5 * (a + b)
        in_table = (mid >= z_mesh_m[0]) & (mid <= z_mesh_m[-1])
        ba = np.where(in_table, np.interp(a, z_mesh_m, b_pos_T), 0.0)
        bm = np.where(in_table, np.interp(mid, z_mesh_m, b_pos_T), 0.0)
        bb = np.where(in_table, np.interp(b, z_mesh_m, b_pos_T), 0.0)
        ka = np.asarray(peano_kernel(a, za, zb, zc), dtype=np.float64)
        km = np.asarray(peano_kernel(mid, za, zb, zc), dtype=np.float64)
        kb = np.asarray(peano_kernel(b, za, zb, zc), dtype=np.float64)
        return float(C_B_CODATA * np.sum(((b - a) / 6.0) * (ka * ba + 4.0 * km * bm + kb * bb)))

    h1 = _integrate_tent(z0, z1, z2)
    h2 = _integrate_tent(z1, z2, z3)
    return {
        "h1_GeV": h1,
        "h2_GeV": h2,
        "signed_h1_GeV": -h1,
        "signed_h2_GeV": -h2,
        "b_eff1_T": h1 / (C_B_CODATA * 0.5 * (L1 + L2)),
        "b_eff2_T": h2 / (C_B_CODATA * 0.5 * (L2 + L3)),
        "bx_min_T": float(np.min(bx_T)),
        "bx_max_T": float(np.max(bx_T)),
        "x_mm": float(x_mm),
        "y_mm": float(y_mm),
        "field_map_path": str(Path(field_map_path)),
    }


# ============================================================================
# 3. Design Matrix T, Covariances R & Q, and Exact Closed-Form Equations
# ============================================================================
def build_design_matrix_T(
    z_stations_m: Sequence[float] = Z_STATIONS_M,
) -> np.ndarray:
    """Build exact 2x4 second-difference operator T mapping y -> D = T @ y [rad]."""
    z0, z1, z2, z3 = _validate_stations(z_stations_m)
    L1, L2, L3 = z1 - z0, z2 - z1, z3 - z2
    return np.array(
        [
            [1.0 / L1, -(1.0 / L1 + 1.0 / L2), 1.0 / L2, 0.0],
            [0.0, 1.0 / L2, -(1.0 / L2 + 1.0 / L3), 1.0 / L3],
        ],
        dtype=np.float64,
    )


def build_measurement_covariance_R(
    sigma_st_m: float = SIGMA_ST_M,
    z_stations_m: Sequence[float] = Z_STATIONS_M,
) -> np.ndarray:
    """Build exact 2x2 measurement covariance R = sigma_st^2 * (T @ T^T) [rad^2]."""
    if sigma_st_m < 0.0:
        raise ValueError(f"sigma_st_m must be non-negative, got {sigma_st_m}")
    T = build_design_matrix_T(z_stations_m)
    return (float(sigma_st_m) ** 2) * (T @ T.T)


def build_scattering_covariance_Q(
    *,
    x_over_x0_station: float = X_OVER_X0_STATION,
    x_over_x0_s1: float | None = None,
    x_over_x0_s2: float | None = None,
    include_trigger: bool = True,
    include_pb: bool = True,
    include_air: bool = True,
    z_stations_m: Sequence[float] = Z_STATIONS_M,
    z_pb_m: float = Z_PB_M,
    t_pb_m: float = T_PB_M,
    x_over_x0_pb: float = X_OVER_X0_PB,
    lambda_pb_gev_override: float | None = None,
    z_trig_m: float = Z_TRIG_M,
    x_over_x0_trig: float = X_OVER_X0_TRIG,
    x0_air_m: float = X0_AIR_M,
    l_air_ref_m: float | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Build 2x2 momentum-scaled multiple-scattering covariance Q [GeV^2].

    Q = Q_station + Q_Pb + Q_Trig + Q_air, where Q / p^2 is the physical MS
    covariance of D = (D1, D2) in [rad^2].
    """
    z0, z1, z2, z3 = _validate_stations(z_stations_m)
    L1, L2, L3 = z1 - z0, z2 - z1, z3 - z2

    x_s1 = float(x_over_x0_station if x_over_x0_s1 is None else x_over_x0_s1)
    x_s2 = float(x_over_x0_station if x_over_x0_s2 is None else x_over_x0_s2)
    lam_s1 = highland_lambda_gev(x_s1)
    lam_s2 = highland_lambda_gev(x_s2)
    Q_station = np.array(
        [[lam_s1 * lam_s1, 0.0], [0.0, lam_s2 * lam_s2]],
        dtype=np.float64,
    )

    if include_pb:
        lam_pb = (
            float(lambda_pb_gev_override)
            if lambda_pb_gev_override is not None
            else highland_lambda_gev(x_over_x0_pb)
        )
        pb_geom_weight = (((z_pb_m - z0) ** 2) + (t_pb_m ** 2) / 12.0) / (L1 ** 2)
        Q_pb = np.array([[lam_pb * lam_pb * pb_geom_weight, 0.0], [0.0, 0.0]], dtype=np.float64)
    else:
        lam_pb = 0.0
        pb_geom_weight = 0.0
        Q_pb = np.zeros((2, 2), dtype=np.float64)

    if include_trigger:
        lam_trig = highland_lambda_gev(x_over_x0_trig)
        trig_geom_weight = ((z_trig_m - z0) / L1) ** 2
        Q_trig = np.array(
            [[lam_trig * lam_trig * trig_geom_weight, 0.0], [0.0, 0.0]],
            dtype=np.float64,
        )
    else:
        lam_trig = 0.0
        trig_geom_weight = 0.0
        Q_trig = np.zeros((2, 2), dtype=np.float64)

    air_ref = float(L2 + L3 if l_air_ref_m is None else l_air_ref_m)
    if include_air and x0_air_m > 0.0 and air_ref > 0.0:
        lam_air = highland_lambda_gev(air_ref / float(x0_air_m))
        rho_air = (lam_air * lam_air) / air_ref
        Q_air = rho_air * np.array(
            [
                [(L1 + L2) / 3.0, L2 / 6.0],
                [L2 / 6.0, (L2 + L3) / 3.0],
            ],
            dtype=np.float64,
        )
    else:
        lam_air = 0.0
        rho_air = 0.0
        Q_air = np.zeros((2, 2), dtype=np.float64)

    Q_total = Q_station + Q_pb + Q_trig + Q_air
    meta = {
        "Q_station": Q_station,
        "Q_Pb": Q_pb,
        "Q_Trig": Q_trig,
        "Q_air": Q_air,
        "lambda_S1_GeV": lam_s1,
        "lambda_S2_GeV": lam_s2,
        "lambda_Pb_GeV": lam_pb,
        "lambda_Trig_GeV": lam_trig,
        "lambda_air_ref_GeV": lam_air,
        "rho_air_GeV2_per_m": rho_air,
        "pb_geom_weight": pb_geom_weight,
        "trig_geom_weight": trig_geom_weight,
        "l_air_ref_m": air_ref,
    }
    return Q_total, meta


def compute_closed_form_coefficients(
    R: np.ndarray,
    Q: np.ndarray,
    h1_gev: float = H1_GEV,
    h2_gev: float = H2_GEV,
    *,
    sigma_st_m: float = SIGMA_ST_M,
) -> dict[str, Any]:
    """Compute exact closed-form 3ST (a3, b3) and 4ST (a4, b4, c4, d4) coefficients.

    3ST: delta_3st(p) = sqrt(a3 * p^2 + b3).
    4ST: delta_4st(p) = sqrt((a4 * p^4 + b4 * p^2 + c4) / (p^2 + d4)).
    """
    R_arr = np.asarray(R, dtype=np.float64)
    Q_arr = np.asarray(Q, dtype=np.float64)
    if R_arr.shape != (2, 2) or Q_arr.shape != (2, 2):
        raise ValueError(f"R and Q must be 2x2 matrices, got {R_arr.shape} and {Q_arr.shape}")
    h1 = float(h1_gev)
    h2 = float(h2_gev)
    if h2 == 0.0:
        raise ValueError("h2_gev must be non-zero")

    R11, R12, R22 = float(R_arr[0, 0]), float(R_arr[0, 1]), float(R_arr[1, 1])
    Q11, Q12, Q22 = float(Q_arr[0, 0]), float(Q_arr[0, 1]), float(Q_arr[1, 1])

    a3 = R22 / (h2 * h2)
    b3 = Q22 / (h2 * h2)

    alpha_R = (h1 * h1) * R22 + (h2 * h2) * R11 - 2.0 * h1 * h2 * R12
    if alpha_R <= 0.0:
        raise ValueError(f"alpha_R must be strictly positive, got {alpha_R}")

    det_R = R11 * R22 - R12 * R12
    det_Q = Q11 * Q22 - Q12 * Q12

    a4 = det_R / alpha_R
    b4 = (R11 * Q22 + R22 * Q11 - 2.0 * R12 * Q12) / alpha_R
    c4 = det_Q / alpha_R
    d4 = ((h1 * h1) * Q22 + (h2 * h2) * Q11 - 2.0 * h1 * h2 * Q12) / alpha_R

    rho_R = R12 / math.sqrt(R11 * R22) if (R11 > 0.0 and R22 > 0.0) else 0.0
    rho_Q = Q12 / math.sqrt(Q11 * Q22) if (Q11 > 0.0 and Q22 > 0.0) else 0.0

    return {
        "a3": a3,
        "b3": b3,
        "a4": a4,
        "b4": b4,
        "c4": c4,
        "d4": d4,
        "alpha_R": alpha_R,
        "det_R": det_R,
        "det_Q": det_Q,
        "R": R_arr.copy(),
        "Q": Q_arr.copy(),
        "h1": h1,
        "h2": h2,
        "sigma_st_m": float(sigma_st_m),
        "rho_R": rho_R,
        "rho_Q": rho_Q,
        "sqrt_a3_GeV_inv": math.sqrt(max(a3, 0.0)),
        "sqrt_b3": math.sqrt(max(b3, 0.0)),
        "sqrt_a4_GeV_inv": math.sqrt(max(a4, 0.0)),
        "sqrt_d4_GeV": math.sqrt(max(d4, 0.0)),
        "sqrt_c4_over_d4": math.sqrt(max(c4 / d4, 0.0)) if d4 > 0.0 else 0.0,
    }


def delta_3st_closed_form(
    p_gev: float | Sequence[float] | np.ndarray,
    a3: float,
    b3: float,
) -> float | np.ndarray:
    """Exact 3ST relative curvature resolution delta_3st(p) = sqrt(a3 * p^2 + b3)."""
    is_scalar = np.ndim(p_gev) == 0
    p = np.asarray(p_gev, dtype=np.float64)
    if p.size == 0 or not np.all(np.isfinite(p) & (p > 0.0)):
        raise ValueError("All momenta p_gev must be non-empty, finite, and strictly positive")
    val = np.sqrt(a3 * (p * p) + b3)
    return float(val) if is_scalar else val


def delta_4st_closed_form(
    p_gev: float | Sequence[float] | np.ndarray,
    a4: float,
    b4: float,
    c4: float,
    d4: float,
) -> float | np.ndarray:
    """Exact 4ST relative curvature resolution sqrt((a4*p^4 + b4*p^2 + c4)/(p^2 + d4))."""
    is_scalar = np.ndim(p_gev) == 0
    p = np.asarray(p_gev, dtype=np.float64)
    if p.size == 0 or not np.all(np.isfinite(p) & (p > 0.0)):
        raise ValueError("All momenta p_gev must be non-empty, finite, and strictly positive")
    if c4 == 0.0 and d4 == 0.0:
        val = np.sqrt(a4 * (p * p) + b4)
        return float(val) if is_scalar else val
    hi = p > 1.0
    # High-p branch (p > 1): scale by 1/p^2 to prevent float64 p^4 overflow.
    # Low-p branch (0 < p <= 1): evaluate unscaled to avoid 1/p^2 overflow/NaN at tiny p (e.g. 1e-200).
    p_hi = np.where(hi, p, 1.0)
    p2_hi = p_hi * p_hi
    ratio_hi = (a4 * p2_hi + b4 + c4 / p2_hi) / (1.0 + d4 / p2_hi)

    p_lo = np.where(hi, 1.0, p)
    p2_lo = p_lo * p_lo
    ratio_lo = ((a4 * p2_lo + b4) * p2_lo + c4) / (p2_lo + d4)

    val = np.sqrt(np.where(hi, ratio_hi, ratio_lo))
    return float(val) if is_scalar else val


def delta_4st_matrix_blue(
    p_gev: float | Sequence[float] | np.ndarray,
    R: np.ndarray,
    Q: np.ndarray,
    h_vec: Sequence[float] | np.ndarray,
) -> float | np.ndarray:
    """Exact 4ST matrix BLUE resolution [h^T (p^2 R + Q)^{-1} h]^{-1/2}."""
    is_scalar = np.ndim(p_gev) == 0
    p = np.atleast_1d(np.asarray(p_gev, dtype=np.float64))
    if p.size == 0 or not np.all(np.isfinite(p) & (p > 0.0)):
        raise ValueError("All momenta p_gev must be non-empty, finite, and strictly positive")
    R_arr = np.asarray(R, dtype=np.float64)
    Q_arr = np.asarray(Q, dtype=np.float64)
    h = np.asarray(h_vec, dtype=np.float64).reshape(2)

    out = np.empty(p.shape, dtype=np.float64)
    for idx, p_val in np.ndenumerate(p):
        U = (p_val * p_val) * R_arr + Q_arr
        info = float(h @ np.linalg.solve(U, h))
        out[idx] = 1.0 / math.sqrt(info)
    return float(out[0]) if is_scalar else out


def blue_kappa_estimator(
    D_rad: Sequence[float] | np.ndarray,
    p_gev: float,
    R: np.ndarray,
    Q: np.ndarray,
    h_vec: Sequence[float] | np.ndarray = (H1_GEV, H2_GEV),
) -> float:
    """Right-hand-rule BLUE signed curvature estimator kappa_hat = -(h^T V^{-1} D) / (h^T V^{-1} h).

    Consistent with D = -h * kappa + eps where B(z) = -B_x(z) > 0 and h_i > 0:
    a positive particle (kappa > 0) bends toward -y_F (D < 0), yielding kappa_hat > 0.
    """
    p_val = float(p_gev)
    if not (math.isfinite(p_val) and p_val > 0.0):
        raise ValueError(f"p_gev must be finite and strictly positive, got {p_gev}")
    D = np.asarray(D_rad, dtype=np.float64).reshape(2)
    h = np.asarray(h_vec, dtype=np.float64).reshape(2)
    U = (p_val ** 2) * np.asarray(R, dtype=np.float64) + np.asarray(Q, dtype=np.float64)
    v_inv_h = np.linalg.solve(U, h)
    v_inv_D = np.linalg.solve(U, D)
    return float(-np.dot(h, v_inv_D) / np.dot(h, v_inv_h))


def misid_gauss_prob(
    delta: float | Sequence[float] | np.ndarray,
) -> float | np.ndarray:
    """Implied Gaussian charge mis-ID probability 0.5 * erfc(1 / (sqrt(2) * delta)).

    Clamped cleanly to [0.0, 0.5] with zero underflow NaN for small delta.
    """
    is_scalar = np.ndim(delta) == 0
    inv_sqrt2 = 1.0 / math.sqrt(2.0)

    def _single(d_val: float) -> float:
        d = float(d_val)
        if math.isnan(d):
            raise ValueError("delta cannot be NaN")
        if d <= 0.0:
            return 0.0
        if math.isinf(d):
            return 0.5
        prob = 0.5 * math.erfc(inv_sqrt2 / d)
        return min(max(prob, 0.0), 0.5)

    if is_scalar:
        return _single(float(delta))

    d_arr = np.asarray(delta, dtype=np.float64)
    out = np.empty(d_arr.shape, dtype=np.float64)
    for idx, d_val in np.ndenumerate(d_arr):
        out[idx] = _single(float(d_val))
    return out


# ============================================================================
# 4. Public High-Level Evaluation & JSON Payload API (Imported by Unit 4)
# ============================================================================
def evaluate_unified_gluckstern(
    p_gev: float | Sequence[float] | np.ndarray,
    *,
    x_over_x0_station: float = X_OVER_X0_STATION,
    include_trigger: bool = True,
    field_map_path: str | Path | None = None,
    z_stations_m: Sequence[float] = Z_STATIONS_M,
    sigma_st_m: float = SIGMA_ST_M,
    h1_gev: float | None = None,
    h2_gev: float | None = None,
    include_pb: bool = True,
    include_air: bool = True,
    lambda_pb_gev_override: float | None = None,
) -> dict[str, Any]:
    """Evaluate Unified Geometry-Aware Gluckstern 3ST & 4ST resolution and Gaussian mis-ID.

    Args:
        p_gev: Scalar momentum or array/sequence of momenta in GeV (> 0).
        x_over_x0_station: Station radiation thickness x/X0 (default 0.02414 active-wafer
            mean; pass 0.02161 for single non-overlap wafer).
        include_trigger: Include B2_Dip0Trig Trigger ToF + Dipole window scatterer
            at z = -0.0412 m (default True; False for ablation without Trigger).
        field_map_path: Optional path to FaserFieldTable_v2.root; if provided and
            h1_gev/h2_gev are not explicitly overridden, recomputes (h1, h2) live.
        z_stations_m: 4-tuple of station centers [m].
        sigma_st_m: Single-station bending resolution [m].
        h1_gev, h2_gev: Optional explicit Peano field integrals [GeV].
        include_pb, include_air: Optional ablation switches for Pb wall and air column.
        lambda_pb_gev_override: Optional direct override for lambda_Pb [GeV] (limit tests).

    Returns:
        Dictionary with keys:
          - delta_3st, delta_4st: float (scalar input) or np.ndarray (sequence input)
          - misid_3st, misid_4st: Gaussian charge mis-ID probability in [0, 0.5]
          - coeffs: dict containing a3, b3, a4, b4, c4, d4, R, Q, h1, h2, sigma_st_m, ...
    """
    z0, z1, z2, z3 = _validate_stations(z_stations_m)
    L1, L2, L3 = z1 - z0, z2 - z1, z3 - z2

    field_meta: dict[str, Any] | None = None
    if field_map_path is not None and (h1_gev is None or h2_gev is None):
        field_meta = compute_peano_field_integrals_from_root(
            field_map_path, z_stations_m=(z0, z1, z2, z3)
        )
        h1_val = field_meta["h1_GeV"] if h1_gev is None else float(h1_gev)
        h2_val = field_meta["h2_GeV"] if h2_gev is None else float(h2_gev)
    else:
        h1_val = H1_GEV if h1_gev is None else float(h1_gev)
        h2_val = H2_GEV if h2_gev is None else float(h2_gev)

    R = build_measurement_covariance_R(sigma_st_m=sigma_st_m, z_stations_m=(z0, z1, z2, z3))
    Q, q_meta = build_scattering_covariance_Q(
        x_over_x0_station=x_over_x0_station,
        include_trigger=include_trigger,
        include_pb=include_pb,
        include_air=include_air,
        z_stations_m=(z0, z1, z2, z3),
        lambda_pb_gev_override=lambda_pb_gev_override,
    )
    coeffs = compute_closed_form_coefficients(R, Q, h1_gev=h1_val, h2_gev=h2_val, sigma_st_m=sigma_st_m)
    coeffs["b_eff1_T"] = h1_val / (C_B_CODATA * 0.5 * (L1 + L2))
    coeffs["b_eff2_T"] = h2_val / (C_B_CODATA * 0.5 * (L2 + L3))
    coeffs["rho_air_GeV2_per_m"] = q_meta["rho_air_GeV2_per_m"]
    coeffs["Q_components"] = {
        "Q_station": q_meta["Q_station"],
        "Q_Pb": q_meta["Q_Pb"],
        "Q_Trig": q_meta["Q_Trig"],
        "Q_air": q_meta["Q_air"],
    }
    if field_meta is not None:
        coeffs["field_map_source"] = field_meta["field_map_path"]
    else:
        coeffs["field_map_source"] = "frozen_FaserFieldTable_v2_on_axis"

    d3 = delta_3st_closed_form(p_gev, coeffs["a3"], coeffs["b3"])
    d4 = delta_4st_closed_form(p_gev, coeffs["a4"], coeffs["b4"], coeffs["c4"], coeffs["d4"])
    d4_mat = delta_4st_matrix_blue(p_gev, R, Q, (h1_val, h2_val))

    if np.ndim(p_gev) == 0:
        max_rel = abs(float(d4) - float(d4_mat)) / max(abs(float(d4)), 1e-30)
    else:
        d4_arr = np.asarray(d4, dtype=np.float64)
        d4_mat_arr = np.asarray(d4_mat, dtype=np.float64)
        max_rel = float(np.max(np.abs(d4_arr - d4_mat_arr) / np.maximum(np.abs(d4_arr), 1e-30)))
    coeffs["max_matrix_vs_closed_rel_diff"] = max_rel

    return {
        "delta_3st": d3,
        "delta_4st": d4,
        "misid_3st": misid_gauss_prob(d3),
        "misid_4st": misid_gauss_prob(d4),
        "coeffs": coeffs,
    }


def _coeffs_to_jsonable(coeffs: dict[str, Any]) -> dict[str, Any]:
    """Convert coefficients dict (with numpy 2x2 matrices) to pure JSON-serializable types."""
    out: dict[str, Any] = {}
    for key, val in coeffs.items():
        if key == "Q_components":
            out[key] = {k: np.asarray(v, dtype=np.float64).tolist() for k, v in val.items()}
        elif isinstance(val, np.ndarray):
            out[key] = val.tolist()
        elif isinstance(val, (np.floating, float)):
            out[key] = float(val)
        elif isinstance(val, (np.integer, int)):
            out[key] = int(val)
        else:
            out[key] = val
    return out


def build_theory_payload(
    p_grid_40pt: Sequence[float] | None = None,
    p_grid_14pt: Sequence[float] | None = None,
    *,
    x_over_x0_station: float = X_OVER_X0_STATION,
    include_trigger: bool = True,
    field_map_path: str | Path | None = None,
) -> dict[str, Any]:
    """Build JSON-serializable Stage 16 theory payload matching the #547 consumer schema.

    Top-level keys include `p_grid_40pt_GeV`, `theory_3st`, `theory_4st` (direct drop-in
    for `stage16_dataset_summary.json["theory"]`), plus `p_grid_14pt_GeV`,
    `theory_3st_14pt`, `theory_4st_14pt`, `coefficients`, `parameters`, and `closure`.
    """
    grid_40 = [float(p) for p in (DEFAULT_P_GRID_40PT_GEV if p_grid_40pt is None else p_grid_40pt)]
    grid_14 = [float(p) for p in (DEFAULT_P_GRID_14PT_GEV if p_grid_14pt is None else p_grid_14pt)]
    if not grid_40 or not grid_14:
        raise ValueError("p_grid_40pt and p_grid_14pt must both be non-empty")

    res_40 = evaluate_unified_gluckstern(
        grid_40,
        x_over_x0_station=x_over_x0_station,
        include_trigger=include_trigger,
        field_map_path=field_map_path,
    )
    coeffs = res_40["coeffs"]
    res_14 = evaluate_unified_gluckstern(
        grid_14,
        x_over_x0_station=x_over_x0_station,
        include_trigger=include_trigger,
        h1_gev=coeffs["h1"],
        h2_gev=coeffs["h2"],
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "model_label": MODEL_LABEL,
        "coordinate_frame": COORDINATE_FRAME,
        "units": {
            "length": "m",
            "momentum": "GeV",
            "curvature_qop": "GeV^-1",
            "magnetic_field": "T",
            "delta_rel": "dimensionless (p * sigma(q/p))",
            "misid_gauss_prob": "probability in [0, 0.5]",
        },
        "p_grid_40pt_GeV": grid_40,
        "theory_3st": {
            "delta_rel": [float(v) for v in res_40["delta_3st"]],
            "misid_gauss_prob": [float(v) for v in res_40["misid_3st"]],
        },
        "theory_4st": {
            "delta_rel": [float(v) for v in res_40["delta_4st"]],
            "misid_gauss_prob": [float(v) for v in res_40["misid_4st"]],
        },
        "p_grid_14pt_GeV": grid_14,
        "theory_3st_14pt": {
            "delta_rel": [float(v) for v in res_14["delta_3st"]],
            "misid_gauss_prob": [float(v) for v in res_14["misid_3st"]],
        },
        "theory_4st_14pt": {
            "delta_rel": [float(v) for v in res_14["delta_4st"]],
            "misid_gauss_prob": [float(v) for v in res_14["misid_4st"]],
        },
        "coefficients": _coeffs_to_jsonable(coeffs),
        "parameters": {
            "z_stations_m": list(Z_STATIONS_M),
            "lever_arms_m": {"L1": L1_M, "L2": L2_M, "L3": L3_M},
            "pitch_m": PITCH_M,
            "alpha_stereo_rad": ALPHA_STEREO_RAD,
            "n_planes_per_station": N_PLANES_PER_STATION,
            "sigma_st_m": SIGMA_ST_M,
            "c_B_CODATA_GeV_per_T_m": C_B_CODATA,
            "h1_GeV": float(coeffs["h1"]),
            "h2_GeV": float(coeffs["h2"]),
            "b_eff1_T": float(coeffs["b_eff1_T"]),
            "b_eff2_T": float(coeffs["b_eff2_T"]),
            "highland_const_GeV": HIGHLAND_CONST_GEV,
            "highland_log_coeff": HIGHLAND_LOG_COEFF,
            "x_over_x0_station": float(x_over_x0_station),
            "include_trigger": bool(include_trigger),
            "z_pb_m": Z_PB_M,
            "t_pb_m": T_PB_M,
            "x_over_x0_pb": X_OVER_X0_PB,
            "z_trig_m": Z_TRIG_M,
            "x_over_x0_trig": X_OVER_X0_TRIG,
            "x0_air_m": X0_AIR_M,
            "l_air_ref_m": L_AIR_REF_M,
            "rho_air_GeV2_per_m": float(coeffs["rho_air_GeV2_per_m"]),
            "field_map_source": str(coeffs["field_map_source"]),
        },
        "closure": {
            "max_matrix_vs_closed_rel_diff_40pt": float(res_40["coeffs"]["max_matrix_vs_closed_rel_diff"]),
            "max_matrix_vs_closed_rel_diff_14pt": float(res_14["coeffs"]["max_matrix_vs_closed_rel_diff"]),
        },
    }


def write_json_atomic(payload: dict[str, Any], output_path: str | Path) -> Path:
    """Atomically write JSON payload via temporary sibling file and os.replace."""
    dst = Path(output_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dst.name}.", suffix=".tmp", dir=str(dst.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, dst)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return dst


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Stage 16 Unified Geometry-Aware Gluckstern Theory Engine (FASERNU-04)."
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        required=True,
        help="Destination path for atomic JSON theory payload.",
    )
    parser.add_argument(
        "--x-over-x0-station",
        type=float,
        default=X_OVER_X0_STATION,
        help=f"Station thickness x/X0 (default: {X_OVER_X0_STATION}; non-overlap wafer: {X_OVER_X0_STATION_NONOVERLAP}).",
    )
    parser.add_argument(
        "--no-trigger",
        action="store_true",
        help="Omit B2_Dip0Trig Trigger ToF + Dipole window scatterer (ablation flag).",
    )
    parser.add_argument(
        "--field-map-root",
        type=Path,
        default=None,
        help="Optional FaserFieldTable_v2.root path to recompute (h1, h2) Peano integrals live.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    payload = build_theory_payload(
        x_over_x0_station=args.x_over_x0_station,
        include_trigger=not args.no_trigger,
        field_map_path=args.field_map_root,
    )
    out_path = write_json_atomic(payload, args.output_json)
    c = payload["coefficients"]
    print(
        f"[stage16_unified_gluckstern] wrote {out_path} "
        f"(x_st={args.x_over_x0_station:.5f}, include_trigger={not args.no_trigger}, "
        f"sqrt(b3)={100.0 * c['sqrt_b3']:.3f}%, sqrt(c4/d4)={100.0 * c['sqrt_c4_over_d4']:.3f}%, "
        f"max_closure_rel={payload['closure']['max_matrix_vs_closed_rel_diff_40pt']:.2e})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
