#!/usr/bin/env bash
set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
ARG_CALYPSO_OVERLAY_RUN="${3:-}"
ENV_CALYPSO_OVERLAY_RUN="${CALYPSO_OVERLAY_RUN:-}"
ENV_REQUIRE_CALYPSO_OVERLAY="${REQUIRE_CALYPSO_OVERLAY:-}"

export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 CCACHE_DISABLE=1

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-$PWD}/work_sazhang_val_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/env_setup" "$WORK_ROOT/run"
cleanup() {
    rm -rf "$WORK_ROOT"
}
trap cleanup EXIT

TASK_ENV_FILE="$WORK_ROOT/task_env.sh"
python3 - "$TASKS_JSON" "$TASK_INDEX" "$TASK_ENV_FILE" <<'PY'
import json, shlex, sys
tasks = json.loads(open(sys.argv[1]).read())
t = tasks[int(sys.argv[2])]
lines = []
def add(k, v):
    lines.append(f"{k}={shlex.quote(str(v))}")
for k, envk in [
    ("task_id", "TASK_ID"),
    ("task_kind", "TASK_KIND"),
    ("dataset_id", "DATASET_ID"),
    ("file_id", "FILE_ID"),
    ("input_file", "INPUT_FILE"),
    ("output_dir", "OUT_DIR"),
    ("calypso_run", "CALYPSO_RUN"),
    ("calypso_overlay_run", "CALYPSO_OVERLAY_RUN"),
    ("require_calypso_overlay", "REQUIRE_CALYPSO_OVERLAY"),
    ("calypso_git_sha", "CALYPSO_GIT_SHA"),
    ("runner_script", "RUNNER_SCRIPT"),
    ("reduce_bin", "REDUCE_BIN"),
    ("acts_to_faser_bin", "ACTS_TO_FASER_BIN"),
    ("geom", "GEOM"),
    ("cond_tag", "COND_TAG"),
    ("skip_events", "SKIP_EVENTS"),
    ("nevents", "NEVENTS"),
    ("write_states", "WRITE_STATES"),
    ("is_mc", "IS_MC"),
    ("pos_bin", "POS_BIN"),
    ("neg_bin", "NEG_BIN"),
    ("geometry_rotation", "GEOMETRY_ROTATION"),
    ("timeout_s", "TIMEOUT_S"),
]:
    v = t.get(k, "")
    if v is None:
        v = ""
    elif isinstance(v, bool):
        v = "1" if v else "0"
    add(envk, v)
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
source "$TASK_ENV_FILE"

if [[ -n "$ARG_CALYPSO_OVERLAY_RUN" ]]; then
    CALYPSO_OVERLAY_RUN="$ARG_CALYPSO_OVERLAY_RUN"
elif [[ -z "${CALYPSO_OVERLAY_RUN:-}" && -n "$ENV_CALYPSO_OVERLAY_RUN" ]]; then
    CALYPSO_OVERLAY_RUN="$ENV_CALYPSO_OVERLAY_RUN"
fi
if [[ -z "${REQUIRE_CALYPSO_OVERLAY:-}" ]]; then
    if [[ -n "$ENV_REQUIRE_CALYPSO_OVERLAY" ]]; then
        REQUIRE_CALYPSO_OVERLAY="$ENV_REQUIRE_CALYPSO_OVERLAY"
    elif [[ -n "${CALYPSO_OVERLAY_RUN:-}" ]]; then
        REQUIRE_CALYPSO_OVERLAY="1"
    else
        REQUIRE_CALYPSO_OVERLAY="0"
    fi
fi

mkdir -p "$OUT_DIR"
SUMMARY_JSON="${OUT_DIR}/summary.json"

# Idempotent completion check
if [[ -s "$SUMMARY_JSON" ]]; then
    ALREADY_OK=$(python3 - "$TASKS_JSON" "$TASK_INDEX" "$SUMMARY_JSON" <<'PY'
import json, sys
from pathlib import Path
t = json.loads(open(sys.argv[1]).read())[int(sys.argv[2])]
try:
    s = json.loads(Path(sys.argv[3]).read_text())
    ok = (s.get("status") == "ok") and all(Path(p).is_file() and Path(p).stat().st_size > 0 for p in t.get("expected_outputs", []))
    print("yes" if ok else "no")
except Exception:
    print("no")
PY
)
    if [[ "$ALREADY_OK" == "yes" ]]; then
        echo "[$(date -u +%FT%TZ)] Task ${TASK_ID} already complete; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] Start ${TASK_ID} kind=${TASK_KIND} host=$(hostname -f)"

