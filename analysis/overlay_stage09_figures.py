#!/usr/bin/env python3
"""Stage 09 Phase 5 Full-Scale 4-Version Two-Track Overlay Figure Suite (s09_ov_fig01 - s09_ov_fig20).

Generates 20 publication-grade English figures comparing:
  1. Baseline-May30 (Pawan June 9 talk, OverlaidNTPs_bug)
  2. Baseline-Jul8  (Unrotated 3-station baseline, OverlaidNTPs)
  3. Stage08-PreFix (218813c2 default, sigma_phi = 3.3e-2 rad)
  4. Stage09-Tuned  (Rebuilt fix/latest-seed-momentum-for-sazhang, principled sigma_phi)

Across all 322 common-baseline matched bin-pairs (6,339,599 events x 4 = 25.36M entries)
plus 3-way 20,000-event 110038 A' signal comparison.

When `--seed-figures-dir` (containing s09_seed_fig01..06 PDFs) is provided, also assembles
the unified 26-page English vector PDF `stage09_seed_sigma_and_overlay_report.pdf`.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.gridspec import GridSpec, GridSpecFromSubplotSpec
from matplotlib.patches import Circle
from matplotlib.ticker import AutoMinorLocator, MultipleLocator
import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from analysis.overlay_figures import (
    _bin_eff_stats,
    _paired_delta_pp,
    _ratio_stats,
    get_signal_curve,
    merge_pdfs,
    slice_1d_range,
    to_float_array,
    to_int_array,
)
from analysis.overlay_plot_style import (
    COLORS,
    DIAG_PALETTE,
    SIGNAL_LABEL,
    add_figure_banners,
    apply_style,
    choose_delta_ylim,
    choose_eff_ylim,
    choose_ratio_ylim,
    combine_legend,
    configure_efficiency_axis,
    configure_ratio_axis,
    draw_signal_overlay,
    format_count_compact,
    format_faser_header,
    make_single_ratio_figure,
    make_two_column_ratio_figure,
    plot_binned_errorbar,
    save_figure_outputs,
)


# ---------------------------------------------------------------------------
# Stage 09 version metadata & provenance
# ---------------------------------------------------------------------------
S09_VERSION_LABELS: Dict[str, str] = {
    "stage09_tuned": "Stage 09 Tuned GeoRotation (d0143aff, 100/290 μrad)",
    "stage08_prefix": "Stage 08 Pre-Fix GeoRotation (218813c2, 33 mrad)",
    "baseline_jul8": "Baseline-Jul8 (Unrotated, 811b81b8)",
    "baseline_may30": "Baseline-May30 (June 9 Slides, 54a9026b)",
}

S09_METRIC_FOOTNOTE = (
    "Metric: eff_pawan_c2R (longTracks == 2, chi2/nDoF <= 25, R0,R1 < 95 mm) | "
    "Frame: FASER [mm, MeV] | Cond: OFLCOND-FASER-05 (TI12MC04 / FASERNU-04)"
)


def _s09_scope_line(summary: Dict[str, Any], primary_ver: str = "stage09_tuned", extra: str = "") -> str:
    gs = summary.get("global_summary", {}).get(primary_ver, {})
    n_data = int(gs.get("All3Data", {}).get("n_events", 0))
    n_mc = int(gs.get("10004X", {}).get("n_events", 0))
    n_pairs = int((summary.get("provenance", {}).get("matched_bin_pairs") or {}).get("total", 322))
    parts = [
        S09_VERSION_LABELS.get(primary_ver, primary_ver),
        f"All3Data: {format_count_compact(n_data)} evts",
        f"10004X MC: {format_count_compact(n_mc)} evts",
        f"{n_pairs} matched pairs",
    ]
    if extra:
        parts.append(extra)
    return "  |  ".join(parts)


# ---------------------------------------------------------------------------
# Suite A (s09_ov_fig01 - s09_ov_fig08): Stage 09 Tuned Pawan Slides 7-13, 16
# ---------------------------------------------------------------------------
def _draw_suite_a_panel(
    ax_top: Axes,
    ax_bot: Axes,
    summary: Dict[str, Any],
    signal_data: Optional[Dict[str, Any]],
    version: str,
    curve_key: str,
    xlabel: str,
    xlim: Tuple[float, float],
    legend_loc: str = "lower right",
    panel_tag: str = "",
) -> Dict[str, Any]:
    mc_c = summary["curves"][version]["10004X"][curve_key]["eff_pawan_c2R"]
    da_c = summary["curves"][version]["All3Data"][curve_key]["eff_pawan_c2R"]
    ra_c = summary["mc_data_ratios"][version][curve_key]["eff_pawan_c2R"]

    edges_m, eff_m, yerr_m, mask_m = _bin_eff_stats(mc_c)
    edges_d, eff_d, yerr_d, mask_d = _bin_eff_stats(da_c)
    edges_r, rat, yerr_r, mask_r = _ratio_stats(ra_c)

    n_bins = len(edges_m) - 1
    ms = 4.0 if n_bins <= 60 else (3.1 if n_bins <= 120 else 2.5)
    ew = 0.95 if n_bins <= 60 else 0.78

    ylim = choose_eff_ylim([(eff_m, mask_m), (eff_d, mask_d)], default=(0.80, 1.00), min_floor=0.60)
    configure_efficiency_axis(ax_top, xlim=xlim, ylim=ylim, has_right_twin=(signal_data is not None))
    format_faser_header(ax_top, subtitle="Stage 09 Tuned Efficiency", right_text=panel_tag, fontsize=9.6, right_fontsize=8.0)

    extra_handles = []
    sig_c = get_signal_curve(signal_data, curve_key, source="master_dev")
    if sig_c is not None:
        _, h_sig = draw_signal_overlay(
            ax_top, to_float_array(sig_c["edges"]), to_float_array(sig_c["norm"]),
            label=SIGNAL_LABEL, color=COLORS["signal"],
        )
        extra_handles.append(h_sig)

    plot_binned_errorbar(
        ax_top, edges_m, eff_m, yerr_m, mask=mask_m,
        label="Muon MC Overlay (10004X)", color=COLORS["mc"], marker="o",
        markersize=ms, elinewidth=ew, zorder=6,
    )
    plot_binned_errorbar(
        ax_top, edges_d, eff_d, yerr_d, mask=mask_d,
        label="Data Overlay (All3Data)", color=COLORS["data"], marker="o",
        markersize=ms, elinewidth=ew, zorder=5,
    )
    combine_legend(ax_top, extra_handles=extra_handles, loc=legend_loc, fontsize=8.0)

    r_lo, r_hi, r_maj, r_min = choose_ratio_ylim([(rat, yerr_r, mask_r)], default=(0.95, 1.05))
    configure_ratio_axis(
        ax_bot, xlim=xlim, xlabel=xlabel, ylabel="MC / Data",
        ylim=(r_lo, r_hi), ref_value=1.0, major_ytick=r_maj, minor_ytick=r_min,
    )
    plot_binned_errorbar(
        ax_bot, edges_r, rat, yerr_r, mask=mask_r,
        label="", color=COLORS["ratio"], marker="o",
        markersize=max(2.2, ms - 0.4), elinewidth=ew, zorder=5,
    )
    return {
        "curve_key": curve_key,
        "mc_in_range": int(np.sum(to_int_array(mc_c["den"]))),
        "data_in_range": int(np.sum(to_int_array(da_c["den"]))),
        "ylim": list(ylim),
    }


def _make_s09_suite_a_pair(
    summary, signal_data, out_dir, version, fig_id, stem, title, pawan_ref, left_spec, right_spec
) -> Dict[str, Any]:
    apply_style()
    fig, cols = make_two_column_ratio_figure()
    sl = _draw_suite_a_panel(cols[0][0], cols[0][1], summary, signal_data, version, *left_spec)
    sr = _draw_suite_a_panel(cols[1][0], cols[1][1], summary, signal_data, version, *right_spec)
    add_figure_banners(
        fig,
        title=f"{fig_id.upper()}: {title}",
        scope_line=_s09_scope_line(summary, version),
        footer_line=f"{S09_METRIC_FOOTNOTE} | Ref: Pawan {pawan_ref} (A' unit corrected to 100 MeV)",
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, stem)
    gs = summary["global_summary"][version]
    return {
        "fig_id": fig_id, "suite": "S09-Overlay-A", "title": title, "pawan_ref": pawan_ref,
        "png": str(png_path), "pdf": str(pdf_path),
        "stats": {"version": version, "data_global_eff": gs["All3Data"]["eff_pawan_c2R"]["eff"], "mc_global_eff": gs["10004X"]["eff_pawan_c2R"]["eff"], "left": sl, "right": sr},
    }


def make_ov_fig01(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_a_pair(
        summary, signal_data, out_dir, version,
        "s09_ov_fig01", "s09_ov_fig01_dR1_efficiency",
        "Stage 09 Tuned Overlay Efficiency vs Station 3 Radial Separation (Delta R1)", "Slide 7",
        ("dR1_wide", r"Track Separation ($\Delta R_1$) [mm]", (0.0, 100.0), "lower right", "[0, 100] mm, 0.5 mm"),
        ("dR1_zoom", r"Track Separation ($\Delta R_1$) [mm]", (0.0, 20.0), "lower right", "[0, 20] mm, 0.5 mm"),
    )


def make_ov_fig02(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_a_pair(
        summary, signal_data, out_dir, version,
        "s09_ov_fig02", "s09_ov_fig02_dR0_efficiency",
        "Stage 09 Tuned Overlay Efficiency vs Station 1 Radial Separation (Delta R0)", "Slide 8",
        ("dR0_wide", r"Track Separation ($\Delta R_0$) [mm]", (0.0, 100.0), "lower right", "[0, 100] mm, 0.5 mm"),
        ("dR0_zoom", r"Track Separation ($\Delta R_0$) [mm]", (0.0, 20.0), "lower right", "[0, 20] mm, 0.5 mm"),
    )


def make_ov_fig03(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_a_pair(
        summary, signal_data, out_dir, version,
        "s09_ov_fig03", "s09_ov_fig03_abs_dY0_efficiency",
        "Stage 09 Tuned Overlay Efficiency vs Station 1 Vertical Separation (|Delta Y0|)", "Slide 9",
        ("abs_dY0_wide", r"Track Separation ($|\Delta Y_0|$) [mm]", (0.0, 100.0), "lower right", "[0, 100] mm, 1.0 mm"),
        ("abs_dY0_zoom", r"Track Separation ($|\Delta Y_0|$) [mm]", (0.0, 20.0), "lower left", "[0, 20] mm, 0.5 mm"),
    )


def make_ov_fig04(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_a_pair(
        summary, signal_data, out_dir, version,
        "s09_ov_fig04", "s09_ov_fig04_abs_dY1_efficiency",
        "Stage 09 Tuned Overlay Efficiency vs Station 3 Vertical Separation (|Delta Y1|)", "Slide 10",
        ("abs_dY1_wide", r"Track Separation ($|\Delta Y_1|$) [mm]", (0.0, 100.0), "lower right", "[0, 100] mm, 1.0 mm"),
        ("abs_dY1_zoom", r"Track Separation ($|\Delta Y_1|$) [mm]", (0.0, 20.0), "lower right", "[0, 20] mm, 0.5 mm"),
    )


def make_ov_fig05(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_a_pair(
        summary, signal_data, out_dir, version,
        "s09_ov_fig05", "s09_ov_fig05_dX0_efficiency",
        "Stage 09 Tuned Overlay Efficiency vs Station 1 Horizontal Separation (|Delta X0|, Delta X0)", "Slide 11",
        ("abs_dX0_wide", r"Track Separation ($|\Delta X_0|$) [mm]", (0.0, 100.0), "lower left", "[0, 100] mm, 1.0 mm"),
        ("dX0_signed", r"Track Separation ($\Delta X_0 = x_0^+ - x_0^-$) [mm]", (-100.0, 100.0), "lower right", "[-100, 100] mm, 1.0 mm"),
    )


def make_ov_fig06(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_a_pair(
        summary, signal_data, out_dir, version,
        "s09_ov_fig06", "s09_ov_fig06_dX1_efficiency",
        "Stage 09 Tuned Overlay Efficiency vs Station 3 Horizontal Separation (|Delta X1|, Delta X1)", "Slide 12",
        ("abs_dX1_wide", r"Track Separation ($|\Delta X_1|$) [mm]", (0.0, 100.0), "lower left", "[0, 100] mm, 1.0 mm"),
        ("dX1_signed", r"Track Separation ($\Delta X_1 = x_1^+ - x_1^-$) [mm]", (-100.0, 100.0), "lower right", "[-100, 100] mm, 1.0 mm"),
    )


def make_ov_fig07(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_a_pair(
        summary, signal_data, out_dir, version,
        "s09_ov_fig07", "s09_ov_fig07_signed_dY_efficiency",
        "Stage 09 Tuned Overlay Efficiency vs Signed Vertical Separation (Delta Y1, Delta Y0)", "Slide 13",
        ("dY1_signed", r"Track Separation ($\Delta Y_1 = y_1^+ - y_1^-$) [mm]", (-100.0, 100.0), "lower right", "St.3 [-100, 100] mm"),
        ("dY0_signed", r"Track Separation ($\Delta Y_0 = y_0^+ - y_0^-$) [mm]", (-100.0, 100.0), "lower right", "St.1 [-100, 100] mm"),
    )


def make_ov_fig08(summary, signal_data, out_dir, version, **_):
    apply_style()
    fig, (ax_top, ax_bot) = make_single_ratio_figure(figsize=(9.6, 6.4), left=0.10, right=0.95)
    mom = summary["momentum"][version]
    mc_p, da_p = mom["10004X"]["track_pz0"], mom["All3Data"]["track_pz0"]
    rat_p = summary["momentum"]["mc_data_pz0_ratio"][version]

    edges = to_float_array(mc_p["edges"])
    mc_n, da_n = to_float_array(mc_p["norm"]), to_float_array(da_p["norm"])
    r_val, r_err = to_float_array(rat_p["ratio"]), to_float_array(rat_p["err"])

    ax_top.fill_between(edges[:-1], 0.0, mc_n, step="post", color=COLORS["mc"], alpha=0.28, zorder=2)
    ax_top.step(edges, np.concatenate([mc_n, mc_n[-1:]]), where="post", color=COLORS["mc"], lw=1.25,
                label=f"Muon MC Overlay ({format_count_compact(mc_p['total_tracks'])} tracks)", zorder=4)
    ax_top.fill_between(edges[:-1], 0.0, da_n, step="post", color=COLORS["data"], alpha=0.28, zorder=3)
    ax_top.step(edges, np.concatenate([da_n, da_n[-1:]]), where="post", color=COLORS["data"], lw=1.25,
                label=f"Data Overlay ({format_count_compact(da_p['total_tracks'])} tracks)", zorder=5)

    ax_top.set_xscale("log")
    ax_top.set_xlim(1.0, 2.0e7)
    ax_top.set_ylim(0.0, max(0.08, float(np.nanmax(np.concatenate([mc_n, da_n]))) * 1.18))
    ax_top.set_ylabel("Normalized Tracks / Bin (Unit Area)")
    ax_top.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_top.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_top, subtitle="Stage 09 Reconstructed Track Pz0", right_text="100 log10 bins [1, 2e7] MeV")
    combine_legend(ax_top, loc="upper left", fontsize=8.6)

    valid_r = np.isfinite(r_val) & (r_val > 0.0) & (to_int_array(da_p["counts"]) >= 5)
    rmax = float(np.nanpercentile(r_val[valid_r], 99)) if np.any(valid_r) else 9.0
    ax_bot.set_xscale("log")
    ax_bot.set_xlim(1.0, 2.0e7)
    ax_bot.set_ylim(-0.5, max(9.0, float(np.ceil(min(rmax * 1.15, 16.0)))))
    ax_bot.set_xlabel(r"Reconstructed Track $p_{z,0}$ [MeV]")
    ax_bot.set_ylabel("MC / Data")
    ax_bot.yaxis.set_major_locator(MultipleLocator(2.0))
    ax_bot.axhline(1.0, color=COLORS["ref_line"], ls="--", lw=0.9)
    ax_bot.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_bot.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.55, alpha=0.55)
    c_log = np.sqrt(edges[:-1] * edges[1:])
    ax_bot.errorbar(c_log[valid_r], r_val[valid_r], yerr=np.where(np.isfinite(r_err[valid_r]), r_err[valid_r], 0.0),
                    fmt="o", color=COLORS["ratio"], ms=3.0, elinewidth=0.8, capsize=0.0, zorder=5)

    add_figure_banners(
        fig,
        title="S09_OV_FIG08: Stage 09 Tuned Reconstructed Track Momentum Spectrum (Track Pz0)",
        scope_line=_s09_scope_line(summary, version),
        footer_line="All reco long tracks | Frame: FASER [MeV] | Cond: OFLCOND-FASER-05 (TI12MC04) | Ref: Pawan Slide 16",
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_ov_fig08_track_pz0_spectrum")
    return {
        "fig_id": "s09_ov_fig08", "suite": "S09-Overlay-A", "title": "Stage 09 Tuned Track Pz0 Spectrum", "pawan_ref": "Slide 16",
        "png": str(png_path), "pdf": str(pdf_path),
        "stats": {"mc_total_tracks": int(mc_p["total_tracks"]), "data_total_tracks": int(da_p["total_tracks"])},
    }


# ---------------------------------------------------------------------------
# Suite B (s09_ov_fig09 - s09_ov_fig15): 3-Way Paired Comparison
# (Baseline-Jul8 vs Stage08-PreFix vs Stage09-Tuned)
# ---------------------------------------------------------------------------
def _draw_3way_comparison_column(
    ax_top: Axes,
    ax_delta: Axes,
    summary: Dict[str, Any],
    signal_data: Optional[Dict[str, Any]],
    curve_key: str,
    xlabel: str,
    xlim: Tuple[float, float],
    panel_tag: str = "",
    legend_loc: str = "lower right",
    ax_ratio: Optional[Axes] = None,
    slice_range: Optional[Tuple[float, float]] = None,
    shade_crater: bool = False,
) -> Dict[str, Any]:
    """Draw 3-way (Baseline-Jul8 vs Stage08-PreFix vs Stage09-Tuned) efficiency + paired McNemar delta."""
    v_s09, v_s08, v_j8 = "stage09_tuned", "stage08_prefix", "baseline_jul8"
    p_s09_j8 = "stage09_tuned_minus_baseline_jul8"
    p_s08_j8 = "stage08_prefix_minus_baseline_jul8"

    def _ext(ver: str, ds: str):
        e, v, ye, m = _bin_eff_stats(summary["curves"][ver][ds][curve_key]["eff_pawan_c2R"])
        if slice_range is not None:
            e, [v, ye0, ye1, mf] = slice_1d_range(e, [v, ye[0], ye[1], m.astype(float)], *slice_range)
            ye, m = np.vstack([ye0, ye1]), mf > 0.5
        return e, v, ye, m

    e9m, v9m, ye9m, m9m = _ext(v_s09, "10004X")
    e9d, v9d, ye9d, m9d = _ext(v_s09, "All3Data")
    e8m, v8m, _, m8m = _ext(v_s08, "10004X")
    e8d, v8d, _, m8d = _ext(v_s08, "All3Data")
    e0m, v0m, ye0m, m0m = _ext(v_j8, "10004X")
    e0d, v0d, ye0d, m0d = _ext(v_j8, "All3Data")

    n_bins = len(e9m) - 1
    ms = 3.7 if n_bins <= 60 else (2.8 if n_bins <= 120 else 2.2)
    ew = 0.85 if n_bins <= 60 else 0.70

    ylim = choose_eff_ylim([(v9m, m9m), (v9d, m9d), (v8m, m8m), (v8d, m8d), (v0m, m0m), (v0d, m0d)], default=(0.80, 1.00), min_floor=0.60)
    configure_efficiency_axis(ax_top, xlim=xlim, ylim=ylim, has_right_twin=(signal_data is not None))
    format_faser_header(ax_top, subtitle="Jul8 vs Stage08 vs Stage09", right_text=panel_tag, fontsize=9.5, right_fontsize=7.8)

    if shade_crater:
        ax_top.axvspan(12.5, 18.5, color="#f8d7da", alpha=0.28, zorder=0)
        ax_delta.axvspan(12.5, 18.5, color="#f8d7da", alpha=0.28, zorder=0)

    extra_handles = []
    sig_c = get_signal_curve(signal_data, curve_key, source="master_dev")
    if sig_c is not None:
        se, sn = to_float_array(sig_c["edges"]), to_float_array(sig_c["norm"])
        if slice_range is not None:
            se, [sn] = slice_1d_range(se, [sn], *slice_range)
        _, h_sig = draw_signal_overlay(ax_top, se, sn, label=SIGNAL_LABEL, color=COLORS["signal"])
        extra_handles.append(h_sig)

    # Stage 08 Pre-Fix as thin dashed lines (shows crater/trough clearly without obscuring Stage 09 markers!)
    c8 = 0.5 * (e8m[:-1] + e8m[1:])
    ax_top.plot(c8[m8m], v8m[m8m], "--", color="#e07a7a", lw=1.05, alpha=0.85, label="Stage08 Pre-Fix MC (33 mrad)", zorder=3)
    ax_top.plot(c8[m8d], v8d[m8d], "--", color="#6ea0e6", lw=1.05, alpha=0.85, label="Stage08 Pre-Fix Data (33 mrad)", zorder=3)

    # Baseline-Jul8 open triangles
    plot_binned_errorbar(ax_top, e0m, v0m, ye0m, mask=m0m, label="Baseline-Jul8 MC", color=COLORS["mc_base"], marker="^", markerfacecolor="white", markersize=ms + 0.2, elinewidth=ew, alpha=0.82, zorder=4)
    plot_binned_errorbar(ax_top, e0d, v0d, ye0d, mask=m0d, label="Baseline-Jul8 Data", color=COLORS["data_base"], marker="^", markerfacecolor="white", markersize=ms + 0.2, elinewidth=ew, alpha=0.82, zorder=4)

    # Stage 09 Tuned solid circles
    plot_binned_errorbar(ax_top, e9m, v9m, ye9m, mask=m9m, label="Stage09 Tuned MC", color=COLORS["mc"], marker="o", markersize=ms, elinewidth=ew, zorder=6)
    plot_binned_errorbar(ax_top, e9d, v9d, ye9d, mask=m9d, label="Stage09 Tuned Data", color=COLORS["data"], marker="o", markersize=ms, elinewidth=ew, zorder=5)
    combine_legend(ax_top, extra_handles=extra_handles, loc=legend_loc, fontsize=7.0, ncol=1)

    # Middle panel: Paired McNemar Delta vs Baseline-Jul8 (Stage09 bold markers + Stage08 thin dashed!)
    def _pext(pkey: str, ds: str):
        e, d, de, m = _paired_delta_pp(summary["paired_curves"][pkey][ds][curve_key]["eff_pawan_c2R"])
        if slice_range is not None:
            e, [d, de, mf] = slice_1d_range(e, [d, de, m.astype(float)], *slice_range)
            m = mf > 0.5
        return e, d, de, m

    ep9m, d9m, de9m, mp9m = _pext(p_s09_j8, "10004X")
    ep9d, d9d, de9d, mp9d = _pext(p_s09_j8, "All3Data")
    ep8m, d8m, de8m, mp8m = _pext(p_s08_j8, "10004X")
    ep8d, d8d, de8d, mp8d = _pext(p_s08_j8, "All3Data")

    d_lo, d_hi, d_maj, d_min = choose_delta_ylim(
        [(d9m, mp9m), (d9d, mp9d), (d8m, mp8m), (d8d, mp8d)],
        min_half_span=1.5, max_half_span=35.0, err_arrays=[de9m, de9d, de8m, de8d],
    )
    pad = 0.09 * (d_hi - d_lo)
    configure_ratio_axis(
        ax_delta, xlim=xlim, xlabel="" if ax_ratio is not None else xlabel,
        ylabel=r"$\Delta\varepsilon$ vs Jul8 [pp]", ylim=(d_lo - pad, d_hi + pad),
        ref_value=0.0, major_ytick=d_maj, minor_ytick=d_min,
    )
    cp8 = 0.5 * (ep8m[:-1] + ep8m[1:])
    ax_delta.plot(cp8[mp8m], d8m[mp8m], "--", color="#e07a7a", lw=1.0, alpha=0.85, label="S08 MC", zorder=3)
    ax_delta.plot(cp8[mp8d], d8d[mp8d], "--", color="#6ea0e6", lw=1.0, alpha=0.85, label="S08 Data", zorder=3)
    plot_binned_errorbar(ax_delta, ep9m, d9m, de9m, mask=mp9m, label="S09 MC", color=COLORS["mc"], marker="o", markersize=max(2.1, ms - 0.5), elinewidth=ew, zorder=6)
    plot_binned_errorbar(ax_delta, ep9d, d9d, de9d, mask=mp9d, label="S09 Data", color=COLORS["data"], marker="s", markersize=max(2.0, ms - 0.6), elinewidth=ew, zorder=5)
    combine_legend(ax_delta, loc="lower right" if not shade_crater else "upper right", ncol=4, fontsize=6.5)

    if ax_ratio is not None:
        e_r9, r9, yer9, mr9 = _ratio_stats(summary["mc_data_ratios"][v_s09][curve_key]["eff_pawan_c2R"])
        e_r8, r8, yer8, mr8 = _ratio_stats(summary["mc_data_ratios"][v_s08][curve_key]["eff_pawan_c2R"])
        e_r0, r0, yer0, mr0 = _ratio_stats(summary["mc_data_ratios"][v_j8][curve_key]["eff_pawan_c2R"])
        if slice_range is not None:
            e_r9, [r9, y0, y1, mf] = slice_1d_range(e_r9, [r9, yer9[0], yer9[1], mr9.astype(float)], *slice_range); yer9, mr9 = np.vstack([y0, y1]), mf > 0.5
            e_r8, [r8, y0, y1, mf] = slice_1d_range(e_r8, [r8, yer8[0], yer8[1], mr8.astype(float)], *slice_range); yer8, mr8 = np.vstack([y0, y1]), mf > 0.5
            e_r0, [r0, y0, y1, mf] = slice_1d_range(e_r0, [r0, yer0[0], yer0[1], mr0.astype(float)], *slice_range); yer0, mr0 = np.vstack([y0, y1]), mf > 0.5
        rlo, rhi, rmaj, rmin = choose_ratio_ylim([(r9, yer9, mr9), (r0, yer0, mr0)], default=(0.95, 1.05))
        configure_ratio_axis(ax_ratio, xlim=xlim, xlabel=xlabel, ylabel="MC / Data", ylim=(rlo, rhi), ref_value=1.0, major_ytick=rmaj, minor_ytick=rmin)
        cr8 = 0.5 * (e_r8[:-1] + e_r8[1:])
        ax_ratio.plot(cr8[mr8], r8[mr8], "--", color="#999999", lw=1.0, label="Stage08", zorder=3)
        plot_binned_errorbar(ax_ratio, e_r0, r0, yer0, mask=mr0, label="Jul8", color="#555555", marker="^", markerfacecolor="white", markersize=max(2.2, ms - 0.3), elinewidth=ew, alpha=0.85, zorder=4)
        plot_binned_errorbar(ax_ratio, e_r9, r9, yer9, mask=mr9, label="Stage09", color=COLORS["ratio"], marker="o", markersize=max(2.1, ms - 0.4), elinewidth=ew, zorder=6)
        combine_legend(ax_ratio, loc="lower right", ncol=3, fontsize=6.9)

    return {
        "curve_key": curve_key,
        "s09_vs_jul8_mc_pp": [float(np.nanmin(d9m[mp9m])), float(np.nanmax(d9m[mp9m]))] if np.any(mp9m) else None,
        "s09_vs_jul8_data_pp": [float(np.nanmin(d9d[mp9d])), float(np.nanmax(d9d[mp9d]))] if np.any(mp9d) else None,
    }


def make_ov_fig09(summary, signal_data, out_dir, version, **_):
    apply_style()
    fig, cols = make_two_column_ratio_figure(figsize=(14.6, 7.6), height_ratios=(3.2, 1.2, 1.08), top=0.87, bottom=0.095, wspace=0.34, hspace=0.09)
    sl = _draw_3way_comparison_column(cols[0][0], cols[0][1], summary, signal_data, "dR1_wide", r"Track Separation ($\Delta R_1$) [mm]", (0.0, 100.0), "[0, 100] mm, 0.5 mm", "lower right", ax_ratio=cols[0][2])
    sr = _draw_3way_comparison_column(cols[1][0], cols[1][1], summary, signal_data, "dR1_zoom", r"Track Separation ($\Delta R_1$) [mm]", (0.0, 20.0), "[0, 20] mm, 0.5 mm", "lower right", ax_ratio=cols[1][2])
    pd9 = summary["paired_global_deltas"]["stage09_tuned_minus_baseline_jul8"]
    da, mc = pd9["All3Data"]["global"]["eff_pawan_c2R"], pd9["10004X"]["global"]["eff_pawan_c2R"]
    extra = f"Global Δε (S09-Jul8): Data {da['delta']*100:+.3f}±{da['delta_err']*100:.3f} pp, MC {mc['delta']*100:+.3f}±{mc['delta_err']*100:.3f} pp"
    add_figure_banners(
        fig,
        title="S09_OV_FIG09: 3-Way Comparison — Baseline-Jul8 vs Stage08-PreFix vs Stage09-Tuned (Delta R1)",
        scope_line=_s09_scope_line(summary, "stage09_tuned", extra=extra),
        footer_line=f"{S09_METRIC_FOOTNOTE} | Paired McNemar errors | Ref: Pawan Slide 14",
        footer_fontsize=7.2,
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_ov_fig09_cmp_dR1_3way")
    return {"fig_id": "s09_ov_fig09", "suite": "S09-Overlay-B", "title": "3-Way Comparison: Delta R1", "pawan_ref": "Slide 14", "png": str(png_path), "pdf": str(pdf_path), "stats": {"left": sl, "right": sr}}


def _make_s09_suite_b_pair(summary, signal_data, out_dir, fig_id, stem, title, pawan_ref, left_kw, right_kw) -> Dict[str, Any]:
    apply_style()
    fig, cols = make_two_column_ratio_figure(figsize=(14.6, 6.4), height_ratios=(3.0, 1.25), hspace=0.085)
    sl = _draw_3way_comparison_column(cols[0][0], cols[0][1], summary, signal_data, **left_kw)
    sr = _draw_3way_comparison_column(cols[1][0], cols[1][1], summary, signal_data, **right_kw)
    add_figure_banners(
        fig,
        title=f"{fig_id.upper()}: {title}",
        scope_line=_s09_scope_line(summary, "stage09_tuned"),
        footer_line=f"{S09_METRIC_FOOTNOTE} | 3-way paired McNemar delta vs Baseline-Jul8 | Ref: Pawan {pawan_ref}",
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, stem)
    return {"fig_id": fig_id, "suite": "S09-Overlay-B", "title": title, "pawan_ref": pawan_ref, "png": str(png_path), "pdf": str(pdf_path), "stats": {"left": sl, "right": sr}}


def make_ov_fig10(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_b_pair(
        summary, signal_data, out_dir, "s09_ov_fig10", "s09_ov_fig10_cmp_dR0_3way",
        "3-Way Comparison: Station 1 Radial Separation (Delta R0)", "Slide 8 cmp",
        dict(curve_key="dR0_wide", xlabel=r"Track Separation ($\Delta R_0$) [mm]", xlim=(0.0, 100.0), panel_tag="[0, 100] mm", legend_loc="lower right"),
        dict(curve_key="dR0_zoom", xlabel=r"Track Separation ($\Delta R_0$) [mm]", xlim=(0.0, 20.0), panel_tag="[0, 20] mm", legend_loc="lower left", shade_crater=True),
    )


def make_ov_fig11(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_b_pair(
        summary, signal_data, out_dir, "s09_ov_fig11", "s09_ov_fig11_cmp_abs_dX_3way",
        "3-Way Comparison: Horizontal Separation (|Delta X0|, |Delta X1|)", "Slides 11-12 cmp",
        dict(curve_key="abs_dX0_wide", xlabel=r"Track Separation ($|\Delta X_0|$) [mm]", xlim=(0.0, 100.0), panel_tag="St.1 [0, 100] mm", legend_loc="lower left"),
        dict(curve_key="abs_dX1_wide", xlabel=r"Track Separation ($|\Delta X_1|$) [mm]", xlim=(0.0, 100.0), panel_tag="St.3 [0, 100] mm", legend_loc="lower left"),
    )


def make_ov_fig12(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_b_pair(
        summary, signal_data, out_dir, "s09_ov_fig12", "s09_ov_fig12_cmp_abs_dY_3way",
        "3-Way Comparison: Vertical Separation (|Delta Y0| Crater Eliminated, |Delta Y1|)", "Slides 9-10 cmp",
        dict(curve_key="abs_dY0_wide", xlabel=r"Track Separation ($|\Delta Y_0|$) [mm]", xlim=(0.0, 100.0), panel_tag="St.1 [0, 100] mm", legend_loc="lower right", shade_crater=True),
        dict(curve_key="abs_dY1_wide", xlabel=r"Track Separation ($|\Delta Y_1|$) [mm]", xlim=(0.0, 100.0), panel_tag="St.3 [0, 100] mm", legend_loc="lower right"),
    )


def make_ov_fig13(summary, signal_data, out_dir, version, **_):
    return _make_s09_suite_b_pair(
        summary, signal_data, out_dir, "s09_ov_fig13", "s09_ov_fig13_cmp_signed_dY1_3way",
        "3-Way Comparison: Signed Station 3 Vertical Separation (Delta Y1)", "Slide 13 cmp",
        dict(curve_key="dY1_signed", xlabel=r"Track Separation ($\Delta Y_1 = y_1^+ - y_1^-$) [mm]", xlim=(-20.0, 20.0), slice_range=(-20.0, 20.0), panel_tag="Zoom [-20, +20] mm", legend_loc="lower right"),
        dict(curve_key="dY1_signed", xlabel=r"Track Separation ($\Delta Y_1 = y_1^+ - y_1^-$) [mm]", xlim=(-100.0, 100.0), panel_tag="Wide [-100, +100] mm", legend_loc="lower right"),
    )


def make_ov_fig14(summary, signal_data, out_dir, version, **_):
    apply_style()
    fig = plt.figure(figsize=(14.6, 6.3))
    outer = GridSpec(1, 2, figure=fig, left=0.065, right=0.96, top=0.855, bottom=0.115, wspace=0.26)
    inner_l = GridSpecFromSubplotSpec(2, 1, subplot_spec=outer[0, 0], height_ratios=(2.8, 1.15), hspace=0.07)
    ax_tl = fig.add_subplot(inner_l[0, 0])
    ax_bl = fig.add_subplot(inner_l[1, 0], sharex=ax_tl)
    plt.setp(ax_tl.get_xticklabels(), visible=False)
    ax_r = fig.add_subplot(outer[0, 1])

    mom = summary["momentum"]
    v9, v8, v0 = "stage09_tuned", "stage08_prefix", "baseline_jul8"
    edges = to_float_array(mom[v9]["10004X"]["track_pz0"]["edges"])
    c_log = np.sqrt(edges[:-1] * edges[1:])

    for ver, ls, tag in [(v9, "-", "Stage09"), (v8, ":", "Stage08"), (v0, "--", "Jul8")]:
        for ds, col, dtag in [("10004X", COLORS["mc"], "MC"), ("All3Data", COLORS["data"], "Data")]:
            y = to_float_array(mom[ver][ds]["track_pz0"]["norm"])
            ax_tl.step(edges, np.concatenate([y, y[-1:]]), where="post", color=col, ls=ls, lw=1.4 if ls == "-" else 1.05, label=f"{tag} {dtag}")

    ax_tl.set_xscale("log"); ax_tl.set_xlim(1.0, 2.0e7); ax_tl.set_ylim(0.0, 0.095)
    ax_tl.set_ylabel("Normalized Tracks / Bin")
    ax_tl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_tl.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.6)
    format_faser_header(ax_tl, subtitle="3-Way Track Pz0 Spectrum", right_text="Jul8 vs S08 vs S09")
    combine_legend(ax_tl, loc="upper left", ncol=2, fontsize=7.4)

    for ds, col, mk, dtag in [("10004X", COLORS["mc"], "o", "MC"), ("All3Data", COLORS["data"], "s", "Data")]:
        y9 = to_float_array(mom[v9][ds]["track_pz0"]["norm"])
        y0 = to_float_array(mom[v0][ds]["track_pz0"]["norm"])
        c0 = to_int_array(mom[v0][ds]["track_pz0"]["counts"])
        ok = (y0 > 0) & (c0 >= 25)
        ax_bl.plot(c_log[ok], y9[ok] / y0[ok], mk + "-", color=col, ms=2.4, lw=0.9, label=f"S09/Jul8 {dtag}")
    ax_bl.set_xscale("log"); ax_bl.set_xlim(1.0, 2.0e7); ax_bl.set_ylim(0.65, 1.55)
    ax_bl.set_xlabel(r"Reconstructed Track $p_{z,0}$ [MeV]"); ax_bl.set_ylabel("S09 / Jul8")
    ax_bl.yaxis.set_major_locator(MultipleLocator(0.20)); ax_bl.axhline(1.0, color=COLORS["ref_line"], ls="--", lw=0.9)
    ax_bl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_bl.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.55, alpha=0.55)
    combine_legend(ax_bl, loc="lower left", ncol=2, fontsize=7.4)

    res_stats = {}
    for ver, ls, tag in [(v9, "-", "S09"), (v8, ":", "S08"), (v0, "--", "Jul8")]:
        for ds, col, dtag in [("10004X", COLORS["mc"], "MC"), ("All3Data", COLORS["data"], "Data")]:
            h = mom[ver][ds]["pz0_rel_res"]
            re, rn = to_float_array(h["edges"]), to_float_array(h["norm"])
            safe = np.where(rn > 0, rn, 1e-7)
            ax_r.step(re, np.concatenate([safe, safe[-1:]]), where="post", color=col, ls=ls, lw=1.35 if ls == "-" else 1.0,
                      label=f"{tag} {dtag} (med={h.get('median', 0):+.4f}, IQR68={h.get('iqr68', 0):.4f})")
            res_stats[f"{ver}_{ds}"] = {"median": float(h.get("median", 0.0)), "iqr68": float(h.get("iqr68", 0.0))}

    ax_r.set_xlim(-0.5, 0.5); ax_r.set_yscale("log"); ax_r.set_ylim(2e-5, 1.0)
    ax_r.set_xlabel(r"Matched Relative Residual $(p_{z,0}^{\mathrm{reco}} / p_{z,0}^{\mathrm{og}} - 1)$")
    ax_r.set_ylabel("Normalized Matched Tracks / Bin")
    ax_r.axvline(0.0, color=COLORS["ref_line"], ls="--", lw=0.85)
    ax_r.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_r.grid(axis="y", which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.6)
    format_faser_header(ax_r, subtitle="3-Way Matched Momentum Residual", right_text="[-0.5, +0.5]")
    combine_legend(ax_r, loc="upper right", fontsize=7.1)

    add_figure_banners(
        fig,
        title="S09_OV_FIG14: 3-Way Track Momentum Spectrum & Matched Residual (Jul8 vs Stage08 vs Stage09)",
        scope_line=_s09_scope_line(summary, v9),
        footer_line=f"Matched tracks < 5 mm at St.1 & St.3 | {S09_METRIC_FOOTNOTE} | Ref: Pawan Slide 16 cmp",
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_ov_fig14_cmp_momentum_and_residual")
    return {"fig_id": "s09_ov_fig14", "suite": "S09-Overlay-B", "title": "3-Way Momentum & Residual", "pawan_ref": "Slide 16 cmp", "png": str(png_path), "pdf": str(pdf_path), "stats": res_stats}


def make_ov_fig15(summary, signal_data, out_dir, version, **_):
    apply_style()
    fig = plt.figure(figsize=(15.4, 6.6))
    gs = GridSpec(1, 3, figure=fig, width_ratios=(1.65, 1.0, 1.0), left=0.11, right=0.975, top=0.845, bottom=0.125, wspace=0.30)
    ax_f, ax_hd, ax_hm = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1]), fig.add_subplot(gs[0, 2])

    datasets = ["All3Data", "008749", "010698", "Pos_008749-Neg_010698", "008749+010698", "10004X"]
    ds_labels = ["All3Data\n(242 pairs)", "008749\n(2022)", "010698\n(2023)", "Pos8749-\nNeg10698", "008749+\n010698", "10004X\n(MC)"]
    y_pos = np.arange(len(datasets))[::-1].astype(float)
    ver_specs = [
        ("baseline_may30", -0.27, "s", COLORS["slate"], "white", "Baseline-May30"),
        ("baseline_jul8", -0.09, "^", COLORS["data_base"], "white", "Baseline-Jul8"),
        ("stage08_prefix", +0.09, "o", COLORS["mc"], "white", "Stage08 Pre-Fix"),
        ("stage09_tuned", +0.27, "D", "#008B64", "#008B64", "Stage09 Tuned"),
    ]
    all_effs = []
    stats_out = {}
    for ver, dy, mk, col, mfc, lbl in ver_specs:
        if ver not in summary.get("global_summary", {}):
            continue
        vals, elo, ehi = [], [], []
        for ds in datasets:
            rec = summary["global_summary"][ver][ds]["eff_pawan_c2R"]
            vals.append(rec["eff"] * 100.0); elo.append(rec["err_lo"] * 100.0); ehi.append(rec["err_hi"] * 100.0)
            stats_out[f"{ver}_{ds}"] = rec["eff"]
        all_effs.extend(vals)
        ax_f.errorbar(vals, y_pos + dy, xerr=np.vstack([elo, ehi]), fmt=mk, color=col, mfc=mfc, mec=col, ms=5.8, elinewidth=1.1, capsize=2.2, label=lbl, zorder=5)

    span = (max(all_effs) - min(all_effs)) if all_effs else 3.0
    xmin = max(80.0, float(np.floor(min(all_effs) - max(0.6, 0.20 * span)))) if all_effs else 90.0
    xmax = min(100.5, float(np.ceil(max(all_effs) + max(2.0, 0.65 * span)))) if all_effs else 97.5
    ax_f.set_xlim(xmin, xmax); ax_f.set_ylim(-1.45, len(datasets) - 0.30)
    ax_f.set_yticks(y_pos); ax_f.set_yticklabels(ds_labels, fontsize=8.6)
    ax_f.set_xlabel("Global Overlay Efficiency eff_pawan_c2R [%]")
    ax_f.grid(axis="x", color=COLORS["grid"], ls=":", lw=0.7, alpha=0.7)
    ax_f.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    format_faser_header(ax_f, subtitle="4-Version Per-Dataset Eff.", right_text="322 pairs", fontsize=9.2, right_fontsize=7.8)

    p9 = summary.get("paired_global_deltas", {}).get("stage09_tuned_minus_baseline_jul8", {})
    for idx, ds in enumerate(datasets):
        if ds in p9:
            drec = p9[ds]["global"]["eff_pawan_c2R"]
            ax_f.text(xmax - 0.08, y_pos[idx], f"{drec['delta']*100:+.2f}±{drec['delta_err']*100:.2f} pp", ha="right", va="center", fontsize=7.4, color="#222",
                      bbox=dict(boxstyle="round,pad=0.18", facecolor="#f8f9fa", edgecolor="#ddd", alpha=0.9))
    combine_legend(ax_f, loc="lower left", ncol=2, fontsize=7.2)

    tm = summary.get("transition_matrices", {}).get("stage09_tuned_minus_baseline_jul8", {})
    for ax_h, ds, sub_t in [(ax_hd, "All3Data", "All3Data: Jul8->S09 (%)"), (ax_hm, "10004X", "10004X MC: Jul8->S09 (%)")]:
        mat_raw = np.asarray(tm[ds]["global"], dtype=float)
        labels = tm[ds].get("labels", ["0", "1", "2", "3", "4+"])
        mat_pct = 100.0 * mat_raw / np.maximum(mat_raw.sum(axis=1, keepdims=True), 1.0)
        ax_h.imshow(mat_pct, cmap="Blues", vmin=0.0, vmax=100.0, aspect="equal")
        ax_h.set_xticks(range(len(labels))); ax_h.set_yticks(range(len(labels)))
        ax_h.set_xticklabels(labels); ax_h.set_yticklabels(labels)
        ax_h.set_xlabel("Stage09 Tuned longTracks"); ax_h.set_ylabel("Baseline-Jul8 longTracks")
        format_faser_header(ax_h, subtitle=sub_t, right_text="", fontsize=8.8)
        for iy in range(mat_raw.shape[0]):
            for ix in range(mat_raw.shape[1]):
                pct, cnt = mat_pct[iy, ix], int(mat_raw[iy, ix])
                cnt_str = f"{cnt/1e3:.1f}k" if cnt >= 10000 else f"{cnt:,}"
                ax_h.text(ix, iy, f"{pct:.1f}%\n({cnt_str})", ha="center", va="center", fontsize=6.7, color="white" if pct > 55 else "#111")

    add_figure_banners(
        fig,
        title="S09_OV_FIG15: 4-Version Per-Dataset Summary & Multiplicity Migration (Baseline-Jul8 -> Stage09-Tuned)",
        scope_line=_s09_scope_line(summary, "stage09_tuned"),
        footer_line=f"{S09_METRIC_FOOTNOTE} | Right pills show paired Δε = Stage09-Tuned - Baseline-Jul8 [pp]",
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_ov_fig15_dataset_summary_and_migration")
    return {"fig_id": "s09_ov_fig15", "suite": "S09-Overlay-B", "title": "4-Version Summary & Migration", "pawan_ref": "Summary", "png": str(png_path), "pdf": str(pdf_path), "stats": stats_out}


# ---------------------------------------------------------------------------
# Suite C (s09_ov_fig16 - s09_ov_fig20): Stage 09 Diagnostics + 3-Way 110038
# ---------------------------------------------------------------------------
def make_ov_fig16(summary, signal_data, out_dir, version, **_):
    apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(14.4, 7.6))
    fig.subplots_adjust(left=0.068, right=0.97, top=0.865, bottom=0.105, wspace=0.20, hspace=0.30)
    metric_specs = [
        ("eff_pawan_c2R", "eff_pawan_c2R (lt==2 & c2R)", DIAG_PALETTE[0], "o"),
        ("eff_lt2", "eff_lt2 (longTracks == 2)", DIAG_PALETTE[1], "s"),
        ("eff_ge2", "eff_ge2 (longTracks >= 2)", DIAG_PALETTE[2], "^"),
        ("eff_matched", "eff_matched (1-to-1 <5mm & c2R)", DIAG_PALETTE[3], "D"),
    ]
    for ax, ds in [(axes[0, 0], "All3Data"), (axes[0, 1], "10004X")]:
        cm = summary["curves"][version][ds]["dR1_zoom"]
        arrs = []
        for mkey, mlbl, col, mk in metric_specs:
            e, v, ye, m = _bin_eff_stats(cm[mkey])
            arrs.append((v, m))
            plot_binned_errorbar(ax, e, v, ye, mask=m, label=mlbl, color=col, marker=mk, markersize=3.4, elinewidth=0.85)
        configure_efficiency_axis(ax, xlim=(0.0, 20.0), ylim=choose_eff_ylim(arrs, default=(0.80, 1.00), min_floor=0.65), has_right_twin=False)
        ax.set_xlabel(r"Track Separation ($\Delta R_1$) [mm]")
        format_faser_header(ax, subtitle=f"Stage09 Metrics: {ds}", right_text="[0, 20] mm", fontsize=9.4, right_fontsize=8.0)
        combine_legend(ax, loc="lower right", fontsize=7.6)

    mult_specs = [("p_lt1", "lt == 1", DIAG_PALETTE[0]), ("p_lt_ge3", "lt >= 3 (ghost)", DIAG_PALETTE[1]),
                  ("p_lt2_fail_c2R", "lt == 2 fail c2R", DIAG_PALETTE[4]), ("p_lt0", "lt == 0", DIAG_PALETTE[6])]
    for ax, ckey, xlim, rtag in [(axes[1, 0], "dR1_zoom", (0.0, 20.0), "Zoom [0, 20] mm"), (axes[1, 1], "dR1_wide", (0.0, 100.0), "Wide [0, 100] mm")]:
        md_d, md_m = summary["multiplicity_curves"][version]["All3Data"][ckey], summary["multiplicity_curves"][version]["10004X"][ckey]
        e = to_float_array(md_d["edges"]); c = 0.5 * (e[:-1] + e[1:])
        dd, dm = to_int_array(md_d["den"]) > 0, to_int_array(md_m["den"]) > 0
        ymax = 8.0
        for pkey, plbl, col in mult_specs:
            vd, vm = to_float_array(md_d[pkey]) * 100.0, to_float_array(md_m[pkey]) * 100.0
            if np.any(dd): ymax = max(ymax, float(np.nanpercentile(vd[dd], 99))); ax.plot(c[dd], vd[dd], color=col, lw=1.4, ls="-", label=f"Data: {plbl}")
            if np.any(dm): ymax = max(ymax, float(np.nanpercentile(vm[dm], 99))); ax.plot(c[dm], vm[dm], color=col, lw=1.1, ls="--", alpha=0.85, label=f"MC: {plbl}")
        ax.set_xlim(*xlim); ax.set_ylim(0.0, min(35.0, max(12.5, ymax * 1.42)))
        ax.set_xlabel(r"Track Separation ($\Delta R_1$) [mm]"); ax.set_ylabel("Failure Mode Fraction [%]")
        ax.tick_params(axis="both", which="both", direction="in", top=True, right=True)
        ax.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
        format_faser_header(ax, subtitle="Stage09 Failure Modes (Solid=Data, Dash=MC)", right_text=rtag, fontsize=9.1, right_fontsize=7.6)
        combine_legend(ax, loc="upper right", ncol=2, fontsize=6.8)

    add_figure_banners(fig, "S09_OV_FIG16: Stage 09 Tuned Small-Separation Metrics & Failure Decomposition", _s09_scope_line(summary, version), f"{S09_METRIC_FOOTNOTE} | Ref: Small-dR diagnostic")
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_ov_fig16_multiplicity_and_metrics")
    return {"fig_id": "s09_ov_fig16", "suite": "S09-Overlay-C", "title": "Stage 09 Multiplicity & Metrics", "pawan_ref": "Small-dR", "png": str(png_path), "pdf": str(pdf_path), "stats": {}}


def make_ov_fig17(summary, signal_data, out_dir, version, **_):
    apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(14.6, 7.8))
    fig.subplots_adjust(left=0.095, right=0.97, top=0.865, bottom=0.105, wspace=0.22, hspace=0.31)
    sol = summary["stage_of_loss"][version]

    ax0 = axes[0, 0]
    cats = [
        ("lt1_miss_seg_st1", "lt=1: Miss Seg St1"), ("lt1_miss_seg_st2", "lt=1: Miss Seg St2"),
        ("lt1_miss_seg_st3", "lt=1: Miss Seg St3"), ("lt1_miss_seg_multi", "lt=1: Miss >=2 Stns"),
        ("lt1_killed_by_gb", "lt=1: Killed by GB"), ("lt1_all3gb_lost_in_ckf", "lt=1: Lost in CKF"),
        ("lt1_unmatched_kept", "lt=1: Other/Unmatch"), ("lt0", "lt == 0 (Both lost)"),
        ("lt_ge3", "lt >= 3 (Ghost/Split)"), ("lt2_fail_c2R", "lt == 2 Fail chi2/R"),
    ]
    da_p, mc_p = sol["All3Data"]["regimes"]["plateau_dR1_30_70"], sol["10004X"]["regimes"]["plateau_dR1_30_70"]
    da_den, mc_den = max(1, int(da_p["n_den"])), max(1, int(mc_p["n_den"]))
    da_pct = [100.0 * int(da_p.get(k, 0)) / da_den for k, _ in cats]
    mc_pct = [100.0 * int(mc_p.get(k, 0)) / mc_den for k, _ in cats]
    y = np.arange(len(cats))[::-1].astype(float); h = 0.36
    ax0.barh(y + h / 2, da_pct, height=h, color=COLORS["data"], alpha=0.88, label=f"Data (tot loss {100.0*(1-da_p['pass_c2R']/da_den):.2f}%)")
    ax0.barh(y - h / 2, mc_pct, height=h, color=COLORS["mc"], alpha=0.88, label=f"MC (tot loss {100.0*(1-mc_p['pass_c2R']/mc_den):.2f}%)")
    xmax0 = max(2.0, max(da_pct + mc_pct) * 1.35)
    ax0.set_xlim(0.0, xmax0); ax0.set_yticks(y); ax0.set_yticklabels([lbl for _, lbl in cats], fontsize=8.0)
    ax0.set_xlabel("Fraction of Plateau Events [%]"); ax0.grid(axis="x", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    ax0.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    for i, (dv, mv) in enumerate(zip(da_pct, mc_pct)):
        if dv >= 0.04 or mv >= 0.04:
            ax0.text(max(dv, mv) + xmax0 * 0.015, y[i], f"{dv:.2f}% / {mv:.2f}%", va="center", ha="left", fontsize=6.9)
    format_faser_header(ax0, subtitle="Stage09 Plateau Stage-of-Loss Funnel", right_text=r"$\Delta R_1 \in [30, 70]$ mm", fontsize=9.3, right_fontsize=7.8)
    combine_legend(ax0, loc="lower right", fontsize=7.6)

    ax1 = axes[0, 1]
    for ds, col, lbl_d in [("All3Data", COLORS["data"], "Data"), ("10004X", COLORS["mc"], "MC")]:
        e_s, v_s, ye_s, m_s = _bin_eff_stats(sol[ds]["plateau_vs_nSeg"])
        e_g, v_g, ye_g, m_g = _bin_eff_stats(sol[ds]["plateau_vs_nGBSeg"])
        m_s = m_s & (to_int_array(sol[ds]["plateau_vs_nSeg"]["den"]) >= 50)
        m_g = m_g & (to_int_array(sol[ds]["plateau_vs_nGBSeg"]["den"]) >= 50)
        plot_binned_errorbar(ax1, e_s - 0.5, v_s, ye_s, mask=m_s, label=f"{lbl_d}: nSeg", color=col, marker="o", markersize=4.6, show_xerr=False, x_offset=-0.12)
        plot_binned_errorbar(ax1, e_g - 0.5, v_g, ye_g, mask=m_g, label=f"{lbl_d}: nGBSeg", color=col, marker="^", markerfacecolor="white", markersize=4.8, show_xerr=False, x_offset=+0.12)
    ax1.set_xlim(4.4, 12.6); ax1.set_ylim(-0.04, 1.06); ax1.set_xlabel("Total 3-Station Segments"); ax1.set_ylabel("Plateau Efficiency")
    ax1.xaxis.set_major_locator(MultipleLocator(1.0)); ax1.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax1.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax1, subtitle="Plateau Eff. vs Segment Count", right_text="N >= 50", fontsize=9.3, right_fontsize=7.8)
    combine_legend(ax1, loc="lower right", ncol=2, fontsize=7.4)

    ax2 = axes[1, 0]
    p_arrs = []
    for ds, col, lbl_d in [("10004X", COLORS["mc"], "MC (10004X)"), ("All3Data", COLORS["data"], "Data (All3Data)")]:
        c_p = sol[ds]["plateau_vs_min_og_p0"]
        e_p, v_p, ye_p, m_p = _bin_eff_stats(c_p); m_p = m_p & (to_int_array(c_p["den"]) >= 30); p_arrs.append((v_p, m_p))
        ax2.errorbar(np.sqrt(e_p[:-1] * e_p[1:])[m_p], v_p[m_p], yerr=ye_p[:, m_p], fmt="o-", color=col, ms=4.0, lw=1.0, label=lbl_d)
    ax2.set_xscale("log"); ax2.set_xlim(50.0, 5000.0); ax2.set_ylim(*choose_eff_ylim(p_arrs, default=(0.80, 1.00), min_floor=0.65))
    ax2.set_xlabel(r"$\min(p_0^{\mathrm{og},+}, p_0^{\mathrm{og},-})$ [GeV]"); ax2.set_ylabel("Plateau Efficiency")
    ax2.tick_params(axis="both", which="both", direction="in", top=True, right=True); ax2.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax2, subtitle="Plateau Eff. vs Softer Track Momentum", right_text="[50, 5000] GeV")
    combine_legend(ax2, loc="lower right", fontsize=8.0)

    ax3 = axes[1, 1]
    r_arrs = []
    for ds, col, lbl_d in [("10004X", COLORS["mc"], "MC (10004X)"), ("All3Data", COLORS["data"], "Data (All3Data)")]:
        c_r = sol[ds]["plateau_vs_max_og_R0"]
        e_r, v_r, ye_r, m_r = _bin_eff_stats(c_r); m_r = m_r & (to_int_array(c_r["den"]) >= 30); r_arrs.append((v_r, m_r))
        plot_binned_errorbar(ax3, e_r, v_r, ye_r, mask=m_r, label=lbl_d, color=col, marker="o", markersize=4.0)
    ax3.set_xlim(0.0, 95.0); ax3.set_ylim(*choose_eff_ylim(r_arrs, default=(0.80, 1.00), min_floor=0.65))
    ax3.set_xlabel(r"$\max(R_0^{\mathrm{og},+}, R_0^{\mathrm{og},-})$ [mm]"); ax3.set_ylabel("Plateau Efficiency")
    ax3.tick_params(axis="both", which="both", direction="in", top=True, right=True); ax3.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax3, subtitle="Plateau Eff. vs Outer Track Radius", right_text="[0, 95] mm")
    combine_legend(ax3, loc="lower left", fontsize=8.0)

    add_figure_banners(fig, "S09_OV_FIG17: Stage 09 Tuned Plateau Stage-of-Loss Funnel & Dependencies", _s09_scope_line(summary, version), f"{S09_METRIC_FOOTNOTE} | Plateau [30, 70] mm | Ref: Pawan Slide 15")
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_ov_fig17_plateau_stage_of_loss")
    return {"fig_id": "s09_ov_fig17", "suite": "S09-Overlay-C", "title": "Stage 09 Plateau Stage-of-Loss Funnel", "pawan_ref": "Slide 15", "png": str(png_path), "pdf": str(pdf_path), "stats": {"plateau_data": da_p, "plateau_mc": mc_p}}


def make_ov_fig18(summary, signal_data, out_dir, version, **_):
    apply_style()
    fig, axes = plt.subplots(2, 2, figsize=(14.6, 8.2))
    fig.subplots_adjust(left=0.068, right=0.955, top=0.87, bottom=0.095, wspace=0.22, hspace=0.29)
    ldx, sol = summary["large_dX_diagnostics"][version], summary["stage_of_loss"][version]

    ax0 = axes[0, 0]
    s_arrs = []
    for skey, slbl, col in [("0_33", r"$\max(|x_0^{\mathrm{og}}|) \in [0, 33]$", DIAG_PALETTE[0]), ("33_66", r"$[33, 66]$ mm", DIAG_PALETTE[2]), ("66_95", r"$[66, 95]$ mm", DIAG_PALETTE[1])]:
        for ds, mk, mfc, tag in [("All3Data", "o", col, "Data"), ("10004X", "^", "white", "MC")]:
            c = ldx[ds]["eff_abs_dX0_by_max_abs_og_x0"][skey]
            e, v, ye, m = _bin_eff_stats(c); m = m & (to_int_array(c["den"]) >= 50); s_arrs.append((v, m))
            plot_binned_errorbar(ax0, e, v, ye, mask=m, label=f"{tag}: {slbl}", color=col, marker=mk, markerfacecolor=mfc, markersize=4.1, elinewidth=0.9)
    ax0.set_xlim(0.0, 100.0); ax0.set_ylim(min(choose_eff_ylim(s_arrs, default=(0.75, 1.00), min_floor=0.65)[0], 0.74), 1.00)
    ax0.set_xlabel(r"Track Separation ($|\Delta X_0|$) [mm]"); ax0.set_ylabel("Overlay Efficiency")
    ax0.tick_params(axis="both", which="both", direction="in", top=True, right=True); ax0.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax0, subtitle=r"Stage09 Eff. vs $|\Delta X_0|$ by $\max(|x_0^{\mathrm{og}}|)$", right_text="5 mm bins", fontsize=9.3, right_fontsize=7.8)
    combine_legend(ax0, loc="lower left", ncol=2, fontsize=6.9)

    ax1 = axes[0, 1]
    sf_d, sf_m = sol["All3Data"]["abs_dX0_stage_fractions"], sol["10004X"]["abs_dX0_stage_fractions"]
    e1 = to_float_array(sf_d["edges"]); c1 = 0.5 * (e1[:-1] + e1[1:]); m1 = to_int_array(sf_d["den"]) >= 50
    ymax1 = 5.0
    for fkey, flbl, col in [("frac_lt1_miss_seg", "Miss SegFit", DIAG_PALETTE[0]), ("frac_lt1_killed_gb", "Killed GB", DIAG_PALETTE[1]),
                            ("frac_lt1_lost_ckf", "Lost CKF", DIAG_PALETTE[2]), ("frac_lt_ge3", "lt>=3", DIAG_PALETTE[3]),
                            ("frac_lt2_fail_c2R", "Fail c2R", DIAG_PALETTE[4]), ("frac_lt0", "lt==0", DIAG_PALETTE[6])]:
        yd = to_float_array(sf_d[fkey]) * 100.0
        if np.any(m1): ymax1 = max(ymax1, float(np.nanmax(yd[m1])) * 1.25); ax1.plot(c1[m1], yd[m1], "o-", color=col, ms=3.3, lw=1.3, label=f"Data: {flbl}")
    tot_d, tot_m = (1.0 - to_float_array(sf_d["frac_pass_c2R"])) * 100.0, (1.0 - to_float_array(sf_m["frac_pass_c2R"])) * 100.0
    m1m = to_int_array(sf_m["den"]) >= 50
    if np.any(m1): ymax1 = max(ymax1, float(np.nanmax(tot_d[m1])) * 1.18); ax1.plot(c1[m1], tot_d[m1], "#111", lw=1.6, label="Data: Total loss")
    if np.any(m1m): ymax1 = max(ymax1, float(np.nanmax(tot_m[m1m])) * 1.18); ax1.plot(c1[m1m], tot_m[m1m], color=COLORS["mc"], lw=1.4, ls="--", label="MC: Total loss")
    ax1.set_xlim(0.0, 100.0); ax1.set_ylim(0.0, min(25.0, max(10.0, ymax1)))
    ax1.set_xlabel(r"Track Separation ($|\Delta X_0|$) [mm]"); ax1.set_ylabel("Inefficiency Contribution [%]")
    ax1.tick_params(axis="both", which="both", direction="in", top=True, right=True); ax1.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax1, subtitle=r"Stage09 Failure Contributions vs $|\Delta X_0|$", right_text="5 mm bins", fontsize=9.3, right_fontsize=7.8)
    combine_legend(ax1, loc="upper left", ncol=2, fontsize=6.9)

    vmax_2d = 0.08
    for ds in ("All3Data", "10004X"):
        lm = ldx[ds]["loss_map_st1"]; den2, pl2 = np.asarray(lm["den"], float), np.asarray(lm["p_loss"], float)
        good = (den2 >= 50) & np.isfinite(pl2)
        if np.any(good): vmax_2d = max(vmax_2d, float(np.nanpercentile(pl2[good], 97.5)))
    vmax_2d = min(0.25, max(0.08, round(vmax_2d * 100.0) / 100.0))
    cmap = plt.get_cmap("inferno_r").copy(); cmap.set_bad("#f0f0f0")
    for ax_m, ds in [(axes[1, 0], "All3Data"), (axes[1, 1], "10004X")]:
        lm = ldx[ds]["loss_map_st1"]
        den2, pl2 = np.asarray(lm["den"], float), np.asarray(lm["p_loss"], float)
        pcm = ax_m.pcolormesh(to_float_array(lm["x_edges"]), to_float_array(lm["y_edges"]), np.ma.masked_where((den2 < 20) | (~np.isfinite(pl2)), pl2 * 100.0), cmap=cmap, vmin=0.0, vmax=vmax_2d * 100.0, shading="flat")
        fig.colorbar(pcm, ax=ax_m, pad=0.02, fraction=0.046).set_label("Single-Track Loss Rate [%]", fontsize=8.5)
        ax_m.add_patch(Circle((0.0, 0.0), 95.0, fill=False, edgecolor="#111", lw=1.0, ls="--"))
        for xv in (-66.0, -33.0, 33.0, 66.0): ax_m.axvline(xv, color="#444", lw=0.65, ls=":", alpha=0.65)
        ax_m.set_xlim(-100.0, 100.0); ax_m.set_ylim(-100.0, 100.0); ax_m.set_aspect("equal", adjustable="box")
        ax_m.set_xlabel(r"Original Track $x_0^{\mathrm{og}}$ [mm] (St.1)"); ax_m.set_ylabel(r"Original Track $y_0^{\mathrm{og}}$ [mm]")
        format_faser_header(ax_m, subtitle=f"St.1 Loss: {ds} (40x40)", right_text="", fontsize=9.0)

    add_figure_banners(fig, "S09_OV_FIG18: Stage 09 Tuned Large-|Delta X0| Stratification & 2D Single-Track Loss Maps", _s09_scope_line(summary, version), f"{S09_METRIC_FOOTNOTE} | Ref: Pawan Slides 11-12")
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_ov_fig18_large_dX_and_2d_loss_maps")
    return {"fig_id": "s09_ov_fig18", "suite": "S09-Overlay-C", "title": "Stage 09 Large-|dX| & 2D Loss Maps", "pawan_ref": "Slides 11-12", "png": str(png_path), "pdf": str(pdf_path), "stats": {}}


def make_ov_fig19(summary, signal_data, out_dir, version, **_):
    apply_style()
    fig, cols = make_two_column_ratio_figure(figsize=(14.4, 6.3), height_ratios=(2.8, 1.25), wspace=0.28)
    ax_tl, ax_bl = cols[0]; ax_tr, ax_br = cols[1]
    rw = summary.get("momentum_reweighting") or summary.get("reweighting") or {}
    bins_info, rw_v = rw["og_p0_bins_gev"], rw[version]
    edges_p = to_float_array(bins_info["edges"]); centers_p = np.sqrt(edges_p[:-1] * edges_p[1:])
    f_da, f_mc, w_p, f_rw = to_float_array(bins_info["data_frac"]), to_float_array(bins_info["mc_frac"]), to_float_array(bins_info["weights"]), to_float_array(rw_v["closure_mc_reweighted_frac"])

    ax_tl.step(edges_p, np.concatenate([f_da, f_da[-1:]]), where="post", color=COLORS["data"], lw=1.6, label="All3Data og_p0")
    ax_tl.step(edges_p, np.concatenate([f_mc, f_mc[-1:]]), where="post", color=COLORS["mc"], lw=1.3, ls="--", label="10004X MC Unweighted")
    ax_tl.plot(centers_p, f_rw, "o", color=COLORS["signal"], ms=3.5, label="10004X MC Reweighted")
    ax_tl.set_xscale("log"); ax_tl.set_xlim(50.0, 5000.0); ax_tl.set_ylim(0.0, max(0.05, float(np.nanmax(np.concatenate([f_da, f_mc, f_rw]))) * 1.22))
    ax_tl.set_ylabel("Normalized Single-Track Density"); ax_tl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_tl.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_tl, subtitle="Momentum Reweighting Closure", right_text="40 log bins [50, 5000] GeV")
    combine_legend(ax_tl, loc="upper right", fontsize=8.0)

    n_ev, n_eff = int(rw_v.get("n_events", 0)), float(rw_v.get("n_eff", 0.0))
    ax_tl.text(0.03, 0.86, f"W_evt = w(p0+) * w(p0-)\nN_MC = {n_ev:,}\nN_eff = {n_eff:,.0f} ({100.0*n_eff/max(1,n_ev):.1f}%)",
               transform=ax_tl.transAxes, fontsize=7.8, va="top", bbox=dict(boxstyle="round,pad=0.3", facecolor="white", edgecolor="#ddd", alpha=0.92))

    valid_w = np.isfinite(w_p) & (w_p > 0)
    ax_bl.set_xscale("log"); ax_bl.set_yscale("log"); ax_bl.set_xlim(50.0, 5000.0)
    ax_bl.set_ylim(max(0.05, float(np.nanmin(w_p[valid_w])) * 0.7), min(50.0, float(np.nanmax(w_p[valid_w])) * 1.4))
    ax_bl.set_xlabel(r"Original Track Momentum $p_0^{\mathrm{og}}$ [GeV]"); ax_bl.set_ylabel(r"Weight $w(p)$")
    ax_bl.axhline(1.0, color=COLORS["ref_line"], ls="--", lw=0.9); ax_bl.plot(centers_p[valid_w], w_p[valid_w], "o-", color="#222", ms=3.2, lw=1.1)
    ax_bl.tick_params(axis="both", which="both", direction="in", top=True, right=True); ax_bl.grid(axis="y", which="major", color=COLORS["grid"], ls=":", lw=0.55, alpha=0.6)

    e_d, v_d, ye_d, m_d = _bin_eff_stats(summary["curves"][version]["All3Data"]["dR1_wide"]["eff_pawan_c2R"])
    e_m, v_m, ye_m, m_m = _bin_eff_stats(summary["curves"][version]["10004X"]["dR1_wide"]["eff_pawan_c2R"])
    mc_rw = rw_v["curves"]["dR1_wide"]
    e_rw, v_rw, ye_rw, m_rw = to_float_array(mc_rw["edges"]), to_float_array(mc_rw["eff"]), to_float_array(mc_rw["err"]), (to_float_array(mc_rw["sumw_den"]) > 0) & np.isfinite(to_float_array(mc_rw["eff"]))

    configure_efficiency_axis(ax_tr, xlim=(0.0, 100.0), ylim=choose_eff_ylim([(v_d, m_d), (v_m, m_m), (v_rw, m_rw)], default=(0.80, 1.00), min_floor=0.65), has_right_twin=False)
    format_faser_header(ax_tr, subtitle="Stage09 MC->Data Reweighting Impact", right_text=r"$\Delta R_1$ [0, 100] mm", fontsize=9.4, right_fontsize=7.8)
    plot_binned_errorbar(ax_tr, e_m, v_m, ye_m, mask=m_m, label="10004X MC (Unweighted)", color=COLORS["mc"], marker="^", markerfacecolor="white", markersize=2.8, elinewidth=0.72, alpha=0.82, zorder=4)
    plot_binned_errorbar(ax_tr, e_rw, v_rw, ye_rw, mask=m_rw, label="10004X MC (p0-Reweighted)", color=DIAG_PALETTE[2], marker="o", markersize=2.6, elinewidth=0.78, zorder=6)
    plot_binned_errorbar(ax_tr, e_d, v_d, ye_d, mask=m_d, label="All3Data Overlay", color=COLORS["data"], marker="o", markersize=2.6, elinewidth=0.75, zorder=5)
    combine_legend(ax_tr, loc="lower right", fontsize=7.8)

    e_rb, rb, yerb, mrb = _ratio_stats(summary["mc_data_ratios"][version]["dR1_wide"]["eff_pawan_c2R"])
    e_ra, ra, yera, mra = _ratio_stats(rw_v["mc_data_ratios_reweighted"]["dR1_wide"])
    rlo, rhi, rmaj, rmin = choose_ratio_ylim([(rb, yerb, mrb), (ra, yera, mra)], default=(0.95, 1.05))
    configure_ratio_axis(ax_br, xlim=(0.0, 100.0), xlabel=r"Track Separation ($\Delta R_1$) [mm]", ylabel="MC / Data", ylim=(rlo, rhi), ref_value=1.0, major_ytick=rmaj, minor_ytick=rmin)
    plot_binned_errorbar(ax_br, e_rb, rb, yerb, mask=mrb, label="Unweighted", color="#777", marker="^", markerfacecolor="white", markersize=2.5, elinewidth=0.7, alpha=0.85, zorder=4)
    plot_binned_errorbar(ax_br, e_ra, ra, yera, mask=mra, label="Reweighted", color=DIAG_PALETTE[2], marker="o", markersize=2.5, elinewidth=0.78, zorder=6)
    combine_legend(ax_br, loc="lower right", ncol=2, fontsize=7.4)

    cen_r = 0.5 * (e_rb[:-1] + e_rb[1:]); plat = (cen_r >= 30.0) & (cen_r <= 70.0)
    m_rb = float(np.nanmean(rb[plat & mrb])) if np.any(plat & mrb) else np.nan
    m_ra = float(np.nanmean(ra[plat & mra])) if np.any(plat & mra) else np.nan
    ax_br.text(0.02, 0.86, f"Plateau [30,70] mm mean MC/Data: {m_rb:.4f} -> {m_ra:.4f}", transform=ax_br.transAxes, fontsize=7.4, bbox=dict(boxstyle="round,pad=0.2", facecolor="white", edgecolor="#ddd", alpha=0.9))

    add_figure_banners(fig, "S09_OV_FIG19: Stage 09 Tuned Momentum Reweighting Closure & MC/Data Impact", _s09_scope_line(summary, version), f"{S09_METRIC_FOOTNOTE} | Ref: Pawan Slide 16")
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_ov_fig19_momentum_reweighting")
    return {"fig_id": "s09_ov_fig19", "suite": "S09-Overlay-C", "title": "Stage 09 Momentum Reweighting", "pawan_ref": "Slide 16", "png": str(png_path), "pdf": str(pdf_path), "stats": {"n_eff": n_eff, "plateau_mc_data_before": m_rb, "plateau_mc_data_after": m_ra}}


def make_ov_fig20(summary, signal_data, out_dir, version, **_):
    """S09_OV_FIG20: 20k 110038 A' 3-way efficiency + direct Stage09 - Stage08 full-6.34M paired impact."""
    apply_style()
    fig = plt.figure(figsize=(15.4, 6.4))
    gs = GridSpec(1, 3, figure=fig, width_ratios=(1.05, 1.15, 1.15), left=0.058, right=0.975, top=0.845, bottom=0.12, wspace=0.27)
    ax0, ax1, ax2 = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1]), fig.add_subplot(gs[0, 2])

    # Col 0: 3-Way 110038 A' 2-track efficiency bar chart (master_dev vs stage08_prefix vs stage09_tuned)
    srcs = (signal_data or {}).get("sources") or {}
    s_defs = [
        ("master_dev", "Unrotated\nmaster_dev", "#555555"),
        ("stage08_prefix" if "stage08_prefix" in srcs and srcs["stage08_prefix"] else "latest_georot", "Stage 08\nPre-Fix", COLORS["mc"]),
        ("stage09_tuned", "Stage 09\nTuned", "#008B64"),
    ]
    x_s, v_fid, e_fid, v_all, e_all, xlbls = [], [], [], [], [], []
    sig_stats = {}
    for idx, (skey, slbl, col) in enumerate(s_defs):
        src = srcs.get(skey)
        if not src:
            continue
        ef = float(src.get("two_track_eff_vs_truth_fid_c2r", src.get("two_track_eff_total", 0.0))) * 100.0
        efe = float(src.get("two_track_eff_vs_truth_fid_err", src.get("two_track_eff_err", 0.0))) * 100.0
        ea = float(src.get("two_track_eff_total", 0.0)) * 100.0
        eae = float(src.get("two_track_eff_err", 0.0)) * 100.0
        x_s.append(idx); v_fid.append(ef); e_fid.append(efe); v_all.append(ea); e_all.append(eae); xlbls.append(slbl)
        sig_stats[skey] = {"fid_c2r_os_pct": round(ef, 3), "total_pct": round(ea, 3)}

    if x_s:
        xa = np.asarray(x_s, float); w = 0.34
        b1 = ax0.bar(xa - w / 2, v_fid, yerr=e_fid, width=w, color="#008B64", alpha=0.88, edgecolor="#222", capsize=3, label="Fiducial R<95 c2R OS")
        b2 = ax0.bar(xa + w / 2, v_all, yerr=e_all, width=w, color="#0072B2", alpha=0.75, edgecolor="#222", capsize=3, label="All 20k Events (R<95 OS)")
        for b, v in zip(b1, v_fid): ax0.text(b.get_x() + b.get_width() / 2, v + 1.2, f"{v:.2f}%", ha="center", va="bottom", fontsize=7.5, fontweight="bold")
        for b, v in zip(b2, v_all): ax0.text(b.get_x() + b.get_width() / 2, v + 1.2, f"{v:.2f}%", ha="center", va="bottom", fontsize=7.2)
        ax0.set_xticks(xa); ax0.set_xticklabels(xlbls, fontsize=8.3)
        ax0.set_ylim(0.0, max(v_fid + v_all) * 1.24)
    ax0.set_ylabel("A' 110038 2-Track Efficiency [%]")
    ax0.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    ax0.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    n_sig_ev = int((srcs.get("stage09_tuned") or srcs.get("master_dev") or {}).get("n_events_total", 0) or 0)
    sig_rtxt = f"{n_sig_ev:,} evts" if n_sig_ev > 0 else "20,000 evts"
    format_faser_header(ax0, subtitle="110038 A' 3-Way Eff.", right_text=sig_rtxt, fontsize=9.0, right_fontsize=7.6)
    combine_legend(ax0, loc="lower right", fontsize=7.2)

    # Col 1 & 2: Direct Stage09-Tuned minus Stage08-PreFix paired McNemar Delta on full 6.34M events
    p_fix = "stage09_tuned_minus_stage08_prefix"
    for ax_p, ckey, xl, xlim, sub_t in [
        (ax1, "abs_dY0_zoom", r"Station 1 Separation ($|\Delta Y_0|$) [mm]", (0.0, 20.0), "Stage09 - Stage08: |Delta Y0|"),
        (ax2, "dR1_zoom", r"Station 3 Separation ($\Delta R_1$) [mm]", (0.0, 20.0), "Stage09 - Stage08: Delta R1"),
    ]:
        em, dm, dem, mm = _paired_delta_pp(summary["paired_curves"][p_fix]["10004X"][ckey]["eff_pawan_c2R"])
        ed, dd, ded, md = _paired_delta_pp(summary["paired_curves"][p_fix]["All3Data"][ckey]["eff_pawan_c2R"])
        dlo, dhi, dmaj, dmin = choose_delta_ylim([(dm, mm), (dd, md)], min_half_span=2.0, max_half_span=35.0, err_arrays=[dem, ded])
        pad = 0.09 * (dhi - dlo)
        configure_ratio_axis(ax_p, xlim=xlim, xlabel=xl, ylabel=r"$\Delta\varepsilon$ (Stage09$-$Stage08) [pp]", ylim=(dlo - pad, dhi + pad), ref_value=0.0, major_ytick=dmaj, minor_ytick=dmin)
        if ckey == "abs_dY0_zoom":
            ax_p.axvspan(12.5, 18.5, color="#d1e7dd", alpha=0.40, zorder=0)
        plot_binned_errorbar(ax_p, em, dm, dem, mask=mm, label="10004X MC (2.85M)", color=COLORS["mc"], marker="o", markersize=3.2, elinewidth=0.8, zorder=6)
        plot_binned_errorbar(ax_p, ed, dd, ded, mask=md, label="All3Data (3.49M)", color=COLORS["data"], marker="s", markersize=3.0, elinewidth=0.8, zorder=5)
        format_faser_header(ax_p, subtitle=sub_t, right_text="6.34M paired", fontsize=8.9, right_fontsize=7.4)
        combine_legend(ax_p, loc="upper left", fontsize=7.2)

    add_figure_banners(
        fig,
        title="S09_OV_FIG20: 110038 A' 3-Way Efficiency & Full-6.34M Direct Stage 09 Fix Gain (Stage09 - Stage08)",
        scope_line=_s09_scope_line(summary, "stage09_tuned"),
        footer_line=f"{S09_METRIC_FOOTNOTE} | Green band: [12.5, 18.5] mm crater completely recovered across full 322 pairs",
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_ov_fig20_signal110038_and_s09_fix_gain")
    return {"fig_id": "s09_ov_fig20", "suite": "S09-Overlay-C", "title": "110038 3-Way & Direct Stage09-Stage08 Gain", "pawan_ref": "Validation & Signal", "png": str(png_path), "pdf": str(pdf_path), "stats": sig_stats}


# ---------------------------------------------------------------------------
# Registry, parallel worker dispatch, and 20-page / 26-page unified PDF assembly
# ---------------------------------------------------------------------------
STAGE09_OV_BUILDERS: List[Tuple[str, Callable[..., Dict[str, Any]]]] = [
    ("s09_ov_fig01", make_ov_fig01), ("s09_ov_fig02", make_ov_fig02), ("s09_ov_fig03", make_ov_fig03),
    ("s09_ov_fig04", make_ov_fig04), ("s09_ov_fig05", make_ov_fig05), ("s09_ov_fig06", make_ov_fig06),
    ("s09_ov_fig07", make_ov_fig07), ("s09_ov_fig08", make_ov_fig08), ("s09_ov_fig09", make_ov_fig09),
    ("s09_ov_fig10", make_ov_fig10), ("s09_ov_fig11", make_ov_fig11), ("s09_ov_fig12", make_ov_fig12),
    ("s09_ov_fig13", make_ov_fig13), ("s09_ov_fig14", make_ov_fig14), ("s09_ov_fig15", make_ov_fig15),
    ("s09_ov_fig16", make_ov_fig16), ("s09_ov_fig17", make_ov_fig17), ("s09_ov_fig18", make_ov_fig18),
    ("s09_ov_fig19", make_ov_fig19), ("s09_ov_fig20", make_ov_fig20),
]
_OV_BUILDER_MAP = {fid: fn for fid, fn in STAGE09_OV_BUILDERS}
_OV_WORKER_CACHE: Dict[str, Any] = {}


def _init_ov_worker(summary_path: str, signal_path: Optional[str]) -> None:
    _OV_WORKER_CACHE["summary"] = json.loads(Path(summary_path).read_text(encoding="utf-8"))
    _OV_WORKER_CACHE["signal"] = json.loads(Path(signal_path).read_text(encoding="utf-8")) if (signal_path and Path(signal_path).is_file()) else None


def _run_ov_task(task: Tuple[str, str, str]) -> Dict[str, Any]:
    fid, out_dir_str, primary_ver = task
    return _OV_BUILDER_MAP[fid](
        summary=_OV_WORKER_CACHE["summary"],
        signal_data=_OV_WORKER_CACHE["signal"],
        out_dir=Path(out_dir_str),
        version=primary_ver,
    )


def generate_stage09_overlay_figures(
    summary_path: Path,
    signal_path: Optional[Path],
    out_dir: Path,
    seed_figures_dir: Optional[Path] = None,
    selected_figs: Optional[Sequence[str]] = None,
    workers: int = 0,
) -> Dict[str, Any]:
    t0 = time.monotonic()
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    signal_data = json.loads(signal_path.read_text(encoding="utf-8")) if (signal_path and signal_path.is_file()) else None
    primary_ver = str(summary.get("primary_version", "stage09_tuned"))

    sel = set(selected_figs) if selected_figs else None
    to_run = [fid for fid, _ in STAGE09_OV_BUILDERS if sel is None or fid in sel]
    out_dir.mkdir(parents=True, exist_ok=True)
    n_workers = workers if workers > 0 else min(8, os.cpu_count() or 1, max(1, len(to_run)))

    if n_workers > 1 and len(to_run) > 1:
        tasks = [(fid, str(out_dir), primary_ver) for fid in to_run]
        with ProcessPoolExecutor(
            max_workers=n_workers,
            initializer=_init_ov_worker,
            initargs=(str(summary_path), str(signal_path) if signal_path else None),
        ) as ex:
            ov_results = list(ex.map(_run_ov_task, tasks))
    else:
        ov_results = [_OV_BUILDER_MAP[fid](summary=summary, signal_data=signal_data, out_dir=out_dir, version=primary_ver) for fid in to_run]

    ov_pdf = out_dir / "stage09_overlay_2track_report.pdf"
    merge_tool = merge_pdfs([Path(r["pdf"]) for r in ov_results], ov_pdf)

    combined_pdf: Optional[Path] = None
    all_figures: List[Dict[str, Any]] = list(ov_results)
    combined_pages = len(ov_results)

    if seed_figures_dir and (seed_figures_dir / "figure_index.json").is_file():
        seed_idx = json.loads((seed_figures_dir / "figure_index.json").read_text(encoding="utf-8"))
        seed_figs = seed_idx.get("figures") or []
        seed_pdfs = [Path(f["pdf"]) for f in seed_figs if Path(f["pdf"]).is_file()]
        if seed_pdfs:
            combined_pdf = out_dir / "stage09_seed_sigma_and_overlay_report.pdf"
            merge_tool = merge_pdfs(seed_pdfs + [Path(r["pdf"]) for r in ov_results], combined_pdf)
            all_figures = seed_figs + ov_results
            combined_pages = len(seed_pdfs) + len(ov_results)

    elapsed = time.monotonic() - t0
    payload = {
        "schema_version": "stage09_overlay_figures_v1",
        "primary_version": primary_ver,
        "summary_input": str(summary_path),
        "signal_input": str(signal_path) if signal_path else None,
        "seed_figures_dir": str(seed_figures_dir) if seed_figures_dir else None,
        "overlay_report_pdf": str(ov_pdf),
        "combined_report_pdf": str(combined_pdf) if combined_pdf else None,
        "merge_tool": merge_tool,
        "overlay_page_count": len(ov_results),
        "combined_page_count": combined_pages,
        "elapsed_seconds": round(elapsed, 3),
        "figures": all_figures,
    }
    (out_dir / "figure_index.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Stage 09 Phase 5 20-figure overlay suite (+ unified 26-page PDF).")
    parser.add_argument("--summary", type=Path, required=True, help="Path to overlay_stage09_summary.json")
    parser.add_argument("--signal", type=Path, default=None, help="Path to signal_110038_stage09.json")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output figures directory")
    parser.add_argument("--seed-figures-dir", type=Path, default=None, help="Optional dir with s09_seed_fig01..06 to build unified 26-page PDF")
    parser.add_argument("--figs", type=str, default=None, help="Comma-separated subset of figure IDs")
    parser.add_argument("--workers", type=int, default=0, help="Parallel worker processes (0 = auto)")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    selected = [s.strip() for s in args.figs.split(",") if s.strip()] if args.figs else None
    payload = generate_stage09_overlay_figures(
        summary_path=args.summary,
        signal_path=args.signal,
        out_dir=args.out_dir,
        seed_figures_dir=args.seed_figures_dir,
        selected_figs=selected,
        workers=args.workers,
    )
    print(
        f"[overlay_stage09_figures] overlay={payload['overlay_page_count']} pages | "
        f"combined={payload['combined_page_count']} pages in {payload['elapsed_seconds']:.2f}s -> "
        f"{payload['combined_report_pdf'] or payload['overlay_report_pdf']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
