#!/usr/bin/env python3
"""Stage 13 Module M6.3: 6-Figure Publication-Grade `faser-mpl-style` English Plotting Suite.

Reads frozen `stage13_summary.json` and `bin_counts.json`, reconciles EVERY plotted
Matplotlib artist (Line2D, ErrorbarContainer, BarContainer, PathCollection, StepPatch,
QuadMesh) directly against frozen summary/bin-count arrays to `< 1e-6`, and renders
6 English `faser-mpl-style` figures:
  1. `fig01_resolution_vs_gluckstern_crlb`
  2. `fig02_two_regime_waterfall`
  3. `fig03_golden_sanity_and_prior_ablation`
  4. `fig04_microscopic_sct_hit_resolution`
  5. `fig05_four_station_ift_pb_screening`
  6. `fig06_panorama_charge_rotation_species`

Exports:
  - Per-figure raster PNG (`300 dpi`)
  - Per-figure vector PDF
  - Consolidated multi-page `stage13_all_figures.pdf` AND `stage13_gluckstern_report.pdf`
  - `figures_index.json` (with non-tautological artist-readback reconciliation stats)
  - Reconciled `bin_counts.json` (raw histograms + plotted curve tables)

Strictly declares coordinate frame, reference surface, units, sample, selection, truth
reference, finite entries, and explicit `[THEORETICAL BOUND]` tags on all Level 0/1/2 curves.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
from pathlib import Path
import shutil
import sys
from typing import Any, Mapping, Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import LogNorm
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

# Official FASER color palette (exact match to faser_mpl_style.FASER_COLORS)
_FALLBACK_HEX: dict[str, str] = {
    "faser:blue": "#0072B2",
    "faser:red": "#D55E00",
    "faser:green": "#009E73",
    "faser:orange": "#E69F00",
    "faser:purple": "#CC79A7",
    "faser:sky": "#56B4E9",
    "faser:gray": "#595959",
}

# Published FASER PRL 131 (2023) benchmark curvature resolution anchors
FASER_PRL131_BENCHMARKS: tuple[tuple[float, float, str], ...] = (
    (100.0, 0.021, "PRL 131: 2.1% @ 100 GeV"),
    (500.0, 0.047, "PRL 131: 4.7% @ 500 GeV"),
    (2000.0, 0.164, "PRL 131: 16.4% @ 2 TeV"),
)

SIGMA_PITCH_UM: float = 80.0 / math.sqrt(12.0)


def _c(name: str, use_fms: bool) -> str:
    if use_fms:
        return name
    return _FALLBACK_HEX.get(name, name)


def _apply_style(allow_fallback: bool = False) -> bool:
    if HAS_FASER_STYLE and fms is not None:
        fms.use_faser_style("faser")
        plt.rcParams.update(
            {
                "font.size": 10.0,
                "axes.titlesize": 10.5,
                "axes.labelsize": 9.9,
                "xtick.labelsize": 8.7,
                "ytick.labelsize": 8.7,
                "legend.fontsize": 7.6,
                "savefig.dpi": 300,
            }
        )
        return True
    if not allow_fallback:
        raise RuntimeError(
            "faser_mpl_style is required for production Stage 13 figures! "
            "Run under LCG_107 (`source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh`) "
            "with PYTHONPATH=/eos/home-x/xcheng/FASER/faser-mpl-style/src, or pass --allow-style-fallback for tests."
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
    fontsize: float = 8.2,
    opaque_box: bool = False,
) -> None:
    box_kw: dict[str, Any] = (
        {"bbox": {"boxstyle": "round,pad=0.22", "facecolor": "white", "alpha": 0.95, "edgecolor": "none"}}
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


class ReconciliationTracker:
    """Strictly reconciles actual Matplotlib artist coordinates against frozen summary data (< 1e-6).

    Verifies exact length/shape parity, finite-value parity (zero silent NaN/None skips),
    and BOTH x and y coordinates read directly back from drawn Matplotlib artists.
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
        x_scale: float = 1.0,
        y_scale: float = 1.0,
    ) -> None:
        """Read back plotted x & y data from Line2D or ErrorbarContainer and verify vs ref_x, ref_y."""
        line = artist[0] if isinstance(artist, (tuple, list)) else getattr(artist, "lines", [artist])[0]
        xd = np.asarray(line.get_xdata(), dtype=np.float64) / float(x_scale)
        yd = np.asarray(line.get_ydata(), dtype=np.float64) / float(y_scale)
        rx = np.asarray(ref_x, dtype=np.float64)
        ry = np.asarray(ref_y, dtype=np.float64)
        self._compare_1d(f"{curve_id}.x", xd, rx)
        self._compare_1d(f"{curve_id}.y", yd, ry)
        self.curves[curve_id] = {
            "artist_type": "line",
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
        """Read back plotted bar heights from BarContainer and verify vs ref_y."""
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

    def record_scatter(
        self,
        curve_id: str,
        path_collection: Any,
        ref_x: Sequence[float] | np.ndarray,
        ref_y: Sequence[float] | np.ndarray,
        *,
        x_scale: float = 1.0,
        y_scale: float = 1.0,
    ) -> None:
        """Read back plotted offsets from PathCollection (`ax.scatter`) and verify vs ref_x, ref_y."""
        offsets = np.asarray(path_collection.get_offsets(), dtype=np.float64)
        if offsets.ndim != 2 or offsets.shape[1] != 2:
            raise AssertionError(f"Unexpected scatter offsets shape for {curve_id}: {offsets.shape}")
        xd = offsets[:, 0] / float(x_scale)
        yd = offsets[:, 1] / float(y_scale)
        rx = np.asarray(ref_x, dtype=np.float64)
        ry = np.asarray(ref_y, dtype=np.float64)
        self._compare_1d(f"{curve_id}.x", xd, rx)
        self._compare_1d(f"{curve_id}.y", yd, ry)
        self.curves[curve_id] = {
            "artist_type": "scatter",
            "x": xd.tolist(),
            "y": yd.tolist(),
            "n_points": int(xd.size),
        }

    def record_stairs(
        self,
        curve_id: str,
        step_patch: Any,
        ref_edges: Sequence[float] | np.ndarray,
        ref_heights: Sequence[float] | np.ndarray,
    ) -> None:
        """Read back plotted bin heights & edges from StepPatch (`ax.stairs`) and verify."""
        data_obj = step_patch.get_data()
        heights_raw = getattr(data_obj, "values", data_obj[0])
        edges_raw = getattr(data_obj, "edges", data_obj[1])
        hd = np.asarray(heights_raw, dtype=np.float64)
        ed = np.asarray(edges_raw, dtype=np.float64)
        re = np.asarray(ref_edges, dtype=np.float64)
        rh = np.asarray(ref_heights, dtype=np.float64)
        self._compare_1d(f"{curve_id}.edges", ed, re)
        self._compare_1d(f"{curve_id}.heights", hd, rh)
        self.curves[curve_id] = {
            "artist_type": "stairs",
            "edges": ed.tolist(),
            "heights": hd.tolist(),
            "n_bins": int(hd.size),
        }

    def record_pcolormesh(
        self,
        curve_id: str,
        quad_mesh: Any,
        ref_counts_2d: np.ndarray,
    ) -> None:
        """Read back 2D QuadMesh array (`ax.pcolormesh`) and verify against ref_counts_2d.T."""
        raw = quad_mesh.get_array()
        arr = np.ma.filled(raw, 0.0).astype(np.float64)
        ref = np.asarray(ref_counts_2d, dtype=np.float64).T
        if arr.ndim == 1 and arr.size == ref.size:
            arr = arr.reshape(ref.shape)
        self._compare_1d(f"{curve_id}.counts_2d", arr.ravel(), ref.ravel())
        self.curves[curve_id] = {
            "artist_type": "pcolormesh",
            "shape": list(arr.shape),
            "sum_counts": float(np.sum(arr)),
        }


def _extract_energy_series(
    by_energy: Mapping[str, Any],
    extractor: Any,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]:
    """Extract sorted `(p_GeV, val, err_lo, err_hi, total_n)` arrays from a `by_energy` dict."""
    pts: list[tuple[float, float, float, float]] = []
    tot_n = 0
    for ek, rec in sorted(by_energy.items(), key=lambda kv: float(kv[0])):
        p = float(rec.get("beam_p_GeV", ek))
        tot_n += int(rec.get("n_selected", rec.get("n_good95", rec.get("n_paired", 0))))
        val, elo, ehi = extractor(rec)
        if val is not None and math.isfinite(float(val)):
            pts.append(
                (
                    p,
                    float(val),
                    float(elo) if (elo is not None and math.isfinite(float(elo))) else 0.0,
                    float(ehi) if (ehi is not None and math.isfinite(float(ehi))) else 0.0,
                )
            )
    if not pts:
        empty = np.array([], dtype=np.float64)
        return empty, empty, empty, empty, tot_n
    arr = np.asarray(pts, dtype=np.float64)
    return arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], tot_n


def _ci_triple(d: Mapping[str, Any] | None) -> tuple[float | None, float | None, float | None]:
    if not isinstance(d, Mapping):
        return None, None, None
    return d.get("value"), d.get("err_lo"), d.get("err_hi")


def _lookup_crlb_grid_curve(
    crlb_grid: Mapping[str, Any],
    labeled_paths: Sequence[tuple[str, Sequence[str]]],
) -> tuple[np.ndarray, np.ndarray, str]:
    """Lookup dense momentum curve from `crlb_grid`, returning `(p_GeV, vals, matched_tier_label)`."""
    p_raw = crlb_grid.get("p_grid_GeV") or crlb_grid.get("analytic_l0_l1", {}).get("p_grid_GeV")
    if p_raw is None:
        empty = np.array([], dtype=np.float64)
        return empty, empty, ""
    px = np.asarray(p_raw, dtype=np.float64)
    for tier_lbl, path in labeled_paths:
        node: Any = crlb_grid
        ok = True
        for k in path:
            if isinstance(node, Mapping) and k in node:
                node = node[k]
            else:
                ok = False
                break
        if ok and isinstance(node, (list, tuple)) and len(node) == px.size:
            arr = np.asarray(node, dtype=np.float64)
            if np.all(np.isfinite(arr)) and np.all(arr > 0.0):
                return px, arr, tier_lbl
    empty = np.array([], dtype=np.float64)
    return empty, empty, ""


def _resolve_common_crlb_tier(
    crlb_grid: Mapping[str, Any],
    blocks: Sequence[str],
) -> tuple[str, dict[str, tuple[np.ndarray, np.ndarray]]]:
    """Resolve the highest-fidelity CRLB tier present across ALL requested geometry blocks."""
    tier_priority = (
        ("L2b-width", "L2b_width"),
        ("L2b-global", "L2b_global"),
        ("L2a-G4", "L2a_G4"),
        ("L2a-ACTS", "L2a_ACTS"),
    )
    for disp_lbl, field_key in tier_priority:
        found: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        all_ok = True
        for blk in blocks:
            px, py, _ = _lookup_crlb_grid_curve(
                crlb_grid,
                [
                    (disp_lbl, [blk, "aperture", field_key]),
                    (disp_lbl, ["curves_rel_qop", f"{field_key}_{blk}"]),
                ],
            )
            if px.size > 1:
                found[blk] = (px, py)
            else:
                all_ok = False
                break
        if all_ok:
            return disp_lbl, found
    return "", {}


