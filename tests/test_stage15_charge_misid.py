#!/usr/bin/env python3
"""Unit tests for Stage 15 Charge Mis-ID Analysis Engine & HTCondor Submitter.

Covers:
  1. Exact Clopper-Pearson 95% CI (k=0, k=N, interior, SciPy vs pure-stdlib fallback),
     exact one-sided 95% CL upper limit, and Wilson 95% CI.
  2. Exact two-sided McNemar binomial p-value (SciPy vs stdlib fallback, edge cases).
  3. Exact two-sided Fisher exact test for mu+ vs mu- asymmetry (SciPy vs stdlib fallback).
  4. Per-track KF Gaussian-mixture expectation & CRLB/IQR68 Gaussian benchmarks.
  5. Momentum threshold interpolation (p_0.5%, p_1%, p_5%, p_10%, zero-bracket, >5000 GeV).
  6. Synthetic ROOT `tracks_s13` + `summary.json` + MC24 shard JSON end-to-end tests:
       - exact per-shard `summary.json` `n_charge_misid` & `n_good95` closure (+ mismatch fail-fast)
       - duplicate EventKey fail-fast & `q_true`/`q_reco` sign cross-checks
       - `full_station_good95` vs `inclusive_good95` vs `all_reconstructed`
       - `pre_refit_ckf` (`stage=0`) vs `post_refit_ckf1` (`stage=1`)
       - event-paired McNemar (`Rot` vs `Unrot`, `4ST Rot` vs `3ST Rot paired`)
       - flipped-track forensics (`|pull|<=3` vs `>3`, thin Si vs frame, `rmax` bins)
       - MC24 `100116`/`100117` 4-mode overall + `p_bins` aggregation + overlap fail-fast
  7. `submit_stage15_charge_misid.py` dry-run: 0 `/eos/` paths in `.sub`, `bigbird20/21`
     hard rejection, SSD-staging-before-LCG_107 ordering, `--skip-figures`, and `bash -n`.
"""

from __future__ import annotations

import contextlib
import io
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import awkward as ak
import numpy as np
from scipy import stats as scipy_stats
import uproot

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis import stage15_charge_misid as cm  # noqa: E402
from scripts import submit_stage15_charge_misid as cm_sub  # noqa: E402


FAKE_CONDOR_STATUS = (
    "bigbird20.cern.ch bigbird20.cern.ch 0 0 10000\n"
    "bigbird21.cern.ch bigbird21.cern.ch 0 0 10000\n"
    "bigbird22.cern.ch bigbird22.cern.ch 35 12 10000\n"
    "bigbird24.cern.ch bigbird24.cern.ch 10 2 10000\n"
    "bigbird25.cern.ch bigbird25.cern.ch 20 5 10000\n"
)
FAKE_CONDOR_Q = "Total for query: 12 jobs; 0 completed, 0 removed, 2 idle, 10 running, 0 held\n"


def _make_synthetic_stage15_summary() -> dict:
    p_grid = [
        10.0, 15.0, 25.0, 40.0, 60.0, 100.0, 150.0, 300.0,
        500.0, 1000.0, 1500.0, 2000.0, 3500.0, 5000.0,
    ]
    # Monotone synthetic resolutions (~1.5% at 10 GeV up to ~65% at 5000 GeV for 3ST, ~25% for 4ST)
    l2b_3st = [0.015 + 0.00013 * p for p in p_grid]
    l1_3st = [0.012 + 0.00011 * p for p in p_grid]
    l2b_4st = [0.025 + 0.000045 * p for p in p_grid]
    l1_4st = [0.020 + 0.000040 * p for p in p_grid]

    def _arm_by_e(scale: float) -> dict:
        return {
            cm.energy_key(p): {
                "iqr68": {"value": scale * (0.015 + 0.00013 * p)},
            }
            for p in p_grid
        }

    return {
        "theory": {
            "crlb_grid_stage15": {
                "p_grid_GeV": p_grid,
                "3st": {"aperture_mix_iqr68": {"L2b_width": l2b_3st}},
                "4st_pb": {"aperture_mix_iqr68": {"L2b_width": l2b_4st}},
                "analytic": {"L1_clean": l1_3st, "L1_4st_pb": l1_4st},
            }
        },
        "scan3st_s15_b1": {
            "selections": {
                "full_station_good95": {
                    "arms": {
                        "rot_3st_fwd__post_refit_ckf1": {"by_energy": _arm_by_e(1.05)},
                        "unrot_3st_fwd__post_refit_ckf1": {"by_energy": _arm_by_e(1.15)},
                    }
                },
                "inclusive_good95": {
                    "arms": {
                        "rot_3st_fwd__post_refit_ckf1": {"by_energy": _arm_by_e(1.06)},
                        "unrot_3st_fwd__post_refit_ckf1": {"by_energy": _arm_by_e(1.16)},
                    }
                },
            }
        },
        "scan4st_s15_b2": {
            "selections": {
                "full_station_good95": {
                    "arms": {
                        "rot_4st_fwd__post_refit_ckf1": {"by_energy": _arm_by_e(0.45)},
                        "unrot_4st_fwd__post_refit_ckf1": {"by_energy": _arm_by_e(0.50)},
                    }
                },
                "inclusive_good95": {
                    "arms": {
                        "rot_4st_fwd__post_refit_ckf1": {"by_energy": _arm_by_e(0.46)},
                        "unrot_4st_fwd__post_refit_ckf1": {"by_energy": _arm_by_e(0.51)},
                    }
                },
            }
        },
    }


