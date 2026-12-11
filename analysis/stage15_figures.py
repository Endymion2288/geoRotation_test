#!/usr/bin/env python3
"""Stage 15 Module M5 (`RU-07`): Complete FASERNU-04 Material Closure & 6-Figure Publication Suite.

Strictly implements `roadmap/11_fasernu04_complete_material_and_6curve_fix_plan.md` Sections 5.2
& 6.2 and `roadmap/05_reference_figures.md`, reading `stage15_summary.json` and `bin_counts.json`
(produced by `analysis/stage15_analyze.py --mode full`), reconciling EVERY plotted Matplotlib
artist (`Line2D`, `ErrorbarContainer`, `BarContainer`, `PolyCollection`) directly via live artist
readback to `max_rel_diff <= 1e-12`, and rendering 6 publication-grade English figures under
`faser-mpl-style`:

  1. `fig01_6curve_gluckstern_hero`         (3-panel stacked hero: 6-curve log-log, CRLB eta, paired ratios)
  2. `fig02_material_completion_closure`    (4-panel Stage 14 -> Stage 15 material & yoke-chimera proof)
  3. `fig03_low_energy_topology_and_eloss`  (4-panel Anomaly 2 10-60 GeV topology, bwd/fwd & Pb straggling)
  4. `fig04_golden_sanity_and_waterfall`    (4-panel kappa_KF, 1-lambda & z_CRLB, CKF/KF1, 3ST+4ST waterfall)
  5. `fig05_mc24_100k_validation`           (4-panel MC24 100116/100117 100k 3-way S12 vs S14 vs S15)
  6. `fig06_theory_estimator_reconciliation` (2-panel Anomaly 1 10-100 GeV Voronoi & mixIQR68 closure)

Exports:
  - Per-figure raster PNG (`300 dpi`) and vector PDF
  - Unified 6-page report PDF `stage15_fasernu04_material_report.pdf`
  - `figures_index.json` (with non-tautological live artist-readback reconciliation metrics)
  - Reconciled `bin_counts.json` (atomically written with `plotted_curve_tables` merged)
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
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

# Official FASER / Okabe-Ito colorblind-safe palette (matches faser_mpl_style.FASER_COLORS)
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
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/analysis/stage15_summary.json"
)
DEFAULT_BIN_COUNTS_JSON = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/analysis/bin_counts.json"
)
DEFAULT_OUTPUT_DIR = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material/figures"
)

REPORT_PDF_NAME = "stage15_fasernu04_material_report.pdf"
RECONCILIATION_TOL: float = 1.0e-12

ENERGIES_14PT_GEV: tuple[float, ...] = (
    10.0, 15.0, 25.0, 40.0, 60.0, 100.0, 150.0,
    300.0, 500.0, 1000.0, 1500.0, 2000.0, 3500.0, 5000.0,
)
TOPOLOGY_ENERGIES_10_60_GEV: tuple[float, ...] = (10.0, 15.0, 25.0, 40.0, 60.0)
RECONCILIATION_ENERGIES_10_100_GEV: tuple[float, ...] = (10.0, 15.0, 25.0, 40.0, 60.0, 100.0)
LOG_P_TICKS_FULL: tuple[float, ...] = (10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 5000.0)
LOG_P_TICKS_LOW: tuple[float, ...] = (10.0, 15.0, 25.0, 40.0, 60.0, 100.0)
EXTRAPOLATION_STATIONS: tuple[str, ...] = ("VetoNu", "VetoStation1", "VetoStation2", "Trig")
MC24_DATASETS: tuple[str, ...] = ("100116", "100117")
P_BIN_LABELS: tuple[str, ...] = ("<20", "20-50", "50-100", "100-300", ">300")
TOPOLOGY_ORDER: tuple[str, ...] = ("full_4st", "no_s3", "no_s1_s2", "no_ift")

# Longitudinal FASERNU-04 material blocks along z_F (Blueprint §1.2 & §2.2)
# At clean (x_F, y_F) = (25, 0) mm: vol=20 (Trigger P#1, y in [-7, +193]) is crossed;
# vol=23 (Trigger P#0, y in [-203, -3]) is outside y=0 and enters only in the 4 mm overlap.
MATERIAL_BLOCK_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "B0_IFT",
        "label": "IFT\n(St 0)",
        "g4_keys": ("B0_IFT_core", "B0_IFT_air"),
        "acts_vols": (2,),
        "acts_vols_25_0": (2,),
        "acts_stat": "median_tx0",
    },
    {
        "id": "B1_VetoPb",
        "label": "Veto\n+Pb",
        "g4_keys": ("B1_VetoPb",),
        "acts_vols": (4, 7, 9, 11, 14),
        "acts_vols_25_0": (4, 7, 9, 11, 14),
        "acts_stat": "mean_tx0",
    },
    {
        "id": "B2_Dip0Trig",
        "label": "Dip0\n+Trig",
        "g4_keys": ("B2_Dip0Trig",),
        "acts_vols": (16, 17, 18, 20),
        "acts_vols_25_0": (16, 17, 18, 20, 23),
        "acts_stat": "mean_tx0",
    },
    {
        "id": "B3_S1",
        "label": "S1\n(St 1)",
        "g4_keys": ("B3_S1_core", "B3_S1_air"),
        "acts_vols": (25,),
        "acts_vols_25_0": (25,),
        "acts_stat": "median_tx0",
    },
    {
        "id": "B4_Dip1Air",
        "label": "Dip1\nAir",
        "g4_keys": ("B4_Dip1Air",),
        "acts_vols": (26,),
        "acts_vols_25_0": (26,),
        "acts_stat": "mean_tx0",
    },
    {
        "id": "B5_S2",
        "label": "S2\n(St 2)",
        "g4_keys": ("B5_S2_core", "B5_S2_air"),
        "acts_vols": (27,),
        "acts_vols_25_0": (27,),
        "acts_stat": "median_tx0",
    },
    {
        "id": "B6_Dip2Air",
        "label": "Dip2\nAir",
        "g4_keys": ("B6_Dip2Air",),
        "acts_vols": (28,),
        "acts_vols_25_0": (28,),
        "acts_stat": "mean_tx0",
    },
    {
        "id": "B7_S3",
        "label": "S3\n(St 3)",
        "g4_keys": ("B7_S3_core", "B7_S3_air"),
        "acts_vols": (29,),
        "acts_vols_25_0": (29,),
        "acts_stat": "median_tx0",
    },
)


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
                "axes.titlesize": 10.4,
                "axes.labelsize": 9.8,
                "xtick.labelsize": 8.6,
                "ytick.labelsize": 8.6,
                "legend.fontsize": 7.4,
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
            "font.size": 10.0,
            "axes.titlesize": 10.4,
            "axes.labelsize": 9.8,
            "xtick.labelsize": 8.6,
            "ytick.labelsize": 8.6,
            "legend.fontsize": 7.4,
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
    fontsize: float = 7.9,
    opaque_box: bool = True,
    x: float | None = None,
    y: float | None = None,
) -> None:
    box_kw: dict[str, Any] = (
        {"bbox": {"boxstyle": "round,pad=0.24", "facecolor": "white", "alpha": 0.94, "edgecolor": "none"}}
        if opaque_box
        else {}
    )
    if use_fms and fms is not None:
        fms.draw_faser_label(
            x=x, y=y, ax=ax, experiment="FASER", status=status, desc=desc, loc=loc, fontsize=fontsize, **box_kw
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
            tx, ty, txt, transform=ax.transAxes, ha=ha, va=va, fontsize=fontsize, weight="bold", **box_kw
        )


def _safe_legend(ax: plt.Axes, *args: Any, **kwargs: Any) -> Any:
    """Attach legend only if labeled artists exist (avoids Matplotlib warnings on empty plots)."""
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
    xlim: tuple[float, float] = (8.5, 6200.0),
    ticks: Sequence[float] = LOG_P_TICKS_FULL,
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


def _ci_triple(
    node: Mapping[str, Any] | None,
    *,
    ci95_pair: Sequence[Any] | None = None,
) -> tuple[float | None, float | None, float | None]:
    """Extract `(value, err_lo, err_hi)` from a CI dict (or optional `[ci_lo, ci_hi]` fallback)."""
    if not isinstance(node, Mapping):
        return None, None, None
    val = _safe_float(node.get("value"))
    if val is None:
        return None, None, None
    elo = _safe_float(node.get("err_lo"))
    ehi = _safe_float(node.get("err_hi"))
    if elo is None and node.get("ci_lo") is not None:
        ci_lo = _safe_float(node.get("ci_lo"))
        elo = max(0.0, val - ci_lo) if ci_lo is not None else None
    if ehi is None and node.get("ci_hi") is not None:
        ci_hi = _safe_float(node.get("ci_hi"))
        ehi = max(0.0, ci_hi - val) if ci_hi is not None else None
    if (elo is None or ehi is None) and ci95_pair is not None and len(ci95_pair) == 2:
        c_lo = _safe_float(ci95_pair[0])
        c_hi = _safe_float(ci95_pair[1])
        if elo is None and c_lo is not None:
            elo = max(0.0, val - c_lo)
        if ehi is None and c_hi is not None:
            ehi = max(0.0, c_hi - val)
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


def _extract_energy_series(
    by_energy: Mapping[str, Any],
    extractor: Callable[[Mapping[str, Any]], tuple[float | None, float | None, float | None]],
    *,
    p_min: float | None = None,
    p_max: float | None = None,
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
        if p_min is not None and p < p_min - 1.0e-9:
            continue
        if p_max is not None and p > p_max + 1.0e-9:
            continue
        n_val = rec.get("n_tracks", rec.get("n_selected", rec.get("n_paired", rec.get("n_good95", 0))))
        tot_n += int(n_val or 0)
        val, elo, ehi = extractor(rec)
        fv = _safe_float(val)
        if fv is not None:
            pts.append((p, fv, _safe_float(elo) or 0.0, _safe_float(ehi) or 0.0))
    if not pts:
        empty = np.array([], dtype=np.float64)
        return empty, empty, empty, empty, tot_n
    arr = np.asarray(pts, dtype=np.float64)
    return arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], tot_n


def _extract_theory_curve(
    curve_node: Mapping[str, Any],
    *,
    dense_field: str = "dense_L2b_width_mix_iqr68",
    by_energy_field: str = "L2b_width_mix_iqr68",
    p_min: float | None = None,
    p_max: float | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Return dense theory `(p_GeV, vals)` if available, else 14-point `by_energy`."""
    p_dense = curve_node.get("p_grid_GeV") or []
    y_dense = curve_node.get(dense_field) or []
    if len(p_dense) > 1 and len(p_dense) == len(y_dense):
        px = np.asarray([float(v) if v is not None else np.nan for v in p_dense], dtype=np.float64)
        py = np.asarray([float(v) if v is not None else np.nan for v in y_dense], dtype=np.float64)
        mask = np.isfinite(px) & np.isfinite(py) & (py > 0.0)
        if p_min is not None:
            mask &= px >= p_min - 1.0e-9
        if p_max is not None:
            mask &= px <= p_max + 1.0e-9
        if int(np.sum(mask)) > 1:
            return px[mask], py[mask]
    by_e = curve_node.get("by_energy", {})
    pts: list[tuple[float, float]] = []
    for ek, rec in sorted(by_e.items(), key=lambda kv: float(kv[0])):
        if not isinstance(rec, Mapping):
            continue
        fp = _safe_float(rec.get("beam_p_GeV", ek))
        fv = _safe_float(rec.get(by_energy_field))
        if fp is None or fv is None or fv <= 0.0:
            continue
        if p_min is not None and fp < p_min - 1.0e-9:
            continue
        if p_max is not None and fp > p_max + 1.0e-9:
            continue
        pts.append((fp, fv))
    if not pts:
        empty = np.array([], dtype=np.float64)
        return empty, empty
    arr = np.asarray(pts, dtype=np.float64)
    return arr[:, 0], arr[:, 1]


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


# ---------------------------------------------------------------------------
# Strict Non-Tautological Matplotlib Artist-Readback Reconciliation Tracker
# ---------------------------------------------------------------------------


