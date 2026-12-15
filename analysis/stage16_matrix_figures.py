#!/usr/bin/env python3
"""Unified Stage 16 Table-Driven 36+9 Publication Figure Engine.

Reads per-dataset `stage16_dataset_summary.json` (or unified `stage16_matrix_summary.json`)
produced by `analysis/stage16_matrix_analyze.py` and renders the exact 9-figure suite
(3 layouts x 3 plot families) for each dataset under `faser-mpl-style`:

  1. `fig01_res_iqr68_3st`      - IQR68 Resolution, 3ST-only (4 curves) + Obs/Theory ratio
  2. `fig02_res_iqr68_4st`      - IQR68 Resolution, 4ST-only (3 curves) + Obs/Theory ratio
  3. `fig03_res_iqr68_combined` - IQR68 Resolution, Combined 3ST+4ST (7 curves) + 4ST/3ST or Unrot/Rot
  4. `fig04_res_gauss_3st`      - Direct Gaussian Fit sigma, 3ST-only (4 curves) + Obs/Theory ratio
  5. `fig05_res_gauss_4st`      - Direct Gaussian Fit sigma, 4ST-only (3 curves) + Obs/Theory ratio
  6. `fig06_res_gauss_combined` - Direct Gaussian Fit sigma, Combined 3ST+4ST (7 curves) + ratio
  7. `fig07_misid_3st`          - Charge Mis-ID [%] + eps_CID twin axis, 3ST-only + ratio
  8. `fig08_misid_4st`          - Charge Mis-ID [%] + eps_CID twin axis, 4ST-only + ratio
  9. `fig09_misid_combined`     - Charge Mis-ID [%] + eps_CID twin axis, Combined 3ST+4ST + paired ratios

Strict Publication & Reconciliation Guardrails:
  - Imports `faser_mpl_style` FIRST (before any EOS fallback path).
  - Exact 7-curve visual registry from Stage 16 Contract `#547` §3.4 (NO `master_4st`).
  - English-only text; single-line `desc` in `draw_faser_label` (NO `\n` occlusion).
  - Shared Y-limits across all 6 resolution figures (`IQR68` & `Gaussian sigma`, all 3 layouts)
    and across all 3 Charge Mis-ID figures within each dataset.
  - Exact unclamped Clopper-Pearson 95% CIs (`k > 0`), staggered `k == 0` downward 95% CL UL
    arrows, synchronized right-hand `eps_CID = 1 - P_misID` [%] twin axis, and NO hardcoded
    bottom `ylim` clamps on ratio panels.
  - Non-tautological live Matplotlib artist readback via `ReconciliationTracker` enforcing
    `max_rel_diff <= 1e-12` across EVERY plotted curve, errorbar, UL arrow, and ratio!
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.lines import Line2D
from matplotlib.ticker import FormatStrFormatter, NullFormatter
import numpy as np

# ALWAYS import `faser_mpl_style` BEFORE any EOS fallback (e.g. SSD-staged PYTHONPATH on HTCondor)
FASER_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")
try:
    import faser_mpl_style as fms  # type: ignore[import-not-found]
    HAS_FASER_STYLE = True
except ImportError:
    if FASER_STYLE_SRC.is_dir() and str(FASER_STYLE_SRC) not in sys.path:
        sys.path.append(str(FASER_STYLE_SRC))
    try:
        import faser_mpl_style as fms  # type: ignore[import-not-found]
        HAS_FASER_STYLE = True
    except Exception:
        fms = None
        HAS_FASER_STYLE = False
except Exception:
    fms = None
    HAS_FASER_STYLE = False

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.stage15_charge_misid_figures import (  # noqa: E402
    COLOR_DARK_SLATE,
    COLOR_GRAY,
    RECONCILIATION_TOL,
    ReconciliationTracker,
    _atomic_write_json,
    _format_log_p_axis,
    _onesided_ul95_zero,
    _safe_float,
    _safe_int,
    _stamp,
)

# Polish Fix 1 & 2 frozen publication constants (#712 §C.2)
LEGEND_HANDLELENGTH: float = 2.8
MIN_BONFERRONI_LB_K_NUM: int = 3
MIN_BONFERRONI_LB_VAL: float = 0.2


def _save_fig(
    fig: plt.Figure,
    out_dir: Path,
    pdf_report: PdfPages | None,
    fig_id: str,
    title: str,
    reference: str,
    idx_rows: list[dict[str, Any]],
    tracker: ReconciliationTracker,
) -> None:
    """Save PNG + PDF (+ optional multi-page report page) recording relative filenames (`Polish Fix #3`)."""
    png_p = out_dir / f"{fig_id}.png"
    pdf_p = out_dir / f"{fig_id}.pdf"
    fig.savefig(png_p, dpi=300, bbox_inches="tight", facecolor="white")
    fig.savefig(pdf_p, bbox_inches="tight", facecolor="white")
    if pdf_report is not None:
        pdf_report.savefig(fig, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    idx_rows.append(
        {
            "fig_id": fig_id,
            "title": title,
            "reference": reference,
            "png": png_p.name,
            "pdf": pdf_p.name,
            "n_curves_reconciled": len(tracker.curves),
            "points_checked": int(tracker.n_checked),
            "reconciliation_points_checked": int(tracker.n_checked),
            "max_rel_diff": float(tracker.max_rel_diff),
            "reconciliation_max_rel_diff": float(tracker.max_rel_diff),
        }
    )


# ---------------------------------------------------------------------------
# Frozen 7-Curve Visual Registry (`#547` §3.4 — NO `master_4st`!)
# ---------------------------------------------------------------------------

CURVE_REGISTRY: dict[str, dict[str, Any]] = {
    "master_3st": {
        "label": "3ST Official Master",
        "short": "3ST Master",
        "topology": "3st",
        "is_theory": False,
        "color": "#111827",
        "ls": "--",
        "marker": "s",
        "mfc": "white",
        "ms": 5.5,
        "lw": 1.85,
        "zorder": 9,
        "ul_x_scale": 0.945,
    },
    "s16_unrot_3st": {
        "label": "3ST Unrotated (Private)",
        "short": "3ST Unrot",
        "topology": "3st",
        "is_theory": False,
        "color": "#56B4E9",
        "ls": ":",
        "marker": "v",
        "mfc": "white",
        "ms": 5.4,
        "lw": 1.65,
        "zorder": 7,
        "ul_x_scale": 0.975,
    },
    "s16_rot_3st": {
        "label": "3ST Rotated (Private)",
        "short": "3ST Rot",
        "topology": "3st",
        "is_theory": False,
        "color": "#0072B2",
        "ls": "-",
        "marker": "o",
        "mfc": "#0072B2",
        "ms": 5.5,
        "lw": 1.90,
        "zorder": 10,
        "ul_x_scale": 1.005,
    },
    "theory_3st": {
        "label": "3ST Gluckstern Theory",
        "short": "3ST Theory",
        "topology": "3st",
        "is_theory": True,
        "color": "#1D4ED8",
        "ls": "-.",
        "marker": None,
        "mfc": None,
        "ms": 0.0,
        "lw": 1.90,
        "zorder": 5,
        "ul_x_scale": 1.0,
    },
    "s16_unrot_4st": {
        "label": "4ST Unrotated (Private)",
        "short": "4ST Unrot",
        "topology": "4st",
        "is_theory": False,
        "color": "#E69F00",
        "ls": ":",
        "marker": "^",
        "mfc": "white",
        "ms": 5.4,
        "lw": 1.65,
        "zorder": 7,
        "ul_x_scale": 1.035,
    },
    "s16_rot_4st": {
        "label": "4ST Rotated (Private)",
        "short": "4ST Rot",
        "topology": "4st",
        "is_theory": False,
        "color": "#C41E3A",
        "ls": "-",
        "marker": "s",
        "mfc": "#C41E3A",
        "ms": 5.5,
        "lw": 1.95,
        "zorder": 11,
        "ul_x_scale": 1.065,
    },
    "theory_4st": {
        "label": "4ST Gluckstern Theory",
        "short": "4ST Theory",
        "topology": "4st",
        "is_theory": True,
        "color": "#7F1D1D",
        "ls": (0, (6.0, 2.5)),  # long-dash
        "marker": None,
        "mfc": None,
        "ms": 0.0,
        "lw": 1.95,
        "zorder": 5,
        "ul_x_scale": 1.0,
    },
}

LAYOUT_CURVES: dict[str, tuple[str, ...]] = {
    "3st": ("master_3st", "s16_unrot_3st", "s16_rot_3st", "theory_3st"),
    "4st": ("s16_unrot_4st", "s16_rot_4st", "theory_4st"),
    "combined": (
        "master_3st",
        "s16_unrot_3st",
        "s16_rot_3st",
        "theory_3st",
        "s16_unrot_4st",
        "s16_rot_4st",
        "theory_4st",
    ),
}

FIGURE_SPEC_TABLE: tuple[tuple[str, str, str, str], ...] = (
    ("fig01_res_iqr68_3st", "iqr68", "3st", "3ST Only"),
    ("fig02_res_iqr68_4st", "iqr68", "4st", "4ST Only"),
    ("fig03_res_iqr68_combined", "iqr68", "combined", "Combined 3ST + 4ST"),
    ("fig04_res_gauss_3st", "gauss", "3st", "3ST Only"),
    ("fig05_res_gauss_4st", "gauss", "4st", "4ST Only"),
    ("fig06_res_gauss_combined", "gauss", "combined", "Combined 3ST + 4ST"),
    ("fig07_misid_3st", "misid", "3st", "3ST Only"),
    ("fig08_misid_4st", "misid", "4st", "4ST Only"),
    ("fig09_misid_combined", "misid", "combined", "Combined 3ST + 4ST"),
)

DATASET_TITLES: dict[str, tuple[str, str]] = {
    "private_muon": (
        "Private Gun Muons (Air Gap, FASERNU-04)",
        "Private Gun Muons, Forward Post-KF1, Full-St Good95",
    ),
    "mc24_muon": (
        "Official MC24 FLUKA Muons (100047/100048, Pre-W p_gen)",
        "Official MC24 Muons (1.1 m W), Backward PRL2412",
    ),
    "mc24_muon_eloss": (
        "Official MC24 FLUKA Muons (100047/100048, Eloss-Corrected p_corr)",
        "Official MC24 Muons (Post-W p_corr), Backward PRL2412",
    ),
    "private_electron": (
        "Private Gun Electrons (Air Gap, FASERNU-04)",
        "Private Gun Electrons, Forward Post-KF1, Full-St Good95",
    ),
    "official_mc24_electron": (
        "Official MC24 FORESEE Decay-Volume e+/e- (110033/38/111245)",
        "Official MC24 FORESEE e+/e-, Backward DV Isolated Good95",
    ),
    "official_mc22_100020_electron": (
        "Official MC22 100020 Single-Electron MDC Control (TI12MC03)",
        "Official MC22 100020 Single e+/-, Backward Good95",
    ),
}

Y_LABEL_IQR68 = r"$\mathrm{IQR}_{68} = (Q_{84.13} - Q_{15.87}) / 2\;\;\mathrm{of}\;\;q_{\mathrm{true}}\,p_{\mathrm{true}}\,(q/p)_{\mathrm{fit}} - 1$"
Y_LABEL_GAUSS = r"$\mathrm{Gaussian\ Fit}\;\sigma\;\;\mathrm{of}\;\;q_{\mathrm{true}}\,p_{\mathrm{true}}\,(q/p)_{\mathrm{fit}} - 1$"
Y_LABEL_MISID = r"$P_{\mathrm{misID}} = P(q_{\mathrm{reco}} \neq q_{\mathrm{true}})$ [%]"
Y_LABEL_EFF = r"Charge-ID Efficiency $\varepsilon_{\mathrm{CID}} = 1 - P_{\mathrm{misID}}$ [%]"

LOG_P_TICKS_DEFAULT: tuple[float, ...] = (10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 5000.0)

DIRECTION_DISPLAY_NAMES: dict[str, str] = {
    "bwd": "Backward",
    "fwd": "Forward",
    "merge": "Merged",
}


def _get_dataset_title_and_desc(ds_id: str, direction: str, selection: str) -> tuple[str, str]:
    """Return `(title, single_line_desc)` with dynamic per-direction label for `mc24_muon_eloss`."""
    if ds_id == "mc24_muon_eloss":
        dir_lbl = DIRECTION_DISPLAY_NAMES.get(direction, direction.upper())
        sel_lbl = "PRL2412" if selection == "prl2412_matched" else selection
        return (
            "Official MC24 FLUKA Muons (100047/100048, Eloss-Corrected p_corr)",
            f"Official MC24 Muons (Post-W p_corr), {dir_lbl} {sel_lbl}",
        )
    return DATASET_TITLES.get(ds_id, (ds_id, f"{ds_id} ({direction}, {selection})"))


def _detect_available_directions(summary: Mapping[str, Any]) -> list[str]:
    """Return canonical ordered available directions present in `summary`."""
    raw = summary.get("available_directions")
    if isinstance(raw, (list, tuple)) and raw:
        found = [str(d) for d in raw if str(d)]
        ordered = [d for d in ("bwd", "fwd", "merge") if d in found]
        for d in found:
            if d not in ordered:
                ordered.append(d)
        if ordered:
            return ordered
    dirs_seen: set[str] = set()
    for cnode in (summary.get("curves") or {}).values():
        if isinstance(cnode, Mapping):
            by_d = cnode.get("by_direction")
            if isinstance(by_d, Mapping):
                dirs_seen.update(str(k) for k in by_d.keys())
    ordered = [d for d in ("bwd", "fwd", "merge") if d in dirs_seen]
    for d in sorted(dirs_seen):
        if d not in ordered:
            ordered.append(d)
    if not ordered:
        return [str(summary.get("primary_direction", "bwd"))]
    return ordered


def _compute_global_shared_ylims(
    summary: Mapping[str, Any],
    directions: Sequence[str],
    selection: str,
    xlim: tuple[float, float],
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Compute ONE global `res_ylim` and ONE global `misid_ylim` across all directions."""
    res_lo, res_hi = float("inf"), 0.0
    mis_lo, mis_hi = float("inf"), 0.0
    for d in directions:
        rlo, rhi = _compute_shared_resolution_ylim(summary, str(d), selection, xlim)
        mlo, mhi = _compute_shared_misid_ylim(summary, str(d), selection, xlim)
        res_lo = min(res_lo, rlo)
        res_hi = max(res_hi, rhi)
        mis_lo = min(mis_lo, mlo)
        mis_hi = max(mis_hi, mhi)
    if not math.isfinite(res_lo) or res_lo <= 0.0:
        res_lo, res_hi = (2.0e-3, 2.0)
    if not math.isfinite(mis_lo) or mis_lo <= 0.0:
        mis_lo, mis_hi = (1.0e-2, 65.0)
    return (res_lo, res_hi), (mis_lo, mis_hi)


