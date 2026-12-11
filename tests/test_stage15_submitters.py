#!/usr/bin/env python3
"""Unit tests for Stage 15 Modules M2-M3 (`RU-05`: Runner, Worker & HTCondor Submitters).

Pure-Python tests (zero HTCondor submissions, zero Athena invocations):
  1. Exact task counts & event totals (`canary`: 10 jobs / 2,500 evts; `scan3st`: 112 jobs / 39,200 evts;
     `scan4st`: 140 jobs / 43,400 evts default `--split-high-p` and 124 jobs w/ `--no-split-high-p`;
     `mc24`: 100 jobs / 100,000 evts matching Stage 12/14).
  2. Unique non-colliding RNG seeds (`1500001 + global_idx * 1009`) & run numbers (`1500000 + global_idx`)
     across all Stage 15 batches (`B0: 0..9`, `B1: 100..211`, `B2: 300..439`) and provably disjoint from
     ALL Stage 13 (`S13-B0/B1/B2`) and ALL Stage 14 (`S14-B0/B1`) seeds and run numbers.
  3. Unconditional hard-exclusion of BOTH `bigbird20.cern.ch` AND `bigbird21.cern.ch` (auto-ranking,
     explicit `--schedd`, `write_and_submit_batch`, wrapup) plus `--select-top-n-schedds` / `--schedd-slot`
     multi-schedd spread for `S15-B1`, `S15-B2`, `S15-B3`.
  4. AFS-only `.sub` generation (`should_transfer_files = NO`, `getenv = False`, ZERO `/eos/` paths inside
     `.sub`), atomic EOS manifests, and `--retry-missing` idempotency.
  5. Stage 13 & Stage 14 backward compatibility plus Stage 15 `--use-complete-fasernu04-material-map`,
     `verify_effective_material_map_resolution`, overlay `.so` check, and `stage13_gun_worker.sh` forwarding.
  6. Stage 15 SSD-staged wrapup (`submit_stage15_wrapup.py`) verifying all staged assets precede `LCG_107`,
     exact CLI flags to `stage15_analyze.py` & `stage15_figures.py`, atomic `wrapup_status.json`, and
     `bash -n` shell syntax validation.
"""

from __future__ import annotations

import contextlib
import gzip
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs import stage13_muon_gun_runner as gun_runner  # noqa: E402
from scripts import submit_sazhang_val as s12_sub  # noqa: E402
from scripts import submit_stage13_gluckstern as s13_sub  # noqa: E402
from scripts import submit_stage14_4st_fix as s14_sub  # noqa: E402
from scripts import submit_stage15_fasernu04_material as s15_sub  # noqa: E402
from scripts import submit_stage15_wrapup as s15_wrap  # noqa: E402


FAKE_CONDOR_STATUS = (
    "bigbird20.cern.ch bigbird20.cern.ch 0 0 10000\n"
    "bigbird21.cern.ch bigbird21.cern.ch 0 0 10000\n"
    "bigbird22.cern.ch bigbird22.cern.ch 40 10 10000\n"
    "bigbird23.cern.ch bigbird23.cern.ch 120 30 10000\n"
    "bigbird24.cern.ch bigbird24.cern.ch 15 5 10000\n"
    "bigbird25.cern.ch bigbird25.cern.ch 25 5 10000\n"
    "bigbird26.cern.ch bigbird26.cern.ch 30 10 10000\n"
)
FAKE_CONDOR_Q = "Total for query: 20 jobs; 0 completed, 0 removed, 5 idle, 15 running, 0 held\n"


