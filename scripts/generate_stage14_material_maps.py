#!/usr/bin/env python3
"""Deterministic generator for Stage 14 fixed 4-station ACTS material maps.

Reads the frozen CVMFS unrotated ACTS material map
(`material-maps-alma9.json`) and G4 material catalog (`g4_material_raytrace.json`)
without modifying any historical map, and produces a matched pair:

  1. Unrotated (physical FASER frame F: x_F, y_F, z_F):
     `material-maps-alma9-4st-fixed.json` (+ deterministic `.json.gz`)
  2. Rotated (ACTS internal frame A: x_A=z_F, y_A=y_F, z_A=-x_F, row-major R_{F->A}):
     `material-maps-alma9-4st-fixed-rotated-rowmajor.json` (+ deterministic `.json.gz`)

Modifications relative to frozen `material-maps-alma9.json`:
  - `vol=2|lay=2,4|app=1` and `vol=25..29` (including `vol=25,27,29|lay=2,4,6|app=1`):
    100% bit-identical to frozen CVMFS map.
  - `vol=2|lay=6|app=1`: retains exact `binUtility` (transform at `z_F=-1822.1075 mm`),
    replaces chimera Pb data with clean `vol=29|lay=6|app=1` 60x120 Si+CFRP slab grid.
  - Stale `vol=3..10` zero-material entries removed and replaced with exact 5 passive
    centerBoundary surfaces (`lay=2, sen=1`):
      * `vol=4`  (VetoStationA_1, z_F=-1790.40 mm, +/-150x+/-150, 2x2): 21 mm Scint+Al
      * `vol=7`  (VetoStationA_4, z_F=-1768.90 mm, +/-150x+/-150, 2x2): 21 mm Scint+Al
      * `vol=9`  (VetoRadiator,   z_F=-1694.65 mm, +/-200x+/-175, 2x2): 100 mm pure Pb
      * `vol=11` (VetoStationB_1, z_F=-1620.40 mm, +/-150x+/-150, 2x2): 21 mm Scint+Al
      * `vol=14` (VetoStationB_4, z_F=-1598.90 mm, +/-150x+/-150, 2x2): 21 mm Scint+Al
"""

import argparse
import copy
import gzip
import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

DEFAULT_FROZEN_CVMFS_MAP = Path(
    "/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
)
DEFAULT_G4_RAYTRACE_CANDIDATES = (
    Path(
        "/eos/home-x/xcheng/FASER/geoRotation_test_results/"
        "stage13_gluckstern/geometry/g4_material_raytrace.json"
    ),
    Path(
        "/eos/home-x/xcheng/FASER/geoRotation_test_results/"
        "stage11_physics_tasks/task04_muon_eloss/g4_material_raytrace.json"
    ),
)
DEFAULT_EOS_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/material_maps"
)
DEFAULT_PACKAGE_DATA_DIR = Path(
    "/tmp/stage14_4st_fix_wt/Tracking/Acts/FaserActsGeometry/data"
)

# Exact row-major rotation matrix R_{F->A}: (x_A, y_A, z_A) = (z_F, y_F, -x_F)
R_F_TO_A = np.array([[0.0, 0.0, 1.0], [0.0, 1.0, 0.0], [-1.0, 0.0, 0.0]], dtype=np.float64)

# Verified Section 1.3 ACTS MaterialSlab constants (native ACTS units: mm, mol/mm^3)
# Schema in material-maps-alma9.json: {"material": [X0, L0, Ar, Z, molarRho], "thickness": t}
REF_LEAD_SLAB = {
    "material": [
        5.61180141357,
        182.471529917,
        207.19,
        82.0,
        5.478063613108741e-5,
    ],
    "thickness": 100.0,
}

REF_VETO_SCINT_AL_SLAB = {
    "material": [
        360.46884137993413,
        674.244720026147,
        6.838700622848596,
        3.6553394780121984,
        1.6252043081330507e-4,
    ],
    "thickness": 21.0,
}

