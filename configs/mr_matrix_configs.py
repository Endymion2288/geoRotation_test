#!/usr/bin/env python3
"""Programmatic 16-arm (+ exploratory) configuration matrix generator and validator.

Generates the canonical Stage 10 MR-refactor validation matrix specified in
`roadmap/06_mr_refactor_blueprint.md` (§4.1–§4.4, §5.2):
  - 8 Unrotated arms: U0_baseline .. U7_all_mr2
  - 8 Rotated arms:   R0_rot_only .. R7_all_stage09
  - 3 Exploratory controls: E1_prefilter, E2_dedup, E3_stripfit (plus optional
    explicit dual-frame variants *_unrot / *_rot)

Enforces fail-fast illegal-configuration guards (G1–G5) and asserts strict
cross-arm invariance on inputs, geometry, conditions, alignment, truth-matching,
cuts, and denominator so every performance delta isolates solely the target switch.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

DEFAULT_SAMPLES_JSON = Path(__file__).resolve().parent / "mr_matrix_samples.json"

SUPPORTED_ABS_PDG_HYPOTHESES = frozenset({11, 13, 15, 211, 321, 2212})

# Canonical seed covariance constants matching CKF2Config.py & Blueprint §4.1-4.2
SIGMA_LOC0_FINE_MM = 1.9e-2
SIGMA_LOC1_COARSE_MM = 9.0e-1
SIGMA_PHI_LEGACY_RAD = 3.3e-2
SIGMA_THETA_DEFAULT_RAD = 2.9e-4
SIGMA_TY_ANISO_RAD = 1.0e-4
SIGMA_TX_ANISO_RAD = 2.9e-4
SEED_POLE_FLOOR = SIGMA_THETA_DEFAULT_RAD / SIGMA_PHI_LEGACY_RAD  # ~8.7878788e-3
DEFAULT_INITIAL_VARIANCE_INFLATION = [100.0, 100.0, 100.0, 100.0, 1000.0]

OFFICIAL_SEED_B_TESLA = 0.55
EXPERIMENTAL_SEED_B_TESLA = 0.473662
EXPERIMENTAL_TAG = "[EXPERIMENTAL CONFIGURATION]"

DEFAULT_UNROTATED_MATERIAL_MAP = (
    "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
)
DEFAULT_ROTATED_MATERIAL_MAP = (
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/calypso_master_sync_v1/material/"
    "material-maps-alma9-rotated-rowmajor.json"
)

# Canonical shared analysis protocol invariants across all matrix arms
CANONICAL_PROTOCOL_INVARIANTS: dict[str, Any] = {
    "truth_matching": {
        "basis": "TrackerSimDataCollection_SDO_strip_majority_barcode_mod_1000000",
        "purity_min": 0.7,
        "purity_sensitivity": [0.5, 0.9],
        "charge_in_primary_match": False,
        "reco_p_in_primary_match": False,
        "best_match_order": ["n_majority_hits_desc", "n_measurements_desc", "chi2_ndof_asc", "track_nr_asc"],
    },
    "track_selection": {
        "name": "Good95",
        "has_fitted_params": True,
        "min_measurements": 12,
        "max_chi2_ndof": 25.0,
        "max_rmax_mm": 95.0,
        "min_ndf": 1,
    },
    "p_resolution_macro_cut": {
        "name": "test_pResolution_33ca2281",
        "max_chi2_ndof": 20.0,
        "max_rmax_smt_mm": 90.0,
        "min_ndf_exclusive": 9,
        "nbins": 100,
        "xmin": -1.2,
        "xmax": 1.2,
    },
    "denominator": {
        "mc_single_track": "fiducial_truth_particles_in_event",
        "mc_two_track": "events_with_ge_2_fiducial_truth_particles",
        "overlay": "events_with_og_longTracks_eq_2_and_valid_truth_pair",
        "real_data": "unique_eventID_full_segment_events",
    },
}

CORE_ARM_IDS: tuple[str, ...] = (
    "U0_baseline",
    "U1_smoothing",
    "U2_fixnan",
    "U3_localtan",
    "U4_seedb",
    "U5_covloc",
    "U6_angcov",
    "U7_all_mr2",
    "R0_rot_only",
    "R1_smoothing",
    "R2_fixnan",
    "R3_localtan",
    "R4_seedb",
    "R5_covloc",
    "R6_angcov",
    "R7_all_stage09",
)

EXPLORATORY_ARM_IDS: tuple[str, ...] = (
    "E1_prefilter",
    "E2_dedup",
    "E3_stripfit",
)

EXPLORATORY_UNROT_ARM_IDS: tuple[str, ...] = (
    "E1_prefilter_unrot",
    "E2_dedup_unrot",
    "E3_stripfit_unrot",
)

KEY_FOUR_ARMS: tuple[str, ...] = (
    "U0_baseline",
    "R0_rot_only",
    "U7_all_mr2",
    "R7_all_stage09",
)


def default_faser_acts_flags() -> dict[str, Any]:
    """Return official-master compatible defaults for all FaserActs.* switches."""
    return {
        "AbsPdgHypothesis": 13,
        "CkfMultipleScattering": True,
        "CkfEnergyLoss": True,
        "MaxSharedClusters": 6,
        "MinNumberMeasurements": 12,
        "RefitCovarianceScale": 10.0,
        "OriginOffsetMm": 10.0,
        "BackwardOriginZMm": 2470.0,
        "MinSeedClusters": 10,
        "MaxSharedSeedClusters": 6,
        "std_cluster": 0.0231,
        "IsolateCandidateSmoothing": False,
        "FixGetYNaN": False,
        "UseLocalTangent": False,
        "SeedBFieldTesla": OFFICIAL_SEED_B_TESLA,
        "FixSeedLocCovariance": False,
        "UseAnisotropicSeedAngles": False,
        "SeedSigmaTy": SIGMA_TY_ANISO_RAD,
        "SeedSigmaTx": SIGMA_TX_ANISO_RAD,
        "SeedPoleFloor": SEED_POLE_FLOOR,
        "SeedPreFilter": False,
        "PreFilterMaxTx": 0.12,
        "PreFilterMaxDeltaTx": 0.045,
        "PreFilterMaxXSagittaMm": 5.0,
        "SeedImprovedDedup": False,
        "MaxSharedS23Clusters": 4,
        "SeedMaxReducedChi2": 35.0,
        "SeedStripFieldFit": False,
        "FieldGridZMinMm": -2000.0,
        "FieldGridZMaxMm": 2600.0,
        "FieldGridStepMm": 1.0,
    }


def compute_seed_covariance(
    geometry_rotation: bool,
    fix_seed_loc_covariance: bool,
    use_anisotropic_seed_angles: bool,
    inflation: Sequence[float] = DEFAULT_INITIAL_VARIANCE_INFLATION,
    sigma_ty: float = SIGMA_TY_ANISO_RAD,
    sigma_tx: float = SIGMA_TX_ANISO_RAD,
    pole_floor: float = SEED_POLE_FLOOR,
) -> dict[str, Any]:
    """Compute exact CircleFitTrackSeedTool covariance parameters per Blueprint §4.1–4.2."""
    if len(inflation) != 5:
        raise ValueError(f"initialVarianceInflation must have 5 entries, got {len(inflation)}")
    inf = [float(x) for x in inflation]

    if fix_seed_loc_covariance:
        cov_loc0 = inf[0] * (SIGMA_LOC0_FINE_MM ** 2)
        cov_loc1 = inf[1] * (SIGMA_LOC1_COARSE_MM ** 2)
    else:
        cov_loc0 = inf[0] * (SIGMA_LOC1_COARSE_MM ** 2)
        cov_loc1 = inf[1] * (SIGMA_LOC0_FINE_MM ** 2)

    cov_theta = inf[3] * (SIGMA_THETA_DEFAULT_RAD ** 2)
    p_ref = 1000.0
    sigma_qop = (0.1 * p_ref) / (p_ref * p_ref)
    cov_qop = inf[4] * (sigma_qop ** 2)

    if geometry_rotation:
        use_phys_slope_cov = False
        if use_anisotropic_seed_angles:
            cov_phi = inf[2] * (sigma_ty ** 2)
            cov_theta = inf[3] * (sigma_tx ** 2)
        else:
            # MR1 pure spherical-to-equatorial Jacobian (isotropic sigma_dir = 2.9e-4 rad)
            cov_phi = inf[2] * (SIGMA_THETA_DEFAULT_RAD ** 2)
    else:
        cov_phi = inf[2] * (SIGMA_PHI_LEGACY_RAD ** 2)
        use_phys_slope_cov = bool(use_anisotropic_seed_angles)

    return {
        "covLoc0": cov_loc0,
        "covLoc1": cov_loc1,
        "covPhi": cov_phi,
        "covTheta": cov_theta,
        "covQOverP": cov_qop,
        "UsePhysicalSlopeCovariance": use_phys_slope_cov,
        "SeedSlopeVarTy": inf[2] * (sigma_ty ** 2),
        "SeedSlopeVarTx": inf[3] * (sigma_tx ** 2),
        "SeedPoleFloor": float(pole_floor),
        "initialVarianceInflation": inf,
    }


def compute_unrotated_spd_slope_covariance(
    tx: float,
    ty: float,
    var_tx: float = DEFAULT_INITIAL_VARIANCE_INFLATION[3] * (SIGMA_TX_ANISO_RAD ** 2),
    var_ty: float = DEFAULT_INITIAL_VARIANCE_INFLATION[2] * (SIGMA_TY_ANISO_RAD ** 2),
    pole_floor: float = SEED_POLE_FLOOR,
) -> tuple[float, float, float]:
    """Reference implementation of Blueprint §4.2 SPD pole-regularized 2x2 Jacobian.

    Returns (Sigma_phi_phi, Sigma_phi_theta, Sigma_theta_theta) in rad^2.
    """
    r_perp = math.hypot(tx, ty)
    if r_perp > 1.0e-12:
        c_hat = tx / r_perp
        s_hat = ty / r_perp
    else:
        c_hat = 1.0
        s_hat = 0.0

    r_eff = math.hypot(r_perp, pole_floor)
    inv_r_eff = 1.0 / r_eff
    inv_1pr2 = 1.0 / (1.0 + r_perp * r_perp)

    j00 = -s_hat * inv_r_eff
    j01 = c_hat * inv_r_eff
    j10 = c_hat * inv_1pr2
    j11 = s_hat * inv_1pr2

    denom = r_perp * r_perp + pole_floor * pole_floor
    w_pole = (pole_floor ** 4) / (denom * denom)
    pole_term = w_pole * max(var_tx - var_ty, 0.0) / (pole_floor * pole_floor)

    s_pp = j00 * j00 * var_tx + j01 * j01 * var_ty + pole_term
    s_pt = j00 * j10 * var_tx + j01 * j11 * var_ty
    s_tt = j10 * j10 * var_tx + j11 * j11 * var_ty
    return (s_pp, s_pt, s_tt)


def detect_experimental_overrides(faser_acts: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return explicit `[EXPERIMENTAL CONFIGURATION]` metadata entries."""
    overrides: list[dict[str, Any]] = []
    b_val = float(faser_acts.get("SeedBFieldTesla", OFFICIAL_SEED_B_TESLA))
    if not math.isclose(b_val, OFFICIAL_SEED_B_TESLA, rel_tol=0.0, abs_tol=1.0e-9):
        overrides.append(
            {
                "tag": EXPERIMENTAL_TAG,
                "parameter": "SeedBFieldTesla",
                "value": b_val,
                "official_default": OFFICIAL_SEED_B_TESLA,
                "label": f"SeedBFieldTesla={b_val:g} T",
                "reason": "Effective dipole B-field calibration deviating from official 0.55 T default",
            }
        )
    for exp_flag, desc in (
        ("SeedPreFilter", "Exploratory segment pre-filter before circle seeding"),
        ("SeedImprovedDedup", "Exploratory S2/S3 seed deduplication and chi2 cut"),
        ("SeedStripFieldFit", "Exploratory 18-cluster physical FASER field-profile strip fit"),
    ):
        if bool(faser_acts.get(exp_flag, False)):
            overrides.append(
                {
                    "tag": EXPERIMENTAL_TAG,
                    "parameter": exp_flag,
                    "value": True,
                    "official_default": False,
                    "label": f"{exp_flag}=True",
                    "reason": desc,
                }
            )
    return overrides


