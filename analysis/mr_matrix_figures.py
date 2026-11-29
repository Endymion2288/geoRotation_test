#!/usr/bin/env python3
"""English publication-quality figure suite for Stage 10 MR refactor validation.

Strictly obeys `roadmap/05_reference_figures.md`:
  - All titles, axes, legends, and annotations in English.
  - Every figure declares dataset/sample, source event count, tracking mode,
    coordinate frame (`FASER` vs `Rotated ACTS`), reference surface, and truth reference.
  - Common bin edges and shared axes across before/after arms; never hides
    underflow/overflow/invalid tails.
  - Explicitly separates legacy vs physical definitions (`atan(py_A/pz_A)` vs `tan(theta_y)`).
  - Exports per-figure `.png` + vector `.pdf`, combined multi-page
    `mr_refactor_validation_report.pdf`, `bin_counts.json`, and `index.md`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import numpy as np

_FASER_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")
if _FASER_STYLE_SRC.is_dir() and str(_FASER_STYLE_SRC) not in sys.path:
    sys.path.insert(0, str(_FASER_STYLE_SRC))
try:
    import faser_mpl_style as _fms
except Exception:
    _fms = None

KEY_ARMS_ORDER = ("U0_baseline", "R0_rot_only", "U7_all_mr2", "R7_all_stage09")
ARM_COLORS = {
    "U0_baseline": "faser:blue" if _fms else "#0072B2",
    "R0_rot_only": "faser:orange" if _fms else "#E69F00",
    "U7_all_mr2": "faser:green" if _fms else "#009E73",
    "R7_all_stage09": "faser:red" if _fms else "#D55E00",
}


def _hist_centers_edges(h: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    edges = np.linspace(float(h["xmin"]), float(h["xmax"]), int(h["nbins"]) + 1)
    centers = 0.5 * (edges[:-1] + edges[1:])
    counts = np.asarray(h["counts"], dtype=np.float64)
    return edges, centers, counts


def _record_bin_counts(
    bin_counts: dict[str, Any],
    fig_id: str,
    series_name: str,
    hist: Mapping[str, Any],
    selection: str,
) -> None:
    edges = np.linspace(float(hist["xmin"]), float(hist["xmax"]), int(hist["nbins"]) + 1).tolist()
    bin_counts.setdefault(fig_id, {})[series_name] = {
        "bin_edges": edges,
        "counts": list(hist["counts"]),
        "sumw": list(hist.get("sumw", hist["counts"])),
        "sumw2": list(hist.get("sumw2", hist["counts"])),
        "raw_entries": int(hist.get("raw_entries", sum(hist["counts"]))),
        "finite_entries": int(hist.get("finite_entries", sum(hist["counts"]))),
        "underflow": int(hist.get("underflow", 0)),
        "overflow": int(hist.get("overflow", 0)),
        "invalid": int(hist.get("invalid", 0)),
        "selection": selection,
    }


def _save_fig(
    fig: plt.Figure,
    out_dir: Path,
    pdf: PdfPages,
    fig_id: str,
    title: str,
    ref_page: str,
    manifest_entries: list[dict[str, str]],
) -> None:
    png_path = out_dir / f"{fig_id}.png"
    pdf_path = out_dir / f"{fig_id}.pdf"
    fig.savefig(png_path, dpi=180, bbox_inches="tight")
    fig.savefig(pdf_path, bbox_inches="tight")
    pdf.savefig(fig, bbox_inches="tight")
    plt.close(fig)
    manifest_entries.append(
        {
            "fig_id": fig_id,
            "title": title,
            "reference": ref_page,
            "png": str(png_path),
            "pdf": str(pdf_path),
        }
    )


def _header_note(summary: Mapping[str, Any], extra: str = "") -> str:
    ds = summary.get("dataset_id", "unknown")
    tm = summary.get("tracking_mode", "3station_forward")
    arms = summary.get("arms", {})
    n_ev = next(iter(arms.values()))["coverage"]["total_events"] if arms else 0
    base = (
        f"Dataset: {ds} | Mode: {tm} | Source events: {n_ev:,} | "
        f"Frames: Unrot=FASER (+z), Rot=ACTS (+x) | Truth: HepMC prod. + SDO purity>=0.7"
    )
    return f"{base} | {extra}" if extra else base


def generate_figures(
    summary: Mapping[str, Any],
    output_dir: Path,
    *,
    summary_4st: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate the full Stage 10 English validation figure suite."""
    if _fms is not None:
        _fms.use_faser_style("faser")
        plt.rcParams.update(
            {
                "font.size": 10.0,
                "axes.titlesize": 10.0,
                "axes.labelsize": 9.5,
                "xtick.labelsize": 8.5,
                "ytick.labelsize": 8.5,
                "legend.fontsize": 7.8,
                "savefig.dpi": 300,
            }
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    arms: Mapping[str, Any] = summary.get("arms", {})
    if not arms:
        raise ValueError("Summary JSON contains no arms")

    arm_ids = list(arms.keys())
    key_arms = [a for a in KEY_ARMS_ORDER if a in arms] or arm_ids[:4]
    report_pdf_path = output_dir / "mr_refactor_validation_report.pdf"
    bin_counts: dict[str, Any] = {
        "schema_version": 1,
        "dataset_id": summary.get("dataset_id"),
        "tracking_mode": summary.get("tracking_mode"),
        "figures": {},
    }
    fig_index: list[dict[str, str]] = []

    with PdfPages(report_pdf_path) as pdf:
        # ------------------------------------------------------------------
        # Figure 1: Matrix Overview (Eff, Half-Tail, Charge MisID, chi2/ndf)
        # ------------------------------------------------------------------
        fig, axes = plt.subplots(2, 2, figsize=(13, 8.5), sharex=True)
        x = np.arange(len(arm_ids))
        bar_colors = ["#1f77b4" if not arms[a]["geometry_rotation"] else "#d62728" for a in arm_ids]

        def _plot_rate_panel(ax: plt.Axes, rate_key: str, ylabel: str, scale: float = 100.0) -> None:
            ys, elo, ehi = [], [], []
            for a in arm_ids:
                r = arms[a]["rates"].get(rate_key, {})
                val = r.get("rate")
                ys.append(0.0 if val is None else val * scale)
                elo.append(0.0 if r.get("err_lo") is None else r["err_lo"] * scale)
                ehi.append(0.0 if r.get("err_hi") is None else r["err_hi"] * scale)
            ax.bar(x, ys, color=bar_colors, alpha=0.82, edgecolor="black", linewidth=0.5)
            ax.errorbar(x, ys, yerr=[elo, ehi], fmt="none", ecolor="black", capsize=2.5, linewidth=1.0)
            ax.set_ylabel(ylabel)
            ax.grid(axis="y", alpha=0.3)

        _plot_rate_panel(axes[0, 0], "single_track_eff", "Single-Track Efficiency [%] (Wilson 95% CI)")
        _plot_rate_panel(axes[0, 1], "half_tail_frac", "Momentum Left Tail f(p_reco/p_truth < 0.5) [%]")
        _plot_rate_panel(axes[1, 0], "charge_misid", "Charge MisID Rate [%]")

        chi2_meds = [
            0.0 if arms[a]["distributions"]["chi2_ndof"].get("median") is None
            else float(arms[a]["distributions"]["chi2_ndof"]["median"])
            for a in arm_ids
        ]
        axes[1, 1].bar(x, chi2_meds, color=bar_colors, alpha=0.82, edgecolor="black", linewidth=0.5)
        axes[1, 1].set_ylabel("Median chi2/ndf (Good95)")
        axes[1, 1].grid(axis="y", alpha=0.3)

        for ax in (axes[1, 0], axes[1, 1]):
            ax.set_xticks(x)
            ax.set_xticklabels(arm_ids, rotation=45, ha="right", fontsize=8)

        fig.suptitle("Stage 10 MR Refactor Matrix Overview (Blue=Unrotated FASER, Red=Rotated ACTS)", fontsize=12)
        fig.text(0.5, 0.945, _header_note(summary, "Selection: Good95"), ha="center", fontsize=8.5)
        fig.tight_layout(rect=[0, 0, 1, 0.93])
        _save_fig(
            fig, output_dir, pdf,
            "fig01_matrix_overview",
            "16-Arm Matrix Overview (Efficiency, Momentum Left Tail, Charge MisID, Median chi2/ndf)",
            "S07 Acceptance / Blueprint §5.2",
            fig_index,
        )

        # ------------------------------------------------------------------
        # Figure 2: Momentum Resolution p_reco / p_truth (Linear + Log Tail)
        # ------------------------------------------------------------------
        fig, (ax_lin, ax_log) = plt.subplots(1, 2, figsize=(12.5, 4.8))
        for aid in key_arms:
            h = arms[aid]["histograms"]["p_ratio"]
            edges, centers, counts = _hist_centers_edges(h)
            total = max(1.0, float(np.sum(counts)) + float(h["underflow"]) + float(h["overflow"]))
            norm = counts / total
            c = ARM_COLORS.get(aid, None)
            lbl = (
                f"{aid} (N={h['finite_entries']:,}, "
                f"UF={h['underflow']}, OF={h['overflow']}, inv={h['invalid']})"
            )
            ax_lin.step(edges[:-1], norm, where="post", label=lbl, color=c, linewidth=1.4)
            ax_log.step(edges[:-1], np.maximum(norm, 1e-6), where="post", label=lbl, color=c, linewidth=1.4)
            _record_bin_counts(bin_counts["figures"], "fig02_momentum_ratio", aid, h, "Good95 + SDO purity>=0.7")

        ax_lin.axvline(0.5, color="gray", linestyle="--", linewidth=0.9)
        ax_lin.axvline(1.0, color="black", linestyle=":", linewidth=0.9)
        ax_lin.set_xlabel("p_reco / p_truth (HepMC production truth)")
        ax_lin.set_ylabel("Normalized fraction per bin (incl. UF/OF)")
        ax_lin.set_title("Linear Scale")
        ax_lin.legend(fontsize=7.5)
        ax_lin.grid(alpha=0.3)

        ax_log.axvline(0.5, color="gray", linestyle="--", linewidth=0.9)
        ax_log.set_yscale("log")
        ax_log.set_xlabel("p_reco / p_truth (HepMC production truth)")
        ax_log.set_ylabel("Normalized fraction per bin (log scale)")
        ax_log.set_title("Log Scale (Left-Tail Inspection)")
        ax_log.grid(alpha=0.3)

        fig.suptitle("Momentum Resolution p_reco / p_truth Across Key Matrix Arms", fontsize=12)
        fig.text(0.5, 0.935, _header_note(summary, "Common binning: 200 bins in [0, 2]"), ha="center", fontsize=8.5)
        fig.tight_layout(rect=[0, 0, 1, 0.91])
        _save_fig(
            fig, output_dir, pdf,
            "fig02_momentum_ratio",
            "Momentum Resolution p_reco/p_truth Overlay (Linear + Log Tail)",
            "problem.pdf p3; geometryRotation.pdf p16-18",
            fig_index,
        )

        # ------------------------------------------------------------------
        # Figure 3: Exact test_pResolution 9-Layer P/F/S Panel (if present)
        # ------------------------------------------------------------------
        states_arm = next((a for a in reversed(key_arms) if arms[a].get("states_9layer", {}).get("present")), None)
        if states_arm:
            st9 = arms[states_arm]["states_9layer"]
            fig, axes = plt.subplots(3, 3, figsize=(12.5, 9.5), sharex=True)
            comp_styles = [("prt", "Predicted", "green"), ("flt", "Filtered", "red"), ("smt", "Smoothed", "blue")]
            for s in range(3):
                for l in range(3):
                    ax = axes[s, l]
                    ymax = 1.0
                    for ck, clbl, col in comp_styles:
                        key = f"{ck}_st{s + 1}_l{l}"
                        h = st9["layers"][key]
                        edges, _, counts = _hist_centers_edges(h)
                        ymax = max(ymax, float(np.max(counts)) if counts.size else 1.0)
                        ax.step(
                            edges[:-1],
                            counts,
                            where="post",
                            color=col,
                            linewidth=1.1,
                            label=f"{clbl} (N={h['raw_entries']}, inv={h['invalid']})",
                        )
                        _record_bin_counts(
                            bin_counts["figures"],
                            "fig03_states_9layer_pfs",
                            f"{states_arm}_{key}",
                            h,
                            "chi2Sum/NDF<20 && rMax_smt<90 && NDF>9",
                        )
                    ax.set_ylim(0.0, 1.25 * ymax)
                    ax.set_title(f"Station {s + 1}, Layer {l}", fontsize=9)
                    ax.grid(alpha=0.25)
                    if s == 2:
                        ax.set_xlabel("(p_state - p_truth) / p_truth")
                    if l == 0:
                        ax.set_ylabel("Raw Entries")
                    if s == 0 and l == 2:
                        ax.legend(fontsize=7)
            fig.suptitle(
                f"test_pResolution 9-Layer P/F/S Residuals ({states_arm}; chi2Sum/NDF<20, rMax_smt<90, NDF>9)",
                fontsize=11.5,
            )
            fig.text(
                0.5, 0.95,
                _header_note(summary, f"Tracks passing macro cut: {st9['n_tracks_pass_macro_cut']:,} / {st9['n_tracks_total']:,}"),
                ha="center", fontsize=8.5,
            )
            fig.tight_layout(rect=[0, 0, 1, 0.935])
            _save_fig(
                fig, output_dir, pdf,
                "fig03_states_9layer_pfs",
                "Exact test_pResolution 3x3 Station/Layer Predicted/Filtered/Smoothed Residuals",
                "geometryRotation.pdf p17; test_pResolution commit 33ca2281",
                fig_index,
            )

        # ------------------------------------------------------------------
        # Figure 4: Charge MisID vs Truth Momentum & tan(theta_y) Phys vs Legacy
        # ------------------------------------------------------------------
        fig, (ax_q, ax_ang) = plt.subplots(1, 2, figsize=(12.5, 4.8))
        p_labels = [b["label"] for b in arms[key_arms[0]]["p_bins"]]
        px = np.arange(len(p_labels))
        for aid in key_arms:
            pb = arms[aid]["p_bins"]
            rates_p = [0.0 if b["charge_misid_rate"]["rate"] is None else b["charge_misid_rate"]["rate"] * 100.0 for b in pb]
            elo_p = [0.0 if b["charge_misid_rate"]["err_lo"] is None else b["charge_misid_rate"]["err_lo"] * 100.0 for b in pb]
            ehi_p = [0.0 if b["charge_misid_rate"]["err_hi"] is None else b["charge_misid_rate"]["err_hi"] * 100.0 for b in pb]
            ax_q.errorbar(px, rates_p, yerr=[elo_p, ehi_p], marker="o", capsize=3, label=aid, color=ARM_COLORS.get(aid))
        ax_q.set_xticks(px)
        ax_q.set_xticklabels(p_labels)
        ax_q.set_xlabel("Truth Momentum Bin [GeV]")
        ax_q.set_ylabel("Charge MisID Rate [%]")
        ax_q.set_title("Charge MisID vs Truth Momentum (Wilson 95% CI)")
        ax_q.legend(fontsize=8)
        ax_q.grid(alpha=0.3)

        for aid in key_arms:
            h_phys = arms[aid]["histograms"]["tan_theta_y_phys"]
            edges, _, counts = _hist_centers_edges(h_phys)
            tot = max(1.0, float(np.sum(counts)))
            ax_ang.step(edges[:-1], counts / tot, where="post", label=f"{aid} [physical py_F/pz_F]", color=ARM_COLORS.get(aid))
            _record_bin_counts(bin_counts["figures"], "fig04_charge_and_slope", f"{aid}_phys_tan_ty", h_phys, "Good95 physical FASER")
            if arms[aid]["geometry_rotation"]:
                h_leg = arms[aid]["histograms"]["legacy_angle"]
                el, _, cl = _hist_centers_edges(h_leg)
                ax_ang.step(el[:-1], cl / max(1.0, float(np.sum(cl))), where="post", linestyle="--", alpha=0.55, label=f"{aid} [LEGACY atan(py_A/pz_A)]")
                _record_bin_counts(bin_counts["figures"], "fig04_charge_and_slope", f"{aid}_legacy_angle", h_leg, "Good95 LEGACY raw component")
        ax_ang.set_xlabel("Track Vertical Slope tan(theta_y) [rad] (Physical vs LEGACY)")
        ax_ang.set_ylabel("Normalized Fraction")
        ax_ang.set_title("Vertical Slope Distribution (Physical FASER vs Legacy)")
        ax_ang.legend(fontsize=7)
        ax_ang.grid(alpha=0.3)

        fig.suptitle("Charge MisID Spectrum and Physical vs Legacy Slope Comparison", fontsize=12)
        fig.text(0.5, 0.935, _header_note(summary), ha="center", fontsize=8.5)
        fig.tight_layout(rect=[0, 0, 1, 0.91])
        _save_fig(
            fig, output_dir, pdf,
            "fig04_charge_and_slope",
            "Charge MisID vs Truth Momentum and Physical tan(theta_y) vs Legacy Angle",
            "Alma 9 Validation Overview p16-27; geometryRotation.pdf p19-20",
            fig_index,
        )

        # ------------------------------------------------------------------
        # Figure 5: Deconfounded 3-Subset Same-Event / Same-Track Panel (if paired)
        # ------------------------------------------------------------------
        paired_arm = next((a for a in reversed(key_arms) if arms[a].get("paired", {}).get("present")), None)
        if paired_arm:
            pr = arms[paired_arm]["paired"]
            fig, (ax_hm, ax_s3) = plt.subplots(1, 2, figsize=(12.2, 4.8))
            mat = np.asarray(pr["subset1_transition_4x4"], dtype=np.int64)
            im = ax_hm.imshow(mat, cmap="Blues")
            labels_4 = ["Good+CorrectQ", "Good+WrongQ", "Reco+FailQual", "Unreco"]
            ax_hm.set_xticks(range(4))
            ax_hm.set_yticks(range(4))
            ax_hm.set_xticklabels(labels_4, rotation=25, ha="right", fontsize=8)
            ax_hm.set_yticklabels(labels_4, fontsize=8)
            ax_hm.set_xlabel(f"Test Arm: {paired_arm}")
            ax_hm.set_ylabel(f"Reference Arm: {pr.get('ref_arm_id', 'ref')}")
            ax_hm.set_title("Subset 1: Unconditional 4x4 Transition Matrix")
            for r in range(4):
                for c in range(4):
                    ax_hm.text(c, r, f"{mat[r, c]:,}", ha="center", va="center", fontsize=8, color="black")
            fig.colorbar(im, ax=ax_hm, fraction=0.046)

            s3 = pr["subset3_hit_identity"]
            cats = ["Exact Same-Hit\n(J=1.0)", "Hit-Reassigned\n(J<1.0)", "Gained\n(Test only)", "Lost\n(Ref only)"]
            vals = [s3["n_exact_same_hit"], s3["n_hit_reassigned"], s3["n_gained_tracks"], s3["n_lost_tracks"]]
            ax_s3.bar(cats, vals, color=["#2ca02c", "#ff7f0e", "#1f77b4", "#d62728"], alpha=0.85, edgecolor="black")
            ax_s3.set_ylabel("Matched Particle / Track Count")
            ax_s3.set_title("Subset 3: Hit-Identity Decomposition (Deconfounded)")
            ax_s3.grid(axis="y", alpha=0.3)

            fig.suptitle(f"Deconfounded Same-Event / Same-Track Analysis ({pr.get('ref_arm_id')} -> {paired_arm})", fontsize=12)
            fig.text(0.5, 0.935, _header_note(summary, f"Paired events: {pr['n_events_compared']:,}"), ha="center", fontsize=8.5)
            fig.tight_layout(rect=[0, 0, 1, 0.91])
            _save_fig(
                fig, output_dir, pdf,
                "fig05_paired_3subset",
                "Deconfounded 3-Subset Transition Matrix and Hit-Identity Decomposition",
                "Blueprint §5.4 3-Subset Protocol",
                fig_index,
            )

        # ------------------------------------------------------------------
        # Figure 6: Seed Target-Plane Residuals & Pulls (if seed_metrics present)
        # ------------------------------------------------------------------
        seed_arms = [a for a in key_arms if arms[a].get("seed_metrics", {}).get("present")]
        if seed_arms:
            fig, (ax_ty, ax_p) = plt.subplots(1, 2, figsize=(12.2, 4.6))
            for aid in seed_arms:
                sm = arms[aid]["seed_metrics"]
                hty = sm["hist_res_ty"]
                et, _, ct = _hist_centers_edges(hty)
                ax_ty.step(et[:-1] * 1e3, ct / max(1.0, float(np.sum(ct))), where="post", label=f"{aid} (N={sm['n_seeds_matched']:,})", color=ARM_COLORS.get(aid))
                _record_bin_counts(bin_counts["figures"], "fig06_seed_residuals", f"{aid}_res_ty", hty, "Matched seeds physical FASER target plane")

                hp = sm["hist_res_p_rel"]
                ep, _, cp = _hist_centers_edges(hp)
                ax_p.step(ep[:-1], cp / max(1.0, float(np.sum(cp))), where="post", label=aid, color=ARM_COLORS.get(aid))
                _record_bin_counts(bin_counts["figures"], "fig06_seed_residuals", f"{aid}_res_p_rel", hp, "Matched seeds physical FASER target plane")
            ax_ty.set_xlabel("Seed Residual delta(t_y) [mrad] (Physical FASER Target Plane)")
            ax_ty.set_ylabel("Normalized Fraction")
            ax_ty.set_title("Seed Vertical Slope Residual")
            ax_ty.legend(fontsize=8)
            ax_ty.grid(alpha=0.3)

            ax_p.set_xlabel("Seed Relative Momentum Residual (p_seed - p_truth) / p_truth")
            ax_p.set_ylabel("Normalized Fraction")
            ax_p.set_title("Seed Relative Momentum Residual")
            ax_p.legend(fontsize=8)
            ax_p.grid(alpha=0.3)

            fig.suptitle("Seed Parameter Residuals on Physical FASER Target Plane", fontsize=12)
            fig.text(0.5, 0.935, _header_note(summary, "Surface: z_F = targetZPosition"), ha="center", fontsize=8.5)
            fig.tight_layout(rect=[0, 0, 1, 0.91])
            _save_fig(
                fig, output_dir, pdf,
                "fig06_seed_residuals",
                "Seed Parameter Residuals on Physical FASER Target Plane",
                "problem.pdf p3; Blueprint §5.4 SeedKey",
                fig_index,
            )

        # ------------------------------------------------------------------
        # Figure 7: Optional 3-Station vs 4-Station IFT Comparison
        # ------------------------------------------------------------------
        if summary_4st and summary_4st.get("arms"):
            arms4 = summary_4st["arms"]
            shared_arms = [a for a in key_arms if a in arms4]
            if shared_arms:
                fig, (ax_e, ax_c) = plt.subplots(1, 2, figsize=(11.5, 4.6))
                xs = np.arange(len(shared_arms))
                w = 0.36
                e3 = [100.0 * (arms[a]["rates"]["single_track_eff"]["rate"] or 0.0) for a in shared_arms]
                e4 = [100.0 * (arms4[a]["rates"]["single_track_eff"]["rate"] or 0.0) for a in shared_arms]
                ax_e.bar(xs - w / 2, e3, w, label="3-Station (masked [0..5])", color="#1f77b4")
                ax_e.bar(xs + w / 2, e4, w, label="4-Station IFT (masked [])", color="#ff7f0e")
                ax_e.set_xticks(xs)
                ax_e.set_xticklabels(shared_arms, rotation=20, ha="right")
                ax_e.set_ylabel("Single-Track Efficiency [%]")
                ax_e.set_title("3-Station vs 4-Station IFT Efficiency")
                ax_e.legend(fontsize=8)
                ax_e.grid(axis="y", alpha=0.3)

                c3 = [float(arms[a]["distributions"]["chi2_ndof"].get("median") or 0.0) for a in shared_arms]
                c4 = [float(arms4[a]["distributions"]["chi2_ndof"].get("median") or 0.0) for a in shared_arms]
                ax_c.bar(xs - w / 2, c3, w, label="3-Station", color="#1f77b4")
                ax_c.bar(xs + w / 2, c4, w, label="4-Station IFT", color="#ff7f0e")
                ax_c.set_xticks(xs)
                ax_c.set_xticklabels(shared_arms, rotation=20, ha="right")
                ax_c.set_ylabel("Median chi2/ndf")
                ax_c.set_title("3-Station vs 4-Station IFT Median chi2/ndf")
                ax_c.legend(fontsize=8)
                ax_c.grid(axis="y", alpha=0.3)

                fig.suptitle("3-Station vs 4-Station IFT Paired Tracking Comparison", fontsize=12)
                fig.text(0.5, 0.935, _header_note(summary), ha="center", fontsize=8.5)
                fig.tight_layout(rect=[0, 0, 1, 0.91])
                _save_fig(
                    fig, output_dir, pdf,
                    "fig07_3st_vs_4st_ift",
                    "3-Station vs 4-Station IFT Paired Efficiency and chi2/ndf Comparison",
                    "Blueprint §5.3 3-st vs 4-st Coverage",
                    fig_index,
                )

    bin_counts_path = output_dir / "bin_counts.json"
    bin_counts_path.write_text(json.dumps(bin_counts, indent=2) + "\n")

    index_lines = [
        "# Stage 10 MR Refactor Validation Figure Index",
        "",
        f"- **Dataset**: `{summary.get('dataset_id')}`",
        f"- **Tracking Mode**: `{summary.get('tracking_mode')}`",
        f"- **Multi-page Report PDF**: `{report_pdf_path}`",
        f"- **Bin Counts JSON**: `{bin_counts_path}`",
        "",
        "| Figure ID | Title | Reference | PNG | PDF |",
        "| --- | --- | --- | --- | --- |",
    ]
    for entry in fig_index:
        index_lines.append(
            f"| `{entry['fig_id']}` | {entry['title']} | {entry['reference']} | `{entry['png']}` | `{entry['pdf']}` |"
        )
    index_path = output_dir / "index.md"
    index_path.write_text("\n".join(index_lines) + "\n")

    return {
        "report_pdf": str(report_pdf_path),
        "bin_counts_json": str(bin_counts_path),
        "index_md": str(index_path),
        "figures": fig_index,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Stage 10 MR refactor English validation figures.")
    parser.add_argument("--summary-json", type=Path, required=True, help="Merged Gate P1 summary JSON from mr_matrix_analyze.py")
    parser.add_argument("--summary-4st-json", type=Path, default=None, help="Optional 4-station IFT summary JSON for 3st vs 4st plot")
    parser.add_argument("--output-dir", type=Path, required=True, help="Output directory for PNG/PDF/bin_counts/index.md")
    args = parser.parse_args(argv)

    summary = json.loads(args.summary_json.read_text())
    summary_4st = json.loads(args.summary_4st_json.read_text()) if args.summary_4st_json else None
    result = generate_figures(summary, args.output_dir, summary_4st=summary_4st)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
