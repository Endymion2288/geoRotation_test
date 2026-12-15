#!/usr/bin/env python3
"""Unit tests for Stage 16 Private Gun Runner, Worker Guardrails & HTCondor Submitter."""

from __future__ import annotations

import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import configs.stage16_gun_runner as gun_runner
import scripts.submit_stage16_gun as sub_mod


FAKE_CONDOR_STATUS = "\n".join(
    [
        "bigbird20.cern.ch bigbird20.cern.ch 0 0 10000",
        "bigbird21.cern.ch bigbird21.cern.ch 0 0 10000",
        "bigbird10.cern.ch bigbird10.cern.ch 100 5 10000",
        "bigbird11.cern.ch bigbird11.cern.ch 120 10 10000",
        "bigbird13.cern.ch bigbird13.cern.ch 180 15 10000",
        "bigbird17.cern.ch bigbird17.cern.ch 210 20 10000",
        "bigbird18.cern.ch bigbird18.cern.ch 260 25 10000",
        "bigbird19.cern.ch bigbird19.cern.ch 310 30 10000",
    ]
)


def _mock_check_output(cmd, text=True, **kwargs):
    if cmd[0] == "condor_status":
        return FAKE_CONDOR_STATUS
    if cmd[0] == "condor_q":
        schedd = cmd[2]
        return f"Total for query on {schedd}: 0 jobs; 0 completed, 0 removed, 0 idle, 0 running\n"
    raise AssertionError(f"Unexpected subprocess call: {cmd!r}")


class _FakeMom:
    def __init__(self, px: float, py: float, pz: float):
        self._px = px
        self._py = py
        self._pz = pz

    def px(self) -> float:
        return self._px

    def py(self) -> float:
        return self._py

    def pz(self) -> float:
        return self._pz


class _FakePos:
    def __init__(self, x: float, y: float, z: float):
        self._x = x
        self._y = y
        self._z = z

    def x(self) -> float:
        return self._x

    def y(self) -> float:
        return self._y

    def z(self) -> float:
        return self._z


class _FakeVertex:
    def __init__(self, x: float, y: float, z: float):
        self._pos = _FakePos(x, y, z)

    def position(self) -> _FakePos:
        return self._pos


class _FakeParticle:
    def __init__(
        self,
        *,
        pdg: int,
        barcode: int,
        px_mev: float,
        py_mev: float,
        pz_mev: float,
        x_mm: float = 0.0,
        y_mm: float = 0.0,
        z_mm: float = -10.0,
    ):
        self._pdg = pdg
        self._bc = barcode
        self._mom = _FakeMom(px_mev, py_mev, pz_mev)
        self._vtx = _FakeVertex(x_mm, y_mm, z_mm)

    def pdg_id(self) -> int:
        return self._pdg

    def barcode(self) -> int:
        return self._bc

    def momentum(self) -> _FakeMom:
        return self._mom

    def production_vertex(self) -> _FakeVertex:
        return self._vtx


class _FakeGenEvent:
    def __init__(self, particles: list[_FakeParticle]):
        self._particles = particles

    def particles(self) -> list[_FakeParticle]:
        return self._particles


