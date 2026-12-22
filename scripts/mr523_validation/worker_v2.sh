#!/usr/bin/env bash
# HTCondor worker for V2: 4-station IFT + Blocker 2 & 3 (500 events/shard).
# Runs full 4-CKF reco (FASERNU-04, NO --noIFT), produces 4-st (--useIFT) and 3-st
# backward & forward ntuples on the same xAOD, optionally runs the 30-event unbiased
# residual closure probe on shard 0, extracts compact JSON+NPZ to EOS, and cleans up scratch.

set -euo pipefail

TASKS_JSON="$1"
TASK_INDEX="$2"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=/eos/home-x/xcheng/FASER/geoRotation_test/scripts/mr523_validation/common_env.sh
source "${SCRIPT_DIR}/common_env.sh"

WORK_ROOT="${_CONDOR_SCRATCH_DIR:-${TMPDIR:-/tmp}}/mr523_v2_${TASK_INDEX}_$$"
mkdir -p "$WORK_ROOT/run" "$WORK_ROOT/rdo" "$WORK_ROOT/probe"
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
    ("dataset_id", "DATASET_ID"),
    ("input_file", "INPUT_FILE"),
    ("skip", "SKIP_EVENTS"),
    ("nevents", "NEVENTS"),
    ("setup_sh", "CALYPSO_SETUP_SH"),
    ("output_dir", "OUT_DIR"),
    ("geometry_rotation", "GEOMETRY_ROTATION"),
    ("tracking_preset", "TRACKING_PRESET"),
    ("run_unbiased_probe", "RUN_UNBIASED_PROBE"),
):
    v = t.get(key, "")
    if isinstance(v, bool):
        v = "1" if v else "0"
    add(envk, v)
lines.append("RECO_EXTRA_ARGS=(" + " ".join(shlex.quote(a) for a in t.get("reco_extra_args", [])) + ")")
lines.append("NTUP_EXTRA_ARGS=(" + " ".join(shlex.quote(a) for a in t.get("ntup_extra_args", [])) + ")")
open(sys.argv[3], "w").write("\n".join(lines) + "\n")
PY
# shellcheck disable=SC1090
source "$TASK_ENV"

mkdir -p "$OUT_DIR"

if [[ -s "${OUT_DIR}/summary.json" && -s "${OUT_DIR}/shard_v2.npz" ]]; then
    if python3 -c "import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d.get('status')=='ok' else 1)" "${OUT_DIR}/summary.json"; then
        echo "[worker_v2] ${TASK_ID} already complete; skipping."
        exit 0
    fi
fi

echo "[$(date -u +%FT%TZ)] [worker_v2] Start ${TASK_ID} arm=${ARM} ds=${DATASET_ID} skip=${SKIP_EVENTS} n=${NEVENTS} host=$(hostname -f)"

RDO_USE="$(stage_rdo_local "$INPUT_FILE" "${WORK_ROOT}/rdo" 8)"
RUN_DIR="${WORK_ROOT}/run"

# 1) Full 4-station + 3-station reconstruction (FASERNU-04, NO --noIFT)
set +e
run_in_calypso_env "$CALYPSO_SETUP_SH" "$RUN_DIR" \
    /usr/bin/time -v -o "${RUN_DIR}/reco.time" \
    faser_reco.py \
    "$RDO_USE" \
    --isMC \
    --geom TI12MC04 \
    --skip "$SKIP_EVENTS" \
    --nevents "$NEVENTS" \
    "${RECO_EXTRA_ARGS[@]}" \
    > "${RUN_DIR}/reco.log" 2>&1
RECO_RC=$?
set -e

if [[ $RECO_RC -ne 0 ]]; then
    echo "[worker_v2] ERROR: faser_reco.py failed rc=${RECO_RC}" >&2
    cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    tail -n 40 "${RUN_DIR}/reco.log" >&2 || true
    exit "$RECO_RC"
fi