# Exact passive surfaces for FASERNU-04 (binUtility transform z_F is neutral to
# binX/binY lookup in Acts::BinUtility::binTriple(Vector3), so FASERNU-03 works cleanly too).
PASSIVE_SURFACES = (
    {"volume": 4, "layer": 2, "sensitive": 1, "name": "VetoStationA_1", "z_f": -1790.40, "xhl": 150.0, "yhl": 150.0, "kind": "scint_al"},
    {"volume": 7, "layer": 2, "sensitive": 1, "name": "VetoStationA_4", "z_f": -1768.90, "xhl": 150.0, "yhl": 150.0, "kind": "scint_al"},
    {"volume": 9, "layer": 2, "sensitive": 1, "name": "VetoRadiator",   "z_f": -1694.65, "xhl": 200.0, "yhl": 175.0, "kind": "lead"},
    {"volume": 11, "layer": 2, "sensitive": 1, "name": "VetoStationB_1", "z_f": -1620.40, "xhl": 150.0, "yhl": 150.0, "kind": "scint_al"},
    {"volume": 14, "layer": 2, "sensitive": 1, "name": "VetoStationB_4", "z_f": -1598.90, "xhl": 150.0, "yhl": 150.0, "kind": "scint_al"},
)


def _clean_zero(value: float) -> float:
    return 0.0 if value == 0.0 else float(value)


def _gid_key(entry: dict) -> Tuple[int, int, int, int, int]:
    return (
        int(entry.get("volume", 0)),
        int(entry.get("boundary", 0)),
        int(entry.get("layer", 0)),
        int(entry.get("approach", 0)),
        int(entry.get("sensitive", 0)),
    )


def _material_from_g4_catalog(catalog_entry: dict) -> Tuple[float, float, float, float, float]:
    """Compute ACTS [X0_mm, L0_mm, Ar_g_mol, Z, molarRho_mol_mm3] from G4 catalog entry."""
    x0_mm = float(catalog_entry["radlen_mm"])
    l0_mm = float(catalog_entry["nuc_inter_len_mm"])
    rho_g_cm3 = float(catalog_entry["density_g_cm3"])
    elems = catalog_entry["elements"]
    n_tot = sum(float(el["mass_fraction"]) / float(el["A_g_mol"]) for el in elems)
    ar_eff = 1.0 / n_tot
    z_eff = sum((float(el["mass_fraction"]) / float(el["A_g_mol"])) * float(el["Z"]) for el in elems) / n_tot
    molar_rho = (rho_g_cm3 * 1e-3) / ar_eff  # mol/mm^3
    return (x0_mm, l0_mm, ar_eff, z_eff, molar_rho)


def _average_slabs_acts(layers: List[Tuple[Tuple[float, float, float, float, float], float]]) -> dict:
    """Exact Acts::MaterialSlab::averageLayers implementation."""
    t_tot = sum(t for _, t in layers)
    inv_x0 = sum(t / mat[0] for mat, t in layers) / t_tot
    inv_l0 = sum(t / mat[1] for mat, t in layers) / t_tot
    molar_rho_avg = sum(t * mat[4] for mat, t in layers) / t_tot
    mass_rho_avg = sum(t * mat[4] * mat[2] for mat, t in layers) / t_tot  # g/mm^3
    ar_avg = mass_rho_avg / molar_rho_avg
    z_avg = sum(t * mat[4] * mat[3] for mat, t in layers) / sum(t * mat[4] for mat, t in layers)
    return {
        "material": [1.0 / inv_x0, 1.0 / inv_l0, ar_avg, z_avg, molar_rho_avg],
        "thickness": t_tot,
    }


