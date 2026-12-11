#!/usr/bin/env python3
"""Stage 13 Clean Spectrometer-Entrance Mono-Energetic Muon Gun Runner
(Simulation, Digitization, and Multi-Arm Reconstruction on Unmodified Tier-3 `17d5d485`).

Zero C++ patches or rebuilds to `feat/georotation-tracking-mr` (`17d5d485`).
Implements the Module M3 contract in `roadmap/09_gluckstern_resolution_plan.md`:

Subcommands:
  1. `simulate`:
     Generates mono-energetic mu+/mu- over a uniform area disk (`r <= 85 mm`,
     `EMThetaXY` +/- 2 mrad) in the verified zero-material air gaps:
       - 3-station scan: `z_F = -10.0 mm`  (inside `(-16.25, 0.0) mm` between Trigger and S1)
       - 4-station scan: `z_F = -1915.0 mm` (inside `(-1925.68, -1907.55) mm` between FASERnu back steel and IFT)
     using unmodified `FaserParticleGunCfg` + `G4FaserAlgCfg` (`FASERNU-04`,
     `OFLCOND-FASER-05`, `FTFP_BERT`, `FULL_DETECTORS`).
  2. `digitize`:
     Runs unmodified `FaserSCT_DigitizationCfg` (`EnableTruth=True`,
     `NumberOfCollisions=0.0`) preserving `McEventCollection#*`,
     `FaserSiHitCollection#SCT_Hits`, `TrackerSimDataCollection#*`,
     `FaserSCT_RDO_Container#*`, `xAOD::EventInfo#*`, and `xAOD::FaserEventInfo#*`.
  3. `reconstruct`:
     Runs shared clusterization / spacepoints / segment fit / ghostbusters ONCE
     per frame pass (`rotated` or `unrotated`) on the same scratch RDO, mounts
     strictly isolated `CKF2Cfg` arms with uniquely cloned private sub-tools,
     captures BOTH pre-refit `*_ckf_summary.root` (with `writeMeasurements=True`
     for sign-bug-free 3D global hit & SiHit coordinates) AND post-refit
     `*_ckf1_summary.root` (`KalmanFitterTool1.noDiagnostics=False`,
     `SummaryWriter=True`), supports prior-inflation ablation arms (`prior100`,
     `prior10k`) via verified `initialVarianceInflation` and
     `KalmanFitterTool1.SeedCovarianceScale`, extracts primary gun truth into
     `truth_gun.json` via lightweight `TruthGunExtractAlg`, asserts unmodified
     Tier-3 default flags, and emits structured `FASER_EFFECTIVE_CONFIG_JSON`
     plus `reco_meta_<frame>.json`.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
from pathlib import Path
import random
import re
import socket
import subprocess
import sys
import time
from typing import Any, Mapping, Sequence

# ---------------------------------------------------------------------------
# Frozen Physical Constants, Geometry Guardrails & Unmodified Tier-3 Defaults
# ---------------------------------------------------------------------------

SCHEMA_VERSION: int = 1
MUON_MASS_MEV: float = 105.6583755

DEFAULT_GEOMETRY: str = "FASERNU-04"
DEFAULT_CONDITIONS: str = "OFLCOND-FASER-05"
DEFAULT_PHYSICS_LIST: str = "FTFP_BERT"
DEFAULT_RADIUS_MM: float = 85.0
DEFAULT_THETA_HALF_RAD: float = 0.002

DEFAULT_ROTATED_MATERIAL_SOURCE: str = "RotatedInput"
DEFAULT_UNROTATED_MATERIAL_SOURCE: str = (
    "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
)
DEFAULT_FIXED_4ST_UNROTATED_MATERIAL_SOURCE: str = "UnrotatedInput"
COMPLETE_FASERNU04_MATERIAL_TOKEN: str = "material-maps-fasernu04-complete"
EXPECTED_STAGE14_SEED_BFIELD_4ST_TESLA: float = 0.48236

REQUIRED_OVERLAY_LIB_PREFIXES: tuple[str, ...] = (
    "libFaserActsGeometry",
    "libFaserActsKalmanFilter",
)

TIER3_EXPECTED_GIT_SHA: str = "17d5d485789c67ff384141cfd1882231fce3e28f"

FULL_DETECTORS: tuple[str, ...] = (
    "Emulsion",
    "Veto",
    "Trigger",
    "Preshower",
    "VetoNu",
    "FaserSCT",
    "Ecal",
    "Dipole",
    "Trench",
)

RDO_ITEM_LIST: tuple[str, ...] = (
    "McEventCollection#*",
    "FaserSiHitCollection#SCT_Hits",
    "TrackerSimDataCollection#*",
    "FaserSCT_RDO_Container#*",
    "xAOD::EventInfo#*",
    "xAOD::EventAuxInfo#*",
    "xAOD::FaserEventInfo#*",
    "xAOD::FaserEventInfoAux#*",
)

# Verified FASERNU-04 clean air-gap gun coordinates (physical FASER frame z_F [mm])
SCAN_3ST_GUN_Z_MM: float = -10.0
SCAN_4ST_GUN_Z_MM: float = -1915.0

# Strict open intervals for clean air gaps (g4_material_raytrace.json & TriggerStation.cxx):
#   - Trigger Plate 1 ends at -16.250 mm; S1 front CFRP wrapping starts at 0.000 mm.
#   - Emulsion Back Steel ends at -1925.680 mm; IFT front CFRP wrapping starts at -1907.550 mm.
SCAN_3ST_AIR_GAP_MM: tuple[float, float] = (-16.25, 0.0)
SCAN_4ST_AIR_GAP_MM: tuple[float, float] = (-1925.68, -1907.55)

# Explicit forbidden upstream absorber zones (closed intervals, rejected with specific reason)
FORBIDDEN_TRIGGER_Z_MM: tuple[float, float] = (-65.0, -16.25)
FORBIDDEN_FASERNU_Z_MM: tuple[float, float] = (-3163.0, -1925.68)

# Prong B scan schedule (roadmap/09_gluckstern_resolution_plan.md §2.2)
SCAN_3ST_ENERGIES_GEV: tuple[float, ...] = (
    10.0,
    15.0,
    25.0,
    40.0,
    60.0,
    100.0,
    150.0,
    300.0,
    500.0,
    1000.0,
    1500.0,
    2000.0,
    3500.0,
    5000.0,
)
SCAN_4ST_ENERGIES_GEV: tuple[float, ...] = (
    15.0,
    25.0,
    40.0,
    60.0,
    100.0,
    300.0,
    1000.0,
    2000.0,
    3500.0,
    5000.0,
)
# Stage 14 4-station full 14-point scan schedule (matches 3-st 10..5000 GeV grid)
SCAN_4ST_STAGE14_ENERGIES_GEV: tuple[float, ...] = SCAN_3ST_ENERGIES_GEV
SCAN_4ST_STAGE14_LOW_P_EXTRA_SHARDS_GEV: tuple[float, ...] = (10.0, 15.0, 25.0)
PRIOR_ABLATION_ENERGIES_GEV: tuple[float, ...] = (10.0, 100.0, 1000.0, 3500.0)
SCAN_4ST_LOW_P_EXTRA_SHARDS_GEV: tuple[float, ...] = (15.0, 25.0)
DEFAULT_SHARDS_PER_POINT: int = 4
SCAN_4ST_LOW_P_SHARDS_PER_POINT: int = 6
DEFAULT_EVENTS_PER_SHARD: int = 350
MUON_PDGS: tuple[int, ...] = (-13, 13)  # (-13 = mu+, +13 = mu-)

# Deterministic per-shard seeding constants (§2.2)
DEFAULT_SEED_BASE: int = 1300001
DEFAULT_SEED_STRIDE: int = 1009
DEFAULT_RUN_BASE: int = 1300000

# Verified CKF2Config.py:75-98 & KalmanFitterTool.h:84 / CKF2Config.py:166 defaults
SIGMA_LOC0_MM: float = 1.9e-2
SIGMA_LOC1_MM: float = 9.0e-1
SIGMA_PHI_ROT_RAD: float = 1.0e-4
SIGMA_PHI_UNROT_RAD: float = 3.3e-2
SIGMA_THETA_RAD: float = 2.9e-4
SIGMA_QOP_GEVINV: float = 1.0e-4  # p = 1000 GeV, sigma_p = 0.1 * p -> 100 / 1e6
DEFAULT_STD_CLUSTER_MM: float = 0.0231

DEFAULT_INITIAL_VARIANCE_INFLATION: tuple[int, int, int, int, int] = (
    100,
    100,
    100,
    100,
    1000,
)
PRIOR100_INITIAL_VARIANCE_INFLATION: tuple[int, int, int, int, int] = (
    100,
    100,
    10000,
    10000,
    100000,
)
PRIOR10K_INITIAL_VARIANCE_INFLATION: tuple[int, int, int, int, int] = (
    100,
    100,
    1000000,
    1000000,
    10000000,
)

# Verified KalmanFitterTool.h:84 Gaudi property `SeedCovarianceScale`
# (KalmanFitterTool.cxx:553 scales diagonal by SeedCovarianceScale, and line 347
# scales the whole covariance by an additional hardcoded 10x).
DEFAULT_SEED_COVARIANCE_SCALE: float = 10.0
PRIOR100_SEED_COVARIANCE_SCALE: float = 1000.0
PRIOR10K_SEED_COVARIANCE_SCALE: float = 10000.0

EXPECTED_TIER3_DEFAULT_FLAGS: dict[str, Any] = {
    "TrackingGeometry.GeometryRotation": True,
    "FaserActs.SeedBFieldTesla": 0.473662,
    "FaserActs.UseLocalTangent": True,
    "FaserActs.FixGetYNaN": True,
    "FaserActs.FixSeedLocCovariance": True,
    "FaserActs.IsolateCandidateSmoothing": True,
}

TRACKING_LIB_KEYWORDS: tuple[str, ...] = (
    "FaserActs",
    "RootWriterTools",
    "TrackingTruthUtils",
    "TrackerSegmentFit",
    "FaserGeoModel",
    "FaserGeant4",
    "FaserSCT",
    "FaserParticleGun",
)


# ---------------------------------------------------------------------------
# Pure-Python Validation, Config-Building & Provenance Helpers
# ---------------------------------------------------------------------------


def compute_task_seed(task_index: int) -> int:
    """Deterministic shard RNG seed (`1300001 + task_index * 1009`)."""
    idx = int(task_index)
    if idx < 0:
        raise ValueError(f"task_index must be non-negative, got {idx}")
    return DEFAULT_SEED_BASE + idx * DEFAULT_SEED_STRIDE


def compute_task_run_number(task_index: int) -> int:
    """Deterministic Athena MC run number (`1300000 + task_index`)."""
    idx = int(task_index)
    if idx < 0:
        raise ValueError(f"task_index must be non-negative, got {idx}")
    return DEFAULT_RUN_BASE + idx


def default_gun_z_mm(scan_mode: str) -> float:
    """Return verified zero-material air-gap gun z_F [mm] for `3st` or `4st`."""
    if scan_mode == "3st":
        return SCAN_3ST_GUN_Z_MM
    if scan_mode == "4st":
        return SCAN_4ST_GUN_Z_MM
    raise ValueError(f"Unsupported scan_mode {scan_mode!r}; expected '3st' or '4st'")


def validate_gun_z_mm(gun_z_mm: float, scan_mode: str | None = None) -> float:
    """Enforce verified zero-material air-gap vertex placement in physical FASER z_F [mm].

    Explicitly rejects Trigger (`[-65.0, -16.25] mm`), FASERnu / Emulsion back steel
    (`[-3163.0, -1925.68] mm`), and any coordinate outside the clean air gap for
    the requested scan mode.
    """
    z = float(gun_z_mm)
    if not math.isfinite(z):
        raise ValueError(f"gun_z_mm must be finite, got {gun_z_mm!r}")

    if FORBIDDEN_TRIGGER_Z_MM[0] <= z <= FORBIDDEN_TRIGGER_Z_MM[1]:
        raise ValueError(
            f"Forbidden gun_z_mm={z:.3f} mm inside Trigger absorber zone "
            f"[{FORBIDDEN_TRIGGER_Z_MM[0]}, {FORBIDDEN_TRIGGER_Z_MM[1]}] mm "
            f"(0.045 X0 before S1). Use {SCAN_3ST_GUN_Z_MM} mm inside clean 3-st air gap "
            f"({SCAN_3ST_AIR_GAP_MM[0]}, {SCAN_3ST_AIR_GAP_MM[1]}) mm."
        )

    if FORBIDDEN_FASERNU_Z_MM[0] <= z <= FORBIDDEN_FASERNU_Z_MM[1]:
        raise ValueError(
            f"Forbidden gun_z_mm={z:.3f} mm inside FASERnu/Emulsion absorber zone "
            f"[{FORBIDDEN_FASERNU_Z_MM[0]}, {FORBIDDEN_FASERNU_Z_MM[1]}] mm "
            f"(W + 20 mm SSteel before IFT). Use {SCAN_4ST_GUN_Z_MM} mm inside clean 4-st "
            f"air gap ({SCAN_4ST_AIR_GAP_MM[0]}, {SCAN_4ST_AIR_GAP_MM[1]}) mm."
        )

    in_3st_gap = SCAN_3ST_AIR_GAP_MM[0] < z < SCAN_3ST_AIR_GAP_MM[1]
    in_4st_gap = SCAN_4ST_AIR_GAP_MM[0] < z < SCAN_4ST_AIR_GAP_MM[1]

    if scan_mode is not None:
        if scan_mode == "3st":
            if not in_3st_gap:
                raise ValueError(
                    f"gun_z_mm={z:.3f} mm is outside the verified 3-station clean air gap "
                    f"({SCAN_3ST_AIR_GAP_MM[0]}, {SCAN_3ST_AIR_GAP_MM[1]}) mm "
                    f"(mandatory target: {SCAN_3ST_GUN_Z_MM} mm)."
                )
        elif scan_mode == "4st":
            if not in_4st_gap:
                raise ValueError(
                    f"gun_z_mm={z:.3f} mm is outside the verified 4-station clean air gap "
                    f"({SCAN_4ST_AIR_GAP_MM[0]}, {SCAN_4ST_AIR_GAP_MM[1]}) mm "
                    f"(mandatory target: {SCAN_4ST_GUN_Z_MM} mm)."
                )
        else:
            raise ValueError(f"Unsupported scan_mode {scan_mode!r}; expected '3st' or '4st'")
    elif not (in_3st_gap or in_4st_gap):
        raise ValueError(
            f"gun_z_mm={z:.3f} mm is outside both verified clean air gaps: "
            f"3-st {SCAN_3ST_AIR_GAP_MM} mm and 4-st {SCAN_4ST_AIR_GAP_MM} mm."
        )

    return z


def validate_muon_pdg(pdg: int) -> int:
    """Validate muon PDG ID (`-13` for mu+, `+13` for mu-)."""
    val = int(pdg)
    if val not in MUON_PDGS:
        raise ValueError(f"Unsupported muon PDG {val}; expected -13 (mu+) or +13 (mu-)")
    return val


def pdg_to_charge(pdg: int) -> int:
    """Return electric charge (`+1` for mu+ PDG -13, `-1` for mu- PDG +13)."""
    val = int(pdg)
    if val == -13:
        return 1
    if val == 13:
        return -1
    return 0


def validate_beam_kinematics(
    p_gev: float,
    radius_mm: float = DEFAULT_RADIUS_MM,
    theta_half_rad: float = DEFAULT_THETA_HALF_RAD,
) -> tuple[float, float, float]:
    """Validate beam momentum [GeV], uniform disk radius [mm], and EMThetaXY half-angle [rad]."""
    p = float(p_gev)
    r = float(radius_mm)
    th = float(theta_half_rad)
    if not (math.isfinite(p) and p > 0.0):
        raise ValueError(f"p_gev must be finite and positive, got {p_gev!r}")
    if not (math.isfinite(r) and 0.0 < r <= 95.0):
        raise ValueError(f"radius_mm must lie in (0, 95] mm, got {radius_mm!r}")
    if not (math.isfinite(th) and 0.0 <= th <= 0.05):
        raise ValueError(f"theta_half_rad must lie in [0, 0.05] rad, got {theta_half_rad!r}")
    return p, r, th


def build_gun_dict(
    *,
    pdg: int,
    p_gev: float,
    gun_z_mm: float,
    seed: int,
    radius_mm: float = DEFAULT_RADIUS_MM,
    theta_half_rad: float = DEFAULT_THETA_HALF_RAD,
    scan_mode: str | None = None,
) -> dict[str, Any]:
    """Build exact `Sim.Gun` dictionary for `FaserParticleGunSingleParticleCfg`.

    Negative `radius` instructs `RadialPosSampler` to sample uniformly in area
    over the disk `r_F <= radius_mm`.
    """
    valid_pdg = validate_muon_pdg(pdg)
    valid_p, valid_r, valid_th = validate_beam_kinematics(p_gev, radius_mm, theta_half_rad)
    valid_z = validate_gun_z_mm(gun_z_mm, scan_mode=scan_mode)
    valid_seed = int(seed)
    if valid_seed <= 0:
        raise ValueError(f"seed must be positive, got {seed!r}")

    p_mev = valid_p * 1000.0
    energy_mev = math.hypot(p_mev, MUON_MASS_MEV)
    return {
        "Generator": "SingleParticle",
        "pid": valid_pdg,
        "energy": energy_mev,
        "mass": MUON_MASS_MEV,
        "x": 0.0,
        "y": 0.0,
        "z": valid_z,
        "radius": -abs(valid_r),
        "ang_distr": "EMThetaXY",
        "theta_x": [-valid_th, valid_th],
        "theta_y": [-valid_th, valid_th],
        "t": 0.0,
        "axialTiming": True,
        "randomSeed": valid_seed,
    }


def _validate_material_source_for_frame(geometry_rotation: bool, material_source: str) -> None:
    """Reject half-rotated `(geometry_rotation, material_source)` combinations."""
    lower = material_source.lower()
    has_rotated_token = bool(re.search(r"(?<![a-z])rotated", lower))
    has_unrotated_token = bool(re.search(r"(?<![a-z])unrotated", lower))
    if geometry_rotation:
        if (
            material_source in ("Input", "UnrotatedInput")
            or has_unrotated_token
            or (("material-maps" in lower) and not has_rotated_token)
        ):
            raise ValueError(
                f"Illegal half-rotated configuration: frame='rotated' (GeometryRotation=True) "
                f"cannot use unrotated material_source={material_source!r}."
            )
    else:
        if material_source == "RotatedInput" or has_rotated_token:
            raise ValueError(
                f"Illegal half-rotated configuration: frame='unrotated' (GeometryRotation=False) "
                f"cannot use rotated material_source={material_source!r}."
            )


def resolve_frame_and_material(
    frame: str,
    material_map: str | None = None,
    *,
    use_fixed_4st_material_map: bool | None = None,
    use_complete_fasernu04_material_map: bool | None = None,
    material_map_rot: str | None = None,
    material_map_unrot: str | None = None,
) -> tuple[bool, str]:
    """Resolve `(geometry_rotation, material_source)` with fail-fast half-rotated guard."""
    if frame not in ("rotated", "unrotated"):
        raise ValueError(f"Unsupported frame {frame!r}; expected 'rotated' or 'unrotated'")

    geometry_rotation = frame == "rotated"
    override_generic = (material_map or "").strip()
    override_rot = (material_map_rot or "").strip()
    override_unrot = (material_map_unrot or "").strip()

    # Validate explicit frame-specific overrides up front so typos fail fast on either pass
    if override_rot:
        _validate_material_source_for_frame(True, override_rot)
    if override_unrot:
        _validate_material_source_for_frame(False, override_unrot)

    if geometry_rotation:
        override = override_generic or override_rot
        material_source = override if override else DEFAULT_ROTATED_MATERIAL_SOURCE
    else:
        override = override_generic or override_unrot
        if override:
            material_source = override
        elif use_complete_fasernu04_material_map is True or use_fixed_4st_material_map is True:
            material_source = DEFAULT_FIXED_4ST_UNROTATED_MATERIAL_SOURCE
        else:
            material_source = DEFAULT_UNROTATED_MATERIAL_SOURCE

    _validate_material_source_for_frame(geometry_rotation, material_source)
    return geometry_rotation, material_source


def expected_seed_covariance(
    geometry_rotation: bool,
    initial_variance_inflation: Sequence[float] = DEFAULT_INITIAL_VARIANCE_INFLATION,
    *,
    fix_seed_loc_cov: bool = True,
) -> dict[str, float]:
    """Compute exact `CircleFitTrackSeedTool` diagonal covariances matching `CKF2Config.py:75-97`."""
    if len(initial_variance_inflation) != 5:
        raise ValueError(
            f"initial_variance_inflation must have length 5, got {len(initial_variance_inflation)}"
        )
    infl = [float(x) for x in initial_variance_inflation]
    if any((not math.isfinite(x)) or x <= 0.0 for x in infl):
        raise ValueError(f"initial_variance_inflation entries must be finite and > 0: {infl}")

    sigma_phi = SIGMA_PHI_ROT_RAD if geometry_rotation else SIGMA_PHI_UNROT_RAD
    if fix_seed_loc_cov:
        cov_loc0 = infl[0] * SIGMA_LOC0_MM * SIGMA_LOC0_MM
        cov_loc1 = infl[1] * SIGMA_LOC1_MM * SIGMA_LOC1_MM
    else:
        cov_loc0 = infl[0] * SIGMA_LOC1_MM * SIGMA_LOC1_MM
        cov_loc1 = infl[1] * SIGMA_LOC0_MM * SIGMA_LOC0_MM
    return {
        "covLoc0": cov_loc0,
        "covLoc1": cov_loc1,
        "covPhi": infl[2] * sigma_phi * sigma_phi,
        "covTheta": infl[3] * SIGMA_THETA_RAD * SIGMA_THETA_RAD,
        "covQOverP": infl[4] * SIGMA_QOP_GEVINV * SIGMA_QOP_GEVINV,
    }


def _make_arm_spec(
    *,
    arm_id: str,
    frame: str,
    scan_mode: str,
    masked_layers: Sequence[int],
    backward: bool,
    write_measurements: bool,
    is_primary_hit_arm: bool,
    initial_variance_inflation: Sequence[int],
    seed_covariance_scale: float,
    use_native_defaults: bool,
) -> dict[str, Any]:
    geometry_rotation = frame == "rotated"
    infl_list = [int(x) for x in initial_variance_inflation]
    return {
        "arm_id": arm_id,
        "frame": frame,
        "geometry_rotation": geometry_rotation,
        "scan_mode": scan_mode,
        "masked_layers": [int(x) for x in masked_layers],
        "backward": bool(backward),
        "write_measurements": bool(write_measurements),
        "is_primary_hit_arm": bool(is_primary_hit_arm),
        "initial_variance_inflation": infl_list,
        "seed_covariance_scale": float(seed_covariance_scale),
        "effective_refit_diag_scale": 10.0 * float(seed_covariance_scale),
        "expected_seed_covariance": expected_seed_covariance(
            geometry_rotation=geometry_rotation,
            initial_variance_inflation=infl_list,
            fix_seed_loc_cov=True,
        ),
        "use_native_defaults": bool(use_native_defaults),
    }


def build_reco_arm_specs(
    frame: str,
    scan_mode: str,
    *,
    include_prior_ablation: bool = False,
    selected_arms: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Build exact Stage 13 reconstruction arm list for one same-frame Athena pass.

    Matches `roadmap/09_gluckstern_resolution_plan.md` §2.2 & §3 M3:
      - `3st` + `rotated`: `rot_3st_fwd`, `rot_3st_bwd`
        (+ `rot_3st_fwd_prior100`, `rot_3st_fwd_prior10k` when `include_prior_ablation=True`)
      - `3st` + `unrotated`: `unrot_3st_fwd`
      - `4st` + `rotated`: `rot_4st_fwd`, `rot_4st_bwd`, `rot_3st_fwd_paired`
      - `4st` + `unrotated`: `unrot_4st_fwd`
    """
    if frame not in ("rotated", "unrotated"):
        raise ValueError(f"Unsupported frame {frame!r}; expected 'rotated' or 'unrotated'")
    if scan_mode not in ("3st", "4st"):
        raise ValueError(f"Unsupported scan_mode {scan_mode!r}; expected '3st' or '4st'")
    if include_prior_ablation and not (frame == "rotated" and scan_mode == "3st"):
        raise ValueError(
            f"include_prior_ablation=True is only defined for frame='rotated' and "
            f"scan_mode='3st', got frame={frame!r}, scan_mode={scan_mode!r}."
        )

    mask_3st = [0, 1, 2, 3, 4, 5]
    mask_4st: list[int] = []
    specs: list[dict[str, Any]] = []

    if scan_mode == "3st" and frame == "rotated":
        specs.append(
            _make_arm_spec(
                arm_id="rot_3st_fwd",
                frame="rotated",
                scan_mode="3st",
                masked_layers=mask_3st,
                backward=False,
                write_measurements=True,
                is_primary_hit_arm=True,
                initial_variance_inflation=DEFAULT_INITIAL_VARIANCE_INFLATION,
                seed_covariance_scale=DEFAULT_SEED_COVARIANCE_SCALE,
                use_native_defaults=True,
            )
        )
        specs.append(
            _make_arm_spec(
                arm_id="rot_3st_bwd",
                frame="rotated",
                scan_mode="3st",
                masked_layers=mask_3st,
                backward=True,
                write_measurements=True,
                is_primary_hit_arm=False,
                initial_variance_inflation=DEFAULT_INITIAL_VARIANCE_INFLATION,
                seed_covariance_scale=DEFAULT_SEED_COVARIANCE_SCALE,
                use_native_defaults=True,
            )
        )
        if include_prior_ablation:
            specs.append(
                _make_arm_spec(
                    arm_id="rot_3st_fwd_prior100",
                    frame="rotated",
                    scan_mode="3st",
                    masked_layers=mask_3st,
                    backward=False,
                    write_measurements=True,
                    is_primary_hit_arm=False,
                    initial_variance_inflation=PRIOR100_INITIAL_VARIANCE_INFLATION,
                    seed_covariance_scale=PRIOR100_SEED_COVARIANCE_SCALE,
                    use_native_defaults=False,
                )
            )
            specs.append(
                _make_arm_spec(
                    arm_id="rot_3st_fwd_prior10k",
                    frame="rotated",
                    scan_mode="3st",
                    masked_layers=mask_3st,
                    backward=False,
                    write_measurements=True,
                    is_primary_hit_arm=False,
                    initial_variance_inflation=PRIOR10K_INITIAL_VARIANCE_INFLATION,
                    seed_covariance_scale=PRIOR10K_SEED_COVARIANCE_SCALE,
                    use_native_defaults=False,
                )
            )
    elif scan_mode == "3st" and frame == "unrotated":
        specs.append(
            _make_arm_spec(
                arm_id="unrot_3st_fwd",
                frame="unrotated",
                scan_mode="3st",
                masked_layers=mask_3st,
                backward=False,
                write_measurements=True,
                is_primary_hit_arm=False,
                initial_variance_inflation=DEFAULT_INITIAL_VARIANCE_INFLATION,
                seed_covariance_scale=DEFAULT_SEED_COVARIANCE_SCALE,
                use_native_defaults=True,
            )
        )
    elif scan_mode == "4st" and frame == "rotated":
        specs.append(
            _make_arm_spec(
                arm_id="rot_4st_fwd",
                frame="rotated",
                scan_mode="4st",
                masked_layers=mask_4st,
                backward=False,
                write_measurements=True,
                is_primary_hit_arm=True,
                initial_variance_inflation=DEFAULT_INITIAL_VARIANCE_INFLATION,
                seed_covariance_scale=DEFAULT_SEED_COVARIANCE_SCALE,
                use_native_defaults=True,
            )
        )
        specs.append(
            _make_arm_spec(
                arm_id="rot_4st_bwd",
                frame="rotated",
                scan_mode="4st",
                masked_layers=mask_4st,
                backward=True,
                write_measurements=True,
                is_primary_hit_arm=False,
                initial_variance_inflation=DEFAULT_INITIAL_VARIANCE_INFLATION,
                seed_covariance_scale=DEFAULT_SEED_COVARIANCE_SCALE,
                use_native_defaults=True,
            )
        )
        specs.append(
            _make_arm_spec(
                arm_id="rot_3st_fwd_paired",
                frame="rotated",
                scan_mode="4st",
                masked_layers=mask_3st,
                backward=False,
                write_measurements=True,
                is_primary_hit_arm=False,
                initial_variance_inflation=DEFAULT_INITIAL_VARIANCE_INFLATION,
                seed_covariance_scale=DEFAULT_SEED_COVARIANCE_SCALE,
                use_native_defaults=True,
            )
        )
    elif scan_mode == "4st" and frame == "unrotated":
        specs.append(
            _make_arm_spec(
                arm_id="unrot_4st_fwd",
                frame="unrotated",
                scan_mode="4st",
                masked_layers=mask_4st,
                backward=False,
                write_measurements=True,
                is_primary_hit_arm=False,
                initial_variance_inflation=DEFAULT_INITIAL_VARIANCE_INFLATION,
                seed_covariance_scale=DEFAULT_SEED_COVARIANCE_SCALE,
                use_native_defaults=True,
            )
        )

    if selected_arms is not None:
        wanted = [s.strip() for s in selected_arms if s.strip()]
        if not wanted:
            raise ValueError("selected_arms must not be empty when specified")
        by_id = {s["arm_id"]: s for s in specs}
        unknown = [aid for aid in wanted if aid not in by_id]
        if unknown:
            raise ValueError(
                f"Unknown or frame-incompatible arm(s) {unknown} for frame={frame!r}, "
                f"scan_mode={scan_mode!r}, include_prior_ablation={include_prior_ablation}. "
                f"Available: {list(by_id)}"
            )
        specs = [by_id[aid] for aid in wanted]

    validate_frame_homogeneity(specs)
    return specs


