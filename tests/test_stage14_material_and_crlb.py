#!/usr/bin/env python3
"""Unit & contract tests for Stage 14 Module M2 (Native Material Check & CRLB Engine Updates)."""

from __future__ import annotations

import copy
import math
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage13_theory import (  # noqa: E402
    C_B_CODATA,
    SIGMA_PITCH_MM,
    STEREO_ANGLE_RAD,
    Z_IFT_MM,
    Z_PB_CENTER_MM,
    Z_REF_3ST_MM,
    Z_REF_4ST_MM,
    Z_S1_MM,
    Z_S2_MM,
    Z_S3_MM,
    acts_highland_theta0,
    build_paraxial_stereo_system,
    max_rel_diff_cov,
    solve_billoir_5param,
    solve_gbl_5param,
)
from scripts.stage13_dump_geometry_material import (  # noqa: E402
    CPP_STAGE13_DUMP,
    DEFAULT_UNROTATED_MATERIAL_MAP,
    EXPECTED_ALL_NONZERO_SURFACES,
    EXPECTED_APPROACH_SURFACES,
    EXPECTED_PASSIVE_SURFACES,
    EXPECTED_PB_MATERIAL,
    EXPECTED_PB_THICKNESS_MM,
    EXPECTED_PB_Z_F_MM,
    IDENTITY_MATRIX,
    MATERIAL_TEST_GRID_XY_F_MM,
    PB_SURFACE_KEY,
    ROTATED_ROWMAJOR_MATRIX,
    _resolve_material_map_for_check,
    build_arg_parser,
    build_chained_env_shell_command,
    build_material_native_check,
    collect_native_extractor_build_paths,
    compare_reference_station_slabs,
    from_active_frame,
    lookup_json_surface_material,
    parse_layer_overlap_errors,
    resolve_effective_material_source,
    select_subproc_python_executable,
    to_active_frame,
    validate_frame_material_pair,
    validate_material_native_check,
    verify_overlay_geometry_libs_loaded,
    verify_pb_surface_slab,
)

CRLB_ENGINE_CPP = REPO_ROOT / "analysis" / "stage13_crlb_engine.cpp"


def _make_surface_entry(
    vol: int,
    lay: int,
    app: int,
    sens: int,
    z_f_mm: float,
    *,
    rotated: bool,
    nx: int,
    ny: int,
    half_x: float,
    half_y: float,
    material: tuple[float, float, float, float, float] | None,
    thickness_mm: float,
    quadrant_variation: bool = False,
) -> dict:
    """Create a synthetic ACTS JSON surface material entry in rotated or unrotated frame."""
    rot = list(ROTATED_ROWMAJOR_MATRIX if rotated else IDENTITY_MATRIX)
    trans = [z_f_mm, 0.0, 0.0] if rotated else [0.0, 0.0, z_f_mm]
    data = []
    for iy in range(ny):
        row = []
        for ix in range(nx):
            if material is None or thickness_mm <= 0.0:
                row.append({"material": None, "thickness": 0.0})
            else:
                scale = (1.0 + 0.02 * ix + 0.05 * iy) if quadrant_variation else 1.0
                row.append({"material": list(material), "thickness": thickness_mm * scale})
        data.append(row)

    entry: dict = {
        "volume": vol,
        "layer": lay,
        "value": {
            "material": {
                "binUtility": {
                    "binningdata": [
                        {
                            "bins": nx,
                            "min": -half_x,
                            "max": half_x,
                            "option": "open",
                            "type": "equidistant",
                            "value": "binX",
                        },
                        {
                            "bins": ny,
                            "min": -half_y,
                            "max": half_y,
                            "option": "open",
                            "type": "equidistant",
                            "value": "binY",
                        },
                    ],
                    "transform": {
                        "rotation": rot,
                        "translation": trans,
                    },
                },
                "data": data,
            }
        },
    }
    if app > 0:
        entry["approach"] = app
    if sens > 0:
        entry["sensitive"] = sens
    return entry


