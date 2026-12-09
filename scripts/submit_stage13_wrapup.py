#!/usr/bin/env python3
"""HTCondor Multi-Core Wrapup Submitter (`S13-B3`) for Stage 13 Gluckstern / Billoir CRLB Study.

Submits a single 8-CPU, 12 GB RAM, 10 GB disk `microcentury` EL9 job running:
  0. Athena 24.0.41 `LD_LIBRARY_PATH` resolution + `stage13_crlb_engine --self-test`
  1. `analysis/stage13_prong_a_extract.py` (frozen Stage 11 S11-B4/B1/B2 & Stage 12 reuse)
  2. `analysis/stage13_analyze.py` (Prong B shard merge, OpenMP `stage13_crlb_engine` grid +
     per-track CRLBs, 3 width estimators + 10k event-clustered bootstrap CIs, Golden Sanity
     4-metrics, prior-inflation ablations, microscopic hit audit, 2-regime waterfall)
  3. `analysis/stage13_figures.py` (6 publication-grade English `faser-mpl-style` figures:
     PNG 300 dpi + per-figure PDF + multipage PDF + `bin_counts.json` under `LCG_107`)

Strict Guardrails (AGENTS.md & RU-05):
  - Queries live `condor_status -schedd` and `condor_q -name <schedd> -totals`.
  - HARD-EXCLUDES `bigbird21.cern.ch` unconditionally.
  - Keeps `.sub`, `run_wrapup.sh`, `initialdir`, and stdio logs strictly on AFS
    `~/condor/geoRotation_test/stage13_gluckstern/wrapup/` (`should_transfer_files = NO`,
    zero `/eos/` paths inside `.sub`).
  - Dry-run is default; explicit `--submit` is required to invoke `condor_submit`.
"""

from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.submit_stage13_gluckstern import (  # noqa: E402
    AFS_SUBMIT_ROOT,
    BUNDLED_ROTATED_MAT,
    CALYPSO_ASETUP_FASER,
    CALYPSO_GIT_SHA,
    CRLB_BIN_DEFAULT,
    FASER_MPL_STYLE_SRC,
    FIELD_MAP_ROOT,
    G4_RAYTRACE_JSON,
    HARD_EXCLUDED_SCHEDDS,
    LCG_SETUP,
    RESULTS_ROOT,
    TIER3_CALYPSO_RUN,
    WAFER_GEOM_JSON,
    atomic_copy_file,
    is_hard_excluded_schedd,
    query_best_schedd,
)

assert "bigbird21.cern.ch" in HARD_EXCLUDED_SCHEDDS, "bigbird21.cern.ch must be hard-excluded"


def freeze_wrapup_assets(
    results_root: Path,
    *,
    crlb_bin_src: Path,
    wafer_geom_src: Path,
    allow_unbuilt: bool,
) -> dict[str, Path]:
    """Freeze wrapup Python scripts, C++17 CRLB engine binary, and wafer geometry into EOS."""
    frozen_root = results_root / "frozen" / "wrapup"
    frozen_code = frozen_root / "code"
    frozen_bin = frozen_root / "bin"
    frozen_geom = frozen_root / "geometry"
    for d in (frozen_code, frozen_bin, frozen_geom):
        d.mkdir(parents=True, exist_ok=True)

    asset_specs = [
        ("prong_a_script", REPO_ROOT / "analysis" / "stage13_prong_a_extract.py", frozen_code / "stage13_prong_a_extract.py", True, "M6 Prong A extractor"),
        ("analyze_script", REPO_ROOT / "analysis" / "stage13_analyze.py", frozen_code / "stage13_analyze.py", True, "M6 statistical analyzer"),
        ("figures_script", REPO_ROOT / "analysis" / "stage13_figures.py", frozen_code / "stage13_figures.py", True, "M6 6-figure suite"),
        ("crlb_bin", crlb_bin_src, frozen_bin / "stage13_crlb_engine", True, "M2 C++17 CRLB engine binary"),
        ("wafer_geom", wafer_geom_src, frozen_geom / "wafer_geometry_FASERNU04.json", False, "M1 192-wafer geometry JSON"),
    ]
    frozen: dict[str, Path] = {}
    for key, src, dst, is_exec, label in asset_specs:
        if src.is_file():
            atomic_copy_file(src, dst, executable=is_exec)
        elif allow_unbuilt:
            print(f"[WARN] --allow-unbuilt dry-run: missing {label} at {src}", file=sys.stderr)
        else:
            raise FileNotFoundError(f"Missing required {label}: {src}")
        frozen[key] = dst

    # Verify frozen external physics inputs exist when not in --allow-unbuilt mode
    for ext_path, label in (
        (FIELD_MAP_ROOT, "3D Halbach magnetic field map"),
        (BUNDLED_ROTATED_MAT, "Bundled rotated ACTS material map"),
        (G4_RAYTRACE_JSON, "Geant4 material ray-trace JSON"),
    ):
        if not ext_path.is_file():
            if allow_unbuilt:
                print(f"[WARN] --allow-unbuilt dry-run: missing {label} at {ext_path}", file=sys.stderr)
            else:
                raise FileNotFoundError(f"Missing required {label}: {ext_path}")

    return frozen


