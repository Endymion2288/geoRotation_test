#!/usr/bin/env bash
# Stage 16 High-CPU-Utilization 4-Core HTCondor Worker for Official MC Pipelines:
#   - Mode `mc24_mu_refresh`:
#       Re-runs configurable builds (`s16_unrot` or `s16_unrot,s16_rot`, plus optional
#       `official_master`) across 4 collections (3st_bwd, 3st_fwd, 4st_bwd, 4st_fwd)
#       on MC24 100047/100048 (--geom TI12MC04) -> compact.root (bit-identical Stage 15 schema).
#   - Mode `official_e`:
#       Runs configurable builds (default: official_master, s16_unrot, s16_rot) with --noIFT
#       across 2 collections (3st_bwd, 3st_fwd) on MC24 FORESEE e+e- (110033/110038/111245,
#       --geom TI12MC04) and MC22 100020 single-e (--geom TI12MC03) -> official_e_compact.root.
#   - Mode `mc24_mu_merge`:
#       Runs official_master (forced --noIFT, 3st_merge ONLY to avoid BUG-M1) and s16_*
#       (full 4ST+3ST reco -> 3st_merge + 4st_merge on SAME xAOD; optional canary builds
#       s16_unrot_unmod_merge, s16_rot_unmod_merge using unmod_overlay_run) on MC24
#       100047/100048 (--geom TI12MC04) -> compact.root (30-branch mc24_tracks with z0_mm/z1_mm).
#
# Execution Flow:
#   1. Parse task spec from AFS tasks.json[task_index]; idempotent skip if already ok.
#   2. Stage input EOS RDO ONCE onto local NVMe scratch (xrdcp --streams 4 if >= 18 GB free,
#      with clean POSIX cp / direct-path fallback).
#   3. Run N_SUBCHUNKS x len(builds) single-core subtasks longest-first across N_CPUS (4)
#      cores in isolated directories & pristine subshells (ZERO LD_LIBRARY_PATH / PYTHONPATH /
#      DATAPATH / CALIBPATH contamination across builds!). Delete xAOD immediately after ntuple calls.
#   4. Delete staged local RDO BEFORE running compiled C++17 `stage16_official_reduce`
#      under LCG_107 -> produces compact ROOT (Zstd-9) + summary.json with CPU efficiency metrics.
#   5. Atomically publish compact ROOT FIRST, summary.json LAST to EOS OUT_DIR; trap EXIT cleans scratch.
set -euo pipefail

if [[ $# -lt 2 ]]; then
    echo "Usage: $0 <tasks_json> <task_index>" >&2
    exit 2
fi

TASKS_JSON="$1"
TASK_INDEX="$2"

# Single-threaded BLAS/OpenMP inside every single-core Athena/ROOT process
# (NO AthenaMT inside one process: base_9efc808c has mutable static maps in CircleFitTrackSeedTool!)
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export CCACHE_DISABLE=1

SCRATCH_BASE="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}"
WORK_TMP="${SCRATCH_BASE}/work_s16_official_${TASK_INDEX}_$$"
mkdir -p "$WORK_TMP"

cleanup() {
    cd / 2>/dev/null || true
    rm -rf "$WORK_TMP"
}
trap cleanup EXIT

TASK_ENV_FILE="$WORK_TMP/task_env.sh"
python3 - "$TASKS_JSON" "$TASK_INDEX" "$TASK_ENV_FILE" <<'PY'
import json
import shlex
import sys
from pathlib import Path

tasks = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
idx = int(sys.argv[2])
if idx < 0 or idx >= len(tasks):
    raise SystemExit(f"ERROR: task_index={idx} out of range (len={len(tasks)})")
t = tasks[idx]

required_keys = [
    "task_id",
    "batch_id",
    "mode",
    "geom",
    "dataset_id",
    "file_id",
    "input_file",
    "skip_events",
    "n_events",
    "n_subchunks",
    "cpus",
    "output_dir",
    "base_calypso_run",
    "tier3_calypso_run",
    "overlay_run",
    "asetup_faser",
    "reduce_bin",
    "lcg_setup",
    "builds",
    "use_no_ift",
]
for k in required_keys:
    if k not in t:
        raise SystemExit(f"ERROR: missing required task key {k!r} in task_index={idx}")

mode = str(t["mode"])
if mode not in ("mc24_mu_refresh", "official_e", "mc24_mu_merge"):
    raise SystemExit(f"ERROR: unsupported mode={mode!r}")

geom = str(t["geom"])
if geom not in ("TI12MC04", "TI12MC03"):
    raise SystemExit(f"ERROR: unsupported geom={geom!r}")

builds = t["builds"]
if isinstance(builds, str):
    builds = [b.strip() for b in builds.split(",") if b.strip()]
if not isinstance(builds, list) or not builds:
    raise SystemExit(f"ERROR: builds must be a non-empty list, got {builds!r}")
valid_builds = {
    "official_master",
    "s16_unrot",
    "s16_rot",
    "s16_unrot_unmod_merge",
    "s16_rot_unmod_merge",
}
for b in builds:
    if b not in valid_builds:
        raise SystemExit(f"ERROR: unsupported build {b!r}; expected {sorted(valid_builds)}")
    if b.endswith("_unmod_merge") and mode != "mc24_mu_merge":
        raise SystemExit(f"ERROR: build {b!r} is only valid in mode='mc24_mu_merge'")

unmod_overlay_run = str(t.get("unmod_overlay_run") or "").strip()
if any(b.endswith("_unmod_merge") for b in builds) and not unmod_overlay_run:
    raise SystemExit(
        "ERROR: unmod_overlay_run is required when any *_unmod_merge build is present"
    )

use_no_ift = 1 if bool(t["use_no_ift"]) else 0
default_complete = 1 if geom == "TI12MC04" else 0
use_complete_fasernu04 = (
    1 if bool(t["use_complete_fasernu04"]) else 0
    if "use_complete_fasernu04" in t and t["use_complete_fasernu04"] is not None
    else default_complete
)
default_compact = (
    "compact.root"
    if mode in ("mc24_mu_refresh", "mc24_mu_merge")
    else "official_e_compact.root"
)
compact_filename = str(t.get("compact_filename") or default_compact)

env_map = {
    "TASK_ID": str(t["task_id"]),
    "BATCH_ID": str(t["batch_id"]),
    "MODE": mode,
    "GEOM": geom,
    "DATASET_ID": str(int(t["dataset_id"])),
    "FILE_ID": str(int(t["file_id"])),
    "INPUT_FILE": str(t["input_file"]),
    "SKIP_EVENTS": str(int(t["skip_events"])),
    "N_EVENTS": str(int(t["n_events"])),
    "N_SUBCHUNKS": str(int(t["n_subchunks"])),
    "CPUS": str(int(t["cpus"])),
    "OUTPUT_DIR": str(t["output_dir"]),
    "BASE_CALYPSO_RUN": str(t["base_calypso_run"]),
    "TIER3_CALYPSO_RUN": str(t["tier3_calypso_run"]),
    "STAGE15_OVERLAY_RUN": str(t.get("stage15_overlay_run") or ""),
    "OVERLAY_RUN": str(t["overlay_run"]),
    "UNMOD_OVERLAY_RUN": unmod_overlay_run,
    "ASETUP_FASER": str(t["asetup_faser"]),
    "REDUCE_BIN": str(t["reduce_bin"]),
    "LCG_SETUP": str(t["lcg_setup"]),
    "BUILDS_CSV": ",".join(builds),
    "USE_NO_IFT": str(use_no_ift),
    "ROT_MATERIAL_MAP": str(t.get("rot_material_map") or "RotatedInput"),
    "UNROT_MATERIAL_MAP": str(t.get("unrot_material_map") or "UnrotatedInput"),
    "USE_COMPLETE_FASERNU04": str(use_complete_fasernu04),
    "COMPACT_FILENAME": compact_filename,
    "TIMEOUT_S": str(int(t.get("timeout_s") or 0)),
    "MIN_STAGE_FREE_GB": str(int(t.get("min_stage_free_gb") or 18)),
}

lines = [f"{k}={shlex.quote(v)}" for k, v in env_map.items()]
Path(sys.argv[3]).write_text("\n".join(lines) + "\n", encoding="utf-8")
PY
# shellcheck disable=SC1090
source "$TASK_ENV_FILE"

mkdir -p "$OUTPUT_DIR"
SUMMARY_JSON="${OUTPUT_DIR}/summary.json"
COMPACT_ROOT="${OUTPUT_DIR}/${COMPACT_FILENAME}"

# Idempotent completion check
if [[ -s "$SUMMARY_JSON" && -s "$COMPACT_ROOT" ]]; then
    ALREADY_OK=$(python3 - "$TASKS_JSON" "$TASK_INDEX" "$SUMMARY_JSON" "$COMPACT_ROOT" <<'PY'
import json
import sys
from pathlib import Path

t = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))[int(sys.argv[2])]
try:
    s = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
    expected = t.get("expected_outputs") or [sys.argv[3], sys.argv[4]]
    task_builds = t.get("builds")
    if isinstance(task_builds, str):
        task_builds = [b.strip() for b in task_builds.split(",") if b.strip()]
    builds_ok = True
    if task_builds is not None:
        builds_ok = set(s.get("builds") or []) == set(task_builds)
    ok = (
        s.get("status") == "ok"
        and s.get("mode") == t.get("mode")
        and int(s.get("n_events", -1)) == int(t["n_events"])
        and builds_ok
        and all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in expected)
    )
    print("yes" if ok else "no")
