#!/usr/bin/env python3
"""Standalone Single-Panel 6-Curve Momentum Resolution Figure vs. FASER L1 Analytic Bound.

Reads the frozen Stage 15 summary JSON (`stage15_summary.json`) without hardcoding any
data points, plots the 4 empirical Full-Station Good95 Kalman-filter curves alongside
FASER's piecewise analytic L1 lower bounds (`L1_clean` for 3ST, `L1_4st_pb` for 4ST),
verifies strict non-violation (`obs / L1 > 1.00`) across all 14 beam energies, and
reconciles every live Matplotlib artist (`Line2D`, `ErrorbarContainer`, `PolyCollection`)
back against `stage15_summary.json` to `max_rel_diff <= 1e-12`.

Exports:
  - `<output-dir>/<basename>.png` (300 dpi)
  - `<output-dir>/<basename>.pdf` (vector PDF)
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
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

DEFAULT_SUMMARY_JSON = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/analysis/stage15_summary.json"
)
DEFAULT_OUTPUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/figures"
)
DEFAULT_BASENAME = "fig07_6curve_l1_analytic"

RECONCILIATION_TOL: float = 1.0e-12
FIGSIZE: tuple[float, float] = (9.6, 6.2)
X_LIM: tuple[float, float] = (9.0, 5600.0)
Y_LIM: tuple[float, float] = (5.0e-3, 1.1e1)
Y_FLOOR: float = 5.0e-3
LOG_P_TICKS: tuple[float, ...] = (
    10.0,
    20.0,
    50.0,
    100.0,
    200.0,
    500.0,
    1000.0,
    2000.0,
    5000.0,
)

EMPIRICAL_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "3st_rot_kf",
        "label": "3ST Rotated",
        "color": "#0072B2",
        "marker": "o",
        "ls": "-",
        "mfc": "#0072B2",
        "ms": 5.8,
        "lw": 1.70,
        "mew": 1.25,
        "zorder": 6,
    },
    {
        "key": "3st_unrot_kf",
        "label": "3ST Unrotated",
        "color": "#56B4E9",
        "marker": "v",
        "ls": ":",
        "mfc": "white",
        "ms": 5.8,
        "lw": 1.45,
        "mew": 1.30,
        "zorder": 5,
    },
    {
        "key": "4st_rot_kf",
        "label": "4ST Rotated",
        "color": "#C41E3A",
        "marker": "s",
        "ls": "-",
        "mfc": "#C41E3A",
        "ms": 5.8,
        "lw": 1.75,
        "mew": 1.25,
        "zorder": 7,
    },
    {
        "key": "4st_unrot_kf",
        "label": "4ST Unrotated",
        "color": "#E69F00",
        "marker": "^",
        "ls": ":",
        "mfc": "white",
        "ms": 5.8,
        "lw": 1.45,
        "mew": 1.30,
        "zorder": 5,
    },
)


def _apply_style(allow_fallback: bool = False) -> bool:
    """Activate official `faser-mpl-style` (`faser`) or fail fast unless fallback is requested."""
    if HAS_FASER_STYLE and fms is not None:
        fms.use_faser_style("faser")
        plt.rcParams.update(
            {
                "font.size": 11.0,
                "axes.titlesize": 12.4,
                "axes.labelsize": 11.8,
                "xtick.labelsize": 10.2,
                "ytick.labelsize": 10.2,
                "legend.fontsize": 9.3,
                "savefig.dpi": 300,
            }
        )
        return True
    if not allow_fallback:
        raise RuntimeError(
            "faser_mpl_style is required for Stage 15 publication figures! "
            "Run under LCG_107 (`source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh`) "
            "with /eos/home-x/xcheng/FASER/faser-mpl-style/src on PYTHONPATH, "
            "or pass --allow-style-fallback explicitly for unit tests."
        )
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.size": 11.0,
            "axes.titlesize": 12.4,
            "axes.labelsize": 11.8,
            "xtick.labelsize": 10.2,
            "ytick.labelsize": 10.2,
            "legend.fontsize": 9.3,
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
    fontsize: float = 9.2,
    opaque_box: bool = True,
) -> None:
    box_kw: dict[str, Any] = (
        {
            "bbox": {
                "boxstyle": "round,pad=0.28",
                "facecolor": "white",
                "alpha": 0.94,
                "edgecolor": "none",
            }
        }
        if opaque_box
        else {}
    )
    if use_fms and fms is not None:
        fms.draw_faser_label(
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
        tx = 0.03 if "left" in loc else 0.97
        ty = 0.96 if "upper" in loc else 0.04
        ha = "left" if "left" in loc else "right"
        va = "top" if "upper" in loc else "bottom"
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


def _format_log_p_axis(
    ax: plt.Axes,
    xlim: tuple[float, float] = X_LIM,
    ticks: Sequence[float] = LOG_P_TICKS,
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


def _extract_l1_analytic(
    summary: Mapping[str, Any],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Extract dense `(p_grid_GeV, L1_clean, L1_4st_pb)` strictly from `stage15_summary.json`."""
    theory = summary.get("theory")
    if not isinstance(theory, Mapping):
        raise KeyError("Missing 'theory' section in summary JSON")
    grid_node = theory.get("crlb_grid_stage15")
    if not isinstance(grid_node, Mapping):
        raise KeyError("Missing 'theory.crlb_grid_stage15' section in summary JSON")
    analytic = grid_node.get("analytic")
    if not isinstance(analytic, Mapping):
        raise KeyError("Missing 'theory.crlb_grid_stage15.analytic' section in summary JSON")

    p_raw = grid_node.get("p_grid_GeV")
    l1_3_raw = analytic.get("L1_clean")
    l1_4_raw = analytic.get("L1_4st_pb")
    if not isinstance(p_raw, Sequence) or not isinstance(l1_3_raw, Sequence) or not isinstance(l1_4_raw, Sequence):
        raise ValueError("Missing or invalid dense L1 analytic arrays in summary JSON")
    if not (len(p_raw) == len(l1_3_raw) == len(l1_4_raw) and len(p_raw) > 1):
        raise ValueError(
            f"Inconsistent L1 dense array lengths: p_grid={len(p_raw)}, "
            f"L1_clean={len(l1_3_raw)}, L1_4st_pb={len(l1_4_raw)}"
        )

    p_grid = np.asarray([float(v) for v in p_raw], dtype=np.float64)
    l1_3st = np.asarray([float(v) for v in l1_3_raw], dtype=np.float64)
    l1_4st = np.asarray([float(v) for v in l1_4_raw], dtype=np.float64)

    if not (
        np.all(np.isfinite(p_grid))
        and np.all(np.isfinite(l1_3st))
        and np.all(np.isfinite(l1_4st))
        and np.all(p_grid > 0.0)
        and np.all(l1_3st > 0.0)
        and np.all(l1_4st > 0.0)
    ):
        raise ValueError("Non-finite or non-positive values encountered in L1 analytic curves")

    order = np.argsort(p_grid)
    p_grid = p_grid[order]
    l1_3st = l1_3st[order]
    l1_4st = l1_4st[order]
    if not np.all(np.diff(p_grid) > 0.0):
        raise ValueError("p_grid_GeV must contain strictly increasing positive momenta")
    return p_grid, l1_3st, l1_4st


