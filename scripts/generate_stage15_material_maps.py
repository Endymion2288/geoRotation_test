#!/usr/bin/env python3
"""Deterministic generator for Stage 15 complete 24-surface FASERNU-04 ACTS material maps.

Reads:
  1. Live Geant4 2D SCT/IFT 60x120 grid (`g4_fasernu04_sct_60x120.json.gz`, Section 1.2 schema).
  2. Frozen CVMFS unrotated ACTS map (`material-maps-alma9.json`, read-only) strictly for
     the ACTS geometry-hierarchy header and exact `vol={2,25,27,29}` `binUtility` transforms.

Writes matched unrotated (FASER frame F: x_F, y_F, z_F) and row-major rotated
(ACTS frame A: x_A=z_F, y_A=y_F, z_A=-x_F) material maps containing EXACTLY 24 non-zero
surfaces in strictly ascending GeometryIdentifier order (`Volumes.entries = []`, ZERO
stale zero-material placeholders):
  - 12 active SCT/IFT `app=1` surfaces (`vol in {2,25,27,29}, lay in {2,4,6}`), `60x120`
  - 5 Veto/Pb passive `lay=2|sen=1` surfaces (`vol in {4,7,9,11,14}`), `2x2`
  - 2 Dipole0 window `lay=2|sen=1` Disc surfaces (`vol in {16,18}`), `+/-101`, `2x2`
  - 3 Dipole bore Air `lay=2|sen=1` Disc surfaces (`vol in {17,26,28}`), `+/-100`, `2x2`
  - 2 Trigger staggered `lay=2|sen=1` Plane surfaces (`vol=20` y=+93, `vol=23` y=-103), `2x2`

Historical CVMFS maps and Stage 14 maps are never modified.
"""

from __future__ import annotations

import argparse
import copy
import gzip
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

DEFAULT_SCT_GRID = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/"
    "stage15_fasernu04_material/geometry/g4_fasernu04_sct_60x120.json.gz"
)
DEFAULT_FROZEN_CVMFS_MAP = Path(
    "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
)
DEFAULT_EOS_OUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/"
    "stage15_fasernu04_material/material_maps"
)

UNROTATED_BASENAME = "material-maps-fasernu04-complete"
ROTATED_BASENAME = "material-maps-fasernu04-complete-rotated-rowmajor"

# Exact row-major rotation matrix R_{F->A}: (x_A, y_A, z_A) = (z_F, y_F, -x_F)
R_F_TO_A = np.array(
    [[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]],
    dtype=np.float64,
)
EXPECTED_ROTATED_MATRIX_FLAT = [0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0]

SCT_VOLUMES: Tuple[int, ...] = (2, 25, 27, 29)
SCT_LAYERS: Tuple[int, ...] = (2, 4, 6)
SCT_NX = 60
SCT_NY = 120
DEFAULT_MAX_SCT_TX0 = 0.25

# Full-precision verified FASERNU-04 ACTS MaterialSlab constants (native ACTS units: mm, mol/mm^3)
# Schema: {"material": [X0_mm, L0_mm, Ar_g_mol, Z, molarRho_mol_mm3], "thickness": t_mm}
REF_PASSIVE_SLABS: Dict[str, Dict[str, Any]] = {
    "lead": {
        "material": [
            5.61180141357,
            182.471529917,
            207.19,
            82.0,
            5.478063613108741e-5,
        ],
        "thickness": 100.0,
    },
    "veto_scint_al": {
        "material": [
            360.46884137993413,
            674.244720026147,
            6.838700622848597,
            3.6553394780121984,
            1.6252043081330507e-4,
        ],
        "thickness": 21.0,
    },
    "trigger_scint_al": {
        "material": [
            316.5365929157697,
            652.4709258695211,
            7.412473013578489,
            3.921524336822942,
            1.5968170966263584e-4,
        ],
        "thickness": 11.0,
    },
    "dipole0_cfrp": {
        "material": [
            238.532731001,
            440.260228087,
            9.848908855985673,
            5.023280309766334,
            1.8073068052794553e-4,
        ],
        "thickness": 0.40,
    },
    "dipole0_poly": {
        "material": [
            424.349947203,
            706.159986635,
            6.509584999999464,
            3.5000000000003477,
            1.5853545195278733e-4,
        ],
        "thickness": 3.00,
    },
    "long_dipole_air": {
        "material": [
            301519.52933,
            704079.868158,
            14.403749742458569,
            7.195846006655867,
            8.428360820664904e-8,
        ],
        "thickness": 1561.2,
    },
    "short_dipole_air": {
        "material": [
            301519.52933,
            704079.868158,
            14.403749742458569,
            7.195846006655867,
            8.428360820664904e-8,
        ],
        "thickness": 1095.19,
    },
}

# Exact 12 passive surfaces in FASERNU-04 (Section 2.2)
PASSIVE_SURFACES: Tuple[Dict[str, Any], ...] = (
    {
        "volume": 4,
        "layer": 2,
        "sensitive": 1,
        "name": "VetoStationA_1",
        "x_f": 0.0,
        "y_f": 0.0,
        "z_f": -1790.40,
        "xhl": 150.0,
        "yhl": 150.0,
        "shape": "plane",
        "kind": "veto_scint_al",
    },
    {
        "volume": 7,
        "layer": 2,
        "sensitive": 1,
        "name": "VetoStationA_4",
        "x_f": 0.0,
        "y_f": 0.0,
        "z_f": -1768.90,
        "xhl": 150.0,
        "yhl": 150.0,
        "shape": "plane",
        "kind": "veto_scint_al",
    },
    {
        "volume": 9,
        "layer": 2,
        "sensitive": 1,
        "name": "VetoRadiator",
        "x_f": 0.0,
        "y_f": 0.0,
        "z_f": -1694.65,
        "xhl": 200.0,
        "yhl": 175.0,
        "shape": "plane",
        "kind": "lead",
    },
    {
        "volume": 11,
        "layer": 2,
        "sensitive": 1,
        "name": "VetoStationB_1",
        "x_f": 0.0,
        "y_f": 0.0,
        "z_f": -1620.40,
        "xhl": 150.0,
        "yhl": 150.0,
        "shape": "plane",
        "kind": "veto_scint_al",
    },
    {
        "volume": 14,
        "layer": 2,
        "sensitive": 1,
        "name": "VetoStationB_4",
        "x_f": 0.0,
        "y_f": 0.0,
        "z_f": -1598.90,
        "xhl": 150.0,
        "yhl": 150.0,
        "shape": "plane",
        "kind": "veto_scint_al",
    },
    {
        "volume": 16,
        "layer": 2,
        "sensitive": 1,
        "name": "Dipole0_UpCFRP",
        "x_f": 0.0,
        "y_f": 0.0,
        "z_f": -1565.50,
        "xhl": 101.0,
        "yhl": 101.0,
        "shape": "disc",
        "kind": "dipole0_cfrp",
    },
    {
        "volume": 17,
        "layer": 2,
        "sensitive": 1,
        "name": "LongDipole_Air",
        "x_f": 0.0,
        "y_f": 0.0,
        "z_f": -815.30,
        "xhl": 100.0,
        "yhl": 100.0,
        "shape": "disc",
        "kind": "long_dipole_air",
    },
    {
        "volume": 18,
        "layer": 2,
        "sensitive": 1,
        "name": "Dipole0_DnPoly",
        "x_f": 0.0,
        "y_f": 0.0,
        "z_f": -63.80,
        "xhl": 101.0,
        "yhl": 101.0,
        "shape": "disc",
        "kind": "dipole0_poly",
    },
    {
        "volume": 20,
        "layer": 2,
        "sensitive": 1,
        "name": "TriggerStationA_4",
        "x_f": 0.0,
        "y_f": 93.0,
        "z_f": -36.65,
        "xhl": 200.0,
        "yhl": 100.0,
        "shape": "plane",
        "kind": "trigger_scint_al",
    },
    {
        "volume": 23,
        "layer": 2,
        "sensitive": 1,
        "name": "TriggerStationA_1",
        "x_f": 0.0,
        "y_f": -103.0,
        "z_f": -21.75,
        "xhl": 200.0,
        "yhl": 100.0,
        "shape": "plane",
        "kind": "trigger_scint_al",
    },
    {
        "volume": 26,
        "layer": 2,
        "sensitive": 1,
        "name": "ShortDipole_1_Air",
        "x_f": 0.0,
        "y_f": 0.0,
        "z_f": 637.40,
        "xhl": 100.0,
        "yhl": 100.0,
        "shape": "disc",
        "kind": "short_dipole_air",
    },
    {
        "volume": 28,
        "layer": 2,
        "sensitive": 1,
        "name": "ShortDipole_2_Air",
        "x_f": 0.0,
        "y_f": 0.0,
        "z_f": 1837.40,
        "xhl": 100.0,
        "yhl": 100.0,
        "shape": "disc",
        "kind": "short_dipole_air",
    },
)

