#!/usr/bin/env python3
"""Stage 11 Physics Investigation Arm Registry & Single-Pass Athena Runner.

Defines the exact 15 core/control arms + 3 Task 4 material-control arms
grouped into same-frame batches per `roadmap/07_physics_investigations_plan.md` §1.3:
  - G1_U_core   (GeometryRotation=False): U0_baseline, U1_smoothing, U3_localtan, U4_seedb
  - G2_U_comb   (GeometryRotation=False): U_134_fixedcov, U7_no_localtan, U7_all_mr2
  - G3_R_core   (GeometryRotation=True):  R0_rot_only, R1_smoothing, R3_localtan, R4_seedb
  - G4_R_comb   (GeometryRotation=True):  R_134_fixedcov, R7_no_localtan, R7_no_smooth, R7_all_stage09
  - G_U_all7    (GeometryRotation=False): G1_U_core + G2_U_comb (fast single-pass for 100116/100117)
  - G_R_all8    (GeometryRotation=True):  G3_R_core + G4_R_comb (fast single-pass for 100116/100117)
  - G_110038_U  (GeometryRotation=False): U0_baseline, U3_localtan, U7_no_localtan, U7_all_mr2
  - G_110038_R  (GeometryRotation=True):  R0_rot_only, R3_localtan, R7_no_localtan, R7_all_stage09
  - G_T4_mat    (GeometryRotation=True):  R7_all_stage09, R7_eloss_off, R7_ms_off, R7_eloss_ms_off

Also provides the CLI Athena runner (`run` subcommand) that executes any same-frame
Stage 11 arm group in a single read-only pass of `mr_integration/run` while attaching
a lightweight read-only PyAthena observer (`Stage11TruthDiscObserver`) to record exact
HepMC3 discrete G4 continuation vertices (`TruthEvent`) for `truth_particles`.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import datetime
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import time
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs.mr_matrix_configs import (  # noqa: E402
    CANONICAL_PROTOCOL_INVARIANTS,
    DEFAULT_ROTATED_MATERIAL_MAP,
    DEFAULT_UNROTATED_MATERIAL_MAP,
    EXPERIMENTAL_SEED_B_TESLA,
    EXPERIMENTAL_TAG,
    OFFICIAL_SEED_B_TESLA,
    compute_seed_covariance,
    default_faser_acts_flags,
    detect_experimental_overrides,
    validate_arm_config,
)

# Canonical stable integer encoding for compact ROOT TTrees (stage11_tuple_reduce)
STAGE11_ARM_ORDER: tuple[str, ...] = (
    # 7 Unrotated core/control arms
    "U0_baseline",
    "U1_smoothing",
    "U3_localtan",
    "U4_seedb",
    "U_134_fixedcov",
    "U7_no_localtan",
    "U7_all_mr2",
    # 8 Rotated core/control arms
    "R0_rot_only",
    "R1_smoothing",
    "R3_localtan",
    "R4_seedb",
    "R_134_fixedcov",
    "R7_no_localtan",
    "R7_no_smooth",
    "R7_all_stage09",
    # 3 Task 4 material-control arms (GeometryRotation=True)
    "R7_eloss_off",
    "R7_ms_off",
    "R7_eloss_ms_off",
)

CORE15_ARM_IDS: tuple[str, ...] = STAGE11_ARM_ORDER[:15]
T4_MAT_ARM_IDS: tuple[str, ...] = (
    "R7_all_stage09",
    "R7_eloss_off",
    "R7_ms_off",
    "R7_eloss_ms_off",
)

ARM_ID_TO_INT: dict[str, int] = {aid: idx for idx, aid in enumerate(STAGE11_ARM_ORDER)}
INT_TO_ARM_ID: dict[int, str] = {idx: aid for idx, aid in enumerate(STAGE11_ARM_ORDER)}

# Blueprint §1.3 arm groups (strictly homogeneous GeometryRotation within each group)
STAGE11_ARM_GROUPS: dict[str, tuple[str, ...]] = {
    "G1_U_core": ("U0_baseline", "U1_smoothing", "U3_localtan", "U4_seedb"),
    "G2_U_comb": ("U_134_fixedcov", "U7_no_localtan", "U7_all_mr2"),
    "G3_R_core": ("R0_rot_only", "R1_smoothing", "R3_localtan", "R4_seedb"),
    "G4_R_comb": ("R_134_fixedcov", "R7_no_localtan", "R7_no_smooth", "R7_all_stage09"),
    "G_U_all7": (
        "U0_baseline",
        "U1_smoothing",
        "U3_localtan",
        "U4_seedb",
        "U_134_fixedcov",
        "U7_no_localtan",
        "U7_all_mr2",
    ),
    "G_R_all8": (
        "R0_rot_only",
        "R1_smoothing",
        "R3_localtan",
        "R4_seedb",
        "R_134_fixedcov",
        "R7_no_localtan",
        "R7_no_smooth",
        "R7_all_stage09",
    ),
    "G_110038_U": ("U0_baseline", "U3_localtan", "U7_no_localtan", "U7_all_mr2"),
    "G_110038_R": ("R0_rot_only", "R3_localtan", "R7_no_localtan", "R7_all_stage09"),
    "G_T4_mat": ("R7_all_stage09", "R7_eloss_off", "R7_ms_off", "R7_eloss_ms_off"),
}

# Blueprint Task 7 10-arm factorial matrix mapping
TASK7_FACTORIAL_MAP: dict[str, str] = {
    "F0": "U0_baseline",
    "F1": "R0_rot_only",
    "F2": "U1_smoothing",
    "F3": "U4_seedb",
    "F4": "U3_localtan",
    "F5": "R1_smoothing",
    "F6": "R4_seedb",
    "F7": "R3_localtan",
    "F8a": "U_134_fixedcov",
    "F8b": "U7_all_mr2",
    "F9a": "R_134_fixedcov",
    "F9b": "R7_all_stage09",
}


def _build_stage11_arm(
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
        "arm_int": ARM_ID_TO_INT[arm_id],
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


def generate_stage11_matrix(
    *,
    unrotated_material_map: str = DEFAULT_UNROTATED_MATERIAL_MAP,
    rotated_material_map: str = DEFAULT_ROTATED_MATERIAL_MAP,
    abs_pdg_hypothesis: int = 13,
    geometry: str = "FASERNU-04",
    conditions: str = "OFLCOND-FASER-05",
    alignment_tag: str = "TRACKER-ALIGN-02",
    tracking_mode: str = "3station_forward",
) -> dict[str, Any]:
    """Generate the complete validated Stage 11 arm registry (15 core/control + 3 T4 mat)."""
    if tracking_mode == "3station_forward":
        masked = [0, 1, 2, 3, 4, 5]
    elif tracking_mode == "4station_ift_forward":
        masked = []
    else:
        raise ValueError(f"Unsupported tracking_mode: {tracking_mode!r}")

    all_mr2: dict[str, Any] = {
        "IsolateCandidateSmoothing": True,
        "FixGetYNaN": True,
        "UseLocalTangent": True,
        "SeedBFieldTesla": EXPERIMENTAL_SEED_B_TESLA,
        "FixSeedLocCovariance": True,
        "UseAnisotropicSeedAngles": True,
    }
    fixed_134: dict[str, Any] = {
        "IsolateCandidateSmoothing": True,
        "UseLocalTangent": True,
        "SeedBFieldTesla": EXPERIMENTAL_SEED_B_TESLA,
    }

    specs: list[tuple[str, str, str, bool, dict[str, Any]]] = [
        # G1_U_core
        ("U0_baseline", "G1_U_core", "Official master baseline (unrotated, all improvements OFF)", False, {}),
        ("U1_smoothing", "G1_U_core", "Unrotated + IsolateCandidateSmoothing (fixed U0 cov)", False, {"IsolateCandidateSmoothing": True}),
        ("U3_localtan", "G1_U_core", "Unrotated + UseLocalTangent (fixed U0 cov)", False, {"UseLocalTangent": True}),
        ("U4_seedb", "G1_U_core", f"Unrotated + SeedBFieldTesla={EXPERIMENTAL_SEED_B_TESLA} T (fixed U0 cov) {EXPERIMENTAL_TAG}", False, {"SeedBFieldTesla": EXPERIMENTAL_SEED_B_TESLA}),
        # G2_U_comb
        ("U_134_fixedcov", "G2_U_comb", f"Unrotated + Smooth + LocTan + B={EXPERIMENTAL_SEED_B_TESLA} T (fixed U0 cov) {EXPERIMENTAL_TAG}", False, dict(fixed_134)),
        ("U7_no_localtan", "G2_U_comb", f"U7_all_mr2 leave-one-out UseLocalTangent=False {EXPERIMENTAL_TAG}", False, {**all_mr2, "UseLocalTangent": False}),
        ("U7_all_mr2", "G2_U_comb", f"Unrotated + all MR2 improvements (U1-U6) {EXPERIMENTAL_TAG}", False, dict(all_mr2)),
        # G3_R_core
        ("R0_rot_only", "G3_R_core", "Pure GeometryRotation (MR1 only, isotropic sigma_phi=2.9e-4 rad)", True, {}),
        ("R1_smoothing", "G3_R_core", "Rotated + IsolateCandidateSmoothing (fixed R0 cov)", True, {"IsolateCandidateSmoothing": True}),
        ("R3_localtan", "G3_R_core", "Rotated + UseLocalTangent (fixed R0 cov)", True, {"UseLocalTangent": True}),
        ("R4_seedb", "G3_R_core", f"Rotated + SeedBFieldTesla={EXPERIMENTAL_SEED_B_TESLA} T (fixed R0 cov) {EXPERIMENTAL_TAG}", True, {"SeedBFieldTesla": EXPERIMENTAL_SEED_B_TESLA}),
        # G4_R_comb
        ("R_134_fixedcov", "G4_R_comb", f"Rotated + Smooth + LocTan + B={EXPERIMENTAL_SEED_B_TESLA} T (fixed R0 cov) {EXPERIMENTAL_TAG}", True, dict(fixed_134)),
        ("R7_no_localtan", "G4_R_comb", f"R7_all_stage09 leave-one-out UseLocalTangent=False {EXPERIMENTAL_TAG}", True, {**all_mr2, "UseLocalTangent": False}),
        ("R7_no_smooth", "G4_R_comb", f"R7_all_stage09 leave-one-out IsolateCandidateSmoothing=False {EXPERIMENTAL_TAG}", True, {**all_mr2, "IsolateCandidateSmoothing": False}),
        ("R7_all_stage09", "G4_R_comb", f"Rotated + all Stage-09 improvements (R0+R1-R6) {EXPERIMENTAL_TAG}", True, dict(all_mr2)),
        # G_T4_mat (Task 4 Step 4a ACTS material ablation on 100116 f00)
        ("R7_eloss_off", "G_T4_mat", f"R7_all_stage09 + CkfEnergyLoss=False {EXPERIMENTAL_TAG}", True, {**all_mr2, "CkfEnergyLoss": False, "CkfMultipleScattering": True}),
        ("R7_ms_off", "G_T4_mat", f"R7_all_stage09 + CkfMultipleScattering=False {EXPERIMENTAL_TAG}", True, {**all_mr2, "CkfEnergyLoss": True, "CkfMultipleScattering": False}),
        ("R7_eloss_ms_off", "G_T4_mat", f"R7_all_stage09 + CkfEnergyLoss=False + CkfMultipleScattering=False {EXPERIMENTAL_TAG}", True, {**all_mr2, "CkfEnergyLoss": False, "CkfMultipleScattering": False}),
    ]

    arms: dict[str, dict[str, Any]] = {}
    for arm_id, grp, desc, rot, ov in specs:
        arm = _build_stage11_arm(
            arm_id,
            grp,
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

    if tuple(arms.keys()) != STAGE11_ARM_ORDER:
        raise RuntimeError("STAGE11_ARM_ORDER mismatch with generated arm specs")

    # Validate group frame homogeneity
    for gname, g_arms in STAGE11_ARM_GROUPS.items():
        frames = {arms[aid]["geometry_rotation"] for aid in g_arms}
        if len(frames) != 1:
            raise ValueError(f"Arm group {gname} mixes GeometryRotation frames: {g_arms}")

    return {
        "schema_version": 1,
        "arm_order": list(STAGE11_ARM_ORDER),
        "core15_arm_ids": list(CORE15_ARM_IDS),
        "arm_id_to_int": dict(ARM_ID_TO_INT),
        "arm_groups": {k: list(v) for k, v in STAGE11_ARM_GROUPS.items()},
        "task7_factorial_map": dict(TASK7_FACTORIAL_MAP),
        "shared_run_context": {
            "geometry": geometry,
            "conditions": conditions,
            "alignment_tag": alignment_tag,
            "tracking_mode": tracking_mode,
            "masked_layers": list(masked),
            "abs_pdg_hypothesis": int(abs_pdg_hypothesis),
        },
        "arms": arms,
    }


def get_stage11_arm_config(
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
    mat = generate_stage11_matrix(
        unrotated_material_map=unrotated_material_map,
        rotated_material_map=rotated_material_map,
        abs_pdg_hypothesis=abs_pdg_hypothesis,
        geometry=geometry,
        conditions=conditions,
        alignment_tag=alignment_tag,
        tracking_mode=tracking_mode,
    )
    if arm_id not in mat["arms"]:
        raise KeyError(f"Unknown Stage 11 arm_id {arm_id!r}; valid: {mat['arm_order']}")
    return mat["arms"][arm_id]


def resolve_group_arms(group_or_csv: str) -> list[str]:
    token = group_or_csv.strip()
    if token in STAGE11_ARM_GROUPS:
        return list(STAGE11_ARM_GROUPS[token])
    arms = [x.strip() for x in token.split(",") if x.strip()]
    for aid in arms:
        if aid not in ARM_ID_TO_INT:
            raise KeyError(f"Unknown Stage 11 arm {aid!r}")
    return arms


# Read-only C++ Cling helper for extracting HepMC3 primary & discrete G4 continuation vertices
# from StoreGate TruthEvent in physical FASER coordinates (mm, GeV) during the same Athena pass.
TRUTH_DISC_CLING_CPP = r"""
#include "GeneratorObjects/McEventCollection.h"
#include "AtlasHepMC/GenParticle.h"
#include "AtlasHepMC/GenVertex.h"
#include "HepMC3/Units.h"
#include "GaudiKernel/Bootstrap.h"
#include "StoreGate/StoreGateSvc.h"
#include <cmath>
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <string>

