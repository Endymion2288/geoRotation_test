#!/usr/bin/env python3
"""Pure-Python unit tests for Stage 13 Module M3 (`configs/stage13_muon_gun_runner.py`).

Verifies without requiring Athena/Geant4 execution:
  1. Clean air-gap gun-z guardrails (rejecting Trigger `[-65, -16.25]` mm and
     FASERnu `[-3163, -1925.68]` mm absorber zones, and cross-mode mismatches).
  2. Beam kinematics & `Sim.Gun` dictionary generation (`radius = -85 mm`,
     `EMThetaXY +/- 2 mrad`, relativistic muon energy).
  3. Exact `initialVarianceInflation`, `covLoc0/1/Phi/Theta/QOverP`, and
     `KalmanFitterTool1.SeedCovarianceScale` across all default, unrotated,
     and prior-inflation ablation arms.
  4. Fail-fast half-rotated frame/material guard & same-frame homogeneity guard.
  5. Deterministic seed & run-number collision freedom across all 200 Prong B tasks.
  6. Mocked `_configure_stage13_ckf_arm` verifying uniquely cloned private
     sub-tools, dual `*_ckf_summary.root` + `*_ckf1_summary.root` writers,
     `writeMeasurements=True`, zero stray writers, and fail-fast assertions.
  7. Unmodified Tier-3 `17d5d485` default-flag assertions, primary-muon selection,
     and CLI argument parsing.
"""

from __future__ import annotations

import ast
import copy
import inspect
import math
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs import stage13_muon_gun_runner as runner  # noqa: E402


class _FakeTool:
    """Minimal GaudiConfig2-like configurable supporting `.clone(new_name)`."""

    def __init__(self, name: str = "unnamed", **kwargs):
        self.name = name
        for k, v in kwargs.items():
            setattr(self, k, v)

    def clone(self, new_name: str) -> "_FakeTool":
        cloned = copy.deepcopy(self)
        cloned.name = new_name
        return cloned


class _FakeCompFactory:
    @staticmethod
    def CircleFitTrackSeedTool(name: str = "CircleFitTrackSeedTool", **kwargs) -> _FakeTool:
        return _FakeTool(name, **kwargs)

    @staticmethod
    def CreateTrkTrackTool(name: str = "CreateTrkTrackTool", **kwargs) -> _FakeTool:
        return _FakeTool(name, **kwargs)

    @staticmethod
    def KalmanFitterTool(name: str = "KalmanFitterTool", **kwargs) -> _FakeTool:
        return _FakeTool(name, **kwargs)

    @staticmethod
    def RootTrajectorySummaryWriterTool(
        name: str = "RootTrajectorySummaryWriterTool", **kwargs
    ) -> _FakeTool:
        return _FakeTool(name, **kwargs)

    @staticmethod
    def RootTrajectoryStatesWriterTool(
        name: str = "RootTrajectoryStatesWriterTool", **kwargs
    ) -> _FakeTool:
        return _FakeTool(name, **kwargs)

    @staticmethod
    def RootSeedWriterTool(name: str = "RootSeedWriterTool", **kwargs) -> _FakeTool:
        return _FakeTool(name, **kwargs)

    @staticmethod
    def RootAlignmentDerivativesWriterTool(
        name: str = "RootAlignmentDerivativesWriterTool", **kwargs
    ) -> _FakeTool:
        return _FakeTool(name, **kwargs)

    @staticmethod
    def CKF2(name: str = "CKF2", **kwargs) -> _FakeTool:
        return _FakeTool(name, **kwargs)


class _FakeAcc:
    def __init__(self) -> None:
        self.algos: dict[str, _FakeTool] = {}

    def addEventAlgo(self, alg: _FakeTool) -> None:
        if alg.name in self.algos:
            raise RuntimeError(f"Duplicate algorithm name {alg.name}")
        self.algos[alg.name] = alg

    def getEventAlgo(self, name: str) -> _FakeTool:
        return self.algos[name]

    def merge(self, other: "_FakeAcc") -> None:
        for k, v in other.algos.items():
            if k in self.algos:
                raise RuntimeError(f"Duplicate algorithm name on merge: {k}")
            self.algos[k] = v


class _FakeFlags:
    def __init__(
        self,
        *,
        geometry_rotation: bool = True,
        seed_b_field: float = 0.473662,
        use_local_tangent: bool = True,
        fix_get_y_nan: bool = True,
        fix_seed_loc_cov: bool = True,
        isolate_smoothing: bool = True,
        missing: set[str] | None = None,
    ) -> None:
        self._missing = set(missing or ())
        self.TrackingGeometry = SimpleNamespace(
            GeometryRotation=geometry_rotation,
            MaterialSource="RotatedInput" if geometry_rotation else runner.DEFAULT_UNROTATED_MATERIAL_SOURCE,
        )
        self.FaserActs = SimpleNamespace(
            SeedBFieldTesla=seed_b_field,
            UseLocalTangent=use_local_tangent,
            FixGetYNaN=fix_get_y_nan,
            FixSeedLocCovariance=fix_seed_loc_cov,
            IsolateCandidateSmoothing=isolate_smoothing,
        )
        self.Input = SimpleNamespace(isMC=True)

    def hasFlag(self, path: str) -> bool:
        return path not in self._missing


