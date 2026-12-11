#!/usr/bin/env python3
"""HTCondor 8-Core SSD-Staged Submitter for Stage 15 Charge Mis-ID Analysis & Figures.

Submits ONE 8-core HTCondor EL9 job (`request_cpus = 8`, `request_memory = 16000`,
`request_disk = 8000000`, `+JobFlavour = "microcentury"`) under `LCG_107` running:
  0. Local-SSD staging (`$WORK_ROOT/local_stage/`) BEFORE sourcing `LCG_107`:
     - `analysis/stage15_charge_misid.py` (+ repo `analysis/*.py`, `configs/*.py`, `scripts/*.py`)
     - `analysis/stage15_charge_misid_figures.py` & `faser-mpl-style/src` (unless `--skip-figures`)
     - `stage15_summary.json`
     - Complete `S15-B1` `scan3st` (`~44 MB`, 112 shards), `S15-B2` `scan4st` (`~58 MB`,
       140 shards), and `S15-B3` `mc24` (`~40 MB`, 100 shards) inputs to local SSD scratch
       to eliminate EOS FUSE contention across 8 `spawn` workers.
  1. `analysis/stage15_charge_misid.py --workers 8`:
     Computes exact charge mis-ID rates, Clopper-Pearson 95% CIs, one-sided 95% CL upper
     limits, Wilson 95% CIs, exact per-shard `summary.json` closure (0 mismatches across
     all 252 shards), Gaussian/CRLB benchmarks, event-paired McNemar comparisons,
     interpolated thresholds, flipped-track forensics, and MC24 100k aggregation,
     publishing `charge_misid_summary.json` atomically to EOS.
  2. `analysis/stage15_charge_misid_figures.py` (unless `--skip-figures`):
     Renders the English `faser-mpl-style` publication figure suite, multi-page PDF report,
     `figures_index.json`, and `bin_counts.json`, publishing atomically to EOS.
  3. Writes atomic PID-scoped `charge_misid_status.json` recording exit codes, walltimes,
     GNU `/usr/bin/time -v` peak RSS, local staging size, and verified output paths.

Strict Guardrails (AGENTS.md & Stage 15):
  - Queries live `condor_status -schedd` and `condor_q -name <schedd> -totals`.
  - HARD-EXCLUDES BOTH `bigbird20.cern.ch` AND `bigbird21.cern.ch` unconditionally.
  - Writes `.sub`, `run_charge_misid.sh`, `initialdir`, and stdio logs strictly on AFS
    `~/condor/geoRotation_test/stage15_fasernu04_material/charge_misid/`
    (`should_transfer_files = NO`, `getenv = False`, ZERO `/eos/` paths inside `.sub`).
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

from scripts.submit_stage15_fasernu04_material import (  # noqa: E402
    AFS_SUBMIT_ROOT,
    CALYPSO_STAGE15_GIT_SHA,
    RESULTS_ROOT,
    STAGE15_HARD_EXCLUDED_SCHEDDS,
    atomic_write_json,
    is_hard_excluded_schedd,
    query_best_schedd,
)

assert "bigbird20.cern.ch" in STAGE15_HARD_EXCLUDED_SCHEDDS, "bigbird20.cern.ch must be hard-excluded"
assert "bigbird21.cern.ch" in STAGE15_HARD_EXCLUDED_SCHEDDS, "bigbird21.cern.ch must be hard-excluded"

LCG_SETUP = "/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh"
FASER_MPL_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")

ANALYZE_SCRIPT_DEFAULT = REPO_ROOT / "analysis" / "stage15_charge_misid.py"
FIGURES_SCRIPT_DEFAULT = REPO_ROOT / "analysis" / "stage15_charge_misid_figures.py"

S15_B1_DIR_DEFAULT = RESULTS_ROOT / "shards" / "scan3st"
S15_B2_DIR_DEFAULT = RESULTS_ROOT / "shards" / "scan4st"
S15_MC24_DIR_DEFAULT = RESULTS_ROOT / "mc24_val" / "shards" / "mc"
S15_SUMMARY_DEFAULT = RESULTS_ROOT / "analysis" / "stage15_summary.json"
CHARGE_MISID_RESULTS_SUBDIR = "charge_misid"


def verify_charge_misid_inputs(
    *,
    analyze_script: Path,
    figures_script: Path,
    b1_dir: Path,
    b2_dir: Path,
    mc24_dir: Path,
    stage15_summary: Path,
    charge_misid_summary: Path,
    skip_figures: bool,
    figures_only: bool,
    allow_unbuilt: bool,
) -> list[str]:
    """Fail-fast verification that required EOS/CVMFS inputs exist on disk."""
    req_files: list[tuple[str, Path]] = [
        ("lcg_setup", Path(LCG_SETUP)),
    ]
    req_dirs: list[tuple[str, Path]] = []

    if figures_only:
        req_files.append(("charge_misid_summary", charge_misid_summary))
    else:
        req_files.extend(
            [
                ("analyze_script", analyze_script),
                ("stage15_summary", stage15_summary),
            ]
        )
        mc_100116 = (mc24_dir / "100116") if (mc24_dir / "100116").is_dir() else (mc24_dir / "mc" / "100116")
        mc_100117 = (mc24_dir / "100117") if (mc24_dir / "100117").is_dir() else (mc24_dir / "mc" / "100117")
        req_dirs.extend(
            [
                ("b1_dir", b1_dir),
                ("b2_dir", b2_dir),
                ("mc24_100116", mc_100116),
                ("mc24_100117", mc_100117),
            ]
        )

    if not skip_figures:
        req_files.append(("figures_script", figures_script))
        req_dirs.append(("faser_mpl_style_src", FASER_MPL_STYLE_SRC))

    missing: list[str] = []
    for label, p in req_files:
        if not p.is_file():
            missing.append(f"{label}={p}")
    for label, p in req_dirs:
        if not p.is_dir():
            missing.append(f"{label}={p}")

    if missing:
        if allow_unbuilt:
            print(f"[WARN] --allow-unbuilt dry-run: missing inputs: {missing}", file=sys.stderr)
        else:
            raise FileNotFoundError(
                "Missing required Stage 15 charge mis-ID input(s): " + ", ".join(missing)
            )
    return missing


def build_charge_misid_shell_script(
    *,
    cpus: int,
    charge_misid_root: Path,
    analyze_script: Path,
    figures_script: Path,
    b1_dir: Path,
    b2_dir: Path,
    mc24_dir: Path,
    stage15_summary: Path,
    expected_b1_shards: int,
    expected_b2_shards: int,
    expected_mc24_shards: int,
    skip_figures: bool,
    figures_only: bool,
    allow_partial: bool,
) -> str:
    """Render self-contained 8-core SSD-staged LCG_107 charge mis-ID worker script (stored on AFS)."""
    q = shlex.quote
    analysis_dir = charge_misid_root / "analysis"
    figures_dir = charge_misid_root / "figures"
    summary_json = analysis_dir / "charge_misid_summary.json"
    report_pdf = figures_dir / "stage15_charge_misid_report.pdf"
    figures_index_json = figures_dir / "figures_index.json"
    figures_bin_counts_json = figures_dir / "bin_counts.json"
    status_json = charge_misid_root / "charge_misid_status.json"

    lines = [
        "#!/usr/bin/env bash",
        "# Stage 15 8-Core SSD-Staged Charge Mis-ID Analysis & Figures Worker",
        "set -euo pipefail",
        "",
        "# Keep BLAS/OpenMP single-threaded inside Python ProcessPoolExecutor(spawn) workers",
        "export OMP_NUM_THREADS=1",
        "export OPENBLAS_NUM_THREADS=1",
        "export MKL_NUM_THREADS=1",
        "export NUMEXPR_NUM_THREADS=1",
        "export PYTHONDONTWRITEBYTECODE=1",
        "export CCACHE_DISABLE=1",
        "",
        'SCRATCH_BASE="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}"',
        'WORK_ROOT="${SCRATCH_BASE}/work_s15_charge_misid_$$"',
        'mkdir -p "$WORK_ROOT/mplconfig" "$WORK_ROOT/out/analysis" "$WORK_ROOT/out/figures"',
        'export MPLCONFIGDIR="$WORK_ROOT/mplconfig"',
        "cleanup() {",
        "    cd / 2>/dev/null || true",
        '    rm -rf "$WORK_ROOT"',
        "}",
        "trap cleanup EXIT",
        "",
        'WORKER_HOST="$(hostname -f 2>/dev/null || hostname)"',
        f'echo "[$(date -u +%FT%TZ)] Stage 15 Charge Mis-ID job starting on ${{WORKER_HOST}} (cpus={int(cpus)})"',
        "",
        f"REPO_ROOT_SRC={q(str(REPO_ROOT))}",
        f"FASER_MPL_STYLE_SRC={q(str(FASER_MPL_STYLE_SRC))}",
        f"CHARGE_MISID_ROOT={q(str(charge_misid_root))}",
        f"ANALYSIS_DIR={q(str(analysis_dir))}",
        f"FIGURES_DIR={q(str(figures_dir))}",
        f"ANALYZE_SCRIPT={q(str(analyze_script))}",
        f"FIGURES_SCRIPT={q(str(figures_script))}",
        f"B1_DIR={q(str(b1_dir))}",
        f"B2_DIR={q(str(b2_dir))}",
        f"MC24_DIR={q(str(mc24_dir))}",
        f"STAGE15_SUMMARY={q(str(stage15_summary))}",
        f"EXPECTED_B1_SHARDS={int(expected_b1_shards)}",
        f"EXPECTED_B2_SHARDS={int(expected_b2_shards)}",
        f"EXPECTED_MC24_SHARDS={int(expected_mc24_shards)}",
        f"SUMMARY_JSON={q(str(summary_json))}",
        f"REPORT_PDF={q(str(report_pdf))}",
        f"FIGURES_INDEX_JSON={q(str(figures_index_json))}",
        f"FIGURES_BIN_COUNTS_JSON={q(str(figures_bin_counts_json))}",
        f"STATUS_JSON={q(str(status_json))}",
        f"CPUS={int(cpus)}",
        f"SKIP_FIGURES={1 if skip_figures else 0}",
        f"FIGURES_ONLY={1 if figures_only else 0}",
        f"ALLOW_PARTIAL={1 if allow_partial else 0}",
        'mkdir -p "$ANALYSIS_DIR" "$FIGURES_DIR"',
        "",
        "# Stage repo scripts, faser-mpl-style, stage15_summary.json, AND all 142 MB shard inputs",
        "# to local SSD scratch BEFORE sourcing LCG_107 to avoid EOS FUSE contention.",
        'LOCAL_STAGE="${WORK_ROOT}/local_stage"',
        'LOCAL_REPO="${LOCAL_STAGE}/repo"',
        'LOCAL_STYLE_SRC="${LOCAL_STAGE}/faser_mpl_style_src"',
        'LOCAL_ASSETS="${LOCAL_STAGE}/assets"',
        'LOCAL_INPUTS="${LOCAL_STAGE}/inputs"',
        'LOCAL_B1_DIR="${LOCAL_INPUTS}/scan3st"',
        'LOCAL_B2_DIR="${LOCAL_INPUTS}/scan4st"',
        'LOCAL_MC24_DIR="${LOCAL_INPUTS}/mc24"',
        'mkdir -p "${LOCAL_REPO}/analysis" "${LOCAL_REPO}/configs" "${LOCAL_REPO}/scripts" "${LOCAL_STYLE_SRC}" "${LOCAL_ASSETS}" "${LOCAL_INPUTS}"',
        "",
        "stage_file() {",
        '    local src="$1"',
        '    local dst="$2"',
        "    local attempt",
        "    for attempt in 1 2 3; do",
        '        if cp -f "$src" "$dst" && [[ -s "$dst" ]]; then',
        "            return 0",
        "        fi",
        '        echo "[WARN] stage_file retry ${attempt}/3 failed for ${src} -> ${dst}" >&2',
        "        sleep 1",
        "    done",
        '    echo "[ERROR] Failed to stage ${src} -> ${dst} after 3 attempts" >&2',
        "    return 1",
        "}",
        "",
        "stage_py_dir() {",
        '    local sub="$1"',
        '    local src_dir="${REPO_ROOT_SRC}/${sub}"',
        '    local dst_dir="${LOCAL_REPO}/${sub}"',
        "    local py_files=()",
        "    local attempt",
        "    shopt -s nullglob",
        '    py_files=("${src_dir}"/*.py)',
        "    shopt -u nullglob",
        "    if [[ ${#py_files[@]} -eq 0 ]]; then",
        "        return 0",
        "    fi",
        "    for attempt in 1 2 3; do",
        '        if cp -f "${py_files[@]}" "${dst_dir}/"; then',
        "            return 0",
        "        fi",
        '        echo "[WARN] stage_py_dir retry ${attempt}/3 failed for ${src_dir}" >&2',
        "        sleep 1",
        "    done",
        '    echo "[ERROR] Failed to stage Python files from ${src_dir}" >&2',
        "    return 1",
        "}",
        "",
        "stage_dir_tree() {",
        '    local src_dir="$1"',
        '    local dst_dir="$2"',
        "    local attempt",
        "    for attempt in 1 2 3; do",
        '        rm -rf "${dst_dir:?}" && mkdir -p "${dst_dir}"',
        '        if cp -r "${src_dir}/." "${dst_dir}/"; then',
        "            return 0",
        "        fi",
        '        echo "[WARN] stage_dir_tree retry ${attempt}/3 failed for ${src_dir}" >&2',
        "        sleep 1",
        "    done",
        '    echo "[ERROR] Failed to stage directory ${src_dir} -> ${dst_dir}" >&2',
        "    return 1",
        "}",
        "",
        "publish_file_atomic() {",
        '    local src="$1"',
        '    local dst="$2"',
        '    local dst_dir dst_base tmp_dst attempt',
        '    dst_dir="$(dirname "$dst")"',
        '    dst_base="$(basename "$dst")"',
        '    mkdir -p "$dst_dir"',
        '    tmp_dst="${dst_dir}/.${dst_base}.tmp.$$"',
        "    for attempt in 1 2 3; do",
        '        rm -f "$tmp_dst"',
        '        if cp -f "$src" "$tmp_dst" && [[ -s "$tmp_dst" ]] && mv -f "$tmp_dst" "$dst"; then',
        "            return 0",
        "        fi",
        '        echo "[WARN] publish_file_atomic retry ${attempt}/3 failed for ${src} -> ${dst}" >&2',
        "        sleep 1",
        "    done",
        '    rm -f "$tmp_dst"',
        '    echo "[ERROR] Failed atomic publish ${src} -> ${dst}" >&2',
        "    return 1",
        "}",
        "",
        "publish_dir_atomic() {",
        '    local src_dir="${1%/}"',
        '    local dst_dir="${2%/}"',
        '    mkdir -p "$dst_dir"',
        '    while IFS= read -r -d "" fpath; do',
        '        local rel="${fpath#${src_dir}/}"',
        '        publish_file_atomic "$fpath" "${dst_dir}/${rel}"',
        '    done < <(find "$src_dir" -type f -print0)',
        "}",
        "",
        'T_STAGE_0=$(date +%s)',
        'echo "[$(date -u +%FT%TZ)] Staging scripts, style, summary, and shard inputs to ${LOCAL_STAGE}..."',
        "stage_py_dir analysis",
        "stage_py_dir configs",
        "stage_py_dir scripts",
        'LOCAL_ANALYZE_SCRIPT="${LOCAL_REPO}/analysis/$(basename "$ANALYZE_SCRIPT")"',
        'LOCAL_FIGURES_SCRIPT="${LOCAL_REPO}/analysis/$(basename "$FIGURES_SCRIPT")"',
        'LOCAL_STAGE15_SUMMARY="${LOCAL_ASSETS}/stage15_summary.json"',
        'LOCAL_OUT_ANALYSIS="${WORK_ROOT}/out/analysis"',
        'LOCAL_OUT_FIGURES="${WORK_ROOT}/out/figures"',
        'LOCAL_SUMMARY_JSON="${LOCAL_OUT_ANALYSIS}/charge_misid_summary.json"',
        "",
        'if [[ "$SKIP_FIGURES" != "1" ]]; then',
        '    stage_file "$FIGURES_SCRIPT" "$LOCAL_FIGURES_SCRIPT"',
        '    stage_dir_tree "$FASER_MPL_STYLE_SRC" "$LOCAL_STYLE_SRC"',
        '    find "$LOCAL_STYLE_SRC" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true',
        "fi",
        "",
        'if [[ "$FIGURES_ONLY" != "1" ]]; then',
        '    stage_file "$ANALYZE_SCRIPT" "$LOCAL_ANALYZE_SCRIPT"',
        '    stage_file "$STAGE15_SUMMARY" "$LOCAL_STAGE15_SUMMARY"',
        '    stage_dir_tree "$B1_DIR" "$LOCAL_B1_DIR"',
        '    stage_dir_tree "$B2_DIR" "$LOCAL_B2_DIR"',
        '    stage_dir_tree "$MC24_DIR" "$LOCAL_MC24_DIR"',
        "else",
        '    stage_file "$SUMMARY_JSON" "$LOCAL_SUMMARY_JSON"',
        "fi",
        "WALL_STAGE=$(($(date +%s) - T_STAGE_0))",
        'STAGE_SIZE="$(du -sh "$LOCAL_STAGE" | awk \'{print $1}\')"',
        'echo "[$(date -u +%FT%TZ)] Local SSD staging complete in ${WALL_STAGE}s (size=${STAGE_SIZE})"',
        'cd "$WORK_ROOT"',
        "",
        "# Activate official LCG_107 + local-SSD PYTHONPATH",
        "set --",
        "set +eu",
        f"source {q(LCG_SETUP)}",
        "set -eu",
        "export OMP_NUM_THREADS=1",
        "export OPENBLAS_NUM_THREADS=1",
        "export MKL_NUM_THREADS=1",
        "export NUMEXPR_NUM_THREADS=1",
        'export PYTHONPATH="${LOCAL_STYLE_SRC}:${LOCAL_REPO}:${PYTHONPATH:-}"',
        'python3 -c "import importlib.util, numpy, scipy, awkward, uproot; spec = importlib.util.find_spec(\'analysis.stage15_charge_misid\'); print(\'LCG_107 stack OK: numpy\', numpy.__version__, \'scipy\', scipy.__version__, \'uproot\', uproot.__version__, \'charge_misid\', spec.origin if spec else None)"',
        'if [[ "$SKIP_FIGURES" != "1" ]]; then',
        '    python3 -c "import importlib.util, matplotlib, faser_mpl_style; fspec = importlib.util.find_spec(\'analysis.stage15_charge_misid_figures\'); print(\'LCG_107 figures stack OK: matplotlib\', matplotlib.__version__, \'style\', faser_mpl_style.__file__, \'figures\', fspec.origin if fspec else None)"',
        "fi",
        "",
        "HAS_GNU_TIME=0",
        "if [[ -x /usr/bin/time ]]; then",
        "    HAS_GNU_TIME=1",
        "fi",
        "",
        "T0=$(date +%s)",
        "RC_ANALYZE=0",
        "RC_FIGURES=0",
        "WALL_ANALYZE=0",
        "WALL_FIGURES=0",
        'ANALYZE_TIME_FILE="$WORK_ROOT/analyze.time"',
        'FIGURES_TIME_FILE="$WORK_ROOT/figures.time"',
        "",
        "write_status() {",
        '    local status_str="$1"',
        "    local wall_tot=$(($(date +%s) - T0))",
        '    python3 - "$STATUS_JSON" "$status_str" "$WORKER_HOST" "$CPUS" \\',
        '        "$RC_ANALYZE" "$RC_FIGURES" "$WALL_STAGE" "$WALL_ANALYZE" "$WALL_FIGURES" "$wall_tot" \\',
        '        "$STAGE_SIZE" "$SKIP_FIGURES" "$FIGURES_ONLY" \\',
        '        "$ANALYZE_TIME_FILE" "$FIGURES_TIME_FILE" \\',
        '        "$SUMMARY_JSON" "$FIGURES_DIR" "$REPORT_PDF" "$FIGURES_INDEX_JSON" "$FIGURES_BIN_COUNTS_JSON" <<\'PY_STATUS\'',
        "import datetime, json, os, re, sys",
        "from pathlib import Path",
        "(",
        "    out_s, status_str, host, cpus_s,",
        "    rc_a_s, rc_f_s, ws_s, wa_s, wf_s, wt_s,",
        "    stage_sz, skip_fig_s, fig_only_s,",
        "    at_s, ft_s,",
        "    sum_s, figd_s, rpdf_s, fidx_s, fbc_s,",
        ") = sys.argv[1:]",
        "step_rss_kb = {}",
        "peak_rss_kb = 0",
        'for name, tp_s in (("analyze", at_s), ("figures", ft_s)):',
        "    tp = Path(tp_s)",
        "    if tp.is_file():",
        '        m = re.search(r"Maximum resident set size \\(kbytes\\):\\s*(\\d+)", tp.read_text(errors="replace"))',
        "        if m:",
        "            val = int(m.group(1))",
        "            step_rss_kb[name] = val",
        "            peak_rss_kb = max(peak_rss_kb, val)",
        "out_paths = {",
        '    "summary_json": sum_s,',
        '    "figures_dir": figd_s,',
        '    "report_pdf": rpdf_s,',
        '    "figures_index_json": fidx_s,',
        '    "figures_bin_counts_json": fbc_s,',
        "}",
        "output_sizes_bytes = {",
        "    k: (Path(v).stat().st_size if Path(v).is_file() else None)",
        "    for k, v in out_paths.items()",
        '    if k != "figures_dir"',
        "}",
        "payload = {",
        '    "schema_version": 1,',
        '    "status": status_str,',
        '    "task": "stage15_charge_misid",',
        '    "completed_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),',
        '    "worker_host": host,',
        '    "cpus": int(cpus_s),',
        '    "skip_figures": (skip_fig_s == "1"),',
        '    "figures_only": (fig_only_s == "1"),',
        '    "local_stage_size": stage_sz,',
        '    "exit_codes": {"analyze": int(rc_a_s), "figures": int(rc_f_s)},',
        '    "wall_seconds": {"stage": int(ws_s), "analyze": int(wa_s), "figures": int(wf_s), "total": int(wt_s)},',
        '    "peak_rss_kb": int(peak_rss_kb),',
        '    "step_rss_kb": step_rss_kb,',
        '    "outputs": out_paths,',
        '    "output_sizes_bytes": output_sizes_bytes,',
        "}",
        "out_p = Path(out_s)",
        "out_p.parent.mkdir(parents=True, exist_ok=True)",
        'tmp_p = out_p.with_name(f".{out_p.name}.tmp.{os.getpid()}")',
        'tmp_p.write_text(json.dumps(payload, indent=2) + "\\n", encoding="utf-8")',
        "os.replace(tmp_p, out_p)",
        "PY_STATUS",
        "}",
        "",
        "run_timed() {",
        '    local time_file="$1"',
        "    shift",
        '    if [[ "$HAS_GNU_TIME" == "1" ]]; then',
        '        /usr/bin/time -v -o "$time_file" "$@"',
        "    else",
        '        "$@"',
        "    fi",
        "}",
        "",
        'if [[ "$FIGURES_ONLY" != "1" ]]; then',
        '    echo "[$(date -u +%FT%TZ)] Step 1/2: Running stage15_charge_misid.py (workers=${CPUS})..."',
        "    ANALYZE_CMD=(",
        '        python3 "$LOCAL_ANALYZE_SCRIPT"',
        '        --b1-dir "$LOCAL_B1_DIR"',
        '        --b2-dir "$LOCAL_B2_DIR"',
        '        --mc24-dir "$LOCAL_MC24_DIR"',
        '        --stage15-summary "$LOCAL_STAGE15_SUMMARY"',
        '        --expected-b1-shards "$EXPECTED_B1_SHARDS"',
        '        --expected-b2-shards "$EXPECTED_B2_SHARDS"',
        '        --expected-mc24-shards "$EXPECTED_MC24_SHARDS"',
        '        --output-dir "$LOCAL_OUT_ANALYSIS"',
        '        --workers "$CPUS"',
        "    )",
        '    if [[ "$ALLOW_PARTIAL" == "1" ]]; then',
        "        ANALYZE_CMD+=(--allow-partial)",
        "    fi",
        "    TS1=$(date +%s)",
        "    set +e",
        '    run_timed "$ANALYZE_TIME_FILE" "${ANALYZE_CMD[@]}"',
        "    RC_ANALYZE=$?",
        "    set -e",
        "    WALL_ANALYZE=$(($(date +%s) - TS1))",
        "    if [[ $RC_ANALYZE -ne 0 ]]; then",
        '        echo "ERROR: stage15_charge_misid.py failed rc=${RC_ANALYZE} wall=${WALL_ANALYZE}s" >&2',
        '        write_status "failed_analyze"',
        '        exit "$RC_ANALYZE"',
        "    fi",
        '    publish_file_atomic "$LOCAL_SUMMARY_JSON" "$SUMMARY_JSON"',
        "fi",
        "",
        'if [[ "$SKIP_FIGURES" != "1" ]]; then',
        '    echo "[$(date -u +%FT%TZ)] Step 2/2: Rendering figures via stage15_charge_misid_figures.py..."',
        "    FIGURES_CMD=(",
        '        python3 "$LOCAL_FIGURES_SCRIPT"',
        '        --summary-json "$LOCAL_SUMMARY_JSON"',
        '        --output-dir "$LOCAL_OUT_FIGURES"',
        "    )",
        "    TS2=$(date +%s)",
        "    set +e",
        '    run_timed "$FIGURES_TIME_FILE" "${FIGURES_CMD[@]}"',
        "    RC_FIGURES=$?",
        "    set -e",
        "    WALL_FIGURES=$(($(date +%s) - TS2))",
        "    if [[ $RC_FIGURES -ne 0 ]]; then",
        '        echo "ERROR: stage15_charge_misid_figures.py failed rc=${RC_FIGURES} wall=${WALL_FIGURES}s" >&2',
        '        write_status "failed_figures"',
        '        exit "$RC_FIGURES"',
        "    fi",
        '    publish_dir_atomic "$LOCAL_OUT_FIGURES" "$FIGURES_DIR"',
        "fi",
        "",
        "# Verify mandatory outputs on EOS",
        'if [[ ! -s "$SUMMARY_JSON" ]]; then',
        '    echo "ERROR: Missing or empty required output: ${SUMMARY_JSON}" >&2',
        '    write_status "failed_verify"',
        "    exit 19",
        "fi",
        'if [[ "$SKIP_FIGURES" != "1" ]]; then',
        '    for req_out in "$REPORT_PDF" "$FIGURES_INDEX_JSON" "$FIGURES_BIN_COUNTS_JSON"; do',
        '        if [[ ! -s "$req_out" ]]; then',
        '            echo "ERROR: Missing or empty required figure output: ${req_out}" >&2',
        '            write_status "failed_verify"',
        "            exit 19",
        "        fi",
        "    done",
        "fi",
        "",
        'write_status "ok"',
        "WALL_TOTAL=$(($(date +%s) - T0))",
        'echo "[$(date -u +%FT%TZ)] Stage 15 Charge Mis-ID COMPLETE in ${WALL_TOTAL}s (stage=${WALL_STAGE}s, analyze=${WALL_ANALYZE}s, figures=${WALL_FIGURES}s)"',
        "",
    ]
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Submit Stage 15 8-Core SSD-Staged HTCondor Charge Mis-ID Analysis & Figures Job "
            "(microcentury, 8 CPU / 16000 MB / 8000000 KB, LCG_107)."
        )
    )
    parser.add_argument("--results-root", type=Path, default=RESULTS_ROOT)
    parser.add_argument("--afs-submit-root", type=Path, default=AFS_SUBMIT_ROOT)
    parser.add_argument("--analyze-script", type=Path, default=ANALYZE_SCRIPT_DEFAULT)
    parser.add_argument("--figures-script", type=Path, default=FIGURES_SCRIPT_DEFAULT)
    parser.add_argument("--b1-dir", type=Path, default=S15_B1_DIR_DEFAULT)
    parser.add_argument("--b2-dir", type=Path, default=S15_B2_DIR_DEFAULT)
    parser.add_argument("--mc24-dir", type=Path, default=S15_MC24_DIR_DEFAULT)
    parser.add_argument("--stage15-summary", type=Path, default=S15_SUMMARY_DEFAULT)
    parser.add_argument("--expected-b1-shards", type=int, default=112)
    parser.add_argument("--expected-b2-shards", type=int, default=140)
    parser.add_argument("--expected-mc24-shards", type=int, default=100)
    parser.add_argument("--cpus", type=int, default=8)
    parser.add_argument("--memory-mb", type=int, default=16000)
    parser.add_argument("--disk-kb", type=int, default=8000000)
    parser.add_argument("--flavour", default="microcentury")
    parser.add_argument(
        "--schedd",
        default="",
        help="Optional manual schedd override (bigbird20.cern.ch & bigbird21.cern.ch hard-rejected).",
    )
    parser.add_argument(
        "--exclude-schedd",
        action="append",
        default=[],
        help="Additional schedd to exclude (repeatable; bigbird20/21 are always excluded).",
    )
    parser.add_argument(
        "--skip-figures",
        action="store_true",
        help="Run only stage15_charge_misid.py and skip stage15_charge_misid_figures.py.",
    )
    parser.add_argument(
        "--figures-only",
        action="store_true",
        help="Re-render figures from existing EOS charge_misid_summary.json without re-running analysis.",
    )
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Pass --allow-partial to stage15_charge_misid.py.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Prepare wrapper, .sub, and manifest without submitting (default).",
    )
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Explicitly invoke condor_submit.",
    )
    parser.add_argument(
        "--allow-unbuilt",
        action="store_true",
        help="Dry-run only: allow missing inputs.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.submit and args.dry_run:
        parser.error("Cannot pass both --submit and --dry-run")
    if args.submit and args.allow_unbuilt:
        parser.error("Cannot pass --allow-unbuilt with --submit; all inputs must exist before submission")
    if args.skip_figures and args.figures_only:
        parser.error("Cannot pass both --skip-figures and --figures-only")
    if args.schedd and is_hard_excluded_schedd(args.schedd):
        raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {args.schedd}")

    charge_misid_root = args.results_root / CHARGE_MISID_RESULTS_SUBDIR
    charge_misid_root.mkdir(parents=True, exist_ok=True)

    missing_inputs = verify_charge_misid_inputs(
        analyze_script=args.analyze_script,
        figures_script=args.figures_script,
        b1_dir=args.b1_dir,
        b2_dir=args.b2_dir,
        mc24_dir=args.mc24_dir,
        stage15_summary=args.stage15_summary,
        charge_misid_summary=charge_misid_root / "analysis" / "charge_misid_summary.json",
        skip_figures=bool(args.skip_figures),
        figures_only=bool(args.figures_only),
        allow_unbuilt=bool(args.allow_unbuilt),
    )

    schedd_info = query_best_schedd(
        charge_misid_root,
        exclude_schedds=args.exclude_schedd,
        suffix="_charge_misid",
        requested_schedd=args.schedd,
    )
    schedd = schedd_info["schedd"]

    sub_dir = args.afs_submit_root / CHARGE_MISID_RESULTS_SUBDIR
    logs_dir = sub_dir / "logs"
    sub_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    wrapper = sub_dir / "run_charge_misid.sh"
    wrapper_text = build_charge_misid_shell_script(
        cpus=args.cpus,
        charge_misid_root=charge_misid_root,
        analyze_script=args.analyze_script,
        figures_script=args.figures_script,
        b1_dir=args.b1_dir,
        b2_dir=args.b2_dir,
        mc24_dir=args.mc24_dir,
        stage15_summary=args.stage15_summary,
        expected_b1_shards=args.expected_b1_shards,
        expected_b2_shards=args.expected_b2_shards,
        expected_mc24_shards=args.expected_mc24_shards,
        skip_figures=bool(args.skip_figures),
        figures_only=bool(args.figures_only),
        allow_partial=bool(args.allow_partial),
    )
    wrapper.write_text(wrapper_text, encoding="utf-8")
    wrapper.chmod(0o755)

    sub_file = sub_dir / "stage15_charge_misid.sub"
    sub_content = (
        f"universe = vanilla\n"
        f"initialdir = {sub_dir}\n"
        f"executable = {wrapper}\n"
        f"request_cpus = {int(args.cpus)}\n"
        f"request_memory = {int(args.memory_mb)}\n"
        f"request_disk = {int(args.disk_kb)}\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "{args.flavour}"\n'
        f'+GeoRotationStage = "Stage15_FASERNU04Mat_ChargeMisID"\n'
        f"getenv = False\n"
        f"should_transfer_files = NO\n"
        f'environment = "CCACHE_DISABLE=1 HOME={Path.home()}"\n'
        f"output = {logs_dir}/charge_misid.$(Cluster).$(Process).out\n"
        f"error = {logs_dir}/charge_misid.$(Cluster).$(Process).err\n"
        f"log = {logs_dir}/charge_misid.events.log\n"
        f"queue 1\n"
    )
    if "/eos/" in sub_content:
        raise RuntimeError(
            f"Submit file {sub_file} contains an /eos/ path; violating AFS-only .sub guardrail!"
        )
    sub_file.write_text(sub_content, encoding="utf-8")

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
        "stage": "stage15_fasernu04_material",
        "task": "stage15_charge_misid",
        "mode": "submit" if args.submit else "dry_run",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "query_timestamp_utc": schedd_info["query_timestamp_utc"],
        "calypso_git_sha": CALYPSO_STAGE15_GIT_SHA,
        "results_root": str(args.results_root),
        "charge_misid_root": str(charge_misid_root),
        "afs_submit_dir": str(sub_dir),
        "afs_logs_dir": str(logs_dir),
        "wrapper_script": str(wrapper),
        "submit_file": str(sub_file),
        "submit_file_bytes": sub_file.stat().st_size,
        "cpus": int(args.cpus),
        "memory_mb": int(args.memory_mb),
        "disk_kb": int(args.disk_kb),
        "flavour": args.flavour,
        "expected_b1_shards": int(args.expected_b1_shards),
        "expected_b2_shards": int(args.expected_b2_shards),
        "expected_mc24_shards": int(args.expected_mc24_shards),
        "skip_figures": bool(args.skip_figures),
        "figures_only": bool(args.figures_only),
        "allow_partial": bool(args.allow_partial),
        "lcg_setup": LCG_SETUP,
        "faser_mpl_style_src": str(FASER_MPL_STYLE_SRC),
        "missing_inputs": missing_inputs,
        "inputs": {
            "analyze_script": str(args.analyze_script),
            "figures_script": str(args.figures_script),
            "b1_dir": str(args.b1_dir),
            "b2_dir": str(args.b2_dir),
            "mc24_dir": str(args.mc24_dir),
            "stage15_summary": str(args.stage15_summary),
        },
        "outputs": {
            "summary_json": str(charge_misid_root / "analysis" / "charge_misid_summary.json"),
            "figures_dir": str(charge_misid_root / "figures"),
            "report_pdf": str(charge_misid_root / "figures" / "stage15_charge_misid_report.pdf"),
            "figures_index_json": str(charge_misid_root / "figures" / "figures_index.json"),
            "figures_bin_counts_json": str(charge_misid_root / "figures" / "bin_counts.json"),
            "charge_misid_status_json": str(charge_misid_root / "charge_misid_status.json"),
        },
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

    atomic_write_json(charge_misid_root / "condor_manifest_charge_misid.json", manifest)
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