def validate_arm_config(
    arm: Mapping[str, Any],
    *,
    require_material_exists: bool = False,
) -> None:
    """Enforce fail-fast illegal-state guards G1–G5 from Blueprint §4.3."""
    rot = bool(arm["geometry_rotation"])
    mat = arm["material_map"]
    mat_frame = str(mat.get("frame", ""))
    mat_path = str(mat.get("path", ""))

    # G1: Material map frame consistency
    if rot and mat_frame != "rotated_rowmajor":
        raise ValueError(
            f"Illegal half-rotated state (G1) in arm {arm['arm_id']}: "
            f"geometry_rotation=True requires material_map.frame='rotated_rowmajor', got {mat_frame!r}"
        )
    if (not rot) and mat_frame != "unrotated":
        raise ValueError(
            f"Illegal half-rotated state (G1) in arm {arm['arm_id']}: "
            f"geometry_rotation=False requires material_map.frame='unrotated', got {mat_frame!r}"
        )

    # G2: Never silently fall back to unrotated map when rotated
    if rot:
        if (not mat_path) or ("material-maps-alma9.json" in Path(mat_path).name and "rotated" not in Path(mat_path).name):
            raise ValueError(
                f"Illegal rotated material fallback (G2) in arm {arm['arm_id']}: "
                f"refusing unrotated/empty material map {mat_path!r}"
            )
        if require_material_exists and not Path(mat_path).is_file():
            raise FileNotFoundError(
                f"Missing rotated material map (G2) for arm {arm['arm_id']}: {mat_path}"
            )
    elif require_material_exists and mat_path and not Path(mat_path).is_file():
        raise FileNotFoundError(
            f"Missing unrotated material map for arm {arm['arm_id']}: {mat_path}"
        )

    seed_cov = arm["seed_covariance"]
    use_phys = bool(seed_cov["UsePhysicalSlopeCovariance"])
    cov_phi = float(seed_cov["covPhi"])

    # G3: Unrotated static pole covPhi guard
    if (not rot) and (not use_phys) and cov_phi < 1.0e-3:
        raise ValueError(
            f"Illegal unrotated pole covPhi (G3) in arm {arm['arm_id']}: "
            f"geometry_rotation=False, UsePhysicalSlopeCovariance=False, covPhi={cov_phi} < 1e-3"
        )

    # G4: Rotated frame must NOT use unrotated pole Jacobian
    if rot and use_phys:
        raise ValueError(
            f"Illegal rotated physical-slope Jacobian (G4) in arm {arm['arm_id']}: "
            f"geometry_rotation=True must not enable UsePhysicalSlopeCovariance=True"
        )

    # G5: Particle hypothesis whitelist
    pdg = int(arm["faser_acts"].get("AbsPdgHypothesis", 13))
    if pdg not in SUPPORTED_ABS_PDG_HYPOTHESES:
        raise ValueError(
            f"Unsupported AbsPdgHypothesis (G5) in arm {arm['arm_id']}: "
            f"{pdg} not in {sorted(SUPPORTED_ABS_PDG_HYPOTHESES)}"
        )


