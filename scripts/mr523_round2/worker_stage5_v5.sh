#!/usr/bin/env bash
# HTCondor worker for Stage 5C (V5): States & Summary Writer Closure + §2.2 Time-Unit Closure.
# Runs Candidate 92edaf0d CKF2 with StatesWriter=True, SummaryWriter=True, noDiagnostics=False
# on 50 events each of 100047, 100048, 100130, 200006 (= 200 total events) in BOTH
# cand_unrot_legacy and cand_rot_tuned, verifies q/p, phi, and §2.2 ns->c*t [mm] closure,
# saves compact JSON + NPZ to EOS, and cleans up scratch unconditionally.

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_round2/common_env.sh
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_r2_v5_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/run" "$WORK_ROOT/rdo"
cleanup() {
    local rc=$?
    cd / 2>/dev/null || true
    rm -rf "$WORK_ROOT"
    return "$rc"
}
trap cleanup EXIT

TASK_ENV="${WORK_ROOT}/task_env.sh"
python3 - "$TASKS_JSON" "$TASK_INDEX" "$TASK_ENV" <<'PY'
import json, shlex, sys
t = json.loads(open(sys.argv[1]).read())[int(sys.argv[2])]
lines = []
for key, envk in (
    ("task_id", "TASK_ID"),
    ("arm", "ARM"),
    ("dataset_id", "DATASET_ID"),
    ("species", "SPECIES"),
    ("input_file", "INPUT_FILE"),
    ("skip", "SKIP_EVENTS"),
    ("nevents", "NEVENTS"),
    ("tracking_preset", "TRACKING_PRESET"),
    ("setup_sh", "CALYPSO_SETUP_SH"),
    ("output_dir", "OUT_DIR"),
):
    lines.append(f"{envk}={shlex.quote(str(t[key]))}")
lines.append(f"GEOMETRY_ROTATION={'1' if t.get('geometry_rotation', False) else '0'}")
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
# shellcheck disable=SC1090
source "$TASK_ENV"

mkdir -p "$OUT_DIR"

if [[ -s "${OUT_DIR}/summary.json" && -s "${OUT_DIR}/v5_residuals.npz" ]]; then
    if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${OUT_DIR}/summary.json"; then
        echo "[worker_stage5_v5] ${TASK_ID} already complete; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] [worker_stage5_v5] Start ${TASK_ID} arm=${ARM} ds=${DATASET_ID} (${SPECIES}) n=${NEVENTS} host=$(hostname -f)"

RDO_USE="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/rdo" 6)"
RUN_DIR="${WORK_ROOT}/run"

V5_ARGS=(
    --input-file "$RDO_USE"
    --skip "$SKIP_EVENTS"
    --nevents "$NEVENTS"
    --tracking-preset "$TRACKING_PRESET"
    --tag v5
)
[[ "$GEOMETRY_ROTATION" == "1" ]] && V5_ARGS+=(--geometry-rotation)

set +e
run_in_calypso_env "$CALYPSO_SETUP_SH" "$RUN_DIR" \
    /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
    python3 "${SCRIPT_DIR}/run_v5_writers.py" "${V5_ARGS[@]}" \
    > "${RUN_DIR}/reco.log" 2>&1
RC=$?
set -e

rm -rf "${WORK_ROOT}/rdo"

if [[ $RC -ne 0 ]]; then
    echo "[worker_stage5_v5] ERROR: run_v5_writers.py failed rc=${RC}" >&2
    cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    tail -n 50 "${RUN_DIR}/reco.log" >&2 || true
    exit "$RC"
fi

run_in_lcg107 "$RUN_DIR" \
    python3 "${SCRIPT_DIR}/extract_v5.py" \
    --task-id "$TASK_ID" \
    --arm "$ARM" \
    --dataset-id "$DATASET_ID" \
    --species "$SPECIES" \
    --nevents "$NEVENTS" \
    --work-dir "$RUN_DIR" \
    --tag v5 \
    --reco-log "${RUN_DIR}/reco.log" \
    --reco-time "${RUN_DIR}/reco.time" \
    --out-dir "$OUT_DIR"

echo "[$(date -u +%FT%TZ)] [worker_stage5_v5] Done ${TASK_ID}"
