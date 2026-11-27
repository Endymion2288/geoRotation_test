#!/usr/bin/env python3
"""Stage 09 Seed Residual, Non-Gaussianity & Principled (sigma_phi, sigma_theta) Figure Suite.

Generates publication-grade English figures (300 DPI PNG + vector PDF + unified multi-page PDF
+ figure_index.json) directly from Phase 2 `seed_residuals_summary.json` (and optional Phase 3
operating-point scan JSON when available).

Phase 2 figures (always generated):
- s09_seed_fig01_angular_residuals_and_fits:
    dphi_A & dtheta_A residuals (linear core + log-y heavy tails) with Core Gaussian,
    Student-t, and 2-GMM fits across mu+/- (210010, 100047+48) and A'->e+e- (110038, 110033+51).
- s09_seed_fig02_nongaussianity_qq_and_tails:
    Normal Q-Q plots (z in [-4.5, +4.5]), Student-t nu & excess kurtosis kappa_4, and
    excess tail enrichment ratios (R_3sigma, R_5sigma) across species, purity & 3-st vs 2-st.
- s09_seed_fig03_momentum_scaling_bias_and_material:
    sigma_IQR68(dphi_A, dtheta_A) vs p_true with sqrt(a^2 + (b/p)^2) fits & analytical #69 curves,
    charge-signed circle-fit bias med(dphi_A | q=+/-1, p), and central vs edge material split.
- s09_seed_fig04_five_param_summary_and_truth_closure:
    5-parameter scale vs CKF2Config base sigmas, candidate sigma_phi tail-coverage & stability bounds,
    Class A ext-vs-st1 truth closure, and Class B upstream W+Pb MCS contrast.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
import os
from pathlib import Path
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
from matplotlib.ticker import AutoMinorLocator, LogLocator
import numpy as np

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from analysis.overlay_figures import merge_pdfs
from analysis.overlay_plot_style import (
    COLORS,
    DIAG_PALETTE,
    add_figure_banners,
    apply_style,
    combine_legend,
    format_count_compact,
    format_faser_header,
    save_figure_outputs,
)


# ---------------------------------------------------------------------------
# Pure-NumPy analytic PDFs (zero scipy dependency required for plotting)
# ---------------------------------------------------------------------------
def _norm_pdf(x: np.ndarray, mu: float, sigma: float) -> np.ndarray:
    s = max(float(sigma), 1e-12)
    z = (x - float(mu)) / s
    return np.exp(-0.5 * z * z) / (s * math.sqrt(2.0 * math.pi))


def _student_t_pdf(x: np.ndarray, df: float, loc: float, scale: float) -> np.ndarray:
    nu = max(float(df), 0.5)
    s = max(float(scale), 1e-12)
    log_norm = math.lgamma(0.5 * (nu + 1.0)) - math.lgamma(0.5 * nu) - 0.5 * math.log(nu * math.pi) - math.log(s)
    z = (x - float(loc)) / s
    return np.exp(log_norm - 0.5 * (nu + 1.0) * np.log1p((z * z) / nu))


def _gmm2_pdf(x: np.ndarray, w: float, mu1: float, s1: float, mu2: float, s2: float) -> np.ndarray:
    w_c = min(max(float(w), 0.0), 1.0)
    return w_c * _norm_pdf(x, mu1, s1) + (1.0 - w_c) * _norm_pdf(x, mu2, s2)


# ---------------------------------------------------------------------------
# Styling & dataset metadata
# ---------------------------------------------------------------------------
GROUP_STYLE: Dict[str, Dict[str, Any]] = {
    "210010": {"label": r"210010 FLUKA $\mu^\pm$", "short": "210010 μ±", "color": "#0072B2", "marker": "o"},
    "100047+100048": {"label": r"100047+48 PG $\mu^\pm$", "short": "100047+48 μ±", "color": "#56B4E9", "marker": "s"},
    "100116+100117": {"label": r"100116+17 2D $\mu^\pm$", "short": "100116+17 μ±", "color": "#009E73", "marker": "^"},
    "110038": {"label": r"110038 $A'\to e^+e^-$ (100 MeV)", "short": "110038 A' 100MeV", "color": "#D55E00", "marker": "D"},
    "110033+110051": {"label": r"110033+51 $A'\to e^+e^-$ (10 MeV)", "short": "110033+51 A' 10MeV", "color": "#CC79A7", "marker": "v"},
    "100130": {"label": r"100130 $K_S\to\pi^+\pi^-$", "short": "100130 Ks", "color": "#E69F00", "marker": "P"},
}

S09_FOOTNOTE = (
    "Rotated ACTS frame (x_A=z_F, y_A=y_F, z_A=-x_F) at targetZPosition | "
    "Residual = seed - truth (Class A: ext; Class B: local St.1 back-projected) | "
    "Calypso 218813c2, OFLCOND-FASER-05"
)


def _s09_scope_line(data: Dict[str, Any]) -> str:
    inp = data.get("input_summary", {})
    n_sh = int(inp.get("n_shards", 0))
    n_ev = int(inp.get("n_events_total", 0))
    n_sd = int(inp.get("n_seeds_matched", 0))
    return (
        f"Stage 09 Phase 1-2 MC24 Seed-vs-Truth Study  |  "
        f"{n_sh} shards, {format_count_compact(n_ev)} events, {format_count_compact(n_sd)} truth-matched seeds  |  "
        f"CircleFitTrackSeedTool (t_p/t_pT excluded)"
    )


def _hist_density(hist: Dict[str, Any], scale_x: float = 1e3) -> Tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """Return (edges_plot, centers_plot, density_plot, n_in_window) from StratumStats.hist."""
    xmin = float(hist["xmin"]) * scale_x
    xmax = float(hist["xmax"]) * scale_x
    counts = np.asarray(hist["counts"], dtype=float)
    nbins = len(counts)
    edges = np.linspace(xmin, xmax, nbins + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])
    dx = (xmax - xmin) / max(1, nbins)
    n_in = int(np.sum(counts))
    density = counts / max(1.0, n_in * dx)
    return edges, centers, density, n_in


def _get_stratum(data: Dict[str, Any], group: str, slc: str, param: str) -> Optional[Dict[str, Any]]:
    return ((data.get("strata") or {}).get(group) or {}).get(slc, {}).get(param)


def _safe_float(val: Any, default: float = np.nan) -> float:
    if val is None:
        return default
    try:
        v = float(val)
        return v if np.isfinite(v) else default
    except (TypeError, ValueError):
        return default


def _primary_muon_group(data: Dict[str, Any]) -> str:
    """Select the highest-statistics pure 3-station muon group (prefers 100047+100048 if 210010 is low-yield)."""
    n_210 = int((_get_stratum(data, "210010", "pure_3st", "dphi") or {}).get("n", 0))
    n_47 = int((_get_stratum(data, "100047+100048", "pure_3st", "dphi") or {}).get("n", 0))
    if n_210 >= 2000:
        return "210010"
    if n_47 > 0:
        return "100047+100048"
    return "210010"


# ---------------------------------------------------------------------------
# Figure 1: dphi_A & dtheta_A residuals (linear + log-y) + Gaussian/Student-t/2-GMM
# ---------------------------------------------------------------------------
def make_s09_fig01(data: Dict[str, Any], out_dir: Path) -> Dict[str, Any]:
    apply_style()
    fig = plt.figure(figsize=(15.4, 9.2))
    gs = GridSpec(2, 2, figure=fig, left=0.065, right=0.975, top=0.885, bottom=0.088, wspace=0.20, hspace=0.28)

    mu_prim = _primary_muon_group(data)
    mu_sec = "100116+100117" if mu_prim == "100047+100048" else "100047+100048"
    row_specs = [
        (0, "dphi", r"$\Delta\phi_A = \phi_{\mathrm{seed}} - \phi_{\mathrm{true}}$ [mrad]", (-0.55, 0.55), (-6.0, 6.0), r"$\Delta\phi_A$ (Fine Vertical Bending)"),
        (1, "dtheta", r"$\Delta\theta_A = \theta_{\mathrm{seed}} - \theta_{\mathrm{true}}$ [mrad]", (-2.2, 2.2), (-6.0, 6.0), r"$\Delta\theta_A$ (Coarse Horizontal Stereo)"),
    ]
    log_groups = [mu_prim, mu_sec, "110038", "110033+110051"]
    stats_out: Dict[str, Any] = {"primary_muon_group": mu_prim}

    for row_idx, param, xlabel, lin_xlim, log_xlim, title_p in row_specs:
        ax_lin = fig.add_subplot(gs[row_idx, 0])
        ax_log = fig.add_subplot(gs[row_idx, 1])

        st_mu = _get_stratum(data, mu_prim, "pure_3st", param)
        st_ap = _get_stratum(data, "110038", "pure_3st", param)

        # ---- Left: Linear core zoom (primary high-stats mu + 110038 A' + 3 fits on primary mu) ----
        ymax_lin = 0.2
        for grp, st_obj, alpha_fill in [(mu_prim, st_mu, 0.16), ("110038", st_ap, 0.12)]:
            if not st_obj or not st_obj.get("hist", {}).get("counts"):
                continue
            edges, _, dens, _ = _hist_density(st_obj["hist"], scale_x=1e3)
            gs_st = GROUP_STYLE[grp]
            ax_lin.fill_between(edges[:-1], 0.0, dens, step="post", color=gs_st["color"], alpha=alpha_fill, zorder=2)
            ax_lin.step(
                edges, np.concatenate([dens, dens[-1:]]), where="post",
                color=gs_st["color"], lw=1.35,
                label=f"{gs_st['short']} (IQR={_safe_float(st_obj.get('iqr68'))*1e6:.0f} urad)",
                zorder=4,
            )
            in_win = (0.5 * (edges[:-1] + edges[1:]) >= lin_xlim[0]) & (0.5 * (edges[:-1] + edges[1:]) <= lin_xlim[1])
            if np.any(in_win):
                ymax_lin = max(ymax_lin, float(np.nanmax(dens[in_win])))

        if st_mu and st_mu.get("fits"):
            fits = st_mu["fits"]
            x_mrad = np.linspace(lin_xlim[0], lin_xlim[1], 600)
            x_rad = x_mrad * 1e-3
            n_fit = max(1, int(fits.get("n_fitted", st_mu.get("n", 1))))

            gc = fits.get("gaussian_core") or {}
            if _safe_float(gc.get("sigma"), 0.0) > 0:
                f_core = min(1.0, max(0.05, int(gc.get("n_in_core", n_fit)) / (0.9545 * n_fit)))
                y_gc = f_core * _norm_pdf(x_rad, gc["mu"], gc["sigma"]) * 1e-3
                ymax_lin = max(ymax_lin, float(np.nanmax(y_gc)))
                ax_lin.plot(x_mrad, y_gc, "k--", lw=1.35, label=f"Core Gauss (σ={gc['sigma']*1e6:.0f} urad)", zorder=6)

            st_t = fits.get("student_t") or {}
            if _safe_float(st_t.get("scale"), 0.0) > 0 and _safe_float(st_t.get("df"), 0.0) > 0:
                y_t = _student_t_pdf(x_rad, st_t["df"], st_t["loc"], st_t["scale"]) * 1e-3
                ymax_lin = max(ymax_lin, float(np.nanmax(y_t)))
                ax_lin.plot(x_mrad, y_t, color="#1b8a2a", ls="-", lw=1.55, label=f"Student-t (ν={st_t['df']:.2f}, s={st_t['scale']*1e6:.0f} urad)", zorder=7)

            gm = fits.get("gmm2") or {}
            if _safe_float(gm.get("sigma1"), 0.0) > 0 and _safe_float(gm.get("sigma2"), 0.0) > 0:
                y_gmm = _gmm2_pdf(x_rad, gm["w"], gm["mu1"], gm["sigma1"], gm["mu2"], gm["sigma2"]) * 1e-3
                ymax_lin = max(ymax_lin, float(np.nanmax(y_gmm)))
                ax_lin.plot(
                    x_mrad, y_gmm, color="#882255", ls="-.", lw=1.45,
                    label=f"2-GMM (w={gm['w']:.2f}, σ1={gm['sigma1']*1e6:.0f}, σ2={gm['sigma2']*1e6:.0f})",
                    zorder=8,
                )

            stats_out[f"{param}_{mu_prim}"] = {
                "n": int(st_mu.get("n", 0)),
                "iqr68_urad": round(_safe_float(st_mu.get("iqr68")) * 1e6, 2),
                "sigma_core_urad": round(_safe_float(gc.get("sigma")) * 1e6, 2),
                "student_t_df": round(_safe_float(st_t.get("df")), 3),
                "delta_bic_t": round(_safe_float(st_t.get("delta_bic_vs_gauss")), 1),
                "delta_bic_gmm2": round(_safe_float(gm.get("delta_bic_vs_gauss")), 1),
                "r_3sigma": round(_safe_float(st_mu.get("r_3sigma")), 2),
                "r_5sigma": round(_safe_float(st_mu.get("r_5sigma")), 1),
            }

        ax_lin.set_xlim(*lin_xlim)
        ax_lin.set_ylim(0.0, ymax_lin * 1.24)
        ax_lin.set_xlabel(xlabel)
        ax_lin.set_ylabel(r"Probability Density [$\mathrm{mrad}^{-1}$]")
        ax_lin.xaxis.set_minor_locator(AutoMinorLocator(5))
        ax_lin.yaxis.set_minor_locator(AutoMinorLocator(5))
        ax_lin.tick_params(axis="both", which="both", direction="in", top=True, right=True)
        ax_lin.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
        format_faser_header(
            ax_lin,
            subtitle=f"{title_p} — Core (Linear)",
            right_text="pure 3-st, 50 μrad bins" if param == "dphi" else "pure 3-station",
            fontsize=9.3,
            right_fontsize=7.6,
        )
        combine_legend(ax_lin, loc="upper right", fontsize=7.0)

        # ---- Right: Log-y full tail view across 4 species groups + Gaussian vs Student-t ----
        ymax_log = 1.0
        ymin_log = 1e-4
        for grp in log_groups:
            st_obj = _get_stratum(data, grp, "pure_3st", param)
            if not st_obj or not st_obj.get("hist", {}).get("counts"):
                continue
            edges, _, dens, _ = _hist_density(st_obj["hist"], scale_x=1e3)
            pos = dens > 0
            if np.any(pos):
                ymax_log = max(ymax_log, float(np.nanmax(dens[pos])))
                ymin_log = min(ymin_log, float(np.nanpercentile(dens[pos], 5)))
            gs_st = GROUP_STYLE[grp]
            safe_d = np.where(dens > 0, dens, 1e-7)
            ax_log.step(
                edges, np.concatenate([safe_d, safe_d[-1:]]), where="post",
                color=gs_st["color"], lw=1.25, alpha=0.92,
                label=f"{gs_st['short']} (R3σ={_safe_float(st_obj.get('r_3sigma')):.1f}x, ν={_safe_float((st_obj.get('fits') or {}).get('student_t', {}).get('df')):.2f})",
                zorder=4,
            )

        if st_mu and st_mu.get("fits"):
            fits = st_mu["fits"]
            x_mrad = np.linspace(log_xlim[0], log_xlim[1], 700)
            x_rad = x_mrad * 1e-3
            n_fit = max(1, int(fits.get("n_fitted", st_mu.get("n", 1))))
            gc = fits.get("gaussian_core") or {}
            mu_lbl = GROUP_STYLE[mu_prim]["short"]
            if _safe_float(gc.get("sigma"), 0.0) > 0:
                f_core = min(1.0, max(0.05, int(gc.get("n_in_core", n_fit)) / (0.9545 * n_fit)))
                y_gc = f_core * _norm_pdf(x_rad, gc["mu"], gc["sigma"]) * 1e-3
                ax_log.plot(x_mrad, np.maximum(y_gc, 1e-12), "k--", lw=1.35, label=f"{mu_lbl} Core Gaussian", zorder=6)
            st_t = fits.get("student_t") or {}
            if _safe_float(st_t.get("scale"), 0.0) > 0 and _safe_float(st_t.get("df"), 0.0) > 0:
                y_t = _student_t_pdf(x_rad, st_t["df"], st_t["loc"], st_t["scale"]) * 1e-3
                ax_log.plot(x_mrad, np.maximum(y_t, 1e-12), color="#111111", ls=":", lw=1.5, label=f"{mu_lbl} Student-t MLE", zorder=7)

        ax_log.set_xlim(*log_xlim)
        ax_log.set_yscale("log")
        ax_log.set_ylim(max(5e-5, ymin_log * 0.4), ymax_log * 4.5)
        ax_log.set_xlabel(xlabel)
        ax_log.set_ylabel(r"Probability Density [$\mathrm{mrad}^{-1}$]")
        ax_log.xaxis.set_minor_locator(AutoMinorLocator(5))
        ax_log.tick_params(axis="both", which="both", direction="in", top=True, right=True)
        ax_log.grid(axis="y", which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
        format_faser_header(ax_log, subtitle=f"{title_p} — Heavy Tails (Log-Y)", right_text="[-6, +6] mrad", fontsize=9.3, right_fontsize=7.8)
        combine_legend(ax_log, loc="upper right", fontsize=6.9)

    add_figure_banners(
        fig,
        title="S09-FIG01: Rotated Seed Angular Residuals (Delta phi_A, Delta theta_A) — Gaussian Core vs Heavy Tails",
        scope_line=_s09_scope_line(data),
        footer_line=f"{S09_FOOTNOTE} | Core Gauss fails heavy tails; Student-t & 2-GMM capture MCS + bremsstrahlung",
        title_y=0.980, scope_y=0.946, footer_y=0.010, footer_fontsize=7.3,
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_seed_fig01_angular_residuals_and_fits")
    return {
        "fig_id": "s09_seed_fig01",
        "suite": "S09-Phase2",
        "title": "Rotated Seed Angular Residuals & Non-Gaussian Model Fits",
        "png": str(png_path),
        "pdf": str(pdf_path),
        "stats": stats_out,
    }


# ---------------------------------------------------------------------------
# Figure 2: Normal Q-Q plots, Student-t nu, excess kurtosis, and R_3sigma/R_5sigma
# ---------------------------------------------------------------------------
def make_s09_fig02(data: Dict[str, Any], out_dir: Path) -> Dict[str, Any]:
    apply_style()
    fig = plt.figure(figsize=(15.4, 9.0))
    gs = GridSpec(2, 2, figure=fig, left=0.068, right=0.975, top=0.885, bottom=0.100, wspace=0.22, hspace=0.31)

    mu_prim = _primary_muon_group(data)
    mu_sec = "100116+100117" if mu_prim == "100047+100048" else "100047+100048"
    qq_groups = [mu_prim, mu_sec, "110038", "110033+110051", "100130"]

    # Top row: Normal Q-Q plots for dphi and dtheta
    for col_idx, (param, sub) in enumerate([
        ("dphi", r"Normal Q-Q Plot: $\Delta\phi_A$ (Fine Vertical)"),
        ("dtheta", r"Normal Q-Q Plot: $\Delta\theta_A$ (Coarse Stereo)"),
    ]):
        ax = fig.add_subplot(gs[0, col_idx])
        ax.plot([-4.5, 4.5], [-4.5, 4.5], "k--", lw=1.1, label="Exact Gaussian (y = x)", zorder=2)
        y_abs_max = 6.0
        for grp in qq_groups:
            st_obj = _get_stratum(data, grp, "pure_3st", param)
            if not st_obj or not st_obj.get("qq"):
                continue
            zt = np.asarray(st_obj["qq"].get("z_theo", []), dtype=float)
            ze = np.asarray(st_obj["qq"].get("z_emp_iqr", []), dtype=float)
            valid = np.isfinite(zt) & np.isfinite(ze)
            if not np.any(valid):
                continue
            gs_st = GROUP_STYLE[grp]
            # Clip display gracefully at +/- 18 sigma so all species stay comparable
            ze_c = np.clip(ze[valid], -18.0, 18.0)
            y_abs_max = max(y_abs_max, min(18.0, float(np.nanpercentile(np.abs(ze_c), 96)) * 1.15))
            ax.plot(
                zt[valid], ze_c, marker=gs_st["marker"], ms=3.2, lw=1.25,
                color=gs_st["color"], label=gs_st["short"], zorder=4,
            )
        ylim_qq = min(18.0, max(7.0, float(np.ceil(y_abs_max / 2.0) * 2.0)))
        ax.set_xlim(-4.6, 4.6)
        ax.set_ylim(-ylim_qq, ylim_qq)
        ax.set_xlabel(r"Theoretical Normal Quantile $z_{\mathrm{theo}}$")
        ax.set_ylabel(r"Empirical $(r - \mathrm{med}) / \sigma_{\mathrm{IQR68}}$")
        ax.xaxis.set_minor_locator(AutoMinorLocator(5))
        ax.yaxis.set_minor_locator(AutoMinorLocator(4))
        ax.tick_params(axis="both", which="both", direction="in", top=True, right=True)
        ax.grid(True, color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
        format_faser_header(ax, subtitle=sub, right_text="pure 3-station", fontsize=9.3, right_fontsize=7.8)
        combine_legend(ax, loc="upper left", fontsize=7.3)

    # Bottom row categories: 6 species (pure_3st) + primary high-stats muon topology/purity slices
    prim_short = "100047+48" if mu_prim == "100047+100048" else "210010"
    cat_specs = [
        ("100047+100048", "pure_3st", "100047+48\npure 3st"),
        ("100116+100117", "pure_3st", "100116+17\npure 3st"),
        ("210010", "pure_3st", "210010\npure 3st"),
        ("110038", "pure_3st", "110038 A'\npure 3st"),
        ("110033+110051", "pure_3st", "110033+51\npure 3st"),
        ("100130", "pure_3st", "100130 Ks\npure 3st"),
        (mu_prim, "impure_3st", f"{prim_short}\nimpure"),
        (mu_prim, "2st", f"{prim_short}\n2-station"),
    ]
    x_pos = np.arange(len(cat_specs), dtype=float)
    labels = [c[2] for c in cat_specs]

    # Bottom-Left: Student-t df (nu) and Excess Kurtosis (kappa_4)
    ax_bl = fig.add_subplot(gs[1, 0])
    nu_phi, nu_th, kurt_phi, kurt_th = [], [], [], []
    for grp, slc, _ in cat_specs:
        sp = _get_stratum(data, grp, slc, "dphi") or {}
        st = _get_stratum(data, grp, slc, "dtheta") or {}
        nu_phi.append(_safe_float((sp.get("fits") or {}).get("student_t", {}).get("df")))
        nu_th.append(_safe_float((st.get("fits") or {}).get("student_t", {}).get("df")))
        kurt_phi.append(max(0.05, _safe_float(sp.get("excess_kurtosis_q995"), np.nan)))
        kurt_th.append(max(0.05, _safe_float(st.get("excess_kurtosis_q995"), np.nan)))

    ax_bl.plot(x_pos - 0.14, nu_phi, "o", color=DIAG_PALETTE[0], ms=6.2, label=r"Student-$t\ \nu$ ($\Delta\phi_A$)", zorder=5)
    ax_bl.plot(x_pos + 0.14, nu_th, "s", color=DIAG_PALETTE[2], ms=5.8, label=r"Student-$t\ \nu$ ($\Delta\theta_A$)", zorder=5)
    ax_bl.plot(x_pos - 0.14, kurt_phi, "^", color=DIAG_PALETTE[1], mfc="white", ms=6.2, label=r"Excess kurtosis $\kappa_4$ ($\Delta\phi_A$)", zorder=6)
    ax_bl.plot(x_pos + 0.14, kurt_th, "D", color=DIAG_PALETTE[3], mfc="white", ms=5.5, label=r"Excess kurtosis $\kappa_4$ ($\Delta\theta_A$)", zorder=6)
    ax_bl.axvline(5.5, color="#888888", ls="--", lw=0.85)
    ax_bl.axhline(30.0, color="#666666", ls=":", lw=0.85)
    ax_bl.text(
        0.02, 0.94,
        r"Gaussian limit: $\nu \to \infty,\ \kappa_4 = 0$" + "\n" + r"(Off-scale: near-Gauss $\kappa_4(\Delta\theta_A)\approx 0$ & impure $\nu>10^3$)",
        transform=ax_bl.transAxes, fontsize=6.9, va="top", color="#333333",
    )
    ax_bl.set_yscale("log")
    ax_bl.set_ylim(0.3, 400.0)
    ax_bl.set_xticks(x_pos)
    ax_bl.set_xticklabels(labels, fontsize=7.2)
    ax_bl.set_ylabel(r"Student-$t$ $\nu$  /  Excess Kurtosis $\kappa_4$ (Q99.5)")
    ax_bl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_bl.grid(axis="y", which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_bl, subtitle=r"Tail Index $\nu$ & Excess Kurtosis $\kappa_4$", right_text="Species | Topology", fontsize=9.2, right_fontsize=7.6)
    combine_legend(ax_bl, loc="lower left", ncol=2, fontsize=6.9)

    # Bottom-Right: Excess tail enrichment ratios R_3sigma & R_5sigma
    ax_br = fig.add_subplot(gs[1, 1])
    r3_phi, r3_th, r5_phi, r5_th = [], [], [], []
    tail_stats: Dict[str, Any] = {}
    for grp, slc, _ in cat_specs:
        sp = _get_stratum(data, grp, slc, "dphi") or {}
        st = _get_stratum(data, grp, slc, "dtheta") or {}
        r3p, r3t = _safe_float(sp.get("r_3sigma")), _safe_float(st.get("r_3sigma"))
        r5p, r5t = _safe_float(sp.get("r_5sigma")), _safe_float(st.get("r_5sigma"))
        r3_phi.append(r3p)
        r3_th.append(r3t)
        r5_phi.append(r5p)
        r5_th.append(r5t)
        tail_stats[f"{grp}_{slc}"] = {"r3_dphi": round(r3p, 2) if np.isfinite(r3p) else None, "r5_dphi": round(r5p, 1) if np.isfinite(r5p) else None}

    w = 0.20
    ax_br.bar(x_pos - 1.5 * w, np.nan_to_num(r3_phi, nan=0.0), width=w, color=DIAG_PALETTE[0], edgecolor="#222", lw=0.4, label=r"$R_{3\sigma}$ ($\Delta\phi_A$)", zorder=4)
    ax_br.bar(x_pos - 0.5 * w, np.nan_to_num(r3_th, nan=0.0), width=w, color=DIAG_PALETTE[2], edgecolor="#222", lw=0.4, label=r"$R_{3\sigma}$ ($\Delta\theta_A$)", zorder=4)
    ax_br.bar(x_pos + 0.5 * w, np.nan_to_num(r5_phi, nan=0.0), width=w, color=DIAG_PALETTE[1], edgecolor="#222", lw=0.4, label=r"$R_{5\sigma}$ ($\Delta\phi_A$)", zorder=4)
    ax_br.bar(x_pos + 1.5 * w, np.nan_to_num(r5_th, nan=0.0), width=w, color=DIAG_PALETTE[3], edgecolor="#222", lw=0.4, label=r"$R_{5\sigma}$ ($\Delta\theta_A$)", zorder=4)
    ax_br.axhline(1.0, color="#111111", ls="--", lw=1.0, zorder=5)
    ax_br.axvline(5.5, color="#888888", ls="--", lw=0.85)
    ax_br.set_yscale("log")
    all_r = [v for v in r3_phi + r3_th + r5_phi + r5_th if np.isfinite(v) and v > 0]
    rmax = max(1e4, max(all_r) * 3.5) if all_r else 1e5
    ax_br.set_ylim(0.5, rmax)
    ax_br.set_xticks(x_pos)
    ax_br.set_xticklabels(labels, fontsize=7.2)
    ax_br.set_ylabel(r"Excess Tail Ratio vs Gaussian ($R=1$ = Normal)")
    ax_br.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_br.grid(axis="y", which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_br, subtitle=r"Tail Enrichment $R_{3\sigma}$ & $R_{5\sigma}$", right_text="Dashed = Gaussian (1.0)", fontsize=9.2, right_fontsize=7.6)
    combine_legend(ax_br, loc="upper left", ncol=2, fontsize=7.0)

    add_figure_banners(
        fig,
        title="S09-FIG02: Formal Non-Gaussianity Diagnostics — Normal Q-Q, Student-t nu, Kurtosis & Tail Ratios",
        scope_line=_s09_scope_line(data),
        footer_line=f"{S09_FOOTNOTE} | R_3sigma = P(|r-med|>3*sig_core)/0.00270; R_5sigma = P(|r-med|>5*sig_core)/5.73e-7",
        title_y=0.980, scope_y=0.946, footer_y=0.010, footer_fontsize=7.3,
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_seed_fig02_nongaussianity_qq_and_tails")
    return {
        "fig_id": "s09_seed_fig02",
        "suite": "S09-Phase2",
        "title": "Non-Gaussianity Diagnostics: Normal Q-Q, Student-t nu & Tail Enrichment",
        "png": str(png_path),
        "pdf": str(pdf_path),
        "stats": tail_stats,
    }


# ---------------------------------------------------------------------------
# Figure 3: Momentum scaling, charge-signed circle-fit bias & central vs edge
# ---------------------------------------------------------------------------
def make_s09_fig03(data: Dict[str, Any], out_dir: Path) -> Dict[str, Any]:
    apply_style()
    fig = plt.figure(figsize=(15.4, 9.2))
    gs = GridSpec(2, 2, figure=fig, left=0.068, right=0.975, top=0.885, bottom=0.088, wspace=0.22, hspace=0.29)

    ana = data.get("analytical_reference_69") or {}
    p_ana = np.asarray(ana.get("p_grid_gev", []), dtype=float)
    mu_prim = _primary_muon_group(data)
    mu_sec = "100116+100117" if mu_prim == "100047+100048" else "100047+100048"
    p_groups = [mu_prim, mu_sec, "110038", "100130"]
    fit_stats: Dict[str, Any] = {"primary_muon_group": mu_prim}

    # Top row: sigma_IQR68(dphi) and sigma_IQR68(dtheta) vs p_true
    for col_idx, (param, sub, ana_c_key, ana_e_key, ylim_urad) in enumerate([
        ("dphi", r"$\sigma_{\mathrm{IQR68}}(\Delta\phi_A)$ vs $p_{\mathrm{true}}$", "sigma_phi_central_rad", "sigma_phi_edge_rad", (12.0, 5000.0)),
        ("dtheta", r"$\sigma_{\mathrm{IQR68}}(\Delta\theta_A)$ vs $p_{\mathrm{true}}$", "sigma_theta_central_rad", "sigma_theta_edge_rad", (100.0, 5000.0)),
    ]):
        ax = fig.add_subplot(gs[0, col_idx])
        if p_ana.size > 0 and ana.get(ana_c_key) and ana.get(ana_e_key):
            yc = np.asarray(ana[ana_c_key], dtype=float) * 1e6
            ye = np.asarray(ana[ana_e_key], dtype=float) * 1e6
            ax.fill_between(p_ana, yc, ye, color="#dddddd", alpha=0.45, label=r"Analytical #69 (2.1-21.5% $X_0$)", zorder=1)
            ax.plot(p_ana, yc, color="#555555", ls="--", lw=1.0, zorder=2)

        for grp in p_groups:
            md = (((data.get("momentum_dependence") or {}).get(grp) or {}).get("pure_3st") or {}).get(param)
            if not md or not md.get("bins"):
                continue
            bins = md["bins"]
            px = np.array([_safe_float(b.get("p_median")) for b in bins], dtype=float)
            sy = np.array([_safe_float(b.get("iqr68")) * 1e6 for b in bins], dtype=float)
            se = np.array([_safe_float(b.get("iqr68_err"), 0.0) * 1e6 for b in bins], dtype=float)
            nn = np.array([int(b.get("n", 0)) for b in bins], dtype=int)
            ok = (nn >= 30) & np.isfinite(px) & (px > 0) & np.isfinite(sy) & (sy > 0)
            if not np.any(ok):
                continue
            gs_st = GROUP_STYLE[grp]
            ax.errorbar(
                px[ok], sy[ok], yerr=np.maximum(se[ok], 0.0),
                fmt=gs_st["marker"] + "-", color=gs_st["color"], markersize=4.8,
                lw=1.15, elinewidth=0.9, label=gs_st["short"], zorder=5,
            )
            if grp == mu_prim and md.get("quadrature_fit"):
                qf = md["quadrature_fit"]
                a_v, b_v = _safe_float(qf.get("a")), _safe_float(qf.get("b_gev"))
                if np.isfinite(a_v) and np.isfinite(b_v):
                    p_line = np.geomspace(12.0, 3500.0, 200)
                    y_line = np.hypot(a_v, b_v / p_line) * 1e6
                    ax.plot(
                        p_line, y_line, "k-", lw=1.4,
                        label=rf"{GROUP_STYLE[mu_prim]['short']} fit: $a={a_v*1e6:.0f}\,\mu\mathrm{{rad}},\ b={b_v*1e3:.1f}\,\mathrm{{mrad\cdot GeV}}$",
                        zorder=6,
                    )
                    fit_stats[f"quad_{param}_{mu_prim}"] = {"a_urad": round(a_v * 1e6, 2), "b_mrad_gev": round(b_v * 1e3, 3)}

        ax.axhline(290.0, color="#c62828", ls=":", lw=1.1, label=r"CKF2Config $\sigma_\theta = 290\,\mu\mathrm{rad}$", zorder=3)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlim(8.0, 4500.0)
        ax.set_ylim(*ylim_urad)
        ax.set_xlabel(r"Truth Momentum $p_{\mathrm{true}}$ [GeV]")
        ax.set_ylabel(r"Seed Angular Resolution $\sigma_{\mathrm{IQR68}}$ [$\mu$rad]")
        ax.tick_params(axis="both", which="both", direction="in", top=True, right=True)
        ax.grid(True, which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
        format_faser_header(ax, subtitle=sub, right_text="pure 3-station", fontsize=9.3, right_fontsize=7.8)
        combine_legend(ax, loc="upper right", fontsize=6.8)

    # Bottom-Left: Charge-signed circle-fit bias med(dphi | q=+/-1, p)
    ax_bl = fig.add_subplot(gs[1, 0])
    c_range = ana.get("circle_bias_mev_range") or [6.8, 12.0]
    p_b = np.geomspace(12.0, 3500.0, 200)
    # Analytical +/- (6.8..12.0 MeV) / p in urad -> (MeV / 1000 GeV) * 1e6 = MeV * 1000 / p_GeV
    for sign, col_band in [(+1.0, "#f8d7da"), (-1.0, "#cfe2ff")]:
        ax_bl.fill_between(
            p_b, sign * (c_range[0] * 1e3 / p_b), sign * (c_range[1] * 1e3 / p_b),
            color=col_band, alpha=0.40, zorder=1,
        )
    ax_bl.axhline(0.0, color=COLORS["ref_line"], ls="--", lw=0.9, zorder=2)

    bias_y_max = 150.0
    for grp, mk_p, mk_n, mfc_flag in [("100047+100048", "o", "s", True), ("100116+100117", "^", "v", False)]:
        cb = (((data.get("charge_bias_vs_p") or {}).get(grp) or {}).get("pure_3st") or {}).get("dphi")
        if not cb:
            continue
        for q_key, q_lbl, col, mk in [("pos_bins", "q=+1", COLORS["mc"], mk_p), ("neg_bins", "q=-1", COLORS["data"], mk_n)]:
            bins = cb.get(q_key) or []
            px = np.array([_safe_float(b.get("p_median")) for b in bins], dtype=float)
            my = np.array([_safe_float(b.get("median")) * 1e6 for b in bins], dtype=float)
            me = np.array([_safe_float(b.get("median_err"), 0.0) * 1e6 for b in bins], dtype=float)
            nn = np.array([int(b.get("n", 0)) for b in bins], dtype=int)
            ok = (nn >= 30) & np.isfinite(px) & (px > 0) & np.isfinite(my)
            if not np.any(ok):
                continue
            bias_y_max = max(bias_y_max, float(np.nanpercentile(np.abs(my[ok]), 95)) * 1.35)
            ax_bl.errorbar(
                px[ok], my[ok], yerr=np.maximum(me[ok], 0.0),
                fmt=mk, color=col, markerfacecolor=col if mfc_flag else "white",
                markersize=5.0, elinewidth=0.9, label=f"{GROUP_STYLE[grp]['short']} ({q_lbl})", zorder=5,
            )
        if grp == "100047+100048" and cb.get("linear_fit"):
            lf = cb["linear_fit"]
            c0, c1 = _safe_float(lf.get("c0")), _safe_float(lf.get("c1_gev"))
            if np.isfinite(c0) and np.isfinite(c1):
                ax_bl.plot(p_b, (c0 + c1 / p_b) * 1e6, "-", color=COLORS["mc"], lw=1.25, label=rf"Fit: $c_1 = {c1*1e3:+.2f}\ \mathrm{{MeV}}$", zorder=6)
                ax_bl.plot(p_b, (c0 - c1 / p_b) * 1e6, "-", color=COLORS["data"], lw=1.25, zorder=6)
                fit_stats["charge_bias_c1_mev"] = round(c1 * 1e3, 3)

    ymax_b = min(900.0, max(200.0, float(np.ceil(bias_y_max / 50.0) * 50.0)))
    ax_bl.set_xscale("log")
    ax_bl.set_xlim(10.0, 4000.0)
    ax_bl.set_ylim(-ymax_b, ymax_b)
    ax_bl.set_xlabel(r"Truth Momentum $p_{\mathrm{true}}$ [GeV]")
    ax_bl.set_ylabel(r"Signed Median $\mathrm{med}(\Delta\phi_A \mid q, p)$ [$\mu$rad]")
    ax_bl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_bl.grid(True, which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_bl, subtitle=r"Charge-Signed Circle-Fit Tangent Bias ($\Delta\phi_A$)", right_text=r"Bands: $\pm$(6.8-12) MeV/p", fontsize=9.1, right_fontsize=7.4)
    combine_legend(ax_bl, loc="upper right", ncol=2, fontsize=6.7)

    # Bottom-Right: Central (<60 mm, 2.1% X0) vs Edge (>=60 mm, up to 21.5% X0) on primary high-stats muon group
    ax_br = fig.add_subplot(gs[1, 1])
    reg = ((data.get("region_split") or {}).get(mu_prim) or {}).get("pure_3st") or {}
    reg_specs = [
        ("central", "dphi", r"Central (<60 mm): $\Delta\phi_A$", DIAG_PALETTE[0], "o", "-"),
        ("edge", "dphi", r"Edge ($\geq$60 mm): $\Delta\phi_A$", DIAG_PALETTE[1], "D", "--"),
        ("central", "dtheta", r"Central (<60 mm): $\Delta\theta_A$", DIAG_PALETTE[2], "s", "-"),
        ("edge", "dtheta", r"Edge ($\geq$60 mm): $\Delta\theta_A$", DIAG_PALETTE[3], "^", "--"),
    ]
    for rkey, pkey, lbl, col, mk, ls in reg_specs:
        bins = ((reg.get(rkey) or {}).get(pkey) or {}).get("p_bins") or []
        px = np.array([_safe_float(b.get("p_median")) for b in bins], dtype=float)
        sy = np.array([_safe_float(b.get("iqr68")) * 1e6 for b in bins], dtype=float)
        se = np.array([_safe_float(b.get("iqr68_err"), 0.0) * 1e6 for b in bins], dtype=float)
        nn = np.array([int(b.get("n", 0)) for b in bins], dtype=int)
        ok = (nn >= 30) & np.isfinite(px) & (px > 0) & np.isfinite(sy) & (sy > 0)
        if np.any(ok):
            ax_br.errorbar(
                px[ok], sy[ok], yerr=np.maximum(se[ok], 0.0),
                fmt=mk + ls, color=col, markersize=4.8, lw=1.25, elinewidth=0.9, label=lbl, zorder=5,
            )

    if p_ana.size > 0 and ana.get("sigma_phi_central_rad") and ana.get("sigma_phi_edge_rad"):
        ax_br.plot(p_ana, np.asarray(ana["sigma_phi_central_rad"]) * 1e6, color="#333333", ls=":", lw=1.0, label=r"Analytical #69 $\phi_A$ ($2.1\% / 21.5\%\,X_0$)")
        ax_br.plot(p_ana, np.asarray(ana["sigma_phi_edge_rad"]) * 1e6, color="#333333", ls=":", lw=1.0)

    ax_br.set_xscale("log")
    ax_br.set_yscale("log")
    ax_br.set_xlim(10.0, 4000.0)
    ax_br.set_ylim(15.0, 4500.0)
    ax_br.set_xlabel(r"Truth Momentum $p_{\mathrm{true}}$ [GeV]")
    ax_br.set_ylabel(rf"{GROUP_STYLE[mu_prim]['short']} Resolution $\sigma_{{\mathrm{{IQR68}}}}$ [$\mu$rad]")
    ax_br.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_br.grid(True, which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_br, subtitle=r"Material Region Split: Central vs Outer Edge", right_text=f"{mu_prim} pure 3-st", fontsize=9.2, right_fontsize=7.8)
    combine_legend(ax_br, loc="upper right", fontsize=6.9)

    add_figure_banners(
        fig,
        title="S09-FIG03: Momentum Scaling, Charge-Signed Circle-Fit Bias & Material Region Split",
        scope_line=_s09_scope_line(data),
        footer_line=f"{S09_FOOTNOTE} | Analytical curves from #69; quadrature model sqrt(a^2 + (b/p)^2)",
        title_y=0.980, scope_y=0.946, footer_y=0.010, footer_fontsize=7.3,
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_seed_fig03_momentum_scaling_bias_and_material")
    return {
        "fig_id": "s09_seed_fig03",
        "suite": "S09-Phase2",
        "title": "Momentum Scaling, Charge-Signed Bias & Material Region Split",
        "png": str(png_path),
        "pdf": str(pdf_path),
        "stats": fit_stats,
    }


# ---------------------------------------------------------------------------
# Figure 4: 5-parameter CKF convention, dual-bound sigma_phi coverage & truth closure
# ---------------------------------------------------------------------------
def make_s09_fig04(data: Dict[str, Any], out_dir: Path) -> Dict[str, Any]:
    apply_style()
    fig = plt.figure(figsize=(15.6, 9.2))
    gs = GridSpec(2, 2, figure=fig, left=0.072, right=0.975, top=0.885, bottom=0.088, wspace=0.22, hspace=0.30)

    # ---- Top-Left: All 5 parameters empirical scale / CKF2Config base sigma ----
    ax_tl = fig.add_subplot(gs[0, 0])
    pdefs = (data.get("definitions") or {}).get("parameters") or {}
    param_keys = ["dloc0", "dloc1", "dphi", "dtheta", "dqop"]
    param_labels = [
        "loc0 (y_F)\nσ_ckf=19 μm",
        "loc1 (x_F)\nσ_ckf=0.9 mm",
        "phi_A (t_y)\nσ_ckf=33 mrad!",
        "theta_A (t_x)\nσ_ckf=0.29 mrad",
        "q/p\nσ_ckf=1e-4",
    ]
    y_idx = np.arange(len(param_keys))[::-1].astype(float)
    mu_prim = _primary_muon_group(data)
    mu_lbl = GROUP_STYLE[mu_prim]["short"]
    ratio_specs = [
        (mu_prim, "iqr68", +0.20, "o", DIAG_PALETTE[0], None, f"{mu_lbl}: IQR68 / σ_ckf"),
        (mu_prim, "q95_half", +0.06, "s", DIAG_PALETTE[2], None, f"{mu_lbl}: (Q95/2) / σ_ckf"),
        ("110038", "iqr68", -0.08, "D", DIAG_PALETTE[1], None, "110038 A': IQR68 / σ_ckf"),
        ("110038", "q95_half", -0.22, "^", DIAG_PALETTE[3], "white", "110038 A': (Q95/2) / σ_ckf"),
    ]
    conv_stats: Dict[str, Any] = {}
    for grp, metric, dy, mk, col, mfc, lbl in ratio_specs:
        xs = []
        for pk in param_keys:
            ckf_s = _safe_float((pdefs.get(pk) or {}).get("ckf_sigma_current"), 1.0)
            st_obj = _get_stratum(data, grp, "pure_3st", pk) or {}
            raw_v = _safe_float(st_obj.get("iqr68")) if metric == "iqr68" else 0.5 * _safe_float(st_obj.get("q95"))
            val = raw_v / max(ckf_s, 1e-12)
            xs.append(val)
            if metric == "iqr68":
                conv_stats[f"{grp}_{pk}_iqr_over_ckf"] = round(val, 5) if np.isfinite(val) else None
        xs_arr = np.asarray(xs, dtype=float)
        ok = np.isfinite(xs_arr) & (xs_arr > 0)
        if np.any(ok):
            ax_tl.plot(
                xs_arr[ok], y_idx[ok] + dy, linestyle="none", marker=mk, color=col,
                markerfacecolor=col if mfc is None else mfc, markersize=6.0, label=lbl, zorder=5,
            )

    ax_tl.axvline(1.0, color="#111111", ls="--", lw=1.0, zorder=2)
    ax_tl.axvspan(0.3, 3.0, color="#e8f5e9", alpha=0.55, zorder=1, label="Physical convention [0.3x, 3x]")
    ax_tl.set_xscale("log")
    ax_tl.set_xlim(5e-4, 50.0)
    ax_tl.set_ylim(-0.6, len(param_keys) - 0.4)
    ax_tl.set_yticks(y_idx)
    ax_tl.set_yticklabels(param_labels, fontsize=7.8)
    ax_tl.set_xlabel(r"Empirical Seed Scale / Current CKF2Config Base $\sigma_{\mathrm{ckf}}$")
    ax_tl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_tl.grid(axis="x", which="major", color=COLORS["grid"], ls=":", lw=0.65, alpha=0.65)
    # Exact unrounded ratio from JSON (falls back to recomputed cur/IQR68)
    conv_json = ((data.get("ckf_sigma_recommendation_scan") or {}).get("all5_param_convention_ratios") or {}).get("dphi") or {}
    exact_ratio = _safe_float(conv_json.get("ratio_current_to_iqr68"))
    if not np.isfinite(exact_ratio):
        st_phi_ref = _get_stratum(data, mu_prim, "pure_3st", "dphi") or {}
        iqr_ref = _safe_float(st_phi_ref.get("iqr68"))
        ckf_ref = _safe_float((pdefs.get("dphi") or {}).get("ckf_sigma_current"), 3.3e-2)
        exact_ratio = (ckf_ref / iqr_ref) if (np.isfinite(iqr_ref) and iqr_ref > 0) else np.nan
    outlier_tag = f"phi_A is {exact_ratio:.0f}x outlier" if np.isfinite(exact_ratio) else "phi_A outlier"
    format_faser_header(ax_tl, subtitle="All-5-Parameter Scale vs CKF2Config Base", right_text=outlier_tag, fontsize=9.1, right_fontsize=7.6)
    combine_legend(ax_tl, loc="lower left", fontsize=6.7)

    # ---- Top-Right: Candidate sigma_phi tail-coverage & St.1 Kalman-stability bounds ----
    ax_tr = fig.add_subplot(gs[0, 1])
    scan = data.get("ckf_sigma_recommendation_scan") or {}
    cov_tbl = scan.get("phi_coverage_table") or []
    cov_ymin = 95.0
    if cov_tbl:
        # Group tidy rows {"benchmark", "sigma", "frac_1sigma_eff", "frac_3sigma_eff"} by benchmark
        by_bench: Dict[str, List[Dict[str, Any]]] = {}
        for row in cov_tbl:
            bname = str(row.get("benchmark", ""))
            if bname:
                by_bench.setdefault(bname, []).append(row)
        bench_defs = (
            [
                ("100047+48_pure_3st_20_50", "frac_3sigma_eff", r"100047+48 20–50 GeV: $|r|\leq 3\sigma_{\mathrm{eff}}$", DIAG_PALETTE[0], "o", "-"),
                ("110038_pure_3st_allp", "frac_3sigma_eff", r"110038 $A'$ (100 MeV): $|r|\leq 3\sigma_{\mathrm{eff}}$", DIAG_PALETTE[1], "D", "-"),
                ("110033+51_pure_3st_allp", "frac_3sigma_eff", r"110033+51 $A'$ (10 MeV): $|r|\leq 3\sigma_{\mathrm{eff}}$", DIAG_PALETTE[4], "v", "-"),
                ("100047+48_pure_3st_20_50", "frac_1sigma_eff", r"100047+48 20–50 GeV: $|r|\leq 1\sigma_{\mathrm{eff}}$", DIAG_PALETTE[2], "s", "--"),
                ("110033+51_pure_3st_allp", "frac_1sigma_eff", r"110033+51 $A'$ (10 MeV): $|r|\leq 1\sigma_{\mathrm{eff}}$", DIAG_PALETTE[3], "^", "--"),
            ]
            if mu_prim == "100047+100048"
            else [
                ("210010_pure_3st_allp", "frac_3sigma_eff", r"210010 $\mu^\pm$ all-$p$: $|r|\leq 3\sigma_{\mathrm{eff}}$", DIAG_PALETTE[0], "o", "-"),
                ("210010_pure_3st_20_50GeV", "frac_3sigma_eff", r"210010 $\mu^\pm$ 20–50 GeV: $|r|\leq 3\sigma_{\mathrm{eff}}$", DIAG_PALETTE[2], "s", "-"),
                ("110038_pure_3st_allp", "frac_3sigma_eff", r"110038 $A'$: $|r|\leq 3\sigma_{\mathrm{eff}}$", DIAG_PALETTE[1], "D", "-"),
                ("210010_pure_3st_ge50GeV", "frac_1sigma_eff", r"210010 $\mu^\pm$ >50 GeV: $|r|\leq 1\sigma_{\mathrm{eff}}$", DIAG_PALETTE[3], "^", "--"),
                ("210010_2st_allp", "frac_3sigma_eff", r"210010 2-station: $|r|\leq 3\sigma_{\mathrm{eff}}$", DIAG_PALETTE[4], "v", ":"),
            ]
        )
        for bname, fkey, lbl, col, mk, ls in bench_defs:
            rows = sorted(by_bench.get(bname, []), key=lambda r: _safe_float(r.get("sigma"), 0.0))
            if not rows:
                continue
            sx = np.array([_safe_float(r.get("sigma")) * 1e6 for r in rows], dtype=float)
            vy = np.array([_safe_float(r.get(fkey)) * 100.0 for r in rows], dtype=float)
            ok = np.isfinite(sx) & (sx > 0) & np.isfinite(vy)
            if np.any(ok):
                cov_ymin = min(cov_ymin, float(np.nanmin(vy[ok])))
                ax_tr.plot(sx[ok], vy[ok], marker=mk, ls=ls, color=col, ms=4.8, lw=1.35, label=lbl, zorder=5)

    safe_hi = _safe_float(scan.get("strict_safe_phi_rad"), 5.0e-4) * 1e6
    stab_hi = _safe_float(scan.get("upper_stability_bound_phi_rad"), 1.9e-3) * 1e6
    ax_tr.axvspan(safe_hi, stab_hi, color="#fff3cd", alpha=0.55, zorder=1, label=rf"Caution ({safe_hi:.0f}–{stab_hi:.0f} $\mu$rad)")
    ax_tr.axvspan(stab_hi, 6e4, color="#f8d7da", alpha=0.50, zorder=1, label=rf"St.1 flip danger (>{stab_hi:.0f} $\mu$rad)")
    ax_tr.axvline(290.0, color="#008B64", ls=":", lw=1.2, label=r"Stage 08 $\sigma_\phi=290\,\mu\mathrm{rad}$")
    ax_tr.axhline(99.0, color="#555555", ls="--", lw=0.85)
    ax_tr.axhline(95.0, color="#888888", ls=":", lw=0.85)
    ax_tr.set_xscale("log")
    ax_tr.set_xlim(20.0, 50000.0)
    y_lo_cov = max(70.0, min(92.0, float(np.floor((cov_ymin - 6.0) / 2.0) * 2.0)))
    ax_tr.set_ylim(y_lo_cov, 100.8)
    ax_tr.set_xlabel(r"Candidate Base $\sigma_\phi$ [$\mu$rad] ($\sigma_{\phi,\mathrm{eff}} = 10\,\sigma_\phi$)")
    ax_tr.set_ylabel("Seed Tail Coverage [%]")
    ax_tr.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_tr.grid(True, which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_tr, subtitle=r"CKF Dual-Bound $\sigma_\phi$ Tail Coverage", right_text="Inflation = 100 (10x)", fontsize=9.2, right_fontsize=7.6)
    combine_legend(ax_tr, loc="lower right", ncol=1, fontsize=6.4)

    # ---- Bottom-Left: Class A Truth-Reference Closure (ext - st1, high-p non-brems 110038+110051) ----
    ax_bl = fig.add_subplot(gs[1, 0])
    trc = (data.get("truth_ref_closure") or {}).get("classA_ext_minus_st1_highp_nonbrems") or {}
    x_urad = np.linspace(-30.0, 30.0, 600)
    x_rad_cl = x_urad * 1e-6
    ymax_cl = 0.01
    summary_lines = []
    for pkey, col, lbl in [("dphi", DIAG_PALETTE[0], r"$\phi_{\mathrm{ext}} - \phi_{\mathrm{st1}}$"), ("dtheta", DIAG_PALETTE[1], r"$\theta_{\mathrm{ext}} - \theta_{\mathrm{st1}}$")]:
        st_cl = trc.get(pkey) or {}
        n_cl = int(st_cl.get("n", 0))
        med_u = _safe_float(st_cl.get("median"), 0.0) * 1e6
        iqr_u = _safe_float(st_cl.get("iqr68"), 0.0) * 1e6
        q95_u = _safe_float(st_cl.get("q95"), 0.0) * 1e6
        # Plot fine fitted Student-t (or Core Gauss fallback) since raw hist bins are 50 urad wide
        ft = (st_cl.get("fits") or {}).get("student_t") or {}
        gc = (st_cl.get("fits") or {}).get("gaussian_core") or {}
        if _safe_float(ft.get("scale"), 0.0) > 0 and _safe_float(ft.get("df"), 0.0) > 0:
            y_pdf = _student_t_pdf(x_rad_cl, ft["df"], ft["loc"], ft["scale"]) * 1e-6
            ymax_cl = max(ymax_cl, float(np.nanmax(y_pdf)))
            ax_bl.fill_between(x_urad, 0.0, y_pdf, color=col, alpha=0.16)
            ax_bl.plot(x_urad, y_pdf, color=col, lw=1.55, label=f"{lbl} (med={med_u:+.2f}, IQR={iqr_u:.2f}, Q95={q95_u:.1f} urad)")
        elif _safe_float(gc.get("sigma"), 0.0) > 0:
            y_pdf = _norm_pdf(x_rad_cl, gc["mu"], gc["sigma"]) * 1e-6
            ymax_cl = max(ymax_cl, float(np.nanmax(y_pdf)))
            ax_bl.plot(x_urad, y_pdf, color=col, lw=1.55, label=f"{lbl} (med={med_u:+.2f}, IQR={iqr_u:.2f} urad)")
        summary_lines.append(f"{pkey}: med={med_u:+.2f}, IQR={iqr_u:.2f}, Q95={q95_u:.1f} urad (N={n_cl:,})")

    for pk_loc, u_lbl in [("dloc0", "um"), ("dloc1", "um")]:
        st_l = trc.get(pk_loc) or {}
        if int(st_l.get("n", 0)) > 0:
            summary_lines.append(
                f"{pk_loc}: med={_safe_float(st_l.get('median'), 0.0)*1e3:+.2f}, IQR={_safe_float(st_l.get('iqr68'), 0.0)*1e3:.2f} {u_lbl}"
            )
    if summary_lines:
        ax_bl.text(
            0.025, 0.72, "\n".join(summary_lines), transform=ax_bl.transAxes,
            fontsize=6.9, va="top", color="#222222",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="white", edgecolor="#dddddd", alpha=0.92),
        )

    ax_bl.axvline(0.0, color=COLORS["ref_line"], ls="--", lw=0.9)
    ax_bl.set_xlim(-30.0, 30.0)
    ax_bl.set_ylim(0.0, ymax_cl * 1.38)
    ax_bl.set_xlabel(r"Truth Difference ($\mathrm{ext} - \mathrm{st1}$) [$\mu$rad]")
    ax_bl.set_ylabel(r"Fitted Probability Density [$\mu\mathrm{rad}^{-1}$]")
    ax_bl.xaxis.set_minor_locator(AutoMinorLocator(5))
    ax_bl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_bl.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_bl, subtitle=r"Class A Truth Closure ($\mathrm{ext} - \mathrm{st1}$)", right_text="110038+51 p>500 GeV", fontsize=9.2, right_fontsize=7.6)
    combine_legend(ax_bl, loc="upper right", fontsize=6.7)

    # ---- Bottom-Right: Class B Upstream W+Pb MCS Contrast (local st1 vs extrapolated ext) ----
    ax_br = fig.add_subplot(gs[1, 1])
    mcs = ((data.get("truth_ref_closure") or {}).get("classB_upstream_mcs_contrast") or {}).get("per_group") or {}
    ymax_mcs = 1.0
    g_mcs = mcs.get(mu_prim) or mcs.get("100047+100048") or mcs.get("210010") or {}
    mcs_specs = [
        ("dphi_st1", DIAG_PALETTE[0], "-", r"$\Delta\phi_A$ local St.1"),
        ("dphi_ext", DIAG_PALETTE[1], "--", r"$\Delta\phi_A$ upstream ext"),
        ("dtheta_st1", DIAG_PALETTE[2], "-", r"$\Delta\theta_A$ local St.1"),
        ("dtheta_ext", DIAG_PALETTE[3], "--", r"$\Delta\theta_A$ upstream ext"),
    ]
    for k, col, ls, tag in mcs_specs:
        st_m = g_mcs.get(k) or {}
        if not st_m.get("hist", {}).get("counts"):
            continue
        edges, _, dens, _ = _hist_density(st_m["hist"], scale_x=1e3)
        pos = dens > 0
        if np.any(pos):
            ymax_mcs = max(ymax_mcs, float(np.nanmax(dens[pos])))
        safe_d = np.where(dens > 0, dens, 1e-7)
        ax_br.step(
            edges, np.concatenate([safe_d, safe_d[-1:]]), where="post",
            color=col, ls=ls, lw=1.35,
            label=f"{tag} (IQR={_safe_float(st_m.get('iqr68'))*1e6:.0f} urad)",
        )
    ax_br.set_xlim(-6.0, 6.0)
    ax_br.set_yscale("log")
    ax_br.set_ylim(5e-5, ymax_mcs * 4.5)
    ax_br.set_xlabel(r"Angular Residual ($\mathrm{seed} - \mathrm{truth}$) [mrad]")
    ax_br.set_ylabel(r"Probability Density [$\mathrm{mrad}^{-1}$]")
    ax_br.xaxis.set_minor_locator(AutoMinorLocator(5))
    ax_br.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_br.grid(axis="y", which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_br, subtitle="Class B Upstream W+Pb MCS Contrast", right_text=f"{mu_prim} (St.1 vs Ext)", fontsize=9.2, right_fontsize=7.6)
    combine_legend(ax_br, loc="upper right", fontsize=6.9)

    add_figure_banners(
        fig,
        title="S09-FIG04: Five-Parameter CKF Convention, Dual-Bound Coverage & Truth-Reference Validation",
        scope_line=_s09_scope_line(data),
        footer_line=f"{S09_FOOTNOTE} | Validates local St.1 truth on Class B & sub-10 urad ext-vs-st1 closure on Class A",
        title_y=0.980, scope_y=0.946, footer_y=0.010, footer_fontsize=7.3,
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_seed_fig04_five_param_summary_and_truth_closure")
    return {
        "fig_id": "s09_seed_fig04",
        "suite": "S09-Phase2",
        "title": "Five-Parameter Summary, Dual-Bound Coverage & Truth Closure",
        "png": str(png_path),
        "pdf": str(pdf_path),
        "stats": conv_stats,
    }


# ---------------------------------------------------------------------------
# Phase 3 Figures: s09_seed_fig05 (operating-point scan) & s09_seed_fig06 (MC regression)
# ---------------------------------------------------------------------------
def _mc_coverage_meta(p3: Dict[str, Any], selected_point: str) -> Dict[str, Any]:
    """Extract dynamic shard completeness and exact 110038 event counts from phase3_scan_summary.json."""
    mc_c = p3.get("mc_completeness") or {}
    mc_b = p3.get("mc_benchmarks") or {}
    loaded = int(mc_c.get("total_shards_loaded", 0))
    skipped = mc_c.get("skipped_timeout_shards")
    n_skipped = len(skipped) if isinstance(skipped, list) else int(mc_c.get("n_skipped_timeout_shards", 0) or 0)
    expected = int(
        mc_c.get("total_shards_expected")
        or mc_c.get("expected_shards_total")
        or mc_c.get("canonical_shards_total")
        or (loaded + n_skipped if n_skipped > 0 else 0)
    )
    shard_str = f"{loaded}/{expected} shards" if (expected > loaded > 0) else f"{loaded} shards"

    def _grp_events(pt_lbl: str, grp: str) -> int:
        return int(((mc_b.get(pt_lbl) or {}).get(grp) or {}).get("n_events", 0) or 0)

    n_110038_sel = _grp_events(selected_point, "110038")
    n_110038_pt6 = _grp_events("pt6_th45", "110038")
    n_110038_ref = _grp_events("pt0_ref", "110038") or n_110038_sel
    n_47_48 = _grp_events(selected_point, "100047+100048") or _grp_events("pt0_ref", "100047+100048")
    n_116_117 = _grp_events(selected_point, "100116+100117") or _grp_events("pt0_ref", "100116+100117")

    ap38_note = ""
    if n_110038_sel > 0 and (n_110038_sel < 20000 or (0 < n_110038_pt6 < 20000)):
        if n_110038_pt6 > 0 and n_110038_pt6 != n_110038_sel:
            ap38_note = f"110038: {n_110038_sel:,}/20,000; pt6: {n_110038_pt6:,}"
        elif n_110038_ref > 0 and n_110038_ref != n_110038_sel:
            ap38_note = f"110038: {n_110038_sel:,}/20,000 (pt0..5: {n_110038_ref:,})"
        else:
            ap38_note = f"110038: {n_110038_sel:,}/20,000"

    return {
        "loaded": loaded,
        "expected": expected,
        "n_skipped": n_skipped,
        "shard_str": shard_str,
        "n_110038_sel": n_110038_sel,
        "n_110038_pt6": n_110038_pt6,
        "n_110038_ref": n_110038_ref,
        "n_47_48": n_47_48,
        "n_116_117": n_116_117,
        "ap38_note": ap38_note,
    }


def _phase3_scope_line(p3: Dict[str, Any], selected_point: str) -> str:
    cov = _mc_coverage_meta(p3, selected_point)
    ov = p3.get("overlay_benchmark") or {}
    n_pts = len(p3.get("points") or [])
    n_ov = int(ov.get("n_events_den", 0))
    mc_part = f"MC: {cov['shard_str']} ({cov['ap38_note']})" if cov["ap38_note"] else f"MC: {cov['shard_str']}"
    return (
        f"Stage 09 Phase 3 Scan ({n_pts} pts, Calypso 218813c2)  |  "
        f"{mc_part}  |  "
        f"Overlay: {format_count_compact(n_ov)} paired evts  |  "
        f"Selected: {selected_point}"
    )


def _point_meta_map(p3: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    return {str(pt["label"]): pt for pt in (p3.get("points") or [])}


def make_s09_fig05(p3: Dict[str, Any], out_dir: Path, selected_point: str = "pt4_aniso15") -> Dict[str, Any]:
    """S09-FIG05: Operating-point scan vs sigma_phi (+ pt6_th45) across MC24 & 18-shard diagonal overlay."""
    apply_style()
    fig = plt.figure(figsize=(15.6, 9.4))
    gs = GridSpec(2, 2, figure=fig, left=0.068, right=0.935, top=0.885, bottom=0.088, wspace=0.25, hspace=0.29)

    pt_map = _point_meta_map(p3)
    cov = _mc_coverage_meta(p3, selected_point)
    phi_order = [lbl for lbl in (p3.get("points_phi_scan_order") or []) if lbl in pt_map]
    xs_urad = np.array([_safe_float(pt_map[lbl].get("sigma_phi")) * 1e6 for lbl in phi_order], dtype=float)
    has_th45 = "pt6_th45" in pt_map
    x_th45 = _safe_float(pt_map["pt6_th45"].get("sigma_phi")) * 1e6 if has_th45 else np.nan
    bounds = p3.get("analytical_bounds") or {}
    safe_hi = _safe_float(bounds.get("strict_safe_phi_rad"), 5.0e-4) * 1e6
    stab_hi = _safe_float(bounds.get("upper_stability_bound_phi_rad"), 1.9e-3) * 1e6
    sel_x = _safe_float((pt_map.get(selected_point) or {}).get("sigma_phi")) * 1e6

    def _shade_bounds(ax):
        ax.axvspan(safe_hi, stab_hi, color="#fff3cd", alpha=0.45, zorder=0)
        ax.axvspan(stab_hi, 6e4, color="#f8d7da", alpha=0.42, zorder=0)
        if np.isfinite(sel_x):
            ax.axvline(sel_x, color="#008B64", ls=":", lw=1.25, zorder=2)

    mc_b = p3.get("mc_benchmarks") or {}
    scan_stats: Dict[str, Any] = {
        "selected_point": selected_point,
        "phi_order": phi_order,
        "mc_shards_loaded": cov["loaded"],
        "mc_shards_expected": cov["expected"],
        "n_events_110038_selected": cov["n_110038_sel"],
        "n_events_110038_pt6": cov["n_110038_pt6"],
    }

    # ---- Top-Left: Single-track muon efficiency vs sigma_phi ----
    ax_tl = fig.add_subplot(gs[0, 0])
    _shade_bounds(ax_tl)

    def _pbin_eff(pt_lbl: str, grp: str, bin_lbl: Optional[str]) -> Tuple[float, float, float]:
        rec = (mc_b.get(pt_lbl) or {}).get(grp) or {}
        if bin_lbl is None:
            return _safe_float(rec.get("fid_eff")) * 100.0, _safe_float(rec.get("fid_eff_err_lo"), 0.0) * 100.0, _safe_float(rec.get("fid_eff_err_hi"), 0.0) * 100.0
        for b in rec.get("p_bins") or []:
            if str(b.get("label")) == bin_lbl:
                return _safe_float(b.get("fid_eff")) * 100.0, _safe_float(b.get("fid_eff_err_lo"), 0.0) * 100.0, _safe_float(b.get("fid_eff_err_hi"), 0.0) * 100.0
        return np.nan, 0.0, 0.0

    mu_curves = [
        ("100047+100048", None, r"100047+48 $\mu^\pm$ all-$p$", DIAG_PALETTE[0], "o", "-"),
        ("100116+100117", None, r"100116+17 $\mu^\pm$ all-$p$", DIAG_PALETTE[2], "s", "-"),
        ("100047+100048", "20-50", r"100047+48 $\mu^\pm$ 20–50 GeV", DIAG_PALETTE[1], "D", "--"),
        ("100047+100048", "<20", r"100047+48 $\mu^\pm$ <20 GeV", DIAG_PALETTE[3], "^", ":"),
    ]
    tl_vals = []
    for grp, blbl, lbl, col, mk, ls in mu_curves:
        vals, elo, ehi = [], [], []
        for pl in phi_order:
            v, lo, hi = _pbin_eff(pl, grp, blbl)
            vals.append(v); elo.append(lo); ehi.append(hi)
        va = np.asarray(vals, dtype=float)
        ok = np.isfinite(va)
        if np.any(ok):
            tl_vals.extend(va[ok].tolist())
            ax_tl.errorbar(xs_urad[ok], va[ok], yerr=np.vstack([np.asarray(elo)[ok], np.asarray(ehi)[ok]]),
                           fmt=mk + ls, color=col, ms=5.0, lw=1.35, elinewidth=0.9, label=lbl, zorder=5)
        if has_th45:
            v45, lo45, hi45 = _pbin_eff("pt6_th45", grp, blbl)
            if np.isfinite(v45):
                tl_vals.append(v45)
                ax_tl.errorbar([x_th45 * 1.12], [v45], yerr=[[lo45], [hi45]], fmt="*", color=col, mfc="white", ms=8.0, elinewidth=0.9, zorder=6)

    if has_th45:
        ax_tl.plot([], [], "*", color="#333333", mfc="white", ms=8.0, label=r"Open star: pt6 ($\sigma_\theta=450\,\mu$rad)")
    ylo_tl = max(0.0, float(np.floor((min(tl_vals) - 6.0) / 5.0) * 5.0)) if tl_vals else 35.0
    yhi_tl = min(102.0, max(100.5, float(np.ceil((max(tl_vals) + 12.0) / 5.0) * 5.0))) if tl_vals else 100.8
    ax_tl.set_xscale("log")
    ax_tl.set_xlim(20.0, 50000.0)
    ax_tl.set_ylim(ylo_tl, yhi_tl)
    ax_tl.set_xlabel(r"Base $\sigma_\phi$ [$\mu$rad] ($\sigma_{\phi,\mathrm{eff}} = 10\,\sigma_\phi$)")
    ax_tl.set_ylabel("Fiducial Single-Track Efficiency [%]")
    ax_tl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_tl.grid(True, which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    tl_rtxt = (
        f"{cov['n_47_48']//1000}k+{cov['n_116_117']//1000}k MC evts"
        if (cov["n_47_48"] >= 1000 and cov["n_116_117"] >= 1000)
        else "40k+40k MC evts"
    )
    format_faser_header(ax_tl, subtitle=r"Single-Track $\mu^\pm$ Efficiency vs $\sigma_\phi$", right_text=tl_rtxt, fontsize=9.2, right_fontsize=7.6)
    leg_loc_tl = "upper left" if (tl_vals and max(tl_vals) < 88.0) else "lower left"
    combine_legend(ax_tl, loc=leg_loc_tl, ncol=2 if leg_loc_tl == "upper left" else 1, fontsize=6.5)

    # ---- Top-Right: A' 2-track c2R OS eff (left) + Charge misID & half-tail (right twin) ----
    ax_tr = fig.add_subplot(gs[0, 1])
    _shade_bounds(ax_tr)
    ax_tr_r = ax_tr.twinx()

    ap38_lbl = (
        rf"110038 $A'$ ({cov['n_110038_ref']:,}/20k) OS c2R [L]"
        if (0 < cov["n_110038_ref"] < 20000)
        else r"110038 $A'$ 2-trk OS c2R [L]"
    )
    tr_left_vals = []
    for grp, lbl, col, mk in [
        ("110038", ap38_lbl, DIAG_PALETTE[0], "o"),
        ("110051", r"110051 $A'$ 2-trk OS c2R [L]", DIAG_PALETTE[2], "s"),
    ]:
        vs, lo, hi = [], [], []
        for pl in phi_order:
            rec = (mc_b.get(pl) or {}).get(grp) or {}
            vs.append(_safe_float(rec.get("c2r_os_eff")) * 100.0)
            lo.append(_safe_float(rec.get("c2r_os_err_lo"), 0.0) * 100.0)
            hi.append(_safe_float(rec.get("c2r_os_err_hi"), 0.0) * 100.0)
        va = np.asarray(vs, dtype=float)
        ok = np.isfinite(va)
        if np.any(ok):
            tr_left_vals.extend(va[ok].tolist())
            ax_tr.errorbar(xs_urad[ok], va[ok], yerr=np.vstack([np.asarray(lo)[ok], np.asarray(hi)[ok]]),
                           fmt=mk + "-", color=col, ms=5.0, lw=1.4, label=lbl, zorder=5)
        if has_th45:
            rec45 = (mc_b.get("pt6_th45") or {}).get(grp) or {}
            v45 = _safe_float(rec45.get("c2r_os_eff")) * 100.0
            lo45 = _safe_float(rec45.get("c2r_os_err_lo"), 0.0) * 100.0
            hi45 = _safe_float(rec45.get("c2r_os_err_hi"), 0.0) * 100.0
            if np.isfinite(v45):
                tr_left_vals.append(v45)
                ax_tr.errorbar([x_th45 * 1.12], [v45], yerr=[[lo45], [hi45]], fmt="*", color=col, mfc="white", ms=8.0, elinewidth=0.9, zorder=6)

    extra_h = []
    tr_right_vals = []
    for grp, fkey, elkey, ehkey, lbl, col, mk in [
        ("100116+100117", "charge_misid_rate", "charge_misid_err_lo", "charge_misid_err_hi", r"100116+17 Charge misID [R]", DIAG_PALETTE[1], "D"),
        ("110051", "half_tail_frac", "half_tail_err_lo", "half_tail_err_hi", r"110051 $p/p_{\mathrm{true}}<0.5$ [R]", DIAG_PALETTE[3], "^"),
    ]:
        vs, lo, hi = [], [], []
        for pl in phi_order:
            rec = (mc_b.get(pl) or {}).get(grp) or {}
            vs.append(_safe_float(rec.get(fkey)) * 100.0)
            lo.append(_safe_float(rec.get(elkey), 0.0) * 100.0)
            hi.append(_safe_float(rec.get(ehkey), 0.0) * 100.0)
        va = np.asarray(vs, dtype=float)
        ok = np.isfinite(va)
        if np.any(ok):
            tr_right_vals.extend(va[ok].tolist())
            h = ax_tr_r.errorbar(xs_urad[ok], va[ok], yerr=np.vstack([np.asarray(lo)[ok], np.asarray(hi)[ok]]),
                                 fmt=mk + "--", color=col, ms=4.8, lw=1.25, label=lbl, zorder=4)
            extra_h.append(h)
        if has_th45:
            rec45 = (mc_b.get("pt6_th45") or {}).get(grp) or {}
            v45 = _safe_float(rec45.get(fkey)) * 100.0
            if np.isfinite(v45):
                tr_right_vals.append(v45)
                ax_tr_r.plot([x_th45 * 1.12], [v45], "*", color=col, mfc="white", ms=7.8, zorder=5)

    ax_tr.set_xscale("log")
    ax_tr.set_xlim(20.0, 50000.0)
    if tr_left_vals:
        ax_tr.set_ylim(max(20.0, min(tr_left_vals) - 4.0), min(100.0, max(tr_left_vals) + 4.5))
    ax_tr.set_xlabel(r"Base $\sigma_\phi$ [$\mu$rad] ($\sigma_{\phi,\mathrm{eff}} = 10\,\sigma_\phi$)")
    ax_tr.set_ylabel(r"$A'\to e^+e^-$ 2-Track OS c2R Eff. [%]", color=DIAG_PALETTE[0])
    ax_tr.tick_params(axis="both", which="both", direction="in", top=True, right=False)
    ax_tr.grid(True, which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    if tr_right_vals:
        ax_tr_r.set_ylim(0.0, max(5.0, max(tr_right_vals) * 1.45))
    ax_tr_r.set_ylabel("Charge misID / Half-Tail Rate [%]", color=DIAG_PALETTE[1])
    ax_tr_r.tick_params(axis="y", which="both", direction="in", colors=DIAG_PALETTE[1])
    ax_tr.set_zorder(ax_tr_r.get_zorder() + 1)
    ax_tr.patch.set_visible(False)
    format_faser_header(ax_tr, subtitle=r"$A'$ 2-Track Eff., Charge misID & Momentum Tail", right_text="Stars = pt6 (σ_θ=450)", fontsize=9.1, right_fontsize=7.4)
    combine_legend(ax_tr, extra_handles=extra_h, loc="lower left", bbox_to_anchor=(0.01, 0.05), fontsize=6.5)

    # ---- Bottom-Left: Overlay diagonal stress subset paired Delta vs Baseline-Jul8 ----
    ax_bl = fig.add_subplot(gs[1, 0])
    _shade_bounds(ax_bl)
    ax_bl.axhline(0.0, color=COLORS["ref_line"], ls="--", lw=0.95, zorder=2)

    ov_pd = ((p3.get("overlay_benchmark") or {}).get("per_dataset") or {})
    reg_defs = [
        ("crater", "Crater |ΔY0| [12.5,18.5]", DIAG_PALETTE[1], "o"),
        ("small_dY0", "Small |ΔY0| < 2 mm", DIAG_PALETTE[0], "s"),
        ("small_dR1", "Small ΔR1 < 5 mm", DIAG_PALETTE[2], "D"),
        ("plateau", "Plateau ΔR1 [30,70]", DIAG_PALETTE[3], "^"),
    ]
    bl_vals = []
    for ds_key, ls, mfc_solid, tag in [("008749_diag", "-", True, "Data"), ("10004X_diag", "--", False, "MC")]:
        arms_d = (ov_pd.get(ds_key) or {}).get("arms") or {}
        for rkey, rlbl, col, mk in reg_defs:
            dv, de = [], []
            for pl in phi_order:
                drec = (((arms_d.get(pl) or {}).get("regimes") or {}).get(rkey) or {}).get("delta_c2r_vs_jul8") or {}
                dv.append(_safe_float(drec.get("delta")) * 100.0)
                de.append(_safe_float(drec.get("err"), 0.0) * 100.0)
            va = np.asarray(dv, dtype=float)
            ok = np.isfinite(va)
            if np.any(ok):
                bl_vals.extend(va[ok].tolist())
                ax_bl.errorbar(
                    xs_urad[ok], va[ok], yerr=np.asarray(de)[ok],
                    fmt=mk + ls, color=col, markerfacecolor=col if mfc_solid else "white",
                    ms=4.7, lw=1.25, elinewidth=0.85, label=f"{tag}: {rlbl}", zorder=5 if mfc_solid else 4,
                )
            if has_th45:
                d45 = (((arms_d.get("pt6_th45") or {}).get("regimes") or {}).get(rkey) or {}).get("delta_c2r_vs_jul8") or {}
                v45 = _safe_float(d45.get("delta")) * 100.0
                if np.isfinite(v45):
                    bl_vals.append(v45)
                    ax_bl.plot([x_th45 * 1.12], [v45], "*", color=col, mfc=col if mfc_solid else "white", ms=7.8, zorder=6)

    ax_bl.set_xscale("log")
    ax_bl.set_xlim(20.0, 50000.0)
    if bl_vals:
        ax_bl.set_ylim(min(-6.0, min(bl_vals) - 3.0), max(8.0, max(bl_vals) + 2.5))
    ax_bl.set_xlabel(r"Base $\sigma_\phi$ [$\mu$rad] ($\sigma_{\phi,\mathrm{eff}} = 10\,\sigma_\phi$)")
    ax_bl.set_ylabel(r"Overlay $\Delta\varepsilon$ vs Baseline-Jul8 [pp]")
    ax_bl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_bl.grid(True, which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_bl, subtitle="Diagonal Overlay Regimes (Solid=Data, Open=MC)", right_text="18 diag shards", fontsize=9.1, right_fontsize=7.4)
    combine_legend(ax_bl, loc="lower left", ncol=2, fontsize=6.2)

    # ---- Bottom-Right: Overlay |Delta Y0| [0, 20] mm zoom curve across operating points ----
    ax_br = fig.add_subplot(gs[1, 1])
    ax_br.axvspan(12.5, 18.5, color="#f8d7da", alpha=0.32, zorder=0)
    arms_comb = (ov_pd.get("combined_diag") or ov_pd.get("10004X_diag") or {}).get("arms") or {}
    br_arms = [
        ("baseline_jul8", "Baseline-Jul8 (Unrotated)", "#222222", "^", "white", ":"),
        ("pt0_ref", r"pt0_ref ($\sigma_\phi=33$ mrad)", "#D62728", "o", "#D62728", "-"),
        ("pt1_core3", r"pt1 ($\sigma_\phi=30\,\mu$rad)", "#CC79A7", "v", "white", "--"),
        ("pt2_conv5", r"pt2 ($\sigma_\phi=50\,\mu$rad)", "#882255", "d", "white", "-."),
        ("pt3_aniso10", r"pt3 ($\sigma_\phi=100\,\mu$rad)", "#0072B2", "s", "#0072B2", "-"),
        ("pt4_aniso15", r"pt4 ($\sigma_\phi=150\,\mu$rad)", "#008B64", "D", "#008B64", "-"),
        ("pt5_sym29", r"pt5 ($\sigma_\phi=290\,\mu$rad)", "#E69F00", "P", "white", "--"),
        ("pt6_th45", r"pt6 ($150/450\,\mu$rad)", "#56B4E9", "*", "white", ":"),
    ]
    br_ymin = 0.80
    for akey, albl, col, mk, mfc, ls in br_arms:
        c = ((arms_comb.get(akey) or {}).get("curves") or {}).get("abs_dY0_zoom")
        if not c or not c.get("eff_c2r"):
            continue
        nb = int(c.get("nbins", len(c["eff_c2r"])))
        edges = np.linspace(float(c.get("xmin", 0.0)), float(c.get("xmax", 20.0)), nb + 1)
        cen = 0.5 * (edges[:-1] + edges[1:])
        eff = np.array([_safe_float(v) for v in c["eff_c2r"]], dtype=float)
        den = np.array([int(v) for v in c.get("den", [1] * nb)], dtype=int)
        ok = (den > 0) & np.isfinite(eff)
        if np.any(ok):
            br_ymin = min(br_ymin, float(np.nanmin(eff[ok])))
            is_sel = akey == selected_point
            lbl_use = f"{albl} [Sel]" if is_sel else albl
            ax_br.plot(
                cen[ok], eff[ok], marker=mk, ls=ls, color=col, mfc=mfc,
                ms=4.3 if is_sel else 3.5, lw=1.55 if is_sel else 1.1,
                label=lbl_use, zorder=6 if is_sel else 4,
            )

    ax_br.set_xlim(0.0, 20.0)
    ax_br.set_ylim(max(0.35, float(np.floor((br_ymin - 0.03) * 20.0) / 20.0)), 1.00)
    ax_br.set_xlabel(r"Station 1 Vertical Separation ($|\Delta Y_0|$) [mm]")
    ax_br.set_ylabel("Combined Diagonal Overlay Efficiency")
    ax_br.xaxis.set_minor_locator(AutoMinorLocator(5))
    ax_br.yaxis.set_minor_locator(AutoMinorLocator(5))
    ax_br.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_br.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_br, subtitle=r"Overlay $|\Delta Y_0|$ Crater Scan Across All Points", right_text="Combined 18 diag shards", fontsize=9.1, right_fontsize=7.4)
    combine_legend(ax_br, loc="lower left", ncol=2, fontsize=6.1)

    add_figure_banners(
        fig,
        title="S09-FIG05: Phase 3 Operating-Point Scan — MC24 Single-Track, A' Signal & Two-Track Overlay",
        scope_line=_phase3_scope_line(p3, selected_point),
        footer_line=f"{S09_FOOTNOTE} | Yellow: 500–1900 urad caution; Red: >1900 urad St.1 flip zone; Dotted green: selected {selected_point}",
        title_y=0.980, scope_y=0.946, footer_y=0.010, footer_fontsize=7.2,
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_seed_fig05_operating_point_scan")
    return {
        "fig_id": "s09_seed_fig05",
        "suite": "S09-Phase3",
        "title": "Phase 3 Operating-Point Scan Across MC24, A' Signal & Two-Track Overlay",
        "png": str(png_path),
        "pdf": str(pdf_path),
        "stats": scan_stats,
    }


def make_s09_fig06(p3: Dict[str, Any], out_dir: Path, selected_point: str = "pt4_aniso15") -> Dict[str, Any]:
    """S09-FIG06: Single-track MC24 regression summary (pt0_ref Pre-Fix vs Stage 09 Tuned vs pt5_sym29)."""
    apply_style()
    fig = plt.figure(figsize=(15.4, 9.2))
    gs = GridSpec(2, 2, figure=fig, left=0.068, right=0.975, top=0.885, bottom=0.092, wspace=0.22, hspace=0.30)

    mc_b = p3.get("mc_benchmarks") or {}
    pt_map = _point_meta_map(p3)
    cov = _mc_coverage_meta(p3, selected_point)
    sel_meta = pt_map.get(selected_point) or {}
    sel_sp = _safe_float(sel_meta.get("sigma_phi")) * 1e6
    sel_st = _safe_float(sel_meta.get("sigma_theta")) * 1e6
    if np.isfinite(sel_st) and abs(sel_st - 290.0) > 1.0:
        sel_lbl = f"{selected_point} (σ_φ={sel_sp:.0f}, σ_θ={sel_st:.0f} μrad)"
    else:
        sel_lbl = f"{selected_point} (σ_φ={sel_sp:.0f} μrad)"

    cmp_pts = [("pt0_ref", "Pre-Fix 218813c2 (33 mrad)", "#D62728", "--", "^", "white")]
    cmp_pts.append((selected_point, f"Stage 09 Tuned: {sel_lbl}", "#008B64", "-", "o", "#008B64"))
    if selected_point != "pt5_sym29" and "pt5_sym29" in mc_b:
        cmp_pts.append(("pt5_sym29", "Stage 08 Sym (290 μrad)", "#0072B2", ":", "s", "white"))

    # ---- Top-Left: Efficiency vs p_true bins for 100047+48 & 100116+17 ----
    ax_tl = fig.add_subplot(gs[0, 0])
    ref_bins = ((mc_b.get("pt0_ref") or {}).get("100047+100048") or {}).get("p_bins") or []
    bin_labels = [str(b.get("label")) for b in ref_bins]
    x_b = np.arange(len(bin_labels), dtype=float)
    tl_ymin = 95.0
    for grp, g_tag, x_off in [("100047+100048", "100047+48", -0.10), ("100116+100117", "100116+17", +0.10)]:
        for p_idx, (pl, plbl, col, ls, mk, mfc) in enumerate(cmp_pts):
            bins = ((mc_b.get(pl) or {}).get(grp) or {}).get("p_bins") or []
            if len(bins) != len(bin_labels):
                continue
            vals = np.array([_safe_float(b.get("fid_eff")) * 100.0 for b in bins], dtype=float)
            lo = np.array([_safe_float(b.get("fid_eff_err_lo"), 0.0) * 100.0 for b in bins], dtype=float)
            hi = np.array([_safe_float(b.get("fid_eff_err_hi"), 0.0) * 100.0 for b in bins], dtype=float)
            ok = np.isfinite(vals)
            if np.any(ok):
                tl_ymin = min(tl_ymin, float(np.nanmin(vals[ok])))
                ax_tl.errorbar(
                    x_b[ok] + x_off + (p_idx - 1) * 0.04, vals[ok], yerr=np.vstack([lo[ok], hi[ok]]),
                    fmt=mk + ls, color=col, mfc=mfc if grp == "100047+100048" else "white",
                    ms=4.8, lw=1.2, elinewidth=0.85,
                    label=f"{g_tag}: {pl}" if grp == "100116+100117" else f"{g_tag}: {plbl}",
                    zorder=5 if pl == selected_point else 4,
                )
    ax_tl.set_xticks(x_b)
    ax_tl.set_xticklabels([f"{l}\nGeV" for l in bin_labels], fontsize=8.0)
    ax_tl.set_ylim(max(0.0, float(np.floor((tl_ymin - 6.0) / 5.0) * 5.0)), 100.8)
    ax_tl.set_ylabel("Fiducial Single-Track Efficiency [%]")
    ax_tl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_tl.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_tl, subtitle=r"Single-Track $\mu^\pm$ Efficiency vs $p_{\mathrm{true}}$", right_text="Pre-Fix vs Stage 09", fontsize=9.2, right_fontsize=7.6)
    combine_legend(ax_tl, loc="lower right", fontsize=6.4)

    # ---- Top-Right: Normalized p_reco / p_true ratio (log-y) on 100047+48 & 110051 ----
    ax_tr = fig.add_subplot(gs[0, 1])
    ymax_pr = 1.0
    for grp, col_base, g_short in [("100047+100048", DIAG_PALETTE[0], "100047+48 μ±"), ("110051", DIAG_PALETTE[1], "110051 A'")]:
        for pl, ls, tag in [("pt0_ref", "--", "Pre-Fix"), (selected_point, "-", "Stage 09")]:
            rec = (mc_b.get(pl) or {}).get(grp) or {}
            h = rec.get("hist_p_ratio") or {}
            if not h.get("counts"):
                continue
            edges, _, dens, _ = _hist_density(h, scale_x=1.0)
            pos = dens > 0
            if np.any(pos):
                ymax_pr = max(ymax_pr, float(np.nanmax(dens[pos])))
            safe_d = np.where(dens > 0, dens, 1e-6)
            ht = _safe_float(rec.get("half_tail_frac"), 0.0) * 100.0
            iqr = _safe_float(rec.get("p_rel_iqr68"), 0.0)
            ax_tr.step(
                edges, np.concatenate([safe_d, safe_d[-1:]]), where="post",
                color=col_base, ls=ls, lw=1.4 if ls == "-" else 1.15, alpha=0.95 if ls == "-" else 0.78,
                label=f"{g_short} {tag} (IQR={iqr:.3f}, <0.5={ht:.2f}%)",
            )
    ax_tr.axvline(1.0, color=COLORS["ref_line"], ls=":", lw=0.9)
    ax_tr.axvline(0.5, color="#c62828", ls=":", lw=0.9)
    ax_tr.set_xlim(0.0, 2.0)
    ax_tr.set_yscale("log")
    ax_tr.set_ylim(2e-4, ymax_pr * 3.5)
    ax_tr.set_xlabel(r"Reconstructed / Truth Momentum Ratio ($p_{\mathrm{reco}} / p_{\mathrm{true}}$)")
    ax_tr.set_ylabel("Probability Density")
    ax_tr.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_tr.grid(axis="y", which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_tr, subtitle=r"Momentum Ratio $p_{\mathrm{reco}}/p_{\mathrm{true}}$ & Half-Tail", right_text="Dashed=Pre-Fix, Solid=S09", fontsize=9.1, right_fontsize=7.3)
    combine_legend(ax_tr, loc="upper right", fontsize=6.6)

    # ---- Bottom-Left: Grouped bar comparison of Charge misID & Momentum Half-Tail ----
    ax_bl = fig.add_subplot(gs[1, 0])
    bar_specs = [
        ("100116+100117", "charge_misid_rate", 100.0, "100116+17\nCharge misID"),
        ("100047+100048", "charge_misid_rate", 100.0, "100047+48\nCharge misID"),
        ("100047+100048", "half_tail_frac", 100.0, "100047+48\np/p_t < 0.5"),
        ("110051", "half_tail_frac", 100.0, "110051 A'\np/p_t < 0.5"),
    ]
    xb = np.arange(len(bar_specs), dtype=float)
    w = 0.24
    reg_stats: Dict[str, Any] = {
        "selected_point": selected_point,
        "mc_shards_loaded": cov["loaded"],
        "mc_shards_expected": cov["expected"],
        "n_events_110038_selected": cov["n_110038_sel"],
    }
    bar_series: List[Tuple[int, str, str, List[float]]] = []
    max_b = 1.0
    for p_idx, (pl, plbl, col, _, _, _) in enumerate(cmp_pts):
        vals = []
        for grp, fkey, mult, _ in bar_specs:
            v = _safe_float(((mc_b.get(pl) or {}).get(grp) or {}).get(fkey), 0.0) * mult
            vals.append(v)
            reg_stats[f"{pl}_{grp}_{fkey}_pct"] = round(v, 4)
        max_b = max(max_b, max(vals))
        bar_series.append((p_idx, pl, col, vals))
    for p_idx, pl, col, vals in bar_series:
        bars = ax_bl.bar(xb + (p_idx - (len(cmp_pts) - 1) / 2.0) * w, vals, width=w * 0.9,
                         color=col, alpha=0.86, edgecolor="#222", lw=0.5, label=pl, zorder=4)
        for b, v in zip(bars, vals):
            y_txt = max(v + max_b * 0.025, max_b * 0.055)
            ax_bl.text(b.get_x() + b.get_width() / 2.0, y_txt, f"{v:.2f}%", ha="center", va="bottom", fontsize=6.4, rotation=90)
    ax_bl.set_xticks(xb)
    ax_bl.set_xticklabels([s[3] for s in bar_specs], fontsize=8.0)
    ax_bl.set_ylim(0.0, max_b * 1.48)
    ax_bl.set_ylabel("Tail / MisID Rate [%]")
    ax_bl.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_bl.grid(axis="y", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    format_faser_header(ax_bl, subtitle="Charge misID & Momentum Half-Tail Regression", right_text="Lower is better", fontsize=9.2, right_fontsize=7.6)
    combine_legend(ax_bl, loc="upper left", ncol=len(cmp_pts), fontsize=7.0)

    # ---- Bottom-Right: Normalized pull_qop distribution + chi2/ndof summary ----
    ax_br = fig.add_subplot(gs[1, 1])
    ymax_pq = 0.5
    for grp, col_base, g_short in [("100047+100048", DIAG_PALETTE[0], "100047+48 μ±"), ("110038", DIAG_PALETTE[1], "110038 A'")]:
        for pl, ls, tag in [("pt0_ref", "--", "Pre-Fix"), (selected_point, "-", "Stage 09")]:
            rec = (mc_b.get(pl) or {}).get(grp) or {}
            h = rec.get("hist_pull_qop") or {}
            if not h.get("counts"):
                continue
            edges, _, dens, _ = _hist_density(h, scale_x=1.0)
            pos = dens > 0
            if np.any(pos):
                ymax_pq = max(ymax_pq, float(np.nanmax(dens[pos])))
            safe_d = np.where(dens > 0, dens, 1e-6)
            chi2_m = _safe_float(rec.get("chi2_ndof_median"), 0.0)
            pq_iqr = _safe_float(rec.get("pull_qop_iqr68"), 0.0)
            ax_br.step(
                edges, np.concatenate([safe_d, safe_d[-1:]]), where="post",
                color=col_base, ls=ls, lw=1.4 if ls == "-" else 1.15, alpha=0.95 if ls == "-" else 0.78,
                label=f"{g_short} {tag} (pull IQR={pq_iqr:.2f}, χ²/ndf={chi2_m:.2f})",
            )
    x_g = np.linspace(-6.0, 6.0, 300)
    ax_br.plot(x_g, _norm_pdf(x_g, 0.0, 1.0), "k:", lw=1.15, label="Unit Normal N(0, 1)")
    ax_br.set_xlim(-6.0, 6.0)
    ax_br.set_yscale("log")
    ax_br.set_ylim(2e-4, ymax_pq * 4.0)
    ax_br.set_xlabel(r"Final Track $(q/p)$ Pull: $((q/p)_{\mathrm{reco}} - (q/p)_{\mathrm{true}}) / \sigma_{q/p}$")
    ax_br.set_ylabel("Probability Density")
    ax_br.tick_params(axis="both", which="both", direction="in", top=True, right=True)
    ax_br.grid(axis="y", which="major", color=COLORS["grid"], ls=":", lw=0.6, alpha=0.65)
    br_rtxt = f"110038: {cov['n_110038_sel']:,}/20k, [-6,+6] σ" if (0 < cov["n_110038_sel"] < 20000) else "[-6, +6] σ"
    format_faser_header(ax_br, subtitle=r"Final Track $q/p$ Pull & $\chi^2/\mathrm{ndof}$ Stability", right_text=br_rtxt, fontsize=9.2, right_fontsize=7.3)
    combine_legend(ax_br, loc="upper right", fontsize=6.5)

    add_figure_banners(
        fig,
        title=f"S09-FIG06: Single-Track MC24 Regression Check — Pre-Fix (218813c2) vs Stage 09 Tuned ({selected_point})",
        scope_line=_phase3_scope_line(p3, selected_point),
        footer_line=f"{S09_FOOTNOTE} | Verifies zero single-track efficiency, momentum, charge-ID, or pull degradation",
        title_y=0.980, scope_y=0.946, footer_y=0.010, footer_fontsize=7.3,
    )
    png_path, pdf_path = save_figure_outputs(fig, out_dir, "s09_seed_fig06_single_track_regression")
    return {
        "fig_id": "s09_seed_fig06",
        "suite": "S09-Phase3",
        "title": f"Single-Track MC24 Regression: Pre-Fix vs {selected_point}",
        "png": str(png_path),
        "pdf": str(pdf_path),
        "stats": reg_stats,
    }


# ---------------------------------------------------------------------------
# Registry, parallel execution & unified PDF assembly
# ---------------------------------------------------------------------------
PHASE2_BUILDERS: List[Tuple[str, Callable[[Dict[str, Any], Path], Dict[str, Any]]]] = [
    ("s09_seed_fig01", make_s09_fig01),
    ("s09_seed_fig02", make_s09_fig02),
    ("s09_seed_fig03", make_s09_fig03),
    ("s09_seed_fig04", make_s09_fig04),
]

_BUILDER_MAP = {fid: fn for fid, fn in PHASE2_BUILDERS}
_WORKER_DATA: Dict[str, Any] = {}


def _init_worker(summary_path: str) -> None:
    _WORKER_DATA["summary"] = json.loads(Path(summary_path).read_text(encoding="utf-8"))


def _run_task(task: Tuple[str, str]) -> Dict[str, Any]:
    fid, out_dir_str = task
    return _BUILDER_MAP[fid](_WORKER_DATA["summary"], Path(out_dir_str))


def generate_stage09_seed_figures(
    summary_path: Path,
    out_dir: Path,
    selected_figs: Optional[Sequence[str]] = None,
    workers: int = 0,
    phase3_summary_path: Optional[Path] = None,
    selected_point: str = "pt4_aniso15",
) -> Dict[str, Any]:
    t0 = time.monotonic()
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)

    sel = set(selected_figs) if selected_figs else None
    to_run = [fid for fid, _ in PHASE2_BUILDERS if sel is None or fid in sel]
    n_workers = workers if workers > 0 else min(4, os.cpu_count() or 1, max(1, len(to_run)))

    results: List[Dict[str, Any]] = []
    if to_run:
        if n_workers > 1 and len(to_run) > 1:
            with ProcessPoolExecutor(max_workers=n_workers, initializer=_init_worker, initargs=(str(summary_path),)) as ex:
                results = list(ex.map(_run_task, [(fid, str(out_dir)) for fid in to_run]))
        else:
            results = [_BUILDER_MAP[fid](data, out_dir) for fid in to_run]

    if phase3_summary_path and phase3_summary_path.is_file():
        p3 = json.loads(phase3_summary_path.read_text(encoding="utf-8"))
        if sel is None or "s09_seed_fig05" in sel:
            results.append(make_s09_fig05(p3, out_dir, selected_point=selected_point))
        if sel is None or "s09_seed_fig06" in sel:
            results.append(make_s09_fig06(p3, out_dir, selected_point=selected_point))

    report_name = "stage09_seed_sigma_report.pdf" if (phase3_summary_path and phase3_summary_path.is_file()) else "stage09_seed_sigma_phase2_report.pdf"
    report_pdf = out_dir / report_name
    merge_tool = merge_pdfs([Path(r["pdf"]) for r in results], report_pdf)
    elapsed = time.monotonic() - t0

    index_payload = {
        "schema_version": "stage09_seed_figures_v2",
        "summary_input": str(summary_path),
        "phase3_summary_input": str(phase3_summary_path) if phase3_summary_path else None,
        "selected_point": selected_point if phase3_summary_path else None,
        "report_pdf": str(report_pdf),
        "merge_tool": merge_tool,
        "page_count": len(results),
        "elapsed_seconds": round(elapsed, 3),
        "figures": results,
    }
    (out_dir / "figure_index.json").write_text(json.dumps(index_payload, indent=2), encoding="utf-8")
    return index_payload


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate Stage 09 Phase 2 (+ optional Phase 3) seed figures.")
    parser.add_argument("--summary", type=Path, required=True, help="Path to Phase 2 seed_residuals_summary.json")
    parser.add_argument("--phase3-summary", type=Path, default=None, help="Optional path to Phase 3 phase3_scan_summary.json (adds fig05 & fig06)")
    parser.add_argument("--selected-point", type=str, default="pt4_aniso15", help="Selected Stage 09 operating point label for fig05/fig06")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output directory for png/, pdf/, report PDF, figure_index.json")
    parser.add_argument("--figs", type=str, default=None, help="Comma-separated figure IDs")
    parser.add_argument("--workers", type=int, default=0, help="Parallel worker processes (0 = auto)")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    selected = [s.strip() for s in args.figs.split(",") if s.strip()] if args.figs else None
    payload = generate_stage09_seed_figures(
        args.summary,
        args.out_dir,
        selected_figs=selected,
        workers=args.workers,
        phase3_summary_path=args.phase3_summary,
        selected_point=args.selected_point,
    )
    print(
        f"[seed_sigma_figures] generated={payload['page_count']} pages in {payload['elapsed_seconds']:.2f}s "
        f"-> {payload['report_pdf']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