def _fake_tier3_ckf2_cfg(flags: _FakeFlags, actsOutputTag: str, **kwargs) -> _FakeAcc:
    """Faithful pure-Python mirror of Tier-3 `17d5d485` `CKF2Config.py` for unit tests."""
    acc = _FakeAcc()
    geometry_rotation = bool(flags.TrackingGeometry.GeometryRotation)
    sigma_loc0 = 1.9e-2
    sigma_loc1 = 9.0e-1
    sigma_phi = 1.0e-4 if geometry_rotation else 3.3e-2
    sigma_theta = 2.9e-4
    sigma_qop = (0.1 * 1000.0) / (1000.0 * 1000.0)

    infl = kwargs.pop("initialVarianceInflation", [100, 100, 100, 100, 1000])
    write_measurements = bool(kwargs.pop("writeMeasurements", False))

    track_seed = _FakeCompFactory.CircleFitTrackSeedTool()
    track_seed.covLoc0 = infl[0] * sigma_loc0 * sigma_loc0
    track_seed.covLoc1 = infl[1] * sigma_loc1 * sigma_loc1
    track_seed.covPhi = infl[2] * sigma_phi * sigma_phi
    track_seed.covTheta = infl[3] * sigma_theta * sigma_theta
    track_seed.covQOverP = infl[4] * sigma_qop * sigma_qop
    track_seed.std_cluster = 0.0231
    track_seed.SeedBFieldTesla = float(flags.FaserActs.SeedBFieldTesla)
    track_seed.UseLocalTangent = bool(flags.FaserActs.UseLocalTangent)
    track_seed.FixGetYNaN = bool(flags.FaserActs.FixGetYNaN)

    kwargs.setdefault("noDiagnostics", True)
    kwargs.setdefault("SummaryWriter", False)
    kwargs.setdefault("StatesWriter", False)
    kwargs.setdefault("alignmentWriter", False)
    kwargs.setdefault("IsolateCandidateSmoothing", bool(flags.FaserActs.IsolateCandidateSmoothing))

    seed_writer = _FakeCompFactory.RootSeedWriterTool(
        noDiagnostics=kwargs["noDiagnostics"],
        FilePath=f"{actsOutputTag}_seed_summary_circleFitTrackSeedTool.root",
    )
    states_writer = _FakeCompFactory.RootTrajectoryStatesWriterTool(
        noDiagnostics=kwargs["noDiagnostics"],
        FilePath=f"{actsOutputTag}_track_states_ckf.root",
    )
    states_writer1 = _FakeCompFactory.RootTrajectoryStatesWriterTool(
        noDiagnostics=True,
        FilePath=f"{actsOutputTag}_track_states_ckf1.root",
    )
    summary_writer = _FakeCompFactory.RootTrajectorySummaryWriterTool(
        noDiagnostics=kwargs["noDiagnostics"],
        FilePath=f"{actsOutputTag}_track_summary_ckf.root",
        writeMeasurements=write_measurements,
    )
    summary_writer1 = _FakeCompFactory.RootTrajectorySummaryWriterTool(
        noDiagnostics=True,
        FilePath=f"{actsOutputTag}_track_summary_ckf1.root",
        writeMeasurements=False,
    )
    align_writer = _FakeCompFactory.RootAlignmentDerivativesWriterTool(
        writeAlignment=kwargs["alignmentWriter"],
        streamName=actsOutputTag,
    )

    fitter1 = _FakeCompFactory.KalmanFitterTool(
        name="fitterTool1",
        noDiagnostics=True,
        ActsLogging="INFO",
        SummaryWriter=kwargs["SummaryWriter"],
        StatesWriter=kwargs["StatesWriter"],
        SeedCovarianceScale=10,
        isMC=flags.Input.isMC,
        RootTrajectoryStatesWriterTool=states_writer1,
        RootTrajectorySummaryWriterTool=summary_writer1,
        CreateTrkTrackTool=_FakeCompFactory.CreateTrkTrackTool("CreateTrkTrackTool"),
    )

    ckf = _FakeCompFactory.CKF2(**kwargs)
    ckf.KalmanFitterTool1 = fitter1
    ckf.TrackSeed = track_seed
    ckf.CreateTrkTrackTool = _FakeCompFactory.CreateTrkTrackTool("CreateTrkTrackTool")
    ckf.RootSeedWriterTool = seed_writer
    ckf.RootTrajectoryStatesWriterTool = states_writer
    ckf.RootTrajectorySummaryWriterTool = summary_writer
    ckf.RootAlignmentDerivativesWriterTool = align_writer
    acc.addEventAlgo(ckf)
    return acc


