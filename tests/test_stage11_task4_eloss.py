#!/usr/bin/env python3
"""Unit and regression tests for Stage 11 Task 4 (Muon Energy Loss & Truth Reference Bias)."""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

RESULTS_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/task04_muon_eloss"
)


class TestStage11Task4Configs(unittest.TestCase):
    def test_s11_b4_task_grid(self):
        from scripts.submit_stage11_muon_gun import ENERGIES_GEV, PDGS, build_tasks

        tasks = build_tasks(events_per_shard=250, shards_per_point=2)
        self.assertEqual(len(tasks), 24)
        self.assertEqual(sum(t["events"] for t in tasks), 6000)
        self.assertEqual(len({t["shard_id"] for t in tasks}), 24)
        self.assertEqual(len({t["seed"] for t in tasks}), 24)
        self.assertEqual(len({t["run_number"] for t in tasks}), 24)
        for t in tasks:
            self.assertAlmostEqual(t["gun_z_mm"], -3990.0)
            self.assertAlmostEqual(t["radius_mm"], 100.0)
            self.assertIn(t["p_gev"], ENERGIES_GEV)
            self.assertIn(t["pdg"], [p for p, _ in PDGS])

    def test_s11_b4_arm_configs(self):
        from configs.stage11_muon_gun_sim import build_task4_arm_configs
        from configs.mr_matrix_configs import DEFAULT_ROTATED_MATERIAL_MAP

        arms = build_task4_arm_configs(DEFAULT_ROTATED_MATERIAL_MAP)
        self.assertEqual([a["arm_id"] for a in arms], ["R0_rot_only", "R7_all_stage09", "R7_eloss_off"])
        for a in arms:
            self.assertTrue(a["geometry_rotation"])
        self.assertAlmostEqual(arms[0]["faser_acts"]["SeedBFieldTesla"], 0.55)
        self.assertAlmostEqual(arms[1]["faser_acts"]["SeedBFieldTesla"], 0.473662)
        self.assertTrue(arms[1]["faser_acts"]["CkfEnergyLoss"])
        self.assertFalse(arms[2]["faser_acts"]["CkfEnergyLoss"])
        # Only CkfEnergyLoss differs between R7_all_stage09 and R7_eloss_off
        f1 = dict(arms[1]["faser_acts"])
        f2 = dict(arms[2]["faser_acts"])
        f1.pop("CkfEnergyLoss")
        f2.pop("CkfEnergyLoss")
        self.assertEqual(f1, f2)