shopt -s nullglob
XAODS=("${RUN_DIR}"/*-xAOD.root)
shopt -u nullglob
if [[ "${#XAODS[@]}" -ne 1 || ! -s "${XAODS[0]}" ]]; then
    echo "[worker_v2] ERROR: Expected 1 non-empty *-xAOD.root, found ${#XAODS[@]}" >&2
    cp -f "${RUN_DIR}/reco.log" "${OUT_DIR}/failed_reco.log" 2>/dev/null || true
    exit 18
fi
XAOD_FILE="${XAODS[0]}"

# 2) Optional 30-event unbiased residual closure probe on shard 0 (before deleting staged RDO)
PROBE_JSON_ARG=()
if [[ "$RUN_UNBIASED_PROBE" == "1" ]]; then
    PROBE_ARGS=(
        --mode run
        --arm "$ARM"
        --dataset-id "$DATASET_ID"
        --input-file "$RDO_USE"
        --skip "$SKIP_EVENTS"
        --nevents 30
        --tracking-preset "$TRACKING_PRESET"
    )
    if [[ "$GEOMETRY_ROTATION" == "1" ]]; then
        PROBE_ARGS+=(--geometry-rotation)
    fi
    set +e
    run_in_calypso_env "$CALYPSO_SETUP_SH" "${WORK_ROOT}/probe" \
        python3 "${SCRIPT_DIR}/run_v2_unbiased_probe.py" "${PROBE_ARGS[@]}" \
        > "${WORK_ROOT}/probe/probe.log" 2>&1
    PRC=$?
    set -e
    if [[ $PRC -eq 0 && -s "${WORK_ROOT}/probe/v2probe_4st_track_states_ckf.root" && -s "${WORK_ROOT}/probe/v2probe_3st_track_states_ckf.root" ]]; then
        run_in_lcg107 "${WORK_ROOT}/probe" \
            python3 "${SCRIPT_DIR}/run_v2_unbiased_probe.py" \
            --mode analyze \
            --arm "$ARM" \
            --dataset-id "$DATASET_ID" \
            --nevents 30 \
            --states-4st "${WORK_ROOT}/probe/v2probe_4st_track_states_ckf.root" \
            --states-3st "${WORK_ROOT}/probe/v2probe_3st_track_states_ckf.root" \
            --out-json "${WORK_ROOT}/probe/unbiased_probe.json"
        PROBE_JSON_ARG=(--unbiased-probe-json "${WORK_ROOT}/probe/unbiased_probe.json")
    else
        echo "[worker_v2] WARNING: unbiased probe exited rc=${PRC}; continuing without probe JSON" >&2
        cp -f "${WORK_ROOT}/probe/probe.log" "${OUT_DIR}/probe_warn.log" 2>/dev/null || true
    fi
    rm -f "${WORK_ROOT}/probe"/*.root
fi

rm -rf "${WORK_ROOT}/rdo"

# 3) Produce 4 ntuples (4st_bwd, 4st_fwd with --useIFT; 3st_bwd, 3st_fwd without --useIFT)
NTUP_LOGS=()
for mode_spec in "4st_bwd:backward:--useIFT" "4st_fwd:forward:--useIFT" "3st_bwd:backward:" "3st_fwd:forward:"; do
    IFS=':' read -r mtag dir_tag ift_flag <<< "$mode_spec"
    rm -f "${RUN_DIR}"/PoolFileCatalog.xml*
    local_ntup_cmd=(
        faser_ntuple_maker.py
        "$XAOD_FILE"
        --isMC
        --geom TI12MC04
        --CKFTrackType "$dir_tag"
        --outfile "${RUN_DIR}/phys_${mtag}.root"
    )
    if [[ -n "$ift_flag" ]]; then
        local_ntup_cmd+=("$ift_flag")
    fi
    local_ntup_cmd+=("${NTUP_EXTRA_ARGS[@]}")

    set +e
    run_in_calypso_env "$CALYPSO_SETUP_SH" "$RUN_DIR" \
        "${local_ntup_cmd[@]}" \
        > "${RUN_DIR}/ntup_${mtag}.log" 2>&1
    NRC=$?
    set -e
    if [[ $NRC -ne 0 || ! -s "${RUN_DIR}/phys_${mtag}.root" ]]; then
        echo "[worker_v2] ERROR: faser_ntuple_maker.py (${mtag}) failed rc=${NRC}" >&2
        cp -f "${RUN_DIR}/ntup_${mtag}.log" "${OUT_DIR}/failed_ntup_${mtag}.log" 2>/dev/null || true
        tail -n 40 "${RUN_DIR}/ntup_${mtag}.log" >&2 || true
        exit "${NRC:-19}"
    fi
    NTUP_LOGS+=("${RUN_DIR}/ntup_${mtag}.log")
done

rm -f "$XAOD_FILE" "${RUN_DIR}"/PoolFileCatalog.xml*

# 4) Extract compact V2 summary + NPZ under LCG_107
run_in_lcg107 "$RUN_DIR" \
    python3 "${SCRIPT_DIR}/extract_v2.py" \
    --task-id "$TASK_ID" \
    --arm "$ARM" \
    --dataset-id "$DATASET_ID" \
    --skip "$SKIP_EVENTS" \
    --nevents "$NEVENTS" \
    --phys-4st-bwd "${RUN_DIR}/phys_4st_bwd.root" \
    --phys-4st-fwd "${RUN_DIR}/phys_4st_fwd.root" \
    --phys-3st-bwd "${RUN_DIR}/phys_3st_bwd.root" \
    --phys-3st-fwd "${RUN_DIR}/phys_3st_fwd.root" \
    --reco-log "${RUN_DIR}/reco.log" \
    --ntup-logs "${NTUP_LOGS[@]}" \
    --reco-time "${RUN_DIR}/reco.time" \
    "${PROBE_JSON_ARG[@]}" \
    --out-dir "$OUT_DIR"

echo "[$(date -u +%FT%TZ)] [worker_v2] Done ${TASK_ID}"
