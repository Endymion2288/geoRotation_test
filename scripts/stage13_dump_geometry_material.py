#!/usr/bin/env python3
"""Stage 13 Module M1: FASER Detector Geometry & Native ACTS Material Dumper.

Runs a 1-event Athena job against the unmodified Tier-3 `feat/georotation-tracking-mr`
(`17d5d485`) Calypso install (`FASERNU-04`, `OFLCOND-FASER-05`, `GeometryRotation=True`,
`MaterialSource="RotatedInput"`) to extract:

1. `wafer_geometry_FASERNU04.json` (physical FASER frame F, mm, rad):
   - All 192 SCT/IFT wafers (`station in 0..3`, `layer in 0..2`, `row in 0..3`,
     `module in {-1, +1}`, `side in {0, 1}`) with exact `wafer_id`, ACTS
     `(volume_id, layer_id, sensitive_id)` from `FaserActsTrackingGeometrySvc::getIdentifierMap()`,
     `center_F_mm`, `phiAxis_F` (exact unit vector of reconstruction local `locX`),
     `etaAxis_F`, `normal_F`, `stereo_angle_rad = atan2(phiAxis_F.x, phiAxis_F.y)`,
     `width_mm`, `length_mm`, `thickness_mm`, `hitPhiDirection`, `hitEtaDirection`,
     `hitDepthDirection`, and active bounding box `[x_bounds_F_mm, y_bounds_F_mm]`.
   - All 12 active SCT/IFT ACTS material approach surfaces
     (`vol in {2, 25, 27, 29}`, `lay in {2, 4, 6}`, `app = 1`) with exact `z_F_mm`,
     row-major `transform_rotation`, and `transform_translation` in active ACTS frame.
   - `FaserFieldTable_v2.root` metadata and loaded Calypso shared-library provenance.

2. `acts_material_native_check.json`:
   - Real native ACTS `ISurfaceMaterial::materialSlab(pos_active)` and
     `BinnedSurfaceMaterial::binUtility().binTriple(pos_active)` queries on the live
     `17d5d485` `FaserActsTrackingGeometrySvc` across a 25-point `(x_F, y_F)` test grid
     (`r <= 100 mm`) on all 12 approach surfaces (`300` total checks), compared against
     an independent Python decoder of `material-maps-alma9-rotated-rowmajor.json.gz`,
     asserting `max |t/X0_native - t/X0_json| < 1e-6` and `100%` bin-index parity.
"""

from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
import gzip
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any, Mapping, Sequence

SCHEMA_VERSION = 1

DEFAULT_OUTPUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/geometry"
)
DEFAULT_GEOMETRY = "FASERNU-04"
DEFAULT_CONDITIONS = "OFLCOND-FASER-05"
DEFAULT_DB_INSTANCE = "OFLP200"
DEFAULT_CALYPSO_SOURCE = Path("/tmp/sazhang_mr_wt")
DEFAULT_TIER3_RUN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/"
    "sazhang_combined_mr/builds/feat_georotation_tracking_mr/run"
)
DEFAULT_ROTATED_MATERIAL_MAP = (
    DEFAULT_TIER3_RUN
    / "data/FaserActsGeometry/material-maps-alma9-rotated-rowmajor.json.gz"
)
DEFAULT_UNROTATED_MATERIAL_MAP = Path(
    "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/"
    "material-maps-alma9.json"
)
DEFAULT_FIELD_MAP = Path(
    "/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/"
    "MagneticFieldMaps/FaserFieldTable_v2.root"
)