def validate_frame_homogeneity(arm_specs: Sequence[Mapping[str, Any]]) -> bool:
    """Ensure all arms mounted in one Athena process share one GeometryRotation frame."""
    if not arm_specs:
        raise ValueError("At least one reconstruction arm must be specified")
    frames = {bool(spec["geometry_rotation"]) for spec in arm_specs}
    if len(frames) != 1:
        summary = [(spec.get("arm_id"), bool(spec["geometry_rotation"])) for spec in arm_specs]
        raise ValueError(
            "Cannot mix rotated and unrotated arms in a single Athena process "
            f"(FaserActsTrackingGeometrySvc is process-global): {summary}"
        )
    ids = [str(spec["arm_id"]) for spec in arm_specs]
    if len(set(ids)) != len(ids):
        raise ValueError(f"Duplicate arm_id in single Athena pass: {ids}")
    return next(iter(frames))


def build_arm_output_paths(output_dir: Path, arm_id: str) -> dict[str, Path]:
    """Return deterministic per-arm pre-refit (`_ckf_summary`) & post-refit (`_ckf1_summary`) paths."""
    out = Path(output_dir)
    return {
        "ckf_summary_root": out / f"{arm_id}_ckf_summary.root",
        "ckf1_summary_root": out / f"{arm_id}_ckf1_summary.root",
    }


