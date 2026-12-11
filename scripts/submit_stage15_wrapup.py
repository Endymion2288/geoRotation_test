#!/usr/bin/env python3
"""HTCondor 8-Core SSD-Staged Wrapup Submitter (`S15-B4`) for Stage 15 Complete FASERNU-04 Material Closure.

Submits ONE 8-core HTCondor EL9 job (`request_cpus = 8`, `request_memory = 16000`,
`request_disk = 8000000`, `+JobFlavour = "longlunch"`) under `LCG_107` running:
  0. Local-SSD staging (`$WORK_ROOT/local_stage/`) BEFORE `LCG_107` Python `spawn`:
     `analysis/*.py`, `configs/*.py`, `scripts/*.py`, `faser-mpl-style/src`,
     `stage15_crlb_engine`, `wafer_geometry_FASERNU04.json`,
     `material-maps-fasernu04-complete-rotated-rowmajor.json`,
     `g4_fasernu04_2d_raytrace.json`, `crlb_grid_stage15.json`,
     `stage14_summary.json`, `stage13_summary.json`, `validation_summary.json`,
     plus Stage 14/13 CRLB grids and batch task manifests.
  1. `analysis/stage15_analyze.py --mode full --n-boot 10000 --workers 8`:
     Merges `S15-B1` (3ST, 112 shards, 39.2k) + `S15-B2` (4ST, 140 shards, 43.4k) +
     `S15-B0` (canary) + `S15-B3` (100k MC24 `100116/100117` vs Stage 12 & Stage 14) +
     Stage 14/13 frozen baselines + `stage15_crlb_engine` per-track CRLBs & `crlb_grid_stage15.json`,
     writing `analysis/stage15_summary.json` and `analysis/bin_counts.json`.
  2. `analysis/stage15_figures.py`:
     Reads `analysis/stage15_summary.json` & `analysis/bin_counts.json`, reconciles every
     plotted artist to `<= 1e-12`, and renders all 6 English `faser-mpl-style` PNGs/PDFs,
     unified 6-page `figures/stage15_fasernu04_material_report.pdf`,
     `figures/figures_index.json`, and reconciled `figures/bin_counts.json`.
  3. Writes atomic `wrapup_status.json` recording exit codes, walltimes, peak RSS, and
     verified output paths.

Strict Guardrails (AGENTS.md & RU-05):
  - Queries live `condor_status -schedd` and `condor_q -name <schedd> -totals`.
  - HARD-EXCLUDES BOTH `bigbird20.cern.ch` AND `bigbird21.cern.ch` unconditionally.
  - Writes `.sub`, `run_wrapup.sh`, `initialdir`, and stdio logs strictly on AFS
    `~/condor/geoRotation_test/stage15_fasernu04_material/wrapup/` (`should_transfer_files = NO`,
    `getenv = False`, ZERO `/eos/` paths inside `.sub`).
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
    STAGE13_RESULTS_ROOT,
    STAGE14_RESULTS_ROOT,
    STAGE15_HARD_EXCLUDED_SCHEDDS,
    TIER3_CALYPSO_RUN,
    WAFER_GEOM_DEFAULT,
    atomic_write_json,
    is_hard_excluded_schedd,
    query_best_schedd,
)

assert "bigbird20.cern.ch" in STAGE15_HARD_EXCLUDED_SCHEDDS, "bigbird20.cern.ch must be hard-excluded"
assert "bigbird21.cern.ch" in STAGE15_HARD_EXCLUDED_SCHEDDS, "bigbird21.cern.ch must be hard-excluded"

# Verified frozen EOS / CVMFS paths
LCG_SETUP = "/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh"
FASER_MPL_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")
ANALYZE_SCRIPT_DEFAULT = REPO_ROOT / "analysis" / "stage15_analyze.py"
FIGURES_SCRIPT_DEFAULT = REPO_ROOT / "analysis" / "stage15_figures.py"

# Stage 15 batch outputs & manifests
S15_CANARY_DIR_DEFAULT = RESULTS_ROOT / "canary" / "shards"
S15_CANARY_MANIFEST_DEFAULT = RESULTS_ROOT / "batches" / "canary" / "tasks.json"
S15_B1_DIR_DEFAULT = RESULTS_ROOT / "shards" / "scan3st"
S15_B1_MANIFEST_DEFAULT = RESULTS_ROOT / "batches" / "scan3st" / "tasks.json"
S15_B2_DIR_DEFAULT = RESULTS_ROOT / "shards" / "scan4st"
S15_B2_MANIFEST_DEFAULT = RESULTS_ROOT / "batches" / "scan4st" / "tasks.json"
S15_B3_DIR_DEFAULT = RESULTS_ROOT / "mc24_val" / "shards"

# Stage 15 theory, material map & 2D G4 raytrace assets
S15_CRLB_BIN_DEFAULT = RESULTS_ROOT / "bin" / "stage15_crlb_engine"
S15_CRLB_GRID_DEFAULT = RESULTS_ROOT / "theory" / "crlb_grid_stage15.json"
S15_ACTS_MATERIAL_DEFAULT = (
    RESULTS_ROOT / "material_maps" / "material-maps-fasernu04-complete-rotated-rowmajor.json"
)
S15_G4_2D_RAYTRACE_DEFAULT = RESULTS_ROOT / "geometry" / "g4_fasernu04_2d_raytrace.json.gz"
FIELD_MAP_DEFAULT = Path(
    "/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData/v20/MagneticFieldMaps/FaserFieldTable_v2.root"
)

# Frozen Stage 14, Stage 13, and Stage 12 comparison anchors
STAGE14_SUMMARY_DEFAULT = STAGE14_RESULTS_ROOT / "analysis" / "stage14_summary.json"
STAGE14_CRLB_GRID_DEFAULT = STAGE14_RESULTS_ROOT / "theory" / "crlb_grid_stage14.json"
STAGE14_B1_DIR_DEFAULT = STAGE14_RESULTS_ROOT / "shards" / "scan4st"
STAGE13_SUMMARY_DEFAULT = STAGE13_RESULTS_ROOT / "analysis" / "stage13_summary.json"
STAGE13_CRLB_GRID_DEFAULT = STAGE13_RESULTS_ROOT / "analysis" / "crlb_grid.json"
STAGE13_B1_DIR_DEFAULT = STAGE13_RESULTS_ROOT / "shards" / "scan3st"
STAGE12_SUMMARY_DEFAULT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/sazhang_combined_mr/validation/validation_summary.json"
)


def resolve_json_or_gz(path: Path) -> Path:
    """Resolve a JSON asset accepting either `.json` or `.json.gz` transparently on disk."""
    if path.is_file():
        return path
    s = str(path)
    if s.endswith(".json.gz"):
        alt = Path(s[:-3])
        if alt.is_file():
            return alt
    elif s.endswith(".json"):
        alt = Path(s + ".gz")
        if alt.is_file():
            return alt
    return path


def detect_expected_shards(manifest_path: Path, explicit: int | None, default_count: int) -> int:
    """Resolve expected shard count (explicit override, else manifest task count, else default)."""
    if explicit is not None:
        return int(explicit)
    if manifest_path.is_file():
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        tasks = data if isinstance(data, list) else data.get("tasks", [])
        if tasks:
            return len(tasks)
    return int(default_count)


def verify_wrapup_inputs(
    *,
    analyze_script: Path,
    figures_script: Path,
    s15_b1_dir: Path,
    s15_b1_manifest: Path,
    s15_b2_dir: Path,
    s15_b2_manifest: Path,
    s15_b3_dir: Path,
    canary_dir: Path,
    canary_manifest: Path,
    stage14_summary: Path,
    stage14_crlb_grid: Path,
    s14_b1_dir: Path,
    stage13_summary: Path,
    stage13_crlb_grid: Path,
    s13_b1_dir: Path,
    stage12_summary: Path,
    crlb_bin: Path,
    crlb_grid: Path,
    acts_material: Path,
    wafer_geom: Path,
    field_map: Path,
    g4_raytrace: Path,
    figures_only: bool,
    allow_unbuilt: bool,
) -> list[str]:
    """Fail-fast verification that all required EOS/CVMFS wrapup inputs exist on disk."""
    req_files: list[tuple[str, Path]] = [
        ("figures_script", figures_script),
        ("lcg_setup", Path(LCG_SETUP)),
    ]
    req_dirs: list[tuple[str, Path]] = [
        ("faser_mpl_style_src", FASER_MPL_STYLE_SRC),
    ]
    if not figures_only:
        req_files.extend(
            [
                ("analyze_script", analyze_script),
                ("s15_b1_manifest", s15_b1_manifest),
                ("s15_b2_manifest", s15_b2_manifest),
                ("canary_manifest", canary_manifest),
                ("stage14_summary", stage14_summary),
                ("stage14_crlb_grid", stage14_crlb_grid),
                ("stage13_summary", stage13_summary),
                ("stage13_crlb_grid", stage13_crlb_grid),
                ("stage12_summary", stage12_summary),
                ("crlb_bin", crlb_bin),
                ("crlb_grid", crlb_grid),
                ("acts_material", acts_material),
                ("wafer_geom", wafer_geom),
                ("field_map", field_map),
                ("g4_raytrace", g4_raytrace),
            ]
        )
        req_dirs.extend(
            [
                ("s15_b1_dir", s15_b1_dir),
                ("s15_b2_dir", s15_b2_dir),
                ("s15_b3_dir_mc_100116", s15_b3_dir / "mc" / "100116"),
                ("s15_b3_dir_mc_100117", s15_b3_dir / "mc" / "100117"),
                ("canary_dir", canary_dir),
                ("s14_b1_dir", s14_b1_dir),
                ("s13_b1_dir", s13_b1_dir),
            ]
        )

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
                "Missing required Stage 15 wrapup input(s): " + ", ".join(missing)
            )
    return missing


def build_wrapup_shell_script(
    *,
    cpus: int,
    n_boot: int,
    results_root: Path,
    analyze_script: Path,
    figures_script: Path,
    s15_b1_dir: Path,
    s15_b1_manifest: Path,
    expected_b1_shards: int,
    s15_b2_dir: Path,
    s15_b2_manifest: Path,
    expected_b2_shards: int,
    s15_b3_dir: Path,
    expected_mc24_shards: int,
    canary_dir: Path,
    canary_manifest: Path,
    stage14_summary: Path,
    stage14_crlb_grid: Path,
    s14_b1_dir: Path,
    stage13_summary: Path,
    stage13_crlb_grid: Path,
    s13_b1_dir: Path,
    stage12_summary: Path,
    crlb_bin: Path,
    crlb_grid: Path,
    acts_material: Path,
    wafer_geom: Path,
    field_map: Path,
    g4_raytrace: Path,
    figures_only: bool,
    skip_crlb_run: bool,
    allow_partial: bool,
) -> str:
    """Render the self-contained Stage 15 8-core SSD-staged LCG_107 wrapup script (stored on AFS)."""
    q = shlex.quote
    analysis_dir = results_root / "analysis"
    figures_dir = results_root / "figures"
    summary_json = analysis_dir / "stage15_summary.json"
    analysis_bin_counts_json = analysis_dir / "bin_counts.json"
    report_pdf = figures_dir / "stage15_fasernu04_material_report.pdf"
    figures_index_json = figures_dir / "figures_index.json"
    figures_bin_counts_json = figures_dir / "bin_counts.json"
    status_json = results_root / "wrapup_status.json"

    lines = [
        "#!/usr/bin/env bash",
        "# Stage 15 8-Core Wrapup Job (S15-B4): Complete FASERNU-04 Material Closure & 6-Figure Suite",
        "set -euo pipefail",
        "",
        "# Keep BLAS/OpenMP single-threaded inside Python ProcessPoolExecutor workers",
        "export OMP_NUM_THREADS=1",
        "export OPENBLAS_NUM_THREADS=1",
        "export MKL_NUM_THREADS=1",
        "export NUMEXPR_NUM_THREADS=1",
        "export PYTHONDONTWRITEBYTECODE=1",
        "export CCACHE_DISABLE=1",
        "",
        'SCRATCH_BASE="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}"',
        'WORK_ROOT="${SCRATCH_BASE}/work_s15_wrapup_$$"',
        'mkdir -p "$WORK_ROOT/mplconfig"',
        'export MPLCONFIGDIR="$WORK_ROOT/mplconfig"',
        "cleanup() {",
        "    cd / 2>/dev/null || true",
        '    rm -rf "$WORK_ROOT"',
        "}",
        "trap cleanup EXIT",
        "",
        'WORKER_HOST="$(hostname -f 2>/dev/null || hostname)"',
        f'echo "[$(date -u +%FT%TZ)] Stage 15 Wrapup (S15-B4) starting on ${{WORKER_HOST}} (cpus={int(cpus)}, n_boot={int(n_boot)})"',
        "",
        f"REPO_ROOT_SRC={q(str(REPO_ROOT))}",
        f"FASER_MPL_STYLE_SRC={q(str(FASER_MPL_STYLE_SRC))}",
        f"RESULTS_ROOT={q(str(results_root))}",
        f"ANALYSIS_DIR={q(str(analysis_dir))}",
        f"FIGURES_DIR={q(str(figures_dir))}",
        f"ANALYZE_SCRIPT={q(str(analyze_script))}",
        f"FIGURES_SCRIPT={q(str(figures_script))}",
        f"S15_B1_DIR={q(str(s15_b1_dir))}",
        f"S15_B1_MANIFEST={q(str(s15_b1_manifest))}",
        f"EXPECTED_B1_SHARDS={int(expected_b1_shards)}",
        f"S15_B2_DIR={q(str(s15_b2_dir))}",
        f"S15_B2_MANIFEST={q(str(s15_b2_manifest))}",
        f"EXPECTED_B2_SHARDS={int(expected_b2_shards)}",
        f"S15_B3_DIR={q(str(s15_b3_dir))}",
        f"EXPECTED_MC24_SHARDS={int(expected_mc24_shards)}",
        f"CANARY_DIR={q(str(canary_dir))}",
        f"CANARY_MANIFEST={q(str(canary_manifest))}",
        f"STAGE14_SUMMARY={q(str(stage14_summary))}",
        f"STAGE14_CRLB_GRID={q(str(stage14_crlb_grid))}",
        f"S14_B1_DIR={q(str(s14_b1_dir))}",
        f"STAGE13_SUMMARY={q(str(stage13_summary))}",
        f"STAGE13_CRLB_GRID={q(str(stage13_crlb_grid))}",
        f"S13_B1_DIR={q(str(s13_b1_dir))}",
        f"STAGE12_SUMMARY={q(str(stage12_summary))}",
        f"CRLB_BIN={q(str(crlb_bin))}",
        f"CRLB_GRID={q(str(crlb_grid))}",
        f"ACTS_MATERIAL={q(str(acts_material))}",
        f"WAFER_GEOM={q(str(wafer_geom))}",
        f"FIELD_MAP={q(str(field_map))}",
        f"G4_RAYTRACE={q(str(g4_raytrace))}",
        f"SUMMARY_JSON={q(str(summary_json))}",
        f"ANALYSIS_BIN_COUNTS_JSON={q(str(analysis_bin_counts_json))}",
        f"REPORT_PDF={q(str(report_pdf))}",
        f"FIGURES_INDEX_JSON={q(str(figures_index_json))}",
        f"FIGURES_BIN_COUNTS_JSON={q(str(figures_bin_counts_json))}",
        f"STATUS_JSON={q(str(status_json))}",
        f"CPUS={int(cpus)}",
        f"N_BOOT={int(n_boot)}",
        f"FIGURES_ONLY={1 if figures_only else 0}",
        f"SKIP_CRLB_RUN={1 if skip_crlb_run else 0}",
        f"ALLOW_PARTIAL={1 if allow_partial else 0}",
        'mkdir -p "$ANALYSIS_DIR" "$FIGURES_DIR"',
        "",
        "# Stage lightweight Python packages, style assets, and runtime inputs to local SSD scratch",
        "# BEFORE LCG_107 Python spawn to eliminate EOS FUSE contention across 8 workers & 252x CRLB opens.",
        'LOCAL_STAGE="${WORK_ROOT}/local_stage"',
        'LOCAL_REPO="${LOCAL_STAGE}/repo"',
        'LOCAL_STYLE_SRC="${LOCAL_STAGE}/faser_mpl_style_src"',
        'LOCAL_ASSETS="${LOCAL_STAGE}/assets"',
        'mkdir -p "${LOCAL_REPO}/analysis" "${LOCAL_REPO}/scripts" "${LOCAL_REPO}/configs" "${LOCAL_STYLE_SRC}" "${LOCAL_ASSETS}"',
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
        "stage_json_or_gz() {",
        '    local src="$1"',
        '    local dst_json="$2"',
        "    local attempt",
        '    if [[ "$src" == *.gz ]]; then',
        "        for attempt in 1 2 3; do",
        '            local gz_tmp="${dst_json}.gz.tmp.$$"',
        '            local out_tmp="${dst_json}.tmp.$$"',
        '            rm -f "$gz_tmp" "$out_tmp"',
        '            if cp -f "$src" "$gz_tmp" && gzip -dc "$gz_tmp" > "$out_tmp" && [[ -s "$out_tmp" ]]; then',
        '                rm -f "$gz_tmp"',
        '                mv -f "$out_tmp" "$dst_json"',
        "                return 0",
        "            fi",
        '            rm -f "$gz_tmp" "$out_tmp"',
        '            echo "[WARN] stage_json_or_gz retry ${attempt}/3 failed for ${src} -> ${dst_json}" >&2',
        "            sleep 1",
        "        done",
        '        echo "[ERROR] Failed to stage & decompress ${src} -> ${dst_json} after 3 attempts" >&2',
        "        return 1",
        "    else",
        '        stage_file "$src" "$dst_json"',
        "    fi",
        "}",
        "",
        'echo "[$(date -u +%FT%TZ)] Staging repo Python modules, faser-mpl-style, and runtime assets to ${LOCAL_STAGE}..."',
        "stage_py_dir analysis",
        "stage_py_dir configs",
        "stage_py_dir scripts",
        'stage_dir_tree "$FASER_MPL_STYLE_SRC" "$LOCAL_STYLE_SRC"',
        'find "$LOCAL_STYLE_SRC" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true',
        "",
        'LOCAL_FIGURES_SCRIPT="${LOCAL_REPO}/analysis/$(basename "$FIGURES_SCRIPT")"',
        'stage_file "$FIGURES_SCRIPT" "$LOCAL_FIGURES_SCRIPT"',
        "",
        'LOCAL_ANALYZE_SCRIPT="${LOCAL_REPO}/analysis/$(basename "$ANALYZE_SCRIPT")"',
        'LOCAL_CRLB_BIN="${LOCAL_ASSETS}/stage15_crlb_engine"',
        'LOCAL_WAFER_GEOM="${LOCAL_ASSETS}/wafer_geometry_FASERNU04.json"',
        'ACTS_MAT_BASE="$(basename "$ACTS_MATERIAL")"',
        'LOCAL_ACTS_MATERIAL="${LOCAL_ASSETS}/${ACTS_MAT_BASE%.gz}"',
        'G4_RAY_BASE="$(basename "$G4_RAYTRACE")"',
        'LOCAL_G4_RAYTRACE="${LOCAL_ASSETS}/${G4_RAY_BASE%.gz}"',
        'LOCAL_CRLB_GRID="${LOCAL_ASSETS}/crlb_grid_stage15.json"',
        'LOCAL_STAGE14_SUMMARY="${LOCAL_ASSETS}/stage14_summary.json"',
        'LOCAL_STAGE14_CRLB_GRID="${LOCAL_ASSETS}/crlb_grid_stage14.json"',
        'LOCAL_STAGE13_SUMMARY="${LOCAL_ASSETS}/stage13_summary.json"',
        'LOCAL_STAGE13_CRLB_GRID="${LOCAL_ASSETS}/crlb_grid.json"',
        'LOCAL_STAGE12_SUMMARY="${LOCAL_ASSETS}/validation_summary.json"',
        'LOCAL_CANARY_MANIFEST=""',
        'LOCAL_S15_B1_MANIFEST=""',
        'LOCAL_S15_B2_MANIFEST=""',
        "",
        'if [[ "$FIGURES_ONLY" != "1" ]]; then',
        '    stage_file "$ANALYZE_SCRIPT" "$LOCAL_ANALYZE_SCRIPT"',
        '    stage_file "$CRLB_BIN" "$LOCAL_CRLB_BIN"',
        '    chmod +x "$LOCAL_CRLB_BIN"',
        '    stage_file "$WAFER_GEOM" "$LOCAL_WAFER_GEOM"',
        '    stage_json_or_gz "$ACTS_MATERIAL" "$LOCAL_ACTS_MATERIAL"',
        '    stage_json_or_gz "$G4_RAYTRACE" "$LOCAL_G4_RAYTRACE"',
        '    stage_file "$CRLB_GRID" "$LOCAL_CRLB_GRID"',
        '    stage_file "$STAGE14_SUMMARY" "$LOCAL_STAGE14_SUMMARY"',
        '    stage_file "$STAGE13_SUMMARY" "$LOCAL_STAGE13_SUMMARY"',
        '    stage_file "$STAGE12_SUMMARY" "$LOCAL_STAGE12_SUMMARY"',
        '    if [[ -f "$STAGE14_CRLB_GRID" ]]; then',
        '        stage_file "$STAGE14_CRLB_GRID" "$LOCAL_STAGE14_CRLB_GRID"',
        "    fi",
        '    if [[ -f "$STAGE13_CRLB_GRID" ]]; then',
        '        stage_file "$STAGE13_CRLB_GRID" "$LOCAL_STAGE13_CRLB_GRID"',
        "    fi",
        '    if [[ -f "$CANARY_MANIFEST" ]]; then',
        '        LOCAL_CANARY_MANIFEST="${LOCAL_ASSETS}/canary_tasks.json"',
        '        stage_file "$CANARY_MANIFEST" "$LOCAL_CANARY_MANIFEST"',
        "    fi",
        '    if [[ -f "$S15_B1_MANIFEST" ]]; then',
        '        LOCAL_S15_B1_MANIFEST="${LOCAL_ASSETS}/scan3st_tasks.json"',
        '        stage_file "$S15_B1_MANIFEST" "$LOCAL_S15_B1_MANIFEST"',
        "    fi",
        '    if [[ -f "$S15_B2_MANIFEST" ]]; then',
        '        LOCAL_S15_B2_MANIFEST="${LOCAL_ASSETS}/scan4st_tasks.json"',
        '        stage_file "$S15_B2_MANIFEST" "$LOCAL_S15_B2_MANIFEST"',
        "    fi",
        "fi",
        'echo "[$(date -u +%FT%TZ)] Local SSD staging complete: $(du -sh "$LOCAL_STAGE" | awk \'{print $1}\')"',
        'cd "$WORK_ROOT"',
        "",
        "# Activate official LCG_107 + local-SSD faser-mpl-style + local-SSD repo PYTHONPATH",
        "set --",
        "set +eu",
        f"source {q(LCG_SETUP)}",
        "set -eu",
        "export OMP_NUM_THREADS=1",
        "export OPENBLAS_NUM_THREADS=1",
        "export MKL_NUM_THREADS=1",
        "export NUMEXPR_NUM_THREADS=1",
        'export PYTHONPATH="${LOCAL_STYLE_SRC}:${LOCAL_REPO}:${PYTHONPATH:-}"',
        'python3 -c "import importlib.util, numpy, scipy, awkward, uproot, matplotlib, faser_mpl_style; spec = importlib.util.find_spec(\'analysis.stage15_analyze\'); fspec = importlib.util.find_spec(\'analysis.stage15_figures\'); print(\'LCG_107 stack OK: numpy\', numpy.__version__, \'uproot\', uproot.__version__, \'matplotlib\', matplotlib.__version__, \'style\', faser_mpl_style.__file__, \'analyze\', spec.origin if spec else None, \'figures\', fspec.origin if fspec else None)"',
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
        '    python3 - "$STATUS_JSON" "$status_str" "$WORKER_HOST" "$CPUS" "$N_BOOT" \\',
        '        "$RC_ANALYZE" "$RC_FIGURES" "$WALL_ANALYZE" "$WALL_FIGURES" "$wall_tot" \\',
        '        "$ANALYZE_TIME_FILE" "$FIGURES_TIME_FILE" \\',
        '        "$SUMMARY_JSON" "$ANALYSIS_BIN_COUNTS_JSON" "$FIGURES_DIR" \\',
        '        "$REPORT_PDF" "$FIGURES_INDEX_JSON" "$FIGURES_BIN_COUNTS_JSON" <<\'PY_STATUS\'',
        "import datetime, json, os, re, sys",
        "from pathlib import Path",
        "(",
        "    out_s, status_str, host, cpus_s, nboot_s,",
        "    rc_a_s, rc_f_s, wa_s, wf_s, wt_s,",
        "    at_s, ft_s,",
        "    sum_s, abc_s, figd_s, rpdf_s, fidx_s, fbc_s,",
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
        '    "analysis_bin_counts_json": abc_s,',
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
        '    "batch_id": "S15-B4",',
        '    "completed_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),',
        '    "worker_host": host,',
        '    "cpus": int(cpus_s),',
        '    "n_boot": int(nboot_s),',
        '    "exit_codes": {"analyze": int(rc_a_s), "figures": int(rc_f_s)},',
        '    "wall_seconds": {"analyze": int(wa_s), "figures": int(wf_s), "total": int(wt_s)},',
        '    "peak_rss_kb": int(peak_rss_kb),',
        '    "step_rss_kb": step_rss_kb,',
        '    "outputs": out_paths,',
        '    "output_sizes_bytes": output_sizes_bytes,',
        "}",
        "out_p = Path(out_s)",
        'tmp_p = out_p.with_name(f".{out_p.name}.tmp.{os.getpid()}")',
        'tmp_p.write_text(json.dumps(payload, indent=2) + "\\n")',
        "tmp_p.replace(out_p)",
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
        '    echo "[$(date -u +%FT%TZ)] Step 1/2: Running stage15_analyze.py --mode full (n_boot=${N_BOOT}, workers=${CPUS})..."',
        "    ANALYZE_CMD=(",
        '        python3 "$LOCAL_ANALYZE_SCRIPT"',
        "        --mode full",
        '        --results-root "$RESULTS_ROOT"',
        '        --stage14-summary "$LOCAL_STAGE14_SUMMARY"',
        '        --stage13-summary "$LOCAL_STAGE13_SUMMARY"',
        '        --stage12-summary "$LOCAL_STAGE12_SUMMARY"',
        '        --s14-b1-dir "$S14_B1_DIR"',
        '        --s13-b1-dir "$S13_B1_DIR"',
        '        --canary-dir "$CANARY_DIR"',
        '        --b1-dir "$S15_B1_DIR"',
        '        --expected-b1-shards "$EXPECTED_B1_SHARDS"',
        '        --b2-dir "$S15_B2_DIR"',
        '        --expected-b2-shards "$EXPECTED_B2_SHARDS"',
        '        --mc24-dir "$S15_B3_DIR"',
        '        --expected-mc24-shards "$EXPECTED_MC24_SHARDS"',
        '        --crlb-grid-json "$LOCAL_CRLB_GRID"',
        '        --crlb-bin "$LOCAL_CRLB_BIN"',
        '        --field-map "$FIELD_MAP"',
        '        --wafer-geom "$LOCAL_WAFER_GEOM"',
        '        --acts-material "$LOCAL_ACTS_MATERIAL"',
        '        --g4-raytrace "$LOCAL_G4_RAYTRACE"',
        '        --output-dir "$ANALYSIS_DIR"',
        '        --n-boot "$N_BOOT"',
        '        --workers "$CPUS"',
        "    )",
        '    if [[ -f "$LOCAL_STAGE14_CRLB_GRID" ]]; then',
        '        ANALYZE_CMD+=(--stage14-crlb-grid-json "$LOCAL_STAGE14_CRLB_GRID")',
        "    fi",
        '    if [[ -f "$LOCAL_STAGE13_CRLB_GRID" ]]; then',
        '        ANALYZE_CMD+=(--stage13-crlb-grid-json "$LOCAL_STAGE13_CRLB_GRID")',
        "    fi",
        '    if [[ -n "$LOCAL_CANARY_MANIFEST" && -f "$LOCAL_CANARY_MANIFEST" ]]; then',
        '        ANALYZE_CMD+=(--canary-manifest "$LOCAL_CANARY_MANIFEST")',
        "    fi",
        '    if [[ -n "$LOCAL_S15_B1_MANIFEST" && -f "$LOCAL_S15_B1_MANIFEST" ]]; then',
        '        ANALYZE_CMD+=(--b1-manifest "$LOCAL_S15_B1_MANIFEST")',
        "    fi",
        '    if [[ -n "$LOCAL_S15_B2_MANIFEST" && -f "$LOCAL_S15_B2_MANIFEST" ]]; then',
        '        ANALYZE_CMD+=(--b2-manifest "$LOCAL_S15_B2_MANIFEST")',
        "    fi",
        '    if [[ "$SKIP_CRLB_RUN" == "1" ]]; then',
        "        ANALYZE_CMD+=(--skip-crlb-run)",
        "    fi",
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
        '        echo "ERROR: stage15_analyze.py failed rc=${RC_ANALYZE} wall=${WALL_ANALYZE}s" >&2',
        '        write_status "failed_analyze"',
        '        exit "$RC_ANALYZE"',
        "    fi",
        "fi",
        "",
        'echo "[$(date -u +%FT%TZ)] Step 2/2: Rendering 6 publication figures + 6-page PDF via stage15_figures.py..."',
        "FIGURES_CMD=(",
        '    python3 "$LOCAL_FIGURES_SCRIPT"',
        '    --summary-json "$SUMMARY_JSON"',
        '    --bin-counts-json "$ANALYSIS_BIN_COUNTS_JSON"',
        '    --output-dir "$FIGURES_DIR"',
        ")",
        "TS2=$(date +%s)",
        "set +e",
        'run_timed "$FIGURES_TIME_FILE" "${FIGURES_CMD[@]}"',
        "RC_FIGURES=$?",
        "set -e",
        "WALL_FIGURES=$(($(date +%s) - TS2))",
        "if [[ $RC_FIGURES -ne 0 ]]; then",
        '    echo "ERROR: stage15_figures.py failed rc=${RC_FIGURES} wall=${WALL_FIGURES}s" >&2',
        '    write_status "failed_figures"',
        '    exit "$RC_FIGURES"',
        "fi",
        "",
        "# Verify all mandatory wrapup outputs exist and are non-empty",
        'for req_out in "$SUMMARY_JSON" "$ANALYSIS_BIN_COUNTS_JSON" "$REPORT_PDF" "$FIGURES_INDEX_JSON" "$FIGURES_BIN_COUNTS_JSON"; do',
        '    if [[ ! -s "$req_out" ]]; then',
        '        echo "ERROR: Missing or empty required wrapup output: ${req_out}" >&2',
        '        write_status "failed_verify"',
        "        exit 19",
        "    fi",
        "done",
        "",
        'write_status "ok"',
        "WALL_TOTAL=$(($(date +%s) - T0))",
        'echo "[$(date -u +%FT%TZ)] Stage 15 Wrapup (S15-B4) COMPLETE in ${WALL_TOTAL}s (analyze=${WALL_ANALYZE}s, figures=${WALL_FIGURES}s)"',
        "",
    ]
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Submit Stage 15 8-Core SSD-Staged HTCondor Wrapup Job (S15-B4: "
            "stage15_analyze.py --mode full + stage15_figures.py under LCG_107)."
        )
    )
    parser.add_argument("--results-root", type=Path, default=RESULTS_ROOT)
    parser.add_argument("--afs-submit-root", type=Path, default=AFS_SUBMIT_ROOT)
    parser.add_argument("--analyze-script", type=Path, default=ANALYZE_SCRIPT_DEFAULT)
    parser.add_argument("--figures-script", type=Path, default=FIGURES_SCRIPT_DEFAULT)
    parser.add_argument("--s15-b1-dir", type=Path, default=S15_B1_DIR_DEFAULT)
    parser.add_argument("--s15-b1-manifest", type=Path, default=S15_B1_MANIFEST_DEFAULT)
    parser.add_argument("--expected-b1-shards", type=int, default=None)
    parser.add_argument("--s15-b2-dir", type=Path, default=S15_B2_DIR_DEFAULT)
    parser.add_argument("--s15-b2-manifest", type=Path, default=S15_B2_MANIFEST_DEFAULT)
    parser.add_argument("--expected-b2-shards", type=int, default=None)
    parser.add_argument("--s15-b3-dir", type=Path, default=S15_B3_DIR_DEFAULT)
    parser.add_argument("--expected-mc24-shards", type=int, default=100)
    parser.add_argument("--canary-dir", type=Path, default=S15_CANARY_DIR_DEFAULT)
    parser.add_argument("--canary-manifest", type=Path, default=S15_CANARY_MANIFEST_DEFAULT)
    parser.add_argument("--stage14-summary", type=Path, default=STAGE14_SUMMARY_DEFAULT)
    parser.add_argument("--stage14-crlb-grid", type=Path, default=STAGE14_CRLB_GRID_DEFAULT)
    parser.add_argument("--s14-b1-dir", type=Path, default=STAGE14_B1_DIR_DEFAULT)
    parser.add_argument("--stage13-summary", type=Path, default=STAGE13_SUMMARY_DEFAULT)
    parser.add_argument("--stage13-crlb-grid", type=Path, default=STAGE13_CRLB_GRID_DEFAULT)
    parser.add_argument("--s13-b1-dir", type=Path, default=STAGE13_B1_DIR_DEFAULT)
    parser.add_argument("--stage12-summary", type=Path, default=STAGE12_SUMMARY_DEFAULT)
    parser.add_argument("--crlb-bin", type=Path, default=S15_CRLB_BIN_DEFAULT)
    parser.add_argument("--crlb-grid", type=Path, default=S15_CRLB_GRID_DEFAULT)
    parser.add_argument("--acts-material", type=Path, default=S15_ACTS_MATERIAL_DEFAULT)
    parser.add_argument("--wafer-geom", type=Path, default=WAFER_GEOM_DEFAULT)
    parser.add_argument("--field-map", type=Path, default=FIELD_MAP_DEFAULT)
    parser.add_argument("--g4-raytrace", type=Path, default=S15_G4_2D_RAYTRACE_DEFAULT)
    parser.add_argument("--cpus", type=int, default=8)
    parser.add_argument("--memory-mb", type=int, default=16000)
    parser.add_argument("--disk-kb", type=int, default=8000000)
    parser.add_argument("--flavour", default="longlunch")
    parser.add_argument("--n-boot", type=int, default=10000)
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
        "--figures-only",
        action="store_true",
        help="Re-render 6 figures from existing stage15_summary.json.",
    )
    parser.add_argument(
        "--skip-crlb-run",
        action="store_true",
        help="Pass --skip-crlb-run to stage15_analyze.py.",
    )
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Pass --allow-partial to stage15_analyze.py.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Prepare wrapper, .sub, and manifest without submitting (default).",
    )
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Explicitly invoke condor_submit for S15-B4.",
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
    if args.schedd and is_hard_excluded_schedd(args.schedd):
        raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {args.schedd}")

    results_root: Path = args.results_root
    results_root.mkdir(parents=True, exist_ok=True)
    args.g4_raytrace = resolve_json_or_gz(args.g4_raytrace)
    args.acts_material = resolve_json_or_gz(args.acts_material)
    expected_b1_shards = detect_expected_shards(args.s15_b1_manifest, args.expected_b1_shards, 112)
    expected_b2_shards = detect_expected_shards(args.s15_b2_manifest, args.expected_b2_shards, 140)

    missing_inputs = verify_wrapup_inputs(
        analyze_script=args.analyze_script,
        figures_script=args.figures_script,
        s15_b1_dir=args.s15_b1_dir,
        s15_b1_manifest=args.s15_b1_manifest,
        s15_b2_dir=args.s15_b2_dir,
        s15_b2_manifest=args.s15_b2_manifest,
        s15_b3_dir=args.s15_b3_dir,
        canary_dir=args.canary_dir,
        canary_manifest=args.canary_manifest,
        stage14_summary=args.stage14_summary,
        stage14_crlb_grid=args.stage14_crlb_grid,
        s14_b1_dir=args.s14_b1_dir,
        stage13_summary=args.stage13_summary,
        stage13_crlb_grid=args.stage13_crlb_grid,
        s13_b1_dir=args.s13_b1_dir,
        stage12_summary=args.stage12_summary,
        crlb_bin=args.crlb_bin,
        crlb_grid=args.crlb_grid,
        acts_material=args.acts_material,
        wafer_geom=args.wafer_geom,
        field_map=args.field_map,
        g4_raytrace=args.g4_raytrace,
        figures_only=bool(args.figures_only),
        allow_unbuilt=bool(args.allow_unbuilt),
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
        n_boot=args.n_boot,
        results_root=results_root,
        analyze_script=args.analyze_script,
        figures_script=args.figures_script,
        s15_b1_dir=args.s15_b1_dir,
        s15_b1_manifest=args.s15_b1_manifest,
        expected_b1_shards=expected_b1_shards,
        s15_b2_dir=args.s15_b2_dir,
        s15_b2_manifest=args.s15_b2_manifest,
        expected_b2_shards=expected_b2_shards,
        s15_b3_dir=args.s15_b3_dir,
        expected_mc24_shards=args.expected_mc24_shards,
        canary_dir=args.canary_dir,
        canary_manifest=args.canary_manifest,
        stage14_summary=args.stage14_summary,
        stage14_crlb_grid=args.stage14_crlb_grid,
        s14_b1_dir=args.s14_b1_dir,
        stage13_summary=args.stage13_summary,
        stage13_crlb_grid=args.stage13_crlb_grid,
        s13_b1_dir=args.s13_b1_dir,
        stage12_summary=args.stage12_summary,
        crlb_bin=args.crlb_bin,
        crlb_grid=args.crlb_grid,
        acts_material=args.acts_material,
        wafer_geom=args.wafer_geom,
        field_map=args.field_map,
        g4_raytrace=args.g4_raytrace,
        figures_only=bool(args.figures_only),
        skip_crlb_run=bool(args.skip_crlb_run),
        allow_partial=bool(args.allow_partial),
    )
    wrapper.write_text(wrapper_text, encoding="utf-8")
    wrapper.chmod(0o755)

    sub_file = sub_dir / "stage15_wrapup.sub"
    sub_content = (
        f"universe = vanilla\n"
        f"initialdir = {sub_dir}\n"
        f"executable = {wrapper}\n"
        f"request_cpus = {int(args.cpus)}\n"
        f"request_memory = {int(args.memory_mb)}\n"
        f"request_disk = {int(args.disk_kb)}\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "{args.flavour}"\n'
        f'+GeoRotationStage = "Stage15_FASERNU04Mat_S15_B4_Wrapup"\n'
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
        "batch_id": "S15-B4",
        "mode": "submit" if args.submit else "dry_run",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "query_timestamp_utc": schedd_info["query_timestamp_utc"],
        "calypso_git_sha": CALYPSO_STAGE15_GIT_SHA,
        "tier3_calypso_run": str(TIER3_CALYPSO_RUN),
        "results_root": str(results_root),
        "afs_submit_dir": str(sub_dir),
        "afs_logs_dir": str(logs_dir),
        "wrapper_script": str(wrapper),
        "submit_file": str(sub_file),
        "submit_file_bytes": sub_file.stat().st_size,
        "cpus": int(args.cpus),
        "memory_mb": int(args.memory_mb),
        "disk_kb": int(args.disk_kb),
        "flavour": args.flavour,
        "n_boot": int(args.n_boot),
        "expected_b1_shards": int(expected_b1_shards),
        "expected_b2_shards": int(expected_b2_shards),
        "expected_mc24_shards": int(args.expected_mc24_shards),
        "figures_only": bool(args.figures_only),
        "skip_crlb_run": bool(args.skip_crlb_run),
        "allow_partial": bool(args.allow_partial),
        "lcg_setup": LCG_SETUP,
        "faser_mpl_style_src": str(FASER_MPL_STYLE_SRC),
        "missing_inputs": missing_inputs,
        "inputs": {
            "analyze_script": str(args.analyze_script),
            "figures_script": str(args.figures_script),
            "s15_b1_dir": str(args.s15_b1_dir),
            "s15_b1_manifest": str(args.s15_b1_manifest),
            "s15_b2_dir": str(args.s15_b2_dir),
            "s15_b2_manifest": str(args.s15_b2_manifest),
            "s15_b3_dir": str(args.s15_b3_dir),
            "canary_dir": str(args.canary_dir),
            "canary_manifest": str(args.canary_manifest),
            "stage14_summary": str(args.stage14_summary),
            "stage14_crlb_grid": str(args.stage14_crlb_grid),
            "s14_b1_dir": str(args.s14_b1_dir),
            "stage13_summary": str(args.stage13_summary),
            "stage13_crlb_grid": str(args.stage13_crlb_grid),
            "s13_b1_dir": str(args.s13_b1_dir),
            "stage12_summary": str(args.stage12_summary),
            "crlb_bin": str(args.crlb_bin),
            "crlb_grid": str(args.crlb_grid),
            "acts_material": str(args.acts_material),
            "wafer_geom": str(args.wafer_geom),
            "field_map": str(args.field_map),
            "g4_raytrace": str(args.g4_raytrace),
        },
        "outputs": {
            "summary_json": str(results_root / "analysis" / "stage15_summary.json"),
            "analysis_bin_counts_json": str(results_root / "analysis" / "bin_counts.json"),
            "figures_dir": str(results_root / "figures"),
            "report_pdf": str(results_root / "figures" / "stage15_fasernu04_material_report.pdf"),
            "figures_index_json": str(results_root / "figures" / "figures_index.json"),
            "figures_bin_counts_json": str(results_root / "figures" / "bin_counts.json"),
            "wrapup_status_json": str(results_root / "wrapup_status.json"),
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

    atomic_write_json(results_root / "condor_manifest_wrapup.json", manifest)
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
