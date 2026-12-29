#!/usr/bin/env python3
"""In-memory compatibility shim for upstream Calypso faser_reco.py:211 typo.

Upstream official/master (43dc6000) and !529 (da076044) have a print typo:
    print(f"Override global tag configFlags.IOVDb.GlobalTag = {args.config}")
which raises AttributeError whenever `--cond <GlobalTag>` is passed.

This wrapper NEVER modifies any installed Calypso binary: it reads the active
`faser_reco.py` from PATH in memory, replaces ONLY `{args.config}` -> `{args.cond}`
in that single print statement, and executes the unmodified script verbatim so
all Phase F arms run with identical GlobalTag (`OFLCOND-FASER-05/06`).
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


def main() -> int:
    reco_path = shutil.which("faser_reco.py")
    if not reco_path:
        print("ERROR: faser_reco.py not found in PATH", file=sys.stderr)
        return 127
    src = Path(reco_path).read_text()
    needle = "{args.config}"
    if needle not in src:
        print(f"ERROR: expected {needle} not found in {reco_path}", file=sys.stderr)
        return 2
    patched = src.replace(needle, "{args.cond}", 1)
    sys.argv = [reco_path, *sys.argv[1:]]
    glb = {"__name__": "__main__", "__file__": reco_path}
    exec(compile(patched, reco_path, "exec"), glb)
    return 0


if __name__ == "__main__":
    sys.exit(main())
