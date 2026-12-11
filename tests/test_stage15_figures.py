#!/usr/bin/env python3
"""Unit & visual-pipeline regression tests for Stage 15 Module M5 (`analysis/stage15_figures.py`)."""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys
import tempfile
import unittest

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import analysis.stage15_figures as s15_figs  # noqa: E402
from analysis.stage15_figures import (  # noqa: E402
    ENERGIES_14PT_GEV,
    EXTRAPOLATION_STATIONS,
    HAS_FASER_STYLE,
    MC24_DATASETS,
    P_BIN_LABELS,
    RECONCILIATION_ENERGIES_10_100_GEV,
    RECONCILIATION_TOL,
    REPORT_PDF_NAME,
    TOPOLOGY_ENERGIES_10_60_GEV,
    ReconciliationTracker,
    _aggregate_material_blocks,
    _ci_triple,
    _pick_wilson_triple,
    _resolve_l2a_closure_source,
    _sanitize_json,
    _wilson_triple,
    build_arg_parser,
    generate_all_figures,
    main as figures_main,
)


def _ci(val: float, err: float) -> dict[str, float]:
    se = err / 1.959963984540054
    return {
        "value": float(val),
        "se": float(se),
        "ci_lo": float(val - err),
        "ci_hi": float(val + err),
        "err_lo": float(err),
        "err_hi": float(err),
    }


def _wilson(rate: float, n: int = 2800) -> dict[str, float | int]:
    k = int(round(rate * n))
    err = 1.96 * math.sqrt(max(rate * (1.0 - rate), 1.0e-6) / max(n, 1))
    return {
        "k": k,
        "n": n,
        "rate": float(rate),
        "ci_lo": float(max(0.0, rate - err)),
        "ci_hi": float(min(1.0, rate + err)),
        "err_lo": float(min(rate, err)),
        "err_hi": float(min(1.0 - rate, err)),
    }


def _theory_3st_mix(p: float) -> float:
    return math.hypot(0.0124, 5.8e-5 * p)


def _theory_4st_mix(p: float) -> float:
    # Complete FASERNU-04 + I4 Pb straggling: < 3ST across all 10-5000 GeV, ~0.28x at TeV
    ms_4 = 0.0110 + 0.0011 * math.exp(-p / 45.0)
    meas_4 = 1.58e-5 * p
    return math.hypot(ms_4, meas_4)


def _make_waterfall(p_gev: float, regime: str, is_4st: bool, vals: list[float]) -> dict[str, object]:
    if is_4st:
        keys = [
            ("L0_4st_uniform", "L0 Uniform 4ST\n(M=24, B=0.482T, L=4.29m)"),
            ("L1_4st_pb", "L1 4ST Clustered\n+ 18.05 X0 Pb"),
            ("L2a_G4", "L2a Exact 3D Field\n& 2D G4 Material (mixIQR)"),
            ("L2b_width", "L2b 2-Strip Charge\nSharing (mixIQR)"),
            ("L2b_sandwich", "L2b Misspecified-KF\nSandwich (mixIQR)"),
            ("L3_calypso_4st_s15", "L3 Calypso 4ST S15\n(Full-4ST IQR68/2)"),
        ]
    else:
        keys = [
            ("L0_3st_uniform", "L0 Uniform 3ST\n(M=18, B=0.474T, L=2.38m)"),
            ("L1_3st_clustered", "L1 3ST Clustered\n(S2-Localized MS)"),
            ("L2a_G4", "L2a Exact 3D Field\n& 2D G4 Material (mixIQR)"),
            ("L2b_width", "L2b 2-Strip Charge\nSharing (mixIQR)"),
            ("L2b_sandwich", "L2b Misspecified-KF\nSandwich (mixIQR)"),
            ("L3_calypso_3st_s15", "L3 Calypso 3ST S15\n(Full-3ST IQR68/2)"),
        ]
    anchors = [{"key": k, "label": lbl, "value": float(v)} for (k, lbl), v in zip(keys, vals)]
    steps = []
    prod = 1.0
    for i in range(1, len(vals)):
        fac = vals[i] / vals[i - 1]
        prod *= fac
        steps.append(
            {
                "step_index": i,
                "from_stage": keys[i - 1][0],
                "to_stage": keys[i][0],
                "label": keys[i][1],
                "value_before": float(vals[i - 1]),
                "value_after": float(vals[i]),
                "factor": float(fac),
                "pct_change": float((fac - 1.0) * 100.0),
            }
        )
    target = vals[-1] / vals[0]
    return {
        "p_GeV": float(p_gev),
        "regime": regime,
        "units": "dimensionless p * sigma(q/p)",
        "anchors": anchors,
        "steps": steps,
        "l2a_acts_over_g4_ratio": 0.945 if p_gev <= 60 else 0.985,
        "estimators_final": {
            "iqr68_half": {
                "value": float(vals[-1]),
                "final_step_factor": float(vals[-1] / vals[-2]),
                "product_all_factors": float(prod),
                "target_emp_over_l0": float(target),
                "closure_abs_diff": float(abs(prod - target)),
            },
            "sigma_core": {"value": float(vals[-1] * 1.02), "closure_abs_diff": 0.0},
            "rms": {"value": float(vals[-1] * 1.14), "closure_abs_diff": 0.0},
        },
    }


