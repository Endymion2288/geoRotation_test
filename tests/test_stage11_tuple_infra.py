#!/usr/bin/env python3
"""Unit tests for Stage 11 Shared Compact-Tuple Infrastructure & S11-B0/B1/B2 Condor setup.

Covers:
  1. Stage 11 arm registry (15 core/control + 3 G_T4_mat = 18 arms), exact group frame
     homogeneity, fixed-covariance verification for U_134_fixedcov / R_134_fixedcov,
     and leave-one-out verification for U7_no_localtan / R7_no_localtan / R7_no_smooth.
  2. Strict disjoint file-level Calibration vs Validation splits across all 6 DSIDs
     (0 shared files / paths between Cal and Val) and exact event/job counts:
     S11-B0 = 1, S11-B1 = 122, S11-B2 = 320.
  3. Schedd ranking hard-excluding bigbird21.cern.ch AND bigbird20.cern.ch (Wave 4 isolation).
  4. C++ reducer (`stage11_tuple_reduce.cpp`) source & runtime verification:
     - MANDATORY RootSeedWriteTool bug guard (`t_p` / `t_pT` disabled & never read).
     - Exact 4 Blueprint §1.1 TTree schemas (`truth_particles`, `seeds_compact`,
       `tracks_compact`, `wafer18_states`) + 9-layer `test_pResolution` TH1 JSON.
     - End-to-end synthetic ROOT test running compiled `stage11_tuple_reduce_athena24`
       verifying Zstd output readability, poisoned `t_p`/`t_pT` immunity, `t_qop_GeVinv`
       1000x unit conversion, and exact Wave 4 count parity.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]

from configs.stage11_arm_configs import (  # noqa: E402
    ARM_ID_TO_INT,
    CORE15_ARM_IDS,
    INT_TO_ARM_ID,
    STAGE11_ARM_GROUPS,
    STAGE11_ARM_ORDER,
    TASK7_FACTORIAL_MAP,
    generate_stage11_matrix,
)
from scripts.submit_stage11_tuples import (  # noqa: E402
    HARD_EXCLUDED_SCHEDDS,
    build_batch_tasks,
    rank_stage11_schedds,
)


class TestStage11ArmRegistry(unittest.TestCase):
    def setUp(self) -> None:
        self.matrix = generate_stage11_matrix()
        self.arms = self.matrix["arms"]

    def test_exact_15_core_plus_3_mat_arms(self) -> None:
        self.assertEqual(len(CORE15_ARM_IDS), 15)
        self.assertEqual(len(STAGE11_ARM_ORDER), 18)
        self.assertEqual(set(self.arms.keys()), set(STAGE11_ARM_ORDER))
        self.assertEqual(len(ARM_ID_TO_INT), 18)
        self.assertEqual(len(INT_TO_ARM_ID), 18)
        for aid, idx in ARM_ID_TO_INT.items():
            self.assertEqual(INT_TO_ARM_ID[idx], aid)

    def test_group_frame_homogeneity_and_membership(self) -> None:
        expected_core_groups = {
            "G1_U_core": ("U0_baseline", "U1_smoothing", "U3_localtan", "U4_seedb"),
            "G2_U_comb": ("U_134_fixedcov", "U7_no_localtan", "U7_all_mr2"),
            "G3_R_core": ("R0_rot_only", "R1_smoothing", "R3_localtan", "R4_seedb"),
            "G4_R_comb": ("R_134_fixedcov", "R7_no_localtan", "R7_no_smooth", "R7_all_stage09"),
            "G_T4_mat": ("R7_all_stage09", "R7_eloss_off", "R7_ms_off", "R7_eloss_ms_off"),
        }
        for gname, members in expected_core_groups.items():
            self.assertEqual(STAGE11_ARM_GROUPS[gname], members)
        for gname, members in STAGE11_ARM_GROUPS.items():
            frames = {self.arms[a]["geometry_rotation"] for a in members}
            self.assertEqual(len(frames), 1, f"Mixed GeometryRotation in group {gname}")

    def test_fixed_covariance_and_leave_one_out_invariants(self) -> None:
        # U_134_fixedcov must keep exact U0_baseline covariance
        self.assertEqual(
            self.arms["U_134_fixedcov"]["seed_covariance"],
            self.arms["U0_baseline"]["seed_covariance"],
        )
        self.assertTrue(self.arms["U_134_fixedcov"]["faser_acts"]["IsolateCandidateSmoothing"])
        self.assertTrue(self.arms["U_134_fixedcov"]["faser_acts"]["UseLocalTangent"])
        self.assertAlmostEqual(self.arms["U_134_fixedcov"]["faser_acts"]["SeedBFieldTesla"], 0.473662)

        # R_134_fixedcov must keep exact R0_rot_only covariance
        self.assertEqual(
            self.arms["R_134_fixedcov"]["seed_covariance"],
            self.arms["R0_rot_only"]["seed_covariance"],
        )

        # Leave-one-out arms differ by exactly one boolean switch from U7/R7
        for base, loo, key in (
            ("U7_all_mr2", "U7_no_localtan", "UseLocalTangent"),
            ("R7_all_stage09", "R7_no_localtan", "UseLocalTangent"),
            ("R7_all_stage09", "R7_no_smooth", "IsolateCandidateSmoothing"),
            ("R7_all_stage09", "R7_eloss_off", "CkfEnergyLoss"),
            ("R7_all_stage09", "R7_ms_off", "CkfMultipleScattering"),
        ):
            f_base = dict(self.arms[base]["faser_acts"])
            f_loo = dict(self.arms[loo]["faser_acts"])
            self.assertTrue(f_base[key])
            self.assertFalse(f_loo[key])
            f_base[key] = False
            self.assertEqual(f_base, f_loo)
            self.assertEqual(self.arms[base]["seed_covariance"], self.arms[loo]["seed_covariance"])

        # Task 7 factorial arms all present
        for fid, aid in TASK7_FACTORIAL_MAP.items():
            self.assertIn(aid, self.arms, f"Missing Task 7 factorial arm {fid} -> {aid}")


class TestStage11SamplesAndBatching(unittest.TestCase):
    def setUp(self) -> None:
        self.samples = json.loads((REPO_ROOT / "configs" / "stage11_samples.json").read_text())

    def test_cal_val_zero_overlap_and_exact_splits(self) -> None:
        cal_keys: set[tuple[str, str]] = set()
        val_keys: set[tuple[str, str]] = set()
        cal_paths: set[str] = set()
        val_paths: set[str] = set()
        cal_events = 0
        val_events = 0
        for dsid, ds in self.samples["datasets"].items():
            for f in ds["files"]:
                key = (dsid, f["file_id"])
                if f["split"] == "cal":
                    cal_keys.add(key)
                    cal_paths.add(f["path"])
                    if dsid != "110038":
                        cal_events += int(f["nevents"])
                elif f["split"] == "val":
                    val_keys.add(key)
                    val_paths.add(f["path"])
                    if dsid != "110038":
                        val_events += int(f["nevents"])
                else:
                    self.fail(f"Unexpected split label {f['split']!r} in {key}")
        self.assertEqual(len(cal_keys & val_keys), 0, "Cal/Val file_id overlap detected")
        self.assertEqual(len(cal_paths & val_paths), 0, "Cal/Val path overlap detected")
        # Blueprint Task 2 exact totals across 5 stability datasets: 79k Cal / 101k Val
        self.assertEqual(cal_events, 79000)
        self.assertEqual(val_events, 101000)

    def test_exact_batch_job_counts_and_zero_entry_overlap(self) -> None:
        tmp = Path("/tmp/s11_ut_dummy")
        t_b0 = build_batch_tasks("b0", self.samples, results_root=tmp, frozen_code_dir=tmp, reduce_bin=tmp / "bin")
        t_b1 = build_batch_tasks("b1", self.samples, results_root=tmp, frozen_code_dir=tmp, reduce_bin=tmp / "bin")
        t_b2 = build_batch_tasks("b2", self.samples, results_root=tmp, frozen_code_dir=tmp, reduce_bin=tmp / "bin")
        self.assertEqual(len(t_b0), 1)
        self.assertEqual(len(t_b1), 122)
        self.assertEqual(len(t_b2), 320)

        # Verify unique task IDs and output paths across B1+B2
        all_tasks = t_b1 + t_b2
        self.assertEqual(len({t["task_id"] for t in all_tasks}), len(all_tasks))
        self.assertEqual(len({t["output_root"] for t in all_tasks}), len(all_tasks))

        # Verify zero (dataset, file_id, arm_group, source_entry) overlap
        seen_ranges: set[tuple[str, str, str, int, int]] = set()
        for t in all_tasks:
            key = (t["dataset_id"], t["file_id"], t["arm_group"], t["skip_events"], t["skip_events"] + t["nevents"])
            self.assertNotIn(key, seen_ranges)
            seen_ranges.add(key)

        # Verify wafer18 policy: 110051 & 110033 rotated groups ON (R0/R1/R7_no_smooth/R7), 110038 OFF, f00 [0,10k) muons ON
        for t in t_b2:
            if t["dataset_id"] in ("110051", "110033") and t["arm_group"] in ("G3_R_core", "G4_R_comb"):
                self.assertTrue(t["write_wafer18"])
            else:
                self.assertFalse(t["write_wafer18"])
        b1_w18 = [t for t in t_b1 if t["write_wafer18"]]
        # 100116 f00 (6) + 100117 f00 (4) + 100044 f00 [0,10k) (4 chunks * 3 groups with wafer18_arms = 12) = 22
        self.assertEqual(len(b1_w18), 22)

    def test_schedd_hard_exclusions(self) -> None:
        self.assertIn("bigbird21.cern.ch", HARD_EXCLUDED_SCHEDDS)
        self.assertIn("bigbird20.cern.ch", HARD_EXCLUDED_SCHEDDS)
        sample_out = "\n".join(
            [
                "bigbird20.cern.ch bigbird20.cern.ch 10 0 10055",
                "bigbird21.cern.ch bigbird21.cern.ch 5 0 10055",
                "bigbird22.cern.ch bigbird22.cern.ch 1100 100 10055",
                "bigbird16.cern.ch bigbird16.cern.ch 1200 500 10055",
                "bigbird101.cern.ch bigbird101.cern.ch 10 0 20373",
            ]
        )
        ranked = rank_stage11_schedds(sample_out)
        names = [r["name"] for r in ranked]
        self.assertNotIn("bigbird20.cern.ch", names)
        self.assertNotIn("bigbird21.cern.ch", names)
        self.assertNotIn("bigbird101.cern.ch", names)
        self.assertEqual(names[0], "bigbird22.cern.ch")


class TestStage11ReducerGuardAndSchema(unittest.TestCase):
    def test_cpp_bug_guard_never_enables_seed_t_p_or_t_pT(self) -> None:
        src = (REPO_ROOT / "analysis" / "stage11_tuple_reduce.cpp").read_text()
        self.assertIn('tr->GetBranchStatus("t_p")', src)
        self.assertIn('tr->GetBranchStatus("t_pT")', src)
        self.assertIn("BUG GUARD VIOLATION", src)
        # Ensure bindOpt("t_p", ...) is NOT called inside the seeds section
        seeds_section = src.split("B. Read seeds.root")[1].split("C. Read states.root")[0]
        self.assertNotRegex(seeds_section, r'bindOpt\(\s*"t_p"\s*,')
        self.assertNotRegex(seeds_section, r'bindOpt\(\s*"t_pT"\s*,')

    def test_compiled_reducer_synthetic_root_end_to_end(self) -> None:
        reducer_bin = Path(
            "/eos/home-x/xcheng/FASER/geoRotation_test_results/"
            "stage11_physics_tasks/00_shared_tuples/bin/stage11_tuple_reduce_athena24"
        )
        if not reducer_bin.is_file():
            self.skipTest(f"Reducer binary not yet compiled at {reducer_bin}")

        with tempfile.TemporaryDirectory(prefix="s11_ut_reduce_") as td:
            td_path = Path(td)
            # Generate synthetic summary/seeds/states ROOTs with POISONED seeds.root t_p/t_pT
            gen_script = td_path / "make_synth.C"
            gen_script.write_text(
                r"""
