#!/usr/bin/env python3
"""Unit and closure tests for Stage 13 Module M1 (FASER geometry & native ACTS material)."""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.stage13_dump_geometry_material import (  # noqa: E402
    CPP_STAGE13_DUMP,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_ROTATED_MATERIAL_MAP,
    EXPECTED_APPROACH_SURFACES,
    EXPECTED_STATION_CENTERS_Z_F_MM,
    MATERIAL_TEST_GRID_XY_F_MM,
    NATIVE_EXTRACTOR_LINK_LIBS,
    NOMINAL_STEREO_RAD,
    REQUIRED_WAFER_KEYS,
    ROTATED_ROWMAJOR_MATRIX,
    SCHEMA_VERSION,
    acts_to_faser,
    build_material_native_check,
    collect_native_extractor_build_paths,
    compute_station_centers_z_f,
    compute_stereo_angle_rad,
    compute_wafer_xy_bounds_f,
    faser_to_acts,
    from_active_frame,
    invoke_native_extractor,
    load_acts_material_json,
    lookup_json_surface_material,
    search_equidistant_bin_acts_f32,
    to_active_frame,
    validate_frame_material_pair,
    validate_material_native_check,
    validate_wafer_geometry,
)


def _make_valid_synthetic_wafer_doc() -> dict:
    """Construct a complete, physically consistent 192-wafer + 12-material-layer fixture."""
    station_vol = {0: 2, 1: 25, 2: 27, 3: 29}
    layer_id_map = {0: 2, 1: 4, 2: 6}
    layer_dz = {0: -31.5, 1: 0.0, 2: 31.5}
    row_y = {0: -91.5, 1: -30.5, 2: 30.5, 3: 91.5}
    mod_x = {-1: -63.0, 1: 63.0}
    width_mm = 61.44
    length_mm = 126.09
    thickness_mm = 0.285

    wafers = []
    for st in range(4):
        z_st = EXPECTED_STATION_CENTERS_Z_F_MM[st]
        for lay in range(3):
            sens_idx = 0
            for row in range(4):
                for mod in (-1, 1):
                    for side in (0, 1):
                        sens_idx += 1
                        alpha = NOMINAL_STEREO_RAD if side == 0 else -NOMINAL_STEREO_RAD
                        # phiAxis_F ~ (sin(alpha), cos(alpha), 0), etaAxis_F ~ (cos(alpha), -sin(alpha), 0)
                        # normal_F = phiAxis_F x etaAxis_F = (0, 0, -1) (right-handed)
                        phi_axis = [math.sin(alpha), math.cos(alpha), 0.0]
                        eta_axis = [math.cos(alpha), -math.sin(alpha), 0.0]
                        normal = [0.0, 0.0, -1.0]
                        z_side = z_st + layer_dz[lay] + (-1.0 if side == 0 else 1.0)
                        center = [mod_x[mod], row_y[row], z_side]
                        xb, yb = compute_wafer_xy_bounds_f(
                            center, phi_axis, eta_axis, width_mm, length_mm
                        )
                        wafers.append(
                            {
                                "wafer_id": (st << 16) | (lay << 8) | sens_idx,
                                "station": st,
                                "layer": lay,
                                "row": row,
                                "module": mod,
                                "side": side,
                                "volume_id": station_vol[st],
                                "layer_id": layer_id_map[lay],
                                "sensitive_id": sens_idx,
                                "center_F_mm": center,
                                "phiAxis_F": phi_axis,
                                "etaAxis_F": eta_axis,
                                "normal_F": normal,
                                "stereo_angle_rad": compute_stereo_angle_rad(phi_axis),
                                "width_mm": width_mm,
                                "length_mm": length_mm,
                                "thickness_mm": thickness_mm,
                                "hitPhiDirection": 1.0 if side == 0 else -1.0,
                                "hitEtaDirection": 1.0,
                                "hitDepthDirection": -1.0 if side == 0 else 1.0,
                                "x_bounds_F_mm": xb,
                                "y_bounds_F_mm": yb,
                            }
                        )

    material_layers = []
    for st in range(4):
        z_st = EXPECTED_STATION_CENTERS_Z_F_MM[st]
        offset = 6.5425 if st == 0 else -6.5425
        for lay in range(3):
            z_app = z_st + layer_dz[lay] + offset
            material_layers.append(
                {
                    "volume_id": station_vol[st],
                    "layer_id": layer_id_map[lay],
                    "approach_id": 1,
                    "z_F_mm": z_app,
                    "transform_rotation": list(ROTATED_ROWMAJOR_MATRIX),
                    "transform_translation": [z_app, 0.0, 0.0],
                }
            )
    material_layers.sort(key=lambda m: m["z_F_mm"])

    return {
        "schema_version": SCHEMA_VERSION,
        "geometry": "FASERNU-04",
        "conditions": "OFLCOND-FASER-05",
        "calypso_git_sha": "17d5d485789c67ff384141cfd1882231fce3e28f",
        "frame": "physical_faser_F_mm",
        "n_wafers": len(wafers),
        "wafers": wafers,
        "material_layers": material_layers,
    }