class TestStage16GunRunner(unittest.TestCase):
    def test_pdg_masses_and_gun_dict_kinematics(self) -> None:
        self.assertAlmostEqual(gun_runner.pdg_to_mass_mev(-13), 105.6583755, places=7)
        self.assertAlmostEqual(gun_runner.pdg_to_mass_mev(13), 105.6583755, places=7)
        self.assertAlmostEqual(gun_runner.pdg_to_mass_mev(-11), 0.51099895, places=8)
        self.assertAlmostEqual(gun_runner.pdg_to_mass_mev(11), 0.51099895, places=8)
        with self.assertRaises(ValueError):
            gun_runner.pdg_to_mass_mev(211)

        g_mu = gun_runner.build_gun_dict(
            pdg=-13, p_gev=100.0, gun_z_mm=-10.0, seed=1600001, scan_mode="3st"
        )
        self.assertEqual(g_mu["pid"], -13)
        self.assertAlmostEqual(g_mu["mass"], gun_runner.MUON_MASS_MEV, places=7)
        self.assertAlmostEqual(
            g_mu["energy"], math.hypot(100_000.0, gun_runner.MUON_MASS_MEV), places=6
        )
        self.assertEqual(g_mu["z"], -10.0)
        self.assertEqual(g_mu["radius"], -85.0)
        self.assertEqual(g_mu["ang_distr"], "EMThetaXY")

        g_e = gun_runner.build_gun_dict(
            pdg=11, p_gev=10.0, gun_z_mm=-1915.0, seed=1601010, scan_mode="4st"
        )
        self.assertEqual(g_e["pid"], 11)
        self.assertAlmostEqual(g_e["mass"], gun_runner.ELECTRON_MASS_MEV, places=8)
        self.assertAlmostEqual(
            g_e["energy"], math.hypot(10_000.0, gun_runner.ELECTRON_MASS_MEV), places=6
        )
        self.assertEqual(g_e["z"], -1915.0)

        # Reject absorber zones
        with self.assertRaises(ValueError):
            gun_runner.validate_gun_z_mm(-30.0, scan_mode="3st")
        with self.assertRaises(ValueError):
            gun_runner.validate_gun_z_mm(-2000.0, scan_mode="4st")

    def test_extract_truth_gun_record_strict_primary_barcode_and_species(self) -> None:
        # Electron gun event with pair-conversion secondary e+/e- (bc >= 200000) + primary e- (bc=10001)
        ev_e = _FakeGenEvent(
            [
                _FakeParticle(pdg=-11, barcode=200005, px_mev=10.0, py_mev=-5.0, pz_mev=5000.0),
                _FakeParticle(pdg=11, barcode=200006, px_mev=-10.0, py_mev=5.0, pz_mev=4500.0),
                _FakeParticle(pdg=11, barcode=10001, px_mev=50.0, py_mev=-100.0, pz_mev=100000.0, x_mm=12.0, y_mm=-3.0, z_mm=-10.0),
                _FakeParticle(pdg=11, barcode=1010001, px_mev=40.0, py_mev=-90.0, pz_mev=80000.0),
            ]
        )
        rec_e = gun_runner.extract_truth_gun_record(
            ev_e, source_entry=7, event_nr=8, expected_abs_pdg=11
        )
        self.assertEqual(rec_e["pdg"], 11)
        self.assertEqual(rec_e["charge"], -1)
        self.assertEqual(rec_e["barcode"], 10001)
        self.assertAlmostEqual(rec_e["p0_GeV"], math.sqrt(0.05**2 + 0.1**2 + 100.0**2), places=6)
        self.assertAlmostEqual(rec_e["tx0_F"], 0.05 / 100.0, places=8)
        self.assertAlmostEqual(rec_e["ty0_F"], -0.10 / 100.0, places=8)
        self.assertEqual(rec_e["x0_F"], 12.0)

        # If ONLY secondary e+/e- with bc >= 200000 exist, MUST NOT select them!
        ev_sec_only = _FakeGenEvent(
            [
                _FakeParticle(pdg=11, barcode=200001, px_mev=0.0, py_mev=0.0, pz_mev=50000.0),
                _FakeParticle(pdg=-11, barcode=200002, px_mev=0.0, py_mev=0.0, pz_mev=50000.0),
                _FakeParticle(pdg=-13, barcode=0, px_mev=0.0, py_mev=0.0, pz_mev=100000.0),
            ]
        )
        rec_none = gun_runner.extract_truth_gun_record(
            ev_sec_only, source_entry=0, event_nr=1, expected_abs_pdg=11
        )
        self.assertEqual(rec_none["barcode"], 0)
        self.assertEqual(rec_none["pdg"], 0)
        self.assertIsNone(rec_none["p0_GeV"])

        # Muon gun with delta-ray/pair electron bc < 200000 must still pick muon when expected_abs_pdg=13
        ev_mu = _FakeGenEvent(
            [
                _FakeParticle(pdg=11, barcode=2, px_mev=0.0, py_mev=0.0, pz_mev=1000.0),
                _FakeParticle(pdg=-13, barcode=10001, px_mev=0.0, py_mev=0.0, pz_mev=25000.0, z_mm=-1915.0),
            ]
        )
        rec_mu = gun_runner.extract_truth_gun_record(
            ev_mu, source_entry=3, event_nr=4, expected_abs_pdg=13
        )
        self.assertEqual(rec_mu["pdg"], -13)
        self.assertEqual(rec_mu["charge"], 1)
        self.assertEqual(rec_mu["barcode"], 10001)
        self.assertAlmostEqual(rec_mu["p0_GeV"], 25.0, places=6)

    def test_frames_arms_material_and_anti_contamination(self) -> None:
        self.assertEqual(
            [s["arm_id"] for s in gun_runner.build_reco_arm_specs("rotated", "3st")],
            ["rot_3st_fwd", "rot_3st_bwd"],
        )
        self.assertEqual(
            [s["arm_id"] for s in gun_runner.build_reco_arm_specs("rotated", "4st")],
            ["rot_4st_fwd", "rot_4st_bwd"],
        )
        self.assertEqual(
            [s["arm_id"] for s in gun_runner.build_reco_arm_specs("unrotated", "3st")],
            ["unrot_3st_fwd", "unrot_3st_bwd"],
        )
        self.assertEqual(
            [s["arm_id"] for s in gun_runner.build_reco_arm_specs("unrotated", "4st")],
            ["unrot_4st_fwd", "unrot_4st_bwd"],
        )
        self.assertEqual(
            [s["arm_id"] for s in gun_runner.build_reco_arm_specs("official_master", "3st")],
            ["master_3st_fwd", "master_3st_bwd"],
        )
        # official_master MUST refuse 4st
        with self.assertRaises(ValueError):
            gun_runner.build_reco_arm_specs("official_master", "4st")
        with self.assertRaises(ValueError):
            gun_runner.resolve_frame_and_material("official_master", "4st")

        # Material map resolution checks
        gun_runner.verify_effective_material_map_resolution(
            frame="rotated",
            resolved_material_map="/tmp/faser_rotated_material_x/material-maps-fasernu04-complete-rotated-rowmajor.json",
            material_source="RotatedInput",
        )
        gun_runner.verify_effective_material_map_resolution(
            frame="unrotated",
            resolved_material_map="/tmp/faser_rotated_material_x/material-maps-fasernu04-complete.json",
            material_source="UnrotatedInput",
        )
        with self.assertRaises(RuntimeError):
            gun_runner.verify_effective_material_map_resolution(
                frame="unrotated",
                resolved_material_map="/tmp/material-maps-fasernu04-complete-rotated-rowmajor.json",
                material_source="UnrotatedInput",
            )
        gun_runner.verify_effective_material_map_resolution(
            frame="official_master",
            resolved_material_map="/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json",
            material_source=gun_runner.OFFICIAL_MASTER_MATERIAL_SOURCE,
        )

        # Anti-contamination check on official_master
        gun_runner.assert_official_master_uncontaminated(
            env={"LD_LIBRARY_PATH": "/eos/.../base_9efc808c/run/lib", "PYTHONPATH": "/eos/.../base_9efc808c/run/python"},
            loaded_libs=["/eos/.../base_9efc808c/run/lib/libFaserActsGeometry.so"],
        )
        for bad_tok in ("feat_georotation", "exp_stage15", "exp_stage16"):
            with self.assertRaises(RuntimeError):
                gun_runner.assert_official_master_uncontaminated(
                    env={"LD_LIBRARY_PATH": f"/eos/.../{bad_tok}/run/lib"},
                )

    def test_seed_covariance_scale_and_master_empty_truth_collection(self) -> None:
        # P1-1: arm_spec carries strict 10.0 only for official_master, None for overlay
        rot_specs = gun_runner.build_reco_arm_specs("rotated", "3st")
        unrot_specs = gun_runner.build_reco_arm_specs("unrotated", "3st")
        master_specs = gun_runner.build_reco_arm_specs("official_master", "3st")
        for s in rot_specs + unrot_specs:
            self.assertIsNone(s["seed_covariance_scale"])
        for s in master_specs:
            self.assertEqual(s["seed_covariance_scale"], 10.0)

        # Build lightweight Gaudi/CompFactory fakes to test _configure_* functions directly
        class _FakeTool:
            def __init__(self, name: str, **attrs):
                self.name = name
                for k, v in attrs.items():
                    setattr(self, k, v)

            def clone(self, new_name: str):
                copy_attrs = {k: v for k, v in self.__dict__.items() if k != "name"}
                return _FakeTool(new_name, **copy_attrs)

        class _FakeAcc:
            def __init__(self, alg=None):
                self._alg = alg
                self.merged = []

            def getEventAlgo(self, _name: str):
                return self._alg

            def merge(self, other):
                self.merged.append(other)

        class _FakeCompFactory:
            CircleFitTrackSeedTool = _FakeTool
            CreateTrkTrackTool = _FakeTool
            KalmanFitterTool = _FakeTool
            RootTrajectorySummaryWriterTool = _FakeTool
            RootTrajectoryStatesWriterTool = _FakeTool
            RootSeedWriterTool = _FakeTool
            RootAlignmentDerivativesWriterTool = _FakeTool

        class _FakeFlags:
            class FaserActs:
                SeedBField4StTesla = gun_runner.EXPECTED_SEED_BFIELD_4ST_TESLA

        def _make_overlay_alg(spec, scale_val):
            cov = spec["expected_seed_covariance"]
            seed_tool = _FakeTool(
                "TrackSeed",
                covLoc0=cov["covLoc0"],
                covLoc1=cov["covLoc1"],
                covPhi=cov["covPhi"],
                covTheta=cov["covTheta"],
                covQOverP=cov["covQOverP"],
                std_cluster=gun_runner.DEFAULT_STD_CLUSTER_MM,
                SeedBFieldTesla=gun_runner.EXPECTED_TIER3_DEFAULT_FLAGS["FaserActs.SeedBFieldTesla"],
                SeedBField4StTesla=gun_runner.EXPECTED_SEED_BFIELD_4ST_TESLA,
                UseLocalTangent=True,
                FixGetYNaN=True,
            )
            fitter = _FakeTool(
                "KalmanFitterTool1",
                SeedCovarianceScale=scale_val,
                StripIFTInRefit=False,
                CreateTrkTrackTool=_FakeTool("CreateTrkTrackTool"),
                RootTrajectorySummaryWriterTool=_FakeTool("RefitSummary"),
                RootTrajectoryStatesWriterTool=_FakeTool("RefitStates"),
            )
            return _FakeTool(
                f"CKF2_{spec['arm_id']}",
                TrackSeed=seed_tool,
                CreateTrkTrackTool=_FakeTool("CreateTrkTrackTool"),
                KalmanFitterTool1=fitter,
                RootTrajectorySummaryWriterTool=_FakeTool("Summary"),
                RootTrajectoryStatesWriterTool=_FakeTool("States"),
                RootSeedWriterTool=_FakeTool("Seed"),
                IsolateCandidateSmoothing=True,
            )

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            # Overlay arm accepts SeedCovarianceScale=1.0 and logs actual value
            ov_spec = rot_specs[0]
            ov_paths = gun_runner.build_arm_output_paths(out_dir, ov_spec["arm_id"])
            ov_alg, ov_rec = gun_runner._configure_stage16_overlay_ckf_arm(
                _FakeAcc(),
                _FakeFlags(),
                arm_spec=ov_spec,
                arm_paths=ov_paths,
                ckf2_cfg_fn=lambda _f, **_kw: _FakeAcc(_make_overlay_alg(ov_spec, 1.0)),
                comp_factory=_FakeCompFactory,
            )
            self.assertEqual(ov_rec["SeedCovarianceScale"], 1.0)
            self.assertNotIn("summary_writer_mc_event_collection", ov_rec)
            self.assertNotEqual(
                getattr(ov_alg.RootTrajectorySummaryWriterTool, "McEventCollection", None),
                gun_runner.OFFICIAL_MASTER_EMPTY_TRUTH_KEY,
            )
            self.assertNotEqual(
                getattr(
                    ov_alg.KalmanFitterTool1.RootTrajectorySummaryWriterTool,
                    "McEventCollection",
                    None,
                ),
                gun_runner.OFFICIAL_MASTER_EMPTY_TRUTH_KEY,
            )

            # Overlay arm rejects <= 0 or NaN SeedCovarianceScale
            for bad_scale in (0.0, -5.0, float("nan"), float("inf")):
                with self.assertRaises(RuntimeError):
                    gun_runner._configure_stage16_overlay_ckf_arm(
                        _FakeAcc(),
                        _FakeFlags(),
                        arm_spec=ov_spec,
                        arm_paths=ov_paths,
                        ckf2_cfg_fn=lambda _f, _bs=bad_scale, **_kw: _FakeAcc(
                            _make_overlay_alg(ov_spec, _bs)
                        ),
                        comp_factory=_FakeCompFactory,
                    )

            # Official master sets McEventCollection="S16EmptyTruthEvent" on both writers
            # and strictly asserts SeedCovarianceScale == 10.0
            m_spec = master_specs[0]
            m_paths = gun_runner.build_arm_output_paths(out_dir, m_spec["arm_id"])
            m_alg, m_rec = gun_runner._configure_official_master_ckf_arm(
                _FakeAcc(),
                _FakeFlags(),
                arm_spec=m_spec,
                arm_paths=m_paths,
                ckf2_cfg_fn=lambda _f, **_kw: _FakeAcc(_make_overlay_alg(m_spec, 10.0)),
                comp_factory=_FakeCompFactory,
            )
            self.assertEqual(m_rec["SeedCovarianceScale"], 10.0)
            self.assertEqual(
                m_alg.RootTrajectorySummaryWriterTool.McEventCollection,
                gun_runner.OFFICIAL_MASTER_EMPTY_TRUTH_KEY,
            )
            self.assertEqual(
                m_alg.KalmanFitterTool1.RootTrajectorySummaryWriterTool.McEventCollection,
                gun_runner.OFFICIAL_MASTER_EMPTY_TRUTH_KEY,
            )
            with self.assertRaises(RuntimeError):
                gun_runner._configure_official_master_ckf_arm(
                    _FakeAcc(),
                    _FakeFlags(),
                    arm_spec=m_spec,
                    arm_paths=m_paths,
                    ckf2_cfg_fn=lambda _f, **_kw: _FakeAcc(_make_overlay_alg(m_spec, 1.0)),
                    comp_factory=_FakeCompFactory,
                )


