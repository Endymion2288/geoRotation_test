#!/usr/bin/env bash
set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"

export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 CCACHE_DISABLE=1

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-$PWD}/work_s11_b3_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/env_setup" "$WORK_ROOT/reco" "$WORK_ROOT/reduce"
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
add("TASK_ID", t["task_id"])
add("DATASET_ID", t["dataset_id"])
add("FILE_ID", t["file_id"])
add("INPUT_FILE", t["input_file"])
add("OUT_DIR", t["output_dir"])
add("CALYPSO_SRC", t["calypso_source"])
add("BASE_CALYPSO_RUN", t["base_calypso_run"])
add("OVERLAY_CALYPSO_RUN", t["overlay_calypso_run"])
add("CALYPSO_COMMIT", t.get("calypso_commit", "unknown"))
add("RUNNER_SCRIPT", t["runner_script"])
add("REDUCE_BIN", t["reduce_bin"])
add("GEOM", t["geom"])
add("COND_TAG", t["cond_tag"])
add("TRACKING_MODE", t.get("tracking_mode", "3station_forward"))
add("GEOMETRY_ROTATION", "1" if t.get("geometry_rotation", True) else "0")
add("UNROT_MAT", t["unrotated_material_map"])
add("ROT_MAT", t["rotated_material_map"])
add("SKIP_EVENTS", t["skip_events"])
add("NEVENTS", t["nevents"])
add("ABS_PDG", t.get("abs_pdg", 13))
add("ARM_ID", t["arm_id"])
add("ORACLE_MODES_CSV", ",".join(str(m) for m in t["oracle_modes"]))
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
source "$TASK_ENV_FILE"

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
        echo "[$(date -u +%FT%TZ)] Task ${TASK_ID} already completed; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] Starting ${TASK_ID} (arm=${ARM_ID}, modes=${ORACLE_MODES_CSV}) on $(hostname -f)"

# Stage RDO locally into scratch if <= 2.2 GB
INPUT_BYTES=$(stat -c%s "$INPUT_FILE" 2>/dev/null || echo 0)
STAGE_MODE="stream"
INPUT_ARG="$INPUT_FILE"
if [[ "$INPUT_BYTES" -gt 0 && "$INPUT_BYTES" -le 2362232012 ]]; then
    LOCAL_IN="${WORK_ROOT}/input_staged_$(basename "$INPUT_FILE")"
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

# Setup Athena 24.0.41 + read-only mr_integration/run + isolated diag_task8_oracle/run overlay
FROZEN_CODE_DIR="$(dirname "$RUNNER_SCRIPT")"
ASETUP_FASER="${FROZEN_CODE_DIR}/asetup.faser"
if [[ ! -f "$ASETUP_FASER" ]]; then
    ASETUP_FASER="${CALYPSO_SRC}/asetup.faser"
fi
if [[ ! -f "$ASETUP_FASER" ]]; then
    echo "ERROR: Missing mandatory asetup.faser (checked ${FROZEN_CODE_DIR}/asetup.faser and ${CALYPSO_SRC}/asetup.faser)" >&2
    exit 2
fi

set +eu
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
cd "$WORK_ROOT/env_setup"
source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$WORK_ROOT/env.log" 2>&1
ENV_RC=$?
if [[ $ENV_RC -eq 0 ]]; then
    source "${AtlasSetup}/scripts/asetup.sh" --input="$ASETUP_FASER" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
if [[ $ENV_RC -eq 0 ]]; then
    unset Calypso_SET_UP Calypso_EXTONLY_SET_UP Calypso_RELONLY_SET_UP
    unset WorkDir_SET_UP WorkDir_EXTONLY_SET_UP WorkDir_RELONLY_SET_UP
    source "${BASE_CALYPSO_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
if [[ $ENV_RC -eq 0 ]]; then
    source "${OVERLAY_CALYPSO_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
set -eu

if [[ $ENV_RC -ne 0 ]]; then
    echo "ERROR: Environment setup failed rc=${ENV_RC}" >&2
    cp -f "$WORK_ROOT/env.log" "${OUT_DIR}/failed_env.log" 2>/dev/null || true
    exit "$ENV_RC"
fi