def _extract_empirical_iqr68(
    summary: Mapping[str, Any],
    curve_key: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Extract sorted `(p_GeV, iqr68, err_lo, err_hi)` from `six_curves.curves[curve_key]`."""
    six_curves = summary.get("six_curves")
    if not isinstance(six_curves, Mapping):
        raise KeyError("Missing 'six_curves' section in summary JSON")
    curves = six_curves.get("curves")
    if not isinstance(curves, Mapping):
        raise KeyError("Missing 'six_curves.curves' section in summary JSON")
    node = curves.get(curve_key)
    if not isinstance(node, Mapping):
        raise KeyError(f"Missing empirical curve '{curve_key}' in summary['six_curves']['curves']")
    by_energy = node.get("by_energy")
    if not isinstance(by_energy, Mapping) or not by_energy:
        raise ValueError(f"Empty or missing 'by_energy' table for curve '{curve_key}'")

    pts: list[tuple[float, float, float, float]] = []
    for ek, rec in sorted(by_energy.items(), key=lambda kv: float(kv[0])):
        if not isinstance(rec, Mapping):
            continue
        p = _safe_float(rec.get("beam_p_GeV"))
        if p is None:
            p = _safe_float(ek)
        iq_node = rec.get("iqr68")
        val = _safe_float(iq_node.get("value")) if isinstance(iq_node, Mapping) else _safe_float(iq_node)
        if p is None or val is None or p <= 0.0 or val <= 0.0:
            raise ValueError(f"Invalid (p, iqr68) entry for {curve_key} at energy key '{ek}'")

        ci95 = rec.get("iqr68_ci95")
        if isinstance(ci95, Sequence) and len(ci95) == 2:
            lo = _safe_float(ci95[0])
            hi = _safe_float(ci95[1])
            if lo is None or hi is None:
                raise ValueError(f"Non-finite iqr68_ci95 for {curve_key} at p={p:g} GeV")
            err_lo = val - lo
            err_hi = hi - val
        elif isinstance(iq_node, Mapping) and iq_node.get("ci_lo") is not None and iq_node.get("ci_hi") is not None:
            lo = _safe_float(iq_node.get("ci_lo"))
            hi = _safe_float(iq_node.get("ci_hi"))
            if lo is None or hi is None:
                raise ValueError(f"Non-finite iqr68 ci_lo/ci_hi for {curve_key} at p={p:g} GeV")
            err_lo = val - lo
            err_hi = hi - val
        else:
            raise ValueError(f"Missing 95% CI ('iqr68_ci95') for {curve_key} at p={p:g} GeV")

        if err_lo < -1.0e-15 or err_hi < -1.0e-15:
            raise ValueError(
                f"Inverted 95% CI for {curve_key} at p={p:g} GeV: val={val}, err_lo={err_lo}, err_hi={err_hi}"
            )
        err_lo = max(0.0, err_lo)
        err_hi = max(0.0, err_hi)
        if val - err_lo <= 0.0:
            raise ValueError(
                f"Non-positive lower CI bound on log axis for {curve_key} at p={p:g} GeV: {val - err_lo}"
            )
        pts.append((p, val, err_lo, err_hi))

    if not pts:
        raise ValueError(f"No valid points extracted for curve '{curve_key}'")
    arr = np.asarray(pts, dtype=np.float64)
    return arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3]


def _eval_l1_at_energies(
    p_grid: np.ndarray,
    l1_vals: np.ndarray,
    p_eval: np.ndarray,
) -> tuple[np.ndarray, bool]:
    """Evaluate L1 curve at empirical energies using exact grid lookup (log-log interp if off-grid)."""
    out = np.empty(p_eval.size, dtype=np.float64)
    all_exact = True
    log_pg = np.log(p_grid)
    log_l1 = np.log(l1_vals)
    for i, pv in enumerate(p_eval):
        diffs = np.abs(p_grid - pv)
        idx = int(np.argmin(diffs))
        if diffs[idx] <= 1.0e-9 * max(abs(float(pv)), 1.0):
            out[i] = l1_vals[idx]
        else:
            if pv < p_grid[0] or pv > p_grid[-1]:
                raise ValueError(f"Energy {pv:g} GeV lies outside L1 grid [{p_grid[0]:g}, {p_grid[-1]:g}] GeV")
            all_exact = False
            out[i] = float(np.exp(np.interp(math.log(float(pv)), log_pg, log_l1)))
    return out, all_exact


def _verify_l1_non_violation(
    label: str,
    p_emp: np.ndarray,
    y_emp: np.ndarray,
    p_grid: np.ndarray,
    l1_vals: np.ndarray,
) -> dict[str, Any]:
    """Assert strict `obs / L1 > 1.00` across every empirical beam energy."""
    l1_at_p, all_exact = _eval_l1_at_energies(p_grid, l1_vals, p_emp)
    ratios = y_emp / l1_at_p
    min_idx = int(np.argmin(ratios))
    max_idx = int(np.argmax(ratios))
    min_ratio = float(ratios[min_idx])
    min_p = float(p_emp[min_idx])
    max_ratio = float(ratios[max_idx])
    max_p = float(p_emp[max_idx])
    if not (min_ratio > 1.0):
        raise AssertionError(
            f"L1 non-violation check FAILED for {label}: "
            f"min ratio = {min_ratio:.6f} <= 1.00 at p = {min_p:g} GeV"
        )
    return {
        "label": label,
        "n_energies": int(p_emp.size),
        "all_exact_grid_match": bool(all_exact),
        "min_ratio": min_ratio,
        "min_ratio_p_GeV": min_p,
        "max_ratio": max_ratio,
        "max_ratio_p_GeV": max_p,
    }


class ReconciliationTracker:
    """Reconciles drawn Matplotlib artists directly against `stage15_summary.json` (<= 1e-12)."""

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
    ) -> None:
        """Read back x, y (and optional vertical CI segments) from Line2D or ErrorbarContainer."""
        if isinstance(artist, (tuple, list)):
            line = artist[0]
            barlinecols = artist[2] if len(artist) >= 3 else ()
        elif hasattr(artist, "lines"):
            line = artist.lines[0]
            barlinecols = artist.lines[2] if len(artist.lines) >= 3 else ()
        else:
            line = artist
            barlinecols = ()

        xd = np.asarray(line.get_xdata(), dtype=np.float64)
        yd = np.asarray(line.get_ydata(), dtype=np.float64)
        rx = np.asarray(ref_x, dtype=np.float64)
        ry = np.asarray(ref_y, dtype=np.float64)
        self._compare_1d(f"{curve_id}.x", xd, rx)
        self._compare_1d(f"{curve_id}.y", yd, ry)

        if ref_err_lo is not None or ref_err_hi is not None:
            if ref_err_lo is None or ref_err_hi is None:
                raise AssertionError(f"Both ref_err_lo and ref_err_hi are required for {curve_id}")
            if not barlinecols:
                raise AssertionError(f"Missing errorbar LineCollection segments for {curve_id}")
            segs = barlinecols[0].get_segments()
            if len(segs) != ry.size:
                raise AssertionError(
                    f"Reconciliation errorbar segment count mismatch for {curve_id}: "
                    f"artist_segments={len(segs)} vs ref={ry.size}"
                )
            seg_x0 = np.array([float(s[0, 0]) for s in segs], dtype=np.float64)
            seg_x1 = np.array([float(s[1, 0]) for s in segs], dtype=np.float64)
            seg_lo = np.array([float(s[0, 1]) for s in segs], dtype=np.float64)
            seg_hi = np.array([float(s[1, 1]) for s in segs], dtype=np.float64)
            elo_arr = np.asarray(ref_err_lo, dtype=np.float64)
            ehi_arr = np.asarray(ref_err_hi, dtype=np.float64)
            self._compare_1d(f"{curve_id}.err_x0", seg_x0, rx)
            self._compare_1d(f"{curve_id}.err_x1", seg_x1, rx)
            self._compare_1d(f"{curve_id}.y_lo", seg_lo, ry - elo_arr)
            self._compare_1d(f"{curve_id}.y_hi", seg_hi, ry + ehi_arr)

        self.curves[curve_id] = {
            "artist_type": "errorbar" if barlinecols else "line",
            "n_points": int(xd.size),
        }

    def record_poly_band(
        self,
        curve_id: str,
        poly_collection: Any,
        ref_x: Sequence[float] | np.ndarray,
        ref_y_lo: Sequence[float] | np.ndarray,
        ref_y_hi: Sequence[float] | np.ndarray,
    ) -> None:
        """Read back vertices from a `PolyCollection` (`fill_between`) and verify envelope."""
        paths = poly_collection.get_paths()
        if not paths:
            raise AssertionError(f"Empty PolyCollection paths for {curve_id}")
        verts = np.vstack([np.asarray(p.vertices, dtype=np.float64) for p in paths])
        vx = verts[:, 0]
        vy = verts[:, 1]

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
            "n_points": int(rx.size),
        }


def generate_l1_6curve_figure(
    summary: Mapping[str, Any],
    output_dir: Path,
    basename: str = DEFAULT_BASENAME,
    *,
    allow_style_fallback: bool = False,
) -> dict[str, Any]:
    """Render the single-panel 6-curve L1 analytic momentum resolution figure."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    use_fms = _apply_style(allow_fallback=allow_style_fallback)

    p_grid, l1_3st, l1_4st = _extract_l1_analytic(summary)
    if float(np.min(l1_4st)) <= Y_FLOOR:
        raise ValueError(
            f"L1_4st_pb minimum ({float(np.min(l1_4st)):.4e}) is not strictly above Y_FLOOR ({Y_FLOOR:.4e})"
        )

    emp_data: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for spec in EMPIRICAL_SPECS:
        emp_data[spec["key"]] = _extract_empirical_iqr68(summary, spec["key"])

    non_violation_3st = _verify_l1_non_violation(
        "3ST_rot / L1_clean",
        emp_data["3st_rot_kf"][0],
        emp_data["3st_rot_kf"][1],
        p_grid,
        l1_3st,
    )
    non_violation_4st = _verify_l1_non_violation(
        "4ST_rot / L1_4st_pb",
        emp_data["4st_rot_kf"][0],
        emp_data["4st_rot_kf"][1],
        p_grid,
        l1_4st,
    )

    tracker = ReconciliationTracker()
    fig, ax = plt.subplots(figsize=FIGSIZE)
    try:
        y_floor_vec = np.full_like(l1_4st, Y_FLOOR)
        poly_forb = ax.fill_between(
            p_grid,
            y_floor_vec,
            l1_4st,
            facecolor="#009E73",
            edgecolor="#009E73",
            alpha=0.09,
            hatch="//",
            linewidth=0.0,
            zorder=1,
            label="Below 4ST L1 Bound",
        )
        tracker.record_poly_band("l1_4st_forbidden_band", poly_forb, p_grid, y_floor_vec, l1_4st)

        ln_3st = ax.plot(
            p_grid,
            l1_3st,
            color="#005A9C",
            ls="--",
            lw=2.2,
            zorder=4,
            label="3ST Analytic (L1)",
        )
        tracker.record_line("3st_analytic_l1_clean", ln_3st, p_grid, l1_3st)

        ln_4st = ax.plot(
            p_grid,
            l1_4st,
            color="#009E73",
            ls="-",
            lw=2.4,
            zorder=4,
            label="4ST Analytic (L1)",
        )
        tracker.record_line("4st_analytic_l1_4st_pb", ln_4st, p_grid, l1_4st)

        emp_handles: list[Any] = []
        emp_labels: list[str] = []
        for spec in EMPIRICAL_SPECS:
            ckey = spec["key"]
            px, py, el, eh = emp_data[ckey]
            eb = ax.errorbar(
                px,
                py,
                yerr=[el, eh],
                fmt=f"{spec['marker']}{spec['ls']}",
                color=spec["color"],
                mfc=spec["mfc"],
                mew=spec["mew"],
                ms=spec["ms"],
                lw=spec["lw"],
                capsize=2.4,
                zorder=spec["zorder"],
                label=spec["label"],
            )
            tracker.record_line(ckey, eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            emp_handles.append(eb)
            emp_labels.append(spec["label"])

        _format_log_p_axis(ax, X_LIM, LOG_P_TICKS)
        ax.set_yscale("log")
        ax.set_ylim(*Y_LIM)

        ax.set_xlabel(r"Truth Momentum $p_{\mathrm{true}}$ [GeV]", fontsize=11.8, labelpad=6)
        ax.set_ylabel(
            r"$\frac{1}{2}\left(Q_{84.1} - Q_{15.9}\right)\!\left[\frac{(q/p)_{\mathrm{reco}} - (q/p)_{\mathrm{true}}}{|(q/p)_{\mathrm{true}}|}\right] \;\approx\; p_{\mathrm{true}}\,\sigma(q/p)$",
            fontsize=11.8,
            labelpad=8,
        )
        ax.set_title(
            "Momentum Resolution vs. FASER Piecewise Analytic Bound (L1)",
            fontsize=12.4,
            pad=10,
        )

        ax.grid(True, which="major", alpha=0.28)
        ax.grid(True, which="minor", alpha=0.10)

        # Order 2-column legend cleanly: Column 1 = 4 empirical curves, Column 2 = L1 bounds & band
        legend_handles = [*emp_handles, ln_3st[0], ln_4st[0], poly_forb]
        legend_labels = [*emp_labels, "3ST Analytic (L1)", "4ST Analytic (L1)", "Below 4ST L1 Bound"]
        ax.legend(
            legend_handles,
            legend_labels,
            frameon=True,
            facecolor="white",
            framealpha=0.94,
            edgecolor="#cbd5e1",
            loc="upper left",
            ncol=2,
            fontsize=9.3,
            columnspacing=1.2,
            handletextpad=0.6,
            borderpad=0.45,
            labelspacing=0.38,
        )

        _stamp(
            ax,
            use_fms,
            status="Simulation Internal",
            desc="Full-Station Good95, Frame F",
            loc="lower right",
            fontsize=9.2,
            opaque_box=True,
        )

        fig.tight_layout()

        if tracker.n_checked <= 0:
            raise AssertionError("Figure reconciliation failed: 0 data points checked")
        if tracker.max_rel_diff > RECONCILIATION_TOL:
            raise AssertionError(
                f"Figure-vs-summary artist-readback reconciliation failed: "
                f"max_rel_diff={tracker.max_rel_diff:.3e} > {RECONCILIATION_TOL:.1e}"
            )

        png_path = output_dir / f"{basename}.png"
        pdf_path = output_dir / f"{basename}.pdf"
        fig.savefig(png_path, dpi=300, bbox_inches="tight", facecolor="white")
        fig.savefig(pdf_path, bbox_inches="tight", facecolor="white")
    finally:
        plt.close(fig)

    return {
        "png": str(png_path),
        "pdf": str(pdf_path),
        "faser_mpl_style_active": bool(use_fms),
        "n_curves_reconciled": len(tracker.curves),
        "total_points_checked": int(tracker.n_checked),
        "max_rel_diff": float(tracker.max_rel_diff),
        "reconciliation_passed_le_1e12": bool(tracker.max_rel_diff <= RECONCILIATION_TOL),
        "non_violation": {
            "3st_rot_over_l1_clean": non_violation_3st,
            "4st_rot_over_l1_4st_pb": non_violation_4st,
        },
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Single-panel 6-curve momentum resolution figure using FASER's "
            "piecewise analytic formula (L1 tier) as the theoretical lower bound."
        )
    )
    parser.add_argument(
        "--summary-json",
        type=Path,
        default=DEFAULT_SUMMARY_JSON,
        help="Path to frozen Stage 15 stage15_summary.json.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Directory for output PNG and PDF files.",
    )
    parser.add_argument(
        "--basename",
        type=str,
        default=DEFAULT_BASENAME,
        help="Output filename stem without extension.",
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
        raise FileNotFoundError(f"Required Stage 15 summary JSON not found: {args.summary_json}")

    summary = json.loads(args.summary_json.read_text(encoding="utf-8"))
    res = generate_l1_6curve_figure(
        summary,
        args.output_dir,
        basename=args.basename,
        allow_style_fallback=bool(args.allow_style_fallback),
    )

    nv3 = res["non_violation"]["3st_rot_over_l1_clean"]
    nv4 = res["non_violation"]["4st_rot_over_l1_4st_pb"]
    print(f"[INFO] Exported PNG: {res['png']}")
    print(f"[INFO] Exported PDF: {res['pdf']}")
    print(f"[INFO] faser_mpl_style_active = {res['faser_mpl_style_active']}")
    print(
        f"[INFO] Non-violation check ({nv3['label']}): "
        f"min_ratio = {nv3['min_ratio']:.4f} (p={nv3['min_ratio_p_GeV']:g} GeV), "
        f"max_ratio = {nv3['max_ratio']:.4f} (p={nv3['max_ratio_p_GeV']:g} GeV) "
        f"across {nv3['n_energies']} energies [PASS > 1.00]"
    )
    print(
        f"[INFO] Non-violation check ({nv4['label']}): "
        f"min_ratio = {nv4['min_ratio']:.4f} (p={nv4['min_ratio_p_GeV']:g} GeV), "
        f"max_ratio = {nv4['max_ratio']:.4f} (p={nv4['max_ratio_p_GeV']:g} GeV) "
        f"across {nv4['n_energies']} energies [PASS > 1.00]"
    )
    print(
        f"[INFO] Reconciliation: total_points_checked={res['total_points_checked']}, "
        f"max_rel_diff={res['max_rel_diff']:.2e} (tol={RECONCILIATION_TOL:.1e}, "
        f"passed={res['reconciliation_passed_le_1e12']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