static std::ofstream g_s11_truth_disc_ofs;

void s11TruthDiscOpen(const char* path) {
  g_s11_truth_disc_ofs.open(path, std::ios::out | std::ios::trunc);
  if (!g_s11_truth_disc_ofs.is_open()) {
    throw std::runtime_error(std::string("Failed to open truth_disc output: ") + path);
  }
  g_s11_truth_disc_ofs << "entry\traw_bc\tcan_bc\tpdg\tvx\tvy\tvz\tp\tpx\tpy\tpz\n";
}

void s11TruthDiscDumpEvent(long long entry_idx) {
  StoreGateSvc* store = nullptr;
  if (Gaudi::svcLocator()->service("StoreGateSvc", store).isFailure() || !store) {
    throw std::runtime_error("Stage11TruthDiscObserver: StoreGateSvc unavailable");
  }
  const McEventCollection* events = nullptr;
  if (store->retrieve(events, "TruthEvent").isFailure() || !events) {
    return;
  }
  char buf[256];
  for (const auto* event : *events) {
    if (!event) continue;
    const double ps = (event->momentum_unit() == HepMC3::Units::GEV) ? 1.0 : 1.0e-3;
    const double xs = (event->length_unit() == HepMC3::Units::CM) ? 10.0 : 1.0;
    for (const auto& p : event->particles()) {
      if (!p || !p->production_vertex()) continue;
      const int raw_bc = HepMC::barcode(p);
      if (raw_bc <= 0) continue;
      const int can_bc = raw_bc % 1000000;
      if (can_bc <= 0 || can_bc >= 200000) continue;
      const int apdg = std::abs(p->pdg_id());
      if (apdg != 11 && apdg != 13 && apdg != 15 && apdg != 211 && apdg != 321 && apdg != 2212) continue;
      const auto& mom = p->momentum();
      const auto& pos = p->production_vertex()->position();
      std::snprintf(
          buf, sizeof(buf),
          "%lld\t%d\t%d\t%d\t%.6g\t%.6g\t%.6g\t%.8g\t%.8g\t%.8g\t%.8g\n",
          entry_idx, raw_bc, can_bc, p->pdg_id(),
          pos.x() * xs, pos.y() * xs, pos.z() * xs,
          mom.rho() * ps, mom.px() * ps, mom.py() * ps, mom.pz() * ps);
      g_s11_truth_disc_ofs << buf;
    }
  }
}