def build_full_scan_task_specs() -> list[dict[str, Any]]:
    """Build the complete 200-task Prong B full scan schedule (112 3-st + 88 4-st).

    Matches `roadmap/09_gluckstern_resolution_plan.md` §2.2 & §2.3:
      - 3-st (`z_F = -10.0 mm`): 14 energies x 2 charges x 4 shards = 112 tasks (39,200 evts)
        with `include_prior_ablation=True` on `{10, 100, 1000, 3500} GeV` (32 tasks).
      - 4-st (`z_F = -1915.0 mm`): 10 energies x 2 charges x (6 shards @ 15,25 GeV; 4 shards @ >=40 GeV)
        = 88 tasks (30,800 evts).
    """
    tasks: list[dict[str, Any]] = []
    task_index = 0

    for p_gev in SCAN_3ST_ENERGIES_GEV:
        prior_flag = p_gev in PRIOR_ABLATION_ENERGIES_GEV
        for pdg in MUON_PDGS:
            q_tag = "mup" if pdg == -13 else "mum"
            for shard_idx in range(DEFAULT_SHARDS_PER_POINT):
                p_tag = f"{int(p_gev)}GeV" if float(p_gev).is_integer() else f"{p_gev:g}GeV"
                tasks.append(
                    {
                        "task_index": task_index,
                        "batch": "S13-B1",
                        "scan_mode": "3st",
                        "shard_id": f"s13_3st_{p_tag}_{q_tag}_s{shard_idx:02d}",
                        "p_gev": float(p_gev),
                        "pdg": int(pdg),
                        "charge_true": pdg_to_charge(pdg),
                        "gun_z_mm": SCAN_3ST_GUN_Z_MM,
                        "radius_mm": DEFAULT_RADIUS_MM,
                        "theta_half_rad": DEFAULT_THETA_HALF_RAD,
                        "events": DEFAULT_EVENTS_PER_SHARD,
                        "shard_idx": shard_idx,
                        "seed": compute_task_seed(task_index),
                        "run_number": compute_task_run_number(task_index),
                        "include_prior_ablation": prior_flag,
                    }
                )
                task_index += 1

    for p_gev in SCAN_4ST_ENERGIES_GEV:
        n_shards = (
            SCAN_4ST_LOW_P_SHARDS_PER_POINT
            if p_gev in SCAN_4ST_LOW_P_EXTRA_SHARDS_GEV
            else DEFAULT_SHARDS_PER_POINT
        )
        for pdg in MUON_PDGS:
            q_tag = "mup" if pdg == -13 else "mum"
            for shard_idx in range(n_shards):
                p_tag = f"{int(p_gev)}GeV" if float(p_gev).is_integer() else f"{p_gev:g}GeV"
                tasks.append(
                    {
                        "task_index": task_index,
                        "batch": "S13-B2",
                        "scan_mode": "4st",
                        "shard_id": f"s13_4st_{p_tag}_{q_tag}_s{shard_idx:02d}",
                        "p_gev": float(p_gev),
                        "pdg": int(pdg),
                        "charge_true": pdg_to_charge(pdg),
                        "gun_z_mm": SCAN_4ST_GUN_Z_MM,
                        "radius_mm": DEFAULT_RADIUS_MM,
                        "theta_half_rad": DEFAULT_THETA_HALF_RAD,
                        "events": DEFAULT_EVENTS_PER_SHARD,
                        "shard_idx": shard_idx,
                        "seed": compute_task_seed(task_index),
                        "run_number": compute_task_run_number(task_index),
                        "include_prior_ablation": False,
                    }
                )
                task_index += 1

    return tasks