class TestStage13GunZGuardrails(unittest.TestCase):
    def test_valid_clean_air_gaps(self) -> None:
        self.assertEqual(runner.default_gun_z_mm("3st"), -10.0)
        self.assertEqual(runner.default_gun_z_mm("4st"), -1915.0)
        self.assertEqual(runner.validate_gun_z_mm(-10.0, "3st"), -10.0)
        self.assertEqual(runner.validate_gun_z_mm(-1915.0, "4st"), -1915.0)
        self.assertEqual(runner.validate_gun_z_mm(-5.0, "3st"), -5.0)
        self.assertEqual(runner.validate_gun_z_mm(-1920.0, "4st"), -1920.0)
        self.assertEqual(runner.validate_gun_z_mm(-10.0, None), -10.0)
        self.assertEqual(runner.validate_gun_z_mm(-1915.0, None), -1915.0)

    def test_rejects_trigger_absorber_zone(self) -> None:
        for z_bad in (-65.0, -50.0, -42.15, -29.2, -20.0, -16.25):
            with self.subTest(z_bad=z_bad):
                with self.assertRaisesRegex(ValueError, "Trigger"):
                    runner.validate_gun_z_mm(z_bad, "3st")
                with self.assertRaisesRegex(ValueError, "Trigger"):
                    runner.validate_gun_z_mm(z_bad, None)

    def test_rejects_fasernu_absorber_zone(self) -> None:
        for z_bad in (-3163.0, -2500.0, -1950.0, -1945.68, -1935.0, -1925.68):
            with self.subTest(z_bad=z_bad):
                with self.assertRaisesRegex(ValueError, "FASERnu"):
                    runner.validate_gun_z_mm(z_bad, "4st")
                with self.assertRaisesRegex(ValueError, "FASERnu"):
                    runner.validate_gun_z_mm(z_bad, None)

    def test_rejects_boundaries_other_material_and_cross_mode(self) -> None:
        for z_bad in (0.0, 10.0, 47.4, -1907.55, -1860.15, -1600.0, -3990.0, float("nan"), float("inf")):
            with self.subTest(z_bad=z_bad):
                with self.assertRaises(ValueError):
                    runner.validate_gun_z_mm(z_bad, None)
        with self.assertRaises(ValueError):
            runner.validate_gun_z_mm(-10.0, "4st")
        with self.assertRaises(ValueError):
            runner.validate_gun_z_mm(-1915.0, "3st")


class TestStage13GunKinematics(unittest.TestCase):
    def test_build_gun_dict_exact_parameters(self) -> None:
        gun = runner.build_gun_dict(
            pdg=-13,
            p_gev=100.0,
            gun_z_mm=-10.0,
            seed=1300001,
            scan_mode="3st",
        )
        self.assertEqual(gun["Generator"], "SingleParticle")
        self.assertEqual(gun["pid"], -13)
        self.assertAlmostEqual(gun["energy"], math.hypot(100000.0, 105.6583755), places=9)
        self.assertEqual(gun["mass"], 105.6583755)
        self.assertEqual(gun["z"], -10.0)
        self.assertEqual(gun["radius"], -85.0)
        self.assertEqual(gun["ang_distr"], "EMThetaXY")
        self.assertEqual(gun["theta_x"], [-0.002, 0.002])
        self.assertEqual(gun["theta_y"], [-0.002, 0.002])
        self.assertTrue(gun["axialTiming"])
        self.assertEqual(gun["randomSeed"], 1300001)

    def test_build_gun_dict_rejects_bad_inputs(self) -> None:
        with self.assertRaises(ValueError):
            runner.build_gun_dict(pdg=11, p_gev=100.0, gun_z_mm=-10.0, seed=1)
        with self.assertRaises(ValueError):
            runner.build_gun_dict(pdg=13, p_gev=-5.0, gun_z_mm=-10.0, seed=1)
        with self.assertRaises(ValueError):
            runner.build_gun_dict(pdg=13, p_gev=100.0, gun_z_mm=-50.0, seed=1, scan_mode="3st")
        with self.assertRaises(ValueError):
            runner.build_gun_dict(pdg=13, p_gev=100.0, gun_z_mm=-10.0, seed=0)
        with self.assertRaises(ValueError):
            runner.build_gun_dict(pdg=13, p_gev=100.0, gun_z_mm=-10.0, seed=1, radius_mm=120.0)