def _build_arm(
    arm_id: str,
    group: str,
    description: str,
    *,
    geometry_rotation: bool,
    overrides: Mapping[str, Any],
    unrotated_material_map: str,
    rotated_material_map: str,
    abs_pdg_hypothesis: int = 13,
) -> dict[str, Any]:
    flags = default_faser_acts_flags()
    flags["AbsPdgHypothesis"] = int(abs_pdg_hypothesis)
    for k, v in overrides.items():
        if k not in flags:
            raise KeyError(f"Unknown FaserActs flag {k!r} in arm {arm_id}")
        flags[k] = v

    seed_cov = compute_seed_covariance(
        geometry_rotation=geometry_rotation,
        fix_seed_loc_covariance=bool(flags["FixSeedLocCovariance"]),
        use_anisotropic_seed_angles=bool(flags["UseAnisotropicSeedAngles"]),
        sigma_ty=float(flags["SeedSigmaTy"]),
        sigma_tx=float(flags["SeedSigmaTx"]),
        pole_floor=float(flags["SeedPoleFloor"]),
    )

    material_map = (
        {
            "path": rotated_material_map,
            "frame": "rotated_rowmajor",
            "source_flag": "RotatedInput",
        }
        if geometry_rotation
        else {
            "path": unrotated_material_map,
            "frame": "unrotated",
            "source_flag": "Input",
        }
    )

    exp_overrides = detect_experimental_overrides(flags)
    arm: dict[str, Any] = {
        "arm_id": arm_id,
        "group": group,
        "description": description,
        "geometry_rotation": bool(geometry_rotation),
        "frame_label": "rotated_acts" if geometry_rotation else "unrotated_faser",
        "material_map": material_map,
        "faser_acts": flags,
        "seed_covariance": seed_cov,
        "is_experimental": bool(exp_overrides),
        "experimental_tag": EXPERIMENTAL_TAG if exp_overrides else None,
        "experimental_overrides": exp_overrides,
        "experimental_override_labels": [e["label"] for e in exp_overrides],
        "protocol_invariants": deepcopy(CANONICAL_PROTOCOL_INVARIANTS),
    }
    validate_arm_config(arm, require_material_exists=False)
    return arm


