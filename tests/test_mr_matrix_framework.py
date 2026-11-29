#!/usr/bin/env python3
"""Comprehensive unit & integration test suite for the Stage 10 MR refactor framework."""

from __future__ import annotations

import array
from copy import deepcopy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis import mr_matrix_analyze, mr_matrix_bitwise_gate, mr_matrix_figures  # noqa: E402
from configs import (  # noqa: E402
    matrix_overlay_runner,
    matrix_realdata_runner,
    matrix_tracking_runner,
    mr_matrix_configs,
)
from scripts import submit_mr_matrix  # noqa: E402

REDUCE_BIN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/bin/mr_matrix_reduce"
)


class TestSamplesManifest(unittest.TestCase):
    def setUp(self) -> None:
        self.samples_path = REPO_ROOT / "configs" / "mr_matrix_samples.json"
        self.data = json.loads(self.samples_path.read_text())

    def test_tracking_modes_3st_vs_4st(self) -> None:
        tm = self.data["tracking_modes"]
        self.assertEqual(tm["3station_forward"]["masked_layers"], [0, 1, 2, 3, 4, 5])
        self.assertEqual(tm["4station_ift_forward"]["masked_layers"], [])
        self.assertEqual(tm["4station_ift_merge"]["masked_layers"], [])

    def test_all_four_categories_complete(self) -> None:
        muon_ids = {d["dataset_id"] for d in self.data["muon_mc"]}
        self.assertEqual(muon_ids, {"100116", "100117", "100044"})
        for d in self.data["muon_mc"]:
            self.assertIn("3station_forward", d["supported_tracking_modes"])
            self.assertIn("4station_ift_forward", d["supported_tracking_modes"])

        dp_by_id = {d["dataset_id"]: d for d in self.data["dark_photon_mc"]}
        self.assertEqual(set(dp_by_id.keys()), {"110051", "110033", "110038"})
        self.assertEqual(len(dp_by_id["110051"]["files"]), 20)
        self.assertEqual(dp_by_id["110051"]["pixel_preshower_ntuple_check"]["geom_preset"], "TI12MC05")
        self.assertEqual(len(dp_by_id["110038"]["files"]), 10)

        ov = self.data["overlay"]
        self.assertEqual(ov["subsets"]["tier2_36"]["expected_shards"], 36)
        self.assertEqual(len(ov["subsets"]["tier2_36"]["pairs"]) * len(ov["subsets"]["tier2_36"]["datasets"]), 36)
        self.assertEqual(ov["subsets"]["common_322"]["expected_shards"], 322)
        self.assertEqual(
            ov["subsets"]["common_322"]["key_arms"],
            ["U0_baseline", "R0_rot_only", "U7_all_mr2", "R7_all_stage09"],
        )

        rd_runs = {p["run_number"] for p in self.data["real_data"]["periods"]}
        self.assertEqual(rd_runs, {7961, 11523, 15387, 15849, 16963, 20012, 22404})
        genie_runs = {g["run_number"] for g in self.data["real_data"]["mc24_genie_runs"]}
        self.assertEqual(
            genie_runs,
            {200082, 200083, 200089, 200093, 200094, 200100, 200139, 200140, 200146},
        )


class TestMatrixConfigGenerator(unittest.TestCase):
    def test_16_core_plus_3_exploratory_arms(self) -> None:
        m = mr_matrix_configs.generate_matrix(include_exploratory=True)
        self.assertEqual(len(m["core_arm_ids"]), 16)
        self.assertEqual(len(m["exploratory_arm_ids"]), 3)
        self.assertEqual(len(m["arms"]), 19)
        mr_matrix_configs.validate_matrix_invariants(m)

        # U0 official baseline: all defaults OFF, SeedBFieldTesla = 0.55, not experimental
        u0 = m["arms"]["U0_baseline"]
        self.assertFalse(u0["geometry_rotation"])
        self.assertFalse(u0["is_experimental"])
        self.assertAlmostEqual(u0["faser_acts"]["SeedBFieldTesla"], 0.55)
        self.assertAlmostEqual(u0["seed_covariance"]["covLoc0"], 81.0)
        self.assertAlmostEqual(u0["seed_covariance"]["covLoc1"], 0.0361)
        self.assertAlmostEqual(u0["seed_covariance"]["covPhi"], 0.1089)
        self.assertFalse(u0["seed_covariance"]["UsePhysicalSlopeCovariance"])

        # R0 pure rotation: isotropic sigma_phi = 2.9e-4 -> covPhi = 8.41e-6, not experimental
        r0 = m["arms"]["R0_rot_only"]
        self.assertTrue(r0["geometry_rotation"])
        self.assertFalse(r0["is_experimental"])
        self.assertAlmostEqual(r0["seed_covariance"]["covPhi"], 8.41e-6)
        self.assertAlmostEqual(r0["seed_covariance"]["covTheta"], 8.41e-6)
        self.assertFalse(r0["seed_covariance"]["UsePhysicalSlopeCovariance"])

        # U4/R4/U7/R7/E1..E3 carry explicit [EXPERIMENTAL CONFIGURATION] metadata tags
        for aid in ("U4_seedb", "R4_seedb", "U7_all_mr2", "R7_all_stage09", "E1_prefilter", "E2_dedup", "E3_stripfit"):
            self.assertTrue(m["arms"][aid]["is_experimental"], aid)
            self.assertEqual(m["arms"][aid]["experimental_tag"], "[EXPERIMENTAL CONFIGURATION]", aid)

        # U6 unrotated anisotropic uses SPD pole Jacobian; R6 rotated uses diagonal covPhi=1e-6
        self.assertTrue(m["arms"]["U6_angcov"]["seed_covariance"]["UsePhysicalSlopeCovariance"])
        self.assertFalse(m["arms"]["R6_angcov"]["seed_covariance"]["UsePhysicalSlopeCovariance"])
        self.assertAlmostEqual(m["arms"]["R6_angcov"]["seed_covariance"]["covPhi"], 1.0e-6)

    def test_spd_pole_regularized_jacobian(self) -> None:
        # At pole (tx=0, ty=0): strictly positive definite and Sigma_phi_phi -> 0.1089 rad^2
        spp, spt, stt = mr_matrix_configs.compute_unrotated_spd_slope_covariance(0.0, 0.0)
        self.assertAlmostEqual(spp, 0.1089, places=6)
        self.assertAlmostEqual(spt, 0.0, places=12)
        self.assertGreater(stt, 0.0)
        self.assertGreater(spp * stt - spt * spt, 0.0)

        # Across phase space: always strictly SPD (trace > 0, det > 0)
        for tx in (-0.05, -0.005, 0.0, 0.002, 0.04):
            for ty in (-0.05, -0.005, 0.0, 0.003, 0.04):
                pp, pt, tt = mr_matrix_configs.compute_unrotated_spd_slope_covariance(tx, ty)
                self.assertGreater(pp, 0.0)
                self.assertGreater(tt, 0.0)
                self.assertGreater(pp * tt - pt * pt, 0.0)

    def test_illegal_config_guards_g1_to_g5(self) -> None:
        m = mr_matrix_configs.generate_matrix(include_exploratory=False)

        # G1: rotated with unrotated material frame
        bad_g1 = deepcopy(m["arms"]["R0_rot_only"])
        bad_g1["material_map"]["frame"] = "unrotated"
        with self.assertRaises(ValueError):
            mr_matrix_configs.validate_arm_config(bad_g1)

        # G2: rotated falling back to unrotated material-maps-alma9.json
        bad_g2 = deepcopy(m["arms"]["R0_rot_only"])
        bad_g2["material_map"]["path"] = "/cvmfs/.../material-maps-alma9.json"
        with self.assertRaises(ValueError):
            mr_matrix_configs.validate_arm_config(bad_g2)

        # G3: unrotated with small static covPhi without physical slope Jacobian
        bad_g3 = deepcopy(m["arms"]["U0_baseline"])
        bad_g3["seed_covariance"]["covPhi"] = 1.0e-6
        with self.assertRaises(ValueError):
            mr_matrix_configs.validate_arm_config(bad_g3)

        # G4: rotated with UsePhysicalSlopeCovariance=True
        bad_g4 = deepcopy(m["arms"]["R6_angcov"])
        bad_g4["seed_covariance"]["UsePhysicalSlopeCovariance"] = True
        with self.assertRaises(ValueError):
            mr_matrix_configs.validate_arm_config(bad_g4)

        # G5: unsupported particle hypothesis
        bad_g5 = deepcopy(m["arms"]["U0_baseline"])
        bad_g5["faser_acts"]["AbsPdgHypothesis"] = 22
        with self.assertRaises(ValueError):
            mr_matrix_configs.validate_arm_config(bad_g5)

        # Cross-arm invariant check rejects mismatched conditions
        bad_m = deepcopy(m)
        bad_m["arms"]["R0_rot_only"]["shared_run_context"]["conditions"] = "OFLCOND-FASER-04"
        with self.assertRaises(ValueError):
            mr_matrix_configs.validate_matrix_invariants(bad_m)


