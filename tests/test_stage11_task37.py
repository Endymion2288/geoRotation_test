#!/usr/bin/env python3
"""Unit tests for Stage 11 Tasks 3 & 7 (stage11_paired_bootstrap, task3_tangent_charge, task7_factorial_ablation)."""

from __future__ import annotations

import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import unittest

import numpy as np
from scipy.stats import binomtest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.task3_tangent_charge import (  # noqa: E402
    DEFAULT_BFIELD_ROOT,
    DEFAULT_BOOTSTRAP_BIN,
    analytical_chord_bias_mrad,
    analytical_fringe_residual_mrad,
    apply_symmetric_event_exclusion,
    audit_origin_z_identity,
    compute_analytical_field_integrals,
    compute_seed_direction_closure,
    compute_track_charge_and_dp_profiles,
    load_skipped_extreme_events,
    run_cpp_paired_bootstrap,
    setup_faser_style,
)
from analysis.task7_factorial_ablation import (  # noqa: E402
    FACTORIAL_ORDER,
    extract_same_track_arrays,
    merge_pres9layer_jsons,
)
from configs.stage11_arm_configs import generate_stage11_matrix  # noqa: E402


class TestStage11PairedBootstrapCpp(unittest.TestCase):
    """Verify C++17 OpenMP stage11_paired_bootstrap invariants, exact stats, and speed."""

    def test_binary_exists(self) -> None:
        self.assertTrue(DEFAULT_BOOTSTRAP_BIN.is_file(), f"Missing binary: {DEFAULT_BOOTSTRAP_BIN}")

    def test_candidate_selection_purity_grid_5way_and_deadband(self) -> None:
        # 5 events:
        #   ev0: fid bc=101 (q=+1, p=100) -> A has 2 competing tracks (check tie-break!), B has exact same hit hash (C1)
        #   ev1: fid bc=102 (q=-1, p=100) -> A & B both match, diff hit hash (C2), B improves |r| by 0.04 (>0.005)
        #   ev2: fid bc=103 (q=+1, p=100) -> A matches (pur=0.80), B missing (C3 Lost); at pur=0.90 becomes C5!
        #   ev3: fid bc=104 (q=-1, p=100) -> A missing, B matches with wrong charge q=+1 (C4 Gained, misID)
        #   ev4: DP pair bc=201 (q=+1, p=80) & bc=202 (q=-1, p=90) -> A: double-flip swap (q=-1, +1), B: correct OS (+1, -1)
        truth = {
            "file_id": np.array(["f0"] * 6, dtype=object),
            "source_entry": np.array([0, 1, 2, 3, 4, 4], dtype=np.int64),
            "barcode": np.array([101, 102, 103, 104, 201, 202], dtype=np.uint64),
            "pdg": np.array([-13, 13, -13, 13, -11, 11], dtype=np.int32),
            "charge": np.array([+1, -1, +1, -1, +1, -1], dtype=np.int32),
            "is_fiducial": np.array([True] * 6, dtype=bool),
            "p_prod": np.array([100.0, 100.0, 100.0, 100.0, 80.0, 90.0], dtype=np.float64),
        }
        # Arm A tracks (include tie-breaker duplicate on ev0: track 10 has fewer hits than track 11; track 12 ties hits & pur, worse chi2)
        tracks_a = {
            "file_id": np.array(["f0"] * 7, dtype=object),
            "source_entry": np.array([0, 0, 0, 1, 2, 4, 4], dtype=np.int64),
            "track_nr": np.array([10, 11, 12, 0, 0, 0, 1], dtype=np.int32),
            "n_maj_hits": np.array([14, 16, 16, 16, 15, 16, 16], dtype=np.int32),
            "purity": np.array([0.95, 0.90, 0.90, 0.95, 0.80, 0.95, 0.95], dtype=np.float64),
            "chi2_ndof": np.array([1.0, 1.5, 2.0, 1.2, 1.4, 1.1, 1.1], dtype=np.float64),
            "has_fit": np.ones(7, dtype=np.int32),
            "is_good95": np.ones(7, dtype=np.int32),
            "maj_bc": np.array([101, 101, 101, 102, 103, 201, 202], dtype=np.uint64),
            "hit_hash64": np.array([999, 1001, 998, 2001, 3001, 4001, 4002], dtype=np.uint64),
            "q_reco": np.array([+1, +1, +1, -1, +1, -1, +1], dtype=np.int32),  # ev4: BOTH flipped (double-flip swap!)
            "p_reco": np.array([50.0, 100.005, 50.0, 95.0, 100.0, 75.0, 85.0], dtype=np.float64),
            "qop_fit": np.array([0.02, 0.01, 0.02, -1/95.0, 0.01, -1/75.0, 1/85.0], dtype=np.float64),
        }
        tracks_b = {
            "file_id": np.array(["f0"] * 5, dtype=object),
            "source_entry": np.array([0, 1, 3, 4, 4], dtype=np.int64),
            "track_nr": np.array([0, 0, 0, 0, 1], dtype=np.int32),
            "n_maj_hits": np.array([16, 16, 15, 16, 16], dtype=np.int32),
            "purity": np.array([0.90, 0.95, 0.85, 0.95, 0.95], dtype=np.float64),
            "chi2_ndof": np.array([1.5, 1.1, 1.3, 1.0, 1.0], dtype=np.float64),
            "has_fit": np.ones(5, dtype=np.int32),
            "is_good95": np.ones(5, dtype=np.int32),
            "maj_bc": np.array([101, 102, 104, 201, 202], dtype=np.uint64),
            "hit_hash64": np.array([1001, 2002, 3999, 4001, 4002], dtype=np.uint64),
            "q_reco": np.array([+1, -1, +1, +1, -1], dtype=np.int32),  # ev3 wrong charge (+1 vs -1), ev4 correct OS!
            "p_reco": np.array([100.005, 99.0, 98.0, 80.0, 90.0], dtype=np.float64),
            "qop_fit": np.array([0.01, -1/99.0, 1/98.0, 1/80.0, -1/90.0], dtype=np.float64),
        }

        res = run_cpp_paired_bootstrap(
            truth, tracks_a, tracks_b, "ArmA", "ArmB",
            purity_grid=(0.50, 0.70, 0.90),
            n_bootstrap=500,
            threads=4,
        )
        self.assertEqual(res["meta"]["n_fingerprint_mismatches"], 0)

        # At purity 0.70: ev0=C1, ev1=C2, ev2=C3(Lost), ev3=C4(Gained), ev4(201,202)=C1,C1 -> C1=3, C2=1, C3=1, C4=1, C5=0
        r70 = res["by_purity"]["0.70"]
        t5 = r70["taxonomy_5way"]
        self.assertTrue(t5["sum_check_ok"])
        self.assertEqual((t5["C1_same_hit"], t5["C2_diff_hit"], t5["C3_lost"], t5["C4_gained"], t5["C5_neither"]), (3, 1, 1, 1, 0))
        self.assertEqual(t5["N_fid"], 6)

        # Check Arm A duplicates on ev0 (2 losing duplicates)
        self.assertEqual(r70["arm_a"]["n_duplicate"], 2)
        self.assertEqual(r70["arm_a"]["n_primary"], 5)

        # Check Dark Photon double-flip swap in Arm A (1/1 OS event is a true swap!) vs 0/1 in Arm B
        self.assertEqual(r70["arm_a"]["dp_pair"]["n_events_os_fid"], 1)
        self.assertEqual(r70["arm_a"]["dp_pair"]["n_events_os"], 1)
        self.assertEqual(r70["arm_a"]["dp_pair"]["n_events_swap"], 1)
        self.assertEqual(r70["arm_b"]["dp_pair"]["n_events_os"], 1)
        self.assertEqual(r70["arm_b"]["dp_pair"]["n_events_swap"], 0)

        # Check 2x3 unconditional charge confusion sum == N_fid
        for side in ("arm_a", "arm_b"):
            m23 = r70[side]["charge_2x3_uncond"]
            tot_q = sum(m23["true_pos"].values()) + sum(m23["true_neg"].values())
            self.assertEqual(tot_q, 6)

        # At purity 0.90: ev2 (pur=0.80) and ev3 (pur=0.85) drop to C5 -> C1=3, C2=1, C3=0, C4=0, C5=2
        t5_90 = res["by_purity"]["0.90"]["taxonomy_5way"]
        self.assertEqual((t5_90["C1_same_hit"], t5_90["C2_diff_hit"], t5_90["C3_lost"], t5_90["C4_gained"], t5_90["C5_neither"]), (3, 1, 0, 0, 2))

        # Check exact deadband sum invariant at both eps_num and eps_phys
        for sub in ("C1_same_hit", "C1_plus_C2_common"):
            for dbk in ("deadband_num", "deadband_phys"):
                db = r70["same_track"][sub][dbk]
                self.assertEqual(db["n_improved"] + db["n_degraded"] + db["n_unchanged"], db["n_total"])
        # On ev0 (identical p_reco), ev0 is Unchanged; on ev1 (95->99) and ev4 (75->80, 85->90), 3 Improved
        db_phys = r70["same_track"]["C1_plus_C2_common"]["deadband_phys"]
        self.assertEqual((db_phys["n_improved"], db_phys["n_degraded"], db_phys["n_unchanged"]), (3, 0, 1))

        # Verify Python extract_same_track_arrays agrees identically on 5-way counts
        arr = extract_same_track_arrays(truth, tracks_a, tracks_b, purity_min=0.70)
        counts_py = tuple(int(np.sum(arr["cat"] == c)) for c in (1, 2, 3, 4, 5))
        self.assertEqual(counts_py, (3, 1, 1, 1, 0))

    def test_fingerprint_mismatch_raises(self) -> None:
        ev_arr = np.zeros(2, dtype=[("h", "<u8"), ("fa", "<u8"), ("fb", "<u8"), ("se", "<i8"), ("idx", "<u4"), ("fl", "<u4")])
        ev_arr["fa"] = [10, 20]
        ev_arr["fb"] = [10, 999]  # mismatch!
        with tempfile.TemporaryDirectory() as td:
            bf = Path(td) / "bad.bin"
            jf = Path(td) / "bad.json"
            with open(bf, "wb") as f:
                f.write(struct.pack("<8sIIQQQQ", b"S11PB001", 1, 0, 2, 0, 0, 0))
                f.write(ev_arr.tobytes())
            cp = subprocess.run(
                [str(DEFAULT_BOOTSTRAP_BIN), "--bin-input", str(bf), "--output-json", str(jf)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(cp.returncode, 0)
            self.assertIn("fingerprint mismatch", cp.stderr.lower())

    def test_mcnemar_exact_binomial_and_50k_speed(self) -> None:
        rng = np.random.default_rng(1234)
        n_ev = 50000
        p_true = rng.lognormal(4.5, 0.7, size=n_ev)
        ev_arr = np.zeros(n_ev, dtype=[("h", "<u8"), ("fa", "<u8"), ("fb", "<u8"), ("se", "<i8"), ("idx", "<u4"), ("fl", "<u4")])
        ev_arr["h"] = np.arange(1, n_ev + 1, dtype=np.uint64)
        ev_arr["fa"] = ev_arr["h"]
        ev_arr["fb"] = ev_arr["h"]
        ev_arr["se"] = np.arange(n_ev, dtype=np.int64)
        ev_arr["idx"] = np.arange(n_ev, dtype=np.uint32)
        tr_arr = np.zeros(n_ev, dtype=[("idx", "<u4"), ("pdg", "<i4"), ("q", "<i4"), ("fid", "<i4"), ("bc", "<u8"), ("p", "<f8")])
        tr_arr["idx"] = np.arange(n_ev, dtype=np.uint32)
        tr_arr["pdg"] = 13
        tr_arr["q"] = rng.choice([-1, 1], size=n_ev)
        tr_arr["fid"] = 1
        tr_arr["bc"] = 10001
        tr_arr["p"] = p_true
        tk_dtype = np.dtype([
            ("idx", "<u4"), ("tnr", "<u4"), ("nmaj", "<u4"), ("qr", "<i4"),
            ("hf", "<i4"), ("g95", "<i4"), ("mbc", "<u8"), ("hh", "<u8"),
            ("pur", "<f8"), ("chi2", "<f8"), ("pr", "<f8"), ("qop", "<f8"),
        ])
        tka = np.zeros(44000, dtype=tk_dtype)
        tka["idx"] = np.arange(44000, dtype=np.uint32)
        tka["nmaj"] = 16; tka["qr"] = tr_arr["q"][:44000]; tka["hf"] = 1; tka["g95"] = 1
        tka["mbc"] = 10001; tka["hh"] = np.arange(1, 44001, dtype=np.uint64)
        tka["pur"] = 0.95; tka["chi2"] = 1.2; tka["pr"] = p_true[:44000] * (1.0 + rng.normal(0, 0.05, 44000))

        idx_b = np.arange(300, 44800, dtype=np.uint32)
        tkb = np.zeros(len(idx_b), dtype=tk_dtype)
        tkb["idx"] = idx_b; tkb["nmaj"] = 16; tkb["qr"] = tr_arr["q"][idx_b]; tkb["hf"] = 1; tkb["g95"] = 1
        tkb["mbc"] = 10001; tkb["hh"] = idx_b.astype(np.uint64) + 1
        tkb["pur"] = 0.95; tkb["chi2"] = 1.1; tkb["pr"] = p_true[idx_b] * (1.0 + rng.normal(0, 0.04, len(idx_b)))

        with tempfile.TemporaryDirectory() as td:
            bf = Path(td) / "bench.bin"
            jf = Path(td) / "bench.json"
            with open(bf, "wb") as f:
                f.write(struct.pack("<8sIIQQQQ", b"S11PB001", 1, 0, n_ev, n_ev, len(tka), len(tkb)))
                f.write(ev_arr.tobytes()); f.write(tr_arr.tobytes()); f.write(tka.tobytes()); f.write(tkb.tobytes())
            t0 = time.perf_counter()
            subprocess.run([
                str(DEFAULT_BOOTSTRAP_BIN), "--bin-input", str(bf), "--output-json", str(jf),
                "--purity-grid", "0.70", "--n-bootstrap", "10000", "--threads", "28",
            ], check=True)
            dt = time.perf_counter() - t0
            out = json.loads(jf.read_text())

        elapsed_ms = float(out["meta"]["elapsed_ms"])
        # Idle 28-thread benchmark is ~0.81 s internal (~0.89 s wall); allow 5 s internal / 8 s wall on loaded shared lxplus hosts.
        self.assertLess(elapsed_ms, 5000.0, f"50k x 10k bootstrap internal time {elapsed_ms:.1f} ms")
        self.assertLess(dt, 8.0, f"50k x 10k bootstrap wall time {dt:.3f} s")
        mc = out["by_purity"]["0.70"]["mcnemar"]["efficiency"]
        self.assertEqual((mc["n_10"], mc["n_01"]), (300, 800))
        sp_p = binomtest(300, 1100, 0.5).pvalue
        self.assertAlmostEqual(mc["p_exact"], sp_p, delta=1e-12)
        self.assertAlmostEqual(mc["chi2"], (500.0 ** 2) / 1100.0, places=9)


class TestTask3AnalyticalAndClosure(unittest.TestCase):
    """Verify Task 3 analytical Lambda1 integrals, origin_z audit, and synthetic closure."""

    def test_analytical_lambda1_from_real_field_map(self) -> None:
        if not DEFAULT_BFIELD_ROOT.is_file():
            self.skipTest("FaserFieldTable_v2.root not mounted")
        ana = compute_analytical_field_integrals(DEFAULT_BFIELD_ROOT)
        self.assertAlmostEqual(ana["lambda1_on_axis_MeV_rad"], 85.5928, places=2)
        self.assertAlmostEqual(ana["profiles"]["x0_y0"]["b_eff_tent_codata_T"], 0.47363, places=4)
        self.assertGreater(ana["chord_to_fringe_ratio_on_axis"], 20.0)
        # Check Halbach saddle asymmetry at r=95 mm
        self.assertLess(ana["profiles"]["x95_y0"]["b_eff_tent_codata_T"], 0.452)
        self.assertGreater(ana["profiles"]["x0_y95"]["b_eff_tent_codata_T"], 0.476)

    def test_origin_z_audit(self) -> None:
        s_off = {"file_id": np.array(["f0", "f0"], dtype=object), "source_entry": np.array([0, 1]), "origin_z_F": np.array([10.5, 11.2])}
        s_on_ok = {"file_id": np.array(["f0", "f0"], dtype=object), "source_entry": np.array([0, 1]), "origin_z_F": np.array([10.5, 11.2])}
        s_on_bad = {"file_id": np.array(["f0", "f0"], dtype=object), "source_entry": np.array([0, 1]), "origin_z_F": np.array([10.5, 11.3])}
        r_ok = audit_origin_z_identity(s_off, s_on_ok)
        self.assertTrue(r_ok["passed"])
        self.assertEqual(r_ok["n_exceptions"], 0)
        self.assertEqual(r_ok["max_abs_diff_mm"], 0.0)
        r_bad = audit_origin_z_identity(s_off, s_on_bad)
        self.assertFalse(r_bad["passed"])
        self.assertEqual(r_bad["n_exceptions"], 1)

    def test_synthetic_chord_vs_tangent_slope_recovery(self) -> None:
        rng = np.random.default_rng(7)
        n = 4000
        p = rng.uniform(15.0, 500.0, size=n)
        q = np.where(np.arange(n) % 2 == 0, +1, -1)
        pdg = np.where(q > 0, -11, 11)
        truth = {
            "file_id": np.array(["f0"] * n, dtype=object),
            "source_entry": np.arange(n, dtype=np.int64),
            "barcode": np.full(n, 10001, dtype=np.uint64),
            "pdg": pdg.astype(np.int32),
            "charge": q.astype(np.int32),
            "is_fiducial": np.ones(n, dtype=bool),
            "p_prod": p,
        }
        dty_off_rad = analytical_chord_bias_mrad(p, 1, 85.5928) * q * 1e-3 + rng.normal(0, 2e-5, n)
        dty_on_rad = analytical_fringe_residual_mrad(p, 1, 3.5782) * q * 1e-3 + rng.normal(0, 2e-5, n)
        base_seed = {
            "file_id": truth["file_id"],
            "source_entry": truth["source_entry"],
            "n_stations": np.full(n, 3, dtype=np.int32),
            "q_seed": q.astype(np.int32),
            "p_seed": p,
            "purity": np.ones(n),
            "maj_bc": truth["barcode"],
            "n_maj_hits": np.full(n, 16, dtype=np.int32),
            "chi2": np.ones(n),
            "t_ty_F": np.zeros(n),
            "loc0_mm": np.zeros(n),
            "t_loc0": np.zeros(n),
            "t_qop_extrap": q / p,
        }
        sc_off = compute_seed_direction_closure(truth, {**base_seed, "ty_F": dty_off_rad}, geometry_rotation=True)
        sc_on = compute_seed_direction_closure(truth, {**base_seed, "ty_F": dty_on_rad}, geometry_rotation=True)
        self.assertAlmostEqual(sc_off["by_species_closure"]["e+"]["fitted_slope_MeV_rad"], -85.5928, delta=1.0)
        self.assertAlmostEqual(sc_off["by_species_closure"]["e-"]["fitted_slope_MeV_rad"], +85.5928, delta=1.0)
        self.assertLess(abs(sc_on["by_species_closure"]["e+"]["fitted_slope_MeV_rad"]), 5.0)
        # > 10x reduction in |median(Delta t_y)|
        self.assertGreater(
            abs(sc_off["by_species_closure"]["e+"]["overall_dty_mrad"]["median"])
            / max(abs(sc_on["by_species_closure"]["e+"]["overall_dty_mrad"]["median"]), 1e-6),
            10.0,
        )

    def test_dark_photon_os_ss_and_swap_accounting(self) -> None:
        # 4 DP events: ev0=correct OS, ev1=SS++, ev2=SS--, ev3=true double-flip swap
        truth = {
            "file_id": np.array(["f0"] * 8, dtype=object),
            "source_entry": np.array([0, 0, 1, 1, 2, 2, 3, 3], dtype=np.int64),
            "barcode": np.array([1, 2, 1, 2, 1, 2, 1, 2], dtype=np.uint64),
            "pdg": np.array([-11, 11] * 4, dtype=np.int32),
            "charge": np.array([+1, -1] * 4, dtype=np.int32),
            "is_fiducial": np.ones(8, dtype=bool),
            "p_prod": np.full(8, 120.0),
            "dR_s1_pair": np.full(8, 3.0),
            "dy_s1_pair": np.full(8, 2.0),
        }
        tracks = {
            "file_id": truth["file_id"],
            "source_entry": truth["source_entry"],
            "track_nr": np.arange(8, dtype=np.int32),
            "has_fit": np.ones(8, dtype=np.int32),
            "is_good95": np.ones(8, dtype=np.int32),
            "maj_bc": truth["barcode"],
            "purity": np.ones(8),
            "n_maj_hits": np.full(8, 16, dtype=np.int32),
            "chi2_ndof": np.ones(8),
            "q_reco": np.array([+1, -1, +1, +1, -1, -1, -1, +1], dtype=np.int32),
            "p_reco": np.full(8, 120.0),
            "qop_fit": np.array([+1, -1, +1, +1, -1, -1, -1, +1], dtype=np.float64) / 120.0,
        }
        prof = compute_track_charge_and_dp_profiles(truth, tracks)
        b = [x for x in prof["dp_vs_pmin"] if x["n_fid_pairs"] > 0][0]
        self.assertEqual(b["n_fid_pairs"], 4)
        self.assertEqual(b["n_2trk"], 4)
        self.assertEqual(b["n_os"], 2)  # ev0 + ev3 (swap passes OS!)
        self.assertEqual(b["n_ss_pp"], 1)
        self.assertEqual(b["n_ss_mm"], 1)
        self.assertEqual(b["n_swap"], 1)  # ev3 explicitly identified as true double-flip swap!


class TestTask7FactorialAndMerger(unittest.TestCase):
    """Verify Task 7 covariance disclosure invariants and 9-layer histogram merging."""

    def test_factorial_covariance_disclosures(self) -> None:
        mat = generate_stage11_matrix()
        arms = mat["arms"]
        # Verify all 12 factorial arms exist
        self.assertEqual(len(FACTORIAL_ORDER), 12)
        for _, aid, _ in FACTORIAL_ORDER:
            self.assertIn(aid, arms)
        # U0 and R0 MUST NOT have identical covPhi (explicitly disclosed!)
        self.assertNotAlmostEqual(arms["U0_baseline"]["seed_covariance"]["covPhi"],
                                  arms["R0_rot_only"]["seed_covariance"]["covPhi"])
        # Fixed-covariance groups MUST match identically
        for aid in ("U1_smoothing", "U3_localtan", "U4_seedb", "U_134_fixedcov"):
            self.assertEqual(arms[aid]["seed_covariance"], arms["U0_baseline"]["seed_covariance"])
        for aid in ("R1_smoothing", "R3_localtan", "R4_seedb", "R_134_fixedcov"):
            self.assertEqual(arms[aid]["seed_covariance"], arms["R0_rot_only"]["seed_covariance"])

    def test_merge_pres9layer_jsons(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p1 = Path(td) / "s1.json"
            p2 = Path(td) / "s2.json"
            h_tpl = lambda c: {"xmin": -1.2, "xmax": 1.2, "nbins": 4, "counts": c, "sumw": c, "sumw2": c,
                               "raw_entries": sum(c), "finite_entries": sum(c), "underflow": 1, "overflow": 2, "invalid": 0}
            # Test exact stage11_tuple_reduce.cpp flat histograms["S1L0_smt"] schema
            p1.write_text(json.dumps({"arms": {"R0_rot_only": {"states_9layer": {"n_tracks_pass_macro_cut": 10, "histograms": {"S1L0_smt": h_tpl([1, 2, 3, 4])}}}}}))
            p2.write_text(json.dumps({"arms": {"R0_rot_only": {"states_9layer": {"n_tracks_pass_macro_cut": 15, "histograms": {"S1L0_smt": h_tpl([5, 6, 7, 8])}}}}}))
            m = merge_pres9layer_jsons([{"pres_json_path": p1}, {"pres_json_path": p2}])
            self.assertEqual(m["R0_rot_only"]["n_tracks_pass_macro_cut"], 25)
            h = m["R0_rot_only"]["hists"]["smt"]["S1L0"]
            self.assertEqual(h["counts"], [6, 8, 10, 12])
            self.assertEqual(h["raw_entries"], 36)
            self.assertEqual(h["underflow"], 2)

    def test_faser_mpl_style_import_when_available(self) -> None:
        import matplotlib
        ver = tuple(int(x) for x in matplotlib.__version__.split(".")[:2])
        if ver < (3, 7):
            self.skipTest(f"Matplotlib {matplotlib.__version__} < 3.7 (use LCG_107 for rendering)")
        fms = setup_faser_style(scale_multipanel=0.72)
        self.assertTrue(hasattr(fms, "draw_faser_label"))

    def test_symmetric_extreme_event_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "skipped_extreme_events.json"
            p.write_text(json.dumps({
                "skipped_events": [
                    {"dataset_id": "110038", "file_id": "110038_f03", "source_entry": 851},
                ]
            }))
            sk = load_skipped_extreme_events(Path(td))
            self.assertEqual(sk, {"110038": {("110038_f03", 851)}})
            tables = {
                "truth": {"file_id": np.array(["110038_f03", "110038_f03"], dtype=object), "source_entry": np.array([850, 851])},
                "seeds": {"R0_rot_only": {"file_id": np.array(["110038_f03", "110038_f03"], dtype=object), "source_entry": np.array([850, 851])}},
                "tracks": {"R0_rot_only": {"file_id": np.array(["110038_f03", "110038_f03"], dtype=object), "source_entry": np.array([850, 851])}},
            }
            stats = apply_symmetric_event_exclusion(tables, sk["110038"])
            self.assertEqual(stats["n_truth_rows_dropped"], 1)
            self.assertEqual(stats["n_seed_rows_dropped"], 1)
            self.assertEqual(stats["n_track_rows_dropped"], 1)
            self.assertEqual(list(tables["truth"]["source_entry"]), [850])


if __name__ == "__main__":
    unittest.main()