def generate_matrix(
    *,
    include_exploratory: bool = True,
    include_unrot_exploratory: bool = False,
    unrotated_material_map: str = DEFAULT_UNROTATED_MATERIAL_MAP,
    rotated_material_map: str = DEFAULT_ROTATED_MATERIAL_MAP,
    abs_pdg_hypothesis: int = 13,
    geometry: str = "FASERNU-04",
    conditions: str = "OFLCOND-FASER-05",
    alignment_tag: str = "TRACKER-ALIGN-02",
    tracking_mode: str = "3station_forward",
    masked_layers: Sequence[int] | None = None,
) -> dict[str, Any]:
    """Generate the full 16 core arms (+ 3 or 6 exploratory controls) with invariants."""
    if masked_layers is None:
        if tracking_mode == "3station_forward":
            masked = [0, 1, 2, 3, 4, 5]
        elif tracking_mode in ("4station_ift_forward", "4station_ift_merge"):
            masked = []
        else:
            raise ValueError(f"Unknown tracking_mode: {tracking_mode!r}")
    else:
        masked = [int(x) for x in masked_layers]

    all_mr2_overrides: dict[str, Any] = {
        "IsolateCandidateSmoothing": True,
        "FixGetYNaN": True,
        "UseLocalTangent": True,
        "SeedBFieldTesla": EXPERIMENTAL_SEED_B_TESLA,
        "FixSeedLocCovariance": True,
        "UseAnisotropicSeedAngles": True,
    }

    specs: list[tuple[str, str, str, bool, dict[str, Any]]] = [
        # 8 Unrotated core arms
        ("U0_baseline", "baseline", "Official master baseline (unrotated, all improvements OFF)", False, {}),
        ("U1_smoothing", "individual_unrot", "Unrotated + IsolateCandidateSmoothing", False, {"IsolateCandidateSmoothing": True}),
        ("U2_fixnan", "individual_unrot", "Unrotated + FixGetYNaN", False, {"FixGetYNaN": True}),
        ("U3_localtan", "individual_unrot", "Unrotated + UseLocalTangent", False, {"UseLocalTangent": True}),
        ("U4_seedb", "individual_unrot", f"Unrotated + SeedBFieldTesla={EXPERIMENTAL_SEED_B_TESLA} T {EXPERIMENTAL_TAG}", False, {"SeedBFieldTesla": EXPERIMENTAL_SEED_B_TESLA}),
        ("U5_covloc", "individual_unrot", "Unrotated + FixSeedLocCovariance", False, {"FixSeedLocCovariance": True}),
        ("U6_angcov", "individual_unrot", "Unrotated + UseAnisotropicSeedAngles (SPD pole-regularized Jacobian)", False, {"UseAnisotropicSeedAngles": True}),
        ("U7_all_mr2", "all_unrot", f"Unrotated + all MR2 improvements (U1-U6) {EXPERIMENTAL_TAG}", False, dict(all_mr2_overrides)),
        # 8 Rotated core arms
        ("R0_rot_only", "rotation_only", "Pure GeometryRotation (MR1 only, isotropic sigma_phi=2.9e-4 rad Jacobian)", True, {}),
        ("R1_smoothing", "individual_rot", "Rotated + IsolateCandidateSmoothing", True, {"IsolateCandidateSmoothing": True}),
        ("R2_fixnan", "individual_rot", "Rotated + FixGetYNaN", True, {"FixGetYNaN": True}),
        ("R3_localtan", "individual_rot", "Rotated + UseLocalTangent", True, {"UseLocalTangent": True}),
        ("R4_seedb", "individual_rot", f"Rotated + SeedBFieldTesla={EXPERIMENTAL_SEED_B_TESLA} T {EXPERIMENTAL_TAG}", True, {"SeedBFieldTesla": EXPERIMENTAL_SEED_B_TESLA}),
        ("R5_covloc", "individual_rot", "Rotated + FixSeedLocCovariance", True, {"FixSeedLocCovariance": True}),
        ("R6_angcov", "individual_rot", "Rotated + UseAnisotropicSeedAngles (diagonal sigma_phi=1e-4, sigma_theta=2.9e-4)", True, {"UseAnisotropicSeedAngles": True}),
        ("R7_all_stage09", "all_rot", f"Rotated + all Stage-09 improvements (R0+R1-R6) {EXPERIMENTAL_TAG}", True, dict(all_mr2_overrides)),
    ]

    if include_exploratory:
        specs.extend(
            [
                ("E1_prefilter", "exploratory_rot", f"R7 + SeedPreFilter {EXPERIMENTAL_TAG}", True, {**all_mr2_overrides, "SeedPreFilter": True}),
                ("E2_dedup", "exploratory_rot", f"R7 + SeedImprovedDedup {EXPERIMENTAL_TAG}", True, {**all_mr2_overrides, "SeedImprovedDedup": True}),
                ("E3_stripfit", "exploratory_rot", f"R7 + SeedStripFieldFit {EXPERIMENTAL_TAG}", True, {**all_mr2_overrides, "SeedStripFieldFit": True}),
            ]
        )
        if include_unrot_exploratory:
            specs.extend(
                [
                    ("E1_prefilter_unrot", "exploratory_unrot", f"U7 + SeedPreFilter {EXPERIMENTAL_TAG}", False, {**all_mr2_overrides, "SeedPreFilter": True}),
                    ("E2_dedup_unrot", "exploratory_unrot", f"U7 + SeedImprovedDedup {EXPERIMENTAL_TAG}", False, {**all_mr2_overrides, "SeedImprovedDedup": True}),
                    ("E3_stripfit_unrot", "exploratory_unrot", f"U7 + SeedStripFieldFit {EXPERIMENTAL_TAG}", False, {**all_mr2_overrides, "SeedStripFieldFit": True}),
                ]
            )

    arms: dict[str, dict[str, Any]] = {}
    arm_order: list[str] = []
    for arm_id, group, desc, rot, ov in specs:
        arm = _build_arm(
            arm_id,
            group,
            desc,
            geometry_rotation=rot,
            overrides=ov,
            unrotated_material_map=unrotated_material_map,
            rotated_material_map=rotated_material_map,
            abs_pdg_hypothesis=abs_pdg_hypothesis,
        )
        arm["shared_run_context"] = {
            "geometry": geometry,
            "conditions": conditions,
            "alignment_tag": alignment_tag,
            "tracking_mode": tracking_mode,
            "masked_layers": list(masked),
        }
        arms[arm_id] = arm
        arm_order.append(arm_id)

    matrix = {
        "schema_version": 1,
        "core_arm_ids": list(CORE_ARM_IDS),
        "exploratory_arm_ids": [a for a in arm_order if a not in CORE_ARM_IDS],
        "arm_order": arm_order,
        "shared_run_context": {
            "geometry": geometry,
            "conditions": conditions,
            "alignment_tag": alignment_tag,
            "tracking_mode": tracking_mode,
            "masked_layers": list(masked),
            "abs_pdg_hypothesis": int(abs_pdg_hypothesis),
        },
        "protocol_invariants": deepcopy(CANONICAL_PROTOCOL_INVARIANTS),
        "arms": arms,
    }
    validate_matrix_invariants(matrix)
    return matrix