class TestRunnersHelpers(unittest.TestCase):
    def test_frame_homogeneity_and_proc_maps(self) -> None:
        u0 = mr_matrix_configs.get_arm_config("U0_baseline")
        u1 = mr_matrix_configs.get_arm_config("U1_smoothing")
        r0 = mr_matrix_configs.get_arm_config("R0_rot_only")
        self.assertFalse(matrix_tracking_runner.validate_frame_homogeneity([u0, u1]))
        self.assertTrue(matrix_tracking_runner.validate_frame_homogeneity([r0]))
        with self.assertRaises(ValueError):
            matrix_tracking_runner.validate_frame_homogeneity([u0, r0])

        fake_maps = (
            "7f0000-7f1000 r-xp 0000 00:00 1 /eos/run/lib/libFaserActsKalmanFilter.so\n"
            "7f1000-7f2000 r-xp 0000 00:00 2 /usr/lib64/libc.so.6\n"
            "7f2000-7f3000 r-xp 0000 00:00 3 /eos/run/lib/libRootWriterTools.so\n"
        )
        libs = matrix_tracking_runner.parse_proc_maps_libs(fake_maps)
        self.assertEqual(
            libs,
            ["/eos/run/lib/libFaserActsKalmanFilter.so", "/eos/run/lib/libRootWriterTools.so"],
        )

    def test_realdata_full_segment_guard_and_overlay_cmd(self) -> None:
        with self.assertRaises(ValueError):
            matrix_realdata_runner.build_faser_reco_cmd(
                reco_script="faser_reco.py",
                raw_input="/eos/experiment/faser/raw/2024/015849/Faser-Physics-015849-00010.raw",
                geom="TI12Data04",
                cond="OFLCOND-FASER-05",
                tracking_mode="3station_forward",
                geometry_rotation=False,
                material_map="",
                is_mc=False,
                nevents=100,
            )

        # Item 5 + #38: --reco-driver {auto, cli, athena} resolution and fail-fast checks
        u0_cfg = mr_matrix_configs.get_arm_config("U0_baseline")
        r0_cfg = mr_matrix_configs.get_arm_config("R0_rot_only")
        u7_cfg = mr_matrix_configs.get_arm_config("U7_all_mr2")
        r7_cfg = mr_matrix_configs.get_arm_config("R7_all_stage09")
        matrix_realdata_runner.assert_realdata_arm_supported_by_cli(u0_cfg, input_type="raw")
        matrix_realdata_runner.assert_realdata_arm_supported_by_cli(r0_cfg, input_type="raw")
        with self.assertRaises(ValueError):
            matrix_realdata_runner.assert_realdata_arm_supported_by_cli(r7_cfg, input_type="raw")
        matrix_realdata_runner.assert_realdata_arm_supported_by_cli(
            r7_cfg, input_type="xaod", allow_ntuple_only_arm=True
        )

        # resolve_reco_driver: auto selects cli for U0/R0 and athena for U7/R7; cli still fails fast on MR2
        self.assertEqual(matrix_realdata_runner.resolve_reco_driver("auto", u0_cfg, input_type="raw"), "cli")
        self.assertEqual(matrix_realdata_runner.resolve_reco_driver("auto", r0_cfg, input_type="raw"), "cli")
        self.assertEqual(matrix_realdata_runner.resolve_reco_driver("auto", u7_cfg, input_type="raw"), "athena")
        self.assertEqual(matrix_realdata_runner.resolve_reco_driver("auto", r7_cfg, input_type="raw"), "athena")
        self.assertEqual(matrix_realdata_runner.resolve_reco_driver("athena", r7_cfg, input_type="raw"), "athena")
        with self.assertRaises(ValueError):
            matrix_realdata_runner.resolve_reco_driver("cli", r7_cfg, input_type="raw")

        # apply_faser_acts_config_flags & apply_arm_to_ckf_algorithm on mock Athena flags/CKF2
        class _DummyNS:
            pass

        class _DummyFullFlags:
            def __init__(self, supported: set[str]) -> None:
                self._supported = supported
                self.TrackingGeometry = _DummyNS()
                self.FaserActs = _DummyNS()

            def hasFlag(self, name: str) -> bool:
                return name in self._supported

        full_flag_names = {"TrackingGeometry.GeometryRotation"} | {
            f"FaserActs.{k}" for k in r7_cfg["faser_acts"].keys()
        }
        ff = _DummyFullFlags(full_flag_names)
        applied_f, missing_f = matrix_realdata_runner.apply_faser_acts_config_flags(ff, r7_cfg)
        self.assertEqual(missing_f, [])
        self.assertTrue(ff.TrackingGeometry.GeometryRotation)
        self.assertTrue(ff.FaserActs.IsolateCandidateSmoothing)
        self.assertAlmostEqual(ff.FaserActs.SeedBFieldTesla, 0.473662)
        self.assertIn("UseLocalTangent", applied_f)

        # Mock CKF2 + TrackSeed supporting all MR2 properties -> applies every prop cleanly
        class _MockSeed:
            covLoc0 = 0.0
            covLoc1 = 0.0
            covPhi = 0.0
            covTheta = 0.0
            covQOverP = 0.0
            std_cluster = 0.0231
            OriginOffsetMm = 10.0
            BackwardOriginZMm = 2470.0
            MinSeedClusters = 10
            MaxSharedSeedClusters = 6
            AbsPdgHypothesis = 13
            FixGetYNaN = False
            UseLocalTangent = False
            SeedBFieldTesla = 0.55
            UsePhysicalSlopeCovariance = False
            SeedSlopeVarTy = 1.0e-6
            SeedSlopeVarTx = 8.41e-6
            SeedPoleFloor = 8.7878788e-3
            SeedPreFilter = False
            PreFilterMaxTx = 0.12
            PreFilterMaxDeltaTx = 0.045
            PreFilterMaxXSagittaMm = 5.0
            SeedImprovedDedup = False
            MaxSharedS23Clusters = 4
            SeedMaxReducedChi2 = 35.0
            SeedStripFieldFit = False
            FieldGridZMinMm = -2000.0
            FieldGridZMaxMm = 2600.0
            FieldGridStepMm = 1.0

        class _MockCreateTrk:
            AbsPdgHypothesis = 13

        class _MockKF:
            AbsPdgHypothesis = 13
            RefitCovarianceScale = 10.0
            OriginOffsetMm = 10.0
            CreateTrkTrackTool = _MockCreateTrk()

        class _MockCKF:
            AbsPdgHypothesis = 13
            IsolateCandidateSmoothing = False
            CkfMultipleScattering = True
            CkfEnergyLoss = True
            MaxSharedClusters = 6
            MinNumberMeasurements = 12
            CreateTrkTrackTool = _MockCreateTrk()
            KalmanFitterTool1 = _MockKF()

            def __init__(self) -> None:
                self.TrackSeed = _MockSeed()

        ckf_r7 = _MockCKF()
        cov_r7 = matrix_realdata_runner.apply_arm_to_ckf_algorithm(ckf_r7, r7_cfg, strict_mr2=True)
        self.assertTrue(ckf_r7.IsolateCandidateSmoothing)
        self.assertTrue(ckf_r7.TrackSeed.FixGetYNaN)
        self.assertTrue(ckf_r7.TrackSeed.UseLocalTangent)
        self.assertAlmostEqual(ckf_r7.TrackSeed.SeedBFieldTesla, 0.473662)
        self.assertAlmostEqual(cov_r7["covLoc0"], 0.0361)
        self.assertAlmostEqual(cov_r7["covPhi"], 1.0e-6)
        self.assertFalse(ckf_r7.TrackSeed.UsePhysicalSlopeCovariance)

        ckf_u7 = _MockCKF()
        matrix_realdata_runner.apply_arm_to_ckf_algorithm(ckf_u7, u7_cfg, strict_mr2=True)
        self.assertTrue(ckf_u7.TrackSeed.UsePhysicalSlopeCovariance)

        # Legacy mock lacking MR2 properties MUST fail fast under strict_mr2=True
        class _LegacySeed:
            covLoc0 = 0.0
            covLoc1 = 0.0
            covPhi = 0.0
            covTheta = 0.0
            covQOverP = 0.0

        class _LegacyCKF:
            def __init__(self) -> None:
                self.TrackSeed = _LegacySeed()

        with self.assertRaises(RuntimeError):
            matrix_realdata_runner.apply_arm_to_ckf_algorithm(_LegacyCKF(), r7_cfg, strict_mr2=True)
        # While U0_baseline (all official defaults) succeeds cleanly even on legacy mock
        matrix_realdata_runner.apply_arm_to_ckf_algorithm(_LegacyCKF(), u0_cfg, strict_mr2=True)

        # Item 2: CKF2Cfg fallback catches BOTH TypeError and Gaudi AttributeError
        calls = []

        def fake_legacy_ckf2(flags, **kw):
            calls.append(dict(kw))
            if "seedToolKwargs" in kw:
                raise AttributeError("CKF2 has no property 'seedToolKwargs'")
            return "ok_legacy"

        self.assertEqual(
            matrix_tracking_runner.call_ckf2_cfg_compat(
                fake_legacy_ckf2, None, {"name": "CKF_woIFT", "seedToolKwargs": {"covPhi": 0.1}}
            ),
            "ok_legacy",
        )
        self.assertEqual(len(calls), 2)
        self.assertNotIn("seedToolKwargs", calls[1])

        # Item 3: hasFlag() check & fail-fast if geometry_rotation=True without flag
        class _FakeTG:
            GeometryRotation = False

        class _FakeFlags:
            def __init__(self, has_rot: bool) -> None:
                self._has_rot = has_rot
                self.TrackingGeometry = _FakeTG()

            def hasFlag(self, name: str) -> bool:
                return self._has_rot and name == "TrackingGeometry.GeometryRotation"

        f_ok = _FakeFlags(True)
        matrix_tracking_runner.apply_geometry_rotation_flag(f_ok, True)
        self.assertTrue(f_ok.TrackingGeometry.GeometryRotation)

        f_missing = _FakeFlags(False)
        matrix_tracking_runner.apply_geometry_rotation_flag(f_missing, False)  # unrotated OK
        with self.assertRaises(RuntimeError):
            matrix_tracking_runner.apply_geometry_rotation_flag(f_missing, True)

        # Item 4: tracking runner rejects 4station_ift_merge explicitly
        with self.assertRaises(ValueError):
            matrix_tracking_runner.resolve_masked_layers("4station_ift_merge")

        cmd_4st = matrix_realdata_runner.build_ntuple_maker_cmd(
            ntuple_script="faser_ntuple_maker.py",
            xaod_input="in-xAOD.root",
            output_phys="out_phys.root",
            geom="TI12Data05",
            cond="OFLCOND-FASER-06",
            tracking_mode="4station_ift_merge",
            timing_preset="data_2025",
            geometry_rotation=True,
            material_map="/tmp/mat.json",
        )
        self.assertIn("--useIFT", cmd_4st)
        self.assertIn("merge", cmd_4st)
        self.assertIn("--geometryRotation", cmd_4st)

        ov_cmd = matrix_overlay_runner.build_acts_to_faser_cmd(
            acts_to_faser_bin="/bin/overlay_acts_to_faser",
            raw_ntuple="raw.root",
            output_ntuple="out.root",
            rdo_path="in.pool.root",
            geometry_rotation=True,
        )
        self.assertEqual(ov_cmd[ov_cmd.index("--rotate") + 1], "1")