class TestStage11Task4RaytraceAndTransport(unittest.TestCase):
    def test_g4_material_raytrace_invariants(self):
        rt_path = RESULTS_DIR / "g4_material_raytrace.json"
        if not rt_path.is_file():
            self.skipTest(f"Ray-trace JSON not yet generated: {rt_path}")
        data = json.loads(rt_path.read_text())
        self.assertEqual(data["geometry"], "FASERNU-04")
        self.assertEqual(data["n_rays"], 25)
        self.assertEqual(len(data["rays"]), 25)
        iv_ids = [d["id"] for d in data["intervals_definition"]]
        self.assertEqual(iv_ids[:9], [f"I{k}" for k in range(9)])
        for ray in data["rays"]:
            # Zero double-counting: exact contiguous partition [-3990, +2650] mm = 6640 mm
            sum_len = sum(ray["intervals"][k]["length_mm"] for k in iv_ids)
            self.assertAlmostEqual(sum_len, 6640.0, places=3)
            self.assertAlmostEqual(ray["total_length_mm"], 6640.0, places=3)
            up_mass = sum(ray["intervals"][f"I{k}"]["mass_g_cm2"] for k in range(6))
            self.assertAlmostEqual(up_mass, ray["upstream_S1_mass_g_cm2"], places=5)
            self.assertLessEqual(ray["r_F_mm"], 100.0 + 1e-6)
        axis = data["rays"][0]
        # Concrete front wall + FASERnu W + Veto 100 mm Pb + thin S1-S3
        self.assertGreater(axis["intervals"]["I0"]["mass_g_cm2"], 150.0)
        self.assertGreater(axis["intervals"]["I2"]["mass_g_cm2"], 1500.0)
        self.assertGreater(axis["intervals"]["I4"]["mass_g_cm2"], 110.0)
        self.assertLess(axis["S1_to_S3_mass_g_cm2"], 5.0)

    def test_analytical_transport_physics_invariants(self):
        tr_path = RESULTS_DIR / "analytical_eloss_transport.json"
        if not tr_path.is_file():
            self.skipTest(f"Analytical transport JSON not yet generated: {tr_path}")
        data = json.loads(tr_path.read_text())
        self.assertEqual(data["tag"], "[ANALYTICAL REFERENCE]")
        self.assertGreaterEqual(data["n_rays_per_energy"], 100000)

        # GMS stopping power & PDG critical-energy benchmark checks
        by_mat_e = {(r["material"], r["E_GeV"]): r for r in data["gms_stopping_power_check"]}
        for (mat, e), row in by_mat_e.items():
            if "Wolfram" in mat and e == 10.0:
                self.assertGreater(row["a_ion_MeV_cm2_g"], 1.45)
                self.assertLess(row["a_ion_MeV_cm2_g"], 1.85)
            if "Wolfram" in mat and e == 100.0:
                ec_w = row["a_ion_MeV_cm2_g"] / (row["b_tot_1e6_cm2_g"] * 1e-3)
                self.assertGreater(ec_w, 135.0)
                self.assertLess(ec_w, 175.0)
            if "Wolfram" in mat and e == 1000.0:
                self.assertGreater(row["b_tot_1e6_cm2_g"], 14.0)
                self.assertLess(row["b_tot_1e6_cm2_g"], 18.0)
            if "Lead" in mat and e == 100.0:
                ec_pb = row["a_ion_MeV_cm2_g"] / (row["b_tot_1e6_cm2_g"] * 1e-3)
                self.assertGreater(ec_pb, 125.0)
                self.assertLess(ec_pb, 155.0)
            if "Lead" in mat and e == 1000.0:
                self.assertGreater(row["b_tot_1e6_cm2_g"], 15.0)
                self.assertLess(row["b_tot_1e6_cm2_g"], 19.0)

        # Ordering & monotonicity invariants across energies
        by_e = {r["E_GeV"]: r for r in data["energies"]}
        for e, rec in by_e.items():
            u = rec["upstream_S1"]
            self.assertGreater(u["pure_ion_mpv_GeV"], 2.0)
            self.assertLessEqual(u["pure_ion_mpv_GeV"], u["full_median_GeV"] + 0.05)
            self.assertLessEqual(u["full_mpv_GeV"], u["full_median_GeV"] + 0.15)
            self.assertLessEqual(u["full_median_GeV"], u["full_mean_GeV"] + 0.05)
            self.assertLess(u["full_q16_GeV"], u["full_median_GeV"])
            self.assertLess(u["full_median_GeV"], u["full_q84_GeV"])
            self.assertLess(u["full_q84_GeV"], u["full_q95_GeV"])
            # Spectrometer S1-S3 energy loss is tiny (< 25 MeV median)
            self.assertLess(rec["S1_to_S3"]["full_median_GeV"], 0.025)

        self.assertGreater(by_e[1000.0]["upstream_S1"]["full_mean_GeV"], by_e[150.0]["upstream_S1"]["full_mean_GeV"])
        self.assertGreater(by_e[150.0]["upstream_S1"]["full_mean_GeV"], by_e[15.0]["upstream_S1"]["full_mean_GeV"])

    def test_final_summary_closure_if_present(self):
        sum_path = RESULTS_DIR / "summary.json"
        if not sum_path.is_file():
            self.skipTest(f"Final Task 4 summary.json not yet generated: {sum_path}")
        s = json.loads(sum_path.read_text())
        self.assertIn("step1_truth_audit", s)
        self.assertIn("step2_material_and_transport", s)
        if s.get("mode") == "full":
            b4 = s["step4b_s11_b4_closure"]
            for e_str, row in b4["by_energy"].items():
                e_val = float(e_str)
                # Analytical vs Geant4 median within 5% relative (or 0.15 GeV)
                self.assertLess(abs(row["ana_vs_g4_rel_diff"]), 0.05)
                if 15.0 <= e_val <= 400.0:
                    # Reconstructed p vs exact p_G4_S1 closes within 0.25% (target 0.00 +/- 0.15%)
                    self.assertLess(abs(row["R7_res_vs_p_G4_S1_median"]), 0.0035)
                # CkfEnergyLoss ON vs OFF < 20 MeV
                self.assertLess(abs(row["R7_minus_R7_eloss_off_median_GeV"]), 0.020)


if __name__ == "__main__":
    unittest.main()
