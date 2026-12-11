#!/usr/bin/env python3
"""Unit tests for Stage 15 Module M0a (Live Geant4 FASERNU-04 2D G4Navigator Raytracer).

Covers pure-Python reference math, exact 3x3 slab moment averaging, strict `SCT::`
ancestor touchable-history filtering, `G4Material -> ACTS` `molarRho` units,
frozen `60x120` & `121x121` schema builders/validators, deterministic gzip I/O,
`--emit-cxx` atomic export, subprocess Athena+Calypso+overlay wrapper chaining,
`/proc/self/maps` overlay verification, and live `RTLD_NOLOAD` `ctypes` loading
(without compiling or running Athena).
"""

from __future__ import annotations

import copy
import ctypes
import gzip
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.probe_stage15_g4_2d_material import (  # noqa: E402
    AXIS_Z_PROFILE_X0_XY_F_MM,
    AXIS_Z_PROFILE_XY_F_MM,
    CPP_STAGE15_G4_2D_PROBE,
    DEFAULT_ATHENA_VERSION,
    DEFAULT_CONDITIONS,
    DEFAULT_GEOMETRY,
    DEFAULT_TIER3_RUN,
    EXPECTED_BLOCK_TX0_KEYS,
    FRAME_LABEL,
    GRID_2D_SPEC,
    MAX_ALLOWED_SCT_TX0,
    OVERLAY_LIB_NAME,
    RAYTRACE_BLOCKS,
    RAYTRACE_SCHEMA_VERSION,
    RAYTRACE_Z_RANGE_MM,
    REQUIRED_RAYTRACE_TOP_KEYS,
    REQUIRED_SCT_TOP_KEYS,
    RTLD_LAZY,
    RTLD_NOLOAD,
    RTLD_NOLOAD_MODE,
    SCT_BINNING,
    SCT_LAYER_ORDER,
    SCT_PLANE_WINDOWS_Z_LOCAL_MM,
    SCT_SCHEMA_VERSION,
    SCT_STATION_ORDER,
    SCT_STATIONS_Z_F_MM,
    SUBRAYS_PER_CELL,
    atomic_write_json,
    atomic_write_json_gz,
    average_subray_slabs,
    build_2d_raytrace_document,
    build_arg_parser,
    build_athena_calypso_shell_command,
    build_sct_60x120_document,
    emit_g4_probe_cxx,
    g4_material_to_acts,
    has_sct_ancestor,
    is_air_material,
    main as probe_main,
    open_loaded_shared_lib,
    resolve_output_paths,
    resolve_probe_lib_path,
    select_subproc_python_executable,
    slab_t_over_x0,
    subray_coordinates_for_cell,
    validate_2d_raytrace_document,
    validate_sct_60x120_document,
    verify_probe_lib_mapped,
    xy_to_sct_cell_index,
)


def _make_sample_materials_catalog() -> dict:
    return {
        "Air": {
            "density_g_cm3": 0.001214,
            "radlen_mm": 301519.53,
            "X0_g_cm2": 36.60447,
            "nuc_inter_len_mm": 704079.87,
            "mean_excitation_eV": 85.7,
            "acts_X0_mm": 301519.53,
            "acts_L0_mm": 704079.87,
            "acts_Ar": 14.4038,
            "acts_Z": 7.1958,
            "acts_molar_rho_mol_per_mm3": 8.428361e-8,
            "elements": [
                {"symbol": "N", "Z": 7.0, "A_g_mol": 14.0067, "mass_fraction": 0.755},
                {"symbol": "O", "Z": 8.0, "A_g_mol": 15.9994, "mass_fraction": 0.232},
                {"symbol": "Ar", "Z": 18.0, "A_g_mol": 39.948, "mass_fraction": 0.013},
            ],
        },
        "Silicon": {
            "density_g_cm3": 2.33,
            "radlen_mm": 93.69,
            "X0_g_cm2": 21.82977,
            "nuc_inter_len_mm": 465.2,
            "mean_excitation_eV": 173.0,
            "acts_X0_mm": 93.69,
            "acts_L0_mm": 465.2,
            "acts_Ar": 28.0855,
            "acts_Z": 14.0,
            "acts_molar_rho_mol_per_mm3": 8.29609585e-5,
            "elements": [
                {"symbol": "Si", "Z": 14.0, "A_g_mol": 28.0855, "mass_fraction": 1.0},
            ],
        },
    }


def _make_synthetic_raw_sct(slab: list[float] | None = None) -> dict:
    base_slab = slab if slab is not None else [4300.0, 12000.0, 20.0, 10.0, 5.0e-6, 31.5]
    n_x = SCT_BINNING["n_x"]
    n_y = SCT_BINNING["n_y"]
    stations = {}
    for vol in SCT_STATION_ORDER:
        layers = {}
        for lay in SCT_LAYER_ORDER:
            # 120 rows (iy) x 60 cols (ix)
            layers[lay] = [[list(base_slab) for _ in range(n_x)] for _ in range(n_y)]
        stations[vol] = {
            "z_center_mm": SCT_STATIONS_Z_F_MM[vol],
            "layers": layers,
        }
    return {
        "stations": stations,
        "materials_catalog": _make_sample_materials_catalog(),
        "raytrace_sct_seconds": 3.21,
    }