PASSIVE_BY_VOL: Dict[int, Dict[str, Any]] = {int(s["volume"]): s for s in PASSIVE_SURFACES}

# Exact 24 non-zero surface GIDs in strictly ascending order: (vol, bnd, lay, app, sen)
EXPECTED_24_GIDS: Tuple[Tuple[int, int, int, int, int], ...] = tuple(
    sorted(
        [(vol, 0, lay, 1, 0) for vol in SCT_VOLUMES for lay in SCT_LAYERS]
        + [(int(s["volume"]), 0, int(s["layer"]), 0, int(s["sensitive"])) for s in PASSIVE_SURFACES]
    )
)

# Geant4 FASERNU-04 reference budgets (Section 2.2)
G4_REF_I4_TX0 = 18.05274
G4_REF_I5_CLEAN_INCL_S1_CFRP_TX0 = 0.05038
G4_REF_I5_OVERLAP_INCL_S1_CFRP_TX0 = 0.08513
G4_REF_S1_S3_CLEAN_TX0 = 0.07309

# Material catalog alias lists (supports both Geant4/Faser and G4_NIST names)
_CATALOG_ALIASES: Dict[str, Tuple[str, ...]] = {
    "lead": ("Lead", "G4_Pb", "Pb"),
    "scintillator": ("Scintillator", "FaserScintillator", "G4_PLASTIC_SC_VINYLTOLUENE"),
    "aluminium": ("Aluminium", "Aluminum", "G4_Al", "Al"),
    "cfrp": ("CFRP",),
    "polystyrene": ("Polystyrene", "G4_POLYSTYRENE"),
    "air": ("Air", "G4_AIR", "air::Air"),
}


def _clean_zero(value: float) -> float:
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"Non-finite float encountered: {value!r}")
    return 0.0 if fval == 0.0 else fval


def _gid_key(entry: Mapping[str, Any]) -> Tuple[int, int, int, int, int]:
    return (
        int(entry.get("volume", 0)),
        int(entry.get("boundary", 0)),
        int(entry.get("layer", 0)),
        int(entry.get("approach", 0)),
        int(entry.get("sensitive", 0)),
    )


def _load_json_maybe_gz(path: Path) -> dict:
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    return json.loads(path.read_text(encoding="utf-8"))