def _make_stage14_synthetic_map_and_native(
    *,
    rotated: bool,
    include_passive: bool = True,
) -> tuple[dict, list[dict]]:
    """Build matched synthetic Stage 14 ACTS material JSON and simulated native queries."""
    si_mat = (93.6628, 456.6065, 28.086, 14.0, 8.295948e-5)
    veto_mat = (360.468841, 674.244720, 6.8387, 3.6553, 1.62520431e-4)

    approach_specs = [
        (2, 2, -1885.1075),
        (2, 4, -1853.6075),
        (2, 6, -1822.1075),
        (25, 2, 9.3575),
        (25, 4, 40.8575),
        (25, 6, 72.3575),
        (27, 2, 1199.3575),
        (27, 4, 1230.8575),
        (27, 6, 1262.3575),
        (29, 2, 2389.3575),
        (29, 4, 2420.8575),
        (29, 6, 2452.3575),
    ]
    passive_specs = [
        (4, 2, -1790.40, 150.0, 150.0, veto_mat, 21.0, True),
        (7, 2, -1768.90, 150.0, 150.0, veto_mat, 21.0, False),
        (9, 2, EXPECTED_PB_Z_F_MM, 200.0, 175.0, EXPECTED_PB_MATERIAL, EXPECTED_PB_THICKNESS_MM, False),
        (11, 2, -1620.40, 150.0, 150.0, veto_mat, 21.0, False),
        (14, 2, -1598.90, 150.0, 150.0, veto_mat, 21.0, False),
    ]

    entries: list[dict] = []
    queried_entries: list[tuple[tuple[int, int, int, int], float, dict]] = []

    for vol, lay, z_f in approach_specs:
        entry = _make_surface_entry(
            vol,
            lay,
            1,
            0,
            z_f,
            rotated=rotated,
            nx=4,
            ny=4,
            half_x=122.88,
            half_y=126.09,
            material=si_mat,
            thickness_mm=0.8357,
            quadrant_variation=True,
        )
        entries.append(entry)
        queried_entries.append(((vol, lay, 1, 0), z_f, entry))

    # Add two stale zero-material passive placeholders (must be ignored by non-zero filter!)
    entries.append(
        _make_surface_entry(
            3, 1, 0, 1, -1800.0,
            rotated=rotated, nx=2, ny=2, half_x=150.0, half_y=150.0,
            material=None, thickness_mm=0.0,
        )
    )
    entries.append(
        _make_surface_entry(
            5, 2, 0, 1, -1780.15,
            rotated=rotated, nx=2, ny=2, half_x=150.0, half_y=150.0,
            material=None, thickness_mm=0.0,
        )
    )

    if include_passive:
        for vol, lay, z_f, hx, hy, mat, thick, qvar in passive_specs:
            entry = _make_surface_entry(
                vol,
                lay,
                0,
                1,
                z_f,
                rotated=rotated,
                nx=2,
                ny=2,
                half_x=hx,
                half_y=hy,
                material=mat,
                thickness_mm=thick,
                quadrant_variation=qvar,
            )
            entries.append(entry)
            queried_entries.append(((vol, lay, 0, 1), z_f, entry))

    mat_doc = {"Surfaces": {"entries": entries}}

    native_surfaces: list[dict] = []
    for key4, z_f, entry in queried_entries:
        trf = entry["value"]["material"]["binUtility"]["transform"]
        pts = []
        for x_f, y_f in MATERIAL_TEST_GRID_XY_F_MM:
            pos_active = to_active_frame((x_f, y_f, z_f), rotated=rotated)
            dec = lookup_json_surface_material(entry, pos_active)
            pts.append(
                {
                    "x_F_mm": x_f,
                    "y_F_mm": y_f,
                    "z_F_mm": z_f,
                    "pos_active_mm": list(pos_active),
                    "native_local_mm": list(dec["local_mm"]),
                    "native_bin0": dec["bin0"],
                    "native_bin1": dec["bin1"],
                    "native_thickness_mm": dec["thickness_mm"],
                    "native_X0_mm": dec["X0_mm"],
                    "native_L0_mm": dec["L0_mm"],
                    "native_Ar": dec["Ar"],
                    "native_Z": dec["Z"],
                    "native_molar_rho": dec["molar_rho"],
                    "native_t_over_X0": dec["t_over_X0"],
                }
            )
        native_surfaces.append(
            {
                "volume_id": key4[0],
                "layer_id": key4[1],
                "approach_id": key4[2],
                "sensitive_id": key4[3],
                "z_F_mm": z_f,
                "native_surface_transform": {
                    "rotation_rowmajor": list(trf["rotation"]),
                    "translation_mm": list(trf["translation"]),
                },
                "native_bin_utility_transform": {
                    "rotation_rowmajor": list(trf["rotation"]),
                    "translation_mm": list(trf["translation"]),
                },
                "points": pts,
            }
        )

    return mat_doc, native_surfaces