def assert_tier3_default_flags(configFlags: Any) -> dict[str, Any]:
    """Assert unmodified Tier-3 `17d5d485` default ConfigFlags before frame selection."""
    has_flag = getattr(configFlags, "hasFlag", None)
    snapshot: dict[str, Any] = {}
    mismatches: list[str] = []

    for flag_path, expected in EXPECTED_TIER3_DEFAULT_FLAGS.items():
        if callable(has_flag) and not has_flag(flag_path):
            mismatches.append(f"{flag_path}: MISSING (expected {expected!r})")
            continue
        cur = configFlags
        for part in flag_path.split("."):
            if not hasattr(cur, part):
                mismatches.append(f"{flag_path}: MISSING attribute {part!r} (expected {expected!r})")
                cur = None
                break
            cur = getattr(cur, part)
        if cur is None:
            continue
        if isinstance(expected, bool):
            actual = bool(cur)
            if actual is not expected:
                mismatches.append(f"{flag_path}: actual={actual!r} != expected={expected!r}")
            snapshot[flag_path] = actual
        elif isinstance(expected, float):
            actual = float(cur)
            if not math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-12):
                mismatches.append(f"{flag_path}: actual={actual!r} != expected={expected!r}")
            snapshot[flag_path] = actual
        else:
            if cur != expected:
                mismatches.append(f"{flag_path}: actual={cur!r} != expected={expected!r}")
            snapshot[flag_path] = cur

    if mismatches:
        raise RuntimeError(
            "Tier-3 unmodified `17d5d485` default flag assertion failed: "
            + "; ".join(mismatches)
        )
    return snapshot


def _flag_exists(configFlags: Any, flag_path: str) -> bool:
    has_flag = getattr(configFlags, "hasFlag", None)
    if callable(has_flag):
        if not has_flag(flag_path):
            return False
    cur = configFlags
    for part in flag_path.split("."):
        if not hasattr(cur, part):
            return False
        cur = getattr(cur, part)
    return True


def apply_stage14_overlay_flags(
    configFlags: Any,
    *,
    use_fixed_4st_material_map: bool | None = None,
    use_complete_fasernu04_material_map: bool | None = None,
    strip_ift_in_refit: bool | None = None,
    seed_bfield_4st: float | None = None,
) -> dict[str, Any]:
    """Apply and verify optional Stage 14/15 overlay ConfigFlags while preserving Stage 13 parity.

    When all CLI options are `None`, no overlay flags are required or mutated
    (exact Stage 13/14 backward compatibility). When `--use-complete-fasernu04-material-map`
    is `True`, verifies Stage 15 + Stage 14 overlay flags exist, sets
    `TrackingGeometry.UseCompleteFASERNU04MaterialMap = True`, sets
    `FaserActs.StripIFTInRefit = False` (or explicit override), and sets or verifies
    `FaserActs.SeedBField4StTesla`. When `--use-fixed-4st-material-map` is `True`
    (without complete FASERNU-04), preserves exact Stage 14 behavior.
    """
    if seed_bfield_4st is not None:
        b4 = float(seed_bfield_4st)
        if not (math.isfinite(b4) and b4 > 0.0):
            raise ValueError(f"--seed-bfield-4st must be finite and positive, got {seed_bfield_4st!r}")

    if use_complete_fasernu04_material_map is True:
        for req_flag in (
            "TrackingGeometry.UseCompleteFASERNU04MaterialMap",
            "TrackingGeometry.UseFixed4StMaterialMap",
            "FaserActs.StripIFTInRefit",
            "FaserActs.SeedBField4StTesla",
        ):
            if not _flag_exists(configFlags, req_flag):
                raise RuntimeError(
                    f"Stage 15 flag {req_flag!r} is missing on ConfigFlags; "
                    "is CALYPSO_OVERLAY_RUN sourced?"
                )
        configFlags.TrackingGeometry.UseCompleteFASERNU04MaterialMap = True
        if use_fixed_4st_material_map is not None:
            configFlags.TrackingGeometry.UseFixed4StMaterialMap = bool(use_fixed_4st_material_map)
        eff_strip = False if strip_ift_in_refit is None else bool(strip_ift_in_refit)
        configFlags.FaserActs.StripIFTInRefit = eff_strip
        if seed_bfield_4st is not None:
            configFlags.FaserActs.SeedBField4StTesla = float(seed_bfield_4st)
        else:
            actual_b4 = float(configFlags.FaserActs.SeedBField4StTesla)
            if not math.isclose(
                actual_b4,
                EXPECTED_STAGE14_SEED_BFIELD_4ST_TESLA,
                rel_tol=1e-9,
                abs_tol=1e-12,
            ):
                raise RuntimeError(
                    "Stage 15 default FaserActs.SeedBField4StTesla mismatch: "
                    f"actual={actual_b4!r} != expected={EXPECTED_STAGE14_SEED_BFIELD_4ST_TESLA!r}"
                )
    else:
        if use_complete_fasernu04_material_map is False:
            if _flag_exists(configFlags, "TrackingGeometry.UseCompleteFASERNU04MaterialMap"):
                configFlags.TrackingGeometry.UseCompleteFASERNU04MaterialMap = False

        if use_fixed_4st_material_map is True:
            for req_flag in (
                "TrackingGeometry.UseFixed4StMaterialMap",
                "FaserActs.StripIFTInRefit",
                "FaserActs.SeedBField4StTesla",
            ):
                if not _flag_exists(configFlags, req_flag):
                    raise RuntimeError(
                        f"Stage 14 flag {req_flag!r} is missing on ConfigFlags; "
                        "is CALYPSO_OVERLAY_RUN sourced?"
                    )
            configFlags.TrackingGeometry.UseFixed4StMaterialMap = True
            eff_strip = False if strip_ift_in_refit is None else bool(strip_ift_in_refit)
            configFlags.FaserActs.StripIFTInRefit = eff_strip
            if seed_bfield_4st is not None:
                configFlags.FaserActs.SeedBField4StTesla = float(seed_bfield_4st)
            else:
                actual_b4 = float(configFlags.FaserActs.SeedBField4StTesla)
                if not math.isclose(
                    actual_b4,
                    EXPECTED_STAGE14_SEED_BFIELD_4ST_TESLA,
                    rel_tol=1e-9,
                    abs_tol=1e-12,
                ):
                    raise RuntimeError(
                        "Stage 14 default FaserActs.SeedBField4StTesla mismatch: "
                        f"actual={actual_b4!r} != expected={EXPECTED_STAGE14_SEED_BFIELD_4ST_TESLA!r}"
                    )
        else:
            if use_fixed_4st_material_map is False:
                if _flag_exists(configFlags, "TrackingGeometry.UseFixed4StMaterialMap"):
                    configFlags.TrackingGeometry.UseFixed4StMaterialMap = False
            if strip_ift_in_refit is not None:
                if not _flag_exists(configFlags, "FaserActs.StripIFTInRefit"):
                    raise RuntimeError(
                        "Stage 14 flag 'FaserActs.StripIFTInRefit' is missing on ConfigFlags; "
                        "is CALYPSO_OVERLAY_RUN sourced?"
                    )
                configFlags.FaserActs.StripIFTInRefit = bool(strip_ift_in_refit)
            if seed_bfield_4st is not None:
                if not _flag_exists(configFlags, "FaserActs.SeedBField4StTesla"):
                    raise RuntimeError(
                        "Stage 14 flag 'FaserActs.SeedBField4StTesla' is missing on ConfigFlags; "
                        "is CALYPSO_OVERLAY_RUN sourced?"
                    )
                configFlags.FaserActs.SeedBField4StTesla = float(seed_bfield_4st)

    snapshot: dict[str, Any] = {}
    if _flag_exists(configFlags, "TrackingGeometry.UseCompleteFASERNU04MaterialMap"):
        snapshot["TrackingGeometry.UseCompleteFASERNU04MaterialMap"] = bool(
            configFlags.TrackingGeometry.UseCompleteFASERNU04MaterialMap
        )
    if _flag_exists(configFlags, "TrackingGeometry.UseFixed4StMaterialMap"):
        snapshot["TrackingGeometry.UseFixed4StMaterialMap"] = bool(
            configFlags.TrackingGeometry.UseFixed4StMaterialMap
        )
    if _flag_exists(configFlags, "FaserActs.StripIFTInRefit"):
        snapshot["FaserActs.StripIFTInRefit"] = bool(configFlags.FaserActs.StripIFTInRefit)
    if _flag_exists(configFlags, "FaserActs.SeedBField4StTesla"):
        snapshot["FaserActs.SeedBField4StTesla"] = float(configFlags.FaserActs.SeedBField4StTesla)
    return snapshot


def extract_resolved_material_map(acc: Any) -> str:
    """Return `FaserActsTrackingGeometrySvc.MaterialMapInputFile` from a ComponentAccumulator."""
    get_svc = getattr(acc, "getService", None)
    if not callable(get_svc):
        return ""
    try:
        svc = get_svc("FaserActsTrackingGeometrySvc")
    except Exception:
        return ""
    return str(getattr(svc, "MaterialMapInputFile", "") or "").strip()


def verify_effective_material_map_resolution(
    *,
    resolved_material_map: str,
    material_source: str,
    geometry_rotation: bool | None = None,
    use_complete_fasernu04_material_map: bool | None = None,
) -> dict[str, Any]:
    """Fail-fast check asserting Stage 15 complete FASERNU-04 material map & frame resolved.

    Inspects `Path(resolved).name` (basename ONLY — never parent directory names, because
    `_expandGzipMaterialMap` uses a `faser_rotated_material_*` temp directory for both frames).
    """
    resolved = str(resolved_material_map or "").strip()
    basename = Path(resolved).name if resolved else ""
    basename_lower = basename.lower()
    required = use_complete_fasernu04_material_map is True
    if required:
        if not resolved:
            raise RuntimeError(
                "Stage 15 --use-complete-fasernu04-material-map is enabled, but "
                "FaserActsTrackingGeometrySvc.MaterialMapInputFile is empty "
                f"(material_source={material_source!r})."
            )
        if COMPLETE_FASERNU04_MATERIAL_TOKEN not in basename:
            raise RuntimeError(
                "Stage 15 --use-complete-fasernu04-material-map requires resolved material map "
                f"basename containing {COMPLETE_FASERNU04_MATERIAL_TOKEN!r}, got basename={basename!r} "
                f"(full path={resolved!r}, material_source={material_source!r})."
            )
        if geometry_rotation is True and "rotated-rowmajor" not in basename_lower:
            raise RuntimeError(
                "Stage 15 rotated frame (GeometryRotation=True) requires resolved complete "
                f"material map basename containing 'rotated-rowmajor', got basename={basename!r} "
                f"(full path={resolved!r}, material_source={material_source!r})."
            )
        if geometry_rotation is False and "rotated" in basename_lower:
            raise RuntimeError(
                "Stage 15 unrotated frame (GeometryRotation=False) forbids 'rotated' in resolved "
                f"complete material map basename, got basename={basename!r} "
                f"(full path={resolved!r}, material_source={material_source!r})."
            )
    return {
        "required_token": COMPLETE_FASERNU04_MATERIAL_TOKEN if required else "",
        "geometry_rotation": geometry_rotation,
        "resolved_material_map": resolved,
        "resolved_basename": basename,
        "verified": (COMPLETE_FASERNU04_MATERIAL_TOKEN in basename) if required else bool(resolved),
    }


def _is_path_under_dir(path_str: str, raw_dir: str, real_dir: str) -> bool:
    raw_prefix = raw_dir.rstrip("/") + "/"
    real_prefix = real_dir.rstrip("/") + "/"
    if path_str.startswith(raw_prefix) or path_str.startswith(real_prefix):
        return True
    try:
        rp = os.path.realpath(path_str)
    except OSError:
        return False
    return rp.startswith(real_prefix)


