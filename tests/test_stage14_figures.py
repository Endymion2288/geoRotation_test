#!/usr/bin/env python3
"""Unit & visual-pipeline regression tests for Stage 14 Module M5 (`analysis/stage14_figures.py`)."""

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

from analysis.stage14_figures import (  # noqa: E402
    EXTRAPOLATION_STATIONS,
    HAS_FASER_STYLE,
    MC24_DATASETS,
    P_BIN_LABELS,
    RECONCILIATION_TOL,
    ReconciliationTracker,
    _ci_triple,
    _extract_eta_ci,
    _pick_wilson_triple,
    _sanitize_json,
    _wilson_triple,
    generate_all_figures,
    main as figures_main,
)
import analysis.stage14_figures as s14_figs  # noqa: E402

ENERGIES_14PT: tuple[float, ...] = (
    10.0, 15.0, 25.0, 40.0, 60.0, 100.0, 150.0,
    300.0, 500.0, 1000.0, 1500.0, 2000.0, 3500.0, 5000.0,
)
CANARY_3ST_ENERGIES: tuple[float, ...] = (10.0, 100.0, 1000.0, 5000.0)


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


def _theory_3st_l2b(p: float) -> float:
    return math.hypot(0.0155, 6.2e-5 * p)


def _theory_4st_l2b(p: float) -> float:
    # Pb-screened crossover: ~equal to 3ST at 10-25 GeV, ~0.27x at 1-5 TeV
    ms_3 = 0.0155
    meas_4 = 1.65e-5 * p
    ms_4_pb = 0.0152 + 0.004 * math.exp(-p / 60.0)
    return math.hypot(min(ms_3, ms_4_pb), meas_4)


def _make_curve_point(
    p: float,
    *,
    iqr68: float,
    eta: float,
    pull: float = 1.04,
    kappa: float = 0.995,
    oml: float = 1.000,
    eff: float = 0.985,
    n_meas: float = 22.8,
    n_ift: float | None = 5.65,
    n_outliers: float = 0.08,
    fb: int = 0,
    mu_rat: float = 1.002,
    n_sel: int = 2800,
) -> dict[str, object]:
    return {
        "beam_p_GeV": float(p),
        "n_events_total": int(n_sel + 40),
        "n_selected": int(n_sel),
        "iqr68": _ci(iqr68, iqr68 * 0.025),
        "core3s": _ci(iqr68 * 1.02, iqr68 * 0.026),
        "rms": _ci(iqr68 * 1.15, iqr68 * 0.030),
        "bias": {
            "median": _ci(0.0005, 0.0008),
            "mean_core": _ci(0.0004, 0.0008),
            "mean": _ci(0.0006, 0.0010),
        },
        "pull": {
            "iqr68": _ci(pull, 0.025),
            "core3s": _ci(pull * 1.01, 0.025),
            "rms": _ci(pull * 1.08, 0.030),
            "median": _ci(0.01, 0.02),
        },
        "kappa_KF": {
            "source": "per_track:crlb_2a_acts_qop",
            "mean": _ci(kappa, 0.006),
            "median": float(kappa - 0.002),
            "ratio_of_means": float(kappa),
        },
        "eta_2bw": {
            "source": "per_track:crlb_2b_width_g4_qop",
            "iqr68_over_median": _ci(eta, 0.028),
            "core_over_median": _ci(eta * 1.02, 0.029),
            "iqr68_over_rms": _ci(eta * 0.99, 0.028),
            "rms_over_rms": _ci(eta * 1.12, 0.032),
        },
        "z_2bw": {
            "source": "per_track:crlb_2b_width_g4_qop",
            "iqr68": _ci(eta * 0.98, 0.026),
            "core3s": _ci(eta, 0.027),
            "rms": _ci(eta * 1.10, 0.030),
        },
        "one_minus_lambda": _ci(oml, 0.002),
        "one_minus_lambda_median": _ci(oml - 0.0005, 0.0025),
        "eff": _wilson(eff, n_sel + 40),
        "n_meas": float(n_meas),
        "n_meas_median": float(round(n_meas)),
        "n_ift": float(n_ift) if n_ift is not None else None,
        "n_ift_median": float(round(n_ift)) if n_ift is not None else None,
        "n_ift_gt0_frac": 0.99 if (n_ift is not None and n_ift > 0.5) else 0.0,
        "n_outliers": float(n_outliers),
        "n_outliers_median": 0.0,
        "qMis": _wilson(0.001 if p < 2000 else 0.012, n_sel),
        "FB": int(fb),
        "FB_all_tracks": int(fb),
        "mu_pos_iqr68": _ci(iqr68 * math.sqrt(mu_rat), iqr68 * 0.035),
        "mu_neg_iqr68": _ci(iqr68 / math.sqrt(mu_rat), iqr68 * 0.035),
        "mu_pos_over_neg": _ci(mu_rat, 0.035),
    }


