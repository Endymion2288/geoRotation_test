#!/usr/bin/env python3
"""Stage 15 Module M0a: Live Geant4 FASERNU-04 2D G4Navigator Material Raytracer.

Runs a 1-event live Athena 24.0.41 Geant4 simulation against the unmodified frozen
Tier-3 `feat/georotation-tracking-mr` (`17d5d485`) Calypso install (`FASERNU-04`,
`OFLCOND-FASER-05`, `OFLP200`, `FULL_DETECTORS`, `NumThreads=0`,
`ReleaseGeoModel=False`), invoking `stage15_probe_g4_2d_material_c` IN-PROCESS
inside a disposable 1-package `Simulation/FaserGeant4` diagnostic overlay
`libFaserGeant4.so` (verified via `/proc/self/maps` and opened via
`ctypes.CDLL(..., mode=RTLD_LOCAL | RTLD_LAZY | RTLD_NOLOAD)`).

Because `G4FaserAlg` lives in `libFaserGeant4.so` — which links static `libG4*.a`
with `-Wl,--exclude-libs,ALL` (zero `NEEDED` on `libAtlasGeant4Lib.so`) — probing
in-process via `RTLD_NOLOAD` on the already-loaded overlay `libFaserGeant4.so`
guarantees access to the exact `G4TransportationManager` singleton holding
`G4FaserAlg`'s live `FASERNU-04` `WorldVolume`. Use `--emit-cxx <path>` to emit
the audited C++ probe source for building the disposable overlay with zero
source duplication.

Produces two frozen artifacts under EOS `stage15_fasernu04_material/geometry/`:

1. `g4_fasernu04_sct_60x120.json.gz` (schema_version=1):
   - Exact `60 x 120` ACTS material-map grid
     (`x_F in [-122.87999725341797, +122.87999725341797] mm`,
      `y_F in [-126.08999633789062, +126.08999633789062] mm`)
     across all 4 SCT/IFT stations (`vol in {"2", "25", "27", "29"}`) and
     3 contiguous local plane windows (`lay in {"2", "4", "6"}`).
   - Exact `3 x 3` sub-ray midpoint quadrature cell averaging preserving `t/X0`,
     `t/L0`, mass/area, `Z`, and `Ar` identically to `Acts::MaterialSlab::averageLayers`.
   - Strict `SCT::` ancestor touchable-history mask (`0%` NdFeB yoke spillover,
     `max t/X0 < 0.25`, zero inter-station air double-counting).

2. `g4_fasernu04_2d_raytrace.json.gz` (schema_version=2, plus optional `.json` copy):
   - Fine `121 x 121` (`2.0 mm` pitch over `x_F, y_F in [-120.0, +120.0] mm`,
     `14,641` rays) 2D interval `t/X0` map across all 8 contiguous blocks
     (`B0_IFT_{core,air}`, `B1_VetoPb`, `B2_Dip0Trig`, `B3_S1_{core,air}`,
      `B4_Dip1Air`, `B5_S2_{core,air}`, `B6_Dip2Air`, `B7_S3_{core,air}`)
     spanning `z_F in [-1915.0, +2480.0] mm`.
   - Detailed 1D `axis_z_profile` at clean `(25.0, 0.0) mm` and `axis_z_profile_x0`
     at `(0.0, 0.0) mm`, plus `materials_catalog`.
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
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence


# ---------------------------------------------------------------------------
# Frozen Stage 15 M0a Constants (Blueprint Section 1 & Section 6.1)
# ---------------------------------------------------------------------------

SCT_SCHEMA_VERSION = 1
RAYTRACE_SCHEMA_VERSION = 2

DEFAULT_GEOMETRY = "FASERNU-04"
DEFAULT_CONDITIONS = "OFLCOND-FASER-05"
DEFAULT_DB_INSTANCE = "OFLP200"
DEFAULT_ATHENA_VERSION = "24.0.41"
DEFAULT_ATHENA_PLATFORM = "x86_64-el9-gcc13-opt"
FRAME_LABEL = "physical_faser_F_mm"

DEFAULT_TIER3_RUN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/"
    "sazhang_combined_mr/builds/feat_georotation_tracking_mr/run"
)
DEFAULT_ASETUP_FASER = Path("/eos/home-x/xcheng/FASER/geoRotation_calypso/asetup.faser")
DEFAULT_OUTPUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/geometry"
)
DEFAULT_SCT_FILENAME = "g4_fasernu04_sct_60x120.json.gz"
DEFAULT_RAYTRACE_FILENAME = "g4_fasernu04_2d_raytrace.json.gz"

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

SCT_ANCESTOR_PREFIX = "SCT::"
SUBRAYS_PER_CELL = 9
SCT_SUBRAY_OFFSETS: tuple[float, float, float] = (-1.0 / 3.0, 0.0, 1.0 / 3.0)

SCT_BINNING: dict[str, Any] = {
    "x_min_mm": -122.87999725341797,
    "x_max_mm": 122.87999725341797,
    "n_x": 60,
    "y_min_mm": -126.08999633789062,
    "y_max_mm": 126.08999633789062,
    "n_y": 120,
}

SCT_STATIONS_Z_F_MM: dict[str, float] = {
    "2": -1860.15,
    "25": 47.40,
    "27": 1237.40,
    "29": 2427.40,
}
SCT_STATION_ORDER: tuple[str, ...] = ("2", "25", "27", "29")

SCT_PLANE_WINDOWS_Z_LOCAL_MM: dict[str, tuple[float, float]] = {
    "2": (-50.0, -15.75),
    "4": (-15.75, 15.75),
    "6": (15.75, 50.0),
}
SCT_LAYER_ORDER: tuple[str, ...] = ("2", "4", "6")

MAX_ALLOWED_SCT_TX0 = 0.25
DEFAULT_STATION_PARITY_TOL = 1e-6

GRID_2D_SPEC: dict[str, Any] = {
    "x_min_mm": -120.0,
    "x_max_mm": 120.0,
    "nx": 121,
    "y_min_mm": -120.0,
    "y_max_mm": 120.0,
    "ny": 121,
    "pitch_mm": 2.0,
}

RAYTRACE_Z_RANGE_MM: tuple[float, float] = (-1915.0, 2480.0)
AXIS_Z_PROFILE_XY_F_MM: tuple[float, float] = (25.0, 0.0)
AXIS_Z_PROFILE_X0_XY_F_MM: tuple[float, float] = (0.0, 0.0)

RAYTRACE_BLOCKS: tuple[dict[str, Any], ...] = (
    {
        "block_idx": 0,
        "id": "B0_IFT",
        "label": "IFT Station 0",
        "z_min_mm": -1915.0,
        "z_max_mm": -1805.0,
        "split_core_air": True,
        "tx0_keys": ["B0_IFT_core", "B0_IFT_air"],
    },
    {
        "block_idx": 1,
        "id": "B1_VetoPb",
        "label": "Veto Scintillator + 100 mm Pb Radiator",
        "z_min_mm": -1805.0,
        "z_max_mm": -1580.0,
        "split_core_air": False,
        "tx0_keys": ["B1_VetoPb"],
    },
    {
        "block_idx": 2,
        "id": "B2_Dip0Trig",
        "label": "Dipole 0 Decay Volume + Windows + Trigger",
        "z_min_mm": -1580.0,
        "z_max_mm": 0.0,
        "split_core_air": False,
        "tx0_keys": ["B2_Dip0Trig"],
    },
    {
        "block_idx": 3,
        "id": "B3_S1",
        "label": "Tracker Station 1",
        "z_min_mm": 0.0,
        "z_max_mm": 95.0,
        "split_core_air": True,
        "tx0_keys": ["B3_S1_core", "B3_S1_air"],
    },
    {
        "block_idx": 4,
        "id": "B4_Dip1Air",
        "label": "Short Dipole 1 Air Gap (S1 to S2)",
        "z_min_mm": 95.0,
        "z_max_mm": 1190.0,
        "split_core_air": False,
        "tx0_keys": ["B4_Dip1Air"],
    },
    {
        "block_idx": 5,
        "id": "B5_S2",
        "label": "Tracker Station 2",
        "z_min_mm": 1190.0,
        "z_max_mm": 1285.0,
        "split_core_air": True,
        "tx0_keys": ["B5_S2_core", "B5_S2_air"],
    },
    {
        "block_idx": 6,
        "id": "B6_Dip2Air",
        "label": "Short Dipole 2 Air Gap (S2 to S3)",
        "z_min_mm": 1285.0,
        "z_max_mm": 2380.0,
        "split_core_air": False,
        "tx0_keys": ["B6_Dip2Air"],
    },
    {
        "block_idx": 7,
        "id": "B7_S3",
        "label": "Tracker Station 3",
        "z_min_mm": 2380.0,
        "z_max_mm": 2480.0,
        "split_core_air": True,
        "tx0_keys": ["B7_S3_core", "B7_S3_air"],
    },
)

EXPECTED_BLOCK_TX0_KEYS: tuple[str, ...] = tuple(
    key for blk in RAYTRACE_BLOCKS for key in blk["tx0_keys"]
)

AIR_MATERIAL_NAMES: frozenset[str] = frozenset({"Air", "G4_AIR", "std::Air"})

REQUIRED_SCT_TOP_KEYS: tuple[str, ...] = (
    "schema_version",
    "geometry",
    "conditions",
    "frame",
    "subrays_per_cell",
    "binning",
    "plane_windows_z_local_mm",
    "materials_catalog",
    "stations",
    "station_parity_max_abs_diff_tx0",
)

REQUIRED_RAYTRACE_TOP_KEYS: tuple[str, ...] = (
    "schema_version",
    "geometry",
    "conditions",
    "frame",
    "grid_2d",
    "blocks_definition",
    "blocks_tx0",
    "axis_z_profile",
    "axis_z_profile_x0",
    "materials_catalog",
)

KEY_G4_LIB_KEYWORDS: tuple[str, ...] = (
    "AtlasGeant4",
    "FaserGeant4",
    "G4Faser",
    "FaserSCT",
    "FaserGeoModel",
)

OVERLAY_LIB_NAME = "libFaserGeant4.so"
RTLD_LAZY = int(getattr(os, "RTLD_LAZY", 1))
RTLD_NOLOAD = int(getattr(os, "RTLD_NOLOAD", 4))
RTLD_NOLOAD_MODE = int(ctypes.RTLD_LOCAL) | RTLD_LAZY | RTLD_NOLOAD


# ---------------------------------------------------------------------------
# Pure-Python Reference Material, Averaging, Ancestor Filter & Schema Helpers
# ---------------------------------------------------------------------------

def _clean_zero(val: float) -> float:
    return 0.0 if val == 0.0 else float(val)


def is_air_material(material_name: str) -> bool:
    """Return True if a Geant4 material name represents air."""
    return str(material_name) in AIR_MATERIAL_NAMES


def has_sct_ancestor(
    ancestor_lv_names: Sequence[str],
    *,
    prefix: str = SCT_ANCESTOR_PREFIX,
) -> bool:
    """Return True iff any logical-volume name in the touchable ancestry starts with `prefix`."""
    for name in ancestor_lv_names:
        if isinstance(name, str) and name.startswith(prefix):
            return True
    return False


def g4_material_to_acts(
    radlen_mm: float,
    nuclear_inter_len_mm: float,
    density_g_cm3: float,
    elements: Sequence[Mapping[str, Any]],
) -> dict[str, float]:
    """Convert Geant4 material properties to exact ACTS slab parameters.

    Formulas (Blueprint Section 1.1):
      - `X0` = `radlen_mm` [mm]
      - `L0` = `nuclear_inter_len_mm` [mm]
      - `rho` = `density_g_cm3` [g/cm^3]
      - `n_tot = sum(w_e / A_e)` [mol/g]
      - `Ar = 1 / n_tot` [g/mol]
      - `Z = sum((w_e / A_e) * Z_e) / n_tot`
      - `molarRho = (rho * 1e-3) / Ar` [mol/mm^3]
    """
    x0 = float(radlen_mm)
    l0 = float(nuclear_inter_len_mm)
    rho = float(density_g_cm3)

    if (not math.isfinite(x0)) or x0 <= 0.0 or (not math.isfinite(rho)) or rho <= 0.0:
        return {"X0": 0.0, "L0": 0.0, "Ar": 0.0, "Z": 0.0, "molarRho": 0.0}

    n_tot = 0.0
    z_num = 0.0
    for elem in elements:
        w_e = float(elem["mass_fraction"])
        a_e = float(elem["A_g_mol"])
        z_e = float(elem["Z"])
        if w_e <= 0.0 or a_e <= 0.0:
            continue
        moles_per_g = w_e / a_e
        n_tot += moles_per_g
        z_num += moles_per_g * z_e

    if (not math.isfinite(n_tot)) or n_tot <= 0.0:
        return {"X0": 0.0, "L0": 0.0, "Ar": 0.0, "Z": 0.0, "molarRho": 0.0}

    ar = 1.0 / n_tot
    z_eff = z_num / n_tot
    molar_rho = (rho * 1.0e-3) / ar
    l0_clean = l0 if (math.isfinite(l0) and l0 > 0.0) else 0.0
    return {
        "X0": _clean_zero(x0),
        "L0": _clean_zero(l0_clean),
        "Ar": _clean_zero(ar),
        "Z": _clean_zero(z_eff),
        "molarRho": _clean_zero(molar_rho),
    }


def subray_coordinates_for_cell(
    ix: int,
    iy: int,
    binning: Mapping[str, Any] = SCT_BINNING,
    offsets: Sequence[float] = SCT_SUBRAY_OFFSETS,
) -> list[tuple[float, float]]:
    """Return the exact 3x3 midpoint-quadrature (x_F, y_F) [mm] sub-rays for cell (ix, iy).

    Partitions `[x_c - dx/2, x_c + dx/2] x [y_c - dy/2, y_c + dy/2]` into 9 equal
    `(dx/3) x (dy/3)` sub-cells centered at `(x_c + alpha*dx, y_c + beta*dy)` for
    `alpha, beta in {-1/3, 0, +1/3}`.
    """
    n_x = int(binning["n_x"])
    n_y = int(binning["n_y"])
    if ix < 0 or ix >= n_x:
        raise ValueError(f"ix={ix} out of range [0, {n_x})")
    if iy < 0 or iy >= n_y:
        raise ValueError(f"iy={iy} out of range [0, {n_y})")
    x_min = float(binning["x_min_mm"])
    x_max = float(binning["x_max_mm"])
    y_min = float(binning["y_min_mm"])
    y_max = float(binning["y_max_mm"])
    dx = (x_max - x_min) / float(n_x)
    dy = (y_max - y_min) / float(n_y)
    x_c = x_min + (float(ix) + 0.5) * dx
    y_c = y_min + (float(iy) + 0.5) * dy
    coords: list[tuple[float, float]] = []
    for beta in offsets:
        y_sub = y_c + float(beta) * dy
        for alpha in offsets:
            x_sub = x_c + float(alpha) * dx
            coords.append((x_sub, y_sub))
    return coords


def average_subray_slabs(
    subray_steps_list: Sequence[Sequence[Mapping[str, Any]]],
    *,
    n_subrays: int = SUBRAYS_PER_CELL,
) -> list[float]:
    """Exact moment-preserving cell average over `n_subrays` sub-rays.

    Each element of `subray_steps_list` is a sequence of step dicts with keys
    `dz_mm`, `X0`, `L0`, `Ar`, `Z`, `molarRho` (and optional `accepted`, default True).
    Returns `[X0_avg, L0_avg, Ar_avg, Z_avg, molarRho_avg, thickness]` preserving
    exact cell-averaged `t/X0`, `t/L0`, mass/area, `Z`, and `Ar` identically to
    `Acts::MaterialSlab::averageLayers`.
    """
    if n_subrays <= 0:
        raise ValueError(f"n_subrays must be positive, got {n_subrays}")
    if len(subray_steps_list) > n_subrays:
        raise ValueError(
            f"Received {len(subray_steps_list)} sub-rays, exceeding n_subrays={n_subrays}"
        )

    sum_t = 0.0
    sum_x0 = 0.0
    sum_l0 = 0.0
    sum_n = 0.0
    sum_m = 0.0
    sum_z = 0.0

    for steps in subray_steps_list:
        for st in steps:
            if not st.get("accepted", True):
                continue
            dz = float(st["dz_mm"])
            x0 = float(st["X0"])
            l0 = float(st.get("L0", 0.0))
            ar = float(st["Ar"])
            z_eff = float(st["Z"])
            m_rho = float(st["molarRho"])
            if dz <= 0.0 or x0 <= 0.0 or m_rho <= 0.0:
                continue
            sum_t += dz
            sum_x0 += dz / x0
            if l0 > 0.0 and math.isfinite(l0):
                sum_l0 += dz / l0
            dn = dz * m_rho
            sum_n += dn
            sum_m += dn * ar
            sum_z += dn * z_eff

    inv_n = 1.0 / float(n_subrays)
    m_t = sum_t * inv_n
    m_x0 = sum_x0 * inv_n
    m_l0 = sum_l0 * inv_n
    m_n = sum_n * inv_n
    m_m = sum_m * inv_n
    m_z = sum_z * inv_n

    if m_t <= 0.0 or m_x0 <= 0.0 or m_n <= 0.0:
        return [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]

    x0_avg = m_t / m_x0
    l0_avg = (m_t / m_l0) if m_l0 > 0.0 else 0.0
    ar_avg = m_m / m_n
    z_avg = m_z / m_n
    m_rho_avg = m_n / m_t
    return [
        _clean_zero(x0_avg),
        _clean_zero(l0_avg),
        _clean_zero(ar_avg),
        _clean_zero(z_avg),
        _clean_zero(m_rho_avg),
        _clean_zero(m_t),
    ]


def slab_t_over_x0(slab: Sequence[float]) -> float:
    """Compute `t / X0` from a 6-element `[X0, L0, Ar, Z, molarRho, thickness]` slab."""
    if len(slab) != 6:
        raise ValueError(f"Expected 6-element slab, got length {len(slab)}")
    x0 = float(slab[0])
    t = float(slab[5])
    if t <= 0.0 or x0 <= 0.0:
        return 0.0
    return t / x0


def xy_to_sct_cell_index(
    x_f_mm: float,
    y_f_mm: float,
    binning: Mapping[str, Any] = SCT_BINNING,
) -> tuple[int, int]:
    """Return `(ix, iy)` cell indices in the `60 x 120` SCT binning for `(x_F, y_F)` [mm]."""
    n_x = int(binning["n_x"])
    n_y = int(binning["n_y"])
    x_min = float(binning["x_min_mm"])
    x_max = float(binning["x_max_mm"])
    y_min = float(binning["y_min_mm"])
    y_max = float(binning["y_max_mm"])
    dx = (x_max - x_min) / float(n_x)
    dy = (y_max - y_min) / float(n_y)
    ix = max(0, min(n_x - 1, int(math.floor((float(x_f_mm) - x_min) / dx))))
    iy = max(0, min(n_y - 1, int(math.floor((float(y_f_mm) - y_min) / dy))))
    return ix, iy


def compute_station_parity_and_stats(
    stations: Mapping[str, Any],
    binning: Mapping[str, Any] = SCT_BINNING,
) -> dict[str, Any]:
    """Compute cross-station `t/X0` parity and summary statistics across all 4 stations."""
    n_x = int(binning["n_x"])
    n_y = int(binning["n_y"])
    ix_25, iy_0 = xy_to_sct_cell_index(25.0, 0.0, binning)

    station_max_tx0: dict[str, float] = {vol: 0.0 for vol in SCT_STATION_ORDER}
    station_tx0_25_0: dict[str, float] = {vol: 0.0 for vol in SCT_STATION_ORDER}
    station_nonzero_cells: dict[str, int] = {vol: 0 for vol in SCT_STATION_ORDER}
    pairwise_max_diff: dict[str, float] = {}
    for i, vol_a in enumerate(SCT_STATION_ORDER):
        for vol_b in SCT_STATION_ORDER[i + 1 :]:
            pairwise_max_diff[f"{vol_a}_vs_{vol_b}"] = 0.0

    global_max_tx0 = 0.0
    max_parity_diff = 0.0

    for lay in SCT_LAYER_ORDER:
        lay_grids = {vol: stations[vol]["layers"][lay] for vol in SCT_STATION_ORDER}
        for iy in range(n_y):
            for ix in range(n_x):
                tx0_vals: dict[str, float] = {}
                for vol in SCT_STATION_ORDER:
                    slab = lay_grids[vol][iy][ix]
                    tx0 = slab_t_over_x0(slab)
                    tx0_vals[vol] = tx0
                    if float(slab[5]) > 0.0:
                        station_nonzero_cells[vol] += 1
                    if tx0 > station_max_tx0[vol]:
                        station_max_tx0[vol] = tx0
                    if tx0 > global_max_tx0:
                        global_max_tx0 = tx0
                    if ix == ix_25 and iy == iy_0:
                        station_tx0_25_0[vol] += tx0

                v_min = min(tx0_vals.values())
                v_max = max(tx0_vals.values())
                spread = v_max - v_min
                if spread > max_parity_diff:
                    max_parity_diff = spread
                for i, vol_a in enumerate(SCT_STATION_ORDER):
                    va = tx0_vals[vol_a]
                    for vol_b in SCT_STATION_ORDER[i + 1 :]:
                        diff = abs(va - tx0_vals[vol_b])
                        pair_key = f"{vol_a}_vs_{vol_b}"
                        if diff > pairwise_max_diff[pair_key]:
                            pairwise_max_diff[pair_key] = diff

    return {
        "station_parity_max_abs_diff_tx0": _clean_zero(max_parity_diff),
        "pairwise_max_abs_diff_tx0": {k: _clean_zero(v) for k, v in pairwise_max_diff.items()},
        "station_max_tx0": {k: _clean_zero(v) for k, v in station_max_tx0.items()},
        "global_max_tx0": _clean_zero(global_max_tx0),
        "station_tx0_at_25_0": {k: _clean_zero(v) for k, v in station_tx0_25_0.items()},
        "n_nonzero_cells_per_station": station_nonzero_cells,
        "n_sct_rays_per_station": n_x * n_y * SUBRAYS_PER_CELL,
        "n_sct_rays_total": len(SCT_STATION_ORDER) * n_x * n_y * SUBRAYS_PER_CELL,
    }


def build_sct_60x120_document(
    raw_sct: Mapping[str, Any],
    *,
    geometry: str = DEFAULT_GEOMETRY,
    conditions: str = DEFAULT_CONDITIONS,
    provenance: Mapping[str, Any] | None = None,
    created_utc: str | None = None,
) -> dict[str, Any]:
    """Assemble the frozen `g4_fasernu04_sct_60x120.json.gz` (schema_version=1) payload."""
    binning = dict(SCT_BINNING)
    plane_windows = {k: [float(v[0]), float(v[1])] for k, v in SCT_PLANE_WINDOWS_Z_LOCAL_MM.items()}

    raw_stations = raw_sct.get("stations")
    if not isinstance(raw_stations, Mapping):
        raise ValueError("raw_sct missing 'stations' mapping")

    stations_out: dict[str, Any] = {}
    for vol in SCT_STATION_ORDER:
        if vol not in raw_stations:
            raise ValueError(f"raw_sct missing station '{vol}'")
        st_in = raw_stations[vol]
        z_center = float(st_in.get("z_center_mm", SCT_STATIONS_Z_F_MM[vol]))
        layers_in = st_in.get("layers")
        if not isinstance(layers_in, Mapping):
            raise ValueError(f"raw_sct station '{vol}' missing 'layers' mapping")
        layers_out: dict[str, Any] = {}
        for lay in SCT_LAYER_ORDER:
            if lay not in layers_in:
                raise ValueError(f"raw_sct station '{vol}' missing layer '{lay}'")
            layers_out[lay] = layers_in[lay]
        stations_out[vol] = {
            "z_center_mm": _clean_zero(z_center),
            "layers": layers_out,
        }

    stats = compute_station_parity_and_stats(stations_out, binning)
    doc: dict[str, Any] = {
        "schema_version": SCT_SCHEMA_VERSION,
        "created_utc": created_utc or datetime.now(timezone.utc).isoformat(),
        "geometry": str(geometry),
        "conditions": str(conditions),
        "frame": FRAME_LABEL,
        "subrays_per_cell": SUBRAYS_PER_CELL,
        "binning": binning,
        "plane_windows_z_local_mm": plane_windows,
        "materials_catalog": dict(raw_sct.get("materials_catalog", {})),
        "stations": stations_out,
        "station_parity_max_abs_diff_tx0": stats["station_parity_max_abs_diff_tx0"],
        "validation_summary": stats,
    }
    if provenance is not None:
        doc["provenance"] = dict(provenance)
    return doc


def validate_sct_60x120_document(
    doc: Mapping[str, Any],
    *,
    max_tx0: float = MAX_ALLOWED_SCT_TX0,
    parity_tol: float = DEFAULT_STATION_PARITY_TOL,
    strict_parity: bool = True,
) -> dict[str, Any]:
    """Validate `g4_fasernu04_sct_60x120.json.gz` against all Stage 15 G-M0 (part 1) gates."""
    for key in REQUIRED_SCT_TOP_KEYS:
        if key not in doc:
            raise ValueError(f"SCT 60x120 document missing required top-level key '{key}'")

    if doc["schema_version"] != SCT_SCHEMA_VERSION:
        raise ValueError(
            f"Expected schema_version={SCT_SCHEMA_VERSION}, got {doc['schema_version']!r}"
        )
    if int(doc["subrays_per_cell"]) != SUBRAYS_PER_CELL:
        raise ValueError(
            f"Expected subrays_per_cell={SUBRAYS_PER_CELL}, got {doc['subrays_per_cell']!r}"
        )
    if str(doc["frame"]) != FRAME_LABEL:
        raise ValueError(f"Expected frame='{FRAME_LABEL}', got {doc['frame']!r}")

    binning = doc["binning"]
    for bkey, expected_val in SCT_BINNING.items():
        if bkey not in binning:
            raise ValueError(f"SCT binning missing key '{bkey}'")
        if isinstance(expected_val, int):
            if int(binning[bkey]) != expected_val:
                raise ValueError(f"SCT binning['{bkey}']={binning[bkey]} != {expected_val}")
        else:
            if abs(float(binning[bkey]) - float(expected_val)) > 1e-9:
                raise ValueError(f"SCT binning['{bkey}']={binning[bkey]} != {expected_val}")

    plane_wins = doc["plane_windows_z_local_mm"]
    if set(plane_wins.keys()) != set(SCT_LAYER_ORDER):
        raise ValueError(
            f"plane_windows_z_local_mm keys {sorted(plane_wins.keys())} != {list(SCT_LAYER_ORDER)}"
        )
    for lay, (exp_lo, exp_hi) in SCT_PLANE_WINDOWS_Z_LOCAL_MM.items():
        win = plane_wins[lay]
        if len(win) != 2 or abs(float(win[0]) - exp_lo) > 1e-9 or abs(float(win[1]) - exp_hi) > 1e-9:
            raise ValueError(f"plane_windows_z_local_mm['{lay}']={win!r} != [{exp_lo}, {exp_hi}]")

    stations = doc["stations"]
    if not isinstance(stations, Mapping) or set(stations.keys()) != set(SCT_STATION_ORDER):
        raise ValueError(
            f"Expected stations keys {list(SCT_STATION_ORDER)}, got "
            f"{sorted(stations.keys()) if isinstance(stations, Mapping) else type(stations)}"
        )

    n_x = int(SCT_BINNING["n_x"])
    n_y = int(SCT_BINNING["n_y"])
    for vol in SCT_STATION_ORDER:
        st = stations[vol]
        z_c = float(st["z_center_mm"])
        if abs(z_c - SCT_STATIONS_Z_F_MM[vol]) > 1e-6:
            raise ValueError(
                f"Station '{vol}' z_center_mm={z_c} != expected {SCT_STATIONS_Z_F_MM[vol]}"
            )
        layers = st.get("layers")
        if not isinstance(layers, Mapping) or set(layers.keys()) != set(SCT_LAYER_ORDER):
            raise ValueError(f"Station '{vol}' layers keys mismatch")
        for lay in SCT_LAYER_ORDER:
            grid = layers[lay]
            if not isinstance(grid, list) or len(grid) != n_y:
                raise ValueError(
                    f"Station '{vol}' layer '{lay}' expected {n_y} rows, got "
                    f"{len(grid) if isinstance(grid, list) else type(grid)}"
                )
            for iy, row in enumerate(grid):
                if not isinstance(row, list) or len(row) != n_x:
                    raise ValueError(
                        f"Station '{vol}' layer '{lay}' row {iy} expected {n_x} cols, got "
                        f"{len(row) if isinstance(row, list) else type(row)}"
                    )
                for ix, slab in enumerate(row):
                    if not isinstance(slab, (list, tuple)) or len(slab) != 6:
                        raise ValueError(
                            f"Station '{vol}' layer '{lay}' cell ({iy},{ix}) expected 6 floats"
                        )
                    for k_idx, val in enumerate(slab):
                        fv = float(val)
                        if (not math.isfinite(fv)) or fv < 0.0:
                            raise ValueError(
                                f"Non-finite/negative slab entry at vol={vol} lay={lay} "
                                f"({iy},{ix})[{k_idx}]={val!r}"
                            )
                    tx0 = slab_t_over_x0(slab)
                    if tx0 >= max_tx0:
                        raise ValueError(
                            f"NdFeB yoke/chimera spillover detected at vol={vol} lay={lay} "
                            f"(iy={iy}, ix={ix}): t/X0={tx0:.6f} >= {max_tx0:.6f}"
                        )

    stats = compute_station_parity_and_stats(stations, SCT_BINNING)
    recorded_parity = float(doc["station_parity_max_abs_diff_tx0"])
    if abs(recorded_parity - stats["station_parity_max_abs_diff_tx0"]) > 1e-12:
        raise ValueError(
            f"Recorded station_parity_max_abs_diff_tx0={recorded_parity:.3e} does not match "
            f"recomputed value {stats['station_parity_max_abs_diff_tx0']:.3e}"
        )
    if strict_parity and stats["station_parity_max_abs_diff_tx0"] >= parity_tol:
        raise ValueError(
            f"Station parity check FAILED: max |delta(t/X0)| = "
            f"{stats['station_parity_max_abs_diff_tx0']:.3e} >= tol={parity_tol:.3e} "
            f"(pairwise={stats['pairwise_max_abs_diff_tx0']})"
        )

    mat_cat = doc["materials_catalog"]
    if not isinstance(mat_cat, Mapping) or len(mat_cat) == 0:
        raise ValueError("materials_catalog must be a non-empty mapping")

    return stats


def build_2d_raytrace_document(
    raw_raytrace: Mapping[str, Any],
    *,
    geometry: str = DEFAULT_GEOMETRY,
    conditions: str = DEFAULT_CONDITIONS,
    provenance: Mapping[str, Any] | None = None,
    created_utc: str | None = None,
) -> dict[str, Any]:
    """Assemble the frozen `g4_fasernu04_2d_raytrace.json.gz` (schema_version=2) payload."""
    blocks_tx0_in = raw_raytrace.get("blocks_tx0")
    if not isinstance(blocks_tx0_in, Mapping):
        raise ValueError("raw_raytrace missing 'blocks_tx0' mapping")

    blocks_tx0_out: dict[str, list[float]] = {}
    for key in EXPECTED_BLOCK_TX0_KEYS:
        if key not in blocks_tx0_in:
            raise ValueError(f"raw_raytrace['blocks_tx0'] missing key '{key}'")
        blocks_tx0_out[key] = list(blocks_tx0_in[key])

    axis_prof = list(raw_raytrace.get("axis_z_profile", []))
    axis_prof_x0 = list(raw_raytrace.get("axis_z_profile_x0", []))

    n_rays = int(GRID_2D_SPEC["nx"]) * int(GRID_2D_SPEC["ny"])
    block_stats: dict[str, dict[str, float]] = {}
    for key, arr in blocks_tx0_out.items():
        if arr:
            block_stats[key] = {
                "min_tx0": _clean_zero(min(arr)),
                "max_tx0": _clean_zero(max(arr)),
                "mean_tx0": _clean_zero(sum(arr) / float(len(arr))),
            }

    doc: dict[str, Any] = {
        "schema_version": RAYTRACE_SCHEMA_VERSION,
        "created_utc": created_utc or datetime.now(timezone.utc).isoformat(),
        "geometry": str(geometry),
        "conditions": str(conditions),
        "frame": FRAME_LABEL,
        "z_range_mm": [RAYTRACE_Z_RANGE_MM[0], RAYTRACE_Z_RANGE_MM[1]],
        "grid_2d": dict(GRID_2D_SPEC),
        "blocks_definition": [dict(blk) for blk in RAYTRACE_BLOCKS],
        "blocks_tx0": blocks_tx0_out,
        "axis_z_profile_xy_F_mm": [AXIS_Z_PROFILE_XY_F_MM[0], AXIS_Z_PROFILE_XY_F_MM[1]],
        "axis_z_profile": axis_prof,
        "axis_z_profile_x0_xy_F_mm": [AXIS_Z_PROFILE_X0_XY_F_MM[0], AXIS_Z_PROFILE_X0_XY_F_MM[1]],
        "axis_z_profile_x0": axis_prof_x0,
        "materials_catalog": dict(raw_raytrace.get("materials_catalog", {})),
        "validation_summary": {
            "n_grid_rays": n_rays,
            "n_blocks": len(RAYTRACE_BLOCKS),
            "n_tx0_arrays": len(blocks_tx0_out),
            "n_axis_z_segments": len(axis_prof),
            "n_axis_z_x0_segments": len(axis_prof_x0),
            "axis_total_tx0": _clean_zero(axis_prof[-1]["cum_X0"]) if axis_prof else 0.0,
            "axis_x0_total_tx0": _clean_zero(axis_prof_x0[-1]["cum_X0"]) if axis_prof_x0 else 0.0,
            "blocks_stats": block_stats,
        },
    }
    if provenance is not None:
        doc["provenance"] = dict(provenance)
    return doc


def _validate_axis_profile(name: str, segments: Sequence[Mapping[str, Any]]) -> float:
    if not isinstance(segments, list) or len(segments) == 0:
        raise ValueError(f"{name} must be a non-empty list of z-segments")
    prev_z1 = RAYTRACE_Z_RANGE_MM[0]
    cum_x0 = 0.0
    required_seg_keys = ("z0_mm", "z1_mm", "dz_mm", "volume", "material", "X0", "cum_X0")
    for idx, seg in enumerate(segments):
        for sk in required_seg_keys:
            if sk not in seg:
                raise ValueError(f"{name}[{idx}] missing required key '{sk}'")
        z0 = float(seg["z0_mm"])
        z1 = float(seg["z1_mm"])
        dz = float(seg["dz_mm"])
        x0 = float(seg["X0"])
        if not (math.isfinite(z0) and math.isfinite(z1) and math.isfinite(dz) and math.isfinite(x0)):
            raise ValueError(f"{name}[{idx}] contains non-finite numeric fields")
        if z1 <= z0 or abs((z1 - z0) - dz) > 1e-4:
            raise ValueError(f"{name}[{idx}] invalid z bounds [{z0}, {z1}] vs dz={dz}")
        if x0 < 0.0:
            raise ValueError(f"{name}[{idx}] negative X0={x0}")
        if abs(z0 - prev_z1) > 1e-3:
            raise ValueError(
                f"{name}[{idx}] non-contiguous z0={z0:.6f} vs previous z1={prev_z1:.6f}"
            )
        cum_x0 += x0
        if abs(float(seg["cum_X0"]) - cum_x0) > 1e-6 * max(1.0, cum_x0):
            raise ValueError(
                f"{name}[{idx}] cum_X0={seg['cum_X0']} inconsistent with running sum {cum_x0}"
            )
        prev_z1 = z1
    if abs(prev_z1 - RAYTRACE_Z_RANGE_MM[1]) > 1e-3:
        raise ValueError(
            f"{name} ends at z={prev_z1:.6f}, expected {RAYTRACE_Z_RANGE_MM[1]:.6f}"
        )
    return cum_x0


def validate_2d_raytrace_document(doc: Mapping[str, Any]) -> dict[str, Any]:
    """Validate `g4_fasernu04_2d_raytrace.json.gz` against all Stage 15 G-M0 (part 1) gates."""
    for key in REQUIRED_RAYTRACE_TOP_KEYS:
        if key not in doc:
            raise ValueError(f"2D raytrace document missing required top-level key '{key}'")

    if doc["schema_version"] != RAYTRACE_SCHEMA_VERSION:
        raise ValueError(
            f"Expected schema_version={RAYTRACE_SCHEMA_VERSION}, got {doc['schema_version']!r}"
        )
    if str(doc["frame"]) != FRAME_LABEL:
        raise ValueError(f"Expected frame='{FRAME_LABEL}', got {doc['frame']!r}")

    grid = doc["grid_2d"]
    for gkey, expected_val in GRID_2D_SPEC.items():
        if gkey not in grid:
            raise ValueError(f"grid_2d missing key '{gkey}'")
        if isinstance(expected_val, int):
            if int(grid[gkey]) != expected_val:
                raise ValueError(f"grid_2d['{gkey}']={grid[gkey]} != {expected_val}")
        else:
            if abs(float(grid[gkey]) - float(expected_val)) > 1e-9:
                raise ValueError(f"grid_2d['{gkey}']={grid[gkey]} != {expected_val}")

    blocks_def = doc["blocks_definition"]
    if not isinstance(blocks_def, list) or len(blocks_def) != len(RAYTRACE_BLOCKS):
        raise ValueError(
            f"Expected {len(RAYTRACE_BLOCKS)} blocks_definition entries, got "
            f"{len(blocks_def) if isinstance(blocks_def, list) else type(blocks_def)}"
        )
    prev_z = RAYTRACE_Z_RANGE_MM[0]
    for idx, (blk, exp_blk) in enumerate(zip(blocks_def, RAYTRACE_BLOCKS)):
        if blk.get("id") != exp_blk["id"]:
            raise ValueError(f"blocks_definition[{idx}] id={blk.get('id')!r} != {exp_blk['id']!r}")
        z0 = float(blk["z_min_mm"])
        z1 = float(blk["z_max_mm"])
        if abs(z0 - prev_z) > 1e-9 or abs(z0 - exp_blk["z_min_mm"]) > 1e-9 or abs(z1 - exp_blk["z_max_mm"]) > 1e-9:
            raise ValueError(
                f"blocks_definition[{idx}] z-range [{z0}, {z1}] breaks contiguity or "
                f"differs from [{exp_blk['z_min_mm']}, {exp_blk['z_max_mm']}]"
            )
        prev_z = z1
    if abs(prev_z - RAYTRACE_Z_RANGE_MM[1]) > 1e-9:
        raise ValueError(f"blocks_definition ends at {prev_z}, expected {RAYTRACE_Z_RANGE_MM[1]}")

    blocks_tx0 = doc["blocks_tx0"]
    if not isinstance(blocks_tx0, Mapping) or set(blocks_tx0.keys()) != set(EXPECTED_BLOCK_TX0_KEYS):
        raise ValueError(
            f"blocks_tx0 keys mismatch: got "
            f"{sorted(blocks_tx0.keys()) if isinstance(blocks_tx0, Mapping) else type(blocks_tx0)}, "
            f"expected {sorted(EXPECTED_BLOCK_TX0_KEYS)}"
        )

    n_expected = int(GRID_2D_SPEC["nx"]) * int(GRID_2D_SPEC["ny"])
    for key in EXPECTED_BLOCK_TX0_KEYS:
        arr = blocks_tx0[key]
        if not isinstance(arr, list) or len(arr) != n_expected:
            raise ValueError(
                f"blocks_tx0['{key}'] expected length {n_expected}, got "
                f"{len(arr) if isinstance(arr, list) else type(arr)}"
            )
        for idx, val in enumerate(arr):
            fv = float(val)
            if (not math.isfinite(fv)) or fv < 0.0:
                raise ValueError(
                    f"blocks_tx0['{key}'][{idx}] non-finite or negative value: {val!r}"
                )

    axis_total = _validate_axis_profile("axis_z_profile", doc["axis_z_profile"])
    axis_x0_total = _validate_axis_profile("axis_z_profile_x0", doc["axis_z_profile_x0"])

    mat_cat = doc["materials_catalog"]
    if not isinstance(mat_cat, Mapping) or len(mat_cat) == 0:
        raise ValueError("materials_catalog must be a non-empty mapping")

    for prof_name in ("axis_z_profile", "axis_z_profile_x0"):
        for idx, seg in enumerate(doc[prof_name]):
            mat_name = seg.get("material")
            if mat_name not in mat_cat:
                raise ValueError(
                    f"{prof_name}[{idx}] material {mat_name!r} missing from materials_catalog "
                    f"(catalog keys={sorted(mat_cat.keys())})"
                )

    return {
        "n_grid_rays": n_expected,
        "n_tx0_arrays": len(blocks_tx0),
        "axis_total_tx0": axis_total,
        "axis_x0_total_tx0": axis_x0_total,
        "n_materials": len(mat_cat),
    }


# ---------------------------------------------------------------------------
# Atomic JSON / Deterministic Gzip Writers & Provenance Helpers
# ---------------------------------------------------------------------------

def atomic_write_text(path: Path, text: str) -> None:
    """Atomically write UTF-8 text to `path` via a same-directory temp file + `os.replace`."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def atomic_write_json(path: Path, doc: Mapping[str, Any], *, compact: bool = True) -> None:
    """Atomically write a JSON document (compact by default)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        with tmp.open("w", encoding="utf-8") as fout:
            if compact:
                json.dump(doc, fout, separators=(",", ":"), allow_nan=False)
            else:
                json.dump(doc, fout, indent=2, allow_nan=False)
            fout.write("\n")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def atomic_write_json_gz(path: Path, doc: Mapping[str, Any]) -> None:
    """Atomically write a deterministic (`mtime=0`) gzipped compact JSON document."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        raw_bytes = (json.dumps(doc, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
        with tmp.open("wb") as raw_out:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw_out, mtime=0) as gz_out:
                gz_out.write(raw_bytes)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _parse_mapped_file_paths(maps_path: Path = Path("/proc/self/maps")) -> list[str]:
    """Return unique file-backed paths from `/proc/self/maps` (preserving first-seen order)."""
    text = maps_path.read_text(encoding="utf-8", errors="replace")
    seen: set[str] = set()
    paths: list[str] = []
    for line in text.splitlines():
        parts = line.split(None, 5)
        if len(parts) < 6:
            continue
        mapped = parts[5].strip()
        if not mapped or mapped.startswith("[") or mapped.endswith(" (deleted)"):
            continue
        if mapped not in seen:
            seen.add(mapped)
            paths.append(mapped)
    return paths


