#!/usr/bin/env python3
"""Official GitLab `master` + Stage 15 4-Config MC24 Muon Charge-ID Publication Figures.

Reads `mc24_charge_id_summary.json` produced by `analysis/stage15_mc24_charge_id.py`
and renders a publication-grade 2-figure English suite under `faser-mpl-style`,
reconciling EVERY plotted Matplotlib artist (`Line2D`, `ErrorbarContainer`,
`BarContainer`) via live Matplotlib artist readback (`max_rel_diff <= 1e-12`):

  1. `fig01_mc24_official_vs_4config_charge_id_hero` (3-panel stacked hero, `11.2 x 10.2 in`,
     height ratios `[0.54, 0.28, 0.18]`):
     - Panel A (54%): Log-y Charge Mis-ID Rate P_misID [%] (left) + synchronized
       Charge-ID Efficiency eps_CID = 1 - P_misID [%] (right twin axis: 99.99%, 99.9%,
       99%, 90%, 70%) vs per-bin track-weighted <p_true^gen> [GeV] for all 6 curves
       (`Official Master 3ST`, `Official Master 4ST [IFT-stripped]`, `S15 3ST Unrot`,
       `S15 4ST Unrot`, `S15 3ST Rot`, `S15 4ST Rot`, PRL 2412.03186 Backward) +
       `3ST/4ST CRLB Gauss` curves (when Stage 15 benchmark is embedded).
     - Panel B (28%): Log-y Same-Event Paired Ratios (`Master 3ST / S15 3ST Unrot` vs 1.0,
       `Master 3ST / S15 3ST Rot`, `S15 4ST Unrot / S15 4ST Rot`, `S15 3ST Rot / S15 4ST Rot`)
       with conservative Bonferroni >=95% CL upward arrows where `k_den == 0` and no
       hardcoded bottom ylim clamps.
     - Panel C (18%): Per-bin sample size N_tracks (`100047 mu-` + `100048 mu+` stacked bars)
       with Total N callout and horizontal reference guide.

  2. `fig02_mc24_3st_rootcause_and_diagnostics` (2x2 deep diagnostic suite, `14.0 x 10.2 in`):
     - Panel (a): Polar-angle singularity (theta_st1 -> 0) at 1-3 TeV across all 6 curves.
     - Panel (b): Official selection ablation (`All Reco` -> `Good95` -> `PRL 2412` ->
       `Tight chi2<2 & n18`) & `Backward` vs `Forward` (>= 1 TeV).
     - Panel (c): Official MC24 (1.1 m W, 5 mrad) vs Clean Mono-Gun (S15, <2 mrad) &
       EOS `s0013-r0022` closure badge.
     - Panel (d): `mu+` vs `mu-` stratified CMH symmetry, Tungsten showers (`nClusters0`),
       and secondary-e substitution (`PRL Matched` vs `PRL Event-Leading`) at >= 1 TeV.

Exports in `--output-dir`:
  - `fig01_mc24_official_vs_4config_charge_id_hero.png` (300 dpi) & `.pdf`
  - `fig02_mc24_3st_rootcause_and_diagnostics.png` (300 dpi) & `.pdf`
  - `stage15_mc24_charge_id_report.pdf` (unified 2-page PdfPages report)
  - `figures_index.json` (live artist-readback verification metrics & paths)
  - `bin_counts.json` (compact table of plotted rates, counts, CIs, ULs, ratios & diagnostics)
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FormatStrFormatter, LogFormatterMathtext, NullFormatter
import numpy as np

# Prefer already-configured PYTHONPATH (e.g. local SSD-staged faser-mpl-style on HTCondor)
# before falling back to EOS FASER_STYLE_SRC.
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
    COLOR_CRLB_3ST,
    COLOR_CRLB_4ST,
    COLOR_DARK_SLATE,
    COLOR_GRAY,
    RECONCILIATION_TOL,
    ReconciliationTracker,
    Y_LABEL_MISID,
    _atomic_write_json,
    _format_log_p_axis,
    _format_pval_short,
    _onesided_ul95_zero,
    _safe_float,
    _safe_int,
    _save_fig,
    _stamp,
    _twosided_cp95_hi_zero,
)


# ---------------------------------------------------------------------------
# Constants, 6-Curve Colorblind-Safe Palette, and Axis Specs
# ---------------------------------------------------------------------------

REPORT_PDF_NAME = "stage15_mc24_charge_id_report.pdf"
FIG01_ID = "fig01_mc24_official_vs_4config_charge_id_hero"
FIG02_ID = "fig02_mc24_3st_rootcause_and_diagnostics"

PRIMARY_DIR = "bwd"
PRIMARY_SEL = "prl2412_matched"

LOG_P_TICKS_MC24: tuple[float, ...] = (10.0, 25.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 4000.0)
LOG_P_TICKS_HIGH: tuple[float, ...] = (100.0, 200.0, 500.0, 1000.0, 2000.0, 4000.0)

# Distinct 6-curve palette: Official Master in crisp black/charcoal dashed/open-marker so it
# overlays/contrasts cleanly against S15 Unrot (dotted open) and S15 Rot (solid filled).
MC24_CURVE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "master_3st",
        "label": "Official Master 3ST",
        "short": "Master 3ST",
        "color": "#111827",
        "marker": "s",
        "ls": "--",
        "mfc": "white",
        "ms": 5.8,
        "lw": 1.95,
        "zorder": 9,
        "ul_x_scale": 0.94,
    },
    {
        "key": "master_4st",
        "label": "Official Master 4ST (IFT-stripped)",
        "short": "Master 4ST",
        "color": "#4B5563",
        "marker": "D",
        "ls": "-.",
        "mfc": "white",
        "ms": 5.2,
        "lw": 1.65,
        "zorder": 8,
        "ul_x_scale": 0.965,
    },
    {
        "key": "s15_unrot_3st",
        "label": "S15 3ST Unrotated",
        "short": "S15 3ST Unrot",
        "color": "#56B4E9",
        "marker": "v",
        "ls": ":",
        "mfc": "white",
        "ms": 5.4,
        "lw": 1.60,
        "zorder": 6,
        "ul_x_scale": 0.99,
    },
    {
        "key": "s15_unrot_4st",
        "label": "S15 4ST Unrotated",
        "short": "S15 4ST Unrot",
        "color": "#E69F00",
        "marker": "^",
        "ls": ":",
        "mfc": "white",
        "ms": 5.4,
        "lw": 1.60,
        "zorder": 6,
        "ul_x_scale": 1.015,
    },
    {
        "key": "s15_rot_3st",
        "label": "S15 3ST Rotated",
        "short": "S15 3ST Rot",
        "color": "#0072B2",
        "marker": "o",
        "ls": "-",
        "mfc": "#0072B2",
        "ms": 5.6,
        "lw": 1.90,
        "zorder": 10,
        "ul_x_scale": 1.04,
    },
    {
        "key": "s15_rot_4st",
        "label": "S15 4ST Rotated",
        "short": "S15 4ST Rot",
        "color": "#C41E3A",
        "marker": "s",
        "ls": "-",
        "mfc": "#C41E3A",
        "ms": 5.6,
        "lw": 1.95,
        "zorder": 11,
        "ul_x_scale": 1.065,
    },
)
MC24_SPEC_BY_KEY: dict[str, dict[str, Any]] = {s["key"]: s for s in MC24_CURVE_SPECS}


# ---------------------------------------------------------------------------
# Style Loader & Series Extraction Helpers (Unclamped Exact Clopper-Pearson!)
# ---------------------------------------------------------------------------


def _apply_style(allow_fallback: bool = False) -> bool:
    """Activate official `faser-mpl-style` (`faser`) or fail fast unless fallback requested."""
    if HAS_FASER_STYLE and fms is not None:
        fms.use_faser_style("faser")
        plt.rcParams.update(
            {
                "font.size": 9.8,
                "axes.titlesize": 10.4,
                "axes.labelsize": 9.6,
                "xtick.labelsize": 8.6,
                "ytick.labelsize": 8.6,
                "legend.fontsize": 7.5,
                "savefig.dpi": 300,
            }
        )
        return True
    if not allow_fallback:
        raise RuntimeError(
            "faser_mpl_style is required for MC24 Charge-ID publication figures! "
            "Source LCG_107 with /eos/home-x/xcheng/FASER/faser-mpl-style/src on PYTHONPATH, "
            "or pass --allow-style-fallback explicitly for unit tests."
        )
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.size": 9.8,
            "axes.titlesize": 10.4,
            "axes.labelsize": 9.6,
            "xtick.labelsize": 8.6,
            "ytick.labelsize": 8.6,
            "legend.fontsize": 7.5,
            "axes.grid": False,
            "savefig.dpi": 300,
        }
    )
    return False


def _extract_binned_series(
    rows_raw: Sequence[Mapping[str, Any]],
    *,
    x_key: str = "p_mean_GeV",
    x_fallback_lo: str = "p_lo_GeV",
    x_fallback_hi: str = "p_hi_GeV",
    x_min: float | None = None,
    x_max: float | None = None,
) -> dict[str, Any]:
    """Extract exact unclamped Clopper-Pearson k>0 points and k==0 UL95 points from binned rows."""
    pos_pts: list[tuple[float, float, float, float, float, float]] = []
    ul_pts: list[tuple[float, float]] = []
    rows_out: list[dict[str, Any]] = []
    total_n = 0
    total_k = 0

    for rec in rows_raw:
        if not isinstance(rec, Mapping):
            continue
        denom = _safe_int(rec.get("denom", rec.get("N")), 0)
        k_val = _safe_int(rec.get("k_misid", rec.get("k")), 0)
        if denom <= 0:
            continue
        x_val = _safe_float(rec.get(x_key))
        x_lo = _safe_float(rec.get(x_fallback_lo))
        x_hi = _safe_float(rec.get(x_fallback_hi))
        if x_val is None and x_lo is not None and x_hi is not None:
            x_val = math.sqrt(x_lo * x_hi) if (x_lo > 0.0 and x_hi > 0.0) else 0.5 * (x_lo + x_hi)
        if x_val is None:
            continue
        if x_min is not None and x_val < x_min - 1.0e-9:
            continue
        if x_max is not None and x_val > x_max + 1.0e-9:
            continue

        rate = _safe_float(rec.get("rate"))
        if rate is None:
            continue
        ci_pair = rec.get("ci95_cp")
        ci_lo = _safe_float(ci_pair[0]) if isinstance(ci_pair, (list, tuple)) and len(ci_pair) == 2 else None
        ci_hi = _safe_float(ci_pair[1]) if isinstance(ci_pair, (list, tuple)) and len(ci_pair) == 2 else None
        ul95 = _safe_float(rec.get("ul95_onesided"))
        if ul95 is None and k_val == 0:
            ul95 = _onesided_ul95_zero(denom)

        total_n += denom
        total_k += k_val
        rows_out.append(
            {
                "x": float(x_val),
                "x_lo": x_lo,
                "x_hi": x_hi,
                "denom": denom,
                "k_misid": k_val,
                "rate": rate,
                "ci95_cp": [ci_lo, ci_hi],
                "ul95_onesided": ul95,
                "is_upper_limit": k_val == 0,
            }
        )

        if k_val > 0 and rate > 0.0 and ci_lo is not None and ci_hi is not None:
            # NEVER clamp Clopper-Pearson ci_lo: exact CP ci_lo > 0 whenever k > 0!
            err_lo = float(rate - ci_lo)
            err_hi = float(ci_hi - rate)
            pos_pts.append(
                (
                    float(x_val),
                    float(rate),
                    err_lo,
                    err_hi,
                    float(x_lo) if x_lo is not None else float(x_val),
                    float(x_hi) if x_hi is not None else float(x_val),
                )
            )
        elif k_val == 0 and ul95 is not None and ul95 > 0.0:
            ul_pts.append((float(x_val), float(ul95)))

    if pos_pts:
        ap = np.asarray(pos_pts, dtype=np.float64)
        px, py, elo, ehi, bx_lo, bx_hi = ap[:, 0], ap[:, 1], ap[:, 2], ap[:, 3], ap[:, 4], ap[:, 5]
    else:
        empty = np.array([], dtype=np.float64)
        px = py = elo = ehi = bx_lo = bx_hi = empty

    if ul_pts:
        au = np.asarray(ul_pts, dtype=np.float64)
        ux, uy = au[:, 0], au[:, 1]
    else:
        empty = np.array([], dtype=np.float64)
        ux = uy = empty

    return {
        "px": px,
        "py": py,
        "elo": elo,
        "ehi": ehi,
        "bx_lo": bx_lo,
        "bx_hi": bx_hi,
        "ux": ux,
        "uy": uy,
        "total_denom": total_n,
        "total_k": total_k,
        "rows": rows_out,
    }


def _plot_curve_unclamped(
    ax: plt.Axes,
    tracker: ReconciliationTracker,
    curve_id: str,
    series: Mapping[str, Any],
    *,
    color: str,
    marker: str,
    ls: str,
    mfc: str,
    ms: float,
    lw: float,
    zorder: int,
    label: str,
    x_scale_pos: float = 1.0,
    x_scale_ul: float = 1.0,
    x_offset_ul: float = 0.0,
    ul_arrow_frac: float = 0.36,
    show_bin_spans: bool = False,
    show_ul: bool = True,
    alpha: float = 1.0,
    capsize: float = 2.4,
) -> tuple[float, float]:
    """Plot exact unclamped Clopper-Pearson k>0 errorbars + k==0 downward 95% CL UL arrows."""
    y_lo_seen = float("inf")
    y_hi_seen = 0.0

    px: np.ndarray = series["px"]
    py: np.ndarray = series["py"]
    elo: np.ndarray = series["elo"]
    ehi: np.ndarray = series["ehi"]
    ux: np.ndarray = series["ux"]
    uy: np.ndarray = series["uy"]

    used_label = False
    if px.size > 0:
        if show_bin_spans and "bx_lo" in series and "bx_hi" in series:
            ax.hlines(
                py * 100.0,
                series["bx_lo"],
                series["bx_hi"],
                colors=color,
                lw=0.85,
                alpha=0.22,
                zorder=max(1, zorder - 3),
            )
        eb = ax.errorbar(
            px * float(x_scale_pos),
            py * 100.0,
            yerr=[(elo * 100.0).tolist(), (ehi * 100.0).tolist()],
            fmt=f"{marker}{ls}",
            color=color,
            mfc=mfc,
            mec=color,
            mew=1.25,
            ms=ms,
            lw=lw,
            elinewidth=1.15,
            capsize=capsize,
            alpha=alpha,
            zorder=zorder,
            label=label,
        )
        tracker.record_line(
            f"{curve_id}_pos",
            eb,
            px,
            py,
            ref_err_lo=elo,
            ref_err_hi=ehi,
            x_scale=x_scale_pos,
            y_scale=100.0,
        )
        used_label = True
        y_lo_seen = min(y_lo_seen, float(np.min((py - elo) * 100.0)))
        y_hi_seen = max(y_hi_seen, float(np.max((py + ehi) * 100.0)))

    if show_ul and ux.size > 0:
        arrow_len = uy * float(ul_arrow_frac)
        x_draw = ux * float(x_scale_ul) + float(x_offset_ul)
        eb_ul = ax.errorbar(
            x_draw,
            uy * 100.0,
            yerr=arrow_len * 100.0,
            uplims=True,
            fmt="_",
            color=color,
            ecolor=color,
            ms=5.0,
            mew=1.35,
            elinewidth=1.15,
            capsize=2.8,
            alpha=min(0.92, alpha),
            zorder=max(2, zorder - 1),
            label=(None if used_label else label),
        )
        # Reconcile exact x (undo offset/scale if offset==0, else compare drawn x_draw directly)
        if x_offset_ul == 0.0:
            tracker.record_line(
                f"{curve_id}_ul95",
                eb_ul,
                ux,
                uy,
                ref_err_lo=arrow_len,
                ref_err_hi=np.zeros_like(arrow_len),
                x_scale=x_scale_ul,
                y_scale=100.0,
            )
        else:
            tracker.record_line(
                f"{curve_id}_ul95",
                eb_ul,
                x_draw,
                uy,
                ref_err_lo=arrow_len,
                ref_err_hi=np.zeros_like(arrow_len),
                x_scale=1.0,
                y_scale=100.0,
            )
        y_lo_seen = min(y_lo_seen, float(np.min((uy - arrow_len) * 100.0)))
        y_hi_seen = max(y_hi_seen, float(np.max(uy * 100.0)))

    return y_lo_seen, y_hi_seen


def _extract_paired_ratio_series(
    rows_raw: Sequence[Mapping[str, Any]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[dict[str, Any]]]:
    """Extract finite paired ratios (with paired 95% CI) and Bonferroni >=95% CL LBs (k_den == 0)."""
    fin_pts: list[tuple[float, float, float, float]] = []
    lb_pts: list[tuple[float, float]] = []
    rows_out: list[dict[str, Any]] = []

    for rec in rows_raw:
        if not isinstance(rec, Mapping):
            continue
        n_both = _safe_int(rec.get("n_both_pass", rec.get("n_paired")), 0)
        if n_both <= 0:
            continue
        x_val = _safe_float(rec.get("p_mean_GeV"))
        if x_val is None:
            lo = _safe_float(rec.get("p_lo_GeV"))
            hi = _safe_float(rec.get("p_hi_GeV"))
            if lo is not None and hi is not None and lo > 0.0 and hi > 0.0:
                x_val = math.sqrt(lo * hi)
        if x_val is None:
            continue

        k_num = _safe_int(rec.get("k_num"), 0)
        k_den = _safe_int(rec.get("k_den"), 0)
        rat = _safe_float(rec.get("ratio"))
        ci_r = rec.get("ratio_ci95_paired")
        r_lo = _safe_float(ci_r[0]) if isinstance(ci_r, (list, tuple)) and len(ci_r) == 2 else None
        r_hi = _safe_float(ci_r[1]) if isinstance(ci_r, (list, tuple)) and len(ci_r) == 2 else None
        lb95 = _safe_float(rec.get("ratio_lb95_bonferroni"))

        if rat is not None and rat > 0.0 and k_num > 0 and k_den > 0:
            elo = max(0.0, rat - r_lo) if (r_lo is not None and r_lo > 0.0) else 0.0
            ehi = max(0.0, r_hi - rat) if (r_hi is not None and r_hi >= rat) else 0.0
            fin_pts.append((float(x_val), float(rat), float(elo), float(ehi)))
        elif k_den == 0 and k_num > 0:
            if lb95 is None:
                ci_n = rec.get("ci95_cp_num")
                ci_d = rec.get("ci95_cp_den")
                lo_n = _safe_float(ci_n[0]) if isinstance(ci_n, (list, tuple)) and len(ci_n) == 2 else None
                hi_d = _safe_float(ci_d[1]) if isinstance(ci_d, (list, tuple)) and len(ci_d) == 2 else None
                if hi_d is None or hi_d <= 0.0:
                    hi_d = _twosided_cp95_hi_zero(n_both)
                if lo_n is not None and lo_n > 0.0 and hi_d is not None and hi_d > 0.0:
                    lb95 = float(lo_n / hi_d)
            if lb95 is not None and lb95 > 0.0:
                lb_pts.append((float(x_val), float(lb95)))

        rows_out.append(
            {
                "p_mean_GeV": float(x_val),
                "n_both_pass": n_both,
                "k_num": k_num,
                "k_den": k_den,
                "ratio": rat,
                "ratio_ci95_paired": [r_lo, r_hi],
                "ratio_lb95_bonferroni": lb95,
                "mcnemar_exact_p": _safe_float(rec.get("mcnemar_exact_p")),
            }
        )

    if fin_pts:
        af = np.asarray(fin_pts, dtype=np.float64)
        fx, fy, felo, fehi = af[:, 0], af[:, 1], af[:, 2], af[:, 3]
    else:
        empty = np.array([], dtype=np.float64)
        fx = fy = felo = fehi = empty

    if lb_pts:
        al = np.asarray(lb_pts, dtype=np.float64)
        lx, ly = al[:, 0], al[:, 1]
    else:
        empty = np.array([], dtype=np.float64)
        lx = ly = empty

    return fx, fy, felo, fehi, lx, ly, rows_out


# ---------------------------------------------------------------------------
# Figure 1: 3-Panel Stacked Hero (Official Master vs 4-Config S15 on MC24)
# ---------------------------------------------------------------------------


def plot_fig01_hero(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    bin_counts_out: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, (ax_a, ax_b, ax_c) = plt.subplots(
        3,
        1,
        figsize=(11.2, 10.2),
        sharex=True,
        gridspec_kw={"height_ratios": [0.54, 0.28, 0.18], "hspace": 0.075},
    )

    dir_curves = summary.get("curves", {}).get(PRIMARY_DIR, {})

    # ---- Panel A (54%): 6 Empirical Curves + 2 CRLB Curves + Right Efficiency Axis ----
    for guide_pct, g_lbl in ((1.0, "1%"), (10.0, "10%")):
        ax_a.axhline(guide_pct, color="#64748b", ls="--", lw=0.9, alpha=0.60, zorder=1)
        ax_a.text(
            10.6,
            guide_pct * 1.12,
            g_lbl,
            ha="left",
            va="bottom",
            fontsize=7.5,
            color="#475569",
            weight="bold",
        )

    hero_rates_table: dict[str, Any] = {}
    series_by_curve: dict[str, dict[str, Any]] = {}
    y_min_a = float("inf")
    y_max_a = 0.0

    for spec in MC24_CURVE_SPECS:
        ckey = spec["key"]
        rows = (
            dir_curves.get(ckey, {})
            .get("selections", {})
            .get(PRIMARY_SEL, {})
            .get("by_p_gen", [])
        )
        ser = _extract_binned_series(rows)
        series_by_curve[ckey] = ser
        hero_rates_table[ckey] = ser["rows"]

    # First pass for empirical bounds
    for ser in series_by_curve.values():
        if ser["py"].size > 0:
            y_min_a = min(y_min_a, float(np.min((ser["py"] - ser["elo"]) * 100.0)))
            y_max_a = max(y_max_a, float(np.max((ser["py"] + ser["ehi"]) * 100.0)))
        if ser["uy"].size > 0:
            y_min_a = min(y_min_a, float(np.min(ser["uy"] * 100.0 * 0.64)))
            y_max_a = max(y_max_a, float(np.max(ser["uy"] * 100.0)))

    if not math.isfinite(y_min_a) or y_min_a <= 0.0:
        y_min_a = 1.0e-2
    else:
        y_min_a = min(1.0e-2, y_min_a * 0.70)
    y_max_a = max(60.0, y_max_a * 1.45)

    # Optional Stage 15 CRLB Gaussian reference curves
    s15_bench = summary.get("stage15_gun_benchmark", {})
    crlb_40 = s15_bench.get("crlb_grid_40pt", {}) if s15_bench.get("present") else {}
    p_grid_raw = crlb_40.get("p_grid_GeV") or []
    below_floor_crlb: list[tuple[Any, str]] = []
    for t_key, cid, t_lbl, t_col, t_ls in (
        ("3st", "fig01a_crlb_3st_gauss", "3ST CRLB Gauss (L2b)", COLOR_CRLB_3ST, "--"),
        ("4st_pb", "fig01a_crlb_4st_gauss", "4ST CRLB Gauss (L2b)", COLOR_CRLB_4ST, "-"),
    ):
        y_raw = (crlb_40.get(t_key) or {}).get("p_l2b_gauss") or []
        if len(p_grid_raw) > 1 and len(p_grid_raw) == len(y_raw):
            px_t = np.asarray([float(v) if v is not None else np.nan for v in p_grid_raw], dtype=np.float64)
            py_t = np.asarray([float(v) if v is not None else np.nan for v in y_raw], dtype=np.float64)
            vis = np.isfinite(px_t) & np.isfinite(py_t) & (px_t <= 4800.0) & (py_t * 100.0 >= y_min_a)
            n_vis = int(np.sum(vis))
            if n_vis >= 2:
                ln = ax_a.plot(px_t[vis], py_t[vis] * 100.0, color=t_col, ls=t_ls, lw=1.8, alpha=0.85, zorder=4, label=t_lbl)
                tracker.record_line(cid, ln, px_t[vis], py_t[vis], y_scale=100.0)
                y_max_a = max(y_max_a, float(np.max(py_t[vis] * 100.0)) * 1.35)
            elif n_vis == 1:
                ln = ax_a.plot(px_t[vis], py_t[vis] * 100.0, color=t_col, ls=t_ls, marker="D", ms=4.2, lw=1.8, zorder=4, label=t_lbl)
                tracker.record_line(cid, ln, px_t[vis], py_t[vis], y_scale=100.0)
            elif np.any(np.isfinite(py_t)):
                below_floor_crlb.append((Line2D([], [], color=t_col, ls=t_ls, lw=1.8), f"{t_lbl} (< {y_min_a:.1e}%)"))

    # Plot all 6 empirical curves
    for spec in MC24_CURVE_SPECS:
        ckey = spec["key"]
        ser = series_by_curve[ckey]
        lo_s, hi_s = _plot_curve_unclamped(
            ax_a,
            tracker,
            f"fig01a_{ckey}",
            ser,
            color=spec["color"],
            marker=spec["marker"],
            ls=spec["ls"],
            mfc=spec["mfc"],
            ms=spec["ms"],
            lw=spec["lw"],
            zorder=spec["zorder"],
            label=f"{spec['label']} (N={ser['total_denom']:,})",
            x_scale_pos=1.0,
            x_scale_ul=spec["ul_x_scale"],
            show_bin_spans=(ckey == "master_3st"),
        )
        if math.isfinite(lo_s) and lo_s > 0.0:
            y_min_a = min(y_min_a, lo_s * 0.72)
        if hi_s > 0.0:
            y_max_a = max(y_max_a, hi_s * 1.35)

    ax_a.set_yscale("log")
    ax_a.set_ylim(y_min_a, y_max_a)
    ax_a.set_ylabel(Y_LABEL_MISID)
    n_ev_tot = _safe_int(summary.get("metadata", {}).get("n_events_total"), 0)
    ax_a.set_title(
        f"Official FASER MC24 (100047/100048, {n_ev_tot:,} Events): Official Master vs Stage 15 4-Config Charge-ID\n"
        r"arXiv:2412.03186 (PRL 134, 211801) Backward Selection + Primary Match, Exact Unclamped Clopper–Pearson 95% CIs",
        pad=9,
    )
    ax_a.grid(True, which="major", alpha=0.26)
    ax_a.grid(True, which="minor", alpha=0.10)

    # Synchronized right twin axis: Charge-ID Efficiency eps_CID = 1 - P_misID [%]
    ax_a_right = ax_a.twinx()
    ax_a_right.set_yscale("log")
    ax_a_right.set_ylim(ax_a.get_ylim())
    eff_tick_defs = (
        (0.01, "99.99%"),
        (0.1, "99.9%"),
        (1.0, "99%"),
        (10.0, "90%"),
        (30.0, "70%"),
    )
    y_lo_cur, y_hi_cur = ax_a.get_ylim()
    vis_eff_pos = [p for p, _ in eff_tick_defs if y_lo_cur <= p <= y_hi_cur]
    vis_eff_lbl = [lbl for p, lbl in eff_tick_defs if y_lo_cur <= p <= y_hi_cur]
    ax_a_right.set_yticks(vis_eff_pos)
    ax_a_right.set_yticklabels(vis_eff_lbl)
    ax_a_right.yaxis.set_minor_formatter(NullFormatter())
    ax_a_right.tick_params(axis="y", which="minor", length=0)
    ax_a_right.set_ylabel(r"Charge-ID Efficiency $\varepsilon_{\mathrm{CID}} = 1 - P_{\mathrm{misID}}$ [%]")

    handles_a, labels_a = ax_a.get_legend_handles_labels()
    for ph, pl in below_floor_crlb:
        handles_a.append(ph)
        labels_a.append(pl)
    if handles_a:
        ul_proxy = Line2D([], [], color=COLOR_GRAY, marker=r"$\downarrow$", linestyle="None", markersize=7.5, mew=0.6)
        handles_a.append(ul_proxy)
        labels_a.append("95% CL UL (k = 0)")
        ax_a.legend(
            handles_a,
            labels_a,
            frameon=True,
            facecolor="white",
            framealpha=0.94,
            edgecolor="#cbd5e1",
            loc="upper left",
            ncol=2,
            fontsize=7.0,
            columnspacing=0.9,
            handletextpad=0.45,
        )

    _stamp(
        ax_a,
        use_fms,
        status="Simulation Internal",
        desc="MC24 FLUKA (5 mrad, 1.1 m W), Frame F, Bwd CKF",
        loc="lower left",
        fontsize=7.6,
    )

    # ---- Panel B (28%): Same-Event Paired Ratios + Bonferroni >=95% CL LBs ----
    ax_b.axhline(1.0, color=COLOR_DARK_SLATE, ls="--", lw=1.2, zorder=2, label="Equivalence (ratio = 1.0)")

    paired_bwd = summary.get("paired_ratios", {}).get(PRIMARY_DIR, {}).get(PRIMARY_SEL, {})
    ratio_panel_specs = (
        (
            "master_3st_over_s15_unrot_3st",
            "Master 3ST / S15 3ST Unrot (Equiv. Check)",
            "#111827",
            "s",
            "--",
            "white",
            0.96,
        ),
        (
            "master_3st_over_s15_rot_3st",
            "Master 3ST / S15 3ST Rot (True 3ST Suppression)",
            "#0072B2",
            "o",
            "-",
            "#0072B2",
            0.985,
        ),
        (
            "s15_unrot_4st_over_s15_rot_4st",
            "S15 4ST Unrot / S15 4ST Rot (4ST Suppression)",
            "#C41E3A",
            "s",
            "-",
            "#C41E3A",
            1.015,
        ),
        (
            "s15_rot_3st_over_s15_rot_4st",
            "S15 3ST Rot / S15 4ST Rot (IFT Station Gain)",
            "#009E73",
            "D",
            "-.",
            "#009E73",
            1.04,
        ),
    )

    y_min_b = float("inf")
    y_max_b = 0.0
    any_lb = False
    ratios_table: dict[str, Any] = {}

    for rkey, lbl, col, mk, ls, mfc, lb_xscale in ratio_panel_specs:
        r_rows = paired_bwd.get(rkey, {}).get("by_p_gen", [])
        fx, fy, felo, fehi, lx, ly, rows_out = _extract_paired_ratio_series(r_rows)
        ratios_table[rkey] = rows_out
        used_lbl = False
        if fx.size > 0:
            eb_r = ax_b.errorbar(
                fx,
                fy,
                yerr=[felo.tolist(), fehi.tolist()],
                fmt=f"{mk}{ls}",
                color=col,
                mfc=mfc,
                mec=col,
                mew=1.2,
                ms=5.2,
                lw=1.7,
                elinewidth=1.05,
                capsize=2.2,
                zorder=6,
                label=lbl,
            )
            tracker.record_line(
                f"fig01b_{rkey}",
                eb_r,
                fx,
                fy,
                ref_err_lo=felo,
                ref_err_hi=fehi,
            )
            used_lbl = True
            lo_vals = fy - felo
            pos_lo = lo_vals[lo_vals > 0.0]
            if pos_lo.size > 0:
                y_min_b = min(y_min_b, float(np.min(pos_lo)))
            else:
                y_min_b = min(y_min_b, float(np.min(fy)))
            y_max_b = max(y_max_b, float(np.max(fy + fehi)))

        if lx.size > 0:
            any_lb = True
            arrow_up = ly * 0.55
            eb_lb = ax_b.errorbar(
                lx * lb_xscale,
                ly,
                yerr=arrow_up,
                lolims=True,
                fmt="_",
                color=col,
                ecolor=col,
                ms=5.2,
                mew=1.4,
                elinewidth=1.25,
                capsize=2.8,
                zorder=5,
                label=(None if used_lbl else lbl),
            )
            tracker.record_line(
                f"fig01b_{rkey}_lb95",
                eb_lb,
                lx,
                ly,
                ref_err_lo=np.zeros_like(arrow_up),
                ref_err_hi=arrow_up,
                x_scale=lb_xscale,
            )
            y_min_b = min(y_min_b, float(np.min(ly)))
            y_max_b = max(y_max_b, float(np.max(ly + arrow_up)))

    # Dynamic log-y limits with NO hardcoded bottom clamp, reserving top ~28% of log span
    # so all errorbar caps sit cleanly below the upper-left ncol=2 legend.
    if not math.isfinite(y_min_b) or y_min_b <= 0.0:
        y_min_b = 0.35
    else:
        y_min_b = min(0.75, y_min_b * 0.65)
    log_lo_b = math.log10(y_min_b)
    log_hi_data_b = math.log10(max(y_max_b, y_min_b * 10.0))
    log_span_b = max(1.0, log_hi_data_b - log_lo_b)
    y_max_b = max(4.0, y_max_b * 6.0, 10.0 ** (log_lo_b + log_span_b / 0.72))
    ax_b.set_yscale("log")
    ax_b.set_ylim(y_min_b, y_max_b)
    ax_b.yaxis.set_major_formatter(LogFormatterMathtext())
    ax_b.set_ylabel("Same-Event Paired Ratio\n" r"($P_{\mathrm{num}} / P_{\mathrm{den}}$)")
    ax_b.grid(True, which="major", alpha=0.26)
    ax_b.grid(True, which="minor", alpha=0.10)

    handles_b, labels_b = ax_b.get_legend_handles_labels()
    if handles_b:
        if any_lb:
            lb_proxy = Line2D([], [], color=COLOR_GRAY, marker=r"$\uparrow$", linestyle="None", markersize=7.5, mew=0.6)
            handles_b.append(lb_proxy)
            labels_b.append(r"$\geq 95\%$ CL LB ($k_{\mathrm{den}} = 0$)")
        ax_b.legend(
            handles_b,
            labels_b,
            frameon=True,
            facecolor="white",
            framealpha=0.94,
            edgecolor="#cbd5e1",
            loc="upper left",
            ncol=2,
            fontsize=6.9,
            columnspacing=0.9,
            handletextpad=0.45,
        )

    # ---- Panel C (18%): Per-Bin Sample Size N_tracks (100047 mu- + 100048 mu+ stacked) ----
    ref_rows = (
        dir_curves.get("master_3st", {})
        .get("selections", {})
        .get(PRIMARY_SEL, {})
        .get("by_p_gen", [])
    )
    b_lefts: list[float] = []
    b_widths: list[float] = []
    n_mum_list: list[float] = []
    n_mup_list: list[float] = []
    for rec in ref_rows:
        lo = _safe_float(rec.get("p_lo_GeV"))
        hi = _safe_float(rec.get("p_hi_GeV"))
        if lo is None or hi is None or hi <= lo:
            continue
        nm = float(_safe_int((rec.get("mum") or {}).get("denom"), 0))
        np_ = float(_safe_int((rec.get("mup") or {}).get("denom"), 0))
        b_lefts.append(lo)
        b_widths.append(hi - lo)
        n_mum_list.append(nm)
        n_mup_list.append(np_)

    if b_lefts:
        bl = np.asarray(b_lefts, dtype=np.float64)
        bw = np.asarray(b_widths, dtype=np.float64)
        nm_arr = np.asarray(n_mum_list, dtype=np.float64)
        np_arr = np.asarray(n_mup_list, dtype=np.float64)
        tot_arr = nm_arr + np_arr

        bars_neg = ax_c.bar(
            bl,
            nm_arr,
            width=bw,
            align="edge",
            color="#3B82F6",
            edgecolor="white",
            lw=0.6,
            alpha=0.88,
            label=f"100047 $\\mu^-$ (N={int(np.sum(nm_arr)):,})",
            zorder=3,
        )
        bars_pos = ax_c.bar(
            bl,
            np_arr,
            width=bw,
            bottom=nm_arr,
            align="edge",
            color="#F97316",
            edgecolor="white",
            lw=0.6,
            alpha=0.88,
            label=f"100048 $\\mu^+$ (N={int(np.sum(np_arr)):,})",
            zorder=3,
        )
        tracker.record_bars("fig01c_n_tracks_mum", bars_neg, nm_arr)
        tracker.record_bars("fig01c_n_tracks_mup", bars_pos, np_arr, ref_bottom=nm_arr)

        max_tot = float(np.max(tot_arr)) if tot_arr.size > 0 else 1.0
        pos_tot = tot_arr[tot_arr > 0.0]
        if pos_tot.size > 0 and max_tot / max(1.0, float(np.min(pos_tot))) > 25.0:
            ax_c.set_yscale("log")
            ax_c.set_ylim(max(0.8, float(np.min(pos_tot)) * 0.5), max_tot * 2.5)
        else:
            ax_c.set_ylim(0.0, max_tot * 1.35)

        # Horizontal reference guide
        guide_n = 1000.0 if max_tot >= 1500.0 else max(10.0, 10.0 ** math.floor(math.log10(max(10.0, max_tot * 0.3))))
        ax_c.axhline(guide_n, color="#64748b", ls=":", lw=1.0, zorder=2)
        ax_c.text(
            10.6,
            guide_n * 1.06,
            f"N = {int(guide_n):,}",
            ha="left",
            va="bottom",
            fontsize=7.2,
            color="#475569",
        )
        ax_c.text(
            0.985,
            0.89,
            f"Total Selected (Master 3ST): N = {int(np.sum(tot_arr)):,}",
            transform=ax_c.transAxes,
            ha="right",
            va="top",
            fontsize=7.6,
            weight="bold",
            color=COLOR_DARK_SLATE,
            bbox={"boxstyle": "round,pad=0.22", "facecolor": "white", "alpha": 0.92, "edgecolor": "#cbd5e1"},
        )
        ax_c.legend(
            frameon=True,
            facecolor="white",
            framealpha=0.92,
            edgecolor="#cbd5e1",
            loc="upper left",
            ncol=2,
            fontsize=7.2,
        )

    _format_log_p_axis(ax_c, (9.5, 4800.0), ticks=LOG_P_TICKS_MC24)
    ax_c.set_xlabel(r"Truth Generator Momentum $\langle p_{\mathrm{true}}^{\mathrm{gen}} \rangle$ [GeV] (FASER Physical Frame F)")
    ax_c.set_ylabel(r"$N_{\mathrm{tracks}}$ / bin")
    ax_c.grid(True, which="major", alpha=0.24)

    fig.align_ylabels([ax_a, ax_b, ax_c])
    plotted_tables[FIG01_ID] = tracker.curves
    bin_counts_out["hero_6curve_rates_bwd_prl2412"] = hero_rates_table
    bin_counts_out["hero_paired_ratios_bwd_prl2412"] = ratios_table
    bin_counts_out["hero_panel_c_counts"] = {
        "p_lo_GeV": b_lefts,
        "p_width_GeV": b_widths,
        "n_mum_100047": n_mum_list,
        "n_mup_100048": n_mup_list,
    }

    _save_fig(
        fig,
        out_dir,
        pdf_report,
        FIG01_ID,
        "Official Master vs Stage 15 4-Config Charge-ID Rate, Efficiency, Paired Ratios & Bin Counts (MC24)",
        "MC24 Official Master vs Stage 15 Charge-ID Fig 1",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 2: 2x2 Deep Root-Cause & Diagnostic Suite
# ---------------------------------------------------------------------------


def plot_fig02_diagnostics(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    bin_counts_out: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(
        2,
        2,
        figsize=(14.0, 10.2),
        gridspec_kw={"wspace": 0.25, "hspace": 0.30},
    )
    ax_a, ax_b = axes[0, 0], axes[0, 1]
    ax_c, ax_d = axes[1, 0], axes[1, 1]

    # ---- Panel (a): Polar-Angle Singularity (theta_st1 -> 0) at 1-3 TeV ----
    polar_node = (
        summary.get("diagnostics", {})
        .get("polar_angle_singularity", {})
        .get("by_angle_var", {})
        .get("theta_st1_mrad", {})
        .get(PRIMARY_DIR, {})
    )
    y_min_2a = float("inf")
    y_max_2a = 0.0
    polar_table: dict[str, Any] = {}
    ul_offsets_mrad = {
        "master_3st": -0.075,
        "master_4st": -0.045,
        "s15_unrot_3st": -0.015,
        "s15_unrot_4st": +0.015,
        "s15_rot_3st": +0.045,
        "s15_rot_4st": +0.075,
    }

    for spec in MC24_CURVE_SPECS:
        ckey = spec["key"]
        rows = polar_node.get(ckey, [])
        ser = _extract_binned_series(
            rows,
            x_key="theta_mean_mrad",
            x_fallback_lo="theta_lo_mrad",
            x_fallback_hi="theta_hi_mrad",
        )
        polar_table[ckey] = ser["rows"]
        lo_s, hi_s = _plot_curve_unclamped(
            ax_a,
            tracker,
            f"fig02a_{ckey}",
            ser,
            color=spec["color"],
            marker=spec["marker"],
            ls=spec["ls"],
            mfc=spec["mfc"],
            ms=spec["ms"] * 0.92,
            lw=spec["lw"] * 0.95,
            zorder=spec["zorder"],
            label=spec["short"],
            x_scale_pos=1.0,
            x_scale_ul=1.0,
            x_offset_ul=ul_offsets_mrad.get(ckey, 0.0),
        )
        if math.isfinite(lo_s) and lo_s > 0.0:
            y_min_2a = min(y_min_2a, lo_s * 0.65)
        if hi_s > 0.0:
            y_max_2a = max(y_max_2a, hi_s * 1.45)

    if not math.isfinite(y_min_2a) or y_min_2a <= 0.0:
        y_min_2a = 1.0e-2
    ax_a.set_yscale("log")
    ax_a.set_ylim(y_min_2a, max(30.0, y_max_2a))
    ax_a.set_xlim(0.0, 5.15)
    ax_a.set_xticks([0.0, 0.75, 1.5, 2.5, 3.75, 5.0])
    ax_a.set_xlabel(r"True Polar Angle at Station 1 $\theta_{\mathrm{st1}}$ [mrad]")
    ax_a.set_ylabel(Y_LABEL_MISID)
    ax_a.set_title(r"(a) Polar-Angle Singularity ($\theta_{\mathrm{st1}} \to 0$) at $p_{\mathrm{true}}^{\mathrm{gen}} \in [1, 3]$ TeV")
    ax_a.grid(True, which="major", alpha=0.25)
    ax_a.grid(True, which="minor", alpha=0.10)
    ax_a.legend(
        frameon=True,
        facecolor="white",
        framealpha=0.93,
        edgecolor="#cbd5e1",
        loc="upper right",
        ncol=2,
        fontsize=6.9,
    )
    _stamp(ax_a, use_fms, status="Sim. Internal", desc="PRL 2412.03186, Bwd", loc="lower right", fontsize=7.2)

    # ---- Panel (b): Selection Ablation & Backward vs Forward (>= 1 TeV) ----
    ablation_specs = (
        ("all_reconstructed", "bwd", "All Reco\n(Bwd)"),
        ("good95_matched", "bwd", "Good95\n(Bwd)"),
        ("prl2412_matched", "bwd", "PRL 2412\n(Bwd)"),
        ("tight_chi2_n18", "bwd", "Tight\n(Bwd)"),
        ("prl2412_matched", "fwd", "PRL 2412\n(Fwd)"),
    )
    ablation_curves = ("master_3st", "s15_unrot_3st", "s15_rot_3st", "s15_rot_4st")
    x_cat = np.arange(len(ablation_specs), dtype=np.float64)
    offsets_b = np.linspace(-0.24, 0.24, len(ablation_curves))

    y_min_2b = float("inf")
    y_max_2b = 0.0
    ablation_table: dict[str, Any] = {}

    for ci, ckey in enumerate(ablation_curves):
        spec = MC24_SPEC_BY_KEY[ckey]
        pos_x: list[float] = []
        pos_y: list[float] = []
        pos_elo: list[float] = []
        pos_ehi: list[float] = []
        ul_x: list[float] = []
        ul_y: list[float] = []
        c_rows: list[dict[str, Any]] = []

        for si, (sel_k, dir_k, cat_lbl) in enumerate(ablation_specs):
            rec = (
                summary.get("curves", {})
                .get(dir_k, {})
                .get(ckey, {})
                .get("selections", {})
                .get(sel_k, {})
                .get("pooled", {})
                .get("ge_1000_GeV", {})
            )
            denom = _safe_int(rec.get("denom"), 0)
            k_val = _safe_int(rec.get("k_misid"), 0)
            rate = _safe_float(rec.get("rate"))
            ci_p = rec.get("ci95_cp")
            ci_lo = _safe_float(ci_p[0]) if isinstance(ci_p, (list, tuple)) and len(ci_p) == 2 else None
            ci_hi = _safe_float(ci_p[1]) if isinstance(ci_p, (list, tuple)) and len(ci_p) == 2 else None
            ul95 = _safe_float(rec.get("ul95_onesided"))
            if ul95 is None and k_val == 0 and denom > 0:
                ul95 = _onesided_ul95_zero(denom)
            xp = float(x_cat[si] + offsets_b[ci])
            c_rows.append(
                {
                    "category": cat_lbl.replace("\n", " "),
                    "selection": sel_k,
                    "direction": dir_k,
                    "denom": denom,
                    "k_misid": k_val,
                    "rate": rate,
                    "ci95_cp": [ci_lo, ci_hi],
                    "ul95_onesided": ul95,
                }
            )
            if denom > 0 and k_val > 0 and rate is not None and ci_lo is not None and ci_hi is not None:
                pos_x.append(xp)
                pos_y.append(rate)
                pos_elo.append(rate - ci_lo)
                pos_ehi.append(ci_hi - rate)
            elif denom > 0 and k_val == 0 and ul95 is not None and ul95 > 0.0:
                ul_x.append(xp)
                ul_y.append(ul95)

        ablation_table[ckey] = c_rows
        used_lbl = False
        if pos_x:
            px_a = np.asarray(pos_x, dtype=np.float64)
            py_a = np.asarray(pos_y, dtype=np.float64)
            elo_a = np.asarray(pos_elo, dtype=np.float64)
            ehi_a = np.asarray(pos_ehi, dtype=np.float64)
            eb = ax_b.errorbar(
                px_a,
                py_a * 100.0,
                yerr=[(elo_a * 100.0).tolist(), (ehi_a * 100.0).tolist()],
                fmt=f"{spec['marker']}{spec['ls']}",
                color=spec["color"],
                mfc=spec["mfc"],
                mec=spec["color"],
                mew=1.2,
                ms=5.4,
                lw=1.55,
                elinewidth=1.1,
                capsize=2.4,
                zorder=spec["zorder"],
                label=spec["short"],
            )
            tracker.record_line(
                f"fig02b_{ckey}_pos", eb, px_a, py_a, ref_err_lo=elo_a, ref_err_hi=ehi_a, y_scale=100.0
            )
            used_lbl = True
            y_min_2b = min(y_min_2b, float(np.min((py_a - elo_a) * 100.0)))
            y_max_2b = max(y_max_2b, float(np.max((py_a + ehi_a) * 100.0)))

        if ul_x:
            ux_a = np.asarray(ul_x, dtype=np.float64)
            uy_a = np.asarray(ul_y, dtype=np.float64)
            alen = uy_a * 0.36
            eb_u = ax_b.errorbar(
                ux_a,
                uy_a * 100.0,
                yerr=alen * 100.0,
                uplims=True,
                fmt="_",
                color=spec["color"],
                ecolor=spec["color"],
                ms=5.0,
                mew=1.35,
                elinewidth=1.15,
                capsize=2.8,
                zorder=max(2, spec["zorder"] - 1),
                label=(None if used_lbl else spec["short"]),
            )
            tracker.record_line(
                f"fig02b_{ckey}_ul95",
                eb_u,
                ux_a,
                uy_a,
                ref_err_lo=alen,
                ref_err_hi=np.zeros_like(alen),
                y_scale=100.0,
            )
            y_min_2b = min(y_min_2b, float(np.min((uy_a - alen) * 100.0)))
            y_max_2b = max(y_max_2b, float(np.max(uy_a * 100.0)))

    ax_b.axvline(3.5, color="#94a3b8", ls="--", lw=1.0, zorder=1)
    if not math.isfinite(y_min_2b) or y_min_2b <= 0.0:
        y_min_2b = 1.0e-2
    ax_b.set_yscale("log")
    ax_b.set_ylim(y_min_2b * 0.65, max(20.0, y_max_2b * 1.65))
    ax_b.set_xticks(x_cat)
    ax_b.set_xticklabels([s[2] for s in ablation_specs], fontsize=8.1)
    ax_b.set_ylabel(Y_LABEL_MISID)
    ax_b.set_title(r"(b) Selection Ablation & Backward vs Forward ($p_{\mathrm{true}}^{\mathrm{gen}} \geq 1$ TeV)")
    ax_b.grid(True, which="major", axis="y", alpha=0.25)
    ax_b.legend(
        frameon=True,
        facecolor="white",
        framealpha=0.93,
        edgecolor="#cbd5e1",
        loc="lower left",
        ncol=2,
        fontsize=7.2,
    )

    # ---- Panel (c): MC24 (1.1 m W, 5 mrad) vs Clean Mono-Gun (S15, <2 mrad) & r0022 Closure ----
    y_min_2c = float("inf")
    y_max_2c = 0.0
    mc24_vs_gun_table: dict[str, Any] = {}
    dir_curves = summary.get("curves", {}).get(PRIMARY_DIR, {})

    for ckey in ("master_3st", "s15_rot_3st", "s15_rot_4st"):
        spec = MC24_SPEC_BY_KEY[ckey]
        rows = dir_curves.get(ckey, {}).get("selections", {}).get(PRIMARY_SEL, {}).get("by_p_gen", [])
        ser = _extract_binned_series(rows, x_min=95.0)
        mc24_vs_gun_table[f"mc24_{ckey}"] = ser["rows"]
        lo_s, hi_s = _plot_curve_unclamped(
            ax_c,
            tracker,
            f"fig02c_mc24_{ckey}",
            ser,
            color=spec["color"],
            marker=spec["marker"],
            ls=spec["ls"],
            mfc=spec["mfc"],
            ms=5.2,
            lw=1.85,
            zorder=spec["zorder"],
            label=f"MC24 {spec['short']} (5 mrad, W)",
            x_scale_ul=spec["ul_x_scale"],
        )
        if math.isfinite(lo_s) and lo_s > 0.0:
            y_min_2c = min(y_min_2c, lo_s * 0.70)
        if hi_s > 0.0:
            y_max_2c = max(y_max_2c, hi_s * 1.40)

    s15_bench = summary.get("stage15_gun_benchmark", {})
    if s15_bench.get("present"):
        s15_cfgs = s15_bench.get("configs_full_station_good95_post_refit", {})
        gun_overlay_specs = (
            ("3st_unrot", "S15 Gun 3ST Unrot (<2 mrad)", "#64748b", "v", ":", "white", 0.96),
            ("3st_rot", "S15 Gun 3ST Rot (<2 mrad)", "#0284C7", "o", ":", "white", 1.00),
            ("4st_rot", "S15 Gun 4ST Rot (<2 mrad)", "#E11D48", "s", ":", "white", 1.04),
        )
        for gkey, glbl, gcol, gmk, gls, gmfc, gxsc in gun_overlay_specs:
            g_rows = s15_cfgs.get(gkey, [])
            ser_g = _extract_binned_series(g_rows, x_key="beam_p_GeV", x_min=95.0, x_max=4800.0)
            mc24_vs_gun_table[f"s15_gun_{gkey}"] = ser_g["rows"]
            lo_s, hi_s = _plot_curve_unclamped(
                ax_c,
                tracker,
                f"fig02c_gun_{gkey}",
                ser_g,
                color=gcol,
                marker=gmk,
                ls=gls,
                mfc=gmfc,
                ms=4.8,
                lw=1.45,
                zorder=5,
                label=glbl,
                x_scale_ul=gxsc,
                alpha=0.88,
            )
            if math.isfinite(lo_s) and lo_s > 0.0:
                y_min_2c = min(y_min_2c, lo_s * 0.70)
            if hi_s > 0.0:
                y_max_2c = max(y_max_2c, hi_s * 1.40)

    if not math.isfinite(y_min_2c) or y_min_2c <= 0.0:
        y_min_2c = 1.0e-2
    ax_c.set_yscale("log")
    ax_c.set_ylim(y_min_2c, max(50.0, y_max_2c))
    _format_log_p_axis(ax_c, (90.0, 4800.0), ticks=LOG_P_TICKS_HIGH)
    ax_c.set_xlabel(r"Truth Momentum $p_{\mathrm{true}}$ [GeV]")
    ax_c.set_ylabel(Y_LABEL_MISID)
    ax_c.set_title(r"(c) Official MC24 (1.1 m W, 5 mrad) vs Clean Mono-Gun ($<2$ mrad) & r0022 Closure")
    ax_c.grid(True, which="major", alpha=0.25)
    ax_c.grid(True, which="minor", alpha=0.10)
    ax_c.legend(
        frameon=True,
        facecolor="white",
        framealpha=0.93,
        edgecolor="#cbd5e1",
        loc="upper left",
        ncol=1,
        fontsize=6.8,
    )

    # Explicit EOS s0013-r0022 closure badge
    eos_cl = summary.get("diagnostics", {}).get("eos_r0022_closure", {})
    if eos_cl.get("enabled") and isinstance(eos_cl.get("headline"), Mapping):
        hl = eos_cl["headline"]
        s_lt = _safe_float(hl.get("same_lt_frac"))
        s_q = _safe_float(hl.get("same_q_frac"))
        max_dp = _safe_float(hl.get("max_dp0_MeV"))
        n_ov = _safe_int(hl.get("total_overlap"), 0)
        med_vals: list[float] = []
        p95_vals: list[float] = []
        comps = eos_cl.get("comparisons")
        if isinstance(comps, Mapping):
            for comp in comps.values():
                if not isinstance(comp, Mapping) or not comp.get("present", True):
                    continue
                m_v = _safe_float(comp.get("median_dp0_MeV", comp.get("dp0_median_MeV")))
                p95_v = _safe_float(comp.get("p95_dp0_MeV", comp.get("dp0_p95_MeV")))
                if m_v is not None:
                    med_vals.append(m_v)
                if p95_v is not None:
                    p95_vals.append(p95_v)
        med_dp = float(np.median(med_vals)) if med_vals else _safe_float(hl.get("median_dp0_MeV", hl.get("dp0_median_MeV")))
        p95_dp = float(max(p95_vals)) if p95_vals else _safe_float(hl.get("p95_dp0_MeV", hl.get("dp0_p95_MeV")))
        if s_lt is not None and s_q is not None and med_dp is not None and p95_dp is not None:
            badge_txt = (
                f"EOS s0013-r0022 Closure (N={n_ov:,})\n"
                f"same_lt: {100.0*s_lt:.2f}% | same_q: {100.0*s_q:.2f}%\n"
                f"med |dp0|: {med_dp:.3f} MeV (p95: {p95_dp:.2f})"
            )
        elif s_lt is not None and s_q is not None and max_dp is not None:
            badge_txt = (
                f"EOS s0013-r0022 Closure (N={n_ov:,})\n"
                f"same_lt: {100.0*s_lt:.2f}% | same_q: {100.0*s_q:.2f}%\n"
                f"max |dp0|: {max_dp:.2f} MeV"
            )
        else:
            badge_txt = f"EOS s0013-r0022 Closure (N={n_ov:,})"
    else:
        badge_txt = "EOS s0013-r0022 Closure:\nnot enabled in this run"
    ax_c.text(
        0.975,
        0.045,
        badge_txt,
        transform=ax_c.transAxes,
        ha="right",
        va="bottom",
        fontsize=6.9,
        color=COLOR_DARK_SLATE,
        bbox={"boxstyle": "round,pad=0.28", "facecolor": "#F8FAFC", "alpha": 0.94, "edgecolor": "#94A3B8"},
    )

    # ---- Panel (d): Stratified CMH mu+/mu- Symmetry, Tungsten Showers & Secondary-e Substitution ----
    # Grouped points (>= 1 TeV, Bwd) for Master 3ST, S15 3ST Rot, S15 4ST Rot across 6 diagnostic pairs:
    # [mu+, mu-, nClus0<=12, nClus0>12, PRL Matched, PRL Event-Lead]
    diag_cats = (
        "mu+\n(100048)",
        "mu-\n(100047)",
        "Clean\n(nClus0<=12)",
        "W Shower\n(nClus0>12)",
        "PRL\nMatched",
        "PRL Lead\n(+Sec. e)",
    )
    diag_curves = ("master_3st", "s15_rot_3st", "s15_rot_4st")
    x_d = np.arange(len(diag_cats), dtype=np.float64)
    offsets_d = (-0.20, 0.0, +0.20)

    sh_bwd = summary.get("diagnostics", {}).get("shower_outer_secondary", {}).get(PRIMARY_DIR, {})
    cmh_bwd = summary.get("diagnostics", {}).get("cmh_charge_symmetry", {}).get(PRIMARY_DIR, {})

    y_min_2d = float("inf")
    y_max_2d = 0.0
    diag_panel_table: dict[str, Any] = {}
    cmh_lines: list[str] = []

    for ci, ckey in enumerate(diag_curves):
        spec = MC24_SPEC_BY_KEY[ckey]
        pooled_1t = (
            dir_curves.get(ckey, {})
            .get("selections", {})
            .get(PRIMARY_SEL, {})
            .get("pooled", {})
            .get("ge_1000_GeV", {})
        )
        sh_1t = sh_bwd.get(ckey, {}).get("ge_1000_GeV", {})
        cmh_c = cmh_bwd.get(ckey, {})
        cmh_p = _safe_float(cmh_c.get("cmh_p"))
        cmh_or = _safe_float(cmh_c.get("mh_common_odds_ratio_mup_over_mum"))
        if cmh_p is not None:
            or_s = f", OR={cmh_or:.2f}" if cmh_or is not None else ""
            cmh_lines.append(f"{spec['short']}: CMH p={_format_pval_short(cmh_p)}{or_s}")

        cat_recs = (
            pooled_1t.get("mup") or {},
            pooled_1t.get("mum") or {},
            (sh_1t.get("tungsten_shower_nclus0") or {}).get("le_12") or {},
            (sh_1t.get("tungsten_shower_nclus0") or {}).get("gt_12") or {},
            (sh_1t.get("secondary_substitution") or {}).get("prl2412_matched") or {},
            (sh_1t.get("secondary_substitution") or {}).get("prl2412_event_leading") or {},
        )

        pos_x, pos_y, pos_elo, pos_ehi = [], [], [], []
        ul_x, ul_y = [], []
        d_rows: list[dict[str, Any]] = []
        for idx_c, crec in enumerate(cat_recs):
            denom = _safe_int(crec.get("denom"), 0)
            k_val = _safe_int(crec.get("k_misid"), 0)
            rate = _safe_float(crec.get("rate"))
            ci_p = crec.get("ci95_cp")
            ci_lo = _safe_float(ci_p[0]) if isinstance(ci_p, (list, tuple)) and len(ci_p) == 2 else None
            ci_hi = _safe_float(ci_p[1]) if isinstance(ci_p, (list, tuple)) and len(ci_p) == 2 else None
            ul95 = _safe_float(crec.get("ul95_onesided"))
            if ul95 is None and k_val == 0 and denom > 0:
                ul95 = _onesided_ul95_zero(denom)
            xp = float(x_d[idx_c] + offsets_d[ci])
            d_rows.append(
                {
                    "category": diag_cats[idx_c].replace("\n", " "),
                    "denom": denom,
                    "k_misid": k_val,
                    "rate": rate,
                    "ci95_cp": [ci_lo, ci_hi],
                    "ul95_onesided": ul95,
                }
            )
            if denom > 0 and k_val > 0 and rate is not None and ci_lo is not None and ci_hi is not None:
                pos_x.append(xp)
                pos_y.append(rate)
                pos_elo.append(rate - ci_lo)
                pos_ehi.append(ci_hi - rate)
            elif denom > 0 and k_val == 0 and ul95 is not None and ul95 > 0.0:
                ul_x.append(xp)
                ul_y.append(ul95)

        diag_panel_table[ckey] = d_rows
        used_lbl = False
        if pos_x:
            px_a = np.asarray(pos_x, dtype=np.float64)
            py_a = np.asarray(pos_y, dtype=np.float64)
            elo_a = np.asarray(pos_elo, dtype=np.float64)
            ehi_a = np.asarray(pos_ehi, dtype=np.float64)
            eb = ax_d.errorbar(
                px_a,
                py_a * 100.0,
                yerr=[(elo_a * 100.0).tolist(), (ehi_a * 100.0).tolist()],
                fmt=spec["marker"],
                color=spec["color"],
                mfc=spec["mfc"],
                mec=spec["color"],
                mew=1.2,
                ms=5.6,
                elinewidth=1.15,
                capsize=2.5,
                zorder=spec["zorder"],
                label=spec["short"],
            )
            tracker.record_line(
                f"fig02d_{ckey}_pos", eb, px_a, py_a, ref_err_lo=elo_a, ref_err_hi=ehi_a, y_scale=100.0
            )
            used_lbl = True
            y_min_2d = min(y_min_2d, float(np.min((py_a - elo_a) * 100.0)))
            y_max_2d = max(y_max_2d, float(np.max((py_a + ehi_a) * 100.0)))

        if ul_x:
            ux_a = np.asarray(ul_x, dtype=np.float64)
            uy_a = np.asarray(ul_y, dtype=np.float64)
            alen = uy_a * 0.36
            eb_u = ax_d.errorbar(
                ux_a,
                uy_a * 100.0,
                yerr=alen * 100.0,
                uplims=True,
                fmt="_",
                color=spec["color"],
                ecolor=spec["color"],
                ms=5.0,
                mew=1.35,
                elinewidth=1.15,
                capsize=2.8,
                zorder=max(2, spec["zorder"] - 1),
                label=(None if used_lbl else spec["short"]),
            )
            tracker.record_line(
                f"fig02d_{ckey}_ul95",
                eb_u,
                ux_a,
                uy_a,
                ref_err_lo=alen,
                ref_err_hi=np.zeros_like(alen),
                y_scale=100.0,
            )
            y_min_2d = min(y_min_2d, float(np.min((uy_a - alen) * 100.0)))
            y_max_2d = max(y_max_2d, float(np.max(uy_a * 100.0)))

    ax_d.axvline(1.5, color="#94a3b8", ls="--", lw=1.0, zorder=1)
    ax_d.axvline(3.5, color="#94a3b8", ls="--", lw=1.0, zorder=1)
    if not math.isfinite(y_min_2d) or y_min_2d <= 0.0:
        y_min_2d = 1.0e-2
    ax_d.set_yscale("log")
    ax_d.set_ylim(y_min_2d * 0.65, max(45.0, y_max_2d * 4.0))
    ax_d.set_xticks(x_d)
    ax_d.set_xticklabels(diag_cats, fontsize=7.6)
    ax_d.set_ylabel(Y_LABEL_MISID)
    ax_d.set_title(r"(d) $\mu^+/\mu^-$ CMH Symmetry, W Showers ($n_{\mathrm{clus},0}$) & Secondary-$e^\mp$ ($\geq 1$ TeV)")
    ax_d.grid(True, which="major", axis="y", alpha=0.25)
    ax_d.legend(
        frameon=True,
        facecolor="white",
        framealpha=0.93,
        edgecolor="#cbd5e1",
        loc="lower left",
        ncol=3,
        fontsize=6.9,
    )
    if cmh_lines:
        ax_d.text(
            0.02,
            0.97,
            "Stratified CMH (15 p bins):\n" + "\n".join(cmh_lines),
            transform=ax_d.transAxes,
            ha="left",
            va="top",
            fontsize=6.6,
            color=COLOR_DARK_SLATE,
            bbox={"boxstyle": "round,pad=0.24", "facecolor": "#F8FAFC", "alpha": 0.94, "edgecolor": "#94A3B8"},
        )

    plotted_tables[FIG02_ID] = tracker.curves
    bin_counts_out["diag_polar_angle_1_3TeV_bwd"] = polar_table
    bin_counts_out["diag_selection_ablation_ge1TeV"] = ablation_table
    bin_counts_out["diag_mc24_vs_s15_gun"] = mc24_vs_gun_table
    bin_counts_out["diag_cmh_shower_secondary_ge1TeV"] = diag_panel_table

    _save_fig(
        fig,
        out_dir,
        pdf_report,
        FIG02_ID,
        "MC24 3ST Root-Cause Diagnostics: Polar Singularity, Selection Ablation, Mono-Gun Overlay & Showers",
        "MC24 Official Master vs Stage 15 Charge-ID Fig 2",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Entry Point & Reconciliation Enforcement
# ---------------------------------------------------------------------------


def generate_figures(
    summary_json: Path,
    output_dir: Path,
    *,
    allow_style_fallback: bool = False,
) -> dict[str, Any]:
    """Generate both MC24 publication figures, 2-page PDF report, and reconciliation index."""
    summary_json = Path(summary_json).resolve()
    output_dir = Path(output_dir).resolve()
    if not summary_json.is_file():
        raise FileNotFoundError(f"Summary JSON not found: {summary_json}")
    summary = json.loads(summary_json.read_text(encoding="utf-8"))
    use_fms = _apply_style(allow_fallback=allow_style_fallback)

    output_dir.mkdir(parents=True, exist_ok=True)
    report_pdf_path = output_dir / REPORT_PDF_NAME

    idx_rows: list[dict[str, Any]] = []
    plotted_tables: dict[str, Any] = {}
    bin_counts_out: dict[str, Any] = {
        "schema_version": summary.get("schema_version"),
        "source_summary_json": str(summary_json),
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }

    with PdfPages(report_pdf_path) as pdf_report:
        plot_fig01_hero(
            summary, output_dir, pdf_report, idx_rows, plotted_tables, bin_counts_out, use_fms
        )
        plot_fig02_diagnostics(
            summary, output_dir, pdf_report, idx_rows, plotted_tables, bin_counts_out, use_fms
        )

    total_pts = sum(int(r["points_checked"]) for r in idx_rows)
    max_rel_diff = max((float(r["max_rel_diff"]) for r in idx_rows), default=0.0)
    reconciliation_ok = bool(total_pts > 0 and max_rel_diff <= RECONCILIATION_TOL)

    figures_index: dict[str, Any] = {
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "source_summary_json": str(summary_json),
        "output_dir": str(output_dir),
        "faser_mpl_style_active": bool(use_fms),
        "report_pdf": str(report_pdf_path),
        "reconciliation_tol": RECONCILIATION_TOL,
        "points_checked": int(total_pts),
        "max_rel_diff": float(max_rel_diff),
        "reconciliation_ok": reconciliation_ok,
        "figures": idx_rows,
    }

    _atomic_write_json(output_dir / "figures_index.json", figures_index)
    _atomic_write_json(output_dir / "bin_counts.json", bin_counts_out)

    if not reconciliation_ok:
        raise AssertionError(
            f"Live artist-readback reconciliation failed! points_checked={total_pts}, "
            f"max_rel_diff={max_rel_diff:.3e} > tol={RECONCILIATION_TOL:.1e}"
        )
    return figures_index


def _build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Render Official Master vs Stage 15 4-Config MC24 Charge-ID Publication Figures"
    )
    p.add_argument(
        "--summary-json",
        type=Path,
        required=True,
        help="Path to mc24_charge_id_summary.json produced by analysis/stage15_mc24_charge_id.py.",
    )
    p.add_argument(
        "--output-dir",
        type=Path,
        required=True,
        help="Output directory for PNG/PDF figures, 2-page report PDF, figures_index.json, and bin_counts.json.",
    )
    p.add_argument(
        "--allow-style-fallback",
        action="store_true",
        help="Allow matplotlib fallback if faser_mpl_style is unavailable (for unit tests only).",
    )
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    idx = generate_figures(
        summary_json=args.summary_json,
        output_dir=args.output_dir,
        allow_style_fallback=bool(args.allow_style_fallback),
    )
    print(
        f"[stage15_mc24_charge_id_figures] OK: {len(idx['figures'])} figures, "
        f"reconciliation_ok={idx['reconciliation_ok']}, "
        f"points_checked={idx['points_checked']}, max_rel_diff={idx['max_rel_diff']:.3e}, "
        f"faser_mpl_style={idx['faser_mpl_style_active']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
