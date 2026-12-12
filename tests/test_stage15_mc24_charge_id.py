#!/usr/bin/env python3
"""Unit & End-to-End Tests for MC24 Official Master vs Stage 15 Charge-ID Analyzer & Figures."""

from __future__ import annotations

import json
import math
from pathlib import Path
import tempfile
import unittest

import numpy as np
import uproot

from analysis import stage15_mc24_charge_id as analyzer
from analysis import stage15_mc24_charge_id_figures as figures
from analysis.stage15_charge_misid import clopper_pearson_interval, exact_mcnemar_pvalue


def _write_synthetic_shard(
    shard_dir: Path,
    *,
    dataset_id: int,
    file_id: int,
    skip: int,
    n_events: int,
    seed: int,
    corrupt_summary_count: bool = False,
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    """Create a realistic synthetic MC24 shard matching Unit A's exact frozen schema."""
    rng = np.random.default_rng(seed)
    shard_dir.mkdir(parents=True, exist_ok=True)

    q_true_val = -1 if dataset_id == 100047 else +1
    primary_pdg_val = +13 if dataset_id == 100047 else -13

    # Cover all 15 p_gen bins cleanly + theta_st1 in [0, 5] mrad
    edges = analyzer.P_GEN_BIN_EDGES_GEV
    n_bins = len(edges) - 1
    p_gen = np.empty(n_events, dtype=np.float32)
    for i in range(n_events):
        b = i % n_bins
        lo, hi = edges[b], edges[b + 1]
        p_gen[i] = np.float32(rng.uniform(lo * 1.05, hi * 0.95))

    theta_gen = rng.uniform(0.0001, 0.0049, size=n_events).astype(np.float32)
    phi_gen = rng.uniform(-math.pi, math.pi, size=n_events).astype(np.float32)
    pz_gen = (p_gen * np.cos(theta_gen)).astype(np.float32)
    px_gen = (p_gen * np.sin(theta_gen) * np.cos(phi_gen)).astype(np.float32)
    py_gen = (p_gen * np.sin(theta_gen) * np.sin(phi_gen)).astype(np.float32)

    # 8% catastrophic bremsstrahlung in tungsten
    brems = rng.random(n_events) < 0.08
    p_st1 = np.where(brems, p_gen * 0.35, p_gen * 0.96).astype(np.float32)
    theta_st1 = np.clip(theta_gen + rng.normal(0.0, 0.0001, size=n_events), 0.00005, 0.00495).astype(np.float32)
    n_clus_0 = np.where(rng.random(n_events) < 0.25, rng.integers(14, 30, size=n_events), rng.integers(2, 11, size=n_events)).astype(np.int32)

    source_entry = np.arange(skip, skip + n_events, dtype=np.int32)
    primary_bc = np.full(n_events, 10001, dtype=np.int32)

    events_dict: dict[str, np.ndarray] = {
        "dataset_id": np.full(n_events, dataset_id, dtype=np.int32),
        "file_id": np.full(n_events, file_id, dtype=np.int32),
        "source_entry": source_entry,
        "event_id": source_entry.copy(),
        "primary_pdg": np.full(n_events, primary_pdg_val, dtype=np.int32),
        "q_true": np.full(n_events, q_true_val, dtype=np.int8),
        "primary_barcode": primary_bc,
        "truth_is_fiducial": np.ones(n_events, dtype=np.int8),
        "p_gen_GeV": p_gen,
        "px_gen_GeV": px_gen,
        "py_gen_GeV": py_gen,
        "pz_gen_GeV": pz_gen,
        "theta_gen_rad": theta_gen,
        "phi_gen_rad": phi_gen,
        "p_st0_GeV": (p_gen * 0.98).astype(np.float32),
        "p_st1_GeV": p_st1,
        "p_st2_GeV": (p_st1 * 0.99).astype(np.float32),
        "p_st3_GeV": (p_st1 * 0.98).astype(np.float32),
        "theta_st1_rad": theta_st1,
        "n_clus_0": n_clus_0,
        "n_clus_1": np.full(n_events, 6, dtype=np.int32),
        "n_clus_2": np.full(n_events, 6, dtype=np.int32),
        "n_clus_3": np.full(n_events, 6, dtype=np.int32),
    }

    # Build tracks across all 3 builds x 4 collections = 12 streams
    tr_cols: dict[str, list[Any]] = {k: [] for k in analyzer.TRACK_BRANCHES}
    stream_counts: list[dict[str, Any]] = []

    for b_id in (0, 1, 2):
        for c_id in (0, 1, 2, 3):
            is_4st = c_id in (2, 3)
            is_fwd = c_id in (1, 3)
            n_trk_stream = 0
            n_ev_with_trk = 0
            n_st0_nz = 0
            n_prl_good = 0
            n_prl_flip = 0
            n_prl_full4st_good = 0
            n_prl_full4st_flip = 0

            for ev_row in range(n_events):
                pg = float(p_gen[ev_row])
                th_mrad = float(theta_st1[ev_row]) * 1000.0

                # Event 0: sentinel x_vetonu = 999999 (fails PRL2412, passes Good95)
                # Event 1: n_meas = 13 (fails PRL2412 n_meas>=14, passes Good95 n_meas>=12)
                # Event 2: opposite-sign secondary e± (mismatched barcode, passes prl2412_event_leading, fails prl2412_matched!)
                # Event 3: multi-track event (long_tracks == 2) testing best-track tie-break
                is_sec_e = (ev_row == 2) or (ev_row % 47 == 2 and pg >= 1000.0)
                is_multi = (ev_row == 3)
                n_tracks_ev = 2 if is_multi else 1

                n_ev_with_trk += 1
                for tidx in range(n_tracks_ev):
                    n_trk_stream += 1
                    # Physics-like charge-flip probability:
                    # - Unrotated (build 0, 1): high flip rate at high p & low theta_st1
                    # - Rotated (build 2): very low flip rate; 4ST Rot has 0 flips below 2500 GeV!
                    if b_id in (0, 1):
                        base_p = 0.005 + 0.14 * (pg / 3000.0) * (1.8 / max(0.35, th_mrad))
                        if is_4st and b_id == 1:
                            base_p *= 0.65
                    else:
                        if is_4st:
                            base_p = 0.0 if pg < 2500.0 else 0.025
                        else:
                            base_p = 0.0 if pg < 1000.0 else 0.03 * (pg / 3000.0)
                    flip = bool(rng.random() < min(0.45, base_p))

                    if is_sec_e:
                        q_r = -q_true_val
                        t_bc = 200555
                        t_pdg = -11 * q_r
                        t_ratio = 0.92
                    else:
                        q_r = -q_true_val if flip else q_true_val
                        t_bc = int(primary_bc[ev_row])
                        t_pdg = primary_pdg_val
                        # Mix truth_hit_ratio = -1.0 (missing allowed), exact float32(14/20) = 0.70f, and 0.95 (matched)
                        if ev_row % 5 == 0:
                            t_ratio = -1.0
                        elif ev_row % 11 == 0:
                            t_ratio = float(np.float32(14.0 / 20.0))
                        else:
                            t_ratio = 0.95

                    # Official master 4ST strips ALL IFT hits (in_st0 == 0)!
                    if is_4st and b_id in (1, 2):
                        in_st0_v = 6
                        n_st0_nz += 1
                    else:
                        in_st0_v = 0

                    # Multi-track event 3: track 0 has n_meas=14 & flipped charge; track 1 has n_meas=18 & true charge
                    # Best track picker MUST choose track 1!
                    if is_multi:
                        if tidx == 0:
                            nm_v = 14
                            chi2_v = 10.0
                            q_r = -q_true_val
                        else:
                            nm_v = 18
                            chi2_v = 12.0
                            q_r = q_true_val
                    else:
                        nm_v = 13 if ev_row == 1 else (18 if ev_row % 2 == 0 else 16)
                        chi2_v = 12.0 if ev_row % 2 == 0 else 36.0

                    xv = 999999.0 if ev_row == 0 else float(rng.uniform(-40.0, 40.0))
                    yv = 999999.0 if ev_row == 0 else float(rng.uniform(-40.0, 40.0))
                    rmax = float(rng.uniform(10.0, 92.0))
                    p0_v = float(max(5.0, pg * (1.0 + rng.normal(0.0, 0.08))))
                    pz0_v = p0_v * 0.99999
                    px0_v = p0_v * 0.002
                    py0_v = p0_v * 0.002

                    ndof_v = max(1, nm_v - 5)
                    n_lay_v = 9 if nm_v >= 16 else 7
                    chi2_f = np.float32(chi2_v)
                    rmax_f = np.float32(rmax)
                    xv_f = np.float32(xv)
                    yv_f = np.float32(yv)
                    px0_f = np.float32(px0_v)
                    py0_f = np.float32(py0_v)
                    pz0_f = np.float32(pz0_v)
                    t_ratio_f = np.float32(t_ratio)

                    # Independent C++-equivalent PRL 2412.03186 summary counts (matches stage15_mc24_phys_reduce.cpp)
                    vetonu_ok = (
                        math.isfinite(float(xv_f))
                        and math.isfinite(float(yv_f))
                        and abs(float(xv_f)) < 1.0e5
                        and abs(float(yv_f)) < 1.0e5
                        and math.hypot(float(xv_f), float(yv_f)) < 120.0
                    )
                    angle_ok = (
                        math.isfinite(float(px0_f))
                        and math.isfinite(float(py0_f))
                        and math.isfinite(float(pz0_f))
                        and abs(float(pz0_f)) > 0.0
                        and (math.hypot(float(px0_f), float(py0_f)) / abs(float(pz0_f))) < 0.025
                    )
                    chi2_ok = (
                        ndof_v > 0
                        and math.isfinite(float(chi2_f))
                        and (float(chi2_f) / float(ndof_v)) < 25.0
                    )
                    rmax_ok = math.isfinite(float(rmax_f)) and (0.0 <= float(rmax_f) < 95.0)
                    base_prl = (
                        (n_tracks_ev == 1)
                        and chi2_ok
                        and (n_lay_v >= 7)
                        and (nm_v >= 14)
                        and rmax_ok
                        and vetonu_ok
                        and angle_ok
                    )
                    primary_ok = (
                        int(primary_bc[ev_row]) > 0
                        and t_bc == int(primary_bc[ev_row])
                        and ((t_ratio_f < np.float32(0.0)) or (t_ratio_f >= np.float32(0.70)))
                    )
                    valid_q = (q_r != 0) and (q_true_val != 0)
                    if base_prl and primary_ok and valid_q:
                        n_prl_good += 1
                        if q_r != q_true_val:
                            n_prl_flip += 1
                        if in_st0_v > 0:
                            n_prl_full4st_good += 1
                            if q_r != q_true_val:
                                n_prl_full4st_flip += 1

                    tr_cols["event_row"].append(ev_row)
                    tr_cols["source_entry"].append(int(source_entry[ev_row]))
                    tr_cols["build_id"].append(b_id)
                    tr_cols["col_id"].append(c_id)
                    tr_cols["long_tracks"].append(n_tracks_ev)
                    tr_cols["track_idx"].append(tidx)
                    tr_cols["q_reco"].append(q_r)
                    tr_cols["p0_GeV"].append(p0_v)
                    tr_cols["p1_GeV"].append(p0_v * 0.99)
                    tr_cols["px0_GeV"].append(px0_v)
                    tr_cols["py0_GeV"].append(py0_v)
                    tr_cols["pz0_GeV"].append(pz0_v)
                    tr_cols["chi2"].append(chi2_v)
                    tr_cols["ndof"].append(ndof_v)
                    tr_cols["n_meas"].append(nm_v)
                    tr_cols["n_layers"].append(n_lay_v)
                    tr_cols["in_st0"].append(in_st0_v)
                    tr_cols["in_st1"].append(6)
                    tr_cols["in_st2"].append(6)
                    tr_cols["in_st3"].append(6)
                    tr_cols["r_max_mm"].append(rmax)
                    tr_cols["x_vetonu_mm"].append(xv)
                    tr_cols["y_vetonu_mm"].append(yv)
                    tr_cols["is_forward"].append(1 if is_fwd else 0)
                    tr_cols["prop_err"].append(0)
                    tr_cols["track_truth_bc"].append(t_bc)
                    tr_cols["track_truth_pdg"].append(t_pdg)
                    tr_cols["truth_hit_ratio"].append(t_ratio)

            stream_counts.append(
                {
                    "build_id": b_id,
                    "col_id": c_id,
                    "n_tracks_total": n_trk_stream + (7 if (corrupt_summary_count and b_id == 0 and c_id == 0) else 0),
                    "n_events_with_tracks": n_ev_with_trk,
                    "n_in_st0_nonzero": n_st0_nz,
                    "n_prl_good": n_prl_good,
                    "n_prl_flip": n_prl_flip,
                    "n_prl_full4st_good": n_prl_full4st_good,
                    "n_prl_full4st_flip": n_prl_full4st_flip,
                }
            )

    dtype_map = {
        "event_row": np.int32,
        "source_entry": np.int32,
        "build_id": np.int8,
        "col_id": np.int8,
        "long_tracks": np.int16,
        "track_idx": np.int16,
        "q_reco": np.int8,
        "p0_GeV": np.float32,
        "p1_GeV": np.float32,
        "px0_GeV": np.float32,
        "py0_GeV": np.float32,
        "pz0_GeV": np.float32,
        "chi2": np.float32,
        "ndof": np.int16,
        "n_meas": np.int16,
        "n_layers": np.int16,
        "in_st0": np.int16,
        "in_st1": np.int16,
        "in_st2": np.int16,
        "in_st3": np.int16,
        "r_max_mm": np.float32,
        "x_vetonu_mm": np.float32,
        "y_vetonu_mm": np.float32,
        "is_forward": np.int8,
        "prop_err": np.int8,
        "track_truth_bc": np.int32,
        "track_truth_pdg": np.int32,
        "truth_hit_ratio": np.float32,
    }
    tracks_dict = {k: np.asarray(v, dtype=dtype_map[k]) for k, v in tr_cols.items()}

    with uproot.recreate(shard_dir / "compact.root") as rf:
        rf["mc24_events"] = events_dict
        rf["mc24_tracks"] = tracks_dict

    summary = {
        "schema_version": "mc24_phys_reduce_v1",
        "status": "ok",
        "dataset_id": dataset_id,
        "file_id": file_id,
        "skip": skip,
        "n_events": n_events,
        "streams": stream_counts,
        "telemetry": {
            "cpu_efficiency_pct": 94.5,
            "wall_s": 620.0,
            "max_rss_mb": 4850.0,
        },
    }
    (shard_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return events_dict, tracks_dict


def _write_synthetic_eos_r0022(
    eos_base: Path,
    dataset_id: int,
    tracks_dict: dict[str, np.ndarray],
    n_events: int,
) -> None:
    """Create synthetic EOS `bck` & `phy` PHYS.root files matching `master_3st` track 0 identically."""
    for eos_sub, col_id in (("bck", 0), ("phy", 1)):
        out_dir = eos_base / str(dataset_id) / eos_sub / "s0013-r0022"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"FaserMC-MC24_PG-{dataset_id}-00000-00049-s0013-r0022-PHYS.root"

        m = (tracks_dict["build_id"] == 0) & (tracks_dict["col_id"] == col_id) & (tracks_dict["track_idx"] == 0)
        lt = np.zeros(n_events, dtype=np.int32)
        q_list: list[list[int]] = [[] for _ in range(n_events)]
        p0_list: list[list[float]] = [[] for _ in range(n_events)]
        for i in np.flatnonzero(m):
            ev = int(tracks_dict["event_row"][i])
            lt[ev] = int(tracks_dict["long_tracks"][i])
            q_list[ev] = [int(tracks_dict["q_reco"][i])]
            p0_list[ev] = [float(tracks_dict["p0_GeV"][i]) * 1000.0]

        import awkward as ak

        with uproot.recreate(out_file) as rf:
            rf["nt"] = {
                "eventID": np.arange(n_events, dtype=np.int32),
                "longTracks": lt,
                "Track_charge": ak.Array(q_list),
                "Track_p0": ak.Array(p0_list),
            }


def _write_synthetic_stage15_gun_json(path: Path) -> None:
    """Create compact Stage 15 mono-gun benchmark JSON for CRLB + Fig 2(c) overlay testing."""
    p_grid = [10.0, 50.0, 100.0, 300.0, 1000.0, 2000.0, 3500.0, 5000.0]
    p_l2b_3st = [1e-12, 1e-10, 1e-8, 1e-6, 0.0005, 0.008, 0.045, 0.11]
    p_l2b_4st = [1e-15, 1e-12, 1e-10, 1e-8, 1e-5, 0.0004, 0.003, 0.015]

    def _cfg_block(rates: list[float]) -> dict[str, object]:
        by_e = {}
        for p, r in zip((100.0, 300.0, 1000.0, 2000.0, 3500.0), rates):
            n = 2000
            k = int(round(r * n))
            lo, hi = clopper_pearson_interval(k, n)
            by_e[str(int(p))] = {
                "beam_p_GeV": p,
                "denom": n,
                "k_misid": k,
                "rate": k / n,
                "ci95_cp": [lo, hi],
                "ul95_onesided": analyzer.onesided_clopper_pearson_ul(k, n),
            }
        return {"stages": {"post_refit_ckf1": {"selections": {"full_station_good95": {"by_energy": by_e}}}}}

    payload = {
        "theory_benchmarks": {
            "crlb_grid_40pt": {
                "p_grid_GeV": p_grid,
                "3st": {"p_l2b_gauss": p_l2b_3st, "p_l1_gauss": p_l2b_3st},
                "4st_pb": {"p_l2b_gauss": p_l2b_4st, "p_l1_gauss": p_l2b_4st},
            }
        },
        "configs": {
            "3st_unrot": _cfg_block([0.005, 0.025, 0.087, 0.168, 0.258]),
            "3st_rot": _cfg_block([0.0, 0.0005, 0.001, 0.002, 0.013]),
            "4st_unrot": _cfg_block([0.001, 0.005, 0.020, 0.050, 0.090]),
            "4st_rot": _cfg_block([0.0, 0.0, 0.0, 0.0005, 0.002]),
        },
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


class TestStage15MC24ChargeID(unittest.TestCase):
    def test_prl2412_cut_math_and_best_track_tiebreak(self) -> None:
        """Verify exact PRL 2412.03186 cut math, sentinel guards, and multi-track tie-breaking."""
        events = {
            "primary_barcode": np.array([100, 100, 100, 100, 100, 100, -1], dtype=np.int32),
        }
        # Track 0: clean pass
        # Track 1: sentinel x_vetonu = 999999 -> FAIL prl2412, PASS good95
        # Track 2: theta_reco = 0.030 >= 0.025 -> FAIL prl2412, PASS good95
        # Track 3: n_meas = 13 -> FAIL prl2412 (needs >=14), PASS good95 (needs >=12)
        # Track 4: truth_hit_ratio = 0.50 (< 0.70) -> FAIL primary_match
        # Track 5: truth_hit_ratio = -1.0 (missing) & matching barcode -> PASS primary_match
        # Track 6: missing primary_barcode == -1 AND track_truth_bc == -1 -> MUST NOT match (-1 == -1 guard!)
        tracks = {
            "event_row": np.array([0, 1, 2, 3, 4, 5, 6], dtype=np.int32),
            "long_tracks": np.array([1, 1, 1, 1, 1, 1, 1], dtype=np.int16),
            "chi2": np.array([10.0, 10.0, 10.0, 10.0, 10.0, 10.0, 10.0], dtype=np.float32),
            "ndof": np.array([10, 10, 10, 8, 10, 10, 10], dtype=np.int16),
            "n_meas": np.array([15, 15, 15, 13, 15, 15, 15], dtype=np.int16),
            "n_layers": np.array([8, 8, 8, 8, 8, 8, 8], dtype=np.int16),
            "in_st0": np.array([0, 0, 0, 0, 0, 0, 0], dtype=np.int16),
            "in_st1": np.array([5, 5, 5, 5, 5, 5, 5], dtype=np.int16),
            "in_st2": np.array([5, 5, 5, 5, 5, 5, 5], dtype=np.int16),
            "in_st3": np.array([5, 5, 5, 5, 5, 5, 5], dtype=np.int16),
            "r_max_mm": np.array([50.0, 50.0, 50.0, 50.0, 50.0, 50.0, 50.0], dtype=np.float32),
            "x_vetonu_mm": np.array([10.0, 999999.0, 10.0, 10.0, 10.0, 10.0, 10.0], dtype=np.float32),
            "y_vetonu_mm": np.array([10.0, 999999.0, 10.0, 10.0, 10.0, 10.0, 10.0], dtype=np.float32),
            "px0_GeV": np.array([1.0, 1.0, 3.0, 1.0, 1.0, 1.0, 1.0], dtype=np.float32),
            "py0_GeV": np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float32),
            "pz0_GeV": np.array([100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0], dtype=np.float32),
            "p0_GeV": np.array([100.1, 100.1, 100.1, 100.1, 100.1, 100.1, 100.1], dtype=np.float32),
            "track_truth_bc": np.array([100, 100, 100, 100, 100, 100, -1], dtype=np.int32),
            "truth_hit_ratio": np.array([0.9, 0.9, 0.9, 0.9, 0.5, -1.0, -1.0], dtype=np.float32),
        }
        fl = analyzer._compute_track_flags(tracks, events)
        self.assertEqual(fl["prl2412_base"].tolist(), [True, False, False, False, True, True, True])
        self.assertEqual(fl["good95_base"].tolist(), [True, True, True, True, True, True, True])
        self.assertEqual(fl["primary_match"].tolist(), [True, True, True, True, False, True, False])

        # Tie-break: (n_meas desc, chi2/ndof asc, track_idx asc)
        winner = analyzer._select_best_track_per_event(
            n_events=2,
            event_row=np.array([0, 0, 0, 1, 1], dtype=np.int32),
            n_meas=np.array([16, 18, 18, 15, 15], dtype=np.int16),
            chi2_ndof=np.array([0.5, 2.0, 1.2, 1.0, 1.0], dtype=np.float64),
            track_idx=np.array([0, 1, 2, 1, 0], dtype=np.int16),
            eligible_mask=np.ones(5, dtype=np.bool_),
        )
        self.assertEqual(winner.tolist(), [2, 4])

    def test_float32_purity_070_and_zero_charge_prl_closure(self) -> None:
        """Regression test for exact float32(14/20)==0.70f purity and q_reco==0 PRL closure."""
        exact_14_20 = np.float32(14.0 / 20.0)
        self.assertLess(float(exact_14_20), 0.70)  # confirms float64 widening trap exists
        below_070 = np.nextafter(np.float32(0.70), np.float32(0.0))

        events = {
            "dataset_id": np.full(5, 100047, dtype=np.int32),
            "file_id": np.zeros(5, dtype=np.int32),
            "source_entry": np.arange(5, dtype=np.int32),
            "primary_barcode": np.array([100, 100, 100, 100, 100], dtype=np.int32),
            "q_true": np.array([-1, -1, -1, -1, -1], dtype=np.int8),
        }
        # Track 0: exact float32(14/20) purity, correct charge, 4ST -> counts in good & full4st_good
        # Track 1: exact float32(14/20) purity, flipped charge, 4ST -> counts in good, flip, full4st_good, full4st_flip
        # Track 2: purity=0.95, q_reco==0, 4ST -> MUST NOT count in any n_prl_* summary key!
        # Track 3: exact float32(14/20) purity, correct charge, 3ST (in_st0==0) -> counts in good only
        # Track 4: nextafter(0.70f, 0.0f) purity, correct charge, 4ST -> fails primary_match
        tracks = {
            "event_row": np.array([0, 1, 2, 3, 4], dtype=np.int32),
            "source_entry": np.array([0, 1, 2, 3, 4], dtype=np.int32),
            "build_id": np.array([2, 2, 2, 2, 2], dtype=np.int8),
            "col_id": np.array([2, 2, 2, 2, 2], dtype=np.int8),
            "long_tracks": np.array([1, 1, 1, 1, 1], dtype=np.int16),
            "q_reco": np.array([-1, +1, 0, -1, -1], dtype=np.int8),
            "chi2": np.array([10.0, 10.0, 10.0, 10.0, 10.0], dtype=np.float32),
            "ndof": np.array([10, 10, 10, 10, 10], dtype=np.int16),
            "n_meas": np.array([20, 20, 20, 16, 20], dtype=np.int16),
            "n_layers": np.array([9, 9, 9, 8, 9], dtype=np.int16),
            "in_st0": np.array([6, 6, 6, 0, 6], dtype=np.int16),
            "in_st1": np.array([5, 5, 5, 6, 5], dtype=np.int16),
            "in_st2": np.array([5, 5, 5, 5, 5], dtype=np.int16),
            "in_st3": np.array([4, 4, 4, 5, 4], dtype=np.int16),
            "r_max_mm": np.array([40.0, 40.0, 40.0, 40.0, 40.0], dtype=np.float32),
            "x_vetonu_mm": np.array([10.0, 10.0, 10.0, 10.0, 10.0], dtype=np.float32),
            "y_vetonu_mm": np.array([10.0, 10.0, 10.0, 10.0, 10.0], dtype=np.float32),
            "px0_GeV": np.array([1.0, 1.0, 1.0, 1.0, 1.0], dtype=np.float32),
            "py0_GeV": np.array([0.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float32),
            "pz0_GeV": np.array([200.0, 200.0, 200.0, 200.0, 200.0], dtype=np.float32),
            "p0_GeV": np.array([200.0, 200.0, 200.0, 200.0, 200.0], dtype=np.float32),
            "track_truth_bc": np.array([100, 100, 100, 100, 100], dtype=np.int32),
            "truth_hit_ratio": np.array([exact_14_20, exact_14_20, 0.95, exact_14_20, below_070], dtype=np.float32),
        }
        fl = analyzer._compute_track_flags(tracks, events)
        self.assertEqual(fl["prl2412_base"].tolist(), [True, True, True, True, True])
        self.assertEqual(fl["primary_match"].tolist(), [True, True, True, True, False])

        good_summary = {
            "dataset_id": 100047,
            "file_id": 0,
            "skip": 0,
            "n_events": 5,
            "streams": [
                {
                    "build_id": 2,
                    "col_id": 2,
                    "n_tracks_total": 5,
                    "n_events_with_tracks": 5,
                    "n_in_st0_nonzero": 4,
                    "n_prl_good": 3,
                    "n_prl_flip": 1,
                    "n_prl_full4st_good": 2,
                    "n_prl_full4st_flip": 1,
                }
            ],
        }
        self.assertEqual(
            analyzer._check_shard_summary_closure(good_summary, events, tracks, fl, "reg_shard"),
            [],
        )

        # If summary mistakenly counts the q_reco==0 track in n_prl_good, closure MUST reject it
        bad_summary = json.loads(json.dumps(good_summary))
        bad_summary["streams"][0]["n_prl_good"] = 4
        mismatches = analyzer._check_shard_summary_closure(bad_summary, events, tracks, fl, "reg_shard")
        self.assertEqual(len(mismatches), 1)
        self.assertIn("n_prl_good", mismatches[0])

    def test_mcnemar_bonferroni_and_cmh_simpson_paradox(self) -> None:
        """Verify exact McNemar, conservative Bonferroni >=95% CL LB, and CMH Simpson's paradox."""
        n = 200
        q_true = np.ones(n, dtype=np.int8)
        p_gen = np.full(n, 1500.0, dtype=np.float64)
        pass_all = np.ones(n, dtype=np.bool_)

        # Num has 20 flips, Den has 0 flips -> Bonferroni LB = ci95_cp_num[0] / ci95_cp_den[1]
        q_num = np.ones(n, dtype=np.int8)
        q_num[:20] = -1
        q_den = np.ones(n, dtype=np.int8)

        cell = analyzer.compute_paired_ratio_cell(
            q_true, p_gen, pass_all, q_num, pass_all, q_den, pass_all
        )
        self.assertEqual(cell["n_both_pass"], 200)
        self.assertEqual(cell["n_num_only_flip"], 20)
        self.assertEqual(cell["n_den_only_flip"], 0)
        self.assertIsNone(cell["ratio"])
        self.assertAlmostEqual(cell["mcnemar_exact_p"], exact_mcnemar_pvalue(20, 0), places=14)
        ci_n = clopper_pearson_interval(20, 200)
        ci_d = clopper_pearson_interval(0, 200)
        expected_lb = ci_n[0] / ci_d[1]
        self.assertAlmostEqual(cell["ratio_lb95_bonferroni"], expected_lb, places=12)

        # CMH Simpson's paradox check:
        # In stratum 1 (low p): both mu+ and mu- have exact 1% flip rate, but mu+ has 10x more events
        # In stratum 2 (high p): both mu+ and mu- have exact 10% flip rate, but mu- has 10x more events
        # Naive pooled Fisher sees huge fake asymmetry; stratified CMH sees exact OR=1.0, p=1.0!
        strata = [
            (10, 1000, 1, 100),    # both 1%
            (10, 100, 100, 1000),  # both 10%
        ]
        cmh = analyzer.compute_cmh_stratified_test(strata)
        self.assertLess(cmh["naive_pooled_fisher_p"], 1.0e-10)
        self.assertAlmostEqual(cmh["cmh_chi2"], 0.0, places=12)
        self.assertAlmostEqual(cmh["cmh_p"], 1.0, places=12)
        self.assertAlmostEqual(cmh["mh_common_odds_ratio_mup_over_mum"], 1.0, places=12)

    def test_duplicate_and_summary_mismatch_rejection(self) -> None:
        """Verify analyzer rejects duplicate event keys and summary.json count mismatches."""
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            # Duplicate event keys across two shards
            dup_dir = tpath / "dup_shards"
            _write_synthetic_shard(dup_dir / "s0", dataset_id=100047, file_id=0, skip=0, n_events=20, seed=1)
            _write_synthetic_shard(dup_dir / "s1", dataset_id=100047, file_id=0, skip=10, n_events=20, seed=2)
            with self.assertRaises(RuntimeError) as ctx:
                analyzer.load_all_shards(dup_dir, workers=1)
            self.assertIn("duplicate", str(ctx.exception).lower())

            # Summary count mismatch
            bad_dir = tpath / "bad_shards"
            _write_synthetic_shard(
                bad_dir / "s0", dataset_id=100047, file_id=0, skip=0, n_events=20, seed=3, corrupt_summary_count=True
            )
            with self.assertRaises(RuntimeError) as ctx2:
                analyzer.load_all_shards(bad_dir, workers=1)
            self.assertIn("mismatch", str(ctx2.exception).lower())

    def test_end_to_end_analyzer_and_figures_reconciliation(self) -> None:
        """Full end-to-end execution of analyzer + figures with live artist readback <= 1e-12."""
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            shards_dir = tpath / "shards"
            eos_dir = tpath / "eos_r0022"
            analysis_dir = tpath / "analysis_out"
            fig_dir = tpath / "figures_out"
            gun_json = tpath / "s15_gun_summary.json"

            n_ev = 180
            _, tr_47 = _write_synthetic_shard(
                shards_dir / "shard_100047_f00", dataset_id=100047, file_id=0, skip=0, n_events=n_ev, seed=101
            )
            _, tr_48 = _write_synthetic_shard(
                shards_dir / "shard_100048_f00", dataset_id=100048, file_id=0, skip=0, n_events=n_ev, seed=202
            )
            _write_synthetic_eos_r0022(eos_dir, 100047, tr_47, n_ev)
            _write_synthetic_eos_r0022(eos_dir, 100048, tr_48, n_ev)
            _write_synthetic_stage15_gun_json(gun_json)

            summary = analyzer.run_analysis(
                shards_dir=shards_dir,
                output_dir=analysis_dir,
                workers=2,
                expected_shards=2,
                eos_r0022_check=True,
                eos_r0022_dir=eos_dir,
                stage15_gun_json=gun_json,
            )

            # Integrity checks
            self.assertTrue(summary["integrity"]["integrity_ok"])
            self.assertEqual(summary["integrity"]["n_duplicate_event_keys"], 0)
            self.assertEqual(summary["integrity"]["n_summary_mismatches"], 0)
            self.assertEqual(summary["metadata"]["n_events_total"], 2 * n_ev)

            # Master 4ST IFT-strip check: in_st0 == 0 -> ift_hit_fraction == 0.0, full4st N == 0,
            # while prl2412_matched and prl2412_matched_3streq have full N > 0!
            m4_bwd = summary["curves"]["bwd"]["master_4st"]["selections"]
            self.assertEqual(m4_bwd["prl2412_matched"]["pooled"]["all_p"]["ift_hit_fraction"], 0.0)
            self.assertGreater(m4_bwd["prl2412_matched"]["pooled"]["all_p"]["denom"], 100)
            self.assertEqual(m4_bwd["prl2412_matched_full4st"]["pooled"]["all_p"]["denom"], 0)

            # S15 Rot 4ST keeps IFT hits: ift_hit_fraction == 1.0
            r4_bwd = summary["curves"]["bwd"]["s15_rot_4st"]["selections"]
            self.assertEqual(r4_bwd["prl2412_matched"]["pooled"]["all_p"]["ift_hit_fraction"], 1.0)

            # Secondary-e substitution detected cleanly (event_leading denom > matched denom, abs_pdg_11 > 0)
            sec = summary["diagnostics"]["shower_outer_secondary"]["bwd"]["master_3st"]["all_p"]["secondary_substitution"]
            self.assertGreater(sec["prl2412_event_leading"]["denom"], sec["prl2412_matched"]["denom"])
            self.assertGreater(sec["unmatched_pdg_counts"]["abs_pdg_11_e"], 0)

            # EOS r0022 exact closure check
            eos_hl = summary["diagnostics"]["eos_r0022_closure"]["headline"]
            self.assertEqual(eos_hl["same_lt_frac"], 1.0)
            self.assertEqual(eos_hl["same_q_frac"], 1.0)
            self.assertLess(eos_hl["max_dp0_MeV"], 1.0e-2)

            # HTCondor telemetry aggregation
            self.assertAlmostEqual(summary["htcondor_telemetry"]["cpu_efficiency_pct"]["mean"], 94.5, places=6)

            # End-to-end figure generation + live Matplotlib artist-readback reconciliation
            summary_json_path = analysis_dir / "mc24_charge_id_summary.json"
            self.assertTrue(summary_json_path.is_file())
            fig_idx = figures.generate_figures(
                summary_json=summary_json_path,
                output_dir=fig_dir,
                allow_style_fallback=True,
            )

            self.assertTrue(fig_idx["reconciliation_ok"])
            self.assertGreater(fig_idx["points_checked"], 50)
            self.assertLessEqual(fig_idx["max_rel_diff"], 1.0e-12)
            self.assertEqual(len(fig_idx["figures"]), 2)

            for fname in (
                f"{figures.FIG01_ID}.png",
                f"{figures.FIG01_ID}.pdf",
                f"{figures.FIG02_ID}.png",
                f"{figures.FIG02_ID}.pdf",
                figures.REPORT_PDF_NAME,
                "figures_index.json",
                "bin_counts.json",
            ):
                p = fig_dir / fname
                self.assertTrue(p.is_file(), f"Missing output file {p}")
                self.assertGreater(p.stat().st_size, 100, f"Empty output file {p}")


if __name__ == "__main__":
    unittest.main()
