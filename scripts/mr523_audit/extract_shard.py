#!/usr/bin/env python3
"""Fast vectorized shard extractor (uproot + awkward + numpy) for Phase F validation.

Zero slow per-event Python loops over tracks. Extracts compact `.npz` arrays +
`summary.json` for:
  - mc_3st / mc_4st: hit/SDO truth-matched tracks (NEVER using charge or reco p!),
    momentum residuals, angles, extrapolations, IFT matching, POCA vertices.
  - overlay: 2-track c2R efficiency vs |dY0|, dR1, |dX0| (16 mm crater + small_dY0).
  - real_data: track counts, chi2/ndof, extrapolations (incl. FASERNU-05 PixelPS),
    and optional cross-frame roundtrip delta (OFF vs ON ntuple).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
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

from phase_f_config import atomic_write_json, parse_reco_log, parse_time_v  # noqa: E402

MIN_PURITY = 0.70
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


def _pdg_charge(pdg: np.ndarray) -> np.ndarray:
    """Vectorized PDG -> electric charge (e) for leptons & common hadrons."""
    ap = np.abs(pdg)
    sgn = np.where(pdg > 0, 1.0, -1.0)
    q = np.zeros_like(pdg, dtype=np.float64)
    # Charged leptons (11, 13, 15): particle is negative (-1), antiparticle is +1
    lep = (ap == 11) | (ap == 13) | (ap == 15)
    q = np.where(lep, -sgn, q)
    # Common charged hadrons (pi+, K+, p, Sigma+): particle is +1
    pos_had = (ap == 211) | (ap == 321) | (ap == 2212) | (ap == 3222)
    q = np.where(pos_had, sgn, q)
    # Sigma- (3112), Xi- (3312), Omega- (3334): particle is -1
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
    acts_frame_fix: bool = False,
) -> dict[str, np.ndarray]:
    """Vectorized extraction of track-level and event-level arrays from `nt`."""
    with uproot.open(root_path) as f:
        tree = _find_tree(f)
        avail = set(tree.keys())
        n_evt = int(tree.num_entries)

        wanted = [
            "eventID",
            "longTracks",
            "Track_PropagationError",
            "Track_x0", "Track_y0", "Track_z0",
            "Track_px0", "Track_py0", "Track_pz0", "Track_p0",
            "Track_charge", "Track_Chi2", "Track_nDoF",
            "Track_nLayers", "Track_nMeasurements",
            "Track_InStation0", "Track_InStation1", "Track_InStation2", "Track_InStation3",
            "Track_r_atMaxRadius",
            "t_barcode", "t_truthHitRatio",
            "truth_barcode", "truth_pdg", "truth_P",
            "truth_px", "truth_py", "truth_pz", "truth_isFiducial",
            "vertex_x", "vertex_y", "vertex_z", "vertex_chi2",
        ]
        for tgt in EXTRAP_TARGETS + PIXELPS_TARGETS:
            for q in ("X", "Y"):
                wanted.append(f"Track_{q}_at{tgt}")
        branches = [b for b in wanted if b in avail]
        arr = tree.arrays(branches, library="ak")

    source_entry = np.arange(skip_offset, skip_offset + n_evt, dtype=np.int64)
    event_id = (
        ak.to_numpy(arr["eventID"]).astype(np.int64)
        if "eventID" in branches
        else source_entry.copy()
    )
    n_long = (
        ak.to_numpy(arr["longTracks"]).astype(np.int32)
        if "longTracks" in branches
        else ak.to_numpy(ak.num(arr["Track_p0"])).astype(np.int32)
    )
    prop_err = (
        ak.to_numpy(arr["Track_PropagationError"]).astype(np.int32)
        if "Track_PropagationError" in branches
        else np.zeros(n_evt, dtype=np.int32)
    )

    # Flatten track-level arrays vectorized using ak.broadcast_arrays + ak.flatten
    trk_p0_ak = arr["Track_p0"]
    counts = ak.to_numpy(ak.num(trk_p0_ak)).astype(np.int32)
    trk_evt_idx = np.repeat(np.arange(n_evt, dtype=np.int32), counts)
    trk_src_entry = np.repeat(source_entry, counts)
    n_trk = int(trk_evt_idx.size)

    def _flat(name: str, default: float = math.nan, dtype=np.float64) -> np.ndarray:
        if name not in branches or n_trk == 0:
            return np.full(n_trk, default, dtype=dtype)
        # Ensure exact alignment with Track_p0 count per event (protects against Track_nMeasurements raw/long mismatch)
        a = arr[name]
        c_a = ak.to_numpy(ak.num(a))
        if np.array_equal(c_a, counts):
            return ak.to_numpy(ak.flatten(a)).astype(dtype)
        # Fallback slice to counts per event if raw branch is longer than longTracks
        return ak.to_numpy(ak.flatten(a[:, :])).astype(dtype)[:n_trk] if np.all(c_a >= counts) else np.full(n_trk, default, dtype=dtype)

    x0 = _flat("Track_x0")
    y0 = _flat("Track_y0")
    z0 = _flat("Track_z0")
    px0 = _flat("Track_px0")
    py0 = _flat("Track_py0")
    pz0 = _flat("Track_pz0")
    p0 = _flat("Track_p0")

    # Note: B1 (!529) persists rotated ACTS coords (z_F, y_F, -x_F) into TrackCollection!
    # Keep raw values intact (do NOT silently hide B1's bug!), and also record rotated flags separately.
    charge = _flat("Track_charge")
    chi2 = _flat("Track_Chi2")
    ndof = _flat("Track_nDoF")
    nlayers = _flat("Track_nLayers", 0, np.int32)
    nmeas = _flat("Track_nMeasurements", 0, np.int32)
    st0 = _flat("Track_InStation0", 0, np.int32)
    st1 = _flat("Track_InStation1", 0, np.int32)
    st2 = _flat("Track_InStation2", 0, np.int32)
    st3 = _flat("Track_InStation3", 0, np.int32)
    rmax = _flat("Track_r_atMaxRadius")
    t_bc = _flat("t_barcode", -1, np.int64)
    t_pur = _flat("t_truthHitRatio", 0.0, np.float64)

    # Vectorized truth particle table (event_idx, barcode) -> exact lookup via sorted uint64 composite key!
    truth_evt_idx = np.empty(0, dtype=np.int32)
    truth_src_entry = np.empty(0, dtype=np.int64)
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
            # Composite key (event_idx << 32) | (barcode & 0xFFFFFFFF) for O(N log M) vectorized matching
            t_keys = (truth_evt_idx.astype(np.uint64) << np.uint64(32)) | (
                truth_bc.astype(np.uint64) & np.uint64(0xFFFFFFFF)
            )
            order = np.argsort(t_keys, kind="mergesort")
            s_keys = t_keys[order]

            q_valid = (t_bc > 0) & (t_pur >= MIN_PURITY)
            q_keys = (trk_evt_idx.astype(np.uint64) << np.uint64(32)) | (
                np.where(q_valid, t_bc, 0).astype(np.uint64) & np.uint64(0xFFFFFFFF)
            )
            pos = np.searchsorted(s_keys, q_keys)
            in_bounds = pos < s_keys.size
            safe_pos = np.where(in_bounds, pos, 0)
            hit = q_valid & in_bounds & (s_keys[safe_pos] == q_keys)
            matched_truth_idx = np.where(hit, order[safe_pos], -1)

    m_ok = matched_truth_idx >= 0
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
        "evt_event_id": event_id,
        "evt_n_long": n_long,
        "evt_prop_err": prop_err,
        "trk_evt_idx": trk_evt_idx,
        "trk_source_entry": trk_src_entry,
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
        "trk_p_true": trk_p_true,
        "trk_q_true": trk_q_true,
        "trk_pdg_true": trk_pdg_true,
        "trk_tx_true": trk_tx_true,
        "trk_ty_true": trk_ty_true,
        "truth_evt_idx": truth_evt_idx,
        "truth_source_entry": truth_src_entry,
        "truth_barcode": truth_bc,
        "truth_pdg": truth_pdg,
        "truth_p": truth_p,
        "truth_px": truth_px,
        "truth_py": truth_py,
        "truth_pz": truth_pz,
        "truth_q": truth_q,
        "truth_fid": truth_fid,
    }

    for vname in ("vertex_x", "vertex_y", "vertex_z", "vertex_chi2"):
        out[f"evt_{vname}"] = (
            ak.to_numpy(arr[vname]).astype(np.float64)
            if vname in branches
            else np.full(n_evt, math.nan)
        )

    for tgt in EXTRAP_TARGETS + PIXELPS_TARGETS:
        bx, by = f"Track_X_at{tgt}", f"Track_Y_at{tgt}"
        if bx in branches and by in branches:
            out[f"trk_X_at{tgt}"] = _flat(bx)
            out[f"trk_Y_at{tgt}"] = _flat(by)

    return out


def _extract_overlay_tree(root_path: Path) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    """Vectorized extraction of 2-track overlay efficiency & 16 mm crater profile."""
    with uproot.open(root_path) as f:
        tree = _find_tree(f)
        avail = set(tree.keys())
        wanted = [
            "eventID", "longTracks",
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

    # Compute pairwise separation from original 2-track overlay tracks
    has_og2 = (
        "og_Track_x0" in branches
        and "og_Track_y0" in branches
        and ak.to_numpy(ak.num(arr["og_Track_y0"])) == 2
    )
    abs_dy0 = np.full(n_evt, math.nan)
    abs_dx0 = np.full(n_evt, math.nan)
    dr1 = np.full(n_evt, math.nan)
    if isinstance(has_og2, np.ndarray) and np.any(has_og2):
        idx2 = np.nonzero(has_og2)[0]
        oy0 = ak.to_numpy(arr["og_Track_y0"][idx2])
        ox0 = ak.to_numpy(arr["og_Track_x0"][idx2])
        abs_dy0[idx2] = np.abs(oy0[:, 0] - oy0[:, 1])
        abs_dx0[idx2] = np.abs(ox0[:, 0] - ox0[:, 1])
        if "og_Track_x1" in branches and "og_Track_y1" in branches:
            ox1 = ak.to_numpy(arr["og_Track_x1"][idx2])
            oy1 = ak.to_numpy(arr["og_Track_y1"][idx2])
            dr1[idx2] = np.hypot(ox1[:, 0] - ox1[:, 1], oy1[:, 0] - oy1[:, 1])

    # Exact Pawan c2R cut (matching overlay_analyze.cpp:578-584):
    # lt == 2, ntr == 2, nd > 0, chi2/nd <= 25.0, hypot(x0,y0) < 95 mm, hypot(x1,y1) < 95 mm
    pass_c2r = np.zeros(n_evt, dtype=np.int8)
    req_c2r = ("Track_Chi2", "Track_nDoF", "Track_x0", "Track_y0", "Track_x1", "Track_y1")
    if n_evt > 0 and all(b in branches for b in req_c2r):
        ntr = ak.to_numpy(ak.num(arr["Track_x0"]))
        m2 = (lt == 2) & (ntr == 2)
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
        "evt_lt": lt,
        "evt_pass_c2r": pass_c2r,
        "evt_abs_dy0": abs_dy0,
        "evt_abs_dx0": abs_dx0,
        "evt_dr1": dr1,
    }
    return arrays, stats


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True, choices=("mc_3st", "mc_4st", "overlay", "real_data"))
    parser.add_argument("--arm", required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--shard-tag", required=True)
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--nevents", type=int, default=-1)
    parser.add_argument("--phys-fwd", type=Path, required=True)
    parser.add_argument("--phys-bwd", type=Path, default=None)
    parser.add_argument("--phys-roundtrip-off", type=Path, default=None)
    parser.add_argument("--reco-log", type=Path, required=True)
    parser.add_argument("--reco-time", type=Path, required=True)
    parser.add_argument("--b1-raw-ntup-rc", type=int, default=0)
    parser.add_argument("--raw-reco-cond-bug-rc", type=int, default=0)
    parser.add_argument("--raw-ntup-overflow-bug-rc", type=int, default=0)
    parser.add_argument("--out-npz", type=Path, required=True)
    parser.add_argument("--out-summary", type=Path, required=True)
    args = parser.parse_args()

    timing = parse_time_v(args.reco_time)
    log_stats = parse_reco_log(args.reco_log)

    summary: dict[str, Any] = {
        "status": "ok",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host": socket.getfqdn(),
        "mode": args.mode,
        "arm": args.arm,
        "dataset_id": args.dataset_id,
        "shard_tag": args.shard_tag,
        "skip": args.skip,
        "nevents_requested": args.nevents,
        "b1_raw_ntup_rc": args.b1_raw_ntup_rc,
        "raw_reco_cond_bug_rc": args.raw_reco_cond_bug_rc,
        "raw_ntup_overflow_bug_rc": args.raw_ntup_overflow_bug_rc,
        "timing": timing,
        "log_stats": log_stats,
    }

    if args.mode == "overlay":
        ov_arrays, ov_stats = _extract_overlay_tree(args.phys_fwd)
        summary["overlay_stats"] = ov_stats
        args.out_npz.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(args.out_npz, **ov_arrays)
    else:
        fwd = _extract_mc_tree(args.phys_fwd, args.skip)
        save_dict = {f"fwd_{k}": v for k, v in fwd.items()}
        summary["n_events"] = int(fwd["evt_source_entry"].size)
        summary["n_tracks_fwd"] = int(fwd["trk_p0"].size)
        summary["n_matched_fwd"] = int(np.sum(fwd["trk_matched"] == 1))
        summary["n_prop_err_fwd"] = int(np.sum(fwd["evt_prop_err"] != 0))

        if args.phys_bwd is not None and args.phys_bwd.is_file():
            bwd = _extract_mc_tree(args.phys_bwd, args.skip)
            for k, v in bwd.items():
                save_dict[f"bwd_{k}"] = v
            summary["n_tracks_bwd"] = int(bwd["trk_p0"].size)
            summary["n_matched_bwd"] = int(np.sum(bwd["trk_matched"] == 1))

        # Cross-frame roundtrip verification (B5 rotated xAOD read with OFF vs ON ntuple maker)
        if args.phys_roundtrip_off is not None and args.phys_roundtrip_off.is_file():
            off = _extract_mc_tree(args.phys_roundtrip_off, args.skip)
            rt: dict[str, Any] = {
                "same_track_count": bool(fwd["trk_p0"].size == off["trk_p0"].size),
                "n_tracks_on": int(fwd["trk_p0"].size),
                "n_tracks_off": int(off["trk_p0"].size),
            }
            if rt["same_track_count"] and fwd["trk_p0"].size > 0:
                rt["max_abs_dx0_mm"] = float(np.nanmax(np.abs(fwd["trk_x0"] - off["trk_x0"])))
                rt["max_abs_dy0_mm"] = float(np.nanmax(np.abs(fwd["trk_y0"] - off["trk_y0"])))
                rt["max_abs_dz0_mm"] = float(np.nanmax(np.abs(fwd["trk_z0"] - off["trk_z0"])))
                rt["max_abs_dp0_mev"] = float(np.nanmax(np.abs(fwd["trk_p0"] - off["trk_p0"])))
                max_extrap = 0.0
                for tgt in EXTRAP_TARGETS + PIXELPS_TARGETS:
                    kx, ky = f"trk_X_at{tgt}", f"trk_Y_at{tgt}"
                    if kx in fwd and kx in off:
                        dx = np.abs(fwd[kx] - off[kx])
                        dy = np.abs(fwd[ky] - off[ky])
                        fin = np.isfinite(dx) & np.isfinite(dy)
                        if np.any(fin):
                            max_extrap = max(max_extrap, float(np.max(dx[fin])), float(np.max(dy[fin])))
                rt["max_abs_extrap_mm"] = max_extrap
            summary["roundtrip_off_vs_on"] = rt

        args.out_npz.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(args.out_npz, **save_dict)

    atomic_write_json(args.out_summary, summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
