#!/usr/bin/env bash
# HTCondor worker for Stage 5A: 200-Event AthenaMT Determinism (request_cpus=4).
# Compares NumThreads=0 (serial) vs NumThreads=4, NumConcurrentEvents=4 on 200 consecutive
# MC24 100047 events across ALL 4 CKF TrackCollections, verifying 0/200 bit-identical diffs.

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_round2/common_env.sh
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_r2_mt_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/rdo" "$WORK_ROOT/t0" "$WORK_ROOT/t4" "$WORK_ROOT/cmp"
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

if [[ -s "${OUT_DIR}/summary.json" ]]; then
    if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${OUT_DIR}/summary.json"; then
        echo "[worker_stage5_mt] ${TASK_ID} already complete; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] [worker_stage5_mt] Start ${TASK_ID} arm=${ARM} n=${NEVENTS} host=$(hostname -f)"

RDO_USE="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/rdo" 8)"

ROT_ARG=()
[[ "$GEOMETRY_ROTATION" == "1" ]] && ROT_ARG=(--geometry-rotation)

for nthr in 0 4; do
    tdir="${WORK_ROOT}/t${nthr}"
    xaod_out="${tdir}/mt_${ARM}_t${nthr}-xAOD.root"
    echo "[$(date -u +%FT%TZ)] [worker_stage5_mt] Running NumThreads=${nthr}..."
    set +e
    run_in_calypso_env "$CALYPSO_SETUP_SH" "$tdir" \
        /usr/bin/time -v -o "${tdir}/reco.time" \
        python3 "${SCRIPT_DIR}/run_stage5_mt_reco.py" \
        --input-file "$RDO_USE" \
        --skip "$SKIP_EVENTS" \
        --nevents "$NEVENTS" \
        --threads "$nthr" \
        --tracking-preset "$TRACKING_PRESET" \
        --out-xaod "$xaod_out" \
        "${ROT_ARG[@]}" \
        > "${tdir}/reco.log" 2>&1
    RC=$?
    set -e
    if [[ $RC -ne 0 || ! -s "$xaod_out" ]]; then
        echo "[worker_stage5_mt] ERROR: reco t${nthr} failed rc=${RC}" >&2
        cp -f "${tdir}/reco.log" "${OUT_DIR}/failed_reco_t${nthr}.log" 2>/dev/null || true
        tail -n 60 "${tdir}/reco.log" >&2 || true
        exit "${RC:-18}"
    fi

    echo "[$(date -u +%FT%TZ)] [worker_stage5_mt] Dumping all 4 CKF collections from t${nthr} xAOD..."
    set +e
    run_in_calypso_env "$CALYPSO_SETUP_SH" "${WORK_ROOT}/cmp" \
        python3 "${SCRIPT_DIR}/compare_stage5_mt_xaod.py" \
        --mode dump \
        --xaod "$xaod_out" \
        --nevents "$NEVENTS" \
        --out-pkl "${WORK_ROOT}/cmp/dump_t${nthr}.pkl" \
        > "${WORK_ROOT}/cmp/dump_t${nthr}.log" 2>&1
    DRC=$?
    set -e
    rm -f "$xaod_out" "${tdir}"/PoolFileCatalog.xml*
    if [[ $DRC -ne 0 ]]; then
        echo "[worker_stage5_mt] ERROR: dump t${nthr} failed rc=${DRC}" >&2
        cp -f "${WORK_ROOT}/cmp/dump_t${nthr}.log" "${OUT_DIR}/failed_dump_t${nthr}.log" 2>/dev/null || true
        tail -n 40 "${WORK_ROOT}/cmp/dump_t${nthr}.log" >&2 || true
        exit "$DRC"
    fi
done

rm -rf "${WORK_ROOT}/rdo"

python3 "${SCRIPT_DIR}/compare_stage5_mt_xaod.py" \
    --mode compare \
    --pkl-t0 "${WORK_ROOT}/cmp/dump_t0.pkl" \
    --pkl-t4 "${WORK_ROOT}/cmp/dump_t4.pkl" \
    --log-t0 "${WORK_ROOT}/t0/reco.log" \
    --log-t4 "${WORK_ROOT}/t4/reco.log" \
    --time-t0 "${WORK_ROOT}/t0/reco.time" \
    --time-t4 "${WORK_ROOT}/t4/reco.time" \
    --task-id "$TASK_ID" \
    --arm "$ARM" \
    --expected-nevents "$NEVENTS" \
    --out-json "${OUT_DIR}/summary.json"

echo "[$(date -u +%FT%TZ)] [worker_stage5_mt] Done ${TASK_ID}"
