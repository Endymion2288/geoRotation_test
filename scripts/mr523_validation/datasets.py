#!/usr/bin/env python3
"""Frozen dataset manifests, arm specs, PRL2412 selection constants, and shared log parsers
for MR !523 review-fixes HTCondor validation (V1-V5).

Aligned 1-to-1 with:
  - /eos/home-x/xcheng/FASER/geoRotation_test/scripts/build_and_verify_mr523_postfit_fix.sh
  - /eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/skipped_extreme_events.json
  - /eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/mr523_fix_blueprint.md (§5.4)
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
from typing import Any

# ---------------------------------------------------------------------------
# Frozen Paths
# ---------------------------------------------------------------------------

REPO_ROOT = Path("/eos/home-x/xcheng/FASER/geoRotation_test")
SCRIPTS_DIR = REPO_ROOT / "scripts" / "mr523_validation"
DEFAULT_RESULTS_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation_20261221/condor"
)
DEFAULT_AFS_SUBMIT_ROOT = Path.home() / "condor" / "geoRotation_test" / "mr523_review_fixes"
LCG_107_SETUP = "/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh"
ASETUP_FASER_FALLBACK = "/eos/home-x/xcheng/FASER/calypso/asetup.faser"
SKIPPED_EXTREME_JSON = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/skipped_extreme_events.json"
)
UNROT_MATERIAL_MAP = "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"

# ---------------------------------------------------------------------------
# Frozen MC24 Input RDO Files (Exact Match to mr523_kf_cov_fix & Review Report)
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

# Exact 3 archived slow events for V4 (from skipped_extreme_events.json)
V4_SLOW_EVENTS: tuple[dict[str, Any], ...] = (
    {
        "event_tag": "f05_685",
        "dataset_id": "110051",
        "file_id": "110051_f05",
        "source_entry": 685,
        "input_file": (
            "/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/"
            "FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-00050-00059-master_dev-RDO.root"
        ),
    },
    {
        "event_tag": "f19_678",
        "dataset_id": "110051",
        "file_id": "110051_f19",
        "source_entry": 678,
        "input_file": (
            "/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/"
            "FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-00190-00199-master_dev-RDO.root"
        ),
    },
    {
        "event_tag": "f02_666",
        "dataset_id": "110051",
        "file_id": "110051_f02",
        "source_entry": 666,
        "input_file": (
            "/eos/experiment/faser/data0/sim/mc24/foresee/110051/rdo/master_dev/"
            "FaserMC-MC24_FS_Aee_010MeV_1Em4-110051-00020-00029-master_dev-RDO.root"
        ),
    },
)

# V1 Datasets: Exact 2,500 events each of 100047 & 100048 (500 events/shard -> 5 shards/ds)
V1_DATASETS: tuple[dict[str, Any], ...] = (
    {
        "dataset_id": "100047",
        "species": "mu-",
        "expected_pdg": 13,
        "expected_q": -1,
        "input_file": RDO_100047,
        "total_events": 2500,
        "shard_size": 500,
    },
    {
        "dataset_id": "100048",
        "species": "mu+",
        "expected_pdg": -13,
        "expected_q": 1,
        "input_file": RDO_100048,
        "total_events": 2500,
        "shard_size": 500,
    },
)

# V2 Datasets: 1,000 events each of 100047 & 100048 (500 events/shard -> 2 shards/ds)
V2_DATASETS: tuple[dict[str, Any], ...] = (
    {
        "dataset_id": "100047",
        "species": "mu-",
        "expected_pdg": 13,
        "expected_q": -1,
        "input_file": RDO_100047,
        "total_events": 1000,
        "shard_size": 500,
    },
    {
        "dataset_id": "100048",
        "species": "mu+",
        "expected_pdg": -13,
        "expected_q": 1,
        "input_file": RDO_100048,
        "total_events": 1000,
        "shard_size": 500,
    },
)

# V3 Datasets: 250 events each of 100047 & 100048 + 100 events of 110051 (for 2-track POCA closure)
V3_DATASETS: tuple[dict[str, Any], ...] = (
    {
        "dataset_id": "100047",
        "species": "mu-",
        "input_file": RDO_100047,
        "skip": 0,
        "nevents": 250,
    },
    {
        "dataset_id": "100048",
        "species": "mu+",
        "input_file": RDO_100048,
        "skip": 0,
        "nevents": 250,
    },
    {
        "dataset_id": "110051",
        "species": "Aprime_ee_poca",
        "input_file": RDO_110051_F00,
        "skip": 0,
        "nevents": 100,
    },
)

# V5 Datasets: 200 MC24 events (mu-, mu+, K_S->pi+pi-, GENIE mu/pi/K/p)
V5_DATASETS: tuple[dict[str, Any], ...] = (
    {
        "dataset_id": "100047",
        "species": "mu-",
        "input_file": RDO_100047,
        "skip": 0,
        "nevents": 50,
    },
    {
        "dataset_id": "100048",
        "species": "mu+",
        "input_file": RDO_100048,
        "skip": 0,
        "nevents": 50,
    },
    {
        "dataset_id": "100130",
        "species": "Ks_pipi",
        "input_file": RDO_100130,
        "skip": 0,
        "nevents": 50,
    },
    {
        "dataset_id": "200006",
        "species": "genie_hadrons",
        "input_file": RDO_200006,
        "skip": 0,
        "nevents": 50,
    },
)

# ---------------------------------------------------------------------------
# Arm Definitions
# ---------------------------------------------------------------------------

ARM_SPECS: dict[str, dict[str, Any]] = {
    "master_dbe925de": {
        "arm_id": "master_dbe925de",
        "label": "Master dbe925de (Baseline)",
        "build_kind": "master",
        "geometry_rotation": False,
        "tracking_preset": "master",
        "reco_extra_args": [],
        "ntup_extra_args": [],
    },
    "cand_unrot_legacy": {
        "arm_id": "cand_unrot_legacy",
        "label": "Candidate Unrotated (Legacy Preset)",
        "build_kind": "candidate",
        "geometry_rotation": False,
        "tracking_preset": "legacy",
        "reco_extra_args": ["--no-geometryRotation", "--trackingPreset", "legacy"],
        "ntup_extra_args": ["--no-geometryRotation"],
    },
    "cand_unrot_tuned": {
        "arm_id": "cand_unrot_tuned",
        "label": "Candidate Unrotated (Tuned Preset)",
        "build_kind": "candidate",
        "geometry_rotation": False,
        "tracking_preset": "tuned",
        "reco_extra_args": ["--no-geometryRotation", "--trackingPreset", "tuned"],
        "ntup_extra_args": ["--no-geometryRotation"],
    },
    "cand_rot_tuned": {
        "arm_id": "cand_rot_tuned",
        "label": "Candidate Rotated (Tuned Preset)",
        "build_kind": "candidate",
        "geometry_rotation": True,
        "tracking_preset": "tuned",
        "reco_extra_args": ["--geometryRotation", "--trackingPreset", "tuned"],
        "ntup_extra_args": ["--geometryRotation"],
    },
}

V1_ARMS: tuple[str, ...] = (
    "master_dbe925de",
    "cand_unrot_legacy",
    "cand_unrot_tuned",
    "cand_rot_tuned",
)
V2_ARMS: tuple[str, ...] = ("master_dbe925de", "cand_unrot_tuned", "cand_rot_tuned")
V3_PRODUCER_ARMS: tuple[str, ...] = ("master_dbe925de", "cand_unrot_tuned", "cand_rot_tuned")
V4_ARMS: tuple[str, ...] = ("master_dbe925de", "cand_unrot_tuned", "cand_rot_tuned")
V5_ARMS: tuple[str, ...] = ("cand_unrot_tuned", "cand_rot_tuned")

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

# Ordered cut-failure reason codes for deterministic paired gain/loss diagnosis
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

# Bitmask flags for ALL cuts failed by a candidate track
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
    refit_warn_counts: dict[str, int] = {}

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
        if "FASER_EFFECTIVE_CONFIG_JSON:" in line:
            n_effective_cfg += 1
            idx = line.find("FASER_EFFECTIVE_CONFIG_JSON:")
            raw_json = line[idx + len("FASER_EFFECTIVE_CONFIG_JSON:") :].strip()
            try:
                effective_cfgs.append(json.loads(raw_json))
            except Exception:
                pass

        m = _RE_CKF_LINE.match(line)
        if not m:
            continue
        alg = m.group("alg")
        lvl = m.group("lvl")
        msg = m.group("msg").strip()

        if lvl == "WARNING" and _RE_REFIT_WARN.search(msg):
            refit_warn_counts[alg] = refit_warn_counts.get(alg, 0) + 1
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