# Stage small inputs (<= 2.2 GB) into local scratch; stream larger files
INPUT_BYTES=$(stat -c%s "$INPUT_FILE" 2>/dev/null || echo 0)
STAGE_MODE="stream"
INPUT_ARG="$INPUT_FILE"
if [[ "$INPUT_BYTES" -gt 0 && "$INPUT_BYTES" -le 2362232012 ]]; then
    LOCAL_IN="${WORK_ROOT}/input_$(basename "$INPUT_FILE")"
    if cp -f "$INPUT_FILE" "$LOCAL_IN" && [[ -s "$LOCAL_IN" ]]; then
        INPUT_ARG="$LOCAL_IN"
        STAGE_MODE="local_cp"
    else
        rm -f "$LOCAL_IN"
        INPUT_ARG="root://eospublic.cern.ch/${INPUT_FILE}"
        STAGE_MODE="xrootd_fallback"
    fi
elif [[ ! -r "$INPUT_FILE" ]]; then
    INPUT_ARG="root://eospublic.cern.ch/${INPUT_FILE}"
    STAGE_MODE="xrootd_stream"
fi

if [[ -n "${CALYPSO_OVERLAY_RUN:-}" && ! -r "${CALYPSO_OVERLAY_RUN}/setup.sh" ]]; then
    echo "ERROR: Missing or unreadable CALYPSO_OVERLAY_RUN setup.sh: ${CALYPSO_OVERLAY_RUN}/setup.sh" >&2
    exit 3
fi

# Clear positional arguments BEFORE sourcing Athena / Calypso setup scripts
set --
# Source Athena 24.0.41 (with FASER asetup.faser DBRelease!) + base Tier-3 install (+ optional Stage 14 overlay)
set +eu
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
cd "$WORK_ROOT/env_setup"
source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$WORK_ROOT/env.log" 2>&1
ENV_RC=$?
if [[ $ENV_RC -eq 0 ]]; then
    ASETUP_FASER="/eos/home-x/xcheng/FASER/calypso/asetup.faser"
    if [[ -f "$ASETUP_FASER" ]]; then
        source "${AtlasSetup}/scripts/asetup.sh" --input="$ASETUP_FASER" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
    else
        export ATLAS_POOLCOND_PATH=/cvmfs/faser.cern.ch/repo/sw/database/DBRelease/current
        source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
    fi
    ENV_RC=$?
fi
if [[ $ENV_RC -eq 0 ]]; then
    source "${CALYPSO_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
if [[ $ENV_RC -eq 0 && -n "${CALYPSO_OVERLAY_RUN:-}" ]]; then
    source "${CALYPSO_OVERLAY_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
set -eu

if [[ $ENV_RC -ne 0 ]]; then
    echo "ERROR: env setup failed rc=${ENV_RC}" >&2
    cp -f "$WORK_ROOT/env.log" "${OUT_DIR}/failed_env.log" 2>/dev/null || true
    exit "$ENV_RC"
fi

if [[ -n "${CALYPSO_OVERLAY_RUN:-}" ]]; then
    export CALYPSO_OVERLAY_RUN
    export REQUIRE_CALYPSO_OVERLAY
    python3 - "$CALYPSO_OVERLAY_RUN" <<'PY'
import os
import sys
from pathlib import Path

ov_raw = sys.argv[1].rstrip("/")
ov_real = os.path.realpath(ov_raw).rstrip("/")
ld_paths = [p for p in os.environ.get("LD_LIBRARY_PATH", "").split(":") if p]
py_paths = [p for p in os.environ.get("PYTHONPATH", "").split(":") if p]

def under_overlay(path_s: str) -> bool:
    rp = os.path.realpath(path_s)
    return path_s.startswith(ov_raw + "/") or rp.startswith(ov_real + "/")

def find_first(search_dirs, rel_name: str) -> str:
    for d in search_dirs:
        cand = Path(d) / rel_name
        if cand.is_file():
            return str(cand)
    return ""

for lib in (
    "libFaserActsGeometry.so",
    "libFaserActsGeometryLib.so",
    "libFaserActsKalmanFilter.so",
    "libNtupleDumper.so",
):
    first = find_first(ld_paths, lib)
    if not first or not under_overlay(first):
        raise SystemExit(
            f"ERROR: Overlay library precedence check failed for {lib}: "
            f"first match={first!r}, expected under {ov_raw!r}"
        )

for mod_rel in (
    "FaserActsGeometry/ActsGeometryConfig.py",
    "FaserActsKalmanFilter/CKF2Config.py",
):
    first = find_first(py_paths, mod_rel)
    if not first or not under_overlay(first):
        raise SystemExit(
            f"ERROR: Overlay PYTHONPATH precedence check failed for {mod_rel}: "
            f"first match={first!r}, expected under {ov_raw!r}"
        )
PY
fi

export FASER_CALYPSO_GIT_SHA="$CALYPSO_GIT_SHA"