def _file_identity_key(path: Path) -> tuple[str, Any]:
    """Return `(st_dev, st_ino)` identity when file exists, else resolved path string."""
    try:
        st = path.stat()
        return ("stat", (st.st_dev, st.st_ino))
    except OSError:
        return ("path", str(path.resolve()))


def verify_probe_lib_mapped(
    probe_lib: Path,
    *,
    maps_path: Path = Path("/proc/self/maps"),
) -> Path:
    """Verify via `/proc/self/maps` that the exact resolved `probe_lib` is ALREADY mapped.

    Fails fast if:
      - `probe_lib` is not mapped in the live process (e.g. frozen Tier-3 `libFaserGeant4.so`
        was loaded instead, or `G4FaserAlg` has not loaded `libFaserGeant4.so` yet), or
      - another distinct shared library with the same filename is mapped simultaneously.
    """
    expected_resolved = Path(probe_lib).resolve()
    expected_name = expected_resolved.name
    expected_names = {expected_name, Path(probe_lib).name}
    expected_key = _file_identity_key(expected_resolved)
    expected_str = str(expected_resolved)

    try:
        mapped_paths = _parse_mapped_file_paths(maps_path)
    except OSError as exc:
        raise RuntimeError(
            f"Unable to read process memory maps '{maps_path}' to verify probe library "
            f"'{expected_resolved}': {exc}"
        ) from exc

    matched_path: Path | None = None
    conflicting_same_name: list[str] = []

    for mapped_str in mapped_paths:
        mp = Path(mapped_str)
        mp_resolved_str = str(mp.resolve())
        is_exact_match = (
            mapped_str == expected_str
            or mp_resolved_str == expected_str
            or (expected_key[0] == "stat" and _file_identity_key(mp) == expected_key)
        )
        if is_exact_match:
            if matched_path is None:
                matched_path = mp
            continue
        if mp.name in expected_names:
            conflicting_same_name.append(mapped_str)

    if matched_path is None:
        if conflicting_same_name:
            raise RuntimeError(
                f"Expected diagnostic overlay probe library '{expected_resolved}' is NOT mapped "
                f"in {maps_path}; conflicting loaded '{expected_name}' found instead: "
                f"{conflicting_same_name}. Ensure --overlay-run setup.sh prepends overlay lib/ "
                f"ahead of frozen Tier-3 Calypso in LD_LIBRARY_PATH."
            )
        raise RuntimeError(
            f"Expected diagnostic overlay probe library '{expected_resolved}' is NOT mapped "
            f"in {maps_path} (no '{expected_name}' loaded in process; ensure G4FaserAlg ran "
            f"before Stage15G4MaterialProbeAlg)."
        )

    if conflicting_same_name:
        raise RuntimeError(
            f"Multiple distinct '{expected_name}' libraries are mapped simultaneously in "
            f"{maps_path}: expected '{matched_path}' AND conflicting {conflicting_same_name}. "
            f"Refusing to probe because dual Geant4 singletons may exist."
        )

    return matched_path


