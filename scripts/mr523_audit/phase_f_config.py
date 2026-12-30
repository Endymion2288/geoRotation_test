#!/usr/bin/env python3
"""Frozen Phase F / Phase F-v2 arm definitions, verified EOS datasets (P1-P5),
Part 1 single-factor B1 ablation configs (F2..F6), and fail-closed log/timing parsers
for the Calypso MR !523 audit validation suite.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
from typing import Any

AUDIT_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit")
VAL_CODE_DIR = AUDIT_ROOT / "validation"
VAL_RUNS_ROOT = AUDIT_ROOT / "validation_runs"
BUILDS_ROOT = AUDIT_ROOT / "builds"
AFS_SUBMIT_ROOT = Path.home() / "condor" / "geoRotation_test" / "mr523_audit"

PREBUILT_92EDAF0D_SETUP = (
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/"
    "round2_validation_92edaf0d/install/setup.sh"
)
LCG_107_SETUP = "/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh"
CVMFS_MATERIAL_MAP = (
    "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
)

VALID_GROUPS: tuple[str, ...] = ("P1", "P2", "P3", "P4", "P5")

# ---------------------------------------------------------------------------
# Phase F-v2 Part 2 Arms + Legacy Phase F-v1 Arms
# ---------------------------------------------------------------------------

PHASE_F_V1_ARMS: tuple[str, ...] = ("B0", "B1", "B2", "B3", "B4", "B5", "B6", "B7", "A1")
PHASE_F_V2_ARMS: tuple[str, ...] = (
    "B0",
    "B0_prereq",
    "B1",
    "B4",
    "B5",
    "B6",
    "B7",
    "B8",
)

# Phase F-v2 Part 1: 16 single-factor MR B1 ablation arms (11 OFF LOI/LOO + 5 ON)
# running from 1 overlay build (`b1_ablation`) via runtime Gaudi::Property switches.
ABLATION_BUILD_SETUP = str(BUILDS_ROOT / "b1_ablation" / "install" / "setup.sh")

_ABLATION_MATRIX: tuple[tuple[str, bool, bool, bool, int, bool, str], ...] = (
    # (arm_id, rotated, F2_full_mat, F3_swap_covLoc, F4_transport_mode, F6_innov_chi2, color)
    ("OFF_Base",    False, False, False, 0, False, "#1f77b4"),
    ("OFF_onlyF2",  False, True,  False, 0, False, "#aec7e8"),
    ("OFF_onlyF3",  False, False, True,  0, False, "#ff7f0e"),
    ("OFF_onlyF4a", False, False, False, 1, False, "#ffbb78"),
    ("OFF_onlyF4b", False, False, False, 2, False, "#2ca02c"),
    ("OFF_onlyF6",  False, False, False, 0, True,  "#98df8a"),
    ("OFF_noF2",    False, False, True,  2, True,  "#d62728"),
    ("OFF_noF3",    False, True,  False, 2, True,  "#ff9896"),
    ("OFF_noF4",    False, True,  True,  0, True,  "#9467bd"),
    ("OFF_noF6",    False, True,  True,  2, False, "#c5b0d5"),
    ("OFF_FullB1",  False, True,  True,  2, True,  "#8c564b"),
    ("ON_Base",     True,  False, False, 0, False, "#e377c2"),
    ("ON_onlyF2",   True,  True,  False, 0, False, "#f7b6d2"),
    ("ON_onlyF3",   True,  False, True,  0, False, "#7f7f7f"),
    ("ON_noF3",     True,  True,  False, 2, True,  "#bcbd22"),
    ("ON_FullB1",   True,  True,  True,  2, True,  "#17becf"),
)

PHASE_F_V2_PART1_ARMS: tuple[str, ...] = tuple(row[0] for row in _ABLATION_MATRIX)

ARM_SPECS: dict[str, dict[str, Any]] = {
    "B0": {
        "arm_id": "B0",
        "label": "B0: official/master (43dc6000) OFF",
        "short_label": "B0 Master OFF",
        "git_ref": "43dc6000",
        "expected_git_sha": "43dc6000bddc02c05a5526e468edddfbd5855d93",
        "setup_sh": str(BUILDS_ROOT / "b0_master_43dc6000" / "install" / "setup.sh"),
        "rotated": False,
        "flag_style": "none",
        "reco_extra": [],
        "ntup_extra": [],
        "b1_compat_ntup": False,
        "expect_merge_native": False,
        "overlay_rot_arg": "none",
        "color": "#1f77b4",
    },
    "B0_prereq": {
        "arm_id": "B0_prereq",
        "label": "B0_prereq: MR B0 (review/prereq-cli-safety) OFF [Zero-Drift Gate]",
        "short_label": "B0_prereq MR-B0 OFF",
        "git_ref": "review/prereq-cli-safety",
        "expected_git_sha": "5420395eda416a479b501732b580c88f1b5e9292",
        "setup_sh": str(BUILDS_ROOT / "mrb0_prereq" / "install" / "setup.sh"),
        "rotated": False,
        "flag_style": "none",
        "reco_extra": [],
        "ntup_extra": [],
        "b1_compat_ntup": False,
        "expect_merge_native": True,
        "overlay_rot_arg": "none",
        "color": "#393b79",
    },
    "B1": {
        "arm_id": "B1",
        "label": "B1: Draft !529 (da076044) ON",
        "short_label": "B1 !529 ON",
        "git_ref": "da076044",
        "expected_git_sha": "da076044",
        "setup_sh": str(BUILDS_ROOT / "b1_mr529_da076044" / "install" / "setup.sh"),
        "rotated": True,
        "flag_style": "rotateACTS",
        "reco_extra": ["--rotateACTS"],
        "ntup_extra": [],
        "b1_compat_ntup": True,
        "expect_merge_native": False,
        "overlay_rot_arg": "acts_flag_true",
        "color": "#d62728",
    },
    "B2": {
        "arm_id": "B2",
        "label": "B2: Original !523 (92edaf0d) OFF [Legacy Ref]",
        "short_label": "B2 !523 OFF",
        "git_ref": "92edaf0d",
        "expected_git_sha": None,
        "setup_sh": PREBUILT_92EDAF0D_SETUP,
        "rotated": False,
        "flag_style": "geometryRotation",
        "reco_extra": ["--no-geometryRotation"],
        "ntup_extra": ["--no-geometryRotation"],
        "b1_compat_ntup": False,
        "expect_merge_native": False,
        "overlay_rot_arg": "legacy_flag_false",
        "color": "#7f7f7f",
    },
    "B3": {
        "arm_id": "B3",
        "label": "B3: Original !523 (92edaf0d) ON tuned [Legacy Ref]",
        "short_label": "B3 !523 ON tuned",
        "git_ref": "92edaf0d",
        "expected_git_sha": None,
        "setup_sh": PREBUILT_92EDAF0D_SETUP,
        "rotated": True,
        "flag_style": "geometryRotation",
        "reco_extra": ["--geometryRotation", "--trackingPreset", "tuned"],
        "ntup_extra": ["--geometryRotation"],
        "b1_compat_ntup": False,
        "expect_merge_native": False,
        "overlay_rot_arg": "legacy_flag_true_tuned",
        "color": "#9467bd",
    },
    "B4": {
        "arm_id": "B4",
        "label": "B4: Final MR B0+A (BASE_A) OFF [Zero-Drift Gate]",
        "short_label": "B4 MR-A OFF",
        "git_ref": "integration/base-a",
        "expected_git_sha": "0f6000ac9d7decde29997e96379c8ebba39de212",
        "setup_sh": str(BUILDS_ROOT / "base_a" / "install" / "setup.sh"),
        "rotated": False,
        "flag_style": "rotateACTS",
        "reco_extra": [],
        "ntup_extra": [],
        "b1_compat_ntup": False,
        "expect_merge_native": True,
        "overlay_rot_arg": "acts_flag_false",
        "color": "#17becf",
    },
    "B5": {
        "arm_id": "B5",
        "label": "B5: Final MR B0+A (BASE_A) ON [Zero-Tuning]",
        "short_label": "B5 MR-A ON",
        "git_ref": "integration/base-a",
        "expected_git_sha": "0f6000ac9d7decde29997e96379c8ebba39de212",
        "setup_sh": str(BUILDS_ROOT / "base_a" / "install" / "setup.sh"),
        "rotated": True,
        "flag_style": "rotateACTS",
        "reco_extra": ["--rotateACTS"],
        "ntup_extra": ["--rotateACTS"],
        "b1_compat_ntup": False,
        "expect_merge_native": True,
        "overlay_rot_arg": "acts_flag_true",
        "color": "#ff7f0e",
    },
    "B6": {
        "arm_id": "B6",
        "label": "B6: Final MR A+B OFF",
        "short_label": "B6 MR-A+B OFF",
        "git_ref": "validation/mra-plus-mrb",
        "expected_git_sha": "d7e13ccae6e0cef3eb55f1f1e95a97f146fbe3af",
        "setup_sh": str(BUILDS_ROOT / "mra_plus_mrb_v2" / "install" / "setup.sh"),
        "rotated": False,
        "flag_style": "rotateACTS",
        "reco_extra": [],
        "ntup_extra": [],
        "b1_compat_ntup": False,
        "expect_merge_native": True,
        "overlay_rot_arg": "acts_flag_false",
        "color": "#8c564b",
    },
    "B7": {
        "arm_id": "B7",
        "label": "B7: Final MR A+B ON [Target]",
        "short_label": "B7 MR-A+B ON",
        "git_ref": "validation/mra-plus-mrb",
        "expected_git_sha": "d7e13ccae6e0cef3eb55f1f1e95a97f146fbe3af",
        "setup_sh": str(BUILDS_ROOT / "mra_plus_mrb_v2" / "install" / "setup.sh"),
        "rotated": True,
        "flag_style": "rotateACTS",
        "reco_extra": ["--rotateACTS"],
        "ntup_extra": ["--rotateACTS"],
        "b1_compat_ntup": False,
        "expect_merge_native": True,
        "overlay_rot_arg": "acts_flag_true",
        "color": "#2ca02c",
    },
    "B8": {
        "arm_id": "B8",
        "label": "B8: Actual MR D (D1+D2 Optional Features) ON",
        "short_label": "B8 MR-D ON",
        "git_ref": "review/optional-features",
        "expected_git_sha": "74a3e0300c9f463c00809af5cfb705f16e9e7780",
        "setup_sh": str(BUILDS_ROOT / "mrd_v2" / "install" / "setup.sh"),
        "rotated": True,
        "flag_style": "rotateACTS",
        "reco_extra": ["--rotateACTS"],
        "ntup_extra": ["--rotateACTS"],
        "b1_compat_ntup": False,
        "expect_merge_native": True,
        "overlay_rot_arg": "acts_flag_true_mrd",
        "mrd_enabled": True,
        "color": "#bcbd22",
    },
    "A1": {
        "arm_id": "A1",
        "label": "A1: Legacy Ablation MR B1 (fitter+covLoc) OFF on 43dc6000",
        "short_label": "A1 MR-B1 OFF",
        "git_ref": "review/tracking-bugfix-fitter",
        "expected_git_sha": None,
        "setup_sh": str(BUILDS_ROOT / "mrb_fitter" / "install" / "setup.sh"),
        "rotated": False,
        "flag_style": "none",
        "reco_extra": [],
        "ntup_extra": [],
        "b1_compat_ntup": False,
        "expect_merge_native": False,
        "overlay_rot_arg": "none",
        "color": "#e377c2",
    },
}

# Register all 16 Part 1 single-factor B1 ablation arms into ARM_SPECS
for _arm_id, _rot, _f2, _f3, _f4, _f6, _col in _ABLATION_MATRIX:
    _switches = {
        "F2_FullMatrixInflation": _f2,
        "F3_SwapSeedCovLoc01": _f3,
        "F4_RefitTransportMode": _f4,
        "F5_IFTStationZeroId": True,
        "F6_PreUpdateOutlierChi2": _f6,
    }
    ARM_SPECS[_arm_id] = {
        "arm_id": _arm_id,
        "label": f"{_arm_id}: B1 Ablation ({'ON' if _rot else 'OFF'}, F2={int(_f2)}, F3={int(_f3)}, F4={_f4}, F6={int(_f6)})",
        "short_label": _arm_id,
        "git_ref": "ablation/b1-single-factor",
        "expected_git_sha": None,
        "setup_sh": ABLATION_BUILD_SETUP,
        "rotated": _rot,
        "flag_style": "rotateACTS",
        "reco_extra": ["--rotateACTS"] if _rot else [],
        "ntup_extra": ["--rotateACTS"] if _rot else [],
        "b1_compat_ntup": False,
        "expect_merge_native": True,
        "overlay_rot_arg": "acts_flag_true" if _rot else "acts_flag_false",
        "ablation_switches": _switches,
        "color": _col,
    }

ALL_ARMS: tuple[str, ...] = tuple(ARM_SPECS.keys())

# ---------------------------------------------------------------------------
# Frozen EOS Input Datasets (All Verified Present on EOS 2026-12-29)
# ---------------------------------------------------------------------------

FROZEN_FILES: dict[str, str] = {
    "100047": "/eos/experiment/faser/data0/sim/mc24/particle_gun/100047/rdo/s0013/FaserMC-MC24_PG_mumi_fasernu_5mrad_flukaE-100047-00000-00049-s0013-RDO.root",
    "100048": "/eos/experiment/faser/data0/sim/mc24/particle_gun/100048/rdo/s0013/FaserMC-MC24_PG_mupl_fasernu_5mrad_flukaE-100048-00000-00049-s0013-RDO.root",
    "100116": "/eos/experiment/faser/data0/sim/mc24/particle_gun/100116/rdo/s0012/FaserMC-MC24_PG_mupl_fasernu_2D_fluka-100116-00000-00009-s0012-RDO.root",
    "100117": "/eos/experiment/faser/data0/sim/mc24/particle_gun/100117/rdo/s0012/FaserMC-MC24_PG_mumi_fasernu_2D_fluka-100117-00000-00009-s0012-RDO.root",
    "100130": "/eos/experiment/faser/data0/sim/mc24/particle_gun/100130/rdo/s0013/FaserMC-MC24_PG_kshort_end_fasernu_xin-100130-00000-00009-s0013-RDO.root",
    "200006": "/eos/experiment/faser/data0/sim/mc24/genie/200006/rdo/dev/FaserMC-MC22_Genie_all_6invab-200006-00080-00089-RDO.root",
    "110051_f00": "/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-00000-00009-master_dev-RDO.root",
    "110051_f01": "/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-00010-00019-master_dev-RDO.root",
    "110051_f02": "/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-00020-00029-master_dev-RDO.root",
    "110051_f03": "/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-00030-00039-master_dev-RDO.root",
    "110038_f00": "/eos/experiment/faser/data0/sim/mc24/foresee/110038/rdo/master_dev/FaserMC-MC24_FS_Aee_100MeV_1Em5-110038-00000-00003-master_dev-RDO.root",
    "110038_f01": "/eos/experiment/faser/data0/sim/mc24/foresee/110038/rdo/master_dev/FaserMC-MC24_FS_Aee_100MeV_1Em5-110038-00004-00007-master_dev-RDO.root",
    "ov_008749_b00": "/eos/experiment/faser/data0/overlay/008749/OverlaidRDOs/myOverlay_PosBin0_NegBin0-RDO.pool.root",
    "ov_008749_b22": "/eos/experiment/faser/data0/overlay/008749/OverlaidRDOs/myOverlay_PosBin2_NegBin2-RDO.pool.root",
    "ov_10004X_b00": "/eos/experiment/faser/data0/overlay/10004X/OverlaidRDOs/myOverlay_PosBin0_NegBin0-RDO.pool.root",
    "ov_10004X_b22": "/eos/experiment/faser/data0/overlay/10004X/OverlaidRDOs/myOverlay_PosBin2_NegBin2-RDO.pool.root",
    "data_015849": "/eos/experiment/faser/raw/2024/015849/Faser-Physics-015849-00010.raw",
    "data_020012": "/eos/experiment/faser/raw/2025/020012/Faser-Physics-020012-00010.raw",
    "data_022404": "/eos/experiment/faser/raw/2026/022404/Faser-Physics-022404-00010.raw",
}


def build_pilot_shards() -> list[dict[str, Any]]:
    """Build the 31 representative pilot shards across groups P1-P5.

    Every MC shard enables forward + backward extraction; all 4-station shards
    (mc_4st and 015849 real data) enable 4-station `merge` extraction; P3
    `110038_f00` (valid 2-track POCA vertices!) and P5 real data enable full
    bidirectional OFF<->ON cross-frame roundtrip verification.
    """
    shards: list[dict[str, Any]] = []

    # P1: High-p MC24 muons (100047 mu-, 100048 mu+): 5,000 3-st + 2,000 4-st
    for dsid in ("100047", "100048"):
        for idx, skip in enumerate((0, 1250)):
            shards.append({
                "group": "P1",
                "mode": "mc_3st",
                "dataset_id": dsid,
                "shard_tag": f"p1_3st_{dsid}_s{idx}",
                "input_file": FROZEN_FILES[dsid],
                "skip": skip,
                "nevents": 1250,
                "geom": "TI12MC04",
                "cond": "OFLCOND-FASER-05",
                "flavour": "longlunch",
                "run_bwd": True,
                "run_merge": False,
                "run_roundtrip": False,
            })
        for idx, skip in enumerate((0, 500)):
            shards.append({
                "group": "P1",
                "mode": "mc_4st",
                "dataset_id": dsid,
                "shard_tag": f"p1_4st_{dsid}_s{idx}",
                "input_file": FROZEN_FILES[dsid],
                "skip": skip,
                "nevents": 500,
                "geom": "TI12MC04",
                "cond": "OFLCOND-FASER-05",
                "flavour": "longlunch",
                "run_bwd": True,
                "run_merge": True,
                "run_roundtrip": False,
            })

    # P2: 2D wide-angle / low-to-mid-p MC24 muons (100116 mu+, 100117 mu-): 5,000 3-st + 2,000 4-st
    for dsid in ("100116", "100117"):
        for idx, skip in enumerate((0, 1250)):
            shards.append({
                "group": "P2",
                "mode": "mc_3st",
                "dataset_id": dsid,
                "shard_tag": f"p2_3st_{dsid}_s{idx}",
                "input_file": FROZEN_FILES[dsid],
                "skip": skip,
                "nevents": 1250,
                "geom": "TI12MC04",
                "cond": "OFLCOND-FASER-05",
                "flavour": "longlunch",
                "run_bwd": True,
                "run_merge": False,
                "run_roundtrip": False,
            })
        shards.append({
            "group": "P2",
            "mode": "mc_4st",
            "dataset_id": dsid,
            "shard_tag": f"p2_4st_{dsid}_s0",
            "input_file": FROZEN_FILES[dsid],
            "skip": 0,
            "nevents": 1000,
            "geom": "TI12MC04",
            "cond": "OFLCOND-FASER-05",
            "flavour": "longlunch",
            "run_bwd": True,
            "run_merge": True,
            "run_roundtrip": False,
        })

    # P3: Close-pair Dark Photon A' -> e+e- (110051 4,000 + 110038 4,000)
    for fi in range(4):
        key = f"110051_f0{fi}"
        shards.append({
            "group": "P3",
            "mode": "mc_3st",
            "dataset_id": "110051",
            "shard_tag": f"p3_3st_{key}",
            "input_file": FROZEN_FILES[key],
            "skip": 0,
            "nevents": 1000,
            "geom": "TI12MC04",
            "cond": "OFLCOND-FASER-05",
            "flavour": "longlunch",
            "run_bwd": True,
            "run_merge": False,
            "run_roundtrip": False,
        })
    for fi in range(2):
        key = f"110038_f0{fi}"
        for si, skip in enumerate((0, 1000)):
            shards.append({
                "group": "P3",
                "mode": "mc_3st",
                "dataset_id": "110038",
                "shard_tag": f"p3_3st_{key}_s{si}",
                "input_file": FROZEN_FILES[key],
                "skip": skip,
                "nevents": 1000,
                "geom": "TI12MC04",
                "cond": "OFLCOND-FASER-05",
                "flavour": "longlunch",
                "run_bwd": True,
                "run_merge": False,
                "run_roundtrip": (key == "110038_f00"),
                "expect_poca_roundtrip": (key == "110038_f00"),
            })

    # P4: 2-Track Diagonal Overlay Crater Check (Data 008749 + MC 10004X, 4 shards ~110,875 evts)
    for key, ds_label, is_mc in (
        ("ov_008749_b00", "overlay_008749", False),
        ("ov_008749_b22", "overlay_008749", False),
        ("ov_10004X_b00", "overlay_10004X", True),
        ("ov_10004X_b22", "overlay_10004X", True),
    ):
        shards.append({
            "group": "P4",
            "mode": "overlay",
            "dataset_id": ds_label,
            "shard_tag": f"p4_{key}",
            "input_file": FROZEN_FILES[key],
            "skip": 0,
            "nevents": -1,
            "is_mc": is_mc,
            "geom": "TI12MC04" if is_mc else "TI12Data04",
            "cond": "OFLCOND-FASER-05",
            "flavour": "longlunch" if is_mc else "microcentury",
            "run_bwd": False,
            "run_merge": False,
            "run_roundtrip": False,
        })

    # P5: Hadronic (100130 K_S, 200006 GENIE) + 4-st Real Data (015849) + FASERNU-05 PixelPS (020012, 022404)
    for dsid in ("100130", "200006"):
        shards.append({
            "group": "P5",
            "mode": "mc_3st",
            "dataset_id": dsid,
            "shard_tag": f"p5_3st_{dsid}",
            "input_file": FROZEN_FILES[dsid],
            "skip": 0,
            "nevents": 200,
            "geom": "TI12MC04",
            "cond": "OFLCOND-FASER-05",
            "flavour": "microcentury",
            "run_bwd": True,
            "run_merge": False,
            "run_roundtrip": False,
        })
    shards.append({
        "group": "P5",
        "mode": "real_data",
        "dataset_id": "data_2024_015849",
        "shard_tag": "p5_data_015849_4st",
        "input_file": FROZEN_FILES["data_015849"],
        "skip": 0,
        "nevents": 500,
        "use_ift": True,
        "geom": "TI12Data04",
        "cond": "OFLCOND-FASER-05",
        "flavour": "microcentury",
        "run_bwd": False,
        "run_merge": True,
        "run_roundtrip": True,
        "expect_poca_roundtrip": False,
    })
    for key, ds_label in (("data_020012", "data_2025_020012"), ("data_022404", "data_2026_022404")):
        shards.append({
            "group": "P5",
            "mode": "real_data",
            "dataset_id": ds_label,
            "shard_tag": f"p5_{key}_fasernu05",
            "input_file": FROZEN_FILES[key],
            "skip": 0,
            "nevents": 500,
            "use_ift": False,
            "geom": "TI12Data05",
            "cond": "OFLCOND-FASER-06",
            "flavour": "microcentury",
            "run_bwd": False,
            "run_merge": False,
            "run_roundtrip": True,
            "expect_poca_roundtrip": False,
            "expect_pixelps_roundtrip": True,
        })

    return shards


def build_ablation_shards() -> list[dict[str, Any]]:
    """Build the 12 high-power shards for Phase F-v2 Part 1 (MR B1 F2..F6 ablation):
    - P4 overlay: full 4 shards (110,875 pairs)
    - P3 dark photons: 4 shards x 500 ev = 2,000 ev (110051_f00/f02, 110038_f00/f01; fwd+bwd+POCA)
    - P1/P2 muons: 4 shards x 500 ev = 2,000 ev (100047/100048 3-st + 100116/100117 4-st; fwd+bwd+merge)
    """
    shards: list[dict[str, Any]] = []
    for key, ds_label, is_mc in (
        ("ov_008749_b00", "overlay_008749", False),
        ("ov_008749_b22", "overlay_008749", False),
        ("ov_10004X_b00", "overlay_10004X", True),
        ("ov_10004X_b22", "overlay_10004X", True),
    ):
        shards.append({
            "group": "P4",
            "mode": "overlay",
            "dataset_id": ds_label,
            "shard_tag": f"p4_{key}",
            "input_file": FROZEN_FILES[key],
            "skip": 0,
            "nevents": -1,
            "is_mc": is_mc,
            "geom": "TI12MC04" if is_mc else "TI12Data04",
            "cond": "OFLCOND-FASER-05",
            "flavour": "longlunch" if is_mc else "microcentury",
            "run_bwd": False,
            "run_merge": False,
            "run_roundtrip": False,
        })
    for key, ds_id in (
        ("110051_f00", "110051"),
        ("110051_f02", "110051"),
        ("110038_f00", "110038"),
        ("110038_f01", "110038"),
    ):
        shards.append({
            "group": "P3",
            "mode": "mc_3st",
            "dataset_id": ds_id,
            "shard_tag": f"abl_p3_3st_{key}",
            "input_file": FROZEN_FILES[key],
            "skip": 0,
            "nevents": 500,
            "geom": "TI12MC04",
            "cond": "OFLCOND-FASER-05",
            "flavour": "microcentury",
            "run_bwd": True,
            "run_merge": False,
            "run_roundtrip": False,
        })
    for dsid, grp, mode, run_merge in (
        ("100047", "P1", "mc_3st", False),
        ("100048", "P1", "mc_4st", True),
        ("100116", "P2", "mc_3st", False),
        ("100117", "P2", "mc_4st", True),
    ):
        st_lbl = "4st" if mode == "mc_4st" else "3st"
        shards.append({
            "group": grp,
            "mode": mode,
            "dataset_id": dsid,
            "shard_tag": f"abl_{grp.lower()}_{st_lbl}_{dsid}",
            "input_file": FROZEN_FILES[dsid],
            "skip": 0,
            "nevents": 500,
            "geom": "TI12MC04",
            "cond": "OFLCOND-FASER-05",
            "flavour": "microcentury",
            "run_bwd": True,
            "run_merge": run_merge,
            "run_roundtrip": False,
        })
    return shards


# ---------------------------------------------------------------------------
# Log & /usr/bin/time -v Parsers (Fail-Closed on Missing Logs!)
# ---------------------------------------------------------------------------

def parse_time_v(path: Path) -> dict[str, float]:
    out: dict[str, float] = {"wall_s": math.nan, "user_s": math.nan, "sys_s": math.nan, "max_rss_mb": math.nan}
    if not path.is_file():
        return out
    text = path.read_text(errors="replace")
    m = re.search(r"User time \(seconds\):\s*([0-9.]+)", text)
    if m:
        out["user_s"] = float(m.group(1))
    m = re.search(r"System time \(seconds\):\s*([0-9.]+)", text)
    if m:
        out["sys_s"] = float(m.group(1))
    m = re.search(r"Elapsed \(wall clock\) time.*?:\s*([0-9:.]+)", text)
    if m:
        parts = [float(x) for x in m.group(1).split(":")]
        if len(parts) == 2:
            out["wall_s"] = parts[0] * 60.0 + parts[1]
        elif len(parts) == 3:
            out["wall_s"] = parts[0] * 3600.0 + parts[1] * 60.0 + parts[2]
        elif len(parts) == 1:
            out["wall_s"] = parts[0]
    m = re.search(r"Maximum resident set size \(kbytes\):\s*([0-9]+)", text)
    if m:
        out["max_rss_mb"] = float(m.group(1)) / 1024.0
    return out


_RE_FATAL = re.compile(r"(?:\sFATAL\s|\bFATAL\s*:)")
_RE_ERROR = re.compile(r"(?:\sERROR\s|\bERROR\s*:)")
_RE_WARNING = re.compile(r"(?:\sWARNING\s|\bWARNING\s*:)")
_RE_PY_EXC = re.compile(
    r"(?:AttributeError:|RuntimeError:|ImportError:|ModuleNotFoundError:|"
    r"TypeError:|ValueError:|KeyError:|Segmentation violation|Traceback \(most recent call last\))"
)
_RE_ALGO_PREFIX = re.compile(r"^\s*([A-Za-z0-9_.:-]+)\s+(?:INFO|WARNING|ERROR|FATAL|DEBUG)\s+")

# Mutually exclusive CKF2 refit summary counter patterns (supports key=val or prose formats)
_CKF2_REFIT_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "refit_not_attempted": (
        re.compile(r"\brefit_not_attempted\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"\bnot_attempted\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"(\d+)\s+tracks?\s+refit\s+not\s+attempted", re.IGNORECASE),
    ),
    "refit_succeeded": (
        re.compile(r"\brefit_succeeded\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"\bsucceeded\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"(\d+)\s+tracks?\s+refit\s+succeeded", re.IGNORECASE),
    ),
    "refit_failed": (
        re.compile(r"\brefit_failed\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"\bfailed\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"(\d+)\s+tracks?\s+refit\s+failed(?!\s+(?:kept|fallback|dropped))", re.IGNORECASE),
    ),
    "refit_fallback_ckf": (
        re.compile(r"\brefit_fallback_ckf\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"\bfallback_ckf\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"\bfailed_kept_ckf\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"(\d+)\s+tracks?\s+refit\s+(?:fallback|failed\s+kept)\s*ckf", re.IGNORECASE),
    ),
    "refit_no_output": (
        re.compile(r"\brefit_no_output\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"\bno_output\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"\bfailed_dropped\s*[=:]\s*(\d+)", re.IGNORECASE),
        re.compile(r"(\d+)\s+tracks?\s+refit\s+(?:no\s+output|failed\s+dropped)", re.IGNORECASE),
    ),
}


def parse_reco_log(path: Path, max_samples: int = 20) -> dict[str, Any]:
    """Parse an Athena/ACTS reco or ntuple log file.

    FAIL-CLOSED: If `path` does not exist, returns `log_missing: True` with `None`
    for ALL numeric counters — NEVER silently returns `0`!
    """
    if not path.is_file():
        return {
            "log_missing": True,
            "log_path": str(path),
            "n_errors": None,
            "n_fatals": None,
            "n_warnings": None,
            "n_python_exc": None,
            "n_ckf_refit_warn": None,
            "n_kf_too_few_meas": None,
            "n_refit_fallback": None,
            "n_layer_overlap": None,
            "n_ckf_events": None,
            "n_ckf_seeds": None,
            "n_ckf_selected": None,
            "refit_not_attempted": None,
            "refit_succeeded": None,
            "refit_failed": None,
            "refit_fallback_ckf": None,
            "refit_no_output": None,
            "refit_closure_ok": None,
            "ckf_by_algo": {},
            "sample_errors": [],
            "sample_warnings": [],
        }

    counts: dict[str, Any] = {
        "log_missing": False,
        "log_path": str(path),
        "n_errors": 0,
        "n_fatals": 0,
        "n_warnings": 0,
        "n_python_exc": 0,
        "n_ckf_refit_warn": 0,
        "n_kf_too_few_meas": 0,
        "n_refit_fallback": 0,
        "n_layer_overlap": 0,
        "n_ckf_events": 0,
        "n_ckf_seeds": 0,
        "n_ckf_selected": 0,
        "refit_not_attempted": None,
        "refit_succeeded": None,
        "refit_failed": None,
        "refit_fallback_ckf": None,
        "refit_no_output": None,
        "refit_closure_ok": None,
        "ckf_by_algo": {},
        "sample_errors": [],
        "sample_warnings": [],
    }
    seen_errors: set[str] = set()
    seen_warnings: set[str] = set()
    refit_sums: dict[str, int] = {}

    for raw_line in path.read_text(errors="replace").splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if _RE_FATAL.search(raw_line):
            counts["n_fatals"] += 1
            if len(counts["sample_errors"]) < max_samples and line not in seen_errors:
                seen_errors.add(line)
                counts["sample_errors"].append(line[:240])
        elif _RE_ERROR.search(raw_line):
            counts["n_errors"] += 1
            if len(counts["sample_errors"]) < max_samples and line not in seen_errors:
                seen_errors.add(line)
                counts["sample_errors"].append(line[:240])
        elif _RE_WARNING.search(raw_line):
            counts["n_warnings"] += 1
            if len(counts["sample_warnings"]) < max_samples and line not in seen_warnings:
                seen_warnings.add(line)
                counts["sample_warnings"].append(line[:240])

        if _RE_PY_EXC.search(raw_line):
            counts["n_python_exc"] += 1
            if len(counts["sample_errors"]) < max_samples and line not in seen_errors:
                seen_errors.add(line)
                counts["sample_errors"].append(line[:240])

        # Real Athena/ACTS log messages (verified against builds/mra_final/LastTest.log)
        if "Re-Fit either not performed or failed." in raw_line:
            counts["n_ckf_refit_warn"] += 1
        if "cannot be fitted" in raw_line:
            counts["n_kf_too_few_meas"] += 1
        if "Layers are overlapping at:" in raw_line:
            counts["n_layer_overlap"] += 1

        # Mutually exclusive CKF2 refit counters (from MR B0+ CKF2::finalize)
        if "refit" in raw_line.lower() or "fallback_ckf" in raw_line.lower() or "failed_kept_ckf" in raw_line.lower():
            for rkey, pats in _CKF2_REFIT_PATTERNS.items():
                for pat in pats:
                    rm = pat.search(raw_line)
                    if rm:
                        refit_sums[rkey] = refit_sums.get(rkey, 0) + int(rm.group(1))
                        break

        m_algo = _RE_ALGO_PREFIX.match(raw_line)
        algo_name = m_algo.group(1) if m_algo else "UNKNOWN"

        m = re.search(r"(\d+)\s+events processed\.", raw_line)
        if m:
            val = int(m.group(1))
            counts["n_ckf_events"] += val
            counts["ckf_by_algo"].setdefault(algo_name, {"events": 0, "seeds": 0, "selected": 0})["events"] += val
        m = re.search(r"(\d+)\s+seeds\.", raw_line)
        if m:
            val = int(m.group(1))
            counts["n_ckf_seeds"] += val
            counts["ckf_by_algo"].setdefault(algo_name, {"events": 0, "seeds": 0, "selected": 0})["seeds"] += val
        m = re.search(r"(\d+)\s+selected and re-fitted tracks\.", raw_line)
        if m:
            val = int(m.group(1))
            counts["n_ckf_selected"] += val
            counts["ckf_by_algo"].setdefault(algo_name, {"events": 0, "seeds": 0, "selected": 0})["selected"] += val

    # Primary refit fallback indicator: exact CKF2 warning count (never double-counted with cannot be fitted)
    counts["n_refit_fallback"] = counts["n_ckf_refit_warn"]

    if refit_sums:
        for rkey in ("refit_not_attempted", "refit_succeeded", "refit_failed", "refit_fallback_ckf", "refit_no_output"):
            counts[rkey] = refit_sums.get(rkey, 0)
        # Check mutual-exclusivity closure against n_ckf_selected when available
        s4 = (
            counts["refit_not_attempted"]
            + counts["refit_succeeded"]
            + counts["refit_fallback_ckf"]
            + counts["refit_no_output"]
        )
        s5 = s4 + counts["refit_failed"]
        if counts["n_ckf_selected"] > 0:
            # Supports both 4-bucket (failed == fallback_ckf + no_output) and 5-bucket exclusive layouts
            four_bucket_ok = (
                s4 == counts["n_ckf_selected"]
                and counts["refit_failed"] in (0, counts["refit_fallback_ckf"] + counts["refit_no_output"])
            )
            five_bucket_ok = s5 == counts["n_ckf_selected"]
            counts["refit_closure_ok"] = bool(four_bucket_ok or five_bucket_ok)
        else:
            counts["refit_closure_ok"] = bool(s4 == 0 and counts["refit_failed"] == 0)

    return counts


def _sanitize_json_value(obj: Any) -> Any:
    """Recursively sanitize NaN/Inf -> None and numpy scalars/arrays to strict RFC 8259
    JSON-safe Python builtins WITHOUT mutating the caller's object."""
    if obj is None or isinstance(obj, (bool, str, int)):
        return obj
    if isinstance(obj, float):
        return None if (math.isnan(obj) or math.isinf(obj)) else obj
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): _sanitize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json_value(v) for v in obj]
    # Handle numpy scalars & arrays without requiring numpy as a hard top-level dependency
    if hasattr(obj, "tolist") and callable(obj.tolist) and not isinstance(obj, (bytes, bytearray)):
        return _sanitize_json_value(obj.tolist())
    if hasattr(obj, "item") and callable(obj.item):
        return _sanitize_json_value(obj.item())
    return obj


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    sanitized = _sanitize_json_value(payload)
    tmp.write_text(json.dumps(sanitized, indent=2, sort_keys=False, allow_nan=False) + "\n")
    tmp.replace(path)