class TestStage13GeometryMaterialUnit(unittest.TestCase):
    def test_frame_transforms_roundtrip_and_signs(self) -> None:
        v_f = (12.5, -43.25, 1237.4)
        v_a = faser_to_acts(v_f)
        self.assertEqual(v_a, (1237.4, -43.25, -12.5))
        self.assertEqual(acts_to_faser(v_a), v_f)
        self.assertEqual(to_active_frame(v_f, True), v_a)
        self.assertEqual(from_active_frame(v_a, True), v_f)
        self.assertEqual(to_active_frame(v_f, False), v_f)
        self.assertEqual(from_active_frame(v_f, False), v_f)

    def test_frame_material_guard_rejects_half_rotated(self) -> None:
        validate_frame_material_pair(True, "RotatedInput")
        validate_frame_material_pair(False, "Input")
        validate_frame_material_pair(False, "/some/unrotated/material.json")
        with self.assertRaises(ValueError):
            validate_frame_material_pair(True, "Input")
        with self.assertRaises(ValueError):
            validate_frame_material_pair(False, "RotatedInput")
        with self.assertRaises(ValueError):
            validate_frame_material_pair(True, "")

    def test_material_grid_has_25_interior_points_within_100mm(self) -> None:
        self.assertEqual(len(MATERIAL_TEST_GRID_XY_F_MM), 25)
        self.assertEqual(len(set(MATERIAL_TEST_GRID_XY_F_MM)), 25)
        bin_w_x = 2.0 * 122.87999725341797 / 60.0
        bin_w_y = 2.0 * 126.08999633789062 / 120.0
        quadrants = set()
        for x_mm, y_mm in MATERIAL_TEST_GRID_XY_F_MM:
            self.assertLessEqual(math.hypot(x_mm, y_mm), 100.0)
            quadrants.add((x_mm >= 0.0, y_mm >= 0.0))
            frac_x = ((x_mm + 122.87999725341797) / bin_w_x) % 1.0
            frac_y = ((y_mm + 126.08999633789062) / bin_w_y) % 1.0
            self.assertGreater(min(frac_x, 1.0 - frac_x), 0.10)
            self.assertGreater(min(frac_y, 1.0 - frac_y), 0.10)
        self.assertEqual(len(quadrants), 4)

    def test_equidistant_bin_search_acts_f32_semantics(self) -> None:
        self.assertEqual(search_equidistant_bin_acts_f32(-200.0, -100.0, 100.0, 20, "open"), 0)
        self.assertEqual(search_equidistant_bin_acts_f32(200.0, -100.0, 100.0, 20, "open"), 19)
        self.assertEqual(search_equidistant_bin_acts_f32(-200.0, -100.0, 100.0, 20, "closed"), 19)
        self.assertEqual(search_equidistant_bin_acts_f32(200.0, -100.0, 100.0, 20, "closed"), 0)
        self.assertEqual(search_equidistant_bin_acts_f32(0.5, -100.0, 100.0, 20, "open"), 10)
        self.assertEqual(search_equidistant_bin_acts_f32(-0.5, -100.0, 100.0, 20, "open"), 9)

    def test_stereo_angle_and_wafer_bounds(self) -> None:
        alpha = 0.020
        phi = [math.sin(alpha), math.cos(alpha), 0.0]
        eta = [math.cos(alpha), -math.sin(alpha), 0.0]
        self.assertAlmostEqual(compute_stereo_angle_rad(phi), alpha, places=12)
        xb, yb = compute_wafer_xy_bounds_f([10.0, -20.0, 47.4], phi, eta, 61.44, 126.09)
        half_dx = 0.5 * 61.44 * math.sin(alpha) + 0.5 * 126.09 * math.cos(alpha)
        half_dy = 0.5 * 61.44 * math.cos(alpha) + 0.5 * 126.09 * math.sin(alpha)
        self.assertAlmostEqual(xb[0], 10.0 - half_dx, places=9)
        self.assertAlmostEqual(xb[1], 10.0 + half_dx, places=9)
        self.assertAlmostEqual(yb[0], -20.0 - half_dy, places=9)
        self.assertAlmostEqual(yb[1], -20.0 + half_dy, places=9)

    def test_validate_wafer_geometry_positive_and_negative_gates(self) -> None:
        doc = _make_valid_synthetic_wafer_doc()
        summary = validate_wafer_geometry(doc)
        self.assertEqual(summary["n_wafers"], 192)
        self.assertEqual(summary["n_unique_geoids"], 192)
        self.assertEqual(summary["n_material_layers"], 12)
        for st, z_exp in EXPECTED_STATION_CENTERS_Z_F_MM.items():
            self.assertAlmostEqual(summary["station_centers_z_F_mm"][st], z_exp, places=6)

        # Duplicate ACTS (vol, lay, sens) must fail
        bad = copy.deepcopy(doc)
        bad["wafers"][1]["sensitive_id"] = bad["wafers"][0]["sensitive_id"]
        with self.assertRaises(ValueError):
            validate_wafer_geometry(bad)

        # Same-sign stereo on side 0 vs side 1 must fail
        bad = copy.deepcopy(doc)
        bad["wafers"][1]["phiAxis_F"] = list(bad["wafers"][0]["phiAxis_F"])
        bad["wafers"][1]["etaAxis_F"] = list(bad["wafers"][0]["etaAxis_F"])
        bad["wafers"][1]["stereo_angle_rad"] = bad["wafers"][0]["stereo_angle_rad"]
        xb, yb = compute_wafer_xy_bounds_f(
            bad["wafers"][1]["center_F_mm"],
            bad["wafers"][1]["phiAxis_F"],
            bad["wafers"][1]["etaAxis_F"],
            bad["wafers"][1]["width_mm"],
            bad["wafers"][1]["length_mm"],
        )
        bad["wafers"][1]["x_bounds_F_mm"] = xb
        bad["wafers"][1]["y_bounds_F_mm"] = yb
        with self.assertRaises(ValueError):
            validate_wafer_geometry(bad)

        # Non-unit phiAxis_F must fail
        bad = copy.deepcopy(doc)
        bad["wafers"][0]["phiAxis_F"][1] *= 1.01
        with self.assertRaises(ValueError):
            validate_wafer_geometry(bad)

        # Non-orthogonal phiAxis . normal must fail
        bad = copy.deepcopy(doc)
        bad["wafers"][0]["normal_F"] = [0.0, 0.01, -math.sqrt(1.0 - 1e-4)]
        with self.assertRaises(ValueError):
            validate_wafer_geometry(bad)

        # Shifted station center must fail
        bad = copy.deepcopy(doc)
        for w in bad["wafers"]:
            if w["station"] == 2:
                w["center_F_mm"][2] += 1.0
        with self.assertRaises(ValueError):
            validate_wafer_geometry(bad)

        # Invalid hitPhiDirection must fail
        bad = copy.deepcopy(doc)
        bad["wafers"][0]["hitPhiDirection"] = 0.0
        with self.assertRaises(ValueError):
            validate_wafer_geometry(bad)

        # Missing or duplicate wafer_id must fail
        self.assertIn("wafer_id", REQUIRED_WAFER_KEYS)
        bad = copy.deepcopy(doc)
        del bad["wafers"][0]["wafer_id"]
        with self.assertRaises(ValueError):
            validate_wafer_geometry(bad)

        bad = copy.deepcopy(doc)
        bad["wafers"][1]["wafer_id"] = bad["wafers"][0]["wafer_id"]
        with self.assertRaises(ValueError):
            validate_wafer_geometry(bad)

        bad = copy.deepcopy(doc)
        bad["wafers"][0]["wafer_id"] = True
        with self.assertRaises(ValueError):
            validate_wafer_geometry(bad)

    def test_bundled_rotated_material_map_decoding_and_negative_controls(self) -> None:
        if not DEFAULT_ROTATED_MATERIAL_MAP.is_file():
            self.skipTest(f"Bundled rotated material map not found at {DEFAULT_ROTATED_MATERIAL_MAP}")

        mat_doc = load_acts_material_json(DEFAULT_ROTATED_MATERIAL_MAP)
        entries_by_key = {}
        for entry in mat_doc["Surfaces"]["entries"]:
            if entry.get("approach") == 1:
                entries_by_key[(entry["volume"], entry["layer"], entry["approach"])] = entry

        self.assertEqual(set(entries_by_key.keys()), set(EXPECTED_APPROACH_SURFACES))

        # Verify physical FASER material landmarks and exact local inversion across all 12x25 points
        native_sim_surfaces = []
        for key in EXPECTED_APPROACH_SURFACES:
            entry = entries_by_key[key]
            mat = entry["value"]["material"]
            self.assertEqual(len(mat["data"]), 120)
            self.assertEqual(len(mat["data"][0]), 60)
            trf = mat["binUtility"]["transform"]
            self.assertEqual(tuple(trf["rotation"]), ROTATED_ROWMAJOR_MATRIX)
            z_f_mm = float(trf["translation"][0])

            pts = []
            for x_f, y_f in MATERIAL_TEST_GRID_XY_F_MM:
                pos_active = to_active_frame((x_f, y_f, z_f_mm), rotated=True)
                dec = lookup_json_surface_material(entry, pos_active)
                self.assertAlmostEqual(dec["local_mm"][0], x_f, places=9)
                self.assertAlmostEqual(dec["local_mm"][1], y_f, places=9)
                self.assertAlmostEqual(dec["local_mm"][2], 0.0, places=9)
                pts.append(
                    {
                        "x_F_mm": x_f,
                        "y_F_mm": y_f,
                        "z_F_mm": z_f_mm,
                        "pos_active_mm": list(pos_active),
                        "native_local_mm": list(dec["local_mm"]),
                        "native_bin0": dec["bin0"],
                        "native_bin1": dec["bin1"],
                        "native_thickness_mm": dec["thickness_mm"],
                        "native_X0_mm": dec["X0_mm"],
                        "native_t_over_X0": dec["t_over_X0"],
                    }
                )

            native_sim_surfaces.append(
                {
                    "volume_id": key[0],
                    "layer_id": key[1],
                    "approach_id": key[2],
                    "z_F_mm": z_f_mm,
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

        # Spot-check key FASER physical slabs at near-axis (0.5, 0.5)
        pb_wall = lookup_json_surface_material(
            entries_by_key[(2, 6, 1)], to_active_frame((0.5, 0.5, -1822.1075), True)
        )
        self.assertGreater(pb_wall["t_over_X0"], 17.5)
        self.assertLess(pb_wall["t_over_X0"], 18.5)

        s1_l0 = lookup_json_surface_material(
            entries_by_key[(25, 2, 1)], to_active_frame((0.5, 0.5, 9.3575), True)
        )
        self.assertGreater(s1_l0["t_over_X0"], 0.020)
        self.assertLess(s1_l0["t_over_X0"], 0.050)

        # Positive closure check (including persistent source_material_map_path provenance)
        ephemeral_tmp_path = "/tmp/faser_rotated_material_test/material-maps-alma9-rotated-rowmajor.json"
        report = build_material_native_check(
            native_sim_surfaces,
            mat_doc,
            geometry="FASERNU-04",
            conditions="OFLCOND-FASER-05",
            calypso_git_sha="17d5d485789c67ff384141cfd1882231fce3e28f",
            geometry_rotation=True,
            material_map_path=ephemeral_tmp_path,
            source_material_map_path=str(DEFAULT_ROTATED_MATERIAL_MAP),
            material_map_frame="rotated_rowmajor",
            tol=1e-6,
        )
        self.assertEqual(report["material_map_path"], ephemeral_tmp_path)
        self.assertEqual(report["source_material_map_path"], str(DEFAULT_ROTATED_MATERIAL_MAP))
        summary = validate_material_native_check(report, tol=1e-6)
        self.assertEqual(summary["n_surfaces"], 12)
        self.assertEqual(summary["total_checks"], 300)
        self.assertEqual(summary["max_abs_diff_t_over_X0"], 0.0)

        # Negative test 1: 2e-6 t/X0 mismatch must fail < 1e-6 gate
        bad_native = copy.deepcopy(native_sim_surfaces)
        bad_native[0]["points"][0]["native_t_over_X0"] += 2.0e-6
        bad_report = build_material_native_check(
            bad_native,
            mat_doc,
            geometry="FASERNU-04",
            conditions="OFLCOND-FASER-05",
            calypso_git_sha="17d5d485",
            geometry_rotation=True,
            material_map_path=str(DEFAULT_ROTATED_MATERIAL_MAP),
            material_map_frame="rotated_rowmajor",
            tol=1e-6,
        )
        with self.assertRaises(ValueError):
            validate_material_native_check(bad_report, tol=1e-6)

        # Negative test 2: column-major transposed rotation in JSON must fail loudly
        bad_mat_doc = copy.deepcopy(mat_doc)
        for entry in bad_mat_doc["Surfaces"]["entries"]:
            if entry.get("approach") == 1:
                entry["value"]["material"]["binUtility"]["transform"]["rotation"] = [
                    0.0, 0.0, -1.0,
                    0.0, 1.0, 0.0,
                    1.0, 0.0, 0.0,
                ]
        colmajor_report = build_material_native_check(
            native_sim_surfaces,
            bad_mat_doc,
            geometry="FASERNU-04",
            conditions="OFLCOND-FASER-05",
            calypso_git_sha="17d5d485",
            geometry_rotation=True,
            material_map_path="corrupted_colmajor.json",
            material_map_frame="rotated_colmajor",
            tol=1e-6,
        )
        self.assertFalse(colmajor_report["all_surfaces_passed"])
        self.assertGreater(colmajor_report["n_bin_index_mismatches"], 0)
        with self.assertRaises(ValueError):
            validate_material_native_check(colmajor_report, tol=1e-6)

    def test_cpp_extractor_uses_official_native_apis_and_abi_guards(self) -> None:
        required_tokens = (
            "#include <cstdint>",
            "#ifdef EIGEN_DONT_VECTORIZE",
            "alignof(Acts::Transform3) == 16",
            "sizeof(Acts::Volume) == 480",
            "sizeof(Acts::TrackingVolume) == 688",
            "sizeof(Acts::BinnedSurfaceMaterial) == 352",
            "stage13_dump_geometry_material_c",
            "stage13_free_string_c",
            "IFaserActsTrackingGeometrySvc",
            "getIdentifierMap",
            "getNominalAlignmentStore",
            "Acts::ISurfaceMaterial",
            "Acts::BinnedSurfaceMaterial",
            "sm->materialSlab(pos_active)",
            "bu.binTriple(pos_active)",
            "elem->phiAxis()",
            "elem->hitPhiDirection()",
            "FaserActs::toActiveFrame",
            "FaserActs::fromActiveFrame",
        )
        for token in required_tokens:
            self.assertIn(token, CPP_STAGE13_DUMP)

        # Regression guard: must compile natively via GCC rather than Cling Declare
        # (Athena ROOT dictionaries define EIGEN_DONT_VECTORIZE, shifting Acts::Volume by -8 B).
        script_src = (REPO_ROOT / "scripts/stage13_dump_geometry_material.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("ROOT.gInterpreter.Declare", script_src)
        self.assertIn("compile_native_extractor_lib", script_src)
        self.assertIn("invoke_native_extractor", script_src)

    def test_collect_native_extractor_build_paths_and_ctypes_invocation(self) -> None:
        with tempfile.TemporaryDirectory(prefix="stage13_m1_test_") as tmp_str:
            tmp = Path(tmp_str)
            cal = tmp / "calypso"
            ath = tmp / "athena"
            ext = tmp / "externals"
            lcg_inc = tmp / "lcg_eigen_inc"
            root_sys = tmp / "rootsys"
            extra_lib = tmp / "extra_ld_lib"
            for d in (
                cal / "include",
                cal / "lib",
                ath / "include",
                ath / "lib",
                ext / "include",
                ext / "lib",
                lcg_inc,
                root_sys / "include",
                extra_lib,
            ):
                d.mkdir(parents=True, exist_ok=True)
            (extra_lib / f"lib{NATIVE_EXTRACTOR_LINK_LIBS[0]}.so").write_bytes(b"")

            env = {
                "Calypso_DIR": str(cal),
                "Athena_DIR": str(ath),
                "CMAKE_PREFIX_PATH": f"{cal}:{ath}:{ext}",
                "ROOT_INCLUDE_PATH": f"{ath / 'include'}:{lcg_inc}",
                "ROOTSYS": str(root_sys),
                "LD_LIBRARY_PATH": f"{extra_lib}:{tmp / 'nonexistent'}",
                "PATH": "",
            }
            primary_incs, system_incs, lib_dirs = collect_native_extractor_build_paths(env)
            self.assertEqual(
                primary_incs,
                [str(cal / "include"), str(ath / "include"), str(ext / "include")],
            )
            self.assertEqual(system_incs, [str(lcg_inc), str(root_sys / "include")])
            self.assertEqual(
                lib_dirs,
                [str(cal / "lib"), str(ath / "lib"), str(ext / "lib"), str(extra_lib)],
            )

            # End-to-end ctypes ABI roundtrip (success + error propagation) with a stub .so
            cxx = shutil.which("g++")
            if cxx is None:
                self.skipTest("g++ not available for ctypes stub roundtrip")
            stub_cpp = tmp / "stub.cpp"
            stub_so = tmp / "libstub.so"
            stub_cpp.write_text(
                r"""
                #include <cstdlib>
                #include <cstring>
                #include <string>
                extern "C" int stage13_dump_geometry_material_c(
                    const char* grid_xy_json, char** out_json, char** out_error) {
                  *out_json = nullptr;
                  *out_error = nullptr;
                  const std::string in(grid_xy_json ? grid_xy_json : "");
                  if (in == "TRIGGER_ERROR") {
                    const char* msg = "simulated native failure";
                    *out_error = static_cast<char*>(std::malloc(std::strlen(msg) + 1));
                    std::strcpy(*out_error, msg);
                    return 1;
                  }
                  const std::string payload = std::string("{\"ok\":true,\"echo\":") + in + "}";
                  *out_json = static_cast<char*>(std::malloc(payload.size() + 1));
                  std::memcpy(*out_json, payload.c_str(), payload.size() + 1);
                  return 0;
                }
                extern "C" void stage13_free_string_c(char* ptr) { std::free(ptr); }
                """,
                encoding="utf-8",
            )
            subprocess.run(
                [cxx, "-shared", "-fPIC", str(stub_cpp), "-o", str(stub_so)],
                check=True,
                capture_output=True,
                text=True,
            )
            parsed = invoke_native_extractor(stub_so, "[[1.0,2.0]]")
            self.assertEqual(parsed, {"ok": True, "echo": [[1.0, 2.0]]})
            with self.assertRaisesRegex(RuntimeError, "simulated native failure"):
                invoke_native_extractor(stub_so, "TRIGGER_ERROR")


class TestStage13LiveGeometryArtifacts(unittest.TestCase):
    """Validate frozen live Athena M1 outputs on EOS once generated post-RU-01."""

    def test_live_wafer_geometry_json(self) -> None:
        wafer_path = DEFAULT_OUTPUT_DIR / "wafer_geometry_FASERNU04.json"
        if not wafer_path.is_file():
            self.skipTest(f"Live M1 artifact not yet generated: {wafer_path}")
        doc = json.loads(wafer_path.read_text(encoding="utf-8"))
        summary = validate_wafer_geometry(doc)
        self.assertEqual(summary["n_wafers"], 192)
        self.assertEqual(summary["n_unique_geoids"], 192)
        self.assertEqual(summary["n_material_layers"], 12)
        self.assertTrue(str(doc.get("calypso_git_sha", "")).startswith("17d5d485"))
        # Verify exact station centers
        centers = compute_station_centers_z_f(doc["wafers"])
        for st, z_exp in EXPECTED_STATION_CENTERS_Z_F_MM.items():
            self.assertAlmostEqual(centers[st], z_exp, delta=0.05)

    def test_live_native_acts_material_check_json(self) -> None:
        check_path = DEFAULT_OUTPUT_DIR / "acts_material_native_check.json"
        if not check_path.is_file():
            self.skipTest(f"Live M1 artifact not yet generated: {check_path}")
        doc = json.loads(check_path.read_text(encoding="utf-8"))
        summary = validate_material_native_check(doc, tol=1e-6)
        self.assertEqual(summary["n_surfaces"], 12)
        self.assertEqual(summary["total_checks"], 300)
        self.assertLess(summary["max_abs_diff_t_over_X0"], 1e-6)
        self.assertEqual(summary["bin_index_parity_fraction"], 1.0)


if __name__ == "__main__":
    unittest.main()