def open_loaded_shared_lib(
    probe_lib: Path,
    *,
    maps_path: Path = Path("/proc/self/maps"),
) -> ctypes.CDLL:
    """Open an ALREADY-LOADED shared library with `RTLD_LOCAL | RTLD_LAZY | RTLD_NOLOAD`.

    First verifies via `/proc/self/maps` that the exact `probe_lib` is mapped (and no
    conflicting copy with the same filename is mapped), then calls `ctypes.CDLL` with
    `RTLD_NOLOAD` so glibc cannot load a second copy or fresh DSO.
    """
    mapped_path = verify_probe_lib_mapped(probe_lib, maps_path=maps_path)
    try:
        return ctypes.CDLL(str(mapped_path), mode=RTLD_NOLOAD_MODE)
    except OSError as exc:
        raise RuntimeError(
            f"dlopen(..., RTLD_LOCAL | RTLD_LAZY | RTLD_NOLOAD) failed for mapped library "
            f"'{mapped_path}': {exc}"
        ) from exc


def collect_loaded_g4_libs(maps_path: Path = Path("/proc/self/maps")) -> list[str]:
    """Collect unique loaded Geant4 / FASER shared library paths from `/proc/self/maps`."""
    try:
        lines = maps_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    libs: set[str] = set()
    for line in lines:
        if ".so" not in line:
            continue
        parts = line.split()
        if len(parts) < 6:
            continue
        lib_path = parts[-1]
        if any(kw in lib_path for kw in KEY_G4_LIB_KEYWORDS):
            libs.add(lib_path)
    return sorted(libs)