def _make_synthetic_axis_profile(scale: float = 1.0) -> list[dict]:
    segs = []
    cum_m = 0.0
    cum_x = 0.0
    for blk in RAYTRACE_BLOCKS:
        z0 = float(blk["z_min_mm"])
        z1 = float(blk["z_max_mm"])
        dz = z1 - z0
        x0_val = 0.01 * scale
        mass_val = 0.5 * scale
        cum_m += mass_val
        cum_x += x0_val
        segs.append(
            {
                "z0_mm": z0,
                "z1_mm": z1,
                "dz_mm": dz,
                "block_id": blk["id"],
                "volume": "Faser" if "Air" in blk["id"] else "SCT::Station",
                "material": "Air" if "Air" in blk["id"] else "Silicon",
                "density_g_cm3": 0.001214 if "Air" in blk["id"] else 2.33,
                "mass_g_cm2": mass_val,
                "X0": x0_val,
                "cum_mass_g_cm2": cum_m,
                "cum_X0": cum_x,
            }
        )
    return segs


def _make_synthetic_raw_raytrace() -> dict:
    n_rays = GRID_2D_SPEC["nx"] * GRID_2D_SPEC["ny"]
    blocks_tx0 = {
        key: [0.001 * (idx + 1)] * n_rays for idx, key in enumerate(EXPECTED_BLOCK_TX0_KEYS)
    }
    return {
        "blocks_tx0": blocks_tx0,
        "axis_z_profile": _make_synthetic_axis_profile(1.0),
        "axis_z_profile_x0": _make_synthetic_axis_profile(1.5),
        "materials_catalog": _make_sample_materials_catalog(),
        "raytrace_2d_seconds": 4.56,
    }


class TestStage15G4MaterialConversion(unittest.TestCase):
    def test_pure_lead_matches_blueprint_exact_molar_rho_units(self) -> None:
        # Pure G4 Lead from Blueprint Section 2.2:
        # [X0=5.611801, L0=182.47153, Ar=207.19, Z=82.0, molarRho=5.47806361e-5 mol/mm^3]
        acts = g4_material_to_acts(
            radlen_mm=5.611801,
            nuclear_inter_len_mm=182.47153,
            density_g_cm3=11.35,
            elements=[{"symbol": "Pb", "Z": 82.0, "A_g_mol": 207.19, "mass_fraction": 1.0}],
        )
        self.assertAlmostEqual(acts["X0"], 5.611801, places=12)
        self.assertAlmostEqual(acts["L0"], 182.47153, places=12)
        self.assertAlmostEqual(acts["Ar"], 207.19, places=12)
        self.assertAlmostEqual(acts["Z"], 82.0, places=12)
        # (11.35 g/cm^3 * 1e-3 cm^3/mm^3) / (207.19 g/mol) = 5.4780636131e-5 mol/mm^3
        self.assertAlmostEqual(acts["molarRho"], 5.478063613108741e-5, places=14)
        # Verify mass density recovery: molarRho [mol/mm^3] * Ar [g/mol] == rho * 1e-3 [g/mm^3]
        self.assertAlmostEqual(acts["molarRho"] * acts["Ar"], 11.35e-3, places=14)

    def test_compound_mixture_weighting_and_units(self) -> None:
        # Polystyrene (C8H8): w_C = 0.92258, w_H = 0.07742, rho = 1.032 g/cm^3
        w_c, a_c, z_c = 0.92258, 12.011, 6.0
        w_h, a_h, z_h = 0.07742, 1.00794, 1.0
        n_tot = w_c / a_c + w_h / a_h
        exp_ar = 1.0 / n_tot
        exp_z = ((w_c / a_c) * z_c + (w_h / a_h) * z_h) / n_tot
        exp_mrho = (1.032 * 1e-3) / exp_ar

        acts = g4_material_to_acts(
            radlen_mm=424.3499,
            nuclear_inter_len_mm=706.16,
            density_g_cm3=1.032,
            elements=[
                {"symbol": "C", "Z": z_c, "A_g_mol": a_c, "mass_fraction": w_c},
                {"symbol": "H", "Z": z_h, "A_g_mol": a_h, "mass_fraction": w_h},
            ],
        )
        self.assertAlmostEqual(acts["Ar"], exp_ar, places=12)
        self.assertAlmostEqual(acts["Z"], exp_z, places=12)
        self.assertAlmostEqual(acts["molarRho"], exp_mrho, places=14)
        self.assertAlmostEqual(acts["molarRho"] * acts["Ar"], 1.032e-3, places=14)

    def test_vacuum_or_invalid_material_returns_zero_tuple(self) -> None:
        zero = {"X0": 0.0, "L0": 0.0, "Ar": 0.0, "Z": 0.0, "molarRho": 0.0}
        self.assertEqual(g4_material_to_acts(0.0, 100.0, 1.0, [{"Z": 14, "A_g_mol": 28, "mass_fraction": 1.0}]), zero)
        self.assertEqual(g4_material_to_acts(100.0, 100.0, 0.0, [{"Z": 14, "A_g_mol": 28, "mass_fraction": 1.0}]), zero)
        self.assertEqual(g4_material_to_acts(100.0, 100.0, 1.0, []), zero)
        self.assertEqual(g4_material_to_acts(float("inf"), 100.0, 1.0, [{"Z": 14, "A_g_mol": 28, "mass_fraction": 1.0}]), zero)