# Make frozen Python package imports resolve cleanly
mkdir -p "$WORK_ROOT/pypkg/configs"
cp -f "$FROZEN_CODE_DIR"/*.py "$WORK_ROOT/pypkg/configs/" 2>/dev/null || true
export PYTHONPATH="${WORK_ROOT}/pypkg:${PYTHONPATH:-}"
export FASER_CALYPSO_GIT_SHA="$CALYPSO_COMMIT"

T0=$(date +%s)
RC_RECO=0
RC_REDUCE=0

RECO_CMD=(
    python3 "$WORK_ROOT/pypkg/configs/stage11_oracle_runner.py"
    "$INPUT_ARG"
    --output-dir "$WORK_ROOT/reco"
    --arms "$ARM_ID"
    --oracle-modes "$ORACLE_MODES_CSV"
    --geom "$GEOM"
    --cond "$COND_TAG"
    --tracking-mode "$TRACKING_MODE"
    --abs-pdg "$ABS_PDG"
    --unrotated-material-map "$UNROT_MAT"
    --rotated-material-map "$ROT_MAT"
    --skip "$SKIP_EVENTS"
    --nevents "$NEVENTS"
    --write-summary 1
    --write-states 1
    --write-seeds 1
    --write-measurements 1
    --calypso-git-sha "$CALYPSO_COMMIT"
)

set +e
( cd "$WORK_ROOT/reco" && /usr/bin/time -v -o "$WORK_ROOT/reco.time" "${RECO_CMD[@]}" > "$WORK_ROOT/reco.log" 2>&1 )
RC_RECO=$?
set -e

if [[ $RC_RECO -eq 0 ]]; then
    IFS=',' read -r -a MODE_ARR <<< "$ORACLE_MODES_CSV"
    for MODE in "${MODE_ARR[@]}"; do
        VID="${ARM_ID}_m${MODE}"
        SUM_ROOT="$WORK_ROOT/reco/${VID}_summary.root"
        STA_ROOT="$WORK_ROOT/reco/${VID}_states.root"
        SED_ROOT="$WORK_ROOT/reco/${VID}_seeds.root"
        OUT_JSON_LOCAL="$WORK_ROOT/reduce/${VID}_wafer18.json"
        OUT_ROOT_LOCAL="$WORK_ROOT/reduce/${VID}_forensics.root"

        set +e
        "$REDUCE_BIN" \
            --summary-root "$SUM_ROOT" \
            --states-root "$STA_ROOT" \
            --seed-root "$SED_ROOT" \
            --output-json "$OUT_JSON_LOCAL" \
            --output-root "$OUT_ROOT_LOCAL" \
            --dataset-id "$DATASET_ID" \
            --file-id "$FILE_ID" \
            --arm-id "$ARM_ID" \
            --variant-id "$VID" \
            --oracle-mode "$MODE" \
            --skip-events "$SKIP_EVENTS" \
            --expected-events "$NEVENTS" \
            --geometry-rotation "$GEOMETRY_ROTATION" \
            >> "$WORK_ROOT/reduce.log" 2>&1
        RC_ONE=$?
        set -e
        if [[ $RC_ONE -ne 0 || ! -s "$OUT_JSON_LOCAL" || ! -s "$OUT_ROOT_LOCAL" ]]; then
            RC_REDUCE=${RC_ONE:-1}
            break
        fi
        cp -f "$OUT_JSON_LOCAL" "${OUT_DIR}/${VID}_wafer18.json.tmp"
        mv -f "${OUT_DIR}/${VID}_wafer18.json.tmp" "${OUT_DIR}/${VID}_wafer18.json"
        cp -f "$OUT_ROOT_LOCAL" "${OUT_DIR}/${VID}_forensics.root.tmp"
        mv -f "${OUT_DIR}/${VID}_forensics.root.tmp" "${OUT_DIR}/${VID}_forensics.root"
    done
fi

# Delete bulky raw ROOTs on scratch immediately
rm -f "$WORK_ROOT/reco"/*.root
cp -f "$WORK_ROOT/reco/run_manifest.json" "${OUT_DIR}/run_manifest.json" 2>/dev/null || true

T1=$(date +%s)
WALL_S=$((T1 - T0))

if [[ $RC_RECO -ne 0 || $RC_REDUCE -ne 0 ]]; then
    echo "FAILED ${TASK_ID}: rc_reco=${RC_RECO} rc_reduce=${RC_REDUCE} wall=${WALL_S}s" >&2
    cp -f "$WORK_ROOT/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    cp -f "$WORK_ROOT/reduce.log" "${OUT_DIR}/failed_reduce.log" 2>/dev/null || true
    exit 1
fi

python3 - "$SUMMARY_JSON" "$TASK_ID" "$ARM_ID" "$ORACLE_MODES_CSV" "$STAGE_MODE" "$WALL_S" "$WORK_ROOT/reco.time" <<'PY'
import datetime, json, re, socket, sys
from pathlib import Path
summary_p, tid, arm_id, modes_csv, stage_mode, wall_s, time_p = sys.argv[1:8]
rss = None
if Path(time_p).is_file():
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", Path(time_p).read_text(errors="replace"))
    if m:
        rss = int(m.group(1))
doc = {
    "status": "ok",
    "task_id": tid,
    "arm_id": arm_id,
    "oracle_modes": [int(x) for x in modes_csv.split(",") if x.strip()],
    "diagnostic_tag": "[DIAGNOSTIC-ONLY]",
    "stage_mode": stage_mode,
    "wall_s": int(wall_s),
    "peak_rss_kb": rss,
    "hostname": socket.getfqdn(),
    "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
tmp = Path(summary_p + ".tmp")
tmp.write_text(json.dumps(doc, indent=2) + "\n")
tmp.replace(Path(summary_p))
PY

echo "[$(date -u +%FT%TZ)] Completed ${TASK_ID} cleanly in ${WALL_S}s"