class TestStage14MaterialCheck(unittest.TestCase):
    def test_rotated_vs_unrotated_frame_mapping_and_material_source_dispatch(self) -> None:
        pb_f = (25.0, -30.0, EXPECTED_PB_Z_F_MM)
        self.assertEqual(to_active_frame(pb_f, rotated=True), (EXPECTED_PB_Z_F_MM, -30.0, -25.0))
        self.assertEqual(to_active_frame(pb_f, rotated=False), pb_f)
        self.assertEqual(from_active_frame((EXPECTED_PB_Z_F_MM, -30.0, -25.0), rotated=True), pb_f)
        self.assertEqual(from_active_frame(pb_f, rotated=False), pb_f)

        # Stage 13 default (rotated=True, no new flags)
        self.assertEqual(
            resolve_effective_material_source(True, None, None, False),
            "RotatedInput",
        )
        # Stage 14 rotated & unrotated fixed-4st defaults
        self.assertEqual(
            resolve_effective_material_source(True, None, None, True),
            "RotatedInput",
        )
        self.assertEqual(
            resolve_effective_material_source(False, None, None, True),
            "UnrotatedInput",
        )
        # Unrotated without fixed-4st falls back to frozen CVMFS map
        self.assertEqual(
            resolve_effective_material_source(False, None, None, False),
            str(DEFAULT_UNROTATED_MATERIAL_MAP),
        )
        # Explicit --material-map overrides --material-source
        self.assertTrue(
            resolve_effective_material_source(False, "Input", "/tmp/custom.json", True).endswith(
                "/tmp/custom.json"
            )
        )

        # Frame guard allows UnrotatedInput only when rotated=False
        validate_frame_material_pair(False, "UnrotatedInput")
        with self.assertRaises(ValueError):
            validate_frame_material_pair(True, "UnrotatedInput")
        with self.assertRaises(ValueError):
            validate_frame_material_pair(False, "RotatedInput")

    def test_passive_sen1_ingestion_425_checks_rot_and_unrot_bit_identity(self) -> None:
        self.assertEqual(len(EXPECTED_APPROACH_SURFACES), 12)
        self.assertEqual(len(EXPECTED_PASSIVE_SURFACES), 5)
        self.assertEqual(len(EXPECTED_ALL_NONZERO_SURFACES), 17)

        rot_mat_doc, rot_native = _make_stage14_synthetic_map_and_native(rotated=True)
        unrot_mat_doc, unrot_native = _make_stage14_synthetic_map_and_native(rotated=False)

        rot_report = build_material_native_check(
            rot_native,
            rot_mat_doc,
            geometry="FASERNU-04",
            conditions="OFLCOND-FASER-05",
            calypso_git_sha="stage14test",
            geometry_rotation=True,
            material_map_path="/tmp/fixed_rot.json",
            material_map_frame="rotated_rowmajor",
            include_passive_surfaces=True,
        )
        rot_summary = validate_material_native_check(rot_report, tol=1e-6)
        self.assertEqual(rot_summary["n_surfaces"], 17)
        self.assertEqual(rot_summary["total_checks"], 425)
        self.assertEqual(rot_summary["max_abs_diff_t_over_X0"], 0.0)
        self.assertTrue(rot_summary["pb_slab_passed"])
        self.assertAlmostEqual(rot_summary["pb_z_F_mm"], EXPECTED_PB_Z_F_MM, places=6)

        # Unrotated run referencing the rotated check must prove S1-S3 bit-identity (0.0 diff)
        unrot_report = build_material_native_check(
            unrot_native,
            unrot_mat_doc,
            geometry="FASERNU-04",
            conditions="OFLCOND-FASER-05",
            calypso_git_sha="stage14test",
            geometry_rotation=False,
            material_map_path="/tmp/fixed_unrot.json",
            material_map_frame="unrotated",
            include_passive_surfaces=True,
            reference_check_doc=rot_report,
        )
        unrot_summary = validate_material_native_check(unrot_report, tol=1e-6)
        self.assertEqual(unrot_summary["n_surfaces"], 17)
        self.assertEqual(unrot_summary["total_checks"], 425)
        self.assertEqual(unrot_summary["max_abs_diff_t_over_X0"], 0.0)
        self.assertTrue(unrot_summary["reference_s1_s3_bit_identical"])
        self.assertEqual(unrot_report["reference_s1_s3_comparison"]["n_points_checked"], 225)
        self.assertEqual(unrot_report["reference_s1_s3_comparison"]["max_abs_diff_t_over_X0"], 0.0)

        # Verify rotated and unrotated passive vol=4 (with distinct quadrant thicknesses) match identically
        # and confirm all 4 2x2 quadrants {(0,0),(1,0),(0,1),(1,1)} are exercised!
        rot_v4 = next(s for s in rot_report["surfaces"] if s["volume_id"] == 4)
        unrot_v4 = next(s for s in unrot_report["surfaces"] if s["volume_id"] == 4)
        v4_bins_seen = set()
        for p_r, p_u in zip(rot_v4["points"], unrot_v4["points"]):
            bin_pair = (p_r["native_bin0"], p_r["native_bin1"])
            v4_bins_seen.add(bin_pair)
            self.assertEqual(bin_pair, (p_u["native_bin0"], p_u["native_bin1"]))
            self.assertEqual(p_r["native_t_over_X0"], p_u["native_t_over_X0"])
        self.assertEqual(v4_bins_seen, {(0, 0), (1, 0), (0, 1), (1, 1)})

        # Negative test: 1e-7 drift on vol=25 must fail reference bit-identity check
        bad_unrot_native = copy.deepcopy(unrot_native)
        s25 = next(s for s in bad_unrot_native if s["volume_id"] == 25 and s["layer_id"] == 2)
        s25["points"][0]["native_t_over_X0"] += 1.0e-7
        bad_report = build_material_native_check(
            bad_unrot_native,
            unrot_mat_doc,
            geometry="FASERNU-04",
            conditions="OFLCOND-FASER-05",
            calypso_git_sha="stage14test",
            geometry_rotation=False,
            material_map_path="/tmp/fixed_unrot.json",
            material_map_frame="unrotated",
            include_passive_surfaces=True,
            reference_check_doc=rot_report,
        )
        self.assertFalse(bad_report["reference_s1_s3_comparison"]["passed"])
        self.assertFalse(bad_report["all_surfaces_passed"])
        with self.assertRaises(ValueError):
            validate_material_native_check(bad_report, tol=1e-6)

    def test_pb_slab_validation_positive_and_negative_gates(self) -> None:
        rot_mat_doc, rot_native = _make_stage14_synthetic_map_and_native(rotated=True)
        report = build_material_native_check(
            rot_native,
            rot_mat_doc,
            geometry="FASERNU-04",
            conditions="OFLCOND-FASER-05",
            calypso_git_sha="stage14test",
            geometry_rotation=True,
            material_map_path="/tmp/fixed_rot.json",
            material_map_frame="rotated_rowmajor",
            include_passive_surfaces=True,
        )
        pb_res = verify_pb_surface_slab(report["surfaces"])
        self.assertTrue(pb_res["passed"])
        self.assertEqual(pb_res["surface_key"], list(PB_SURFACE_KEY))
        self.assertAlmostEqual(pb_res["observed_t_over_X0"], 100.0 / 5.611801, places=4)

        # Negative 1: Missing Pb surface
        no_pb = [s for s in report["surfaces"] if s["volume_id"] != 9]
        self.assertFalse(verify_pb_surface_slab(no_pb)["passed"])

        # Negative 2: Wrong z_F (legacy IFT P2 position -1822.1075 instead of -1694.65)
        bad_z = copy.deepcopy(report["surfaces"])
        for s in bad_z:
            if s["volume_id"] == 9:
                s["z_F_mm"] = -1822.1075
        self.assertFalse(verify_pb_surface_slab(bad_z)["passed"])

        # Negative 3: Wrong molarRho unit (e.g. mass density or 10x error)
        bad_rho = copy.deepcopy(report)
        for s in bad_rho["surfaces"]:
            if s["volume_id"] == 9:
                s["points"][0]["native_molar_rho"] = 1.135e-2
        self.assertFalse(verify_pb_surface_slab(bad_rho["surfaces"])["passed"])
        with self.assertRaises(ValueError):
            validate_material_native_check(bad_rho, tol=1e-6)

        # Negative 4: Wrong Z (Si=14 instead of Pb=82)
        bad_z_num = copy.deepcopy(report["surfaces"])
        for s in bad_z_num:
            if s["volume_id"] == 9:
                s["points"][3]["native_Z"] = 14.0
        self.assertFalse(verify_pb_surface_slab(bad_z_num)["passed"])

        # Negative 5: NaN values must never slip past > comparisons
        for field in ("native_thickness_mm", "native_X0_mm", "native_t_over_X0", "native_molar_rho"):
            bad_nan = copy.deepcopy(report["surfaces"])
            for s in bad_nan:
                if s["volume_id"] == 9:
                    s["points"][1][field] = float("nan")
            self.assertFalse(verify_pb_surface_slab(bad_nan)["passed"], f"NaN slipped for {field}")

        # Negative 6: validate_material_native_check must reject overlap_check.zero_overlaps=False
        bad_ovl = copy.deepcopy(report)
        bad_ovl["overlap_check"] = {
            "overlap_count": 5,
            "zero_overlaps": False,
            "matched_lines": ["Acts::LayerA ERROR Layers are overlapping at: -1694.65"],
        }
        with self.assertRaises(ValueError):
            validate_material_native_check(bad_ovl, tol=1e-6)
        good_ovl = copy.deepcopy(report)
        good_ovl["overlap_check"] = {"overlap_count": 0, "zero_overlaps": True, "matched_lines": []}
        validate_material_native_check(good_ovl, tol=1e-6)

    def test_overlap_log_parser_detects_live_acts_format_and_clean_logs(self) -> None:
        live_stage13_log = "\n".join(
            [
                "FaserActsTrackingGeometrySvc INFO FaserActsTrackingGeometrySvc is initializing",
                "13:05:12    Acts::LayerA   ERROR     Layers are overlapping at: -1800.4. This should never happen.",
                "13:05:12    Acts::LayerA   ERROR     Layers are overlapping at: -1778.9. This should never happen.",
                "13:05:12    Acts::LayerA   ERROR     Layers are overlapping at: -1744.65. This should never happen.",
                "13:05:12    Acts::LayerA   ERROR     Layers are overlapping at: -1630.4. This should never happen.",
                "13:05:12    Acts::LayerA   ERROR     Layers are overlapping at: -1608.9. This should never happen.",
                "FaserActsTrackingGeometrySvc INFO Acts TrackingGeometry construction completed",
            ]
        )
        res_bad = parse_layer_overlap_errors(live_stage13_log)
        self.assertEqual(res_bad["overlap_count"], 5)
        self.assertFalse(res_bad["zero_overlaps"])
        self.assertEqual(len(res_bad["matched_lines"]), 5)

        full_name_log = "Acts::LayerArrayCreator ERROR geometry overlap detected at -1694.65"
        res_full = parse_layer_overlap_errors(full_name_log)
        self.assertEqual(res_full["overlap_count"], 1)
        self.assertFalse(res_full["zero_overlaps"])

        clean_log = "\n".join(
            [
                "FaserActsTrackingGeometrySvc INFO Acts version is: v32.0.2",
                "FaserActsTrackingGeometrySvc INFO Acts GeometryRotation is: true",
                "FaserActsTrackingGeometrySvc INFO Acts TrackingGeometry construction completed",
                "[stage13_m1] OK: {}",
            ]
        )
        res_clean = parse_layer_overlap_errors(clean_log)
        self.assertEqual(res_clean["overlap_count"], 0)
        self.assertTrue(res_clean["zero_overlaps"])
        self.assertEqual(res_clean["matched_lines"], [])

    def test_chained_env_shell_command_overlay_paths_and_cli_compat(self) -> None:
        # P0 fix: use PATH-resolved 'python3' when sourcing setup.sh (avoids LCG PYTHONHOME crash),
        # and keep sys.executable when no setup.sh is sourced.
        self.assertEqual(select_subproc_python_executable(Path("/base/run"), None), "python3")
        self.assertEqual(select_subproc_python_executable(None, Path("/overlay/run")), "python3")
        self.assertEqual(
            select_subproc_python_executable(Path("/base/run"), Path("/overlay/run")),
            "python3",
        )
        self.assertEqual(select_subproc_python_executable(None, None), sys.executable)

        cmd = build_chained_env_shell_command(
            Path("/base/run"),
            Path("/overlay/run"),
            ["python3", "scripts/stage13_dump_geometry_material.py", "--_subproc-worker"],
        )
        self.assertIn("unset Calypso_SET_UP", cmd)
        self.assertIn("unset WorkDir_SET_UP", cmd)
        self.assertIn("unset Calypso_DIR WorkDir_DIR", cmd)
        self.assertIn("set --", cmd)
        self.assertLess(cmd.index("/base/run/setup.sh"), cmd.index("/overlay/run/setup.sh"))
        self.assertIn("exec python3", cmd)

        # Overlay library verification: checks BOTH libFaserActsGeometryLib.so & libFaserActsGeometry.so
        # and rejects prefix collisions like /run_old vs /run!
        with tempfile.TemporaryDirectory(prefix="stage14_ovl_lib_check_") as tmp_str:
            tmp = Path(tmp_str)
            ovl = tmp / "run"
            ovl_old = tmp / "run_old"
            for d in (ovl / "lib", ovl_old / "lib"):
                d.mkdir(parents=True, exist_ok=True)
            for name in ("libFaserActsGeometryLib.so", "libFaserActsGeometry.so"):
                (ovl / "lib" / name).write_bytes(b"")
                (ovl_old / "lib" / name).write_bytes(b"")

            verify_overlay_geometry_libs_loaded(
                ovl,
                [str(ovl / "lib" / "libFaserActsGeometryLib.so"), str(ovl / "lib" / "libFaserActsGeometry.so")],
            )
            # /run_old must NOT match /run
            with self.assertRaises(RuntimeError):
                verify_overlay_geometry_libs_loaded(
                    ovl,
                    [
                        str(ovl_old / "lib" / "libFaserActsGeometryLib.so"),
                        str(ovl_old / "lib" / "libFaserActsGeometry.so"),
                    ],
                )
            # Missing libFaserActsGeometry.so from overlay must fail even if libFaserActsGeometryLib.so matches
            with self.assertRaises(RuntimeError):
                verify_overlay_geometry_libs_loaded(
                    ovl,
                    [
                        str(ovl / "lib" / "libFaserActsGeometryLib.so"),
                        str(ovl_old / "lib" / "libFaserActsGeometry.so"),
                    ],
                )

    def test_resolve_material_map_for_check_unrotated_input_ab_parity(self) -> None:
        with tempfile.TemporaryDirectory(prefix="stage14_unrot_resolve_") as tmp_str:
            tmp = Path(tmp_str)
            legacy_unrot = tmp / "material-maps-alma9.json"
            fixed_unrot = tmp / "material-maps-alma9-4st-fixed.json"
            legacy_unrot.write_text("{}", encoding="utf-8")
            fixed_unrot.write_text("{}", encoding="utf-8")

            fake_pkg = types.ModuleType("FaserActsGeometry")
            fake_rmm = types.ModuleType("FaserActsGeometry.RotatedMaterialMap")
            fake_rmm.DEFAULT_CVMFS_ROTATED_MATERIAL_MAP = str(tmp / "nonexistent_rot.json")
            fake_rmm.DEFAULT_CVMFS_UNROTATED_MATERIAL_MAP = str(legacy_unrot)
            fake_rmm.fixed4StMaterialMapPath = (
                lambda geometry_rotation, material_source="", require_exists=False: str(fixed_unrot)
            )
            fake_rmm.rotatedMaterialMapPath = lambda src, require_exists=False: str(src)
            fake_rmm.verifyMaterialMapFrame = (
                lambda path, geometry_rotation: "rotated_rowmajor" if geometry_rotation else "unrotated"
            )
            fake_pkg.RotatedMaterialMap = fake_rmm

            with mock.patch.dict(
                sys.modules,
                {
                    "FaserActsGeometry": fake_pkg,
                    "FaserActsGeometry.RotatedMaterialMap": fake_rmm,
                },
            ), mock.patch.dict(os.environ, {"FASER_ACTS_UNROTATED_MATERIAL_MAP": ""}, clear=False):
                # use_fixed_4st=False must resolve legacy unrotated CVMFS map (matching ActsGeometryConfig)
                res_leg, src_leg, frm_leg = _resolve_material_map_for_check(
                    False, "UnrotatedInput", use_fixed_4st=False
                )
                self.assertEqual(res_leg, str(legacy_unrot.resolve()))
                self.assertEqual(src_leg, str(legacy_unrot.resolve()))
                self.assertEqual(frm_leg, "unrotated")

                # use_fixed_4st=True must dispatch to fixed4StMaterialMapPath
                res_fix, _, frm_fix = _resolve_material_map_for_check(
                    False, "UnrotatedInput", use_fixed_4st=True
                )
                self.assertEqual(res_fix, str(fixed_unrot))
                self.assertEqual(frm_fix, "unrotated")

    def test_overlay_build_paths_and_cli_compat(self) -> None:

        # Overlay WorkDir_DIR takes priority ahead of Calypso_DIR in native extractor paths
        with tempfile.TemporaryDirectory(prefix="stage14_overlay_paths_") as tmp_str:
            tmp = Path(tmp_str)
            ovl = tmp / "overlay"
            cal = tmp / "calypso"
            for d in (ovl / "include", ovl / "lib", cal / "include", cal / "lib"):
                d.mkdir(parents=True, exist_ok=True)
            env = {
                "WorkDir_DIR": str(ovl),
                "Calypso_DIR": str(cal),
                "CMAKE_PREFIX_PATH": f"{ovl}:{cal}",
                "PATH": "",
            }
            primary_incs, _, lib_dirs = collect_native_extractor_build_paths(env)
            self.assertEqual(primary_incs[:2], [str(ovl / "include"), str(cal / "include")])
            self.assertEqual(lib_dirs[:2], [str(ovl / "lib"), str(cal / "lib")])

        # CLI defaults preserve 100% Stage 13 backward compatibility
        parser = build_arg_parser()
        default_args = parser.parse_args([])
        self.assertTrue(default_args.geometry_rotation)
        self.assertFalse(default_args.use_fixed_4st_material_map)
        self.assertFalse(default_args.include_passive_surfaces)
        self.assertFalse(default_args.assert_zero_overlaps)
        self.assertIsNone(default_args.calypso_run)
        self.assertIsNone(default_args.calypso_overlay)
        self.assertIsNone(default_args.material_map)
        self.assertIsNone(default_args.reference_check_json)

        # Stage 14 flags parse cleanly
        s14_args = parser.parse_args(
            [
                "--calypso-overlay", "/tmp/overlay/run",
                "--no-geometry-rotation",
                "--use-fixed-4st-material-map",
                "--include-passive-surfaces",
                "--assert-zero-overlaps",
                "--reference-check-json", "/tmp/ref.json",
            ]
        )
        self.assertFalse(s14_args.geometry_rotation)
        self.assertTrue(s14_args.use_fixed_4st_material_map)
        self.assertTrue(s14_args.include_passive_surfaces)
        self.assertTrue(s14_args.assert_zero_overlaps)
        self.assertEqual(s14_args.calypso_overlay, Path("/tmp/overlay/run"))
        self.assertEqual(s14_args.reference_check_json, Path("/tmp/ref.json"))

        # C++ native extractor includes passive surface traversal and full Pb slab fields
        for token in (
            "SurfaceArray.hpp",
            "hasNonZeroMaterial",
            "include_passive_surfaces",
            "associatedDetectorElement() != nullptr",
            "native_L0_mm",
            "native_Ar",
            "native_Z",
            "native_molar_rho",
        ):
            self.assertIn(token, CPP_STAGE13_DUMP)


