#!/usr/bin/env python3
"""Compatibility wrapper for B1 (Draft !529 da076044) ntuple dumping.

Draft !529 lacks `--rotateACTS` on `faser_ntuple_maker.py` and raises RuntimeError
in `ActsGeometryConfig.py:22` if `TrackingGeometry.ActsGeometryRotation` is missing.
This wrapper injects `TrackingGeometry.ActsGeometryRotation = True` into ConfigFlags
before invoking `faser_ntuple_maker`'s normal ComponentAccumulator pipeline so we can
still measure B1's physics output quantitatively after recording the raw CLI crash.
"""

from __future__ import annotations

import argparse
import sys

from AthenaConfiguration.AllConfigFlags import initConfigFlags
from AthenaConfiguration.MainServicesConfig import MainServicesCfg
from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
from NtupleDumper.NtupleDumperConfig import NtupleDumperAlgCfg


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("input_file")
    parser.add_argument("--outfile", required=True)
    parser.add_argument("--geom", default="TI12MC04")
    parser.add_argument("--cond", default="OFLCOND-FASER-05")
    parser.add_argument("--isMC", action="store_true")
    parser.add_argument("--useIFT", action="store_true")
    parser.add_argument("--CKFTrackType", default="forward")
    parser.add_argument("--nevents", type=int, default=-1)
    args = parser.parse_args()

    flags = initConfigFlags()
    flags.Input.Files = [args.input_file]
    flags.Input.isMC = args.isMC
    flags.IOVDb.GlobalTag = args.cond
    flags.IOVDb.DatabaseInstance = "OFLP200" if args.isMC else "CONDBR3"
    flags.GeoModel.FaserVersion = "FASERNU-05" if "05" in args.geom else "FASERNU-04"
    flags.Exec.MaxEvents = args.nevents
    if not flags.hasFlag("TrackingGeometry.ActsGeometryRotation"):
        flags.addFlag("TrackingGeometry.ActsGeometryRotation", True)
    else:
        flags.TrackingGeometry.ActsGeometryRotation = True
    flags.lock()

    acc = MainServicesCfg(flags)
    acc.merge(PoolReadCfg(flags))

    if args.useIFT:
        trk_coll = (
            "CKFTrackCollection"
            if args.CKFTrackType == "forward"
            else "CKFTrackCollectionBackward"
        )
    else:
        trk_coll = (
            "CKFTrackCollectionWithoutIFT"
            if args.CKFTrackType == "forward"
            else "CKFTrackCollectionBackwardWithoutIFT"
        )

    acc.merge(
        NtupleDumperAlgCfg(
            flags,
            outFileName=args.outfile,
            TrackCollection=trk_coll,
            UseIFT=args.useIFT,
        )
    )
    sc = acc.run()
    return 0 if sc.isSuccess() else 1


if __name__ == "__main__":
    sys.exit(main())