class TestStage13ArmsPriorAndFrameGuards(unittest.TestCase):
    def test_exact_arm_sets_and_prior_values(self) -> None:
        # 3st rotated with prior ablation
        arms_3st_rot = runner.build_reco_arm_specs("rotated", "3st", include_prior_ablation=True)
        self.assertEqual(
            [a["arm_id"] for a in arms_3st_rot],
            ["rot_3st_fwd", "rot_3st_bwd", "rot_3st_fwd_prior100", "rot_3st_fwd_prior10k"],
        )
        by_id = {a["arm_id"]: a for a in arms_3st_rot}

        # Default rotated forward & backward
        for aid, exp_bwd, exp_prim in (("rot_3st_fwd", False, True), ("rot_3st_bwd", True, False)):
            a = by_id[aid]
            self.assertEqual(a["masked_layers"], [0, 1, 2, 3, 4, 5])
            self.assertEqual(a["backward"], exp_bwd)
            self.assertEqual(a["is_primary_hit_arm"], exp_prim)
            self.assertTrue(a["write_measurements"])
            self.assertTrue(a["use_native_defaults"])
            self.assertEqual(a["initial_variance_inflation"], [100, 100, 100, 100, 1000])
            self.assertEqual(a["seed_covariance_scale"], 10.0)
            self.assertEqual(a["effective_refit_diag_scale"], 100.0)
            cov = a["expected_seed_covariance"]
            self.assertAlmostEqual(cov["covLoc0"], 0.0361, places=12)
            self.assertAlmostEqual(cov["covLoc1"], 81.0, places=12)
            self.assertAlmostEqual(cov["covPhi"], 1.0e-6, places=15)
            self.assertAlmostEqual(cov["covTheta"], 8.41e-6, places=15)
            self.assertAlmostEqual(cov["covQOverP"], 1.0e-5, places=15)

        # prior100
        p100 = by_id["rot_3st_fwd_prior100"]
        self.assertFalse(p100["use_native_defaults"])
        self.assertEqual(p100["initial_variance_inflation"], [100, 100, 10000, 10000, 100000])
        self.assertEqual(p100["seed_covariance_scale"], 1000.0)
        self.assertEqual(p100["effective_refit_diag_scale"], 10000.0)
        self.assertAlmostEqual(p100["expected_seed_covariance"]["covLoc0"], 0.0361, places=12)
        self.assertAlmostEqual(p100["expected_seed_covariance"]["covLoc1"], 81.0, places=12)
        self.assertAlmostEqual(p100["expected_seed_covariance"]["covPhi"], 1.0e-4, places=15)
        self.assertAlmostEqual(p100["expected_seed_covariance"]["covTheta"], 8.41e-4, places=15)
        self.assertAlmostEqual(p100["expected_seed_covariance"]["covQOverP"], 1.0e-3, places=15)

        # prior10k
        p10k = by_id["rot_3st_fwd_prior10k"]
        self.assertFalse(p10k["use_native_defaults"])
        self.assertEqual(p10k["initial_variance_inflation"], [100, 100, 1000000, 1000000, 10000000])
        self.assertEqual(p10k["seed_covariance_scale"], 10000.0)
        self.assertEqual(p10k["effective_refit_diag_scale"], 100000.0)
        self.assertAlmostEqual(p10k["expected_seed_covariance"]["covPhi"], 1.0e-2, places=15)
        self.assertAlmostEqual(p10k["expected_seed_covariance"]["covTheta"], 8.41e-2, places=15)
        self.assertAlmostEqual(p10k["expected_seed_covariance"]["covQOverP"], 1.0e-1, places=15)

        # 3st unrotated
        arms_3st_unrot = runner.build_reco_arm_specs("unrotated", "3st")
        self.assertEqual([a["arm_id"] for a in arms_3st_unrot], ["unrot_3st_fwd"])
        self.assertAlmostEqual(
            arms_3st_unrot[0]["expected_seed_covariance"]["covPhi"],
            100.0 * (3.3e-2) ** 2,
            places=12,
        )

        # 4st rotated & unrotated
        arms_4st_rot = runner.build_reco_arm_specs("rotated", "4st")
        self.assertEqual(
            [a["arm_id"] for a in arms_4st_rot],
            ["rot_4st_fwd", "rot_4st_bwd", "rot_3st_fwd_paired"],
        )
        self.assertEqual(arms_4st_rot[0]["masked_layers"], [])
        self.assertEqual(arms_4st_rot[1]["masked_layers"], [])
        self.assertEqual(arms_4st_rot[2]["masked_layers"], [0, 1, 2, 3, 4, 5])
        self.assertTrue(arms_4st_rot[0]["is_primary_hit_arm"])

        arms_4st_unrot = runner.build_reco_arm_specs("unrotated", "4st")
        self.assertEqual([a["arm_id"] for a in arms_4st_unrot], ["unrot_4st_fwd"])
        self.assertEqual(arms_4st_unrot[0]["masked_layers"], [])

    def test_prior_ablation_rejected_on_invalid_modes(self) -> None:
        with self.assertRaises(ValueError):
            runner.build_reco_arm_specs("unrotated", "3st", include_prior_ablation=True)
        with self.assertRaises(ValueError):
            runner.build_reco_arm_specs("rotated", "4st", include_prior_ablation=True)

    def test_half_rotated_frame_material_guard(self) -> None:
        self.assertEqual(
            runner.resolve_frame_and_material("rotated"),
            (True, "RotatedInput"),
        )
        self.assertEqual(
            runner.resolve_frame_and_material("unrotated"),
            (False, runner.DEFAULT_UNROTATED_MATERIAL_SOURCE),
        )
        self.assertEqual(
            runner.resolve_frame_and_material(
                "unrotated", "/tmp/unrotated/material-maps-alma9.json"
            ),
            (False, "/tmp/unrotated/material-maps-alma9.json"),
        )
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            runner.resolve_frame_and_material("rotated", "Input")
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            runner.resolve_frame_and_material("rotated", runner.DEFAULT_UNROTATED_MATERIAL_SOURCE)
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            runner.resolve_frame_and_material(
                "rotated", "/tmp/unrotated/material-maps-alma9.json"
            )
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            runner.resolve_frame_and_material("unrotated", "RotatedInput")
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            runner.resolve_frame_and_material(
                "unrotated", "/some/path/material-maps-alma9-rotated-rowmajor.json.gz"
            )
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            runner.resolve_frame_and_material("unrotated", "/tmp/rotated/map.json")

    def test_frame_homogeneity_guard(self) -> None:
        rot_arm = runner.build_reco_arm_specs("rotated", "3st")[0]
        unrot_arm = runner.build_reco_arm_specs("unrotated", "3st")[0]
        self.assertTrue(runner.validate_frame_homogeneity([rot_arm]))
        self.assertFalse(runner.validate_frame_homogeneity([unrot_arm]))
        with self.assertRaisesRegex(ValueError, "Cannot mix rotated and unrotated"):
            runner.validate_frame_homogeneity([rot_arm, unrot_arm])
        with self.assertRaisesRegex(ValueError, "Duplicate arm_id"):
            runner.validate_frame_homogeneity([rot_arm, dict(rot_arm)])
        with self.assertRaises(ValueError):
            runner.validate_frame_homogeneity([])