CMD=(python3 "$RUNNER_SCRIPT")
if [[ "$TASK_KIND" == "mc" ]]; then
    CMD+=(
        mc "$INPUT_ARG"
        --task-id "$TASK_ID"
        --dataset-id "$DATASET_ID"
        --file-id "$FILE_ID"
        --output-dir "$OUT_DIR"
        --reduce-bin "$REDUCE_BIN"
        --geom "$GEOM"
        --cond "$COND_TAG"
        --skip "$SKIP_EVENTS"
        --nevents "$NEVENTS"
        --write-states "$WRITE_STATES"
        --calypso-git-sha "$CALYPSO_GIT_SHA"
    )
elif [[ "$TASK_KIND" == "overlay" ]]; then
    CMD+=(
        overlay "$INPUT_ARG"
        --task-id "$TASK_ID"
        --dataset-id "$DATASET_ID"
        --pos-bin "$POS_BIN"
        --neg-bin "$NEG_BIN"
        --output-dir "$OUT_DIR"
        --acts-to-faser-bin "$ACTS_TO_FASER_BIN"
        --geom "$GEOM"
        --cond "$COND_TAG"
        --nevents "$NEVENTS"
        --calypso-git-sha "$CALYPSO_GIT_SHA"
    )
    if [[ "$IS_MC" == "1" ]]; then
        CMD+=(--isMC)
    fi
elif [[ "$TASK_KIND" == "realdata" ]]; then
    CMD+=(
        realdata "$INPUT_ARG"
        --task-id "$TASK_ID"
        --dataset-id "$DATASET_ID"
        --output-dir "$OUT_DIR"
        --geom "$GEOM"
        --cond "$COND_TAG"
        --geometry-rotation "$GEOMETRY_ROTATION"
        --nevents "$NEVENTS"
        --calypso-git-sha "$CALYPSO_GIT_SHA"
    )
else
    echo "ERROR: unknown TASK_KIND=${TASK_KIND}" >&2
    exit 2
fi

T0=$(date +%s)
set +e
if [[ -n "${TIMEOUT_S:-}" && "${TIMEOUT_S}" -gt 0 ]]; then
    ( cd "$WORK_ROOT/run" && /usr/bin/time -v -o "$WORK_ROOT/run.time" timeout --signal=TERM --kill-after=30 "${TIMEOUT_S}" "${CMD[@]}" > "$WORK_ROOT/runner.log" 2>&1 )
else
    ( cd "$WORK_ROOT/run" && /usr/bin/time -v -o "$WORK_ROOT/run.time" "${CMD[@]}" > "$WORK_ROOT/runner.log" 2>&1 )
fi
RC=$?
set -e
T1=$(date +%s)
WALL=$((T1 - T0))

if [[ $RC -ne 0 ]]; then
    echo "FAILED ${TASK_ID} rc=${RC} wall=${WALL}s stage=${STAGE_MODE}" >&2
    cp -f "$WORK_ROOT/runner.log" "${OUT_DIR}/failed_runner.log" 2>/dev/null || true
    cp -f "$WORK_ROOT/run.time" "${OUT_DIR}/failed_run.time" 2>/dev/null || true
    tail -n 30 "$WORK_ROOT/runner.log" >&2 || true
    exit "$RC"
fi

# Verify all expected outputs exist and are non-empty
VERIFY_OK=$(python3 - "$TASKS_JSON" "$TASK_INDEX" "$WORK_ROOT/run.time" "$SUMMARY_JSON" <<'PY'
import json, re, sys
from pathlib import Path
t = json.loads(open(sys.argv[1]).read())[int(sys.argv[2])]
time_p = Path(sys.argv[3])
sum_p = Path(sys.argv[4])
missing = [p for p in t.get("expected_outputs", []) if not (Path(p).is_file() and Path(p).stat().st_size > 0)]
if missing:
    print("MISSING:" + ",".join(missing))
    sys.exit(0)
if sum_p.is_file() and time_p.is_file():
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", time_p.read_text(errors="replace"))
    if m:
        s = json.loads(sum_p.read_text())
        s["peak_rss_kb"] = int(m.group(1))
        tmp = sum_p.with_name(sum_p.name + ".tmp")
        tmp.write_text(json.dumps(s, indent=2) + "\n")
        tmp.replace(sum_p)
print("OK")
PY
)

if [[ "$VERIFY_OK" != "OK" ]]; then
    echo "FAILED ${TASK_ID}: ${VERIFY_OK}" >&2
    cp -f "$WORK_ROOT/runner.log" "${OUT_DIR}/failed_runner.log" 2>/dev/null || true
    exit 1
fi

echo "[$(date -u +%FT%TZ)] Done ${TASK_ID} wall=${WALL}s stage=${STAGE_MODE}"
