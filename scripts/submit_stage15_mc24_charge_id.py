#!/usr/bin/env python3
"""HTCondor Submitter for Official GitLab `master` + Stage 15 4-Config MC24 Muon Charge-ID Study.

Batches:
  - `canary` (2 jobs x 2,000 evts = 4,000 evts, 4 x 500 sub-chunks, f00 [0..1999] of 100047 & 100048):
      RequestCpus = 4, RequestMemory = 8000 MB, RequestDisk = 24 GB, +JobFlavour = "longlunch".
  - `prod` (100 jobs x 5,000 evts = 500,000 evts, 4 x 1,250 sub-chunks):
      50 jobs 100047 (mu-) + 50 jobs 100048 (mu+) across f00..f04 (10 jobs x 5,000 = 50,000 evts/file
      per DSID; f00 covers [0..49999] for exact closure vs EOS phy/s0013-r0022 & bck/s0013-r0022).
      RequestCpus = 4, RequestMemory = 8000 MB, RequestDisk = 24 GB, +JobFlavour = "longlunch",
      spread across 2 distinct healthy idle EL9 bigbird schedds by default.
  - `wrapup` (1 job):
      RequestCpus = 8, RequestMemory = 16000 MB, RequestDisk = 10 GB, +JobFlavour = "longlunch".
      Stages repo scripts + faser-mpl-style/src + shard inputs to local SSD BEFORE sourcing LCG_107,
      then runs analysis/stage15_mc24_charge_id.py + analysis/stage15_mc24_charge_id_figures.py.

Strict Guardrails (AGENTS.md & Stage 15):
  - Queries live `condor_status -schedd` and `condor_q -name <schedd> -totals`.
  - HARD-EXCLUDES BOTH `bigbird20.cern.ch` AND `bigbird21.cern.ch` unconditionally.
  - Writes `.sub`, copied `worker.sh` / `run_wrapup.sh`, copied `tasks.json`, and stdio logs
    strictly on AFS `~/condor/geoRotation_test/stage15_fasernu04_material/mc24_charge_id/`
    (`should_transfer_files = NO`, `getenv = False`, ZERO `/eos/` paths inside ANY `.sub`).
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
    CALYPSO_ASETUP_FASER,
    CALYPSO_STAGE15_GIT_SHA,
    RESULTS_ROOT,
    STAGE15_HARD_EXCLUDED_SCHEDDS,
    STAGE15_OVERLAY_RUN_DEFAULT,
    TIER3_CALYPSO_RUN,
    atomic_copy_file,
    atomic_write_json,
    is_hard_excluded_schedd,
    query_best_schedd,
    query_top_n_schedds,
)

assert "bigbird20.cern.ch" in STAGE15_HARD_EXCLUDED_SCHEDDS, "bigbird20.cern.ch must be hard-excluded"
assert "bigbird21.cern.ch" in STAGE15_HARD_EXCLUDED_SCHEDDS, "bigbird21.cern.ch must be hard-excluded"

# Frozen study roots and build anchors
MC24_SUBDIR = "mc24_charge_id"
MC24_RESULTS_ROOT_DEFAULT = RESULTS_ROOT / MC24_SUBDIR
MC24_AFS_SUBMIT_ROOT_DEFAULT = AFS_SUBMIT_ROOT / MC24_SUBDIR

BASE_CALYPSO_RUN_DEFAULT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/mr_refactor_builds/base_9efc808c/run"
)
BASE_CALYPSO_GIT_SHA = "9efc808c"
LCG_SETUP = "/cvmfs/sft.cern.ch/lcg/views/LCG_107/x86_64-el9-gcc13-opt/setup.sh"
FASER_MPL_STYLE_SRC = Path("/eos/home-x/xcheng/FASER/faser-mpl-style/src")
STAGE15_GUN_JSON_DEFAULT = RESULTS_ROOT / "charge_misid" / "analysis" / "charge_misid_summary.json"

WORKER_SRC_DEFAULT = REPO_ROOT / "scripts" / "stage15_mc24_charge_id_worker.sh"
REDUCE_BIN_DEFAULT = MC24_RESULTS_ROOT_DEFAULT / "bin" / "stage15_mc24_phys_reduce"
ANALYZE_SCRIPT_DEFAULT = REPO_ROOT / "analysis" / "stage15_mc24_charge_id.py"
FIGURES_SCRIPT_DEFAULT = REPO_ROOT / "analysis" / "stage15_mc24_charge_id_figures.py"

# Frozen MC24 particle-gun muon RDO sample anchors (verified 250,000 evts/file on EOS)
MC24_RDO_ROOT = Path("/eos/experiment/faser/data0/sim/mc24/particle_gun")
MC24_DATASET_SPECS: tuple[tuple[int, str, int], ...] = (
    (100047, "mumi", 13),
    (100048, "mupl", -13),
)
MC24_PROD_FILE_IDS: tuple[int, ...] = (0, 1, 2, 3, 4)
MC24_PROD_CHUNKS_PER_FILE = 10
MC24_PROD_EVENTS_PER_JOB = 5000
MC24_CANARY_EVENTS_PER_JOB = 2000
MC24_DEFAULT_SUBCHUNKS = 4

WORKER_CPUS = 4
WORKER_MEMORY_MB = 8000
WORKER_DISK_GB = 24
WORKER_FLAVOUR = "longlunch"

WRAPUP_CPUS = 8
WRAPUP_MEMORY_MB = 16000
WRAPUP_DISK_GB = 10
WRAPUP_FLAVOUR = "longlunch"


def rdo_path_for(dataset_id: int, file_id: int, rdo_root: Path = MC24_RDO_ROOT) -> Path:
    """Return canonical EOS RDO path for MC24 muon dataset_id in {100047, 100048} and file_id."""
    tag_map = {dsid: tag for dsid, tag, _ in MC24_DATASET_SPECS}
    if dataset_id not in tag_map:
        raise ValueError(f"Unsupported MC24 muon dataset_id={dataset_id!r}; expected {sorted(tag_map)}")
    if file_id < 0:
        raise ValueError(f"file_id must be >= 0, got {file_id!r}")
    s0 = file_id * 50
    s1 = s0 + 49
    tag = tag_map[dataset_id]
    fname = f"FaserMC-MC24_PG_{tag}_fasernu_5mrad_flukaE-{dataset_id}-{s0:05d}-{s1:05d}-s0013-RDO.root"
    return rdo_root / str(dataset_id) / "rdo" / "s0013" / fname


def _assert_unique_nonoverlapping_tasks(tasks: Sequence[dict[str, Any]]) -> None:
    """Fail-fast invariant check: unique task_ids, unique output_dirs, zero overlapping event ranges."""
    seen_ids: set[str] = set()
    seen_out: set[str] = set()
    by_file: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for t in tasks:
        tid = str(t["task_id"])
        out_dir = str(t["output_dir"])
        if tid in seen_ids:
            raise AssertionError(f"Duplicate task_id: {tid}")
        if out_dir in seen_out:
            raise AssertionError(f"Duplicate output_dir: {out_dir}")
        seen_ids.add(tid)
        seen_out.add(out_dir)

        dsid = int(t["dataset_id"])
        fid = int(t["file_id"])
        skip = int(t["skip_events"])
        nev = int(t["n_events"])
        if skip < 0 or nev <= 0:
            raise AssertionError(f"Invalid range in {tid}: skip={skip}, n_events={nev}")
        by_file.setdefault((dsid, fid), []).append((skip, skip + nev))

    for key, intervals in by_file.items():
        intervals.sort()
        for (a0, a1), (b0, b1) in zip(intervals, intervals[1:]):
            if b0 < a1:
                raise AssertionError(
                    f"Overlapping event ranges for (dataset_id, file_id)={key}: "
                    f"[{a0}, {a1}) overlaps [{b0}, {b1})"
                )


def _make_worker_task(
    *,
    batch_id: str,
    task_id: str,
    dataset_id: int,
    file_id: int,
    skip_events: int,
    n_events: int,
    n_subchunks: int,
    shards_dir: Path,
    base_calypso_run: Path,
    tier3_calypso_run: Path,
    stage15_overlay_run: Path,
    reduce_bin: Path,
    rdo_root: Path = MC24_RDO_ROOT,
    timeout_s: int = 0,
) -> dict[str, Any]:
    out_dir = shards_dir / task_id
    input_file = rdo_path_for(dataset_id, file_id, rdo_root=rdo_root)
    return {
        "batch_id": batch_id,
        "task_id": task_id,
        "dataset_id": int(dataset_id),
        "file_id": int(file_id),
        "input_file": str(input_file),
        "skip_events": int(skip_events),
        "n_events": int(n_events),
        "events": int(n_events),
        "n_subchunks": int(n_subchunks),
        "cpus": WORKER_CPUS,
        "output_dir": str(out_dir),
        "expected_outputs": [
            str(out_dir / "summary.json"),
            str(out_dir / "compact.root"),
        ],
        "base_calypso_run": str(base_calypso_run),
        "base_calypso_git_sha": BASE_CALYPSO_GIT_SHA,
        "tier3_calypso_run": str(tier3_calypso_run),
        "stage15_overlay_run": str(stage15_overlay_run),
        "stage15_calypso_git_sha": CALYPSO_STAGE15_GIT_SHA,
        "asetup_faser": str(CALYPSO_ASETUP_FASER),
        "reduce_bin": str(reduce_bin),
        "lcg_setup": LCG_SETUP,
        "timeout_s": int(timeout_s),
    }


def build_canary_tasks(
    *,
    results_root: Path,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    stage15_overlay_run: Path = STAGE15_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    rdo_root: Path = MC24_RDO_ROOT,
    events_per_job: int = MC24_CANARY_EVENTS_PER_JOB,
    n_subchunks: int = MC24_DEFAULT_SUBCHUNKS,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build canary batch: 2 jobs x 2,000 evts (f00 [0..1999] of 100047 & 100048, 4 x 500 sub-chunks)."""
    shards_dir = results_root / "canary" / "shards"
    tasks: list[dict[str, Any]] = []
    for dsid, _tag, _pdg in MC24_DATASET_SPECS:
        tid = f"mc24_cid_canary_{dsid}_f00_s00000"
        tasks.append(
            _make_worker_task(
                batch_id="S15-MC24-CANARY",
                task_id=tid,
                dataset_id=dsid,
                file_id=0,
                skip_events=0,
                n_events=events_per_job,
                n_subchunks=n_subchunks,
                shards_dir=shards_dir,
                base_calypso_run=base_calypso_run,
                tier3_calypso_run=tier3_calypso_run,
                stage15_overlay_run=stage15_overlay_run,
                reduce_bin=reduce_bin,
                rdo_root=rdo_root,
                timeout_s=timeout_s,
            )
        )
    _assert_unique_nonoverlapping_tasks(tasks)
    return tasks