# ---------------------------------------------------------------------------
# Subprocess Environment Wrapper & Diagnostic Overlay Resolution Helpers
# ---------------------------------------------------------------------------

def select_subproc_python_executable(use_env_wrapper: bool) -> str:
    """Use PATH-resolved 'python3' after sourcing Athena/Calypso setup (Stage 14 P0 #1 guard)."""
    if use_env_wrapper:
        return "python3"
    return sys.executable


def resolve_probe_lib_path(
    overlay_run: Path | None,
    probe_lib: Path | None,
) -> Path:
    """Resolve the diagnostic overlay `libFaserGeant4.so` path or fail fast.

    Live Athena execution MUST run against a diagnostic overlay `libFaserGeant4.so`
    exporting `stage15_probe_g4_2d_material_c`: `G4FaserAlg` lives in `libFaserGeant4.so`
    (which links static `libG4*.a` with `-Wl,--exclude-libs,ALL` and zero `NEEDED` on
    `libAtlasGeant4Lib.so`), so compiling a separate `.so` against `-lAtlasGeant4Lib`
    opens a second isolated Geant4 singleton whose `WorldVolume` is `nullptr`.
    """
    if probe_lib is not None:
        return Path(probe_lib).resolve()
    if overlay_run is not None:
        return (Path(overlay_run).resolve() / "lib" / OVERLAY_LIB_NAME).resolve()
    raise ValueError(
        "Live Athena execution requires --overlay-run <run_dir> or --probe-lib <libFaserGeant4.so>. "
        "G4FaserAlg lives in libFaserGeant4.so (which links static libG4*.a with "
        "-Wl,--exclude-libs,ALL and zero NEEDED on libAtlasGeant4Lib.so), so linking a standalone "
        ".so against -lAtlasGeant4Lib creates a second isolated Geant4 singleton with WorldVolume=nullptr. "
        "Emit the audited C++ source via --emit-cxx <path>, compile a disposable Simulation/FaserGeant4 "
        "overlay, and pass --overlay-run <overlay_run> (or --probe-lib <path>)."
    )


