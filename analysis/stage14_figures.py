#!/usr/bin/env python3
"""Stage 14 Module M5: 6-Curve Gluckstern-Billoir Hero & 4 Companion Publication Figures.

Strictly implements `roadmap/10_4st_fix_and_6curve_gluckstern_plan.md` Sections 3.4 & 5,
reading `stage14_summary.json` (produced by `analysis/stage14_analyze.py --mode full`),
reconciling EVERY plotted Matplotlib artist (`Line2D`, `ErrorbarContainer`, `BarContainer`,
`PolyCollection`) directly via artist readback to `max_rel_diff <= 1e-12`, and rendering
5 publication-grade English figures under `faser-mpl-style`:

  1. `fig01_6curve_gluckstern_hero`  (3-panel stacked hero: 6-curve log-log, CRLB eta, paired ratios)
  2. `fig02_4st_before_vs_after`     (4-panel Before 17d5d485 vs After Stage 14 fix)
  3. `fig03_4st_golden_sanity`       (4-panel 4-ST CRLB audit & L0->L3 bridge waterfall)
  4. `fig04_mc24_4st_validation`     (4-panel MC24 100116/100117 100k eff/fake/IQR68/Veto-Trig extrap)
  5. `fig05_3st_regression_parity`   (4-panel S14-B0 3-ST canary vs Frozen S13-B1 parity proof)

Exports:
  - Per-figure raster PNG (`300 dpi`) and vector PDF
  - Unified 5-page report PDF `stage14_4st_fix_report.pdf`
  - `figures_index.json` (with non-tautological artist-readback reconciliation metrics)
  - Reconciled `bin_counts.json` (`plotted_curve_tables` merged with optional input `bin_counts.json`)
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
from pathlib import Path
import sys
from typing import Any, Callable, Mapping, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.ticker import FormatStrFormatter, NullFormatter
import numpy as np

FASER_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")
if FASER_STYLE_SRC.is_dir() and str(FASER_STYLE_SRC) not in sys.path:
    sys.path.insert(0, str(FASER_STYLE_SRC))

try:
    import faser_mpl_style as fms  # type: ignore[import-not-found]
    HAS_FASER_STYLE = True
except Exception:
    fms = None
    HAS_FASER_STYLE = False

# Official FASER color palette (matches faser_mpl_style.FASER_COLORS)
_FALLBACK_HEX: dict[str, str] = {
    "faser:blue": "#0072B2",
    "faser:red": "#D55E00",
    "faser:green": "#009E73",
    "faser:orange": "#E69F00",
    "faser:purple": "#CC79A7",
    "faser:sky": "#56B4E9",
    "faser:gray": "#595959",
}

DEFAULT_SUMMARY_JSON = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/analysis/stage14_summary.json"
)
DEFAULT_OUTPUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage14_4st_fix/figures"
)

RECONCILIATION_TOL: float = 1.0e-12
P_BIN_LABELS: tuple[str, ...] = ("<20", "20-50", "50-100", "100-300", ">300")
EXTRAPOLATION_STATIONS: tuple[str, ...] = ("VetoNu", "VetoStation1", "VetoStation2", "Trig")
MC24_DATASETS: tuple[str, ...] = ("100116", "100117")
LOG_P_TICKS: tuple[float, ...] = (10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 5000.0)


def _c(name: str, use_fms: bool) -> str:
    if use_fms:
        return name
    return _FALLBACK_HEX.get(name, name)


def _apply_style(allow_fallback: bool = False) -> bool:
    """Activate official `faser-mpl-style` (`faser`) or fail fast unless fallback is requested."""
    if HAS_FASER_STYLE and fms is not None:
        fms.use_faser_style("faser")
        plt.rcParams.update(
            {
                "font.size": 10.0,
                "axes.titlesize": 10.5,
                "axes.labelsize": 9.9,
                "xtick.labelsize": 8.7,
                "ytick.labelsize": 8.7,
                "legend.fontsize": 7.5,
                "savefig.dpi": 300,
            }
        )
        return True
    if not allow_fallback:
        raise RuntimeError(
            "faser_mpl_style is required for Stage 14 publication figures! "
            "Run under LCG_107 (`source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh`) "
            "with /eos/home-x/xcheng/FASER/faser-mpl-style/src on PYTHONPATH, "
            "or pass --allow-style-fallback explicitly for unit tests."
        )
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.size": 10.0,
            "axes.titlesize": 10.5,
            "axes.labelsize": 9.8,
            "xtick.labelsize": 8.6,
            "ytick.labelsize": 8.6,
            "legend.fontsize": 7.5,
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
    loc: str = "upper left",
    fontsize: float = 8.0,
    opaque_box: bool = False,
) -> None:
    box_kw: dict[str, Any] = (
        {"bbox": {"boxstyle": "round,pad=0.24", "facecolor": "white", "alpha": 0.94, "edgecolor": "none"}}
        if opaque_box
        else {}
    )
    if use_fms and fms is not None:
        fms.draw_faser_label(
            ax=ax, experiment="FASER", status=status, desc=desc, loc=loc, fontsize=fontsize, **box_kw
        )
    else:
        txt = f"FASER {status}" + (f"\n{desc}" if desc else "")
        xy = (0.03, 0.96) if "left" in loc else (0.97, 0.96)
        ha = "left" if "left" in loc else "right"
        va = "top" if "upper" in loc else "bottom"
        if "lower" in loc:
            xy = (xy[0], 0.04)
        ax.text(
            xy[0], xy[1], txt, transform=ax.transAxes, ha=ha, va=va, fontsize=fontsize, weight="bold", **box_kw
        )


def _safe_legend(ax: plt.Axes, *args: Any, **kwargs: Any) -> Any:
    """Attach legend only if labeled artists exist (avoids warnings on empty plots)."""
    if args:
        handles = args[0]
        if handles:
            return ax.legend(*args, **kwargs)
        return None
    handles, _ = ax.get_legend_handles_labels()
    if handles:
        return ax.legend(**kwargs)
    return None


def _format_log_p_axis(ax: plt.Axes, xlim: tuple[float, float] = (8.5, 6200.0)) -> None:
    ax.set_xscale("log")
    ax.set_xlim(*xlim)
    ticks = [t for t in LOG_P_TICKS if xlim[0] <= t <= xlim[1]]
    ax.set_xticks(ticks)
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


def _ci_triple(node: Mapping[str, Any] | None) -> tuple[float | None, float | None, float | None]:
    if not isinstance(node, Mapping):
        return None, None, None
    val = _safe_float(node.get("value"))
    if val is None:
        return None, None, None
    elo = _safe_float(node.get("err_lo"))
    ehi = _safe_float(node.get("err_hi"))
    if elo is None and node.get("ci_lo") is not None:
        ci_lo = _safe_float(node.get("ci_lo"))
        elo = max(0.0, val - ci_lo) if ci_lo is not None else 0.0
    if ehi is None and node.get("ci_hi") is not None:
        ci_hi = _safe_float(node.get("ci_hi"))
        ehi = max(0.0, ci_hi - val) if ci_hi is not None else 0.0
    return val, max(0.0, elo if elo is not None else 0.0), max(0.0, ehi if ehi is not None else 0.0)


def _wilson_triple(node: Mapping[str, Any] | None) -> tuple[float | None, float | None, float | None]:
    if not isinstance(node, Mapping):
        return None, None, None
    rate = _safe_float(node.get("rate"))
    if rate is None:
        return None, None, None
    elo = _safe_float(node.get("err_lo"))
    ehi = _safe_float(node.get("err_hi"))
    if elo is None and node.get("ci_lo") is not None:
        ci_lo = _safe_float(node.get("ci_lo"))
        elo = max(0.0, rate - ci_lo) if ci_lo is not None else 0.0
    if ehi is None and node.get("ci_hi") is not None:
        ci_hi = _safe_float(node.get("ci_hi"))
        ehi = max(0.0, ci_hi - rate) if ci_hi is not None else 0.0
    return rate, max(0.0, elo if elo is not None else 0.0), max(0.0, ehi if ehi is not None else 0.0)


def _extract_energy_series(
    by_energy: Mapping[str, Any],
    extractor: Callable[[Mapping[str, Any]], tuple[float | None, float | None, float | None]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Extract sorted `(p_GeV, val, err_lo, err_hi, total_n)` arrays from a `by_energy` mapping."""
    pts: list[tuple[float, float, float, float]] = []
    tot_n = 0
    for ek, rec in sorted(by_energy.items(), key=lambda kv: float(kv[0])):
        if not isinstance(rec, Mapping):
            continue
        p = _safe_float(rec.get("beam_p_GeV"))
        if p is None:
            p = _safe_float(ek)
        if p is None:
            continue
        tot_n += int(rec.get("n_selected", rec.get("n_paired", rec.get("n_good95", 0))) or 0)
        val, elo, ehi = extractor(rec)
        fv = _safe_float(val)
        if fv is not None:
            pts.append(
                (
                    p,
                    fv,
                    _safe_float(elo) or 0.0,
                    _safe_float(ehi) or 0.0,
                )
            )
    if not pts:
        empty = np.array([], dtype=np.float64)
        return empty, empty, empty, empty, tot_n
    arr = np.asarray(pts, dtype=np.float64)
    return arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], tot_n


def _compute_unpaired_ratio(
    num_ci: Mapping[str, Any] | None,
    den_ci: Mapping[str, Any] | None,
) -> tuple[float | None, float | None, float | None]:
    """Compute exact log-normal delta-method 95% CI ratio from two summary CI nodes."""
    vn, eln, ehn = _ci_triple(num_ci)
    vd, eld, ehd = _ci_triple(den_ci)
    if vn is None or vd is None or vn <= 0.0 or vd <= 0.0:
        return None, None, None
    ratio = vn / vd
    sn = _safe_float((num_ci or {}).get("se"))
    sd = _safe_float((den_ci or {}).get("se"))
    if sn is None and (eln or ehn):
        sn = 0.5 * ((eln or 0.0) + (ehn or 0.0)) / 1.959963984540054
    if sd is None and (eld or ehd):
        sd = 0.5 * ((eld or 0.0) + (ehd or 0.0)) / 1.959963984540054
    if sn is None or sd is None:
        return ratio, 0.0, 0.0
    rel_se = math.hypot(sn / vn, sd / vd)
    ci_lo = ratio * math.exp(-1.959963984540054 * rel_se)
    ci_hi = ratio * math.exp(+1.959963984540054 * rel_se)
    return ratio, max(0.0, ratio - ci_lo), max(0.0, ci_hi - ratio)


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
    return obj


# ---------------------------------------------------------------------------
# Strict Non-Tautological Matplotlib Artist-Readback Reconciliation Tracker
# ---------------------------------------------------------------------------