#include <TFile.h>
#include <TTree.h>
#include <vector>
#include <cstdint>
void make_synth(const char* dir) {
  std::string d(dir);
  // 1. summary.root (2 events, rotated frame A = (z_F, y_F, -x_F))
  {
    TFile f((d + "/R0_rot_only_summary.root").c_str(), "RECREATE");
    TTree tr("tree", "tree");
    UInt_t event_nr = 0;
    std::vector<uint64_t> siHitParticleId, majorityParticleId;
    std::vector<int> siHitParticleIsFiducial, t_charge;
    std::vector<double> siHitParticleP, siHitGloX, siHitGloY, siHitGloZ, rMax_hit;
    std::vector<unsigned int> siHitStation, seed_nr, nMeasurements, nOutliers, nHoles, NDF, nMajorityHits;
    std::vector<uint32_t> track_nr;
    std::vector<float> chi2Sum, t_p, surface_x, surface_y, surface_z, eLOC0_fit, eLOC1_fit, ePHI_fit, eTHETA_fit, eQOP_fit, err_eQOP_fit, pull_eQOP_fit;
    std::vector<bool> hasFittedParams;
    std::vector<std::vector<double>> measurementVolume, measurementLayer, measurementLocX;
    std::vector<std::vector<int>> measurementIndex;
    std::vector<std::vector<unsigned int>> measurementSensitive, measurementNumParticles;
    std::vector<std::vector<uint64_t>> measurementParticleId;

    tr.Branch("event_nr", &event_nr);
    tr.Branch("siHitParticleId", &siHitParticleId);
    tr.Branch("siHitParticleIsFiducial", &siHitParticleIsFiducial);
    tr.Branch("siHitParticleP", &siHitParticleP);
    tr.Branch("siHitStation", &siHitStation);
    tr.Branch("siHitGloX", &siHitGloX);
    tr.Branch("siHitGloY", &siHitGloY);
    tr.Branch("siHitGloZ", &siHitGloZ);
    tr.Branch("track_nr", &track_nr);
    tr.Branch("seed_nr", &seed_nr);
    tr.Branch("nMeasurements", &nMeasurements);
    tr.Branch("nOutliers", &nOutliers);
    tr.Branch("nHoles", &nHoles);
    tr.Branch("chi2Sum", &chi2Sum);
    tr.Branch("NDF", &NDF);
    tr.Branch("rMax_hit", &rMax_hit);
    tr.Branch("hasFittedParams", &hasFittedParams);
    tr.Branch("nMajorityHits", &nMajorityHits);
    tr.Branch("majorityParticleId", &majorityParticleId);
    tr.Branch("t_charge", &t_charge);
    tr.Branch("t_p", &t_p);
    tr.Branch("surface_x", &surface_x);
    tr.Branch("surface_y", &surface_y);
    tr.Branch("surface_z", &surface_z);
    tr.Branch("eLOC0_fit", &eLOC0_fit);
    tr.Branch("eLOC1_fit", &eLOC1_fit);
    tr.Branch("ePHI_fit", &ePHI_fit);
    tr.Branch("eTHETA_fit", &eTHETA_fit);
    tr.Branch("eQOP_fit", &eQOP_fit);
    tr.Branch("err_eQOP_fit", &err_eQOP_fit);
    tr.Branch("pull_eQOP_fit", &pull_eQOP_fit);
    tr.Branch("measurementVolume", &measurementVolume);
    tr.Branch("measurementLayer", &measurementLayer);
    tr.Branch("measurementIndex", &measurementIndex);
    tr.Branch("measurementSensitive", &measurementSensitive);
    tr.Branch("measurementLocX", &measurementLocX);
    tr.Branch("measurementParticleId", &measurementParticleId);
    tr.Branch("measurementNumParticles", &measurementNumParticles);

    for (int ev = 0; ev < 2; ++ev) {
      event_nr = 777; // Deliberately repeated event_nr to test collision-proof EventKey!
      siHitParticleId = {1000001ULL};
      siHitParticleIsFiducial = {1};
      siHitParticleP = {100000.0}; // 100 GeV in MeV
      siHitStation = {1};
      siHitGloX = {47.4}; siHitGloY = {10.0}; siHitGloZ = {-5.0};
      track_nr = {0}; seed_nr = {0}; nMeasurements = {15}; nOutliers = {0}; nHoles = {0};
      chi2Sum = {14.0f}; NDF = {10}; rMax_hit = {12.0}; hasFittedParams = {true};
      nMajorityHits = {14}; majorityParticleId = {1000001ULL};
      t_charge = {1}; t_p = {100.0f};
      surface_x = {6.0f}; surface_y = {0.0f}; surface_z = {0.0f};
      eLOC0_fit = {10.0f}; eLOC1_fit = {5.0f}; ePHI_fit = {0.001f}; eTHETA_fit = {1.5707963f};
      eQOP_fit = {0.01f}; err_eQOP_fit = {0.001f}; pull_eQOP_fit = {0.0f};
      measurementVolume = {{25.0, 27.0}};
      measurementLayer = {{2.0, 2.0}};
      measurementIndex = {{10, 20}};
      measurementSensitive = {{1, 2}};
      measurementLocX = {{0.1, 0.2}};
      measurementParticleId = {{1000001ULL, static_cast<uint64_t>(-9)}}; // 1 good + 1 noise (-9 wrap!)
      measurementNumParticles = {{1, 0}};
      tr.Fill();
    }
    tr.Write();
    f.Close();
  }
  // 2. seeds.root with POISONED t_p = 999999 and t_pT = 888888 (must be ignored!)
  {
    TFile f((d + "/R0_rot_only_seeds.root").c_str(), "RECREATE");
    TTree tr("tree", "tree");
    UInt_t event_number = 777;
    Double_t targetZPosition = 6.0;
    std::vector<uint64_t> truth_barcode = {1ULL}, majorityParticleId = {1ULL};
    std::vector<int> truth_pdg = {-13}, seedIndex = {0};
    std::vector<float> truth_p = {100000.0f}, truth_px = {100000.0f}, truth_py = {0.0f}, truth_pz = {0.0f};
    std::vector<float> truth_prod_x = {-3990.0f}, truth_prod_y = {0.0f}, truth_prod_z = {0.0f};
    std::vector<double> truth_st1_x = {47.4}, truth_st1_y = {10.0}, truth_st1_z = {-5.0};
    std::vector<double> truth_st1_px = {100000.0}, truth_st1_py = {100.0}, truth_st1_pz = {-200.0};
    std::vector<double> truth_st2_x = {1237.4}, truth_st2_y = {12.0}, truth_st2_z = {-5.0};
    std::vector<double> truth_st3_x = {2427.4}, truth_st3_y = {16.0}, truth_st3_z = {-5.0};
    std::vector<unsigned int> nSegments = {3}, nClusters = {18}, nMeasurements = {18};
    std::vector<int> FakepositionIndex = {0,0,0};
    std::vector<double> Fakeposition_x = {47.4, 1237.4, 2427.4}; // active x = z_F
    std::vector<double> FakePosition_y = {0.0, 2.0, 8.0};        // active y = y_F
    std::vector<double> FakePosition_z = {0.0, 0.0, 0.0};        // active z = -x_F
    std::vector<int> clusterIndex = {0}, clusterStation = {1}, clusterLayer = {0}, clusterPhi_module = {0}, clusterEta_module = {0}, clusterSide = {0};
    std::vector<double> clusterLocX = {0.1}, nMajorityHits = {18.0}, t_truthHitRatio = {1.0};
    std::vector<float> track_loc0 = {0.0f}, track_loc1 = {0.0f}, track_phi = {0.0f}, track_theta = {1.5707963f}, track_QoverP = {0.01f}, track_charge = {1.0f};
    std::vector<float> t_loc0 = {0.0f}, t_loc1 = {0.0f}, t_phi = {0.0f}, t_theta = {1.5707963f}, t_QoverP = {0.01f}, t_charge = {1.0f};
    std::vector<float> t_p = {999999.0f, 999999.0f, 999999.0f}; // POISONED!
    std::vector<float> t_pT = {888888.0f, 888888.0f};            // POISONED!

    tr.Branch("event_number", &event_number);
    tr.Branch("targetZPosition", &targetZPosition);
    tr.Branch("truth_barcode", &truth_barcode);
    tr.Branch("truth_pdg", &truth_pdg);
    tr.Branch("truth_p", &truth_p);
    tr.Branch("truth_px", &truth_px);
    tr.Branch("truth_py", &truth_py);
    tr.Branch("truth_pz", &truth_pz);
    tr.Branch("truth_prod_x", &truth_prod_x);
    tr.Branch("truth_prod_y", &truth_prod_y);
    tr.Branch("truth_prod_z", &truth_prod_z);
    tr.Branch("truth_st1_x", &truth_st1_x);
    tr.Branch("truth_st1_y", &truth_st1_y);
    tr.Branch("truth_st1_z", &truth_st1_z);
    tr.Branch("truth_st1_px", &truth_st1_px);
    tr.Branch("truth_st1_py", &truth_st1_py);
    tr.Branch("truth_st1_pz", &truth_st1_pz);
    tr.Branch("truth_st2_x", &truth_st2_x);
    tr.Branch("truth_st2_y", &truth_st2_y);
    tr.Branch("truth_st2_z", &truth_st2_z);
    tr.Branch("truth_st3_x", &truth_st3_x);
    tr.Branch("truth_st3_y", &truth_st3_y);
    tr.Branch("truth_st3_z", &truth_st3_z);
    tr.Branch("seedIndex", &seedIndex);
    tr.Branch("nSegments", &nSegments);
    tr.Branch("nClusters", &nClusters);
    tr.Branch("nMeasurements", &nMeasurements);
    tr.Branch("FakepositionIndex", &FakepositionIndex);
    tr.Branch("Fakeposition_x", &Fakeposition_x);
    tr.Branch("FakePosition_y", &FakePosition_y);
    tr.Branch("FakePosition_z", &FakePosition_z);
    tr.Branch("clusterIndex", &clusterIndex);
    tr.Branch("clusterStation", &clusterStation);
    tr.Branch("clusterLayer", &clusterLayer);
    tr.Branch("clusterPhi_module", &clusterPhi_module);
    tr.Branch("clusterEta_module", &clusterEta_module);
    tr.Branch("clusterSide", &clusterSide);
    tr.Branch("clusterLocX", &clusterLocX);
    tr.Branch("nMajorityHits", &nMajorityHits);
    tr.Branch("majorityParticleId", &majorityParticleId);
    tr.Branch("t_truthHitRatio", &t_truthHitRatio);
    tr.Branch("track_loc0", &track_loc0);
    tr.Branch("track_loc1", &track_loc1);
    tr.Branch("track_phi", &track_phi);
    tr.Branch("track_theta", &track_theta);
    tr.Branch("track_QoverP", &track_QoverP);
    tr.Branch("track_charge", &track_charge);
    tr.Branch("t_loc0", &t_loc0);
    tr.Branch("t_loc1", &t_loc1);
    tr.Branch("t_phi", &t_phi);
    tr.Branch("t_theta", &t_theta);
    tr.Branch("t_QoverP", &t_QoverP);
    tr.Branch("t_charge", &t_charge);
    tr.Branch("t_p", &t_p);
    tr.Branch("t_pT", &t_pT);
    tr.Fill();
    tr.Fill();
    tr.Write();
    f.Close();
  }
  // 3. states.root (2 tracks = 1 per event; reversed order S2 -> S1 to test forward sorting!)
  {
    TFile f((d + "/R0_rot_only_states.root").c_str(), "RECREATE");
    TTree tr("tree", "tree");
    UInt_t event_nr = 777, track_nr = 0;
    double chi2Sum = 14.0, rMax_smt = 12.0;
    unsigned int NDF = 10;
    int majorityParticleId = 1;
    std::vector<int> volume_id = {27, 25}, layer_id = {2, 2}, station = {2, 1}, layer = {0, 0}, side = {1, 0}, index_hit = {20, 10};
    std::vector<float> l_x_hit = {0.2f, 0.1f}, g_x_hit = {1205.9f, 15.9f}, g_z_hit = {-5.0f, -5.0f};
    std::vector<float> res_x_hit = {0.01f, 0.005f}, pull_x_hit = {0.4f, 0.2f}, t_eLOC0 = {0.15f, 0.1f};
    std::vector<float> t_eQOP = {1e-5f, 1e-5f}; // 1/MeV -> must become 0.01 1/GeV!
    std::vector<bool> predicted = {true, true}, filtered = {true, true}, smoothed = {true, true};
    std::vector<float> eQOP_prt = {0.01f, 0.01f}, eQOP_flt = {0.01f, 0.01f}, eQOP_smt = {0.01f, 0.01f};
    std::vector<float> eLOC0_prt = {0.1f, 0.1f}, eLOC0_flt = {0.1f, 0.1f}, eLOC0_smt = {0.1f, 0.1f};
    std::vector<float> ePHI_prt = {0.0f, 0.0f}, ePHI_flt = {0.0f, 0.0f}, ePHI_smt = {0.0f, 0.0f};
    std::vector<float> eTHETA_prt = {1.57f, 1.57f}, eTHETA_flt = {1.57f, 1.57f}, eTHETA_smt = {1.57f, 1.57f};
    std::vector<float> err_eQOP_prt = {1e-3f, 1e-3f}, err_eQOP_flt = {1e-3f, 1e-3f}, err_eQOP_smt = {1e-3f, 1e-3f};

    tr.Branch("event_nr", &event_nr);
    tr.Branch("track_nr", &track_nr);
    tr.Branch("chi2Sum", &chi2Sum);
    tr.Branch("NDF", &NDF);
    tr.Branch("rMax_smt", &rMax_smt);
    tr.Branch("majorityParticleId", &majorityParticleId);
    tr.Branch("volume_id", &volume_id);
    tr.Branch("layer_id", &layer_id);
    tr.Branch("station", &station);
    tr.Branch("layer", &layer);
    tr.Branch("side", &side);
    tr.Branch("index_hit", &index_hit);
    tr.Branch("l_x_hit", &l_x_hit);
    tr.Branch("g_x_hit", &g_x_hit);
    tr.Branch("g_z_hit", &g_z_hit);
    tr.Branch("res_x_hit", &res_x_hit);
    tr.Branch("pull_x_hit", &pull_x_hit);
    tr.Branch("t_eLOC0", &t_eLOC0);
    tr.Branch("t_eQOP", &t_eQOP);
    tr.Branch("predicted", &predicted);
    tr.Branch("filtered", &filtered);
    tr.Branch("smoothed", &smoothed);
    tr.Branch("eQOP_prt", &eQOP_prt);
    tr.Branch("eQOP_flt", &eQOP_flt);
    tr.Branch("eQOP_smt", &eQOP_smt);
    tr.Branch("eLOC0_prt", &eLOC0_prt);
    tr.Branch("eLOC0_flt", &eLOC0_flt);
    tr.Branch("eLOC0_smt", &eLOC0_smt);
    tr.Branch("ePHI_prt", &ePHI_prt);
    tr.Branch("ePHI_flt", &ePHI_flt);
    tr.Branch("ePHI_smt", &ePHI_smt);
    tr.Branch("eTHETA_prt", &eTHETA_prt);
    tr.Branch("eTHETA_flt", &eTHETA_flt);
    tr.Branch("eTHETA_smt", &eTHETA_smt);
    tr.Branch("err_eQOP_prt", &err_eQOP_prt);
    tr.Branch("err_eQOP_flt", &err_eQOP_flt);
    tr.Branch("err_eQOP_smt", &err_eQOP_smt);
    tr.Fill();
    tr.Fill();
    tr.Write();
    f.Close();
  }
}
"""
            )
            # Run ROOT macro and compiled reducer inside Athena 24.0.41 environment
            out_root = td_path / "compact.root"
            out_json = td_path / "pRes9layer.json"
            disc_tsv = td_path / "truth_disc.tsv"
            disc_tsv.write_text(
                "entry\traw_bc\tcan_bc\tpdg\tvx\tvy\tvz\tp\tpx\tpy\tpz\n"
                "0\t1\t1\t-13\t0\t0\t-3990\t100.0\t0\t0\t100.0\n"
                "0\t1000001\t1\t-13\t0\t0\t-2100\t96.5\t0\t0\t96.5\n"
                "1\t1\t1\t-13\t0\t0\t-3990\t100.0\t0\t0\t100.0\n"
            )
            cmd = f"""
