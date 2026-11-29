#!/usr/bin/env python3
"""Submit multi-core HTCondor wrap-up job for Wave 4 Gate P1 analysis & faser-mpl-style figures."""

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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Submit 8-core HTCondor wrap-up job for Wave 4 analysis & figures.")
    parser.add_argument(
        "--out-root",
        type=Path,
        default=Path("/eos/home-x/xcheng/FASER/geoRotation_test_results/stage10_mr_refactor/wave4_mr_integration_e74961b0"),
    )
    parser.add_argument("--expected-110038-events", type=int, default=20000)
    parser.add_argument("--cpus", type=int, default=8)
    parser.add_argument("--memory-mb", type=int, default=16000)
    parser.add_argument("--schedd", default="bigbird20.cern.ch")
    parser.add_argument("--figures-only", action="store_true")
    parser.add_argument("--submit", action="store_true")
    args = parser.parse_args(argv)

    if args.schedd == "bigbird21.cern.ch":
        raise RuntimeError("HARD EXCLUDED schedd bigbird21.cern.ch")

    sub_dir = Path.home() / "condor" / "geoRotation_test" / "stage10_mr_refactor" / "wave4_wrapup"
    sub_dir.mkdir(parents=True, exist_ok=True)
    wrapper = sub_dir / "run_wrapup.sh"
    fig_flag = " --figures-only" if args.figures_only else ""
    wrapper.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f"export OMP_NUM_THREADS={args.cpus} OPENBLAS_NUM_THREADS={args.cpus} MKL_NUM_THREADS={args.cpus}\n"
        "export PYTHONDONTWRITEBYTECODE=1 CCACHE_DISABLE=1\n"
        "export MPLCONFIGDIR=\"${_CONDOR_SCRATCH_DIR:-/tmp}/mplconfig\"\n"
        "mkdir -p \"$MPLCONFIGDIR\"\n"
        "echo \"[$(date -u +%FT%TZ)] Wave 4 Wrap-Up starting on $(hostname -f)\"\n"
        "set +eu\n"
        "source /cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh\n"
        "set -eu\n"
        "export PYTHONPATH=\"/eos/home-x/xcheng/FASER/faser-mpl-style/src:/eos/home-x/xcheng/FASER/geoRotation_test:${PYTHONPATH:-}\"\n"
        "python3 -c \"import matplotlib, faser_mpl_style; print('matplotlib:', matplotlib.__version__, 'faser-mpl-style OK')\"\n"
        "python3 /eos/home-x/xcheng/FASER/geoRotation_test/analysis/wave4_analyze_and_plot.py \\\n"
        f"    --out-root {args.out_root} \\\n"
        f"    --threads {args.cpus} \\\n"
        "    --n-boot 1000 \\\n"
        f"    --expected-110038-events {args.expected_110038_events} \\\n"
        f"    --reuse-existing{fig_flag}\n"
        "echo \"[$(date -u +%FT%TZ)] Wave 4 Wrap-Up COMPLETE\"\n"
    )
    wrapper.chmod(0o755)

    sub_file = sub_dir / "wave4_wrapup.sub"
    sub_file.write_text(
        f"universe = vanilla\n"
        f"executable = {wrapper}\n"
        f"request_cpus = {args.cpus}\n"
        f"request_memory = {args.memory_mb}MB\n"
        f"request_disk = 8GB\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "microcentury"\n'
        f'+GeoRotationStage = "S10_Wave4_WrapUp"\n'
        f"getenv = False\n"
        f"should_transfer_files = NO\n"
        f'environment = "CCACHE_DISABLE=1 HOME=/afs/cern.ch/user/x/xcheng"\n'
        f"output = {sub_dir}/wrapup.$(Cluster).$(Process).out\n"
        f"error = {sub_dir}/wrapup.$(Cluster).$(Process).err\n"
        f"log = {sub_dir}/wrapup.events.log\n"
        f"queue 1\n"
    )

    rec = {
        "schema_version": 1,
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "schedd": args.schedd,
        "submit_file": str(sub_file),
        "cpus": args.cpus,
        "memory_mb": args.memory_mb,
        "expected_110038_events": args.expected_110038_events,
        "submitted": False,
        "cluster_id": None,
    }
    if args.submit:
        out_s = subprocess.check_output(["condor_submit", "-name", args.schedd, str(sub_file)], text=True).strip()
        rec["cluster_stdout"] = out_s
        rec["submitted"] = True
        for tok in out_s.split():
            if tok.endswith(".") and tok[:-1].isdigit():
                rec["cluster_id"] = int(tok[:-1])
                break
    (args.out_root / "condor_manifest_wrapup.json").write_text(json.dumps(rec, indent=2) + "\n")
    print(json.dumps(rec, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
