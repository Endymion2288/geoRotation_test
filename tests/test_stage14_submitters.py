#!/usr/bin/env python3
"""Unit tests for Stage 14 Module M3 (Muon Gun & MC24 HTCondor Pipeline + Overlay Runners).

Pure-Python tests (zero HTCondor submissions, zero Athena invocations):
  1. Exact task counts & event totals (`canary`: 10 jobs / 2,500 evts; `scan4st`: 124 jobs / 43,400 evts
     and 140 jobs / 43,400 evts with `--split-high-p`; `mc24`: 100 jobs / 100,000 evts matching Stage 12).
  2. Unique non-colliding RNG seeds & run numbers across all Stage 14 batches (including `--split-high-p`)
     and provably disjoint from all Stage 13 (`S13-B0`/`B1`/`B2`) seeds and run numbers.
  3. AFS-only `.sub` generation (`should_transfer_files = NO`, ZERO `/eos/` paths inside `.sub`)
     and atomic EOS `condor_manifest.json` creation.
  4. Unconditional `bigbird21.cern.ch` hard exclusion (both auto-ranking and explicit `--schedd`).
  5. Backward compatibility of Stage 13 `stage13_muon_gun_runner.py` plus Stage 14 flag/material/overlay guards.
  6. Worker `set --` ordering before `asetup.sh`, `CALYPSO_OVERLAY_RUN` chaining, and `sazhang_val_runners.py`
     Veto/Trig extrapolation telemetry & overlay library checks.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs import sazhang_val_runners as val_runners  # noqa: E402
from configs import stage13_muon_gun_runner as gun_runner  # noqa: E402
from scripts import submit_sazhang_val as s12_sub  # noqa: E402
from scripts import submit_stage13_gluckstern as s13_sub  # noqa: E402
from scripts import submit_stage14_4st_fix as s14_sub  # noqa: E402


FAKE_CONDOR_STATUS = (
    "bigbird21.cern.ch bigbird21.cern.ch 0 0 10000\n"
    "bigbird22.cern.ch bigbird22.cern.ch 40 10 10000\n"
    "bigbird23.cern.ch bigbird23.cern.ch 120 30 10000\n"
    "bigbird24.cern.ch bigbird24.cern.ch 15 5 10000\n"
)
FAKE_CONDOR_Q = "Total for query: 20 jobs; 0 completed, 0 removed, 5 idle, 15 running, 0 held\n"


class _FakeStage14Flags:
    """Minimal ConfigFlags stand-in supporting optional Stage 14 overlay flags."""

    def __init__(self, *, with_stage14: bool = True) -> None:
        self._with_stage14 = with_stage14
        if with_stage14:
            self.TrackingGeometry = SimpleNamespace(
                GeometryRotation=True,
                MaterialSource="RotatedInput",
                UseFixed4StMaterialMap=True,
            )
            self.FaserActs = SimpleNamespace(
                SeedBFieldTesla=0.473662,
                SeedBField4StTesla=0.48236,
                UseLocalTangent=True,
                FixGetYNaN=True,
                FixSeedLocCovariance=True,
                IsolateCandidateSmoothing=True,
                StripIFTInRefit=False,
            )
        else:
            self.TrackingGeometry = SimpleNamespace(
                GeometryRotation=True,
                MaterialSource="RotatedInput",
            )
            self.FaserActs = SimpleNamespace(
                SeedBFieldTesla=0.473662,
                UseLocalTangent=True,
                FixGetYNaN=True,
                FixSeedLocCovariance=True,
                IsolateCandidateSmoothing=True,
            )

    def hasFlag(self, path: str) -> bool:
        cur = self
        for part in path.split("."):
            if not hasattr(cur, part):
                return False
            cur = getattr(cur, part)
        return True


class TestStage14TaskCountsAndSeeds(unittest.TestCase):
    def test_canary_10_jobs_exact_grid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tasks = s14_sub.build_canary_tasks(
                results_root=root,
                runner_script=root / "runner.py",
                reduce_bin=root / "reduce",
                wafer_geom_json=root / "geom.json",
                calypso_overlay_run=root / "overlay_run",
            )
            self.assertEqual(len(tasks), 10)
            self.assertEqual(sum(t["events"] for t in tasks), 2500)

            t3 = [t for t in tasks if t["scan_mode"] == "3st"]
            t4 = [t for t in tasks if t["scan_mode"] == "4st"]
            self.assertEqual(len(t3), 4)
            self.assertEqual(len(t4), 6)
            self.assertEqual([t["p_gev"] for t in t3], [10.0, 100.0, 1000.0, 5000.0])
            self.assertEqual([t["p_gev"] for t in t4], [10.0, 15.0, 25.0, 100.0, 1000.0, 5000.0])
            self.assertTrue(all(t["gun_z_mm"] == -10.0 for t in t3))
            self.assertTrue(all(t["gun_z_mm"] == -1915.0 for t in t4))
            self.assertTrue(all(t["use_fixed_4st_material_map"] is True for t in tasks))
            self.assertTrue(all(t["strip_ift_in_refit"] is False for t in tasks))
            self.assertTrue(all(t["require_calypso_overlay"] is True for t in tasks))
            self.assertTrue(all(t["material_map_rot"] == "RotatedInput" for t in tasks))
            self.assertTrue(all(t["material_map_unrot"] == "UnrotatedInput" for t in tasks))

    def test_scan4st_124_and_split_high_p_140_and_unique_seeds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            canary = s14_sub.build_canary_tasks(
                results_root=root,
                runner_script=root / "runner.py",
                reduce_bin=root / "reduce",
                wafer_geom_json=root / "geom.json",
                calypso_overlay_run=root / "overlay_run",
            )
            scan_std = s14_sub.build_scan4st_tasks(
                results_root=root,
                runner_script=root / "runner.py",
                reduce_bin=root / "reduce",
                wafer_geom_json=root / "geom.json",
                calypso_overlay_run=root / "overlay_run",
                split_high_p=False,
            )
            scan_split = s14_sub.build_scan4st_tasks(
                results_root=root,
                runner_script=root / "runner.py",
                reduce_bin=root / "reduce",
                wafer_geom_json=root / "geom.json",
                calypso_overlay_run=root / "overlay_run",
                split_high_p=True,
            )

            self.assertEqual(len(scan_std), 124)
            self.assertEqual(sum(t["events"] for t in scan_std), 43400)
            self.assertEqual(
                sorted({t["p_gev"] for t in scan_std}),
                list(gun_runner.SCAN_3ST_ENERGIES_GEV),
            )
            self.assertIn(10.0, {t["p_gev"] for t in scan_std})
            self.assertEqual(len([t for t in scan_std if t["p_gev"] == 10.0]), 12)
            self.assertEqual(len([t for t in scan_std if t["p_gev"] == 15.0]), 12)
            self.assertEqual(len([t for t in scan_std if t["p_gev"] == 25.0]), 12)
            self.assertEqual(len([t for t in scan_std if t["p_gev"] == 5000.0]), 8)

            self.assertEqual(len(scan_split), 140)
            self.assertEqual(sum(t["events"] for t in scan_split), 43400)
            self.assertEqual(len([t for t in scan_split if t["p_gev"] == 3500.0]), 16)
            self.assertEqual(len([t for t in scan_split if t["p_gev"] == 5000.0]), 16)
            self.assertTrue(all(t["events"] == 175 for t in scan_split if t["p_gev"] in (3500.0, 5000.0)))

            # Strictly unique seeds, run numbers, and shard IDs across canary + scan4st
            for label, comb in (("std", canary + scan_std), ("split", canary + scan_split)):
                with self.subTest(mode=label):
                    self.assertEqual(len({t["shard_id"] for t in comb}), len(comb))
                    self.assertEqual(len({t["seed"] for t in comb}), len(comb))
                    self.assertEqual(len({t["run_number"] for t in comb}), len(comb))

            # Provably disjoint from ALL Stage 13 (B0 + B1 + B2) seeds and run numbers
            s13_all = (
                s13_sub.build_canary_tasks(
                    results_root=root,
                    runner_script=root / "r.py",
                    reduce_bin=root / "red",
                    wafer_geom_json=root / "g.json",
                )
                + s13_sub.build_scan3st_tasks(
                    results_root=root,
                    runner_script=root / "r.py",
                    reduce_bin=root / "red",
                    wafer_geom_json=root / "g.json",
                    split_high_p=True,
                )
                + s13_sub.build_scan4st_tasks(
                    results_root=root,
                    runner_script=root / "r.py",
                    reduce_bin=root / "red",
                    wafer_geom_json=root / "g.json",
                    split_high_p=True,
                )
            )
            s13_seeds = {t["seed"] for t in s13_all}
            s13_runs = {t["run_number"] for t in s13_all}
            s14_seeds = {t["seed"] for t in canary + scan_std + scan_split}
            s14_runs = {t["run_number"] for t in canary + scan_std + scan_split}
            self.assertTrue(s13_seeds.isdisjoint(s14_seeds))
            self.assertTrue(s13_runs.isdisjoint(s14_runs))

    def test_mc24_100_jobs_exact_stage12_parity(self) -> None:
        samples = json.loads(s14_sub.SAMPLES_JSON_DEFAULT.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s14_mc = s14_sub.build_mc24_tasks(
                samples,
                results_root=root,
                runner_script=root / "val.py",
                reduce_bin=root / "mr_red",
                calypso_overlay_run=root / "overlay_run",
            )
            self.assertEqual(len(s14_mc), 100)
            self.assertEqual(sum(t["nevents"] for t in s14_mc), 100000)
            self.assertEqual(len([t for t in s14_mc if t["dataset_id"] == "100116"]), 50)
            self.assertEqual(len([t for t in s14_mc if t["dataset_id"] == "100117"]), 50)
            self.assertTrue(all(t["calypso_overlay_run"] == str(root / "overlay_run") for t in s14_mc))
            self.assertTrue(all(t["require_calypso_overlay"] is True for t in s14_mc))

            # Compare (dataset_id, file_id, input_file, skip_events, nevents) against Stage 12 submitter
            s12_batches = s12_sub.build_full_batches(
                samples,
                shards_root=root / "s12",
                runner_script=root / "val.py",
                reduce_bin=root / "mr_red",
                acts_to_faser_bin=root / "a2f",
            )
            s12_mc = [
                t
                for t in s12_batches[0][1]
                if t["task_kind"] == "mc" and t["dataset_id"] in ("100116", "100117")
            ]
            key = lambda t: (t["dataset_id"], t["file_id"], t["input_file"], t["skip_events"], t["nevents"])
            self.assertEqual([key(t) for t in s14_mc], [key(t) for t in s12_mc])


class TestStage14ScheddAndAfsSubGuardrails(unittest.TestCase):
    def test_bigbird21_hard_excluded_auto_and_explicit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp)

            def _fake_check_output(cmd: list[str], text: bool = True) -> str:
                if cmd[0] == "condor_status":
                    return FAKE_CONDOR_STATUS
                if cmd[0] == "condor_q":
                    return FAKE_CONDOR_Q
                raise AssertionError(f"Unexpected subprocess command: {cmd}")

            with mock.patch.object(s14_sub.subprocess, "check_output", side_effect=_fake_check_output):
                info = s14_sub.query_best_schedd(out_root, suffix="_test")
                self.assertEqual(info["schedd"], "bigbird24.cern.ch")
                self.assertNotIn("bigbird21.cern.ch", [c["name"] for c in info["candidate_schedds"]])
                self.assertIn("bigbird21.cern.ch", info["hard_excluded_schedds"])

                for bad_schedd in ("bigbird21.cern.ch", "bigbird21", "BIGBIRD21.CERN.CH"):
                    with self.assertRaisesRegex(RuntimeError, "HARD EXCLUDED"):
                        s14_sub.query_best_schedd(out_root, requested_schedd=bad_schedd)

    def test_afs_only_sub_zero_eos_paths_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            afs_root = tmp_p / "afs_condor" / "stage14_4st_fix"
            eos_root = tmp_p / "fake_eos" / "stage14_4st_fix"

            def _fake_check_output(cmd: list[str], text: bool = True) -> str:
                if cmd[0] == "condor_status":
                    return FAKE_CONDOR_STATUS
                if cmd[0] == "condor_q":
                    return FAKE_CONDOR_Q
                raise AssertionError(f"condor_submit must NEVER be called in dry-run: {cmd}")

            with mock.patch.object(s14_sub.subprocess, "check_output", side_effect=_fake_check_output):
                for batch, exp_jobs, exp_flavour in (
                    ("canary", 10, "microcentury"),
                    ("scan4st", 124, "longlunch"),
                    ("mc24", 100, "longlunch"),
                ):
                    with self.subTest(batch=batch):
                        buf_out, buf_err = io.StringIO(), io.StringIO()
                        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                            rc = s14_sub.main(
                                [
                                    "--batch",
                                    batch,
                                    "--dry-run",
                                    "--allow-unbuilt",
                                    "--results-root",
                                    str(eos_root),
                                    "--afs-submit-root",
                                    str(afs_root),
                                ]
                            )
                        self.assertEqual(rc, 0)
                        sub_file = afs_root / batch / f"{batch}.sub"
                        self.assertTrue(sub_file.is_file())
                        sub_txt = sub_file.read_text()
                        self.assertNotIn("/eos/", sub_txt)
                        self.assertIn("should_transfer_files = NO", sub_txt)
                        self.assertIn("getenv = False", sub_txt)
                        self.assertIn(f'+JobFlavour = "{exp_flavour}"', sub_txt)
                        self.assertIn(f"queue {exp_jobs}", sub_txt)

                        manifest_p = eos_root / f"condor_manifest_{batch}.json"
                        self.assertTrue(manifest_p.is_file())
                        manifest = json.loads(manifest_p.read_text())
                        self.assertEqual(manifest["total_jobs"], exp_jobs)
                        self.assertEqual(manifest["schedd"], "bigbird24.cern.ch")
                        self.assertFalse(manifest["batches"][0]["submitted"])
                        self.assertTrue((eos_root / "condor_manifest.json").is_file())

    def test_retry_missing_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            afs_root = tmp_p / "afs_condor" / "stage14_4st_fix"
            eos_root = tmp_p / "fake_eos" / "stage14_4st_fix"

            def _fake_check_output(cmd: list[str], text: bool = True) -> str:
                if cmd[0] == "condor_status":
                    return FAKE_CONDOR_STATUS
                if cmd[0] == "condor_q":
                    return FAKE_CONDOR_Q
                raise AssertionError(f"Unexpected command: {cmd}")

            with mock.patch.object(s14_sub.subprocess, "check_output", side_effect=_fake_check_output):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    rc0 = s14_sub.main(
                        [
                            "--batch",
                            "canary",
                            "--dry-run",
                            "--allow-unbuilt",
                            "--results-root",
                            str(eos_root),
                            "--afs-submit-root",
                            str(afs_root),
                        ]
                    )
                self.assertEqual(rc0, 0)
                tasks = json.loads((eos_root / "batches" / "canary" / "tasks.json").read_text())
                # Mark 7 of 10 shards complete
                for t in tasks[:7]:
                    out_d = Path(t["output_dir"])
                    (out_d / "compact.root").write_bytes(b"ROOT_STUB")
                    (out_d / "summary.json").write_text(json.dumps({"status": "ok"}))

                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    rc1 = s14_sub.main(
                        [
                            "--batch",
                            "canary",
                            "--retry-missing",
                            "--dry-run",
                            "--allow-unbuilt",
                            "--results-root",
                            str(eos_root),
                            "--afs-submit-root",
                            str(afs_root),
                        ]
                    )
                self.assertEqual(rc1, 0)
                retry_manifest = json.loads((eos_root / "condor_manifest_canary_retry1.json").read_text())
                self.assertEqual(retry_manifest["total_jobs"], 3)
                retry_sub = (afs_root / "canary_retry1" / "canary_retry1.sub").read_text()
                self.assertIn("queue 3", retry_sub)
                self.assertNotIn("/eos/", retry_sub)

    def test_write_and_submit_batch_rejects_eos_in_sub_and_bigbird21(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tasks = s14_sub.build_canary_tasks(
                results_root=root / "res",
                runner_script=root / "runner.py",
                reduce_bin=root / "reduce",
                wafer_geom_json=root / "geom.json",
                calypso_overlay_run=root / "ov",
            )
            worker_src = REPO_ROOT / "scripts" / "stage13_gun_worker.sh"

            with self.assertRaisesRegex(RuntimeError, "HARD EXCLUDED"):
                s14_sub.write_and_submit_batch(
                    batch_id="S14-B0",
                    batch_name="canary",
                    worker_src=worker_src,
                    tasks=tasks,
                    eos_batch_dir=root / "res" / "b",
                    afs_batch_dir=root / "afs" / "b",
                    flavour="microcentury",
                    memory_mb=4000,
                    disk_gb=8,
                    schedd="bigbird21.cern.ch",
                    do_submit=False,
                )

            with self.assertRaisesRegex(RuntimeError, "/eos/"):
                s14_sub.write_and_submit_batch(
                    batch_id="S14-B0",
                    batch_name="canary",
                    worker_src=worker_src,
                    tasks=tasks,
                    eos_batch_dir=root / "res" / "b",
                    afs_batch_dir=root / "eos" / "bad_submit_dir",
                    flavour="microcentury",
                    memory_mb=4000,
                    disk_gb=8,
                    schedd="bigbird24.cern.ch",
                    do_submit=False,
                )


class TestStage14RunnerBackwardCompatAndOverlayGuards(unittest.TestCase):
    def test_stage13_backward_compatibility_and_10gev_4st(self) -> None:
        # Omitting Stage 14 flags preserves exact Stage 13 material defaults
        self.assertEqual(gun_runner.resolve_frame_and_material("rotated"), (True, "RotatedInput"))
        self.assertEqual(
            gun_runner.resolve_frame_and_material("unrotated"),
            (False, gun_runner.DEFAULT_UNROTATED_MATERIAL_SOURCE),
        )
        # Stage 13 Tier-3 flags (without Stage 14 flags) work untouched when options are None
        s13_flags = _FakeStage14Flags(with_stage14=False)
        snap = gun_runner.apply_stage14_overlay_flags(s13_flags)
        self.assertEqual(snap, {})

        # 10 GeV is allowed in 4st clean air gap z_F = -1915.0 mm
        gun10 = gun_runner.build_gun_dict(
            pdg=-13,
            p_gev=10.0,
            gun_z_mm=-1915.0,
            seed=1400001,
            scan_mode="4st",
        )
        self.assertEqual(gun10["z"], -1915.0)
        self.assertEqual(gun10["pid"], -13)

    def test_stage14_material_flags_and_frame_parity(self) -> None:
        self.assertEqual(
            gun_runner.resolve_frame_and_material("rotated", use_fixed_4st_material_map=True),
            (True, "RotatedInput"),
        )
        self.assertEqual(
            gun_runner.resolve_frame_and_material("unrotated", use_fixed_4st_material_map=True),
            (False, "UnrotatedInput"),
        )
        self.assertEqual(
            gun_runner.resolve_frame_and_material(
                "rotated",
                use_fixed_4st_material_map=True,
                material_map_rot="/tmp/material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz",
                material_map_unrot="/tmp/material-maps-alma9-4st-fixed.json",
            ),
            (True, "/tmp/material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz"),
        )
        self.assertEqual(
            gun_runner.resolve_frame_and_material(
                "unrotated",
                use_fixed_4st_material_map=True,
                material_map_rot="/tmp/material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz",
                material_map_unrot="/tmp/material-maps-alma9-4st-fixed.json",
            ),
            (False, "/tmp/material-maps-alma9-4st-fixed.json"),
        )
        # Half-rotated traps rejected immediately
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            gun_runner.resolve_frame_and_material("rotated", "UnrotatedInput")
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            gun_runner.resolve_frame_and_material(
                "rotated",
                use_fixed_4st_material_map=True,
                material_map_rot="/tmp/material-maps-alma9-4st-fixed.json",
            )
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            gun_runner.resolve_frame_and_material(
                "unrotated",
                use_fixed_4st_material_map=True,
                material_map_unrot="/tmp/material-maps-alma9-4st-fixed-rotated-rowmajor.json.gz",
            )

        # Stage 14 flags applied & verified
        s14_flags = _FakeStage14Flags(with_stage14=True)
        snap = gun_runner.apply_stage14_overlay_flags(
            s14_flags,
            use_fixed_4st_material_map=True,
            strip_ift_in_refit=None,
            seed_bfield_4st=None,
        )
        self.assertTrue(snap["TrackingGeometry.UseFixed4StMaterialMap"])
        self.assertFalse(snap["FaserActs.StripIFTInRefit"])
        self.assertAlmostEqual(snap["FaserActs.SeedBField4StTesla"], 0.48236)

        # Missing overlay flags fail fast when --use-fixed-4st-material-map is True
        with self.assertRaisesRegex(RuntimeError, "CALYPSO_OVERLAY_RUN"):
            gun_runner.apply_stage14_overlay_flags(
                _FakeStage14Flags(with_stage14=False),
                use_fixed_4st_material_map=True,
            )

        # CLI defaults stay None when omitted; toggle cleanly when passed
        parser = gun_runner.build_arg_parser()
        ns_def = parser.parse_args(
            [
                "reconstruct",
                "--frame",
                "rotated",
                "--scan-mode",
                "4st",
                "--input",
                "/tmp/a.root",
                "--output-dir",
                "/tmp/out",
            ]
        )
        self.assertIsNone(ns_def.use_fixed_4st_material_map)
        self.assertIsNone(ns_def.strip_ift_in_refit)
        self.assertIsNone(ns_def.seed_bfield_4st)

        ns_s14 = parser.parse_args(
            [
                "reconstruct",
                "--frame",
                "unrotated",
                "--scan-mode",
                "4st",
                "--input",
                "/tmp/a.root",
                "--output-dir",
                "/tmp/out",
                "--use-fixed-4st-material-map",
                "--no-strip-ift-in-refit",
                "--seed-bfield-4st",
                "0.48236",
                "--material-map-rot",
                "RotatedInput",
                "--material-map-unrot",
                "UnrotatedInput",
            ]
        )
        self.assertIs(ns_s14.use_fixed_4st_material_map, True)
        self.assertIs(ns_s14.strip_ift_in_refit, False)
        self.assertAlmostEqual(ns_s14.seed_bfield_4st, 0.48236)

    def test_overlay_lib_assertion_in_gun_and_val_runners(self) -> None:
        ov_run = "/tmp/exp_stage14_4st_fix/run"
        base_run = "/tmp/tier3/run"
        good_libs = [
            f"{ov_run}/lib/libFaserActsGeometry.so",
            f"{ov_run}/lib/libFaserActsGeometryLib.so",
            f"{ov_run}/lib/libFaserActsKalmanFilter.so",
            f"{base_run}/lib/libFaserSCT_Clusterization.so",
        ]
        bad_libs = [
            f"{base_run}/lib/libFaserActsGeometry.so",
            f"{ov_run}/lib/libFaserActsKalmanFilter.so",
        ]

        for mod in (gun_runner, val_runners):
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("REQUIRE_CALYPSO_OVERLAY", None)
                res_noop = mod.assert_overlay_libs_loaded(bad_libs)
                self.assertFalse(res_noop["required"])

            res_ok = mod.assert_overlay_libs_loaded(
                good_libs, overlay_run=ov_run, require_overlay=True
            )
            self.assertTrue(res_ok["verified"])
            with self.assertRaises(RuntimeError):
                mod.assert_overlay_libs_loaded(bad_libs, overlay_run=ov_run, require_overlay=True)
            with self.assertRaises(RuntimeError):
                mod.assert_overlay_libs_loaded(good_libs, overlay_run="", require_overlay=True)


class TestStage14WorkersAndTelemetry(unittest.TestCase):
    def test_worker_scripts_set_dash_dash_and_overlay_chaining(self) -> None:
        for rel in ("scripts/stage13_gun_worker.sh", "scripts/sazhang_val_worker.sh"):
            txt = (REPO_ROOT / rel).read_text()
            with self.subTest(worker=rel):
                idx_set = txt.find("\nset --\n")
                idx_asetup = txt.find("asetup.sh")
                idx_base = txt.find('source "${CALYPSO_RUN}/setup.sh"')
                idx_ov = txt.find('source "${CALYPSO_OVERLAY_RUN}/setup.sh"')
                self.assertGreater(idx_set, 0, f"{rel} missing `set --` before asetup")
                self.assertGreater(idx_asetup, idx_set, f"{rel} must call `set --` strictly before asetup.sh")
                self.assertGreater(idx_base, idx_asetup)
                self.assertGreater(idx_ov, idx_base, f"{rel} must chain CALYPSO_OVERLAY_RUN after CALYPSO_RUN")

    def test_sazhang_val_extrapolation_telemetry_helpers(self) -> None:
        branch_names = {(st, bx, by) for st, bx, by in val_runners.EXTRAPOLATION_STATIONS}
        self.assertEqual(
            branch_names,
            {
                ("VetoNu", "Track_X_atVetoNu", "Track_Y_atVetoNu"),
                ("VetoStation1", "Track_X_atVetoStation1", "Track_Y_atVetoStation1"),
                ("VetoStation2", "Track_X_atVetoStation2", "Track_Y_atVetoStation2"),
                ("Trig", "Track_X_atTrig", "Track_Y_atTrig"),
            },
        )
        self.assertTrue(val_runners.is_valid_extrapolation_xy(12.3, -45.6))
        self.assertFalse(val_runners.is_valid_extrapolation_xy(999999.0, 999999.0))
        self.assertFalse(val_runners.is_valid_extrapolation_xy(12.3, 999999.0))
        self.assertFalse(val_runners.is_valid_extrapolation_xy(float("nan"), 0.0))
        self.assertFalse(val_runners.is_valid_extrapolation_xy(float("inf"), 0.0))


if __name__ == "__main__":
    unittest.main()
