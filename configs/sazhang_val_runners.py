#!/usr/bin/env python3
"""Phase 4B HTCondor validation runners & compact worker-side reducers for `feat/georotation-tracking-mr`.

Strictly tests the Tier-3 EOS install with DEFAULT CLI ON (zero extra tracking flags)
for rotated validation, plus explicit `--no-geometryRotation` for real-data controls:
  - `mc`: Muon MC (`100116`, `100117`) & Dark Photon MC (`110051`, `110033`)
      * Single-pass Athena reco matching `faser_reco.py` defaults (4 CKF instances:
        3st fwd/bwd + 4st fwd/bwd; zero tracking/geometry/material overrides).
      * Reduces all 4 CKF `summary.root` (plus `states.root` for 110051 exact
        `test_pResolution` 9-layer P/F/S) via `mr_matrix_reduce`.
      * Extracts q/p residual histograms, Dark Photon `dp_pair` (OS/SS/swap), and
        runs literal Tier-3 `faser_ntuple_maker.py` for 3-st/4-st `merge` (+ 3-st fwd
        POCA vertexing on 110051/110033) on scratch xAOD, reducing to compact JSON.
      * Deletes ALL scratch xAOD/PHYS/summary/states ROOT files before exit.
  - `overlay`: Overlay Tier-2 36 shards (`008749`, `10004X`)
      * Runs default rotated 3-station forward CKF2 + `TwoTrackOverlayNTuplerAlg`
        (zero tracking/geometry/material overrides) + `overlay_acts_to_faser --rotate 1`.
      * Reduces normalized FASER-frame `nt` directly in worker scratch via ROOT C++ JIT
        using the exact `wave4_overlay_analyze.cpp` 7-region & 25-bin `|dY0|`/`dR1` logic.
      * Deletes scratch ROOT files before exit; saves only compact JSON.
  - `realdata`: Full RAW segments (`015849`, `020012`)
      * Runs literal Tier-3 `faser_reco.py` (DEFAULT CLI ON or `--no-geometryRotation`)
        -> scratch xAOD -> literal Tier-3 `faser_ntuple_maker.py` (`--useIFT --CKFTrackType merge`
        and 3-st forward).
      * Reduces PHYS `nt` to compact JSON + histograms + compact per-track NPZ
        (for exact eventID-matched PixelPreshower rotated vs unrotated comparison).
      * Deletes scratch xAOD and scratch PHYS before exit.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any, Mapping, Sequence

TRACKING_LIB_KEYWORDS: tuple[str, ...] = (
    "FaserActs",
    "RootWriterTools",
    "TrackingTruthUtils",
    "TrackerSegmentFit",
    "NtupleDumper",
    "FaserGeoModel",
    "TwoTrackOverlayStudies",
)

GEOMETRY_PRESET_MAP: dict[str, str] = {
    "TI12Data04": "FASERNU-04",
    "TI12MC04": "FASERNU-04",
    "TI12Data05": "FASERNU-05",
    "TI12MC05": "FASERNU-05",
    "FASERNU-04": "FASERNU-04",
    "FASERNU-05": "FASERNU-05",
}

P_BIN_EDGES: tuple[float, ...] = (0.0, 20.0, 50.0, 100.0, 300.0, 1.0e9)
P_BIN_LABELS: tuple[str, ...] = ("<20", "20-50", "50-100", "100-300", ">300")

# Exact NtupleDumperAlg.cxx:557-575 extrapolation branches (dummy sentinel = 999999)
EXTRAPOLATION_STATIONS: tuple[tuple[str, str, str], ...] = (
    ("VetoNu", "Track_X_atVetoNu", "Track_Y_atVetoNu"),
    ("VetoStation1", "Track_X_atVetoStation1", "Track_Y_atVetoStation1"),
    ("VetoStation2", "Track_X_atVetoStation2", "Track_Y_atVetoStation2"),
    ("Trig", "Track_X_atTrig", "Track_Y_atTrig"),
)
EXTRAPOLATION_SENTINEL_ABS_MM: float = 1.0e5

REQUIRED_OVERLAY_LIB_PREFIXES: tuple[str, ...] = (
    "libFaserActsGeometry",
    "libFaserActsKalmanFilter",
)


def is_valid_extrapolation_xy(x: float, y: float) -> bool:
    """Return True iff extrapolated (x, y) is finite and below the NtupleDumper 999999 sentinel."""
    return (
        math.isfinite(x)
        and math.isfinite(y)
        and abs(x) < EXTRAPOLATION_SENTINEL_ABS_MM
        and abs(y) < EXTRAPOLATION_SENTINEL_ABS_MM
    )


def assert_overlay_libs_loaded(
    loaded_libs: Sequence[str],
    *,
    overlay_run: str | None = None,
    require_overlay: bool | None = None,
    required_prefixes: Sequence[str] = REQUIRED_OVERLAY_LIB_PREFIXES,
) -> dict[str, Any]:
    """Verify required libraries resolved from CALYPSO_OVERLAY_RUN when REQUIRE_CALYPSO_OVERLAY=1."""
    req = (
        os.environ.get("REQUIRE_CALYPSO_OVERLAY", "").strip() == "1"
        if require_overlay is None
        else bool(require_overlay)
    )
    ov_dir = (
        os.environ.get("CALYPSO_OVERLAY_RUN", "").strip()
        if overlay_run is None
        else str(overlay_run).strip()
    )
    if not req:
        return {"required": False, "overlay_run": ov_dir, "verified": False, "matched_libs": []}
    if not ov_dir:
        raise RuntimeError("REQUIRE_CALYPSO_OVERLAY=1 is set, but CALYPSO_OVERLAY_RUN is empty.")

    raw_prefix = ov_dir.rstrip("/") + "/"
    real_prefix = os.path.realpath(ov_dir).rstrip("/") + "/"

    def _under_ov(path_s: str) -> bool:
        if path_s.startswith(raw_prefix) or path_s.startswith(real_prefix):
            return True
        try:
            return os.path.realpath(path_s).startswith(real_prefix)
        except OSError:
            return False

    matched: list[str] = []
    problems: list[str] = []
    for prefix in required_prefixes:
        hits = [p for p in loaded_libs if os.path.basename(p).startswith(prefix)]
        if not hits:
            problems.append(f"{prefix}: not found in loaded_libs")
            continue
        in_ov = [p for p in hits if _under_ov(p)]
        outside = [p for p in hits if not _under_ov(p)]
        if not in_ov:
            problems.append(f"{prefix}: loaded only outside {ov_dir}: {outside}")
        elif outside:
            problems.append(f"{prefix}: mixed overlay/non-overlay loads: in={in_ov}, out={outside}")
        else:
            matched.extend(in_ov)
    if problems:
        raise RuntimeError("Overlay library verification failed: " + "; ".join(problems))
    return {
        "required": True,
        "overlay_run": ov_dir,
        "verified": True,
        "matched_libs": sorted(set(matched)),
    }


def collect_loaded_libs() -> list[str]:
    proc_maps = Path("/proc/self/maps")
    if not proc_maps.is_file():
        return []
    libs: set[str] = set()
    try:
        for line in proc_maps.read_text(errors="replace").splitlines():
            parts = line.split()
            if not parts:
                continue
            path = parts[-1]
            if ".so" not in path or not path.startswith("/"):
                continue
            if any(f"/lib{kw}" in path or f"/{kw}" in path for kw in TRACKING_LIB_KEYWORDS):
                libs.add(path)
    except OSError:
        return []
    return sorted(libs)


def make_hist_dict(values: Sequence[float], xmin: float, xmax: float, nbins: int) -> dict[str, Any]:
    counts = [0] * nbins
    sumw = [0.0] * nbins
    sumw2 = [0.0] * nbins
    raw_entries = 0
    finite_entries = 0
    underflow = 0
    overflow = 0
    invalid = 0
    span = xmax - xmin
    for x in values:
        raw_entries += 1
        if not math.isfinite(x):
            invalid += 1
            continue
        finite_entries += 1
        if x < xmin:
            underflow += 1
        elif x >= xmax:
            overflow += 1
        else:
            idx = int((x - xmin) / span * nbins)
            if idx < 0:
                idx = 0
            elif idx >= nbins:
                idx = nbins - 1
            counts[idx] += 1
            sumw[idx] += 1.0
            sumw2[idx] += 1.0
    return {
        "xmin": float(xmin),
        "xmax": float(xmax),
        "nbins": int(nbins),
        "raw_entries": int(raw_entries),
        "finite_entries": int(finite_entries),
        "underflow": int(underflow),
        "overflow": int(overflow),
        "invalid": int(invalid),
        "counts": counts,
        "sumw": sumw,
        "sumw2": sumw2,
    }


def dist_stats(values: Sequence[float]) -> dict[str, Any]:
    import numpy as np

    arr = np.asarray([x for x in values if math.isfinite(x)], dtype=np.float64)
    if arr.size == 0:
        return {
            "n": 0,
            "mean": None,
            "std": None,
            "median": None,
            "q16": None,
            "q84": None,
            "iqr68": None,
            "q95": None,
            "q99": None,
            "abs_q95": None,
            "min": None,
            "max": None,
        }
    q16, q50, q84, q95, q99 = np.quantile(arr, [0.15865, 0.5, 0.84135, 0.95, 0.99])
    abs_q95 = float(np.quantile(np.abs(arr), 0.95))
    return {
        "n": int(arr.size),
        "mean": float(np.mean(arr)),
        "std": float(np.std(arr)),
        "median": float(q50),
        "q16": float(q16),
        "q84": float(q84),
        "iqr68": float(0.5 * (q84 - q16)),
        "q95": float(q95),
        "q99": float(q99),
        "abs_q95": abs_q95,
        "min": float(np.min(arr)),
        "max": float(np.max(arr)),
    }


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n")
    tmp.replace(path)


def pdg_to_charge(pdg: int) -> int:
    if pdg in (-11, -13, -15, 211, 321, 2212):
        return 1
    if pdg in (11, 13, 15, -211, -321, -2212):
        return -1
    return 0


def load_truth_charges_from_phys(phys_root: Path) -> list[dict[int, int]]:
    """Return per-event map {canonical_barcode: true_charge} from MC PHYS nt tree."""
    import ROOT

    f = ROOT.TFile.Open(str(phys_root), "READ")
    if not f or f.IsZombie():
        return []
    try:
        t = f.Get("nt")
        if not t:
            return []
        branches = {b.GetName() for b in t.GetListOfBranches()}
        if not ("truth_barcode" in branches and "truth_pdg" in branches):
            return []
        t.SetBranchStatus("*", 0)
        t.SetBranchStatus("truth_barcode", 1)
        t.SetBranchStatus("truth_pdg", 1)
        out: list[dict[int, int]] = []
        n_ent = int(t.GetEntries())
        for i in range(n_ent):
            t.GetEntry(i)
            qmap: dict[int, int] = {}
            nbc = len(t.truth_barcode)
            npdg = len(t.truth_pdg)
            for k in range(min(nbc, npdg)):
                raw_bc = int(t.truth_barcode[k])
                bc = 0 if raw_bc == 0 else (raw_bc % 1000000)
                q = pdg_to_charge(int(t.truth_pdg[k]))
                if bc > 0 and q != 0:
                    qmap[bc] = q
            out.append(qmap)
        return out
    finally:
        f.Close()


def reduce_summary_extra(
    summary_root: Path,
    mode_name: str,
    truth_charges_by_event: Sequence[Mapping[int, int]] | None = None,
    purity_min: float = 0.7,
) -> dict[str, Any]:
    """Extract q/p residuals, p-binned q/p histograms, and Dark Photon OS/SS/swap pair counts from summary.root."""
    import ROOT

    f = ROOT.TFile.Open(str(summary_root), "READ")
    if not f or f.IsZombie():
        raise RuntimeError(f"Cannot open summary ROOT: {summary_root}")
    try:
        tr = f.Get("tree")
        if not tr:
            raise RuntimeError(f"Missing TTree 'tree' in {summary_root}")

        qop_res_all: list[float] = []
        qop_res_by_p: list[list[float]] = [[] for _ in P_BIN_LABELS]
        p_ratio_all: list[float] = []
        p_rel_all: list[float] = []

        # Dark photon / 2-track OS/SS/swap counters (exact Stage 11 dp_pair definition)
        n_events_os_fid = 0
        n_events_2trk = 0
        n_events_os = 0
        n_events_ss_pp = 0
        n_events_ss_mm = 0
        n_events_swap = 0

        # Track-level charge & half-tail counters
        n_fid_total = 0
        n_primary = 0
        n_true_pos = 0
        n_true_neg = 0
        n_pos_reco_pos = 0
        n_pos_reco_neg = 0
        n_neg_reco_pos = 0
        n_neg_reco_neg = 0
        n_half_tail = 0

        n_entries = int(tr.GetEntries())
        branches = {b.GetName() for b in tr.GetListOfBranches()}
        has_sihits = (
            "siHitParticleId" in branches
            and "siHitParticleIsFiducial" in branches
            and "siHitParticleP" in branches
        )
        has_rmax = "rMax_hit" in branches
        has_t_charge = "t_charge" in branches

        # Activate only needed branches matching RootTrajectorySummaryWriterTool / mr_matrix_reduce.cpp
        tr.SetBranchStatus("*", 0)
        for bn in (
            "event_nr",
            "siHitParticleId",
            "siHitParticleIsFiducial",
            "siHitParticleP",
            "hasFittedParams",
            "nMeasurements",
            "nMajorityHits",
            "majorityParticleId",
            "chi2Sum",
            "NDF",
            "rMax_hit",
            "eQOP_fit",
            "t_p",
            "t_charge",
        ):
            if bn in branches:
                tr.SetBranchStatus(bn, 1)

        for i in range(n_entries):
            tr.GetEntry(i)
            ev_qmap = truth_charges_by_event[i] if (truth_charges_by_event and i < len(truth_charges_by_event)) else {}

            # Build fiducial truth map: canonical_bc -> (p_GeV, true_charge)
            fid_map: dict[int, tuple[float, int]] = {}
            if has_sihits:
                nh = min(len(tr.siHitParticleId), len(tr.siHitParticleIsFiducial), len(tr.siHitParticleP))
                for h in range(nh):
                    if int(tr.siHitParticleIsFiducial[h]) != 1:
                        continue
                    raw_bc = int(tr.siHitParticleId[h])
                    bc = 0 if raw_bc == 0 else (raw_bc % 1000000)
                    if bc == 0 or bc in fid_map:
                        continue
                    p_gev = float(tr.siHitParticleP[h]) * 1.0e-3
                    if p_gev <= 0.0 or not math.isfinite(p_gev):
                        continue
                    fid_map[bc] = (p_gev, int(ev_qmap.get(bc, 0)))

            # Collect Good95 tracks matched to fiducial truth (exact mr_matrix_reduce.cpp cuts)
            n_tr = min(
                len(tr.nMeasurements),
                len(tr.chi2Sum),
                len(tr.NDF),
                len(tr.hasFittedParams),
                len(tr.eQOP_fit),
                len(tr.rMax_hit) if has_rmax else len(tr.eQOP_fit),
            )
            good_cands: dict[int, list[tuple[int, int, float, int, float, int, float, int]]] = {}
            bc_charge_from_trk: dict[int, int] = {}

            for t in range(n_tr):
                has_fit = bool(tr.hasFittedParams[t])
                n_meas = int(tr.nMeasurements[t])
                n_maj = int(tr.nMajorityHits[t]) if t < len(tr.nMajorityHits) else 0
                raw_bc = int(tr.majorityParticleId[t]) if t < len(tr.majorityParticleId) else 0
                bc = 0 if raw_bc == 0 else (raw_bc % 1000000)
                ndf = int(tr.NDF[t])
                chi2 = float(tr.chi2Sum[t])
                rmax = float(tr.rMax_hit[t]) if has_rmax else 0.0
                qop = float(tr.eQOP_fit[t])
                t_p_gev = float(tr.t_p[t]) if t < len(tr.t_p) else float("nan")
                t_q = int(tr.t_charge[t]) if (has_t_charge and t < len(tr.t_charge)) else 0

                if not has_fit or n_meas < 12 or ndf <= 0:
                    continue
                if not math.isfinite(chi2) or (chi2 / ndf) >= 25.0:
                    continue
                if has_rmax and (not math.isfinite(rmax) or rmax >= 95.0):
                    continue
                if not math.isfinite(qop) or abs(qop) <= 0.0:
                    continue
                purity = (n_maj / n_meas) if n_meas > 0 else 0.0
                if bc == 0 or purity < purity_min:
                    continue
                if has_sihits and bc not in fid_map:
                    continue
                if t_q in (-1, 1):
                    bc_charge_from_trk[bc] = t_q
                q_reco = 1 if qop > 0.0 else -1
                good_cands.setdefault(bc, []).append(
                    (-n_maj, -n_meas, chi2 / ndf, t, qop, q_reco, t_p_gev, t_q)
                )

            n_fid_total += len(fid_map)

            # Determine best Good95 match per fiducial truth particle
            best_by_bc: dict[int, tuple[float, int, float, int]] = {}
            for bc, (fid_p, fid_q) in fid_map.items():
                cands = good_cands.get(bc)
                if not cands:
                    continue
                cands.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
                _, _, _, _, qop, q_reco, t_p_gev, t_q = cands[0]
                eff_tq = t_q if t_q in (-1, 1) else (fid_q if fid_q in (-1, 1) else bc_charge_from_trk.get(bc, 0))
                eff_tp = fid_p if (fid_p > 0.0 and math.isfinite(fid_p)) else t_p_gev
                best_by_bc[bc] = (qop, q_reco, eff_tp, eff_tq)

                n_primary += 1
                p_reco = 1.0 / abs(qop)
                if eff_tp > 0.0 and math.isfinite(eff_tp):
                    p_rat = p_reco / eff_tp
                    p_rel = p_rat - 1.0
                    p_ratio_all.append(p_rat)
                    p_rel_all.append(p_rel)
                    if p_rat < 0.5:
                        n_half_tail += 1
                    if eff_tq in (-1, 1):
                        qop_true = eff_tq / eff_tp
                        qop_res = (qop - qop_true) / abs(qop_true)
                        qop_res_all.append(qop_res)
                        for b_idx in range(len(P_BIN_LABELS)):
                            if P_BIN_EDGES[b_idx] <= eff_tp < P_BIN_EDGES[b_idx + 1]:
                                qop_res_by_p[b_idx].append(qop_res)
                                break
                        if eff_tq == 1:
                            n_true_pos += 1
                            if q_reco == 1:
                                n_pos_reco_pos += 1
                            else:
                                n_pos_reco_neg += 1
                        else:
                            n_true_neg += 1
                            if q_reco == -1:
                                n_neg_reco_neg += 1
                            else:
                                n_neg_reco_pos += 1

            # Dark Photon OS/SS/swap pair evaluation (events with >=1 fid pos and >=1 fid neg)
            pos_bcs = [bc for bc, (_, fq) in fid_map.items() if (fq == 1 or bc_charge_from_trk.get(bc) == 1)]
            neg_bcs = [bc for bc, (_, fq) in fid_map.items() if (fq == -1 or bc_charge_from_trk.get(bc) == -1)]
            if len(pos_bcs) >= 1 and len(neg_bcs) >= 1:
                n_events_os_fid += 1
                lead_pos = max(pos_bcs, key=lambda b: fid_map[b][0])
                lead_neg = max(neg_bcs, key=lambda b: fid_map[b][0])
                if lead_pos in best_by_bc and lead_neg in best_by_bc:
                    n_events_2trk += 1
                    qp = best_by_bc[lead_pos][1]
                    qn = best_by_bc[lead_neg][1]
                    if qp == 1 and qn == -1:
                        n_events_os += 1
                    elif qp == -1 and qn == 1:
                        n_events_swap += 1
                    elif qp == 1 and qn == 1:
                        n_events_ss_pp += 1
                    elif qp == -1 and qn == -1:
                        n_events_ss_mm += 1

        return {
            "mode": mode_name,
            "n_events": n_entries,
            "n_fid_total": n_fid_total,
            "n_primary": n_primary,
            "n_half_tail": n_half_tail,
            "charge_matrix": {
                "true_pos_total": n_true_pos,
                "true_pos_reco_pos": n_pos_reco_pos,
                "true_pos_reco_neg": n_pos_reco_neg,
                "true_neg_total": n_true_neg,
                "true_neg_reco_pos": n_neg_reco_pos,
                "true_neg_reco_neg": n_neg_reco_neg,
            },
            "dp_pair": {
                "n_events_os_fid": n_events_os_fid,
                "n_events_2trk": n_events_2trk,
                "n_events_os": n_events_os,
                "n_events_ss_pp": n_events_ss_pp,
                "n_events_ss_mm": n_events_ss_mm,
                "n_events_swap": n_events_swap,
            },
            "qop_res_stats": dist_stats(qop_res_all),
            "p_ratio_stats": dist_stats(p_ratio_all),
            "hist_qop_res": make_hist_dict(qop_res_all, -1.5, 1.5, 120),
            "hist_p_ratio": make_hist_dict(p_ratio_all, 0.0, 2.5, 100),
            "qop_res_by_p": {
                lbl: {
                    "stats": dist_stats(qop_res_by_p[idx]),
                    "hist": make_hist_dict(qop_res_by_p[idx], -1.5, 1.5, 120),
                }
                for idx, lbl in enumerate(P_BIN_LABELS)
            },
        }
    finally:
        f.Close()


def reduce_mc_phys(phys_root: Path, mode_name: str, is_dark_photon: bool) -> dict[str, Any]:
    """Extract compact track, charge, q/p resolution, and POCA vertexing metrics from MC PHYS nt."""
    import ROOT

    f = ROOT.TFile.Open(str(phys_root), "READ")
    if not f or f.IsZombie():
        raise RuntimeError(f"Cannot open PHYS ROOT: {phys_root}")
    try:
        t = f.Get("nt")
        if not t:
            raise RuntimeError(f"Missing TTree 'nt' in {phys_root}")
        branches = {b.GetName() for b in t.GetListOfBranches()}
        n_entries = int(t.GetEntries())

        t.SetBranchStatus("*", 0)
        want = [
            "longTracks",
            "Track_p0",
            "Track_charge",
            "Track_Chi2",
            "Track_nDoF",
            "Track_nMeasurements",
            "Track_r_atMaxRadius",
            "truth_P",
            "truth_pdg",
            "truth_isFiducial",
            "truth_dec_x",
            "truth_dec_y",
            "truth_dec_z",
            "truth_prod_x",
            "truth_prod_y",
            "truth_prod_z",
            "vertex_x",
            "vertex_y",
            "vertex_z",
            "vertex_chi2",
            "vertex_px0",
            "vertex_py0",
            "vertex_pz0",
            "vertex_p0",
            "vertex_px1",
            "vertex_py1",
            "vertex_pz1",
            "vertex_p1",
        ]
        for _, bx, by in EXTRAPOLATION_STATIONS:
            want.extend([bx, by])
        for bn in want:
            if bn in branches:
                t.SetBranchStatus(bn, 1)

        total_long_tracks = 0
        events_ge1 = 0
        events_ge2 = 0
        events_good95_ge1 = 0
        events_good95_ge2 = 0
        n_good95_tracks = 0
        n_pos_good = 0
        n_neg_good = 0
        n_fid_muon_events = 0
        n_fid_muon_reco = 0
        n_fid_muon_correct_q = 0
        n_fid_muon_wrong_q = 0
        n_fid_muon_half_tail = 0

        p_vals: list[float] = []
        chi2_vals: list[float] = []
        muon_qop_res: list[float] = []
        muon_qop_res_by_p: list[list[float]] = [[] for _ in P_BIN_LABELS]

        # POCA vertex arrays (for Dark Photon MC)
        n_vertices = 0
        vx_list: list[float] = []
        vy_list: list[float] = []
        vz_list: list[float] = []
        vr_list: list[float] = []
        vchi2_list: list[float] = []
        vp0_list: list[float] = []
        vp1_list: list[float] = []
        vpz0_list: list[float] = []
        vpz1_list: list[float] = []
        v_mee_list: list[float] = []
        v_dz_truth: list[float] = []
        v_dx_truth: list[float] = []
        v_dy_truth: list[float] = []

        has_vtx = "vertex_chi2" in branches
        has_rmax = "Track_r_atMaxRadius" in branches
        has_truth = "truth_P" in branches and "truth_pdg" in branches and "truth_isFiducial" in branches
        has_prod = "truth_prod_z" in branches

        # Compact scintillator extrapolation valid-fraction telemetry (VetoNu / VetoStation1 / VetoStation2 / Trig)
        extrap_present = {
            st_name: (bx in branches and by in branches)
            for st_name, bx, by in EXTRAPOLATION_STATIONS
        }
        extrap_n_tracks = {st_name: 0 for st_name, _, _ in EXTRAPOLATION_STATIONS}
        extrap_n_valid = {st_name: 0 for st_name, _, _ in EXTRAPOLATION_STATIONS}
        extrap_n_good95 = {st_name: 0 for st_name, _, _ in EXTRAPOLATION_STATIONS}
        extrap_n_good95_valid = {st_name: 0 for st_name, _, _ in EXTRAPOLATION_STATIONS}
        extrap_x_valid: dict[str, list[float]] = {st_name: [] for st_name, _, _ in EXTRAPOLATION_STATIONS}
        extrap_y_valid: dict[str, list[float]] = {st_name: [] for st_name, _, _ in EXTRAPOLATION_STATIONS}

        for i in range(n_entries):
            t.GetEntry(i)
            lt = int(t.longTracks) if "longTracks" in branches else len(t.Track_p0)
            total_long_tracks += lt
            if lt >= 1:
                events_ge1 += 1
            if lt >= 2:
                events_ge2 += 1

            ntr = len(t.Track_p0)
            good_idx: list[int] = []
            for j in range(ntr):
                p_gev = float(t.Track_p0[j]) * 1.0e-3
                nd = float(t.Track_nDoF[j])
                c2 = float(t.Track_Chi2[j])
                nm = int(t.Track_nMeasurements[j]) if "Track_nMeasurements" in branches else 12
                rmax = float(t.Track_r_atMaxRadius[j]) if has_rmax else 0.0
                is_good95 = False
                if nd > 0 and math.isfinite(c2):
                    c2n = c2 / nd
                    chi2_vals.append(c2n)
                    if nm >= 12 and c2n <= 25.0 and (not has_rmax or (math.isfinite(rmax) and rmax < 95.0)) and p_gev > 0 and math.isfinite(p_gev):
                        is_good95 = True
                        good_idx.append(j)
                        n_good95_tracks += 1
                        p_vals.append(p_gev)
                        q = int(t.Track_charge[j])
                        if q > 0:
                            n_pos_good += 1
                        elif q < 0:
                            n_neg_good += 1

                for st_name, bx, by in EXTRAPOLATION_STATIONS:
                    if not extrap_present[st_name]:
                        continue
                    extrap_n_tracks[st_name] += 1
                    if is_good95:
                        extrap_n_good95[st_name] += 1
                    vx_vec = getattr(t, bx)
                    vy_vec = getattr(t, by)
                    if j < len(vx_vec) and j < len(vy_vec):
                        ex = float(vx_vec[j])
                        ey = float(vy_vec[j])
                        if is_valid_extrapolation_xy(ex, ey):
                            extrap_n_valid[st_name] += 1
                            extrap_x_valid[st_name].append(ex)
                            extrap_y_valid[st_name].append(ey)
                            if is_good95:
                                extrap_n_good95_valid[st_name] += 1

            if len(good_idx) >= 1:
                events_good95_ge1 += 1
            if len(good_idx) >= 2:
                events_good95_ge2 += 1

            # Single-muon truth comparison for merge mode (leading fiducial muon vs best Good95 track)
            if (not is_dark_photon) and has_truth:
                fid_muons = []
                for k in range(len(t.truth_P)):
                    pdg = int(t.truth_pdg[k])
                    if abs(pdg) == 13 and bool(t.truth_isFiducial[k]):
                        tp_gev = float(t.truth_P[k]) * 1.0e-3
                        if tp_gev > 0 and math.isfinite(tp_gev):
                            tq = -1 if pdg == 13 else 1
                            fid_muons.append((tp_gev, tq))
                if fid_muons:
                    n_fid_muon_events += 1
                    tp_gev, tq = max(fid_muons, key=lambda x: x[0])
                    if good_idx:
                        # Best Good95 track by lowest chi2/ndf
                        best_j = min(good_idx, key=lambda j: float(t.Track_Chi2[j]) / max(float(t.Track_nDoF[j]), 1.0))
                        p_rec = float(t.Track_p0[best_j]) * 1.0e-3
                        q_rec = 1 if int(t.Track_charge[best_j]) > 0 else -1
                        n_fid_muon_reco += 1
                        if q_rec == tq:
                            n_fid_muon_correct_q += 1
                        else:
                            n_fid_muon_wrong_q += 1
                        if (p_rec / tp_gev) < 0.5:
                            n_fid_muon_half_tail += 1
                        qop_rec = q_rec / p_rec
                        qop_tru = tq / tp_gev
                        qop_res = (qop_rec - qop_tru) / abs(qop_tru)
                        muon_qop_res.append(qop_res)
                        for b_idx in range(len(P_BIN_LABELS)):
                            if P_BIN_EDGES[b_idx] <= tp_gev < P_BIN_EDGES[b_idx + 1]:
                                muon_qop_res_by_p[b_idx].append(qop_res)
                                break

            # POCA vertexing metrics (physical FASER frame; valid when vertex_chi2 >= 0)
            if has_vtx:
                vc2 = float(t.vertex_chi2)
                vx = float(t.vertex_x)
                vy = float(t.vertex_y)
                vz = float(t.vertex_z)
                if math.isfinite(vc2) and vc2 >= 0.0 and math.isfinite(vx) and math.isfinite(vy) and math.isfinite(vz):
                    n_vertices += 1
                    vx_list.append(vx)
                    vy_list.append(vy)
                    vz_list.append(vz)
                    vr_list.append(math.hypot(vx, vy))
                    vchi2_list.append(vc2)
                    px0, py0, pz0 = float(t.vertex_px0) * 1e-3, float(t.vertex_py0) * 1e-3, float(t.vertex_pz0) * 1e-3
                    px1, py1, pz1 = float(t.vertex_px1) * 1e-3, float(t.vertex_py1) * 1e-3, float(t.vertex_pz1) * 1e-3
                    p0 = float(t.vertex_p0) * 1e-3
                    p1 = float(t.vertex_p1) * 1e-3
                    vp0_list.append(p0)
                    vp1_list.append(p1)
                    vpz0_list.append(pz0)
                    vpz1_list.append(pz1)
                    if all(math.isfinite(x) for x in (px0, py0, pz0, px1, py1, pz1, p0, p1)) and p0 > 0 and p1 > 0:
                        me = 0.00051099895  # GeV
                        e0 = math.hypot(p0, me)
                        e1 = math.hypot(p1, me)
                        m2 = (e0 + e1) ** 2 - ((px0 + px1) ** 2 + (py0 + py1) ** 2 + (pz0 + pz1) ** 2)
                        v_mee_list.append(math.sqrt(max(m2, 0.0)))
                    if is_dark_photon and has_truth and has_prod:
                        # Find primary e+/e- production vertex (decay vertex of A')
                        for k in range(len(t.truth_pdg)):
                            if abs(int(t.truth_pdg[k])) == 11 and bool(t.truth_isFiducial[k]):
                                tx = float(t.truth_prod_x[k])
                                ty = float(t.truth_prod_y[k])
                                tz = float(t.truth_prod_z[k])
                                if all(math.isfinite(x) for x in (tx, ty, tz)):
                                    v_dx_truth.append(vx - tx)
                                    v_dy_truth.append(vy - ty)
                                    v_dz_truth.append(vz - tz)
                                    break

        out: dict[str, Any] = {
            "mode": mode_name,
            "n_events": n_entries,
            "total_long_tracks": total_long_tracks,
            "events_ge1_track": events_ge1,
            "events_ge2_tracks": events_ge2,
            "n_good95_tracks": n_good95_tracks,
            "events_good95_ge1": events_good95_ge1,
            "events_good95_ge2": events_good95_ge2,
            "n_pos_good": n_pos_good,
            "n_neg_good": n_neg_good,
            "track_p_GeV_stats": dist_stats(p_vals),
            "track_chi2_ndof_stats": dist_stats(chi2_vals),
            "muon_merge_truth": {
                "n_fid_events": n_fid_muon_events,
                "n_reco": n_fid_muon_reco,
                "n_correct_q": n_fid_muon_correct_q,
                "n_wrong_q": n_fid_muon_wrong_q,
                "n_half_tail": n_fid_muon_half_tail,
                "qop_res_stats": dist_stats(muon_qop_res),
                "hist_qop_res": make_hist_dict(muon_qop_res, -1.5, 1.5, 120),
                "qop_res_by_p": {
                    lbl: {
                        "stats": dist_stats(muon_qop_res_by_p[idx]),
                        "hist": make_hist_dict(muon_qop_res_by_p[idx], -1.5, 1.5, 120),
                    }
                    for idx, lbl in enumerate(P_BIN_LABELS)
                },
            },
            "poca_vertex": {
                "n_vertices": n_vertices,
                "vertex_x_mm": dist_stats(vx_list),
                "vertex_y_mm": dist_stats(vy_list),
                "vertex_z_mm": dist_stats(vz_list),
                "vertex_r_mm": dist_stats(vr_list),
                "vertex_chi2": dist_stats(vchi2_list),
                "vertex_p0_GeV": dist_stats(vp0_list),
                "vertex_p1_GeV": dist_stats(vp1_list),
                "vertex_pz0_GeV": dist_stats(vpz0_list),
                "vertex_pz1_GeV": dist_stats(vpz1_list),
                "vertex_m_ee_GeV": dist_stats(v_mee_list),
                "vertex_dx_truth_mm": dist_stats(v_dx_truth),
                "vertex_dy_truth_mm": dist_stats(v_dy_truth),
                "vertex_dz_truth_mm": dist_stats(v_dz_truth),
                "hist_vertex_x": make_hist_dict(vx_list, -120.0, 120.0, 60),
                "hist_vertex_y": make_hist_dict(vy_list, -120.0, 120.0, 60),
                "hist_vertex_z": make_hist_dict(vz_list, -2000.0, 500.0, 100),
                "hist_vertex_dz_truth": make_hist_dict(v_dz_truth, -500.0, 500.0, 100),
                "hist_vertex_chi2": make_hist_dict(vchi2_list, 0.0, 50.0, 100),
                "hist_vertex_pz0": make_hist_dict(vpz0_list, 0.0, 1500.0, 75),
            },
            "extrapolation_telemetry": {
                st_name: {
                    "branches_present": bool(extrap_present[st_name]),
                    "n_tracks": int(extrap_n_tracks[st_name]),
                    "n_valid": int(extrap_n_valid[st_name]),
                    "valid_fraction": (
                        float(extrap_n_valid[st_name]) / float(extrap_n_tracks[st_name])
                        if extrap_n_tracks[st_name] > 0
                        else None
                    ),
                    "n_good95": int(extrap_n_good95[st_name]),
                    "n_good95_valid": int(extrap_n_good95_valid[st_name]),
                    "good95_valid_fraction": (
                        float(extrap_n_good95_valid[st_name]) / float(extrap_n_good95[st_name])
                        if extrap_n_good95[st_name] > 0
                        else None
                    ),
                    "x_mm_stats": dist_stats(extrap_x_valid[st_name]),
                    "y_mm_stats": dist_stats(extrap_y_valid[st_name]),
                }
                for st_name, _, _ in EXTRAPOLATION_STATIONS
            },
        }
        return out
    finally:
        f.Close()


def cmd_mc(args: argparse.Namespace) -> int:
    t0 = time.monotonic()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=f"sazhang_mc_{args.dataset_id}_", dir=os.environ.get("_CONDOR_SCRATCH_DIR")))

    try:
        from AthenaCommon.Configurable import Configurable
        from AthenaCommon.Constants import INFO
        from AthenaConfiguration.ComponentFactory import CompFactory
        from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
        from AthenaPoolCnvSvc.PoolWriteConfig import PoolWriteCfg
        from CaloRecAlgs.CaloRecAlgsConfig import CalorimeterReconstructionCfg, CalorimeterReconstructionOutputCfg
        from CalypsoConfiguration.AllConfigFlags import initConfigFlags
        from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
        from FaserActsKalmanFilter.CKF2Config import CKF2Cfg
        from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
        from OutputStreamAthenaPool.OutputStreamConfig import OutputStreamCfg
        from Reconstruction.xAODTruthCnvAlgConfig import xAODTruthCnvAlgCfg
        from TrackerPrepRawDataFormation.TrackerPrepRawDataFormationConfig import FaserSCT_ClusterizationCfg
        from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg
        from TrackerSegmentFit.TrackerSegmentFitConfig import SegmentFitAlgCfg
        from TrackerSpacePointFormation.TrackerSpacePointFormationConfig import TrackerSpacePointFinderCfg
        from WaveRecAlgs.WaveRecAlgsConfig import WaveformReconstructionCfg, WaveformReconstructionOutputCfg
        from xAODMetaDataCnv.InfileMetaDataConfig import SetupMetaDataForStreamCfg

        Configurable.configurableRun3Behavior = True

        # STRICT DEFAULT CLI ON: zero overrides to TrackingGeometry.GeometryRotation or FaserActs.*!
        configFlags = initConfigFlags()
        configFlags.Input.isMC = True
        configFlags.IOVDb.DatabaseInstance = "OFLP200"
        configFlags.Input.ProjectName = "data20"
        configFlags.Exec.SkipEvents = int(args.skip)
        configFlags.GeoModel.FaserVersion = GEOMETRY_PRESET_MAP[args.geom]
        configFlags.IOVDb.GlobalTag = args.cond
        configFlags.TrackingGeometry.MaterialSource = "RotatedInput"
        configFlags.Input.Files = [args.input_file]

        # Assert pure defaults are indeed active!
        if not bool(configFlags.TrackingGeometry.GeometryRotation):
            raise RuntimeError("Expected default TrackingGeometry.GeometryRotation=True!")
        default_flags_snapshot = {
            "TrackingGeometry.GeometryRotation": bool(configFlags.TrackingGeometry.GeometryRotation),
            "TrackingGeometry.MaterialSource": str(configFlags.TrackingGeometry.MaterialSource),
            "FaserActs.SeedBFieldTesla": float(configFlags.FaserActs.SeedBFieldTesla),
            "FaserActs.UseLocalTangent": bool(configFlags.FaserActs.UseLocalTangent),
            "FaserActs.FixGetYNaN": bool(configFlags.FaserActs.FixGetYNaN),
            "FaserActs.FixSeedLocCovariance": bool(configFlags.FaserActs.FixSeedLocCovariance),
            "FaserActs.IsolateCandidateSmoothing": bool(configFlags.FaserActs.IsolateCandidateSmoothing),
        }
        if configFlags.hasFlag("TrackingGeometry.UseFixed4StMaterialMap"):
            default_flags_snapshot["TrackingGeometry.UseFixed4StMaterialMap"] = bool(
                configFlags.TrackingGeometry.UseFixed4StMaterialMap
            )
        if configFlags.hasFlag("FaserActs.StripIFTInRefit"):
            default_flags_snapshot["FaserActs.StripIFTInRefit"] = bool(
                configFlags.FaserActs.StripIFTInRefit
            )
        if configFlags.hasFlag("FaserActs.SeedBField4StTesla"):
            default_flags_snapshot["FaserActs.SeedBField4StTesla"] = float(
                configFlags.FaserActs.SeedBField4StTesla
            )

        xaod_path = scratch / f"{args.task_id}-xAOD.root"
        configFlags.addFlag("Output.xAODFileName", str(xaod_path))
        configFlags.Output.ESDFileName = str(scratch / f"{args.task_id}-ESD.root")
        configFlags.Output.doWriteESD = False
        configFlags.addFlag("Output.doWritexAOD", True)
        configFlags.lock()

        acc = MainServicesCfg(configFlags)
        acc.merge(PoolWriteCfg(configFlags))
        acc.merge(PoolReadCfg(configFlags))
        acc.merge(FaserGeometryCfg(configFlags))
        acc.merge(WaveformReconstructionCfg(configFlags, KeepAll=False, Prescale=23, KeepOverflow=False))
        acc.merge(CalorimeterReconstructionCfg(configFlags, MC_calibTag=""))
        acc.merge(FaserSCT_ClusterizationCfg(configFlags, DataObjectName="SCT_RDOs", checkBadChannels=True))
        acc.merge(TrackerSpacePointFinderCfg(configFlags))
        acc.merge(
            SegmentFitAlgCfg(
                configFlags,
                ReducedChi2Cut=25.0,
                SharedHitFraction=0.61,
                MinClustersPerFit=5,
                TanThetaXZCut=0.083,
            )
        )
        acc.merge(GhostBustersCfg(configFlags))

        # Mount ALL 4 default CKF2Cfg instances identically to faser_reco.py (zero tracking overrides!)
        ckf_specs = [
            ("3station_forward", "CKF_woIFT", "CKFTrackCollectionWithoutIFT", [0, 1, 2, 3, 4, 5], False, bool(args.write_states)),
            ("3station_backward", "CKF_Back_woIFT", "CKFTrackCollectionBackwardWithoutIFT", [0, 1, 2, 3, 4, 5], True, False),
            ("4station_ift_forward", "CKF2", "CKFTrackCollection", [], False, False),
            ("4station_ift_backward", "CKF_Back", "CKFTrackCollectionBackward", [], True, False),
        ]
        summary_paths: dict[str, Path] = {}
        states_paths: dict[str, Path] = {}
        for mode_key, alg_name, out_coll, masked, bwd, w_states in ckf_specs:
            sum_p = scratch / f"{mode_key}_summary.root"
            st_p = scratch / f"{mode_key}_states.root"
            summary_paths[mode_key] = sum_p
            if w_states:
                states_paths[mode_key] = st_p
            ckf_acc = CKF2Cfg(
                configFlags,
                maskedLayers=masked,
                name=alg_name,
                actsOutputTag=f"{args.task_id}_{mode_key}",
                OutputCollection=out_coll,
                BackwardPropagation=bwd,
                noDiagnostics=False,
                SummaryWriter=True,
                StatesWriter=w_states,
                seedWriter=False,
            )
            ckf_alg = ckf_acc.getEventAlgo(alg_name)
            ckf_alg.RootSeedWriterTool.noDiagnostics = True
            ckf_alg.RootTrajectorySummaryWriterTool.noDiagnostics = False
            ckf_alg.RootTrajectorySummaryWriterTool.FilePath = str(sum_p)
            ckf_alg.RootTrajectoryStatesWriterTool.noDiagnostics = not w_states
            if w_states:
                ckf_alg.RootTrajectoryStatesWriterTool.FilePath = str(st_p)
            acc.merge(ckf_acc)

        acc.merge(xAODTruthCnvAlgCfg(configFlags))
        itemList = [
            "xAOD::EventInfo#*",
            "xAOD::EventAuxInfo#*",
            "xAOD::FaserTriggerData#*",
            "xAOD::FaserTriggerDataAux#*",
            "FaserSiHitCollection#*",
            "FaserSCT_RDO_Container#SCT_RDOs*",
            "FaserSCT_SpacePointContainer#*",
            "Tracker::FaserSCT_ClusterContainer#*",
            "TrackCollection#CKFTrackCollection*",
            "TrackCollection#SegmentFit*",
            "xAOD::FaserEventInfo#*",
            "xAOD::FaserEventInfoAux#*",
            "McEventCollection#*",
            "TrackerSimDataCollection#*",
        ]
        acc.merge(OutputStreamCfg(configFlags, "xAOD", itemList))
        acc.merge(SetupMetaDataForStreamCfg(configFlags, "xAOD"))
        acc.merge(WaveformReconstructionOutputCfg(configFlags))
        acc.merge(CalorimeterReconstructionOutputCfg(configFlags))

        acc.foreach_component("*").OutputLevel = INFO
        event_loop = CompFactory.AthenaEventLoopMgr()
        event_loop.EventPrintoutInterval = 1 if int(args.nevents) <= 10 else 500
        acc.addService(event_loop)
        acc.foreach_component("*ClassID*").OutputLevel = INFO
        acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"
        acc.getService("MessageSvc").defaultLimit = 20

        sc = acc.run(maxEvents=int(args.nevents))
        reco_wall = time.monotonic() - t0
        loaded_libs = collect_loaded_libs()
        if not sc.isSuccess():
            raise RuntimeError(f"Athena MC reco failed for {args.task_id}")
        overlay_lib_check = assert_overlay_libs_loaded(loaded_libs)

        # 1. Run mr_matrix_reduce on all 4 CKF modes
        reduce_bin = str(args.reduce_bin)
        for mode_key, sum_p in summary_paths.items():
            out_json = out_dir / f"{mode_key}_metrics.json"
            local_json = scratch / f"{mode_key}_metrics.json"
            rcmd = [
                reduce_bin,
                "--mode",
                "single",
                "--summary-root",
                str(sum_p),
                "--output-json",
                str(local_json),
                "--dataset-id",
                str(args.dataset_id),
                "--file-id",
                str(args.file_id),
                "--arm-id",
                "feat_georotation_default",
                "--skip-events",
                str(args.skip),
                "--expected-events",
                str(args.nevents),
                "--is-data",
                "0",
                "--geometry-rotation",
                "1",
                "--threads",
                "1",
            ]
            if mode_key in states_paths and states_paths[mode_key].is_file():
                rcmd.extend(["--states-root", str(states_paths[mode_key])])
            subprocess.run(rcmd, check=True)
            shutil.copy2(local_json, out_json.with_name(out_json.name + ".tmp"))
            out_json.with_name(out_json.name + ".tmp").replace(out_json)

        # 2. Run literal Tier-3 faser_ntuple_maker.py on scratch xAOD for merge (+ 3st fwd POCA on DP)
        ntp_bin = shutil.which("faser_ntuple_maker.py")
        if not ntp_bin:
            raise FileNotFoundError("faser_ntuple_maker.py not found in PATH")
        is_dp = str(args.dataset_id) in ("110051", "110033")
        phys_modes = [
            ("3station_merge", ["--CKFTrackType", "merge"]),
            ("4station_ift_merge", ["--useIFT", "--CKFTrackType", "merge"]),
        ]
        if is_dp:
            phys_modes.append(("3station_forward_phys", ["--CKFTrackType", "forward"]))

        phys_results: dict[str, Any] = {}
        truth_charges_by_event: list[dict[int, int]] | None = None
        for pmode, extra_cli in phys_modes:
            phys_out = scratch / f"{pmode}_phys.root"
            ncmd = [
                sys.executable,
                ntp_bin,
                str(xaod_path),
                "--outfile",
                str(phys_out),
                "--geom",
                args.geom,
                "--cond",
                args.cond,
                "--isMC",
            ] + extra_cli
            subprocess.run(ncmd, cwd=str(scratch), check=True)
            if truth_charges_by_event is None:
                truth_charges_by_event = load_truth_charges_from_phys(phys_out)
            phys_results[pmode] = reduce_mc_phys(phys_out, pmode, is_dark_photon=is_dp)
            phys_out.unlink(missing_ok=True)

        # 3. Extract extra q/p residual + Dark Photon OS/SS/swap stats from all 4 summary ROOTs
        extra_by_mode: dict[str, Any] = {}
        for mode_key, sum_p in summary_paths.items():
            extra_by_mode[mode_key] = reduce_summary_extra(
                sum_p,
                mode_key,
                truth_charges_by_event=truth_charges_by_event,
            )

        atomic_write_json(
            out_dir / "mc_extra_and_phys.json",
            {
                "schema_version": 1,
                "task_id": args.task_id,
                "dataset_id": args.dataset_id,
                "file_id": args.file_id,
                "skip_events": int(args.skip),
                "nevents": int(args.nevents),
                "default_flags": default_flags_snapshot,
                "summary_extra": extra_by_mode,
                "phys_modes": phys_results,
            },
        )
        summary_payload: dict[str, Any] = {
            "status": "ok",
            "task_id": args.task_id,
            "task_kind": "mc",
            "dataset_id": args.dataset_id,
            "file_id": args.file_id,
            "skip_events": int(args.skip),
            "nevents": int(args.nevents),
            "default_flags": default_flags_snapshot,
            "calypso_git_sha": args.calypso_git_sha,
            "loaded_libs": loaded_libs,
            "reco_wall_s": round(reco_wall, 2),
            "total_wall_s": round(time.monotonic() - t0, 2),
            "hostname": socket.getfqdn(),
            "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        calypso_overlay_run = os.environ.get("CALYPSO_OVERLAY_RUN", "").strip()
        if calypso_overlay_run:
            summary_payload["calypso_overlay_run"] = calypso_overlay_run
        if overlay_lib_check.get("required"):
            summary_payload["overlay_lib_check"] = overlay_lib_check
        atomic_write_json(out_dir / "summary.json", summary_payload)
        return 0
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


OVERLAY_CPP_REDUCER = r"""
#include <TFile.h>
#include <TTree.h>
#include <TTreeReader.h>
#include <TTreeReaderValue.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <string>
#include <vector>

