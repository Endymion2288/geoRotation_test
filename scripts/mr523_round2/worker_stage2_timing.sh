#!/usr/bin/env bash
# HTCondor worker for Stage 2: Same-Worker Matched Timing Benchmark.
# Stages 1 RDO input (100047, 100 events) ONCE into $_CONDOR_SCRATCH_DIR, runs ALL 5 arms
# on the exact same CPU across 1 cold + 5 warm interleaved rounds + 1 per-event tail pass,
# saves compact `timing_matched.json` to EOS, and cleans up scratch unconditionally.

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_round2/common_env.sh
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_r2_stage2_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/rdo" "$WORK_ROOT/runs"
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
    ("input_file", "INPUT_FILE"),
    ("nevents", "NEVENTS"),
    ("warm_rounds", "WARM_ROUNDS"),
    ("master_setup_sh", "MASTER_SETUP_SH"),
    ("cand_setup_sh", "CAND_SETUP_SH"),
    ("output_dir", "OUT_DIR"),
):
    lines.append(f"{envk}={shlex.quote(str(t[key]))}")
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
# shellcheck disable=SC1090
source "$TASK_ENV"

mkdir -p "$OUT_DIR"

if [[ -s "${OUT_DIR}/timing_matched.json" ]]; then
    if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${OUT_DIR}/timing_matched.json"; then
        echo "[worker_stage2] ${TASK_ID} already complete; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] [worker_stage2] Start ${TASK_ID} host=$(hostname -f) nevents=${NEVENTS} warm_rounds=${WARM_ROUNDS}"

RDO_LOCAL="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/rdo" 6)"
echo "[worker_stage2] Staged RDO once: ${RDO_LOCAL}"

python3 "${SCRIPT_DIR}/run_stage2_timing.py" \
    --staged-rdo "$RDO_LOCAL" \
    --master-setup "$MASTER_SETUP_SH" \
    --cand-setup "$CAND_SETUP_SH" \
    --work-dir "${WORK_ROOT}/runs" \
    --out-dir "$OUT_DIR" \
    --nevents "$NEVENTS" \
    --warm-rounds "$WARM_ROUNDS"

echo "[$(date -u +%FT%TZ)] [worker_stage2] Done ${TASK_ID}"