# ---------------------------------------------------------------------------
# Style Loader & Numerical Extractors
# ---------------------------------------------------------------------------


def _apply_style(allow_fallback: bool = False) -> bool:
    """Activate official `faser-mpl-style` (`faser`) or fail fast unless fallback requested."""
    if HAS_FASER_STYLE and fms is not None:
        fms.use_faser_style("faser")
        plt.rcParams.update(
            {
                "font.size": 9.8,
                "axes.titlesize": 10.2,
                "axes.labelsize": 9.5,
                "xtick.labelsize": 8.6,
                "ytick.labelsize": 8.6,
                "legend.fontsize": 7.6,
                "savefig.dpi": 300,
            }
        )
        return True
    if not allow_fallback:
        raise RuntimeError(
            "faser_mpl_style is required for Stage 16 publication figures! "
            "Source LCG_107 with /eos/home-x/xcheng/FASER/faser-mpl-style/src on PYTHONPATH, "
            "or pass --allow-style-fallback explicitly for headless tests."
        )
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.size": 9.8,
            "axes.titlesize": 10.2,
            "axes.labelsize": 9.5,
            "xtick.labelsize": 8.6,
            "ytick.labelsize": 8.6,
            "legend.fontsize": 7.6,
            "axes.grid": False,
            "savefig.dpi": 300,
        }
    )
    return False


def _dataset_xlim(summary: Mapping[str, Any]) -> tuple[float, float]:
    edges = [float(v) for v in (summary.get("bin_edges_GeV") or []) if _safe_float(v) is not None]
    if edges:
        lo = max(8.0, min(edges) * 0.82)
        hi = max(edges) * 1.15
        return (lo, hi)
    return (8.5, 5800.0)


def _extract_theory_arrays(
    summary: Mapping[str, Any],
    topo: str,
    metric: str,
    xlim: tuple[float, float],
) -> tuple[np.ndarray, np.ndarray]:
    """Extract smooth 40-pt `(x, y)` theory arrays from `summary['theory']`."""
    th = summary.get("theory") or {}
    p_raw = th.get("p_grid_40pt_GeV") or []
    node = th.get(f"theory_{topo}") or {}
    y_key = "misid_gauss_prob" if metric == "misid" else "delta_rel"
    y_raw = node.get(y_key) or []
    if len(p_raw) < 2 or len(p_raw) != len(y_raw):
        return np.array([], dtype=np.float64), np.array([], dtype=np.float64)
    px = np.asarray([float(v) if v is not None else np.nan for v in p_raw], dtype=np.float64)
    py = np.asarray([float(v) if v is not None else np.nan for v in y_raw], dtype=np.float64)
    m = np.isfinite(px) & np.isfinite(py) & (px >= xlim[0] * 0.95) & (px <= xlim[1] * 1.02)
    return px[m], py[m]


def _interp_theory_at_x(
    summary: Mapping[str, Any],
    topo: str,
    metric: str,
    x_vals: np.ndarray,
) -> np.ndarray:
    """Evaluate exact closed-form `summary['theory']` at arbitrary `x_vals` [GeV].

    Uses exact closed-form `delta_th(x)` from `summary['theory']['coefficients']`
    (`a3, b3` for `3st`; `a4, b4, c4, d4` for `4st`) and `0.5 * erfc(1 / (sqrt(2) * delta_th))`
    for `metric == "misid"`, falling back to log-log `delta_rel` interpolation + `0.5 * erfc(...)`
    only when `coefficients` is absent.
    """
    xv = np.asarray(x_vals, dtype=np.float64)
    out = np.full(xv.shape, np.nan, dtype=np.float64)
    if xv.size == 0:
        return out

    th = summary.get("theory") or {}
    coeffs = th.get("coefficients") if isinstance(th, Mapping) else None
    delta_out = np.full(xv.shape, np.nan, dtype=np.float64)
    used_closed_form = False

    if isinstance(coeffs, Mapping):
        valid_x = np.isfinite(xv) & (xv > 0.0)
        if topo == "3st":
            a3 = _safe_float(coeffs.get("a3"))
            b3 = _safe_float(coeffs.get("b3"))
            if a3 is not None and b3 is not None and a3 >= 0.0 and b3 >= 0.0 and (a3 > 0.0 or b3 > 0.0):
                if np.any(valid_x):
                    pv = xv[valid_x]
                    delta_out[valid_x] = np.sqrt(a3 * (pv * pv) + b3)
                used_closed_form = True
        elif topo == "4st":
            a4 = _safe_float(coeffs.get("a4"))
            b4 = _safe_float(coeffs.get("b4"))
            c4 = _safe_float(coeffs.get("c4"))
            d4 = _safe_float(coeffs.get("d4"))
            if (
                a4 is not None
                and b4 is not None
                and c4 is not None
                and d4 is not None
                and a4 >= 0.0
                and d4 >= 0.0
            ):
                if np.any(valid_x):
                    pv = xv[valid_x]
                    if c4 == 0.0 and d4 == 0.0:
                        rad = a4 * (pv * pv) + b4
                    else:
                        hi = pv > 1.0
                        p_hi = np.where(hi, pv, 1.0)
                        p2_hi = p_hi * p_hi
                        ratio_hi = (a4 * p2_hi + b4 + c4 / p2_hi) / (1.0 + d4 / p2_hi)
                        p_lo = np.where(hi, 1.0, pv)
                        p2_lo = p_lo * p_lo
                        ratio_lo = ((a4 * p2_lo + b4) * p2_lo + c4) / (p2_lo + d4)
                        rad = np.where(hi, ratio_hi, ratio_lo)
                    delta_out[valid_x] = np.sqrt(np.maximum(rad, 0.0))
                used_closed_form = True

    if not used_closed_form:
        p_raw = th.get("p_grid_40pt_GeV") or []
        node = th.get(f"theory_{topo}") or {}
        d_raw = node.get("delta_rel") or []
        if len(p_raw) < 2 or len(p_raw) != len(d_raw):
            return out
        px = np.asarray([float(v) if v is not None else np.nan for v in p_raw], dtype=np.float64)
        pd = np.asarray([float(v) if v is not None else np.nan for v in d_raw], dtype=np.float64)
        good = np.isfinite(px) & np.isfinite(pd) & (px > 0.0) & (pd > 0.0)
        if int(np.sum(good)) < 2:
            return out
        lx = np.log(px[good])
        ld = np.log(pd[good])
        order = np.argsort(lx)
        lx = lx[order]
        ld = ld[order]
        in_r = np.isfinite(xv) & (xv > 0.0) & (np.log(xv) >= lx[0] - 0.05) & (np.log(xv) <= lx[-1] + 0.05)
        if np.any(in_r):
            delta_out[in_r] = np.exp(np.interp(np.log(xv[in_r]), lx, ld))

    if metric != "misid":
        return delta_out

    inv_sqrt2 = 1.0 / math.sqrt(2.0)
    valid_d = np.isfinite(delta_out)
    if np.any(valid_d):
        vals = delta_out[valid_d]
        probs = np.empty(vals.shape, dtype=np.float64)
        for idx, dv in np.ndenumerate(vals):
            d = float(dv)
            if d <= 0.0:
                probs[idx] = 0.0
            elif math.isinf(d):
                probs[idx] = 0.5
            else:
                probs[idx] = min(max(0.5 * math.erfc(inv_sqrt2 / d), 0.0), 0.5)
        out[valid_d] = probs
    return out


def _get_curve_points(
    summary: Mapping[str, Any],
    curve_key: str,
    direction: str,
    selection: str,
) -> list[dict[str, Any]]:
    node = (
        summary.get("curves", {})
        .get(curve_key, {})
        .get("by_direction", {})
        .get(direction, {})
        .get("by_selection", {})
        .get(selection, {})
    )
    pts = node.get("points") if isinstance(node, Mapping) else None
    return list(pts) if isinstance(pts, list) else []


def _extract_resolution_series(
    points: Sequence[Mapping[str, Any]],
    metric: str,
) -> dict[str, Any]:
    """Extract `(x, y, err_lo, err_hi, n_tot, rows)` for `iqr68` or `gauss`."""
    rows_out: list[dict[str, Any]] = []
    pts: list[tuple[float, float, float, float, str]] = []
    total_n = 0

    for rec in points:
        if not isinstance(rec, Mapping):
            continue
        x = _safe_float(rec.get("p_center_GeV"))
        n_fin = _safe_int(rec.get("n_finite_qop"), 0)
        bkey = str(rec.get("bin_key", ""))
        if x is None or n_fin <= 0:
            continue

        if metric == "iqr68":
            sub = rec.get("iqr68") or {}
            y = _safe_float(sub.get("val"))
            ci_lo = _safe_float(sub.get("ci_lo"))
            ci_hi = _safe_float(sub.get("ci_hi"))
        elif metric == "gauss":
            sub = rec.get("gauss_fit") or {}
            y = _safe_float(sub.get("sigma"))
            ci_lo = _safe_float(sub.get("sigma_ci_lo"))
            ci_hi = _safe_float(sub.get("sigma_ci_hi"))
            if ci_lo is None or ci_hi is None:
                se = _safe_float(sub.get("sigma_se"))
                if y is not None and se is not None:
                    ci_lo = max(0.0, y - 1.95996 * se)
                    ci_hi = y + 1.95996 * se
        else:
            raise ValueError(f"Unsupported resolution metric: {metric!r}")

        if y is None or y <= 0.0:
            continue
        elo = max(0.0, y - ci_lo) if (ci_lo is not None and ci_lo >= 0.0) else 0.0
        ehi = max(0.0, ci_hi - y) if (ci_hi is not None and ci_hi >= y) else 0.0
        total_n += n_fin
        pts.append((float(x), float(y), float(elo), float(ehi), bkey))
        rows_out.append(
            {
                "bin_key": bkey,
                "p_center_GeV": float(x),
                "n_finite_qop": n_fin,
                "val": float(y),
                "ci_lo": float(y - elo),
                "ci_hi": float(y + ehi),
            }
        )

    if pts:
        px = np.array([p[0] for p in pts], dtype=np.float64)
        py = np.array([p[1] for p in pts], dtype=np.float64)
        elo = np.array([p[2] for p in pts], dtype=np.float64)
        ehi = np.array([p[3] for p in pts], dtype=np.float64)
        bkeys = [p[4] for p in pts]
    else:
        empty = np.array([], dtype=np.float64)
        px = py = elo = ehi = empty
        bkeys = []

    return {
        "px": px,
        "py": py,
        "elo": elo,
        "ehi": ehi,
        "bin_keys": bkeys,
        "total_n": total_n,
        "rows": rows_out,
    }