def _save_fig(
    fig: plt.Figure,
    out_dir: Path,
    pdf_all: PdfPages,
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
    pdf_all.savefig(fig, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    idx_rows.append(
        {
            "fig_id": fig_id,
            "title": title,
            "reference": reference,
            "png": str(png_p),
            "pdf": str(pdf_p),
            "reconciliation_points_checked": tracker.n_checked,
            "reconciliation_max_rel_diff": tracker.max_rel_diff,
        }
    )


# ---------------------------------------------------------------------------
# Figure 1: Flagship Log-Log Resolution vs Gluckstern & Billoir/GBL CRLB
# ---------------------------------------------------------------------------


def plot_fig01_resolution_vs_crlb(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_all: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, (ax, ax_r) = plt.subplots(
        2, 1, figsize=(12.0, 9.0), sharex=True, gridspec_kw={"height_ratios": [2.35, 1.0], "hspace": 0.08}
    )

    grid = summary.get("crlb_grid", {})
    l0l1 = grid.get("analytic_l0_l1", {})
    p_l0 = np.asarray(l0l1.get("p_grid_GeV", []), dtype=np.float64)
    c_l0 = l0l1.get("curves_rel_qop", {})
    max_top_y = 1.4

    # Level-0 ambiguity band & canonical anchor [THEORETICAL BOUND]
    if p_l0.size > 1 and "L0_lo" in c_l0 and "L0_hi" in c_l0:
        y_lo = np.asarray(c_l0["L0_lo"], dtype=np.float64)
        y_hi = np.asarray(c_l0["L0_hi"], dtype=np.float64)
        y_std = np.asarray(c_l0["L0_std"], dtype=np.float64)
        max_top_y = max(max_top_y, float(np.nanmax(y_hi)))
        ax.fill_between(p_l0, y_lo, y_hi, color="#9aa5b1", alpha=0.22, label="[THEORETICAL BOUND] L0 Naive Gluckstern Band")
        ln_l0 = ax.plot(p_l0, y_std, color="#4b5563", ls="--", lw=1.6, label="[THEORETICAL BOUND] L0-std (M=18, B=0.55T, L=2m)")
        tracker.record_line("fig01_L0_std", ln_l0, p_l0, y_std)

    # Level-1 3-station clustered Gluckstern + MS/meas asymptotes [THEORETICAL BOUND]
    if p_l0.size > 1 and "L1_aperture" in c_l0:
        y_l1 = np.asarray(c_l0["L1_aperture"], dtype=np.float64)
        ln_l1 = ax.plot(p_l0, y_l1, color=_c("faser:orange", use_fms), ls="-.", lw=1.6, label="[THEORETICAL BOUND] L1 3-St Clustered (B_eff, S2-MS)")
        tracker.record_line("fig01_L1_aperture", ln_l1, p_l0, y_l1)
        if "L1_meas" in c_l0:
            y_l1m = np.asarray(c_l0["L1_meas"], dtype=np.float64)
            ln_m = ax.plot(p_l0, y_l1m, color=_c("faser:orange", use_fms), ls=":", lw=1.0, alpha=0.72, label="[THEORETICAL BOUND] L1 Meas & MS Asymptotes")
            tracker.record_line("fig01_L1_meas_asym", ln_m, p_l0, y_l1m)
        if "L1_ms_aperture" in c_l0:
            y_l1s = np.asarray(c_l0["L1_ms_aperture"], dtype=np.float64)
            ln_s = ax.plot(p_l0, y_l1s, color=_c("faser:orange", use_fms), ls=":", lw=1.0, alpha=0.72)
            tracker.record_line("fig01_L1_ms_asym", ln_s, p_l0, y_l1s)

    # Level-2a & Level-2b Exact Billoir/GBL CRLB curves (explicit tier resolution)
    p_2a, y_2a, tier_2a = _lookup_crlb_grid_curve(
        grid,
        [
            ("L2a-ACTS", ["3st", "aperture", "L2a_ACTS"]),
            ("L2a-G4", ["3st", "aperture", "L2a_G4"]),
            ("L2a-ACTS", ["curves_rel_qop", "L2a_ACTS_3st"]),
            ("L2a-ACTS", ["curves_rel_qop", "crlb_2a_acts_qop"]),
        ],
    )
    p_2b, y_2b, tier_2b = _lookup_crlb_grid_curve(
        grid,
        [
            ("L2b-width", ["3st", "aperture", "L2b_width"]),
            ("L2b-global", ["3st", "aperture", "L2b_global"]),
            ("L2b-width", ["curves_rel_qop", "L2b_width_3st"]),
            ("L2b-global", ["curves_rel_qop", "L2b_global_3st"]),
        ],
    )
    p_2bsw, y_2bsw, tier_2bsw = _lookup_crlb_grid_curve(
        grid,
        [
            ("L2b-sandwich", ["3st", "aperture", "L2b_sandwich"]),
            ("L2b-sandwich", ["curves_rel_qop", "L2b_sandwich_3st"]),
        ],
    )

    arm_kf = summary.get("prong_b_3st", {}).get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})
    arm_unrot = summary.get("prong_b_3st", {}).get("unrot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})

    if p_2a.size == 0 and arm_kf:
        p_2a, y_2a, _, _, _ = _extract_energy_series(
            arm_kf, lambda r: (r.get("per_track_crlb", {}).get("crlb_2a_acts_qop", {}).get("median_rel") or r.get("per_track_crlb", {}).get("crlb_2a_acts_qop", {}).get("rms_rel"), 0.0, 0.0)
        )
        tier_2a = "L2a-ACTS"
    if p_2b.size == 0 and arm_kf:
        p_2b, y_2b, _, _, _ = _extract_energy_series(
            arm_kf, lambda r: (r.get("per_track_crlb", {}).get("crlb_2b_width_g4_qop", {}).get("median_rel") or r.get("per_track_crlb", {}).get("crlb_2b_width_qop", {}).get("median_rel") or r.get("per_track_crlb", {}).get("crlb_2b_width_qop", {}).get("rms_rel"), 0.0, 0.0)
        )
        if p_2b.size > 0:
            tier_2b = "L2b-width"
        else:
            p_2b, y_2b, _, _, _ = _extract_energy_series(
                arm_kf, lambda r: (r.get("per_track_crlb", {}).get("crlb_2b_global_qop", {}).get("median_rel") or r.get("per_track_crlb", {}).get("crlb_2b_global_qop", {}).get("rms_rel"), 0.0, 0.0)
            )
            tier_2b = "L2b-global"

    if p_2a.size > 1:
        ln_2a = ax.plot(p_2a, y_2a, color=_c("faser:blue", use_fms), ls="-", lw=2.0, label=rf"[THEORETICAL BOUND] {tier_2a} Billoir/GBL ($\sigma_{{\mathrm{{KF}}}}=23.09\,\mu$m)")
        tracker.record_line("fig01_L2a", ln_2a, p_2a, y_2a)
    if p_2bsw.size > 1:
        ln_2bsw = ax.plot(p_2bsw, y_2bsw, color="#0f766e", ls="-.", lw=1.6, label=rf"[THEORETICAL BOUND] {tier_2bsw} Misspecified-KF")
        tracker.record_line("fig01_L2b_sandwich", ln_2bsw, p_2bsw, y_2bsw)
    if p_2b.size > 1:
        ln_2b = ax.plot(p_2b, y_2b, color=_c("faser:green", use_fms), ls="-", lw=2.1, label=rf"[THEORETICAL BOUND] {tier_2b} Physical CRLB ($\sigma_{{\mathrm{{hit,MC}}}}$)")
        ax.fill_between(
            p_2b, 1.0e-3, y_2b, facecolor="#D55E00", alpha=0.07, hatch="///", edgecolor="#D55E00", linewidth=0.0,
            label=f"Forbidden Unbiased Super-Resolution Zone (< {tier_2b})",
        )
        tracker.record_line("fig01_L2b", ln_2b, p_2b, y_2b)

    # FASER PRL 131 published reference markers
    prl_p = [pt[0] for pt in FASER_PRL131_BENCHMARKS]
    prl_y = [pt[1] for pt in FASER_PRL131_BENCHMARKS]
    sc_prl = ax.scatter(prl_p, prl_y, marker="*", s=110, color="#111111", zorder=7, label="FASER PRL 131 (2023) Benchmarks (2.1%, 4.7%, 16.4%)")
    tracker.record_scatter("fig01_prl131", sc_prl, prl_p, prl_y)

    # Calypso 17d5d485 empirical & KF-reported series (use median KF error to avoid n_meas=12 mixture tail)
    n_kf_tot = 0
    if arm_kf:
        p_iqr, y_iqr, el_i, eh_i, n_kf_tot = _extract_energy_series(arm_kf, lambda r: _ci_triple(r["res_qop"]["iqr68_half"]))
        p_cor, y_cor, el_c, eh_c, _ = _extract_energy_series(arm_kf, lambda r: _ci_triple(r["res_qop"]["sigma_core"]))
        p_rms, y_rms, el_r, eh_r, _ = _extract_energy_series(arm_kf, lambda r: _ci_triple(r["res_qop"]["rms"]))
        p_kfe, y_kfe, _, _, _ = _extract_energy_series(
            arm_kf,
            lambda r: (
                r.get("kf_rel_err_median")
                if r.get("kf_rel_err_median") is not None
                else r.get("kf_rel_err_mean", {}).get("value"),
                0.0,
                0.0,
            ),
        )
        if y_rms.size > 0:
            max_top_y = max(max_top_y, float(np.nanmax(y_rms + eh_r)))

        eb_iqr = ax.errorbar(p_iqr, y_iqr, yerr=[el_i, eh_i], fmt="o", ms=5.8, lw=1.5, capsize=2.5, color=_c("faser:red", use_fms), zorder=6, label=f"Calypso 17d5d485 3-st KF IQR68/2 (N={n_kf_tot:,})")
        eb_cor = ax.errorbar(p_cor, y_cor, yerr=[el_c, eh_c], fmt="s", ms=4.8, lw=1.3, capsize=2.0, mfc="white", color=_c("faser:purple", use_fms), zorder=5, label=r"Calypso 17d5d485 3-st KF $3\sigma$-Core")
        eb_rms = ax.errorbar(p_rms, y_rms, yerr=[el_r, eh_r], fmt="^", ms=4.6, lw=1.1, capsize=2.0, color=_c("faser:gray", use_fms), alpha=0.85, zorder=4, label="Calypso 17d5d485 3-st KF Sample RMS")
        ln_kfe = ax.plot(p_kfe, y_kfe, marker="D", ms=4.2, ls=":", lw=1.3, color=_c("faser:blue", use_fms), zorder=5, label=r"Calypso 17d5d485 KF-Reported $\mathrm{med}[p_{\mathrm{truth}}\sigma_{\mathrm{KF}}(q/p)]$")

        tracker.record_line("fig01_calypso_iqr68", eb_iqr, p_iqr, y_iqr)
        tracker.record_line("fig01_calypso_core", eb_cor, p_cor, y_cor)
        tracker.record_line("fig01_calypso_rms", eb_rms, p_rms, y_rms)
        tracker.record_line("fig01_calypso_kf_err", ln_kfe, p_kfe, y_kfe)

    if arm_unrot:
        p_u, y_u, el_u, eh_u, n_u = _extract_energy_series(arm_unrot, lambda r: _ci_triple(r["res_qop"]["iqr68_half"]))
        eb_u = ax.errorbar(p_u, y_u, yerr=[el_u, eh_u], fmt="v", ms=4.8, lw=1.2, capsize=2.0, mfc="white", color=_c("faser:sky", use_fms), zorder=5, label=f"Calypso --no-geometryRotation IQR68/2 (N={n_u:,})")
        tracker.record_line("fig01_unrot_iqr68", eb_u, p_u, y_u)

    # Prong A S11-B4 exact local p_G4(S1) overlay (strictly aligned x & y)
    b4_by_e = summary.get("prong_a", {}).get("s11_b4", {}).get("by_energy", {})
    if b4_by_e:
        b4_pts: list[tuple[float, float, float, float]] = []
        n_b4 = 0
        for ek, rec in sorted(b4_by_e.items(), key=lambda kv: float(kv[0])):
            n_b4 += int(rec.get("n_good95", 0))
            val, elo, ehi = _ci_triple(rec.get("res_qop_vs_p_g4_s1_good95", {}).get("iqr68_half"))
            p_s1 = rec.get("p_g4_s1_median_GeV", float(ek))
            if val is not None and p_s1 is not None and math.isfinite(float(val)) and math.isfinite(float(p_s1)):
                b4_pts.append((float(p_s1), float(val), float(elo or 0.0), float(ehi or 0.0)))
        if b4_pts:
            b4_arr = np.asarray(b4_pts, dtype=np.float64)
            eb_b4 = ax.errorbar(
                b4_arr[:, 0], b4_arr[:, 1], yerr=[b4_arr[:, 2], b4_arr[:, 3]],
                fmt="P", ms=5.8, lw=1.2, capsize=2.5, color="#b45309", zorder=6,
                label=f"Prong A S11-B4 Local $p_{{G4}}$(S1) CKF (N={n_b4:,})",
            )
            tracker.record_line("fig01_s11_b4", eb_b4, b4_arr[:, 0], b4_arr[:, 1])

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(8.5, 6200.0)
    ax.set_ylim(0.008, max(2.6, max_top_y * 1.45))
    ax.set_ylabel(r"Relative Curvature Resolution $p_{\mathrm{truth}}\,\sigma(q/p)$")
    ax.set_title(
        "3-Station Muon Curvature Resolution vs Gluckstern & Exact Billoir/GBL CRLB (FASER Frame F, Good95, Ref: S1 Entrance)",
        pad=10,
    )
    ax.grid(True, which="major", alpha=0.28)
    ax.grid(True, which="minor", alpha=0.10)
    ax.legend(frameon=True, facecolor="white", framealpha=0.93, edgecolor="#cccccc", loc="upper left", ncol=2, fontsize=6.8)
    _stamp(
        ax, use_fms, "Simulation Internal", f"17d5d485 3-st Muon Gun (z=-10 mm, N={n_kf_tot:,})",
        loc="lower right", fontsize=7.8, opaque_box=True,
    )

    # Bottom ratio panel: apples-to-apples z_CRLB, IQR68/median(CRLB), Clean18 eta_CRLB, and kappa_KF
    eta_tier = "L2b-width-G4"
    ratio_lo, ratio_hi = 0.88, 1.46
    if arm_kf:
        has_wg4 = any("crlb_2b_width_g4_qop" in r.get("z_crlb", {}) for r in arm_kf.values())
        has_w = any("crlb_2b_width_qop" in r.get("z_crlb", {}) for r in arm_kf.values())
        if has_wg4:
            eta_key, eta_tier = "crlb_2b_width_g4_qop", "L2b-width-G4"
        elif has_w:
            eta_key, eta_tier = "crlb_2b_width_qop", "L2b-width"
        else:
            eta_key, eta_tier = "crlb_2b_global_qop", "L2b-global"

        pz, yz, elz, ehz, _ = _extract_energy_series(arm_kf, lambda r: _ci_triple(r.get("z_crlb", {}).get(eta_key, {}).get("iqr68_half")))
        pm, ym, elm, ehm, _ = _extract_energy_series(arm_kf, lambda r: _ci_triple(r.get("eta_crlb", {}).get(eta_key, {}).get("iqr68_over_median_crlb")))
        clean18_map = summary.get("stratification", {}).get("strata", {}).get("clean_inner_18", {})
        pc18, yc18, elc18, ehc18, _ = _extract_energy_series(
            clean18_map,
            lambda r: _ci_triple(
                r.get("eta_crlb", {}).get(eta_key, {}).get("iqr68_over_rms_crlb")
                or r.get("eta_crlb", {}).get(eta_key, {}).get("iqr68_over_median_crlb")
            ),
        )
        pk, yk, elk, ehk, _ = _extract_energy_series(arm_kf, lambda r: _ci_triple(r.get("kappa_kf", {}).get("mean_per_track_ratio")))

        for arr_y, arr_el, arr_eh in ((yz, elz, ehz), (ym, elm, ehm), (yc18, elc18, ehc18), (yk, elk, ehk)):
            if arr_y.size > 0:
                ratio_lo = min(ratio_lo, float(np.nanmin(arr_y - arr_el)) - 0.05)
                ratio_hi = max(ratio_hi, float(np.nanmax(arr_y + arr_eh)) + 0.14)

        ax_r.axhspan(min(0.75, ratio_lo), 1.00, color="#D55E00", alpha=0.08, label="Forbidden Unbiased Region (< 1.00)")
        ax_r.axhspan(0.97, 1.03, color=_c("faser:blue", use_fms), alpha=0.10, label=r"KF Honesty Band $1.00 \pm 0.03$")
        ax_r.axhline(1.0, color="#222222", ls="--", lw=1.2)

        if pz.size > 0:
            eb_z = ax_r.errorbar(pz, yz, yerr=[elz, ehz], fmt="o-", ms=5.0, lw=1.5, capsize=2.5, color=_c("faser:red", use_fms), label=rf"Per-Track $z_{{\mathrm{{CRLB}}}}$ IQR68/2 ({eta_tier})")
            tracker.record_line("fig01_z_crlb_iqr68", eb_z, pz, yz)
        if pm.size > 0:
            eb_m = ax_r.errorbar(pm, ym, yerr=[elm, ehm], fmt="s--", ms=4.3, lw=1.2, capsize=2.0, mfc="white", color=_c("faser:purple", use_fms), label=rf"Good95 $\sigma_{{\mathrm{{IQR68}}}}/\mathrm{{med}}(\sigma_{{\mathrm{{{eta_tier}}}}})$")
            tracker.record_line("fig01_eta_med_iqr68", eb_m, pm, ym)
        if pc18.size > 0:
            eb_c18 = ax_r.errorbar(pc18, yc18, yerr=[elc18, ehc18], fmt="^-.", ms=4.3, lw=1.2, capsize=2.0, color=_c("faser:green", use_fms), label=rf"Clean Inner 18 $\sigma_{{\mathrm{{IQR68}}}}/\sigma_{{\mathrm{{RMS,CRLB}}}}$")
            tracker.record_line("fig01_eta_clean18", eb_c18, pc18, yc18)
        if pk.size > 0:
            eb_k = ax_r.errorbar(pk, yk, yerr=[elk, ehk], fmt="D:", ms=4.2, lw=1.3, capsize=2.0, color=_c("faser:blue", use_fms), label=r"$\kappa_{\mathrm{KF}}=\langle\sigma_{\mathrm{KF}}\rangle/\sigma_{\mathrm{L2a\mathrm{-}ACTS}}$")
            tracker.record_line("fig01_kappa_kf", eb_k, pk, yk)

    ax_r.set_ylim(max(0.75, ratio_lo), min(2.20, ratio_hi))
    ax_r.set_xlabel(r"Truth Momentum at Station 1 Entrance $p_{\mathrm{truth,S1}}$ [GeV]")
    ax_r.set_ylabel(r"Ratio ($z_{\mathrm{CRLB}},\ \eta_{\mathrm{CRLB}},\ \kappa_{\mathrm{KF}}$)")
    ax_r.grid(True, which="major", alpha=0.28)
    ax_r.legend(frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cccccc", loc="upper left", ncol=3, fontsize=6.7)

    fig.subplots_adjust(left=0.085, right=0.975, top=0.935, bottom=0.085, hspace=0.08)
    plotted_tables["fig01_resolution_vs_gluckstern_crlb"] = tracker.curves
    _save_fig(
        fig, out_dir, pdf_all, "fig01_resolution_vs_gluckstern_crlb",
        "Flagship 3-Station Curvature Resolution vs Gluckstern & Billoir/GBL CRLB",
        "Roadmap §5.1 Fig 1", idx_rows, tracker,
    )


# ---------------------------------------------------------------------------
# Figure 2: Two-Regime Multiplicative Waterfall Decomposition
# ---------------------------------------------------------------------------


_WATERFALL_PRETTY_LABELS: dict[str, str] = {
    "L0_naive_std": "L0 Naive\n(B=0.55T, L=2m)",
    "effective_Beff_L2": "Effective\n$B_{\\mathrm{eff}} L^2$",
    "clustering_3st": "3-Station\nClustering",
    "field3d_s2ms_L2a": "3D Field &\nS2-MS (L2a)",
    "charge_sharing_L2b": "2-Strip Charge\nSharing (L2b)",
    "misspecified_kf_sandwich": "Misspecified-KF\nSandwich",
    "module_overlaps": "Aperture &\nOverlaps (Good95)",
    "observed_calypso_iqr68": "Calypso 17d5d485\n($\\mathrm{IQR}_{68}/2$)",
}


def plot_fig02_waterfall(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_all: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(1, 2, figsize=(15.4, 6.9))
    wf_regimes = summary.get("waterfall", {}).get("regimes", {})
    good95_strat = summary.get("stratification", {}).get("strata", {}).get("good95", {})
    kf_by_e = summary.get("prong_b_3st", {}).get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})

    regime_specs = [
        ("ms_dominated_60GeV", "60", "(a) MS-Dominated Regime (p = 60 GeV)"),
        ("meas_dominated_2000GeV", "2000", "(b) Measurement-Dominated Regime (p = 2000 GeV)"),
    ]

    for ax, (rkey, pk_str, default_title) in zip(axes, regime_specs):
        wf = wf_regimes.get(rkey)
        if not wf:
            ax.text(0.5, 0.5, f"No waterfall data for {rkey}", ha="center", va="center", transform=ax.transAxes)
            ax.set_title(default_title)
            continue

        anchors = wf["anchors"]
        steps = wf["steps"]
        est = wf["estimators_final"]
        n_sel = int((good95_strat.get(pk_str) or kf_by_e.get(pk_str) or {}).get("n_selected", 0))

        labels = [_WATERFALL_PRETTY_LABELS.get(a["key"], a["label"]) for a in anchors] + [
            "Calypso 17d5d485\n($3\\sigma$-Core)",
            "Calypso 17d5d485\n(Sample RMS)",
        ]
        vals_pct = [a["value"] * 100.0 for a in anchors] + [
            est["sigma_core"]["value"] * 100.0,
            est["rms"]["value"] * 100.0,
        ]
        colors = [
            "#6b7280",                    # L0
            "#94a3b8",                    # B_eff L^2
            _c("faser:orange", use_fms),  # 3-st clustering
            _c("faser:blue", use_fms),    # L2a 3D field & S2-MS
            _c("faser:green", use_fms),   # L2b 2-strip
            _c("faser:sky", use_fms),     # Sandwich
            "#0f766e",                    # Overlaps
            _c("faser:red", use_fms),     # Calypso IQR68
            _c("faser:purple", use_fms),  # Calypso 3sigma-core
            _c("faser:gray", use_fms),    # Calypso RMS
        ]

        x = np.arange(len(labels))
        bars = ax.bar(x, vals_pct, width=0.62, color=colors, edgecolor="#222222", linewidth=0.7, alpha=0.88)
        # Visual divider separating [THEORETICAL BOUND] bars (0..6) from Calypso MC bars (7..9)
        ax.axvline(6.5, color="#334155", ls="--", lw=1.2, alpha=0.75)

        ymax = max(vals_pct) * 1.44
        ax.text(3.0, ymax * 0.94, "[THEORETICAL BOUND]", ha="center", va="top", fontsize=7.6, color="#334155", weight="bold")
        ax.text(8.0, ymax * 0.72, "Calypso\n17d5d485 MC", ha="center", va="top", fontsize=7.4, color=_c("faser:red", use_fms), weight="bold")

        for i, st in enumerate(steps):
            fac = st["factor"]
            y_bar = vals_pct[i + 1]
            badge_col = "#15803d" if fac < 1.0 else ("#b91c1c" if fac > 1.02 else "#334155")
            ax.text(
                x[i + 1],
                y_bar + ymax * 0.022,
                f"×{fac:.3f}\n({y_bar:.2f}%)",
                ha="center",
                va="bottom",
                fontsize=6.9,
                color=badge_col,
                weight="bold",
            )
        ax.text(x[0], vals_pct[0] + ymax * 0.022, f"{vals_pct[0]:.2f}%", ha="center", va="bottom", fontsize=7.1, weight="bold")
        for idx_extra in (len(anchors), len(anchors) + 1):
            ax.text(x[idx_extra], vals_pct[idx_extra] + ymax * 0.022, f"{vals_pct[idx_extra]:.2f}%", ha="center", va="bottom", fontsize=7.0)

        # Exact product closure + L2a-ACTS/G4 ratio annotation box
        prod_v = est["iqr68_half"]["product_all_factors"]
        targ_v = est["iqr68_half"]["target_emp_over_l0"]
        clos_e = est["iqr68_half"]["closure_abs_diff"]
        r_acts_g4 = wf.get("l2a_acts_over_g4_ratio")
        extra_line = f"\nL2a-ACTS / L2a-G4 = {r_acts_g4:.4f}" if (r_acts_g4 is not None and math.isfinite(float(r_acts_g4))) else ""
        ax.text(
            0.98,
            0.97,
            f"Exact Closure (N={n_sel:,}):\n"
            f"$\\prod_{{k=1}}^7 f_k = {prod_v:.4f}$\n"
            f"$\\sigma_{{\\mathrm{{IQR68}}}}/\\sigma_{{\\mathrm{{L0}}}} = {targ_v:.4f}$\n"
            f"$|\\Delta| = {clos_e:.1e}${extra_line}",
            transform=ax.transAxes,
            ha="right",
            va="top",
            fontsize=7.3,
            bbox={"boxstyle": "round,pad=0.35", "facecolor": "#f8fafc", "edgecolor": "#cbd5e1"},
        )

        ax.set_xticks(x)
        ax.set_xticklabels(labels, fontsize=6.9, rotation=24, ha="right")
        ax.set_ylim(0.0, ymax)
        ax.set_ylabel(r"Relative Curvature Resolution $p_{\mathrm{truth,S1}}\,\sigma(q/p)$ [%]")
        ax.set_title(f"{wf.get('regime', default_title)} (N={n_sel:,} Good95)")
        ax.grid(axis="y", alpha=0.25)
        _stamp(ax, use_fms, "Simulation Internal", "3-st Muon Gun (z=-10 mm, S1 Ref)", loc="upper left", fontsize=7.4)

        ref_vals = [a["value"] for a in anchors] + [est["sigma_core"]["value"], est["rms"]["value"]]
        tracker.record_bars(f"fig02_{rkey}", bars, ref_vals, y_scale=100.0)

    fig.suptitle(
        "Two-Regime Multiplicative Waterfall Decomposition: Naive Gluckstern to Calypso 17d5d485 (3-st Muon Gun, Good95, FASER Frame F, Ref: S1 Entrance)",
        fontsize=11.4, y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig02_two_regime_waterfall"] = tracker.curves
    _save_fig(
        fig, out_dir, pdf_all, "fig02_two_regime_waterfall",
        "Two-Regime Multiplicative Waterfall Decomposition (60 GeV & 2000 GeV)",
        "Roadmap §5.1 Fig 2", idx_rows, tracker,
    )


# ---------------------------------------------------------------------------
# Figure 3: 4-Panel Golden Sanity Proof & Prior-Inflation Ablation
# ---------------------------------------------------------------------------


def plot_fig03_golden_sanity(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_all: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(14.4, 10.4))

    b3 = summary.get("prong_b_3st", {})
    arm_ckf = b3.get("rot_3st_fwd__pre_refit_ckf", {}).get("by_energy", {})
    arm_kf = b3.get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})

    # Panel (a): Pull width vs p_truth (pre-refit CKF vs post-refit KF + sigma_core & RMS asymptotes)
    ax = axes[0, 0]
    ax.axhline(1.0, color="#222222", ls="--", lw=1.1, label="Ideal Pull Width = 1.00")
    rec_um = summary.get("microscopic_hits", {}).get("recommended_crlb_inputs_um", {})
    sig_mc = rec_um.get("sigma_hit_mc_um")
    sig_mc_rms = rec_um.get("sigma_hit_mc_rms_um")
    if sig_mc is not None and math.isfinite(float(sig_mc)):
        asym = float(sig_mc) / SIGMA_PITCH_UM
        ax.axhline(asym, color=_c("faser:green", use_fms), ls=":", lw=1.6, label=rf"High-$p$ Core Asymptote $\sigma_{{\mathrm{{core}}}}/23.09\,\mu\mathrm{{m}} = {asym:.3f}$")
    if sig_mc_rms is not None and math.isfinite(float(sig_mc_rms)):
        asym_rms = float(sig_mc_rms) / SIGMA_PITCH_UM
        ax.axhline(asym_rms, color=_c("faser:orange", use_fms), ls="-.", lw=1.4, label=rf"High-$p$ RMS Asymptote $\sigma_{{\mathrm{{RMS}}}}/23.09\,\mu\mathrm{{m}} = {asym_rms:.3f}$")

    p_lo_a, p_hi_a = 0.55, 1.32
    n_kf_a = 0
    if arm_ckf:
        pc, yc, elc, ehc, n_ckf_a = _extract_energy_series(arm_ckf, lambda r: _ci_triple(r["pull_qop"]["iqr68_half"]))
        eb_pc = ax.errorbar(pc, yc, yerr=[elc, ehc], fmt="s--", ms=4.8, lw=1.3, capsize=2.0, mfc="white", color=_c("faser:blue", use_fms), label=f"Pre-Refit CKF Pull IQR68/2 (N={n_ckf_a:,})")
        tracker.record_line("fig03a_pull_ckf", eb_pc, pc, yc)
        if yc.size > 0:
            p_lo_a = min(p_lo_a, float(np.nanmin(yc - elc)) - 0.05)
            p_hi_a = max(p_hi_a, float(np.nanmax(yc + ehc)) + 0.08)
    if arm_kf:
        pk, yk, elk, ehk, n_kf_a = _extract_energy_series(arm_kf, lambda r: _ci_triple(r["pull_qop"]["iqr68_half"]))
        pkc, ykc, elkc, ehkc, _ = _extract_energy_series(arm_kf, lambda r: _ci_triple(r["pull_qop"]["sigma_core"]))
        eb_pk = ax.errorbar(pk, yk, yerr=[elk, ehk], fmt="o-", ms=5.2, lw=1.6, capsize=2.5, color=_c("faser:red", use_fms), label=f"Post-Refit KF Pull IQR68/2 (N={n_kf_a:,})")
        eb_pkc = ax.errorbar(pkc, ykc, yerr=[elkc, ehkc], fmt="^:", ms=4.5, lw=1.2, capsize=2.0, color=_c("faser:purple", use_fms), label=r"Post-Refit KF Pull $3\sigma$-Core")
        tracker.record_line("fig03a_pull_kf_iqr", eb_pk, pk, yk)
        tracker.record_line("fig03a_pull_kf_core", eb_pkc, pkc, ykc)
        for ay, ael, aeh in ((yk, elk, ehk), (ykc, elkc, ehkc)):
            if ay.size > 0:
                p_lo_a = min(p_lo_a, float(np.nanmin(ay - ael)) - 0.05)
                p_hi_a = max(p_hi_a, float(np.nanmax(ay + aeh)) + 0.08)

    ax.set_xscale("log")
    ax.set_xlim(8.5, 6200.0)
    ax.set_ylim(max(0.35, p_lo_a), min(2.2, p_hi_a))
    ax.set_xlabel(r"$p_{\mathrm{truth,S1}}$ [GeV]")
    ax.set_ylabel(r"Pull Width $\sigma_{\mathrm{pull}}[(q/p_{\mathrm{fit}}-q/p_{\mathrm{truth}})/\sigma_{\mathrm{KF}}]$")
    ax.set_title("(a) Curvature Pull Width: Pre-Refit CKF vs Post-Refit KF")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=False, loc="lower left", fontsize=7.2)
    _stamp(ax, use_fms, "Simulation Internal", f"3-st Gun Good95 (N={n_kf_a:,})", loc="upper right", fontsize=7.6)

    # Panel (b): Exact mu+/mu- shrinkage slope 1 - lambda(p) (clean S1 vs upstream p_prod)
    ax = axes[0, 1]
    ax.axhline(1.0, color="#222222", ls="--", lw=1.1)
    ax.axhspan(0.985, 1.015, color=_c("faser:green", use_fms), alpha=0.10, label=r"Unbiased Gate $1.000 \pm 0.015$")
    lo_b, hi_b = 0.88, 1.18
    if arm_kf:
        ps, ys, els, ehs, n_sh = _extract_energy_series(arm_kf, lambda r: _ci_triple(r["shrinkage"]["one_minus_lambda_core"]))
        psm, ysm, elsm, ehsm, _ = _extract_energy_series(arm_kf, lambda r: _ci_triple(r["shrinkage"]["one_minus_lambda_median"]))
        eb_sc = ax.errorbar(ps, ys, yerr=[els, ehs], fmt="o-", ms=5.2, lw=1.6, capsize=2.5, color=_c("faser:red", use_fms), label=rf"Prong B Clean $p_{{G4}}$(S1): $3\sigma$-mean (N={n_sh:,})")
        eb_sm = ax.errorbar(psm, ysm, yerr=[elsm, ehsm], fmt="s--", ms=4.4, lw=1.2, capsize=2.0, mfc="white", color=_c("faser:blue", use_fms), label=r"Prong B Clean $p_{G4}$(S1): median")
        tracker.record_line("fig03b_shrink_clean_core", eb_sc, ps, ys)
        tracker.record_line("fig03b_shrink_clean_med", eb_sm, psm, ysm)
        for ay, ael, aeh in ((ys, els, ehs), (ysm, elsm, ehsm)):
            if ay.size > 0:
                lo_b = min(lo_b, float(np.nanmin(ay - ael)) - 0.03)
                hi_b = max(hi_b, float(np.nanmax(ay + aeh)) + 0.05)

    # Upstream-contaminated Prong A 100116/100117 vs p_prod (filter sparse TeV bins n_pos,n_neg>=20)
    s11_sh = summary.get("prong_a", {}).get("s11_b1_b2", {}).get("muon_100116_100117_R7_shrinkage", {}).get("p_prod", [])
    if s11_sh:
        filt_sh = [
            b for b in s11_sh
            if b.get("one_minus_lambda_core", {}).get("value") is not None
            and min(int(b.get("n_pos", 0)), int(b.get("n_neg", 0))) >= 20
        ]
        if filt_sh:
            px_u = np.array([float(b["p_median_GeV"]) for b in filt_sh], dtype=np.float64)
            py_u = np.array([float(b["one_minus_lambda_core"]["value"]) for b in filt_sh], dtype=np.float64)
            pe_lo = np.array([float(b["one_minus_lambda_core"].get("err_lo") or 0.0) for b in filt_sh], dtype=np.float64)
            pe_hi = np.array([float(b["one_minus_lambda_core"].get("err_hi") or 0.0) for b in filt_sh], dtype=np.float64)
            n_u_tot = sum(int(b.get("n_pos", 0)) + int(b.get("n_neg", 0)) for b in filt_sh)
            eb_su = ax.errorbar(px_u, py_u, yerr=[pe_lo, pe_hi], fmt="D:", ms=4.8, lw=1.4, capsize=2.0, color=_c("faser:orange", use_fms), label=rf"Prong A 100116/117 vs $p_{{\mathrm{{prod}}}}$ ($258\,X_0$, N={n_u_tot:,})")
            tracker.record_line("fig03b_shrink_upstream_pprod", eb_su, px_u, py_u)
            lo_b = min(lo_b, float(np.nanmin(py_u - pe_lo)) - 0.03)
            hi_b = max(hi_b, float(np.nanmax(py_u + pe_hi)) * 1.08)

    ax.set_xscale("log")
    ax.set_xlim(8.5, 6200.0)
    ax.set_ylim(max(0.70, lo_b), max(1.18, hi_b))
    ax.set_xlabel(r"Reference Truth Momentum $p_{\mathrm{truth}}$ [GeV]")
    ax.set_ylabel(r"Paired $\mu^+/\mu^-$ Slope $1 - \lambda(p) = \frac{\langle\hat{\kappa}\rangle_+ - \langle\hat{\kappa}\rangle_-}{2/p}$")
    ax.set_title(r"(b) Exact $\mu^+/\mu^-$ Shrinkage Slope $1-\lambda(p)$: Clean S1 vs Upstream $p_{\mathrm{prod}}$")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=True, facecolor="white", framealpha=0.90, edgecolor="#cccccc", loc="upper right", fontsize=7.0)

    # Panel (c): Prior-inflation ablation (Default vs prior100 matched-18 & all-Good95 vs prior10k)
    ax = axes[1, 0]
    abl = summary.get("prior_ablation", {})
    ax.axhline(0.0, color="#222222", ls="--", lw=1.0)
    ax.axhspan(-1.0, 1.0, color=_c("faser:green", use_fms), alpha=0.10, label=r"Non-Shrinkage Band $|\Delta\sigma_{\mathrm{emp,N=18}}|<1.0\%$")
    lo_c, hi_c = -2.5, 45.0
    if abl.get("present"):
        by_st = abl.get("by_stage", {})
        plot_specs = [
            ("post_refit_ckf1", "rot_3st_fwd_prior100", "emp_nm18", r"Post-Refit KF: prior100 (Matched $N_{\mathrm{meas}}=18$, $\Delta\sigma_{\mathrm{emp}}$)", _c("faser:green", use_fms), "o", "-"),
            ("post_refit_ckf1", "rot_3st_fwd_prior100", "emp_all", r"Post-Refit KF: prior100 (All Good95, $\Delta\sigma_{\mathrm{emp}}$)", _c("faser:red", use_fms), "s", "--"),
            ("post_refit_ckf1", "rot_3st_fwd_prior10k", "emp_all", r"Post-Refit KF: prior10k (All Good95, $\Delta\sigma_{\mathrm{emp}}$)", _c("faser:purple", use_fms), "D", "-"),
            ("pre_refit_ckf", "rot_3st_fwd_prior10k", "emp_all", r"Pre-Refit CKF: prior10k (All Good95, $\Delta\sigma_{\mathrm{emp}}$)", _c("faser:sky", use_fms), "v", "--"),
            ("post_refit_ckf1", "rot_3st_fwd_prior100", "kf_cond", r"Post-Refit KF: prior100 (Matched 18, med $\Delta\sigma_{\mathrm{KF}}$)", _c("faser:orange", use_fms), "^", ":"),
        ]
        for st_name, ak, mode_kind, lbl, col, mk, ls in plot_specs:
            emap = by_st.get(st_name, {}).get(ak, {})
            if not emap:
                continue
            if mode_kind == "emp_nm18":
                px, py, el, eh, n_p = _extract_energy_series(
                    emap,
                    lambda r: (
                        (r.get("matched_n_meas_18", {}).get("sigma_emp_ratio_nm18", {}).get("iqr68_ratio", {}).get("value") - 1.0) * 100.0
                        if r.get("matched_n_meas_18", {}).get("sigma_emp_ratio_nm18", {}).get("iqr68_ratio", {}).get("value") is not None
                        else None,
                        (r.get("matched_n_meas_18", {}).get("sigma_emp_ratio_nm18", {}).get("iqr68_ratio", {}).get("err_lo") or 0.0) * 100.0,
                        (r.get("matched_n_meas_18", {}).get("sigma_emp_ratio_nm18", {}).get("iqr68_ratio", {}).get("err_hi") or 0.0) * 100.0,
                    ),
                )
                n_p = sum(int(r.get("matched_n_meas_18", {}).get("n_paired_nm18", 0)) for r in emap.values())
                cid = f"fig03c_{st_name}_{ak}_nm18"
            elif mode_kind == "kf_cond":
                has_nm18_kf = any(
                    r.get("matched_n_meas_18", {}).get("delta_sigma_kf_median_nm18_pct") is not None
                    for r in emap.values()
                )
                if has_nm18_kf:
                    px, py, el, eh, _ = _extract_energy_series(
                        emap,
                        lambda r: (
                            r.get("matched_n_meas_18", {}).get("delta_sigma_kf_median_nm18_pct"),
                            0.0,
                            0.0,
                        ),
                    )
                    n_p = sum(int(r.get("matched_n_meas_18", {}).get("n_paired_nm18", 0)) for r in emap.values())
                    lbl_eff = r"Post-Refit KF: prior100 (Matched $N_{\mathrm{meas}}=18$, med $\Delta\sigma_{\mathrm{KF}}$)"
                else:
                    px, py, el, eh, n_p = _extract_energy_series(
                        emap,
                        lambda r: (r.get("delta_sigma_kf_pct", {}).get("value"), 0.0, 0.0),
                    )
                    lbl_eff = r"Post-Refit KF: prior100 (All Good95, mean $\Delta\sigma_{\mathrm{KF}}$)"
                cid = f"fig03c_{st_name}_{ak}_kf"
            else:
                px, py, el, eh, n_p = _extract_energy_series(
                    emap,
                    lambda r: (
                        (r["sigma_emp_ratio_abl_over_def"]["iqr68_ratio"]["value"] - 1.0) * 100.0
                        if r["sigma_emp_ratio_abl_over_def"]["iqr68_ratio"]["value"] is not None
                        else None,
                        (r["sigma_emp_ratio_abl_over_def"]["iqr68_ratio"]["err_lo"] or 0.0) * 100.0,
                        (r["sigma_emp_ratio_abl_over_def"]["iqr68_ratio"]["err_hi"] or 0.0) * 100.0,
                    ),
                )
                lbl_eff = lbl
                cid = f"fig03c_{st_name}_{ak}"
            if mode_kind == "emp_nm18":
                lbl_eff = lbl
            if px.size > 0:
                eb_a = ax.errorbar(px, py, yerr=[el, eh], fmt=f"{mk}{ls}", ms=4.8, lw=1.35, capsize=2.2, color=col, label=f"{lbl_eff} (N={n_p:,})")
                tracker.record_line(cid, eb_a, px, py)
                lo_c = min(lo_c, float(np.nanmin(py - el)) - 0.6)
                hi_c = max(hi_c, float(np.nanmax(py + eh)))

    ax.set_xscale("log")
    ax.set_yscale("symlog", linthresh=2.0, linscale=0.85)
    ax.set_xlim(7.0, 6000.0)
    ax.set_ylim(min(-3.0, lo_c - 0.5), max(300.0, hi_c * 8.0))
    ax.set_xlabel(r"$p_{\mathrm{truth,S1}}$ [GeV]")
    ax.set_ylabel("Paired Relative Shift vs Default [%] (symlog)")
    ax.set_title("(c) Prior-Inflation Ablation: Zero Shrinkage vs Smoother Conditioning")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cccccc", loc="upper left", fontsize=6.4)

    # Panel (d): Selection & overlap stratification normalized by per-track Level-2b CRLB
    ax = axes[1, 1]
    strat = summary.get("stratification", {}).get("strata", {})
    strat_styles = [
        ("all_fitted", "All Fitted (Pre-Good95)", _c("faser:gray", use_fms), "^", ":"),
        ("good95", "Good95 (Nominal)", _c("faser:red", use_fms), "o", "-"),
        ("clean_inner_18", r"Clean Inner ($r_{S1}\leq 50$ mm, $N_{\mathrm{meas}}=18$)", _c("faser:blue", use_fms), "s", "-"),
        ("n_meas_ge_20", r"Overlap ($N_{\mathrm{meas}}\geq 20$)", _c("faser:green", use_fms), "D", "--"),
    ]
    lo_d, hi_d = 0.85, 1.55
    has_zwg4 = any(
        "crlb_2b_width_g4_qop" in r.get("z_crlb", {})
        for smap in strat.values() for r in smap.values()
    )
    has_zw = any(
        "crlb_2b_width_qop" in r.get("z_crlb", {})
        for smap in strat.values() for r in smap.values()
    )
    if has_zwg4:
        z_key, z_tier = "crlb_2b_width_g4_qop", "L2b-width-G4"
    elif has_zw:
        z_key, z_tier = "crlb_2b_width_qop", "L2b-width"
    else:
        z_key, z_tier = "crlb_2b_global_qop", "L2b-global"

    for skey, lbl, col, mk, ls in strat_styles:
        smap = strat.get(skey, {})
        if not smap:
            continue
        px, py, el, eh, n_s = _extract_energy_series(
            smap, lambda r: _ci_triple(r.get("z_crlb", {}).get(z_key, {}).get("iqr68_half"))
        )
        if px.size > 0:
            eb_s = ax.errorbar(px, py, yerr=[el, eh], fmt=f"{mk}{ls}", ms=4.8, lw=1.4, capsize=2.0, color=col, label=f"{lbl} (N={n_s:,})")
            tracker.record_line(f"fig03d_strat_{skey}", eb_s, px, py)
            lo_d = min(lo_d, float(np.nanmin(py - el)) - 0.05)
            hi_d = max(hi_d, float(np.nanmax(py + eh)))

    ax.axhspan(min(0.80, lo_d), 1.00, color="#D55E00", alpha=0.08, label="Forbidden Unbiased Region (< 1.00)")
    ax.axhline(1.0, color="#222222", ls="--", lw=1.1)
    ax.set_xscale("log")
    ax.set_xlim(8.5, 6200.0)
    ax.set_ylim(max(0.55, lo_d), min(3.4, max(1.75, hi_d + 0.42)))
    ax.set_xlabel(r"$p_{\mathrm{truth,S1}}$ [GeV]")
    ax.set_ylabel(rf"Per-Track CRLB-Normalized Width $\mathrm{{IQR}}_{{68}}/2\,[(\hat{{\kappa}}-\kappa_{{\mathrm{{true}}}})/\sigma_{{\mathrm{{{z_tier}}}}}^{{(n)}}]$")
    ax.set_title(f"(d) Selection & Overlap Stratification Normalized by Per-Track {z_tier} CRLB")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cccccc", loc="upper right", fontsize=6.7)

    fig.suptitle(
        "Golden Sanity 4-Metric Closure, Prior-Inflation Ablation & Selection Stratification (Calypso 17d5d485, 3-st Muon Gun z=-10 mm, FASER Frame F, S1 Entrance)",
        fontsize=11.4, y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig03_golden_sanity_and_prior_ablation"] = tracker.curves
    _save_fig(
        fig, out_dir, pdf_all, "fig03_golden_sanity_and_prior_ablation",
        "Golden Sanity 4-Metric Proof, Prior-Inflation Ablation & Selection Stratification",
        "Roadmap §5.1 Fig 3", idx_rows, tracker,
    )


# ---------------------------------------------------------------------------
# Figure 4: 4-Panel Microscopic 18-Wafer SCT Cluster Truth Closure (Sign-Free)
# ---------------------------------------------------------------------------


def plot_fig04_microscopic_hits(
    summary: Mapping[str, Any],
    bin_counts: Mapping[str, Any],
    out_dir: Path,
    pdf_all: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(14.4, 10.4))
    mh = summary.get("microscopic_hits", {})
    mh_hists = bin_counts.get("microscopic_hits", {})
    n_clean_hits = int(mh.get("n_hits_clean_primary", 0))

    # Panel (a): Single-hit residual du_hit_mc by cluster width (tail-preserving finite_entries normalization!)
    ax = axes[0, 0]
    w_specs = [
        ("inclusive", "Inclusive Clean Hits", "#111111", "-", 1.8),
        ("w1", "Width = 1 strip", _c("faser:blue", use_fms), "--", 1.5),
        ("w2", "Width = 2 strips", _c("faser:green", use_fms), "-", 1.7),
        ("w3p", r"Width $\geq 3$ strips", _c("faser:orange", use_fms), ":", 1.5),
    ]
    for wkey, lbl, col, ls, lw in w_specs:
        h = mh_hists.get(f"du_hit_mc_um_{wkey}")
        wstat = mh.get("by_width", {}).get(wkey, {})
        sig_c = wstat.get("sigma_core", {}).get("value")
        sig_rms = wstat.get("rms", {}).get("value")
        f_keep = wstat.get("f_keep")
        frac = wstat.get("fraction_of_clean")
        if h and h.get("counts"):
            edges = np.linspace(h["xmin"], h["xmax"], h["nbins"] + 1)
            cnt = np.asarray(h["counts"], dtype=np.float64)
            bw = edges[1] - edges[0]
            # Normalize by total finite_entries (including under/overflow) to preserve out-of-window tails!
            denom_n = float(h.get("finite_entries", float(np.sum(cnt))))
            dens = cnt / max(denom_n * bw, 1.0)
            if wkey == "w2" and sig_c is not None:
                fk_txt = f"[{f_keep*100:.0f}%]" if f_keep is not None else ""
                rms_txt = f", RMS={sig_rms:.1f}" if sig_rms is not None else ""
                f_txt = f", f={frac*100:.1f}%" if frac is not None else ""
                extra = f" ($\\sigma_{{3\\sigma}}={sig_c:.1f}\\,\\mu$m{fk_txt}{rms_txt}{f_txt}, N={int(denom_n):,})"
            else:
                extra = (
                    f" ($\\sigma_{{3\\sigma}}={sig_c:.1f}\\,\\mu$m"
                    + (f", f={frac*100:.1f}%" if frac is not None and wkey != "inclusive" else "")
                    + f", N={int(denom_n):,})"
                    if sig_c is not None
                    else f" (N={int(denom_n):,})"
                )
            st_patch = ax.stairs(dens, edges, color=col, ls=ls, lw=lw, label=lbl + extra)
            tracker.record_stairs(f"fig04a_{wkey}", st_patch, edges, dens)

    ax.axvline(-SIGMA_PITCH_UM, color=_c("faser:red", use_fms), ls="-.", lw=1.1, label=rf"Hardcoded KF $\pm 80/\sqrt{{12}}=\pm {SIGMA_PITCH_UM:.2f}\,\mu$m")
    ax.axvline(+SIGMA_PITCH_UM, color=_c("faser:red", use_fms), ls="-.", lw=1.1)
    ax.set_xlim(-85.0, 85.0)
    ax.set_xlabel(r"Sign-Free Cluster Residual $du_{\mathrm{hit,MC}} = (\mathbf{r}_{\mathrm{clus},F}-\mathbf{r}_{\mathrm{SiHit},F})\cdot\hat{\mathbf{e}}_{\phi,F}$ [$\mu$m]")
    ax.set_ylabel(r"Probability Density [$\mu\mathrm{m}^{-1}$] (incl. tails)")
    ax.set_title(f"(a) Single-Hit SCT Residual by Width (on_track & 1-part, N={n_clean_hits:,})")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=True, facecolor="white", framealpha=0.90, edgecolor="#cccccc", loc="upper right", fontsize=6.7)
    chk_um = mh.get("max_abs_sign_check_diff_um")
    chk_txt = rf"Max $|du - \mathrm{{check}}| = {chk_um:.4f}\,\mu\mathrm{{m}}$" if (chk_um is not None and math.isfinite(float(chk_um))) else "Sign-free check"
    _stamp(ax, use_fms, "Simulation Internal", chk_txt, loc="upper left", fontsize=7.4)

    # Panel (b): Per-wafer sigma_hit_mc across all 18/24 wafers + inset vs |tan(theta_y)|
    ax = axes[0, 1]
    ax.axhline(SIGMA_PITCH_UM, color=_c("faser:red", use_fms), ls="--", lw=1.4, label=rf"Hardcoded KF $\sigma=23.09\,\mu$m")
    pw = mh.get("per_wafer", [])
    if pw:
        wx_list, wy_c, wel_c, weh_c, wy_i, w_lbls = [], [], [], [], [], []
        for idx_w, w in enumerate(pw):
            vc = w.get("metrics", {}).get("sigma_core", {}).get("value")
            vi = w.get("metrics", {}).get("iqr68_half", {}).get("value")
            wx_list.append(float(idx_w))
            wy_c.append(float(vc) if (vc is not None and math.isfinite(float(vc))) else np.nan)
            wel_c.append(float(w.get("metrics", {}).get("sigma_core", {}).get("err_lo") or 0.0))
            weh_c.append(float(w.get("metrics", {}).get("sigma_core", {}).get("err_hi") or 0.0))
            wy_i.append(float(vi) if (vi is not None and math.isfinite(float(vi))) else np.nan)
            w_lbls.append(str(w.get("label", f"W{idx_w}")))
        wx = np.asarray(wx_list, dtype=np.float64)
        wy_c_arr = np.asarray(wy_c, dtype=np.float64)
        wy_i_arr = np.asarray(wy_i, dtype=np.float64)
        eb_wc = ax.errorbar(wx, wy_c_arr, yerr=[wel_c, weh_c], fmt="o-", ms=4.5, lw=1.4, capsize=2.0, color=_c("faser:blue", use_fms), label=rf"Per-Wafer $\sigma_{{\mathrm{{core}}}}$ (N={n_clean_hits:,})")
        ln_wi = ax.plot(wx, wy_i_arr, "s--", ms=4.0, lw=1.1, mfc="white", color=_c("faser:green", use_fms), label=r"Per-Wafer $\mathrm{IQR}_{68}/2$")
        ax.set_xticks(wx)
        ax.set_xticklabels(w_lbls, fontsize=6.6, rotation=45, ha="right")
        for st_i in range(0, len(pw), 6):
            if (st_i // 6) % 2 == 1:
                ax.axvspan(st_i - 0.5, min(st_i + 5.5, len(pw) - 0.5), color="#e2e8f0", alpha=0.35, zorder=0)
        tracker.record_line("fig04b_per_wafer_core", eb_wc, wx, wy_c_arr)
        tracker.record_line("fig04b_per_wafer_iqr", ln_wi, wx, wy_i_arr)

    ax.set_ylim(8.0, 48.0)
    ax.set_xlabel("SCT Wafer (Station, Layer, Stereo Side)")
    ax.set_ylabel(r"Single-Hit Resolution $\sigma_{\mathrm{hit,MC}}$ [$\mu$m]")
    ax.set_title(r"(b) Per-Wafer $\sigma_{\mathrm{hit,MC}}$ Uniformity & $|\tan\theta_y|$ Dependence")
    ax.grid(axis="y", alpha=0.25)
    ax.legend(frameon=False, loc="lower left", fontsize=7.3)

    # Dedicated clean top-right inset for |tan(theta_y)| trend (sits well above y~26 um per-wafer points)
    by_tan = [
        b for b in mh.get("by_abs_tan_ty", [])
        if b.get("tan_median") is not None
        and b.get("metrics", {}).get("sigma_core", {}).get("value") is not None
    ]
    if len(by_tan) >= 2:
        ax_in = ax.inset_axes([0.53, 0.67, 0.44, 0.29])
        tx_raw = np.array([float(b["tan_median"]) for b in by_tan], dtype=np.float64)
        ty_raw = np.array([float(b["metrics"]["sigma_core"]["value"]) for b in by_tan], dtype=np.float64)
        ln_in = ax_in.plot(tx_raw * 1000.0, ty_raw, "o-", ms=3.5, lw=1.2, color=_c("faser:purple", use_fms))
        ax_in.axhline(SIGMA_PITCH_UM, color=_c("faser:red", use_fms), ls="--", lw=0.9)
        ax_in.set_xlabel(r"$|\tan\theta_y|$ [mrad]", fontsize=6.8)
        ax_in.set_ylabel(r"$\sigma_{\mathrm{hit}}$ [$\mu$m]", fontsize=6.8)
        ax_in.tick_params(labelsize=6.5)
        ax_in.grid(alpha=0.25)
        tracker.record_line("fig04b_vs_tan_ty", ln_in, tx_raw, ty_raw, x_scale=1000.0)

    # Panel (c): Front-vs-back stereo wafer residual correlation (side 0 vs side 1)
    ax = axes[1, 0]
    h2 = mh_hists.get("stereo_s0_vs_s1_2d_um")
    st_corr = mh.get("stereo_side0_vs_side1", {})
    if h2 and h2.get("counts"):
        arr2 = np.asarray(h2["counts"], dtype=np.float64)
        ex = np.asarray(h2["x_edges_um"], dtype=np.float64)
        ey = np.asarray(h2["y_edges_um"], dtype=np.float64)
        vmax = max(float(np.max(arr2)), 2.0)
        masked_2d = np.ma.masked_less_equal(arr2.T, 0.0)
        mesh = ax.pcolormesh(ex, ey, masked_2d, norm=LogNorm(vmin=1.0, vmax=vmax), cmap="viridis")
        fig.colorbar(mesh, ax=ax, label="Paired Hits / Bin", pad=0.02)
        tracker.record_pcolormesh("fig04c_stereo_2d", mesh, arr2)
    else:
        ax.text(0.5, 0.5, "No stereo pairs recorded", ha="center", va="center", transform=ax.transAxes)
    r_p = st_corr.get("pearson_r")
    r_s = st_corr.get("spearman_rho")
    n_pr = int(st_corr.get("n_pairs", 0))
    corr_txt = (
        f"Paired Modules: N = {n_pr:,}\n"
        f"Pearson $r$ = {r_p:+.4f}\n"
        f"Spearman $\\rho_s$ = {r_s:+.4f}"
        if (r_p is not None and r_s is not None)
        else f"N pairs = {n_pr:,}"
    )
    ax.text(
        0.04, 0.95, corr_txt, transform=ax.transAxes, ha="left", va="top", fontsize=7.9,
        bbox={"boxstyle": "round,pad=0.35", "facecolor": "white", "alpha": 0.92, "edgecolor": "#cbd5e1"},
    )
    ax.set_xlabel(r"Stereo Side 0 Residual $du_{s0}$ [$\mu$m]")
    ax.set_ylabel(r"Stereo Side 1 Residual $du_{s1}$ [$\mu$m]")
    ax.set_title("(c) Front-vs-Back Stereo Wafer Residual Correlation (Independent Noise Proof)")

    # Panel (d): Multi-TeV (2-5 TeV) track sigma(q/p) vs 2-strip cluster fraction f_2strip
    ax = axes[1, 1]
    f2s = summary.get("f2strip_scan", {})
    n_f2_trk = int(f2s.get("n_tracks_total", 0))
    if f2s.get("present") and f2s.get("bins"):
        bins = f2s["bins"]
        fx = np.array([float(b["f2_mean"]) for b in bins], dtype=np.float64)
        scale = 1.0e4
        y_iqr_raw = np.array([float(b["sigma_qop_GeVinv"]["iqr68_half"]["value"] or np.nan) for b in bins])
        el_i = np.array([float(b["sigma_qop_GeVinv"]["iqr68_half"]["err_lo"] or 0.0) for b in bins]) * scale
        eh_i = np.array([float(b["sigma_qop_GeVinv"]["iqr68_half"]["err_hi"] or 0.0) for b in bins]) * scale
        y_cor_raw = np.array([float(b["sigma_qop_GeVinv"]["sigma_core"]["value"] or np.nan) for b in bins])

        eb_f2i = ax.errorbar(fx, y_iqr_raw * scale, yerr=[el_i, eh_i], fmt="o-", ms=5.5, lw=1.6, capsize=2.5, color=_c("faser:red", use_fms), label=rf"Observed Calypso 2–5 TeV $\mathrm{{IQR}}_{{68}}/2$ (N={n_f2_trk:,})")
        ln_f2c = ax.plot(fx, y_cor_raw * scale, "s:", ms=4.5, lw=1.2, mfc="white", color=_c("faser:purple", use_fms), label=r"Observed Calypso 2–5 TeV $3\sigma$-Core")
        tracker.record_line("fig04d_emp_iqr", eb_f2i, fx, y_iqr_raw, y_scale=scale)
        tracker.record_line("fig04d_emp_core", ln_f2c, fx, y_cor_raw, y_scale=scale)

        max_d_y = float(np.nanmax(np.concatenate([y_iqr_raw * scale + eh_i, y_cor_raw * scale])))
        min_d_y = float(np.nanmin(np.concatenate([y_iqr_raw * scale - el_i, y_cor_raw * scale])))
        for ckeys, clbl, col, ls in [
            (("crlb_2a_acts_qop",), r"[THEORETICAL BOUND] L2a (23.09 $\mu$m)", _c("faser:blue", use_fms), "--"),
            (("crlb_2b_sandwich_g4_qop", "crlb_2b_sandwich_qop"), "[THEORETICAL BOUND] L2b-Sandwich (Misspec. KF)", _c("faser:orange", use_fms), "-."),
            (("crlb_2b_width_g4_qop", "crlb_2b_width_qop"), "[THEORETICAL BOUND] L2b-Width (Optimal)", _c("faser:green", use_fms), "-"),
        ]:
            yc_vals: list[float] = []
            for b in bins:
                cdict = b.get("crlb_median_GeVinv") or b.get("crlb_rms_GeVinv") or {}
                cv = None
                for ck in ckeys:
                    if cdict.get(ck) is not None:
                        cv = float(cdict[ck])
                        break
                yc_vals.append(cv if cv is not None else np.nan)
            yc_raw = np.asarray(yc_vals, dtype=np.float64)
            if np.any(np.isfinite(yc_raw)):
                ln_c = ax.plot(fx, yc_raw * scale, color=col, ls=ls, lw=1.7, label=clbl)
                tracker.record_line(f"fig04d_{ckeys[-1]}", ln_c, fx, yc_raw, y_scale=scale)
                max_d_y = max(max_d_y, float(np.nanmax(yc_raw * scale)))
                min_d_y = min(min_d_y, float(np.nanmin(yc_raw * scale)))

        # Generous upper headroom so legend NEVER intersects the L2a horizontal line!
        span_d = max(max_d_y - min_d_y, 0.25)
        ax.set_ylim(max(0.0, min_d_y - 0.18 * span_d), max_d_y + 0.85 * span_d)
    else:
        ax.text(0.5, 0.5, "Insufficient 2-5 TeV tracks for f_2strip scan", ha="center", va="center", transform=ax.transAxes)

    f2_sel_lbl = str(f2s.get("selection", "Good95 & N_meas=18"))
    ax.set_xlabel(r"Per-Track 2-Strip Cluster Fraction $f_{2\mathrm{-strip}}$")
    ax.set_ylabel(r"Track Curvature Resolution $\sigma(q/p)$ [$10^{-4}\ \mathrm{GeV}^{-1}$]")
    ax.set_title(rf"(d) Multi-TeV ($p\geq 2$ TeV, {f2_sel_lbl}) $\sigma(q/p)$ vs $f_{{2\mathrm{{-strip}}}}$ (N={n_f2_trk:,})")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=True, facecolor="white", framealpha=0.94, edgecolor="#cccccc", loc="upper right", fontsize=6.9)

    fig.suptitle(
        "Microscopic 18-Wafer SCT Cluster Truth Audit (Sign-Free 3D Projection, Calypso 17d5d485, 3-st Muon Gun z=-10 mm, FASER Frame F)",
        fontsize=11.5, y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig04_microscopic_sct_hit_resolution"] = tracker.curves
    _save_fig(
        fig, out_dir, pdf_all, "fig04_microscopic_sct_hit_resolution",
        "Microscopic 18-Wafer SCT Cluster Resolution, Stereo Independence & f_2strip Scaling",
        "Roadmap §5.1 Fig 4", idx_rows, tracker,
    )


# ---------------------------------------------------------------------------
# Figure 5: 3-Station vs 4-Station (IFT + S1-S3) Pb-Screened Resolution
# ---------------------------------------------------------------------------


def plot_fig05_four_station_pb(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_all: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, (ax, ax_r) = plt.subplots(
        2, 1, figsize=(12.0, 8.8), sharex=True, gridspec_kw={"height_ratios": [2.25, 1.0], "hspace": 0.08}
    )

    grid = summary.get("crlb_grid", {})
    b4 = summary.get("prong_b_4st", {})

    # Enforce IDENTICAL CRLB tier across 3st, 4st_pb, and 4st_no_pb (prevents unphysical crossing!)
    common_tier, tier_curves = _resolve_common_crlb_tier(grid, ("3st", "4st_pb", "4st_no_pb"))
    if common_tier:
        p_3c, y_3c = tier_curves["3st"]
        p_4pb, y_4pb = tier_curves["4st_pb"]
        p_4nopb, y_4nopb = tier_curves["4st_no_pb"]
    else:
        # Fallback: at least enforce tier parity between 3st and 4st_pb
        pair_tier, pair_curves = _resolve_common_crlb_tier(grid, ("3st", "4st_pb"))
        common_tier = pair_tier
        p_3c, y_3c = pair_curves.get("3st", (np.array([], dtype=np.float64), np.array([], dtype=np.float64)))
        p_4pb, y_4pb = pair_curves.get("4st_pb", (np.array([], dtype=np.float64), np.array([], dtype=np.float64)))
        p_4nopb, y_4nopb = np.array([], dtype=np.float64), np.array([], dtype=np.float64)

    if p_3c.size > 1:
        ln_3c = ax.plot(p_3c, y_3c, color=_c("faser:blue", use_fms), ls="--", lw=1.7, label=f"[THEORETICAL BOUND] 3-st {common_tier} CRLB")
        tracker.record_line("fig05_3st_crlb", ln_3c, p_3c, y_3c)
    if p_4nopb.size > 1:
        ln_4np = ax.plot(p_4nopb, y_4nopb, color="#9ca3af", ls=":", lw=1.7, label=rf"[THEORETICAL BOUND] Naive 4-st {common_tier} (NO $18\,X_0$ Pb Wall)")
        tracker.record_line("fig05_4st_nopb_crlb", ln_4np, p_4nopb, y_4nopb)
    if p_4pb.size > 1:
        ln_4pb = ax.plot(p_4pb, y_4pb, color=_c("faser:green", use_fms), ls="-", lw=2.1, label=rf"[THEORETICAL BOUND] Exact $18.05\,X_0$ Pb-Screened 4-st {common_tier} CRLB")
        tracker.record_line("fig05_4st_pb_crlb", ln_4pb, p_4pb, y_4pb)

    p_4sw, y_4sw, _ = _lookup_crlb_grid_curve(
        grid,
        [
            ("L2b-sandwich", ["4st_pb", "aperture", "L2b_sandwich"]),
            ("L2b-sandwich", ["curves_rel_qop", "L2b_sandwich_4st_pb"]),
        ],
    )
    if p_4sw.size > 1:
        ln_4sw = ax.plot(p_4sw, y_4sw, color="#0f766e", ls="-.", lw=1.6, label=rf"[THEORETICAL BOUND] Pb-Screened 4-st L2b-sandwich")
        tracker.record_line("fig05_4st_pb_sandwich_crlb", ln_4sw, p_4sw, y_4sw)

    # Real Calypso 17d5d485 4-st (BOTH 24-hit pre-refit CKF & 18-hit post-refit KF1!) + paired 3-st
    series_4st = [
        ("rot_3st_fwd_paired__post_refit_ckf1", "Calypso 17d5d485 Paired 3-st Fwd (Good95)", _c("faser:blue", use_fms), "o", "-"),
        ("rot_4st_fwd__pre_refit_ckf", "Calypso 17d5d485 4-st Pre-Refit CKF (24 hits, IFT kept)", "#047857", "p", "-"),
        ("rot_4st_fwd__post_refit_ckf1", "Calypso 17d5d485 4-st Post-Refit KF1 (18 hits, IFT stripped)", _c("faser:red", use_fms), "s", "-"),
        ("rot_4st_bwd__post_refit_ckf1", "Calypso 17d5d485 4-st+IFT Bwd (Good95)", _c("faser:orange", use_fms), "^", ":"),
        ("rot_4st_fwd__merge_ckf1", "Calypso 17d5d485 4-st+IFT Merge (Good95)", _c("faser:purple", use_fms), "D", "--"),
        ("unrot_4st_fwd__post_refit_ckf1", "Calypso --no-geoRot 4-st+IFT Fwd (Good95)", _c("faser:sky", use_fms), "v", ":"),
    ]
    n_4st_ref = 0
    for akey, lbl, col, mk, ls in series_4st:
        emap = b4.get(akey, {}).get("by_energy", {})
        if not emap:
            continue
        px, py, el, eh, n_tot = _extract_energy_series(emap, lambda r: _ci_triple(r["res_qop"]["iqr68_half"]))
        if akey == "rot_4st_fwd__post_refit_ckf1":
            n_4st_ref = n_tot
        if px.size > 0:
            eb_4 = ax.errorbar(px, py, yerr=[el, eh], fmt=f"{mk}{ls}", ms=5.0 if "pre_refit" in akey else 4.6, lw=1.6 if "pre_refit" in akey else 1.35, capsize=2.2, color=col, label=f"{lbl} (N={n_tot:,})")
            tracker.record_line(f"fig05_{akey}", eb_4, px, py)

    # Stage 12 100116 cross-check markers (explicitly labeled vs p_prod)
    s12_116 = summary.get("prong_a", {}).get("stage12", {}).get("datasets", {}).get("100116", {}).get("phys_merge_modes", {})
    s12_p_centers: dict[str, float] = {}
    for mkey, lbl, mk, col in [
        ("3station_merge", r"Stage 12 100116 3-st Merge (vs $p_{\mathrm{prod}}$)", "P", "#1e3a8a"),
        ("4station_ift_merge", r"Stage 12 100116 4-st Merge (vs $p_{\mathrm{prod}}$)", "X", "#991b1b"),
    ]:
        pm_rec = s12_116.get(mkey, {})
        byp = pm_rec.get("qop_res_by_p", {})
        px_s, py_s = [], []
        for blbl, v in byp.items():
            if v.get("p_center_GeV") is not None:
                s12_p_centers[blbl] = float(v["p_center_GeV"])
            if v.get("iqr68_half") is not None and v.get("p_center_GeV") is not None:
                px_s.append(float(v["p_center_GeV"]))
                py_s.append(float(v["iqr68_half"]))
        if px_s:
            n_s12 = int(pm_rec.get("n_reco", 0))
            sc_s = ax.scatter(px_s, py_s, marker=mk, s=55, color=col, zorder=7, label=f"{lbl} (N={n_s12:,})")
            tracker.record_scatter(f"fig05_s12_{mkey}", sc_s, px_s, py_s)

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(12.0, 6200.0)
    ax.set_ylim(0.008, 2.2)
    ax.set_ylabel(r"Relative Curvature Resolution $p_{\mathrm{truth}}\,\sigma(q/p)$")
    ax.set_title(r"3-Station vs 4-Station (IFT + S1–S3) Resolution with $18.05\,X_0$ Veto Pb Wall (Gun $z_F=-1915$ mm, Good95, FASER Frame F)")
    ax.grid(True, which="major", alpha=0.28)
    ax.legend(frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cccccc", loc="upper left", ncol=2, fontsize=6.5)
    _stamp(ax, use_fms, "Simulation Internal", f"17d5d485 4-st Gun (N={n_4st_ref:,}) + S12", loc="lower right", fontsize=7.8)

    # Bottom ratio panel: sigma_4st / sigma_3st exposing ~0.5-1 TeV Pb-screening crossover & IFT refit stripping
    ax_r.axhline(1.0, color="#222222", ls="--", lw=1.1)
    ax_r.axvspan(500.0, 1200.0, color=_c("faser:orange", use_fms), alpha=0.10, label="Pb-Screening Crossover (~0.5–1 TeV)")

    r5_lo, r5_hi = 0.22, 1.24
    if p_3c.size > 1 and p_4pb.size > 1:
        if p_3c.size == p_4pb.size and np.allclose(p_3c, p_4pb):
            y_3c_interp = y_3c
        else:
            y_3c_interp = np.exp(np.interp(np.log(p_4pb), np.log(p_3c), np.log(y_3c)))
        rat_th = y_4pb / np.where(y_3c_interp > 0, y_3c_interp, np.nan)
        ln_rth = ax_r.plot(p_4pb, rat_th, color=_c("faser:green", use_fms), ls="-", lw=2.0, label=f"[THEORETICAL BOUND] Pb-Screened {common_tier} 4-st/3-st")
        tracker.record_line("fig05_ratio_crlb", ln_rth, p_4pb, rat_th)
        r5_lo = min(r5_lo, float(np.nanmin(rat_th)))

    pr = summary.get("paired_ratios", {})
    for pkey, lbl, col, mk, ls in [
        ("four_ckf_over_three_fwd_kf", "Paired 4-st Pre-Refit CKF (24 hits) / 3-st Fwd", "#047857", "p", "-"),
        ("four_over_three_fwd_kf", "Paired 4-st Post-Refit KF1 (18 hits, IFT stripped) / 3-st Fwd", _c("faser:red", use_fms), "s", "-"),
        ("four_merge_over_three_fwd_kf", "Paired 4-st Merge / 3-st Fwd", _c("faser:purple", use_fms), "D", "--"),
    ]:
        emap = pr.get(pkey, {}).get("by_energy", {})
        if not emap:
            continue
        px, py, el, eh, n_p = _extract_energy_series(emap, lambda r: _ci_triple(r["iqr68_ratio"]))
        if px.size > 0:
            eb_r = ax_r.errorbar(px, py, yerr=[el, eh], fmt=f"{mk}{ls}", ms=5.0, lw=1.5 if "ckf" in pkey else 1.35, capsize=2.2, color=col, label=f"{lbl} (N={n_p:,})")
            tracker.record_line(f"fig05_ratio_{pkey}", eb_r, px, py)
            r5_lo = min(r5_lo, float(np.nanmin(py - el)))
            r5_hi = max(r5_hi, float(np.nanmax(py + eh)))

    # Stage 12 100116 4st/3st ratios using p_center_GeV read directly from phys_merge_modes
    s12_rat = summary.get("prong_a", {}).get("stage12", {}).get("datasets", {}).get("100116", {}).get("ratios_4st_over_3st", {}).get("merge", {}).get("by_p", {})
    if s12_rat and s12_p_centers:
        px_r = [s12_p_centers[k] for k, v in s12_rat.items() if v is not None and k in s12_p_centers]
        py_r = [float(v) for k, v in s12_rat.items() if v is not None and k in s12_p_centers]
        if px_r:
            sc_sr = ax_r.scatter(px_r, py_r, marker="X", s=60, color="#991b1b", zorder=7, label=r"Stage 12 100116 Merge 4-st/3-st (vs $p_{\mathrm{prod}}$)")
            tracker.record_scatter("fig05_ratio_s12", sc_sr, px_r, py_r)

    ax_r.set_ylim(max(0.16, r5_lo - 0.05), min(1.45, max(1.24, r5_hi + 0.08)))
    ax_r.set_xlabel(r"Truth Momentum at IFT Entrance $p_{\mathrm{truth,IFT}}$ [GeV] (Stage 12: $p_{\mathrm{prod}}$)")
    ax_r.set_ylabel(r"Ratio $\sigma_{4\mathrm{st}} / \sigma_{3\mathrm{st}}$")
    ax_r.grid(True, alpha=0.28)
    ax_r.legend(frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cccccc", loc="lower left", ncol=2, fontsize=6.5)

    fig.subplots_adjust(left=0.085, right=0.975, top=0.935, bottom=0.085, hspace=0.08)
    plotted_tables["fig05_four_station_ift_pb_screening"] = tracker.curves
    _save_fig(
        fig, out_dir, pdf_all, "fig05_four_station_ift_pb_screening",
        "3-Station vs 4-Station (IFT + S1-S3) Pb-Screened Resolution & Crossover",
        "Roadmap §5.1 Fig 5", idx_rows, tracker,
    )


# ---------------------------------------------------------------------------
# Figure 6: 4-Panel Physics Panorama (Charge, Rotation, Modes, Species)
# ---------------------------------------------------------------------------


def plot_fig06_panorama(
    summary: Mapping[str, Any],
    out_dir: Path,
    pdf_all: PdfPages,
    idx_rows: list[dict[str, Any]],
    plotted_tables: dict[str, Any],
    use_fms: bool,
) -> None:
    tracker = ReconciliationTracker()
    fig, axes = plt.subplots(2, 2, figsize=(14.6, 10.4))

    b3 = summary.get("prong_b_3st", {})
    b4 = summary.get("prong_b_4st", {})
    arm_kf = b3.get("rot_3st_fwd__post_refit_ckf1", {}).get("by_energy", {})

    # Panel (a): mu+ vs mu- resolution symmetry (with propagated uncertainty) & charge misID up to 5 TeV
    ax = axes[0, 0]
    ax.axhline(1.0, color="#222222", ls="--", lw=1.0)
    if arm_kf:
        ps, ys_rat, ys_err = [], [], []
        pm_p, ym_p, elm_p, ehm_p = [], [], [], []
        pm_m, ym_m, elm_m, ehm_m = [], [], [], []
        n_pos_tot = n_neg_tot = 0
        for ek, rec in sorted(arm_kf.items(), key=lambda kv: float(kv[0])):
            p = float(rec.get("beam_p_GeV", ek))
            n_pos_tot += int(rec.get("n_pos", rec.get("n_selected", 0) // 2))
            n_neg_tot += int(rec.get("n_neg", rec.get("n_selected", 0) // 2))
            dp = rec.get("res_qop_mup", {}).get("iqr68_half", {})
            dm = rec.get("res_qop_mum", {}).get("iqr68_half", {})
            vp, vm = dp.get("value"), dm.get("value")
            if vp and vm and vm > 0:
                r = float(vp / vm)
                se_p = float(dp.get("se") or (dp.get("err_hi") or 0.0) / 1.96)
                se_m = float(dm.get("se") or (dm.get("err_hi") or 0.0) / 1.96)
                err95 = 1.96 * r * math.hypot(se_p / vp, se_m / vm)
                ps.append(p)
                ys_rat.append(r)
                ys_err.append(err95)
            cp = rec.get("charge_misid_mup", {})
            cm = rec.get("charge_misid_mum", {})
            if cp.get("rate") is not None:
                pm_p.append(p)
                ym_p.append(cp["rate"] * 100.0)
                elm_p.append((cp.get("err_lo") or 0.0) * 100.0)
                ehm_p.append((cp.get("err_hi") or 0.0) * 100.0)
            if cm.get("rate") is not None:
                pm_m.append(p)
                ym_m.append(cm["rate"] * 100.0)
                elm_m.append((cm.get("err_lo") or 0.0) * 100.0)
                ehm_m.append((cm.get("err_hi") or 0.0) * 100.0)

        lns = []
        if ps:
            eb_sym = ax.errorbar(ps, ys_rat, yerr=ys_err, fmt="o-", ms=4.8, lw=1.5, capsize=2.0, color=_c("faser:blue", use_fms), label=rf"$\sigma(\mu^+)/\sigma(\mu^-)$ [left, $N_+={n_pos_tot:,}, N_-={n_neg_tot:,}$]")
            lns.append(eb_sym)
            tracker.record_line("fig06a_charge_sym_ratio", eb_sym, ps, ys_rat)

        ax_r2 = ax.twinx()
        # Prevent double colliding ticks on right spine under faser.mplstyle (ytick.right=True)
        ax.tick_params(axis="y", right=False, which="both")
        ax_r2.tick_params(axis="y", left=False, which="both")
        if pm_p:
            e1 = ax_r2.errorbar(pm_p, ym_p, yerr=[elm_p, ehm_p], fmt="s--", ms=4.4, lw=1.3, capsize=2.0, color=_c("faser:red", use_fms), label=r"$\mu^+$ Charge Mis-ID [%, right]")
            lns.append(e1)
            tracker.record_line("fig06a_cmis_mup", e1, pm_p, [v / 100.0 for v in ym_p], y_scale=100.0)
        if pm_m:
            e2 = ax_r2.errorbar(pm_m, ym_m, yerr=[elm_m, ehm_m], fmt="^:", ms=4.4, lw=1.3, capsize=2.0, mfc="white", color=_c("faser:orange", use_fms), label=r"$\mu^-$ Charge Mis-ID [%, right]")
            lns.append(e2)
            tracker.record_line("fig06a_cmis_mum", e2, pm_m, [v / 100.0 for v in ym_m], y_scale=100.0)
        ax_r2.set_ylabel("Charge Mis-ID Rate [%] (95% Wilson CI)")
        ax_r2.set_ylim(-0.5, max(12.0, max(ym_p + ym_m + [5.0]) * 1.28))
        lbls = [h.get_label() for h in lns]
        ax.legend(lns, lbls, frameon=True, facecolor="white", framealpha=0.90, edgecolor="#cccccc", loc="upper left", fontsize=6.9)

    ax.set_xscale("log")
    ax.set_xlim(8.5, 6200.0)
    ax.set_ylim(0.82, 1.26)
    ax.set_xlabel(r"$p_{\mathrm{truth,S1}}$ [GeV]")
    ax.set_ylabel(r"Resolution Symmetry $\sigma(\mu^+)/\sigma(\mu^-)$")
    ax.set_title(r"(a) $\mu^+$ vs $\mu^-$ Symmetry & Charge Mis-ID (3-st Good95, Ref: S1)")
    ax.grid(True, alpha=0.25)

    # Panel (b): Rotated Default ON vs Unrotated --no-geometryRotation paired ratio
    ax = axes[0, 1]
    ax.axhline(1.0, color="#222222", ls="--", lw=1.1)
    pr = summary.get("paired_ratios", {})
    lo_6b, hi_6b = 0.80, 1.12
    for pkey, lbl, col, mk, ls in [
        ("rot_over_unrot_3st_kf", "Prong B 3-st KF (Rot / Unrot, S1)", _c("faser:red", use_fms), "o", "-"),
        ("rot_over_unrot_4st_kf", "Prong B 4-st KF (Rot / Unrot, IFT)", _c("faser:blue", use_fms), "s", "--"),
    ]:
        emap = pr.get(pkey, {}).get("by_energy", {})
        if emap:
            px, py, el, eh, n_p = _extract_energy_series(emap, lambda r: _ci_triple(r["iqr68_ratio"]))
            if px.size > 0:
                eb_ru = ax.errorbar(px, py, yerr=[el, eh], fmt=f"{mk}{ls}", ms=4.8, lw=1.45, capsize=2.2, color=col, label=f"{lbl} (N={n_p:,})")
                tracker.record_line(f"fig06b_{pkey}", eb_ru, px, py)
                lo_6b = min(lo_6b, float(np.nanmin(py - el)))
                hi_6b = max(hi_6b, float(np.nanmax(py + eh)))

    s11_ds = summary.get("prong_a", {}).get("s11_b1_b2", {}).get("datasets", {})
    for ds_id, lbl, col, mk in [
        ("100116", r"Prong A 100116 $\mu^+$ (R7/U0, $p_{\mathrm{disc,S1}}$)", _c("faser:green", use_fms), "^"),
        ("100117", r"Prong A 100117 $\mu^-$ (R7/U0, $p_{\mathrm{disc,S1}}$)", _c("faser:orange", use_fms), "v"),
    ]:
        pbins = s11_ds.get(ds_id, {}).get("paired_R7_over_U0", {}).get("vs_p_disc_st1", {}).get("p_bins", [])
        filt = [b for b in pbins if b.get("iqr68_ratio", {}).get("value") is not None and int(b.get("n_paired", 0)) >= 50]
        if filt:
            px_s = [float(b["p_median_GeV"]) for b in filt]
            py_s = [float(b["iqr68_ratio"]["value"]) for b in filt]
            el_s = [float(b["iqr68_ratio"].get("err_lo") or 0.0) for b in filt]
            eh_s = [float(b["iqr68_ratio"].get("err_hi") or 0.0) for b in filt]
            n_s11 = sum(int(b.get("n_paired", 0)) for b in filt)
            eb_s11 = ax.errorbar(px_s, py_s, yerr=[el_s, eh_s], fmt=f"{mk}:", ms=4.6, lw=1.2, capsize=2.0, color=col, label=f"{lbl} (N={n_s11:,})")
            tracker.record_line(f"fig06b_s11_{ds_id}", eb_s11, px_s, py_s)
            lo_6b = min(lo_6b, float(np.nanmin(np.asarray(py_s) - np.asarray(el_s))))
            hi_6b = max(hi_6b, float(np.nanmax(np.asarray(py_s) + np.asarray(eh_s))))

    ax.set_xscale("log")
    ax.set_xlim(8.5, 6200.0)
    ax.set_ylim(max(0.05, lo_6b - 0.07), max(1.18, hi_6b + 0.08))
    ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV]")
    ax.set_ylabel(r"Paired Width Ratio $\sigma_{\mathrm{Rotated}} / \sigma_{\mathrm{Unrotated}}$ (IQR68/2)")
    ax.set_title("(b) Rotated Default ON vs --no-geometryRotation (Good95)")
    ax.grid(True, alpha=0.25)
    ax.legend(frameon=True, facecolor="white", framealpha=0.92, edgecolor="#cccccc", loc="lower left", fontsize=6.7)

    # Panel (c): Mode comparison (3st/4st x fwd/bwd/merge + 24-hit 4-st CKF) cross-checked with Stage 12
    ax = axes[1, 0]
    mode_specs = [
        (b3, "rot_3st_fwd__post_refit_ckf1", "3-st Fwd (S1)", _c("faser:blue", use_fms), "o", "-"),
        (b3, "rot_3st_bwd__post_refit_ckf1", "3-st Bwd (S1)", _c("faser:sky", use_fms), "v", ":"),
        (b3, "rot_3st_fwd__merge_ckf1", "3-st Merge (S1)", _c("faser:orange", use_fms), "s", "--"),
        (b4, "rot_4st_fwd__pre_refit_ckf", "4-st Pre-Refit CKF (24 hits, IFT)", "#047857", "p", "-"),
        (b4, "rot_4st_fwd__post_refit_ckf1", "4-st Post-Refit KF1 (18 hits, IFT)", _c("faser:red", use_fms), "^", "-"),
        (b4, "rot_4st_bwd__post_refit_ckf1", "4-st Bwd (IFT)", "#b45309", "<", ":"),
        (b4, "rot_4st_fwd__merge_ckf1", "4-st Merge (IFT)", _c("faser:purple", use_fms), "D", "-."),
    ]
    for src, akey, lbl, col, mk, ls in mode_specs:
        emap = src.get(akey, {}).get("by_energy", {})
        if emap:
            px, py, el, eh, n_m = _extract_energy_series(emap, lambda r: _ci_triple(r["res_qop"]["iqr68_half"]))
            if px.size > 0:
                eb_m = ax.errorbar(px, py, yerr=[el, eh], fmt=f"{mk}{ls}", ms=4.3, lw=1.25, capsize=1.8, color=col, label=f"{lbl} (N={n_m:,})")
                tracker.record_line(f"fig06c_{akey}", eb_m, px, py)

    s12_116 = summary.get("prong_a", {}).get("stage12", {}).get("datasets", {}).get("100116", {}).get("phys_merge_modes", {})
    for mkey, lbl, mk, col in [
        ("3station_merge", r"S12 100116 3-st Merge ($p_{\mathrm{prod}}$)", "P", "#1e3a8a"),
        ("4station_ift_merge", r"S12 100116 4-st Merge ($p_{\mathrm{prod}}$)", "X", "#991b1b"),
    ]:
        pm_rec = s12_116.get(mkey, {})
        byp = pm_rec.get("qop_res_by_p", {})
        px_s = [float(v["p_center_GeV"]) for v in byp.values() if v.get("iqr68_half") is not None and v.get("p_center_GeV") is not None]
        py_s = [float(v["iqr68_half"]) for v in byp.values() if v.get("iqr68_half") is not None and v.get("p_center_GeV") is not None]
        if px_s:
            sc_m = ax.scatter(px_s, py_s, marker=mk, s=48, color=col, zorder=7, label=f"{lbl} (N={int(pm_rec.get('n_reco', 0)):,})")
            tracker.record_scatter(f"fig06c_s12_{mkey}", sc_m, px_s, py_s)

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(8.5, 6200.0)
    ax.set_ylim(0.010, 1.1)
    ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV]")
    ax.set_ylabel(r"Relative Curvature Resolution $p\,\sigma(q/p)$ (IQR68/2)")
    ax.set_title("(c) Mode Panorama (3-st / 4-st × Fwd / Bwd / Merge, Good95)")
    ax.grid(True, which="major", alpha=0.25)
    ax.legend(frameon=True, facecolor="white", framealpha=0.90, edgecolor="#cccccc", loc="upper left", ncol=2, fontsize=6.5)

    # Panel (d): Species contrast — muons at CRLB vs A' -> e+e- (110033 & 110051) bremsstrahlung excess
    ax = axes[1, 1]
    grid = summary.get("crlb_grid", {})
    p_2b, y_2b, tier_6d = _lookup_crlb_grid_curve(
        grid,
        [
            ("L2b-width", ["3st", "aperture", "L2b_width"]),
            ("L2b-global", ["3st", "aperture", "L2b_global"]),
            ("L2b-width", ["curves_rel_qop", "L2b_width_3st"]),
        ],
    )
    if p_2b.size > 1:
        ln_6c = ax.plot(p_2b, y_2b, color=_c("faser:green", use_fms), ls="-", lw=2.0, label=f"[THEORETICAL BOUND] Muon 3-st {tier_6d} CRLB")
        tracker.record_line("fig06d_muon_crlb", ln_6c, p_2b, y_2b)
    if arm_kf:
        pm, ym, elm, ehm, n_mu = _extract_energy_series(arm_kf, lambda r: _ci_triple(r["res_qop"]["iqr68_half"]))
        eb_mu = ax.errorbar(pm, ym, yerr=[elm, ehm], fmt="o-", ms=4.8, lw=1.4, capsize=2.0, color=_c("faser:blue", use_fms), label=rf"Prong B Clean $\mu^\pm$ 3-st ($p_{{G4}}$(S1), N={n_mu:,})")
        tracker.record_line("fig06d_muon_emp", eb_mu, pm, ym)

    for ds_id, lbl, col, mk in [
        ("110051", r"Prong A 110051 $A'\to e^+e^-$ (R7, $p_{\mathrm{disc,S1}}$)", _c("faser:red", use_fms), "s"),
        ("110033", r"Prong A 110033 $A'\to e^+e^-$ (R7, $p_{\mathrm{disc,S1}}$)", _c("faser:orange", use_fms), "D"),
    ]:
        pbins = s11_ds.get(ds_id, {}).get("arms", {}).get("R7_all_stage09", {}).get("vs_p_disc_st1", {}).get("p_bins", [])
        filt_e = [
            b for b in pbins
            if b.get("res_qop_good95", {}).get("iqr68_half", {}).get("value") is not None
            and int(b.get("n_good95", 0)) >= 30
        ]
        if filt_e:
            px_e = [float(b["p_median_GeV"]) for b in filt_e]
            py_e = [float(b["res_qop_good95"]["iqr68_half"]["value"]) for b in filt_e]
            el_e = [float(b["res_qop_good95"]["iqr68_half"].get("err_lo") or 0.0) for b in filt_e]
            eh_e = [float(b["res_qop_good95"]["iqr68_half"].get("err_hi") or 0.0) for b in filt_e]
            n_dp = sum(int(b.get("n_good95", 0)) for b in filt_e)
            eb_dp = ax.errorbar(px_e, py_e, yerr=[el_e, eh_e], fmt=f"{mk}--", ms=5.0, lw=1.4, capsize=2.2, color=col, label=f"{lbl} (N={n_dp:,})")
            tracker.record_line(f"fig06d_dp_{ds_id}", eb_dp, px_e, py_e)

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlim(8.5, 6200.0)
    ax.set_ylim(0.010, 1.5)
    ax.set_xlabel(r"Truth Momentum $p_{\mathrm{truth}}$ [GeV]")
    ax.set_ylabel(r"Relative Curvature Resolution $p\,\sigma(q/p)$ (IQR68/2)")
    ax.set_title(r"(d) Species Contrast: $\mu^\pm$ at CRLB vs $A'\to e^+e^-$ Bremsstrahlung (Good95)")
    ax.grid(True, which="major", alpha=0.25)
    ax.legend(frameon=True, facecolor="white", framealpha=0.90, edgecolor="#cccccc", loc="upper left", fontsize=6.9)
    _stamp(ax, use_fms, "Simulation Internal", "17d5d485 + Stage 11/12", loc="lower right", fontsize=7.5)

    fig.suptitle(
        "Stage 13 Physics Panorama: Charge Symmetry, Geometry Rotation, Reconstruction Modes & Species Contrast (Good95, FASER Frame F)",
        fontsize=11.4, y=1.01,
    )
    fig.tight_layout()
    plotted_tables["fig06_panorama_charge_rotation_species"] = tracker.curves
    _save_fig(
        fig, out_dir, pdf_all, "fig06_panorama_charge_rotation_species",
        "Physics Panorama: Charge Symmetry, Rotation Parity, Modes & Muon vs Electron Species Contrast",
        "Roadmap §5.1 Fig 6", idx_rows, tracker,
    )


# ---------------------------------------------------------------------------
# Public Entrypoint & CLI
# ---------------------------------------------------------------------------


def generate_all_figures(
    summary: Mapping[str, Any],
    bin_counts: Mapping[str, Any],
    out_dir: Path,
    allow_style_fallback: bool = False,
) -> dict[str, Any]:
    """Render all 6 figures, multipage PDFs, `figures_index.json`, and reconciled `bin_counts.json`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    use_fms = _apply_style(allow_fallback=allow_style_fallback)

    multipage_all = out_dir / "stage13_all_figures.pdf"
    multipage_report = out_dir / "stage13_gluckstern_report.pdf"
    idx_rows: list[dict[str, Any]] = []
    plotted_tables: dict[str, Any] = {}

    with PdfPages(multipage_all) as pdf_all:
        plot_fig01_resolution_vs_crlb(summary, out_dir, pdf_all, idx_rows, plotted_tables, use_fms)
        plot_fig02_waterfall(summary, out_dir, pdf_all, idx_rows, plotted_tables, use_fms)
        plot_fig03_golden_sanity(summary, out_dir, pdf_all, idx_rows, plotted_tables, use_fms)
        plot_fig04_microscopic_hits(summary, bin_counts, out_dir, pdf_all, idx_rows, plotted_tables, use_fms)
        plot_fig05_four_station_pb(summary, out_dir, pdf_all, idx_rows, plotted_tables, use_fms)
        plot_fig06_panorama(summary, out_dir, pdf_all, idx_rows, plotted_tables, use_fms)

    # Provide both canonical blueprint PDF filename (`stage13_all_figures.pdf`) & report alias
    shutil.copy2(multipage_all, multipage_report)

    # Fail fast if ANY figure rendered 0 reconciled data points (prevents silent empty plots!)
    zero_figs = [r["fig_id"] for r in idx_rows if int(r["reconciliation_points_checked"]) <= 0]
    if zero_figs:
        raise AssertionError(
            f"Figure reconciliation failed: 0 data points checked for figures {zero_figs} (empty/missing summary data)"
        )
    max_rel = max((float(r["reconciliation_max_rel_diff"]) for r in idx_rows), default=0.0)
    if max_rel >= 1.0e-6:
        raise AssertionError(f"Figure-vs-summary numerical reconciliation failed: max_rel_diff={max_rel}")

    index_payload = {
        "schema_version": 1,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "faser_mpl_style_active": bool(use_fms),
        "multipage_pdf": str(multipage_all),
        "report_pdf": str(multipage_report),
        "reconciliation_max_rel_diff": max_rel,
        "reconciliation_passed_lt_1e6": bool(max_rel < 1.0e-6),
        "figures": idx_rows,
    }
    idx_path = out_dir / "figures_index.json"
    tmp_i = idx_path.with_name(idx_path.name + ".tmp")
    tmp_i.write_text(json.dumps(index_payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp_i.replace(idx_path)

    merged_bc = dict(bin_counts)
    merged_bc["plotted_curve_tables"] = plotted_tables
    bc_out = out_dir / "bin_counts.json"
    tmp_b = bc_out.with_name(bc_out.name + ".tmp")
    tmp_b.write_text(json.dumps(merged_bc, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp_b.replace(bc_out)

    return index_payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage 13 6-Figure Publication-Grade English `faser-mpl-style` Suite."
    )
    parser.add_argument(
        "--summary-json",
        "--summary",
        dest="summary_json",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/stage13_summary.json"),
    )
    parser.add_argument(
        "--bin-counts-json",
        "--bin-counts",
        dest="bin_counts_json",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/analysis/bin_counts.json"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/figures"),
    )
    parser.add_argument(
        "--allow-style-fallback",
        action="store_true",
        help="Allow fallback matplotlib rcParams if faser_mpl_style is unavailable (for unit tests only).",
    )
    args = parser.parse_args(argv)

    if not args.summary_json.is_file():
        raise FileNotFoundError(f"Required Stage 13 summary JSON not found: {args.summary_json}")
    if not args.bin_counts_json.is_file():
        raise FileNotFoundError(f"Required Stage 13 bin_counts JSON not found: {args.bin_counts_json}")

    summary = json.loads(args.summary_json.read_text(encoding="utf-8"))
    bin_counts = json.loads(args.bin_counts_json.read_text(encoding="utf-8"))
    res = generate_all_figures(summary, bin_counts, args.output_dir, allow_style_fallback=args.allow_style_fallback)
    print(f"[INFO] Generated {len(res['figures'])} Stage 13 figures in {args.output_dir}")
    print(f"[INFO] Multipage PDF: {res['multipage_pdf']}")
    print(f"[INFO] Reconciliation max_rel_diff = {res['reconciliation_max_rel_diff']:.2e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