def _make_waterfall(p_gev: float, regime: str, vals: list[float]) -> dict[str, object]:
    keys = [
        ("L0_4st_uniform", "L0 Uniform 4ST\n(M=24, B=0.482T, L=4.29m)"),
        ("L1_4st_pb", "L1 4ST Clustered\n+ 18.05 X0 Pb"),
        ("L2a_G4", "L2a Exact 3D Field\n& G4 Material"),
        ("L2b_width", "L2b 2-Strip Charge\nSharing (Width)"),
        ("L2b_sandwich", "L2b Misspecified-KF\nSandwich"),
        ("L3_calypso_4st_fixed", "L3 Calypso 4ST Fixed\n(IQR68/2)"),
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
        "l2a_acts_over_g4_ratio": 1.006 if p_gev < 500 else 1.002,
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


def build_synthetic_stage14_summary() -> dict[str, object]:
    """Build a realistic synthetic `stage14_summary.json` matching `stage14_analyze.py --mode full`."""
    p_dense = np.geomspace(10.0, 5000.0, 40)
    dense_3st = [_theory_3st_l2b(float(p)) for p in p_dense]
    dense_4st = [_theory_4st_l2b(float(p)) for p in p_dense]
    dense_4o3 = [v4 / v3 for v4, v3 in zip(dense_4st, dense_3st)]

    c3_rot: dict[str, object] = {}
    c3_unrot: dict[str, object] = {}
    c4_rot: dict[str, object] = {}
    c4_unrot: dict[str, object] = {}

    bva_fwd_kf: dict[str, object] = {}
    bva_bwd_kf: dict[str, object] = {}
    bva_mrg_kf: dict[str, object] = {}
    bva_fwd_ckf: dict[str, object] = {}
    bva_unrot_kf: dict[str, object] = {}
    bva_unrot_ckf: dict[str, object] = {}

    ru_3st_kf: dict[str, object] = {}
    ru_4st_kf: dict[str, object] = {}
    ru_4st_ckf: dict[str, object] = {}
    f4o3_paired: dict[str, object] = {}
    bwd_fwd_4st: dict[str, object] = {}
    mrg_fwd_4st: dict[str, object] = {}
    kf_ckf_rot: dict[str, object] = {}
    kf_ckf_unrot: dict[str, object] = {}

    for p in ENERGIES_14PT:
        pk = f"{p:.0f}"
        t3 = _theory_3st_l2b(p)
        t4 = _theory_4st_l2b(p)

        eta_3r = 1.15 + 0.05 * math.exp(-p / 120.0)
        eta_3u = eta_3r * (1.06 + 0.35 * (p / (p + 400.0)))
        eta_4r = 1.16 + 0.06 * math.exp(-p / 100.0)
        eta_4u = eta_4r * (1.08 + 0.38 * (p / (p + 350.0)))

        iqr_3r = t3 * eta_3r
        iqr_3u = t3 * eta_3u
        iqr_4r = t4 * eta_4r
        iqr_4u = t4 * eta_4u

        c3_rot[pk] = _make_curve_point(p, iqr68=iqr_3r, eta=eta_3r, n_meas=17.8, n_ift=None, n_outliers=0.05)
        c3_unrot[pk] = _make_curve_point(p, iqr68=iqr_3u, eta=eta_3u, kappa=1.01, n_meas=17.7, n_ift=None, n_outliers=0.06)
        c4_rot[pk] = _make_curve_point(
            p, iqr68=iqr_4r, eta=eta_4r,
            pull=1.09 if p <= 25 else 1.04,
            kappa=0.996 if p >= 40 else 0.985,
            oml=1.0005 if p <= 100 else 0.9995,
            n_meas=22.9, n_ift=5.65, n_outliers=0.09 if p <= 25 else 0.04,
        )
        c4_unrot[pk] = _make_curve_point(
            p, iqr68=iqr_4u, eta=eta_4u,
            pull=1.14 if p <= 25 else 1.07,
            kappa=1.012,
            oml=1.001,
            n_meas=22.7, n_ift=5.58, n_outliers=0.11,
            fb=1 if p in (10.0, 5000.0) else 0,
        )

        # Before 17d5d485 (15-5000 GeV): IFT stripped -> ~2.0x worse at TeV, pull=2.41 @ 15 GeV,
        # n_ift=0 in KF1, n_outliers=0.57 @ 15 GeV, 1-lambda=0.9912 @ 15 GeV, bwd/fwd=1.13
        has_bef = p >= 15.0
        if has_bef:
            bef_mult = 1.04 + 1.02 * (p / (p + 450.0))
            iqr_4r_bef = iqr_4r * bef_mult
            pull_bef = 1.08 + 1.33 * math.exp(-(p - 15.0) / 55.0)
            nout_bef = 0.06 + 0.51 * math.exp(-(p - 15.0) / 30.0)
            oml_bef = 0.9912 if p <= 25 else (0.995 + 0.004 * min(1.0, p / 300.0))
            pt_kf_bef = _make_curve_point(
                p, iqr68=iqr_4r_bef, eta=iqr_4r_bef / t4, pull=pull_bef,
                oml=oml_bef, n_meas=17.4, n_ift=0.0, n_outliers=nout_bef, n_sel=2100,
            )
            pt_bwd_bef = _make_curve_point(
                p, iqr68=iqr_4r_bef * (1.03 + 0.10 * (p / (p + 300.0))), eta=1.4, pull=pull_bef * 0.95,
                oml=oml_bef, n_meas=17.4, n_ift=0.0, n_outliers=nout_bef, n_sel=2100,
            )
            pt_mrg_bef = _make_curve_point(
                p, iqr68=iqr_4r_bef * (1.02 + 0.09 * (p / (p + 300.0))), eta=1.38, pull=pull_bef * 0.95,
                oml=oml_bef, n_meas=17.4, n_ift=0.0, n_outliers=nout_bef, n_sel=2100,
            )
            pt_ckf_bef = _make_curve_point(
                p, iqr68=iqr_4r * 1.12, eta=eta_4r * 1.12, pull=1.18 + 0.85 * math.exp(-(p - 15.0) / 50.0),
                oml=oml_bef, n_meas=22.4, n_ift=5.12, n_outliers=nout_bef, n_sel=2100,
            )
        else:
            pt_kf_bef = pt_bwd_bef = pt_mrg_bef = pt_ckf_bef = None

        pt_kf_aft = c4_rot[pk]
        pt_bwd_aft = _make_curve_point(p, iqr68=iqr_4r * 1.006, eta=eta_4r * 1.006, n_meas=22.9, n_ift=5.64)
        pt_mrg_aft = _make_curve_point(p, iqr68=iqr_4r * 1.003, eta=eta_4r * 1.003, n_meas=22.9, n_ift=5.65)
        pt_ckf_aft = _make_curve_point(p, iqr68=iqr_4r * 1.035, eta=eta_4r * 1.035, n_meas=22.9, n_ift=5.65)

        bva_fwd_kf[pk] = {
            "beam_p_GeV": p,
            "before_17d5d485": pt_kf_bef,
            "after_stage14": pt_kf_aft,
            "iqr68_after_over_before": _ci(iqr_4r / pt_kf_bef["iqr68"]["value"], 0.02) if pt_kf_bef else None,
            "delta_eff_pp": 0.4 if pt_kf_bef else None,
        }
        bva_bwd_kf[pk] = {"beam_p_GeV": p, "before_17d5d485": pt_bwd_bef, "after_stage14": pt_bwd_aft, "iqr68_after_over_before": None, "delta_eff_pp": None}
        bva_mrg_kf[pk] = {"beam_p_GeV": p, "before_17d5d485": pt_mrg_bef, "after_stage14": pt_mrg_aft, "iqr68_after_over_before": None, "delta_eff_pp": None}
        bva_fwd_ckf[pk] = {"beam_p_GeV": p, "before_17d5d485": pt_ckf_bef, "after_stage14": pt_ckf_aft, "iqr68_after_over_before": None, "delta_eff_pp": None}
        bva_unrot_kf[pk] = {"beam_p_GeV": p, "before_17d5d485": None, "after_stage14": c4_unrot[pk], "iqr68_after_over_before": None, "delta_eff_pp": None}
        bva_unrot_ckf[pk] = {"beam_p_GeV": p, "before_17d5d485": None, "after_stage14": c4_unrot[pk], "iqr68_after_over_before": None, "delta_eff_pp": None}

        ru_3st_kf[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2700, "iqr68_ratio": _ci(iqr_3r / iqr_3u, 0.015)}
        ru_4st_kf[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2750, "iqr68_ratio": _ci(iqr_4r / iqr_4u, 0.015)}
        ru_4st_ckf[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2750, "iqr68_ratio": _ci((iqr_4r * 1.02) / (iqr_4u * 1.03), 0.016)}
        f4o3_paired[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2720, "iqr68_ratio": _ci(iqr_4r / iqr_3r, 0.018)}
        bwd_fwd_4st[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2740, "iqr68_ratio": _ci(1.006, 0.010)}
        mrg_fwd_4st[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2745, "iqr68_ratio": _ci(1.003, 0.009)}
        kf_ckf_rot[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2760, "iqr68_ratio": _ci(0.968, 0.008)}
        kf_ckf_unrot[pk] = {"beam_p_GeV": p, "paired": True, "n_paired": 2710, "iqr68_ratio": _ci(0.975, 0.009)}

    # 3-ST Canary vs S13-B1 Parity (10, 100, 1000, 5000 GeV)
    canary_by_e: dict[str, object] = {}
    for p in CANARY_3ST_ENERGIES:
        pk = f"{p:.0f}"
        s13_pt = c3_rot[pk]
        iqr_ratio = 1.003 if p < 500 else 0.996
        s14_pt = _make_curve_point(
            p,
            iqr68=s13_pt["iqr68"]["value"] * iqr_ratio,
            eta=s13_pt["eta_2bw"]["iqr68_over_median"]["value"] * iqr_ratio,
            pull=1.038,
            kappa=0.996,
            eff=0.986,
            n_meas=17.81,
            n_ift=None,
            n_outliers=0.05,
            fb=0,
            n_sel=245,
        )
        deff = s14_pt["eff"]["rate"] - s13_pt["eff"]["rate"]
        canary_by_e[pk] = {
            "beam_p_GeV": p,
            "s14_canary": s14_pt,
            "s13_frozen": s13_pt,
            "delta_eff": deff,
            "delta_eff_pp": deff * 100.0,
            "rel_delta_iqr68": iqr_ratio - 1.0,
            "rel_delta_iqr68_pct": (iqr_ratio - 1.0) * 100.0,
            "iqr68_z_score": 0.22 if iqr_ratio > 1.0 else -0.28,
            "iqr68_ratio_s14_over_s13": _ci(iqr_ratio, 0.012),
        }

    # MC24 100116 & 100117 Validation (100k evts)
    mc24_datasets: dict[str, object] = {}
    mc24_deltas: dict[str, object] = {}
    for dsid, eff_b, eff_a, fk_b, fk_a, mrg_b, mrg_a in (
        ("100116", 0.774, 0.818, 0.1526, 0.108, 0.871, 0.904),
        ("100117", 0.778, 0.821, 0.1450, 0.104, 0.873, 0.906),
    ):
        ext_stations = {
            st: {
                "branches_present": True,
                "n_shards_with_telemetry": 50,
                "n_tracks": 45000,
                "n_valid": int(round(45000 * r)),
                "valid_rate": _wilson(r, 45000),
                "n_good95": 41000,
                "n_good95_valid": int(round(41000 * min(0.999, r + 0.005))),
                "good95_valid_rate": _wilson(min(0.999, r + 0.005), 41000),
            }
            for st, r in (("VetoNu", 0.992), ("VetoStation1", 0.984), ("VetoStation2", 0.981), ("Trig", 0.976))
        }
        mc24_datasets[dsid] = {
            "dataset_id": dsid,
            "n_shards": 50,
            "total_events": 50000,
            "modes": {
                "4station_ift_forward": {"rates": {"single_track_eff": _wilson(eff_a, 50000), "fake_rate": _wilson(fk_a, 50000)}},
                "4station_ift_backward": {"rates": {"single_track_eff": _wilson(eff_a - 0.005, 50000), "fake_rate": _wilson(fk_a + 0.006, 50000)}},
            },
            "phys": {
                "4station_ift_merge": {
                    "muon_merge_truth": {"eff": _wilson(mrg_a, 50000)},
                    "extrapolation_telemetry": {"present": True, "stations": ext_stations},
                }
            },
        }
        qop_p_bef = {"<20": 0.072, "20-50": 0.045, "50-100": 0.036, "100-300": 0.044, ">300": 0.088}
        qop_p_aft = {"<20": 0.064, "20-50": 0.039, "50-100": 0.031, "100-300": 0.029, ">300": 0.046}
        mc24_deltas[dsid] = {
            "modes": {
                "4station_ift_forward": {
                    "eff_before": eff_b,
                    "eff_after": eff_a,
                    "delta_eff_pp": (eff_a - eff_b) * 100.0,
                    "fake_rate_before": fk_b,
                    "fake_rate_after": fk_a,
                    "delta_fake_rate_pp": (fk_a - fk_b) * 100.0,
                    "qop_res_by_p": {
                        lbl: {
                            "iqr68_before": qop_p_bef[lbl],
                            "iqr68_after": qop_p_aft[lbl],
                            "ratio_after_over_before": qop_p_aft[lbl] / qop_p_bef[lbl],
                        }
                        for lbl in P_BIN_LABELS
                    },
                },
                "4station_ift_backward": {
                    "eff_before": eff_b - 0.012,
                    "eff_after": eff_a - 0.005,
                    "delta_eff_pp": ((eff_a - 0.005) - (eff_b - 0.012)) * 100.0,
                    "fake_rate_before": fk_b + 0.010,
                    "fake_rate_after": fk_a + 0.006,
                    "delta_fake_rate_pp": ((fk_a + 0.006) - (fk_b + 0.010)) * 100.0,
                    "qop_res_by_p": {},
                },
            },
            "phys": {
                "4station_ift_merge": {
                    "eff_before": mrg_b,
                    "eff_after": mrg_a,
                    "delta_eff_pp": (mrg_a - mrg_b) * 100.0,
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
        for st, r in (("VetoNu", 0.992), ("VetoStation1", 0.984), ("VetoStation2", 0.981), ("Trig", 0.976))
    }

    return {
        "schema_version": 1,
        "mode": "full",
        "frame": "physical_faser_F",
        "acceptance_gates": {
            "G-B0-3ST": {
                "gate_id": "G-B0-3ST",
                "passed": True,
                "total_refit_fallbacks": 0,
                "refit_cursor_desyncs": 0,
            },
            "G-B1-FULL": {"gate_id": "G-B1-FULL", "passed": True},
            "G-B2-MC24": {"gate_id": "G-B2-MC24", "passed": True},
            "all_passed": True,
        },
        "six_curves": {
            "frame": "physical_faser_F",
            "observable": "p_truth * sigma(q/p)",
            "energies_14pt_GeV": list(ENERGIES_14PT),
            "curves": {
                "3st_crlb_l2b_width": {
                    "label": "3ST Gluckstern-Billoir Bound [Theory, 18 wafers, L = 2.38 m]",
                    "is_theory_bound": True,
                    "p_grid_GeV": p_dense.tolist(),
                    "dense_L2b_width": dense_3st,
                    "by_energy": {f"{p:.0f}": {"beam_p_GeV": p, "L2b_width": _theory_3st_l2b(p)} for p in ENERGIES_14PT},
                },
                "3st_rot_kf": {"label": "3ST Calypso Rotated", "by_energy": c3_rot},
                "3st_unrot_kf": {"label": "3ST Calypso Unrotated", "by_energy": c3_unrot},
                "4st_crlb_l2b_width": {
                    "label": "4ST Gluckstern-Billoir Bound [Theory, 24 wafers + 18.05 X0 Pb, L = 4.29 m]",
                    "is_theory_bound": True,
                    "p_grid_GeV": p_dense.tolist(),
                    "dense_L2b_width": dense_4st,
                    "by_energy": {f"{p:.0f}": {"beam_p_GeV": p, "L2b_width": _theory_4st_l2b(p)} for p in ENERGIES_14PT},
                },
                "4st_rot_kf": {"label": "4ST Calypso Rotated (Fixed IFT + Pb)", "by_energy": c4_rot},
                "4st_unrot_kf": {"label": "4ST Calypso Unrotated (Fixed IFT + Pb)", "by_energy": c4_unrot},
            },
        },
        "paired_ratios": {
            "rot_over_unrot_3st_kf": {"present": True, "by_energy": ru_3st_kf},
            "rot_over_unrot_4st_kf": {"present": True, "by_energy": ru_4st_kf},
            "rot_over_unrot_4st_ckf": {"present": True, "by_energy": ru_4st_ckf},
            "fourst_over_threest_rot_kf": {"present": True, "by_energy": f4o3_paired},
            "fourst_over_threest_rot_kf_paired": {"present": True, "by_energy": f4o3_paired},
            "fourst_over_threest_crlb": {
                "present": True,
                "p_grid_GeV": p_dense.tolist(),
                "dense_ratios": {"L2b_width": dense_4o3},
                "by_energy": {f"{p:.0f}": {"beam_p_GeV": p, "L2b_width": _theory_4st_l2b(p) / _theory_3st_l2b(p)} for p in ENERGIES_14PT},
            },
            "bwd_over_fwd_4st_kf": {"present": True, "by_energy": bwd_fwd_4st},
            "merge_over_fwd_4st_kf": {"present": True, "by_energy": mrg_fwd_4st},
            "kf_over_ckf_4st_rot": {"present": True, "by_energy": kf_ckf_rot},
            "kf_over_ckf_4st_unrot": {"present": True, "by_energy": kf_ckf_unrot},
        },
        "before_vs_after_4st": {
            "arms": {
                "rot_4st_fwd__post_refit_ckf1": {"by_energy": bva_fwd_kf},
                "rot_4st_bwd__post_refit_ckf1": {"by_energy": bva_bwd_kf},
                "rot_4st_fwd__merge_ckf1": {"by_energy": bva_mrg_kf},
                "rot_4st_fwd__pre_refit_ckf": {"by_energy": bva_fwd_ckf},
                "unrot_4st_fwd__post_refit_ckf1": {"by_energy": bva_unrot_kf},
                "unrot_4st_fwd__pre_refit_ckf": {"by_energy": bva_unrot_ckf},
            }
        },
        "waterfall_4st": {
            "present": True,
            "arm": "rot_4st_fwd__post_refit_ckf1",
            "regimes": {
                "pb_screened_15GeV": _make_waterfall(15.0, "Pb-Screened Low-p (15 GeV)", [0.0085, 0.0155, 0.0160, 0.0156, 0.0162, 0.0185]),
                "ms_dominated_60GeV": _make_waterfall(60.0, "MS-Dominated (60 GeV)", [0.0092, 0.0158, 0.0165, 0.0152, 0.0160, 0.0181]),
                "meas_dominated_2000GeV": _make_waterfall(2000.0, "Meas.-Dominated (2000 GeV)", [0.0295, 0.0360, 0.0378, 0.0328, 0.0345, 0.0398]),
            },
        },
        "canary_3st_vs_s13_b1_parity": {
            "present": True,
            "arm": "rot_3st_fwd__post_refit_ckf1",
            "expected_energies_GeV": list(CANARY_3ST_ENERGIES),
            "by_energy": canary_by_e,
        },
        "mc24_validation": {
            "present": True,
            "datasets_checked": list(MC24_DATASETS),
            "total_shards": 100,
            "total_events": 100000,
            "expected_total_events": 100000,
            "datasets": mc24_datasets,
            "deltas_vs_stage12": mc24_deltas,
            "combined_4st_merge_extrapolation": comb_extrap,
        },
    }


class TestStage14Figures(unittest.TestCase):
    """End-to-end rendering, real `faser-mpl-style` activation, and artist-readback verification."""

    def test_render_all_5_figures_and_5page_pdf_with_real_faser_style(self) -> None:
        self.assertTrue(
            HAS_FASER_STYLE,
            "Expected real `faser_mpl_style` to be importable under LCG_107!",
        )
        summary = build_synthetic_stage14_summary()

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "figures"
            idx = generate_all_figures(summary, out_dir, allow_style_fallback=False)

            self.assertTrue(idx["faser_mpl_style_active"])
            self.assertEqual(idx["n_figures"], 5)
            self.assertEqual(len(idx["figures"]), 5)
            self.assertTrue(idx["reconciliation_passed_le_1e12"])
            self.assertLessEqual(idx["reconciliation_max_rel_diff"], RECONCILIATION_TOL)
            self.assertGreater(idx["total_reconciliation_points_checked"], 500)

            expected_ids = [
                "fig01_6curve_gluckstern_hero",
                "fig02_4st_before_vs_after",
                "fig03_4st_golden_sanity",
                "fig04_mc24_4st_validation",
                "fig05_3st_regression_parity",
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

            rep_pdf = out_dir / "stage14_4st_fix_report.pdf"
            self.assertTrue(rep_pdf.is_file())
            n_pages = len(re.findall(rb"/Type\s*/Page\b", rep_pdf.read_bytes()))
            self.assertEqual(n_pages, 5, f"Expected exact 5 pages in report PDF, got {n_pages}")

            # Verify figures_index.json and bin_counts.json are valid strict JSON
            idx_loaded = json.loads((out_dir / "figures_index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx_loaded["n_figures"], 5)
            self.assertTrue(idx_loaded["faser_mpl_style_active"])

            bc_loaded = json.loads((out_dir / "bin_counts.json").read_text(encoding="utf-8"))
            pct = bc_loaded["plotted_curve_tables"]
            self.assertEqual(set(pct.keys()), set(expected_ids))

            # Verify all 6 hero curves + PolyCollection forbidden band + paired ratios reconciled
            f1 = pct["fig01_6curve_gluckstern_hero"]
            for k in (
                "fig01a_3st_crlb_l2b_width",
                "fig01a_4st_crlb_l2b_width",
                "fig01a_4st_forbidden_band",
                "fig01a_3st_rot_kf",
                "fig01a_3st_unrot_kf",
                "fig01a_4st_rot_kf",
                "fig01a_4st_unrot_kf",
                "fig01b_eta_3st_rot_kf",
                "fig01b_eta_4st_rot_kf",
                "fig01c_rot_over_unrot_3st_kf",
                "fig01c_rot_over_unrot_4st_kf",
                "fig01c_fourst_over_threest_rot_kf_paired",
                "fig01c_4st_over_3st_crlb_theory",
            ):
                self.assertIn(k, f1, f"Missing reconciled curve {k} in fig01")

            # Verify fig03 waterfall bars & Gap A6 CKF ratio reconciled
            f3 = pct["fig03_4st_golden_sanity"]
            self.assertIn("fig03c_rot_over_unrot_4st_ckf", f3)
            self.assertIn("fig03c_rot_over_unrot_4st_kf", f3)
            self.assertIn("fig03d_waterfall_60GeV", f3)
            self.assertIn("fig03d_waterfall_2000GeV", f3)

            # Verify fig04 MC24 bars & Veto/Trig extrapolation bars reconciled
            f4 = pct["fig04_mc24_4st_validation"]
            self.assertIn("fig04a_eff_before", f4)
            self.assertIn("fig04a_eff_after", f4)
            self.assertIn("fig04b_fake_before", f4)
            self.assertIn("fig04b_fake_after", f4)
            self.assertIn("fig04d_extrap_combined_good95", f4)

            # Verify fig05 3-ST regression parity curves reconciled
            f5 = pct["fig05_3st_regression_parity"]
            for k in (
                "fig05a_eff_s13",
                "fig05a_eff_s14",
                "fig05b_n_meas_s14",
                "fig05c_iqr68_ratio_s14_over_s13",
                "fig05d_pull_s14",
                "fig05d_kappa_s14",
            ):
                self.assertIn(k, f5, f"Missing reconciled curve {k} in fig05")

    def test_cli_entrypoint(self) -> None:
        summary = build_synthetic_stage14_summary()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sum_p = root / "stage14_summary.json"
            bc_p = root / "bin_counts.json"
            out_dir = root / "figs"
            sum_p.write_text(json.dumps(summary), encoding="utf-8")
            bc_p.write_text(json.dumps({"s14_b1_4st_fixed": {"dummy": 1}}), encoding="utf-8")

            rc = figures_main(["--summary-json", str(sum_p), "--output-dir", str(out_dir)])
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "stage14_4st_fix_report.pdf").is_file())
            merged_bc = json.loads((out_dir / "bin_counts.json").read_text(encoding="utf-8"))
            self.assertIn("s14_b1_4st_fixed", merged_bc)
            self.assertIn("plotted_curve_tables", merged_bc)

    def test_non_tautological_artist_readback_catches_perturbations(self) -> None:
        """Prove ReconciliationTracker reads real Matplotlib artist state (Line2D, BarContainer, PolyCollection)."""
        fig, ax = plt.subplots()
        x = np.array([10.0, 100.0, 1000.0], dtype=np.float64)
        y = np.array([0.02, 0.03, 0.05], dtype=np.float64)

        # 1. Line2D perturbation caught
        (ln,) = ax.plot(x, y)
        ln.set_ydata(y * (1.0 + 1.0e-8))
        tr_line = ReconciliationTracker()
        tr_line.record_line("perturbed_line", [ln], x, y)
        self.assertGreater(tr_line.max_rel_diff, 5.0e-9)
        self.assertGreater(tr_line.max_rel_diff, RECONCILIATION_TOL)

        # 2. BarContainer perturbation caught
        bars = ax.bar([0.0, 1.0, 2.0], y * 100.0)
        bars[1].set_height(y[1] * 100.0 * (1.0 + 1.0e-8))
        tr_bar = ReconciliationTracker()
        tr_bar.record_bars("perturbed_bars", bars, y, y_scale=100.0)
        self.assertGreater(tr_bar.max_rel_diff, 5.0e-9)

        # 3. PolyCollection perturbation caught
        y_lo = np.full_like(y, 0.005)
        poly = ax.fill_between(x, y_lo, y)
        # Mutate the polygon vertices directly inside the Matplotlib artist
        poly.get_paths()[0].vertices[:, 1] *= 1.0 + 1.0e-8
        tr_poly = ReconciliationTracker()
        tr_poly.record_poly_band("perturbed_poly", poly, x, y_lo, y)
        self.assertGreater(tr_poly.max_rel_diff, 5.0e-9)

        # 4. ErrorbarContainer vertical segment perturbation caught + length mismatch raises
        eb = ax.errorbar(x, y, yerr=[y * 0.1, y * 0.1], fmt="o-")
        segs = eb.lines[2][0].get_segments()
        segs_bad = [s.copy() for s in segs]
        segs_bad[1][1, 1] *= 1.0 + 1.0e-8
        eb.lines[2][0].set_segments(segs_bad)
        tr_eb = ReconciliationTracker()
        tr_eb.record_line("perturbed_eb_seg", eb, x, y, ref_err_lo=y * 0.1, ref_err_hi=y * 0.1)
        self.assertGreater(tr_eb.max_rel_diff, 5.0e-9)

        eb.lines[2][0].set_segments(segs[:-1])
        with self.assertRaises(AssertionError):
            ReconciliationTracker().record_line("short_eb_seg", eb, x, y, ref_err_lo=y * 0.1, ref_err_hi=y * 0.1)

        plt.close(fig)

    def test_guards_truthy_dict_fallbacks_and_np_bool_sanitization(self) -> None:
        # Negative err_lo / err_hi clamped to >= 0.0
        v, elo, ehi = _ci_triple({"value": 0.5, "err_lo": -0.02, "err_hi": -0.01})
        self.assertEqual((v, elo, ehi), (0.5, 0.0, 0.0))
        r, rel, reh = _wilson_triple({"rate": 0.9, "err_lo": -0.03, "err_hi": -0.01})
        self.assertEqual((r, rel, reh), (0.9, 0.0, 0.0))

        # Truthy dict with None primary must fall back to secondary finite node
        eta_v, _, _ = _extract_eta_ci(
            {
                "eta_2bw": {
                    "iqr68_over_median": {"value": None, "err_lo": None, "err_hi": None},
                    "iqr68_over_rms": _ci(1.18, 0.02),
                }
            }
        )
        self.assertAlmostEqual(eta_v, 1.18)

        w_r, _, _ = _pick_wilson_triple(
            {
                "good95_valid_rate": {"rate": None, "k": 0, "n": 0},
                "valid_rate": _wilson(0.975, 1000),
            },
            ("good95_valid_rate", "valid_rate"),
        )
        self.assertAlmostEqual(w_r, 0.975)

        # np.bool_ sanitized to pure Python bool (strict JSON serializable)
        san = _sanitize_json({"ok": np.bool_(True), "bad": np.bool_(False), "n": np.int64(7)})
        self.assertIs(san["ok"], True)
        self.assertIs(san["bad"], False)
        json.dumps(san, allow_nan=False)

    def test_realistic_real_data_extremes_zero_clipping(self) -> None:
        """Verify zero y-axis clipping on real S13-B1/S13-B2/S14-B0 extremes across all 5 figures."""
        summary = build_synthetic_stage14_summary()

        # Inject real S13-B1 / S13-B2 / S14-B0 extremes that previously triggered P0/P1 clipping:
        # 1. fig01b: 3st_unrot eta = 6.27 at 5000 GeV, 4st_unrot eta = 4.10 at 10 GeV
        curves = summary["six_curves"]["curves"]
        for p in (150.0, 300.0, 500.0, 1000.0, 1500.0, 2000.0, 3500.0, 5000.0):
            pk = f"{p:.0f}"
            eta_hi = 5.04 + 1.23 * (p / 5000.0)
            curves["3st_unrot_kf"]["by_energy"][pk]["eta_2bw"]["iqr68_over_median"] = _ci(eta_hi, 0.18)
        curves["4st_unrot_kf"]["by_energy"]["10"]["eta_2bw"]["iqr68_over_median"] = _ci(4.10, 0.16)
        # Also exercise truthy-dict None primary fallback in eta_2bw
        curves["4st_rot_kf"]["by_energy"]["100"]["eta_2bw"]["iqr68_over_median"] = {"value": None, "err_lo": None, "err_hi": None}
        curves["4st_rot_kf"]["by_energy"]["100"]["eta_2bw"]["iqr68_over_rms"] = _ci(1.19, 0.03)

        # 2. fig01c & fig03c: rot/unrot down to 0.18 & 0.20, kf_over_ckf up to 1.55 at 10 GeV
        paired = summary["paired_ratios"]
        paired["rot_over_unrot_3st_kf"]["by_energy"]["5000"]["iqr68_ratio"] = _ci(0.180, 0.015)
        paired["rot_over_unrot_4st_ckf"]["by_energy"]["5000"]["iqr68_ratio"] = _ci(0.200, 0.030)
        paired["rot_over_unrot_4st_kf"]["by_energy"]["5000"]["iqr68_ratio"] = _ci(0.215, 0.025)
        paired["kf_over_ckf_4st_rot"]["by_energy"]["10"]["iqr68_ratio"] = _ci(1.551, 0.045)

        # 3. fig02a/b/d: pull = 3.94 at 15 GeV (before), bwd/fwd = 0.70 at 15 GeV, high iqr68 = 1.65 at 5000 GeV
        bva_fwd = summary["before_vs_after_4st"]["arms"]["rot_4st_fwd__post_refit_ckf1"]["by_energy"]
        bva_fwd["15"]["before_17d5d485"]["pull"]["iqr68"] = _ci(3.94, 0.12)
        bva_fwd["5000"]["before_17d5d485"]["iqr68"] = _ci(1.65, 0.08)
        paired["bwd_over_fwd_4st_kf"]["by_energy"]["10"]["iqr68_ratio"] = _ci(0.70, 0.03)

        # 4. fig03a/b: unrot kappa_KF = 1.48 at 10 GeV, mu+/mu- = 1.24 at 5000 GeV
        curves["4st_unrot_kf"]["by_energy"]["10"]["kappa_KF"]["mean"] = _ci(1.48, 0.05)
        curves["4st_rot_kf"]["by_energy"]["5000"]["mu_pos_over_neg"] = _ci(1.24, 0.04)

        # 5. fig04d: one station drops to 82.0% -> must NOT falsely claim >95% across all 4 stations!
        comb_ext = summary["mc24_validation"]["combined_4st_merge_extrapolation"]
        comb_ext["VetoStation1"]["good95_valid_rate"] = {"rate": None, "k": 0, "n": 0}
        comb_ext["VetoStation1"]["valid_rate"] = _wilson(0.820, 45000)

        # 6. fig05a/c/d: real S13-B1 / S14-B0 eff = 64.8% @ 10 GeV, 87.6% @ 1000 GeV with ±5.8% Wilson CI,
        # pull = 1.38 ± 0.16 at 10 GeV, and G-B0-3ST failed -> FAIL verdict box
        c_by_e = summary["canary_3st_vs_s13_b1_parity"]["by_energy"]
        c_by_e["10"]["s13_frozen"]["eff"] = _wilson(0.648, 2800)
        c_by_e["10"]["s14_canary"]["eff"] = _wilson(0.652, 240)
        c_by_e["1000"]["s13_frozen"]["eff"] = _wilson(0.876, 2800)
        c_by_e["1000"]["s14_canary"]["eff"] = _wilson(0.880, 240)
        c_by_e["10"]["s13_frozen"]["pull"]["iqr68"] = _ci(1.38, 0.16)
        summary["acceptance_gates"]["G-B0-3ST"]["passed"] = False

        inspected: dict[str, dict[str, object]] = {}
        orig_save_fig = s14_figs._save_fig

        def _inspect_and_save(fig, out_dir, pdf_report, fig_id, title, reference, idx_rows, tracker):
            info: dict[str, object] = {"axes_checked": 0, "texts": []}
            for ax_idx, ax in enumerate(fig.axes):
                y0, y1 = ax.get_ylim()
                info["axes_checked"] = int(info["axes_checked"]) + 1
                if fig_id == "fig01_6curve_gluckstern_hero" and ax_idx == 1:
                    info["fig01b_yscale"] = ax.get_yscale()
                for txt in ax.texts:
                    info["texts"].append(txt.get_text())
                # Verify every data Line2D lies strictly within [y0, y1]
                for ln in ax.get_lines():
                    # Skip horizontal/vertical reference lines drawn in blended transforms
                    if ln.get_transform() != ax.transData:
                        continue
                    yd = np.asarray(ln.get_ydata(), dtype=np.float64)
                    fin = yd[np.isfinite(yd)]
                    if fin.size == 0:
                        continue
                    self.assertGreaterEqual(
                        float(np.min(fin)), y0,
                        f"Bottom clip in {fig_id} ax[{ax_idx}] line {ln.get_label()!r}: min={np.min(fin)} < y0={y0}",
                    )
                    self.assertLessEqual(
                        float(np.max(fin)), y1,
                        f"Top clip in {fig_id} ax[{ax_idx}] line {ln.get_label()!r}: max={np.max(fin)} > y1={y1}",
                    )
                # Verify every ErrorbarContainer vertical bar segment lies strictly within [y0, y1]
                for cont in ax.containers:
                    if hasattr(cont, "lines") and len(cont.lines) >= 3 and cont.lines[2]:
                        for seg in cont.lines[2][0].get_segments():
                            ys_seg = np.asarray(seg[:, 1], dtype=np.float64)
                            self.assertGreaterEqual(
                                float(np.min(ys_seg)), y0,
                                f"Errorbar bottom clip in {fig_id} ax[{ax_idx}]: {np.min(ys_seg)} < y0={y0}",
                            )
                            self.assertLessEqual(
                                float(np.max(ys_seg)), y1,
                                f"Errorbar top clip in {fig_id} ax[{ax_idx}]: {np.max(ys_seg)} > y1={y1}",
                            )
            inspected[fig_id] = info
            return orig_save_fig(fig, out_dir, pdf_report, fig_id, title, reference, idx_rows, tracker)

        s14_figs._save_fig = _inspect_and_save
        try:
            with tempfile.TemporaryDirectory() as td:
                idx = generate_all_figures(summary, Path(td), allow_style_fallback=(not HAS_FASER_STYLE))
                self.assertEqual(idx["n_figures"], 5)
                self.assertLessEqual(idx["reconciliation_max_rel_diff"], RECONCILIATION_TOL)
        finally:
            s14_figs._save_fig = orig_save_fig

        self.assertEqual(inspected["fig01_6curve_gluckstern_hero"].get("fig01b_yscale"), "log")
        fig04_txt = "\n".join(inspected["fig04_mc24_4st_validation"]["texts"])
        self.assertIn("82.0%", fig04_txt)
        self.assertIn("CHECK", fig04_txt)
        self.assertNotIn("-> >95% valid across all 4 stations", fig04_txt)
        fig05_txt = "\n".join(inspected["fig05_3st_regression_parity"]["texts"])
        self.assertIn("Verdict = FAIL", fig05_txt)

    def test_empty_summary_fails_fast(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(AssertionError):
                generate_all_figures({}, Path(td), allow_style_fallback=True)


if __name__ == "__main__":
    unittest.main()