class ReconciliationTracker:
    """Reconciles drawn Matplotlib artists directly against `stage14_summary.json` (<= 1e-12).

    Reads coordinates strictly back from Matplotlib artists:
      - `Line2D` / `ErrorbarContainer`: `line.get_xdata()`, `line.get_ydata()`, and vertical
        `barlinecols` segments when `ref_err_lo` / `ref_err_hi` are supplied.
      - `BarContainer`: `bar.get_height()` for every rectangle patch.
      - `PolyCollection` (`fill_between`): `poly.get_paths()` polygon vertices verifying exact
        lower and upper envelopes at every `ref_x`.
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
        """Read back x, y (and optional y-errorbar bounds) from Line2D or ErrorbarContainer."""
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

        if ref_err_lo is not None and ref_err_hi is not None and barlinecols:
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

        self.curves[curve_id] = {
            "artist_type": "errorbar" if barlinecols else "line",
            "x": [float(v) if math.isfinite(v) else None for v in xd],
            "y": [float(v) if math.isfinite(v) else None for v in yd],
            "n_points": int(xd.size),
        }

    def record_bars(
        self,
        curve_id: str,
        bar_container: Any,
        ref_y: Sequence[float] | np.ndarray,
        *,
        y_scale: float = 1.0,
    ) -> None:
        """Read back bar heights from BarContainer rectangles and verify vs ref_y."""
        xs = np.array([float(b.get_x() + 0.5 * b.get_width()) for b in bar_container], dtype=np.float64)
        ys = np.array([float(b.get_height()) / float(y_scale) for b in bar_container], dtype=np.float64)
        ry = np.asarray(ref_y, dtype=np.float64)
        self._compare_1d(f"{curve_id}.y", ys, ry)
        self.curves[curve_id] = {
            "artist_type": "bars",
            "x": xs.tolist(),
            "y": ys.tolist(),
            "n_points": int(ys.size),
        }

    def record_poly_band(
        self,
        curve_id: str,
        poly_collection: Any,
        ref_x: Sequence[float] | np.ndarray,
        ref_y_lo: Sequence[float] | np.ndarray,
        ref_y_hi: Sequence[float] | np.ndarray,
        *,
        x_scale: float = 1.0,
        y_scale: float = 1.0,
    ) -> None:
        """Read back vertices from a `PolyCollection` (`fill_between`) and verify envelope."""
        paths = poly_collection.get_paths()
        if not paths:
            raise AssertionError(f"Empty PolyCollection paths for {curve_id}")
        verts = np.vstack([np.asarray(p.vertices, dtype=np.float64) for p in paths])
        vx = verts[:, 0] / float(x_scale)
        vy = verts[:, 1] / float(y_scale)

        rx = np.asarray(ref_x, dtype=np.float64)
        r_lo = np.asarray(ref_y_lo, dtype=np.float64)
        r_hi = np.asarray(ref_y_hi, dtype=np.float64)
        r_min = np.minimum(r_lo, r_hi)
        r_max = np.maximum(r_lo, r_hi)

        p_min = np.full(rx.size, np.nan, dtype=np.float64)
        p_max = np.full(rx.size, np.nan, dtype=np.float64)
        for i, xv in enumerate(rx):
            tol = 1.0e-12 * max(abs(float(xv)), 1.0)
            m = np.abs(vx - xv) <= tol
            if np.any(m):
                p_min[i] = float(np.min(vy[m]))
                p_max[i] = float(np.max(vy[m]))

        self._compare_1d(f"{curve_id}.y_lo", p_min, r_min)
        self._compare_1d(f"{curve_id}.y_hi", p_max, r_max)
        self.curves[curve_id] = {
            "artist_type": "poly_band",
            "x": rx.tolist(),
            "y_lo": p_min.tolist(),
            "y_hi": p_max.tolist(),
            "n_points": int(rx.size),
        }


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
            "reconciliation_points_checked": int(tracker.n_checked),
            "reconciliation_max_rel_diff": float(tracker.max_rel_diff),
        }
    )


def _extract_theory_curve(
    curve_node: Mapping[str, Any],
    field: str = "L2b_width",
) -> tuple[np.ndarray, np.ndarray]:
    """Return dense theory `(p_GeV, vals)` if available, else 14-point `by_energy`."""
    p_dense = curve_node.get("p_grid_GeV") or []
    y_dense = curve_node.get(f"dense_{field}") or []
    if len(p_dense) > 1 and len(p_dense) == len(y_dense):
        px = np.asarray(p_dense, dtype=np.float64)
        py = np.asarray(y_dense, dtype=np.float64)
        mask = np.isfinite(px) & np.isfinite(py) & (py > 0.0)
        if np.sum(mask) > 1:
            return px[mask], py[mask]
    by_e = curve_node.get("by_energy", {})
    pts: list[tuple[float, float]] = []
    for ek, rec in sorted(by_e.items(), key=lambda kv: float(kv[0])):
        fv = _safe_float(rec.get(field))
        fp = _safe_float(rec.get("beam_p_GeV", ek))
        if fp is not None and fv is not None and fv > 0.0:
            pts.append((fp, fv))
    if not pts:
        empty = np.array([], dtype=np.float64)
        return empty, empty
    arr = np.asarray(pts, dtype=np.float64)
    return arr[:, 0], arr[:, 1]


def _extract_eta_ci(rec: Mapping[str, Any]) -> tuple[float | None, float | None, float | None]:
    eta_node = rec.get("eta_2bw") or {}
    for key in ("iqr68_over_median", "iqr68_over_rms"):
        triple = _ci_triple(eta_node.get(key))
        if triple[0] is not None:
            return triple
    return None, None, None


def _pick_wilson_triple(
    container: Mapping[str, Any] | None,
    keys: Sequence[str],
) -> tuple[float | None, float | None, float | None]:
    if not isinstance(container, Mapping):
        return None, None, None
    for key in keys:
        triple = _wilson_triple(container.get(key))
        if triple[0] is not None:
            return triple
    return None, None, None


# ---------------------------------------------------------------------------
# Figure 1: 6-Curve Gluckstern-Billoir Hero Deliverable (3-Panel Stacked)
# ---------------------------------------------------------------------------


def plot_fig01_6curve_gluckstern_hero(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, (ax_a, ax_b, ax_c) = plt.subplots(
        3,
        1,
        figsize=(12.4, 13.4),
        sharex=True,
        gridspec_kw={"height_ratios": [2.35, 1.05, 1.15], "hspace": 0.075},
    )

    curves = summary.get("six_curves", {}).get("curves", {})
    paired = summary.get("paired_ratios", {})

    c_3st_blue = _c("faser:blue", use_fms)
    c_3st_sky = _c("faser:sky", use_fms)
    c_4st_green = _c("faser:green", use_fms)
    c_4st_crimson = "#c81e1e"
    c_4st_orange = "#d97706"
    c_purple = _c("faser:purple", use_fms)

    # ---- Panel A: Log-Log 6-Curve Momentum Resolution ----
    y_min_a = 0.008
    y_max_a = 1.2

    # 1. 3ST Gluckstern-Billoir Bound (bold blue --)
    p_3t, y_3t = _extract_theory_curve(curves.get("3st_crlb_l2b_width", {}), "L2b_width")
    if p_3t.size > 1:
        ln_3t = ax_a.plot(
            p_3t,
            y_3t,
            color=c_3st_blue,
            ls="--",
            lw=2.15,
            zorder=4,
            label="3ST Gluckstern–Billoir Bound [Theory, 18 wafers, L = 2.38 m]",
        )
        tracker.record_line("fig01a_3st_crlb_l2b_width", ln_3t, p_3t, y_3t)
        y_min_a = min(y_min_a, float(np.min(y_3t)))
        y_max_a = max(y_max_a, float(np.max(y_3t)))

    # 4. 4ST Gluckstern-Billoir Bound (bold green -, shaded < 4ST Bound forbidden region)
    p_4t, y_4t = _extract_theory_curve(curves.get("4st_crlb_l2b_width", {}), "L2b_width")
    y_floor_a = min(0.0045, float(np.min(y_4t)) * 0.55) if p_4t.size > 1 else 0.0045
    if p_4t.size > 1:
        ln_4t = ax_a.plot(
            p_4t,
            y_4t,
            color=c_4st_green,
            ls="-",
            lw=2.25,
            zorder=4,
            label=r"4ST Gluckstern–Billoir Bound [Theory, 24 wafers + $18.05\,X_0$ Pb, L = 4.29 m]",
        )
        tracker.record_line("fig01a_4st_crlb_l2b_width", ln_4t, p_4t, y_4t)
        y_floor_vec = np.full_like(y_4t, y_floor_a)
        poly_forb = ax_a.fill_between(
            p_4t,
            y_floor_vec,
            y_4t,
            facecolor=c_4st_green,
            alpha=0.075,
            hatch="///",
            edgecolor=c_4st_green,
            linewidth=0.0,
            zorder=1,
            label="Forbidden Unbiased Region (< 4ST Bound)",
        )
        tracker.record_poly_band("fig01a_4st_forbidden_band", poly_forb, p_4t, y_floor_vec, y_4t)
        y_min_a = min(y_min_a, float(np.min(y_4t)))
        y_max_a = max(y_max_a, float(np.max(y_4t)))

    emp_specs = [
        (
            "3st_rot_kf",
            "3ST Calypso Rotated",
            c_3st_blue,
            "o",
            "-",
            c_3st_blue,
            5.4,
            1.55,
            6,
        ),
        (
            "3st_unrot_kf",
            "3ST Calypso Unrotated",
            c_3st_sky,
            "v",
            ":",
            "white",
            5.3,
            1.35,
            5,
        ),
        (
            "4st_rot_kf",
            "4ST Calypso Rotated (Fixed IFT + Pb)",
            c_4st_crimson,
            "s",
            "-",
            c_4st_crimson,
            5.4,
            1.65,
            7,
        ),
        (
            "4st_unrot_kf",
            "4ST Calypso Unrotated (Fixed IFT + Pb)",
            c_4st_orange,
            "^",
            ":",
            "white",
            5.3,
            1.35,
            5,
        ),
    ]

    entries_by_curve: dict[str, int] = {}
    for ckey, clbl, col, mk, ls, mfc, ms, lw, zord in emp_specs:
        by_e = curves.get(ckey, {}).get("by_energy", {})
        px, py, el, eh, n_tot = _extract_energy_series(by_e, lambda r: _ci_triple(r.get("iqr68")))
        entries_by_curve[ckey] = n_tot
        if px.size > 0:
            m_pos = py > 0.0
            px, py, el, eh = px[m_pos], py[m_pos], el[m_pos], eh[m_pos]
        if px.size > 0:
            eb = ax_a.errorbar(
                px,
                py,
                yerr=[el, eh],
                fmt=f"{mk}{ls}",
                color=col,
                mfc=mfc,
                mew=1.25,
                ms=ms,
                lw=lw,
                capsize=2.2,
                zorder=zord,
                label=f"{clbl} (N={n_tot:,})",
            )
            tracker.record_line(f"fig01a_{ckey}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            y_min_a = min(y_min_a, float(np.nanmin(np.maximum(py - el, py * 0.5))))
            y_max_a = max(y_max_a, float(np.nanmax(py + eh)))

    ax_a.set_yscale("log")
    ax_a.set_ylim(min(y_floor_a, y_min_a * 0.62), max(2.2, y_max_a * 2.5))
    ax_a.set_ylabel(r"Relative Curvature Resolution $p_{\mathrm{truth}}\,\sigma(q/p)$ ($\mathrm{IQR}_{68}/2$)")
    ax_a.set_title(
        "6-Curve Gluckstern–Billoir Resolution Proof: 3-Station vs Fixed 4-Station (IFT + 18.05 $X_0$ Pb)\n"
        r"Muon Gun $10$–$5000$ GeV, Good95, FASER Frame F, Truth Ref: Entrance $p_{\mathrm{truth}}$ (3ST: S1, 4ST: IFT), 95% Bootstrap CIs",
        pad=9,
    )
    ax_a.grid(True, which="major", alpha=0.28)
    ax_a.grid(True, which="minor", alpha=0.10)
    _safe_legend(
        ax_a,
        frameon=True,
        facecolor="white",
        framealpha=0.94,
        edgecolor="#cbd5e1",
        loc="upper left",
        ncol=2,
        fontsize=7.0,
    )
    n3_r = entries_by_curve.get("3st_rot_kf", 0)
    n4_r = entries_by_curve.get("4st_rot_kf", 0)
    _stamp(
        ax_a,
        use_fms,
        "Simulation Internal",
        f"S13-B1 3ST (N={n3_r:,}) + S14-B1 Fixed 4ST (N={n4_r:,})",
        loc="lower right",
        fontsize=7.9,
        opaque_box=True,
    )

    # ---- Panel B: CRLB Sanity eta = sigma_obs / sigma_CRLB,2b (log y-scale for 1.0..6.5+ range) ----
    ax_b.axhline(1.0, color="#1f2937", ls="--", lw=1.25, zorder=3)
    eta_lo = 0.95
    eta_hi = 1.55
    for ckey, clbl, col, mk, ls, mfc, ms, lw, zord in emp_specs:
        by_e = curves.get(ckey, {}).get("by_energy", {})
        px, py, el, eh, _ = _extract_energy_series(by_e, _extract_eta_ci)
        if px.size > 0:
            m_pos = py > 0.0
            px, py, el, eh = px[m_pos], py[m_pos], el[m_pos], eh[m_pos]
        if px.size > 0:
            eb = ax_b.errorbar(
                px,
                py,
                yerr=[el, eh],
                fmt=f"{mk}{ls}",
                color=col,
                mfc=mfc,
                mew=1.2,
                ms=ms - 0.4,
                lw=lw - 0.1,
                capsize=2.0,
                zorder=zord,
                label=clbl,
            )
            tracker.record_line(f"fig01b_eta_{ckey}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            eta_lo = min(eta_lo, float(np.nanmin(np.maximum(py - el, py * 0.5))))
            eta_hi = max(eta_hi, float(np.nanmax(py + eh)))

    ax_b.set_yscale("log")
    y_bot_b = min(0.80, max(0.30, eta_lo * 0.85))
    y_top_b = max(2.2, eta_hi * 1.95)
    ax_b.axhspan(y_bot_b, 1.0, color="#D55E00", alpha=0.085, zorder=1, label="CRLB Violation Zone (< 1.00)")
    ax_b.axhspan(1.10, 1.28, color=c_4st_green, alpha=0.07, zorder=1, label="Expected Rotated Band (1.10–1.28)")
    ax_b.set_ylim(y_bot_b, y_top_b)
    b_ticks = [t for t in (0.5, 0.8, 1.0, 1.2, 1.5, 2.0, 3.0, 5.0, 8.0, 10.0, 15.0) if y_bot_b <= t <= y_top_b]
    if b_ticks:
        ax_b.set_yticks(b_ticks)
        ax_b.yaxis.set_major_formatter(FormatStrFormatter("%.1f"))
        ax_b.yaxis.set_minor_formatter(NullFormatter())
    ax_b.set_ylabel(r"CRLB Ratio $\eta = \sigma_{\mathrm{obs}} / \sigma_{\mathrm{CRLB,2b}}$")
    ax_b.grid(True, which="major", alpha=0.26)
    _safe_legend(
        ax_b,
        frameon=True,
        facecolor="white",
        framealpha=0.93,
        edgecolor="#cbd5e1",
        loc="upper left",
        ncol=3,
        fontsize=6.9,
    )

    # ---- Panel C: Paired Ratios (Rot/Unrot for 3ST & 4ST + 4ST Rot / 3ST Rot & Theory) ----
    ax_c.axhline(1.0, color="#1f2937", ls="--", lw=1.25, zorder=3)
    ax_c.axvspan(500.0, 1200.0, color="#E69F00", alpha=0.09, zorder=1, label="Pb-Screening Crossover (~0.5–1 TeV)")
    c_lo = 0.22
    c_hi = 1.14

    # Theory 4ST / 3ST CRLB ratio curve
    crlb_rat = paired.get("fourst_over_threest_crlb", {})
    p_cr = np.asarray(crlb_rat.get("p_grid_GeV") or [], dtype=np.float64)
    y_cr_raw = crlb_rat.get("dense_ratios", {}).get("L2b_width") or []
    if p_cr.size > 1 and len(y_cr_raw) == p_cr.size:
        y_cr = np.asarray([float(v) if v is not None else np.nan for v in y_cr_raw], dtype=np.float64)
        m_cr = np.isfinite(p_cr) & np.isfinite(y_cr)
        if np.sum(m_cr) > 1:
            ln_cr = ax_c.plot(
                p_cr[m_cr],
                y_cr[m_cr],
                color=c_4st_green,
                ls="-",
                lw=2.1,
                zorder=4,
                label="[Theory] 4ST / 3ST CRLB (L2b-width)",
            )
            tracker.record_line("fig01c_4st_over_3st_crlb_theory", ln_cr, p_cr[m_cr], y_cr[m_cr])
            c_lo = min(c_lo, float(np.nanmin(y_cr[m_cr])))
            c_hi = max(c_hi, float(np.nanmax(y_cr[m_cr])))

    ratio_specs = [
        ("rot_over_unrot_3st_kf", "3ST Rot / Unrot (Paired)", c_3st_blue, "o", "-", 5.0, 1.5, 6),
        ("rot_over_unrot_4st_kf", "4ST Rot / Unrot (Paired)", c_4st_crimson, "s", "-", 5.0, 1.55, 7),
        (
            "fourst_over_threest_rot_kf_paired",
            "4ST Rot / 3ST Rot (Paired)",
            c_purple,
            "D",
            "-",
            5.0,
            1.55,
            6,
        ),
    ]
    for rkey, rlbl, col, mk, ls, ms, lw, zord in ratio_specs:
        node = paired.get(rkey)
        if rkey == "fourst_over_threest_rot_kf_paired" and (not node or not node.get("by_energy")):
            node = paired.get("fourst_over_threest_rot_kf") or paired.get("fourst_over_threest_rot_kf_unpaired")
        by_e = (node or {}).get("by_energy", {})
        px, py, el, eh, n_p = _extract_energy_series(by_e, lambda r: _ci_triple(r.get("iqr68_ratio")))
        if px.size > 0:
            lbl_n = f"{rlbl} (N={n_p:,})" if n_p > 0 else rlbl
            eb = ax_c.errorbar(
                px,
                py,
                yerr=[el, eh],
                fmt=f"{mk}{ls}",
                color=col,
                ms=ms,
                lw=lw,
                capsize=2.1,
                zorder=zord,
                label=lbl_n,
            )
            tracker.record_line(f"fig01c_{rkey}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            c_lo = min(c_lo, float(np.nanmin(py - el)))
            c_hi = max(c_hi, float(np.nanmax(py + eh)))

    _format_log_p_axis(ax_c, (8.5, 6200.0))
    ax_c.set_ylim(max(0.0, c_lo - 0.12), max(1.15, c_hi + 0.14))
    ax_c.set_xlabel(
        r"Truth Momentum at Station Entrance $p_{\mathrm{truth}}$ [GeV] (3ST: S1, 4ST: IFT; Good95, FASER Frame F)"
    )
    ax_c.set_ylabel(r"Paired $\mathrm{IQR}_{68}/2$ Ratio")
    ax_c.grid(True, which="major", alpha=0.26)
    _safe_legend(
        ax_c,
        frameon=True,
        facecolor="white",
        framealpha=0.93,
        edgecolor="#cbd5e1",
        loc="lower left",
        ncol=2,
        fontsize=6.8,
        borderpad=0.35,
        labelspacing=0.30,
        handletextpad=0.5,
    )

    fig.subplots_adjust(left=0.085, right=0.975, top=0.935, bottom=0.06, hspace=0.075)
    plotted_tables["fig01_6curve_gluckstern_hero"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig01_6curve_gluckstern_hero",
        "6-Curve Gluckstern-Billoir Resolution Proof (3ST & Fixed 4ST, CRLB Sanity & Paired Ratios)",
        "Roadmap §3.4 Fig 1",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 2: 4-Panel Before (17d5d485) vs After Stage 14 Fix
# ---------------------------------------------------------------------------


def _extract_bva_series(
    arm_by_e: Mapping[str, Any],
    side: str,
    extractor: Callable[[Mapping[str, Any]], tuple[float | None, float | None, float | None]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    pts: list[tuple[float, float, float, float]] = []
    tot_n = 0
    for ek, row in sorted(arm_by_e.items(), key=lambda kv: float(kv[0])):
        pt = row.get(side)
        if not isinstance(pt, Mapping):
            continue
        p = _safe_float(pt.get("beam_p_GeV", row.get("beam_p_GeV", ek)))
        if p is None:
            continue
        tot_n += int(pt.get("n_selected", 0) or 0)
        val, elo, ehi = extractor(pt)
        fv = _safe_float(val)
        if fv is not None:
            pts.append((p, fv, _safe_float(elo) or 0.0, _safe_float(ehi) or 0.0))
    if not pts:
        empty = np.array([], dtype=np.float64)
        return empty, empty, empty, empty, tot_n
    arr = np.asarray(pts, dtype=np.float64)
    return arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], tot_n


def plot_fig02_4st_before_vs_after(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(14.8, 10.6))

    bva_arms = summary.get("before_vs_after_4st", {}).get("arms", {})
    fwd_kf = bva_arms.get("rot_4st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    fwd_ckf = bva_arms.get("rot_4st_fwd__pre_refit_ckf", {}).get("by_energy", {})
    bwd_kf = bva_arms.get("rot_4st_bwd__post_refit_ckf1", {}).get("by_energy", {})
    mrg_kf = bva_arms.get("rot_4st_fwd__merge_ckf1", {}).get("by_energy", {})
    paired = summary.get("paired_ratios", {})

    c_blue = _c("faser:blue", use_fms)
    c_green = _c("faser:green", use_fms)
    c_orange = _c("faser:orange", use_fms)
    c_purple = _c("faser:purple", use_fms)
    c_crimson = "#c81e1e"
    c_gray = _c("faser:gray", use_fms)

    # ---- Panel (a): IQR68 Post-Refit KF1 & Pre-Refit CKF (Before vs After) ----
    ax = axes[0, 0]
    y_min_2a = 0.008
    y_max_2a = 0.50
    p_4t, y_4t = _extract_theory_curve(
        summary.get("six_curves", {}).get("curves", {}).get("4st_crlb_l2b_width", {}), "L2b_width"
    )
    if p_4t.size > 1:
        ln_4t = ax.plot(p_4t, y_4t, color=c_green, ls="-", lw=1.9, alpha=0.85, label="4ST Theory Bound (L2b-width)")
        tracker.record_line("fig02a_4st_crlb", ln_4t, p_4t, y_4t)
        y_min_2a = min(y_min_2a, float(np.min(y_4t)))
        y_max_2a = max(y_max_2a, float(np.max(y_4t)))

    pa_specs = [
        (fwd_kf, "before_17d5d485", "Before (17d5d485) Post-Refit KF1 [IFT stripped]", c_gray, "o", "--", "white", 5.2, 1.45),
        (fwd_kf, "after_stage14", "After Fix Post-Refit KF1 [24 hits kept]", c_crimson, "s", "-", c_crimson, 5.4, 1.65),
        (fwd_ckf, "before_17d5d485", "Before (17d5d485) Pre-Refit CKF", c_orange, "^", ":", "white", 4.9, 1.30),
        (fwd_ckf, "after_stage14", "After Fix Pre-Refit CKF", c_blue, "D", "-.", c_blue, 4.7, 1.35),
    ]
    n_aft_kf = 0
    for arm_d, side, lbl, col, mk, ls, mfc, ms, lw in pa_specs:
        px, py, el, eh, n_tot = _extract_bva_series(arm_d, side, lambda r: _ci_triple(r.get("iqr68")))
        if arm_d is fwd_kf and side == "after_stage14":
            n_aft_kf = n_tot
        if px.size > 0:
            m_pos = py > 0.0
            px, py, el, eh = px[m_pos], py[m_pos], el[m_pos], eh[m_pos]
        if px.size > 0:
            eb = ax.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}{ls}", color=col, mfc=mfc, mew=1.2,
                ms=ms, lw=lw, capsize=2.0, label=f"{lbl} (N={n_tot:,})",
            )
            tracker.record_line(f"fig02a_{'kf' if arm_d is fwd_kf else 'ckf'}_{side}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            y_min_2a = min(y_min_2a, float(np.nanmin(np.maximum(py - el, py * 0.5))))
            y_max_2a = max(y_max_2a, float(np.nanmax(py + eh)))

    # Data-driven recovery callout at 1 TeV & 5 TeV
    rec_lines: list[str] = []
    for p_tag, p_lbl in (("1000", "1 TeV"), ("5000", "5 TeV")):
        rat = _safe_float((fwd_kf.get(p_tag, {}).get("iqr68_after_over_before") or {}).get("value"))
        if rat is not None and rat > 0.0:
            rec_lines.append(f"{p_lbl}: {1.0 / rat:.2f}x recovery")
    if rec_lines:
        ax.text(
            0.97, 0.05, "Post-Refit KF1 Recovery:\n" + "\n".join(rec_lines),
            transform=ax.transAxes, ha="right", va="bottom", fontsize=7.6, weight="bold",
            bbox={"boxstyle": "round,pad=0.32", "facecolor": "#fef2f2", "edgecolor": "#fca5a5"},
        )

    _format_log_p_axis(ax, (8.5, 6200.0))
    ax.set_yscale("log")
    ax.set_ylim(max(1.0e-4, min(0.0055, y_min_2a * 0.65)), max(1.1, y_max_2a * 2.4))
    ax.set_xlabel(r"Truth Momentum at IFT Entrance $p_{\mathrm{truth,IFT}}$ [GeV]")
    ax.set_ylabel(r"Relative Resolution $p_{\mathrm{truth}}\,\sigma(q/p)$ ($\mathrm{IQR}_{68}/2$)")
    ax.set_title("(a) 4ST Resolution: Post-Refit KF1 & Pre-Refit CKF (Before vs After)")
    ax.grid(True, which="major", alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="upper left", fontsize=6.6)

    # ---- Panel (b): Curvature Pull Width (Before vs After) ----
    ax = axes[0, 1]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    ax.axhspan(0.95, 1.15, color=c_green, alpha=0.09, label="High-p Gate Band [0.95, 1.15]")
    lo_b, hi_b = 0.80, 1.45
    pb_specs = [
        (fwd_kf, "before_17d5d485", "Before (17d5d485) KF1 Pull IQR68/2", c_gray, "o", "--", "white", 5.2, 1.5),
        (fwd_kf, "after_stage14", "After Fix KF1 Pull IQR68/2", c_crimson, "s", "-", c_crimson, 5.4, 1.65),
        (fwd_ckf, "before_17d5d485", "Before (17d5d485) CKF Pull IQR68/2", c_orange, "^", ":", "white", 4.8, 1.3),
        (fwd_ckf, "after_stage14", "After Fix CKF Pull IQR68/2", c_blue, "D", "-.", c_blue, 4.7, 1.35),
    ]
    for arm_d, side, lbl, col, mk, ls, mfc, ms, lw in pb_specs:
        px, py, el, eh, _ = _extract_bva_series(arm_d, side, lambda r: _ci_triple((r.get("pull") or {}).get("iqr68")))
        if px.size > 0:
            eb = ax.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}{ls}", color=col, mfc=mfc, mew=1.2,
                ms=ms, lw=lw, capsize=2.0, label=lbl,
            )
            tracker.record_line(f"fig02b_pull_{'kf' if arm_d is fwd_kf else 'ckf'}_{side}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_b = min(lo_b, float(np.nanmin(py - el)))
            hi_b = max(hi_b, float(np.nanmax(py + eh)))

    _format_log_p_axis(ax, (8.5, 6200.0))
    span_2b = max(0.5, hi_b - lo_b)
    ax.set_ylim(max(0.0, lo_b - 0.12 - 0.14 * span_2b), max(1.45, hi_b * 1.18))
    ax.set_xlabel(r"Truth Momentum at IFT Entrance $p_{\mathrm{truth,IFT}}$ [GeV]")
    ax.set_ylabel(r"Pull Width $\mathrm{IQR}_{68}/2\,[(q/p_{\mathrm{fit}}-q/p_{\mathrm{true}})/\sigma_{\mathrm{KF}}]$")
    ax.set_title("(b) Curvature Pull Calibration (Pb Misplacement Fix B2)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="upper right", fontsize=6.9)
    _stamp(ax, use_fms, "Simulation Internal", f"4ST Good95 (N_after={n_aft_kf:,})", loc="lower right", fontsize=7.4, opaque_box=True)

    # ---- Panel (c): Mean IFT Measurements n_ift & Mean Outliers n_outliers ----
    ax = axes[1, 0]
    ax_r = ax.twinx()
    ax.tick_params(axis="y", right=False, which="both")
    ax_r.tick_params(axis="y", left=False, which="both")

    ax.axhline(5.4, color=c_blue, ls=":", lw=1.15, alpha=0.75, label=r"Gate $\langle n_{\mathrm{IFT}} \rangle > 5.4$ [left]")
    # Left axis: n_ift
    for side, lbl, mk, ls, mfc in (
        ("before_17d5d485", r"Before (17d5d485) KF1 $\langle n_{\mathrm{IFT}} \rangle$ [left]", "o", "--", "white"),
        ("after_stage14", r"After Fix KF1 $\langle n_{\mathrm{IFT}} \rangle$ [left]", "s", "-", c_blue),
    ):
        px, py, _, _, _ = _extract_bva_series(fwd_kf, side, lambda r: (_safe_float(r.get("n_ift")), 0.0, 0.0))
        if px.size > 0:
            ln = ax.plot(px, py, color=c_blue, marker=mk, ls=ls, mfc=mfc, mew=1.25, ms=5.3, lw=1.6, label=lbl)
            tracker.record_line(f"fig02c_n_ift_{side}", ln, px, py)

    # Right axis: n_outliers
    max_out = 0.75
    for side, lbl, mk, ls, mfc in (
        ("before_17d5d485", r"Before (17d5d485) KF1 $\langle n_{\mathrm{outliers}} \rangle$ [right]", "^", "--", "white"),
        ("after_stage14", r"After Fix KF1 $\langle n_{\mathrm{outliers}} \rangle$ [right]", "v", "-", c_crimson),
    ):
        px, py, _, _, _ = _extract_bva_series(fwd_kf, side, lambda r: (_safe_float(r.get("n_outliers")), 0.0, 0.0))
        if px.size > 0:
            ln = ax_r.plot(px, py, color=c_crimson, marker=mk, ls=ls, mfc=mfc, mew=1.25, ms=5.3, lw=1.55, label=lbl)
            tracker.record_line(f"fig02c_n_outliers_{side}", ln, px, py)
            max_out = max(max_out, float(np.nanmax(py)))

    _format_log_p_axis(ax, (8.5, 6200.0))
    ax.set_ylim(-0.35, 7.6)
    top_r = max(0.80, max_out * 1.48)
    ax_r.set_ylim(-0.10 * top_r, top_r)
    ax.set_xlabel(r"Truth Momentum at IFT Entrance $p_{\mathrm{truth,IFT}}$ [GeV]")
    ax.set_ylabel(r"Mean IFT Measurements $\langle n_{\mathrm{IFT}} \rangle$ per Track", color=c_blue)
    ax_r.set_ylabel(r"Mean Outliers $\langle n_{\mathrm{outliers}} \rangle$ per Track", color=c_crimson)
    ax.set_title(r"(c) IFT Hit Retention ($\langle n_{\mathrm{IFT}} \rangle$) & Outlier Rejection ($\langle n_{\mathrm{outliers}} \rangle$)")
    ax.grid(True, alpha=0.25)
    # Combined legend
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax_r.get_legend_handles_labels()
    _safe_legend(
        ax, h1 + h2, l1 + l2, frameon=True, facecolor="white", framealpha=0.93,
        edgecolor="#cbd5e1", loc="center right", fontsize=6.7,
    )

    # ---- Panel (d): 1 - lambda Pb dE/dx Closure + bwd/fwd & merge/fwd Parity ----
    ax = axes[1, 1]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    ax.axhspan(0.995, 1.005, color=c_blue, alpha=0.14, label=r"$1-\lambda$ Gate $1.000 \pm 0.005$")
    ax.axhspan(0.97, 1.03, color=c_green, alpha=0.07, label=r"bwd/fwd Parity Band $1.00 \pm 0.03$")
    lo_d, hi_d = 0.90, 1.18

    # 1 - lambda Before & After
    for side, lbl, mk, ls, mfc in (
        ("before_17d5d485", r"Before (17d5d485): $1-\lambda$ Pb $dE/dx$", "o", "--", "white"),
        ("after_stage14", r"After Fix: $1-\lambda$ Pb $dE/dx$", "s", "-", c_blue),
    ):
        px, py, el, eh, _ = _extract_bva_series(fwd_kf, side, lambda r: _ci_triple(r.get("one_minus_lambda")))
        if px.size > 0:
            eb = ax.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}{ls}", color=c_blue, mfc=mfc, mew=1.2,
                ms=4.8, lw=1.45, capsize=2.0, label=lbl,
            )
            tracker.record_line(f"fig02d_one_minus_lambda_{side}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_d = min(lo_d, float(np.nanmin(py - el)))
            hi_d = max(hi_d, float(np.nanmax(py + eh)))

    # bwd/fwd & merge/fwd Before (computed from before_17d5d485 arms) vs After (paired_ratios)
    for tag, arm_num_d, pair_key, lbl_b, lbl_a, col_b, col_a, mk_b, mk_a in (
        (
            "bwd_over_fwd",
            bwd_kf,
            "bwd_over_fwd_4st_kf",
            "Before (17d5d485): bwd / fwd (KF1)",
            "After Fix: bwd / fwd (Paired KF1)",
            c_orange,
            c_crimson,
            "^",
            "^",
        ),
        (
            "merge_over_fwd",
            mrg_kf,
            "merge_over_fwd_4st_kf",
            "Before (17d5d485): merge / fwd (KF1)",
            "After Fix: merge / fwd (Paired KF1)",
            c_purple,
            c_green,
            "v",
            "D",
        ),
    ):
        # Before ratio from before_17d5d485 curves
        pts_bef: list[tuple[float, float, float, float]] = []
        for ek in sorted(set(arm_num_d.keys()) & set(fwd_kf.keys()), key=lambda s: float(s)):
            n_pt = arm_num_d[ek].get("before_17d5d485")
            d_pt = fwd_kf[ek].get("before_17d5d485")
            if isinstance(n_pt, Mapping) and isinstance(d_pt, Mapping):
                rv, rel, reh = _compute_unpaired_ratio(n_pt.get("iqr68"), d_pt.get("iqr68"))
                if rv is not None:
                    pts_bef.append((float(ek), rv, rel or 0.0, reh or 0.0))
        if pts_bef:
            arr_b = np.asarray(pts_bef, dtype=np.float64)
            eb_b = ax.errorbar(
                arr_b[:, 0], arr_b[:, 1], yerr=[arr_b[:, 2], arr_b[:, 3]],
                fmt=f"{mk_b}:", color=col_b, mfc="white", mew=1.2, ms=4.8, lw=1.3, capsize=1.9, label=lbl_b,
            )
            tracker.record_line(
                f"fig02d_{tag}_before", eb_b, arr_b[:, 0], arr_b[:, 1], ref_err_lo=arr_b[:, 2], ref_err_hi=arr_b[:, 3]
            )
            lo_d = min(lo_d, float(np.nanmin(arr_b[:, 1] - arr_b[:, 2])))
            hi_d = max(hi_d, float(np.nanmax(arr_b[:, 1] + arr_b[:, 3])))

        # After paired ratio
        by_e_p = paired.get(pair_key, {}).get("by_energy", {})
        px_a, py_a, el_a, eh_a, _ = _extract_energy_series(by_e_p, lambda r: _ci_triple(r.get("iqr68_ratio")))
        if px_a.size > 0:
            eb_a = ax.errorbar(
                px_a, py_a, yerr=[el_a, eh_a],
                fmt=f"{mk_a}-", color=col_a, ms=4.9, lw=1.55, capsize=2.0, label=lbl_a,
            )
            tracker.record_line(f"fig02d_{tag}_after", eb_a, px_a, py_a, ref_err_lo=el_a, ref_err_hi=eh_a)
            lo_d = min(lo_d, float(np.nanmin(py_a - el_a)))
            hi_d = max(hi_d, float(np.nanmax(py_a + eh_a)))

    _format_log_p_axis(ax, (8.5, 6200.0))
    ax.set_ylim(max(0.0, lo_d - 0.06), max(1.18, hi_d + 0.10))
    ax.set_xlabel(r"Truth Momentum at IFT Entrance $p_{\mathrm{truth,IFT}}$ [GeV]")
    ax.set_ylabel(r"Ratio ($1-\lambda$, bwd/fwd, merge/fwd)")
    ax.set_title(r"(d) Pb $dE/dx$ Closure ($1-\lambda$) & bwd/fwd, merge/fwd Parity (B2 + B4/B6)")
    ax.grid(True, alpha=0.25)
    _safe_legend(
        ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1",
        loc="upper left", ncol=2, fontsize=6.4,
    )

    fig.suptitle(
        "4-Station (IFT + Pb) Tracking Fix Impact: Before (17d5d485 S13-B2) vs After (Stage 14 S14-B1)\n"
        r"Muon Gun $10$–$5000$ GeV, Good95, FASER Frame F, Ref: IFT Entrance $p_{\mathrm{truth,IFT}}$",
        fontsize=11.4,
        y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig02_4st_before_vs_after"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig02_4st_before_vs_after",
        "4-Station Before (17d5d485) vs After Stage 14 Fix: Resolution, Pull, IFT Retention & Parity",
        "Roadmap §3.4 Fig 2",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 3: 4-Panel 4-ST Golden Sanity & CRLB Audit + L0->L3 Waterfall
# ---------------------------------------------------------------------------


_WF_4ST_PRETTY: dict[str, str] = {
    "L0_4st_uniform": "L0 Uniform\n4ST",
    "L1_4st_pb": "L1 4ST\n+ 18.05 $X_0$ Pb",
    "L2a_G4": "L2a 3D Field\n& G4 Mat.",
    "L2b_width": "L2b Width\n(2-Strip)",
    "L2b_sandwich": "L2b Misspec.\nSandwich",
    "L3_calypso_4st_fixed": "L3 Calypso\n4ST Fixed",
}


def plot_fig03_4st_golden_sanity(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(15.0, 10.6))

    curves = summary.get("six_curves", {}).get("curves", {})
    c4_rot = curves.get("4st_rot_kf", {}).get("by_energy", {})
    c4_unrot = curves.get("4st_unrot_kf", {}).get("by_energy", {})
    paired = summary.get("paired_ratios", {})

    c_blue = _c("faser:blue", use_fms)
    c_green = _c("faser:green", use_fms)
    c_orange = "#d97706"
    c_crimson = "#c81e1e"
    c_purple = _c("faser:purple", use_fms)

    # ---- Panel (a): kappa_KF (0.97-1.03 target band) ----
    ax = axes[0, 0]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    ax.axhspan(0.97, 1.03, color=c_green, alpha=0.14, label=r"Target Band $1.00 \pm 0.03$")
    ax.axhspan(0.94, 1.06, color=c_blue, alpha=0.06, label=r"G-B1-FULL Gate $[0.94, 1.06]$ ($\geq 40$ GeV)")
    lo_a, hi_a = 0.90, 1.12
    n4_tot = 0

    if c4_rot:
        px, py, el, eh, n4_tot = _extract_energy_series(
            c4_rot, lambda r: _ci_triple((r.get("kappa_KF") or {}).get("mean"))
        )
        if px.size > 0:
            eb = ax.errorbar(
                px, py, yerr=[el, eh], fmt="s-", color=c_crimson, ms=5.2, lw=1.6, capsize=2.2,
                label=rf"4ST Rot KF1 Mean $\kappa_{{\mathrm{{KF}}}}$ (N={n4_tot:,})",
            )
            tracker.record_line("fig03a_kappa_4st_rot_mean", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_a = min(lo_a, float(np.nanmin(py - el)))
            hi_a = max(hi_a, float(np.nanmax(py + eh)))

        pxm, pym, _, _, _ = _extract_energy_series(
            c4_rot, lambda r: (_safe_float((r.get("kappa_KF") or {}).get("median")), 0.0, 0.0)
        )
        if pxm.size > 0:
            ln = ax.plot(
                pxm, pym, "o--", color=c_blue, mfc="white", mew=1.2, ms=4.5, lw=1.25,
                label=r"4ST Rot KF1 Median $\kappa_{\mathrm{KF}}$",
            )
            tracker.record_line("fig03a_kappa_4st_rot_median", ln, pxm, pym)
            lo_a = min(lo_a, float(np.nanmin(pym)))
            hi_a = max(hi_a, float(np.nanmax(pym)))

    if c4_unrot:
        pxu, pyu, elu, ehu, n4_u = _extract_energy_series(
            c4_unrot, lambda r: _ci_triple((r.get("kappa_KF") or {}).get("mean"))
        )
        if pxu.size > 0:
            eb_u = ax.errorbar(
                pxu, pyu, yerr=[elu, ehu], fmt="^:", color=c_orange, mfc="white", mew=1.2,
                ms=4.8, lw=1.35, capsize=2.0, label=rf"4ST Unrot KF1 Mean $\kappa_{{\mathrm{{KF}}}}$ (N={n4_u:,})",
            )
            tracker.record_line("fig03a_kappa_4st_unrot_mean", eb_u, pxu, pyu, ref_err_lo=elu, ref_err_hi=ehu)
            lo_a = min(lo_a, float(np.nanmin(pyu - elu)))
            hi_a = max(hi_a, float(np.nanmax(pyu + ehu)))

    _format_log_p_axis(ax, (8.5, 6200.0))
    ax.set_ylim(max(0.0, lo_a - 0.06), max(1.12, hi_a + 0.12))
    ax.set_xlabel(r"Truth Momentum at IFT Entrance $p_{\mathrm{truth,IFT}}$ [GeV]")
    ax.set_ylabel(r"Kalman Honesty $\kappa_{\mathrm{KF}} = \langle \sigma_{\mathrm{KF}} \rangle / \sigma_{\mathrm{L2a\mathrm{-}ACTS}}$")
    ax.set_title(r"(a) 4-ST Covariance Honesty $\kappa_{\mathrm{KF}}$ (Zero Prior Shrinkage)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="upper right", fontsize=6.7)
    _stamp(ax, use_fms, "Simulation Internal", f"S14-B1 4ST Good95 (N={n4_tot:,})", loc="upper left", fontsize=7.5, opaque_box=True)

    # ---- Panel (b): 1 - lambda & mu+/mu- Charge Symmetry ----
    ax = axes[0, 1]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    ax.axhspan(0.995, 1.005, color=c_blue, alpha=0.12, label=r"$1-\lambda$ Gate $1.000 \pm 0.005$ (15–100 GeV)")
    lo_b, hi_b = 0.92, 1.08

    if c4_rot:
        for cid, extractor, lbl, col, mk, ls, mfc in (
            ("fig03b_one_minus_lambda_core", lambda r: _ci_triple(r.get("one_minus_lambda")), r"4ST Rot $1-\lambda(p)$ ($3\sigma$-core)", c_crimson, "s", "-", c_crimson),
            ("fig03b_one_minus_lambda_med", lambda r: _ci_triple(r.get("one_minus_lambda_median")), r"4ST Rot $1-\lambda(p)$ (median)", c_blue, "o", "--", "white"),
            ("fig03b_mu_pos_over_neg", lambda r: _ci_triple(r.get("mu_pos_over_neg")), r"4ST Rot $\sigma(\mu^+)/\sigma(\mu^-)$ ($\mathrm{IQR}_{68}/2$)", c_green, "D", "-.", c_green),
        ):
            px, py, el, eh, _ = _extract_energy_series(c4_rot, extractor)
            if px.size > 0:
                eb = ax.errorbar(
                    px, py, yerr=[el, eh], fmt=f"{mk}{ls}", color=col, mfc=mfc, mew=1.2,
                    ms=4.9, lw=1.5, capsize=2.0, label=lbl,
                )
                tracker.record_line(cid, eb, px, py, ref_err_lo=el, ref_err_hi=eh)
                lo_b = min(lo_b, float(np.nanmin(py - el)))
                hi_b = max(hi_b, float(np.nanmax(py + eh)))

    _format_log_p_axis(ax, (8.5, 6200.0))
    ax.set_ylim(max(0.0, lo_b - 0.04), max(1.08, hi_b + 0.08))
    ax.set_xlabel(r"Truth Momentum at IFT Entrance $p_{\mathrm{truth,IFT}}$ [GeV]")
    ax.set_ylabel(r"Shrinkage Slope $1-\lambda(p)$ & $\sigma(\mu^+)/\sigma(\mu^-)$")
    ax.set_title(r"(b) 4-ST Unbiasedness ($1-\lambda$) & $\mu^+/\mu^-$ Charge Symmetry")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="upper right", fontsize=6.9)

    # ---- Panel (c): Pre-Refit CKF vs Post-Refit KF1 Closure (Gap A6 Closed) ----
    ax = axes[1, 0]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    lo_c, hi_c = 0.50, 1.12
    pc_specs = [
        ("rot_over_unrot_4st_ckf", "4ST Rot / Unrot Pre-Refit CKF (Gap A6)", c_blue, "o", "--", "white", 5.1, 1.5),
        ("rot_over_unrot_4st_kf", "4ST Rot / Unrot Post-Refit KF1", c_crimson, "s", "-", c_crimson, 5.2, 1.6),
        ("kf_over_ckf_4st_rot", "4ST Rot Post-Refit KF1 / Pre-Refit CKF", c_green, "D", "-.", c_green, 4.7, 1.4),
        ("kf_over_ckf_4st_unrot", "4ST Unrot Post-Refit KF1 / Pre-Refit CKF", c_orange, "^", ":", "white", 4.8, 1.35),
    ]
    for rkey, rlbl, col, mk, ls, mfc, ms, lw in pc_specs:
        by_e = paired.get(rkey, {}).get("by_energy", {})
        px, py, el, eh, n_p = _extract_energy_series(by_e, lambda r: _ci_triple(r.get("iqr68_ratio")))
        if px.size > 0:
            eb = ax.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}{ls}", color=col, mfc=mfc, mew=1.2,
                ms=ms, lw=lw, capsize=2.0, label=f"{rlbl} (N={n_p:,})",
            )
            tracker.record_line(f"fig03c_{rkey}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_c = min(lo_c, float(np.nanmin(py - el)))
            hi_c = max(hi_c, float(np.nanmax(py + eh)))

    _format_log_p_axis(ax, (8.5, 6200.0))
    ax.set_ylim(max(0.0, lo_c - 0.08), max(1.18, hi_c + 0.14))
    ax.set_xlabel(r"Truth Momentum at IFT Entrance $p_{\mathrm{truth,IFT}}$ [GeV]")
    ax.set_ylabel(r"Paired $\mathrm{IQR}_{68}/2$ Ratio")
    ax.set_title("(c) Pre-Refit CKF vs Post-Refit KF1 Closure (Rot/Unrot & KF/CKF)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="lower left", fontsize=6.7)

    # ---- Panel (d): 4-ST L0 -> L1 -> L2a_G4 -> L2b_width -> L2b_sandwich -> L3 Bridge Waterfall ----
    ax = axes[1, 1]
    wf_regs = summary.get("waterfall_4st", {}).get("regimes", {})
    wf60 = wf_regs.get("ms_dominated_60GeV")
    wf2k = wf_regs.get("meas_dominated_2000GeV")

    if wf60 and wf2k:
        a60 = wf60["anchors"]
        a2k = wf2k["anchors"]
        n_bars = len(a60)
        labels = [_WF_4ST_PRETTY.get(a["key"], a["label"]) for a in a60]
        v60_raw = np.array([float(a["value"]) for a in a60], dtype=np.float64)
        v2k_raw = np.array([float(a["value"]) for a in a2k], dtype=np.float64)

        x = np.arange(n_bars, dtype=np.float64)
        w = 0.36
        b60 = ax.bar(
            x - 0.5 * w, v60_raw * 100.0, width=w, color=c_blue, edgecolor="#1f2937",
            linewidth=0.7, alpha=0.88, label="60 GeV (MS-Dominated)",
        )
        b2k = ax.bar(
            x + 0.5 * w, v2k_raw * 100.0, width=w, color=c_crimson, edgecolor="#1f2937",
            linewidth=0.7, alpha=0.88, label="2000 GeV (Meas.-Dominated)",
        )
        tracker.record_bars("fig03d_waterfall_60GeV", b60, v60_raw, y_scale=100.0)
        tracker.record_bars("fig03d_waterfall_2000GeV", b2k, v2k_raw, y_scale=100.0)

        ax.axvline(n_bars - 1.5, color="#334155", ls="--", lw=1.2, alpha=0.8)
        ymax_d = float(max(np.max(v60_raw), np.max(v2k_raw))) * 100.0 * 1.48
        ax.text(2.0, ymax_d * 0.94, "[THEORETICAL BOUND]", ha="center", va="top", fontsize=7.4, color="#334155", weight="bold")
        ax.text(n_bars - 1.0, ymax_d * 0.94, "Calypso\n4ST MC", ha="center", va="top", fontsize=7.2, color=c_crimson, weight="bold")

        # Value & step-factor annotations
        steps60 = wf60.get("steps", [])
        steps2k = wf2k.get("steps", [])
        for idx_i in range(n_bars):
            y60 = v60_raw[idx_i] * 100.0
            y2k = v2k_raw[idx_i] * 100.0
            t60 = f"{y60:.2f}%" if idx_i == 0 else f"x{steps60[idx_i - 1]['factor']:.2f}\n{y60:.2f}%"
            t2k = f"{y2k:.2f}%" if idx_i == 0 else f"x{steps2k[idx_i - 1]['factor']:.2f}\n{y2k:.2f}%"
            ax.text(x[idx_i] - 0.5 * w, y60 + ymax_d * 0.015, t60, ha="center", va="bottom", fontsize=6.1, color=c_blue, weight="bold")
            ax.text(x[idx_i] + 0.5 * w, y2k + ymax_d * 0.015, t2k, ha="center", va="bottom", fontsize=6.1, color=c_crimson, weight="bold")

        # Closure annotation box
        c60 = wf60["estimators_final"]["iqr68_half"]["closure_abs_diff"]
        c2k = wf2k["estimators_final"]["iqr68_half"]["closure_abs_diff"]
        r60 = wf60.get("l2a_acts_over_g4_ratio")
        r2k = wf2k.get("l2a_acts_over_g4_ratio")
        box_lines = [
            f"Closure |d|: 60G={c60:.1e}, 2T={c2k:.1e}",
        ]
        if r60 is not None and r2k is not None:
            box_lines.append(f"L2a_ACTS/G4: 60G={r60:.3f}, 2T={r2k:.3f}")
        ax.text(
            0.02, 0.97, "\n".join(box_lines), transform=ax.transAxes, ha="left", va="top", fontsize=6.8,
            bbox={"boxstyle": "round,pad=0.30", "facecolor": "#f8fafc", "edgecolor": "#cbd5e1"},
        )

        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=7.0, rotation=18, ha="right")
        ax.set_ylim(0.0, ymax_d)
        _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="upper left", bbox_to_anchor=(0.0, 0.83), fontsize=7.0)
    else:
        ax.text(0.5, 0.5, "Missing 60 GeV or 2000 GeV 4-ST waterfall", ha="center", va="center", transform=ax.transAxes)

    ax.set_ylabel(r"Relative Resolution $p_{\mathrm{truth,IFT}}\,\sigma(q/p)$ [%]")
    ax.set_title(r"(d) 4-ST Bridge Waterfall ($L_0 \to L_1 \to L_{2a} \to L_{2b} \to L_3$) at 60 & 2000 GeV")
    ax.grid(axis="y", alpha=0.25)

    fig.suptitle(
        "4-Station Golden Sanity & CRLB Audit (Stage 14 Fixed IFT + Pb, S14-B1, Good95, FASER Frame F, Ref: IFT Entrance)",
        fontsize=11.4,
        y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig03_4st_golden_sanity"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig03_4st_golden_sanity",
        "4-Station Golden Sanity Audit (kappa_KF, 1-lambda, CKF/KF1 Closure & L0-L3 Waterfall)",
        "Roadmap §3.4 Fig 3",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 4: 4-Panel MC24 4ST Validation (100116 / 100117, 100k Events)
# ---------------------------------------------------------------------------


def plot_fig04_mc24_4st_validation(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(15.0, 10.6))

    mc24 = summary.get("mc24_validation", {})
    deltas = mc24.get("deltas_vs_stage12", {})
    datasets = mc24.get("datasets", {})
    comb_extrap = mc24.get("combined_4st_merge_extrapolation", {})
    tot_mc_ev = int(mc24.get("total_events", 0) or 0)

    c_blue = _c("faser:blue", use_fms)
    c_sky = _c("faser:sky", use_fms)
    c_green = _c("faser:green", use_fms)
    c_orange = "#d97706"
    c_crimson = "#c81e1e"
    c_gray = "#64748b"

    # ---- Panel (a): 4ST Track Reconstruction Efficiency (Before 17d5d485 vs After Fix) ----
    ax = axes[0, 0]
    eff_labels: list[str] = []
    eff_bef: list[float] = []
    eff_aft: list[float] = []
    for dsid, chg in (("100116", r"$\mu^+$"), ("100117", r"$\mu^-$")):
        d_ds = deltas.get(dsid, {})
        for key_type, mkey, short_lbl in (
            ("modes", "4station_ift_forward", "4ST Fwd"),
            ("modes", "4station_ift_backward", "4ST Bwd"),
            ("phys", "4station_ift_merge", "4ST Merge"),
        ):
            rec = d_ds.get(key_type, {}).get(mkey, {})
            eb_v = _safe_float(rec.get("eff_before"))
            ea_v = _safe_float(rec.get("eff_after"))
            if ea_v is None and key_type == "modes":
                ea_v = _safe_float(datasets.get(dsid, {}).get("modes", {}).get(mkey, {}).get("rates", {}).get("single_track_eff", {}).get("rate"))
            if ea_v is None and key_type == "phys":
                ea_v = _safe_float(datasets.get(dsid, {}).get("phys", {}).get(mkey, {}).get("muon_merge_truth", {}).get("eff", {}).get("rate"))
            if eb_v is not None and ea_v is not None:
                eff_labels.append(f"{dsid} ({chg})\n{short_lbl}")
                eff_bef.append(eb_v)
                eff_aft.append(ea_v)

    if eff_labels:
        x = np.arange(len(eff_labels), dtype=np.float64)
        w = 0.36
        b_bef = ax.bar(x - 0.5 * w, np.array(eff_bef) * 100.0, width=w, color=c_gray, edgecolor="#1f2937", lw=0.7, alpha=0.80, label="Before (17d5d485 Stage 12)")
        b_aft = ax.bar(x + 0.5 * w, np.array(eff_aft) * 100.0, width=w, color=c_blue, edgecolor="#1f2937", lw=0.7, alpha=0.92, label="After (Stage 14 Fixed)")
        tracker.record_bars("fig04a_eff_before", b_bef, eff_bef, y_scale=100.0)
        tracker.record_bars("fig04a_eff_after", b_aft, eff_aft, y_scale=100.0)
        for i, (vb, va) in enumerate(zip(eff_bef, eff_aft)):
            dpp = (va - vb) * 100.0
            ax.text(x[i] - 0.5 * w, vb * 100.0 + 0.7, f"{vb * 100.0:.1f}%", ha="center", va="bottom", fontsize=6.6, color="#334155")
            ax.text(x[i] + 0.5 * w, va * 100.0 + 0.7, f"{va * 100.0:.1f}%\n({dpp:+.1f}pp)", ha="center", va="bottom", fontsize=6.5, color=c_blue, weight="bold")
        ax.set_xticks(x)
        ax.set_xticklabels(eff_labels, fontsize=7.4)
        ax.set_ylim(max(0.0, min(eff_bef + eff_aft) * 100.0 - 8.0), min(109.0, max(eff_bef + eff_aft) * 100.0 + 14.5))

    ax.set_ylabel("Single-Track / Merge Efficiency [%]")
    ax.set_title(f"(a) MC24 4ST Efficiency: Before vs After Fix (N={tot_mc_ev:,} evts)")
    ax.grid(axis="y", alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="upper left", ncol=2, fontsize=7.1)

    # ---- Panel (b): 4ST Fake Track Rate (Before vs After) ----
    ax = axes[0, 1]
    fk_labels: list[str] = []
    fk_bef: list[float] = []
    fk_aft: list[float] = []
    for dsid, chg in (("100116", r"$\mu^+$"), ("100117", r"$\mu^-$")):
        d_m = deltas.get(dsid, {}).get("modes", {})
        for mkey, short_lbl in (
            ("4station_ift_forward", "4ST Fwd"),
            ("4station_ift_backward", "4ST Bwd"),
        ):
            rec = d_m.get(mkey, {})
            fb_v = _safe_float(rec.get("fake_rate_before"))
            fa_v = _safe_float(rec.get("fake_rate_after"))
            if fb_v is not None and fa_v is not None:
                fk_labels.append(f"{dsid} ({chg})\n{short_lbl}")
                fk_bef.append(fb_v)
                fk_aft.append(fa_v)

    if fk_labels:
        x = np.arange(len(fk_labels), dtype=np.float64)
        w = 0.35
        b_fb = ax.bar(x - 0.5 * w, np.array(fk_bef) * 100.0, width=w, color=c_orange, edgecolor="#1f2937", lw=0.7, alpha=0.80, label="Before (17d5d485 Stage 12)")
        b_fa = ax.bar(x + 0.5 * w, np.array(fk_aft) * 100.0, width=w, color=c_crimson, edgecolor="#1f2937", lw=0.7, alpha=0.92, label="After (Stage 14 Fixed)")
        tracker.record_bars("fig04b_fake_before", b_fb, fk_bef, y_scale=100.0)
        tracker.record_bars("fig04b_fake_after", b_fa, fk_aft, y_scale=100.0)
        for i, (vb, va) in enumerate(zip(fk_bef, fk_aft)):
            dpp = (va - vb) * 100.0
            ax.text(x[i] - 0.5 * w, vb * 100.0 + 0.35, f"{vb * 100.0:.2f}%", ha="center", va="bottom", fontsize=6.9, color="#92400e", zorder=5)
            ax.text(
                x[i] + 0.5 * w,
                va * 100.0 + 0.35,
                f"{va * 100.0:.2f}%\n({dpp:+.2f}pp)",
                ha="center",
                va="bottom",
                fontsize=6.9,
                color=c_crimson,
                weight="bold",
                zorder=6,
                bbox={"boxstyle": "round,pad=0.14", "facecolor": "white", "edgecolor": "none", "alpha": 0.90},
            )
        ax.axhline(13.0, color="#1f2937", ls="--", lw=1.25, zorder=2, label="G-B2-MC24 Gate (<= 13.0%)")
        ax.set_xticks(x)
        ax.set_xticklabels(fk_labels, fontsize=7.9)
        ax.set_ylim(0.0, max(19.0, max(fk_bef + fk_aft) * 100.0 * 1.40))

    ax.set_ylabel("Fake Track Rate [%]")
    ax.set_title(r"(b) MC24 4ST Fake Rate Reduction (Pb-$\chi^2$ Seeding Fix B3)")
    ax.grid(axis="y", alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="upper right", fontsize=7.0)
    _stamp(ax, use_fms, "Simulation Internal", f"MC24 100116/100117 (N={tot_mc_ev:,})", loc="upper left", fontsize=7.4, opaque_box=True)

    # ---- Panel (c): q/p IQR68/2 vs p_prod Bin (Before vs After) ----
    ax = axes[1, 0]
    x_bins = np.arange(len(P_BIN_LABELS), dtype=np.float64)
    p_bin_specs = [
        ("100116", "4station_ift_forward", "iqr68_before", r"100116 $\mu^+$ 4ST Fwd Before (17d5d485)", c_gray, "o", "--", "white"),
        ("100116", "4station_ift_forward", "iqr68_after", r"100116 $\mu^+$ 4ST Fwd After (Stage 14)", c_crimson, "s", "-", c_crimson),
        ("100117", "4station_ift_forward", "iqr68_before", r"100117 $\mu^-$ 4ST Fwd Before (17d5d485)", c_orange, "^", ":", "white"),
        ("100117", "4station_ift_forward", "iqr68_after", r"100117 $\mu^-$ 4ST Fwd After (Stage 14)", c_blue, "D", "-", c_blue),
    ]
    max_iqr_c = 0.08
    for dsid, mkey, fkey, lbl, col, mk, ls, mfc in p_bin_specs:
        by_p = deltas.get(dsid, {}).get("modes", {}).get(mkey, {}).get("qop_res_by_p", {})
        xs_p, ys_p = [], []
        for idx_p, plbl in enumerate(P_BIN_LABELS):
            v = _safe_float(by_p.get(plbl, {}).get(fkey))
            if v is not None:
                xs_p.append(float(idx_p))
                ys_p.append(v)
        if xs_p:
            xa = np.asarray(xs_p, dtype=np.float64)
            ya = np.asarray(ys_p, dtype=np.float64)
            ln = ax.plot(xa, ya * 100.0, color=col, marker=mk, ls=ls, mfc=mfc, mew=1.25, ms=5.4, lw=1.6, label=lbl)
            tracker.record_line(f"fig04c_{dsid}_{fkey}", ln, xa, ya, y_scale=100.0)
            max_iqr_c = max(max_iqr_c, float(np.max(ya)))

    ax.axvspan(2.5, 4.45, color=c_green, alpha=0.075, label="High-p Gate Region (> 100 GeV)")
    ax.set_xticks(x_bins)
    ax.set_xticklabels([f"{lbl} GeV" for lbl in P_BIN_LABELS], fontsize=7.9)
    ax.set_ylim(0.0, max_iqr_c * 100.0 * 1.32)
    ax.set_xlabel(r"Truth Production Momentum Bin $p_{\mathrm{prod}}$ [GeV]")
    ax.set_ylabel(r"Curvature Resolution $\mathrm{IQR}_{68}/2\,[(q/p_{\mathrm{fit}}-q/p_{\mathrm{true}})/|q/p_{\mathrm{true}}|]$ [%]")
    ax.set_title(r"(c) MC24 4ST $q/p$ Resolution ($\mathrm{IQR}_{68}/2$) vs $p_{\mathrm{prod}}$ (Good95)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="upper left", fontsize=6.7)

    # ---- Panel (d): NtupleDumper VetoNu / VetoStation1 / VetoStation2 / Trig Extrapolation ----
    ax = axes[1, 1]
    st_x = np.arange(len(EXTRAPOLATION_STATIONS), dtype=np.float64)
    w = 0.25
    series_ext: list[tuple[str, str, str, float, list[float], list[float], list[float]]] = []
    for tag, lbl, col, x_off, src_fn in (
        (
            "100116",
            r"100116 $\mu^+$ (All 4ST Merge)",
            c_blue,
            -w,
            lambda st: _wilson_triple(
                datasets.get("100116", {}).get("phys", {}).get("4station_ift_merge", {}).get("extrapolation_telemetry", {}).get("stations", {}).get(st, {}).get("valid_rate")
            ),
        ),
        (
            "100117",
            r"100117 $\mu^-$ (All 4ST Merge)",
            c_sky,
            0.0,
            lambda st: _wilson_triple(
                datasets.get("100117", {}).get("phys", {}).get("4station_ift_merge", {}).get("extrapolation_telemetry", {}).get("stations", {}).get(st, {}).get("valid_rate")
            ),
        ),
        (
            "combined_good95",
            "Combined 100k (Good95)",
            c_green,
            +w,
            lambda st: _pick_wilson_triple(
                comb_extrap.get(st), ("good95_valid_rate", "valid_rate")
            ),
        ),
    ):
        vals, elos, ehis = [], [], []
        ok_all = True
        for st in EXTRAPOLATION_STATIONS:
            rv, rel, reh = src_fn(st)
            if rv is None:
                ok_all = False
                break
            vals.append(rv)
            elos.append(rel or 0.0)
            ehis.append(reh or 0.0)
        if ok_all:
            series_ext.append((tag, lbl, col, x_off, vals, elos, ehis))

    max_ext_top_pct = 100.0
    for tag, lbl, col, x_off, vals, elos, ehis in series_ext:
        va = np.asarray(vals, dtype=np.float64)
        el_a = np.asarray(elos, dtype=np.float64)
        eh_a = np.asarray(ehis, dtype=np.float64)
        bars = ax.bar(
            st_x + x_off,
            va * 100.0,
            width=w,
            yerr=[el_a * 100.0, eh_a * 100.0],
            capsize=2.2,
            color=col,
            edgecolor="#1f2937",
            lw=0.7,
            alpha=0.90,
            label=lbl,
        )
        tracker.record_bars(f"fig04d_extrap_{tag}", bars, va, y_scale=100.0)
        max_ext_top_pct = max(max_ext_top_pct, float(np.nanmax((va + eh_a) * 100.0)))
        if tag == "combined_good95":
            for i, v in enumerate(va):
                ax.text(st_x[i] + x_off, v * 100.0 + 1.4, f"{v * 100.0:.1f}%", ha="center", va="bottom", fontsize=7.0, color="#065f46", weight="bold")

    # Data-driven callout computed from actual measured Veto1/Veto2/Trig valid rates
    v12t_rates: list[float] = []
    for st in ("VetoStation1", "VetoStation2", "Trig"):
        rv, _, _ = _pick_wilson_triple(comb_extrap.get(st), ("valid_rate", "good95_valid_rate"))
        if rv is not None:
            v12t_rates.append(rv * 100.0)
    if v12t_rates:
        min_v12t = min(v12t_rates)
        max_v12t = max(v12t_rates)
        extrap_ok = min_v12t > 95.0
        ext_summary = (
            f"Stage 14 Measured (Veto1/Veto2/Trig): {min_v12t:.1f}%–{max_v12t:.1f}% "
            f"(Gate > 95%: {'PASS' if extrap_ok else 'CHECK'})"
        )
        box_fc = "#ecfdf5" if extrap_ok else "#fef2f2"
        box_ec = "#6ee7b7" if extrap_ok else "#fca5a5"
    else:
        ext_summary = "Stage 14 Measured (Veto1/Veto2/Trig): unavailable (Gate > 95%)"
        box_fc = "#f8fafc"
        box_ec = "#cbd5e1"

    ax.axhline(95.0, color=c_crimson, ls="--", lw=1.35, label="G-B2-MC24 Gate (> 95%)")
    ax.text(
        0.50,
        0.04,
        "Before Fix (17d5d485, B5): Hardcoded Backward -> 0.0% valid on VetoStation1 / VetoStation2 / Trig\n"
        + ext_summary,
        transform=ax.transAxes,
        ha="center",
        va="bottom",
        fontsize=6.9,
        bbox={"boxstyle": "round,pad=0.32", "facecolor": box_fc, "alpha": 0.96, "edgecolor": box_ec},
    )
    ax.set_xticks(st_x)
    ax.set_xticklabels(list(EXTRAPOLATION_STATIONS), fontsize=8.4)
    ax.set_ylim(0.0, max(127.0, max_ext_top_pct + 24.0))
    ax.set_ylabel("NtupleDumper Valid Extrapolation Rate [%]")
    ax.set_title("(d) NtupleDumper 4ST Extrapolation Telemetry (B5 Dynamic Direction; Gate > 95%)")
    ax.grid(axis="y", alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.95, edgecolor="#cbd5e1", loc="upper left", ncol=2, fontsize=6.9)

    fig.suptitle(
        f"MC24 4-Station Validation (DSID 100116 & 100117, N={tot_mc_ev:,} Events): Stage 12 (17d5d485) vs Stage 14 Fix\n"
        r"FASER Frame F, Truth Ref: Production $p_{\mathrm{prod}}$, Good95 & 4ST Merge Telemetry",
        fontsize=11.4,
        y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig04_mc24_4st_validation"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig04_mc24_4st_validation",
        "MC24 100116/100117 100k Validation: 4ST Efficiency, Fake Rate, q/p IQR68 & NtupleDumper Extrapolation",
        "Roadmap §3.4 Fig 4",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 5: 4-Panel 3-ST Regression Parity Proof (S14-B0 vs Frozen S13-B1)
# ---------------------------------------------------------------------------


def plot_fig05_3st_regression_parity(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(14.6, 10.4))

    parity = summary.get("canary_3st_vs_s13_b1_parity", {})
    by_e = parity.get("by_energy", {})
    gate_3st = summary.get("acceptance_gates", {}).get("G-B0-3ST", {})

    c_blue = _c("faser:blue", use_fms)
    c_sky = _c("faser:sky", use_fms)
    c_green = _c("faser:green", use_fms)
    c_crimson = "#c81e1e"

    def _extract_parity_side(
        side: str,
        extractor: Callable[[Mapping[str, Any]], tuple[float | None, float | None, float | None]],
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
        pts: list[tuple[float, float, float, float]] = []
        tot_n = 0
        for ek, row in sorted(by_e.items(), key=lambda kv: float(kv[0])):
            pt = row.get(side)
            if not isinstance(pt, Mapping):
                continue
            p = _safe_float(pt.get("beam_p_GeV", row.get("beam_p_GeV", ek)))
            if p is None:
                continue
            tot_n += int(pt.get("n_selected", 0) or 0)
            val, elo, ehi = extractor(pt)
            fv = _safe_float(val)
            if fv is not None:
                pts.append((p, fv, _safe_float(elo) or 0.0, _safe_float(ehi) or 0.0))
        if not pts:
            empty = np.array([], dtype=np.float64)
            return empty, empty, empty, empty, tot_n
        arr = np.asarray(pts, dtype=np.float64)
        return arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], tot_n

    # ---- Panel (a): 3-ST Efficiency & Delta Efficiency [pp] ----
    ax = axes[0, 0]
    ax_r = ax.twinx()
    ax.tick_params(axis="y", right=False, which="both")
    ax_r.tick_params(axis="y", left=False, which="both")

    p13, e13, el13, eh13, n13 = _extract_parity_side("s13_frozen", lambda r: _wilson_triple(r.get("eff")))
    p14, e14, el14, eh14, n14 = _extract_parity_side("s14_canary", lambda r: _wilson_triple(r.get("eff")))
    if p13.size > 0:
        eb13 = ax.errorbar(
            p13, e13 * 100.0, yerr=[el13 * 100.0, eh13 * 100.0], fmt="o--", color=c_blue,
            mfc="white", mew=1.25, ms=5.5, lw=1.5, capsize=2.3, label=f"Frozen S13-B1 Eff [left] (N={n13:,})",
        )
        tracker.record_line("fig05a_eff_s13", eb13, p13, e13, ref_err_lo=el13, ref_err_hi=eh13, y_scale=100.0)
    if p14.size > 0:
        eb14 = ax.errorbar(
            p14, e14 * 100.0, yerr=[el14 * 100.0, eh14 * 100.0], fmt="s-", color=c_crimson,
            ms=5.5, lw=1.6, capsize=2.3, label=f"S14-B0 Overlay Eff [left] (N={n14:,})",
        )
        tracker.record_line("fig05a_eff_s14", eb14, p14, e14, ref_err_lo=el14, ref_err_hi=eh14, y_scale=100.0)

    pd_e, yd_e, _, _, _ = _extract_energy_series(by_e, lambda r: (_safe_float(r.get("delta_eff_pp")), 0.0, 0.0))
    ax_r.axhspan(-0.5, 0.5, color=c_green, alpha=0.10, label=r"G-B0-3ST Gate $|\Delta\mathrm{Eff}| < 0.5$ pp [right]")
    ax_r.axhline(0.0, color=c_green, ls=":", lw=1.1)
    if pd_e.size > 0:
        ln_de = ax_r.plot(pd_e, yd_e, "D-.", color=c_green, ms=5.0, lw=1.4, label=r"$\Delta\mathrm{Eff}$ (S14 - S13) [right]")
        tracker.record_line("fig05a_delta_eff_pp", ln_de, pd_e, yd_e)

    _format_log_p_axis(ax, (7.2, 7200.0))
    eff_lo_parts: list[np.ndarray] = []
    eff_hi_parts: list[np.ndarray] = []
    if e13.size > 0:
        eff_lo_parts.append((e13 - el13) * 100.0)
        eff_hi_parts.append((e13 + eh13) * 100.0)
    if e14.size > 0:
        eff_lo_parts.append((e14 - el14) * 100.0)
        eff_hi_parts.append((e14 + eh14) * 100.0)
    eff_lo_pct = float(np.nanmin(np.concatenate(eff_lo_parts))) if eff_lo_parts else 95.0
    eff_hi_pct = float(np.nanmax(np.concatenate(eff_hi_parts))) if eff_hi_parts else 99.0
    ax.set_ylim(max(0.0, eff_lo_pct - 4.5), min(102.5, max(eff_hi_pct + 4.5, eff_lo_pct + 10.0)))
    max_de = float(np.max(np.abs(yd_e))) if yd_e.size > 0 else 0.5
    ax_r.set_ylim(-max(1.2, max_de * 2.2), max(1.2, max_de * 2.2))
    ax.set_xlabel(r"Truth Momentum at S1 Entrance $p_{\mathrm{truth,S1}}$ [GeV]")
    ax.set_ylabel("3-ST Reconstruction Efficiency [%]")
    ax_r.set_ylabel(r"$\Delta\mathrm{Eff}$ [pp]", color=c_green)
    ax.set_title("(a) 3-ST Efficiency Parity (S14-B0 Overlay vs Frozen S13-B1)")
    ax.grid(True, alpha=0.25)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax_r.get_legend_handles_labels()
    _safe_legend(ax, h1 + h2, l1 + l2, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="lower right", fontsize=6.6)

    # ---- Panel (b): Mean Measurements <n_meas> Parity ----
    ax = axes[0, 1]
    ax.axhline(18.0, color="#334155", ls=":", lw=1.1, label="Nominal 18 Wafers (3 Stations)")
    p13_m, y13_m, _, _, _ = _extract_parity_side("s13_frozen", lambda r: (_safe_float(r.get("n_meas")), 0.0, 0.0))
    p14_m, y14_m, _, _, _ = _extract_parity_side("s14_canary", lambda r: (_safe_float(r.get("n_meas")), 0.0, 0.0))
    y_nm_all: list[float] = [18.0]
    if p13_m.size > 0:
        ln13m = ax.plot(p13_m, y13_m, "o--", color=c_blue, mfc="white", mew=1.25, ms=5.6, lw=1.55, label=r"Frozen S13-B1 $\langle n_{\mathrm{meas}} \rangle$")
        tracker.record_line("fig05b_n_meas_s13", ln13m, p13_m, y13_m)
        y_nm_all.extend(y13_m.tolist())
    if p14_m.size > 0:
        ln14m = ax.plot(p14_m, y14_m, "s-", color=c_crimson, ms=5.6, lw=1.65, label=r"S14-B0 Overlay $\langle n_{\mathrm{meas}} \rangle$")
        tracker.record_line("fig05b_n_meas_s14", ln14m, p14_m, y14_m)
        y_nm_all.extend(y14_m.tolist())

    _format_log_p_axis(ax, (7.2, 7200.0))
    ax.set_ylim(min(y_nm_all) - 0.65, max(y_nm_all) + 0.65)
    ax.set_xlabel(r"Truth Momentum at S1 Entrance $p_{\mathrm{truth,S1}}$ [GeV]")
    ax.set_ylabel(r"Mean Track Measurements $\langle n_{\mathrm{meas}} \rangle$")
    ax.set_title(r"(b) 3-ST Hit-Count Parity ($\langle n_{\mathrm{meas}} \rangle$)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="lower right", fontsize=7.2)
    _stamp(ax, use_fms, "Simulation Internal", f"3ST Good95 (N_S14={n14:,})", loc="upper right", fontsize=7.5)

    # ---- Panel (c): IQR68 Ratio (S14-B0 / S13-B1) ----
    ax = axes[1, 0]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    ax.axhspan(0.985, 1.015, color=c_green, alpha=0.14, label=r"G-B0-3ST Gate $1.000 \pm 0.015$ ($\pm 1.5\%$)")
    pr_x, pr_y, pr_el, pr_eh, _ = _extract_energy_series(by_e, lambda r: _ci_triple(r.get("iqr68_ratio_s14_over_s13")))
    lo_c, hi_c = 0.96, 1.04
    if pr_x.size > 0:
        eb_r = ax.errorbar(
            pr_x, pr_y, yerr=[pr_el, pr_eh], fmt="s-", color=c_crimson, ms=5.6, lw=1.65, capsize=2.4,
            label=r"$\mathrm{IQR}_{68}(\mathrm{S14\text{-}B0}) / \mathrm{IQR}_{68}(\mathrm{S13\text{-}B1})$",
        )
        tracker.record_line("fig05c_iqr68_ratio_s14_over_s13", eb_r, pr_x, pr_y, ref_err_lo=pr_el, ref_err_hi=pr_eh)
        lo_c = min(lo_c, float(np.nanmin(pr_y - pr_el)))
        hi_c = max(hi_c, float(np.nanmax(pr_y + pr_eh)))
        for p_v, y_v, el_v, eh_v in zip(pr_x, pr_y, pr_el, pr_eh):
            z_sc = _safe_float(by_e.get(f"{p_v:.0f}", {}).get("iqr68_z_score"))
            z_txt = f"z={z_sc:+.2f}" if z_sc is not None else f"{(y_v - 1.0) * 100.0:+.2f}%"
            ci_hi_v = float(y_v + eh_v)
            ci_lo_v = float(y_v - el_v)
            z_bbox = {"boxstyle": "round,pad=0.12", "facecolor": "white", "edgecolor": "none", "alpha": 0.88}
            if 0.94 <= ci_hi_v <= 1.03:
                y_txt = ci_lo_v - 0.006
                ax.text(p_v, y_txt, z_txt, ha="center", va="top", fontsize=7.1, color="#334155", zorder=6, bbox=z_bbox)
                lo_c = min(lo_c, y_txt - 0.025)
            else:
                ax.text(p_v, ci_hi_v + 0.004, z_txt, ha="center", va="bottom", fontsize=7.1, color="#334155", zorder=6, bbox=z_bbox)

    tot_fb = gate_3st.get("total_refit_fallbacks")
    desyncs = gate_3st.get("refit_cursor_desyncs")
    if tot_fb is not None or desyncs is not None:
        g3_passed = bool(gate_3st.get("passed"))
        ax.text(
            0.03, 0.06,
            f"G-B0-3ST Checks: Refit FB = {tot_fb if tot_fb is not None else 0}, "
            f"Desyncs = {desyncs if desyncs is not None else 0}, "
            f"Verdict = {'PASS' if g3_passed else 'FAIL'}",
            transform=ax.transAxes, ha="left", va="bottom", fontsize=7.2, weight="bold",
            bbox={
                "boxstyle": "round,pad=0.30",
                "facecolor": "#f0fdf4" if g3_passed else "#fef2f2",
                "edgecolor": "#86efac" if g3_passed else "#fca5a5",
            },
        )

    _format_log_p_axis(ax, (7.2, 7200.0))
    ax.set_ylim(lo_c - 0.035, hi_c + 0.045)
    ax.set_xlabel(r"Truth Momentum at S1 Entrance $p_{\mathrm{truth,S1}}$ [GeV]")
    ax.set_ylabel(r"Resolution Ratio $\mathrm{IQR}_{68}(\mathrm{S14\text{-}B0}) / \mathrm{IQR}_{68}(\mathrm{S13\text{-}B1})$")
    ax.set_title(r"(c) 3-ST Curvature Resolution Ratio Parity ($\pm 1.5\%$ Gate)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="upper right", fontsize=7.0)

    # ---- Panel (d): Pull Width & kappa_KF Parity ----
    ax = axes[1, 1]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    ax.axhspan(0.97, 1.03, color=c_blue, alpha=0.09, label=r"Honesty Band $1.00 \pm 0.03$")
    lo_d, hi_d = 0.85, 1.15
    for cid, side, extractor, lbl, col, mk, ls, mfc in (
        ("fig05d_pull_s13", "s13_frozen", lambda r: _ci_triple((r.get("pull") or {}).get("iqr68")), r"Frozen S13-B1 Pull ($\mathrm{IQR}_{68}/2$)", c_blue, "o", "--", "white"),
        ("fig05d_pull_s14", "s14_canary", lambda r: _ci_triple((r.get("pull") or {}).get("iqr68")), r"S14-B0 Overlay Pull ($\mathrm{IQR}_{68}/2$)", c_crimson, "s", "-", c_crimson),
        ("fig05d_kappa_s13", "s13_frozen", lambda r: _ci_triple((r.get("kappa_KF") or {}).get("mean")), r"Frozen S13-B1 $\kappa_{\mathrm{KF}}$", c_sky, "^", ":", "white"),
        ("fig05d_kappa_s14", "s14_canary", lambda r: _ci_triple((r.get("kappa_KF") or {}).get("mean")), r"S14-B0 Overlay $\kappa_{\mathrm{KF}}$", c_green, "D", "-.", c_green),
    ):
        px, py, el, eh, _ = _extract_parity_side(side, extractor)
        if px.size > 0:
            eb = ax.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}{ls}", color=col, mfc=mfc, mew=1.2,
                ms=5.1, lw=1.5, capsize=2.1, label=lbl,
            )
            tracker.record_line(cid, eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_d = min(lo_d, float(np.nanmin(py - el)))
            hi_d = max(hi_d, float(np.nanmax(py + eh)))

    _format_log_p_axis(ax, (7.2, 7200.0))
    ax.set_ylim(max(0.0, lo_d - 0.06), max(1.18, hi_d + 0.14))
    ax.set_xlabel(r"Truth Momentum at S1 Entrance $p_{\mathrm{truth,S1}}$ [GeV]")
    ax.set_ylabel(r"Pull Width ($\mathrm{IQR}_{68}/2$) & $\kappa_{\mathrm{KF}}$")
    ax.set_title(r"(d) 3-ST Pull Calibration & $\kappa_{\mathrm{KF}}$ Honesty Parity")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cbd5e1", loc="upper right", fontsize=6.9)

    fig.suptitle(
        "3-Station Regression Parity Proof: Stage 14 Overlay Canary (S14-B0) vs Frozen Stage 13 Baseline (S13-B1)\n"
        r"3-Station Muon Gun ($10, 100, 1000, 5000$ GeV), Good95, FASER Frame F, Ref: S1 Entrance $p_{\mathrm{truth,S1}}$",
        fontsize=11.4,
        y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig05_3st_regression_parity"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig05_3st_regression_parity",
        "3-Station Regression Parity: S14-B0 Overlay Canary vs Frozen S13-B1 Baseline",
        "Roadmap §3.4 Fig 5",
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
    bin_counts: Mapping[str, Any] | None = None,
    allow_style_fallback: bool = False,
) -> dict[str, Any]:
    """Render all 5 Stage 14 figures, unified 5-page PDF, `figures_index.json`, and `bin_counts.json`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    use_fms = _apply_style(allow_fallback=allow_style_fallback)

    report_pdf = out_dir / "stage14_4st_fix_report.pdf"
    idx_rows: list[dict[str, Any]] = []
    plotted_tables: dict[str, Any] = {}

    with PdfPages(report_pdf) as pdf_report:
        plot_fig01_6curve_gluckstern_hero(summary, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)
        plot_fig02_4st_before_vs_after(summary, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)
        plot_fig03_4st_golden_sanity(summary, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)
        plot_fig04_mc24_4st_validation(summary, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)
        plot_fig05_3st_regression_parity(summary, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)

    zero_figs = [r["fig_id"] for r in idx_rows if int(r["reconciliation_points_checked"]) <= 0]
    if zero_figs:
        raise AssertionError(
            f"Figure reconciliation failed: 0 data points checked for figures {zero_figs} "
            "(missing or empty stage14_summary.json sections)"
        )
    max_rel = max((float(r["reconciliation_max_rel_diff"]) for r in idx_rows), default=0.0)
    if max_rel > RECONCILIATION_TOL:
        raise AssertionError(
            f"Figure-vs-summary artist-readback reconciliation failed: "
            f"max_rel_diff={max_rel:.3e} > {RECONCILIATION_TOL:.1e}"
        )

    index_payload = {
        "schema_version": 1,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "faser_mpl_style_active": bool(use_fms),
        "report_pdf": str(report_pdf),
        "n_figures": len(idx_rows),
        "reconciliation_tolerance": RECONCILIATION_TOL,
        "reconciliation_max_rel_diff": float(max_rel),
        "reconciliation_passed_le_1e12": bool(max_rel <= RECONCILIATION_TOL),
        "total_reconciliation_points_checked": int(sum(r["reconciliation_points_checked"] for r in idx_rows)),
        "figures": idx_rows,
    }
    idx_path = out_dir / "figures_index.json"
    tmp_i = idx_path.with_name(idx_path.name + ".tmp")
    tmp_i.write_text(json.dumps(_sanitize_json(index_payload), indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp_i.replace(idx_path)

    merged_bc = dict(bin_counts) if bin_counts is not None else {}
    merged_bc["plotted_curve_tables"] = plotted_tables
    bc_out = out_dir / "bin_counts.json"
    tmp_b = bc_out.with_name(bc_out.name + ".tmp")
    tmp_b.write_text(json.dumps(_sanitize_json(merged_bc), indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp_b.replace(bc_out)

    return index_payload


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stage 14 Module M5: 6-Curve Gluckstern-Billoir Hero & 4 Companion Figures."
    )
    parser.add_argument(
        "--summary-json",
        "--summary",
        dest="summary_json",
        type=Path,
        default=DEFAULT_SUMMARY_JSON,
    )
    parser.add_argument(
        "--bin-counts-json",
        "--bin-counts",
        dest="bin_counts_json",
        type=Path,
        default=None,
        help="Optional input bin_counts.json to merge with plotted_curve_tables.",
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
        raise FileNotFoundError(f"Required Stage 14 summary JSON not found: {args.summary_json}")

    summary = json.loads(args.summary_json.read_text(encoding="utf-8"))
    bc_path = args.bin_counts_json
    if bc_path is None:
        sibling_bc = args.summary_json.parent / "bin_counts.json"
        if sibling_bc.is_file():
            bc_path = sibling_bc
    bin_counts = json.loads(bc_path.read_text(encoding="utf-8")) if (bc_path is not None and bc_path.is_file()) else None

    res = generate_all_figures(
        summary,
        args.output_dir,
        bin_counts=bin_counts,
        allow_style_fallback=args.allow_style_fallback,
    )
    print(f"[INFO] Generated {res['n_figures']} Stage 14 figures in {args.output_dir}")
    print(f"[INFO] Report PDF: {res['report_pdf']}")
    print(f"[INFO] faser_mpl_style_active = {res['faser_mpl_style_active']}")
    print(
        f"[INFO] Reconciliation: {res['total_reconciliation_points_checked']} points checked, "
        f"max_rel_diff = {res['reconciliation_max_rel_diff']:.2e}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
