#!/usr/bin/env python3
"""Frozen Phase F arm definitions (B0-B7 + A1), verified EOS datasets (P1-P5),
and shared log/timing parsers for the Calypso MR !523 audit validation suite.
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

# ---------------------------------------------------------------------------
# 9 Frozen Validation Arms: B0-B7 + A1 Ablation
# ---------------------------------------------------------------------------

ALL_ARMS: tuple[str, ...] = ("B0", "B1", "B2", "B3", "B4", "B5", "B6", "B7", "A1")

ARM_SPECS: dict[str, dict[str, Any]] = {
    "B0": {
        "arm_id": "B0",
        "label": "B0: official/master (43dc6000) OFF",
        "short_label": "B0 Master OFF",
        "git_ref": "43dc6000",
        "setup_sh": str(BUILDS_ROOT / "b0_master_43dc6000" / "install" / "setup.sh"),
        "rotated": False,
        "flag_style": "none",
        "reco_extra": [],
        "ntup_extra": [],
        "b1_compat_ntup": False,
        "overlay_rot_arg": "none",
        "color": "#1f77b4",
    },
    "B1": {
        "arm_id": "B1",
        "label": "B1: Draft !529 (da076044) ON",
        "short_label": "B1 !529 ON",
        "git_ref": "da076044",
        "setup_sh": str(BUILDS_ROOT / "b1_mr529_da076044" / "install" / "setup.sh"),
        "rotated": True,
        "flag_style": "rotateACTS",
        "reco_extra": ["--rotateACTS"],
        "ntup_extra": [],
        "b1_compat_ntup": True,
        "overlay_rot_arg": "acts_flag_true",
        "color": "#d62728",
    },
    "B2": {
        "arm_id": "B2",
        "label": "B2: Original !523 (92edaf0d) OFF",
        "short_label": "B2 !523 OFF",
        "git_ref": "92edaf0d",
        "setup_sh": PREBUILT_92EDAF0D_SETUP,
        "rotated": False,
        "flag_style": "geometryRotation",
        "reco_extra": ["--no-geometryRotation"],
        "ntup_extra": ["--no-geometryRotation"],
        "b1_compat_ntup": False,
        "overlay_rot_arg": "legacy_flag_false",
        "color": "#7f7f7f",
    },
    "B3": {
        "arm_id": "B3",
        "label": "B3: Original !523 (92edaf0d) ON tuned",
        "short_label": "B3 !523 ON tuned",
        "git_ref": "92edaf0d",
        "setup_sh": PREBUILT_92EDAF0D_SETUP,
        "rotated": True,
        "flag_style": "geometryRotation",
        "reco_extra": ["--geometryRotation", "--trackingPreset", "tuned"],
        "ntup_extra": ["--geometryRotation"],
        "b1_compat_ntup": False,
        "overlay_rot_arg": "legacy_flag_true_tuned",
        "color": "#9467bd",
    },
    "B4": {
        "arm_id": "B4",
        "label": "B4: Clean MR A (core) OFF [Zero-Drift Gate]",
        "short_label": "B4 MR-A OFF",
        "git_ref": "review/geometry-rotation-core",
        "setup_sh": str(BUILDS_ROOT / "mra" / "install" / "setup.sh"),
        "rotated": False,
        "flag_style": "rotateACTS",
        "reco_extra": [],
        "ntup_extra": [],
        "b1_compat_ntup": False,
        "overlay_rot_arg": "acts_flag_false",
        "color": "#17becf",
    },
    "B5": {
        "arm_id": "B5",
        "label": "B5: Clean MR A (core) ON [Zero-Tuning]",
        "short_label": "B5 MR-A ON",
        "git_ref": "review/geometry-rotation-core",
        "setup_sh": str(BUILDS_ROOT / "mra" / "install" / "setup.sh"),
        "rotated": True,
        "flag_style": "rotateACTS",
        "reco_extra": ["--rotateACTS"],
        "ntup_extra": ["--rotateACTS"],
        "b1_compat_ntup": False,
        "overlay_rot_arg": "acts_flag_true",
        "color": "#ff7f0e",
    },
    "B6": {
        "arm_id": "B6",
        "label": "B6: Clean MR A+B OFF",
        "short_label": "B6 MR-A+B OFF",
        "git_ref": "validation/mra-plus-mrb",
        "setup_sh": str(BUILDS_ROOT / "mra_plus_mrb" / "install" / "setup.sh"),
        "rotated": False,
        "flag_style": "rotateACTS",
        "reco_extra": [],
        "ntup_extra": [],
        "b1_compat_ntup": False,
        "overlay_rot_arg": "acts_flag_false",
        "color": "#8c564b",
    },
    "B7": {
        "arm_id": "B7",
        "label": "B7: Clean MR A+B ON [Target]",
        "short_label": "B7 MR-A+B ON",
        "git_ref": "validation/mra-plus-mrb",
        "setup_sh": str(BUILDS_ROOT / "mra_plus_mrb" / "install" / "setup.sh"),
        "rotated": True,
        "flag_style": "rotateACTS",
        "reco_extra": ["--rotateACTS"],
        "ntup_extra": ["--rotateACTS"],
        "b1_compat_ntup": False,
        "overlay_rot_arg": "acts_flag_true",
        "color": "#2ca02c",
    },
    "A1": {
        "arm_id": "A1",
        "label": "A1: Ablation MR B1 (fitter+covLoc) OFF on 43dc6000",
        "short_label": "A1 MR-B1 OFF",
        "git_ref": "review/tracking-bugfix-fitter",
        "setup_sh": str(BUILDS_ROOT / "mrb_fitter" / "install" / "setup.sh"),
        "rotated": False,
        "flag_style": "none",
        "reco_extra": [],
        "ntup_extra": [],
        "b1_compat_ntup": False,
        "overlay_rot_arg": "none",
        "color": "#e377c2",
    },
}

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
    """Build the 31 representative pilot shards across groups P1-P5."""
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
            })

    # P4: 2-Track Diagonal Overlay Crater Check (Data 008749 + MC 10004X, 4 shards ~60-80k evts)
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
            "nevents": -1,  # full diagonal shard (~15-20k events, ~2-5 min)
            "is_mc": is_mc,
            "geom": "TI12MC04" if is_mc else "TI12Data04",
            "cond": "OFLCOND-FASER-05",
            "flavour": "microcentury",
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
        })

    return shards


# ---------------------------------------------------------------------------
# Log & /usr/bin/time -v Parsers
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


def parse_reco_log(path: Path) -> dict[str, int]:
    counts = {
        "n_errors": 0,
        "n_fatals": 0,
        "n_warnings": 0,
        "n_refit_fallback": 0,
        "n_layer_overlap": 0,
        "n_ckf_events": 0,
        "n_ckf_seeds": 0,
        "n_ckf_selected": 0,
    }
    if not path.is_file():
        return counts
    for line in path.read_text(errors="replace").splitlines():
        if " FATAL " in line:
            counts["n_fatals"] += 1
        elif " ERROR " in line:
            counts["n_errors"] += 1
        elif " WARNING " in line:
            counts["n_warnings"] += 1
        if "KalmanFitterTool" in line and ("failed" in line or "fallback" in line or "cannot be fitted" in line):
            counts["n_refit_fallback"] += 1
        if "LayerArrayCreator" in line and "overlap" in line.lower():
            counts["n_layer_overlap"] += 1
        m = re.search(r"(\d+)\s+events processed\.", line)
        if m:
            counts["n_ckf_events"] += int(m.group(1))
        m = re.search(r"(\d+)\s+seeds\.", line)
        if m:
            counts["n_ckf_seeds"] += int(m.group(1))
        m = re.search(r"(\d+)\s+selected and re-fitted tracks\.", line)
        if m:
            counts["n_ckf_selected"] += int(m.group(1))
    return counts


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n")
    tmp.replace(path)