except Exception:
    print("no")
PY
)
    if [[ "$ALREADY_OK" == "yes" ]]; then
        echo "[$(date -u +%FT%TZ)] Task ${TASK_ID} (${BATCH_ID}) already complete; skipping."
        exit 0
    fi
fi

JOB_T0=$(python3 -c "import time; print(f'{time.monotonic():.6f}')")
WORKER_HOST="$(hostname -f 2>/dev/null || hostname)"
echo "[$(date -u +%FT%TZ)] Start ${TASK_ID} (${BATCH_ID}) mode=${MODE} geom=${GEOM} builds=${BUILDS_CSV} noIFT=${USE_NO_IFT} dsid=${DATASET_ID} f=${FILE_ID} skip=${SKIP_EVENTS} nev=${N_EVENTS} subchunks=${N_SUBCHUNKS} cpus=${CPUS} host=${WORKER_HOST}"

# Pre-flight verification of frozen software setups and reducer binary
REQ_FILES=("$LCG_SETUP")
if [[ ",${BUILDS_CSV}," == *",official_master,"* ]]; then
    REQ_FILES+=(
        "${BASE_CALYPSO_RUN}/setup.sh"
        "${BASE_CALYPSO_RUN}/bin/faser_reco.py"
        "${BASE_CALYPSO_RUN}/bin/faser_ntuple_maker.py"
    )
fi
if [[ ",${BUILDS_CSV}," == *",s16_unrot,"* || ",${BUILDS_CSV}," == *",s16_rot,"* ]]; then
    REQ_FILES+=(
        "${TIER3_CALYPSO_RUN}/setup.sh"
        "${OVERLAY_RUN}/setup.sh"
    )
    if [[ -n "$STAGE15_OVERLAY_RUN" ]]; then
        REQ_FILES+=("${STAGE15_OVERLAY_RUN}/setup.sh")
    fi
    if [[ "$MODE" == "mc24_mu_merge" ]]; then
        REQ_FILES+=("${OVERLAY_RUN}/lib/libTrkAlgorithms.so")
    fi
fi
if [[ ",${BUILDS_CSV}," == *",s16_unrot_unmod_merge,"* || ",${BUILDS_CSV}," == *",s16_rot_unmod_merge,"* ]]; then
    REQ_FILES+=(
        "${TIER3_CALYPSO_RUN}/setup.sh"
        "${UNMOD_OVERLAY_RUN}/setup.sh"
    )
    if [[ -n "$STAGE15_OVERLAY_RUN" ]]; then
        REQ_FILES+=("${STAGE15_OVERLAY_RUN}/setup.sh")
    fi
fi

for req_file in "${REQ_FILES[@]}"; do
    if [[ ! -r "$req_file" ]]; then
        echo "ERROR: Missing or unreadable required file: ${req_file}" >&2
        exit 3
    fi
done
if [[ ! -x "$REDUCE_BIN" ]]; then
    echo "ERROR: Missing or non-executable reduce binary: ${REDUCE_BIN}" >&2
    exit 3
fi

# ---------------------------------------------------------------------------
# Step 1: Single Local-NVMe RDO Stage (xrdcp --streams 4 if >= 18 GB free)
# ---------------------------------------------------------------------------
STAGE_T0=$(python3 -c "import time; print(f'{time.monotonic():.6f}')")
FREE_KB=$(df -Pk "$WORK_TMP" | awk 'NR==2 {print $4}')
MIN_FREE_KB=$(( MIN_STAGE_FREE_GB * 1024 * 1024 ))
LOCAL_RDO="$WORK_TMP/input_rdo.root"
RDO_ARG="$INPUT_FILE"
RDO_STAGE_MODE="direct_eos"
RDO_STAGE_BYTES=0
SRC_BYTES=$(stat -c%s "$INPUT_FILE" 2>/dev/null || echo 0)

if [[ -n "$FREE_KB" && "$FREE_KB" -ge "$MIN_FREE_KB" ]]; then
    STAGED_OK=0
    if command -v xrdcp >/dev/null 2>&1; then
        echo "[$(date -u +%FT%TZ)] Staging RDO via xrdcp --streams 4 (free=$((FREE_KB / 1024 / 1024)) GB >= ${MIN_STAGE_FREE_GB} GB)..."
        if xrdcp --nopbar --force --streams 4 "root://eospublic.cern.ch/${INPUT_FILE}" "$LOCAL_RDO" && [[ -s "$LOCAL_RDO" ]]; then
            DST_BYTES=$(stat -c%s "$LOCAL_RDO" 2>/dev/null || echo 0)
            if [[ "$SRC_BYTES" -eq 0 || "$DST_BYTES" -eq "$SRC_BYTES" ]]; then
                RDO_ARG="$LOCAL_RDO"
                RDO_STAGE_MODE="xrdcp_nvme"
                RDO_STAGE_BYTES="$DST_BYTES"
                STAGED_OK=1
            else
                echo "[WARN] xrdcp size mismatch (got=${DST_BYTES}, expected=${SRC_BYTES}); retrying POSIX cp" >&2
                rm -f "$LOCAL_RDO"
            fi
        else
            echo "[WARN] xrdcp failed for ${INPUT_FILE}; falling back to POSIX cp" >&2
            rm -f "$LOCAL_RDO"
        fi
    fi

    if [[ "$STAGED_OK" -eq 0 && -r "$INPUT_FILE" ]]; then
        echo "[$(date -u +%FT%TZ)] Staging RDO via POSIX cp..."
        if cp -f "$INPUT_FILE" "$LOCAL_RDO" && [[ -s "$LOCAL_RDO" ]]; then
            DST_BYTES=$(stat -c%s "$LOCAL_RDO" 2>/dev/null || echo 0)
            if [[ "$SRC_BYTES" -eq 0 || "$DST_BYTES" -eq "$SRC_BYTES" ]]; then
                RDO_ARG="$LOCAL_RDO"
                RDO_STAGE_MODE="posix_cp_nvme"
                RDO_STAGE_BYTES="$DST_BYTES"
                STAGED_OK=1
            else
                echo "[WARN] POSIX cp size mismatch (got=${DST_BYTES}, expected=${SRC_BYTES}); using direct path" >&2
                rm -f "$LOCAL_RDO"
            fi
        else
            echo "[WARN] POSIX cp failed for ${INPUT_FILE}; using direct path" >&2
            rm -f "$LOCAL_RDO"
        fi
    fi

    if [[ "$STAGED_OK" -eq 0 ]]; then
        if [[ -r "$INPUT_FILE" ]]; then
            RDO_ARG="$INPUT_FILE"
            RDO_STAGE_MODE="direct_eos_fallback"
        else
            RDO_ARG="root://eospublic.cern.ch/${INPUT_FILE}"
            RDO_STAGE_MODE="xrootd_stream_fallback"
        fi
    fi
else
    echo "[$(date -u +%FT%TZ)] Local scratch free=$(( ${FREE_KB:-0} / 1024 / 1024 )) GB < ${MIN_STAGE_FREE_GB} GB; skipping local RDO stage."
    if [[ -r "$INPUT_FILE" ]]; then
        RDO_ARG="$INPUT_FILE"
        RDO_STAGE_MODE="direct_eos_low_disk"
    else
        RDO_ARG="root://eospublic.cern.ch/${INPUT_FILE}"
        RDO_STAGE_MODE="xrootd_stream_low_disk"
    fi
fi

STAGE_T1=$(python3 -c "import time; print(f'{time.monotonic():.6f}')")
RDO_STAGE_WALL_S=$(python3 -c "print(f'{float(${STAGE_T1}) - float(${STAGE_T0}):.3f}')")
echo "[$(date -u +%FT%TZ)] RDO ready: mode=${RDO_STAGE_MODE} wall=${RDO_STAGE_WALL_S}s arg=${RDO_ARG}"

