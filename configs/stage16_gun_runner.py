#!/usr/bin/env python3
"""Stage 16 Multi-Species Clean Spectrometer-Entrance Gun Runner.

Supports mu+/mu- (`pdg in {-13, +13}`) and e+/e- (`pdg in {-11, +11}`) across
3-station (`z_F = -10.0 mm`) and 4-station (`z_F = -1915.0 mm`) zero-material
FASERNU-04 air gaps, with three strictly isolated reconstruction frames:

  1. `--frame rotated`:
       Stage 16 overlay (`exp_stage16_kf_fix/run` layered over Tier-3),
       `GeometryRotation=True`, `MaterialSource="RotatedInput"`,
       `UseCompleteFASERNU04MaterialMap=True`, `StripIFTInRefit=False`.
       Mounts:
         - `3st`: `rot_3st_fwd`, `rot_3st_bwd`
         - `4st`: `rot_4st_fwd`, `rot_4st_bwd`
       Asserts resolved material map basename matches complete rotated-rowmajor
       FASERNU-04 map and overlay `.so` libraries loaded.

  2. `--frame unrotated`:
       Stage 16 overlay (`exp_stage16_kf_fix/run` layered over Tier-3),
       `GeometryRotation=False`, `MaterialSource="UnrotatedInput"`,
       `UseCompleteFASERNU04MaterialMap=True`, `StripIFTInRefit=False`.
       Mounts:
         - `3st`: `unrot_3st_fwd`, `unrot_3st_bwd`
         - `4st`: `unrot_4st_fwd`, `unrot_4st_bwd`
       Asserts resolved material map basename matches complete unrotated
       FASERNU-04 map (NOT rotated-rowmajor) and overlay `.so` libraries loaded.

  3. `--frame official_master` (`3st` mode ONLY; explicitly refuses `4st`):
       Runs inside a pristine unmodified `base_9efc808c/run` subshell
       (`OFLCOND-FASER-05`, `material-maps-alma9.json`, skips Tier-3 flag
       assertions, asserts ZERO `feat_georotation`/`exp_stage15`/`exp_stage16`
       contamination in env & loaded `.so` libraries).
       Mounts unmodified `base_9efc808c` `CKF2Cfg(maskedLayers=[0..5],
       BackwardPropagation=False/True)` -> `master_3st_fwd`, `master_3st_bwd`.

Subcommands:
  - `simulate`   : `FaserParticleGunCfg` + `G4FaserAlgCfg` (`FASERNU-04`, `OFLCOND-FASER-05`, `FTFP_BERT`, `FULL_DETECTORS`)
  - `digitize`   : `FaserSCT_DigitizationCfg` (`EnableTruth=True`, `NumberOfCollisions=0.0`)
  - `reconstruct`: Shared clusterization/spacepoints/segment-fit/ghostbusters + isolated `CKF2` arms + `TruthGunExtractAlg`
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
# Frozen Physical Constants, Geometry Guardrails & Stage 16 Contracts
# ---------------------------------------------------------------------------

SCHEMA_VERSION: int = 1
MUON_MASS_MEV: float = 105.6583755
ELECTRON_MASS_MEV: float = 0.51099895

SUPPORTED_GUN_PDGS: tuple[int, ...] = (-13, 13, -11, 11)
MUON_PDGS: tuple[int, ...] = (-13, 13)
ELECTRON_PDGS: tuple[int, ...] = (-11, 11)

DEFAULT_GEOMETRY: str = "FASERNU-04"
DEFAULT_CONDITIONS: str = "OFLCOND-FASER-05"
DEFAULT_PHYSICS_LIST: str = "FTFP_BERT"
DEFAULT_RADIUS_MM: float = 85.0
DEFAULT_THETA_HALF_RAD: float = 0.002

DEFAULT_ROTATED_MATERIAL_SOURCE: str = "RotatedInput"
DEFAULT_UNROTATED_MATERIAL_SOURCE: str = "UnrotatedInput"
OFFICIAL_MASTER_MATERIAL_SOURCE: str = (
    "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
)
COMPLETE_FASERNU04_MATERIAL_TOKEN: str = "material-maps-fasernu04-complete"
COMPLETE_FASERNU04_ROTATED_BASENAME_TOKEN: str = "material-maps-fasernu04-complete-rotated-rowmajor.json"
COMPLETE_FASERNU04_UNROTATED_BASENAME_TOKEN: str = "material-maps-fasernu04-complete.json"
EXPECTED_SEED_BFIELD_4ST_TESLA: float = 0.48236

REQUIRED_OVERLAY_LIB_PREFIXES: tuple[str, ...] = (
    "libFaserActsGeometry",
    "libFaserActsKalmanFilter",
)
CONTAMINATION_TOKENS: tuple[str, ...] = (
    "feat_georotation",
    "exp_stage15",
    "exp_stage16",
)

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

# Verified FASERNU-04 clean zero-material air-gap gun coordinates (physical FASER z_F [mm])
SCAN_3ST_GUN_Z_MM: float = -10.0
SCAN_4ST_GUN_Z_MM: float = -1915.0
SCAN_3ST_AIR_GAP_MM: tuple[float, float] = (-16.25, 0.0)
SCAN_4ST_AIR_GAP_MM: tuple[float, float] = (-1925.68, -1907.55)
FORBIDDEN_TRIGGER_Z_MM: tuple[float, float] = (-65.0, -16.25)
FORBIDDEN_FASERNU_Z_MM: tuple[float, float] = (-3163.0, -1925.68)

# Stage 16 deterministic seeding constants (provably disjoint from Stages 13/14/15)
STAGE16_SEED_BASE: int = 1600001
STAGE16_SEED_STRIDE: int = 1009
STAGE16_RUN_BASE: int = 1600000

# Verified CKF2Config.py & KalmanFitterTool defaults on Tier-3 / Stage 16 overlay
SIGMA_LOC0_MM: float = 1.9e-2
SIGMA_LOC1_MM: float = 9.0e-1
SIGMA_PHI_ROT_RAD: float = 1.0e-4
SIGMA_PHI_UNROT_RAD: float = 3.3e-2
SIGMA_THETA_RAD: float = 2.9e-4
SIGMA_QOP_GEVINV: float = 1.0e-4
DEFAULT_STD_CLUSTER_MM: float = 0.0231
DEFAULT_INITIAL_VARIANCE_INFLATION: tuple[int, int, int, int, int] = (
    100,
    100,
    100,
    100,
    1000,
)
DEFAULT_SEED_COVARIANCE_SCALE: float = 10.0
OFFICIAL_MASTER_EMPTY_TRUTH_KEY: str = "S16EmptyTruthEvent"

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

# Strict primary HepMC3 barcode upper bound (G4 secondaries start at 200000)
PRIMARY_BARCODE_MAX_EXCL: int = 200000


# ---------------------------------------------------------------------------
# Pure-Python Validation, Kinematics, Truth Selection & Provenance Helpers
# ---------------------------------------------------------------------------


def compute_subchunk_seed(global_sub_idx: int) -> int:
    """Deterministic Stage 16 subchunk RNG seed (`1600001 + global_sub_idx * 1009`)."""
    idx = int(global_sub_idx)
    if idx < 0:
        raise ValueError(f"global_sub_idx must be non-negative, got {idx}")
    return STAGE16_SEED_BASE + idx * STAGE16_SEED_STRIDE


def compute_subchunk_run_number(global_sub_idx: int) -> int:
    """Deterministic Stage 16 Athena MC run number (`1600000 + global_sub_idx`)."""
    idx = int(global_sub_idx)
    if idx < 0:
        raise ValueError(f"global_sub_idx must be non-negative, got {idx}")
    return STAGE16_RUN_BASE + idx


def validate_gun_pdg(pdg: int) -> int:
    """Validate supported Stage 16 gun PDG ID (`-13=mu+, +13=mu-, -11=e+, +11=e-`)."""
    val = int(pdg)
    if val not in SUPPORTED_GUN_PDGS:
        raise ValueError(
            f"Unsupported gun PDG {val}; expected one of {SUPPORTED_GUN_PDGS} "
            "(-13=mu+, +13=mu-, -11=e+, +11=e-)"
        )
    return val


def pdg_to_mass_mev(pdg: int) -> float:
    """Return exact PDG particle mass [MeV] for muons or electrons."""
    val = validate_gun_pdg(pdg)
    if abs(val) == 13:
        return MUON_MASS_MEV
    return ELECTRON_MASS_MEV


def pdg_to_charge(pdg: int) -> int:
    """Return electric charge (`+1` for -13/-11, `-1` for +13/+11, `0` otherwise)."""
    val = int(pdg)
    if val in (-13, -11):
        return 1
    if val in (13, 11):
        return -1
    return 0


def pdg_to_species(pdg: int) -> str:
    """Return canonical species label ('muon' or 'electron')."""
    val = validate_gun_pdg(pdg)
    return "muon" if abs(val) == 13 else "electron"


def default_gun_z_mm(scan_mode: str) -> float:
    """Return verified zero-material air-gap gun z_F [mm] for `3st` or `4st`."""
    if scan_mode == "3st":
        return SCAN_3ST_GUN_Z_MM
    if scan_mode == "4st":
        return SCAN_4ST_GUN_Z_MM
    raise ValueError(f"Unsupported scan_mode {scan_mode!r}; expected '3st' or '4st'")


def validate_gun_z_mm(gun_z_mm: float, scan_mode: str | None = None) -> float:
    """Enforce verified zero-material air-gap vertex placement in physical FASER z_F [mm]."""
    z = float(gun_z_mm)
    if not math.isfinite(z):
        raise ValueError(f"gun_z_mm must be finite, got {gun_z_mm!r}")

    if FORBIDDEN_TRIGGER_Z_MM[0] <= z <= FORBIDDEN_TRIGGER_Z_MM[1]:
        raise ValueError(
            f"Forbidden gun_z_mm={z:.3f} mm inside Trigger absorber zone "
            f"[{FORBIDDEN_TRIGGER_Z_MM[0]}, {FORBIDDEN_TRIGGER_Z_MM[1]}] mm. "
            f"Use {SCAN_3ST_GUN_Z_MM} mm inside clean 3-st air gap {SCAN_3ST_AIR_GAP_MM} mm."
        )

    if FORBIDDEN_FASERNU_Z_MM[0] <= z <= FORBIDDEN_FASERNU_Z_MM[1]:
        raise ValueError(
            f"Forbidden gun_z_mm={z:.3f} mm inside FASERnu/Emulsion absorber zone "
            f"[{FORBIDDEN_FASERNU_Z_MM[0]}, {FORBIDDEN_FASERNU_Z_MM[1]}] mm. "
            f"Use {SCAN_4ST_GUN_Z_MM} mm inside clean 4-st air gap {SCAN_4ST_AIR_GAP_MM} mm."
        )

    in_3st_gap = SCAN_3ST_AIR_GAP_MM[0] < z < SCAN_3ST_AIR_GAP_MM[1]
    in_4st_gap = SCAN_4ST_AIR_GAP_MM[0] < z < SCAN_4ST_AIR_GAP_MM[1]

    if scan_mode is not None:
        if scan_mode == "3st":
            if not in_3st_gap:
                raise ValueError(
                    f"gun_z_mm={z:.3f} mm outside 3-station air gap {SCAN_3ST_AIR_GAP_MM} mm "
                    f"(mandatory target: {SCAN_3ST_GUN_Z_MM} mm)."
                )
        elif scan_mode == "4st":
            if not in_4st_gap:
                raise ValueError(
                    f"gun_z_mm={z:.3f} mm outside 4-station air gap {SCAN_4ST_AIR_GAP_MM} mm "
                    f"(mandatory target: {SCAN_4ST_GUN_Z_MM} mm)."
                )
        else:
            raise ValueError(f"Unsupported scan_mode {scan_mode!r}; expected '3st' or '4st'")
    elif not (in_3st_gap or in_4st_gap):
        raise ValueError(
            f"gun_z_mm={z:.3f} mm outside both verified clean air gaps: "
            f"3-st {SCAN_3ST_AIR_GAP_MM} mm and 4-st {SCAN_4ST_AIR_GAP_MM} mm."
        )

    return z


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
    """Build exact `Sim.Gun` dictionary for `FaserParticleGunSingleParticleCfg` (muon or electron)."""
    valid_pdg = validate_gun_pdg(pdg)
    mass_mev = pdg_to_mass_mev(valid_pdg)
    valid_p, valid_r, valid_th = validate_beam_kinematics(p_gev, radius_mm, theta_half_rad)
    valid_z = validate_gun_z_mm(gun_z_mm, scan_mode=scan_mode)
    valid_seed = int(seed)
    if valid_seed <= 0:
        raise ValueError(f"seed must be positive, got {seed!r}")

    p_mev = valid_p * 1000.0
    energy_mev = math.hypot(p_mev, mass_mev)
    return {
        "Generator": "SingleParticle",
        "pid": valid_pdg,
        "energy": energy_mev,
        "mass": mass_mev,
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


def _validate_material_source_for_frame(frame: str, material_source: str) -> None:
    """Reject half-rotated or frame-incompatible `(frame, material_source)` combinations."""
    lower = material_source.lower()
    has_rotated_token = bool(re.search(r"(?<![a-z])rotated", lower))
    has_unrotated_token = bool(re.search(r"(?<![a-z])unrotated", lower))

    if frame == "rotated":
        if (
            material_source in ("Input", "UnrotatedInput")
            or has_unrotated_token
            or (("material-maps" in lower) and not has_rotated_token)
        ):
            raise ValueError(
                f"Illegal half-rotated configuration: frame='rotated' (GeometryRotation=True) "
                f"cannot use unrotated material_source={material_source!r}."
            )
    elif frame == "unrotated":
        if material_source == "RotatedInput" or has_rotated_token:
            raise ValueError(
                f"Illegal half-rotated configuration: frame='unrotated' (GeometryRotation=False) "
                f"cannot use rotated material_source={material_source!r}."
            )
    elif frame == "official_master":
        if (
            material_source in ("RotatedInput", "UnrotatedInput")
            or has_rotated_token
            or COMPLETE_FASERNU04_MATERIAL_TOKEN in lower
            or ".json" not in lower
        ):
            raise ValueError(
                f"Illegal material_source={material_source!r} for frame='official_master'; "
                f"expected {OFFICIAL_MASTER_MATERIAL_SOURCE!r}."
            )
    else:
        raise ValueError(
            f"Unsupported frame {frame!r}; expected 'rotated', 'unrotated', or 'official_master'"
        )


def resolve_frame_and_material(
    frame: str,
    scan_mode: str,
    material_map: str | None = None,
) -> tuple[bool, str]:
    """Resolve `(geometry_rotation, material_source)` with fail-fast frame/mode guards."""
    if frame not in ("rotated", "unrotated", "official_master"):
        raise ValueError(
            f"Unsupported frame {frame!r}; expected 'rotated', 'unrotated', or 'official_master'"
        )
    if scan_mode not in ("3st", "4st"):
        raise ValueError(f"Unsupported scan_mode {scan_mode!r}; expected '3st' or '4st'")
    if frame == "official_master" and scan_mode != "3st":
        raise ValueError(
            "frame='official_master' is strictly restricted to scan_mode='3st' "
            f"(refusing scan_mode={scan_mode!r}; Stage 16 has NO master_4st arm)."
        )

    override = (material_map or "").strip()
    if frame == "rotated":
        geometry_rotation = True
        material_source = override if override else DEFAULT_ROTATED_MATERIAL_SOURCE
    elif frame == "unrotated":
        geometry_rotation = False
        material_source = override if override else DEFAULT_UNROTATED_MATERIAL_SOURCE
    else:
        geometry_rotation = False
        material_source = override if override else OFFICIAL_MASTER_MATERIAL_SOURCE

    _validate_material_source_for_frame(frame, material_source)
    return geometry_rotation, material_source


def expected_seed_covariance(
    geometry_rotation: bool,
    initial_variance_inflation: Sequence[float] = DEFAULT_INITIAL_VARIANCE_INFLATION,
    *,
    fix_seed_loc_cov: bool = True,
) -> dict[str, float]:
    """Compute exact `CircleFitTrackSeedTool` diagonal covariances."""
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
) -> dict[str, Any]:
    geometry_rotation = frame == "rotated"
    is_master = frame == "official_master"
    return {
        "arm_id": arm_id,
        "frame": frame,
        "geometry_rotation": geometry_rotation,
        "is_official_master": is_master,
        "scan_mode": scan_mode,
        "masked_layers": [int(x) for x in masked_layers],
        "backward": bool(backward),
        "seed_covariance_scale": DEFAULT_SEED_COVARIANCE_SCALE if is_master else None,
        "expected_seed_covariance": expected_seed_covariance(
            geometry_rotation=geometry_rotation,
            initial_variance_inflation=DEFAULT_INITIAL_VARIANCE_INFLATION,
            fix_seed_loc_cov=not is_master,
        ),
    }


def build_reco_arm_specs(
    frame: str,
    scan_mode: str,
    *,
    selected_arms: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """Build exact Stage 16 reconstruction arm list for one same-frame Athena pass.

    Canonical arms (NO prior100/10k, NO master_4st):
      - `rotated` + `3st`        : `rot_3st_fwd`, `rot_3st_bwd`
      - `rotated` + `4st`        : `rot_4st_fwd`, `rot_4st_bwd`
      - `unrotated` + `3st`      : `unrot_3st_fwd`, `unrot_3st_bwd`
      - `unrotated` + `4st`      : `unrot_4st_fwd`, `unrot_4st_bwd`
      - `official_master` + `3st`: `master_3st_fwd`, `master_3st_bwd`
      - `official_master` + `4st`: REFUSED (`ValueError`)
    """
    if frame not in ("rotated", "unrotated", "official_master"):
        raise ValueError(
            f"Unsupported frame {frame!r}; expected 'rotated', 'unrotated', or 'official_master'"
        )
    if scan_mode not in ("3st", "4st"):
        raise ValueError(f"Unsupported scan_mode {scan_mode!r}; expected '3st' or '4st'")
    if frame == "official_master" and scan_mode != "3st":
        raise ValueError(
            "frame='official_master' is strictly restricted to scan_mode='3st' "
            f"(refusing scan_mode={scan_mode!r})."
        )

    mask_3st = [0, 1, 2, 3, 4, 5]
    mask_4st: list[int] = []
    masked = mask_3st if scan_mode == "3st" else mask_4st

    prefix_map = {
        "rotated": "rot",
        "unrotated": "unrot",
        "official_master": "master",
    }
    prefix = prefix_map[frame]
    specs = [
        _make_arm_spec(
            arm_id=f"{prefix}_{scan_mode}_fwd",
            frame=frame,
            scan_mode=scan_mode,
            masked_layers=masked,
            backward=False,
        ),
        _make_arm_spec(
            arm_id=f"{prefix}_{scan_mode}_bwd",
            frame=frame,
            scan_mode=scan_mode,
            masked_layers=masked,
            backward=True,
        ),
    ]

    if selected_arms is not None:
        wanted = [s.strip() for s in selected_arms if s.strip()]
        if not wanted:
            raise ValueError("selected_arms must not be empty when specified")
        by_id = {s["arm_id"]: s for s in specs}
        unknown = [aid for aid in wanted if aid not in by_id]
        if unknown:
            raise ValueError(
                f"Unknown or frame-incompatible arm(s) {unknown} for frame={frame!r}, "
                f"scan_mode={scan_mode!r}. Available: {list(by_id)}"
            )
        specs = [by_id[aid] for aid in wanted]

    validate_frame_homogeneity(specs)
    return specs


def validate_frame_homogeneity(arm_specs: Sequence[Mapping[str, Any]]) -> str:
    """Ensure all arms mounted in one Athena process share one frame."""
    if not arm_specs:
        raise ValueError("At least one reconstruction arm must be specified")
    frames = {str(spec["frame"]) for spec in arm_specs}
    if len(frames) != 1:
        summary = [(spec.get("arm_id"), spec.get("frame")) for spec in arm_specs]
        raise ValueError(
            "Cannot mix different reconstruction frames in a single Athena process: "
            f"{summary}"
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


def _flag_exists(configFlags: Any, flag_path: str) -> bool:
    has_flag = getattr(configFlags, "hasFlag", None)
    if callable(has_flag) and not has_flag(flag_path):
        return False
    cur = configFlags
    for part in flag_path.split("."):
        if not hasattr(cur, part):
            return False
        cur = getattr(cur, part)
    return True


def assert_tier3_default_flags(configFlags: Any) -> dict[str, Any]:
    """Assert Tier-3 default ConfigFlags before applying Stage 16 overlay frame settings."""
    snapshot: dict[str, Any] = {}
    mismatches: list[str] = []

    for flag_path, expected in EXPECTED_TIER3_DEFAULT_FLAGS.items():
        if not _flag_exists(configFlags, flag_path):
            mismatches.append(f"{flag_path}: MISSING (expected {expected!r})")
            continue
        cur = configFlags
        for part in flag_path.split("."):
            cur = getattr(cur, part)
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
            "Tier-3 default flag assertion failed: " + "; ".join(mismatches)
        )
    return snapshot


def apply_stage16_overlay_flags(configFlags: Any) -> dict[str, Any]:
    """Configure and verify Stage 16 complete FASERNU-04 overlay flags."""
    for req_flag in (
        "TrackingGeometry.UseCompleteFASERNU04MaterialMap",
        "TrackingGeometry.UseFixed4StMaterialMap",
        "FaserActs.StripIFTInRefit",
        "FaserActs.SeedBField4StTesla",
    ):
        if not _flag_exists(configFlags, req_flag):
            raise RuntimeError(
                f"Stage 16 overlay flag {req_flag!r} missing on ConfigFlags; "
                "is CALYPSO_OVERLAY_RUN sourced?"
            )
    configFlags.TrackingGeometry.UseCompleteFASERNU04MaterialMap = True
    configFlags.FaserActs.StripIFTInRefit = False
    actual_b4 = float(configFlags.FaserActs.SeedBField4StTesla)
    if not math.isclose(actual_b4, EXPECTED_SEED_BFIELD_4ST_TESLA, rel_tol=1e-9, abs_tol=1e-12):
        raise RuntimeError(
            "Stage 16 default FaserActs.SeedBField4StTesla mismatch: "
            f"actual={actual_b4!r} != expected={EXPECTED_SEED_BFIELD_4ST_TESLA!r}"
        )
    return {
        "TrackingGeometry.UseCompleteFASERNU04MaterialMap": bool(
            configFlags.TrackingGeometry.UseCompleteFASERNU04MaterialMap
        ),
        "TrackingGeometry.UseFixed4StMaterialMap": bool(
            configFlags.TrackingGeometry.UseFixed4StMaterialMap
        ),
        "FaserActs.StripIFTInRefit": bool(configFlags.FaserActs.StripIFTInRefit),
        "FaserActs.SeedBField4StTesla": actual_b4,
    }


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
    frame: str,
    resolved_material_map: str,
    material_source: str,
) -> dict[str, Any]:
    """Fail-fast check asserting exact resolved material map basename for the active frame.

    Inspects `Path(resolved).name` (basename ONLY — never parent directory names, because
    `_expandGzipMaterialMap` uses a `faser_rotated_material_*` temp directory for both frames).
    """
    resolved = str(resolved_material_map or "").strip()
    basename = Path(resolved).name if resolved else ""
    basename_lower = basename.lower()

    if not resolved:
        raise RuntimeError(
            f"FaserActsTrackingGeometrySvc.MaterialMapInputFile is empty for frame={frame!r} "
            f"(material_source={material_source!r})."
        )

    if frame == "rotated":
        if COMPLETE_FASERNU04_ROTATED_BASENAME_TOKEN not in basename_lower:
            raise RuntimeError(
                f"frame='rotated' requires resolved material map basename containing "
                f"{COMPLETE_FASERNU04_ROTATED_BASENAME_TOKEN!r}, got basename={basename!r} "
                f"(full path={resolved!r})."
            )
    elif frame == "unrotated":
        if COMPLETE_FASERNU04_UNROTATED_BASENAME_TOKEN not in basename_lower:
            raise RuntimeError(
                f"frame='unrotated' requires resolved material map basename containing "
                f"{COMPLETE_FASERNU04_UNROTATED_BASENAME_TOKEN!r}, got basename={basename!r} "
                f"(full path={resolved!r})."
            )
        if "rotated-rowmajor" in basename_lower or "rotated" in basename_lower:
            raise RuntimeError(
                f"frame='unrotated' forbids 'rotated' in resolved material map basename, "
                f"got basename={basename!r} (full path={resolved!r})."
            )
    elif frame == "official_master":
        if "material-maps-alma9.json" not in basename_lower:
            raise RuntimeError(
                f"frame='official_master' requires resolved material map basename containing "
                f"'material-maps-alma9.json', got basename={basename!r} (full path={resolved!r})."
            )
        if COMPLETE_FASERNU04_MATERIAL_TOKEN in resolved.lower() or "rotated" in basename_lower:
            raise RuntimeError(
                f"frame='official_master' contaminated by Stage 15/16 material map: {resolved!r}"
            )
    else:
        raise ValueError(f"Unsupported frame {frame!r}")

    return {
        "frame": frame,
        "resolved_material_map": resolved,
        "resolved_basename": basename,
        "verified": True,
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
    """Assert required tracking shared libraries resolved strictly from `CALYPSO_OVERLAY_RUN`."""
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


def assert_official_master_uncontaminated(
    *,
    env: Mapping[str, str] | None = None,
    loaded_libs: Sequence[str] | None = None,
    base_calypso_run: str | None = None,
) -> dict[str, Any]:
    """Assert ZERO `feat_georotation`/`exp_stage15`/`exp_stage16` contamination in env & libs."""
    env_map = os.environ if env is None else env
    problems: list[str] = []

    for var_name in ("LD_LIBRARY_PATH", "PYTHONPATH", "DATAPATH", "CALIBPATH"):
        raw = str(env_map.get(var_name, "") or "")
        for entry in (p for p in raw.split(":") if p):
            low = entry.lower()
            if any(tok in low for tok in CONTAMINATION_TOKENS):
                problems.append(f"{var_name} contaminated by {entry!r}")

    matched_base: list[str] = []
    if loaded_libs is not None:
        for lib_path in loaded_libs:
            low = lib_path.lower()
            if any(tok in low for tok in CONTAMINATION_TOKENS):
                problems.append(f"loaded_lib contaminated: {lib_path!r}")

        base_dir = (
            str(env_map.get("BASE_CALYPSO_RUN", "") or "").strip()
            if base_calypso_run is None
            else str(base_calypso_run).strip()
        )
        if base_dir:
            real_base = os.path.realpath(base_dir)
            for prefix in REQUIRED_OVERLAY_LIB_PREFIXES:
                hits = [p for p in loaded_libs if os.path.basename(p).startswith(prefix)]
                if not hits:
                    problems.append(f"{prefix}: not found in official_master loaded_libs")
                    continue
                outside = [p for p in hits if not _is_path_under_dir(p, base_dir, real_base)]
                if outside:
                    problems.append(
                        f"{prefix}: loaded outside BASE_CALYPSO_RUN ({base_dir}): {outside}"
                    )
                else:
                    matched_base.extend(hits)

    if problems:
        raise RuntimeError(
            "official_master environment/library anti-contamination check FAILED: "
            + "; ".join(problems)
        )

    return {
        "verified": True,
        "checked_env_vars": ["LD_LIBRARY_PATH", "PYTHONPATH", "DATAPATH", "CALIBPATH"],
        "matched_base_libs": sorted(set(matched_base)),
    }


def select_primary_particle(
    particles: Sequence[Mapping[str, Any]],
    *,
    expected_abs_pdg: int | None = None,
) -> Mapping[str, Any] | None:
    """Select the primary gun particle (`0 < barcode < 200000`) from HepMC3 particle dicts.

    Fix for Stage 16 P0 Trap #2:
      - Supports BOTH muons (`abs(pdg) == 13`) and electrons (`abs(pdg) == 11`).
      - STRICTLY requires `0 < barcode < 200000` so Geant4 pair-conversion e+/e-
        (`barcode >= 200000`) and continuation vertices (`barcode >= 1000000`) are
        NEVER confused with the primary gun particle.
    """
    if expected_abs_pdg is not None:
        exp_abs = abs(int(expected_abs_pdg))
        if exp_abs not in (11, 13):
            raise ValueError(f"expected_abs_pdg must be 11 or 13, got {expected_abs_pdg!r}")
        allowed_abs = (exp_abs,)
    else:
        allowed_abs = (11, 13)

    primaries: list[Mapping[str, Any]] = []
    for p in particles:
        pdg_val = int(p.get("pdg", 0))
        if abs(pdg_val) not in allowed_abs:
            continue
        bc = int(p.get("barcode", 0))
        if not (0 < bc < PRIMARY_BARCODE_MAX_EXCL):
            continue
        primaries.append(p)

    if not primaries:
        return None

    def _rank(p: Mapping[str, Any]) -> tuple[int, float]:
        return (int(p.get("barcode", 0)), float(p.get("z0_F", 0.0)))

    return min(primaries, key=_rank)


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
    tmp = target.with_name(f".{target.name}.tmp.{os.getpid()}")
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
# Isolated Multi-Arm CKF2 Mounting (Stage 16 Overlay AND Official Master)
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


def _configure_stage16_overlay_ckf_arm(
    acc: Any,
    configFlags: Any,
    *,
    arm_spec: Mapping[str, Any],
    arm_paths: Mapping[str, Path],
    ckf2_cfg_fn: Any,
    comp_factory: Any,
) -> tuple[Any, dict[str, Any]]:
    """Mount one isolated Stage 16 overlay `CKF2Cfg` arm (rotated or unrotated)."""
    arm_id = str(arm_spec["arm_id"])
    alg_name = f"CKF2_{arm_id}"
    out_coll = f"CKFTrackCollection_{arm_id}"

    ckf_kwargs: dict[str, Any] = {
        "name": alg_name,
        "actsOutputTag": f"s16_{arm_id}",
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
        "writeMeasurements": False,
    }

    ckf_acc = ckf2_cfg_fn(configFlags, **ckf_kwargs)
    ckf_alg = ckf_acc.getEventAlgo(alg_name)

    track_seed = _clone_or_create_tool(
        ckf_alg, "TrackSeed", comp_factory.CircleFitTrackSeedTool, f"TrackSeed_{arm_id}"
    )
    _clone_or_create_tool(
        ckf_alg, "CreateTrkTrackTool", comp_factory.CreateTrkTrackTool, f"ckfCreateTrkTool_{arm_id}"
    )
    fitter = _clone_or_create_tool(
        ckf_alg, "KalmanFitterTool1", comp_factory.KalmanFitterTool, f"fitterTool1_{arm_id}"
    )
    _clone_or_create_tool(
        fitter, "CreateTrkTrackTool", comp_factory.CreateTrkTrackTool, f"refitCreateTrkTool_{arm_id}"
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

    ckf_summary_writer.noDiagnostics = False
    ckf_summary_writer.FilePath = str(arm_paths["ckf_summary_root"])
    ckf_summary_writer.writeMeasurements = False
    ckf_states_writer.noDiagnostics = True
    ckf_seed_writer.noDiagnostics = True

    fitter.noDiagnostics = False
    fitter.ActsLogging = "INFO"
    fitter.SummaryWriter = True
    fitter.StatesWriter = False
    refit_states_writer.noDiagnostics = True
    refit_summary_writer.noDiagnostics = False
    refit_summary_writer.FilePath = str(arm_paths["ckf1_summary_root"])
    refit_summary_writer.writeMeasurements = False

    exp_cov = arm_spec["expected_seed_covariance"]
    _assert_close(f"{arm_id}.TrackSeed.covLoc0", float(track_seed.covLoc0), exp_cov["covLoc0"])
    _assert_close(f"{arm_id}.TrackSeed.covLoc1", float(track_seed.covLoc1), exp_cov["covLoc1"])
    _assert_close(f"{arm_id}.TrackSeed.covPhi", float(track_seed.covPhi), exp_cov["covPhi"])
    _assert_close(f"{arm_id}.TrackSeed.covTheta", float(track_seed.covTheta), exp_cov["covTheta"])
    _assert_close(f"{arm_id}.TrackSeed.covQOverP", float(track_seed.covQOverP), exp_cov["covQOverP"])
    _assert_close(f"{arm_id}.TrackSeed.std_cluster", float(track_seed.std_cluster), DEFAULT_STD_CLUSTER_MM)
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
    seed_cov_scale = float(fitter.SeedCovarianceScale)
    if not (math.isfinite(seed_cov_scale) and seed_cov_scale > 0.0):
        raise RuntimeError(
            f"{arm_id}.KalmanFitterTool1.SeedCovarianceScale must be finite and > 0, "
            f"got {seed_cov_scale!r}"
        )
    if hasattr(track_seed, "SeedBField4StTesla"):
        _assert_close(
            f"{arm_id}.TrackSeed.SeedBField4StTesla",
            float(track_seed.SeedBField4StTesla),
            float(configFlags.FaserActs.SeedBField4StTesla),
        )
    if hasattr(fitter, "StripIFTInRefit") and bool(fitter.StripIFTInRefit):
        raise RuntimeError(f"{arm_id}.KalmanFitterTool1.StripIFTInRefit unexpectedly True")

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
        "seed_covariance": {
            "covLoc0": float(track_seed.covLoc0),
            "covLoc1": float(track_seed.covLoc1),
            "covPhi": float(track_seed.covPhi),
            "covTheta": float(track_seed.covTheta),
            "covQOverP": float(track_seed.covQOverP),
            "std_cluster": float(track_seed.std_cluster),
        },
        "SeedCovarianceScale": float(fitter.SeedCovarianceScale),
        "ckf_summary_root": str(arm_paths["ckf_summary_root"]),
        "ckf1_summary_root": str(arm_paths["ckf1_summary_root"]),
    }
    return ckf_alg, applied_record


def _configure_official_master_ckf_arm(
    acc: Any,
    configFlags: Any,
    *,
    arm_spec: Mapping[str, Any],
    arm_paths: Mapping[str, Path],
    ckf2_cfg_fn: Any,
    comp_factory: Any,
) -> tuple[Any, dict[str, Any]]:
    """Mount one isolated unmodified `base_9efc808c` `CKF2Cfg` 3ST arm.

    Directly matched against `base_9efc808c/run/python/FaserActsKalmanFilter/CKF2Config.py`:
      - `CKF2Cfg(flags, actsOutputTag, **kwargs)` passes `**kwargs` directly to `CompFactory.CKF2`.
      - `base_9efc808c` `CKF2` does NOT accept `writeMeasurements` or `initialVarianceInflation`;
        `writeMeasurements` lives on `RootTrajectorySummaryWriterTool` only.
      - `base_9efc808c` sets `kalman_fitter1.noDiagnostics = True` and
        `trajectory_summary_writer_tool1.noDiagnostics = True`, so we explicitly enable
        `SummaryWriter` on cloned private sub-tools while keeping physics 100% unmodified.
    """
    arm_id = str(arm_spec["arm_id"])
    alg_name = f"CKF2_{arm_id}"
    out_coll = f"CKFTrackCollection_{arm_id}"

    # Only pass kwargs that exist as Gaudi::Property on unmodified base_9efc808c CKF2
    ckf_kwargs: dict[str, Any] = {
        "name": alg_name,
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
    }

    ckf_acc = ckf2_cfg_fn(configFlags, actsOutputTag=f"s16_{arm_id}", **ckf_kwargs)
    ckf_alg = ckf_acc.getEventAlgo(alg_name)

    track_seed = _clone_or_create_tool(
        ckf_alg, "TrackSeed", comp_factory.CircleFitTrackSeedTool, f"TrackSeed_{arm_id}"
    )
    _clone_or_create_tool(
        ckf_alg, "CreateTrkTrackTool", comp_factory.CreateTrkTrackTool, f"ckfCreateTrkTool_{arm_id}"
    )
    fitter = _clone_or_create_tool(
        ckf_alg, "KalmanFitterTool1", comp_factory.KalmanFitterTool, f"fitterTool1_{arm_id}"
    )
    _clone_or_create_tool(
        fitter, "CreateTrkTrackTool", comp_factory.CreateTrkTrackTool, f"refitCreateTrkTool_{arm_id}"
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

    ckf_summary_writer.noDiagnostics = False
    ckf_summary_writer.FilePath = str(arm_paths["ckf_summary_root"])
    ckf_summary_writer.writeMeasurements = False
    ckf_summary_writer.McEventCollection = OFFICIAL_MASTER_EMPTY_TRUTH_KEY
    ckf_states_writer.noDiagnostics = True
    ckf_seed_writer.noDiagnostics = True

    fitter.noDiagnostics = False
    fitter.ActsLogging = "INFO"
    fitter.SummaryWriter = True
    fitter.StatesWriter = False
    refit_states_writer.noDiagnostics = True
    refit_summary_writer.noDiagnostics = False
    refit_summary_writer.FilePath = str(arm_paths["ckf1_summary_root"])
    refit_summary_writer.writeMeasurements = False
    refit_summary_writer.McEventCollection = OFFICIAL_MASTER_EMPTY_TRUTH_KEY

    # Verify unmodified base_9efc808c seed covariance (legacy swapped loc0/loc1, unrot sigma_phi)
    exp_cov = arm_spec["expected_seed_covariance"]
    _assert_close(f"{arm_id}.TrackSeed.covLoc0", float(track_seed.covLoc0), exp_cov["covLoc0"])
    _assert_close(f"{arm_id}.TrackSeed.covLoc1", float(track_seed.covLoc1), exp_cov["covLoc1"])
    _assert_close(f"{arm_id}.TrackSeed.covPhi", float(track_seed.covPhi), exp_cov["covPhi"])
    _assert_close(f"{arm_id}.TrackSeed.covTheta", float(track_seed.covTheta), exp_cov["covTheta"])
    _assert_close(f"{arm_id}.TrackSeed.covQOverP", float(track_seed.covQOverP), exp_cov["covQOverP"])
    _assert_close(
        f"{arm_id}.KalmanFitterTool1.SeedCovarianceScale",
        float(fitter.SeedCovarianceScale),
        float(arm_spec["seed_covariance_scale"]),
    )

    acc.merge(ckf_acc)
    applied_record: dict[str, Any] = {
        "arm_id": arm_id,
        "alg_name": alg_name,
        "output_collection": out_coll,
        "frame": arm_spec["frame"],
        "geometry_rotation": False,
        "is_official_master": True,
        "scan_mode": arm_spec["scan_mode"],
        "masked_layers": list(arm_spec["masked_layers"]),
        "backward": bool(arm_spec["backward"]),
        "seed_covariance": {
            "covLoc0": float(track_seed.covLoc0),
            "covLoc1": float(track_seed.covLoc1),
            "covPhi": float(track_seed.covPhi),
            "covTheta": float(track_seed.covTheta),
            "covQOverP": float(track_seed.covQOverP),
            "std_cluster": float(track_seed.std_cluster),
        },
        "SeedCovarianceScale": float(fitter.SeedCovarianceScale),
        "summary_writer_mc_event_collection": OFFICIAL_MASTER_EMPTY_TRUTH_KEY,
        "ckf_summary_root": str(arm_paths["ckf_summary_root"]),
        "ckf1_summary_root": str(arm_paths["ckf1_summary_root"]),
    }
    return ckf_alg, applied_record


# ---------------------------------------------------------------------------
# Subcommand 1: simulate
# ---------------------------------------------------------------------------


def cmd_simulate(args: argparse.Namespace) -> int:
    t0 = time.monotonic()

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
        else compute_subchunk_seed(int(args.global_sub_idx))
    )
    run_number = (
        int(args.run_number)
        if args.run_number is not None
        else (
            compute_subchunk_run_number(int(args.global_sub_idx))
            if args.global_sub_idx is not None
            else STAGE16_RUN_BASE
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
        "species": pdg_to_species(int(gun_spec["pid"])),
        "events": events,
        "pdg": int(gun_spec["pid"]),
        "mass_mev": float(gun_spec["mass"]),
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
# Subcommand 3: reconstruct (rotated | unrotated | official_master)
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
    """Return `(momentum_to_gev, length_to_mm)` for Athena `TruthEvent` HepMC3 events."""
    _ = gen_event
    return 1.0e-3, 1.0


def extract_truth_gun_record(
    gen_event: Any,
    *,
    source_entry: int,
    event_nr: int,
    expected_abs_pdg: int | None = None,
) -> dict[str, Any]:
    """Extract primary gun truth (`0 < barcode < 200000`, `abs(pdg) == expected_abs_pdg`)."""
    if expected_abs_pdg is not None and abs(int(expected_abs_pdg)) not in (11, 13):
        raise ValueError(f"expected_abs_pdg must be 11 or 13, got {expected_abs_pdg!r}")
    allowed_abs = (abs(int(expected_abs_pdg)),) if expected_abs_pdg is not None else (11, 13)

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
        if abs(pdg_val) not in allowed_abs:
            continue
        bc = _extract_hepmc_barcode(p)
        if not (0 < bc < PRIMARY_BARCODE_MAX_EXCL):
            continue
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

    primary = select_primary_particle(candidates, expected_abs_pdg=expected_abs_pdg)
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

    is_master = args.frame == "official_master"
    geometry_rotation, material_source = resolve_frame_and_material(
        args.frame,
        args.scan_mode,
        args.material_map,
    )
    selected_arms = (
        [tok.strip() for tok in args.arms.split(",") if tok.strip()]
        if args.arms
        else None
    )
    arm_specs = build_reco_arm_specs(
        args.frame,
        args.scan_mode,
        selected_arms=selected_arms,
    )
    validate_frame_homogeneity(arm_specs)

    if is_master:
        assert_official_master_uncontaminated(env=os.environ)

    events = int(args.events)
    skip = int(args.skip)
    expected_abs_pdg = int(args.expected_abs_pdg) if args.expected_abs_pdg is not None else None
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

    default_flags_snapshot: dict[str, Any] = {}
    overlay_flags_snapshot: dict[str, Any] = {}
    if not is_master:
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

    if is_master:
        configFlags.TrackingGeometry.MaterialSource = material_source
    else:
        configFlags.TrackingGeometry.GeometryRotation = geometry_rotation
        configFlags.TrackingGeometry.MaterialSource = material_source
        overlay_flags_snapshot = apply_stage16_overlay_flags(configFlags)

    configFlags.Input.Files = [str(in_path)]
    configFlags.lock()

    acc = MainServicesCfg(configFlags)
    acc.merge(PoolReadCfg(configFlags))
    acc.merge(FaserGeometryCfg(configFlags))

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
        if is_master:
            _, applied_rec = _configure_official_master_ckf_arm(
                acc,
                configFlags,
                arm_spec=spec,
                arm_paths=arm_paths,
                ckf2_cfg_fn=CKF2Cfg,
                comp_factory=CompFactory,
            )
        else:
            _, applied_rec = _configure_stage16_overlay_ckf_arm(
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

    if is_master:
        import ROOT

        class S16EmptyTruthEventAlg(PyAthena.Alg):
            """Record a 1-event empty McEventCollection (0 particles) in AthBeginSeq before CKF2.

            Added after `acc.foreach_component("*")` (PyAthena.Alg has no GaudiConfig2
            `_descriptors`) and scheduled on `AthBeginSeq` so it executes strictly before
            `AthAlgSeq` (`CKF2_*`). Avoids unmodified base_9efc808c
            `RootTrajectorySummaryWriterTool.cxx:451-455` `if (!truthParameters) continue;`
            drops/desyncs while `TruthGunExtractAlg` continues reading `"TruthEvent"`.
            """

            def __init__(
                self,
                name: str = "S16EmptyTruthEventAlg",
                key: str = OFFICIAL_MASTER_EMPTY_TRUTH_KEY,
            ):
                super().__init__(name=name)
                self._key = str(key)

            def execute(self):
                coll = ROOT.McEventCollection()
                gen_ev = ROOT.HepMC3.GenEvent()
                ROOT.SetOwnership(gen_ev, False)
                coll.push_back(gen_ev)
                ROOT.SetOwnership(coll, False)
                sc_rec = self.evtStore.record(coll, self._key)
                ok_rec = (
                    bool(sc_rec.isSuccess())
                    if hasattr(sc_rec, "isSuccess")
                    else (int(sc_rec) == int(PyAthena.StatusCode.Success))
                )
                if not ok_rec:
                    self.msg.error(
                        f"Failed to record empty McEventCollection at {self._key!r} (sc={sc_rec!r})"
                    )
                    return PyAthena.StatusCode.Failure
                return PyAthena.StatusCode.Success

        acc.addEventAlgo(S16EmptyTruthEventAlg(), sequenceName="AthBeginSeq")

    truth_records: list[dict[str, Any]] = []
    if write_truth_gun:
        class TruthGunExtractAlg(PyAthena.Alg):
            """Read-only primary gun truth extractor (`0 < barcode < 200000`, `abs(pdg)` matched)."""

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
                    expected_abs_pdg=expected_abs_pdg,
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
        frame=args.frame,
        resolved_material_map=resolved_material_map,
        material_source=material_source,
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
        "is_official_master": is_master,
        "material_source": material_source,
        "resolved_material_map": resolved_material_map,
        "resolved_material_basename": mat_resolution["resolved_basename"],
        "scan_mode": args.scan_mode,
        "expected_abs_pdg": expected_abs_pdg,
        "default_flags_snapshot": default_flags_snapshot,
        "overlay_flags_snapshot": overlay_flags_snapshot,
        "arms": applied_arms,
    }
    emit_effective_config_log(pre_run_payload)

    sc = acc.run(maxEvents=events)
    loaded_libs = collect_loaded_libs()

    lib_check_error: str | None = None
    lib_check: dict[str, Any]
    try:
        if is_master:
            lib_check = assert_official_master_uncontaminated(
                env=os.environ,
                loaded_libs=loaded_libs,
            )
        else:
            lib_check = assert_overlay_libs_loaded(loaded_libs)
    except RuntimeError as exc:
        lib_check_error = str(exc)
        lib_check = {
            "verified": False,
            "error": lib_check_error,
        }

    missing_outputs = [
        str(p) for p in expected_root_files if (not p.is_file() or p.stat().st_size == 0)
    ]
    if write_truth_gun and (not truth_gun_path.is_file() or truth_gun_path.stat().st_size == 0):
        missing_outputs.append(str(truth_gun_path))

    success = bool(sc.isSuccess()) and (len(missing_outputs) == 0) and (lib_check_error is None)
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
        "lib_check": lib_check,
    }
    atomic_write_json(meta_path, meta)
    if not success:
        print(
            f"ERROR: Stage 16 reconstruct failed (frame={args.frame}, isSuccess={sc.isSuccess()}, "
            f"missing_outputs={missing_outputs}, lib_check_error={lib_check_error})",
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
            "Stage 16 Multi-Species Clean Air-Gap Gun Runner "
            "(mu+/mu-/e+/e- Sim / Digi / Rotated+Unrotated+OfficialMaster Reco)."
        )
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    # simulate
    p_sim = sub.add_parser("simulate", help="Simulate mono-energetic muons or electrons from clean air gap.")
    p_sim.add_argument(
        "--scan-mode",
        choices=["3st", "4st"],
        default=None,
        help="Scan mode ('3st' -> z=-10 mm or '4st' -> z=-1915 mm).",
    )
    p_sim.add_argument(
        "--gun-z-mm",
        type=float,
        default=None,
        help="Explicit z_F [mm] inside verified air gap.",
    )
    p_sim.add_argument("--p-gev", type=float, required=True, help="Mono-energetic beam momentum [GeV].")
    p_sim.add_argument(
        "--pdg",
        type=int,
        choices=list(SUPPORTED_GUN_PDGS),
        required=True,
        help="-13 (mu+), +13 (mu-), -11 (e+), +11 (e-).",
    )
    p_sim.add_argument("--events", type=int, required=True, help="Number of events to simulate.")
    p_sim.add_argument("--global-sub-idx", type=int, default=None, help="Global subchunk index for seed/run.")
    p_sim.add_argument("--seed", type=int, default=None, help="RNG seed (required unless --global-sub-idx is set).")
    p_sim.add_argument("--run-number", type=int, default=None, help="MC run number.")
    p_sim.add_argument("--radius-mm", type=float, default=DEFAULT_RADIUS_MM, help="Uniform disk radius [mm].")
    p_sim.add_argument("--theta-half-rad", type=float, default=DEFAULT_THETA_HALF_RAD, help="EMThetaXY half-angle [rad].")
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
    p_rec = sub.add_parser("reconstruct", help="Run isolated multi-arm CKF2+KF1 reconstruction.")
    p_rec.add_argument(
        "--frame",
        choices=["rotated", "unrotated", "official_master"],
        required=True,
    )
    p_rec.add_argument("--scan-mode", choices=["3st", "4st"], required=True)
    p_rec.add_argument("--input", type=Path, required=True, help="Input RDO.pool.root path.")
    p_rec.add_argument("--output-dir", type=Path, required=True, help="Scratch directory for per-arm ROOT outputs.")
    p_rec.add_argument("--events", type=int, default=-1, help="Max events (-1 for all).")
    p_rec.add_argument("--skip", type=int, default=0, help="Events to skip (default: 0).")
    p_rec.add_argument(
        "--expected-abs-pdg",
        type=int,
        choices=[11, 13],
        default=None,
        help="Expected primary gun |PDG| (13 for muon, 11 for electron) for TruthGunExtractAlg.",
    )
    p_rec.add_argument("--arms", default="", help="Optional comma-separated subset of arm IDs.")
    p_rec.add_argument("--material-map", default="", help="Optional explicit ACTS material map path.")
    p_rec.add_argument(
        "--always-write-truth-gun",
        action="store_true",
        help="Force TruthGunExtractAlg to write truth_gun.json even on unrotated/master pass.",
    )
    p_rec.add_argument("--meta-json", type=Path, default=None, help="Optional reco_meta.json path.")
    p_rec.add_argument("--calypso-source", default="", help="Optional Calypso source path for git SHA.")
    p_rec.add_argument("--calypso-git-sha", default="", help="Optional explicit Calypso git SHA.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if args.subcommand == "simulate":
        if args.seed is None and args.global_sub_idx is None:
            parser.error("simulate requires either --seed or --global-sub-idx")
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
