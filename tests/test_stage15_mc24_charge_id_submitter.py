#!/usr/bin/env python3
"""Unit tests for Stage 15 MC24 Muon Charge-ID HTCondor submitter & AFS-only guardrails."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import scripts.submit_stage15_mc24_charge_id as sub_mod


FAKE_CONDOR_STATUS = "\n".join(
    [
        "bigbird20.cern.ch bigbird20.cern.ch 0 0 10000",
        "bigbird21.cern.ch bigbird21.cern.ch 0 0 10000",
        "bigbird15.cern.ch bigbird15.cern.ch 120 10 10000",
        "bigbird18.cern.ch bigbird18.cern.ch 200 20 10000",
        "bigbird19.cern.ch bigbird19.cern.ch 450 80 10000",
    ]
)


def _mock_check_output(cmd, text=True, **kwargs):
    if cmd[0] == "condor_status":
        return FAKE_CONDOR_STATUS
    if cmd[0] == "condor_q":
        schedd = cmd[2]
        return f"Total for query on {schedd}: 0 jobs; 0 completed, 0 removed, 0 idle, 0 running\n"
    raise AssertionError(f"Unexpected subprocess call: {cmd!r}")


class TestStage15MC24ChargeIdSubmitter(unittest.TestCase):
    def test_canary_task_table(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tasks = sub_mod.build_canary_tasks(results_root=root)
            self.assertEqual(len(tasks), 2)
            self.assertEqual(sum(t["n_events"] for t in tasks), 4000)
            self.assertEqual({t["dataset_id"] for t in tasks}, {100047, 100048})
            for t in tasks:
                self.assertEqual(t["file_id"], 0)
                self.assertEqual(t["skip_events"], 0)
                self.assertEqual(t["n_events"], 2000)
                self.assertEqual(t["n_subchunks"], 4)
                self.assertEqual(t["cpus"], 4)
                self.assertIn("00000-00049-s0013-RDO.root", t["input_file"])

    def test_prod_task_table_exact_500k_balance_and_nonoverlap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tasks = sub_mod.build_prod_tasks(results_root=root)
            self.assertEqual(len(tasks), 100)
            self.assertEqual(sum(t["n_events"] for t in tasks), 500_000)

            n_100047 = sum(1 for t in tasks if t["dataset_id"] == 100047)
            n_100048 = sum(1 for t in tasks if t["dataset_id"] == 100048)
            self.assertEqual(n_100047, 50)
            self.assertEqual(n_100048, 50)

            # Verify 5 files per DSID, each covering [0, 50000) in 10 x 5000 contiguous ranges
            by_key: dict[tuple[int, int], list[tuple[int, int]]] = {}
            for t in tasks:
                self.assertEqual(t["n_events"], 5000)
                self.assertEqual(t["n_subchunks"], 4)
                self.assertEqual(t["cpus"], 4)
                key = (t["dataset_id"], t["file_id"])
                by_key.setdefault(key, []).append((t["skip_events"], t["skip_events"] + t["n_events"]))

            self.assertEqual(len(by_key), 10)
            for dsid in (100047, 100048):
                for fid in range(5):
                    intervals = sorted(by_key[(dsid, fid)])
                    self.assertEqual(len(intervals), 10)
                    expected = [(k * 5000, (k + 1) * 5000) for k in range(10)]
                    self.assertEqual(intervals, expected)

            # Unique task_ids & output_dirs
            self.assertEqual(len({t["task_id"] for t in tasks}), 100)
            self.assertEqual(len({t["output_dir"] for t in tasks}), 100)

    def test_hard_exclude_bigbird20_and_21(self) -> None:
        self.assertTrue(sub_mod.is_hard_excluded_schedd("bigbird20.cern.ch"))
        self.assertTrue(sub_mod.is_hard_excluded_schedd("bigbird21.cern.ch"))
        self.assertTrue(sub_mod.is_hard_excluded_schedd("bigbird20"))
        self.assertTrue(sub_mod.is_hard_excluded_schedd("bigbird21"))
        self.assertFalse(sub_mod.is_hard_excluded_schedd("bigbird15.cern.ch"))

        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"
            for bad_schedd in ("bigbird20.cern.ch", "bigbird21.cern.ch", "bigbird20", "bigbird21"):
                with self.assertRaises(RuntimeError):
                    sub_mod.main(
                        [
                            "--batch",
                            "canary",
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
    def test_canary_and_prod_dry_run_afs_only_sub_and_multi_schedd(self, _mock_co) -> None:
        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"

            # Canary dry-run
            rc = sub_mod.main(
                [
                    "--batch",
                    "canary",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            c_manifest = json.loads((res_root / "condor_manifest_canary.json").read_text())
            self.assertEqual(c_manifest["total_jobs"], 2)
            self.assertEqual(c_manifest["total_events"], 4000)
            self.assertEqual(c_manifest["schedds"], ["bigbird15.cern.ch"])
            self.assertNotIn("bigbird20.cern.ch", c_manifest["schedds"])
            self.assertNotIn("bigbird21.cern.ch", c_manifest["schedds"])

            c_sub = Path(c_manifest["batches"][0]["submit_file"]).read_text()
            self.assertNotIn("/eos/", c_sub)
            self.assertIn("should_transfer_files = NO", c_sub)
            self.assertIn("getenv = False", c_sub)
            self.assertIn("request_cpus = 4", c_sub)
            self.assertIn("request_memory = 8000", c_sub)
            self.assertIn('+JobFlavour = "longlunch"', c_sub)
            self.assertIn("queue 2", c_sub)

            # Prod dry-run (100 jobs spread across 2 distinct non-excluded schedds)
            rc = sub_mod.main(
                [
                    "--batch",
                    "prod",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            p_manifest = json.loads((res_root / "condor_manifest_prod.json").read_text())
            self.assertEqual(p_manifest["total_jobs"], 100)
            self.assertEqual(p_manifest["total_events"], 500_000)
            self.assertEqual(len(p_manifest["schedds"]), 2)
            self.assertEqual(p_manifest["schedds"], ["bigbird15.cern.ch", "bigbird18.cern.ch"])
            self.assertEqual(len(p_manifest["batches"]), 2)
            self.assertEqual([b["n_jobs"] for b in p_manifest["batches"]], [50, 50])

            for b in p_manifest["batches"]:
                sub_txt = Path(b["submit_file"]).read_text()
                self.assertNotIn("/eos/", sub_txt)
                self.assertIn("should_transfer_files = NO", sub_txt)
                self.assertIn("getenv = False", sub_txt)
                self.assertIn("request_cpus = 4", sub_txt)
                self.assertIn("request_memory = 8000", sub_txt)
                self.assertIn('+JobFlavour = "longlunch"', sub_txt)
                self.assertIn("queue 50", sub_txt)

    @mock.patch("subprocess.check_output", side_effect=_mock_check_output)
    def test_retry_missing_selects_only_incomplete_shards(self, _mock_co) -> None:
        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"

            # Initial prod dry-run creates frozen tasks.json
            rc = sub_mod.main(
                [
                    "--batch",
                    "prod",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)

            all_tasks = json.loads((res_root / "batches" / "prod" / "tasks.json").read_text())
            self.assertEqual(len(all_tasks), 100)

            # Mark 97 shards complete, leave 3 defective:
            #   idx 0: missing completely
            #   idx 1: summary.json has status="failed"
            #   idx 2: compact.root is empty (0 bytes)
            for idx, t in enumerate(all_tasks):
                od = Path(t["output_dir"])
                od.mkdir(parents=True, exist_ok=True)
                if idx == 0:
                    continue
                if idx == 1:
                    (od / "summary.json").write_text(json.dumps({"status": "failed", "n_events": 5000}))
                    (od / "compact.root").write_bytes(b"ROOT")
                    continue
                if idx == 2:
                    (od / "summary.json").write_text(json.dumps({"status": "ok", "n_events": 5000}))
                    (od / "compact.root").write_bytes(b"")
                    continue
                (od / "summary.json").write_text(json.dumps({"status": "ok", "n_events": 5000}))
                (od / "compact.root").write_bytes(b"ROOT_OK")

            rc = sub_mod.main(
                [
                    "--batch",
                    "prod",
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
            r_manifest = json.loads((res_root / "condor_manifest_prod_retry1.json").read_text())
            self.assertEqual(r_manifest["mode"], "retry_dry_run")
            self.assertEqual(r_manifest["total_jobs"], 3)
            self.assertEqual(r_manifest["total_events"], 15_000)

            retry_tasks = json.loads((res_root / "batches" / "prod_retry1" / "tasks.json").read_text())
            self.assertEqual(
                [t["task_id"] for t in retry_tasks],
                [all_tasks[0]["task_id"], all_tasks[1]["task_id"], all_tasks[2]["task_id"]],
            )
            for b in r_manifest["batches"]:
                sub_txt = Path(b["submit_file"]).read_text()
                self.assertNotIn("/eos/", sub_txt)

    @mock.patch("subprocess.check_output", side_effect=_mock_check_output)
    def test_wrapup_dry_run_ssd_staging_and_afs_only_sub(self, _mock_co) -> None:
        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"
            rc = sub_mod.main(
                [
                    "--batch",
                    "wrapup",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            w_manifest = json.loads((res_root / "condor_manifest_wrapup.json").read_text())
            self.assertEqual(w_manifest["cpus"], 8)
            self.assertEqual(w_manifest["memory_mb"], 16000)
            self.assertEqual(w_manifest["flavour"], "longlunch")
            self.assertEqual(w_manifest["schedd"], "bigbird15.cern.ch")

            sub_txt = Path(w_manifest["submit_file"]).read_text()
            self.assertNotIn("/eos/", sub_txt)
            self.assertIn("should_transfer_files = NO", sub_txt)
            self.assertIn("getenv = False", sub_txt)
            self.assertIn("request_cpus = 8", sub_txt)
            self.assertIn("request_memory = 16000", sub_txt)

            wrapper_txt = Path(w_manifest["wrapper_script"]).read_text()
            idx_stage = wrapper_txt.index('stage_dir_tree "$FASER_MPL_STYLE_SRC" "$LOCAL_STYLE_SRC"')
            idx_lcg = wrapper_txt.index(f"source {sub_mod.LCG_SETUP}")
            self.assertLess(idx_stage, idx_lcg, "Must stage faser-mpl-style BEFORE sourcing LCG_107")
            self.assertIn("stage15_mc24_charge_id.py", wrapper_txt)
            self.assertIn("stage15_mc24_charge_id_figures.py", wrapper_txt)


if __name__ == "__main__":
    unittest.main()