class ReconciliationTracker:
    """Reconciles drawn Matplotlib artists directly against `stage15_summary.json` (<= 1e-12).

    Reads coordinates strictly back from live Matplotlib artists:
      - `Line2D` / `ErrorbarContainer`: `line.get_xdata()`, `line.get_ydata()`, and vertical
        `barlinecols` segments when `ref_err_lo` / `ref_err_hi` are supplied.
      - `BarContainer`: `bar.get_height()` (and optional `bar.get_y()` for stacked bars).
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
            barlinecols = eb_attr.lines[2] if (eb_attr is not None and hasattr(eb_attr, "lines") and len(eb_attr.lines) >= 3) else ()
            if barlinecols:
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
        self.curves[curve_id] = rec_entry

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
            "n_curves_reconciled": len(tracker.curves),
            "reconciliation_points_checked": int(tracker.n_checked),
            "reconciliation_max_rel_diff": float(tracker.max_rel_diff),
        }
    )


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
        figsize=(12.6, 13.8),
        sharex=True,
        gridspec_kw={"height_ratios": [2.35, 1.12, 1.18], "hspace": 0.08},
    )

    sc = summary.get("six_curves", {})
    curves = sc.get("curves", {})
    paired = sc.get("paired_ratios_full_station", {})

    c_3st_blue = _c("faser:blue", use_fms)
    c_3st_sky = _c("faser:sky", use_fms)
    c_4st_green = _c("faser:green", use_fms)
    c_4st_crimson = "#C81E1E"
    c_4st_orange = "#D97706"
    c_purple = _c("faser:purple", use_fms)

    # ---- Panel A: Log-Log 6-Curve Momentum Resolution (Full-Station Good95) ----
    y_min_a = 0.008
    y_max_a = 1.1

    p_3t, y_3t = _extract_theory_curve(
        curves.get("3st_crlb_l2b_width_mix_iqr68", {}),
        dense_field="dense_L2b_width_mix_iqr68",
        by_energy_field="L2b_width_mix_iqr68",
    )
    if p_3t.size > 1:
        ln_3t = ax_a.plot(
            p_3t,
            y_3t,
            color=c_3st_blue,
            ls="--",
            lw=2.15,
            zorder=4,
            label="[THEORETICAL BOUND] 3ST Gluckstern–Billoir mixIQR68 (L2b-width, fine-2D G4, L = 2.38 m)",
        )
        tracker.record_line("fig01a_3st_crlb_l2b_width_mix_iqr68", ln_3t, p_3t, y_3t)
        y_min_a = min(y_min_a, float(np.min(y_3t)))
        y_max_a = max(y_max_a, float(np.max(y_3t)))

    p_4t, y_4t = _extract_theory_curve(
        curves.get("4st_crlb_l2b_width_mix_iqr68", {}),
        dense_field="dense_L2b_width_mix_iqr68",
        by_energy_field="L2b_width_mix_iqr68",
    )
    y_floor_a = min(0.0045, float(np.min(y_4t)) * 0.55) if p_4t.size > 1 else 0.0045
    if p_4t.size > 1:
        ln_4t = ax_a.plot(
            p_4t,
            y_4t,
            color=c_4st_green,
            ls="-",
            lw=2.25,
            zorder=4,
            label=r"[THEORETICAL BOUND] 4ST Gluckstern–Billoir mixIQR68 (fine-2D G4 + I4 straggling, L = 4.29 m)",
        )
        tracker.record_line("fig01a_4st_crlb_l2b_width_mix_iqr68", ln_4t, p_4t, y_4t)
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
            label="Forbidden Unbiased Region (< 4ST mixIQR68 Bound)",
        )
        tracker.record_poly_band("fig01a_4st_forbidden_band", poly_forb, p_4t, y_floor_vec, y_4t)
        y_min_a = min(y_min_a, float(np.min(y_4t)))
        y_max_a = max(y_max_a, float(np.max(y_4t)))

    emp_specs = (
        ("3st_rot_kf", "[CALYPSO RECO] 3ST Rotated [S15]", c_3st_blue, "o", "-", c_3st_blue, 5.4, 1.60, 6),
        ("3st_unrot_kf", "[CALYPSO RECO] 3ST Unrotated [S15]", c_3st_sky, "v", ":", "white", 5.3, 1.35, 5),
        ("4st_rot_kf", "[CALYPSO RECO] 4ST Rotated [S15]", c_4st_crimson, "s", "-", c_4st_crimson, 5.4, 1.65, 7),
        ("4st_unrot_kf", "[CALYPSO RECO] 4ST Unrotated [S15]", c_4st_orange, "^", ":", "white", 5.3, 1.35, 5),
    )

    entries_by_curve: dict[str, int] = {}
    for ckey, clbl, col, mk, ls, mfc, ms, lw, zord in emp_specs:
        by_e = curves.get(ckey, {}).get("by_energy", {})
        px, py, el, eh, n_tot = _extract_energy_series(
            by_e, lambda r: _ci_triple(r.get("iqr68"), ci95_pair=r.get("iqr68_ci95"))
        )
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
    ax_a.set_ylim(min(y_floor_a, y_min_a * 0.62), max(2.4, y_max_a * 3.2))
    ax_a.set_ylabel(r"Relative Curvature Resolution $p_{\mathrm{truth}}\,\sigma(q/p)$ ($\mathrm{IQR}_{68}/2$)")
    ax_a.set_title(
        "Stage 15 6-Curve Gluckstern–Billoir Closure: Complete FASERNU-04 Material Map & Fine-2D G4 mixIQR68 Bound\n"
        r"Muon Gun $10$–$5000$ GeV, Full-Station Good95 (3ST: S1&S2&S3, 4ST: IFT&S1&S2&S3), FASER Physical Frame F, 95% CIs",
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
        fontsize=6.8,
        columnspacing=0.9,
        handletextpad=0.5,
    )
    n3_r = entries_by_curve.get("3st_rot_kf", 0)
    n4_r = entries_by_curve.get("4st_rot_kf", 0)
    _stamp(
        ax_a,
        use_fms,
        "Simulation Internal",
        f"S15-B1 3ST (N={n3_r:,}) + S15-B2 4ST (N={n4_r:,}) | Full-Station Good95",
        loc="lower right",
        fontsize=7.6,
        opaque_box=True,
    )

    # ---- Panel B: CRLB Sanity eta = obs_iqr68 / mixIQR68 (3ST Rot & 4ST Rot: Grid + Per-Track) ----
    ax_b.axhline(1.0, color="#1f2937", ls="--", lw=1.3, zorder=3)
    eta_lo = 0.96
    eta_hi = 1.38

    eta_specs = (
        ("3st_rot_kf", "eta_grid_mix", "3ST Rot (Grid mixIQR68)", c_3st_blue, "o", "-", c_3st_blue, 5.1, 1.55, 7),
        ("3st_rot_kf", "eta_per_track_mix", "3ST Rot (Per-Track mixIQR68)", c_3st_sky, "o", "--", "white", 4.6, 1.30, 5),
        ("4st_rot_kf", "eta_grid_mix", "4ST Rot (Grid mixIQR68)", c_4st_crimson, "s", "-", c_4st_crimson, 5.1, 1.60, 8),
        ("4st_rot_kf", "eta_per_track_mix", "4ST Rot (Per-Track mixIQR68)", c_4st_orange, "s", "--", "white", 4.6, 1.30, 6),
    )
    for ckey, eta_field, lbl, col, mk, ls, mfc, ms, lw, zord in eta_specs:
        by_e = curves.get(ckey, {}).get("by_energy", {})
        px, py, el, eh, _ = _extract_energy_series(by_e, lambda r, k=eta_field: _ci_triple(r.get(k)))
        if px.size > 0:
            eb = ax_b.errorbar(
                px,
                py,
                yerr=[el, eh],
                fmt=f"{mk}{ls}",
                color=col,
                mfc=mfc,
                mew=1.2,
                ms=ms,
                lw=lw,
                capsize=2.0,
                zorder=zord,
                label=lbl,
            )
            tracker.record_line(f"fig01b_{ckey}_{eta_field}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            eta_lo = min(eta_lo, float(np.nanmin(py - el)))
            eta_hi = max(eta_hi, float(np.nanmax(py + eh)))

    use_log_b = eta_hi > 2.4
    if use_log_b:
        ax_b.set_yscale("log")
        y_bot_b = min(0.82, max(0.35, eta_lo * 0.85))
        y_top_b = max(2.8, eta_hi * 1.85)
    else:
        y_bot_b = min(0.86, max(0.50, eta_lo - 0.08))
        y_top_b = max(1.58, eta_hi + 0.28)
    ax_b.axhspan(y_bot_b, 1.0, color="#D55E00", alpha=0.095, zorder=1, label="Forbidden CRLB Violation (< 1.00)")
    ax_b.axhspan(1.05, 1.28, color=c_4st_green, alpha=0.08, zorder=1, label="Expected Rotated Band (1.05–1.28)")
    ax_b.set_ylim(y_bot_b, y_top_b)
    ax_b.set_ylabel(r"CRLB Ratio $\eta = \mathrm{obs\_IQR}_{68} / \mathrm{mixIQR}_{68}$")
    ax_b.grid(True, which="major", alpha=0.26)
    _safe_legend(
        ax_b,
        frameon=True,
        facecolor="white",
        framealpha=0.94,
        edgecolor="#cbd5e1",
        loc="upper left",
        ncol=3,
        fontsize=6.8,
        columnspacing=0.9,
    )

    # ---- Panel C: Paired Ratios (3ST Rot/Unrot, 4ST Rot/Unrot, 4ST Rot / 3ST Rot & Theory) ----
    ax_c.axhline(1.0, color="#1f2937", ls="--", lw=1.3, zorder=3)
    c_lo = 0.22
    c_hi = 1.12

    crlb_rat = paired.get("st4_over_st3_crlb_mix_iqr68", {})
    p_cr_raw = crlb_rat.get("p_grid_GeV") or []
    y_cr_raw = crlb_rat.get("L2b_width") or []
    if len(p_cr_raw) > 1 and len(p_cr_raw) == len(y_cr_raw):
        p_cr = np.asarray([float(v) if v is not None else np.nan for v in p_cr_raw], dtype=np.float64)
        y_cr = np.asarray([float(v) if v is not None else np.nan for v in y_cr_raw], dtype=np.float64)
        m_cr = np.isfinite(p_cr) & np.isfinite(y_cr)
        if int(np.sum(m_cr)) > 1:
            ln_cr = ax_c.plot(
                p_cr[m_cr],
                y_cr[m_cr],
                color=c_4st_green,
                ls="-",
                lw=2.1,
                zorder=4,
                label="[THEORETICAL BOUND] 4ST / 3ST mixIQR68 (L2b-width)",
            )
            tracker.record_line("fig01c_st4_over_st3_crlb_mix_iqr68", ln_cr, p_cr[m_cr], y_cr[m_cr])
            c_lo = min(c_lo, float(np.nanmin(y_cr[m_cr])))
            c_hi = max(c_hi, float(np.nanmax(y_cr[m_cr])))

    ratio_specs = (
        ("rot_over_unrot_3st_kf", "3ST Rot / Unrot (Paired)", c_3st_blue, "o", "-", 5.0, 1.50, 6),
        ("rot_over_unrot_4st_kf", "4ST Rot / Unrot (Paired)", c_4st_crimson, "s", "-", 5.0, 1.55, 7),
        ("st4_over_st3_rot_kf_paired", "4ST Rot / 3ST Rot (Paired)", c_purple, "D", "-", 5.1, 1.60, 8),
    )
    for rkey, rlbl, col, mk, ls, ms, lw, zord in ratio_specs:
        node = paired.get(rkey)
        actual_lbl = rlbl
        if rkey == "st4_over_st3_rot_kf_paired" and (not isinstance(node, Mapping) or not node.get("by_energy")):
            node = paired.get("st4_over_st3_rot_kf_unpaired")
            actual_lbl = "4ST Rot / 3ST Rot (Unpaired)"
        by_e = (node or {}).get("by_energy", {}) if isinstance(node, Mapping) else {}
        px, py, el, eh, n_p = _extract_energy_series(by_e, lambda r: _ci_triple(r.get("iqr68_ratio")))
        if px.size > 0:
            lbl_n = f"{actual_lbl} (N={n_p:,})" if n_p > 0 else actual_lbl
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
    ax_c.set_ylim(max(0.0, c_lo - 0.14), max(1.14, c_hi + 0.14))
    ax_c.set_xlabel(
        r"Truth Momentum at Station Entrance $p_{\mathrm{truth}}$ [GeV] (3ST: S1, 4ST: IFT; Full-Station Good95, FASER Frame F)"
    )
    ax_c.set_ylabel(r"Paired $\mathrm{IQR}_{68}/2$ Ratio")
    ax_c.grid(True, which="major", alpha=0.26)
    _safe_legend(
        ax_c,
        frameon=True,
        facecolor="white",
        framealpha=0.94,
        edgecolor="#cbd5e1",
        loc="lower left",
        ncol=2,
        fontsize=6.8,
        borderpad=0.35,
        labelspacing=0.30,
    )

    fig.subplots_adjust(left=0.085, right=0.975, top=0.935, bottom=0.06, hspace=0.08)
    plotted_tables["fig01_6curve_gluckstern_hero"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig01_6curve_gluckstern_hero",
        "Stage 15 6-Curve Gluckstern-Billoir Closure (Full-Station Good95, CRLB eta & Paired Ratios)",
        "Stage 15 Blueprint §5.2 Fig 1",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 2: 4-Panel Stage 14 -> Stage 15 Material Completion Closure
# ---------------------------------------------------------------------------


def _aggregate_material_blocks(
    material_profiles: Mapping[str, Any] | None,
) -> tuple[list[str], np.ndarray, np.ndarray, int, float | None, bool]:
    """Compute per-block `t/X0` for G4 `(25, 0)` vs ACTS S15 surface inventory.

    Prefers exact `tx0_at_25_0` on ACTS surfaces (apples-to-apples with G4 `(25, 0) mm`);
    returns `used_tx0_at_25_0=False` when falling back to full-grid `median_tx0`/`mean_tx0`.
    """
    if not isinstance(material_profiles, Mapping) or not material_profiles.get("present"):
        empty = np.array([], dtype=np.float64)
        return [], empty, empty, 0, None, False

    g4_totals = material_profiles.get("g4_2d", {}).get("block_totals_at_25_0", {})
    acts_node = material_profiles.get("acts_s15", {})
    acts_surfs = acts_node.get("surfaces", [])
    n_acts_surfs = int(acts_node.get("n_nonzero_surfaces", len(acts_surfs)) or 0)

    if not g4_totals and not acts_surfs:
        empty = np.array([], dtype=np.float64)
        return [], empty, empty, n_acts_surfs, None, False

    sct_max_tx0: float | None = None
    sct_surfs_seen = 0
    sct_surfs_with_25_0 = 0
    for s in acts_surfs:
        vol_raw = s.get("volume")
        try:
            vol = int(vol_raw) if vol_raw is not None else None
        except (TypeError, ValueError):
            vol = None
        if vol in (2, 25, 27, 29):
            sct_surfs_seen += 1
            if _safe_float(s.get("tx0_at_25_0")) is not None:
                sct_surfs_with_25_0 += 1
            mt = _safe_float(s.get("max_tx0"))
            if mt is not None:
                sct_max_tx0 = mt if sct_max_tx0 is None else max(sct_max_tx0, mt)

    any_25_0 = any(_safe_float(s.get("tx0_at_25_0")) is not None for s in acts_surfs)
    used_tx0_at_25_0 = bool(any_25_0 and (sct_surfs_seen == 0 or sct_surfs_with_25_0 == sct_surfs_seen))

    labels: list[str] = []
    g4_vals: list[float] = []
    acts_vals: list[float] = []
    for spec in MATERIAL_BLOCK_SPECS:
        g4_sum = 0.0
        has_g4 = False
        for gk in spec["g4_keys"]:
            v = _safe_float(g4_totals.get(gk))
            if v is not None:
                g4_sum += v
                has_g4 = True

        acts_sum = 0.0
        has_acts = False
        stat_key = spec["acts_stat"]
        target_vols = spec["acts_vols_25_0"] if used_tx0_at_25_0 else spec["acts_vols"]
        for s in acts_surfs:
            vol_raw = s.get("volume")
            try:
                svol = int(vol_raw) if vol_raw is not None else None
            except (TypeError, ValueError):
                svol = None
            if svol in target_vols:
                sv = (
                    _safe_float(s.get("tx0_at_25_0"))
                    if used_tx0_at_25_0
                    else _safe_float(s.get(stat_key, s.get("mean_tx0")))
                )
                if sv is not None:
                    acts_sum += sv
                    has_acts = True

        if has_g4 or has_acts:
            labels.append(spec["label"])
            g4_vals.append(g4_sum if has_g4 else math.nan)
            acts_vals.append(acts_sum if has_acts else math.nan)

    return (
        labels,
        np.asarray(g4_vals, dtype=np.float64),
        np.asarray(acts_vals, dtype=np.float64),
        n_acts_surfs,
        sct_max_tx0,
        used_tx0_at_25_0,
    )


def _resolve_l2a_closure_source(
    l2a_node: Mapping[str, Any],
) -> tuple[Mapping[str, Any], Mapping[str, Any], str]:
    """Resolve matched Stage 14 vs Stage 15 `L2a_ACTS / L2a_G4` blocks for `fig02` Panel (a).

    Prefers apples-to-apples matched methods in `l2a_node["by_method"]` (`per_track_median`,
    then `inner_bore_r50`, then `aperture_in_bore_mix_iqr68`) when populated with finite
    Stage 14 & Stage 15 points, falling back cleanly to top-level `3st` / `4st_pb`.
    """
    def _has_finite_keys(block: Mapping[str, Any], keys: Sequence[str]) -> bool:
        if not isinstance(block, Mapping):
            return False
        for row in block.values():
            if not isinstance(row, Mapping):
                continue
            for k in keys:
                if _safe_float(row.get(k)) is not None:
                    return True
        return False

    by_method = l2a_node.get("by_method")
    if isinstance(by_method, Mapping):
        for mkey, mlabel in (
            ("per_track_median", "Matched: Per-Track Median"),
            ("inner_bore_r50", r"Matched: Inner-Bore $r \leq 50$ mm"),
            ("aperture_in_bore_mix_iqr68", "Matched: In-Bore mixIQR68"),
        ):
            mblk = by_method.get(mkey)
            if not isinstance(mblk, Mapping):
                continue
            b3 = mblk.get("3st") if isinstance(mblk.get("3st"), Mapping) else {}
            b4 = (
                mblk.get("4st_pb")
                if isinstance(mblk.get("4st_pb"), Mapping)
                else (mblk.get("4st") if isinstance(mblk.get("4st"), Mapping) else {})
            )
            has_s14 = _has_finite_keys(b3, ("s14_L2a_ACTS_over_G4", "s14_ratio")) or _has_finite_keys(
                b4, ("s14_L2a_ACTS_over_G4", "s14_ratio")
            )
            has_s15 = _has_finite_keys(b3, ("s15_L2a_ACTS_over_G4", "s15_ratio")) or _has_finite_keys(
                b4, ("s15_L2a_ACTS_over_G4", "s15_ratio")
            )
            if has_s14 and has_s15:
                return b3, b4, mlabel

    b3_top = l2a_node.get("3st") if isinstance(l2a_node.get("3st"), Mapping) else {}
    b4_top = (
        l2a_node.get("4st_pb")
        if isinstance(l2a_node.get("4st_pb"), Mapping)
        else (l2a_node.get("4st") if isinstance(l2a_node.get("4st"), Mapping) else {})
    )
    pm = str(l2a_node.get("primary_method") or "").strip()
    pretty_map = {
        "per_track_median": "Matched: Per-Track Median",
        "inner_bore_r50": r"Matched: Inner-Bore $r \leq 50$ mm",
        "aperture_in_bore_mix_iqr68": "Matched: In-Bore mixIQR68",
    }
    lbl = pretty_map.get(pm, "[THEORETICAL BOUND] Fine-2D G4 vs ACTS")
    return b3_top, b4_top, lbl


def plot_fig02_material_completion_closure(
    summary: Mapping[str, Any],
    bin_counts: Mapping[str, Any] | None,
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(15.2, 10.8))

    mat_cl = summary.get("material_closure_s14_vs_s15", {})
    l2a_node = mat_cl.get("l2a_acts_over_g4", {})
    arm_deltas = mat_cl.get("arm_deltas", {})
    rim_root = mat_cl.get("outer_bore_rim_80_95mm", {})

    c_blue = _c("faser:blue", use_fms)
    c_sky = _c("faser:sky", use_fms)
    c_green = _c("faser:green", use_fms)
    c_orange = "#D97706"
    c_crimson = "#C81E1E"
    c_purple = _c("faser:purple", use_fms)

    # ---- Panel (a): L2a_ACTS / L2a_G4 (Stage 14 vs Stage 15, 3ST & 4ST) ----
    ax = axes[0, 0]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    ax.axhspan(0.92, 1.00, color=c_green, alpha=0.12, label="Stage 15 Target Band [0.92, 1.00]")
    lo_a, hi_a = 0.65, 1.05

    l2a_3st, l2a_4st, l2a_method_lbl = _resolve_l2a_closure_source(l2a_node)
    l2a_by_topo = {"3st": l2a_3st, "4st_pb": l2a_4st}

    def _pick_l2a_val(rec: Mapping[str, Any], primary: str, alt: str) -> tuple[float | None, float, float]:
        v = _safe_float(rec.get(primary))
        if v is None:
            v = _safe_float(rec.get(alt))
        return v, 0.0, 0.0

    pa_specs = (
        ("3st", "s14_L2a_ACTS_over_G4", "s14_ratio", "3ST Stage 14 (Incomplete Map)", c_sky, "o", "--", "white", 5.0, 1.45),
        ("3st", "s15_L2a_ACTS_over_G4", "s15_ratio", "3ST Stage 15 (Complete 24-Surf)", c_blue, "o", "-", c_blue, 5.4, 1.65),
        ("4st_pb", "s14_L2a_ACTS_over_G4", "s14_ratio", "4ST Stage 14 (Incomplete Map)", c_orange, "s", "--", "white", 5.0, 1.45),
        ("4st_pb", "s15_L2a_ACTS_over_G4", "s15_ratio", "4ST Stage 15 (Complete 24-Surf)", c_crimson, "s", "-", c_crimson, 5.4, 1.65),
    )
    for topo, fkey, alt_key, lbl, col, mk, ls, mfc, ms, lw in pa_specs:
        by_e = l2a_by_topo.get(topo, {})
        px, py, _, _, _ = _extract_energy_series(by_e, lambda r, k=fkey, ak=alt_key: _pick_l2a_val(r, k, ak))
        if px.size > 0:
            ln = ax.plot(px, py, color=col, marker=mk, ls=ls, mfc=mfc, mew=1.25, ms=ms, lw=lw, label=lbl)
            tracker.record_line(f"fig02a_{topo}_{fkey}", ln, px, py)
            lo_a = min(lo_a, float(np.nanmin(py)))
            hi_a = max(hi_a, float(np.nanmax(py)))

    _format_log_p_axis(ax, (8.5, 6200.0))
    ax.set_ylim(max(0.45, lo_a - 0.06), max(1.06, hi_a + 0.06))
    ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV] (FASER Physical Frame F)")
    ax.set_ylabel(r"Material Fidelity Ratio $L_{2a,\mathrm{ACTS}} / L_{2a,\mathrm{G4}}$")
    ax.set_title(r"(a) Material Map Closure: $L_{2a,\mathrm{ACTS}} / L_{2a,\mathrm{G4}}$ (Stage 14 $\to$ Stage 15)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="lower right", fontsize=6.9)
    _stamp(ax, use_fms, "Simulation Internal", l2a_method_lbl, loc="lower left", fontsize=7.2)

    # ---- Panel (b): Calypso pull_qop (Stage 14 vs Stage 15, 3ST Rot & 4ST Rot) ----
    ax = axes[0, 1]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    ax.axhspan(0.95, 1.10, color=c_green, alpha=0.07, label="Pull Gate: 3ST [0.95, 1.08] / 4ST [0.95, 1.10]")
    ax.axhspan(0.95, 1.08, color=c_green, alpha=0.07)
    lo_b, hi_b = 0.88, 1.32

    base_sel_tag = ""
    if arm_deltas.get("4st", {}).get("selections", {}).get("full_station_good95", {}).get("baseline_selection") == "inclusive_good95":
        base_sel_tag = " [Incl.]"
    pb_specs = (
        ("3st", "pull_qop_s14", f"3ST Rot Stage 14 / S13{base_sel_tag}", c_sky, "o", "--", "white", 5.0, 1.45),
        ("3st", "pull_qop_s15", "3ST Rot Stage 15 [Full-3ST Good95]", c_blue, "o", "-", c_blue, 5.4, 1.65),
        ("4st", "pull_qop_s14", f"4ST Rot Stage 14 Baseline{base_sel_tag}", c_orange, "s", "--", "white", 5.0, 1.45),
        ("4st", "pull_qop_s15", "4ST Rot Stage 15 [Full-4ST Good95]", c_crimson, "s", "-", c_crimson, 5.4, 1.65),
    )
    for topo, fkey, lbl, col, mk, ls, mfc, ms, lw in pb_specs:
        by_e = arm_deltas.get(topo, {}).get("selections", {}).get("full_station_good95", {}).get("by_energy", {})
        px, py, _, _, _ = _extract_energy_series(by_e, lambda r, k=fkey: (_safe_float(r.get(k)), 0.0, 0.0))
        if px.size > 0:
            ln = ax.plot(px, py, color=col, marker=mk, ls=ls, mfc=mfc, mew=1.25, ms=ms, lw=lw, label=lbl)
            tracker.record_line(f"fig02b_{topo}_{fkey}", ln, px, py)
            lo_b = min(lo_b, float(np.nanmin(py)))
            hi_b = max(hi_b, float(np.nanmax(py)))

    _format_log_p_axis(ax, (8.5, 6200.0))
    ax.set_ylim(max(0.50, lo_b - 0.08), max(1.36, hi_b + 0.14))
    ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV] (Full-Station Good95)")
    ax.set_ylabel(r"Curvature Pull Width $\mathrm{IQR}_{68}/2\,[(q/p_{\mathrm{fit}}-q/p_{\mathrm{true}})/\sigma_{\mathrm{KF}}]$")
    ax.set_title(r"(b) Real Calypso $\mathrm{pull}_{q/p}$ Calibration Recovery (Stage 14 $\to$ Stage 15)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="upper right", fontsize=6.9)

    # ---- Panel (c): Outer-Bore r_max in [80, 95] mm Rim Recovery (Yoke Chimera Removal) ----
    ax = axes[1, 0]
    ax_r = ax.twinx()
    ax.tick_params(axis="y", right=False, which="both")
    ax_r.tick_params(axis="y", left=False, which="both")

    lo_c_ratio, hi_c_ratio = 0.65, 1.12
    lo_cr, hi_cr = 0.85, 1.45
    plotted_rim_ratio = False

    for topo, lbl, col, mk in (
        ("3st", "3ST Rim IQR68 Ratio (S15 / S13) [left]", c_blue, "o"),
        ("4st", "4ST Rim IQR68 Ratio (S15 / S14) [left]", c_crimson, "s"),
    ):
        by_e = rim_root.get(topo, {}).get("selections", {}).get("full_station_good95", {}).get("by_energy", {})
        px, py, el, eh, _ = _extract_energy_series(by_e, lambda r: _ci_triple(r.get("iqr68_ratio_s15_over_baseline")))
        if px.size > 0:
            eb = ax.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}-", color=col, ms=5.0, lw=1.55, capsize=2.1, label=lbl, zorder=6
            )
            tracker.record_line(f"fig02c_rim_iqr_ratio_{topo}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_c_ratio = min(lo_c_ratio, float(np.nanmin(py - el)))
            hi_c_ratio = max(hi_c_ratio, float(np.nanmax(py + eh)))
            plotted_rim_ratio = True

    lo_c_fb: float | None = None
    hi_c_fb: float | None = None
    if plotted_rim_ratio:
        ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2, zorder=2)
    else:
        # Fallback when baseline shards are absent: show S15 rim IQR68 directly on left axis
        for topo, lbl, col, mk in (
            ("3st", "3ST S15 Rim [80,95] mm IQR68 [left]", c_blue, "o"),
            ("4st", "4ST S15 Rim [80,95] mm IQR68 [left]", c_crimson, "s"),
        ):
            by_e = rim_root.get(topo, {}).get("selections", {}).get("full_station_good95", {}).get("by_energy", {})
            px, py, el, eh, _ = _extract_energy_series(
                by_e, lambda r: _ci_triple((r.get("stage15_rim") or {}).get("iqr68"))
            )
            if px.size > 0:
                eb = ax.errorbar(
                    px, py, yerr=[el, eh], fmt=f"{mk}-", color=col, ms=5.0, lw=1.55, capsize=2.1, label=lbl, zorder=6
                )
                tracker.record_line(f"fig02c_rim_iqr_s15_{topo}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
                v_lo = float(np.nanmin(py - el))
                v_hi = float(np.nanmax(py + eh))
                lo_c_fb = v_lo if lo_c_fb is None else min(lo_c_fb, v_lo)
                hi_c_fb = v_hi if hi_c_fb is None else max(hi_c_fb, v_hi)

    # Right axis: 4ST (or 3ST fallback) outer-bore rim pull_qop Baseline vs Stage 15
    rim_pull_topo = "4st" if rim_root.get("4st", {}).get("present") else "3st"
    by_e_rp = rim_root.get(rim_pull_topo, {}).get("selections", {}).get("full_station_good95", {}).get("by_energy", {})
    has_right_c = False
    for side_key, lbl, col, mk, ls, mfc in (
        ("baseline_rim", f"{rim_pull_topo.upper()} Rim Pull Baseline [right]", c_orange, "^", "--", "white"),
        ("stage15_rim", f"{rim_pull_topo.upper()} Rim Pull Stage 15 [right]", c_green, "D", "-.", c_green),
    ):
        px, py, el, eh, _ = _extract_energy_series(
            by_e_rp, lambda r, sk=side_key: _ci_triple((r.get(sk) or {}).get("pull_iqr68"))
        )
        if px.size > 0:
            eb = ax_r.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}{ls}", color=col, mfc=mfc, mew=1.2, ms=4.7, lw=1.4, capsize=1.9,
                label=lbl, zorder=5,
            )
            tracker.record_line(f"fig02c_rim_pull_{rim_pull_topo}_{side_key}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_cr = min(lo_cr, float(np.nanmin(py - el)))
            hi_cr = max(hi_cr, float(np.nanmax(py + eh)))
            has_right_c = True

    _format_log_p_axis(ax, (8.5, 6200.0))
    if plotted_rim_ratio:
        ax.set_ylim(max(0.0, lo_c_ratio - 0.10), max(1.16, hi_c_ratio + 0.16))
        ax.set_ylabel(r"Outer-Bore Rim $\mathrm{IQR}_{68}$ Ratio (S15 / Baseline)")
    else:
        fb_lo = lo_c_fb if lo_c_fb is not None else 0.0
        fb_hi = hi_c_fb if hi_c_fb is not None else 0.10
        ax.set_ylim(max(0.0, fb_lo * 0.7), max(fb_hi * 1.45, fb_lo + 0.02))
        ax.set_ylabel(r"Outer-Bore Rim $p_{\mathrm{truth}}\,\sigma(q/p)$ ($\mathrm{IQR}_{68}/2$)")
    if has_right_c:
        ax_r.set_ylim(max(0.0, lo_cr - 0.12), max(1.50, hi_cr + 0.22))
        ax_r.set_ylabel(r"Outer-Bore Rim $\mathrm{pull}_{q/p}$ ($\mathrm{IQR}_{68}/2$)", color=c_green)
    else:
        ax_r.set_yticks([])

    ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV] ($r_{\max} \in [80, 95]$ mm, Full-Station Good95)")
    ax.set_title(r"(c) Outer-Bore Rim $r_{\max}\in[80,95]$ mm: NdFeB Yoke Chimera Removal")
    ax.grid(True, alpha=0.25)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax_r.get_legend_handles_labels()
    _safe_legend(
        ax, h1 + h2, l1 + l2, frameon=True, facecolor="white", framealpha=0.93,
        edgecolor="#cbd5e1", loc="lower left", fontsize=6.6,
    )

    # ---- Panel (d): Longitudinal t/X0 Profile (G4 FASERNU-04 at (25, 0) vs ACTS S15 Map) ----
    ax = axes[1, 1]
    mat_prof = (bin_counts or {}).get("material_profiles") if isinstance(bin_counts, Mapping) else None
    blk_labels, g4_blk, acts_blk, n_acts_surfs, sct_max_tx0, used_25_0 = _aggregate_material_blocks(mat_prof)

    if blk_labels:
        x_b = np.arange(len(blk_labels), dtype=np.float64)
        w = 0.37
        m_g4 = np.isfinite(g4_blk) & (g4_blk > 0.0)
        m_ac = np.isfinite(acts_blk) & (acts_blk > 0.0)
        y_vals_d: list[float] = []
        if np.any(m_g4):
            b_g4 = ax.bar(
                x_b[m_g4] - 0.5 * w,
                g4_blk[m_g4],
                width=w,
                color=c_blue,
                edgecolor="#1f2937",
                lw=0.7,
                alpha=0.88,
                label=r"Geant4 FASERNU-04 at $(x_F, y_F) = (25, 0)$ mm",
            )
            tracker.record_bars("fig02d_tx0_g4_25_0", b_g4, g4_blk[m_g4])
            y_vals_d.extend(g4_blk[m_g4].tolist())
        if np.any(m_ac):
            acts_lbl = (
                rf"ACTS Stage 15 Map at $(25, 0)$ mm ({n_acts_surfs} Surfaces)"
                if used_25_0
                else f"ACTS Stage 15 Map [full-grid median] ({n_acts_surfs} Surfaces)"
            )
            b_ac = ax.bar(
                x_b[m_ac] + 0.5 * w,
                acts_blk[m_ac],
                width=w,
                color=c_crimson,
                edgecolor="#1f2937",
                lw=0.7,
                alpha=0.88,
                label=acts_lbl,
            )
            tracker.record_bars("fig02d_tx0_acts_s15", b_ac, acts_blk[m_ac])
            y_vals_d.extend(acts_blk[m_ac].tolist())

        ax.set_yscale("log")
        ymin_d = max(5.0e-4, min(y_vals_d) * 0.45) if y_vals_d else 1.0e-3
        ymax_d = max(80.0, max(y_vals_d) * 6.5) if y_vals_d else 80.0
        ax.set_ylim(ymin_d, ymax_d)
        for i in range(len(blk_labels)):
            vg = g4_blk[i] if i < g4_blk.size else math.nan
            va = acts_blk[i] if i < acts_blk.size else math.nan
            top_v = np.nanmax([vg, va])
            if math.isfinite(top_v) and top_v > 0.0:
                lbl_t = f"{top_v:.2f}" if top_v >= 1.0 else f"{top_v:.4f}"
                ax.text(x_b[i], top_v * 1.22, lbl_t, ha="center", va="bottom", fontsize=6.4, color="#1f2937", weight="bold")

        badge_parts = [f"ACTS S15: {n_acts_surfs} active/passive surfaces"]
        chimera_ok = True
        if sct_max_tx0 is not None:
            chimera_ok = bool(sct_max_tx0 < 0.25)
            if chimera_ok:
                badge_parts.append(f"max SCT bin t/X0 = {sct_max_tx0:.3f} (< 0.25, 0 chimeras)")
            else:
                badge_parts.append(f"max SCT bin t/X0 = {sct_max_tx0:.3f} (>= 0.25, CHIMERA CHECK!)")
        ax.text(
            0.98, 0.72, "\n".join(badge_parts), transform=ax.transAxes, ha="right", va="top",
            fontsize=6.8, weight="bold",
            bbox={
                "boxstyle": "round,pad=0.28",
                "facecolor": "#f0fdf4" if chimera_ok else "#fef2f2",
                "edgecolor": "#86efac" if chimera_ok else "#fca5a5",
            },
        )
        ax.set_xticks(x_b)
        ax.set_xticklabels(blk_labels, fontsize=7.6)
        ax.set_xlabel(r"Longitudinal FASERNU-04 Material Block along $z_F$ ($-1915$ to $+2480$ mm)")
        ax.set_ylabel(r"Material Budget per Block $t / X_0$ [radiation lengths]")
        ax.set_title(
            rf"(d) Longitudinal $t/X_0$ Inventory: Geant4 FASERNU-04 vs ACTS S15 ({n_acts_surfs} Surfaces)"
        )
        ax.grid(axis="y", which="major", alpha=0.25)
        _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="upper right", fontsize=6.6)
    else:
        # Clean data-driven fallback if bin_counts.material_profiles was not passed: kappa_KF S14 vs S15
        ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
        ax.axhspan(0.97, 1.03, color=c_green, alpha=0.12, label="Target [0.97, 1.03]")
        lo_k, hi_k = 0.90, 1.10
        for topo, fkey, lbl, col, mk, ls, mfc in (
            ("3st", "kappa_kf_s14", r"3ST Stage 14 $\kappa_{\mathrm{KF}}$", c_sky, "o", "--", "white"),
            ("3st", "kappa_kf_s15", r"3ST Stage 15 $\kappa_{\mathrm{KF}}$", c_blue, "o", "-", c_blue),
            ("4st", "kappa_kf_s14", r"4ST Stage 14 $\kappa_{\mathrm{KF}}$", c_orange, "s", "--", "white"),
            ("4st", "kappa_kf_s15", r"4ST Stage 15 $\kappa_{\mathrm{KF}}$", c_crimson, "s", "-", c_crimson),
        ):
            by_e = arm_deltas.get(topo, {}).get("selections", {}).get("full_station_good95", {}).get("by_energy", {})
            px, py, _, _, _ = _extract_energy_series(by_e, lambda r, k=fkey: (_safe_float(r.get(k)), 0.0, 0.0))
            if px.size > 0:
                ln = ax.plot(px, py, color=col, marker=mk, ls=ls, mfc=mfc, mew=1.2, ms=5.0, lw=1.5, label=lbl)
                tracker.record_line(f"fig02d_fallback_{topo}_{fkey}", ln, px, py)
                lo_k = min(lo_k, float(np.nanmin(py)))
                hi_k = max(hi_k, float(np.nanmax(py)))
        _format_log_p_axis(ax, (8.5, 6200.0))
        ax.set_ylim(max(0.5, lo_k - 0.06), hi_k + 0.08)
        ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV]")
        ax.set_ylabel(r"Kalman Honesty $\kappa_{\mathrm{KF}}$")
        ax.set_title(r"(d) $\kappa_{\mathrm{KF}}$ Closure (Stage 14 $\to$ Stage 15)")
        ax.grid(True, alpha=0.25)
        _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="upper right", fontsize=6.9)

    fig.suptitle(
        "Stage 15 Complete FASERNU-04 Material Map Closure (Stage 14 → Stage 15, 24 Active+Passive Surfaces)\n"
        r"FASER Physical Frame F, Full-Station Good95, 3ST (S15-B1) & 4ST (S15-B2), $10$–$5000$ GeV",
        fontsize=11.4,
        y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig02_material_completion_closure"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig02_material_completion_closure",
        "Stage 14 -> Stage 15 Material Completion Closure: L2a_ACTS/G4, pull_qop, Outer-Bore Rim & t/X0 Inventory",
        "Stage 15 Blueprint §5.2 Fig 2",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 3: 4-Panel Low-Energy Topology & Pb-Straggling Diagnostic (10-60 GeV)
# ---------------------------------------------------------------------------


def plot_fig03_low_energy_topology_and_eloss(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(15.2, 10.8))

    sc = summary.get("six_curves", {})
    full_curves = sc.get("curves", {})
    incl_curves = sc.get("inclusive_good95_curves", {})
    topo_root = summary.get("topology_breakdown_10_60", {})
    topo_fwd = topo_root.get("arms", {}).get("rot_4st_fwd", {}).get("by_energy", {})
    bwd_vs_fwd = topo_root.get("rot_4st_bwd_vs_fwd", {})
    eloss_10_60 = topo_root.get("eloss_benchmarks", {}).get("by_energy_10_60", {})

    c_blue = _c("faser:blue", use_fms)
    c_sky = _c("faser:sky", use_fms)
    c_green = _c("faser:green", use_fms)
    c_orange = "#D97706"
    c_crimson = "#C81E1E"
    c_purple = _c("faser:purple", use_fms)

    # ---- Panel (a): Full-Station Good95 vs Inclusive Good95 IQR68/2 (10-60 GeV) ----
    ax = axes[0, 0]
    lo_a, hi_a = 0.010, 0.025
    pa_specs = (
        ("4st_rot_kf", incl_curves, "4ST Rot Inclusive Good95 (all stubs)", c_orange, "s", "--", "white", 5.3, 1.50),
        ("4st_rot_kf", full_curves, "4ST Rot Full-4ST Good95 (IFT&S1&S2&S3)", c_crimson, "s", "-", c_crimson, 5.5, 1.70),
        ("3st_rot_kf", incl_curves, "3ST Rot Inclusive Good95", c_sky, "o", "--", "white", 5.1, 1.40),
        ("3st_rot_kf", full_curves, "3ST Rot Full-3ST Good95 (S1&S2&S3)", c_blue, "o", "-", c_blue, 5.3, 1.60),
    )
    p10_vals: dict[str, float] = {}
    for ckey, src_map, lbl, col, mk, ls, mfc, ms, lw in pa_specs:
        by_e = src_map.get(ckey, {}).get("by_energy", {})
        px, py, el, eh, n_tot = _extract_energy_series(
            by_e,
            lambda r: _ci_triple(r.get("iqr68"), ci95_pair=r.get("iqr68_ci95")),
            p_min=10.0,
            p_max=60.0,
        )
        sel_tag = "incl" if src_map is incl_curves else "full"
        if px.size > 0:
            eb = ax.errorbar(
                px, py * 100.0, yerr=[el * 100.0, eh * 100.0], fmt=f"{mk}{ls}",
                color=col, mfc=mfc, mew=1.25, ms=ms, lw=lw, capsize=2.2,
                label=f"{lbl} (N={n_tot:,})",
            )
            tracker.record_line(
                f"fig03a_{ckey}_{sel_tag}", eb, px, py, ref_err_lo=el, ref_err_hi=eh, y_scale=100.0
            )
            lo_a = min(lo_a, float(np.nanmin(py - el)))
            hi_a = max(hi_a, float(np.nanmax(py + eh)))
            if math.isclose(float(px[0]), 10.0):
                p10_vals[f"{ckey}_{sel_tag}"] = float(py[0])

    if "4st_rot_kf_incl" in p10_vals and "4st_rot_kf_full" in p10_vals:
        v_inc = p10_vals["4st_rot_kf_incl"] * 100.0
        v_ful = p10_vals["4st_rot_kf_full"] * 100.0
        callout = f"10 GeV 4ST Rot:\nInclusive {v_inc:.2f}% → Full-4ST {v_ful:.2f}%"
        if "3st_rot_kf_full" in p10_vals:
            callout += f"\n(3ST Full-3ST: {p10_vals['3st_rot_kf_full'] * 100.0:.2f}%)"
        ax.text(
            0.97, 0.96, callout, transform=ax.transAxes, ha="right", va="top", fontsize=7.1, weight="bold",
            bbox={"boxstyle": "round,pad=0.30", "facecolor": "#fef2f2", "edgecolor": "#fca5a5"},
        )

    _format_log_p_axis(ax, (8.8, 68.0), ticks=TOPOLOGY_ENERGIES_10_60_GEV)
    ax.set_ylim(max(0.0, lo_a * 100.0 - 0.35), hi_a * 100.0 + 0.75)
    ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV] (FASER Frame F)")
    ax.set_ylabel(r"Relative Resolution $p_{\mathrm{truth}}\,\sigma(q/p)$ ($\mathrm{IQR}_{68}/2$) [%]")
    ax.set_title("(a) Anomaly 2 Closure: Full-Station vs Inclusive Good95 (10–60 GeV)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="lower left", fontsize=6.6)
    _stamp(ax, use_fms, "Simulation Internal", "[CALYPSO RECO] Stage 15", loc="lower right", fontsize=7.2)

    # ---- Panel (b): 4-ST Station-Topology Fractions + Full-4ST Event Acceptance (10-60 GeV) ----
    ax = axes[0, 1]
    topo_es = [p for p in TOPOLOGY_ENERGIES_10_60_GEV if f"{p:.0f}" in topo_fwd]
    if topo_es:
        x_t = np.arange(len(topo_es), dtype=np.float64)
        topo_styles = (
            ("full_4st", "Full-4ST (IFT & S1 & S2 & S3)", c_green),
            ("no_s3", "No-S3 (Bore-Exit Stub, L truncated)", c_crimson),
            ("no_s1_s2", "No-S1/S2 (Partial Stub)", c_orange),
            ("no_ift", "No-IFT (3-ST Fallback Stub)", c_purple),
        )
        # Precompute Full-4ST event acceptance (acceptance_of_events with Wilson CI) per Blueprint §5.2 Fig 3
        acc_x, acc_y, acc_el, acc_eh = [], [], [], []
        acc_pct_by_idx: dict[int, float] = {}
        for idx_p, p in enumerate(topo_es):
            rv, rel, reh = _wilson_triple(
                topo_fwd[f"{p:.0f}"].get("topologies", {}).get("full_4st", {}).get("acceptance_of_events")
            )
            if rv is not None:
                acc_x.append(float(idx_p))
                acc_y.append(rv)
                acc_el.append(rel or 0.0)
                acc_eh.append(reh or 0.0)
                acc_pct_by_idx[idx_p] = rv * 100.0

        cum_bot = np.zeros(len(topo_es), dtype=np.float64)
        for t_key, t_lbl, t_col in topo_styles:
            fracs = np.array(
                [
                    float(
                        _safe_float(
                            topo_fwd[f"{p:.0f}"].get("topologies", {}).get(t_key, {}).get("fraction_of_inclusive", {}).get("rate")
                        )
                        or 0.0
                    )
                    for p in topo_es
                ],
                dtype=np.float64,
            )
            bars = ax.bar(
                x_t,
                fracs * 100.0,
                bottom=cum_bot * 100.0,
                width=0.60,
                color=t_col,
                edgecolor="#1f2937",
                lw=0.65,
                alpha=0.86,
                label=t_lbl,
                zorder=2,
            )
            tracker.record_bars(
                f"fig03b_topo_frac_{t_key}", bars, fracs, y_scale=100.0, ref_bottom=cum_bot
            )
            for i, fv in enumerate(fracs):
                if fv >= 0.065:
                    yc = (cum_bot[i] + 0.5 * fv) * 100.0
                    if t_key == "full_4st" and i in acc_pct_by_idx:
                        acc_pct = acc_pct_by_idx[i]
                        if abs(yc - acc_pct) < 12.0:
                            lo_bar = cum_bot[i] * 100.0 + 6.0
                            hi_bar = (cum_bot[i] + fv) * 100.0 - 6.0
                            cand_dn = max(lo_bar, acc_pct - 15.0)
                            cand_up = min(hi_bar, acc_pct + 15.0)
                            if yc <= acc_pct:
                                yc = cand_dn if abs(cand_dn - acc_pct) >= abs(cand_up - acc_pct) else cand_up
                            else:
                                yc = cand_up if abs(cand_up - acc_pct) >= abs(cand_dn - acc_pct) else cand_dn
                    txt_c = "white" if t_key in ("full_4st", "no_s3") else "#1f2937"
                    ax.text(x_t[i], yc, f"{fv * 100.0:.1f}%", ha="center", va="center", fontsize=6.9, color=txt_c, weight="bold", zorder=4)
            cum_bot = cum_bot + fracs

        # Overlay Full-4ST event acceptance (acceptance_of_events with Wilson CI) per Blueprint §5.2 Fig 3
        if acc_x:
            xa = np.asarray(acc_x, dtype=np.float64)
            ya = np.asarray(acc_y, dtype=np.float64)
            ela = np.asarray(acc_el, dtype=np.float64)
            eha = np.asarray(acc_eh, dtype=np.float64)
            eb_acc = ax.errorbar(
                xa,
                ya * 100.0,
                yerr=[ela * 100.0, eha * 100.0],
                fmt="D-",
                color="#111827",
                mfc="white",
                mew=1.5,
                ms=5.6,
                lw=1.75,
                capsize=2.5,
                zorder=7,
                label="Full-4ST Event Acceptance (N_full / N_evts)",
            )
            tracker.record_line(
                "fig03b_full4st_acceptance", eb_acc, xa, ya, ref_err_lo=ela, ref_err_hi=eha, y_scale=100.0
            )

        ax.set_xticks(x_t)
        ax.set_xticklabels([f"{p:.0f} GeV" for p in topo_es], fontsize=8.3)
        ax.set_ylim(0.0, 134.0)

    ax.set_xlabel(r"Beam Momentum $p_{\mathrm{beam}}$ [GeV] (rot_4st_fwd, Inclusive Good95)")
    ax.set_ylabel("Topology Fraction / Event Acceptance [%]")
    ax.set_title("(b) 4-ST Station-Topology Partition & Full-4ST Event Acceptance (10–60 GeV)")
    ax.grid(axis="y", alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.94, edgecolor="#cbd5e1", loc="upper center", ncol=2, fontsize=6.4)

    # ---- Panel (c): rot_4st_fwd vs rot_4st_bwd Closure (Inclusive & Full-4ST, 10-60 GeV) ----
    ax = axes[1, 0]
    lo_c, hi_c = 0.010, 0.025
    pc_specs = (
        ("fwd_inclusive_iqr68", "4ST Rot Forward (Inclusive Good95)", c_orange, "^", "-", c_orange, 5.1, 1.45),
        ("bwd_inclusive_iqr68", "4ST Rot Backward (Inclusive Good95)", c_purple, "v", ":", "white", 5.1, 1.40),
        ("fwd_full_4st_iqr68", "4ST Rot Forward (Full-4ST Good95)", c_crimson, "s", "-", c_crimson, 5.4, 1.65),
        ("bwd_full_4st_iqr68", "4ST Rot Backward (Full-4ST Good95)", c_blue, "o", "--", "white", 5.2, 1.55),
    )
    for fkey, lbl, col, mk, ls, mfc, ms, lw in pc_specs:
        px, py, el, eh, _ = _extract_energy_series(
            bwd_vs_fwd, lambda r, k=fkey: _ci_triple(r.get(k)), p_min=10.0, p_max=60.0
        )
        if px.size > 0:
            eb = ax.errorbar(
                px, py * 100.0, yerr=[el * 100.0, eh * 100.0], fmt=f"{mk}{ls}",
                color=col, mfc=mfc, mew=1.25, ms=ms, lw=lw, capsize=2.2, label=lbl,
            )
            tracker.record_line(
                f"fig03c_{fkey}", eb, px, py, ref_err_lo=el, ref_err_hi=eh, y_scale=100.0
            )
            lo_c = min(lo_c, float(np.nanmin(py - el)))
            hi_c = max(hi_c, float(np.nanmax(py + eh)))

    # Data-driven paired bwd/fwd Full-4ST closure summary badge
    bf_ratios: list[float] = []
    for ek, row in sorted(bwd_vs_fwd.items(), key=lambda kv: float(kv[0])):
        rv = _safe_float((row.get("paired_bwd_over_fwd_full_4st") or {}).get("iqr68_ratio", {}).get("value"))
        if rv is not None:
            bf_ratios.append(rv)
    if bf_ratios:
        ax.text(
            0.97, 0.96,
            f"Paired Bwd/Fwd (Full-4ST):\n[{min(bf_ratios):.3f}, {max(bf_ratios):.3f}] across 10–60 GeV",
            transform=ax.transAxes, ha="right", va="top", fontsize=6.9, weight="bold",
            bbox={"boxstyle": "round,pad=0.28", "facecolor": "#f0fdf4", "edgecolor": "#86efac"},
        )

    _format_log_p_axis(ax, (8.8, 68.0), ticks=TOPOLOGY_ENERGIES_10_60_GEV)
    ax.set_ylim(max(0.0, lo_c * 100.0 - 0.35), hi_c * 100.0 + 0.75)
    ax.set_xlabel(r"Truth Momentum at IFT Entrance $p_{\mathrm{truth,IFT}}$ [GeV]")
    ax.set_ylabel(r"Relative Resolution $p_{\mathrm{truth}}\,\sigma(q/p)$ ($\mathrm{IQR}_{68}/2$) [%]")
    ax.set_title("(c) Forward vs Backward Tracking Closure (rot_4st_fwd vs rot_4st_bwd, 10–60 GeV)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="lower left", fontsize=6.7)

    # ---- Panel (d): Charge-Split Median Bias b(mu+)/b(mu-) vs +33.5 MeV Bethe & I4 Straggling ----
    ax = axes[1, 1]
    ax.axhline(0.0, color="#1f2937", ls="-", lw=1.0, zorder=2)
    max_abs_d = 0.0045

    # Analytical I4 Pb straggling +/- envelope & Bethe-vs-G4-median +/- 33.5 MeV/p
    px_el, y_strag, _, _, _ = _extract_energy_series(
        eloss_10_60, lambda r: (_safe_float(r.get("i4_rel_straggling")), 0.0, 0.0), p_min=10.0, p_max=60.0
    )
    if px_el.size > 1:
        poly_s = ax.fill_between(
            px_el,
            -y_strag * 100.0,
            +y_strag * 100.0,
            color=c_green,
            alpha=0.13,
            zorder=1,
            label=r"[THEORY] $\pm$I4 Pb Straggling ($\sigma_{\mathrm{strag}}/p$)",
        )
        tracker.record_poly_band(
            "fig03d_i4_straggling_band", poly_s, px_el, -y_strag, +y_strag, y_scale=100.0
        )
        ln_sp = ax.plot(
            px_el, y_strag * 100.0, color=c_green, ls="-.", lw=1.45, zorder=3,
            label=r"[THEORY] I4 Pb Straggling $+\sigma_{\mathrm{strag}}/p$",
        )
        tracker.record_line("fig03d_i4_straggling_pos", ln_sp, px_el, y_strag, y_scale=100.0)
        max_abs_d = max(max_abs_d, float(np.nanmax(y_strag)))

    px_bp, y_bp, _, _, _ = _extract_energy_series(
        eloss_10_60, lambda r: (_safe_float(r.get("expected_bias_mup_qop")), 0.0, 0.0), p_min=10.0, p_max=60.0
    )
    px_bm, y_bm, _, _, _ = _extract_energy_series(
        eloss_10_60, lambda r: (_safe_float(r.get("expected_bias_mum_qop")), 0.0, 0.0), p_min=10.0, p_max=60.0
    )
    if px_bp.size > 1:
        ln_bp = ax.plot(
            px_bp, y_bp * 100.0, color=c_blue, ls="--", lw=1.55, zorder=4,
            label=r"[THEORY] ACTS Bethe$-$G4 Med. ($-33.5\,\mathrm{MeV}/p$, $\mu^+$)",
        )
        tracker.record_line("fig03d_theory_bias_mup", ln_bp, px_bp, y_bp, y_scale=100.0)
        max_abs_d = max(max_abs_d, float(np.nanmax(np.abs(y_bp))))
    if px_bm.size > 1:
        ln_bm = ax.plot(
            px_bm, y_bm * 100.0, color=c_crimson, ls="--", lw=1.55, zorder=4,
            label=r"[THEORY] ACTS Bethe$-$G4 Med. ($+33.5\,\mathrm{MeV}/p$, $\mu^-$)",
        )
        tracker.record_line("fig03d_theory_bias_mum", ln_bm, px_bm, y_bm, y_scale=100.0)
        max_abs_d = max(max_abs_d, float(np.nanmax(np.abs(y_bm))))

    # Empirical charge-split median bias on Full-4ST Good95
    for bkey, lbl, col, mk in (
        ("bias_mup", r"[CALYPSO RECO] Full-4ST Median $b(\mu^+)$", c_blue, "o"),
        ("bias_mum", r"[CALYPSO RECO] Full-4ST Median $b(\mu^-)$", c_crimson, "s"),
    ):
        px, py, el, eh, _ = _extract_energy_series(
            topo_fwd,
            lambda r, k=bkey: _ci_triple((r.get("topologies", {}).get("full_4st", {}).get(k) or {}).get("median")),
            p_min=10.0,
            p_max=60.0,
        )
        if px.size > 0:
            eb = ax.errorbar(
                px, py * 100.0, yerr=[el * 100.0, eh * 100.0], fmt=f"{mk}-",
                color=col, ms=5.3, lw=1.6, capsize=2.2, zorder=6, label=lbl,
            )
            tracker.record_line(
                f"fig03d_emp_full4st_{bkey}", eb, px, py, ref_err_lo=el, ref_err_hi=eh, y_scale=100.0
            )
            max_abs_d = max(max_abs_d, float(np.nanmax(np.abs(py) + np.maximum(el, eh))))

    _format_log_p_axis(ax, (8.8, 68.0), ticks=TOPOLOGY_ENERGIES_10_60_GEV)
    ylim_d = max(0.55, max_abs_d * 100.0 * 1.55)
    ax.set_ylim(-ylim_d, +ylim_d)
    ax.set_xlabel(r"Truth Momentum at IFT Entrance $p_{\mathrm{truth,IFT}}$ [GeV]")
    ax.set_ylabel(r"Relative $q/p$ Bias & Straggling $p_{\mathrm{truth}}\Delta(q/p)$ [%]")
    ax.set_title(r"(d) Charge-Split Bias $b(\mu^\pm)$ vs $+33.5$ MeV Bethe Shift & I4 Pb Straggling")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="upper right", fontsize=6.4)

    fig.suptitle(
        "Stage 15 Low-Energy (10–60 GeV) 4-Station Topology, Direction Closure & Pb Energy-Loss Straggling\n"
        r"Muon Gun $10$–$60$ GeV, FASER Physical Frame F, S15-B2 (rot_4st_fwd/bwd) & S15-B1 (rot_3st_fwd)",
        fontsize=11.4,
        y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig03_low_energy_topology_and_eloss"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig03_low_energy_topology_and_eloss",
        "Low-Energy (10-60 GeV) Anomaly 2 Closure: Full vs Inclusive Good95, Station Topologies, Bwd/Fwd & Pb Straggling",
        "Stage 15 Blueprint §5.2 Fig 3",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 4: 4-Panel Golden Sanity Audit & L0->L3 Bridge Waterfall (3ST + 4ST)
# ---------------------------------------------------------------------------


_WF_SHORT_LABELS: tuple[str, ...] = (
    "L0 Uniform\nGluckstern",
    "L1 Clustered\n(+Pb / S2)",
    "L2a 3D Field\n& 2D G4",
    "L2b Width\n(mixIQR68)",
    "L2b Misspec.\nSandwich",
    "L3 Calypso\nS15 Reco",
)


def _extract_z_crlb_iqr68(rec: Mapping[str, Any]) -> tuple[float | None, float | None, float | None]:
    zc = rec.get("z_crlb") or {}
    if not isinstance(zc, Mapping):
        return None, None, None
    for ck in ("crlb_2b_width_g4_qop", "crlb_2b_width_qop", "crlb_2b_global_qop"):
        sub = zc.get(ck)
        if isinstance(sub, Mapping):
            tr = _ci_triple(sub.get("iqr68_half"))
            if tr[0] is not None:
                return tr
    return None, None, None


def plot_fig04_golden_sanity_and_waterfall(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(15.4, 10.8))

    sc = summary.get("six_curves", {})
    curves = sc.get("curves", {})
    paired = sc.get("paired_ratios_full_station", {})
    arm3_full = (
        summary.get("scan3st_s15_b1", {})
        .get("selections", {})
        .get("full_station_good95", {})
        .get("arms", {})
        .get("rot_3st_fwd__post_refit_ckf1", {})
        .get("by_energy", {})
    )
    arm4_full = (
        summary.get("scan4st_s15_b2", {})
        .get("selections", {})
        .get("full_station_good95", {})
        .get("arms", {})
        .get("rot_4st_fwd__post_refit_ckf1", {})
        .get("by_energy", {})
    )
    waterfalls = summary.get("theory", {}).get("waterfalls", {})

    c_blue = _c("faser:blue", use_fms)
    c_sky = _c("faser:sky", use_fms)
    c_green = _c("faser:green", use_fms)
    c_orange = "#D97706"
    c_crimson = "#C81E1E"
    c_purple = _c("faser:purple", use_fms)

    # ---- Panel (a): kappa_KF (0.97-1.03 target band) across 10-5000 GeV (3ST & 4ST) ----
    ax = axes[0, 0]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    ax.axhspan(0.97, 1.03, color=c_green, alpha=0.14, label=r"Target Band $\kappa_{\mathrm{KF}}\in[0.97, 1.03]$")
    lo_a, hi_a = 0.92, 1.08

    kap_specs = (
        ("3st_rot_kf", r"3ST Rot KF1 Mean $\kappa_{\mathrm{KF}}$", c_blue, "o", "-", c_blue, 5.2, 1.60),
        ("4st_rot_kf", r"4ST Rot KF1 Mean $\kappa_{\mathrm{KF}}$", c_crimson, "s", "-", c_crimson, 5.2, 1.65),
        ("3st_unrot_kf", r"3ST Unrot KF1 Mean $\kappa_{\mathrm{KF}}$", c_sky, "v", ":", "white", 4.8, 1.35),
        ("4st_unrot_kf", r"4ST Unrot KF1 Mean $\kappa_{\mathrm{KF}}$", c_orange, "^", ":", "white", 4.8, 1.35),
    )
    for ckey, lbl, col, mk, ls, mfc, ms, lw in kap_specs:
        by_e = curves.get(ckey, {}).get("by_energy", {})
        px, py, el, eh, n_tot = _extract_energy_series(
            by_e, lambda r: _ci_triple((r.get("kappa_kf") or {}).get("mean"))
        )
        if px.size > 0:
            eb = ax.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}{ls}", color=col, mfc=mfc, mew=1.2,
                ms=ms, lw=lw, capsize=2.1, label=f"{lbl} (N={n_tot:,})",
            )
            tracker.record_line(f"fig04a_kappa_{ckey}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_a = min(lo_a, float(np.nanmin(py - el)))
            hi_a = max(hi_a, float(np.nanmax(py + eh)))

    _format_log_p_axis(ax, (8.5, 6200.0))
    ax.set_ylim(max(0.50, lo_a - 0.05), max(1.10, hi_a + 0.10))
    ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV] (Full-Station Good95)")
    ax.set_ylabel(r"Kalman Honesty $\kappa_{\mathrm{KF}} = \langle \sigma_{\mathrm{KF}} / \sigma_{L_{2a,\mathrm{ACTS}}} \rangle$")
    ax.set_title(r"(a) Covariance Honesty $\kappa_{\mathrm{KF}}$ Across $10$–$5000$ GeV (3ST & 4ST)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="upper left", fontsize=6.6)
    _stamp(
        ax, use_fms, "Simulation Internal", "Stage 15 Full-Station Good95",
        loc="upper right", x=0.97, y=0.60, fontsize=7.2,
    )

    # ---- Panel (b): 1 - lambda Shrinkage Closure [left] & z_CRLB [right] ----
    ax = axes[0, 1]
    ax_r = ax.twinx()
    ax.tick_params(axis="y", right=False, which="both")
    ax_r.tick_params(axis="y", left=False, which="both")

    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2, zorder=2)
    ax.axhspan(0.996, 1.004, color=c_blue, alpha=0.11, zorder=1, label=r"$|\lambda|<0.004$ Band [left]")
    lo_b, hi_b = 0.990, 1.010

    for tag, arm_src, ckey, lbl, col, mk in (
        ("3st", arm3_full, "3st_rot_kf", r"3ST Rot $1-\lambda$ ($3\sigma$-core) [left]", c_blue, "o"),
        ("4st", arm4_full, "4st_rot_kf", r"4ST Rot $1-\lambda$ ($3\sigma$-core) [left]", c_crimson, "s"),
    ):
        src_e = arm_src if arm_src else curves.get(ckey, {}).get("by_energy", {})
        px, py, el, eh, _ = _extract_energy_series(
            src_e,
            lambda r: _ci_triple((r.get("shrinkage") or {}).get("one_minus_lambda_core") or r.get("one_minus_lambda")),
        )
        if px.size > 0:
            eb = ax.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}-", color=col, ms=4.9, lw=1.5, capsize=2.0, label=lbl, zorder=6
            )
            tracker.record_line(f"fig04b_one_minus_lambda_{tag}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_b = min(lo_b, float(np.nanmin(py - el)))
            hi_b = max(hi_b, float(np.nanmax(py + eh)))

    lo_br, hi_br = 0.95, 1.45
    has_zc = False
    for tag, arm_src, lbl, col, mk in (
        ("3st", arm3_full, r"3ST Rot $z_{\mathrm{CRLB}}$ ($\mathrm{IQR}_{68}/2$) [right]", c_sky, "D"),
        ("4st", arm4_full, r"4ST Rot $z_{\mathrm{CRLB}}$ ($\mathrm{IQR}_{68}/2$) [right]", c_green, "^"),
    ):
        px, py, el, eh, _ = _extract_energy_series(arm_src, _extract_z_crlb_iqr68)
        if px.size > 0:
            eb = ax_r.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}--", color=col, mfc="white", mew=1.2,
                ms=4.7, lw=1.35, capsize=1.9, label=lbl, zorder=5,
            )
            tracker.record_line(f"fig04b_z_crlb_{tag}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_br = min(lo_br, float(np.nanmin(py - el)))
            hi_br = max(hi_br, float(np.nanmax(py + eh)))
            has_zc = True

    _format_log_p_axis(ax, (8.5, 6200.0))
    span_b = max(0.012, hi_b - lo_b)
    ax.set_ylim(lo_b - 0.35 * span_b, hi_b + 0.85 * span_b)
    ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV] (Full-Station Good95)")
    ax.set_ylabel(r"Prior-Shrinkage Slope $1 - \lambda(p)$")
    if has_zc:
        ax_r.axhline(1.0, color=c_green, ls=":", lw=1.0, alpha=0.65)
        ax_r.set_ylim(max(0.5, lo_br - 0.14), max(1.62, hi_br + 0.36))
        ax_r.set_ylabel(r"Normalized CRLB Pull $z_{\mathrm{CRLB}}$ ($\mathrm{IQR}_{68}/2$)", color=c_green)
    else:
        ax_r.set_yticks([])

    ax.set_title(r"(b) Unbiasedness Closure ($1-\lambda$) & Per-Track $z_{\mathrm{CRLB}}$ Width")
    ax.grid(True, alpha=0.25)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax_r.get_legend_handles_labels()
    _safe_legend(
        ax, h1 + h2, l1 + l2, frameon=True, facecolor="white", framealpha=0.93,
        edgecolor="#cbd5e1", loc="upper left", ncol=2, fontsize=6.4,
    )

    # ---- Panel (c): Pre-Refit CKF vs Post-Refit KF1 Rot/Unrot Paired Ratio (3ST & 4ST) ----
    ax = axes[1, 0]
    ax.axhline(1.0, color="#1f2937", ls="--", lw=1.2)
    lo_c, hi_c = 0.45, 1.08

    pc_specs = (
        ("rot_over_unrot_3st_ckf", "3ST Rot / Unrot Pre-Refit CKF", c_sky, "o", "--", "white", 5.0, 1.45),
        ("rot_over_unrot_3st_kf", "3ST Rot / Unrot Post-Refit KF1", c_blue, "o", "-", c_blue, 5.2, 1.60),
        ("rot_over_unrot_4st_ckf", "4ST Rot / Unrot Pre-Refit CKF", c_orange, "s", "--", "white", 5.0, 1.45),
        ("rot_over_unrot_4st_kf", "4ST Rot / Unrot Post-Refit KF1", c_crimson, "s", "-", c_crimson, 5.2, 1.65),
    )
    for rkey, lbl, col, mk, ls, mfc, ms, lw in pc_specs:
        by_e = (paired.get(rkey) or {}).get("by_energy", {})
        px, py, el, eh, n_p = _extract_energy_series(by_e, lambda r: _ci_triple(r.get("iqr68_ratio")))
        if px.size > 0:
            eb = ax.errorbar(
                px, py, yerr=[el, eh], fmt=f"{mk}{ls}", color=col, mfc=mfc, mew=1.2,
                ms=ms, lw=lw, capsize=2.0, label=f"{lbl} (N={n_p:,})",
            )
            tracker.record_line(f"fig04c_{rkey}", eb, px, py, ref_err_lo=el, ref_err_hi=eh)
            lo_c = min(lo_c, float(np.nanmin(py - el)))
            hi_c = max(hi_c, float(np.nanmax(py + eh)))

    _format_log_p_axis(ax, (8.5, 6200.0))
    ax.set_ylim(max(0.0, lo_c - 0.12), max(1.12, hi_c + 0.12))
    ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV] (Full-Station Good95)")
    ax.set_ylabel(r"Paired $\mathrm{IQR}_{68}/2$ Ratio (Rotated / Unrotated)")
    ax.set_title("(c) Pre-Refit CKF vs Post-Refit KF1 Rotated/Unrotated Parity (3ST & 4ST)")
    ax.grid(True, alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1", loc="lower left", fontsize=6.7)

    # ---- Panel (d): L0 -> L1 -> L2a_G4 -> L2b_width -> L2b_sandwich -> L3 Bridge Waterfall (15, 60, 2000 GeV) ----
    ax = axes[1, 1]
    reg4 = waterfalls.get("4st", {}).get("regimes", {})
    reg3 = waterfalls.get("3st", {}).get("regimes", {})

    wf4_specs = (
        ("pb_screened_15GeV", "15GeV", "4ST 15 GeV (bars)", c_sky, -0.27),
        ("ms_dominated_60GeV", "60GeV", "4ST 60 GeV (bars)", c_blue, 0.0),
        ("meas_dominated_2000GeV", "2000GeV", "4ST 2000 GeV (bars)", c_crimson, +0.27),
    )
    wf3_specs = (
        ("low_p_15GeV", "15GeV", "3ST 15 GeV (line)", c_green, "o", ":"),
        ("ms_dominated_60GeV", "60GeV", "3ST 60 GeV (line)", c_purple, "D", "--"),
        ("meas_dominated_2000GeV", "2000GeV", "3ST 2000 GeV (line)", c_orange, "^", "-."),
    )

    x_wf = np.arange(len(_WF_SHORT_LABELS), dtype=np.float64)
    w_bar = 0.25
    y_wf_all: list[float] = []
    max_closure_diff: float | None = None

    for rkey, tag, lbl, col, x_off in wf4_specs:
        wf = reg4.get(rkey)
        if not isinstance(wf, Mapping) or not wf.get("anchors"):
            continue
        vals = np.array([float(a["value"]) for a in wf["anchors"]], dtype=np.float64)
        bars = ax.bar(
            x_wf[: vals.size] + x_off,
            vals * 100.0,
            width=w_bar,
            color=col,
            edgecolor="#1f2937",
            lw=0.65,
            alpha=0.86,
            label=lbl,
            zorder=3,
        )
        tracker.record_bars(f"fig04d_wf4_{tag}", bars, vals, y_scale=100.0)
        y_wf_all.extend((vals * 100.0).tolist())
        cd = _safe_float(wf.get("estimators_final", {}).get("iqr68_half", {}).get("closure_abs_diff"))
        if cd is not None:
            max_closure_diff = cd if max_closure_diff is None else max(max_closure_diff, cd)

    for rkey, tag, lbl, col, mk, ls in wf3_specs:
        wf = reg3.get(rkey)
        if not isinstance(wf, Mapping) or not wf.get("anchors"):
            continue
        vals = np.array([float(a["value"]) for a in wf["anchors"]], dtype=np.float64)
        xv = x_wf[: vals.size]
        ln = ax.plot(
            xv, vals * 100.0, color=col, marker=mk, ls=ls, mfc="white", mew=1.35,
            ms=5.2, lw=1.65, label=lbl, zorder=6,
        )
        tracker.record_line(f"fig04d_wf3_{tag}", ln, xv, vals, y_scale=100.0)
        y_wf_all.extend((vals * 100.0).tolist())
        cd = _safe_float(wf.get("estimators_final", {}).get("iqr68_half", {}).get("closure_abs_diff"))
        if cd is not None:
            max_closure_diff = cd if max_closure_diff is None else max(max_closure_diff, cd)

    if y_wf_all:
        ax.set_yscale("log")
        ymin_w = max(0.25, min(y_wf_all) * 0.55)
        ymax_w = max(35.0, max(y_wf_all) * 5.2)
        ax.set_ylim(ymin_w, ymax_w)
        ax.axvline(len(_WF_SHORT_LABELS) - 1.5, color="#334155", ls="--", lw=1.2, alpha=0.8)
        ax.text(3.35, ymax_w * 0.90, "[THEORETICAL BOUND]", ha="center", va="top", fontsize=6.9, color="#334155", weight="bold")
        ax.text(len(_WF_SHORT_LABELS) - 1.0, ymax_w * 0.90, "[CALYPSO\nRECO]", ha="center", va="top", fontsize=6.7, color=c_crimson, weight="bold")
        ax.set_xticks(x_wf)
        ax.set_xticklabels(list(_WF_SHORT_LABELS), fontsize=7.2)
    else:
        ax.text(0.5, 0.5, "Waterfall regimes unavailable", ha="center", va="center", transform=ax.transAxes)

    ax.set_ylabel(r"Relative Resolution $p_{\mathrm{truth}}\,\sigma(q/p)$ [%]")
    wf_title = r"(d) $L_0 \to L_1 \to L_{2a} \to L_{2b}(\mathrm{mixIQR}) \to L_3$ Bridge (15, 60, 2000 GeV)"
    if max_closure_diff is not None:
        wf_title = (
            rf"(d) $L_0 \to L_3$ Bridge (15, 60, 2000 GeV; max $|\Delta_{{\mathrm{{prod}}}}|={max_closure_diff:.1e}$)"
        )
    ax.set_title(wf_title)
    ax.grid(axis="y", which="major", alpha=0.25)
    _safe_legend(
        ax, frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cbd5e1",
        loc="upper left", ncol=2, fontsize=6.1,
    )

    fig.suptitle(
        "Stage 15 Golden Sanity & CRLB Closure Audit (Full-Station Good95, FASER Physical Frame F)\n"
        r"S15-B1 (3ST) & S15-B2 (4ST), $10$–$5000$ GeV, Complete 24-Surface FASERNU-04 Material Map",
        fontsize=11.4,
        y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig04_golden_sanity_and_waterfall"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig04_golden_sanity_and_waterfall",
        "Stage 15 Golden Sanity Audit (kappa_KF, 1-lambda, z_CRLB, CKF/KF1 Parity & 15/60/2000 GeV Waterfalls)",
        "Stage 15 Blueprint §5.2 Fig 4",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 5: 4-Panel MC24 100k Validation (100116 & 100117, 17d5d485 vs S14 vs S15)
# ---------------------------------------------------------------------------


def plot_fig05_mc24_100k_validation(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(15.4, 10.8))

    mc24 = summary.get("mc24_s15_b3", {})
    comp3 = mc24.get("comparison_3way", {})
    datasets = mc24.get("datasets", {})
    comb_extrap = mc24.get("combined_4st_merge_extrapolation", {})
    tot_mc_ev = int(mc24.get("total_events", 0) or 0)

    c_blue = _c("faser:blue", use_fms)
    c_sky = _c("faser:sky", use_fms)
    c_green = _c("faser:green", use_fms)
    c_orange = "#D97706"
    c_crimson = "#C81E1E"
    c_purple = _c("faser:purple", use_fms)
    c_gray = "#94A3B8"

    # ---- Panel (a): 17d5d485 vs Stage 14 vs Stage 15 Tracking Efficiency (3ST & 4ST) ----
    ax = axes[0, 0]
    eff_cats: list[str] = []
    e12_list: list[float] = []
    e14_list: list[float] = []
    e15_list: list[float] = []

    for dsid, chg in (("100116", r"$\mu^+$"), ("100117", r"$\mu^-$")):
        c_ds = comp3.get(dsid, {})
        for sec, mkey, short_lbl in (
            ("modes", "3station_forward", "3ST Fwd"),
            ("modes", "4station_ift_forward", "4ST Fwd"),
            ("phys", "4station_ift_merge", "4ST Merge"),
        ):
            rec = c_ds.get(sec, {}).get(mkey, {})
            v12 = _safe_float(rec.get("eff_s12"))
            v14 = _safe_float(rec.get("eff_s14"))
            v15 = _safe_float(rec.get("eff_s15"))
            if v15 is not None:
                eff_cats.append(f"{dsid} ({chg})\n{short_lbl}")
                e12_list.append(v12 if v12 is not None else math.nan)
                e14_list.append(v14 if v14 is not None else math.nan)
                e15_list.append(v15)

    if eff_cats:
        x = np.arange(len(eff_cats), dtype=np.float64)
        w = 0.26
        a12 = np.asarray(e12_list, dtype=np.float64)
        a14 = np.asarray(e14_list, dtype=np.float64)
        a15 = np.asarray(e15_list, dtype=np.float64)
        all_eff_v: list[float] = []
        for tag, arr, off, col, lbl in (
            ("s12", a12, -w, c_gray, "Stage 12 (17d5d485)"),
            ("s14", a14, 0.0, c_sky, "Stage 14 (4ST Fix)"),
            ("s15", a15, +w, c_blue, "Stage 15 (Complete Map)"),
        ):
            m = np.isfinite(arr)
            if np.any(m):
                bars = ax.bar(
                    x[m] + off, arr[m] * 100.0, width=w, color=col, edgecolor="#1f2937",
                    lw=0.65, alpha=0.90, label=lbl,
                )
                tracker.record_bars(f"fig05a_eff_{tag}", bars, arr[m], y_scale=100.0)
                all_eff_v.extend((arr[m] * 100.0).tolist())
        for i in range(len(eff_cats)):
            if math.isfinite(a15[i]):
                ax.text(x[i] + w, a15[i] * 100.0 + 0.7, f"{a15[i] * 100.0:.1f}%", ha="center", va="bottom", fontsize=6.3, color=c_blue, weight="bold")
        ax.set_xticks(x)
        ax.set_xticklabels(eff_cats, fontsize=7.3)
        ax.set_ylim(0.0, max(114.0, max(all_eff_v) + 18.0))

    ax.set_ylabel("Single-Track / Merge Efficiency [%]")
    ax.set_title(f"(a) MC24 Tracking Efficiency: 17d5d485 vs Stage 14 vs Stage 15 (N={tot_mc_ev:,})")
    ax.grid(axis="y", alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.94, edgecolor="#cbd5e1", loc="upper left", ncol=3, fontsize=6.7)

    # ---- Panel (b): Fake Track Rate (17d5d485 vs Stage 14 vs Stage 15, 3ST & 4ST) ----
    ax = axes[0, 1]
    fk_cats: list[str] = []
    f12_list: list[float] = []
    f14_list: list[float] = []
    f15_list: list[float] = []

    for dsid, chg in (("100116", r"$\mu^+$"), ("100117", r"$\mu^-$")):
        c_m = comp3.get(dsid, {}).get("modes", {})
        for mkey, short_lbl in (
            ("3station_forward", "3ST Fwd"),
            ("4station_ift_forward", "4ST Fwd"),
            ("4station_ift_backward", "4ST Bwd"),
        ):
            rec = c_m.get(mkey, {})
            v12 = _safe_float(rec.get("fake_rate_s12"))
            v14 = _safe_float(rec.get("fake_rate_s14"))
            v15 = _safe_float(rec.get("fake_rate_s15"))
            if v15 is not None:
                fk_cats.append(f"{dsid} ({chg})\n{short_lbl}")
                f12_list.append(v12 if v12 is not None else math.nan)
                f14_list.append(v14 if v14 is not None else math.nan)
                f15_list.append(v15)

    if fk_cats:
        x = np.arange(len(fk_cats), dtype=np.float64)
        w = 0.26
        a12 = np.asarray(f12_list, dtype=np.float64)
        a14 = np.asarray(f14_list, dtype=np.float64)
        a15 = np.asarray(f15_list, dtype=np.float64)
        all_fk_v: list[float] = []
        for tag, arr, off, col, lbl in (
            ("s12", a12, -w, c_orange, "Stage 12 (17d5d485)"),
            ("s14", a14, 0.0, c_purple, "Stage 14 (4ST Fix)"),
            ("s15", a15, +w, c_crimson, "Stage 15 (Complete Map)"),
        ):
            m = np.isfinite(arr)
            if np.any(m):
                bars = ax.bar(
                    x[m] + off, arr[m] * 100.0, width=w, color=col, edgecolor="#1f2937",
                    lw=0.65, alpha=0.90, label=lbl,
                )
                tracker.record_bars(f"fig05b_fake_{tag}", bars, arr[m], y_scale=100.0)
                all_fk_v.extend((arr[m] * 100.0).tolist())
        for i in range(len(fk_cats)):
            if math.isfinite(a15[i]):
                if math.isfinite(a14[i]) and a14[i] > a15[i]:
                    lbl_x, lbl_ha = x[i] + 0.65 * w, "left"
                else:
                    lbl_x, lbl_ha = x[i] + w, "center"
                ax.text(
                    lbl_x,
                    a15[i] * 100.0 + 0.35,
                    f"{a15[i] * 100.0:.2f}%",
                    ha=lbl_ha,
                    va="bottom",
                    fontsize=6.0,
                    color=c_crimson,
                    weight="bold",
                )
        ax.set_xticks(x)
        ax.set_xticklabels(fk_cats, fontsize=7.3)
        ax.set_ylim(0.0, max(18.0, max(all_fk_v) + 4.5, max(all_fk_v) * 1.42))

    ax.set_ylabel("Fake Track Rate [%]")
    ax.set_title("(b) MC24 Fake Track Rate: 17d5d485 vs Stage 14 vs Stage 15")
    ax.grid(axis="y", alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.94, edgecolor="#cbd5e1", loc="upper right", fontsize=6.8)
    _stamp(ax, use_fms, "Simulation Internal", f"MC24 100116/100117 (N={tot_mc_ev:,})", loc="upper left", fontsize=7.2)

    # ---- Panel (c): q/p Pull Width [bars, left] & q/p IQR68/2 [markers, right] ----
    ax = axes[1, 0]
    ax_r = ax.twinx()
    ax.tick_params(axis="y", right=False, which="both")
    ax_r.tick_params(axis="y", left=False, which="both")

    pq_cats: list[str] = []
    p12_l, p14_l, p15_l = [], [], []
    r12_l, r14_l, r15_l = [], [], []
    for dsid, chg in (("100116", r"$\mu^+$"), ("100117", r"$\mu^-$")):
        c_m = comp3.get(dsid, {}).get("modes", {})
        for mkey, short_lbl in (("3station_forward", "3ST Fwd"), ("4station_ift_forward", "4ST Fwd")):
            rec = c_m.get(mkey, {})
            pq12 = _safe_float(rec.get("pull_qop_iqr68_s12"))
            pq14 = _safe_float(rec.get("pull_qop_iqr68_s14"))
            pq15 = _safe_float(rec.get("pull_qop_iqr68_s15"))
            iq12 = _safe_float(rec.get("qop_res_iqr68_s12"))
            iq14 = _safe_float(rec.get("qop_res_iqr68_s14"))
            iq15 = _safe_float(rec.get("qop_res_iqr68_s15"))
            if pq15 is not None or iq15 is not None:
                pq_cats.append(f"{dsid} ({chg})\n{short_lbl}")
                p12_l.append(pq12 if pq12 is not None else math.nan)
                p14_l.append(pq14 if pq14 is not None else math.nan)
                p15_l.append(pq15 if pq15 is not None else math.nan)
                r12_l.append(iq12 if iq12 is not None else math.nan)
                r14_l.append(iq14 if iq14 is not None else math.nan)
                r15_l.append(iq15 if iq15 is not None else math.nan)

    if pq_cats:
        x = np.arange(len(pq_cats), dtype=np.float64)
        w = 0.25
        ax.axhline(1.0, color="#1f2937", ls="--", lw=1.3, zorder=3, label=r"Ideal $\mathrm{pull}_{q/p}=1.00$ [left]")
        all_pq: list[float] = [1.0]
        for tag, raw_l, off, col, lbl in (
            ("s12", p12_l, -w, c_gray, r"S12 $\mathrm{pull}_{q/p}$ [bars, left]"),
            ("s14", p14_l, 0.0, c_orange, r"S14 $\mathrm{pull}_{q/p}$ [bars, left]"),
            ("s15", p15_l, +w, c_green, r"S15 $\mathrm{pull}_{q/p}$ [bars, left]"),
        ):
            arr = np.asarray(raw_l, dtype=np.float64)
            m = np.isfinite(arr)
            if np.any(m):
                bars = ax.bar(
                    x[m] + off, arr[m], width=w, color=col, edgecolor="#1f2937",
                    lw=0.65, alpha=0.84, label=lbl, zorder=2,
                )
                tracker.record_bars(f"fig05c_pull_{tag}", bars, arr[m])
                all_pq.extend(arr[m].tolist())
                if tag == "s15":
                    for xi, vi in zip(x[m] + off, arr[m]):
                        ax.text(xi, vi + 0.03, f"{vi:.2f}", ha="center", va="bottom", fontsize=6.6, color="#065f46", weight="bold")

        all_iqr_r: list[float] = []
        for tag, raw_l, off, col, mk, ls, mfc, lbl in (
            ("s12", r12_l, -w, "#475569", "^", ":", "white", r"S12 $q/p$ $\mathrm{IQR}_{68}$ [right]"),
            ("s14", r14_l, 0.0, c_blue, "o", "--", "white", r"S14 $q/p$ $\mathrm{IQR}_{68}$ [right]"),
            ("s15", r15_l, +w, c_crimson, "D", "-", c_crimson, r"S15 $q/p$ $\mathrm{IQR}_{68}$ [right]"),
        ):
            arr = np.asarray(raw_l, dtype=np.float64)
            m = np.isfinite(arr)
            if np.any(m):
                xv = x[m] + off
                ln = ax_r.plot(
                    xv, arr[m] * 100.0, color=col, marker=mk, ls=ls, mfc=mfc, mew=1.25,
                    ms=5.2, lw=1.45, label=lbl, zorder=6,
                )
                tracker.record_line(f"fig05c_iqr68_{tag}", ln, xv, arr[m], y_scale=100.0)
                all_iqr_r.extend((arr[m] * 100.0).tolist())

        ax.set_xticks(x)
        ax.set_xticklabels(pq_cats, fontsize=7.9)
        ax.set_ylim(0.0, max(2.15, max(all_pq) * 1.58))
        if all_iqr_r:
            ax_r.set_ylim(0.0, max(12.0, max(all_iqr_r) * 1.80))
            ax_r.set_ylabel(r"Curvature Resolution $q/p$ $\mathrm{IQR}_{68}/2$ [%]", color=c_crimson)
        else:
            ax_r.set_yticks([])

    ax.set_ylabel(r"Curvature Pull Width $\mathrm{pull}_{q/p}$ ($\mathrm{IQR}_{68}/2$)")
    ax.set_title(r"(c) MC24 $\mathrm{pull}_{q/p} \to 1.00$ Recovery & $q/p$ $\mathrm{IQR}_{68}/2$ (Good95)")
    ax.grid(axis="y", alpha=0.25)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax_r.get_legend_handles_labels()
    _safe_legend(
        ax, h1 + h2, l1 + l2, frameon=True, facecolor="white", framealpha=0.93,
        edgecolor="#cbd5e1", loc="upper center", ncol=2, fontsize=6.0,
    )

    # ---- Panel (d): NtupleDumper VetoNu / VetoStation1 / VetoStation2 / Trig Extrapolation (> 95%) ----
    ax = axes[1, 1]
    st_x = np.arange(len(EXTRAPOLATION_STATIONS), dtype=np.float64)
    w = 0.25
    series_ext: list[tuple[str, str, str, float, list[int], list[float], list[float], list[float]]] = []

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
            lambda st: _pick_wilson_triple(comb_extrap.get(st), ("good95_valid_rate", "valid_rate")),
        ),
    ):
        idxs, vals, elos, ehis = [], [], [], []
        for st_i, st in enumerate(EXTRAPOLATION_STATIONS):
            rv, rel, reh = src_fn(st)
            if rv is not None:
                idxs.append(st_i)
                vals.append(rv)
                elos.append(rel or 0.0)
                ehis.append(reh or 0.0)
        if idxs:
            series_ext.append((tag, lbl, col, x_off, idxs, vals, elos, ehis))

    max_ext_top_pct = 100.0
    for tag, lbl, col, x_off, idxs, vals, elos, ehis in series_ext:
        xi = st_x[idxs]
        va = np.asarray(vals, dtype=np.float64)
        el_a = np.asarray(elos, dtype=np.float64)
        eh_a = np.asarray(ehis, dtype=np.float64)
        bars = ax.bar(
            xi + x_off,
            va * 100.0,
            width=w,
            yerr=[el_a * 100.0, eh_a * 100.0],
            capsize=2.2,
            color=col,
            edgecolor="#1f2937",
            lw=0.65,
            alpha=0.90,
            label=lbl,
        )
        tracker.record_bars(
            f"fig05d_extrap_{tag}", bars, va, y_scale=100.0, ref_err_lo=el_a, ref_err_hi=eh_a
        )
        max_ext_top_pct = max(max_ext_top_pct, float(np.nanmax((va + eh_a) * 100.0)))
        if tag == "combined_good95":
            for x_pos, v in zip(xi, va):
                ax.text(x_pos + x_off, v * 100.0 + 1.4, f"{v * 100.0:.1f}%", ha="center", va="bottom", fontsize=6.9, color="#065f46", weight="bold")

    v12t_rates: list[float] = []
    for st in ("VetoStation1", "VetoStation2", "Trig"):
        rv, _, _ = _pick_wilson_triple(comb_extrap.get(st), ("valid_rate", "good95_valid_rate"))
        if rv is not None:
            v12t_rates.append(rv * 100.0)
    if v12t_rates:
        min_v = min(v12t_rates)
        max_v = max(v12t_rates)
        ok_ext = min_v > 95.0
        ext_txt = (
            f"Stage 15 Veto1/Veto2/Trig (All 4ST Merge): {min_v:.3f}%–{max_v:.3f}% "
            f"(Gate > 95%: {'PASS' if ok_ext else 'CHECK'})"
        )
        box_fc = "#ecfdf5" if ok_ext else "#fef2f2"
        box_ec = "#6ee7b7" if ok_ext else "#fca5a5"
    else:
        ext_txt = "Stage 15 Veto1/Veto2/Trig (All 4ST Merge): unavailable (Gate > 95%)"
        box_fc = "#f8fafc"
        box_ec = "#cbd5e1"

    ax.axhline(95.0, color=c_crimson, ls="--", lw=1.35, label="G-B3-MC24 Gate (> 95%)")
    ax.text(
        0.50, 0.04, ext_txt, transform=ax.transAxes, ha="center", va="bottom", fontsize=7.0, weight="bold",
        bbox={"boxstyle": "round,pad=0.30", "facecolor": box_fc, "alpha": 0.96, "edgecolor": box_ec},
    )
    ax.set_xticks(st_x)
    ax.set_xticklabels(list(EXTRAPOLATION_STATIONS), fontsize=8.3)
    ax.set_ylim(0.0, max(126.0, max_ext_top_pct + 23.0))
    ax.set_ylabel("NtupleDumper Valid Extrapolation Rate [%]")
    ax.set_title("(d) NtupleDumper Veto/Trigger Extrapolation Telemetry (Gate > 95%)")
    ax.grid(axis="y", alpha=0.25)
    _safe_legend(ax, frameon=True, facecolor="white", framealpha=0.94, edgecolor="#cbd5e1", loc="upper left", ncol=2, fontsize=6.8)

    fig.suptitle(
        f"Stage 15 MC24 Validation (DSID 100116 & 100117, N={tot_mc_ev:,} Events): 17d5d485 vs Stage 14 vs Stage 15\n"
        r"FASER Physical Frame F, Truth Ref: Production $p_{\mathrm{prod}}$, 3ST & 4ST Efficiency, Fake, Pull & Extrapolation",
        fontsize=11.4,
        y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig05_mc24_100k_validation"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig05_mc24_100k_validation",
        "MC24 100k 3-Way Validation (17d5d485 vs Stage 14 vs Stage 15): Eff, Fake, pull_qop, IQR68 & Extrapolation",
        "Stage 15 Blueprint §5.2 Fig 5",
        idx_rows,
        tracker,
    )


# ---------------------------------------------------------------------------
# Figure 6: 2-Panel Theory Estimator Reconciliation (Anomaly 1 Closure, 10-100 GeV)
# ---------------------------------------------------------------------------


def plot_fig06_theory_estimator_reconciliation(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_report: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=(15.2, 6.7))

    recon = summary.get("theory", {}).get("stage14_vs_stage15_reconciliation", {})
    by_topo = recon.get("by_topology", {})
    r3 = by_topo.get("3st", {})
    r4 = by_topo.get("4st_pb", {})

    e3 = r3.get("by_energy_10_100") or r3.get("by_energy") or {}
    e4 = r4.get("by_energy_10_100") or r4.get("by_energy") or {}

    c_blue = _c("faser:blue", use_fms)
    c_sky = _c("faser:sky", use_fms)
    c_green = _c("faser:green", use_fms)
    c_orange = "#D97706"
    c_crimson = "#C81E1E"
    c_purple = _c("faser:purple", use_fms)
    c_gray = "#64748B"

    # ---- Panel (a): 3ST 10-100 GeV Theory Decomposition & Empirical Reco ----
    lo_a, hi_a = 0.010, 0.028
    px_s14, y_s14, _, _, _ = _extract_energy_series(
        e3, lambda r: (_safe_float(r.get("s14_rms_voronoi_L2b_width")), 0.0, 0.0), p_min=10.0, p_max=100.0
    )
    px_mid, y_mid, _, _, _ = _extract_energy_series(
        e3, lambda r: (_safe_float(r.get("s15_rms_2d_L2b_width")), 0.0, 0.0), p_min=10.0, p_max=100.0
    )
    px_mix, y_mix, _, _, _ = _extract_energy_series(
        e3, lambda r: (_safe_float(r.get("s15_mix_iqr68_2d_L2b_width")), 0.0, 0.0), p_min=10.0, p_max=100.0
    )

    if px_s14.size > 1:
        ln1 = ax_a.plot(
            px_s14, y_s14 * 100.0, color=c_gray, ls="--", marker="^", mfc="white", mew=1.2,
            ms=4.8, lw=1.9, zorder=4, label="[THEORY S14] 3ST RMS + 25-ray Voronoi",
        )
        tracker.record_line("fig06a_3st_s14_rms_voronoi", ln1, px_s14, y_s14, y_scale=100.0)
        lo_a = min(lo_a, float(np.nanmin(y_s14)))
        hi_a = max(hi_a, float(np.nanmax(y_s14)))
    if px_mid.size > 1:
        ln2 = ax_a.plot(
            px_mid, y_mid * 100.0, color=c_orange, ls="-.", marker="D", mfc="white", mew=1.2,
            ms=4.6, lw=1.9, zorder=4, label=r"[THEORY MID] 3ST RMS + $121\times 121$ 2D G4",
        )
        tracker.record_line("fig06a_3st_s15_rms_2d", ln2, px_mid, y_mid, y_scale=100.0)
        lo_a = min(lo_a, float(np.nanmin(y_mid)))
        hi_a = max(hi_a, float(np.nanmax(y_mid)))
    if px_mix.size > 1:
        ln3 = ax_a.plot(
            px_mix, y_mix * 100.0, color=c_green, ls="-", marker="s", mfc=c_green,
            ms=4.8, lw=2.25, zorder=5, label=r"[THEORY S15] 3ST mixIQR68 + $121\times 121$ 2D G4",
        )
        tracker.record_line("fig06a_3st_s15_mix_2d", ln3, px_mix, y_mix, y_scale=100.0)
        lo_a = min(lo_a, float(np.nanmin(y_mix)))
        hi_a = max(hi_a, float(np.nanmax(y_mix)))

    # Shaded decomposition bands (only on matching x arrays)
    if px_s14.size > 1 and np.array_equal(px_s14, px_mid):
        poly_v = ax_a.fill_between(
            px_s14, y_mid * 100.0, y_s14 * 100.0, color=c_orange, alpha=0.14, zorder=1,
            label="Step 1: Voronoi x=0 Aliasing Fix",
        )
        tracker.record_poly_band("fig06a_band_voronoi_fix", poly_v, px_s14, y_mid, y_s14, y_scale=100.0)
    if px_mid.size > 1 and np.array_equal(px_mid, px_mix):
        poly_m = ax_a.fill_between(
            px_mid, y_mix * 100.0, y_mid * 100.0, color=c_green, alpha=0.14, zorder=1,
            label="Step 2: RMS → mixIQR68 Estimator Fix",
        )
        tracker.record_poly_band("fig06a_band_mix_iqr_fix", poly_m, px_mid, y_mix, y_mid, y_scale=100.0)

    # Empirical 3ST Rotated (Full-Station Good95 & Inclusive Good95)
    for fkey, cid, lbl, col, mk, ls, mfc in (
        ("emp_rot_iqr68_full_station", "fig06a_3st_emp_full", "[CALYPSO RECO] 3ST Rot (Full-3ST Good95)", c_blue, "o", "-", c_blue),
        ("emp_rot_iqr68_inclusive", "fig06a_3st_emp_incl", "[CALYPSO RECO] 3ST Rot (Inclusive Good95)", c_sky, "v", ":", "white"),
    ):
        px, py, _, _, _ = _extract_energy_series(
            e3, lambda r, k=fkey: (_safe_float(r.get(k)), 0.0, 0.0), p_min=10.0, p_max=100.0
        )
        if px.size > 0:
            ln = ax_a.plot(
                px, py * 100.0, color=col, marker=mk, ls=ls, mfc=mfc, mew=1.25, ms=5.5, lw=1.7, zorder=7, label=lbl
            )
            tracker.record_line(cid, ln, px, py, y_scale=100.0)
            lo_a = min(lo_a, float(np.nanmin(py)))
            hi_a = max(hi_a, float(np.nanmax(py)))

    # Data-driven shift decomposition callout (evaluated at 25 GeV, or median across 10-100 GeV)
    ref_row = e3.get("25") or (next(iter(e3.values())) if e3 else {})
    sv_pct = _safe_float(ref_row.get("voronoi_to_2d_rms_pct_shift"))
    sm_pct = _safe_float(ref_row.get("rms_to_mix_iqr68_pct_shift"))
    st_pct = _safe_float(ref_row.get("total_pct_shift"))
    if sv_pct is not None and sm_pct is not None and st_pct is not None:
        p_tag = _safe_float(ref_row.get("beam_p_GeV")) or 25.0
        ax_a.text(
            0.98, 0.04,
            f"3ST Bound Shift @ {p_tag:.0f} GeV:\n"
            f"Voronoi → 2D G4: {sv_pct:+.1f}%\n"
            f"RMS → mixIQR68: {sm_pct:+.1f}%\n"
            f"Total Bound Shift: {st_pct:+.1f}%",
            transform=ax_a.transAxes, ha="right", va="bottom", fontsize=7.0, weight="bold",
            bbox={"boxstyle": "round,pad=0.30", "facecolor": "#f8fafc", "edgecolor": "#94a3b8"},
        )

    _format_log_p_axis(ax_a, (8.8, 115.0), ticks=LOG_P_TICKS_LOW)
    ax_a.set_ylim(max(0.0, lo_a * 100.0 - 0.55), hi_a * 100.0 + 0.95)
    ax_a.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV] (FASER Physical Frame F)")
    ax_a.set_ylabel(r"Relative Resolution $p_{\mathrm{truth}}\,\sigma(q/p)$ [%]")
    ax_a.set_title(r"(a) 3-Station Theory Shift Decomposition ($10$–$100$ GeV): Voronoi + mixIQR68")
    ax_a.grid(True, alpha=0.25)
    _safe_legend(ax_a, frameon=True, facecolor="white", framealpha=0.94, edgecolor="#cbd5e1", loc="upper left", ncol=2, fontsize=6.1)

    # ---- Panel (b): Resulting eta = obs / bound Closure (3ST & 4ST, 10-100 GeV) ----
    ax_b.axhline(1.0, color="#1f2937", ls="--", lw=1.35, zorder=3)
    lo_b, hi_b = 0.88, 1.38

    pb_specs = (
        (e3, "eta_old_s14_rms", "fig06b_3st_eta_old", "3ST Old: obs / (S14 RMS + Voronoi)", c_gray, "o", "--", "white", 5.2, 1.50),
        (e3, "eta_mid_s15_rms_2d", "fig06b_3st_eta_mid", "3ST Mid: obs / (S15 RMS + 2D G4)", c_orange, "^", "-.", "white", 5.0, 1.45),
        (e3, "eta_new_s15_mix_2d", "fig06b_3st_eta_new", "3ST New: obs / (S15 mixIQR68 + 2D G4)", c_blue, "o", "-", c_blue, 5.5, 1.75),
        (e4, "eta_old_s14_rms", "fig06b_4st_eta_old", "4ST Old: obs / (S14 RMS + Voronoi)", c_purple, "s", ":", "white", 5.0, 1.45),
        (e4, "eta_new_s15_mix_2d", "fig06b_4st_eta_new", "4ST New: obs / (S15 mixIQR68 + 2D G4)", c_crimson, "s", "-", c_crimson, 5.5, 1.75),
    )
    eta_new_vals: list[float] = []
    for src_e, fkey, cid, lbl, col, mk, ls, mfc, ms, lw in pb_specs:
        px, py, _, _, _ = _extract_energy_series(
            src_e, lambda r, k=fkey: (_safe_float(r.get(k)), 0.0, 0.0), p_min=10.0, p_max=100.0
        )
        if px.size > 0:
            ln = ax_b.plot(
                px, py, color=col, marker=mk, ls=ls, mfc=mfc, mew=1.25, ms=ms, lw=lw, zorder=6, label=lbl
            )
            tracker.record_line(cid, ln, px, py)
            lo_b = min(lo_b, float(np.nanmin(py)))
            hi_b = max(hi_b, float(np.nanmax(py)))
            if fkey == "eta_new_s15_mix_2d":
                eta_new_vals.extend(py.tolist())

    y_bot_b = min(0.84, lo_b - 0.07)
    y_top_b = max(1.48, hi_b + 0.16)
    ax_b.axhspan(y_bot_b, 1.0, color="#D55E00", alpha=0.10, zorder=1, label="Artifactual CRLB Dip Zone (< 1.00)")
    ax_b.axhspan(1.05, 1.28, color=c_green, alpha=0.09, zorder=1, label="Physical Rotated Band (1.05–1.28)")
    _format_log_p_axis(ax_b, (8.8, 115.0), ticks=LOG_P_TICKS_LOW)
    ax_b.set_ylim(y_bot_b, y_top_b)
    ax_b.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV] (Full-Station Good95)")
    ax_b.set_ylabel(r"CRLB Ratio $\eta = \mathrm{obs\_IQR}_{68} / \mathrm{Theory\ Bound}$")
    if eta_new_vals:
        b_title = (
            rf"(b) Anomaly 1 Closure: $\eta < 1.00$ Artifact Restored to "
            rf"${min(eta_new_vals):.2f}$–${max(eta_new_vals):.2f} > 1.00$"
        )
    else:
        b_title = r"(b) Anomaly 1 Closure: $\eta < 1.00$ Artifact Restored to $> 1.05$"
    ax_b.set_title(b_title)
    ax_b.grid(True, alpha=0.25)
    _safe_legend(ax_b, frameon=True, facecolor="white", framealpha=0.94, edgecolor="#cbd5e1", loc="upper right", fontsize=6.6)
    _stamp(ax_b, use_fms, "Simulation Internal", "10–100 GeV Anomaly 1 Proof", loc="lower right", fontsize=7.2)

    fig.suptitle(
        "Stage 15 Anomaly 1 Closure: Resolving 25-Ray Voronoi Aliasing & RMS-vs-IQR68 Statistic Mismatch (10–100 GeV)\n"
        r"FASER Physical Frame F, Observable $p_{\mathrm{truth}}\,\sigma(q/p)$ ($\mathrm{IQR}_{68}/2$), Full-Station Good95",
        fontsize=11.4,
        y=1.02,
    )
    fig.tight_layout()
    plotted_tables["fig06_theory_estimator_reconciliation"] = tracker.curves
    _save_fig(
        fig,
        out_dir,
        pdf_report,
        "fig06_theory_estimator_reconciliation",
        "Anomaly 1 Closure (10-100 GeV): Stage 14 RMS+Voronoi vs Stage 15 mixIQR68+2D G4 Reconciliation",
        "Stage 15 Blueprint §5.2 Fig 6",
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
    """Render all 6 Stage 15 figures, 6-page report PDF, `figures_index.json`, and `bin_counts.json`."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    use_fms = _apply_style(allow_fallback=allow_style_fallback)

    report_pdf = out_dir / REPORT_PDF_NAME
    idx_rows: list[dict[str, Any]] = []
    plotted_tables: dict[str, Any] = {}

    with PdfPages(report_pdf) as pdf_report:
        plot_fig01_6curve_gluckstern_hero(summary, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)
        plot_fig02_material_completion_closure(summary, bin_counts, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)
        plot_fig03_low_energy_topology_and_eloss(summary, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)
        plot_fig04_golden_sanity_and_waterfall(summary, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)
        plot_fig05_mc24_100k_validation(summary, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)
        plot_fig06_theory_estimator_reconciliation(summary, out_dir, pdf_report, idx_rows, plotted_tables, use_fms)

    zero_figs = [r["fig_id"] for r in idx_rows if int(r["reconciliation_points_checked"]) <= 0]
    if zero_figs:
        raise AssertionError(
            f"Figure reconciliation failed: 0 data points checked for figures {zero_figs} "
            "(missing or empty stage15_summary.json sections)"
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
    _atomic_write_json(out_dir / "figures_index.json", index_payload)

    merged_bc = dict(bin_counts) if isinstance(bin_counts, Mapping) else {}
    merged_bc["plotted_curve_tables"] = plotted_tables
    _atomic_write_json(out_dir / "bin_counts.json", merged_bc)

    return index_payload


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Stage 15 Module M5 (RU-07): Complete FASERNU-04 Material Closure & "
            "6-Figure Publication Suite under faser-mpl-style."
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
        "--bin-counts-json",
        "--bin-counts",
        dest="bin_counts_json",
        type=Path,
        default=None,
        help="Optional input bin_counts.json to merge with plotted_curve_tables (self-copy safe).",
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
        raise FileNotFoundError(f"Required Stage 15 summary JSON not found: {args.summary_json}")

    summary = json.loads(args.summary_json.read_text(encoding="utf-8"))
    bc_path = args.bin_counts_json
    if bc_path is not None:
        if not bc_path.is_file():
            raise FileNotFoundError(f"Explicit --bin-counts-json not found: {bc_path}")
    else:
        sibling_bc = args.summary_json.parent / "bin_counts.json"
        if sibling_bc.is_file():
            bc_path = sibling_bc

    # Read bin_counts into memory before atomic write to out_dir/bin_counts.json (self-copy safe!)
    bin_counts = (
        json.loads(bc_path.read_text(encoding="utf-8"))
        if bc_path is not None
        else None
    )

    res = generate_all_figures(
        summary,
        args.output_dir,
        bin_counts=bin_counts,
        allow_style_fallback=bool(args.allow_style_fallback),
    )
    print(f"[INFO] Generated {res['n_figures']} Stage 15 figures in {args.output_dir}")
    print(f"[INFO] Report PDF: {res['report_pdf']}")
    print(f"[INFO] faser_mpl_style_active = {res['faser_mpl_style_active']}")
    print(
        f"[INFO] Reconciliation: {res['total_reconciliation_points_checked']} points checked, "
        f"max_rel_diff = {res['reconciliation_max_rel_diff']:.2e}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