class TestStatsEventKeyAndBitwiseGate(unittest.TestCase):
    def test_wilson_mcnemar_bootstrap(self) -> None:
        w0 = mr_matrix_analyze.wilson_interval(0, 100)
        self.assertAlmostEqual(w0["rate"], 0.0)
        self.assertEqual(w0["lo"], 0.0)
        self.assertGreater(w0["hi"], 0.0)

        w1 = mr_matrix_analyze.wilson_interval(100, 100)
        self.assertAlmostEqual(w1["rate"], 1.0)
        self.assertEqual(w1["hi"], 1.0)
        self.assertLess(w1["lo"], 1.0)

        mc_zero = mr_matrix_analyze.mcnemar_paired_stats(80, 0, 0, 20)
        self.assertAlmostEqual(mc_zero["delta"], 0.0)
        self.assertAlmostEqual(mc_zero["p_value"], 1.0)

        mc_sig = mr_matrix_analyze.mcnemar_paired_stats(800, 50, 10, 140)
        self.assertAlmostEqual(mc_sig["delta"], 0.04)
        self.assertLess(mc_sig["p_value"], 1e-5)

        # Event-cluster bootstrap with 2 tracks per event cluster
        clusters = [[i, i, 2, -0.02 * (1 + (i % 3))] for i in range(40)]
        boot = mr_matrix_analyze.event_cluster_bootstrap(clusters, n_boot=400, seed=7)
        self.assertEqual(boot["n_clusters"], 40)
        self.assertEqual(boot["n_observations"], 80)
        self.assertLess(boot["ci_lo"], boot["estimate"])
        self.assertGreater(boot["ci_hi"], boot["estimate"])

    def test_eventkey_collision_protection(self) -> None:
        base_shard = {
            "status": "ok",
            "event_key_spec": {
                "dataset_id": "100116",
                "canonical_file_id": "100116_f00",
                "entry_start": 0,
                "entry_end_exclusive": 1000,
                "n_events": 1000,
                "shard_fingerprint_hash": "12345",
            },
        }
        sh2 = deepcopy(base_shard)
        sh2["event_key_spec"]["entry_start"] = 1000
        sh2["event_key_spec"]["entry_end_exclusive"] = 2000
        cov = mr_matrix_analyze.validate_no_eventkey_overlap([base_shard, sh2])
        self.assertEqual(cov["total_events"], 2000)

        # Overlapping range MUST fail
        overlap = deepcopy(base_shard)
        overlap["event_key_spec"]["entry_start"] = 500
        overlap["event_key_spec"]["entry_end_exclusive"] = 1500
        with self.assertRaises(ValueError):
            mr_matrix_analyze.validate_no_eventkey_overlap([base_shard, overlap])

    def test_bitwise_gate_c0_to_c4(self) -> None:
        ref = {
            "eQOP_fit": [[0.01, float("nan")], [-0.02]],
            "chi2Sum": [[12.5, 9.0], [11.2]],
            "seed_nr": [[0, 1], [0]],
        }
        # Gate C0 exact 0-ULP pass (including matching NaN pattern)
        res_pass = mr_matrix_bitwise_gate.compare_branch_dicts(ref, deepcopy(ref), gate="C0")
        self.assertTrue(res_pass["passed"])
        self.assertEqual(res_pass["global_max_abs_diff"], 0.0)

        # 1-ULP difference fails Gate C0
        test_1ulp = deepcopy(ref)
        test_1ulp["eQOP_fit"][0][0] = math.nextafter(0.01, 1.0)
        res_fail = mr_matrix_bitwise_gate.compare_branch_dicts(ref, test_1ulp, gate="C0")
        self.assertFalse(res_fail["passed"])
        self.assertIn("eQOP_fit", res_fail["failing_branches"])

        # Gate C2 allows documented seed_nr bug fix while still rejecting eQOP_fit diff
        test_c2 = deepcopy(ref)
        test_c2["seed_nr"][0][1] = 2
        res_c2 = mr_matrix_bitwise_gate.compare_branch_dicts(ref, test_c2, gate="C2")
        self.assertTrue(res_c2["passed"])
        self.assertEqual(res_c2["allowed_diff_observed"], ["seed_nr"])

        # Item 6: exact 64-bit integer (> 2^53) comparison & std::string branch parity
        big_a = (1 << 60) + 1
        big_b = (1 << 60) + 2
        int_diff = mr_matrix_bitwise_gate.compare_branch_dicts(
            {"majorityParticleId": [[big_a]], "label": ["trkA"]},
            {"majorityParticleId": [[big_b]], "label": ["trkA"]},
            gate="C0",
        )
        self.assertFalse(int_diff["passed"])
        self.assertIn("majorityParticleId", int_diff["failing_branches"])
        self.assertEqual(int_diff["per_branch"]["majorityParticleId"]["max_abs_diff_int"], 1)

        str_same = mr_matrix_bitwise_gate.compare_branch_dicts(
            {"majorityParticleId": [[big_a]], "label": ["trkA"]},
            {"majorityParticleId": [[big_a]], "label": ["trkA"]},
            gate="C0",
        )
        self.assertTrue(str_same["passed"])

        str_diff = mr_matrix_bitwise_gate.compare_branch_dicts(
            {"label": ["trkA"]},
            {"label": ["trkB"]},
            gate="C0",
        )
        self.assertFalse(str_diff["passed"])
        self.assertIn("label", str_diff["failing_branches"])

        # Gate C1 Ben parity check
        ben = [5.0, 12.0, 45.0, 80.0] * 30
        ours = [5.001, 12.002, 45.003, 80.001] * 30
        c1 = mr_matrix_bitwise_gate.evaluate_gate_c1_ben_parity(ben, ours)
        self.assertTrue(c1["passed"])