def build_wrapup_shell_script(
    *,
    cpus: int,
    results_root: Path,
    frozen: dict[str, Path],
    field_map: Path,
    acts_material: Path,
    g4_raytrace: Path,
    n_boot: int,
    figures_only: bool,
    skip_prong_a: bool,
    skip_crlb_selftest: bool,
    allow_partial: bool = False,
) -> str:
    """Render the self-contained S13-B3 bash wrapup script."""
    q = shlex.quote
    analysis_dir = results_root / "analysis"
    figures_dir = results_root / "figures"
    prong_a_json = analysis_dir / "prong_a_summary.json"
    summary_json = analysis_dir / "stage13_summary.json"
    bin_counts_json = analysis_dir / "bin_counts.json"
    status_json = results_root / "wrapup_status.json"
    b1_manifest = results_root / "batches" / "scan3st" / "tasks.json"
    b2_manifest = results_root / "batches" / "scan4st" / "tasks.json"

    lines = [
        "#!/usr/bin/env bash",
        "# Stage 13 Multi-Core Wrapup Job (S13-B3): OpenMP CRLB + Prong A/B Analysis + 6 Figures",
        "set -euo pipefail",
        "",
        f"export OMP_NUM_THREADS={int(cpus)}",
        f"export OPENBLAS_NUM_THREADS={int(cpus)}",
        f"export MKL_NUM_THREADS={int(cpus)}",
        f"export NUMEXPR_NUM_THREADS={int(cpus)}",
        "export PYTHONDONTWRITEBYTECODE=1",
        "export CCACHE_DISABLE=1",
        "",
        'SCRATCH_BASE="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}"',
        'WORK_ROOT="${SCRATCH_BASE}/work_s13_wrapup_$$"',
        'mkdir -p "$WORK_ROOT/env_setup" "$WORK_ROOT/mplconfig"',
        'export MPLCONFIGDIR="$WORK_ROOT/mplconfig"',
        "cleanup() {",
        '    rm -rf "$WORK_ROOT"',
        "}",
        "trap cleanup EXIT",
        "",
        'WORKER_HOST="$(hostname -f 2>/dev/null || hostname)"',
        f'echo "[$(date -u +%FT%TZ)] Stage 13 Wrapup (S13-B3) starting on ${{WORKER_HOST}} (cpus={int(cpus)})"',
        "",
        f"RESULTS_ROOT={q(str(results_root))}",
        f"ANALYSIS_DIR={q(str(analysis_dir))}",
        f"FIGURES_DIR={q(str(figures_dir))}",
        f"CRLB_BIN={q(str(frozen['crlb_bin']))}",
        f"WAFER_GEOM={q(str(frozen['wafer_geom']))}",
        f"PRONG_A_SCRIPT={q(str(frozen['prong_a_script']))}",
        f"ANALYZE_SCRIPT={q(str(frozen['analyze_script']))}",
        f"FIGURES_SCRIPT={q(str(frozen['figures_script']))}",
        f"FIELD_MAP={q(str(field_map))}",
        f"ACTS_MATERIAL={q(str(acts_material))}",
        f"G4_RAYTRACE={q(str(g4_raytrace))}",
        f"ASETUP_FASER={q(str(CALYPSO_ASETUP_FASER))}",
        f"TIER3_RUN={q(str(TIER3_CALYPSO_RUN))}",
        f"PRONG_A_JSON={q(str(prong_a_json))}",
        f"SUMMARY_JSON={q(str(summary_json))}",
        f"BIN_COUNTS_JSON={q(str(bin_counts_json))}",
        f"STATUS_JSON={q(str(status_json))}",
        f"B1_MANIFEST={q(str(b1_manifest))}",
        f"B2_MANIFEST={q(str(b2_manifest))}",
        f"ALLOW_PARTIAL={1 if allow_partial else 0}",
        f"N_BOOT={int(n_boot)}",
        f"CPUS={int(cpus)}",
        'mkdir -p "$ANALYSIS_DIR" "$FIGURES_DIR"',
        "",
        "T0=$(date +%s)",
        "WALL_SELFTEST=0",
        "WALL_PRONG_A=0",
        "WALL_ANALYZE=0",
        "WALL_FIGURES=0",
        "",
        "# Resolve complete Athena 24.0.41 (ROOT 6.28.12) runtime environment once in an isolated",
        "# subshell so the Athena-compiled C++17 OpenMP binary `stage13_crlb_engine` never sees",
        "# LCG_107 (ROOT 6.34.02) ROOTSYS / include / Cling dictionary environment variables.",
        'CRLB_WRAPPER="$WORK_ROOT/run_crlb_engine.sh"',
    ]

    if not figures_only:
        lines.extend(
            [
                'echo "[$(date -u +%FT%TZ)] Step 0/4: Resolving Athena 24.0.41 runtime for stage13_crlb_engine..."',
                'ATHENA_ENV_JSON="$WORK_ROOT/athena_runtime_env.json"',
                "(",
                "    set --",
                "    set +eu",
                "    export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase",
                '    cd "$WORK_ROOT/env_setup"',
                '    source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$WORK_ROOT/athena_env.log" 2>&1',
                "    ENV_RC=$?",
                "    if [[ $ENV_RC -eq 0 ]]; then",
                '        if [[ -f "$ASETUP_FASER" ]]; then',
                '            source "${AtlasSetup}/scripts/asetup.sh" --input="$ASETUP_FASER" Athena,24.0.41 >> "$WORK_ROOT/athena_env.log" 2>&1',
                "        else",
                '            source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41 >> "$WORK_ROOT/athena_env.log" 2>&1',
                "        fi",
                "        ENV_RC=$?",
                "    fi",
                '    if [[ $ENV_RC -eq 0 && -f "${TIER3_RUN}/setup.sh" ]]; then',
                '        source "${TIER3_RUN}/setup.sh" >> "$WORK_ROOT/athena_env.log" 2>&1',
                "        ENV_RC=$?",
                "    fi",
                '    if [[ $ENV_RC -ne 0 ]]; then',
                '        tail -n 60 "$WORK_ROOT/athena_env.log" >&2 || true',
                '        exit "$ENV_RC"',
                "    fi",
                '    python3 - "$ATHENA_ENV_JSON" <<\'PY_CAP\'',
                "import json, os, sys",
                'keys = ("LD_LIBRARY_PATH", "ROOTSYS", "ROOT_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "CPATH", "CLING_STANDARD_PCH", "PYTHONPATH")',
                'payload = {k: os.environ.get(k) for k in keys}',
                'open(sys.argv[1], "w").write(json.dumps(payload, indent=2) + "\\n")',
                "PY_CAP",
                ")",
                'python3 - "$ATHENA_ENV_JSON" "$CRLB_WRAPPER" "$CRLB_BIN" "$CPUS" <<\'PY_WRAP\'',
                "import json, shlex, sys",
                "from pathlib import Path",
                "env_map = json.loads(Path(sys.argv[1]).read_text())",
                "wrapper_p = Path(sys.argv[2])",
                "crlb_bin = sys.argv[3]",
                "cpus = int(sys.argv[4])",
                "out = ['#!/usr/bin/env bash', 'set -euo pipefail', f'export OMP_NUM_THREADS=\"${{OMP_NUM_THREADS:-{cpus}}}\"']",
                'for k in ("LD_LIBRARY_PATH", "ROOTSYS", "ROOT_INCLUDE_PATH", "CPLUS_INCLUDE_PATH", "CPATH", "CLING_STANDARD_PCH", "PYTHONPATH"):',
                "    val = env_map.get(k)",
                "    if val:",
                "        out.append(f'export {k}={shlex.quote(val)}')",
                "    else:",
                "        out.append(f'unset {k}')",
                'out.append(f\'exec {shlex.quote(crlb_bin)} "$@"\')',
                'wrapper_p.write_text("\\n".join(out) + "\\n")',
                "wrapper_p.chmod(0o755)",
                "PY_WRAP",
                "",
            ]
        )
        if not skip_crlb_selftest:
            lines.extend(
                [
                    'echo "[$(date -u +%FT%TZ)] Running stage13_crlb_engine --self-test (Billoir vs GBL < 1e-10)..."',
                    "TS0=$(date +%s)",
                    '"$CRLB_WRAPPER" --self-test --field-map "$FIELD_MAP" --output "$ANALYSIS_DIR/crlb_selftest.json"',
                    "WALL_SELFTEST=$(($(date +%s) - TS0))",
                    "",
                ]
            )

    lines.extend(
        [
            "# Activate official LCG_107 + faser-mpl-style analysis & plotting stack",
            "set --",
            "set +eu",
            f"source {q(LCG_SETUP)}",
            "set -eu",
            f'export PYTHONPATH="{FASER_MPL_STYLE_SRC}:{REPO_ROOT}:${{PYTHONPATH:-}}"',
            'python3 -c "import numpy, scipy, uproot, matplotlib, faser_mpl_style; print(\'LCG_107 stack OK: matplotlib\', matplotlib.__version__, \'numpy\', numpy.__version__, \'uproot\', uproot.__version__)"',
            "",
        ]
    )

    if not figures_only and not skip_prong_a:
        lines.extend(
            [
                'echo "[$(date -u +%FT%TZ)] Step 1/3: Extracting frozen Prong A (Stage 11 S11-B4/B1/B2 + Stage 12)..."',
                "TS1=$(date +%s)",
                'python3 "$PRONG_A_SCRIPT" \\',
                '    --results-root "$RESULTS_ROOT" \\',
                '    --output "$PRONG_A_JSON" \\',
                '    --n-boot "$N_BOOT" \\',
                '    --threads "$CPUS"',
                "WALL_PRONG_A=$(($(date +%s) - TS1))",
                "",
            ]
        )

    if not figures_only:
        lines.extend(
            [
                'echo "[$(date -u +%FT%TZ)] Step 2/3: Running full Stage 13 statistical engine (OpenMP CRLB + 10k bootstrap)..."',
                "TS2=$(date +%s)",
                "ANALYZE_CMD=(",
                '    python3 "$ANALYZE_SCRIPT"',
                '    --results-root "$RESULTS_ROOT"',
                '    --prong-a-json "$PRONG_A_JSON"',
                '    --crlb-bin "$CRLB_WRAPPER"',
                '    --wafer-geom "$WAFER_GEOM"',
                '    --field-map "$FIELD_MAP"',
                '    --acts-material "$ACTS_MATERIAL"',
                '    --g4-raytrace "$G4_RAYTRACE"',
                '    --n-boot "$N_BOOT"',
                '    --threads "$CPUS"',
                '    --output-dir "$ANALYSIS_DIR"',
                ")",
                'if [[ -f "$B1_MANIFEST" ]]; then',
                '    ANALYZE_CMD+=(--b1-manifest "$B1_MANIFEST")',
                "fi",
                'if [[ -f "$B2_MANIFEST" ]]; then',
                '    ANALYZE_CMD+=(--b2-manifest "$B2_MANIFEST")',
                "fi",
                'if [[ "$ALLOW_PARTIAL" == "1" ]]; then',
                "    ANALYZE_CMD+=(--allow-partial)",
                "fi",
                '"${ANALYZE_CMD[@]}"',
                "WALL_ANALYZE=$(($(date +%s) - TS2))",
                "",
            ]
        )

    lines.extend(
        [
            'echo "[$(date -u +%FT%TZ)] Step 3/3: Rendering 6 publication-grade faser-mpl-style English figures..."',
            "TS3=$(date +%s)",
            'python3 "$FIGURES_SCRIPT" \\',
            '    --summary-json "$SUMMARY_JSON" \\',
            '    --bin-counts-json "$BIN_COUNTS_JSON" \\',
            '    --output-dir "$FIGURES_DIR"',
            "WALL_FIGURES=$(($(date +%s) - TS3))",
            "",
            "WALL_TOTAL=$(($(date +%s) - T0))",
            'python3 - "$STATUS_JSON" "$WORKER_HOST" "$CPUS" "$N_BOOT" "$WALL_SELFTEST" "$WALL_PRONG_A" "$WALL_ANALYZE" "$WALL_FIGURES" "$WALL_TOTAL" "$SUMMARY_JSON" "$BIN_COUNTS_JSON" "$FIGURES_DIR" <<\'PY\'',
            "import datetime, json, sys",
            "from pathlib import Path",
            "out_p = Path(sys.argv[1])",
            "status = {",
            '    "status": "ok",',
            '    "batch_id": "S13-B3",',
            '    "completed_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),',
            '    "worker_host": sys.argv[2],',
            '    "cpus": int(sys.argv[3]),',
            '    "n_boot": int(sys.argv[4]),',
            '    "wall_seconds": {',
            '        "crlb_selftest": int(sys.argv[5]),',
            '        "prong_a": int(sys.argv[6]),',
            '        "analyze": int(sys.argv[7]),',
            '        "figures": int(sys.argv[8]),',
            '        "total": int(sys.argv[9]),',
            "    },",
            '    "summary_json": sys.argv[10],',
            '    "bin_counts_json": sys.argv[11],',
            '    "figures_dir": sys.argv[12],',
            "}",
            'tmp = out_p.with_name(out_p.name + ".tmp")',
            'tmp.write_text(json.dumps(status, indent=2) + "\\n")',
            "tmp.replace(out_p)",
            "PY",
            'echo "[$(date -u +%FT%TZ)] Stage 13 Wrapup (S13-B3) COMPLETE in ${WALL_TOTAL}s"',
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Submit Stage 13 Multi-Core HTCondor Wrapup Job (S13-B3: 8 CPUs, 12 GB RAM, LCG_107)."
    )
    parser.add_argument("--results-root", type=Path, default=RESULTS_ROOT)
    parser.add_argument("--afs-submit-root", type=Path, default=AFS_SUBMIT_ROOT)
    parser.add_argument("--crlb-bin", type=Path, default=CRLB_BIN_DEFAULT)
    parser.add_argument("--wafer-geom", type=Path, default=WAFER_GEOM_JSON)
    parser.add_argument("--field-map", type=Path, default=FIELD_MAP_ROOT)
    parser.add_argument("--acts-material", type=Path, default=BUNDLED_ROTATED_MAT)
    parser.add_argument("--g4-raytrace", type=Path, default=G4_RAYTRACE_JSON)
    parser.add_argument("--cpus", type=int, default=8)
    parser.add_argument("--memory-mb", type=int, default=12000)
    parser.add_argument("--disk-gb", type=int, default=10)
    parser.add_argument("--flavour", default="microcentury")
    parser.add_argument("--n-boot", type=int, default=10000)
    parser.add_argument("--schedd", default="", help="Optional manual schedd override (bigbird21 hard-rejected).")
    parser.add_argument(
        "--exclude-schedd",
        action="append",
        default=[],
        help="Additional schedd to exclude (bigbird21.cern.ch is always hard-excluded).",
    )
    parser.add_argument("--figures-only", action="store_true", help="Re-render 6 figures from existing stage13_summary.json only.")
    parser.add_argument("--skip-prong-a", action="store_true", help="Reuse existing prong_a_summary.json.")
    parser.add_argument("--skip-crlb-selftest", action="store_true", help="Skip stage13_crlb_engine --self-test gate.")
    parser.add_argument("--allow-partial", action="store_true", help="Allow partial shard coverage in stage13_analyze.py (default: strict full coverage).")
    parser.add_argument("--dry-run", action="store_true", help="Prepare wrapper, .sub, and manifest without submitting (default).")
    parser.add_argument("--submit", action="store_true", help="Explicitly invoke condor_submit for S13-B3.")
    parser.add_argument(
        "--allow-unbuilt",
        action="store_true",
        help="Dry-run only: allow generating wrapup files before M1/M2/M6 artifacts exist.",
    )
    args = parser.parse_args(argv)

    if args.submit and args.dry_run:
        parser.error("Cannot pass both --submit and --dry-run")
    if args.submit and args.allow_unbuilt:
        parser.error("Cannot pass --allow-unbuilt with --submit; all frozen assets must exist before submission")
    if args.schedd and is_hard_excluded_schedd(args.schedd):
        raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {args.schedd}")

    results_root: Path = args.results_root
    results_root.mkdir(parents=True, exist_ok=True)

    frozen = freeze_wrapup_assets(
        results_root,
        crlb_bin_src=args.crlb_bin,
        wafer_geom_src=args.wafer_geom,
        allow_unbuilt=args.allow_unbuilt,
    )

    schedd_info = query_best_schedd(
        results_root,
        exclude_schedds=args.exclude_schedd,
        suffix="_wrapup",
        requested_schedd=args.schedd,
    )
    schedd = schedd_info["schedd"]

    sub_dir = args.afs_submit_root / "wrapup"
    logs_dir = sub_dir / "logs"
    sub_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    wrapper = sub_dir / "run_wrapup.sh"
    wrapper_text = build_wrapup_shell_script(
        cpus=args.cpus,
        results_root=results_root,
        frozen=frozen,
        field_map=args.field_map,
        acts_material=args.acts_material,
        g4_raytrace=args.g4_raytrace,
        n_boot=args.n_boot,
        figures_only=args.figures_only,
        skip_prong_a=args.skip_prong_a,
        skip_crlb_selftest=args.skip_crlb_selftest,
        allow_partial=args.allow_partial,
    )
    wrapper.write_text(wrapper_text)
    wrapper.chmod(0o755)

    sub_file = sub_dir / "stage13_wrapup.sub"
    sub_content = (
        f"universe = vanilla\n"
        f"initialdir = {sub_dir}\n"
        f"executable = {wrapper}\n"
        f"request_cpus = {int(args.cpus)}\n"
        f"request_memory = {int(args.memory_mb)}MB\n"
        f"request_disk = {int(args.disk_gb)}GB\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "{args.flavour}"\n'
        f'+GeoRotationStage = "Stage13_Gluckstern_S13_B3_Wrapup"\n'
        f"getenv = False\n"
        f"should_transfer_files = NO\n"
        f'environment = "CCACHE_DISABLE=1 HOME={Path.home()}"\n'
        f"output = {logs_dir}/wrapup.$(Cluster).$(Process).out\n"
        f"error = {logs_dir}/wrapup.$(Cluster).$(Process).err\n"
        f"log = {logs_dir}/wrapup.events.log\n"
        f"queue 1\n"
    )
    if "/eos/" in sub_content:
        raise RuntimeError(
            f"Wrapup submit file {sub_file} contains an /eos/ path; violating AFS-only .sub guardrail!"
        )
    sub_file.write_text(sub_content)

    cluster_id: int | None = None
    cluster_stdout: str | None = None
    if args.submit:
        cluster_stdout = subprocess.check_output(
            ["condor_submit", "-name", schedd, str(sub_file)],
            text=True,
        ).strip()
        for tok in cluster_stdout.split():
            if tok.endswith(".") and tok[:-1].isdigit():
                cluster_id = int(tok[:-1])
                break

    manifest: dict[str, Any] = {
        "schema_version": 1,
        "stage": "stage13_gluckstern",
        "batch_id": "S13-B3",
        "mode": "submit" if args.submit else "dry_run",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "query_timestamp_utc": schedd_info["query_timestamp_utc"],
        "calypso_git_sha": CALYPSO_GIT_SHA,
        "tier3_calypso_run": str(TIER3_CALYPSO_RUN),
        "results_root": str(results_root),
        "afs_submit_dir": str(sub_dir),
        "afs_logs_dir": str(logs_dir),
        "wrapper_script": str(wrapper),
        "submit_file": str(sub_file),
        "submit_file_bytes": sub_file.stat().st_size,
        "cpus": int(args.cpus),
        "memory_mb": int(args.memory_mb),
        "disk_gb": int(args.disk_gb),
        "flavour": args.flavour,
        "n_boot": int(args.n_boot),
        "figures_only": bool(args.figures_only),
        "skip_prong_a": bool(args.skip_prong_a),
        "skip_crlb_selftest": bool(args.skip_crlb_selftest),
        "allow_partial": bool(args.allow_partial),
        "lcg_setup": LCG_SETUP,
        "faser_mpl_style_src": FASER_MPL_STYLE_SRC,
        "frozen_assets": {k: str(v) for k, v in frozen.items()},
        "schedd": schedd,
        "schedd_selection_rationale": schedd_info["selection_rationale"],
        "hard_excluded_schedds": schedd_info["hard_excluded_schedds"],
        "user_excluded_schedds": schedd_info["user_excluded_schedds"],
        "candidate_schedds": schedd_info["candidate_schedds"],
        "failed_schedd_probes": schedd_info["failed_probes"],
        "schedd_load_file": schedd_info["schedd_load_file"],
        "schedd_queue_file": schedd_info["schedd_queue_file"],
        "schedd_queue_totals": schedd_info["schedd_queue_totals"],
        "submitted": bool(args.submit),
        "cluster_id": cluster_id,
        "cluster_stdout": cluster_stdout,
    }

    manifest_path = results_root / "condor_manifest_wrapup.json"
    tmp_manifest = manifest_path.with_name(manifest_path.name + ".tmp")
    tmp_manifest.write_text(json.dumps(manifest, indent=2) + "\n")
    tmp_manifest.replace(manifest_path)

    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