def build_athena_calypso_shell_command(
    calypso_run: Path,
    inner_cmd: Sequence[str],
    *,
    overlay_run: Path | None = None,
    athena_version: str = DEFAULT_ATHENA_VERSION,
    asetup_faser: Path | None = DEFAULT_ASETUP_FASER,
    env_workdir: Path,
    run_cwd: Path,
) -> str:
    """Build a bash command sourcing Athena `24.0.41` + Tier-3 `setup.sh` (+ optional overlay)."""
    q_env_dir = shlex.quote(str(env_workdir))
    q_run_cwd = shlex.quote(str(run_cwd))
    q_setup = shlex.quote(str(Path(calypso_run) / "setup.sh"))
    q_athena_spec = shlex.quote(f"Athena,{athena_version}")
    quoted_cmd = " ".join(shlex.quote(str(tok)) for tok in inner_cmd)

    lines: list[str] = [
        "set --",
        "set +eu",
        "unset Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP",
        "unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP",
        "unset Calypso_DIR WorkDir_DIR",
        "export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase",
        f"cd {q_env_dir} || exit 1",
        'source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet || exit 1',
    ]
    if asetup_faser is not None:
        q_asetup = shlex.quote(str(asetup_faser))
        lines.extend(
            [
                f"if [[ -f {q_asetup} ]]; then",
                f'  source "${{AtlasSetup}}/scripts/asetup.sh" --input={q_asetup} {q_athena_spec} || exit 1',
                "else",
                "  export ATLAS_RELEASEDATA=/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData",
                "  export ATLAS_POOLCOND_PATH=/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current",
                f'  source "${{AtlasSetup}}/scripts/asetup.sh" {q_athena_spec} || exit 1',
                "fi",
            ]
        )
    else:
        lines.extend(
            [
                "export ATLAS_RELEASEDATA=/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData",
                "export ATLAS_POOLCOND_PATH=/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current",
                f'source "${{AtlasSetup}}/scripts/asetup.sh" {q_athena_spec} || exit 1',
            ]
        )

    lines.extend(
        [
            'export ATLAS_RELEASEDATA="${ATLAS_RELEASEDATA:-/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData}"',
            'export ATLAS_POOLCOND_PATH="${ATLAS_POOLCOND_PATH:-/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current}"',
            f"source {q_setup} || exit 1",
        ]
    )

    if overlay_run is not None:
        q_overlay_setup = shlex.quote(str(Path(overlay_run) / "setup.sh"))
        lines.extend(
            [
                "unset WorkDir_DIR WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP",
                "unset Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP",
                f"source {q_overlay_setup} || exit 1",
            ]
        )

    lines.extend(
        [
            f"cd {q_run_cwd} || exit 1",
            f"exec {quoted_cmd}",
        ]
    )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Inline C++ Live G4Navigator Raytracer (Compiled Into Overlay libFaserGeant4.so)
# ---------------------------------------------------------------------------

