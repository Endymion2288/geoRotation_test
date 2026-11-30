#!/usr/bin/env python3
"""Unit tests for Stage 11 Task 8 (Station 2 Oracle, 18-Wafer Forensics & 5D Charge Symmetry)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.task8_station2_study import (  # noqa: E402
    WAFER18_NAMES,
    compute_charge_sym_asym,
    fit_5d_entropy_reweighting,
    hist_quantile,
    hist_tail_fraction,
    match_anomalous_to_control,
    merge_hist_dicts,
    rp_from_eps_qop,
)
from configs.stage11_oracle_runner import (  # noqa: E402
    DIAGNOSTIC_ONLY_TAG,
    ORACLE_MODE_LABELS,
    make_variant_id,
    parse_oracle_modes,
)
from scripts.submit_stage11_oracle import (  # noqa: E402
    HARD_EXCLUDED_SCHEDDS,
    REQUIRED_SCHEDD,
    build_s11_b3_tasks,
)


class TestStage11Task8(unittest.TestCase):
    def test_oracle_runner_mode_parsing_and_naming(self) -> None:
        self.assertEqual(parse_oracle_modes("0,1,2,3"), [0, 1, 2, 3])
        self.assertEqual(parse_oracle_modes("2, 0, 2"), [2, 0])
        with self.assertRaises(ValueError):
            parse_oracle_modes("4")
        self.assertEqual(make_variant_id("R0_rot_only", 0, single_mode_legacy_name=True), "R0_rot_only")
        self.assertEqual(make_variant_id("R0_rot_only", 2, single_mode_legacy_name=False), "R0_rot_only_m2")
        self.assertEqual(DIAGNOSTIC_ONLY_TAG, "[DIAGNOSTIC-ONLY]")
        self.assertEqual(sorted(ORACLE_MODE_LABELS.keys()), [0, 1, 2, 3])

    def test_s11_b3_task_matrix_exact_140_jobs_and_schedd_guards(self) -> None:
        self.assertIn("bigbird21.cern.ch", HARD_EXCLUDED_SCHEDDS)
        self.assertIn("bigbird20.cern.ch", HARD_EXCLUDED_SCHEDDS)
        self.assertEqual(REQUIRED_SCHEDD, "bigbird22.cern.ch")
        samples = json.loads((REPO_ROOT / "configs" / "mr_matrix_samples.json").read_text())
        tasks = build_s11_b3_tasks(
            samples,
            out_root=Path("/tmp/test_s11_b3"),
            frozen_code=Path("/tmp/test_s11_b3/frozen_code"),
            frozen_bin=Path("/tmp/test_s11_b3/frozen_bin"),
            calypso_source=Path("/tmp/mr_wt_diag_task8_oracle"),
            base_calypso_run=Path("/tmp/base/run"),
            overlay_calypso_run=Path("/tmp/ovl/run"),
            calypso_commit="deadbeef",
        )
        self.assertEqual(len(tasks), 140)
        n_110051 = sum(1 for t in tasks if t["dataset_id"] == "110051")
        n_110033 = sum(1 for t in tasks if t["dataset_id"] == "110033")
        self.assertEqual(n_110051, 120)
        self.assertEqual(n_110033, 20)
        # Check exact unique task IDs and non-overlapping event coverage
        self.assertEqual(len({t["task_id"] for t in tasks}), 140)
        self.assertEqual(sum(t["nevents"] for t in tasks if t["dataset_id"] == "110051" and t["arm_id"] == "R0_rot_only"), 20000)
        self.assertEqual(sum(t["nevents"] for t in tasks if t["dataset_id"] == "110033" and t["arm_id"] == "R7_all_stage09"), 10000)
        self.assertTrue(all(t["diagnostic_tag"] == "[DIAGNOSTIC-ONLY]" for t in tasks))

    def test_wafer18_naming_and_nonlinear_qop_folding(self) -> None:
        self.assertEqual(len(WAFER18_NAMES), 18)
        self.assertEqual(WAFER18_NAMES[0], "S1L0_s0")
        self.assertEqual(WAFER18_NAMES[6], "S2L0_s0")
        self.assertEqual(WAFER18_NAMES[7], "S2L0_s1")
        self.assertEqual(WAFER18_NAMES[17], "S3L2_s1")
        # Both eps=+1 (2x curvature) and eps=-3 (sign-flipped 2x curvature) fold to r_p = -0.5!
        self.assertAlmostEqual(rp_from_eps_qop(0.0), 0.0, places=12)
        self.assertAlmostEqual(rp_from_eps_qop(1.0), -0.5, places=12)
        self.assertAlmostEqual(rp_from_eps_qop(-3.0), -0.5, places=12)
        self.assertAlmostEqual(rp_from_eps_qop(-2.0), 0.0, places=12)

    def test_hist_merge_quantile_and_tail_fraction(self) -> None:
        h1 = {"xmin": -1.2, "xmax": 1.2, "nbins": 24, "counts": [0] * 24, "raw_entries": 10, "finite_entries": 10, "underflow": 2, "overflow": 1, "invalid": 0}
        h1["counts"][2] = 3   # [-1.0, -0.9) -> below -0.5
        h1["counts"][12] = 4  # [0.0, 0.1)
        h2 = {"xmin": -1.2, "xmax": 1.2, "nbins": 24, "counts": [0] * 24, "raw_entries": 10, "finite_entries": 10, "underflow": 0, "overflow": 0, "invalid": 0}
        h2["counts"][12] = 10
        m = merge_hist_dicts([h1, h2])
        self.assertEqual(m["finite_entries"], 20)
        # Underflow(2) + bin2(3) = 5 out of 20 below -0.5 -> 0.25 exact
        self.assertAlmostEqual(hist_tail_fraction(m, -0.5, below=True), 0.25, places=9)
        self.assertTrue(0.0 <= hist_quantile(m, 0.5) <= 0.1)

    def test_kinematic_1to1_matching_uniqueness(self) -> None:
        rng = np.random.default_rng(42)
        anom = rng.normal(loc=[2.5, 5.0, -500.0], scale=[0.3, 2.0, 200.0], size=(50, 3))
        ctrl = np.vstack([anom + rng.normal(scale=[0.02, 0.1, 10.0], size=(50, 3)), rng.normal(loc=[1.0, 50.0, 500.0], scale=[0.5, 5.0, 100.0], size=(100, 3))])
        ma, mc = match_anomalous_to_control(anom, ctrl, max_std_dist=1.0)
        self.assertEqual(len(ma), 50)
        self.assertEqual(len(set(mc.tolist())), 50)

    def test_5d_entropy_reweighting_eliminates_spurious_asymmetry(self) -> None:
        """Simulate softer mu+ vs harder mu- with purely charge-symmetric -3 GeV/p energy loss.

        Unweighted raw Delta_asym must show a spurious negative bias, whereas 5D entropy
        reweighting must pass |SMD| < 0.05 on all 5 covariates and recover Delta_asym == 0!
        """
        rng = np.random.default_rng(12345)
        n = 4000
        # Softer mu+ (median ~55 GeV) vs harder mu- (median ~85 GeV) + shifted spatial/angular means
        p_pos = np.exp(rng.normal(np.log(55.0), 0.55, size=n))
        p_neg = np.exp(rng.normal(np.log(85.0), 0.55, size=n))
        Xp = np.column_stack([np.log10(p_pos), rng.normal(2.0, 30.0, n), rng.normal(-3.0, 30.0, n), rng.normal(0.001, 0.004, n), rng.normal(-0.001, 0.004, n)])
        Xn = np.column_stack([np.log10(p_neg), rng.normal(-2.0, 30.0, n), rng.normal(3.0, 30.0, n), rng.normal(-0.001, 0.004, n), rng.normal(0.001, 0.004, n)])

        # Purely charge-symmetric physical energy loss: r_p = -3.0 / p + noise (true Delta_asym = 0!)
        res_pos = -3.0 / p_pos + rng.normal(0.0, 0.015, size=n)
        res_neg = -3.0 / p_neg + rng.normal(0.0, 0.015, size=n)

        raw = compute_charge_sym_asym(res_pos, np.ones(n), res_neg, np.ones(n), n_boot=100)
        self.assertLess(raw["delta_asym"], -0.005)  # spurious spectrum asymmetry!

        eb = fit_5d_entropy_reweighting(Xp, Xn)
        self.assertTrue(eb["balance_gate_passed"], f"SMD failed: {eb['smd_after']}")
        self.assertLess(eb["max_abs_smd_after"], 0.05)

        rew = compute_charge_sym_asym(
            res_pos[eb["mask_pos"]], eb["w_pos"],
            res_neg[eb["mask_neg"]], eb["w_neg"],
            n_boot=200,
        )
        # After 5D reweighting, Delta_asym must close to 0 within < 0.002 and Delta_sym must be negative!
        self.assertLess(abs(rew["delta_asym"]), 0.002)
        self.assertLess(rew["delta_sym"], -0.03)


if __name__ == "__main__":
    unittest.main()
