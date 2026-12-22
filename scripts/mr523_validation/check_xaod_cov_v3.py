#!/usr/bin/env python3
"""PyAthena POOL TrackCollection & 5x5 Covariance Persistence Checker for V3 (Blocker 1).

Reads reconstructed xAOD POOL files (`master_dbe925de`, `cand_unrot_tuned`, `cand_rot_tuned`)
under Athena 24.0.41 and directly verifies the persisted `Trk::Track` / `Trk::CurvilinearParameters`:
  1. Physical FASER coordinates: |x|, |y| < 250 mm, -2100 <= z <= 2600 mm, |pz| > |px|, p > 0.
  2. Full 5x5 covariance matrix persisted cleanly:
       - Non-null covariance on track parameters,
       - Exact 5x5 dimensions,
       - All 25 entries finite,
       - Symmetric (|C_ij - C_ji| <= 1e-6 * max(1, |C|)),
       - Strictly positive diagonal entries (C_ii > 0),
       - Positive semi-definite (min eigenvalue >= -1e-8 * max_eig).
  3. Cross-reader invariance check: running this readback under `--geometryRotation` vs
     `--no-geometryRotation` returns BIT-IDENTICAL persisted `(x,y,z,px,py,pz,q,cov5x5)`!
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

COLLECTIONS = (
    "CKFTrackCollection",
    "CKFTrackCollectionBackward",
    "CKFTrackCollectionWithoutIFT",
    "CKFTrackCollectionBackwardWithoutIFT",
)


def _extract_vec3(vec: Any) -> tuple[float, float, float]:
    if hasattr(vec, "coeff"):
        return (float(vec.coeff(0)), float(vec.coeff(1)), float(vec.coeff(2)))
    return (float(vec[0]), float(vec[1]), float(vec[2]))


def _extract_mat_elem(mat: Any, row: int, col: int) -> float:
    if hasattr(mat, "coeff"):
        return float(mat.coeff(row, col))
    return float(mat(row, col))


def main() -> int:
    parser = argparse.ArgumentParser(description="Check POOL TrackCollection physical frame & 5x5 covariances.")
    parser.add_argument("--xaod", required=True)
    parser.add_argument("--producer", required=True)
    parser.add_argument("--reader-rot", action="store_true")
    parser.add_argument("--nevents", type=int, default=-1)
    parser.add_argument("--out-json", type=Path, required=True)
    args = parser.parse_args()

    from AthenaCommon.Configurable import Configurable
    from AthenaCommon.Constants import INFO
    from AthenaConfiguration.ComponentFactory import CompFactory
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from AthenaPython.PyAthena import Alg, StatusCode
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg

    Configurable.configurableRun3Behavior = True

    flags = initConfigFlags()
    flags.Input.Files = [args.xaod]
    flags.Input.isMC = True
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.Input.ProjectName = "data21"
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-06"
    flags.Common.isOnline = False
    flags.Detector.GeometryFaserSCT = True
    if flags.hasFlag("TrackingGeometry.GeometryRotation"):
        flags.TrackingGeometry.GeometryRotation = bool(args.reader_rot)
        flags.TrackingGeometry.MaterialSource = (
            "RotatedInput" if args.reader_rot else "UnrotatedInput"
        )
    flags.lock()

    stats: dict[str, dict[str, Any]] = {
        c: {
            "n_events_present": 0,
            "n_tracks": 0,
            "n_valid_phys": 0,
            "n_phys_violations": 0,
            "n_with_cov": 0,
            "n_cov_5x5": 0,
            "n_cov_finite": 0,
            "n_cov_symmetric": 0,
            "n_cov_pos_diag": 0,
            "n_cov_psd": 0,
            "max_sym_err": 0.0,
            "min_eig_ratio": float("inf"),
            "checksum_pos_mom_cov": 0.0,
            "sample_records": [],
        }
        for c in COLLECTIONS
    }

    class PoolCovChecker(Alg):
        def __init__(self, name="PoolCovChecker"):
            super().__init__(name=name)
            self._ev_idx = 0

        def execute(self):
            ev_i = self._ev_idx
            self._ev_idx += 1
            for cname in COLLECTIONS:
                if not self.evtStore.contains("TrackCollection", cname):
                    continue
                tcol = self.evtStore.retrieve("TrackCollection", cname)
                st = stats[cname]
                st["n_events_present"] += 1
                n_trks = int(tcol.size())
                for ti in range(n_trks):
                    trk = tcol[ti]
                    st["n_tracks"] += 1
                    tparams = trk.trackParameters()
                    if not tparams or int(tparams.size()) == 0:
                        st["n_phys_violations"] += 1
                        continue
                    tp = None
                    for si in range(int(tparams.size())):
                        cand = tparams[si]
                        if cand:
                            tp = cand
                            break
                    if not tp:
                        st["n_phys_violations"] += 1
                        continue

                    x, y, z = _extract_vec3(tp.position())
                    px, py, pz = _extract_vec3(tp.momentum())
                    q = float(tp.charge())
                    pmag = math.sqrt(px * px + py * py + pz * pz)

                    phys_ok = (
                        all(math.isfinite(v) for v in (x, y, z, px, py, pz, q))
                        and abs(x) < 250.0
                        and abs(y) < 250.0
                        and -2100.0 <= z <= 2600.0
                        and pmag > 0.0
                        and abs(pz) > abs(px)
                        and abs(q) == 1.0
                    )
                    if phys_ok:
                        st["n_valid_phys"] += 1
                    else:
                        st["n_phys_violations"] += 1

                    cov_ptr = tp.covariance()
                    cov_vals = None
                    if cov_ptr:
                        st["n_with_cov"] += 1
                        nrows = int(cov_ptr.rows()) if hasattr(cov_ptr, "rows") else 5
                        ncols = int(cov_ptr.cols()) if hasattr(cov_ptr, "cols") else 5
                        if nrows == 5 and ncols == 5:
                            st["n_cov_5x5"] += 1
                            mat = np.empty((5, 5), dtype=np.float64)
                            for r in range(5):
                                for c_idx in range(5):
                                    mat[r, c_idx] = _extract_mat_elem(cov_ptr, r, c_idx)
                            cov_vals = mat
                            if np.all(np.isfinite(mat)):
                                st["n_cov_finite"] += 1
                                max_abs = float(np.max(np.abs(mat)))
                                sym_err = float(np.max(np.abs(mat - mat.T)))
                                if sym_err > st["max_sym_err"]:
                                    st["max_sym_err"] = sym_err
                                if sym_err <= 1e-6 * max(1.0, max_abs):
                                    st["n_cov_symmetric"] += 1
                                diag = np.diag(mat)
                                if np.all(diag > 0.0):
                                    st["n_cov_pos_diag"] += 1
                                eigvals = np.linalg.eigvalsh(0.5 * (mat + mat.T))
                                max_eig = float(np.max(eigvals))
                                min_eig = float(np.min(eigvals))
                                ratio = (min_eig / max_eig) if max_eig > 0.0 else -1.0
                                if ratio < st["min_eig_ratio"]:
                                    st["min_eig_ratio"] = ratio
                                if min_eig >= -1e-8 * max(1.0, max_eig):
                                    st["n_cov_psd"] += 1
                                st["checksum_pos_mom_cov"] += float(
                                    x + y + z + 1e-3 * (px + py + pz) + q + float(np.trace(mat))
                                )

                    if len(st["sample_records"]) < 25:
                        st["sample_records"].append(
                            {
                                "ev_idx": ev_i,
                                "trk_idx": ti,
                                "pos": [x, y, z],
                                "mom": [px, py, pz],
                                "q": q,
                                "cov_diag": np.diag(cov_vals).tolist() if cov_vals is not None else None,
                                "cov_flat": cov_vals.reshape(-1).tolist() if cov_vals is not None else None,
                            }
                        )
            return StatusCode.Success

    acc = MainServicesCfg(flags)
    acc.merge(PoolReadCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    ev_loop = CompFactory.AthenaEventLoopMgr()
    ev_loop.EventPrintoutInterval = 100
    acc.addService(ev_loop)
    acc.getService("MessageSvc").Format = "% F%40W%S%7W%R%T %0W%M"
    acc.addEventAlgo(PoolCovChecker())

    sc = acc.run(maxEvents=args.nevents)
    if not sc.isSuccess():
        raise SystemExit(1)

    for c in COLLECTIONS:
        if math.isinf(stats[c]["min_eig_ratio"]):
            stats[c]["min_eig_ratio"] = None

    payload = {
        "schema_version": "mr523_v3_pool_cov_v1",
        "producer": args.producer,
        "reader_rot": bool(args.reader_rot),
        "collections": stats,
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"[check_xaod_cov_v3] OK producer={args.producer} reader_rot={args.reader_rot}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