def assert_overlay_libs_loaded(
    loaded_libs: Sequence[str],
    *,
    overlay_run: str | None = None,
    require_overlay: bool | None = None,
    required_prefixes: Sequence[str] = REQUIRED_OVERLAY_LIB_PREFIXES,
) -> dict[str, Any]:
    """Assert required tracking shared libraries resolved from `CALYPSO_OVERLAY_RUN`.

    Active when `REQUIRE_CALYPSO_OVERLAY=1` (or `require_overlay=True`). No-op when
    unset/False so Stage 13 runs remain 100% backward-compatible.
    """
    req = (
        os.environ.get("REQUIRE_CALYPSO_OVERLAY", "").strip() == "1"
        if require_overlay is None
        else bool(require_overlay)
    )
    ov_dir = (
        os.environ.get("CALYPSO_OVERLAY_RUN", "").strip()
        if overlay_run is None
        else str(overlay_run).strip()
    )
    if not req:
        return {
            "required": False,
            "overlay_run": ov_dir,
            "verified": False,
            "matched_libs": [],
        }
    if not ov_dir:
        raise RuntimeError(
            "REQUIRE_CALYPSO_OVERLAY=1 is set, but CALYPSO_OVERLAY_RUN is empty."
        )

    real_ov_dir = os.path.realpath(ov_dir)
    matched: list[str] = []
    problems: list[str] = []

    for prefix in required_prefixes:
        hits = [p for p in loaded_libs if os.path.basename(p).startswith(prefix)]
        if not hits:
            problems.append(f"{prefix}: not found in loaded_libs")
            continue
        in_overlay = [p for p in hits if _is_path_under_dir(p, ov_dir, real_ov_dir)]
        outside = [p for p in hits if not _is_path_under_dir(p, ov_dir, real_ov_dir)]
        if not in_overlay:
            problems.append(
                f"{prefix}: loaded only outside CALYPSO_OVERLAY_RUN ({ov_dir}): {outside}"
            )
        elif outside:
            problems.append(
                f"{prefix}: mixed overlay and non-overlay loads: in={in_overlay}, out={outside}"
            )
        else:
            matched.extend(in_overlay)

    if problems:
        raise RuntimeError(
            "Runtime CALYPSO_OVERLAY_RUN library verification failed: " + "; ".join(problems)
        )

    return {
        "required": True,
        "overlay_run": ov_dir,
        "verified": True,
        "matched_libs": sorted(set(matched)),
    }


def select_primary_muon(
    particles: Sequence[Mapping[str, Any]],
) -> Mapping[str, Any] | None:
    """Select the primary gun muon from a list of HepMC3 particle dicts.

    Prefers primary generator muons (`0 < barcode < 200000`, `abs(pdg) == 13`)
    over G4 continuation vertices (`barcode >= 1000000`) and secondaries
    (`barcode >= 200000`), tie-breaking by smallest barcode and earliest `z0_F`.
    """
    muons = [p for p in particles if abs(int(p.get("pdg", 0))) == 13]
    if not muons:
        return None

    def _rank(p: Mapping[str, Any]) -> tuple[int, int, float]:
        bc = int(p.get("barcode", 0))
        is_primary = 0 if (0 < bc < 200000) else 1
        bc_key = bc if bc > 0 else 10**9
        z_val = float(p.get("z0_F", 0.0))
        return (is_primary, bc_key, z_val)

    return min(muons, key=_rank)


def parse_proc_maps_libs(
    proc_maps_text: str,
    keywords: Sequence[str] = TRACKING_LIB_KEYWORDS,
) -> list[str]:
    """Extract sorted unique loaded `.so` library paths matching FASER packages."""
    libs: set[str] = set()
    for line in proc_maps_text.splitlines():
        parts = line.split()
        if not parts:
            continue
        path = parts[-1]
        if ".so" not in path or not path.startswith("/"):
            continue
        if any(f"/lib{kw}" in path or f"/{kw}" in path for kw in keywords):
            libs.add(path)
    return sorted(libs)


def collect_loaded_libs() -> list[str]:
    proc_maps = Path("/proc/self/maps")
    if not proc_maps.is_file():
        return []
    try:
        return parse_proc_maps_libs(proc_maps.read_text(errors="replace"))
    except OSError:
        return []


def detect_calypso_git_sha(
    explicit_sha: str | None = None,
    calypso_source: str | Path | None = None,
) -> str:
    if explicit_sha and explicit_sha.strip():
        return explicit_sha.strip()
    env_sha = os.environ.get("FASER_CALYPSO_GIT_SHA") or os.environ.get("CALYPSO_GIT_SHA")
    if env_sha and env_sha.strip():
        return env_sha.strip()
    if calypso_source:
        src = Path(calypso_source)
        if src.exists():
            try:
                return subprocess.check_output(
                    ["git", "-C", str(src), "rev-parse", "HEAD"],
                    text=True,
                    stderr=subprocess.DEVNULL,
                ).strip()
            except Exception:
                pass
    return "unknown"


