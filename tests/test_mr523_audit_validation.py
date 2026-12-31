#!/usr/bin/env python3
"""Counterexample regression tests for MR !523 audit validation, build, and aggregation scripts.

Tests EVERY single defect identified in `independent_review.md`, `selfaudit_val_docs.md`,
and `master_remediation_blueprint.md` against REAL archived Phase F data and logs:
  1. Archived failed `B4_vs_B0` P3 row & full archived B0 vs B4 (`fwd`, `bwd`, `P3`, `POCA`)
     -> `--strict-gates` MUST return non-zero!
  2. 0-vertex POCA, 0-comparable extrap, and NaN-vs-finite mask roundtrip -> MUST FAIL!
  3. Mismatched `Track_nMeasurements` (pre-selection) vs `longTracks` (post-selection)
     -> caught in `branch_length_mismatches`, filled with `-1`, NEVER shifted across events!
  4. Filtered trees (`n_evt != nevents_requested` / real_data) -> `evt_source_entry == -1`!
  5. Archived `B0` 4-st (`2,563/2,842 = 90.18%`) & P3 (`11,883/15,644 = 75.96%`) fiducial
     efficiency -> exact intersection, NEVER clamped to `100%`, secondaries != fakes,
     non-truncated `rmax_bins` incl. `>=95 mm` (0% silent muon dropout)!
  6. Real `builds/mra_final/LastTest.log` -> `35` refit warnings & `47` layer overlaps;
     missing log -> `log_missing=True` & `None` counts, NEVER `0`; mutually exclusive CKF2 counters!
  7. `qmis_hi` != `qmis_ge1TeV` regression check on archived `B0` 3-st muons!
  8. Repo-root `python3 analysis/mr523_audit/aggregate_and_plot.py --help` -> exit 0!
  9. Build scripts fail-closed exit codes, Part 1/Part 2 arm configs, honest comparison labels,
     and exact two-sided McNemar p-values!
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import awkward as ak
import numpy as np
from scipy.stats import binomtest
import uproot

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts" / "mr523_audit"
ANALYSIS_DIR = REPO_ROOT / "analysis" / "mr523_audit"
for _p in (SCRIPTS_DIR, ANALYSIS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import aggregate_and_plot as agg  # noqa: E402
import extract_shard as ext  # noqa: E402
import phase_f_config as cfg  # noqa: E402

ARCHIVED_RUN_DIR = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/phase_f_v1")
ARCHIVED_PAIRWISE_CSV = ARCHIVED_RUN_DIR / "final_report" / "bin_counts" / "pairwise_comparisons.csv"
ARCHIVED_LASTTEST_LOG = Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/builds/mra_final/LastTest.log")


class TestMr523AuditValidation(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Archived failed B4_vs_B0 P3 row -> --strict-gates MUST fail!
    # ------------------------------------------------------------------
    def test_archived_b4_vs_b0_csv_strict_gates_fails(self) -> None:
        self.assertTrue(ARCHIVED_PAIRWISE_CSV.is_file(), f"Missing archived CSV: {ARCHIVED_PAIRWISE_CSV}")
        proc = subprocess.run(
            [
                sys.executable,
                str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                "--check-pairwise-csv",
                str(ARCHIVED_PAIRWISE_CSV),
                "--strict-gates",
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(proc.returncode, 0, "Expected non-zero exit on archived failed B4_vs_B0 P3 CSV")
        self.assertIn("B4_vs_B0", proc.stderr)
        self.assertIn("mc_3st_dark_photon", proc.stderr)

    def test_archived_b4_vs_b0_full_aggregation_strict_gates_fails(self) -> None:
        self.assertTrue((ARCHIVED_RUN_DIR / "shards" / "B0").is_dir())
        self.assertTrue((ARCHIVED_RUN_DIR / "shards" / "B4").is_dir())
        with tempfile.TemporaryDirectory(prefix="test_mr523_strict_") as td:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir",
                    str(ARCHIVED_RUN_DIR),
                    "--arms",
                    "B0",
                    "B4",
                    "--out-dir",
                    td,
                    "--no-plots",
                    "--strict-gates",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0, "Expected non-zero exit on archived B4 vs B0 drift")
            # Must catch P3 forward, backward, AND POCA / hadronic failures!
            self.assertIn("zero_drift_fail:B4_vs_B0:mc_3st_dark_photon", proc.stderr)
            self.assertIn("zero_drift_fail:B4_vs_B0:mc_3st_muons_bwd", proc.stderr)
            self.assertIn("zero_drift_fail:B4_vs_B0:mc_4st_muons_bwd", proc.stderr)
            self.assertIn("zero_drift_fail:B4_vs_B0:mc_3st_hadronic_p5", proc.stderr)

    # ------------------------------------------------------------------
    # 2. 0-vertex POCA / 0-extrap / NaN-mask roundtrip -> MUST FAIL!
    # ------------------------------------------------------------------
    def _make_synthetic_roundtrip_arrays(
        self,
        *,
        valid_poca: bool = True,
        valid_extrap: bool = True,
        inject_nan_mismatch: bool = False,
    ) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
        def _build(nan_shift: bool) -> dict[str, np.ndarray]:
            extrap_val = 12.34 if valid_extrap else 999999.0
            d: dict[str, np.ndarray] = {
                "evt_run_number": np.array([100, 100], dtype=np.int64),
                "evt_event_id": np.array([1, 2], dtype=np.int64),
                "evt_source_entry": np.array([0, 1], dtype=np.int64),
                "evt_n_long": np.array([2, 0], dtype=np.int32),
                "evt_vertex_x": np.array([0.5, 0.0], dtype=np.float64),
                "evt_vertex_y": np.array([-0.3, 0.0], dtype=np.float64),
                "evt_vertex_z": np.array([-75.0, 0.0], dtype=np.float64),
                "evt_vertex_chi2": np.array([1.25 if valid_poca else -1.0, -1.0], dtype=np.float64),
                "evt_vertex_px0": np.array([10.0, 0.0], dtype=np.float64),
                "evt_vertex_py0": np.array([-5.0, 0.0], dtype=np.float64),
                "evt_vertex_pz0": np.array([50000.0, 0.0], dtype=np.float64),
                "evt_vertex_p0": np.array([50000.0, 0.0], dtype=np.float64),
                "evt_vertex_px1": np.array([-8.0, 0.0], dtype=np.float64),
                "evt_vertex_py1": np.array([4.0, 0.0], dtype=np.float64),
                "evt_vertex_pz1": np.array([45000.0, 0.0], dtype=np.float64),
                "evt_vertex_p1": np.array([45000.0, 0.0], dtype=np.float64),
                "trk_run_number": np.array([100, 100], dtype=np.int64),
                "trk_event_id": np.array([1, 1], dtype=np.int64),
                "trk_source_entry": np.array([0, 0], dtype=np.int64),
                "trk_cand_idx": np.array([0, 1], dtype=np.int32),
                "trk_x0": np.array([1.0, -1.0], dtype=np.float64),
                "trk_y0": np.array([2.0, -2.0], dtype=np.float64),
                "trk_z0": np.array([10.0, 10.0], dtype=np.float64),
                "trk_px0": np.array([10.0, -8.0], dtype=np.float64),
                "trk_py0": np.array([-5.0, 4.0], dtype=np.float64),
                "trk_pz0": np.array([50000.0, 45000.0], dtype=np.float64),
                "trk_p0": np.array([50000.0, 45000.0], dtype=np.float64),
                "trk_charge": np.array([1.0, -1.0], dtype=np.float64),
                "trk_chi2": np.array([12.5, 11.0], dtype=np.float64),
                "trk_ndof": np.array([13.0, 13.0], dtype=np.float64),
                "trk_rmax": np.array([30.0, 28.0], dtype=np.float64),
                "trk_X_atVetoNu": np.array([extrap_val, math.nan if nan_shift else extrap_val], dtype=np.float64),
                "trk_Y_atVetoNu": np.array([extrap_val, extrap_val], dtype=np.float64),
            }
            return d

        return _build(False), _build(inject_nan_mismatch)

    def test_roundtrip_fails_on_zero_poca_zero_extrap_and_nan_mask(self) -> None:
        # 1) 0-vertex POCA when expect_poca=True -> MUST FAIL
        a, b = self._make_synthetic_roundtrip_arrays(valid_poca=False, valid_extrap=True)
        rt_no_poca = ext.verify_roundtrip(a, b, expect_poca=True)
        self.assertFalse(rt_no_poca["roundtrip_pass"])
        self.assertIn("zero_valid_poca_vertices", rt_no_poca["failure_reasons"])

        # 2) 0 comparable extrap (all sentinel 999999) -> MUST FAIL
        a, b = self._make_synthetic_roundtrip_arrays(valid_poca=True, valid_extrap=False)
        rt_no_extrap = ext.verify_roundtrip(a, b, expect_poca=True)
        self.assertFalse(rt_no_extrap["roundtrip_pass"])
        self.assertEqual(rt_no_extrap["n_compared_extrap"], 0)
        self.assertIn("zero_comparable_extrapolations", rt_no_extrap["failure_reasons"])

        # 3) NaN-vs-finite mask mismatch -> MUST FAIL (never hidden by np.nanmax!)
        a, b = self._make_synthetic_roundtrip_arrays(valid_poca=True, valid_extrap=True, inject_nan_mismatch=True)
        rt_nan = ext.verify_roundtrip(a, b, expect_poca=True)
        self.assertFalse(rt_nan["roundtrip_pass"])
        self.assertGreater(rt_nan["n_mask_mismatches"], 0)

        # 4) Positive control: valid POCA + valid extrap -> MUST PASS
        a, b = self._make_synthetic_roundtrip_arrays(valid_poca=True, valid_extrap=True)
        rt_ok = ext.verify_roundtrip(a, b, expect_poca=True)
        self.assertTrue(rt_ok["roundtrip_pass"], f"Unexpected failures: {rt_ok['failure_reasons']}")
        self.assertEqual(rt_ok["n_valid_poca_common"], 1)
        self.assertEqual(rt_ok["n_compared_extrap"], 4)

    # ------------------------------------------------------------------
    # 3. Mismatched Track_nMeasurements vs longTracks -> caught & NEVER misaligned!
    # ------------------------------------------------------------------
    def test_mismatched_nmeasurements_branch_caught_and_not_shifted(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test_mr523_nmeas_") as td:
            root_path = Path(td) / "mismatched.root"
            with uproot.recreate(root_path) as rf:
                # Event 0 has 1 selected track (Track_p0 len=1), but Track_nMeasurements was pushed
                # pre-selection with 3 entries (2 short + 1 long). Event 1 has 1 selected track.
                # Old code did ak.flatten(a[:, :])[:2] -> assigned event 0's short track (4) to event 1!
                rf["nt"] = {
                    "run": np.array([1, 1], dtype=np.int32),
                    "eventID": np.array([10, 20], dtype=np.int32),
                    "longTracks": np.array([1, 1], dtype=np.int32),
                    "Track_p0": ak.Array([[50000.0], [60000.0]]),
                    "Track_x0": ak.Array([[1.0], [2.0]]),
                    "Track_y0": ak.Array([[1.0], [2.0]]),
                    "Track_z0": ak.Array([[10.0], [10.0]]),
                    "Track_px0": ak.Array([[10.0], [10.0]]),
                    "Track_py0": ak.Array([[5.0], [5.0]]),
                    "Track_pz0": ak.Array([[50000.0], [60000.0]]),
                    "Track_charge": ak.Array([[1.0], [-1.0]]),
                    "Track_Chi2": ak.Array([[10.0], [12.0]]),
                    "Track_nDoF": ak.Array([[13.0], [13.0]]),
                    "Track_nLayers": ak.Array([[15], [16]]),
                    "Track_nMeasurements": ak.Array([[4, 5, 16], [17]]),
                }
            arr, diag = ext._extract_mc_tree(root_path, skip_offset=0, nevents_requested=2, mode="mc_3st")
            self.assertIn("Track_nMeasurements", diag["branch_length_mismatches"])
            self.assertEqual(diag["branch_length_mismatches"]["Track_nMeasurements"]["n_mismatched_events"], 1)
            # Must fill sentinel -1, NEVER shift pre-selection value 5 onto event 1!
            self.assertTrue(np.all(arr["trk_nmeas"] == -1), f"Got corrupted trk_nmeas: {arr['trk_nmeas']}")
            self.assertTrue(np.array_equal(arr["trk_nlayers"], np.array([15, 16], dtype=np.int32)))

            # Filtered tree check (nevents_requested=500 but only 2 written) -> evt_source_entry == -1
            arr_filt, diag_filt = ext._extract_mc_tree(root_path, skip_offset=100, nevents_requested=500, mode="real_data")
            self.assertTrue(diag_filt["is_filtered"])
            self.assertTrue(np.all(arr_filt["evt_source_entry"] == -1))

    # ------------------------------------------------------------------
    # 4. Real archived B0 4-st & P3 fiducial efficiency + rmax_bins + qmis_hi!
    # ------------------------------------------------------------------
    def test_archived_b0_fiducial_eff_rmax_bins_and_qmis_hi(self) -> None:
        recs_b0 = agg._load_arm_shards(ARCHIVED_RUN_DIR, "B0")
        self.assertEqual(len(recs_b0), 31)
        freg = agg._canonical_file_registry([recs_b0])

        # 4-station muons: exact intersection 2,563 / 2,842 = 90.18%, NEVER 100%!
        mu4_recs = [r for r in recs_b0 if r["meta"]["mode"] == "mc_4st" and r["meta"]["group"] in ("P1", "P2")]
        arr4 = agg._concat_mc_group(mu4_recs, "fwd_", file_registry=freg)
        s4 = agg.summarize_mc_arrays(arr4, is_4st=True)
        self.assertEqual(s4["n_fid_truth"], 2842)
        self.assertEqual(s4["n_fid_matched"], 2563)
        self.assertEqual(s4["n_nonfid_matched"], 546)
        self.assertEqual(s4["n_duplicates"], 1)
        self.assertAlmostEqual(s4["fid_eff_pct"], 100.0 * 2563 / 2842, places=4)
        self.assertLess(s4["fid_eff_pct"], 95.0)

        # P3 dark photons: exact intersection 11,883 / 15,644 = 75.96%, secondaries separated!
        dp_recs = [r for r in recs_b0 if r["meta"]["group"] == "P3"]
        arr_dp = agg._concat_mc_group(dp_recs, "fwd_", file_registry=freg)
        sdp = agg.summarize_mc_arrays(arr_dp, is_4st=False)
        self.assertEqual(sdp["n_fid_truth"], 15644)
        self.assertEqual(sdp["n_fid_matched"], 11883)
        self.assertEqual(sdp["n_nonfid_matched"], 58)
        self.assertEqual(sdp["n_duplicates"], 30)
        self.assertAlmostEqual(sdp["fid_eff_pct"], 100.0 * 11883 / 15644, places=4)
        self.assertGreater(sdp["n_high_purity_secondaries"], 200)

        # 3-station muons: qmis_hi != qmis_ge1TeV (catches N-01 shadowing!) + non-truncated rmax_bins!
        mu3_recs = [r for r in recs_b0 if r["meta"]["mode"] == "mc_3st" and r["meta"]["group"] in ("P1", "P2")]
        arr3 = agg._concat_mc_group(mu3_recs, "fwd_", file_registry=freg)
        s3 = agg.summarize_mc_arrays(arr3, is_4st=False)
        self.assertLess(s3["qmis_lo_pct"], s3["qmis_pct"])
        self.assertLess(s3["qmis_pct"], s3["qmis_hi_pct"])
        self.assertLess(s3["qmis_hi_pct"], s3["qmis_ge1TeV_pct"])
        self.assertNotAlmostEqual(s3["qmis_hi_pct"], s3["qmis_ge1TeV_pct"], places=2)
        self.assertLess(s3["qmis_ge1TeV_lo_pct"], s3["qmis_ge1TeV_pct"])
        self.assertLess(s3["qmis_ge1TeV_pct"], s3["qmis_ge1TeV_hi_pct"])

        # Non-truncated rmax_bins includes >=95 mm bin so 0% of muons are silently dropped!
        rmax_labels = [b["bin_mm"] for b in s3["rmax_bins"]]
        self.assertIn(">=95", rmax_labels)
        ge95_bin = [b for b in s3["rmax_bins"] if b["bin_mm"] == ">=95"][0]
        self.assertGreater(ge95_bin["n_matched"], 1500)
        self.assertEqual(sum(b["n_matched"] for b in s3["rmax_bins"]), s3["n_unique_matched"])

    # ------------------------------------------------------------------
    # 5. Real mra_final/LastTest.log -> 35 refit failures & 47 overlaps; missing -> None!
    # ------------------------------------------------------------------
    def test_log_parser_real_lasttest_and_missing_log(self) -> None:
        self.assertTrue(ARCHIVED_LASTTEST_LOG.is_file(), f"Missing archived log: {ARCHIVED_LASTTEST_LOG}")
        parsed = cfg.parse_reco_log(ARCHIVED_LASTTEST_LOG)
        self.assertFalse(parsed["log_missing"])
        self.assertEqual(parsed["n_ckf_refit_warn"], 35)
        self.assertEqual(parsed["n_refit_fallback"], 35)
        self.assertEqual(parsed["n_kf_too_few_meas"], 35)
        self.assertEqual(parsed["n_layer_overlap"], 47)
        self.assertGreater(parsed["n_errors"], 0)
        self.assertGreater(parsed["n_warnings"], 0)

        # Missing log MUST return log_missing=True and None counts (NEVER 0!)
        missing = cfg.parse_reco_log(Path("/nonexistent/path/definitely_missing_reco.log"))
        self.assertTrue(missing["log_missing"])
        self.assertIsNone(missing["n_errors"])
        self.assertIsNone(missing["n_warnings"])
        self.assertIsNone(missing["n_refit_fallback"])
        self.assertIsNone(missing["n_layer_overlap"])

        # Synthetic CKF2 mutually exclusive refit counters + closure check
        with tempfile.TemporaryDirectory(prefix="test_mr523_ckf2log_") as td:
            lp = Path(td) / "ckf2_refit.log"
            lp.write_text(
                "CKF2 INFO 100 events processed.\n"
                "CKF2 INFO 120 seeds.\n"
                "CKF2 INFO 95 selected and re-fitted tracks.\n"
                "CKF2 INFO Refit summary: refit_not_attempted=5 refit_succeeded=80 "
                "refit_failed=10 refit_fallback_ckf=8 refit_no_output=2\n"
            )
            p_ckf = cfg.parse_reco_log(lp)
            self.assertEqual(p_ckf["refit_not_attempted"], 5)
            self.assertEqual(p_ckf["refit_succeeded"], 80)
            self.assertEqual(p_ckf["refit_failed"], 10)
            self.assertEqual(p_ckf["refit_fallback_ckf"], 8)
            self.assertEqual(p_ckf["refit_no_output"], 2)
            self.assertTrue(p_ckf["refit_closure_ok"])

    # ------------------------------------------------------------------
    # 6. Repo-root aggregate_and_plot.py --help -> exit 0!
    # ------------------------------------------------------------------
    def test_aggregate_and_plot_help_from_repo_root(self) -> None:
        proc = subprocess.run(
            [sys.executable, "analysis/mr523_audit/aggregate_and_plot.py", "--help"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, f"stderr={proc.stderr}")
        self.assertIn("--strict-gates", proc.stdout)

    # ------------------------------------------------------------------
    # 7. Build scripts, Phase F-v2 Part 1 & Part 2 configs, labels, McNemar
    # ------------------------------------------------------------------
    def test_build_scripts_and_phase_f_v2_configs(self) -> None:
        # build_one_baseline.sh must NOT end with unconditional `exit 0`
        b1_txt = (SCRIPTS_DIR / "build_one_baseline.sh").read_text()
        self.assertNotIn("\nexit 0", b1_txt)
        self.assertIn('exit "${VERIFY_RC}"', b1_txt)
        self.assertIn('exit "${CTEST_RC}"', b1_txt)
        self.assertIn("not found", b1_txt)

        # build_overlay_branch.sh must document NeutrinoSearch and exit non-zero on failure
        bov_txt = (SCRIPTS_DIR / "build_overlay_branch.sh").read_text()
        self.assertIn("NeutrinoSearch", bov_txt)
        self.assertIn('exit "${VERIFY_RC}"', bov_txt)
        self.assertIn('exit "${CTEST_RC}"', bov_txt)

        # prepare_phase_f.py must reject invalid --groups P6 and point to repo worker_phase_f.sh
        prep_txt = (SCRIPTS_DIR / "prepare_phase_f.py").read_text()
        self.assertIn('SCRIPT_DIR / "worker_phase_f.sh"', prep_txt)
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "prepare_phase_f.py"), "--groups", "P6", "--dry-run"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(proc.returncode, 0)

        # Phase F-v2 Part 1 (16 ablation arms, 12 shards) & Part 2 (B0, B0_prereq, B1, B4..B8, 31 shards)
        self.assertEqual(len(cfg.PHASE_F_V2_PART1_ARMS), 16)
        self.assertEqual(len(cfg.build_ablation_shards()), 12)
        self.assertEqual(cfg.PHASE_F_V2_ARMS, ("B0", "B0_prereq", "B1", "B4", "B5", "B6", "B7", "B8"))
        pilot = cfg.build_pilot_shards()
        self.assertEqual(len(pilot), 31)
        merge_shards = [s["shard_tag"] for s in pilot if s.get("run_merge")]
        self.assertIn("p1_4st_100047_s0", merge_shards)
        self.assertIn("p5_data_015849_4st", merge_shards)
        rt_shards = [s["shard_tag"] for s in pilot if s.get("run_roundtrip")]
        self.assertIn("p3_3st_110038_f00_s0", rt_shards)
        self.assertIn("p5_data_015849_4st", rt_shards)
        self.assertIn("p5_data_020012_fasernu05", rt_shards)
        self.assertIn("p5_data_022404_fasernu05", rt_shards)

        # Honest comparison labels: B7 vs B6 NOT "Pure Coordinate Rotation"; B8 vs B7 is actual MR D
        pair_map = {(a, b): desc for a, b, desc in agg.COMPARISON_PAIRS}
        self.assertNotIn("Pure Coordinate Rotation", pair_map[("B7", "B6")])
        self.assertIn("covPhi", pair_map[("B7", "B6")])
        self.assertIn(("B8", "B7"), pair_map)
        self.assertIn("MR D", pair_map[("B8", "B7")])

        # Exact two-sided McNemar p-value matches scipy binomtest
        expected_p = float(binomtest(2, 12, 0.5, alternative="two-sided").pvalue)
        self.assertAlmostEqual(agg.exact_mcnemar_pvalue(10, 2), expected_p, places=12)
        self.assertEqual(agg.exact_mcnemar_pvalue(0, 0), 1.0)

    def test_plot_generation_and_dynamic_fig06(self) -> None:
        """Smoke-test full plotting (fig01..fig06 + multi-page PDF) on archived B0+B4+B5."""
        with tempfile.TemporaryDirectory(prefix="test_mr523_plots_") as td:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir",
                    str(ARCHIVED_RUN_DIR),
                    "--arms",
                    "B0",
                    "B4",
                    "B5",
                    "--out-dir",
                    td,
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, f"stderr={proc.stderr}")
            out_p = Path(td)
            self.assertTrue((out_p / "phase_f_summary.json").is_file())
            self.assertTrue((out_p / "figures" / "phase_f_validation_report.pdf").is_file())
            for i in range(1, 7):
                matches = list((out_p / "figures" / "png").glob(f"fig0{i}_*.png"))
                self.assertEqual(len(matches), 1, f"Missing fig0{i} PNG")
            # Confirm fig06 source contains zero hardcoded legacy strings
            agg_src = (ANALYSIS_DIR / "aggregate_and_plot.py").read_text()
            self.assertNotIn("B4 vs B0 = 0/0/0", agg_src)
            self.assertNotIn("3.98e-13", agg_src)

    def test_prepare_phase_f_v2_part1_and_part2_dry_run(self) -> None:
        """Verify prepare_phase_f.py generates 192 Part 1 & 248 Part 2 tasks cleanly."""
        import json
        from unittest import mock
        import prepare_phase_f as prep

        with tempfile.TemporaryDirectory(prefix="test_mr523_prep_") as td:
            td_p = Path(td)
            with (
                mock.patch.object(prep, "VAL_RUNS_ROOT", td_p / "runs"),
                mock.patch.object(prep, "AFS_SUBMIT_ROOT", td_p / "condor"),
            ):
                # Part 1: 16 arms x 12 shards = 192 tasks (legacy dry-run uses --allow-unverified-baseline)
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "p1", "--suite", "v2_part1", "--dry-run", "--allow-unverified-baseline"],
                ):
                    self.assertEqual(prep.main(), 0)
                m1 = json.loads((td_p / "runs" / "p1" / "manifest.json").read_text())
                self.assertEqual(m1["n_total_tasks"], 192)
                self.assertEqual(m1["skipped_ok"], 0)
                self.assertEqual(Path(m1["worker_sh"]).resolve(), (SCRIPTS_DIR / "worker_phase_f.sh").resolve())

                # Part 2: 8 arms x 31 shards = 248 tasks
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "p2", "--suite", "v2_part2", "--dry-run", "--allow-unverified-baseline"],
                ):
                    self.assertEqual(prep.main(), 0)
                m2 = json.loads((td_p / "runs" / "p2" / "manifest.json").read_text())
                self.assertEqual(m2["n_total_tasks"], 248)
                self.assertEqual(m2["arms"], ["B0", "B0_prereq", "B1", "B4", "B5", "B6", "B7", "B8"])

                # --only-missing MUST NOT skip a shard that is missing log_summary.json!
                first_shard = cfg.build_pilot_shards()[0]
                shard_dir = td_p / "runs" / "p2" / "shards" / "B0" / first_shard["shard_tag"]
                shard_dir.mkdir(parents=True, exist_ok=True)
                (shard_dir / "summary.json").write_text(
                    json.dumps({
                        "status": "ok",
                        "git_sha": cfg.ARM_SPECS["B0"]["expected_git_sha"],
                        "arm": "B0",
                        "shard_tag": first_shard["shard_tag"],
                        "input_file": first_shard["input_file"],
                        "skip": first_shard["skip"],
                        "nevents_requested": first_shard["nevents"],
                        "mode": first_shard["mode"],
                        "rotated": False,
                        "mrd_enabled": False,
                        "mrd_switches": {},
                        "ablation_switches": {},
                    })
                )
                (shard_dir / "shard.npz").write_bytes(b"NPZ")
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "p2", "--suite", "v2_part2", "--only-missing", "--dry-run", "--allow-unverified-baseline"],
                ):
                    self.assertEqual(prep.main(), 0)
                m2_miss = json.loads((td_p / "runs" / "p2" / "manifest.json").read_text())
                self.assertEqual(m2_miss["skipped_ok"], 0)
                # Once log_summary.json is present and non-empty (with matching provenance), --only-missing skips that 1 shard
                (shard_dir / "log_summary.json").write_text(json.dumps({"any_log_missing": False, "any_log_empty": False}))
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "p2", "--suite", "v2_part2", "--only-missing", "--dry-run", "--allow-unverified-baseline"],
                ):
                    self.assertEqual(prep.main(), 0)
                m2_ok = json.loads((td_p / "runs" / "p2" / "manifest.json").read_text())
                self.assertEqual(m2_ok["skipped_ok"], 1)
                self.assertEqual(m2_ok["n_total_tasks"], 247)

    # ------------------------------------------------------------------
    # 8. Strict-gates fail-closed on empty dir, partial/failed shards,
    #    any_log_missing, refit_closure_ok=False, and real-data/overlay drift
    # ------------------------------------------------------------------
    def _write_minimal_mc_shard(
        self,
        shard_dir: Path,
        *,
        arm: str,
        shard_tag: str,
        group: str = "P1",
        mode: str = "mc_3st",
        status: str = "ok",
        write_npz: bool = True,
        write_log_summary: bool = True,
        any_log_missing: bool = False,
        refit_closure_ok: bool | None = True,
        p0_val: float = 50000.0,
        wall_s: float | None = 12.5,
        max_rss_mb: float | None = 512.0,
    ) -> None:
        shard_dir.mkdir(parents=True, exist_ok=True)
        summary = {
            "status": status,
            "schema_version": 2,
            "mode": mode,
            "arm": arm,
            "group": group,
            "dataset_id": "100047",
            "shard_tag": shard_tag,
            "input_file": "/eos/fake/100047.root",
            "n_events": 2,
            "timing": {"wall_s": wall_s, "user_s": 10.0, "sys_s": 1.0, "max_rss_mb": max_rss_mb},
            "log_stats": {
                "log_missing": False,
                "n_errors": 0,
                "n_fatals": 0,
                "n_warnings": 0,
                "n_refit_fallback": 0,
                "n_layer_overlap": 0,
                "refit_succeeded": 2,
                "refit_closure_ok": refit_closure_ok,
            },
            "log_totals": {"n_errors": 0, "n_fatals": 0, "n_warnings": 0, "n_python_exc": 0},
        }
        cfg.atomic_write_json(shard_dir / "summary.json", summary)
        if write_log_summary:
            cfg.atomic_write_json(
                shard_dir / "log_summary.json",
                {
                    "any_log_missing": any_log_missing,
                    "logs": {
                        "reco": {"log_missing": False, "refit_closure_ok": refit_closure_ok},
                        "ntup_fwd": {"log_missing": any_log_missing},
                    },
                },
            )
        if write_npz:
            np.savez_compressed(
                shard_dir / "shard.npz",
                fwd_evt_source_entry=np.array([0, 1], dtype=np.int64),
                fwd_evt_event_id=np.array([10, 20], dtype=np.int64),
                fwd_evt_run_number=np.array([1, 1], dtype=np.int64),
                fwd_evt_n_long=np.array([1, 1], dtype=np.int32),
                fwd_evt_prop_err=np.array([0, 0], dtype=np.int32),
                fwd_evt_vertex_x=np.array([0.0, 0.0], dtype=np.float64),
                fwd_evt_vertex_y=np.array([0.0, 0.0], dtype=np.float64),
                fwd_evt_vertex_z=np.array([0.0, 0.0], dtype=np.float64),
                fwd_evt_vertex_chi2=np.array([-1.0, -1.0], dtype=np.float64),
                fwd_evt_valid_poca=np.array([0, 0], dtype=np.int8),
                fwd_trk_evt_idx=np.array([0, 1], dtype=np.int32),
                fwd_trk_cand_idx=np.array([0, 0], dtype=np.int32),
                fwd_trk_source_entry=np.array([0, 1], dtype=np.int64),
                fwd_trk_event_id=np.array([10, 20], dtype=np.int64),
                fwd_trk_run_number=np.array([1, 1], dtype=np.int64),
                fwd_trk_x0=np.array([1.0, 2.0], dtype=np.float64),
                fwd_trk_y0=np.array([1.0, 2.0], dtype=np.float64),
                fwd_trk_z0=np.array([10.0, 10.0], dtype=np.float64),
                fwd_trk_px0=np.array([5.0, -5.0], dtype=np.float64),
                fwd_trk_py0=np.array([2.0, -2.0], dtype=np.float64),
                fwd_trk_pz0=np.array([p0_val, p0_val], dtype=np.float64),
                fwd_trk_p0=np.array([p0_val, p0_val], dtype=np.float64),
                fwd_trk_charge=np.array([1.0, -1.0], dtype=np.float64),
                fwd_trk_chi2=np.array([10.0, 11.0], dtype=np.float64),
                fwd_trk_ndof=np.array([13.0, 13.0], dtype=np.float64),
                fwd_trk_nlayers=np.array([16, 16], dtype=np.int32),
                fwd_trk_nmeas=np.array([16, 16], dtype=np.int32),
                fwd_trk_st0=np.array([0, 0], dtype=np.int32),
                fwd_trk_st1=np.array([1, 1], dtype=np.int32),
                fwd_trk_st2=np.array([1, 1], dtype=np.int32),
                fwd_trk_st3=np.array([1, 1], dtype=np.int32),
                fwd_trk_rmax=np.array([25.0, 35.0], dtype=np.float64),
                fwd_trk_t_barcode=np.array([101, 102], dtype=np.int64),
                fwd_trk_t_purity=np.array([1.0, 1.0], dtype=np.float64),
                fwd_trk_matched=np.array([1, 1], dtype=np.int8),
                fwd_trk_is_hp_secondary=np.array([0, 0], dtype=np.int8),
                fwd_trk_p_true=np.array([50000.0, 50000.0], dtype=np.float64),
                fwd_trk_q_true=np.array([1.0, -1.0], dtype=np.float64),
                fwd_trk_pdg_true=np.array([-13, 13], dtype=np.int32),
                fwd_trk_tx_true=np.array([0.0001, -0.0001], dtype=np.float64),
                fwd_trk_ty_true=np.array([0.00004, -0.00004], dtype=np.float64),
                fwd_truth_source_entry=np.array([0, 1], dtype=np.int64),
                fwd_truth_event_id=np.array([10, 20], dtype=np.int64),
                fwd_truth_barcode=np.array([101, 102], dtype=np.int64),
                fwd_truth_pdg=np.array([-13, 13], dtype=np.int32),
                fwd_truth_p=np.array([50000.0, 50000.0], dtype=np.float64),
                fwd_truth_px=np.array([5.0, -5.0], dtype=np.float64),
                fwd_truth_py=np.array([2.0, -2.0], dtype=np.float64),
                fwd_truth_pz=np.array([50000.0, 50000.0], dtype=np.float64),
                fwd_truth_q=np.array([1.0, -1.0], dtype=np.float64),
                fwd_truth_fid=np.array([1, 1], dtype=np.int8),
            )

    def test_strict_gates_fails_on_empty_partial_failed_missing_log_and_closure(self) -> None:
        # (1) Empty run dir without --arms / --expected-shards MUST FAIL under --strict-gates!
        with tempfile.TemporaryDirectory(prefix="test_mr523_empty_") as td:
            run_dir = Path(td) / "empty_run"
            (run_dir / "shards").mkdir(parents=True)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir",
                    str(run_dir),
                    "--out-dir",
                    str(Path(td) / "out"),
                    "--no-plots",
                    "--strict-gates",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0, "Empty shards dir must NEVER pass --strict-gates")
            self.assertIn("no_arms_loaded", proc.stderr)

        # (2) Partial + failed shards auto-detected from manifest.json (no CLI --arms/--expected-shards)
        with tempfile.TemporaryDirectory(prefix="test_mr523_partial_") as td:
            run_dir = Path(td) / "partial_run"
            cfg.atomic_write_json(
                run_dir / "manifest.json",
                {"run_id": "partial_run", "suite": "v2_part2", "arms": ["B0", "B4"], "n_shards_per_arm": 2},
            )
            self._write_minimal_mc_shard(run_dir / "shards" / "B0" / "s0", arm="B0", shard_tag="s0")
            self._write_minimal_mc_shard(
                run_dir / "shards" / "B0" / "s1", arm="B0", shard_tag="s1", status="failed", write_npz=False
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir",
                    str(run_dir),
                    "--out-dir",
                    str(Path(td) / "out"),
                    "--no-plots",
                    "--strict-gates",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("missing_arm:B4", proc.stderr)
            self.assertIn("missing_shards:B0(1/2)", proc.stderr)
            self.assertIn("incomplete_or_failed_shards:B0(1)", proc.stderr)

        # (3) log_summary.json["any_log_missing"]=True & refit_closure_ok=False MUST fail --strict-gates
        with tempfile.TemporaryDirectory(prefix="test_mr523_loggate_") as td:
            run_dir = Path(td) / "loggate_run"
            cfg.atomic_write_json(
                run_dir / "manifest.json",
                {"run_id": "loggate_run", "arms": ["B0"], "n_shards_per_arm": 1},
            )
            self._write_minimal_mc_shard(
                run_dir / "shards" / "B0" / "s0",
                arm="B0",
                shard_tag="s0",
                any_log_missing=True,
                refit_closure_ok=False,
                wall_s=None,
                max_rss_mb=None,
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir",
                    str(run_dir),
                    "--out-dir",
                    str(Path(td) / "out"),
                    "--no-plots",
                    "--strict-gates",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("missing_logs:B0(1)", proc.stderr)
            self.assertIn("refit_closure_fail:B0(1)", proc.stderr)

    def test_compare_real_data_and_overlay_fail_on_reordering_drift_and_tag_mismatch(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test_mr523_rdcmp_") as td:
            td_p = Path(td)
            # Reordered events WITH drifted momentum + merge_ drift -> MUST FAIL zero_drift_pass!
            p_a = td_p / "rd_a.npz"
            p_b = td_p / "rd_b.npz"
            np.savez_compressed(
                p_a,
                fwd_evt_run_number=np.array([15849, 15849], dtype=np.int64),
                fwd_evt_event_id=np.array([10, 20], dtype=np.int64),
                fwd_evt_n_long=np.array([1, 1], dtype=np.int32),
                fwd_trk_run_number=np.array([15849, 15849], dtype=np.int64),
                fwd_trk_event_id=np.array([10, 20], dtype=np.int64),
                fwd_trk_cand_idx=np.array([0, 0], dtype=np.int32),
                fwd_trk_p0=np.array([50000.0, 60000.0], dtype=np.float64),
                fwd_trk_x0=np.array([1.0, 2.0], dtype=np.float64),
                fwd_trk_y0=np.array([1.0, 2.0], dtype=np.float64),
                fwd_trk_z0=np.array([10.0, 10.0], dtype=np.float64),
                merge_evt_run_number=np.array([15849, 15849], dtype=np.int64),
                merge_evt_event_id=np.array([10, 20], dtype=np.int64),
                merge_evt_n_long=np.array([1, 1], dtype=np.int32),
                merge_trk_run_number=np.array([15849, 15849], dtype=np.int64),
                merge_trk_event_id=np.array([10, 20], dtype=np.int64),
                merge_trk_cand_idx=np.array([0, 0], dtype=np.int32),
                merge_trk_p0=np.array([51000.0, 61000.0], dtype=np.float64),
                merge_trk_x0=np.array([1.0, 2.0], dtype=np.float64),
                merge_trk_y0=np.array([1.0, 2.0], dtype=np.float64),
                merge_trk_z0=np.array([10.0, 10.0], dtype=np.float64),
            )
            # Reordered (20, 10) AND drifted p0 on event 10 (50000 -> 55000)
            np.savez_compressed(
                p_b,
                fwd_evt_run_number=np.array([15849, 15849], dtype=np.int64),
                fwd_evt_event_id=np.array([20, 10], dtype=np.int64),
                fwd_evt_n_long=np.array([1, 1], dtype=np.int32),
                fwd_trk_run_number=np.array([15849, 15849], dtype=np.int64),
                fwd_trk_event_id=np.array([20, 10], dtype=np.int64),
                fwd_trk_cand_idx=np.array([0, 0], dtype=np.int32),
                fwd_trk_p0=np.array([60000.0, 55000.0], dtype=np.float64),
                fwd_trk_x0=np.array([2.0, 1.0], dtype=np.float64),
                fwd_trk_y0=np.array([2.0, 1.0], dtype=np.float64),
                fwd_trk_z0=np.array([10.0, 10.0], dtype=np.float64),
                merge_evt_run_number=np.array([15849, 15849], dtype=np.int64),
                merge_evt_event_id=np.array([20, 10], dtype=np.int64),
                merge_evt_n_long=np.array([1, 1], dtype=np.int32),
                merge_trk_run_number=np.array([15849, 15849], dtype=np.int64),
                merge_trk_event_id=np.array([20, 10], dtype=np.int64),
                merge_trk_cand_idx=np.array([0, 0], dtype=np.int32),
                merge_trk_p0=np.array([61000.0, 51000.0], dtype=np.float64),
                merge_trk_x0=np.array([2.0, 1.0], dtype=np.float64),
                merge_trk_y0=np.array([2.0, 1.0], dtype=np.float64),
                merge_trk_z0=np.array([10.0, 10.0], dtype=np.float64),
            )
            rec_a = [{"meta": {"shard_tag": "p5_data_015849_4st"}, "npz_path": p_a}]
            rec_b = [{"meta": {"shard_tag": "p5_data_015849_4st"}, "npz_path": p_b}]
            res = agg.compare_real_data_arms(rec_b, rec_a)
            self.assertFalse(res["zero_drift_pass"])
            self.assertAlmostEqual(res["max_abs_rel_dp"], 0.1, places=6)
            self.assertTrue(res["merge"]["zero_drift_pass"])

            # Missing shard tag in overlay comparison MUST fail zero_drift_pass!
            ov_p = td_p / "ov.npz"
            np.savez_compressed(
                ov_p,
                evt_run_number=np.array([1, 1], dtype=np.int64),
                evt_event_id=np.array([1, 2], dtype=np.int64),
                evt_pass_c2r=np.array([1, 1], dtype=np.int8),
                evt_lt=np.array([2, 2], dtype=np.int32),
            )
            ov_t = [{"meta": {"shard_tag": "p4_a"}, "npz_path": ov_p}]
            ov_r = [
                {"meta": {"shard_tag": "p4_a"}, "npz_path": ov_p},
                {"meta": {"shard_tag": "p4_b"}, "npz_path": ov_p},
            ]
            ov_res = agg.compare_overlay_arms(ov_t, ov_r)
            self.assertFalse(ov_res["shard_tags_match"])
            self.assertFalse(ov_res["zero_drift_pass"])

    # ------------------------------------------------------------------
    # 9. v2_part1 pairwise comparisons & 16-arm plot generation
    # ------------------------------------------------------------------
    def test_v2_part1_pairwise_comparisons_and_16_arm_plots(self) -> None:
        import json

        # Non-duplicated x-tick label check for fig04
        self.assertEqual(agg._arm_xtick_label("OFF_Base"), "OFF_Base")
        self.assertEqual(agg._arm_xtick_label("B0"), "B0\n(Master OFF)")

        with tempfile.TemporaryDirectory(prefix="test_mr523_part1_") as td:
            run_dir = Path(td) / "part1_run"
            out_dir = Path(td) / "part1_out"
            cfg.atomic_write_json(
                run_dir / "manifest.json",
                {
                    "run_id": "part1_run",
                    "suite": "v2_part1",
                    "arms": list(cfg.PHASE_F_V2_PART1_ARMS),
                    "n_shards_per_arm": 3,
                },
            )
            for idx_a, arm in enumerate(cfg.PHASE_F_V2_PART1_ARMS):
                # 1 P1 mc_3st shard + 1 P3 dark photon shard + 1 P4 overlay shard
                self._write_minimal_mc_shard(
                    run_dir / "shards" / arm / "abl_p1_3st_100047",
                    arm=arm,
                    shard_tag="abl_p1_3st_100047",
                    group="P1",
                    mode="mc_3st",
                    p0_val=50000.0 + idx_a * 100.0,
                )
                self._write_minimal_mc_shard(
                    run_dir / "shards" / arm / "abl_p3_3st_110051_f00",
                    arm=arm,
                    shard_tag="abl_p3_3st_110051_f00",
                    group="P3",
                    mode="mc_3st",
                    p0_val=48000.0 + idx_a * 50.0,
                )
                ov_dir = run_dir / "shards" / arm / "p4_ov_008749_b00"
                ov_dir.mkdir(parents=True, exist_ok=True)
                cfg.atomic_write_json(
                    ov_dir / "summary.json",
                    {
                        "status": "ok",
                        "schema_version": 2,
                        "mode": "overlay",
                        "arm": arm,
                        "group": "P4",
                        "dataset_id": "overlay_008749",
                        "shard_tag": "p4_ov_008749_b00",
                        "n_events": 4,
                        "timing": {"wall_s": 5.0, "user_s": 4.0, "sys_s": 0.5, "max_rss_mb": 400.0},
                        "log_stats": {
                            "log_missing": False,
                            "log_empty": False,
                            "terminal_ok": True,
                            "n_errors": 0,
                            "n_fatals": 0,
                            "n_warnings": 0,
                            "n_refit_fallback": 0,
                            "n_layer_overlap": 0,
                            "refit_succeeded": 4,
                            "refit_closure_ok": True,
                        },
                        "overlay_stats": {
                            "n_events": 4,
                            "global_c2r": {"den": 4, "num": 3 if idx_a % 2 == 0 else 4, "eff_pct": 75.0},
                            "crater_12p5_18p5": {"den": 2, "num": 1, "eff_pct": 50.0},
                            "small_dY0_lt2": {"den": 1, "num": 1, "eff_pct": 100.0},
                            "small_dR1_lt5": {"den": 1, "num": 1, "eff_pct": 100.0},
                            "plateau_dR1_30_70": {"den": 1, "num": 1, "eff_pct": 100.0},
                        },
                    },
                )
                cfg.atomic_write_json(ov_dir / "log_summary.json", {"any_log_missing": False, "logs": {"reco": {"log_missing": False}}})
                np.savez_compressed(
                    ov_dir / "shard.npz",
                    evt_run_number=np.array([8749, 8749, 8749, 8749], dtype=np.int64),
                    evt_event_id=np.array([1, 2, 3, 4], dtype=np.int64),
                    evt_lt=np.array([2, 2, 2, 2], dtype=np.int32),
                    evt_pass_c2r=np.array([1, 1, 1, 0 if idx_a % 2 == 0 else 1], dtype=np.int8),
                )

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir",
                    str(run_dir),
                    "--out-dir",
                    str(out_dir),
                    "--strict-gates",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, f"stderr={proc.stderr}")
            summ = json.loads((out_dir / "phase_f_summary.json").read_text())
            pw = summ["pairwise_comparisons"]
            for expected_pair in (
                "OFF_onlyF2_vs_OFF_Base",
                "OFF_onlyF3_vs_OFF_Base",
                "OFF_onlyF4a_vs_OFF_Base",
                "OFF_onlyF4b_vs_OFF_Base",
                "OFF_onlyF6_vs_OFF_Base",
                "OFF_FullB1_vs_OFF_Base",
                "OFF_noF2_vs_OFF_FullB1",
                "OFF_noF3_vs_OFF_FullB1",
                "OFF_noF4_vs_OFF_FullB1",
                "OFF_noF6_vs_OFF_FullB1",
                "ON_onlyF2_vs_ON_Base",
                "ON_onlyF3_vs_ON_Base",
                "ON_FullB1_vs_ON_Base",
                "ON_noF3_vs_ON_FullB1",
            ):
                self.assertIn(expected_pair, pw, f"Missing Part 1 pair: {expected_pair}")
                self.assertIn("overlay", pw[expected_pair])
                self.assertIn("mc_3st_dark_photon", pw[expected_pair])
            # Verify figures generated cleanly for 16 arms
            self.assertTrue((out_dir / "figures" / "phase_f_validation_report.pdf").is_file())
            self.assertTrue((out_dir / "figures" / "png" / "fig01_muon_3st_momentum_and_qmis.png").is_file())
            self.assertTrue((out_dir / "figures" / "png" / "fig04_overlay_crater_comparison.png").is_file())
            self.assertTrue((out_dir / "figures" / "png" / "fig06_event_by_event_and_realdata.png").is_file())

    # ------------------------------------------------------------------
    # 10. Strict RFC 8259 JSON serialization (rejects NaN/Inf, non-mutating)
    # ------------------------------------------------------------------
    def test_strict_rfc8259_json_no_nan_and_non_mutating(self) -> None:
        import json

        def _reject_const(token: str) -> None:
            raise ValueError(f"Non-RFC8259 JSON token encountered: {token}")

        original = {
            "nan_val": float("nan"),
            "pos_inf": float("inf"),
            "neg_inf": float("-inf"),
            "np_nan": np.float64(np.nan),
            "np_int": np.int64(42),
            "np_bool": np.bool_(True),
            "nested": [1.5, float("nan"), {"ok": np.float32(2.5)}],
        }
        with tempfile.TemporaryDirectory(prefix="test_mr523_json_") as td:
            out_p = Path(td) / "strict.json"
            cfg.atomic_write_json(out_p, original)
            # Input payload must NOT be mutated
            self.assertTrue(math.isnan(original["nan_val"]))
            self.assertTrue(math.isnan(original["nested"][1]))
            # Output MUST parse cleanly under strict RFC 8259 (no NaN/Infinity tokens!)
            parsed = json.loads(out_p.read_text(), parse_constant=_reject_const)
            self.assertIsNone(parsed["nan_val"])
            self.assertIsNone(parsed["pos_inf"])
            self.assertIsNone(parsed["neg_inf"])
            self.assertIsNone(parsed["np_nan"])
            self.assertEqual(parsed["np_int"], 42)
            self.assertIs(parsed["np_bool"], True)
            self.assertEqual(parsed["nested"], [1.5, None, {"ok": 2.5}])

    # ------------------------------------------------------------------
    # 11. overlay_phase_f.py & run_phase_f_reco.py MR D + F2..F6 switches
    # ------------------------------------------------------------------
    def test_overlay_and_reco_wrapper_mrd_and_ablation_fail_closed(self) -> None:
        import types
        import run_phase_f_reco as wrap

        # Check overlay_phase_f.py uses capital IsolateCandidateSmoothing & never sets covLoc0 in ckf_kwargs
        ov_src = (SCRIPTS_DIR / "overlay_phase_f.py").read_text()
        self.assertNotIn("isolateCandidateSmoothing", ov_src)
        self.assertNotIn('ckf_kwargs["covLoc0"]', ov_src)
        self.assertNotIn('ckf_kwargs["covLoc1"]', ov_src)

        # Check worker_phase_f.sh fixes exit codes, uses compat_rcs.json, and dispatches run_phase_f_reco.py
        w_src = (SCRIPTS_DIR / "worker_phase_f.sh").read_text()
        self.assertIn("run_phase_f_reco.py", w_src)
        self.assertIn("compat_rcs.json", w_src)
        self.assertNotIn("printf '%q'", w_src)
        self.assertIn("exit $(( RC != 0 ? RC : 21 ))", w_src)
        self.assertIn("exit $(( crc != 0 ? crc : 22 ))", w_src)
        self.assertIn("exit $(( rc != 0 ? rc : 22 ))", w_src)

        # Check common_env.sh subshell cleanup & build_*.sh stale summary removal
        self.assertIn(") || _rc=$?", (SCRIPTS_DIR / "common_env.sh").read_text())
        b1_rm_lines = [ln for ln in (SCRIPTS_DIR / "build_one_baseline.sh").read_text().splitlines() if "rm -f" in ln]
        self.assertTrue(any('"${SUMMARY_JSON}"' in ln for ln in b1_rm_lines))
        self.assertIn('"${SUMMARY_JSON}"', (SCRIPTS_DIR / "build_overlay_branch.sh").read_text().splitlines()[17])

        # Mock CKF2Cfg + TrackSeed + KalmanFitterTool1 matching real CKF2Config.py semantics
        def _make_mock_ckf2_module(*, include_ablation_props: bool = True, include_mrd_props: bool = True):
            mod = types.ModuleType("CKF2Config")

            def _ckf2_cfg(flags, actsOutputTag="tag", **kwargs):
                use_lt = kwargs.pop("useLocalTangent", False)
                aniso = kwargs.pop("anisotropicRotatedCovPhi", False)
                # Strict check: covLoc0/covLoc1 must NOT be passed into CKF2Cfg kwargs!
                for forbidden in ("covLoc0", "covLoc1", "isolateCandidateSmoothing"):
                    if forbidden in kwargs:
                        raise AttributeError(f"CompFactory.CKF2 has no property '{forbidden}'")
                iso_smooth = kwargs.pop("IsolateCandidateSmoothing", False)

                ts = types.SimpleNamespace(covLoc0=81.0, covLoc1=0.0361, covPhi=8.41e-6)
                if include_mrd_props:
                    ts.UseLocalTangent = bool(use_lt)
                    if getattr(flags.TrackingGeometry, "ActsGeometryRotation", False) and aniso:
                        ts.covPhi = 1.0e-6

                ft1 = types.SimpleNamespace()
                if include_ablation_props:
                    ft1.F2_FullMatrixInflation = False
                    ft1.F4_RefitTransportMode = 0
                    ft1.F5_IFTStationZeroId = True
                    ft1.F6_PreUpdateOutlierChi2 = False

                alg = types.SimpleNamespace(
                    name=kwargs.get("name", "CKF2"),
                    TrackSeed=ts,
                    KalmanFitterTool1=ft1,
                )
                if include_mrd_props:
                    alg.IsolateCandidateSmoothing = bool(iso_smooth)
                return types.SimpleNamespace(
                    _alg=alg,
                    getEventAlgo=lambda n: alg if n == alg.name else (_ for _ in ()).throw(KeyError(n)),
                    getEventAlgos=lambda: [alg],
                )

            mod.CKF2Cfg = _ckf2_cfg
            return mod

        with tempfile.TemporaryDirectory(prefix="test_mr523_wrap_") as td:
            fake_reco = Path(td) / "faser_reco.py"
            fake_reco.write_text(
                "import types, sys\n"
                "from CKF2Config import CKF2Cfg\n"
                "flags = types.SimpleNamespace(TrackingGeometry=types.SimpleNamespace(ActsGeometryRotation='--rotateACTS' in sys.argv))\n"
                "acc1 = CKF2Cfg(flags, name='CKF2', actsOutputTag='4st')\n"
                "acc2 = CKF2Cfg(flags, name='CKF_woIFT', actsOutputTag='3st')\n"
                "RESULT_ALGS = [acc1._alg, acc2._alg]\n"
                "sys.exit(0)\n"
            )
            # (1) MR D arm B8 -> sets UseLocalTangent, anisotropicRotatedCovPhi (covPhi=1e-6), IsolateCandidateSmoothing
            mod_ok = _make_mock_ckf2_module()
            sys.modules["CKF2Config"] = mod_ok
            try:
                rc, trk = wrap.run_wrapped_reco(
                    ["--rotateACTS"], mrd_enabled=True, reco_path=fake_reco, ckf2_module=mod_ok
                )
                self.assertEqual(rc, 0)
                self.assertEqual(len(trk["calls"]), 2)
                self.assertEqual(
                    trk["calls"][0]["applied"],
                    ["IsolateCandidateSmoothing", "UseLocalTangent", "anisotropicRotatedCovPhi"],
                )

                # (2) Part 1 ablation -> sets TrackSeed.covLoc0/1 + F2/F4/F5/F6 on KalmanFitterTool1
                abl = {
                    "F2_FullMatrixInflation": True,
                    "F3_SwapSeedCovLoc01": True,
                    "F4_RefitTransportMode": 2,
                    "F5_IFTStationZeroId": True,
                    "F6_PreUpdateOutlierChi2": True,
                }
                rc_a, trk_a = wrap.run_wrapped_reco(
                    [], ablation=abl, reco_path=fake_reco, ckf2_module=mod_ok
                )
                self.assertEqual(rc_a, 0)
                self.assertEqual(len(trk_a["calls"]), 2)

                # Direct verify on apply_and_verify_ckf2_switches (including blueprint alias names)
                flags = types.SimpleNamespace(TrackingGeometry=types.SimpleNamespace(ActsGeometryRotation=False))
                alg = mod_ok.CKF2Cfg(flags, name="CKF_woIFT").getEventAlgo("CKF_woIFT")
                wrap.apply_and_verify_ckf2_switches(alg, ablation=abl)
                self.assertAlmostEqual(alg.TrackSeed.covLoc0, 0.0361, places=6)
                self.assertAlmostEqual(alg.TrackSeed.covLoc1, 81.0, places=6)
                self.assertTrue(alg.KalmanFitterTool1.F2_FullMatrixInflation)
                self.assertEqual(alg.KalmanFitterTool1.F4_RefitTransportMode, 2)
                self.assertTrue(alg.KalmanFitterTool1.F6_PreUpdateOutlierChi2)

                bp_alg = types.SimpleNamespace(
                    name="CKF_woIFT",
                    UseNativeTrackProxyRefit=False,
                    TrackSeed=types.SimpleNamespace(covLoc0=81.0, covLoc1=0.0361),
                    KalmanFitterTool1=types.SimpleNamespace(
                        FullMatrixSeedInflation=False,
                        RefitTransportMode=0,
                        UseStationIdForIFT=False,
                        UsePreUpdateInnovationChi2=False,
                    ),
                )
                wrap.apply_and_verify_ckf2_switches(bp_alg, ablation=abl)
                self.assertTrue(bp_alg.UseNativeTrackProxyRefit)
                self.assertTrue(bp_alg.KalmanFitterTool1.FullMatrixSeedInflation)
                self.assertEqual(bp_alg.KalmanFitterTool1.RefitTransportMode, 2)
                self.assertTrue(bp_alg.KalmanFitterTool1.UseStationIdForIFT)
                self.assertTrue(bp_alg.KalmanFitterTool1.UsePreUpdateInnovationChi2)

                # (3) Fail-closed RuntimeError when ablation property is missing (NO silent hasattr drop!)
                mod_no_abl = _make_mock_ckf2_module(include_ablation_props=False)
                sys.modules["CKF2Config"] = mod_no_abl
                with self.assertRaises(RuntimeError) as ctx_abl:
                    wrap.run_wrapped_reco([], ablation=abl, reco_path=fake_reco, ckf2_module=mod_no_abl)
                self.assertIn("F2_FullMatrixInflation", str(ctx_abl.exception))

                # (4) Fail-closed RuntimeError when MR D property is missing
                mod_no_mrd = _make_mock_ckf2_module(include_mrd_props=False)
                sys.modules["CKF2Config"] = mod_no_mrd
                with self.assertRaises(RuntimeError):
                    wrap.run_wrapped_reco(["--rotateACTS"], mrd_enabled=True, reco_path=fake_reco, ckf2_module=mod_no_mrd)

                # (5) Fail-closed RuntimeError when CKF2Cfg is never called (e.g. --noTracking)
                noop_reco = Path(td) / "noop_reco.py"
                noop_reco.write_text("import sys; sys.exit(0)\n")
                sys.modules["CKF2Config"] = mod_ok
                with self.assertRaises(RuntimeError) as ctx_noop:
                    wrap.run_wrapped_reco([], mrd_enabled=True, reco_path=noop_reco, ckf2_module=mod_ok)
                self.assertIn("never invoked", str(ctx_noop.exception))
            finally:
                sys.modules.pop("CKF2Config", None)

    # ------------------------------------------------------------------
    # 12. parse_reco_log against exact mrb0_prereq/CKF2.cxx format &
    #     broken closure + extract_shard POCA chi2==0 / all-NaN vertex_p*
    # ------------------------------------------------------------------
    def test_mrb0_ckf2_refit_format_broken_closure_and_poca_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test_mr523_mrb0log_") as td:
            # Exact mrb0_prereq/CKF2.cxx:364-374 format (valid closure)
            lp_ok = Path(td) / "mrb0_ok.log"
            lp_ok.write_text(
                "CKF2                                     INFO 100 events processed.\n"
                "CKF2                                     INFO 120 seeds.\n"
                "CKF2                                     INFO 95 selected and re-fitted tracks.\n"
                "CKF2                                     INFO Refit summary: not_attempted=5 succeeded=80 failed=10 fallback_ckf=8 no_output=2 total=95 selected=95\n"
            )
            p_ok = cfg.parse_reco_log(lp_ok)
            self.assertEqual(p_ok["refit_not_attempted"], 5)
            self.assertEqual(p_ok["refit_succeeded"], 80)
            self.assertEqual(p_ok["refit_failed"], 10)
            self.assertEqual(p_ok["refit_fallback_ckf"], 8)
            self.assertEqual(p_ok["refit_no_output"], 2)
            self.assertTrue(p_ok["refit_closure_ok"])

            # Broken closure when n_ckf_selected > 0 (sum=94 != 95)
            lp_bad1 = Path(td) / "mrb0_bad1.log"
            lp_bad1.write_text(
                "CKF2 INFO 95 selected and re-fitted tracks.\n"
                "CKF2 INFO Refit summary: not_attempted=5 succeeded=79 failed=10 fallback_ckf=8 no_output=2 total=94 selected=95\n"
            )
            self.assertFalse(cfg.parse_reco_log(lp_bad1)["refit_closure_ok"])

            # Broken closure when n_ckf_selected == 0 (s4=3 != 0 MUST be False, NOT True!)
            lp_bad0 = Path(td) / "mrb0_bad0.log"
            lp_bad0.write_text(
                "CKF2 INFO 0 selected and re-fitted tracks.\n"
                "CKF2 INFO Refit summary: not_attempted=0 succeeded=3 failed=0 fallback_ckf=0 no_output=0 total=3 selected=0\n"
            )
            self.assertFalse(cfg.parse_reco_log(lp_bad0)["refit_closure_ok"])

            # Exact 0/0 closure when n_ckf_selected == 0 -> True
            lp_zero = Path(td) / "mrb0_zero.log"
            lp_zero.write_text(
                "CKF2 INFO 0 selected and re-fitted tracks.\n"
                "CKF2 INFO Refit summary: not_attempted=0 succeeded=0 failed=0 fallback_ckf=0 no_output=0 total=0 selected=0\n"
            )
            self.assertTrue(cfg.parse_reco_log(lp_zero)["refit_closure_ok"])

        # extract_shard POCA edge cases: vertex_chi2 == 0.0 accepted; all-NaN vertex_p* fails when expect_poca=True!
        a, b = self._make_synthetic_roundtrip_arrays(valid_poca=True, valid_extrap=True)
        a["evt_vertex_chi2"][0] = 0.0
        b["evt_vertex_chi2"][0] = 0.0
        rt_zero_chi2 = ext.verify_roundtrip(a, b, expect_poca=True)
        self.assertTrue(rt_zero_chi2["roundtrip_pass"], f"chi2==0.0 must be valid: {rt_zero_chi2['failure_reasons']}")
        self.assertEqual(rt_zero_chi2["n_valid_poca_common"], 1)

        for vpk in (
            "evt_vertex_px0", "evt_vertex_py0", "evt_vertex_pz0", "evt_vertex_p0",
            "evt_vertex_px1", "evt_vertex_py1", "evt_vertex_pz1", "evt_vertex_p1",
        ):
            a[vpk][:] = math.nan
            b[vpk][:] = math.nan
        rt_nan_vp = ext.verify_roundtrip(a, b, expect_poca=True)
        self.assertFalse(rt_nan_vp["roundtrip_pass"])
        self.assertIn("zero_comparable_poca_momenta", rt_nan_vp["failure_reasons"])

    # ------------------------------------------------------------------
    # 13. R7 Counterexample 1 & 2: Deleting B4 roundtrips OR deleting
    #     pairwise_comparisons MUST fail evaluate_strict_gates AND CLI!
    # ------------------------------------------------------------------
    def test_r7_deleted_b4_roundtrips_and_deleted_pairwise_fail_strict_gates(self) -> None:
        import copy
        import json

        pilot_shards = cfg.build_pilot_shards()
        rt_shards = [s for s in pilot_shards if s.get("run_roundtrip")]
        self.assertEqual(len(rt_shards), 5)

        def _make_passing_part2_summary() -> dict[str, object]:
            arms_out: dict[str, object] = {}
            for arm in cfg.PHASE_F_V2_ARMS:
                rt_checks = []
                if cfg.is_rotatable_roundtrip_arm(arm):
                    for s in rt_shards:
                        is_poca = bool(s.get("expect_poca_roundtrip"))
                        rt_checks.append({
                            "shard_tag": s["shard_tag"],
                            "group": s["group"],
                            "mode": s["mode"],
                            "roundtrip_category": "mc_poca" if is_poca else "real_data_extrap_only",
                            "roundtrip": {
                                "roundtrip_pass": True,
                                "roundtrip_category": "mc_poca" if is_poca else "real_data_extrap_only",
                                "poca_applicable": is_poca,
                                "n_valid_poca_common": 5 if is_poca else 0,
                                "n_real_cov_branches": 0,
                                "n_compared_cov": 0,
                                "cov_status": "not_in_ntuple",
                                "failure_reasons": [],
                            },
                        })
                arms_out[arm] = {
                    "n_shards_ok": len(pilot_shards),
                    "loaded_shard_tags": sorted(s["shard_tag"] for s in pilot_shards),
                    "shard_specs_observed": {
                        s["shard_tag"]: {
                            "arm": arm,
                            "shard_tag": s["shard_tag"],
                            "input_file": s["input_file"],
                            "skip": s["skip"],
                            "nevents_requested": s["nevents"],
                            "mode": s["mode"],
                            "group": s["group"],
                            "has_fwd": s["mode"] != "overlay",
                            "has_bwd": bool(s.get("run_bwd", False)),
                            "has_merge": bool(s.get("run_merge", False)),
                        }
                        for s in pilot_shards
                    },
                    "n_failed_or_incomplete_shards": 0,
                    "n_missing_log_summary": 0,
                    "n_missing_logs": 0,
                    "n_empty_logs": 0,
                    "n_terminal_failures": 0,
                    "n_refit_closure_failures": 0,
                    "n_refit_closure_missing": 0 if cfg.ARM_SPECS[arm]["refit_counters_supported"] else len(pilot_shards),
                    "total_branch_length_mismatches": 0,
                    "mc_3st_muons": {"n_events": 5000, "fid_eff_pct": 95.0, "qmis_pct": 0.5, "qmis_n": 4000, "n_duplicate_shard_events": 0},
                    "mc_3st_muons_bwd": {"n_events": 5000},
                    "mc_4st_muons": {"n_events": 2000, "fid_eff_pct": 92.0, "qmis_pct": 0.3, "qmis_n": 1800, "n_duplicate_shard_events": 0},
                    "mc_4st_muons_bwd": {"n_events": 2000},
                    "mc_4st_muons_merge": {"n_events": 2000},
                    "mc_3st_dark_photon": {"n_events": 8000, "fid_eff_pct": 76.0, "qmis_pct": 1.0, "qmis_n": 6000, "n_duplicate_shard_events": 0},
                    "mc_3st_dark_photon_bwd": {"n_events": 8000},
                    "mc_3st_hadronic_p5": {"n_events": 400, "fid_eff_pct": 80.0, "qmis_pct": 1.0, "qmis_n": 300, "n_duplicate_shard_events": 0},
                    "mc_3st_hadronic_p5_bwd": {"n_events": 400},
                    "overlay": {"n_events": 110875},
                    "real_data": [
                        {"shard_tag": "p5_data_015849_4st", "n_events": 500, "n_tracks_fwd": 82, "n_tracks_merge": 77},
                        {"shard_tag": "p5_data_020012_fasernu05", "n_events": 500, "n_tracks_fwd": 90, "n_tracks_merge": None},
                        {"shard_tag": "p5_data_022404_fasernu05", "n_events": 500, "n_tracks_fwd": 85, "n_tracks_merge": None},
                    ],
                    "roundtrip_checks": rt_checks,
                }
            pw: dict[str, object] = {}
            arm_set = set(cfg.PHASE_F_V2_ARMS)
            all_pw_subgroups = (
                "mc_3st_muons",
                "mc_3st_muons_bwd",
                "mc_4st_muons",
                "mc_4st_muons_bwd",
                "mc_4st_muons_merge",
                "mc_3st_dark_photon",
                "mc_3st_dark_photon_bwd",
                "mc_3st_hadronic_p5",
                "mc_3st_hadronic_p5_bwd",
                "overlay",
                "real_data",
                "real_data_fasernu04",
                "real_data_fasernu04_fwd",
                "real_data_fasernu05",
            )
            for t_arm, r_arm, desc in agg.COMPARISON_PAIRS:
                if t_arm in arm_set and r_arm in arm_set:
                    pw[f"{t_arm}_vs_{r_arm}"] = {
                        "description": desc,
                        **{gk: {"zero_drift_pass": True} for gk in all_pw_subgroups},
                    }
            return {
                "suite": "v2_part2",
                "expected_arms": list(cfg.PHASE_F_V2_ARMS),
                "expected_shards_per_arm": len(pilot_shards),
                "arms": arms_out,
                "pairwise_comparisons": pw,
            }

        base_summary = _make_passing_part2_summary()
        self.assertEqual(agg.evaluate_strict_gates(base_summary), [])

        # Counterexample 1: Deleting all 5 B4 roundtrips -> MUST FAIL!
        mut_rt = copy.deepcopy(base_summary)
        mut_rt["arms"]["B4"]["roundtrip_checks"] = []
        v_rt = agg.evaluate_strict_gates(mut_rt)
        self.assertEqual(len([v for v in v_rt if v.startswith("missing_roundtrip:B4:")]), 5)

        # Counterexample 2: Deleting pairwise_comparisons -> MUST FAIL!
        mut_pw = copy.deepcopy(base_summary)
        mut_pw["pairwise_comparisons"] = {}
        v_pw = agg.evaluate_strict_gates(mut_pw)
        self.assertIn("missing_pairwise_comparisons", v_pw)
        self.assertIn("missing_pairwise_comparison:B5_vs_B4", v_pw)
        self.assertIn("missing_pairwise_comparison:B4_vs_B0_prereq", v_pw)

        # Verify CLI also returns non-zero when a rotatable arm (B4) omits a required roundtrip shard!
        with tempfile.TemporaryDirectory(prefix="test_mr523_rtcli_") as td:
            run_dir = Path(td) / "rt_missing_run"
            out_dir = Path(td) / "out"
            rt_shard = rt_shards[0]  # p3_3st_110038_f00_s0
            cfg.atomic_write_json(
                run_dir / "manifest.json",
                {
                    "run_id": "rt_missing_run",
                    "suite": "v2_part2",
                    "arms": ["B4"],
                    "n_shards_per_arm": 1,
                    "shards": [
                        {
                            "shard_tag": rt_shard["shard_tag"],
                            "group": rt_shard["group"],
                            "mode": rt_shard["mode"],
                            "dataset_id": rt_shard["dataset_id"],
                            "input_file": rt_shard["input_file"],
                            "skip": rt_shard["skip"],
                            "nevents": rt_shard["nevents"],
                            "run_bwd": False,
                            "run_merge": False,
                            "run_roundtrip": True,
                            "expect_poca_roundtrip": True,
                        }
                    ],
                },
            )
            self._write_minimal_mc_shard(
                run_dir / "shards" / "B4" / rt_shard["shard_tag"],
                arm="B4",
                shard_tag=rt_shard["shard_tag"],
                group=rt_shard["group"],
                mode=rt_shard["mode"],
            )
            # Align input_file/skip/nevents so the ONLY failure is missing roundtrip!
            sj_p = run_dir / "shards" / "B4" / rt_shard["shard_tag"] / "summary.json"
            sj_d = json.loads(sj_p.read_text())
            sj_d["input_file"] = rt_shard["input_file"]
            sj_d["skip"] = rt_shard["skip"]
            sj_d["nevents_requested"] = rt_shard["nevents"]
            cfg.atomic_write_json(sj_p, sj_d)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir",
                    str(run_dir),
                    "--out-dir",
                    str(out_dir),
                    "--no-plots",
                    "--strict-gates",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0, "Missing required roundtrip on B4 must fail CLI --strict-gates")
            self.assertIn(f"missing_roundtrip:B4:{rt_shard['shard_tag']}", proc.stderr)

        # Verify CLI returns non-zero when pairwise_comparisons is empty for a required pair (B4_vs_B0)
        with tempfile.TemporaryDirectory(prefix="test_mr523_pwcli_") as td:
            run_dir = Path(td) / "pw_missing_run"
            out_dir = Path(td) / "out"
            cfg.atomic_write_json(
                run_dir / "manifest.json",
                {"run_id": "pw_missing_run", "arms": ["B0", "B4"], "n_shards_per_arm": 1},
            )
            # B0 has P1 mc_3st shard; B4 has P3 mc_3st shard -> 0 overlapping groups -> pairwise_comparisons == {}
            self._write_minimal_mc_shard(
                run_dir / "shards" / "B0" / "s_p1", arm="B0", shard_tag="s_p1", group="P1", mode="mc_3st"
            )
            self._write_minimal_mc_shard(
                run_dir / "shards" / "B4" / "s_p3", arm="B4", shard_tag="s_p3", group="P3", mode="mc_3st"
            )
            proc_pw = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir",
                    str(run_dir),
                    "--out-dir",
                    str(out_dir),
                    "--no-plots",
                    "--strict-gates",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc_pw.returncode, 0, "Empty pairwise_comparisons for B0+B4 must fail CLI --strict-gates")
            self.assertIn("missing_pairwise_comparisons", proc_pw.stderr)
            self.assertIn("missing_pairwise_comparison:B4_vs_B0", proc_pw.stderr)

    # ------------------------------------------------------------------
    # 14. R7 Counterexample 3 & 4: Empty 0-byte log, missing terminal status,
    #     exact B0_prereq total=85/selected=95 + closure mismatch ERROR,
    #     and missing refit counters on refit_counters_supported=True arm!
    # ------------------------------------------------------------------
    def test_r7_empty_log_terminal_and_b0_prereq_refit_mismatch_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test_mr523_r7log_") as td:
            td_p = Path(td)
            # Counterexample 3: Empty 0-byte log -> log_empty=True, log_missing=False, terminal_ok=False!
            empty_log = td_p / "empty.log"
            empty_log.write_bytes(b"")
            p_empty = cfg.parse_reco_log(empty_log)
            self.assertTrue(p_empty["log_empty"])
            self.assertFalse(p_empty["log_missing"])
            self.assertFalse(p_empty["terminal_ok"])
            self.assertIsNone(p_empty["n_errors"])
            self.assertIsNone(p_empty["refit_closure_ok"])

            # Non-empty log without ApplicationMgr termination -> terminal_ok=False; with it -> terminal_ok=True
            no_term = td_p / "no_term.log"
            no_term.write_text("CKF2 INFO 10 events processed.\n")
            self.assertFalse(cfg.parse_reco_log(no_term)["terminal_ok"])

            with_term = td_p / "with_term.log"
            with_term.write_text(
                "CKF2 INFO 10 events processed.\n"
                "ApplicationMgr INFO Application Manager Terminated successfully\n"
            )
            self.assertTrue(cfg.parse_reco_log(with_term)["terminal_ok"])

            # Counterexample 4: Exact R7 B0_prereq log (s4=85, s5=95==selected, + mismatch ERROR)
            # Old buggy s5 branch falsely returned refit_closure_ok=True!
            bad_b0_log = td_p / "b0_prereq_bad.log"
            bad_b0_log.write_text(
                "CKF2 INFO 100 events processed.\n"
                "CKF2 INFO 95 selected and re-fitted tracks.\n"
                "CKF2 INFO Refit summary: not_attempted=5 succeeded=70 failed=10 fallback_ckf=8 no_output=2 total=85 selected=95\n"
                "CKF2 ERROR refit counter closure mismatch: total=85 != selected=95\n"
                "ApplicationMgr INFO Application Manager Terminated successfully\n"
            )
            p_bad = cfg.parse_reco_log(bad_b0_log)
            self.assertFalse(p_bad["refit_closure_ok"])
            self.assertEqual(p_bad["n_refit_mismatch_errors"], 1)

            # Even WITHOUT the ERROR line, s4=85 != selected=95 MUST still return refit_closure_ok=False!
            bad_b0_noerr = td_p / "b0_prereq_bad_noerr.log"
            bad_b0_noerr.write_text(
                "CKF2 INFO 95 selected and re-fitted tracks.\n"
                "CKF2 INFO Refit summary: not_attempted=5 succeeded=70 failed=10 fallback_ckf=8 no_output=2 total=85 selected=95\n"
                "ApplicationMgr INFO Application Manager Terminated successfully\n"
            )
            self.assertFalse(cfg.parse_reco_log(bad_b0_noerr)["refit_closure_ok"])

            # End-to-end strict-gates CLI check for empty log + refit mismatch + missing refit counters on B4
            run_dir = td_p / "run_empty_and_bad"
            cfg.atomic_write_json(
                run_dir / "manifest.json",
                {"run_id": "run_empty_and_bad", "arms": ["B0_prereq", "B4"], "n_shards_per_arm": 1},
            )
            self._write_minimal_mc_shard(
                run_dir / "shards" / "B0_prereq" / "s0",
                arm="B0_prereq",
                shard_tag="s0",
                refit_closure_ok=p_bad["refit_closure_ok"],
            )
            # Inject empty log onto B4 shard AND missing refit counters
            self._write_minimal_mc_shard(
                run_dir / "shards" / "B4" / "s0",
                arm="B4",
                shard_tag="s0",
                refit_closure_ok=None,
            )
            b4_sj = run_dir / "shards" / "B4" / "s0" / "summary.json"
            b4_d = json.loads(b4_sj.read_text())
            b4_d["log_stats"] = p_empty
            cfg.atomic_write_json(b4_sj, b4_d)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir",
                    str(run_dir),
                    "--out-dir",
                    str(td_p / "out"),
                    "--no-plots",
                    "--strict-gates",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("refit_closure_fail:B0_prereq(1)", proc.stderr)
            self.assertIn("empty_logs:B4(1)", proc.stderr)
            self.assertIn("terminal_not_ok:B4(1)", proc.stderr)

            # Check missing refit counters on refit_counters_supported=True (B4) vs False (B0)
            s_miss_b4 = {
                "arms": {
                    "B4": {
                        "n_shards_ok": 1,
                        "n_failed_or_incomplete_shards": 0,
                        "n_missing_log_summary": 0,
                        "n_missing_logs": 0,
                        "n_empty_logs": 0,
                        "n_terminal_failures": 0,
                        "n_refit_closure_failures": 0,
                        "n_refit_closure_missing": 1,
                    }
                },
                "pairwise_comparisons": {},
            }
            self.assertIn("missing_refit_counters:B4(1)", agg.evaluate_strict_gates(s_miss_b4))

            s_miss_b0 = {
                "arms": {
                    "B0": {
                        "n_shards_ok": 1,
                        "n_failed_or_incomplete_shards": 0,
                        "n_missing_log_summary": 0,
                        "n_missing_logs": 0,
                        "n_empty_logs": 0,
                        "n_terminal_failures": 0,
                        "n_refit_closure_failures": 0,
                        "n_refit_closure_missing": 1,
                    }
                },
                "pairwise_comparisons": {},
            }
            self.assertEqual(agg.evaluate_strict_gates(s_miss_b0), [])

    # ------------------------------------------------------------------
    # 15. R2 Counterexample 5: PreshowerRear substring MUST NOT match
    #     as covariance (`n_real_cov_branches == 0`, `cov_status == "not_in_ntuple"`)
    #     + separate mc_poca vs real_data_extrap_only roundtrip classification!
    # ------------------------------------------------------------------
    def test_r2_preshowerrear_not_matched_as_cov_and_roundtrip_categories(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test_mr523_r2cov_") as td:
            root_path = Path(td) / "pixelps.root"
            with uproot.recreate(root_path) as rf:
                rf["nt"] = {
                    "run": np.array([20012, 20012], dtype=np.int32),
                    "eventID": np.array([1, 2], dtype=np.int32),
                    "eventTime": np.array([1700000001, 1700000002], dtype=np.int64),
                    "eventTimeNSOffset": np.array([100, 200], dtype=np.int64),
                    "BCID": np.array([10, 20], dtype=np.int32),
                    "longTracks": np.array([1, 1], dtype=np.int32),
                    "Track_p0": ak.Array([[50000.0], [60000.0]]),
                    "Track_x0": ak.Array([[1.0], [2.0]]),
                    "Track_y0": ak.Array([[1.0], [2.0]]),
                    "Track_z0": ak.Array([[10.0], [10.0]]),
                    "Track_px0": ak.Array([[10.0], [10.0]]),
                    "Track_py0": ak.Array([[5.0], [5.0]]),
                    "Track_pz0": ak.Array([[50000.0], [60000.0]]),
                    "Track_charge": ak.Array([[1.0], [-1.0]]),
                    "Track_Chi2": ak.Array([[10.0], [12.0]]),
                    "Track_nDoF": ak.Array([[13.0], [13.0]]),
                    "Track_r_atMaxRadius": ak.Array([[25.0], [30.0]]),
                    "Track_X_atPreshowerRear": ak.Array([[11.0], [12.0]]),
                    "Track_Y_atPreshowerRear": ak.Array([[-3.0], [-4.0]]),
                    "Track_ThetaX_atPreshowerRear": ak.Array([[0.001], [0.002]]),
                    "Track_ThetaY_atPreshowerRear": ak.Array([[-0.001], [-0.002]]),
                }
            arr, diag = ext._extract_mc_tree(root_path, skip_offset=0, nevents_requested=2, mode="real_data")
            self.assertEqual(diag["cov_branches"], [])
            self.assertEqual(diag["n_real_cov_branches"], 0)
            self.assertEqual(diag["cov_status"], "not_in_ntuple")
            self.assertFalse(any(k.startswith("trk_cov_") for k in arr))

            rt_rd = ext.verify_roundtrip(arr, arr, mode="real_data", expect_poca=False)
            self.assertTrue(rt_rd["roundtrip_pass"], f"Unexpected failures: {rt_rd['failure_reasons']}")
            self.assertEqual(rt_rd["n_real_cov_branches"], 0)
            self.assertEqual(rt_rd["n_compared_cov"], 0)
            self.assertEqual(rt_rd["cov_status"], "not_in_ntuple")
            self.assertEqual(rt_rd["roundtrip_category"], "real_data_extrap_only")
            self.assertFalse(rt_rd["poca_applicable"])

            a_mc, b_mc = self._make_synthetic_roundtrip_arrays(valid_poca=True, valid_extrap=True)
            rt_mc = ext.verify_roundtrip(a_mc, b_mc, mode="mc_3st", expect_poca=True)
            self.assertTrue(rt_mc["roundtrip_pass"])
            self.assertEqual(rt_mc["roundtrip_category"], "mc_poca")
            self.assertTrue(rt_mc["poca_applicable"])
            self.assertEqual(rt_mc["cov_status"], "not_in_ntuple")

            rt_sum = agg._summarize_roundtrips([
                {"shard_tag": "p3_3st_110038_f00_s0", "mode": "mc_3st", "roundtrip": rt_mc},
                {"shard_tag": "p5_data_020012_fasernu05", "mode": "real_data", "roundtrip": rt_rd},
            ])
            self.assertEqual(rt_sum["n_mc_poca"], 1)
            self.assertEqual(rt_sum["n_real_data_extrap_only"], 1)
            self.assertEqual(rt_sum["n_real_cov_branches"], 0)
            self.assertEqual(rt_sum["cov_status"], "not_in_ntuple")

    # ------------------------------------------------------------------
    # 16. R8 Counterexample 6: prepare_phase_f.py fails closed on missing
    #     build_manifest.json (sha_match=None) & mismatched SHA, AND
    #     --only-missing rejects stale shards on changed git_sha / switches!
    #     + v3_mrd individual MR D switch enforcement!
    # ------------------------------------------------------------------
    def test_r8_prepare_phase_f_fail_closed_provenance_and_mrd_switches(self) -> None:
        import json
        import types
        from unittest import mock
        import prepare_phase_f as prep
        import run_phase_f_reco as wrap

        with tempfile.TemporaryDirectory(prefix="test_mr523_r8_") as td:
            td_p = Path(td)
            install_dir = td_p / "fake_install"
            install_dir.mkdir(parents=True)
            setup_sh = install_dir / "setup.sh"
            setup_sh.write_text("# fake setup\n")
            manifest_p = install_dir / "build_manifest.json"
            exp_sha_b4 = cfg.ARM_SPECS["B4"]["expected_git_sha"]

            with (
                mock.patch.object(prep, "VAL_RUNS_ROOT", td_p / "runs"),
                mock.patch.object(prep, "AFS_SUBMIT_ROOT", td_p / "condor"),
            ):
                # (a) Missing build_manifest.json (sha_match=None) -> MUST FAIL CLOSED!
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "r8_a", "--arms", "B4", "--groups", "P1", "--arm-setup", f"B4={setup_sh}", "--dry-run"],
                ):
                    self.assertNotEqual(prep.main(), 0)

                # (b) Mismatched SHA (sha_match=False) -> MUST FAIL CLOSED!
                manifest_p.write_text(json.dumps({"git_sha": "deadbeef" * 5, "status": "ok", "verify_rc": 0, "ctest_rc": 0}))
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "r8_b", "--arms", "B4", "--groups", "P1", "--arm-setup", f"B4={setup_sh}", "--dry-run"],
                ):
                    self.assertNotEqual(prep.main(), 0)

                # (b2) Failed build_manifest (ctest_rc=8, status="failed") -> MUST FAIL CLOSED!
                manifest_p.write_text(json.dumps({"git_sha": exp_sha_b4, "status": "failed", "verify_rc": 0, "ctest_rc": 8}))
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "r8_b2", "--arms", "B4", "--groups", "P1", "--arm-setup", f"B4={setup_sh}", "--dry-run"],
                ):
                    self.assertNotEqual(prep.main(), 0)

                # (c) Matching SHA + status=ok -> PASSES!
                manifest_p.write_text(json.dumps({"git_sha": exp_sha_b4, "status": "ok", "verify_rc": 0, "ctest_rc": 0}))
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "r8_c", "--arms", "B4", "--groups", "P1", "--arm-setup", f"B4={setup_sh}", "--dry-run"],
                ):
                    self.assertEqual(prep.main(), 0)

                # (d) --only-missing MUST NOT reuse stale shard with changed git_sha OR changed ablation_switches!
                p1_shard = [s for s in cfg.build_pilot_shards() if s["group"] == "P1"][0]
                s_dir = td_p / "runs" / "r8_c" / "shards" / "B4" / p1_shard["shard_tag"]
                s_dir.mkdir(parents=True, exist_ok=True)
                (s_dir / "shard.npz").write_bytes(b"NPZ")
                (s_dir / "log_summary.json").write_text(json.dumps({"any_log_missing": False, "any_log_empty": False}))

                # Stale git_sha -> NOT skipped
                stale_summary = {
                    "status": "ok",
                    "git_sha": "11111111" * 5,
                    "arm": "B4",
                    "shard_tag": p1_shard["shard_tag"],
                    "input_file": p1_shard["input_file"],
                    "skip": p1_shard["skip"],
                    "nevents_requested": p1_shard["nevents"],
                    "mode": p1_shard["mode"],
                    "rotated": False,
                    "mrd_enabled": False,
                    "mrd_switches": {},
                    "ablation_switches": {},
                }
                (s_dir / "summary.json").write_text(json.dumps(stale_summary))
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "r8_c", "--arms", "B4", "--groups", "P1", "--arm-setup", f"B4={setup_sh}", "--only-missing", "--dry-run"],
                ):
                    self.assertEqual(prep.main(), 0)
                m_stale_sha = json.loads((td_p / "runs" / "r8_c" / "manifest.json").read_text())
                self.assertEqual(m_stale_sha["skipped_ok"], 0)
                self.assertEqual(m_stale_sha["stale_requeued"], 1)

                # Changed ablation_switches -> NOT skipped
                stale_abl = dict(stale_summary, git_sha=exp_sha_b4, ablation_switches={"F2_FullMatrixInflation": True})
                (s_dir / "summary.json").write_text(json.dumps(stale_abl))
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "r8_c", "--arms", "B4", "--groups", "P1", "--arm-setup", f"B4={setup_sh}", "--only-missing", "--dry-run"],
                ):
                    self.assertEqual(prep.main(), 0)
                m_stale_abl = json.loads((td_p / "runs" / "r8_c" / "manifest.json").read_text())
                self.assertEqual(m_stale_abl["skipped_ok"], 0)
                self.assertEqual(m_stale_abl["stale_requeued"], 1)

                # Exact matching full provenance -> skipped!
                exact_ok = dict(stale_summary, git_sha=exp_sha_b4)
                (s_dir / "summary.json").write_text(json.dumps(exact_ok))
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "r8_c", "--arms", "B4", "--groups", "P1", "--arm-setup", f"B4={setup_sh}", "--only-missing", "--dry-run"],
                ):
                    self.assertEqual(prep.main(), 0)
                m_exact = json.loads((td_p / "runs" / "r8_c" / "manifest.json").read_text())
                self.assertEqual(m_exact["skipped_ok"], 1)

                # (e) Verify v3_mrd (4x12=48) & v3_b1ift (1x7=7) suite presets
                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "r8_mrd", "--suite", "v3_mrd", "--dry-run", "--allow-unverified-baseline"],
                ):
                    self.assertEqual(prep.main(), 0)
                m_mrd = json.loads((td_p / "runs" / "r8_mrd" / "manifest.json").read_text())
                self.assertEqual(m_mrd["n_total_tasks"], 48)
                self.assertEqual(m_mrd["arms"], ["B8_def", "B8_tan", "B8_tancov", "B8_smooth"])

                with mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "r8_b1ift", "--suite", "v3_b1ift", "--dry-run", "--allow-unverified-baseline"],
                ):
                    self.assertEqual(prep.main(), 0)
                m_b1ift = json.loads((td_p / "runs" / "r8_b1ift" / "manifest.json").read_text())
                self.assertEqual(m_b1ift["n_total_tasks"], 7)
                self.assertEqual(m_b1ift["arms"], ["B1_ift"])

        # Verify individual MR D switches respect CKF2Config.py:62!
        with self.assertRaises(RuntimeError):
            wrap.normalize_mrd_switches(
                mrd_switches={"useLocalTangent": False, "anisotropicRotatedCovPhi": True}
            )
        tan_kw = wrap.prepare_ckf2_kwargs({}, mrd_switches=cfg.ARM_SPECS["B8_tan"]["mrd_switches"])
        self.assertTrue(tan_kw["useLocalTangent"])
        self.assertFalse(tan_kw["anisotropicRotatedCovPhi"])
        self.assertFalse(tan_kw["IsolateCandidateSmoothing"])

        fake_alg = types.SimpleNamespace(
            name="CKF2",
            IsolateCandidateSmoothing=False,
            TrackSeed=types.SimpleNamespace(UseLocalTangent=True, covPhi=8.41e-6),
        )
        applied_tan = wrap.apply_and_verify_ckf2_switches(
            fake_alg,
            mrd_switches=cfg.ARM_SPECS["B8_tan"]["mrd_switches"],
            rotated=True,
        )
        self.assertEqual(applied_tan, {"UseLocalTangent", "anisotropicRotatedCovPhi", "IsolateCandidateSmoothing"})

    # ------------------------------------------------------------------
    # 17. R7 Counterexample 7: Real-data 5-tuple event key collision
    #     protection ((run, eventID) identical, different BCID/eventTime)!
    # ------------------------------------------------------------------
    def test_r7_real_data_5tuple_event_key_collision_protection(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test_mr523_5tuple_") as td:
            td_p = Path(td)
            root_a = td_p / "rd_a.root"
            root_b = td_p / "rd_b.root"
            root_drift = td_p / "rd_drift.root"

            # Two distinct real-data events with SAME (run=15849, eventID=42) but different (eventTime, BCID)!
            base_cols = {
                "run": np.array([15849, 15849], dtype=np.int32),
                "eventID": np.array([42, 42], dtype=np.int32),
                "eventTime": np.array([1720000100, 1720000200], dtype=np.int64),
                "eventTimeNSOffset": np.array([111, 222], dtype=np.int64),
                "BCID": np.array([101, 505], dtype=np.int32),
                "longTracks": np.array([1, 1], dtype=np.int32),
                "Track_p0": ak.Array([[50000.0], [75000.0]]),
                "Track_x0": ak.Array([[1.0], [2.0]]),
                "Track_y0": ak.Array([[1.0], [2.0]]),
                "Track_z0": ak.Array([[10.0], [10.0]]),
                "Track_px0": ak.Array([[10.0], [15.0]]),
                "Track_py0": ak.Array([[5.0], [7.0]]),
                "Track_pz0": ak.Array([[50000.0], [75000.0]]),
                "Track_charge": ak.Array([[1.0], [-1.0]]),
                "Track_Chi2": ak.Array([[10.0], [11.0]]),
                "Track_nDoF": ak.Array([[13.0], [13.0]]),
                "Track_r_atMaxRadius": ak.Array([[25.0], [30.0]]),
                "Track_X_atVetoNu": ak.Array([[10.0], [20.0]]),
                "Track_Y_atVetoNu": ak.Array([[-5.0], [-6.0]]),
            }
            # Reordered copy (row 1 first, row 0 second) -> must align cleanly via 5-tuple!
            rev_cols = {
                k: (v[::-1] if isinstance(v, np.ndarray) else v[::-1])
                for k, v in base_cols.items()
            }
            drift_cols = dict(rev_cols)
            drift_cols["Track_p0"] = ak.Array([[75000.0], [55000.0]])  # 10% drift on BCID=101 event!

            for path, cols in ((root_a, base_cols), (root_b, rev_cols), (root_drift, drift_cols)):
                with uproot.recreate(path) as rf:
                    rf["nt"] = cols

            arr_a, diag_a = ext._extract_mc_tree(root_a, skip_offset=0, nevents_requested=2, mode="real_data")
            arr_b, diag_b = ext._extract_mc_tree(root_b, skip_offset=0, nevents_requested=2, mode="real_data")
            arr_d, _ = ext._extract_mc_tree(root_drift, skip_offset=0, nevents_requested=2, mode="real_data")

            self.assertEqual(diag_a["n_duplicate_event_ids"], 0)
            self.assertEqual(
                diag_a["event_key_fields"],
                ["run", "eventID", "eventTime", "eventTimeNSOffset", "BCID"],
            )

            # Roundtrip on reordered colliding (run, eventID) MUST PASS using 5-tuple!
            rt_ok = ext.verify_roundtrip(arr_a, arr_b, mode="real_data", expect_poca=False)
            self.assertTrue(rt_ok["roundtrip_pass"], f"5-tuple roundtrip failed: {rt_ok['failure_reasons']}")
            self.assertEqual(
                rt_ok["event_key_fields"],
                ["run", "eventID", "eventTime", "eventTimeNSOffset", "BCID"],
            )

            # compare_real_data_arms MUST align reordered colliding (run, eventID) cleanly AND detect drift!
            npz_a = td_p / "a.npz"
            npz_b = td_p / "b.npz"
            npz_d = td_p / "d.npz"
            np.savez_compressed(npz_a, **{f"fwd_{k}": v for k, v in arr_a.items()})
            np.savez_compressed(npz_b, **{f"fwd_{k}": v for k, v in arr_b.items()})
            np.savez_compressed(npz_d, **{f"fwd_{k}": v for k, v in arr_d.items()})

            rec_a = [{"meta": {"shard_tag": "p5_data_015849_4st"}, "npz_path": npz_a}]
            rec_b = [{"meta": {"shard_tag": "p5_data_015849_4st"}, "npz_path": npz_b}]
            rec_d = [{"meta": {"shard_tag": "p5_data_015849_4st"}, "npz_path": npz_d}]

            cmp_ok = agg.compare_real_data_arms(rec_b, rec_a)
            self.assertTrue(cmp_ok["event_alignment_ok"])
            self.assertTrue(cmp_ok["track_alignment_ok"])
            self.assertTrue(cmp_ok["zero_drift_pass"])
            self.assertEqual(
                cmp_ok["event_key_fields"],
                ["run", "eventID", "eventTime", "eventTimeNSOffset", "BCID"],
            )

            cmp_drift = agg.compare_real_data_arms(rec_d, rec_a)
            self.assertTrue(cmp_drift["event_alignment_ok"])
            self.assertFalse(cmp_drift["zero_drift_pass"])
            self.assertAlmostEqual(cmp_drift["max_abs_rel_dp"], 0.1, places=6)

    # ------------------------------------------------------------------
    # 18. MUST-FIX 1: Shard identity, extra stale shards, missing/blank specs
    # ------------------------------------------------------------------
    def test_must_fix_1_shard_identity_extra_shards_and_blank_specs(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test_mr523_mf1_") as td:
            td_p = Path(td)

            # (a) Arm identity mismatch in shards/B5/s0/summary.json ("arm": "B0") -> MUST FAIL CLI!
            run_id_mis = td_p / "run_arm_mis"
            cfg.atomic_write_json(
                run_id_mis / "manifest.json",
                {
                    "run_id": "run_arm_mis",
                    "suite": "v3_core",
                    "arms": ["B5"],
                    "n_shards_per_arm": 1,
                    "shards": [{
                        "shard_tag": "s0",
                        "group": "P1",
                        "mode": "mc_3st",
                        "dataset_id": "100047",
                        "input_file": "/eos/fake/100047.root",
                        "skip": 0,
                        "nevents": 2,
                        "run_bwd": False,
                        "run_merge": False,
                        "run_roundtrip": False,
                    }],
                },
            )
            self._write_minimal_mc_shard(run_id_mis / "shards" / "B5" / "s0", arm="B0", shard_tag="s0")
            p_arm_mis = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir", str(run_id_mis),
                    "--out-dir", str(td_p / "out_arm_mis"),
                    "--no-plots", "--strict-gates",
                ],
                cwd=str(REPO_ROOT), capture_output=True, text=True,
            )
            self.assertNotEqual(p_arm_mis.returncode, 0, "Mismatched meta['arm'] must fail --strict-gates")
            self.assertIn("arm_mismatch", p_arm_mis.stderr)

            # (b) shard_tag mismatch in shards/B5/s0/summary.json ("shard_tag": "wrong_tag") -> MUST FAIL CLI!
            run_tag_mis = td_p / "run_tag_mis"
            cfg.atomic_write_json(
                run_tag_mis / "manifest.json",
                {
                    "run_id": "run_tag_mis",
                    "suite": "v3_core",
                    "arms": ["B5"],
                    "n_shards_per_arm": 1,
                    "shards": [{
                        "shard_tag": "s0",
                        "group": "P1",
                        "mode": "mc_3st",
                        "dataset_id": "100047",
                        "input_file": "/eos/fake/100047.root",
                        "skip": 0,
                        "nevents": 2,
                        "run_bwd": False,
                        "run_merge": False,
                        "run_roundtrip": False,
                    }],
                },
            )
            self._write_minimal_mc_shard(run_tag_mis / "shards" / "B5" / "s0", arm="B5", shard_tag="wrong_tag")
            p_tag_mis = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir", str(run_tag_mis),
                    "--out-dir", str(td_p / "out_tag_mis"),
                    "--no-plots", "--strict-gates",
                ],
                cwd=str(REPO_ROOT), capture_output=True, text=True,
            )
            self.assertNotEqual(p_tag_mis.returncode, 0, "Mismatched meta['shard_tag'] must fail --strict-gates")
            self.assertIn("shard_tag_mismatch", p_tag_mis.stderr)

            # (c) Extra stale shard alongside s0 -> MUST FAIL CLI!
            run_extra = td_p / "run_extra"
            cfg.atomic_write_json(
                run_extra / "manifest.json",
                {
                    "run_id": "run_extra",
                    "suite": "v3_core",
                    "arms": ["B5"],
                    "n_shards_per_arm": 1,
                    "shards": [{
                        "shard_tag": "s0",
                        "group": "P1",
                        "mode": "mc_3st",
                        "dataset_id": "100047",
                        "input_file": "/eos/fake/100047.root",
                        "skip": 0,
                        "nevents": 2,
                        "run_bwd": False,
                        "run_merge": False,
                        "run_roundtrip": False,
                    }],
                },
            )
            for tag in ("s0", "extra_stale"):
                self._write_minimal_mc_shard(run_extra / "shards" / "B5" / tag, arm="B5", shard_tag=tag)
                sj = run_extra / "shards" / "B5" / tag / "summary.json"
                d = json.loads(sj.read_text())
                d["skip"] = 0
                d["nevents_requested"] = 2
                cfg.atomic_write_json(sj, d)
            p_extra = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir", str(run_extra),
                    "--out-dir", str(td_p / "out_extra"),
                    "--no-plots", "--strict-gates",
                ],
                cwd=str(REPO_ROOT), capture_output=True, text=True,
            )
            self.assertNotEqual(p_extra.returncode, 0, "Extra unexpected shard must fail --strict-gates")
            self.assertIn("extra_unexpected_shard:B5:extra_stale", p_extra.stderr)
            self.assertIn("extra_shards:B5(2/1)", p_extra.stderr)

            # (d) Blank input_file / skip=None / nevents_requested=None must FAIL on v3_core/v2_part2,
            #     and missing loaded_shard_tags / shard_specs_observed must NOT be silently skipped!
            exp_shard = {
                "shard_tag": "s0",
                "group": "P1",
                "mode": "mc_3st",
                "dataset_id": "100047",
                "input_file": "/eos/fake/100047.root",
                "skip": 0,
                "nevents": 2,
                "run_bwd": False,
                "run_merge": False,
                "run_roundtrip": False,
            }
            base_arm = {
                "n_shards_ok": 1,
                "loaded_shard_tags": ["s0"],
                "shard_specs_observed": {
                    "s0": {
                        "arm": "B5",
                        "shard_tag": "s0",
                        "input_file": "",
                        "skip": None,
                        "nevents_requested": None,
                        "mode": "mc_3st",
                        "group": "P1",
                        "has_fwd": True,
                        "has_bwd": False,
                        "has_merge": False,
                    }
                },
                "n_failed_or_incomplete_shards": 0,
                "n_missing_log_summary": 0,
                "n_missing_logs": 0,
                "n_empty_logs": 0,
                "n_terminal_failures": 0,
                "n_refit_closure_failures": 0,
                "n_refit_closure_missing": 0,
                "total_branch_length_mismatches": 0,
                "mc_3st_muons": {"n_events": 2, "fid_eff_pct": 100.0, "qmis_pct": 0.0, "qmis_n": 2, "n_duplicate_shard_events": 0},
                "roundtrip_checks": [],
            }
            v_blank = agg.evaluate_strict_gates(
                {
                    "suite": "v3_core",
                    "expected_arms": ["B5"],
                    "expected_shards_per_arm": 1,
                    "expected_shards": [exp_shard],
                    "arms": {"B5": base_arm},
                    "pairwise_comparisons": {},
                }
            )
            self.assertIn("shard_spec_missing:B5:s0:input_file", v_blank)
            self.assertIn("shard_spec_missing:B5:s0:skip", v_blank)
            self.assertIn("shard_spec_missing:B5:s0:nevents", v_blank)

            # Legacy v1_pilot allows blank input_file/skip/nevents
            v_v1 = agg.evaluate_strict_gates(
                {
                    "suite": "v1_pilot",
                    "expected_arms": ["B5"],
                    "expected_shards_per_arm": 1,
                    "expected_shards": [exp_shard],
                    "arms": {"B5": base_arm},
                    "pairwise_comparisons": {},
                }
            )
            self.assertEqual(v_v1, [])

            # Absent loaded_shard_tags & shard_specs_observed must fail closed!
            arm_no_meta = dict(base_arm)
            arm_no_meta.pop("loaded_shard_tags")
            arm_no_meta.pop("shard_specs_observed")
            v_absent = agg.evaluate_strict_gates(
                {
                    "suite": "v3_core",
                    "expected_arms": ["B5"],
                    "expected_shards_per_arm": 1,
                    "expected_shards": [exp_shard],
                    "arms": {"B5": arm_no_meta},
                    "pairwise_comparisons": {},
                }
            )
            self.assertIn("missing_loaded_shard_tags:B5", v_absent)
            self.assertIn("missing_shard_specs_observed:B5", v_absent)

    # ------------------------------------------------------------------
    # 19. MUST-FIX 2: Per-shard missing bwd_/merge_ & deleted pairwise subgroups
    # ------------------------------------------------------------------
    def test_must_fix_2_per_shard_missing_bwd_merge_and_pairwise_subgroups(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test_mr523_mf2_") as td:
            td_p = Path(td)
            run_dir = td_p / "run_partial_dir"
            shards_spec = [
                {
                    "shard_tag": "p1_4st_100047_s0",
                    "group": "P1",
                    "mode": "mc_4st",
                    "dataset_id": "100047",
                    "input_file": "/eos/fake/100047.root",
                    "skip": 0,
                    "nevents": 2,
                    "run_bwd": True,
                    "run_merge": True,
                    "run_roundtrip": False,
                },
                {
                    "shard_tag": "p1_4st_100047_s1",
                    "group": "P1",
                    "mode": "mc_4st",
                    "dataset_id": "100047",
                    "input_file": "/eos/fake/100047.root",
                    "skip": 2,
                    "nevents": 2,
                    "run_bwd": True,
                    "run_merge": True,
                    "run_roundtrip": False,
                },
            ]
            cfg.atomic_write_json(
                run_dir / "manifest.json",
                {
                    "run_id": "run_partial_dir",
                    "suite": "v3_core",
                    "arms": ["B5"],
                    "n_shards_per_arm": 2,
                    "shards": shards_spec,
                },
            )
            # s0 has fwd_, bwd_, AND merge_; s1 has ONLY fwd_ (bwd_ & merge_ deleted!)
            for idx, sp in enumerate(shards_spec):
                sd = run_dir / "shards" / "B5" / sp["shard_tag"]
                self._write_minimal_mc_shard(sd, arm="B5", shard_tag=sp["shard_tag"], group="P1", mode="mc_4st")
                sj = sd / "summary.json"
                d = json.loads(sj.read_text())
                d["skip"] = sp["skip"]
                d["nevents_requested"] = sp["nevents"]
                cfg.atomic_write_json(sj, d)
                if idx == 0:
                    with np.load(sd / "shard.npz") as z:
                        raw = {k: z[k] for k in z.files}
                    extra = dict(raw)
                    for k, v in raw.items():
                        if k.startswith("fwd_"):
                            extra["bwd_" + k[4:]] = v
                            extra["merge_" + k[4:]] = v
                    np.savez_compressed(sd / "shard.npz", **extra)

            proc = subprocess.run(
                [
                    sys.executable,
                    str(ANALYSIS_DIR / "aggregate_and_plot.py"),
                    "--run-dir", str(run_dir),
                    "--out-dir", str(td_p / "out"),
                    "--no-plots", "--strict-gates",
                ],
                cwd=str(REPO_ROOT), capture_output=True, text=True,
            )
            self.assertNotEqual(proc.returncode, 0, "Per-shard missing bwd_/merge_ must fail --strict-gates")
            self.assertIn("missing_shard_direction:B5:p1_4st_100047_s1:bwd", proc.stderr)
            self.assertIn("missing_shard_direction:B5:p1_4st_100047_s1:merge", proc.stderr)

        # Deleted pairwise sub-groups inside pw["B4_vs_B0_prereq"] while keeping mc_3st_muons -> MUST FAIL!
        pilot_shards = cfg.build_pilot_shards()
        arms_two: dict[str, object] = {}
        for arm in ("B0_prereq", "B4"):
            rt_checks = []
            if cfg.is_rotatable_roundtrip_arm(arm):
                for s in pilot_shards:
                    if s.get("run_roundtrip"):
                        is_poca = bool(s.get("expect_poca_roundtrip"))
                        rt_checks.append({
                            "shard_tag": s["shard_tag"],
                            "group": s["group"],
                            "mode": s["mode"],
                            "roundtrip": {"roundtrip_pass": True, "n_valid_poca_common": 5 if is_poca else 0},
                        })
            arms_two[arm] = {
                "n_shards_ok": len(pilot_shards),
                "loaded_shard_tags": sorted(s["shard_tag"] for s in pilot_shards),
                "shard_specs_observed": {
                    s["shard_tag"]: {
                        "arm": arm,
                        "shard_tag": s["shard_tag"],
                        "input_file": s["input_file"],
                        "skip": s["skip"],
                        "nevents_requested": s["nevents"],
                        "mode": s["mode"],
                        "group": s["group"],
                        "has_fwd": s["mode"] != "overlay",
                        "has_bwd": bool(s.get("run_bwd", False)),
                        "has_merge": bool(s.get("run_merge", False)),
                    }
                    for s in pilot_shards
                },
                "n_failed_or_incomplete_shards": 0,
                "n_missing_log_summary": 0,
                "n_missing_logs": 0,
                "n_empty_logs": 0,
                "n_terminal_failures": 0,
                "n_refit_closure_failures": 0,
                "n_refit_closure_missing": 0,
                "total_branch_length_mismatches": 0,
                "mc_3st_muons": {"n_events": 5000, "fid_eff_pct": 95.0, "qmis_pct": 0.5, "qmis_n": 4000, "n_duplicate_shard_events": 0},
                "mc_3st_muons_bwd": {"n_events": 5000},
                "mc_4st_muons": {"n_events": 2000, "fid_eff_pct": 92.0, "qmis_pct": 0.3, "qmis_n": 1800, "n_duplicate_shard_events": 0},
                "mc_4st_muons_bwd": {"n_events": 2000},
                "mc_4st_muons_merge": {"n_events": 2000},
                "mc_3st_dark_photon": {"n_events": 8000, "fid_eff_pct": 76.0, "qmis_pct": 1.0, "qmis_n": 6000, "n_duplicate_shard_events": 0},
                "mc_3st_dark_photon_bwd": {"n_events": 8000},
                "mc_3st_hadronic_p5": {"n_events": 400, "fid_eff_pct": 80.0, "qmis_pct": 1.0, "qmis_n": 300, "n_duplicate_shard_events": 0},
                "mc_3st_hadronic_p5_bwd": {"n_events": 400},
                "overlay": {"n_events": 110875},
                "real_data": [
                    {"shard_tag": "p5_data_015849_4st", "n_events": 500, "n_tracks_fwd": 82, "n_tracks_merge": 77},
                    {"shard_tag": "p5_data_020012_fasernu05", "n_events": 500, "n_tracks_fwd": 90, "n_tracks_merge": None},
                    {"shard_tag": "p5_data_022404_fasernu05", "n_events": 500, "n_tracks_fwd": 85, "n_tracks_merge": None},
                ],
                "roundtrip_checks": rt_checks,
            }
        # Only keep mc_3st_muons -> deleting dark_photon, overlay, real_data_fasernu04_fwd, etc. MUST FAIL!
        v_pw_sub = agg.evaluate_strict_gates({
            "suite": "v3_core",
            "expected_arms": ["B0_prereq", "B4"],
            "expected_shards_per_arm": len(pilot_shards),
            "arms": arms_two,
            "pairwise_comparisons": {
                "B4_vs_B0_prereq": {
                    "description": "Zero-Drift Gate",
                    "mc_3st_muons": {"zero_drift_pass": True},
                }
            },
        })
        for expected_miss in (
            "missing_pairwise_subgroup:B4_vs_B0_prereq:mc_3st_dark_photon",
            "missing_pairwise_subgroup:B4_vs_B0_prereq:mc_4st_muons_merge",
            "missing_pairwise_subgroup:B4_vs_B0_prereq:overlay",
            "missing_pairwise_subgroup:B4_vs_B0_prereq:real_data_fasernu04_fwd",
            "missing_pairwise_subgroup:B4_vs_B0_prereq:real_data_fasernu04",
            "missing_pairwise_subgroup:B4_vs_B0_prereq:real_data_fasernu05",
        ):
            self.assertIn(expected_miss, v_pw_sub)

    # ------------------------------------------------------------------
    # 20. MUST-FIX 3: branch_sync_supported flag for R1 vs legacy B0/B1
    # ------------------------------------------------------------------
    def test_must_fix_3_branch_sync_supported_flag_for_r1(self) -> None:
        for legacy_arm in ("B0", "B1", "B2", "B3", "A1", *cfg.PHASE_F_V2_PART1_ARMS):
            self.assertFalse(
                cfg.ARM_SPECS[legacy_arm]["branch_sync_supported"],
                f"Expected branch_sync_supported=False for legacy/part1 arm {legacy_arm}",
            )
        for r1_arm in ("B0_prereq", "B4", "B5", "B6", "B7", "B8", "B8_def", "B8_tan", "B8_tancov", "B8_smooth", "B1_ift"):
            self.assertTrue(
                cfg.ARM_SPECS[r1_arm]["branch_sync_supported"],
                f"Expected branch_sync_supported=True for R1 arm {r1_arm}",
            )

        # Legacy B0 (5169) & B1 (5574) do NOT falsely block --check-branch-mismatches,
        # while R1-fixed B4/B0_prereq MUST fail on any mismatch > 0!
        def _arm_stub(arm: str, n_mis: int) -> dict[str, object]:
            return {
                "n_shards_ok": 1,
                "n_failed_or_incomplete_shards": 0,
                "n_missing_log_summary": 0,
                "n_missing_logs": 0,
                "n_empty_logs": 0,
                "n_terminal_failures": 0,
                "n_refit_closure_failures": 0,
                "n_refit_closure_missing": 0,
                "total_branch_length_mismatches": n_mis,
            }

        summary_ok = {
            "arms": {
                "B0": _arm_stub("B0", 5169),
                "B1": _arm_stub("B1", 5574),
                "B0_prereq": _arm_stub("B0_prereq", 0),
                "B4": _arm_stub("B4", 0),
            },
            "pairwise_comparisons": {
                "B0_prereq_vs_B0": {"description": "d", "mc_3st_muons": {"zero_drift_pass": True}},
                "B4_vs_B0_prereq": {"description": "d", "mc_3st_muons": {"zero_drift_pass": True}},
                "B4_vs_B0": {"description": "d", "mc_3st_muons": {"zero_drift_pass": True}},
            },
        }
        self.assertEqual(agg.evaluate_strict_gates(summary_ok, check_branch_mismatches=True), [])
        legacy_rep = agg.collect_legacy_branch_mismatches(summary_ok)
        self.assertEqual(
            {(x["arm"], x["total_branch_length_mismatches"]) for x in legacy_rep},
            {("B0", 5169), ("B1", 5574)},
        )

        # Inject 1 branch mismatch onto R1-fixed B4 -> MUST FAIL under check_branch_mismatches=True!
        summary_bad = dict(summary_ok)
        summary_bad["arms"] = dict(summary_ok["arms"], B4=_arm_stub("B4", 1))
        v_r1 = agg.evaluate_strict_gates(summary_bad, check_branch_mismatches=True)
        self.assertIn("branch_length_mismatches:B4(1)", v_r1)

    # ------------------------------------------------------------------
    # 21. MUST-FIX 4: Provenance, _sha_matches >=7 hex, any_terminal_failed,
    #     live build_manifest.json check in extract_shard/worker, and
    #     build_one_baseline.sh --write-manifest-only arg position & SHA check
    # ------------------------------------------------------------------
    def test_must_fix_4_provenance_sha_terminal_live_manifest_and_baseline_script(self) -> None:
        from unittest import mock
        import os
        import prepare_phase_f as prep

        # (a) _sha_matches requires >=7 valid hex chars on BOTH sides
        full_sha = cfg.ARM_SPECS["B4"]["expected_git_sha"]
        self.assertFalse(prep._sha_matches(full_sha[:1], full_sha))
        self.assertFalse(prep._sha_matches(full_sha[:6], full_sha))
        self.assertFalse(prep._sha_matches(full_sha, full_sha[:6]))
        self.assertFalse(prep._sha_matches("zzzzzzz", "zzzzzzzzzz"))
        self.assertFalse(prep._sha_matches("0" * 41, "0" * 41))
        self.assertTrue(prep._sha_matches(full_sha[:7], full_sha))
        self.assertTrue(prep._sha_matches(full_sha[:10].upper(), full_sha))
        self.assertTrue(prep._sha_matches(full_sha, full_sha))

        with tempfile.TemporaryDirectory(prefix="test_mr523_mf4_") as td:
            td_p = Path(td)

            # (b) prepare_phase_f.py --only-missing rejects any_terminal_failed=True
            install_dir = td_p / "b4_inst"
            install_dir.mkdir(parents=True)
            setup_sh = install_dir / "setup.sh"
            setup_sh.write_text("# fake setup\n")
            (install_dir / "build_manifest.json").write_text(
                json.dumps({"git_sha": full_sha, "status": "ok", "verify_rc": 0, "ctest_rc": 0})
            )
            p1_shard = [s for s in cfg.build_pilot_shards() if s["group"] == "P1"][0]
            s_dir = td_p / "runs" / "mf4_term" / "shards" / "B4" / p1_shard["shard_tag"]
            s_dir.mkdir(parents=True, exist_ok=True)
            (s_dir / "shard.npz").write_bytes(b"NPZ")
            (s_dir / "summary.json").write_text(json.dumps({
                "status": "ok",
                "git_sha": full_sha,
                "arm": "B4",
                "shard_tag": p1_shard["shard_tag"],
                "input_file": p1_shard["input_file"],
                "skip": p1_shard["skip"],
                "nevents_requested": p1_shard["nevents"],
                "mode": p1_shard["mode"],
                "rotated": False,
                "mrd_enabled": False,
                "mrd_switches": {},
                "ablation_switches": {},
            }))
            (s_dir / "log_summary.json").write_text(json.dumps({
                "any_log_missing": False,
                "any_log_empty": False,
                "any_terminal_failed": True,
            }))
            with (
                mock.patch.object(prep, "VAL_RUNS_ROOT", td_p / "runs"),
                mock.patch.object(prep, "AFS_SUBMIT_ROOT", td_p / "condor"),
                mock.patch.object(
                    sys,
                    "argv",
                    [
                        "prepare_phase_f.py", "--run-id", "mf4_term", "--arms", "B4",
                        "--groups", "P1", "--arm-setup", f"B4={setup_sh}", "--only-missing", "--dry-run",
                    ],
                ),
            ):
                self.assertEqual(prep.main(), 0)
            m_term = json.loads((td_p / "runs" / "mf4_term" / "manifest.json").read_text())
            self.assertEqual(m_term["skipped_ok"], 0)
            self.assertEqual(m_term["stale_requeued"], 1)

            # worker_phase_f.sh skip check also rejects any_terminal_failed
            w_src = (SCRIPTS_DIR / "worker_phase_f.sh").read_text()
            self.assertIn('ls.get("any_terminal_failed")', w_src)
            self.assertIn("Live build_manifest.json git_sha", w_src)

            # (c) extract_shard.py live build_manifest.json cross-check & recording BOTH fields
            root_path = td_p / "tiny.root"
            with uproot.recreate(root_path) as rf:
                rf["nt"] = {
                    "run": np.array([1], dtype=np.int32),
                    "eventID": np.array([1], dtype=np.int32),
                    "longTracks": np.array([1], dtype=np.int32),
                    "Track_p0": ak.Array([[50000.0]]),
                    "Track_x0": ak.Array([[1.0]]),
                    "Track_y0": ak.Array([[1.0]]),
                    "Track_z0": ak.Array([[10.0]]),
                    "Track_px0": ak.Array([[10.0]]),
                    "Track_py0": ak.Array([[5.0]]),
                    "Track_pz0": ak.Array([[50000.0]]),
                    "Track_charge": ak.Array([[1.0]]),
                    "Track_Chi2": ak.Array([[10.0]]),
                    "Track_nDoF": ak.Array([[13.0]]),
                }
            reco_log = td_p / "reco.log"
            reco_log.write_text("ApplicationMgr INFO Application Manager Terminated successfully\n")
            reco_time = td_p / "reco.time"
            reco_time.write_text("User time (seconds): 1.0\nSystem time (seconds): 0.1\n")

            # Mismatched live manifest vs --git-sha -> MUST FAIL CLOSED!
            p_ext_bad = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / "extract_shard.py"),
                    "--mode", "mc_3st", "--arm", "B4", "--dataset-id", "100047", "--shard-tag", "s0",
                    "--phys-fwd", str(root_path), "--reco-log", str(reco_log), "--reco-time", str(reco_time),
                    "--setup-sh", str(setup_sh), "--git-sha", "deadbeef" * 5,
                    "--out-npz", str(td_p / "bad.npz"), "--out-summary", str(td_p / "bad.json"),
                ],
                cwd=str(REPO_ROOT), capture_output=True, text=True,
            )
            self.assertNotEqual(p_ext_bad.returncode, 0, "extract_shard must fail on live manifest SHA mismatch")
            self.assertFalse((td_p / "bad.json").exists())

            # Matching live manifest & --git-sha -> PASSES and records BOTH expected_git_sha & installed_manifest_git_sha!
            p_ext_ok = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / "extract_shard.py"),
                    "--mode", "mc_3st", "--arm", "B4", "--dataset-id", "100047", "--shard-tag", "s0",
                    "--phys-fwd", str(root_path), "--reco-log", str(reco_log), "--reco-time", str(reco_time),
                    "--setup-sh", str(setup_sh), "--git-sha", full_sha,
                    "--out-npz", str(td_p / "ok.npz"), "--out-summary", str(td_p / "ok.json"),
                ],
                cwd=str(REPO_ROOT), capture_output=True, text=True,
            )
            self.assertEqual(p_ext_ok.returncode, 0, f"stderr={p_ext_ok.stderr}")
            s_ok = json.loads((td_p / "ok.json").read_text())
            self.assertEqual(s_ok["expected_git_sha"], full_sha)
            self.assertEqual(s_ok["installed_manifest_git_sha"], full_sha)
            self.assertEqual(s_ok["git_sha"], full_sha)

            # (d) build_one_baseline.sh --write-manifest-only in $3 (no jobs) & Commit SHA cross-check!
            fake_repo = td_p / "fake_repo"
            fake_repo.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=str(fake_repo), check=True)
            subprocess.run(["git", "config", "user.email", "test@cern.ch"], cwd=str(fake_repo), check=True)
            subprocess.run(["git", "config", "user.name", "Tester"], cwd=str(fake_repo), check=True)
            (fake_repo / "README").write_text("hi\n")
            subprocess.run(["git", "add", "README"], cwd=str(fake_repo), check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(fake_repo), check=True)
            head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(fake_repo), text=True).strip()

            bld_out = td_p / "fake_build"
            (bld_out / "install" / "lib").mkdir(parents=True)
            (bld_out / "install" / "setup.sh").write_text("# ok\n")
            (bld_out / "verify_install.log").write_text("VERIFY_OK=true\n")
            (bld_out / "ctest.log").write_text("[TIMING] ctest_s=12 rc=0\n")

            env_b = dict(os.environ, BUILD_OUT_DIR=str(bld_out))

            # Mismatched Commit SHA in build.log -> MUST FAIL CLOSED (rc=16) AND preserve logs!
            (bld_out / "build.log").write_text(f"Commit SHA : {'1' * 40}\n")
            p_b_bad = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "build_one_baseline.sh"), "test_bld", str(fake_repo), "--write-manifest-only"],
                env=env_b, capture_output=True, text=True,
            )
            self.assertNotEqual(p_b_bad.returncode, 0, "Mismatched build.log Commit SHA must fail closed")
            self.assertIn("Commit SHA", p_b_bad.stderr)
            self.assertTrue((bld_out / "verify_install.log").is_file(), "Logs must NOT be deleted when --write-manifest-only is $3!")
            self.assertTrue((bld_out / "ctest.log").is_file())

            # Matching Commit SHA in build.log with --write-manifest-only in $3 -> PASSES!
            (bld_out / "build.log").write_text(f"Commit SHA : {head_sha}\n")
            p_b_ok3 = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "build_one_baseline.sh"), "test_bld", str(fake_repo), "--write-manifest-only"],
                env=env_b, capture_output=True, text=True,
            )
            self.assertEqual(p_b_ok3.returncode, 0, f"stderr={p_b_ok3.stderr}")
            bm_written = json.loads((bld_out / "install" / "build_manifest.json").read_text())
            self.assertEqual(bm_written["git_sha"], head_sha)
            self.assertEqual(bm_written["build_log_git_sha"], head_sha)
            self.assertEqual(bm_written["status"], "ok")

            # Also passes when --write-manifest-only is in $4 (with explicit jobs)
            p_b_ok4 = subprocess.run(
                ["bash", str(SCRIPTS_DIR / "build_one_baseline.sh"), "test_bld", str(fake_repo), "16", "--write-manifest-only"],
                env=env_b, capture_output=True, text=True,
            )
            self.assertEqual(p_b_ok4.returncode, 0, f"stderr={p_b_ok4.stderr}")

    # ------------------------------------------------------------------
    # 22. Quantitative bounded R4 passive-guard gate: passes within tight
    #     bounds AND FAILS closed if median_rel_dp, |gained-lost|,
    #     poca_drifted, real-data closure, or 3-st/overlay zero-drift fails!
    # ------------------------------------------------------------------
    def test_bounded_r4_passive_guard_gate_passes_within_bounds_and_fails_on_exceedance(self) -> None:
        def _arm_stub() -> dict[str, object]:
            return {
                "n_shards_ok": 1,
                "n_failed_or_incomplete_shards": 0,
                "n_missing_log_summary": 0,
                "n_missing_logs": 0,
                "n_empty_logs": 0,
                "n_terminal_failures": 0,
                "n_refit_closure_failures": 0,
                "n_refit_closure_missing": 0,
                "total_branch_length_mismatches": 0,
            }

        def _make_summary(
            *,
            mc_med_dp: float = 9.5e-8,
            mc_p95_dp: float = 2.5e-5,
            mc_gt10: int = 4,
            mc_gained: int = 0,
            mc_lost: int = 1,
            mc_qflips: int = 0,
            mc_qchecked: int = 3108,
            mc_med_dx0: float = 0.0,
            mc_med_dy0: float = 0.0,
            mc_max_dx0: float = 0.15,
            mc_max_dy0: float = 0.005,
            mc_max_dz0: float = 0.0,
            mc_ex_checked: int = 43512,
            mc_ex_diffs: int = 0,
            mc_poca_gained: int = 0,
            mc_poca_lost: int = 0,
            mc_poca_drifted: int = 2,
            rd_only_test: int = 0,
            rd_med_dp: float = 2.7e-7,
            rd_max_dp: float = 0.0216,
            rd_max_dx0: float = 0.0211,
            rd_max_dy0: float = 0.005,
            rd_max_dz0: float = 0.0,
            rd_qflips: int = 0,
            rd_qchecked: int = 82,
            rd_ex_diffs: int = 0,
            rd_ex_checked: int = 1148,
            st3_zdp: bool = True,
        ) -> dict[str, object]:
            rd_max_dpos = max(rd_max_dx0, rd_max_dy0, rd_max_dz0)
            rd_blk = {
                "shard_tags_match": True,
                "presence_mismatch": False,
                "event_alignment_ok": True,
                "track_alignment_ok": True,
                "compared_tracks_any": True,
                "n_common_events": 69,
                "n_common_tracks": 82,
                "n_events_only_test": rd_only_test,
                "n_events_only_ref": 0,
                "n_track_count_diffs": 0,
                "median_abs_rel_dp": rd_med_dp,
                "max_abs_rel_dp": rd_max_dp,
                "max_abs_dpos_mm": rd_max_dpos,
                "max_abs_dx0_mm": rd_max_dx0,
                "max_abs_dy0_mm": rd_max_dy0,
                "max_abs_dz0_mm": rd_max_dz0,
                "n_charge_flips": rd_qflips,
                "charge_checked_count": rd_qchecked,
                "n_extrap_mask_diffs": rd_ex_diffs,
                "extrap_mask_checked": rd_ex_checked,
                "zero_drift_pass": False,
            }
            return {
                "arms": {"B0_prereq": _arm_stub(), "B4": _arm_stub()},
                "pairwise_comparisons": {
                    "B4_vs_B0_prereq": {
                        "description": "Zero-Drift Gate",
                        "mc_3st_muons": {
                            "n_common_matched": 8018,
                            "n_gained": 0,
                            "n_lost": 0,
                            "common_median_abs_rel_dp": 0.0 if st3_zdp else 1e-9,
                            "common_max_abs_rel_dp": 0.0 if st3_zdp else 1e-9,
                            "zero_drift_pass": st3_zdp,
                        },
                        "mc_4st_muons": {
                            "n_common_matched": 3108,
                            "n_gained": mc_gained,
                            "n_lost": mc_lost,
                            "n_charge_flips": mc_qflips,
                            "charge_checked_count": mc_qchecked,
                            "med_abs_dx0_mm": mc_med_dx0,
                            "med_abs_dy0_mm": mc_med_dy0,
                            "max_abs_dx0_mm": mc_max_dx0,
                            "max_abs_dy0_mm": mc_max_dy0,
                            "max_abs_dz0_mm": mc_max_dz0,
                            "extrap_mask_checked": mc_ex_checked,
                            "n_extrap_mask_diffs": mc_ex_diffs,
                            "common_median_abs_rel_dp": mc_med_dp,
                            "p95_rel_dp": mc_p95_dp,
                            "n_rel_dp_gt_10pct": mc_gt10,
                            "common_max_abs_rel_dp": 0.65,
                            "n_nan_mismatches_kin": 0,
                            "n_truth_p_mismatches": 0,
                            "poca": {
                                "n_gained": mc_poca_gained,
                                "n_lost": mc_poca_lost,
                                "n_drifted": mc_poca_drifted,
                            },
                            "zero_drift_pass": False,
                        },
                        "mc_4st_muons_merge": {
                            "n_common_matched": 3309,
                            "n_gained": 0,
                            "n_lost": 0,
                            "n_charge_flips": 1,
                            "charge_checked_count": 3309,
                            "med_abs_dx0_mm": 0.0,
                            "med_abs_dy0_mm": 0.0,
                            "max_abs_dx0_mm": 0.46,
                            "max_abs_dy0_mm": 0.005,
                            "max_abs_dz0_mm": 0.0,
                            "extrap_mask_checked": 46326,
                            "n_extrap_mask_diffs": 0,
                            "common_median_abs_rel_dp": 9.4e-8,
                            "p95_rel_dp": 1.8e-5,
                            "n_rel_dp_gt_10pct": 5,
                            "common_max_abs_rel_dp": 0.87,
                            "n_nan_mismatches_kin": 0,
                            "n_truth_p_mismatches": 0,
                            "poca": {"n_gained": 0, "n_lost": 0, "n_drifted": 3},
                            "zero_drift_pass": False,
                        },
                        "real_data_fasernu04_fwd": dict(rd_blk),
                        "real_data_fasernu04": {**rd_blk, "merge": dict(rd_blk, n_common_events=77)},
                    }
                },
            }

        # (1) Within all R4 passive-guard bounds AND 3-st exact 0.0 -> PASSES & records deltas!
        s_ok = _make_summary()
        self.assertEqual(agg.evaluate_strict_gates(s_ok), [])
        doc = agg.collect_documented_intentional_deltas(s_ok)
        r4_doc = [x for x in doc if x.get("gate_type") == "bounded_r4_passive_guard"]
        self.assertEqual(len(r4_doc), 4)
        self.assertTrue(all(x["bounded_gate_pass"] for x in r4_doc))

        # (2) Exceed median_rel_dp > 1e-5 on MC 4-st -> MUST FAIL!
        v_med = agg.evaluate_strict_gates(_make_summary(mc_med_dp=2.5e-5))
        self.assertTrue(any("zero_drift_fail:B4_vs_B0_prereq:mc_4st_muons" in v for v in v_med), v_med)

        # (3) Exceed lost > 2 on MC 4-st -> MUST FAIL!
        v_net = agg.evaluate_strict_gates(_make_summary(mc_gained=0, mc_lost=3))
        self.assertTrue(any("zero_drift_fail:B4_vs_B0_prereq:mc_4st_muons" in v for v in v_net), v_net)

        # (4) Exceed poca_drifted > 5 on MC 4-st -> MUST FAIL!
        v_poca = agg.evaluate_strict_gates(_make_summary(mc_poca_drifted=6))
        self.assertTrue(any("zero_drift_fail:B4_vs_B0_prereq:mc_4st_muons" in v for v in v_poca), v_poca)

        # (5) Real-data event closure, median_rel_dp > 1e-4, max_rel_dp > 0.05, max_dx0 > 5, qflips, ex_diffs -> ALL FAIL!
        for kw in (
            {"rd_only_test": 1},
            {"rd_med_dp": 5e-4},
            {"rd_max_dp": 0.06},
            {"rd_max_dx0": 5.5},
            {"rd_qflips": 1},
            {"rd_ex_diffs": 1},
        ):
            v_rd = agg.evaluate_strict_gates(_make_summary(**kw))
            self.assertTrue(
                any("zero_drift_fail:B4_vs_B0_prereq:real_data_fasernu04_fwd" in v for v in v_rd),
                f"Expected failure for {kw}, got {v_rd}",
            )

        # (6) 3-station mc_3st_muons remains 100% strictly 0.0-gated (even 1e-9 drift MUST FAIL!)
        v_3st = agg.evaluate_strict_gates(_make_summary(st3_zdp=False))
        self.assertTrue(any("zero_drift_fail:B4_vs_B0_prereq:mc_3st_muons" in v for v in v_3st), v_3st)

    # ------------------------------------------------------------------
    # 23. P1-4 ALL 7 exact reviewer fault injections on 4-st OFF gate!
    # ------------------------------------------------------------------
    def test_p1_4_all_7_fault_injections_rejected_by_hardened_r4_gate(self) -> None:
        n = 100

        def _base_4st_arrays(*, p_scale: float = 1.0) -> dict[str, np.ndarray]:
            p0 = np.full(n, 200000.0 * p_scale, dtype=np.float64)
            v_chi2 = np.full(n, -1.0, dtype=np.float64)
            v_chi2[0] = 1.2
            v_chi2[1] = 2.4
            vpoca = np.zeros(n, dtype=np.int8)
            vpoca[0] = 1
            vpoca[1] = 1
            d: dict[str, np.ndarray] = {
                "evt_file_id": np.ones(n, dtype=np.int64),
                "evt_entry_key": np.arange(n, dtype=np.int64),
                "evt_vertex_x": np.zeros(n, dtype=np.float64),
                "evt_vertex_y": np.zeros(n, dtype=np.float64),
                "evt_vertex_z": np.full(n, -50.0, dtype=np.float64),
                "evt_vertex_chi2": v_chi2,
                "evt_valid_poca": vpoca,
                "trk_file_id": np.ones(n, dtype=np.int64),
                "trk_entry_key": np.arange(n, dtype=np.int64),
                "trk_t_barcode": np.full(n, 10001, dtype=np.int64),
                "trk_t_purity": np.ones(n, dtype=np.float64),
                "trk_matched": np.ones(n, dtype=np.int8),
                "trk_chi2": np.full(n, 15.0, dtype=np.float64),
                "trk_p0": p0,
                "trk_p_true": np.full(n, 200000.0, dtype=np.float64),
                "trk_q_true": np.full(n, -1.0, dtype=np.float64),
                "trk_charge": np.full(n, -1.0, dtype=np.float64),
                "trk_x0": np.linspace(-20.0, 20.0, n, dtype=np.float64),
                "trk_y0": np.linspace(-10.0, 10.0, n, dtype=np.float64),
                "trk_z0": np.full(n, -1890.0, dtype=np.float64),
                "truth_file_id": np.ones(n, dtype=np.int64),
                "truth_entry_key": np.arange(n, dtype=np.int64),
                "truth_barcode": np.full(n, 10001, dtype=np.int64),
                "truth_fid": np.ones(n, dtype=np.int8),
                "truth_p": np.full(n, 200000.0, dtype=np.float64),
                "truth_q": np.full(n, -1.0, dtype=np.float64),
            }
            for tgt in ("VetoNu", "VetoStation1", "VetoStation2", "Trig", "Preshower1", "Preshower2", "Calo"):
                d[f"trk_X_at{tgt}"] = np.full(n, 10.0, dtype=np.float64)
                d[f"trk_Y_at{tgt}"] = np.full(n, -5.0, dtype=np.float64)
            return d

        def _wrap_in_summary(cmp_4st: dict[str, object]) -> dict[str, object]:
            arm_stub = {
                "n_shards_ok": 1,
                "n_failed_or_incomplete_shards": 0,
                "n_missing_log_summary": 0,
                "n_missing_logs": 0,
                "n_empty_logs": 0,
                "n_terminal_failures": 0,
                "n_refit_closure_failures": 0,
                "n_refit_closure_missing": 0,
                "total_branch_length_mismatches": 0,
            }
            return {
                "arms": {"B0_prereq": arm_stub, "B4": arm_stub},
                "pairwise_comparisons": {
                    "B4_vs_B0_prereq": {
                        "description": "Zero-Drift Gate",
                        "mc_4st_muons": cmp_4st,
                    }
                },
            }

        ref = _base_4st_arrays()
        # Positive control: tiny RK4 perturbation (1e-7) with zero_drift_pass=False -> MUST PASS!
        test_ok = _base_4st_arrays(p_scale=1.0 + 1e-7)
        test_ok["trk_p0"][0] *= 1.0 + 1e-4  # forces zero_drift_pass=False while inside bounded R4 gate
        cmp_ok = agg.compare_event_by_event(test_ok, ref)
        self.assertFalse(cmp_ok["zero_drift_pass"])
        self.assertEqual(agg.evaluate_strict_gates(_wrap_in_summary(cmp_ok)), [])

        # Fault 1: Flip ALL forward reconstructed charges -> MUST FAIL!
        t1 = {k: v.copy() for k, v in test_ok.items()}
        t1["trk_charge"] = -t1["trk_charge"]
        c1 = agg.compare_event_by_event(t1, ref)
        self.assertEqual(c1["n_charge_flips"], n)
        v1 = agg.evaluate_strict_gates(_wrap_in_summary(c1))
        self.assertTrue(any("q_flips=" in v for v in v1), v1)

        # Fault 2: Add +250 mm to all starting x0 -> MUST FAIL!
        t2 = {k: v.copy() for k, v in test_ok.items()}
        t2["trk_x0"] = t2["trk_x0"] + 250.0
        c2 = agg.compare_event_by_event(t2, ref)
        self.assertGreater(c2["max_abs_dx0_mm"], 249.0)
        v2 = agg.evaluate_strict_gates(_wrap_in_summary(c2))
        self.assertTrue(any("max_dx0=" in v or "med_dx0=" in v for v in v2), v2)

        # Fault 3: Clear ALL forward extrap coordinates to sentinel 999999 -> MUST FAIL!
        t3 = {k: v.copy() for k, v in test_ok.items()}
        for k in list(t3):
            if "_at" in k:
                t3[k] = np.full(n, 999999.0, dtype=np.float64)
        c3 = agg.compare_event_by_event(t3, ref)
        self.assertEqual(c3["n_extrap_mask_diffs"], 14 * n)
        v3 = agg.evaluate_strict_gates(_wrap_in_summary(c3))
        self.assertTrue(any("ex_diffs=" in v for v in v3), v3)

        # Fault 4: Clear ALL forward POCA valid bits -> MUST FAIL!
        t4 = {k: v.copy() for k, v in test_ok.items()}
        t4["evt_valid_poca"] = np.zeros(n, dtype=np.int8)
        t4["evt_vertex_chi2"] = np.full(n, -1.0, dtype=np.float64)
        c4 = agg.compare_event_by_event(t4, ref)
        self.assertEqual(c4["poca"]["n_lost"], 2)
        v4 = agg.evaluate_strict_gates(_wrap_in_summary(c4))
        self.assertTrue(any("poca_lost=" in v for v in v4), v4)

        # Fault 5: Multiply 1-in-5 p0 by 20x -> MUST FAIL!
        t5 = {k: v.copy() for k, v in test_ok.items()}
        t5["trk_p0"][::5] *= 20.0
        c5 = agg.compare_event_by_event(t5, ref)
        self.assertEqual(c5["n_rel_dp_gt_10pct"], n // 5)
        v5 = agg.evaluate_strict_gates(_wrap_in_summary(c5))
        self.assertTrue(any("p95_dp=" in v or "n_gt10pct=" in v for v in v5), v5)

        # Fault 6: Delete charge & POCA fields from summary dict -> MUST FAIL CLOSED!
        c6a = dict(cmp_ok)
        del c6a["n_charge_flips"]
        del c6a["charge_checked_count"]
        v6a = agg.evaluate_strict_gates(_wrap_in_summary(c6a))
        self.assertTrue(any("bounded_r4_missing_fields" in v for v in v6a), v6a)

        c6b = dict(cmp_ok)
        del c6b["poca"]
        v6b = agg.evaluate_strict_gates(_wrap_in_summary(c6b))
        self.assertTrue(any("bounded_r4_missing_fields" in v for v in v6b), v6b)

        # Fault 7: High churn n_gained=300, n_lost=301 (|net|==1) -> MUST FAIL!
        c7 = dict(cmp_ok)
        c7["n_gained"] = 300
        c7["n_lost"] = 301
        v7 = agg.evaluate_strict_gates(_wrap_in_summary(c7))
        self.assertTrue(any("gained=300" in v and "lost=301" in v for v in v7), v7)

    # ------------------------------------------------------------------
    # 24. P1-3: Frame sanity gate (swapped axis), B1_ift unconditional
    #     --inject-b1-rot, aligned material JSON & v4_aligned_mat control!
    # ------------------------------------------------------------------
    def test_p1_3_frame_sanity_gate_b1ift_readout_and_aligned_material_control(self) -> None:
        import hashlib
        from types import SimpleNamespace
        from unittest import mock
        import prepare_phase_f as prep
        import run_phase_f_reco as wrap_reco

        # (a) Swapped (z, y, -x) frame arrays -> compute_frame_sanity + evaluate_strict_gates MUST FAIL!
        n = 40
        good_arr = {
            "trk_p0": np.full(n, 200000.0),
            "trk_x0": np.linspace(-30.0, 30.0, n),
            "trk_y0": np.linspace(-20.0, 20.0, n),
            "trk_z0": np.full(n, -1890.0),
            "trk_rmax": np.full(n, 45.0),
            "trk_X_atVetoNu": np.full(n, 12.0),
            "trk_X_atCalo": np.full(n, 15.0),
        }
        swapped_arr = {
            "trk_p0": np.full(n, 200000.0),
            "trk_x0": np.full(n, -1890.0),  # z swapped into x!
            "trk_y0": np.linspace(-20.0, 20.0, n),
            "trk_z0": np.linspace(-30.0, 30.0, n),
            "trk_rmax": np.full(n, 2400.0),  # 0% < 95 mm!
            "trk_X_atVetoNu": np.full(n, 999999.0),
            "trk_X_atCalo": np.full(n, 999999.0),
        }
        fs_good = ext.compute_frame_sanity(good_arr)
        fs_bad = ext.compute_frame_sanity(swapped_arr)
        self.assertLess(fs_good["median_abs_x0_mm"], 50.0)
        self.assertEqual(fs_good["frac_rmax_lt_95"], 1.0)
        self.assertEqual(fs_good["frac_all_extrap_sentinel"], 0.0)
        self.assertGreater(fs_bad["median_abs_x0_mm"], 1800.0)
        self.assertEqual(fs_bad["frac_rmax_lt_95"], 0.0)
        self.assertEqual(fs_bad["frac_all_extrap_sentinel"], 1.0)

        def _fs_summary(fs_dir: dict[str, object]) -> dict[str, object]:
            return {
                "arms": {
                    "B1_ift": {
                        "n_shards_ok": 1,
                        "n_failed_or_incomplete_shards": 0,
                        "n_missing_log_summary": 0,
                        "n_missing_logs": 0,
                        "n_empty_logs": 0,
                        "n_terminal_failures": 0,
                        "n_refit_closure_failures": 0,
                        "n_refit_closure_missing": 0,
                        "total_branch_length_mismatches": 0,
                        "shard_specs_observed": {
                            "p1_4st_100047_s0": {
                                "arm": "B1_ift",
                                "shard_tag": "p1_4st_100047_s0",
                                "mode": "mc_4st",
                                "frame_sanity": {"fwd": fs_dir},
                            }
                        },
                    }
                },
                "pairwise_comparisons": {},
            }

        self.assertEqual(agg.evaluate_strict_gates(_fs_summary(fs_good)), [])
        v_swap = agg.evaluate_strict_gates(_fs_summary(fs_bad))
        self.assertTrue(any("median_abs_x0_mm" in v for v in v_swap), v_swap)
        self.assertTrue(any("frac_rmax_lt_95" in v for v in v_swap), v_swap)
        self.assertTrue(any("frac_all_extrap_sentinel" in v for v in v_swap), v_swap)

        # (b) worker_phase_f.sh unconditionally runs --inject-b1-rot for B1_COMPAT_NTUP==1
        w_src = (SCRIPTS_DIR / "worker_phase_f.sh").read_text()
        self.assertIn("native_probe.root", w_src)
        self.assertIn("run_upstream_ntuple_compat.py\" --inject-b1-rot", w_src)
        self.assertIn("NTUP_READOUT_MODE=\"inject_b1_rot\"", w_src)
        self.assertIn("--ntup-readout-mode", w_src)
        self.assertIn("--ntup-readout-acts-rotation", w_src)
        self.assertIn("--material-map", w_src)

        # (c) Verified aligned-material JSON file SHA256 & exact 4-entry removal
        mat_p = Path(cfg.ALIGNED_MATERIAL_MAP_NO4PASSIVE)
        self.assertTrue(mat_p.is_file(), f"Missing aligned material map: {mat_p}")
        obs_sha = hashlib.sha256(mat_p.read_bytes()).hexdigest()
        self.assertEqual(obs_sha, cfg.ALIGNED_MATERIAL_MAP_NO4PASSIVE_SHA256)
        mat_d = json.loads(mat_p.read_text())
        entries = mat_d["Surfaces"]["entries"]
        self.assertEqual(len(entries), 18)
        rem_keys = {(4, 1, 1), (7, 1, 1), (8, 2, 1), (10, 2, 1)}
        for e in entries:
            self.assertNotIn((e.get("volume"), e.get("layer"), e.get("sensitive")), rem_keys)

        # (d) run_phase_f_reco.py --material-map patches MaterialSource & verifies svc fail-closed
        with tempfile.TemporaryDirectory(prefix="test_mr523_mat_") as td:
            td_p = Path(td)
            fake_mat = td_p / "aligned.json"
            fake_mat.write_text("{}\n")
            fake_reco = td_p / "fake_faser_reco.py"
            fake_reco.write_text(
                "from types import SimpleNamespace\n"
                "configFlags = SimpleNamespace(TrackingGeometry=SimpleNamespace(MaterialSource=''))\n"
                'configFlags.TrackingGeometry.MaterialSource = "/cvmfs/orig/material-maps-alma9.json"\n'
                "import sys\n"
                "acts_mod = sys.modules['_test_acts_geo_mod']\n"
                "acts_mod.ActsTrackingGeometrySvcCfg(configFlags)\n"
            )

            class _FakeAcc:
                def __init__(self, svc: object) -> None:
                    self._svc = svc
                def getService(self, name: str) -> object:
                    return self._svc

            def _fake_svc_cfg(flags: object) -> _FakeAcc:
                ms = flags.TrackingGeometry.MaterialSource  # type: ignore[attr-defined]
                return _FakeAcc(SimpleNamespace(UseMaterialMap=ms.endswith(".json"), MaterialMapInputFile=ms))

            fake_acts_mod = SimpleNamespace(ActsTrackingGeometrySvcCfg=_fake_svc_cfg)
            sys.modules["_test_acts_geo_mod"] = fake_acts_mod
            try:
                rc, trk = wrap_reco.run_wrapped_reco(
                    [],
                    material_map=fake_mat,
                    reco_path=fake_reco,
                    acts_geo_module=fake_acts_mod,
                )
                self.assertEqual(rc, 0)
                self.assertEqual(len(trk["material_map_calls"]), 1)
                self.assertEqual(trk["material_map_calls"][0]["MaterialMapInputFile"], str(fake_mat))
            finally:
                sys.modules.pop("_test_acts_geo_mod", None)

            # Missing material map file -> MUST fail closed!
            with self.assertRaises(RuntimeError):
                wrap_reco.run_wrapped_reco([], material_map=td_p / "nonexistent.json", reco_path=fake_reco)

        # (e) prepare_phase_f.py --suite v4_aligned_mat generates 7 tasks with material_map
        with tempfile.TemporaryDirectory(prefix="test_mr523_v4am_") as td:
            td_p = Path(td)
            with (
                mock.patch.object(prep, "VAL_RUNS_ROOT", td_p / "runs"),
                mock.patch.object(prep, "AFS_SUBMIT_ROOT", td_p / "condor"),
                mock.patch.object(
                    sys,
                    "argv",
                    ["prepare_phase_f.py", "--run-id", "v4_am", "--suite", "v4_aligned_mat", "--dry-run", "--allow-unverified-baseline"],
                ),
            ):
                self.assertEqual(prep.main(), 0)
            m_am = json.loads((td_p / "runs" / "v4_am" / "manifest.json").read_text())
            self.assertEqual(m_am["arms"], ["B0_prereq_aligned_mat"])
            self.assertEqual(m_am["n_total_tasks"], 7)
            tasks_am = json.loads((td_p / "runs" / "v4_am" / "tasks.json").read_text())
            self.assertTrue(all(t["material_map"] == cfg.ALIGNED_MATERIAL_MAP_NO4PASSIVE for t in tasks_am))

    # ------------------------------------------------------------------
    # 25. summarize_phase_f_v3.py fail-closed --strict non-zero exit tests
    # ------------------------------------------------------------------
    def test_summarize_phase_f_v3_strict_fail_closed(self) -> None:
        import summarize_phase_f_v3 as sumv3

        def _passing_result(*, include_aligned_mat: bool = True) -> dict[str, object]:
            rd_ok = {
                "zero_drift_pass": True,
                "n_events_only_test": 0,
                "n_events_only_ref": 0,
                "max_abs_rel_dp": 0.0,
                "max_abs_dx0_mm": 0.0,
                "n_charge_flips": 0,
                "n_extrap_mask_diffs": 0,
            }
            mc_ok = {
                "zero_drift_pass": True,
                "n_common_matched": 3108,
                "n_gained": 0,
                "n_lost": 0,
                "n_charge_flips": 0,
                "common_max_abs_rel_dp": 0.0,
                "max_abs_dx0_mm": 0.0,
                "n_extrap_mask_diffs": 0,
                "poca": {"n_gained": 0, "n_lost": 0, "n_drifted": 0},
            }
            suite_ok = {"strict_gates": {"passed": True, "n_violations": 0}}
            res: dict[str, object] = {
                "suite_gate_status": {
                    "phase_f_v3_core": dict(suite_ok),
                    "phase_f_v3_mrd": dict(suite_ok),
                    "phase_f_v3_b1ift": dict(suite_ok),
                },
                "r8_provenance": {
                    "total_shards": 303,
                    "total_matched": 303,
                    "total_mismatched": 0,
                    "total_unverified": 0,
                    "all_100pct_verified": True,
                },
                "b8_def_vs_b7_zero_drift": {
                    "all_12_shards_zero_drift_pass": True,
                    "all_groups_zero_drift_pass": True,
                    "full_npz_field_closure": {
                        "all_exact_zero": True,
                        "n_diff_elements": 0,
                        "rmax_diffs": {},
                    },
                },
                "b1_ift_frame_and_b1_agreement": {
                    "all_frame_sanity_pass": True,
                    "frame_failures": [],
                    "all_b1_common_agree_1e12": True,
                    "b1_ift_vs_b1_common_agreement": {
                        "fwd": {"n_common_matched": 3156, "max_abs_dx0_mm": 0.0, "max_abs_rel_dp": 0.0, "agree_1e12": True},
                        "bwd": {"n_common_matched": 3049, "max_abs_dx0_mm": 0.0, "max_abs_rel_dp": 0.0, "agree_1e12": True},
                    },
                },
                "b4_vs_b0_prereq_aligned_mat": None,
            }
            if include_aligned_mat:
                res["suite_gate_status"]["phase_f_v4_aligned_mat"] = dict(suite_ok)  # type: ignore[index]
                res["b4_vs_b0_prereq_aligned_mat"] = {
                    "all_strict_zero_drift_pass": True,
                    "groups": {
                        "mc_4st_muons": dict(mc_ok),
                        "mc_4st_muons_bwd": dict(mc_ok),
                        "mc_4st_muons_merge": dict(mc_ok),
                        "real_data_fasernu04": {**rd_ok, "merge": dict(rd_ok)},
                    },
                }
            return res

        # Clean passing summary -> 0 violations
        self.assertEqual(sumv3.evaluate_cross_suite_strict(_passing_result(include_aligned_mat=True)), [])
        self.assertEqual(sumv3.evaluate_cross_suite_strict(_passing_result(include_aligned_mat=False)), [])

        # Failure 1: Suite strict gate failed
        r_bad1 = _passing_result()
        r_bad1["suite_gate_status"]["phase_f_v3_core"]["strict_gates"] = {"passed": False, "n_violations": 2}  # type: ignore[index]
        self.assertTrue(any("suite_strict_gates_fail:phase_f_v3_core" in v for v in sumv3.evaluate_cross_suite_strict(r_bad1)))

        # Failure 2: R8 provenance mismatch
        r_bad2 = _passing_result()
        r_bad2["r8_provenance"]["total_mismatched"] = 1  # type: ignore[index]
        r_bad2["r8_provenance"]["all_100pct_verified"] = False  # type: ignore[index]
        self.assertTrue(any("r8_provenance_fail" in v for v in sumv3.evaluate_cross_suite_strict(r_bad2)))

        # Failure 3: B8_def vs B7 NPZ rmax diff
        r_bad3 = _passing_result()
        r_bad3["b8_def_vs_b7_zero_drift"]["full_npz_field_closure"] = {  # type: ignore[index]
            "all_exact_zero": False,
            "n_diff_elements": 1,
            "rmax_diffs": {"bwd_trk_rmax": {"n_diff": 1, "max_abs_diff": 0.5}},
        }
        self.assertTrue(any("b8_def_vs_b7_full_npz_fail" in v for v in sumv3.evaluate_cross_suite_strict(r_bad3)))

        # Failure 4: B1_ift swapped frame or B1 disagreement
        r_bad4 = _passing_result()
        r_bad4["b1_ift_frame_and_b1_agreement"]["all_frame_sanity_pass"] = False  # type: ignore[index]
        r_bad4["b1_ift_frame_and_b1_agreement"]["all_b1_common_agree_1e12"] = False  # type: ignore[index]
        v4 = sumv3.evaluate_cross_suite_strict(r_bad4)
        self.assertTrue(any("b1_ift_frame_sanity_fail" in v for v in v4), v4)
        self.assertTrue(any("b1_ift_vs_b1_agreement_fail" in v for v in v4), v4)

        # Failure 5: B4 vs B0_prereq_aligned_mat non-zero drift
        r_bad5 = _passing_result(include_aligned_mat=True)
        r_bad5["b4_vs_b0_prereq_aligned_mat"]["groups"]["mc_4st_muons"]["n_lost"] = 1  # type: ignore[index]
        r_bad5["b4_vs_b0_prereq_aligned_mat"]["groups"]["mc_4st_muons"]["zero_drift_pass"] = False  # type: ignore[index]
        self.assertTrue(any("aligned_mat_zero_drift_fail:mc_4st_muons" in v for v in sumv3.evaluate_cross_suite_strict(r_bad5)))

        # CLI fail-closed test: main(--strict) exits 1 when evaluate_cross_suite_strict reports violations!
        from unittest import mock
        with tempfile.TemporaryDirectory(prefix="test_mr523_sumcli_") as td:
            td_p = Path(td)
            for sname in ("core", "mrd", "b1ift"):
                rp = td_p / sname / "report"
                rp.mkdir(parents=True)
                (rp / "phase_f_summary.json").write_text(json.dumps({
                    "suite": sname, "arms": {}, "strict_gates": {"passed": False, "n_violations": 1}
                }))
            with (
                mock.patch.object(sumv3, "_scan_arm_shards", side_effect=lambda rdir, arm: (
                    [{"meta": {"shard_tag": f"s{i}", "mode": "mc_3st", "group": "P1"}, "npz_path": td_p / "x.npz"}
                     for i in range(31 if rdir == td_p / "core" else (12 if rdir == td_p / "mrd" else 7))],
                    [],
                    [],
                )),
                mock.patch.object(sumv3, "_canonical_file_registry", return_value={}),
                mock.patch.object(sumv3, "_audit_r1_and_r8_and_r2", return_value=({}, {"all_100pct_verified": False, "total_mismatched": 1, "total_unverified": 0}, {})),
                mock.patch.object(sumv3, "_build_mrd_12shard_decomposition", return_value=({"all_12_shards_zero_drift_pass": True, "all_groups_zero_drift_pass": True, "full_npz_field_closure": {"all_exact_zero": True}}, {})),
                mock.patch.object(sumv3, "_build_r9_and_r10", return_value=({}, {}, {}, {"all_frame_sanity_pass": False, "frame_failures": ["swapped"], "all_b1_common_agree_1e12": False})),
            ):
                out_j = td_p / "cross.json"
                rc_strict = sumv3.main([
                    "--core-run-dir", str(td_p / "core"),
                    "--mrd-run-dir", str(td_p / "mrd"),
                    "--b1ift-run-dir", str(td_p / "b1ift"),
                    "--out-json", str(out_j),
                    "--plots-dir", str(td_p / "plots"),
                    "--no-plots",
                    "--strict",
                ])
                self.assertEqual(rc_strict, 1, "summarize_phase_f_v3 --strict must exit 1 on gate failures")
                d_out = json.loads(out_j.read_text())
                self.assertFalse(d_out["cross_suite_strict_gates"]["passed"])
                self.assertGreater(d_out["cross_suite_strict_gates"]["n_violations"], 0)

                # With --no-strict it still writes violations to JSON and returns 0
                rc_nostrict = sumv3.main([
                    "--core-run-dir", str(td_p / "core"),
                    "--mrd-run-dir", str(td_p / "mrd"),
                    "--b1ift-run-dir", str(td_p / "b1ift"),
                    "--out-json", str(out_j),
                    "--plots-dir", str(td_p / "plots"),
                    "--no-plots",
                    "--no-strict",
                ])
                self.assertEqual(rc_nostrict, 0)

    # ------------------------------------------------------------------
    # 26. Round-3 review fixes (#493):
    #     #1 stale unrotated B1_ift provenance rejection,
    #     #2 rd_4st dy0/dz0 + charge/extrap coverage enforcement,
    #     #3 check_pairwise_csv_strict fail-closed on blank bounded-R4 cells,
    #     #4 missing phase_f_v4_aligned_mat suite summary fail-closed,
    #     #5 run_phase_f_reco patch order & worker_phase_f.sh DoOverflowFilter regex
    # ------------------------------------------------------------------
    def test_r3_1_stale_unrotated_b1ift_shard_rejected_by_provenance(self) -> None:
        from unittest import mock
        import prepare_phase_f as prep

        b1ift_sha = cfg.ARM_SPECS["B1_ift"]["expected_git_sha"]
        exp_prov = {
            "git_sha": b1ift_sha,
            "arm": "B1_ift",
            "shard_tag": "p1_4st_100047_s0",
            "input_file": "/eos/experiment/faser/data0/sim/mc24/particle_gun/100047/rdo/s0013/FaserMC-MC24_PG_mumi_fasernu_5mrad_flukaE-100047-00000-00049-s0013-RDO.root",
            "skip": 0,
            "nevents": 500,
            "mode": "mc_4st",
            "rotated": True,
            "mrd_enabled": False,
            "mrd_switches": {},
            "ablation_switches": {},
            "material_map": "",
            "b1_compat_ntup": True,
        }
        # Stale unrotated B1_ift summary (ntup_readout_mode=None, ntup_readout_acts_rotation=None) -> REJECTED!
        stale_summary = {
            "status": "ok",
            "git_sha": b1ift_sha,
            "arm": "B1_ift",
            "shard_tag": "p1_4st_100047_s0",
            "input_file": exp_prov["input_file"],
            "skip": 0,
            "nevents_requested": 500,
            "mode": "mc_4st",
            "rotated": True,
            "mrd_enabled": False,
            "mrd_switches": {},
            "ablation_switches": {},
            "material_map": "",
        }
        ok_stale, reasons_stale = prep._shard_provenance_matches(stale_summary, exp_prov)
        self.assertFalse(ok_stale)
        self.assertTrue(any("ntup_readout_mode" in r for r in reasons_stale), reasons_stale)
        self.assertTrue(any("ntup_readout_acts_rotation" in r for r in reasons_stale), reasons_stale)

        # Wrong readout mode or acts_rotation=False -> REJECTED!
        ok_native, _ = prep._shard_provenance_matches(
            dict(stale_summary, ntup_readout_mode="native", ntup_readout_acts_rotation=True),
            exp_prov,
        )
        self.assertFalse(ok_native)
        ok_unrot, _ = prep._shard_provenance_matches(
            dict(stale_summary, ntup_readout_mode="inject_b1_rot", ntup_readout_acts_rotation=False),
            exp_prov,
        )
        self.assertFalse(ok_unrot)

        # Regenerated rotated B1_ift summary -> ACCEPTED!
        ok_good, reasons_good = prep._shard_provenance_matches(
            dict(stale_summary, ntup_readout_mode="inject_b1_rot", ntup_readout_acts_rotation=True),
            exp_prov,
        )
        self.assertTrue(ok_good, reasons_good)

        # Non-b1_compat_ntup arm -> backward-compatible without ntup_readout_* keys!
        ok_non_b1, reasons_non_b1 = prep._shard_provenance_matches(
            stale_summary,
            dict(exp_prov, b1_compat_ntup=False),
        )
        self.assertTrue(ok_non_b1, reasons_non_b1)

        # Overlay mode on b1_compat_ntup arm -> does not require inject_b1_rot
        ok_ov, reasons_ov = prep._shard_provenance_matches(
            dict(stale_summary, mode="overlay"),
            dict(exp_prov, mode="overlay"),
        )
        self.assertTrue(ok_ov, reasons_ov)

        # Verify against real frozen broken EOS shard summary if accessible
        frozen_broken = Path(
            "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr523_audit/validation_runs/"
            "phase_f_v3_b1ift/shards/B1_ift/p1_4st_100047_s0/summary.json"
        )
        if frozen_broken.is_file():
            fb_summary = json.loads(frozen_broken.read_text())
            ok_fb, reasons_fb = prep._shard_provenance_matches(fb_summary, exp_prov)
            self.assertFalse(ok_fb, "Frozen broken B1_ift shard must be rejected by _shard_provenance_matches")
            self.assertTrue(any("ntup_readout_mode" in r for r in reasons_fb), reasons_fb)

        # Verify prepare_phase_f.py --only-missing requeues stale B1_ift shard
        with tempfile.TemporaryDirectory(prefix="test_mr523_b1ift_prov_") as td:
            td_p = Path(td)
            inst_dir = td_p / "b1ift_inst"
            inst_dir.mkdir(parents=True)
            setup_sh = inst_dir / "setup.sh"
            setup_sh.write_text("# fake\n")
            (inst_dir / "build_manifest.json").write_text(
                json.dumps({"git_sha": b1ift_sha, "status": "ok", "verify_rc": 0, "ctest_rc": 0})
            )
            s_dir = td_p / "runs" / "b1ift_chk" / "shards" / "B1_ift" / "p1_4st_100047_s0"
            s_dir.mkdir(parents=True)
            (s_dir / "shard.npz").write_bytes(b"NPZ")
            (s_dir / "log_summary.json").write_text(
                json.dumps({"any_log_missing": False, "any_log_empty": False, "any_terminal_failed": False})
            )
            (s_dir / "summary.json").write_text(json.dumps(stale_summary))
            with (
                mock.patch.object(prep, "VAL_RUNS_ROOT", td_p / "runs"),
                mock.patch.object(prep, "AFS_SUBMIT_ROOT", td_p / "condor"),
                mock.patch.object(
                    sys,
                    "argv",
                    [
                        "prepare_phase_f.py", "--run-id", "b1ift_chk", "--suite", "v3_b1ift",
                        "--arm-setup", f"B1_ift={setup_sh}", "--only-missing", "--dry-run",
                    ],
                ),
            ):
                self.assertEqual(prep.main(), 0)
            m_out = json.loads((td_p / "runs" / "b1ift_chk" / "manifest.json").read_text())
            self.assertEqual(m_out["skipped_ok"], 0)
            self.assertEqual(m_out["stale_requeued"], 1)

        # Verify worker_phase_f.sh passes b1_compat_ntup into exp_prov & uses tightened DoOverflowFilter regex
        w_src = (SCRIPTS_DIR / "worker_phase_f.sh").read_text()
        self.assertIn('"b1_compat_ntup": bool(t.get("b1_compat_ntup", False))', w_src)
        self.assertIn('grep -qE "DoOverflowFilter[[:space:]]*=" "$_ntup_bin"', w_src)

    def test_r3_2_rd_4st_dy0_dz0_and_coverage_enforced(self) -> None:
        with tempfile.TemporaryDirectory(prefix="test_mr523_rd_xyz_") as td:
            td_p = Path(td)
            n = 10

            def _make_rd_npz(
                path: Path,
                *,
                p_scale: float = 1.0,
                dy0_shift: float = 0.0,
                dz0_shift: float = 0.0,
                omit_charge: bool = False,
                omit_extrap: bool = False,
            ) -> None:
                data: dict[str, np.ndarray] = {}
                for pref in ("fwd_", "merge_"):
                    data[f"{pref}evt_run_number"] = np.full(n, 15849, dtype=np.int64)
                    data[f"{pref}evt_event_id"] = np.arange(1, n + 1, dtype=np.int64)
                    data[f"{pref}evt_event_time"] = np.arange(1000, 1000 + n, dtype=np.int64)
                    data[f"{pref}evt_event_time_ns"] = np.zeros(n, dtype=np.int64)
                    data[f"{pref}evt_bcid"] = np.arange(10, 10 + n, dtype=np.int64)
                    data[f"{pref}evt_n_long"] = np.ones(n, dtype=np.int32)
                    data[f"{pref}trk_run_number"] = np.full(n, 15849, dtype=np.int64)
                    data[f"{pref}trk_event_id"] = np.arange(1, n + 1, dtype=np.int64)
                    data[f"{pref}trk_event_time"] = np.arange(1000, 1000 + n, dtype=np.int64)
                    data[f"{pref}trk_event_time_ns"] = np.zeros(n, dtype=np.int64)
                    data[f"{pref}trk_bcid"] = np.arange(10, 10 + n, dtype=np.int64)
                    data[f"{pref}trk_cand_idx"] = np.zeros(n, dtype=np.int32)
                    data[f"{pref}trk_p0"] = np.full(n, 150000.0 * p_scale, dtype=np.float64)
                    data[f"{pref}trk_x0"] = np.linspace(-10.0, 10.0, n, dtype=np.float64)
                    data[f"{pref}trk_y0"] = np.linspace(-5.0, 5.0, n, dtype=np.float64) + dy0_shift
                    data[f"{pref}trk_z0"] = np.full(n, -1890.0 + dz0_shift, dtype=np.float64)
                    if not omit_charge:
                        data[f"{pref}trk_charge"] = np.full(n, -1.0, dtype=np.float64)
                    if not omit_extrap:
                        data[f"{pref}trk_X_atVetoNu"] = np.full(n, 5.0, dtype=np.float64)
                        data[f"{pref}trk_Y_atVetoNu"] = np.full(n, -2.0, dtype=np.float64)
                np.savez_compressed(path, **data)

            ref_p = td_p / "ref.npz"
            ok_p = td_p / "ok.npz"
            y250_p = td_p / "y250.npz"
            z250_p = td_p / "z250.npz"
            noq_p = td_p / "noq.npz"
            noex_p = td_p / "noex.npz"
            _make_rd_npz(ref_p)
            _make_rd_npz(ok_p, p_scale=1.0 + 1e-5)  # inside bounded R4 gate, forces zero_drift_pass=False
            _make_rd_npz(y250_p, p_scale=1.0 + 1e-5, dy0_shift=250.0)
            _make_rd_npz(z250_p, p_scale=1.0 + 1e-5, dz0_shift=250.0)
            _make_rd_npz(noq_p, p_scale=1.0 + 1e-5, omit_charge=True)
            _make_rd_npz(noex_p, p_scale=1.0 + 1e-5, omit_extrap=True)

            def _rec(p: Path) -> list[dict[str, object]]:
                return [{"meta": {"shard_tag": "p5_data_015849_4st"}, "npz_path": p}]

            def _wrap_rd(cmp_rd: dict[str, object]) -> dict[str, object]:
                arm_stub = {
                    "n_shards_ok": 1,
                    "n_failed_or_incomplete_shards": 0,
                    "n_missing_log_summary": 0,
                    "n_missing_logs": 0,
                    "n_empty_logs": 0,
                    "n_terminal_failures": 0,
                    "n_refit_closure_failures": 0,
                    "n_refit_closure_missing": 0,
                    "total_branch_length_mismatches": 0,
                }
                return {
                    "arms": {"B0_prereq": arm_stub, "B4": arm_stub},
                    "pairwise_comparisons": {
                        "B4_vs_B0_prereq": {
                            "description": "Zero-Drift Gate",
                            "real_data_fasernu04": cmp_rd,
                        }
                    },
                }

            cmp_ok = agg.compare_real_data_arms(_rec(ok_p), _rec(ref_p))
            self.assertFalse(cmp_ok["zero_drift_pass"])
            self.assertEqual(cmp_ok["n_common_tracks"], n)
            self.assertEqual(cmp_ok["charge_checked_count"], n)
            self.assertEqual(cmp_ok["extrap_mask_checked"], 2 * n)
            self.assertEqual(agg.evaluate_strict_gates(_wrap_rd(cmp_ok)), [])

            # +250 mm shift in y0 (with dx0==0) -> MUST FAIL!
            cmp_y = agg.compare_real_data_arms(_rec(y250_p), _rec(ref_p))
            self.assertAlmostEqual(cmp_y["max_abs_dx0_mm"], 0.0, places=6)
            self.assertAlmostEqual(cmp_y["max_abs_dy0_mm"], 250.0, places=6)
            self.assertAlmostEqual(cmp_y["max_abs_dpos_mm"], 250.0, places=6)
            v_y = agg.evaluate_strict_gates(_wrap_rd(cmp_y))
            self.assertTrue(any("max_dy0=" in v and "max_dpos=" in v for v in v_y), v_y)

            # +250 mm shift in z0 (with dx0==0) -> MUST FAIL!
            cmp_z = agg.compare_real_data_arms(_rec(z250_p), _rec(ref_p))
            self.assertAlmostEqual(cmp_z["max_abs_dx0_mm"], 0.0, places=6)
            self.assertAlmostEqual(cmp_z["max_abs_dz0_mm"], 250.0, places=6)
            v_z = agg.evaluate_strict_gates(_wrap_rd(cmp_z))
            self.assertTrue(any("max_dz0=" in v and "max_dpos=" in v for v in v_z), v_z)

            # Missing charge coverage (charge_checked_count == 0 with n_common_tracks > 0) -> MUST FAIL!
            cmp_noq = agg.compare_real_data_arms(_rec(noq_p), _rec(ref_p))
            self.assertEqual(cmp_noq["charge_checked_count"], 0)
            v_noq = agg.evaluate_strict_gates(_wrap_rd(cmp_noq))
            self.assertTrue(any("q_checked=0<=0" in v for v in v_noq), v_noq)

            # Missing extrap coverage (extrap_mask_checked == 0 with n_common_tracks > 0) -> MUST FAIL!
            cmp_noex = agg.compare_real_data_arms(_rec(noex_p), _rec(ref_p))
            self.assertEqual(cmp_noex["extrap_mask_checked"], 0)
            v_noex = agg.evaluate_strict_gates(_wrap_rd(cmp_noex))
            self.assertTrue(any("ex_checked=0<=0" in v for v in v_noex), v_noex)

    def test_r3_3_check_pairwise_csv_strict_fails_closed_on_blank_bounded_r4_cells(self) -> None:
        import csv

        cols = [
            "pair", "group", "n_common_matched", "n_gained", "n_lost", "net_delta",
            "common_median_abs_rel_dp", "common_max_abs_rel_dp", "common_p95_abs_rel_dp",
            "n_rel_dp_gt_1pct", "n_rel_dp_gt_10pct",
            "common_max_abs_dx_mm", "n_charge_flips", "n_extrap_mask_diffs", "max_abs_extrap_mm",
            "poca_common_valid", "poca_gained", "poca_lost", "poca_drifted",
            "qmis_ge1TeV_mcnemar_p", "zero_drift_pass",
        ]
        mc_row = {
            "pair": "B4_vs_B0_prereq",
            "group": "mc_4st_muons",
            "n_common_matched": "3108",
            "n_gained": "0",
            "n_lost": "1",
            "net_delta": "-1",
            "common_median_abs_rel_dp": "9.5e-8",
            "common_max_abs_rel_dp": "0.65",
            "common_p95_abs_rel_dp": "2.5e-5",
            "n_rel_dp_gt_1pct": "10",
            "n_rel_dp_gt_10pct": "4",
            "common_max_abs_dx_mm": "0.15",
            "n_charge_flips": "0",
            "n_extrap_mask_diffs": "0",
            "max_abs_extrap_mm": "0.2",
            "poca_common_valid": "10",
            "poca_gained": "0",
            "poca_lost": "0",
            "poca_drifted": "2",
            "qmis_ge1TeV_mcnemar_p": "1.0",
            "zero_drift_pass": "False",
        }
        rd_row = {
            "pair": "B4_vs_B0_prereq",
            "group": "real_data_fasernu04",
            "n_common_matched": "69",
            "n_gained": "",
            "n_lost": "",
            "net_delta": "",
            "common_median_abs_rel_dp": "2.7e-7",
            "common_max_abs_rel_dp": "0.0216",
            "common_p95_abs_rel_dp": "1.0e-5",
            "n_rel_dp_gt_1pct": "",
            "n_rel_dp_gt_10pct": "",
            "common_max_abs_dx_mm": "0.0211",
            "n_charge_flips": "0",
            "n_extrap_mask_diffs": "0",
            "max_abs_extrap_mm": "",
            "poca_common_valid": "",
            "poca_gained": "",
            "poca_lost": "",
            "poca_drifted": "",
            "qmis_ge1TeV_mcnemar_p": "",
            "zero_drift_pass": "False",
        }

        with tempfile.TemporaryDirectory(prefix="test_mr523_csv_blank_") as td:
            td_p = Path(td)

            def _write_and_check(rows: list[dict[str, str]]) -> list[str]:
                cp = td_p / "pairwise_comparisons.csv"
                with cp.open("w", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=cols)
                    w.writeheader()
                    w.writerows(rows)
                return agg.check_pairwise_csv_strict(cp)

            # Complete valid bounded-R4 MC & RD rows -> PASS!
            self.assertEqual(_write_and_check([mc_row, rd_row]), [])

            # Blanking ANY required bounded-R4 cell on MC 4-st -> MUST FAIL CLOSED!
            for blank_col in (
                "n_extrap_mask_diffs",
                "n_rel_dp_gt_10pct",
                "poca_lost",
                "poca_gained",
                "poca_drifted",
                "n_charge_flips",
            ):
                bad_mc = dict(mc_row, **{blank_col: ""})
                v = _write_and_check([bad_mc])
                self.assertEqual(len(v), 1, f"Blank {blank_col} on mc_4st must fail closed, got {v}")
                self.assertIn("csv_zero_drift_fail:B4_vs_B0_prereq:mc_4st_muons", v[0])

            # Blanking n_charge_flips or n_extrap_mask_diffs on rd_4st -> MUST FAIL CLOSED!
            for blank_col in ("n_charge_flips", "n_extrap_mask_diffs"):
                bad_rd = dict(rd_row, **{blank_col: ""})
                v = _write_and_check([bad_rd])
                self.assertEqual(len(v), 1, f"Blank {blank_col} on rd_4st must fail closed, got {v}")
                self.assertIn("csv_zero_drift_fail:B4_vs_B0_prereq:real_data_fasernu04", v[0])

    def test_r3_4_missing_aligned_mat_suite_summary_fails_closed(self) -> None:
        import summarize_phase_f_v3 as sumv3

        rd_ok = {
            "zero_drift_pass": True,
            "n_events_only_test": 0,
            "n_events_only_ref": 0,
            "max_abs_rel_dp": 0.0,
            "max_abs_dpos_mm": 0.0,
            "max_abs_dx0_mm": 0.0,
            "n_charge_flips": 0,
            "n_extrap_mask_diffs": 0,
        }
        mc_ok = {
            "zero_drift_pass": True,
            "n_common_matched": 3108,
            "n_gained": 0,
            "n_lost": 0,
            "n_charge_flips": 0,
            "common_max_abs_rel_dp": 0.0,
            "max_abs_dx0_mm": 0.0,
            "n_extrap_mask_diffs": 0,
            "poca": {"n_gained": 0, "n_lost": 0, "n_drifted": 0},
        }
        suite_ok = {"strict_gates": {"passed": True, "n_violations": 0}}
        res = {
            "suite_gate_status": {
                "phase_f_v3_core": dict(suite_ok),
                "phase_f_v3_mrd": dict(suite_ok),
                "phase_f_v3_b1ift": dict(suite_ok),
                # Intentionally OMIT "phase_f_v4_aligned_mat"!
            },
            "r8_provenance": {
                "total_shards": 310,
                "total_matched": 310,
                "total_mismatched": 0,
                "total_unverified": 0,
                "all_100pct_verified": True,
            },
            "b8_def_vs_b7_zero_drift": {
                "all_12_shards_zero_drift_pass": True,
                "all_groups_zero_drift_pass": True,
                "full_npz_field_closure": {"all_exact_zero": True, "n_diff_elements": 0, "rmax_diffs": {}},
            },
            "b1_ift_frame_and_b1_agreement": {
                "all_frame_sanity_pass": True,
                "frame_failures": [],
                "all_b1_common_agree_1e12": True,
                "b1_ift_vs_b1_common_agreement": {},
            },
            "b4_vs_b0_prereq_aligned_mat": {
                "all_strict_zero_drift_pass": True,
                "groups": {
                    "mc_4st_muons": dict(mc_ok),
                    "mc_4st_muons_bwd": dict(mc_ok),
                    "mc_4st_muons_merge": dict(mc_ok),
                    "real_data_fasernu04": {**rd_ok, "merge": dict(rd_ok)},
                },
            },
        }
        viols = sumv3.evaluate_cross_suite_strict(res)
        self.assertIn("missing_suite_summary:phase_f_v4_aligned_mat", viols)

    def test_r3_5_run_phase_f_reco_patches_acts_geo_before_ckf2_import(self) -> None:
        import run_phase_f_reco as wrap_reco

        src = (SCRIPTS_DIR / "run_phase_f_reco.py").read_text()
        idx_mat = src.index("if mat_str:\n        if acts_geo_module is None:")
        idx_ckf = src.index("if need_ckf_wrap:\n        if ckf2_module is None:")
        self.assertLess(
            idx_mat,
            idx_ckf,
            "ActsGeometryConfig.ActsTrackingGeometrySvcCfg must be patched before importing CKF2Config",
        )
        self.assertTrue(callable(wrap_reco.run_wrapped_reco))


if __name__ == "__main__":
    unittest.main()