def _resolve_slabs(g4_raytrace_path: Optional[Path]) -> Tuple[dict, dict, str]:
    """Derive pure Lead and 21 mm Scint+Al slabs and assert Section 1.3 closure."""
    raytrace_file = None
    if g4_raytrace_path is not None and g4_raytrace_path.is_file():
        raytrace_file = g4_raytrace_path
    else:
        for candidate in DEFAULT_G4_RAYTRACE_CANDIDATES:
            if candidate.is_file():
                raytrace_file = candidate
                break

    if raytrace_file is not None:
        raw = json.loads(raytrace_file.read_text(encoding="utf-8"))
        cat = raw["materials_catalog"]
        lead_mat = _material_from_g4_catalog(cat["Lead"])
        scint_mat = _material_from_g4_catalog(cat["Scintillator"])
        al_mat = _material_from_g4_catalog(cat["Aluminium"])
        lead_slab = {"material": list(lead_mat), "thickness": 100.0}
        scint_al_slab = _average_slabs_acts([(scint_mat, 20.0), (al_mat, 1.0)])
        source_desc = str(raytrace_file.resolve())
    else:
        lead_slab = copy.deepcopy(REF_LEAD_SLAB)
        scint_al_slab = copy.deepcopy(REF_VETO_SCINT_AL_SLAB)
        source_desc = "verified_section_1_3_constants"

    # Cross-check every component against Section 1.3 reference values (< 1e-5 relative)
    for label, actual, ref in (
        ("Lead", lead_slab, REF_LEAD_SLAB),
        ("Scint+Al", scint_al_slab, REF_VETO_SCINT_AL_SLAB),
    ):
        assert math.isclose(actual["thickness"], ref["thickness"], rel_tol=1e-9), (
            f"{label} thickness mismatch: {actual['thickness']} vs {ref['thickness']}"
        )
        for idx, (a, r) in enumerate(zip(actual["material"], ref["material"])):
            assert math.isclose(a, r, rel_tol=1e-5), (
                f"{label} material[{idx}] mismatch: {a} vs {r}"
            )

    # Physics budget closure checks (Section 1.3)
    pb_tx0 = lead_slab["thickness"] / lead_slab["material"][0]
    sc_tx0 = scint_al_slab["thickness"] / scint_al_slab["material"][0]
    i4_tx0 = 4.0 * sc_tx0 + pb_tx0
    assert abs(pb_tx0 - 17.819590) < 1e-4, f"Unexpected Pb t/X0: {pb_tx0}"
    assert abs(sc_tx0 - 0.058257) < 1e-4, f"Unexpected Scint+Al t/X0: {sc_tx0}"
    assert abs(i4_tx0 - 18.052620) < 1e-4, f"Unexpected total I4 t/X0: {i4_tx0}"

    # Mass density closure: mass [g/cm^2] = (molarRho [mol/mm^3] * Ar [g/mol]) * t [mm] * 100 [mm^2/cm^2]
    pb_mass = lead_slab["material"][4] * lead_slab["material"][2] * lead_slab["thickness"] * 100.0
    sc_mass = scint_al_slab["material"][4] * scint_al_slab["material"][2] * scint_al_slab["thickness"] * 100.0
    i4_mass = 4.0 * sc_mass + pb_mass
    assert abs(pb_mass - 113.500) < 1e-3, f"Unexpected Pb mass: {pb_mass}"
    assert abs(sc_mass - 2.334) < 1e-3, f"Unexpected Scint+Al mass: {sc_mass}"
    assert abs(i4_mass - 122.836) < 2e-3, f"Unexpected total I4 mass: {i4_mass}"

    return lead_slab, scint_al_slab, source_desc