def atomic_write_json(path: Path, payload: Any) -> None:
    """Write JSON atomically via sibling `.tmp` + rename so no partial files remain."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(target)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def emit_effective_config_log(payload: Mapping[str, Any]) -> str:
    """Print single-line structured `FASER_EFFECTIVE_CONFIG_JSON={...}` to stdout."""
    compact = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    line = f"FASER_EFFECTIVE_CONFIG_JSON={compact}"
    print(line, flush=True)
    return line


# ---------------------------------------------------------------------------
# Isolated Multi-Arm CKF2 Mounting & Verification (Zero Physics Mutation)
# ---------------------------------------------------------------------------


def _clone_or_create_tool(
    parent_comp: Any,
    attr_name: str,
    comp_cls: Any,
    new_name: str,
) -> Any:
    """Clone an existing private Gaudi sub-tool with a unique name, preserving properties."""
    current = getattr(parent_comp, attr_name, None)
    if current is not None and callable(getattr(current, "clone", None)):
        cloned = current.clone(new_name)
    else:
        cloned = comp_cls(new_name)
    setattr(parent_comp, attr_name, cloned)
    return cloned


def _assert_close(label: str, actual: float, expected: float, rtol: float = 1e-9) -> None:
    if not math.isclose(float(actual), float(expected), rel_tol=rtol, abs_tol=1e-15):
        raise RuntimeError(
            f"Effective property mismatch for {label}: actual={actual!r}, expected={expected!r}"
        )


def _configure_stage13_ckf_arm(
    acc: Any,
    configFlags: Any,
    *,
    arm_spec: Mapping[str, Any],
    arm_paths: Mapping[str, Path],
    ckf2_cfg_fn: Any,
    comp_factory: Any,
) -> tuple[Any, dict[str, Any]]:
    """Mount one isolated `CKF2Cfg` arm with uniquely cloned private sub-tools and dual writers.

    Captures BOTH:
      - pre-refit `*_ckf_summary.root` (`writeMeasurements=True` for sign-bug-free 3D hits)
      - post-refit `*_ckf1_summary.root` (`KalmanFitterTool1.noDiagnostics=False`, `SummaryWriter=True`)
    while preserving unmodified Tier-3 `17d5d485` physics on default arms and explicitly
    applying `initialVarianceInflation` + `KalmanFitterTool1.SeedCovarianceScale` on
    prior-inflation ablation arms.
    """
    arm_id = str(arm_spec["arm_id"])
    alg_name = f"CKF2_{arm_id}"
    out_coll = f"CKFTrackCollection_{arm_id}"
    use_native_defaults = bool(arm_spec["use_native_defaults"])
    write_measurements = bool(arm_spec["write_measurements"])

    ckf_kwargs: dict[str, Any] = {
        "name": alg_name,
        "actsOutputTag": f"s13_{arm_id}",
        "maskedLayers": list(arm_spec["masked_layers"]),
        "OutputCollection": out_coll,
        "BackwardPropagation": bool(arm_spec["backward"]),
        "noDiagnostics": False,
        "SummaryWriter": True,
        "StatesWriter": False,
        "seedWriter": False,
        "alignmentWriter": False,
        "PerformanceWriter": False,
        "ActsLogging": "INFO",
        "writeMeasurements": write_measurements,
    }
    if not use_native_defaults:
        ckf_kwargs["initialVarianceInflation"] = list(arm_spec["initial_variance_inflation"])

    ckf_acc = ckf2_cfg_fn(configFlags, **ckf_kwargs)
    ckf_alg = ckf_acc.getEventAlgo(alg_name)

    # Uniquely clone ALL private sub-tools so multi-arm passes have zero shared mutable state
    track_seed = _clone_or_create_tool(
        ckf_alg,
        "TrackSeed",
        comp_factory.CircleFitTrackSeedTool,
        f"TrackSeed_{arm_id}",
    )
    _clone_or_create_tool(
        ckf_alg,
        "CreateTrkTrackTool",
        comp_factory.CreateTrkTrackTool,
        f"ckfCreateTrkTool_{arm_id}",
    )
    fitter = _clone_or_create_tool(
        ckf_alg,
        "KalmanFitterTool1",
        comp_factory.KalmanFitterTool,
        f"fitterTool1_{arm_id}",
    )
    _clone_or_create_tool(
        fitter,
        "CreateTrkTrackTool",
        comp_factory.CreateTrkTrackTool,
        f"refitCreateTrkTool_{arm_id}",
    )
    refit_summary_writer = _clone_or_create_tool(
        fitter,
        "RootTrajectorySummaryWriterTool",
        comp_factory.RootTrajectorySummaryWriterTool,
        f"RefitSummaryWriter_{arm_id}",
    )
    refit_states_writer = _clone_or_create_tool(
        fitter,
        "RootTrajectoryStatesWriterTool",
        comp_factory.RootTrajectoryStatesWriterTool,
        f"RefitStatesWriter_{arm_id}",
    )
    ckf_summary_writer = _clone_or_create_tool(
        ckf_alg,
        "RootTrajectorySummaryWriterTool",
        comp_factory.RootTrajectorySummaryWriterTool,
        f"SummaryWriter_{arm_id}",
    )
    ckf_states_writer = _clone_or_create_tool(
        ckf_alg,
        "RootTrajectoryStatesWriterTool",
        comp_factory.RootTrajectoryStatesWriterTool,
        f"StatesWriter_{arm_id}",
    )
    ckf_seed_writer = _clone_or_create_tool(
        ckf_alg,
        "RootSeedWriterTool",
        comp_factory.RootSeedWriterTool,
        f"SeedWriter_{arm_id}",
    )
    if hasattr(ckf_alg, "RootAlignmentDerivativesWriterTool"):
        align_writer = _clone_or_create_tool(
            ckf_alg,
            "RootAlignmentDerivativesWriterTool",
            comp_factory.RootAlignmentDerivativesWriterTool,
            f"AlignWriter_{arm_id}",
        )
        align_writer.writeAlignment = False

    # Pre-refit CKF diagnostic summary writer (explicit scratch path; disable seed/states writers)
    ckf_summary_writer.noDiagnostics = False
    ckf_summary_writer.FilePath = str(arm_paths["ckf_summary_root"])
    ckf_summary_writer.writeMeasurements = write_measurements
    ckf_states_writer.noDiagnostics = True
    ckf_seed_writer.noDiagnostics = True

    # Post-refit KalmanFitterTool1 diagnostic summary writer (zero physics mutation; ActsLogging stays INFO)
    fitter.noDiagnostics = False
    fitter.ActsLogging = "INFO"
    fitter.SummaryWriter = True
    fitter.StatesWriter = False
    if not use_native_defaults:
        fitter.SeedCovarianceScale = float(arm_spec["seed_covariance_scale"])
    refit_states_writer.noDiagnostics = True
    refit_summary_writer.noDiagnostics = False
    refit_summary_writer.FilePath = str(arm_paths["ckf1_summary_root"])
    refit_summary_writer.writeMeasurements = False

    # Assert effective applied seed & refit parameters match the exact Stage 13 specification
    exp_cov = arm_spec["expected_seed_covariance"]
    _assert_close(f"{arm_id}.TrackSeed.covLoc0", float(track_seed.covLoc0), exp_cov["covLoc0"])
    _assert_close(f"{arm_id}.TrackSeed.covLoc1", float(track_seed.covLoc1), exp_cov["covLoc1"])
    _assert_close(f"{arm_id}.TrackSeed.covPhi", float(track_seed.covPhi), exp_cov["covPhi"])
    _assert_close(f"{arm_id}.TrackSeed.covTheta", float(track_seed.covTheta), exp_cov["covTheta"])
    _assert_close(f"{arm_id}.TrackSeed.covQOverP", float(track_seed.covQOverP), exp_cov["covQOverP"])
    _assert_close(
        f"{arm_id}.TrackSeed.std_cluster",
        float(track_seed.std_cluster),
        DEFAULT_STD_CLUSTER_MM,
    )
    _assert_close(
        f"{arm_id}.TrackSeed.SeedBFieldTesla",
        float(track_seed.SeedBFieldTesla),
        EXPECTED_TIER3_DEFAULT_FLAGS["FaserActs.SeedBFieldTesla"],
    )
    if not bool(track_seed.UseLocalTangent):
        raise RuntimeError(f"{arm_id}.TrackSeed.UseLocalTangent unexpectedly False")
    if not bool(track_seed.FixGetYNaN):
        raise RuntimeError(f"{arm_id}.TrackSeed.FixGetYNaN unexpectedly False")
    if not bool(ckf_alg.IsolateCandidateSmoothing):
        raise RuntimeError(f"{arm_id}.CKF2.IsolateCandidateSmoothing unexpectedly False")
    _assert_close(
        f"{arm_id}.KalmanFitterTool1.SeedCovarianceScale",
        float(fitter.SeedCovarianceScale),
        float(arm_spec["seed_covariance_scale"]),
    )

    stage14_applied: dict[str, Any] = {}
    if _flag_exists(configFlags, "FaserActs.SeedBField4StTesla") and hasattr(
        track_seed, "SeedBField4StTesla"
    ):
        _assert_close(
            f"{arm_id}.TrackSeed.SeedBField4StTesla",
            float(track_seed.SeedBField4StTesla),
            float(configFlags.FaserActs.SeedBField4StTesla),
        )
        stage14_applied["SeedBField4StTesla"] = float(track_seed.SeedBField4StTesla)
    if _flag_exists(configFlags, "FaserActs.StripIFTInRefit") and hasattr(
        fitter, "StripIFTInRefit"
    ):
        if bool(fitter.StripIFTInRefit) is not bool(configFlags.FaserActs.StripIFTInRefit):
            raise RuntimeError(
                f"{arm_id}.KalmanFitterTool1.StripIFTInRefit={fitter.StripIFTInRefit!r} "
                f"!= flag {configFlags.FaserActs.StripIFTInRefit!r}"
            )
        stage14_applied["StripIFTInRefit"] = bool(fitter.StripIFTInRefit)

    acc.merge(ckf_acc)

    applied_record: dict[str, Any] = {
        "arm_id": arm_id,
        "alg_name": alg_name,
        "output_collection": out_coll,
        "frame": arm_spec["frame"],
        "geometry_rotation": bool(arm_spec["geometry_rotation"]),
        "scan_mode": arm_spec["scan_mode"],
        "masked_layers": list(arm_spec["masked_layers"]),
        "backward": bool(arm_spec["backward"]),
        "write_measurements": write_measurements,
        "is_primary_hit_arm": bool(arm_spec["is_primary_hit_arm"]),
        "use_native_defaults": use_native_defaults,
        "initialVarianceInflation": list(arm_spec["initial_variance_inflation"]),
        "seed_covariance": {
            "covLoc0": float(track_seed.covLoc0),
            "covLoc1": float(track_seed.covLoc1),
            "covPhi": float(track_seed.covPhi),
            "covTheta": float(track_seed.covTheta),
            "covQOverP": float(track_seed.covQOverP),
            "std_cluster": float(track_seed.std_cluster),
        },
        "SeedBFieldTesla": float(track_seed.SeedBFieldTesla),
        "UseLocalTangent": bool(track_seed.UseLocalTangent),
        "FixGetYNaN": bool(track_seed.FixGetYNaN),
        "IsolateCandidateSmoothing": bool(ckf_alg.IsolateCandidateSmoothing),
        "SeedCovarianceScale": float(fitter.SeedCovarianceScale),
        "effective_refit_diag_scale": 10.0 * float(fitter.SeedCovarianceScale),
        "ckf_summary_root": str(arm_paths["ckf_summary_root"]),
        "ckf1_summary_root": str(arm_paths["ckf1_summary_root"]),
    }
    if stage14_applied:
        applied_record.update(stage14_applied)
    return ckf_alg, applied_record


# ---------------------------------------------------------------------------
# Subcommand 1: simulate
# ---------------------------------------------------------------------------


def cmd_simulate(args: argparse.Namespace) -> int:
    t0 = time.monotonic()

    # Zero custom G4 env hooks — strictly unmodified Tier-3 17d5d485 Geant4 simulation
    os.environ.pop("FASER_PLANE_LOCAL_TRUTH_FILE", None)
    os.environ.pop("FASER_SCT_LOCAL_TRUTH_FILE", None)

    scan_mode = args.scan_mode
    if args.gun_z_mm is not None:
        gun_z_mm = validate_gun_z_mm(float(args.gun_z_mm), scan_mode=scan_mode)
        if scan_mode is None:
            scan_mode = (
                "3st"
                if (SCAN_3ST_AIR_GAP_MM[0] < gun_z_mm < SCAN_3ST_AIR_GAP_MM[1])
                else "4st"
            )
    elif scan_mode is not None:
        gun_z_mm = default_gun_z_mm(scan_mode)
    else:
        raise ValueError("simulate requires either --gun-z-mm or --scan-mode")
    seed = (
        int(args.seed)
        if args.seed is not None
        else compute_task_seed(int(args.task_index))
    )
    run_number = (
        int(args.run_number)
        if args.run_number is not None
        else (
            compute_task_run_number(int(args.task_index))
            if args.task_index is not None
            else DEFAULT_RUN_BASE
        )
    )
    events = int(args.events)
    if events <= 0:
        raise ValueError(f"--events must be positive for simulate, got {events}")

    gun_spec = build_gun_dict(
        pdg=int(args.pdg),
        p_gev=float(args.p_gev),
        gun_z_mm=gun_z_mm,
        seed=seed,
        radius_mm=float(args.radius_mm),
        theta_half_rad=float(args.theta_half_rad),
        scan_mode=scan_mode,
    )

    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path = (
        Path(args.meta_json).resolve()
        if args.meta_json is not None
        else (out_path.parent / "sim_meta.json")
    )

    # Deterministic seeding for RadialPosSampler (uses Python's random module)
    random.seed(seed)

    from AthenaCommon.Configurable import Configurable
    from AthenaConfiguration.Enums import BeamType, ProductionStep
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.DetectorConfigFlags import setupDetectorsFromList
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from Campaigns.Utils import Campaign
    from FaserParticleGun.FaserParticleGunConfig import FaserParticleGunCfg
    from G4FaserAlg.G4FaserAlgConfig import G4FaserAlgCfg, getG4FaserAlgItemList
    from McEventSelector.McEventSelectorConfig import McEventSelectorCfg
    from OutputStreamAthenaPool.OutputStreamConfig import OutputStreamCfg
    from xAODEventInfoCnv.xAODEventInfoCnvConfig import EventInfoCnvAlgCfg
    from xAODMetaDataCnv.InfileMetaDataConfig import SetupMetaDataForStreamCfg

    Configurable.configurableRun3Behavior = True
    flags = initConfigFlags()
    default_flags_snapshot = assert_tier3_default_flags(flags)

    flags.Input.isMC = True
    flags.Input.ProjectName = "mc24"
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.IOVDb.GlobalTag = DEFAULT_CONDITIONS
    flags.GeoModel.FaserVersion = DEFAULT_GEOMETRY
    flags.Concurrency.NumThreads = 0
    flags.Concurrency.NumConcurrentEvents = 1
    setupDetectorsFromList(flags, list(FULL_DETECTORS), toggle_geometry=True)
    flags.Exec.MaxEvents = events

    flags.Common.ProductionStep = ProductionStep.Simulation
    flags.Input.RunNumbers = [run_number]
    flags.Input.LumiBlockNumbers = [1]
    flags.Input.OverrideRunNumber = True
    flags.Input.MCCampaign = Campaign.Unknown
    flags.Input.TypedCollections = []
    flags.Input.MetadataItems = []
    flags.Beam.Type = BeamType.Collisions
    flags.Sim.PhysicsList = DEFAULT_PHYSICS_LIST
    flags.Sim.ReleaseGeoModel = False
    flags.Sim.IncludeParentsInG4Event = True

    # Pass a copy because FaserParticleGunCfg deletes the "Generator" key in place
    if flags.hasFlag("Sim.Gun"):
        flags.Sim.Gun = dict(gun_spec)
    else:
        flags.addFlag("Sim.Gun", dict(gun_spec))
    if flags.hasFlag("Input.InitialTimeStamp"):
        flags.Input.InitialTimeStamp = 0
    else:
        flags.addFlag("Input.InitialTimeStamp", 0)

    flags.Output.HITSFileName = str(out_path)
    flags.lock()

    acc = MainServicesCfg(flags)
    acc.merge(FaserParticleGunCfg(flags), sequenceName="AthBeginSeq")
    acc.merge(McEventSelectorCfg(flags))
    acc.merge(EventInfoCnvAlgCfg(flags, disableBeamSpot=True))
    acc.merge(G4FaserAlgCfg(flags))
    acc.merge(
        OutputStreamCfg(
            flags,
            "HITS",
            ItemList=getG4FaserAlgItemList(flags),
            disableEventTag=True,
            AcceptAlgs=["G4FaserAlg"],
        )
    )
    acc.merge(SetupMetaDataForStreamCfg(flags, "HITS", AcceptAlgs=["G4FaserAlg"]))
    # Note: Do NOT call acc.foreach_component("*").OutputLevel here because
    # FaserParticleGunCfg registers ParticleGun (PyAthena.Alg), which lacks
    # GaudiConfig2 `_descriptors` and crashes PropSetterProxy.py:65.
    acc.getService("MessageSvc").defaultLimit = 20

    sc = acc.run(maxEvents=events)
    success = bool(sc.isSuccess()) and out_path.is_file() and out_path.stat().st_size > 0
    meta = {
        "schema_version": SCHEMA_VERSION,
        "stage": "simulate",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "success": success,
        "wall_seconds": round(time.monotonic() - t0, 3),
        "calypso_git_sha": detect_calypso_git_sha(args.calypso_git_sha, args.calypso_source),
        "geometry": DEFAULT_GEOMETRY,
        "conditions": DEFAULT_CONDITIONS,
        "physics_list": DEFAULT_PHYSICS_LIST,
        "detectors": list(FULL_DETECTORS),
        "scan_mode": scan_mode,
        "events": events,
        "pdg": int(gun_spec["pid"]),
        "charge_true": pdg_to_charge(int(gun_spec["pid"])),
        "p_gev": float(args.p_gev),
        "energy_mev": float(gun_spec["energy"]),
        "gun_z_mm": float(gun_spec["z"]),
        "radius_mm": float(args.radius_mm),
        "theta_half_rad": float(args.theta_half_rad),
        "seed": seed,
        "run_number": run_number,
        "output_hits": str(out_path),
        "output_size_bytes": out_path.stat().st_size if out_path.is_file() else 0,
        "default_flags_snapshot": default_flags_snapshot,
        "loaded_libs": collect_loaded_libs(),
    }
    atomic_write_json(meta_path, meta)
    return 0 if success else 1


# ---------------------------------------------------------------------------
# Subcommand 2: digitize
# ---------------------------------------------------------------------------


def cmd_digitize(args: argparse.Namespace) -> int:
    t0 = time.monotonic()

    in_path = Path(args.input).resolve()
    if not in_path.is_file():
        raise FileNotFoundError(f"Input HITS file not found: {in_path}")
    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path = (
        Path(args.meta_json).resolve()
        if args.meta_json is not None
        else (out_path.parent / "digi_meta.json")
    )
    events = int(args.events)

    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from AthenaPoolCnvSvc.PoolWriteConfig import PoolWriteCfg
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.DetectorConfigFlags import setupDetectorsFromList
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from FaserSCT_Digitization.FaserSCT_DigitizationConfigNew import (
        FaserSCT_DigitizationCfg,
    )
    from OutputStreamAthenaPool.OutputStreamConfig import OutputStreamCfg
    from xAODMetaDataCnv.InfileMetaDataConfig import SetupMetaDataForStreamCfg

    Configurable.configurableRun3Behavior = True
    flags = initConfigFlags()
    default_flags_snapshot = assert_tier3_default_flags(flags)

    flags.Input.isMC = True
    flags.Input.ProjectName = "mc24"
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.IOVDb.GlobalTag = DEFAULT_CONDITIONS
    flags.GeoModel.FaserVersion = DEFAULT_GEOMETRY
    flags.Concurrency.NumThreads = 0
    flags.Concurrency.NumConcurrentEvents = 1
    setupDetectorsFromList(flags, list(FULL_DETECTORS), toggle_geometry=True)
    flags.Input.Files = [str(in_path)]
    flags.Output.RDOFileName = str(out_path)
    flags.Digitization.EnableTruth = True
    flags.Beam.NumberOfCollisions = 0.0
    flags.Exec.MaxEvents = events
    flags.lock()

    acc = MainServicesCfg(flags)
    acc.merge(PoolReadCfg(flags))
    acc.merge(PoolWriteCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    acc.merge(FaserSCT_DigitizationCfg(flags))
    acc.merge(OutputStreamCfg(flags, "RDO", ItemList=list(RDO_ITEM_LIST)))
    acc.merge(SetupMetaDataForStreamCfg(flags, "RDO"))
    acc.foreach_component("*").OutputLevel = INFO
    acc.getService("MessageSvc").defaultLimit = 20

    sc = acc.run(maxEvents=events)
    success = bool(sc.isSuccess()) and out_path.is_file() and out_path.stat().st_size > 0
    meta = {
        "schema_version": SCHEMA_VERSION,
        "stage": "digitize",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "success": success,
        "wall_seconds": round(time.monotonic() - t0, 3),
        "calypso_git_sha": detect_calypso_git_sha(args.calypso_git_sha, args.calypso_source),
        "geometry": DEFAULT_GEOMETRY,
        "conditions": DEFAULT_CONDITIONS,
        "enable_truth": True,
        "number_of_collisions": 0.0,
        "rdo_item_list": list(RDO_ITEM_LIST),
        "events": events,
        "input_hits": str(in_path),
        "output_rdo": str(out_path),
        "output_size_bytes": out_path.stat().st_size if out_path.is_file() else 0,
        "default_flags_snapshot": default_flags_snapshot,
        "loaded_libs": collect_loaded_libs(),
    }
    atomic_write_json(meta_path, meta)
    return 0 if success else 1


# ---------------------------------------------------------------------------
# Subcommand 3: reconstruct
# ---------------------------------------------------------------------------


def _extract_hepmc_barcode(particle: Any) -> int:
    if hasattr(particle, "barcode"):
        try:
            return int(particle.barcode())
        except Exception:
            pass
    if hasattr(particle, "attribute_as_string"):
        try:
            s_bc = str(particle.attribute_as_string("barcode")).strip()
            if s_bc.lstrip("-").isdigit():
                return int(s_bc)
        except Exception:
            pass
    if hasattr(particle, "id"):
        try:
            return int(particle.id())
        except Exception:
            pass
    return 0


def _hepmc_scales(gen_event: Any = None) -> tuple[float, float]:
    """Return `(momentum_to_gev, length_to_mm)` for Athena `TruthEvent` HepMC3 events.

    IMPORTANT: Athena `GeneratorModules/EvgenAlg.py:61` instantiates `HepMC3::GenEvent()`
    with default `Units::MomentumUnit = Units::GEV (1)` while `ParticleGun` populates
    numerical four-momenta in MeV without calling `set_units(MEV, MM)`. Every Calypso/Athena
    reader (`FaserInputConverter.cxx`, `RootTrajectorySummaryWriterTool.cxx:833-834`,
    `stage11_muon_gun_sim.py:390`) therefore unconditionally converts Athena `TruthEvent`
    momenta as MeV -> GeV (`1e-3`) and positions as mm -> mm (`1.0`).
    """
    _ = gen_event
    return 1.0e-3, 1.0


def extract_truth_gun_record(
    gen_event: Any,
    *,
    source_entry: int,
    event_nr: int,
) -> dict[str, Any]:
    """Extract primary muon gun truth record from one Athena HepMC3 `GenEvent`."""
    rec: dict[str, Any] = {
        "source_entry": int(source_entry),
        "event_nr": int(event_nr),
        "pdg": 0,
        "charge": 0,
        "barcode": 0,
        "x0_F": None,
        "y0_F": None,
        "z0_F": None,
        "px0_GeV": None,
        "py0_GeV": None,
        "pz0_GeV": None,
        "p0_GeV": None,
        "tx0_F": None,
        "ty0_F": None,
    }
    if gen_event is None:
        return rec

    mom_scale, len_scale = _hepmc_scales(gen_event)
    candidates: list[dict[str, Any]] = []
    for p in gen_event.particles():
        pdg_val = int(p.pdg_id())
        if abs(pdg_val) != 13:
            continue
        bc = _extract_hepmc_barcode(p)
        mom = p.momentum()
        px = float(mom.px()) * mom_scale
        py = float(mom.py()) * mom_scale
        pz = float(mom.pz()) * mom_scale
        pmag = math.sqrt(px * px + py * py + pz * pz)
        pv = p.production_vertex()
        if pv is not None:
            pos = pv.position()
            x0 = float(pos.x()) * len_scale
            y0 = float(pos.y()) * len_scale
            z0 = float(pos.z()) * len_scale
        else:
            x0, y0, z0 = 0.0, 0.0, 0.0
        candidates.append(
            {
                "pdg": pdg_val,
                "charge": pdg_to_charge(pdg_val),
                "barcode": bc,
                "x0_F": x0,
                "y0_F": y0,
                "z0_F": z0,
                "px0_GeV": px,
                "py0_GeV": py,
                "pz0_GeV": pz,
                "p0_GeV": pmag,
                "tx0_F": (px / pz) if abs(pz) > 1.0e-12 else None,
                "ty0_F": (py / pz) if abs(pz) > 1.0e-12 else None,
            }
        )
    primary = select_primary_muon(candidates)
    if primary is not None:
        rec.update(primary)
    return rec


def _read_event_nr(evt_store: Any, fallback_nr: int) -> int:
    """Read Athena event_number matching `RootTrajectorySummaryWriterTool::m_eventNr`."""
    for key in ("EventInfo", "McEventInfo"):
        try:
            ei = evt_store[key]
            if ei is not None:
                if hasattr(ei, "eventNumber"):
                    return int(ei.eventNumber())
                if hasattr(ei, "event_ID"):
                    return int(ei.event_ID().event_number())
        except Exception:
            continue
    return int(fallback_nr)


def cmd_reconstruct(args: argparse.Namespace) -> int:
    t0 = time.monotonic()

    in_path = Path(args.input).resolve()
    if not in_path.is_file():
        raise FileNotFoundError(f"Input RDO file not found: {in_path}")
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    use_fixed_4st_material_map = getattr(args, "use_fixed_4st_material_map", None)
    use_complete_fasernu04_material_map = getattr(
        args, "use_complete_fasernu04_material_map", None
    )
    strip_ift_in_refit = getattr(args, "strip_ift_in_refit", None)
    seed_bfield_4st = getattr(args, "seed_bfield_4st", None)
    material_map_rot = getattr(args, "material_map_rot", "")
    material_map_unrot = getattr(args, "material_map_unrot", "")

    geometry_rotation, material_source = resolve_frame_and_material(
        args.frame,
        args.material_map,
        use_fixed_4st_material_map=use_fixed_4st_material_map,
        use_complete_fasernu04_material_map=use_complete_fasernu04_material_map,
        material_map_rot=material_map_rot,
        material_map_unrot=material_map_unrot,
    )
    selected_arms = (
        [tok.strip() for tok in args.arms.split(",") if tok.strip()]
        if args.arms
        else None
    )
    arm_specs = build_reco_arm_specs(
        args.frame,
        args.scan_mode,
        include_prior_ablation=bool(args.include_prior_ablation),
        selected_arms=selected_arms,
    )
    frame_rot = validate_frame_homogeneity(arm_specs)
    if frame_rot is not geometry_rotation:
        raise RuntimeError(
            f"Internal frame mismatch: geometry_rotation={geometry_rotation}, arm frame={frame_rot}"
        )

    events = int(args.events)
    skip = int(args.skip)
    meta_path = (
        Path(args.meta_json).resolve()
        if args.meta_json is not None
        else (out_dir / f"reco_meta_{args.frame}.json")
    )
    truth_gun_path = out_dir / "truth_gun.json"
    write_truth_gun = (
        bool(args.always_write_truth_gun)
        or (args.frame == "rotated")
        or (not truth_gun_path.is_file())
    )

    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    import AthenaPython.PyAthena as PyAthena
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserActsKalmanFilter.CKF2Config import CKF2Cfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from TrackerPrepRawDataFormation.TrackerPrepRawDataFormationConfig import (
        FaserSCT_ClusterizationCfg,
    )
    from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg
    from TrackerSegmentFit.TrackerSegmentFitConfig import SegmentFitAlgCfg
    from TrackerSpacePointFormation.TrackerSpacePointFormationConfig import (
        TrackerSpacePointFinderCfg,
    )

    Configurable.configurableRun3Behavior = True
    configFlags = initConfigFlags()
    # Assert unmodified Tier-3 `17d5d485` defaults BEFORE applying requested frame
    default_flags_snapshot = assert_tier3_default_flags(configFlags)

    configFlags.Input.isMC = True
    configFlags.IOVDb.DatabaseInstance = "OFLP200"
    configFlags.Input.ProjectName = "mc24"
    configFlags.GeoModel.FaserVersion = DEFAULT_GEOMETRY
    configFlags.IOVDb.GlobalTag = DEFAULT_CONDITIONS
    configFlags.Exec.SkipEvents = skip
    configFlags.Concurrency.NumThreads = 0
    configFlags.Concurrency.NumConcurrentEvents = 1
    configFlags.Output.doWriteESD = False

    configFlags.TrackingGeometry.GeometryRotation = geometry_rotation
    configFlags.TrackingGeometry.MaterialSource = material_source
    stage14_flags_snapshot = apply_stage14_overlay_flags(
        configFlags,
        use_fixed_4st_material_map=use_fixed_4st_material_map,
        use_complete_fasernu04_material_map=use_complete_fasernu04_material_map,
        strip_ift_in_refit=strip_ift_in_refit,
        seed_bfield_4st=seed_bfield_4st,
    )
    configFlags.Input.Files = [str(in_path)]
    configFlags.lock()

    acc = MainServicesCfg(configFlags)
    acc.merge(PoolReadCfg(configFlags))
    acc.merge(FaserGeometryCfg(configFlags))

    # Shared tracker reconstruction ONCE per pass (matching faser_reco.py defaults verbatim)
    acc.merge(
        FaserSCT_ClusterizationCfg(
            configFlags,
            DataObjectName="SCT_RDOs",
            checkBadChannels=True,
        )
    )
    acc.merge(TrackerSpacePointFinderCfg(configFlags))
    acc.merge(
        SegmentFitAlgCfg(
            configFlags,
            ReducedChi2Cut=25.0,
            SharedHitFraction=0.61,
            MinClustersPerFit=5,
            TanThetaXZCut=0.083,
        )
    )
    acc.merge(GhostBustersCfg(configFlags))

    applied_arms: list[dict[str, Any]] = []
    expected_root_files: list[Path] = []
    for spec in arm_specs:
        arm_paths = build_arm_output_paths(out_dir, spec["arm_id"])
        expected_root_files.append(arm_paths["ckf_summary_root"])
        expected_root_files.append(arm_paths["ckf1_summary_root"])
        _, applied_rec = _configure_stage13_ckf_arm(
            acc,
            configFlags,
            arm_spec=spec,
            arm_paths=arm_paths,
            ckf2_cfg_fn=CKF2Cfg,
            comp_factory=CompFactory,
        )
        applied_arms.append(applied_rec)

    acc.foreach_component("*").OutputLevel = INFO
    event_loop = CompFactory.AthenaEventLoopMgr()
    event_loop.EventPrintoutInterval = 1 if (0 < events <= 10) else 100
    acc.addService(event_loop)
    acc.foreach_component("*ClassID*").OutputLevel = INFO
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"
    acc.getService("MessageSvc").defaultLimit = 20

    # Register PyAthena.Alg STRICTLY AFTER all acc.foreach_component(...) calls:
    # PyAthena.Alg lacks GaudiConfig2 `_descriptors` and would crash PropSetterProxy.
    truth_records: list[dict[str, Any]] = []
    if write_truth_gun:
        class TruthGunExtractAlg(PyAthena.Alg):
            """Lightweight read-only extractor of primary gun truth from StoreGate TruthEvent."""

            def __init__(self, name: str = "TruthGunExtractAlg", skip_events: int = 0):
                super().__init__(name=name)
                self._entry = int(skip_events)

            def execute(self):
                event_nr = _read_event_nr(self.evtStore, fallback_nr=self._entry + 1)
                ev = self.evtStore["TruthEvent"]
                ge = ev[0] if (ev and len(ev) > 0) else None
                rec = extract_truth_gun_record(
                    ge,
                    source_entry=self._entry,
                    event_nr=event_nr,
                )
                truth_records.append(rec)
                self._entry += 1
                return PyAthena.StatusCode.Success

            def finalize(self):
                atomic_write_json(truth_gun_path, truth_records)
                return PyAthena.StatusCode.Success

        acc.addEventAlgo(TruthGunExtractAlg(skip_events=skip))

    resolved_material_map = extract_resolved_material_map(acc)
    mat_resolution = verify_effective_material_map_resolution(
        resolved_material_map=resolved_material_map,
        material_source=material_source,
        geometry_rotation=geometry_rotation,
        use_complete_fasernu04_material_map=use_complete_fasernu04_material_map,
    )

    calypso_sha = detect_calypso_git_sha(args.calypso_git_sha, args.calypso_source)
    pre_run_payload = {
        "schema_version": SCHEMA_VERSION,
        "stage": "reconstruct",
        "calypso_git_sha": calypso_sha,
        "geometry": DEFAULT_GEOMETRY,
        "conditions": DEFAULT_CONDITIONS,
        "frame": args.frame,
        "geometry_rotation": geometry_rotation,
        "material_source": material_source,
        "scan_mode": args.scan_mode,
        "include_prior_ablation": bool(args.include_prior_ablation),
        "default_flags_snapshot": default_flags_snapshot,
        "arms": applied_arms,
    }
    if resolved_material_map:
        pre_run_payload["resolved_material_map"] = resolved_material_map
    if use_complete_fasernu04_material_map is not None:
        pre_run_payload["use_complete_fasernu04_material_map"] = bool(
            use_complete_fasernu04_material_map
        )
    if use_complete_fasernu04_material_map is True:
        pre_run_payload["material_map_profile"] = "complete_fasernu04"
    if stage14_flags_snapshot:
        pre_run_payload["stage14_flags_snapshot"] = stage14_flags_snapshot
    eff_line = emit_effective_config_log(pre_run_payload)
    if use_complete_fasernu04_material_map is True:
        resolved_base = mat_resolution["resolved_basename"]
        if COMPLETE_FASERNU04_MATERIAL_TOKEN not in eff_line or resolved_base not in eff_line:
            raise RuntimeError(
                f"Effective config log missing required resolved map basename {resolved_base!r}: "
                f"{eff_line}"
            )
        if geometry_rotation and "rotated-rowmajor" not in resolved_base.lower():
            raise RuntimeError(
                f"Effective config log rotated frame mismatch on {resolved_base!r}: {eff_line}"
            )
        if (not geometry_rotation) and "rotated" in resolved_base.lower():
            raise RuntimeError(
                f"Effective config log unrotated frame mismatch on {resolved_base!r}: {eff_line}"
            )

    sc = acc.run(maxEvents=events)
    loaded_libs = collect_loaded_libs()
    overlay_lib_error: str | None = None
    overlay_lib_check: dict[str, Any]
    try:
        overlay_lib_check = assert_overlay_libs_loaded(loaded_libs)
    except RuntimeError as exc:
        overlay_lib_error = str(exc)
        overlay_lib_check = {
            "required": True,
            "overlay_run": os.environ.get("CALYPSO_OVERLAY_RUN", "").strip(),
            "verified": False,
            "error": overlay_lib_error,
            "matched_libs": [],
        }

    missing_outputs = [
        str(p) for p in expected_root_files if (not p.is_file() or p.stat().st_size == 0)
    ]
    if write_truth_gun and (not truth_gun_path.is_file() or truth_gun_path.stat().st_size == 0):
        missing_outputs.append(str(truth_gun_path))

    success = bool(sc.isSuccess()) and (len(missing_outputs) == 0) and (overlay_lib_error is None)
    meta = {
        **pre_run_payload,
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "success": success,
        "wall_seconds": round(time.monotonic() - t0, 3),
        "input_rdo": str(in_path),
        "output_dir": str(out_dir),
        "events_requested": events,
        "skip_events": skip,
        "truth_gun_json": str(truth_gun_path) if truth_gun_path.is_file() else None,
        "truth_gun_entries": len(truth_records) if write_truth_gun else None,
        "missing_outputs": missing_outputs,
        "loaded_libs": loaded_libs,
        "overlay_lib_check": overlay_lib_check,
    }
    atomic_write_json(meta_path, meta)
    if not success:
        print(
            f"ERROR: Stage 13 reconstruct failed (isSuccess={sc.isSuccess()}, "
            f"missing_outputs={missing_outputs}, overlay_lib_error={overlay_lib_error})",
            file=sys.stderr,
            flush=True,
        )
        return 1
    return 0


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Stage 13 Clean Spectrometer-Entrance Mono-Energetic Muon Gun Runner "
            "(Unmodified Tier-3 `17d5d485` Sim / Digi / Multi-Arm Reco)."
        )
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    # simulate
    p_sim = sub.add_parser("simulate", help="Simulate mono-energetic muons from clean air gap.")
    p_sim.add_argument(
        "--scan-mode",
        choices=["3st", "4st"],
        default=None,
        help="Optional scan mode ('3st' or '4st'); inferred from --gun-z-mm when omitted.",
    )
    p_sim.add_argument(
        "--gun-z-mm",
        type=float,
        default=None,
        help="Explicit z_F [mm] (must lie inside verified air gap; default -10.0 for 3st, -1915.0 for 4st).",
    )
    p_sim.add_argument("--p-gev", type=float, required=True, help="Mono-energetic muon momentum [GeV].")
    p_sim.add_argument("--pdg", type=int, choices=[-13, 13], required=True, help="-13 (mu+) or +13 (mu-).")
    p_sim.add_argument("--events", type=int, required=True, help="Number of events to simulate.")
    p_sim.add_argument("--task-index", type=int, default=None, help="Optional task index for deterministic seed/run.")
    p_sim.add_argument("--seed", type=int, default=None, help="RNG seed (required unless --task-index is set).")
    p_sim.add_argument("--run-number", type=int, default=None, help="MC run number (default from --task-index or 1300000).")
    p_sim.add_argument("--radius-mm", type=float, default=DEFAULT_RADIUS_MM, help="Uniform disk radius [mm] (default: 85.0).")
    p_sim.add_argument(
        "--theta-half-rad",
        type=float,
        default=DEFAULT_THETA_HALF_RAD,
        help="EMThetaXY half-angle [rad] (default: 0.002).",
    )
    p_sim.add_argument("--output", type=Path, required=True, help="Output HITS.pool.root path.")
    p_sim.add_argument("--meta-json", type=Path, default=None, help="Optional sim_meta.json path.")
    p_sim.add_argument("--calypso-source", default="", help="Optional Calypso source path for git SHA.")
    p_sim.add_argument("--calypso-git-sha", default="", help="Optional explicit Calypso git SHA.")

    # digitize
    p_dig = sub.add_parser("digitize", help="Digitize HITS into RDO with truth preserved.")
    p_dig.add_argument("--input", type=Path, required=True, help="Input HITS.pool.root path.")
    p_dig.add_argument("--output", type=Path, required=True, help="Output RDO.pool.root path.")
    p_dig.add_argument("--events", type=int, default=-1, help="Max events (-1 for all).")
    p_dig.add_argument("--meta-json", type=Path, default=None, help="Optional digi_meta.json path.")
    p_dig.add_argument("--calypso-source", default="", help="Optional Calypso source path for git SHA.")
    p_dig.add_argument("--calypso-git-sha", default="", help="Optional explicit Calypso git SHA.")

    # reconstruct
    p_rec = sub.add_parser("reconstruct", help="Run multi-arm single-pass CKF2+KF1 reconstruction.")
    p_rec.add_argument("--frame", choices=["rotated", "unrotated"], required=True)
    p_rec.add_argument("--scan-mode", choices=["3st", "4st"], required=True)
    p_rec.add_argument(
        "--include-prior-ablation",
        action="store_true",
        help="Mount rot_3st_fwd_prior100 and rot_3st_fwd_prior10k (only valid with --frame rotated --scan-mode 3st).",
    )
    p_rec.add_argument("--input", type=Path, required=True, help="Input RDO.pool.root path.")
    p_rec.add_argument("--output-dir", type=Path, required=True, help="Scratch directory for per-arm ROOT & metadata outputs.")
    p_rec.add_argument("--events", type=int, default=-1, help="Max events (-1 for all).")
    p_rec.add_argument("--skip", type=int, default=0, help="Events to skip (default: 0).")
    p_rec.add_argument(
        "--arms",
        default="",
        help="Optional comma-separated subset of same-frame arm IDs for targeted debugging.",
    )
    p_rec.add_argument(
        "--material-map",
        default="",
        help="Optional explicit ACTS material map path (guarded against half-rotated mismatch).",
    )
    p_rec.add_argument(
        "--use-fixed-4st-material-map",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Stage 14 overlay toggle for TrackingGeometry.UseFixed4StMaterialMap (default: None = Stage 13 behavior).",
    )
    p_rec.add_argument(
        "--use-complete-fasernu04-material-map",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "Stage 15 overlay toggle for TrackingGeometry.UseCompleteFASERNU04MaterialMap "
            "(default: None = preserve Stage 13/14 behavior)."
        ),
    )
    p_rec.add_argument(
        "--strip-ift-in-refit",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Stage 14 overlay toggle for FaserActs.StripIFTInRefit (default: None; False when --use-fixed-4st-material-map).",
    )
    p_rec.add_argument(
        "--seed-bfield-4st",
        type=float,
        default=None,
        help="Stage 14 overlay override for FaserActs.SeedBField4StTesla [T] (default: None).",
    )
    p_rec.add_argument(
        "--material-map-rot",
        default="",
        help="Optional rotated-frame ACTS material map path or 'RotatedInput' (frame-parity checked).",
    )
    p_rec.add_argument(
        "--material-map-unrot",
        default="",
        help="Optional unrotated-frame ACTS material map path or 'UnrotatedInput' (frame-parity checked).",
    )
    p_rec.add_argument(
        "--always-write-truth-gun",
        action="store_true",
        help="Force TruthGunExtractAlg to write truth_gun.json even on unrotated pass.",
    )
    p_rec.add_argument("--meta-json", type=Path, default=None, help="Optional reco_meta.json path.")
    p_rec.add_argument("--calypso-source", default="", help="Optional Calypso source path for git SHA.")
    p_rec.add_argument("--calypso-git-sha", default="", help="Optional explicit Calypso git SHA.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.subcommand == "simulate":
        if args.seed is None and args.task_index is None:
            parser.error("simulate requires either --seed or --task-index")
        if args.gun_z_mm is None and args.scan_mode is None:
            parser.error("simulate requires either --gun-z-mm or --scan-mode")
        return cmd_simulate(args)
    if args.subcommand == "digitize":
        return cmd_digitize(args)
    if args.subcommand == "reconstruct":
        return cmd_reconstruct(args)
    parser.error(f"Unknown subcommand: {args.subcommand}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
