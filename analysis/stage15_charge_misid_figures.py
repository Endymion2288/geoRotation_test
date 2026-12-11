#!/usr/bin/env python3
"""Stage 15 Charge Mis-ID Publication Figure Suite (All 4 Configurations).

Reads `charge_misid_summary.json` produced by `analysis/stage15_charge_misid.py`
and renders a publication-grade 2-figure English suite under `faser-mpl-style`,
reconciling EVERY plotted Matplotlib artist (`Line2D`, `ErrorbarContainer`,
`BarContainer`) via non-tautological live artist readback (`max_rel_diff <= 1e-12`):

  1. `fig01_charge_misid_4config_hero` (2-panel stacked hero, `10.5 x 8.8 in`):
     - Panel A (~62%): Charge Mis-ID rate vs truth momentum (`10-5000 GeV`, log-x,
       log-y `[1e-2%, 60%]`) for all 4 configurations (`3ST Rotated`, `3ST Unrotated`,
       `4ST Rotated`, `4ST Unrotated`; `Full-Station Good95`, `post_refit_ckf1`) with
       exact Clopper-Pearson 95% CIs (`k > 0`), crisp downward 95% CL upper-limit
       arrows (`k == 0`), and 2 theoretical Gaussian-CRLB reference curves (`L2b-width`,
       40-pt dense grid).
     - Panel B (~38%): Paired `3ST Unrot / 3ST Rot` and `4ST Unrot / 4ST Rot`
       suppression factors plus cross-topology `3ST Rot / 4ST Rot` gain factor
       (`10-5000 GeV`, log-x, log-y), including conservative Bonferroni `>= 95% CL`
       lower-bound arrows (`ci95_cp_num[0] / ci95_cp_den[1]`) where `k_den == 0`
       and `k_num > 0`.

  2. `fig02_charge_misid_diagnostics` (4-panel deep physics diagnostics, `13.5 x 9.6 in`):
     - Panel (a): `Pre-Refit CKF` vs `Post-Refit KF1` (`100-5000 GeV`) for all 4 configs.
     - Panel (b): Selection sensitivity (`Full-Station Good95` vs `Inclusive Good95` vs
       `All Reconstructed`) and `mu+` vs `mu-` charge symmetry (`300-5000 GeV`) for
       `3ST Rot` and `4ST Rot`.
     - Panel (c): Empirical vs Curvature-Resolution Gaussian expectation ratios
       `P_misID(obs) / P_misID(KF-Gauss)` and `obs / L2b-Gauss` (`300-5000 GeV`),
       plus `|pull| <= 3` fraction callout from `flipped_track_forensics`.
     - Panel (d): Radial (`|s1_x| < 45 mm` thin Si vs `>= 45 mm` frame), `3ST` seed-prior
       ablation (`Default` vs `prior100` vs `prior10k` at `1000/3500 GeV`), and MC24 `100k`
       (`100116+100117`) `p_bins` summary with Clopper-Pearson 95% CIs and 95% CL ULs.

Exports in `--output-dir`:
  - `fig01_charge_misid_4config_hero.png` (`300 dpi`) & `.pdf`
  - `fig02_charge_misid_diagnostics.png` (`300 dpi`) & `.pdf`
  - `stage15_charge_misid_report.pdf` (unified 2-page `PdfPages` report)
  - `figures_index.json` (live artist-readback verification metrics & file paths)
  - `bin_counts.json` (compact table of plotted rates, counts, CIs, ULs, ratios & MC24 `p_bins`)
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

FASER_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")

# Prefer already-configured PYTHONPATH (e.g. local SSD-staged $LOCAL_STYLE_SRC on HTCondor workers)
# before falling back to EOS FASER_STYLE_SRC.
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


# ---------------------------------------------------------------------------
# Frozen Paths, Constants, Palette, and Axis Specs
# ---------------------------------------------------------------------------

DEFAULT_SUMMARY_JSON = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material"
    "/charge_misid/analysis/charge_misid_summary.json"
)
DEFAULT_OUTPUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material"
    "/charge_misid/figures"
)

REPORT_PDF_NAME = "stage15_charge_misid_report.pdf"
FIG01_ID = "fig01_charge_misid_4config_hero"
FIG02_ID = "fig02_charge_misid_diagnostics"
RECONCILIATION_TOL: float = 1.0e-12

Y_LABEL_MISID = r"$P_{\mathrm{misID}} = P(q_{\mathrm{reco}} \neq q_{\mathrm{true}})$ [%]"

LOG_P_TICKS_FULL: tuple[float, ...] = (10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 5000.0)
LOG_P_TICKS_100: tuple[float, ...] = (100.0, 150.0, 300.0, 500.0, 1000.0, 2000.0, 5000.0)
LOG_P_TICKS_300: tuple[float, ...] = (300.0, 500.0, 1000.0, 1500.0, 2000.0, 3500.0, 5000.0)

PRIMARY_STAGE = "post_refit_ckf1"
PRE_REFIT_STAGE = "pre_refit_ckf"
PRIMARY_SELECTION = "full_station_good95"

# Exact Stage 15 4-configuration colorblind-safe palette & marker styling
CONFIG_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "3st_rot",
        "label": "3ST Rotated",
        "short": "3ST Rot",
        "color": "#0072B2",
        "marker": "o",
        "ls": "-",
        "mfc": "#0072B2",
        "ms": 5.6,
        "lw": 1.80,
        "zorder": 7,
        "ul_x_scale": 0.955,
    },
    {
        "key": "3st_unrot",
        "label": "3ST Unrotated",
        "short": "3ST Unrot",
        "color": "#56B4E9",
        "marker": "v",
        "ls": ":",
        "mfc": "white",
        "ms": 5.5,
        "lw": 1.55,
        "zorder": 6,
        "ul_x_scale": 0.985,
    },
    {
        "key": "4st_rot",
        "label": "4ST Rotated",
        "short": "4ST Rot",
        "color": "#C41E3A",
        "marker": "s",
        "ls": "-",
        "mfc": "#C41E3A",
        "ms": 5.5,
        "lw": 1.85,
        "zorder": 8,
        "ul_x_scale": 1.015,
    },
    {
        "key": "4st_unrot",
        "label": "4ST Unrotated",
        "short": "4ST Unrot",
        "color": "#E69F00",
        "marker": "^",
        "ls": ":",
        "mfc": "white",
        "ms": 5.5,
        "lw": 1.55,
        "zorder": 6,
        "ul_x_scale": 1.045,
    },
)
CONFIG_SPEC_BY_KEY: dict[str, dict[str, Any]] = {s["key"]: s for s in CONFIG_SPECS}

COLOR_CRLB_3ST = "#005A9C"
COLOR_CRLB_4ST = "#009E73"
COLOR_PURPLE = "#CC79A7"
COLOR_GRAY = "#595959"
COLOR_DARK_SLATE = "#1f2937"


# ---------------------------------------------------------------------------
# Style Loader, JSON Helpers, and Formatting Utilities
# ---------------------------------------------------------------------------


def _apply_style(allow_fallback: bool = False) -> bool:
    """Activate official `faser-mpl-style` (`faser`) or fail fast unless fallback is requested."""
    if HAS_FASER_STYLE and fms is not None:
        fms.use_faser_style("faser")
        plt.rcParams.update(
            {
                "font.size": 10.0,
                "axes.titlesize": 10.4,
                "axes.labelsize": 9.8,
                "xtick.labelsize": 8.6,
                "ytick.labelsize": 8.6,
                "legend.fontsize": 7.6,
                "savefig.dpi": 300,
            }
        )
        return True
    if not allow_fallback:
        raise RuntimeError(
            "faser_mpl_style is required for Stage 15 charge mis-ID publication figures! "
            "Run under LCG_107 (`source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh`) "
            "with /eos/home-x/xcheng/FASER/faser-mpl-style/src on PYTHONPATH, "
            "or pass --allow-style-fallback explicitly for unit tests."
        )
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.size": 10.0,
            "axes.titlesize": 10.4,
            "axes.labelsize": 9.8,
            "xtick.labelsize": 8.6,
            "ytick.labelsize": 8.6,
            "legend.fontsize": 7.6,
            "axes.grid": False,
            "savefig.dpi": 300,
        }
    )
    return False


def _stamp(
    ax: plt.Axes,
    use_fms: bool,
    status: str = "Simulation Internal",
    desc: str = "",
    loc: str = "lower right",
    fontsize: float = 8.0,
    opaque_box: bool = True,
    x: float | None = None,
    y: float | None = None,
) -> None:
    box_kw: dict[str, Any] = (
        {"bbox": {"boxstyle": "round,pad=0.25", "facecolor": "white", "alpha": 0.94, "edgecolor": "none"}}
        if opaque_box
        else {}
    )
    if use_fms and fms is not None:
        fms.draw_faser_label(
            x=x,
            y=y,
            ax=ax,
            experiment="FASER",
            status=status,
            desc=desc,
            loc=loc,
            fontsize=fontsize,
            **box_kw,
        )
    else:
        txt = f"FASER {status}" + (f"\n{desc}" if desc else "")
        xy = (0.03, 0.96) if "left" in loc else (0.97, 0.96)
        ha = "left" if "left" in loc else "right"
        va = "top" if "upper" in loc else "bottom"
        if "lower" in loc:
            xy = (xy[0], 0.04)
        tx = xy[0] if x is None else float(x)
        ty = xy[1] if y is None else float(y)
        ax.text(
            tx,
            ty,
            txt,
            transform=ax.transAxes,
            ha=ha,
            va=va,
            fontsize=fontsize,
            weight="bold",
            **box_kw,
        )


def _safe_legend(ax: plt.Axes, *args: Any, **kwargs: Any) -> Any:
    """Attach legend only if labeled artists exist."""
    if args:
        handles = args[0]
        if handles:
            return ax.legend(*args, **kwargs)
        return None
    handles, _ = ax.get_legend_handles_labels()
    if handles:
        return ax.legend(**kwargs)
    return None


def _format_log_p_axis(
    ax: plt.Axes,
    xlim: tuple[float, float],
    ticks: Sequence[float],
) -> None:
    ax.set_xscale("log")
    ax.set_xlim(*xlim)
    vis_ticks = [float(t) for t in ticks if xlim[0] <= t <= xlim[1]]
    if vis_ticks:
        ax.set_xticks(vis_ticks)
        ax.xaxis.set_major_formatter(FormatStrFormatter("%.0f"))
        ax.xaxis.set_minor_formatter(NullFormatter())


def _safe_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        fv = float(v)
    except (TypeError, ValueError):
        return None
    return fv if math.isfinite(fv) else None


def _safe_int(v: Any, default: int = 0) -> int:
    if v is None:
        return int(default)
    try:
        return int(v)
    except (TypeError, ValueError):
        return int(default)


def _onesided_ul95_zero(n: int) -> float | None:
    """Exact one-sided 95% CL upper limit for k == 0 out of n trials: 1 - 0.05^(1/n)."""
    if n <= 0:
        return None
    return float(-math.expm1(math.log(0.05) / float(n)))


def _twosided_cp95_hi_zero(n: int) -> float | None:
    """Exact two-sided 95% Clopper-Pearson upper bound (97.5% one-sided) for k == 0: 1 - 0.025^(1/n)."""
    if n <= 0:
        return None
    return float(-math.expm1(math.log(0.025) / float(n)))


def _sanitize_json(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {str(k): _sanitize_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_json(v) for v in obj]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.floating, float)):
        fv = float(obj)
        return fv if math.isfinite(fv) else None
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if isinstance(obj, Path):
        return str(obj)
    return obj


def _atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(
            json.dumps(_sanitize_json(payload), indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _format_pval_short(p: float | None) -> str:
    if p is None or not math.isfinite(p):
        return "n/a"
    if p < 1.0e-3:
        return f"{p:.1e}"
    return f"{p:.2f}"


# ---------------------------------------------------------------------------
# Non-Tautological Live Matplotlib Artist-Readback Reconciliation Tracker
# ---------------------------------------------------------------------------


class ReconciliationTracker:
    """Reconciles drawn Matplotlib artists directly against `charge_misid_summary.json` (<= 1e-12).

    Reads live artist geometry directly back from Matplotlib objects:
      - `Line2D` / `ErrorbarContainer`: `line.get_xdata()`, `line.get_ydata()`, and vertical
        `barlinecols` segments (covering standard two-sided CIs, `uplims=True` downward
        95% CL upper-limit arrows, and `lolims=True` upward 95% CL lower-bound arrows).
      - `BarContainer`: `bar.get_height()` (plus optional `bar.get_y()` bottom and attached
        `bar_container.errorbar` vertical CI segments).
    """

    def __init__(self) -> None:
        self.n_checked: int = 0
        self.max_rel_diff: float = 0.0
        self.curves: dict[str, Any] = {}

    def _compare_1d(self, label: str, plotted: np.ndarray, ref: np.ndarray) -> None:
        if plotted.shape != ref.shape:
            raise AssertionError(
                f"Reconciliation shape mismatch for {label}: artist={plotted.shape} vs ref={ref.shape}"
            )
        p_fin = np.isfinite(plotted)
        r_fin = np.isfinite(ref)
        if not np.array_equal(p_fin, r_fin):
            raise AssertionError(
                f"Reconciliation finite-mask mismatch for {label}: "
                f"artist_finite={int(np.sum(p_fin))} vs ref_finite={int(np.sum(r_fin))}"
            )
        idx = np.flatnonzero(p_fin)
        if idx.size == 0:
            return
        pv = plotted[idx]
        rv = ref[idx]
        denom = np.maximum(np.abs(rv), 1.0e-12)
        rel = np.abs(pv - rv) / denom
        self.n_checked += int(idx.size)
        self.max_rel_diff = max(self.max_rel_diff, float(np.max(rel)))

    def record_line(
        self,
        curve_id: str,
        artist: Any,
        ref_x: Sequence[float] | np.ndarray,
        ref_y: Sequence[float] | np.ndarray,
        *,
        ref_err_lo: Sequence[float] | np.ndarray | None = None,
        ref_err_hi: Sequence[float] | np.ndarray | None = None,
        x_scale: float = 1.0,
        y_scale: float = 1.0,
    ) -> None:
        """Read back x, y (and optional errorbar/limit segments) from Line2D or ErrorbarContainer."""
        if isinstance(artist, (tuple, list)):
            line = artist[0]
            barlinecols = artist[2] if len(artist) >= 3 else ()
        elif hasattr(artist, "lines"):
            line = artist.lines[0]
            barlinecols = artist.lines[2] if len(artist.lines) >= 3 else ()
        else:
            line = artist
            barlinecols = ()

        xd = np.asarray(line.get_xdata(), dtype=np.float64) / float(x_scale)
        yd = np.asarray(line.get_ydata(), dtype=np.float64) / float(y_scale)
        rx = np.asarray(ref_x, dtype=np.float64)
        ry = np.asarray(ref_y, dtype=np.float64)
        self._compare_1d(f"{curve_id}.x", xd, rx)
        self._compare_1d(f"{curve_id}.y", yd, ry)

        rec_entry: dict[str, Any] = {
            "artist_type": "errorbar" if barlinecols else "line",
            "x": [float(v) if math.isfinite(v) else None for v in xd],
            "y": [float(v) if math.isfinite(v) else None for v in yd],
            "n_points": int(xd.size),
        }

        if ref_err_lo is not None and ref_err_hi is not None:
            if not barlinecols:
                raise AssertionError(
                    f"Reconciliation errorbar expected vertical barlinecols for {curve_id}, got none"
                )
            segs = barlinecols[0].get_segments()
            if len(segs) != ry.size:
                raise AssertionError(
                    f"Reconciliation errorbar segment count mismatch for {curve_id}: "
                    f"artist_segments={len(segs)} vs ref={ry.size}"
                )
            seg_lo = np.array([float(s[0, 1]) for s in segs], dtype=np.float64) / float(y_scale)
            seg_hi = np.array([float(s[1, 1]) for s in segs], dtype=np.float64) / float(y_scale)
            elo_arr = np.asarray(ref_err_lo, dtype=np.float64)
            ehi_arr = np.asarray(ref_err_hi, dtype=np.float64)
            self._compare_1d(f"{curve_id}.y_lo", seg_lo, ry - elo_arr)
            self._compare_1d(f"{curve_id}.y_hi", seg_hi, ry + ehi_arr)
            rec_entry["y_lo"] = [float(v) if math.isfinite(v) else None for v in seg_lo]
            rec_entry["y_hi"] = [float(v) if math.isfinite(v) else None for v in seg_hi]

        self.curves[curve_id] = rec_entry

    def record_bars(
        self,
        curve_id: str,
        bar_container: Any,
        ref_y: Sequence[float] | np.ndarray,
        *,
        y_scale: float = 1.0,
        ref_bottom: Sequence[float] | np.ndarray | None = None,
        ref_err_lo: Sequence[float] | np.ndarray | None = None,
        ref_err_hi: Sequence[float] | np.ndarray | None = None,
    ) -> None:
        """Read back bar heights (and optional stacked bottoms & errorbar segments) from BarContainer."""
        xs = np.array([float(b.get_x() + 0.5 * b.get_width()) for b in bar_container], dtype=np.float64)
        ys = np.array([float(b.get_height()) / float(y_scale) for b in bar_container], dtype=np.float64)
        ry = np.asarray(ref_y, dtype=np.float64)
        self._compare_1d(f"{curve_id}.y", ys, ry)

        rec_entry: dict[str, Any] = {
            "artist_type": "bars",
            "x": xs.tolist(),
            "y": ys.tolist(),
            "n_points": int(ys.size),
        }
        if ref_bottom is not None:
            bots = np.array([float(b.get_y()) / float(y_scale) for b in bar_container], dtype=np.float64)
            rb = np.asarray(ref_bottom, dtype=np.float64)
            self._compare_1d(f"{curve_id}.bottom", bots, rb)
            rec_entry["bottom"] = bots.tolist()
        if ref_err_lo is not None and ref_err_hi is not None:
            eb_attr = getattr(bar_container, "errorbar", None)
            barlinecols = (
                eb_attr.lines[2]
                if (eb_attr is not None and hasattr(eb_attr, "lines") and len(eb_attr.lines) >= 3)
                else ()
            )
            if not barlinecols:
                raise AssertionError(
                    f"Reconciliation bar errorbar expected vertical barlinecols for {curve_id}, got none"
                )
            segs = barlinecols[0].get_segments()
            if len(segs) != ry.size:
                raise AssertionError(
                    f"Reconciliation bar errorbar segment count mismatch for {curve_id}: "
                    f"artist_segments={len(segs)} vs ref={ry.size}"
                )
            seg_lo = np.array([float(s[0, 1]) for s in segs], dtype=np.float64) / float(y_scale)
            seg_hi = np.array([float(s[1, 1]) for s in segs], dtype=np.float64) / float(y_scale)
            elo_arr = np.asarray(ref_err_lo, dtype=np.float64)
            ehi_arr = np.asarray(ref_err_hi, dtype=np.float64)
            base_y = np.asarray(ref_bottom, dtype=np.float64) + ry if ref_bottom is not None else ry
            self._compare_1d(f"{curve_id}.y_lo", seg_lo, base_y - elo_arr)
            self._compare_1d(f"{curve_id}.y_hi", seg_hi, base_y + ehi_arr)
            rec_entry["y_lo"] = [float(v) if math.isfinite(v) else None for v in seg_lo]
            rec_entry["y_hi"] = [float(v) if math.isfinite(v) else None for v in seg_hi]
        self.curves[curve_id] = rec_entry


def _save_fig(
    fig: plt.Figure,
    out_dir: Path,
    pdf_report: PdfPages,
    fig_id: str,
    title: str,
    reference: str,
    idx_rows: list[dict[str, Any]],
    tracker: ReconciliationTracker,
) -> None:
    png_p = out_dir / f"{fig_id}.png"
    pdf_p = out_dir / f"{fig_id}.pdf"
    fig.savefig(png_p, dpi=300, bbox_inches="tight", facecolor="white")
    fig.savefig(pdf_p, bbox_inches="tight", facecolor="white")
    pdf_report.savefig(fig, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    idx_rows.append(
        {
            "fig_id": fig_id,
            "title": title,
            "reference": reference,
            "png": str(png_p),
            "pdf": str(pdf_p),
            "n_curves_reconciled": len(tracker.curves),
            "points_checked": int(tracker.n_checked),
            "reconciliation_points_checked": int(tracker.n_checked),
            "max_rel_diff": float(tracker.max_rel_diff),
            "reconciliation_max_rel_diff": float(tracker.max_rel_diff),
        }
    )


# ---------------------------------------------------------------------------
# Structured Extractors for `charge_misid_summary.json`
# ---------------------------------------------------------------------------


def _get_selection_node(
    summary: Mapping[str, Any],
    cfg_key: str,
    stage_name: str = PRIMARY_STAGE,
    sel_name: str = PRIMARY_SELECTION,
    *,
    is_companion: bool = False,
) -> Mapping[str, Any]:
    root = (
        summary.get("companion_arms", {}).get("arms", {})
        if is_companion
        else summary.get("configs", {})
    )
    if not isinstance(root, Mapping):
        return {}
    cfg_node = root.get(cfg_key, {})
    if not isinstance(cfg_node, Mapping):
        return {}
    st_node = cfg_node.get("stages", {}).get(stage_name, {})
    if not isinstance(st_node, Mapping):
        return {}
    sel_node = st_node.get("selections", {}).get(sel_name, {})
    return sel_node if isinstance(sel_node, Mapping) else {}


def _extract_rate_and_ci(
    rec: Mapping[str, Any] | None,
    *,
    subkey: str | None = None,
) -> dict[str, Any] | None:
    """Extract canonical `{denom, k_misid, rate, ci_lo, ci_hi, err_lo, err_hi, ul95}` from a stratum."""
    if not isinstance(rec, Mapping):
        return None
    node = rec.get(subkey) if subkey is not None else rec
    if not isinstance(node, Mapping):
        return None
    denom = _safe_int(node.get("denom"), 0)
    k_misid = _safe_int(node.get("k_misid"), 0)
    if denom <= 0:
        return None
    rate = _safe_float(node.get("rate"))
    if rate is None:
        return None
    ci_pair = node.get("ci95_cp")
    ci_lo = _safe_float(ci_pair[0]) if isinstance(ci_pair, (list, tuple)) and len(ci_pair) == 2 else None
    ci_hi = _safe_float(ci_pair[1]) if isinstance(ci_pair, (list, tuple)) and len(ci_pair) == 2 else None
    ul95 = _safe_float(node.get("ul95_onesided"))
    if ul95 is None and k_misid == 0:
        ul95 = _onesided_ul95_zero(denom)
    err_lo = max(0.0, rate - ci_lo) if ci_lo is not None else 0.0
    err_hi = max(0.0, ci_hi - rate) if ci_hi is not None else 0.0
    return {
        "denom": denom,
        "k_misid": k_misid,
        "rate": rate,
        "ci_lo": ci_lo,
        "ci_hi": ci_hi,
        "err_lo": err_lo,
        "err_hi": err_hi,
        "ul95": ul95,
    }


def _extract_energy_misid_series(
    by_energy: Mapping[str, Any],
    *,
    p_min: float | None = None,
    p_max: float | None = None,
    subkey: str | None = None,
) -> dict[str, Any]:
    """Split a `by_energy` dict into `k > 0` measurement arrays, `k == 0` UL95 arrays, and table rows."""
    pos_pts: list[tuple[float, float, float, float]] = []
    ul_pts: list[tuple[float, float]] = []
    rows: list[dict[str, Any]] = []
    total_denom = 0
    total_k = 0

    for ek, rec in sorted(by_energy.items(), key=lambda kv: float(kv[0])):
        if not isinstance(rec, Mapping):
            continue
        p = _safe_float(rec.get("beam_p_GeV"))
        if p is None:
            p = _safe_float(ek)
        if p is None:
            continue
        if p_min is not None and p < p_min - 1.0e-9:
            continue
        if p_max is not None and p > p_max + 1.0e-9:
            continue
        parsed = _extract_rate_and_ci(rec, subkey=subkey)
        if parsed is None:
            continue
        total_denom += parsed["denom"]
        total_k += parsed["k_misid"]
        is_ul = parsed["k_misid"] == 0
        rows.append(
            {
                "beam_p_GeV": float(p),
                "denom": parsed["denom"],
                "k_misid": parsed["k_misid"],
                "rate": parsed["rate"],
                "ci95_cp": [parsed["ci_lo"], parsed["ci_hi"]],
                "ul95_onesided": parsed["ul95"],
                "is_upper_limit": is_ul,
            }
        )
        if parsed["k_misid"] > 0 and parsed["rate"] > 0.0:
            # Guard positive lower bound for log-y: exact Clopper-Pearson ci_lo > 0 whenever k > 0
            err_lo_eff = parsed["err_lo"]
            if parsed["rate"] - err_lo_eff <= 0.0:
                err_lo_eff = parsed["rate"] * 0.5
            pos_pts.append((float(p), parsed["rate"], err_lo_eff, parsed["err_hi"]))
        elif parsed["k_misid"] == 0 and parsed["ul95"] is not None and parsed["ul95"] > 0.0:
            ul_pts.append((float(p), parsed["ul95"]))

    if pos_pts:
        arr_p = np.asarray(pos_pts, dtype=np.float64)
        px, py, elo, ehi = arr_p[:, 0], arr_p[:, 1], arr_p[:, 2], arr_p[:, 3]
    else:
        empty = np.array([], dtype=np.float64)
        px = py = elo = ehi = empty

    if ul_pts:
        arr_u = np.asarray(ul_pts, dtype=np.float64)
        ux, uy = arr_u[:, 0], arr_u[:, 1]
    else:
        empty = np.array([], dtype=np.float64)
        ux = uy = empty

    return {
        "px": px,
        "py": py,
        "elo": elo,
        "ehi": ehi,
        "ux": ux,
        "uy": uy,
        "total_denom": total_denom,
        "total_k": total_k,
        "rows": rows,
    }


def _plot_misid_curve_with_ul(
    ax: plt.Axes,
    tracker: ReconciliationTracker,
    curve_prefix: str,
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
    ul_arrow_frac: float = 0.36,
    show_ul: bool = True,
    alpha: float = 1.0,
    capsize: float = 2.4,
) -> tuple[float, float]:
    """Plot exact unclamped Clopper-Pearson `k > 0` errorbars and `k == 0` downward 95% CL UL arrows."""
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
        yerr_lists = [(elo * 100.0).tolist(), (ehi * 100.0).tolist()]
        eb = ax.errorbar(
            px * float(x_scale_pos),
            py * 100.0,
            yerr=yerr_lists,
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
            f"{curve_prefix}_pos",
            eb,
            px,
            py,
            ref_err_lo=elo,
            ref_err_hi=ehi,
            x_scale=x_scale_pos,
            y_scale=100.0,
        )
        used_label = True
        y_lo_seen = min(y_lo_seen, float(np.min(py * 100.0)))
        y_hi_seen = max(y_hi_seen, float(np.max((py + ehi) * 100.0)))

    if show_ul and ux.size > 0:
        arrow_len = uy * float(ul_arrow_frac)
        eb_ul = ax.errorbar(
            ux * float(x_scale_ul),
            uy * 100.0,
            yerr=arrow_len * 100.0,
            uplims=True,
            fmt="_",
            color=color,
            ecolor=color,
            ms=5.2,
            mew=1.35,
            elinewidth=1.15,
            capsize=3.0,
            alpha=min(0.92, alpha),
            zorder=max(2, zorder - 1),
            label=(None if used_label else label),
        )
        tracker.record_line(
            f"{curve_prefix}_ul95",
            eb_ul,
            ux,
            uy,
            ref_err_lo=arrow_len,
            ref_err_hi=np.zeros_like(arrow_len),
            x_scale=x_scale_ul,
            y_scale=100.0,
        )
        y_lo_seen = min(y_lo_seen, float(np.min((uy - arrow_len) * 100.0)))
        y_hi_seen = max(y_hi_seen, float(np.max(uy * 100.0)))

    return y_lo_seen, y_hi_seen


# ---------------------------------------------------------------------------
# Figure 1: 2-Panel Stacked 4-Config Charge Mis-ID Hero Deliverable
# ---------------------------------------------------------------------------


def plot_fig01_charge_misid_4config_hero(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    bin_counts_out: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, (ax_a, ax_b) = plt.subplots(
        2,
        1,
        figsize=(10.5, 8.8),
        sharex=True,
        gridspec_kw={"height_ratios": [0.62, 0.38], "hspace": 0.08},
    )

    # ---- Panel A: 4 Empirical Curves + 2 CRLB Gaussian Curves (10-5000 GeV) ----
    y_min_a = 1.0e-2
    y_max_a = 60.0

    # Subtle 1% and 10% horizontal reference guides (labels on left in open whitespace)
    for guide_pct, g_lbl in ((1.0, "1%"), (10.0, "10%")):
        ax_a.axhline(guide_pct, color="#64748b", ls="--", lw=0.95, alpha=0.65, zorder=1)
        ax_a.text(
            10.2,
            guide_pct * 1.12,
            g_lbl,
            ha="left",
            va="bottom",
            fontsize=7.6,
            color="#475569",
            weight="bold",
        )

    hero_rates_table: dict[str, Any] = {}
    first_pass_lo = y_min_a
    first_pass_hi = y_max_a
    emp_series_by_cfg: dict[str, dict[str, Any]] = {}
    for spec in CONFIG_SPECS:
        ckey = spec["key"]
        sel_node = _get_selection_node(summary, ckey, PRIMARY_STAGE, PRIMARY_SELECTION)
        ser = _extract_energy_misid_series(sel_node.get("by_energy", {}))
        emp_series_by_cfg[ckey] = ser
        hero_rates_table[ckey] = ser["rows"]

    # Determine safe y-bounds before filtering theory curves so curves enter cleanly at the bottom spine
    for ser in emp_series_by_cfg.values():
        if ser["py"].size > 0:
            first_pass_lo = min(first_pass_lo, float(np.min(ser["py"] * 100.0)) * 0.65)
            first_pass_hi = max(first_pass_hi, float(np.max((ser["py"] + ser["ehi"]) * 100.0)) * 1.45)
        if ser["uy"].size > 0:
            first_pass_lo = min(first_pass_lo, float(np.min(ser["uy"] * 100.0)) * 0.45)
            first_pass_hi = max(first_pass_hi, float(np.max(ser["uy"] * 100.0)) * 1.45)

    y_min_a = min(1.0e-2, first_pass_lo)
    y_max_a = max(60.0, first_pass_hi)

    # 2 Theoretical Gaussian-CRLB reference curves (40-pt dense grid)
    crlb_40 = summary.get("theory_benchmarks", {}).get("crlb_grid_40pt", {})
    p_grid_raw = crlb_40.get("p_grid_GeV") or []
    theory_table: dict[str, Any] = {"p_grid_GeV": list(p_grid_raw)}
    below_floor_crlb_proxies: list[tuple[Any, str]] = []

    for t_key, c_id, t_lbl, t_col, t_ls in (
        ("3st", "fig01a_crlb_3st_l2b_gauss", "3ST CRLB Gauss (L2b-width)", COLOR_CRLB_3ST, "--"),
        ("4st_pb", "fig01a_crlb_4st_l2b_gauss", "4ST CRLB Gauss (L2b-width)", COLOR_CRLB_4ST, "-"),
    ):
        y_raw = crlb_40.get(t_key, {}).get("p_l2b_gauss") or []
        theory_table[f"{t_key}_p_l2b_gauss"] = list(y_raw)
        if len(p_grid_raw) > 1 and len(p_grid_raw) == len(y_raw):
            px_t = np.asarray([float(v) if v is not None else np.nan for v in p_grid_raw], dtype=np.float64)
            py_t = np.asarray([float(v) if v is not None else np.nan for v in y_raw], dtype=np.float64)
            vis = np.isfinite(px_t) & np.isfinite(py_t) & (py_t * 100.0 >= y_min_a)
            n_vis = int(np.sum(vis))
            if n_vis >= 2:
                px_v = px_t[vis]
                py_v = py_t[vis]
                ln = ax_a.plot(
                    px_v,
                    py_v * 100.0,
                    color=t_col,
                    ls=t_ls,
                    lw=2.0,
                    zorder=4,
                    label=t_lbl,
                )
                tracker.record_line(c_id, ln, px_v, py_v, y_scale=100.0)
                y_max_a = max(y_max_a, float(np.max(py_v * 100.0)) * 1.35)
            elif n_vis == 1:
                px_v = px_t[vis]
                py_v = py_t[vis]
                ln = ax_a.plot(
                    px_v,
                    py_v * 100.0,
                    color=t_col,
                    ls=t_ls,
                    marker="D",
                    ms=4.5,
                    lw=2.0,
                    zorder=4,
                    label=t_lbl,
                )
                tracker.record_line(c_id, ln, px_v, py_v, y_scale=100.0)
                y_max_a = max(y_max_a, float(np.max(py_v * 100.0)) * 1.35)
            elif np.any(np.isfinite(py_t)):
                proxy = Line2D([], [], color=t_col, ls=t_ls, lw=2.0)
                below_floor_crlb_proxies.append((proxy, f"{t_lbl} (< {y_min_a:g}%)"))

    # 4 Empirical configurations
    for spec in CONFIG_SPECS:
        ckey = spec["key"]
        ser = emp_series_by_cfg[ckey]
        lo_s, hi_s = _plot_misid_curve_with_ul(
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
        )
        if math.isfinite(lo_s):
            y_min_a = min(y_min_a, lo_s * 0.72)
        if hi_s > 0.0:
            y_max_a = max(y_max_a, hi_s * 1.35)

    ax_a.set_yscale("log")
    ax_a.set_ylim(y_min_a, y_max_a)
    ax_a.set_ylabel(Y_LABEL_MISID)
    ax_a.set_title(
        "Stage 15 Charge Mis-ID Rate Across All 4 FASERNU-04 Configurations (10–5000 GeV)\n"
        r"Full-Station Good95 (3ST: S1&S2&S3, 4ST: IFT&S1&S2&S3), Post-Refit KF1, Exact Clopper–Pearson 95% CIs",
        pad=9,
    )
    ax_a.grid(True, which="major", alpha=0.26)
    ax_a.grid(True, which="minor", alpha=0.10)

    # Compact 2-column legend in upper-left with explicit UL arrow proxy and any sub-floor CRLB note
    handles_a, labels_a = ax_a.get_legend_handles_labels()
    for proxy_h, proxy_lbl in below_floor_crlb_proxies:
        handles_a.append(proxy_h)
        labels_a.append(proxy_lbl)
    if handles_a:
        ul_proxy = Line2D(
            [], [], color=COLOR_GRAY, marker=r"$\downarrow$", linestyle="None", markersize=7.5, mew=0.6
        )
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
            fontsize=7.1,
            columnspacing=1.0,
            handletextpad=0.5,
        )

    _stamp(
        ax_a,
        use_fms,
        status="Simulation Internal",
        desc="Full-Station Good95, Frame F",
        loc="lower left",
        fontsize=7.8,
    )

    # ---- Panel B: Paired Suppression & Cross-Topology Gain Factors (10-5000 GeV) ----
    ax_b.axhline(1.0, color=COLOR_DARK_SLATE, ls="--", lw=1.2, zorder=2)
    ax_b.text(
        10.2,
        1.07,
        "Parity (1.0)",
        ha="left",
        va="bottom",
        fontsize=7.5,
        color=COLOR_DARK_SLATE,
        weight="bold",
    )

    def _extract_ratio_and_lb(
        by_e: Mapping[str, Any],
        *,
        mode: str,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[dict[str, Any]]]:
        """Extract exact finite ratios and conservative Bonferroni >=95% CL lower bounds where k_den == 0.

        For `k_den == 0, k_num > 0`, computes `ci95_cp_num[0] / ci95_cp_den[1]` using the two-sided
        95% Clopper-Pearson intervals (each a 97.5% one-sided bound -> guaranteed >= 95% CL by
        Bonferroni union bound for any pairing correlation or independent comparison).
        """
        fin_pts: list[tuple[float, float]] = []
        lb_pts: list[tuple[float, float]] = []
        rows_out: list[dict[str, Any]] = []

        for ek, rec in sorted(by_e.items(), key=lambda kv: float(kv[0])):
            if not isinstance(rec, Mapping):
                continue
            p = _safe_float(rec.get("beam_p_GeV"))
            if p is None:
                p = _safe_float(ek)
            if p is None:
                continue

            if mode == "paired_unrot_over_rot":
                n_pair = _safe_int(rec.get("n_paired"), 0)
                k_rot = _safe_int(rec.get("n_rot_flip_unrot_ok"), 0) + _safe_int(rec.get("n_both_flip"), 0)
                k_unrot = _safe_int(rec.get("n_rot_ok_unrot_flip"), 0) + _safe_int(rec.get("n_both_flip"), 0)
                p_rot = _safe_float(rec.get("p_rot"))
                p_unrot = _safe_float(rec.get("p_unrot"))
                rat = _safe_float(rec.get("unrot_over_rot"))
                lb95: float | None = None
                if rat is not None and rat > 0.0:
                    fin_pts.append((float(p), rat))
                elif k_rot == 0 and k_unrot > 0 and n_pair > 0:
                    ci_num = rec.get("ci95_cp_unrot")
                    ci_den = rec.get("ci95_cp_rot")
                    lo_num = (
                        _safe_float(ci_num[0])
                        if isinstance(ci_num, (list, tuple)) and len(ci_num) == 2
                        else None
                    )
                    hi_den = (
                        _safe_float(ci_den[1])
                        if isinstance(ci_den, (list, tuple)) and len(ci_den) == 2
                        else None
                    )
                    if hi_den is None or hi_den <= 0.0:
                        hi_den = _twosided_cp95_hi_zero(n_pair)
                    if lo_num is not None and lo_num > 0.0 and hi_den is not None and hi_den > 0.0:
                        lb95 = float(lo_num / hi_den)
                        lb_pts.append((float(p), lb95))
                rows_out.append(
                    {
                        "beam_p_GeV": float(p),
                        "n_paired": n_pair,
                        "k_rot": k_rot,
                        "k_unrot": k_unrot,
                        "p_rot": p_rot,
                        "p_unrot": p_unrot,
                        "ratio": rat,
                        "ratio_lb95_bonferroni_ci_lo_over_ci_hi": lb95,
                        "lb95_method": "bonferroni_cp95_lo_over_cp95_hi",
                        "mcnemar_exact_p": _safe_float(rec.get("mcnemar_exact_p")),
                    }
                )
            elif mode == "cross_3st_over_4st":
                d3 = _safe_int(rec.get("denom_3st"), 0)
                k3 = _safe_int(rec.get("k_3st"), 0)
                d4 = _safe_int(rec.get("denom_4st"), 0)
                k4 = _safe_int(rec.get("k_4st"), 0)
                r3 = _safe_float(rec.get("rate_3st"))
                r4 = _safe_float(rec.get("rate_4st"))
                rat = _safe_float(rec.get("3st_over_4st"))
                lb95 = None
                if rat is not None and rat > 0.0:
                    fin_pts.append((float(p), rat))
                elif k4 == 0 and k3 > 0 and d4 > 0:
                    ci_num = rec.get("ci95_cp_3st")
                    ci_den = rec.get("ci95_cp_4st")
                    lo_num = (
                        _safe_float(ci_num[0])
                        if isinstance(ci_num, (list, tuple)) and len(ci_num) == 2
                        else None
                    )
                    hi_den = (
                        _safe_float(ci_den[1])
                        if isinstance(ci_den, (list, tuple)) and len(ci_den) == 2
                        else None
                    )
                    if hi_den is None or hi_den <= 0.0:
                        hi_den = _twosided_cp95_hi_zero(d4)
                    if lo_num is not None and lo_num > 0.0 and hi_den is not None and hi_den > 0.0:
                        lb95 = float(lo_num / hi_den)
                        lb_pts.append((float(p), lb95))
                rows_out.append(
                    {
                        "beam_p_GeV": float(p),
                        "denom_3st": d3,
                        "k_3st": k3,
                        "rate_3st": r3,
                        "denom_4st": d4,
                        "k_4st": k4,
                        "rate_4st": r4,
                        "ratio": rat,
                        "ratio_lb95_bonferroni_ci_lo_over_ci_hi": lb95,
                        "lb95_method": "bonferroni_cp95_lo_over_cp95_hi",
                        "fisher_exact_p": _safe_float(rec.get("fisher_exact_p")),
                    }
                )

        if fin_pts:
            af = np.asarray(fin_pts, dtype=np.float64)
            fx, fy = af[:, 0], af[:, 1]
        else:
            fx = fy = np.array([], dtype=np.float64)
        if lb_pts:
            al = np.asarray(lb_pts, dtype=np.float64)
            lx, ly = al[:, 0], al[:, 1]
        else:
            lx = ly = np.array([], dtype=np.float64)
        return fx, fy, lx, ly, rows_out

    paired_3 = (
        summary.get("paired_comparisons", {})
        .get("3st_rot_vs_unrot", {})
        .get("stages", {})
        .get(PRIMARY_STAGE, {})
        .get("selections", {})
        .get(PRIMARY_SELECTION, {})
        .get("by_energy", {})
    )
    paired_4 = (
        summary.get("paired_comparisons", {})
        .get("4st_rot_vs_unrot", {})
        .get("stages", {})
        .get(PRIMARY_STAGE, {})
        .get("selections", {})
        .get(PRIMARY_SELECTION, {})
        .get("by_energy", {})
    )
    cross_34 = (
        summary.get("cross_topology", {})
        .get("3st_rot_vs_4st_rot", {})
        .get("stages", {})
        .get(PRIMARY_STAGE, {})
        .get("selections", {})
        .get(PRIMARY_SELECTION, {})
        .get("by_energy", {})
    )

    ratio_specs = (
        (
            "3st_unrot_over_rot",
            paired_3,
            "paired_unrot_over_rot",
            "Paired 3ST Unrot / 3ST Rot (Rotation Suppression)",
            CONFIG_SPEC_BY_KEY["3st_rot"]["color"],
            "o",
            "-",
            0.97,
        ),
        (
            "4st_unrot_over_rot",
            paired_4,
            "paired_unrot_over_rot",
            "Paired 4ST Unrot / 4ST Rot (Rotation Suppression)",
            CONFIG_SPEC_BY_KEY["4st_rot"]["color"],
            "s",
            "-",
            1.00,
        ),
        (
            "3st_rot_over_4st_rot",
            cross_34,
            "cross_3st_over_4st",
            "Cross-Topology 3ST Rot / 4ST Rot (4ST Gain)",
            COLOR_CRLB_4ST,
            "D",
            "--",
            1.03,
        ),
    )

    y_min_b = 0.55
    y_max_b = 12.0
    any_lb = False
    ratios_table: dict[str, Any] = {}

    for rkey, src_e, mode, lbl, col, mk, ls, lb_x_scale in ratio_specs:
        fx, fy, lx, ly, rows_r = _extract_ratio_and_lb(src_e, mode=mode)
        ratios_table[rkey] = rows_r
        used_lbl = False
        if fx.size > 0:
            ln = ax_b.plot(
                fx,
                fy,
                color=col,
                marker=mk,
                ls=ls,
                mfc=col,
                mew=1.1,
                ms=5.4,
                lw=1.75,
                zorder=6,
                label=lbl,
            )
            tracker.record_line(f"fig01b_{rkey}", ln, fx, fy)
            used_lbl = True
            y_min_b = min(y_min_b, float(np.min(fy)) * 0.65)
            y_max_b = max(y_max_b, float(np.max(fy)) * 1.9)

        if lx.size > 0:
            any_lb = True
            arrow_up = ly * 0.55
            eb_lb = ax_b.errorbar(
                lx * lb_x_scale,
                ly,
                yerr=arrow_up,
                lolims=True,
                fmt="_",
                color=col,
                ecolor=col,
                ms=5.5,
                mew=1.4,
                elinewidth=1.25,
                capsize=3.0,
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
                x_scale=lb_x_scale,
            )
            y_min_b = min(y_min_b, float(np.min(ly)) * 0.65)
            y_max_b = max(y_max_b, float(np.max(ly + arrow_up)) * 1.6)

    ax_b.set_yscale("log")
    ax_b.set_ylim(max(1.0e-4, y_min_b), y_max_b)
    ax_b.yaxis.set_major_formatter(LogFormatterMathtext())
    _format_log_p_axis(ax_b, (8.5, 6200.0), ticks=LOG_P_TICKS_FULL)
    ax_b.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV] (FASER Physical Frame F)")
    ax_b.set_ylabel("Suppression / Gain Factor\n" r"($P_{\mathrm{num}} / P_{\mathrm{den}}$)")
    ax_b.grid(True, which="major", alpha=0.26)
    ax_b.grid(True, which="minor", alpha=0.10)

    handles_b, labels_b = ax_b.get_legend_handles_labels()
    if handles_b:
        if any_lb:
            lb_proxy = Line2D(
                [], [], color=COLOR_GRAY, marker=r"$\uparrow$", linestyle="None", markersize=7.5, mew=0.6
            )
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
            ncol=2 if len(handles_b) > 3 else 1,
            fontsize=7.3,
        )

    fig.align_ylabels([ax_a, ax_b])
    plotted_tables[FIG01_ID] = tracker.curves
    bin_counts_out["hero_4config_rates"] = hero_rates_table
    bin_counts_out["theory_crlb_40pt"] = theory_table
    bin_counts_out["suppression_and_gain_ratios"] = ratios_table

    _save_fig(
        fig,
        out_dir,
        pdf_report,
        FIG01_ID,
        "Stage 15 4-Configuration Charge Mis-ID Rate (10-5000 GeV) & Suppression/Gain Factors",
        "Stage 15 Charge Mis-ID Suite Fig 1",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 2: 4-Panel Deep Physics Diagnostics
# ---------------------------------------------------------------------------


def plot_fig02_charge_misid_diagnostics(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    bin_counts_out: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, ((ax_a, ax_b), (ax_c, ax_d)) = plt.subplots(
        2,
        2,
        figsize=(13.5, 9.6),
        gridspec_kw={"wspace": 0.27, "hspace": 0.34},
    )

    # =========================================================================
    # Panel (a): Pre-Refit CKF vs Post-Refit KF1 (100-5000 GeV, all 4 configs)
    # =========================================================================
    y_min_a = 1.0e-2
    y_max_a = 150.0
    stage_comp_table: dict[str, Any] = {}
    stage_series_cache: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}

    for spec in CONFIG_SPECS:
        ckey = spec["key"]
        post_node = _get_selection_node(summary, ckey, PRIMARY_STAGE, PRIMARY_SELECTION)
        pre_node = _get_selection_node(summary, ckey, PRE_REFIT_STAGE, PRIMARY_SELECTION)
        ser_post = _extract_energy_misid_series(post_node.get("by_energy", {}), p_min=100.0, p_max=5000.0)
        ser_pre = _extract_energy_misid_series(pre_node.get("by_energy", {}), p_min=100.0, p_max=5000.0)
        stage_series_cache[ckey] = (ser_post, ser_pre)
        stage_comp_table[ckey] = {
            "post_refit_ckf1": ser_post["rows"],
            "pre_refit_ckf": ser_pre["rows"],
        }
        for ser in (ser_post, ser_pre):
            if ser["py"].size > 0:
                y_min_a = min(y_min_a, float(np.min(ser["py"] * 100.0)) * 0.65)
                y_max_a = max(y_max_a, float(np.max((ser["py"] + ser["ehi"]) * 100.0)) * 2.8)
        if ser_post["uy"].size > 0:
            y_min_a = min(y_min_a, float(np.min(ser_post["uy"] * 100.0)) * 0.45)

    for spec in CONFIG_SPECS:
        ckey = spec["key"]
        ser_post, ser_pre = stage_series_cache[ckey]
        lo1, hi1 = _plot_misid_curve_with_ul(
            ax_a,
            tracker,
            f"fig02a_{ckey}_post",
            ser_post,
            color=spec["color"],
            marker=spec["marker"],
            ls="-",
            mfc=spec["color"],
            ms=5.1,
            lw=1.70,
            zorder=7,
            label=f"{spec['short']} Post-KF1",
            x_scale_pos=1.0,
            x_scale_ul=spec["ul_x_scale"],
        )
        lo2, hi2 = _plot_misid_curve_with_ul(
            ax_a,
            tracker,
            f"fig02a_{ckey}_pre",
            ser_pre,
            color=spec["color"],
            marker=spec["marker"],
            ls="--",
            mfc="white",
            ms=4.9,
            lw=1.35,
            zorder=5,
            label=f"{spec['short']} Pre-CKF",
            x_scale_pos=1.025,
            x_scale_ul=spec["ul_x_scale"] * 1.02,
            show_ul=(ser_pre["px"].size == 0),
            alpha=0.88,
            capsize=1.8,
        )
        for lv in (lo1, lo2):
            if math.isfinite(lv):
                y_min_a = min(y_min_a, lv * 0.72)
        for hv in (hi1, hi2):
            if hv > 0.0:
                y_max_a = max(y_max_a, hv * 2.8)

    ax_a.axhline(1.0, color="#64748b", ls=":", lw=0.9, alpha=0.65, zorder=1)
    ax_a.axhline(10.0, color="#64748b", ls=":", lw=0.9, alpha=0.65, zorder=1)
    ax_a.set_yscale("log")
    ax_a.set_ylim(y_min_a, y_max_a)
    _format_log_p_axis(ax_a, (88.0, 6200.0), ticks=LOG_P_TICKS_100)
    ax_a.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV]")
    ax_a.set_ylabel(Y_LABEL_MISID)
    ax_a.set_title("(a) Pre-Refit CKF vs Post-Refit KF1 (Full-Station Good95)")
    ax_a.grid(True, which="major", alpha=0.25)
    ax_a.grid(True, which="minor", alpha=0.09)
    _safe_legend(
        ax_a,
        frameon=True,
        facecolor="white",
        framealpha=0.94,
        edgecolor="#cbd5e1",
        loc="upper left",
        ncol=2,
        fontsize=6.6,
        columnspacing=0.9,
        handletextpad=0.45,
    )

    # =========================================================================
    # Panel (b): Selection Sensitivity & mu+/mu- Charge Symmetry (300-5000 GeV)
    # =========================================================================
    y_min_b = 1.0e-2
    y_max_b = 60.0
    sel_sym_table: dict[str, Any] = {}
    asym_lines: list[str] = []

    sel_cache: dict[tuple[str, str], dict[str, Any]] = {}
    for ckey in ("3st_rot", "4st_rot"):
        for sel_name in ("full_station_good95", "inclusive_good95", "all_reconstructed"):
            snode = _get_selection_node(summary, ckey, PRIMARY_STAGE, sel_name)
            ser = _extract_energy_misid_series(snode.get("by_energy", {}), p_min=300.0, p_max=5000.0)
            sel_cache[(ckey, sel_name)] = ser
            if ser["py"].size > 0:
                y_min_b = min(y_min_b, float(np.min(ser["py"] * 100.0)) * 0.65)
                y_max_b = max(y_max_b, float(np.max((ser["py"] + ser["ehi"]) * 100.0)) * 1.45)
            if sel_name == "full_station_good95" and ser["uy"].size > 0:
                y_min_b = min(y_min_b, float(np.min(ser["uy"] * 100.0)) * 0.45)

    for ckey, base_col, mk_base in (
        ("3st_rot", CONFIG_SPEC_BY_KEY["3st_rot"]["color"], "o"),
        ("4st_rot", CONFIG_SPEC_BY_KEY["4st_rot"]["color"], "s"),
    ):
        short = CONFIG_SPEC_BY_KEY[ckey]["short"]
        sel_sym_table[ckey] = {"selections": {}, "charge_split": {}, "pooled_high_p_asymmetry": {}}

        for sel_name, sel_lbl, ls, mfc, mk, x_sc, lw, zord in (
            ("full_station_good95", "Full-St G95", "-", base_col, mk_base, 1.0, 1.75, 7),
            ("inclusive_good95", "Incl. G95", "--", "white", mk_base, 1.02, 1.35, 6),
            ("all_reconstructed", "All Reco", ":", "white", "D", 0.98, 1.45, 5),
        ):
            ser = sel_cache[(ckey, sel_name)]
            sel_sym_table[ckey]["selections"][sel_name] = ser["rows"]
            lo_v, hi_v = _plot_misid_curve_with_ul(
                ax_b,
                tracker,
                f"fig02b_{ckey}_{sel_name}",
                ser,
                color=base_col,
                marker=mk,
                ls=ls,
                mfc=mfc,
                ms=4.7 if mk == "D" else 5.0,
                lw=lw,
                zorder=zord,
                label=f"{short} {sel_lbl}",
                x_scale_pos=x_sc,
                x_scale_ul=x_sc,
                show_ul=(sel_name == "full_station_good95"),
                capsize=1.9,
            )
            if math.isfinite(lo_v):
                y_min_b = min(y_min_b, lo_v * 0.72)
            if hi_v > 0.0:
                y_max_b = max(y_max_b, hi_v * 1.45)

        # Charge split mu+ vs mu- on Full-Station Good95
        full_node = _get_selection_node(summary, ckey, PRIMARY_STAGE, PRIMARY_SELECTION)
        for ch_key, ch_lbl, ch_mk, ch_xsc in (
            ("mup", r"$\mu^+$", "^", 0.945),
            ("mum", r"$\mu^-$", "v", 1.055),
        ):
            ser_ch = _extract_energy_misid_series(
                full_node.get("by_energy", {}),
                p_min=300.0,
                p_max=5000.0,
                subkey=ch_key,
            )
            sel_sym_table[ckey]["charge_split"][ch_key] = ser_ch["rows"]
            if ser_ch["px"].size > 0:
                ln_ch = ax_b.plot(
                    ser_ch["px"] * ch_xsc,
                    ser_ch["py"] * 100.0,
                    color=base_col,
                    marker=ch_mk,
                    ls="None",
                    mfc=("white" if ch_key == "mum" else base_col),
                    mec=base_col,
                    mew=1.1,
                    ms=4.4,
                    alpha=0.88,
                    zorder=8,
                    label=f"{short} {ch_lbl}",
                )
                tracker.record_line(
                    f"fig02b_{ckey}_{ch_key}",
                    ln_ch,
                    ser_ch["px"],
                    ser_ch["py"],
                    x_scale=ch_xsc,
                    y_scale=100.0,
                )
                y_min_b = min(y_min_b, float(np.min(ser_ch["py"] * 100.0)) * 0.72)
                y_max_b = max(y_max_b, float(np.max(ser_ch["py"] * 100.0)) * 1.45)

        pooled_hp = full_node.get("pooled", {}).get("high_p_1000_5000", {})
        if isinstance(pooled_hp, Mapping):
            r_p = _safe_float(pooled_hp.get("mup", {}).get("rate"))
            r_m = _safe_float(pooled_hp.get("mum", {}).get("rate"))
            fp = _safe_float(pooled_hp.get("charge_asymmetry", {}).get("fisher_exact_p"))
            sel_sym_table[ckey]["pooled_high_p_asymmetry"] = {
                "mup_rate": r_p,
                "mum_rate": r_m,
                "fisher_exact_p": fp,
            }
            if r_p is not None and r_m is not None:
                asym_lines.append(
                    rf"{short}: $\mu^+$ {r_p*100:.2f}% vs $\mu^-$ {r_m*100:.2f}% ($p={_format_pval_short(fp)}$)"
                )

    if asym_lines:
        ax_b.text(
            0.98,
            0.04,
            "1–5 TeV Charge Symmetry (Full-St G95):\n" + "\n".join(asym_lines),
            transform=ax_b.transAxes,
            ha="right",
            va="bottom",
            fontsize=6.9,
            bbox={"boxstyle": "round,pad=0.28", "facecolor": "#f8fafc", "edgecolor": "#cbd5e1", "alpha": 0.94},
            zorder=9,
        )

    ax_b.set_yscale("log")
    ax_b.set_ylim(y_min_b, y_max_b)
    _format_log_p_axis(ax_b, (250.0, 6200.0), ticks=LOG_P_TICKS_300)
    ax_b.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV]")
    ax_b.set_ylabel(Y_LABEL_MISID)
    ax_b.set_title(r"(b) Selection Sensitivity & $\mu^+/\mu^-$ Charge Symmetry ($300$–$5000$ GeV)")
    ax_b.grid(True, which="major", alpha=0.25)
    ax_b.grid(True, which="minor", alpha=0.09)
    _safe_legend(
        ax_b,
        frameon=True,
        facecolor="white",
        framealpha=0.94,
        edgecolor="#cbd5e1",
        loc="upper left",
        ncol=2,
        fontsize=6.4,
        columnspacing=0.85,
        handletextpad=0.45,
    )

    # =========================================================================
    # Panel (c): Empirical vs Curvature-Resolution Gaussian Expectation (300-5000 GeV)
    # =========================================================================
    # Restrict plotted ratios to regimes where P_Gauss >= 1e-5 (> ~4.3 sigma) so
    # machine-underflow Gaussian tails (e.g. 1e-80 -> 1e78 ratio) do not crush the y-axis.
    gauss_min_prob_plot = 1.0e-5
    ax_c.axhline(1.0, color=COLOR_DARK_SLATE, ls="--", lw=1.2, zorder=2)
    ax_c.text(
        265.0,
        1.09,
        "Pure Gaussian Zero-Crossing (1.0)",
        ha="left",
        va="bottom",
        fontsize=7.1,
        color=COLOR_DARK_SLATE,
        weight="bold",
    )

    y_min_c = 0.45
    y_max_c = 15.0
    n_plotted_c = 0
    gauss_excess_table: dict[str, Any] = {
        "plot_min_p_gauss": gauss_min_prob_plot,
        "by_config": {},
        "pull_le_3_summary": {},
    }

    for spec in CONFIG_SPECS:
        ckey = spec["key"]
        by_e = _get_selection_node(summary, ckey, PRIMARY_STAGE, PRIMARY_SELECTION).get("by_energy", {})
        kf_pts: list[tuple[float, float]] = []
        l2b_pts: list[tuple[float, float]] = []
        rows_g: list[dict[str, Any]] = []

        for ek, rec in sorted(by_e.items(), key=lambda kv: float(kv[0])):
            if not isinstance(rec, Mapping):
                continue
            p = _safe_float(rec.get("beam_p_GeV"))
            if p is None:
                p = _safe_float(ek)
            if p is None or p < 300.0 - 1.0e-9 or p > 5000.0 + 1.0e-9:
                continue
            bm = rec.get("benchmarks", {}) if isinstance(rec.get("benchmarks"), Mapping) else {}
            p_kf_g = _safe_float(bm.get("p_kf_gauss"))
            p_l2b_g = _safe_float(bm.get("p_l2b_gauss"))
            r_kf = _safe_float(bm.get("obs_over_kf_gauss"))
            r_l2b = _safe_float(bm.get("obs_over_l2b_gauss"))
            rows_g.append(
                {
                    "beam_p_GeV": float(p),
                    "k_misid": _safe_int(rec.get("k_misid"), 0),
                    "denom": _safe_int(rec.get("denom"), 0),
                    "rate": _safe_float(rec.get("rate")),
                    "p_kf_gauss": p_kf_g,
                    "p_l2b_gauss": p_l2b_g,
                    "obs_over_kf_gauss": r_kf,
                    "obs_over_l2b_gauss": r_l2b,
                }
            )
            if r_kf is not None and r_kf > 0.0 and (p_kf_g is None or p_kf_g >= gauss_min_prob_plot):
                kf_pts.append((float(p), r_kf))
            if r_l2b is not None and r_l2b > 0.0 and (p_l2b_g is None or p_l2b_g >= gauss_min_prob_plot):
                l2b_pts.append((float(p), r_l2b))

        gauss_excess_table["by_config"][ckey] = rows_g

        if kf_pts:
            akf = np.asarray(kf_pts, dtype=np.float64)
            ln_kf = ax_c.plot(
                akf[:, 0],
                akf[:, 1],
                color=spec["color"],
                marker=spec["marker"],
                ls="-" if ckey.endswith("_rot") else ":",
                mfc=spec["mfc"],
                mec=spec["color"],
                mew=1.2,
                ms=5.2,
                lw=1.70,
                zorder=spec["zorder"],
                label=f"{spec['short']}: obs / KF-Gauss",
            )
            tracker.record_line(f"fig02c_{ckey}_obs_over_kf_gauss", ln_kf, akf[:, 0], akf[:, 1])
            n_plotted_c += int(akf.shape[0])
            y_min_c = min(y_min_c, float(np.min(akf[:, 1])) * 0.60)
            y_max_c = max(y_max_c, float(np.max(akf[:, 1])) * 8.5)

        if ckey in ("3st_rot", "4st_rot") and l2b_pts:
            al2 = np.asarray(l2b_pts, dtype=np.float64)
            ln_l2 = ax_c.plot(
                al2[:, 0],
                al2[:, 1],
                color=spec["color"],
                marker=spec["marker"],
                ls="--",
                mfc="white",
                mec=spec["color"],
                mew=1.2,
                ms=4.8,
                lw=1.35,
                alpha=0.88,
                zorder=5,
                label=f"{spec['short']}: obs / L2b-Gauss",
            )
            tracker.record_line(f"fig02c_{ckey}_obs_over_l2b_gauss", ln_l2, al2[:, 0], al2[:, 1])
            n_plotted_c += int(al2.shape[0])
            y_min_c = min(y_min_c, float(np.min(al2[:, 1])) * 0.60)
            y_max_c = max(y_max_c, float(np.max(al2[:, 1])) * 8.5)

    # Pull classification inset from flipped_track_forensics (high_p_1000_5000 fallback all_energies)
    pull_entries: list[tuple[str, str, str]] = []
    forensics_root = summary.get("flipped_track_forensics", {})
    for spec in CONFIG_SPECS:
        ckey = spec["key"]
        f_sel = (
            forensics_root.get(ckey, {})
            .get("stages", {})
            .get(PRIMARY_STAGE, {})
            .get("selections", {})
            .get(PRIMARY_SELECTION, {})
            .get("windows", {})
        )
        win_used = "high_p_1000_5000"
        pc = f_sel.get("high_p_1000_5000", {}).get("flipped", {}).get("pull_classification", {})
        if _safe_int(pc.get("n_pull_valid"), 0) == 0:
            pc_all = f_sel.get("all_energies", {}).get("flipped", {}).get("pull_classification", {})
            if _safe_int(pc_all.get("n_pull_valid"), 0) > 0:
                win_used = "all_energies"
                pc = pc_all
        n_val = _safe_int(pc.get("n_pull_valid"), 0)
        n_le3 = _safe_int(pc.get("n_pull_le_3"), 0)
        frac_le3 = _safe_float(pc.get("frac_pull_le_3"))
        gauss_excess_table["pull_le_3_summary"][ckey] = {
            "window": win_used,
            "n_pull_valid": n_val,
            "n_pull_le_3": n_le3,
            "frac_pull_le_3": frac_le3,
        }
        if n_val > 0 and frac_le3 is not None:
            pull_entries.append((spec["short"], win_used, f"{frac_le3*100:.1f}% ({n_le3}/{n_val})"))
        elif f_sel:
            pull_entries.append((spec["short"], win_used, "0 flips"))

    if pull_entries:
        nonempty_wins = {w for _, w, s in pull_entries if s != "0 flips"}
        if not nonempty_wins or nonempty_wins == {"high_p_1000_5000"}:
            pull_header = r"Flipped Tracks $|{\rm pull}_{q/p}| \leq 3$ (1–5 TeV):"
            pull_lines = [f"{sh}: {val}" for sh, _, val in pull_entries]
        elif nonempty_wins == {"all_energies"}:
            pull_header = r"Flipped Tracks $|{\rm pull}_{q/p}| \leq 3$ (All Energies):"
            pull_lines = [f"{sh}: {val}" for sh, _, val in pull_entries]
        else:
            pull_header = r"Flipped Tracks $|{\rm pull}_{q/p}| \leq 3$:"
            pull_lines = [
                f"{sh}: {val}" + (" [all-p]" if w == "all_energies" and val != "0 flips" else "")
                for sh, w, val in pull_entries
            ]
        ax_c.text(
            0.98,
            0.96,
            pull_header + "\n" + "\n".join(pull_lines),
            transform=ax_c.transAxes,
            ha="right",
            va="top",
            fontsize=6.5,
            bbox={"boxstyle": "round,pad=0.26", "facecolor": "#f8fafc", "edgecolor": "#cbd5e1", "alpha": 0.94},
            zorder=9,
        )

    if n_plotted_c == 0:
        ax_c.text(
            0.50,
            0.56,
            r"No points with $k > 0$ and $P_{\mathrm{Gauss}} \geq 10^{-5}$ ($300$–$5000$ GeV)",
            transform=ax_c.transAxes,
            ha="center",
            va="center",
            fontsize=7.6,
            color="#475569",
            bbox={"boxstyle": "round,pad=0.30", "facecolor": "#f8fafc", "edgecolor": "#cbd5e1", "alpha": 0.94},
            zorder=8,
        )

    ax_c.set_yscale("log")
    ax_c.set_ylim(max(1.0e-4, y_min_c), y_max_c)
    ax_c.yaxis.set_major_formatter(LogFormatterMathtext())
    _format_log_p_axis(ax_c, (250.0, 6200.0), ticks=LOG_P_TICKS_300)
    ax_c.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV]")
    ax_c.set_ylabel(r"Gaussian Excess Ratio $P_{\mathrm{misID}}(\mathrm{obs}) / P_{\mathrm{misID}}(\mathrm{Gauss})$")
    ax_c.set_title(r"(c) Empirical / Gaussian Expectation ($P_{\mathrm{Gauss}} \geq 10^{-5}$, $300$–$5000$ GeV)")
    ax_c.grid(True, which="major", alpha=0.25)
    ax_c.grid(True, which="minor", alpha=0.09)
    _safe_legend(
        ax_c,
        frameon=True,
        facecolor="white",
        framealpha=0.94,
        edgecolor="#cbd5e1",
        loc="upper left",
        ncol=2,
        fontsize=6.3,
        columnspacing=0.75,
        handletextpad=0.40,
    )

    # =========================================================================
    # Panel (d): Radial (Thin Si vs Frame), 3ST Prior Ablation, & MC24 100k p_bins
    # =========================================================================
    # Organized into 3 clearly demarcated categorical zones on log-y with grouped bars (k>0)
    # and downward 95% CL UL arrows (k==0), ALL reconciled via ReconciliationTracker!
    radial_table: dict[str, Any] = {}
    prior_table: dict[str, Any] = {}
    mc24_table: dict[str, Any] = {}

    x_ticks_pos: list[float] = []
    x_ticks_lbl: list[str] = []
    y_min_d = 1.0e-2
    y_max_d = 30.0
    any_ul_d = False

    def _plot_cat_bars_and_ul(
        cid_base: str,
        x_coords: list[float],
        records: list[dict[str, Any] | None],
        *,
        width: float,
        color: str,
        edgecolor: str,
        hatch: str = "",
        alpha: float = 0.88,
        label: str,
    ) -> None:
        nonlocal y_min_d, y_max_d, any_ul_d
        bx: list[float] = []
        by: list[float] = []
        belo: list[float] = []
        behi: list[float] = []
        ux_l: list[float] = []
        uy_l: list[float] = []

        for xc, rec in zip(x_coords, records):
            if rec is None:
                continue
            if rec["k_misid"] > 0 and rec["rate"] > 0.0:
                elo_eff = rec["err_lo"]
                if rec["rate"] - elo_eff <= 0.0:
                    elo_eff = rec["rate"] * 0.5
                bx.append(xc)
                by.append(rec["rate"])
                belo.append(elo_eff)
                behi.append(rec["err_hi"])
            elif rec["k_misid"] == 0 and rec["ul95"] is not None and rec["ul95"] > 0.0:
                ux_l.append(xc)
                uy_l.append(rec["ul95"])

        used_lbl = False
        if bx:
            by_arr = np.asarray(by, dtype=np.float64)
            belo_arr = np.asarray(belo, dtype=np.float64)
            behi_arr = np.asarray(behi, dtype=np.float64)
            yerr_lists = [(belo_arr * 100.0).tolist(), (behi_arr * 100.0).tolist()]
            bars = ax_d.bar(
                bx,
                (by_arr * 100.0).tolist(),
                width=width,
                yerr=yerr_lists,
                color=color,
                edgecolor=edgecolor,
                hatch=hatch,
                linewidth=0.85,
                alpha=alpha,
                capsize=2.2,
                error_kw={"elinewidth": 1.0, "ecolor": "#1f2937"},
                zorder=5,
                label=label,
            )
            tracker.record_bars(
                f"{cid_base}_bars",
                bars,
                by_arr,
                y_scale=100.0,
                ref_err_lo=belo_arr,
                ref_err_hi=behi_arr,
            )
            used_lbl = True
            y_min_d = min(y_min_d, float(np.min(by_arr * 100.0)) * 0.55)
            y_max_d = max(y_max_d, float(np.max((by_arr + behi_arr) * 100.0)) * 2.1)

        if ux_l:
            any_ul_d = True
            ux_arr = np.asarray(ux_l, dtype=np.float64)
            uy_arr = np.asarray(uy_l, dtype=np.float64)
            alen = uy_arr * 0.38
            eb_u = ax_d.errorbar(
                ux_arr,
                uy_arr * 100.0,
                yerr=alen * 100.0,
                uplims=True,
                fmt="_",
                color=edgecolor,
                ecolor=edgecolor,
                ms=5.2,
                mew=1.4,
                elinewidth=1.2,
                capsize=2.8,
                zorder=6,
                label=(None if used_lbl else label),
            )
            tracker.record_line(
                f"{cid_base}_ul95",
                eb_u,
                ux_arr,
                uy_arr,
                ref_err_lo=alen,
                ref_err_hi=np.zeros_like(alen),
                y_scale=100.0,
            )
            y_min_d = min(y_min_d, float(np.min((uy_arr - alen) * 100.0)) * 0.65)
            y_max_d = max(y_max_d, float(np.max(uy_arr * 100.0)) * 2.1)

    # --- Zone 1: Radial (|s1_x| < 45 thin Si vs >= 45 frame, 1-5 TeV pooled) ---
    z1_xs = [0.0, 1.0]
    x_ticks_pos.extend(z1_xs)
    x_ticks_lbl.extend(["3ST Rot\n(1–5 TeV)", "4ST Rot\n(1–5 TeV)"])

    rad_thin_recs: list[dict[str, Any] | None] = []
    rad_frame_recs: list[dict[str, Any] | None] = []
    for ckey in ("3st_rot", "4st_rot"):
        rb = (
            forensics_root.get(ckey, {})
            .get("stages", {})
            .get(PRIMARY_STAGE, {})
            .get("selections", {})
            .get(PRIMARY_SELECTION, {})
            .get("windows", {})
            .get("high_p_1000_5000", {})
            .get("radial_breakdown", {})
            .get("by_abs_s1_x_mm", {})
        )
        r_thin = _extract_rate_and_ci(rb.get("thin_si_lt_45"))
        r_frm = _extract_rate_and_ci(rb.get("frame_ge_45"))
        rad_thin_recs.append(r_thin)
        rad_frame_recs.append(r_frm)
        radial_table[ckey] = {
            "thin_si_lt_45": r_thin,
            "frame_ge_45": r_frm,
            "fisher_exact_p": _safe_float(rb.get("fisher_exact_p_thin_vs_frame")),
        }

    _plot_cat_bars_and_ul(
        "fig02d_radial_thin_si",
        [x - 0.17 for x in z1_xs],
        rad_thin_recs,
        width=0.31,
        color="#0072B2",
        edgecolor="#004c77",
        label=r"Thin Si ($|s_{1,x}|<45$ mm)",
    )
    _plot_cat_bars_and_ul(
        "fig02d_radial_frame",
        [x + 0.17 for x in z1_xs],
        rad_frame_recs,
        width=0.31,
        color="#E69F00",
        edgecolor="#9a6700",
        hatch="///",
        label=r"Frame ($|s_{1,x}|\geq 45$ mm)",
    )

    # --- Zone 2: 3ST Seed-Prior Ablation (1000 & 3500 GeV) ---
    z2_xs = [2.35, 3.35]
    x_ticks_pos.extend(z2_xs)
    x_ticks_lbl.extend(["3ST Prior\n1 TeV", "3ST Prior\n3.5 TeV"])

    def_by_e = _get_selection_node(summary, "3st_rot", PRIMARY_STAGE, PRIMARY_SELECTION).get("by_energy", {})
    p100_by_e = _get_selection_node(
        summary, "rot_3st_fwd_prior100", PRIMARY_STAGE, PRIMARY_SELECTION, is_companion=True
    ).get("by_energy", {})
    p10k_by_e = _get_selection_node(
        summary, "rot_3st_fwd_prior10k", PRIMARY_STAGE, PRIMARY_SELECTION, is_companion=True
    ).get("by_energy", {})

    pr_def_recs: list[dict[str, Any] | None] = []
    pr_100_recs: list[dict[str, Any] | None] = []
    pr_10k_recs: list[dict[str, Any] | None] = []
    for ek in ("1000", "3500"):
        r_d = _extract_rate_and_ci(def_by_e.get(ek))
        r_1 = _extract_rate_and_ci(p100_by_e.get(ek))
        r_k = _extract_rate_and_ci(p10k_by_e.get(ek))
        pr_def_recs.append(r_d)
        pr_100_recs.append(r_1)
        pr_10k_recs.append(r_k)
        prior_table[ek] = {"default": r_d, "prior100": r_1, "prior10k": r_k}

    _plot_cat_bars_and_ul(
        "fig02d_prior_default",
        [x - 0.24 for x in z2_xs],
        pr_def_recs,
        width=0.22,
        color="#56B4E9",
        edgecolor="#0072B2",
        label="3ST Default Prior",
    )
    _plot_cat_bars_and_ul(
        "fig02d_prior_x100",
        list(z2_xs),
        pr_100_recs,
        width=0.22,
        color=COLOR_PURPLE,
        edgecolor="#8b3f6b",
        label=r"3ST Prior $\times 10^2$",
    )
    _plot_cat_bars_and_ul(
        "fig02d_prior_x10k",
        [x + 0.24 for x in z2_xs],
        pr_10k_recs,
        width=0.22,
        color="#009E73",
        edgecolor="#00664b",
        label=r"3ST Prior $\times 10^4$",
    )

    # --- Zone 3: MC24 100k (100116 + 100117 combined) p_bins ---
    mc_modes = summary.get("mc24_s15_b3", {}).get("combined_100116_100117", {}).get("modes", {})
    pb_3st_list = mc_modes.get("3station_forward", {}).get("p_bins") or []
    pb_4st_list = mc_modes.get("4station_ift_forward", {}).get("p_bins") or []

    # Preserve canonical bin order from 3station_forward (fallback to 4station_ift_forward)
    pbin_labels: list[str] = []
    pb_3_map: dict[str, Mapping[str, Any]] = {}
    pb_4_map: dict[str, Mapping[str, Any]] = {}
    for row in pb_3st_list:
        if isinstance(row, Mapping) and "label" in row:
            lbl = str(row["label"])
            pb_3_map[lbl] = row
            if lbl not in pbin_labels:
                pbin_labels.append(lbl)
    for row in pb_4st_list:
        if isinstance(row, Mapping) and "label" in row:
            lbl = str(row["label"])
            pb_4_map[lbl] = row
            if lbl not in pbin_labels:
                pbin_labels.append(lbl)

    z3_start = 4.70
    z3_xs = [z3_start + float(i) for i in range(len(pbin_labels))]
    x_ticks_pos.extend(z3_xs)
    x_ticks_lbl.extend([lbl.replace("-", "–") for lbl in pbin_labels])

    mc3_recs: list[dict[str, Any] | None] = []
    mc4_recs: list[dict[str, Any] | None] = []
    mc24_table["3station_forward"] = []
    mc24_table["4station_ift_forward"] = []
    for lbl in pbin_labels:
        r3 = _extract_rate_and_ci(pb_3_map.get(lbl))
        r4 = _extract_rate_and_ci(pb_4_map.get(lbl))
        mc3_recs.append(r3)
        mc4_recs.append(r4)
        mc24_table["3station_forward"].append({"label": lbl, **(r3 or {"denom": 0, "k_misid": 0})})
        mc24_table["4station_ift_forward"].append({"label": lbl, **(r4 or {"denom": 0, "k_misid": 0})})

    if z3_xs:
        _plot_cat_bars_and_ul(
            "fig02d_mc24_3st_fwd",
            [x - 0.17 for x in z3_xs],
            mc3_recs,
            width=0.31,
            color="#0072B2",
            edgecolor="#004c77",
            alpha=0.72,
            label="MC24 3ST Fwd",
        )
        _plot_cat_bars_and_ul(
            "fig02d_mc24_4st_fwd",
            [x + 0.17 for x in z3_xs],
            mc4_recs,
            width=0.31,
            color="#C41E3A",
            edgecolor="#7f1023",
            alpha=0.82,
            label="MC24 4ST Fwd",
        )

    # Zone dividers and crisp top headers
    ax_d.axvline(1.68, color="#94a3b8", ls="--", lw=1.0, zorder=2)
    ax_d.axvline(4.02, color="#94a3b8", ls="--", lw=1.0, zorder=2)

    ax_d.set_yscale("log")
    # Extra top headroom for clean zone headers & compact legend
    ax_d.set_ylim(min(1.0e-2, y_min_d), max(40.0, y_max_d * 2.8))
    x_right_d = (z3_xs[-1] + 0.65) if z3_xs else 4.1
    ax_d.set_xlim(-0.65, x_right_d)
    ax_d.set_xticks(x_ticks_pos)
    ax_d.set_xticklabels(x_ticks_lbl, fontsize=7.0)
    ax_d.set_ylabel(Y_LABEL_MISID)
    ax_d.set_title(r"(d) Radial ($|s_{1,x}|$), 3ST Seed-Prior Ablation, & MC24 100k $p_{\mathrm{bins}}$")
    ax_d.grid(True, axis="y", which="major", alpha=0.25)
    ax_d.grid(True, axis="y", which="minor", alpha=0.09)

    # Zone header badges positioned near top in data-x / axes-y coordinates
    trans_dx_ay = ax_d.get_xaxis_transform()
    ax_d.text(0.50, 0.965, "Radial", transform=trans_dx_ay, ha="center", va="top", fontsize=7.2, weight="bold", color="#334155")
    ax_d.text(2.85, 0.965, "3ST Prior", transform=trans_dx_ay, ha="center", va="top", fontsize=7.2, weight="bold", color="#334155")
    if z3_xs:
        ax_d.text(
            0.5 * (z3_xs[0] + z3_xs[-1]),
            0.965,
            r"MC24 100k $p_{\mathrm{bins}}$ [GeV]",
            transform=trans_dx_ay,
            ha="center",
            va="top",
            fontsize=7.2,
            weight="bold",
            color="#334155",
        )

    # Compact legend including only series actually present in Panel (d)
    leg_d_handles: list[Any] = []
    has_rad_thin = any(r is not None for r in rad_thin_recs)
    has_rad_frame = any(r is not None for r in rad_frame_recs)
    has_mc3 = any(r is not None for r in mc3_recs)
    has_mc4 = any(r is not None for r in mc4_recs)
    has_pdef = any(r is not None for r in pr_def_recs)
    has_p100 = any(r is not None for r in pr_100_recs)
    has_p10k = any(r is not None for r in pr_10k_recs)

    if has_rad_thin and has_mc3:
        leg_d_handles.append(Patch(facecolor="#0072B2", edgecolor="#004c77", label=r"$|s_{1,x}|<45$ / MC24 3ST"))
    elif has_rad_thin:
        leg_d_handles.append(Patch(facecolor="#0072B2", edgecolor="#004c77", label=r"Thin Si ($|s_{1,x}|<45$)"))
    elif has_mc3:
        leg_d_handles.append(Patch(facecolor="#0072B2", edgecolor="#004c77", alpha=0.72, label="MC24 3ST Fwd"))
    if has_rad_frame:
        leg_d_handles.append(Patch(facecolor="#E69F00", edgecolor="#9a6700", hatch="///", label=r"$|s_{1,x}|\geq 45$ Frame"))
    if has_mc4:
        leg_d_handles.append(Patch(facecolor="#C41E3A", edgecolor="#7f1023", alpha=0.82, label="MC24 4ST Fwd"))
    if has_pdef:
        leg_d_handles.append(Patch(facecolor="#56B4E9", edgecolor="#0072B2", label="3ST Def Prior"))
    if has_p100:
        leg_d_handles.append(Patch(facecolor=COLOR_PURPLE, edgecolor="#8b3f6b", label=r"Prior $\times 10^2$"))
    if has_p10k:
        leg_d_handles.append(Patch(facecolor="#009E73", edgecolor="#00664b", label=r"Prior $\times 10^4$"))
    if any_ul_d:
        leg_d_handles.append(
            Line2D([], [], color=COLOR_DARK_SLATE, marker=r"$\downarrow$", linestyle="None", markersize=7.0, label="95% CL UL (k=0)")
        )
    if leg_d_handles:
        ax_d.legend(
            handles=leg_d_handles,
            frameon=True,
            facecolor="white",
            framealpha=0.94,
            edgecolor="#cbd5e1",
            loc="upper right",
            bbox_to_anchor=(0.995, 0.90),
            ncol=2,
            fontsize=6.1,
            columnspacing=0.75,
            handletextpad=0.4,
        )

    _stamp(
        ax_a,
        use_fms,
        status="Simulation Internal",
        desc="Stage 15 Diagnostics",
        loc="upper right",
        fontsize=7.2,
        x=0.97,
        y=0.96,
    )

    fig.subplots_adjust(top=0.885)
    fig.suptitle(
        "Stage 15 Charge Mis-ID Deep Physics Diagnostics: CKF vs KF1, Selection/Symmetry, Gaussian Excess, Radial/Prior & MC24\n"
        r"FASERNU-04 Complete Material Map, FASER Physical Frame F, Exact Clopper–Pearson 95% CIs & One-Sided 95% CL Upper Limits",
        fontsize=11.0,
        y=0.982,
    )

    plotted_tables[FIG02_ID] = tracker.curves
    bin_counts_out["stage_comparison_pre_vs_post"] = stage_comp_table
    bin_counts_out["selection_and_charge_symmetry"] = sel_sym_table
    bin_counts_out["gaussian_excess_ratios"] = gauss_excess_table
    bin_counts_out["radial_thin_vs_frame"] = radial_table
    bin_counts_out["seed_prior_ablation_3st"] = prior_table
    bin_counts_out["mc24_100k_p_bins"] = mc24_table

    _save_fig(
        fig,
        out_dir,
        pdf_report,
        FIG02_ID,
        "Stage 15 Charge Mis-ID Deep Physics Diagnostics (Pre/Post Refit, Selection/Symmetry, Gaussian Excess, Radial/Prior & MC24)",
        "Stage 15 Charge Mis-ID Suite Fig 2",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Public Entrypoint & CLI
# ---------------------------------------------------------------------------


def generate_all_figures(
    summary: Mapping[str, Any],
    out_dir: Path,
    *,
    allow_style_fallback: bool = False,
) -> dict[str, Any]:
    """Render both Stage 15 charge mis-ID figures, 2-page PDF report, `figures_index.json`, and `bin_counts.json`."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    use_fms = _apply_style(allow_fallback=allow_style_fallback)

    report_pdf = out_dir / REPORT_PDF_NAME
    idx_rows: list[dict[str, Any]] = []
    plotted_tables: dict[str, Any] = {}
    bin_counts_out: dict[str, Any] = {
        "schema_version": 1,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "frame": "FASER Physical Frame F",
        "primary_stage": PRIMARY_STAGE,
        "primary_selection": PRIMARY_SELECTION,
    }

    with PdfPages(report_pdf) as pdf_report:
        plot_fig01_charge_misid_4config_hero(
            summary, out_dir, pdf_report, idx_rows, plotted_tables, bin_counts_out, use_fms
        )
        plot_fig02_charge_misid_diagnostics(
            summary, out_dir, pdf_report, idx_rows, plotted_tables, bin_counts_out, use_fms
        )

    zero_figs = [r["fig_id"] for r in idx_rows if int(r["reconciliation_points_checked"]) <= 0]
    if zero_figs:
        raise AssertionError(
            f"Figure reconciliation failed: 0 data points checked for figures {zero_figs} "
            "(missing or empty charge_misid_summary.json sections)"
        )
    max_rel = max((float(r["reconciliation_max_rel_diff"]) for r in idx_rows), default=0.0)
    if max_rel > RECONCILIATION_TOL:
        raise AssertionError(
            f"Figure-vs-summary artist-readback reconciliation failed: "
            f"max_rel_diff={max_rel:.3e} > {RECONCILIATION_TOL:.1e}"
        )

    total_pts = int(sum(int(r["reconciliation_points_checked"]) for r in idx_rows))
    index_payload: dict[str, Any] = {
        "schema_version": 1,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "faser_mpl_style_active": bool(use_fms),
        "report_pdf": str(report_pdf),
        "n_figures": len(idx_rows),
        "reconciliation_tolerance": RECONCILIATION_TOL,
        "total_points_checked": total_pts,
        "total_reconciliation_points_checked": total_pts,
        "max_rel_diff": float(max_rel),
        "reconciliation_max_rel_diff": float(max_rel),
        "reconciliation_passed_le_1e12": bool(max_rel <= RECONCILIATION_TOL),
        "figures": idx_rows,
    }
    _atomic_write_json(out_dir / "figures_index.json", index_payload)

    bin_counts_out["plotted_curve_tables"] = plotted_tables
    _atomic_write_json(out_dir / "bin_counts.json", bin_counts_out)

    return index_payload


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Stage 15 Charge Mis-ID Publication Figure Suite covering all 4 FASERNU-04 "
            "configurations under faser-mpl-style with live artist-readback verification."
        )
    )
    parser.add_argument(
        "--summary-json",
        "--summary",
        dest="summary_json",
        type=Path,
        default=DEFAULT_SUMMARY_JSON,
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
    )
    parser.add_argument(
        "--allow-style-fallback",
        action="store_true",
        help="Allow fallback matplotlib rcParams if faser_mpl_style is unavailable (for tests only).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if not args.summary_json.is_file():
        raise FileNotFoundError(f"Required charge mis-ID summary JSON not found: {args.summary_json}")

    summary = json.loads(args.summary_json.read_text(encoding="utf-8"))
    res = generate_all_figures(
        summary,
        args.output_dir,
        allow_style_fallback=bool(args.allow_style_fallback),
    )
    print(f"[INFO] Generated {res['n_figures']} Stage 15 charge mis-ID figures in {args.output_dir}")
    print(f"[INFO] Report PDF: {res['report_pdf']}")
    print(f"[INFO] faser_mpl_style_active = {res['faser_mpl_style_active']}")
    print(
        f"[INFO] Reconciliation: {res['total_points_checked']} points checked, "
        f"max_rel_diff = {res['max_rel_diff']:.2e}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