def build_synthetic_stage15_artifacts() -> tuple[dict[str, object], dict[str, object]]:
    """Build complete synthetic `(stage15_summary, bin_counts)` matching `stage15_analyze.py --mode full`."""
    p_dense = np.geomspace(10.0, 5000.0, 40)
    dense_3_mix = [_theory_3st_mix(float(p)) for p in p_dense]
    dense_4_mix = [_theory_4st_mix(float(p)) for p in p_dense]
    dense_3_rms = [v * 1.24 for v in dense_3_mix]
    dense_4_rms = [v * 1.22 for v in dense_4_mix]
    dense_3_vor = [v * 1.065 for v in dense_3_rms]
    dense_4_vor = [v * 1.055 for v in dense_4_rms]
    dense_4o3 = [v4 / v3 for v4, v3 in zip(dense_4_mix, dense_3_mix)]

    c3_rot_full: dict[str, object] = {}
    c3_unrot_full: dict[str, object] = {}
    c4_rot_full: dict[str, object] = {}
    c4_unrot_full: dict[str, object] = {}
    c3_rot_incl: dict[str, object] = {}
    c4_rot_incl: dict[str, object] = {}

    scan3_rot_by_e: dict[str, object] = {}
    scan4_rot_by_e: dict[str, object] = {}

    ru_3st_kf: dict[str, object] = {}
    ru_3st_ckf: dict[str, object] = {}
    ru_4st_kf: dict[str, object] = {}
    ru_4st_ckf: dict[str, object] = {}
    st4o3_paired: dict[str, object] = {}

    l2a_cl_3: dict[str, object] = {}
    l2a_cl_4: dict[str, object] = {}
    arm_del_3: dict[str, object] = {}
    arm_del_4: dict[str, object] = {}
    rim_3_e: dict[str, object] = {}
    rim_4_e: dict[str, object] = {}
    reconcil_3_e: dict[str, object] = {}
    reconcil_4_e: dict[str, object] = {}

    for p in ENERGIES_14PT_GEV:
        pk = f"{p:.0f}"
        t3 = _theory_3st_mix(p)
        t4 = _theory_4st_mix(p)

        eta_3 = 1.18 + 0.04 * math.exp(-p / 120.0)
        eta_4 = 1.15 + 0.05 * math.exp(-p / 100.0)
        iqr_3r = t3 * eta_3
        iqr_3u = iqr_3r * (1.07 + 0.36 * (p / (p + 380.0)))
        iqr_4r = t4 * eta_4
        iqr_4u = iqr_4r * (1.08 + 0.38 * (p / (p + 350.0)))

        # Inclusive vs Full-Station jump at 10 GeV (Anomaly 2: 1.88% -> 1.32%)
        iqr_4r_incl = 0.0188 if math.isclose(p, 10.0) else (iqr_4r * (1.0 + 0.12 * math.exp(-(p - 10.0) / 14.0)))
        iqr_3r_incl = iqr_3r * (1.0 + 0.03 * math.exp(-(p - 10.0) / 20.0))

        pull_3_s15 = 1.03 + 0.02 * math.exp(-p / 60.0)
        pull_4_s15 = 1.04 + 0.03 * math.exp(-p / 50.0)
        pull_3_s14 = 1.05 + 0.16 * math.exp(-p / 40.0)
        pull_4_s14 = 1.06 + 0.23 * math.exp(-p / 40.0)

        def _make_emp(iqr_v: float, eta_v: float, pull_v: float, kap_v: float, n_tr: int, is_4: bool) -> dict[str, object]:
            iqr_c = _ci(iqr_v, iqr_v * 0.025)
            return {
                "beam_p_GeV": float(p),
                "n_events_total": int(n_tr + 120),
                "n_tracks": int(n_tr),
                "n_selected": int(n_tr),
                "eff": _wilson(n_tr / (n_tr + 120), n_tr + 120),
                "iqr68": iqr_c,
                "iqr68_ci95": [iqr_c["ci_lo"], iqr_c["ci_hi"]],
                "core3s": _ci(iqr_v * 1.02, iqr_v * 0.026),
                "rms": _ci(iqr_v * 1.14, iqr_v * 0.030),
                "pull_iqr68": _ci(pull_v, 0.022),
                "kappa_kf": {
                    "source": "per_track:crlb_2a_acts_qop",
                    "mean": _ci(kap_v, 0.005),
                    "median": float(kap_v - 0.002),
                    "ratio_of_means": float(kap_v),
                },
                "kappa_kf_summary": {
                    "source": "per_track:crlb_2a_acts_qop",
                    "mean": _ci(kap_v, 0.005),
                    "median": float(kap_v - 0.002),
                    "ratio_of_means": float(kap_v),
                },
                "one_minus_lambda": _ci(1.0002 if p <= 100 else 0.9996, 0.0018),
                "shrinkage": {
                    "one_minus_lambda_core": _ci(1.0002 if p <= 100 else 0.9996, 0.0018),
                    "one_minus_lambda_median": _ci(1.0000, 0.0022),
                },
                "z_crlb": {
                    "crlb_2b_width_g4_qop": {
                        "iqr68_half": _ci(eta_v * 0.985, 0.024),
                        "sigma_core": _ci(eta_v, 0.025),
                    }
                },
                "bias_mup": {"n": n_tr // 2, "median": _ci(-0.0335 / p, 0.0006)},
                "bias_mum": {"n": n_tr // 2, "median": _ci(+0.0335 / p, 0.0006)},
                "per_track_mix_iqr68": float(iqr_v / (eta_v * 0.98)),
                "eta_grid_mix": _ci(eta_v, 0.028),
                "eta_grid_in_bore_mix": _ci(eta_v * 1.01, 0.028),
                "eta_per_track_mix": _ci(eta_v * 0.98, 0.027),
                "n_meas_mean": 22.9 if is_4 else 17.8,
                "n_ift_mean": 5.65 if is_4 else 0.0,
                "FB": 0,
            }

        c3_rot_full[pk] = _make_emp(iqr_3r, eta_3, pull_3_s15, 0.996, 2650, False)
        c3_unrot_full[pk] = _make_emp(iqr_3u, iqr_3u / t3, pull_3_s15 * 1.04, 1.008, 2600, False)
        c4_rot_full[pk] = _make_emp(iqr_4r, eta_4, pull_4_s15, 0.998, 2400 if p > 10 else 1550, True)
        c4_unrot_full[pk] = _make_emp(iqr_4u, iqr_4u / t4, pull_4_s15 * 1.04, 1.010, 2350 if p > 10 else 1500, True)
        c3_rot_incl[pk] = _make_emp(iqr_3r_incl, iqr_3r_incl / t3, pull_3_s15, 0.996, 2750, False)
        c4_rot_incl[pk] = _make_emp(iqr_4r_incl, iqr_4r_incl / t4, pull_4_s15 * 1.02, 0.998, 2900, True)

        scan3_rot_by_e[pk] = c3_rot_full[pk]
        scan4_rot_by_e[pk] = c4_rot_full[pk]

        ru_3st_kf[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2550, "iqr68_ratio": _ci(iqr_3r / iqr_3u, 0.015)}
        ru_3st_ckf[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2550, "iqr68_ratio": _ci((iqr_3r * 1.02) / (iqr_3u * 1.03), 0.016)}
        ru_4st_kf[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2300, "iqr68_ratio": _ci(iqr_4r / iqr_4u, 0.015)}
        ru_4st_ckf[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2300, "iqr68_ratio": _ci((iqr_4r * 1.02) / (iqr_4u * 1.03), 0.016)}
        st4o3_paired[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2280, "iqr68_ratio": _ci(iqr_4r / iqr_3r, 0.017)}

        # Stage 14 -> Stage 15 material closure
        r14_3 = 0.74 + 0.24 * (p / (p + 220.0))
        r15_3 = 0.935 + 0.055 * (p / (p + 220.0))
        r14_4 = 0.72 + 0.26 * (p / (p + 200.0))
        r15_4 = 0.938 + 0.052 * (p / (p + 200.0))
        l2a_cl_3[pk] = {"beam_p_GeV": p, "s14_L2a_ACTS_over_G4": r14_3, "s15_L2a_ACTS_over_G4": r15_3, "delta_ratio": r15_3 - r14_3}
        l2a_cl_4[pk] = {"beam_p_GeV": p, "s14_L2a_ACTS_over_G4": r14_4, "s15_L2a_ACTS_over_G4": r15_4, "delta_ratio": r15_4 - r14_4}

        arm_del_3[pk] = {
            "beam_p_GeV": p,
            "pull_qop_s14": pull_3_s14,
            "pull_qop_s15": pull_3_s15,
            "delta_pull_qop": pull_3_s15 - pull_3_s14,
            "kappa_kf_s14": 0.985,
            "kappa_kf_s15": 0.996,
            "delta_kappa_kf": 0.011,
        }
        arm_del_4[pk] = {
            "beam_p_GeV": p,
            "pull_qop_s14": pull_4_s14,
            "pull_qop_s15": pull_4_s15,
            "delta_pull_qop": pull_4_s15 - pull_4_s14,
            "kappa_kf_s14": 0.982,
            "kappa_kf_s15": 0.998,
            "delta_kappa_kf": 0.016,
        }

        rim_rat_3 = 0.86 + 0.08 * (p / (p + 400.0))
        rim_rat_4 = 0.82 + 0.10 * (p / (p + 400.0))
        rim_3_e[pk] = {
            "beam_p_GeV": p,
            "stage15_rim": {"n_tracks": 420, "iqr68": _ci(iqr_3r * 1.05, iqr_3r * 0.05), "pull_iqr68": _ci(1.04, 0.04)},
            "baseline_rim": {"n_tracks": 410, "iqr68": _ci(iqr_3r * 1.05 / rim_rat_3, iqr_3r * 0.06), "pull_iqr68": _ci(1.32, 0.05)},
            "iqr68_ratio_s15_over_baseline": _ci(rim_rat_3, 0.035),
            "delta_pull_qop": -0.28,
        }
        rim_4_e[pk] = {
            "beam_p_GeV": p,
            "stage15_rim": {"n_tracks": 380, "iqr68": _ci(iqr_4r * 1.06, iqr_4r * 0.05), "pull_iqr68": _ci(1.05, 0.04)},
            "baseline_rim": {"n_tracks": 370, "iqr68": _ci(iqr_4r * 1.06 / rim_rat_4, iqr_4r * 0.06), "pull_iqr68": _ci(1.38, 0.05)},
            "iqr68_ratio_s15_over_baseline": _ci(rim_rat_4, 0.035),
            "delta_pull_qop": -0.33,
        }

        # Stage 14 -> 15 Anomaly 1 reconciliation
        s15_rms_3 = t3 * 1.24
        s14_vor_3 = s15_rms_3 * 1.065
        s15_rms_4 = t4 * 1.22
        s14_vor_4 = s15_rms_4 * 1.055
        reconcil_3_e[pk] = {
            "beam_p_GeV": p,
            "s14_rms_voronoi_L2b_width": s14_vor_3,
            "s15_rms_2d_L2b_width": s15_rms_3,
            "s15_mix_iqr68_2d_L2b_width": t3,
            "voronoi_to_2d_rms_ratio": s15_rms_3 / s14_vor_3,
            "voronoi_to_2d_rms_pct_shift": (s15_rms_3 / s14_vor_3 - 1.0) * 100.0,
            "rms_to_mix_iqr68_ratio": t3 / s15_rms_3,
            "rms_to_mix_iqr68_pct_shift": (t3 / s15_rms_3 - 1.0) * 100.0,
            "total_s15_mix_over_s14_rms_ratio": t3 / s14_vor_3,
            "total_pct_shift": (t3 / s14_vor_3 - 1.0) * 100.0,
            "emp_rot_iqr68_full_station": iqr_3r,
            "emp_rot_iqr68_inclusive": iqr_3r_incl,
            "eta_old_s14_rms": iqr_3r / s14_vor_3,  # ~0.91 < 1.00 artifactual dip!
            "eta_mid_s15_rms_2d": iqr_3r / s15_rms_3,
            "eta_new_s15_mix_2d": iqr_3r / t3,  # ~1.20 > 1.00 restored!
        }
        reconcil_4_e[pk] = {
            "beam_p_GeV": p,
            "s14_rms_voronoi_L2b_width": s14_vor_4,
            "s15_rms_2d_L2b_width": s15_rms_4,
            "s15_mix_iqr68_2d_L2b_width": t4,
            "voronoi_to_2d_rms_ratio": s15_rms_4 / s14_vor_4,
            "voronoi_to_2d_rms_pct_shift": (s15_rms_4 / s14_vor_4 - 1.0) * 100.0,
            "rms_to_mix_iqr68_ratio": t4 / s15_rms_4,
            "rms_to_mix_iqr68_pct_shift": (t4 / s15_rms_4 - 1.0) * 100.0,
            "total_s15_mix_over_s14_rms_ratio": t4 / s14_vor_4,
            "total_pct_shift": (t4 / s14_vor_4 - 1.0) * 100.0,
            "emp_rot_iqr68_full_station": iqr_4r,
            "emp_rot_iqr68_inclusive": iqr_4r_incl,
            "eta_old_s14_rms": iqr_4r / s14_vor_4,
            "eta_mid_s15_rms_2d": iqr_4r / s15_rms_4,
            "eta_new_s15_mix_2d": iqr_4r / t4,
        }

    # Topology breakdown 10-60 GeV
    topo_fracs_map = {
        "10": (0.49, 0.44, 0.04, 0.03),
        "15": (0.76, 0.19, 0.03, 0.02),
        "25": (0.91, 0.05, 0.02, 0.02),
        "40": (0.95, 0.02, 0.015, 0.015),
        "60": (0.97, 0.01, 0.01, 0.01),
    }
    i4_strag_map = {"10": 0.003094, "15": 0.002362, "25": 0.001693, "40": 0.001307, "60": 0.001087}
    topo_fwd_by_e: dict[str, object] = {}
    bwd_vs_fwd: dict[str, object] = {}
    eloss_10_60: dict[str, object] = {}

    for p in TOPOLOGY_ENERGIES_10_60_GEV:
        pk = f"{p:.0f}"
        f_full, f_nos3, f_nos12, f_noift = topo_fracs_map[pk]
        n_inc = 3000
        iqr_full = c4_rot_full[pk]["iqr68"]
        iqr_incl = c4_rot_incl[pk]["iqr68"]
        rel_shift = 0.0335 / p
        topo_fwd_by_e[pk] = {
            "beam_p_GeV": p,
            "n_events_total": 4200,
            "n_inclusive_good95": n_inc,
            "partition_sum_verified": True,
            "inclusive_iqr68": iqr_incl,
            "full_station_iqr68": iqr_full,
            "full_over_inclusive_iqr68": iqr_full["value"] / iqr_incl["value"],
            "topologies": {
                "full_4st": {
                    "n_tracks": int(round(n_inc * f_full)),
                    "fraction_of_inclusive": _wilson(f_full, n_inc),
                    "acceptance_of_events": _wilson(f_full * 0.75, 4200),
                    "iqr68": iqr_full,
                    "bias_mup": {"n": 750, "median": _ci(-rel_shift * 0.96, 0.0005)},
                    "bias_mum": {"n": 750, "median": _ci(+rel_shift * 1.02, 0.0005)},
                },
                "no_s3": {
                    "n_tracks": int(round(n_inc * f_nos3)),
                    "fraction_of_inclusive": _wilson(f_nos3, n_inc),
                    "acceptance_of_events": _wilson(f_nos3 * 0.75, 4200),
                    "iqr68": _ci(iqr_full["value"] * 2.1, iqr_full["value"] * 0.09),
                },
                "no_s1_s2": {
                    "n_tracks": int(round(n_inc * f_nos12)),
                    "fraction_of_inclusive": _wilson(f_nos12, n_inc),
                    "acceptance_of_events": _wilson(f_nos12 * 0.75, 4200),
                    "iqr68": _ci(iqr_full["value"] * 1.8, iqr_full["value"] * 0.12),
                },
                "no_ift": {
                    "n_tracks": int(round(n_inc * f_noift)),
                    "fraction_of_inclusive": _wilson(f_noift, n_inc),
                    "acceptance_of_events": _wilson(f_noift * 0.75, 4200),
                    "iqr68": c3_rot_full[pk]["iqr68"],
                },
            },
        }
        bwd_vs_fwd[pk] = {
            "beam_p_GeV": p,
            "fwd_full_4st_iqr68": iqr_full,
            "bwd_full_4st_iqr68": _ci(iqr_full["value"] * 1.008, iqr_full["err_lo"] * 1.02),
            "fwd_inclusive_iqr68": iqr_incl,
            "bwd_inclusive_iqr68": _ci(iqr_incl["value"] * 1.012, iqr_incl["err_lo"] * 1.02),
            "paired_bwd_over_fwd_full_4st": {"iqr68_ratio": _ci(1.008, 0.012)},
            "paired_bwd_over_fwd_inclusive": {"iqr68_ratio": _ci(1.012, 0.014)},
        }
        eloss_10_60[pk] = {
            "beam_p_GeV": p,
            "i4_full_iqr68_GeV": i4_strag_map[pk] * p,
            "i4_rel_straggling": i4_strag_map[pk],
            "bethe_vs_median_rel_mag": rel_shift,
            "expected_bias_mup_qop": -rel_shift,
            "expected_bias_mum_qop": +rel_shift,
        }

    # MC24 100116 & 100117 3-Way Comparison (100k evts)
    mc24_ds: dict[str, object] = {}
    mc24_3way: dict[str, object] = {}
    for dsid in MC24_DATASETS:
        ext_st = {
            st: {
                "branches_present": True,
                "n_tracks": 45000,
                "n_valid": int(round(45000 * r)),
                "valid_rate": _wilson(r, 45000),
                "n_good95": 41000,
                "n_good95_valid": int(round(41000 * min(0.999, r + 0.005))),
                "good95_valid_rate": _wilson(min(0.999, r + 0.005), 41000),
            }
            for st, r in (("VetoNu", 0.992), ("VetoStation1", 0.985), ("VetoStation2", 0.982), ("Trig", 0.978))
        }
        mc24_ds[dsid] = {
            "dataset_id": dsid,
            "n_shards": 50,
            "total_events": 50000,
            "phys": {"4station_ift_merge": {"extrapolation_telemetry": {"present": True, "stations": ext_st}}},
        }
        mc24_3way[dsid] = {
            "modes": {
                "3station_forward": {
                    "eff_s12": 0.912, "eff_s14": 0.913, "eff_s15": 0.915,
                    "fake_rate_s12": 0.042, "fake_rate_s14": 0.041, "fake_rate_s15": 0.040,
                    "qop_res_iqr68_s12": 0.062, "qop_res_iqr68_s14": 0.061, "qop_res_iqr68_s15": 0.059,
                    "pull_qop_iqr68_s12": 1.18, "pull_qop_iqr68_s14": 1.17, "pull_qop_iqr68_s15": 1.02,
                    "qop_res_by_p": {lbl: {"iqr68_s12": 0.06, "iqr68_s14": 0.06, "iqr68_s15": 0.058} for lbl in P_BIN_LABELS},
                },
                "4station_ift_forward": {
                    "eff_s12": 0.774, "eff_s14": 0.818, "eff_s15": 0.822,
                    "fake_rate_s12": 0.152, "fake_rate_s14": 0.106, "fake_rate_s15": 0.102,
                    "qop_res_iqr68_s12": 0.058, "qop_res_iqr68_s14": 0.044, "qop_res_iqr68_s15": 0.042,
                    "pull_qop_iqr68_s12": 1.62, "pull_qop_iqr68_s14": 1.24, "pull_qop_iqr68_s15": 1.03,
                    "qop_res_by_p": {lbl: {"iqr68_s12": 0.055, "iqr68_s14": 0.044, "iqr68_s15": 0.042} for lbl in P_BIN_LABELS},
                },
                "4station_ift_backward": {
                    "eff_s12": 0.762, "eff_s14": 0.812, "eff_s15": 0.816,
                    "fake_rate_s12": 0.160, "fake_rate_s14": 0.112, "fake_rate_s15": 0.108,
                    "qop_res_iqr68_s12": 0.061, "qop_res_iqr68_s14": 0.045, "qop_res_iqr68_s15": 0.043,
                    "pull_qop_iqr68_s12": 1.58, "pull_qop_iqr68_s14": 1.23, "pull_qop_iqr68_s15": 1.04,
                    "qop_res_by_p": {},
                },
            },
            "phys": {
                "4station_ift_merge": {
                    "eff_s12": 0.871, "eff_s14": 0.904, "eff_s15": 0.907,
                    "qop_res_iqr68_s12": 0.055, "qop_res_iqr68_s14": 0.043, "qop_res_iqr68_s15": 0.041,
                }
            },
        }

    comb_extrap = {
        st: {
            "branches_present": True,
            "n_tracks": 90000,
            "n_valid": int(round(90000 * r)),
            "valid_rate": _wilson(r, 90000),
            "n_good95": 82000,
            "n_good95_valid": int(round(82000 * min(0.999, r + 0.005))),
            "good95_valid_rate": _wilson(min(0.999, r + 0.005), 82000),
        }
        for st, r in (("VetoNu", 0.992), ("VetoStation1", 0.985), ("VetoStation2", 0.982), ("Trig", 0.978))
    }

    summary = {
        "metadata": {
            "schema_version": 1,
            "mode": "full",
            "frame": "physical_faser_F",
            "zero_duplicate_event_keys_verified": True,
        },
        "theory": {
            "crlb_grid_stage15": {
                "present": True,
                "p_grid_GeV": p_dense.tolist(),
                "3st": {"aperture_mix_iqr68": {"L2b_width": dense_3_mix}, "aperture_rms": {"L2b_width": dense_3_rms}},
                "4st_pb": {"aperture_mix_iqr68": {"L2b_width": dense_4_mix}, "aperture_rms": {"L2b_width": dense_4_rms}},
                "fourst_over_threest_crlb_mix_iqr68": {"p_grid_GeV": p_dense.tolist(), "L2b_width": dense_4o3},
            },
            "waterfalls": {
                "4st": {
                    "present": True,
                    "arm": "rot_4st_fwd__post_refit_ckf1",
                    "selection": "full_station_good95",
                    "regimes": {
                        "pb_screened_15GeV": _make_waterfall(15.0, "Pb-Screened (15 GeV)", True, [0.0078, 0.0115, 0.0121, 0.0118, 0.0123, 0.0138]),
                        "ms_dominated_60GeV": _make_waterfall(60.0, "MS-Dominated (60 GeV)", True, [0.0082, 0.0112, 0.0119, 0.0114, 0.0119, 0.0135]),
                        "meas_dominated_2000GeV": _make_waterfall(2000.0, "Meas.-Dominated (2000 GeV)", True, [0.0285, 0.0320, 0.0345, 0.0315, 0.0332, 0.0385]),
                    },
                },
                "3st": {
                    "present": True,
                    "arm": "rot_3st_fwd__post_refit_ckf1",
                    "selection": "full_station_good95",
                    "regimes": {
                        "low_p_15GeV": _make_waterfall(15.0, "Low-p MS (15 GeV)", False, [0.0102, 0.0125, 0.0130, 0.0125, 0.0131, 0.0151]),
                        "ms_dominated_60GeV": _make_waterfall(60.0, "MS-Dominated (60 GeV)", False, [0.0106, 0.0131, 0.0138, 0.0129, 0.0135, 0.0156]),
                        "meas_dominated_2000GeV": _make_waterfall(2000.0, "Meas.-Dominated (2000 GeV)", False, [0.0950, 0.1140, 0.1220, 0.1160, 0.1210, 0.1380]),
                    },
                },
            },
            "stage14_vs_stage15_reconciliation": {
                "present": True,
                "energies_10_100_GeV": list(RECONCILIATION_ENERGIES_10_100_GEV),
                "p_grid_GeV": p_dense.tolist(),
                "by_topology": {
                    "3st": {
                        "by_energy": reconcil_3_e,
                        "by_energy_10_100": {f"{p:.0f}": reconcil_3_e[f"{p:.0f}"] for p in RECONCILIATION_ENERGIES_10_100_GEV},
                        "dense": {
                            "p_grid_GeV": p_dense.tolist(),
                            "s14_rms_voronoi_L2b_width": dense_3_vor,
                            "s15_rms_2d_L2b_width": dense_3_rms,
                            "s15_mix_iqr68_2d_L2b_width": dense_3_mix,
                        },
                    },
                    "4st_pb": {
                        "by_energy": reconcil_4_e,
                        "by_energy_10_100": {f"{p:.0f}": reconcil_4_e[f"{p:.0f}"] for p in RECONCILIATION_ENERGIES_10_100_GEV},
                        "dense": {
                            "p_grid_GeV": p_dense.tolist(),
                            "s14_rms_voronoi_L2b_width": dense_4_vor,
                            "s15_rms_2d_L2b_width": dense_4_rms,
                            "s15_mix_iqr68_2d_L2b_width": dense_4_mix,
                        },
                    },
                },
            },
        },
        "six_curves": {
            "frame": "physical_faser_F",
            "observable": "p_truth * sigma(q/p)",
            "primary_selection": "full_station_good95",
            "energies_14pt_GeV": list(ENERGIES_14PT_GEV),
            "curves": {
                "3st_crlb_l2b_width_mix_iqr68": {
                    "is_theory_bound": True,
                    "p_grid_GeV": p_dense.tolist(),
                    "dense_L2b_width_mix_iqr68": dense_3_mix,
                    "by_energy": {f"{p:.0f}": {"beam_p_GeV": p, "L2b_width_mix_iqr68": _theory_3st_mix(p)} for p in ENERGIES_14PT_GEV},
                },
                "3st_rot_kf": {"by_energy": c3_rot_full},
                "3st_unrot_kf": {"by_energy": c3_unrot_full},
                "4st_crlb_l2b_width_mix_iqr68": {
                    "is_theory_bound": True,
                    "p_grid_GeV": p_dense.tolist(),
                    "dense_L2b_width_mix_iqr68": dense_4_mix,
                    "by_energy": {f"{p:.0f}": {"beam_p_GeV": p, "L2b_width_mix_iqr68": _theory_4st_mix(p)} for p in ENERGIES_14PT_GEV},
                },
                "4st_rot_kf": {"by_energy": c4_rot_full},
                "4st_unrot_kf": {"by_energy": c4_unrot_full},
            },
            "paired_ratios_full_station": {
                "rot_over_unrot_3st_kf": {"present": True, "by_energy": ru_3st_kf},
                "rot_over_unrot_3st_ckf": {"present": True, "by_energy": ru_3st_ckf},
                "rot_over_unrot_4st_kf": {"present": True, "by_energy": ru_4st_kf},
                "rot_over_unrot_4st_ckf": {"present": True, "by_energy": ru_4st_ckf},
                "st4_over_st3_rot_kf_paired": {"present": True, "by_energy": st4o3_paired},
                "st4_over_st3_crlb_mix_iqr68": {"p_grid_GeV": p_dense.tolist(), "L2b_width": dense_4o3},
            },
            "inclusive_good95_curves": {
                "3st_rot_kf": {"by_energy": c3_rot_incl},
                "4st_rot_kf": {"by_energy": c4_rot_incl},
            },
        },
        "scan3st_s15_b1": {
            "batch_label": "S15-B1_scan3st",
            "n_shards": 112,
            "total_events": 39200,
            "selections": {
                "full_station_good95": {"arms": {"rot_3st_fwd__post_refit_ckf1": {"by_energy": scan3_rot_by_e}}}
            },
        },
        "scan4st_s15_b2": {
            "batch_label": "S15-B2_scan4st",
            "n_shards": 140,
            "total_events": 43400,
            "selections": {
                "full_station_good95": {"arms": {"rot_4st_fwd__post_refit_ckf1": {"by_energy": scan4_rot_by_e}}}
            },
        },
        "topology_breakdown_10_60": {
            "present": True,
            "energies_GeV": list(TOPOLOGY_ENERGIES_10_60_GEV),
            "arms": {"rot_4st_fwd": {"present": True, "by_energy": topo_fwd_by_e}},
            "rot_4st_bwd_vs_fwd": bwd_vs_fwd,
            "eloss_benchmarks": {
                "source": "embedded_stage11_analytical_eloss_table",
                "acts_bethe_vs_g4_median_shift_MeV": 33.5,
                "by_energy_10_60": eloss_10_60,
            },
        },
        "material_closure_s14_vs_s15": {
            "present": True,
            "l2a_acts_over_g4": {
                "primary_method": "per_track_median",
                "3st": l2a_cl_3,
                "4st_pb": l2a_cl_4,
                "by_method": {
                    "per_track_median": {"3st": l2a_cl_3, "4st_pb": l2a_cl_4},
                    "inner_bore_r50": {"3st": l2a_cl_3, "4st_pb": l2a_cl_4},
                },
            },
            "arm_deltas": {
                "3st": {
                    "arm": "rot_3st_fwd__post_refit_ckf1",
                    "selections": {"full_station_good95": {"baseline_selection": "inclusive_good95", "by_energy": arm_del_3}},
                },
                "4st": {
                    "arm": "rot_4st_fwd__post_refit_ckf1",
                    "selections": {"full_station_good95": {"baseline_selection": "inclusive_good95", "by_energy": arm_del_4}},
                },
            },
            "outer_bore_rim_80_95mm": {
                "rim_window_mm": [80.0, 95.0],
                "3st": {"present": True, "baseline_present": True, "selections": {"full_station_good95": {"by_energy": rim_3_e}}},
                "4st": {"present": True, "baseline_present": True, "selections": {"full_station_good95": {"by_energy": rim_4_e}}},
            },
        },
        "mc24_s15_b3": {
            "present": True,
            "datasets_checked": list(MC24_DATASETS),
            "total_shards": 100,
            "total_events": 100000,
            "expected_total_events": 100000,
            "duplicate_event_keys": 0,
            "datasets": mc24_ds,
            "comparison_3way": mc24_3way,
            "combined_4st_merge_extrapolation": comb_extrap,
        },
        "microscopic_hits": {"3st": {"present": False}, "4st": {"present": False}},
        "gates": {"all_passed": True},
    }

    # Complete 24-surface ACTS S15 + G4 FASERNU-04 material_profiles matching `stage15_analyze.py`
    # Realistic SCT full-grid median_tx0=0.040 vs clean (25,0) tx0_at_25_0=0.00730 (3x=0.0219!)
    # and Trigger vol=20 (tx0_at_25_0=0.034751) vs staggered vol=23 (tx0_at_25_0=0.0)!
    acts_surfaces: list[dict[str, object]] = []
    for vol in (2, 25, 27, 29):
        for lay in (2, 4, 6):
            acts_surfaces.append(
                {
                    "volume": vol, "layer": lay, "approach": 1, "sensitive": 0,
                    "n_nonzero_bins": 7200, "mean_tx0": 0.0315, "median_tx0": 0.0400, "max_tx0": 0.145,
                    "tx0_at_25_0": 0.00730, "tx0_at_0_0": 0.01120,
                }
            )
    for vol, tx0, tx0_25 in (
        (4, 0.058257, 0.058257), (7, 0.058257, 0.058257), (9, 17.819590, 17.819590),
        (11, 0.058257, 0.058257), (14, 0.058257, 0.058257),
        (16, 0.001677, 0.001677), (17, 0.005178, 0.005178), (18, 0.007070, 0.007070),
        (20, 0.034751, 0.034751), (23, 0.034751, 0.0),
        (26, 0.003632, 0.003632), (28, 0.003632, 0.003632),
    ):
        acts_surfaces.append(
            {
                "volume": vol, "layer": 2, "approach": 0, "sensitive": 1,
                "n_nonzero_bins": 4, "mean_tx0": tx0, "median_tx0": tx0, "max_tx0": tx0,
                "tx0_at_25_0": tx0_25, "tx0_at_0_0": tx0_25,
            }
        )

    bin_counts = {
        "schema_version": 1,
        "mode": "full",
        "s15_b1_scan3st": {"dummy_hist": {"n": 100}},
        "material_profiles": {
            "present": True,
            "g4_2d": {
                "schema_version": 2,
                "block_totals_at_25_0": {
                    "B0_IFT_core": 0.02165, "B0_IFT_air": 0.00027,
                    "B1_VetoPb": 18.05274,
                    "B2_Dip0Trig": 0.04870,
                    "B3_S1_core": 0.02165, "B3_S1_air": 0.00027,
                    "B4_Dip1Air": 0.00363,
                    "B5_S2_core": 0.02165, "B5_S2_air": 0.00027,
                    "B6_Dip2Air": 0.00363,
                    "B7_S3_core": 0.02165, "B7_S3_air": 0.00027,
                },
            },
            "acts_s15": {
                "n_nonzero_surfaces": len(acts_surfaces),
                "surfaces": acts_surfaces,
            },
        },
    }
    return summary, bin_counts


class TestStage15Figures(unittest.TestCase):
    """End-to-end rendering, real `faser-mpl-style` activation, and artist-readback verification."""

    def test_render_all_6_figures_and_6page_pdf(self) -> None:
        summary, bin_counts = build_synthetic_stage15_artifacts()
        allow_fb = not HAS_FASER_STYLE

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "figures"
            idx = generate_all_figures(
                summary,
                out_dir,
                bin_counts=bin_counts,
                allow_style_fallback=allow_fb,
            )

            self.assertEqual(idx["faser_mpl_style_active"], HAS_FASER_STYLE)
            self.assertEqual(idx["n_figures"], 6)
            self.assertEqual(len(idx["figures"]), 6)
            self.assertTrue(idx["reconciliation_passed_le_1e12"])
            self.assertLessEqual(idx["reconciliation_max_rel_diff"], RECONCILIATION_TOL)
            self.assertGreater(idx["total_reconciliation_points_checked"], 800)

            expected_ids = [
                "fig01_6curve_gluckstern_hero",
                "fig02_material_completion_closure",
                "fig03_low_energy_topology_and_eloss",
                "fig04_golden_sanity_and_waterfall",
                "fig05_mc24_100k_validation",
                "fig06_theory_estimator_reconciliation",
            ]
            self.assertEqual([r["fig_id"] for r in idx["figures"]], expected_ids)

            for row in idx["figures"]:
                self.assertGreater(row["reconciliation_points_checked"], 0)
                self.assertLessEqual(row["reconciliation_max_rel_diff"], RECONCILIATION_TOL)
                png_p = Path(row["png"])
                pdf_p = Path(row["pdf"])
                self.assertTrue(png_p.is_file(), f"Missing PNG: {png_p}")
                self.assertTrue(pdf_p.is_file(), f"Missing PDF: {pdf_p}")
                self.assertGreater(png_p.stat().st_size, 20000)
                self.assertGreater(pdf_p.stat().st_size, 5000)

            rep_pdf = out_dir / REPORT_PDF_NAME
            self.assertTrue(rep_pdf.is_file())
            n_pages = len(re.findall(rb"/Type\s*/Page\b", rep_pdf.read_bytes()))
            self.assertEqual(n_pages, 6, f"Expected exact 6 pages in report PDF, got {n_pages}")

            # Verify strict JSON outputs
            idx_loaded = json.loads((out_dir / "figures_index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx_loaded["n_figures"], 6)
            bc_loaded = json.loads((out_dir / "bin_counts.json").read_text(encoding="utf-8"))
            pct = bc_loaded["plotted_curve_tables"]
            self.assertEqual(set(pct.keys()), set(expected_ids))

            # Spot-check mandatory reconciled curves across all 6 figures
            f1 = pct["fig01_6curve_gluckstern_hero"]
            for k in (
                "fig01a_3st_crlb_l2b_width_mix_iqr68",
                "fig01a_4st_crlb_l2b_width_mix_iqr68",
                "fig01a_4st_forbidden_band",
                "fig01a_3st_rot_kf",
                "fig01a_3st_unrot_kf",
                "fig01a_4st_rot_kf",
                "fig01a_4st_unrot_kf",
                "fig01b_3st_rot_kf_eta_grid_mix",
                "fig01b_3st_rot_kf_eta_per_track_mix",
                "fig01b_4st_rot_kf_eta_grid_mix",
                "fig01b_4st_rot_kf_eta_per_track_mix",
                "fig01c_rot_over_unrot_3st_kf",
                "fig01c_rot_over_unrot_4st_kf",
                "fig01c_st4_over_st3_rot_kf_paired",
                "fig01c_st4_over_st3_crlb_mix_iqr68",
            ):
                self.assertIn(k, f1, f"Missing reconciled curve {k} in fig01")

            f2 = pct["fig02_material_completion_closure"]
            for k in (
                "fig02a_3st_s14_L2a_ACTS_over_G4",
                "fig02a_3st_s15_L2a_ACTS_over_G4",
                "fig02a_4st_pb_s15_L2a_ACTS_over_G4",
                "fig02b_3st_pull_qop_s15",
                "fig02b_4st_pull_qop_s15",
                "fig02c_rim_iqr_ratio_4st",
                "fig02c_rim_pull_4st_stage15_rim",
                "fig02d_tx0_g4_25_0",
                "fig02d_tx0_acts_s15",
            ):
                self.assertIn(k, f2, f"Missing reconciled curve {k} in fig02")

            # Verify fig02d used exact tx0_at_25_0 (~0.0219/station, NOT 0.120 full-grid median!)
            self.assertAlmostEqual(f2["fig02d_tx0_acts_s15"]["y"][0], 3 * 0.00730, places=5)
            # And B2_Dip0Trig excludes staggered vol=23 (tx0_at_25_0 == 0.0 -> ~0.04868, NOT 0.0834!)
            self.assertAlmostEqual(f2["fig02d_tx0_acts_s15"]["y"][2], 0.001677 + 0.005178 + 0.007070 + 0.034751, places=5)

            f3 = pct["fig03_low_energy_topology_and_eloss"]
            for k in (
                "fig03a_4st_rot_kf_incl",
                "fig03a_4st_rot_kf_full",
                "fig03b_topo_frac_full_4st",
                "fig03b_topo_frac_no_s3",
                "fig03b_full4st_acceptance",
                "fig03c_fwd_full_4st_iqr68",
                "fig03c_bwd_full_4st_iqr68",
                "fig03d_i4_straggling_band",
                "fig03d_theory_bias_mup",
                "fig03d_emp_full4st_bias_mup",
            ):
                self.assertIn(k, f3, f"Missing reconciled curve {k} in fig03")

            f4 = pct["fig04_golden_sanity_and_waterfall"]
            for k in (
                "fig04a_kappa_3st_rot_kf",
                "fig04a_kappa_4st_rot_kf",
                "fig04b_one_minus_lambda_4st",
                "fig04b_z_crlb_4st",
                "fig04c_rot_over_unrot_3st_ckf",
                "fig04c_rot_over_unrot_4st_kf",
                "fig04d_wf4_15GeV",
                "fig04d_wf4_60GeV",
                "fig04d_wf4_2000GeV",
                "fig04d_wf3_2000GeV",
            ):
                self.assertIn(k, f4, f"Missing reconciled curve {k} in fig04")

            f5 = pct["fig05_mc24_100k_validation"]
            for k in (
                "fig05a_eff_s12",
                "fig05a_eff_s14",
                "fig05a_eff_s15",
                "fig05b_fake_s15",
                "fig05c_pull_s15",
                "fig05c_iqr68_s15",
                "fig05d_extrap_combined_good95",
            ):
                self.assertIn(k, f5, f"Missing reconciled curve {k} in fig05")

            f6 = pct["fig06_theory_estimator_reconciliation"]
            for k in (
                "fig06a_3st_s14_rms_voronoi",
                "fig06a_3st_s15_rms_2d",
                "fig06a_3st_s15_mix_2d",
                "fig06a_band_voronoi_fix",
                "fig06a_band_mix_iqr_fix",
                "fig06a_3st_emp_full",
                "fig06b_3st_eta_old",
                "fig06b_3st_eta_new",
                "fig06b_4st_eta_new",
            ):
                self.assertIn(k, f6, f"Missing reconciled curve {k} in fig06")

    def test_cli_entrypoint_and_same_path_bin_counts_safety(self) -> None:
        summary, bin_counts = build_synthetic_stage15_artifacts()
        extra_args = [] if HAS_FASER_STYLE else ["--allow-style-fallback"]

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sum_p = root / "stage15_summary.json"
            out_dir = root / "figures"
            out_dir.mkdir(parents=True, exist_ok=True)
            # Deliberately place input bin_counts.json at the EXACT output path (self-copy test!)
            bc_same_p = out_dir / "bin_counts.json"
            sum_p.write_text(json.dumps(summary), encoding="utf-8")
            bc_same_p.write_text(json.dumps(bin_counts), encoding="utf-8")

            rc = figures_main(
                [
                    "--summary-json", str(sum_p),
                    "--bin-counts-json", str(bc_same_p),
                    "--output-dir", str(out_dir),
                    *extra_args,
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / REPORT_PDF_NAME).is_file())
            merged_bc = json.loads(bc_same_p.read_text(encoding="utf-8"))
            self.assertIn("s15_b1_scan3st", merged_bc)
            self.assertIn("material_profiles", merged_bc)
            self.assertIn("plotted_curve_tables", merged_bc)
            self.assertEqual(len(merged_bc["plotted_curve_tables"]), 6)

            # Explicit nonexistent --bin-counts-json must fail fast with FileNotFoundError
            with self.assertRaises(FileNotFoundError):
                figures_main(
                    [
                        "--summary-json", str(sum_p),
                        "--bin-counts-json", str(root / "does_not_exist.json"),
                        "--output-dir", str(out_dir),
                        *extra_args,
                    ]
                )

    def test_wrapup_cli_flag_contract(self) -> None:
        """Verify `stage15_figures.py` accepts every CLI flag emitted by `submit_stage15_wrapup.py`."""
        wrapup_src = (REPO_ROOT / "scripts" / "submit_stage15_wrapup.py").read_text(encoding="utf-8")
        m = re.search(r"FIGURES_CMD=\((.*?)\)", wrapup_src, flags=re.DOTALL)
        self.assertIsNotNone(m, "Could not locate FIGURES_CMD block in submit_stage15_wrapup.py")
        flags = re.findall(r"--[a-z0-9-]+", m.group(1))
        self.assertEqual(set(flags), {"--summary-json", "--bin-counts-json", "--output-dir"})

        parser = build_arg_parser()
        ns = parser.parse_args(
            ["--summary-json", "/tmp/a.json", "--bin-counts-json", "/tmp/b.json", "--output-dir", "/tmp/out"]
        )
        self.assertEqual(ns.summary_json, Path("/tmp/a.json"))
        self.assertEqual(ns.bin_counts_json, Path("/tmp/b.json"))
        self.assertEqual(ns.output_dir, Path("/tmp/out"))

    def test_non_tautological_artist_readback_catches_perturbations(self) -> None:
        """Prove ReconciliationTracker reads real live Matplotlib artist geometry."""
        fig, ax = plt.subplots()
        x = np.array([10.0, 100.0, 1000.0], dtype=np.float64)
        y = np.array([0.02, 0.03, 0.05], dtype=np.float64)

        # 1. Line2D perturbation caught
        (ln,) = ax.plot(x, y)
        ln.set_ydata(y * (1.0 + 1.0e-8))
        tr_l = ReconciliationTracker()
        tr_l.record_line("p_line", [ln], x, y)
        self.assertGreater(tr_l.max_rel_diff, RECONCILIATION_TOL)

        # 2. Stacked BarContainer height AND bottom perturbation caught
        bot = np.array([0.1, 0.2, 0.3], dtype=np.float64)
        bars = ax.bar([0.0, 1.0, 2.0], y * 100.0, bottom=bot * 100.0)
        bars[1].set_height(y[1] * 100.0 * (1.0 + 1.0e-8))
        tr_b = ReconciliationTracker()
        tr_b.record_bars("p_bars_h", bars, y, y_scale=100.0, ref_bottom=bot)
        self.assertGreater(tr_b.max_rel_diff, RECONCILIATION_TOL)

        bars[1].set_height(y[1] * 100.0)
        bars[2].set_y(bot[2] * 100.0 * (1.0 + 1.0e-8))
        tr_bb = ReconciliationTracker()
        tr_bb.record_bars("p_bars_bot", bars, y, y_scale=100.0, ref_bottom=bot)
        self.assertGreater(tr_bb.max_rel_diff, RECONCILIATION_TOL)

        # 2b. BarContainer errorbar vertical segment perturbation caught
        y_err = y * 0.1
        bars_e = ax.bar([0.0, 1.0, 2.0], y * 100.0, yerr=[y_err * 100.0, y_err * 100.0])
        bsegs = bars_e.errorbar.lines[2][0].get_segments()
        bsegs_bad = [s.copy() for s in bsegs]
        bsegs_bad[1][1, 1] *= 1.0 + 1.0e-8
        bars_e.errorbar.lines[2][0].set_segments(bsegs_bad)
        tr_be = ReconciliationTracker()
        tr_be.record_bars("p_bars_err", bars_e, y, y_scale=100.0, ref_err_lo=y_err, ref_err_hi=y_err)
        self.assertGreater(tr_be.max_rel_diff, RECONCILIATION_TOL)

        # 3. PolyCollection vertex perturbation caught
        y_lo = np.full_like(y, 0.005)
        poly = ax.fill_between(x, y_lo, y)
        poly.get_paths()[0].vertices[:, 1] *= 1.0 + 1.0e-8
        tr_p = ReconciliationTracker()
        tr_p.record_poly_band("p_poly", poly, x, y_lo, y)
        self.assertGreater(tr_p.max_rel_diff, RECONCILIATION_TOL)

        # 4. ErrorbarContainer segment perturbation caught + count mismatch raises
        eb = ax.errorbar(x, y, yerr=[y * 0.1, y * 0.1], fmt="o-")
        segs = eb.lines[2][0].get_segments()
        segs_bad = [s.copy() for s in segs]
        segs_bad[1][1, 1] *= 1.0 + 1.0e-8
        eb.lines[2][0].set_segments(segs_bad)
        tr_e = ReconciliationTracker()
        tr_e.record_line("p_eb", eb, x, y, ref_err_lo=y * 0.1, ref_err_hi=y * 0.1)
        self.assertGreater(tr_e.max_rel_diff, RECONCILIATION_TOL)

        eb.lines[2][0].set_segments(segs[:-1])
        with self.assertRaises(AssertionError):
            ReconciliationTracker().record_line("short_eb", eb, x, y, ref_err_lo=y * 0.1, ref_err_hi=y * 0.1)

        plt.close(fig)

    def test_guards_extremes_fallbacks_and_zero_y_clipping(self) -> None:
        """Verify zero y-axis clipping under extremes, fallback panels, and helper guards."""
        # Helper guards
        self.assertEqual(_ci_triple({"value": 0.5, "err_lo": -0.02, "err_hi": -0.01}), (0.5, 0.0, 0.0))
        self.assertEqual(_wilson_triple({"rate": 0.9, "err_lo": -0.03, "err_hi": -0.01}), (0.9, 0.0, 0.0))
        r, _, _ = _pick_wilson_triple(
            {"good95_valid_rate": {"rate": None}, "valid_rate": _wilson(0.96, 1000)},
            ("good95_valid_rate", "valid_rate"),
        )
        self.assertAlmostEqual(r, 0.96)
        san = _sanitize_json({"ok": np.bool_(True), "n": np.int64(9), "nan": float("nan")})
        self.assertIs(san["ok"], True)
        self.assertIsNone(san["nan"])
        json.dumps(san, allow_nan=False)

        # Extreme values & fallback tests:
        # - high eta -> log scale in fig01b
        # - chimera SCT max_tx0=51.0 -> CHIMERA CHECK! warning in fig02d (NOT 0 chimeras)
        # - baseline rim absent -> fig02c fallback without stray y=1.0 line / squashed ylim
        # - partial None station in fig05d -> keeps remaining 3 stations instead of dropping all 4
        # - low extrap -> CHECK badge; fig05a bars anchored at y=0.0
        summary, bc_chimera = build_synthetic_stage15_artifacts()
        summary["six_curves"]["curves"]["4st_rot_kf"]["by_energy"]["5000"]["eta_grid_mix"] = _ci(3.2, 0.15)
        summary["mc24_s15_b3"]["combined_4st_merge_extrapolation"]["Trig"]["valid_rate"] = _wilson(0.88, 45000)
        summary["mc24_s15_b3"]["datasets"]["100116"]["phys"]["4station_ift_merge"]["extrapolation_telemetry"]["stations"]["VetoNu"]["valid_rate"] = {"rate": None}
        for topo in ("3st", "4st"):
            rim_by_e = summary["material_closure_s14_vs_s15"]["outer_bore_rim_80_95mm"][topo]["selections"]["full_station_good95"]["by_energy"]
            for row in rim_by_e.values():
                row["iqr68_ratio_s15_over_baseline"] = None
                row["baseline_rim"] = None
        # Inject SCT yoke chimera (max_tx0=51.0) & strip tx0_at_25_0 to test fallback labeling + warning badge
        for s in bc_chimera["material_profiles"]["acts_s15"]["surfaces"]:
            s.pop("tx0_at_25_0", None)
            if s["volume"] == 27 and s["layer"] == 2:
                s["max_tx0"] = 51.0

        inspected: dict[str, dict[str, object]] = {}
        orig_save = s15_figs._save_fig

        def _inspect_save(fig, out_dir, pdf_report, fig_id, title, reference, idx_rows, tracker):
            info: dict[str, object] = {"axes_checked": 0, "texts": [], "ylims": [], "legend_labels": []}
            for ax_idx, ax in enumerate(fig.axes):
                y0, y1 = ax.get_ylim()
                info["axes_checked"] = int(info["axes_checked"]) + 1
                info["ylims"].append((y0, y1))
                if fig_id == "fig01_6curve_gluckstern_hero" and ax_idx == 1:
                    info["fig01b_yscale"] = ax.get_yscale()
                for txt in ax.texts:
                    info["texts"].append(txt.get_text())
                _, ll = ax.get_legend_handles_labels()
                info["legend_labels"].extend(ll)
                for ln in ax.get_lines():
                    if ln.get_transform() != ax.transData:
                        continue
                    yd = np.asarray(ln.get_ydata(), dtype=np.float64)
                    fin = yd[np.isfinite(yd)]
                    if fin.size == 0:
                        continue
                    self.assertGreaterEqual(
                        float(np.min(fin)), y0 - 1.0e-9,
                        f"Bottom y-clipping in {fig_id} ax={ax_idx}: min={np.min(fin)} < y0={y0}",
                    )
                    self.assertLessEqual(
                        float(np.max(fin)), y1 + 1.0e-9,
                        f"Top y-clipping in {fig_id} ax={ax_idx}: max={np.max(fin)} > y1={y1}",
                    )
            inspected[fig_id] = info
            return orig_save(fig, out_dir, pdf_report, fig_id, title, reference, idx_rows, tracker)

        s15_figs._save_fig = _inspect_save
        try:
            with tempfile.TemporaryDirectory() as td:
                idx = generate_all_figures(
                    summary,
                    Path(td) / "figs",
                    bin_counts=bc_chimera,
                    allow_style_fallback=not HAS_FASER_STYLE,
                )
                self.assertEqual(idx["n_figures"], 6)
                self.assertTrue(idx["reconciliation_passed_le_1e12"])
                bc_out = json.loads((Path(td) / "figs" / "bin_counts.json").read_text(encoding="utf-8"))
                # Partial None on 100116 VetoNu retains the remaining 3 stations
                self.assertEqual(bc_out["plotted_curve_tables"]["fig05_mc24_100k_validation"]["fig05d_extrap_100116"]["n_points"], 3)
        finally:
            s15_figs._save_fig = orig_save

        self.assertEqual(len(inspected), 6)
        self.assertEqual(inspected["fig01_6curve_gluckstern_hero"].get("fig01b_yscale"), "log")
        # fig02d chimera badge warns (>= 0.25) and legend notes full-grid median when tx0_at_25_0 absent
        fig02_texts = "\n".join(inspected["fig02_material_completion_closure"]["texts"])
        self.assertIn("CHIMERA CHECK!", fig02_texts)
        self.assertNotIn("0 chimeras", fig02_texts)
        self.assertTrue(any("full-grid median" in lbl for lbl in inspected["fig02_material_completion_closure"]["legend_labels"]))
        # fig05a efficiency bars strictly anchored at y=0.0
        self.assertEqual(inspected["fig05_mc24_100k_validation"]["ylims"][0][0], 0.0)
        fig05_texts = "\n".join(inspected["fig05_mc24_100k_validation"]["texts"])
        self.assertIn("CHECK", fig05_texts)
        self.assertIn("All 4ST Merge", fig05_texts)

    def test_l2a_closure_by_method_dispatch(self) -> None:
        """Verify `_resolve_l2a_closure_source` prioritizes matched `by_method` blocks cleanly."""
        pt_row = {"10": {"beam_p_GeV": 10.0, "s14_L2a_ACTS_over_G4": 0.74, "s15_L2a_ACTS_over_G4": 0.94}}
        ib_row = {"10": {"beam_p_GeV": 10.0, "s14_L2a_ACTS_over_G4": 0.73, "s15_L2a_ACTS_over_G4": 0.95}}
        top_row = {"10": {"beam_p_GeV": 10.0, "s14_L2a_ACTS_over_G4": 1.92, "s15_L2a_ACTS_over_G4": 0.94}}

        # 1. Prefers per_track_median when both per_track_median & inner_bore_r50 present
        b3, b4, lbl = _resolve_l2a_closure_source(
            {
                "3st": top_row,
                "4st_pb": top_row,
                "by_method": {
                    "per_track_median": {"3st": pt_row, "4st_pb": pt_row},
                    "inner_bore_r50": {"3st": ib_row, "4st_pb": ib_row},
                },
            }
        )
        self.assertEqual(b3["10"]["s14_L2a_ACTS_over_G4"], 0.74)
        self.assertEqual(b4["10"]["s14_L2a_ACTS_over_G4"], 0.74)
        self.assertIn("Per-Track Median", lbl)

        # 2. Falls back to inner_bore_r50 if per_track_median has None s14
        b3, b4, lbl = _resolve_l2a_closure_source(
            {
                "3st": top_row,
                "4st_pb": top_row,
                "by_method": {
                    "per_track_median": {"3st": {"10": {"s14_L2a_ACTS_over_G4": None, "s15_L2a_ACTS_over_G4": 0.94}}, "4st_pb": {}},
                    "inner_bore_r50": {"3st": ib_row, "4st_pb": ib_row},
                },
            }
        )
        self.assertEqual(b3["10"]["s14_L2a_ACTS_over_G4"], 0.73)
        self.assertIn("Inner-Bore", lbl)

        # 3. Falls back to top-level 3st / 4st_pb when by_method is absent
        b3, b4, _ = _resolve_l2a_closure_source({"3st": top_row, "4st_pb": top_row})
        self.assertEqual(b3["10"]["s14_L2a_ACTS_over_G4"], 1.92)


if __name__ == "__main__":
    unittest.main()