class TestStage14CRLBPassivePhysicsAndContracts(unittest.TestCase):
    def test_crlb_cpp_source_passive_sen1_and_clean_warnings_contracts(self) -> None:
        src = CRLB_ENGINE_CPP.read_text(encoding="utf-8")
        for token in (
            "bool isPassive{false};",
            "int sensitive{0};",
            "const bool isPassiveCandidate = (app == 0 && bnd == 0 && sens >= 1);",
            "if (isPassiveCandidate && !(maxTx0 > 0.0)) continue;",
            "if (s.isPassive && s.z_F_mm > -1805.0 && s.z_F_mm < -1580.0) continue;",
            "if (s.volume == 2 && s.layer == 6 && s.approach == 1 && s.maxTOverX0 > 1.0) continue;",
            "const double zMinScat = std::max(zRef - 1e-6, zMinMeas + 1e-9);",
            "passive_sen1_ingestion_and_3st_isolation",
            "bool hasIdentifiableStereoTopology(const std::vector<WaferInfo>& wafers)",
            "const bool hasStoredWafers =",
            "if (!hasIdentifiableStereoTopology(job.wafers)) continue;",
            "if (firstHitZ - job.z_ref > 100.0) {",
            "return (maxGblDiff < 1e-9) ? 0 : 2;",
            "stereo_topology_identifiability",
        ):
            self.assertIn(token, src)

        # Clean -Wall -Wextra -Werror hygiene: never end a // comment line with trailing backslash
        for lineno, line in enumerate(src.splitlines(), start=1):
            stripped = line.rstrip()
            if "//" in stripped and stripped.endswith("\\"):
                self.fail(f"Trailing backslash on comment line {lineno} in {CRLB_ENGINE_CPP}")

    def test_passive_veto_pb_scatterers_3st_bit_identical_and_4st_g4_closure(self) -> None:
        def faser_tophat_bx(z_mm: float) -> float:
            if (-1565.30 <= z_mm <= -65.30) or (137.40 <= z_mm <= 1137.40) or (1337.40 <= z_mm <= 2337.40):
                return -0.568
            return 0.0

        def nominal_wafers(four_st: bool) -> tuple[np.ndarray, np.ndarray]:
            centers = [Z_IFT_MM, Z_S1_MM, Z_S2_MM, Z_S3_MM] if four_st else [Z_S1_MM, Z_S2_MM, Z_S3_MM]
            zs, alphas = [], []
            for zc in centers:
                for loff in (-31.5, 0.0, 31.5):
                    for side, soff in enumerate((-2.25, 2.25)):
                        zs.append(zc + loff + soff)
                        alphas.append(+STEREO_ANGLE_RAD if side == 0 else -STEREO_ANGLE_RAD)
            return np.asarray(zs, dtype=np.float64), np.asarray(alphas, dtype=np.float64)

        s1_s3_z = [9.3575, 40.8575, 72.3575, 1199.3575, 1230.8575, 1262.3575, 2389.3575, 2420.8575, 2452.3575]
        s1_s3_x0 = [0.028, 0.009, 0.009, 0.008, 0.009, 0.009, 0.008, 0.009, 0.009]
        ift_z = [-1885.1075, -1853.6075, -1822.1075]
        ift_clean_x0 = [0.008, 0.009, 0.008]
        passive_veto_pb_z = [-1790.40, -1768.90, EXPECTED_PB_Z_F_MM, -1620.40, -1598.90]
        passive_veto_pb_x0 = [0.058257, 0.058257, 100.0 / 5.611801, 0.058257, 0.058257]

        # 1. 3-station tracks MUST be 100% bit-identical with vs without upstream passive Veto/Pb
        z3, a3 = nominal_wafers(False)
        sig3 = np.full(len(z3), SIGMA_PITCH_MM)
        for p in (15.0, 100.0, 2000.0):
            H_a, J_a, th_a = build_paraxial_stereo_system(
                z3, a3, z_ref_mm=Z_REF_3ST_MM, bx_fn=faser_tophat_bx,
                z_scat_mm=s1_s3_z,
                theta0_rad=[acts_highland_theta0(x, p) for x in s1_s3_x0],
            )
            H_b, J_b, th_b = build_paraxial_stereo_system(
                z3, a3, z_ref_mm=Z_REF_3ST_MM, bx_fn=faser_tophat_bx,
                z_scat_mm=ift_z + passive_veto_pb_z + s1_s3_z,
                theta0_rad=[acts_highland_theta0(x, p) for x in (ift_clean_x0 + passive_veto_pb_x0 + s1_s3_x0)],
            )
            self.assertEqual(len(th_a), len(th_b))
            cov_a = solve_billoir_5param(H_a, sig3, J_a, th_a)
            cov_b = solve_billoir_5param(H_b, sig3, J_b, th_b)
            self.assertEqual(max_rel_diff_cov(cov_a, cov_b), 0.0)

        # 2. 4-station with fixed passive Pb at -1694.65 mm matches 10-slice G4 Pb to < 2% across 10-5000 GeV!
        z4, a4 = nominal_wafers(True)
        sig4 = np.full(len(z4), SIGMA_PITCH_MM)
        pb_slices_z = list(np.linspace(Z_PB_CENTER_MM - 45.0, Z_PB_CENTER_MM + 45.0, 10))
        veto_only_z = [-1790.40, -1768.90, -1620.40, -1598.90]
        veto_only_x0 = [0.058257, 0.058257, 0.058257, 0.058257]

        for p in (10.0, 25.0, 100.0, 300.0, 1000.0, 5000.0):
            H_fix, J_fix, th_fix = build_paraxial_stereo_system(
                z4, a4, z_ref_mm=Z_REF_4ST_MM, bx_fn=faser_tophat_bx,
                z_scat_mm=ift_z + passive_veto_pb_z + s1_s3_z,
                theta0_rad=[acts_highland_theta0(x, p) for x in (ift_clean_x0 + passive_veto_pb_x0 + s1_s3_x0)],
            )
            cov_fix_b = solve_billoir_5param(H_fix, sig4, J_fix, th_fix)
            cov_fix_g = solve_gbl_5param(H_fix, sig4, J_fix, th_fix)
            self.assertLess(max_rel_diff_cov(cov_fix_b, cov_fix_g), 1.0e-10)

            th_pb_tot = acts_highland_theta0(100.0 / 5.611801, p)
            g4_z = ift_z + veto_only_z + pb_slices_z + s1_s3_z
            g4_th = (
                [acts_highland_theta0(x, p) for x in (ift_clean_x0 + veto_only_x0)]
                + [th_pb_tot / math.sqrt(10.0)] * 10
                + [acts_highland_theta0(x, p) for x in s1_s3_x0]
            )
            H_g4, J_g4, th_g4 = build_paraxial_stereo_system(
                z4, a4, z_ref_mm=Z_REF_4ST_MM, bx_fn=faser_tophat_bx,
                z_scat_mm=g4_z, theta0_rad=g4_th,
            )
            cov_g4 = solve_billoir_5param(H_g4, sig4, J_g4, th_g4)
            H_leg, J_leg, th_leg = build_paraxial_stereo_system(
                z4, a4, z_ref_mm=Z_REF_4ST_MM, bx_fn=faser_tophat_bx,
                z_scat_mm=ift_z + s1_s3_z,
                theta0_rad=[acts_highland_theta0(x, p) for x in ([0.008, 0.009, 17.985] + s1_s3_x0)],
            )
            cov_leg = solve_billoir_5param(H_leg, sig4, J_leg, th_leg)

            s_fix = math.sqrt(cov_fix_b[4, 4])
            s_g4 = math.sqrt(cov_g4[4, 4])
            s_leg = math.sqrt(cov_leg[4, 4])
            rel_fix = abs(s_fix - s_g4) / s_g4
            rel_leg = abs(s_leg - s_g4) / s_g4
            # Thin-plane Pb at -1694.65 mm matches 100 mm 10-slice G4 to < 4% at 10-25 GeV
            # (residual is physical t^2/12 lateral spread across 100 mm Pb) and < 2% for p >= 100 GeV,
            # closing the legacy 22-29% under-scattering gap at 100-300 GeV.
            tol_p = 0.04 if p < 100.0 else 0.02
            self.assertLess(rel_fix, tol_p, f"4ST fixed ACTS vs G4 mismatch {rel_fix:.4f} at p={p} GeV")
            self.assertLess(rel_fix, rel_leg, f"Fixed Pb must beat legacy compressed Pb at p={p} GeV")

    def test_degenerate_stereo_and_single_station_stubs_are_rank_deficient(self) -> None:
        """Verify mathematical rank deficiency of rejected stub topologies vs full-rank valid 5-hit track."""
        def faser_tophat_bx(z_mm: float) -> float:
            if (-1565.30 <= z_mm <= -65.30) or (137.40 <= z_mm <= 1137.40) or (1337.40 <= z_mm <= 2337.40):
                return -0.568
            return 0.0

        def cond_h_norm(zs_list: list[float], alphas_list: list[float]) -> float:
            zs = np.asarray(zs_list, dtype=np.float64)
            alphas = np.asarray(alphas_list, dtype=np.float64)
            H, _, _ = build_paraxial_stereo_system(
                zs, alphas, z_ref_mm=float(zs[0]) - 1.0, bx_fn=faser_tophat_bx,
                z_scat_mm=[], theta0_rad=[],
            )
            cn = np.linalg.norm(H, axis=0)
            if np.any(cn == 0.0):
                return float("inf")
            sv = np.linalg.svd(H / cn, compute_uv=False)
            return float(sv[0] / sv[-1]) if sv[-1] > 0.0 else float("inf")

        # 1. Shard 75 entry 1280: 4x(+20 mrad) + 1x(-20 mrad) across S1+S2 -> exact rank 4
        self.assertGreater(
            cond_h_norm([18.33, 49.83, 80.445, 1239.83, 1271.33], [+0.02, +0.02, -0.02, +0.02, +0.02]),
            1.0e15,
        )
        # 2. Single-station 6-hit IFT stub (zSpan = 63.9 mm, zero magnetic field) -> singular
        self.assertTrue(
            math.isinf(
                cond_h_norm(
                    [-1894.08, -1893.20, -1862.58, -1861.70, -1831.08, -1830.20],
                    [+0.02, -0.02, +0.02, -0.02, +0.02, -0.02],
                )
            )
        )
        # 3. Split-stereo 2-station stub: 3x(+) in S1 + 3x(-) in S2 -> affine rank 4
        self.assertGreater(
            cond_h_norm([18.33, 49.83, 81.33, 1207.45, 1238.95, 1270.45], [+0.02, +0.02, +0.02, -0.02, -0.02, -0.02]),
            1.0e15,
        )
        # 4. Degenerate 5-hit 2-station stub: (1+, 3-) in S1 + (1+, 0-) in S2 -> affine rank 4
        self.assertGreater(
            cond_h_norm([17.45, 48.95, 49.83, 80.45, 1271.33], [-0.02, -0.02, +0.02, -0.02, +0.02]),
            1.0e15,
        )
        # 5. Valid 5-hit 2-station track: (2+, 2-) in IFT + (1+) in S1 -> full rank 5 & Billoir==GBL < 1e-10
        zs_ok = np.asarray([-1886.13, -1885.25, -1854.63, -1853.75, 45.86], dtype=np.float64)
        al_ok = np.asarray([-0.02, +0.02, -0.02, +0.02, +0.02], dtype=np.float64)
        self.assertLess(cond_h_norm(zs_ok.tolist(), al_ok.tolist()), 1.0e3)
        H_ok, J_ok, th_ok = build_paraxial_stereo_system(
            zs_ok, al_ok, z_ref_mm=float(zs_ok[0]) - 1.0, bx_fn=faser_tophat_bx,
            z_scat_mm=[-1694.65], theta0_rad=[acts_highland_theta0(100.0 / 5.611801, 300.0)],
        )
        sig_ok = np.full(len(zs_ok), SIGMA_PITCH_MM)
        cov_b = solve_billoir_5param(H_ok, sig_ok, J_ok, th_ok)
        cov_g = solve_gbl_5param(H_ok, sig_ok, J_ok, th_ok)
        self.assertLess(max_rel_diff_cov(cov_b, cov_g), 1.0e-10)


if __name__ == "__main__":
    unittest.main()
