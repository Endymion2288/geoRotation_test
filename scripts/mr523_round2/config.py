#!/usr/bin/env python3
"""Frozen Round-2 dataset manifests, 5-arm specs, Stage 3 A0..A5 ablation ladder,
exact 30 discordant events from Round-1 V1, PRL 2412.03186 selection constants,
and shared Athena log / `/usr/bin/time -v` parsers.

All CLI flags and Athena ConfigFlags are strictly verified against:
  - Candidate FINAL_SHA = 92edaf0df6653501af30bdbe9a5e997237254914
  - Official Master     = dbe925de592f7e74c15f3b323683fa2147974689
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

# ---------------------------------------------------------------------------
# Frozen Commits & Paths
# ---------------------------------------------------------------------------

FINAL_SHA = "92edaf0df6653501af30bdbe9a5e997237254914"
FINAL_SHORT = "92edaf0d"
MASTER_SHA = "dbe925de592f7e74c15f3b323683fa2147974689"
MASTER_SHORT = "dbe925de"

REPO_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test")
SCRIPTS_DIR = REPO_ROOT / "scripts" / "mr523_round2"
ANALYSIS_DIR = REPO_ROOT / "analysis" / "mr523_round2"

DEFAULT_MASTER_SETUP = (
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/"
    "validation_20261221/builds/master_dbe925de_rel/setup.sh"
)
DEFAULT_CAND_SETUP = (
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/"
    "round2_validation_92edaf0d/install/setup.sh"
)
DEFAULT_RESULTS_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/"
    "round2_validation_92edaf0d/condor"
)
DEFAULT_AFS_SUBMIT_ROOT = Path.home() / "condor" / "geoRotation_test" / "mr523_round2"
LCG_107_SETUP = "/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh"

# ACTS native time conversion: Acts::UnitConstants::ns == 299.792458 mm (c * 1 ns)
ACTS_NS_TO_MM = 299.792458

# ---------------------------------------------------------------------------
# Frozen MC24 Input RDO Files (Exact Match to Round-1 V1/V2/V3/V5)
# ---------------------------------------------------------------------------

RDO_100047 = (
    "/eos/experiment/faser/data0/sim/mc24/particle_gun/100047/rdo/s0013/"
    "FaserMC-MC24_PG_mumi_fasernu_5mrad_flukaE-100047-00000-00049-s0013-RDO.root"
)
RDO_100048 = (
    "/eos/experiment/faser/data0/sim/mc24/particle_gun/100048/rdo/s0013/"
    "FaserMC-MC24_PG_mupl_fasernu_5mrad_flukaE-100048-00000-00049-s0013-RDO.root"
)
RDO_100130 = (
    "/eos/experiment/faser/data0/sim/mc24/particle_gun/100130/rdo/s0013/"
    "FaserMC-MC24_PG_kshort_end_fasernu_xin-100130-00000-00009-s0013-RDO.root"
)
RDO_200006 = (
    "/eos/experiment/faser/data0/sim/mc24/genie/200006/rdo/dev/"
    "FaserMC-MC22_Genie_all_6invab-200006-00080-00089-RDO.root"
)
RDO_110051_F00 = (
    "/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/"
    "FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-00000-00009-master_dev-RDO.root"
)

DATASET_RDO_MAP: dict[str, str] = {
    "100047": RDO_100047,
    "100048": RDO_100048,
    "100130": RDO_100130,
    "200006": RDO_200006,
    "110051": RDO_110051_F00,
}

# ---------------------------------------------------------------------------
# Frozen 5-Arm Definitions (Verified Against Real 92edaf0d faser_reco.py)
#
# CRITICAL: `cand_unrot_legacy` runs the EXACT default CLI with ZERO
# `--geometryRotation`, `--trackingPreset`, or `--materialMap` overrides!
# ---------------------------------------------------------------------------

ALL_FIVE_ARMS: tuple[str, ...] = (
    "master",
    "cand_unrot_legacy",
    "cand_rot_legacy",
    "cand_unrot_tuned",
    "cand_rot_tuned",
)

ARM_SPECS: dict[str, dict[str, Any]] = {
    "master": {
        "arm_id": "master",
        "label": "Master dbe925de (default CLI)",
        "short_label": "Master",
        "build_kind": "master",
        "geometry_rotation": False,
        "tracking_preset": "master",
        "reco_extra_args": [],
        "ntup_extra_args": [],
    },
    "cand_unrot_legacy": {
        "arm_id": "cand_unrot_legacy",
        "label": "Cand 92edaf0d Unrot Legacy (exact default CLI)",
        "short_label": "Unrot Legacy (def)",
        "build_kind": "candidate",
        "geometry_rotation": False,
        "tracking_preset": "legacy",
        "reco_extra_args": [],
        "ntup_extra_args": [],
    },
    "cand_rot_legacy": {
        "arm_id": "cand_rot_legacy",
        "label": "Cand 92edaf0d Rot Legacy (--geometryRotation)",
        "short_label": "Rot Legacy",
        "build_kind": "candidate",
        "geometry_rotation": True,
        "tracking_preset": "legacy",
        "reco_extra_args": ["--geometryRotation"],
        "ntup_extra_args": ["--geometryRotation"],
    },
    "cand_unrot_tuned": {
        "arm_id": "cand_unrot_tuned",
        "label": "Cand 92edaf0d Unrot Tuned (--trackingPreset tuned)",
        "short_label": "Unrot Tuned",
        "build_kind": "candidate",
        "geometry_rotation": False,
        "tracking_preset": "tuned",
        "reco_extra_args": ["--trackingPreset", "tuned"],
        "ntup_extra_args": [],
    },
    "cand_rot_tuned": {
        "arm_id": "cand_rot_tuned",
        "label": "Cand 92edaf0d Rot Tuned (--geometryRotation --trackingPreset tuned)",
        "short_label": "Rot Tuned",
        "build_kind": "candidate",
        "geometry_rotation": True,
        "tracking_preset": "tuned",
        "reco_extra_args": ["--geometryRotation", "--trackingPreset", "tuned"],
        "ntup_extra_args": ["--geometryRotation"],
    },
}

# ---------------------------------------------------------------------------
# Stage 3: Single-Factor A0..A5 Ablation Ladder (All Real 92edaf0d Knobs)
# ---------------------------------------------------------------------------

ABLATION_LADDER: tuple[dict[str, Any], ...] = (
    {
        "arm_id": "A0_master",
        "label": "A0: Master dbe925de (exact default CLI)",
        "mode": "faser_reco_cli",
        "build_kind": "master",
        "geometry_rotation": False,
        "reco_extra_args": [],
        "ntup_extra_args": [],
        "ablation_overrides": {},
        "description": "Official master baseline (dbe925de) exact default CLI.",
    },
    {
        "arm_id": "A1_cand_unrot_legacy",
        "label": "A1: Cand 92edaf0d Unrot Legacy (exact default CLI)",
        "mode": "faser_reco_cli",
        "build_kind": "candidate",
        "geometry_rotation": False,
        "reco_extra_args": [],
        "ntup_extra_args": [],
        "ablation_overrides": {},
        "description": "92edaf0d exact default CLI with ZERO overrides (unrotated, legacy preset, SeedCovarianceScale=10).",
    },
    {
        "arm_id": "A2a_refit_cov100",
        "label": "A2a: A1 + KalmanFitterTool1.SeedCovarianceScale=100",
        "mode": "athena_ablation",
        "build_kind": "candidate",
        "geometry_rotation": False,
        "reco_extra_args": [],
        "ntup_extra_args": [],
        "ablation_overrides": {
            "tracking_preset": "legacy",
            "refit_cov_scale": 100.0,
        },
        "description": "Single-factor sensitivity test: inflate KalmanFitterTool1.SeedCovarianceScale from 10 to 100 on A1.",
    },
    {
        "arm_id": "A2b_isolate_smoothing",
        "label": "A2b: A1 + FaserActs.IsolateCandidateSmoothing=True",
        "mode": "athena_ablation",
        "build_kind": "candidate",
        "geometry_rotation": False,
        "reco_extra_args": [],
        "ntup_extra_args": [],
        "ablation_overrides": {
            "tracking_preset": "legacy",
            "isolate_candidate_smoothing": True,
        },
        "description": "Single-factor toggle: enable CKF2.IsolateCandidateSmoothing=True alone on A1.",
    },
    {
        "arm_id": "A2c_fix_seed_loc_cov",
        "label": "A2c: A1 + FaserActs.FixSeedLocCovariance=True",
        "mode": "athena_ablation",
        "build_kind": "candidate",
        "geometry_rotation": False,
        "reco_extra_args": [],
        "ntup_extra_args": [],
        "ablation_overrides": {
            "tracking_preset": "legacy",
            "fix_seed_loc_covariance": True,
        },
        "description": "Single-factor toggle: enable FixSeedLocCovariance=True (fine loc0 / coarse loc1) alone on A1.",
    },
    {
        "arm_id": "A2d_seed_kinematics",
        "label": "A2d: A1 + CircleFit Seed Kinematics (B=0.473662T, Tangent, FixNaN)",
        "mode": "athena_ablation",
        "build_kind": "candidate",
        "geometry_rotation": False,
        "reco_extra_args": [],
        "ntup_extra_args": [],
        "ablation_overrides": {
            "tracking_preset": "legacy",
            "seed_b_field_tesla": 0.473662,
            "use_local_tangent": True,
            "fix_get_y_nan": True,
        },
        "description": "Single-factor toggle: enable CircleFitTrackSeedTool kinematic tuning alone on A1.",
    },
    {
        "arm_id": "A3_cand_unrot_tuned",
        "label": "A3: Cand 92edaf0d Unrot Tuned (--trackingPreset tuned)",
        "mode": "faser_reco_cli",
        "build_kind": "candidate",
        "geometry_rotation": False,
        "reco_extra_args": ["--trackingPreset", "tuned"],
        "ntup_extra_args": [],
        "ablation_overrides": {},
        "description": "Unrotated frame with all tuned preset flags enabled.",
    },
    {
        "arm_id": "A4_cand_rot_legacy",
        "label": "A4: Cand 92edaf0d Rot Legacy (--geometryRotation)",
        "mode": "faser_reco_cli",
        "build_kind": "candidate",
        "geometry_rotation": True,
        "reco_extra_args": ["--geometryRotation"],
        "ntup_extra_args": ["--geometryRotation"],
        "ablation_overrides": {},
        "description": "Pure coordinate-frame rotation on top of A1 (legacy priors preserved).",
    },
    {
        "arm_id": "A5_cand_rot_tuned",
        "label": "A5: Cand 92edaf0d Rot Tuned (--geometryRotation --trackingPreset tuned)",
        "mode": "faser_reco_cli",
        "build_kind": "candidate",
        "geometry_rotation": True,
        "reco_extra_args": ["--geometryRotation", "--trackingPreset", "tuned"],
        "ntup_extra_args": ["--geometryRotation"],
        "ablation_overrides": {},
        "description": "Full rotated + tuned target configuration.",
    },
)

ABLATION_ARM_MAP: dict[str, dict[str, Any]] = {a["arm_id"]: a for a in ABLATION_LADDER}

# Exact 30 discordant forward >= 1 TeV events (24 LOST + 6 GAINED in Round-1
# cand_unrot_legacy vs master_dbe925de), frozen verbatim from Round-1 V1 NPZs.
DISCORDANT_30_EVENTS: tuple[dict[str, Any], ...] = (
    {"tag": "L01", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 330, "event_id": 330, "r1_p_gen_gev": 1094.1, "r1_master_chi2": 1.62, "r1_cand_chi2": 36.12},
    {"tag": "L02", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 331, "event_id": 331, "r1_p_gen_gev": 1761.2, "r1_master_chi2": 5.82, "r1_cand_chi2": 40.99},
    {"tag": "L03", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 428, "event_id": 428, "r1_p_gen_gev": 1155.7, "r1_master_chi2": 2.45, "r1_cand_chi2": 39.94},
    {"tag": "L04", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 768, "event_id": 768, "r1_p_gen_gev": 1081.7, "r1_master_chi2": 4.44, "r1_cand_chi2": 35.68},
    {"tag": "L05", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 892, "event_id": 892, "r1_p_gen_gev": 1018.7, "r1_master_chi2": 4.13, "r1_cand_chi2": 31.89},
    {"tag": "L06", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 893, "event_id": 893, "r1_p_gen_gev": 2173.0, "r1_master_chi2": 5.60, "r1_cand_chi2": 26.86},
    {"tag": "L07", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 1041, "event_id": 1041, "r1_p_gen_gev": 1299.0, "r1_master_chi2": 1.70, "r1_cand_chi2": 41.52},
    {"tag": "L08", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 1131, "event_id": 1131, "r1_p_gen_gev": 1633.8, "r1_master_chi2": 1.79, "r1_cand_chi2": 53.00},
    {"tag": "L09", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 1333, "event_id": 1333, "r1_p_gen_gev": 1697.1, "r1_master_chi2": 11.81, "r1_cand_chi2": 367.98},
    {"tag": "L10", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 1376, "event_id": 1376, "r1_p_gen_gev": 1607.0, "r1_master_chi2": 1.56, "r1_cand_chi2": 28.63},
    {"tag": "L11", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 1440, "event_id": 1440, "r1_p_gen_gev": 1763.1, "r1_master_chi2": 8.26, "r1_cand_chi2": 53.75},
    {"tag": "L12", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 2043, "event_id": 2043, "r1_p_gen_gev": 1117.9, "r1_master_chi2": 10.68, "r1_cand_chi2": 25.76},
    {"tag": "L13", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 2079, "event_id": 2079, "r1_p_gen_gev": 1899.6, "r1_master_chi2": 3.46, "r1_cand_chi2": 65.24},
    {"tag": "L14", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 2137, "event_id": 2137, "r1_p_gen_gev": 1911.9, "r1_master_chi2": 21.91, "r1_cand_chi2": 87.08},
    {"tag": "L15", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 2151, "event_id": 2151, "r1_p_gen_gev": 1523.5, "r1_master_chi2": 3.65, "r1_cand_chi2": 75.78},
    {"tag": "L16", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 2348, "event_id": 2348, "r1_p_gen_gev": 1878.4, "r1_master_chi2": 3.95, "r1_cand_chi2": 46.68},
    {"tag": "L17", "r1_kind": "lost", "dataset_id": 100047, "source_entry": 2428, "event_id": 2428, "r1_p_gen_gev": 2780.2, "r1_master_chi2": 4.73, "r1_cand_chi2": 39.15},
    {"tag": "L18", "r1_kind": "lost", "dataset_id": 100048, "source_entry": 278, "event_id": 278, "r1_p_gen_gev": 2232.9, "r1_master_chi2": 3.95, "r1_cand_chi2": 37.90},
    {"tag": "L19", "r1_kind": "lost", "dataset_id": 100048, "source_entry": 372, "event_id": 372, "r1_p_gen_gev": 1995.8, "r1_master_chi2": 2.15, "r1_cand_chi2": 56.20},
    {"tag": "L20", "r1_kind": "lost", "dataset_id": 100048, "source_entry": 768, "event_id": 768, "r1_p_gen_gev": 1285.6, "r1_master_chi2": 1.85, "r1_cand_chi2": 2.60},
    {"tag": "L21", "r1_kind": "lost", "dataset_id": 100048, "source_entry": 1474, "event_id": 1474, "r1_p_gen_gev": 1216.7, "r1_master_chi2": 15.51, "r1_cand_chi2": None},
    {"tag": "L22", "r1_kind": "lost", "dataset_id": 100048, "source_entry": 1803, "event_id": 1803, "r1_p_gen_gev": 1498.2, "r1_master_chi2": 14.56, "r1_cand_chi2": 108.36},
    {"tag": "L23", "r1_kind": "lost", "dataset_id": 100048, "source_entry": 2075, "event_id": 2075, "r1_p_gen_gev": 1915.7, "r1_master_chi2": 13.99, "r1_cand_chi2": 59.30},
    {"tag": "L24", "r1_kind": "lost", "dataset_id": 100048, "source_entry": 2187, "event_id": 2187, "r1_p_gen_gev": 1763.9, "r1_master_chi2": 7.76, "r1_cand_chi2": 120.75},
    {"tag": "G01", "r1_kind": "gained", "dataset_id": 100047, "source_entry": 883, "event_id": 883, "r1_p_gen_gev": 1834.4, "r1_master_chi2": 1.24, "r1_cand_chi2": 1.97},
    {"tag": "G02", "r1_kind": "gained", "dataset_id": 100048, "source_entry": 602, "event_id": 602, "r1_p_gen_gev": 2332.1, "r1_master_chi2": None, "r1_cand_chi2": 0.95},
    {"tag": "G03", "r1_kind": "gained", "dataset_id": 100048, "source_entry": 1049, "event_id": 1049, "r1_p_gen_gev": 2454.5, "r1_master_chi2": 2.20, "r1_cand_chi2": 8.60},
    {"tag": "G04", "r1_kind": "gained", "dataset_id": 100048, "source_entry": 1169, "event_id": 1169, "r1_p_gen_gev": 2286.1, "r1_master_chi2": 0.99, "r1_cand_chi2": 1.21},
    {"tag": "G05", "r1_kind": "gained", "dataset_id": 100048, "source_entry": 2135, "event_id": 2135, "r1_p_gen_gev": 2129.0, "r1_master_chi2": None, "r1_cand_chi2": 0.66},
    {"tag": "G06", "r1_kind": "gained", "dataset_id": 100048, "source_entry": 2302, "event_id": 2302, "r1_p_gen_gev": 1574.5, "r1_master_chi2": 1.68, "r1_cand_chi2": 2.57},
)

# ---------------------------------------------------------------------------
# Stage 4 Datasets (Exact 250-evt shard granularity, identical event ranges to Round-1)
# ---------------------------------------------------------------------------

# V1 (3-station): 5,000 events = 20 shards x 250 evts (10 shards of 100047 + 10 shards of 100048)
V1_DATASETS: tuple[dict[str, Any], ...] = (
    {
        "dataset_id": "100047",
        "species": "mu-",
        "expected_pdg": 13,
        "expected_q": -1,
        "input_file": RDO_100047,
        "total_events": 2500,
        "shard_size": 250,
    },
    {
        "dataset_id": "100048",
        "species": "mu+",
        "expected_pdg": -13,
        "expected_q": 1,
        "input_file": RDO_100048,
        "total_events": 2500,
        "shard_size": 250,
    },
)

# V2 (4-station + 3-station): 2,000 events = 8 shards x 250 evts (4 of 100047 + 4 of 100048)
V2_DATASETS: tuple[dict[str, Any], ...] = (
    {
        "dataset_id": "100047",
        "species": "mu-",
        "expected_pdg": 13,
        "expected_q": -1,
        "input_file": RDO_100047,
        "total_events": 1000,
        "shard_size": 250,
    },
    {
        "dataset_id": "100048",
        "species": "mu+",
        "expected_pdg": -13,
        "expected_q": 1,
        "input_file": RDO_100048,
        "total_events": 1000,
        "shard_size": 250,
    },
)

# ---------------------------------------------------------------------------
# Stage 5 Datasets (5A MT Determinism, 5B V3 Cross-Frame + Indexing, 5C V5 Writers)
# ---------------------------------------------------------------------------

STAGE5_MT_ARMS: tuple[str, ...] = ("cand_unrot_legacy", "cand_rot_tuned")
STAGE5_MT_NEVENTS = 200
STAGE5_MT_COLLECTIONS: tuple[str, ...] = (
    "CKFTrackCollection",
    "CKFTrackCollectionBackward",
    "CKFTrackCollectionWithoutIFT",
    "CKFTrackCollectionBackwardWithoutIFT",
)

V3_PRODUCERS: tuple[str, ...] = ("master", "cand_unrot_legacy", "cand_rot_tuned")
V3_DATASETS: tuple[dict[str, Any], ...] = (
    {"dataset_id": "100047", "species": "mu-", "input_file": RDO_100047, "skip": 0, "nevents": 250},
    {"dataset_id": "100048", "species": "mu+", "input_file": RDO_100048, "skip": 0, "nevents": 250},
    {"dataset_id": "110051", "species": "Aprime_ee_poca", "input_file": RDO_110051_F00, "skip": 0, "nevents": 100},
)

V5_ARMS: tuple[str, ...] = ("cand_unrot_legacy", "cand_rot_tuned")
V5_DATASETS: tuple[dict[str, Any], ...] = (
    {"dataset_id": "100047", "species": "mu-", "input_file": RDO_100047, "skip": 0, "nevents": 50},
    {"dataset_id": "100048", "species": "mu+", "input_file": RDO_100048, "skip": 0, "nevents": 50},
    {"dataset_id": "100130", "species": "Ks_pipi", "input_file": RDO_100130, "skip": 0, "nevents": 50},
    {"dataset_id": "200006", "species": "genie_hadrons", "input_file": RDO_200006, "skip": 0, "nevents": 50},
)

# ---------------------------------------------------------------------------
# Frozen PRL 2412.03186 Selection Constants & Extrapolation Targets
# ---------------------------------------------------------------------------

MASK_ST1 = 0x03F000
MASK_ST2 = 0x000FC0
MASK_ST3 = 0x00003F
MIN_PURITY = 0.70
MAX_ALIGN_DP_MEV = 1.0e-3
SENTINEL_LIMIT = 1.0e5

PRL_MAX_CHI2_NDOF = 25.0
PRL_MIN_NLAYERS = 7
PRL_MIN_NMEAS_3ST = 14
PRL_MIN_NMEAS_4ST = 18
PRL_MAX_RMAX_MM = 95.0
PRL_MAX_RVETONU_MM = 120.0
PRL_MAX_PT_OVER_PZ = 0.025

EXTRAP_TARGETS: tuple[str, ...] = (
    "VetoNu",
    "VetoStation1",
    "VetoStation2",
    "Trig",
    "Preshower1",
    "Preshower2",
    "Calo",
)

V1_SLICES: tuple[tuple[str, float, float], ...] = (
    ("all_momenta", 0.0, float("inf")),
    ("ge_1TeV", 1000.0, float("inf")),
    ("100_300", 100.0, 300.0),
    ("300_1000", 300.0, 1000.0),
    ("1000_5000", 1000.0, 5000.0),
)

CUT_FAIL_CODES: tuple[str, ...] = (
    "pass",
    "long_tracks_ne_1",
    "no_tracks",
    "chi2_ndof",
    "nLayers",
    "nMeas",
    "r_atMaxRadius",
    "r_atVetoNu",
    "pT_over_pz",
    "station_hits",
    "barcode_match",
    "purity",
    "invalid_charge",
)
CUT_FAIL_TO_INT: dict[str, int] = {name: i for i, name in enumerate(CUT_FAIL_CODES)}

BIT_CHI2_NDOF = 1 << 0
BIT_NLAYERS = 1 << 1
BIT_NMEAS = 1 << 2
BIT_RMAX = 1 << 3
BIT_RVETONU = 1 << 4
BIT_PT_OVER_PZ = 1 << 5
BIT_STATION_HITS = 1 << 6
BIT_BARCODE = 1 << 7
BIT_PURITY = 1 << 8
BIT_CHARGE = 1 << 9

# ---------------------------------------------------------------------------
# Shared Log & Timing Parsers
# ---------------------------------------------------------------------------

_RE_CKF_LINE = re.compile(
    r"^\s*(?P<alg>CKF\S*)\s+(?P<lvl>INFO|WARNING|ERROR|DEBUG|FATAL)\s+(?P<msg>.*)$"
)
_RE_COUNT_EVENTS = re.compile(r"^(\d+)\s+events processed\.$")
_RE_COUNT_SEEDS = re.compile(r"^(\d+)\s+seeds\.$")
_RE_COUNT_FITTED = re.compile(r"^(\d+)\s+fitted tracks\.$")
_RE_COUNT_SELECTED_NEW = re.compile(r"^(\d+)\s+selected tracks\.$")
_RE_COUNT_SELECTED_OLD = re.compile(r"^(\d+)\s+selected and re-fitted tracks\.$")
_RE_COUNT_ATTEMPTED = re.compile(r"^(\d+)\s+refit attempted\.$")
_RE_COUNT_SUCCEEDED = re.compile(r"^(\d+)\s+refit succeeded\.$")
_RE_COUNT_SKIPPED = re.compile(r"^(\d+)\s+refit skipped")
_RE_COUNT_FALLBACK = re.compile(r"^(\d+)\s+refit failed")
_RE_REFIT_WARN = re.compile(
    r"(Re-fit failed|falling back to CKF track|Refit failed|fit failed)",
    re.IGNORECASE,
)


def parse_reco_log(log_path: Path) -> dict[str, Any]:
    """Parse Athena reconstruction log for split CKF2 refit counters, overlap errors,
    effective config JSON count, and FATAL markers."""
    ckf_stats: dict[str, dict[str, Any]] = {}
    n_overlap_errors = 0
    n_layer_array_errors = 0
    n_fatal = 0
    n_effective_cfg = 0
    effective_cfgs: list[dict[str, Any]] = []
    geom_rot_lines: list[str] = []

    if not log_path.is_file():
        return {
            "exists": False,
            "ckf_counters": {},
            "n_overlap_errors": 0,
            "n_layer_array_errors": 0,
            "n_fatal": 0,
            "n_effective_cfg_logs": 0,
            "effective_configs": [],
            "geom_rot_lines": [],
        }

    def _slot(alg: str) -> dict[str, Any]:
        if alg not in ckf_stats:
            ckf_stats[alg] = {
                "backward_propagation": None,
                "events": 0,
                "seeds": 0,
                "fitted": 0,
                "selected": 0,
                "refit_attempted": None,
                "refit_succeeded": None,
                "refit_skipped": None,
                "refit_fallback": None,
                "refit_warning_lines": 0,
                "legacy_combined_counter": False,
            }
        return ckf_stats[alg]

    text = log_path.read_text(encoding="utf-8", errors="replace")
    for line in text.splitlines():
        if "Layers are overlapping at:" in line:
            n_overlap_errors += 1
        if "LayerArrayCreator" in line and "ERROR" in line:
            n_layer_array_errors += 1
        if re.search(r"(^|\s)FATAL(\s|$)", line):
            n_fatal += 1
        if "GeometryRotation is:" in line:
            geom_rot_lines.append(line.strip())
        if "FASER_EFFECTIVE_CONFIG_JSON=" in line or "FASER_EFFECTIVE_CONFIG_JSON:" in line:
            n_effective_cfg += 1
            for sep in ("FASER_EFFECTIVE_CONFIG_JSON=", "FASER_EFFECTIVE_CONFIG_JSON:"):
                idx = line.find(sep)
                if idx >= 0:
                    raw_json = line[idx + len(sep) :].strip()
                    try:
                        effective_cfgs.append(json.loads(raw_json))
                    except Exception:
                        pass
                    break

        m = _RE_CKF_LINE.match(line)
        if not m:
            continue
        alg = m.group("alg")
        lvl = m.group("lvl")
        msg = m.group("msg").strip()

        if lvl == "WARNING" and _RE_REFIT_WARN.search(msg):
            _slot(alg)["refit_warning_lines"] += 1
            continue
        if lvl != "INFO":
            continue

        if msg.startswith("BackwardPropagation:"):
            val_s = msg.split(":", 1)[1].strip().lower()
            _slot(alg)["backward_propagation"] = val_s in ("1", "true")
            continue

        for rx, key in (
            (_RE_COUNT_EVENTS, "events"),
            (_RE_COUNT_SEEDS, "seeds"),
            (_RE_COUNT_FITTED, "fitted"),
            (_RE_COUNT_SELECTED_NEW, "selected"),
            (_RE_COUNT_ATTEMPTED, "refit_attempted"),
            (_RE_COUNT_SUCCEEDED, "refit_succeeded"),
            (_RE_COUNT_SKIPPED, "refit_skipped"),
            (_RE_COUNT_FALLBACK, "refit_fallback"),
        ):
            mm = rx.match(msg)
            if mm:
                _slot(alg)[key] = int(mm.group(1))
                break
        else:
            mm_old = _RE_COUNT_SELECTED_OLD.match(msg)
            if mm_old:
                s = _slot(alg)
                s["selected"] = int(mm_old.group(1))
                s["legacy_combined_counter"] = True

    return {
        "exists": True,
        "ckf_counters": ckf_stats,
        "n_overlap_errors": n_overlap_errors,
        "n_layer_array_errors": n_layer_array_errors,
        "n_fatal": n_fatal,
        "n_effective_cfg_logs": n_effective_cfg,
        "effective_configs": effective_cfgs,
        "geom_rot_lines": geom_rot_lines,
    }


def parse_time_v(time_path: Path) -> dict[str, Any]:
    """Parse `/usr/bin/time -v` output for wall, user/sys CPU, and Max RSS."""
    out: dict[str, Any] = {
        "wall_s": None,
        "user_s": None,
        "sys_s": None,
        "cpu_s": None,
        "max_rss_kb": None,
        "exit_status": None,
    }
    if not time_path.is_file():
        return out
    text = time_path.read_text(encoding="utf-8", errors="replace")
    m_u = re.search(r"User time \(seconds\):\s*([0-9.]+)", text)
    if m_u:
        out["user_s"] = float(m_u.group(1))
    m_s = re.search(r"System time \(seconds\):\s*([0-9.]+)", text)
    if m_s:
        out["sys_s"] = float(m_s.group(1))
    if out["user_s"] is not None and out["sys_s"] is not None:
        out["cpu_s"] = round(out["user_s"] + out["sys_s"], 4)
    m_r = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", text)
    if m_r:
        out["max_rss_kb"] = int(m_r.group(1))
    m_e = re.search(r"Exit status:\s*(\d+)", text)
    if m_e:
        out["exit_status"] = int(m_e.group(1))
    m_w = re.search(r"Elapsed \(wall clock\) time \(h:mm:ss or m:ss\):\s*([0-9:.]+)", text)
    if m_w:
        parts = m_w.group(1).split(":")
        try:
            if len(parts) == 2:
                out["wall_s"] = float(parts[0]) * 60.0 + float(parts[1])
            elif len(parts) == 3:
                out["wall_s"] = float(parts[0]) * 3600.0 + float(parts[1]) * 60.0 + float(parts[2])
        except ValueError:
            pass
    return out


def atomic_write_json(path: Path, payload: Any) -> None:
    """Write JSON atomically via a temporary sibling file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