CPP_STAGE15_G4_2D_PROBE = r'''
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <fstream>
#include <iomanip>
#include <limits>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include "G4Element.hh"
#include "G4IonisParamMat.hh"
#include "G4LogicalVolume.hh"
#include "G4Material.hh"
#include "G4Navigator.hh"
#include "G4SystemOfUnits.hh"
#include "G4ThreeVector.hh"
#include "G4TouchableHistory.hh"
#include "G4TransportationManager.hh"
#include "G4VPhysicalVolume.hh"
#include "geomdefs.hh"

namespace {

inline double cleanZero(double v) {
  if (!std::isfinite(v) || v == 0.0) return 0.0;
  return v;
}

std::string jsonEscape(const std::string& s) {
  std::ostringstream oss;
  for (unsigned char c : s) {
    switch (c) {
      case '"':  oss << "\\\""; break;
      case '\\': oss << "\\\\"; break;
      case '\b': oss << "\\b"; break;
      case '\f': oss << "\\f"; break;
      case '\n': oss << "\\n"; break;
      case '\r': oss << "\\r"; break;
      case '\t': oss << "\\t"; break;
      default:
        if (c < 0x20) {
          oss << "\\u" << std::hex << std::setw(4) << std::setfill('0')
              << static_cast<int>(c) << std::dec;
        } else {
          oss << static_cast<char>(c);
        }
        break;
    }
  }
  return oss.str();
}

char* dupCString(const std::string& s) {
  char* buf = static_cast<char*>(std::malloc(s.size() + 1));
  if (!buf) return nullptr;
  std::memcpy(buf, s.c_str(), s.size() + 1);
  return buf;
}

struct ActsMatProps {
  bool valid{false};
  bool isAir{false};
  double X0{0.0};        // mm
  double L0{0.0};        // mm
  double Ar{0.0};        // g/mol
  double Z{0.0};         // effective atomic number
  double molarRho{0.0};  // mol/mm^3
  double rho{0.0};       // g/cm^3
  double invX0{0.0};     // 1/mm
  double invL0{0.0};     // 1/mm
  double mRhoAr{0.0};    // molarRho * Ar [g/mm^3]
  double mRhoZ{0.0};     // molarRho * Z  [mol/mm^3]
};

const ActsMatProps& getMatProps(
    const G4Material* mat,
    std::unordered_map<const G4Material*, ActsMatProps>& cache,
    std::map<std::string, const G4Material*>& seenMats) {
  auto it = cache.find(mat);
  if (it != cache.end()) {
    return it->second;
  }

  ActsMatProps props;
  if (mat != nullptr) {
    const std::string mname(mat->GetName().c_str());
    seenMats[mname] = mat;
    props.isAir = (mname == "Air" || mname == "G4_AIR" || mname == "std::Air");

    const double radmm = mat->GetRadlen() / CLHEP::mm;
    const double nucmm = mat->GetNuclearInterLength() / CLHEP::mm;
    const double rho = mat->GetDensity() / (CLHEP::g / CLHEP::cm3);

    const std::size_t nEl = mat->GetNumberOfElements();
    const G4ElementVector* elVec = mat->GetElementVector();
    const G4double* fracVec = mat->GetFractionVector();

    double nTot = 0.0;
    double zNum = 0.0;
    if (elVec != nullptr && fracVec != nullptr) {
      for (std::size_t e = 0; e < nEl; ++e) {
        const G4Element* el = (*elVec)[e];
        if (!el) continue;
        const double w_e = fracVec[e];
        const double A_e = el->GetA() / (CLHEP::g / CLHEP::mole);
        const double Z_e = el->GetZ();
        if (w_e <= 0.0 || A_e <= 0.0) continue;
        const double molPerG = w_e / A_e;
        nTot += molPerG;
        zNum += molPerG * Z_e;
      }
    }

    if (std::isfinite(radmm) && radmm > 0.0 &&
        std::isfinite(rho) && rho > 0.0 &&
        std::isfinite(nTot) && nTot > 0.0) {
      props.X0 = radmm;
      props.L0 = (std::isfinite(nucmm) && nucmm > 0.0) ? nucmm : 0.0;
      props.rho = rho;
      props.Ar = 1.0 / nTot;
      props.Z = zNum / nTot;
      props.molarRho = (rho * 1.0e-3) / props.Ar;
      props.invX0 = 1.0 / props.X0;
      props.invL0 = (props.L0 > 0.0) ? (1.0 / props.L0) : 0.0;
      props.mRhoAr = props.molarRho * props.Ar;
      props.mRhoZ = props.molarRho * props.Z;
      props.valid = true;
    }
  }

  auto inserted = cache.emplace(mat, props);
  return inserted.first->second;
}

bool hasSctAncestor(const G4TouchableHistory& touchable) {
  const G4int maxDepth = touchable.GetHistoryDepth();
  for (G4int depth = 0; depth <= maxDepth; ++depth) {
    const G4VPhysicalVolume* pv = touchable.GetVolume(depth);
    if (!pv) continue;
    const G4LogicalVolume* lv = pv->GetLogicalVolume();
    if (!lv) continue;
    const G4String& name = lv->GetName();
    if (name.size() >= 5 && std::memcmp(name.data(), "SCT::", 5) == 0) {
      return true;
    }
  }
  return false;
}

struct SlabMoments {
  double t{0.0};
  double x0{0.0};
  double l0{0.0};
  double n{0.0};
  double m{0.0};
  double z{0.0};
};

void traceSctSubrayWindow(
    G4Navigator& nav,
    G4TouchableHistory& touchable,
    double xMm,
    double yMm,
    double zStartMm,
    double zEndMm,
    SlabMoments& acc,
    std::unordered_map<const G4Material*, ActsMatProps>& matCache,
    std::map<std::string, const G4Material*>& seenMats) {
  const G4ThreeVector dir(0.0, 0.0, 1.0);
  double z = zStartMm;
  int guard = 0;
  while (z < zEndMm - 1e-9 && guard < 100000) {
    ++guard;
    const G4ThreeVector pos(xMm, yMm, z);
    nav.LocateGlobalPointAndUpdateTouchable(pos, dir, &touchable, false);
    const G4VPhysicalVolume* vol = touchable.GetVolume(0);
    if (!vol || touchable.GetVolume(touchable.GetHistoryDepth()) == nullptr) {
      break;
    }

    const double rem = zEndMm - z;
    double safety = 0.0;
    double step = nav.ComputeStep(pos, dir, rem, safety);
    if (!std::isfinite(step) || step == kInfinity || step > rem) {
      step = rem;
    }
    if (step <= 1e-9) {
      const double eps = std::min(1e-6, rem);
      const G4ThreeVector p2(xMm, yMm, z + eps);
      nav.LocateGlobalPointAndUpdateTouchable(p2, dir, &touchable, false);
      vol = touchable.GetVolume(0);
      if (!vol || touchable.GetVolume(touchable.GetHistoryDepth()) == nullptr) {
        break;
      }
      const double rem2 = zEndMm - (z + eps);
      double s2 = (rem2 > 0.0) ? nav.ComputeStep(p2, dir, rem2, safety) : 0.0;
      if (!std::isfinite(s2) || s2 == kInfinity || s2 > rem2) {
        s2 = rem2;
      }
      step = eps + std::max(0.0, s2);
    }
    if (step > rem) {
      step = rem;
    }

    if (step > 0.0 && hasSctAncestor(touchable)) {
      const G4LogicalVolume* lv = vol->GetLogicalVolume();
      const G4Material* mat = lv ? lv->GetMaterial() : nullptr;
      if (mat) {
        const ActsMatProps& props = getMatProps(mat, matCache, seenMats);
        if (props.valid) {
          acc.t += step;
          acc.x0 += step * props.invX0;
          acc.l0 += step * props.invL0;
          acc.n += step * props.molarRho;
          acc.m += step * props.mRhoAr;
          acc.z += step * props.mRhoZ;
        }
      }
    }
    z += step;
  }
}

struct BlockDef {
  const char* id;
  double zMin;
  double zMax;
  bool splitCoreAir;
  int coreIdx;  // index into blocksTx0 arrays
  int airIdx;   // -1 if !splitCoreAir
};

struct AxisSeg {
  double z0;
  double z1;
  std::string blockId;
  std::string vol;
  std::string mat;
  double rho;
  double mass;
  double x0;
};

void traceRayBlock(
    G4Navigator& nav,
    double xMm,
    double yMm,
    const BlockDef& blk,
    double& outCoreOrTotalTx0,
    double& outAirTx0,
    std::vector<AxisSeg>* recordProfile,
    std::unordered_map<const G4Material*, ActsMatProps>& matCache,
    std::map<std::string, const G4Material*>& seenMats) {
  const G4ThreeVector dir(0.0, 0.0, 1.0);
  double z = blk.zMin;
  const double zEnd = blk.zMax;
  int guard = 0;

  while (z < zEnd - 1e-9 && guard < 100000) {
    ++guard;
    const G4ThreeVector pos(xMm, yMm, z);
    G4VPhysicalVolume* vol = nav.LocateGlobalPointAndSetup(pos, &dir, false);
    if (!vol) {
      break;
    }

    const double rem = zEnd - z;
    double safety = 0.0;
    double step = nav.ComputeStep(pos, dir, rem, safety);
    if (!std::isfinite(step) || step == kInfinity || step > rem) {
      step = rem;
    }
    if (step <= 1e-9) {
      const double eps = std::min(1e-6, rem);
      const G4ThreeVector p2(xMm, yMm, z + eps);
      vol = nav.LocateGlobalPointAndSetup(p2, &dir, false);
      if (!vol) {
        break;
      }
      const double rem2 = zEnd - (z + eps);
      double s2 = (rem2 > 0.0) ? nav.ComputeStep(p2, dir, rem2, safety) : 0.0;
      if (!std::isfinite(s2) || s2 == kInfinity || s2 > rem2) {
        s2 = rem2;
      }
      step = eps + std::max(0.0, s2);
    }
    if (step > rem) {
      step = rem;
    }

    const G4LogicalVolume* lv = vol->GetLogicalVolume();
    const G4Material* mat = lv ? lv->GetMaterial() : nullptr;
    if (mat && step > 0.0) {
      const ActsMatProps& props = getMatProps(mat, matCache, seenMats);
      const double dx0 = props.valid ? (step * props.invX0) : 0.0;
      const double dm = props.valid ? ((step * 0.1) * props.rho) : 0.0;

      if (blk.splitCoreAir) {
        if (props.isAir) {
          outAirTx0 += dx0;
        } else {
          outCoreOrTotalTx0 += dx0;
        }
      } else {
        outCoreOrTotalTx0 += dx0;
      }

      if (recordProfile != nullptr) {
        const std::string vname(lv->GetName().c_str());
        const std::string mname(mat->GetName().c_str());
        if (!recordProfile->empty() &&
            recordProfile->back().blockId == blk.id &&
            recordProfile->back().vol == vname &&
            recordProfile->back().mat == mname &&
            std::abs(recordProfile->back().z1 - z) < 1e-6) {
          recordProfile->back().z1 = z + step;
          recordProfile->back().mass += dm;
          recordProfile->back().x0 += dx0;
        } else {
          recordProfile->push_back({z, z + step, blk.id, vname, mname, props.rho, dm, dx0});
        }
      }
    }
    z += step;
  }
}

void writeMaterialsCatalogJson(
    std::ostream& out,
    const std::map<std::string, const G4Material*>& seenMats,
    std::unordered_map<const G4Material*, ActsMatProps>& matCache) {
  out << "{";
  std::size_t cidx = 0;
  std::map<std::string, const G4Material*> dummySeen = seenMats;
  for (const auto& kv : seenMats) {
    if (cidx++ > 0) out << ",";
    const G4Material* mat = kv.second;
    const ActsMatProps& props = getMatProps(mat, matCache, dummySeen);
    const double rho = props.rho;
    const double radmm = props.X0;
    const double x0g = (radmm * 0.1) * rho;
    const double nucmm = props.L0;
    const double meanI = (mat->GetIonisation() != nullptr)
        ? (mat->GetIonisation()->GetMeanExcitationEnergy() / CLHEP::eV)
        : 0.0;

    out << "\"" << jsonEscape(kv.first) << "\":{"
        << "\"density_g_cm3\":" << cleanZero(rho)
        << ",\"radlen_mm\":" << cleanZero(radmm)
        << ",\"X0_g_cm2\":" << cleanZero(x0g)
        << ",\"nuc_inter_len_mm\":" << cleanZero(nucmm)
        << ",\"mean_excitation_eV\":" << cleanZero(meanI)
        << ",\"acts_X0_mm\":" << cleanZero(props.X0)
        << ",\"acts_L0_mm\":" << cleanZero(props.L0)
        << ",\"acts_Ar\":" << cleanZero(props.Ar)
        << ",\"acts_Z\":" << cleanZero(props.Z)
        << ",\"acts_molar_rho_mol_per_mm3\":" << cleanZero(props.molarRho)
        << ",\"elements\":[";

    const std::size_t nEl = mat->GetNumberOfElements();
    const G4ElementVector* elVec = mat->GetElementVector();
    const G4double* fracVec = mat->GetFractionVector();
    bool firstEl = true;
    if (elVec != nullptr && fracVec != nullptr) {
      for (std::size_t e = 0; e < nEl; ++e) {
        const G4Element* el = (*elVec)[e];
        if (!el) continue;
        if (!firstEl) out << ",";
        firstEl = false;
        out << "{\"symbol\":\"" << jsonEscape(std::string(el->GetSymbol().c_str()))
            << "\",\"Z\":" << cleanZero(el->GetZ())
            << ",\"A_g_mol\":" << cleanZero(el->GetA() / (CLHEP::g / CLHEP::mole))
            << ",\"mass_fraction\":" << cleanZero(fracVec[e]) << "}";
      }
    }
    out << "]}";
  }
  out << "}";
}

void writeAxisProfileJson(std::ostream& out, const std::vector<AxisSeg>& profile) {
  out << "[";
  double cm = 0.0;
  double cx = 0.0;
  for (std::size_t i = 0; i < profile.size(); ++i) {
    if (i > 0) out << ",";
    const auto& s = profile[i];
    cm += s.mass;
    cx += s.x0;
    out << "{\"z0_mm\":" << cleanZero(s.z0)
        << ",\"z1_mm\":" << cleanZero(s.z1)
        << ",\"dz_mm\":" << cleanZero(s.z1 - s.z0)
        << ",\"block_id\":\"" << jsonEscape(s.blockId) << "\""
        << ",\"volume\":\"" << jsonEscape(s.vol) << "\""
        << ",\"material\":\"" << jsonEscape(s.mat) << "\""
        << ",\"density_g_cm3\":" << cleanZero(s.rho)
        << ",\"mass_g_cm2\":" << cleanZero(s.mass)
        << ",\"X0\":" << cleanZero(s.x0)
        << ",\"cum_mass_g_cm2\":" << cleanZero(cm)
        << ",\"cum_X0\":" << cleanZero(cx) << "}";
  }
  out << "]";
}

}  // namespace

extern "C" __attribute__((visibility("default"))) int stage15_probe_g4_2d_material_c(
    const char* sct_out_json_path,
    const char* raytrace_out_json_path,
    char** err_out) {
  if (err_out) *err_out = nullptr;
  try {
    if (!sct_out_json_path || !raytrace_out_json_path ||
        sct_out_json_path[0] == '\0' || raytrace_out_json_path[0] == '\0') {
      throw std::runtime_error("Output JSON paths must be non-empty");
    }

    G4TransportationManager* tm = G4TransportationManager::GetTransportationManager();
    if (!tm) {
      throw std::runtime_error("G4TransportationManager::GetTransportationManager() returned null");
    }
    G4Navigator* trackNav = tm->GetNavigatorForTracking();
    if (!trackNav) {
      throw std::runtime_error("G4TransportationManager::GetNavigatorForTracking() returned null");
    }
    G4VPhysicalVolume* world = trackNav->GetWorldVolume();
    if (!world) {
      throw std::runtime_error("Live Geant4 WorldVolume is null (ensure G4FaserAlg ran first)");
    }

    G4Navigator nav;
    nav.SetWorldVolume(world);
    G4TouchableHistory touchable;

    std::unordered_map<const G4Material*, ActsMatProps> matCacheSct;
    std::unordered_map<const G4Material*, ActsMatProps> matCache2D;
    std::map<std::string, const G4Material*> seenMatsSct;
    std::map<std::string, const G4Material*> seenMats2D;

    // -----------------------------------------------------------------------
    // Part 1: Exact 60x120 SCT/IFT 3x3 Sub-Ray Raytrace (4 stations x 3 layers)
    // -----------------------------------------------------------------------
    const auto tSct0 = std::chrono::steady_clock::now();

    constexpr int kNx = 60;
    constexpr int kNy = 120;
    constexpr double kXMin = -122.87999725341797;
    constexpr double kXMax =  122.87999725341797;
    constexpr double kYMin = -126.08999633789062;
    constexpr double kYMax =  126.08999633789062;
    constexpr double kDx = (kXMax - kXMin) / static_cast<double>(kNx);
    constexpr double kDy = (kYMax - kYMin) / static_cast<double>(kNy);
    constexpr std::array<double, 3> kSubOffsets = {-1.0 / 3.0, 0.0, 1.0 / 3.0};
    constexpr double kInvNSub = 1.0 / 9.0;

    struct StationSpec {
      const char* volKey;
      double zCenterMm;
    };
    const std::array<StationSpec, 4> stations = {{
        {"2",  -1860.15},
        {"25",    47.40},
        {"27",  1237.40},
        {"29",  2427.40},
    }};

    struct WindowSpec {
      const char* layKey;
      double zLoLocal;
      double zHiLocal;
    };
    const std::array<WindowSpec, 3> windows = {{
        {"2", -50.0, -15.75},
        {"4", -15.75, 15.75},
        {"6",  15.75, 50.0},
    }};

    std::ofstream sctOut(sct_out_json_path);
    if (!sctOut.is_open()) {
      throw std::runtime_error(std::string("Failed to open SCT output path: ") + sct_out_json_path);
    }
    sctOut << std::setprecision(12);
    sctOut << "{\"stations\":{";

    for (std::size_t is = 0; is < stations.size(); ++is) {
      if (is > 0) sctOut << ",";
      const auto& st = stations[is];
      sctOut << "\"" << st.volKey << "\":{\"z_center_mm\":" << cleanZero(st.zCenterMm)
             << ",\"layers\":{";

      for (std::size_t iw = 0; iw < windows.size(); ++iw) {
        if (iw > 0) sctOut << ",";
        const auto& win = windows[iw];
        const double zStart = st.zCenterMm + win.zLoLocal;
        const double zEnd = st.zCenterMm + win.zHiLocal;
        sctOut << "\"" << win.layKey << "\":[";

        for (int iy = 0; iy < kNy; ++iy) {
          if (iy > 0) sctOut << ",";
          const double yC = kYMin + (static_cast<double>(iy) + 0.5) * kDy;
          sctOut << "[";
          for (int ix = 0; ix < kNx; ++ix) {
            if (ix > 0) sctOut << ",";
            const double xC = kXMin + (static_cast<double>(ix) + 0.5) * kDx;

            SlabMoments acc;
            for (double beta : kSubOffsets) {
              const double ySub = yC + beta * kDy;
              for (double alpha : kSubOffsets) {
                const double xSub = xC + alpha * kDx;
                traceSctSubrayWindow(
                    nav, touchable, xSub, ySub, zStart, zEnd, acc, matCacheSct, seenMatsSct);
              }
            }

            const double mT  = acc.t  * kInvNSub;
            const double mX0 = acc.x0 * kInvNSub;
            const double mL0 = acc.l0 * kInvNSub;
            const double mN  = acc.n  * kInvNSub;
            const double mM  = acc.m  * kInvNSub;
            const double mZ  = acc.z  * kInvNSub;

            if (mT <= 0.0 || mX0 <= 0.0 || mN <= 0.0) {
              sctOut << "[0,0,0,0,0,0]";
            } else {
              const double x0Avg = mT / mX0;
              const double l0Avg = (mL0 > 0.0) ? (mT / mL0) : 0.0;
              const double arAvg = mM / mN;
              const double zAvg  = mZ / mN;
              const double mRhoAvg = mN / mT;
              sctOut << "[" << cleanZero(x0Avg)
                     << "," << cleanZero(l0Avg)
                     << "," << cleanZero(arAvg)
                     << "," << cleanZero(zAvg)
                     << "," << cleanZero(mRhoAvg)
                     << "," << cleanZero(mT) << "]";
            }
          }
          sctOut << "]";
        }
        sctOut << "]";
      }
      sctOut << "}}";
    }

    const auto tSct1 = std::chrono::steady_clock::now();
    const double sctSec = std::chrono::duration<double>(tSct1 - tSct0).count();

    sctOut << "},\"materials_catalog\":";
    writeMaterialsCatalogJson(sctOut, seenMatsSct, matCacheSct);
    sctOut << ",\"raytrace_sct_seconds\":" << cleanZero(sctSec) << "}\n";
    sctOut.close();
    if (!sctOut) {
      throw std::runtime_error("I/O error writing SCT raw JSON output");
    }

    // -----------------------------------------------------------------------
    // Part 2: Fine 121x121 (2.0 mm pitch) 2D Block Interval Raytrace + 1D Profiles
    // -----------------------------------------------------------------------
    const auto t2d0 = std::chrono::steady_clock::now();

    constexpr int kG2Nx = 121;
    constexpr int kG2Ny = 121;
    constexpr double kG2XMin = -120.0;
    constexpr double kG2YMin = -120.0;
    constexpr double kG2Pitch = 2.0;
    constexpr std::size_t kG2Total = static_cast<std::size_t>(kG2Nx * kG2Ny);

    const std::array<const char*, 12> kTx0Keys = {{
        "B0_IFT_core", "B0_IFT_air",
        "B1_VetoPb",
        "B2_Dip0Trig",
        "B3_S1_core", "B3_S1_air",
        "B4_Dip1Air",
        "B5_S2_core", "B5_S2_air",
        "B6_Dip2Air",
        "B7_S3_core", "B7_S3_air",
    }};

    const std::array<BlockDef, 8> blocks = {{
        {"B0_IFT",      -1915.0, -1805.0, true,   0,  1},
        {"B1_VetoPb",   -1805.0, -1580.0, false,  2, -1},
        {"B2_Dip0Trig", -1580.0,     0.0, false,  3, -1},
        {"B3_S1",           0.0,    95.0, true,   4,  5},
        {"B4_Dip1Air",     95.0,  1190.0, false,  6, -1},
        {"B5_S2",        1190.0,  1285.0, true,   7,  8},
        {"B6_Dip2Air",   1285.0,  2380.0, false,  9, -1},
        {"B7_S3",        2380.0,  2480.0, true,  10, 11},
    }};

    std::array<std::vector<double>, 12> blocksTx0;
    for (auto& vec : blocksTx0) {
      vec.assign(kG2Total, 0.0);
    }

    for (int iy = 0; iy < kG2Ny; ++iy) {
      const double yMm = kG2YMin + static_cast<double>(iy) * kG2Pitch;
      for (int ix = 0; ix < kG2Nx; ++ix) {
        const double xMm = kG2XMin + static_cast<double>(ix) * kG2Pitch;
        const std::size_t flatIdx =
            static_cast<std::size_t>(iy) * static_cast<std::size_t>(kG2Nx) +
            static_cast<std::size_t>(ix);

        for (const auto& blk : blocks) {
          double coreOrTot = 0.0;
          double airVal = 0.0;
          traceRayBlock(nav, xMm, yMm, blk, coreOrTot, airVal, nullptr, matCache2D, seenMats2D);
          blocksTx0[static_cast<std::size_t>(blk.coreIdx)][flatIdx] = coreOrTot;
          if (blk.splitCoreAir) {
            blocksTx0[static_cast<std::size_t>(blk.airIdx)][flatIdx] = airVal;
          }
        }
      }
    }

    // Detailed 1D z-profiles at clean (25.0, 0.0) and on-axis (0.0, 0.0)
    std::vector<AxisSeg> axisProfileClean;
    std::vector<AxisSeg> axisProfileX0;
    axisProfileClean.reserve(256);
    axisProfileX0.reserve(256);

    for (const auto& blk : blocks) {
      double dummyA = 0.0;
      double dummyB = 0.0;
      traceRayBlock(nav, 25.0, 0.0, blk, dummyA, dummyB, &axisProfileClean, matCache2D, seenMats2D);
      traceRayBlock(nav, 0.0, 0.0, blk, dummyA, dummyB, &axisProfileX0, matCache2D, seenMats2D);
    }

    const auto t2d1 = std::chrono::steady_clock::now();
    const double ray2dSec = std::chrono::duration<double>(t2d1 - t2d0).count();

    std::ofstream rtOut(raytrace_out_json_path);
    if (!rtOut.is_open()) {
      throw std::runtime_error(
          std::string("Failed to open 2D raytrace output path: ") + raytrace_out_json_path);
    }
    rtOut << std::setprecision(15);
    rtOut << "{\"blocks_tx0\":{";
    for (std::size_t k = 0; k < kTx0Keys.size(); ++k) {
      if (k > 0) rtOut << ",";
      rtOut << "\"" << kTx0Keys[k] << "\":[";
      const auto& vec = blocksTx0[k];
      for (std::size_t i = 0; i < vec.size(); ++i) {
        if (i > 0) rtOut << ",";
        rtOut << cleanZero(vec[i]);
      }
      rtOut << "]";
    }
    rtOut << "},\"axis_z_profile\":";
    writeAxisProfileJson(rtOut, axisProfileClean);
    rtOut << ",\"axis_z_profile_x0\":";
    writeAxisProfileJson(rtOut, axisProfileX0);
    rtOut << ",\"materials_catalog\":";
    writeMaterialsCatalogJson(rtOut, seenMats2D, matCache2D);
    rtOut << ",\"raytrace_2d_seconds\":" << cleanZero(ray2dSec) << "}\n";
    rtOut.close();
    if (!rtOut) {
      throw std::runtime_error("I/O error writing 2D raytrace raw JSON output");
    }

    return 0;
  } catch (const std::exception& exc) {
    if (err_out) *err_out = dupCString(exc.what());
    return 1;
  } catch (...) {
    if (err_out) *err_out = dupCString("Unknown C++ exception in stage15_probe_g4_2d_material_c");
    return 2;
  }
}

extern "C" __attribute__((visibility("default"))) void stage15_free_string_c(char* ptr) {
  std::free(ptr);
}
'''