def validate_matrix_invariants(matrix: Mapping[str, Any]) -> None:
    """Assert identical inputs/alignment/conditions/truth-matching/cuts/denominator across all arms."""
    arms = matrix.get("arms", {})
    if not arms:
        raise ValueError("Matrix has no arms")

    arm_order = list(matrix.get("arm_order", arms.keys()))
    if set(arm_order) != set(arms.keys()):
        raise ValueError("arm_order does not match arms keys")

    ref_arm = arms[arm_order[0]]
    ref_ctx = ref_arm.get("shared_run_context")
    ref_proto = ref_arm.get("protocol_invariants")
    ref_pdg = int(ref_arm["faser_acts"]["AbsPdgHypothesis"])

    # Verify matching invariants never include charge or reco momentum
    tm = ref_proto["truth_matching"]
    if tm.get("charge_in_primary_match") is not False or tm.get("reco_p_in_primary_match") is not False:
        raise ValueError("Truth matching invariant violated: charge and reco p must NEVER be in primary match")

    for arm_id in arm_order:
        arm = arms[arm_id]
        validate_arm_config(arm, require_material_exists=False)
        if arm.get("shared_run_context") != ref_ctx:
            raise ValueError(f"Cross-arm shared_run_context mismatch in {arm_id}")
        if arm.get("protocol_invariants") != ref_proto:
            raise ValueError(f"Cross-arm protocol_invariants mismatch in {arm_id}")
        if int(arm["faser_acts"]["AbsPdgHypothesis"]) != ref_pdg:
            raise ValueError(f"Cross-arm AbsPdgHypothesis mismatch in {arm_id}")
        # Verify experimental tag consistency
        has_exp = bool(detect_experimental_overrides(arm["faser_acts"]))
        if bool(arm.get("is_experimental")) != has_exp:
            raise ValueError(f"Experimental flag mismatch in {arm_id}")
        if has_exp and arm.get("experimental_tag") != EXPERIMENTAL_TAG:
            raise ValueError(f"Missing {EXPERIMENTAL_TAG} tag in {arm_id}")