class TestStage13FullScan200TasksAndSeeding(unittest.TestCase):
    def test_200_task_schedule_and_seed_collision_freedom(self) -> None:
        tasks = runner.build_full_scan_task_specs()
        self.assertEqual(len(tasks), 200)

        b1 = [t for t in tasks if t["batch"] == "S13-B1"]
        b2 = [t for t in tasks if t["batch"] == "S13-B2"]
        self.assertEqual(len(b1), 112)
        self.assertEqual(len(b2), 88)
        self.assertEqual(sum(t["events"] for t in b1), 39200)
        self.assertEqual(sum(t["events"] for t in b2), 30800)

        # Prior ablation on exact 32 tasks ({10, 100, 1000, 3500} GeV x 2 charges x 4 shards)
        prior_tasks = [t for t in tasks if t["include_prior_ablation"]]
        self.assertEqual(len(prior_tasks), 32)
        self.assertEqual({t["p_gev"] for t in prior_tasks}, {10.0, 100.0, 1000.0, 3500.0})
        self.assertTrue(all(t["scan_mode"] == "3st" for t in prior_tasks))

        # Strict uniqueness of task_index, shard_id, seed, and run_number across all 200 tasks
        self.assertEqual(len({t["task_index"] for t in tasks}), 200)
        self.assertEqual(len({t["shard_id"] for t in tasks}), 200)
        self.assertEqual(len({t["seed"] for t in tasks}), 200)
        self.assertEqual(len({t["run_number"] for t in tasks}), 200)

        # Determinism & air-gap validity of every single task
        tasks_repeat = runner.build_full_scan_task_specs()
        self.assertEqual(tasks, tasks_repeat)
        for t in tasks:
            self.assertEqual(t["seed"], 1300001 + t["task_index"] * 1009)
            self.assertEqual(t["run_number"], 1300000 + t["task_index"])
            self.assertEqual(
                runner.validate_gun_z_mm(t["gun_z_mm"], t["scan_mode"]),
                t["gun_z_mm"],
            )