def _assert_no_negative_zero(obj: Any, path: str = "$") -> None:
    if isinstance(obj, float):
        if obj == 0.0 and math.copysign(1.0, obj) < 0.0:
            raise ValueError(f"Negative zero (-0.0) detected at {path}")
        if not math.isfinite(obj):
            raise ValueError(f"Non-finite float ({obj!r}) detected at {path}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_no_negative_zero(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_negative_zero(item, f"{path}[{idx}]")


def _scrub_negative_zeros(obj: Any) -> Any:
    if isinstance(obj, float):
        return _clean_zero(obj)
    if isinstance(obj, dict):
        return {k: _scrub_negative_zeros(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub_negative_zeros(v) for v in obj]
    return obj


def _material_from_catalog_entry(entry: Mapping[str, Any]) -> Tuple[float, float, float, float, float]:
    """Extract ACTS [X0_mm, L0_mm, Ar_g_mol, Z, molarRho_mol_mm3] from a G4 catalog entry."""
    if "acts_material" in entry:
        arr = entry["acts_material"]
        if len(arr) != 5:
            raise ValueError(f"Expected 5-element acts_material, got {len(arr)}")
        vals = tuple(_clean_zero(float(v)) for v in arr)
    elif all(k in entry for k in ("X0_mm", "L0_mm", "Ar", "Z", "molarRho")):
        vals = (
            _clean_zero(float(entry["X0_mm"])),
            _clean_zero(float(entry["L0_mm"])),
            _clean_zero(float(entry["Ar"])),
            _clean_zero(float(entry["Z"])),
            _clean_zero(float(entry["molarRho"])),
        )
    elif all(k in entry for k in ("radlen_mm", "nuc_inter_len_mm", "density_g_cm3", "elements")):
        x0_mm = float(entry["radlen_mm"])
        l0_mm = float(entry["nuc_inter_len_mm"])
        rho_g_cm3 = float(entry["density_g_cm3"])
        elems = entry["elements"]
        if not elems:
            raise ValueError("G4 catalog entry has empty elements list")
        n_tot = sum(float(el["mass_fraction"]) / float(el["A_g_mol"]) for el in elems)
        ar_eff = 1.0 / n_tot
        z_eff = sum(
            (float(el["mass_fraction"]) / float(el["A_g_mol"])) * float(el["Z"])
            for el in elems
        ) / n_tot
        molar_rho = (rho_g_cm3 * 1e-3) / ar_eff  # mol/mm^3
        vals = (
            _clean_zero(x0_mm),
            _clean_zero(l0_mm),
            _clean_zero(ar_eff),
            _clean_zero(z_eff),
            _clean_zero(molar_rho),
        )
    else:
        raise ValueError(f"Unrecognized G4 materials_catalog entry keys: {sorted(entry.keys())}")

    if any(v <= 0.0 for v in vals):
        raise ValueError(f"Non-positive material property derived from catalog: {vals}")
    return vals  # type: ignore[return-value]


def _average_slabs_acts(
    layers: Sequence[Tuple[Tuple[float, float, float, float, float], float]],
) -> Dict[str, Any]:
    """Exact Acts::MaterialSlab::averageLayers implementation."""
    t_tot = sum(float(t) for _, t in layers)
    if t_tot <= 0.0:
        raise ValueError(f"Total layer thickness must be positive, got {t_tot}")
    inv_x0 = sum(t / mat[0] for mat, t in layers) / t_tot
    inv_l0 = sum(t / mat[1] for mat, t in layers) / t_tot
    n_sum = sum(t * mat[4] for mat, t in layers)
    molar_rho_avg = n_sum / t_tot
    mass_rho_avg = sum(t * mat[4] * mat[2] for mat, t in layers) / t_tot
    ar_avg = mass_rho_avg / molar_rho_avg
    z_avg = sum(t * mat[4] * mat[3] for mat, t in layers) / n_sum
    return {
        "material": [
            _clean_zero(1.0 / inv_x0),
            _clean_zero(1.0 / inv_l0),
            _clean_zero(ar_avg),
            _clean_zero(z_avg),
            _clean_zero(molar_rho_avg),
        ],
        "thickness": _clean_zero(t_tot),
    }


def _find_catalog_material(
    catalog: Mapping[str, Any],
    canonical_name: str,
) -> Optional[Tuple[float, float, float, float, float]]:
    for alias in _CATALOG_ALIASES[canonical_name]:
        if alias in catalog:
            return _material_from_catalog_entry(catalog[alias])
    return None


def resolve_passive_slabs(
    sct_payload: Mapping[str, Any],
    extra_catalog_path: Optional[Path] = None,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
    """Derive all 7 passive material slabs from G4 catalog (or verified constants) with strict closure."""
    catalog: Dict[str, Any] = {}
    if isinstance(sct_payload.get("materials_catalog"), Mapping):
        catalog.update(sct_payload["materials_catalog"])
    if extra_catalog_path is not None:
        extra_raw = _load_json_maybe_gz(extra_catalog_path)
        extra_cat = extra_raw.get("materials_catalog", extra_raw)
        if isinstance(extra_cat, Mapping):
            catalog.update(extra_cat)

    lead_mat = _find_catalog_material(catalog, "lead")
    scint_mat = _find_catalog_material(catalog, "scintillator")
    al_mat = _find_catalog_material(catalog, "aluminium")
    cfrp_mat = _find_catalog_material(catalog, "cfrp")
    poly_mat = _find_catalog_material(catalog, "polystyrene")
    air_mat = _find_catalog_material(catalog, "air")

    slabs: Dict[str, Dict[str, Any]] = {}
    sources: Dict[str, str] = {}

    def _assign(kind: str, derived: Optional[Dict[str, Any]], src_label: str) -> None:
        if derived is not None:
            slabs[kind] = derived
            sources[kind] = src_label
        else:
            slabs[kind] = copy.deepcopy(REF_PASSIVE_SLABS[kind])
            sources[kind] = "verified_section_2_2_constants"

    _assign(
        "lead",
        {"material": list(lead_mat), "thickness": 100.0} if lead_mat is not None else None,
        "g4_materials_catalog",
    )
    _assign(
        "veto_scint_al",
        _average_slabs_acts([(scint_mat, 20.0), (al_mat, 1.0)])
        if (scint_mat is not None and al_mat is not None)
        else None,
        "g4_materials_catalog",
    )
    _assign(
        "trigger_scint_al",
        _average_slabs_acts([(scint_mat, 10.0), (al_mat, 1.0)])
        if (scint_mat is not None and al_mat is not None)
        else None,
        "g4_materials_catalog",
    )
    _assign(
        "dipole0_cfrp",
        {"material": list(cfrp_mat), "thickness": 0.40} if cfrp_mat is not None else None,
        "g4_materials_catalog",
    )
    _assign(
        "dipole0_poly",
        {"material": list(poly_mat), "thickness": 3.00} if poly_mat is not None else None,
        "g4_materials_catalog",
    )
    _assign(
        "long_dipole_air",
        {"material": list(air_mat), "thickness": 1561.2} if air_mat is not None else None,
        "g4_materials_catalog",
    )
    _assign(
        "short_dipole_air",
        {"material": list(air_mat), "thickness": 1095.19} if air_mat is not None else None,
        "g4_materials_catalog",
    )

    # Cross-check EVERY component of every passive slab against verified FASERNU-04 constants
    for kind, ref in REF_PASSIVE_SLABS.items():
        actual = slabs[kind]
        if not math.isclose(actual["thickness"], ref["thickness"], rel_tol=1e-9):
            raise ValueError(
                f"Passive slab '{kind}' thickness mismatch: {actual['thickness']} vs {ref['thickness']}"
            )
        for idx, (a, r) in enumerate(zip(actual["material"], ref["material"])):
            if not math.isclose(a, r, rel_tol=1e-4):
                raise ValueError(
                    f"Passive slab '{kind}' material[{idx}] mismatch: {a} vs {r}"
                )

    return slabs, sources


def _convert_sct_layer_grid(
    vol: int,
    lay: int,
    raw_grid: Any,
    *,
    max_sct_tx0: float,
) -> Tuple[List[List[Dict[str, Any]]], Dict[str, Any]]:
    """Convert M0a [X0, L0, Ar, Z, mRho, t] 120x60 grid to ACTS JSON cells with chimera guard."""
    if not isinstance(raw_grid, list) or len(raw_grid) != SCT_NY:
        got = len(raw_grid) if isinstance(raw_grid, list) else type(raw_grid).__name__
        raise ValueError(
            f"SCT vol={vol}|lay={lay} expected {SCT_NY} rows (binY), got {got}"
        )

    acts_data: List[List[Dict[str, Any]]] = []
    max_tx0 = 0.0
    max_cell = (-1, -1)
    nonzero_cells = 0

    for iy, row in enumerate(raw_grid):
        if not isinstance(row, list) or len(row) != SCT_NX:
            got = len(row) if isinstance(row, list) else type(row).__name__
            raise ValueError(
                f"SCT vol={vol}|lay={lay} row iy={iy} expected {SCT_NX} cols (binX), got {got}"
            )
        acts_row: List[Dict[str, Any]] = []
        for ix, raw_cell in enumerate(row):
            if not isinstance(raw_cell, (list, tuple)) or len(raw_cell) != 6:
                raise ValueError(
                    f"SCT vol={vol}|lay={lay} cell (ix={ix}, iy={iy}) must have 6 floats "
                    f"[X0, L0, Ar, Z, mRho, t], got {raw_cell!r}"
                )
            x0, l0, ar, z_eff, m_rho, thick = (float(v) for v in raw_cell)
            if not all(math.isfinite(v) for v in (x0, l0, ar, z_eff, m_rho, thick)):
                raise ValueError(
                    f"Non-finite SCT slab value at vol={vol}|lay={lay} (ix={ix}, iy={iy}): {raw_cell!r}"
                )

            if any(v < 0.0 for v in (x0, l0, ar, z_eff, m_rho, thick)):
                raise ValueError(
                    f"Negative SCT slab value at vol={vol}|lay={lay} (ix={ix}, iy={iy}): {raw_cell!r}"
                )

            if thick == 0.0:
                acts_row.append({"material": None, "thickness": 0.0})
                continue

            if x0 <= 0.0 or l0 <= 0.0 or ar <= 0.0 or z_eff <= 0.0 or m_rho <= 0.0:
                raise ValueError(
                    f"Invalid positive-thickness SCT slab at vol={vol}|lay={lay} "
                    f"(ix={ix}, iy={iy}): {raw_cell!r}"
                )

            tx0 = thick / x0
            if tx0 >= max_sct_tx0:
                raise ValueError(
                    f"Chimera / excessive material detected on SCT vol={vol}|lay={lay} "
                    f"at (ix={ix}, iy={iy}): t/X0={tx0:.6f} >= limit {max_sct_tx0:.6f}"
                )

            nonzero_cells += 1
            if tx0 > max_tx0:
                max_tx0 = tx0
                max_cell = (ix, iy)

            acts_row.append(
                {
                    "material": [
                        _clean_zero(x0),
                        _clean_zero(l0),
                        _clean_zero(ar),
                        _clean_zero(z_eff),
                        _clean_zero(m_rho),
                    ],
                    "thickness": _clean_zero(thick),
                }
            )
        acts_data.append(acts_row)

    if nonzero_cells == 0 or max_tx0 <= 0.0:
        raise ValueError(f"SCT vol={vol}|lay={lay} has zero non-empty cells!")

    return acts_data, {
        "nonzero_cells": nonzero_cells,
        "max_t_over_X0": max_tx0,
        "max_cell_ix_iy": list(max_cell),
    }


def _validate_sct_payload_binning(
    sct_payload: Mapping[str, Any],
    ref_binningdata: Sequence[Mapping[str, Any]],
) -> None:
    """Validate M0a Section 1.2 schema header and exact 60x120 binning match vs CVMFS map."""
    schema_ver = sct_payload.get("schema_version")
    if not isinstance(schema_ver, int) or schema_ver < 1:
        raise ValueError(f"Invalid SCT grid schema_version: {schema_ver!r}")

    frame = sct_payload.get("frame")
    if frame is not None and frame != "physical_faser_F_mm":
        raise ValueError(
            f"Unexpected SCT grid frame '{frame}', expected 'physical_faser_F_mm'"
        )

    binning = sct_payload.get("binning")
    if not isinstance(binning, Mapping):
        raise ValueError("SCT grid missing required 'binning' object")

    if int(binning["n_x"]) != SCT_NX or int(binning["n_y"]) != SCT_NY:
        raise ValueError(
            f"SCT grid binning shape ({binning['n_x']}, {binning['n_y']}) != ({SCT_NX}, {SCT_NY})"
        )

    if len(ref_binningdata) < 2:
        raise ValueError("Reference CVMFS SCT binUtility missing binX/binY entries")
    bx, by = ref_binningdata[0], ref_binningdata[1]
    if str(bx["value"]) != "binX" or str(by["value"]) != "binY":
        raise ValueError(f"Unexpected CVMFS binning axes: {bx['value']}, {by['value']}")
    if int(bx["bins"]) != SCT_NX or int(by["bins"]) != SCT_NY:
        raise ValueError(f"Unexpected CVMFS binning counts: {bx['bins']}, {by['bins']}")

    checks = (
        ("x_min_mm", float(binning["x_min_mm"]), float(bx["min"])),
        ("x_max_mm", float(binning["x_max_mm"]), float(bx["max"])),
        ("y_min_mm", float(binning["y_min_mm"]), float(by["min"])),
        ("y_max_mm", float(binning["y_max_mm"]), float(by["max"])),
    )
    for label, got, expected in checks:
        if abs(got - expected) > 1e-5:
            raise ValueError(
                f"SCT grid binning.{label}={got} does not match CVMFS binUtility {expected}"
            )


def _make_passive_entry(spec: Mapping[str, Any], slab: Mapping[str, Any]) -> dict:
    """Create an unrotated ACTS BinnedSurfaceMaterial JSON entry for a passive centerBoundary."""
    xhl = _clean_zero(float(spec["xhl"]))
    yhl = _clean_zero(float(spec["yhl"]))
    x_f = _clean_zero(float(spec["x_f"]))
    y_f = _clean_zero(float(spec["y_f"]))
    z_f = _clean_zero(float(spec["z_f"]))
    cell = {
        "material": [_clean_zero(v) for v in slab["material"]],
        "thickness": _clean_zero(float(slab["thickness"])),
    }
    return {
        "layer": int(spec["layer"]),
        "sensitive": int(spec["sensitive"]),
        "value": {
            "material": {
                "binUtility": {
                    "binningdata": [
                        {
                            "bins": 2,
                            "max": xhl,
                            "min": _clean_zero(-xhl),
                            "option": "open",
                            "type": "equidistant",
                            "value": "binX",
                        },
                        {
                            "bins": 2,
                            "max": yhl,
                            "min": _clean_zero(-yhl),
                            "option": "open",
                            "type": "equidistant",
                            "value": "binY",
                        },
                    ],
                    "transform": {
                        "rotation": None,
                        "translation": [x_f, y_f, z_f],
                    },
                },
                "data": [
                    [copy.deepcopy(cell), copy.deepcopy(cell)],
                    [copy.deepcopy(cell), copy.deepcopy(cell)],
                ],
                "mapMaterial": True,
                "mappingType": "Default",
                "type": "binned",
            }
        },
        "volume": int(spec["volume"]),
    }


def _decode_transform(tr: Mapping[str, Any]) -> Tuple[np.ndarray, np.ndarray]:
    rot = tr.get("rotation")
    mat = (
        np.eye(3, dtype=np.float64)
        if rot is None
        else np.asarray(rot, dtype=np.float64).reshape(3, 3)
    )
    trans = np.asarray(tr.get("translation") or [0.0, 0.0, 0.0], dtype=np.float64)
    return mat, trans


def rotate_material_map(unrotated: Mapping[str, Any]) -> dict:
    """Apply exact row-major R_{F->A} rotation to every binUtility transform; keep data bit-identical."""
    rotated = copy.deepcopy(dict(unrotated))
    for section in ("Surfaces", "Volumes"):
        for entry in rotated[section]["entries"]:
            bu = entry["value"].get("material", {}).get("binUtility")
            if bu is None:
                continue
            old_r, old_t = _decode_transform(bu.get("transform", {}))
            new_r = [_clean_zero(v) for v in (R_F_TO_A @ old_r).flatten().tolist()]
            new_t = [_clean_zero(v) for v in (R_F_TO_A @ old_t).tolist()]
            bu["transform"] = {
                "rotation": new_r,
                "translation": new_t,
            }
    return _scrub_negative_zeros(rotated)


def build_complete_fasernu04_maps(
    source_map: Mapping[str, Any],
    sct_payload: Mapping[str, Any],
    passive_slabs: Mapping[str, Mapping[str, Any]],
    *,
    max_sct_tx0: float = DEFAULT_MAX_SCT_TX0,
) -> Tuple[dict, dict, Dict[str, Any]]:
    """Construct verified unrotated and rotated 24-surface FASERNU-04 ACTS material maps."""
    src_entries = source_map["Surfaces"]["entries"]
    src_by_gid: Dict[Tuple[int, int, int, int, int], dict] = {_gid_key(e): e for e in src_entries}

    # Ensure all 12 SCT binUtility templates exist in frozen CVMFS map
    required_sct_gids = [(vol, 0, lay, 1, 0) for vol in SCT_VOLUMES for lay in SCT_LAYERS]
    for gid in required_sct_gids:
        if gid not in src_by_gid:
            raise ValueError(f"Frozen CVMFS source map missing required SCT GID {gid}")

    ref_binningdata = src_by_gid[(2, 0, 2, 1, 0)]["value"]["material"]["binUtility"]["binningdata"]
    _validate_sct_payload_binning(sct_payload, ref_binningdata)

    stations = sct_payload.get("stations")
    if not isinstance(stations, Mapping):
        raise ValueError("SCT grid missing required 'stations' mapping")

    entries: List[dict] = []
    sct_stats: Dict[str, Any] = {}

    # 1. Build 12 active SCT/IFT app=1 surfaces (exact CVMFS binUtility + M0a 60x120 slabs)
    for vol in SCT_VOLUMES:
        vol_key = str(vol)
        if vol_key not in stations:
            raise ValueError(f"SCT grid missing required station '{vol_key}'")
        layers_map = stations[vol_key].get("layers")
        if not isinstance(layers_map, Mapping):
            raise ValueError(f"SCT grid station '{vol_key}' missing 'layers' mapping")

        for lay in SCT_LAYERS:
            lay_key = str(lay)
            if lay_key not in layers_map:
                raise ValueError(f"SCT grid station '{vol_key}' missing layer '{lay_key}'")

            gid = (vol, 0, lay, 1, 0)
            template_entry = src_by_gid[gid]
            template_bu = copy.deepcopy(template_entry["value"]["material"]["binUtility"])
            if template_bu["binningdata"] != ref_binningdata:
                raise ValueError(f"CVMFS SCT GID {gid} has non-matching binningdata")

            acts_data, layer_stat = _convert_sct_layer_grid(
                vol, lay, layers_map[lay_key], max_sct_tx0=max_sct_tx0
            )
            sct_stats[f"vol={vol}|lay={lay}|app=1"] = layer_stat

            entries.append(
                {
                    "approach": 1,
                    "layer": lay,
                    "value": {
                        "material": {
                            "binUtility": _scrub_negative_zeros(template_bu),
                            "data": acts_data,
                            "mapMaterial": True,
                            "mappingType": "Default",
                            "type": "binned",
                        }
                    },
                    "volume": vol,
                }
            )

    # 2. Build 12 passive lay=2|sen=1 surfaces (5 Veto/Pb + 2 Dipole0 windows + 3 Dipole Air + 2 Trigger)
    for spec in PASSIVE_SURFACES:
        entries.append(_make_passive_entry(spec, passive_slabs[spec["kind"]]))

    # 3. Sort strictly by ascending GeometryIdentifier (vol, bnd, lay, app, sen)
    entries.sort(key=_gid_key)

    unrotated = _scrub_negative_zeros(
        {
            "Surfaces": {
                "acts-geometry-hierarchy-map": copy.deepcopy(
                    source_map["Surfaces"]["acts-geometry-hierarchy-map"]
                ),
                "entries": entries,
            },
            "Volumes": {
                "acts-geometry-hierarchy-map": copy.deepcopy(
                    source_map["Volumes"]["acts-geometry-hierarchy-map"]
                ),
                "entries": [],
            },
        }
    )
    rotated = rotate_material_map(unrotated)
    return unrotated, rotated, sct_stats


def _search_equidistant_open_bin(val: float, vmin: float, vmax: float, nbins: int) -> int:
    if nbins <= 1:
        return 0
    if val <= vmin:
        return 0
    if val >= vmax:
        return nbins - 1
    frac = (val - vmin) / (vmax - vmin)
    idx = int(math.floor(frac * nbins))
    return max(0, min(nbins - 1, idx))


def lookup_surface_tx0(
    entry: Mapping[str, Any],
    pos_active_mm: Sequence[float],
    *,
    shape: str = "plane",
    check_bounds: bool = True,
) -> Tuple[float, bool, Tuple[float, float, float]]:
    """Decode an ACTS JSON surface entry at `pos_active_mm`, optionally enforcing bounds."""
    mat = entry["value"]["material"]
    bu = mat["binUtility"]
    bd0, bd1 = bu["binningdata"][0], bu["binningdata"][1]
    r_mat, t_vec = _decode_transform(bu["transform"])
    pos = np.asarray(pos_active_mm, dtype=np.float64)
    loc = r_mat.T @ (pos - t_vec)

    lx, ly, lz = float(loc[0]), float(loc[1]), float(loc[2])
    min_x, max_x = float(bd0["min"]), float(bd0["max"])
    min_y, max_y = float(bd1["min"]), float(bd1["max"])

    if check_bounds:
        if shape == "disc":
            if math.hypot(lx, ly) > max_x:
                return 0.0, False, (lx, ly, lz)
        else:
            if lx < min_x or lx > max_x or ly < min_y or ly > max_y:
                return 0.0, False, (lx, ly, lz)

    b0 = _search_equidistant_open_bin(lx, min_x, max_x, int(bd0["bins"]))
    b1 = _search_equidistant_open_bin(ly, min_y, max_y, int(bd1["bins"]))
    cell = mat["data"][b1][b0]
    raw_mat = cell.get("material")
    thick = float(cell.get("thickness", 0.0))
    if raw_mat is None or thick <= 0.0 or float(raw_mat[0]) <= 0.0:
        return 0.0, True, (lx, ly, lz)
    return thick / float(raw_mat[0]), True, (lx, ly, lz)


def _cell_tx0(cell: Mapping[str, Any]) -> float:
    raw_mat = cell.get("material")
    thick = float(cell.get("thickness", 0.0))
    if raw_mat is None or thick <= 0.0 or float(raw_mat[0]) <= 0.0:
        return 0.0
    return thick / float(raw_mat[0])


def verify_complete_maps(
    source_map: Mapping[str, Any],
    unrotated: Mapping[str, Any],
    rotated: Mapping[str, Any],
    *,
    max_sct_tx0: float = DEFAULT_MAX_SCT_TX0,
    s1_s3_ref_rel_tol: float = 0.0025,
) -> Dict[str, Any]:
    """Run exhaustive structural, physical budget, Trigger/Dipole bounds, and R_{F->A} checks."""
    # 0. Zero -0.0 and non-finite checks across full payloads
    _assert_no_negative_zero(unrotated, "unrotated")
    _assert_no_negative_zero(rotated, "rotated")

    if unrotated["Volumes"]["entries"] != [] or rotated["Volumes"]["entries"] != []:
        raise ValueError("Volumes.entries must be empty [] in both unrotated and rotated maps!")

    unrot_entries = unrotated["Surfaces"]["entries"]
    rot_entries = rotated["Surfaces"]["entries"]
    if len(unrot_entries) != 24 or len(rot_entries) != 24:
        raise ValueError(
            f"Expected exactly 24 surface entries, got unrot={len(unrot_entries)}, rot={len(rot_entries)}"
        )

    unrot_gids = tuple(_gid_key(e) for e in unrot_entries)
    rot_gids = tuple(_gid_key(e) for e in rot_entries)
    if unrot_gids != EXPECTED_24_GIDS or rot_gids != EXPECTED_24_GIDS:
        raise ValueError(
            f"Surface GIDs do not match exact ascending 24-surface inventory!\n"
            f"  got:      {unrot_gids}\n"
            f"  expected: {EXPECTED_24_GIDS}"
        )

    src_by_gid = {_gid_key(e): e for e in source_map["Surfaces"]["entries"]}
    unrot_by_gid = {_gid_key(e): e for e in unrot_entries}
    rot_by_gid = {_gid_key(e): e for e in rot_entries}

    # 1. Verify ALL 24 surfaces are strictly non-zero (ZERO stale zero-material placeholders)
    for gid, entry in unrot_by_gid.items():
        data = entry["value"]["material"]["data"]
        if not any(_cell_tx0(cell) > 0.0 for row in data for cell in row):
            raise ValueError(f"Surface {gid} has zero material everywhere (stale placeholder!)")

    # 2. SCT/IFT checks: preserved CVMFS binUtility, 60x120 shape, max t/X0 < max_sct_tx0, station parity
    sct_max_tx0_overall = 0.0
    for vol in SCT_VOLUMES:
        for lay in SCT_LAYERS:
            gid = (vol, 0, lay, 1, 0)
            entry = unrot_by_gid[gid]
            src_bu = _scrub_negative_zeros(src_by_gid[gid]["value"]["material"]["binUtility"])
            if entry["value"]["material"]["binUtility"] != src_bu:
                raise ValueError(f"SCT GID {gid} binUtility drifted from frozen CVMFS template!")
            data = entry["value"]["material"]["data"]
            if len(data) != SCT_NY or any(len(row) != SCT_NX for row in data):
                raise ValueError(f"SCT GID {gid} shape is not {SCT_NY}x{SCT_NX}")
            surf_max = max(_cell_tx0(cell) for row in data for cell in row)
            if not (0.0 < surf_max < max_sct_tx0):
                raise ValueError(
                    f"SCT GID {gid} max t/X0={surf_max:.6f} outside (0, {max_sct_tx0})"
                )
            sct_max_tx0_overall = max(sct_max_tx0_overall, surf_max)

    station_parity_max_abs_diff = 0.0
    for lay in SCT_LAYERS:
        ref_data = unrot_by_gid[(29, 0, lay, 1, 0)]["value"]["material"]["data"]
        for vol in (2, 25, 27):
            cmp_data = unrot_by_gid[(vol, 0, lay, 1, 0)]["value"]["material"]["data"]
            for iy in range(SCT_NY):
                for ix in range(SCT_NX):
                    diff = abs(_cell_tx0(cmp_data[iy][ix]) - _cell_tx0(ref_data[iy][ix]))
                    if diff > station_parity_max_abs_diff:
                        station_parity_max_abs_diff = diff

    # Guard against legacy Trigger leak on S1 l=2 (vol=25|lay=2)
    s1_l2_clean, _, _ = lookup_surface_tx0(unrot_by_gid[(25, 0, 2, 1, 0)], (25.0, 0.0, 9.3575))
    s3_l2_clean, _, _ = lookup_surface_tx0(unrot_by_gid[(29, 0, 2, 1, 0)], (25.0, 0.0, 2389.3575))
    if abs(s1_l2_clean - s3_l2_clean) >= 0.002:
        raise ValueError(
            f"S1 l=2 Trigger leak / anomaly at (25,0): S1={s1_l2_clean:.6f} vs S3={s3_l2_clean:.6f}"
        )

    # 3. Exact Trigger staggered transforms in BOTH frames & 4 mm overlap check
    t20_unrot = unrot_by_gid[(20, 0, 2, 0, 1)]["value"]["material"]["binUtility"]["transform"]["translation"]
    t23_unrot = unrot_by_gid[(23, 0, 2, 0, 1)]["value"]["material"]["binUtility"]["transform"]["translation"]
    t20_rot = rot_by_gid[(20, 0, 2, 0, 1)]["value"]["material"]["binUtility"]["transform"]["translation"]
    t23_rot = rot_by_gid[(23, 0, 2, 0, 1)]["value"]["material"]["binUtility"]["transform"]["translation"]
    if t20_unrot != [0.0, 93.0, -36.65] or t20_rot != [-36.65, 93.0, 0.0]:
        raise ValueError(f"Trigger vol=20 translation mismatch: unrot={t20_unrot}, rot={t20_rot}")
    if t23_unrot != [0.0, -103.0, -21.75] or t23_rot != [-21.75, -103.0, 0.0]:
        raise ValueError(f"Trigger vol=23 translation mismatch: unrot={t23_unrot}, rot={t23_rot}")

    # Probe Trigger staggered coverage in BOTH frames
    def _eval_surface_both_frames(
        gid: Tuple[int, int, int, int, int],
        pt_f: Tuple[float, float, float],
        *,
        shape: str,
    ) -> Tuple[float, bool]:
        tx_u, in_u, loc_u = lookup_surface_tx0(unrot_by_gid[gid], pt_f, shape=shape)
        pt_a = tuple(float(v) for v in (R_F_TO_A @ np.asarray(pt_f, dtype=np.float64)))
        tx_r, in_r, loc_r = lookup_surface_tx0(rot_by_gid[gid], pt_a, shape=shape)
        if in_u != in_r or tx_u != tx_r:
            raise ValueError(
                f"Frame mismatch on {gid} at {pt_f}: unrot=({tx_u},{in_u}) vs rot=({tx_r},{in_r})"
            )
        if max(abs(a - b) for a, b in zip(loc_u, loc_r)) > 1e-11:
            raise ValueError(f"Local coord mismatch on {gid} at {pt_f}: {loc_u} vs {loc_r}")
        return tx_u, in_u

    trig_probes = (
        # (y_f, expect_v20_in, expect_v23_in)
        (93.0, True, False),
        (0.0, True, False),
        (-2.99, True, False),   # Just above 4 mm overlap upper edge y = -3.0 mm
        (-3.01, True, True),    # Just inside 4 mm overlap upper edge
        (-5.0, True, True),     # Center of 4 mm overlap y in [-7, -3]
        (-6.99, True, True),    # Just inside 4 mm overlap lower edge
        (-7.01, False, True),   # Just below 4 mm overlap lower edge y = -7.0 mm
        (-50.0, False, True),
        (-103.0, False, True),
    )
    trig_single_tx0 = (
        REF_PASSIVE_SLABS["trigger_scint_al"]["thickness"]
        / REF_PASSIVE_SLABS["trigger_scint_al"]["material"][0]
    )
    trig_overlap_tx0 = 0.0
    for y_probe, exp20, exp23 in trig_probes:
        tx20, in20 = _eval_surface_both_frames((20, 0, 2, 0, 1), (25.0, y_probe, -36.65), shape="plane")
        tx23, in23 = _eval_surface_both_frames((23, 0, 2, 0, 1), (25.0, y_probe, -21.75), shape="plane")
        if in20 != exp20 or in23 != exp23:
            raise ValueError(
                f"Trigger bounds failure at y={y_probe}: v20={in20} (exp {exp20}), v23={in23} (exp {exp23})"
            )
        if y_probe == -5.0:
            trig_overlap_tx0 = tx20 + tx23
    if not math.isclose(trig_overlap_tx0, 2.0 * trig_single_tx0, rel_tol=5e-4):
        raise ValueError(
            f"Trigger 4 mm overlap t/X0={trig_overlap_tx0:.6f} != {2.0 * trig_single_tx0:.6f}"
        )

    # 4. Dipole Disc bounds clipping probes in BOTH frames
    for vol in (16, 17, 18, 26, 28):
        spec = PASSIVE_BY_VOL[vol]
        gid = (vol, 0, 2, 0, 1)
        z_f = float(spec["z_f"])
        r_max = float(spec["xhl"])
        _, in_center = _eval_surface_both_frames(gid, (0.0, 0.0, z_f), shape="disc")
        _, in_r95 = _eval_surface_both_frames(gid, (95.0, 0.0, z_f), shape="disc")
        tx_out, in_r105 = _eval_surface_both_frames(gid, (105.0, 0.0, z_f), shape="disc")
        if not in_center or not in_r95 or in_r105 or tx_out != 0.0:
            raise ValueError(
                f"Dipole disc vol={vol} (r_max={r_max}) clip check failed: "
                f"center={in_center}, r95={in_r95}, r105={in_r105}"
            )
        # Window r=101 vs Bore Air r=100 distinction at r=100.5 mm
        _, in_r100p5 = _eval_surface_both_frames(gid, (100.5, 0.0, z_f), shape="disc")
        expect_r100p5 = r_max > 100.5
        if in_r100p5 != expect_r100p5:
            raise ValueError(
                f"Dipole disc vol={vol} (r_max={r_max}) boundary at r=100.5: "
                f"got {in_r100p5}, expected {expect_r100p5}"
            )

    # 5. Internal physics budget closure checks: I4, I5 (clean & 4mm overlap), S1..S3 clean (25, 0)
    i4_tx0 = 0.0
    i4_mass_g_cm2 = 0.0
    for vol in (4, 7, 9, 11, 14):
        spec = PASSIVE_BY_VOL[vol]
        gid = (vol, 0, 2, 0, 1)
        tx, inside = _eval_surface_both_frames(gid, (25.0, 0.0, float(spec["z_f"])), shape="plane")
        if not inside:
            raise ValueError(f"I4 surface vol={vol} unexpectedly outside at (25, 0)")
        i4_tx0 += tx
        cell = unrot_by_gid[gid]["value"]["material"]["data"][0][0]
        i4_mass_g_cm2 += cell["material"][4] * cell["material"][2] * cell["thickness"] * 100.0

    i4_rel_diff = abs(i4_tx0 - G4_REF_I4_TX0) / G4_REF_I4_TX0
    if i4_rel_diff >= 1e-3:
        raise ValueError(
            f"I4 budget closure failed: {i4_tx0:.6f} vs G4 {G4_REF_I4_TX0:.6f} (rel={i4_rel_diff:.6f})"
        )
    if abs(i4_mass_g_cm2 - 122.836) > 5e-3:
        raise ValueError(f"I4 mass closure failed: {i4_mass_g_cm2:.4f} vs 122.836 g/cm^2")

    # I5 passive sum at clean (25, 0) and 4mm Trigger overlap (25, -5)
    def _i5_passive_tx0(x_f: float, y_f: float) -> float:
        total = 0.0
        for vol in (16, 17, 18, 20, 23):
            spec = PASSIVE_BY_VOL[vol]
            tx, _ = _eval_surface_both_frames(
                (vol, 0, 2, 0, 1), (x_f, y_f, float(spec["z_f"])), shape=spec["shape"]
            )
            total += tx
        return total

    i5_passive_clean_tx0 = _i5_passive_tx0(25.0, 0.0)
    i5_passive_overlap_tx0 = _i5_passive_tx0(25.0, -5.0)
    s1_front_cfrp_tx0 = _cell_tx0(unrot_by_gid[(16, 0, 2, 0, 1)]["value"]["material"]["data"][0][0])
    i5_clean_incl_s1_cfrp_tx0 = i5_passive_clean_tx0 + s1_front_cfrp_tx0
    i5_overlap_incl_s1_cfrp_tx0 = i5_passive_overlap_tx0 + s1_front_cfrp_tx0

    i5_clean_rel_diff = abs(i5_clean_incl_s1_cfrp_tx0 - G4_REF_I5_CLEAN_INCL_S1_CFRP_TX0) / G4_REF_I5_CLEAN_INCL_S1_CFRP_TX0
    i5_overlap_rel_diff = abs(i5_overlap_incl_s1_cfrp_tx0 - G4_REF_I5_OVERLAP_INCL_S1_CFRP_TX0) / G4_REF_I5_OVERLAP_INCL_S1_CFRP_TX0
    if i5_clean_rel_diff >= 1e-3:
        raise ValueError(
            f"I5 clean budget closure failed: {i5_clean_incl_s1_cfrp_tx0:.6f} vs G4 "
            f"{G4_REF_I5_CLEAN_INCL_S1_CFRP_TX0:.6f} (rel={i5_clean_rel_diff:.6f})"
        )
    if i5_overlap_rel_diff >= 1e-3:
        raise ValueError(
            f"I5 4 mm overlap budget closure failed: {i5_overlap_incl_s1_cfrp_tx0:.6f} vs G4 "
            f"{G4_REF_I5_OVERLAP_INCL_S1_CFRP_TX0:.6f} (rel={i5_overlap_rel_diff:.6f})"
        )

    # S1..S3 clean (25, 0): 9 SCT planes (vol=25,27,29) + 2 ShortDipole Air discs (vol=26,28)
    station_clean_tx0: Dict[str, float] = {}
    for vol in SCT_VOLUMES:
        st_sum = 0.0
        for lay in SCT_LAYERS:
            gid = (vol, 0, lay, 1, 0)
            z_f = float(unrot_by_gid[gid]["value"]["material"]["binUtility"]["transform"]["translation"][2])
            tx, _ = _eval_surface_both_frames(gid, (25.0, 0.0, z_f), shape="plane")
            st_sum += tx
        station_clean_tx0[str(vol)] = st_sum

    short_dip_air_tx0 = 0.0
    for vol in (26, 28):
        z_f = float(PASSIVE_BY_VOL[vol]["z_f"])
        tx, _ = _eval_surface_both_frames((vol, 0, 2, 0, 1), (25.0, 0.0, z_f), shape="disc")
        short_dip_air_tx0 += tx

    s1_s3_sct_tx0 = station_clean_tx0["25"] + station_clean_tx0["27"] + station_clean_tx0["29"]
    s1_s3_total_tx0 = s1_s3_sct_tx0 + short_dip_air_tx0
    s1_s3_rel_diff = abs(s1_s3_total_tx0 - G4_REF_S1_S3_CLEAN_TX0) / G4_REF_S1_S3_CLEAN_TX0
    if s1_s3_rel_diff >= s1_s3_ref_rel_tol:
        raise ValueError(
            f"S1..S3 clean (25,0) budget closure failed: {s1_s3_total_tx0:.6f} vs G4 "
            f"{G4_REF_S1_S3_CLEAN_TX0:.6f} (rel={s1_s3_rel_diff:.6f} >= tol={s1_s3_ref_rel_tol:.6f})"
        )

    # 6. Exact 4,096 random 3D point/surface local-coordinate R_{F->A} closure + data bit-identity
    rng = np.random.default_rng(2026121015)
    pts_f = rng.uniform(-250.0, 250.0, (4096, 3))
    pts_f[:, 2] *= 10.0  # span [-2500, +2500] mm in z_F
    pts_a = pts_f @ R_F_TO_A.T

    max_local_diff_mm = 0.0
    for orig, rot in zip(unrot_entries, rot_entries):
        if _gid_key(orig) != _gid_key(rot):
            raise ValueError(f"GID ordering mismatch between unrotated and rotated: {_gid_key(orig)}")
        if orig["value"]["material"]["data"] != rot["value"]["material"]["data"]:
            raise ValueError(f"Data not bit-identical between unrotated and rotated on {_gid_key(orig)}")
        if (
            orig["value"]["material"]["binUtility"]["binningdata"]
            != rot["value"]["material"]["binUtility"]["binningdata"]
        ):
            raise ValueError(f"binningdata differs between unrotated and rotated on {_gid_key(orig)}")

        rot_mat_list = rot["value"]["material"]["binUtility"]["transform"]["rotation"]
        if rot_mat_list != EXPECTED_ROTATED_MATRIX_FLAT:
            raise ValueError(
                f"Rotated matrix mismatch on {_gid_key(rot)}: {rot_mat_list}"
            )

        u_f, t_f = _decode_transform(orig["value"]["material"]["binUtility"]["transform"])
        u_a, t_a = _decode_transform(rot["value"]["material"]["binUtility"]["transform"])
        # Acts::BinUtility::binTriple computes m_itransform * pos = R^T * (pos - t)
        local_f = (pts_f - t_f) @ u_f
        local_a = (pts_a - t_a) @ u_a
        diff_mm = float(np.max(np.abs(local_f - local_a)))
        if diff_mm > max_local_diff_mm:
            max_local_diff_mm = diff_mm

    if max_local_diff_mm >= 1e-11:
        raise ValueError(f"R_{{F->A}} local-coordinate closure failed: {max_local_diff_mm} mm >= 1e-11")

    # 7. FASERNU-03/04 z-offset local (x, y) invariance on all 12 passive surfaces
    for spec in PASSIVE_SURFACES:
        gid = (int(spec["volume"]), 0, int(spec["layer"]), 0, int(spec["sensitive"]))
        u_f, t_f = _decode_transform(unrot_by_gid[gid]["value"]["material"]["binUtility"]["transform"])
        u_a, t_a = _decode_transform(rot_by_gid[gid]["value"]["material"]["binUtility"]["transform"])
        for z_shift in (0.0, -5.0, 5.0, -10.0, 10.0):
            test_pt_f = np.array([37.5, spec["y_f"] - 42.25, spec["z_f"] + z_shift], dtype=np.float64)
            test_pt_a = R_F_TO_A @ test_pt_f
            loc_f = u_f.T @ (test_pt_f - t_f)
            loc_a = u_a.T @ (test_pt_a - t_a)
            if abs(loc_f[0] - 37.5) >= 1e-12 or abs(loc_f[1] + 42.25) >= 1e-12:
                raise ValueError(f"Passive local (x,y) shift failure on {gid}: {loc_f}")
            if float(np.max(np.abs(loc_f - loc_a))) >= 1e-12:
                raise ValueError(f"Passive frame z-invariance failure on {gid}: {loc_f} vs {loc_a}")

    pb_cell = unrot_by_gid[(9, 0, 2, 0, 1)]["value"]["material"]["data"][0][0]
    veto_cell = unrot_by_gid[(4, 0, 2, 0, 1)]["value"]["material"]["data"][0][0]
    trig_cell = unrot_by_gid[(20, 0, 2, 0, 1)]["value"]["material"]["data"][0][0]
    return {
        "total_surface_entries": len(unrot_entries),
        "nonzero_surface_entries": 24,
        "volumes_entries_count": 0,
        "sct_max_t_over_X0": sct_max_tx0_overall,
        "sct_chimera_limit_t_over_X0": max_sct_tx0,
        "station_parity_max_abs_diff_tx0": station_parity_max_abs_diff,
        "s1_l2_minus_s3_l2_at_25_0_tx0": s1_l2_clean - s3_l2_clean,
        "budgets_t_over_X0": {
            "lead_100mm": _cell_tx0(pb_cell),
            "veto_scint_al_21mm": _cell_tx0(veto_cell),
            "trigger_scint_al_11mm": _cell_tx0(trig_cell),
            "trigger_4mm_overlap": trig_overlap_tx0,
            "i4_total": i4_tx0,
            "i4_g4_ref": G4_REF_I4_TX0,
            "i4_rel_diff": i4_rel_diff,
            "i4_mass_g_cm2": i4_mass_g_cm2,
            "i5_passive_clean_25_0": i5_passive_clean_tx0,
            "i5_clean_incl_s1_cfrp": i5_clean_incl_s1_cfrp_tx0,
            "i5_clean_g4_ref": G4_REF_I5_CLEAN_INCL_S1_CFRP_TX0,
            "i5_clean_rel_diff": i5_clean_rel_diff,
            "i5_passive_overlap_25_m5": i5_passive_overlap_tx0,
            "i5_overlap_incl_s1_cfrp": i5_overlap_incl_s1_cfrp_tx0,
            "i5_overlap_g4_ref": G4_REF_I5_OVERLAP_INCL_S1_CFRP_TX0,
            "i5_overlap_rel_diff": i5_overlap_rel_diff,
            "stations_clean_25_0": station_clean_tx0,
            "short_dipoles_air_sum": short_dip_air_tx0,
            "s1_s3_total_clean_25_0": s1_s3_total_tx0,
            "s1_s3_g4_ref": G4_REF_S1_S3_CLEAN_TX0,
            "s1_s3_rel_diff": s1_s3_rel_diff,
        },
        "passive_surfaces": [
            {
                "gid": f"vol={s['volume']}|lay={s['layer']}|sen={s['sensitive']}",
                "name": s["name"],
                "shape": s["shape"],
                "translation_F_mm": unrot_by_gid[(s["volume"], 0, s["layer"], 0, s["sensitive"])][
                    "value"
                ]["material"]["binUtility"]["transform"]["translation"],
                "translation_A_mm": rot_by_gid[(s["volume"], 0, s["layer"], 0, s["sensitive"])][
                    "value"
                ]["material"]["binUtility"]["transform"]["translation"],
                "bounds_mm": [s["xhl"], s["yhl"]],
                "thickness_mm": unrot_by_gid[(s["volume"], 0, s["layer"], 0, s["sensitive"])][
                    "value"
                ]["material"]["data"][0][0]["thickness"],
                "t_over_X0": _cell_tx0(
                    unrot_by_gid[(s["volume"], 0, s["layer"], 0, s["sensitive"])]["value"]["material"]["data"][0][0]
                ),
            }
            for s in PASSIVE_SURFACES
        ],
        "r_f_to_a_closure": {
            "points_per_surface": 4096,
            "surfaces_checked": 24,
            "max_local_coordinate_diff_mm": max_local_diff_mm,
            "data_bit_identical": True,
            "zero_negative_zero_verified": True,
            "fasernu03_04_z_invariance_verified": True,
        },
    }


def write_json_and_gz(payload: Mapping[str, Any], json_path: Optional[Path], gz_paths: Sequence[Path]) -> None:
    """Serialize compact deterministic JSON and mtime=0 gzip archives."""
    raw_bytes = (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
    if json_path is not None:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_bytes(raw_bytes)
    for gz_path in gz_paths:
        gz_path.parent.mkdir(parents=True, exist_ok=True)
        with gz_path.open("wb") as raw_out:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw_out, mtime=0) as gz_out:
                gz_out.write(raw_bytes)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sct-grid",
        type=Path,
        default=DEFAULT_SCT_GRID,
        help="Path to M0a g4_fasernu04_sct_60x120.json.gz (or .json).",
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_FROZEN_CVMFS_MAP,
        help="Read-only frozen CVMFS material-maps-alma9.json for ACTS header and SCT binUtility transforms.",
    )
    parser.add_argument(
        "--g4-catalog",
        type=Path,
        default=None,
        help="Optional auxiliary G4 materials_catalog JSON/JSON.GZ if passive materials are absent from --sct-grid.",
    )
    parser.add_argument(
        "--eos-out-dir",
        type=Path,
        default=DEFAULT_EOS_OUT_DIR,
        help="Output directory for .json and deterministic .json.gz map pairs.",
    )
    parser.add_argument(
        "--package-data-dir",
        type=Path,
        default=None,
        help="Optional Calypso FaserActsGeometry/data directory to also write deterministic .json.gz map pairs.",
    )
    parser.add_argument(
        "--summary-json",
        type=Path,
        default=None,
        help="Optional output path for verification summary JSON (defaults to <eos-out-dir>/material_map_generation_summary.json).",
    )
    parser.add_argument(
        "--max-sct-tx0",
        type=float,
        default=DEFAULT_MAX_SCT_TX0,
        help="Fail-fast chimera upper bound on t/X0 for every cell of all 12 SCT/IFT surfaces.",
    )
    parser.add_argument(
        "--s1-s3-ref-rel-tol",
        type=float,
        default=0.0025,
        help="Relative closure tolerance for S1..S3 clean (25,0) t/X0 vs Geant4 reference 0.07309.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = build_arg_parser().parse_args(argv)

    source_map = _load_json_maybe_gz(args.source)
    sct_payload = _load_json_maybe_gz(args.sct_grid)
    passive_slabs, passive_sources = resolve_passive_slabs(sct_payload, args.g4_catalog)

    unrotated, rotated, sct_stats = build_complete_fasernu04_maps(
        source_map,
        sct_payload,
        passive_slabs,
        max_sct_tx0=args.max_sct_tx0,
    )
    summary = verify_complete_maps(
        source_map,
        unrotated,
        rotated,
        max_sct_tx0=args.max_sct_tx0,
        s1_s3_ref_rel_tol=args.s1_s3_ref_rel_tol,
    )
    summary["inputs"] = {
        "source_cvmfs_map": str(args.source.resolve()),
        "sct_grid": str(args.sct_grid.resolve()),
        "g4_catalog": str(args.g4_catalog.resolve()) if args.g4_catalog is not None else None,
        "passive_slab_sources": passive_sources,
    }
    summary["sct_surface_stats"] = sct_stats

    eos_unrot_json = args.eos_out_dir / f"{UNROTATED_BASENAME}.json"
    eos_unrot_gz = args.eos_out_dir / f"{UNROTATED_BASENAME}.json.gz"
    eos_rot_json = args.eos_out_dir / f"{ROTATED_BASENAME}.json"
    eos_rot_gz = args.eos_out_dir / f"{ROTATED_BASENAME}.json.gz"

    unrot_gz_targets: List[Path] = [eos_unrot_gz]
    rot_gz_targets: List[Path] = [eos_rot_gz]
    outputs: Dict[str, Optional[str]] = {
        "eos_unrotated_json": str(eos_unrot_json),
        "eos_unrotated_gz": str(eos_unrot_gz),
        "eos_rotated_json": str(eos_rot_json),
        "eos_rotated_gz": str(eos_rot_gz),
        "pkg_unrotated_gz": None,
        "pkg_rotated_gz": None,
    }

    if args.package_data_dir is not None:
        pkg_unrot_gz = args.package_data_dir / f"{UNROTATED_BASENAME}.json.gz"
        pkg_rot_gz = args.package_data_dir / f"{ROTATED_BASENAME}.json.gz"
        unrot_gz_targets.append(pkg_unrot_gz)
        rot_gz_targets.append(pkg_rot_gz)
        outputs["pkg_unrotated_gz"] = str(pkg_unrot_gz)
        outputs["pkg_rotated_gz"] = str(pkg_rot_gz)

    write_json_and_gz(unrotated, eos_unrot_json, unrot_gz_targets)
    write_json_and_gz(rotated, eos_rot_json, rot_gz_targets)

    summary_path = (
        args.summary_json
        if args.summary_json is not None
        else args.eos_out_dir / "material_map_generation_summary.json"
    )
    outputs["summary_json"] = str(summary_path)
    summary["outputs"] = outputs

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
