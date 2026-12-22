#!/usr/bin/env python3
"""Compact V1 shard extractor (3-station C9 + Blocker 4 15/15 Gate).

Runs inside the HTCondor worker under LCG_107 (`uproot` + `numpy`) immediately after
`faser_reco.py` and `faser_ntuple_maker.py` (backward & forward) complete, and BEFORE
scratch xAOD/PHYS ROOT files are deleted.

Extracts:
  - Per-event aligned arrays (`shard_v1.npz`) for exact 5,000-event paired comparisons:
      * Exact event identity: `dataset_id`, `source_entry`, `event_id`, `truth_pdg`,
        `q_true`, `primary_bc`, `p_gen_MeV`.
      * Per collection (`3st_bwd`, `3st_fwd`): `long_tracks`, `n_tracks`,
        `n_matched_tracks`, `n_fake_tracks`, `n_dup_matched_tracks`, `prl_pass`,
        `prl_q`, `prl_p0_GeV`, `fail_code` (exact cut that failed), `fail_mask`,
        best-candidate observables (`chi2_ndof`, `n_layers`, `n_meas`, `r_max`,
        `r_vetonu`, `pt_over_pz`, `st1`, `st2`, `st3`, `t_barcode`, `t_purity`,
        `q_reco`, `p0_GeV`, `x0`, `y0`, `z0`, `px0`, `py0`, `pz0`), plus
        extrapolation non-sentinel flags & POCA vertex status.
  - Compact shard summary (`summary.json`) with:
      * Split CKF2 refit counters (`selected`, `refit_attempted`, `refit_succeeded`,
        `refit_skipped`, `refit_fallback`, `refit_warning_lines`),
      * Geometry overlap error counts & FATAL checks,
      * Extrapolation non-sentinel closure & POCA closure counts,
      * Efficiency / fake / duplicate counters & cut-failure breakdown,
      * Wall time, CPU time, and Max RSS from `/usr/bin/time -v`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import socket
import sys
from typing import Any

import numpy as np
import uproot

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from datasets import (  # noqa: E402
    BIT_BARCODE,
    BIT_CHARGE,
    BIT_CHI2_NDOF,
    BIT_NLAYERS,
    BIT_NMEAS,
    BIT_PT_OVER_PZ,
    BIT_PURITY,
    BIT_RMAX,
    BIT_RVETONU,
    BIT_STATION_HITS,
    CUT_FAIL_CODES,
    CUT_FAIL_TO_INT,
    EXTRAP_TARGETS,
    MASK_ST1,
    MASK_ST2,
    MASK_ST3,
    MIN_PURITY,
    PRL_MAX_CHI2_NDOF,
    PRL_MAX_PT_OVER_PZ,
    PRL_MAX_RMAX_MM,
    PRL_MAX_RVETONU_MM,
    PRL_MIN_NLAYERS,
    PRL_MIN_NMEAS_3ST,
    SENTINEL_LIMIT,
    atomic_write_json,
    parse_reco_log,
    parse_time_v,
)


def _extract_primary_muon(
    pdg_arr: np.ndarray,
    p_arr: np.ndarray,
    bc_arr: np.ndarray | None,
) -> tuple[int, int, int, float]:
    n = int(len(pdg_arr))
    if n == 0 or len(p_arr) != n:
        return 0, 0, -1, -1.0
    chosen = -1
    best_bc = 1 << 62
    has_bc = bc_arr is not None and len(bc_arr) == n
    if has_bc:
        for i in range(n):
            if abs(int(pdg_arr[i])) != 13:
                continue
            bc = int(bc_arr[i])
            if 0 < bc < 200000 and bc < best_bc:
                best_bc = bc
                chosen = i
    if chosen < 0:
        for i in range(n):
            if abs(int(pdg_arr[i])) == 13:
                chosen = i
                break
    if chosen < 0:
        return 0, 0, -1, -1.0
    pdg = int(pdg_arr[chosen])
    q_true = -1 if pdg == 13 else (1 if pdg == -13 else 0)
    barcode = int(bc_arr[chosen]) if has_bc else -1
    p_mev = float(p_arr[chosen])
    return pdg, q_true, barcode, p_mev


def _resolve_n_measurements(
    n_tracks: int,
    n_meas_ev: np.ndarray | None,
    hitset_ev: np.ndarray | None,
    ndof_ev: np.ndarray,
    counters: dict[str, int],
) -> list[int]:
    if n_tracks == 0:
        return []
    if n_meas_ev is not None and len(n_meas_ev) == n_tracks:
        return [int(x) for x in n_meas_ev]
    if (
        n_meas_ev is not None
        and hitset_ev is not None
        and len(hitset_ev) == len(n_meas_ev)
        and len(n_meas_ev) > n_tracks
    ):
        filtered: list[int] = []
        for j in range(len(n_meas_ev)):
            hs = int(hitset_ev[j])
            if (hs & MASK_ST1) and (hs & MASK_ST2) and (hs & MASK_ST3):
                filtered.append(int(n_meas_ev[j]))
        if len(filtered) == n_tracks:
            counters["n_nmeas_hitset_realigned"] += 1
            return filtered
    counters["n_nmeas_ndof_fallback"] += 1
    out: list[int] = []
    for i in range(n_tracks):
        nd = float(ndof_ev[i])
        out.append(int(round(nd)) + 5 if math.isfinite(nd) else 0)
    return out


def _evaluate_track_cuts(
    *,
    chi2_v: float,
    ndof_v: float,
    nlay_v: int,
    nmeas_v: int,
    rmax_v: float,
    xvn_v: float,
    yvn_v: float,
    px_v: float,
    py_v: float,
    pz_v: float,
    st1_v: int,
    st2_v: int,
    st3_v: int,
    tbc_v: int,
    thr_v: float,
    primary_bc: int,
    q_raw: int,
    q_true: int,
) -> tuple[bool, str, int, float, float, float, int]:
    """Evaluate exact PRL 2412.03186 3-station cuts, returning:
    (passed, first_fail_reason, fail_bitmask, chi2_ndof, r_vetonu, pt_over_pz, q_rec).
    """
    mask = 0
    first_fail = "pass"

    nd_i = int(round(ndof_v)) if math.isfinite(ndof_v) else 0
    chi2_ndof = (chi2_v / float(nd_i)) if (nd_i > 0 and math.isfinite(chi2_v)) else float("nan")
    if not (nd_i > 0 and math.isfinite(chi2_ndof) and chi2_ndof < PRL_MAX_CHI2_NDOF):
        mask |= BIT_CHI2_NDOF
        if first_fail == "pass":
            first_fail = "chi2_ndof"

    if nlay_v < PRL_MIN_NLAYERS:
        mask |= BIT_NLAYERS
        if first_fail == "pass":
            first_fail = "nLayers"

    if nmeas_v < PRL_MIN_NMEAS_3ST:
        mask |= BIT_NMEAS
        if first_fail == "pass":
            first_fail = "nMeas"

    if not (math.isfinite(rmax_v) and 0.0 <= rmax_v < PRL_MAX_RMAX_MM):
        mask |= BIT_RMAX
        if first_fail == "pass":
            first_fail = "r_atMaxRadius"

    r_vn = float("nan")
    vn_ok = False
    if (
        math.isfinite(xvn_v)
        and math.isfinite(yvn_v)
        and abs(xvn_v) < SENTINEL_LIMIT
        and abs(yvn_v) < SENTINEL_LIMIT
    ):
        r_vn = math.hypot(xvn_v, yvn_v)
        vn_ok = r_vn < PRL_MAX_RVETONU_MM
    if not vn_ok:
        mask |= BIT_RVETONU
        if first_fail == "pass":
            first_fail = "r_atVetoNu"

    pt_pz = float("nan")
    pt_ok = False
    if math.isfinite(px_v) and math.isfinite(py_v) and math.isfinite(pz_v) and abs(pz_v) > 0.0:
        pt_pz = math.hypot(px_v, py_v) / abs(pz_v)
        pt_ok = pt_pz < PRL_MAX_PT_OVER_PZ
    if not pt_ok:
        mask |= BIT_PT_OVER_PZ
        if first_fail == "pass":
            first_fail = "pT_over_pz"

    if not (st1_v > 0 and st2_v > 0 and st3_v > 0):
        mask |= BIT_STATION_HITS
        if first_fail == "pass":
            first_fail = "station_hits"

    if not (primary_bc > 0 and tbc_v == primary_bc):
        mask |= BIT_BARCODE
        if first_fail == "pass":
            first_fail = "barcode_match"

    if not (thr_v < 0.0 or thr_v >= MIN_PURITY):
        mask |= BIT_PURITY
        if first_fail == "pass":
            first_fail = "purity"

    q_rec = 1 if q_raw > 0 else (-1 if q_raw < 0 else 0)
    if q_rec not in (-1, 1) or q_true not in (-1, 1):
        mask |= BIT_CHARGE
        if first_fail == "pass":
            first_fail = "invalid_charge"

    return (mask == 0), first_fail, mask, chi2_ndof, r_vn, pt_pz, q_rec


def extract_phys_collection(fpath: Path, expected_n: int) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Read one PHYS ntuple (3st_bwd or 3st_fwd) in bulk numpy arrays and extract
    per-event diagnostics, cut failure breakdown, efficiency/fakes, and extrapolation/POCA closure."""
    with uproot.open(fpath) as rf:
        if "nt" not in rf:
            raise RuntimeError(f"Missing TTree 'nt' in {fpath}")
        tree = rf["nt"]
        avail = set(tree.keys())
        req = [
            "eventID",
            "longTracks",
            "truth_pdg",
            "truth_P",
            "Track_x0",
            "Track_y0",
            "Track_z0",
            "Track_p0",
            "Track_px0",
            "Track_py0",
            "Track_pz0",
            "Track_Chi2",
            "Track_nDoF",
            "Track_nLayers",
            "Track_charge",
            "Track_InStation1",
            "Track_InStation2",
            "Track_InStation3",
            "Track_r_atMaxRadius",
        ]
        for b in req:
            if b not in avail:
                raise RuntimeError(f"Missing required branch '{b}' in {fpath}")

        bc_branch = (
            "truth_barcode"
            if "truth_barcode" in avail
            else ("truthParticleBarcode" if "truthParticleBarcode" in avail else None)
        )
        opt_candidates = [
            bc_branch,
            "Track_nMeasurements",
            "Track_hitSet",
            "Track_PropagationError",
            "t_barcode",
            "t_truthHitRatio",
            "vertex_x",
            "vertex_y",
            "vertex_z",
            "vertex_chi2",
        ]
        for tgt in EXTRAP_TARGETS:
            for qty in ("X", "Y", "ThetaX", "ThetaY"):
                opt_candidates.append(f"Track_{qty}_at{tgt}")
        opt = [b for b in opt_candidates if b is not None and b in avail]
        data = tree.arrays(req + opt, library="np")

    n_ent = int(len(data["eventID"]))
    if n_ent != expected_n:
        raise RuntimeError(f"Entry count mismatch in {fpath}: got {n_ent}, expected {expected_n}")

    event_id = np.asarray(data["eventID"], dtype=np.int64)
    long_tracks = np.asarray(data["longTracks"], dtype=np.int32)
    prop_err = (
        np.asarray(data["Track_PropagationError"], dtype=np.int32)
        if "Track_PropagationError" in data
        else np.zeros(n_ent, dtype=np.int32)
    )

    truth_pdg = np.empty(n_ent, dtype=np.int32)
    q_true = np.empty(n_ent, dtype=np.int8)
    primary_bc = np.empty(n_ent, dtype=np.int64)
    p_gen_mev = np.empty(n_ent, dtype=np.float64)

    n_tracks_arr = np.zeros(n_ent, dtype=np.int16)
    n_matched_arr = np.zeros(n_ent, dtype=np.int16)
    n_fake_arr = np.zeros(n_ent, dtype=np.int16)
    prl_pass = np.zeros(n_ent, dtype=np.bool_)
    prl_q = np.zeros(n_ent, dtype=np.int8)
    prl_p0_gev = np.full(n_ent, np.nan, dtype=np.float64)

    fail_code = np.zeros(n_ent, dtype=np.int8)
    fail_mask = np.zeros(n_ent, dtype=np.int32)

    # Best-candidate diagnostics (even when event fails PRL cuts!)
    cand_chi2_ndof = np.full(n_ent, np.nan, dtype=np.float32)
    cand_n_layers = np.full(n_ent, -1, dtype=np.int16)
    cand_n_meas = np.full(n_ent, -1, dtype=np.int16)
    cand_r_max = np.full(n_ent, np.nan, dtype=np.float32)
    cand_r_vetonu = np.full(n_ent, np.nan, dtype=np.float32)
    cand_pt_pz = np.full(n_ent, np.nan, dtype=np.float32)
    cand_purity = np.full(n_ent, np.nan, dtype=np.float32)
    cand_p0_gev = np.full(n_ent, np.nan, dtype=np.float64)
    cand_q = np.zeros(n_ent, dtype=np.int8)
    cand_x0 = np.full(n_ent, np.nan, dtype=np.float32)
    cand_y0 = np.full(n_ent, np.nan, dtype=np.float32)
    cand_z0 = np.full(n_ent, np.nan, dtype=np.float32)

    counters = {"n_nmeas_hitset_realigned": 0, "n_nmeas_ndof_fallback": 0}

    has_bc = bc_branch is not None and bc_branch in data
    has_nmeas = "Track_nMeasurements" in data
    has_hitset = "Track_hitSet" in data
    has_tbc = "t_barcode" in data
    has_thr = "t_truthHitRatio" in data
    has_vtx = all(b in data for b in ("vertex_x", "vertex_y", "vertex_z", "vertex_chi2"))

    # Extrapolation closure stats
    extrap_counts = {
        tgt: {"total_tracks": 0, "valid_finite": 0, "sentinel_or_nan": 0}
        for tgt in EXTRAP_TARGETS
    }
    poca_stats = {"n_events_ge2_tracks": 0, "n_finite_poca": 0, "n_nonzero_poca": 0}
    n_total_tracks = 0
    n_total_matched = 0
    n_total_fake = 0
    n_events_any_matched = 0
    n_events_dup_matched = 0
    n_prop_err_events = int(np.sum(prop_err != 0))

    for ev in range(n_ent):
        pdg_v, qt_v, bc_v, p_v = _extract_primary_muon(
            data["truth_pdg"][ev],
            data["truth_P"][ev],
            data[bc_branch][ev] if has_bc else None,
        )
        truth_pdg[ev] = pdg_v
        q_true[ev] = qt_v
        primary_bc[ev] = bc_v
        p_gen_mev[ev] = p_v

        p0_ev = data["Track_p0"][ev]
        n_tracks = int(len(p0_ev))
        n_tracks_arr[ev] = n_tracks
        n_total_tracks += n_tracks

        if n_tracks >= 2:
            poca_stats["n_events_ge2_tracks"] += 1
            if has_vtx:
                vx = float(data["vertex_x"][ev])
                vy = float(data["vertex_y"][ev])
                vz = float(data["vertex_z"][ev])
                vc = float(data["vertex_chi2"][ev])
                if all(math.isfinite(v) and abs(v) < SENTINEL_LIMIT for v in (vx, vy, vz, vc)):
                    poca_stats["n_finite_poca"] += 1
                    if abs(vx) > 0.0 or abs(vy) > 0.0 or abs(vz) > 0.0:
                        poca_stats["n_nonzero_poca"] += 1

        # Extrapolation non-sentinel check across ALL reconstructed tracks
        for tgt in EXTRAP_TARGETS:
            bx = f"Track_X_at{tgt}"
            by = f"Track_Y_at{tgt}"
            if bx in data and by in data:
                xv = data[bx][ev]
                yv = data[by][ev]
                m_len = min(n_tracks, len(xv), len(yv))
                extrap_counts[tgt]["total_tracks"] += m_len
                for ti in range(m_len):
                    x_f = float(xv[ti])
                    y_f = float(yv[ti])
                    if (
                        math.isfinite(x_f)
                        and math.isfinite(y_f)
                        and abs(x_f) < SENTINEL_LIMIT
                        and abs(y_f) < SENTINEL_LIMIT
                    ):
                        extrap_counts[tgt]["valid_finite"] += 1
                    else:
                        extrap_counts[tgt]["sentinel_or_nan"] += 1

        if n_tracks == 0:
            fail_code[ev] = (
                CUT_FAIL_TO_INT["long_tracks_ne_1"]
                if int(long_tracks[ev]) != 1
                else CUT_FAIL_TO_INT["no_tracks"]
            )
            continue

        x0_ev = data["Track_x0"][ev]
        y0_ev = data["Track_y0"][ev]
        z0_ev = data["Track_z0"][ev]
        px0_ev = data["Track_px0"][ev]
        py0_ev = data["Track_py0"][ev]
        pz0_ev = data["Track_pz0"][ev]
        chi2_ev = data["Track_Chi2"][ev]
        ndof_ev = data["Track_nDoF"][ev]
        nlay_ev = data["Track_nLayers"][ev]
        chg_ev = data["Track_charge"][ev]
        st1_ev = data["Track_InStation1"][ev]
        st2_ev = data["Track_InStation2"][ev]
        st3_ev = data["Track_InStation3"][ev]
        rmax_ev = data["Track_r_atMaxRadius"][ev]
        xvn_ev = data["Track_X_atVetoNu"][ev] if "Track_X_atVetoNu" in data else None
        yvn_ev = data["Track_Y_atVetoNu"][ev] if "Track_Y_atVetoNu" in data else None
        tbc_ev = data["t_barcode"][ev] if has_tbc else None
        thr_ev = data["t_truthHitRatio"][ev] if has_thr else None

        nmeas_list = _resolve_n_measurements(
            n_tracks,
            data["Track_nMeasurements"][ev] if has_nmeas else None,
            data["Track_hitSet"][ev] if has_hitset else None,
            ndof_ev,
            counters,
        )

        # Truth matching counts across all tracks in the event (efficiency / fake / dup)
        n_m_ev = 0
        for i in range(n_tracks):
            tbc_i = int(tbc_ev[i]) if (tbc_ev is not None and i < len(tbc_ev)) else -1
            thr_i = float(thr_ev[i]) if (thr_ev is not None and i < len(thr_ev)) else -1.0
            if bc_v > 0 and tbc_i == bc_v and (thr_i < 0.0 or thr_i >= MIN_PURITY):
                n_m_ev += 1
        n_matched_arr[ev] = n_m_ev
        n_fake_arr[ev] = n_tracks - n_m_ev
        n_total_matched += n_m_ev
        n_total_fake += n_tracks - n_m_ev
        if n_m_ev >= 1:
            n_events_any_matched += 1
        if n_m_ev >= 2:
            n_events_dup_matched += 1

        # Evaluate every track; pick best passing track (exact PRL order) AND best diagnostic track
        best_pass_key: tuple[int, float, int] | None = None
        best_pass_rec: dict[str, Any] | None = None

        best_diag_key: tuple[int, int, int, float, int] | None = None
        best_diag_rec: dict[str, Any] | None = None

        for i in range(n_tracks):
            xvn_i = float(xvn_ev[i]) if (xvn_ev is not None and i < len(xvn_ev)) else float("nan")
            yvn_i = float(yvn_ev[i]) if (yvn_ev is not None and i < len(yvn_ev)) else float("nan")
            tbc_i = int(tbc_ev[i]) if (tbc_ev is not None and i < len(tbc_ev)) else -1
            thr_i = float(thr_ev[i]) if (thr_ev is not None and i < len(thr_ev)) else -1.0

            ok, f_reason, f_mask, c2n, r_vn, pt_pz, q_rec = _evaluate_track_cuts(
                chi2_v=float(chi2_ev[i]),
                ndof_v=float(ndof_ev[i]),
                nlay_v=int(nlay_ev[i]),
                nmeas_v=nmeas_list[i],
                rmax_v=float(rmax_ev[i]),
                xvn_v=xvn_i,
                yvn_v=yvn_i,
                px_v=float(px0_ev[i]),
                py_v=float(py0_ev[i]),
                pz_v=float(pz0_ev[i]),
                st1_v=int(st1_ev[i]),
                st2_v=int(st2_ev[i]),
                st3_v=int(st3_ev[i]),
                tbc_v=tbc_i,
                thr_v=thr_i,
                primary_bc=bc_v,
                q_raw=int(chg_ev[i]),
                q_true=qt_v,
            )

            rec = {
                "ok": ok,
                "f_reason": f_reason,
                "f_mask": f_mask,
                "c2n": c2n,
                "nlay": int(nlay_ev[i]),
                "nmeas": nmeas_list[i],
                "rmax": float(rmax_ev[i]),
                "r_vn": r_vn,
                "pt_pz": pt_pz,
                "thr": thr_i,
                "q_rec": q_rec,
                "p0_gev": float(p0_ev[i]) * 1.0e-3,
                "x0": float(x0_ev[i]),
                "y0": float(y0_ev[i]),
                "z0": float(z0_ev[i]),
            }

            n_bits_failed = bin(f_mask).count("1")
            c2n_sort = c2n if math.isfinite(c2n) else 1.0e9
            is_bc_match = 0 if (bc_v > 0 and tbc_i == bc_v) else 1
            d_key = (is_bc_match, n_bits_failed, -nmeas_list[i], c2n_sort, i)
            if best_diag_key is None or d_key < best_diag_key:
                best_diag_key = d_key
                best_diag_rec = rec

            if ok and int(long_tracks[ev]) == 1:
                p_key = (-nmeas_list[i], c2n, i)
                if best_pass_key is None or p_key < best_pass_key:
                    best_pass_key = p_key
                    best_pass_rec = rec

        if best_pass_rec is not None:
            prl_pass[ev] = True
            prl_q[ev] = best_pass_rec["q_rec"]
            prl_p0_gev[ev] = best_pass_rec["p0_gev"]
            fail_code[ev] = CUT_FAIL_TO_INT["pass"]
            fail_mask[ev] = 0
            chosen = best_pass_rec
        else:
            chosen = best_diag_rec
            if int(long_tracks[ev]) != 1:
                fail_code[ev] = CUT_FAIL_TO_INT["long_tracks_ne_1"]
                fail_mask[ev] = chosen["f_mask"] if chosen is not None else 0
            elif chosen is not None:
                fail_code[ev] = CUT_FAIL_TO_INT[chosen["f_reason"]]
                fail_mask[ev] = chosen["f_mask"]
            else:
                fail_code[ev] = CUT_FAIL_TO_INT["no_tracks"]
                fail_mask[ev] = 0

        if chosen is not None:
            cand_chi2_ndof[ev] = chosen["c2n"]
            cand_n_layers[ev] = chosen["nlay"]
            cand_n_meas[ev] = chosen["nmeas"]
            cand_r_max[ev] = chosen["rmax"]
            cand_r_vetonu[ev] = chosen["r_vn"]
            cand_pt_pz[ev] = chosen["pt_pz"]
            cand_purity[ev] = chosen["thr"]
            cand_p0_gev[ev] = chosen["p0_gev"]
            cand_q[ev] = chosen["q_rec"]
            cand_x0[ev] = chosen["x0"]
            cand_y0[ev] = chosen["y0"]
            cand_z0[ev] = chosen["z0"]

    # Summarize cut failure counts
    fail_hist = {
        name: int(np.sum(fail_code == code)) for name, code in CUT_FAIL_TO_INT.items()
    }

    arrays = {
        "event_id": event_id,
        "truth_pdg": truth_pdg,
        "q_true": q_true,
        "primary_bc": primary_bc,
        "p_gen_mev": p_gen_mev,
        "long_tracks": long_tracks,
        "prop_err": prop_err,
        "n_tracks": n_tracks_arr,
        "n_matched": n_matched_arr,
        "n_fake": n_fake_arr,
        "prl_pass": prl_pass,
        "prl_q": prl_q,
        "prl_p0_gev": prl_p0_gev,
        "fail_code": fail_code,
        "fail_mask": fail_mask,
        "cand_chi2_ndof": cand_chi2_ndof,
        "cand_n_layers": cand_n_layers,
        "cand_n_meas": cand_n_meas,
        "cand_r_max": cand_r_max,
        "cand_r_vetonu": cand_r_vetonu,
        "cand_pt_pz": cand_pt_pz,
        "cand_purity": cand_purity,
        "cand_p0_gev": cand_p0_gev,
        "cand_q": cand_q,
        "cand_x0": cand_x0,
        "cand_y0": cand_y0,
        "cand_z0": cand_z0,
    }
    stats = {
        "n_events": n_ent,
        "n_prl_pass": int(np.sum(prl_pass)),
        "n_total_tracks": n_total_tracks,
        "n_total_matched_tracks": n_total_matched,
        "n_total_fake_tracks": n_total_fake,
        "n_events_any_matched": n_events_any_matched,
        "n_events_dup_matched": n_events_dup_matched,
        "n_prop_err_events": n_prop_err_events,
        "nmeas_counters": counters,
        "cut_fail_counts": fail_hist,
        "extrapolation_closure": extrap_counts,
        "poca_closure": poca_stats,
    }
    return arrays, stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract compact V1 shard metrics & aligned arrays.")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--skip", type=int, required=True)
    parser.add_argument("--nevents", type=int, required=True)
    parser.add_argument("--phys-bwd", type=Path, required=True)
    parser.add_argument("--phys-fwd", type=Path, required=True)
    parser.add_argument("--reco-log", type=Path, required=True)
    parser.add_argument("--ntup-bwd-log", type=Path, required=True)
    parser.add_argument("--ntup-fwd-log", type=Path, required=True)
    parser.add_argument("--reco-time", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()

    bwd_arr, bwd_stats = extract_phys_collection(args.phys_bwd, args.nevents)
    fwd_arr, fwd_stats = extract_phys_collection(args.phys_fwd, args.nevents)

    # Assert exact bwd vs fwd alignment inside this shard
    if not np.array_equal(bwd_arr["event_id"], fwd_arr["event_id"]):
        raise RuntimeError(f"{args.task_id}: eventID mismatch between bwd and fwd ntuples")
    if not np.array_equal(bwd_arr["truth_pdg"], fwd_arr["truth_pdg"]):
        raise RuntimeError(f"{args.task_id}: truth_pdg mismatch between bwd and fwd ntuples")
    dp = float(np.max(np.abs(bwd_arr["p_gen_mev"] - fwd_arr["p_gen_mev"])))
    if dp > 1.0e-3:
        raise RuntimeError(f"{args.task_id}: p_gen_mev mismatch ({dp} MeV) between bwd and fwd")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    npz_payload: dict[str, np.ndarray] = {
        "dataset_id": np.full(args.nevents, int(args.dataset_id), dtype=np.int32),
        "source_entry": np.arange(args.skip, args.skip + args.nevents, dtype=np.int32),
        "event_id": bwd_arr["event_id"],
        "truth_pdg": bwd_arr["truth_pdg"],
        "q_true": bwd_arr["q_true"],
        "primary_bc": bwd_arr["primary_bc"],
        "p_gen_mev": bwd_arr["p_gen_mev"],
    }
    for prefix, arr in (("bwd", bwd_arr), ("fwd", fwd_arr)):
        for k, v in arr.items():
            if k in ("event_id", "truth_pdg", "q_true", "primary_bc", "p_gen_mev"):
                continue
            npz_payload[f"{prefix}_{k}"] = v

    npz_path = args.out_dir / "shard_v1.npz"
    tmp_npz = args.out_dir / "shard_v1.tmp.npz"
    np.savez_compressed(tmp_npz, **npz_payload)
    tmp_npz.replace(npz_path)

    reco_parsed = parse_reco_log(args.reco_log)
    ntup_bwd_parsed = parse_reco_log(args.ntup_bwd_log)
    ntup_fwd_parsed = parse_reco_log(args.ntup_fwd_log)
    timing = parse_time_v(args.reco_time)

    summary = {
        "schema_version": "mr523_v1_shard_v1",
        "status": "ok",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hostname": socket.gethostname(),
        "task_id": args.task_id,
        "arm": args.arm,
        "dataset_id": args.dataset_id,
        "skip": args.skip,
        "nevents": args.nevents,
        "cut_fail_legend": list(CUT_FAIL_CODES),
        "reco_log": reco_parsed,
        "ntup_bwd_overlap_errors": ntup_bwd_parsed["n_overlap_errors"],
        "ntup_fwd_overlap_errors": ntup_fwd_parsed["n_overlap_errors"],
        "ntup_bwd_fatal": ntup_bwd_parsed["n_fatal"],
        "ntup_fwd_fatal": ntup_fwd_parsed["n_fatal"],
        "reco_timing": timing,
        "collections": {
            "3st_bwd": bwd_stats,
            "3st_fwd": fwd_stats,
        },
        "npz_file": str(npz_path),
    }
    atomic_write_json(args.out_dir / "summary.json", summary)
    print(
        f"[extract_v1] OK {args.task_id}: bwd_prl={bwd_stats['n_prl_pass']}/{args.nevents}, "
        f"fwd_prl={fwd_stats['n_prl_pass']}/{args.nevents}, "
        f"overlaps={reco_parsed['n_overlap_errors']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