def get_arm_config(
    arm_id: str,
    *,
    unrotated_material_map: str = DEFAULT_UNROTATED_MATERIAL_MAP,
    rotated_material_map: str = DEFAULT_ROTATED_MATERIAL_MAP,
    abs_pdg_hypothesis: int = 13,
    geometry: str = "FASERNU-04",
    conditions: str = "OFLCOND-FASER-05",
    alignment_tag: str = "TRACKER-ALIGN-02",
    tracking_mode: str = "3station_forward",
) -> dict[str, Any]:
    """Fetch a single validated arm configuration by ID."""
    matrix = generate_matrix(
        include_exploratory=True,
        include_unrot_exploratory=True,
        unrotated_material_map=unrotated_material_map,
        rotated_material_map=rotated_material_map,
        abs_pdg_hypothesis=abs_pdg_hypothesis,
        geometry=geometry,
        conditions=conditions,
        alignment_tag=alignment_tag,
        tracking_mode=tracking_mode,
    )
    if arm_id not in matrix["arms"]:
        raise KeyError(f"Unknown arm_id {arm_id!r}; valid: {matrix['arm_order']}")
    return matrix["arms"][arm_id]


def group_arms_by_frame(arm_ids: Sequence[str], matrix: Mapping[str, Any] | None = None) -> dict[str, list[str]]:
    """Partition arm IDs into unrotated vs rotated batches for single-pass multi-instance execution."""
    m = matrix or generate_matrix(include_exploratory=True, include_unrot_exploratory=True)
    grouped: dict[str, list[str]] = {"unrotated": [], "rotated": []}
    for aid in arm_ids:
        if aid not in m["arms"]:
            raise KeyError(f"Unknown arm_id {aid!r}")
        key = "rotated" if m["arms"][aid]["geometry_rotation"] else "unrotated"
        grouped[key].append(aid)
    return grouped


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Stage 10 MR refactor configuration matrix JSON.")
    parser.add_argument("--output", type=Path, default=None, help="Output JSON path (default: print to stdout)")
    parser.add_argument("--tracking-mode", default="3station_forward", choices=["3station_forward", "4station_ift_forward", "4station_ift_merge"])
    parser.add_argument("--geometry", default="FASERNU-04")
    parser.add_argument("--conditions", default="OFLCOND-FASER-05")
    parser.add_argument("--alignment-tag", default="TRACKER-ALIGN-02")
    parser.add_argument("--abs-pdg", type=int, default=13)
    parser.add_argument("--no-exploratory", action="store_true")
    parser.add_argument("--include-unrot-exploratory", action="store_true")
    args = parser.parse_args(argv)

    matrix = generate_matrix(
        include_exploratory=not args.no_exploratory,
        include_unrot_exploratory=args.include_unrot_exploratory,
        abs_pdg_hypothesis=args.abs_pdg,
        geometry=args.geometry,
        conditions=args.conditions,
        alignment_tag=args.alignment_tag,
        tracking_mode=args.tracking_mode,
    )
    text = json.dumps(matrix, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