def build_prod_tasks(
    *,
    results_root: Path,
    base_calypso_run: Path = BASE_CALYPSO_RUN_DEFAULT,
    tier3_calypso_run: Path = TIER3_CALYPSO_RUN,
    stage15_overlay_run: Path = STAGE15_OVERLAY_RUN_DEFAULT,
    reduce_bin: Path = REDUCE_BIN_DEFAULT,
    rdo_root: Path = MC24_RDO_ROOT,
    events_per_job: int = MC24_PROD_EVENTS_PER_JOB,
    chunks_per_file: int = MC24_PROD_CHUNKS_PER_FILE,
    file_ids: Sequence[int] = MC24_PROD_FILE_IDS,
    n_subchunks: int = MC24_DEFAULT_SUBCHUNKS,
    timeout_s: int = 0,
) -> list[dict[str, Any]]:
    """Build prod batch: 100 jobs x 5,000 evts = 500,000 evts (50 x 100047 + 50 x 100048 across f00..f04).

    Interleaved by (file_id, chunk_idx, dataset_id) so splitting across 2 schedds balances both
    mu- and mu+ and f00..f04 evenly across schedds.
    """
    shards_dir = results_root / "prod" / "shards"
    tasks: list[dict[str, Any]] = []
    for fid in file_ids:
        for c_idx in range(chunks_per_file):
            skip = c_idx * events_per_job
            for dsid, _tag, _pdg in MC24_DATASET_SPECS:
                tid = f"mc24_cid_{dsid}_f{fid:02d}_s{skip:05d}"
                tasks.append(
                    _make_worker_task(
                        batch_id="S15-MC24-PROD",
                        task_id=tid,
                        dataset_id=dsid,
                        file_id=fid,
                        skip_events=skip,
                        n_events=events_per_job,
                        n_subchunks=n_subchunks,
                        shards_dir=shards_dir,
                        base_calypso_run=base_calypso_run,
                        tier3_calypso_run=tier3_calypso_run,
                        stage15_overlay_run=stage15_overlay_run,
                        reduce_bin=reduce_bin,
                        rdo_root=rdo_root,
                        timeout_s=timeout_s,
                    )
                )
    _assert_unique_nonoverlapping_tasks(tasks)
    return tasks