class TestStage13MockedMultiArmMounting(unittest.TestCase):
    def test_isolated_cloning_dual_writers_and_prior_ablation(self) -> None:
        flags = _FakeFlags(geometry_rotation=True)
        acc = _FakeAcc()
        arms = runner.build_reco_arm_specs("rotated", "3st", include_prior_ablation=True)

        tool_names: list[str] = []
        file_paths: list[str] = []
        records: dict[str, dict] = {}

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            for spec in arms:
                arm_paths = runner.build_arm_output_paths(out_dir, spec["arm_id"])
                ckf_alg, rec = runner._configure_stage13_ckf_arm(
                    acc,
                    flags,
                    arm_spec=spec,
                    arm_paths=arm_paths,
                    ckf2_cfg_fn=_fake_tier3_ckf2_cfg,
                    comp_factory=_FakeCompFactory,
                )
                records[spec["arm_id"]] = rec

                # Collect ALL cloned private sub-tool names to assert 0 collisions
                fitter = ckf_alg.KalmanFitterTool1
                for sub in (
                    ckf_alg.TrackSeed,
                    ckf_alg.CreateTrkTrackTool,
                    fitter,
                    fitter.CreateTrkTrackTool,
                    fitter.RootTrajectorySummaryWriterTool,
                    fitter.RootTrajectoryStatesWriterTool,
                    ckf_alg.RootTrajectorySummaryWriterTool,
                    ckf_alg.RootTrajectoryStatesWriterTool,
                    ckf_alg.RootSeedWriterTool,
                    ckf_alg.RootAlignmentDerivativesWriterTool,
                ):
                    tool_names.append(sub.name)

                # Pre-refit writer enabled with writeMeasurements=True
                self.assertFalse(ckf_alg.RootTrajectorySummaryWriterTool.noDiagnostics)
                self.assertTrue(ckf_alg.RootTrajectorySummaryWriterTool.writeMeasurements)
                self.assertEqual(
                    ckf_alg.RootTrajectorySummaryWriterTool.FilePath,
                    str(out_dir / f"{spec['arm_id']}_ckf_summary.root"),
                )
                # Unused CKF writers disabled -> zero stray files in CWD
                self.assertTrue(ckf_alg.RootTrajectoryStatesWriterTool.noDiagnostics)
                self.assertTrue(ckf_alg.RootSeedWriterTool.noDiagnostics)
                self.assertFalse(ckf_alg.RootAlignmentDerivativesWriterTool.writeAlignment)

                # Post-refit KalmanFitterTool1 writer enabled cleanly without mutating ActsLogging
                self.assertFalse(fitter.noDiagnostics)
                self.assertEqual(fitter.ActsLogging, "INFO")
                self.assertTrue(fitter.SummaryWriter)
                self.assertFalse(fitter.StatesWriter)
                self.assertTrue(fitter.RootTrajectoryStatesWriterTool.noDiagnostics)
                self.assertFalse(fitter.RootTrajectorySummaryWriterTool.noDiagnostics)
                self.assertFalse(fitter.RootTrajectorySummaryWriterTool.writeMeasurements)
                self.assertEqual(
                    fitter.RootTrajectorySummaryWriterTool.FilePath,
                    str(out_dir / f"{spec['arm_id']}_ckf1_summary.root"),
                )

                file_paths.append(ckf_alg.RootTrajectorySummaryWriterTool.FilePath)
                file_paths.append(fitter.RootTrajectorySummaryWriterTool.FilePath)

        # 4 arms x 10 unique private sub-tools = 40 strictly distinct names
        self.assertEqual(len(tool_names), 40)
        self.assertEqual(len(set(tool_names)), 40)
        self.assertEqual(len(file_paths), 8)
        self.assertEqual(len(set(file_paths)), 8)

        # Verify applied SeedCovarianceScale & covPhi/covTheta/covQOverP
        self.assertEqual(records["rot_3st_fwd"]["SeedCovarianceScale"], 10.0)
        self.assertEqual(records["rot_3st_fwd_prior100"]["SeedCovarianceScale"], 1000.0)
        self.assertEqual(records["rot_3st_fwd_prior10k"]["SeedCovarianceScale"], 10000.0)
        self.assertAlmostEqual(records["rot_3st_fwd_prior100"]["seed_covariance"]["covPhi"], 1.0e-4, places=15)
        self.assertAlmostEqual(records["rot_3st_fwd_prior10k"]["seed_covariance"]["covQOverP"], 1.0e-1, places=15)

    def test_default_flags_assertion_and_primary_muon_selection(self) -> None:
        good_flags = _FakeFlags()
        snap = runner.assert_tier3_default_flags(good_flags)
        self.assertEqual(snap, runner.EXPECTED_TIER3_DEFAULT_FLAGS)

        with self.assertRaisesRegex(RuntimeError, "GeometryRotation"):
            runner.assert_tier3_default_flags(_FakeFlags(geometry_rotation=False))
        with self.assertRaisesRegex(RuntimeError, "SeedBFieldTesla"):
            runner.assert_tier3_default_flags(_FakeFlags(seed_b_field=0.55))
        with self.assertRaisesRegex(RuntimeError, "MISSING"):
            runner.assert_tier3_default_flags(_FakeFlags(missing={"FaserActs.UseLocalTangent"}))

        particles = [
            {"pdg": 11, "barcode": 200001, "z0_F": 40.0, "p0_GeV": 0.5},
            {"pdg": -13, "barcode": 1010001, "z0_F": 50.0, "p0_GeV": 99.8},
            {"pdg": -13, "barcode": 10001, "z0_F": -10.0, "p0_GeV": 100.0},
            {"pdg": 13, "barcode": 200005, "z0_F": 120.0, "p0_GeV": 1.2},
        ]
        prim = runner.select_primary_muon(particles)
        self.assertIsNotNone(prim)
        assert prim is not None
        self.assertEqual(prim["barcode"], 10001)
        self.assertEqual(prim["z0_F"], -10.0)

    def test_cli_arg_parser(self) -> None:
        parser = runner.build_arg_parser()
        ns_sim = parser.parse_args(
            [
                "simulate",
                "--scan-mode",
                "3st",
                "--p-gev",
                "100",
                "--pdg",
                "-13",
                "--events",
                "250",
                "--task-index",
                "0",
                "--output",
                "/tmp/hits.pool.root",
            ]
        )
        self.assertEqual(ns_sim.subcommand, "simulate")
        self.assertEqual(ns_sim.radius_mm, 85.0)
        self.assertEqual(ns_sim.theta_half_rad, 0.002)

        # Exact worker CLI invocation (passes --gun-z-mm without --scan-mode)
        ns_sim_worker = parser.parse_args(
            [
                "simulate",
                "--pdg",
                "-13",
                "--p-gev",
                "100",
                "--events",
                "250",
                "--seed",
                "1300001",
                "--run-number",
                "1300000",
                "--gun-z-mm",
                "-10.0",
                "--radius-mm",
                "85.0",
                "--theta-half-rad",
                "0.002",
                "--output",
                "/tmp/hits.pool.root",
                "--meta-json",
                "/tmp/sim_meta.json",
            ]
        )
        self.assertEqual(ns_sim_worker.subcommand, "simulate")
        self.assertIsNone(ns_sim_worker.scan_mode)
        self.assertEqual(ns_sim_worker.gun_z_mm, -10.0)
        self.assertEqual(ns_sim_worker.seed, 1300001)
        self.assertEqual(ns_sim_worker.run_number, 1300000)

        ns_rec = parser.parse_args(
            [
                "reconstruct",
                "--frame",
                "rotated",
                "--scan-mode",
                "3st",
                "--include-prior-ablation",
                "--input",
                "/tmp/rdo.pool.root",
                "--output-dir",
                "/tmp/reco",
                "--events",
                "250",
            ]
        )
        self.assertEqual(ns_rec.subcommand, "reconstruct")
        self.assertTrue(ns_rec.include_prior_ablation)

    def test_pyathena_alg_foreach_component_ordering(self) -> None:
        """Prevent PropSetterProxy `_descriptors` crash when PyAthena.Alg is registered."""
        sim_src = inspect.getsource(runner.cmd_simulate)
        sim_tree = ast.parse(sim_src)
        sim_foreach_lines = [
            node.lineno
            for node in ast.walk(sim_tree)
            if isinstance(node, ast.Attribute) and node.attr == "foreach_component"
        ]
        self.assertEqual(
            sim_foreach_lines,
            [],
            f"cmd_simulate must not call foreach_component (ParticleGun is PyAthena.Alg): {sim_foreach_lines}",
        )

        reco_src = inspect.getsource(runner.cmd_reconstruct)
        reco_tree = ast.parse(reco_src)
        reco_foreach_lines = [
            node.lineno
            for node in ast.walk(reco_tree)
            if isinstance(node, ast.Attribute) and node.attr == "foreach_component"
        ]
        truth_add_lines = [
            node.lineno
            for node in ast.walk(reco_tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "addEventAlgo"
            and node.args
            and isinstance(node.args[0], ast.Call)
            and isinstance(node.args[0].func, ast.Name)
            and node.args[0].func.id == "TruthGunExtractAlg"
        ]
        self.assertTrue(reco_foreach_lines, "Expected foreach_component calls in cmd_reconstruct")
        self.assertEqual(len(truth_add_lines), 1, "Expected TruthGunExtractAlg registration in cmd_reconstruct")
        self.assertGreater(
            truth_add_lines[0],
            max(reco_foreach_lines),
            "TruthGunExtractAlg (PyAthena.Alg) must be added strictly AFTER all foreach_component calls",
        )

    def test_hepmc_unconditional_mev_to_gev_conversion(self) -> None:
        """Verify EvgenAlg/ParticleGun GenEvent with momentum_unit()==1 (GEV) still converts MeV -> GeV."""

        class _Vec:
            def __init__(self, x: float, y: float, z: float) -> None:
                self._x, self._y, self._z = x, y, z

            def px(self) -> float:
                return self._x

            def py(self) -> float:
                return self._y

            def pz(self) -> float:
                return self._z

            def x(self) -> float:
                return self._x

            def y(self) -> float:
                return self._y

            def z(self) -> float:
                return self._z

        class _Vtx:
            def __init__(self, x: float, y: float, z: float) -> None:
                self._pos = _Vec(x, y, z)

            def position(self) -> _Vec:
                return self._pos

        class _Part:
            def __init__(self, pdg: int, bc: int, mom: tuple[float, float, float], pos: tuple[float, float, float]) -> None:
                self._pdg = pdg
                self._bc = bc
                self._mom = _Vec(*mom)
                self._vtx = _Vtx(*pos)

            def pdg_id(self) -> int:
                return self._pdg

            def barcode(self) -> int:
                return self._bc

            def momentum(self) -> _Vec:
                return self._mom

            def production_vertex(self) -> _Vtx:
                return self._vtx

        class _FakeEvgenGenEvent:
            # Mirrors HepMC3::GenEvent() default Units::GEV == 1 with numerical MeV momenta!
            def momentum_unit(self) -> int:
                return 1

            def length_unit(self) -> int:
                return 0

            def particles(self) -> list[_Part]:
                return [
                    _Part(-13, 1010001, (105.0, -210.0, 99800.0), (12.6, -7.7, 50.0)),
                    _Part(-13, 10001, (100.0, -200.0, 100000.0), (12.5, -7.5, -10.0)),
                    _Part(11, 200001, (5.0, 5.0, 500.0), (12.6, -7.6, 15.0)),
                ]

        ev = _FakeEvgenGenEvent()
        self.assertEqual(runner._hepmc_scales(ev), (1.0e-3, 1.0))

        rec = runner.extract_truth_gun_record(ev, source_entry=7, event_nr=8)
        self.assertEqual(rec["source_entry"], 7)
        self.assertEqual(rec["event_nr"], 8)
        self.assertEqual(rec["pdg"], -13)
        self.assertEqual(rec["charge"], 1)
        self.assertEqual(rec["barcode"], 10001)
        self.assertAlmostEqual(rec["x0_F"], 12.5, places=12)
        self.assertAlmostEqual(rec["y0_F"], -7.5, places=12)
        self.assertAlmostEqual(rec["z0_F"], -10.0, places=12)
        self.assertAlmostEqual(rec["px0_GeV"], 0.1, places=12)
        self.assertAlmostEqual(rec["py0_GeV"], -0.2, places=12)
        self.assertAlmostEqual(rec["pz0_GeV"], 100.0, places=12)
        self.assertAlmostEqual(rec["p0_GeV"], math.hypot(0.1, -0.2, 100.0), places=12)
        self.assertAlmostEqual(rec["tx0_F"], 0.001, places=12)
        self.assertAlmostEqual(rec["ty0_F"], -0.002, places=12)

    def test_isolated_cloning_unrotated_and_4st_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)

            # 1. Unrotated 3-station baseline (`covPhi = 0.1089`)
            flags_unrot = _FakeFlags(geometry_rotation=False)
            acc_unrot_3st = _FakeAcc()
            arms_unrot_3st = runner.build_reco_arm_specs("unrotated", "3st")
            self.assertEqual(len(arms_unrot_3st), 1)
            arm_paths = runner.build_arm_output_paths(out_dir, arms_unrot_3st[0]["arm_id"])
            ckf_u3, rec_u3 = runner._configure_stage13_ckf_arm(
                acc_unrot_3st,
                flags_unrot,
                arm_spec=arms_unrot_3st[0],
                arm_paths=arm_paths,
                ckf2_cfg_fn=_fake_tier3_ckf2_cfg,
                comp_factory=_FakeCompFactory,
            )
            self.assertAlmostEqual(rec_u3["seed_covariance"]["covPhi"], 0.1089, places=12)
            self.assertEqual(rec_u3["SeedCovarianceScale"], 10.0)
            self.assertEqual(ckf_u3.maskedLayers, [0, 1, 2, 3, 4, 5])
            self.assertFalse(ckf_u3.BackwardPropagation)

            # 2. Rotated 4-station pass (`rot_4st_fwd`, `rot_4st_bwd`, `rot_3st_fwd_paired`)
            flags_rot = _FakeFlags(geometry_rotation=True)
            acc_rot_4st = _FakeAcc()
            arms_rot_4st = runner.build_reco_arm_specs("rotated", "4st")
            tool_names: list[str] = []
            recs_4st: dict[str, dict] = {}
            for spec in arms_rot_4st:
                paths = runner.build_arm_output_paths(out_dir, spec["arm_id"])
                ckf_alg, rec = runner._configure_stage13_ckf_arm(
                    acc_rot_4st,
                    flags_rot,
                    arm_spec=spec,
                    arm_paths=paths,
                    ckf2_cfg_fn=_fake_tier3_ckf2_cfg,
                    comp_factory=_FakeCompFactory,
                )
                recs_4st[spec["arm_id"]] = rec
                fitter = ckf_alg.KalmanFitterTool1
                for sub in (
                    ckf_alg.TrackSeed,
                    ckf_alg.CreateTrkTrackTool,
                    fitter,
                    fitter.CreateTrkTrackTool,
                    fitter.RootTrajectorySummaryWriterTool,
                    fitter.RootTrajectoryStatesWriterTool,
                    ckf_alg.RootTrajectorySummaryWriterTool,
                    ckf_alg.RootTrajectoryStatesWriterTool,
                    ckf_alg.RootSeedWriterTool,
                    ckf_alg.RootAlignmentDerivativesWriterTool,
                ):
                    tool_names.append(sub.name)
            self.assertEqual(len(tool_names), 30)
            self.assertEqual(len(set(tool_names)), 30)
            self.assertEqual(recs_4st["rot_4st_fwd"]["masked_layers"], [])
            self.assertFalse(recs_4st["rot_4st_fwd"]["backward"])
            self.assertEqual(recs_4st["rot_4st_bwd"]["masked_layers"], [])
            self.assertTrue(recs_4st["rot_4st_bwd"]["backward"])
            self.assertEqual(recs_4st["rot_3st_fwd_paired"]["masked_layers"], [0, 1, 2, 3, 4, 5])
            self.assertFalse(recs_4st["rot_3st_fwd_paired"]["backward"])

            # 3. Unrotated 4-station pass (`unrot_4st_fwd`)
            acc_unrot_4st = _FakeAcc()
            arms_unrot_4st = runner.build_reco_arm_specs("unrotated", "4st")
            paths_u4 = runner.build_arm_output_paths(out_dir, arms_unrot_4st[0]["arm_id"])
            ckf_u4, rec_u4 = runner._configure_stage13_ckf_arm(
                acc_unrot_4st,
                flags_unrot,
                arm_spec=arms_unrot_4st[0],
                arm_paths=paths_u4,
                ckf2_cfg_fn=_fake_tier3_ckf2_cfg,
                comp_factory=_FakeCompFactory,
            )
            self.assertEqual(ckf_u4.maskedLayers, [])
            self.assertAlmostEqual(rec_u4["seed_covariance"]["covPhi"], 0.1089, places=12)
            self.assertEqual(rec_u4["SeedCovarianceScale"], 10.0)


if __name__ == "__main__":
    unittest.main()