class TestSubmitterScheddExclusion(unittest.TestCase):
    def test_bigbird21_hard_excluded_even_when_zero_load(self) -> None:
        fake_condor = "\n".join(
            [
                "bigbird21.cern.ch bigbird21.cern.ch 0 0 10055",
                "bigbird20.cern.ch bigbird20.cern.ch 50 10 10055",
                "bigbird16.cern.ch bigbird16.cern.ch 500 100 10055",
                "bigbird101.cern.ch bigbird101.cern.ch 0 0 10055",
            ]
        )
        ranked = submit_mr_matrix.rank_bigbird_schedds(fake_condor, exclude_schedds=())
        names = [r["name"] for r in ranked]
        self.assertNotIn("bigbird21.cern.ch", names)
        self.assertNotIn("bigbird101.cern.ch", names)
        self.assertEqual(names[0], "bigbird20.cern.ch")

    def test_submit_file_size_and_resubmit_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            sub = submit_mr_matrix.write_submit_file(
                p / "jobs.sub",
                executable=p / "worker.sh",
                tasks_json=p / "tasks.json",
                n_tasks=10,
                logs_dir=p / "logs",
                log_prefix="mr",
                stage_label="S10",
                memory_mb=3500,
                disk_gb=8,
                flavour="longlunch",
            )
            self.assertLess(sub.stat().st_size, 1024)

            t = {"output_dir": str(p / "s0"), "expected_outputs": [str(p / "s0" / "U0_metrics.json")]}
            self.assertFalse(submit_mr_matrix.task_is_complete(t))
            (p / "s0").mkdir()
            (p / "s0" / "U0_metrics.json").write_text('{"status":"ok"}\n')
            (p / "s0" / "summary.json").write_text('{"status":"ok"}\n')
            self.assertTrue(submit_mr_matrix.task_is_complete(t))

            # Verify build_realdata_tasks auto-driver selects cli for U0 and athena for R7,
            # while explicit reco_driver="cli" fails fast on R7.
            samples = json.loads((REPO_ROOT / "configs" / "mr_matrix_samples.json").read_text())
            rd_tasks = submit_mr_matrix.build_realdata_tasks(
                samples,
                arm_ids=["U0_baseline", "R7_all_stage09"],
                tracking_modes=["3station_forward"],
                out_root=p / "out",
                frozen_code=p / "code",
                calypso_source=p / "src",
                calypso_run=p / "run",
                overlay_calypso_run=None,
                calypso_commit="deadbeef",
                reco_driver="auto",
            )
            drivers_by_arm = {t["arm_id"]: t["reco_driver"] for t in rd_tasks}
            self.assertEqual(drivers_by_arm["U0_baseline"], "cli")
            self.assertEqual(drivers_by_arm["R7_all_stage09"], "athena")
            with self.assertRaises(ValueError):
                submit_mr_matrix.build_realdata_tasks(
                    samples,
                    arm_ids=["R7_all_stage09"],
                    tracking_modes=["3station_forward"],
                    out_root=p / "out",
                    frozen_code=p / "code",
                    calypso_source=p / "src",
                    calypso_run=p / "run",
                    overlay_calypso_run=None,
                    calypso_commit="deadbeef",
                    reco_driver="cli",
                )


