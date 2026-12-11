#!/usr/bin/env python3
"""Unit & visual-pipeline regression tests for `analysis/stage15_charge_misid_figures.py`."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys
import tempfile
import unittest
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage15_charge_misid import (  # noqa: E402
    ENERGIES_14PT_GEV,
    binomial_rate_record,
    energy_key,
    exact_fisher_2x2_pvalue,
    exact_mcnemar_pvalue,
    gaussian_charge_misid_prob,
    run_charge_misid_analysis,
)
import analysis.stage15_charge_misid_figures as cmisid_figs  # noqa: E402
from analysis.stage15_charge_misid_figures import (  # noqa: E402
    FIG01_ID,
    FIG02_ID,
    HAS_FASER_STYLE,
    RECONCILIATION_TOL,
    REPORT_PDF_NAME,
    Y_LABEL_MISID,
    ReconciliationTracker,
    build_arg_parser,
    generate_all_figures,
    main as figures_main,
)


def _sigma_3st_l2b(p: float) -> float:
    return math.hypot(0.0124, 9.5e-5 * p)


def _sigma_4st_l2b(p: float) -> float:
    return math.hypot(0.0110 + 0.0011 * math.exp(-p / 45.0), 6.5e-5 * p)


def _make_stratum(
    p_gev: float,
    denom: int,
    k_misid: int,
    *,
    p_kf_gauss: float | None,
    crlb_l2b: float,
    crlb_l1: float,
    emp_iqr68: float,
) -> dict[str, object]:
    """Construct a schema-exact charge mis-ID stratum matching `stage15_charge_misid.py`."""
    rec = binomial_rate_record(k_misid, denom, n_q_reco_zero_or_invalid=0)
    rec["beam_p_GeV"] = float(p_gev)
    rec["n_events_total"] = int(denom + 180)
    rec["n_selected"] = int(denom)
    rec["n_q_true_invalid"] = 0
    rec["n_purity_lt_070"] = 0

    d_pos = denom // 2
    d_neg = denom - d_pos
    k_pos = k_misid // 2
    k_neg = k_misid - k_pos
    mup = binomial_rate_record(k_pos, d_pos, n_q_reco_zero_or_invalid=0)
    mum = binomial_rate_record(k_neg, d_neg, n_q_reco_zero_or_invalid=0)
    rec["mup"] = mup
    rec["mum"] = mum
    rp = mup["rate"]
    rm = mum["rate"]
    rec["charge_asymmetry"] = {
        "diff_mup_minus_mum": (rp - rm) if (rp is not None and rm is not None) else None,
        "ratio_mup_over_mum": (rp / rm) if (rp is not None and rm is not None and rm > 0.0) else None,
        "fisher_exact_p": exact_fisher_2x2_pvalue(k_pos, d_pos, k_neg, d_neg),
    }

    p_l2b = gaussian_charge_misid_prob(crlb_l2b)
    p_l1 = gaussian_charge_misid_prob(crlb_l1)
    p_emp = gaussian_charge_misid_prob(emp_iqr68)
    obs = rec["rate"]

    def _ex(b: float | None) -> float | None:
        if k_misid <= 0 or obs is None or b is None or b <= 0.0:
            return None
        return float(obs / b)

    rec["benchmarks"] = {
        "p_kf_gauss": p_kf_gauss,
        "n_kf_gauss_valid": int(denom),
        "emp_iqr68": float(emp_iqr68),
        "emp_iqr68_source": "stage15_summary",
        "p_emp_iqr_gauss": p_emp,
        "crlb_l2b_width_mix_iqr68": float(crlb_l2b),
        "p_l2b_gauss": p_l2b,
        "crlb_l1": float(crlb_l1),
        "p_l1_gauss": p_l1,
        "obs_over_kf_gauss": _ex(p_kf_gauss),
        "obs_over_l2b_gauss": _ex(p_l2b),
        "obs_over_emp_iqr_gauss": _ex(p_emp),
        "obs_over_l1_gauss": _ex(p_l1),
    }
    return rec


def build_synthetic_charge_misid_summary() -> dict[str, object]:
    """Build a physically realistic synthetic `charge_misid_summary.json` (schema v1).

    Covers BOTH `k == 0` UL95 regimes (`10-300 GeV` for 3ST Rot, `10-1000 GeV` for 4ST Rot,
    low-p MC24 `p_bins`) AND `k > 0` regimes (`300-5000 GeV`), plus `k_den == 0, k_num > 0`
    lower-bound points in Panel B.
    """
    p_grid = np.geomspace(10.0, 5000.0, 40)
    l2b_3_grid = [_sigma_3st_l2b(float(p)) for p in p_grid]
    l2b_4_grid = [_sigma_4st_l2b(float(p)) for p in p_grid]
    l1_3_grid = [s * 0.88 for s in l2b_3_grid]
    l1_4_grid = [s * 0.90 for s in l2b_4_grid]

    # Physically realistic empirical mis-ID counts out of N~2600 per energy (Full-Station Good95, post-KF1)
    # 3ST Rot: k==0 for 10..300 GeV, rising cleanly 500..5000 GeV up to ~11.5%
    # 3ST Unrot: k==0 for 10..150 GeV, rising earlier & higher up to ~24%
    # 4ST Rot: k==0 for 10..1000 GeV (illustrating strong 4ST suppression + k_den=0 LB at 500/1000 GeV!), up to ~1.4% at 5 TeV
    # 4ST Unrot: k==0 for 10..300 GeV, rising up to ~6.2% at 5 TeV
    denom_map = {"3st_rot": 2650, "3st_unrot": 2600, "4st_rot": 2450, "4st_unrot": 2400}
    k_post_full: dict[str, dict[str, int]] = {
        "3st_rot": {
            "10": 0, "15": 0, "25": 0, "40": 0, "60": 0, "100": 0, "150": 0,
            "300": 0, "500": 2, "1000": 14, "1500": 38, "2000": 78, "3500": 210, "5000": 310,
        },
        "3st_unrot": {
            "10": 0, "15": 0, "25": 0, "40": 0, "60": 0, "100": 0, "150": 0,
            "300": 4, "500": 16, "1000": 72, "1500": 155, "2000": 250, "3500": 480, "5000": 620,
        },
        "4st_rot": {
            "10": 0, "15": 0, "25": 0, "40": 0, "60": 0, "100": 0, "150": 0,
            "300": 0, "500": 0, "1000": 0, "1500": 3, "2000": 7, "3500": 19, "5000": 36,
        },
        "4st_unrot": {
            "10": 0, "15": 0, "25": 0, "40": 0, "60": 0, "100": 0, "150": 0,
            "300": 0, "500": 3, "1000": 15, "1500": 36, "2000": 64, "3500": 118, "5000": 156,
        },
    }

    configs_out: dict[str, object] = {}
    for cfg in ("3st_rot", "3st_unrot", "4st_rot", "4st_unrot"):
        is_4st = cfg.startswith("4st")
        is_rot = cfg.endswith("_rot")
        d_base = denom_map[cfg]
        stages_out: dict[str, object] = {}
        for st_name, st_mult in (("post_refit_ckf1", 1.0), ("pre_refit_ckf", 1.18 if is_rot else 1.12)):
            sels_out: dict[str, object] = {}
            for sel_name, d_add, k_mult in (
                ("full_station_good95", 0, 1.0),
                ("inclusive_good95", 140, 1.08),
                ("all_reconstructed", 320, 1.45),
            ):
                by_e: dict[str, object] = {}
                tot_d = 0
                tot_k = 0
                hp_d = 0
                hp_k = 0
                for p in ENERGIES_14PT_GEV:
                    ek = energy_key(p)
                    s_l2b = _sigma_4st_l2b(p) if is_4st else _sigma_3st_l2b(p)
                    s_l1 = s_l2b * (0.90 if is_4st else 0.88)
                    emp_iqr = s_l2b * (1.18 if is_rot else 1.55)
                    # Realistic KF Gaussian expectation: slightly below empirical rate -> ratio ~ 1.2–4x
                    p_kf = gaussian_charge_misid_prob(emp_iqr * (0.94 if is_rot else 0.82))
                    if p_kf is not None and p_kf < 1.0e-7:
                        p_kf = 1.0e-7 if p >= 300.0 else p_kf
                    d_e = d_base + d_add
                    k0 = k_post_full[cfg][ek]
                    k_e = int(round(k0 * st_mult * k_mult))
                    if sel_name == "all_reconstructed" and p >= 300.0 and k_e == 0:
                        k_e = 2
                    by_e[ek] = _make_stratum(
                        p, d_e, k_e,
                        p_kf_gauss=p_kf,
                        crlb_l2b=s_l2b,
                        crlb_l1=s_l1,
                        emp_iqr68=emp_iqr,
                    )
                    tot_d += d_e
                    tot_k += k_e
                    if p >= 1000.0:
                        hp_d += d_e
                        hp_k += k_e

                pooled = {
                    "all_energies": _make_stratum(
                        1000.0, tot_d, tot_k, p_kf_gauss=0.01, crlb_l2b=0.1, crlb_l1=0.09, emp_iqr68=0.12
                    ),
                    "low_p_10_300": _make_stratum(
                        100.0, d_base * 8, 0, p_kf_gauss=1e-9, crlb_l2b=0.02, crlb_l1=0.018, emp_iqr68=0.024
                    ),
                    "high_p_1000_5000": _make_stratum(
                        2500.0, hp_d, hp_k, p_kf_gauss=0.02, crlb_l2b=0.15, crlb_l1=0.14, emp_iqr68=0.18
                    ),
                }
                sels_out[sel_name] = {
                    "energies_GeV": list(ENERGIES_14PT_GEV),
                    "by_energy": by_e,
                    "pooled": pooled,
                    "thresholds_GeV": {},
                }
            stages_out[st_name] = {"stage_id": 1 if st_name == "post_refit_ckf1" else 0, "stage_name": st_name, "selections": sels_out}

        configs_out[cfg] = {
            "present": True,
            "topology": "4st" if is_4st else "3st",
            "rotated": is_rot,
            "stages": stages_out,
        }

    # Paired comparisons (3st_rot_vs_unrot and 4st_rot_vs_unrot)
    def _make_paired(cfg_rot: str, cfg_unrot: str) -> dict[str, object]:
        by_e_p: dict[str, object] = {}
        n_pair = min(denom_map[cfg_rot], denom_map[cfg_unrot]) - 80
        for p in ENERGIES_14PT_GEV:
            ek = energy_key(p)
            kr = k_post_full[cfg_rot][ek]
            ku = k_post_full[cfg_unrot][ek]
            k_both = min(kr, ku) // 2
            n_rot_ok_u_flip = max(0, ku - k_both)
            n_rot_flip_u_ok = max(0, kr - k_both)
            n_both_ok = max(0, n_pair - k_both - n_rot_ok_u_flip - n_rot_flip_u_ok)
            pr = kr / float(n_pair)
            pu = ku / float(n_pair)
            by_e_p[ek] = {
                "beam_p_GeV": float(p),
                "n_paired": n_pair,
                "n_both_ok": n_both_ok,
                "n_rot_ok_unrot_flip": n_rot_ok_u_flip,
                "n_rot_flip_unrot_ok": n_rot_flip_u_ok,
                "n_both_flip": k_both,
                "n_discordant": n_rot_ok_u_flip + n_rot_flip_u_ok,
                "mcnemar_exact_p": exact_mcnemar_pvalue(n_rot_ok_u_flip, n_rot_flip_u_ok),
                "p_rot": pr,
                "ci95_cp_rot": binomial_rate_record(kr, n_pair)["ci95_cp"],
                "p_unrot": pu,
                "ci95_cp_unrot": binomial_rate_record(ku, n_pair)["ci95_cp"],
                "diff_unrot_minus_rot": pu - pr,
                "unrot_over_rot": (pu / pr) if pr > 0.0 else None,
                "rot_over_unrot": (pr / pu) if pu > 0.0 else None,
            }
        return {"present": True, "stages": {"post_refit_ckf1": {"selections": {"full_station_good95": {"by_energy": by_e_p}}}}}

    # Cross-topology 3st_rot vs 4st_rot
    cross_by_e: dict[str, object] = {}
    for p in ENERGIES_14PT_GEV:
        ek = energy_key(p)
        d3 = denom_map["3st_rot"]
        d4 = denom_map["4st_rot"]
        k3 = k_post_full["3st_rot"][ek]
        k4 = k_post_full["4st_rot"][ek]
        r3 = k3 / float(d3)
        r4 = k4 / float(d4)
        cross_by_e[ek] = {
            "beam_p_GeV": float(p),
            "denom_3st": d3,
            "k_3st": k3,
            "rate_3st": r3,
            "ci95_cp_3st": binomial_rate_record(k3, d3)["ci95_cp"],
            "denom_4st": d4,
            "k_4st": k4,
            "rate_4st": r4,
            "ci95_cp_4st": binomial_rate_record(k4, d4)["ci95_cp"],
            "3st_over_4st": (r3 / r4) if r4 > 0.0 else None,
            "4st_over_3st": (r4 / r3) if r3 > 0.0 else None,
            "fisher_exact_p": exact_fisher_2x2_pvalue(k3, d3, k4, d4),
        }

    # Flipped-track forensics (pull_classification + radial_breakdown)
    forensics_out: dict[str, object] = {}
    for cfg, f_le3, thin_k, thin_d, frm_k, frm_d in (
        ("3st_rot", 0.88, 220, 7600, 430, 5650),
        ("3st_unrot", 0.61, 510, 7500, 1067, 5500),
        ("4st_rot", 0.84, 21, 7000, 44, 5250),
        ("4st_unrot", 0.57, 130, 6900, 259, 5100),
    ):
        n_pull = thin_k + frm_k
        n_le3 = int(round(n_pull * f_le3))
        thin_rec = binomial_rate_record(thin_k, thin_d)
        frm_rec = binomial_rate_record(frm_k, frm_d)
        forensics_out[cfg] = {
            "present": True,
            "stages": {
                "post_refit_ckf1": {
                    "selections": {
                        "full_station_good95": {
                            "windows": {
                                "high_p_1000_5000": {
                                    "flipped": {
                                        "n_tracks": n_pull,
                                        "pull_classification": {
                                            "n_pull_valid": n_pull,
                                            "n_pull_le_3": n_le3,
                                            "frac_pull_le_3": n_le3 / float(n_pull),
                                            "n_pull_gt_3": n_pull - n_le3,
                                            "frac_pull_gt_3": (n_pull - n_le3) / float(n_pull),
                                            "n_pull_gt_5": max(1, (n_pull - n_le3) // 2),
                                            "frac_pull_gt_5": max(1, (n_pull - n_le3) // 2) / float(n_pull),
                                        },
                                    },
                                    "radial_breakdown": {
                                        "by_abs_s1_x_mm": {
                                            "thin_si_lt_45": thin_rec,
                                            "frame_ge_45": frm_rec,
                                            "s1x_missing": binomial_rate_record(0, 0),
                                            "fisher_exact_p_thin_vs_frame": exact_fisher_2x2_pvalue(
                                                thin_k, thin_d, frm_k, frm_d
                                            ),
                                        }
                                    },
                                }
                            }
                        }
                    }
                }
            },
        }

    # Companion arms: 3ST seed-prior ablation at 1000 & 3500 GeV
    def _make_prior_arm(k1000: int, k3500: int) -> dict[str, object]:
        return {
            "present": True,
            "stages": {
                "post_refit_ckf1": {
                    "selections": {
                        "full_station_good95": {
                            "by_energy": {
                                "1000": _make_stratum(
                                    1000.0, 2650, k1000, p_kf_gauss=0.004, crlb_l2b=0.06, crlb_l1=0.05, emp_iqr68=0.07
                                ),
                                "3500": _make_stratum(
                                    3500.0, 2650, k3500, p_kf_gauss=0.065, crlb_l2b=0.20, crlb_l1=0.18, emp_iqr68=0.24
                                ),
                            }
                        }
                    }
                }
            },
        }

    # MC24 100k combined p_bins (mix of k==0 UL95 at low p and k>0 at high p!)
    mc24_pbins_3st = [
        {"label": "<20", "p_low": 0.0, "p_high": 20.0, **binomial_rate_record(0, 12000)},
        {"label": "20-50", "p_low": 20.0, "p_high": 50.0, **binomial_rate_record(0, 18500)},
        {"label": "50-100", "p_low": 50.0, "p_high": 100.0, **binomial_rate_record(0, 21000)},
        {"label": "100-300", "p_low": 100.0, "p_high": 300.0, **binomial_rate_record(4, 24000)},
        {"label": ">300", "p_low": 300.0, "p_high": 1e9, **binomial_rate_record(58, 16000)},
    ]
    mc24_pbins_4st = [
        {"label": "<20", "p_low": 0.0, "p_high": 20.0, **binomial_rate_record(0, 9500)},
        {"label": "20-50", "p_low": 20.0, "p_high": 50.0, **binomial_rate_record(0, 16000)},
        {"label": "50-100", "p_low": 50.0, "p_high": 100.0, **binomial_rate_record(0, 19000)},
        {"label": "100-300", "p_low": 100.0, "p_high": 300.0, **binomial_rate_record(0, 22000)},
        {"label": ">300", "p_low": 300.0, "p_high": 1e9, **binomial_rate_record(11, 14800)},
    ]

    return {
        "schema_version": 1,
        "metadata": {
            "energies_14pt_GeV": list(ENERGIES_14PT_GEV),
            "primary_configs": ["3st_rot", "3st_unrot", "4st_rot", "4st_unrot"],
            "stages": ["post_refit_ckf1", "pre_refit_ckf"],
            "selections": ["full_station_good95", "inclusive_good95", "all_reconstructed"],
        },
        "integrity": {"all_passed": True},
        "theory_benchmarks": {
            "present": True,
            "crlb_grid_40pt": {
                "p_grid_GeV": p_grid.tolist(),
                "3st": {
                    "L2b_width_mix_iqr68": l2b_3_grid,
                    "p_l2b_gauss": [gaussian_charge_misid_prob(s) for s in l2b_3_grid],
                    "L1_clean": l1_3_grid,
                    "p_l1_gauss": [gaussian_charge_misid_prob(s) for s in l1_3_grid],
                },
                "4st_pb": {
                    "L2b_width_mix_iqr68": l2b_4_grid,
                    "p_l2b_gauss": [gaussian_charge_misid_prob(s) for s in l2b_4_grid],
                    "L1_4st_pb": l1_4_grid,
                    "p_l1_gauss": [gaussian_charge_misid_prob(s) for s in l1_4_grid],
                },
            },
        },
        "configs": configs_out,
        "companion_arms": {
            "arms": {
                "rot_3st_fwd_prior100": _make_prior_arm(15, 214),
                "rot_3st_fwd_prior10k": _make_prior_arm(16, 218),
            },
            "seed_prior_ablation_paired": {},
        },
        "paired_comparisons": {
            "3st_rot_vs_unrot": _make_paired("3st_rot", "3st_unrot"),
            "4st_rot_vs_unrot": _make_paired("4st_rot", "4st_unrot"),
        },
        "cross_topology": {
            "3st_rot_vs_4st_rot": {
                "stages": {"post_refit_ckf1": {"selections": {"full_station_good95": {"by_energy": cross_by_e}}}}
            }
        },
        "flipped_track_forensics": forensics_out,
        "mc24_s15_b3": {
            "present": True,
            "total_shards": 100,
            "total_events": 100000,
            "duplicate_event_keys": 0,
            "combined_100116_100117": {
                "modes": {
                    "3station_forward": {"p_bins": mc24_pbins_3st},
                    "4station_ift_forward": {"p_bins": mc24_pbins_4st},
                }
            },
        },
    }


class TestStage15ChargeMisidFigures(unittest.TestCase):
    """End-to-end rendering, real `faser-mpl-style`, CLI contract, and artist-readback tests."""

    def test_render_2_figures_2page_report_and_reconciliation(self) -> None:
        summary = build_synthetic_charge_misid_summary()
        allow_fb = not HAS_FASER_STYLE

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "figures"
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                idx = generate_all_figures(summary, out_dir, allow_style_fallback=allow_fb)

            # No unexpected Matplotlib plotting/legend/log warnings
            mpl_warns = [w for w in caught if "matplotlib" in str(w.filename).lower()]
            self.assertEqual(mpl_warns, [], f"Unexpected Matplotlib warnings: {[str(w.message) for w in mpl_warns]}")

            self.assertEqual(idx["faser_mpl_style_active"], HAS_FASER_STYLE)
            self.assertEqual(idx["n_figures"], 2)
            self.assertEqual(len(idx["figures"]), 2)
            self.assertTrue(idx["reconciliation_passed_le_1e12"])
            self.assertLessEqual(idx["max_rel_diff"], RECONCILIATION_TOL)
            self.assertLessEqual(idx["reconciliation_max_rel_diff"], RECONCILIATION_TOL)
            self.assertEqual(idx["total_points_checked"], idx["total_reconciliation_points_checked"])
            self.assertGreater(idx["total_points_checked"], 400)

            expected_ids = [FIG01_ID, FIG02_ID]
            self.assertEqual([r["fig_id"] for r in idx["figures"]], expected_ids)

            for row in idx["figures"]:
                self.assertGreater(row["points_checked"], 0)
                self.assertLessEqual(row["max_rel_diff"], RECONCILIATION_TOL)
                png_p = Path(row["png"])
                pdf_p = Path(row["pdf"])
                self.assertTrue(png_p.is_file(), f"Missing PNG: {png_p}")
                self.assertTrue(pdf_p.is_file(), f"Missing PDF: {pdf_p}")
                self.assertGreater(png_p.stat().st_size, 25000)
                self.assertGreater(pdf_p.stat().st_size, 8000)

            rep_pdf = out_dir / REPORT_PDF_NAME
            self.assertTrue(rep_pdf.is_file())
            n_pages = len(re.findall(rb"/Type\s*/Page\b", rep_pdf.read_bytes()))
            self.assertEqual(n_pages, 2, f"Expected exact 2 pages in report PDF, got {n_pages}")

            # Verify strict JSON outputs
            idx_loaded = json.loads((out_dir / "figures_index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx_loaded["n_figures"], 2)
            self.assertEqual(idx_loaded["total_points_checked"], idx["total_points_checked"])

            bc_loaded = json.loads((out_dir / "bin_counts.json").read_text(encoding="utf-8"))
            for section in (
                "hero_4config_rates",
                "theory_crlb_40pt",
                "suppression_and_gain_ratios",
                "stage_comparison_pre_vs_post",
                "selection_and_charge_symmetry",
                "gaussian_excess_ratios",
                "radial_thin_vs_frame",
                "seed_prior_ablation_3st",
                "mc24_100k_p_bins",
                "plotted_curve_tables",
            ):
                self.assertIn(section, bc_loaded, f"Missing bin_counts.json section: {section}")

            pct = bc_loaded["plotted_curve_tables"]
            self.assertEqual(set(pct.keys()), set(expected_ids))

            # Spot-check BOTH k>0 pos curves, k==0 ul95 arrows, CRLB theory, and k_den==0 Bonferroni LB arrows in Fig 1
            f1 = pct[FIG01_ID]
            for cid in (
                "fig01a_crlb_3st_l2b_gauss",
                "fig01a_crlb_4st_l2b_gauss",
                "fig01a_3st_rot_pos",
                "fig01a_3st_rot_ul95",
                "fig01a_3st_unrot_pos",
                "fig01a_3st_unrot_ul95",
                "fig01a_4st_rot_pos",
                "fig01a_4st_rot_ul95",
                "fig01a_4st_unrot_pos",
                "fig01a_4st_unrot_ul95",
                "fig01b_3st_unrot_over_rot",
                "fig01b_3st_unrot_over_rot_lb95",
                "fig01b_4st_unrot_over_rot",
                "fig01b_4st_unrot_over_rot_lb95",
                "fig01b_3st_rot_over_4st_rot",
                "fig01b_3st_rot_over_4st_rot_lb95",
            ):
                self.assertIn(cid, f1, f"Missing reconciled curve {cid} in fig01")

            # Verify Bonferroni >=95% CL LB exactness (P1-2):
            # 3ST Unrot/Rot at 300 GeV (k=4 vs 0, McNemar p=0.125) MUST stay < 1.0 (never falsely > Parity!)
            p300_rec = summary["paired_comparisons"]["3st_rot_vs_unrot"]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["by_energy"]["300"]
            exp_lb_300 = p300_rec["ci95_cp_unrot"][0] / p300_rec["ci95_cp_rot"][1]
            self.assertLess(exp_lb_300, 1.0)
            self.assertAlmostEqual(f1["fig01b_3st_unrot_over_rot_lb95"]["y"][0], exp_lb_300, places=12)
            # 4ST Unrot/Rot at 1000 GeV (k=15 vs 0) gives genuine >=95% CL LB > 1.0
            p1000_rec = summary["paired_comparisons"]["4st_rot_vs_unrot"]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["by_energy"]["1000"]
            exp_lb_1000 = p1000_rec["ci95_cp_unrot"][0] / p1000_rec["ci95_cp_rot"][1]
            self.assertGreater(exp_lb_1000, 1.0)
            self.assertAlmostEqual(f1["fig01b_4st_unrot_over_rot_lb95"]["y"][1], exp_lb_1000, places=12)

            # Verify exact unclamped Clopper-Pearson lower CI in live artist readback (P1-1):
            # 3ST Rot 500 GeV has k=2/2650 -> ci95_cp[0] = 0.00009141 < 1e-4 (0.01%), MUST match unclamped!
            r500_3 = summary["configs"]["3st_rot"]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["by_energy"]["500"]
            self.assertAlmostEqual(f1["fig01a_3st_rot_pos"]["y_lo"][0], r500_3["ci95_cp"][0], places=12)

            # Spot-check all 4 diagnostic panels (including bars + UL95) in Fig 2
            f2 = pct[FIG02_ID]
            for cid in (
                "fig02a_3st_rot_post_pos",
                "fig02a_3st_rot_pre_pos",
                "fig02a_4st_rot_post_ul95",
                "fig02b_3st_rot_full_station_good95_pos",
                "fig02b_3st_rot_inclusive_good95_pos",
                "fig02b_3st_rot_all_reconstructed_pos",
                "fig02b_3st_rot_mup",
                "fig02b_3st_rot_mum",
                "fig02c_3st_rot_obs_over_kf_gauss",
                "fig02c_3st_rot_obs_over_l2b_gauss",
                "fig02c_4st_rot_obs_over_kf_gauss",
                "fig02d_radial_thin_si_bars",
                "fig02d_radial_frame_bars",
                "fig02d_prior_default_bars",
                "fig02d_prior_x100_bars",
                "fig02d_prior_x10k_bars",
                "fig02d_mc24_3st_fwd_bars",
                "fig02d_mc24_3st_fwd_ul95",
                "fig02d_mc24_4st_fwd_bars",
                "fig02d_mc24_4st_fwd_ul95",
            ):
                self.assertIn(cid, f2, f"Missing reconciled curve {cid} in fig02")

    def test_cli_entrypoint_and_submitter_flag_contract(self) -> None:
        """Verify CLI matches `scripts/submit_stage15_charge_misid.py` and runs end-to-end."""
        sub_src = (REPO_ROOT / "scripts" / "submit_stage15_charge_misid.py").read_text(encoding="utf-8")
        m = re.search(r"FIGURES_CMD=\((.*?)\)", sub_src, flags=re.DOTALL)
        self.assertIsNotNone(m, "Could not locate FIGURES_CMD in submit_stage15_charge_misid.py")
        flags = set(re.findall(r"--[a-z0-9-]+", m.group(1)))
        self.assertEqual(flags, {"--summary-json", "--output-dir"})

        parser = build_arg_parser()
        ns = parser.parse_args(
            ["--summary-json", "/tmp/cm.json", "--output-dir", "/tmp/out", "--allow-style-fallback"]
        )
        self.assertEqual(ns.summary_json, Path("/tmp/cm.json"))
        self.assertEqual(ns.output_dir, Path("/tmp/out"))
        self.assertTrue(ns.allow_style_fallback)

        summary = build_synthetic_charge_misid_summary()
        extra_args = [] if HAS_FASER_STYLE else ["--allow-style-fallback"]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sum_p = root / "charge_misid_summary.json"
            out_dir = root / "figures"
            sum_p.write_text(json.dumps(summary), encoding="utf-8")

            rc = figures_main(["--summary-json", str(sum_p), "--output-dir", str(out_dir), *extra_args])
            self.assertEqual(rc, 0)
            for fname in (
                f"{FIG01_ID}.png",
                f"{FIG01_ID}.pdf",
                f"{FIG02_ID}.png",
                f"{FIG02_ID}.pdf",
                REPORT_PDF_NAME,
                "figures_index.json",
                "bin_counts.json",
            ):
                self.assertTrue((out_dir / fname).is_file(), f"Missing CLI output: {fname}")

            with self.assertRaises(FileNotFoundError):
                figures_main(["--summary-json", str(root / "missing.json"), "--output-dir", str(out_dir), *extra_args])

    def test_non_tautological_artist_readback_catches_perturbations(self) -> None:
        """Prove ReconciliationTracker reads live Matplotlib Line2D, ErrorbarContainer, and BarContainer geometry."""
        fig, ax = plt.subplots()
        x = np.array([100.0, 1000.0, 5000.0], dtype=np.float64)
        y = np.array([0.002, 0.015, 0.110], dtype=np.float64)

        # 1. Line2D ydata perturbation caught
        (ln,) = ax.plot(x, y * 100.0)
        ln.set_ydata(y * 100.0 * (1.0 + 1.0e-8))
        tr_l = ReconciliationTracker()
        tr_l.record_line("p_line", [ln], x, y, y_scale=100.0)
        self.assertGreater(tr_l.max_rel_diff, RECONCILIATION_TOL)

        # 2. ErrorbarContainer two-sided CI vertical segment perturbation caught
        elo = y * 0.20
        ehi = y * 0.30
        eb = ax.errorbar(x, y * 100.0, yerr=[elo * 100.0, ehi * 100.0], fmt="o-")
        segs = eb.lines[2][0].get_segments()
        segs_bad = [s.copy() for s in segs]
        segs_bad[1][1, 1] *= 1.0 + 1.0e-8
        eb.lines[2][0].set_segments(segs_bad)
        tr_e = ReconciliationTracker()
        tr_e.record_line("p_eb_ci", eb, x, y, ref_err_lo=elo, ref_err_hi=ehi, y_scale=100.0)
        self.assertGreater(tr_e.max_rel_diff, RECONCILIATION_TOL)

        # Truncated segment count raises AssertionError
        eb.lines[2][0].set_segments(segs[:-1])
        with self.assertRaises(AssertionError):
            ReconciliationTracker().record_line("short_eb", eb, x, y, ref_err_lo=elo, ref_err_hi=ehi, y_scale=100.0)

        # 3. uplims=True (95% CL UL arrow) segment perturbation caught
        ul_y = np.array([0.0012, 0.0011, 0.0010], dtype=np.float64)
        alen = ul_y * 0.36
        eb_u = ax.errorbar(x * 0.955, ul_y * 100.0, yerr=alen * 100.0, uplims=True, fmt="_")
        usegs = eb_u.lines[2][0].get_segments()
        usegs_bad = [s.copy() for s in usegs]
        usegs_bad[0][0, 1] *= 1.0 + 1.0e-8
        eb_u.lines[2][0].set_segments(usegs_bad)
        tr_u = ReconciliationTracker()
        tr_u.record_line(
            "p_ul95", eb_u, x, ul_y, ref_err_lo=alen, ref_err_hi=np.zeros_like(alen), x_scale=0.955, y_scale=100.0
        )
        self.assertGreater(tr_u.max_rel_diff, RECONCILIATION_TOL)

        # 3b. lolims=True (>=95% CL LB arrow) segment perturbation caught
        lb_y = np.array([0.30, 2.25, 4.10], dtype=np.float64)
        lb_up = lb_y * 0.55
        eb_l = ax.errorbar(x * 1.03, lb_y, yerr=lb_up, lolims=True, fmt="_")
        lsegs = eb_l.lines[2][0].get_segments()
        lsegs_bad = [s.copy() for s in lsegs]
        lsegs_bad[1][1, 1] *= 1.0 + 1.0e-8
        eb_l.lines[2][0].set_segments(lsegs_bad)
        tr_lb = ReconciliationTracker()
        tr_lb.record_line(
            "p_lb95", eb_l, x, lb_y, ref_err_lo=np.zeros_like(lb_up), ref_err_hi=lb_up, x_scale=1.03
        )
        self.assertGreater(tr_lb.max_rel_diff, RECONCILIATION_TOL)

        # 4. BarContainer height AND errorbar segment perturbation caught
        bars = ax.bar([0.0, 1.0, 2.0], y * 100.0, yerr=[elo * 100.0, ehi * 100.0])
        bars[2].set_height(y[2] * 100.0 * (1.0 + 1.0e-8))
        tr_bh = ReconciliationTracker()
        tr_bh.record_bars("p_bar_h", bars, y, y_scale=100.0, ref_err_lo=elo, ref_err_hi=ehi)
        self.assertGreater(tr_bh.max_rel_diff, RECONCILIATION_TOL)

        bars[2].set_height(y[2] * 100.0)
        bsegs = bars.errorbar.lines[2][0].get_segments()
        bsegs_bad = [s.copy() for s in bsegs]
        bsegs_bad[1][0, 1] *= 1.0 + 1.0e-8
        bars.errorbar.lines[2][0].set_segments(bsegs_bad)
        tr_be = ReconciliationTracker()
        tr_be.record_bars("p_bar_err", bars, y, y_scale=100.0, ref_err_lo=elo, ref_err_hi=ehi)
        self.assertGreater(tr_be.max_rel_diff, RECONCILIATION_TOL)

        plt.close(fig)

    def test_zero_points_empty_summary_raises_assertion_error(self) -> None:
        """Empty summary with 0 plotted points MUST fail fast with AssertionError."""
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(AssertionError):
                generate_all_figures({}, Path(td) / "figs", allow_style_fallback=not HAS_FASER_STYLE)

    def test_zero_y_clipping_explicit_math_ylabel_and_extreme_regimes(self) -> None:
        """Verify zero marker y-clipping, unclamped ci95_cp[0] for rate < 0.01%, low ratios, & dynamic legend."""
        summary = build_synthetic_charge_misid_summary()
        # Inject extreme non-Gaussian tail excess (2500.0) and low ratio (0.08 < 0.15) in Panel (c)
        r500 = summary["configs"]["3st_rot"]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["by_energy"]["500"]
        r500["benchmarks"]["p_kf_gauss"] = 2.0e-5
        r500["benchmarks"]["obs_over_kf_gauss"] = 2500.0
        r5000 = summary["configs"]["3st_rot"]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["by_energy"]["5000"]
        r5000["benchmarks"]["p_kf_gauss"] = 0.05
        r5000["benchmarks"]["obs_over_kf_gauss"] = 0.08
        # Inject low ratio (< 0.25) in Panel B to verify no bottom floor clipping (P1-3)
        summary["paired_comparisons"]["3st_rot_vs_unrot"]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["by_energy"]["5000"]["unrot_over_rot"] = 0.12
        # Inject rate < 0.01% (k=1/25000 -> rate=0.004%, ci_lo=0.000101%) in MC24 Panel (d) (P1-1)
        mc_100_300 = binomial_rate_record(1, 25000)
        summary["mc24_s15_b3"]["combined_100116_100117"]["modes"]["3station_forward"]["p_bins"][3].update(mc_100_300)
        # Strip companion prior arms to verify dynamic Panel (d) legend omits absent Prior x10^2 / x10^4 (P2-3)
        summary["companion_arms"]["arms"] = {}

        inspected: dict[str, dict[str, object]] = {}
        orig_save = cmisid_figs._save_fig

        def _inspect_save(fig, out_dir, pdf_report, fig_id, title, reference, idx_rows, tracker):
            ylabels: list[str] = []
            legend_labels: list[list[str]] = []
            ylims: list[tuple[float, float]] = []
            for ax_idx, ax in enumerate(fig.axes):
                ylabels.append(ax.get_ylabel())
                y0, y1 = ax.get_ylim()
                ylims.append((y0, y1))
                leg = ax.get_legend()
                legend_labels.append([t.get_text() for t in leg.get_texts()] if leg is not None else [])
                # Collect errorbar caplines (which may legitimately lie off-scale for exact unclamped ci_lo)
                caplines: set[int] = set()
                for cont in ax.containers:
                    if hasattr(cont, "lines") and len(cont.lines) >= 2:
                        for cl in cont.lines[1]:
                            caplines.add(id(cl))
                    eb_attr = getattr(cont, "errorbar", None)
                    if eb_attr is not None and hasattr(eb_attr, "lines") and len(eb_attr.lines) >= 2:
                        for cl in eb_attr.lines[1]:
                            caplines.add(id(cl))
                for ln in ax.get_lines():
                    if ln.get_transform() != ax.transData or id(ln) in caplines:
                        continue
                    yd = np.asarray(ln.get_ydata(), dtype=np.float64)
                    fin = yd[np.isfinite(yd)]
                    if fin.size == 0:
                        continue
                    self.assertGreaterEqual(
                        float(np.min(fin)),
                        y0 * (1.0 - 1.0e-9),
                        f"Bottom y-clipping in {fig_id} ax={ax_idx}: min={np.min(fin)} < y0={y0}",
                    )
                    self.assertLessEqual(
                        float(np.max(fin)),
                        y1 * (1.0 + 1.0e-9),
                        f"Top y-clipping in {fig_id} ax={ax_idx}: max={np.max(fin)} > y1={y1}",
                    )
            inspected[fig_id] = {"ylabels": ylabels, "legend_labels": legend_labels, "ylims": ylims}
            return orig_save(fig, out_dir, pdf_report, fig_id, title, reference, idx_rows, tracker)

        cmisid_figs._save_fig = _inspect_save
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = Path(td) / "figs"
                idx = generate_all_figures(summary, out_dir, allow_style_fallback=not HAS_FASER_STYLE)
                self.assertTrue(idx["reconciliation_passed_le_1e12"])
                self.assertEqual(idx["n_figures"], 2)
                bc = json.loads((out_dir / "bin_counts.json").read_text(encoding="utf-8"))
                # Verify k=1/25000 bar in Panel (d) preserves exact unclamped ci95_cp[0] (NOT deleted to y!)
                mc3_bars = bc["plotted_curve_tables"][FIG02_ID]["fig02d_mc24_3st_fwd_bars"]
                self.assertAlmostEqual(mc3_bars["y"][0], mc_100_300["rate"], places=12)
                self.assertAlmostEqual(mc3_bars["y_lo"][0], mc_100_300["ci95_cp"][0], places=12)
                self.assertLess(mc3_bars["y_lo"][0], mc3_bars["y"][0] * 0.1)
        finally:
            cmisid_figs._save_fig = orig_save

        self.assertEqual(inspected[FIG01_ID]["ylabels"][0], Y_LABEL_MISID)
        self.assertEqual(inspected[FIG02_ID]["ylabels"][0], Y_LABEL_MISID)
        self.assertEqual(inspected[FIG02_ID]["ylabels"][1], Y_LABEL_MISID)
        self.assertEqual(inspected[FIG02_ID]["ylabels"][3], Y_LABEL_MISID)
        # Verify low-ratio axes expanded below old 0.25 / 0.15 clamps
        self.assertLess(inspected[FIG01_ID]["ylims"][1][0], 0.12)
        self.assertLess(inspected[FIG02_ID]["ylims"][2][0], 0.08)
        # Verify Panel (d) legend omits absent Prior x10^2 / x10^4 entries
        pan_d_leg = " | ".join(inspected[FIG02_ID]["legend_labels"][3])
        self.assertNotIn("10^2", pan_d_leg)
        self.assertNotIn("10^4", pan_d_leg)

    def test_all_p_gauss_below_threshold_and_all_energies_pull_callout(self) -> None:
        """Verify Panel (c) degrades cleanly when 0 points pass P_Gauss >= 1e-5 and labels All Energies pull window."""
        summary = build_synthetic_charge_misid_summary()
        for cfg in ("3st_rot", "3st_unrot", "4st_rot", "4st_unrot"):
            by_e = summary["configs"][cfg]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["by_energy"]
            for rec in by_e.values():
                rec["benchmarks"]["p_kf_gauss"] = 1.0e-9
                rec["benchmarks"]["p_l2b_gauss"] = 1.0e-9
            wins = summary["flipped_track_forensics"][cfg]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["windows"]
            wins["all_energies"] = {
                "flipped": {
                    "n_tracks": 10,
                    "pull_classification": {
                        "n_pull_valid": 10, "n_pull_le_3": 8, "frac_pull_le_3": 0.8,
                        "n_pull_gt_3": 2, "frac_pull_gt_3": 0.2, "n_pull_gt_5": 1, "frac_pull_gt_5": 0.1,
                    },
                }
            }
            wins["high_p_1000_5000"]["flipped"]["pull_classification"] = {
                "n_pull_valid": 0, "n_pull_le_3": 0, "frac_pull_le_3": None,
                "n_pull_gt_3": 0, "frac_pull_gt_3": None, "n_pull_gt_5": 0, "frac_pull_gt_5": None,
            }

        panel_c_texts: list[str] = []
        orig_save = cmisid_figs._save_fig

        def _capture(fig, out_dir, pdf_report, fig_id, title, reference, idx_rows, tracker):
            if fig_id == FIG02_ID:
                panel_c_texts.extend(t.get_text() for t in fig.axes[2].texts)
            return orig_save(fig, out_dir, pdf_report, fig_id, title, reference, idx_rows, tracker)

        cmisid_figs._save_fig = _capture
        try:
            with tempfile.TemporaryDirectory() as td:
                idx = generate_all_figures(summary, Path(td) / "figs_pg", allow_style_fallback=not HAS_FASER_STYLE)
                self.assertTrue(idx["reconciliation_passed_le_1e12"])
        finally:
            cmisid_figs._save_fig = orig_save

        joined = "\n".join(panel_c_texts)
        self.assertIn("No points with", joined)
        self.assertIn("All Energies", joined)
        self.assertNotIn("(1–5 TeV)", joined)

    def test_producer_to_consumer_e2e_with_stage15_charge_misid(self) -> None:
        """Real producer->consumer E2E: run `stage15_charge_misid.py` on synthetic ROOT shards and render figures."""
        import awkward as ak
        import uproot

        def _write_gun_shard(shard_dir: Path, shard_id: str, shard_hash: int, arm_specs: list[tuple[int, str, bool]], beam_p: float) -> None:
            shard_dir.mkdir(parents=True, exist_ok=True)
            rows_per_pair = 40
            cols: dict[str, list[object]] = {
                "shard_hash": [], "source_entry": [], "event_nr": [], "scan_mode": [], "beam_p_GeV": [],
                "pdg": [], "q_true": [], "p_truth_GeV": [], "qop_truth_GeVinv": [],
                "x0_F_mm": [], "y0_F_mm": [], "s1_x_F_mm": [], "s1_y_F_mm": [],
                "arm_id": [], "stage": [], "frame_rot": [], "has_track": [], "refit_ok": [],
                "is_good95": [], "n_meas": [], "n_outliers": [], "n_holes": [], "ndf": [],
                "chi2_ndof": [], "rmax_hit_mm": [], "n_maj_hits": [], "purity": [],
                "q_reco": [], "qop_fit": [], "err_qop_fit": [], "res_qop_norm": [], "pull_qop_true": [],
                "p_reco_GeV": [], "wafer_vol_vec": [],
            }
            arms_summary: dict[str, object] = {}
            for aid, aname, is_4st in arm_specs:
                st_dict: dict[str, object] = {}
                for sid in (0, 1):
                    n_g95 = 0
                    n_mis = 0
                    for ev in range(rows_per_pair):
                        q_t = 1 if (ev % 2 == 0) else -1
                        pdg = -13 if q_t == 1 else 13
                        is_rot = "unrot" not in aname
                        flip = (beam_p >= 1000.0) and ((ev < (4 if not is_rot else 2)) if not is_4st else (ev < (2 if not is_rot else 1)))
                        q_r = -q_t if flip else q_t
                        qop_t = float(q_t) / beam_p
                        qop_f = float(q_r) / (beam_p * 1.05)
                        err_q = abs(qop_t) * 0.25
                        pull = (qop_f - qop_t) / err_q
                        vols = [2, 25, 27, 29] if is_4st else [25, 27, 29]
                        n_g95 += 1
                        if flip:
                            n_mis += 1
                        cols["shard_hash"].append(shard_hash)
                        cols["source_entry"].append(ev)
                        cols["event_nr"].append(ev)
                        cols["scan_mode"].append(1 if is_4st else 0)
                        cols["beam_p_GeV"].append(beam_p)
                        cols["pdg"].append(pdg)
                        cols["q_true"].append(q_t)
                        cols["p_truth_GeV"].append(beam_p)
                        cols["qop_truth_GeVinv"].append(qop_t)
                        cols["x0_F_mm"].append(20.0 if ev % 2 == 0 else 55.0)
                        cols["y0_F_mm"].append(0.0)
                        cols["s1_x_F_mm"].append(20.0 if ev % 2 == 0 else 55.0)
                        cols["s1_y_F_mm"].append(0.0)
                        cols["arm_id"].append(aid)
                        cols["stage"].append(sid)
                        cols["frame_rot"].append(1 if is_rot else 0)
                        cols["has_track"].append(1)
                        cols["refit_ok"].append(1)
                        cols["is_good95"].append(1)
                        cols["n_meas"].append(24 if is_4st else 18)
                        cols["n_outliers"].append(0)
                        cols["n_holes"].append(0)
                        cols["ndf"].append(19 if is_4st else 13)
                        cols["chi2_ndof"].append(1.1)
                        cols["rmax_hit_mm"].append(30.0 if ev % 2 == 0 else 65.0)
                        cols["n_maj_hits"].append(24 if is_4st else 18)
                        cols["purity"].append(1.0)
                        cols["q_reco"].append(q_r)
                        cols["qop_fit"].append(qop_f)
                        cols["err_qop_fit"].append(err_q)
                        cols["res_qop_norm"].append((qop_f - qop_t) / abs(qop_t))
                        cols["pull_qop_true"].append(pull)
                        cols["p_reco_GeV"].append(abs(1.0 / qop_f))
                        cols["wafer_vol_vec"].append(vols)
                    st_dict[str(sid)] = {"n_good95": n_g95, "n_charge_misid": n_mis}
                arms_summary[aname] = {"arm_id": aid, "stages": st_dict}

            with uproot.recreate(shard_dir / "compact.root") as rf:
                branch_data: dict[str, object] = {}
                for k, vals in cols.items():
                    if k == "wafer_vol_vec":
                        branch_data[k] = ak.Array(vals)
                    elif k == "shard_hash":
                        branch_data[k] = np.asarray(vals, dtype=np.uint64)
                    elif k in ("q_true", "q_reco", "stage", "frame_rot", "has_track", "refit_ok", "is_good95"):
                        branch_data[k] = np.asarray(vals, dtype=np.int8)
                    elif k in ("arm_id", "scan_mode", "n_meas", "n_outliers", "n_holes", "ndf", "n_maj_hits"):
                        branch_data[k] = np.asarray(vals, dtype=np.int16)
                    elif k in ("source_entry", "event_nr", "pdg"):
                        branch_data[k] = np.asarray(vals, dtype=np.int32)
                    else:
                        branch_data[k] = np.asarray(vals, dtype=np.float64)
                rf["tracks_s13"] = branch_data
            (shard_dir / "summary.json").write_text(
                json.dumps({"status": "ok", "shard_id": shard_id, "n_events": rows_per_pair, "arms": arms_summary}),
                encoding="utf-8",
            )

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            b1_dir = root / "b1"
            b2_dir = root / "b2"
            mc_dir = root / "mc"
            out_ana = root / "ana"
            out_fig = root / "fig"
            _write_gun_shard(b1_dir / "s_p100", "b1_p100", 101, [(0, "rot_3st_fwd", False), (4, "unrot_3st_fwd", False)], 100.0)
            _write_gun_shard(b1_dir / "s_p3500", "b1_p3500", 102, [(0, "rot_3st_fwd", False), (4, "unrot_3st_fwd", False)], 3500.0)
            _write_gun_shard(b2_dir / "s_p100", "b2_p100", 201, [(5, "rot_4st_fwd", True), (8, "unrot_4st_fwd", True)], 100.0)
            _write_gun_shard(b2_dir / "s_p3500", "b2_p3500", 202, [(5, "rot_4st_fwd", True), (8, "unrot_4st_fwd", True)], 3500.0)

            for dsid in ("100116", "100117"):
                sdir = mc_dir / dsid / f"{dsid}_s00"
                sdir.mkdir(parents=True, exist_ok=True)
                (sdir / "summary.json").write_text(
                    json.dumps({"status": "ok", "file_id": f"{dsid}_f00", "skip_events": 0, "nevents": 200}),
                    encoding="utf-8",
                )
                for mname in ("3station_forward", "3station_backward", "4station_ift_forward", "4station_ift_backward"):
                    (sdir / f"{mname}_metrics.json").write_text(
                        json.dumps({
                            "status": "ok",
                            "counts": {
                                "charge_denom": 180, "charge_misid": 2,
                                "charge_pos_denom": 180 if dsid == "100116" else 0,
                                "charge_pos_misid": 2 if dsid == "100116" else 0,
                                "charge_neg_denom": 180 if dsid == "100117" else 0,
                                "charge_neg_misid": 2 if dsid == "100117" else 0,
                                "n_events": 200, "n_fid_total": 190, "n_fid_reco": 180,
                                "n_tracks_good95_primary": 180, "n_tracks_invalid_qop": 0, "n_tracks_refit_failed": 0,
                            },
                            "p_bins": [
                                {"label": "<20", "p_low": 0.0, "p_high": 20.0, "charge_denom": 60, "charge_misid": 0},
                                {"label": ">300", "p_low": 300.0, "p_high": 1e9, "charge_denom": 120, "charge_misid": 2},
                            ],
                        }),
                        encoding="utf-8",
                    )

            run_charge_misid_analysis(
                b1_dir=b1_dir,
                b2_dir=b2_dir,
                mc24_dir=mc_dir,
                stage15_summary_path=None,
                expected_b1_shards=2,
                expected_b2_shards=2,
                expected_mc24_shards=2,
                output_dir=out_ana,
                workers=1,
                allow_partial=True,
            )
            extra = [] if HAS_FASER_STYLE else ["--allow-style-fallback"]
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                rc = figures_main(["--summary-json", str(out_ana / "charge_misid_summary.json"), "--output-dir", str(out_fig), *extra])
            self.assertEqual(rc, 0)
            mpl_warns = [w for w in caught if "matplotlib" in str(w.filename).lower()]
            self.assertEqual(mpl_warns, [], f"Unexpected Matplotlib warnings in E2E: {[str(w.message) for w in mpl_warns]}")
            idx = json.loads((out_fig / "figures_index.json").read_text(encoding="utf-8"))
            self.assertTrue(idx["reconciliation_passed_le_1e12"])
            self.assertGreater(idx["total_points_checked"], 100)
            n_pages = len(re.findall(rb"/Type\s*/Page\b", (out_fig / REPORT_PDF_NAME).read_bytes()))
            self.assertEqual(n_pages, 2)

    def test_all_zero_4st_rot_regime_clean_ul95_and_lb95(self) -> None:
        """Verify clean rendering & <=1e-12 reconciliation when 4ST Rot has k_misid == 0 across all 14 energies."""
        summary = build_synthetic_charge_misid_summary()
        for st_name in ("post_refit_ckf1", "pre_refit_ckf"):
            for sel_name in ("full_station_good95", "inclusive_good95", "all_reconstructed"):
                sel_block = summary["configs"]["4st_rot"]["stages"][st_name]["selections"][sel_name]
                for ek, rec in sel_block["by_energy"].items():
                    denom = 351 if ek == "10" else int(rec["denom"])
                    zero_rec = binomial_rate_record(0, denom, n_q_reco_zero_or_invalid=0)
                    rec.update(zero_rec)
                    rec["mup"] = binomial_rate_record(0, denom // 2, n_q_reco_zero_or_invalid=0)
                    rec["mum"] = binomial_rate_record(0, denom - denom // 2, n_q_reco_zero_or_invalid=0)
                    rec["benchmarks"]["obs_over_kf_gauss"] = None
                    rec["benchmarks"]["obs_over_l2b_gauss"] = None
                sel_block["pooled"]["high_p_1000_5000"].update(binomial_rate_record(0, 12000))
                sel_block["pooled"]["high_p_1000_5000"]["mup"] = binomial_rate_record(0, 6000)
                sel_block["pooled"]["high_p_1000_5000"]["mum"] = binomial_rate_record(0, 6000)
                sel_block["pooled"]["high_p_1000_5000"]["charge_asymmetry"]["fisher_exact_p"] = 1.0

        for ek, rec in summary["paired_comparisons"]["4st_rot_vs_unrot"]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["by_energy"].items():
            rec["n_rot_flip_unrot_ok"] = 0
            rec["n_both_flip"] = 0
            rec["p_rot"] = 0.0
            rec["unrot_over_rot"] = None
        for ek, rec in summary["cross_topology"]["3st_rot_vs_4st_rot"]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["by_energy"].items():
            rec["k_4st"] = 0
            rec["rate_4st"] = 0.0
            rec["3st_over_4st"] = None

        f4_win = summary["flipped_track_forensics"]["4st_rot"]["stages"]["post_refit_ckf1"]["selections"]["full_station_good95"]["windows"]["high_p_1000_5000"]
        f4_win["flipped"]["n_tracks"] = 0
        f4_win["flipped"]["pull_classification"] = {
            "n_pull_valid": 0, "n_pull_le_3": 0, "frac_pull_le_3": None,
            "n_pull_gt_3": 0, "frac_pull_gt_3": None, "n_pull_gt_5": 0, "frac_pull_gt_5": None,
        }
        f4_win["radial_breakdown"]["by_abs_s1_x_mm"]["thin_si_lt_45"] = binomial_rate_record(0, 7000)
        f4_win["radial_breakdown"]["by_abs_s1_x_mm"]["frame_ge_45"] = binomial_rate_record(0, 5250)
        # Also test sub-floor 4ST CRLB Gaussian (< 1e-2% everywhere for realistic 4ST lever arm 1.58e-5 * p)
        p_grid = summary["theory_benchmarks"]["crlb_grid_40pt"]["p_grid_GeV"]
        l2b_4_small = [math.hypot(0.0115, 1.58e-5 * float(p)) for p in p_grid]
        summary["theory_benchmarks"]["crlb_grid_40pt"]["4st_pb"]["L2b_width_mix_iqr68"] = l2b_4_small
        summary["theory_benchmarks"]["crlb_grid_40pt"]["4st_pb"]["p_l2b_gauss"] = [
            gaussian_charge_misid_prob(s) for s in l2b_4_small
        ]

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "figs_zero4"
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                idx = generate_all_figures(summary, out_dir, allow_style_fallback=not HAS_FASER_STYLE)
            mpl_warns = [w for w in caught if "matplotlib" in str(w.filename).lower()]
            self.assertEqual(mpl_warns, [], f"Unexpected Matplotlib warnings: {[str(w.message) for w in mpl_warns]}")
            self.assertTrue(idx["reconciliation_passed_le_1e12"])
            bc = json.loads((out_dir / "bin_counts.json").read_text(encoding="utf-8"))
            f1 = bc["plotted_curve_tables"][FIG01_ID]
            self.assertNotIn("fig01a_4st_rot_pos", f1)
            self.assertNotIn("fig01a_crlb_4st_l2b_gauss", f1)
            self.assertEqual(f1["fig01a_4st_rot_ul95"]["n_points"], 14)
            self.assertIn("fig01b_4st_unrot_over_rot_lb95", f1)
            self.assertIn("fig01b_3st_rot_over_4st_rot_lb95", f1)
            f2 = bc["plotted_curve_tables"][FIG02_ID]
            self.assertIn("fig02a_4st_rot_pre_ul95", f2)
            self.assertIn("fig02d_radial_thin_si_ul95", f2)
            self.assertIn("fig02d_radial_frame_ul95", f2)


if __name__ == "__main__":
    unittest.main()