int sazhang_reduce_overlay_shard(const char* root_path, const char* out_json_path) {
    TFile* f = TFile::Open(root_path, "READ");
    if (!f || f->IsZombie()) return 2;
    TTree* t = dynamic_cast<TTree*>(f->Get("nt"));
    if (!t) { f->Close(); delete f; return 3; }

    TTreeReader reader(t);
    TTreeReaderValue<Int_t> lt(reader, "longTracks");
    TTreeReaderValue<Int_t> og_lt(reader, "og_longTracks");
    TTreeReaderValue<std::vector<double>> c2(reader, "Track_Chi2");
    TTreeReaderValue<std::vector<double>> nd(reader, "Track_nDoF");
    TTreeReaderValue<std::vector<double>> x0(reader, "Track_x0");
    TTreeReaderValue<std::vector<double>> y0(reader, "Track_y0");
    TTreeReaderValue<std::vector<double>> x1(reader, "Track_x1");
    TTreeReaderValue<std::vector<double>> y1(reader, "Track_y1");
    TTreeReaderValue<std::vector<double>> ox0(reader, "og_Track_x0");
    TTreeReaderValue<std::vector<double>> oy0(reader, "og_Track_y0");
    TTreeReaderValue<std::vector<double>> ox1(reader, "og_Track_x1");
    TTreeReaderValue<std::vector<double>> oy1(reader, "og_Track_y1");

    constexpr int N_REG = 7;
    constexpr int N_BINS = 25;
    const char* REG_NAMES[N_REG] = {
        "global",
        "crater_dY0_13_21mm",
        "small_dY0_lt8mm",
        "large_dY0_ge25mm",
        "close_dR1_lt5mm",
        "mid_dR1_5_20mm",
        "wide_dR1_ge20mm"
    };

    struct RC {
        long long den=0, c2r=0, lt2=0, ge2=0, matched=0, lt0=0, lt1=0, ltge3=0, lt2_fail=0;
    };
    std::array<RC, N_REG> reg{};
    std::array<long long, N_BINS> dy_den{}, dy_c2r{}, dy_ge2{}, dy_mat{};
    std::array<long long, N_BINS> dr_den{}, dr_c2r{}, dr_ge2{}, dr_mat{};
    long long raw_events = 0;
    long long den_events = 0;

    while (reader.Next()) {
        raw_events++;
        if (*og_lt != 2 || ox0->size() < 2 || oy0->size() < 2 || ox1->size() < 2 || oy1->size() < 2) continue;
        if (!std::isfinite((*ox0)[0]) || !std::isfinite((*ox0)[1]) ||
            !std::isfinite((*oy0)[0]) || !std::isfinite((*oy0)[1])) continue;
        den_events++;

        const double dy0 = std::abs((*oy0)[0] - (*oy0)[1]);
        const double dr1 = std::hypot((*ox1)[0] - (*ox1)[1], (*oy1)[0] - (*oy1)[1]);

        int ltv = *lt;
        int ntr = static_cast<int>(std::min({c2->size(), nd->size(), x0->size(), y0->size(), x1->size(), y1->size()}));
        auto okC2R = [&](int j) {
            return (j >= 0 && j < ntr && (*nd)[j] > 0.0 && ((*c2)[j] / (*nd)[j]) <= 25.0 &&
                    std::hypot((*x0)[j], (*y0)[j]) < 95.0 && std::hypot((*x1)[j], (*y1)[j]) < 95.0);
        };
        bool pass_lt2 = (ltv == 2);
        bool pass_ge2 = (ltv >= 2);
        bool pass_c2r = (ltv == 2 && ntr == 2 && okC2R(0) && okC2R(1));
        bool lt2_fail = (ltv == 2 && !pass_c2r);
        bool pass_mat = false;
        if (ltv >= 2 && ntr >= 2) {
            double best = 1e30;
            int ba = -1, bb = -1;
            for (int a = 0; a < ntr; ++a) {
                if (!okC2R(a)) continue;
                double da0 = std::hypot((*x0)[a] - (*ox0)[0], (*y0)[a] - (*oy0)[0]);
                double da1 = std::hypot((*x1)[a] - (*ox1)[0], (*y1)[a] - (*oy1)[0]);
                if (da0 >= 5.0 || da1 >= 5.0) continue;
                for (int b = 0; b < ntr; ++b) {
                    if (b == a || !okC2R(b)) continue;
                    double db0 = std::hypot((*x0)[b] - (*ox0)[1], (*y0)[b] - (*oy0)[1]);
                    double db1 = std::hypot((*x1)[b] - (*ox1)[1], (*y1)[b] - (*oy1)[1]);
                    if (db0 >= 5.0 || db1 >= 5.0) continue;
                    double s = da0 + da1 + db0 + db1;
                    if (s < best) { best = s; ba = a; bb = b; }
                }
            }
            pass_mat = (ba >= 0 && bb >= 0);
        }

        bool in_reg[N_REG] = {
            true,
            (dy0 >= 13.0 && dy0 <= 21.0),
            (dy0 < 8.0),
            (dy0 >= 25.0),
            (dr1 < 5.0),
            (dr1 >= 5.0 && dr1 < 20.0),
            (dr1 >= 20.0)
        };
        for (int r = 0; r < N_REG; ++r) {
            if (!in_reg[r]) continue;
            reg[r].den++;
            if (pass_c2r) reg[r].c2r++;
            if (pass_lt2) reg[r].lt2++;
            if (pass_ge2) reg[r].ge2++;
            if (pass_mat) reg[r].matched++;
            if (ltv == 0) reg[r].lt0++;
            else if (ltv == 1) reg[r].lt1++;
            else if (ltv >= 3) reg[r].ltge3++;
            if (lt2_fail) reg[r].lt2_fail++;
        }
        if (dy0 >= 0.0 && dy0 < 50.0) {
            int bi = static_cast<int>(dy0 / 2.0);
            if (bi >= 0 && bi < N_BINS) {
                dy_den[bi]++;
                if (pass_c2r) dy_c2r[bi]++;
                if (pass_ge2) dy_ge2[bi]++;
                if (pass_mat) dy_mat[bi]++;
            }
        }
        if (dr1 >= 0.0 && dr1 < 50.0) {
            int bi = static_cast<int>(dr1 / 2.0);
            if (bi >= 0 && bi < N_BINS) {
                dr_den[bi]++;
                if (pass_c2r) dr_c2r[bi]++;
                if (pass_ge2) dr_ge2[bi]++;
                if (pass_mat) dr_mat[bi]++;
            }
        }
    }
    f->Close();
    delete f;

    std::ofstream os(out_json_path);
    os << "{\n"
       << "  \"raw_events\": " << raw_events << ",\n"
       << "  \"den_events\": " << den_events << ",\n"
       << "  \"regions\": {\n";
    for (int r = 0; r < N_REG; ++r) {
        os << "    \"" << REG_NAMES[r] << "\": {"
           << "\"den\":" << reg[r].den
           << ",\"pass_c2r\":" << reg[r].c2r
           << ",\"pass_lt2\":" << reg[r].lt2
           << ",\"pass_ge2\":" << reg[r].ge2
           << ",\"pass_matched\":" << reg[r].matched
           << ",\"lt0\":" << reg[r].lt0
           << ",\"lt1\":" << reg[r].lt1
           << ",\"lt_ge3\":" << reg[r].ltge3
           << ",\"lt2_fail_c2r\":" << reg[r].lt2_fail
           << "}" << (r + 1 < N_REG ? "," : "") << "\n";
    }
    auto writeArr = [&](const char* name, const std::array<long long, N_BINS>& a, bool comma) {
        os << "    \"" << name << "\": [";
        for (int i = 0; i < N_BINS; ++i) { if (i) os << ","; os << a[i]; }
        os << "]" << (comma ? "," : "") << "\n";
    };
    os << "  },\n  \"profile_dy0\": {\n";
    writeArr("den", dy_den, true);
    writeArr("pass_c2r", dy_c2r, true);
    writeArr("pass_ge2", dy_ge2, true);
    writeArr("pass_matched", dy_mat, false);
    os << "  },\n  \"profile_dr1\": {\n";
    writeArr("den", dr_den, true);
    writeArr("pass_c2r", dr_c2r, true);
    writeArr("pass_ge2", dr_ge2, true);
    writeArr("pass_matched", dr_mat, false);
    os << "  }\n}\n";
    os.close();
    return 0;
}
"""


def cmd_overlay(args: argparse.Namespace) -> int:
    t0 = time.monotonic()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=f"sazhang_ov_{args.dataset_id}_", dir=os.environ.get("_CONDOR_SCRATCH_DIR")))

    try:
        from AthenaCommon.Configurable import Configurable
        from AthenaCommon.Constants import INFO
        from AthenaConfiguration.ComponentFactory import CompFactory
        from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
        from CalypsoConfiguration.AllConfigFlags import initConfigFlags
        from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
        from FaserActsKalmanFilter.CKF2Config import CKF2Cfg
        from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
        from TrackerPrepRawDataFormation.TrackerPrepRawDataFormationConfig import FaserSCT_ClusterizationCfg
        from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg
        from TrackerSegmentFit.TrackerSegmentFitConfig import SegmentFitAlgCfg
        from TrackerSpacePointFormation.TrackerSpacePointFormationConfig import TrackerSpacePointFinderCfg

        raw_nt = scratch / "nt_raw.root"
        faser_nt = scratch / "nt_faser.root"
        norm_stats_p = scratch / "norm_stats.json"

        Configurable.configurableRun3Behavior = True
        configFlags = initConfigFlags()
        configFlags.Input.isMC = bool(args.isMC)
        configFlags.IOVDb.DatabaseInstance = "OFLP200" if args.isMC else "CONDBR3"
        configFlags.Input.ProjectName = "data20"
        configFlags.GeoModel.FaserVersion = GEOMETRY_PRESET_MAP[args.geom]
        configFlags.IOVDb.GlobalTag = args.cond
        configFlags.TrackingGeometry.MaterialSource = "RotatedInput"
        configFlags.Input.Files = [args.input_file]
        if not args.isMC:
            configFlags.Input.TypedCollections = []
            configFlags.Input.MetadataItems = []

        if not bool(configFlags.TrackingGeometry.GeometryRotation):
            raise RuntimeError("Expected default TrackingGeometry.GeometryRotation=True!")
        default_flags_snapshot = {
            "TrackingGeometry.GeometryRotation": bool(configFlags.TrackingGeometry.GeometryRotation),
            "TrackingGeometry.MaterialSource": str(configFlags.TrackingGeometry.MaterialSource),
            "FaserActs.SeedBFieldTesla": float(configFlags.FaserActs.SeedBFieldTesla),
            "FaserActs.UseLocalTangent": bool(configFlags.FaserActs.UseLocalTangent),
            "FaserActs.FixGetYNaN": bool(configFlags.FaserActs.FixGetYNaN),
            "FaserActs.FixSeedLocCovariance": bool(configFlags.FaserActs.FixSeedLocCovariance),
            "FaserActs.IsolateCandidateSmoothing": bool(configFlags.FaserActs.IsolateCandidateSmoothing),
        }
        if configFlags.hasFlag("TrackingGeometry.UseFixed4StMaterialMap"):
            default_flags_snapshot["TrackingGeometry.UseFixed4StMaterialMap"] = bool(
                configFlags.TrackingGeometry.UseFixed4StMaterialMap
            )
        if configFlags.hasFlag("FaserActs.StripIFTInRefit"):
            default_flags_snapshot["FaserActs.StripIFTInRefit"] = bool(
                configFlags.FaserActs.StripIFTInRefit
            )
        if configFlags.hasFlag("FaserActs.SeedBField4StTesla"):
            default_flags_snapshot["FaserActs.SeedBField4StTesla"] = float(
                configFlags.FaserActs.SeedBField4StTesla
            )
        configFlags.lock()

        acc = MainServicesCfg(configFlags)
        acc.merge(PoolReadCfg(configFlags))
        acc.merge(FaserGeometryCfg(configFlags))
        acc.merge(FaserSCT_ClusterizationCfg(configFlags, DataObjectName="SCT_RDOs", checkBadChannels=True))
        acc.merge(TrackerSpacePointFinderCfg(configFlags))
        acc.merge(
            SegmentFitAlgCfg(
                configFlags,
                ReducedChi2Cut=25.0,
                SharedHitFraction=0.61,
                MinClustersPerFit=5,
                TanThetaXZCut=0.083,
            )
        )
        acc.merge(GhostBustersCfg(configFlags))
        acc.merge(
            CKF2Cfg(
                configFlags,
                maskedLayers=[0, 1, 2, 3, 4, 5],
                name="CKF_woIFT",
                actsOutputTag=f"{args.task_id}_3st_fwd",
                OutputCollection="CKFTrackCollectionWithoutIFT",
                BackwardPropagation=False,
                noDiagnostics=True,
            )
        )
        acc.addEventAlgo(CompFactory.TwoTrackOverlayNTuplerAlg("TwoTrackOverlayNTuplerAlg"))
        thist_svc = CompFactory.THistSvc()
        thist_svc.Output += [f"HIST DATAFILE='{raw_nt}' OPT='RECREATE'"]
        acc.addService(thist_svc)

        if not args.isMC:
            replica_svc = acc.getService("DBReplicaSvc")
            replica_svc.COOLSQLiteVetoPattern = ""
            replica_svc.UseCOOLSQLite = True
            replica_svc.UseCOOLFrontier = False
            replica_svc.UseGeomSQLite = True

        acc.foreach_component("*").OutputLevel = INFO
        event_loop = CompFactory.AthenaEventLoopMgr()
        event_loop.EventPrintoutInterval = 2000
        acc.addService(event_loop)
        acc.foreach_component("*ClassID*").OutputLevel = INFO
        acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"

        sc = acc.run(maxEvents=int(args.nevents))
        reco_wall = time.monotonic() - t0
        loaded_libs = collect_loaded_libs()
        if not sc.isSuccess() or not raw_nt.is_file():
            raise RuntimeError(f"Overlay reco failed for {args.task_id}")

        # Normalize ACTS rotated coordinates to FASER frame using prebuilt overlay_acts_to_faser
        conv_cmd = [
            str(args.acts_to_faser_bin),
            "--input",
            str(raw_nt),
            "--output",
            str(faser_nt),
            "--rdo",
            str(args.input_file),
            "--rotate",
            "1",
            "--stats-json",
            str(norm_stats_p),
            "--meta-frame",
            "FASER",
            "--meta-calypso-commit",
            str(args.calypso_git_sha),
            "--meta-cond-tag",
            str(args.cond),
            "--meta-source-rdo",
            str(args.input_file),
            "--meta-dataset",
            str(args.dataset_id),
            "--meta-pos-bin",
            str(args.pos_bin),
            "--meta-neg-bin",
            str(args.neg_bin),
        ]
        if int(args.nevents) > 0:
            conv_cmd.extend(["--expected-entries", str(int(args.nevents))])
        subprocess.run(conv_cmd, check=True)
        norm_stats = json.loads(norm_stats_p.read_text()) if norm_stats_p.is_file() else {}

        # Fast C++ JIT reduction in worker scratch (exact wave4_overlay_analyze.cpp definitions)
        import ROOT

        ROOT.gInterpreter.Declare(OVERLAY_CPP_REDUCER)
        local_metrics = scratch / "overlay_metrics.json"
        rc_red = int(ROOT.sazhang_reduce_overlay_shard(str(faser_nt), str(local_metrics)))
        if rc_red != 0 or not local_metrics.is_file():
            raise RuntimeError(f"Overlay C++ JIT reducer failed rc={rc_red}")
        metrics = json.loads(local_metrics.read_text())
        metrics.update(
            {
                "schema_version": 1,
                "task_id": args.task_id,
                "dataset_id": args.dataset_id,
                "pos_bin": int(args.pos_bin),
                "neg_bin": int(args.neg_bin),
                "is_mc": bool(args.isMC),
                "normalizer_stats": norm_stats,
                "default_flags": default_flags_snapshot,
            }
        )
        atomic_write_json(out_dir / "overlay_metrics.json", metrics)
        atomic_write_json(
            out_dir / "summary.json",
            {
                "status": "ok",
                "task_id": args.task_id,
                "task_kind": "overlay",
                "dataset_id": args.dataset_id,
                "pos_bin": int(args.pos_bin),
                "neg_bin": int(args.neg_bin),
                "raw_events": metrics["raw_events"],
                "den_events": metrics["den_events"],
                "default_flags": default_flags_snapshot,
                "calypso_git_sha": args.calypso_git_sha,
                "loaded_libs": loaded_libs,
                "reco_wall_s": round(reco_wall, 2),
                "total_wall_s": round(time.monotonic() - t0, 2),
                "hostname": socket.getfqdn(),
                "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            },
        )
        return 0
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def reduce_realdata_phys(phys_root: Path, mode_name: str, save_npz_path: Path | None = None) -> dict[str, Any]:
    """Extract full real-data PHYS summary, histograms, and optional compact per-track NPZ."""
    import numpy as np
    import ROOT

    f = ROOT.TFile.Open(str(phys_root), "READ")
    if not f or f.IsZombie():
        raise RuntimeError(f"Cannot open real-data PHYS ROOT: {phys_root}")
    try:
        t = f.Get("nt")
        if not t:
            raise RuntimeError(f"Missing TTree 'nt' in {phys_root}")
        branches = {b.GetName() for b in t.GetListOfBranches()}
        n_entries = int(t.GetEntries())

        pix_branches = [
            "Track_X_atPixelLayer0",
            "Track_Y_atPixelLayer0",
            "Track_X_atPixelLayer1",
            "Track_Y_atPixelLayer1",
            "Track_X_atPixelLayer2",
            "Track_Y_atPixelLayer2",
            "Track_X_atPixelLayer3",
            "Track_Y_atPixelLayer3",
            "Track_X_atPreshowerFront",
            "Track_Y_atPreshowerFront",
            "Track_X_atPreshowerRear",
            "Track_Y_atPreshowerRear",
        ]
        present_pix = [b for b in pix_branches if b in branches]

        t.SetBranchStatus("*", 0)
        for bn in (
            "eventID",
            "longTracks",
            "Track_p0",
            "Track_charge",
            "Track_Chi2",
            "Track_nDoF",
            "Track_nMeasurements",
            "Track_py0",
            "Track_pz0",
            "Track_x0",
            "Track_y0",
        ) + tuple(present_pix):
            if bn in branches:
                t.SetBranchStatus(bn, 1)

        seen_eids: set[int] = set()
        dup_eids = 0
        total_long_tracks = 0
        events_ge1 = 0
        events_ge2 = 0
        lt_hist_vals: list[float] = []
        p_vals: list[float] = []
        chi2_vals: list[float] = []
        ty_vals: list[float] = []
        n_pos = 0
        n_neg = 0
        pix_vals: dict[str, list[float]] = {b: [] for b in present_pix}

        # Per-track arrays for compact NPZ (enabling exact eventID-matched rot vs unrot diff)
        trk_eid: list[int] = []
        trk_p: list[float] = []
        trk_q: list[int] = []
        trk_c2n: list[float] = []
        trk_x0: list[float] = []
        trk_y0: list[float] = []
        trk_pix: dict[str, list[float]] = {b: [] for b in present_pix}

        has_eid = "eventID" in branches
        has_q = "Track_charge" in branches
        has_pyz = "Track_py0" in branches and "Track_pz0" in branches
        has_xy0 = "Track_x0" in branches and "Track_y0" in branches

        for i in range(n_entries):
            t.GetEntry(i)
            eid = int(t.eventID) if has_eid else i
            if eid in seen_eids:
                dup_eids += 1
            else:
                seen_eids.add(eid)
            lt = int(t.longTracks) if "longTracks" in branches else len(t.Track_p0)
            total_long_tracks += lt
            lt_hist_vals.append(float(lt))
            if lt >= 1:
                events_ge1 += 1
            if lt >= 2:
                events_ge2 += 1

            ntr = len(t.Track_p0)
            for j in range(ntr):
                p_gev = float(t.Track_p0[j]) * 1.0e-3
                nd = float(t.Track_nDoF[j])
                c2 = float(t.Track_Chi2[j])
                c2n = (c2 / nd) if (nd > 0 and math.isfinite(c2)) else float("nan")
                if math.isfinite(p_gev) and p_gev > 0:
                    p_vals.append(p_gev)
                if math.isfinite(c2n):
                    chi2_vals.append(c2n)
                q = int(t.Track_charge[j]) if has_q else 0
                if q > 0:
                    n_pos += 1
                elif q < 0:
                    n_neg += 1
                if has_pyz:
                    pz = float(t.Track_pz0[j])
                    if abs(pz) > 1e-6:
                        ty_vals.append(float(t.Track_py0[j]) / pz)

                if save_npz_path is not None:
                    trk_eid.append(eid)
                    trk_p.append(p_gev)
                    trk_q.append(q)
                    trk_c2n.append(c2n)
                    trk_x0.append(float(t.Track_x0[j]) if has_xy0 else float("nan"))
                    trk_y0.append(float(t.Track_y0[j]) if has_xy0 else float("nan"))

                for pb in present_pix:
                    vec = getattr(t, pb)
                    v = float(vec[j]) if j < len(vec) else float("nan")
                    if math.isfinite(v) and abs(v) < 1.0e5:
                        pix_vals[pb].append(v)
                    if save_npz_path is not None:
                        trk_pix[pb].append(v)

        if save_npz_path is not None:
            arrays: dict[str, Any] = {
                "eventID": np.asarray(trk_eid, dtype=np.int64),
                "Track_p0_GeV": np.asarray(trk_p, dtype=np.float32),
                "Track_charge": np.asarray(trk_q, dtype=np.int8),
                "Track_chi2_ndof": np.asarray(trk_c2n, dtype=np.float32),
                "Track_x0": np.asarray(trk_x0, dtype=np.float32),
                "Track_y0": np.asarray(trk_y0, dtype=np.float32),
            }
            for pb in present_pix:
                arrays[pb] = np.asarray(trk_pix[pb], dtype=np.float32)
            save_npz_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_npz = save_npz_path.with_name(save_npz_path.stem + ".tmp.npz")
            np.savez_compressed(tmp_npz, **arrays)
            tmp_npz.replace(save_npz_path)

        pix_summary = {}
        for pb in present_pix:
            pix_summary[pb] = {
                "stats": dist_stats(pix_vals[pb]),
                "hist": make_hist_dict(pix_vals[pb], -150.0, 150.0, 60),
            }

        c2_arr = np.asarray([x for x in chi2_vals if math.isfinite(x)], dtype=np.float64)
        return {
            "mode": mode_name,
            "entries": n_entries,
            "n_branches": len(branches),
            "unique_event_ids": len(seen_eids),
            "duplicate_event_ids": dup_eids,
            "total_long_tracks": total_long_tracks,
            "events_ge1_track": events_ge1,
            "events_ge2_tracks": events_ge2,
            "mean_tracks_per_event": (total_long_tracks / n_entries) if n_entries else 0.0,
            "n_pos_tracks": n_pos,
            "n_neg_tracks": n_neg,
            "track_p_GeV_stats": dist_stats(p_vals),
            "track_chi2_ndof_stats": dist_stats(chi2_vals),
            "track_chi2_ndof_good25_frac": float(np.mean(c2_arr < 25.0)) if c2_arr.size else None,
            "tan_theta_y_stats": dist_stats(ty_vals),
            "hist_n_tracks": make_hist_dict(lt_hist_vals, 0.0, 8.0, 8),
            "hist_track_p_GeV": make_hist_dict(p_vals, 0.0, 2000.0, 100),
            "hist_track_log10p": make_hist_dict([math.log10(x) for x in p_vals if x > 0], 0.0, 4.5, 90),
            "hist_chi2_ndof": make_hist_dict(chi2_vals, 0.0, 25.0, 100),
            "pixel_preshower": pix_summary,
        }
    finally:
        f.Close()


def cmd_realdata(args: argparse.Namespace) -> int:
    t0 = time.monotonic()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=f"sazhang_rd_{args.dataset_id}_", dir=os.environ.get("_CONDOR_SCRATCH_DIR")))

    try:
        reco_bin = shutil.which("faser_reco.py")
        ntp_bin = shutil.which("faser_ntuple_maker.py")
        if not reco_bin or not ntp_bin:
            raise FileNotFoundError(f"Missing CLI tools in PATH: reco={reco_bin}, ntp={ntp_bin}")

        reco_dir = scratch / "reco"
        ntp_dir = scratch / "ntp"
        reco_dir.mkdir(parents=True, exist_ok=True)
        ntp_dir.mkdir(parents=True, exist_ok=True)

        # Literal unmodified faser_reco.py CLI!
        # DEFAULT CLI ON (zero tracking/rotation/material flags) when geometry_rotation=1;
        # explicit --no-geometryRotation ONLY when geometry_rotation=0.
        reco_cmd = [
            sys.executable,
            reco_bin,
            str(args.input_file),
            "--nevents",
            str(int(args.nevents)),
            "--geom",
            str(args.geom),
            "--cond",
            str(args.cond),
        ]
        if int(args.geometry_rotation) == 0:
            reco_cmd.append("--no-geometryRotation")

        t_reco0 = time.monotonic()
        reco_log = scratch / "reco.log"
        with reco_log.open("w") as lf:
            subprocess.run(reco_cmd, cwd=str(reco_dir), stdout=lf, stderr=subprocess.STDOUT, check=True)
        reco_wall = time.monotonic() - t_reco0

        xaod_cands = sorted(reco_dir.glob("*-xAOD.root"))
        if not xaod_cands:
            raise FileNotFoundError(f"No scratch xAOD produced in {reco_dir}")
        xaod_path = xaod_cands[0]
        xaod_bytes = xaod_path.stat().st_size

        # Run literal unmodified faser_ntuple_maker.py for 4-st merge AND 3-st forward
        modes_out: dict[str, Any] = {}
        ntp_wall = 0.0
        for mkey, extra_flags, save_npz in (
            ("4station_ift_merge", ["--useIFT", "--CKFTrackType", "merge", "--no_stable"], True),
            ("3station_forward", ["--no_stable"], False),
        ):
            phys_local = ntp_dir / f"{args.task_id}_{mkey}_phys.root"
            ncmd = [
                sys.executable,
                ntp_bin,
                str(xaod_path),
                "--outfile",
                str(phys_local),
                "--geom",
                str(args.geom),
                "--cond",
                str(args.cond),
            ] + extra_flags
            if int(args.geometry_rotation) == 0:
                ncmd.append("--no-geometryRotation")

            tn0 = time.monotonic()
            nlog = scratch / f"ntp_{mkey}.log"
            with nlog.open("w") as lf:
                subprocess.run(ncmd, cwd=str(ntp_dir), stdout=lf, stderr=subprocess.STDOUT, check=True)
            ntp_wall += time.monotonic() - tn0

            npz_target = (out_dir / f"{mkey}_tracks_compact.npz") if save_npz else None
            modes_out[mkey] = reduce_realdata_phys(phys_local, mkey, save_npz_path=npz_target)
            phys_local.unlink(missing_ok=True)

        # Verify loaded build path from reco.log
        reco_txt = reco_log.read_text(errors="replace")
        mat_line = next((ln.strip() for ln in reco_txt.splitlines() if "material source:" in ln or "ACTS material file" in ln), "")
        geom_line = next((ln.strip() for ln in reco_txt.splitlines() if "GeometryRotation" in ln), "")

        atomic_write_json(
            out_dir / "realdata_metrics.json",
            {
                "schema_version": 1,
                "task_id": args.task_id,
                "dataset_id": args.dataset_id,
                "geometry_rotation": bool(int(args.geometry_rotation)),
                "geom": args.geom,
                "cond": args.cond,
                "nevents_requested": int(args.nevents),
                "reco_cmd": reco_cmd,
                "reco_mat_line": mat_line,
                "reco_geom_line": geom_line,
                "xaod_scratch_bytes": xaod_bytes,
                "modes": modes_out,
            },
        )
        atomic_write_json(
            out_dir / "summary.json",
            {
                "status": "ok",
                "task_id": args.task_id,
                "task_kind": "realdata",
                "dataset_id": args.dataset_id,
                "geometry_rotation": bool(int(args.geometry_rotation)),
                "entries_4st_merge": modes_out["4station_ift_merge"]["entries"],
                "tracks_4st_merge": modes_out["4station_ift_merge"]["total_long_tracks"],
                "calypso_git_sha": args.calypso_git_sha,
                "reco_bin": reco_bin,
                "ntp_bin": ntp_bin,
                "reco_wall_s": round(reco_wall, 2),
                "ntp_wall_s": round(ntp_wall, 2),
                "total_wall_s": round(time.monotonic() - t0, 2),
                "hostname": socket.getfqdn(),
                "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            },
        )
        return 0
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 4B validation worker runners for feat/georotation-tracking-mr.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_mc = sub.add_parser("mc")
    p_mc.add_argument("input_file")
    p_mc.add_argument("--task-id", required=True)
    p_mc.add_argument("--dataset-id", required=True)
    p_mc.add_argument("--file-id", required=True)
    p_mc.add_argument("--output-dir", required=True)
    p_mc.add_argument("--reduce-bin", required=True)
    p_mc.add_argument("--geom", default="TI12MC04")
    p_mc.add_argument("--cond", default="OFLCOND-FASER-05")
    p_mc.add_argument("--skip", type=int, default=0)
    p_mc.add_argument("--nevents", type=int, default=1000)
    p_mc.add_argument("--write-states", type=int, default=0)
    p_mc.add_argument("--calypso-git-sha", default="17d5d485")

    p_ov = sub.add_parser("overlay")
    p_ov.add_argument("input_file")
    p_ov.add_argument("--task-id", required=True)
    p_ov.add_argument("--dataset-id", required=True)
    p_ov.add_argument("--pos-bin", type=int, required=True)
    p_ov.add_argument("--neg-bin", type=int, required=True)
    p_ov.add_argument("--output-dir", required=True)
    p_ov.add_argument("--acts-to-faser-bin", required=True)
    p_ov.add_argument("--geom", default="TI12MC04")
    p_ov.add_argument("--cond", default="OFLCOND-FASER-05")
    p_ov.add_argument("--isMC", action="store_true")
    p_ov.add_argument("--nevents", type=int, default=-1)
    p_ov.add_argument("--calypso-git-sha", default="17d5d485")

    p_rd = sub.add_parser("realdata")
    p_rd.add_argument("input_file")
    p_rd.add_argument("--task-id", required=True)
    p_rd.add_argument("--dataset-id", required=True)
    p_rd.add_argument("--output-dir", required=True)
    p_rd.add_argument("--geom", required=True)
    p_rd.add_argument("--cond", required=True)
    p_rd.add_argument("--geometry-rotation", type=int, choices=[0, 1], default=1)
    p_rd.add_argument("--nevents", type=int, default=-1)
    p_rd.add_argument("--calypso-git-sha", default="17d5d485")

    args = parser.parse_args(argv)
    if args.cmd == "mc":
        return cmd_mc(args)
    if args.cmd == "overlay":
        return cmd_overlay(args)
    if args.cmd == "realdata":
        return cmd_realdata(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