# ---------------------------------------------------------------------------
# Step 2: Single-Core Isolated Subtask Runner (Pristine Environment Per Build)
# ---------------------------------------------------------------------------
SUBTASK_SCRIPT="$WORK_TMP/run_subtask.sh"
cat > "$SUBTASK_SCRIPT" <<'SUBEOF'
#!/usr/bin/env bash
set -euo pipefail

CHUNK_IDX="$1"
BUILD_NAME="$2"
SUB_SKIP="$3"
SUB_NEV="$4"
RDO_ARG="$5"
WORK_TMP="$6"
MODE="$7"
GEOM="$8"
USE_NO_IFT="$9"
ROT_MATERIAL_MAP="${10}"
UNROT_MATERIAL_MAP="${11}"
USE_COMPLETE_FASERNU04="${12}"
BASE_CALYPSO_RUN="${13}"
TIER3_CALYPSO_RUN="${14}"
STAGE15_OVERLAY_RUN="${15}"
OVERLAY_RUN="${16}"
ASETUP_FASER="${17}"
TIMEOUT_S="${18}"
UNMOD_OVERLAY_RUN="${19:-}"

export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export CCACHE_DISABLE=1

SUB_DIR="${WORK_TMP}/sub_c${CHUNK_IDX}_${BUILD_NAME}"
ENV_DIR="${WORK_TMP}/env_c${CHUNK_IDX}_${BUILD_NAME}"
mkdir -p "$SUB_DIR/tmp" "$ENV_DIR"
export TMPDIR="$SUB_DIR/tmp"

# Enforce pristine Athena/Calypso env (zero cross-build LD_LIBRARY_PATH/PYTHONPATH/DATAPATH/CALIBPATH leakage!)
unset LD_LIBRARY_PATH PYTHONPATH CMAKE_PREFIX_PATH ATLAS_LOCAL_ROOT_BASE AtlasSetup \
      WorkDir_DIR Calypso_DIR Athena_DIR CALIBPATH DATAPATH \
      Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP \
      WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP \
      FASER_ACTS_MATERIAL_MAP FASER_ACTS_UNROTATED_MATERIAL_MAP \
      JOBOPTSEARCHPATH ROOT_INCLUDE_PATH XMLPATH || true

# Clear positional args BEFORE sourcing Athena / Calypso scripts
set --
set +eu
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
cd "$ENV_DIR"
source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$SUB_DIR/env.log" 2>&1
ENV_RC=$?
if [[ $ENV_RC -eq 0 ]]; then
    if [[ -f "$ASETUP_FASER" ]]; then
        source "${AtlasSetup}/scripts/asetup.sh" --input="$ASETUP_FASER" Athena,24.0.41 >> "$SUB_DIR/env.log" 2>&1
    else
        export ATLAS_RELEASEDATA=/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData
        export ATLAS_POOLCOND_PATH=/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current
        source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41 >> "$SUB_DIR/env.log" 2>&1
    fi
    ENV_RC=$?
fi
export ATLAS_RELEASEDATA="${ATLAS_RELEASEDATA:-/cvmfs/faser.cern.ch/repo/sw/software/22.0/faser/offline/ReleaseData}"
export ATLAS_POOLCOND_PATH="${ATLAS_POOLCOND_PATH:-/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current}"

ACTIVE_OVERLAY_RUN="$OVERLAY_RUN"
if [[ $ENV_RC -eq 0 ]]; then
    if [[ "$BUILD_NAME" == "official_master" ]]; then
        source "${BASE_CALYPSO_RUN}/setup.sh" >> "$SUB_DIR/env.log" 2>&1
        ENV_RC=$?
    elif [[ "$BUILD_NAME" == "s16_unrot" || "$BUILD_NAME" == "s16_rot" ]]; then
        ACTIVE_OVERLAY_RUN="$OVERLAY_RUN"
        source "${TIER3_CALYPSO_RUN}/setup.sh" >> "$SUB_DIR/env.log" 2>&1
        ENV_RC=$?
        if [[ $ENV_RC -eq 0 && -n "$STAGE15_OVERLAY_RUN" ]]; then
            unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP || true
            source "${STAGE15_OVERLAY_RUN}/setup.sh" >> "$SUB_DIR/env.log" 2>&1
            ENV_RC=$?
        fi
        if [[ $ENV_RC -eq 0 ]]; then
            unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP || true
            source "${OVERLAY_RUN}/setup.sh" >> "$SUB_DIR/env.log" 2>&1
            ENV_RC=$?
        fi
    elif [[ "$BUILD_NAME" == "s16_unrot_unmod_merge" || "$BUILD_NAME" == "s16_rot_unmod_merge" ]]; then
        ACTIVE_OVERLAY_RUN="$UNMOD_OVERLAY_RUN"
        source "${TIER3_CALYPSO_RUN}/setup.sh" >> "$SUB_DIR/env.log" 2>&1
        ENV_RC=$?
        if [[ $ENV_RC -eq 0 && -n "$STAGE15_OVERLAY_RUN" ]]; then
            unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP || true
            source "${STAGE15_OVERLAY_RUN}/setup.sh" >> "$SUB_DIR/env.log" 2>&1
            ENV_RC=$?
        fi
        if [[ $ENV_RC -eq 0 ]]; then
            unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP || true
            source "${UNMOD_OVERLAY_RUN}/setup.sh" >> "$SUB_DIR/env.log" 2>&1
            ENV_RC=$?
        fi
    else
        echo "ERROR: Unknown BUILD_NAME=${BUILD_NAME}" >&2
        exit 4
    fi
fi
set -eu

if [[ $ENV_RC -ne 0 ]]; then
    echo "ERROR: Athena/Calypso env setup failed for c${CHUNK_IDX}_${BUILD_NAME} rc=${ENV_RC}" >&2
    tail -n 40 "$SUB_DIR/env.log" >&2 || true
    exit "$ENV_RC"
fi

# Strict library, PYTHONPATH, DATAPATH & CALIBPATH precedence / anti-contamination audit
python3 - "$BUILD_NAME" "$MODE" "$BASE_CALYPSO_RUN" "$TIER3_CALYPSO_RUN" "$STAGE15_OVERLAY_RUN" "$OVERLAY_RUN" "$UNMOD_OVERLAY_RUN" <<'PY'
import os
import sys
from pathlib import Path

build_name = sys.argv[1]
mode = sys.argv[2]
base_run = sys.argv[3].rstrip("/")
tier3_run = sys.argv[4].rstrip("/")
s15_run = sys.argv[5].rstrip("/")
ov_run = sys.argv[6].rstrip("/")
unmod_ov_run = sys.argv[7].rstrip("/")