class TestCppReducerAndFiguresEndToEnd(unittest.TestCase):
    """End-to-end smoke test running compiled mr_matrix_reduce, merger, bitwise gate, and figures."""

    @staticmethod
    def _write_synthetic_summary_root(path: Path, *, arm_id: str, improved: bool, is_data: bool = False) -> None:
        import ROOT

        f = ROOT.TFile.Open(str(path), "RECREATE")
        tr = ROOT.TTree("tree", "synthetic summary")

        ev_nr = array.array("I", [0])
        tr.Branch("event_nr", ev_nr, "event_nr/i")

        si_id = ROOT.std.vector("uint64_t")()
        si_fid = ROOT.std.vector("int")()
        si_p = ROOT.std.vector("double")()
        tr.Branch("siHitParticleId", si_id)
        tr.Branch("siHitParticleIsFiducial", si_fid)
        tr.Branch("siHitParticleP", si_p)

        trk_nr = ROOT.std.vector("uint32_t")()
        n_meas = ROOT.std.vector("unsigned int")()
        chi2 = ROOT.std.vector("float")()
        ndf = ROOT.std.vector("unsigned int")()
        rmax = ROOT.std.vector("double")()
        n_maj = ROOT.std.vector("unsigned int")()
        maj_id = ROOT.std.vector("uint64_t")()
        t_q = ROOT.std.vector("int")()
        t_p = ROOT.std.vector("float")()
        has_fit = ROOT.std.vector("bool")()
        qop_fit = ROOT.std.vector("float")()
        pull_qop = ROOT.std.vector("float")()
        phi_fit = ROOT.std.vector("float")()
        theta_fit = ROOT.std.vector("float")()
        meas_idx = ROOT.std.vector("std::vector<int>")()

        for bname, obj in (
            ("track_nr", trk_nr), ("nMeasurements", n_meas), ("chi2Sum", chi2), ("NDF", ndf),
            ("rMax_hit", rmax), ("nMajorityHits", n_maj), ("majorityParticleId", maj_id),
            ("t_charge", t_q), ("t_p", t_p), ("hasFittedParams", has_fit), ("eQOP_fit", qop_fit),
            ("pull_eQOP_fit", pull_qop), ("ePHI_fit", phi_fit), ("eTHETA_fit", theta_fit),
            ("measurementIndex", meas_idx),
        ):
            tr.Branch(bname, obj)

        # 6 synthetic events (intentionally reusing event_nr=1 on events 0 & 1 to verify EventKey protection!)
        for ievt in range(6):
            ev_nr[0] = (ievt + 1) if is_data else (1 if ievt < 2 else ievt)
            for v in (si_id, si_fid, si_p, trk_nr, n_meas, chi2, ndf, rmax, n_maj, maj_id,
                      t_q, t_p, has_fit, qop_fit, pull_qop, phi_fit, theta_fit, meas_idx):
                v.clear()

            # Fiducial truth particle barcode 1000011 -> canonical 11 (tests % 1000000 continuation!)
            if not is_data:
                si_id.push_back(1000011)
                si_fid.push_back(1)
                si_p.push_back(100000.0 + 10000.0 * ievt)  # 100..150 GeV in MeV

            # Event 5: lost in ref, gained in improved
            if ievt == 5 and not improved:
                tr.Fill()
                continue

            p_true_gev = 100.0 + 10.0 * ievt
            # Event 0: wrong-sign + left-tail in ref, fixed in improved (exact same hits!)
            if ievt == 0 and not improved:
                p_reco = 40.0
                q_sign = -1.0
            else:
                p_reco = p_true_gev * (0.99 if improved else 0.94)
                q_sign = +1.0

            # Primary matched Good95 track
            trk_nr.push_back(0)
            n_meas.push_back(18)
            chi2.push_back(14.0 if improved else 20.0)
            ndf.push_back(13)
            rmax.push_back(42.0)
            n_maj.push_back(17)
            maj_id.push_back(11)
            t_q.push_back(+1)
            t_p.push_back(float(p_true_gev))
            has_fit.push_back(True)
            qop_fit.push_back(float(q_sign / p_reco))
            pull_qop.push_back(0.3 if improved else 1.2)
            phi_fit.push_back(0.001)
            theta_fit.push_back(math.pi / 2.0 if improved else 0.002)

            hits = ROOT.std.vector("int")()
            # Event 2 changes 2 hits in improved -> tests Hit-Reassigned vs Exact Same-Hit!
            for h in range(18):
                hits.push_back(h + (100 if (ievt == 2 and improved and h >= 16) else 0))
            meas_idx.push_back(hits)

            # Event 1 adds 1 duplicate track and 1 fake track (purity < 0.7)
            if ievt == 1:
                # Duplicate
                trk_nr.push_back(1)
                n_meas.push_back(15)
                chi2.push_back(25.0)
                ndf.push_back(10)
                rmax.push_back(50.0)
                n_maj.push_back(14)
                maj_id.push_back(11)
                t_q.push_back(+1)
                t_p.push_back(float(p_true_gev))
                has_fit.push_back(True)
                qop_fit.push_back(float(1.0 / p_reco))
                pull_qop.push_back(0.5)
                phi_fit.push_back(0.001)
                theta_fit.push_back(0.002)
                meas_idx.push_back(hits)
                # Fake (purity 5/15 = 0.33 < 0.7)
                trk_nr.push_back(2)
                n_meas.push_back(15)
                chi2.push_back(30.0)
                ndf.push_back(10)
                rmax.push_back(60.0)
                n_maj.push_back(5)
                maj_id.push_back(11)
                t_q.push_back(+1)
                t_p.push_back(float(p_true_gev))
                has_fit.push_back(True)
                qop_fit.push_back(float(1.0 / 80.0))
                pull_qop.push_back(2.0)
                phi_fit.push_back(0.002)
                theta_fit.push_back(0.003)
                meas_idx.push_back(hits)

            tr.Fill()

        tr.Write()
        f.Close()

        cfg = mr_matrix_configs.get_arm_config(arm_id)
        payload = matrix_tracking_runner.build_effective_config_payload(
            arm_config=cfg,
            geom="FASERNU-04",
            cond="OFLCOND-FASER-05",
            tracking_mode="3station_forward",
            masked_layers=[0, 1, 2, 3, 4, 5],
            calypso_git_sha="deadbeef",
            loaded_libs=[],
        )
        matrix_tracking_runner.attach_effective_config_to_root(path, payload)

    @staticmethod
    def _write_synthetic_states_root(path: Path, *, use_volume_layer_fallback: bool = False) -> None:
        import ROOT

        f = ROOT.TFile.Open(str(path), "RECREATE")
        tr = ROOT.TTree("tree", "synthetic states")
        chi2 = array.array("d", [0.0])
        ndf = array.array("I", [0])
        rmax = array.array("d", [0.0])
        tr.Branch("chi2Sum", chi2, "chi2Sum/D")
        tr.Branch("NDF", ndf, "NDF/i")
        tr.Branch("rMax_smt", rmax, "rMax_smt/D")

        st = ROOT.std.vector("int")()
        la = ROOT.std.vector("int")()
        tq = ROOT.std.vector("float")()
        qp = ROOT.std.vector("float")()
        qf = ROOT.std.vector("float")()
        qs = ROOT.std.vector("float")()
        st_name = "volume_id" if use_volume_layer_fallback else "station"
        la_name = "layer_id" if use_volume_layer_fallback else "layer"
        for bn, v in ((st_name, st), (la_name, la), ("t_eQOP", tq), ("eQOP_prt", qp), ("eQOP_flt", qf), ("eQOP_smt", qs)):
            tr.Branch(bn, v)

        st_vals = (25, 27, 29) if use_volume_layer_fallback else (1, 2, 3)
        la_vals = (2, 4, 6) if use_volume_layer_fallback else (0, 1, 2)

        for itrk in range(4):
            chi2[0] = 15.0 if itrk < 3 else 500.0  # 4th track fails chi2/NDF < 20 macro cut
            ndf[0] = 12
            rmax[0] = 50.0
            for v in (st, la, tq, qp, qf, qs):
                v.clear()
            for s in st_vals:
                for l in la_vals:
                    st.push_back(s)
                    la.push_back(l)
                    # Realistic Calypso units: t_eQOP = 1e-5 [1/MeV] (100 GeV), eQOP_* ~ 0.01 [1/GeV]
                    # qs = 0.00995 -> residual = (1000 * 1e-5 / 0.00995) - 1.0 ~= +0.005 (bin 50 in [-1.2, 1.2])
                    tq.push_back(1.0e-5)
                    qp.push_back(0.0105)
                    qf.push_back(0.0102)
                    qs.push_back(0.00995)
            tr.Fill()
        tr.Write()
        f.Close()

    @staticmethod
    def _write_synthetic_seed_root(path: Path, rotated: bool) -> None:
        import ROOT

        f = ROOT.TFile.Open(str(path), "RECREATE")
        tr = ROOT.TTree("tree", "synthetic seeds")
        t_loc0 = ROOT.std.vector("float")()
        t_loc1 = ROOT.std.vector("float")()
        t_phi = ROOT.std.vector("float")()
        t_th = ROOT.std.vector("float")()
        t_qop = ROOT.std.vector("float")()
        s_loc0 = ROOT.std.vector("float")()
        s_loc1 = ROOT.std.vector("float")()
        s_phi = ROOT.std.vector("float")()
        s_th = ROOT.std.vector("float")()
        s_qop = ROOT.std.vector("float")()
        ratio = ROOT.std.vector("double")()
        for bn, v in (
            ("t_loc0", t_loc0), ("t_loc1", t_loc1), ("t_phi", t_phi), ("t_theta", t_th), ("t_QoverP", t_qop),
            ("track_loc0", s_loc0), ("track_loc1", s_loc1), ("track_phi", s_phi), ("track_theta", s_th),
            ("track_QoverP", s_qop), ("t_truthHitRatio", ratio),
        ):
            tr.Branch(bn, v)

        for _ in range(5):
            for v in (t_loc0, t_loc1, t_phi, t_th, t_qop, s_loc0, s_loc1, s_phi, s_th, s_qop, ratio):
                v.clear()
            t_loc0.push_back(1.0)
            t_loc1.push_back(2.0)
            s_loc0.push_back(1.01)
            s_loc1.push_back(2.20)
            if rotated:
                t_phi.push_back(0.002)
                t_th.push_back(math.pi / 2.0 - 0.001)
                s_phi.push_back(0.00205)
                s_th.push_back(math.pi / 2.0 - 0.0011)
            else:
                t_phi.push_back(0.5)
                t_th.push_back(0.003)
                s_phi.push_back(0.501)
                s_th.push_back(0.00305)
            t_qop.push_back(0.01)
            s_qop.push_back(0.0102)
            ratio.push_back(0.95)
            tr.Fill()
        tr.Write()
        f.Close()

    def test_compiled_reducer_merger_bitwise_and_figures(self) -> None:
        self.assertTrue(REDUCE_BIN.is_file(), f"Missing compiled binary {REDUCE_BIN}")
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            u0_root = tmp / "U0_summary.root"
            r7_root = tmp / "R7_summary.root"
            r7_states = tmp / "R7_states.root"
            r7_seeds = tmp / "R7_seeds.root"

            self._write_synthetic_summary_root(u0_root, arm_id="U0_baseline", improved=False)
            self._write_synthetic_summary_root(r7_root, arm_id="R7_all_stage09", improved=True)
            self._write_synthetic_states_root(r7_states)
            self._write_synthetic_seed_root(r7_seeds, rotated=True)

            # Bitwise Gate C0 self-equality on real ROOT TTree
            c0_self = mr_matrix_bitwise_gate.compare_root_trees(u0_root, u0_root, gate="C0")
            self.assertTrue(c0_self["passed"])

            u0_json = tmp / "U0_baseline_metrics.json"
            r7_json = tmp / "R7_all_stage09_metrics.json"

            subprocess.run(
                [
                    str(REDUCE_BIN),
                    "--mode", "single",
                    "--summary-root", str(u0_root),
                    "--output-json", str(u0_json),
                    "--dataset-id", "100116",
                    "--file-id", "100116_f00",
                    "--arm-id", "U0_baseline",
                    "--expected-events", "6",
                    "--geometry-rotation", "0",
                ],
                check=True,
            )
            subprocess.run(
                [
                    str(REDUCE_BIN),
                    "--mode", "paired",
                    "--summary-root", str(r7_root),
                    "--ref-summary-root", str(u0_root),
                    "--states-root", str(r7_states),
                    "--seed-root", str(r7_seeds),
                    "--output-json", str(r7_json),
                    "--dataset-id", "100116",
                    "--file-id", "100116_f00",
                    "--arm-id", "R7_all_stage09",
                    "--ref-arm-id", "U0_baseline",
                    "--expected-events", "6",
                    "--geometry-rotation", "1",
                    "--ref-geometry-rotation", "0",
                ],
                check=True,
            )

            d_u0 = json.loads(u0_json.read_text())
            d_r7 = json.loads(r7_json.read_text())

            # Verify SDO-majority matching, duplicate, fake, tail, charge misID
            self.assertEqual(d_u0["counts"]["n_fid_total"], 6)
            self.assertEqual(d_u0["counts"]["n_fid_reco"], 5)
            self.assertEqual(d_u0["counts"]["n_tracks_good95_duplicate"], 1)
            self.assertEqual(d_u0["counts"]["n_tracks_good95_fake"], 1)
            self.assertEqual(d_u0["counts"]["n_half_tail"], 1)
            self.assertEqual(d_u0["counts"]["charge_misid"], 1)

            self.assertEqual(d_r7["counts"]["n_fid_reco"], 6)
            self.assertEqual(d_r7["counts"]["n_half_tail"], 0)
            self.assertEqual(d_r7["counts"]["charge_misid"], 0)
            self.assertEqual(d_r7["effective_config_json"]["arm_id"], "R7_all_stage09")

            # Verify 9-layer states macro cut (3 of 4 tracks pass chi2/NDF < 20)
            # AND realistic MeV/GeV 1000x factor: (1000 * 1e-5 / 0.00995) - 1.0 ~= +0.005 -> bin 50 in [-1.2, 1.2]
            self.assertTrue(d_r7["states_9layer"]["present"])
            self.assertEqual(d_r7["states_9layer"]["n_tracks_pass_macro_cut"], 3)
            smt_h = d_r7["states_9layer"]["layers"]["smt_st1_l0"]
            self.assertEqual(smt_h["raw_entries"], 3)
            self.assertEqual(smt_h["counts"][50], 3)  # peaks cleanly near 0, NOT -0.999 (bin 8)
            self.assertEqual(smt_h["counts"][8], 0)

            # Also verify volume_id {25,27,29} / layer_id {2,4,6} fallback mapping
            r7_states_vol = tmp / "R7_states_vol.root"
            r7_vol_json = tmp / "R7_vol_metrics.json"
            self._write_synthetic_states_root(r7_states_vol, use_volume_layer_fallback=True)
            subprocess.run(
                [
                    str(REDUCE_BIN),
                    "--mode", "single",
                    "--summary-root", str(r7_root),
                    "--states-root", str(r7_states_vol),
                    "--output-json", str(r7_vol_json),
                    "--dataset-id", "100116",
                    "--file-id", "100116_f00",
                    "--arm-id", "R7_all_stage09",
                    "--expected-events", "6",
                    "--geometry-rotation", "1",
                ],
                check=True,
            )
            d_vol = json.loads(r7_vol_json.read_text())
            self.assertEqual(d_vol["states_9layer"]["layers"]["smt_st3_l2"]["counts"][50], 3)

            # Verify seed metrics on physical FASER target plane
            self.assertTrue(d_r7["seed_metrics"]["present"])
            self.assertEqual(d_r7["seed_metrics"]["n_seeds_matched"], 5)
            self.assertAlmostEqual(d_r7["seed_metrics"]["res_ty"]["median"], 5.0e-5, places=6)

            # Verify 3-subset deconfounded paired table
            pr = d_r7["paired"]
            self.assertTrue(pr["present"])
            self.assertEqual(pr["n_fingerprint_mismatches"], 0)
            self.assertEqual(pr["subset1_transition_4x4"][1][0], 1)  # Event 0: WrongQ -> CorrectQ
            self.assertEqual(pr["subset1_transition_4x4"][3][0], 1)  # Event 5: Unreco -> Good+CorrectQ
            self.assertEqual(pr["subset2_common_intersection"]["n_pairs"], 5)
            self.assertEqual(pr["subset3_hit_identity"]["n_exact_same_hit"], 4)
            self.assertEqual(pr["subset3_hit_identity"]["n_hit_reassigned"], 1)
            self.assertEqual(pr["subset3_hit_identity"]["n_gained_tracks"], 1)
            self.assertEqual(pr["subset3_hit_identity"]["n_lost_tracks"], 0)

            # Verify real-data Jaccard matching mode
            rd_ref = tmp / "rd_ref.root"
            rd_test = tmp / "rd_test.root"
            self._write_synthetic_summary_root(rd_ref, arm_id="U0_baseline", improved=False, is_data=True)
            self._write_synthetic_summary_root(rd_test, arm_id="R7_all_stage09", improved=True, is_data=True)
            rd_json = tmp / "rd_paired.json"
            subprocess.run(
                [
                    str(REDUCE_BIN),
                    "--mode", "paired",
                    "--summary-root", str(rd_test),
                    "--ref-summary-root", str(rd_ref),
                    "--output-json", str(rd_json),
                    "--dataset-id", "data_2024_caloNu_015849",
                    "--file-id", "seg00010",
                    "--arm-id", "R7_all_stage09",
                    "--ref-arm-id", "U0_baseline",
                    "--is-data", "1",
                    "--geometry-rotation", "1",
                ],
                check=True,
            )
            d_rd = json.loads(rd_json.read_text())
            # Real-data truth-free 1-to-1 Jaccard matching across all Good95 tracks:
            # ev0(1) + ev1(3) + ev3(1) + ev4(1) = 6 exact same-hit (J=1.0),
            # ev2(1) hit-reassigned (J=16/20=0.8), ev5(1) gained in test.
            self.assertEqual(d_rd["paired"]["subset3_hit_identity"]["n_exact_same_hit"], 6)
            self.assertEqual(d_rd["paired"]["subset3_hit_identity"]["n_hit_reassigned"], 1)
            self.assertEqual(d_rd["paired"]["subset3_hit_identity"]["n_gained_tracks"], 1)
            self.assertEqual(d_rd["paired"]["subset3_hit_identity"]["n_lost_tracks"], 0)

            # Merge shards -> Gate P1 summary -> Figures suite
            merged_u0 = mr_matrix_analyze.merge_arm_shards([d_u0], expected_events=6, n_boot=100)
            merged_r7 = mr_matrix_analyze.merge_arm_shards([d_r7], expected_events=6, n_boot=100)
            gate_p1 = mr_matrix_analyze.evaluate_gate_p1(
                {"U0_baseline": merged_u0, "R7_all_stage09": merged_r7},
                dataset_id="100116",
                tracking_mode="3station_forward",
            )
            self.assertTrue(gate_p1["passed"])

            fig_out = tmp / "figures"
            fig_res = mr_matrix_figures.generate_figures(gate_p1, fig_out, summary_4st=gate_p1)
            self.assertTrue(Path(fig_res["report_pdf"]).is_file())
            self.assertGreater(Path(fig_res["report_pdf"]).stat().st_size, 1000)
            self.assertTrue(Path(fig_res["bin_counts_json"]).is_file())
            self.assertTrue(Path(fig_res["index_md"]).is_file())
            self.assertGreaterEqual(len(fig_res["figures"]), 6)
            for fig_entry in fig_res["figures"]:
                self.assertTrue(Path(fig_entry["png"]).is_file())
                self.assertTrue(Path(fig_entry["pdf"]).is_file())


if __name__ == "__main__":
    unittest.main()