def task_complete(task: dict[str, Any]) -> bool:
    """Return True iff summary.json has status=='ok', matching n_events, and non-empty expected outputs."""
    out_dir = Path(task["output_dir"])
    s_p = out_dir / "summary.json"
    if not (s_p.is_file() and s_p.stat().st_size > 0):
        return False
    try:
        s = json.loads(s_p.read_text(encoding="utf-8"))
        if s.get("status") != "ok":
            return False
        if "n_events" in task and int(s.get("n_events", -1)) != int(task["n_events"]):
            return False
    except Exception:
        return False
    expected = task.get("expected_outputs") or [str(s_p), str(out_dir / "compact.root")]
    return all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in expected)


def partition_tasks_across_schedds(
    tasks: Sequence[dict[str, Any]],
    schedds: Sequence[str],
) -> list[tuple[str, list[dict[str, Any]]]]:
    """Round-robin partition of tasks across distinct schedds (dropping empty partitions)."""
    if not schedds:
        raise ValueError("schedds must be non-empty")
    buckets: list[list[dict[str, Any]]] = [[] for _ in schedds]
    for i, t in enumerate(tasks):
        buckets[i % len(schedds)].append(dict(t))
    return [(s, b) for s, b in zip(schedds, buckets) if b]


def freeze_worker_assets(
    results_root: Path,
    *,
    base_calypso_run: Path,
    tier3_calypso_run: Path,
    stage15_overlay_run: Path,
    reduce_bin_src: Path,
    allow_unbuilt: bool,
) -> dict[str, Path]:
    """Verify required builds and atomically freeze stage15_mc24_phys_reduce binary into EOS."""
    for req_file, label in (
        (base_calypso_run / "setup.sh", "official_master base_9efc808c setup.sh"),
        (tier3_calypso_run / "setup.sh", "Tier-3 Calypso setup.sh"),
        (stage15_overlay_run / "setup.sh", "Stage 15 overlay setup.sh"),
        (Path(LCG_SETUP), "LCG_107 setup.sh"),
    ):
        if not req_file.is_file():
            if allow_unbuilt:
                print(f"[WARN] --allow-unbuilt dry-run: missing {label} at {req_file}", file=sys.stderr)
            else:
                raise FileNotFoundError(f"Missing required {label}: {req_file}")

    frozen_bin = results_root / "frozen" / "bin" / "stage15_mc24_phys_reduce"
    frozen_bin.parent.mkdir(parents=True, exist_ok=True)
    if reduce_bin_src.is_file():
        atomic_copy_file(reduce_bin_src, frozen_bin, executable=True)
    elif allow_unbuilt:
        print(
            f"[WARN] --allow-unbuilt dry-run: missing reduce_bin at {reduce_bin_src}",
            file=sys.stderr,
        )
    else:
        raise FileNotFoundError(f"Missing required compiled reducer binary: {reduce_bin_src}")

    return {"reduce_bin": frozen_bin}


def write_and_submit_worker_slice(
    *,
    batch_id: str,
    slice_name: str,
    worker_src: Path,
    tasks: list[dict[str, Any]],
    eos_batch_dir: Path,
    afs_batch_dir: Path,
    flavour: str,
    cpus: int,
    memory_mb: int,
    disk_gb: int,
    schedd: str,
    do_submit: bool,
) -> dict[str, Any]:
    """Write frozen tasks.json (EOS + AFS), AFS worker.sh & AFS-only .sub, optionally submit."""
    if is_hard_excluded_schedd(schedd):
        raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {schedd}")
    if not worker_src.is_file():
        raise FileNotFoundError(f"Missing worker script: {worker_src}")

    eos_batch_dir.mkdir(parents=True, exist_ok=True)
    afs_batch_dir.mkdir(parents=True, exist_ok=True)
    afs_logs = afs_batch_dir / "logs"
    afs_logs.mkdir(parents=True, exist_ok=True)

    for t in tasks:
        Path(t["output_dir"]).mkdir(parents=True, exist_ok=True)

    eos_tasks_json = eos_batch_dir / f"tasks_{slice_name}.json"
    afs_tasks_json = afs_batch_dir / "tasks.json"
    atomic_write_json(eos_tasks_json, tasks)
    atomic_write_json(afs_tasks_json, tasks)

    afs_worker = afs_batch_dir / "worker.sh"
    atomic_copy_file(worker_src, afs_worker, executable=True)

    sub_file = afs_batch_dir / f"{slice_name}.sub"
    sub_content = (
        f"universe = vanilla\n"
        f"initialdir = {afs_batch_dir}\n"
        f"executable = {afs_worker}\n"
        f"arguments = {afs_tasks_json} $(Process)\n"
        f"request_cpus = {int(cpus)}\n"
        f"request_memory = {int(memory_mb)}\n"
        f"request_disk = {int(disk_gb)}GB\n"
        f'+WantOS = "el9"\n'
        f'+JobFlavour = "{flavour}"\n'
        f'+GeoRotationStage = "Stage15_MC24ChargeID_{batch_id}_{slice_name}"\n'
        f"getenv = False\n"
        f"should_transfer_files = NO\n"
        f'environment = "CCACHE_DISABLE=1 HOME={Path.home()}"\n'
        f"output = {afs_logs}/{slice_name}.$(Cluster).$(Process).out\n"
        f"error = {afs_logs}/{slice_name}.$(Cluster).$(Process).err\n"
        f"log = {afs_logs}/{slice_name}.events.log\n"
        f"queue {len(tasks)}\n"
    )
    if "/eos/" in sub_content:
        raise RuntimeError(
            f"Submit file {sub_file} contains an /eos/ path; violating AFS-only .sub guardrail!"
        )
    sub_file.write_text(sub_content, encoding="utf-8")

    cluster_id: int | None = None
    cluster_stdout: str | None = None
    if do_submit and tasks:
        cluster_stdout = subprocess.check_output(
            ["condor_submit", "-name", schedd, str(sub_file)],
            text=True,
        ).strip()
        for tok in cluster_stdout.split():
            if tok.endswith(".") and tok[:-1].isdigit():
                cluster_id = int(tok[:-1])
                break

    total_events = sum(int(t.get("n_events", t.get("events", 0))) for t in tasks)
    return {
        "batch_id": batch_id,
        "slice_name": slice_name,
        "worker_source": str(worker_src),
        "n_jobs": len(tasks),
        "total_events": int(total_events),
        "cpus": int(cpus),
        "memory_mb": int(memory_mb),
        "disk_gb": int(disk_gb),
        "flavour": flavour,
        "tasks_json_eos": str(eos_tasks_json),
        "tasks_json_afs": str(afs_tasks_json),
        "afs_submit_dir": str(afs_batch_dir),
        "afs_logs_dir": str(afs_logs),
        "submit_file": str(sub_file),
        "submit_file_bytes": sub_file.stat().st_size,
        "schedd": schedd,
        "cluster_id": cluster_id,
        "cluster_stdout": cluster_stdout,
        "submitted": bool(do_submit and tasks),
    }