ld_paths = [p for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
py_paths = [p for p in os.environ.get("PYTHONPATH", "").split(":") if p]
data_paths = [p for p in os.environ.get("DATAPATH", "").split(":") if p]
calib_paths = [p for p in os.environ.get("CALIBPATH", "").split(":") if p]

def under_root(path_s: str, root_raw: str) -> bool:
    if not root_raw:
        return False
    rp = os.path.realpath(path_s)
    rr = os.path.realpath(root_raw).rstrip("/")
    return path_s.startswith(root_raw + "/") or rp.startswith(rr + "/")

def same_root(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return os.path.realpath(a).rstrip("/") == os.path.realpath(b).rstrip("/")

def find_first(search_dirs, rel_name: str) -> str:
    for d in search_dirs:
        cand = Path(d) / rel_name
        if cand.is_file():
            return str(cand)
    return ""

required_libs = [
    "libFaserActsGeometry.so",
    "libFaserActsGeometryLib.so",
    "libFaserActsKalmanFilter.so",
    "libNtupleDumper.so",
]
if mode == "mc24_mu_merge":
    required_libs.append("libTrkAlgorithms.so")

if build_name == "official_master":
    for p in ld_paths + py_paths + data_paths + calib_paths:
        if any(tok in p for tok in ("feat_georotation", "exp_stage15", "exp_stage16")):
            raise SystemExit(
                f"ERROR: Contamination detected in official_master environment: {p!r}"
            )
    for lib in required_libs:
        first = find_first(ld_paths, lib)
        if not first or not under_root(first, base_run):
            raise SystemExit(
                f"ERROR: official_master lib precedence failed for {lib}: "
                f"first={first!r}, expected under {base_run!r}"
            )
elif build_name in ("s16_unrot_unmod_merge", "s16_rot_unmod_merge"):
    if not unmod_ov_run:
        raise SystemExit(f"ERROR: Missing unmod_overlay_run for {build_name}")
    for p in ld_paths + py_paths + data_paths + calib_paths:
        if "base_9efc808c" in p or "exp_stage16_kf_merge_fix" in p:
            raise SystemExit(
                f"ERROR: Contamination detected in {build_name} environment: {p!r}"
            )
        if ov_run and not same_root(ov_run, unmod_ov_run) and under_root(p, ov_run):
            raise SystemExit(
                f"ERROR: Merge-fix overlay contamination detected in {build_name} environment: {p!r}"
            )
    allowed_roots = [r for r in (unmod_ov_run, s15_run, tier3_run) if r]
    unmod_lib_dir = Path(unmod_ov_run) / "lib"
    unmod_libs = (
        {p.name for p in unmod_lib_dir.glob("*.so")} if unmod_lib_dir.is_dir() else set()
    )
    if "libTrkAlgorithms.so" in unmod_libs:
        raise SystemExit(
            f"ERROR: unmod_overlay_run {unmod_ov_run!r} unexpectedly contains libTrkAlgorithms.so"
        )
    s15_lib_dir = (Path(s15_run) / "lib") if s15_run else None
    s15_libs = (
        {p.name for p in s15_lib_dir.glob("*.so")}
        if (s15_lib_dir is not None and s15_lib_dir.is_dir())
        else set()
    )
    first_kf = find_first(ld_paths, "libFaserActsKalmanFilter.so")
    if not first_kf or not under_root(first_kf, unmod_ov_run):
        raise SystemExit(
            f"ERROR: {build_name} libFaserActsKalmanFilter.so must resolve under "
            f"{unmod_ov_run!r}, got {first_kf!r}"
        )
    first_trk = find_first(ld_paths, "libTrkAlgorithms.so")
    if not first_trk or not under_root(first_trk, tier3_run):
        raise SystemExit(
            f"ERROR: {build_name} libTrkAlgorithms.so must resolve under unmodified "
            f"Tier-3 {tier3_run!r}, got {first_trk!r}"
        )
    for lib in sorted(unmod_libs | s15_libs | set(required_libs)):
        first = find_first(ld_paths, lib)
        if lib in unmod_libs:
            if not first or not under_root(first, unmod_ov_run):
                raise SystemExit(
                    f"ERROR: unmod overlay lib precedence failed for {lib}: "
                    f"first={first!r}, expected under {unmod_ov_run!r}"
                )
        elif lib in s15_libs:
            if not first or not under_root(first, s15_run):
                raise SystemExit(
                    f"ERROR: Stage15 overlay lib precedence failed for {lib}: "
                    f"first={first!r}, expected under {s15_run!r}"
                )
        else:
            if not first or not any(under_root(first, r) for r in allowed_roots):
                raise SystemExit(
                    f"ERROR: {build_name} lib resolution failed for {lib}: "
                    f"first={first!r}, allowed={allowed_roots!r}"
                )
    for mod_rel in (
        "FaserActsGeometry/ActsGeometryConfig.py",
        "FaserActsKalmanFilter/CKF2Config.py",
    ):
        first = find_first(py_paths, mod_rel)
        ov_py = Path(unmod_ov_run) / "python" / mod_rel
        s15_py = (Path(s15_run) / "python" / mod_rel) if s15_run else None
        if ov_py.is_file():
            if not first or not under_root(first, unmod_ov_run):
                raise SystemExit(
                    f"ERROR: unmod overlay PYTHONPATH precedence failed for {mod_rel}: "
                    f"first={first!r}, expected under {unmod_ov_run!r}"
                )
        elif s15_py is not None and s15_py.is_file():
            if not first or not under_root(first, s15_run):
                raise SystemExit(
                    f"ERROR: Stage15 overlay PYTHONPATH precedence failed for {mod_rel}: "
                    f"first={first!r}, expected under {s15_run!r}"
                )
        elif not first or not any(under_root(first, r) for r in allowed_roots):
            raise SystemExit(
                f"ERROR: {build_name} PYTHONPATH resolution failed for {mod_rel}: "
                f"first={first!r}, allowed={allowed_roots!r}"
            )
else:
    for p in ld_paths + py_paths + data_paths + calib_paths:
        if "base_9efc808c" in p:
            raise SystemExit(
                f"ERROR: official_master contamination detected in {build_name} environment: {p!r}"
            )
        if (
            mode == "mc24_mu_merge"
            and unmod_ov_run
            and not same_root(ov_run, unmod_ov_run)
            and under_root(p, unmod_ov_run)
        ):
            raise SystemExit(
                f"ERROR: unmod_overlay_run contamination detected in {build_name} environment: {p!r}"
            )
    allowed_roots = [r for r in (ov_run, s15_run, tier3_run) if r]
    # Every library built inside OVERLAY_RUN MUST resolve first from OVERLAY_RUN;
    # every library built inside STAGE15_OVERLAY_RUN (and not overridden by OVERLAY_RUN)
    # MUST resolve from STAGE15_OVERLAY_RUN rather than TIER3_CALYPSO_RUN;
    # every required library MUST resolve from the allowed Stage16/Stage15/Tier3 chain.
    ov_lib_dir = Path(ov_run) / "lib"
    ov_libs = {p.name for p in ov_lib_dir.glob("*.so")} if ov_lib_dir.is_dir() else set()
    if mode == "mc24_mu_merge":
        if "libTrkAlgorithms.so" not in ov_libs:
            raise SystemExit(
                f"ERROR: Merge overlay {ov_run!r} is missing libTrkAlgorithms.so"
            )
        first_trk = find_first(ld_paths, "libTrkAlgorithms.so")
        if not first_trk or not under_root(first_trk, ov_run):
            raise SystemExit(
                f"ERROR: {build_name} libTrkAlgorithms.so precedence failed: "
                f"first={first_trk!r}, expected under {ov_run!r}"
            )
    s15_lib_dir = (Path(s15_run) / "lib") if s15_run else None
    s15_libs = (
        {p.name for p in s15_lib_dir.glob("*.so")}
        if (s15_lib_dir is not None and s15_lib_dir.is_dir())
        else set()
    )
    for lib in sorted(ov_libs | s15_libs | set(required_libs)):
        first = find_first(ld_paths, lib)
        if lib in ov_libs:
            if not first or not under_root(first, ov_run):
                raise SystemExit(
                    f"ERROR: Stage16 overlay lib precedence failed for {lib}: "
                    f"first={first!r}, expected under {ov_run!r}"
                )
        elif lib in s15_libs:
            if not first or not under_root(first, s15_run):
                raise SystemExit(
                    f"ERROR: Stage15 overlay lib precedence failed for {lib}: "
                    f"first={first!r}, expected under {s15_run!r}"
                )
        else:
            if not first or not any(under_root(first, r) for r in allowed_roots):
                raise SystemExit(
                    f"ERROR: {build_name} lib resolution failed for {lib}: "
                    f"first={first!r}, allowed={allowed_roots!r}"
                )
    for mod_rel in (
        "FaserActsGeometry/ActsGeometryConfig.py",
        "FaserActsKalmanFilter/CKF2Config.py",
    ):
        first = find_first(py_paths, mod_rel)
        ov_py = Path(ov_run) / "python" / mod_rel
        s15_py = (Path(s15_run) / "python" / mod_rel) if s15_run else None
        if ov_py.is_file():
            if not first or not under_root(first, ov_run):
                raise SystemExit(
                    f"ERROR: Stage16 overlay PYTHONPATH precedence failed for {mod_rel}: "
                    f"first={first!r}, expected under {ov_run!r}"
                )
        elif s15_py is not None and s15_py.is_file():
            if not first or not under_root(first, s15_run):
                raise SystemExit(
                    f"ERROR: Stage15 overlay PYTHONPATH precedence failed for {mod_rel}: "
                    f"first={first!r}, expected under {s15_run!r}"
                )
        elif not first or not any(under_root(first, r) for r in allowed_roots):
            raise SystemExit(
                f"ERROR: {build_name} PYTHONPATH resolution failed for {mod_rel}: "
                f"first={first!r}, allowed={allowed_roots!r}"
            )
PY

resolve_overlay_bin() {
    local name="$1"
    for root in "$ACTIVE_OVERLAY_RUN" "$STAGE15_OVERLAY_RUN" "$TIER3_CALYPSO_RUN"; do
        if [[ -n "$root" && -x "${root}/bin/${name}" ]]; then
            echo "${root}/bin/${name}"
            return 0
        fi
    done
    echo "ERROR: Cannot find executable bin/${name} in overlay chain" >&2
    return 1
}

resolve_overlay_data_file() {
    local rel="$1"
    for root in "$ACTIVE_OVERLAY_RUN" "$STAGE15_OVERLAY_RUN" "$TIER3_CALYPSO_RUN"; do
        if [[ -n "$root" && -r "${root}/data/${rel}" ]]; then
            echo "${root}/data/${rel}"
            return 0
        fi
    done
    echo "ERROR: Cannot find readable data/${rel} in overlay chain" >&2
    return 1
}

HAS_GNU_TIME=0
if [[ -x /usr/bin/time ]]; then
    HAS_GNU_TIME=1
fi

run_step() {
    local time_file="$1"
    local log_file="$2"
    shift 2
    if [[ "$TIMEOUT_S" -gt 0 ]]; then
        if [[ "$HAS_GNU_TIME" -eq 1 ]]; then
            /usr/bin/time -v -o "$time_file" timeout --signal=TERM --kill-after=30 "$TIMEOUT_S" "$@" > "$log_file" 2>&1
        else
            timeout --signal=TERM --kill-after=30 "$TIMEOUT_S" "$@" > "$log_file" 2>&1
        fi
    else
        if [[ "$HAS_GNU_TIME" -eq 1 ]]; then
            /usr/bin/time -v -o "$time_file" "$@" > "$log_file" 2>&1
        else
            "$@" > "$log_file" 2>&1
        fi
    fi
}

cd "$SUB_DIR"

# 1) Reconstruction (`faser_reco.py`)
RECO_EXTRA_FLAGS=()
if [[ "$MODE" == "mc24_mu_merge" ]]; then
    if [[ "$BUILD_NAME" == "official_master" ]]; then
        # official_master forced --noIFT in mc24_mu_merge (3st_merge ONLY; avoids BUG-M1)
        RECO_EXTRA_FLAGS+=(--noIFT)
    fi
elif [[ "$USE_NO_IFT" == "1" ]]; then
    RECO_EXTRA_FLAGS+=(--noIFT)
fi

if [[ "$BUILD_NAME" == "official_master" ]]; then
    # LITERAL unmodified base_9efc808c faser_reco.py (NO --cond due to upstream args.config typo)
    RECO_CMD=(
        "${BASE_CALYPSO_RUN}/bin/faser_reco.py"
        "$RDO_ARG"
        --isMC
        --geom "$GEOM"
        --skip "$SUB_SKIP"
        --nevents "$SUB_NEV"
        "${RECO_EXTRA_FLAGS[@]}"
    )
    NTUP_BIN="${BASE_CALYPSO_RUN}/bin/faser_ntuple_maker.py"
    NTUP_EXTRA_ARGS=()
elif [[ "$BUILD_NAME" == "s16_unrot" || "$BUILD_NAME" == "s16_unrot_unmod_merge" ]]; then
    RECO_BIN="$(resolve_overlay_bin faser_reco.py)"
    NTUP_BIN="$(resolve_overlay_bin faser_ntuple_maker.py)"
    EFFECTIVE_UNROT_MAT="$UNROT_MATERIAL_MAP"
    if [[ "$USE_COMPLETE_FASERNU04" == "0" && "$UNROT_MATERIAL_MAP" == "UnrotatedInput" ]]; then
        EFFECTIVE_UNROT_MAT="/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current/acts/material-maps-alma9.json"
        if [[ ! -r "$EFFECTIVE_UNROT_MAT" ]]; then
            echo "ERROR: Missing readable explicit unrotated TI12MC03 material map: ${EFFECTIVE_UNROT_MAT}" >&2
            exit 14
        fi
    fi
    NTUP_EXTRA_ARGS=(--no-geometryRotation --materialMap "$EFFECTIVE_UNROT_MAT")
    RECO_MAT_FLAGS=("${NTUP_EXTRA_ARGS[@]}")
    if [[ "$USE_COMPLETE_FASERNU04" == "0" ]] && \
       grep -Fq "useCompleteFASERNU04MaterialMap" "$RECO_BIN"; then
        RECO_MAT_FLAGS+=(--no-useCompleteFASERNU04MaterialMap --no-useFixed4StMaterialMap)
    fi
    RECO_CMD=(
        "$RECO_BIN"
        "$RDO_ARG"
        --isMC
        --geom "$GEOM"
        --skip "$SUB_SKIP"
        --nevents "$SUB_NEV"
        "${RECO_EXTRA_FLAGS[@]}"
        "${RECO_MAT_FLAGS[@]}"
    )
else
    RECO_BIN="$(resolve_overlay_bin faser_reco.py)"
    NTUP_BIN="$(resolve_overlay_bin faser_ntuple_maker.py)"
    EFFECTIVE_ROT_MAT="$ROT_MATERIAL_MAP"
    if [[ "$USE_COMPLETE_FASERNU04" == "0" && "$ROT_MATERIAL_MAP" == "RotatedInput" ]]; then
        EFFECTIVE_ROT_MAT="$(resolve_overlay_data_file FaserActsGeometry/material-maps-alma9-rotated-rowmajor.json.gz)"
    fi
    NTUP_EXTRA_ARGS=(--geometryRotation --materialMap "$EFFECTIVE_ROT_MAT")
    RECO_MAT_FLAGS=("${NTUP_EXTRA_ARGS[@]}")
    if [[ "$USE_COMPLETE_FASERNU04" == "0" ]] && \
       grep -Fq "useCompleteFASERNU04MaterialMap" "$RECO_BIN"; then
        RECO_MAT_FLAGS+=(--no-useCompleteFASERNU04MaterialMap --no-useFixed4StMaterialMap)
    fi
    RECO_CMD=(
        "$RECO_BIN"
        "$RDO_ARG"
        --isMC
        --geom "$GEOM"
        --skip "$SUB_SKIP"
        --nevents "$SUB_NEV"
        "${RECO_EXTRA_FLAGS[@]}"
        "${RECO_MAT_FLAGS[@]}"
    )
fi

run_step "$SUB_DIR/reco.time" "$SUB_DIR/reco.log" "${RECO_CMD[@]}"

# Mandatory reco log assertions (material map + GeometryRotation + zero contamination,
# tailored cleanly to TI12MC04 vs TI12MC03 and sentinel vs explicit material map paths)
if [[ "$BUILD_NAME" == "official_master" ]]; then
    grep -Fq "material-maps-alma9.json" "$SUB_DIR/reco.log" || {
        echo "ERROR: official_master reco.log missing material-maps-alma9.json" >&2
        exit 11
    }
    if grep -Eq "feat_georotation|exp_stage15|exp_stage16|material-maps-fasernu04" "$SUB_DIR/reco.log"; then
        echo "ERROR: official_master reco.log shows contamination from overlay/fasernu04" >&2
        exit 12
    fi
elif [[ "$BUILD_NAME" == "s16_unrot" || "$BUILD_NAME" == "s16_unrot_unmod_merge" ]]; then
    grep -Fq "GeometryRotation is: false" "$SUB_DIR/reco.log" || {
        echo "ERROR: ${BUILD_NAME} reco.log missing 'GeometryRotation is: false'" >&2
        exit 13
    }
    if [[ "$UNROT_MATERIAL_MAP" == *.json || "$UNROT_MATERIAL_MAP" == *.json.gz ]]; then
        EXP_UNROT_BASE="$(basename "$UNROT_MATERIAL_MAP" .gz)"
        grep -Fq "$EXP_UNROT_BASE" "$SUB_DIR/reco.log" || {
            echo "ERROR: ${BUILD_NAME} reco.log missing expected map '${EXP_UNROT_BASE}'" >&2
            exit 14
        }
    elif [[ "$USE_COMPLETE_FASERNU04" == "1" ]]; then
        grep -Fq "material-maps-fasernu04-complete.json" "$SUB_DIR/reco.log" || {
            echo "ERROR: ${BUILD_NAME} (${GEOM}) reco.log missing material-maps-fasernu04-complete.json" >&2
            exit 14
        }
    else
        grep -Fq "material-maps-alma9.json" "$SUB_DIR/reco.log" || {
            echo "ERROR: ${BUILD_NAME} (${GEOM}) reco.log missing material-maps-alma9.json" >&2
            exit 14
        }
    fi
    if grep -Fq "rotated-rowmajor" "$SUB_DIR/reco.log"; then
        echo "ERROR: ${BUILD_NAME} reco.log unexpectedly mentions rotated-rowmajor" >&2
        exit 15
    fi
else
    grep -Fq "GeometryRotation is: true" "$SUB_DIR/reco.log" || {
        echo "ERROR: ${BUILD_NAME} reco.log missing 'GeometryRotation is: true'" >&2
        exit 16
    }
    if [[ "$ROT_MATERIAL_MAP" == *.json || "$ROT_MATERIAL_MAP" == *.json.gz ]]; then
        EXP_ROT_BASE="$(basename "$ROT_MATERIAL_MAP" .gz)"
        grep -Fq "$EXP_ROT_BASE" "$SUB_DIR/reco.log" || {
            echo "ERROR: ${BUILD_NAME} reco.log missing expected map '${EXP_ROT_BASE}'" >&2
            exit 17
        }
    elif [[ "$USE_COMPLETE_FASERNU04" == "1" ]]; then
        grep -Fq "material-maps-fasernu04-complete-rotated-rowmajor.json" "$SUB_DIR/reco.log" || {
            echo "ERROR: ${BUILD_NAME} (${GEOM}) reco.log missing material-maps-fasernu04-complete-rotated-rowmajor.json" >&2
            exit 17
        }
    else
        grep -Fq "material-maps-alma9-rotated-rowmajor.json" "$SUB_DIR/reco.log" || {
            echo "ERROR: ${BUILD_NAME} (${GEOM}) reco.log missing material-maps-alma9-rotated-rowmajor.json" >&2
            exit 17
        }
    fi
fi

# Locate generated xAOD.root (must be exactly 1 non-empty file)
shopt -s nullglob
XAOD_MATCHES=("$SUB_DIR"/*-xAOD.root)
shopt -u nullglob
if [[ "${#XAOD_MATCHES[@]}" -ne 1 || ! -s "${XAOD_MATCHES[0]}" ]]; then
    echo "ERROR: Expected exactly 1 non-empty *-xAOD.root in ${SUB_DIR}, found ${#XAOD_MATCHES[@]}" >&2
    exit 18
fi
XAOD_FILE="${XAOD_MATCHES[0]}"

# 2) Run official PHYS ntuple collections from the SAME xAOD.
# Delete stale PoolFileCatalog.xml* from faser_reco.py before every faser_ntuple_maker.py
# call (prevents Athena 24 PoolSvc use-after-free crash on MC22 s0008 xAOD; #562 §3.1).
if [[ "$MODE" == "mc24_mu_merge" ]]; then
    rm -f "$SUB_DIR"/PoolFileCatalog.xml*
    run_step "$SUB_DIR/ntup_3st_merge.time" "$SUB_DIR/ntup_3st_merge.log" \
        "$NTUP_BIN" "$XAOD_FILE" --isMC --geom "$GEOM" --CKFTrackType merge \
        --outfile "$SUB_DIR/phys_3st_merge.root" "${NTUP_EXTRA_ARGS[@]}"

    grep -Fq "MergeTracksAlg::finalize()" "$SUB_DIR/ntup_3st_merge.log" || {
        echo "ERROR: ${BUILD_NAME} ntup_3st_merge.log missing 'MergeTracksAlg::finalize()'" >&2
        exit 22
    }

    if [[ "$BUILD_NAME" != "official_master" && "$USE_COMPLETE_FASERNU04" == "0" ]]; then
        if grep -Fq "material-maps-fasernu04-complete" "$SUB_DIR/ntup_3st_merge.log"; then
            echo "ERROR: ${BUILD_NAME} (${GEOM}) ntup_3st_merge.log unexpectedly loaded material-maps-fasernu04-complete" >&2
            exit 20
        fi
    fi

    EXPECTED_COLS=(3st_merge)
    if [[ "$BUILD_NAME" != "official_master" ]]; then
        rm -f "$SUB_DIR"/PoolFileCatalog.xml*
        run_step "$SUB_DIR/ntup_4st_merge.time" "$SUB_DIR/ntup_4st_merge.log" \
            "$NTUP_BIN" "$XAOD_FILE" --isMC --geom "$GEOM" --useIFT --CKFTrackType merge \
            --outfile "$SUB_DIR/phys_4st_merge.root" "${NTUP_EXTRA_ARGS[@]}"

        grep -Fq "MergeTracksAlg::finalize()" "$SUB_DIR/ntup_4st_merge.log" || {
            echo "ERROR: ${BUILD_NAME} ntup_4st_merge.log missing 'MergeTracksAlg::finalize()'" >&2
            exit 23
        }
        EXPECTED_COLS+=(4st_merge)
    fi
else
    rm -f "$SUB_DIR"/PoolFileCatalog.xml*
    run_step "$SUB_DIR/ntup_3st_bwd.time" "$SUB_DIR/ntup_3st_bwd.log" \
        "$NTUP_BIN" "$XAOD_FILE" --isMC --geom "$GEOM" --CKFTrackType backward \
        --outfile "$SUB_DIR/phys_3st_bwd.root" "${NTUP_EXTRA_ARGS[@]}"

    if [[ "$BUILD_NAME" != "official_master" && "$USE_COMPLETE_FASERNU04" == "0" ]]; then
        if grep -Fq "material-maps-fasernu04-complete" "$SUB_DIR/ntup_3st_bwd.log"; then
            echo "ERROR: ${BUILD_NAME} (${GEOM}) ntup_3st_bwd.log unexpectedly loaded material-maps-fasernu04-complete" >&2
            exit 20
        fi
    fi

    rm -f "$SUB_DIR"/PoolFileCatalog.xml*
    run_step "$SUB_DIR/ntup_3st_fwd.time" "$SUB_DIR/ntup_3st_fwd.log" \
        "$NTUP_BIN" "$XAOD_FILE" --isMC --geom "$GEOM" --CKFTrackType forward \
        --outfile "$SUB_DIR/phys_3st_fwd.root" "${NTUP_EXTRA_ARGS[@]}"

    EXPECTED_COLS=(3st_bwd 3st_fwd)
    if [[ "$MODE" == "mc24_mu_refresh" ]]; then
        rm -f "$SUB_DIR"/PoolFileCatalog.xml*
        run_step "$SUB_DIR/ntup_4st_bwd.time" "$SUB_DIR/ntup_4st_bwd.log" \
            "$NTUP_BIN" "$XAOD_FILE" --isMC --geom "$GEOM" --useIFT --CKFTrackType backward \
            --outfile "$SUB_DIR/phys_4st_bwd.root" "${NTUP_EXTRA_ARGS[@]}"

        rm -f "$SUB_DIR"/PoolFileCatalog.xml*
        run_step "$SUB_DIR/ntup_4st_fwd.time" "$SUB_DIR/ntup_4st_fwd.log" \
            "$NTUP_BIN" "$XAOD_FILE" --isMC --geom "$GEOM" --useIFT --CKFTrackType forward \
            --outfile "$SUB_DIR/phys_4st_fwd.root" "${NTUP_EXTRA_ARGS[@]}"
        EXPECTED_COLS+=(4st_bwd 4st_fwd)
    fi
fi

# 3) Immediately delete scratch xAOD.root and verify all tiny PHYS outputs
rm -f "$XAOD_FILE" "$SUB_DIR"/PoolFileCatalog.xml*
rm -rf "$SUB_DIR/tmp" "$ENV_DIR"

for col in "${EXPECTED_COLS[@]}"; do
    if [[ ! -s "$SUB_DIR/phys_${col}.root" ]]; then
        echo "ERROR: Missing or empty PHYS output: ${SUB_DIR}/phys_${col}.root" >&2
        exit 19
    fi
done
SUBEOF
chmod +x "$SUBTASK_SCRIPT"

# ---------------------------------------------------------------------------
# Step 3: Dynamic Longest-First Subtask Scheduler Across N_CPUS (4) Cores
# ---------------------------------------------------------------------------
SUBCHUNK_MANIFEST="$WORK_TMP/subchunk_manifest.json"
python3 - \
    "$SUBTASK_SCRIPT" "$WORK_TMP" "$OUTPUT_DIR" "$SUBCHUNK_MANIFEST" \
    "$MODE" "$GEOM" "$BUILDS_CSV" "$USE_NO_IFT" \
    "$ROT_MATERIAL_MAP" "$UNROT_MATERIAL_MAP" "$USE_COMPLETE_FASERNU04" \
    "$SKIP_EVENTS" "$N_EVENTS" "$N_SUBCHUNKS" "$CPUS" \
    "$RDO_ARG" "$BASE_CALYPSO_RUN" "$TIER3_CALYPSO_RUN" "$STAGE15_OVERLAY_RUN" "$OVERLAY_RUN" \
    "$ASETUP_FASER" "$TIMEOUT_S" "$UNMOD_OVERLAY_RUN" <<'PY'
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

(
    subtask_script,
    work_tmp_s,
    out_dir_s,
    manifest_path_s,
    mode,
    geom,
    builds_csv,
    use_no_ift_s,
    rot_mat_map,
    unrot_mat_map,
    use_complete_s,
    skip_s,
    nev_s,
    nsub_s,
    cpus_s,
    rdo_arg,
    base_run,
    tier3_run,
    s15_run,
    ov_run,
    asetup_faser,
    timeout_s,
    unmod_ov_run,
) = sys.argv[1:]

work_tmp = Path(work_tmp_s)
out_dir = Path(out_dir_s)
skip_total = int(skip_s)
n_events = int(nev_s)
n_subchunks = int(nsub_s)
n_cpus = max(1, int(cpus_s))
builds = [b.strip() for b in builds_csv.split(",") if b.strip()]

# Partition [skip_total, skip_total + n_events) into n_subchunks contiguous chunks
base_chunk = n_events // n_subchunks
rem = n_events % n_subchunks
chunks = []
cur_skip = skip_total
for c in range(n_subchunks):
    c_nev = base_chunk + (1 if c < rem else 0)
    if c_nev <= 0:
        raise SystemExit(f"ERROR: n_subchunks={n_subchunks} exceeds n_events={n_events}")
    chunks.append((c, cur_skip, c_nev))
    cur_skip += c_nev
assert cur_skip == skip_total + n_events

# Longest-first queue order (mode-aware so heaviest waves run first)
if mode == "mc24_mu_merge":
    ordered_candidates = (
        "s16_unrot",
        "s16_rot",
        "s16_unrot_unmod_merge",
        "s16_rot_unmod_merge",
        "official_master",
    )
else:
    ordered_candidates = ("official_master", "s16_unrot", "s16_rot")

priority_order = [b for b in ordered_candidates if b in builds]
for b in builds:
    if b not in priority_order:
        priority_order.append(b)

queue = []
for build_name in priority_order:
    for c, c_skip, c_nev in chunks:
        queue.append({
            "subtask_id": f"c{c}_{build_name}",
            "chunk_idx": c,
            "build_name": build_name,
            "skip": c_skip,
            "n_events": c_nev,
        })

def step_names_for(run_mode: str, build_name: str):
    if run_mode == "mc24_mu_refresh":
        return ("reco", "ntup_3st_bwd", "ntup_3st_fwd", "ntup_4st_bwd", "ntup_4st_fwd")
    if run_mode == "mc24_mu_merge":
        if build_name == "official_master":
            return ("reco", "ntup_3st_merge")
        return ("reco", "ntup_3st_merge", "ntup_4st_merge")
    return ("reco", "ntup_3st_bwd", "ntup_3st_fwd")

def parse_gnu_time(path: Path):
    user_s = 0.0
    sys_s = 0.0
    rss_kb = 0
    if not path.is_file():
        return user_s, sys_s, rss_kb
    txt = path.read_text(errors="replace")
    m_u = re.search(r"User time \(seconds\):\s*([0-9.]+)", txt)
    m_s = re.search(r"System time \(seconds\):\s*([0-9.]+)", txt)
    m_r = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", txt)
    if m_u:
        user_s = float(m_u.group(1))
    if m_s:
        sys_s = float(m_s.group(1))
    if m_r:
        rss_kb = int(m_r.group(1))
    return user_s, sys_s, rss_kb

active = []
results = []
pending = list(queue)
pool_t0 = time.monotonic()

def launch(item):
    sub_id = item["subtask_id"]
    log_p = work_tmp / f"subtask_{sub_id}.log"
    fh = open(log_p, "w", encoding="utf-8")
    cmd = [
        subtask_script,
        str(item["chunk_idx"]),
        item["build_name"],
        str(item["skip"]),
        str(item["n_events"]),
        rdo_arg,
        str(work_tmp),
        mode,
        geom,
        use_no_ift_s,
        rot_mat_map,
        unrot_mat_map,
        use_complete_s,
        base_run,
        tier3_run,
        s15_run,
        ov_run,
        asetup_faser,
        timeout_s,
        unmod_ov_run,
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    except Exception:
        fh.close()
        raise
    print(
        f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}] Launched {sub_id} "
        f"(skip={item['skip']}, nev={item['n_events']}, pid={proc.pid})",
        flush=True,
    )
    return {
        "item": item,
        "proc": proc,
        "fh": fh,
        "log_path": log_p,
        "t0": time.monotonic(),
    }

failed = None
try:
    while pending or active:
        while pending and len(active) < n_cpus:
            active.append(launch(pending.pop(0)))

        next_active = []
        finished_slots = []
        progressed = False
        for slot in active:
            rc = slot["proc"].poll()
            if rc is None:
                next_active.append(slot)
            else:
                progressed = True
                finished_slots.append((slot, rc))

        for slot, rc in finished_slots:
            slot["fh"].close()
            wall_s = time.monotonic() - slot["t0"]
            item = slot["item"]
            sub_id = item["subtask_id"]
            sub_dir = work_tmp / f"sub_{sub_id}"

            if rc != 0:
                if failed is None:
                    failed = (sub_id, rc, slot["log_path"], sub_dir)
                continue

            if failed is not None:
                continue

            tot_u, tot_s, peak_rss_kb = 0.0, 0.0, 0
            step_times = {}
            for step in step_names_for(mode, item["build_name"]):
                u, s, rkb = parse_gnu_time(sub_dir / f"{step}.time")
                tot_u += u
                tot_s += s
                peak_rss_kb = max(peak_rss_kb, rkb)
                step_times[step] = {
                    "user_s": round(u, 3),
                    "sys_s": round(s, 3),
                    "max_rss_mb": round(rkb / 1024.0, 2),
                }

            results.append({
                "subtask_id": sub_id,
                "chunk_idx": item["chunk_idx"],
                "build_name": item["build_name"],
                "skip": item["skip"],
                "n_events": item["n_events"],
                "wall_s": round(wall_s, 3),
                "user_s": round(tot_u, 3),
                "sys_s": round(tot_s, 3),
                "cpu_s": round(tot_u + tot_s, 3),
                "max_rss_kb": peak_rss_kb,
                "max_rss_mb": round(peak_rss_kb / 1024.0, 2),
                "steps": step_times,
            })
            print(
                f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}] Completed {sub_id} "
                f"wall={wall_s:.1f}s cpu={tot_u + tot_s:.1f}s rss={peak_rss_kb/1024.0:.0f}MB",
                flush=True,
            )

        active = next_active
        if failed is not None:
            for slot in active:
                try:
                    os.killpg(slot["proc"].pid, signal.SIGTERM)
                except OSError:
                    pass
            deadline = time.monotonic() + 5.0
            for slot in active:
                remaining = max(0.0, deadline - time.monotonic())
                try:
                    slot["proc"].wait(timeout=remaining)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(slot["proc"].pid, signal.SIGKILL)
                    except OSError:
                        pass
            for slot in active:
                try:
                    slot["proc"].wait(timeout=5.0)
                except Exception:
                    try:
                        os.killpg(slot["proc"].pid, signal.SIGKILL)
                    except OSError:
                        pass
            sub_id, failed_rc, log_p, sub_dir = failed
            for src_name, dst_name in [
                (log_p, out_dir / f"failed_{sub_id}.log"),
                (sub_dir / "reco.log", out_dir / f"failed_{sub_id}_reco.log"),
                (sub_dir / "env.log", out_dir / f"failed_{sub_id}_env.log"),
                (sub_dir / "ntup_3st_merge.log", out_dir / f"failed_{sub_id}_ntup_3st_merge.log"),
                (sub_dir / "ntup_4st_merge.log", out_dir / f"failed_{sub_id}_ntup_4st_merge.log"),
            ]:
                if src_name.is_file():
                    shutil.copy2(src_name, dst_name)
            sys.stderr.write(f"ERROR: Subtask {sub_id} failed with rc={failed_rc}\n")
            if log_p.is_file():
                tail_lines = log_p.read_text(errors="replace").splitlines()[-40:]
                sys.stderr.write("\n".join(tail_lines) + "\n")
            if (sub_dir / "reco.log").is_file():
                tail_lines = (sub_dir / "reco.log").read_text(errors="replace").splitlines()[-40:]
                sys.stderr.write("--- reco.log tail ---\n" + "\n".join(tail_lines) + "\n")
            raise SystemExit((128 - failed_rc) if failed_rc < 0 else failed_rc)

        if not progressed:
            time.sleep(0.5)
finally:
    for slot in active:
        try:
            if slot["proc"].poll() is None:
                os.killpg(slot["proc"].pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            slot["fh"].close()
        except Exception:
            pass

pool_wall_s = time.monotonic() - pool_t0
pool_user_s = sum(r["user_s"] for r in results)
pool_sys_s = sum(r["sys_s"] for r in results)
pool_cpu_s = sum(r["cpu_s"] for r in results)
pool_max_rss_kb = max((r["max_rss_kb"] for r in results), default=0)

manifest = {
    "mode": mode,
    "geom": geom,
    "builds": priority_order,
    "n_subchunks": n_subchunks,
    "n_cpus": n_cpus,
    "n_subtasks": len(results),
    "pool_wall_s": round(pool_wall_s, 3),
    "pool_user_s": round(pool_user_s, 3),
    "pool_sys_s": round(pool_sys_s, 3),
    "pool_cpu_s": round(pool_cpu_s, 3),
    "pool_cpu_efficiency_pct": round(100.0 * pool_cpu_s / max(pool_wall_s * n_cpus, 1e-6), 2),
    "pool_max_rss_kb": pool_max_rss_kb,
    "pool_max_rss_mb": round(pool_max_rss_kb / 1024.0, 2),
    "subtasks": results,
}
Path(manifest_path_s).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(
    f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}] All {len(results)} subtasks finished: "
    f"pool_wall={pool_wall_s:.1f}s pool_cpu={pool_cpu_s:.1f}s "
    f"eff={manifest['pool_cpu_efficiency_pct']:.1f}% max_rss={manifest['pool_max_rss_mb']:.0f}MB",
    flush=True,
)
PY

# ---------------------------------------------------------------------------
# Step 4: Delete Staged Local RDO BEFORE Running Compiled C++17 Reducer
# ---------------------------------------------------------------------------
rm -f "$LOCAL_RDO"

LOCAL_COMPACT="$WORK_TMP/${COMPACT_FILENAME}"
LOCAL_SUMMARY="$WORK_TMP/summary.json"
REDUCE_TIME_FILE="$WORK_TMP/reduce.time"
REDUCE_LOG="$WORK_TMP/reduce.log"

echo "[$(date -u +%FT%TZ)] Running C++17 reducer (${REDUCE_BIN} --mode ${MODE} --builds ${BUILDS_CSV}) under LCG_107..."
(
    unset LD_LIBRARY_PATH PYTHONPATH CMAKE_PREFIX_PATH || true
    set --
    set +eu
    # shellcheck disable=SC1090
    source "$LCG_SETUP"
    set -eu
    REDUCE_CMD=(
        "$REDUCE_BIN"
        --mode "$MODE"
        --builds "$BUILDS_CSV"
        --dataset-id "$DATASET_ID"
        --file-id "$FILE_ID"
        --skip "$SKIP_EVENTS"
        --n-events "$N_EVENTS"
        --n-subchunks "$N_SUBCHUNKS"
        --work-dir "$WORK_TMP"
        --out-root "$LOCAL_COMPACT"
        --out-json "$LOCAL_SUMMARY"
        --subchunk-manifest "$SUBCHUNK_MANIFEST"
    )
    if [[ -x /usr/bin/time ]]; then
        /usr/bin/time -v -o "$REDUCE_TIME_FILE" "${REDUCE_CMD[@]}" > "$REDUCE_LOG" 2>&1
    else
        "${REDUCE_CMD[@]}" > "$REDUCE_LOG" 2>&1
    fi
) || {
    RC=$?
    echo "ERROR: stage16_official_reduce failed rc=${RC}" >&2
    cp -f "$REDUCE_LOG" "${OUTPUT_DIR}/failed_reduce.log" 2>/dev/null || true
    tail -n 40 "$REDUCE_LOG" >&2 || true
    exit "$RC"
}

if [[ ! -s "$LOCAL_COMPACT" || ! -s "$LOCAL_SUMMARY" ]]; then
    echo "ERROR: Missing or empty reducer output in ${WORK_TMP}" >&2
    exit 21
fi

# Enrich summary.json with overall job CPU utilization, walltime, peak RSS, host, and config telemetry
JOB_T1=$(python3 -c "import time; print(f'{time.monotonic():.6f}')")
python3 - \
    "$LOCAL_SUMMARY" "$SUBCHUNK_MANIFEST" "$REDUCE_TIME_FILE" \
    "$TASK_ID" "$BATCH_ID" "$MODE" "$GEOM" "$USE_NO_IFT" \
    "$ROT_MATERIAL_MAP" "$UNROT_MATERIAL_MAP" "$OVERLAY_RUN" "$UNMOD_OVERLAY_RUN" \
    "$WORKER_HOST" "$CPUS" \
    "$JOB_T0" "$JOB_T1" "$RDO_STAGE_MODE" "$RDO_STAGE_WALL_S" "$RDO_STAGE_BYTES" \
    "$INPUT_FILE" <<'PY'
import datetime
import json
import os
import re
import sys
from pathlib import Path

(
    summary_s,
    manifest_s,
    rtime_s,
    task_id,
    batch_id,
    mode,
    geom,
    use_no_ift_s,
    rot_mat_map,
    unrot_mat_map,
    overlay_run,
    unmod_overlay_run,
    host,
    cpus_s,
    t0_s,
    t1_s,
    stage_mode,
    stage_wall_s,
    stage_bytes_s,
    input_file,
) = sys.argv[1:]

summary_p = Path(summary_s)
s = json.loads(summary_p.read_text(encoding="utf-8"))
m = json.loads(Path(manifest_s).read_text(encoding="utf-8"))

red_u = 0.0
red_s = 0.0
red_rss_kb = 0
rtime_p = Path(rtime_s)
if rtime_p.is_file():
    txt = rtime_p.read_text(errors="replace")
    mu = re.search(r"User time \(seconds\):\s*([0-9.]+)", txt)
    ms = re.search(r"System time \(seconds\):\s*([0-9.]+)", txt)
    mr = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", txt)
    if mu:
        red_u = float(mu.group(1))
    if ms:
        red_s = float(ms.group(1))
    if mr:
        red_rss_kb = int(mr.group(1))

n_cpus = max(1, int(cpus_s))
wall_s = max(1e-6, float(t1_s) - float(t0_s))
cpu_user_s = float(m.get("pool_user_s", 0.0)) + red_u
cpu_sys_s = float(m.get("pool_sys_s", 0.0)) + red_s
total_cpu_s = float(m.get("pool_cpu_s", 0.0)) + red_u + red_s
max_rss_kb = max(int(m.get("pool_max_rss_kb", 0)), red_rss_kb)
cpu_eff_pct = 100.0 * total_cpu_s / (wall_s * n_cpus)

s["task_id"] = task_id
s["batch_id"] = batch_id
s["mode"] = mode
s["geom"] = geom
s["use_no_ift"] = bool(int(use_no_ift_s))
s["rot_material_map"] = rot_mat_map
s["unrot_material_map"] = unrot_mat_map
s["overlay_run"] = overlay_run
if unmod_overlay_run:
    s["unmod_overlay_run"] = unmod_overlay_run
s["input_file"] = input_file
s["worker_host"] = host
s["completed_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
s["n_cpus"] = n_cpus
s["wall_s"] = round(wall_s, 3)
s["cpu_user_s"] = round(cpu_user_s, 3)
s["cpu_sys_s"] = round(cpu_sys_s, 3)
s["cpu_total_s"] = round(total_cpu_s, 3)
s["total_cpu_s"] = round(total_cpu_s, 3)
s["cpu_efficiency_pct"] = round(cpu_eff_pct, 2)
s["max_rss_kb"] = max_rss_kb
s["max_rss_mb"] = round(max_rss_kb / 1024.0, 2)
s["rdo_stage_mode"] = stage_mode
s["rdo_stage_wall_s"] = round(float(stage_wall_s), 3)
s["rdo_stage_bytes"] = int(stage_bytes_s)
s["reduce_metrics"] = {
    "user_s": round(red_u, 3),
    "sys_s": round(red_s, 3),
    "cpu_s": round(red_u + red_s, 3),
    "max_rss_kb": red_rss_kb,
    "max_rss_mb": round(red_rss_kb / 1024.0, 2),
}

tmp_p = summary_p.with_name(f".{summary_p.name}.tmp.{os.getpid()}")
tmp_p.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
os.replace(tmp_p, summary_p)
print(
    f"Summary enriched: wall_s={s['wall_s']} total_cpu_s={s['total_cpu_s']} "
    f"cpu_efficiency_pct={s['cpu_efficiency_pct']}% max_rss_mb={s['max_rss_mb']}",
    flush=True,
)
PY

# ---------------------------------------------------------------------------
# Step 5: Atomic Publish to EOS (compact ROOT FIRST, summary.json LAST)
# ---------------------------------------------------------------------------
publish_file_atomic() {
    local src="$1"
    local dst="$2"
    local dst_dir dst_base tmp_dst attempt
    dst_dir="$(dirname "$dst")"
    dst_base="$(basename "$dst")"
    mkdir -p "$dst_dir"
    tmp_dst="${dst_dir}/.${dst_base}.tmp.$$"
    for attempt in 1 2 3; do
        rm -f "$tmp_dst"
        if cp -f "$src" "$tmp_dst" && [[ -s "$tmp_dst" ]] && mv -f "$tmp_dst" "$dst"; then
            return 0
        fi
        echo "[WARN] publish_file_atomic retry ${attempt}/3 failed for ${src} -> ${dst}" >&2
        sleep 1
    done
    rm -f "$tmp_dst"
    echo "[ERROR] Failed atomic publish ${src} -> ${dst}" >&2
    return 1
}

publish_file_atomic "$LOCAL_COMPACT" "$COMPACT_ROOT"
publish_file_atomic "$LOCAL_SUMMARY" "$SUMMARY_JSON"

echo "[$(date -u +%FT%TZ)] Done ${TASK_ID} (${BATCH_ID}) -> ${OUTPUT_DIR}"