def _write_synthetic_gun_shard(
    shard_dir: Path,
    *,
    shard_id: str,
    shard_hash: int,
    beam_p: float,
    pdg: int,
    arm_specs: list[tuple[str, int, bool, list[dict]]],
    tamper_summary_misid: int = 0,
) -> None:
    """Create a synthetic Stage 15 gun shard (`compact.root` + `summary.json`)."""
    shard_dir.mkdir(parents=True, exist_ok=True)
    q_true_val = +1 if pdg == -13 else -1
    qop_truth_val = float(q_true_val) / float(beam_p)

    cols: dict[str, list] = {b: [] for b in cm.CHARGE_MISID_BRANCHES}
    wafer_vols: list[list[int]] = []

    arms_summary: dict[str, dict] = {}
    n_events_max = 0
    for arm_name, arm_id, frame_rot, rows in arm_specs:
        stages_summary: dict[str, dict] = {}
        for row in rows:
            src_entry = int(row["source_entry"])
            n_events_max = max(n_events_max, src_entry + 1)
            stage = int(row["stage"])
            has_track = int(row.get("has_track", 1))
            refit_ok = int(row.get("refit_ok", 1))
            is_good95 = int(row.get("is_good95", 1))
            q_reco = int(row.get("q_reco", q_true_val))
            qop_fit = float(
                row.get(
                    "qop_fit",
                    (float(q_reco) / float(beam_p)) if q_reco != 0 else math.nan,
                )
            )
            err_qop = float(row.get("err_qop_fit", 0.25 / float(beam_p)))
            res_qop = (
                (qop_fit - qop_truth_val) / abs(qop_truth_val)
                if math.isfinite(qop_fit)
                else math.nan
            )
            pull = (
                (qop_fit - qop_truth_val) / err_qop
                if (math.isfinite(qop_fit) and err_qop > 0.0)
                else math.nan
            )
            p_reco = (1.0 / abs(qop_fit)) if (math.isfinite(qop_fit) and qop_fit != 0.0) else math.nan
            r_pdg = int(row.get("pdg", pdg))
            r_qtrue = int(row.get("q_true", q_true_val))

            cols["shard_hash"].append(shard_hash)
            cols["source_entry"].append(src_entry)
            cols["event_nr"].append(src_entry)
            cols["scan_mode"].append(1 if "4st" in arm_name else 0)
            cols["beam_p_GeV"].append(beam_p)
            cols["pdg"].append(r_pdg)
            cols["q_true"].append(r_qtrue)
            cols["p_truth_GeV"].append(beam_p)
            cols["qop_truth_GeVinv"].append(qop_truth_val)
            cols["x0_F_mm"].append(float(row.get("x0_F_mm", 10.0)))
            cols["y0_F_mm"].append(float(row.get("y0_F_mm", 5.0)))
            cols["s1_x_F_mm"].append(float(row.get("s1_x_F_mm", 10.0)))
            cols["s1_y_F_mm"].append(float(row.get("s1_y_F_mm", 5.0)))
            cols["arm_id"].append(arm_id)
            cols["stage"].append(stage)
            cols["frame_rot"].append(1 if frame_rot else 0)
            cols["has_track"].append(has_track)
            cols["refit_ok"].append(refit_ok)
            cols["is_good95"].append(is_good95)
            cols["n_meas"].append(int(row.get("n_meas", 18)))
            cols["n_outliers"].append(int(row.get("n_outliers", 0)))
            cols["n_holes"].append(int(row.get("n_holes", 0)))
            cols["ndf"].append(int(row.get("ndf", 13)))
            cols["chi2_ndof"].append(float(row.get("chi2_ndof", 1.1)))
            cols["rmax_hit_mm"].append(float(row.get("rmax_hit_mm", 35.0)))
            cols["n_maj_hits"].append(int(row.get("n_maj_hits", 18)))
            cols["purity"].append(float(row.get("purity", 1.0)))
            cols["q_reco"].append(q_reco)
            cols["qop_fit"].append(qop_fit)
            cols["err_qop_fit"].append(err_qop)
            cols["res_qop_norm"].append(res_qop)
            cols["pull_qop_true"].append(pull)
            cols["p_reco_GeV"].append(p_reco)
            wafer_vols.append(list(row.get("vols", [25, 27, 29])))

            st_k = str(stage)
            st_rec = stages_summary.setdefault(
                st_k,
                {"n_rows": 0, "n_has_track": 0, "n_good95": 0, "n_charge_misid": 0},
            )
            st_rec["n_rows"] += 1
            st_rec["n_has_track"] += int(has_track == 1)
            if is_good95 == 1:
                st_rec["n_good95"] += 1
                if r_qtrue != 0 and q_reco != 0 and q_reco != r_qtrue:
                    st_rec["n_charge_misid"] += 1

        if tamper_summary_misid and "1" in stages_summary:
            stages_summary["1"]["n_charge_misid"] += tamper_summary_misid

        arms_summary[arm_name] = {
            "arm_id": arm_id,
            "frame_rot": frame_rot,
            "is_4st_arm": ("4st" in arm_name),
            "stages": stages_summary,
        }

    tree_dict = {
        "shard_hash": np.array(cols["shard_hash"], dtype=np.uint64),
        "source_entry": np.array(cols["source_entry"], dtype=np.int32),
        "event_nr": np.array(cols["event_nr"], dtype=np.uint32),
        "scan_mode": np.array(cols["scan_mode"], dtype=np.int8),
        "beam_p_GeV": np.array(cols["beam_p_GeV"], dtype=np.float32),
        "pdg": np.array(cols["pdg"], dtype=np.int32),
        "q_true": np.array(cols["q_true"], dtype=np.int8),
        "p_truth_GeV": np.array(cols["p_truth_GeV"], dtype=np.float64),
        "qop_truth_GeVinv": np.array(cols["qop_truth_GeVinv"], dtype=np.float64),
        "x0_F_mm": np.array(cols["x0_F_mm"], dtype=np.float32),
        "y0_F_mm": np.array(cols["y0_F_mm"], dtype=np.float32),
        "s1_x_F_mm": np.array(cols["s1_x_F_mm"], dtype=np.float32),
        "s1_y_F_mm": np.array(cols["s1_y_F_mm"], dtype=np.float32),
        "arm_id": np.array(cols["arm_id"], dtype=np.int16),
        "stage": np.array(cols["stage"], dtype=np.int8),
        "frame_rot": np.array(cols["frame_rot"], dtype=np.int8),
        "has_track": np.array(cols["has_track"], dtype=np.uint8),
        "refit_ok": np.array(cols["refit_ok"], dtype=np.uint8),
        "is_good95": np.array(cols["is_good95"], dtype=np.uint8),
        "n_meas": np.array(cols["n_meas"], dtype=np.uint16),
        "n_outliers": np.array(cols["n_outliers"], dtype=np.uint16),
        "n_holes": np.array(cols["n_holes"], dtype=np.uint16),
        "ndf": np.array(cols["ndf"], dtype=np.uint16),
        "chi2_ndof": np.array(cols["chi2_ndof"], dtype=np.float32),
        "rmax_hit_mm": np.array(cols["rmax_hit_mm"], dtype=np.float32),
        "n_maj_hits": np.array(cols["n_maj_hits"], dtype=np.uint16),
        "purity": np.array(cols["purity"], dtype=np.float32),
        "q_reco": np.array(cols["q_reco"], dtype=np.int8),
        "qop_fit": np.array(cols["qop_fit"], dtype=np.float64),
        "err_qop_fit": np.array(cols["err_qop_fit"], dtype=np.float64),
        "res_qop_norm": np.array(cols["res_qop_norm"], dtype=np.float64),
        "pull_qop_true": np.array(cols["pull_qop_true"], dtype=np.float64),
        "p_reco_GeV": np.array(cols["p_reco_GeV"], dtype=np.float64),
        "wafer_vol_vec": ak.Array(wafer_vols),
    }

    with uproot.recreate(shard_dir / "compact.root") as rf:
        branch_types = {
            k: (v.type if isinstance(v, ak.Array) else v.dtype)
            for k, v in tree_dict.items()
        }
        tree = rf.mktree("tracks_s13", branch_types)
        tree.extend(tree_dict)

    summary = {
        "schema_version": 1,
        "status": "ok",
        "shard_id": shard_id,
        "shard_hash": shard_hash,
        "beam_p_GeV": beam_p,
        "pdg": pdg,
        "q_true": q_true_val,
        "n_events": n_events_max,
        "arms": arms_summary,
    }
    (shard_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


def _write_synthetic_mc24_shard(
    shard_dir: Path,
    *,
    dataset_id: str,
    file_id: str,
    skip_events: int,
    nevents: int,
    mode_counts: dict[str, tuple[int, int, list[tuple[str, float, float, int, int]]]],
) -> None:
    """Create a synthetic MC24 shard dir (`summary.json` + 4 mode metrics JSONs)."""
    shard_dir.mkdir(parents=True, exist_ok=True)
    is_pos = dataset_id == "100116"
    (shard_dir / "summary.json").write_text(
        json.dumps(
            {
                "status": "ok",
                "dataset_id": dataset_id,
                "file_id": file_id,
                "skip_events": skip_events,
                "nevents": nevents,
            }
        ),
        encoding="utf-8",
    )
    for mode_name, (denom, misid, pbins) in mode_counts.items():
        payload = {
            "status": "ok",
            "mode": mode_name,
            "counts": {
                "n_events": nevents,
                "n_fid_total": denom + 20,
                "n_fid_reco": denom,
                "n_tracks_good95_primary": denom,
                "n_tracks_invalid_qop": 0,
                "n_tracks_refit_failed": 0,
                "charge_denom": denom,
                "charge_misid": misid,
                "charge_pos_denom": denom if is_pos else 0,
                "charge_pos_misid": misid if is_pos else 0,
                "charge_neg_denom": 0 if is_pos else denom,
                "charge_neg_misid": 0 if is_pos else misid,
            },
            "p_bins": [
                {
                    "label": lbl,
                    "p_low": p_lo,
                    "p_high": p_hi,
                    "n_fid_total": d + 2,
                    "n_fid_reco": d,
                    "n_matched": d,
                    "n_half_tail": 0,
                    "charge_denom": d,
                    "charge_misid": k,
                }
                for lbl, p_lo, p_hi, d, k in pbins
            ],
        }
        (shard_dir / f"{mode_name}_metrics.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )


class TestExactStatisticalPrimitives(unittest.TestCase):
    def test_clopper_pearson_and_onesided_ul95_exact(self) -> None:
        # k = 0 boundary
        lo0, hi0 = cm.clopper_pearson_interval(0, 1000)
        self.assertEqual(lo0, 0.0)
        self.assertAlmostEqual(hi0, 1.0 - (0.025 ** (1.0 / 1000.0)), places=12)
        ul0 = cm.onesided_clopper_pearson_ul(0, 1000)
        self.assertAlmostEqual(ul0, 1.0 - (0.05 ** (1.0 / 1000.0)), places=12)

        # k = N boundary
        lon, hin = cm.clopper_pearson_interval(50, 50)
        self.assertAlmostEqual(lon, 0.025 ** (1.0 / 50.0), places=12)
        self.assertEqual(hin, 1.0)
        self.assertEqual(cm.onesided_clopper_pearson_ul(50, 50), 1.0)

        # Interior: verify exact SciPy vs pure-stdlib Lentz+bisection parity
        for k, n in ((1, 100), (5, 500), (17, 250), (42, 420), (120, 2000)):
            lo_sp, hi_sp = cm.clopper_pearson_interval(k, n, use_scipy=True)
            lo_py, hi_py = cm.clopper_pearson_interval(k, n, use_scipy=False)
            self.assertAlmostEqual(lo_sp, lo_py, places=10)
            self.assertAlmostEqual(hi_sp, hi_py, places=10)
            self.assertLess(lo_sp, k / n)
            self.assertGreater(hi_sp, k / n)

            ul_sp = cm.onesided_clopper_pearson_ul(k, n, use_scipy=True)
            ul_py = cm.onesided_clopper_pearson_ul(k, n, use_scipy=False)
            self.assertAlmostEqual(ul_sp, ul_py, places=10)
            self.assertGreater(ul_sp, k / n)
            self.assertLess(ul_sp, hi_sp)

        # n = 0 returns None cleanly
        self.assertEqual(cm.clopper_pearson_interval(0, 0), (None, None))
        self.assertIsNone(cm.onesided_clopper_pearson_ul(0, 0))
        self.assertEqual(cm.wilson_ci95(0, 0), (None, None))

    def test_exact_mcnemar_binomial_pvalue(self) -> None:
        self.assertEqual(cm.exact_mcnemar_pvalue(0, 0), 1.0)
        self.assertEqual(cm.exact_mcnemar_pvalue(5, 5), 1.0)
        # b=0, c=10 -> 2 * (0.5)^10 = 2/1024
        self.assertAlmostEqual(cm.exact_mcnemar_pvalue(0, 10, use_scipy=True), 2.0 / 1024.0, places=12)
        self.assertAlmostEqual(cm.exact_mcnemar_pvalue(0, 10, use_scipy=False), 2.0 / 1024.0, places=12)
        for b, c in ((1, 9), (3, 14), (12, 25), (0, 1), (8, 8)):
            p_sp = cm.exact_mcnemar_pvalue(b, c, use_scipy=True)
            p_py = cm.exact_mcnemar_pvalue(b, c, use_scipy=False)
            p_ref = float(scipy_stats.binomtest(min(b, c), b + c, 0.5, alternative="two-sided").pvalue)
            self.assertAlmostEqual(p_sp, p_ref, places=12)
            self.assertAlmostEqual(p_py, p_ref, places=12)

    def test_exact_fisher_pvalue(self) -> None:
        self.assertIsNone(cm.exact_fisher_2x2_pvalue(0, 0, 1, 10))
        self.assertAlmostEqual(cm.exact_fisher_2x2_pvalue(0, 100, 0, 100), 1.0, places=12)
        for args in ((1, 100, 12, 100), (5, 50, 7, 60), (0, 200, 8, 200)):
            p_sp = cm.exact_fisher_2x2_pvalue(*args, use_scipy=True)
            p_py = cm.exact_fisher_2x2_pvalue(*args, use_scipy=False)
            self.assertAlmostEqual(p_sp, p_py, places=10)

    def test_kf_gaussian_expectation_and_threshold_interpolation(self) -> None:
        # Exact closure for per-track KF Gaussian-mixture charge-flip probability
        qop_truth = np.array([1.0 / 1000.0, -1.0 / 1000.0, 1.0 / 2000.0, -1.0 / 2000.0])
        err_qop = np.array([0.0005, 0.0005, 0.0005, 0.00025])
        p_kf, n_v = cm.compute_kf_gaussian_expectation(qop_truth, err_qop)
        self.assertEqual(n_v, 4)
        expected = float(
            np.mean([0.5 * math.erfc(abs(qt) / (math.sqrt(2.0) * ef)) for qt, ef in zip(qop_truth, err_qop)])
        )
        self.assertAlmostEqual(p_kf, expected, places=14)

        # Log-linear logit interpolation recovers exact geometric midpoint when logit(target) is midpoint
        r0 = 0.005
        r1 = 0.020
        mid_logit = 0.5 * (math.log(r0 / (1.0 - r0)) + math.log(r1 / (1.0 - r1)))
        r_mid = 1.0 / (1.0 + math.exp(-mid_logit))
        res = cm.interpolate_threshold_momentum([100.0, 1000.0, 4000.0], [0.0, r0, r1], r_mid)
        self.assertEqual(res["status"], "interpolated")
        self.assertEqual(res["method"], "log_p_logit_rate")
        self.assertAlmostEqual(res["p_GeV"], 2000.0, places=9)

        # Zero lower bracket falls back cleanly to (log p, linear rate)
        res_z = cm.interpolate_threshold_momentum([500.0, 2000.0], [0.0, 0.02], 0.01)
        self.assertEqual(res_z["method"], "log_p_linear_rate_zero_bracket")
        self.assertAlmostEqual(res_z["p_GeV"], 1000.0, places=9)

        # Unreached threshold returns >5000 GeV cleanly
        res_hi = cm.interpolate_threshold_momentum([10.0, 1000.0, 5000.0], [0.0, 0.001, 0.004], 0.01)
        self.assertIsNone(res_hi["p_GeV"])
        self.assertEqual(res_hi["status"], ">5000 GeV")
        self.assertEqual(res_hi["lower_bound_GeV"], 5000.0)

        # Regression (P1): 4st_rot 10 GeV small-N ci_hi pattern (ci_hi=1.045% at 10 GeV, <=0.314% at 15-5000 GeV)
        energies_4st = [10.0, 15.0, 25.0, 100.0, 1000.0, 5000.0]
        rates_4st = [0.0, 0.0, 0.0, 0.0, 0.0, 0.001]
        ci_hi_4st = [0.01045, 0.0020, 0.0018, 0.0015, 0.0020, 0.00314]
        ci_lo_4st = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0001]
        for tgt in (0.005, 0.01):
            r4 = cm.interpolate_threshold_momentum(
                energies_4st, rates_4st, tgt, ci_lo_rates=ci_lo_4st, ci_hi_rates=ci_hi_4st
            )
            self.assertIsNone(r4["p_GeV"])
            self.assertEqual(r4["status"], ">5000 GeV")
            self.assertIsNone(r4["p_ci95_lo_GeV"])
            self.assertEqual(r4["p_ci95_lo_status"], ">5000 GeV")
            self.assertIsNone(r4["p_ci95_hi_GeV"])
            self.assertEqual(r4["p_ci95_hi_status"], ">5000 GeV")

        # Regression (P1): transient low-p bump (e.g. at 25 GeV) with 5000 GeV below target -> >5000 GeV
        r_bump = cm.interpolate_threshold_momentum(
            [10.0, 25.0, 100.0, 5000.0], [0.0, 0.012, 0.0, 0.003], 0.01
        )
        self.assertIsNone(r_bump["p_GeV"])
        self.assertEqual(r_bump["status"], ">5000 GeV")

        # Regression (P1): genuinely all >= target -> <10 GeV
        r_all = cm.interpolate_threshold_momentum(
            [10.0, 100.0, 5000.0], [0.02, 0.05, 0.20], 0.01
        )
        self.assertIsNone(r_all["p_GeV"])
        self.assertEqual(r_all["status"], "<10 GeV")
        self.assertEqual(r_all["upper_bound_GeV"], 10.0)

    def test_large_n_stdlib_fallback_parity(self) -> None:
        # Large-N Clopper-Pearson & one-sided UL95 parity (n = 50,000)
        for k in (0, 1, 25, 500, 12500):
            lo_sp, hi_sp = cm.clopper_pearson_interval(k, 50000, use_scipy=True)
            lo_py, hi_py = cm.clopper_pearson_interval(k, 50000, use_scipy=False)
            self.assertAlmostEqual(lo_sp, lo_py, places=10)
            self.assertAlmostEqual(hi_sp, hi_py, places=10)
            ul_sp = cm.onesided_clopper_pearson_ul(k, 50000, use_scipy=True)
            ul_py = cm.onesided_clopper_pearson_ul(k, 50000, use_scipy=False)
            self.assertAlmostEqual(ul_sp, ul_py, places=10)

        # Large-N McNemar exact two-sided parity (b + c = 2000)
        for b, c in ((950, 1050), (900, 1100), (1000, 1000), (0, 2000)):
            p_sp = cm.exact_mcnemar_pvalue(b, c, use_scipy=True)
            p_py = cm.exact_mcnemar_pvalue(b, c, use_scipy=False)
            self.assertAlmostEqual(p_sp, p_py, places=10)


class TestEndToEndSyntheticPipeline(unittest.TestCase):
    def _build_full_fixture(self, root: Path, *, tamper_misid: int = 0) -> tuple[Path, Path, Path, Path]:
        b1_dir = root / "scan3st"
        b2_dir = root / "scan4st"
        mc24_dir = root / "mc24" / "mc"
        s15_sum_path = root / "stage15_summary.json"
        s15_sum_path.write_text(json.dumps(_make_synthetic_stage15_summary()), encoding="utf-8")

        # S15-B1 shard 1: 1000 GeV mu+ (pdg=-13, q_true=+1), 10 events
        # Construct explicit differences across:
        #   - full_station_good95 vs inclusive_good95 vs all_reconstructed
        #   - pre_refit_ckf (stage=0) vs post_refit_ckf1 (stage=1)
        #   - rot_3st_fwd vs unrot_3st_fwd (for exact McNemar)
        #   - flipped-track forensics: Gaussian zero-crossing (|pull|<=3) vs non-Gaussian outlier (|pull|>3),
        #     thin Si (|s1_x|<45) vs frame (|s1_x|>=45), rmax bins, invalid q_reco==0 track
        rot3_rows_1000 = []
        unrot3_rows_1000 = []
        prior100_rows_1000 = []
        for i in range(10):
            # stage=1 (post_refit_ckf1)
            if i == 0:
                # Full-station Good95 flipped in BOTH rot & unrot, Gaussian pull (|pull| <= 3), frame region
                rot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": -1, "qop_fit": -0.0002,
                        "err_qop_fit": 0.0005, "s1_x_F_mm": 55.0, "rmax_hit_mm": 85.0,
                        "vols": [25, 27, 29], "is_good95": 1, "chi2_ndof": 1.2,
                    }
                )
                unrot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": -1, "qop_fit": -0.0002,
                        "err_qop_fit": 0.0005, "s1_x_F_mm": 55.0, "rmax_hit_mm": 85.0,
                        "vols": [25, 27, 29], "is_good95": 1, "chi2_ndof": 1.4,
                    }
                )
            elif i == 1:
                # Full-station Good95: OK in rot, FLIPPED in unrot (non-Gaussian |pull| > 3), thin Si
                rot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": +1, "qop_fit": +0.0010,
                        "err_qop_fit": 0.0003, "s1_x_F_mm": 20.0, "rmax_hit_mm": 30.0,
                        "vols": [25, 27, 29], "is_good95": 1,
                    }
                )
                unrot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": -1, "qop_fit": -0.0010,
                        "err_qop_fit": 0.0003, "s1_x_F_mm": 20.0, "rmax_hit_mm": 30.0,
                        "vols": [25, 27, 29], "is_good95": 1, "chi2_ndof": 4.0,
                    }
                )
            elif i == 2:
                # Partial-station Good95 (missing S3=29) flipped in rot -> in inclusive_good95, NOT full_station_good95
                rot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": -1, "qop_fit": -0.0020,
                        "err_qop_fit": 0.0003, "s1_x_F_mm": 60.0, "rmax_hit_mm": 70.0,
                        "vols": [25, 27], "is_good95": 1,
                    }
                )
                unrot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": +1, "qop_fit": +0.0010,
                        "err_qop_fit": 0.0003, "s1_x_F_mm": 60.0, "rmax_hit_mm": 70.0,
                        "vols": [25, 27, 29], "is_good95": 1,
                    }
                )
            elif i == 3:
                # Bad-chi2 track (is_good95=0) flipped in rot -> ONLY in all_reconstructed!
                rot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": -1, "qop_fit": -0.0030,
                        "err_qop_fit": 0.0003, "s1_x_F_mm": 15.0, "rmax_hit_mm": 105.0,
                        "vols": [25, 27, 29], "is_good95": 0, "chi2_ndof": 45.0, "refit_ok": 0,
                    }
                )
                unrot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": +1, "qop_fit": +0.0010,
                        "err_qop_fit": 0.0003, "s1_x_F_mm": 15.0, "rmax_hit_mm": 35.0,
                        "vols": [25, 27, 29], "is_good95": 1,
                    }
                )
            elif i == 4:
                # Invalid q_reco == 0 in all_reconstructed (has_track=1, is_good95=0)
                rot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": 0, "qop_fit": math.nan,
                        "err_qop_fit": math.nan, "s1_x_F_mm": 10.0, "rmax_hit_mm": 30.0,
                        "vols": [25, 27, 29], "is_good95": 0, "refit_ok": 0,
                    }
                )
                unrot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": +1, "qop_fit": +0.0010,
                        "err_qop_fit": 0.0003, "s1_x_F_mm": 10.0, "rmax_hit_mm": 30.0,
                        "vols": [25, 27, 29], "is_good95": 1,
                    }
                )
            else:
                rot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": +1, "qop_fit": +0.0010,
                        "err_qop_fit": 0.0003, "s1_x_F_mm": 20.0, "rmax_hit_mm": 40.0,
                        "vols": [25, 27, 29], "is_good95": 1,
                    }
                )
                unrot3_rows_1000.append(
                    {
                        "source_entry": i, "stage": 1, "q_reco": +1, "qop_fit": +0.0010,
                        "err_qop_fit": 0.0003, "s1_x_F_mm": 20.0, "rmax_hit_mm": 40.0,
                        "vols": [25, 27, 29], "is_good95": 1,
                    }
                )

            # stage=0 (pre_refit_ckf): make i in {0, 1, 5} flipped in rot to distinguish pre vs post!
            rot3_rows_1000.append(
                {
                    "source_entry": i, "stage": 0,
                    "q_reco": (-1 if i in (0, 1, 5) else +1),
                    "qop_fit": (-0.0004 if i in (0, 1, 5) else +0.0010),
                    "err_qop_fit": 0.0006, "s1_x_F_mm": 25.0, "rmax_hit_mm": 40.0,
                    "vols": [25, 27, 29], "is_good95": 1,
                }
            )
            unrot3_rows_1000.append(
                {
                    "source_entry": i, "stage": 0,
                    "q_reco": (-1 if i in (0, 1) else +1),
                    "qop_fit": (-0.0004 if i in (0, 1) else +0.0010),
                    "err_qop_fit": 0.0006, "s1_x_F_mm": 25.0, "rmax_hit_mm": 40.0,
                    "vols": [25, 27, 29], "is_good95": 1,
                }
            )
            prior100_rows_1000.append(
                {
                    "source_entry": i, "stage": 1, "q_reco": +1, "qop_fit": +0.0010,
                    "err_qop_fit": 0.0003, "s1_x_F_mm": 20.0, "rmax_hit_mm": 40.0,
                    "vols": [25, 27, 29], "is_good95": 1,
                }
            )

        _write_synthetic_gun_shard(
            b1_dir / "s15_3st_p1000_mup_s00",
            shard_id="s15_3st_p1000_mup_s00",
            shard_hash=10001,
            beam_p=1000.0,
            pdg=-13,
            arm_specs=[
                ("rot_3st_fwd", 0, True, rot3_rows_1000),
                ("unrot_3st_fwd", 4, False, unrot3_rows_1000),
                ("rot_3st_fwd_prior100", 2, True, prior100_rows_1000),
            ],
            tamper_summary_misid=tamper_misid,
        )

        # S15-B1 shard 2: 5000 GeV mu- (pdg=+13, q_true=-1), 10 events (higher flip rate)
        rot3_rows_5000 = []
        unrot3_rows_5000 = []
        for i in range(10):
            rot_flip = i < 2  # 20%
            unrot_flip = i < 4  # 40%
            for st in (0, 1):
                rot3_rows_5000.append(
                    {
                        "source_entry": i, "stage": st,
                        "q_reco": (+1 if rot_flip else -1),
                        "qop_fit": (+0.0001 if rot_flip else -0.0002),
                        "err_qop_fit": 0.00015, "s1_x_F_mm": (50.0 if rot_flip else 20.0),
                        "rmax_hit_mm": (85.0 if rot_flip else 40.0),
                        "vols": [25, 27, 29], "is_good95": 1,
                    }
                )
                unrot3_rows_5000.append(
                    {
                        "source_entry": i, "stage": st,
                        "q_reco": (+1 if unrot_flip else -1),
                        "qop_fit": (+0.0001 if unrot_flip else -0.0002),
                        "err_qop_fit": 0.00018, "s1_x_F_mm": 20.0, "rmax_hit_mm": 40.0,
                        "vols": [25, 27, 29], "is_good95": 1,
                    }
                )
        _write_synthetic_gun_shard(
            b1_dir / "s15_3st_p5000_mum_s00",
            shard_id="s15_3st_p5000_mum_s00",
            shard_hash=10002,
            beam_p=5000.0,
            pdg=+13,
            arm_specs=[
                ("rot_3st_fwd", 0, True, rot3_rows_5000),
                ("unrot_3st_fwd", 4, False, unrot3_rows_5000),
            ],
        )

        # S15-B2 shard 1: 1000 GeV mu+ (4ST rot, 4ST unrot, paired 3ST rot)
        rot4_rows = []
        unrot4_rows = []
        paired3_rows = []
        for i in range(10):
            for st in (0, 1):
                # 4ST rot: 0 flips at 1000 GeV (full 4-station vols {2,25,27,29})
                rot4_rows.append(
                    {
                        "source_entry": i, "stage": st, "q_reco": +1, "qop_fit": +0.0010,
                        "err_qop_fit": 0.0001, "s1_x_F_mm": 20.0, "rmax_hit_mm": 40.0,
                        "vols": [2, 25, 27, 29], "is_good95": 1,
                    }
                )
                # 4ST unrot: 1 flip at i==0
                unrot4_rows.append(
                    {
                        "source_entry": i, "stage": st,
                        "q_reco": (-1 if i == 0 else +1),
                        "qop_fit": (-0.0001 if i == 0 else +0.0010),
                        "err_qop_fit": 0.00012, "s1_x_F_mm": 20.0, "rmax_hit_mm": 40.0,
                        "vols": [2, 25, 27, 29], "is_good95": 1,
                    }
                )
                # paired 3ST rot: 2 flips at i in {0, 1}
                paired3_rows.append(
                    {
                        "source_entry": i, "stage": st,
                        "q_reco": (-1 if i in (0, 1) else +1),
                        "qop_fit": (-0.0002 if i in (0, 1) else +0.0010),
                        "err_qop_fit": 0.0003, "s1_x_F_mm": 20.0, "rmax_hit_mm": 40.0,
                        "vols": [25, 27, 29], "is_good95": 1,
                    }
                )
        _write_synthetic_gun_shard(
            b2_dir / "s15_4st_p1000_mup_s00",
            shard_id="s15_4st_p1000_mup_s00",
            shard_hash=20001,
            beam_p=1000.0,
            pdg=-13,
            arm_specs=[
                ("rot_4st_fwd", 5, True, rot4_rows),
                ("unrot_4st_fwd", 8, False, unrot4_rows),
                ("rot_3st_fwd_paired", 7, True, paired3_rows),
            ],
        )

        # S15-B2 shard 2: 5000 GeV mu- (1 flip in 4ST rot = 10%)
        rot4_5000 = []
        unrot4_5000 = []
        paired3_5000 = []
        for i in range(10):
            for st in (0, 1):
                rot4_5000.append(
                    {
                        "source_entry": i, "stage": st,
                        "q_reco": (+1 if i == 0 else -1),
                        "qop_fit": (+0.00005 if i == 0 else -0.0002),
                        "err_qop_fit": 0.00008, "s1_x_F_mm": 20.0, "rmax_hit_mm": 40.0,
                        "vols": [2, 25, 27, 29], "is_good95": 1,
                    }
                )
                unrot4_5000.append(
                    {
                        "source_entry": i, "stage": st,
                        "q_reco": (+1 if i < 2 else -1),
                        "qop_fit": (+0.00005 if i < 2 else -0.0002),
                        "err_qop_fit": 0.00009, "s1_x_F_mm": 20.0, "rmax_hit_mm": 40.0,
                        "vols": [2, 25, 27, 29], "is_good95": 1,
                    }
                )
                paired3_5000.append(
                    {
                        "source_entry": i, "stage": st,
                        "q_reco": (+1 if i < 3 else -1),
                        "qop_fit": (+0.00005 if i < 3 else -0.0002),
                        "err_qop_fit": 0.00015, "s1_x_F_mm": 20.0, "rmax_hit_mm": 40.0,
                        "vols": [25, 27, 29], "is_good95": 1,
                    }
                )
        _write_synthetic_gun_shard(
            b2_dir / "s15_4st_p5000_mum_s00",
            shard_id="s15_4st_p5000_mum_s00",
            shard_hash=20002,
            beam_p=5000.0,
            pdg=+13,
            arm_specs=[
                ("rot_4st_fwd", 5, True, rot4_5000),
                ("unrot_4st_fwd", 8, False, unrot4_5000),
                ("rot_3st_fwd_paired", 7, True, paired3_5000),
            ],
        )

        # Synthetic MC24 shards (2 shards for 100116 + 2 shards for 100117 = 4 shards)
        pb_pos = [("<20", 0, 20, 50, 0), ("20-50", 20, 50, 100, 0), (">300", 300, 1e9, 50, 1)]
        pb_neg = [("<20", 0, 20, 50, 0), ("20-50", 20, 50, 100, 1), (">300", 300, 1e9, 50, 2)]
        modes_pos = {m: (200, 1, pb_pos) for m in cm.MC24_MODES}
        modes_neg = {m: (200, 3, pb_neg) for m in cm.MC24_MODES}
        _write_synthetic_mc24_shard(
            mc24_dir / "100116" / "100116_f00_c00",
            dataset_id="100116", file_id="f00", skip_events=0, nevents=1000, mode_counts=modes_pos
        )
        _write_synthetic_mc24_shard(
            mc24_dir / "100116" / "100116_f00_c01",
            dataset_id="100116", file_id="f00", skip_events=1000, nevents=1000, mode_counts=modes_pos
        )
        _write_synthetic_mc24_shard(
            mc24_dir / "100117" / "100117_f00_c00",
            dataset_id="100117", file_id="f00", skip_events=0, nevents=1000, mode_counts=modes_neg
        )
        _write_synthetic_mc24_shard(
            mc24_dir / "100117" / "100117_f00_c01",
            dataset_id="100117", file_id="f00", skip_events=1000, nevents=1000, mode_counts=modes_neg
        )

        return b1_dir, b2_dir, mc24_dir, s15_sum_path

    def test_end_to_end_selections_stages_pairing_forensics_and_mc24(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b1_dir, b2_dir, mc24_dir, s15_sum = self._build_full_fixture(root)
            out_dir = root / "out"

            payload = cm.run_charge_misid_analysis(
                b1_dir=b1_dir,
                b2_dir=b2_dir,
                mc24_dir=mc24_dir,
                stage15_summary_path=s15_sum,
                expected_b1_shards=2,
                expected_b2_shards=2,
                expected_mc24_shards=4,
                output_dir=out_dir,
                workers=2,
                allow_partial=False,
            )

            # Output JSON exists & is valid strict JSON
            out_json = out_dir / "charge_misid_summary.json"
            self.assertTrue(out_json.is_file())
            reloaded = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(reloaded["integrity"]["all_passed"])
            self.assertEqual(reloaded["integrity"]["s15_b1"]["summary_n_charge_misid_mismatches"], 0)
            self.assertEqual(reloaded["integrity"]["s15_b2"]["summary_n_charge_misid_mismatches"], 0)
            self.assertEqual(reloaded["integrity"]["s15_b1"]["duplicate_event_keys"], 0)

            # Check 3 selections on 3st_rot post_refit_ckf1 at 1000 GeV:
            #   i=0: full_station_good95 flipped
            #   i=1,5,6,7,8,9: full_station_good95 ok (6 tracks) -> full_station denom=7, k=1
            #   i=2: partial-station (no S3) good95 flipped -> inclusive denom=8, k=2
            #   i=3: bad-chi2 (is_good95=0) flipped -> all_reconstructed adds 1 valid flipped
            #   i=4: q_reco==0 invalid -> counted in n_q_reco_zero_or_invalid == 1!
            st1 = payload["configs"]["3st_rot"]["stages"]["post_refit_ckf1"]["selections"]
            fs_1k = st1["full_station_good95"]["by_energy"]["1000"]
            inc_1k = st1["inclusive_good95"]["by_energy"]["1000"]
            all_1k = st1["all_reconstructed"]["by_energy"]["1000"]

            self.assertEqual((fs_1k["denom"], fs_1k["k_misid"]), (7, 1))
            self.assertEqual((inc_1k["denom"], inc_1k["k_misid"]), (8, 2))
            self.assertEqual((all_1k["denom"], all_1k["k_misid"]), (9, 3))
            self.assertEqual(all_1k["n_q_reco_zero_or_invalid"], 1)
            self.assertIsNotNone(fs_1k["benchmarks"]["p_kf_gauss"])
            self.assertIsNotNone(fs_1k["benchmarks"]["p_emp_iqr_gauss"])
            self.assertIsNotNone(fs_1k["benchmarks"]["p_l2b_gauss"])
            self.assertIsNotNone(fs_1k["benchmarks"]["p_l1_gauss"])
            self.assertIsNotNone(fs_1k["benchmarks"]["obs_over_kf_gauss"])

            # Check pre_refit_ckf (stage=0) vs post_refit_ckf1 (stage=1) at 1000 GeV:
            # In pre_refit_ckf, i in {0,1,5} flipped -> denom=10, k=3
            st0_fs_1k = payload["configs"]["3st_rot"]["stages"]["pre_refit_ckf"]["selections"][
                "full_station_good95"
            ]["by_energy"]["1000"]
            self.assertEqual((st0_fs_1k["denom"], st0_fs_1k["k_misid"]), (10, 3))

            # Check event-paired 3st_rot vs 3st_unrot at 1000 GeV full_station_good95:
            # Paired events passing full_station_good95 in BOTH rot & unrot: i in {0, 1, 5, 6, 7, 8, 9} (7 events)
            # i=0: both flip; i=1: rot ok, unrot flip; i=5..9: both ok
            pair_1k = payload["paired_comparisons"]["3st_rot_vs_unrot"]["stages"]["post_refit_ckf1"][
                "selections"
            ]["full_station_good95"]["by_energy"]["1000"]
            self.assertEqual(pair_1k["n_paired"], 7)
            self.assertEqual(pair_1k["n_both_ok"], 5)
            self.assertEqual(pair_1k["n_rot_ok_unrot_flip"], 1)
            self.assertEqual(pair_1k["n_rot_flip_unrot_ok"], 0)
            self.assertEqual(pair_1k["n_both_flip"], 1)
            self.assertAlmostEqual(pair_1k["mcnemar_exact_p"], 1.0, places=12)
            self.assertAlmostEqual(pair_1k["unrot_over_rot"], 2.0, places=12)

            # Check event-paired 4st_rot vs 3st_rot_paired at 1000 GeV:
            pair_43 = payload["paired_comparisons"]["4st_rot_vs_3st_rot_paired"]["stages"][
                "post_refit_ckf1"
            ]["selections"]["full_station_good95"]["by_energy"]["1000"]
            self.assertEqual(pair_43["n_paired"], 10)
            self.assertEqual(pair_43["n_4st_rot_ok_3st_rot_paired_flip"], 2)
            self.assertEqual(pair_43["n_4st_rot_flip_3st_rot_paired_ok"], 0)

            # Check cross-topology 3st_rot vs 4st_rot at 5000 GeV (2/10 = 20% vs 1/10 = 10% -> ratio 2.0)
            xt_5k = payload["cross_topology"]["3st_rot_vs_4st_rot"]["stages"]["post_refit_ckf1"][
                "selections"
            ]["full_station_good95"]["by_energy"]["5000"]
            self.assertAlmostEqual(xt_5k["3st_over_4st"], 2.0, places=12)
            self.assertAlmostEqual(xt_5k["4st_over_3st"], 0.5, places=12)

            # Check forensics on 3st_rot post_refit_ckf1 full_station_good95 high_p_1000_5000:
            # Flipped tracks in full_station_good95: i=0 at 1000 GeV (|pull|=2.4<=3, frame s1x=55, rmax=85)
            # and i=0,1 at 5000 GeV (|pull|=2.0<=3, frame s1x=50, rmax=85) -> 3 flipped tracks, ALL |pull|<=3 & frame!
            for_3st = payload["flipped_track_forensics"]["3st_rot"]["stages"]["post_refit_ckf1"][
                "selections"
            ]["full_station_good95"]["windows"]["high_p_1000_5000"]
            self.assertEqual(for_3st["flipped"]["n_tracks"], 3)
            self.assertEqual(for_3st["flipped"]["pull_classification"]["n_pull_le_3"], 3)
            self.assertEqual(for_3st["flipped"]["pull_classification"]["n_pull_gt_3"], 0)
            self.assertAlmostEqual(for_3st["flipped"]["abs_s1_x_ge_45_frac"], 1.0, places=12)
            self.assertEqual(
                for_3st["radial_breakdown"]["by_abs_s1_x_mm"]["frame_ge_45"]["k_misid"], 3
            )
            self.assertEqual(
                for_3st["radial_breakdown"]["by_abs_s1_x_mm"]["thin_si_lt_45"]["k_misid"], 0
            )
            self.assertEqual(
                for_3st["radial_breakdown"]["by_rmax_hit_mm"]["rmax_80_95"]["k_misid"], 3
            )

            # Check forensics on 3st_rot all_reconstructed at high_p includes the bad-chi2 (rmax=105) outlier!
            for_all = payload["flipped_track_forensics"]["3st_rot"]["stages"]["post_refit_ckf1"][
                "selections"
            ]["all_reconstructed"]["windows"]["high_p_1000_5000"]
            self.assertEqual(for_all["flipped"]["n_tracks"], 5)
            self.assertGreater(for_all["flipped"]["pull_classification"]["n_pull_gt_3"], 0)
            self.assertEqual(
                for_all["radial_breakdown"]["by_rmax_hit_mm"]["rmax_gt_95"]["k_misid"], 1
            )

            # Check MC24 100k aggregation: 2x200=400 denom, 2x1=2 misid (100116); 2x200=400, 2x3=6 (100117)
            mc = payload["mc24_s15_b3"]
            self.assertTrue(mc["present"])
            self.assertEqual(mc["total_shards"], 4)
            self.assertEqual(mc["total_events"], 4000)
            m_comb = mc["combined_100116_100117"]["modes"]["3station_forward"]
            self.assertEqual(m_comb["overall"]["denom"], 800)
            self.assertEqual(m_comb["overall"]["k_misid"], 8)
            self.assertAlmostEqual(m_comb["overall"]["rate"], 0.01, places=12)
            self.assertEqual(len(m_comb["p_bins"]), 3)
            self.assertEqual(m_comb["p_bins"][-1]["label"], ">300")
            self.assertEqual(m_comb["p_bins"][-1]["denom"], 200)
            self.assertEqual(m_comb["p_bins"][-1]["k_misid"], 6)

    def test_summary_json_closure_mismatch_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b1_dir, b2_dir, mc24_dir, s15_sum = self._build_full_fixture(root, tamper_misid=1)
            with self.assertRaisesRegex(RuntimeError, "n_charge_misid closure FAILED"):
                cm.run_charge_misid_analysis(
                    b1_dir=b1_dir,
                    b2_dir=b2_dir,
                    mc24_dir=mc24_dir,
                    stage15_summary_path=s15_sum,
                    expected_b1_shards=2,
                    expected_b2_shards=2,
                    expected_mc24_shards=4,
                    output_dir=root / "out",
                    workers=1,
                )

    def test_duplicate_event_key_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            b1_dir = root / "scan3st"
            # Two rows with identical (shard_hash, source_entry, arm_id, stage)
            dup_rows = [
                {"source_entry": 0, "stage": 1, "q_reco": +1},
                {"source_entry": 0, "stage": 1, "q_reco": +1},
            ]
            _write_synthetic_gun_shard(
                b1_dir / "dup_shard",
                shard_id="dup_shard",
                shard_hash=99999,
                beam_p=100.0,
                pdg=-13,
                arm_specs=[("rot_3st_fwd", 0, True, dup_rows)],
            )
            with self.assertRaisesRegex(RuntimeError, "Duplicate EventKeys"):
                cm.load_gun_batch(b1_dir, "dup_test", expected_shards=1, workers=1)

    def test_q_true_pdg_and_q_reco_sign_mismatch_raise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Case A: pdg=-13 (mu+) but q_true=-1 -> must raise
            b1_a = root / "bad_qtrue"
            _write_synthetic_gun_shard(
                b1_a / "s0",
                shard_id="s0",
                shard_hash=111,
                beam_p=100.0,
                pdg=-13,
                arm_specs=[("rot_3st_fwd", 0, True, [{"source_entry": 0, "stage": 1, "pdg": -13, "q_true": -1, "q_reco": -1, "qop_fit": -0.01}])],
            )
            with self.assertRaisesRegex(RuntimeError, "q_true vs pdg mismatch"):
                cm.load_gun_batch(b1_a, "bad_qtrue", expected_shards=1, workers=1)

            # Case B: qop_fit > 0 but q_reco == -1 -> must raise
            b1_b = root / "bad_qreco"
            _write_synthetic_gun_shard(
                b1_b / "s0",
                shard_id="s0",
                shard_hash=222,
                beam_p=100.0,
                pdg=-13,
                arm_specs=[("rot_3st_fwd", 0, True, [{"source_entry": 0, "stage": 1, "q_reco": -1, "qop_fit": +0.01}])],
            )
            with self.assertRaisesRegex(RuntimeError, "q_reco vs sign\\(qop_fit\\) mismatch"):
                cm.load_gun_batch(b1_b, "bad_qreco", expected_shards=1, workers=1)

            # Case C: has_track=1, invalid qop_fit=NaN, but q_reco != 0 -> must raise
            b1_c = root / "bad_qreco_nan"
            _write_synthetic_gun_shard(
                b1_c / "s0",
                shard_id="s0",
                shard_hash=333,
                beam_p=100.0,
                pdg=-13,
                arm_specs=[("rot_3st_fwd", 0, True, [{"source_entry": 0, "stage": 1, "q_reco": +1, "qop_fit": math.nan, "is_good95": 0}])],
            )
            with self.assertRaisesRegex(RuntimeError, "q_reco vs sign\\(qop_fit\\) mismatch"):
                cm.load_gun_batch(b1_c, "bad_qreco_nan", expected_shards=1, workers=1)

    def test_mc24_overlapping_event_range_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mc_dir = root / "mc"
            pb = [("<20", 0, 20, 10, 0)]
            modes = {m: (10, 0, pb) for m in cm.MC24_MODES}
            _write_synthetic_mc24_shard(
                mc_dir / "100116" / "s0",
                dataset_id="100116", file_id="f00", skip_events=0, nevents=1000, mode_counts=modes
            )
            _write_synthetic_mc24_shard(
                mc_dir / "100116" / "s1",
                dataset_id="100116", file_id="f00", skip_events=500, nevents=1000, mode_counts=modes
            )
            with self.assertRaisesRegex(RuntimeError, "Overlapping MC24 event range"):
                cm.aggregate_mc24_charge_misid(mc_dir, expected_shards=2, allow_partial=True)


class TestChargeMisidSubmitter(unittest.TestCase):
    def test_dry_run_afs_only_sub_ssd_staging_and_bash_syntax(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            results_root = root / "results"
            afs_root = root / "afs_condor"
            b1_dir = root / "b1"
            b2_dir = root / "b2"
            mc_dir = root / "mc"
            (mc_dir / "100116").mkdir(parents=True)
            (mc_dir / "100117").mkdir(parents=True)
            b1_dir.mkdir(parents=True)
            b2_dir.mkdir(parents=True)
            s15_sum = root / "stage15_summary.json"
            s15_sum.write_text("{}", encoding="utf-8")
            fake_figs = root / "stage15_charge_misid_figures.py"
            fake_figs.write_text("#!/usr/bin/env python3\n", encoding="utf-8")

            def _fake_check_output(cmd, *args, **kwargs):
                if cmd[0] == "condor_status":
                    return FAKE_CONDOR_STATUS
                if cmd[0] == "condor_q":
                    return FAKE_CONDOR_Q
                raise AssertionError(f"Unexpected subprocess call: {cmd}")

            buf = io.StringIO()
            with (
                mock.patch("scripts.submit_stage15_fasernu04_material.subprocess.check_output", side_effect=_fake_check_output),
                mock.patch("scripts.submit_stage15_charge_misid.FASER_MPL_STYLE_SRC", root),
                mock.patch("scripts.submit_stage15_charge_misid.LCG_SETUP", str(s15_sum)),
                contextlib.redirect_stdout(buf),
            ):
                rc = cm_sub.main(
                    [
                        "--results-root", str(results_root),
                        "--afs-submit-root", str(afs_root),
                        "--b1-dir", str(b1_dir),
                        "--b2-dir", str(b2_dir),
                        "--mc24-dir", str(mc_dir),
                        "--stage15-summary", str(s15_sum),
                        "--figures-script", str(fake_figs),
                        "--dry-run",
                    ]
                )

            self.assertEqual(rc, 0)
            manifest = json.loads(buf.getvalue())
            self.assertFalse(manifest["submitted"])
            self.assertEqual(manifest["flavour"], "microcentury")
            self.assertEqual(manifest["cpus"], 8)
            self.assertEqual(manifest["memory_mb"], 16000)
            self.assertEqual(manifest["disk_kb"], 8000000)
            # Selected schedd must NEVER be bigbird20 or bigbird21 (must pick bigbird24: lowest load)
            self.assertEqual(manifest["schedd"], "bigbird24.cern.ch")
            self.assertIn("bigbird20.cern.ch", manifest["hard_excluded_schedds"])
            self.assertIn("bigbird21.cern.ch", manifest["hard_excluded_schedds"])

            # Verify AFS-only .sub with ZERO /eos/ paths
            sub_path = Path(manifest["submit_file"])
            sub_txt = sub_path.read_text(encoding="utf-8")
            self.assertNotIn("/eos/", sub_txt)
            self.assertIn("should_transfer_files = NO", sub_txt)
            self.assertIn("getenv = False", sub_txt)
            self.assertIn("request_cpus = 8", sub_txt)
            self.assertIn("request_memory = 16000", sub_txt)
            self.assertIn("request_disk = 8000000", sub_txt)
            self.assertIn('+JobFlavour = "microcentury"', sub_txt)

            # Verify wrapper shell script: SSD staging precedes LCG_107, and passes `bash -n`
            wrapper_path = Path(manifest["wrapper_script"])
            w_txt = wrapper_path.read_text(encoding="utf-8")
            idx_stage = w_txt.index('stage_dir_tree "$B1_DIR" "$LOCAL_B1_DIR"')
            idx_lcg = w_txt.index("source ")
            self.assertLess(idx_stage, idx_lcg)
            self.assertIn('stage_dir_tree "$B2_DIR" "$LOCAL_B2_DIR"', w_txt)
            self.assertIn('stage_dir_tree "$MC24_DIR" "$LOCAL_MC24_DIR"', w_txt)
            self.assertIn("publish_file_atomic", w_txt)
            self.assertIn("charge_misid_status.json", w_txt)

            res = subprocess.run(["bash", "-n", str(wrapper_path)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, msg=res.stderr)

    def test_hard_rejects_bigbird20_and_bigbird21(self) -> None:
        for bad_schedd in ("bigbird20.cern.ch", "bigbird21.cern.ch", "bigbird20", "bigbird21"):
            with self.assertRaisesRegex(RuntimeError, "HARD EXCLUDED"):
                cm_sub.main(["--schedd", bad_schedd, "--dry-run"])

    def test_skip_figures_and_figures_only_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            results_root = root / "results"
            afs_root = root / "afs_condor"
            b1_dir = root / "b1"
            b2_dir = root / "b2"
            mc_dir = root / "mc"
            (mc_dir / "100116").mkdir(parents=True)
            (mc_dir / "100117").mkdir(parents=True)
            b1_dir.mkdir(parents=True)
            b2_dir.mkdir(parents=True)
            s15_sum = root / "stage15_summary.json"
            s15_sum.write_text("{}", encoding="utf-8")

            def _fake_check_output(cmd, *args, **kwargs):
                return FAKE_CONDOR_STATUS if cmd[0] == "condor_status" else FAKE_CONDOR_Q

            # --skip-figures succeeds even when figures_script does not exist yet
            buf = io.StringIO()
            with (
                mock.patch("scripts.submit_stage15_fasernu04_material.subprocess.check_output", side_effect=_fake_check_output),
                mock.patch("scripts.submit_stage15_charge_misid.LCG_SETUP", str(s15_sum)),
                contextlib.redirect_stdout(buf),
            ):
                rc = cm_sub.main(
                    [
                        "--results-root", str(results_root),
                        "--afs-submit-root", str(afs_root),
                        "--b1-dir", str(b1_dir),
                        "--b2-dir", str(b2_dir),
                        "--mc24-dir", str(mc_dir),
                        "--stage15-summary", str(s15_sum),
                        "--figures-script", str(root / "nonexistent_figs.py"),
                        "--skip-figures",
                        "--dry-run",
                    ]
                )
            self.assertEqual(rc, 0)
            m = json.loads(buf.getvalue())
            self.assertTrue(m["skip_figures"])
            w_txt = Path(m["wrapper_script"]).read_text(encoding="utf-8")
            self.assertIn("SKIP_FIGURES=1", w_txt)
            res = subprocess.run(["bash", "-n", m["wrapper_script"]], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, msg=res.stderr)

            # --figures-only succeeds when charge_misid_summary.json & figures_script exist, and passes bash -n
            existing_sum = results_root / "charge_misid" / "analysis" / "charge_misid_summary.json"
            existing_sum.parent.mkdir(parents=True, exist_ok=True)
            existing_sum.write_text("{}", encoding="utf-8")
            fake_figs = root / "stage15_charge_misid_figures.py"
            fake_figs.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            buf2 = io.StringIO()
            with (
                mock.patch("scripts.submit_stage15_fasernu04_material.subprocess.check_output", side_effect=_fake_check_output),
                mock.patch("scripts.submit_stage15_charge_misid.FASER_MPL_STYLE_SRC", root),
                mock.patch("scripts.submit_stage15_charge_misid.LCG_SETUP", str(s15_sum)),
                contextlib.redirect_stdout(buf2),
            ):
                rc2 = cm_sub.main(
                    [
                        "--results-root", str(results_root),
                        "--afs-submit-root", str(afs_root),
                        "--figures-script", str(fake_figs),
                        "--figures-only",
                        "--dry-run",
                    ]
                )
            self.assertEqual(rc2, 0)
            m2 = json.loads(buf2.getvalue())
            self.assertTrue(m2["figures_only"])
            self.assertFalse(m2["skip_figures"])
            w2_txt = Path(m2["wrapper_script"]).read_text(encoding="utf-8")
            self.assertIn("FIGURES_ONLY=1", w2_txt)
            self.assertIn("SKIP_FIGURES=0", w2_txt)
            res2 = subprocess.run(["bash", "-n", m2["wrapper_script"]], capture_output=True, text=True)
            self.assertEqual(res2.returncode, 0, msg=res2.stderr)

            # --skip-figures + --figures-only together rejected by argparse
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cm_sub.main(["--skip-figures", "--figures-only", "--dry-run"])


if __name__ == "__main__":
    unittest.main()