set -euo pipefail
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
mkdir -p "{td_path}/env" && cd "{td_path}/env"
set +eu
source "${{ATLAS_LOCAL_ROOT_BASE}}/user/atlasLocalSetup.sh" --quiet > /dev/null 2>&1
source "${{AtlasSetup}}/scripts/asetup.sh" --input=/eos/home-x/xcheng/FASER/calypso/asetup.faser Athena,24.0.41 > /dev/null 2>&1
set -eu
root -l -b -q '{gen_script}("{td_path}")' > /dev/null
"{reducer_bin}" \
  --reco-dir "{td_path}" \
  --output-root "{out_root}" \
  --output-json "{out_json}" \
  --dataset-id 100116 --dataset-int 100116 \
  --file-id 100116_f00 --file-idx 0 --split cal \
  --arm-group G3_R_core --arm-ids R0_rot_only --arm-ints 7 \
  --skip-events 0 --expected-events 2 \
  --geometry-rotation 1 --write-wafer18 1 \
  --truth-disc-tsv "{disc_tsv}"
"""
            subprocess.run(["bash", "-c", cmd], check=True)
            self.assertTrue(out_root.is_file() and out_root.stat().st_size > 0)
            self.assertTrue(out_json.is_file() and out_json.stat().st_size > 0)

            summary = json.loads(out_json.read_text())
            self.assertEqual(summary["status"], "ok")
            self.assertTrue(summary["seed_bug_guard_t_p_disabled"])
            self.assertEqual(summary["truth_particles_rows"], 2)
            self.assertEqual(summary["seeds_compact_rows"], 2)
            self.assertEqual(summary["tracks_compact_rows"], 2)
            self.assertEqual(summary["wafer18_states_rows"], 2)
            c = summary["arms"]["R0_rot_only"]["counts"]
            self.assertEqual(c["n_fid_total"], 2)
            self.assertEqual(c["n_fid_reco"], 2)
            self.assertEqual(c["charge_misid"], 0)
            h = summary["arms"]["R0_rot_only"]["states_9layer"]["histograms"]["S2L0_smt"]
            self.assertEqual(h["finite_entries"], 2)

            # Inspect compact ROOT with uproot to verify all 4 schemas & poisoned t_p immunity
            import uproot

            with uproot.open(out_root) as f:
                keys = {k.split(";")[0] for k in f.keys()}
                for req in ("truth_particles", "seeds_compact", "tracks_compact", "wafer18_states", "stage11_schema_json"):
                    self.assertIn(req, keys)

                tp = f["truth_particles"].arrays(library="np")
                self.assertEqual(list(tp["source_entry"]), [0, 1])
                self.assertAlmostEqual(float(tp["p_disc_st1"][0]), 96.5, places=3)
                self.assertAlmostEqual(float(tp["p_disc_st1"][1]), 100.0, places=3)
                self.assertAlmostEqual(float(tp["vtx_z_F"][0]), -3990.0, places=2)

                sc = f["seeds_compact"].arrays(library="np")
                # Poisoned t_p=999999 MUST NOT leak; must equal 1/|0.01| = 100.0 GeV!
                self.assertAlmostEqual(float(sc["t_p_extrap"][0]), 100.0, places=3)
                self.assertTrue(math.isfinite(float(sc["r_taubin_mm"][0])) and float(sc["r_taubin_mm"][0]) > 1.0e5)
                self.assertEqual(int(sc["is_pure_3st"][0]), 1)

                tk = f["tracks_compact"].arrays(library="np")
                # 1 wrong hit in S2 from -9 wrapped noise cluster
                self.assertEqual(int(tk["n_wrong_hits_all"][0]), 1)
                self.assertEqual(int(tk["n_wrong_hits_s2"][0]), 1)
                self.assertEqual(int(tk["n_wrong_hits_s1"][0]), 0)

                w18 = f["wafer18_states"].arrays(library="np")
                # Verify forward z_F sort: station 1 comes BEFORE station 2
                self.assertEqual(list(w18["station"][0]), [1, 2])
                # Verify t_eQOP (1e-5 1/MeV) converted to 0.01 1/GeV
                self.assertAlmostEqual(float(w18["t_qop_GeVinv"][0][0]), 0.01, places=5)
                self.assertEqual(list(w18["is_wrong_hit"][0]), [0, 1])


if __name__ == "__main__":
    unittest.main()