def _make_passive_entry(spec: dict, slab: dict) -> dict:
    """Create an unrotated ACTS BinnedSurfaceMaterial JSON entry matching material-maps-alma9.json."""
    xhl = float(spec["xhl"])
    yhl = float(spec["yhl"])
    z_f = float(spec["z_f"])
    cell = {"material": [float(v) for v in slab["material"]], "thickness": float(slab["thickness"])}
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
                            "min": -xhl,
                            "option": "open",
                            "type": "equidistant",
                            "value": "binX",
                        },
                        {
                            "bins": 2,
                            "max": yhl,
                            "min": -yhl,
                            "option": "open",
                            "type": "equidistant",
                            "value": "binY",
                        },
                    ],
                    "transform": {
                        "rotation": None,
                        "translation": [0.0, 0.0, z_f],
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


def _decode_transform(tr: dict) -> Tuple[np.ndarray, np.ndarray]:
    rot = tr.get("rotation")
    mat = np.eye(3, dtype=np.float64) if rot is None else np.asarray(rot, dtype=np.float64).reshape(3, 3)
    trans = np.asarray(tr.get("translation") or [0.0, 0.0, 0.0], dtype=np.float64)
    return mat, trans


def _rotate_map(unrotated: dict) -> dict:
    """Apply exact row-major R_{F->A} rotation to every binUtility transform; keep data bit-identical."""
    rotated = copy.deepcopy(unrotated)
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
    return rotated


def build_fixed_4st_maps(source_map: dict, lead_slab: dict, scint_al_slab: dict) -> Tuple[dict, dict]:
    """Construct verified unrotated and rotated fixed 4-station maps from frozen CVMFS map."""
    src_entries = source_map["Surfaces"]["entries"]
    src_by_gid: Dict[Tuple[int, int, int, int, int], dict] = {_gid_key(e): e for e in src_entries}

    # Required frozen entries
    ift_p2_src = src_by_gid[(2, 0, 6, 1, 0)]
    s3_p2_src = src_by_gid[(29, 0, 6, 1, 0)]
    assert (
        ift_p2_src["value"]["material"]["binUtility"]["binningdata"]
        == s3_p2_src["value"]["material"]["binUtility"]["binningdata"]
    ), "IFT P2 and S3 P2 binningdata unexpectedly differ!"

    new_entries: List[dict] = []
    # 1. Keep vol=2 (IFT): lay=2,4 bit-identical; lay=6 clean S3 P2 data with original -1822.1075 transform
    for e in src_entries:
        vol = int(e.get("volume", 0))
        if vol == 2:
            cloned = copy.deepcopy(e)
            if int(e.get("layer", 0)) == 6 and int(e.get("approach", 0)) == 1:
                cloned["value"]["material"]["data"] = copy.deepcopy(s3_p2_src["value"]["material"]["data"])
            new_entries.append(cloned)

    # 2. Replace stale vol=3..10 zero-material placeholders with exact 5 active passive surfaces
    for spec in PASSIVE_SURFACES:
        slab = lead_slab if spec["kind"] == "lead" else scint_al_slab
        new_entries.append(_make_passive_entry(spec, slab))

    # 3. Keep vol >= 25 (S1, ShortDipole_1, S2, ShortDipole_2, S3) 100% bit-identical
    for e in src_entries:
        vol = int(e.get("volume", 0))
        if vol >= 25:
            new_entries.append(copy.deepcopy(e))

    unrotated = {
        "Surfaces": {
            "acts-geometry-hierarchy-map": copy.deepcopy(
                source_map["Surfaces"]["acts-geometry-hierarchy-map"]
            ),
            "entries": new_entries,
        },
        "Volumes": copy.deepcopy(source_map["Volumes"]),
    }
    rotated = _rotate_map(unrotated)
    return unrotated, rotated


def verify_maps(source_map: dict, unrotated: dict, rotated: dict) -> dict:
    """Run exhaustive structural, physical, and transform closure assertions."""
    src_by_gid = {_gid_key(e): e for e in source_map["Surfaces"]["entries"]}
    unrot_entries = unrotated["Surfaces"]["entries"]
    rot_entries = rotated["Surfaces"]["entries"]
    assert len(unrot_entries) == len(rot_entries) == 19, (
        f"Expected 19 surface entries (12 SCT/IFT + 5 Veto/Pb + 2 Dipole), got {len(unrot_entries)}"
    )

    # Strictly ascending GeometryIdentifier order
    gids = [_gid_key(e) for e in unrot_entries]
    assert gids == sorted(gids) and len(set(gids)) == len(gids), "Surface GIDs not strictly ascending!"

    unrot_by_gid = {_gid_key(e): e for e in unrot_entries}
    rot_by_gid = {_gid_key(e): e for e in rot_entries}

    # 1. Bit-identity of vol=2|lay=2,4|app=1 and vol=25..29 (including vol=25,27,29|lay=2,4,6|app=1)
    preserved_gids = [
        (2, 0, 2, 1, 0),
        (2, 0, 4, 1, 0),
        (25, 0, 2, 1, 0),
        (25, 0, 4, 1, 0),
        (25, 0, 6, 1, 0),
        (26, 0, 2, 0, 1),
        (27, 0, 2, 1, 0),
        (27, 0, 4, 1, 0),
        (27, 0, 6, 1, 0),
        (28, 0, 2, 0, 1),
        (29, 0, 2, 1, 0),
        (29, 0, 4, 1, 0),
        (29, 0, 6, 1, 0),
    ]
    for gid in preserved_gids:
        assert unrot_by_gid[gid] == src_by_gid[gid], f"Preserved GID {gid} is not bit-identical!"

    # 2. Clean vol=2|lay=6|app=1 check
    ift_p2 = unrot_by_gid[(2, 0, 6, 1, 0)]
    assert ift_p2["value"]["material"]["binUtility"] == src_by_gid[(2, 0, 6, 1, 0)]["value"]["material"]["binUtility"]
    assert ift_p2["value"]["material"]["binUtility"]["transform"]["translation"] == [0.0, 0.0, -1822.1075]
    assert ift_p2["value"]["material"]["data"] == src_by_gid[(29, 0, 6, 1, 0)]["value"]["material"]["data"]

    # 3. Stale vol=3..10 zero-material entries removed, replaced by exact 5 active passive entries
    nonzero_count = 0
    for e in unrot_entries:
        data = e["value"]["material"]["data"]
        if any(cell["thickness"] > 0.0 for row in data for cell in row):
            nonzero_count += 1
    assert nonzero_count == 17, f"Expected 17 non-zero surfaces, got {nonzero_count}"

    # 4. Exact local-coordinate equivalence across 4096 random 3D points per surface
    rng = np.random.default_rng(20261210)
    pts_f = rng.uniform(-250.0, 250.0, (4096, 3))
    pts_f[:, 2] *= 10.0  # span [-2500, +2500] mm in z_F
    pts_a = pts_f @ R_F_TO_A.T

    max_local_diff_mm = 0.0
    for orig, rot in zip(unrot_entries, rot_entries):
        assert _gid_key(orig) == _gid_key(rot)
        assert orig["value"]["material"]["data"] == rot["value"]["material"]["data"]
        assert (
            orig["value"]["material"]["binUtility"]["binningdata"]
            == rot["value"]["material"]["binUtility"]["binningdata"]
        )
        u_f, t_f = _decode_transform(orig["value"]["material"]["binUtility"]["transform"])
        u_a, t_a = _decode_transform(rot["value"]["material"]["binUtility"]["transform"])
        # Acts::BinUtility::binTriple computes m_itransform * pos = R^T * (pos - t)
        local_f = (pts_f - t_f) @ u_f
        local_a = (pts_a - t_a) @ u_a
        max_local_diff_mm = max(max_local_diff_mm, float(np.max(np.abs(local_f - local_a))))

    assert max_local_diff_mm < 1e-11, f"Local transform mismatch: {max_local_diff_mm} mm"

    # 5. Explicit FASERNU-04 and FASERNU-03 z-offset invariance check on vol=4,7,9,11,14
    # Acts::BinnedSurfaceMaterial::materialSlab(Vector3) calls BinUtility::binTriple(Vector3)
    # which applies m_itransform and reads binX (local x) and binY (local y), independent of local z.
    for spec in PASSIVE_SURFACES:
        gid = (spec["volume"], 0, spec["layer"], 0, spec["sensitive"])
        u_f, t_f = _decode_transform(unrot_by_gid[gid]["value"]["material"]["binUtility"]["transform"])
        u_a, t_a = _decode_transform(rot_by_gid[gid]["value"]["material"]["binUtility"]["transform"])
        for z_shift in (0.0, -5.0, +5.0, -10.0, +10.0):
            test_pt_f = np.array([37.5, -42.25, spec["z_f"] + z_shift])
            test_pt_a = R_F_TO_A @ test_pt_f
            loc_f = u_f.T @ (test_pt_f - t_f)
            loc_a = u_a.T @ (test_pt_a - t_a)
            assert abs(loc_f[0] - 37.5) < 1e-12 and abs(loc_f[1] + 42.25) < 1e-12
            assert np.max(np.abs(loc_f - loc_a)) < 1e-12

    pb_cell = unrot_by_gid[(9, 0, 2, 0, 1)]["value"]["material"]["data"][0][0]
    sc_cell = unrot_by_gid[(4, 0, 2, 0, 1)]["value"]["material"]["data"][0][0]
    return {
        "total_surface_entries": len(unrot_entries),
        "nonzero_surface_entries": nonzero_count,
        "preserved_gids_bit_identical": len(preserved_gids),
        "ift_p2_clean_from_s3_p2": True,
        "passive_surfaces": [
            {
                "gid": f"vol={s['volume']}|lay={s['layer']}|sen={s['sensitive']}",
                "name": s["name"],
                "z_f_mm": s["z_f"],
                "z_a_translation": rot_by_gid[(s["volume"], 0, s["layer"], 0, s["sensitive"])][
                    "value"
                ]["material"]["binUtility"]["transform"]["translation"],
                "bounds_mm": [s["xhl"], s["yhl"]],
                "thickness_mm": unrot_by_gid[(s["volume"], 0, s["layer"], 0, s["sensitive"])][
                    "value"
                ]["material"]["data"][0][0]["thickness"],
            }
            for s in PASSIVE_SURFACES
        ],
        "lead_t_over_X0": pb_cell["thickness"] / pb_cell["material"][0],
        "scint_al_t_over_X0": sc_cell["thickness"] / sc_cell["material"][0],
        "i4_total_t_over_X0": 4.0 * (sc_cell["thickness"] / sc_cell["material"][0])
        + (pb_cell["thickness"] / pb_cell["material"][0]),
        "max_local_coordinate_diff_mm": max_local_diff_mm,
        "fasernu03_04_z_invariance_verified": True,
    }


def _write_json_and_gz(payload: dict, json_path: Optional[Path], gz_paths: List[Path]) -> None:
    raw_bytes = (json.dumps(payload, separators=(",", ":"), sort_keys=True) + "\n").encode("utf-8")
    if json_path is not None:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_bytes(raw_bytes)
    for gz_path in gz_paths:
        gz_path.parent.mkdir(parents=True, exist_ok=True)
        with gz_path.open("wb") as raw_out:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw_out, mtime=0) as gz_out:
                gz_out.write(raw_bytes)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_FROZEN_CVMFS_MAP)
    parser.add_argument("--g4-raytrace", type=Path, default=None)
    parser.add_argument("--eos-dir", type=Path, default=DEFAULT_EOS_DIR)
    parser.add_argument("--package-data-dir", type=Path, default=DEFAULT_PACKAGE_DATA_DIR)
    args = parser.parse_args()

    source_map = json.loads(args.source.read_text(encoding="utf-8"))
    lead_slab, scint_al_slab, slab_source = _resolve_slabs(args.g4_raytrace)
    unrotated, rotated = build_fixed_4st_maps(source_map, lead_slab, scint_al_slab)
    summary = verify_maps(source_map, unrotated, rotated)
    summary["source_map"] = str(args.source.resolve())
    summary["slab_source"] = slab_source

    eos_unrot_json = args.eos_dir / "material-maps-alma9-4st-fixed.json"
    eos_unrot_gz = args.eos_dir / "material-maps-alma9-4st-fixed.json.gz"
    eos_rot_json = args.eos_dir / "material-maps-alma9-4st-fixed-rotated-rowmajor.json"
    eos_rot_gz = args.eos_dir / "material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz"

    pkg_unrot_gz = args.package_data_dir / "material-maps-alma9-4st-fixed.json.gz"
    pkg_rot_gz = args.package_data_dir / "material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz"

    _write_json_and_gz(unrotated, eos_unrot_json, [eos_unrot_gz, pkg_unrot_gz])
    _write_json_and_gz(rotated, eos_rot_json, [eos_rot_gz, pkg_rot_gz])

    summary["outputs"] = {
        "eos_unrotated_json": str(eos_unrot_json),
        "eos_unrotated_gz": str(eos_unrot_gz),
        "eos_rotated_json": str(eos_rot_json),
        "eos_rotated_gz": str(eos_rot_gz),
        "pkg_unrotated_gz": str(pkg_unrot_gz),
        "pkg_rotated_gz": str(pkg_rot_gz),
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
