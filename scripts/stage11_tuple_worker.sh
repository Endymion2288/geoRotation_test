#!/usr/bin/env bash
set -euo pipefail

TASKS_ARG="$1"
TASK_INDEX="$2"
if [[ "$TASKS_ARG" = /* ]]; then
    TASKS_JSON="$TASKS_ARG"
else
    TASKS_JSON="/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/00_shared_tuples/manifests/${TASKS_ARG}"
fi

export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 CCACHE_DISABLE=1

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-$PWD}/work_s11_tuple_${TASK_INDEX}_$$"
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
add("BATCH_ID", t["batch_id"])
add("DATASET_ID", t["dataset_id"])
add("DATASET_INT", t["dataset_int"])
add("FILE_ID", t["file_id"])
add("FILE_IDX", t["file_idx"])
add("SPLIT_LABEL", t["split"])
add("ARM_GROUP", t["arm_group"])
add("ARM_IDS_CSV", ",".join(t["arm_ids"]))
add("ARM_INTS_CSV", ",".join(str(x) for x in t["arm_ints"]))
add("INPUT_FILE", t["input_file"])
add("OUT_DIR", t["output_dir"])
add("OUT_ROOT", t["output_root"])
add("OUT_JSON", t["output_json"])
add("CALYPSO_SRC", t["calypso_source"])
add("CALYPSO_RUN", t["calypso_run"])
add("CALYPSO_COMMIT", t["calypso_commit"])
add("FROZEN_CODE_DIR", t["frozen_code_dir"])
add("REDUCE_BIN", t["reduce_bin"])
add("GEOM", t["geom"])
add("COND_TAG", t["cond_tag"])
add("TRACKING_MODE", t["tracking_mode"])
add("GEOMETRY_ROTATION", "1" if t["geometry_rotation"] else "0")
add("UNROT_MAT", t["unrotated_material_map"])
add("ROT_MAT", t["rotated_material_map"])
add("SKIP_EVENTS", t["skip_events"])
add("NEVENTS", t["nevents"])
add("ABS_PDG", t["abs_pdg"])
add("WRITE_WAFER18", "1" if t["write_wafer18"] else "0")
add("WAFER18_ARMS_CSV", ",".join(t.get("wafer18_arms", [])))
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
source "$TASK_ENV_FILE"

mkdir -p "$OUT_DIR"
SUMMARY_JSON="${OUT_DIR}/summary.json"

# Idempotent skip if already completed cleanly
if [[ -s "$SUMMARY_JSON" && -s "$OUT_ROOT" && -s "$OUT_JSON" ]]; then
    ALREADY_OK=$(python3 - "$SUMMARY_JSON" "$OUT_ROOT" "$OUT_JSON" <<'PY'
import json, sys
from pathlib import Path
try:
    s = json.loads(Path(sys.argv[1]).read_text())
    ok = (
        s.get("status") == "ok"
        and Path(sys.argv[2]).is_file() and Path(sys.argv[2]).stat().st_size > 0
        and Path(sys.argv[3]).is_file() and Path(sys.argv[3]).stat().st_size > 0
    )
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

echo "[$(date -u +%FT%TZ)] Starting ${TASK_ID} (${ARM_GROUP}) on $(hostname -f)"

# Stage small RDOs (<= 2.2 GB) to local scratch; stream large RDOs (e.g. 100044 7.6 GB)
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

# Athena 24.0.41 + strictly read-only mr_integration/run setup
set +eu
export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase
cd "$WORK_ROOT/env_setup"
source "${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh" --quiet > "$WORK_ROOT/env.log" 2>&1
ENV_RC=$?
if [[ $ENV_RC -eq 0 ]]; then
    if [[ -f "${CALYPSO_SRC}/asetup.faser" ]]; then
        source "${AtlasSetup}/scripts/asetup.sh" --input="${CALYPSO_SRC}/asetup.faser" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
    else
        source "${AtlasSetup}/scripts/asetup.sh" Athena,24.0.41 >> "$WORK_ROOT/env.log" 2>&1
    fi
    ENV_RC=$?
fi
if [[ $ENV_RC -eq 0 && -f "${CALYPSO_RUN}/setup.sh" ]]; then
    source "${CALYPSO_RUN}/setup.sh" >> "$WORK_ROOT/env.log" 2>&1
    ENV_RC=$?
fi
set -eu

if [[ $ENV_RC -ne 0 ]]; then
    echo "ERROR: Athena/Calypso setup failed rc=${ENV_RC}" >&2
    cp -f "$WORK_ROOT/env.log" "${OUT_DIR}/failed_env.log" 2>/dev/null || true
    exit "$ENV_RC"
fi

# Copy frozen configs into isolated PYTHONPATH package
mkdir -p "$WORK_ROOT/pypkg/configs"
cp -f "$FROZEN_CODE_DIR"/*.py "$FROZEN_CODE_DIR"/*.json "$WORK_ROOT/pypkg/configs/" 2>/dev/null || true
export PYTHONPATH="${WORK_ROOT}/pypkg:${PYTHONPATH:-}"
export FASER_CALYPSO_GIT_SHA="$CALYPSO_COMMIT"

T0=$(date +%s)
RC_RECO=0
RC_REDUCE=0

RECO_CMD=(
    python3 "$WORK_ROOT/pypkg/configs/stage11_arm_configs.py"
    run
    "$INPUT_ARG"
    --output-dir "$WORK_ROOT/reco"
    --arms "$ARM_IDS_CSV"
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
    --dump-truth-disc 1
    --calypso-git-sha "$CALYPSO_COMMIT"
)

set +e
( cd "$WORK_ROOT/reco" && /usr/bin/time -v -o "$WORK_ROOT/reco.time" "${RECO_CMD[@]}" > "$WORK_ROOT/reco.log" 2>&1 )
RC_RECO=$?
set -e

LOCAL_COMPACT_ROOT="$WORK_ROOT/reduce/compact.root"
LOCAL_COMPACT_JSON="$WORK_ROOT/reduce/pRes9layer.json"

if [[ $RC_RECO -eq 0 ]]; then
    RED_CMD=(
        "$REDUCE_BIN"
        --reco-dir "$WORK_ROOT/reco"
        --output-root "$LOCAL_COMPACT_ROOT"
        --output-json "$LOCAL_COMPACT_JSON"
        --dataset-id "$DATASET_ID"
        --dataset-int "$DATASET_INT"
        --file-id "$FILE_ID"
        --file-idx "$FILE_IDX"
        --split "$SPLIT_LABEL"
        --arm-group "$ARM_GROUP"
        --arm-ids "$ARM_IDS_CSV"
        --arm-ints "$ARM_INTS_CSV"
        --skip-events "$SKIP_EVENTS"
        --expected-events "$NEVENTS"
        --geometry-rotation "$GEOMETRY_ROTATION"
        --write-wafer18 "$WRITE_WAFER18"
        --calypso-git-sha "$CALYPSO_COMMIT"
        --truth-disc-tsv "$WORK_ROOT/reco/truth_disc.tsv"
    )
    if [[ -n "$WAFER18_ARMS_CSV" ]]; then
        RED_CMD+=(--wafer18-arms "$WAFER18_ARMS_CSV")
    fi
    set +e
    "${RED_CMD[@]}" > "$WORK_ROOT/reduce.log" 2>&1
    RC_REDUCE=$?
    set -e
fi

# Delete bulky raw Athena ROOTs & staged RDO immediately on scratch
rm -f "$WORK_ROOT/reco"/*.root "$WORK_ROOT/reco/truth_disc.tsv" "$WORK_ROOT"/input_*.root 2>/dev/null || true

T1=$(date +%s)
WALL_S=$((T1 - T0))

if [[ $RC_RECO -ne 0 || $RC_REDUCE -ne 0 || ! -s "$LOCAL_COMPACT_ROOT" || ! -s "$LOCAL_COMPACT_JSON" ]]; then
    echo "FAILED ${TASK_ID}: rc_reco=${RC_RECO} rc_reduce=${RC_REDUCE} wall=${WALL_S}s" >&2
    cp -f "$WORK_ROOT/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    cp -f "$WORK_ROOT/reduce.log" "${OUT_DIR}/failed_reduce.log" 2>/dev/null || true
    exit 1
fi

# Atomic copy of compact Zstd ROOT + 9-layer JSON + run_manifest to EOS
cp -f "$LOCAL_COMPACT_ROOT" "${OUT_ROOT}.tmp"
mv -f "${OUT_ROOT}.tmp" "$OUT_ROOT"
cp -f "$LOCAL_COMPACT_JSON" "${OUT_JSON}.tmp"
mv -f "${OUT_JSON}.tmp" "$OUT_JSON"
cp -f "$WORK_ROOT/reco/run_manifest.json" "${OUT_DIR}/run_manifest.json" 2>/dev/null || true

ROOT_BYTES=$(stat -c%s "$OUT_ROOT" 2>/dev/null || echo 0)

python3 - "$SUMMARY_JSON" "$TASK_ID" "$BATCH_ID" "$DATASET_ID" "$FILE_ID" "$ARM_GROUP" "$STAGE_MODE" "$WALL_S" "$ROOT_BYTES" "$WORK_ROOT/reco.time" <<'PY'
import datetime, json, re, socket, sys
from pathlib import Path
summary_p, tid, bid, dsid, fid, grp, stage_mode, wall_s, root_bytes, time_p = sys.argv[1:11]
rss = None
if Path(time_p).is_file():
    m = re.search(r"Maximum resident set size \(kbytes\):\s*(\d+)", Path(time_p).read_text(errors="replace"))
    if m:
        rss = int(m.group(1))
doc = {
    "status": "ok",
    "task_id": tid,
    "batch_id": bid,
    "dataset_id": dsid,
    "file_id": fid,
    "arm_group": grp,
    "stage_mode": stage_mode,
    "wall_s": int(wall_s),
    "compact_root_bytes": int(root_bytes),
    "peak_rss_kb": rss,
    "hostname": socket.getfqdn(),
    "finished_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
tmp = Path(summary_p + ".tmp")
tmp.write_text(json.dumps(doc, indent=2) + "\n")
tmp.replace(Path(summary_p))
PY

echo "[$(date -u +%FT%TZ)] Completed ${TASK_ID} cleanly in ${WALL_S}s (compact_root=${ROOT_BYTES} bytes)"