class TestStage15SubrayQuadratureAndAverager(unittest.TestCase):
    def test_subray_3x3_midpoint_quadrature_partitions_cell_uniformly(self) -> None:
        coords = subray_coordinates_for_cell(0, 0, SCT_BINNING)
        self.assertEqual(len(coords), SUBRAYS_PER_CELL)
        dx = (SCT_BINNING["x_max_mm"] - SCT_BINNING["x_min_mm"]) / SCT_BINNING["n_x"]
        dy = (SCT_BINNING["y_max_mm"] - SCT_BINNING["y_min_mm"]) / SCT_BINNING["n_y"]
        x_c = SCT_BINNING["x_min_mm"] + 0.5 * dx
        y_c = SCT_BINNING["y_min_mm"] + 0.5 * dy

        xs = sorted({round(p[0], 10) for p in coords})
        ys = sorted({round(p[1], 10) for p in coords})
        self.assertEqual(len(xs), 3)
        self.assertEqual(len(ys), 3)
        # Exact midpoints of the 3 equal sub-intervals [-dx/2, -dx/6], [-dx/6, +dx/6], [+dx/6, +dx/2]
        for got, exp in zip(xs, (x_c - dx / 3.0, x_c, x_c + dx / 3.0)):
            self.assertAlmostEqual(got, exp, places=9)
        for got, exp in zip(ys, (y_c - dy / 3.0, y_c, y_c + dy / 3.0)):
            self.assertAlmostEqual(got, exp, places=9)
        # Mean of all 9 sub-rays equals exact cell center
        self.assertAlmostEqual(sum(p[0] for p in coords) / 9.0, x_c, places=12)
        self.assertAlmostEqual(sum(p[1] for p in coords) / 9.0, y_c, places=12)

        with self.assertRaises(ValueError):
            subray_coordinates_for_cell(-1, 0)
        with self.assertRaises(ValueError):
            subray_coordinates_for_cell(0, SCT_BINNING["n_y"])

    def test_uniform_single_material_is_exact_identity(self) -> None:
        si = g4_material_to_acts(
            93.69, 465.2, 2.33, [{"Z": 14.0, "A_g_mol": 28.0855, "mass_fraction": 1.0}]
        )
        subrays = [[{"dz_mm": 0.285, **si}] for _ in range(9)]
        slab = average_subray_slabs(subrays)
        self.assertAlmostEqual(slab[0], si["X0"], places=12)
        self.assertAlmostEqual(slab[1], si["L0"], places=12)
        self.assertAlmostEqual(slab[2], si["Ar"], places=12)
        self.assertAlmostEqual(slab[3], si["Z"], places=12)
        self.assertAlmostEqual(slab[4], si["molarRho"], places=14)
        self.assertAlmostEqual(slab[5], 0.285, places=12)

    def test_heterogeneous_3x3_cell_preserves_all_five_acts_moments(self) -> None:
        si = g4_material_to_acts(
            93.69, 465.2, 2.33, [{"Z": 14.0, "A_g_mol": 28.0855, "mass_fraction": 1.0}]
        )
        cfrp = g4_material_to_acts(
            238.5327,
            440.2602,
            1.78,
            [
                {"Z": 6.0, "A_g_mol": 12.011, "mass_fraction": 0.85},
                {"Z": 1.0, "A_g_mol": 1.00794, "mass_fraction": 0.05},
                {"Z": 8.0, "A_g_mol": 15.9994, "mass_fraction": 0.10},
            ],
        )
        air = g4_material_to_acts(
            301519.53,
            704079.87,
            0.001214,
            [
                {"Z": 7.0, "A_g_mol": 14.0067, "mass_fraction": 0.755},
                {"Z": 8.0, "A_g_mol": 15.9994, "mass_fraction": 0.232},
                {"Z": 18.0, "A_g_mol": 39.948, "mass_fraction": 0.013},
            ],
        )
        ndfeb_yoke = g4_material_to_acts(
            14.2, 170.0, 7.5, [{"Z": 26.0, "A_g_mol": 55.845, "mass_fraction": 1.0}]
        )

        # 3 sub-rays hit CFRP + Si + Air; 4 sub-rays hit CFRP + Air; 2 sub-rays are outside SCT::
        # (including a 100 mm NdFeB yoke step that MUST be rejected via accepted=False)
        subrays = []
        for _ in range(3):
            subrays.append(
                [
                    {"dz_mm": 0.40, **cfrp, "accepted": True},
                    {"dz_mm": 0.57, **si, "accepted": True},
                    {"dz_mm": 30.53, **air, "accepted": True},
                    {"dz_mm": 2.60, **air, "accepted": False},  # world air outside SCT::
                ]
            )
        for _ in range(4):
            subrays.append(
                [
                    {"dz_mm": 0.40, **cfrp, "accepted": True},
                    {"dz_mm": 31.10, **air, "accepted": True},
                ]
            )
        for _ in range(2):
            subrays.append(
                [
                    {"dz_mm": 34.25, **ndfeb_yoke, "accepted": False},  # rejected yoke!
                ]
            )

        slab = average_subray_slabs(subrays, n_subrays=9)
        x0_avg, l0_avg, ar_avg, z_avg, mrho_avg, t_avg = slab

        # Exact expected area-averaged moments over N_sub = 9
        exp_t = (3 * 31.5 + 4 * 31.5) / 9.0
        exp_tx0 = (
            3 * (0.40 / cfrp["X0"] + 0.57 / si["X0"] + 30.53 / air["X0"])
            + 4 * (0.40 / cfrp["X0"] + 31.10 / air["X0"])
        ) / 9.0
        exp_tl0 = (
            3 * (0.40 / cfrp["L0"] + 0.57 / si["L0"] + 30.53 / air["L0"])
            + 4 * (0.40 / cfrp["L0"] + 31.10 / air["L0"])
        ) / 9.0
        exp_moles_per_area = (
            3 * (0.40 * cfrp["molarRho"] + 0.57 * si["molarRho"] + 30.53 * air["molarRho"])
            + 4 * (0.40 * cfrp["molarRho"] + 31.10 * air["molarRho"])
        ) / 9.0
        exp_mass_per_area = (
            3
            * (
                0.40 * cfrp["molarRho"] * cfrp["Ar"]
                + 0.57 * si["molarRho"] * si["Ar"]
                + 30.53 * air["molarRho"] * air["Ar"]
            )
            + 4 * (0.40 * cfrp["molarRho"] * cfrp["Ar"] + 31.10 * air["molarRho"] * air["Ar"])
        ) / 9.0
        exp_z_moles_per_area = (
            3
            * (
                0.40 * cfrp["molarRho"] * cfrp["Z"]
                + 0.57 * si["molarRho"] * si["Z"]
                + 30.53 * air["molarRho"] * air["Z"]
            )
            + 4 * (0.40 * cfrp["molarRho"] * cfrp["Z"] + 31.10 * air["molarRho"] * air["Z"])
        ) / 9.0

        self.assertAlmostEqual(t_avg, exp_t, places=12)
        self.assertAlmostEqual(t_avg / x0_avg, exp_tx0, places=14)
        self.assertAlmostEqual(t_avg / l0_avg, exp_tl0, places=14)
        self.assertAlmostEqual(t_avg * mrho_avg, exp_moles_per_area, places=14)
        self.assertAlmostEqual(t_avg * mrho_avg * ar_avg, exp_mass_per_area, places=14)
        self.assertAlmostEqual(t_avg * mrho_avg * z_avg, exp_z_moles_per_area, places=14)
        self.assertLess(slab_t_over_x0(slab), MAX_ALLOWED_SCT_TX0)

    def test_empty_or_all_rejected_returns_zero_slab(self) -> None:
        self.assertEqual(average_subray_slabs([[] for _ in range(9)]), [0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
        rejected = [
            [{"dz_mm": 50.0, "X0": 10.0, "L0": 100.0, "Ar": 55.8, "Z": 26.0, "molarRho": 1e-4, "accepted": False}]
            for _ in range(9)
        ]
        self.assertEqual(average_subray_slabs(rejected), [0.0, 0.0, 0.0, 0.0, 0.0, 0.0])


class TestStage15SctAncestorFilter(unittest.TestCase):
    def test_strict_sct_prefix_ancestry(self) -> None:
        self.assertTrue(has_sct_ancestor(["SCT::BRLSensor", "SCT::OuterSideEnvelope", "SCT::Module", "SCT::Frame", "SCT::Station", "Faser"]))
        self.assertTrue(has_sct_ancestor(["SCT::Wrapping", "SCT::Station", "Faser"]))
        self.assertTrue(has_sct_ancestor(["InnerLeafWithoutPrefix", "SCT::Station", "Faser"]))

        # World air, Dipole yoke, Trigger, Veto/Pb, and fake substrings must be rejected
        self.assertFalse(has_sct_ancestor(["Faser"]))
        self.assertFalse(has_sct_ancestor(["Dipole::Yoke", "Dipole::ShortDipole", "Faser"]))
        self.assertFalse(has_sct_ancestor(["Trigger::Plate", "Trigger::TriggerStationA", "Faser"]))
        self.assertFalse(has_sct_ancestor(["Veto::VetoRadiator", "Faser"]))
        self.assertFalse(has_sct_ancestor(["NotSCT::Volume", "Faser"]))
        self.assertFalse(has_sct_ancestor([]))

    def test_air_material_classifier(self) -> None:
        self.assertTrue(is_air_material("Air"))
        self.assertTrue(is_air_material("G4_AIR"))
        self.assertTrue(is_air_material("std::Air"))
        self.assertFalse(is_air_material("Silicon"))
        self.assertFalse(is_air_material("CFRP"))
        self.assertFalse(is_air_material("Lead"))


class TestStage15SchemasAndValidation(unittest.TestCase):
    def test_sct_60x120_builder_and_validator_pass_and_fail_guards(self) -> None:
        raw = _make_synthetic_raw_sct()
        doc = build_sct_60x120_document(
            raw,
            geometry=DEFAULT_GEOMETRY,
            conditions=DEFAULT_CONDITIONS,
            provenance={"wall_seconds": 12.3},
            created_utc="2026-12-10T00:00:00+00:00",
        )
        for key in REQUIRED_SCT_TOP_KEYS:
            self.assertIn(key, doc)
        self.assertEqual(doc["schema_version"], SCT_SCHEMA_VERSION)
        self.assertEqual(doc["frame"], FRAME_LABEL)
        self.assertEqual(doc["subrays_per_cell"], SUBRAYS_PER_CELL)
        self.assertEqual(doc["station_parity_max_abs_diff_tx0"], 0.0)

        stats = validate_sct_60x120_document(doc)
        self.assertEqual(stats["n_sct_rays_per_station"], 60 * 120 * 9)
        self.assertEqual(stats["n_sct_rays_total"], 4 * 60 * 120 * 9)
        self.assertLess(stats["global_max_tx0"], MAX_ALLOWED_SCT_TX0)
        ix_25, iy_0 = xy_to_sct_cell_index(25.0, 0.0)
        self.assertEqual(len(doc["stations"]["25"]["layers"]["2"]), 120)
        self.assertEqual(len(doc["stations"]["25"]["layers"]["2"][iy_0]), 60)
        self.assertGreater(stats["station_tx0_at_25_0"]["25"], 0.0)

        # Chimera NdFeB yoke guard: t/X0 >= 0.25 MUST raise!
        bad_chimera = copy.deepcopy(doc)
        bad_chimera["stations"]["27"]["layers"]["4"][10][20] = [10.0, 100.0, 55.8, 26.0, 1e-4, 51.0]
        with self.assertRaises(ValueError):
            validate_sct_60x120_document(bad_chimera)

        # Parity failure guard when strict_parity=True vs allowed when strict_parity=False
        raw_drift = _make_synthetic_raw_sct()
        raw_drift["stations"]["2"]["layers"]["2"][5][5] = [1000.0, 5000.0, 20.0, 10.0, 5e-6, 31.5]
        doc_drift = build_sct_60x120_document(raw_drift)
        self.assertGreater(doc_drift["station_parity_max_abs_diff_tx0"], 1e-3)
        with self.assertRaises(ValueError):
            validate_sct_60x120_document(doc_drift, strict_parity=True)
        drift_stats = validate_sct_60x120_document(doc_drift, strict_parity=False)
        self.assertGreater(drift_stats["pairwise_max_abs_diff_tx0"]["2_vs_25"], 1e-3)

        # Transposed grid (60 rows x 120 cols) MUST raise!
        bad_shape = copy.deepcopy(doc)
        bad_shape["stations"]["25"]["layers"]["2"] = bad_shape["stations"]["25"]["layers"]["2"][:60]
        with self.assertRaises(ValueError):
            validate_sct_60x120_document(bad_shape)

    def test_2d_raytrace_builder_and_validator_pass_and_fail_guards(self) -> None:
        raw = _make_synthetic_raw_raytrace()
        doc = build_2d_raytrace_document(
            raw,
            geometry=DEFAULT_GEOMETRY,
            conditions=DEFAULT_CONDITIONS,
            provenance={"wall_seconds": 15.0},
            created_utc="2026-12-10T00:00:00+00:00",
        )
        for key in REQUIRED_RAYTRACE_TOP_KEYS:
            self.assertIn(key, doc)
        self.assertEqual(doc["schema_version"], RAYTRACE_SCHEMA_VERSION)
        self.assertEqual(doc["grid_2d"]["nx"], 121)
        self.assertEqual(doc["grid_2d"]["ny"], 121)
        self.assertEqual(doc["grid_2d"]["pitch_mm"], 2.0)
        self.assertEqual(doc["axis_z_profile_xy_F_mm"], list(AXIS_Z_PROFILE_XY_F_MM))
        self.assertEqual(doc["axis_z_profile_x0_xy_F_mm"], list(AXIS_Z_PROFILE_X0_XY_F_MM))
        self.assertEqual(len(doc["blocks_definition"]), 8)
        self.assertEqual(tuple(doc["blocks_tx0"].keys()), EXPECTED_BLOCK_TX0_KEYS)

        summary = validate_2d_raytrace_document(doc)
        self.assertEqual(summary["n_grid_rays"], 14641)
        self.assertEqual(summary["n_tx0_arrays"], 12)

        # Verify contiguous z-range [-1915.0, +2480.0] with zero gaps/overlaps
        self.assertEqual(doc["blocks_definition"][0]["z_min_mm"], RAYTRACE_Z_RANGE_MM[0])
        self.assertEqual(doc["blocks_definition"][-1]["z_max_mm"], RAYTRACE_Z_RANGE_MM[1])
        for a, b in zip(doc["blocks_definition"], doc["blocks_definition"][1:]):
            self.assertEqual(a["z_max_mm"], b["z_min_mm"])

        # Missing block key raises
        bad_key = copy.deepcopy(doc)
        del bad_key["blocks_tx0"]["B4_Dip1Air"]
        with self.assertRaises(ValueError):
            validate_2d_raytrace_document(bad_key)

        # Wrong array length raises
        bad_len = copy.deepcopy(doc)
        bad_len["blocks_tx0"]["B1_VetoPb"] = bad_len["blocks_tx0"]["B1_VetoPb"][:-1]
        with self.assertRaises(ValueError):
            validate_2d_raytrace_document(bad_len)

        # Negative tx0 raises
        bad_neg = copy.deepcopy(doc)
        bad_neg["blocks_tx0"]["B2_Dip0Trig"][42] = -0.001
        with self.assertRaises(ValueError):
            validate_2d_raytrace_document(bad_neg)

        # Gap in axis_z_profile raises
        bad_gap = copy.deepcopy(doc)
        bad_gap["axis_z_profile"][1]["z0_mm"] += 5.0
        with self.assertRaises(ValueError):
            validate_2d_raytrace_document(bad_gap)

        # Referential integrity: axis_z_profile / axis_z_profile_x0 material missing from catalog raises
        bad_cat_ref = copy.deepcopy(doc)
        del bad_cat_ref["materials_catalog"]["Silicon"]
        with self.assertRaises(ValueError):
            validate_2d_raytrace_document(bad_cat_ref)

        bad_cat_ref_x0 = copy.deepcopy(doc)
        bad_cat_ref_x0["axis_z_profile_x0"][0]["material"] = "UnlistedCFRP"
        with self.assertRaises(ValueError):
            validate_2d_raytrace_document(bad_cat_ref_x0)

    def test_deterministic_gzip_and_output_path_resolution(self) -> None:
        raw = _make_synthetic_raw_raytrace()
        doc = build_2d_raytrace_document(raw, created_utc="2026-12-10T00:00:00+00:00")
        with tempfile.TemporaryDirectory() as tmp:
            p1 = Path(tmp) / "a.json.gz"
            p2 = Path(tmp) / "b.json.gz"
            p_json = Path(tmp) / "a.json"
            atomic_write_json_gz(p1, doc)
            atomic_write_json_gz(p2, doc)
            atomic_write_json(p_json, doc)
            # mtime=0 guarantees byte-identical gzip output
            self.assertEqual(p1.read_bytes(), p2.read_bytes())
            with gzip.open(p1, "rt", encoding="utf-8") as fin:
                reloaded = json.load(fin)
            self.assertEqual(reloaded, doc)
            self.assertEqual(json.loads(p_json.read_text(encoding="utf-8")), doc)

        parser = build_arg_parser()
        args_default = parser.parse_args(["--output-dir", "/tmp/m0a_test"])
        sct_p, rt_p, rt_copy = resolve_output_paths(args_default)
        self.assertEqual(sct_p.name, "g4_fasernu04_sct_60x120.json.gz")
        self.assertEqual(rt_p.name, "g4_fasernu04_2d_raytrace.json.gz")
        self.assertIsNone(rt_copy)

        args_uncomp = parser.parse_args(
            ["--output-dir", "/tmp/m0a_test", "--write-uncompressed-raytrace"]
        )
        _, _, rt_copy2 = resolve_output_paths(args_uncomp)
        self.assertIsNotNone(rt_copy2)
        assert rt_copy2 is not None
        self.assertEqual(rt_copy2.name, "g4_fasernu04_2d_raytrace.json")


class TestStage15EnvWrapperAndOverlayProbe(unittest.TestCase):
    def test_subproc_wrapper_uses_path_python3_and_chains_overlay_after_tier3(self) -> None:
        # Stage 14 P0 #1 guard: NEVER freeze /usr/bin/python3 under LCG PYTHONHOME!
        self.assertEqual(select_subproc_python_executable(True), "python3")
        self.assertEqual(select_subproc_python_executable(False), sys.executable)

        overlay_run = Path("/dev/shm/stage15_overlay/run")
        cmd = build_athena_calypso_shell_command(
            DEFAULT_TIER3_RUN,
            ["python3", "/tmp/probe.py", "--overlay-run", str(overlay_run), "--_subproc-worker"],
            overlay_run=overlay_run,
            athena_version=DEFAULT_ATHENA_VERSION,
            asetup_faser=Path("/tmp/asetup.faser"),
            env_workdir=Path("/tmp/env_wd"),
            run_cwd=Path("/tmp/run_wd"),
        )
        self.assertIn("set --", cmd)
        self.assertIn("unset Calypso_SET_UP", cmd)
        self.assertIn("atlasLocalSetup.sh", cmd)
        self.assertIn(f"Athena,{DEFAULT_ATHENA_VERSION}", cmd)
        tier3_setup = f"source {DEFAULT_TIER3_RUN / 'setup.sh'} || exit 1"
        overlay_unset = "unset WorkDir_DIR WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP"
        overlay_setup = f"source {overlay_run / 'setup.sh'} || exit 1"
        self.assertIn(tier3_setup, cmd)
        self.assertIn(overlay_unset, cmd)
        self.assertIn(overlay_setup, cmd)
        # Strict ordering: Tier-3 setup.sh -> unset WorkDir_DIR WorkDir_SET_UP -> overlay setup.sh -> exec
        idx_tier3 = cmd.index(tier3_setup)
        idx_unset = cmd.index(overlay_unset, idx_tier3)
        idx_overlay = cmd.index(overlay_setup, idx_unset)
        idx_exec = cmd.index("exec python3 /tmp/probe.py", idx_overlay)
        self.assertLess(idx_tier3, idx_unset)
        self.assertLess(idx_unset, idx_overlay)
        self.assertLess(idx_overlay, idx_exec)
        self.assertNotIn("/usr/bin/python3", cmd)

    def test_emit_cxx_cli_writes_audited_source_atomically_and_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_cxx = Path(tmp) / "nested" / "Stage15G4Probe.cxx"
            rc = probe_main(["--emit-cxx", str(out_cxx)])
            self.assertEqual(rc, 0)
            self.assertTrue(out_cxx.is_file())
            self.assertEqual(out_cxx.read_text(encoding="utf-8"), CPP_STAGE15_G4_2D_PROBE)
            # No stray temp files left in parent directory
            self.assertEqual([p.name for p in out_cxx.parent.iterdir()], ["Stage15G4Probe.cxx"])

            # Direct helper also overwrites atomically
            out_cxx2 = emit_g4_probe_cxx(out_cxx)
            self.assertEqual(out_cxx2, out_cxx.resolve())
            self.assertEqual(out_cxx2.read_text(encoding="utf-8"), CPP_STAGE15_G4_2D_PROBE)

    def test_resolve_probe_lib_and_fail_fast_without_overlay_or_probe_lib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            overlay_run = Path(tmp) / "overlay" / "run"
            explicit_lib = Path(tmp) / "custom" / OVERLAY_LIB_NAME
            self.assertEqual(
                resolve_probe_lib_path(overlay_run, None),
                (overlay_run / "lib" / OVERLAY_LIB_NAME).resolve(),
            )
            self.assertEqual(
                resolve_probe_lib_path(overlay_run, explicit_lib),
                explicit_lib.resolve(),
            )
            self.assertEqual(
                resolve_probe_lib_path(None, explicit_lib),
                explicit_lib.resolve(),
            )

        with self.assertRaises(ValueError) as ctx:
            resolve_probe_lib_path(None, None)
        self.assertIn("--overlay-run", str(ctx.exception))
        self.assertIn("--probe-lib", str(ctx.exception))
        self.assertIn("libAtlasGeant4Lib", str(ctx.exception))

        # Live invocation without --overlay-run/--probe-lib MUST fail fast before Athena
        with self.assertRaises(ValueError):
            probe_main([])
        with self.assertRaises(ValueError):
            probe_main(["--use-current-env"])

    def test_verify_probe_lib_mapped_passes_overlay_and_rejects_tier3_or_dual_maps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            overlay_lib = root / "overlay" / "run" / "lib" / OVERLAY_LIB_NAME
            tier3_lib = root / "tier3" / "run" / "lib" / OVERLAY_LIB_NAME
            overlay_lib.parent.mkdir(parents=True)
            tier3_lib.parent.mkdir(parents=True)
            overlay_lib.write_bytes(b"overlay")
            tier3_lib.write_bytes(b"tier3")

            symlink_lib = root / "symlink_libFaserGeant4.so"
            symlink_lib.symlink_to(overlay_lib)

            maps_ok = root / "maps_ok"
            maps_ok.write_text(
                f"7f0000001000-7f0000002000 r-xp 00000000 00:36 101 {overlay_lib}\n"
                "7f0000003000-7f0000004000 rw-p 00000000 00:00 0 [heap]\n",
                encoding="utf-8",
            )
            self.assertEqual(verify_probe_lib_mapped(overlay_lib, maps_path=maps_ok), overlay_lib)
            self.assertEqual(verify_probe_lib_mapped(symlink_lib, maps_path=maps_ok), overlay_lib)

            # Frozen Tier-3 libFaserGeant4.so loaded instead of overlay MUST fail fast
            maps_wrong = root / "maps_wrong"
            maps_wrong.write_text(
                f"7f0000001000-7f0000002000 r-xp 00000000 00:36 202 {tier3_lib}\n",
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError) as ctx_wrong:
                verify_probe_lib_mapped(overlay_lib, maps_path=maps_wrong)
            self.assertIn(str(tier3_lib), str(ctx_wrong.exception))

            # Both overlay and Tier-3 mapped simultaneously (dual singleton) MUST fail fast
            maps_dual = root / "maps_dual"
            maps_dual.write_text(
                f"7f0000001000-7f0000002000 r-xp 00000000 00:36 101 {overlay_lib}\n"
                f"7f0000005000-7f0000006000 r-xp 00000000 00:36 202 {tier3_lib}\n",
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError) as ctx_dual:
                verify_probe_lib_mapped(overlay_lib, maps_path=maps_dual)
            self.assertIn("Multiple distinct", str(ctx_dual.exception))

            # Deleted or missing mapping MUST fail fast
            maps_deleted = root / "maps_deleted"
            maps_deleted.write_text(
                f"7f0000001000-7f0000002000 r-xp 00000000 00:36 101 {overlay_lib} (deleted)\n",
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError):
                verify_probe_lib_mapped(overlay_lib, maps_path=maps_deleted)

    def test_rtld_noload_opens_already_loaded_system_lib_and_rejects_unmapped(self) -> None:
        self.assertEqual(RTLD_LAZY, 1)
        self.assertEqual(RTLD_NOLOAD, 4)
        self.assertEqual(RTLD_NOLOAD_MODE, ctypes.RTLD_LOCAL | 1 | 4)

        # Find an already-loaded libc.so.6 (or libm.so.6) in this live Python process's /proc/self/maps
        maps_lines = Path("/proc/self/maps").read_text(encoding="utf-8", errors="replace").splitlines()
        libc_path: Path | None = None
        for line in maps_lines:
            parts = line.split(None, 5)
            if len(parts) >= 6:
                cand = parts[5].strip()
                if Path(cand).name == "libc.so.6" and not cand.endswith(" (deleted)"):
                    libc_path = Path(cand)
                    break
        self.assertIsNotNone(libc_path, "Expected libc.so.6 to be mapped in /proc/self/maps")
        assert libc_path is not None

        handle = open_loaded_shared_lib(libc_path)
        getpid_fn = handle.getpid
        getpid_fn.argtypes = []
        getpid_fn.restype = ctypes.c_int
        self.assertEqual(getpid_fn(), os.getpid())

        # Opening a non-existent/unmapped library with RTLD_NOLOAD MUST fail
        unmapped = Path("/nonexistent/stage15_not_loaded_lib.so")
        with self.assertRaises(RuntimeError):
            open_loaded_shared_lib(unmapped)
        with self.assertRaises(OSError):
            ctypes.CDLL(str(unmapped), mode=RTLD_NOLOAD_MODE)

    def test_cpp_probe_source_contains_required_headers_visibility_and_contracts(self) -> None:
        for required_header in (
            '#include "G4Material.hh"',
            '#include "G4Element.hh"',
            '#include "G4Navigator.hh"',
            '#include "G4TransportationManager.hh"',
            '#include "G4TouchableHistory.hh"',
            '#include "G4SystemOfUnits.hh"',
        ):
            self.assertIn(required_header, CPP_STAGE15_G4_2D_PROBE)

        for required_snippet in (
            'extern "C" __attribute__((visibility("default"))) int stage15_probe_g4_2d_material_c(',
            'extern "C" __attribute__((visibility("default"))) void stage15_free_string_c(char* ptr)',
            "G4TransportationManager::GetTransportationManager()",
            "GetNavigatorForTracking()",
            "GetWorldVolume()",
            "GetHistoryDepth()",
            '"SCT::"',
            '"std::Air"',
            "std::min(1e-6, rem)",
            "-1.0 / 3.0",
            "el->GetA() / (CLHEP::g / CLHEP::mole)",
            "mat->GetDensity() / (CLHEP::g / CLHEP::cm3)",
            "matCacheSct",
            "matCache2D",
            "rtOut << std::setprecision(15);",
            "stage15_probe_g4_2d_material_c",
            "stage15_free_string_c",
        ):
            self.assertIn(required_snippet, CPP_STAGE15_G4_2D_PROBE)

        for key in EXPECTED_BLOCK_TX0_KEYS:
            self.assertIn(f'"{key}"', CPP_STAGE15_G4_2D_PROBE)


if __name__ == "__main__":
    unittest.main()