void s11TruthDiscClose() {
  if (g_s11_truth_disc_ofs.is_open()) {
    g_s11_truth_disc_ofs.flush();
    g_s11_truth_disc_ofs.close();
  }
}
"""


def run_athena_group(args: argparse.Namespace) -> int:
    """Execute one same-frame Stage 11 arm group in a single read-only mr_integration pass."""
    from configs.matrix_tracking_runner import (
        _configure_isolated_ckf_arm,
        apply_geometry_rotation_flag,
        attach_effective_config_to_root,
        build_arm_output_paths,
        build_effective_config_payload,
        collect_loaded_libs,
        detect_calypso_git_sha,
        emit_effective_config_log,
        resolve_geometry,
        resolve_masked_layers,
        validate_frame_homogeneity,
    )

    t_start = time.monotonic()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    faser_version = resolve_geometry(args.geom)
    masked_layers = resolve_masked_layers(args.tracking_mode, args.masked_layers)
    arm_ids = resolve_group_arms(args.arms)

    arm_configs = [
        get_stage11_arm_config(
            aid,
            unrotated_material_map=args.unrotated_material_map,
            rotated_material_map=args.rotated_material_map,
            abs_pdg_hypothesis=args.abs_pdg,
            geometry=faser_version,
            conditions=args.cond,
            tracking_mode=args.tracking_mode,
        )
        for aid in arm_ids
    ]
    geometry_rotation = validate_frame_homogeneity(arm_configs)
    material_path = arm_configs[0]["material_map"]["path"]

    import ROOT
    import AthenaPython.PyAthena as PyAthena
    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO, VERBOSE
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from TrackerPrepRawDataFormation.TrackerPrepRawDataFormationConfig import (
        FaserSCT_ClusterizationCfg,
    )
    if importlib.util.find_spec("TrackerSegmentFit.GhostBustersConfig"):
        from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg
    else:
        from FaserActsKalmanFilter.GhostBustersConfig import GhostBustersCfg
    from TrackerSegmentFit.TrackerSegmentFitConfig import SegmentFitAlgCfg
    from TrackerSpacePointFormation.TrackerSpacePointFormationConfig import (
        TrackerSpacePointFinderCfg,
    )

    truth_disc_path = args.output_dir / "truth_disc.tsv"

    class Stage11TruthDiscObserver(PyAthena.Alg):
        def __init__(self, name="Stage11TruthDiscObserver", out_path="", skip_events=0):
            super().__init__(name=name)
            self._out_path = str(out_path)
            self._entry = int(skip_events)

        def initialize(self):
            hepmc_inc = (
                "/cvmfs/atlas.cern.ch/repo/sw/software/24.0/sw/lcg/releases/"
                "LCG_104d_ATLAS_7/hepmc3/3.2.7/x86_64-el9-gcc13-opt/include"
            )
            if Path(hepmc_inc).is_dir():
                ROOT.gInterpreter.AddIncludePath(hepmc_inc)
            if not ROOT.gInterpreter.Declare("#define HEPMC3 1\n" + TRUTH_DISC_CLING_CPP):
                return PyAthena.StatusCode.Failure
            ROOT.s11TruthDiscOpen(self._out_path)
            return PyAthena.StatusCode.Success

        def execute(self):
            ROOT.s11TruthDiscDumpEvent(self._entry)
            self._entry += 1
            return PyAthena.StatusCode.Success

        def finalize(self):
            ROOT.s11TruthDiscClose()
            return PyAthena.StatusCode.Success

    Configurable.configurableRun3Behavior = True

    configFlags = initConfigFlags()
    configFlags.Input.isMC = True
    configFlags.IOVDb.DatabaseInstance = "OFLP200"
    configFlags.Input.ProjectName = "mc24"
    configFlags.Exec.SkipEvents = int(args.skip)
    configFlags.GeoModel.FaserVersion = faser_version
    configFlags.IOVDb.GlobalTag = args.cond
    configFlags.Concurrency.NumThreads = 0
    configFlags.Concurrency.NumConcurrentEvents = 1
    configFlags.Output.doWriteESD = False

    apply_geometry_rotation_flag(configFlags, geometry_rotation)
    configFlags.TrackingGeometry.MaterialSource = material_path
    configFlags.Input.Files = [args.input_file]
    configFlags.lock()

    acc = MainServicesCfg(configFlags)
    acc.merge(PoolReadCfg(configFlags))
    acc.merge(FaserGeometryCfg(configFlags))

    # Shared upstream tracker chain (executed ONCE per event across all arms in group)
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

    filestem = Path(args.input_file).stem
    if filestem.endswith("-RDO"):
        filestem = filestem[:-4]

    arm_outputs: dict[str, dict[str, str | None]] = {}
    arm_applied_cov: dict[str, dict[str, Any]] = {}
    for arm_cfg in arm_configs:
        aid = arm_cfg["arm_id"]
        paths = build_arm_output_paths(
            args.output_dir,
            aid,
            write_summary=bool(args.write_summary),
            write_states=bool(args.write_states),
            write_seeds=bool(args.write_seeds),
        )
        arm_outputs[aid] = paths
        _, applied_cov = _configure_isolated_ckf_arm(
            acc,
            configFlags,
            arm_cfg=arm_cfg,
            arm_paths=paths,
            masked_layers=masked_layers,
            backward=False,
            write_measurements=bool(args.write_measurements),
            single_arm_mode=False,
            filestem=filestem,
        )
        arm_applied_cov[aid] = applied_cov

    if args.verbose:
        acc.foreach_component("*").OutputLevel = VERBOSE
    else:
        acc.foreach_component("*").OutputLevel = INFO
        event_loop = CompFactory.AthenaEventLoopMgr()
        event_loop.EventPrintoutInterval = 1000
        acc.addService(event_loop)

    acc.foreach_component("*ClassID*").OutputLevel = INFO
    msg_svc = acc.getService("MessageSvc")
    msg_svc.Format = "% F%40W%S%7W%R%T %0W%M"
    msg_svc.defaultLimit = 20

    # Add PyAthena observer AFTER foreach_component (PyAthena.Alg lacks _descriptors)
    if args.dump_truth_disc:
        acc.addEventAlgo(
            Stage11TruthDiscObserver(
                name="Stage11TruthDiscObserver",
                out_path=str(truth_disc_path),
                skip_events=int(args.skip),
            )
        )

    git_sha = args.calypso_git_sha or detect_calypso_git_sha(args.calypso_source)
    sc = acc.run(maxEvents=int(args.nevents))
    wall_s = time.monotonic() - t_start
    loaded_libs = collect_loaded_libs()

    effective_configs: dict[str, dict[str, Any]] = {}
    for arm_cfg in arm_configs:
        aid = arm_cfg["arm_id"]
        payload = build_effective_config_payload(
            arm_config=arm_cfg,
            geom=faser_version,
            cond=args.cond,
            tracking_mode=args.tracking_mode,
            masked_layers=masked_layers,
            calypso_git_sha=git_sha,
            loaded_libs=loaded_libs,
            extra={
                "runner": "stage11_arm_configs.py",
                "arm_int": ARM_ID_TO_INT[aid],
                "input_file": args.input_file,
                "skip_events": int(args.skip),
                "nevents_requested": int(args.nevents),
                "applied_seed_covariance": arm_applied_cov[aid],
            },
        )
        effective_configs[aid] = payload
        emit_effective_config_log(payload)
        if sc.isSuccess():
            for out_path in arm_outputs[aid].values():
                if out_path and Path(out_path).is_file():
                    attach_effective_config_to_root(out_path, payload)

    manifest = {
        "schema_version": 1,
        "runner": "stage11_arm_configs.py",
        "status": "ok" if sc.isSuccess() else "failed",
        "geometry_rotation": geometry_rotation,
        "geometry": faser_version,
        "conditions": args.cond,
        "tracking_mode": args.tracking_mode,
        "masked_layers": masked_layers,
        "input_file": args.input_file,
        "skip_events": int(args.skip),
        "nevents_requested": int(args.nevents),
        "arm_ids": arm_ids,
        "arm_outputs": arm_outputs,
        "truth_disc_tsv": str(truth_disc_path) if args.dump_truth_disc else None,
        "effective_configs": effective_configs,
        "calypso_git_sha": git_sha,
        "loaded_libs": loaded_libs,
        "athena_version": os.environ.get("AtlasVersion"),
        "hostname": socket.getfqdn(),
        "wall_s": round(wall_s, 3),
        "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    (args.output_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return 0 if sc.isSuccess() else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 11 arm registry & single-pass Athena runner.")
    sub = parser.add_subparsers(dest="cmd")

    p_dump = sub.add_parser("dump", help="Dump Stage 11 arm registry JSON.")
    p_dump.add_argument("--output", type=Path, default=None)
    p_dump.add_argument("--abs-pdg", type=int, default=13)

    p_run = sub.add_parser("run", help="Run one same-frame Stage 11 arm group in Athena.")
    p_run.add_argument("input_file")
    p_run.add_argument("--output-dir", type=Path, required=True)
    p_run.add_argument("--arms", required=True, help="Group name (e.g. G3_R_core) or comma-separated arm IDs")
    p_run.add_argument("--geom", default="TI12MC04")
    p_run.add_argument("--cond", default="OFLCOND-FASER-05")
    p_run.add_argument("--tracking-mode", default="3station_forward", choices=["3station_forward", "4station_ift_forward"])
    p_run.add_argument("--masked-layers", default="")
    p_run.add_argument("--abs-pdg", type=int, default=13)
    p_run.add_argument("--unrotated-material-map", default=DEFAULT_UNROTATED_MATERIAL_MAP)
    p_run.add_argument("--rotated-material-map", default=DEFAULT_ROTATED_MATERIAL_MAP)
    p_run.add_argument("--skip", type=int, default=0)
    p_run.add_argument("-n", "--nevents", type=int, default=-1)
    p_run.add_argument("--write-summary", type=int, choices=[0, 1], default=1)
    p_run.add_argument("--write-states", type=int, choices=[0, 1], default=1)
    p_run.add_argument("--write-seeds", type=int, choices=[0, 1], default=1)
    p_run.add_argument("--write-measurements", type=int, choices=[0, 1], default=1)
    p_run.add_argument("--dump-truth-disc", type=int, choices=[0, 1], default=1)
    p_run.add_argument("--calypso-source", default="")
    p_run.add_argument("--calypso-git-sha", default="")
    p_run.add_argument("-v", "--verbose", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "run":
        return run_athena_group(args)

    mat = generate_stage11_matrix(abs_pdg_hypothesis=getattr(args, "abs_pdg", 13))
    text = json.dumps(mat, indent=2) + "\n"
    out = getattr(args, "output", None)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
