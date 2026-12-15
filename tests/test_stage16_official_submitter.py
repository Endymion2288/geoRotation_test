#!/usr/bin/env python3
"""Unit tests for Stage 16 Official MC Pipelines & 8-Core Wrapup HTCondor Submitter."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import numpy as np

import analysis.stage16_merge_canary_compare as canary_cmp
import scripts.submit_stage15_mc24_charge_id as s15_mod
import scripts.submit_stage16_official as s16_mod


FAKE_CONDOR_STATUS = "\n".join(
    [
        "bigbird20.cern.ch bigbird20.cern.ch 0 0 10000",
        "bigbird21.cern.ch bigbird21.cern.ch 0 0 10000",
        "bigbird10.cern.ch bigbird10.cern.ch 100 5 10000",
        "bigbird11.cern.ch bigbird11.cern.ch 150 10 10000",
        "bigbird17.cern.ch bigbird17.cern.ch 200 15 10000",
        "bigbird19.cern.ch bigbird19.cern.ch 250 20 10000",
        "bigbird18.cern.ch bigbird18.cern.ch 400 60 10000",
    ]
)


def _mock_check_output(cmd, text=True, **kwargs):
    if cmd[0] == "condor_status":
        return FAKE_CONDOR_STATUS
    if cmd[0] == "condor_q":
        schedd = cmd[2]
        return f"Total for query on {schedd}: 0 jobs; 0 completed, 0 removed, 0 idle, 0 running\n"
    raise AssertionError(f"Unexpected subprocess call: {cmd!r}")


class TestStage16OfficialSubmitter(unittest.TestCase):
    def test_official_canary_task_table(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tasks = s16_mod.build_official_canary_tasks(results_root=root)
            self.assertEqual(len(tasks), 4)
            self.assertEqual(sum(t["n_events"] for t in tasks), 7000)

            by_dsid = {t["dataset_id"]: t for t in tasks}
            self.assertEqual(set(by_dsid), {100047, 110038, 111245, 100020})

            t_mu = by_dsid[100047]
            self.assertEqual(t_mu["mode"], "mc24_mu_refresh")
            self.assertEqual(t_mu["geom"], "TI12MC04")
            self.assertFalse(t_mu["use_no_ift"])
            self.assertEqual(t_mu["builds"], ["s16_unrot", "s16_rot"])
            self.assertEqual((t_mu["file_id"], t_mu["skip_events"], t_mu["n_events"]), (0, 0, 2000))
            self.assertEqual(t_mu["compact_filename"], "compact.root")

            t_38 = by_dsid[110038]
            self.assertEqual(t_38["mode"], "official_e")
            self.assertEqual(t_38["geom"], "TI12MC04")
            self.assertTrue(t_38["use_no_ift"])
            self.assertEqual(t_38["builds"], ["official_master", "s16_unrot", "s16_rot"])
            self.assertEqual((t_38["file_id"], t_38["skip_events"], t_38["n_events"]), (0, 0, 2000))
            self.assertEqual(t_38["compact_filename"], "official_e_compact.root")
            self.assertIn("110038-00000-00003-master_dev-RDO.root", t_38["input_file"])

            t_45 = by_dsid[111245]
            self.assertEqual(t_45["mode"], "official_e")
            self.assertEqual(t_45["geom"], "TI12MC04")
            self.assertTrue(t_45["use_no_ift"])
            self.assertEqual((t_45["file_id"], t_45["skip_events"], t_45["n_events"]), (0, 0, 1000))
            self.assertIn("111245-00000-00009-s0016-RDO.root", t_45["input_file"])

            t_20 = by_dsid[100020]
            self.assertEqual(t_20["mode"], "official_e")
            self.assertEqual(t_20["geom"], "TI12MC03")
            self.assertTrue(t_20["use_no_ift"])
            self.assertEqual((t_20["file_id"], t_20["skip_events"], t_20["n_events"]), (0, 0, 2000))
            self.assertIn("100020-00000-00004-s0008-RDO.root", t_20["input_file"])

    def test_mc24_mu_refresh_exact_100_shard_alignment_with_stage15(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s15_tasks = s15_mod.build_prod_tasks(results_root=root / "s15")
            s16_tasks = s16_mod.build_mc24_mu_refresh_tasks(results_root=root / "s16")

            self.assertEqual(len(s16_tasks), 100)
            self.assertEqual(sum(t["n_events"] for t in s16_tasks), 500_000)

            s15_keys = [
                (t["dataset_id"], t["file_id"], t["skip_events"], t["n_events"], t["input_file"])
                for t in s15_tasks
            ]
            s16_keys = [
                (t["dataset_id"], t["file_id"], t["skip_events"], t["n_events"], t["input_file"])
                for t in s16_tasks
            ]
            self.assertEqual(
                s16_keys,
                s15_keys,
                "Stage 16 mc24_mu_refresh shards must align 1-to-1 with frozen Stage 15 shards",
            )
            for t in s16_tasks:
                self.assertEqual(t["mode"], "mc24_mu_refresh")
                self.assertEqual(t["geom"], "TI12MC04")
                self.assertFalse(t["use_no_ift"])
                self.assertEqual(t["builds"], ["s16_unrot", "s16_rot"])
                self.assertEqual(t["n_subchunks"], 4)
                self.assertEqual(t["cpus"], 4)
                self.assertEqual(t["compact_filename"], "compact.root")

    def test_official_mc24_e_and_mc22_e_exact_counts_and_nonoverlap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            e24_tasks = s16_mod.build_official_mc24_e_tasks(results_root=root)
            self.assertEqual(len(e24_tasks), 130)
            self.assertEqual(sum(t["n_events"] for t in e24_tasks), 90_000)

            c33 = [t for t in e24_tasks if t["dataset_id"] == 110033]
            c38 = [t for t in e24_tasks if t["dataset_id"] == 110038]
            c45 = [t for t in e24_tasks if t["dataset_id"] == 111245]
            self.assertEqual((len(c33), sum(t["n_events"] for t in c33)), (40, 20_000))
            self.assertEqual((len(c38), sum(t["n_events"] for t in c38)), (40, 20_000))
            self.assertEqual((len(c45), sum(t["n_events"] for t in c45)), (50, 50_000))
            self.assertEqual({t["n_events"] for t in c33}, {500})
            self.assertEqual({t["skip_events"] for t in c33}, {0, 500, 1000, 1500})
            self.assertEqual({t["n_events"] for t in c38}, {500})
            self.assertEqual({t["skip_events"] for t in c38}, {0, 500, 1000, 1500})
            self.assertEqual({t["n_events"] for t in c45}, {1000})
            self.assertEqual({t["skip_events"] for t in c45}, {0})
            self.assertIn("110033-00018-00019-master_dev-RDO.root", c33[-1]["input_file"])
            self.assertIn("110038-00036-00039-master_dev-RDO.root", c38[-1]["input_file"])
            self.assertIn("111245-00490-00499-s0016-RDO.root", c45[-1]["input_file"])
            for t in e24_tasks:
                self.assertEqual(t["mode"], "official_e")
                self.assertEqual(t["geom"], "TI12MC04")
                self.assertTrue(t["use_no_ift"])
                self.assertEqual(t["builds"], ["official_master", "s16_unrot", "s16_rot"])
                self.assertEqual(t["compact_filename"], "official_e_compact.root")

            e22_tasks = s16_mod.build_official_mc22_e_tasks(
                results_root=root,
                rot_material_map="/custom/rot.json",
                unrot_material_map="/custom/unrot.json",
            )
            self.assertEqual(len(e22_tasks), 32)
            self.assertEqual(sum(t["n_events"] for t in e22_tasks), 40_000)
            self.assertEqual({t["n_events"] for t in e22_tasks}, {1250})
            self.assertEqual({t["skip_events"] for t in e22_tasks}, {0, 1250})
            self.assertIn("100020-00000-00004-s0008-RDO.root", e22_tasks[0]["input_file"])
            self.assertIn("100020-00075-00079-s0008-RDO.root", e22_tasks[-1]["input_file"])
            for t in e22_tasks:
                self.assertEqual(t["mode"], "official_e")
                self.assertEqual(t["geom"], "TI12MC03")
                self.assertTrue(t["use_no_ift"])
                self.assertEqual(t["n_subchunks"], 4)
                self.assertEqual(t["builds"], ["official_master", "s16_unrot", "s16_rot"])
                self.assertEqual(t["rot_material_map"], "/custom/rot.json")
                self.assertEqual(t["unrot_material_map"], "/custom/unrot.json")
                self.assertEqual(t["compact_filename"], "official_e_compact.root")

    def test_builds_flag_parsing_and_validation(self) -> None:
        self.assertEqual(s16_mod.parse_builds_csv("s16_unrot"), ["s16_unrot"])
        self.assertEqual(s16_mod.parse_builds_csv("s16_unrot, s16_rot"), ["s16_unrot", "s16_rot"])
        self.assertEqual(
            s16_mod.parse_builds_csv("official_master,s16_unrot,s16_rot"),
            ["official_master", "s16_unrot", "s16_rot"],
        )
        with self.assertRaises(ValueError):
            s16_mod.parse_builds_csv("")
        with self.assertRaises(ValueError):
            s16_mod.parse_builds_csv("s16_unrot,s16_unrot")
        with self.assertRaises(ValueError):
            s16_mod.parse_builds_csv("unknown_build")

    def test_hard_exclude_bigbird20_and_21(self) -> None:
        self.assertTrue(s16_mod.is_hard_excluded_schedd("bigbird20.cern.ch"))
        self.assertTrue(s16_mod.is_hard_excluded_schedd("bigbird21.cern.ch"))
        self.assertTrue(s16_mod.is_hard_excluded_schedd("bigbird20"))
        self.assertTrue(s16_mod.is_hard_excluded_schedd("bigbird21"))
        self.assertFalse(s16_mod.is_hard_excluded_schedd("bigbird10.cern.ch"))

        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"
            for bad_schedd in ("bigbird20.cern.ch", "bigbird21.cern.ch", "bigbird20", "bigbird21"):
                with self.assertRaises(RuntimeError):
                    s16_mod.main(
                        [
                            "--batch",
                            "official_canary",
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
    def test_dry_run_all_worker_batches_afs_only_builds_and_multi_schedd(self, _mock_co) -> None:
        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"

            # 1) mc24_mu_refresh with single-build --builds s16_unrot across 4 schedds
            rc = s16_mod.main(
                [
                    "--batch",
                    "mc24_mu_refresh",
                    "--builds",
                    "s16_unrot",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            m_mu = json.loads((res_root / "condor_manifest_mc24_mu_refresh.json").read_text())
            self.assertEqual(m_mu["total_jobs"], 100)
            self.assertEqual(m_mu["total_events"], 500_000)
            self.assertEqual(m_mu["builds"], ["s16_unrot"])
            self.assertEqual(
                m_mu["schedds"],
                ["bigbird10.cern.ch", "bigbird11.cern.ch", "bigbird17.cern.ch", "bigbird19.cern.ch"],
            )
            self.assertNotIn("bigbird20.cern.ch", m_mu["schedds"])
            self.assertNotIn("bigbird21.cern.ch", m_mu["schedds"])
            self.assertEqual([b["n_jobs"] for b in m_mu["batches"]], [25, 25, 25, 25])
            for b in m_mu["batches"]:
                sub_txt = Path(b["submit_file"]).read_text()
                self.assertNotIn("/eos/", sub_txt)
                self.assertIn("should_transfer_files = NO", sub_txt)
                self.assertIn("getenv = False", sub_txt)
                self.assertIn('+WantOS = "el9"', sub_txt)
                self.assertIn("request_cpus = 4", sub_txt)
                self.assertIn("request_memory = 8000", sub_txt)
                self.assertIn("request_disk = 24GB", sub_txt)
                self.assertIn('+JobFlavour = "longlunch"', sub_txt)
                self.assertIn("queue 25", sub_txt)
                tasks_slice = json.loads(Path(b["tasks_json_afs"]).read_text())
                self.assertTrue(all(t["builds"] == ["s16_unrot"] for t in tasks_slice))

            # 2) official_mc24_e (130 jobs across 4 schedds)
            rc = s16_mod.main(
                [
                    "--batch",
                    "official_mc24_e",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            m_e24 = json.loads((res_root / "condor_manifest_official_mc24_e.json").read_text())
            self.assertEqual(m_e24["total_jobs"], 130)
            self.assertEqual(m_e24["total_events"], 90_000)
            self.assertEqual(len(m_e24["schedds"]), 4)
            self.assertEqual([b["n_jobs"] for b in m_e24["batches"]], [33, 33, 32, 32])
            for b in m_e24["batches"]:
                sub_txt = Path(b["submit_file"]).read_text()
                self.assertNotIn("/eos/", sub_txt)
                self.assertIn('+JobFlavour = "longlunch"', sub_txt)

            # 3) official_mc22_e (32 jobs across 2 schedds, custom material maps)
            rc = s16_mod.main(
                [
                    "--batch",
                    "official_mc22_e",
                    "--mc22-rot-material-map",
                    "/cvmfs/test/rot.json",
                    "--mc22-unrot-material-map",
                    "/cvmfs/test/unrot.json",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            m_e22 = json.loads((res_root / "condor_manifest_official_mc22_e.json").read_text())
            self.assertEqual(m_e22["total_jobs"], 32)
            self.assertEqual(m_e22["total_events"], 40_000)
            self.assertEqual(m_e22["schedds"], ["bigbird10.cern.ch", "bigbird11.cern.ch"])
            self.assertEqual([b["n_jobs"] for b in m_e22["batches"]], [16, 16])
            for b in m_e22["batches"]:
                sub_txt = Path(b["submit_file"]).read_text()
                self.assertNotIn("/eos/", sub_txt)
                self.assertIn('+JobFlavour = "longlunch"', sub_txt)
                tasks_slice = json.loads(Path(b["tasks_json_afs"]).read_text())
                self.assertTrue(all(t["geom"] == "TI12MC03" for t in tasks_slice))
                self.assertTrue(all(t["rot_material_map"] == "/cvmfs/test/rot.json" for t in tasks_slice))
                self.assertTrue(all(t["unrot_material_map"] == "/cvmfs/test/unrot.json" for t in tasks_slice))

            # 4) official_canary (4 jobs on 1 schedd)
            rc = s16_mod.main(
                [
                    "--batch",
                    "official_canary",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            m_can = json.loads((res_root / "condor_manifest_official_canary.json").read_text())
            self.assertEqual(m_can["total_jobs"], 4)
            self.assertEqual(m_can["total_events"], 7000)
            self.assertEqual(m_can["schedds"], ["bigbird10.cern.ch"])
            self.assertNotIn("/eos/", Path(m_can["batches"][0]["submit_file"]).read_text())

    @mock.patch("subprocess.check_output", side_effect=_mock_check_output)
    def test_retry_missing_selects_only_incomplete_shards(self, _mock_co) -> None:
        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"

            rc = s16_mod.main(
                [
                    "--batch",
                    "official_mc24_e",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            all_tasks = json.loads((res_root / "batches" / "official_mc24_e" / "tasks.json").read_text())
            self.assertEqual(len(all_tasks), 130)

            # Mark 126 shards complete, leave 4 defective:
            #   idx 0: missing completely
            #   idx 1: summary.json has status="failed"
            #   idx 2: official_e_compact.root is empty (0 bytes)
            #   idx 3: summary.json has mismatched builds subset (P1-3)
            for idx, t in enumerate(all_tasks):
                od = Path(t["output_dir"])
                od.mkdir(parents=True, exist_ok=True)
                nev = t["n_events"]
                if idx == 0:
                    continue
                if idx == 1:
                    (od / "summary.json").write_text(
                        json.dumps(
                            {
                                "status": "failed",
                                "mode": "official_e",
                                "n_events": nev,
                                "builds": t["builds"],
                            }
                        )
                    )
                    (od / "official_e_compact.root").write_bytes(b"ROOT")
                    continue
                if idx == 2:
                    (od / "summary.json").write_text(
                        json.dumps(
                            {
                                "status": "ok",
                                "mode": "official_e",
                                "n_events": nev,
                                "builds": t["builds"],
                            }
                        )
                    )
                    (od / "official_e_compact.root").write_bytes(b"")
                    continue
                if idx == 3:
                    (od / "summary.json").write_text(
                        json.dumps(
                            {
                                "status": "ok",
                                "mode": "official_e",
                                "n_events": nev,
                                "builds": ["s16_unrot"],
                            }
                        )
                    )
                    (od / "official_e_compact.root").write_bytes(b"ROOT_OK")
                    continue
                (od / "summary.json").write_text(
                    json.dumps(
                        {
                            "status": "ok",
                            "mode": "official_e",
                            "n_events": nev,
                            "builds": t["builds"],
                        }
                    )
                )
                (od / "official_e_compact.root").write_bytes(b"ROOT_OK")

            self.assertFalse(s16_mod.task_complete(all_tasks[3]))
            self.assertTrue(s16_mod.task_complete(all_tasks[4]))

            rc = s16_mod.main(
                [
                    "--batch",
                    "official_mc24_e",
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
            r_manifest = json.loads(
                (res_root / "condor_manifest_official_mc24_e_retry1.json").read_text()
            )
            self.assertEqual(r_manifest["mode"], "retry_dry_run")
            self.assertEqual(r_manifest["total_jobs"], 4)
            self.assertEqual(r_manifest["total_events"], 2000)

            retry_tasks = json.loads(
                (res_root / "batches" / "official_mc24_e_retry1" / "tasks.json").read_text()
            )
            self.assertEqual(
                [t["task_id"] for t in retry_tasks],
                [
                    all_tasks[0]["task_id"],
                    all_tasks[1]["task_id"],
                    all_tasks[2]["task_id"],
                    all_tasks[3]["task_id"],
                ],
            )
            for b in r_manifest["batches"]:
                self.assertNotIn("/eos/", Path(b["submit_file"]).read_text())

    @mock.patch("subprocess.check_output", side_effect=_mock_check_output)
    def test_wrapup_dry_run_ssd_staging_order_and_afs_only_sub(self, _mock_co) -> None:
        with tempfile.TemporaryDirectory() as td:
            res_root = Path(td) / "res"
            afs_root = Path(td) / "afs"
            rc = s16_mod.main(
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
            self.assertEqual(w_manifest["disk_gb"], 16)
            self.assertEqual(w_manifest["flavour"], "longlunch")
            self.assertEqual(w_manifest["schedd"], "bigbird10.cern.ch")
            self.assertNotIn("bigbird20.cern.ch", [w_manifest["schedd"]])
            self.assertNotIn("bigbird21.cern.ch", [w_manifest["schedd"]])

            sub_txt = Path(w_manifest["submit_file"]).read_text()
            self.assertNotIn("/eos/", sub_txt)
            self.assertIn("should_transfer_files = NO", sub_txt)
            self.assertIn("getenv = False", sub_txt)
            self.assertIn("request_cpus = 8", sub_txt)
            self.assertIn("request_memory = 16000", sub_txt)
            self.assertIn('+JobFlavour = "longlunch"', sub_txt)

            wrapper_txt = Path(w_manifest["wrapper_script"]).read_text()
            idx_stage_py = wrapper_txt.index("stage_py_dir analysis")
            idx_stage_style = wrapper_txt.index('stage_dir_tree "$FASER_MPL_STYLE_SRC" "$LOCAL_STYLE_SRC"')
            idx_stage_shards = wrapper_txt.index('stage_shards_if_present "$MC24_E_DIR"')
            idx_lcg = wrapper_txt.index(f"source {s16_mod.LCG_SETUP}")
            self.assertLess(idx_stage_py, idx_lcg, "Must stage repo scripts BEFORE sourcing LCG_107")
            self.assertLess(idx_stage_style, idx_lcg, "Must stage faser-mpl-style BEFORE sourcing LCG_107")
            self.assertLess(idx_stage_shards, idx_lcg, "Must stage shards BEFORE sourcing LCG_107")
            self.assertIn("stage16_matrix_analyze.py", wrapper_txt)
            self.assertIn("stage16_matrix_figures.py", wrapper_txt)

            # P0-1: figures CLI uses --matrix-json / --dataset-json, NEVER --summary-json
            self.assertIn("--matrix-json", wrapper_txt)
            self.assertIn("--dataset-json", wrapper_txt)
            self.assertNotIn("--summary-json", wrapper_txt)

            # P0-2: aligned /gun/ default paths matching submit_stage16_gun.py:77
            self.assertIn(f"GUN_MU_3ST_DIR={res_root / 'gun' / 'gun_mu_3st' / 'shards'}", wrapper_txt)
            self.assertIn(f"GUN_MU_4ST_DIR={res_root / 'gun' / 'gun_mu_4st' / 'shards'}", wrapper_txt)
            self.assertIn(f"GUN_E_3ST_DIR={res_root / 'gun' / 'gun_e_3st' / 'shards'}", wrapper_txt)
            self.assertIn(
                f"GUN_E_4ST_CANARY_DIR={res_root / 'gun' / 'gun_canary' / 'shards'}",
                wrapper_txt,
            )
            self.assertIn("stage_4st_e_canary_if_present", wrapper_txt)
            self.assertIn("s16_canary_4st_e_*", wrapper_txt)

            # Verify selective staging behavior live in bash (stages ONLY s16_canary_4st_e_*)
            mixed_src = Path(td) / "mixed_canary"
            for name in (
                "s16_canary_4st_e_pb_em",
                "s16_canary_4st_e_pb_ep",
                "s16_canary_4st_mu_25GeV_mum",
                "s16_canary_3st_mu_100GeV_mup",
                "s16_canary_3st_e_100GeV_ep",
            ):
                d = mixed_src / name
                d.mkdir(parents=True)
                (d / "gun_compact.root").write_bytes(b"ROOT")

            staged_dst = Path(td) / "staged_4st_e_canary"
            # Extract helper functions from wrapper script and execute stage_4st_e_canary_if_present
            fn_start = wrapper_txt.index("stage_dir_tree() {")
            fn_end = wrapper_txt.index("publish_file_atomic() {")
            bash_snippet = (
                "set -euo pipefail\n"
                + wrapper_txt[fn_start:fn_end]
                + f'\nstage_4st_e_canary_if_present "{mixed_src}" "{staged_dst}"\n'
            )
            subprocess.run(["bash", "-c", bash_snippet], check=True)
            staged_names = sorted(p.name for p in staged_dst.iterdir() if p.is_dir())
            self.assertEqual(
                staged_names,
                ["s16_canary_4st_e_pb_em", "s16_canary_4st_e_pb_ep"],
            )
            # Also verify generated run_wrapup.sh has valid bash syntax
            subprocess.run(["bash", "-n", w_manifest["wrapper_script"]], check=True)

    @mock.patch("subprocess.check_output", side_effect=_mock_check_output)
    def test_mc24_mu_merge_canary_and_production_submitter(self, _mock_co) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            res_root = root / "res"
            afs_root = root / "afs"
            kf_ov = root / "builds" / "exp_stage16_kf_fix" / "run"
            merge_ov = root / "builds" / "exp_stage16_kf_merge_fix" / "run"

            # 1) mc24_mu_merge_canary task table & dry-run (2 jobs, 5 builds, workday, 1 schedd)
            rc = s16_mod.main(
                [
                    "--batch",
                    "mc24_mu_merge_canary",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--overlay-run",
                    str(kf_ov),
                    "--merge-overlay-run",
                    str(merge_ov),
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            m_can = json.loads(
                (res_root / "condor_manifest_mc24_mu_merge_canary.json").read_text()
            )
            self.assertEqual(m_can["batch_id"], "S16-MC24-MU-MERGE-CANARY")
            self.assertEqual(m_can["total_jobs"], 2)
            self.assertEqual(m_can["total_events"], 10_000)
            self.assertEqual(
                m_can["builds"],
                [
                    "official_master",
                    "s16_unrot",
                    "s16_rot",
                    "s16_unrot_unmod_merge",
                    "s16_rot_unmod_merge",
                ],
            )
            self.assertEqual(m_can["overlay_run"], str(merge_ov))
            self.assertEqual(m_can["unmod_overlay_run"], str(kf_ov))
            self.assertEqual(m_can["schedds"], ["bigbird10.cern.ch"])
            self.assertNotIn("bigbird20.cern.ch", m_can["schedds"])
            self.assertNotIn("bigbird21.cern.ch", m_can["schedds"])

            can_batch = m_can["batches"][0]
            self.assertEqual(can_batch["flavour"], "workday")
            sub_txt = Path(can_batch["submit_file"]).read_text()
            self.assertNotIn("/eos/", sub_txt)
            self.assertIn('+JobFlavour = "workday"', sub_txt)
            self.assertIn("request_cpus = 4", sub_txt)
            self.assertIn("request_memory = 8000", sub_txt)
            self.assertIn("request_disk = 24GB", sub_txt)
            self.assertIn("queue 2", sub_txt)

            can_tasks = json.loads(Path(can_batch["tasks_json_afs"]).read_text())
            self.assertEqual([t["dataset_id"] for t in can_tasks], [100047, 100048])
            for t in can_tasks:
                self.assertEqual(t["mode"], "mc24_mu_merge")
                self.assertEqual(t["geom"], "TI12MC04")
                self.assertFalse(t["use_no_ift"])
                self.assertEqual(t["compact_filename"], "compact.root")
                self.assertEqual(t["overlay_run"], str(merge_ov))
                self.assertEqual(t["unmod_overlay_run"], str(kf_ov))
                self.assertEqual(t["builds"], list(s16_mod.MERGE_CANARY_BUILDS))
                self.assertEqual((t["file_id"], t["skip_events"], t["n_events"]), (0, 0, 5000))

            # 2) mc24_mu_merge production (100 jobs, 500k evts, 3 builds, workday, 4 schedds)
            s15_tasks = s15_mod.build_prod_tasks(results_root=root / "s15")
            merge_tasks = s16_mod.build_mc24_mu_merge_tasks(
                results_root=res_root,
                merge_overlay_run=merge_ov,
            )
            self.assertEqual(len(merge_tasks), 100)
            self.assertEqual(sum(t["n_events"] for t in merge_tasks), 500_000)
            self.assertEqual(
                [(t["dataset_id"], t["file_id"], t["skip_events"], t["n_events"], t["input_file"]) for t in merge_tasks],
                [(t["dataset_id"], t["file_id"], t["skip_events"], t["n_events"], t["input_file"]) for t in s15_tasks],
            )

            rc = s16_mod.main(
                [
                    "--batch",
                    "mc24_mu_merge",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--overlay-run",
                    str(kf_ov),
                    "--merge-overlay-run",
                    str(merge_ov),
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            m_prod = json.loads((res_root / "condor_manifest_mc24_mu_merge.json").read_text())
            self.assertEqual(m_prod["batch_id"], "S16-MC24-MU-MERGE")
            self.assertEqual(m_prod["total_jobs"], 100)
            self.assertEqual(m_prod["total_events"], 500_000)
            self.assertEqual(m_prod["builds"], ["official_master", "s16_unrot", "s16_rot"])
            self.assertEqual(m_prod["overlay_run"], str(merge_ov))
            self.assertEqual(m_prod["unmod_overlay_run"], "")
            self.assertEqual(
                m_prod["schedds"],
                ["bigbird10.cern.ch", "bigbird11.cern.ch", "bigbird17.cern.ch", "bigbird19.cern.ch"],
            )
            self.assertNotIn("bigbird20.cern.ch", m_prod["schedds"])
            self.assertNotIn("bigbird21.cern.ch", m_prod["schedds"])
            self.assertEqual([b["n_jobs"] for b in m_prod["batches"]], [25, 25, 25, 25])
            for b in m_prod["batches"]:
                sub_txt = Path(b["submit_file"]).read_text()
                self.assertNotIn("/eos/", sub_txt)
                self.assertIn('+JobFlavour = "workday"', sub_txt)
                self.assertIn("queue 25", sub_txt)
                tasks_slice = json.loads(Path(b["tasks_json_afs"]).read_text())
                self.assertTrue(all(t["mode"] == "mc24_mu_merge" for t in tasks_slice))
                self.assertTrue(all(t["overlay_run"] == str(merge_ov) for t in tasks_slice))
                self.assertTrue(all(t["unmod_overlay_run"] == "" for t in tasks_slice))

            # 3) --retry-missing on mc24_mu_merge must preserve merge_overlay_run (not kf_ov!)
            all_prod_tasks = json.loads(
                (res_root / "batches" / "mc24_mu_merge" / "tasks.json").read_text()
            )
            for idx, t in enumerate(all_prod_tasks):
                if idx < 2:
                    continue
                od = Path(t["output_dir"])
                od.mkdir(parents=True, exist_ok=True)
                (od / "summary.json").write_text(
                    json.dumps(
                        {
                            "status": "ok",
                            "mode": "mc24_mu_merge",
                            "n_events": t["n_events"],
                            "builds": t["builds"],
                        }
                    )
                )
                (od / "compact.root").write_bytes(b"ROOT_OK")

            rc = s16_mod.main(
                [
                    "--batch",
                    "mc24_mu_merge",
                    "--retry-missing",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--overlay-run",
                    str(kf_ov),
                    "--merge-overlay-run",
                    str(merge_ov),
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            m_ret = json.loads(
                (res_root / "condor_manifest_mc24_mu_merge_retry1.json").read_text()
            )
            self.assertEqual(m_ret["total_jobs"], 2)
            ret_tasks = json.loads(
                (res_root / "batches" / "mc24_mu_merge_retry1" / "tasks.json").read_text()
            )
            self.assertTrue(all(t["overlay_run"] == str(merge_ov) for t in ret_tasks))

            # 3b) --retry-missing on mc24_mu_merge_canary preserves BOTH merge_overlay_run & unmod_overlay_run
            all_can_tasks = json.loads(
                (res_root / "batches" / "mc24_mu_merge_canary" / "tasks.json").read_text()
            )
            od0 = Path(all_can_tasks[0]["output_dir"])
            od0.mkdir(parents=True, exist_ok=True)
            (od0 / "summary.json").write_text(
                json.dumps(
                    {
                        "status": "ok",
                        "mode": "mc24_mu_merge",
                        "n_events": all_can_tasks[0]["n_events"],
                        "builds": all_can_tasks[0]["builds"],
                    }
                )
            )
            (od0 / "compact.root").write_bytes(b"ROOT_OK")
            rc = s16_mod.main(
                [
                    "--batch",
                    "mc24_mu_merge_canary",
                    "--retry-missing",
                    "--dry-run",
                    "--allow-unbuilt",
                    "--overlay-run",
                    str(kf_ov),
                    "--merge-overlay-run",
                    str(merge_ov),
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)
            m_can_ret = json.loads(
                (res_root / "condor_manifest_mc24_mu_merge_canary_retry1.json").read_text()
            )
            self.assertEqual(m_can_ret["total_jobs"], 1)
            can_ret_tasks = json.loads(
                (res_root / "batches" / "mc24_mu_merge_canary_retry1" / "tasks.json").read_text()
            )
            self.assertEqual(len(can_ret_tasks), 1)
            self.assertEqual(can_ret_tasks[0]["dataset_id"], 100048)
            self.assertEqual(can_ret_tasks[0]["overlay_run"], str(merge_ov))
            self.assertEqual(can_ret_tasks[0]["unmod_overlay_run"], str(kf_ov))

            # 4) Hard-exclude bigbird20/21 on merge batches
            for batch_name in ("mc24_mu_merge_canary", "mc24_mu_merge"):
                for bad_schedd in ("bigbird20.cern.ch", "bigbird21.cern.ch"):
                    with self.assertRaises(RuntimeError):
                        s16_mod.main(
                            [
                                "--batch",
                                batch_name,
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

    def test_freeze_worker_assets_merge_lib_and_unmod_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base_run = root / "base"
            tier3_run = root / "tier3"
            merge_ov = root / "merge_ov"
            unmod_ov = root / "unmod_ov"
            reduce_bin = root / "stage16_official_reduce"
            lcg_fake = root / "lcg_setup.sh"

            for d in (base_run, tier3_run, merge_ov, unmod_ov):
                d.mkdir(parents=True)
                (d / "setup.sh").write_text("# setup\n")
            reduce_bin.write_text("#!/bin/sh\n")
            lcg_fake.write_text("# lcg\n")

            with mock.patch.object(s16_mod, "LCG_SETUP", str(lcg_fake)):
                # Missing libTrkAlgorithms.so in merge_ov must fail when allow_unbuilt=False
                with self.assertRaises(FileNotFoundError):
                    s16_mod.freeze_worker_assets(
                        root / "res",
                        builds_used=s16_mod.MERGE_CANARY_BUILDS,
                        base_calypso_run=base_run,
                        tier3_calypso_run=tier3_run,
                        stage15_overlay_run=None,
                        overlay_run=merge_ov,
                        reduce_bin_src=reduce_bin,
                        allow_unbuilt=False,
                        is_merge_batch=True,
                        unmod_overlay_run=unmod_ov,
                    )

                # Adding libTrkAlgorithms.so passes
                (merge_ov / "lib").mkdir()
                (merge_ov / "lib" / "libTrkAlgorithms.so").write_bytes(b"ELF")
                assets = s16_mod.freeze_worker_assets(
                    root / "res",
                    builds_used=s16_mod.MERGE_CANARY_BUILDS,
                    base_calypso_run=base_run,
                    tier3_calypso_run=tier3_run,
                    stage15_overlay_run=None,
                    overlay_run=merge_ov,
                    reduce_bin_src=reduce_bin,
                    allow_unbuilt=False,
                    is_merge_batch=True,
                    unmod_overlay_run=unmod_ov,
                )
                self.assertTrue(assets["reduce_bin"].is_file())

                # Adding libTrkAlgorithms.so to unmod_ov must be pre-rejected (P2-3)
                (unmod_ov / "lib").mkdir()
                (unmod_ov / "lib" / "libTrkAlgorithms.so").write_bytes(b"ELF")
                with self.assertRaises(RuntimeError):
                    s16_mod.freeze_worker_assets(
                        root / "res",
                        builds_used=s16_mod.MERGE_CANARY_BUILDS,
                        base_calypso_run=base_run,
                        tier3_calypso_run=tier3_run,
                        stage15_overlay_run=None,
                        overlay_run=merge_ov,
                        reduce_bin_src=reduce_bin,
                        allow_unbuilt=False,
                        is_merge_batch=True,
                        unmod_overlay_run=unmod_ov,
                    )
                (unmod_ov / "lib" / "libTrkAlgorithms.so").unlink()

                # Missing unmod_overlay_run/setup.sh fails for canary builds
                (unmod_ov / "setup.sh").unlink()
                with self.assertRaises(FileNotFoundError):
                    s16_mod.freeze_worker_assets(
                        root / "res",
                        builds_used=s16_mod.MERGE_CANARY_BUILDS,
                        base_calypso_run=base_run,
                        tier3_calypso_run=tier3_run,
                        stage15_overlay_run=None,
                        overlay_run=merge_ov,
                        reduce_bin_src=reduce_bin,
                        allow_unbuilt=False,
                        is_merge_batch=True,
                        unmod_overlay_run=unmod_ov,
                    )

    @mock.patch("subprocess.check_output", side_effect=_mock_check_output)
    def test_wrapup_mc24_muon_eloss_tag_and_merge_dir(self, _mock_co) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            res_root = root / "res"
            afs_root = root / "afs"
            custom_merge_dir = root / "custom_mc24_mu_merge_shards"

            rc = s16_mod.main(
                [
                    "--batch",
                    "wrapup",
                    "--wrapup-dataset",
                    "mc24_muon_eloss",
                    "--wrapup-tag",
                    "eloss_3dir",
                    "--mc24-mu-merge-dir",
                    str(custom_merge_dir),
                    "--dry-run",
                    "--allow-unbuilt",
                    "--results-root",
                    str(res_root),
                    "--afs-submit-root",
                    str(afs_root),
                ]
            )
            self.assertEqual(rc, 0)

            manifest_p = res_root / "condor_manifest_wrapup_eloss_3dir.json"
            self.assertTrue(manifest_p.is_file())
            self.assertFalse((res_root / "condor_manifest_wrapup.json").exists())
            wm = json.loads(manifest_p.read_text())
            self.assertEqual(wm["wrapup_dataset"], "mc24_muon_eloss")
            self.assertEqual(wm["wrapup_tag"], "eloss_3dir")
            self.assertEqual(wm["afs_submit_dir"], str(afs_root / "wrapup_eloss_3dir"))
            self.assertEqual(wm["input_dirs"]["mc24_mu_merge"], str(custom_merge_dir))
            self.assertEqual(wm["schedd"], "bigbird10.cern.ch")
            self.assertNotIn("bigbird20.cern.ch", [wm["schedd"]])
            self.assertNotIn("bigbird21.cern.ch", [wm["schedd"]])

            sub_txt = Path(wm["submit_file"]).read_text()
            self.assertNotIn("/eos/", sub_txt)
            self.assertIn("request_cpus = 8", sub_txt)
            self.assertIn("request_memory = 16000", sub_txt)
            self.assertIn("Stage16_Matrix_Wrapup_eloss_3dir", sub_txt)

            wrapper_txt = Path(wm["wrapper_script"]).read_text()
            subprocess.run(["bash", "-n", wm["wrapper_script"]], check=True)
            self.assertIn(f"MC24_MU_MERGE_DIR={custom_merge_dir}", wrapper_txt)
            self.assertIn("wrapup_status_eloss_3dir.json", wrapper_txt)
            idx_stage_merge = wrapper_txt.index('stage_shards_if_present "$MC24_MU_MERGE_DIR"')
            idx_lcg = wrapper_txt.index(f"source {s16_mod.LCG_SETUP}")
            self.assertLess(idx_stage_merge, idx_lcg, "Must stage mc24_mu_merge BEFORE sourcing LCG_107")
            self.assertIn('--mc24-mu-merge-dir "$LOCAL_MC24_MU_MERGE"', wrapper_txt)
            self.assertIn(
                'publish_dir_atomic "$LOCAL_OUT_ANALYSIS/mc24_muon_eloss" "$ANALYSIS_DIR/mc24_muon_eloss"',
                wrapper_txt,
            )
            self.assertIn(
                '--dataset-json "$LOCAL_OUT_ANALYSIS/mc24_muon_eloss/stage16_dataset_summary.json"',
                wrapper_txt,
            )
            self.assertIn("--all-directions", wrapper_txt)

            # Verify live bash execution of stage_shards_if_present (P1-2):
            # empty dry-run subdirs and 0-byte .root files MUST NOT be staged;
            # populated non-empty .root shard dirs MUST be staged.
            fn_start = wrapper_txt.index("stage_dir_tree() {")
            fn_end = wrapper_txt.index("publish_file_atomic() {")
            fn_block = wrapper_txt[fn_start:fn_end]

            empty_dryrun = root / "empty_dryrun_shards"
            (empty_dryrun / "mc24_mu_merge_100047_f00_s00000").mkdir(parents=True)
            (empty_dryrun / "mc24_mu_merge_100048_f00_s00000").mkdir(parents=True)
            (empty_dryrun / "mc24_mu_merge_100048_f00_s00000" / "compact.root").write_bytes(b"")
            staged_empty = root / "staged_empty"
            proc_empty = subprocess.run(
                [
                    "bash",
                    "-c",
                    "set -euo pipefail\n"
                    + fn_block
                    + f'\nif stage_shards_if_present "{empty_dryrun}" "{staged_empty}"; then exit 0; else exit 7; fi\n',
                ],
                check=False,
            )
            self.assertEqual(proc_empty.returncode, 7)
            self.assertFalse(staged_empty.exists())

            populated_shards = root / "populated_shards"
            (populated_shards / "mc24_mu_merge_100047_f00_s00000").mkdir(parents=True)
            (populated_shards / "mc24_mu_merge_100047_f00_s00000" / "compact.root").write_bytes(b"ROOT")
            staged_pop = root / "staged_pop"
            subprocess.run(
                [
                    "bash",
                    "-c",
                    "set -euo pipefail\n"
                    + fn_block
                    + f'\nstage_shards_if_present "{populated_shards}" "{staged_pop}"\n',
                ],
                check=True,
            )
            self.assertTrue((staged_pop / "mc24_mu_merge_100047_f00_s00000" / "compact.root").is_file())

            # Verify invalid --wrapup-tag values (path traversal, spaces, quotes) are rejected (P2-2)
            for bad_tag in ("../escape", "bad tag", 'bad"quote', "."):
                with self.assertRaises(SystemExit):
                    s16_mod.main(
                        [
                            "--batch",
                            "wrapup",
                            "--wrapup-dataset",
                            "mc24_muon_eloss",
                            "--wrapup-tag",
                            bad_tag,
                            "--dry-run",
                            "--allow-unbuilt",
                            "--results-root",
                            str(res_root),
                            "--afs-submit-root",
                            str(afs_root),
                        ]
                    )

            # Verify bigbird20/21 rejected for wrapup as well
            with self.assertRaises(RuntimeError):
                s16_mod.main(
                    [
                        "--batch",
                        "wrapup",
                        "--wrapup-dataset",
                        "mc24_muon_eloss",
                        "--schedd",
                        "bigbird20.cern.ch",
                        "--dry-run",
                        "--allow-unbuilt",
                        "--results-root",
                        str(res_root),
                        "--afs-submit-root",
                        str(afs_root),
                    ]
                )

    def test_merge_canary_compare_pair_diffs_and_master_vs_stage15(self) -> None:
        # Build synthetic 4-event canary dataset with:
        #   ev 0: both fixed & unmod have 1 PRL-good track (is_forward flips 0->1, z0 shifts -1600 -> -1590 mm)
        #   ev 1: BUG-M3 rescued in 4st_merge (unmod has 0 tracks, fixed has 1 PRL-good 4ST track)
        #   ev 2: official_master fwd-only event recovered by 3st_merge
        #   ev 3: official_master bwd-only event recovered by 3st_merge
        events = {
            "dataset_id": np.array([100047, 100047, 100047, 100048], dtype=np.int32),
            "file_id": np.array([0, 0, 0, 0], dtype=np.int32),
            "source_entry": np.array([0, 1, 2, 0], dtype=np.int32),
            "event_id": np.array([10, 11, 12, 20], dtype=np.int32),
            "primary_pdg": np.array([13, 13, 13, -13], dtype=np.int32),
            "q_true": np.array([-1, -1, -1, 1], dtype=np.int8),
            "primary_barcode": np.array([1, 1, 1, 1], dtype=np.int32),
            "p_gen_GeV": np.array([200.0, 500.0, 300.0, 400.0], dtype=np.float32),
        }

        def _trk_row(
            ev_row: int,
            bid: int,
            cid: int,
            *,
            q_reco: int = -1,
            in_st0: int = 0,
            is_fwd: int = 1,
            z0: float = 100.0,
            z1: float = 3000.0,
            purity: float = 1.0,
        ) -> dict[str, float | int]:
            return {
                "event_row": ev_row,
                "source_entry": int(events["source_entry"][ev_row]),
                "build_id": bid,
                "col_id": cid,
                "long_tracks": 1,
                "track_idx": 0,
                "q_reco": q_reco,
                "p0_GeV": float(events["p_gen_GeV"][ev_row]),
                "px0_GeV": 0.1,
                "py0_GeV": 0.1,
                "pz0_GeV": float(events["p_gen_GeV"][ev_row]),
                "chi2": 12.0,
                "ndof": 13,
                "n_meas": 18,
                "n_layers": 9,
                "in_st0": in_st0,
                "in_st1": 6,
                "in_st2": 6,
                "in_st3": 6,
                "r_max_mm": 40.0,
                "x_vetonu_mm": 10.0,
                "y_vetonu_mm": -10.0,
                "is_forward": is_fwd,
                "track_truth_bc": 1,
                "truth_hit_ratio": np.float32(purity),
                "z0_mm": z0,
                "z1_mm": z1,
            }

        # Include exact 14/20 = 0.70f float32 boundary purity (P1-1)
        exact_070_f32 = float(np.float32(14.0 / 20.0))
        self.assertLess(exact_070_f32, 0.70)  # float64(float32(0.70)) < 0.70!
        rows = [
            # build 1 (s16_unrot fixed) & build 3 (unmod) on 4st_merge (col=5)
            _trk_row(0, 1, 5, q_reco=-1, in_st0=6, is_fwd=1, z0=-1590.0, purity=exact_070_f32),
            _trk_row(0, 3, 5, q_reco=-1, in_st0=6, is_fwd=0, z0=-1600.0, purity=exact_070_f32),
            # ev 1 rescued from 0 tracks in fixed build 1 (absent in build 3!)
            _trk_row(1, 1, 5, q_reco=-1, in_st0=6, is_fwd=1, z0=-1610.0),
            # build 2 (s16_rot fixed) & build 4 (unmod) on 3st_merge (col=4)
            _trk_row(0, 2, 4, q_reco=-1, in_st0=0, is_fwd=0, z0=50.0),
            _trk_row(0, 4, 4, q_reco=-1, in_st0=0, is_fwd=0, z0=50.2),
            # official_master (build 0) 3st_merge (col=4) on ev 0, 2, 3
            _trk_row(0, 0, 4, q_reco=-1, in_st0=0, is_fwd=0, z0=55.0),
            _trk_row(2, 0, 4, q_reco=-1, in_st0=0, is_fwd=1, z0=55.0),
            _trk_row(3, 0, 4, q_reco=1, in_st0=0, is_fwd=0, z0=55.0),
        ]
        cols = list(rows[0].keys())
        tracks = {
            k: np.array([r[k] for r in rows], dtype=np.float32 if k == "truth_hit_ratio" else None)
            for k in cols
        }

        # Synthetic summary.json matching C++ kMinPurityF32 (0.70f) where 14/20 passes
        fake_summary = {
            "streams": {
                "s16_unrot_4st_merge": {
                    "build_id": 1,
                    "col_id": 5,
                    "n_tracks_total": 2,
                    "n_events_with_tracks": 2,
                    "n_prl_good": 2,
                    "n_prl_flip": 0,
                    "n_prl_full4st_good": 2,
                    "n_prl_full4st_flip": 0,
                    "n_is_forward_tracks": 2,
                    "n_is_backward_tracks": 0,
                },
                "s16_unrot_unmod_merge_4st_merge": {
                    "build_id": 3,
                    "col_id": 5,
                    "n_tracks_total": 1,
                    "n_events_with_tracks": 1,
                    "n_prl_good": 1,
                    "n_prl_flip": 0,
                    "n_prl_full4st_good": 1,
                    "n_prl_full4st_flip": 0,
                    "n_is_forward_tracks": 0,
                    "n_is_backward_tracks": 1,
                },
            }
        }

        # Synthetic Stage 15 frozen official_master bwd (col=0) on ev 0, 3 & fwd (col=1) on ev 0, 2
        s15_rows = [
            _trk_row(0, 0, 0, q_reco=-1, in_st0=0, is_fwd=0),
            _trk_row(3, 0, 0, q_reco=1, in_st0=0, is_fwd=0),
            _trk_row(0, 0, 1, q_reco=-1, in_st0=0, is_fwd=1),
            _trk_row(2, 0, 1, q_reco=-1, in_st0=0, is_fwd=1),
        ]
        s15_tracks = {
            k: np.array([r[k] for r in s15_rows], dtype=np.float32 if k == "truth_hit_ratio" else None)
            for k in canary_cmp.TRACK_BASE_BRANCHES
        }

        report = canary_cmp.analyze_canary_arrays(
            events,
            tracks,
            summaries=[fake_summary],
            s15_events=events,
            s15_tracks=s15_tracks,
        )
        self.assertTrue(report["has_z0_z1"])
        self.assertEqual(report["n_is_forward_missing_total"], 0)
        self.assertTrue(
            report["summary_reconciliation"]["ok"],
            f"14/20 float32 purity boundary failed reconciliation: {report['summary_reconciliation']}",
        )
        # Strict JSON serialization check (no NaN tokens)
        json.dumps(report, allow_nan=False)

        u4 = report["pair_comparisons"]["s16_unrot_fixed_vs_unmod"]["4st_merge"]
        self.assertEqual(u4["delta_fixed_minus_unmod"]["n_tracks"], 1)
        self.assertEqual(u4["delta_fixed_minus_unmod"]["n_prl_good"], 1)
        self.assertEqual(u4["delta_fixed_minus_unmod"]["n_prl_full4st_good"], 1)
        self.assertEqual(u4["event_diff"]["n_events_rescued_from_zero_tracks"], 1)
        self.assertEqual(u4["event_diff"]["n_events_rescued_prl_good"], 1)
        self.assertEqual(u4["event_diff"]["n_events_rescued_prl_full4st_good"], 1)
        self.assertEqual(u4["event_diff"]["n_events_is_forward_changed"], 1)
        self.assertEqual(u4["event_diff"]["n_events_z0_changed_gt_1mm"], 1)
        self.assertEqual(len(u4["rescued_bug_m3_examples"]), 1)
        self.assertEqual(u4["rescued_bug_m3_examples"][0]["source_entry"], 1)

        r3 = report["pair_comparisons"]["s16_rot_fixed_vs_unmod"]["3st_merge"]
        self.assertEqual(r3["event_diff"]["n_events_is_forward_changed"], 0)
        self.assertEqual(r3["event_diff"]["n_events_z0_changed_gt_1mm"], 0)

        m15 = report["official_master_vs_stage15"]
        self.assertIsNotNone(m15)
        pb = m15["event_prl_good_breakdown"]
        self.assertEqual(pb["n_both_bwd_fwd"], 1)
        self.assertEqual(pb["n_fwd_only"], 1)
        self.assertEqual(pb["n_bwd_only"], 1)
        self.assertEqual(pb["n_union_bwd_fwd"], 3)
        self.assertEqual(pb["n_merge"], 3)
        self.assertEqual(pb["n_merge_recovers_fwd_only"], 1)
        self.assertEqual(pb["n_merge_recovers_bwd_only"], 1)
        self.assertEqual(pb["n_merge_outside_union"], 0)

        txt = canary_cmp.format_report_text(report)
        self.assertIn("s16_unrot_fixed_vs_unmod", txt)
        self.assertIn("official_master 3st_merge", txt)


if __name__ == "__main__":
    unittest.main()