def build_wrapup_shell_script(
    *,
    cpus: int,
    results_root: Path,
    shards_dir: Path,
    expected_shards: int,
    analyze_script: Path,
    figures_script: Path,
    stage15_gun_json: Path,
    skip_figures: bool,
    eos_r0022_check: bool,
) -> str:
    """Render 8-core SSD-staged LCG_107 wrapup script (stages scripts & faser-mpl-style BEFORE LCG_107)."""
    q = shlex.quote
    analysis_dir = results_root / "analysis"
    figures_dir = results_root / "figures"
    status_json = results_root / "wrapup_status.json"

    lines = [
        "#!/usr/bin/env bash",
        "# Stage 15 8-Core SSD-Staged MC24 Muon Charge-ID Wrapup Worker",
        "set -euo pipefail",
        "",
        "export OMP_NUM_THREADS=1",
        "export OPENBLAS_NUM_THREADS=1",
        "export MKL_NUM_THREADS=1",
        "export NUMEXPR_NUM_THREADS=1",
        "export PYTHONDONTWRITEBYTECODE=1",
        "export CCACHE_DISABLE=1",
        "",
        'SCRATCH_BASE="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}"',
        'WORK_ROOT="${SCRATCH_BASE}/work_s15_mc24_cid_wrapup_$$"',
        'mkdir -p "$WORK_ROOT/mplconfig" "$WORK_ROOT/out/analysis" "$WORK_ROOT/out/figures"',
        'export MPLCONFIGDIR="$WORK_ROOT/mplconfig"',
        "cleanup() {",
        "    cd / 2>/dev/null || true",
        '    rm -rf "$WORK_ROOT"',
        "}",
        "trap cleanup EXIT",
        "",
        'WORKER_HOST="$(hostname -f 2>/dev/null || hostname)"',
        f'echo "[$(date -u +%FT%TZ)] Stage 15 MC24 Charge-ID wrapup starting on ${{WORKER_HOST}} (cpus={int(cpus)})"',
        "",
        f"REPO_ROOT_SRC={q(str(REPO_ROOT))}",
        f"FASER_MPL_STYLE_SRC={q(str(FASER_MPL_STYLE_SRC))}",
        f"RESULTS_ROOT={q(str(results_root))}",
        f"SHARDS_DIR={q(str(shards_dir))}",
        f"EXPECTED_SHARDS={int(expected_shards)}",
        f"ANALYSIS_DIR={q(str(analysis_dir))}",
        f"FIGURES_DIR={q(str(figures_dir))}",
        f"ANALYZE_SCRIPT={q(str(analyze_script))}",
        f"FIGURES_SCRIPT={q(str(figures_script))}",
        f"STAGE15_GUN_JSON={q(str(stage15_gun_json))}",
        f"STATUS_JSON={q(str(status_json))}",
        f"CPUS={int(cpus)}",
        f"SKIP_FIGURES={1 if skip_figures else 0}",
        f"EOS_R0022_CHECK={1 if eos_r0022_check else 0}",
        'mkdir -p "$ANALYSIS_DIR" "$FIGURES_DIR"',
        "",
        "# Stage repo scripts, faser-mpl-style/src, optional Stage 15 gun summary, and shard inputs",
        "# to local SSD scratch BEFORE sourcing LCG_107 to avoid EOS FUSE contention.",
        'LOCAL_STAGE="${WORK_ROOT}/local_stage"',
        'LOCAL_REPO="${LOCAL_STAGE}/repo"',
        'LOCAL_STYLE_SRC="${LOCAL_STAGE}/faser_mpl_style_src"',
        'LOCAL_ASSETS="${LOCAL_STAGE}/assets"',
        'LOCAL_SHARDS_DIR="${LOCAL_STAGE}/shards"',
        'mkdir -p "${LOCAL_REPO}/analysis" "${LOCAL_REPO}/configs" "${LOCAL_REPO}/scripts" "${LOCAL_STYLE_SRC}" "${LOCAL_ASSETS}" "${LOCAL_SHARDS_DIR}"',
        "",
        "stage_file() {",
        '    local src="$1"',
        '    local dst="$2"',
        "    local attempt",
        "    for attempt in 1 2 3; do",
        '        if cp -f "$src" "$dst" && [[ -s "$dst" ]]; then',
        "            return 0",
        "        fi",
        "        sleep 1",
        "    done",
        '    echo "[ERROR] Failed to stage ${src} -> ${dst}" >&2',
        "    return 1",
        "}",
        "",
        "stage_py_dir() {",
        '    local sub="$1"',
        '    local src_dir="${REPO_ROOT_SRC}/${sub}"',
        '    local dst_dir="${LOCAL_REPO}/${sub}"',
        "    local py_files=()",
        "    shopt -s nullglob",
        '    py_files=("${src_dir}"/*.py)',
        "    shopt -u nullglob",
        "    if [[ ${#py_files[@]} -eq 0 ]]; then return 0; fi",
        '    cp -f "${py_files[@]}" "${dst_dir}/"',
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
        "T_STAGE_0=$(date +%s)",
        "stage_py_dir analysis",
        "stage_py_dir configs",
        "stage_py_dir scripts",
        'LOCAL_ANALYZE_SCRIPT="${LOCAL_REPO}/analysis/$(basename "$ANALYZE_SCRIPT")"',
        'LOCAL_FIGURES_SCRIPT="${LOCAL_REPO}/analysis/$(basename "$FIGURES_SCRIPT")"',
        'stage_file "$ANALYZE_SCRIPT" "$LOCAL_ANALYZE_SCRIPT"',
        'if [[ "$SKIP_FIGURES" != "1" ]]; then',
        '    stage_file "$FIGURES_SCRIPT" "$LOCAL_FIGURES_SCRIPT"',
        '    stage_dir_tree "$FASER_MPL_STYLE_SRC" "$LOCAL_STYLE_SRC"',
        '    find "$LOCAL_STYLE_SRC" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true',
        "fi",
        'stage_dir_tree "$SHARDS_DIR" "$LOCAL_SHARDS_DIR"',
        'LOCAL_GUN_JSON=""',
        'if [[ -s "$STAGE15_GUN_JSON" ]]; then',
        '    LOCAL_GUN_JSON="${LOCAL_ASSETS}/charge_misid_summary.json"',
        '    stage_file "$STAGE15_GUN_JSON" "$LOCAL_GUN_JSON"',
        "fi",
        "WALL_STAGE=$(($(date +%s) - T_STAGE_0))",
        'STAGE_SIZE="$(du -sh "$LOCAL_STAGE" | awk \'{print $1}\')"',
        'echo "[$(date -u +%FT%TZ)] Local SSD staging complete in ${WALL_STAGE}s (size=${STAGE_SIZE})"',
        'cd "$WORK_ROOT"',
        "",
        "# Source LCG_107 AFTER local SSD staging",
        "set --",
        "set +eu",
        f"source {q(LCG_SETUP)}",
        "set -eu",
        "export OMP_NUM_THREADS=1",
        "export OPENBLAS_NUM_THREADS=1",
        "export MKL_NUM_THREADS=1",
        "export NUMEXPR_NUM_THREADS=1",
        'export PYTHONPATH="${LOCAL_STYLE_SRC}:${LOCAL_REPO}:${PYTHONPATH:-}"',
        'python3 -c "import ROOT, numpy, scipy; print(\'LCG_107 stack OK: ROOT\', ROOT.__version__, \'numpy\', numpy.__version__, \'scipy\', scipy.__version__)"',
        'if [[ "$SKIP_FIGURES" != "1" ]]; then',
        '    python3 -c "import faser_mpl_style, matplotlib; print(\'Figures stack OK:\', faser_mpl_style.__file__, \'matplotlib\', matplotlib.__version__)"',
        "fi",
        "",
        'LOCAL_OUT_ANALYSIS="${WORK_ROOT}/out/analysis"',
        'LOCAL_OUT_FIGURES="${WORK_ROOT}/out/figures"',
        'ANALYZE_TIME_FILE="${WORK_ROOT}/analyze.time"',
        'FIGURES_TIME_FILE="${WORK_ROOT}/figures.time"',
        "T0=$(date +%s)",
        "",
        "ANALYZE_CMD=(",
        '    python3 "$LOCAL_ANALYZE_SCRIPT"',
        '    --shards-dir "$LOCAL_SHARDS_DIR"',
        '    --expected-shards "$EXPECTED_SHARDS"',
        '    --output-dir "$LOCAL_OUT_ANALYSIS"',
        '    --workers "$CPUS"',
        ")",
        'if [[ -n "$LOCAL_GUN_JSON" ]]; then',
        '    ANALYZE_CMD+=(--stage15-gun-json "$LOCAL_GUN_JSON")',
        "fi",
        'if [[ "$EOS_R0022_CHECK" == "1" ]]; then',
        "    ANALYZE_CMD+=(--eos-r0022-check)",
        "fi",
        "",
        "TS1=$(date +%s)",
        'if [[ -x /usr/bin/time ]]; then',
        '    /usr/bin/time -v -o "$ANALYZE_TIME_FILE" "${ANALYZE_CMD[@]}"',
        "else",
        '    "${ANALYZE_CMD[@]}"',
        "fi",
        "WALL_ANALYZE=$(($(date +%s) - TS1))",
        'publish_dir_atomic "$LOCAL_OUT_ANALYSIS" "$ANALYSIS_DIR"',
        "",
        "# Locate generated summary JSON in LOCAL_OUT_ANALYSIS",
        'LOCAL_SUMMARY_JSON=$(python3 - "$LOCAL_OUT_ANALYSIS" <<\'PY\'',
        "import sys",
        "from pathlib import Path",
        "d = Path(sys.argv[1])",
        "for name in ('mc24_charge_id_summary.json', 'stage15_mc24_charge_id_summary.json', 'summary.json'):",
        "    p = d / name",
        "    if p.is_file() and p.stat().st_size > 0:",
        "        print(p)",
        "        sys.exit(0)",
        "cands = sorted(p for p in d.glob('*summary*.json') if p.stat().st_size > 0)",
        "if not cands:",
        "    raise SystemExit(f'ERROR: No summary JSON produced in {d}')",
        "print(cands[0])",
        "PY",
        ")",
        "",
        "WALL_FIGURES=0",
        'if [[ "$SKIP_FIGURES" != "1" ]]; then',
        "    FIGURES_CMD=(",
        '        python3 "$LOCAL_FIGURES_SCRIPT"',
        '        --summary-json "$LOCAL_SUMMARY_JSON"',
        '        --output-dir "$LOCAL_OUT_FIGURES"',
        "    )",
        "    TS2=$(date +%s)",
        '    if [[ -x /usr/bin/time ]]; then',
        '        /usr/bin/time -v -o "$FIGURES_TIME_FILE" "${FIGURES_CMD[@]}"',
        "    else",
        '        "${FIGURES_CMD[@]}"',
        "    fi",
        "    WALL_FIGURES=$(($(date +%s) - TS2))",
        '    publish_dir_atomic "$LOCAL_OUT_FIGURES" "$FIGURES_DIR"',
        "fi",
        "",
        "WALL_TOTAL=$(($(date +%s) - T0))",
        'python3 - "$STATUS_JSON" "$WORKER_HOST" "$CPUS" "$WALL_STAGE" "$WALL_ANALYZE" "$WALL_FIGURES" "$WALL_TOTAL" "$STAGE_SIZE" "$ANALYZE_TIME_FILE" "$FIGURES_TIME_FILE" "$ANALYSIS_DIR" "$FIGURES_DIR" <<\'PY\'',
        "import datetime, json, os, re, sys",
        "from pathlib import Path",
        "out_s, host, cpus_s, ws, wa, wf, wt, ssz, at_s, ft_s, ad_s, fd_s = sys.argv[1:]",
        "peak_rss_kb = 0",
        "for tp_s in (at_s, ft_s):",
        "    tp = Path(tp_s)",
        "    if tp.is_file():",
        '        m = re.search(r"Maximum resident set size \\(kbytes\\):\\s*(\\d+)", tp.read_text(errors="replace"))',
        "        if m:",
        "            peak_rss_kb = max(peak_rss_kb, int(m.group(1)))",
        "payload = {",
        '    "schema_version": 1,',
        '    "status": "ok",',
        '    "task": "stage15_mc24_charge_id_wrapup",',
        '    "completed_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),',
        '    "worker_host": host,',
        '    "cpus": int(cpus_s),',
        '    "local_stage_size": ssz,',
        '    "wall_seconds": {"stage": int(ws), "analyze": int(wa), "figures": int(wf), "total": int(wt)},',
        '    "peak_rss_kb": peak_rss_kb,',
        '    "analysis_dir": ad_s,',
        '    "figures_dir": fd_s,',
        "}",
        "out_p = Path(out_s)",
        "out_p.parent.mkdir(parents=True, exist_ok=True)",
        'tmp_p = out_p.with_name(f".{out_p.name}.tmp.{os.getpid()}")',
        'tmp_p.write_text(json.dumps(payload, indent=2) + "\\n", encoding="utf-8")',
        "os.replace(tmp_p, out_p)",
        "PY",
        'echo "[$(date -u +%FT%TZ)] Stage 15 MC24 Charge-ID wrapup COMPLETE in ${WALL_TOTAL}s"',
        "",
    ]
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "HTCondor Submitter for Official GitLab master + Stage 15 4-Config MC24 Muon "
            "Charge-ID Study (canary: 2x2k, prod: 100x5k=500k across 2 schedds, wrapup: 8-core)."
        )
    )
    parser.add_argument(
        "--batch",
        required=True,
        choices=["canary", "prod", "wrapup"],
        help="Batch to prepare/submit: canary (2x2k), prod (100x5k=500k), or wrapup (8-core).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Prepare frozen tasks, AFS-only .sub, and EOS manifest without submitting (default).",
    )
    parser.add_argument(
        "--submit",
        action="store_true",
        help="Explicitly invoke condor_submit on selected lowest-load compatible EL9 bigbird schedd(s).",
    )
    parser.add_argument(
        "--retry-missing",
        "--resubmit-missing",
        dest="retry_missing",
        action="store_true",
        help="For canary/prod: submit only incomplete or missing shards.",
    )
    parser.add_argument(
        "--retry-tag",
        default="",
        help="Optional suffix for --retry-missing batch directory & manifest (default: auto retry1, ...).",
    )
    parser.add_argument(
        "--retry-flavour",
        default="",
        help="Optional +JobFlavour override for --retry-missing (e.g. workday).",
    )
    parser.add_argument(
        "--n-schedds",
        type=int,
        default=0,
        help="Number of distinct EL9 bigbird schedds to spread across (default: 2 for prod, 1 for canary/wrapup).",
    )
    parser.add_argument(
        "--schedd",
        default="",
        help="Optional manual single schedd override (bigbird20.cern.ch & bigbird21.cern.ch hard-rejected).",
    )
    parser.add_argument(
        "--exclude-schedd",
        action="append",
        default=[],
        help="Additional schedd to exclude (repeatable; bigbird20/21 are always hard-excluded).",
    )
    parser.add_argument("--results-root", type=Path, default=MC24_RESULTS_ROOT_DEFAULT)
    parser.add_argument("--afs-submit-root", type=Path, default=MC24_AFS_SUBMIT_ROOT_DEFAULT)
    parser.add_argument("--worker-src", type=Path, default=WORKER_SRC_DEFAULT)
    parser.add_argument("--reduce-bin", type=Path, default=REDUCE_BIN_DEFAULT)
    parser.add_argument("--base-calypso-run", type=Path, default=BASE_CALYPSO_RUN_DEFAULT)
    parser.add_argument("--tier3-calypso-run", type=Path, default=TIER3_CALYPSO_RUN)
    parser.add_argument("--stage15-overlay-run", type=Path, default=STAGE15_OVERLAY_RUN_DEFAULT)
    parser.add_argument("--rdo-root", type=Path, default=MC24_RDO_ROOT)
    parser.add_argument("--n-subchunks", type=int, default=MC24_DEFAULT_SUBCHUNKS)
    parser.add_argument("--timeout-s", type=int, default=0)
    # Wrapup-specific options
    parser.add_argument("--analyze-script", type=Path, default=ANALYZE_SCRIPT_DEFAULT)
    parser.add_argument("--figures-script", type=Path, default=FIGURES_SCRIPT_DEFAULT)
    parser.add_argument("--stage15-gun-json", type=Path, default=STAGE15_GUN_JSON_DEFAULT)
    parser.add_argument(
        "--wrapup-shards-dir",
        type=Path,
        default=None,
        help="Shards directory for wrapup (default: <results-root>/prod/shards).",
    )
    parser.add_argument(
        "--expected-shards",
        type=int,
        default=100,
        help="Expected shard count for wrapup (default: 100 for prod; pass 2 for canary).",
    )
    parser.add_argument("--skip-figures", action="store_true")
    parser.add_argument(
        "--eos-r0022-check",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Pass --eos-r0022-check to stage15_mc24_charge_id.py in wrapup (default: enabled).",
    )
    parser.add_argument(
        "--allow-unbuilt",
        action="store_true",
        help="Dry-run only: allow generating manifests before C++ reducer or analysis scripts exist.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.submit and args.dry_run:
        parser.error("Cannot pass both --submit and --dry-run")
    if args.submit and args.allow_unbuilt:
        parser.error("Cannot pass --allow-unbuilt with --submit; all assets must exist before submission")
    if args.schedd and is_hard_excluded_schedd(args.schedd):
        raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {args.schedd}")
    if args.batch == "wrapup" and args.retry_missing:
        parser.error("--retry-missing applies to canary/prod batches, not wrapup")

    results_root: Path = args.results_root
    afs_root: Path = args.afs_submit_root
    results_root.mkdir(parents=True, exist_ok=True)
    afs_root.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Wrapup Batch (1 x 8-core SSD-staged LCG_107 job)
    # ------------------------------------------------------------------
    if args.batch == "wrapup":
        shards_dir = args.wrapup_shards_dir or (results_root / "prod" / "shards")
        req_checks = [
            ("lcg_setup", Path(LCG_SETUP), False),
            ("analyze_script", args.analyze_script, False),
            ("shards_dir", shards_dir, True),
        ]
        if not args.skip_figures:
            req_checks.append(("figures_script", args.figures_script, False))
            req_checks.append(("faser_mpl_style_src", FASER_MPL_STYLE_SRC, True))
        missing = [
            f"{lbl}={p}"
            for lbl, p, is_d in req_checks
            if (not p.is_dir() if is_d else not p.is_file())
        ]
        if missing:
            if args.allow_unbuilt:
                print(f"[WARN] --allow-unbuilt dry-run: missing wrapup inputs: {missing}", file=sys.stderr)
            else:
                raise FileNotFoundError("Missing wrapup input(s): " + ", ".join(missing))

        schedd_info = query_best_schedd(
            results_root,
            exclude_schedds=args.exclude_schedd,
            suffix="_mc24_wrapup",
            requested_schedd=args.schedd,
        )
        schedd = schedd_info["schedd"]

        sub_dir = afs_root / "wrapup"
        logs_dir = sub_dir / "logs"
        sub_dir.mkdir(parents=True, exist_ok=True)
        logs_dir.mkdir(parents=True, exist_ok=True)

        wrapper = sub_dir / "run_wrapup.sh"
        wrapper_text = build_wrapup_shell_script(
            cpus=WRAPUP_CPUS,
            results_root=results_root,
            shards_dir=shards_dir,
            expected_shards=args.expected_shards,
            analyze_script=args.analyze_script,
            figures_script=args.figures_script,
            stage15_gun_json=args.stage15_gun_json,
            skip_figures=bool(args.skip_figures),
            eos_r0022_check=bool(args.eos_r0022_check),
        )
        wrapper.write_text(wrapper_text, encoding="utf-8")
        wrapper.chmod(0o755)

        sub_file = sub_dir / "stage15_mc24_charge_id_wrapup.sub"
        sub_content = (
            f"universe = vanilla\n"
            f"initialdir = {sub_dir}\n"
            f"executable = {wrapper}\n"
            f"request_cpus = {WRAPUP_CPUS}\n"
            f"request_memory = {WRAPUP_MEMORY_MB}\n"
            f"request_disk = {WRAPUP_DISK_GB}GB\n"
            f'+WantOS = "el9"\n'
            f'+JobFlavour = "{WRAPUP_FLAVOUR}"\n'
            f'+GeoRotationStage = "Stage15_MC24ChargeID_Wrapup"\n'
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
            "stage": "stage15_mc24_charge_id",
            "batch": "wrapup",
            "mode": "submit" if args.submit else "dry_run",
            "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "query_timestamp_utc": schedd_info["query_timestamp_utc"],
            "results_root": str(results_root),
            "shards_dir": str(shards_dir),
            "expected_shards": int(args.expected_shards),
            "afs_submit_dir": str(sub_dir),
            "afs_logs_dir": str(logs_dir),
            "wrapper_script": str(wrapper),
            "submit_file": str(sub_file),
            "submit_file_bytes": sub_file.stat().st_size,
            "cpus": WRAPUP_CPUS,
            "memory_mb": WRAPUP_MEMORY_MB,
            "disk_gb": WRAPUP_DISK_GB,
            "flavour": WRAPUP_FLAVOUR,
            "schedd": schedd,
            "schedd_selection_rationale": schedd_info["selection_rationale"],
            "hard_excluded_schedds": schedd_info["hard_excluded_schedds"],
            "user_excluded_schedds": schedd_info["user_excluded_schedds"],
            "candidate_schedds": schedd_info["candidate_schedds"],
            "submitted": bool(args.submit),
            "cluster_id": cluster_id,
            "cluster_stdout": cluster_stdout,
        }
        atomic_write_json(results_root / "condor_manifest_wrapup.json", manifest)
        print(json.dumps(manifest, indent=2))
        return 0

    # ------------------------------------------------------------------
    # Canary / Prod Worker Batches (4-core, 8000 MB, longlunch)
    # ------------------------------------------------------------------
    assets = freeze_worker_assets(
        results_root,
        base_calypso_run=args.base_calypso_run,
        tier3_calypso_run=args.tier3_calypso_run,
        stage15_overlay_run=args.stage15_overlay_run,
        reduce_bin_src=args.reduce_bin,
        allow_unbuilt=bool(args.allow_unbuilt),
    )

    if args.batch == "canary":
        batch_id = "S15-MC24-CANARY"
        flavour = WORKER_FLAVOUR
        default_n_schedds = 1
        btasks = build_canary_tasks(
            results_root=results_root,
            base_calypso_run=args.base_calypso_run,
            tier3_calypso_run=args.tier3_calypso_run,
            stage15_overlay_run=args.stage15_overlay_run,
            reduce_bin=assets["reduce_bin"],
            rdo_root=args.rdo_root,
            n_subchunks=args.n_subchunks,
            timeout_s=args.timeout_s,
        )
    else:
        batch_id = "S15-MC24-PROD"
        flavour = WORKER_FLAVOUR
        default_n_schedds = 2
        btasks = build_prod_tasks(
            results_root=results_root,
            base_calypso_run=args.base_calypso_run,
            tier3_calypso_run=args.tier3_calypso_run,
            stage15_overlay_run=args.stage15_overlay_run,
            reduce_bin=assets["reduce_bin"],
            rdo_root=args.rdo_root,
            n_subchunks=args.n_subchunks,
            timeout_s=args.timeout_s,
        )

    retry_tag = args.retry_tag.strip()
    if args.retry_missing and not retry_tag:
        idx_r = 1
        while (results_root / f"condor_manifest_{args.batch}_retry{idx_r}.json").exists():
            idx_r += 1
        retry_tag = f"retry{idx_r}"

    eos_orig_tasks_json = results_root / "batches" / args.batch / "tasks.json"
    if args.retry_missing:
        base_tasks = (
            json.loads(eos_orig_tasks_json.read_text(encoding="utf-8"))
            if eos_orig_tasks_json.is_file()
            else btasks
        )
        missing_tasks: list[dict[str, Any]] = []
        for t in base_tasks:
            if not task_complete(t):
                updated = dict(t)
                updated["reduce_bin"] = str(assets["reduce_bin"])
                updated["base_calypso_run"] = str(args.base_calypso_run)
                updated["tier3_calypso_run"] = str(args.tier3_calypso_run)
                updated["stage15_overlay_run"] = str(args.stage15_overlay_run)
                if args.timeout_s > 0:
                    updated["timeout_s"] = int(args.timeout_s)
                missing_tasks.append(updated)
        btasks = missing_tasks
        bname_eff = f"{args.batch}_{retry_tag}"
        if args.retry_flavour:
            flavour = args.retry_flavour
    else:
        bname_eff = args.batch

    # Schedd selection (2 distinct idle EL9 bigbird schedds for prod by default!)
    req_n_schedds = args.n_schedds if args.n_schedds > 0 else default_n_schedds
    if btasks:
        req_n_schedds = min(req_n_schedds, len(btasks))
    else:
        req_n_schedds = 1

    query_suffix = f"_mc24_{bname_eff}"
    if args.schedd:
        schedd_info = query_best_schedd(
            results_root,
            exclude_schedds=args.exclude_schedd,
            suffix=query_suffix,
            requested_schedd=args.schedd,
        )
        selected_schedds = [schedd_info["schedd"]]
        query_ts = schedd_info["query_timestamp_utc"]
        hard_excluded = schedd_info["hard_excluded_schedds"]
        user_excluded = schedd_info["user_excluded_schedds"]
        candidate_schedds = schedd_info["candidate_schedds"]
        failed_probes = schedd_info["failed_probes"]
        schedd_load_file = schedd_info["schedd_load_file"]
        schedd_queue_totals: Any = {selected_schedds[0]: schedd_info["schedd_queue_totals"]}
    elif req_n_schedds > 1:
        top_info = query_top_n_schedds(
            results_root,
            n=req_n_schedds,
            exclude_schedds=args.exclude_schedd,
            suffix=query_suffix,
        )
        selected_schedds = list(top_info["schedds"])
        query_ts = top_info["query_timestamp_utc"]
        hard_excluded = top_info["hard_excluded_schedds"]
        user_excluded = top_info["user_excluded_schedds"]
        candidate_schedds = top_info["candidate_schedds"]
        failed_probes = top_info["failed_probes"]
        schedd_load_file = top_info["schedd_load_file"]
        schedd_queue_totals = top_info["schedd_queue_totals"]
    else:
        schedd_info = query_best_schedd(
            results_root,
            exclude_schedds=args.exclude_schedd,
            suffix=query_suffix,
        )
        selected_schedds = [schedd_info["schedd"]]
        query_ts = schedd_info["query_timestamp_utc"]
        hard_excluded = schedd_info["hard_excluded_schedds"]
        user_excluded = schedd_info["user_excluded_schedds"]
        candidate_schedds = schedd_info["candidate_schedds"]
        failed_probes = schedd_info["failed_probes"]
        schedd_load_file = schedd_info["schedd_load_file"]
        schedd_queue_totals = {selected_schedds[0]: schedd_info["schedd_queue_totals"]}

    for s in selected_schedds:
        if is_hard_excluded_schedd(s):
            raise RuntimeError(f"Refusing HARD EXCLUDED schedd: {s}")

    eos_batch_dir = results_root / "batches" / bname_eff
    eos_batch_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(eos_batch_dir / "tasks.json", btasks)

    slice_records: list[dict[str, Any]] = []
    if btasks:
        partitions = partition_tasks_across_schedds(btasks, selected_schedds)
        for s_idx, (schedd_name, part_tasks) in enumerate(partitions):
            slice_name = bname_eff if len(partitions) == 1 else f"{bname_eff}_s{s_idx}"
            rec = write_and_submit_worker_slice(
                batch_id=batch_id,
                slice_name=slice_name,
                worker_src=args.worker_src,
                tasks=part_tasks,
                eos_batch_dir=eos_batch_dir,
                afs_batch_dir=afs_root / slice_name,
                flavour=flavour,
                cpus=WORKER_CPUS,
                memory_mb=WORKER_MEMORY_MB,
                disk_gb=WORKER_DISK_GB,
                schedd=schedd_name,
                do_submit=bool(args.submit),
            )
            slice_records.append(rec)
    else:
        print(f"[INFO] Batch {batch_id} ({args.batch}): 0 missing shards; skipping.", file=sys.stderr)

    manifest = {
        "schema_version": 1,
        "stage": "stage15_mc24_charge_id",
        "batch": args.batch,
        "batch_id": batch_id,
        "mode": (
            ("retry_submit" if args.submit else "retry_dry_run")
            if args.retry_missing
            else ("submit" if args.submit else "dry_run")
        ),
        "retry_missing": bool(args.retry_missing),
        "retry_tag": retry_tag if args.retry_missing else "",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "query_timestamp_utc": query_ts,
        "base_calypso_run": str(args.base_calypso_run),
        "base_calypso_git_sha": BASE_CALYPSO_GIT_SHA,
        "tier3_calypso_run": str(args.tier3_calypso_run),
        "stage15_overlay_run": str(args.stage15_overlay_run),
        "stage15_calypso_git_sha": CALYPSO_STAGE15_GIT_SHA,
        "results_root": str(results_root),
        "afs_submit_root": str(afs_root),
        "frozen_assets": {k: str(v) for k, v in assets.items()},
        "schedds": selected_schedds,
        "hard_excluded_schedds": hard_excluded,
        "user_excluded_schedds": user_excluded,
        "candidate_schedds": candidate_schedds,
        "failed_schedd_probes": failed_probes,
        "schedd_load_file": schedd_load_file,
        "schedd_queue_totals": schedd_queue_totals,
        "total_jobs": sum(r["n_jobs"] for r in slice_records),
        "total_events": sum(r["total_events"] for r in slice_records),
        "batches": slice_records,
    }
    manifest_name = (
        f"condor_manifest_{args.batch}_{retry_tag}.json"
        if args.retry_missing
        else f"condor_manifest_{args.batch}.json"
    )
    atomic_write_json(results_root / manifest_name, manifest)
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
