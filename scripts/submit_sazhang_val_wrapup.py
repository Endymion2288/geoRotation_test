#!/usr/bin/env python3
"""Submit HTCondor Wrapup Job (4 CPUs, 8000 MB RAM) under LCG_107 + faser-mpl-style."""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import subprocess
import sys
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.submit_sazhang_val import AFS_SUBMIT_ROOT, HARD_EXCLUDED_SCHEDDS, VAL_ROOT, query_best_schedd  # noqa: E402


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Submit Phase 4B HTCondor wrapup merge & plotting job.")
    parser.add_argument("--val-root", type=Path, default=VAL_ROOT)
    parser.add_argument("--cpus", type=int, default=4)
    parser.add_argument("--memory-mb", type=int, default=8000)
    parser.add_argument("--schedd", default="")
    parser.add_argument("--exclude-schedd", action="append", default=[])
    parser.add_argument("--figures-only", action="store_true")
    parser.add_argument("--submit", action="store_true")
    args = parser.parse_args(argv)

    args.val_root.mkdir(parents=True, exist_ok=True)
    if args.schedd:
        if args.schedd in HARD_EXCLUDED_SCHEDDS:
            raise RuntimeError(f"HARD EXCLUDED schedd {args.schedd}")
        schedd = args.schedd
    else:
        schedd, _, _, _ = query_best_schedd(args.val_root, args.exclude_schedd, suffix="_wrapup")

    sub_dir = AFS_SUBMIT_ROOT / "wrapup"
    logs_dir = sub_dir / "logs"
    sub_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    fig_flag = " --figures-only" if args.figures_only else ""
    wrapper = sub_dir / "run_wrapup.sh"
    wrapper.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f"export OMP_NUM_THREADS={args.cpus} OPENBLAS_NUM_THREADS={args.cpus} MKL_NUM_THREADS={args.cpus}\n"
        "export PYTHONDONTWRITEBYTECODE=1 CCACHE_DISABLE=1\n"
        "export MPLCONFIGDIR=\"${_CONDOR_SCRATCH_DIR:-/tmp}/mplconfig\"\n"
        "mkdir -p \"$MPLCONFIGDIR\"\n"
        "echo \"[$(date -u +%FT%TZ)] Phase 4B Wrapup starting on $(hostname -f)\"\n"
        "set +u\n"
        "source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh\n"
        "set -u\n"
        "export PYTHONPATH=\"/eos/home-x/xcheng/FASER/faser-mpl-style/src:/eos/home-x/xcheng/FASER/geoRotation_test:${PYTHONPATH:-}\"\n"
        "python3 -c \"import matplotlib, faser_mpl_style; print('matplotlib:', matplotlib.__version__, 'faser-mpl-style OK')\"\n"
        f"python3 /eos/home-x/xcheng/FASER/geoRotation_test/analysis/sazhang_val_wrapup.py --val-root {args.val_root}{fig_flag}\n"
        "echo \"[$(date -u +%FT%TZ)] Phase 4B Wrapup COMPLETE\"\n"
    )
    wrapper.chmod(0o755)

    sub_file = sub_dir / "sazhang_val_wrapup.sub"
    sub_file.write_text(
        f"universe = vanilla\n"
        f"initialdir = {sub_dir}\n"
        f"executable = {wrapper}\n"
        f"request_cpus = {args.cpus}\n"
        f"request_memory = {args.memory_mb}MB\n"
        f"request_disk = 8GB\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "microcentury"\n'
        f'+GeoRotationStage = "SazhangMR_Phase4B_Wrapup"\n'
        f"getenv = False\n"
        f"should_transfer_files = NO\n"
        f'environment = "CCACHE_DISABLE=1 HOME=/afs/cern.ch/user/x/xcheng"\n'
        f"output = {logs_dir}/wrapup.$(Cluster).$(Process).out\n"
        f"error = {logs_dir}/wrapup.$(Cluster).$(Process).err\n"
        f"log = {logs_dir}/wrapup.events.log\n"
        f"queue 1\n"
    )

    rec = {
        "schema_version": 1,
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "schedd": schedd,
        "submit_file": str(sub_file),
        "cpus": args.cpus,
        "memory_mb": args.memory_mb,
        "val_root": str(args.val_root),
        "submitted": False,
        "cluster_id": None,
        "cluster_stdout": None,
    }
    if args.submit:
        out_s = subprocess.check_output(["condor_submit", "-name", schedd, str(sub_file)], text=True).strip()
        rec["cluster_stdout"] = out_s
        rec["submitted"] = True
        for tok in out_s.split():
            if tok.endswith(".") and tok[:-1].isdigit():
                rec["cluster_id"] = int(tok[:-1])
                break
    (args.val_root / "condor_manifest_wrapup.json").write_text(json.dumps(rec, indent=2) + "\n")
    print(json.dumps(rec, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
