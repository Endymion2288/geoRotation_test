#!/usr/bin/env python3
"""Fast vectorized shard extractor (uproot + awkward + numpy) for Phase F / F-v2.

Fixes all audit findings:
  - Entry identity: NEVER assumes `source_entry = skip + row_idx` on filtered trees;
    records explicit `evt_run_number`, `evt_event_id`, `input_file`, `skip`, `nevents_requested`,
    and sets `evt_source_entry = -1` when tree is filtered (`n_evt != nevents_requested` or real_data).
  - Branch alignment (N-03): NEVER truncates/flattens longer branches (e.g. `Track_nMeasurements`
    written pre-selection in `NtupleDumperAlg.cxx:1752-1762`) onto `longTracks`! Flags misaligned
    branches explicitly in `branch_length_mismatches` and fills with sentinel (`-1` / `NaN`).
  - Secondary track partition (N-10): separates high-purity secondaries (`t_barcode > 0` &
    `t_purity >= 0.70` absent from `truth_barcode`) from low-purity fakes.
  - Full POCA + angle + 4-station `merge` extraction (`vertex_x/y/z/chi2`, `vertex_px/py/pz/p{0,1}`,
    `Track_ThetaX/Y_at*`, `merge_` prefix).
  - Fail-closed cross-frame roundtrip verification (`verify_roundtrip`): exact `(run, eventID, cand_idx)`
    alignment, strict validity/NaN mask equality (NEVER `np.nanmax` silently hiding NaNs!),
    non-empty comparable extrap & valid POCA vertex checks (`vertex_chi2 > 0`), and covariance checks.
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

import awkward as ak
import numpy as np
import uproot

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from phase_f_config import atomic_write_json, parse_reco_log, parse_time_v, sha_matches  # noqa: E402

MIN_PURITY = 0.70
EXTRAP_SENTINEL = 9.0e5  # NtupleDumper writes 999999 on failed propagation
EXTRAP_TARGETS = (
    "VetoNu",
    "VetoStation1",
    "VetoStation2",
    "Trig",
    "Preshower1",
    "Preshower2",
    "Calo",
)
PIXELPS_TARGETS = (
    "PixelLayer0",
    "PixelLayer1",
    "PixelLayer2",
    "PixelLayer3",
    "PreshowerFront",
    "PreshowerRear",
)
VERTEX_BRANCHES = (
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
)
# Explicit allowlist of registered PHYS ntuple covariance branches (R2).
# NEVER use substring matching (which falsely matched "PreshowerRear" via "err"!).
# Standard FASER PHYS ntuples do not serialize 5x5 covariance matrices; live StoreGate
# 5x5 verification is covered by C++ TrkTrackCovarianceStoreGate_test.
EXPLICIT_COVARIANCE_BRANCHES: tuple[str, ...] = ()
REAL_DATA_EVENT_ID_BRANCHES: tuple[str, ...] = (
    "run",
    "eventID",
    "eventTime",
    "eventTimeNSOffset",
    "BCID",
)


def _pdg_charge(pdg: np.ndarray) -> np.ndarray:
    """Vectorized PDG -> electric charge (e) for leptons & common hadrons."""
    ap = np.abs(pdg)
    sgn = np.where(pdg > 0, 1.0, -1.0)
    q = np.zeros_like(pdg, dtype=np.float64)
    lep = (ap == 11) | (ap == 13) | (ap == 15)
    q = np.where(lep, -sgn, q)
    pos_had = (ap == 211) | (ap == 321) | (ap == 2212) | (ap == 3222)
    q = np.where(pos_had, sgn, q)
    neg_had = (ap == 3112) | (ap == 3312) | (ap == 3334)
    q = np.where(neg_had, -sgn, q)
    return q


def _find_tree(f: uproot.ReadOnlyDirectory) -> uproot.TTree:
    for name in ("nt", "HIST/nt", "tree"):
        if name in f:
            return f[name]
    for k in f.keys():
        obj = f[k]
        if hasattr(obj, "num_entries"):
            return obj
    raise RuntimeError(f"No TTree found in {f.file_path}; keys={list(f.keys())}")


def _extract_mc_tree(
    root_path: Path,
    skip_offset: int,
    nevents_requested: int = -1,
    mode: str = "mc_3st",
) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Vectorized extraction of track-level and event-level arrays from `nt`.

    Returns `(arrays_dict, diagnostics_dict)`.
    """
    with uproot.open(root_path) as f:
        tree = _find_tree(f)
        avail = set(tree.keys())
        n_evt = int(tree.num_entries)

        wanted = [
            "run",
            "eventID",
            "eventTime",
            "eventTimeNSOffset",
            "BCID",
            "longTracks",
            "Track_PropagationError",
            "Track_x0", "Track_y0", "Track_z0",
            "Track_px0", "Track_py0", "Track_pz0", "Track_p0",
            "Track_x1", "Track_y1", "Track_z1",
            "Track_px1", "Track_py1", "Track_pz1", "Track_p1",
            "Track_charge", "Track_Chi2", "Track_nDoF",
            "Track_nLayers", "Track_nMeasurements",
            "Track_InStation0", "Track_InStation1", "Track_InStation2", "Track_InStation3",
            "Track_r_atMaxRadius",
            "t_barcode", "t_truthHitRatio",
            "truth_barcode", "truth_pdg", "truth_P",
            "truth_px", "truth_py", "truth_pz", "truth_isFiducial",
            *VERTEX_BRANCHES,
        ]
        for tgt in EXTRAP_TARGETS + PIXELPS_TARGETS:
            for q in ("X", "Y", "ThetaX", "ThetaY"):
                wanted.append(f"Track_{q}_at{tgt}")
        # Strict explicit allowlist for covariance branches (NEVER substring match!)
        cov_branches = [b for b in EXPLICIT_COVARIANCE_BRANCHES if b in avail]
        wanted.extend(cov_branches)
        branches = [b for b in wanted if b in avail]
        arr = tree.arrays(branches, library="ak")

    # Entry identity: NEVER assume sequential source_entry = skip + row_idx on filtered trees!
    is_filtered = (mode == "real_data") or (nevents_requested > 0 and n_evt != nevents_requested)
    if is_filtered:
        source_entry = np.full(n_evt, -1, dtype=np.int64)
    else:
        source_entry = np.arange(skip_offset, skip_offset + n_evt, dtype=np.int64)

    run_number = (
        ak.to_numpy(arr["run"]).astype(np.int64)
        if "run" in branches
        else np.zeros(n_evt, dtype=np.int64)
    )
    event_id = (
        ak.to_numpy(arr["eventID"]).astype(np.int64)
        if "eventID" in branches
        else np.arange(n_evt, dtype=np.int64)
    )
    event_time = (
        ak.to_numpy(arr["eventTime"]).astype(np.int64)
        if "eventTime" in branches
        else None
    )
    event_time_ns = (
        ak.to_numpy(arr["eventTimeNSOffset"]).astype(np.int64)
        if "eventTimeNSOffset" in branches
        else None
    )
    bcid = (
        ak.to_numpy(arr["BCID"]).astype(np.int64)
        if "BCID" in branches
        else None
    )
    has_5tuple = (
        "run" in branches
        and "eventID" in branches
        and event_time is not None
        and event_time_ns is not None
        and bcid is not None
    )
    # Check event-key uniqueness using full 5-tuple (run, eventID, eventTime, eventTimeNSOffset, BCID)
    # when present (NtupleDumperAlg.cxx:456-460), falling back cleanly to (run, eventID).
    n_dup_event_ids = 0
    if has_5tuple:
        event_key_fields = list(REAL_DATA_EVENT_ID_BRANCHES)
    else:
        event_key_fields = ["run", "eventID"]
    if n_evt > 0:
        if has_5tuple:
            ev_keys_u = np.empty(
                n_evt,
                dtype=[("r", "<i8"), ("e", "<i8"), ("t", "<i8"), ("tns", "<i8"), ("b", "<i8")],
            )
            ev_keys_u["r"] = run_number
            ev_keys_u["e"] = event_id
            ev_keys_u["t"] = event_time
            ev_keys_u["tns"] = event_time_ns
            ev_keys_u["b"] = bcid
        else:
            ev_keys_u = np.empty(n_evt, dtype=[("r", "<i8"), ("e", "<i8")])
            ev_keys_u["r"] = run_number
            ev_keys_u["e"] = event_id
        n_dup_event_ids = int(n_evt - np.unique(ev_keys_u).size)

    if "Track_p0" in branches:
        counts = ak.to_numpy(ak.num(arr["Track_p0"])).astype(np.int32)
    else:
        counts = np.zeros(n_evt, dtype=np.int32)

    n_long = (
        ak.to_numpy(arr["longTracks"]).astype(np.int32)
        if "longTracks" in branches
        else counts.copy()
    )
    prop_err = (
        ak.to_numpy(arr["Track_PropagationError"]).astype(np.int32)
        if "Track_PropagationError" in branches
        else np.zeros(n_evt, dtype=np.int32)
    )

    trk_evt_idx = np.repeat(np.arange(n_evt, dtype=np.int32), counts)
    trk_src_entry = np.repeat(source_entry, counts)
    trk_run_number = np.repeat(run_number, counts)
    trk_event_id = np.repeat(event_id, counts)
    n_trk = int(trk_evt_idx.size)

    # Candidate index (0..counts[i]-1) within each event for exact track alignment
    if n_trk > 0:
        offsets = np.repeat(np.cumsum(counts) - counts, counts)
        trk_cand_idx = (np.arange(n_trk, dtype=np.int32) - offsets).astype(np.int32)
    else:
        trk_cand_idx = np.empty(0, dtype=np.int32)

    branch_length_mismatches: dict[str, dict[str, int]] = {}

    def _flat(name: str, default: float = math.nan, dtype=np.float64) -> np.ndarray:
        if name not in branches or n_trk == 0:
            return np.full(n_trk, default, dtype=dtype)
        a = arr[name]
        c_a = ak.to_numpy(ak.num(a)).astype(np.int32)
        if np.array_equal(c_a, counts):
            return ak.to_numpy(ak.flatten(a)).astype(dtype)
        # NEVER truncate or flatten misaligned branches onto longTracks (fixes N-03)!
        branch_length_mismatches[name] = {
            "n_mismatched_events": int(np.sum(c_a != counts)),
            "total_branch_entries": int(np.sum(c_a)),
            "total_selected_tracks": int(n_trk),
        }
        return np.full(n_trk, default, dtype=dtype)

    x0 = _flat("Track_x0")
    y0 = _flat("Track_y0")
    z0 = _flat("Track_z0")
    px0 = _flat("Track_px0")
    py0 = _flat("Track_py0")
    pz0 = _flat("Track_pz0")
    p0 = _flat("Track_p0")

    charge = _flat("Track_charge")
    chi2 = _flat("Track_Chi2")
    ndof = _flat("Track_nDoF")
    nlayers = _flat("Track_nLayers", -1, np.int32)
    nmeas = _flat("Track_nMeasurements", -1, np.int32)
    st0 = _flat("Track_InStation0", 0, np.int32)
    st1 = _flat("Track_InStation1", 0, np.int32)
    st2 = _flat("Track_InStation2", 0, np.int32)
    st3 = _flat("Track_InStation3", 0, np.int32)
    rmax = _flat("Track_r_atMaxRadius")
    t_bc = _flat("t_barcode", -1, np.int64)
    t_pur = _flat("t_truthHitRatio", 0.0, np.float64)

    # Vectorized truth particle table matching using exact structured int64 keys (no 32-bit wrap!)
    truth_evt_idx = np.empty(0, dtype=np.int32)
    truth_src_entry = np.empty(0, dtype=np.int64)
    truth_run_number = np.empty(0, dtype=np.int64)
    truth_event_id = np.empty(0, dtype=np.int64)
    truth_bc = np.empty(0, dtype=np.int64)
    truth_pdg = np.empty(0, dtype=np.int32)
    truth_p = np.empty(0, dtype=np.float64)
    truth_px = np.empty(0, dtype=np.float64)
    truth_py = np.empty(0, dtype=np.float64)
    truth_pz = np.empty(0, dtype=np.float64)
    truth_fid = np.empty(0, dtype=np.int8)
    truth_q = np.empty(0, dtype=np.float64)

    matched_truth_idx = np.full(n_trk, -1, dtype=np.int64)
    if "truth_barcode" in branches and "truth_P" in branches:
        tcounts = ak.to_numpy(ak.num(arr["truth_barcode"])).astype(np.int32)
        truth_evt_idx = np.repeat(np.arange(n_evt, dtype=np.int32), tcounts)
        truth_src_entry = np.repeat(source_entry, tcounts)
        truth_run_number = np.repeat(run_number, tcounts)
        truth_event_id = np.repeat(event_id, tcounts)
        truth_bc = ak.to_numpy(ak.flatten(arr["truth_barcode"])).astype(np.int64)
        truth_pdg = ak.to_numpy(ak.flatten(arr["truth_pdg"])).astype(np.int32)
        truth_p = ak.to_numpy(ak.flatten(arr["truth_P"])).astype(np.float64)
        truth_px = ak.to_numpy(ak.flatten(arr["truth_px"])).astype(np.float64)
        truth_py = ak.to_numpy(ak.flatten(arr["truth_py"])).astype(np.float64)
        truth_pz = ak.to_numpy(ak.flatten(arr["truth_pz"])).astype(np.float64)
        truth_fid = (
            ak.to_numpy(ak.flatten(arr["truth_isFiducial"])).astype(np.int8)
            if "truth_isFiducial" in branches
            else np.ones(truth_bc.size, dtype=np.int8)
        )
        truth_q = _pdg_charge(truth_pdg)

        if truth_bc.size > 0 and n_trk > 0:
            pair_dt = np.dtype([("ev", "<i8"), ("bc", "<i8")])
            t_keys = np.empty(truth_bc.size, dtype=pair_dt)
            t_keys["ev"] = truth_evt_idx.astype(np.int64)
            t_keys["bc"] = truth_bc
            order = np.argsort(t_keys, kind="mergesort")
            s_keys = t_keys[order]

            q_valid = (t_bc > 0) & (t_pur >= MIN_PURITY)
            q_keys = np.empty(n_trk, dtype=pair_dt)
            q_keys["ev"] = trk_evt_idx.astype(np.int64)
            q_keys["bc"] = np.where(q_valid, t_bc, -1)
            pos = np.searchsorted(s_keys, q_keys)
            in_bounds = pos < s_keys.size
            safe_pos = np.where(in_bounds, pos, 0)
            hit = q_valid & in_bounds & (s_keys[safe_pos] == q_keys)
            matched_truth_idx = np.where(hit, order[safe_pos], -1)

    m_ok = matched_truth_idx >= 0
    # Separate high-purity secondaries (not in truth_barcode table) from low-purity fakes (N-10)
    is_hp_secondary = (t_bc > 0) & (t_pur >= MIN_PURITY) & (~m_ok)

    safe_m = np.where(m_ok, matched_truth_idx, 0)
    trk_p_true = np.where(m_ok, truth_p[safe_m], math.nan) if truth_p.size else np.full(n_trk, math.nan)
    trk_q_true = np.where(m_ok, truth_q[safe_m], math.nan) if truth_q.size else np.full(n_trk, math.nan)
    trk_pdg_true = np.where(m_ok, truth_pdg[safe_m], 0) if truth_pdg.size else np.zeros(n_trk, dtype=np.int32)
    trk_tx_true = (
        np.where(m_ok & (np.abs(truth_pz[safe_m]) > 1e-9), truth_px[safe_m] / truth_pz[safe_m], math.nan)
        if truth_pz.size
        else np.full(n_trk, math.nan)
    )
    trk_ty_true = (
        np.where(m_ok & (np.abs(truth_pz[safe_m]) > 1e-9), truth_py[safe_m] / truth_pz[safe_m], math.nan)
        if truth_pz.size
        else np.full(n_trk, math.nan)
    )

    out: dict[str, np.ndarray] = {
        "evt_source_entry": source_entry,
        "evt_run_number": run_number,
        "evt_event_id": event_id,
        "evt_n_long": n_long,
        "evt_prop_err": prop_err,
        "trk_evt_idx": trk_evt_idx,
        "trk_cand_idx": trk_cand_idx,
        "trk_source_entry": trk_src_entry,
        "trk_run_number": trk_run_number,
        "trk_event_id": trk_event_id,
        "trk_x0": x0,
        "trk_y0": y0,
        "trk_z0": z0,
        "trk_px0": px0,
        "trk_py0": py0,
        "trk_pz0": pz0,
        "trk_p0": p0,
        "trk_charge": charge,
        "trk_chi2": chi2,
        "trk_ndof": ndof,
        "trk_nlayers": nlayers,
        "trk_nmeas": nmeas,
        "trk_st0": st0,
        "trk_st1": st1,
        "trk_st2": st2,
        "trk_st3": st3,
        "trk_rmax": rmax,
        "trk_t_barcode": t_bc,
        "trk_t_purity": t_pur,
        "trk_matched": m_ok.astype(np.int8),
        "trk_is_hp_secondary": is_hp_secondary.astype(np.int8),
        "trk_p_true": trk_p_true,
        "trk_q_true": trk_q_true,
        "trk_pdg_true": trk_pdg_true,
        "trk_tx_true": trk_tx_true,
        "trk_ty_true": trk_ty_true,
        "truth_evt_idx": truth_evt_idx,
        "truth_source_entry": truth_src_entry,
        "truth_run_number": truth_run_number,
        "truth_event_id": truth_event_id,
        "truth_barcode": truth_bc,
        "truth_pdg": truth_pdg,
        "truth_p": truth_p,
        "truth_px": truth_px,
        "truth_py": truth_py,
        "truth_pz": truth_pz,
        "truth_q": truth_q,
        "truth_fid": truth_fid,
    }

    for downstream in ("x1", "y1", "z1", "px1", "py1", "pz1", "p1"):
        bname = f"Track_{downstream}"
        if bname in branches:
            out[f"trk_{downstream}"] = _flat(bname)

    for vname in VERTEX_BRANCHES:
        out[f"evt_{vname}"] = (
            ak.to_numpy(arr[vname]).astype(np.float64)
            if vname in branches
            else np.full(n_evt, math.nan)
        )

    out["evt_valid_poca"] = (
        np.isfinite(out["evt_vertex_chi2"])
        & (out["evt_vertex_chi2"] >= 0.0)
        & np.isfinite(out["evt_vertex_x"])
        & np.isfinite(out["evt_vertex_y"])
        & np.isfinite(out["evt_vertex_z"])
        & (np.abs(out["evt_vertex_z"]) < 1e4)
    ).astype(np.int8)

    present_pixelps: list[str] = []
    for tgt in EXTRAP_TARGETS + PIXELPS_TARGETS:
        for q in ("X", "Y", "ThetaX", "ThetaY"):
            bname = f"Track_{q}_at{tgt}"
            if bname in branches:
                out[f"trk_{q}_at{tgt}"] = _flat(bname)
        if f"Track_X_at{tgt}" in branches and f"Track_Y_at{tgt}" in branches and tgt in PIXELPS_TARGETS:
            present_pixelps.append(tgt)

    if event_time is not None:
        out["evt_event_time"] = event_time
        out["trk_event_time"] = np.repeat(event_time, counts)
    if event_time_ns is not None:
        out["evt_event_time_ns"] = event_time_ns
        out["trk_event_time_ns"] = np.repeat(event_time_ns, counts)
    if bcid is not None:
        out["evt_bcid"] = bcid
        out["trk_bcid"] = np.repeat(bcid, counts)

    for cb in cov_branches:
        out[f"trk_cov_{cb}"] = _flat(cb)

    diag = {
        "n_events": n_evt,
        "is_filtered": bool(is_filtered),
        "n_duplicate_event_ids": n_dup_event_ids,
        "event_key_fields": event_key_fields,
        "has_5tuple_event_key": bool(has_5tuple),
        "branch_length_mismatches": branch_length_mismatches,
        "n_valid_poca": int(np.sum(out["evt_valid_poca"] == 1)),
        "n_hp_secondaries": int(np.sum(is_hp_secondary)),
        "present_pixelps_targets": present_pixelps,
        "cov_branches": cov_branches,
        "n_real_cov_branches": len(cov_branches),
        "cov_status": "measured" if len(cov_branches) > 0 else "not_in_ntuple",
    }
    return out, diag