class TestStage16GunSubmitter(unittest.TestCase):
    def test_exact_job_counts_event_totals_charge_balance_and_zero_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            t_canary = sub_mod.build_gun_canary_tasks(results_root=root)
            t_mu3 = sub_mod.build_gun_mu_3st_tasks(results_root=root)
            t_mu4 = sub_mod.build_gun_mu_4st_tasks(results_root=root)
            t_e3 = sub_mod.build_gun_e_3st_tasks(results_root=root)

            # 1. Exact job counts & event totals (#547 §4 + canary walltime tuning #608)
            self.assertEqual(len(t_canary), 5)
            self.assertEqual(sum(t["n_events"] for t in t_canary), 3_700)

            pb_jobs = [t for t in t_canary if t["scan_mode"] == "4st" and t["species"] == "electron"]
            self.assertEqual(len(pb_jobs), 2)
            self.assertEqual(sum(t["n_events"] for t in pb_jobs), 1_300)
            self.assertEqual({t["pdg"] for t in pb_jobs}, {11, -11})
            for t in pb_jobs:
                self.assertEqual(t["beam_p_grid_GeV"], [10.0, 100.0, 1000.0, 3500.0])
                self.assertEqual([sc["n_events"] for sc in t["subchunks"]], [300, 200, 100, 50])
                self.assertEqual(t["n_events"], 650)
                self.assertFalse(t["run_official_master"])
                self.assertEqual(t["arms"], list(sub_mod.ARMS_4ST))

            self.assertEqual(len(t_mu3), 160)
            self.assertEqual(sum(t["n_events"] for t in t_mu3), 392_000)

            self.assertEqual(len(t_mu4), 172)
            self.assertEqual(sum(t["n_events"] for t in t_mu4), 434_000)

            self.assertEqual(len(t_e3), 364)
            self.assertEqual(sum(t["n_events"] for t in t_e3), 392_000)

            # 2. Exact per-energy counts & 50/50 charge balance on all production batches
            for batch_tasks, expected_pdgs, low_p_42k in (
                (t_mu3, (-13, 13), set()),
                (t_mu4, (-13, 13), {10, 15, 25}),
                (t_e3, (-11, 11), set()),
            ):
                by_eq: dict[tuple[int, int], int] = {}
                for t in batch_tasks:
                    self.assertEqual(t["cpus"], 4)
                    self.assertEqual(t["n_subchunks"], 4)
                    p_int = int(round(t["beam_p_GeV"]))
                    by_eq[(p_int, t["pdg"])] = by_eq.get((p_int, t["pdg"]), 0) + t["n_events"]
                for p_gev in sub_mod.ENERGIES_STAGE16_GEV:
                    p_int = int(round(p_gev))
                    exp_per_q = 21_000 if p_int in low_p_42k else 14_000
                    for pdg in expected_pdgs:
                        self.assertEqual(
                            by_eq[(p_int, pdg)],
                            exp_per_q,
                            f"Mismatch for p={p_int} GeV, pdg={pdg}",
                        )

            # 3. 4ST muons MUST NEVER enable official_master; 3ST batches MUST enable it
            for t in t_mu4:
                self.assertFalse(t["run_official_master"])
                self.assertEqual(t["arms"], list(sub_mod.ARMS_4ST))
            for t in t_mu3 + t_e3:
                self.assertTrue(t["run_official_master"])
                self.assertEqual(t["arms"], list(sub_mod.ARMS_3ST))

            # 4. ZERO seed, run_number, global_sub_idx, task_id, output_dir collisions across ALL 4 batches
            all_tasks = t_canary + t_mu3 + t_mu4 + t_e3
            sub_mod.assert_unique_gun_tasks(all_tasks)
            all_seeds = [sc["seed"] for t in all_tasks for sc in t["subchunks"]]
            all_runs = [sc["run_number"] for t in all_tasks for sc in t["subchunks"]]
            self.assertEqual(len(all_seeds), (5 + 160 + 172 + 364) * 4)
            self.assertEqual(len(set(all_seeds)), len(all_seeds))
            self.assertEqual(len(set(all_runs)), len(all_runs))
            # Disjoint from S13/S14/S15 seed arithmetic progressions
            for base_old in (1300001, 1400001, 1500001):
                self.assertNotEqual((sub_mod.STAGE16_SEED_BASE - base_old) % 1009, 0)

    def test_hard_exclude_bigbird20_and_21(self) -> None:
        self.assertTrue(sub_mod.is_hard_excluded_schedd("bigbird20.cern.ch"))
        self.assertTrue(sub_mod.is_hard_excluded_schedd("bigbird21.cern.ch"))
        self.assertTrue(sub_mod.is_hard_excluded_schedd("bigbird20"))
        self.assertTrue(sub_mod.is_hard_excluded_schedd("bigbird21"))
        self.assertFalse(sub_mod.is_hard_excluded_schedd("bigbird10.cern.ch"))

        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"
            for bad_schedd in ("bigbird20.cern.ch", "bigbird21.cern.ch", "bigbird20", "bigbird21"):
                with self.assertRaises(RuntimeError):
                    sub_mod.main(
                        [
                            "--batch",
                            "gun_canary",
                            "--dry-run",
                            "--allow-unbuilt",
                            "--schedd",
                            bad_schedd,
                            "--results-root",
                            str(res_root),
                            "--afs-submit-root",
                            str(afs_root),
                        ]
                    )

    @mock.patch("subprocess.check_output", side_effect=_mock_check_output)
    def test_dry_run_afs_only_sub_sizing_and_multi_schedd_spread(self, _mock_co) -> None:
        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"

            # gun_canary dry-run
            rc = sub_mod.main(
                [
                    "--batch",
                    "gun_canary",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            c_manifest = json.loads((res_root / "condor_manifest_gun_canary.json").read_text())
            self.assertEqual(c_manifest["total_jobs"], 5)
            self.assertEqual(c_manifest["total_events"], 3_700)
            self.assertEqual(c_manifest["schedds"], ["bigbird10.cern.ch"])
            self.assertNotIn("bigbird20.cern.ch", c_manifest["schedds"])
            self.assertNotIn("bigbird21.cern.ch", c_manifest["schedds"])

            c_sub = Path(c_manifest["batches"][0]["submit_file"]).read_text()
            self.assertNotIn("/eos/", c_sub)
            self.assertIn("should_transfer_files = NO", c_sub)
            self.assertIn("getenv = False", c_sub)
            self.assertIn("request_cpus = 4", c_sub)
            self.assertIn("request_memory = 8000", c_sub)
            self.assertIn("request_disk = 24GB", c_sub)
            self.assertIn('+WantOS = "el9"', c_sub)
            self.assertIn('+JobFlavour = "workday"', c_sub)
            self.assertIn("queue 5", c_sub)

            # gun_mu_3st dry-run spread across 4 schedds (default: longlunch)
            rc = sub_mod.main(
                [
                    "--batch",
                    "gun_mu_3st",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            m3 = json.loads((res_root / "condor_manifest_gun_mu_3st.json").read_text())
            self.assertEqual(m3["total_jobs"], 160)
            self.assertEqual(m3["total_events"], 392_000)
            self.assertEqual([b["n_jobs"] for b in m3["batches"]], [40, 40, 40, 40])
            for b in m3["batches"]:
                sub_txt = Path(b["submit_file"]).read_text()
                self.assertNotIn("/eos/", sub_txt)
                self.assertIn('+JobFlavour = "longlunch"', sub_txt)
                self.assertIn("queue 40", sub_txt)

            # gun_mu_4st dry-run spread across 4 schedds (default: workday)
            rc = sub_mod.main(
                [
                    "--batch",
                    "gun_mu_4st",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            m4 = json.loads((res_root / "condor_manifest_gun_mu_4st.json").read_text())
            self.assertEqual(m4["total_jobs"], 172)
            self.assertEqual(m4["total_events"], 434_000)
            self.assertEqual(
                m4["schedds"],
                [
                    "bigbird10.cern.ch",
                    "bigbird11.cern.ch",
                    "bigbird13.cern.ch",
                    "bigbird17.cern.ch",
                ],
            )
            self.assertEqual([b["n_jobs"] for b in m4["batches"]], [43, 43, 43, 43])
            for b in m4["batches"]:
                sub_txt = Path(b["submit_file"]).read_text()
                self.assertNotIn("/eos/", sub_txt)
                self.assertIn("request_cpus = 4", sub_txt)
                self.assertIn("request_memory = 8000", sub_txt)
                self.assertIn("request_disk = 24GB", sub_txt)
                self.assertIn('+JobFlavour = "workday"', sub_txt)
                self.assertIn("queue 43", sub_txt)

            # gun_e_3st spread across 6 schedds (default: workday)
            rc = sub_mod.main(
                [
                    "--batch",
                    "gun_e_3st",
                    "--n-schedds",
                    "6",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            e3 = json.loads((res_root / "condor_manifest_gun_e_3st.json").read_text())
            self.assertEqual(e3["total_jobs"], 364)
            self.assertEqual(e3["total_events"], 392_000)
            self.assertEqual(len(e3["schedds"]), 6)
            self.assertNotIn("bigbird20.cern.ch", e3["schedds"])
            self.assertNotIn("bigbird21.cern.ch", e3["schedds"])
            self.assertEqual(sum(b["n_jobs"] for b in e3["batches"]), 364)
            for b in e3["batches"]:
                sub_txt = Path(b["submit_file"]).read_text()
                self.assertNotIn("/eos/", sub_txt)
                self.assertIn('+JobFlavour = "workday"', sub_txt)

    @mock.patch("subprocess.check_output", side_effect=_mock_check_output)
    def test_retry_missing_selects_only_incomplete_shards(self, _mock_co) -> None:
        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"

            rc = sub_mod.main(
                [
                    "--batch",
                    "gun_mu_3st",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            all_tasks = json.loads((res_root / "batches" / "gun_mu_3st" / "tasks.json").read_text())
            self.assertEqual(len(all_tasks), 160)

            # Mark 157 complete, leave 3 defective (missing / failed / 0-byte root)
            for idx, t in enumerate(all_tasks):
                od = Path(t["output_dir"])
                od.mkdir(parents=True, exist_ok=True)
                if idx == 0:
                    continue
                if idx == 1:
                    (od / "summary.json").write_text(json.dumps({"status": "failed", "n_events": t["n_events"]}))
                    (od / "gun_compact.root").write_bytes(b"ROOT")
                    continue
                if idx == 2:
                    (od / "summary.json").write_text(json.dumps({"status": "ok", "n_events": t["n_events"]}))
                    (od / "gun_compact.root").write_bytes(b"")
                    continue
                (od / "summary.json").write_text(json.dumps({"status": "ok", "n_events": t["n_events"]}))
                (od / "gun_compact.root").write_bytes(b"ROOT_OK")

            rc = sub_mod.main(
                [
                    "--batch",
                    "gun_mu_3st",
                    "--retry-missing",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            r_manifest = json.loads((res_root / "condor_manifest_gun_mu_3st_retry1.json").read_text())
            self.assertEqual(r_manifest["mode"], "retry_dry_run")
            self.assertEqual(r_manifest["total_jobs"], 3)
            self.assertEqual(r_manifest["total_events"], 3 * 2800)

            retry_tasks = json.loads(
                (res_root / "batches" / "gun_mu_3st_retry1" / "tasks.json").read_text()
            )
            self.assertEqual(
                [t["task_id"] for t in retry_tasks],
                [all_tasks[0]["task_id"], all_tasks[1]["task_id"], all_tasks[2]["task_id"]],
            )
            for b in r_manifest["batches"]:
                sub_txt = Path(b["submit_file"]).read_text()
                self.assertNotIn("/eos/", sub_txt)


if __name__ == "__main__":
    unittest.main()