def _extract_misid_series(points: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Extract exact unclamped Clopper-Pearson `k > 0` points and `k == 0` UL95 points."""
    pos_pts: list[tuple[float, float, float, float, str]] = []
    ul_pts: list[tuple[float, float, str]] = []
    rows_out: list[dict[str, Any]] = []
    total_n = 0
    total_k = 0

    for rec in points:
        if not isinstance(rec, Mapping):
            continue
        x = _safe_float(rec.get("p_center_GeV"))
        bkey = str(rec.get("bin_key", ""))
        cm = rec.get("charge_misid") or {}
        n_val = _safe_int(cm.get("n"), 0)
        k_val = _safe_int(cm.get("k"), 0)
        if x is None or n_val <= 0:
            continue
        rate = _safe_float(cm.get("rate"))
        cp_lo = _safe_float(cm.get("cp95_lo"))
        cp_hi = _safe_float(cm.get("cp95_hi"))
        ul95 = _safe_float(cm.get("ul95"))
        if ul95 is None and k_val == 0:
            ul95 = _onesided_ul95_zero(n_val)
        if rate is None:
            continue

        total_n += n_val
        total_k += k_val
        rows_out.append(
            {
                "bin_key": bkey,
                "p_center_GeV": float(x),
                "n": n_val,
                "k": k_val,
                "rate": float(rate),
                "cp95_lo": cp_lo,
                "cp95_hi": cp_hi,
                "ul95": ul95,
                "is_upper_limit": k_val == 0,
            }
        )
        if k_val > 0 and rate > 0.0 and cp_lo is not None and cp_hi is not None:
            # NEVER clamp CP95 lower bound (exact CP95 lo > 0 whenever k > 0!)
            pos_pts.append((float(x), float(rate), float(rate - cp_lo), float(cp_hi - rate), bkey))
        elif k_val == 0 and ul95 is not None and ul95 > 0.0:
            ul_pts.append((float(x), float(ul95), bkey))

    if pos_pts:
        px = np.array([p[0] for p in pos_pts], dtype=np.float64)
        py = np.array([p[1] for p in pos_pts], dtype=np.float64)
        elo = np.array([p[2] for p in pos_pts], dtype=np.float64)
        ehi = np.array([p[3] for p in pos_pts], dtype=np.float64)
        pos_bkeys = [p[4] for p in pos_pts]
    else:
        empty = np.array([], dtype=np.float64)
        px = py = elo = ehi = empty
        pos_bkeys = []

    if ul_pts:
        ux = np.array([u[0] for u in ul_pts], dtype=np.float64)
        uy = np.array([u[1] for u in ul_pts], dtype=np.float64)
        ul_bkeys = [u[2] for u in ul_pts]
    else:
        empty = np.array([], dtype=np.float64)
        ux = uy = empty
        ul_bkeys = []

    return {
        "px": px,
        "py": py,
        "elo": elo,
        "ehi": ehi,
        "pos_bin_keys": pos_bkeys,
        "ux": ux,
        "uy": uy,
        "ul_bin_keys": ul_bkeys,
        "total_n": total_n,
        "total_k": total_k,
        "rows": rows_out,
    }


def _compute_shared_resolution_ylim(
    summary: Mapping[str, Any],
    direction: str,
    selection: str,
    xlim: tuple[float, float],
) -> tuple[float, float]:
    """Compute ONE shared log-y `(ymin, ymax)` across ALL 6 resolution figures in a dataset."""
    lo = float("inf")
    hi = 0.0
    for ckey in ("master_3st", "s16_unrot_3st", "s16_rot_3st", "s16_unrot_4st", "s16_rot_4st"):
        pts = _get_curve_points(summary, ckey, direction, selection)
        for metric in ("iqr68", "gauss"):
            ser = _extract_resolution_series(pts, metric)
            if ser["py"].size > 0:
                y_l = ser["py"] - ser["elo"]
                pos_l = y_l[y_l > 0.0]
                if pos_l.size > 0:
                    lo = min(lo, float(np.min(pos_l)))
                else:
                    lo = min(lo, float(np.min(ser["py"])) * 0.8)
                hi = max(hi, float(np.max(ser["py"] + ser["ehi"])))
    for topo in ("3st", "4st"):
        _, ty = _extract_theory_arrays(summary, topo, "iqr68", xlim)
        ty_pos = ty[ty > 0.0]
        if ty_pos.size > 0:
            lo = min(lo, float(np.min(ty_pos)))
            hi = max(hi, float(np.max(ty_pos)))

    if not math.isfinite(lo) or lo <= 0.0:
        lo = 2.0e-3
    if hi <= lo:
        hi = max(2.0, lo * 100.0)
    return (lo * 0.65, hi * 1.95)


def _compute_shared_misid_ylim(
    summary: Mapping[str, Any],
    direction: str,
    selection: str,
    xlim: tuple[float, float],
) -> tuple[float, float]:
    """Compute ONE shared log-y `(ymin_pct, ymax_pct)` across ALL 3 Charge Mis-ID figures."""
    lo = float("inf")
    hi = 0.0
    for ckey in ("master_3st", "s16_unrot_3st", "s16_rot_3st", "s16_unrot_4st", "s16_rot_4st"):
        pts = _get_curve_points(summary, ckey, direction, selection)
        ser = _extract_misid_series(pts)
        if ser["py"].size > 0:
            y_l = (ser["py"] - ser["elo"]) * 100.0
            pos_l = y_l[y_l > 0.0]
            if pos_l.size > 0:
                lo = min(lo, float(np.min(pos_l)))
            hi = max(hi, float(np.max((ser["py"] + ser["ehi"]) * 100.0)))
        if ser["uy"].size > 0:
            lo = min(lo, float(np.min(ser["uy"] * 100.0 * 0.62)))
            hi = max(hi, float(np.max(ser["uy"] * 100.0)))
    for topo in ("3st", "4st"):
        _, ty = _extract_theory_arrays(summary, topo, "misid", xlim)
        ty_pos = ty[ty > 0.0] * 100.0
        if ty_pos.size > 0:
            hi = max(hi, float(np.max(ty_pos)))

    if not math.isfinite(lo) or lo <= 0.0:
        lo = 1.0e-2
    else:
        lo = min(1.0e-2, lo * 0.68)
    hi = max(65.0, hi * 1.75)
    return (lo, hi)


def _format_electron_4st_callout(summary: Mapping[str, Any]) -> str:
    """Build crisp English physics callout explaining 4ST Veto-Pb electron absorption."""
    note = summary.get("canary_4st_pb_note") or {}
    pb_x0 = _safe_float(note.get("veto_pb_x0")) or 17.82
    if note.get("present") and _safe_int(note.get("n_events"), 0) > 0:
        n_ev = _safe_int(note.get("n_events"), 0)
        k_rot = _safe_int(note.get("n_surviving_rot_4st"), 0)
        ul95 = _safe_float(note.get("ul95_pct"))
        ul_str = f"< {ul95:.2f}%" if ul95 is not None else "n/a"
        return (
            f"No empirical 4ST electrons: {pb_x0:.2f} X0 Veto Pb wall\n"
            f"absorbs primary e+/- before S1.\n"
            f"4ST Pb canary: {k_rot} / {n_ev:,} full-4ST tracks\n"
            f"(95% CL survival UL {ul_str}); curve = non-radiative theory."
        )
    return (
        f"No empirical 4ST electrons: {pb_x0:.2f} X0 Veto Pb wall\n"
        f"absorbs primary e+/- before S1.\n"
        f"Curve shows non-radiative 4ST Gluckstern reference."
    )


def _draw_ratio_panel_limits(ax: plt.Axes, vals: Sequence[float], *, log_scale: bool) -> None:
    """Compute data-driven ratio panel y-limits (NO hardcoded bottom clamps!)."""
    clean = [float(v) for v in vals if math.isfinite(v) and (v > 0.0 if log_scale else True)]
    if log_scale:
        ax.set_yscale("log")
        if clean:
            lo = min(min(clean), 1.0)
            hi = max(max(clean), 1.0)
            span = max(hi / max(lo, 1.0e-12), 1.5)
            pad = span ** 0.18
            ax.set_ylim(lo / pad, hi * pad)
        else:
            ax.set_ylim(0.5, 2.0)
    else:
        if clean:
            lo = min(min(clean), 1.0)
            hi = max(max(clean), 1.0)
            span = max(hi - lo, 0.25)
            ax.set_ylim(lo - 0.18 * span, hi + 0.22 * span)
        else:
            ax.set_ylim(0.5, 1.5)


# ---------------------------------------------------------------------------
# Plot Family 1 & 2: Resolution (`IQR68` and `Direct Gaussian Fit sigma`)
# ---------------------------------------------------------------------------


def _render_resolution_figure(
    summary: Mapping[str, Any],
    *,
    fig_id: str,
    metric: str,
    layout: str,
    layout_title: str,
    direction: str,
    selection: str,
    xlim: tuple[float, float],
    shared_ylim: tuple[float, float],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    bin_counts_fig: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, (ax_top, ax_bot) = plt.subplots(
        2,
        1,
        figsize=(9.6, 7.6),
        sharex=True,
        gridspec_kw={"height_ratios": [0.70, 0.30], "hspace": 0.06},
    )

    ds_id = str(summary.get("dataset_id", "unknown"))
    has_4st_emp = bool(summary.get("has_4st_empirical", False))
    truth_lbl = str(summary.get("truth_p_label", "p_true"))
    ds_title, ds_desc = _get_dataset_title_and_desc(ds_id, direction, selection)
    assert "\n" not in ds_desc, f"draw_faser_label desc must be single-line, got {ds_desc!r}"

    curves_in_layout = LAYOUT_CURVES[layout]
    emp_series_cache: dict[str, dict[str, Any]] = {}
    fig_table: dict[str, Any] = {"metric": metric, "layout": layout, "curves": {}, "ratios": {}}

    # ---- Top Panel: Empirical Curves + Smooth 40-pt Gluckstern Theory ----
    for ckey in curves_in_layout:
        spec = CURVE_REGISTRY[ckey]
        if spec["is_theory"]:
            topo = spec["topology"]
            tx, ty = _extract_theory_arrays(summary, topo, metric, xlim)
            if tx.size >= 2:
                ln = ax_top.plot(
                    tx,
                    ty,
                    color=spec["color"],
                    ls=spec["ls"],
                    lw=spec["lw"],
                    alpha=0.90,
                    zorder=spec["zorder"],
                    label=spec["label"],
                )
                tracker.record_line(f"{fig_id}_top_{ckey}", ln, tx, ty)
                fig_table["curves"][ckey] = {"x": tx.tolist(), "y": ty.tolist()}
            continue

        if spec["topology"] == "4st" and not has_4st_emp:
            continue

        pts = _get_curve_points(summary, ckey, direction, selection)
        ser = _extract_resolution_series(pts, metric)
        emp_series_cache[ckey] = ser
        fig_table["curves"][ckey] = ser["rows"]
        if ser["px"].size == 0:
            continue

        eb = ax_top.errorbar(
            ser["px"],
            ser["py"],
            yerr=[ser["elo"].tolist(), ser["ehi"].tolist()],
            fmt=f"{spec['marker']}{spec['ls']}",
            color=spec["color"],
            mfc=spec["mfc"],
            mec=spec["color"],
            mew=1.25,
            ms=spec["ms"],
            lw=spec["lw"],
            elinewidth=1.1,
            capsize=2.3,
            zorder=spec["zorder"],
            label=f"{spec['label']} (N={ser['total_n']:,})",
        )
        tracker.record_line(
            f"{fig_id}_top_{ckey}",
            eb,
            ser["px"],
            ser["py"],
            ref_err_lo=ser["elo"],
            ref_err_hi=ser["ehi"],
        )

    ax_top.set_yscale("log")
    ax_top.set_ylim(*shared_ylim)
    ax_top.set_ylabel(Y_LABEL_IQR68 if metric == "iqr68" else Y_LABEL_GAUSS)
    metric_title = "IQR68 Curvature Resolution" if metric == "iqr68" else "Direct Gaussian Fit sigma Resolution"
    ax_top.set_title(
        f"{ds_title}: {metric_title} ({layout_title})\n"
        f"Direction: {direction.upper()} | Selection: {selection} | Truth Reference: {truth_lbl}",
        pad=8,
    )
    ax_top.grid(True, which="major", alpha=0.26)
    ax_top.grid(True, which="minor", alpha=0.10)

    handles, labels = ax_top.get_legend_handles_labels()
    if handles:
        ax_top.legend(
            handles,
            labels,
            frameon=True,
            facecolor="white",
            framealpha=0.94,
            edgecolor="#cbd5e1",
            loc="upper left",
            ncol=1 if len(handles) <= 4 else 2,
            fontsize=7.3,
            columnspacing=0.9,
            handletextpad=0.45,
            handlelength=LEGEND_HANDLELENGTH,
        )

    _stamp(
        ax_top,
        use_fms,
        status="Simulation Internal",
        desc=ds_desc,
        loc="lower right",
        fontsize=7.6,
    )

    if not has_4st_emp and layout == "4st":
        ax_top.text(
            0.50,
            0.34,
            _format_electron_4st_callout(summary),
            transform=ax_top.transAxes,
            ha="center",
            va="center",
            fontsize=8.2,
            color="#7F1D1D",
            bbox={"boxstyle": "round,pad=0.45", "facecolor": "#FEF2F2", "edgecolor": "#DC2626", "alpha": 0.96},
            zorder=15,
        )

    # ---- Bottom Panel: Obs / Theory (3ST/4ST) or 4ST/3ST / Unrot/Rot (Combined) ----
    ax_bot.axhline(1.0, color=COLOR_DARK_SLATE, ls="--", lw=1.15, zorder=2, label="Reference (1.0)")
    ratio_vals_seen: list[float] = []

    if layout in ("3st", "4st"):
        topo = layout
        emp_keys = [k for k in curves_in_layout if not CURVE_REGISTRY[k]["is_theory"]]
        for ckey in emp_keys:
            ser = emp_series_cache.get(ckey)
            if ser is None or ser["px"].size == 0:
                continue
            th_y = _interp_theory_at_x(summary, topo, metric, ser["px"])
            ok = np.isfinite(th_y) & (th_y > 0.0)
            if not np.any(ok):
                continue
            rx = ser["px"][ok]
            ry = ser["py"][ok] / th_y[ok]
            relo = ser["elo"][ok] / th_y[ok]
            rehi = ser["ehi"][ok] / th_y[ok]
            spec = CURVE_REGISTRY[ckey]
            eb_r = ax_bot.errorbar(
                rx,
                ry,
                yerr=[relo.tolist(), rehi.tolist()],
                fmt=f"{spec['marker']}{spec['ls']}",
                color=spec["color"],
                mfc=spec["mfc"],
                mec=spec["color"],
                mew=1.15,
                ms=4.8,
                lw=1.55,
                elinewidth=1.0,
                capsize=2.0,
                zorder=spec["zorder"],
                label=f"{spec['short']} / {topo.upper()} Theory",
            )
            tracker.record_line(
                f"{fig_id}_bot_{ckey}_over_theory",
                eb_r,
                rx,
                ry,
                ref_err_lo=relo,
                ref_err_hi=rehi,
            )
            ratio_vals_seen.extend((ry - relo).tolist())
            ratio_vals_seen.extend((ry + rehi).tolist())
            fig_table["ratios"][f"{ckey}_over_theory_{topo}"] = {
                "x": rx.tolist(),
                "y": ry.tolist(),
                "elo": relo.tolist(),
                "ehi": rehi.tolist(),
            }
        ax_bot.set_ylabel(f"Obs / {topo.upper()} Theory")
        if layout == "4st" and not has_4st_emp:
            ax_bot.text(
                0.50,
                0.24,
                "4ST empirical electrons absorbed in 17.82 X0 Veto Pb (no Obs / Theory ratio).",
                transform=ax_bot.transAxes,
                ha="center",
                va="center",
                fontsize=7.8,
                color="#7F1D1D",
            )
    else:
        # Combined layout: 4ST/3ST (when 4ST empirical exists) or 3ST Unrot/Rot & Master/Rot (electrons)
        if has_4st_emp:
            pairs = (
                ("s16_rot_4st", "s16_rot_3st", "4ST Rot / 3ST Rot", "#C41E3A", "s", "-", "#C41E3A"),
                ("s16_unrot_4st", "s16_unrot_3st", "4ST Unrot / 3ST Unrot", "#E69F00", "^", ":", "white"),
            )
            ax_bot.set_ylabel("4ST / 3ST Ratio")
        else:
            pairs = (
                ("s16_unrot_3st", "s16_rot_3st", "3ST Unrot / 3ST Rot", "#56B4E9", "v", ":", "white"),
                ("master_3st", "s16_rot_3st", "3ST Master / 3ST Rot", "#111827", "s", "--", "white"),
            )
            ax_bot.set_ylabel("Ratio to 3ST Rot")

        for c_num, c_den, lbl, col, mk, ls, mfc in pairs:
            sn = emp_series_cache.get(c_num)
            sd = emp_series_cache.get(c_den)
            if sn is None or sd is None or sn["px"].size == 0 or sd["px"].size == 0:
                continue
            den_by_k = {
                bk: (float(sd["px"][i]), float(sd["py"][i]), float(sd["elo"][i]), float(sd["ehi"][i]))
                for i, bk in enumerate(sd["bin_keys"])
            }
            rx_l: list[float] = []
            ry_l: list[float] = []
            relo_l: list[float] = []
            rehi_l: list[float] = []
            for i, bk in enumerate(sn["bin_keys"]):
                if bk not in den_by_k:
                    continue
                _, dy, delo, dehi = den_by_k[bk]
                ny = float(sn["py"][i])
                nelo = float(sn["elo"][i])
                nehi = float(sn["ehi"][i])
                if dy <= 0.0 or ny <= 0.0:
                    continue
                r = ny / dy
                r_lo = r * math.hypot(nelo / ny, dehi / dy)
                r_hi = r * math.hypot(nehi / ny, delo / dy)
                rx_l.append(float(sn["px"][i]))
                ry_l.append(r)
                relo_l.append(r_lo)
                rehi_l.append(r_hi)
            if rx_l:
                rx = np.asarray(rx_l, dtype=np.float64)
                ry = np.asarray(ry_l, dtype=np.float64)
                relo = np.asarray(relo_l, dtype=np.float64)
                rehi = np.asarray(rehi_l, dtype=np.float64)
                eb_r = ax_bot.errorbar(
                    rx,
                    ry,
                    yerr=[relo.tolist(), rehi.tolist()],
                    fmt=f"{mk}{ls}",
                    color=col,
                    mfc=mfc,
                    mec=col,
                    mew=1.15,
                    ms=4.8,
                    lw=1.55,
                    elinewidth=1.0,
                    capsize=2.0,
                    zorder=8,
                    label=lbl,
                )
                tracker.record_line(
                    f"{fig_id}_bot_{c_num}_over_{c_den}",
                    eb_r,
                    rx,
                    ry,
                    ref_err_lo=relo,
                    ref_err_hi=rehi,
                )
                ratio_vals_seen.extend((ry - relo).tolist())
                ratio_vals_seen.extend((ry + rehi).tolist())
                fig_table["ratios"][f"{c_num}_over_{c_den}"] = {
                    "x": rx.tolist(),
                    "y": ry.tolist(),
                    "elo": relo.tolist(),
                    "ehi": rehi.tolist(),
                }

        # Smooth Theory 4ST / Theory 3ST reference line on Combined ratio panel (only when 4ST empirical exists)
        if has_4st_emp:
            tx3, ty3 = _extract_theory_arrays(summary, "3st", metric, xlim)
            tx4, ty4 = _extract_theory_arrays(summary, "4st", metric, xlim)
            if tx3.size >= 2 and tx4.size == tx3.size and np.allclose(tx3, tx4, rtol=1e-9):
                ok = (ty3 > 0.0) & (ty4 > 0.0)
                if int(np.sum(ok)) >= 2:
                    rth = ty4[ok] / ty3[ok]
                    ln_t = ax_bot.plot(
                        tx3[ok],
                        rth,
                        color="#7F1D1D",
                        ls=(0, (6.0, 2.5)),
                        lw=1.55,
                        alpha=0.85,
                        zorder=4,
                        label="4ST / 3ST Gluckstern Theory",
                    )
                    tracker.record_line(f"{fig_id}_bot_theory_4st_over_3st", ln_t, tx3[ok], rth)
                    ratio_vals_seen.extend(rth.tolist())

    _draw_ratio_panel_limits(ax_bot, ratio_vals_seen, log_scale=True)
    ax_bot.grid(True, which="major", alpha=0.25)
    ax_bot.grid(True, which="minor", alpha=0.09)
    hb, lb = ax_bot.get_legend_handles_labels()
    if hb:
        ax_bot.legend(
            hb,
            lb,
            frameon=True,
            facecolor="white",
            framealpha=0.92,
            edgecolor="#cbd5e1",
            loc="best",
            ncol=2 if len(hb) <= 4 else 3,
            fontsize=6.9,
            columnspacing=0.8,
            handletextpad=0.4,
            handlelength=LEGEND_HANDLELENGTH,
        )

    _format_log_p_axis(ax_bot, xlim, LOG_P_TICKS_DEFAULT)
    ax_bot.set_xlabel(f"Truth Momentum {truth_lbl} [GeV]")

    if tracker.max_rel_diff > RECONCILIATION_TOL:
        raise AssertionError(
            f"Reconciliation tolerance exceeded in {fig_id}: max_rel_diff={tracker.max_rel_diff:.3e}"
        )

    bin_counts_fig[fig_id] = fig_table
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        fig_id,
        f"{ds_title} - {metric_title} ({layout_title})",
        f"Stage 16 {ds_id} ({direction}, {selection})",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Plot Family 3: Charge Mis-ID (`P_misID [%]` + Twin `eps_CID` Axis)
# ---------------------------------------------------------------------------


def _render_misid_figure(
    summary: Mapping[str, Any],
    *,
    fig_id: str,
    layout: str,
    layout_title: str,
    direction: str,
    selection: str,
    xlim: tuple[float, float],
    shared_ylim: tuple[float, float],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    bin_counts_fig: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, (ax_top, ax_bot) = plt.subplots(
        2,
        1,
        figsize=(9.6, 7.6),
        sharex=True,
        gridspec_kw={"height_ratios": [0.70, 0.30], "hspace": 0.06},
    )

    ds_id = str(summary.get("dataset_id", "unknown"))
    has_4st_emp = bool(summary.get("has_4st_empirical", False))
    truth_lbl = str(summary.get("truth_p_label", "p_true"))
    ds_title, ds_desc = _get_dataset_title_and_desc(ds_id, direction, selection)
    assert "\n" not in ds_desc, f"draw_faser_label desc must be single-line, got {ds_desc!r}"

    curves_in_layout = LAYOUT_CURVES[layout]
    emp_series_cache: dict[str, dict[str, Any]] = {}
    fig_table: dict[str, Any] = {"metric": "misid", "layout": layout, "curves": {}, "ratios": {}}

    # Horizontal 1% & 10% guides
    for g_pct in (1.0, 10.0):
        if shared_ylim[0] <= g_pct <= shared_ylim[1]:
            ax_top.axhline(g_pct, color="#64748b", ls="--", lw=0.85, alpha=0.55, zorder=1)

    below_floor_theory: list[tuple[Any, str]] = []
    any_ul_drawn = False

    # ---- Top Panel: Empirical Unclamped CP95 + Staggered k==0 UL95 + Theory ----
    for ckey in curves_in_layout:
        spec = CURVE_REGISTRY[ckey]
        if spec["is_theory"]:
            topo = spec["topology"]
            tx, ty = _extract_theory_arrays(summary, topo, "misid", xlim)
            if tx.size > 0:
                vis = (ty * 100.0) >= shared_ylim[0]
                n_vis = int(np.sum(vis))
                if n_vis >= 2:
                    ln = ax_top.plot(
                        tx[vis],
                        ty[vis] * 100.0,
                        color=spec["color"],
                        ls=spec["ls"],
                        lw=spec["lw"],
                        alpha=0.88,
                        zorder=spec["zorder"],
                        label=f"{spec['label']} (Gauss)",
                    )
                    tracker.record_line(f"{fig_id}_top_{ckey}", ln, tx[vis], ty[vis], y_scale=100.0)
                    fig_table["curves"][ckey] = {"x": tx[vis].tolist(), "y": ty[vis].tolist()}
                elif n_vis == 1:
                    ln = ax_top.plot(
                        tx[vis],
                        ty[vis] * 100.0,
                        color=spec["color"],
                        ls=spec["ls"],
                        marker="D",
                        ms=4.0,
                        lw=spec["lw"],
                        zorder=spec["zorder"],
                        label=f"{spec['label']} (Gauss)",
                    )
                    tracker.record_line(f"{fig_id}_top_{ckey}", ln, tx[vis], ty[vis], y_scale=100.0)
                else:
                    below_floor_theory.append(
                        (
                            Line2D([], [], color=spec["color"], ls=spec["ls"], lw=spec["lw"]),
                            f"{spec['label']} (< {shared_ylim[0]:.1e}%)",
                        )
                    )
            continue

        if spec["topology"] == "4st" and not has_4st_emp:
            continue

        pts = _get_curve_points(summary, ckey, direction, selection)
        ser = _extract_misid_series(pts)
        emp_series_cache[ckey] = ser
        fig_table["curves"][ckey] = ser["rows"]

        used_label = False
        if ser["px"].size > 0:
            eb = ax_top.errorbar(
                ser["px"],
                ser["py"] * 100.0,
                yerr=[(ser["elo"] * 100.0).tolist(), (ser["ehi"] * 100.0).tolist()],
                fmt=f"{spec['marker']}{spec['ls']}",
                color=spec["color"],
                mfc=spec["mfc"],
                mec=spec["color"],
                mew=1.25,
                ms=spec["ms"],
                lw=spec["lw"],
                elinewidth=1.1,
                capsize=2.3,
                zorder=spec["zorder"],
                label=f"{spec['label']} (N={ser['total_n']:,})",
            )
            tracker.record_line(
                f"{fig_id}_top_{ckey}_pos",
                eb,
                ser["px"],
                ser["py"],
                ref_err_lo=ser["elo"],
                ref_err_hi=ser["ehi"],
                y_scale=100.0,
            )
            used_label = True

        if ser["ux"].size > 0:
            arrow_len = ser["uy"] * 0.36
            xs = float(spec["ul_x_scale"])
            eb_ul = ax_top.errorbar(
                ser["ux"] * xs,
                ser["uy"] * 100.0,
                yerr=arrow_len * 100.0,
                uplims=True,
                fmt="_",
                color=spec["color"],
                ecolor=spec["color"],
                ms=4.8,
                mew=1.30,
                elinewidth=1.1,
                capsize=2.6,
                alpha=0.92,
                zorder=max(2, spec["zorder"] - 1),
                label=(None if used_label else f"{spec['label']} (N={ser['total_n']:,})"),
            )
            tracker.record_line(
                f"{fig_id}_top_{ckey}_ul95",
                eb_ul,
                ser["ux"],
                ser["uy"],
                ref_err_lo=arrow_len,
                ref_err_hi=np.zeros_like(arrow_len),
                x_scale=xs,
                y_scale=100.0,
            )
            any_ul_drawn = True

    ax_top.set_yscale("log")
    ax_top.set_ylim(*shared_ylim)
    ax_top.set_ylabel(Y_LABEL_MISID)
    ax_top.set_title(
        f"{ds_title}: Charge Mis-ID Rate ({layout_title})\n"
        f"Direction: {direction.upper()} | Selection: {selection} | Exact Unclamped Clopper-Pearson 95% CIs",
        pad=8,
    )
    ax_top.grid(True, which="major", alpha=0.26)
    ax_top.grid(True, which="minor", alpha=0.10)

    # Synchronized right twin axis: Charge-ID Efficiency eps_CID = 1 - P_misID [%]
    ax_right = ax_top.twinx()
    ax_right.set_yscale("log")
    ax_right.set_ylim(ax_top.get_ylim())
    eff_defs = (
        (0.001, "99.999%"),
        (0.01, "99.99%"),
        (0.1, "99.9%"),
        (1.0, "99%"),
        (10.0, "90%"),
        (30.0, "70%"),
    )
    ylo_c, yhi_c = ax_top.get_ylim()
    vis_pos = [p for p, _ in eff_defs if ylo_c <= p <= yhi_c]
    vis_lbl = [lbl for p, lbl in eff_defs if ylo_c <= p <= yhi_c]
    ax_right.set_yticks(vis_pos)
    ax_right.set_yticklabels(vis_lbl)
    ax_right.yaxis.set_minor_formatter(NullFormatter())
    ax_right.tick_params(axis="y", which="minor", length=0)
    ax_right.set_ylabel(Y_LABEL_EFF)

    handles, labels = ax_top.get_legend_handles_labels()
    for ph, pl in below_floor_theory:
        handles.append(ph)
        labels.append(pl)
    if any_ul_drawn:
        handles.append(Line2D([], [], color=COLOR_GRAY, marker=r"$\downarrow$", linestyle="None", ms=7.2, mew=0.6))
        labels.append("95% CL UL (k = 0)")
    if handles:
        ax_top.legend(
            handles,
            labels,
            frameon=True,
            facecolor="white",
            framealpha=0.94,
            edgecolor="#cbd5e1",
            loc="upper left",
            ncol=1 if len(handles) <= 5 else 2,
            fontsize=7.1,
            columnspacing=0.85,
            handletextpad=0.45,
            handlelength=LEGEND_HANDLELENGTH,
        )

    _stamp(
        ax_top,
        use_fms,
        status="Simulation Internal",
        desc=ds_desc,
        loc="lower right",
        fontsize=7.6,
    )

    if not has_4st_emp and layout == "4st":
        ax_top.text(
            0.50,
            0.36,
            _format_electron_4st_callout(summary),
            transform=ax_top.transAxes,
            ha="center",
            va="center",
            fontsize=8.2,
            color="#7F1D1D",
            bbox={"boxstyle": "round,pad=0.45", "facecolor": "#FEF2F2", "edgecolor": "#DC2626", "alpha": 0.96},
            zorder=15,
        )

    # ---- Bottom Panel: Obs / Theory (3ST/4ST) or Paired Unrot/Rot & 3ST/4ST (Combined) ----
    ax_bot.axhline(1.0, color=COLOR_DARK_SLATE, ls="--", lw=1.15, zorder=2, label="Reference (1.0)")
    ratio_vals_seen: list[float] = []
    any_lb_drawn = False

    if layout in ("3st", "4st"):
        topo = layout
        emp_keys = [k for k in curves_in_layout if not CURVE_REGISTRY[k]["is_theory"]]
        n_obs_over_th = 0
        for ckey in emp_keys:
            ser = emp_series_cache.get(ckey)
            if ser is None or ser["px"].size == 0:
                continue
            th_y = _interp_theory_at_x(summary, topo, "misid", ser["px"])
            ok = np.isfinite(th_y) & (th_y >= 1.0e-6)
            if not np.any(ok):
                continue
            rx = ser["px"][ok]
            ry = ser["py"][ok] / th_y[ok]
            relo = ser["elo"][ok] / th_y[ok]
            rehi = ser["ehi"][ok] / th_y[ok]
            spec = CURVE_REGISTRY[ckey]
            eb_r = ax_bot.errorbar(
                rx,
                ry,
                yerr=[relo.tolist(), rehi.tolist()],
                fmt=f"{spec['marker']}{spec['ls']}",
                color=spec["color"],
                mfc=spec["mfc"],
                mec=spec["color"],
                mew=1.15,
                ms=4.8,
                lw=1.55,
                elinewidth=1.0,
                capsize=2.0,
                zorder=spec["zorder"],
                label=f"{spec['short']} / {topo.upper()} Theory",
            )
            tracker.record_line(
                f"{fig_id}_bot_{ckey}_over_theory",
                eb_r,
                rx,
                ry,
                ref_err_lo=relo,
                ref_err_hi=rehi,
            )
            ratio_vals_seen.extend((ry - relo).tolist())
            ratio_vals_seen.extend((ry + rehi).tolist())
            fig_table["ratios"][f"{ckey}_over_theory_{topo}"] = {
                "x": rx.tolist(),
                "y": ry.tolist(),
                "elo": relo.tolist(),
                "ehi": rehi.tolist(),
            }
            n_obs_over_th += int(rx.size)
        ax_bot.set_ylabel(f"Obs / {topo.upper()} Theory")
        if layout == "4st" and not has_4st_emp:
            ax_bot.text(
                0.50,
                0.24,
                "4ST empirical electrons absorbed in 17.82 X0 Veto Pb (no Obs / Theory ratio).",
                transform=ax_bot.transAxes,
                ha="center",
                va="center",
                fontsize=7.8,
                color="#7F1D1D",
            )
        elif n_obs_over_th == 0:
            ax_bot.text(
                0.50,
                0.24,
                f"Gaussian theory P_misID < 1e-4% across plotted {topo.upper()} bins.",
                transform=ax_bot.transAxes,
                ha="center",
                va="center",
                fontsize=7.6,
                color="#475569",
            )
    else:
        paired_node = (
            summary.get("paired_ratios", {})
            .get(direction, {})
            .get(selection, {})
        )
        pair_plot_defs = [
            ("s16_unrot_3st_over_s16_rot_3st", "3ST Unrot / 3ST Rot", "#0072B2", "o", "-", "#0072B2", 0.97),
            ("master_3st_over_s16_rot_3st", "3ST Master / 3ST Rot", "#111827", "s", "--", "white", 0.995),
        ]
        if has_4st_emp:
            pair_plot_defs.extend(
                [
                    ("s16_unrot_4st_over_s16_rot_4st", "4ST Unrot / 4ST Rot", "#C41E3A", "s", "-", "#C41E3A", 1.02),
                    ("s16_rot_3st_over_s16_rot_4st", "3ST Rot / 4ST Rot", "#009E73", "D", "-.", "#009E73", 1.045),
                ]
            )

        total_lb_suppressed = 0
        for rkey, lbl, col, mk, ls, mfc, lb_xs in pair_plot_defs:
            rows = paired_node.get(rkey) or []
            fin_x: list[float] = []
            fin_y: list[float] = []
            fin_elo: list[float] = []
            fin_ehi: list[float] = []
            lb_x: list[float] = []
            lb_y: list[float] = []
            lb_suppressed_count = 0
            for rec in rows:
                x = _safe_float(rec.get("p_center_GeV"))
                rat = _safe_float(rec.get("ratio"))
                ci = rec.get("ratio_ci95")
                r_lo = _safe_float(ci[0]) if isinstance(ci, (list, tuple)) and len(ci) == 2 else None
                r_hi = _safe_float(ci[1]) if isinstance(ci, (list, tuple)) and len(ci) == 2 else None
                lb95 = _safe_float(rec.get("ratio_lb95_bonferroni"))
                k_num = _safe_int(rec.get("k_num"), 0)
                k_den = _safe_int(rec.get("k_den"), 0)
                if x is None:
                    continue
                if rat is not None and rat > 0.0 and k_num > 0 and k_den > 0:
                    fin_x.append(float(x))
                    fin_y.append(float(rat))
                    fin_elo.append(max(0.0, rat - r_lo) if (r_lo is not None and r_lo > 0.0) else 0.0)
                    fin_ehi.append(max(0.0, r_hi - rat) if (r_hi is not None and r_hi >= rat) else 0.0)
                elif k_den == 0 and k_num > 0 and lb95 is not None and lb95 > 0.0:
                    if k_num >= MIN_BONFERRONI_LB_K_NUM and lb95 >= MIN_BONFERRONI_LB_VAL:
                        lb_x.append(float(x))
                        lb_y.append(float(lb95))
                    else:
                        lb_suppressed_count += 1

            used_l = False
            if fin_x:
                fx = np.asarray(fin_x, dtype=np.float64)
                fy = np.asarray(fin_y, dtype=np.float64)
                felo = np.asarray(fin_elo, dtype=np.float64)
                fehi = np.asarray(fin_ehi, dtype=np.float64)
                eb_r = ax_bot.errorbar(
                    fx,
                    fy,
                    yerr=[felo.tolist(), fehi.tolist()],
                    fmt=f"{mk}{ls}",
                    color=col,
                    mfc=mfc,
                    mec=col,
                    mew=1.15,
                    ms=4.8,
                    lw=1.55,
                    elinewidth=1.0,
                    capsize=2.0,
                    zorder=8,
                    label=lbl,
                )
                tracker.record_line(
                    f"{fig_id}_bot_{rkey}_fin",
                    eb_r,
                    fx,
                    fy,
                    ref_err_lo=felo,
                    ref_err_hi=fehi,
                )
                ratio_vals_seen.extend((fy - felo).tolist())
                ratio_vals_seen.extend((fy + fehi).tolist())
                used_l = True

            if lb_x:
                lx = np.asarray(lb_x, dtype=np.float64)
                ly = np.asarray(lb_y, dtype=np.float64)
                arr_up = ly * 0.45
                eb_lb = ax_bot.errorbar(
                    lx * lb_xs,
                    ly,
                    yerr=arr_up,
                    lolims=True,
                    fmt="_",
                    color=col,
                    ecolor=col,
                    ms=4.8,
                    mew=1.3,
                    elinewidth=1.1,
                    capsize=2.4,
                    zorder=7,
                    label=(None if used_l else lbl),
                )
                tracker.record_line(
                    f"{fig_id}_bot_{rkey}_lb95",
                    eb_lb,
                    lx,
                    ly,
                    ref_err_lo=np.zeros_like(arr_up),
                    ref_err_hi=arr_up,
                    x_scale=lb_xs,
                )
                ratio_vals_seen.extend(ly.tolist())
                ratio_vals_seen.extend((ly + arr_up).tolist())
                any_lb_drawn = True

            total_lb_suppressed += lb_suppressed_count
            fig_table["ratios"][rkey] = {
                "fin_x": fin_x,
                "fin_y": fin_y,
                "lb_x": lb_x,
                "lb_y": lb_y,
                "lb_suppressed_count": lb_suppressed_count,
            }
        fig_table["lb_suppressed_count"] = total_lb_suppressed
        ax_bot.set_ylabel("Paired Mis-ID Ratio")

    _draw_ratio_panel_limits(ax_bot, ratio_vals_seen, log_scale=True)
    ax_bot.grid(True, which="major", alpha=0.25)
    ax_bot.grid(True, which="minor", alpha=0.09)
    hb, lb = ax_bot.get_legend_handles_labels()
    if any_lb_drawn:
        hb.append(Line2D([], [], color=COLOR_GRAY, marker=r"$\uparrow$", linestyle="None", ms=7.0, mew=0.6))
        lb.append("Bonferroni >=95% CL LB (k_den = 0)")
    if hb:
        ax_bot.legend(
            hb,
            lb,
            frameon=True,
            facecolor="white",
            framealpha=0.92,
            edgecolor="#cbd5e1",
            loc="best",
            ncol=2 if len(hb) <= 4 else 3,
            fontsize=6.8,
            columnspacing=0.8,
            handletextpad=0.4,
            handlelength=LEGEND_HANDLELENGTH,
        )

    _format_log_p_axis(ax_bot, xlim, LOG_P_TICKS_DEFAULT)
    ax_bot.set_xlabel(f"Truth Momentum {truth_lbl} [GeV]")

    if tracker.max_rel_diff > RECONCILIATION_TOL:
        raise AssertionError(
            f"Reconciliation tolerance exceeded in {fig_id}: max_rel_diff={tracker.max_rel_diff:.3e}"
        )

    bin_counts_fig[fig_id] = fig_table
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        fig_id,
        f"{ds_title} - Charge Mis-ID ({layout_title})",
        f"Stage 16 {ds_id} ({direction}, {selection})",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Dataset Suite Driver (9 Figures + 9-Page PDF + Index + Bin Counts)
# ---------------------------------------------------------------------------


def render_dataset_suite(
    summary: Mapping[str, Any],
    out_dir: Path,
    *,
    direction: str | None = None,
    selection: str | None = None,
    allow_style_fallback: bool = False,
    shared_res_ylim: tuple[float, float] | None = None,
    shared_misid_ylim: tuple[float, float] | None = None,
    report_pdf_name: str | None = None,
) -> dict[str, Any]:
    """Render all 9 figures + 9-page PDF + `figures_index.json` + `bin_counts.json` for one dataset."""
    use_fms = _apply_style(allow_fallback=allow_style_fallback)
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Guardrail: forbid `master_4st` anywhere in the dataset curves
    if "master_4st" in (summary.get("curves") or {}):
        raise ValueError("Forbidden curve 'master_4st' detected in dataset summary! Stage 16 uses 7 curves only.")

    ds_id = str(summary.get("dataset_id", "dataset"))
    use_dir = str(direction or summary.get("primary_direction", "fwd"))
    use_sel = str(selection or summary.get("primary_selection", "full_station_good95"))

    xlim = _dataset_xlim(summary)
    res_ylim = (
        (float(shared_res_ylim[0]), float(shared_res_ylim[1]))
        if shared_res_ylim is not None
        else _compute_shared_resolution_ylim(summary, use_dir, use_sel, xlim)
    )
    misid_ylim = (
        (float(shared_misid_ylim[0]), float(shared_misid_ylim[1]))
        if shared_misid_ylim is not None
        else _compute_shared_misid_ylim(summary, use_dir, use_sel, xlim)
    )

    report_pdf = out_dir / (report_pdf_name or f"stage16_{ds_id}_report.pdf")
    idx_rows: list[dict[str, Any]] = []
    bin_counts_out: dict[str, Any] = {
        "schema_version": summary.get("schema_version", "stage16_matrix_v1"),
        "dataset_id": ds_id,
        "direction": use_dir,
        "selection": use_sel,
        "shared_resolution_ylim": list(res_ylim),
        "shared_misid_ylim_pct": list(misid_ylim),
        "figures": {},
    }

    with PdfPages(report_pdf) as pdf_report:
        for fig_id, family, layout, layout_title in FIGURE_SPEC_TABLE:
            if family in ("iqr68", "gauss"):
                _render_resolution_figure(
                    summary,
                    fig_id=fig_id,
                    metric=family,
                    layout=layout,
                    layout_title=layout_title,
                    direction=use_dir,
                    selection=use_sel,
                    xlim=xlim,
                    shared_ylim=res_ylim,
                    out_dir=out_dir,
                    pdf_report=pdf_report,
                    idx_rows=idx_rows,
                    bin_counts_fig=bin_counts_out["figures"],
                    use_fms=use_fms,
                )
            elif family == "misid":
                _render_misid_figure(
                    summary,
                    fig_id=fig_id,
                    layout=layout,
                    layout_title=layout_title,
                    direction=use_dir,
                    selection=use_sel,
                    xlim=xlim,
                    shared_ylim=misid_ylim,
                    out_dir=out_dir,
                    pdf_report=pdf_report,
                    idx_rows=idx_rows,
                    bin_counts_fig=bin_counts_out["figures"],
                    use_fms=use_fms,
                )
            else:
                raise ValueError(f"Unknown figure family: {family!r}")

    max_diff = max((float(r["max_rel_diff"]) for r in idx_rows), default=0.0)
    tot_pts = sum(int(r["points_checked"]) for r in idx_rows)
    reconciliation_ok = bool(len(idx_rows) == 9 and max_diff <= RECONCILIATION_TOL)

    figures_index: dict[str, Any] = {
        "schema_version": summary.get("schema_version", "stage16_matrix_v1"),
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "dataset_id": ds_id,
        "direction": use_dir,
        "selection": use_sel,
        "output_dir": out_dir.name,
        "report_pdf": report_pdf.name,
        "faser_mpl_style_active": bool(use_fms),
        "n_figures": len(idx_rows),
        "reconciliation_ok": reconciliation_ok,
        "reconciliation_tol": RECONCILIATION_TOL,
        "max_rel_diff": max_diff,
        "total_points_checked": tot_pts,
        "shared_resolution_ylim": list(res_ylim),
        "shared_misid_ylim_pct": list(misid_ylim),
        "figures": idx_rows,
    }

    _atomic_write_json(out_dir / "figures_index.json", figures_index)
    _atomic_write_json(out_dir / "bin_counts.json", bin_counts_out)
    print(
        f"[stage16_matrix_figures] Rendered {ds_id} ({use_dir}): {len(idx_rows)} figs -> {report_pdf} "
        f"(fms={use_fms}, recon_ok={reconciliation_ok}, max_rel_diff={max_diff:.2e}, pts={tot_pts})",
        flush=True,
    )
    return figures_index


def render_eloss_direction_compare(
    summary: Mapping[str, Any],
    out_dir: Path,
    *,
    directions: Sequence[str] | None = None,
    selection: str | None = None,
    allow_style_fallback: bool = False,
    shared_res_ylim: tuple[float, float] | None = None,
    shared_misid_ylim: tuple[float, float] | None = None,
) -> dict[str, Any]:
    """Render 3-panel `fig10_eloss_direction_compare.{png,pdf}` comparing BWD vs FWD vs MERGE."""
    use_fms = _apply_style(allow_fallback=allow_style_fallback)
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    ds_id = str(summary.get("dataset_id", "mc24_muon_eloss"))
    use_sel = str(selection or summary.get("primary_selection", "prl2412_matched"))
    truth_lbl = str(summary.get("truth_p_label", "p_corr"))
    use_dirs = list(directions) if directions else _detect_available_directions(summary)
    xlim = _dataset_xlim(summary)

    if shared_res_ylim is None or shared_misid_ylim is None:
        g_res, g_mis = _compute_global_shared_ylims(summary, use_dirs, use_sel, xlim)
        res_ylim = shared_res_ylim if shared_res_ylim is not None else g_res
        misid_ylim = shared_misid_ylim if shared_misid_ylim is not None else g_mis
    else:
        res_ylim = shared_res_ylim
        misid_ylim = shared_misid_ylim

    compare_curves: tuple[str, ...] = ("s16_rot_3st", "s16_rot_4st", "master_3st")
    dir_styles: dict[str, dict[str, Any]] = {
        "bwd": {"ls": "--", "marker": "o", "filled": False, "ms": 4.8, "lw": 1.55, "z": 8, "ul_shift": 0.96, "short": "BWD"},
        "fwd": {"ls": ":", "marker": "^", "filled": False, "ms": 4.9, "lw": 1.50, "z": 7, "ul_shift": 1.00, "short": "FWD"},
        "merge": {"ls": "-", "marker": "s", "filled": True, "ms": 5.0, "lw": 1.95, "z": 11, "ul_shift": 1.04, "short": "MERGE"},
    }
    curve_ul_base: dict[str, float] = {
        "s16_rot_3st": 0.97,
        "s16_rot_4st": 1.00,
        "master_3st": 1.03,
    }

    tracker = ReconciliationTracker()
    fig_id = "fig10_eloss_direction_compare"
    fig, (ax_a, ax_a_rat, ax_b, ax_c) = plt.subplots(
        4,
        1,
        figsize=(10.2, 12.0),
        sharex=True,
        gridspec_kw={"height_ratios": [0.30, 0.13, 0.27, 0.30], "hspace": 0.08},
    )

    fig_table: dict[str, Any] = {
        "directions": list(use_dirs),
        "curves": {},
        "iqr68_ratios": {},
        "yield_recovery": {},
    }

    # Cache extracted series per (ckey, dir)
    iqr_cache: dict[tuple[str, str], dict[str, Any]] = {}
    gauss_cache: dict[tuple[str, str], dict[str, Any]] = {}
    misid_cache: dict[tuple[str, str], dict[str, Any]] = {}

    for ckey in compare_curves:
        fig_table["curves"][ckey] = {}
        for d in use_dirs:
            pts = _get_curve_points(summary, ckey, d, use_sel)
            iqr_s = _extract_resolution_series(pts, "iqr68")
            gau_s = _extract_resolution_series(pts, "gauss")
            mis_s = _extract_misid_series(pts)
            iqr_cache[(ckey, d)] = iqr_s
            gauss_cache[(ckey, d)] = gau_s
            misid_cache[(ckey, d)] = mis_s
            fig_table["curves"][ckey][d] = {
                "iqr68": iqr_s["rows"],
                "gauss": gau_s["rows"],
                "misid": mis_s["rows"],
                "total_n_iqr68": iqr_s["total_n"],
                "total_n_misid": mis_s["total_n"],
                "total_k_misid": mis_s["total_k"],
            }

    # ---- Theory reference guides on Panels A, B, C ----
    for topo in ("3st", "4st"):
        th_spec = CURVE_REGISTRY[f"theory_{topo}"]
        tx_r, ty_r = _extract_theory_arrays(summary, topo, "iqr68", xlim)
        if tx_r.size >= 2:
            ln_a = ax_a.plot(
                tx_r,
                ty_r,
                color=th_spec["color"],
                ls=th_spec["ls"],
                lw=1.55,
                alpha=0.72,
                zorder=4,
                label=th_spec["label"],
            )
            tracker.record_line(f"{fig_id}_panelA_theory_{topo}", ln_a, tx_r, ty_r)

            ln_b = ax_b.plot(
                tx_r,
                ty_r,
                color=th_spec["color"],
                ls=th_spec["ls"],
                lw=1.55,
                alpha=0.72,
                zorder=4,
                label=th_spec["label"],
            )
            tracker.record_line(f"{fig_id}_panelB_theory_{topo}", ln_b, tx_r, ty_r)

        tx_m, ty_m = _extract_theory_arrays(summary, topo, "misid", xlim)
        if tx_m.size > 0:
            vis = (ty_m * 100.0) >= misid_ylim[0]
            if int(np.sum(vis)) >= 2:
                ln_c = ax_c.plot(
                    tx_m[vis],
                    ty_m[vis] * 100.0,
                    color=th_spec["color"],
                    ls=th_spec["ls"],
                    lw=1.55,
                    alpha=0.72,
                    zorder=4,
                    label=f"{th_spec['label']} (Gauss)",
                )
                tracker.record_line(f"{fig_id}_panelC_theory_{topo}", ln_c, tx_m[vis], ty_m[vis], y_scale=100.0)

    # ---- Plot Empirical BWD vs FWD vs MERGE on Panels A (IQR68), B (Gauss), C (Mis-ID) ----
    any_ul_c = False
    for ckey in compare_curves:
        cspec = CURVE_REGISTRY[ckey]
        col = cspec["color"]
        for d in use_dirs:
            dspec = dir_styles.get(
                d, {"ls": "-", "marker": "d", "filled": True, "ms": 4.8, "lw": 1.6, "z": 9, "ul_shift": 1.0, "short": d.upper()}
            )
            mfc = col if dspec["filled"] else "white"
            lbl = f"{cspec['short']} {dspec['short']}"

            # Panel A: IQR68
            s_a = iqr_cache[(ckey, d)]
            if s_a["px"].size > 0:
                eb_a = ax_a.errorbar(
                    s_a["px"],
                    s_a["py"],
                    yerr=[s_a["elo"].tolist(), s_a["ehi"].tolist()],
                    fmt=f"{dspec['marker']}{dspec['ls']}",
                    color=col,
                    mfc=mfc,
                    mec=col,
                    mew=1.15,
                    ms=dspec["ms"],
                    lw=dspec["lw"],
                    elinewidth=0.95,
                    capsize=2.0,
                    zorder=dspec["z"],
                    label=f"{lbl} (N={s_a['total_n']:,})",
                )
                tracker.record_line(
                    f"{fig_id}_panelA_{ckey}_{d}",
                    eb_a,
                    s_a["px"],
                    s_a["py"],
                    ref_err_lo=s_a["elo"],
                    ref_err_hi=s_a["ehi"],
                )

            # Panel B: Gaussian fit sigma
            s_b = gauss_cache[(ckey, d)]
            if s_b["px"].size > 0:
                eb_b = ax_b.errorbar(
                    s_b["px"],
                    s_b["py"],
                    yerr=[s_b["elo"].tolist(), s_b["ehi"].tolist()],
                    fmt=f"{dspec['marker']}{dspec['ls']}",
                    color=col,
                    mfc=mfc,
                    mec=col,
                    mew=1.15,
                    ms=dspec["ms"],
                    lw=dspec["lw"],
                    elinewidth=0.95,
                    capsize=2.0,
                    zorder=dspec["z"],
                    label=lbl,
                )
                tracker.record_line(
                    f"{fig_id}_panelB_{ckey}_{d}",
                    eb_b,
                    s_b["px"],
                    s_b["py"],
                    ref_err_lo=s_b["elo"],
                    ref_err_hi=s_b["ehi"],
                )

            # Panel C: Charge Mis-ID [%]
            s_c = misid_cache[(ckey, d)]
            used_c_lbl = False
            if s_c["px"].size > 0:
                eb_c = ax_c.errorbar(
                    s_c["px"],
                    s_c["py"] * 100.0,
                    yerr=[(s_c["elo"] * 100.0).tolist(), (s_c["ehi"] * 100.0).tolist()],
                    fmt=f"{dspec['marker']}{dspec['ls']}",
                    color=col,
                    mfc=mfc,
                    mec=col,
                    mew=1.15,
                    ms=dspec["ms"],
                    lw=dspec["lw"],
                    elinewidth=0.95,
                    capsize=2.0,
                    zorder=dspec["z"],
                    label=lbl,
                )
                tracker.record_line(
                    f"{fig_id}_panelC_{ckey}_{d}_pos",
                    eb_c,
                    s_c["px"],
                    s_c["py"],
                    ref_err_lo=s_c["elo"],
                    ref_err_hi=s_c["ehi"],
                    y_scale=100.0,
                )
                used_c_lbl = True

            if s_c["ux"].size > 0:
                xs = float(curve_ul_base.get(ckey, 1.0)) * float(dspec["ul_shift"])
                arrow_len = s_c["uy"] * 0.36
                eb_ul = ax_c.errorbar(
                    s_c["ux"] * xs,
                    s_c["uy"] * 100.0,
                    yerr=arrow_len * 100.0,
                    uplims=True,
                    fmt="_",
                    color=col,
                    ecolor=col,
                    ms=4.5,
                    mew=1.2,
                    elinewidth=1.0,
                    capsize=2.3,
                    alpha=0.88,
                    zorder=max(2, dspec["z"] - 1),
                    label=(None if used_c_lbl else lbl),
                )
                tracker.record_line(
                    f"{fig_id}_panelC_{ckey}_{d}_ul95",
                    eb_ul,
                    s_c["ux"],
                    s_c["uy"],
                    ref_err_lo=arrow_len,
                    ref_err_hi=np.zeros_like(arrow_len),
                    x_scale=xs,
                    y_scale=100.0,
                )
                any_ul_c = True

    # ---- Panel A Ratio Sub-panel: MERGE / BWD (or FWD / BWD fallback) IQR68 Ratio ----
    num_dir = "merge" if ("merge" in use_dirs and "bwd" in use_dirs) else (
        "fwd" if ("fwd" in use_dirs and "bwd" in use_dirs) else (use_dirs[-1] if len(use_dirs) >= 2 else use_dirs[0])
    )
    den_dir = "bwd" if "bwd" in use_dirs else use_dirs[0]
    rat_label_prefix = f"{num_dir.upper()} / {den_dir.upper()}"

    ax_a_rat.axhline(1.0, color=COLOR_DARK_SLATE, ls="--", lw=1.1, zorder=2, label="Reference (1.0)")
    rat_vals_seen: list[float] = []
    if num_dir != den_dir:
        for ckey in compare_curves:
            sn = iqr_cache.get((ckey, num_dir))
            sd = iqr_cache.get((ckey, den_dir))
            if sn is None or sd is None or sn["px"].size == 0 or sd["px"].size == 0:
                continue
            den_by_k = {
                bk: (float(sd["px"][i]), float(sd["py"][i]), float(sd["elo"][i]), float(sd["ehi"][i]))
                for i, bk in enumerate(sd["bin_keys"])
            }
            rx_l: list[float] = []
            ry_l: list[float] = []
            relo_l: list[float] = []
            rehi_l: list[float] = []
            for i, bk in enumerate(sn["bin_keys"]):
                if bk not in den_by_k:
                    continue
                _, dy, delo, dehi = den_by_k[bk]
                ny = float(sn["py"][i])
                nelo = float(sn["elo"][i])
                nehi = float(sn["ehi"][i])
                if dy <= 0.0 or ny <= 0.0:
                    continue
                r = ny / dy
                r_lo = r * math.hypot(nelo / ny, dehi / dy)
                r_hi = r * math.hypot(nehi / ny, delo / dy)
                rx_l.append(float(sn["px"][i]))
                ry_l.append(r)
                relo_l.append(r_lo)
                rehi_l.append(r_hi)
            if rx_l:
                rx = np.asarray(rx_l, dtype=np.float64)
                ry = np.asarray(ry_l, dtype=np.float64)
                relo = np.asarray(relo_l, dtype=np.float64)
                rehi = np.asarray(rehi_l, dtype=np.float64)
                cspec = CURVE_REGISTRY[ckey]
                eb_r = ax_a_rat.errorbar(
                    rx,
                    ry,
                    yerr=[relo.tolist(), rehi.tolist()],
                    fmt=f"{cspec['marker']}-",
                    color=cspec["color"],
                    mfc=cspec["color"],
                    mec=cspec["color"],
                    mew=1.1,
                    ms=4.5,
                    lw=1.5,
                    elinewidth=0.95,
                    capsize=2.0,
                    zorder=8,
                    label=f"{cspec['short']} ({rat_label_prefix})",
                )
                tracker.record_line(
                    f"{fig_id}_panelArat_{ckey}_{num_dir}_over_{den_dir}",
                    eb_r,
                    rx,
                    ry,
                    ref_err_lo=relo,
                    ref_err_hi=rehi,
                )
                rat_vals_seen.extend((ry - relo).tolist())
                rat_vals_seen.extend((ry + rehi).tolist())
                fig_table["iqr68_ratios"][f"{ckey}_{num_dir}_over_{den_dir}"] = {
                    "x": rx.tolist(),
                    "y": ry.tolist(),
                    "elo": relo.tolist(),
                    "ehi": rehi.tolist(),
                }

    # ---- Formatting, Legends (ALL handlelength=2.8!), Stamp & Recovery Callout ----
    ax_a.set_yscale("log")
    ax_a.set_ylim(*res_ylim)
    ax_a.set_ylabel(r"$\mathrm{IQR}_{68}$ of $r_{q/p}$")
    ax_a.set_title(
        "Official MC24 FLUKA Muons (Eloss-Corrected p_corr): Direction Comparison (BWD vs FWD vs MERGE)\n"
        f"Selection: {use_sel} | Curves: 3ST Rot, 4ST Rot, 3ST Master | Truth: {truth_lbl}",
        pad=8,
    )
    ax_a.grid(True, which="major", alpha=0.25)
    ax_a.grid(True, which="minor", alpha=0.09)
    ha, la = ax_a.get_legend_handles_labels()
    if ha:
        ax_a.legend(
            ha,
            la,
            frameon=True,
            facecolor="white",
            framealpha=0.94,
            edgecolor="#cbd5e1",
            loc="upper left",
            ncol=2 if len(ha) <= 6 else 3,
            fontsize=6.6,
            columnspacing=0.75,
            handletextpad=0.4,
            handlelength=LEGEND_HANDLELENGTH,
        )
    compare_desc = "Official MC24 Muons (Post-W p_corr), BWD vs FWD vs MERGE"
    assert "\n" not in compare_desc
    _stamp(ax_a, use_fms, status="Simulation Internal", desc=compare_desc, loc="lower right", fontsize=7.4)

    _draw_ratio_panel_limits(ax_a_rat, rat_vals_seen, log_scale=False)
    ax_a_rat.set_ylabel(f"IQR68\n{rat_label_prefix}")
    ax_a_rat.grid(True, which="major", alpha=0.25)
    hr, lr = ax_a_rat.get_legend_handles_labels()
    if hr:
        ax_a_rat.legend(
            hr,
            lr,
            frameon=True,
            facecolor="white",
            framealpha=0.92,
            edgecolor="#cbd5e1",
            loc="best",
            ncol=2 if len(hr) <= 4 else 4,
            fontsize=6.5,
            columnspacing=0.75,
            handletextpad=0.35,
            handlelength=LEGEND_HANDLELENGTH,
        )

    ax_b.set_yscale("log")
    ax_b.set_ylim(*res_ylim)
    ax_b.set_ylabel(r"Gauss Fit $\sigma$ of $r_{q/p}$")
    ax_b.grid(True, which="major", alpha=0.25)
    ax_b.grid(True, which="minor", alpha=0.09)
    hb, lb = ax_b.get_legend_handles_labels()
    if hb:
        ax_b.legend(
            hb,
            lb,
            frameon=True,
            facecolor="white",
            framealpha=0.94,
            edgecolor="#cbd5e1",
            loc="upper left",
            ncol=3 if len(hb) > 6 else 2,
            fontsize=6.6,
            columnspacing=0.75,
            handletextpad=0.4,
            handlelength=LEGEND_HANDLELENGTH,
        )

    for g_pct in (1.0, 10.0):
        if misid_ylim[0] <= g_pct <= misid_ylim[1]:
            ax_c.axhline(g_pct, color="#64748b", ls="--", lw=0.8, alpha=0.5, zorder=1)
    ax_c.set_yscale("log")
    ax_c.set_ylim(*misid_ylim)
    ax_c.set_ylabel(Y_LABEL_MISID)
    ax_c.grid(True, which="major", alpha=0.25)
    ax_c.grid(True, which="minor", alpha=0.09)

    ax_c_right = ax_c.twinx()
    ax_c_right.set_yscale("log")
    ax_c_right.set_ylim(ax_c.get_ylim())
    eff_defs = (
        (0.001, "99.999%"),
        (0.01, "99.99%"),
        (0.1, "99.9%"),
        (1.0, "99%"),
        (10.0, "90%"),
        (30.0, "70%"),
    )
    ylo_c, yhi_c = ax_c.get_ylim()
    ax_c_right.set_yticks([p for p, _ in eff_defs if ylo_c <= p <= yhi_c])
    ax_c_right.set_yticklabels([lbl for p, lbl in eff_defs if ylo_c <= p <= yhi_c])
    ax_c_right.yaxis.set_minor_formatter(NullFormatter())
    ax_c_right.tick_params(axis="y", which="minor", length=0)
    ax_c_right.set_ylabel(Y_LABEL_EFF)

    hc, lc = ax_c.get_legend_handles_labels()
    if any_ul_c:
        hc.append(Line2D([], [], color=COLOR_GRAY, marker=r"$\downarrow$", linestyle="None", ms=6.8, mew=0.6))
        lc.append("95% CL UL (k = 0)")
    if hc:
        ax_c.legend(
            hc,
            lc,
            frameon=True,
            facecolor="white",
            framealpha=0.94,
            edgecolor="#cbd5e1",
            loc="upper left",
            ncol=3 if len(hc) > 6 else 2,
            fontsize=6.5,
            columnspacing=0.75,
            handletextpad=0.38,
            handlelength=LEGEND_HANDLELENGTH,
        )

    # N_merge / N_bwd (or N_num / N_den) recovery callout box on Panel C
    rec_lines: list[str] = [f"Yield Recovery (N_{num_dir} / N_{den_dir}):"]
    for ckey in compare_curves:
        n_num = int(iqr_cache.get((ckey, num_dir), {}).get("total_n", 0))
        n_den = int(iqr_cache.get((ckey, den_dir), {}).get("total_n", 0))
        ratio_n = (float(n_num) / float(n_den)) if n_den > 0 else None
        fig_table["yield_recovery"][ckey] = {
            f"n_{num_dir}": n_num,
            f"n_{den_dir}": n_den,
            "ratio": ratio_n,
        }
        r_str = f"{ratio_n:.4f}x" if ratio_n is not None else "n/a"
        rec_lines.append(f"  {CURVE_REGISTRY[ckey]['short']}: {n_num:,} / {n_den:,} = {r_str}")
    ax_c.text(
        0.985,
        0.05,
        "\n".join(rec_lines),
        transform=ax_c.transAxes,
        ha="right",
        va="bottom",
        fontsize=6.9,
        color="#1e293b",
        bbox={"boxstyle": "round,pad=0.35", "facecolor": "#f8fafc", "edgecolor": "#94a3b8", "alpha": 0.94},
        zorder=15,
    )

    _format_log_p_axis(ax_c, xlim, LOG_P_TICKS_DEFAULT)
    ax_c.set_xlabel(f"Truth Momentum {truth_lbl} [GeV]")

    if tracker.max_rel_diff > RECONCILIATION_TOL:
        raise AssertionError(
            f"Reconciliation tolerance exceeded in {fig_id}: max_rel_diff={tracker.max_rel_diff:.3e}"
        )

    idx_rows: list[dict[str, Any]] = []
    _save_fig(
        fig,
        out_dir,
        None,
        fig_id,
        "Official MC24 FLUKA Muons (Eloss-Corrected p_corr) - BWD vs FWD vs MERGE Comparison",
        f"Stage 16 {ds_id} ({','.join(use_dirs)}, {use_sel})",
        idx_rows,
        tracker,
    )

    max_diff = max((float(r["max_rel_diff"]) for r in idx_rows), default=0.0)
    tot_pts = sum(int(r["points_checked"]) for r in idx_rows)
    reconciliation_ok = bool(len(idx_rows) == 1 and max_diff <= RECONCILIATION_TOL)

    figures_index: dict[str, Any] = {
        "schema_version": summary.get("schema_version", "stage16_matrix_v1"),
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "dataset_id": ds_id,
        "directions": list(use_dirs),
        "selection": use_sel,
        "output_dir": out_dir.name,
        "report_pdf": f"{fig_id}.pdf",
        "faser_mpl_style_active": bool(use_fms),
        "n_figures": len(idx_rows),
        "reconciliation_ok": reconciliation_ok,
        "reconciliation_tol": RECONCILIATION_TOL,
        "max_rel_diff": max_diff,
        "total_points_checked": tot_pts,
        "shared_resolution_ylim": list(res_ylim),
        "shared_misid_ylim_pct": list(misid_ylim),
        "figures": idx_rows,
    }
    bin_counts_out: dict[str, Any] = {
        "schema_version": summary.get("schema_version", "stage16_matrix_v1"),
        "dataset_id": ds_id,
        "directions": list(use_dirs),
        "selection": use_sel,
        "shared_resolution_ylim": list(res_ylim),
        "shared_misid_ylim_pct": list(misid_ylim),
        "figures": {fig_id: fig_table},
    }
    _atomic_write_json(out_dir / "figures_index.json", figures_index)
    _atomic_write_json(out_dir / "bin_counts.json", bin_counts_out)
    print(
        f"[stage16_matrix_figures] Rendered comparison {fig_id} -> {out_dir} "
        f"(fms={use_fms}, recon_ok={reconciliation_ok}, max_rel_diff={max_diff:.2e}, pts={tot_pts})",
        flush=True,
    )
    return figures_index


def render_multi_direction_suite(
    summary: Mapping[str, Any],
    parent_out_dir: Path,
    *,
    directions: Sequence[str] | None = None,
    selection: str | None = None,
    allow_style_fallback: bool = False,
) -> dict[str, dict[str, Any]]:
    """Render non-overwriting per-direction suites with ONE global shared ylim (+ fig10 for mc24_muon_eloss)."""
    parent_out_dir = Path(parent_out_dir).resolve()
    parent_out_dir.mkdir(parents=True, exist_ok=True)

    ds_id = str(summary.get("dataset_id", "dataset"))
    use_sel = str(selection or summary.get("primary_selection", "prl2412_matched"))
    avail_dirs = _detect_available_directions(summary)
    use_dirs = [str(d) for d in directions] if directions else avail_dirs
    if not use_dirs:
        raise ValueError(f"No directions resolved for multi-direction render of {ds_id!r}")

    xlim = _dataset_xlim(summary)
    global_res_ylim, global_misid_ylim = _compute_global_shared_ylims(summary, use_dirs, use_sel, xlim)

    out_indices: dict[str, dict[str, Any]] = {}
    for d in use_dirs:
        sub_name = f"{ds_id}_{d}"
        sub_dir = parent_out_dir / sub_name
        out_indices[sub_name] = render_dataset_suite(
            summary,
            sub_dir,
            direction=d,
            selection=use_sel,
            allow_style_fallback=allow_style_fallback,
            shared_res_ylim=global_res_ylim,
            shared_misid_ylim=global_misid_ylim,
            report_pdf_name=f"stage16_{ds_id}_{d}_report.pdf",
        )

    if ds_id == "mc24_muon_eloss" and len(use_dirs) >= 2:
        cmp_name = "mc24_muon_eloss_compare"
        out_indices[cmp_name] = render_eloss_direction_compare(
            summary,
            parent_out_dir / cmp_name,
            directions=use_dirs,
            selection=use_sel,
            allow_style_fallback=allow_style_fallback,
            shared_res_ylim=global_res_ylim,
            shared_misid_ylim=global_misid_ylim,
        )
    return out_indices


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Unified Stage 16 Publication Figure Engine (9 figures per dataset, live reconciliation)."
    )
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument(
        "--summary-json",
        type=Path,
        help="Auto-detecting `stage16_matrix_summary.json` or `stage16_dataset_summary.json` path (wrapup CLI).",
    )
    grp.add_argument("--dataset-json", type=Path, help="Single `stage16_dataset_summary.json` path.")
    grp.add_argument("--matrix-json", type=Path, help="Unified `stage16_matrix_summary.json` path.")
    ap.add_argument("--output-dir", type=Path, required=True, help="Output directory for rendered figures.")
    ap.add_argument("--direction", type=str, default=None, help="Optional direction override (`fwd`, `bwd`, or `merge`).")
    ap.add_argument(
        "--directions",
        type=str,
        default=None,
        help="Optional comma-separated directions to render in separate subdirectories (e.g. `bwd,fwd,merge`).",
    )
    ap.add_argument(
        "--all-directions",
        action="store_true",
        help="Render all available directions in separate subdirectories with global shared y-limits.",
    )
    ap.add_argument("--selection", type=str, default=None, help="Optional selection override.")
    ap.add_argument(
        "--allow-style-fallback",
        action="store_true",
        help="Allow Matplotlib sans-serif fallback when faser_mpl_style is unavailable.",
    )
    return ap.parse_args(argv)


def _resolve_dataset_summary_path(matrix_path: Path, ds_id: str, raw_path_str: str) -> Path:
    """Resolve per-dataset summary JSON path (relative to `matrix_path.parent` first, absolute backward-compatible)."""
    cand = Path(raw_path_str)
    if not cand.is_absolute():
        rel_cand = matrix_path.parent / cand
        if rel_cand.is_file():
            return rel_cand
    if cand.is_file():
        return cand
    relocated = matrix_path.parent / ds_id / "stage16_dataset_summary.json"
    if relocated.is_file():
        return relocated
    raise FileNotFoundError(
        f"Dataset summary JSON for {ds_id!r} not found at {matrix_path.parent / cand}, {cand}, or {relocated}"
    )


def _parse_directions_csv(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    parsed = [tok.strip() for tok in str(raw).split(",") if tok.strip()]
    return parsed if parsed else None


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    explicit_dirs = _parse_directions_csv(getattr(args, "directions", None))
    all_dirs_flag = bool(getattr(args, "all_directions", False))

    src_path: Path
    force_single = False
    if args.summary_json is not None:
        src_path = Path(args.summary_json).resolve()
    elif args.dataset_json is not None:
        src_path = Path(args.dataset_json).resolve()
        force_single = True
    else:
        src_path = Path(args.matrix_json).resolve()

    payload = json.loads(src_path.read_text(encoding="utf-8"))
    if force_single or "dataset_summary_paths" not in payload:
        if all_dirs_flag or explicit_dirs is not None:
            render_multi_direction_suite(
                payload,
                out_dir,
                directions=explicit_dirs,
                selection=args.selection,
                allow_style_fallback=args.allow_style_fallback,
            )
            return 0
        render_dataset_suite(
            payload,
            out_dir,
            direction=args.direction,
            selection=args.selection,
            allow_style_fallback=args.allow_style_fallback,
        )
        return 0

    ds_paths = payload.get("dataset_summary_paths") or {}
    if not ds_paths:
        raise RuntimeError(f"No dataset_summary_paths found in {src_path}")

    all_indices: dict[str, Any] = {}
    for ds_id, path_str in ds_paths.items():
        resolved_p = _resolve_dataset_summary_path(src_path, str(ds_id), str(path_str))
        summary = json.loads(resolved_p.read_text(encoding="utf-8"))
        if str(ds_id) == "mc24_muon_eloss" or all_dirs_flag or explicit_dirs is not None:
            sub_indices = render_multi_direction_suite(
                summary,
                out_dir,
                directions=explicit_dirs,
                selection=args.selection,
                allow_style_fallback=args.allow_style_fallback,
            )
            all_indices.update(sub_indices)
        else:
            ds_out = out_dir / str(ds_id)
            all_indices[str(ds_id)] = render_dataset_suite(
                summary,
                ds_out,
                direction=args.direction,
                selection=args.selection,
                allow_style_fallback=args.allow_style_fallback,
            )

    master_index = {
        "schema_version": payload.get("schema_version", "stage16_matrix_v1"),
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "matrix_json": src_path.name,
        "output_dir": ".",
        "n_datasets": len(all_indices),
        "total_figures": sum(int(v["n_figures"]) for v in all_indices.values()),
        "all_reconciliation_ok": all(bool(v["reconciliation_ok"]) for v in all_indices.values()),
        "max_rel_diff": max((float(v["max_rel_diff"]) for v in all_indices.values()), default=0.0),
        "faser_mpl_style_active": all(bool(v["faser_mpl_style_active"]) for v in all_indices.values()),
        "datasets": all_indices,
    }
    _atomic_write_json(out_dir / "matrix_figures_index.json", master_index)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
