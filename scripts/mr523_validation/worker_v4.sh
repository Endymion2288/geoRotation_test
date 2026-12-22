#!/usr/bin/env bash
# HTCondor worker for V4: Slow-Event Tail Profiling (110051 archived extreme events:
# f05:685, f19:678, f02:666) on master_dbe925de, cand_unrot_tuned, cand_rot_tuned.
# Enforces 1200 s timeout, records exact wall/CPU/RSS + CKF counters + 80-line log tail,
# and cleans up scratch xAOD immediately.

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_validation/common_env.sh
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_v4_${TASK_INDEX}_$$"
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
def add(k, v):
    lines.append(f"{k}={shlex.quote(str(v))}")
for key, envk in (
    ("task_id", "TASK_ID"),
    ("arm", "ARM"),
    ("event_tag", "EVENT_TAG"),
    ("dataset_id", "DATASET_ID"),
    ("file_id", "FILE_ID"),
    ("input_file", "INPUT_FILE"),
    ("source_entry", "SOURCE_ENTRY"),
    ("timeout_s", "TIMEOUT_S"),
    ("setup_sh", "CALYPSO_SETUP_SH"),
    ("output_dir", "OUT_DIR"),
):
    add(envk, t[key])
lines.append("RECO_EXTRA_ARGS=(" + " ".join(shlex.quote(a) for a in t.get("reco_extra_args", [])) + ")")
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
# shellcheck disable=SC1090
source "$TASK_ENV"

mkdir -p "$OUT_DIR"

if [[ -s "${OUT_DIR}/summary.json" ]]; then
    if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status') in ('ok','timeout') else 1)" "${OUT_DIR}/summary.json"; then
        echo "[worker_v4] ${TASK_ID} already recorded; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] [worker_v4] Start ${TASK_ID} arm=${ARM} event=${EVENT_TAG} entry=${SOURCE_ENTRY} timeout=${TIMEOUT_S}s host=$(hostname -f)"

RDO_USE="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/rdo" 4)"
RUN_DIR="${WORK_ROOT}/run"

T0=$(date +%s)
set +e
run_in_calypso_env "$CALYPSO_SETUP_SH" "$RUN_DIR" \
    /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
    timeout --signal=TERM --kill-after=30 "${TIMEOUT_S}" \
    faser_reco.py \
    "$RDO_USE" \
    --isMC \
    --geom TI12MC04 \
    --skip "$SOURCE_ENTRY" \
    --nevents 1 \
    "${RECO_EXTRA_ARGS[@]}" \
    > "${RUN_DIR}/reco.log" 2>&1
RECO_RC=$?
set -e
T1=$(date +%s)
WALL_S=$((T1 - T0))

# Delete scratch xAOD and staged RDO immediately
rm -f "${RUN_DIR}"/*-xAOD.root "${RUN_DIR}"/PoolFileCatalog.xml*
rm -rf "${WORK_ROOT}/rdo"

# Extract compact JSON report (note: timeout rc=124/137 is a valid profiled result!)
python3 - \
    "${SCRIPT_DIR}" \
    "$TASK_ID" \
    "$ARM" \
    "$EVENT_TAG" \
    "$FILE_ID" \
    "$SOURCE_ENTRY" \
    "$TIMEOUT_S" \
    "$RECO_RC" \
    "$WALL_S" \
    "${RUN_DIR}/reco.log" \
    "${RUN_DIR}/reco.time" \
    "${OUT_DIR}/summary.json" <<'PY'
from datetime import datetime, timezone
from pathlib import Path
import socket
import sys

sys.path.insert(0, sys.argv[1])
from datasets import atomic_write_json, parse_reco_log, parse_time_v

task_id = sys.argv[2]
arm = sys.argv[3]
event_tag = sys.argv[4]
file_id = sys.argv[5]
source_entry = int(sys.argv[6])
timeout_s = int(sys.argv[7])
reco_rc = int(sys.argv[8])
wall_s = int(sys.argv[9])
log_path = Path(sys.argv[10])
time_path = Path(sys.argv[11])
out_json = Path(sys.argv[12])

timed_out = reco_rc in (124, 137, 143)
parsed_log = parse_reco_log(log_path)
parsed_time = parse_time_v(time_path)

tail_lines = []
if log_path.is_file():
    all_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    tail_lines = all_lines[-80:]

status = "ok" if reco_rc == 0 else ("timeout" if timed_out else "failed")
payload = {
    "schema_version": "mr523_v4_slow_event_v1",
    "status": status,
    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    "hostname": socket.gethostname(),
    "task_id": task_id,
    "arm": arm,
    "dataset_id": "110051",
    "event_tag": event_tag,
    "file_id": file_id,
    "source_entry": source_entry,
    "timeout_s": timeout_s,
    "exit_code": reco_rc,
    "timed_out": timed_out,
    "wall_elapsed_s": wall_s,
    "timing_v": parsed_time,
    "reco_log": parsed_log,
    "log_tail": tail_lines,
}
atomic_write_json(out_json, payload)
print(
    f"[worker_v4] {task_id} status={status} rc={reco_rc} wall={wall_s}s "
    f"rss_kb={parsed_time['max_rss_kb']} overlaps={parsed_log['n_overlap_errors']}"
)
PY

# Return 0 for both completed and cleanly timed-out slow events so Condor does not waste retries
if [[ $RECO_RC -ne 0 && $RECO_RC -ne 124 && $RECO_RC -ne 137 && $RECO_RC -ne 143 ]]; then
    cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    exit "$RECO_RC"
fi
exit 0