class _FakeOverlayFlags:
    """Minimal ConfigFlags stand-in supporting Stage 13, Stage 14, and Stage 15 profiles."""

    def __init__(self, *, profile: str = "stage15") -> None:
        if profile == "stage15":
            self.TrackingGeometry = SimpleNamespace(
                GeometryRotation=True,
                MaterialSource="RotatedInput",
                UseFixed4StMaterialMap=True,
                UseCompleteFASERNU04MaterialMap=True,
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
        elif profile == "stage14":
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
        elif profile == "stage13":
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
        else:
            raise ValueError(profile)

    def hasFlag(self, path: str) -> bool:
        cur = self
        for part in path.split("."):
            if not hasattr(cur, part):
                return False
            cur = getattr(cur, part)
        return True


class TestStage15TaskCountsAndDisjointSeeds(unittest.TestCase):
    def test_canary_10_jobs_exact_grid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tasks = s15_sub.build_canary_tasks(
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
            self.assertEqual([t["p_gev"] for t in t3], [10.0, 25.0, 100.0, 1000.0])
            self.assertEqual([t["p_gev"] for t in t4], [10.0, 15.0, 25.0, 100.0, 1000.0, 5000.0])
            self.assertTrue(all(t["gun_z_mm"] == -10.0 for t in t3))
            self.assertTrue(all(t["gun_z_mm"] == -1915.0 for t in t4))
            self.assertEqual([t["global_task_index"] for t in tasks], list(range(0, 10)))
            self.assertTrue(all(t["use_complete_fasernu04_material_map"] is True for t in tasks))
            self.assertTrue(all(t["use_fixed_4st_material_map"] is True for t in tasks))
            self.assertTrue(all(t["strip_ift_in_refit"] is False for t in tasks))
            self.assertTrue(all(t["require_calypso_overlay"] is True for t in tasks))
            self.assertTrue(all(t["material_map_rot"] == "RotatedInput" for t in tasks))
            self.assertTrue(all(t["material_map_unrot"] == "UnrotatedInput" for t in tasks))

    def test_scan3st_112_scan4st_140_and_zero_seed_collisions_vs_s13_s14(self) -> None:
        # Modular arithmetic proof of permanent seed disjointness
        self.assertNotEqual((s15_sub.STAGE15_SEED_BASE - 1300001) % s15_sub.STAGE15_SEED_STRIDE, 0)
        self.assertNotEqual((s15_sub.STAGE15_SEED_BASE - 1400001) % s15_sub.STAGE15_SEED_STRIDE, 0)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            canary = s15_sub.build_canary_tasks(
                results_root=root,
                runner_script=root / "runner.py",
                reduce_bin=root / "reduce",
                wafer_geom_json=root / "geom.json",
                calypso_overlay_run=root / "overlay_run",
            )
            scan3st = s15_sub.build_scan3st_tasks(
                results_root=root,
                runner_script=root / "runner.py",
                reduce_bin=root / "reduce",
                wafer_geom_json=root / "geom.json",
                calypso_overlay_run=root / "overlay_run",
            )
            scan4st_split = s15_sub.build_scan4st_tasks(
                results_root=root,
                runner_script=root / "runner.py",
                reduce_bin=root / "reduce",
                wafer_geom_json=root / "geom.json",
                calypso_overlay_run=root / "overlay_run",
            )
            scan4st_nosplit = s15_sub.build_scan4st_tasks(
                results_root=root,
                runner_script=root / "runner.py",
                reduce_bin=root / "reduce",
                wafer_geom_json=root / "geom.json",
                calypso_overlay_run=root / "overlay_run",
                split_high_p=False,
            )

            # S15-B1: 112 jobs, 39,200 evts, 32 prior-ablation jobs
            self.assertEqual(len(scan3st), 112)
            self.assertEqual(sum(t["events"] for t in scan3st), 39200)
            self.assertEqual([t["global_task_index"] for t in scan3st], list(range(100, 212)))
            prior3 = [t for t in scan3st if t["include_prior_ablation"]]
            self.assertEqual(len(prior3), 32)
            self.assertEqual({t["p_gev"] for t in prior3}, {10.0, 100.0, 1000.0, 3500.0})
            self.assertTrue(all("rot_3st_fwd_prior100" in t["arms"] for t in prior3))
            self.assertTrue(all("rot_3st_fwd_prior10k" in t["arms"] for t in prior3))
            self.assertTrue(all(t["use_complete_fasernu04_material_map"] is True for t in scan3st))

            # S15-B2: 140 jobs default (--split-high-p=True), 43,400 evts
            self.assertEqual(len(scan4st_split), 140)
            self.assertEqual(sum(t["events"] for t in scan4st_split), 43400)
            self.assertEqual([t["global_task_index"] for t in scan4st_split], list(range(300, 440)))
            self.assertEqual(len([t for t in scan4st_split if t["p_gev"] == 10.0]), 12)
            self.assertEqual(len([t for t in scan4st_split if t["p_gev"] == 15.0]), 12)
            self.assertEqual(len([t for t in scan4st_split if t["p_gev"] == 25.0]), 12)
            self.assertEqual(len([t for t in scan4st_split if t["p_gev"] == 3500.0]), 16)
            self.assertEqual(len([t for t in scan4st_split if t["p_gev"] == 5000.0]), 16)
            self.assertTrue(
                all(t["events"] == 175 for t in scan4st_split if t["p_gev"] in (3500.0, 5000.0))
            )
            self.assertTrue(all(t["use_complete_fasernu04_material_map"] is True for t in scan4st_split))

            # S15-B2 --no-split-high-p: 124 jobs, 43,400 evts
            self.assertEqual(len(scan4st_nosplit), 124)
            self.assertEqual(sum(t["events"] for t in scan4st_nosplit), 43400)

            # Strictly unique shard_id, seed, run_number across B0 + B1 + B2
            comb = canary + scan3st + scan4st_split
            self.assertEqual(len(comb), 262)
            self.assertEqual(len({t["shard_id"] for t in comb}), 262)
            self.assertEqual(len({t["seed"] for t in comb}), 262)
            self.assertEqual(len({t["run_number"] for t in comb}), 262)

            # Provably disjoint from ALL Stage 13 (B0/B1/B2) AND ALL Stage 14 (B0/B1) seeds & runs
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
            s14_all = (
                s14_sub.build_canary_tasks(
                    results_root=root,
                    runner_script=root / "r.py",
                    reduce_bin=root / "red",
                    wafer_geom_json=root / "g.json",
                    calypso_overlay_run=root / "ov14",
                )
                + s14_sub.build_scan4st_tasks(
                    results_root=root,
                    runner_script=root / "r.py",
                    reduce_bin=root / "red",
                    wafer_geom_json=root / "g.json",
                    calypso_overlay_run=root / "ov14",
                    split_high_p=True,
                )
            )
            s15_all = comb + scan4st_nosplit

            s15_seeds = {t["seed"] for t in s15_all}
            s15_runs = {t["run_number"] for t in s15_all}
            s13_seeds = {t["seed"] for t in s13_all}
            s13_runs = {t["run_number"] for t in s13_all}
            s14_seeds = {t["seed"] for t in s14_all}
            s14_runs = {t["run_number"] for t in s14_all}

            self.assertTrue(s15_seeds.isdisjoint(s13_seeds))
            self.assertTrue(s15_runs.isdisjoint(s13_runs))
            self.assertTrue(s15_seeds.isdisjoint(s14_seeds))
            self.assertTrue(s15_runs.isdisjoint(s14_runs))

    def test_mc24_100_jobs_exact_stage12_parity(self) -> None:
        samples = json.loads(s15_sub.SAMPLES_JSON_DEFAULT.read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s15_mc = s15_sub.build_mc24_tasks(
                samples,
                results_root=root,
                runner_script=root / "val.py",
                reduce_bin=root / "mr_red",
                calypso_overlay_run=root / "ov15",
            )
            self.assertEqual(len(s15_mc), 100)
            self.assertEqual(sum(t["nevents"] for t in s15_mc), 100000)
            self.assertEqual(len([t for t in s15_mc if t["dataset_id"] == "100116"]), 50)
            self.assertEqual(len([t for t in s15_mc if t["dataset_id"] == "100117"]), 50)
            self.assertTrue(all(t["batch_id"] == "S15-B3" for t in s15_mc))
            self.assertTrue(all(t["calypso_overlay_run"] == str(root / "ov15") for t in s15_mc))
            self.assertTrue(all(t["require_calypso_overlay"] is True for t in s15_mc))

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
            self.assertEqual([key(t) for t in s15_mc], [key(t) for t in s12_mc])


class TestStage15ScheddAfsAndMultiScheddGuardrails(unittest.TestCase):
    def test_bigbird20_and_bigbird21_hard_excluded_auto_and_explicit(self) -> None:
        self.assertIn("bigbird20.cern.ch", s15_sub.STAGE15_HARD_EXCLUDED_SCHEDDS)
        self.assertIn("bigbird21.cern.ch", s15_sub.STAGE15_HARD_EXCLUDED_SCHEDDS)

        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp)

            def _fake_check_output(cmd: list[str], text: bool = True) -> str:
                if cmd[0] == "condor_status":
                    return FAKE_CONDOR_STATUS
                if cmd[0] == "condor_q":
                    return FAKE_CONDOR_Q
                raise AssertionError(f"Unexpected subprocess command: {cmd}")

            with mock.patch.object(s15_sub.subprocess, "check_output", side_effect=_fake_check_output):
                info = s15_sub.query_best_schedd(out_root, suffix="_test")
                self.assertEqual(info["schedd"], "bigbird24.cern.ch")
                cand_names = [c["name"] for c in info["candidate_schedds"]]
                self.assertNotIn("bigbird20.cern.ch", cand_names)
                self.assertNotIn("bigbird21.cern.ch", cand_names)
                self.assertIn("bigbird20.cern.ch", info["hard_excluded_schedds"])
                self.assertIn("bigbird21.cern.ch", info["hard_excluded_schedds"])

                for bad_schedd in (
                    "bigbird20.cern.ch",
                    "bigbird20",
                    "BIGBIRD20.CERN.CH",
                    "bigbird21.cern.ch",
                    "bigbird21",
                    "BIGBIRD21.CERN.CH",
                ):
                    with self.assertRaisesRegex(RuntimeError, "HARD EXCLUDED"):
                        s15_sub.query_best_schedd(out_root, requested_schedd=bad_schedd)

    def test_select_top_3_distinct_schedds_and_skip_unresponsive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp)

            def _fake_check_output(cmd: list[str], text: bool = True) -> str:
                if cmd[0] == "condor_status":
                    return FAKE_CONDOR_STATUS
                if cmd[0] == "condor_q":
                    # Simulate bigbird25 failing condor_q probe -> must be skipped cleanly
                    if cmd[2] == "bigbird25.cern.ch":
                        raise subprocess.CalledProcessError(1, cmd)
                    return FAKE_CONDOR_Q
                raise AssertionError(f"Unexpected command: {cmd}")

            with mock.patch.object(s15_sub.subprocess, "check_output", side_effect=_fake_check_output):
                top3 = s15_sub.query_top_n_schedds(out_root, n=3, suffix="_top3")
                self.assertEqual(
                    top3["schedds"],
                    ["bigbird24.cern.ch", "bigbird26.cern.ch", "bigbird22.cern.ch"],
                )
                self.assertEqual(len(set(top3["schedds"])), 3)
                self.assertEqual(len(top3["failed_probes"]), 1)
                self.assertEqual(top3["failed_probes"][0]["schedd"], "bigbird25.cern.ch")
                self.assertNotIn("bigbird20.cern.ch", top3["schedds"])
                self.assertNotIn("bigbird21.cern.ch", top3["schedds"])

                # CLI query-only mode --select-top-n-schedds 3
                buf_out = io.StringIO()
                with contextlib.redirect_stdout(buf_out):
                    rc = s15_sub.main(
                        [
                            "--select-top-n-schedds",
                            "3",
                            "--results-root",
                            str(out_root),
                        ]
                    )
                self.assertEqual(rc, 0)
                parsed = json.loads(buf_out.getvalue())
                self.assertEqual(
                    parsed["schedds"],
                    ["bigbird24.cern.ch", "bigbird26.cern.ch", "bigbird22.cern.ch"],
                )

                # Invalid --schedd-slot <= 0 rejected even with --select-top-n-schedds > 0
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as cm:
                        s15_sub.main(
                            [
                                "--batch",
                                "scan3st",
                                "--select-top-n-schedds",
                                "3",
                                "--schedd-slot",
                                "0",
                                "--dry-run",
                                "--allow-unbuilt",
                                "--results-root",
                                str(out_root),
                            ]
                        )
                    self.assertNotEqual(cm.exception.code, 0)

    def test_afs_only_sub_all_four_batches_and_distinct_slots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            afs_root = tmp_p / "afs_condor" / "stage15_fasernu04_material"
            eos_root = tmp_p / "fake_eos" / "stage15_fasernu04_material"

            def _fake_check_output(cmd: list[str], text: bool = True) -> str:
                if cmd[0] == "condor_status":
                    return FAKE_CONDOR_STATUS
                if cmd[0] == "condor_q":
                    return FAKE_CONDOR_Q
                raise AssertionError(f"condor_submit must NEVER be called in dry-run: {cmd}")

            selected_for_prod: list[str] = []
            with mock.patch.object(s15_sub.subprocess, "check_output", side_effect=_fake_check_output):
                for batch, exp_jobs, exp_flavour, slot in (
                    ("canary", 10, "microcentury", 1),
                    ("scan3st", 112, "longlunch", 1),
                    ("scan4st", 140, "longlunch", 2),
                    ("mc24", 100, "longlunch", 3),
                ):
                    with self.subTest(batch=batch):
                        buf_out, buf_err = io.StringIO(), io.StringIO()
                        with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                            rc = s15_sub.main(
                                [
                                    "--batch",
                                    batch,
                                    "--schedd-slot",
                                    str(slot),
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
                        self.assertFalse(manifest["batches"][0]["submitted"])
                        self.assertNotIn(manifest["schedd"], ("bigbird20.cern.ch", "bigbird21.cern.ch"))
                        if batch in ("scan3st", "scan4st", "mc24"):
                            selected_for_prod.append(manifest["schedd"])

            # S15-B1, S15-B2, S15-B3 landed on 3 strictly distinct healthy schedds!
            self.assertEqual(len(set(selected_for_prod)), 3)
            self.assertEqual(
                selected_for_prod,
                ["bigbird24.cern.ch", "bigbird25.cern.ch", "bigbird26.cern.ch"],
            )

    def test_retry_missing_and_reject_eos_or_excluded_schedds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            afs_root = tmp_p / "afs_condor" / "stage15_fasernu04_material"
            eos_root = tmp_p / "fake_eos" / "stage15_fasernu04_material"

            def _fake_check_output(cmd: list[str], text: bool = True) -> str:
                if cmd[0] == "condor_status":
                    return FAKE_CONDOR_STATUS
                if cmd[0] == "condor_q":
                    return FAKE_CONDOR_Q
                raise AssertionError(f"Unexpected command: {cmd}")

            with mock.patch.object(s15_sub.subprocess, "check_output", side_effect=_fake_check_output):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    rc0 = s15_sub.main(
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
                for t in tasks[:6]:
                    out_d = Path(t["output_dir"])
                    (out_d / "compact.root").write_bytes(b"ROOT_STUB")
                    (out_d / "summary.json").write_text(json.dumps({"status": "ok"}))

                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    rc1 = s15_sub.main(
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
                self.assertEqual(retry_manifest["total_jobs"], 4)
                retry_sub = (afs_root / "canary_retry1" / "canary_retry1.sub").read_text()
                self.assertIn("queue 4", retry_sub)
                self.assertNotIn("/eos/", retry_sub)

                worker_src = REPO_ROOT / "scripts" / "stage13_gun_worker.sh"
                for bad in ("bigbird20.cern.ch", "bigbird21.cern.ch"):
                    with self.assertRaisesRegex(RuntimeError, "HARD EXCLUDED"):
                        s15_sub.write_and_submit_batch(
                            batch_id="S15-B0",
                            batch_name="canary",
                            worker_src=worker_src,
                            tasks=tasks,
                            eos_batch_dir=tmp_p / "res" / "b",
                            afs_batch_dir=tmp_p / "afs" / "b",
                            flavour="microcentury",
                            memory_mb=4000,
                            disk_gb=8,
                            schedd=bad,
                            do_submit=False,
                        )
                with self.assertRaisesRegex(RuntimeError, "/eos/"):
                    s15_sub.write_and_submit_batch(
                        batch_id="S15-B0",
                        batch_name="canary",
                        worker_src=worker_src,
                        tasks=tasks,
                        eos_batch_dir=tmp_p / "res" / "b",
                        afs_batch_dir=tmp_p / "eos" / "bad_submit_dir",
                        flavour="microcentury",
                        memory_mb=4000,
                        disk_gb=8,
                        schedd="bigbird24.cern.ch",
                        do_submit=False,
                    )


class TestStage15RunnerAndWorkerBackwardCompat(unittest.TestCase):
    def test_stage15_material_flag_cli_and_frame_resolution(self) -> None:
        # Backward compat: omitted flags preserve Stage 13 & Stage 14 behavior identically
        self.assertEqual(gun_runner.resolve_frame_and_material("rotated"), (True, "RotatedInput"))
        self.assertEqual(
            gun_runner.resolve_frame_and_material("unrotated"),
            (False, gun_runner.DEFAULT_UNROTATED_MATERIAL_SOURCE),
        )
        self.assertEqual(
            gun_runner.resolve_frame_and_material("unrotated", use_fixed_4st_material_map=True),
            (False, "UnrotatedInput"),
        )
        # Stage 15 complete FASERNU-04 resolves RotatedInput / UnrotatedInput
        self.assertEqual(
            gun_runner.resolve_frame_and_material("rotated", use_complete_fasernu04_material_map=True),
            (True, "RotatedInput"),
        )
        self.assertEqual(
            gun_runner.resolve_frame_and_material("unrotated", use_complete_fasernu04_material_map=True),
            (False, "UnrotatedInput"),
        )
        self.assertEqual(
            gun_runner.resolve_frame_and_material(
                "rotated",
                use_complete_fasernu04_material_map=True,
                material_map_rot="/tmp/material-maps-fasernu04-complete-rotated-rowmajor.json.gz",
                material_map_unrot="/tmp/material-maps-fasernu04-complete.json.gz",
            ),
            (True, "/tmp/material-maps-fasernu04-complete-rotated-rowmajor.json.gz"),
        )
        self.assertEqual(
            gun_runner.resolve_frame_and_material(
                "unrotated",
                use_complete_fasernu04_material_map=True,
                material_map_rot="/tmp/material-maps-fasernu04-complete-rotated-rowmajor.json.gz",
                material_map_unrot="/tmp/material-maps-fasernu04-complete.json.gz",
            ),
            (False, "/tmp/material-maps-fasernu04-complete.json.gz"),
        )
        # Half-rotated complete maps rejected fail-fast
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            gun_runner.resolve_frame_and_material(
                "rotated",
                use_complete_fasernu04_material_map=True,
                material_map_rot="/tmp/material-maps-fasernu04-complete.json.gz",
            )
        with self.assertRaisesRegex(ValueError, "half-rotated"):
            gun_runner.resolve_frame_and_material(
                "unrotated",
                use_complete_fasernu04_material_map=True,
                material_map_unrot="/tmp/material-maps-fasernu04-complete-rotated-rowmajor.json.gz",
            )

        # CLI defaults stay None; --use / --no-use toggle cleanly
        parser = gun_runner.build_arg_parser()
        base_args = [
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
        ns_def = parser.parse_args(base_args)
        self.assertIsNone(ns_def.use_complete_fasernu04_material_map)
        ns_on = parser.parse_args(base_args + ["--use-complete-fasernu04-material-map"])
        self.assertIs(ns_on.use_complete_fasernu04_material_map, True)
        ns_off = parser.parse_args(base_args + ["--no-use-complete-fasernu04-material-map"])
        self.assertIs(ns_off.use_complete_fasernu04_material_map, False)

    def test_stage15_flags_and_resolved_material_verification(self) -> None:
        # Stage 13 flags untouched when options are None
        self.assertEqual(gun_runner.apply_stage14_overlay_flags(_FakeOverlayFlags(profile="stage13")), {})
        # Stage 14 flags still work identically
        s14 = _FakeOverlayFlags(profile="stage14")
        snap14 = gun_runner.apply_stage14_overlay_flags(s14, use_fixed_4st_material_map=True)
        self.assertNotIn("TrackingGeometry.UseCompleteFASERNU04MaterialMap", snap14)
        self.assertTrue(snap14["TrackingGeometry.UseFixed4StMaterialMap"])
        # Requesting Stage 15 on Stage 14 overlay fails fast
        with self.assertRaisesRegex(RuntimeError, "UseCompleteFASERNU04MaterialMap"):
            gun_runner.apply_stage14_overlay_flags(s14, use_complete_fasernu04_material_map=True)

        # Stage 15 overlay flags applied & verified
        s15 = _FakeOverlayFlags(profile="stage15")
        snap15 = gun_runner.apply_stage14_overlay_flags(s15, use_complete_fasernu04_material_map=True)
        self.assertTrue(snap15["TrackingGeometry.UseCompleteFASERNU04MaterialMap"])
        self.assertFalse(snap15["FaserActs.StripIFTInRefit"])
        self.assertAlmostEqual(snap15["FaserActs.SeedBField4StTesla"], 0.48236)

        # 3-way A/B fallback: Stage 15 overlay with --no-use-complete-fasernu04-material-map
        snap_ab = gun_runner.apply_stage14_overlay_flags(
            s15,
            use_complete_fasernu04_material_map=False,
            use_fixed_4st_material_map=True,
        )
        self.assertFalse(snap_ab["TrackingGeometry.UseCompleteFASERNU04MaterialMap"])
        self.assertTrue(snap_ab["TrackingGeometry.UseFixed4StMaterialMap"])

        # Effective material map resolution guard (basename-only + frame parity!)
        ok_rot = gun_runner.verify_effective_material_map_resolution(
            resolved_material_map="/tmp/faser_rotated_material_abc/material-maps-fasernu04-complete-rotated-rowmajor.json",
            material_source="RotatedInput",
            geometry_rotation=True,
            use_complete_fasernu04_material_map=True,
        )
        self.assertTrue(ok_rot["verified"])
        self.assertEqual(ok_rot["resolved_basename"], "material-maps-fasernu04-complete-rotated-rowmajor.json")

        # Unrotated inside `_expandGzipMaterialMap`'s `faser_rotated_material_*` temp dir MUST pass!
        ok_unrot = gun_runner.verify_effective_material_map_resolution(
            resolved_material_map="/tmp/faser_rotated_material_abc/material-maps-fasernu04-complete.json",
            material_source="UnrotatedInput",
            geometry_rotation=False,
            use_complete_fasernu04_material_map=True,
        )
        self.assertTrue(ok_unrot["verified"])
        self.assertEqual(ok_unrot["resolved_basename"], "material-maps-fasernu04-complete.json")

        # Rotated rejects unrotated complete map, colmajor map, and legacy map in misleading parent dir
        for bad_rot_path in (
            "/tmp/material-maps-fasernu04-complete.json",
            "/tmp/material-maps-fasernu04-complete-rotated-colmajor.json",
            "/tmp/material-maps-fasernu04-complete-rotated-rowmajor/material-maps-alma9-rotated-rowmajor.json",
            "/tmp/material-maps-alma9-4st-fixed-rotated-rowmajor.json",
        ):
            with self.subTest(bad_rot_path=bad_rot_path):
                with self.assertRaises(RuntimeError):
                    gun_runner.verify_effective_material_map_resolution(
                        resolved_material_map=bad_rot_path,
                        material_source="RotatedInput",
                        geometry_rotation=True,
                        use_complete_fasernu04_material_map=True,
                    )

        # Unrotated rejects rotated complete map and legacy map in misleading parent dir
        for bad_unrot_path in (
            "/tmp/material-maps-fasernu04-complete-rotated-rowmajor.json",
            "/tmp/material-maps-fasernu04-complete/material-maps-alma9.json",
        ):
            with self.subTest(bad_unrot_path=bad_unrot_path):
                with self.assertRaises(RuntimeError):
                    gun_runner.verify_effective_material_map_resolution(
                        resolved_material_map=bad_unrot_path,
                        material_source="UnrotatedInput",
                        geometry_rotation=False,
                        use_complete_fasernu04_material_map=True,
                    )

        with self.assertRaisesRegex(RuntimeError, "empty"):
            gun_runner.verify_effective_material_map_resolution(
                resolved_material_map="",
                material_source="RotatedInput",
                geometry_rotation=True,
                use_complete_fasernu04_material_map=True,
            )
        # No-op when use_complete_fasernu04_material_map is None (Stage 13/14 compat)
        noop_res = gun_runner.verify_effective_material_map_resolution(
            resolved_material_map="/tmp/material-maps-alma9-rotated-rowmajor.json",
            material_source="RotatedInput",
            geometry_rotation=True,
            use_complete_fasernu04_material_map=None,
        )
        self.assertEqual(noop_res["required_token"], "")

        # Overlay .so check on exp_stage15_fasernu04_material/run
        ov15 = "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/builds/exp_stage15_fasernu04_material/run"
        libs_ok = [
            f"{ov15}/lib/libFaserActsGeometry.so",
            f"{ov15}/lib/libFaserActsKalmanFilter.so",
        ]
        res_ov = gun_runner.assert_overlay_libs_loaded(
            libs_ok,
            overlay_run=ov15,
            require_overlay=True,
        )
        self.assertTrue(res_ov["verified"])

    def test_gun_worker_forwarding_and_bash_syntax(self) -> None:
        worker = REPO_ROOT / "scripts" / "stage13_gun_worker.sh"
        txt = worker.read_text()
        self.assertIn('"use_complete_fasernu04_material_map": ""', txt)
        self.assertIn("--use-complete-fasernu04-material-map", txt)
        self.assertIn("--no-use-complete-fasernu04-material-map", txt)
        self.assertGreater(txt.find("asetup.sh"), txt.find("\nset --\n"))
        self.assertGreater(
            txt.find('source "${CALYPSO_OVERLAY_RUN}/setup.sh"'),
            txt.find('source "${CALYPSO_RUN}/setup.sh"'),
        )
        proc = subprocess.run(["bash", "-n", str(worker)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)


class TestStage15WrapupSsdStagingAndSyntax(unittest.TestCase):
    def test_wrapup_dry_run_afs_sub_ssd_staging_and_bash_n(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            afs_root = tmp_p / "afs_condor" / "stage15_fasernu04_material"
            eos_root = tmp_p / "fake_eos" / "stage15_fasernu04_material"

            def _fake_check_output(cmd: list[str], text: bool = True) -> str:
                if cmd[0] == "condor_status":
                    return FAKE_CONDOR_STATUS
                if cmd[0] == "condor_q":
                    return FAKE_CONDOR_Q
                raise AssertionError(f"condor_submit must NEVER be called in dry-run: {cmd}")

            with mock.patch.object(s15_sub.subprocess, "check_output", side_effect=_fake_check_output):
                # Hard-reject bigbird20 & bigbird21 on wrapup CLI
                for bad in ("bigbird20.cern.ch", "bigbird21.cern.ch"):
                    with self.assertRaisesRegex(RuntimeError, "HARD EXCLUDED"):
                        s15_wrap.main(
                            [
                                "--dry-run",
                                "--allow-unbuilt",
                                "--schedd",
                                bad,
                                "--results-root",
                                str(eos_root),
                                "--afs-submit-root",
                                str(afs_root),
                            ]
                        )

                buf_out, buf_err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                    rc = s15_wrap.main(
                        [
                            "--dry-run",
                            "--allow-unbuilt",
                            "--results-root",
                            str(eos_root),
                            "--afs-submit-root",
                            str(afs_root),
                        ]
                    )
                self.assertEqual(rc, 0)

            sub_file = afs_root / "wrapup" / "stage15_wrapup.sub"
            wrapper_file = afs_root / "wrapup" / "run_wrapup.sh"
            manifest_file = eos_root / "condor_manifest_wrapup.json"

            self.assertTrue(sub_file.is_file())
            self.assertTrue(wrapper_file.is_file())
            self.assertTrue(manifest_file.is_file())

            # Validate AFS-only .sub constraints
            sub_txt = sub_file.read_text()
            self.assertNotIn("/eos/", sub_txt)
            self.assertIn("request_cpus = 8", sub_txt)
            self.assertIn("request_memory = 16000", sub_txt)
            self.assertIn("request_disk = 8000000", sub_txt)
            self.assertIn('+JobFlavour = "longlunch"', sub_txt)
            self.assertIn("should_transfer_files = NO", sub_txt)
            self.assertIn("getenv = False", sub_txt)
            self.assertIn("queue 1", sub_txt)

            # Validate shell syntax via `bash -n`
            proc = subprocess.run(["bash", "-n", str(wrapper_file)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)

            # Validate SSD staging strictly precedes sourcing LCG_107
            sh_txt = wrapper_file.read_text()
            idx_stage = sh_txt.find('LOCAL_STAGE="${WORK_ROOT}/local_stage"')
            idx_lcg = sh_txt.find("LCG_107/x86_64-el9-gcc13-opt/setup.sh")
            self.assertGreater(idx_stage, 0)
            self.assertGreater(idx_lcg, idx_stage)

            # Verify every mandatory Stage 15 asset is staged onto local SSD before LCG_107
            pre_lcg = sh_txt[:idx_lcg]
            for token in (
                "stage_py_dir analysis",
                "stage_py_dir configs",
                "stage_py_dir scripts",
                'stage_dir_tree "$FASER_MPL_STYLE_SRC" "$LOCAL_STYLE_SRC"',
                "stage15_crlb_engine",
                "wafer_geometry_FASERNU04.json",
                "material-maps-fasernu04-complete-rotated-rowmajor.json",
                "g4_fasernu04_2d_raytrace.json.gz",
                "stage_json_or_gz",
                "${G4_RAY_BASE%.gz}",
                "${ACTS_MAT_BASE%.gz}",
                "crlb_grid_stage15.json",
                "stage14_summary.json",
                "stage13_summary.json",
                "validation_summary.json",
            ):
                self.assertIn(token, pre_lcg, f"Expected SSD staging token {token!r} before LCG_107")

            # Verify analyze & figures CLI invocation and PID-scoped atomic wrapup_status.json
            self.assertIn("--mode full", sh_txt)
            self.assertIn('--n-boot "$N_BOOT"', sh_txt)
            self.assertIn('--workers "$CPUS"', sh_txt)
            self.assertIn("stage15_analyze.py", sh_txt)
            self.assertIn("stage15_figures.py", sh_txt)
            self.assertIn("stage15_fasernu04_material_report.pdf", sh_txt)
            self.assertIn('"batch_id": "S15-B4"', sh_txt)
            self.assertIn('tmp_p = out_p.with_name(f".{out_p.name}.tmp.{os.getpid()}")', sh_txt)
            self.assertIn("tmp_p.replace(out_p)", sh_txt)

            manifest = json.loads(manifest_file.read_text())
            self.assertEqual(manifest["batch_id"], "S15-B4")
            self.assertEqual(manifest["schedd"], "bigbird24.cern.ch")
            self.assertEqual(manifest["expected_b1_shards"], 112)
            self.assertEqual(manifest["expected_b2_shards"], 140)
            self.assertEqual(manifest["expected_mc24_shards"], 100)
            self.assertFalse(manifest["submitted"])

    def test_wrapup_json_or_gz_resolution_and_decompression(self) -> None:
        self.assertEqual(
            s15_wrap.S15_G4_2D_RAYTRACE_DEFAULT.name,
            "g4_fasernu04_2d_raytrace.json.gz",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Case 1: .json.gz-only on disk (default M0a output) resolves from either .json or .json.gz request
            gz_only_dir = root / "gz_only"
            gz_only_dir.mkdir()
            ray_gz = gz_only_dir / "g4_fasernu04_2d_raytrace.json.gz"
            mat_gz = gz_only_dir / "material-maps-fasernu04-complete-rotated-rowmajor.json.gz"
            with gzip.open(ray_gz, "wt", encoding="utf-8") as fout:
                json.dump({"schema_version": 2, "ok": True}, fout)
            with gzip.open(mat_gz, "wt", encoding="utf-8") as fout:
                json.dump({"Surfaces": {"entries": []}}, fout)

            self.assertEqual(
                s15_wrap.resolve_json_or_gz(gz_only_dir / "g4_fasernu04_2d_raytrace.json"),
                ray_gz,
            )
            self.assertEqual(s15_wrap.resolve_json_or_gz(ray_gz), ray_gz)
            self.assertEqual(
                s15_wrap.resolve_json_or_gz(
                    gz_only_dir / "material-maps-fasernu04-complete-rotated-rowmajor.json"
                ),
                mat_gz,
            )

            # Case 2: .json-only on disk resolves from either .json.gz or .json request
            json_only_dir = root / "json_only"
            json_only_dir.mkdir()
            ray_json = json_only_dir / "g4_fasernu04_2d_raytrace.json"
            mat_json = json_only_dir / "material-maps-fasernu04-complete-rotated-rowmajor.json"
            ray_json.write_text('{"schema_version": 2, "plain": true}\n', encoding="utf-8")
            mat_json.write_text('{"Surfaces": {"entries": []}}\n', encoding="utf-8")

            self.assertEqual(
                s15_wrap.resolve_json_or_gz(json_only_dir / "g4_fasernu04_2d_raytrace.json.gz"),
                ray_json,
            )
            self.assertEqual(s15_wrap.resolve_json_or_gz(ray_json), ray_json)
            self.assertEqual(
                s15_wrap.resolve_json_or_gz(
                    json_only_dir / "material-maps-fasernu04-complete-rotated-rowmajor.json.gz"
                ),
                mat_json,
            )

            # Case 3: Neither exists -> returns original path so verify_wrapup_inputs reports it cleanly
            missing_p = root / "nonexistent.json.gz"
            self.assertEqual(s15_wrap.resolve_json_or_gz(missing_p), missing_p)

            # Case 4: Live bash test of stage_json_or_gz helper extracted from generated run_wrapup.sh
            sh_txt = s15_wrap.build_wrapup_shell_script(
                cpus=8,
                n_boot=10000,
                results_root=root / "res",
                analyze_script=root / "a.py",
                figures_script=root / "f.py",
                s15_b1_dir=root / "b1",
                s15_b1_manifest=root / "b1.json",
                expected_b1_shards=112,
                s15_b2_dir=root / "b2",
                s15_b2_manifest=root / "b2.json",
                expected_b2_shards=140,
                s15_b3_dir=root / "b3",
                expected_mc24_shards=100,
                canary_dir=root / "c",
                canary_manifest=root / "c.json",
                stage14_summary=root / "s14.json",
                stage14_crlb_grid=root / "g14.json",
                s14_b1_dir=root / "s14b1",
                stage13_summary=root / "s13.json",
                stage13_crlb_grid=root / "g13.json",
                s13_b1_dir=root / "s13b1",
                stage12_summary=root / "s12.json",
                crlb_bin=root / "crlb",
                crlb_grid=root / "g15.json",
                acts_material=mat_gz,
                wafer_geom=root / "w.json",
                field_map=root / "fm.root",
                g4_raytrace=ray_gz,
                figures_only=False,
                skip_crlb_run=False,
                allow_partial=False,
            )
            idx_fn_start = sh_txt.find("stage_file() {")
            idx_fn_end = sh_txt.find('echo "[$(date -u +%FT%TZ)] Staging repo Python modules')
            self.assertGreater(idx_fn_start, 0)
            self.assertGreater(idx_fn_end, idx_fn_start)
            helper_block = sh_txt[idx_fn_start:idx_fn_end]
            out_dir = root / "staged_out"
            out_dir.mkdir()
            test_bash = (
                "set -euo pipefail\n"
                + helper_block
                + f'\nstage_json_or_gz "{ray_gz}" "{out_dir}/g4_fasernu04_2d_raytrace.json"\n'
                + f'stage_json_or_gz "{ray_json}" "{out_dir}/plain_raytrace.json"\n'
            )
            proc = subprocess.run(["bash", "-c", test_bash], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertEqual(
                json.loads((out_dir / "g4_fasernu04_2d_raytrace.json").read_text()),
                {"schema_version": 2, "ok": True},
            )
            self.assertEqual(
                json.loads((out_dir / "plain_raytrace.json").read_text()),
                {"schema_version": 2, "plain": True},
            )


if __name__ == "__main__":
    unittest.main()