def _extract_overlay_tree(root_path: Path) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Vectorized extraction of 2-track overlay efficiency & 16 mm crater profile."""
    with uproot.open(root_path) as f:
        tree = _find_tree(f)
        avail = set(tree.keys())
        wanted = [
            "run", "eventID", "longTracks",
            "og_Track_x0", "og_Track_y0", "og_Track_z0",
            "og_Track_x1", "og_Track_y1", "og_Track_z1",
            "Track_x0", "Track_y0", "Track_z0",
            "Track_x1", "Track_y1", "Track_z1",
            "Track_Chi2", "Track_nDoF",
        ]
        branches = [b for b in wanted if b in avail]
        arr = tree.arrays(branches, library="ak")

    n_evt = int(len(arr["longTracks"])) if "longTracks" in branches else 0
    lt = ak.to_numpy(arr["longTracks"]).astype(np.int32) if "longTracks" in branches else np.zeros(0, dtype=np.int32)
    run_number = ak.to_numpy(arr["run"]).astype(np.int64) if "run" in branches else np.zeros(n_evt, dtype=np.int64)
    event_id = ak.to_numpy(arr["eventID"]).astype(np.int64) if "eventID" in branches else np.arange(n_evt, dtype=np.int64)

    # Verify length == 2 on EVERY og branch before indexing into dense NumPy array
    has_og2 = np.ones(n_evt, dtype=bool) if ("og_Track_x0" in branches and "og_Track_y0" in branches) else np.zeros(n_evt, dtype=bool)
    if np.any(has_og2):
        has_og2 &= (ak.to_numpy(ak.num(arr["og_Track_x0"])) == 2) & (ak.to_numpy(ak.num(arr["og_Track_y0"])) == 2)

    abs_dy0 = np.full(n_evt, math.nan)
    abs_dx0 = np.full(n_evt, math.nan)
    dr1 = np.full(n_evt, math.nan)
    og_x0_0 = np.full(n_evt, math.nan)
    og_y0_0 = np.full(n_evt, math.nan)
    og_x0_1 = np.full(n_evt, math.nan)
    og_y0_1 = np.full(n_evt, math.nan)
    if np.any(has_og2):
        idx2 = np.nonzero(has_og2)[0]
        oy0 = ak.to_numpy(arr["og_Track_y0"][idx2])
        ox0 = ak.to_numpy(arr["og_Track_x0"][idx2])
        abs_dy0[idx2] = np.abs(oy0[:, 0] - oy0[:, 1])
        abs_dx0[idx2] = np.abs(ox0[:, 0] - ox0[:, 1])
        og_x0_0[idx2] = ox0[:, 0]
        og_y0_0[idx2] = oy0[:, 0]
        og_x0_1[idx2] = ox0[:, 1]
        og_y0_1[idx2] = oy0[:, 1]
        if "og_Track_x1" in branches and "og_Track_y1" in branches:
            m_og1 = has_og2 & (ak.to_numpy(ak.num(arr["og_Track_x1"])) == 2) & (ak.to_numpy(ak.num(arr["og_Track_y1"])) == 2)
            if np.any(m_og1):
                idx1 = np.nonzero(m_og1)[0]
                ox1 = ak.to_numpy(arr["og_Track_x1"][idx1])
                oy1 = ak.to_numpy(arr["og_Track_y1"][idx1])
                dr1[idx1] = np.hypot(ox1[:, 0] - ox1[:, 1], oy1[:, 0] - oy1[:, 1])

    # Exact Pawan c2R cut (matching overlay_analyze.cpp:578-584) with full branch-length verification
    pass_c2r = np.zeros(n_evt, dtype=np.int8)
    req_c2r = ("Track_Chi2", "Track_nDoF", "Track_x0", "Track_y0", "Track_x1", "Track_y1")
    if n_evt > 0 and all(b in branches for b in req_c2r):
        m2 = lt == 2
        for b in req_c2r:
            m2 &= ak.to_numpy(ak.num(arr[b])) == 2
        if np.any(m2):
            i2 = np.nonzero(m2)[0]
            c2 = ak.to_numpy(arr["Track_Chi2"][i2])
            nd = ak.to_numpy(arr["Track_nDoF"][i2])
            x0 = ak.to_numpy(arr["Track_x0"][i2])
            y0 = ak.to_numpy(arr["Track_y0"][i2])
            x1 = ak.to_numpy(arr["Track_x1"][i2])
            y1 = ak.to_numpy(arr["Track_y1"][i2])
            r0 = np.hypot(x0, y0)
            r1 = np.hypot(x1, y1)
            ok = (nd > 0) & ((c2 / np.where(nd > 0, nd, 1.0)) <= 25.0) & (r0 < 95.0) & (r1 < 95.0)
            pass_c2r[i2] = np.all(ok, axis=1).astype(np.int8)

    crater = (abs_dy0 >= 12.5) & (abs_dy0 <= 18.5)
    small_dy0 = abs_dy0 < 2.0
    small_dr1 = dr1 < 5.0
    plateau = (dr1 >= 30.0) & (dr1 <= 70.0)

    def _eff(mask: np.ndarray) -> dict[str, Any]:
        den = int(np.sum(mask))
        num = int(np.sum(pass_c2r[mask] == 1)) if den > 0 else 0
        return {"den": den, "num": num, "eff_pct": (100.0 * num / den) if den > 0 else math.nan}

    stats = {
        "n_events": n_evt,
        "global_c2r": _eff(np.ones(n_evt, dtype=bool)),
        "crater_12p5_18p5": _eff(crater),
        "small_dY0_lt2": _eff(small_dy0),
        "small_dR1_lt5": _eff(small_dr1),
        "plateau_dR1_30_70": _eff(plateau),
        "lt0_frac_pct": float(100.0 * np.mean(lt == 0)) if n_evt else math.nan,
        "lt1_frac_pct": float(100.0 * np.mean(lt == 1)) if n_evt else math.nan,
        "lt2_frac_pct": float(100.0 * np.mean(lt == 2)) if n_evt else math.nan,
        "ltge3_frac_pct": float(100.0 * np.mean(lt >= 3)) if n_evt else math.nan,
    }
    arrays = {
        "evt_run_number": run_number,
        "evt_event_id": event_id,
        "evt_lt": lt,
        "evt_pass_c2r": pass_c2r,
        "evt_abs_dy0": abs_dy0,
        "evt_abs_dx0": abs_dx0,
        "evt_dr1": dr1,
        "evt_og_x0_0": og_x0_0,
        "evt_og_y0_0": og_y0_0,
        "evt_og_x0_1": og_x0_1,
        "evt_og_y0_1": og_y0_1,
    }
    return arrays, stats


def verify_roundtrip(
    primary: dict[str, np.ndarray],
    opposite: dict[str, np.ndarray],
    *,
    direction: str = "unspecified",
    mode: str | None = None,
    expect_poca: bool = False,
    expect_pixelps: bool = False,
    tol_pos_mm: float = 1e-4,
    tol_mom_mev: float = 1e-2,
    tol_angle: float = 1e-5,
    tol_chi2: float = 1e-4,
    tol_cov: float = 1e-4,
) -> dict[str, Any]:
    """Fail-closed cross-frame OFF<->ON roundtrip verifier.

    - Aligns events by exact `(run, source_entry, eventID)` on unfiltered MC trees,
      5-tuple `(run, eventID, eventTime, eventTimeNSOffset, BCID)` on real-data trees
      when present, or `(run, eventID)` fallback on legacy NPZs; aligns tracks with `cand_idx`.
    - Checks strict finite & sentinel (`!= 999999`) validity mask equality (NEVER `np.nanmax` hiding NaNs!).
    - Checks kinematics (`x0..p0`, `charge`, `chi2`, `ndof`, `rmax`), ALL `X/Y/ThetaX/ThetaY_at*`
      extrapolations, explicit allowlisted covariance branches if present (`cov_status="not_in_ntuple"`
      when none exist), and POCA vertices (`vertex_chi2 >= 0`, `vertex_{x,y,z}`, `vertex_p{x,y,z,}{0,1}`).
    - Classifies `roundtrip_category`: `"mc_poca"` vs `"real_data_extrap_only"` (or `"mc_extrap_only"`).
    - FAILS if `n_compared_extrap == 0` or if `expect_poca` and `n_valid_poca_common == 0`!
    """
    failures: list[str] = []

    def _has_5tuple_ev(d: dict[str, np.ndarray]) -> bool:
        return (
            "evt_event_time" in d
            and "evt_event_time_ns" in d
            and "evt_bcid" in d
        )

    use_unfiltered = (
        int(primary["evt_event_id"].size) > 0
        and int(opposite["evt_event_id"].size) > 0
        and "evt_source_entry" in primary
        and "evt_source_entry" in opposite
        and bool(np.all(primary["evt_source_entry"] >= 0))
        and bool(np.all(opposite["evt_source_entry"] >= 0))
    )
    use_5tuple = (not use_unfiltered) and _has_5tuple_ev(primary) and _has_5tuple_ev(opposite)
    if use_unfiltered:
        event_key_fields = ["run", "source_entry", "eventID"]
    elif use_5tuple:
        event_key_fields = list(REAL_DATA_EVENT_ID_BRANCHES)
    else:
        event_key_fields = ["run", "eventID"]

    def _ev_keys(d: dict[str, np.ndarray]) -> np.ndarray:
        n = int(d["evt_event_id"].size)
        runs = d.get("evt_run_number", np.zeros(n, dtype=np.int64))
        evts = d["evt_event_id"]
        if use_unfiltered:
            src = d["evt_source_entry"]
            dt = np.dtype([("r", "<i8"), ("s", "<i8"), ("e", "<i8")])
            k = np.empty(n, dtype=dt)
            k["r"] = runs
            k["s"] = src
            k["e"] = evts
            return k
        if use_5tuple:
            dt = np.dtype([("r", "<i8"), ("e", "<i8"), ("t", "<i8"), ("tns", "<i8"), ("b", "<i8")])
            k = np.empty(n, dtype=dt)
            k["r"] = runs
            k["e"] = evts
            k["t"] = d["evt_event_time"]
            k["tns"] = d["evt_event_time_ns"]
            k["b"] = d["evt_bcid"]
            return k
        dt = np.dtype([("r", "<i8"), ("e", "<i8")])
        k = np.empty(n, dtype=dt)
        k["r"] = runs
        k["e"] = evts
        return k

    ek_a = _ev_keys(primary)
    ek_b = _ev_keys(opposite)
    a_ev_unique = int(np.unique(ek_a).size) == int(ek_a.size)
    b_ev_unique = int(np.unique(ek_b).size) == int(ek_b.size)
    if not (a_ev_unique and b_ev_unique):
        failures.append("duplicate_event_keys_in_roundtrip")

    ord_a = np.argsort(ek_a, kind="mergesort")
    ord_b = np.argsort(ek_b, kind="mergesort")
    ev_keys_match = bool(
        ek_a.size == ek_b.size
        and a_ev_unique
        and b_ev_unique
        and np.array_equal(ek_a[ord_a], ek_b[ord_b])
    )
    if not ev_keys_match:
        failures.append(f"event_key_mismatch(n_a={ek_a.size},n_b={ek_b.size})")

    # Track-level alignment by (event_key, trk_cand_idx)
    def _trk_keys(d: dict[str, np.ndarray]) -> np.ndarray:
        n = int(d["trk_p0"].size)
        runs = d.get("trk_run_number", np.zeros(n, dtype=np.int64))
        evts = d.get("trk_event_id", np.zeros(n, dtype=np.int64))
        cand = d.get("trk_cand_idx", np.arange(n, dtype=np.int32)).astype(np.int64)
        if use_unfiltered:
            src = d.get("trk_source_entry", np.full(n, -1, dtype=np.int64))
            dt = np.dtype([("r", "<i8"), ("s", "<i8"), ("e", "<i8"), ("c", "<i8")])
            k = np.empty(n, dtype=dt)
            k["r"] = runs
            k["s"] = src
            k["e"] = evts
            k["c"] = cand
            return k
        if use_5tuple:
            eidx = d.get("trk_evt_idx")
            if "trk_event_time" in d:
                tt = d["trk_event_time"]
                ttns = d["trk_event_time_ns"]
                tb = d["trk_bcid"]
            elif eidx is not None and n > 0:
                ei = eidx.astype(np.int64)
                tt = d["evt_event_time"][ei]
                ttns = d["evt_event_time_ns"][ei]
                tb = d["evt_bcid"][ei]
            else:
                tt = np.zeros(n, dtype=np.int64)
                ttns = np.zeros(n, dtype=np.int64)
                tb = np.zeros(n, dtype=np.int64)
            dt = np.dtype([("r", "<i8"), ("e", "<i8"), ("t", "<i8"), ("tns", "<i8"), ("b", "<i8"), ("c", "<i8")])
            k = np.empty(n, dtype=dt)
            k["r"] = runs
            k["e"] = evts
            k["t"] = tt
            k["tns"] = ttns
            k["b"] = tb
            k["c"] = cand
            return k
        dt = np.dtype([("r", "<i8"), ("e", "<i8"), ("c", "<i8")])
        k = np.empty(n, dtype=dt)
        k["r"] = runs
        k["e"] = evts
        k["c"] = cand
        return k

    tk_a = _trk_keys(primary)
    tk_b = _trk_keys(opposite)
    ta_unique = int(np.unique(tk_a).size) == int(tk_a.size)
    tb_unique = int(np.unique(tk_b).size) == int(tk_b.size)
    tord_a = np.argsort(tk_a, kind="mergesort")
    tord_b = np.argsort(tk_b, kind="mergesort")
    same_track_keys = bool(
        tk_a.size == tk_b.size
        and ta_unique
        and tb_unique
        and np.array_equal(tk_a[tord_a], tk_b[tord_b])
    )
    if not same_track_keys:
        failures.append(f"track_key_mismatch(n_a={tk_a.size},n_b={tk_b.size})")
    if tk_a.size == 0 or tk_b.size == 0:
        failures.append("zero_tracks_in_roundtrip")

    def _strict_diff(a: np.ndarray, b: np.ndarray, sentinel: float | None = None) -> tuple[float, int, int]:
        """Return (max_abs_diff_on_valid, n_mask_mismatches, n_valid_compared)."""
        va = np.isfinite(a)
        vb = np.isfinite(b)
        if sentinel is not None:
            va &= np.abs(a) < sentinel
            vb &= np.abs(b) < sentinel
        mask_mis = int(np.sum(va != vb))
        both = va & vb
        n_both = int(np.sum(both))
        if n_both == 0:
            return (math.nan, mask_mis, 0)
        return (float(np.max(np.abs(a[both] - b[both]))), mask_mis, n_both)

    if expect_poca:
        roundtrip_category = "mc_poca"
    elif mode is not None and mode.startswith("mc_"):
        roundtrip_category = "mc_extrap_only"
    else:
        roundtrip_category = "real_data_extrap_only"

    rt: dict[str, Any] = {
        "direction": direction,
        "roundtrip_category": roundtrip_category,
        "poca_applicable": bool(expect_poca),
        "event_key_fields": event_key_fields,
        "event_keys_match": ev_keys_match,
        "same_track_count": bool(tk_a.size == tk_b.size),
        "same_track_keys": same_track_keys,
        "n_events_primary": int(ek_a.size),
        "n_events_opposite": int(ek_b.size),
        "n_tracks_primary": int(tk_a.size),
        "n_tracks_opposite": int(tk_b.size),
        "n_mask_mismatches": 0,
        "n_compared_extrap": 0,
        "max_abs_extrap_mm": math.nan,
        "max_abs_extrap_theta": math.nan,
        "n_real_cov_branches": 0,
        "n_compared_cov": 0,
        "max_abs_cov": math.nan,
        "cov_status": "not_in_ntuple",
        "n_valid_poca_primary": 0,
        "n_valid_poca_opposite": 0,
        "n_valid_poca_common": 0,
        "n_poca_mask_mismatches": 0,
        "max_abs_dvtx_x_mm": math.nan,
        "max_abs_dvtx_y_mm": math.nan,
        "max_abs_dvtx_z_mm": math.nan,
        "max_abs_dvtx_chi2": math.nan,
        "max_abs_dvtx_p_mev": math.nan,
        "expect_poca": bool(expect_poca),
        "expect_pixelps": bool(expect_pixelps),
        "pixelps_targets_checked": [],
    }

    if same_track_keys and tk_a.size > 0:
        kin_checks = (
            ("trk_x0", "max_abs_dx0_mm", tol_pos_mm),
            ("trk_y0", "max_abs_dy0_mm", tol_pos_mm),
            ("trk_z0", "max_abs_dz0_mm", tol_pos_mm),
            ("trk_px0", "max_abs_dpx0_mev", tol_mom_mev),
            ("trk_py0", "max_abs_dpy0_mev", tol_mom_mev),
            ("trk_pz0", "max_abs_dpz0_mev", tol_mom_mev),
            ("trk_p0", "max_abs_dp0_mev", tol_mom_mev),
            ("trk_charge", "max_abs_dcharge", 0.0),
            ("trk_chi2", "max_abs_dchi2", tol_chi2),
            ("trk_ndof", "max_abs_dndof", 0.0),
            ("trk_rmax", "max_abs_drmax_mm", tol_pos_mm),
        )
        for k, out_k, tol in kin_checks:
            if k in primary and k in opposite:
                dmax, mmis, ncmp = _strict_diff(primary[k][tord_a], opposite[k][tord_b])
                rt[out_k] = dmax
                rt["n_mask_mismatches"] += mmis
                if mmis > 0:
                    failures.append(f"mask_mismatch:{k}({mmis})")
                if ncmp == 0 or not math.isfinite(dmax) or dmax > tol:
                    failures.append(f"kin_exceed:{k}(max={dmax},ncmp={ncmp})")

        # Extrapolations (X, Y, ThetaX, ThetaY) across standard + PixelPreshower targets
        max_ex_pos = -1.0
        max_ex_th = -1.0
        n_ex_pos_total = 0
        n_ex_th_total = 0
        checked_pixelps: list[str] = []
        for tgt in EXTRAP_TARGETS + PIXELPS_TARGETS:
            tgt_valid_cnt = 0
            for q in ("X", "Y", "ThetaX", "ThetaY"):
                bk = f"trk_{q}_at{tgt}"
                if bk in primary and bk in opposite:
                    dmax, mmis, ncmp = _strict_diff(
                        primary[bk][tord_a], opposite[bk][tord_b], sentinel=EXTRAP_SENTINEL
                    )
                    rt["n_mask_mismatches"] += mmis
                    if mmis > 0:
                        failures.append(f"extrap_mask_mismatch:{bk}({mmis})")
                    if ncmp > 0 and math.isfinite(dmax):
                        if q in ("X", "Y"):
                            max_ex_pos = max(max_ex_pos, dmax)
                            n_ex_pos_total += ncmp
                            tgt_valid_cnt += ncmp
                        else:
                            max_ex_th = max(max_ex_th, dmax)
                            n_ex_th_total += ncmp
            if tgt in PIXELPS_TARGETS and tgt_valid_cnt > 0:
                checked_pixelps.append(tgt)

        rt["n_compared_extrap"] = n_ex_pos_total
        rt["max_abs_extrap_mm"] = max_ex_pos if n_ex_pos_total > 0 else math.nan
        rt["max_abs_extrap_theta"] = max_ex_th if n_ex_th_total > 0 else math.nan
        rt["pixelps_targets_checked"] = checked_pixelps

        if n_ex_pos_total == 0:
            failures.append("zero_comparable_extrapolations")
        elif max_ex_pos > tol_pos_mm:
            failures.append(f"extrap_pos_exceed(max={max_ex_pos})")
        if n_ex_th_total > 0 and max_ex_th > tol_angle:
            failures.append(f"extrap_theta_exceed(max={max_ex_th})")

        if expect_pixelps:
            missing_pps = [t for t in PIXELPS_TARGETS if t not in checked_pixelps]
            if missing_pps:
                failures.append(f"missing_pixelps_targets({','.join(missing_pps)})")

        # Covariance branches if present in both ntuples (strict explicit allowlist only!)
        cov_keys = sorted(k for k in primary if k.startswith("trk_cov_") and k in opposite)
        max_cov = -1.0
        n_cov = 0
        for ck in cov_keys:
            dmax, mmis, ncmp = _strict_diff(primary[ck][tord_a], opposite[ck][tord_b])
            rt["n_mask_mismatches"] += mmis
            if mmis > 0:
                failures.append(f"cov_mask_mismatch:{ck}({mmis})")
            if ncmp > 0 and math.isfinite(dmax):
                max_cov = max(max_cov, dmax)
                n_cov += ncmp
        rt["n_real_cov_branches"] = len(cov_keys)
        rt["n_compared_cov"] = n_cov
        rt["max_abs_cov"] = max_cov if n_cov > 0 else math.nan
        rt["cov_status"] = "measured" if len(cov_keys) > 0 else "not_in_ntuple"
        if n_cov > 0 and max_cov > tol_cov:
            failures.append(f"cov_exceed(max={max_cov})")

    # Event-level POCA vertex roundtrip verification (strict validity mask + coordinates + momenta)
    if ev_keys_match and ek_a.size > 0 and "evt_vertex_chi2" in primary and "evt_vertex_chi2" in opposite:
        def _valid_poca(d: dict[str, np.ndarray], order: np.ndarray) -> np.ndarray:
            c2 = d["evt_vertex_chi2"][order]
            vx = d["evt_vertex_x"][order]
            vy = d["evt_vertex_y"][order]
            vz = d["evt_vertex_z"][order]
            return (
                np.isfinite(c2) & (c2 >= 0.0)
                & np.isfinite(vx) & np.isfinite(vy) & np.isfinite(vz)
                & (np.abs(vz) < 1e4)
            )

        vp_a = _valid_poca(primary, ord_a)
        vp_b = _valid_poca(opposite, ord_b)
        poca_mis = int(np.sum(vp_a != vp_b))
        vp_both = vp_a & vp_b
        n_poca_common = int(np.sum(vp_both))
        rt["n_valid_poca_primary"] = int(np.sum(vp_a))
        rt["n_valid_poca_opposite"] = int(np.sum(vp_b))
        rt["n_valid_poca_common"] = n_poca_common
        rt["n_poca_mask_mismatches"] = poca_mis
        if poca_mis > 0:
            failures.append(f"poca_validity_mask_mismatch({poca_mis})")
        if expect_poca and n_poca_common == 0:
            failures.append("zero_valid_poca_vertices")
        if n_poca_common > 0:
            for vk, out_k, tol in (
                ("evt_vertex_x", "max_abs_dvtx_x_mm", tol_pos_mm),
                ("evt_vertex_y", "max_abs_dvtx_y_mm", tol_pos_mm),
                ("evt_vertex_z", "max_abs_dvtx_z_mm", tol_pos_mm),
                ("evt_vertex_chi2", "max_abs_dvtx_chi2", tol_chi2),
            ):
                dmax, mmis, ncmp = _strict_diff(primary[vk][ord_a][vp_both], opposite[vk][ord_b][vp_both])
                rt[out_k] = dmax
                rt["n_poca_mask_mismatches"] += mmis
                if mmis > 0 or ncmp == 0 or not math.isfinite(dmax) or dmax > tol:
                    failures.append(f"poca_exceed:{vk}(max={dmax},mmis={mmis})")
            max_vp = -1.0
            n_vp = 0
            has_vp_branches = False
            for vpk in (
                "evt_vertex_px0", "evt_vertex_py0", "evt_vertex_pz0", "evt_vertex_p0",
                "evt_vertex_px1", "evt_vertex_py1", "evt_vertex_pz1", "evt_vertex_p1",
            ):
                if vpk in primary and vpk in opposite:
                    has_vp_branches = True
                    dmax, mmis, ncmp = _strict_diff(
                        primary[vpk][ord_a][vp_both], opposite[vpk][ord_b][vp_both]
                    )
                    rt["n_poca_mask_mismatches"] += mmis
                    if mmis > 0:
                        failures.append(f"poca_mom_mask_mismatch:{vpk}({mmis})")
                    if ncmp > 0 and math.isfinite(dmax):
                        max_vp = max(max_vp, dmax)
                        n_vp += ncmp
            rt["n_compared_vtx_p"] = n_vp
            rt["max_abs_dvtx_p_mev"] = max_vp if n_vp > 0 else math.nan
            if expect_poca and has_vp_branches and n_vp == 0:
                failures.append("zero_comparable_poca_momenta")
            elif n_vp > 0 and max_vp > tol_mom_mev:
                failures.append(f"poca_mom_exceed(max={max_vp})")
    elif expect_poca:
        failures.append("missing_poca_branches")

    rt["roundtrip_pass"] = len(failures) == 0
    rt["failure_reasons"] = failures
    return rt


def compute_frame_sanity(arr: dict[str, np.ndarray]) -> dict[str, Any]:
    """Compute per-direction coordinate-frame sanity metrics (catches (z,y,-x) swaps & sentinel blowups)."""
    n_trk = int(arr["trk_p0"].size) if "trk_p0" in arr else 0
    if n_trk == 0:
        return {
            "n_tracks": 0,
            "median_abs_x0_mm": math.nan,
            "median_abs_y0_mm": math.nan,
            "median_abs_z0_mm": math.nan,
            "frac_rmax_lt_95": math.nan,
            "n_extrap_x_branches": 0,
            "frac_all_extrap_sentinel": None,
        }

    def _med_abs(key: str) -> float:
        if key not in arr:
            return math.nan
        v = arr[key]
        fin = v[np.isfinite(v)]
        return float(np.median(np.abs(fin))) if fin.size > 0 else math.nan

    if "trk_rmax" in arr and arr["trk_rmax"].size == n_trk:
        rm = arr["trk_rmax"]
        frac_r95 = float(np.mean(np.isfinite(rm) & (rm < 95.0)))
    else:
        frac_r95 = math.nan

    x_cols = [
        arr[f"trk_X_at{tgt}"]
        for tgt in EXTRAP_TARGETS + PIXELPS_TARGETS
        if f"trk_X_at{tgt}" in arr and arr[f"trk_X_at{tgt}"].size == n_trk
    ]
    if x_cols:
        all_sent = np.ones(n_trk, dtype=bool)
        for col in x_cols:
            all_sent &= (~np.isfinite(col)) | (np.abs(col) >= EXTRAP_SENTINEL)
        frac_sent: float | None = float(np.mean(all_sent))
    else:
        frac_sent = None

    return {
        "n_tracks": n_trk,
        "median_abs_x0_mm": _med_abs("trk_x0"),
        "median_abs_y0_mm": _med_abs("trk_y0"),
        "median_abs_z0_mm": _med_abs("trk_z0"),
        "frac_rmax_lt_95": frac_r95,
        "n_extrap_x_branches": len(x_cols),
        "frac_all_extrap_sentinel": frac_sent,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True, choices=("mc_3st", "mc_4st", "overlay", "real_data"))
    parser.add_argument("--arm", required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--shard-tag", required=True)
    parser.add_argument("--input-file", default="")
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--nevents", type=int, default=-1)
    parser.add_argument("--phys-fwd", type=Path, required=True)
    parser.add_argument("--phys-bwd", type=Path, default=None)
    parser.add_argument("--phys-merge", type=Path, default=None)
    parser.add_argument("--phys-roundtrip-opp", "--phys-roundtrip-off", dest="phys_roundtrip_opp", type=Path, default=None)
    parser.add_argument("--roundtrip-direction", default="unspecified")
    parser.add_argument("--expect-poca-roundtrip", action="store_true")
    parser.add_argument("--expect-pixelps-roundtrip", action="store_true")
    parser.add_argument("--reco-log", type=Path, required=True)
    parser.add_argument("--log-summary", type=Path, default=None)
    parser.add_argument("--reco-time", type=Path, required=True)
    parser.add_argument("--b1-raw-ntup-rc", type=int, default=0)
    parser.add_argument("--raw-reco-cond-bug-rc", type=int, default=0)
    parser.add_argument("--raw-ntup-overflow-bug-rc", type=int, default=0)
    parser.add_argument("--setup-sh", default="", help="Arm setup.sh path for build provenance recording")
    parser.add_argument("--git-sha", default="", help="Optional explicit build git SHA (auto-read from build_manifest.json if omitted)")
    parser.add_argument("--rotated", action="store_true", help="Record whether rotated ACTS frame was active")
    parser.add_argument("--mrd-enabled", action="store_true", help="Record whether MR D all-ON mode was active")
    parser.add_argument("--mrd-switches-json", default="", help="JSON dict of individual MR D switches")
    parser.add_argument("--ablation-switches-json", default="", help="JSON dict of Part 1 B1 ablation switches")
    parser.add_argument("--reco-extra-json", default="", help="JSON list of reco_extra CLI flags")
    parser.add_argument("--ntup-extra-json", default="", help="JSON list of ntup_extra CLI flags")
    parser.add_argument("--material-map", default="", help="Optional explicit material map JSON override path")
    parser.add_argument("--ntup-readout-mode", default="", help="Ntuple readout mode (native, inject_b1_rot, compat_shim, overlay)")
    parser.add_argument("--ntup-readout-acts-rotation", default="", help="Whether ActsGeometryRotation was active during ntuple readout (true/false)")
    parser.add_argument("--out-npz", type=Path, required=True)
    parser.add_argument("--out-summary", type=Path, required=True)
    args = parser.parse_args()

    expected_git_sha: str | None = args.git_sha.strip() or None
    installed_manifest_git_sha: str | None = None
    if args.setup_sh:
        bm_path = Path(args.setup_sh).parent / "build_manifest.json"
        if bm_path.is_file():
            try:
                bm_data = json.loads(bm_path.read_text())
            except Exception as exc:
                print(f"ERROR: Failed to parse {bm_path}: {exc}", file=sys.stderr)
                return 6
            raw_msha = bm_data.get("git_sha") if isinstance(bm_data, dict) else None
            if not isinstance(raw_msha, str) or not sha_matches(raw_msha, raw_msha):
                print(
                    f"ERROR: Missing or invalid git_sha in {bm_path}: {raw_msha!r}",
                    file=sys.stderr,
                )
                return 6
            installed_manifest_git_sha = raw_msha.strip()
            if expected_git_sha is not None and not sha_matches(installed_manifest_git_sha, expected_git_sha):
                print(
                    f"ERROR: Installed build_manifest.json git_sha={installed_manifest_git_sha} "
                    f"does not match expected_git_sha={expected_git_sha} ({bm_path})",
                    file=sys.stderr,
                )
                return 6
    resolved_git_sha: str | None = installed_manifest_git_sha or expected_git_sha
    mrd_switches = (
        json.loads(args.mrd_switches_json)
        if args.mrd_switches_json and args.mrd_switches_json.strip() not in ("", "{}")
        else {}
    )
    ablation_switches = (
        json.loads(args.ablation_switches_json)
        if args.ablation_switches_json and args.ablation_switches_json.strip() not in ("", "{}")
        else {}
    )
    reco_extra = json.loads(args.reco_extra_json) if args.reco_extra_json and args.reco_extra_json.strip() else []
    ntup_extra = json.loads(args.ntup_extra_json) if args.ntup_extra_json and args.ntup_extra_json.strip() else []
    material_map = args.material_map.strip() or None
    ntup_readout_mode = args.ntup_readout_mode.strip() or None
    ntup_rot_raw = args.ntup_readout_acts_rotation.strip().lower()
    if ntup_rot_raw in ("true", "1", "yes"):
        ntup_readout_acts_rotation: bool | None = True
    elif ntup_rot_raw in ("false", "0", "no"):
        ntup_readout_acts_rotation = False
    else:
        ntup_readout_acts_rotation = None

    timing = parse_time_v(args.reco_time)
    if args.log_summary is not None and args.log_summary.is_file():
        log_summary_payload = json.loads(args.log_summary.read_text())
        log_stats = log_summary_payload.get("logs", {}).get("reco", parse_reco_log(args.reco_log))
        cli_status = log_summary_payload.get("cli_status", {})
        log_totals = log_summary_payload.get("totals", {})
    else:
        log_stats = parse_reco_log(args.reco_log)
        cli_status = {}
        log_totals = {
            "n_errors": log_stats.get("n_errors"),
            "n_fatals": log_stats.get("n_fatals"),
            "n_warnings": log_stats.get("n_warnings"),
            "n_python_exc": log_stats.get("n_python_exc"),
        }

    summary: dict[str, Any] = {
        "status": "ok",
        "schema_version": 3,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host": socket.getfqdn(),
        "mode": args.mode,
        "arm": args.arm,
        "dataset_id": args.dataset_id,
        "shard_tag": args.shard_tag,
        "input_file": args.input_file,
        "skip": args.skip,
        "nevents_requested": args.nevents,
        "setup_sh": args.setup_sh,
        "expected_git_sha": expected_git_sha,
        "installed_manifest_git_sha": installed_manifest_git_sha,
        "git_sha": resolved_git_sha,
        "build_git_sha": resolved_git_sha,
        "rotated": bool(args.rotated),
        "mrd_enabled": bool(args.mrd_enabled),
        "mrd_switches": mrd_switches,
        "ablation_switches": ablation_switches,
        "reco_extra": reco_extra,
        "ntup_extra": ntup_extra,
        "material_map": material_map,
        "ntup_readout_mode": ntup_readout_mode or cli_status.get("ntup_readout_mode"),
        "ntup_readout_acts_rotation": (
            ntup_readout_acts_rotation
            if ntup_readout_acts_rotation is not None
            else cli_status.get("ntup_readout_acts_rotation")
        ),
        "b1_raw_ntup_rc": args.b1_raw_ntup_rc,
        "raw_reco_cond_bug_rc": args.raw_reco_cond_bug_rc,
        "raw_ntup_overflow_bug_rc": args.raw_ntup_overflow_bug_rc,
        "cli_status": cli_status,
        "timing": timing,
        "log_stats": log_stats,
        "log_totals": log_totals,
    }

    if args.mode == "overlay":
        ov_arrays, ov_stats = _extract_overlay_tree(args.phys_fwd)
        summary["overlay_stats"] = ov_stats
        summary["n_events"] = ov_stats["n_events"]
        args.out_npz.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(args.out_npz, **ov_arrays)
    else:
        fwd, fwd_diag = _extract_mc_tree(args.phys_fwd, args.skip, args.nevents, args.mode)
        save_dict = {f"fwd_{k}": v for k, v in fwd.items()}
        summary["n_events"] = fwd_diag["n_events"]
        summary["evt_entry_is_filtered"] = fwd_diag["is_filtered"]
        summary["n_duplicate_event_ids"] = fwd_diag["n_duplicate_event_ids"]
        summary["event_key_fields"] = fwd_diag["event_key_fields"]
        summary["cov_status"] = fwd_diag["cov_status"]
        summary["n_real_cov_branches"] = fwd_diag["n_real_cov_branches"]
        summary["n_tracks_fwd"] = int(fwd["trk_p0"].size)
        summary["n_matched_fwd"] = int(np.sum(fwd["trk_matched"] == 1))
        summary["n_hp_secondaries_fwd"] = fwd_diag["n_hp_secondaries"]
        summary["n_prop_err_fwd"] = int(np.sum(fwd["evt_prop_err"] != 0))
        summary["n_valid_poca_fwd"] = fwd_diag["n_valid_poca"]
        summary["branch_length_mismatches_fwd"] = fwd_diag["branch_length_mismatches"]
        summary["present_pixelps_targets"] = fwd_diag["present_pixelps_targets"]
        fs_fwd = compute_frame_sanity(fwd)
        summary["frame_sanity_fwd"] = fs_fwd
        frame_sanity_all: dict[str, Any] = {"fwd": fs_fwd}

        if args.phys_bwd is not None and args.phys_bwd.is_file():
            bwd, bwd_diag = _extract_mc_tree(args.phys_bwd, args.skip, args.nevents, args.mode)
            for k, v in bwd.items():
                save_dict[f"bwd_{k}"] = v
            summary["n_tracks_bwd"] = int(bwd["trk_p0"].size)
            summary["n_matched_bwd"] = int(np.sum(bwd["trk_matched"] == 1))
            summary["n_valid_poca_bwd"] = bwd_diag["n_valid_poca"]
            summary["branch_length_mismatches_bwd"] = bwd_diag["branch_length_mismatches"]
            fs_bwd = compute_frame_sanity(bwd)
            summary["frame_sanity_bwd"] = fs_bwd
            frame_sanity_all["bwd"] = fs_bwd

        if args.phys_merge is not None and args.phys_merge.is_file():
            mrg, mrg_diag = _extract_mc_tree(args.phys_merge, args.skip, args.nevents, args.mode)
            for k, v in mrg.items():
                save_dict[f"merge_{k}"] = v
            summary["n_tracks_merge"] = int(mrg["trk_p0"].size)
            summary["n_matched_merge"] = int(np.sum(mrg["trk_matched"] == 1))
            summary["n_valid_poca_merge"] = mrg_diag["n_valid_poca"]
            summary["branch_length_mismatches_merge"] = mrg_diag["branch_length_mismatches"]
            fs_mrg = compute_frame_sanity(mrg)
            summary["frame_sanity_merge"] = fs_mrg
            frame_sanity_all["merge"] = fs_mrg

        summary["frame_sanity"] = frame_sanity_all

        if args.phys_roundtrip_opp is not None and args.phys_roundtrip_opp.is_file():
            opp, _ = _extract_mc_tree(args.phys_roundtrip_opp, args.skip, args.nevents, args.mode)
            rt = verify_roundtrip(
                fwd,
                opp,
                direction=args.roundtrip_direction,
                mode=args.mode,
                expect_poca=args.expect_poca_roundtrip,
                expect_pixelps=args.expect_pixelps_roundtrip,
            )
            summary["roundtrip_off_vs_on"] = rt

        args.out_npz.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(args.out_npz, **save_dict)

    atomic_write_json(args.out_summary, summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