def emit_g4_probe_cxx(
    output_path: Path,
    *,
    source_code: str = CPP_STAGE15_G4_2D_PROBE,
) -> Path:
    """Atomically write the audited `CPP_STAGE15_G4_2D_PROBE` C++ source to `output_path`."""
    resolved = Path(output_path).resolve()
    atomic_write_text(resolved, source_code)
    return resolved


def invoke_g4_probe_lib(
    probe_lib: Path,
    sct_raw_json_path: Path,
    raytrace_raw_json_path: Path,
    *,
    maps_path: Path = Path("/proc/self/maps"),
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Open already-loaded overlay `libFaserGeant4.so` via `RTLD_NOLOAD` and run the G4 raytrace."""
    lib = open_loaded_shared_lib(probe_lib, maps_path=maps_path)
    try:
        probe_fn = lib.stage15_probe_g4_2d_material_c
        free_fn = lib.stage15_free_string_c
    except AttributeError as exc:
        raise RuntimeError(
            f"Loaded probe library '{probe_lib}' does not export expected symbols "
            f"stage15_probe_g4_2d_material_c / stage15_free_string_c "
            f"(verify --emit-cxx source was compiled into libFaserGeant4.so with "
            f"__attribute__((visibility(\"default\")))): {exc}"
        ) from exc

    probe_fn.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    probe_fn.restype = ctypes.c_int

    free_fn.argtypes = [ctypes.c_void_p]
    free_fn.restype = None

    err_ptr = ctypes.c_void_p()
    rc = probe_fn(
        str(sct_raw_json_path).encode("utf-8"),
        str(raytrace_raw_json_path).encode("utf-8"),
        ctypes.byref(err_ptr),
    )
    try:
        if rc != 0:
            err_msg = (
                ctypes.string_at(err_ptr.value).decode("utf-8", errors="replace")
                if err_ptr.value
                else f"stage15_probe_g4_2d_material_c returned exit code {rc}"
            )
            raise RuntimeError(f"stage15_probe_g4_2d_material_c failed (rc={rc}): {err_msg}")
    finally:
        if err_ptr.value:
            free_fn(err_ptr)

    raw_sct = json.loads(sct_raw_json_path.read_text(encoding="utf-8"))
    raw_raytrace = json.loads(raytrace_raw_json_path.read_text(encoding="utf-8"))
    return raw_sct, raw_raytrace


# ---------------------------------------------------------------------------
# Output Path Resolution & Athena Live Execution
# ---------------------------------------------------------------------------

def resolve_output_paths(args: argparse.Namespace) -> tuple[Path, Path, Path | None]:
    """Resolve `(sct_gz_path, raytrace_gz_path, optional_uncompressed_raytrace_json_path)`."""
    out_dir = Path(args.output_dir).resolve()
    sct_out = (
        Path(args.sct_output).resolve()
        if args.sct_output is not None
        else out_dir / DEFAULT_SCT_FILENAME
    )
    raytrace_out = (
        Path(args.raytrace_output).resolve()
        if args.raytrace_output is not None
        else out_dir / DEFAULT_RAYTRACE_FILENAME
    )
    raytrace_json_copy: Path | None = None
    if args.raytrace_json_output is not None:
        raytrace_json_copy = Path(args.raytrace_json_output).resolve()
    elif bool(args.write_uncompressed_raytrace):
        if raytrace_out.name.endswith(".json.gz"):
            raytrace_json_copy = raytrace_out.with_name(raytrace_out.name[:-3])
        else:
            raytrace_json_copy = raytrace_out.with_suffix(".json")
    return sct_out, raytrace_out, raytrace_json_copy


def run_athena_probe(args: argparse.Namespace) -> int:
    """Execute 1-event live FASERNU-04 Geant4 job, raytrace in-process, validate, and write artifacts."""
    t0 = time.monotonic()
    probe_lib_path = resolve_probe_lib_path(args.overlay_run, args.probe_lib)
    if not probe_lib_path.is_file():
        raise FileNotFoundError(
            f"Stage15 M0a diagnostic overlay probe library not found: '{probe_lib_path}'"
        )
    overlay_run_resolved = (
        str(Path(args.overlay_run).resolve()) if args.overlay_run is not None else None
    )
    sct_out, raytrace_out, raytrace_json_copy = resolve_output_paths(args)
    calypso_run_resolved = (
        str(Path(args.calypso_run).resolve()) if args.calypso_run else None
    )

    from AthenaCommon.Configurable import Configurable  # type: ignore[import-not-found]
    from AthenaConfiguration.Enums import BeamType, ProductionStep  # type: ignore[import-not-found]
    import AthenaPython.PyAthena as PyAthena  # type: ignore[import-not-found]
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags  # type: ignore[import-not-found]
    from CalypsoConfiguration.DetectorConfigFlags import (  # type: ignore[import-not-found]
        setupDetectorsFromList,
    )
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg  # type: ignore[import-not-found]
    from Campaigns.Utils import Campaign  # type: ignore[import-not-found]
    from FaserParticleGun.FaserParticleGunConfig import (  # type: ignore[import-not-found]
        FaserParticleGunCfg,
    )
    from G4FaserAlg.G4FaserAlgConfig import G4FaserAlgBasicCfg  # type: ignore[import-not-found]
    from McEventSelector.McEventSelectorConfig import (  # type: ignore[import-not-found]
        McEventSelectorCfg,
    )
    from xAODEventInfoCnv.xAODEventInfoCnvConfig import (  # type: ignore[import-not-found]
        EventInfoCnvAlgCfg,
    )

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

    flags.Common.ProductionStep = ProductionStep.Simulation
    flags.Input.RunNumbers = [1000001]
    flags.Input.LumiBlockNumbers = [1]
    flags.Input.OverrideRunNumber = True
    flags.Input.MCCampaign = Campaign.Unknown
    flags.Input.TypedCollections = []
    flags.Input.MetadataItems = []
    flags.Beam.Type = BeamType.Collisions
    flags.Sim.PhysicsList = "FTFP_BERT"
    flags.Sim.ReleaseGeoModel = False
    flags.Sim.IncludeParentsInG4Event = True

    mass = 105.6583755
    energy = math.hypot(100.0 * 1000.0, mass)
    gun_cfg = dict(
        Generator="SingleParticle",
        pid=-13,
        energy=energy,
        mass=mass,
        x=0.0,
        y=0.0,
        z=-3990.0,
        theta=0.0,
        phi=0.0,
        t=0.0,
        axialTiming=False,
        randomSeed=150001,
    )
    if not flags.hasFlag("Sim.Gun"):
        flags.addFlag("Sim.Gun", gun_cfg)
    else:
        flags.Sim.Gun = gun_cfg
    if not flags.hasFlag("Input.InitialTimeStamp"):
        flags.addFlag("Input.InitialTimeStamp", 0)
    else:
        flags.Input.InitialTimeStamp = 0
    flags.lock()

    state: dict[str, Any] = {"done": False, "error": None}

    with tempfile.TemporaryDirectory(prefix="stage15_g4_probe_") as tmp_root:
        tmp_path = Path(tmp_root)
        raw_sct_path = tmp_path / "raw_sct.json"
        raw_rt_path = tmp_path / "raw_raytrace.json"
        run_scratch_dir = tmp_path / "athena_run"
        run_scratch_dir.mkdir(parents=True, exist_ok=True)

        class Stage15G4MaterialProbeAlg(PyAthena.Alg):
            def execute(self):  # type: ignore[no-untyped-def]
                if state["done"]:
                    return PyAthena.StatusCode.Success
                try:
                    raw_sct, raw_rt = invoke_g4_probe_lib(
                        probe_lib_path,
                        raw_sct_path,
                        raw_rt_path,
                    )
                    loaded_libs = collect_loaded_g4_libs()
                    wall_s = round(time.monotonic() - t0, 3)
                    base_provenance = {
                        "script": str(Path(__file__).resolve()),
                        "calypso_run": calypso_run_resolved,
                        "overlay_run": overlay_run_resolved,
                        "probe_lib": str(probe_lib_path),
                        "probe_mode": "in_process_rtld_noload",
                        "athena_version": str(args.athena_version),
                        "detectors": list(FULL_DETECTORS),
                        "physics_list": "FTFP_BERT",
                        "wall_seconds": wall_s,
                        "raytrace_sct_seconds": round(float(raw_sct.get("raytrace_sct_seconds", 0.0)), 3),
                        "raytrace_2d_seconds": round(float(raw_rt.get("raytrace_2d_seconds", 0.0)), 3),
                        "loaded_key_libs": loaded_libs,
                    }

                    sct_doc = build_sct_60x120_document(
                        raw_sct,
                        geometry=str(args.geometry),
                        conditions=str(args.conditions),
                        provenance=base_provenance,
                    )
                    sct_stats = validate_sct_60x120_document(
                        sct_doc,
                        max_tx0=float(args.max_sct_tx0),
                        parity_tol=float(args.parity_tol),
                        strict_parity=bool(args.strict_parity),
                    )

                    rt_doc = build_2d_raytrace_document(
                        raw_rt,
                        geometry=str(args.geometry),
                        conditions=str(args.conditions),
                        provenance=base_provenance,
                    )
                    rt_stats = validate_2d_raytrace_document(rt_doc)

                    if sct_out.name.endswith(".gz"):
                        atomic_write_json_gz(sct_out, sct_doc)
                    else:
                        atomic_write_json(sct_out, sct_doc, compact=True)

                    if raytrace_out.name.endswith(".gz"):
                        atomic_write_json_gz(raytrace_out, rt_doc)
                    else:
                        atomic_write_json(raytrace_out, rt_doc, compact=True)

                    if raytrace_json_copy is not None:
                        atomic_write_json(raytrace_json_copy, rt_doc, compact=True)

                    print(
                        "[stage15_m0a] OK:",
                        json.dumps(
                            {
                                "sct_output": str(sct_out),
                                "raytrace_output": str(raytrace_out),
                                "raytrace_json_copy": str(raytrace_json_copy)
                                if raytrace_json_copy
                                else None,
                                "sct_validation": sct_stats,
                                "raytrace_validation": rt_stats,
                                "raytrace_sct_seconds": base_provenance["raytrace_sct_seconds"],
                                "raytrace_2d_seconds": base_provenance["raytrace_2d_seconds"],
                                "wall_seconds": wall_s,
                            },
                            sort_keys=True,
                        ),
                        flush=True,
                    )
                    state["done"] = True
                    return PyAthena.StatusCode.Success
                except Exception as exc:  # pragma: no cover - Athena runtime path
                    state["error"] = repr(exc)
                    print(f"[stage15_m0a] ERROR: {exc}", file=sys.stderr, flush=True)
                    return PyAthena.StatusCode.Failure

        acc = MainServicesCfg(flags)
        acc.merge(FaserParticleGunCfg(flags), sequenceName="AthBeginSeq")
        acc.merge(McEventSelectorCfg(flags))
        acc.merge(EventInfoCnvAlgCfg(flags, disableBeamSpot=True))
        acc.merge(G4FaserAlgBasicCfg(flags))
        acc.addEventAlgo(Stage15G4MaterialProbeAlg("Stage15G4MaterialProbeAlg"))
        acc.getService("MessageSvc").defaultLimit = 20

        old_cwd = os.getcwd()
        os.chdir(run_scratch_dir)
        try:
            sc = acc.run(maxEvents=1)
        finally:
            os.chdir(old_cwd)

    if sc.isFailure() or not state["done"] or state["error"] is not None:
        return 1
    return 0


def _run_in_subproc_wrapper(args: argparse.Namespace, forwarded_argv: Sequence[str]) -> int:
    """Re-exec under Athena 24.0.41 + Tier-3 Calypso (+ overlay) setup.sh using PATH python3."""
    overlay_run = Path(args.overlay_run).resolve() if args.overlay_run is not None else None
    probe_lib_path = resolve_probe_lib_path(overlay_run, args.probe_lib)

    calypso_run = Path(args.calypso_run).resolve()
    if not (calypso_run / "setup.sh").is_file():
        raise FileNotFoundError(f"Calypso setup.sh not found: '{calypso_run / 'setup.sh'}'")
    if overlay_run is not None and not (overlay_run / "setup.sh").is_file():
        raise FileNotFoundError(
            f"Diagnostic overlay setup.sh not found: '{overlay_run / 'setup.sh'}'"
        )
    if not probe_lib_path.is_file():
        raise FileNotFoundError(
            f"Diagnostic overlay probe library not found: '{probe_lib_path}'"
        )

    py_exe = select_subproc_python_executable(use_env_wrapper=True)
    inner_cmd = [
        py_exe,
        str(Path(__file__).resolve()),
        *forwarded_argv,
        "--_subproc-worker",
    ]
    asetup_path = Path(args.asetup_faser).resolve() if args.asetup_faser else None
    with tempfile.TemporaryDirectory(prefix="stage15_m0a_env_") as env_tmp:
        shell_cmd = build_athena_calypso_shell_command(
            calypso_run,
            inner_cmd,
            overlay_run=overlay_run,
            athena_version=str(args.athena_version),
            asetup_faser=asetup_path,
            env_workdir=Path(env_tmp),
            run_cwd=Path.cwd(),
        )
        proc = subprocess.run(["bash", "-c", shell_cmd], check=False)
    return int(proc.returncode)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Stage 15 Module M0a: Live Geant4 FASERNU-04 2D G4Navigator raytracer "
            "(60x120 SCT/IFT ACTS slabs + 121x121 fine 2D interval raytrace)."
        )
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output directory for M0a artifacts (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--sct-output",
        type=Path,
        default=None,
        help=f"Explicit output path for {DEFAULT_SCT_FILENAME}",
    )
    parser.add_argument(
        "--raytrace-output",
        type=Path,
        default=None,
        help=f"Explicit output path for {DEFAULT_RAYTRACE_FILENAME}",
    )
    parser.add_argument(
        "--write-uncompressed-raytrace",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Also write an uncompressed sibling `.json` copy of the 2D raytrace (default: False)",
    )
    parser.add_argument(
        "--raytrace-json-output",
        type=Path,
        default=None,
        help="Optional explicit path for an uncompressed `.json` copy of the 2D raytrace",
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
        "--emit-cxx",
        type=Path,
        default=None,
        help=(
            "Atomically write the audited C++ G4Navigator probe source to this path and exit 0 "
            "(for building a disposable Simulation/FaserGeant4 diagnostic overlay)."
        ),
    )
    parser.add_argument(
        "--overlay-run",
        type=Path,
        default=None,
        help=(
            "Diagnostic overlay run/ directory containing setup.sh and lib/libFaserGeant4.so "
            "(sourced after --calypso-run/setup.sh so overlay lib/ precedes Tier-3 in LD_LIBRARY_PATH)."
        ),
    )
    parser.add_argument(
        "--probe-lib",
        type=Path,
        default=None,
        help=(
            "Explicit path to the diagnostic overlay libFaserGeant4.so exporting "
            "stage15_probe_g4_2d_material_c (defaults to <overlay-run>/lib/libFaserGeant4.so)."
        ),
    )
    parser.add_argument(
        "--calypso-run",
        type=Path,
        default=DEFAULT_TIER3_RUN,
        help=f"Frozen Calypso run/ dir whose setup.sh is sourced (default: {DEFAULT_TIER3_RUN})",
    )
    parser.add_argument(
        "--athena-version",
        default=DEFAULT_ATHENA_VERSION,
        help=f"Athena release version for asetup (default: {DEFAULT_ATHENA_VERSION})",
    )
    parser.add_argument(
        "--asetup-faser",
        type=Path,
        default=DEFAULT_ASETUP_FASER,
        help=f"Optional asetup.faser input file (default: {DEFAULT_ASETUP_FASER})",
    )
    parser.add_argument(
        "--use-current-env",
        action="store_true",
        default=False,
        help="Run directly inside the current shell environment without sourcing Athena/Calypso",
    )
    parser.add_argument(
        "--max-sct-tx0",
        type=float,
        default=MAX_ALLOWED_SCT_TX0,
        help=f"Maximum allowed cell t/X0 on any SCT/IFT surface (default: {MAX_ALLOWED_SCT_TX0})",
    )
    parser.add_argument(
        "--parity-tol",
        type=float,
        default=DEFAULT_STATION_PARITY_TOL,
        help=f"Max allowed cross-station |delta(t/X0)| when --strict-parity is on (default: {DEFAULT_STATION_PARITY_TOL})",
    )
    parser.add_argument(
        "--strict-parity",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Fail if station_parity_max_abs_diff_tx0 >= --parity-tol (default: True)",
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
    if args.emit_cxx is not None:
        out_path = emit_g4_probe_cxx(args.emit_cxx)
        print(f"[stage15_m0a] emitted C++ probe source: {out_path}", flush=True)
        return 0
    # Fail fast before spawning Athena if neither --overlay-run nor --probe-lib is set.
    resolve_probe_lib_path(args.overlay_run, args.probe_lib)
    if (not args.use_current_env) and (not args._subproc_worker):
        forwarded = list(sys.argv[1:]) if argv is None else list(argv)
        return _run_in_subproc_wrapper(args, forwarded)
    return run_athena_probe(args)


if __name__ == "__main__":
    raise SystemExit(main())
