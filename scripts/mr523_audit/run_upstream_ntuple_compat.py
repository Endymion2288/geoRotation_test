#!/usr/bin/env python3
"""In-memory compatibility shim for upstream faser_ntuple_maker.py bugs.

NEVER modifies any installed Calypso binary!
Handles two documented upstream bugs in unmodified B0/B1/B4/B5 binaries:
  1. `AttributeError: 'NtupleDumperAlg' object has no attribute 'DoOverflowFilter'`
     on real-data jobs (line 408 of official/master 43dc6000 / !529 da076044 / MR A;
     fixed in MR B3 dd655795).
  2. Missing `TrackingGeometry.ActsGeometryRotation` flag registration in B1 (!529)
     when `--inject-b1-rot` is passed.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


def main() -> int:
    argv = list(sys.argv[1:])
    inject_b1_rot = False
    if "--inject-b1-rot" in argv:
        argv.remove("--inject-b1-rot")
        inject_b1_rot = True

    ntup_path = shutil.which("faser_ntuple_maker.py")
    if not ntup_path:
        print("ERROR: faser_ntuple_maker.py not found in PATH", file=sys.stderr)
        return 127

    src = Path(ntup_path).read_text()
    # Patch 1: remove dead DoOverflowFilter kwarg on real-data NtupleDumperAlgCfg call
    for needle in (
        "DoOverflowFilter = args.overflowFilt,",
        "DoOverflowFilter=args.overflowFilt,",
    ):
        if needle in src:
            src = src.replace(needle, "", 1)

    # Patch 2: for B1 / B1_ift (!529), register TrackingGeometry.ActsGeometryRotation = True before lock()
    if inject_b1_rot:
        if "ActsGeometryRotation" not in src:
            lock_needle = "configFlags.lock()"
            if lock_needle not in src:
                print(f"ERROR: expected {lock_needle} in {ntup_path}", file=sys.stderr)
                return 2
            src = src.replace(
                lock_needle,
                'configFlags.addFlag("TrackingGeometry.ActsGeometryRotation", True)\n'
                'print("[run_upstream_ntuple_compat] Injected TrackingGeometry.ActsGeometryRotation = True", flush=True)\n'
                'configFlags.lock()',
                1,
            )
        elif "--rotateACTS" not in argv:
            print(
                f"ERROR: --inject-b1-rot requested on {ntup_path} which already references ActsGeometryRotation "
                "without --rotateACTS in argv",
                file=sys.stderr,
            )
            return 2

    sys.argv = [ntup_path, *argv]
    glb = {"__name__": "__main__", "__file__": ntup_path}
    exec(compile(src, ntup_path, "exec"), glb)
    return 0


if __name__ == "__main__":
    sys.exit(main())
