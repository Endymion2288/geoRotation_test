#!/usr/bin/env python3
"""Unit tests for Stage 16 Official MC Pipelines & 8-Core Wrapup HTCondor Submitter."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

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


if __name__ == "__main__":
    unittest.main()