EXPECTED_APPROACH_SURFACES: tuple[tuple[int, int, int], ...] = tuple(
    (vol, lay, 1) for vol in (2, 25, 27, 29) for lay in (2, 4, 6)
)
EXPECTED_PASSIVE_SURFACES: tuple[tuple[int, int, int, int], ...] = (
    (4, 2, 0, 1),
    (7, 2, 0, 1),
    (9, 2, 0, 1),
    (11, 2, 0, 1),
    (14, 2, 0, 1),
)
EXPECTED_ALL_NONZERO_SURFACES: tuple[tuple[int, int, int, int], ...] = tuple(
    [(vol, lay, app, 0) for (vol, lay, app) in EXPECTED_APPROACH_SURFACES]
    + list(EXPECTED_PASSIVE_SURFACES)
)
EXPECTED_COMPLETE_PASSIVE_SURFACES: tuple[tuple[int, int, int, int], ...] = (
    (4, 2, 0, 1),
    (7, 2, 0, 1),
    (9, 2, 0, 1),
    (11, 2, 0, 1),
    (14, 2, 0, 1),
    (16, 2, 0, 1),
    (17, 2, 0, 1),
    (18, 2, 0, 1),
    (20, 2, 0, 1),
    (23, 2, 0, 1),
    (26, 2, 0, 1),
    (28, 2, 0, 1),
)
EXPECTED_COMPLETE_ALL_NONZERO_SURFACES: tuple[tuple[int, int, int, int], ...] = tuple(
    [(vol, lay, app, 0) for (vol, lay, app) in EXPECTED_APPROACH_SURFACES]
    + list(EXPECTED_COMPLETE_PASSIVE_SURFACES)
)
MAX_SCT_TX0_CHIMERA_THRESHOLD = 0.25
COMPLETE_BOUNDS_PROBES: tuple[dict[str, Any], ...] = (
    # Trigger vol=20 (Plate#1, y_F in [-7, +193] mm)
    {"label": "trigger_v20_center", "volume_id": 20, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": 93.0, "expected_inside": True},
    {"label": "trigger_v20_overlap", "volume_id": 20, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": -5.0, "expected_inside": True},
    {"label": "trigger_v20_outside", "volume_id": 20, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": -50.0, "expected_inside": False},
    # Trigger vol=23 (Plate#0, y_F in [-203, -3] mm)
    {"label": "trigger_v23_center", "volume_id": 23, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": -103.0, "expected_inside": True},
    {"label": "trigger_v23_overlap", "volume_id": 23, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": -5.0, "expected_inside": True},
    {"label": "trigger_v23_outside", "volume_id": 23, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": 50.0, "expected_inside": False},
    # Dipole0 windows vol=16, 18 (Disc r <= 101 mm)
    {"label": "dip0_up_center", "volume_id": 16, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": 0.0, "expected_inside": True},
    {"label": "dip0_up_r95", "volume_id": 16, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 95.0, "y_F_mm": 0.0, "expected_inside": True},
    {"label": "dip0_up_r105_clip", "volume_id": 16, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 105.0, "y_F_mm": 0.0, "expected_inside": False},
    {"label": "dip0_dn_center", "volume_id": 18, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": 0.0, "expected_inside": True},
    {"label": "dip0_dn_r95", "volume_id": 18, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 95.0, "y_F_mm": 0.0, "expected_inside": True},
    {"label": "dip0_dn_r105_clip", "volume_id": 18, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 105.0, "y_F_mm": 0.0, "expected_inside": False},
    # Dipole bore Air discs vol=17, 26, 28 (Disc r <= 100 mm)
    {"label": "dip_long_center", "volume_id": 17, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": 0.0, "expected_inside": True},
    {"label": "dip_long_r95", "volume_id": 17, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 95.0, "y_F_mm": 0.0, "expected_inside": True},
    {"label": "dip_long_r105_clip", "volume_id": 17, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 105.0, "y_F_mm": 0.0, "expected_inside": False},
    {"label": "dip_short1_center", "volume_id": 26, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": 0.0, "expected_inside": True},
    {"label": "dip_short1_r95", "volume_id": 26, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 95.0, "y_F_mm": 0.0, "expected_inside": True},
    {"label": "dip_short1_r105_clip", "volume_id": 26, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 105.0, "y_F_mm": 0.0, "expected_inside": False},
    {"label": "dip_short2_center", "volume_id": 28, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 0.0, "y_F_mm": 0.0, "expected_inside": True},
    {"label": "dip_short2_r95", "volume_id": 28, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 95.0, "y_F_mm": 0.0, "expected_inside": True},
    {"label": "dip_short2_r105_clip", "volume_id": 28, "layer_id": 2, "approach_id": 0, "sensitive_id": 1, "x_F_mm": 105.0, "y_F_mm": 0.0, "expected_inside": False},
)
PB_SURFACE_KEY: tuple[int, int, int, int] = (9, 2, 0, 1)
EXPECTED_PB_Z_F_MM = -1694.65
EXPECTED_PB_THICKNESS_MM = 100.0
# Pure G4 Lead slab [X0_mm, L0_mm, Ar, Z, molarRho_mol_per_mm3] (roadmap §1.3)
EXPECTED_PB_MATERIAL: tuple[float, float, float, float, float] = (
    5.611801,
    182.47153,
    207.19,
    82.0,
    5.47806361e-5,
)
REFERENCE_S1_S3_VOLUMES: tuple[int, ...] = (25, 27, 29)
EXPECTED_STATION_CENTERS_Z_F_MM: dict[int, float] = {
    0: -1860.15,
    1: 47.40,
    2: 1237.40,
    3: 2427.40,
}
NOMINAL_STEREO_RAD = 0.020
STEREO_TOL_RAD = 0.0001  # +/- 0.1 mrad

ROTATED_ROWMAJOR_MATRIX: tuple[float, ...] = (
    0.0, 0.0, 1.0,
    0.0, 1.0, 0.0,
    -1.0, 0.0, 0.0,
)
IDENTITY_MATRIX: tuple[float, ...] = (
    1.0, 0.0, 0.0,
    0.0, 1.0, 0.0,
    0.0, 0.0, 1.0,
)

# 25 deterministic (x_F, y_F) points [mm] inside r <= 100 mm, covering all 4 quadrants
# and inner/overlap/outer bore radii while staying cleanly inside bin interiors
# (binX width = 4.096 mm, binY width = 2.1015 mm) and breaking x <-> y symmetry.
MATERIAL_TEST_GRID_XY_F_MM: tuple[tuple[float, float], ...] = (
    (0.5, 0.5),
    (19.0, 6.0),
    (-19.0, 6.0),
    (19.0, -6.0),
    (-19.0, -6.0),
    (35.0, 15.0),
    (-35.0, 15.0),
    (15.0, -35.0),
    (-15.0, -35.0),
    (52.0, 18.0),
    (-52.0, -18.0),
    (18.0, 52.0),
    (-18.0, -52.0),
    (68.0, -24.0),
    (-68.0, 24.0),
    (24.0, 68.0),
    (-24.0, -68.0),
    (80.5, 22.0),
    (-80.5, -22.0),
    (22.0, -80.5),
    (-22.0, 80.5),
    (93.0, -18.0),
    (-93.0, 18.0),
    (18.0, 93.0),
    (-18.0, -93.0),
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

TRACKING_LIB_KEYWORDS: tuple[str, ...] = (
    "FaserActs",
    "FaserSCT",
    "TrackerReadoutGeometry",
    "TrackerIdentifier",
    "FaserGeoModel",
)

REQUIRED_WAFER_KEYS: tuple[str, ...] = (
    "wafer_id",
    "station",
    "layer",
    "row",
    "module",
    "side",
    "volume_id",
    "layer_id",
    "sensitive_id",
    "center_F_mm",
    "phiAxis_F",
    "etaAxis_F",
    "normal_F",
    "stereo_angle_rad",
    "width_mm",
    "length_mm",
    "thickness_mm",
    "hitPhiDirection",
    "hitEtaDirection",
    "hitDepthDirection",
    "x_bounds_F_mm",
    "y_bounds_F_mm",
)

REQUIRED_MATERIAL_LAYER_KEYS: tuple[str, ...] = (
    "volume_id",
    "layer_id",
    "approach_id",
    "z_F_mm",
    "transform_rotation",
    "transform_translation",
)


# ---------------------------------------------------------------------------
# Pure-Python coordinate, geometry, and ACTS material decoder utilities
# ---------------------------------------------------------------------------

def _f32(value: float) -> float:
    """Round a Python float to exact IEEE-754 float32 (matching ACTS float internals)."""
    return struct.unpack("f", struct.pack("f", float(value)))[0]


def faser_to_acts(vec_f: Sequence[float]) -> tuple[float, float, float]:
    """Rotate physical FASER vector v_F = (x_F, y_F, z_F) to rotated ACTS v_A = (z_F, y_F, -x_F)."""
    if len(vec_f) != 3:
        raise ValueError(f"Expected 3D vector, got length {len(vec_f)}")
    x_f, y_f, z_f = float(vec_f[0]), float(vec_f[1]), float(vec_f[2])
    return (z_f, y_f, -x_f)


def acts_to_faser(vec_a: Sequence[float]) -> tuple[float, float, float]:
    """Inverse rotation from rotated ACTS v_A = (x_A, y_A, z_A) to physical FASER (-z_A, y_A, x_A)."""
    if len(vec_a) != 3:
        raise ValueError(f"Expected 3D vector, got length {len(vec_a)}")
    x_a, y_a, z_a = float(vec_a[0]), float(vec_a[1]), float(vec_a[2])
    return (-z_a, y_a, x_a)


def to_active_frame(vec_f: Sequence[float], rotated: bool) -> tuple[float, float, float]:
    """Map physical FASER coordinates to active ACTS coordinates."""
    if rotated:
        return faser_to_acts(vec_f)
    if len(vec_f) != 3:
        raise ValueError(f"Expected 3D vector, got length {len(vec_f)}")
    return (float(vec_f[0]), float(vec_f[1]), float(vec_f[2]))


def from_active_frame(vec_active: Sequence[float], rotated: bool) -> tuple[float, float, float]:
    """Map active ACTS coordinates back to physical FASER coordinates."""
    if rotated:
        return acts_to_faser(vec_active)
    if len(vec_active) != 3:
        raise ValueError(f"Expected 3D vector, got length {len(vec_active)}")
    return (float(vec_active[0]), float(vec_active[1]), float(vec_active[2]))


def _vec_dot(a: Sequence[float], b: Sequence[float]) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def _vec_norm(a: Sequence[float]) -> float:
    return math.sqrt(_vec_dot(a, a))


def _vec_cross(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    ax, ay, az = float(a[0]), float(a[1]), float(a[2])
    bx, by, bz = float(b[0]), float(b[1]), float(b[2])
    return (ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx)


def compute_stereo_angle_rad(phi_axis_f: Sequence[float]) -> float:
    """Compute wafer stereo angle [rad] as atan2(phiAxis_F.x, phiAxis_F.y)."""
    if len(phi_axis_f) != 3:
        raise ValueError(f"Expected 3D phiAxis_F, got length {len(phi_axis_f)}")
    return math.atan2(float(phi_axis_f[0]), float(phi_axis_f[1]))


def compute_wafer_xy_bounds_f(
    center_f: Sequence[float],
    phi_axis_f: Sequence[float],
    eta_axis_f: Sequence[float],
    width_mm: float,
    length_mm: float,
) -> tuple[list[float], list[float]]:
    """Compute active bounding box [x_min_F, x_max_F], [y_min_F, y_max_F] in mm.

    In `SiDetectorElement`, local reco coordinates are:
      - `locX = distPhi` along `phiAxis_F` spanning `[-width/2, +width/2]`
      - `locY = distEta` along `etaAxis_F` spanning `[-length/2, +length/2]`
    """
    half_w = 0.5 * float(width_mm)
    half_l = 0.5 * float(length_mm)
    cx, cy = float(center_f[0]), float(center_f[1])
    px, py = float(phi_axis_f[0]), float(phi_axis_f[1])
    ex, ey = float(eta_axis_f[0]), float(eta_axis_f[1])
    xs: list[float] = []
    ys: list[float] = []
    for s_phi in (-1.0, 1.0):
        for s_eta in (-1.0, 1.0):
            xs.append(cx + s_phi * half_w * px + s_eta * half_l * ex)
            ys.append(cy + s_phi * half_w * py + s_eta * half_l * ey)
    return ([min(xs), max(xs)], [min(ys), max(ys)])


def compute_station_centers_z_f(wafers: Sequence[Mapping[str, Any]]) -> dict[int, float]:
    """Compute mean physical z_F [mm] per station across all wafers in that station."""
    buckets: dict[int, list[float]] = {}
    for wafer in wafers:
        st = int(wafer["station"])
        buckets.setdefault(st, []).append(float(wafer["center_F_mm"][2]))
    return {st: sum(vals) / len(vals) for st, vals in sorted(buckets.items())}


def validate_frame_material_pair(geometry_rotation: bool, material_source: str) -> None:
    """Fail-fast guard rejecting half-rotated GeometryRotation / MaterialSource pairs."""
    src = (material_source or "").strip()
    if geometry_rotation and src in ("Input", "UnrotatedInput"):
        raise ValueError(
            f"Illegal half-rotated state: MaterialSource={src!r} (unrotated) "
            "cannot be paired with GeometryRotation=True."
        )
    if (not geometry_rotation) and src == "RotatedInput":
        raise ValueError(
            "Illegal half-rotated state: MaterialSource='RotatedInput' "
            "cannot be paired with GeometryRotation=False."
        )
    if not src:
        raise ValueError(
            "MaterialSource must be non-empty so native ACTS surface material is loaded."
        )


def resolve_effective_material_source(
    geometry_rotation: bool,
    material_source: str | None = None,
    material_map: Path | str | None = None,
    use_fixed_4st: bool = False,
    complete_fasernu04: bool = False,
) -> str:
    """Resolve effective TrackingGeometry.MaterialSource for rotated/unrotated and Stage 13/14/15 modes."""
    if material_map is not None:
        return str(Path(material_map).resolve())
    if material_source is not None:
        return str(material_source)
    if geometry_rotation:
        return "RotatedInput"
    if complete_fasernu04 or use_fixed_4st:
        return "UnrotatedInput"
    return str(DEFAULT_UNROTATED_MATERIAL_MAP)


def parse_layer_overlap_errors(log_text: str) -> dict[str, Any]:
    """Parse Athena/ACTS stdout+stderr for Acts::LayerArrayCreator layer overlap errors."""
    matched_lines: list[str] = []
    for raw_line in log_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()
        is_overlap_msg = "layers are overlapping" in low
        is_layer_creator_err = (
            ("acts::layerarraycreator" in low or "acts::layera" in low)
            and ("error" in low or "overlap" in low)
        )
        if is_overlap_msg or is_layer_creator_err:
            matched_lines.append(line)
    return {
        "overlap_count": len(matched_lines),
        "zero_overlaps": len(matched_lines) == 0,
        "matched_lines": matched_lines,
    }


def select_subproc_python_executable(
    base_run: Path | None,
    overlay_run: Path | None,
) -> str:
    """Use PATH-resolved 'python3' after sourcing setup.sh so LCG PYTHONHOME matches the interpreter."""
    if base_run is not None or overlay_run is not None:
        return "python3"
    return sys.executable


def build_chained_env_shell_command(
    base_run: Path | None,
    overlay_run: Path | None,
    inner_cmd: Sequence[str],
) -> str:
    """Build a bash command chaining base Calypso and optional WorkDir overlay setup.sh."""
    parts: list[str] = [
        "set -e",
        "unset Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP",
        "unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP",
        "unset Calypso_DIR WorkDir_DIR",
        "set --",
    ]
    if base_run is not None:
        parts.append(f"source {shlex.quote(str(Path(base_run) / 'setup.sh'))}")
    if overlay_run is not None:
        parts.append(f"source {shlex.quote(str(Path(overlay_run) / 'setup.sh'))}")
    quoted_cmd = " ".join(shlex.quote(str(tok)) for tok in inner_cmd)
    parts.append(f"exec {quoted_cmd}")
    return " && ".join(parts)


def load_acts_material_json(path: Path | str) -> dict[str, Any]:
    """Load an ACTS material map JSON (plain `.json` or gzipped `.json.gz`)."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"ACTS material map not found: '{p}'")
    opener = gzip.open if p.name.endswith(".gz") else open
    with opener(p, "rt", encoding="utf-8") as fin:
        return json.load(fin)


def decode_bin_utility_transform(
    bin_utility: Mapping[str, Any],
) -> tuple[tuple[tuple[float, float, float], ...], tuple[float, float, float]]:
    """Decode ACTS JSON `binUtility.transform` into row-major 3x3 rotation R and translation t [mm]."""
    trf = bin_utility.get("transform") or {}
    rot_flat = trf.get("rotation")
    if rot_flat is None:
        r_mat = (
            (1.0, 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, 1.0),
        )
    else:
        if len(rot_flat) != 9:
            raise ValueError(f"Expected 9-element rotation array, got {len(rot_flat)}")
        vals = [float(x) for x in rot_flat]
        r_mat = (
            (vals[0], vals[1], vals[2]),
            (vals[3], vals[4], vals[5]),
            (vals[6], vals[7], vals[8]),
        )
    trans = trf.get("translation")
    if trans is None:
        t_vec = (0.0, 0.0, 0.0)
    else:
        if len(trans) != 3:
            raise ValueError(f"Expected 3-element translation array, got {len(trans)}")
        t_vec = (float(trans[0]), float(trans[1]), float(trans[2]))
    return r_mat, t_vec


def apply_inverse_rigid_transform(
    r_mat: Sequence[Sequence[float]],
    t_vec: Sequence[float],
    pos_global: Sequence[float],
) -> tuple[float, float, float]:
    """Compute local position = R^T * (pos_global - t_vec) for orthogonal transform (R, t)."""
    dx = float(pos_global[0]) - float(t_vec[0])
    dy = float(pos_global[1]) - float(t_vec[1])
    dz = float(pos_global[2]) - float(t_vec[2])
    lx = float(r_mat[0][0]) * dx + float(r_mat[1][0]) * dy + float(r_mat[2][0]) * dz
    ly = float(r_mat[0][1]) * dx + float(r_mat[1][1]) * dy + float(r_mat[2][1]) * dz
    lz = float(r_mat[0][2]) * dx + float(r_mat[1][2]) * dy + float(r_mat[2][2]) * dz
    return (lx, ly, lz)


def search_equidistant_bin_acts_f32(
    value_f64: float,
    min_val: float,
    max_val: float,
    n_bins: int,
    option: str = "open",
) -> int:
    """Exact mirror of `Acts::BinningData::searchEquidistantWithBoundary` in float32."""
    if n_bins <= 0:
        raise ValueError(f"n_bins must be positive, got {n_bins}")
    val_f = _f32(value_f64)
    min_f = _f32(min_val)
    max_f = _f32(max_val)
    step_f = _f32(_f32(max_f - min_f) / _f32(float(n_bins)))
    raw_bin = int(_f32(_f32(val_f - min_f) / step_f))
    if option == "closed":
        if val_f < min_f:
            return n_bins - 1
        if val_f > max_f:
            return 0
    if raw_bin < 0:
        return 0 if option == "open" else (n_bins - 1)
    if raw_bin <= n_bins - 1:
        return raw_bin
    return (n_bins - 1) if option == "open" else 0


def _binning_value_from_local(local_pos: Sequence[float], axis_name: str) -> float:
    """Mirror `Acts::BinningData::value(const Vector3&)` for Cartesian/cylindrical axes."""
    x, y, z = float(local_pos[0]), float(local_pos[1]), float(local_pos[2])
    if axis_name == "binX":
        return x
    if axis_name == "binY":
        return y
    if axis_name == "binZ":
        return z
    if axis_name == "binR":
        return math.hypot(x, y)
    if axis_name == "binPhi":
        return math.atan2(y, x)
    raise ValueError(f"Unsupported ACTS binning axis '{axis_name}'")


def lookup_json_surface_material(
    surface_entry: Mapping[str, Any],
    pos_active_mm: Sequence[float],
) -> dict[str, Any]:
    """Decode an ACTS JSON surface material entry at global active-frame point `pos_active_mm`."""
    mat = surface_entry["value"]["material"]
    bin_utility = mat["binUtility"]
    binning_data = bin_utility["binningdata"]
    data = mat["data"]

    r_mat, t_vec = decode_bin_utility_transform(bin_utility)
    local_pos = apply_inverse_rigid_transform(r_mat, t_vec, pos_active_mm)

    bins: list[int] = [0, 0]
    for idx, bd in enumerate(binning_data[:2]):
        if bd.get("type", "equidistant") != "equidistant":
            raise ValueError(f"Unsupported ACTS binning type '{bd.get('type')}'")
        coord = _binning_value_from_local(local_pos, str(bd["value"]))
        bins[idx] = search_equidistant_bin_acts_f32(
            coord,
            float(bd["min"]),
            float(bd["max"]),
            int(bd["bins"]),
            option=str(bd.get("option", "open")),
        )

    bin0, bin1 = bins[0], bins[1]
    # ACTS BinnedSurfaceMaterial stores m_fullMaterial[bin1][bin0]
    cell = data[bin1][bin0]
    raw_mat = cell.get("material")
    raw_t = float(cell.get("thickness", 0.0))

    if raw_mat is None or raw_t <= 0.0 or float(raw_mat[0]) <= 0.0:
        return {
            "bin0": bin0,
            "bin1": bin1,
            "local_mm": [local_pos[0], local_pos[1], local_pos[2]],
            "thickness_mm": 0.0,
            "X0_mm": None,
            "L0_mm": None,
            "Ar": 0.0,
            "Z": 0.0,
            "molar_rho": 0.0,
            "t_over_X0": 0.0,
            "t_over_X0_f64": 0.0,
            "is_vacuum": True,
        }

    x0_f64 = float(raw_mat[0])
    t_f32 = _f32(raw_t)
    x0_f32 = _f32(x0_f64)
    l0_f32 = _f32(float(raw_mat[1])) if len(raw_mat) > 1 else None
    ar_f32 = _f32(float(raw_mat[2])) if len(raw_mat) > 2 else 0.0
    z_f32 = _f32(float(raw_mat[3])) if len(raw_mat) > 3 else 0.0
    molar_rho_f32 = _f32(float(raw_mat[4])) if len(raw_mat) > 4 else 0.0
    # Acts::MaterialSlab stores float32 thickness, float32 X0, and float32 thicknessInX0 = t / X0.
    t_over_x0_f32 = _f32(t_f32 / x0_f32)
    return {
        "bin0": bin0,
        "bin1": bin1,
        "local_mm": [local_pos[0], local_pos[1], local_pos[2]],
        "thickness_mm": t_f32,
        "X0_mm": x0_f32,
        "L0_mm": l0_f32,
        "Ar": ar_f32,
        "Z": z_f32,
        "molar_rho": molar_rho_f32,
        "t_over_X0": t_over_x0_f32,
        "t_over_X0_f64": raw_t / x0_f64,
        "is_vacuum": False,
    }


def _surface_entry_key(entry: Mapping[str, Any]) -> tuple[int, int, int]:
    return (
        int(entry.get("volume", 0)),
        int(entry.get("layer", 0)),
        int(entry.get("approach", 0)),
    )


def _surface_entry_key4(entry: Mapping[str, Any]) -> tuple[int, int, int, int]:
    return (
        int(entry.get("volume", 0)),
        int(entry.get("layer", 0)),
        int(entry.get("approach", 0)),
        int(entry.get("sensitive", 0)),
    )


def _report_surface_key4(srf: Mapping[str, Any]) -> tuple[int, int, int, int]:
    return (
        int(srf["volume_id"]),
        int(srf["layer_id"]),
        int(srf["approach_id"]),
        int(srf.get("sensitive_id", 0)),
    )


def _json_surface_has_nonzero_material(entry: Mapping[str, Any]) -> bool:
    mat = entry.get("value", {}).get("material")
    if not isinstance(mat, Mapping):
        return False
    data = mat.get("data")
    if not isinstance(data, list):
        return False
    for row in data:
        if not isinstance(row, list):
            continue
        for cell in row:
            if not isinstance(cell, Mapping):
                continue
            raw_mat = cell.get("material")
            raw_t = float(cell.get("thickness", 0.0))
            if raw_mat and raw_t > 0.0 and float(raw_mat[0]) > 0.0:
                return True
    return False


def verify_pb_surface_slab(
    surfaces: Sequence[Mapping[str, Any]],
    *,
    expected_z_f_mm: float = EXPECTED_PB_Z_F_MM,
    expected_thickness_mm: float = EXPECTED_PB_THICKNESS_MM,
    expected_material: Sequence[float] = EXPECTED_PB_MATERIAL,
    z_tol_mm: float = 0.05,
    rel_tol: float = 1e-4,
) -> dict[str, Any]:
    """Verify VetoRadiator Pb surface vol=9|lay=2|app=0|sen=1 at z_F=-1694.65 mm."""
    exp_x0, exp_l0, exp_ar, exp_z, exp_rho = [float(v) for v in expected_material]
    exp_tx0 = float(expected_thickness_mm) / exp_x0
    pb_srf: Mapping[str, Any] | None = None
    for srf in surfaces:
        if _report_surface_key4(srf) == PB_SURFACE_KEY:
            pb_srf = srf
            break

    errors: list[str] = []
    if pb_srf is None:
        return {
            "passed": False,
            "surface_key": list(PB_SURFACE_KEY),
            "expected_z_F_mm": expected_z_f_mm,
            "observed_z_F_mm": None,
            "n_points_checked": 0,
            "errors": [f"Pb surface {PB_SURFACE_KEY} not found in native material check"],
        }

    obs_z = float(pb_srf["z_F_mm"])
    if (not math.isfinite(obs_z)) or abs(obs_z - expected_z_f_mm) > z_tol_mm:
        errors.append(
            f"Pb z_F_mm={obs_z:.4f} differs from expected {expected_z_f_mm:.2f} by "
            f"{abs(obs_z - expected_z_f_mm):.4f} mm (> {z_tol_mm} mm)"
        )

    pts = pb_srf.get("points") or []
    if len(pts) != len(MATERIAL_TEST_GRID_XY_F_MM):
        errors.append(
            f"Pb surface expected {len(MATERIAL_TEST_GRID_XY_F_MM)} points, got {len(pts)}"
        )

    observed_slab: list[float | None] = [None, None, None, None, None]
    observed_thickness: float | None = None
    observed_tx0: float | None = None
    max_rel_errs = {"X0": 0.0, "L0": 0.0, "Ar": 0.0, "Z": 0.0, "molar_rho": 0.0, "t_over_X0": 0.0}

    for idx, pt in enumerate(pts):
        t_val = float(pt.get("native_thickness_mm", 0.0))
        x0_val = pt.get("native_X0_mm")
        tx0_val = float(pt.get("native_t_over_X0", 0.0))
        l0_val = pt.get("native_L0_mm")
        ar_val = pt.get("native_Ar")
        z_val = pt.get("native_Z")
        rho_val = pt.get("native_molar_rho")

        if idx == 0:
            observed_thickness = t_val
            observed_tx0 = tx0_val
            observed_slab = [
                float(x0_val) if x0_val is not None else None,
                float(l0_val) if l0_val is not None else None,
                float(ar_val) if ar_val is not None else None,
                float(z_val) if z_val is not None else None,
                float(rho_val) if rho_val is not None else None,
            ]

        if (not math.isfinite(t_val)) or abs(t_val - expected_thickness_mm) > 1e-3:
            errors.append(f"Pb pt[{idx}] thickness_mm={t_val} != {expected_thickness_mm}")
            continue
        if x0_val is None or (not math.isfinite(float(x0_val))) or float(x0_val) <= 0.0:
            errors.append(f"Pb pt[{idx}] missing/invalid X0_mm={x0_val!r}")
            continue
        if not math.isfinite(tx0_val):
            errors.append(f"Pb pt[{idx}] non-finite t/X0={tx0_val!r}")
            continue

        rel_x0 = abs(float(x0_val) - exp_x0) / exp_x0
        rel_tx0 = abs(tx0_val - exp_tx0) / exp_tx0
        max_rel_errs["X0"] = max(max_rel_errs["X0"], rel_x0)
        max_rel_errs["t_over_X0"] = max(max_rel_errs["t_over_X0"], rel_tx0)
        if rel_x0 > rel_tol:
            errors.append(f"Pb pt[{idx}] X0_mm={float(x0_val)} deviates from {exp_x0} (rel={rel_x0:.3e})")
        if rel_tx0 > rel_tol:
            errors.append(f"Pb pt[{idx}] t/X0={tx0_val} deviates from {exp_tx0} (rel={rel_tx0:.3e})")

        for name, val, exp in (
            ("L0", l0_val, exp_l0),
            ("Ar", ar_val, exp_ar),
            ("Z", z_val, exp_z),
            ("molar_rho", rho_val, exp_rho),
        ):
            if val is None or not math.isfinite(float(val)):
                errors.append(f"Pb pt[{idx}] missing/non-finite native_{name} for full Pb slab verification")
                continue
            rel = abs(float(val) - exp) / exp
            max_rel_errs[name] = max(max_rel_errs[name], rel)
            if rel > rel_tol:
                errors.append(
                    f"Pb pt[{idx}] {name}={float(val)} deviates from {exp} (rel={rel:.3e})"
                )

    return {
        "passed": len(errors) == 0 and len(pts) == len(MATERIAL_TEST_GRID_XY_F_MM),
        "surface_key": list(PB_SURFACE_KEY),
        "expected_z_F_mm": expected_z_f_mm,
        "observed_z_F_mm": obs_z,
        "expected_thickness_mm": expected_thickness_mm,
        "observed_thickness_mm": observed_thickness,
        "expected_material": [exp_x0, exp_l0, exp_ar, exp_z, exp_rho],
        "observed_material": observed_slab,
        "expected_t_over_X0": exp_tx0,
        "observed_t_over_X0": observed_tx0,
        "max_rel_errors": max_rel_errs,
        "n_points_checked": len(pts),
        "errors": errors[:20],
    }


def compare_reference_station_slabs(
    surfaces: Sequence[Mapping[str, Any]],
    reference_check_doc: Mapping[str, Any],
    *,
    volumes: Sequence[int] = REFERENCE_S1_S3_VOLUMES,
) -> dict[str, Any]:
    """Assert exact bit-identity (0.0 diff) on S1-S3 approach surfaces vs a reference check JSON."""
    vol_set = {int(v) for v in volumes}
    ref_by_key: dict[tuple[int, int, int, int], Mapping[str, Any]] = {}
    for srf in reference_check_doc.get("surfaces", []):
        k4 = _report_surface_key4(srf)
        if k4[0] in vol_set and k4[2] == 1 and k4[3] == 0:
            ref_by_key[k4] = srf

    cur_by_key: dict[tuple[int, int, int, int], Mapping[str, Any]] = {}
    for srf in surfaces:
        k4 = _report_surface_key4(srf)
        if k4[0] in vol_set and k4[2] == 1 and k4[3] == 0:
            cur_by_key[k4] = srf

    expected_keys = {(vol, lay, 1, 0) for vol in vol_set for lay in (2, 4, 6)}
    errors: list[str] = []
    if set(ref_by_key.keys()) != expected_keys:
        errors.append(
            f"Reference check JSON S1-S3 surfaces mismatch: got {sorted(ref_by_key.keys())}, "
            f"expected {sorted(expected_keys)}"
        )
    if set(cur_by_key.keys()) != expected_keys:
        errors.append(
            f"Current check S1-S3 surfaces mismatch: got {sorted(cur_by_key.keys())}, "
            f"expected {sorted(expected_keys)}"
        )

    n_pts_checked = 0
    n_bin_mismatches = 0
    n_slab_mismatches = 0
    max_diff_tx0 = 0.0
    max_diff_thick = 0.0

    for k4 in sorted(expected_keys & set(ref_by_key.keys()) & set(cur_by_key.keys())):
        ref_pts = {
            (round(float(p["x_F_mm"]), 6), round(float(p["y_F_mm"]), 6)): p
            for p in ref_by_key[k4].get("points", [])
        }
        cur_pts = {
            (round(float(p["x_F_mm"]), 6), round(float(p["y_F_mm"]), 6)): p
            for p in cur_by_key[k4].get("points", [])
        }
        if set(ref_pts.keys()) != set(cur_pts.keys()):
            errors.append(f"Surface {k4} grid point coordinates differ from reference")
            continue
        for xy_key in sorted(cur_pts.keys()):
            rp = ref_pts[xy_key]
            cp = cur_pts[xy_key]
            n_pts_checked += 1
            if (int(cp["native_bin0"]), int(cp["native_bin1"])) != (
                int(rp["native_bin0"]),
                int(rp["native_bin1"]),
            ):
                n_bin_mismatches += 1
                errors.append(f"Surface {k4} pt {xy_key} bin mismatch vs reference")
            d_tx0 = abs(float(cp["native_t_over_X0"]) - float(rp["native_t_over_X0"]))
            d_thk = abs(float(cp["native_thickness_mm"]) - float(rp["native_thickness_mm"]))
            max_diff_tx0 = max(max_diff_tx0, d_tx0)
            max_diff_thick = max(max_diff_thick, d_thk)
            c_x0 = cp.get("native_X0_mm")
            r_x0 = rp.get("native_X0_mm")
            x0_mismatch = (c_x0 is None) != (r_x0 is None) or (
                c_x0 is not None and r_x0 is not None and float(c_x0) != float(r_x0)
            )
            if d_tx0 != 0.0 or d_thk != 0.0 or x0_mismatch:
                n_slab_mismatches += 1
                errors.append(
                    f"Surface {k4} pt {xy_key} non-identical slab vs reference "
                    f"(d_tx0={d_tx0:.3e}, d_thk={d_thk:.3e})"
                )

    passed = (
        len(errors) == 0
        and n_pts_checked == len(expected_keys) * len(MATERIAL_TEST_GRID_XY_F_MM)
        and n_bin_mismatches == 0
        and n_slab_mismatches == 0
        and max_diff_tx0 == 0.0
        and max_diff_thick == 0.0
    )
    return {
        "passed": passed,
        "volumes_checked": sorted(vol_set),
        "n_surfaces_checked": len(expected_keys & set(ref_by_key.keys()) & set(cur_by_key.keys())),
        "n_points_checked": n_pts_checked,
        "n_bin_mismatches": n_bin_mismatches,
        "n_slab_mismatches": n_slab_mismatches,
        "max_abs_diff_t_over_X0": max_diff_tx0,
        "max_abs_diff_thickness_mm": max_diff_thick,
        "errors": errors[:20],
    }


def compare_complete_all_surfaces(
    surfaces: Sequence[Mapping[str, Any]],
    reference_check_doc: Mapping[str, Any],
) -> dict[str, Any]:
    """Assert exact 0.0 rotated-vs-unrotated slab difference across all 24 non-zero surfaces."""
    expected_keys = set(EXPECTED_COMPLETE_ALL_NONZERO_SURFACES)
    ref_by_key = {
        _report_surface_key4(srf): srf
        for srf in reference_check_doc.get("surfaces", [])
        if _report_surface_key4(srf) in expected_keys
    }
    cur_by_key = {
        _report_surface_key4(srf): srf
        for srf in surfaces
        if _report_surface_key4(srf) in expected_keys
    }

    errors: list[str] = []
    if set(ref_by_key.keys()) != expected_keys:
        errors.append(
            f"Reference check JSON 24-surface mismatch: got {len(ref_by_key)}, expected {len(expected_keys)}"
        )
    if set(cur_by_key.keys()) != expected_keys:
        errors.append(
            f"Current check 24-surface mismatch: got {len(cur_by_key)}, expected {len(expected_keys)}"
        )

    n_pts_checked = 0
    n_bin_mismatches = 0
    n_slab_mismatches = 0
    max_diff_tx0 = 0.0
    max_diff_thick = 0.0

    for k4 in sorted(expected_keys & set(ref_by_key.keys()) & set(cur_by_key.keys())):
        ref_pts = {
            (round(float(p["x_F_mm"]), 6), round(float(p["y_F_mm"]), 6)): p
            for p in ref_by_key[k4].get("points", [])
        }
        cur_pts = {
            (round(float(p["x_F_mm"]), 6), round(float(p["y_F_mm"]), 6)): p
            for p in cur_by_key[k4].get("points", [])
        }
        if set(ref_pts.keys()) != set(cur_pts.keys()):
            errors.append(f"Surface {k4} grid point coordinates differ from reference")
            continue
        for xy_key in sorted(cur_pts.keys()):
            rp = ref_pts[xy_key]
            cp = cur_pts[xy_key]
            n_pts_checked += 1
            if (int(cp["native_bin0"]), int(cp["native_bin1"])) != (
                int(rp["native_bin0"]),
                int(rp["native_bin1"]),
            ):
                n_bin_mismatches += 1
                errors.append(f"Surface {k4} pt {xy_key} bin mismatch vs reference")
            d_tx0 = abs(float(cp["native_t_over_X0"]) - float(rp["native_t_over_X0"]))
            d_thk = abs(float(cp["native_thickness_mm"]) - float(rp["native_thickness_mm"]))
            max_diff_tx0 = max(max_diff_tx0, d_tx0)
            max_diff_thick = max(max_diff_thick, d_thk)
            c_x0 = cp.get("native_X0_mm")
            r_x0 = rp.get("native_X0_mm")
            x0_mismatch = (c_x0 is None) != (r_x0 is None) or (
                c_x0 is not None and r_x0 is not None and float(c_x0) != float(r_x0)
            )
            if d_tx0 != 0.0 or d_thk != 0.0 or x0_mismatch:
                n_slab_mismatches += 1
                errors.append(
                    f"Surface {k4} pt {xy_key} non-identical slab vs reference "
                    f"(d_tx0={d_tx0:.3e}, d_thk={d_thk:.3e})"
                )

    passed = (
        len(errors) == 0
        and n_pts_checked == len(expected_keys) * len(MATERIAL_TEST_GRID_XY_F_MM)
        and n_bin_mismatches == 0
        and n_slab_mismatches == 0
        and max_diff_tx0 == 0.0
        and max_diff_thick == 0.0
    )
    return {
        "passed": passed,
        "n_surfaces_checked": len(expected_keys & set(ref_by_key.keys()) & set(cur_by_key.keys())),
        "n_points_checked": n_pts_checked,
        "n_bin_mismatches": n_bin_mismatches,
        "n_slab_mismatches": n_slab_mismatches,
        "max_abs_diff_t_over_X0": max_diff_tx0,
        "max_abs_diff_thickness_mm": max_diff_thick,
        "errors": errors[:20],
    }


def verify_bounds_probes(
    bounds_probe_results: Sequence[Mapping[str, Any]],
    *,
    expected_probes: Sequence[Mapping[str, Any]] = COMPLETE_BOUNDS_PROBES,
) -> dict[str, Any]:
    """Verify native ACTS Surface::isOnSurface bounds probes on Trigger & Dipole surfaces."""
    by_label = {str(p.get("label", "")): p for p in bounds_probe_results}
    errors: list[str] = []
    n_passed = 0
    for exp in expected_probes:
        label = str(exp["label"])
        obs = by_label.get(label)
        if obs is None:
            errors.append(f"Missing bounds probe result '{label}'")
            continue
        if not obs.get("surface_found", False):
            errors.append(f"Bounds probe '{label}' surface not found")
            continue
        exp_in = bool(exp["expected_inside"])
        obs_in = bool(obs.get("observed_inside"))
        if obs_in != exp_in or not obs.get("passed", False):
            errors.append(
                f"Bounds probe '{label}' failed: observed_inside={obs_in}, expected={exp_in}"
            )
            continue
        n_passed += 1

    passed = len(errors) == 0 and n_passed == len(expected_probes)
    return {
        "passed": passed,
        "n_expected_probes": len(expected_probes),
        "n_evaluated_probes": len(bounds_probe_results),
        "n_passed_probes": n_passed,
        "n_failed_probes": len(expected_probes) - n_passed,
        "probes": [dict(p) for p in bounds_probe_results],
        "errors": errors[:20],
    }


def verify_no_sct_yoke_chimeras(
    surfaces: Sequence[Mapping[str, Any]],
    *,
    material_json_doc: Mapping[str, Any] | None = None,
    max_tx0_threshold: float = MAX_SCT_TX0_CHIMERA_THRESHOLD,
) -> dict[str, Any]:
    """Assert 0 NdFeB yoke chimeras (max t/X0 < 0.25) across all 12 SCT/IFT surfaces."""
    expected_sct = {(v, l, a, 0) for (v, l, a) in EXPECTED_APPROACH_SURFACES}
    sct_by_key = {
        _report_surface_key4(srf): srf
        for srf in surfaces
        if _report_surface_key4(srf) in expected_sct
    }

    errors: list[str] = []
    if set(sct_by_key.keys()) != expected_sct:
        errors.append(
            f"SCT/IFT surfaces mismatch for chimera check: got {len(sct_by_key)}, expected {len(expected_sct)}"
        )

    max_grid_tx0 = 0.0
    max_full_native_tx0: float | None = None
    max_full_json_tx0: float | None = None
    n_chimera_bins = 0

    for k4 in sorted(sct_by_key.keys()):
        srf = sct_by_key[k4]
        for pt in srf.get("points", []):
            tx0 = float(pt.get("native_t_over_X0", 0.0))
            max_grid_tx0 = max(max_grid_tx0, tx0)
            if (not math.isfinite(tx0)) or tx0 >= max_tx0_threshold:
                n_chimera_bins += 1
                errors.append(
                    f"SCT {k4} test pt ({pt.get('x_F_mm')}, {pt.get('y_F_mm')}) t/X0={tx0:.4f} >= {max_tx0_threshold}"
                )
        full_nat = srf.get("native_full_grid_max_t_over_X0")
        if full_nat is not None:
            fval = float(full_nat)
            max_full_native_tx0 = fval if max_full_native_tx0 is None else max(max_full_native_tx0, fval)
            if (not math.isfinite(fval)) or fval >= max_tx0_threshold:
                n_chimera_bins += 1
                errors.append(
                    f"SCT {k4} native full-grid max t/X0={fval:.4f} >= {max_tx0_threshold}"
                )

    if material_json_doc is not None:
        json_sct_seen: set[tuple[int, int, int, int]] = set()
        max_json_val = 0.0
        for entry in material_json_doc.get("Surfaces", {}).get("entries", []):
            k4 = _surface_entry_key4(entry)
            if k4 not in expected_sct:
                continue
            json_sct_seen.add(k4)
            data = entry.get("value", {}).get("material", {}).get("data", [])
            for iy, row in enumerate(data):
                for ix, cell in enumerate(row):
                    raw_mat = cell.get("material")
                    raw_t = float(cell.get("thickness", 0.0))
                    if raw_mat and raw_t > 0.0 and float(raw_mat[0]) > 0.0:
                        tx0 = raw_t / float(raw_mat[0])
                        max_json_val = max(max_json_val, tx0)
                        if tx0 >= max_tx0_threshold:
                            n_chimera_bins += 1
                            if len(errors) < 20:
                                errors.append(
                                    f"SCT {k4} JSON bin ({ix},{iy}) t/X0={tx0:.4f} >= {max_tx0_threshold}"
                                )
        if json_sct_seen != expected_sct:
            errors.append(
                f"Material JSON missing SCT surfaces for chimera check: got {len(json_sct_seen)}/12"
            )
        max_full_json_tx0 = max_json_val

    overall_max = max(
        v
        for v in (max_grid_tx0, max_full_native_tx0, max_full_json_tx0)
        if v is not None
    )
    passed = (
        len(errors) == 0
        and len(sct_by_key) == len(expected_sct)
        and n_chimera_bins == 0
        and overall_max < max_tx0_threshold
    )
    return {
        "passed": passed,
        "threshold_t_over_X0": float(max_tx0_threshold),
        "n_sct_surfaces_checked": len(sct_by_key),
        "max_sct_grid_t_over_X0": max_grid_tx0,
        "max_sct_full_native_t_over_X0": max_full_native_tx0,
        "max_sct_full_json_t_over_X0": max_full_json_tx0,
        "max_sct_t_over_X0": overall_max,
        "n_chimera_bins": n_chimera_bins,
        "errors": errors[:20],
    }


def build_material_native_check(
    native_surfaces: Sequence[Mapping[str, Any]],
    material_json_doc: Mapping[str, Any],
    *,
    geometry: str,
    conditions: str,
    calypso_git_sha: str,
    geometry_rotation: bool,
    material_map_path: str,
    material_map_frame: str,
    source_material_map_path: str | None = None,
    tol: float = 1e-6,
    loaded_libs: Sequence[str] | None = None,
    include_passive_surfaces: bool = False,
    complete_fasernu04: bool = False,
    bounds_probe_results: Sequence[Mapping[str, Any]] | None = None,
    reference_check_doc: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Compare live native ACTS surface material lookups against standalone Python JSON decoding."""
    include_passive = bool(include_passive_surfaces or complete_fasernu04)
    json_by_key: dict[tuple[int, int, int, int], Mapping[str, Any]] = {}
    for entry in material_json_doc.get("Surfaces", {}).get("entries", []):
        key4 = _surface_entry_key4(entry)
        if key4[2] == 1:
            json_by_key[key4] = entry
        elif (
            include_passive
            and key4[2] == 0
            and int(entry.get("boundary", 0)) == 0
            and key4[3] >= 1
        ):
            if _json_surface_has_nonzero_material(entry):
                json_by_key[key4] = entry

    surface_reports: list[dict[str, Any]] = []
    global_max_diff_tx0 = 0.0
    global_max_diff_thick = 0.0
    total_checks = 0
    total_bin_matches = 0
    all_passed = True

    sorted_native = sorted(native_surfaces, key=lambda s: float(s["z_F_mm"]))
    for srf in sorted_native:
        key4 = _report_surface_key4(srf)
        if key4 not in json_by_key:
            raise KeyError(
                f"Material surface (vol={key4[0]}, lay={key4[1]}, app={key4[2]}, sen={key4[3]}) "
                f"not found in material JSON '{material_map_path}'."
            )
        json_entry = json_by_key[key4]
        json_bu = json_entry["value"]["material"]["binUtility"]
        json_r_mat, json_t_vec = decode_bin_utility_transform(json_bu)
        json_r_flat = [
            json_r_mat[0][0], json_r_mat[0][1], json_r_mat[0][2],
            json_r_mat[1][0], json_r_mat[1][1], json_r_mat[1][2],
            json_r_mat[2][0], json_r_mat[2][1], json_r_mat[2][2],
        ]
        native_bu_rot = [float(x) for x in srf["native_bin_utility_transform"]["rotation_rowmajor"]]
        native_bu_trans = [float(x) for x in srf["native_bin_utility_transform"]["translation_mm"]]
        max_rot_diff = max(abs(a - b) for a, b in zip(native_bu_rot, json_r_flat))
        max_trans_diff = max(abs(a - b) for a, b in zip(native_bu_trans, json_t_vec))

        point_rows: list[dict[str, Any]] = []
        srf_max_diff_tx0 = 0.0
        srf_bin_matches = 0
        for pt in srf["points"]:
            pos_active = [float(v) for v in pt["pos_active_mm"]]
            decoded = lookup_json_surface_material(json_entry, pos_active)
            native_bin0 = int(pt["native_bin0"])
            native_bin1 = int(pt["native_bin1"])
            bin_match = (native_bin0 == decoded["bin0"]) and (native_bin1 == decoded["bin1"])

            native_tx0 = float(pt["native_t_over_X0"])
            json_tx0 = float(decoded["t_over_X0"])
            abs_diff_tx0 = abs(native_tx0 - json_tx0)
            abs_diff_thick = abs(float(pt["native_thickness_mm"]) - float(decoded["thickness_mm"]))

            srf_max_diff_tx0 = max(srf_max_diff_tx0, abs_diff_tx0)
            global_max_diff_tx0 = max(global_max_diff_tx0, abs_diff_tx0)
            global_max_diff_thick = max(global_max_diff_thick, abs_diff_thick)
            total_checks += 1
            if bin_match:
                srf_bin_matches += 1
                total_bin_matches += 1

            row: dict[str, Any] = {
                "x_F_mm": float(pt["x_F_mm"]),
                "y_F_mm": float(pt["y_F_mm"]),
                "z_F_mm": float(pt["z_F_mm"]),
                "pos_active_mm": pos_active,
                "native_local_mm": [float(v) for v in pt["native_local_mm"]],
                "json_local_mm": decoded["local_mm"],
                "native_bin0": native_bin0,
                "native_bin1": native_bin1,
                "json_bin0": decoded["bin0"],
                "json_bin1": decoded["bin1"],
                "bin_match": bin_match,
                "native_thickness_mm": float(pt["native_thickness_mm"]),
                "native_X0_mm": pt["native_X0_mm"],
                "native_t_over_X0": native_tx0,
                "json_thickness_mm": decoded["thickness_mm"],
                "json_X0_mm": decoded["X0_mm"],
                "json_L0_mm": decoded["L0_mm"],
                "json_Ar": decoded["Ar"],
                "json_Z": decoded["Z"],
                "json_molar_rho": decoded["molar_rho"],
                "json_t_over_X0": json_tx0,
                "json_t_over_X0_f64": decoded["t_over_X0_f64"],
                "abs_diff_t_over_X0": abs_diff_tx0,
            }
            for opt_key in ("native_L0_mm", "native_Ar", "native_Z", "native_molar_rho"):
                if opt_key in pt:
                    row[opt_key] = pt[opt_key]
            point_rows.append(row)

        n_pts = len(point_rows)
        srf_parity = (srf_bin_matches / n_pts) if n_pts > 0 else 0.0
        srf_passed = (
            (n_pts > 0)
            and (srf_bin_matches == n_pts)
            and (srf_max_diff_tx0 < tol)
            and (max_rot_diff < 1e-6)
            and (max_trans_diff < 1e-3)
        )
        if not srf_passed:
            all_passed = False

        srf_report: dict[str, Any] = {
            "volume_id": key4[0],
            "layer_id": key4[1],
            "approach_id": key4[2],
            "sensitive_id": key4[3],
            "surface_kind": "passive" if (key4[2] == 0 and key4[3] >= 1) else "approach",
            "z_F_mm": float(srf["z_F_mm"]),
            "native_surface_transform": srf["native_surface_transform"],
            "native_bin_utility_transform": srf["native_bin_utility_transform"],
            "json_bin_utility_transform": {
                "rotation_rowmajor": json_r_flat,
                "translation_mm": [json_t_vec[0], json_t_vec[1], json_t_vec[2]],
            },
            "max_transform_rot_diff": max_rot_diff,
            "max_transform_trans_diff_mm": max_trans_diff,
            "max_abs_diff_t_over_X0": srf_max_diff_tx0,
            "bin_index_parity_fraction": srf_parity,
            "n_bin_index_mismatches": n_pts - srf_bin_matches,
            "passed": srf_passed,
            "points": point_rows,
        }
        if "native_full_grid_max_t_over_X0" in srf:
            srf_report["native_full_grid_max_t_over_X0"] = float(
                srf["native_full_grid_max_t_over_X0"]
            )
        surface_reports.append(srf_report)

    if complete_fasernu04:
        expected_n_surfaces = len(EXPECTED_COMPLETE_ALL_NONZERO_SURFACES)
    elif include_passive:
        expected_n_surfaces = len(EXPECTED_ALL_NONZERO_SURFACES)
    else:
        expected_n_surfaces = len(EXPECTED_APPROACH_SURFACES)
    n_surfaces = len(surface_reports)
    n_pts_per_srf = len(surface_reports[0]["points"]) if surface_reports else 0
    parity_frac = (total_bin_matches / total_checks) if total_checks > 0 else 0.0

    pb_check: dict[str, Any] | None = None
    if include_passive:
        pb_check = verify_pb_surface_slab(surface_reports)
        if not pb_check["passed"]:
            all_passed = False

    chimera_check: dict[str, Any] | None = None
    bounds_check: dict[str, Any] | None = None
    if complete_fasernu04:
        chimera_check = verify_no_sct_yoke_chimeras(
            surface_reports, material_json_doc=material_json_doc
        )
        if not chimera_check["passed"]:
            all_passed = False
        bounds_check = verify_bounds_probes(bounds_probe_results or [])
        if not bounds_check["passed"]:
            all_passed = False

    ref_comparison: dict[str, Any] | None = None
    ref_complete_comparison: dict[str, Any] | None = None
    if reference_check_doc is not None:
        if complete_fasernu04:
            ref_complete_comparison = compare_complete_all_surfaces(
                surface_reports, reference_check_doc
            )
            if not ref_complete_comparison["passed"]:
                all_passed = False
        else:
            ref_comparison = compare_reference_station_slabs(surface_reports, reference_check_doc)
            if not ref_comparison["passed"]:
                all_passed = False

    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "geometry": geometry,
        "conditions": conditions,
        "calypso_git_sha": calypso_git_sha,
        "geometry_rotation": bool(geometry_rotation),
        "include_passive_surfaces": include_passive,
        "complete_fasernu04": bool(complete_fasernu04),
        "active_frame": "rotated_acts_A_mm" if geometry_rotation else "unrotated_faser_F_mm",
        "test_grid_frame": "physical_faser_F_mm",
        "units": {
            "position": "mm",
            "thickness": "mm",
            "X0": "mm",
            "L0": "mm",
            "molar_rho": "mol/mm^3",
            "t_over_X0": "dimensionless",
        },
        "material_map_path": str(material_map_path),
        "source_material_map_path": str(source_material_map_path or material_map_path),
        "material_map_frame": material_map_frame,
        "tolerance_t_over_X0": float(tol),
        "n_surfaces": n_surfaces,
        "n_points_per_surface": n_pts_per_srf,
        "total_checks": total_checks,
        "max_abs_diff_t_over_X0": global_max_diff_tx0,
        "max_abs_diff_thickness_mm": global_max_diff_thick,
        "bin_index_parity_fraction": parity_frac,
        "n_bin_index_mismatches": total_checks - total_bin_matches,
        "all_surfaces_passed": bool(all_passed and n_surfaces == expected_n_surfaces),
        "loaded_calypso_libraries": list(loaded_libs or []),
        "surfaces": surface_reports,
    }
    if pb_check is not None:
        report["pb_slab_check"] = pb_check
    if chimera_check is not None:
        report["sct_chimera_check"] = chimera_check
    if bounds_check is not None:
        report["bounds_probe_check"] = bounds_check
    if ref_comparison is not None:
        report["reference_s1_s3_comparison"] = ref_comparison
    if ref_complete_comparison is not None:
        report["reference_complete_24_comparison"] = ref_complete_comparison
    return report


def _check_rotation_matrix(rot_flat: Sequence[float], tol: float = 1e-6) -> None:
    if len(rot_flat) != 9:
        raise ValueError(f"Expected 9-element transform_rotation, got {len(rot_flat)}")
    r = [
        [float(rot_flat[0]), float(rot_flat[1]), float(rot_flat[2])],
        [float(rot_flat[3]), float(rot_flat[4]), float(rot_flat[5])],
        [float(rot_flat[6]), float(rot_flat[7]), float(rot_flat[8])],
    ]
    for i in range(3):
        for j in range(3):
            val = sum(r[k][i] * r[k][j] for k in range(3))
            expected = 1.0 if i == j else 0.0
            if abs(val - expected) > tol:
                raise ValueError(
                    f"Non-orthogonal transform_rotation at ({i},{j}): got {val}, expected {expected}"
                )
    det = (
        r[0][0] * (r[1][1] * r[2][2] - r[1][2] * r[2][1])
        - r[0][1] * (r[1][0] * r[2][2] - r[1][2] * r[2][0])
        + r[0][2] * (r[1][0] * r[2][1] - r[1][1] * r[2][0])
    )
    if abs(det - 1.0) > tol:
        raise ValueError(f"transform_rotation determinant is {det}, expected +1.0")


def validate_wafer_geometry(
    doc: Mapping[str, Any],
    *,
    station_tol_mm: float = 0.05,
    ortho_tol: float = 1e-6,
    include_passive_surfaces: bool | None = None,
    complete_fasernu04: bool | None = None,
) -> dict[str, Any]:
    """Validate `wafer_geometry_FASERNU04.json` against Stage 13/14/15 M1 gates."""
    if doc.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"Expected schema_version={SCHEMA_VERSION}, got {doc.get('schema_version')!r}")
    if doc.get("frame") != "physical_faser_F_mm":
        raise ValueError(f"Expected frame='physical_faser_F_mm', got {doc.get('frame')!r}")

    wafers = doc.get("wafers")
    if not isinstance(wafers, list) or len(wafers) != 192 or doc.get("n_wafers") != 192:
        raise ValueError(
            f"Expected n_wafers=192 and 192 wafer records, got n_wafers={doc.get('n_wafers')}, "
            f"len={len(wafers) if isinstance(wafers, list) else type(wafers)}"
        )

    seen_wafer_ids: set[int] = set()
    seen_geoids: set[tuple[int, int, int]] = set()
    seen_logical: set[tuple[int, int, int, int, int]] = set()
    stereo_by_module: dict[tuple[int, int, int, int], dict[int, float]] = {}

    max_unit_err = 0.0
    max_ortho_err = 0.0
    max_stereo_dev = 0.0
    max_bounds_err = 0.0

    for idx, w in enumerate(wafers):
        for key in REQUIRED_WAFER_KEYS:
            if key not in w:
                raise ValueError(f"Wafer index {idx} missing required key '{key}'")

        raw_wafer_id = w["wafer_id"]
        if isinstance(raw_wafer_id, bool) or not isinstance(raw_wafer_id, int):
            raise ValueError(f"Wafer index {idx} invalid integer wafer_id={raw_wafer_id!r}")
        if raw_wafer_id in seen_wafer_ids:
            raise ValueError(f"Duplicate wafer_id {raw_wafer_id}")
        seen_wafer_ids.add(raw_wafer_id)

        geo_key = (int(w["volume_id"]), int(w["layer_id"]), int(w["sensitive_id"]))
        if geo_key in seen_geoids:
            raise ValueError(f"Duplicate ACTS GeometryIdentifier key {geo_key}")
        seen_geoids.add(geo_key)

        logical_key = (
            int(w["station"]),
            int(w["layer"]),
            int(w["row"]),
            int(w["module"]),
            int(w["side"]),
        )
        if logical_key in seen_logical:
            raise ValueError(f"Duplicate logical wafer key {logical_key}")
        seen_logical.add(logical_key)

        phi = w["phiAxis_F"]
        eta = w["etaAxis_F"]
        norm = w["normal_F"]
        center = w["center_F_mm"]
        for label, vec in (("center_F_mm", center), ("phiAxis_F", phi), ("etaAxis_F", eta), ("normal_F", norm)):
            if len(vec) != 3 or not all(math.isfinite(float(x)) for x in vec):
                raise ValueError(f"Wafer {logical_key} invalid 3-vector '{label}': {vec!r}")

        for label, vec in (("phiAxis_F", phi), ("etaAxis_F", eta), ("normal_F", norm)):
            unit_err = abs(_vec_norm(vec) - 1.0)
            max_unit_err = max(max_unit_err, unit_err)
            if unit_err > ortho_tol:
                raise ValueError(f"Wafer {logical_key} {label} not unit length (err={unit_err})")

        for pair_label, v1, v2 in (
            ("phi.eta", phi, eta),
            ("phi.normal", phi, norm),
            ("eta.normal", eta, norm),
        ):
            dot_err = abs(_vec_dot(v1, v2))
            max_ortho_err = max(max_ortho_err, dot_err)
            if dot_err > ortho_tol:
                raise ValueError(f"Wafer {logical_key} {pair_label} non-orthogonal (dot={dot_err})")

        handedness = _vec_dot(_vec_cross(phi, eta), norm)
        if abs(handedness - 1.0) > ortho_tol:
            raise ValueError(
                f"Wafer {logical_key} local basis (phi, eta, normal) not right-handed "
                f"(det={handedness})"
            )

        stereo = float(w["stereo_angle_rad"])
        stereo_calc = compute_stereo_angle_rad(phi)
        if abs(stereo - stereo_calc) > 1e-9:
            raise ValueError(
                f"Wafer {logical_key} stereo_angle_rad={stereo} disagrees with "
                f"atan2(phiAxis_F.x, phiAxis_F.y)={stereo_calc}"
            )
        stereo_dev = abs(abs(stereo) - NOMINAL_STEREO_RAD)
        max_stereo_dev = max(max_stereo_dev, stereo_dev)
        if stereo_dev > STEREO_TOL_RAD:
            raise ValueError(
                f"Wafer {logical_key} |stereo_angle_rad|={abs(stereo):.6f} rad outside "
                f"{NOMINAL_STEREO_RAD:.4f} +/- {STEREO_TOL_RAD:.4f} rad"
            )

        mod_key = (logical_key[0], logical_key[1], logical_key[2], logical_key[3])
        stereo_by_module.setdefault(mod_key, {})[logical_key[4]] = stereo

        for dir_key in ("hitPhiDirection", "hitEtaDirection", "hitDepthDirection"):
            val = float(w[dir_key])
            if val not in (-1.0, 1.0):
                raise ValueError(f"Wafer {logical_key} {dir_key}={val!r} must be +/-1.0")

        width = float(w["width_mm"])
        length = float(w["length_mm"])
        thickness = float(w["thickness_mm"])
        if width <= 0.0 or length <= 0.0 or thickness <= 0.0:
            raise ValueError(
                f"Wafer {logical_key} non-positive dimensions ({width}, {length}, {thickness})"
            )

        xb = w["x_bounds_F_mm"]
        yb = w["y_bounds_F_mm"]
        if len(xb) != 2 or len(yb) != 2:
            raise ValueError(f"Wafer {logical_key} bounds must be 2-element lists")
        if not (float(xb[0]) < float(center[0]) < float(xb[1])):
            raise ValueError(f"Wafer {logical_key} center x={center[0]} outside x_bounds={xb}")
        if not (float(yb[0]) < float(center[1]) < float(yb[1])):
            raise ValueError(f"Wafer {logical_key} center y={center[1]} outside y_bounds={yb}")

        exp_xb, exp_yb = compute_wafer_xy_bounds_f(center, phi, eta, width, length)
        bounds_err = max(
            abs(float(xb[0]) - exp_xb[0]),
            abs(float(xb[1]) - exp_xb[1]),
            abs(float(yb[0]) - exp_yb[0]),
            abs(float(yb[1]) - exp_yb[1]),
        )
        max_bounds_err = max(max_bounds_err, bounds_err)
        if bounds_err > 1e-4:
            raise ValueError(
                f"Wafer {logical_key} bounds mismatch vs 4-corner projection (err={bounds_err} mm)"
            )

    expected_logical = {
        (st, lay, row, mod, side)
        for st in range(4)
        for lay in range(3)
        for row in range(4)
        for mod in (-1, 1)
        for side in (0, 1)
    }
    if seen_logical != expected_logical:
        raise ValueError(
            f"Wafer logical keys mismatch: missing={len(expected_logical - seen_logical)}, "
            f"extra={len(seen_logical - expected_logical)}"
        )

    for mod_key, side_map in stereo_by_module.items():
        if set(side_map.keys()) != {0, 1}:
            raise ValueError(f"Module {mod_key} missing side 0/1 pair: {side_map}")
        s0, s1 = side_map[0], side_map[1]
        if s0 * s1 >= 0.0:
            raise ValueError(
                f"Module {mod_key} side 0 ({s0:.6f}) and side 1 ({s1:.6f}) do not have opposite stereo signs"
            )
        if abs(s0 + s1) > 2.0 * STEREO_TOL_RAD:
            raise ValueError(
                f"Module {mod_key} stereo pair asymmetric: s0={s0:.6f}, s1={s1:.6f}"
            )

    station_centers = compute_station_centers_z_f(wafers)
    for st, expected_z in EXPECTED_STATION_CENTERS_Z_F_MM.items():
        if st not in station_centers:
            raise ValueError(f"Station {st} missing from wafer geometry")
        diff_z = abs(station_centers[st] - expected_z)
        if diff_z > station_tol_mm:
            raise ValueError(
                f"Station {st} center z_F={station_centers[st]:.4f} mm differs from "
                f"nominal {expected_z:.2f} mm by {diff_z:.4f} mm (> {station_tol_mm} mm)"
            )

    use_complete = (
        bool(doc.get("complete_fasernu04", False))
        if complete_fasernu04 is None
        else bool(complete_fasernu04)
    )
    use_passive = (
        bool(doc.get("include_passive_surfaces", False))
        if include_passive_surfaces is None
        else bool(include_passive_surfaces)
    ) or use_complete
    if use_complete:
        expected_mat_keys: set[tuple[int, int, int, int]] = set(
            EXPECTED_COMPLETE_ALL_NONZERO_SURFACES
        )
    elif use_passive:
        expected_mat_keys = set(EXPECTED_ALL_NONZERO_SURFACES)
    else:
        expected_mat_keys = {(v, l, a, 0) for (v, l, a) in EXPECTED_APPROACH_SURFACES}

    mat_layers = doc.get("material_layers")
    if not isinstance(mat_layers, list) or len(mat_layers) != len(expected_mat_keys):
        raise ValueError(
            f"Expected {len(expected_mat_keys)} material_layers, got "
            f"{len(mat_layers) if isinstance(mat_layers, list) else type(mat_layers)}"
        )
    seen_mat_keys: set[tuple[int, int, int, int]] = set()
    prev_z = -math.inf
    for layer in mat_layers:
        for key in REQUIRED_MATERIAL_LAYER_KEYS:
            if key not in layer:
                raise ValueError(f"material_layers entry missing required key '{key}'")
        mkey = _report_surface_key4(layer)
        seen_mat_keys.add(mkey)
        z_mm = float(layer["z_F_mm"])
        if z_mm <= prev_z:
            raise ValueError("material_layers must be strictly ascending in z_F_mm")
        prev_z = z_mm
        _check_rotation_matrix(layer["transform_rotation"], tol=ortho_tol)
        if len(layer["transform_translation"]) != 3:
            raise ValueError("material_layers transform_translation must have length 3")

    if seen_mat_keys != expected_mat_keys:
        raise ValueError(
            f"material_layers keys mismatch: got {sorted(seen_mat_keys)}, "
            f"expected {sorted(expected_mat_keys)}"
        )

    return {
        "n_wafers": len(wafers),
        "n_unique_geoids": len(seen_geoids),
        "n_material_layers": len(mat_layers),
        "station_centers_z_F_mm": station_centers,
        "max_unit_err": max_unit_err,
        "max_ortho_err": max_ortho_err,
        "max_stereo_dev_rad": max_stereo_dev,
        "max_bounds_err_mm": max_bounds_err,
    }


def validate_material_native_check(
    doc: Mapping[str, Any],
    *,
    tol: float = 1e-6,
    include_passive_surfaces: bool | None = None,
    complete_fasernu04: bool | None = None,
) -> dict[str, Any]:
    """Validate `acts_material_native_check.json` against Stage 13/14/15 M1 closure gates."""
    if doc.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"Expected schema_version={SCHEMA_VERSION}, got {doc.get('schema_version')!r}")

    use_complete = (
        bool(doc.get("complete_fasernu04", False))
        if complete_fasernu04 is None
        else bool(complete_fasernu04)
    )
    use_passive = (
        bool(doc.get("include_passive_surfaces", False))
        if include_passive_surfaces is None
        else bool(include_passive_surfaces)
    ) or use_complete
    if use_complete:
        expected_keys: set[tuple[int, int, int, int]] = set(
            EXPECTED_COMPLETE_ALL_NONZERO_SURFACES
        )
    elif use_passive:
        expected_keys = set(EXPECTED_ALL_NONZERO_SURFACES)
    else:
        expected_keys = {(v, l, a, 0) for (v, l, a) in EXPECTED_APPROACH_SURFACES}

    surfaces = doc.get("surfaces")
    if not isinstance(surfaces, list) or len(surfaces) != len(expected_keys):
        raise ValueError(
            f"Expected {len(expected_keys)} material surfaces, got "
            f"{len(surfaces) if isinstance(surfaces, list) else type(surfaces)}"
        )
    if doc.get("n_surfaces") != len(expected_keys):
        raise ValueError(f"n_surfaces mismatch: {doc.get('n_surfaces')}")

    seen_keys: set[tuple[int, int, int, int]] = set()
    max_diff = 0.0
    total_pts = 0
    for srf in surfaces:
        key4 = _report_surface_key4(srf)
        seen_keys.add(key4)
        pts = srf.get("points")
        if not isinstance(pts, list) or len(pts) != len(MATERIAL_TEST_GRID_XY_F_MM):
            raise ValueError(
                f"Surface {key4} expected {len(MATERIAL_TEST_GRID_XY_F_MM)} test points, "
                f"got {len(pts) if isinstance(pts, list) else type(pts)}"
            )
        for pt in pts:
            r_mm = math.hypot(float(pt["x_F_mm"]), float(pt["y_F_mm"]))
            if r_mm > 100.0 + 1e-6:
                raise ValueError(f"Surface {key4} test point radius {r_mm:.3f} mm exceeds 100 mm")
            if not pt.get("bin_match", False):
                raise ValueError(
                    f"Surface {key4} bin-index mismatch at ({pt['x_F_mm']}, {pt['y_F_mm']}): "
                    f"native=({pt['native_bin0']},{pt['native_bin1']}) vs "
                    f"json=({pt['json_bin0']},{pt['json_bin1']})"
                )
            diff = abs(float(pt["native_t_over_X0"]) - float(pt["json_t_over_X0"]))
            max_diff = max(max_diff, diff)
            if diff >= tol:
                raise ValueError(
                    f"Surface {key4} native-vs-JSON t/X0 diff={diff:.3e} >= tol={tol:.3e} "
                    f"at ({pt['x_F_mm']}, {pt['y_F_mm']})"
                )
            total_pts += 1
        if not srf.get("passed", False):
            raise ValueError(f"Surface {key4} marked passed=False")

    if seen_keys != expected_keys:
        raise ValueError(
            f"Material check surfaces mismatch: got {sorted(seen_keys)}, "
            f"expected {sorted(expected_keys)}"
        )
    if doc.get("n_bin_index_mismatches") != 0 or doc.get("bin_index_parity_fraction") != 1.0:
        raise ValueError(
            f"Bin-index parity failure: fraction={doc.get('bin_index_parity_fraction')}, "
            f"mismatches={doc.get('n_bin_index_mismatches')}"
        )
    if float(doc.get("max_abs_diff_t_over_X0", math.inf)) >= tol:
        raise ValueError(
            f"Global max_abs_diff_t_over_X0={doc.get('max_abs_diff_t_over_X0')} >= {tol}"
        )

    pb_summary: dict[str, Any] | None = None
    if use_passive:
        pb_summary = verify_pb_surface_slab(surfaces)
        if not pb_summary["passed"]:
            raise ValueError(f"Pb slab verification failed: {pb_summary['errors']}")

    chimera_summary: dict[str, Any] | None = None
    bounds_chk: Mapping[str, Any] | None = None
    if use_complete:
        chimera_summary = verify_no_sct_yoke_chimeras(surfaces)
        if not chimera_summary["passed"]:
            raise ValueError(f"SCT yoke chimera check failed: {chimera_summary['errors']}")
        stored_chimera = doc.get("sct_chimera_check")
        if stored_chimera is not None and not stored_chimera.get("passed", False):
            raise ValueError(f"Stored SCT yoke chimera check failed: {stored_chimera.get('errors')}")
        bounds_chk = doc.get("bounds_probe_check")
        if not isinstance(bounds_chk, Mapping) or not bounds_chk.get("passed", False):
            raise ValueError(
                f"Native isOnSurface bounds probe check failed: {bounds_chk}"
            )
        if int(bounds_chk.get("n_passed_probes", 0)) != len(COMPLETE_BOUNDS_PROBES):
            raise ValueError(
                f"Expected {len(COMPLETE_BOUNDS_PROBES)} passed bounds probes, got "
                f"{bounds_chk.get('n_passed_probes')}"
            )

    ref_cmp = doc.get("reference_s1_s3_comparison")
    if ref_cmp is not None:
        if not ref_cmp.get("passed", False) or float(ref_cmp.get("max_abs_diff_t_over_X0", math.inf)) != 0.0:
            raise ValueError(
                f"Reference S1-S3 bit-identity check failed: {ref_cmp.get('errors', ref_cmp)}"
            )

    ref_complete_cmp = doc.get("reference_complete_24_comparison")
    if ref_complete_cmp is not None:
        if (
            not ref_complete_cmp.get("passed", False)
            or float(ref_complete_cmp.get("max_abs_diff_t_over_X0", math.inf)) != 0.0
        ):
            raise ValueError(
                f"Reference 24-surface rot-vs-unrot bit-identity check failed: "
                f"{ref_complete_cmp.get('errors', ref_complete_cmp)}"
            )

    overlap_chk = doc.get("overlap_check")
    if overlap_chk is not None:
        if (not overlap_chk.get("zero_overlaps", False)) or int(
            overlap_chk.get("overlap_count", 0)
        ) != 0:
            raise ValueError(
                f"Layer overlap check failed: count={overlap_chk.get('overlap_count')}, "
                f"matched_lines={overlap_chk.get('matched_lines')}"
            )

    if not doc.get("all_surfaces_passed", False):
        raise ValueError("acts_material_native_check.json reports all_surfaces_passed=False")

    summary: dict[str, Any] = {
        "n_surfaces": len(surfaces),
        "total_checks": total_pts,
        "max_abs_diff_t_over_X0": max_diff,
        "bin_index_parity_fraction": 1.0,
    }
    if pb_summary is not None:
        summary["pb_slab_passed"] = True
        summary["pb_z_F_mm"] = pb_summary["observed_z_F_mm"]
        summary["pb_t_over_X0"] = pb_summary["observed_t_over_X0"]
    if chimera_summary is not None:
        summary["sct_chimera_free"] = True
        summary["max_sct_t_over_X0"] = chimera_summary["max_sct_t_over_X0"]
    if bounds_chk is not None:
        summary["bounds_probes_passed"] = True
        summary["n_bounds_probes"] = int(bounds_chk["n_passed_probes"])
    if ref_cmp is not None:
        summary["reference_s1_s3_bit_identical"] = True
    if ref_complete_cmp is not None:
        summary["reference_complete_24_bit_identical"] = True
    return summary


def resolve_calypso_git_sha(
    calypso_source: Path = DEFAULT_CALYPSO_SOURCE,
    tier3_run: Path | None = None,
) -> str:
    """Resolve the active Calypso git commit SHA from source worktree or ReleaseData."""
    if calypso_source.exists():
        try:
            proc = subprocess.run(
                ["git", "-C", str(calypso_source), "rev-parse", "HEAD"],
                check=True,
                capture_output=True,
                text=True,
                timeout=5,
            )
            sha = proc.stdout.strip()
            if sha:
                return sha
        except (OSError, subprocess.SubprocessError):
            pass

    candidates: list[Path] = []
    if tier3_run is not None:
        candidates.append(tier3_run / "ReleaseData")
    env_dir = os.environ.get("Calypso_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir) / "ReleaseData")
    candidates.append(DEFAULT_TIER3_RUN / "ReleaseData")

    for rel_file in candidates:
        if rel_file.is_file():
            for line in rel_file.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("nightly release:"):
                    val = line.split(":", 1)[1].strip()
                    if val:
                        return val
    return "unknown"


def collect_loaded_calypso_libs() -> list[str]:
    """Return sorted paths of loaded Calypso tracking/geometry shared libraries."""
    proc_maps = Path("/proc/self/maps")
    if not proc_maps.is_file():
        return []
    libs: set[str] = set()
    try:
        for line in proc_maps.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if not parts:
                continue
            path = parts[-1]
            if ".so" not in path or not path.startswith("/"):
                continue
            if any(f"/lib{kw}" in path or f"/{kw}" in path for kw in TRACKING_LIB_KEYWORDS):
                libs.add(path)
    except OSError:
        return []
    return sorted(libs)


def inspect_field_map_metadata(field_map_path: Path) -> dict[str, Any]:
    """Inspect lightweight metadata of `FaserFieldTable_v2.root` without heavy scans."""
    meta: dict[str, Any] = {
        "path": str(field_map_path),
        "exists": field_map_path.is_file(),
    }
    if not field_map_path.is_file():
        return meta
    meta["size_bytes"] = field_map_path.stat().st_size
    try:
        import ROOT  # type: ignore[import-not-found]
    except ImportError:
        return meta

    tfile = ROOT.TFile.Open(str(field_map_path), "READ")
    if not tfile or tfile.IsZombie():
        meta["root_open_ok"] = False
        return meta
    try:
        meta["root_open_ok"] = True
        tree = tfile.Get("BFieldMap")
        if tree:
            meta["tree_name"] = "BFieldMap"
            meta["n_entries"] = int(tree.GetEntries())
            meta["branches"] = [br.GetName() for br in tree.GetListOfBranches()]
    finally:
        tfile.Close()
    return meta


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Write JSON atomically via temp file + rename in the target directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fout:
            fout.write(text)
            fout.flush()
            os.fsync(fout.fileno())
        os.replace(str(tmp_path), str(path))
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------------------
# Live Athena native GCC-13 C++ extractor (linked against unmodified Tier-3 17d5d485)
#
# Compiled with the active Athena GCC 13 toolchain (WITHOUT EIGEN_DONT_VECTORIZE)
# into a temporary shared library and invoked via ctypes.CDLL, avoiding Cling's
# -DEIGEN_DONT_VECTORIZE ABI layout mismatch from Athena ROOT dictionaries
# (AtlasDictionaryFunctions.cmake:660), which drops alignof(Acts::Transform3)
# from 16 to 8 and shifts Acts::TrackingVolume / BinnedSurfaceMaterial offsets.
# ---------------------------------------------------------------------------

NATIVE_EXTRACTOR_LINK_LIBS: tuple[str, ...] = (
    "FaserActsGeometryLib",
    "TrackerReadoutGeometry",
    "TrackerIdentifier",
    "FaserDetDescr",
    "ActsCore",
    "StoreGateLib",
    "AthenaKernel",
    "GaudiKernel",
    "CxxUtils",
    "Identifier",
)

CPP_STAGE13_DUMP = r'''
#ifdef EIGEN_DONT_VECTORIZE
#error "Stage13 M1 native extractor must NOT be compiled with EIGEN_DONT_VECTORIZE (breaks Acts::Transform3 16-byte ABI alignment vs libActsCore.so)"
#endif

#include "TrackerReadoutGeometry/SCT_DetectorManager.h"
#include "TrackerReadoutGeometry/SiDetectorElement.h"
#include "TrackerIdentifier/FaserSCT_ID.h"
#include "FaserActsGeometryInterfaces/IFaserActsTrackingGeometrySvc.h"
#include "FaserActsGeometry/FaserActsAlignmentStore.h"
#include "FaserActsGeometry/FaserActsGeometryContext.h"
#include "FaserActsGeometry/FaserActsFrameTransforms.h"

#include "Acts/Geometry/TrackingGeometry.hpp"
#include "Acts/Geometry/TrackingVolume.hpp"
#include "Acts/Geometry/Layer.hpp"
#include "Acts/Geometry/ApproachDescriptor.hpp"
#include "Acts/Geometry/GeometryIdentifier.hpp"
#include "Acts/Surfaces/Surface.hpp"
#include "Acts/Surfaces/SurfaceArray.hpp"
#include "Acts/Surfaces/BoundaryCheck.hpp"
#include "Acts/Material/ISurfaceMaterial.hpp"
#include "Acts/Material/BinnedSurfaceMaterial.hpp"
#include "Acts/Material/MaterialSlab.hpp"

#include "GaudiKernel/Bootstrap.h"
#include "GaudiKernel/ISvcLocator.h"
#include "StoreGate/StoreGateSvc.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <map>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

static_assert(
    alignof(Acts::Transform3) == 16,
    "Stage13 M1 ABI guard: Acts::Transform3 must be 16-byte aligned to match libActsCore.so");
static_assert(
    sizeof(Acts::Volume) == 480,
    "Stage13 M1 ABI guard: sizeof(Acts::Volume) must match libActsCore.so");
static_assert(
    sizeof(Acts::TrackingVolume) == 688,
    "Stage13 M1 ABI guard: sizeof(Acts::TrackingVolume) must match libActsCore.so");
static_assert(
    sizeof(Acts::BinnedSurfaceMaterial) == 352,
    "Stage13 M1 ABI guard: sizeof(Acts::BinnedSurfaceMaterial) must match libActsCore.so");

namespace Stage13M1Dump {

inline nlohmann::json rotToRowMajorJson(const Acts::RotationMatrix3& rot) {
  return nlohmann::json::array({
      rot(0, 0), rot(0, 1), rot(0, 2),
      rot(1, 0), rot(1, 1), rot(1, 2),
      rot(2, 0), rot(2, 1), rot(2, 2),
  });
}

inline nlohmann::json vec3ToJson(const Acts::Vector3& v) {
  return nlohmann::json::array({v.x(), v.y(), v.z()});
}

inline bool hasNonZeroMaterial(const Acts::BinnedSurfaceMaterial* bsm) {
  if (bsm == nullptr) {
    return false;
  }
  for (const auto& row : bsm->fullMaterial()) {
    for (const auto& slab : row) {
      if (static_cast<bool>(slab) && slab.thicknessInX0() > 0.0f) {
        return true;
      }
    }
  }
  return false;
}

inline double maxMaterialTOverX0(const Acts::BinnedSurfaceMaterial* bsm) {
  if (bsm == nullptr) {
    return 0.0;
  }
  double max_tx0 = 0.0;
  for (const auto& row : bsm->fullMaterial()) {
    for (const auto& slab : row) {
      if (static_cast<bool>(slab)) {
        const double tx0 = static_cast<double>(slab.thicknessInX0());
        if (std::isfinite(tx0) && tx0 > max_tx0) {
          max_tx0 = tx0;
        }
      }
    }
  }
  return max_tx0;
}

inline void collectMaterialSurfaces(
    const Acts::TrackingVolume* vol,
    bool include_passive_surfaces,
    std::map<std::tuple<int, int, int, int>, const Acts::Surface*>& out) {
  if (vol == nullptr) {
    return;
  }
  if (vol->confinedLayers() != nullptr) {
    for (const auto& layer : vol->confinedLayers()->arrayObjects()) {
      if (!layer) {
        continue;
      }
      if (layer->approachDescriptor() != nullptr) {
        for (const Acts::Surface* srf : layer->approachDescriptor()->containedSurfaces()) {
          if (srf == nullptr || srf->surfaceMaterial() == nullptr) {
            continue;
          }
          const Acts::GeometryIdentifier gid = srf->geometryId();
          if (gid.approach() == 1) {
            out[{static_cast<int>(gid.volume()),
                 static_cast<int>(gid.layer()),
                 static_cast<int>(gid.approach()),
                 0}] = srf;
          }
        }
      }
      if (include_passive_surfaces && layer->surfaceArray() != nullptr) {
        for (const Acts::Surface* srf : layer->surfaceArray()->surfaces()) {
          if (srf == nullptr || srf->associatedDetectorElement() != nullptr ||
              srf->surfaceMaterial() == nullptr) {
            continue;
          }
          const auto* bsm = dynamic_cast<const Acts::BinnedSurfaceMaterial*>(srf->surfaceMaterial());
          if (bsm == nullptr || !hasNonZeroMaterial(bsm)) {
            continue;
          }
          const Acts::GeometryIdentifier gid = srf->geometryId();
          out[{static_cast<int>(gid.volume()),
               static_cast<int>(gid.layer()),
               static_cast<int>(gid.approach()),
               static_cast<int>(gid.sensitive())}] = srf;
        }
      }
    }
  }
  if (vol->confinedVolumes() != nullptr) {
    for (const auto& child : vol->confinedVolumes()->arrayObjects()) {
      collectMaterialSurfaces(child.get(), include_passive_surfaces, out);
    }
  }
}

}  // namespace Stage13M1Dump

std::string stage13DumpGeometryAndMaterialJSON(const std::string& grid_xy_json) {
  StoreGateSvc* detStore = nullptr;
  if (Gaudi::svcLocator()->service("DetectorStore", detStore).isFailure() || detStore == nullptr) {
    throw std::runtime_error("Stage13 M1: unable to retrieve DetectorStore");
  }

  const TrackerDD::SCT_DetectorManager* sctMgr = nullptr;
  const FaserSCT_ID* sctId = nullptr;
  if (detStore->retrieve(sctMgr, "SCT").isFailure() || sctMgr == nullptr) {
    throw std::runtime_error("Stage13 M1: unable to retrieve SCT_DetectorManager");
  }
  if (detStore->retrieve(sctId, "FaserSCT_ID").isFailure() || sctId == nullptr) {
    throw std::runtime_error("Stage13 M1: unable to retrieve FaserSCT_ID");
  }

  IFaserActsTrackingGeometrySvc* actsSvc = nullptr;
  if (Gaudi::svcLocator()->service("FaserActsTrackingGeometrySvc", actsSvc, false).isFailure() ||
      actsSvc == nullptr) {
    throw std::runtime_error("Stage13 M1: unable to retrieve FaserActsTrackingGeometrySvc");
  }

  auto trackingGeometry = actsSvc->trackingGeometry();
  auto identifierMap = actsSvc->getIdentifierMap();
  const FaserActsAlignmentStore* nominalAlign = actsSvc->getNominalAlignmentStore();
  const bool rotated = actsSvc->geometryRotation();

  if (!trackingGeometry || !identifierMap || nominalAlign == nullptr) {
    throw std::runtime_error(
        "Stage13 M1: null trackingGeometry, identifierMap, or nominalAlignmentStore");
  }
  if (nominalAlign->geometryRotation() != rotated) {
    throw std::runtime_error(
        "Stage13 M1: nominalAlignmentStore geometryRotation mismatch with service");
  }

  FaserActsGeometryContext fgctx;
  fgctx.construction = false;
  fgctx.geometryRotation = rotated;
  fgctx.alignmentStore = nominalAlign;
  const Acts::GeometryContext gctx = fgctx.context();

  // 1. Extract all 192 SCT/IFT wafers in physical FASER frame F [mm, rad]
  nlohmann::json wafers = nlohmann::json::array();
  double max_acts_center_diff_mm = 0.0;
  double max_acts_phi_diff = 0.0;
  int n_acts_wafer_crosschecks = 0;

  for (const TrackerDD::SiDetectorElement* elem : *sctMgr->getDetectorElementCollection()) {
    if (elem == nullptr) {
      continue;
    }
    const Identifier id = elem->identify();
    const auto it = identifierMap->find(id);
    if (it == identifierMap->end()) {
      throw std::runtime_error(
          "Stage13 M1: SCT wafer Identifier missing from FaserActsTrackingGeometrySvc::getIdentifierMap()");
    }
    const Acts::GeometryIdentifier geoId = it->second;

    const int station = sctId->station(id);
    const int layer = sctId->layer(id);
    const int row = sctId->phi_module(id);
    const int module = sctId->eta_module(id);
    const int side = sctId->side(id);

    const Amg::Vector3D& c = elem->center();
    const Amg::Vector3D& phi = elem->phiAxis();
    const Amg::Vector3D& eta = elem->etaAxis();
    const Amg::Vector3D& norm = elem->normal();

    const double width_mm = elem->width();
    const double length_mm = elem->length();
    const double thickness_mm = elem->thickness();
    const double stereo_angle_rad = std::atan2(phi.x(), phi.y());

    // Exact active bounding box from the 4 wafer corners in physical FASER frame F
    double x_min = std::numeric_limits<double>::infinity();
    double x_max = -std::numeric_limits<double>::infinity();
    double y_min = std::numeric_limits<double>::infinity();
    double y_max = -std::numeric_limits<double>::infinity();
    for (double s_phi : {-0.5, 0.5}) {
      for (double s_eta : {-0.5, 0.5}) {
        const Amg::Vector2D loc(s_phi * width_mm, s_eta * length_mm);
        const Amg::Vector3D corner = elem->globalPosition(loc);
        x_min = std::min(x_min, corner.x());
        x_max = std::max(x_max, corner.x());
        y_min = std::min(y_min, corner.y());
        y_max = std::max(y_max, corner.y());
      }
    }

    // Live cross-check against the ACTS sensitive surface transform in active frame
    const Acts::Surface* actsSrf = trackingGeometry->findSurface(geoId);
    if (actsSrf != nullptr) {
      const Acts::Vector3 srfCenterF =
          FaserActs::fromActiveFrame(actsSrf->center(gctx), rotated);
      const Acts::Vector3 srfPhiF = FaserActs::fromActiveFrame(
          Acts::Vector3(actsSrf->transform(gctx).rotation().col(0)), rotated);
      const double centerDiff =
          (srfCenterF - Acts::Vector3(c.x(), c.y(), c.z())).norm();
      const double phiDiff =
          (srfPhiF - Acts::Vector3(phi.x(), phi.y(), phi.z())).norm();
      max_acts_center_diff_mm = std::max(max_acts_center_diff_mm, centerDiff);
      max_acts_phi_diff = std::max(max_acts_phi_diff, phiDiff);
      ++n_acts_wafer_crosschecks;
    }

    wafers.push_back({
        {"wafer_id", static_cast<uint64_t>(id.get_compact())},
        {"station", station},
        {"layer", layer},
        {"row", row},
        {"module", module},
        {"side", side},
        {"volume_id", static_cast<int>(geoId.volume())},
        {"layer_id", static_cast<int>(geoId.layer())},
        {"sensitive_id", static_cast<int>(geoId.sensitive())},
        {"center_F_mm", {c.x(), c.y(), c.z()}},
        {"phiAxis_F", {phi.x(), phi.y(), phi.z()}},
        {"etaAxis_F", {eta.x(), eta.y(), eta.z()}},
        {"normal_F", {norm.x(), norm.y(), norm.z()}},
        {"stereo_angle_rad", stereo_angle_rad},
        {"width_mm", width_mm},
        {"length_mm", length_mm},
        {"thickness_mm", thickness_mm},
        {"phi_pitch_mm", elem->phiPitch()},
        {"sin_stereo_geo", elem->sinStereo()},
        {"hitPhiDirection", elem->hitPhiDirection()},
        {"hitEtaDirection", elem->hitEtaDirection()},
        {"hitDepthDirection", elem->hitDepthDirection()},
        {"x_bounds_F_mm", {x_min, x_max}},
        {"y_bounds_F_mm", {y_min, y_max}},
    });
  }

  // 2. Visit active SCT/IFT material approach surfaces (app == 1) and, when requested,
  //    non-zero passive BinnedSurfaceMaterial surfaces (e.g. Veto/Pb/Trigger/Dipole|lay=2|sen=1),
  //    evaluating native ISurfaceMaterial::materialSlab(pos_active) on the 25-point grid
  //    and optional native Surface::isOnSurface(..., BoundaryCheck(true)) bounds probes.
  const nlohmann::json parsed_req = nlohmann::json::parse(grid_xy_json);
  nlohmann::json grid_xy;
  bool include_passive_surfaces = false;
  nlohmann::json bounds_probes_req = nlohmann::json::array();
  if (parsed_req.is_object()) {
    grid_xy = parsed_req.at("grid_xy");
    include_passive_surfaces = parsed_req.value("include_passive_surfaces", false);
    if (parsed_req.contains("bounds_probes") && parsed_req.at("bounds_probes").is_array()) {
      bounds_probes_req = parsed_req.at("bounds_probes");
    }
  } else {
    grid_xy = parsed_req;
  }

  std::map<std::tuple<int, int, int, int>, const Acts::Surface*> materialSurfaces;
  Stage13M1Dump::collectMaterialSurfaces(
      trackingGeometry->highestTrackingVolume(), include_passive_surfaces, materialSurfaces);

  nlohmann::json material_layers = nlohmann::json::array();
  nlohmann::json native_material_surfaces = nlohmann::json::array();

  for (const auto& kv : materialSurfaces) {
    const int vol_id = std::get<0>(kv.first);
    const int lay_id = std::get<1>(kv.first);
    const int app_id = std::get<2>(kv.first);
    const int sens_id = std::get<3>(kv.first);
    const Acts::Surface* srf = kv.second;

    const Acts::ISurfaceMaterial* sm = srf->surfaceMaterial();
    const auto* bsm = dynamic_cast<const Acts::BinnedSurfaceMaterial*>(sm);
    if (bsm == nullptr) {
      throw std::runtime_error(
          "Stage13 M1: material surface is not Acts::BinnedSurfaceMaterial");
    }

    const Acts::Transform3& srfTrf = srf->transform(gctx);
    const Acts::Vector3 srfCenterActive = srf->center(gctx);
    const Acts::Vector3 srfCenterF = FaserActs::fromActiveFrame(srfCenterActive, rotated);
    const double z_F_mm = srfCenterF.z();

    const Acts::BinUtility& bu = bsm->binUtility();
    const Acts::Transform3& buTrf = bu.transform();
    const Acts::Transform3 buInvTrf = buTrf.inverse();

    material_layers.push_back({
        {"volume_id", vol_id},
        {"layer_id", lay_id},
        {"approach_id", app_id},
        {"sensitive_id", sens_id},
        {"surface_kind", (app_id == 0 && sens_id >= 1) ? "passive" : "approach"},
        {"z_F_mm", z_F_mm},
        {"transform_rotation", Stage13M1Dump::rotToRowMajorJson(srfTrf.rotation())},
        {"transform_translation", Stage13M1Dump::vec3ToJson(srfTrf.translation())},
    });

    nlohmann::json points = nlohmann::json::array();
    for (const auto& xy : grid_xy) {
      const double x_F = xy.at(0).get<double>();
      const double y_F = xy.at(1).get<double>();
      const Acts::Vector3 pos_F(x_F, y_F, z_F_mm);
      const Acts::Vector3 pos_active = FaserActs::toActiveFrame(pos_F, rotated);

      const Acts::MaterialSlab& slab = sm->materialSlab(pos_active);
      const std::array<std::size_t, 3> bins = bu.binTriple(pos_active);
      const Acts::Vector3 local_pos = buInvTrf * pos_active;

      const bool valid_slab = static_cast<bool>(slab);
      const double x0_val = static_cast<double>(slab.material().X0());
      const double l0_val = static_cast<double>(slab.material().L0());
      const double ar_val = valid_slab ? static_cast<double>(slab.material().Ar()) : 0.0;
      const double z_val = valid_slab ? static_cast<double>(slab.material().Z()) : 0.0;
      const double molar_rho_val =
          valid_slab ? static_cast<double>(slab.material().molarDensity()) : 0.0;
      const double t_mm = valid_slab ? static_cast<double>(slab.thickness()) : 0.0;
      const double t_x0 = valid_slab ? static_cast<double>(slab.thicknessInX0()) : 0.0;
      const double t_l0 = valid_slab ? static_cast<double>(slab.thicknessInL0()) : 0.0;

      nlohmann::json x0_json = nullptr;
      if (valid_slab && std::isfinite(x0_val)) {
        x0_json = x0_val;
      }
      nlohmann::json l0_json = nullptr;
      if (valid_slab && std::isfinite(l0_val)) {
        l0_json = l0_val;
      }

      points.push_back({
          {"x_F_mm", x_F},
          {"y_F_mm", y_F},
          {"z_F_mm", z_F_mm},
          {"pos_active_mm", Stage13M1Dump::vec3ToJson(pos_active)},
          {"native_local_mm", Stage13M1Dump::vec3ToJson(local_pos)},
          {"native_bin0", static_cast<int>(bins[0])},
          {"native_bin1", static_cast<int>(bins[1])},
          {"native_thickness_mm", t_mm},
          {"native_X0_mm", x0_json},
          {"native_L0_mm", l0_json},
          {"native_Ar", ar_val},
          {"native_Z", z_val},
          {"native_molar_rho", molar_rho_val},
          {"native_t_over_X0", t_x0},
          {"native_t_over_L0", t_l0},
          {"native_is_vacuum", !valid_slab},
      });
    }

    native_material_surfaces.push_back({
        {"volume_id", vol_id},
        {"layer_id", lay_id},
        {"approach_id", app_id},
        {"sensitive_id", sens_id},
        {"surface_kind", (app_id == 0 && sens_id >= 1) ? "passive" : "approach"},
        {"z_F_mm", z_F_mm},
        {"native_full_grid_max_t_over_X0", Stage13M1Dump::maxMaterialTOverX0(bsm)},
        {"native_surface_transform",
         {
             {"rotation_rowmajor", Stage13M1Dump::rotToRowMajorJson(srfTrf.rotation())},
             {"translation_mm", Stage13M1Dump::vec3ToJson(srfTrf.translation())},
         }},
        {"native_bin_utility_transform",
         {
             {"rotation_rowmajor", Stage13M1Dump::rotToRowMajorJson(buTrf.rotation())},
             {"translation_mm", Stage13M1Dump::vec3ToJson(buTrf.translation())},
         }},
        {"points", points},
    });
  }

  nlohmann::json bounds_probe_results = nlohmann::json::array();
  const Acts::Vector3 dir_F(0.0, 0.0, 1.0);
  const Acts::Vector3 dir_active = FaserActs::toActiveFrame(dir_F, rotated);
  for (const auto& probe : bounds_probes_req) {
    const int p_vol = probe.at("volume_id").get<int>();
    const int p_lay = probe.at("layer_id").get<int>();
    const int p_app = probe.at("approach_id").get<int>();
    const int p_sen = probe.at("sensitive_id").get<int>();
    const double x_F = probe.at("x_F_mm").get<double>();
    const double y_F = probe.at("y_F_mm").get<double>();
    const bool expected_inside = probe.at("expected_inside").get<bool>();
    const std::string label = probe.value("label", "");

    const auto it = materialSurfaces.find({p_vol, p_lay, p_app, p_sen});
    if (it == materialSurfaces.end() || it->second == nullptr) {
      bounds_probe_results.push_back({
          {"label", label},
          {"volume_id", p_vol},
          {"layer_id", p_lay},
          {"approach_id", p_app},
          {"sensitive_id", p_sen},
          {"x_F_mm", x_F},
          {"y_F_mm", y_F},
          {"expected_inside", expected_inside},
          {"observed_inside", false},
          {"surface_found", false},
          {"passed", false},
      });
      continue;
    }

    const Acts::Surface* srf = it->second;
    const Acts::Vector3 srfCenterF = FaserActs::fromActiveFrame(srf->center(gctx), rotated);
    const double z_F_mm = srfCenterF.z();
    const Acts::Vector3 pos_F(x_F, y_F, z_F_mm);
    const Acts::Vector3 pos_active = FaserActs::toActiveFrame(pos_F, rotated);
    const bool observed_inside =
        srf->isOnSurface(gctx, pos_active, dir_active, Acts::BoundaryCheck(true));

    bounds_probe_results.push_back({
        {"label", label},
        {"volume_id", p_vol},
        {"layer_id", p_lay},
        {"approach_id", p_app},
        {"sensitive_id", p_sen},
        {"x_F_mm", x_F},
        {"y_F_mm", y_F},
        {"z_F_mm", z_F_mm},
        {"pos_active_mm", Stage13M1Dump::vec3ToJson(pos_active)},
        {"dir_active", Stage13M1Dump::vec3ToJson(dir_active)},
        {"expected_inside", expected_inside},
        {"observed_inside", observed_inside},
        {"surface_found", true},
        {"passed", observed_inside == expected_inside},
    });
  }

  nlohmann::json out = {
      {"geometry_rotation", rotated},
      {"wafers", wafers},
      {"material_layers", material_layers},
      {"native_material_surfaces", native_material_surfaces},
      {"bounds_probe_results", bounds_probe_results},
      {"acts_wafer_crosscheck",
       {
           {"n_checked", n_acts_wafer_crosschecks},
           {"max_center_diff_mm", max_acts_center_diff_mm},
           {"max_phi_axis_diff", max_acts_phi_diff},
       }},
  };
  return out.dump();
}

extern "C" int stage13_dump_geometry_material_c(
    const char* grid_xy_json,
    char** out_json,
    char** out_error) {
  if (out_json != nullptr) {
    *out_json = nullptr;
  }
  if (out_error != nullptr) {
    *out_error = nullptr;
  }
  try {
    const std::string res = stage13DumpGeometryAndMaterialJSON(
        grid_xy_json != nullptr ? std::string(grid_xy_json) : std::string("[]"));
    if (out_json != nullptr) {
      char* buf = static_cast<char*>(std::malloc(res.size() + 1));
      if (buf == nullptr) {
        return 2;
      }
      std::memcpy(buf, res.c_str(), res.size() + 1);
      *out_json = buf;
    }
    return 0;
  } catch (const std::exception& exc) {
    if (out_error != nullptr) {
      const std::string msg = exc.what();
      char* buf = static_cast<char*>(std::malloc(msg.size() + 1));
      if (buf != nullptr) {
        std::memcpy(buf, msg.c_str(), msg.size() + 1);
        *out_error = buf;
      }
    }
    return 1;
  } catch (...) {
    if (out_error != nullptr) {
      const char* msg = "Stage13 M1: unknown C++ exception";
      const std::size_t len = std::strlen(msg);
      char* buf = static_cast<char*>(std::malloc(len + 1));
      if (buf != nullptr) {
        std::memcpy(buf, msg, len + 1);
        *out_error = buf;
      }
    }
    return 1;
  }
}

extern "C" void stage13_free_string_c(char* ptr) {
  std::free(ptr);
}
'''


def collect_native_extractor_build_paths(
    env: Mapping[str, str] | None = None,
) -> tuple[list[str], list[str], list[str]]:
    """Collect ordered primary include dirs, system include dirs, and library dirs.

    Returns ``(primary_includes, system_includes, lib_dirs)`` derived from the
    active Athena/Calypso environment (``Calypso_DIR``, ``Athena_DIR``,
    ``CMAKE_PREFIX_PATH``, ``ROOT_INCLUDE_PATH``, ``ROOTSYS``, ``LD_LIBRARY_PATH``).
    """
    env_map = os.environ if env is None else env

    primary_includes: list[str] = []
    system_includes: list[str] = []
    lib_dirs: list[str] = []

    def _add_dir(target: list[str], seen: set[str], raw_path: str) -> None:
        if not raw_path:
            return
        p = Path(raw_path)
        if not p.is_dir():
            return
        norm = str(p)
        if norm not in seen:
            seen.add(norm)
            target.append(norm)

    seen_inc: set[str] = set()
    seen_lib: set[str] = set()

    # 1. WorkDir overlay / Calypso / Athena / AthenaExternals prefixes take top priority.
    prefix_roots: list[str] = []
    for var in ("WorkDir_DIR", "Calypso_DIR", "Athena_DIR"):
        val = env_map.get(var, "").strip()
        if val:
            prefix_roots.append(val)
    for item in env_map.get("CMAKE_PREFIX_PATH", "").split(os.pathsep):
        item = item.strip()
        if item:
            prefix_roots.append(item)

    for root in prefix_roots:
        _add_dir(primary_includes, seen_inc, str(Path(root) / "include"))
        _add_dir(lib_dirs, seen_lib, str(Path(root) / "lib"))

    # 2. External LCG / ROOT / tdaq-common headers from ROOT_INCLUDE_PATH & ROOTSYS.
    for var in ("ROOT_INCLUDE_PATH", "CPATH", "CPLUS_INCLUDE_PATH"):
        for item in env_map.get(var, "").split(os.pathsep):
            _add_dir(system_includes, seen_inc, item.strip())

    rootsys = env_map.get("ROOTSYS", "").strip()
    if rootsys:
        _add_dir(system_includes, seen_inc, str(Path(rootsys) / "include"))
    else:
        root_bin = shutil.which("root", path=env_map.get("PATH"))
        if root_bin:
            _add_dir(system_includes, seen_inc, str(Path(root_bin).resolve().parents[1] / "include"))

    # 3. Any LD_LIBRARY_PATH directories providing one of our linked Athena/Calypso libs.
    target_so_names = tuple(f"lib{name}.so" for name in NATIVE_EXTRACTOR_LINK_LIBS)
    for item in env_map.get("LD_LIBRARY_PATH", "").split(os.pathsep):
        item = item.strip()
        if not item:
            continue
        p = Path(item)
        if not p.is_dir():
            continue
        if any((p / so_name).is_file() for so_name in target_so_names):
            _add_dir(lib_dirs, seen_lib, item)

    return primary_includes, system_includes, lib_dirs


def compile_native_extractor_lib(
    build_dir: Path,
    *,
    source_code: str = CPP_STAGE13_DUMP,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Compile the Stage 13 M1 C++ extractor with Athena's native GCC toolchain."""
    env_map = os.environ if env is None else env
    cxx = env_map.get("CXX", "").strip() or shutil.which("g++", path=env_map.get("PATH"))
    if not cxx:
        raise RuntimeError(
            "Stage13 M1: unable to locate C++ compiler (CXX or g++) in Athena environment"
        )

    primary_incs, system_incs, lib_dirs = collect_native_extractor_build_paths(env_map)
    build_dir.mkdir(parents=True, exist_ok=True)
    cpp_path = build_dir / "stage13_m1_dump.cpp"
    so_path = build_dir / "libstage13_m1_dump.so"
    cpp_path.write_text(source_code, encoding="utf-8")

    cmd: list[str] = [
        cxx,
        "-shared",
        "-fPIC",
        "-O2",
        "-std=c++20",
        "-Wno-deprecated-declarations",
    ]
    for inc in primary_incs:
        cmd.append(f"-I{inc}")
    for inc in system_incs:
        cmd.extend(["-isystem", inc])
    cmd.append(str(cpp_path))
    for lib_dir in lib_dirs:
        cmd.append(f"-L{lib_dir}")
    for lib_name in NATIVE_EXTRACTOR_LINK_LIBS:
        cmd.append(f"-l{lib_name}")
    cmd.extend(["-o", str(so_path)])

    proc = subprocess.run(
        cmd,
        check=False,
        capture_output=True,
        text=True,
        env=dict(env_map),
    )
    if proc.returncode != 0 or not so_path.is_file():
        raise RuntimeError(
            f"Stage13 M1 native extractor compilation failed (rc={proc.returncode}):\n"
            f"cmd: {' '.join(cmd[:12])} ...\n"
            f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
        )
    return so_path


def invoke_native_extractor(
    so_path: Path,
    grid_xy_json: str,
    *,
    include_passive_surfaces: bool = False,
    bounds_probes: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Load the compiled Stage 13 M1 native shared library and invoke the C entrypoint."""
    lib = ctypes.CDLL(str(so_path), mode=ctypes.RTLD_LOCAL)
    dump_fn = lib.stage13_dump_geometry_material_c
    dump_fn.argtypes = [
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    dump_fn.restype = ctypes.c_int

    free_fn = lib.stage13_free_string_c
    free_fn.argtypes = [ctypes.c_void_p]
    free_fn.restype = None

    request_json = grid_xy_json
    if include_passive_surfaces or bounds_probes:
        req_payload: dict[str, Any] = {
            "grid_xy": json.loads(grid_xy_json),
            "include_passive_surfaces": bool(include_passive_surfaces),
        }
        if bounds_probes:
            req_payload["bounds_probes"] = [dict(p) for p in bounds_probes]
        request_json = json.dumps(req_payload)

    out_json_ptr = ctypes.c_void_p()
    out_err_ptr = ctypes.c_void_p()
    rc = dump_fn(
        request_json.encode("utf-8"),
        ctypes.byref(out_json_ptr),
        ctypes.byref(out_err_ptr),
    )
    try:
        if rc != 0:
            err_msg = (
                ctypes.string_at(out_err_ptr.value).decode("utf-8", errors="replace")
                if out_err_ptr.value
                else f"native extractor returned exit code {rc}"
            )
            raise RuntimeError(f"stage13_dump_geometry_material_c failed (rc={rc}): {err_msg}")
        if not out_json_ptr.value:
            raise RuntimeError("stage13_dump_geometry_material_c returned empty JSON pointer")
        payload = ctypes.string_at(out_json_ptr.value).decode("utf-8")
    finally:
        if out_json_ptr.value:
            free_fn(out_json_ptr)
        if out_err_ptr.value:
            free_fn(out_err_ptr)

    return json.loads(payload)


def _find_persistent_fixed_4st_map(geometry_rotation: bool) -> str | None:
    """Locate the persistent (pre-gunzip) fixed 4-ST material map archive if available."""
    env_var = "FASER_ACTS_MATERIAL_MAP" if geometry_rotation else "FASER_ACTS_UNROTATED_MATERIAL_MAP"
    env_override = os.environ.get(env_var, "").strip()
    if env_override:
        try:
            if Path(env_override).is_file():
                return str(Path(env_override).resolve())
        except OSError:
            pass
    candidates = (
        (
            "FaserActsGeometry/material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz",
            "FaserActsGeometry/material-maps-alma9-4st-fixed-rotated-rowmajor.json",
        )
        if geometry_rotation
        else (
            "FaserActsGeometry/material-maps-alma9-4st-fixed.json.gz",
            "FaserActsGeometry/material-maps-alma9-4st-fixed.json",
        )
    )
    for env_name in ("CALIBPATH", "DATAPATH"):
        for base in os.environ.get(env_name, "").split(os.pathsep):
            if not base:
                continue
            for rel in candidates:
                probe = Path(base) / rel
                try:
                    if probe.is_file():
                        return str(probe.resolve())
                except OSError:
                    continue
    return None


def _find_persistent_complete_fasernu04_map(geometry_rotation: bool) -> str | None:
    """Locate the persistent (pre-gunzip) complete FASERNU-04 material map archive if available."""
    env_var = "FASER_ACTS_MATERIAL_MAP" if geometry_rotation else "FASER_ACTS_UNROTATED_MATERIAL_MAP"
    env_override = os.environ.get(env_var, "").strip()
    if env_override:
        try:
            if Path(env_override).is_file():
                return str(Path(env_override).resolve())
        except OSError:
            pass
    candidates = (
        (
            "FaserActsGeometry/material-maps-fasernu04-complete-rotated-rowmajor.json.gz",
            "FaserActsGeometry/material-maps-fasernu04-complete-rotated-rowmajor.json",
        )
        if geometry_rotation
        else (
            "FaserActsGeometry/material-maps-fasernu04-complete.json.gz",
            "FaserActsGeometry/material-maps-fasernu04-complete.json",
        )
    )
    for env_name in ("CALIBPATH", "DATAPATH"):
        for base in os.environ.get(env_name, "").split(os.pathsep):
            if not base:
                continue
            for rel in candidates:
                probe = Path(base) / rel
                try:
                    if probe.is_file():
                        return str(probe.resolve())
                except OSError:
                    continue
    return None


def _resolve_material_map_for_check(
    geometry_rotation: bool,
    material_source: str,
    *,
    use_fixed_4st: bool = False,
    complete_fasernu04: bool = False,
) -> tuple[str, str, str]:
    """Resolve the active ACTS material map path, its persistent source path, and frame.

    Returns ``(resolved_path, source_path, detected_frame)`` where ``source_path``
    preserves the persistent ``.json.gz`` / ``.json`` archive path when
    ``rotatedMaterialMapPath()``, ``fixed4StMaterialMapPath()``, or
    ``completeFASERNU04MaterialMapPath()`` expands a compressed map into ``/tmp``.
    """
    import FaserActsGeometry.RotatedMaterialMap as rmm  # type: ignore[import-not-found]

    src = (material_source or "").strip()
    if complete_fasernu04 and src in ("RotatedInput", "UnrotatedInput"):
        complete_resolver = getattr(rmm, "completeFASERNU04MaterialMapPath", None)
        if not callable(complete_resolver):
            raise RuntimeError(
                "TrackingGeometry.UseCompleteFASERNU04MaterialMap=True requested, but "
                "FaserActsGeometry.RotatedMaterialMap.completeFASERNU04MaterialMapPath is unavailable "
                "(pass --calypso-overlay or an explicit --material-map)."
            )
        resolved = complete_resolver(
            geometry_rotation=geometry_rotation,
            material_source=src,
            require_exists=True,
        )
        persistent_source = _find_persistent_complete_fasernu04_map(geometry_rotation) or resolved
    elif use_fixed_4st and src in ("RotatedInput", "UnrotatedInput"):
        fixed_resolver = getattr(rmm, "fixed4StMaterialMapPath", None)
        if not callable(fixed_resolver):
            raise RuntimeError(
                "TrackingGeometry.UseFixed4StMaterialMap=True requested, but "
                "FaserActsGeometry.RotatedMaterialMap.fixed4StMaterialMapPath is unavailable "
                "(pass --calypso-overlay or an explicit --material-map)."
            )
        resolved = fixed_resolver(
            geometry_rotation=geometry_rotation,
            material_source=src,
            require_exists=True,
        )
        persistent_source = _find_persistent_fixed_4st_map(geometry_rotation) or resolved
    elif src == "RotatedInput":
        env_override = os.environ.get("FASER_ACTS_MATERIAL_MAP", "").strip()
        if env_override:
            persistent_source = str(Path(env_override).resolve())
        elif Path(rmm.DEFAULT_CVMFS_ROTATED_MATERIAL_MAP).is_file():
            persistent_source = rmm.DEFAULT_CVMFS_ROTATED_MATERIAL_MAP
        else:
            calib_path = rmm._findCalibRotatedMaterialMap()
            persistent_source = (
                str(Path(calib_path).resolve())
                if calib_path
                else rmm.DEFAULT_CVMFS_ROTATED_MATERIAL_MAP
            )
        resolved = rmm.rotatedMaterialMapPath("RotatedInput", require_exists=True)
    elif src == "UnrotatedInput":
        env_override = os.environ.get("FASER_ACTS_UNROTATED_MATERIAL_MAP", "").strip()
        default_unrot = getattr(
            rmm,
            "DEFAULT_CVMFS_UNROTATED_MATERIAL_MAP",
            str(DEFAULT_UNROTATED_MATERIAL_MAP),
        )
        selected = env_override if env_override else str(default_unrot)
        sel_path = Path(selected)
        if not sel_path.is_file():
            raise FileNotFoundError(
                f"Unrotated ACTS material map not found at '{selected}'."
            )
        persistent_source = str(sel_path.resolve())
        if selected.endswith(".json.gz"):
            resolved = rmm.rotatedMaterialMapPath(persistent_source, require_exists=True)
        else:
            resolved = persistent_source
    elif src == "Input":
        resolved = str(Path("material-maps.json").resolve())
        persistent_source = resolved
    elif src.endswith(".json") or src.endswith(".json.gz"):
        p = Path(src)
        if geometry_rotation or src.endswith(".json.gz"):
            resolved = rmm.rotatedMaterialMapPath(src, require_exists=True)
            persistent_source = str(p.resolve()) if p.is_file() else resolved
        else:
            if not p.is_file():
                raise FileNotFoundError(f"ACTS material map not found: '{src}'")
            resolved = str(p.resolve())
            persistent_source = resolved
    else:
        raise ValueError(f"Unsupported MaterialSource for native verification: '{src}'")

    detected_frame = rmm.verifyMaterialMapFrame(resolved, geometry_rotation=geometry_rotation)
    return resolved, persistent_source, detected_frame


def verify_overlay_geometry_libs_loaded(
    overlay_run: Path,
    loaded_libs: Sequence[str],
) -> None:
    """Assert every FaserActsGeometry .so present in overlay_run/lib is loaded from overlay_run/."""
    overlay_resolved = Path(overlay_run).resolve()
    overlay_prefix = str(overlay_resolved) + "/"
    for lib_name in ("libFaserActsGeometryLib.so", "libFaserActsGeometry.so"):
        overlay_lib = overlay_resolved / "lib" / lib_name
        if not overlay_lib.is_file():
            continue
        expected_resolved = str(overlay_lib.resolve())
        loaded_matches = [lib for lib in loaded_libs if lib.endswith("/" + lib_name)]
        if not any(
            lib.startswith(overlay_prefix) or str(Path(lib).resolve()) == expected_resolved
            for lib in loaded_matches
        ):
            raise RuntimeError(
                f"Overlay {lib_name} at '{overlay_lib}' was NOT loaded (loaded={loaded_matches})"
            )


def _resolve_output_paths(args: argparse.Namespace) -> tuple[Path, Path]:
    output_dir = Path(args.output_dir).resolve()
    wafer_out = (
        Path(args.wafer_output).resolve()
        if args.wafer_output
        else output_dir / f"wafer_geometry_{str(args.geometry).replace('-', '')}.json"
    )
    mat_check_out = (
        Path(args.material_check_output).resolve()
        if args.material_check_output
        else output_dir / "acts_material_native_check.json"
    )
    return wafer_out, mat_check_out


def run_athena_dump(args: argparse.Namespace) -> int:
    """Execute the 1-event Athena job, verify all M1 gates, and write frozen JSON outputs."""
    geometry_rotation = bool(args.geometry_rotation)
    complete_fasernu04 = bool(getattr(args, "complete_fasernu04", False))
    use_fixed_4st = bool(getattr(args, "use_fixed_4st_material_map", False))
    include_passive = bool(getattr(args, "include_passive_surfaces", False)) or complete_fasernu04
    material_map_arg = getattr(args, "material_map", None)
    ref_check_path = getattr(args, "reference_check_json", None)
    overlay_run = getattr(args, "calypso_overlay", None)
    base_run = getattr(args, "calypso_run", None)

    effective_material_source = resolve_effective_material_source(
        geometry_rotation=geometry_rotation,
        material_source=args.material_source,
        material_map=material_map_arg,
        use_fixed_4st=use_fixed_4st,
        complete_fasernu04=complete_fasernu04,
    )
    validate_frame_material_pair(geometry_rotation, effective_material_source)

    reference_check_doc: dict[str, Any] | None = None
    if ref_check_path is not None:
        ref_path = Path(ref_check_path).resolve()
        if not ref_path.is_file():
            raise FileNotFoundError(f"Reference check JSON not found: '{ref_path}'")
        reference_check_doc = json.loads(ref_path.read_text(encoding="utf-8"))

    from AthenaCommon.Configurable import Configurable  # type: ignore[import-not-found]
    from AthenaConfiguration.Enums import BeamType  # type: ignore[import-not-found]
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags  # type: ignore[import-not-found]
    from CalypsoConfiguration.DetectorConfigFlags import (  # type: ignore[import-not-found]
        setupDetectorsFromList,
    )
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg  # type: ignore[import-not-found]
    from Campaigns.Utils import Campaign  # type: ignore[import-not-found]
    from FaserActsGeometry.ActsGeometryConfig import (  # type: ignore[import-not-found]
        ActsTrackingGeometryToolCfg,
    )
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg  # type: ignore[import-not-found]
    import AthenaPython.PyAthena as PyAthena  # type: ignore[import-not-found]

    Configurable.configurableRun3Behavior = True

    flags = initConfigFlags()
    flags.Input.isMC = True
    flags.Input.ProjectName = "mc24"
    flags.IOVDb.DatabaseInstance = str(args.db_instance)
    flags.IOVDb.GlobalTag = str(args.conditions)
    flags.GeoModel.FaserVersion = str(args.geometry)
    flags.Concurrency.NumThreads = 0
    flags.Concurrency.NumConcurrentEvents = 1
    setupDetectorsFromList(flags, list(FULL_DETECTORS), toggle_geometry=True)
    flags.Exec.MaxEvents = 1
    flags.TrackingGeometry.GeometryRotation = geometry_rotation
    flags.TrackingGeometry.MaterialSource = effective_material_source
    if flags.hasFlag("TrackingGeometry.UseFixed4StMaterialMap"):
        flags.TrackingGeometry.UseFixed4StMaterialMap = use_fixed_4st
    elif use_fixed_4st and material_map_arg is None:
        raise RuntimeError(
            "--use-fixed-4st-material-map requested, but active Calypso does not define "
            "TrackingGeometry.UseFixed4StMaterialMap (pass --calypso-overlay or --material-map)."
        )
    if flags.hasFlag("TrackingGeometry.UseCompleteFASERNU04MaterialMap"):
        flags.TrackingGeometry.UseCompleteFASERNU04MaterialMap = complete_fasernu04
    elif complete_fasernu04 and material_map_arg is None:
        raise RuntimeError(
            "--complete-fasernu04 requested, but active Calypso does not define "
            "TrackingGeometry.UseCompleteFASERNU04MaterialMap (pass --calypso-overlay or --material-map)."
        )

    if args.input:
        flags.Input.Files = [str(Path(args.input).resolve())]
    else:
        flags.Input.RunNumbers = [1300000]
        flags.Input.LumiBlockNumbers = [1]
        flags.Input.OverrideRunNumber = True
        flags.Input.MCCampaign = Campaign.Unknown
        flags.Input.TypedCollections = []
        flags.Input.MetadataItems = []
        flags.Beam.Type = BeamType.Collisions
        if not flags.hasFlag("Input.InitialTimeStamp"):
            flags.addFlag("Input.InitialTimeStamp", 0)
        else:
            flags.Input.InitialTimeStamp = 0

    flags.lock()

    resolved_map_path, source_map_path, detected_map_frame = _resolve_material_map_for_check(
        geometry_rotation,
        effective_material_source,
        use_fixed_4st=use_fixed_4st,
        complete_fasernu04=complete_fasernu04,
    )
    material_json_doc = load_acts_material_json(resolved_map_path)
    calypso_sha = resolve_calypso_git_sha(
        Path(args.calypso_source),
        tier3_run=Path(overlay_run) if overlay_run else (Path(base_run) if base_run else None),
    )
    field_meta = inspect_field_map_metadata(Path(args.field_map))
    wafer_out, mat_check_out = _resolve_output_paths(args)

    state: dict[str, Any] = {"done": False, "error": None}

    with tempfile.TemporaryDirectory(prefix="stage13_m1_native_") as native_build_dir:
        native_so_path = compile_native_extractor_lib(Path(native_build_dir))

        class Stage13GeometryMaterialDumpAlg(PyAthena.Alg):
            def execute(self):  # type: ignore[no-untyped-def]
                if state["done"]:
                    return PyAthena.StatusCode.Success
                try:
                    grid_json = json.dumps([[x, y] for x, y in MATERIAL_TEST_GRID_XY_F_MM])
                    raw = invoke_native_extractor(
                        native_so_path,
                        grid_json,
                        include_passive_surfaces=include_passive,
                        bounds_probes=COMPLETE_BOUNDS_PROBES if complete_fasernu04 else None,
                    )

                    if bool(raw["geometry_rotation"]) != geometry_rotation:
                        raise RuntimeError(
                            f"Live FaserActsTrackingGeometrySvc.geometryRotation()="
                            f"{raw['geometry_rotation']} != requested {geometry_rotation}"
                        )

                    crosscheck = raw["acts_wafer_crosscheck"]
                    if crosscheck["n_checked"] != 192:
                        raise RuntimeError(
                            f"Expected 192 ACTS sensitive wafer crosschecks, got {crosscheck['n_checked']}"
                        )
                    if crosscheck["max_center_diff_mm"] > 1e-4 or crosscheck["max_phi_axis_diff"] > 1e-6:
                        raise RuntimeError(
                            f"ACTS-vs-GeoModel wafer transform mismatch: {crosscheck}"
                        )

                    wafers_sorted = sorted(
                        raw["wafers"],
                        key=lambda w: (
                            int(w["station"]),
                            int(w["layer"]),
                            int(w["row"]),
                            int(w["module"]),
                            int(w["side"]),
                        ),
                    )
                    mat_layers_sorted = sorted(
                        raw["material_layers"],
                        key=lambda m: float(m["z_F_mm"]),
                    )
                    loaded_libs = collect_loaded_calypso_libs()

                    if overlay_run is not None:
                        verify_overlay_geometry_libs_loaded(Path(overlay_run), loaded_libs)

                    wafer_doc: dict[str, Any] = {
                        "schema_version": SCHEMA_VERSION,
                        "created_utc": datetime.now(timezone.utc).isoformat(),
                        "geometry": str(args.geometry),
                        "conditions": str(args.conditions),
                        "calypso_git_sha": calypso_sha,
                        "geometry_rotation": geometry_rotation,
                        "use_fixed_4st_material_map": use_fixed_4st,
                        "complete_fasernu04": complete_fasernu04,
                        "include_passive_surfaces": include_passive,
                        "material_source": effective_material_source,
                        "source_material_map": source_map_path,
                        "resolved_material_map": resolved_map_path,
                        "frame": "physical_faser_F_mm",
                        "units": {
                            "position": "mm",
                            "dimensions": "mm",
                            "stereo_angle": "rad",
                        },
                        "n_wafers": len(wafers_sorted),
                        "station_centers_z_F_mm": {
                            str(k): v for k, v in compute_station_centers_z_f(wafers_sorted).items()
                        },
                        "acts_wafer_crosscheck": crosscheck,
                        "field_map_metadata": field_meta,
                        "loaded_calypso_libraries": loaded_libs,
                        "wafers": wafers_sorted,
                        "material_layers": mat_layers_sorted,
                    }
                    if overlay_run is not None:
                        wafer_doc["calypso_overlay"] = str(Path(overlay_run).resolve())

                    mat_check_doc = build_material_native_check(
                        raw["native_material_surfaces"],
                        material_json_doc,
                        geometry=str(args.geometry),
                        conditions=str(args.conditions),
                        calypso_git_sha=calypso_sha,
                        geometry_rotation=geometry_rotation,
                        material_map_path=resolved_map_path,
                        source_material_map_path=source_map_path,
                        material_map_frame=detected_map_frame,
                        tol=float(args.tol),
                        loaded_libs=loaded_libs,
                        include_passive_surfaces=include_passive,
                        complete_fasernu04=complete_fasernu04,
                        bounds_probe_results=raw.get("bounds_probe_results", []) if complete_fasernu04 else None,
                        reference_check_doc=reference_check_doc,
                    )
                    if overlay_run is not None:
                        mat_check_doc["calypso_overlay"] = str(Path(overlay_run).resolve())

                    wafer_summary = validate_wafer_geometry(
                        wafer_doc,
                        include_passive_surfaces=include_passive,
                        complete_fasernu04=complete_fasernu04,
                    )
                    mat_summary = validate_material_native_check(
                        mat_check_doc,
                        tol=float(args.tol),
                        include_passive_surfaces=include_passive,
                        complete_fasernu04=complete_fasernu04,
                    )

                    atomic_write_json(wafer_out, wafer_doc)
                    atomic_write_json(mat_check_out, mat_check_doc)

                    print(
                        "[stage13_m1] OK:",
                        json.dumps(
                            {
                                "wafer_output": str(wafer_out),
                                "material_check_output": str(mat_check_out),
                                "calypso_git_sha": calypso_sha,
                                "wafer_validation": wafer_summary,
                                "material_validation": mat_summary,
                            },
                            sort_keys=True,
                        ),
                    )
                    state["done"] = True
                    return PyAthena.StatusCode.Success
                except Exception as exc:  # pragma: no cover - Athena runtime path
                    state["error"] = repr(exc)
                    print(f"[stage13_m1] ERROR: {exc}", file=sys.stderr)
                    return PyAthena.StatusCode.Failure

        acc = MainServicesCfg(flags)
        if args.input:
            from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg  # type: ignore[import-not-found]
            acc.merge(PoolReadCfg(flags))
        else:
            from McEventSelector.McEventSelectorConfig import (  # type: ignore[import-not-found]
                McEventSelectorCfg,
            )
            acc.merge(McEventSelectorCfg(flags))

        acc.merge(FaserGeometryCfg(flags))
        acts_acc, _acts_tool = ActsTrackingGeometryToolCfg(flags)
        acc.merge(acts_acc)
        acc.addEventAlgo(Stage13GeometryMaterialDumpAlg("Stage13GeometryMaterialDumpAlg"))

        sc = acc.run(maxEvents=1)
        if sc.isFailure() or not state["done"] or state["error"] is not None:
            return 1
        return 0


def _run_in_subproc_wrapper(args: argparse.Namespace, forwarded_argv: Sequence[str]) -> int:
    """Re-exec this script in a subprocess for chained setup.sh and/or overlap log auditing."""
    base_run: Path | None = Path(args.calypso_run).resolve() if args.calypso_run else None
    overlay_run: Path | None = Path(args.calypso_overlay).resolve() if args.calypso_overlay else None
    if overlay_run is not None and base_run is None:
        base_run = DEFAULT_TIER3_RUN.resolve()

    if base_run is not None and not (base_run / "setup.sh").is_file():
        raise FileNotFoundError(f"Base Calypso setup.sh not found: '{base_run / 'setup.sh'}'")
    if overlay_run is not None and not (overlay_run / "setup.sh").is_file():
        raise FileNotFoundError(f"Calypso overlay setup.sh not found: '{overlay_run / 'setup.sh'}'")

    py_exe = select_subproc_python_executable(base_run, overlay_run)
    inner_cmd = [
        py_exe,
        str(Path(__file__).resolve()),
        *forwarded_argv,
        "--_subproc-worker",
    ]
    if base_run is not None or overlay_run is not None:
        shell_cmd = build_chained_env_shell_command(base_run, overlay_run, inner_cmd)
        proc_cmd = ["bash", "-c", shell_cmd]
    else:
        proc_cmd = inner_cmd

    proc = subprocess.run(proc_cmd, check=False, capture_output=True, text=True)
    if proc.stdout:
        sys.stdout.write(proc.stdout)
        sys.stdout.flush()
    if proc.stderr:
        sys.stderr.write(proc.stderr)
        sys.stderr.flush()

    if args.assert_zero_overlaps or getattr(args, "complete_fasernu04", False):
        combined_log = (proc.stdout or "") + "\n" + (proc.stderr or "")
        overlap_res = parse_layer_overlap_errors(combined_log)
        if proc.returncode != 0:
            if not overlap_res["zero_overlaps"]:
                print(
                    "[stage13_m1] OVERLAP_CHECK (child failed):",
                    json.dumps(overlap_res, sort_keys=True),
                    file=sys.stderr,
                )
            return int(proc.returncode)

        print("[stage13_m1] OVERLAP_CHECK:", json.dumps(overlap_res, sort_keys=True))
        _, mat_check_out = _resolve_output_paths(args)
        if mat_check_out.is_file():
            doc = json.loads(mat_check_out.read_text(encoding="utf-8"))
            doc["overlap_check"] = overlap_res
            if not overlap_res["zero_overlaps"]:
                doc["all_surfaces_passed"] = False
            atomic_write_json(mat_check_out, doc)
        if not overlap_res["zero_overlaps"]:
            print(
                f"[stage13_m1] ERROR: --assert-zero-overlaps FAILED: detected "
                f"{overlap_res['overlap_count']} Acts::LayerArrayCreator overlap error(s).",
                file=sys.stderr,
            )
            return 2

    return int(proc.returncode)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Stage 13/14 Module M1: Extract 192 FASER SCT/IFT wafers and verify native ACTS "
            "ISurfaceMaterial::materialSlab() lookups across approach and optional passive surfaces."
        )
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for M1 JSON outputs (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--wafer-output",
        type=Path,
        default=None,
        help="Optional explicit path for wafer_geometry_FASERNU04.json",
    )
    parser.add_argument(
        "--material-check-output",
        type=Path,
        default=None,
        help="Optional explicit path for acts_material_native_check.json",
    )
    parser.add_argument(
        "--geometry",
        default=DEFAULT_GEOMETRY,
        help=f"GeoModel FaserVersion tag (default: {DEFAULT_GEOMETRY})",
    )
    parser.add_argument(
        "--conditions",
        default=DEFAULT_CONDITIONS,
        help=f"IOVDb GlobalTag (default: {DEFAULT_CONDITIONS})",
    )
    parser.add_argument(
        "--db-instance",
        default=DEFAULT_DB_INSTANCE,
        help=f"IOVDb DatabaseInstance (default: {DEFAULT_DB_INSTANCE})",
    )
    parser.add_argument(
        "--geometry-rotation",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enable rotated ACTS internal frame (default: True)",
    )
    parser.add_argument(
        "--material-source",
        default=None,
        help=(
            "TrackingGeometry.MaterialSource (default: 'RotatedInput' when rotated; "
            "'UnrotatedInput' when unrotated with --use-fixed-4st-material-map, else CVMFS unrotated)"
        ),
    )
    parser.add_argument(
        "--material-map",
        type=Path,
        default=None,
        help="Optional explicit material map path (.json or .json.gz), overriding --material-source",
    )
    parser.add_argument(
        "--use-fixed-4st-material-map",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Enable Stage 14 TrackingGeometry.UseFixed4StMaterialMap flag (default: False for Stage 13 compat)",
    )
    parser.add_argument(
        "--complete-fasernu04",
        action=argparse.BooleanOptionalAction,
        default=False,
        help=(
            "Enable Stage 15 complete FASERNU-04 G-M1 verification: sets "
            "TrackingGeometry.UseCompleteFASERNU04MaterialMap=True, checks all 24 non-zero "
            "surfaces (12 SCT/IFT + 12 passive vol=4,7,9,11,14,16,17,18,20,23,26,28; 600 checks/frame), "
            "runs native isOnSurface bounds probes (Trigger stagger/overlap & Dipole r-clip), "
            "asserts 0 LayerArrayCreator overlaps, exact Pb 17.819590 X0, and 0 SCT yoke chimeras "
            "(max t/X0 < 0.25)."
        ),
    )
    parser.add_argument(
        "--include-passive-surfaces",
        action=argparse.BooleanOptionalAction,
        default=False,
        help=(
            "Also query all non-zero passive BinnedSurfaceMaterial surfaces "
            "(vol=4,7,9,11,14|lay=2|sen=1; 425 checks total + exact Pb slab verification)"
        ),
    )
    parser.add_argument(
        "--reference-check-json",
        type=Path,
        default=None,
        help="Optional reference acts_material_native_check.json for vol=25,27,29 bit-identity check",
    )
    parser.add_argument(
        "--assert-zero-overlaps",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Parse Athena stdout/stderr for Acts::LayerArrayCreator overlap errors and fail if count > 0",
    )
    parser.add_argument(
        "--calypso-run",
        type=Path,
        default=None,
        help="Optional base Calypso run/ dir whose setup.sh is sourced before Athena execution",
    )
    parser.add_argument(
        "--calypso-overlay",
        type=Path,
        default=None,
        help="Optional Calypso WorkDir overlay run/ dir; chains 'source <overlay>/setup.sh' after --calypso-run",
    )
    parser.add_argument(
        "--field-map",
        type=Path,
        default=DEFAULT_FIELD_MAP,
        help=f"Magnetic field map ROOT file for metadata provenance (default: {DEFAULT_FIELD_MAP})",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Optional input POOL file (default: standalone 1-event McEventSelector)",
    )
    parser.add_argument(
        "--calypso-source",
        type=Path,
        default=DEFAULT_CALYPSO_SOURCE,
        help=f"Calypso git worktree for SHA provenance (default: {DEFAULT_CALYPSO_SOURCE})",
    )
    parser.add_argument(
        "--tol",
        type=float,
        default=1e-6,
        help="Max allowed |t/X0_native - t/X0_json| tolerance (default: 1e-6)",
    )
    parser.add_argument(
        "--_subproc-worker",
        action="store_true",
        default=False,
        help=argparse.SUPPRESS,
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    needs_wrapper = (
        args.calypso_run is not None
        or args.calypso_overlay is not None
        or bool(args.assert_zero_overlaps)
        or bool(args.complete_fasernu04)
    )
    if needs_wrapper and not args._subproc_worker:
        forwarded = list(sys.argv[1:]) if argv is None else list(argv)
        return _run_in_subproc_wrapper(args, forwarded)
    return run_athena_dump(args)


if __name__ == "__main__":
    raise SystemExit(main())
